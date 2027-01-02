#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G03 局部修改与连续版本保护主程序.

读取 /input/case.json（或 --edits 提供的显式轮次计划），按指定底图版本逐轮
执行局部对象修改，保护受保护区域，保存每一版真实图片，并输出前后对照、
修改记录与符合 output_contract 的 result.json。
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import figutils as fu  # noqa: E402

OUTPUT_IMAGE_KEYS = ("modified_image", "output_image", "edited_image", "final_image", "result_image",
                     "target_image", "image_path", "output_file")
OUTPUT_COMPARISON_KEYS = ("comparison_image", "before_after", "before_after_image", "comparison",
                          "diff_image", "visual_comparison")
OUTPUT_LOG_KEYS = ("change_log", "change_record", "modification_record", "edit_log", "changes",
                   "modification_log", "change_history", "record", "report", "modifications")
OUTPUT_VERSIONS_KEYS = ("versions", "version_history", "version_files", "intermediate_images",
                        "intermediate_versions", "history_images")
OUTPUT_CONTRACT_KEYS = ("output_contract", "contract", "output_spec", "deliverables", "expected_outputs",
                        "outputs", "output_format", "required_outputs")
ROUND_KEYS = ("rounds", "operations", "modifications", "edits", "steps", "changes", "requests",
              "edit_rounds", "tasks", "items")
B64_KEYS = ("image_base64", "base64", "image_b64")


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def dump_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(s))]


def find_case_json(input_dir: str) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    cands = []
    for name in ("case.json", "input.json", "task_input.json", "request.json"):
        p = os.path.join(input_dir, name)
        if os.path.isfile(p):
            cands.append(p)
    if not cands:
        cands = [p for p in glob.glob(os.path.join(input_dir, "**", "*.json"), recursive=True)
                 if os.path.isfile(p)]
    # Prefer files carrying task-like keys
    scored = []
    for p in cands:
        try:
            d = load_json(p)
        except Exception:
            continue
        score = 0
        if isinstance(d, dict):
            low = {str(k).lower() for k in d}
            for kw in ("rounds", "operations", "modifications", "target", "bbox", "base_version",
                       "versions", "input_image", "protected_regions", "output_contract"):
                if kw in low:
                    score += 2
            if os.path.basename(p).lower() == "case.json":
                score += 5
        scored.append((score, os.path.basename(p), p, d))
    scored.sort(key=lambda t: (-t[0], natural_key(t[1])))
    if scored:
        return scored[0][2], scored[0][3]
    return None, None


def find_all_images(input_dir: str) -> List[str]:
    imgs = []
    for p in glob.glob(os.path.join(input_dir, "**", "*"), recursive=True):
        if os.path.isfile(p) and p.lower().endswith(fu.IMAGE_EXTS):
            b = os.path.basename(p).lower()
            if any(t in b for t in ("output", "result", "comparison", "diff", "mask_", "_mask", "before_after")):
                # keep masks accessible through explicit mask_path only
                continue
            imgs.append(p)
    return sorted(imgs, key=lambda p: natural_key(os.path.relpath(p, input_dir)))


def extract_version_label(path: str) -> Optional[str]:
    stem = os.path.splitext(os.path.basename(path))[0]
    low = stem.lower()
    m = re.search(r"(?:^|[_\-\s])v(?:er(?:sion)?)?[_\-\s]?(\d+)(?:$|[_\-\s.])", low)
    if m:
        return "v%d" % int(m.group(1))
    m = re.search(r"(?:round|step|stage|r)[_\-\s]?(\d+)(?:$|[_\-\s.])", low)
    if m:
        return "r%d" % int(m.group(1))
    if any(k in low for k in ("original", "orig", "base", "input", "initial", "before", "source")):
        return "v0"
    return None


def resolve_path(val: Any, input_dir: str, images: List[str]) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, dict):
        for k in ("path", "file", "image", "filename", "src", "url"):
            if k in val:
                p = resolve_path(val[k], input_dir, images)
                if p: return p
        return None
    if isinstance(val, (int, float)):
        return None
    s = str(val).strip()
    if not s:
        return None
    if os.path.isfile(s):
        return os.path.abspath(s)
    for base in (input_dir, os.path.dirname(input_dir.rstrip("/\\"))):
        p = os.path.join(base, s)
        if os.path.isfile(p):
            return os.path.abspath(p)
        p = os.path.join(base, os.path.basename(s))
        if os.path.isfile(p):
            return os.path.abspath(p)
    # basename match
    base = os.path.basename(s).lower()
    for p in images:
        if os.path.basename(p).lower() == base:
            return p
    # suffix match
    for p in images:
        if p.lower().endswith(s.lower()):
            return p
    return None


def build_version_map(case: Dict[str, Any], input_dir: str, images: List[str]) -> Dict[str, str]:
    """Map aliases (version label, stem, filename, 'original') -> absolute image path."""
    aliases: Dict[str, str] = {}
    def add(alias: Any, path: str):
        if alias is None: return
        a = str(alias).strip()
        if not a: return
        aliases[a.lower()] = path
        aliases[os.path.basename(a).lower()] = path
        aliases[os.path.splitext(os.path.basename(a))[0].lower()] = path
    # explicit lists
    low = {str(k).lower(): v for k, v in case.items()}
    for key in ("versions", "version_history", "inputs", "input_images", "images", "base_versions", "files"):
        val = low.get(key)
        if isinstance(val, dict):
            for k, v in val.items():
                if isinstance(v, str):
                    p = resolve_path(v, input_dir, images)
                    if p: add(k, p)
                elif isinstance(v, dict):
                    p = resolve_path(v, input_dir, images)
                    if p:
                        add(k, p)
                        for kk in ("version", "id", "name", "label", "path", "file", "image"):
                            if kk in v: add(v[kk], p)
        elif isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, str):
                    p = resolve_path(item, input_dir, images)
                    if p: add("v%d" % i, p); add(os.path.splitext(os.path.basename(p))[0], p)
                elif isinstance(item, dict):
                    p = resolve_path(item, input_dir, images)
                    if p:
                        for kk in ("version", "id", "name", "label", "path", "file", "image", "filename"):
                            if kk in item: add(item[kk], p)
                        add("v%d" % i, p)
                        if i == 0: add("original", p); add("v0", p)
    for p in images:
        add(os.path.basename(p), p)
        add(os.path.splitext(os.path.basename(p))[0], p)
        lab = extract_version_label(p)
        if lab:
            add(lab, p)
    # explicit original pointers
    for key in ("input_image", "base_image", "source_image", "original_image", "initial_image", "image"):
        if key in low and low[key] is not None:
            p = resolve_path(low[key], input_dir, images)
            if p:
                add("original", p); add("v0", p); add("initial", p); add("base", p)
                break
    # fallback original: version label v0 / original name, else first natural sorted image
    if "original" not in aliases:
        for p in images:
            b = os.path.basename(p).lower()
            if extract_version_label(p) == "v0" or any(k in b for k in ("original", "initial", "input", "before", "orig")):
                add("original", p); add("v0", p); add("initial", p); break
    if "original" not in aliases and images:
        p = sorted(images, key=lambda x: natural_key(os.path.basename(x)))[0]
        add("original", p); add("v0", p); add("initial", p)
    return aliases


