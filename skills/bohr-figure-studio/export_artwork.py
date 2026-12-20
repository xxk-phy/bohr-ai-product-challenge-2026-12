# -*- coding: utf-8 -*-
"""export_artwork.py — 科研图稿规范导出 + 基于真实文件的预检（评测入口脚本）。

用法（评测契约）：
    python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

只依赖 matplotlib / numpy / Pillow / pymupdf(fitz) / pypdf（标准库之外）。
输出：<输出目录>/<要求.json 的 file_name>、<输出目录>/preflight.json、result.json
"""
import importlib.util
import json
import os
import re
import sys
import traceback

import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text
from matplotlib.collections import Collection
from matplotlib.axes import Axes
from matplotlib.figure import Figure

# ----------------------------------------------------------------------------- spec
def load_spec(path):
    raw = json.load(open(path, encoding="utf-8"))
    if "requirements" in raw and isinstance(raw["requirements"], dict):
        raw = raw["requirements"]
    elif "spec" in raw and isinstance(raw["spec"], dict):
        raw = raw["spec"]
    s = {}
    s["journal"] = raw.get("journal")
    s["file_name"] = raw.get("file_name") or raw.get("filename") or "figure.pdf"
    fmt = raw.get("format")
    if not fmt and "." in s["file_name"]:
        fmt = s["file_name"].rsplit(".", 1)[-1]
    s["format"] = str(fmt or "PDF").upper().strip()
    if s["format"] == "TIF":
        s["format"] = "TIFF"
    s["width_mm"] = float(raw.get("width_mm") or raw.get("width") or 89)
    s["max_height_mm"] = raw.get("max_height_mm")
    s["max_height_mm"] = float(s["max_height_mm"]) if s["max_height_mm"] not in (None, "") else None
    s["dpi"] = float(raw.get("dpi") or 300)
    s["color_mode"] = raw.get("color_mode")
    s["compression"] = raw.get("compression")
    s["transparency_allowed"] = bool(raw.get("transparency_allowed", False))
    s["fonts"] = raw.get("fonts")
    s["min_line_width_pt"] = raw.get("min_line_width_pt")
    s["min_line_width_pt"] = float(s["min_line_width_pt"]) if s["min_line_width_pt"] not in (None, "") else None
    s["max_file_size_mb"] = raw.get("max_file_size_mb")
    s["max_file_size_mb"] = float(s["max_file_size_mb"]) if s["max_file_size_mb"] not in (None, "") else None
    return s, raw


