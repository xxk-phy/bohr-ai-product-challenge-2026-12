#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只把图像编辑模型返回结果的指定标签框区域回贴到原图，框外保持原像素不变。

用法:
  python composite_region.py --base /input/figure.png --edited /app/work/model_edit.png \
      --out /app/work/label_fixed.png --bbox 300 520 560 575 --feather 2
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
from PIL import Image, ImageFilter


def parse_box(vals):
    if len(vals) == 1 and "," in str(vals[0]):
        vals = [float(x) for x in str(vals[0]).split(",")]
    return tuple(int(round(float(v))) for v in vals[:4])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--edited", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bbox", nargs="+", required=True)
    ap.add_argument("--feather", type=int, default=0)
    ap.add_argument("--protect", action="append", default=[])
    ap.add_argument("--audit", default=None)
    args = ap.parse_args()
    base_im = Image.open(args.base)
    dpi = base_im.info.get("dpi")
    base = np.array(base_im.convert("RGB"))
    h, w = base.shape[:2]
    ed_im = Image.open(args.edited).convert("RGB")
    if ed_im.size != (w, h):
        ed_im = ed_im.resize((w, h), Image.LANCZOS)
    ed = np.array(ed_im)
    x0, y0, x1, y1 = parse_box(args.bbox)
    x0, y0 = max(0, x0), max(0, y0); x1, y1 = min(w, x1), min(h, y1)
    mask = np.zeros((h, w), dtype=np.uint8)
    mask[y0:y1, x0:x1] = 255
    if args.feather > 0:
        soft = np.array(Image.fromarray(mask, "L").filter(ImageFilter.GaussianBlur(args.feather))).astype(float) / 255.0
        # Keep zero outside original bbox to satisfy strict outside preservation; feather only inside.
        inside = np.zeros((h, w), bool); inside[y0:y1, x0:x1] = True
        soft = np.where(inside, soft, 0.0)
    else:
        soft = mask.astype(float) / 255.0
    prot = np.zeros((h, w), bool)
    for p in args.protect:
        px0, py0, px1, py1 = parse_box([p])
        prot[max(0, py0):min(h, py1), max(0, px0):min(w, px1)] = True
    soft[prot] = 0.0
    out = np.clip(np.round(base.astype(float) * (1 - soft[..., None]) + ed.astype(float) * soft[..., None]), 0, 255).astype(np.uint8)
    out[soft == 0] = base[soft == 0]
    out[prot] = base[prot]
    # Save preserving original alpha if present
    rgb = Image.fromarray(out, "RGB")
    if base_im.mode in ("RGBA", "LA"):
        rgb = Image.merge("RGBA", (*rgb.split(), base_im.convert("RGBA").getchannel("A")))
    kw = {"dpi": dpi} if dpi else {}
    rgb.save(args.out, **kw)
    diff = np.any(out != base, axis=2)
    outside = ~np.pad(np.ones((y1 - y0, x1 - x0), bool), ((y0, h - y1), (x0, w - x1)))
    audit = {
        "base": os.path.abspath(args.base), "edited": os.path.abspath(args.edited), "output": os.path.abspath(args.out),
        "bbox": [x0, y0, x1, y1], "changed_pixels": int(diff.sum()),
        "outside_bbox_changed_pixels": int(diff[outside].sum()) if outside.any() else 0,
        "protected_changed_pixels": int(diff[prot].sum()) if prot.any() else 0,
        "passed": bool(int(diff.sum()) > 0 and (not outside.any() or int(diff[outside].sum()) == 0) and (not prot.any() or int(diff[prot].sum()) == 0)),
    }
    audit_path = args.audit or (os.path.splitext(args.out)[0] + ".audit.json")
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    print(json.dumps(audit, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
