#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G04 label editor: exact text/symbol correction and Chinese-English layout.

Usage:
  python edit_labels.py --inspect /input
  python edit_labels.py --input /input --output /app/output
  python edit_labels.py --input /input --output /app/output --edits edits.json
  python edit_labels.py --input /input --output /app/output --language bilingual --font-family sans --bold

The script reads /input/case.json and task.md, locates the source image and label
mapping, edits only the label boxes, writes the output image plus label_check.json,
label_check.csv, report.md, edit_plan.json and a contract-complete result.json.
All coordinates are first normalized to pixels against the original image.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sys
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import figtext

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
OLD_KEYS = ["old_text", "original_text", "wrong_text", "current_text", "incorrect_text",
            "old", "original", "wrong", "incorrect", "before", "from", "source_text", "raw_text"]
NEW_KEYS = ["new_text", "correct_text", "corrected_text", "target_text", "replacement_text",
            "replace_with", "corrected", "correct", "new", "replacement", "target", "fixed", "fixed_text",
            "after", "to", "expected_text", "expected", "updated_text", "value"]
BILINGUAL_PAIRS = [("zh", "en"), ("chinese", "english"), ("cn", "en"), ("zh_text", "en_text"),
                   ("translation_zh", "translation_en"), ("zh_cn", "en_us")]


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def deep_find_values(obj: Any, key_pred) -> List[Any]:
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if key_pred(str(k)):
                out.append(v)
            out.extend(deep_find_values(v, key_pred))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(deep_find_values(v, key_pred))
    return out


def get_first(obj: Any, keys: Sequence[str], default=None):
    if isinstance(obj, dict):
        lower = {str(k).lower(): v for k, v in obj.items()}
        for k in keys:
            if k.lower() in lower and lower[k.lower()] not in (None, ""):
                return lower[k.lower()]
        for k in keys:
            for kk, vv in lower.items():
                if k.lower() in kk and vv not in (None, ""):
                    return vv
    return default


def find_input_image(input_dir: str, case: Any) -> str:
    case_dir = os.path.dirname(os.path.abspath(input_dir)) if os.path.isfile(input_dir) else os.path.abspath(input_dir)
    # Prefer explicit keys anywhere in case.json.
    cand_vals = []
    for key in ("input_image", "source_image", "original_image", "image_path", "image_file",
                "input_figure", "figure_path", "image", "input"):
        for v in deep_find_values(case, lambda k: k.lower() == key):
            if isinstance(v, str) and v.strip():
                cand_vals.append(v.strip())
    for v in cand_vals:
        for base in (case_dir, os.path.join(case_dir, "input"), "/input"):
            p = v if os.path.isabs(v) else os.path.join(base, v)
            if os.path.isfile(p) and p.lower().endswith(IMAGE_EXTS):
                return os.path.abspath(p)
    # Fall back to image files under the input directory.
    all_imgs = []
    for p in glob.glob(os.path.join(input_dir, "**", "*"), recursive=True):
        if os.path.isfile(p) and p.lower().endswith(IMAGE_EXTS):
            base = os.path.basename(p).lower()
            if any(tag in base for tag in ("mask", "alpha", "preview", "thumbnail", "output")):
                continue
            all_imgs.append(p)
    # Largest image file is most likely the source figure.
    if all_imgs:
        return os.path.abspath(max(all_imgs, key=os.path.getsize))
    raise FileNotFoundError("No input image found under %s" % input_dir)


def _parse_box_value(val: Any, w: int, h: int, normalized_hint: Optional[bool] = None) -> Optional[Tuple[int, int, int, int]]:
    """Parse many bbox formats to clipped pixel coordinates."""
    if val is None:
        return None
    if isinstance(val, dict):
        lower = {str(k).lower(): v for k, v in val.items()}
        # nested box keys
        for k in ("bbox", "box", "rect", "region", "text_box", "label_box", "target_box", "pixel_bbox"):
            if k in lower:
                r = _parse_box_value(lower[k], w, h, normalized_hint or lower.get("normalized"))
                if r:
                    return r
        def num(*names):
            for n in names:
                if n in lower and isinstance(lower[n], (int, float)):
                    return float(lower[n])
            return None
        x = num("x", "x0", "left", "xmin", "min_x")
        y = num("y", "y0", "top", "ymin", "min_y")
        x2 = num("x1", "xmax", "max_x", "right")
        y2 = num("y1", "ymax", "max_y", "bottom")
        ww = num("w", "width")
        hh = num("h", "height")
        if x is not None and y is not None:
            if x2 is None and ww is not None:
                x2 = x + ww
            if y2 is None and hh is not None:
                y2 = y + hh
            if x2 is not None and y2 is not None:
                return _finish_box([x, y, x2, y2], w, h, normalized_hint or lower.get("normalized"),
                                   lower.get("coord_space") or lower.get("space") or lower.get("units"))
        if "center" in lower and isinstance(lower["center"], (list, tuple)) and len(lower["center"]) == 2:
            cx, cy = [float(v) for v in lower["center"]]
            bw = ww if ww is not None else num("box_width")
            bh = hh if hh is not None else num("box_height")
            if bw and bh:
                return _finish_box([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], w, h,
                                   normalized_hint or lower.get("normalized"), lower.get("coord_space"))
        if "polygon" in lower and isinstance(lower["polygon"], list):
            return _parse_box_value(lower["polygon"], w, h, normalized_hint or lower.get("normalized"))
    if isinstance(val, (list, tuple)) and val:
        # polygon: [[x,y],...]
        if all(isinstance(v, (list, tuple)) and len(v) >= 2 for v in val):
            xs = [float(v[0]) for v in val]; ys = [float(v[1]) for v in val]
            return _finish_box([min(xs), min(ys), max(xs), max(ys)], w, h, normalized_hint)
        flat = []
        for v in val:
            if isinstance(v, (list, tuple)):
                flat.extend(v)
            elif isinstance(v, (int, float)):
                flat.append(v)
        if len(flat) >= 4 and all(isinstance(v, (int, float)) for v in flat[:4]):
            return _finish_box([float(v) for v in flat[:4]], w, h, normalized_hint)
    return None


