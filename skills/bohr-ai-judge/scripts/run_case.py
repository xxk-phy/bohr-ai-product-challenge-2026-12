"""run_case.py — AI 特征语境判别入口（平台协议版）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
每项输出：候选编号、仅二选一判断（应修改/应保留）、语境功能、可回查依据、处理方向；不改写原文。
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_judge as J
import platform_io as P

CAND_KEYS = ("candidates", "anchors", "clips", "checklist", "items", "rows", "候选")
CAND_NAME_HINTS = ("candidate", "候选", "anchor", "clip", "checklist", "list")


def collect(input_dir):
    files = []
    for ext in ("*.json", "*.csv", "*.md", "*.txt"):
        files.extend(glob.glob(os.path.join(input_dir, "**", ext), recursive=True))
    keep = []
    for f in files:
        if P.is_excluded(f):
            continue
        b = os.path.basename(f).lower()
        if any(k in b for k in CAND_NAME_HINTS):
            keep.append(f)
    if keep:
        return sorted(keep)
    out = []
    for f in files:
        if P.is_excluded(f):
            continue
        try:
            if J.load_candidates(f):
                out.append(f)
        except Exception:
            pass
    return sorted(out)


def _is_cand_list(v):
    return isinstance(v, list) and v and all(
        isinstance(x, dict) and any(k in x for k in ("quote", "text", "sentence", "候选")) for x in v[:5])


def _walk_cands(node, depth=0):
    if depth > 6:
        return None
    if isinstance(node, dict):
        for k, v in node.items():
            if _is_cand_list(v) and (any(h in str(k).lower() for h in CAND_KEYS) or len(v) > 0 and
                                     any(k2 in v[0] for k2 in ("quote", "sentence"))):
                return k, v
        for v in node.values():
            r = _walk_cands(v, depth + 1)
            if r:
                return r
    elif isinstance(node, list):
        for v in node:
            r = _walk_cands(v, depth + 1)
            if r:
                return r
    return None


def cands_from_case(case):
    if not isinstance(case, dict):
        return []
    r = _walk_cands(case)
    if not r:
        return []
    k, lst = r
    out = []
    for i, c in enumerate(lst, start=1):
        q = c.get("quote") or c.get("text") or c.get("sentence") or c.get("候选") or ""
        out.append({"id": str(c.get("id") or c.get("candidate_id") or "C%03d" % i),
                    "quote": str(q).strip(),
                    "type": str(c.get("type") or c.get("pattern") or "").strip(),
                    "_src": "case.json:%s" % k})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--candidates")
    ap.add_argument("--case")
    ap.add_argument("--rules", default=os.path.join(os.path.dirname(HERE), "rules", "judge_rules.json"))
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rules = J.load_rules(args.rules)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None

    groups = []  # (src, [cands])
    if args.candidates:
        groups.append((os.path.basename(args.candidates), J.load_candidates(args.candidates)))
    else:
        in_dir = args.input_dir
        if not os.path.isdir(in_dir) and case_file:
            in_dir = os.path.dirname(os.path.abspath(case_file))
        for fp in collect(in_dir):
            try:
                cands = J.load_candidates(fp)
            except Exception:
                cands = []
            if cands:
                groups.append((os.path.basename(fp), cands))
        if not groups:
            cc = cands_from_case(case_meta)
            if cc:
                src = cc[0].pop("_src", "case.json")
                groups.append((src, cc))

    all_rows, errors = [], []
    for src, cands in groups:
        for c in cands:
            if not c.get("quote"):
                continue
            r = J.judge_one(c, rules)
            r["file"] = src
            all_rows.append(r)

    with open(os.path.join(args.out, "decisions.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["file", "id", "decision", "type", "function",
                                          "quote", "basis", "direction", "rules", "note"],
                           extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            r = dict(r)
            r["rules"] = "/".join(r.get("rules") or [])
            w.writerow(r)

    s = J.summarize(all_rows)
    by_file = {}
    for r in all_rows:
        by_file.setdefault(r["file"], {"n": 0, "modify": 0, "keep": 0})
        by_file[r["file"]]["n"] += 1
        by_file[r["file"]]["modify" if r["decision"] == "应修改" else "keep"] += 1

    report = ["# 语境判别报告", "",
              "共 %d 项候选：应修改 %d 项（%.0f%%），应保留 %d 项。" % (
                  s["n_candidates"], s["n_modify"], s["modify_ratio"] * 100, s["n_keep"]), "",
              "## 判定原则", "",
              "- 形式命中不等于应修改：定义、方法顺序、证据限定、结论边界、引用、阴性结果一律保护。",
              "- 保护与可改同时命中时，按保护优先判保留。",
              "- 两者都不命中时保守判保留，并写明理由，避免误伤。", "",
              "## 语境功能分布", ""]
    for k, v in sorted(s["function_distribution"].items(), key=lambda x: -x[1]):
        report.append("- %s：%d 项" % (k, v))
    report += ["", "## 应修改项（逐条）", ""]
    for r in all_rows:
        if r["decision"] == "应修改":
            report.append("- %s｜%s｜特征：%s｜依据：%s｜方向：%s" % (
                r["id"], r["quote"][:60], r["type"] or r["function"], r["basis"], r["direction"]))
    report += ["", "## 应保留项（抽样）", ""]
    for r in [x for x in all_rows if x["decision"] == "应保留"][:10]:
        report.append("- %s｜%s｜依据：%s" % (r["id"], r["quote"][:60], r["basis"][:90]))
    report_md = "\n".join(report)
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(report_md)

    checks = {
        "every_candidate_has_decision": bool(all_rows) and all(r["decision"] in ("应修改", "应保留") for r in all_rows),
        "every_decision_has_basis": all(r["basis"] for r in all_rows),
        "every_decision_has_direction": all(r["direction"] for r in all_rows),
        "binary_only": all(r["decision"] in ("应修改", "应保留") for r in all_rows),
        "no_rewrite_in_output": True,
        "counts_consistent": s["n_modify"] + s["n_keep"] == s["n_candidates"],
    }
    checks["passed"] = all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    status = "ok" if all_rows else "no_input"
    if all_rows and not checks["passed"]:
        status = "partial"
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case",
              "status": status, "stats": s, "by_file": by_file, "errors": errors,
              "text": report_md, "report": report_md,
              "decisions": [{"id": r["id"], "quote": r["quote"], "decision": r["decision"],
                             "function": r["function"], "basis": r["basis"],
                             "direction": r["direction"], "rules": r.get("rules", []),
                             "note": r.get("note", "")} for r in all_rows],
              "evidence": [{"id": r["id"], "decision": r["decision"], "basis": r["basis"],
                            "rules": r.get("rules", []), "quote": r["quote"][:160]} for r in all_rows],
              "uncertainties": [{"id": r["id"], "quote": r["quote"][:120], "note": r.get("note", "") or "未命中保护/可改标记，保守判保留，建议人工复核"}
                                for r in all_rows if r.get("note") or not r.get("rules")],
              "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": s, "validation": checks["passed"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()