# ----------------------------------------------------------------------------- module
def load_figure_module(script_path):
    sys.path.insert(0, os.path.dirname(os.path.abspath(script_path)))
    modname = "artwork_user_script"
    spec = importlib.util.spec_from_file_location(modname, script_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _call_make_figure(mod, s):
    fn = getattr(mod, "make_figure", None)
    if fn is None:
        for name in ("build_figure", "create_figure", "plot", "main"):
            if hasattr(mod, name):
                fn = getattr(mod, name)
                break
    if fn is None:
        raise RuntimeError("作图脚本中没有 make_figure()")
    for args in ((), (s,), (s,)):
        try:
            out = fn(*args)
        except TypeError:
            continue
        if isinstance(out, Figure):
            return out
        if isinstance(out, (tuple, list)):
            for x in out:
                if isinstance(x, Figure):
                    return x
    raise RuntimeError("make_figure() 未返回 matplotlib Figure")


# ----------------------------------------------------------------------------- style fix
def _blend_white(c):
    """把 RGBA 颜色按白底合成（c_out = a*c + (1-a)*1）。"""
    try:
        r, g, b, a = mpl.colors.to_rgba(c)
    except Exception:
        return c
    if a >= 0.999:
        return (r, g, b)
    return (a * r + (1 - a), a * g + (1 - a), a * b + (1 - a))


def _opaque_color(c):
    if c is None:
        return c
    if isinstance(c, str) and c.lower() == "none":
        return c
    try:
        r, g, b, a = mpl.colors.to_rgba(c)
    except Exception:
        return c
    if a < 0.999:
        return _blend_white(c)
    return c


def enforce_no_transparency(fig):
    """把所有半透明对象改为白底等效不透明。"""
    try:
        fig.patch.set_alpha(1.0)
        if fig.patch.get_facecolor()[3] < 1:
            fig.patch.set_facecolor(_blend_white(fig.patch.get_facecolor()))
    except Exception:
        pass
    for ax in fig.axes:
        try:
            ax.patch.set_alpha(1.0)
            ax.patch.set_facecolor(_blend_white(ax.patch.get_facecolor()))
        except Exception:
            pass
    for art in fig.findobj():
        try:
            a = art.get_alpha()
            if a is not None and a < 0.999:
                art.set_alpha(1.0)
        except Exception:
            pass
        if isinstance(art, Line2D):
            try:
                art.set_color(_opaque_color(art.get_color()))
                art.set_markerfacecolor(_opaque_color(art.get_markerfacecolor()))
                art.set_markeredgecolor(_opaque_color(art.get_markeredgecolor()))
            except Exception:
                pass
        elif isinstance(art, Patch):
            try:
                art.set_facecolor(_opaque_color(art.get_facecolor()))
                art.set_edgecolor(_opaque_color(art.get_edgecolor()))
            except Exception:
                pass
        elif isinstance(art, Collection):
            try:
                fc = [_opaque_color(c) for c in art.get_facecolor()]
                ec = [_opaque_color(c) for c in art.get_edgecolor()]
                art.set_facecolor(fc)
                art.set_edgecolor(ec)
            except Exception:
                pass
        if isinstance(art, Text):
            try:
                art.set_color(_opaque_color(art.get_color()))
            except Exception:
                pass
        try:
            if hasattr(art, "set_alpha"):
                pass
        except Exception:
            pass


def _fix_lw(obj, lw):
    try:
        cur = obj.get_linewidth()
        if isinstance(cur, (list, tuple)) or hasattr(cur, "__len__"):
            vals = [max(lw, float(x)) if x and x > 0 else x for x in cur]
            obj.set_linewidth(vals)
        else:
            if cur is not None and 0 < float(cur) < lw:
                obj.set_linewidth(lw)
    except Exception:
        pass


def enforce_min_linewidth(fig, lw):
    if not lw:
        return
    for art in fig.findobj():
        if isinstance(art, Line2D):
            _fix_lw(art, lw)
        elif isinstance(art, Patch):
            try:
                ec = art.get_edgecolor()
                if ec is not None and not (isinstance(ec, str) and ec == "none") and ec[3] > 0:
                    _fix_lw(art, lw)
            except Exception:
                pass
        elif isinstance(art, Collection):
            _fix_lw(art, lw)
    for ax in fig.axes:
        for sp in list(ax.spines.values()):
            _fix_lw(sp, lw)
        try:
            _fix_lw(ax.xaxis.get_gridlines()[0] if False else ax.xaxis, lw)
        except Exception:
            pass
        for gl in list(ax.get_xgridlines()) + list(ax.get_ygridlines()):
            _fix_lw(gl, lw)
        for tick in list(ax.xaxis.get_major_ticks()) + list(ax.xaxis.get_minor_ticks()) + list(ax.yaxis.get_major_ticks()) + list(ax.yaxis.get_minor_ticks()):
            for t in (tick.tick1line, tick.tick2line):
                _fix_lw(t, lw)
        try:
            leg = ax.get_legend()
            if leg is not None:
                fr = leg.get_frame()
                _fix_lw(fr, lw)
                for ln in leg.get_lines():
                    _fix_lw(ln, lw)
        except Exception:
            pass
        for cont in getattr(ax, "containers", []):
            for ch in getattr(cont, "lines", []):
                _fix_lw(ch, lw)


# ----------------------------------------------------------------------------- export
def set_figure_size(fig, s):
    w_in = s["width_mm"] / 25.4
    try:
        ow, oh = fig.get_size_inches()
        ow = float(ow); oh = float(oh)
    except Exception:
        ow, oh = w_in, w_in * 0.6
    if ow <= 0 or oh <= 0:
        ow, oh = w_in, w_in * 0.6
    h_in = oh * (w_in / ow)
    if s.get("max_height_mm"):
        maxh = s["max_height_mm"] / 25.4
        if h_in > maxh:
            h_in = maxh
    fig.set_size_inches(w_in, h_in, forward=True)
    return w_in, h_in


def export_file(fig, s, outdir):
    os.makedirs(outdir, exist_ok=True)
    dst = os.path.join(outdir, s["file_name"])
    fmt = s["format"]
    dpi = s["dpi"]
    if fmt == "TIFF":
        from PIL import Image
        tmp = os.path.join(outdir, "_render_tmp.png")
        fig.savefig(tmp, format="png", dpi=dpi, transparent=False, facecolor="white", edgecolor="none", bbox_inches=None)
        im = Image.open(tmp)
        im.load()
        cm = (s.get("color_mode") or "RGB")
        cmu = str(cm).upper()
        if cmu.startswith("CMYK"):
            im = im.convert("RGB").convert("CMYK")
        elif cmu.startswith("GRAY") or cmu in ("L", "GREY"):
            im = im.convert("L")
        else:
            if im.mode in ("RGBA", "P", "LA"):
                bg = Image.new("RGB", im.size, (255, 255, 255))
                rgba = im.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[-1])
                im = bg
            else:
                im = im.convert("RGB")
        comp = "tiff_lzw" if (str(s.get("compression") or "").lower() == "lzw") else "raw"
        im.save(dst, format="TIFF", dpi=(dpi, dpi), compression=comp)
        try:
            os.remove(tmp)
        except OSError:
            pass
    elif fmt == "PDF":
        mpl.rcParams["pdf.fonttype"] = 42
        fig.savefig(dst, format="pdf", dpi=dpi, transparent=False, facecolor="white", edgecolor="none", bbox_inches=None)
    elif fmt == "EPS":
        mpl.rcParams["ps.fonttype"] = 42
        fig.savefig(dst, format="eps", dpi=dpi, transparent=False, facecolor="white", edgecolor="none", bbox_inches=None)
    else:
        fig.savefig(dst, dpi=dpi, transparent=False, facecolor="white", bbox_inches=None)
    return dst