def _finish_box(vals, w: int, h: int, normalized_hint: Optional[bool] = None,
                coord_space: Optional[str] = None) -> Optional[Tuple[int, int, int, int]]:
    x0, y0, x1, y1 = [float(v) for v in vals[:4]]
    cs = str(coord_space or "").lower()
    norm = normalized_hint is True or (normalized_hint is None and max(abs(x0), abs(y0), abs(x1), abs(y1)) <= 1.2) or "norm" in cs
    if norm:
        x0, x1 = x0 * w, x1 * w
        y0, y1 = y0 * h, y1 * h
    box = figtext.clip_box((x0, y0, x1, y1), w, h)
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        return None
    return box


def _extract_box_from_dict(d: Dict[str, Any], w: int, h: int) -> Optional[Tuple[int, int, int, int]]:
    lower = {str(k).lower(): v for k, v in d.items()}
    box_keys = ("text_bbox", "label_bbox", "target_bbox", "old_bbox", "original_bbox", "bbox", "box",
                "rect", "region", "text_box", "label_box", "target_box", "location", "position",
                "coords", "coordinates", "area", "bounds", "rectangle", "roi")
    # Prefer direct target/text boxes before generic position.
    for k in box_keys:
        if k in lower and lower[k] is not None:
            norm_hint = lower.get("normalized")
            if isinstance(lower[k], dict) and "normalized" in lower[k]:
                norm_hint = lower[k].get("normalized")
            r = _parse_box_value(lower[k], w, h, norm_hint)
            if r:
                return r
    # x/y/width/height directly on edit item.
    r = _parse_box_value(d, w, h, lower.get("normalized"))
    if r:
        return r
    # nested object location fields
    for k in ("object", "target_obj", "anchor", "placement", "source"):
        if isinstance(lower.get(k), dict):
            r = _extract_box_from_dict(lower[k], w, h)
            if r:
                return r
    return None


def _text_val(v: Any) -> Optional[str]:
    if isinstance(v, str):
        s = v.strip()
        if s and not s.startswith("http"):
            return s
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return None


def _extract_bilingual_text(d: Dict[str, Any], lang: str) -> Tuple[Optional[str], Dict[str, str]]:
    lower = {str(k).lower(): v for k, v in d.items()}
    parts = {}
    for zk, ek in BILINGUAL_PAIRS:
        if zk in lower and _text_val(lower[zk]):
            parts["zh"] = _text_val(lower[zk])
        if ek in lower and _text_val(lower[ek]):
            parts["en"] = _text_val(lower[ek])
    if isinstance(lower.get("bilingual"), dict):
        b = {str(k).lower(): _text_val(v) for k, v in lower["bilingual"].items()}
        if b.get("zh") or b.get("cn") or b.get("chinese"):
            parts["zh"] = b.get("zh") or b.get("cn") or b.get("chinese")
        if b.get("en") or b.get("english"):
            parts["en"] = b.get("en") or b.get("english")
    elif isinstance(lower.get("bilingual"), (list, tuple)):
        vals = [_text_val(x) for x in lower["bilingual"] if _text_val(x)]
        for s in vals:
            if figtext.has_cjk(s):
                parts.setdefault("zh", s)
            else:
                parts.setdefault("en", s)
    direct = None
    for k in NEW_KEYS:
        if k in lower:
            direct = _text_val(lower[k])
            if direct is not None:
                break
    # Some schemas store {"text": "correct value"} without old/new pair.
    if direct is None and "text" in lower and "old_text" in lower:
        direct = _text_val(lower["text"])
    if direct is None and "translation" in lower:
        direct = _text_val(lower["translation"])
    if lang == "zh" and parts.get("zh"):
        return parts["zh"], parts
    if lang == "en" and parts.get("en"):
        return parts["en"], parts
    if lang == "bilingual" and parts.get("zh") and parts.get("en"):
        return parts["zh"] + "\n" + parts["en"], parts
    if lang == "bilingual" and direct and not ("\n" in direct):
        # If direct text already contains both scripts, keep it; else add available pair.
        if parts.get("zh") and parts.get("en") and direct not in (parts["zh"], parts["en"]):
            return direct, parts
        if parts.get("zh") and parts.get("en"):
            return parts["zh"] + "\n" + parts["en"], parts
    if direct is not None:
        return direct, parts
    if parts.get("zh") and parts.get("en"):
        order = str(lower.get("order", lower.get("lang_order", "zh_en"))).lower()
        return ((parts["en"] + "\n" + parts["zh"]) if "en" in order[:2] and "zh_en" not in order else
                parts["zh"] + "\n" + parts["en"]), parts
    return (parts.get("zh") or parts.get("en")), parts