def resolve_base(val: Any, version_map: Dict[str, str], original_path: Optional[str],
                 prev_output_path: Optional[str], input_dir: str, images: List[str]) -> Tuple[Optional[str], str]:
    if val is None:
        if prev_output_path:
            return prev_output_path, "previous_round_output"
        return original_path, "original_default"
    if isinstance(val, int):
        for k in ("v%d" % val, "r%d" % val):
            if k in version_map: return version_map[k], "version_index:%s" % val
        if 0 <= val < len(images):
            return sorted(images, key=lambda x: natural_key(os.path.basename(x)))[val], "image_index:%s" % val
    s = str(val).strip()
    low = s.lower()
    base = os.path.splitext(os.path.basename(s))[0].lower()
    for key in (low, base, low.lstrip("./")):
        if key in version_map:
            return version_map[key], "version_alias:%s" % s
    m = re.search(r"v(?:er)?\s*(\d+)", low)
    if m:
        k = "v%d" % int(m.group(1))
        if k in version_map: return version_map[k], "version_number:%s" % s
        if k == "v0" and original_path: return original_path, "original_by_number"
    m = re.search(r"(?:round|step|stage|r)\s*(\d+)", low)
    if m:
        k = "r%d" % int(m.group(1))
        if k in version_map: return version_map[k], "round_alias:%s" % s
    p = resolve_path(s, input_dir, images)
    if p:
        return p, "path:%s" % s
    return None, "unresolved:%s" % s


def as_list(v: Any) -> List[Any]:
    if v is None: return []
    if isinstance(v, list): return v
    return [v]


def collect_boxes(val: Any, w: int, h: int) -> List[Tuple[int, int, int, int]]:
    boxes = []
    for item in as_list(val):
        if item is None: continue
        box = fu.parse_box(item, w, h)
        if box: boxes.append(box)
        elif isinstance(item, dict):
            for k in ("regions", "boxes", "areas", "polygons", "bboxes"):
                if k in item:
                    boxes.extend(collect_boxes(item[k], w, h))
    return boxes


def masks_from_regions(val: Any, w: int, h: int) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
    mask = np.zeros((h, w), dtype=bool)
    records = []
    for item in as_list(val):
        if item is None: continue
        norm = None
        if isinstance(item, dict):
            low = {str(k).lower(): v for k, v in item.items()}
            norm = low.get("normalized")
            poly = low.get("polygon") or low.get("points") or low.get("vertices")
            if poly and isinstance(poly, list) and len(poly) >= 3:
                m = fu.polygon_mask(poly, w, h, normalized=bool(norm) or "norm" in str(low.get("coord_space", "")).lower())
                mask |= m
                records.append({"type": "polygon", "pixels": int(m.sum())})
                continue
            box = fu.parse_box(low.get("bbox") or low.get("box") or low.get("rect") or low.get("region") or low, w, h)
        else:
            box = fu.parse_box(item, w, h)
        if box:
            x0, y0, x1, y1 = box
            mask[y0:y1, x0:x1] = True
            records.append({"type": "bbox", "box": list(box), "pixels": int((x1 - x0) * (y1 - y0))})
    return mask, records


def find_color_components(arr: np.ndarray, color: Tuple[int, int, int], tol: float = 58.0) -> List[Tuple[int, int, int, int, int]]:
    """Find approximate connected components of pixels near color. Returns (pixels, x0,y0,x1,y1)."""
    h, w = arr.shape[:2]
    dist = np.linalg.norm(arr.astype(float) - np.array(color, float)[None, None, :], axis=2)
    m = dist < tol
    # Exclude near-white/background bulk if color itself is white.
    if min(color) > 235:
        return []
    # Downsample for speed if huge
    scale = 1
    if h * w > 1_500_000:
        scale = 2
        m = m[::scale, ::scale]
        hh, ww = m.shape
    else:
        hh, ww = h, w
    visited = np.zeros((hh, ww), dtype=bool)
    comps = []
    ys, xs = np.where(m)
    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if visited[sy, sx]:
            continue
        stack = [(sy, sx)]
        visited[sy, sx] = True
        cnt = 0; minx = maxx = sx; miny = maxy = sy
        while stack:
            y, x = stack.pop()
            cnt += 1
            if x < minx: minx = x
            if x > maxx: maxx = x
            if y < miny: miny = y
            if y > maxy: maxy = y
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < hh and 0 <= nx < ww and m[ny, nx] and not visited[ny, nx]:
                    visited[ny, nx] = True
                    stack.append((ny, nx))
        if cnt >= 12:
            comps.append((cnt * scale * scale, minx * scale, miny * scale,
                          min(w, (maxx + 1) * scale), min(h, (maxy + 1) * scale)))
    comps.sort(key=lambda c: -c[0])
    return comps


def guess_target_box(arr: np.ndarray, round_obj: Dict[str, Any], text: str, protect_mask: np.ndarray) -> Tuple[Optional[Tuple[int, int, int, int]], str]:
    """Fallback when case has no explicit bbox: use mentioned old color / position heuristic."""
    h, w = arr.shape[:2]
    lowtext = text.lower()
    # color words in priority: old color words near 'from/原/把...' and generic
    color_order = []
    for k in fu.NAMED_COLORS:
        if len(k) >= 2 and k in lowtext and k not in color_order:
            color_order.append(k)
    # choose first mentioned color as old (e.g. "把蓝色矩形改为绿色" -> blue; "change blue to green" -> blue)
    for cname in color_order:
        color = fu.NAMED_COLORS[cname]
        comps = find_color_components(arr, color)
        if not comps:
            continue
        # filter components mostly covered by protected mask
        valid = []
        for cnt, x0, y0, x1, y1 in comps:
            area = max(1, (x1 - x0) * (y1 - y0))
            if protect_mask[y0:y1, x0:x1].sum() / area > 0.85:
                continue
            valid.append((cnt, x0, y0, x1, y1))
        if not valid:
            continue
        # select by left/right keywords
        if any(k in lowtext for k in ("左", "left")):
            sel = min(valid, key=lambda c: c[1])
        elif any(k in lowtext for k in ("右", "right")):
            sel = max(valid, key=lambda c: c[3])
        elif any(k in lowtext for k in ("上", "top", "upper")):
            sel = min(valid, key=lambda c: c[2])
        elif any(k in lowtext for k in ("下", "bottom", "lower")):
            sel = max(valid, key=lambda c: c[4])
        else:
            sel = valid[0]
        pad = max(2, int(0.06 * max(sel[3] - sel[1], sel[4] - sel[2])))
        box = (max(0, sel[1] - pad), max(0, sel[2] - pad), min(w, sel[3] + pad), min(h, sel[4] + pad))
        return box, "color_component_guess:%s" % cname
    return None, "missing_bbox"


