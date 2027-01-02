#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Draw a coordinate grid over an image so a text-only agent can identify label bboxes.

Usage: python visual_grid.py <image> [out.png] [--step 100]
Prints the image size and writes an annotated PNG with pixel coordinates.
"""
import os
import sys
from PIL import Image, ImageDraw, ImageFont


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = sys.argv[1]
    step = 100
    if "--step" in sys.argv:
        try:
            step = int(sys.argv[sys.argv.index("--step") + 1])
        except Exception:
            pass
    out = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else "bbox_grid.png"
    im = Image.open(src).convert("RGB")
    w, h = im.size
    d = ImageDraw.Draw(im, "RGBA")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", max(10, min(16, w // 80)))
    except Exception:
        font = ImageFont.load_default()
    for x in range(0, w + 1, step):
        d.line([(x, 0), (x, h)], fill=(255, 0, 0, 90), width=1)
        d.text((x + 2, 2), str(x), fill=(200, 0, 0, 255), font=font)
    for y in range(0, h + 1, step):
        d.line([(0, y), (w, y)], fill=(0, 90, 255, 90), width=1)
        d.text((2, y + 2), str(y), fill=(0, 60, 200, 255), font=font)
    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    im.save(out)
    print("image_size=%dx%d grid_step=%d output=%s" % (w, h, step, os.path.abspath(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
