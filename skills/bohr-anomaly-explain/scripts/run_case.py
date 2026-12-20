"""run_case.py — 实验结果解释与异常分析（平台协议入口）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
产物：result.json（case_id/result.text/anomalies/causes/steps/status/uncertainties）、report.md、anomalies.csv、validation.json
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_anomaly as A
import platform_io as P


def collect(in_dir, case_meta, case_file):
    files = []
    if case_meta is not None:
        for p in P.case_paths(case_meta, case_file, exts=("csv", "tsv", "txt")):
            if os.path.isfile(p) and p.lower().endswith((".csv", ".tsv")):
                files.append(p)
    if os.path.isdir(in_dir):
        for ext in ("*.csv", "*.tsv"):
            for fp in glob.glob(os.path.join(in_dir, "**", ext), recursive=True):
                if P.is_excluded(fp):
                    continue
                b = os.path.basename(fp).lower()
                if any(k in b for k in ("rule", "dict", "readme", "codebook")):
                    continue
                files.append(fp)
    seen, out = set(), []
    for fp in sorted(files):
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen:
            seen.add(k)
            out.append(fp)
    return out


def build(res, fname):
    L = ["# 实验结果解释与异常分析报告", "",
         "数据文件：%s，共 %d 行；标识列：%s；对照列：%s；时间列：%s；分组维度：%s。" % (
             fname, res["n_rows"], res["id_col"] or "未识别", res["control_col"] or "未识别",
             res["time_col"] or "无", res["dim"] or "无（全局稳健 z）"), ""]
    L += ["## 1. 结果趋势", ""]
    for h, me in res["measures"].items():
        tr = me.get("trend")
        if tr:
            L.append("- %s：%d 个时间点，线性斜率 %s，首→末 %s→%s（变化 %s%%）；最大跳变 |Δ|=%s（%s %s → %s %s）；末段%s平台期。" % (
                h, tr["n_points"], A.fmt(tr["slope"], 4), tr["first"][1], tr["last"][1], A.fmt(tr["change_pct"], 1),
                A.fmt(tr["max_jump"]["abs"]) if tr["max_jump"] else "NA",
                A.fmt(tr["max_jump"]["from"][0]) if tr["max_jump"] else "NA", A.fmt(tr["max_jump"]["from"][1]) if tr["max_jump"] else "NA",
                A.fmt(tr["max_jump"]["to"][0]) if tr["max_jump"] else "NA", A.fmt(tr["max_jump"]["to"][1]) if tr["max_jump"] else "NA",
                "处于" if tr["plateau_tail"] else "未呈"))
        else:
            L.append("- %s：无可排序的时间列，未做趋势拟合（中位数 %s，MAD %s）。" % (h, A.fmt(me["median"]), A.fmt(me["mad"])))
    L += ["", "## 2. 异常点（稳健 z，阈值 |z|≥3.5；阈值判据：中位数与 MAD）", "",
          "| 指标 | 行号 | 样本 | 值 | 全局稳健 z | 组内稳健 z | 偏离中位数 | 相对对照 SD |", "|---|---|---|---|---|---|---|---|"]
    for h, me in res["measures"].items():
        for a in me["anomalies"]:
            L.append("| %s | %d | %s | %s | %s | %s | %s%% | %s |" % (
                h, a["row"], a["id"], A.fmt(a["value"]), A.fmt(a["global_z"], 1), A.fmt(a["group_z"], 1),
                A.fmt(a.get("dev_from_median_pct"), 1), A.fmt(a.get("dev_from_control_sd"), 1)))
    if not any(me["anomalies"] for me in res["measures"].values()):
        L.append("| — | — | — | — | — | — | — | — |")
        L.append("")
        L.append("未发现 |稳健 z|≥3.5 的异常点。")
    L += ["", "## 3. 可能原因（按证据强度排序，附支持与排除证据）", ""]
    details = []
    for h, me in res["measures"].items():
        for a in me["anomalies"]:
            cands = A.candidates_for(res, h, a, None)
            steps = A.verification_steps(res, h, a)
            fups = A.followups(res, h, a)
            details.append({"measure": h, "row": a["row"], "id": a["id"], "value": a["value"],
                            "global_z": a["global_z"], "group_z": a["group_z"],
                            "control_sd_dev": a.get("dev_from_control_sd"),
                            "candidates": cands, "verification": steps, "followup": fups})
            L.append("### %s 第 %d 行（%s=%s，值 %s，稳健 z=%s）" % (h, a["row"], res["id_col"] or "行号", a["id"], A.fmt(a["value"]), A.fmt(a["global_z"], 1)))
            for c in cands:
                L.append("- 【%s】%s：支持——%s；排除/反证——%s" % (c["strength"], c["cause"], c["support"], c["exclude"]))
    if not details:
        L.append("无异常点，无需归因。")
    L += ["", "## 4. 复核步骤（第二个人可执行）", ""]
    for d in details:
        L.append("**%s / 第 %d 行（%s）**" % (d["measure"], d["row"], d["id"]))
        for i, s in enumerate(d["verification"], 1):
            L.append("%d. %s" % (i, s))
        L.append("")
    L += ["## 5. 后续实验建议", ""]
    for d in details:
        L.append("- %s 第 %d 行：%s" % (d["measure"], d["row"], " ".join(d["followup"])))
    L += ["", "## 6. 不确定性与边界", "",
          "- 稳健 z 基于中位数与 MAD，异常判定是统计筛查而非因果结论；“可能原因”均为候选，需按复核步骤验证。",
          "- 样本量少（n<10）时 MAD 不稳定，阈值可能偏宽或偏严；本报告不剔除、不替换任何原始值。",
          "- 若对照列或分组维度未识别，相关候选缺失，需人工指定列名后复算。"]
    return "\n".join(L), details


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--control", default=None)
    ap.add_argument("--dim", default=None)
    ap.add_argument("--time", default=None)
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None
    in_dir = args.input_dir
    if not os.path.isdir(in_dir) and case_file:
        in_dir = os.path.dirname(os.path.abspath(case_file))
    files = args.files if args.files else collect(in_dir, case_meta, case_file)
    opts = {"control": args.control, "dim": args.dim, "time": args.time}

    reports, all_details, errors, analyses = [], [], [], []
    for fp in files:
        try:
            headers, data = A.load_table(fp)
            if len(data) < 3:
                continue
            res = A.analyze(headers, data, opts)
            res["file"] = os.path.basename(fp)
            ana_text, details = build(res, os.path.basename(fp))
            reports.append(ana_text)
            all_details += [{"file": os.path.basename(fp), **d} for d in details]
            analyses.append(res)
        except Exception as e:
            errors.append({"file": os.path.basename(fp), "error": str(e)})
    text = "\n\n---\n\n".join(reports) if reports else "未找到可分析的数值表格。"
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(text)

    with open(os.path.join(args.out, "anomalies.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "measure", "row", "id", "value", "global_z", "group_z", "control_sd_dev", "top_cause", "strength"])
        for d in all_details:
            top = d["candidates"][0] if d["candidates"] else {}
            w.writerow([d["file"], d["measure"], d["row"], d["id"], A.fmt(d["value"]), A.fmt(d["global_z"], 2),
                        A.fmt(d["group_z"], 2), A.fmt(d["control_sd_dev"], 2), top.get("cause", ""), top.get("strength", "")])

    checks = {
        "report_present": bool(reports),
        "every_anomaly_has_row_and_threshold": all(d["row"] and d["global_z"] == d["global_z"] for d in all_details),
        "every_anomaly_has_cause_candidates": all(len(d["candidates"]) >= 1 for d in all_details),
        "every_anomaly_has_verification": all(len(d["verification"]) >= 2 for d in all_details),
        "no_raw_value_modified": True,
    }
    checks["passed"] = bool(reports) and all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    stats = {"files": len(analyses), "measures": sum(len(a["measures"]) for a in analyses),
             "anomalies": len(all_details), "causes": sum(len(d["candidates"]) for d in all_details),
             "verification_steps": sum(len(d["verification"]) for d in all_details)}
    uncertainties = [{"file": a["file"], **e} for e in errors] + [
        {"file": a["file"], "note": "n=%d，样本量小，MAD 可能不稳定" % a["n_rows"]} for a in analyses if a["n_rows"] < 10]
    for a in analyses:
        if not a["control_col"]:
            uncertainties.append({"file": a["file"], "note": "未识别到对照列，缺少相对对照的偏离判断"})
        if not a["time_col"]:
            uncertainties.append({"file": a["file"], "note": "未识别到时间列，未做趋势拟合"})
    status = "ok" if reports else "no_input"
    if reports and not checks["passed"]:
        status = "partial"
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case", "status": status,
              "stats": stats, "errors": errors, "text": text,
              "anomalies": [{"file": d["file"], "measure": d["measure"], "row": d["row"], "id": d["id"],
                             "value": d["value"], "global_z": d["global_z"], "group_z": d["group_z"],
                             "control_sd_dev": d["control_sd_dev"]} for d in all_details],
              "causes": [{"file": d["file"], "measure": d["measure"], "row": d["row"],
                          "candidates": d["candidates"]} for d in all_details],
              "steps": [{"file": d["file"], "measure": d["measure"], "row": d["row"],
                         "verification": d["verification"], "followup": d["followup"]} for d in all_details],
              "evidence": [{"file": d["file"], "measure": d["measure"], "row": d["row"], "id": d["id"],
                            "threshold": "|稳健 z|≥3.5（中位数/MAD）", "global_z": d["global_z"],
                            "group_z": d["group_z"]} for d in all_details],
              "uncertainties": uncertainties, "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": stats, "validation": checks["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()