def parse_round_spec(raw: Dict[str, Any], idx: int, case: Dict[str, Any], arr_for_guess: Optional[np.ndarray] = None,
                     protect_mask: Optional[np.ndarray] = None) -> Dict[str, Any]:
    low = {str(k).lower(): v for k, v in raw.items()}
    # nested change details
    change_obj = {}
    for k in ("change", "modification", "edit", "request", "operation_spec", "target_change", "instruction_spec", "effect", "style_change"):
        v = low.get(k)
        if isinstance(v, dict):
            change_obj.update({str(kk).lower(): vv for kk, vv in v.items()})
    def pick(*keys):
        for k in keys:
            if k in low and low[k] is not None: return low[k]
            if k in change_obj and change_obj[k] is not None: return change_obj[k]
        return None
    text_parts = []
    for k in ("instruction", "description", "prompt", "text", "request", "requirement", "change_text",
              "modification", "edit_instruction", "user_instruction", "goal", "intent"):
        v = low.get(k)
        if isinstance(v, str): text_parts.append(v)
        elif isinstance(v, dict):
            for kk in ("description", "text", "instruction", "prompt"):
                if isinstance(v.get(kk), str): text_parts.append(v[kk])
    for k in ("instruction", "description", "text", "prompt", "type", "kind"):
        if isinstance(change_obj.get(k), str): text_parts.append(change_obj[k])
    text = " ".join(text_parts).strip()
    rid = pick("id", "round_id", "step_id", "name", "operation_id") or "r%d" % (idx + 1)
    base = pick("base", "base_version", "base_image", "input_version", "from_version", "base_id",
                "source_version", "based_on", "use_version", "on_version", "input_image")
    out_version = pick("output_version", "version", "output_id", "target_version", "save_as",
                       "result_version", "new_version", "produces", "output_name")
    # target box
    target_val = pick("target", "target_object", "target_region", "region", "object", "roi", "area", "target_box")
    box = None; box_source = None
    if isinstance(target_val, dict):
        lowt = {str(k).lower(): v for k, v in target_val.items()}
        for k in ("bbox", "box", "bounds", "rect", "rectangle", "roi", "region_box", "coordinates", "location"):
            if k in lowt and lowt[k] is not None:
                box = fu.parse_box(lowt[k], 1, 1) if False else fu.parse_box(lowt[k], 10**9, 10**9)
                # normalized parse needs real w/h; defer via raw marker
                box_raw = lowt[k]; break
    if box is None:
        for k in ("bbox", "box", "target_bbox", "target_box", "rect", "rectangle", "bounds", "roi"):
            if low.get(k) is not None:
                box_raw = low[k]; break
    w = arr_for_guess.shape[1] if arr_for_guess is not None else 1
    h = arr_for_guess.shape[0] if arr_for_guess is not None else 1
    box_raw = None
    if isinstance(target_val, dict):
        lowt = {str(k).lower(): v for k, v in target_val.items()}
        for k in ("bbox", "box", "bounds", "rect", "rectangle", "roi", "region", "target_box"):
            if k in lowt and lowt[k] is not None:
                box_raw = lowt[k]; break
        if box_raw is None and any(k in lowt for k in ("x", "x0", "xmin", "left", "center", "width", "w")):
            box_raw = lowt
    if box_raw is None:
        for k in ("bbox", "box", "target_bbox", "target_box", "rect", "rectangle", "bounds", "roi"):
            if low.get(k) is not None:
                box_raw = low[k]; break
        if box_raw is None and any(k in low for k in ("x", "x0", "xmin", "left", "center")):
            box_raw = low
    if box_raw is not None:
        if isinstance(box_raw, dict):
            b = {str(k).lower(): v for k, v in box_raw.items()}
            # if target dict has bbox nested as list, parse_box handles dict with bbox key
            box = fu.parse_box(b, w, h)
        else:
            box = fu.parse_box(box_raw, w, h)
        if box: box_source = "explicit"
    # polygon mask
    poly = pick("polygon", "points", "vertices", "mask", "mask_path")
    mask_path = None; poly_mask = None
    if isinstance(poly, str) and os.path.isfile(poly):
        mask_path = poly
    elif isinstance(poly, str):
        p = resolve_path(poly, os.path.dirname(case.get("__path__", "")) or ".", [])
        if p and os.path.isfile(p): mask_path = p
    if mask_path and arr_for_guess is not None:
        mm = np.array(Image.open(mask_path).convert("L").resize((w, h))) > 127
        poly_mask = mm
    # protection
    prot_val = pick("protected_regions", "protected_areas", "protect", "protected", "keep_unchanged",
                    "preserve", "unchanged_regions", "do_not_modify", "locked_regions",
                    "protected_region", "protected_boxes", "protect_regions")
    # parse protection after w,h known
    # action type
    explicit = str(pick("op", "operation", "action", "edit_type", "change_type", "type", "kind", "category") or "").strip().lower()
    if explicit in ("change_color", "color_change", "recolor", "colour", "color", "paint", "recolour"):
        op = "recolor"
    elif explicit in ("material", "material_change", "texture", "finish", "surface"):
        op = "material"
    elif explicit in ("shape", "shape_change", "reshape", "geometry", "geometric"):
        op = "shape"
    elif explicit in ("replace", "replacement", "swap", "asset_replace", "replace_asset", "replace_image"):
        op = "replace"
    else:
        t = (text + " " + explicit).lower()
        if any(k in t for k in ("替换素材", "替换对象", "替换为", "替换成", "replace with", "swap with", "replacement", "replace the", "replace image", "patch image")):
            op = "replace"
        elif any(k in t for k in ("材质", "材料", "金属", "玻璃", "透明", "半透明", "哑光", "磨砂", "粗糙", "纹理", "木纹", "塑料", "高光",
                                  "material", "metallic", "metal", "glass", "transparent", "matte", "glossy", "rough", "texture", "wood", "plastic")):
            op = "material"
        elif any(k in t for k in ("形状", "外形", "轮廓", "变成圆形", "变成方形", "改成圆形", "改成方形", "改为圆形", "改为方形",
                                  "圆角", "椭圆", "三角", "菱形", "六边形", "星形", "shape", "circle", "square", "rounded", "triangle",
                                  "diamond", "hexagon", "ellipse", "reshape")):
            op = "shape"
        elif any(k in t for k in ("颜色", "换色", "改色", "改成", "改为", "变成", "涂成", "color", "colour", "recolor", "paint", "turn into")):
            # Could be shape "turn into circle" already caught above; material words caught first.
            op = "recolor"
        else:
            op = str(pick("op", "operation", "action", "type") or "recolor").lower()
            if "shape" in op: op = "shape"
            elif "material" in op or "texture" in op: op = "material"
            elif "replace" in op: op = "replace"
            else: op = "recolor"
    # color values
    raw_new_color = pick("new_color", "to_color", "target_color", "color_to", "after_color", "color",
                         "to", "new_value", "value", "fill", "fill_color", "new_fill", "base_color")
    raw_old_color = pick("old_color", "from_color", "current_color", "color_from", "before_color",
                         "from", "original_color", "old_value")
    new_color = fu.parse_color(raw_new_color) if raw_new_color is not None else None
    old_color = fu.parse_color(raw_old_color) if raw_old_color is not None else None
    if new_color is None:
        # parse from text after arrow / 改为 / 变成 / 换成 / to
        patterns = [r"(?:改为|改成|变成|换成|涂成|变为|调成|→|->|=>|\bto\b|\binto\b|\bas\b)\s*([^\s,，。；;.]{1,18})"]
        for pat in patterns:
            for m in re.finditer(pat, text, flags=re.IGNORECASE):
                c = fu.parse_color(m.group(1))
                if c:
                    new_color = c; break
            if new_color: break
        if new_color is None:
            # last named color in text
            found = []
            for k in fu.NAMED_COLORS:
                if len(k) >= 2 or k in ("红", "绿", "蓝", "黄", "橙", "紫", "灰", "黑", "白"):
                    for m in re.finditer(re.escape(k), text, flags=re.IGNORECASE):
                        found.append((m.start(), k))
            found.sort()
            if found:
                new_color = fu.NAMED_COLORS[found[-1][1]]
    if old_color is None:
        # first named color before arrow / 改为 words
        m_arrow = re.search(r"(?:改为|改成|变成|换成|→|->|=>|\bto\b)", text, flags=re.IGNORECASE)
        prefix = text[:m_arrow.start()] if m_arrow else text
        found = []
        for k in fu.NAMED_COLORS:
            if len(k) >= 2 or k in ("红", "绿", "蓝", "黄", "橙", "紫", "灰", "黑", "白"):
                mm = re.search(re.escape(k), prefix, flags=re.IGNORECASE)
                if mm: found.append((mm.start(), k))
        found.sort()
        if found:
            old_color = fu.NAMED_COLORS[found[0][1]]
    # shape
    shape = pick("shape", "shape_type", "to_shape", "target_shape", "new_shape", "geometry", "new_geometry")
    if isinstance(shape, dict):
        shape = shape.get("type") or shape.get("name") or shape.get("value")
    if not shape:
        sh_map = [("rounded_rect", ("圆角矩形", "圆角方形", "rounded rectangle", "rounded rect", "rounded square", "圆角")),
                  ("circle", ("圆形", "圆圈", "正圆", " circle", "变成圆", "改成圆")),
                  ("ellipse", ("椭圆", "ellipse", "oval")),
                  ("triangle", ("三角", "triangle")),
                  ("diamond", ("菱形", "diamond", "rhombus")),
                  ("hexagon", ("六边形", "hexagon")),
                  ("star", ("星形", "五角星", "star")),
                  ("square", ("正方形", "square")),
                  ("rectangle", ("矩形", "长方形", "rectangle", "rect"))]
        lowt = text.lower()
        for name, kws in sh_map:
            if any(k in lowt for k in kws):
                shape = name; break
    if shape:
        shape = str(shape).lower()
    # material
    material = pick("material", "material_type", "to_material", "target_material", "finish", "surface", "texture")
    if isinstance(material, dict):
        material = material.get("type") or material.get("name") or material.get("value")
    if not material:
        lowt = text.lower()
        mat_map = [("metallic", ("金属", "metallic", "metal", "chrome", "steel")),
                   ("glossy", ("亮面", "高光", "glossy", "shiny")),
                   ("matte", ("哑光", "磨砂", "粗糙", "matte", "rough", "rubber")),
                   ("frosted", ("毛玻璃", "磨砂玻璃", "frosted")),
                   ("glass", ("玻璃", "透明", "半透明", "glass", "transparent")),
                   ("wood", ("木纹", "木质", "wood")),
                   ("gradient", ("渐变", "gradient"))]
        for name, kws in mat_map:
            if any(k in lowt for k in kws):
                material = name; break
    # replacement image
    rep_path = None
    for k in ("replacement_image", "replacement_asset", "replacement", "asset", "source_asset",
              "patch_image", "texture_image", "replacement_path", "replace_with_image", "material_image", "asset_path"):
        v = pick(k)
        if v is not None:
            if isinstance(v, dict):
                for kk in ("path", "file", "image", "filename"):
                    if kk in v:
                        p = resolve_asset(v[kk], case)
                        if p: rep_path = p; break
            elif isinstance(v, str):
                p = resolve_asset(v, case)
                if p: rep_path = p
        if rep_path: break
    return {
        "index": idx + 1, "id": str(rid), "base_raw": base, "output_version_raw": out_version,
        "op": op, "text": text, "box": box, "box_source": box_source, "box_raw": box_raw,
        "polygon": pick("polygon", "points", "vertices"), "mask_path": mask_path, "poly_mask": poly_mask,
        "protect_raw": prot_val, "new_color": new_color, "old_color": old_color,
        "shape": shape, "material": material, "replacement_path": rep_path,
        "raw": raw,
    }