# ----------------------------------------------------------------------------- inspect
def _pdf_info(path):
    try:
        import fitz
    except Exception:
        import pymupdf as fitz
    d = fitz.open(path)
    info = {"readable": True, "pages": d.page_count, "format": "PDF"}
    page = d[0]
    r = page.rect
    info["width_mm"] = round(r.width * 25.4 / 72.0, 2)
    info["height_mm"] = round(r.height * 25.4 / 72.0, 2)
    # 字体
    fonts = []
    try:
        for f in page.get_fonts(full=True):
            # (xref, ext, type, basefont, name, encoding, referencer)
            ftype = f[2] if len(f) > 2 else ""
            fname = f[3] if len(f) > 3 else ""
            fonts.append((ftype or "", fname or ""))
    except Exception:
        pass
    info["fonts"] = fonts
    try:
        txt = page.get_text()
    except Exception:
        txt = ""
    info["text_len"] = len(txt.strip())
    # 线宽
    widths = []
    try:
        for dr in page.get_drawings():
            w = dr.get("width")
            if w is not None and w > 0:
                widths.append(float(w))
    except Exception:
        pass
    try:
        c = page.read_contents().decode("latin-1", "replace")
        for mm in re.finditer(r"([0-9]*\.?[0-9]+)\s+w(?![A-Za-z])", c):
            try:
                v = float(mm.group(1))
                if v > 0:
                    widths.append(v)
            except Exception:
                pass
    except Exception:
        c = ""
    info["widths"] = widths
    # 图片
    imgs = []
    try:
        for im in page.get_images(full=True):
            xref = im[0]
            pxw = im[2]; pxh = im[3]
            try:
                bbox = page.get_image_bbox(im)
                win = bbox.width / 72.0; hin = bbox.height / 72.0
                if win > 0 and hin > 0:
                    imgs.append({"px": [pxw, pxh], "dpi": min(pxw / win, pxh / hin)})
            except Exception:
                pass
    except Exception:
        pass
    info["images"] = imgs
    # 透明度痕迹
    raw = open(path, "rb").read()
    trans = False
    try:
        if re.search(rb"/SMask\b", raw):
            trans = True
        # ExtGState alpha
        for mm in re.finditer(rb"/(?:ca|CA)\s+([0-9.]+)", raw):
            try:
                if float(mm.group(1)) < 0.999:
                    trans = True
                    break
            except Exception:
                pass
    except Exception:
        pass
    info["has_transparency"] = trans
    d.close()
    return info


