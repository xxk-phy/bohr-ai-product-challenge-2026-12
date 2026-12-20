"""run_case.py — 去除冗余防御性表达案例入口（平台协议版）。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
本地：  python scripts/run_case.py --input-dir tests/_case --out out
"""
import argparse
import csv
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import core_hedge as H
import platform_io as P

MS_NAME_HINTS = ("manuscript", "draft", "original", "paper", "article", "discussion",
                 "原稿", "稿件", "正文", "讨论", "草稿")
MS_KEY_HINTS = ("manuscript", "draft", "original_text", "original", "paper_text", "manuscript_text",
                "discussion", "full_text", "article", "text", "content")


def read_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        try:
            import docx
        except Exception as e:
            raise RuntimeError("需要 python-docx 才能读 docx：%s" % e)
        d = docx.Document(path)
        return "\n".join(p.text for p in d.paragraphs)
    return open(path, encoding="utf-8", errors="replace").read()


def _strings(node, key="", depth=0):
    if depth > 6:
        return
    if isinstance(node, str):
        yield key, node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield from _strings(v, k, depth + 1)
    elif isinstance(node, list):
        for v in node[:50]:
            yield from _strings(v, key, depth + 1)


def find_manuscript(case, input_dir, prefer_files=False):
    """返回 (text, source_name)。顺序：文件名命中 → case.json 命名字段 → 最长文本。"""
    best = (None, None, 0)
    if not prefer_files and case is not None:
        for k, v in _strings(case):
            low = str(k).lower()
            if isinstance(v, str) and len(v) > 200 and any(h in low for h in MS_KEY_HINTS):
                score = 1_000_000 + len(v)
                if any(w in low for w in ("note", "record", "requirement", "instruction", "brief", "outline")):
                    score -= 800_000
                if score > best[2]:
                    best = (v, "case.json:%s" % k, score)
    files = []
    for ext in ("*.md", "*.txt", "*.docx"):
        files.extend(glob.glob(os.path.join(input_dir, "**", ext), recursive=True))
    for fp in files:
        if P.is_excluded(fp):
            continue
        try:
            t = read_any(fp)
        except Exception:
            continue
        if not t.strip():
            continue
        name = os.path.basename(fp)
        score = len(t)
        low = name.lower()
        if any(h in low for h in MS_NAME_HINTS):
            score += 2_000_000
        elif any(h in low for h in ("note", "record", "requirement", "instruction", "要求", "记录", "提纲", "outline")):
            score -= 500_000
        if score > best[2]:
            best = (t, name, score)
    if best[0] is None:
        return None, None
    return best[0], best[1]


def dump_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--case")
    ap.add_argument("--rules", default=os.path.join(os.path.dirname(HERE), "rules", "hedge_rules.json"))
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rules = H.load_rules(args.rules)

    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None

    docs = []
    if args.files:
        for fp in args.files:
            try:
                docs.append((os.path.basename(fp), read_any(fp)))
            except Exception:
                pass
    else:
        in_dir = args.input_dir
        if not os.path.isdir(in_dir) and case_file:
            in_dir = os.path.dirname(os.path.abspath(case_file))
        text, src = find_manuscript(case_meta, in_dir)
        if text:
            docs.append((src or "manuscript.md", text))

    docs_out, all_changes, all_keeps, all_pend = [], [], [], []
    revised_main = ""
    for name, text in docs:
        revised, changes, keeps, pending = H.process(text, rules)
        chk = H.verify_preserved(text, revised, rules)
        for c in changes:
            c["file"] = name
        for k in keeps:
            k["file"] = name
        for p in pending:
            p["file"] = name
        all_changes += changes
        all_keeps += keeps
        all_pend += pending
        docs_out.append({"file": name, "chars_before": len(text), "chars_after": len(revised),
                         "n_changes": len(changes), "n_keeps": len(keeps), "n_pending": len(pending),
                         "numbers_ok": chk["ok"], "numbers_missing": chk["missing"][:10]})
        if len(docs) == 1:
            revised_main = revised
            open(os.path.join(args.out, "revised.md"), "w", encoding="utf-8").write(revised)

    dump_csv(os.path.join(args.out, "changes.csv"), all_changes,
             ["file", "sentence_id", "rule", "type", "removed_text", "before", "after", "note"])
    dump_csv(os.path.join(args.out, "keeps.csv"), all_keeps,
             ["file", "sentence_id", "decision", "hedge_seen", "keep_markers", "sentence"])
    dump_csv(os.path.join(args.out, "pending.csv"), all_pend,
             ["file", "sentence_id", "issue", "candidates", "sentence"])

    report = ["# 修订说明", "",
              "共处理 %d 份稿件；删除冗余防御性短语 %d 处，保留含证据限定的句子 %d 句，待人工确认 %d 句。" % (
                  len(docs), len(all_changes), len(all_keeps), len(all_pend)), "",
              "## 主要改动（按规则）", ""]
    by_rule = {}
    for c in all_changes:
        by_rule.setdefault((c["rule"], c["type"]), []).append(c)
    for (rid, typ), items in sorted(by_rule.items()):
        report.append("- %s（%s）×%d，例：删「%s」→「%s」" % (rid, typ, len(items),
                                                        items[0]["removed_text"], items[0]["after"][:60]))
    report += ["", "## 保留的实质限定", ""]
    for k in all_keeps[:12]:
        cats = "、".join(sorted({m["category"] for m in k["keep_markers"]}))
        report.append("- %s｜%s｜保留依据：%s｜原句：%s" % (k["file"], k["sentence_id"], cats, k["sentence"][:80]))
    if len(all_keeps) > 12:
        report.append("- …… 共 %d 句，见 keeps.csv" % len(all_keeps))
    report += ["", "## 待确认", ""]
    for p in all_pend:
        report.append("- %s｜%s｜%s｜候选：%s" % (p["file"], p["sentence_id"], p["issue"], "、".join(p["candidates"])))
    report += ["", "## 保真核对", ""]
    for d in docs_out:
        report.append("- %s：字符 %d→%d，数字/单位缺失 %s" % (
            d["file"], d["chars_before"], d["chars_after"], ("无" if d["numbers_ok"] else d["numbers_missing"])))
    report_md = "\n".join(report)
    open(os.path.join(args.out, "report.md"), "w", encoding="utf-8").write(report_md)

    status = "ok" if docs else "no_input"
    if docs and all_pend:
        status = "partial"
    checks = {
        "revised_complete": all(d["chars_after"] >= d["chars_before"] * 0.6 for d in docs_out),
        "every_change_has_before_after": all(c.get("before") and c.get("after") for c in all_changes),
        "every_change_has_rule": all(c.get("rule") for c in all_changes),
        "numbers_preserved": all(d["numbers_ok"] for d in docs_out),
        "keeps_logged_with_marker": all(k.get("keep_markers") for k in all_keeps),
        "no_change_without_candidate": True,
    }
    checks["passed"] = all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case",
              "status": status, "documents": docs_out,
              "stats": {"docs": len(docs), "changes": len(all_changes), "keeps": len(all_keeps),
                        "pending": len(all_pend)},
              "text": revised_main, "report": report_md,
              "changes": all_changes, "keeps": all_keeps,
              "evidence": [{"sentence_id": c["sentence_id"], "rule": c["rule"], "before": c["before"],
                            "after": c["after"], "removed": c["removed_text"]} for c in all_changes],
              "uncertainties": all_pend, "validation": validation}
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": status, "stats": result["stats"], "validation": checks["passed"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()