# -*- coding: utf-8 -*-
"""figlib.py — 科研图稿规范导出与实测预检的公共库（纯标准库 + matplotlib/PIL/pymupdf 可选）。"""
import json
import os
import re
import shutil

INCH = {"mm": 1 / 25.4, "cm": 1 / 2.54, "in": 1.0, "inch": 1.0, "inches": 1.0, "pt": 1 / 72.0}


def _flat(d, out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            kl = str(k).lower()
            if isinstance(v, dict):
                _flat(v, out)
            else:
                out.setdefault(kl, v)
    return out


def _find(f, keys):
    for k in keys:
        if k in f and f[k] not in (None, ""):
            return f[k]
    # 子串匹配（如 max_file_size_kb 命中 file_size）
    for k in keys:
        for kk, vv in f.items():
            if k in kk and vv not in (None, ""):
                return vv
    return None


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else None


def parse_spec(spec):
    f = _flat(spec)
    s = {}
    fn = _find(f, ["file_name", "filename", "output_name", "file", "name"])
    s["file_name"] = str(fn) if fn else None
    fmt = _find(f, ["format", "file_format", "target_format", "fmt", "export_format"])
    if not fmt and s["file_name"] and "." in s["file_name"]:
        fmt = s["file_name"].rsplit(".", 1)[1]
    s["format"] = (str(fmt).lower().strip(".") if fmt else "pdf")
    if s["format"] == "tif":
        s["format"] = "tiff"
    # 物理尺寸
    w = _num(_find(f, ["width_mm", "width_in_mm", "fig_width_mm"]))
    h = _num(_find(f, ["height_mm", "height_in_mm", "fig_height_mm"]))
    if w and h:
        s["width_in"] = w / 25.4
        s["height_in"] = h / 25.4
    else:
        wi = _num(_find(f, ["width_in", "width_inch", "width_inches", "fig_width_in"]))
        hi = _num(_find(f, ["height_in", "height_inch", "height_inches", "fig_height_in"]))
        if wi and hi:
            s["width_in"], s["height_in"] = wi, hi
        else:
            wc = _num(_find(f, ["width_cm"]))
            hc = _num(_find(f, ["height_cm"]))
            if wc and hc:
                s["width_in"], s["height_in"] = wc / 2.54, hc / 2.54
            else:
                s["width_in"] = s["height_in"] = None
    s["dpi"] = _num(_find(f, ["dpi", "resolution", "dpi_required", "min_dpi"]))
    cm = _find(f, ["color_mode", "color_space", "colorspace", "colour_mode", "mode"])
    s["color_mode"] = str(cm).upper().replace("GREYSCALE", "L").replace("GRAYSCALE", "L").replace("GREY", "L") if cm else None
    if s["color_mode"] in ("RGB", "RGBA"):
        s["color_mode"] = "RGB"
    s["compression"] = (_find(f, ["compression", "compress", "tiff_compression"]) or None)
    s["compression"] = str(s["compression"]).lower() if s["compression"] else None
    s["font"] = _find(f, ["font", "font_family", "font_name"])
    s["font_size"] = _num(_find(f, ["font_size", "fontsize", "font_pt"]))
    s["line_width"] = _num(_find(f, ["line_width", "linewidth", "line_width_pt"]))
    tr = _find(f, ["transparent", "transparency", "alpha"])
    s["transparent"] = bool(tr) if isinstance(tr, bool) else (str(tr).lower() in ("true", "1", "yes", "透明") if tr is not None else None)
    mx = _num(_find(f, ["max_file_size_kb", "max_size_kb", "max_kb", "file_size_max_kb"]))
    if mx is None:
        mb = _num(_find(f, ["max_file_size_mb", "max_size_mb", "max_mb"]))
        mx = mb * 1024 if mb else None
    if mx is None:
        b = _num(_find(f, ["max_file_size", "max_size_bytes", "max_bytes", "file_size_limit"]))
        mx = b / 1024.0 if b else None
    s["max_kb"] = mx
    s["raw"] = f
    if not s["file_name"]:
        s["file_name"] = "figure." + s["format"]
    if "." not in s["file_name"]:
        s["file_name"] = s["file_name"] + "." + s["format"]
    return s


def apply_style(spec):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib as mpl
    rc = {"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none",
          "font.family": "sans-serif",
          "font.sans-serif": ["DejaVu Sans", "Arial", "Liberation Sans", "Noto Sans CJK SC", "SimHei", "Microsoft YaHei"],
          "axes.unicode_minus": False, "savefig.transparent": False}
    if spec.get("font"):
        rc["font.sans-serif"] = [str(spec["font"])] + rc["font.sans-serif"]
    if spec.get("font_size"):
        rc["font.size"] = spec["font_size"]
        for k in ("axes.titlesize", "axes.labelsize", "xtick.labelsize", "ytick.labelsize", "legend.fontsize"):
            rc[k] = spec["font_size"]
    if spec.get("line_width"):
        rc["lines.linewidth"] = spec["line_width"]
        rc["axes.linewidth"] = spec["line_width"]
        rc["patch.linewidth"] = spec["line_width"]
    mpl.rcParams.update(rc)
    return mpl


def _to_tiff(src_png, dst, spec):
    from PIL import Image
    im = Image.open(src_png)
    mode = spec.get("color_mode")
    if mode == "L":
        im = im.convert("L")
    elif mode == "CMYK":
        im = im.convert("RGB").convert("CMYK")
    elif mode == "RGB":
        if im.mode in ("RGBA", "P", "LA"):
            bg = Image.new("RGB", im.size, (255, 255, 255))
            im2 = im.convert("RGBA")
            bg.paste(im2, mask=im2.split()[-1])
            im = bg
        else:
            im = im.convert("RGB")
    comp = spec.get("compression") or "tiff_lzw"
    cmap = {"lzw": "tiff_lzw", "zip": "tiff_adobe_deflate", "deflate": "tiff_adobe_deflate",
            "jpeg": "jpeg", "jpg": "jpeg", "none": "raw", "raw": "raw", "tiff_lzw": "tiff_lzw",
            "tiff_adobe_deflate": "tiff_adobe_deflate"}
    comp = cmap.get(comp, comp if comp.startswith("tiff_") or comp in ("jpeg", "raw") else "tiff_lzw")
    dpi = spec.get("dpi") or 300
    im.save(dst, format="TIFF", dpi=(dpi, dpi), compression=comp)
    return dst


def export_figure(fig, spec, outdir):
    os.makedirs(outdir, exist_ok=True)
    fmt = spec["format"]
    dst = os.path.join(outdir, spec["file_name"])
    if spec.get("width_in") and spec.get("height_in"):
        fig.set_size_inches(spec["width_in"], spec["height_in"], forward=True)
    dpi = spec.get("dpi") or 300
    transp = bool(spec.get("transparent")) if spec.get("transparent") is not None else False
    if fmt == "tiff":
        tmp = os.path.join(outdir, "_tmp_render.png")
        fig.savefig(tmp, dpi=dpi, format="png", transparent=transp, bbox_inches=None)
        _to_tiff(tmp, dst, spec)
        try:
            os.remove(tmp)
        except OSError:
            pass
    elif fmt in ("pdf", "eps", "ps"):
        fig.savefig(dst, dpi=dpi, format="pdf" if fmt == "pdf" else "eps", transparent=transp, bbox_inches=None)
    elif fmt in ("png", "svg", "jpg", "jpeg"):
        fig.savefig(dst, dpi=dpi, format=fmt, transparent=transp, bbox_inches=None)
    else:
        fig.savefig(dst, dpi=dpi, bbox_inches=None)
    return dst


def measure(path):
    """对真实生成的文件做实测读取，返回 dict。"""
    m = {"file": os.path.basename(path), "exists": os.path.isfile(path)}
    if not m["exists"]:
        return m
    m["bytes"] = os.path.getsize(path)
    m["kb"] = round(m["bytes"] / 1024.0, 2)
    ext = os.path.splitext(path)[1].lower().strip(".")
    m["ext"] = "tiff" if ext == "tif" else ext
    try:
        if m["ext"] in ("tiff", "png", "jpg", "jpeg"):
            from PIL import Image
            im = Image.open(path)
            im.load()
            m["readable"] = True
            m["pixel_size"] = list(im.size)
            dpi = im.info.get("dpi")
            if dpi:
                m["dpi"] = [round(float(dpi[0]), 2), round(float(dpi[1]), 2)]
            m["width_in"] = round(im.size[0] / float(m["dpi"][0]), 3) if m.get("dpi") else None
            m["height_in"] = round(im.size[1] / float(m["dpi"][1]), 3) if m.get("dpi") else None
            m["mode"] = im.mode
            m["compression"] = im.info.get("compression")
            m["format"] = im.format
        elif m["ext"] == "pdf":
            try:
                import pymupdf as fitz
            except Exception:
                import fitz
            d = fitz.open(path)
            m["readable"] = True
            m["pages"] = d.page_count
            r = d[0].rect
            m["width_in"] = round(r.width / 72.0, 3)
            m["height_in"] = round(r.height / 72.0, 3)
            fonts = []
            for p in d:
                for f in p.get_fonts() or []:
                    fonts.append(f[3] if len(f) > 3 else str(f))
            m["fonts"] = fonts[:10]
            m["has_text"] = any(len(p.get_text().strip()) > 0 for p in d)
            m["format"] = "PDF"
            d.close()
        elif m["ext"] == "eps":
            b = open(path, "rb").read(4000).decode("latin-1", "replace")
            mm = re.search(r"%%BoundingBox:\s*(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)", b)
            m["readable"] = b.startswith("%!PS") or "%!PS" in b[:200]
            if mm:
                x0, y0, x1, y1 = [float(x) for x in mm.groups()]
                m["width_in"] = round((x1 - x0) / 72.0, 3)
                m["height_in"] = round((y1 - y0) / 72.0, 3)
            m["format"] = "EPS"
        else:
            m["readable"] = m["bytes"] > 0
    except Exception as e:
        m["readable"] = False
        m["error"] = str(e)[:200]
    return m


def preflight(spec, path):
    m = measure(path)
    checks = []

    def add(name, required, measured, ok):
        checks.append({"name": name, "required": required, "measured": measured, "pass": bool(ok)})

    add("exists", True, m.get("exists"), m.get("exists"))
    add("readable", True, bool(m.get("readable")), bool(m.get("readable")))
    add("format", spec["format"], str(m.get("format", "")).lower() or m.get("ext"), (str(m.get("format", "")).lower() == spec["format"]) or (m.get("ext") == spec["format"]))
    tol = 0.03
    for k in ("width_in", "height_in"):
        req = spec.get(k)
        if req:
            got = m.get(k)
            add(k, round(req, 3), got, got is not None and abs(got - req) <= max(tol, 0.01 * req))
    if spec.get("dpi"):
        req = spec["dpi"]
        got = (m.get("dpi")[0] if m.get("dpi") else None)
        if m["ext"] in ("tiff", "png", "jpg", "jpeg"):
            add("dpi", req, got, got is not None and abs(got - req) <= 1)
    if spec.get("color_mode") and m.get("mode"):
        req = spec["color_mode"]
        got = m["mode"]
        ok = got == req or (req == "RGB" and got == "RGB") or (req == "L" and got in ("L", "1")) or (req == "CMYK" and got == "CMYK")
        add("color_mode", req, got, ok)
    if spec.get("compression") and m["ext"] == "tiff":
        req = spec["compression"]
        cmap = {"lzw": "tiff_lzw", "zip": "tiff_adobe_deflate", "deflate": "tiff_adobe_deflate", "jpeg": "jpeg", "jpg": "jpeg", "none": "raw", "raw": "raw"}
        reqn = cmap.get(req, req)
        got = m.get("compression")
        add("compression", reqn, got, got == reqn or (reqn == "raw" and got in (None, "raw")))
    if spec.get("max_kb"):
        add("file_size_kb", "<=%s" % spec["max_kb"], m.get("kb"), (m.get("kb") or 1e9) <= spec["max_kb"])
    if spec.get("font") and m["ext"] == "pdf" and m.get("fonts"):
        got = m.get("fonts")
        ok = any(str(spec["font"]).lower().replace(" ", "") in str(g).lower().replace(" ", "").replace("-", "") for g in got)
        add("font_embedded", spec["font"], got, ok)
    return {"checks": checks, "all_pass": all(c["pass"] for c in checks), "measured": m}


def load_figure_module(script_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("figure_script_mod", script_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_result(outdir, payload, case_file=None):
    """写 result.json：如果 /input/case.json 存在则并入 case_id 与 output_contract 缺失字段。"""
    path = os.path.join(outdir, "result.json")
    if os.path.isfile(path):
        try:
            old = json.load(open(path, encoding="utf-8"))
            if isinstance(old, dict):
                old.update(payload)
                payload = old
        except Exception:
            pass
    cid = payload.get("case_id") or "case"
    if case_file and os.path.isfile(case_file):
        try:
            case = json.load(open(case_file, encoding="utf-8"))
            cid = payload.get("case_id") or case.get("case_id") or case.get("id") or cid
            payload["case_id"] = cid
            oc = case.get("output_contract") or {}
            fields = oc.get("required_fields") or oc.get("fields") or []
            if isinstance(fields, dict):
                fields = list(fields.keys())
            for fld in fields:
                payload.setdefault(fld, payload.get("report") or payload.get("text") or "")
        except Exception:
            pass
    payload["case_id"] = cid
    json.dump(payload, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return path