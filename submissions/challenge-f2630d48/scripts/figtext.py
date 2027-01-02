# -*- coding: utf-8 -*-
"""Deterministic, local text relabeling utilities for scientific figure labels.

No network and no image-generation model are required.  The module edits only the
pixels inside each label box, keeps all other pixels untouched, fits the exact
replacement text (including bilingual two-line labels and sub/superscripts) into
the box, and returns an auditable record for every edit.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


# Candidate fonts are intentionally explicit: Pillow's default bitmap font cannot
# render Chinese and silently produces tofu boxes for many scientific symbols.
CJK_FONT_NAMES = [
    "NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf", "NotoSansSC-Regular.otf",
    "Noto Sans SC (TrueType).otf", "NotoSansSC-Regular.ttf",
    "SourceHanSansSC-Regular.otf", "SourceHanSansCN-Regular.otf",
    "wqy-zenhei.ttc", "wqy-microhei.ttc", "DroidSansFallbackFull.ttf",
    "msyh.ttc", "msyh.ttf", "simhei.ttf", "simsun.ttc",
    "PingFang.ttc", "STHeiti Light.ttc", "Hiragino Sans GB.ttc",
]
CJK_BOLD_NAMES = [
    "NotoSansCJK-Bold.ttc", "NotoSansCJKsc-Bold.otf", "NotoSansSC-Bold.otf",
    "Noto Sans SC Bold (TrueType).otf", "NotoSansSC-Bold.ttf",
    "SourceHanSansSC-Bold.otf", "msyhbd.ttc", "msyhbd.ttf", "simhei.ttf",
    "PingFang.ttc",
]
LATIN_FONT_NAMES = [
    "NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf",
    "Arial.ttf", "arial.ttf", "Helvetica.ttc", "Helvetica.ttf",
    "NimbusSans-Regular.otf", "FreeSans.ttf", "calibri.ttf",
]
LATIN_BOLD_NAMES = [
    "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf",
    "Arial Bold.ttf", "arialbd.ttf", "NimbusSans-Bold.otf", "calibrib.ttf",
]
SERIF_NAMES = [
    "DejaVuSerif.ttf", "LiberationSerif-Regular.ttf", "times.ttf", "Times New Roman.ttf",
    "NimbusRoman-Regular.otf",
]
SERIF_BOLD_NAMES = [
    "DejaVuSerif-Bold.ttf", "LiberationSerif-Bold.ttf", "timesbd.ttf",
    "Times New Roman Bold.ttf", "NimbusRoman-Bold.otf",
]

FONT_DIRS = [
    "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"), "/System/Library/Fonts",
    "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
    r"C:\Windows\Fonts", os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
]
# matplotlib ships DejaVu fonts in every Python environment even when the OS has no
# fontconfig entries.  Adding this directory avoids an unnecessary failure.
try:
    import matplotlib
    FONT_DIRS.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf"))
except Exception:
    pass


def _index_fonts() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for d in FONT_DIRS:
        if not d or not os.path.isdir(d):
            continue
        for p in glob.glob(os.path.join(d, "**", "*"), recursive=True):
            if p.lower().endswith((".ttf", ".otf", ".ttc")):
                out.setdefault(os.path.basename(p).lower(), p)
    return out


_FONT_INDEX: Optional[Dict[str, str]] = None


def font_index() -> Dict[str, str]:
    global _FONT_INDEX
    if _FONT_INDEX is None:
        _FONT_INDEX = _index_fonts()
    return _FONT_INDEX


def find_font(text: str, family: str = "auto", bold: bool = False) -> Tuple[str, str]:
    """Return (font_path, descriptive_name). Raises RuntimeError if no usable font."""
    override = os.environ.get("FIGURE_FONT", "").strip()
    idx = font_index()
    family_l = (family or "auto").lower()
    cjk = has_cjk(text)
    if family_l in ("serif", "times", "roman"):
        names = SERIF_BOLD_NAMES if bold else SERIF_NAMES
        if cjk:
            names = (CJK_BOLD_NAMES if bold else CJK_FONT_NAMES) + names
    elif cjk:
        names = CJK_BOLD_NAMES if bold else CJK_FONT_NAMES
    else:
        names = LATIN_BOLD_NAMES if bold else LATIN_FONT_NAMES
    if override and os.path.isfile(override):
        return override, os.path.basename(override)
    for n in names:
        p = idx.get(n.lower())
        if p:
            return p, n
    # Last-resort glob for any CJK-capable font when Chinese is present.
    if cjk:
        for key, p in idx.items():
            if any(k in key for k in ("cjk", "noto sans sc", "source han", "wqy", "simhei", "msyh", "pingfang", "hiragino")):
                return p, os.path.basename(p)
    # Last-resort: any font file that Pillow can open.
    for p in sorted(idx.values()):
        try:
            ImageFont.truetype(p, 24)
            return p, os.path.basename(p)
        except Exception:
            continue
    raise RuntimeError(
        "No TrueType/OpenType font found. Install fonts-noto-cjk (Linux) and retry. "
        "Do NOT render Chinese with Pillow's default bitmap font."
    )


# Common LaTeX-ish symbols accepted in replacement strings.  We only normalize
# notation; the semantic text is never translated or shortened.
_LATEX_REPLACEMENTS = [
    (r"\\mu\b", "μ"), (r"\\micro\b", "µ"), (r"\\times\b", "×"), (r"\\cdot\b", "·"),
    (r"\\pm\b", "±"), (r"\\degree\b", "°"), (r"\\circ\b", "°"), (r"\\%", "%"),
    (r"\\alpha\b", "α"), (r"\\beta\b", "β"), (r"\\gamma\b", "γ"), (r"\\delta\b", "δ"),
    (r"\\theta\b", "θ"), (r"\\lambda\b", "λ"), (r"\\sigma\b", "σ"), (r"\\phi\b", "φ"),
    (r"\\Delta\b", "Δ"), (r"\\Omega\b", "Ω"), (r"\\rightarrow\b", "→"), (r"\\to\b", "→"),
    (r"\\leftarrow\b", "←"), (r"\\leftrightarrow\b", "↔"), (r"\\leq?\b", "≤"), (r"\\geq?\b", "≥"),
    (r"\\sim\b", "~"), (r"\\approx\b", "≈"), (r"\\,", " "), (r"\\;", " "), (r"\\!", ""),
]


def normalize_text(text: str) -> str:
    """Normalize LaTeX sub/superscript markup into our simple rich-text syntax.

    The original characters are preserved; e.g. ``CO$_{2}$`` and ``<sub>2</sub>``
    both become ``CO_{2}``.  Plain Unicode ``CO₂`` is left untouched.
    """
    t = str(text).replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"<sub>(.*?)</sub>", r"_{\1}", t, flags=re.S)
    t = re.sub(r"<sup>(.*?)</sup>", r"^{\1}", t, flags=re.S)
    t = t.replace("<b>", "").replace("</b>", "").replace("<i>", "").replace("</i>", "")
    t = t.replace("$", "")
    t = re.sub(r"\\(?:mathrm|text|textrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}", r"\1", t)
    for pat, rep in _LATEX_REPLACEMENTS:
        t = re.sub(pat, rep, t)
    # Unbraced single-token numeric sub/superscripts, e.g. CO_2 or m^2.
    # Restrict to digits so identifiers such as sample_name are not corrupted.
    t = re.sub(r"(?<=[A-Za-z0-9\)\]])_([0-9])", r"_{\1}", t)
    t = re.sub(r"\^([0-9+\-])", r"^{\1}", t)
    return t.strip()


@dataclass
class Run:
    text: str
    style: str = "normal"  # normal | sub | sup


def parse_rich_line(line: str) -> List[Run]:
    """Parse a single line into styled runs. Supports _{...}, ^{...}, Unicode."""
    line = normalize_text(line)
    runs: List[Run] = []
    pos = 0
    pattern = re.compile(r"(_\{[^{}]*\}|\^\{[^{}]*\})")
    for m in pattern.finditer(line):
        if m.start() > pos:
            runs.append(Run(line[pos:m.start()], "normal"))
        tok = m.group(0)
        style = "sub" if tok.startswith("_") else "sup"
        runs.append(Run(tok[2:-1], style))
        pos = m.end()
    if pos < len(line):
        runs.append(Run(line[pos:], "normal"))
    if not runs:
        runs = [Run("", "normal")]
    return runs


def plain_from_rich(text: str) -> str:
    t = normalize_text(text)
    t = re.sub(r"[_^]\{([^{}]*)\}", r"\1", t)
    return t


@dataclass
class TextLayout:
    lines: List[List[Run]]
    font_sizes: List[int]
    line_widths: List[float]
    line_heights: List[float]
    total_width: float
    total_height: float
    base_size: int
    font_path: str
    font_name: str
    small_font_path: str
    line_spacing: float = 1.18


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, max(4, int(size)))


def _run_fonts(base_path: str, small_path: str, base_size: int):
    return _font(base_path, base_size), _font(small_path, max(4, int(round(base_size * 0.68))))


def _line_metrics(draw: ImageDraw.ImageDraw, runs: List[Run], f_norm, f_small, base_size: int) -> Tuple[float, float, float]:
    """Return width, ascent, descent relative to the normal baseline."""
    width = 0.0
    asc = float(f_norm.getmetrics()[0])
    desc = float(f_norm.getmetrics()[1])
    shift = max(1.0, base_size * 0.22)
    for r in runs:
        f = f_norm if r.style == "normal" else f_small
        width += float(draw.textlength(r.text, font=f))
        a, d = f.getmetrics()
        if r.style == "sub":
            desc = max(desc, d + shift)
        elif r.style == "sup":
            asc = max(asc, a + shift)
    return width, asc, desc


def _break_tokens(runs: List[Run]) -> List[List[Run]]:
    """Break into single-character-ish runs preserving style, with break hints."""
    # We keep chunks; greedy wrapping operates on a list of (run, text_piece).
    out: List[Run] = []
    for r in runs:
        if r.style != "normal":
            out.append(r)
        else:
            # split after whitespace / slash / CJK char to make break positions
            buf = ""
            for ch in r.text:
                buf += ch
                if ch.isspace() or ch in "/-_" or CJK_RE.match(ch):
                    out.append(Run(buf, "normal"))
                    buf = ""
            if buf:
                out.append(Run(buf, "normal"))
    return [out]


def _wrap_single_line(draw, runs: List[Run], f_norm, f_small, base_size: int, max_width: float) -> List[List[Run]]:
    if max_width <= 0:
        return [runs]
    pieces: List[Run] = []
    for r in runs:
        if r.style != "normal":
            pieces.append(r)
        else:
            buf = ""
            for ch in r.text:
                buf += ch
                if ch.isspace() or ch in "/-_" or CJK_RE.match(ch):
                    pieces.append(Run(buf, "normal"))
                    buf = ""
            if buf:
                pieces.append(Run(buf, "normal"))
    lines: List[List[Run]] = []
    cur: List[Run] = []
    cur_w = 0.0
    for piece in pieces:
        w, _, _ = _line_metrics(draw, [piece], f_norm, f_small, base_size)
        if cur and cur_w + w > max_width and piece.text.strip():
            lines.append(cur)
            cur = [Run(piece.text.lstrip(), piece.style)]
            cur_w, _, _ = _line_metrics(draw, cur, f_norm, f_small, base_size)
        else:
            if not cur and not piece.text.strip():
                continue
            cur.append(piece)
            cur_w += w
    if cur:
        lines.append(cur)
    if not lines:
        lines = [[Run("", "normal")]]
    return lines


def layout_text(text: str, draw: ImageDraw.ImageDraw, max_width: float, max_height: float,
                box_height: int, family: str = "auto", bold: bool = False,
                min_size: int = 8, max_size: Optional[int] = None) -> TextLayout:
    """Find the largest font size whose wrapped layout fits max_width x max_height."""
    # Strip outer whitespace on each explicit line but keep internal spacing.
    raw_lines = [ln.strip() for ln in normalize_text(text).split("\n")]
    raw_lines = [ln for ln in raw_lines if ln != ""] or [""]
    path, name = find_font(text, family=family, bold=bold)
    small_path = path
    # For mixed CJK/Latin, using the CJK font for Latin is visually acceptable and
    # avoids missing glyphs.  For Latin-only text we still try the Latin font first.
    if max_size is None:
        max_size = max(8, int(round(box_height * 0.82)))
    top = max(min_size, int(max_size))
    chosen: Optional[TextLayout] = None
    for size in range(top, min_size - 1, -1):
        f_norm, f_small = _run_fonts(path, small_path, size)
        wrapped: List[List[Run]] = []
        for ln in raw_lines:
            runs = parse_rich_line(ln)
            wrapped.extend(_wrap_single_line(draw, runs, f_norm, f_small, size, max_width))
        widths, ascents, descents = [], [], []
        for runs in wrapped:
            w, a, d = _line_metrics(draw, runs, f_norm, f_small, size)
            widths.append(w)
            ascents.append(a)
            descents.append(d)
        line_gap = size * 0.16
        total_h = sum(ascents) + sum(descents) + line_gap * max(0, len(wrapped) - 1)
        total_w = max(widths) if widths else 0.0
        candidate = TextLayout(wrapped, [size] * len(wrapped), widths,
                               [ascents[i] + descents[i] for i in range(len(wrapped))],
                               total_w, total_h, size, path, name, small_path)
        chosen = candidate
        if total_w <= max_width + 0.5 and total_h <= max_height + 0.5:
            return candidate
    # Return the smallest candidate even if it still overflows; caller may expand
    # the box or shrink further and records the overflow in the audit.
    if chosen is None:
        raise RuntimeError("empty text layout")
    return chosen


def measure_text(text: str, size: int, family: str = "auto", bold: bool = False) -> Tuple[float, float, str, str]:
    """Measure text with a temporary draw object (useful for placement decisions)."""
    path, name = find_font(text, family=family, bold=bold)
    f_norm, f_small = _run_fonts(path, path, size)
    tmp = Image.new("RGB", (8, 8))
    d = ImageDraw.Draw(tmp)
    lines = [parse_rich_line(ln) for ln in normalize_text(text).split("\n")] or [[Run("", "normal")]]
    widths, heights = [], []
    for runs in lines:
        w, a, desc = _line_metrics(d, runs, f_norm, f_small, size)
        widths.append(w); heights.append(a + desc)
    return max(widths), sum(heights) + size * 0.16 * max(0, len(lines) - 1), path, name


def draw_layout_on_box(img: Image.Image, box: Tuple[int, int, int, int], text: str,
                       color: Tuple[int, int, int] = (20, 20, 20), family: str = "auto",
                       bold: bool = False, align: str = "center", valign: str = "center",
                       padding: int = 2, min_size: int = 8, max_size: Optional[int] = None
                       ) -> Tuple[bool, Dict[str, Any]]:
    """Draw already-fitted text inside an erased box (in place on PIL image)."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    inner_w = max(1, bw - 2 * padding)
    inner_h = max(1, bh - 2 * padding)
    d = ImageDraw.Draw(img)
    layout = layout_text(text, d, inner_w, inner_h, bh, family=family, bold=bold,
                         min_size=min_size, max_size=max_size)
    fits = layout.total_width <= inner_w + 0.5 and layout.total_height <= inner_h + 0.5
    # Vertical start
    if valign == "top":
        y = y0 + padding
    elif valign == "bottom":
        y = y1 - padding - layout.total_height
    else:
        y = y0 + padding + (inner_h - layout.total_height) / 2.0
    f_norm, f_small = _run_fonts(layout.font_path, layout.small_font_path, layout.base_size)
    shift = max(1.0, layout.base_size * 0.22)
    line_gap = layout.base_size * 0.16
    for i, runs in enumerate(layout.lines):
        line_w, asc, desc = _line_metrics(d, runs, f_norm, f_small, layout.base_size)
        if align == "left":
            x = x0 + padding
        elif align == "right":
            x = x1 - padding - line_w
        else:
            x = x0 + padding + (inner_w - line_w) / 2.0
        baseline = y + asc
        for r in runs:
            f = f_norm if r.style == "normal" else f_small
            yy = baseline
            if r.style == "sub":
                yy = baseline + shift
            elif r.style == "sup":
                yy = baseline - shift
            d.text((x, yy), r.text, font=f, fill=tuple(int(c) for c in color), anchor="ls")
            x += float(d.textlength(r.text, font=f))
        y += asc + desc + line_gap
    meta = {
        "font_path": layout.font_path, "font_name": layout.font_name,
        "font_size": layout.base_size, "lines": ["".join(r.text for r in ln) for ln in layout.lines],
        "layout_width": round(layout.total_width, 2), "layout_height": round(layout.total_height, 2),
        "box_width": bw, "box_height": bh, "fits_box": bool(fits),
        "align": align, "valign": valign,
        "plain_text": plain_from_rich(text),
    }
    return fits, meta