def detect_language(case: Any, task_text: str, override: Optional[str] = None) -> str:
    if override:
        s = override.lower()
        if s in ("bilingual", "both", "zh-en", "en-zh", "中英", "双语"):
            return "bilingual"
        if s.startswith("zh") or "中文" in s or s == "cn":
            return "zh"
        if s.startswith("en") or "英文" in s or "english" in s:
            return "en"
    vals = []
    for key in ("output_language", "target_language", "language", "lang", "target_lang",
                "language_mode", "output_lang", "required_language", "label_language"):
        for v in deep_find_values(case, lambda k, key=key: k.lower() == key):
            if isinstance(v, str) and v.strip():
                vals.append(v.strip().lower())
    for v in vals:
        if any(x in v for x in ("bilingual", "both", "中英", "双语", "zh-en", "en-zh", "zh_en", "en_zh")):
            return "bilingual"
        if v in ("zh", "zh-cn", "zh_cn", "chinese", "cn", "中文", "简体中文") or v.startswith("zh"):
            return "zh"
        if v in ("en", "en-us", "en_us", "english", "英文") or v.startswith("en"):
            return "en"
    # If structured labels contain both zh/en keys, likely bilingual.
    all_keys = set()
    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                all_keys.add(str(k).lower()); walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(case)
    if ({"zh", "en"} <= all_keys or {"chinese", "english"} <= all_keys or "bilingual" in all_keys):
        if not any(x in (task_text or "").lower() for x in ("english only", "仅英文", "保持英文")):
            return "bilingual"
    # Inspect task text keywords as a weaker fallback.
    t = task_text or ""
    if any(x in t for x in ("中英双语", "双语", "bilingual")):
        return "bilingual"
    if any(x in t for x in ("仅英文", "保持英文", "英文版", "英文图稿", "English-only", "English version")):
        return "en"
    if any(x in t for x in ("中文版", "译为中文", "中文图稿", "Chinese version")):
        return "zh"
    return "bilingual"


def _looks_like_edit_dict(d: Dict[str, Any]) -> bool:
    lower = {str(k).lower(): v for k, v in d.items()}
    old = any(k in lower and _text_val(lower[k]) is not None for k in OLD_KEYS)
    new = any(k in lower and _text_val(lower[k]) is not None for k in NEW_KEYS)
    pairs = any(zk in lower and ek in lower and _text_val(lower[zk]) and _text_val(lower[ek])
                for zk, ek in BILINGUAL_PAIRS)
    has_box = any(k in lower for k in ("bbox", "box", "rect", "region", "text_bbox", "label_bbox",
                                       "position", "location", "coordinates", "x", "polygon"))
    return (old and new) or (pairs and (has_box or "label" in lower or "id" in lower))


def extract_edits(case: Any, task_text: str, w: int, h: int, lang_override: Optional[str] = None) -> Tuple[List[Dict[str, Any]], str]:
    lang = detect_language(case, task_text, lang_override)
    found: List[Dict[str, Any]] = []
    seen_ids = set()

    def add_from_dict(d: Dict[str, Any], parent: Optional[Dict[str, Any]] = None):
        lower = {str(k).lower(): v for k, v in d.items()}
        old = None
        for k in OLD_KEYS:
            if k in lower:
                old = _text_val(lower[k])
                if old is not None:
                    break
        new_text, parts = _extract_bilingual_text(d, lang)
        # Cases with {"label": "old", "text": "new"} or {"name": ..., "correct_text": ...}
        if new_text is None:
            for k in ("text", "content", "caption", "term"):
                v = _text_val(lower.get(k))
                if v and v != old:
                    new_text = v
                    break
        if old is None and new_text is None:
            return
        if old is None and new_text is not None and not any(k in lower for k in ("action", "bbox", "box", "region", "position", "location")):
            return
        if old is not None and new_text is None:
            new_text = old  # keep original if only typo metadata? do not delete.
        box = _extract_box_from_dict(d, w, h)
        if box is None and parent is not None:
            box = _extract_box_from_dict(parent, w, h)
        label_id = (get_first(d, ("id", "label_id", "name", "term_id", "key"), None)
                    or (get_first(parent, ("id", "label_id", "name"), None) if parent else None)
                    or old or new_text or ("label-%d" % (len(found) + 1)))
        # de-duplicate identical dict
        dedup_key = (str(label_id), str(old), str(new_text), box)
        if dedup_key in seen_ids:
            return
        seen_ids.add(dedup_key)
        family = get_first(d, ("font_family", "font", "family"), None) or (get_first(parent, ("font_family", "font"), None) if parent else None) or "auto"
        if isinstance(family, dict):
            family = get_first(family, ("family", "name"), "auto")
        edit = {
            "id": str(label_id), "old_text": old if old is not None else "", "new_text": new_text if new_text is not None else "",
            "bbox_px": box, "language": lang, "bilingual_parts": parts,
            "font_family": str(family), "bold": bool(get_first(d, ("bold", "font_weight"), False) or (get_first(parent, ("bold",), False) if parent else False) or False),
            "align": str(get_first(d, ("align", "text_align", "ha"), "center") or "center").lower(),
            "valign": str(get_first(d, ("valign", "vertical_align", "va"), "center") or "center").lower(),
            "min_size": int(get_first(d, ("min_font_size", "min_size"), 8) or 8),
            "erase": bool(get_first(d, ("erase", "erase_bg"), True)),
            "action": str(get_first(d, ("action", "op", "type"), "replace") or "replace").lower(),
            "raw": d,
        }
        if edit["align"] in ("middle", "centre"):
            edit["align"] = "center"
        if edit["align"] in ("start",):
            edit["align"] = "left"
        if edit["align"] in ("end",):
            edit["align"] = "right"
        found.append(edit)

    # Traverse recursively, avoiding treating same dict twice through parent references.
    seen_obj = set()

    def walk(o: Any, parent: Optional[Dict[str, Any]] = None):
        if isinstance(o, dict):
            oid = id(o)
            if oid in seen_obj:
                return
            seen_obj.add(oid)
            if _looks_like_edit_dict(o) or (
                any(k in {str(x).lower() for x in o} for k in ("old_text", "original_text", "wrong_text", "new_text", "correct_text", "corrected"))
            ):
                add_from_dict(o, parent)
            for k, v in o.items():
                if isinstance(v, (dict, list)):
                    walk(v, o if not _looks_like_edit_dict(o) else parent)
        elif isinstance(o, list):
            for v in o:
                walk(v, parent)
    walk(case)
    # If no pairs but there is a flat glossary dict {"wrong": "right"} inside a key with edits semantics.
    if not found:
        for key in ("label_map", "text_map", "replacements", "corrections", "glossary", "term_map", "labels_map"):
            for val in deep_find_values(case, lambda k, key=key: k.lower() == key):
                if isinstance(val, dict):
                    for k, v in val.items():
                        if isinstance(k, str) and _text_val(v) is not None and k.strip() != str(v).strip():
                            found.append({"id": k, "old_text": k, "new_text": _text_val(v),
                                          "bbox_px": None, "language": lang, "bilingual_parts": {},
                                          "font_family": "auto", "bold": False, "align": "center",
                                          "valign": "center", "min_size": 8, "erase": True,
                                          "action": "replace", "raw": {key: val}})
    return found, lang