def resolve_asset(v: Any, case: Dict[str, Any]) -> Optional[str]:
    if not isinstance(v, str) or not v.strip(): return None
    s = v.strip()
    if os.path.isabs(s) and os.path.isfile(s): return s
    base_dir = os.path.dirname(case.get("__path__", "")) or os.getcwd()
    for p in (os.path.join(base_dir, s), os.path.join(os.path.dirname(base_dir), s), os.path.join(base_dir, os.path.basename(s))):
        if os.path.isfile(p): return os.path.abspath(p)
    if s.lower().endswith(fu.IMAGE_EXTS):
        matches = glob.glob(os.path.join(base_dir, "**", os.path.basename(s)), recursive=True)
        if matches: return os.path.abspath(matches[0])
    return None


def first_round_list(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    low = {str(k).lower(): v for k, v in case.items()}
    for k in ROUND_KEYS:
        v = low.get(k)
        if isinstance(v, list) and v and any(isinstance(x, dict) for x in v):
            return [x for x in v if isinstance(x, dict)]
        if isinstance(v, dict) and any(isinstance(vv, (dict, str, list)) for vv in v.values()):
            # dict keyed by round id, order preserved
            return [vv if isinstance(vv, dict) else {"instruction": str(vv)} for vv in v.values()]
    return [case]


def contract_fields(case: Dict[str, Any]) -> List[str]:
    """Collect field names referenced by output_contract recursively."""
    found: List[str] = []
    def walk(v: Any):
        if isinstance(v, dict):
            for k, vv in v.items():
                kl = str(k).lower()
                if kl in ("type", "format", "description", "required", "note", "notes", "max_files"):
                    if kl == "required" and isinstance(vv, list):
                        for x in vv:
                            if isinstance(x, str): found.append(x)
                    walk(vv) if isinstance(vv, dict) else None
                    continue
                found.append(str(k))
                if isinstance(vv, (dict, list)): walk(vv)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str) and re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", item):
                    found.append(item)
                elif isinstance(item, (dict, list)):
                    walk(item)
    low = {str(k).lower(): v for k, v in case.items()}
    for key in OUTPUT_CONTRACT_KEYS:
        if key in low and low[key] is not None:
            walk(low[key])
    # preserve order unique
    out = []
    for f in found:
        if f not in out: out.append(f)
    return out


def explicit_output_name(case: Dict[str, Any]) -> Optional[str]:
    low = {str(k).lower(): v for k, v in case.items()}
    for k in ("output_image_name", "output_filename", "final_output_filename"):
        v = low.get(k)
        if isinstance(v, str) and v.strip(): return os.path.basename(v.strip())
    contract = low.get("output_contract") or low.get("contract") or low.get("outputs") or low.get("deliverables")
    def walk(v):
        if isinstance(v, dict):
            for k, vv in v.items():
                kl = str(k).lower()
                if kl in ("filename", "file", "name", "path") and isinstance(vv, str) and vv.lower().endswith(fu.IMAGE_EXTS):
                    if any(t in vv.lower() for t in ("final", "modified", "edited", "output", "result")):
                        return os.path.basename(vv)
                r = walk(vv)
                if r: return r
        elif isinstance(v, list):
            for it in v:
                r = walk(it)
                if r: return r
        return None
    return walk(contract)


