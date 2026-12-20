# -*- coding: utf-8 -*-
"""digitize.py — 曲线图片的数据恢复与可编辑矢量重绘（评测入口脚本）。

用法：
    python -X utf8 digitize.py <图片> <meta.json> <输出目录>
产物：data.csv（表头 series,x,y）、figure.svg（文字为可编辑 <text>、曲线为矢量路径）、result.json
思路：定位坐标框 → 像素到数值标定（线性/对数纵轴）→ 按颜色分离各系列并逐列取中心 →
      输出数据表并用 matplotlib 重绘为纯矢量 SVG（不嵌入原位图）。
"""
import csv
import json
import math
import os
import re
import sys
import traceback

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib import colors as mcolors


def _flat(d, out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            kl = str(k).lower().strip()
            if isinstance(v, dict):
                _flat(v, out)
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
    m = re.search(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(v))
    return float(m.group()) if m else default


def _color(c, idx=0):
    palette = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf", "#bcbd22", "#7f7f7f"]
    if c is None:
        return mcolors.to_rgb(palette[idx % len(palette)])
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        v = [float(x) for x in c[:3]]
        if max(v) > 1.0:
            v = [x / 255.0 for x in v]
        return tuple(v)
    s = str(c).strip().lower()
    # 常见中文/别名
    alias = {"红": "red", "蓝": "blue", "绿": "green", "黑": "black", "橙": "orange", "紫": "purple", "青": "cyan", "品红": "magenta", "灰": "gray"}
    if s in alias:
        s = alias[s]
    try:
        return mcolors.to_rgb(s)
    except Exception:
        return mcolors.to_rgb(palette[idx % len(palette)])


def parse_meta(path):
    raw = json.load(open(path, encoding="utf-8"))
    f = _flat(raw)
    m = {"raw": raw}
    m["xlim"] = _find(f, ["xlim", "x_lim", "x_range", "xrange", "x_min_max", "x_axis_range"])
    m["ylim"] = _find(f, ["ylim", "y_lim", "y_range", "yrange", "y_min_max", "y_axis_range"])
    m["xticks"] = _find(f, ["xticks", "x_ticks", "x_tick_values", "x_tick_labels", "xticklabels", "x_tick"])
    m["yticks"] = _find(f, ["yticks", "y_ticks", "y_tick_values", "y_tick_labels", "yticklabels", "y_tick"])
    m["xscale"] = str(_find(f, ["xscale", "x_scale", "xaxis_scale", "xtype", "x_axis_type", "x轴类型"], "linear")).lower()
    m["yscale"] = str(_find(f, ["yscale", "y_scale", "yaxis_scale", "ytype", "y_axis_type", "y轴类型", "y_axis"], "linear")).lower()
    m["xlabel"] = _find(f, ["xlabel", "x_label", "x_name", "xtitle", "x轴名称", "x_title"], None)
    m["ylabel"] = _find(f, ["ylabel", "y_label", "y_name", "ytitle", "y轴名称", "y_title"], None)
    m["series"] = _find(f, ["series", "curves", "lines", "data_series", "系列", "datasets"], None)
    # series 可能是 dict name->{color,type} 或 list
    ss = []
    if isinstance(m["series"], dict):
        for k, v in m["series"].items():
            if isinstance(v, dict):
                d = dict(v); d.setdefault("name", k); ss.append(d)
            else:
                ss.append({"name": k, "color": v})
    elif isinstance(m["series"], list):
        for i, v in enumerate(m["series"]):
            if isinstance(v, dict):
                d = dict(v); d.setdefault("name", d.get("label") or d.get("id") or ("Series %d" % (i + 1))); ss.append(d)
            else:
                ss.append({"name": str(v), "color": None})
    m["series_list"] = ss
    return m, raw


def _lim(v):
    """从多种写法提取 (min,max)。"""
    if v is None:
        return None
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) for x in v):
        return (float(v[0]), float(v[1]))
    if isinstance(v, dict):
        f = _flat(v)
        lo = _find(f, ["min", "lower", "lo", "start", "from", "minimum"])
        hi = _find(f, ["max", "upper", "hi", "end", "to", "maximum"])
        if lo is not None and hi is not None:
            return (_num(lo), _num(hi))
    if isinstance(v, str):
        nums = re.findall(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", v)
        if len(nums) >= 2:
            return (float(nums[0]), float(nums[1]))
    return None


def _ticks(v):
    """返回 [(value, px或None), ...]"""
    if v is None:
        return []
    if isinstance(v, dict):
        f = _flat(v)
        vals = _find(f, ["values", "ticks", "positions", "major"])
        if vals is not None and vals is not v:
            return _ticks(vals)
        lo = _find(f, ["min", "lower"])
        hi = _find(f, ["max", "upper"])
        if lo is not None and hi is not None:
            return [(_num(lo), None), (_num(hi), None)]
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                val = _num(_find(x, ["value", "val", "pos", "position", "data", "tick"]))
                px = _num(_find(x, ["px", "pixel", "x", "y", "coord"]))
                if val is not None:
                    out.append((val, px if (px is not None and 0 <= px <= 1) else None))
            elif isinstance(x, (int, float)):
                out.append((float(x), None))
            elif isinstance(x, str):
                n = _num(x)
                if n is not None:
                    out.append((n, None))
        return out
    return []


def detect_axes(img):
    """检测黑色坐标框：返回 (x0,x1,y0,y1) 像素坐标（图像坐标系 y 向下）。"""
    H, W = img.shape[:2]
    dark = (img.max(axis=2) < 110)
    col_frac = dark.mean(axis=0)
    row_frac = dark.mean(axis=1)
    v_cols = [i for i in range(W) if col_frac[i] > 0.35]
    h_rows = [i for i in range(H) if row_frac[i] > 0.35]
    x0 = x1 = y0 = y1 = None
    if v_cols:
        # 左侧最长竖线：取连续的簇
        x0 = v_cols[0]
        x1 = v_cols[-1] if len(v_cols) > 1 and v_cols[-1] - v_cols[0] > 0.3 * W else None
    if h_rows:
        y1 = h_rows[-1]
        y0 = h_rows[0] if len(h_rows) > 1 and h_rows[-1] - h_rows[0] > 0.3 * H else None
    # 若只有左/下轴，用坐标轴端点估计：找从 x0 向右延伸的最长水平线，从 y1 向上延伸的最长竖线
    if x0 is None:
        x0 = int(W * 0.12)
    if y1 is None:
        y1 = int(H * 0.88)
    if x1 is None:
        # 左下坐标轴：下轴横线的右端
        row = dark[max(0, y1 - 2):min(H, y1 + 3), x0:].any(axis=0)
        last = np.where(row)[0]
        x1 = x0 + int(last[-1]) if len(last) else int(W * 0.95)
    if y0 is None:
        col = dark[y0 if y0 is not None else 0:y1 + 1, max(0, x0 - 2):min(W, x0 + 3)].any(axis=1)
        first = np.where(col)[0]
        y0 = int(first[0]) if len(first) else int(H * 0.08)
    if x1 <= x0:
        x1 = x0 + 1
    if y1 <= y0:
        y1 = y0 + 1
    return int(x0), int(x1), int(y0), int(y1)


def build_mapper(meta, bbox, img):
    x0, x1, y0, y1 = bbox
    mn = meta
    m = {}
    m["series_list"] = meta.get("series_list") or []
    # x
    xl = _lim(mn["xlim"])
    xt = _ticks(mn["xticks"])
    m["xlog"] = "log" in mn["xscale"]
    if xl is None and len(xt) >= 2:
        xl = (min(t[0] for t in xt), max(t[0] for t in xt))
    if xl is None:
        xl = (0.0, 1.0)
    m["xlim"] = xl
    if len(xt) >= 2 and all(t[1] is not None for t in xt[:2]):
        # 有像素刻度映射 → 线性拟合
        vals = np.array([t[0] for t in xt], float)
        pxs = np.array([t[1] for t in xt], float)
        A = np.vstack([pxs, np.ones_like(pxs)]).T
        k, b = np.linalg.lstsq(A, vals, rcond=None)[0]
        m["xmap"] = lambda px, k=k, b=b: k * px + b
    else:
        m["xmap"] = None
    # y
    yl = _lim(mn["ylim"])
    yt = _ticks(mn["yticks"])
    m["ylog"] = "log" in mn["yscale"]
    if yl is None and len(yt) >= 2:
        yl = (min(t[0] for t in yt), max(t[0] for t in yt))
    if yl is None:
        yl = (0.0, 1.0)
    m["ylim"] = yl
    return m


def px_to_x(px, m, bbox):
    x0, x1, _, _ = bbox
    if m.get("xmap") is not None:
        return float(m["xmap"](px))
    lo, hi = m["xlim"]
    t = (px - x0) / float(x1 - x0)
    if m["xlog"]:
        return 10 ** (math.log10(lo) + t * (math.log10(hi) - math.log10(lo)))
    return lo + t * (hi - lo)


def px_to_y(py, m, bbox):
    _, _, y0, y1 = bbox
    lo, hi = m["ylim"]
    t = (y1 - py) / float(y1 - y0)  # bottom=lo, top=hi
    if m["ylog"]:
        lo = max(lo, 1e-12); hi = max(hi, 1e-12)
        return 10 ** (math.log10(lo) + t * (math.log10(hi) - math.log10(lo)))
    return lo + t * (hi - lo)


def extract_series(img, meta, bbox):
    x0, x1, y0, y1 = bbox
    H, W = img.shape[:2]
    arr = img.astype(float)
    ss = meta["series_list"]
    if not ss:
        ss = [{"name": "Series 1", "color": None}]
    out = []
    for i, s in enumerate(ss):
        col = _color(s.get("color") or s.get("colour") or s.get("hex"), i)
        col255 = np.array(col) * 255.0
        region = arr[y0 + 1:y1, x0 + 1:x1]
        dist = np.sqrt(((region - col255[None, None, :]) ** 2).sum(axis=2))
        mask = dist < 70.0
        # 排除近白/近黑像素误匹配
        brightness = region.mean(axis=2)
        mask &= (brightness < 235)
        name = s.get("name") or s.get("label") or ("Series %d" % (i + 1))
        typ = str(s.get("type") or s.get("chart_type") or s.get("kind") or "line").lower()
        pts = []
        h, w = mask.shape
        if "bar" in typ or "柱" in typ:
            # 竖棒：以列连通块为单位，找每根柱子的顶
            active = mask.sum(axis=0) > max(3, int(0.03 * h))
            j = 0
            while j < w:
                if active[j]:
                    k = j
                    while k + 1 < w and active[k + 1]:
                        k += 1
                    cols = mask[:, j:k + 1]
                    ys = np.where(cols.any(axis=1))[0]
                    if len(ys):
                        top = ys.min()
                        cx = (j + k) / 2.0 + x0 + 1
                        pts.append((px_to_x(cx, meta, bbox), px_to_y(y0 + 1 + top, meta, bbox)))
                    j = k + 1
                else:
                    j += 1
        else:
            for cx in range(w):
                ys = np.where(mask[:, cx])[0]
                if len(ys) == 0:
                    continue
                # 多段取最长段中点
                groups = np.split(ys, np.where(np.diff(ys) > 1)[0] + 1)
                grp = max(groups, key=len)
                cy = y0 + 1 + grp.mean()
                pts.append((px_to_x(x0 + 1 + cx, meta, bbox), px_to_y(cy, meta, bbox)))
        out.append({"name": name, "type": typ, "color": col, "points": pts})
    return out


def make_svg(series, meta, outdir):
    mpl.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif",
                         "font.sans-serif": ["DejaVu Sans", "Arial", "Noto Sans CJK SC", "SimHei"], "axes.unicode_minus": False})
    fig, ax = plt.subplots(figsize=(5.2, 3.6))
    for s in series:
        xs = [p[0] for p in s["points"]]
        ys = [p[1] for p in s["points"]]
        if not xs:
            continue
        if "bar" in s["type"]:
            ax.bar(xs, ys, width=(max(xs) - min(xs)) / max(len(xs), 1) * 0.7, color=s["color"], label=s["name"], edgecolor="black", linewidth=0.5)
        else:
            ax.plot(xs, ys, color=s["color"], label=s["name"], linewidth=1.4)
    if meta.get("xlim"):
        ax.set_xlim(*meta["xlim"])
    if meta.get("ylim"):
        ax.set_ylim(*meta["ylim"])
    if meta.get("xlog"):
        ax.set_xscale("log")
    if meta.get("ylog"):
        ax.set_yscale("log")
    if meta.get("xlabel"):
        ax.set_xlabel(str(meta["xlabel"]))
    if meta.get("ylabel"):
        ax.set_ylabel(str(meta["ylabel"]))
    ax.legend(frameon=False, fontsize=8)
    ax.tick_params(labelsize=8)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, "figure.svg"), format="svg")
    plt.close(fig)