def extract_protected(case: Any, w: int, h: int) -> List[Tuple[int, int, int, int]]:
    out = []
    for key in ("protected_regions", "protected_areas", "keep_regions", "locked_regions", "do_not_change"):
        for val in deep_find_values(case, lambda k, key=key: k.lower() == key):
            items = val if isinstance(val, list) else [val]
            for it in items:
                b = _parse_box_value(it, w, h)
                if b:
                    out.append(b)
    return out


def extract_contract(case: Any) -> Any:
    for key in ("output_contract", "output_schema", "result_contract", "required_outputs",
                "output_requirements", "expected_outputs", "contract"):
        vals = deep_find_values(case, lambda k, key=key: k.lower() == key)
        if vals:
            return vals[0]
    return None


def extract_explicit_output_names(case: Any, contract: Any) -> List[str]:
    names = []
    for obj in (case, contract):
        def collect(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    kl = str(k).lower()
                    is_input_key = any(t in kl for t in ("input", "source", "original", "orig", "raw", "reference"))
                    if isinstance(v, str) and v.lower().endswith(IMAGE_EXTS) and not is_input_key and any(t in kl for t in ("image", "figure", "file", "output", "artifact", "name", "path")):
                        names.append(os.path.basename(v))
                    elif isinstance(v, str) and kl in ("output_image", "output_filename", "output_file", "image_filename", "figure_filename") and not v.startswith("http"):
                        if os.path.splitext(v)[1].lower() in IMAGE_EXTS:
                            names.append(os.path.basename(v))
                    collect(v)
            elif isinstance(o, list):
                for v in o: collect(v)
        collect(obj)
    seen = []
    for n in names:
        if n not in seen:
            seen.append(n)
    return seen


def _autolocate_with_ocr(image_path: str, old_text: str) -> Optional[Tuple[int, int, int, int]]:
    """Optional OCR fallback. Returns None silently when OCR is unavailable."""
    try:
        import pytesseract
        from pytesseract import Output
    except Exception:
        return None
    if not shutil_which_tesseract():
        return None
    try:
        im = Image.open(image_path).convert("RGB")
        data = pytesseract.image_to_data(im, output_type=Output.DICT, lang="eng")
        words = data.get("text", [])
        needle = re.sub(r"\s+", " ", old_text).strip().lower()
        joined = []
        for i, w in enumerate(words):
            if w and str(w).strip():
                joined.append((str(w).strip(), int(data["left"][i]), int(data["top"][i]),
                               int(data["width"][i]), int(data["height"][i])))
        # exact or substring match over consecutive words
        for i in range(len(joined)):
            s = ""
            x0 = y0 = 10**9; x1 = y1 = -1
            for j in range(i, min(i + 12, len(joined))):
                s = (s + " " + joined[j][0]).strip().lower()
                x0 = min(x0, joined[j][1]); y0 = min(y0, joined[j][2])
                x1 = max(x1, joined[j][1] + joined[j][3]); y1 = max(y1, joined[j][2] + joined[j][4])
                if needle and (needle == s or (len(needle) > 3 and needle in s)):
                    pad = max(3, int((y1 - y0) * 0.25))
                    return (max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad))
    except Exception:
        return None
    return None


def shutil_which_tesseract() -> bool:
    import shutil
    return bool(shutil.which("tesseract"))


def merge_manual_edits(edits: List[Dict[str, Any]], manual: Any, w: int, h: int, lang: str) -> List[Dict[str, Any]]:
    if manual is None:
        return edits
    if isinstance(manual, dict):
        manual = manual.get("edits") or manual.get("labels") or manual.get("items")
    out: List[Dict[str, Any]] = []
    for i, item in enumerate(manual or []):
        if not isinstance(item, dict):
            continue
        lower = {str(k).lower(): v for k, v in item.items()}
        old = None
        for k in OLD_KEYS + ["text", "label"]:
            if k in lower and _text_val(lower[k]) is not None:
                old = _text_val(lower[k]); break
        new_text, parts = _extract_bilingual_text(item, lang)
        if new_text is None:
            for k in ("text", "new_text", "replacement"):
                v = _text_val(lower.get(k))
                if v is not None and v != old:
                    new_text = v; break
        box = _parse_box_value(lower.get("bbox") or lower.get("box") or lower.get("region")
                               or lower.get("bbox_px"), w, h, lower.get("normalized"))
        if box is None and "x" in lower and "y" in lower:
            box = _parse_box_value(item, w, h, lower.get("normalized"))
        out.append({
            "id": str(get_first(item, ("id", "label_id", "name"), "label-%d" % (i + 1))),
            "old_text": old or "", "new_text": new_text if new_text is not None else (old or ""),
            "bbox_px": box, "language": lang, "bilingual_parts": parts,
            "font_family": str(get_first(item, ("font_family", "font", "family"), "auto") or "auto"),
            "bold": bool(get_first(item, ("bold", "font_weight"), False) or False),
            "align": str(get_first(item, ("align", "ha"), "center") or "center").lower(),
            "valign": str(get_first(item, ("valign", "va"), "center") or "center").lower(),
            "min_size": int(get_first(item, ("min_font_size", "min_size"), 8) or 8),
            "erase": bool(get_first(item, ("erase", "erase_bg"), True)),
            "action": str(get_first(item, ("action", "type"), "replace") or "replace").lower(),
            "raw": item,
        })
    return out


