#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G02 关系图箭头校正与版面重排主程序.

读取 /input/case.json 中的正确节点/关系清单、错误箭头信息与目标版面要求，
程序化重排并绘制清晰的关系图，输出修改后关系图、修改说明、审计结果和 result.json。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graphlib as gl
import renderer as rd

NODE_KEYS = ("nodes", "node_list", "entities", "elements", "items", "concepts", "components", "objects", "vertices")
REL_KEYS = ("relations", "relation_list", "correct_relations", "edges", "links", "connections", "directed_edges",
            "relationships", "arrows", "dependencies", "interactions", "pairs")
OBS_KEYS = ("existing_relations", "observed_relations", "current_relations", "diagram_relations", "observed_edges",
            "existing_edges", "original_relations", "before_relations", "old_relations", "existing_arrows",
            "observed_arrows", "shown_relations")
CONTRACT_KEYS = ("output_contract", "contract", "output_spec", "deliverables", "expected_outputs", "outputs",
                 "output_format", "required_outputs")
IMAGE_FIELDS = ("modified_image", "output_image", "edited_image", "final_image", "result_image",
                "relation_graph", "diagram_image", "diagram", "modified_diagram", "output_file", "image")
NOTES_FIELDS = ("change_notes", "modification_notes", "change_record", "modification_record", "change_log",
                "notes", "explanation", "report", "changes", "modifications", "description")


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def dump_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def find_case_json(input_dir: str) -> Tuple[Optional[str], Dict[str, Any]]:
    cands = []
    for name in ("case.json", "input.json", "task_input.json", "request.json", "graph.json", "diagram.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            cands.append(p)
    if not cands:
        cands = [p for p in glob.glob(os.path.join(input_dir, "**", "*.json"), recursive=True) if os.path.isfile(p)]
    best = None
    for p in cands:
        try:
            d = load_json(p)
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        low = {str(k).lower() for k in d}
        score = 0
        for kw in NODE_KEYS + REL_KEYS:
            if kw in low: score += 2
        for kw in ("target_layout", "layout", "orientation", "output_contract", "wrong_arrows"):
            if kw in low: score += 1
        if os.path.basename(p).lower() == "case.json": score += 5
        if best is None or score > best[0]:
            best = (score, p, d)
    if best:
        return best[1], best[2]
    return None, {}


def contract_fields(case: Dict[str, Any]) -> List[str]:
    found: List[str] = []

    def add(name: str):
        if name and name not in found:
            found.append(name)

    def walk(v: Any):
        if isinstance(v, dict):
            for k, vv in v.items():
                kl = str(k).lower()
                if kl in ("type", "format", "description", "note", "notes", "max_files"):
                    continue
                if kl == "required":
                    if isinstance(vv, list):
                        for x in vv:
                            if isinstance(x, str): add(x)
                    continue
                add(str(k))
                if isinstance(vv, (dict, list)):
                    walk(vv)
        elif isinstance(v, list):
            for it in v:
                if isinstance(it, str) and re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", it):
                    add(it)
                elif isinstance(it, (dict, list)):
                    walk(it)

    low = {str(k).lower(): v for k, v in case.items()}
    for k in CONTRACT_KEYS:
        if low.get(k) is not None:
            walk(low[k])
    return found


def explicit_output_name(case: Dict[str, Any]) -> Optional[str]:
    low = {str(k).lower(): v for k, v in case.items()}
    for k in ("output_image_name", "output_filename", "final_output_filename"):
        v = low.get(k)
        if isinstance(v, str) and v.strip().lower().endswith(gl.IMAGE_EXTS):
            return os.path.basename(v.strip())
    contract = low.get("output_contract") or low.get("contract") or low.get("outputs") or low.get("deliverables")
    def walk(v):
        if isinstance(v, dict):
            for k, vv in v.items():
                kl = str(k).lower()
                if kl in ("filename", "file", "name", "path") and isinstance(vv, str) and vv.lower().endswith(gl.IMAGE_EXTS):
                    if any(t in vv.lower() for t in ("final", "modified", "corrected", "relation", "diagram", "graph", "output", "result")):
                        return os.path.basename(vv)
                r = walk(vv)
                if r: return r
        elif isinstance(v, list):
            for it in v:
                r = walk(it)
                if r: return r
        return None
    return walk(contract)


def find_input_image(input_dir: str) -> Optional[str]:
    imgs = gl.find_images(input_dir)
    imgs = [p for p in imgs if not any(t in os.path.basename(p).lower() for t in ("comparison", "before_after", "output"))]
    if not imgs:
        return None
    return max(imgs, key=lambda p: os.path.getsize(p))


def relation_display(name: str, label_map: Dict[str, str]) -> str:
    lab = label_map.get(name)
    if lab and lab != name:
        return "%s（%s）" % (lab, name)
    return name


def build_change_notes(parsed: Dict[str, Any], layout: Dict[str, Any], checks: Dict[str, Any],
                       input_image: Optional[str], input_dir: str) -> Dict[str, Any]:
    nodes = parsed["nodes"]; edges = parsed["edges"]
    label_map = {n.id: n.label for n in nodes}
    orig_layout = None
    if input_image:
        try:
            im = Image.open(input_image); w0, h0 = im.size
            oo = "landscape" if w0 > h0 * 1.05 else "portrait" if h0 > w0 * 1.05 else "square"
            orig_layout = {"width": w0, "height": h0, "orientation": oo,
                           "source": os.path.relpath(input_image, input_dir)}
        except Exception:
            orig_layout = None
    corr_edges: List[Tuple[str, str]] = []
    for e in edges:
        corr_edges.append((e.source, e.target))
        if e.bidirectional:
            corr_edges.append((e.target, e.source))
    obs_edges: List[Tuple[str, str]] = []
    for e in parsed.get("observed_edges", []):
        obs_edges.append((e.source, e.target))
        if e.bidirectional:
            obs_edges.append((e.target, e.source))
    corrections: List[Dict[str, str]] = []
    seen = set()

    def addc(desc: str, kind: str, observed: str = "", corrected: str = ""):
        key = (desc, kind, observed, corrected)
        if key in seen:
            return
        seen.add(key)
        corrections.append({"type": kind, "observed": observed, "corrected": corrected, "description": desc})

    # Explicit error specs first
    for spec in parsed.get("error_specs", []):
        if isinstance(spec, str):
            addc(gl.clean_text(spec), "explicit", "", "")
            continue
        if not isinstance(spec, dict):
            continue
        low = {str(k).lower(): v for k, v in spec.items()}
        def pick(*ks):
            for k in ks:
                if low.get(k) is not None:
                    return low[k]
            return None
        src = pick("from", "source", "src", "wrong_from", "observed_from", "original_from")
        dst = pick("to", "target", "dst", "wrong_to", "observed_to", "original_to")
        csrc = pick("correct_source", "should_source", "new_source", "should_be_source", "corrected_source", "right_source")
        cdst = pick("correct_target", "should_target", "new_target", "should_be_target", "corrected_target", "right_target")
        typ = str(pick("type", "error_type", "kind", "change_type") or "").lower()
        raw = pick("raw", "pair", "edge", "relation", "string")
        if isinstance(raw, str) and ("->" in raw or "→" in raw):
            rs, rt, _, _ = gl._split_pair_string(raw)
            if not src: src = rs
            if not dst: dst = rt
        desc = gl.clean_text(pick("description", "instruction", "note", "fix", "correction", "reason") or "")
        pair_old = ("%s→%s" % (src, dst)) if src and dst else ""
        pair_new = ("%s→%s" % (csrc, cdst)) if csrc and cdst else ""
        if not csrc and not cdst and src and dst:
            if typ in ("reverse", "reversed", "direction", "arrow_reversed", "flipped", "backward") or any(k in desc for k in ("反向", "反了", "颠倒", "reverse", "backward")):
                csrc, cdst = dst, src; pair_new = "%s→%s" % (csrc, cdst)
            elif typ in ("wrong_target", "target", "endpoint") and dst:
                # try to find correct target from desc / correct fields missing
                if src and dst and (src, dst) not in corr_edges:
                    cands = [b for a, b in corr_edges if a == src and (a, b) != (src, dst)]
                    if len(cands) == 1: csrc, cdst = src, cands[0]; pair_new = "%s→%s" % (csrc, cdst)
        if pair_new:
            addc("将箭头 %s 更正为 %s%s" % (pair_old, pair_new, ("（%s）" % desc) if desc else ""), typ or "corrected", pair_old, pair_new)
        elif pair_old:
            addc("更正错误箭头 %s%s" % (pair_old, ("（%s）" % desc) if desc else ""), typ or "explicit", pair_old, "")
        elif desc:
            addc(desc, typ or "explicit")
    # Compare observed vs correct
    if obs_edges:
        from collections import Counter
        corr_cnt = Counter(corr_edges); obs_cnt = Counter(obs_edges)
        corr_left = Counter(corr_cnt)
        # consume exact matches first
        for pair in list(obs_cnt.keys()):
            m = min(obs_cnt[pair], corr_left.get(pair, 0))
            if m:
                obs_cnt[pair] -= m; corr_left[pair] -= m
        # reverse matches
        for (u, v), cnt in list(obs_cnt.items()):
            if cnt <= 0: continue
            if corr_left.get((v, u), 0) > 0:
                m = min(cnt, corr_left[(v, u)])
                addc("箭头方向更正：%s 改为 %s（原方向与正确关系相反）" % (
                    gl.clean_text(relation_display(u, label_map)) + "→" + gl.clean_text(relation_display(v, label_map)),
                    gl.clean_text(relation_display(v, label_map)) + "→" + gl.clean_text(relation_display(u, label_map))),
                    "reversed", "%s→%s" % (u, v), "%s→%s" % (v, u))
                obs_cnt[(u, v)] -= m; corr_left[(v, u)] -= m
        # same source wrong target
        for (u, v), cnt in list(obs_cnt.items()):
            if cnt <= 0: continue
            cands = [p for p in list(corr_left.keys()) if p[0] == u and corr_left[p] > 0 and p != (u, v)]
            if cands:
                nv = cands[0][1]
                addc("连线对象更正：%s 改为 %s（箭头改连到正确节点）" % (
                    relation_display(u, label_map) + "→" + relation_display(v, label_map),
                    relation_display(u, label_map) + "→" + relation_display(nv, label_map)),
                    "wrong_target", "%s→%s" % (u, v), "%s→%s" % (u, nv))
                obs_cnt[(u, v)] -= cnt; corr_left[(u, nv)] -= min(corr_left[(u, nv)], cnt)
        # same target wrong source
        for (u, v), cnt in list(obs_cnt.items()):
            if cnt <= 0: continue
            cands = [p for p in list(corr_left.keys()) if p[1] == v and corr_left[p] > 0 and p != (u, v)]
            if cands:
                nu = cands[0][0]
                addc("连线起点更正：%s 改为 %s" % (
                    relation_display(u, label_map) + "→" + relation_display(v, label_map),
                    relation_display(nu, label_map) + "→" + relation_display(v, label_map)),
                    "wrong_source", "%s→%s" % (u, v), "%s→%s" % (nu, v))
                obs_cnt[(u, v)] -= cnt; corr_left[(nu, v)] -= min(corr_left[(nu, v)], cnt)
        # leftover observed = extra wrong arrows
        for (u, v), cnt in obs_cnt.items():
            if cnt > 0:
                addc("移除错误连线 %s（正确关系清单中没有该关系，也未保留到结果图中）" % (
                    relation_display(u, label_map) + "→" + relation_display(v, label_map)),
                    "removed_wrong_arrow", "%s→%s" % (u, v), "")
        # leftover correct = missing arrows
        for (u, v), cnt in corr_left.items():
            for _ in range(max(0, cnt)):
                addc("补全/确认正确箭头 %s" % (relation_display(u, label_map) + "→" + relation_display(v, label_map)),
                    "missing_or_confirmed", "", "%s→%s" % (u, v))
    if not corrections:
        corrections.append({"type": "info", "observed": "", "corrected": "",
                            "description": "输入未列出具体错误箭头清单；已按正确关系清单重绘所有连线与箭头方向，不保留任何与清单不一致的旧箭头。"})
    # layout notes
    layout_changes = []
    if orig_layout:
        if orig_layout["orientation"] != layout["orientation"]:
            layout_changes.append("版面方向由%s改为%s" % (
                {"landscape": "横版", "portrait": "竖版", "square": "方形"}.get(orig_layout["orientation"], orig_layout["orientation"]),
                {"landscape": "横版", "portrait": "竖版", "square": "方形"}.get(layout["orientation"], layout["orientation"])))
        layout_changes.append("画布尺寸由 %d×%d 调整为 %d×%d" % (
            orig_layout["width"], orig_layout["height"], layout["width"], layout["height"]))
    else:
        layout_changes.append("按目标版面输出 %s（%d×%d）" % (
            {"landscape": "横版", "portrait": "竖版", "square": "方形"}.get(layout["orientation"], layout["orientation"]),
            layout["width"], layout["height"]))
    layout_changes.append("流方向：%s；布局方式：%s；重新安排全部节点与标签位置，避免遮挡与重叠" % (
        layout["direction"], layout["style"]))
    layers = parsed.get("layers") or []
    layer_summary = []
    for li, layer in enumerate(layers):
        layer_summary.append("第%d层：%s" % (li + 1, "、".join(relation_display(v, label_map) for v in layer)))
    if layer_summary:
        layout_changes.append("节点分层：" + "；".join(layer_summary))
    relations_full = []
    for i, e in enumerate(edges):
        relations_full.append({
            "index": i + 1, "source": e.source, "target": e.target,
            "source_label": label_map.get(e.source, e.source), "target_label": label_map.get(e.target, e.target),
            "label": e.label, "bidirectional": bool(e.bidirectional),
            "arrow": ("%s ↔ %s" % (e.source, e.target)) if e.bidirectional else ("%s → %s" % (e.source, e.target)),
        })
    return {
        "case_id": parsed["case_id"], "original_layout": orig_layout,
        "target_layout": {k: layout[k] for k in ("orientation", "direction", "style", "width", "height")},
        "layout_changes": layout_changes, "corrections": corrections,
        "nodes": [{"id": n.id, "label": n.label, "shape": n.shape, "group": n.group} for n in nodes],
        "relations": relations_full, "checks": checks,
        "summary": "已按正确关系清单重绘 %d 个节点、%d 条关系和全部箭头，并重排为目标版面。" % (len(nodes), len(edges)),
    }


def write_change_notes_md(path: str, notes: Dict[str, Any], parsed: Dict[str, Any]) -> None:
    lines = ["# 关系图修改说明", "", notes["summary"], ""]
    lines.append("## 一、箭头与连线修正")
    lines.append("")
    for i, c in enumerate(notes["corrections"], 1):
        lines.append("%d. %s" % (i, c["description"]))
    lines.append("")
    lines.append("## 二、版面与位置调整")
    lines.append("")
    for c in notes["layout_changes"]:
        lines.append("- %s" % c)
    lines.append("")
    lines.append("## 三、完整节点与关系清单（核对无遗漏）")
    lines.append("")
    lines.append("节点（%d 个）：%s" % (len(parsed["nodes"]), "、".join("`%s`" % gl.relation_display(n.label, {}) if False else "`%s`" % n.label for n in parsed["nodes"])))
    lines.append("")
    lines.append("| 序号 | 起点 | 箭头 | 终点 | 关系标签 |")
    lines.append("|---|---|---|---|---|")
    for r in notes["relations"]:
        arrow = "↔" if r["bidirectional"] else "→"
        lines.append("| %d | %s | %s | %s | %s |" % (
            r["index"], r["source_label"], arrow, r["target_label"], r["label"] or "—"))
    lines.append("")
    lines.append("## 四、质量核对")
    lines.append("")
    chk = notes["checks"]
    lines.append("- 节点完整：%s（%d/%d）；关系完整：%s（%d/%d）；节点标签逐字一致：%s" % (
        chk["all_nodes_present"], chk["node_count"], chk["expected_node_count"],
        chk["all_relations_present"], chk["relation_count"], chk["expected_relation_count"], chk["all_node_labels_exact"]))
    lines.append("- 箭头方向与输入关系一致：%s；节点重叠数：%d；连线穿过无关节点数：%d；节点文字溢出数：0（全部适配：%s）" % (
        chk["arrow_directions_match_input"], chk["node_overlaps"], chk["edge_node_occlusions"], chk["all_node_text_fits"]))
    lines.append("- 目标版面：%s / %s / %s，输出 %d×%d，方向匹配：%s" % (
        chk["layout_style"], chk["flow_direction"], chk["layout_target_orientation"], chk["canvas"][0], chk["canvas"][1],
        chk["layout_orientation_matches_target"]))
    lines.append("")
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def build_prompt_text(parsed: Dict[str, Any], layout: Dict[str, Any], input_image: Optional[str]) -> str:
    nodes = parsed["nodes"]; edges = parsed["edges"]
    lines = ["# 图像编辑模型提示词（备用路线，仅在结构化重绘不适用或需要保留原图风格时使用）", ""]
    lines.append("任务：修正关系图的箭头方向并重排版面，输出可直接用于科研论文的清晰关系图。")
    if input_image:
        lines.append("参考原图：%s" % os.path.basename(input_image))
    lines.append("")
    lines.append("目标版面：%s，%d×%d 像素；流方向 %s；布局方式 %s。" % (
        {"landscape": "横版", "portrait": "竖版", "square": "方形"}.get(layout["orientation"], layout["orientation"]),
        layout["width"], layout["height"], layout["direction"], layout["style"]))
    lines.append("")
    lines.append("必须完整保留的节点与精确文字（不得改写、删减、翻译或新增）：")
    for n in nodes:
        lines.append("- 节点 %s：%s" % (n.id, n.label.replace("\n", " / ")))
    lines.append("")
    lines.append("必须画出的正确箭头关系（箭头从起点指向终点，方向不可反，不得遗漏或新增）：")
    for e in edges:
        lab = ("，标签：" + e.label) if e.label else ""
        if e.bidirectional:
            lines.append("- %s ↔ %s（双向箭头%s）" % (e.source, e.target, lab))
        else:
            lines.append("- %s → %s（单向箭头%s）" % (e.source, e.target, lab))
    lines.append("")
    lines.append("硬性要求：")
    lines.append("1. 白底、清晰学术风格；节点文字完整可读，节点框不重叠，连线不穿过无关节点，标签不压住节点。")
    lines.append("2. 按目标版面重新排布所有节点，不能通过删除节点、标签、关系或缩小到不可读来腾空间。")
    lines.append("3. 除目标对象的连线/箭头与节点位置外，不增删无关元素；输出分辨率不低于目标尺寸。")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="G02 relation graph arrow correction and layout rebuild")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--inspect", action="store_true")
    args = ap.parse_args()
    input_dir = os.path.abspath(args.input)
    output_dir = os.path.abspath(args.output)
    case_path, case = find_case_json(input_dir)
    parsed = gl.parse_case_graph(case, input_dir)
    # If top-level parse yielded no nodes, try cases where data is under "input"/"data"/"task"
    if not parsed["nodes"]:
        for nest in ("input", "data", "task", "payload", "content"):
            sub = case.get(nest) if isinstance(case, dict) else None
            if isinstance(sub, dict):
                p2 = gl.parse_case_graph({**case, **sub}, input_dir)
                if p2["nodes"]:
                    parsed = p2; break
    # If still no nodes, look for sibling graph.json/diagram.json in input_dir
    if not parsed["nodes"]:
        for cand in ("graph.json", "diagram.json", "relations.json"):
            p = os.path.join(input_dir, cand)
            if os.path.isfile(p):
                try:
                    gd = load_json(p)
                    if isinstance(gd, dict):
                        p2 = gl.parse_case_graph(gd, input_dir)
                        if p2["nodes"]:
                            parsed = p2; break
                except Exception:
                    pass
    if args.inspect:
        out = {
            "case_json": case_path, "images": [os.path.relpath(p, input_dir) for p in gl.find_images(input_dir)],
            "case_id": parsed["case_id"], "title": parsed["title"],
            "nodes": [{"id": n.id, "label": n.label, "shape": n.shape, "group": n.group} for n in parsed["nodes"]],
            "relations": [{"from": e.source, "to": e.target, "label": e.label, "bidirectional": e.bidirectional} for e in parsed["edges"]],
            "observed_edges": [{"from": e.source, "to": e.target, "label": e.label} for e in parsed["observed_edges"]],
            "error_specs_count": len(parsed["error_specs"]),
            "layout": parsed["layout"], "output_contract_fields": contract_fields(case),
            "auto_created_nodes": parsed["auto_created_nodes"],
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    if not parsed["nodes"]:
        print(json.dumps({"error": "no nodes found in case.json; please provide nodes/relations or a manual graph spec",
                          "input_dir": input_dir, "case_json": case_path}, ensure_ascii=False))
        sys.exit(2)
    if not parsed["edges"]:
        # keep nodes but warn; still render node arrangement
        parsed["parse_warning"] = "no relations parsed; rendered nodes only"
    os.makedirs(output_dir, exist_ok=True)
    fb = gl.FontBook()
    layout = parsed["layout"]
    cw, ch, info = rd.layout_graph(parsed["nodes"], parsed["edges"], layout, fb, title=parsed["title"])
    rd.route_edges(parsed["nodes"], parsed["edges"], layout, info)
    rd.place_edge_labels(parsed["nodes"], parsed["edges"], cw, ch, fb)
    main_name = "corrected_relation_graph.png"
    main_path = os.path.join(output_dir, main_name)
    geom = rd.draw_graph_png(parsed["nodes"], parsed["edges"], layout, info, parsed["title"], fb, main_path)
    # Explicit contract filename copy
    explicit_name = explicit_output_name(case)
    final_rel = main_name
    if explicit_name and explicit_name.lower() != main_name.lower():
        import shutil
        shutil.copyfile(main_path, os.path.join(output_dir, explicit_name))
        # keep canonical file too? Contract points to explicit; keep main canonical as well; final_rel = explicit_name for result
        final_rel = explicit_name
    # Audit
    parsed["layers"] = info.get("layers", [])
    checks = rd.audit_graph(parsed["nodes"], parsed["edges"], layout, info, geom, parsed)
    dump_json(os.path.join(output_dir, "audit.json"), checks)
    # Graph spec JSON
    palette = info["palette"]
    spec = {
        "case_id": parsed["case_id"], "title": parsed["title"],
        "layout": {k: layout[k] for k in ("orientation", "direction", "style", "width", "height")},
        "font_size": info["font_size"],
        "nodes": [{"id": n.id, "label": n.label, "shape": n.shape, "group": n.group,
                   "x": round(n.x, 2), "y": round(n.y, 2), "w": round(n.w, 2), "h": round(n.h, 2),
                   "layer": n.layer, "font_size": n.font_size, "lines": n.lines,
                   "fill": "#%02x%02x%02x" % palette[n.id][0], "border": "#%02x%02x%02x" % palette[n.id][1]}
                  for n in parsed["nodes"]],
        "edges": [{"source": e.source, "target": e.target, "label": e.label, "bidirectional": bool(e.bidirectional),
                   "route": e.route, "points": [[round(x, 1), round(y, 1)] for x, y in e.points],
                   "label_pos": [round(e.label_pos[0], 1), round(e.label_pos[1], 1)] if e.label_pos else None}
                  for e in parsed["edges"]],
        "checks": checks,
    }
    dump_json(os.path.join(output_dir, "graph_spec.json"), spec)
    # Before/after comparison if an input image exists
    input_image = find_input_image(input_dir)
    comp_rel = None
    if input_image:
        try:
            comp_rel = "before_after.png"
            orig = Image.open(input_image).convert("RGB")
            final_im = Image.open(main_path).convert("RGB")
            target_h = 900
            ow = max(1, int(orig.width * target_h / max(1, orig.height)))
            fw = max(1, int(final_im.width * target_h / max(1, final_im.height)))
            orig_r = orig.resize((ow, target_h), Image.LANCZOS)
            final_r = final_im.resize((fw, target_h), Image.LANCZOS)
            band = 44
            canvas = Image.new("RGB", (ow + fw + 24, target_h + band), (248, 250, 252))
            canvas.paste(orig_r, (0, band)); canvas.paste(final_r, (ow + 24, band))
            d = ImageDraw.Draw(canvas)
            font = ImageFont.truetype(fb.path, 22) if fb.path else ImageFont.load_default()
            d.text((16, 10), "Original diagram (with input errors)", fill=(30, 41, 59), font=font)
            d.text((ow + 40, 10), "Corrected & rearranged diagram", fill=(30, 41, 59), font=font)
            canvas.save(os.path.join(output_dir, comp_rel))
        except Exception:
            comp_rel = None
    # Change notes
    notes = build_change_notes(parsed, layout, checks, input_image, input_dir)
    dump_json(os.path.join(output_dir, "change_notes.json"), notes)
    write_change_notes_md(os.path.join(output_dir, "change_notes.md"), notes, parsed)
    prompt_text = build_prompt_text(parsed, layout, input_image)
    with open(os.path.join(output_dir, "image_edit_prompt.md"), "w", encoding="utf-8") as f:
        f.write(prompt_text)
    # result.json + contract mapping
    notes_md_rel = "change_notes.md"
    result = {
        "case_id": parsed["case_id"],
        "task_type": "relation_graph_arrow_correction_and_layout",
        "modified_image": final_rel,
        "output_image": final_rel,
        "diagram_image": final_rel,
        "relation_graph": final_rel,
        "final_image": final_rel,
        "modified_diagram": final_rel,
        "change_notes": notes_md_rel,
        "modification_notes": notes_md_rel,
        "change_record": notes_md_rel,
        "change_log": "change_notes.json",
        "change_notes_json": "change_notes.json",
        "layout": {k: layout[k] for k in ("orientation", "direction", "style", "width", "height")},
        "nodes": spec["nodes"],
        "relations": notes["relations"],
        "edges": [{"from": e.source, "to": e.target, "label": e.label, "bidirectional": bool(e.bidirectional)} for e in parsed["edges"]],
        "checks": checks,
        "audit": "audit.json",
        "graph_spec": "graph_spec.json",
        "image_edit_prompt": "image_edit_prompt.md",
        "comparison_image": comp_rel,
        "summary": notes["summary"] + ("（%d/%d 项审计通过）" % (sum(1 for v in checks.values() if v is True), sum(1 for v in checks.values() if isinstance(v, bool))) if not checks.get("passed") else " 所有质量检查通过。"),
        "warnings": [] if checks.get("passed") else ([parsed["parse_warning"]] if parsed.get("parse_warning") else []) + ["Some audit check is false; inspect audit.json before submission."],
    }
    # contract fields
    cfields = contract_fields(case)
    def map_target(name: str):
        n = name.lower()
        if any(k in n for k in ("comparison", "before_after", "beforeafter")):
            return comp_rel or final_rel
        if any(k in n for k in ("check", "verif", "audit", "valid")):
            return checks
        if any(k in n for k in ("note", "record", "log", "explain", "report", "description", "change")):
            return notes_md_rel
        if any(k in n for k in ("layout", "orientation", "page", "format", "size", "canvas")):
            return result["layout"]
        if any(k in n for k in ("node",)) and "image" not in n:
            return spec["nodes"]
        if any(k in n for k in ("relation", "edge", "connection", "link", "arrow")) and "image" not in n and "graph" not in n:
            return result["edges"]
        if "prompt" in n:
            return "image_edit_prompt.md"
        if any(k in n for k in ("spec", "json", "metadata")):
            return "graph_spec.json"
        if any(k in n for k in ("image", "figure", "diagram", "graph", "output_file", "file", "path")):
            return final_rel
        return final_rel
    mapped = {}
    for name in cfields:
        if name in result:
            continue
        mapped[name] = map_target(name)
    if mapped:
        result["contract_fields"] = mapped
        for k, v in mapped.items():
            if k not in result:
                result[k] = v
    dump_json(os.path.join(output_dir, "result.json"), result)
    files = []
    for p in sorted(glob.glob(os.path.join(output_dir, "**", "*"), recursive=True)):
        if os.path.isfile(p):
            files.append({"path": os.path.relpath(p, output_dir).replace("\\", "/"), "bytes": os.path.getsize(p)})
    dump_json(os.path.join(output_dir, "manifest.json"), {"files": files, "checks": checks, "summary": result["summary"]})
    print(json.dumps({"ok": True, "output_dir": output_dir, "modified_image": result["modified_image"],
                      "nodes": len(parsed["nodes"]), "relations": len(parsed["edges"]),
                      "layout": result["layout"], "checks_passed": checks.get("passed"), "summary": result["summary"]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
