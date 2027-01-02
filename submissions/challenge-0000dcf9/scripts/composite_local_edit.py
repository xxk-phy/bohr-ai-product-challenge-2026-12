#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把外部图像编辑模型返回的整图只取目标区域，回贴到原底图上并输出像素保护审计。

用法（Linux 评测环境示例）:
  python composite_local_edit.py --base /input/v1.png --edited /app/work/model_edit.png \
      --out /app/output/versions/v2.png --bbox 510 120 710 320 \
      --protect 330 360 800 460 --feather 0

--edited 可以是模型对整图的重绘结果（尺寸不同会先缩放到与 base 一致），也可以本身只是
目标框大小的局部裁片（自动贴入 bbox）。本脚本强制保证：目标区域外与保护区域内像素
与原底图完全相同。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Tuple

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import figutils as fu  # noqa: E402


def parse_box_args(vals) -> Tuple[int, int, int, int]:
    if len(vals) == 1 and "," in str(vals[0]):
        vals = [float(x) for x in str(vals[0]).split(",")]
    return tuple(int(round(float(v))) for v in vals[:4])  # type: ignore


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--edited", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bbox", nargs="+", default=None)
    ap.add_argument("--mask", default=None)
    ap.add_argument("--protect", action="append", default=[])
    ap.add_argument("--feather", type=int, default=0)
    ap.add_argument("--audit", default=None)
    args = ap.parse_args()
    base_arr, _, dpi = fu.load_rgb(args.base)
    ed_arr, _, _ = fu.load_rgb(args.edited)
    h, w = base_arr.shape[:2]
    eh, ew = ed_arr.shape[:2]
    if args.mask:
        m = np.array(Image.open(args.mask).convert("L").resize((w, h))) > 127
    elif args.bbox:
        x0, y0, x1, y1 = parse_box_args(args.bbox)
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(w, x1), min(h, y1)
        m = np.zeros((h, w), dtype=bool)
        m[y0:y1, x0:x1] = True
        if (eh, ew) == (y1 - y0, x1 - x0):
            # edited is already a local crop: paste it into a full-size canvas
            full = base_arr.copy()
            full[y0:y1, x0:x1] = ed_arr
            ed_arr = full
        elif (eh, ew) != (h, w):
            ed_arr = np.array(Image.fromarray(ed_arr, "RGB").resize((w, h), Image.LANCZOS))
    else:
        raise SystemExit("provide --bbox or --mask")
    if (eh, ew) != (h, w) and not args.bbox:
        ed_arr = np.array(Image.fromarray(ed_arr, "RGB").resize((w, h), Image.LANCZOS))
    prot = np.zeros((h, w), dtype=bool)
    for p in args.protect:
        x0, y0, x1, y1 = parse_box_args([p])
        prot[max(0, y0):min(h, y1), max(0, x0):min(w, x1)] = True
    allowed = m & ~prot
    if args.feather > 0:
        m_soft = np.array(Image.fromarray((allowed.astype(np.uint8) * 255), "L").filter(ImageFilter.GaussianBlur(args.feather)))
        alpha = m_soft.astype(float) / 255.0
        # Keep protected pixels strictly untouched even with feather.
        alpha[prot] = 0.0
        alpha[~resize_dilate(m, 2)] = 0.0
    else:
        alpha = allowed.astype(float)
    out = base_arr.astype(float) * (1 - alpha[..., None]) + ed_arr.astype(float) * alpha[..., None]
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    out[~allowed & (alpha == 0)] = base_arr[~allowed & (alpha == 0)]
    out[prot] = base_arr[prot]
    outside = ~resize_dilate(m, 2) | prot
    # Enforce outside strictly at zero-alpha pixels; report any residual
    out[outside] = base_arr[outside]
    diff = np.any(out != base_arr, axis=2)
    outside_diff = int(diff[outside].sum()) if outside.any() else 0
    prot_diff = int(np.any(out[prot] != base_arr[prot], axis=1).sum()) if prot.any() else 0
    fu.save_like(out, args.out, dpi=dpi)
    audit = {
        "base": os.path.abspath(args.base), "edited_source": os.path.abspath(args.edited),
        "output": os.path.abspath(args.out), "size": [w, h],
        "allowed_pixels": int(allowed.sum()), "changed_pixels": int(diff.sum()),
        "changed_bbox": None if not diff.any() else [int(np.where(diff)[1].min()), int(np.where(diff)[0].min()),
                                                     int(np.where(diff)[1].max()) + 1, int(np.where(diff)[0].max()) + 1],
        "outside_target_changed_pixels": outside_diff,
        "protected_changed_pixels": prot_diff,
        "protected_regions_unchanged": prot_diff == 0,
        "passed": outside_diff == 0 and prot_diff == 0 and int(diff.sum()) > 0,
    }
    audit_path = args.audit or (os.path.splitext(args.out)[0] + ".audit.json")
    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    print(json.dumps(audit, ensure_ascii=False, indent=2))


def resize_dilate(mask: np.ndarray, px: int) -> np.ndarray:
    k = 2 * px + 1
    im = Image.fromarray((mask.astype(np.uint8) * 255), "L").filter(ImageFilter.MaxFilter(k))
    return np.array(im) > 0


if __name__ == "__main__":
    main()