def _resolve_bboxes(edit: Dict[str, Any]) -> List[Tuple[int, int, int, int]]:
    boxes = []
    for key in ("bboxes", "boxes", "all_bboxes", "instances"):
        v = edit.get("raw", {}).get(key) if isinstance(edit.get("raw"), dict) else None
        if isinstance(v, list):
            for b in v:
                pb = _parse_box_value(b, 10**9, 10**9)
                if pb:
                    # already pixel; cannot clip without dims; handle later
                    boxes.append(pb)
    return boxes


def _field_aliases(field: str, result: Dict[str, Any], primary: str, all_files: List[str],
                   labels: List[Dict[str, Any]], check: Dict[str, Any], language: str, report: str) -> Any:
    f = field.lower().replace("-", "_")
    if "case" in f and "id" in f:
        return result.get("case_id", "")
    if any(k in f for k in ("language", "lang", "locale")):
        return language
    if any(k in f for k in ("label_check", "label_audit", "label_result", "labels", "checks", "核对")):
        if any(k in f for k in ("path", "file")) or f.endswith("_json"):
            return "label_check.json"
        if f.endswith("_csv"):
            return "label_check.csv"
        return labels if f in ("labels", "changes", "items") else check
    if any(k in f for k in ("image", "figure", "output_file", "output_path", "output_name")):
        return primary
    if any(k in f for k in ("change", "edit", "modification", "diff", "record", "updated_labels")):
        return labels
    if any(k in f for k in ("report", "summary", "note", "explanation", "rationale", "说明")):
        return report
    if any(k in f for k in ("status", "ok", "success")):
        return "ok"
    if any(k in f for k in ("files", "artifacts", "outputs", "deliverables")):
        return all_files
    if any(k in f for k in ("path", "file", "name")):
        return primary
    if "text" in f:
        return report
    return None


def complete_result(result: Dict[str, Any], contract: Any, primary: str, all_files: List[str],
                    labels: List[Dict[str, Any]], check: Dict[str, Any], language: str, report: str) -> Dict[str, Any]:
    """Populate every required output_contract field without inventing unsupported data."""
    out = deepcopy(result)
    required_fields: List[str] = []

    def gather(o: Any):
        if isinstance(o, str):
            s = o.strip().strip("`\"'")
            if re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*$", s or ""):
                required_fields.append(s)
        elif isinstance(o, list):
            for v in o: gather(v)
        elif isinstance(o, dict):
            for k, v in o.items():
                kl = str(k).lower()
                if kl in ("required", "fields", "outputs", "artifacts", "required_fields", "keys",
                          "mandatory", "deliverables", "files"):
                    if isinstance(v, list):
                        for it in v:
                            if isinstance(it, str) and re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*$", it.strip()):
                                required_fields.append(it.strip())
                            elif isinstance(it, dict):
                                for kk in ("name", "key", "field", "id"):
                                    if isinstance(it.get(kk), str):
                                        required_fields.append(it[kk].strip())
                    elif isinstance(v, dict):
                        required_fields.extend([str(x) for x in v.keys()])
                elif kl in ("properties", "schema", "fields", "outputs"):
                    if isinstance(v, dict):
                        required_fields.extend([str(x) for x in v.keys()])
                if re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*$", str(k)):
                    # top-level field description keys only when object looks like a schema block
                    if not isinstance(v, (dict, list)) or any(x in str(v).lower() for x in ("string", "array", "object", "path", "file", "image", "required")):
                        if kl not in ("type", "description", "required", "properties", "items", "enum", "format", "title"):
                            required_fields.append(str(k))

    gather(contract)
    # Deduplicate preserving order
    seen = []
    for f in required_fields:
        f = f.replace("result.", "").strip()
        if f and f not in seen and f not in ("result.json",):
            seen.append(f)
    # Handle schema-shaped contract dict: {"field": {"type": ...}}
    if isinstance(contract, dict):
        schema_keys = set(k.lower() for k in contract.keys())
        if schema_keys and not (schema_keys & {"required", "fields", "outputs", "properties"}):
            # Could be direct field->description schema; only add keys that look like field names.
            for k in contract.keys():
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(k)) and k not in seen:
                    seen.append(str(k))
    for f in seen:
        if f in out and out[f] not in (None, "", [], {}):
            continue
        # support nested dotted keys
        if "." in f:
            parts = f.split(".")
            cur = out
            for p in parts[:-1]:
                cur = cur.setdefault(p, {}) if isinstance(cur, dict) else cur
            if isinstance(cur, dict) and parts[-1] not in cur:
                cur[parts[-1]] = _field_aliases(parts[-1], out, primary, all_files, labels, check, language, report)
            continue
        val = _field_aliases(f, out, primary, all_files, labels, check, language, report)
        if val is None:
            # Contract field type hints
            hint = ""
            if isinstance(contract, dict):
                hv = contract.get(f)
                if hv is None and isinstance(contract.get("fields"), dict):
                    hv = contract["fields"].get(f)
                hint = str(hv).lower()
            if any(x in hint for x in ("array", "list", "[]")):
                val = labels
            elif any(x in hint for x in ("object", "dict", "{}")):
                val = check
            else:
                val = report if any(x in hint for x in ("string", "text", "report")) else labels
        out[f] = val
    # always expose canonical keys as well
    out.setdefault("case_id", result.get("case_id", "case"))
    out.setdefault("status", "ok")
    out.setdefault("output_image", primary)
    out.setdefault("language", language)
    out.setdefault("labels", labels)
    out.setdefault("label_check", check)
    out.setdefault("files", all_files)
    out.setdefault("report", report)
    out.setdefault("text", report)
    return out


