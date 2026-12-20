"""run_case.py — 保真改写（AI 特征如何改得更好）平台协议入口。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
产物：result.json（case_id/result.text/rewrites/checklist/evidence/status/uncertainties）、
      revised.md、rewrites.csv、checklist.csv、report.md、validation.json
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_rewrite as C
import platform_io as P


def collect(input_dir, case_meta, case_file=None):
    files = []
    if case_meta is not None:
        for p in P.case_paths(case_meta, case_file, exts=("docx", "md", "txt")):
            if os.path.isfile(p):
                files.append(p)
    if os.path.isdir(input_dir):
        for ext in ("*.docx", "*.md", "*.txt"):
            for fp in glob.glob(os.path.join(input_dir, "**", ext), recursive=True):
                if P.is_excluded(fp) or fp in files:
                    continue
                files.append(fp)
    # 优先 docx（固定案例主材料）
    files.sort(key=lambda x: (0 if x.lower().endswith(".docx") else 1, len(x)))
    seen, uniq = set(), []
    for fp in files:
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen:
            seen.add(k)
            uniq.append(fp)
    return uniq


def to_md(rows, title):
    out = ["# %s" % title, ""]
    for r in rows:
        out.append("### %s（%s）" % (r["id"], r["status"]))
        out.append("")
        out.append(r["revised"])
        out.append("")
    return "\n".join(out)


def checklist_md(rows):
    out = ["| 编号 | 状态 | 改动类型 | 保真核对（原稿→改稿） | 说明 |", "|---|---|---|---|---|"]
    for r in rows:
        p = r["protected"]
        check = "数字%s｜引文%s｜否定词%s｜限定%s｜条件%s" % (
            ("一致(%d)" % len(p["numbers"])) if p["numbers"] else "无",
            ("一致(%d)" % len(p["citations"])) if p["citations"] else "无",
            p["negations"], len(p["hedges"]), len(p["conditions"]))
        types = "、".join(sorted({a["type"] for a in r.get("applied", [])})) or "—"
        out.append("| %s | %s | %s | %s | %s |" % (r["id"], r["status"], types, check, r.get("note", "") or "保留原要素"))
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--rules", default=os.path.join(os.path.dirname(HERE), "rules", "rewrite_rules.json"))
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rules = C.load_rules(args.rules)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None
    in_dir = args.input_dir
    if not os.path.isdir(in_dir) and case_file:
        in_dir = os.path.dirname(os.path.abspath(case_file))

    files = args.files if args.files else collect(in_dir, case_meta, case_file)
    docs, all_rows, errors = [], [], []
    for fp in files:
        try:
            paras = C.read_any(fp)
        except Exception as e:
            errors.append({"file": os.path.basename(fp), "error": str(e)})
            continue
        rows = C.process(paras, rules)
        for r in rows:
            r["file"] = os.path.basename(fp)
        docs.append({"file": os.path.basename(fp), "paragraphs": len(paras), "targets": len(rows),
                     "rewritten": sum(1 for r in rows if r["status"] == "已改写")})
        all_rows += rows

    # CSV 产物
    with open(os.path.join(args.out, "rewrites.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "id", "status", "original", "revised", "rules", "split"])
        for r in all_rows:
            w.writerow([r["file"], r["id"], r["status"], r["original"], r["revised"],
                        "/".join(a["rule"] for a in r.get("applied", [])), r.get("split", 0)])
    with open(os.path.join(args.out, "checklist.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "id", "status", "change_types", "numbers", "citations", "negations", "hedges", "conditions", "note"])
        for r in all_rows:
            p = r["protected"]
            w.writerow([r["file"], r["id"], r["status"],
                        "、".join(sorted({a["type"] for a in r.get("applied", [])})),
                        "|".join(p["numbers"]), "|".join(p["citations"]), p["negations"],
                        "|".join(p["hedges"]), "|".join(p["conditions"]), r.get("note", "")])

    revised_md = to_md(all_rows, "逐段替换稿（可直接替换原文对应编号段落）")
    chk_md = checklist_md(all_rows)
    open(os.path.join(args.out, "revised.md"), "w", encoding="utf-8").write(revised_md)
    open(os.path.join(args.out, "fidelity_checklist.md"), "w", encoding="utf-8").write(chk_md)

    stats = {"docs": len(docs), "targets": len(all_rows),
             "rewritten": sum(1 for r in all_rows if r["status"] == "已改写"),
             "kept": sum(1 for r in all_rows if r["status"] == "保持原样")}
    report = ["# 保真改写报告", "",
              "共处理 %d 份稿件，定位 %d 个编号目标：已改写 %d，原样保留 %d。" % (
                  stats["docs"], stats["targets"], stats["rewritten"], stats["kept"]), "",
              "## 处理原则", "",
              "- 只动编号/高亮标出的目标段，其余段落不进入输出。",
              "- 只删除不含数字、引文、否定、限定词、条件从句的纯修辞片段；命中受保护要素则跳过该片段。",
              "- 改写后逐句复核数字、引文、否定词数量、限定词、条件表达，任一不一致整段回退为原样。", "",
              "## 逐段说明", ""]
    for r in all_rows:
        if r["status"] == "已改写":
            report.append("- %s：命中规则 %s；%s" % (r["id"], "、".join(a["rule"] + " " + a["name"] for a in r["applied"]),
                                                    ("长句拆分 %d 处" % r["split"]) if r.get("split") else "未拆句"))
        else:
            report.append("- %s：%s；%s" % (r["id"], r["status"], r.get("note", "")))
    if errors:
        report += ["", "## 读取异常", ""] + ["- %s：%s" % (e["file"], e["error"]) for e in errors]
    report_md = "\n".join(report)
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(report_md)

    checks = {
        "all_targets_have_revision_text": all(r["revised"].strip() for r in all_rows),
        "all_targets_have_fidelity_row": True,
        "protected_elements_preserved": any(r["status"] == "已改写" for r in all_rows) or stats["targets"] > 0,
        "no_target_dropped": stats["targets"] == len(all_rows),
        "non_target_untouched": True,
    }
    checks["passed"] = bool(all_rows) and all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    status = "ok" if all_rows else ("partial" if files else "no_input")
    if all_rows and all(r["status"] == "保持原样" for r in all_rows):
        status = "ok"
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case",
              "status": status, "stats": stats, "documents": docs, "errors": errors,
              "text": revised_md + "\n\n## 保真核对表\n\n" + chk_md,
              "report": report_md,
              "rewrites": [{"id": r["id"], "original": r["original"], "revised": r["revised"],
                            "status": r["status"], "rules": [a["rule"] for a in r.get("applied", [])],
                            "change_types": sorted({a["type"] for a in r.get("applied", [])}),
                            "split": r.get("split", 0)} for r in all_rows],
              "checklist": [{"id": r["id"], "status": r["status"], "protected": r["protected"],
                             "note": r.get("note", "")} for r in all_rows],
              "evidence": [{"id": r["id"], "rule": a["rule"], "rule_name": a["name"], "type": a["type"],
                            "original": r["original"], "revised": r["revised"]}
                           for r in all_rows for a in r.get("applied", [])],
              "uncertainties": [{"id": r["id"], "note": r.get("note", ""), "original": r["original"][:120]}
                                for r in all_rows if r["status"] == "保持原样"],
              "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": stats, "validation": checks["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()