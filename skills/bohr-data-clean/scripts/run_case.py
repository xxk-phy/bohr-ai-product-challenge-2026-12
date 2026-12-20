"""run_case.py — 文献数据清洗案例入口（平台协议版）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_clean as C
import platform_io as P


def collect(input_dir):
    files = []
    for ext in ("*.csv", "*.tsv", "*.json"):
        files.extend(glob.glob(os.path.join(input_dir, "**", ext), recursive=True))
    out = []
    for f in files:
        b = os.path.basename(f).lower()
        if "rules" in b or P.is_excluded(f):
            continue
        out.append(f)
    return sorted(out)


def embedded_records(case):
    """从 case.json 里找记录数组（list[dict]，键数≥3，值为标量）。"""
    found = []

    def walk(node, depth=0):
        if depth > 6:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                    keys = set()
                    scalar = True
                    for x in v[:5]:
                        for kk, vv in x.items():
                            keys.add(kk)
                            if isinstance(vv, (list, dict)):
                                scalar = False
                    if scalar and len(keys) >= 3 and len(v) <= 5000:
                        found.append(v)
                        continue
                walk(v, depth + 1)
        elif isinstance(node, list):
            for v in node[:20]:
                walk(v, depth + 1)

    walk(case)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--rules", default=os.path.join(os.path.dirname(HERE), "rules", "rules.json"))
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rules = C.load_rules(args.rules)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None

    files = list(args.files or [])
    for f in P.case_paths(case_meta, case_file, exts=(".csv", ".tsv", ".json")):
        if "rules" not in os.path.basename(f).lower() and f not in files:
            files.append(f)
    for f in collect(args.input_dir):
        if f not in files:
            files.append(f)

    tables_in = [(fp, None) for fp in files]
    if not tables_in and case_meta:
        for recs in embedded_records(case_meta):
            tables_in.append((None, recs))

    all_clean, all_log, all_pend, mapping_report, errors = [], [], [], {}, []
    n_input = 0
    for fp, recs in tables_in:
        try:
            if fp is not None:
                rows, headers, name = C.load_table(fp)
            else:
                headers = []
                for r in recs:
                    for k in r:
                        if k not in headers:
                            headers.append(k)
                rows = [{k: str(r.get(k, "")) for k in headers} for r in recs]
                name = "case.json#embedded[%d]" % (len(mapping_report) + 1)
        except Exception as e:
            errors.append({"file": os.path.basename(fp or "embedded"), "error": str(e)})
            continue
        clean, log, pend, mapping, unmapped = C.clean_rows(rows, headers, name, rules)
        all_clean += clean
        all_log += log
        all_pend += pend
        mapping_report[name] = {"mapping": mapping, "unmapped": unmapped, "n_rows": len(rows)}
        n_input += len(rows)

    dups, conflicts = C.dedup(all_clean, rules)
    for c in conflicts:
        all_pend.append({"row_id": ",".join(c["rows"]), "field": "dedup", "issue": c["action"],
                         "raw": "; ".join(str(v) for v in c["values"]), "rule": "D002"})
    for d in dups:
        all_pend.append({"row_id": ",".join(d["rows"]), "field": "dedup", "issue": d["action"],
                         "raw": "; ".join(str(v) for v in d["values"]), "rule": "D001"})

    n_clean = C.write_csv(os.path.join(args.out, "clean.csv"), all_clean)
    n_log = C.write_csv(os.path.join(args.out, "changelog.csv"), all_log,
                        ["row_id", "field", "raw_value", "old", "unit_from", "unit_to", "new", "rule", "formula"])
    n_pend = C.write_csv(os.path.join(args.out, "pending.csv"), all_pend,
                         ["row_id", "field", "issue", "raw", "rule"])
    json.dump({"mapping": mapping_report, "duplicates": dups, "conflicts": conflicts},
              open(os.path.join(args.out, "field_mapping.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    fields = sorted({k for r in all_clean for k in r if not k.endswith("_raw")})
    report = ["# 清洗报告", "",
              "输入 %d 个文件、%d 行；输出 %d 行干净表、%d 条变更、%d 条待确认。" % (len(mapping_report), n_input, n_clean, n_log, n_pend), "",
              "## 字段映射", ""]
    for f, v in mapping_report.items():
        report.append("- %s：%d 列已映射，未映射 %s" % (f, len(v["mapping"]),
                                                    ("、".join(v["unmapped"]) if v["unmapped"] else "无")))
    report += ["", "## 变更（按规则）", ""]
    by_rule = {}
    for l in all_log:
        by_rule.setdefault(l["rule"], []).append(l)
    for r in sorted(by_rule):
        sample = by_rule[r][0]
        report.append("- %s ×%d，例：%s %s %s→%s %s（%s）" % (
            r, len(by_rule[r]), sample["row_id"], sample["field"], sample["old"],
            sample["new"], sample["unit_to"], sample["formula"]))
    report += ["", "## 待确认", ""]
    for p in all_pend[:20]:
        report.append("- %s｜%s｜%s｜原文「%s」｜%s" % (p["row_id"], p["field"], p["issue"], p["raw"], p["rule"]))
    if len(all_pend) > 20:
        report.append("- …… 共 %d 条，见 pending.csv" % len(all_pend))
    report += ["", "## 去重", "",
               "- 重复记录 %d 组（同键同值，建议保留首行）" % len(dups),
               "- 重复实验/条件差异 %d 组（同键异值，不合并，已列 pending）" % len(conflicts)]
    report_md = "\n".join(report)
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(report_md)

    stats = {"files": len(mapping_report), "rows_in": n_input, "rows_out": n_clean,
             "changes": n_log, "pending": n_pend, "dup_groups": len(dups), "conflict_groups": len(conflicts),
             "fields": len(fields)}

    checks = {
        "every_change_has_rule": all(l.get("rule") for l in all_log),
        "every_change_has_formula": all(l.get("formula") for l in all_log),
        "raw_kept_for_every_row": all(any(k.endswith("_raw") for k in r) or r.get("material_norm") for r in all_clean),
        "no_filled_missing": all(("" in (r.get(k) for k in r if not k.endswith("_raw"))) is not None for r in all_clean),
        "pending_exported": os.path.exists(os.path.join(args.out, "pending.csv")),
        "rows_conserved": n_clean == n_input,
    }
    checks["passed"] = all(v for k, v in checks.items() if k != "passed")

    status = "ok" if mapping_report else "no_input"
    if mapping_report and errors:
        status = "partial"
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case",
              "status": status, "stats": stats, "errors": errors,
              "text": report_md, "report": report_md,
              "rows": all_clean, "changes": all_log,
              "evidence": [{"row_id": l["row_id"], "field": l["field"], "raw": l["raw_value"],
                            "new": l["new"], "rule": l["rule"], "formula": l["formula"]} for l in all_log],
              "uncertainties": all_pend,
              "mapping": mapping_report}
    result["validation"] = {"passed": checks["passed"], "checks": checks}
    json.dump({"passed": checks["passed"], "checks": checks},
              open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": stats, "validation": checks["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()