def resolve_contract_target(name: str, info: Dict[str, Any], output_dir: str) -> Any:
    n = name.lower()
    if any(k in n for k in ("comparison", "before_after", "beforeafter")):
        return info["comparison_rel"]
    if any(k in n for k in ("change_log", "change_record", "modification_record", "edit_log", "changelog", "record", "log", "changes", "history")):
        if "version" in n: return info["version_history"]
        return info["log_rel"]
    if any(k in n for k in ("version", "intermediate", "round_images")):
        return info["version_history"]
    if any(k in n for k in ("image", "figure", "output", "result_file", "modified", "final")):
        return info["final_rel"]
    if any(k in n for k in ("check", "verif", "audit", "valid", "preservation", "integrity")):
        return info["checks"]
    if any(k in n for k in ("round", "step", "modification", "edit", "operation")) and not any(k in n for k in ("image", "log", "record", "file")):
        return info["rounds"]
    if "file" in n or "path" in n or "url" in n:
        return info["final_rel"]
    if n in ("summary", "description", "overview"):
        return info["summary"]
    return info["final_rel"]


def main():
    ap = argparse.ArgumentParser(description="G03 local edit with version protection")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--edits", default=None, help="explicit edits.json plan")
    ap.add_argument("--inspect", action="store_true")
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    input_dir = os.path.abspath(args.input)
    output_dir = os.path.abspath(args.output)
    case_path, case = find_case_json(input_dir)
    if case is None:
        case = {}
    case = dict(case)
    case["__path__"] = case_path or os.path.join(input_dir, "case.json")
    images = find_all_images(input_dir)
    version_map = build_version_map(case, input_dir, images)
    original_path = version_map.get("original") or version_map.get("v0")
    plan_rounds: List[Dict[str, Any]] = []
    plan_mode = "auto"
    if args.edits:
        plan = load_json(args.edits)
        if isinstance(plan, dict):
            rlist = None
            for k in ("rounds", "operations", "edits", "modifications", "steps"):
                if isinstance(plan.get(k), list): rlist = plan[k]; break
            if rlist is None: rlist = [plan]
        elif isinstance(plan, list):
            rlist = plan
        else:
            rlist = []
        plan_rounds = [r for r in rlist if isinstance(r, dict)]
        plan_mode = "edits.json"
    else:
        plan_rounds = first_round_list(case)
    # top-level protected regions in case
    case_low = {str(k).lower(): v for k, v in case.items()}
    top_protect_raw = None
    for k in ("protected_regions", "protected_areas", "protect", "protected", "keep_unchanged", "preserve",
              "unchanged_regions", "do_not_modify", "locked_regions"):
        if case_low.get(k) is not None:
            top_protect_raw = case_low[k]; break
    inspect_rounds = []
    for i, r in enumerate(plan_rounds):
        if not original_path:
            break
        # parse widths using original for summary only
        oarr, _, _ = fu.load_rgb(original_path)
        h, w = oarr.shape[:2]
        prot_mask, _ = masks_from_regions(r.get("protected_regions") or r.get("protect") or r.get("keep_unchanged"), w, h) if not args.edits else (np.zeros((h, w), bool), [])
        # For inspect, just summarize raw
        if args.inspect:
            lowr = {str(k).lower(): v for k, v in r.items()}
            inspect_rounds.append({
                "index": i + 1, "keys": list(r.keys()),
                "id": lowr.get("id") or lowr.get("round_id") or ("r%d" % (i + 1)),
                "base": lowr.get("base_version") or lowr.get("base") or lowr.get("base_image") or lowr.get("input_version"),
                "op": lowr.get("op") or lowr.get("operation") or lowr.get("action") or lowr.get("type"),
                "text": (lowr.get("instruction") or lowr.get("description") or lowr.get("text") or "")[:160] if isinstance(lowr.get("instruction") or lowr.get("description") or lowr.get("text") or "", str) else "",
                "bbox": lowr.get("bbox") or (lowr.get("target") or {}).get("bbox") if isinstance(lowr.get("target"), dict) else lowr.get("bbox"),
            })
    if args.inspect:
        out = {
            "input_dir": input_dir, "case_json": case_path, "images_found": [os.path.relpath(p, input_dir) for p in images],
            "version_aliases": {k: os.path.relpath(v, input_dir) for k, v in sorted(version_map.items())},
            "original_image": os.path.relpath(original_path, input_dir) if original_path else None,
            "rounds_found": len(plan_rounds), "rounds": inspect_rounds,
            "output_contract_fields": contract_fields(case),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return
    if not original_path:
        print(json.dumps({"error": "no input image found", "input_dir": input_dir}, ensure_ascii=False))
        sys.exit(2)
    os.makedirs(output_dir, exist_ok=True)
    versions_dir = os.path.join(output_dir, "versions")
    os.makedirs(versions_dir, exist_ok=True)
    work_dir = os.path.join(os.path.dirname(output_dir), "work")
    os.makedirs(work_dir, exist_ok=True)

    # saved output versions alias map
    saved_version_paths: Dict[str, str] = {}
    input_version_aliases = set(version_map.keys())
    max_input_v = 0
    for k in input_version_aliases:
        mm = re.fullmatch(r"v(\d+)", k)
        if mm:
            max_input_v = max(max_input_v, int(mm.group(1)))
    next_v_num = max(max_input_v + 1, 1)

    def register_version(label: str, path: str, idx: int):
        aliases = [label, r"r%d" % idx, "round%d" % idx, "round_%d" % idx, "step%d" % idx,
                   "stage%d" % idx, "after_round%d" % idx, "after_r%d" % idx]
        stem = os.path.splitext(os.path.basename(label))[0].lower()
        v_alias = "v%d" % idx
        # Only bind legacy v{idx} alias when it does not shadow an input snapshot.
        if v_alias not in input_version_aliases or v_alias == stem:
            aliases.append(v_alias)
        for a in aliases:
            if a:
                s = str(a).strip().lower()
                saved_version_paths[s] = path
                saved_version_paths[os.path.basename(s)] = path
                saved_version_paths[os.path.splitext(os.path.basename(s))[0]] = path

    version_records: List[Dict[str, Any]] = []
    round_records: List[Dict[str, Any]] = []
    prev_output_path: Optional[str] = original_path
    prev_version_label = "v0"
    prev_changed_masks: List[Tuple[str, np.ndarray, np.ndarray, str]] = []  # (round id, mask, prev_before_arr? no, store path)
    all_preserved = True
    all_protected_ok = True
    all_outside_zero = True
    original_arr, orig_mode, orig_dpi = fu.load_rgb(original_path)
    H, W = original_arr.shape[:2]
    version_records.append({"version": "v0", "role": "original", "path": os.path.relpath(original_path, input_dir),
                            "sha256": fu.sha256_file(original_path), "width": W, "height": H})

    for i, raw_r in enumerate(plan_rounds):
        idx = i + 1
        # base resolution
        if plan_mode == "edits.json":
            lowr = {str(k).lower(): v for k, v in raw_r.items()}
            base_raw = lowr.get("base") or lowr.get("base_version") or lowr.get("base_image") or lowr.get("input_version")
            out_raw = lowr.get("output_version") or lowr.get("version") or lowr.get("output")
            rid = str(lowr.get("id") or lowr.get("round_id") or ("r%d" % idx))
            base_path, base_reason = resolve_base(base_raw, {**version_map, **saved_version_paths}, original_path, prev_output_path, input_dir, images)
            # merge edits spec into expected simple fields
            raw_r = dict(raw_r)
            raw_r.setdefault("id", rid)
            raw_r.setdefault("base_version", base_raw)
            raw_r.setdefault("output_version", out_raw)
            # target could be bbox directly
            if "bbox" in lowr and "target" not in lowr:
                raw_r["target"] = {"bbox": lowr["bbox"]}
            if "target_box" in lowr and "target" not in lowr:
                raw_r["target"] = {"bbox": lowr["target_box"]}
            spec = parse_round_spec(raw_r, i, case)
            spec["output_version_raw"] = out_raw
            # protect may be specified as boxes
            if "protected_boxes" in lowr or "protect_boxes" in lowr or "protect" in lowr:
                spec["protect_raw"] = lowr.get("protected_regions") or lowr.get("protected_boxes") or lowr.get("protect_boxes") or lowr.get("protect")
            if "polygon" in lowr or "points" in lowr:
                spec["polygon"] = lowr.get("polygon") or lowr.get("points")
            if "mask_path" in lowr:
                spec["mask_path"] = lowr["mask_path"]
        else:
            spec = parse_round_spec(raw_r, i, case)
            rid = str(spec.get("id") or ("r%d" % idx))
            base_path, base_reason = resolve_base(spec["base_raw"], {**version_map, **saved_version_paths}, original_path, prev_output_path, input_dir, images)
            if spec.get("replacement_path") is None and args.edits:
                for rk in ("replacement_image", "replacement_asset", "replacement", "asset", "texture_image", "patch_image"):
                    rv = raw_r.get(rk)
                    if isinstance(rv, str) and rv.strip():
                        cand = rv.strip()
                        if not os.path.isabs(cand):
                            for cand2 in (os.path.join(os.path.dirname(os.path.abspath(args.edits)), cand),
                                          os.path.join(input_dir, cand), os.path.join(input_dir, os.path.basename(cand))):
                                if os.path.isfile(cand2):
                                    spec["replacement_path"] = os.path.abspath(cand2); break
                        if spec.get("replacement_path"): break
        # If base is numeric index in original list
        if base_path is None:
            base_path, base_reason = resolve_base(spec["base_raw"], version_map, original_path, prev_output_path, input_dir, images)
        if base_path is None:
            base_path = prev_output_path
            base_reason += ";fallback_previous_output"
        base_arr, base_mode, base_dpi = fu.load_rgb(base_path)
        h, w = base_arr.shape[:2]
        # protection masks (round + top-level)
        prot_mask = np.zeros((h, w), dtype=bool)
        protect_records = []
        pr, pr_rec = masks_from_regions(spec.get("protect_raw"), w, h)
        prot_mask |= pr; protect_records.extend(pr_rec)
        tp, tprec = masks_from_regions(top_protect_raw, w, h)
        if tp.any():
            # top-level protection applies to all rounds (only if not explicitly redrawing that same target? always enforce protection per task requirement)
            prot_mask |= tp
        # polygon / mask path
        edit_poly_mask = None
        if spec.get("poly_mask") is not None and spec["poly_mask"].shape == (h, w):
            edit_poly_mask = spec["poly_mask"]
        elif spec.get("mask_path"):
            mp = spec["mask_path"] if os.path.isfile(spec["mask_path"]) else resolve_asset(spec["mask_path"], case)
            if mp:
                edit_poly_mask = np.array(Image.open(mp).convert("L").resize((w, h))) > 127
        elif spec.get("polygon"):
            poly = spec["polygon"]
            if isinstance(poly, dict):
                lowp = {str(k).lower(): v for k, v in poly.items()}
                poly = lowp.get("polygon") or lowp.get("points") or lowp.get("vertices")
            if isinstance(poly, list) and len(poly) >= 3:
                edit_poly_mask = fu.polygon_mask(poly, w, h, normalized=False)
        box = spec.get("box")
        # If target box provided as normalized and parsed with 1 earlier? parse_round_spec got arr_for_guess None => w=1,h=1; reparsing with true dims needed.
        if box is None and spec.get("box_raw") is not None:
            box = fu.parse_box(spec["box_raw"], w, h)
        if box is None and edit_poly_mask is None:
            box, guess_reason = guess_target_box(base_arr, raw_r, spec["text"], prot_mask)
            spec["box_source"] = guess_reason
        if box is None and edit_poly_mask is None:
            # final fallback: central 60% minus protection
            mx, my = int(w * 0.2), int(h * 0.2)
            box = (mx, my, w - mx, h - my)
            spec["box_source"] = "fallback_center"
        if box is None and edit_poly_mask is not None:
            ys, xs = np.where(edit_poly_mask)
            if len(xs):
                box = (max(0, int(xs.min()) - 2), max(0, int(ys.min()) - 2), min(w, int(xs.max()) + 3), min(h, int(ys.max()) + 3))
            else:
                box = (0, 0, w, h)
        # clamp box
        x0, y0, x1, y1 = max(0, min(w - 1, box[0])), max(0, min(h - 1, box[1])), max(1, min(w, box[2])), max(1, min(h, box[3]))
        box = (x0, y0, x1, y1)
        # If polygon mask exists, crop box can still be used as allowed region; recolor restricted to poly mask if given.
        if edit_poly_mask is not None:
            allowed_mask = edit_poly_mask & ~prot_mask
        else:
            allowed_mask = np.zeros((h, w), bool)
            allowed_mask[y0:y1, x0:x1] = True
            allowed_mask &= ~prot_mask
        # replacement image
        rep_arr = None
        if spec.get("replacement_path") and os.path.isfile(spec["replacement_path"]):
            try:
                rep_arr, _, _ = fu.load_rgb(spec["replacement_path"])
            except Exception:
                rep_arr = None
        # apply op
        op = spec["op"]
        if op == "recolor":
            new_color = spec.get("new_color")
            if new_color is None:
                # default modest hue shift if no color specified (avoid crash)
                bg, _ = fu.estimate_background(base_arr, box)
                old, _ = fu.dominant_foreground_color(base_arr, box, bg)
                new_color = (int(255 - old[0]), int(255 - old[1]), int(255 - old[2]))
                spec["new_color_defaulted"] = True
            if edit_poly_mask is not None:
                # Apply recolor inside box then restrict outside polygon by compositing via allowed mask
                tmp, _, meta = fu.recolor(base_arr, box, new_color, old_color=spec.get("old_color"), protect_mask=prot_mask)
                out_arr, _ = fu.composite_with_mask(base_arr, tmp, edit_poly_mask & ~prot_mask)
                meta["changed_pixels"] = int(np.any(out_arr != base_arr, axis=2).sum())
                meta["mask_pixels"] = int(allowed_mask.sum())
                meta["polygon_restricted"] = True
            else:
                out_arr, obj_mask, meta = fu.recolor(base_arr, box, new_color, old_color=spec.get("old_color"), protect_mask=prot_mask)
                # allowed region: support of edit = bbox minus protect; ensure outside box untouched
                out_arr = np.where(allowed_mask[..., None], out_arr, base_arr)
        elif op == "material":
            mat = spec.get("material") or "glossy"
            # optional base color from new_color
            base_col = spec.get("new_color") or spec.get("old_color")
            if edit_poly_mask is not None:
                tmp, _, meta = fu.material_edit(base_arr, box, mat, base_color=base_col, replacement_arr=rep_arr,
                                                old_color=spec.get("old_color"), protect_mask=prot_mask)
                out_arr, _ = fu.composite_with_mask(base_arr, tmp, edit_poly_mask & ~prot_mask)
                meta["changed_pixels"] = int(np.any(out_arr != base_arr, axis=2).sum())
                meta["polygon_restricted"] = True
            else:
                out_arr, obj_mask, meta = fu.material_edit(base_arr, box, mat, base_color=base_col, replacement_arr=rep_arr,
                                                           old_color=spec.get("old_color"), protect_mask=prot_mask)
                out_arr = np.where(allowed_mask[..., None], out_arr, base_arr)
        elif op in ("shape", "replace"):
            shape = spec.get("shape") or ("replacement_asset" if rep_arr is not None else "rounded_rect")
            fill = spec.get("new_color") or spec.get("old_color")
            # outline derived from fill darker if not provided
            outline = None
            if fill:
                outline = (max(0, int(fill[0] * 0.55)), max(0, int(fill[1] * 0.55)), max(0, int(fill[2] * 0.55)))
            if edit_poly_mask is not None:
                # build shape in box then restrict to polygon allowed mask plus removed old object? allowed polygon includes old object & new shape
                tmp, _, meta = fu.shape_edit(base_arr, box, shape, fill_color=fill, outline_color=outline,
                                             protect_mask=prot_mask, replacement_arr=rep_arr if op == "replace" else rep_arr)
                out_arr, _ = fu.composite_with_mask(base_arr, tmp, edit_poly_mask & ~prot_mask)
                meta["changed_pixels"] = int(np.any(out_arr != base_arr, axis=2).sum())
                meta["polygon_restricted"] = True
            else:
                out_arr, shape_mask, meta = fu.shape_edit(base_arr, box, shape, fill_color=fill, outline_color=outline,
                                                          protect_mask=prot_mask, replacement_arr=rep_arr if op == "replace" else rep_arr)
                out_arr = np.where(allowed_mask[..., None], out_arr, base_arr)
        else:
            # unknown op fallback: recolor using new color
            new_color = spec.get("new_color") or (200, 80, 80)
            out_arr, obj_mask, meta = fu.recolor(base_arr, box, new_color, old_color=spec.get("old_color"), protect_mask=prot_mask)
            out_arr = np.where(allowed_mask[..., None], out_arr, base_arr)
        # enforce exact protection and outside invariance
        out_arr = np.where(prot_mask[..., None], base_arr, out_arr)
        out_arr = np.where(allowed_mask[..., None], out_arr, base_arr)
        # pixel-level audits
        diff = np.any(out_arr != base_arr, axis=2)
        outside_diff = int(np.any(out_arr[~allowed_mask] != base_arr[~allowed_mask], axis=1).sum()) if (~allowed_mask).any() else 0
        protected_diff = int(np.any(out_arr[prot_mask] != base_arr[prot_mask], axis=1).sum()) if prot_mask.any() else 0
        changed_pixels = int(diff.sum())
        if changed_pixels:
            ys, xs = np.where(diff)
            changed_bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        else:
            changed_bbox = None
        # output version label
        out_label_raw = spec.get("output_version_raw") or raw_r.get("output_version") or raw_r.get("version")
        if out_label_raw:
            out_label = str(out_label_raw).strip()
        else:
            out_label = "v%d" % next_v_num
            next_v_num += 1
        if not out_label.lower().endswith(fu.IMAGE_EXTS) and not re.match(r"^[A-Za-z0-9_.-]+$", out_label):
            out_label = "v%d" % next_v_num
            next_v_num += 1
        out_filename = out_label if out_label.lower().endswith(fu.IMAGE_EXTS) else out_label + ".png"
        out_path = os.path.join(versions_dir, out_filename)
        fu.save_like(out_arr, out_path, dpi=base_dpi or orig_dpi)
        register_version(out_label, out_path, idx)
        register_version(rid, out_path, idx)
        # previous edits preservation check: previously changed pixels outside the current target must stay intact.
        preserved = True
        preserved_details = []
        for pr_id, pr_mask, pr_base_arr, pr_output_arr, pr_out_path in prev_changed_masks:
            prev_outside = pr_mask & ~allowed_mask
            if prev_outside.any() and pr_output_arr is not None:
                keep = float(np.all(out_arr[prev_outside] == pr_output_arr[prev_outside], axis=1).mean())
                if keep < 0.999:
                    preserved = False
                preserved_details.append({"from_round": pr_id, "checked_pixels_outside_current_target": int(prev_outside.sum()),
                                          "retained_ratio": round(keep, 5)})
            overlap = pr_mask & allowed_mask
            if overlap.any():
                preserved_details.append({"from_round": pr_id, "overlap_with_current_target_pixels": int(overlap.sum()),
                                          "note": "overlap intentionally re-edited by current target"})
        if prev_output_path == base_path:
            # Previous confirmed version is the direct base: outside current target it must equal previous output exactly.
            outside_prev = ~allowed_mask
            direct_keep = bool(np.array_equal(out_arr[outside_prev], base_arr[outside_prev])) if outside_prev.any() else True
            if not direct_keep:
                preserved = False
        all_preserved = all_preserved and preserved
        all_protected_ok = all_protected_ok and protected_diff == 0
        all_outside_zero = all_outside_zero and outside_diff == 0
        # comparison per round
        comp = fu.make_comparison(base_arr, out_arr, labels=("Before (%s)" % os.path.basename(base_path), "After (%s)" % out_label))
        comp_name = "comparison_%s.png" % re.sub(r"[^A-Za-z0-9_-]", "_", str(rid))
        comp_path = os.path.join(output_dir, comp_name)
        comp.save(comp_path)
        rec = {
            "round": idx, "id": str(rid), "op": op,
            "instruction": spec.get("text") or raw_r.get("instruction") or raw_r.get("description") or "",
            "base_version": base_reason, "base_source_requested": spec.get("base_raw"),
            "base_file": os.path.relpath(base_path, input_dir) if base_path.startswith(input_dir) else base_path,
            "base_sha256": fu.sha256_file(base_path),
            "output_version": out_label,
            "output_file": os.path.relpath(out_path, output_dir),
            "target": {"bbox": list(box), "source": spec.get("box_source") or "explicit",
                       "polygon_mask_used": edit_poly_mask is not None},
            "operation": {k: v for k, v in meta.items() if k not in ("old_color", "new_color", "fill_color", "outline_color", "base_color")},
            "colors": {"old": spec.get("old_color"), "new": spec.get("new_color")},
            "shape": spec.get("shape"), "material": spec.get("material"),
            "replacement_asset": os.path.basename(spec["replacement_path"]) if spec.get("replacement_path") else None,
            "protected_regions": protect_records,
            "preserved_regions_rule": "protected mask forced to base pixels",
            "diff": {"changed_pixels": changed_pixels,
                     "changed_ratio_of_image": round(changed_pixels / float(h * w), 5),
                     "changed_bbox": changed_bbox,
                     "outside_allowed_changed_pixels": outside_diff,
                     "protected_changed_pixels": protected_diff},
            "comparison_image": comp_name,
            "preservation_details": preserved_details,
            "checks": {"protected_regions_unchanged": protected_diff == 0,
                       "outside_target_changed_pixels": outside_diff,
                       "previous_confirmed_changes_preserved": preserved,
                       "pixel_difference_not_zero": changed_pixels > 0},
        }
        round_records.append(rec)
        # store state for later preserved audit
        prev_changed_masks.append((str(rid), diff.copy(), base_arr.copy(), out_arr.copy(), out_path))
        prev_output_path = out_path
        prev_version_label = out_label
        version_records.append({"version": out_label, "round": idx, "id": str(rid), "role": "round_output",
                                "path": os.path.relpath(out_path, output_dir), "sha256": fu.sha256_file(out_path),
                                "width": w, "height": h, "base_version": base_reason,
                                "changed_pixels_vs_base": changed_pixels})
        saved_version_paths[out_label.lower()] = out_path

    if not round_records:
        # copy original as final so output is never empty
        os.makedirs(output_dir, exist_ok=True)
        final_path = os.path.join(output_dir, "final_edited.png")
        fu.save_like(original_arr, final_path, dpi=orig_dpi)
        final_arr = original_arr
        final_label = "v0"
    else:
        final_path = prev_output_path
        final_arr, _, _ = fu.load_rgb(final_path)
        final_label = prev_version_label

    # Final main output copy with canonical name + explicit contract filename if any
    final_name = "final_edited.png"
    final_out_path = os.path.join(output_dir, final_name)
    fu.save_like(final_arr, final_out_path, dpi=orig_dpi)
    explicit_name = explicit_output_name(case)
    final_rel = final_name
    if explicit_name and explicit_name.lower() != final_name.lower():
        explicit_path = os.path.join(output_dir, explicit_name)
        fu.save_like(final_arr, explicit_path, dpi=orig_dpi)
        final_rel = explicit_name
    # Also copy final to final_image.png for common contract naming (text files only, images extra okay)
    alt_final = os.path.join(output_dir, "modified_image.png")
    if final_rel.lower() != "modified_image.png" and not os.path.exists(alt_final):
        fu.save_like(final_arr, alt_final, dpi=orig_dpi)

    # Before/after comparison overall
    base0_arr, _, _ = fu.load_rgb(original_path)
    overall_comp = fu.make_comparison(base0_arr, final_arr, labels=("Before (original)", "After (%s)" % final_label))
    comp_name = "before_after.png"
    overall_comp.save(os.path.join(output_dir, comp_name))
    # final diff heatmap/overlay (optional evidence)
    final_diff = np.any(final_arr != base0_arr, axis=2)
    overlay = base0_arr.copy().astype(float)
    overlay[final_diff] = overlay[final_diff] * 0.35 + np.array([255, 40, 40]) * 0.65
    Image.fromarray(np.clip(np.round(overlay), 0, 255).astype(np.uint8), "RGB").save(os.path.join(output_dir, "changed_pixels_overlay.png"))

    checks = {
        "all_rounds_applied": len(round_records) == len(plan_rounds),
        "rounds_planned": len(plan_rounds), "rounds_applied": len(round_records),
        "all_rounds_changed_pixels_nonzero": all(r["diff"]["changed_pixels"] > 0 for r in round_records) if round_records else False,
        "protected_regions_unchanged": bool(all_protected_ok),
        "outside_target_changed_pixels": 0 if all_outside_zero else 1,
        "previous_confirmed_changes_preserved": bool(all_preserved),
        "final_image_exists": os.path.isfile(os.path.join(output_dir, final_rel)),
        "final_differs_from_original": bool(np.any(final_arr != base0_arr)) if round_records else False,
        "final_size_matches_original": bool(final_arr.shape == original_arr.shape),
    }
    summary = "%d round(s) applied on %dx%d image; final=%s; protected-clean=%s; previous-preserved=%s." % (
        len(round_records), W, H, final_label, checks["protected_regions_unchanged"], checks["previous_confirmed_changes_preserved"])

    # Write change log files
    change_log = {
        "case_id": case.get("case_id") or case.get("id") or os.path.basename(input_dir.rstrip("/\\")),
        "task_type": "local_object_edit_with_version_protection",
        "original_image": os.path.relpath(original_path, input_dir),
        "final_image": final_rel,
        "final_version": final_label,
        "comparison_image": comp_name,
        "rounds": round_records,
        "checks": checks,
        "summary": summary,
    }
    log_json = "change_log.json"
    dump_json(os.path.join(output_dir, log_json), change_log)
    with open(os.path.join(output_dir, "change_log.csv"), "w", encoding="utf-8", newline="") as f:
        wcsv = csv.writer(f)
        wcsv.writerow(["round", "id", "op", "base_version", "output_version", "bbox", "changed_pixels",
                       "outside_allowed_changed", "protected_changed", "previous_preserved", "comparison_image"])
        for r in round_records:
            wcsv.writerow([r["round"], r["id"], r["op"], r["base_version"], r["output_version"],
                           r["target"]["bbox"], r["diff"]["changed_pixels"], r["diff"]["outside_allowed_changed_pixels"],
                           r["diff"]["protected_changed_pixels"], r["checks"]["previous_confirmed_changes_preserved"],
                           r["comparison_image"]])
    md = ["# 局部修改与连续版本保护记录", "", summary, "",
          "| 轮次 | 操作 | 底图版本 | 输出版本 | 目标框 | 改动像素 | 保护区域改动 | 框外改动 | 此前修改保留 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in round_records:
        md.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            r["round"], r["op"], r["base_version"], r["output_version"], r["target"]["bbox"],
            r["diff"]["changed_pixels"], r["diff"]["protected_changed_pixels"],
            r["diff"]["outside_allowed_changed_pixels"], r["checks"]["previous_confirmed_changes_preserved"]))
    md += ["", "每轮输出均另存为新文件，不覆盖任何旧版本；最终图由最后一轮指定底图链式生成。"]
    with open(os.path.join(output_dir, "change_log.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")

    # version_history structured
    version_history = [{
        "version": v["version"], "role": v.get("role"), "path": v.get("path"),
        "sha256": v.get("sha256"), "round": v.get("round"),
    } for v in version_records]

    result = {
        "case_id": change_log["case_id"],
        "task_type": "local_object_edit_with_version_protection",
        "modified_image": final_rel,
        "output_image": final_rel,
        "final_image": final_rel,
        "final_version": final_label,
        "original_image": os.path.relpath(original_path, input_dir),
        "comparison_image": comp_name,
        "before_after_image": comp_name,
        "change_log": log_json,
        "modification_record": "change_log.md",
        "change_log_csv": "change_log.csv",
        "version_history": version_history,
        "versions": version_history,
        "rounds": round_records,
        "checks": checks,
        "summary": summary,
        "warnings": [] if checks["all_rounds_changed_pixels_nonzero"] and checks["protected_regions_unchanged"] and checks["previous_confirmed_changes_preserved"] else [
            "Some check is false; inspect change_log.json before submission."],
    }
    # Map output_contract fields
    cfields = contract_fields(case)
    info = {"final_rel": final_rel, "comparison_rel": comp_name, "log_rel": log_json,
            "version_history": version_history, "rounds": round_records, "checks": checks, "summary": summary}
    mapped = {}
    for name in cfields:
        if name in result: continue
        mapped[name] = resolve_contract_target(name, info, output_dir)
    if mapped:
        result["contract_fields"] = mapped
        for k, v in mapped.items():
            if k not in result:
                result[k] = v
    # Also if contract asks nested "outputs": {"modified_image": {...}} result already top-level keys cover names.
    dump_json(os.path.join(output_dir, "result.json"), result)
    # manifest
    files = []
    for p in sorted(glob.glob(os.path.join(output_dir, "**", "*"), recursive=True)):
        if os.path.isfile(p):
            files.append({"path": os.path.relpath(p, output_dir).replace("\\", "/"), "bytes": os.path.getsize(p)})
    dump_json(os.path.join(output_dir, "manifest.json"), {"files": files, "summary": summary,
                                                          "checks": checks, "mode": plan_mode})
    print(json.dumps({"ok": True, "output_dir": output_dir, "final_image": result["modified_image"],
                      "rounds": len(round_records), "checks": checks, "summary": summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
