# -*- coding: utf-8 -*-
"""make_figure.py — 多通道 16 位荧光显微组图与比例尺（评测入口脚本）。

用法：
    python -X utf8 make_figure.py <输入目录> <输出目录>
输入：figure.json 配置 + 多页 16 位灰度 TIFF（OME-XML 或同名 JSON 提供物理像素尺寸/位深/通道）
输出：figure.svg（文字可编辑）、figure.pdf、figure.png（300 dpi）、figure_info.json、result.json
规则：同一通道在所有样品间共用同一灰度显示范围；伪彩合成按通道颜色；比例尺按实际像素物理尺寸计算。
"""
import glob
import json
import os
import re
import sys
import traceback
import xml.etree.ElementTree as ET

import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

COLOR_KEYS = {
    "green": (0.0, 1.0, 0.0), "g": (0.0, 1.0, 0.0), "绿": (0.0, 1.0, 0.0), "488": (0.0, 1.0, 0.0), "fitc": (0.0, 1.0, 0.0),
    "red": (1.0, 0.0, 0.0), "r": (1.0, 0.0, 0.0), "红": (1.0, 0.0, 0.0), "561": (1.0, 0.0, 0.0), "trITC": (1.0, 0.0, 0.0), "texas red": (1.0, 0.0, 0.0), "cy3": (1.0, 0.0, 0.0),
    "blue": (0.0, 0.0, 1.0), "b": (0.0, 0.0, 1.0), "蓝": (0.0, 0.0, 1.0), "405": (0.0, 0.0, 1.0), "dapi": (0.0, 0.0, 1.0), "hoechst": (0.0, 0.0, 1.0),
    "magenta": (1.0, 0.0, 1.0), "品红": (1.0, 0.0, 1.0), "cy5": (1.0, 0.0, 1.0), "640": (1.0, 0.0, 1.0), "far red": (1.0, 0.0, 1.0), "far-red": (1.0, 0.0, 1.0),
    "cyan": (0.0, 1.0, 1.0), "青": (0.0, 1.0, 1.0), "yellow": (1.0, 1.0, 0.0), "黄": (1.0, 1.0, 0.0),
    "white": (1.0, 1.0, 1.0), "gray": (1.0, 1.0, 1.0), "grey": (1.0, 1.0, 1.0), "灰": (1.0, 1.0, 1.0), "白": (1.0, 1.0, 1.0),
    "orange": (1.0, 0.5, 0.0), "橙": (1.0, 0.5, 0.0),
}


