#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end regression for G02 arrow correction + layout rearrange."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graphlib as gl  # noqa: E402


def make_wrong_original(path: str):
    im = Image.new("RGB", (1400, 820), (255, 255, 255))
    d = ImageDraw.Draw(im)
    boxes = [("N1", "上游信号", 100, 300), ("N2", "受体激活", 350, 300), ("N3", "中间激酶", 600, 220),
             ("N4", "下游因子", 850, 220), ("N5", "细胞效应", 1100, 300), ("N6", "旁路调控", 600, 470)]
    for nid, lab, x, y in boxes:
        d.rounded_rectangle([x, y, x + 170, y + 60], radius=10, fill=(235, 242, 250), outline=(70, 110, 160), width=2)
        try:
            from PIL import ImageFont
            f = gl.FontBook().get(16)
            d.text((x + 85, y + 30), nid, fill=(30, 40, 60), font=f, anchor="mm")
        except Exception:
            d.text((x + 60, y + 22), nid, fill=(30, 40, 60))
    # wrong arrows: N2->N1 reversed, N2->N4 wrong target, plus extra N1->N5
    for a, b in [((520, 330), (270, 330)), ((520, 360), (850, 250)), ((270, 360), (1100, 330))]:
        d.line([a, b], fill=(50, 60, 70), width=3)
    im.save(path)


