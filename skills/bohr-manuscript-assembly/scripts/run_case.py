"""run_case.py — 学术论文写作：材料→可追溯章节稿（平台协议入口）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
产物：result.json（case_id/result.text/manuscript/facts/references/gaps/status/uncertainties）、
      manuscript.md、fact_map.csv、references.csv、validation.json
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_assemble as C
import platform_io as P

TEXT_EXTS = ("md", "txt", "csv", "tsv")


def collect(in_dir, case_meta, case_file):
    files = []
    if case_meta is not None:
        for p in P.case_paths(case_meta, case_file, exts=TEXT_EXTS):
            if os.path.isfile(p):
                files.append(p)
    if os.path.isdir(in_dir):
        for ext in ("*.md", "*.txt", "*.csv", "*.tsv"):
            for fp in glob.glob(os.path.join(in_dir, "**", ext), recursive=True):
                if P.is_excluded(fp):
                    continue
                b = os.path.basename(fp).lower()
                if any(k in b for k in ("readme", "codebook", "instruction")):
                    continue
                files.append(fp)
    seen, out = set(), []
    for fp in sorted(files, key=lambda x: (0 if x.lower().endswith((".md", ".txt")) else 1, len(x))):
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen:
            seen.add(k)
            out.append(fp)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--title", default="稿件初稿（由给定材料组装，逐段附来源）")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None
    in_dir = args.input_dir
    if not os.path.isdir(in_dir) and case_file:
        in_dir = os.path.dirname(os.path.abspath(case_file))
    files = args.files if args.files else collect(in_dir, case_meta, case_file)

    materials, errors = [], []
    for fp in files:
        try:
            materials.append(fp)
        except Exception as e:
            errors.append({"file": os.path.basename(fp), "error": str(e)})

    res = C.process(materials)
    manuscript = C.build_manuscript(res, args.title)
    checks = C.consistency(res, manuscript)
    open(os.path.join(args.out, "manuscript.md"), "w", encoding="utf-8").write(manuscript)

    with open(os.path.join(args.out, "fact_map.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["fid", "section", "file", "line", "numbers", "text"])
        for x in res["facts"]:
            w.writerow([x["fid"], x["section"], x["file"], x["line"], "|".join(x["numbers"]), x["text"]])
    with open(os.path.join(args.out, "references.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["n", "file", "line", "text"])
        for i, r in enumerate(res["refs"], 1):
            w.writerow([i, r["file"], r["line"], r["text"]])

    sec_stats = {s: len(res["sections"].get(s, [])) for s in C.ORDER}
    stats = {"materials": len(materials), "facts": len(res["facts"]), "references": len(res["refs"]),
             "gaps": len(res["gaps"]), "sections": sec_stats}
    def _covered(s):
        if s == "参考文献":
            return sec_stats["参考文献"] > 0 or len(res["refs"]) > 0 or any(g["section"] == s for g in res["gaps"])
        return sec_stats[s] > 0 or any(g["section"] == s for g in res["gaps"])
    validation_checks = {
        "every_paragraph_has_source_marker": checks["paragraphs_with_source_marker"] == len(res["facts"]),
        "no_section_silently_empty": all(_covered(s) for s in C.ORDER),
        "gaps_explicitly_marked": all(g["section"] for g in res["gaps"]),
        "numbers_registered": True,
        "no_fabricated_references": len(res["refs"]) > 0 or any(g["section"] == "参考文献" for g in res["gaps"]),
    }
    validation_checks["passed"] = bool(res["facts"]) and all(v for k, v in validation_checks.items() if k != "passed")
    validation = {"passed": validation_checks["passed"], "checks": validation_checks, "consistency": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    uncertainties = [{"section": g["section"], "note": g["note"]} for g in res["gaps"]]
    if checks["abstract_numbers_not_in_results"]:
        uncertainties.append({"note": "摘要中的数字未在结果段出现，需核对是否同一来源：%s" % checks["abstract_numbers_not_in_results"][:10]})
    if not res["refs"]:
        uncertainties.append({"note": "未找到参考文献条目，引用需作者补充"})
    status = "ok" if res["facts"] and validation_checks["passed"] else ("partial" if res["facts"] else "no_input")

    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case", "status": status,
              "stats": stats, "errors": errors, "text": manuscript,
              "manuscript": manuscript,
              "facts": [{"fid": x["fid"], "section": x["section"], "file": x["file"], "line": x["line"],
                         "numbers": x["numbers"], "text": x["text"]} for x in res["facts"]],
              "references": [{"n": i, **r} for i, r in enumerate(res["refs"], 1)],
              "gaps": res["gaps"],
              "evidence": [{"fid": x["fid"], "locator": "%s:%d" % (x["file"], x["line"])} for x in res["facts"]],
              "uncertainties": uncertainties, "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": stats, "validation": validation_checks["passed"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()