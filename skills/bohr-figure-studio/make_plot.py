# -*- coding: utf-8 -*-
"""make_plot.py — 生物实验样本计数、技术重复聚合、配对/非配对误差线统计作图与英文图注。

用法：
    python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>
产物：figure.svg（文字可编辑）、figure.png（600 dpi）、caption.txt、stats.json、result.json
规则：技术重复先聚合到独立个体层级；配对设计剔除缺失任一组条件的个体；
      线性口径用算术均值/SD/SEM；对数口径先 log10 再聚合与统计，最后换回原单位显示。
"""
import csv
import json
import math
import os
import re
import sys
import traceback

import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt

T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
        21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def _flat(d, out=None, path=""):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            kl = str(k).lower().strip()
            if isinstance(v, dict):
                _flat(v, out, path + "/" + kl)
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


def _norm(s):
    return re.sub(r"[\s_\-\(\)（）\[\]/]+", "", str(s).strip().lower())


def parse_design(path):
    raw = json.load(open(path, encoding="utf-8"))
    f = _flat(raw)
    d = {"raw": raw}
    d["group_col"] = _find(f, ["group_col", "group_column", "group", "组别", "group_name", "condition", "treatment", "组别列"])
    d["subject_col"] = _find(f, ["subject_col", "subject_column", "subject", "subject_id", "individual", "个体", "sample_id", "样本", "biological_replicate", "bio_rep"])
    d["rep_col"] = _find(f, ["replicate_col", "replicate_column", "technical_replicate_col", "technical_replicate", "replicate", "rep", "技术重复", "重复"])
    d["value_col"] = _find(f, ["value_col", "value_column", "value", "measurement", "measure", "测量", "数值", "读数", "signal"])
    d["paired"] = _find(f, ["paired", "is_paired", "配对", "pairing", "paired_design"], False)
    if isinstance(d["paired"], str):
        d["paired"] = d["paired"].strip().lower() in ("true", "1", "yes", "paired", "是", "配对")
    else:
        d["paired"] = bool(d["paired"])
    eb = _find(f, ["error_bar", "errorbar", "error", "误差线", "error_type", "error_bars"], "sd")
    eb = str(eb).lower()
    if "sem" in eb or "标准误" in eb:
        d["err"] = "sem"
    elif "ci" in eb or "置信" in eb:
        d["err"] = "ci"
    elif "sd" in eb or "std" in eb or "标准差" in eb:
        d["err"] = "sd"
    else:
        d["err"] = "sd"
    sc = _find(f, ["scale", "axis_scale", "y_scale", "log", "口径", "log10", "transform", "stat_scale"], "linear")
    sc_s = str(sc).lower()
    d["log"] = ("log" in sc_s) or ("对数" in str(sc)) or (sc is True)
    d["ylabel"] = _find(f, ["ylabel", "y_label", "y_title", "纵轴", "yaxis", "value_label"], None)
    d["groups"] = _find(f, ["groups", "group_order", "group_list", "组别顺序"], None)
    # 若 group_col/subject_col 是 dict 列名
    for k in ("group_col", "subject_col", "rep_col", "value_col"):
        v = d[k]
        if isinstance(v, dict):
            v = _find(_flat(v), ["col", "column", "name", "field", "列名"])
            d[k] = v
        if v is not None and not isinstance(v, str):
            d[k] = str(v)
    return d