def _eps_info(path):
    raw = open(path, "rb").read()
    t = raw.decode("latin-1", "replace")
    info = {"readable": t.lstrip().startswith("%!PS"), "format": "EPS"}
    mm = re.search(r"%%(?:HiRes)?BoundingBox:\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", t)
    if mm:
        x0, y0, x1, y1 = [float(x) for x in mm.groups()]
        info["width_mm"] = round((x1 - x0) * 25.4 / 72.0, 2)
        info["height_mm"] = round((y1 - y0) * 25.4 / 72.0, 2)
    # 字体：Type 42 / 嵌入字体
    fonts = []
    for mm in re.finditer(r"%%(?:DocumentNeededResources|DocumentSuppliedResources):\s*(?:font|procset)?\s*([^\n]*)", t):
        pass
    embedded = bool(re.search(r"/FontType\s+(?:42|1)\b", t)) or ("%%BeginResource: font" in t)
    has_show = bool(re.search(r"\b(Tj|TJ|show)\b", t))
    # 字体名称
    names = re.findall(r"/([A-Za-z0-9_+\-]+)\s+findfont", t)
    info["fonts"] = names
    info["font_embedded"] = embedded
    info["text_len"] = 1 if has_show else 0
    widths = []
    for mm in re.finditer(r"([0-9]*\.?[0-9]+)\s+setlinewidth", t):
        try:
            widths.append(float(mm.group(1)))
        except Exception:
            pass
    for mm in re.finditer(r"([0-9]*\.?[0-9]+)\s+setmiterlimit", t):
        pass
    info["widths"] = widths
    # EPS 中内嵌位图
    info["has_raster"] = bool(re.search(r"\bcolorimage\b|\bimage\b", t))
    info["has_transparency"] = False
    return info


def _tiff_info(path):
    from PIL import Image
    im = Image.open(path)
    im.load()
    dpi = im.info.get("dpi") or (None, None)
    try:
        dx = float(dpi[0]); dy = float(dpi[1])
    except Exception:
        dx = dy = None
    mode = im.mode
    cmap = {"RGB": "RGB", "RGBA": "RGB", "CMYK": "CMYK", "L": "Grayscale", "LA": "Grayscale", "1": "Grayscale", "P": "RGB", "I;16": "Grayscale"}
    comp = im.info.get("compression")
    info = {"readable": True, "format": im.format, "mode": mode, "color_mode": cmap.get(mode, mode),
            "pixel": list(im.size), "dpi": [dx, dy] if dx else None,
            "compression": comp, "has_transparency": ("transparency" in im.info) or mode in ("RGBA", "LA", "PA")}
    if dx:
        info["width_mm"] = round(im.size[0] / dx * 25.4, 2)
        info["height_mm"] = round(im.size[1] / dy * 25.4, 2)
    im.close()
    return info


def inspect_file(path):
    ext = os.path.splitext(path)[1].lower().strip(".")
    if ext in ("tif", "tiff"):
        return _tiff_info(path)
    if ext == "pdf":
        return _pdf_info(path)
    if ext == "eps":
        return _eps_info(path)
    if ext in ("png", "jpg", "jpeg"):
        from PIL import Image
        im = Image.open(path)
        im.load()
        dpi = im.info.get("dpi") or (None, None)
        info = {"readable": True, "format": im.format, "mode": im.mode, "dpi": list(dpi) if dpi[0] else None,
                "width_mm": round(im.size[0] / float(dpi[0]) * 25.4, 2) if dpi[0] else None,
                "height_mm": round(im.size[1] / float(dpi[1]) * 25.4, 2) if dpi[1] else None}
        return info
    return {"readable": False}


