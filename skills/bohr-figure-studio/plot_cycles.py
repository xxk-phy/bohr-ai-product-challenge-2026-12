# -*- coding: utf-8 -*-
"""plot_cycles.py — 电池充放电与循环性能作图（评测入口脚本）。

用法：
    python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>

产物：<输出目录>/figure.svg、figure.png、metrics.json、summary.json、result.json
要点：识别充放电工步 → 容量按活性物质量换算比容量 → 按配置计算循环保持率与库仑效率 → 缺失不补造。
"""
import csv
import json
import os
import re
import sys
import traceback

import matplotlib
matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt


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


def _find(f, keys, default=None):
    for k in keys:
        if k in f and f[k] not in (None, ""):
            return f[k]
    for k in keys:
        for kk, vv in f.items():
            if k in kk and vv not in (None, ""):
                return vv
    return default


def _num(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else default


# ------------------------------------------------------------------ requirements
def parse_req(path):
    raw = json.load(open(path, encoding="utf-8"))
    f = _flat(raw)
    r = {"raw": raw}
    r["mass_g"] = None
    mv = _find(f, ["active_mass_mg", "mass_mg", "活性物质质量(mg)", "活性物质量mg"])
    if mv is not None:
        r["mass_g"] = _num(mv, 0) / 1000.0
    if r["mass_g"] is None:
        mv = _find(f, ["active_mass_g", "mass_g", "活性物质质量(g)", "active_mass"])
        if mv is not None:
            unit = str(_find(f, ["mass_unit", "active_mass_unit", "质量单位"], "g")).lower()
            v = _num(mv, 0)
            r["mass_g"] = v / 1000.0 if ("mg" in unit or "毫克" in unit) else (v * 1000.0 if "kg" in unit else v)
    if r["mass_g"] is None:
        mv = _find(f, ["active_mass", "活性物质质量", "mass"])
        if mv is not None:
            s = str(mv).lower()
            v = _num(s, 0)
            if "mg" in s or "毫克" in s:
                r["mass_g"] = v / 1000.0
            elif "kg" in s:
                r["mass_g"] = v * 1000.0
            elif "g" in s or "克" in s:
                r["mass_g"] = v
    r["mass_g"] = r["mass_g"] or 1.0
    r["width_mm"] = _num(_find(f, ["width_mm", "fig_width_mm", "图宽", "width"]), 89)
    r["target_cycles"] = _find(f, ["target_cycles", "target_cycle", "cycles", "目标循环", "cycle_range", "cycle_list"])
    r["capacity_type"] = str(_find(f, ["capacity_type", "capacity_basis", "capacity_kind", "容量类型", "y_metric", "capacity_metric"], "discharge")).lower()
    r["ce_def"] = str(_find(f, ["coulombic_efficiency", "ce_definition", "ce_def", "efficiency_definition", "库仑效率定义", "ce"], "discharge/charge")).lower()
    r["retention_base"] = _find(f, ["retention_baseline", "retention_base", "retention_reference", "baseline_cycle", "保持率基准", "retention_basis"])
    r["retention_ref_cycle"] = _find(f, ["retention_ref_cycle", "first_cycle", "reference_cycle", "基准循环"])
    return r


# ------------------------------------------------------------------ csv
COLS = {
    "cycle": ["cycle", "cyc", "cycle_no", "cycle_index", "cycle_number", "循环", "循环号", "循环序号", "圈数", "cycleid"],
    "step": ["step", "step_index", "step_no", "step_type", "工步", "工步号", "工步类型", "工步序号", "状态", "mode", "type", "stat", "stage", "过程"],
    "charge_cap": ["charge_capacity", "chg_capacity", "charge cap", "充电容量", "充电比容量"],
    "discharge_cap": ["discharge_capacity", "dchg_capacity", "discharge cap", "放电容量", "放电比容量"],
    "capacity": ["capacity", "cap", "容量", "比容量", "specific capacity", "specific_capacity", "q"],
    "voltage": ["voltage", "volt", "电压", "e.we/v", "ewe"],
    "current": ["current", "curr", "电流", "i/a", "i (ma)", "i (a)"],
    "time": ["time", "时间", "t (h)", "t(h)", "time/h", "time (h)", "time/s"],
    "mass": ["mass", "质量", "active mass"],
}


def norm_name(s):
    s = str(s).strip().strip('"').lower()
    s = re.sub(r"[\s_\-\(\)（）\[\]/]+", "", s)
    return s


def pick_cols(header):
    hn = [norm_name(h) for h in header]
    cols = {}
    used = set()
    for key in ("charge_cap", "discharge_cap", "cycle", "step", "capacity", "voltage", "current", "time", "mass"):
        cands = [norm_name(c) for c in COLS[key]]
        best = None
        for i, h in enumerate(hn):
            if i in used or not h:
                continue
            for c in cands:
                if h == c or c in h:
                    best = i
                    break
            if best is not None:
                break
        if best is not None:
            cols[key] = best
            used.add(best)
    return cols


def read_csv(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        text = fh.read()
    # delimiter
    delim = ","
    first = text.splitlines()[0] if text.splitlines() else ""
    if first.count("\t") > first.count(","):
        delim = "\t"
    elif first.count(";") > first.count(","):
        delim = ";"
    rows = list(csv.reader(text.splitlines(), delimiter=delim))
    # header = first row with a cycle-ish keyword
    hi = 0
    for i, r in enumerate(rows[:30]):
        joined = " ".join(norm_name(x) for x in r)
        if any(k in joined for k in ("cycle", "循环", "工步", "step")):
            hi = i
            break
    header = rows[hi]
    cols = pick_cols(header)
    data = []
    for r in rows[hi + 1:]:
        if not r or len(r) < max(cols.values(), default=0) + 1:
            continue
        rec = {}
        ok = False
        for k, idx in cols.items():
            v = r[idx].strip() if idx < len(r) else ""
            if k in ("cycle",):
                rec[k] = int(_num(v, -1))
                if rec[k] >= 0:
                    ok = True
            else:
                rec[k] = v
        if ok:
            data.append(rec)
    return cols, data, header


def capacity_unit_of(header, cols, key):
    if key in cols and cols[key] < len(header):
        h = str(header[cols[key]]).lower()
        m = re.search(r"(mah/g|mah g-1|mah·g-1|mah\s*g\^?-1|ah/g|mah/cm2|mah cm-2|mah cm^-2)", h)
        if m:
            return m.group(1).replace(" ", "").replace("·", "")
        if "ah" in h and "mah" not in h:
            return "ah"
        if "mah" in h:
            return "mah"
    return None


def classify_kind(rec, cols, cap_unit_hint):
    step = str(rec.get("step", "")).lower().strip()
    if step:
        if any(k in step for k in ("放电", "discharge", "dchg", "dch", "dis")):
            return "discharge"
        if any(k in step for k in ("充电", "charge", "chg", "ch")):
            return "charge"
        if any(k in step for k in ("rest", "静置", "搁置", "open", "pause")):
            return "rest"
    cur = _num(rec.get("current"), None)
    if cur is not None and cur != 0:
        # 电池测试约定：放电电流为正、充电为负
        return "discharge" if cur > 0 else "charge"
    for k in ("discharge_cap", "charge_cap"):
        v = _num(rec.get(k), None)
        if v is not None and abs(v) > 0:
            return "discharge" if k.startswith("dis") else "charge"
    return "unknown"


def to_specific_mah_g(val, unit, mass_g, raw_req_unit=None):
    """返回比容量 mAh/g。"""
    if val is None:
        return None
    if unit in ("mah/g", "ah/g"):
        return val * 1000.0 if unit == "ah/g" else val
    if unit in ("mah/cm2", "mahcm^-2", "mah/cm^2"):
        return val
    # 绝对容量 mAh / Ah
    if unit == "ah":
        val = val * 1000.0
    elif unit is None:
        # 看量级或要求文件；默认 mAh，若 |val| 很小(<1) 且像 Ah 则按配置
        pass
    if raw_req_unit and ("ah" in raw_req_unit and "mah" not in raw_req_unit):
        val = val * 1000.0
    return val / mass_g if mass_g else val


# ------------------------------------------------------------------ main pipeline
def analyze(csv_path, req):
    cols, data, header = read_csv(csv_path)
    cu_charge = capacity_unit_of(header, cols, "charge_cap")
    cu_discharge = capacity_unit_of(header, cols, "discharge_cap")
    cu_generic = capacity_unit_of(header, cols, "capacity")
    mass_g = req["mass_g"]
    # 若 CSV 自带 mass 列，取第一个非空值覆盖配置（配置优先）
    req_unit = str(req.get("raw", {})).lower()
    per_cycle = {}
    for rec in data:
        cyc = rec.get("cycle", -1)
        if cyc is None or cyc < 0:
            continue
        kind = classify_kind(rec, cols, None)
        q = None
        if kind == "charge" and "charge_cap" in cols:
            q = _num(rec.get("charge_cap"), None)
            q = to_specific_mah_g(q, cu_charge or cu_generic, mass_g, req_unit)
        elif kind == "discharge" and "discharge_cap" in cols:
            q = _num(rec.get("discharge_cap"), None)
            q = to_specific_mah_g(q, cu_discharge or cu_generic, mass_g, req_unit)
        if q is None and "capacity" in cols:
            q = _num(rec.get("capacity"), None)
            q = to_specific_mah_g(q, cu_generic, mass_g, req_unit)
        if q is None:
            continue
        d = per_cycle.setdefault(cyc, {"charge": [], "discharge": []})
        if kind in ("charge", "discharge"):
            d[kind].append(q)
        else:
            d["discharge"].append(q)
    cycles = []
    for cyc in sorted(per_cycle):
        qc = sum(per_cycle[cyc]["charge"]) / len(per_cycle[cyc]["charge"]) if per_cycle[cyc]["charge"] else None
        qd = sum(per_cycle[cyc]["discharge"]) / len(per_cycle[cyc]["discharge"]) if per_cycle[cyc]["discharge"] else None
        cycles.append({"cycle": cyc, "charge_mAh_g": qc, "discharge_mAh_g": qd})
    return cols, cycles


def compute_metrics(cycles, req):
    # 保持率基准
    base = None
    rb = req.get("retention_base")
    rb_s = str(rb).lower() if rb is not None else ""
    ctype = req.get("capacity_type", "discharge")
    key = "charge_mAh_g" if ("charge" in ctype and "discharge" not in ctype) else "discharge_mAh_g"
    vals = {c["cycle"]: c[key] for c in cycles if c.get(key) is not None}
    if vals:
        if rb is not None and _num(rb) is not None and (_num(rb) or 0) > 0 and not any(k in rb_s for k in ("first", "initial", "首")):
            rv = _num(rb)
            # 若基准是循环号而非数值基准
            if rv in vals and ("cycle" in rb_s or "圈" in rb_s or rv <= max(vals)):
                base = vals.get(int(rv))
            else:
                base = rv
        else:
            first_key = min(vals)
            base = vals[first_key]
    for c in cycles:
        q = c[key]
        ch, dis = c["charge_mAh_g"], c["discharge_mAh_g"]
        ce = None
        if ch and dis and ch != 0:
            if "/charge" in req["ce_def"] or req["ce_def"] in ("discharge/charge", "dis/charge", "qd/qc"):
                ce = dis / ch * 100.0
            elif "/discharge" in req["ce_def"] or req["ce_def"] in ("charge/discharge", "ch/dis", "qc/qd"):
                ce = ch / dis * 100.0
            else:
                ce = dis / ch * 100.0
        c["coulombic_efficiency_pct"] = ce
        c["retention_pct"] = (q / base * 100.0) if (q is not None and base) else None
    return cycles, key, base


def make_figure(cycles, key, req, outdir):
    mpl.rcParams.update({"svg.fonttype": "none", "font.family": "sans-serif",
                         "font.sans-serif": ["DejaVu Sans", "Arial", "Noto Sans CJK SC", "SimHei"], "axes.unicode_minus": False})
    w_in = req["width_mm"] / 25.4
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(w_in, w_in * 1.05), sharex=True, gridspec_kw={"height_ratios": [2, 1], "hspace": 0.08})
    cyc = [c["cycle"] for c in cycles]
    qc = [c["charge_mAh_g"] for c in cycles]
    qd = [c["discharge_mAh_g"] for c in cycles]
    ax1.plot(cyc, qc, "o-", ms=3, lw=1.2, color="#1f77b4", label="Charge")
    ax1.plot(cyc, qd, "s-", ms=3, lw=1.2, color="#d62728", label="Discharge")
    ax1.set_ylabel("Specific capacity (mAh g$^{-1}$)")
    ax1.legend(frameon=False, fontsize=8)
    ax1.grid(alpha=0.25, ls="--", lw=0.5)
    ce = [c["coulombic_efficiency_pct"] for c in cycles]
    ax2.plot(cyc, ce, "^-", ms=3, lw=1.2, color="#2ca02c")
    ax2.set_ylabel("Coulombic efficiency (%)")
    ax2.set_xlabel("Cycle number")
    ax2.grid(alpha=0.25, ls="--", lw=0.5)
    if any(v is not None for v in ce):
        ax2.set_ylim(min(95, min([v for v in ce if v is not None])) - 2, 105)
    tc = req.get("target_cycles")
    if tc:
        nums = [int(float(x)) for x in (re.findall(r"\d+", str(tc)) or [])]
        if nums:
            ax1.set_xlim(0, max(nums) + 1)
    os.makedirs(outdir, exist_ok=True)
    svg = os.path.join(outdir, "figure.svg")
    fig.savefig(svg, format="svg", bbox_inches="tight")
    fig.savefig(os.path.join(outdir, "figure.png"), format="png", dpi=300, bbox_inches="tight")
    plt.close(fig)
    return svg


def run(csv_path, req_path, outdir):
    os.makedirs(outdir, exist_ok=True)
    req = parse_req(req_path)
    cols, cycles = analyze(csv_path, req)
    cycles, key, base = compute_metrics(cycles, req)
    make_figure(cycles, key, req, outdir)
    json.dump(cycles, open(os.path.join(outdir, "metrics.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    n_ok = len([c for c in cycles if c.get(key) is not None])
    summary = {"status": "ok", "figure": "figure.svg", "n_cycles": n_ok, "capacity_key": key,
               "retention_baseline": base, "first_cycle": cycles[0] if cycles else None,
               "last_cycle": cycles[-1] if cycles else None}
    json.dump(summary, open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    text = ("已按配置识别 %d 个有效循环，容量口径=%s，保持率基准=%s。末圈比容量 %.2f mAh/g，保持率 %.1f%%。"
            % (n_ok, key, base, (cycles[-1].get(key) or 0) if cycles else 0, (cycles[-1].get("retention_pct") or 0) if cycles else 0))
    json.dump({"status": "ok", "files": ["figure.svg", "metrics.json", "summary.json"], "text": text}, open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(text)


def main():
    a = sys.argv[1:]
    if len(a) < 3:
        print("用法: plot_cycles.py <数据.csv> <要求.json> <输出目录>"); return 1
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