def main():
    report_path = None
    if "--report" in sys.argv:
        report_path = sys.argv[sys.argv.index("--report") + 1]
    tmp = tempfile.mkdtemp(prefix="g02_selftest_")
    inp = os.path.join(tmp, "input")
    out = os.path.join(tmp, "output")
    os.makedirs(inp)
    make_wrong_original(os.path.join(inp, "original_diagram.png"))
    case = {
        "case_id": "selftest-g02",
        "title": "细胞信号通路调控关系图",
        "nodes": [
            {"id": "N1", "label": "上游信号", "group": "输入"},
            {"id": "N2", "label": "受体激活", "group": "输入"},
            {"id": "N3", "label": "中间激酶", "group": "处理"},
            {"id": "N4", "label": "下游因子", "group": "处理"},
            {"id": "N5", "label": "细胞效应", "group": "输出"},
            {"id": "N6", "label": "旁路调控", "group": "调控"},
        ],
        "relations": [
            {"from": "N1", "to": "N2", "label": "激活"},
            {"from": "N2", "to": "N3", "label": "促进"},
            {"from": "N3", "to": "N4", "label": "抑制"},
            {"from": "N4", "to": "N5", "label": "诱导"},
            {"from": "N3", "to": "N5", "label": "促进"},
            {"from": "N5", "to": "N2", "label": "负反馈"},
            {"from": "N2", "to": "N6", "label": "双向调控", "direction": "both"},
        ],
        "observed_relations": [
            {"from": "N2", "to": "N1", "label": "激活"},
            {"from": "N2", "to": "N4", "label": "促进"},
            {"from": "N3", "to": "N4", "label": "抑制"},
            {"from": "N4", "to": "N5", "label": "诱导"},
            {"from": "N3", "to": "N5", "label": "促进"},
            {"from": "N5", "to": "N2", "label": "负反馈"},
            {"from": "N1", "to": "N5", "label": "错误连线"},
        ],
        "wrong_arrows": [
            {"from": "N2", "to": "N1", "type": "reversed", "description": "箭头方向画反"},
            {"from": "N2", "to": "N4", "type": "wrong_target", "description": "连错对象，应连到 N3"},
            {"from": "N1", "to": "N5", "type": "extra", "description": "多余连线"},
        ],
        "target_layout": {"orientation": "portrait", "direction": "TB", "style": "layered", "aspect_ratio": "3:4"},
        "output_contract": {"required": ["modified_image", "change_notes"]},
    }
    with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_graph.py")
    res = subprocess.run([sys.executable, script, "--input", inp, "--output", out],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        print(json.dumps({"selftest": "FAIL", "stage": "run", "stdout": res.stdout[-2000:], "stderr": res.stderr[-2000:]}, ensure_ascii=False))
        sys.exit(1)
    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    spec = json.load(open(os.path.join(out, "graph_spec.json"), encoding="utf-8"))
    notes = json.load(open(os.path.join(out, "change_notes.json"), encoding="utf-8"))
    chk = result["checks"]
    failures = []
    def expect(cond, msg):
        if not cond:
            failures.append(msg)
    expect(chk.get("all_nodes_present") is True, "all_nodes_present")
    expect(chk.get("all_relations_present") is True, "all_relations_present")
    expect(chk.get("all_node_labels_exact") is True, "all_node_labels_exact")
    expect(chk.get("node_overlaps") == 0, "node_overlaps=%s" % chk.get("node_overlaps"))
    expect(chk.get("edge_node_occlusions") == 0, "edge_node_occlusions=%s" % chk.get("edge_node_occlusions"))
    expect(chk.get("edge_label_overlaps_nodes") == 0, "edge_label_overlaps_nodes=%s" % chk.get("edge_label_overlaps_nodes"))
    expect(chk.get("all_node_text_fits") is True, "all_node_text_fits")
    expect(chk.get("arrow_directions_match_input") is True, "arrow_directions_match_input")
    expect(chk.get("layout_orientation_matches_target") is True, "layout_orientation_matches_target")
    expect(chk.get("passed") is True, "passed")
    img_path = os.path.join(out, result["modified_image"])
    expect(os.path.isfile(img_path), "modified image exists")
    if os.path.isfile(img_path):
        im = Image.open(img_path)
        expect(im.height > im.width, "portrait output %sx%s" % im.size)
        expect(abs(im.width / im.height - 0.75) < 0.06, "aspect close to 3:4: %sx%s" % im.size)
    expect(os.path.isfile(os.path.join(out, result["change_notes"])), "change notes exists")
    expect(len(spec["nodes"]) == 6, "spec nodes count 6")
    expect(len(spec["edges"]) == 7, "spec edges count 7")
    expect(any(e["bidirectional"] for e in spec["edges"]), "bidirectional rendered")
    all_pts = all(len(e["points"]) >= 2 for e in spec["edges"])
    expect(all_pts, "all edges routed")
    note_text = open(os.path.join(out, "change_notes.md"), encoding="utf-8").read()
    expect("箭头方向更正" in note_text, "notes mention reversed arrow")
    expect("连线对象更正" in note_text, "notes mention wrong target")
    expect("移除错误连线" in note_text, "notes mention removed wrong arrow")
    expect("负反馈" in note_text and "细胞效应" in note_text, "notes include full relation labels")
    # parser schema variants unit test
    nodes_dict = {"A": "节点A", "B": {"label": "节点B", "shape": "circle"}}
    parsed_alt = gl.parse_case_graph({
        "case_id": "alt-schema",
        "nodes": nodes_dict,
        "relations": ["A -> B: 激活", "B <-> A: 反馈"],
        "target_layout": "横版 16:9 LR",
    }, inp)
    expect(len(parsed_alt["nodes"]) == 2 and len(parsed_alt["edges"]) == 2, "alt schema parse counts")
    expect(parsed_alt["edges"][0].source == "A" and parsed_alt["edges"][0].target == "B" and parsed_alt["edges"][0].label == "激活", "alt schema edge1")
    expect(parsed_alt["edges"][1].bidirectional is True, "alt schema bidirectional")
    expect(parsed_alt["layout"]["orientation"] == "landscape" and parsed_alt["layout"]["direction"] == "LR", "alt layout parse")
    payload = {
        "selftest": "PASS" if not failures else "FAIL",
        "scope": "synthetic single case (6 nodes, 7 relations incl. bidirectional, long edge & feedback outer route) + parser schema unit checks; no hidden-test score claims",
        "input": {"original_image": "original_diagram.png (1400x820 landscape)", "nodes": 6, "relations": 7,
                  "observed_wrong_arrows": 7, "target": "portrait 3:4 TB layered"},
        "output": {"image": result["modified_image"], "size": chk.get("canvas"),
                   "layout": result["layout"], "nodes": len(spec["nodes"]), "relations": len(spec["edges"]),
                   "corrections": len(notes["corrections"]),
                   "edge_routes": chk.get("edge_routes")},
        "checks": chk,
        "notes_excerpt": [c["description"] for c in notes["corrections"]][:8],
        "failures": failures,
        "overall_pass": len(failures) == 0,
    }
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)) or ".", exist_ok=True)
        json.dump(payload, open(report_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"selftest": payload["selftest"], "checks_passed": chk.get("passed"),
                      "failures": failures, "routes": chk.get("edge_routes"),
                      "report": os.path.abspath(report_path) if report_path else None}, ensure_ascii=False))
    if "--keep" in sys.argv:
        print("KEPT:", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