def read_raw(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        text = fh.read()
    delim = ","
    first = text.splitlines()[0] if text.splitlines() else ""
    if first.count("\t") > first.count(","):
        delim = "\t"
    rows = list(csv.reader(text.splitlines(), delimiter=delim))
    hi = 0
    for i, r in enumerate(rows[:20]):
        joined = " ".join(r).lower()
        if any(k in joined for k in ("group", "组", "subject", "个体", "value", "measure", "rep")):
            hi = i
            break
    header = [h.strip() for h in rows[hi]]
    out = []
    for r in rows[hi + 1:]:
        if not r or all(not x.strip() for x in r):
            continue
        out.append({header[i]: (r[i].strip() if i < len(r) else "") for i in range(len(header))})
    return header, out


def pick_col(header, prefer, keys):
    hn = {h: _norm(h) for h in header}
    if prefer:
        pn = _norm(prefer)
        for h, n in hn.items():
            if n == pn:
                return h
        for h, n in hn.items():
            if pn in n or n in pn:
                return h
    for k in keys:
        kn = _norm(k)
        for h, n in hn.items():
            if kn == n or kn in n:
                return h
    return None


def _f(v):
    try:
        return float(str(v).strip())
    except Exception:
        return None


def compute(header, rows, d):
    gc = pick_col(header, d["group_col"], ["group", "组别", "condition", "treatment", "组"])
    sc = pick_col(header, d["subject_col"], ["subject", "subject_id", "individual", "个体", "sample", "biological", "bio"])
    rc = pick_col(header, d["rep_col"], ["replicate", "tech", "rep", "技术重复", "重复"])
    vc = pick_col(header, d["value_col"], ["value", "measurement", "measure", "signal", "读数", "测量", "数值", "response"])
    if gc is None or vc is None:
        raise RuntimeError("无法识别 group/value 列，表头=%s" % header)
    recs = []
    for i, r in enumerate(rows):
        v = _f(r.get(vc, ""))
        g = str(r.get(gc, "")).strip()
        if v is None or not g:
            continue
        s = str(r.get(sc, "")).strip() if sc else ""
        if not s:
            s = "S%03d" % (i + 1)
        rep = str(r.get(rc, "")).strip() if rc else ""
        recs.append({"g": g, "s": s, "rep": rep, "v": v})
    if d["log"]:
        vv = [x["v"] for x in recs if x["v"] > 0]
        mini = min(vv) if vv else 0
        for x in recs:
            x["t"] = math.log10(x["v"]) if x["v"] > 0 else None
            if x["v"] <= 0:
                x["t"] = None
    else:
        for x in recs:
            x["t"] = x["v"]
    # 每个个体在每个组：技术重复均值（log 口径在 log10 尺度平均）
    subj = {}
    for x in recs:
        if x["t"] is None:
            continue
        subj.setdefault((x["g"], x["s"]), []).append(x["t"])
    subj_mean = {k: (sum(v) / len(v)) for k, v in subj.items()}
    groups = []
    if isinstance(d.get("groups"), list) and d["groups"]:
        for g in d["groups"]:
            if isinstance(g, dict):
                g = g.get("name") or g.get("label") or g.get("id")
            g = str(g)
            if g not in groups:
                groups.append(g)
    for x in recs:
        if x["g"] not in groups:
            groups.append(x["g"])
    # 配对：剔除任一组缺失的个体
    if d["paired"]:
        present = {}
        for (g, s) in subj_mean:
            present.setdefault(s, set()).add(g)
        keep = {s for s, gs in present.items() if all(g in gs for g in groups) and len(groups) > 1}
    else:
        keep = set(s for (g, s) in subj_mean)
    res_groups = []
    for g in groups:
        subj_g = {s: subj_mean[(g, s)] for (gg, s) in subj_mean if gg == g and s in keep}
        vals = list(subj_g.values())
        n = len(vals)
        stat = {"group": g, "n": n, "subjects": subj_g}
        if n == 0:
            stat.update({"mean": None, "sd": None, "sem": None, "err": None, "center": None})
            res_groups.append(stat)
            continue
        m = sum(vals) / n
        if n > 1:
            sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
        else:
            sd = 0.0
        sem = sd / math.sqrt(n) if n > 0 else None
        if d["err"] == "sem":
            err = sem
        elif d["err"] == "ci":
            t = T975.get(n - 1, 1.96)
            err = t * sem
        else:
            err = sd
        stat.update({"mean": m, "sd": sd, "sem": sem, "err": err})
        if d["log"]:
            stat["center"] = 10 ** m
            stat["lower"] = 10 ** (m - err)
            stat["upper"] = 10 ** (m + err)
            stat["subjects_linear"] = {s: 10 ** v for s, v in subj_g.items()}
        else:
            stat["center"] = m
            stat["lower"] = m - err
            stat["upper"] = m + err
            stat["subjects_linear"] = dict(subj_g)
        res_groups.append(stat)
    err_name = {"sd": "SD", "sem": "SEM", "ci": "95% CI"}[d["err"]]
    return {"groups": res_groups, "paired": d["paired"], "log": d["log"], "err_name": err_name, "keep": sorted(keep)}


def make_figure(st, d, outdir):
    mpl.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif",
                         "font.sans-serif": ["DejaVu Sans", "Arial", "Noto Sans CJK SC", "SimHei"], "axes.unicode_minus": False})
    gs = [g for g in st["groups"] if g["n"] > 0]
    fig, ax = plt.subplots(figsize=(max(3.2, 1.4 * len(gs) + 1.2), 3.4))
    xs = list(range(len(gs)))
    for i, g in enumerate(gs):
        ax.bar(i, g["center"], width=0.56, color="#4C78A8", alpha=0.80, edgecolor="black", linewidth=0.8, zorder=1)
        if g["n"] > 1:
            ax.errorbar(i, g["center"], yerr=[[g["center"] - g["lower"]], [g["upper"] - g["center"]]],
                        fmt="none", ecolor="black", elinewidth=1.2, capsize=4, capthick=1.2, zorder=3)
    # subject points
    import itertools
    def jitter(k, width=0.16):
        if k <= 1:
            return [0.0]
        return [(-width + 2 * width * j / (k - 1)) for j in range(k)]
    subj_maps = []
    for i, g in enumerate(gs):
        sm = g["subjects_linear"]
        sids = list(sm.keys())
        offs = jitter(len(sids))
        subj_maps.append(sm)
        for j, s in enumerate(sids):
            ax.plot(i + offs[j], sm[s], "o", ms=4.5, color="#2F2F2F", zorder=4)
    if st["paired"]:
        for s in st["keep"]:
            pts = [(i, g["subjects_linear"][s]) for i, g in enumerate(gs) if s in g["subjects_linear"]]
            if len(pts) > 1:
                ax.plot([p[0] + jitter(len(g["subjects_linear"]))[list(g["subjects_linear"].keys()).index(s)] for p, g in zip(pts, gs)],
                        [p[1] for p in pts], "-", color="gray", lw=0.7, alpha=0.7, zorder=2)
    ax.set_xticks(xs)
    ax.set_xticklabels([g["group"] for g in gs])
    ax.set_ylabel(d.get("ylabel") or ("Value (log scale axis)" if st["log"] else "Value"))
    if st["log"]:
        ax.set_yscale("log")
    ax.tick_params(axis="both", labelsize=8)
    title = "%s  (n = %s; error bars: %s)" % (d.get("ylabel") or "Measurement", ", ".join(str(g["n"]) for g in gs), st["err_name"])
    ax.set_title(title, fontsize=8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    os.makedirs(outdir, exist_ok=True)
    fig.savefig(os.path.join(outdir, "figure.svg"), format="svg", bbox_inches="tight")
    fig.savefig(os.path.join(outdir, "figure.png"), format="png", dpi=600, bbox_inches="tight")
    plt.close(fig)


def make_caption(st, d):
    parts = []
    scale_txt = "log10-transformed before aggregation and back-transformed for display (geometric means)" if st["log"] else "linear scale (arithmetic means)"
    parts.append("Quantification of %s." % (d.get("ylabel") or "the measured response"))
    seg = []
    for g in st["groups"]:
        if g["n"] == 0:
            seg.append("%s: no valid samples" % g["group"])
            continue
        seg.append("%s: n = %d, mean = %.3g, %s = %.3g" % (g["group"], g["n"], g["center"], st["err_name"], g["err"]))
    parts.append("Data are shown as " + "; ".join(seg) + ".")
    if st["paired"]:
        parts.append("Paired design: individuals missing data in any group were excluded; each data point represents one independent biological subject connected across groups (n = %d subjects with complete pairs)." % len(st["keep"]))
    else:
        parts.append("Each data point represents one independent biological subject; technical replicates were averaged within each subject before computing n.")
    parts.append("Bar heights show the group center (%s), individual points show subject-level values, and error bars represent %s." % ("geometric mean" if st["log"] else "arithmetic mean", st["err_name"]))
    parts.append("Statistics were computed on the %s." % scale_txt)
    parts.append("No statistical significance test was performed; n refers to independent biological samples, not technical replicates.")
    return " ".join(parts)


def run(raw_path, design_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    d = parse_design(design_path)
    header, rows = read_raw(raw_path)
    st = compute(header, rows, d)
    st_out = {"paired": st["paired"], "log": st["log"], "err_name": st["err_name"], "n_subjects_complete": len(st["keep"]),
              "groups": [{k: v for k, v in g.items() if k != "subjects"} for g in st["groups"]]}
    for g in st["groups"]:
        if isinstance(g.get("subjects"), dict):
            g["subjects"] = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in g["subjects"].items()}
    json.dump(st, open(os.path.join(outdir, "stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    make_figure(st, d, outdir)
    cap = make_caption(st, d)
    open(os.path.join(outdir, "caption.txt"), "w", encoding="utf-8").write(cap)
    json.dump({"status": "ok", "files": ["figure.svg", "figure.png", "caption.txt", "stats.json"], "caption": cap, "text": cap},
              open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(cap)


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print("用法: make_plot.py <raw.csv> <design.json> <输出目录>"); return 1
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