def build_preflight(s, path):
    fmt = s["format"]
    info = inspect_file(path)
    size_bytes = os.path.getsize(path) if os.path.isfile(path) else 0
    size_mb = round(size_bytes / (1024.0 * 1024.0), 4)
    checks = {}
    # format
    got_fmt = str(info.get("format") or "").upper()
    if fmt == "TIFF":
        fmt_ok = got_fmt in ("TIFF", "TIF") and s["dpi"] and info.get("dpi")
    elif fmt == "PDF":
        fmt_ok = got_fmt == "PDF"
    elif fmt == "EPS":
        fmt_ok = got_fmt == "EPS"
    else:
        fmt_ok = got_fmt == fmt
    checks["format"] = {"required": fmt, "measured": got_fmt, "pass": bool(fmt_ok)}
    # width / height
    w = info.get("width_mm")
    tol = 0.5
    checks["width_mm"] = {"required": s["width_mm"], "measured": w, "pass": bool(w is not None and abs(w - s["width_mm"]) <= tol)}
    h = info.get("height_mm")
    if s.get("max_height_mm"):
        checks["height_mm"] = {"required": "<= %s" % _fmtnum(s["max_height_mm"]), "measured": h, "pass": bool(h is not None and h <= s["max_height_mm"] + 1e-6)}
    else:
        checks["height_mm"] = {"required": "any", "measured": h, "pass": bool(h is not None and h > 0)}
    # per-format
    if fmt == "TIFF":
        d = info.get("dpi")
        dmeas = round((d[0] + d[1]) / 2.0, 2) if d else None
        checks["dpi"] = {"required": s["dpi"], "measured": dmeas, "pass": bool(d and abs(d[0] - s["dpi"]) <= 1 and abs(d[1] - s["dpi"]) <= 1)}
        req_cm = (s.get("color_mode") or "RGB")
        got_cm = info.get("color_mode")
        norm = lambda x: {"L": "GRAYSCALE", "GRAYSCALE": "GRAYSCALE", "GREYSCALE": "GRAYSCALE"}.get(str(x).upper(), str(x).upper())
        checks["color_mode"] = {"required": req_cm, "measured": got_cm, "pass": bool(got_cm and norm(got_cm) == norm(req_cm))}
        if str(s.get("compression") or "").lower() == "lzw":
            got_c = info.get("compression")
            ok = got_c is not None and ("lzw" in str(got_c).lower())
            checks["compression"] = {"required": "LZW", "measured": got_c if got_c is not None else "none", "pass": bool(ok)}
    if fmt in ("PDF", "EPS"):
        # fonts
        if s.get("fonts") == "outline":
            fonts = info.get("fonts") or []
            no_font = len(fonts) == 0 and info.get("text_len", 0) == 0
            checks["fonts"] = {"required": "outline", "measured": "none" if no_font else ("present" if fonts else "text"), "pass": bool(no_font)}
        else:
            if fmt == "PDF":
                fonts = info.get("fonts") or []
                types = sorted(set(t for t, _ in fonts if t))
                non_t3 = any(t != "Type3" for t in types)
                ok = bool(fonts) and non_t3 and info.get("text_len", 0) > 0
                meas = ",".join(types) if types else "none"
            else:
                ok = bool(info.get("font_embedded")) or bool(info.get("fonts"))
                meas = "embedded" if info.get("font_embedded") else ("font" if info.get("fonts") else "none")
            checks["fonts"] = {"required": "embed", "measured": meas, "pass": bool(ok)}
        # line width
        widths = info.get("widths") or []
        minw = min(widths) if widths else None
        req_lw = s.get("min_line_width_pt")
        if req_lw is None:
            checks["min_line_width_pt"] = {"required": "any", "measured": round(minw, 3) if minw is not None else None, "pass": True}
        else:
            checks["min_line_width_pt"] = {"required": ">= %s" % _fmtnum(req_lw), "measured": round(minw, 3) if minw is not None else None, "pass": bool(minw is not None and minw >= req_lw - 1e-4)}
        # embedded bitmap dpi
        imgs = info.get("images") or []
        if fmt == "PDF" and imgs:
            eff = min([i["dpi"] for i in imgs if i.get("dpi")])
            checks["dpi"] = {"required": s["dpi"], "measured": round(eff, 1), "pass": bool(eff >= s["dpi"] - 1)}
    # transparency
    if not s["transparency_allowed"] or s["transparency_allowed"] is False:
        has_t = bool(info.get("has_transparency"))
        checks["transparency"] = {"required": "none", "measured": "present" if has_t else "none", "pass": not has_t}
    # file size
    if s.get("max_file_size_mb"):
        checks["file_size_mb"] = {"required": "<= %s" % _fmtnum(s["max_file_size_mb"]), "measured": size_mb, "pass": bool(size_mb <= s["max_file_size_mb"] + 1e-9)}
    else:
        checks["file_size_mb"] = {"required": "any", "measured": size_mb, "pass": True}
    return {"file": os.path.basename(path), "checks": checks, "all_pass": all(bool(c["pass"]) for c in checks.values())}


