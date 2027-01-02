# -*- coding: utf-8 -*-
"""Shared deterministic image helpers for G03 local edits and version protection."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
NAMED_COLORS: Dict[str, Tuple[int, int, int]] = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (220, 50, 47),
    "green": (48, 160, 80), "blue": (38, 110, 200), "yellow": (240, 210, 40),
    "orange": (240, 140, 30), "purple": (140, 80, 180), "pink": (240, 120, 170),
    "gray": (128, 128, 128), "grey": (128, 128, 128), "brown": (140, 90, 50),
    "cyan": (30, 180, 200), "magenta": (210, 50, 190), "navy": (25, 50, 110),
    "teal": (20, 140, 140), "gold": (220, 175, 35), "silver": (190, 195, 200),
    "红": (220, 50, 47), "红色": (220, 50, 47), "绿": (48, 160, 80), "绿色": (48, 160, 80),
    "蓝": (38, 110, 200), "蓝色": (38, 110, 200), "黄": (240, 210, 40), "黄色": (240, 210, 40),
    "橙": (240, 140, 30), "橙色": (240, 140, 30), "紫": (140, 80, 180), "紫色": (140, 80, 180),
    "灰": (128, 128, 128), "灰色": (128, 128, 128), "黑": (0, 0, 0), "黑色": (0, 0, 0),
    "白": (255, 255, 255), "白色": (255, 255, 255), "棕": (140, 90, 50), "棕色": (140, 90, 50),
    "青": (30, 180, 200), "青色": (30, 180, 200), "粉": (240, 120, 170), "粉色": (240, 120, 170),
}


def parse_color(value: Any) -> Optional[Tuple[int, int, int]]:
    if value is None:
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        vals = list(value[:3])
        if all(isinstance(v, (int, float)) for v in vals):
            if max(vals) <= 1.0:
                return tuple(int(round(max(0, min(1, float(v))) * 255)) for v in vals)
            return tuple(int(max(0, min(255, round(float(v))))) for v in vals)
    if isinstance(value, dict):
        for k in ("rgb", "value", "color", "hex", "name"):
            if k in value:
                c = parse_color(value[k])
                if c: return c
        return None
    s = str(value).strip().lower()
    if not s: return None
    # Remove descriptive words around a hex code / rgb() / color name.
    m = re.search(r"#[0-9a-fA-F]{6}", s)
    if m:
        h = m.group(0)[1:]
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    m = re.search(r"#[0-9a-fA-F]{3}\b", s)
    if m:
        h = m.group(0)[1:]
        return tuple(int(c * 2, 16) for c in h)
    m = re.search(r"rgba?\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s)
    if m:
        return tuple(int(max(0, min(255, int(x)))) for x in m.groups())
    if s in NAMED_COLORS:
        return NAMED_COLORS[s]
    for k, v in NAMED_COLORS.items():
        if k in s and len(k) >= 2:
            return v
    return None


def classify_color_name(value: Any) -> str:
    s = str(value or "").lower()
    for k in ("red", "green", "blue", "yellow", "orange", "purple", "pink", "gray", "grey",
              "brown", "cyan", "magenta", "navy", "teal", "gold", "silver", "black", "white",
              "红", "绿", "蓝", "黄", "橙", "紫", "灰", "棕", "青", "粉", "黑", "白"):
        if k in s:
            return k
    return s


def parse_box(val: Any, w: int, h: int, normalized_hint: Optional[bool] = None) -> Optional[Tuple[int, int, int, int]]:
    if val is None:
        return None
    if isinstance(val, dict):
        lower = {str(k).lower(): v for k, v in val.items()}
        for k in ("bbox", "box", "rect", "region", "roi", "target_box", "mask_bbox", "bounds", "rectangle"):
            if k in lower and lower[k] is not None:
                return parse_box(lower[k], w, h, normalized_hint if normalized_hint is not None else lower.get("normalized"))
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
            if x2 is None and ww is not None: x2 = x + ww
            if y2 is None and hh is not None: y2 = y + hh
            if x2 is not None and y2 is not None:
                return finish_box([x, y, x2, y2], w, h, normalized_hint if normalized_hint is not None else lower.get("normalized"),
                                  lower.get("coord_space") or lower.get("space") or lower.get("units"))
        if "center" in lower and isinstance(lower["center"], (list, tuple)) and len(lower["center"]) == 2:
            cx, cy = [float(v) for v in lower["center"]]
            bw = ww if ww is not None else num("box_width")
            bh = hh if hh is not None else num("box_height")
            if bw and bh:
                return finish_box([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], w, h,
                                  normalized_hint if normalized_hint is not None else lower.get("normalized"),
                                  lower.get("coord_space"))
        if "polygon" in lower and isinstance(lower["polygon"], list):
            return parse_box(lower["polygon"], w, h, normalized_hint if normalized_hint is not None else lower.get("normalized"))
    if isinstance(val, (list, tuple)) and val:
        if all(isinstance(v, (list, tuple)) and len(v) >= 2 for v in val):
            xs = [float(v[0]) for v in val]; ys = [float(v[1]) for v in val]
            return finish_box([min(xs), min(ys), max(xs), max(ys)], w, h, normalized_hint)
        flat = []
        for v in val:
            if isinstance(v, (list, tuple)): flat.extend(v)
            elif isinstance(v, (int, float)): flat.append(v)
        if len(flat) >= 4 and all(isinstance(v, (int, float)) for v in flat[:4]):
            return finish_box([float(v) for v in flat[:4]], w, h, normalized_hint)
    return None


def finish_box(vals, w: int, h: int, normalized_hint: Optional[bool] = None,
               coord_space: Optional[str] = None) -> Optional[Tuple[int, int, int, int]]:
    x0, y0, x1, y1 = [float(v) for v in vals[:4]]
    cs = str(coord_space or "").lower()
    norm = normalized_hint is True or (normalized_hint is None and max(abs(x0), abs(y0), abs(x1), abs(y1)) <= 1.2) or "norm" in cs
    if norm:
        x0, x1 = x0 * w, x1 * w
        y0, y1 = y0 * h, y1 * h
    x0, x1 = sorted([x0, x1]); y0, y1 = sorted([y0, y1])
    box = (max(0, int(round(x0))), max(0, int(round(y0))), min(w, int(round(x1))), min(h, int(round(y1))))
    if box[2] - box[0] < 2 or box[3] - box[1] < 2:
        return None
    return box


def polygon_mask(points: Sequence[Sequence[float]], w: int, h: int, normalized: bool = False) -> np.ndarray:
    m = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(m)
    pts = [(float(x) * w if normalized else float(x), float(y) * h if normalized else float(y)) for x, y in points]
    if len(pts) >= 3:
        d.polygon(pts, fill=255)
    return np.array(m) > 127


def find_image_in_dir(d: str) -> Optional[str]:
    imgs = [p for p in __import__("glob").glob(os.path.join(d, "**", "*"), recursive=True)
            if os.path.isfile(p) and p.lower().endswith(IMAGE_EXTS)]
    if not imgs:
        return None
    # ignore mask/diff/comparison/thumbnails
    clean = [p for p in imgs if not any(t in os.path.basename(p).lower() for t in ("mask", "diff", "compare", "thumb"))]
    cands = clean or imgs
    return max(cands, key=os.path.getsize)


def estimate_background(arr: np.ndarray, box: Tuple[int, int, int, int]) -> Tuple[np.ndarray, float]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    ring = []
    pad = 3
    if y0 - pad >= 0: ring.append(arr[y0 - pad:y0, max(0, x0):min(w, x1)].reshape(-1, 3))
    if y1 + pad <= h: ring.append(arr[y1:min(h, y1 + pad), max(0, x0):min(w, x1)].reshape(-1, 3))
    if x0 - pad >= 0: ring.append(arr[max(0, y0):min(h, y1), x0 - pad:x0].reshape(-1, 3))
    if x1 + pad <= w: ring.append(arr[max(0, y0):min(h, y1), x1:min(w, x1 + pad)].reshape(-1, 3))
    pix = np.concatenate([r for r in ring if len(r)], axis=0).astype(float) if any(len(r) for r in ring) else np.zeros((0, 3))
    if not len(pix):
        return np.array([255, 255, 255], float), 0.0
    return np.median(pix, axis=0), float(np.mean(np.std(pix, axis=0)))


def fill_box_background(arr: np.ndarray, box: Tuple[int, int, int, int]) -> Tuple[np.ndarray, np.ndarray]:
    """Return array with box filled by locally estimated background, and bg color."""
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    bg, std = estimate_background(arr, box)
    out = arr.copy()
    if std <= 14.0 or x0 <= 0 or x1 >= w:
        out[y0:y1, x0:x1] = np.clip(np.round(bg), 0, 255).astype(np.uint8)[None, None, :]
        return out, bg
    for y in range(y0, y1):
        left = np.median(arr[y, max(0, x0 - 3):x0], axis=0) if x0 > 0 else None
        right = np.median(arr[y, x1:min(w, x1 + 3)], axis=0) if x1 < w else None
        if left is not None and right is not None:
            t = np.linspace(0, 1, x1 - x0)[:, None]
            row = left[None, :] * (1 - t) + right[None, :] * t
        else:
            row = np.repeat(bg[None, :], x1 - x0, axis=0)
        out[y, x0:x1] = np.clip(np.round(row), 0, 255).astype(np.uint8)
    return out, bg


def dominant_foreground_color(arr: np.ndarray, box: Tuple[int, int, int, int],
                              exclude_bg: Optional[np.ndarray] = None) -> Tuple[Tuple[int, int, int], np.ndarray]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    crop = arr[y0:y1, x0:x1].astype(float).reshape(-1, 3)
    if not len(crop):
        return (128, 128, 128), np.zeros(0, bool)
    bg = exclude_bg if exclude_bg is not None else estimate_background(arr, box)[0]
    dist = np.linalg.norm(crop - bg[None, :], axis=1)
    fg = dist > max(28.0, float(np.percentile(dist, 55)) if len(dist) > 5 else 28.0)
    if fg.sum() < 1:
        fg = dist > 15.0
    pix = crop[fg] if fg.sum() else crop
    # Prefer chromatic pixels if present, so colored object inside a bbox with black text is recolored correctly.
    sat = pix.max(axis=1) - pix.min(axis=1)
    if len(pix) and (sat > 25).sum() >= max(4, int(0.15 * len(pix))):
        pix = pix[sat > 25]
    c = np.median(pix, axis=0)
    return tuple(int(max(0, min(255, round(v)))) for v in c), fg


def object_mask(arr: np.ndarray, box: Tuple[int, int, int, int], bg: Optional[np.ndarray] = None,
                old_color: Optional[Tuple[int, int, int]] = None, threshold: float = 28.0) -> np.ndarray:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    if bg is None:
        bg, _ = estimate_background(arr, box)
    crop = arr[y0:y1, x0:x1].astype(float)
    dist_bg = np.linalg.norm(crop - bg[None, None, :], axis=2)
    m = dist_bg > threshold
    if old_color is not None:
        d_old = np.linalg.norm(crop - np.array(old_color, float)[None, None, :], axis=2)
        m_old = d_old < max(70.0, threshold * 2.4)
        # If old color pixels exist, restrict to them; retains dark text/axis if different color.
        if m_old.sum() >= max(4, int(0.1 * max(1, m.sum()))):
            m = m & m_old
    else:
        # If the non-bg pixels include a meaningful chromatic cluster, keep chromatic pixels and neutral dark text separate.
        pix = crop[m]
        if len(pix):
            sat = pix.max(axis=1) - pix.min(axis=1)
            if (sat > 25).sum() >= max(4, int(0.12 * len(pix))):
                sat_map = crop.max(axis=2) - crop.min(axis=2)
                # Chromatic object: keep saturated pixels + colored antialias fringe; exclude neutral black text.
                m = m & ((sat_map > 20) | ((dist_bg < max(75.0, threshold * 2.4)) & (sat_map > 6)))
    full = np.zeros((h, w), dtype=bool)
    full[y0:y1, x0:x1] = m
    return full


def soft_alpha_from_mask(arr: np.ndarray, mask: np.ndarray, bg: np.ndarray, low: float = 12.0, high: float = 70.0) -> np.ndarray:
    crop_dist = np.linalg.norm(arr.astype(float) - bg[None, None, :], axis=2)
    alpha = np.clip((crop_dist - low) / max(1e-6, high - low), 0, 1)
    # Dilate mask slightly to recover antialias fringe, but cap alpha to pixels near mask.
    m = Image.fromarray((mask.astype(np.uint8) * 255), "L")
    dil = np.array(m.filter(ImageFilter.MaxFilter(5))) > 0
    alpha = np.where(dil, alpha, 0.0)
    return alpha


def color_line_alpha(arr: np.ndarray, box: Tuple[int, int, int, int], bg: np.ndarray,
                     old_color: Tuple[int, int, int], mask: np.ndarray, tol: float = 85.0) -> np.ndarray:
    """Alpha matte along the background->old_color line; preserves neutral black text and white cut-outs."""
    h, w = arr.shape[:2]
    crop = arr.astype(float)
    old = np.array(old_color, float)
    v = old - bg
    denom = float(np.dot(v, v))
    if denom < 2500.0:
        return soft_alpha_from_mask(arr, mask, bg)
    diff = crop - bg[None, None, :]
    t = (diff @ v) / denom
    proj = bg[None, None, :] + t[..., None] * v[None, None, :]
    resid = np.linalg.norm(crop - proj, axis=2)
    dist_bg = np.linalg.norm(diff, axis=2)
    valid = (t > -0.08) & (t < 1.18) & (resid < tol) & (dist_bg > 7.0)
    m = Image.fromarray((mask.astype(np.uint8) * 255), "L")
    dil = np.array(m.filter(ImageFilter.MaxFilter(3))) > 0
    alpha = np.clip(t, 0.0, 1.0)
    alpha = np.where(valid & dil, alpha, 0.0)
    return alpha


def recolor(arr: np.ndarray, box: Tuple[int, int, int, int], new_color: Tuple[int, int, int],
            old_color: Optional[Tuple[int, int, int]] = None, protect_mask: Optional[np.ndarray] = None,
            preserve_shading: bool = True) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    bg, bg_std = estimate_background(arr, box)
    fg_color, _ = dominant_foreground_color(arr, box, bg if old_color is None else np.array(old_color, float))
    if old_color is None:
        old_color = fg_color
    full_mask = object_mask(arr, box, bg=bg, old_color=old_color)
    if protect_mask is not None:
        full_mask &= ~protect_mask
    crop = arr.astype(float)
    out = crop.copy()
    alpha = color_line_alpha(arr, box, bg, old_color, full_mask)
    if preserve_shading:
        # Luminance ratio relative to median old object luminance, clipped to keep contrast reasonable.
        lum = 0.299 * crop[..., 0] + 0.587 * crop[..., 1] + 0.114 * crop[..., 2]
        old_lum = 0.299 * old_color[0] + 0.587 * old_color[1] + 0.114 * old_color[2]
        ratio = np.clip(lum / max(1.0, old_lum), 0.55, 1.35)
        target = np.clip(np.array(new_color, float)[None, None, :] * ratio[..., None], 0, 255)
    else:
        target = np.broadcast_to(np.array(new_color, float)[None, None, :], crop.shape)
    blended = crop * (1 - alpha[..., None]) + target * alpha[..., None]
    # Keep pixels outside dilated mask literally identical.
    m = Image.fromarray((full_mask.astype(np.uint8) * 255), "L")
    support = np.array(m.filter(ImageFilter.MaxFilter(3))) > 0
    if protect_mask is not None:
        support &= ~protect_mask
    out = np.where(support[..., None], blended, crop)
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    changed = np.any(out != arr, axis=2)
    meta = {"op": "recolor", "old_color": list(old_color), "new_color": list(new_color),
            "background": [round(float(x), 1) for x in bg], "background_std": round(bg_std, 2),
            "mask_pixels": int(full_mask.sum()), "changed_pixels": int(changed.sum())}
    return out, full_mask, meta


def material_edit(arr: np.ndarray, box: Tuple[int, int, int, int], material: str,
                  base_color: Optional[Tuple[int, int, int]] = None,
                  replacement_arr: Optional[np.ndarray] = None,
                  old_color: Optional[Tuple[int, int, int]] = None,
                  protect_mask: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    """Deterministic approximation of material change inside the object mask.

    Supported keywords: matte/哑光, glossy/亮面/高光, metallic/金属, frosted/磨砂/粗糙,
    transparent/半透明/玻璃, gradient/渐变, texture/纹理.  If a replacement texture
    image is supplied, it is tiled across the mask with luminance modulation.
    """
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    bg, _ = estimate_background(arr, box)
    if old_color is None:
        old_color, _ = dominant_foreground_color(arr, box, bg)
    mask = object_mask(arr, box, bg=bg, old_color=old_color)
    if protect_mask is not None:
        mask &= ~protect_mask
    alpha_full = color_line_alpha(arr, box, bg, old_color, mask)
    alpha = alpha_full[y0:y1, x0:x1]
    if base_color is None:
        base_color = old_color
    mat = str(material or "").lower()
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(float)
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    # Local normalized coords 0..1
    u = (xx - x0) / bw
    v = (yy - y0) / bh
    target = arr[y0:y1, x0:x1].astype(float).copy()
    if replacement_arr is not None:
        # resize replacement to crop size and apply luminance modulation of original object
        rep_img = Image.fromarray(replacement_arr.astype(np.uint8), "RGB").resize((bw, bh), Image.LANCZOS)
        rep = np.array(rep_img).astype(float)
        lum = (0.299 * target[..., 0] + 0.587 * target[..., 1] + 0.114 * target[..., 2])
        rep_l = (0.299 * rep[..., 0] + 0.587 * rep[..., 1] + 0.114 * rep[..., 2])
        scale = np.clip((lum + 20) / np.maximum(20, np.median(lum)), 0.55, 1.35)
        target = np.clip(rep * scale[..., None], 0, 255)
        algorithm = "replacement-texture"
    elif any(k in mat for k in ("metal", "金属", "glossy", "亮面", "高光", "shiny", "chrome")):
        # cylindrical highlight + darker edge
        shade = 0.72 + 0.45 * np.exp(-((v - 0.28) ** 2) / 0.025) - 0.15 * np.abs(u - 0.5)
        shade = np.clip(shade, 0.55, 1.3)
        base = np.array(base_color, float)[None, None, :]
        target = np.clip(base * shade[..., None], 0, 255)
        # metallic warm/cool tint
        target[..., 0] = np.clip(target[..., 0] * 1.03, 0, 255)
        target[..., 2] = np.clip(target[..., 2] * 0.97, 0, 255)
        algorithm = "metallic-specular"
    elif any(k in mat for k in ("glass", "透明", "半透明", "transparent", "frosted", "毛玻璃")):
        opacity = 0.55 if "frosted" in mat or "毛玻璃" in mat else 0.42
        # backlight-ish lighter tint + edge highlight
        base = np.array(base_color, float)[None, None, :]
        tint = 0.75 * base + 0.25 * np.array([255, 255, 255])[None, None, :]
        edge = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v))
        rim = np.exp(-np.maximum(edge, 0) / 0.04)
        tinted = tint * (1 - 0.3 * rim[..., None]) + 255 * 0.3 * rim[..., None]
        # blend the material layer with underlying original, then outer alpha blends to background
        target = arr[y0:y1, x0:x1].astype(float) * (1 - opacity) + tinted * opacity
        if "frosted" in mat or "毛玻璃" in mat or "磨砂" in mat:
            rng = np.random.default_rng(7)
            noise = rng.normal(0, 8, size=target.shape)
            target = np.clip(target + noise, 0, 255)
        algorithm = "glass-translucent"
    elif any(k in mat for k in ("rough", "matte", "哑光", "磨砂", "粗糙", "rubber", "纸", "paper")):
        base = np.array(base_color, float)[None, None, :]
        lum = target.mean(axis=2) / max(1.0, target.mean())
        target = np.clip(base * lum[..., None], 0, 255)
        rng = np.random.default_rng(11)
        noise = rng.normal(0, 7, size=target.shape)
        target = np.clip(target + noise * 0.8, 0, 255)
        algorithm = "matte-noise"
    else:
        # gradient / textured generic material
        shade = 0.70 + 0.45 * (1 - v) + 0.10 * np.sin(u * 8.0)
        base = np.array(base_color, float)[None, None, :]
        target = np.clip(base * shade[..., None], 0, 255)
        algorithm = "gradient"
    crop_full = arr.astype(float).copy()
    crop_full[y0:y1, x0:x1] = target
    blended = arr.astype(float) * (1 - alpha_full[..., None]) + crop_full * alpha_full[..., None]
    support = alpha_full > 0.01
    out = np.where(support[..., None], blended, arr.astype(float))
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    changed = np.any(out != arr, axis=2)
    meta = {"op": "material", "material": material, "algorithm": algorithm,
            "base_color": list(base_color), "mask_pixels": int(mask.sum()), "changed_pixels": int(changed.sum())}
    return out, mask, meta


def _draw_shape_layer(w: int, h: int, box: Tuple[int, int, int, int], shape: str,
                      fill: Tuple[int, int, int], outline: Optional[Tuple[int, int, int]] = None,
                      outline_width: int = 2, supersample: int = 4) -> np.ndarray:
    """Draw a clean anti-aliased shape into box and return RGBA array (h,w,4)."""
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    ss = max(1, supersample)
    layer = Image.new("RGBA", (bw * ss, bh * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    s = str(shape or "rounded_rect").lower()
    lw = max(1, int(round(outline_width * ss)))
    oc = tuple(outline or (30, 30, 30)) + (255,)
    fc = tuple(fill) + (255,)
    pad = max(2, int(round(min(bw, bh) * 0.06))) * ss
    rect = [pad, pad, bw * ss - pad - 1, bh * ss - pad - 1]
    if any(k in s for k in ("circle", "ellipse", "圆形", "椭圆", "圆")):
        if "ellipse" in s or "椭圆" in s:
            d.ellipse(rect, fill=fc, outline=oc, width=lw)
        else:
            d.ellipse(rect, fill=fc, outline=oc, width=lw)
    elif any(k in s for k in ("rounded", "round", "圆角")):
        radius = int(min(rect[2] - rect[0], rect[3] - rect[1]) * 0.20)
        d.rounded_rectangle(rect, radius=max(2, radius), fill=fc, outline=oc, width=lw)
    elif any(k in s for k in ("triangle", "三角")):
        cx = (rect[0] + rect[2]) / 2
        d.polygon([(cx, rect[1]), (rect[2], rect[3]), (rect[0], rect[3])], fill=fc, outline=oc)
    elif any(k in s for k in ("diamond", "菱形")):
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        d.polygon([(cx, rect[1]), (rect[2], cy), (cx, rect[3]), (rect[0], cy)], fill=fc, outline=oc)
    elif any(k in s for k in ("hexagon", "六边形")):
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        rx, ry = (rect[2] - rect[0]) / 2, (rect[3] - rect[1]) / 2
        pts = [(cx + rx * math.cos(math.pi / 3 * i), cy + ry * math.sin(math.pi / 3 * i)) for i in range(6)]
        d.polygon(pts, fill=fc, outline=oc)
    elif any(k in s for k in ("star", "星")):
        cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
        rx, ry = (rect[2] - rect[0]) / 2, (rect[3] - rect[1]) / 2
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = 1.0 if i % 2 == 0 else 0.45
            pts.append((cx + rx * rad * math.cos(ang), cy + ry * rad * math.sin(ang)))
        d.polygon(pts, fill=fc, outline=oc)
    elif any(k in s for k in ("square", "rect", "square", "正方形", "矩形", "方形")):
        d.rectangle(rect, fill=fc, outline=oc, width=lw)
    else:
        # generic rounded card
        radius = max(2, int(min(rect[2] - rect[0], rect[3] - rect[1]) * 0.12))
        d.rounded_rectangle(rect, radius=radius, fill=fc, outline=oc, width=lw)
    layer = layer.resize((bw, bh), Image.LANCZOS)
    return np.array(layer)


def shape_edit(arr: np.ndarray, box: Tuple[int, int, int, int], shape: str,
               fill_color: Optional[Tuple[int, int, int]] = None,
               outline_color: Optional[Tuple[int, int, int]] = None,
               protect_mask: Optional[np.ndarray] = None,
               replacement_arr: Optional[np.ndarray] = None) -> Tuple[np.ndarray, np.ndarray, Dict[str, Any]]:
    """Replace the old object inside box by a clean shape (background restored around it)."""
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    bg, _ = estimate_background(arr, box)
    if fill_color is None:
        fill_color, _ = dominant_foreground_color(arr, box, bg)
    # Erase box background first
    erased, bg = fill_box_background(arr, box)
    if replacement_arr is not None:
        # replacement image mode: fit replacement into box preserving aspect ratio; keep background outside mask
        rep_img = Image.fromarray(replacement_arr.astype(np.uint8), "RGB").resize((x1 - x0, y1 - y0), Image.LANCZOS)
        rep = np.array(rep_img)
        # build object mask from replacement non-background (prefer alpha unavailable)
        rep_bg, _ = estimate_background(rep, (0, 0, x1 - x0, y1 - y0))
        m_crop = np.linalg.norm(rep.astype(float) - rep_bg[None, None, :], axis=2) > 24
        layer = np.zeros((h, w, 4), dtype=np.uint8)
        layer[y0:y1, x0:x1, :3] = rep
        layer[y0:y1, x0:x1, 3] = (m_crop.astype(np.uint8) * 255)
        layer_pil = Image.fromarray(layer, "RGBA")
        out_img = Image.fromarray(erased, "RGB").convert("RGBA")
        out_img.alpha_composite(layer_pil)
        out = np.array(out_img.convert("RGB"))
        mask_crop = m_crop
        mask = np.zeros((h, w), dtype=bool); mask[y0:y1, x0:x1] = mask_crop
        meta = {"op": "shape", "shape": "replacement_asset", "fill_color": list(fill_color),
                "mask_pixels": int(mask.sum()), "changed_pixels": int(np.any(out != arr, axis=2).sum())}
        return out, mask, meta
    # Draw shape layer and paste it into a full-size RGBA layer at the target box.
    crop_layer = _draw_shape_layer(w, h, box, shape, fill_color, outline_color)
    layer = np.zeros((h, w, 4), dtype=np.uint8)
    layer[y0:y1, x0:x1] = crop_layer
    # Protect mask: force original pixels where protected (rare inside target bbox)
    if protect_mask is not None:
        layer[protect_mask, 3] = 0
    base_img = Image.fromarray(erased, "RGB").convert("RGBA")
    base_img.alpha_composite(Image.fromarray(layer, "RGBA"))
    out = np.array(base_img.convert("RGB"))
    mask = layer[..., 3] > 0
    meta = {"op": "shape", "shape": shape, "fill_color": list(fill_color),
            "outline_color": list(outline_color) if outline_color else None,
            "mask_pixels": int(mask.sum()), "changed_pixels": int(np.any(out != arr, axis=2).sum())}
    return out, mask, meta


def composite_with_mask(original: np.ndarray, edited: np.ndarray, mask: np.ndarray,
                        feather: int = 0) -> Tuple[np.ndarray, int]:
    """Copy edited pixels only inside mask (optionally feathered), original pixels outside."""
    if edited.shape != original.shape:
        raise ValueError("original and edited shapes differ: %s vs %s" % (original.shape, edited.shape))
    m = mask.astype(np.uint8) * 255
    if feather > 0:
        m = np.array(Image.fromarray(m, "L").filter(ImageFilter.GaussianBlur(feather)))
    alpha = (m.astype(float) / 255.0)[..., None]
    out = original.astype(float) * (1 - alpha) + edited.astype(float) * alpha
    out = np.clip(np.round(out), 0, 255).astype(np.uint8)
    outside = ~(mask if feather == 0 else np.array(Image.fromarray(m, "L")) > 0)
    # verify outside equals original exactly
    out = np.where(outside[..., None], original, out)
    diff_outside = int(np.any(out[outside] != original[outside], axis=-1).sum()) if outside.any() else 0
    return out, diff_outside


def make_comparison(base_arr: np.ndarray, final_arr: np.ndarray, labels: Tuple[str, str] = ("Before", "After"),
                    gutter: int = 20, label_band: int = 44) -> Image.Image:
    h, w = base_arr.shape[:2]
    canvas = Image.new("RGB", (w * 2 + gutter, h + label_band), (250, 250, 250))
    canvas.paste(Image.fromarray(base_arr, "RGB"), (0, label_band))
    canvas.paste(Image.fromarray(final_arr, "RGB"), (w + gutter, label_band))
    d = ImageDraw.Draw(canvas)
    # Try a readable font; fallback default.
    font = None
    for p in (r"C:\Windows\Fonts\arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"):
        if os.path.isfile(p):
            try:
                font = ImageFont.truetype(p, 22); break
            except Exception:
                pass
    if font is None:
        try: font = ImageFont.load_default(22)
        except Exception: font = ImageFont.load_default()
    d.text((20, 10), labels[0], fill=(30, 30, 30), font=font)
    d.text((w + gutter + 20, 10), labels[1], fill=(30, 30, 30), font=font)
    d.line([(w + gutter // 2, label_band), (w + gutter // 2, label_band + h)], fill=(200, 200, 200), width=2)
    return canvas


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_rgb(path: str) -> Tuple[np.ndarray, str, Optional[Tuple[float, float]]]:
    im = Image.open(path)
    mode = im.mode
    dpi = im.info.get("dpi")
    arr = np.array(im.convert("RGB"))
    return arr, mode, dpi


def save_like(arr: np.ndarray, path: str, dpi: Optional[Tuple[float, float]] = None) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    im = Image.fromarray(arr, "RGB")
    kw = {}
    if dpi:
        try: kw["dpi"] = dpi
        except Exception: pass
    im.save(path, **kw)