def _sample_border(arr: np.ndarray, box: Tuple[int, int, int, int]) -> Tuple[np.ndarray, float]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    ring = []
    pad = 2
    if y0 - pad >= 0:
        ring.append(arr[y0 - pad:y0, max(0, x0):min(w, x1)].reshape(-1, 3))
    if y1 + pad <= h:
        ring.append(arr[y1:min(h, y1 + pad), max(0, x0):min(w, x1)].reshape(-1, 3))
    if x0 - pad >= 0:
        ring.append(arr[max(0, y0):min(h, y1), x0 - pad:x0].reshape(-1, 3))
    if x1 + pad <= w:
        ring.append(arr[max(0, y0):min(h, y1), x1:min(w, x1 + pad)].reshape(-1, 3))
    if not ring:
        return np.array([255, 255, 255], dtype=float), 255.0
    pix = np.concatenate([r for r in ring if len(r)], axis=0).astype(float)
    if not len(pix):
        return np.array([255, 255, 255], dtype=float), 255.0
    bg = np.median(pix, axis=0)
    std = float(np.mean(np.std(pix, axis=0)))
    return bg, std


def estimate_ink_color(arr: np.ndarray, box: Tuple[int, int, int, int], bg: np.ndarray) -> Tuple[int, int, int]:
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = box
    crop = arr[max(0, y0):min(h, y1), max(0, x0):min(w, x1)].reshape(-1, 3).astype(float)
    if not len(crop):
        return (20, 20, 20)
    dist = np.linalg.norm(crop - bg[None, :], axis=1)
    ink = crop[dist > max(35.0, float(np.percentile(dist, 55)))]
    if len(ink) < 3:
        ink = crop[np.argsort(dist)[-max(3, len(crop) // 20):]]
    c = np.median(ink, axis=0)
    return tuple(int(max(0, min(255, round(v)))) for v in c)


def erase_box(arr: np.ndarray, box: Tuple[int, int, int, int]) -> Tuple[np.ndarray, Tuple[int, int, int], str]:
    """Erase label box using locally estimated background; returns new arr, ink guess, method."""
    h, w = arr.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(0, min(w, x0)), max(0, min(h, y0))
    x1, y1 = max(x0, min(w, x1)), max(y0, min(h, y1))
    bg, std = _sample_border(arr, (x0, y0, x1, y1))
    ink = estimate_ink_color(arr, (x0, y0, x1, y1), bg)
    out = arr.copy()
    if x1 <= x0 or y1 <= y0:
        return out, ink, "empty"
    if std <= 14.0:
        out[y0:y1, x0:x1] = np.clip(np.round(bg), 0, 255).astype(np.uint8)[None, None, :]
        return out, ink, "solid-median"
    # Non-uniform background: interpolate row-wise from left/right border strips.
    for y in range(y0, y1):
        left = np.median(arr[y, max(0, x0 - 3):x0], axis=0) if x0 > 0 else None
        right = np.median(arr[y, x1:min(w, x1 + 3)], axis=0) if x1 < w else None
        if left is not None and right is not None:
            t = np.linspace(0, 1, x1 - x0)[:, None]
            row = left[None, :] * (1 - t) + right[None, :] * t
        else:
            row = np.repeat(bg[None, :], x1 - x0, axis=0)
        out[y, x0:x1] = np.clip(np.round(row), 0, 255).astype(np.uint8)
    return out, ink, "row-interpolated"


def clip_box(box: Sequence[float], w: int, h: int) -> Tuple[int, int, int, int]:
    x0, y0, x1, y1 = box
    x0, x1 = sorted([float(x0), float(x1)])
    y0, y1 = sorted([float(y0), float(y1)])
    return (max(0, int(round(x0))), max(0, int(round(y0))),
            min(w, int(round(x1))), min(h, int(round(y1))))


def _maybe_expand_box(box: Tuple[int, int, int, int], text: str, img_w: int, img_h: int,
                      family: str, bold: bool, protected: List[Tuple[int, int, int, int]],
                      arr: Optional[np.ndarray] = None) -> Tuple[int, int, int, int]:
    """Keep the original box unless the text would otherwise become unreadably small.

    When expansion is needed, candidates are scored by how many non-background
    (graphic) pixels they would cover, so a label grows into whitespace rather than
    across a nearby curve or arrow.
    """
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    max_size = max(8, int(round(bh * 0.82)))
    # Measure at maximum possible size: if it fits, keep the exact box.
    w_max, h_max, _, _ = measure_text(text, max_size, family=family, bold=bold)
    if w_max <= max(1, bw - 4) and h_max <= max(1, bh - 4):
        return box
    # If even a small-ish readable size fits in the original box, keep it.
    target = max(10, int(round(max_size * 0.55)))
    need_w, need_h, _, _ = measure_text(text, target, family=family, bold=bold)

    def overlaps(a):
        ax0, ay0, ax1, ay1 = a
        for p in protected:
            px0, py0, px1, py1 = p
            if min(ax1, px1) > max(ax0, px0) + 1 and min(ay1, py1) > max(ay0, py0) + 1:
                return True
        return False

    bg = None
    if arr is not None:
        bg, _ = _sample_border(arr, box)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    candidates = []
    for scale_w in (1.0, 1.15, 1.3, 1.5, 1.75, 2.0):
        for scale_h in (1.0, 1.2, 1.4, 1.65, 1.95):
            wW = int(min(img_w, max(bw, round((max(bw, need_w * 1.05 + 8)) * scale_w) if scale_w > 1 else max(bw, need_w * 1.05 + 8))))
            wH = int(min(img_h, max(bh, round((max(bh, need_h * 1.05 + 8)) * scale_h) if scale_h > 1 else max(bh, need_h * 1.05 + 8))))
            for anchor in ("center", "down", "up", "right", "left"):
                if anchor == "center":
                    nx0 = int(round(cx - wW / 2)); ny0 = int(round(cy - wH / 2))
                elif anchor == "down":
                    nx0 = int(round(cx - wW / 2)); ny0 = y0
                elif anchor == "up":
                    nx0 = int(round(cx - wW / 2)); ny0 = y1 - wH
                elif anchor == "right":
                    nx0 = x0; ny0 = int(round(cy - wH / 2))
                else:
                    nx0 = x1 - wW; ny0 = int(round(cy - wH / 2))
                nx0 = max(0, min(img_w - wW, nx0)); ny0 = max(0, min(img_h - wH, ny0))
                cand = (nx0, ny0, nx0 + wW, ny0 + wH)
                if overlaps(cand):
                    continue
                # Verify text actually fits at >= target inside the candidate.
                cw, ch = wW - 4, wH - 4
                tw, th, _, _ = measure_text(text, target, family=family, bold=bold)
                if tw > cw or th > ch:
                    continue
                dark_ratio = 0.0
                if arr is not None and bg is not None:
                    mask = np.zeros(arr.shape[:2], dtype=bool)
                    mask[ny0:ny0 + wH, nx0:nx0 + wW] = True
                    mask[y0:y1, x0:x1] = False
                    added = arr[mask].astype(float)
                    if len(added):
                        dark_ratio = float(np.mean(np.linalg.norm(added - bg[None, :], axis=1) > 40.0))
                area_ratio = (wW * wH) / max(1.0, bw * bh)
                score = dark_ratio * 8.0 + area_ratio + (0.3 if cand != box else 0.0)
                candidates.append((score, cand))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]
    # Second attempt with a slightly smaller target before accepting a tiny font.
    target2 = max(9, int(round(max_size * 0.42)))
    tw2, th2, _, _ = measure_text(text, target2, family=family, bold=bold)
    extra_h = max(0, int(round(th2 + 8 - bh)))
    extra_w = max(0, int(round(tw2 + 8 - bw)))
    if extra_h == 0 and extra_w == 0:
        return box
    nx0 = max(0, x0 - extra_w // 2); ny0 = max(0, y0 - extra_h // 2)
    nx1 = min(img_w, x1 + extra_w - (x0 - nx0)); ny1 = min(img_h, y1 + extra_h - (y0 - ny0))
    return (nx0, ny0, nx1, ny1)


def compute_overlaps(boxes: List[Tuple[int, int, int, int]], protected: List[Tuple[int, int, int, int]]) -> List[Dict[str, Any]]:
    issues = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
            ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
            if ix1 > ix0 and iy1 > iy0:
                issues.append({"type": "label_overlap", "i": i, "j": j,
                               "area": (ix1 - ix0) * (iy1 - iy0)})
    for i, a in enumerate(boxes):
        for j, p in enumerate(protected):
            ix0, iy0 = max(a[0], p[0]), max(a[1], p[1])
            ix1, iy1 = min(a[2], p[2]), min(a[3], p[3])
            if ix1 > ix0 and iy1 > iy0:
                issues.append({"type": "protected_overlap", "label_index": i, "protected_index": j,
                               "area": (ix1 - ix0) * (iy1 - iy0)})
    return issues