def _fmtnum(x):
    try:
        x = float(x)
        return int(x) if x == int(x) else x
    except Exception:
        return x


# ----------------------------------------------------------------------------- main
def run(req_path, script_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    s, raw = load_spec(req_path)
    mpl.rcParams.update({
        "pdf.fonttype": 42, "ps.fonttype": 42,
        "savefig.transparent": False,
        "font.family": "sans-serif",
        "font.sans-serif": ["DejaVu Sans", "Arial", "Liberation Sans", "Noto Sans CJK SC", "SimHei", "Microsoft YaHei"],
        "axes.unicode_minus": False,
    })
    if s.get("min_line_width_pt"):
        lw = s["min_line_width_pt"]
        mpl.rcParams["lines.linewidth"] = max(float(mpl.rcParams.get("lines.linewidth", 1.5)), lw)
        mpl.rcParams["axes.linewidth"] = max(float(mpl.rcParams.get("axes.linewidth", 0.8)), lw)
        mpl.rcParams["patch.linewidth"] = max(float(mpl.rcParams.get("patch.linewidth", 1.0)), lw)
        mpl.rcParams["xtick.major.width"] = max(float(mpl.rcParams.get("xtick.major.width", 0.8)), lw)
        mpl.rcParams["ytick.major.width"] = max(float(mpl.rcParams.get("ytick.major.width", 0.8)), lw)
        mpl.rcParams["grid.linewidth"] = max(float(mpl.rcParams.get("grid.linewidth", 0.8)), lw)
        mpl.rcParams["errorbar.capsize"] = mpl.rcParams.get("errorbar.capsize", 0)
    mod = load_figure_module(script_path)
    fig = _call_make_figure(mod, s)
    set_figure_size(fig, s)
    if not s["transparency_allowed"]:
        enforce_no_transparency(fig)
    if s.get("min_line_width_pt"):
        enforce_min_linewidth(fig, s["min_line_width_pt"])
    path = export_file(fig, s, outdir)
    pf = build_preflight(s, path)
    json.dump(pf, open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    payload = {"status": "ok", "file": pf["file"], "preflight": pf, "all_pass": pf["all_pass"],
               "text": json.dumps(pf, ensure_ascii=False)}
    try:
        rp = os.path.join(outdir, "result.json")
        if os.path.isfile(rp):
            old = json.load(open(rp, encoding="utf-8"))
            if isinstance(old, dict):
                old.update(payload); payload = old
        json.dump(payload, open(rp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    except Exception:
        pass
    print(json.dumps({"file": pf["file"], "all_pass": pf["all_pass"], "checks": {k: v["pass"] for k, v in pf["checks"].items()}}, ensure_ascii=False))
    return pf


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print("用法: export_artwork.py <要求.json> <作图脚本.py> <输出目录>")
        return 1
    try:
        run(a[0], a[1], a[2])
        return 0
    except Exception:
        traceback.print_exc()
        try:
            os.makedirs(a[2], exist_ok=True)
            json.dump({"all_pass": False, "error": traceback.format_exc()[-1500:], "checks": {}},
                      open(os.path.join(a[2], "preflight.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())