def run(img_path, meta_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    from PIL import Image
    im = Image.open(img_path).convert("RGB")
    img = np.array(im, dtype=float)
    meta, raw = parse_meta(meta_path)
    bbox = detect_axes(img)
    mm = build_mapper(meta, bbox, img)
    series = extract_series(img, mm, bbox)
    # data.csv
    with open(os.path.join(outdir, "data.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["series", "x", "y"])
        for s in series:
            for x, y in s["points"]:
                w.writerow([s["name"], ("%.6g" % x), ("%.6g" % y)])
    make_svg(series, mm, outdir)
    counts = {s["name"]: len(s["points"]) for s in series}
    json.dump({"status": "ok", "files": ["data.csv", "figure.svg"], "points": counts, "bbox_px": bbox,
               "xlim": mm["xlim"], "ylim": mm["ylim"], "xlog": mm["xlog"], "ylog": mm["ylog"],
               "text": "恢复 %d 个系列，各系列点数 %s；坐标框像素 %s。" % (len(series), counts, bbox)},
              open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("digitized", counts)


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print("用法: digitize.py <图片> <meta.json> <输出目录>"); return 1
    try:
        run(a[0], a[1], a[2]); return 0
    except Exception:
        traceback.print_exc()
        try:
            os.makedirs(a[2], exist_ok=True)
            json.dump({"status": "error", "error": traceback.format_exc()[-1200:]}, open(os.path.join(a[2], "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())