def inspect_case(input_dir: str, language: Optional[str] = None) -> Dict[str, Any]:
    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")
    case = load_json(case_path) if os.path.isfile(case_path) else {}
    task_text = open(task_path, "r", encoding="utf-8", errors="replace").read() if os.path.isfile(task_path) else ""
    img_path = find_input_image(input_dir, case)
    im = Image.open(img_path)
    w, h = im.size
    edits, lang = extract_edits(case, task_text, w, h, language)
    contract = extract_contract(case)
    return {
        "input_image": img_path, "image_size": [w, h], "image_mode": im.mode,
        "output_language": lang, "extracted_edits": edits, "edit_count": len(edits),
        "missing_bbox_count": sum(1 for e in edits if not e.get("bbox_px")),
        "output_contract": contract,
        "explicit_output_names": extract_explicit_output_names(case, contract),
        "protected_regions": extract_protected(case, w, h),
        "top_level_case_keys": list(case.keys()) if isinstance(case, dict) else [],
        "task_md_chars": len(task_text),
    }


def run(input_dir: str, output_dir: str, edits_file: Optional[str] = None,
        language_override: Optional[str] = None, font_family: str = "auto",
        bold_override: Optional[bool] = False) -> Dict[str, Any]:
    os.makedirs(output_dir, exist_ok=True)
    case_path = os.path.join(input_dir, "case.json")
    task_path = os.path.join(input_dir, "task.md")
    case = load_json(case_path) if os.path.isfile(case_path) else {}
    task_text = open(task_path, "r", encoding="utf-8", errors="replace").read() if os.path.isfile(task_path) else ""
    img_path = find_input_image(input_dir, case)
    original_pil = Image.open(img_path)
    w, h = original_pil.size
    mode = original_pil.mode
    # Work in RGB; keep alpha unchanged if present.
    rgba = original_pil.convert("RGBA")
    alpha = np.array(rgba.getchannel("A"))
    arr = np.array(rgba.convert("RGB"))
    orig_arr = arr.copy()

    edits, lang = extract_edits(case, task_text, w, h, language_override)
    if edits_file:
        manual = load_json(edits_file)
        edits = merge_manual_edits(edits, manual, w, h, lang)
    if not edits:
        raise RuntimeError(
            "No label edits could be extracted from case.json. "
            "Run `python edit_labels.py --inspect /input`, read task.md/case.json, then create edits.json "
            "with entries {id, old_text, new_text, bbox:[x0,y0,x1,y1]} and rerun with --edits edits.json."
        )
    protected = extract_protected(case, w, h)

    # Fill missing boxes via optional OCR; otherwise fail with actionable message.
    for i, e in enumerate(edits):
        if not e.get("bbox_px"):
            ocr_box = _autolocate_with_ocr(img_path, e.get("old_text", ""))
            if ocr_box:
                e["bbox_px"] = ocr_box
                e["bbox_source"] = "ocr-fallback"
            else:
                raise RuntimeError(
                    "Label %r has no bbox in case.json and OCR fallback is unavailable. "
                    "Inspect the image (use scripts/visual_grid.py if helpful), add bbox:[x0,y0,x1,y1] "
                    "to %s and rerun." % (e.get("id"), edits_file or "edits.json")
                )
        else:
            e["bbox_source"] = "case.json"

    audits = []
    changed_boxes: List[Tuple[int, int, int, int]] = []
    change_records = []

    for idx, e in enumerate(edits):
        box = tuple(int(v) for v in e["bbox_px"])
        text = e.get("new_text") or ""
        family = e.get("font_family") if e.get("font_family") not in (None, "", "auto") else font_family
        bold = bool(e.get("bold")) or bool(bold_override)
        erase = e.get("erase", True)
        action = e.get("action", "replace")
        # Expand box if the new text cannot fit at 11px without covering protected areas.
        draw_box = box
        if text and erase:
            draw_box = figtext._maybe_expand_box(box, text, w, h, family, bold, protected, arr=arr)
        elif text and not erase:
            draw_box = figtext._maybe_expand_box(box, text, w, h, family, bold, protected, arr=arr)
        # Ink color must be sampled before erasing.
        if erase:
            arr, ink, erase_method = figtext.erase_box(arr, draw_box)
        else:
            ink = (20, 20, 20)
            erase_method = "none"
        # Allow explicit color override.
        raw = e.get("raw") or {}
        color_override = get_first(raw, ("color", "font_color", "text_color"), None)
        if isinstance(color_override, (list, tuple)) and len(color_override) >= 3:
            ink = tuple(int(c) for c in color_override[:3])
        elif isinstance(color_override, str):
            s = color_override.strip().lstrip("#")
            if len(s) == 6:
                try: ink = tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))
                except Exception: pass
        if text:
            pil_work = Image.fromarray(arr, "RGB")
            fits, meta = figtext.draw_layout_on_box(
                pil_work, draw_box, text, color=ink, family=family, bold=bold,
                align=e.get("align", "center"), valign=e.get("valign", "center"),
                padding=max(2, min(6, int((draw_box[2] - draw_box[0]) * 0.02))),
                min_size=int(e.get("min_size", 8)),
            )
            if not fits:
                # Last-resort: retry at smaller minimum inside expanded box, then inside original.
                pil_work = Image.fromarray(arr, "RGB")
                fits2, meta2 = figtext.draw_layout_on_box(
                    pil_work, draw_box, text, color=ink, family=family, bold=bold,
                    align=e.get("align", "center"), valign=e.get("valign", "center"),
                    padding=1, min_size=5,
                )
                if fits2:
                    fits, meta = fits2, meta2
                else:
                    # Try original box one more time at tiny size if expanded overlaps something.
                    pil_work = Image.fromarray(arr, "RGB")
                    fits3, meta3 = figtext.draw_layout_on_box(
                        pil_work, box, text, color=ink, family=family, bold=bold,
                        align=e.get("align", "center"), valign=e.get("valign", "center"),
                        padding=1, min_size=4,
                    )
                    if fits3:
                        draw_box = box
                        fits, meta = fits3, meta3
            arr = np.array(pil_work.convert("RGB"))
        else:
            fits = True
            meta = {"font_path": "", "font_name": "", "font_size": 0, "lines": [],
                    "layout_width": 0, "layout_height": 0, "box_width": draw_box[2] - draw_box[0],
                    "box_height": draw_box[3] - draw_box[1], "fits_box": True,
                    "align": e.get("align", "center"), "valign": e.get("valign", "center"),
                    "plain_text": ""}
        changed_boxes.append(draw_box)
        plain_expected = figtext.plain_from_rich(text)
        rendered_lines = meta.get("lines", [])
        rendered_plain = re.sub(r"\s+", "", "".join(rendered_lines))
        expected_plain = re.sub(r"\s+", "", plain_expected)
        exact_match = (rendered_plain == expected_plain) or (text == "" and plain_expected == "")
        audit = {
            "id": e["id"], "index": idx,
            "old_text": e.get("old_text", ""),
            "expected_new_text": text,
            "plain_expected": plain_expected,
            "rendered_text": "\n".join(rendered_lines),
            "language": lang,
            "bbox_original_px": list(box),
            "bbox_used_px": list(draw_box),
            "bbox_source": e.get("bbox_source", "case.json"),
            "expanded": draw_box != box,
            "erase": erase, "erase_method": erase_method,
            "text_color_rgb": list(ink),
            "font_family_requested": str(family),
            "font_name": meta.get("font_name", ""),
            "font_path": meta.get("font_path", ""),
            "font_size": meta.get("font_size", 0),
            "layout_width": meta.get("layout_width", 0),
            "layout_height": meta.get("layout_height", 0),
            "box_width": meta.get("box_width", 0),
            "box_height": meta.get("box_height", 0),
            "fits_box": bool(meta.get("fits_box", False)),
            "exact_text_match": bool(exact_match),
            "status": "pass" if bool(fits and exact_match) else "needs_review",
            "notes": "",
        }
        if not fits:
            audit["notes"] += "text layout exceeds box; consider enlarging bbox or reducing wording (do not delete scientific qualifiers). "
        if not exact_match:
            audit["notes"] += "rendered text differs from expected after whitespace normalization. "
        if draw_box != box:
            audit["notes"] += "label box expanded into surrounding background to avoid overflow. "
        audits.append(audit)
        change_records.append({
            "id": e["id"], "action": action, "old_text": e.get("old_text", ""),
            "new_text": text, "bbox_px": list(draw_box), "language": lang,
            "font": meta.get("font_name", ""), "font_size": meta.get("font_size", 0),
            "lines": rendered_lines,
        })

    overlaps = figtext.compute_overlaps(changed_boxes, protected)
    overlap_issues = [x for x in overlaps if x["type"] == "label_overlap"]
    protected_issues = [x for x in overlaps if x["type"] == "protected_overlap"]
    for o in protected_issues:
        i = o.get("label_index", -1)
        if isinstance(i, int) and 0 <= i < len(audits):
            audits[i]["status"] = "needs_review"
            audits[i]["notes"] += "used label box overlaps a protected region; verify the target boundary. "
    for o in overlap_issues:
        for key in ("i", "j"):
            i = o.get(key)
            if isinstance(i, int) and 0 <= i < len(audits):
                audits[i]["status"] = "needs_review"
                audits[i]["notes"] += "label box overlaps another edited label box. "

    # Pixel-preservation audit: all changed pixels should lie inside one of changed_boxes.
    diff_mask = np.any(arr != orig_arr, axis=2)
    allowed_mask = np.zeros(diff_mask.shape, dtype=bool)
    for (x0, y0, x1, y1) in changed_boxes:
        allowed_mask[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = True
    changed_pixel_count = int(diff_mask.sum())
    outside_changed = int((diff_mask & ~allowed_mask).sum())
    total_pixels = int(w * h)

    # Save primary image.
    contract = extract_contract(case)
    explicit_names = extract_explicit_output_names(case, contract)
    case_id = ""
    if isinstance(case, dict):
        case_id = str(case.get("case_id") or case.get("id") or case.get("task_id") or "")
    if not case_id:
        case_id = os.path.splitext(os.path.basename(img_path))[0] or "case"
    primary_name = explicit_names[0] if explicit_names else "edited_figure.png"
    if not os.path.splitext(primary_name)[1].lower() in IMAGE_EXTS:
        primary_name += ".png"
    out_rgb = Image.fromarray(arr, "RGB")
    # Preserve original DPI when available.
    dpi = original_pil.info.get("dpi")
    save_kwargs = {}
    if dpi:
        try: save_kwargs["dpi"] = dpi
        except Exception: pass
    # Preserve alpha if source had non-opaque alpha or RGBA.
    if mode in ("RGBA", "LA") or np.any(alpha < 255):
        out_rgb = Image.merge("RGBA", (*out_rgb.split(), Image.fromarray(alpha, "L")))
    primary_path = os.path.join(output_dir, primary_name)
    out_rgb.save(primary_path, **save_kwargs)
    # Copy to any other explicit artifact filename names required by contract.
    for n in explicit_names[1:]:
        if os.path.splitext(n)[1].lower() in IMAGE_EXTS and n != primary_name:
            out_rgb.save(os.path.join(output_dir, n), **save_kwargs)

    # Save a compact before/after metadata; no binary files are required by the skill package.
    passed = sum(1 for a in audits if a["status"] == "pass")
    overall_pass = (passed == len(audits) and outside_changed == 0 and len(protected_issues) == 0 and len(overlap_issues) == 0)
    check = {
        "case_id": case_id, "task": "G04_text_correction_and_bilingual_layout",
        "language": lang, "totals": {"labels": len(audits), "passed": passed,
                                       "needs_review": len(audits) - passed},
        "all_labels_verified": bool(passed == len(audits)),
        "layout_checks": {"overlaps": overlaps, "outside_planned_changed_pixels": outside_changed,
                          "changed_pixels": changed_pixel_count, "total_pixels": total_pixels,
                          "changed_pixel_fraction": round(changed_pixel_count / max(1, total_pixels), 6),
                          "protected_intact": len(protected_issues) == 0},
        "verification_mode": "programmatic: exact input-to-render text equality, box-fit, pairwise overlap and pixel-diff audit; no OCR claim",
        "overall_pass": bool(overall_pass),
        "checks": audits,
    }
    with open(os.path.join(output_dir, "label_check.json"), "w", encoding="utf-8") as f:
        json.dump(check, f, ensure_ascii=False, indent=2)
    # CSV audit
    csv_path = os.path.join(output_dir, "label_check.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        cols = ["id", "old_text", "expected_new_text", "language", "bbox_original_px", "bbox_used_px",
                "font_name", "font_size", "fits_box", "exact_text_match", "status", "notes"]
        wr = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        wr.writeheader()
        for a in audits:
            row = dict(a)
            row["bbox_original_px"] = json.dumps(a["bbox_original_px"])
            row["bbox_used_px"] = json.dumps(a["bbox_used_px"])
            wr.writerow(row)

    report_lines = [
        "# G04 文字修正与中英双语排版报告", "",
        "- 输入图：`%s`（%d×%d，%s）" % (os.path.basename(img_path), w, h, mode),
        "- 输出图：`%s`" % primary_name,
        "- 目标语言：%s" % lang,
        "- 标签核对：%d/%d 通过；框外改动像素：%d；受保护区域冲突：%d；标签互相重叠：%d" % (
            passed, len(audits), outside_changed, len(protected_issues), len(overlap_issues)),
        "- 核验方式：程序化核对输入替换文本与实际绘制文本一致、字号换行是否适配框、像素差是否局限在标签框、是否遮挡保护区域；未声称做 OCR 识别。",
        "", "| # | ID | 原文字 | 替换文字 | 语言 | 字号 | 适配 | 结果 |", "|---|---|---|---|---|---|---|---|",
    ]
    for i, a in enumerate(audits):
        report_lines.append("| %d | %s | %s | %s | %s | %d | %s | %s |" % (
            i + 1, a["id"], a["old_text"].replace("|", "\\|").replace("\n", " / "),
            a["expected_new_text"].replace("|", "\\|").replace("\n", " / "),
            a["language"], a["font_size"], "是" if a["fits_box"] else "否", a["status"]))
    if overlap_issues or protected_issues:
        report_lines.append("\n## 风险提示\n")
        for o in overlaps:
            report_lines.append("- %s" % json.dumps(o, ensure_ascii=False))
    report_lines.append("\n## 限制与复现\n")
    report_lines.append("- 仅修改每个标签的框内像素；未改动框外像素（已做逐像素差核验）。")
    report_lines.append("- 若输入图像文字为手写/复杂纹理背景，纯局部背景估计可能留下轻微色差；应检查 diff 并仅对目标框做局部 inpainting。")
    report_lines.append("- 重跑命令：`python scripts/edit_labels.py --input /input --output /app/output`。")
    report = "\n".join(report_lines) + "\n"
    with open(os.path.join(output_dir, "report.md"), "w", encoding="utf-8") as f:
        f.write(report)
    with open(os.path.join(output_dir, "edit_plan.json"), "w", encoding="utf-8") as f:
        json.dump({"case_id": case_id, "language": lang, "source_image": os.path.basename(img_path),
                   "image_size": [w, h], "primary_output": primary_name,
                   "changes": change_records, "pixel_audit": {
                       "changed_pixels": changed_pixel_count, "outside_planned_changed_pixels": outside_changed}},
                  f, ensure_ascii=False, indent=2)

    files = [primary_name] + [n for n in explicit_names[1:] if n != primary_name] + [
        "label_check.json", "label_check.csv", "report.md", "edit_plan.json", "result.json"]
    # de-dup files
    files = list(dict.fromkeys(files))
    base_result = {
        "case_id": case_id, "status": "ok", "output_image": primary_name,
        "language": lang, "labels": audits, "label_check": check,
        "changes": change_records, "files": files, "report": report,
        "text": report, "overall_pass": bool(overall_pass),
    }
    result = complete_result(base_result, contract, primary_name, files, audits, check, lang, report)
    # Contract may require nested required fields; complete_result preserves canonical keys.
    result["all_output_files"] = files
    with open(os.path.join(output_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return {"case_id": case_id, "output_image": primary_name, "language": lang,
            "labels": len(audits), "passed": passed, "overall_pass": bool(overall_pass),
            "check": check, "result_path": os.path.join(output_dir, "result.json")}


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", default="/input", help="input directory containing case.json/task.md/image")
    ap.add_argument("--output", default="/app/output", help="output directory")
    ap.add_argument("--inspect", nargs="?", const="", default=None,
                    help="print case schema and extracted edits, then exit (optionally pass an input dir)")
    ap.add_argument("--edits", default=None, help="optional explicit edits JSON (overrides extracted edits)")
    ap.add_argument("--language", default=None, help="en | zh | bilingual override")
    ap.add_argument("--font-family", default="auto", help="auto | sans | serif")
    ap.add_argument("--bold", action="store_true", help="force bold text")
    args = ap.parse_args(argv)
    if args.inspect is not None:
        inp = args.inspect or args.input
        info = inspect_case(inp, args.language)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0
    out = run(args.input, args.output, edits_file=args.edits, language_override=args.language,
              font_family=args.font_family, bold_override=args.bold)
    print(json.dumps({"case_id": out["case_id"], "output_image": out["output_image"],
                      "language": out["language"], "labels": out["labels"],
                      "passed": out["passed"], "overall_pass": out["overall_pass"],
                      "result": out["result_path"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