def _flat(d, out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            kl = str(k).lower().strip()
            if isinstance(v, dict):
                _flat(v, out)
            elif isinstance(v, list):
                out[kl] = v
            else:
                out[kl] = v
    return out


def _find(f, keys, default=None):
    for k in keys:
        if k in f and f[k] not in (None, "", []):
            return f[k]
    for k in keys:
        for kk, vv in f.items():
            if k in kk and vv not in (None, "", []):
                return vv
    return default


def _num(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else default


def _color(name, idx=0):
    s = str(name).lower().strip()
    for k in ("green", "red", "blue", "magenta", "cyan", "yellow", "white", "gray", "orange", "fitc", "dapi", "cy3", "cy5", "gfp", "rfp", "tritc", "alexa", "tmr", "alexa-488", "alexa-555", "alexa-647"):
        if k in s:
            if "488" in s or "gfp" in s or "fitc" in s or "green" in s:
                return COLOR_KEYS["green"]
            if "555" in s or "561" in s or "tmr" in s or "rfp" in s or "red" in s:
                return COLOR_KEYS["red"]
            if "405" in s or "dapi" in s or "blue" in s:
                return COLOR_KEYS["blue"]
            if "647" in s or "640" in s or "cy5" in s or "magenta" in s:
                return COLOR_KEYS["magenta"]
    if s in COLOR_KEYS:
        return COLOR_KEYS[s]
    palette = [(0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (0.0, 1.0, 1.0), (1.0, 1.0, 0.0)]
    return palette[idx % len(palette)]


# ------------------------------------------------------------------ metadata
def parse_ome(xml_text):
    """从 OME-XML 提取像素尺寸(µm)与通道名。"""
    out = {"pixel_um": None, "channels": [], "bit": None}
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return out
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "Pixels":
            for k, v in el.attrib.items():
                vv = _num(v)
                if k.lower().startswith("physicalsizex") and vv:
                    out["pixel_um"] = vv if "micro" in k.lower() or "µm" in v else vv
                    out["pixel_x_um"] = vv
                if k.lower().startswith("physicalsizey") and vv:
                    out["pixel_y_um"] = vv
                if k.lower() == "imagedatatype" or k.lower() == "type":
                    out.setdefault("type", v)
            if out.get("pixel_um") is None and out.get("pixel_x_um"):
                out["pixel_um"] = out["pixel_x_um"]
        if tag == "Channel":
            nm = el.attrib.get("Name") or el.attrib.get("ID") or el.attrib.get("Fluor")
            if nm:
                out["channels"].append(str(nm).strip())
    return out


def read_tiff_meta(path, im):
    """同名 JSON 优先，其次 TIFF 内嵌 OME-XML / ImageDescription。"""
    out = {"pixel_um": None, "channels": [], "bit": None}
    base = os.path.splitext(path)[0]
    for cand in (base + ".json", base + ".ome.json", base + "_meta.json"):
        if os.path.isfile(cand):
            try:
                d = json.load(open(cand, encoding="utf-8"))
                f = _flat(d)
                px = _num(_find(f, ["pixel_size_um", "pixel_size", "physical_size", "physicalsizex", "pixel_um", "pixelsize", "像素尺寸", "pixel_size_x"]))
                unit = str(_find(f, ["unit", "pixel_size_unit", "physical_unit", "单位"], "um")).lower()
                if px:
                    if "nm" in unit or "纳米" in unit:
                        px = px / 1000.0
                    elif "mm" in unit:
                        px = px * 1000.0
                    out["pixel_um"] = px
                py = _num(_find(f, ["pixel_size_y", "physicalsizey"]))
                if py and px:
                    out["pixel_y_um"] = py if "nm" not in unit else py / 1000.0
                chs = _find(f, ["channels", "channel_names", "channel", "通道"])
                if chs:
                    if isinstance(chs, str):
                        chs = [x.strip() for x in re.split(r"[,;/|]", chs) if x.strip()]
                    out["channels"] = [str(c.get("name") if isinstance(c, dict) else c) for c in chs]
                bit = _num(_find(f, ["bit_depth", "bitdepth", "bits", "位深"]))
                if bit:
                    out["bit"] = int(bit)
                break
            except Exception:
                pass
    try:
        tags = getattr(im, "tag_v2", None)
        desc = tags.get(270) if tags else None
        if desc:
            if isinstance(desc, bytes):
                desc = desc.decode("utf-8", "replace")
            if "OME" in str(desc):
                om = parse_ome(str(desc))
                out["pixel_um"] = out["pixel_um"] or om.get("pixel_um")
                out["pixel_y_um"] = out.get("pixel_y_um") or om.get("pixel_y_um") or out["pixel_um"]
                if not out["channels"]:
                    out["channels"] = om.get("channels") or []
    except Exception:
        pass
    return out


# ------------------------------------------------------------------ config
def load_config(indir):
    cands = sorted(glob.glob(os.path.join(indir, "**", "*.json"), recursive=True))
    cfg = {}
    cfg_path = None
    for p in cands:
        if os.path.basename(p).lower() == "figure.json":
            cfg_path = p
            break
    if cfg_path is None:
        for p in cands:
            try:
                d = json.load(open(p, encoding="utf-8"))
                if isinstance(d, dict) and any(k in json.dumps(d, ensure_ascii=False).lower() for k in ("channel", "scale", "sample", "通道", "样品")):
                    cfg_path = p
                    break
            except Exception:
                continue
    if cfg_path:
        try:
            cfg = json.load(open(cfg_path, encoding="utf-8"))
        except Exception:
            cfg = {}
    f = _flat(cfg)
    c = {"raw": cfg, "path": cfg_path}
    c["samples"] = _find(f, ["samples", "sample_order", "sample_names", "样品", "样品列表", "order"])
    c["channels"] = _find(f, ["channels", "channel_order", "channel_names", "通道", "通道顺序", "channel_list"])
    c["colors"] = _find(f, ["colors", "channel_colors", "color_map", "配色", "伪彩", "palette"])
    c["pixel_um"] = _num(_find(f, ["pixel_size_um", "pixel_size", "pixel_um", "physical_size_um", "像素尺寸"]))
    c["bar_um"] = _num(_find(f, ["scale_bar_um", "scale_bar_length_um", "scalebar_um", "scale_bar", "bar_um", "比例尺长度", "比例尺", "scalebar"]))
    c["bar_pos"] = str(_find(f, ["scale_bar_position", "scalebar_position", "bar_position", "比例尺位置"], "lower right")).lower()
    c["layout"] = _find(f, ["layout", "grid", "rows", "rows_cols", "matrix", "面板布局", "排版"])
    c["range_mode"] = str(_find(f, ["display_range", "range_mode", "intensity_range", "contrast", "显示范围"], "minmax")).lower()
    c["percentile"] = _find(f, ["percentile", "percentiles", "分位数"], None)
    c["merge"] = _find(f, ["merge", "include_merge", "merge_label", "合成图", "merge_channel"], True)
    c["merge_label"] = _find(f, ["merge_label", "合成", "merge_name"], "Merge")
    c["title"] = _find(f, ["title", "图标题", "标题"], None)
    c["dpi"] = _num(_find(f, ["dpi", "out_dpi"]), 300)
    c["width_in"] = _num(_find(f, ["width_in", "fig_width_in", "width_mm"]), None)
    if c["width_in"] and c["width_in"] > 40:
        c["width_in"] = c["width_in"] / 25.4
    return c


def _listify_samples(v):
    out = []
    if isinstance(v, list):
        for i, x in enumerate(v):
            if isinstance(x, dict):
                out.append({"name": str(x.get("name") or x.get("sample") or x.get("label") or x.get("id") or ("Sample %d" % (i + 1))), "files": x.get("files") or x.get("file") or x.get("path"), "channels": x.get("channels")})
            else:
                out.append({"name": str(x), "files": None})
    elif isinstance(v, dict):
        for k, x in v.items():
            out.append({"name": str(k), "files": x if isinstance(x, (str, list)) else None, "channels": x.get("channels") if isinstance(x, dict) else None})
    return out


def _find_tiffs(indir):
    fs = []
    for ext in ("*.tif", "*.tiff", "*.TIF", "*.TIFF"):
        fs += glob.glob(os.path.join(indir, "**", ext), recursive=True)
    return sorted(set(fs))


def run(indir, outdir):
    os.makedirs(outdir, exist_ok=True)
    cfg = load_config(indir)
    tiffs = _find_tiffs(indir)
    samples = _listify_samples(cfg["samples"]) if cfg["samples"] else []
    # 无样例列表：每个 TIFF 文件一个样品
    if not samples:
        samples = [{"name": os.path.splitext(os.path.basename(p))[0], "files": p} for p in tiffs]
    # 把样品与文件绑定
    all_tiff_lookup = {os.path.basename(p).lower(): p for p in tiffs}
    for s in samples:
        fl = s.get("files")
        if isinstance(fl, str):
            fl = [fl]
        paths = []
        if isinstance(fl, list):
            for fpath in fl:
                fp = str(fpath)
                if os.path.isfile(os.path.join(indir, fp)):
                    paths.append(os.path.join(indir, fp))
                elif os.path.basename(fp).lower() in all_tiff_lookup:
                    paths.append(all_tiff_lookup[os.path.basename(fp).lower()])
                elif os.path.isfile(fp):
                    paths.append(fp)
        if not paths:
            pat = s["name"].lower()
            cand = [p for p in tiffs if pat in os.path.basename(p).lower()]
            paths = cand[:1] if cand else []
        s["paths"] = paths
    ch_cfg = cfg["channels"]
    ch_names = []
    if isinstance(ch_cfg, list):
        for i, ch in enumerate(ch_cfg):
            if isinstance(ch, dict):
                ch_names.append(str(ch.get("name") or ch.get("label") or ch.get("channel") or ("Ch%d" % (i + 1))))
            else:
                ch_names.append(str(ch))
    elif isinstance(ch_cfg, str):
        ch_names = [x.strip() for x in re.split(r"[,;/|]", ch_cfg) if x.strip()]
    # 读取全部图像
    from PIL import Image
    try:
        from PIL import ImageSequence
    except Exception:
        ImageSequence = None
    sample_data = []
    first_meta = None
    for s in samples:
        for p in (s.get("paths") or [])[:1]:
            im = Image.open(p)
            meta = read_tiff_meta(p, im)
            if first_meta is None:
                first_meta = meta
            frames = []
            try:
                n = getattr(im, "n_frames", 1)
            except Exception:
                n = 1
            if n > 1 and ImageSequence is not None:
                for fr in ImageSequence.Iterator(im):
                    frames.append(np.array(fr.convert("I") if fr.mode not in ("I", "I;16") else fr).astype(np.float64))
            else:
                frames.append(np.array(im.convert("I") if im.mode not in ("I", "I;16") else im).astype(np.float64))
            bit = meta.get("bit")
            if not bit:
                mode = im.mode
                bit = 16 if ("16" in mode or "I" in mode) else 8
            sample_data.append({"name": s["name"], "file": os.path.basename(p), "frames": frames, "meta": meta, "bit": bit, "shape": list(frames[0].shape) if frames else None, "n_frames": len(frames)})
            break
    if not sample_data:
        raise RuntimeError("未找到任何 TIFF 图像：%s" % indir)
    n_ch = 0
    for sd in sample_data:
        n_ch = max(n_ch, len(sd["frames"]))
    if ch_names and len(ch_names) >= n_ch:
        ch_names = ch_names[:n_ch]
    else:
        for i in range(len(ch_names), n_ch):
            ch_names.append((first_meta or {}).get("channels", [])[i] if first_meta and len((first_meta or {}).get("channels", [])) > i else ("Ch%d" % (i + 1)))
    # 通道颜色
    colors_cfg = cfg["colors"]
    color_list = []
    for i in range(n_ch):
        col = None
        if isinstance(colors_cfg, dict):
            for k, v in colors_cfg.items():
                if str(k).lower() == ch_names[i].lower():
                    col = v
                    break
        elif isinstance(colors_cfg, list) and i < len(colors_cfg):
            col = colors_cfg[i]
        if isinstance(col, (list, tuple)) and len(col) == 3:
            col = tuple(float(x) for x in col)
            if max(col) > 1:
                col = tuple(x / 255.0 for x in col)
        else:
            col = _color(col if col else ch_names[i], i)
        color_list.append(tuple(col))
    # 统一显示范围（同一通道跨样品）
    ranges = []
    pmode = cfg["range_mode"]
    for ci in range(n_ch):
        pool = []
        for sd in sample_data:
            if ci < len(sd["frames"]):
                arr = sd["frames"][ci]
                pool.append(arr.ravel()[:: max(1, arr.size // 200000)])
        if pool:
            allv = np.concatenate(pool)
            if "percent" in pmode or "p" in pmode and cfg["percentile"]:
                lo, hi = np.percentile(allv, [0.5, 99.8])
            elif "minmax" in pmode or pmode == "auto" or not pmode:
                lo, hi = float(allv.min()), float(allv.max())
            else:
                lo, hi = float(allv.min()), float(allv.max())
            if hi <= lo:
                hi = lo + 1
            ranges.append((float(lo), float(hi)))
        else:
            ranges.append((0.0, 1.0))
    # 画图
    mpl.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42, "font.family": "sans-serif",
                         "font.sans-serif": ["DejaVu Sans", "Arial", "Noto Sans CJK SC", "SimHei"], "axes.unicode_minus": False})
    n_s = len(sample_data)
    merge = bool(cfg["merge"]) and n_ch >= 1
    n_cols = n_ch + (1 if merge else 0)
    cell = 2.0
    width_in = cfg["width_in"] or (cell * n_cols * 0.9)
    fig_w = max(width_in, 3.0)
    cell_in = fig_w / n_cols
    fig_h = cell_in * n_s
    fig, axes = plt.subplots(n_s, n_cols, figsize=(fig_w, fig_h), squeeze=False)
    info = {"config": os.path.basename(cfg["path"]) if cfg["path"] else None, "n_samples": n_s, "n_channels": n_ch,
            "channels": ch_names, "bit_depth": sample_data[0]["bit"], "samples": [], "display_ranges": [], "scale_bars": []}
    # pixel size
    px_um = cfg["pixel_um"]
    if px_um is None:
        px_um = first_meta.get("pixel_um") if first_meta else None
    px_y_um = first_meta.get("pixel_y_um") if first_meta else None
    info["pixel_size_um"] = px_um
    info["pixel_size_y_um"] = px_y_um
    # 比例尺：配置未给时默认 1/5 视野宽取整
    for si, sd in enumerate(sample_data):
        h, w = sd["frames"][0].shape if sd["frames"] else (1, 1)
        pxs = sd["meta"].get("pixel_um") or px_um
        info["samples"].append({"name": sd["name"], "file": sd["file"], "frames": sd["n_frames"], "shape": sd["shape"],
                                "bit_depth": sd["bit"], "pixel_size_um": pxs})
        for ci in range(n_ch):
            if ci >= len(sd["frames"]):
                axes[si][ci].axis("off")
                continue
            arr = sd["frames"][ci]
            lo, hi = ranges[ci]
            norm = np.clip((arr - lo) / (hi - lo + 1e-12), 0, 1)
            col = np.array(color_list[ci])
            rgb = np.clip(norm[..., None] * col[None, None, :], 0, 1)
            ax = axes[si][ci]
            ax.imshow(rgb, interpolation="nearest")
            ax.set_xticks([]); ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            if si == 0:
                ax.set_title(ch_names[ci], fontsize=8)
            if ci == 0:
                ax.set_ylabel(sd["name"], fontsize=8)
            # 比例尺：画在最后一个通道（或每样品最后一列）
            if ci == n_ch - 1 and pxs:
                bar_um = cfg["bar_um"]
                if not bar_um:
                    span_um = w * pxs
                    bar_um = round(span_um / 5.0, -int(np.floor(np.log10(max(span_um / 5.0, 1e-9))))) if span_um > 0 else 10
                    if bar_um <= 0:
                        bar_um = span_um / 5.0
                bar_px = bar_um / pxs
                y0 = h * 0.90
                x0 = w * 0.06
                ax.plot([x0, x0 + bar_px], [y0, y0], color="white", lw=3.0, solid_capstyle="butt")
                ax.text(x0 + bar_px / 2.0, y0 - h * 0.03, "%g %s" % (bar_um, "µm"), color="white", ha="center", va="bottom", fontsize=7)
                info["scale_bars"].append({"sample": sd["name"], "physical_um": bar_um, "pixel_length": round(float(bar_px), 3), "panel": ch_names[ci]})
        # merge
        if merge:
            ax = axes[si][n_cols - 1]
            rgb = np.zeros((h, w, 3))
            for ci in range(n_ch):
                if ci >= len(sd["frames"]):
                    continue
                arr = sd["frames"][ci]
                lo, hi = ranges[ci]
                norm = np.clip((arr - lo) / (hi - lo + 1e-12), 0, 1)
                rgb += norm[..., None] * np.array(color_list[ci])[None, None, :]
            rgb = np.clip(rgb, 0, 1)
            ax.imshow(rgb, interpolation="nearest")
            ax.set_xticks([]); ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            if si == 0:
                ax.set_title(str(cfg["merge_label"]), fontsize=8)
            if info["scale_bars"] and info["scale_bars"][-1].get("sample") == sd["name"] and px_um:
                sb = info["scale_bars"][-1]
                y0 = h * 0.90; x0 = w * 0.06
                ax.plot([x0, x0 + sb["pixel_length"]], [y0, y0], color="white", lw=3.0, solid_capstyle="butt")
                ax.text(x0 + sb["pixel_length"] / 2.0, y0 - h * 0.03, "%g µm" % sb["physical_um"], color="white", ha="center", va="bottom", fontsize=7)
    for ci in range(n_ch):
        info["display_ranges"].append({"channel": ch_names[ci], "min": ranges[ci][0], "max": ranges[ci][1], "color_rgb": list(color_list[ci])})
    if cfg.get("title"):
        fig.suptitle(str(cfg["title"]), fontsize=9)
    fig.tight_layout(pad=0.3, h_pad=0.4, w_pad=0.3)
    fig.savefig(os.path.join(outdir, "figure.svg"), format="svg", bbox_inches="tight")
    fig.savefig(os.path.join(outdir, "figure.pdf"), format="pdf", bbox_inches="tight")
    fig.savefig(os.path.join(outdir, "figure.png"), format="png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    json.dump(info, open(os.path.join(outdir, "figure_info.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    txt = ("Fluorescence microscopy montage: %d samples × %d channels (%s) + Merge; 16-bit, pixel size %s µm, scale bar %s µm."
           % (n_s, n_ch, ", ".join(ch_names), ("%g" % px_um) if px_um else "n/a",
              "%g" % info["scale_bars"][0]["physical_um"] if info["scale_bars"] else "n/a"))
    json.dump({"status": "ok", "files": ["figure.svg", "figure.pdf", "figure.png", "figure_info.json"], "text": txt}, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(txt)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print("用法: make_figure.py <输入目录> <输出目录>"); return 1
    try:
        run(a[0], a[1]); return 0
    except Exception:
        traceback.print_exc()
        try:
            os.makedirs(a[1], exist_ok=True)
            json.dump({"status": "error", "error": traceback.format_exc()[-1200:]}, open(os.path.join(a[1], "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())