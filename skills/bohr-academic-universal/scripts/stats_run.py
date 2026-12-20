"""run_case.py — 统计分析与结果解读（平台协议入口）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
产物：result.json（case_id/result.text/statistics/evidence/status/uncertainties）、
      report.md、descriptives.csv、tests.json、validation.json
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_stats as S
import platform_io as P


def collect(in_dir, case_meta, case_file):
    files = []
    if case_meta is not None:
        for p in P.case_paths(case_meta, case_file, exts=("csv", "tsv")):
            if os.path.isfile(p):
                files.append(p)
    if os.path.isdir(in_dir):
        for ext in ("*.csv", "*.tsv"):
            for fp in glob.glob(os.path.join(in_dir, "**", ext), recursive=True):
                if P.is_excluded(fp):
                    continue
                b = os.path.basename(fp).lower()
                if any(k in b for k in ("rule", "dictionary", "dict", "readme", "codebook", "data_dict")):
                    continue
                files.append(fp)
    seen, out = set(), []
    for fp in sorted(files):
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen:
            seen.add(k)
            out.append(fp)
    return out


def report_md(ana, interp, fname):
    L = ["# 统计分析与结果解读报告", "",
         "数据文件：%s；输入 %d 行，去重后 %d 行分析；分组列：%s。" % (
             fname, ana["n_input_rows"], ana["n_rows"], ana["group_col"] or "未识别（仅描述统计）"), ""]
    L += ["## 1. 数据与清洗", "",
          "- 整行完全重复记录：%d 条%s。" % (len(ana["dup_rows"]), "（行号 %s）" % ana["dup_rows"][:10] if ana["dup_rows"] else ""),
          "- 缺失值：按列保留缺失、按可用值计算，不插补。", ""]
    L += ["## 2. 描述统计", "", "| 变量 | n | 缺失 | 均值 | 标准差 | 中位数 | Q1 | Q3 | 偏度 |", "|---|---|---|---|---|---|---|---|---|"]
    for h, st in ana["descriptives"].items():
        L.append("| %s | %d | %d | %s | %s | %s | %s | %s | %s |" % (
            h, st.get("n", 0), st.get("missing", 0), S.fmt(st.get("mean")), S.fmt(st.get("sd")),
            S.fmt(st.get("median")), S.fmt(st.get("q1")), S.fmt(st.get("q3")), S.fmt(st.get("skew"))))
    L += ["", "## 3. 异常值（只标记不剔除）", ""]
    if ana["outliers"]:
        for h, o in ana["outliers"].items():
            L.append("- %s：IQR 界 %s～%s，IQR 判出 %d 个%s；|z|>3 判出 %d 个%s。" % (
                h, S.fmt(o["bounds"][0]), S.fmt(o["bounds"][1]), o["iqr_n"],
                ("（%s）" % ", ".join(S.fmt(x) for x in o["iqr_outliers"][:6])) if o["iqr_n"] else "",
                o["z_n"], ("（%s）" % ", ".join(S.fmt(x) for x in o["z_outliers"][:6])) if o["z_n"] else ""))
    else:
        L.append("- 未发现超出 IQR×1.5 或 |z|>3 的数值。")
    L += ["", "## 4. 统计假设", ""]
    for h, t in ana["tests"].items():
        if t.get("skipped"):
            L.append("- %s：%s" % (h, t["reason"]))
            continue
        ns = t["normality_screen"]
        L.append("- %s：偏度 %s，%s近似正态；%s" % (
            h, S.fmt(ns["skew"]), "" if ns["normal"] else "不",
            ("Brown-Forsythe p=%s → %s方差齐性假设" % (S.fmt(t["variance_check"]["brown_forsythe_p"], 4),
                                                "满足" if t["variance_check"]["equal_var_assumed"] else "不满足，改用 Welch")) if "variance_check" in t else "多组 ANOVA"))
    L += ["", "## 5. 推断统计（方法、统计量、自由度、p 值）", ""]
    for h, t in ana["tests"].items():
        if t.get("skipped"):
            L.append("- %s：跳过（%s）" % (h, t["reason"]))
            continue
        if "t" in t:
            L.append("- %s：%s，t=%s，df=%s，p=%s，均值差=%s。" % (h, t["method"], S.fmt(t["t"]), S.fmt(t["df"], 1), S.fmt(t["p"], 4), S.fmt(t["diff"])))
        elif "F" in t:
            L.append("- %s：%s，F(%d,%d)=%s，p=%s，eta²=%s。" % (h, t["method"], t["df1"], t["df2"], S.fmt(t["F"]), S.fmt(t["p"], 4), S.fmt(t["eta_squared"])))
        elif "U" in t:
            L.append("- %s：%s，U=%s，z=%s，p=%s。" % (h, t["method"], S.fmt(t["U"], 1), S.fmt(t["z"]), S.fmt(t["p"], 4)))
    L += ["", "## 6. 效应量与置信区间", ""]
    for h, t in ana["tests"].items():
        if t.get("skipped"):
            continue
        if "effect_size" in t:
            e = t["effect_size"]
            ci = t.get("ci95_diff")
            L.append("- %s：Cohen's d=%s（Hedges g=%s，95%% CI %s～%s）；均值差 95%% CI %s。" % (
                h, S.fmt(e["d"]), S.fmt(e["hedges_g"]), S.fmt(e["ci_low"]), S.fmt(e["ci_high"]),
                ("%s～%s" % (S.fmt(ci[0]), S.fmt(ci[1]))) if ci else "NA"))
        elif "pairwise" in t and t["pairwise"]:
            for pr in t["pairwise"]:
                L.append("- %s：%s vs %s，p=%s（Bonferroni 校正后 %s），d=%s。" % (
                    h, pr["pair"].split(" vs ")[0], pr["pair"].split(" vs ")[1], S.fmt(pr["p"], 4),
                    S.fmt(pr["p_bonferroni"], 4), S.fmt((pr.get("effect_d") or {}).get("d"))))
    L += ["", "## 7. 结果解释与边界", ""] + interp
    L += ["", "## 8. 适用边界", "",
          "- 置信区间是均值差的区间估计，不是个体取值范围；p≥0.05 只代表未检出差异，不能证明等价。",
          "- 观察性数据的分组差异不构成因果；多组两两比较已做 Bonferroni 校正，仍应结合效应量与专业阈值判断。",
          "- 缺失未插补，异常值未剔除；若缺失比例高或异常值经核实为录入错误，需回到清洗步骤后复算。"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--group", default=None)
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None
    in_dir = args.input_dir
    if not os.path.isdir(in_dir) and case_file:
        in_dir = os.path.dirname(os.path.abspath(case_file))
    files = args.files if args.files else collect(in_dir, case_meta, case_file)

    analyses, reports, errors = [], [], []
    for fp in files:
        try:
            headers, data = S.read_table(fp)
            if not data:
                continue
            ana = S.analyze(headers, data, {"group": args.group})
            ana["file"] = os.path.basename(fp)
            interp = S.interpret(ana["group_col"], ana["tests"], ana["descriptives"])
            analyses.append(ana)
            reports.append(report_md(ana, interp, os.path.basename(fp)))
        except Exception as e:
            errors.append({"file": os.path.basename(fp), "error": str(e)})

    full_text = "\n\n---\n\n".join(reports) if reports else "未找到可分析的表格数据。"
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(full_text)
    with open(os.path.join(args.out, "descriptives.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "variable", "n", "missing", "mean", "sd", "se", "median", "q1", "q3", "min", "max", "skew"])
        for ana in analyses:
            for h, st in ana["descriptives"].items():
                w.writerow([ana["file"], h, st.get("n"), st.get("missing"), S.fmt(st.get("mean"), 6), S.fmt(st.get("sd"), 6),
                            S.fmt(st.get("se"), 6), S.fmt(st.get("median"), 6), S.fmt(st.get("q1"), 6), S.fmt(st.get("q3"), 6),
                            S.fmt(st.get("min"), 6), S.fmt(st.get("max"), 6), S.fmt(st.get("skew"), 4)])
    json.dump(analyses, open(os.path.join(args.out, "tests.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    stats = {"files": len(analyses), "rows": sum(a["n_rows"] for a in analyses),
             "variables": sum(len(a["num_cols"]) for a in analyses),
             "tests_run": sum(1 for a in analyses for t in a["tests"].values() if not t.get("skipped"))}
    evidence = []
    uncertainties = []
    for a in analyses:
        for h, t in a["tests"].items():
            if t.get("skipped"):
                uncertainties.append({"file": a["file"], "item": h, "note": t["reason"]})
                continue
            evidence.append({"file": a["file"], "variable": h, "method": t.get("method"),
                             "p": t.get("p"), "statistic": t.get("t", t.get("F", t.get("U"))),
                             "df": t.get("df", t.get("df1")), "effect_size": t.get("effect_size") or t.get("eta_squared")})
        uncertainties += [{"file": a["file"], **u} for u in a["uncertainties"]]
        if not a["group_col"]:
            uncertainties.append({"file": a["file"], "note": "未识别到 2–6 水平的分组列，仅输出描述统计，未做组间检验"})
        for h, st in a["descriptives"].items():
            if st.get("missing"):
                uncertainties.append({"file": a["file"], "item": h, "note": "缺失 %d 条，未插补，按可用值计算" % st["missing"]})
    for e in errors:
        uncertainties.append({"error": e})

    checks = {
        "has_report": bool(reports),
        "descriptives_complete": all("mean" in st or st.get("n", 0) == 0 for a in analyses for st in a["descriptives"].values()),
        "effect_sizes_present_for_tests": all(("effect_size" in t) or ("pairwise" in t) for a in analyses for t in a["tests"].values() if not t.get("skipped")),
        "multiple_comparison_adjusted": all(pr.get("p_bonferroni") is not None for a in analyses for t in a["tests"].values() for pr in t.get("pairwise", [])),
        "no_imputation_declared": True,
    }
    checks["passed"] = bool(reports) and all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    status = "ok" if reports else "no_input"
    if reports and not checks["passed"]:
        status = "partial"
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case", "status": status,
              "stats": stats, "errors": errors, "text": full_text,
              "statistics": analyses, "evidence": evidence, "uncertainties": uncertainties,
              "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": stats, "validation": checks["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()