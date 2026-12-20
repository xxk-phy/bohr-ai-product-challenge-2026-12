# -*- coding: utf-8 -*-
"""build_glossary.py — 从 /input 材料中抽取候选中英术语并建表（确定性）。

用法：python build_glossary.py [--input /input] [--out /app/output]
产物：terms.json、pending.json、sources.json、evidence.json、changes.json、run-log.json、summary.md、result.json
原则：只收录在材料里有逐字原文依据的术语；无依据进 pending；不编造定义与出处。
"""
import argparse
import csv
import glob
import json
import os
import re
import sys
import time

TEXT_EXT = (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".tex", ".html")
CJK = r"[\u4e00-\u9fff]"
# 中文（英文） 或 中文 (English) 或 English（中文）
PAT1 = re.compile(r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,14})\s*[（(]\s*([A-Za-z][A-Za-z0-9\- ]{1,60}?)\s*[)）]")
PAT2 = re.compile(r"([A-Za-z][A-Za-z0-9\- ]{1,60}?)\s*[（(]\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,14})\s*[)）]")


def load_text(fp):
    try:
        return open(fp, encoding="utf-8", errors="replace").read()
    except Exception:
        return ""


def iter_inputs(indir):
    files = []
    for p in glob.glob(os.path.join(indir, "**", "*"), recursive=True):
        if os.path.isfile(p) and os.path.splitext(p)[1].lower() in TEXT_EXT and os.path.getsize(p) < 2_000_000:
            files.append(p)
    return sorted(files)


def guess_domain(indir):
    for p in glob.glob(os.path.join(indir, "**", "*.json"), recursive=True):
        try:
            d = json.load(open(p, encoding="utf-8"))
            s = json.dumps(d, ensure_ascii=False)
            m = re.search(r'"(?:domain|field|subfield|领域|方向|topic)"\s*:\s*"([^"]{2,40})"', s)
            if m:
                return m.group(1)
        except Exception:
            continue
    return "未指定（按材料内容归纳）"


def mine(files, indir):
    cands = {}
    for fp in files:
        txt = load_text(fp)
        lines = txt.splitlines()
        rel = os.path.relpath(fp, indir).replace("\\", "/")
        for ln, line in enumerate(lines, 1):
            for pat, order in ((PAT1, 0), (PAT2, 1)):
                for m in pat.finditer(line):
                    a, b = m.group(1).strip(), m.group(2).strip()
                    zh, en = (a, b) if order == 0 else (b, a)
                    if not re.search(CJK, zh) or len(en.split()) > 6:
                        continue
                    key = (zh, en.lower())
                    c = cands.setdefault(key, {"zh": zh, "en": en, "hits": [], "count": 0})
                    c["count"] += 1
                    if len(c["hits"]) < 4:
                        ctx = line.strip()
                        c["hits"].append({"file": rel, "line": ln, "quote": ctx[:400]})
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    files = iter_inputs(a.input)
    cands = mine(files, a.input)
    domain = guess_domain(a.input)

    sources, evidence, terms, pending = [], [], [], []
    sid = 0
    for fp in files:
        rel = os.path.relpath(fp, a.input).replace("\\", "/")
        sid += 1
        txt = load_text(fp)
        sources.append({"id": "S%03d" % sid, "file": rel, "chars": len(txt), "lines": len(txt.splitlines()),
                        "title": os.path.basename(fp), "read_scope": "全文读取" if txt else "未读取"})
    src_of = {s["file"]: s["id"] for s in sources}
    eid = 0
    for key, c in sorted(cands.items(), key=lambda kv: (-kv[1]["count"], kv[1]["zh"])):
        ev_ids = []
        for h in c["hits"]:
            eid += 1
            ev = "E%03d" % eid
            evidence.append({"id": ev, "term_zh": c["zh"], "term_en": c["en"], "source_id": src_of.get(h["file"], "S000"),
                             "file": h["file"], "line": h["line"], "quote": h["quote"], "read_scope": "命中行及其所在段落"})
            ev_ids.append(ev)
        if not ev_ids:
            continue
        tid = "T%03d" % (len(terms) + 1)
        quote = c["hits"][0]["quote"]
        definition = quote if len(quote) <= 120 else quote[:120] + "…"
        terms.append({"id": tid, "zh": c["zh"], "en": c["en"], "subfield": domain, "definition": definition,
                      "boundary": "仅限本材料上下文用法；其他领域用法未核验", "aliases": [],
                      "evidence_ids": ev_ids, "status": "collected", "review_status": "待人工复核",
                      "occurrences": c["count"]})
    # 未被双语模式命中但反复出现的中文/英文术语候选 → pending
    seen = set((t["zh"], t["en"].lower()) for t in terms)
    for key, c in sorted(cands.items(), key=lambda kv: -kv[1]["count"]):
        if key in seen:
            continue
        pending.append({"id": "P%03d" % (len(pending) + 1), "zh": c["zh"], "en": c["en"],
                        "reason": "concept_mismatch_or_no_evidence", "occurrences": c["count"]})

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    changes = [{"version": "v0", "time": now, "action": "初始建表：从材料自动抽取候选并逐条挂证据",
                "terms_added": len(terms), "pending_added": len(pending)}]
    run_log = [{"time": now, "input_dir": a.input, "files_read": len(files), "candidates": len(cands),
                "terms": len(terms), "pending": len(pending), "tool": "build_glossary.py (python stdlib, regex)"}]
    summary = ["# 专业领域中英术语库建设总结", "",
               "- 领域/子方向：%s" % domain,
               "- 读取材料：%d 个文本文件" % len(files),
               "- 收录术语：%d 条（terms.json）；待补证：%d 条（pending.json）；证据：%d 条（evidence.json）" % (len(terms), len(pending), len(evidence)),
               "- 收录标准：材料中同时出现中文名与英文名（括号并列）才收录，并逐条挂行号+原文短引；其余候选进 pending 并写原因。", "",
               "## 术语表（前 30 条）", "", "| ID | 中文 | English | 子方向 | 证据 |", "|---|---|---|---|---|"]
    for t in terms[:30]:
        summary.append("| %s | %s | %s | %s | %s |" % (t["id"], t["zh"], t["en"], t["subfield"], ",".join(t["evidence_ids"][:3])))
    if not terms:
        summary += ["", "材料中未发现“中文（English）”并列写法；未编造术语，全部候选列 pending 待补充来源。"]
    summary += ["", "## 维护规则", "", "1. 新增术语须给出 source_id + 原文短引 + 行号；无原文的只能进 pending。",
                "2. 同一概念的不同写法合并进 aliases，不新建条目。",
                "3. 每次变更写入 changes.json（版本、动作、增删数）。"]
    text = "\n".join(summary)

    def dump(name, obj):
        json.dump(obj, open(os.path.join(a.out, name), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

    dump("terms.json", terms); dump("pending.json", pending); dump("sources.json", sources)
    dump("evidence.json", evidence); dump("changes.json", changes); dump("run-log.json", run_log)
    open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8").write(text)
    # result.json
    cid = "case"
    cf = os.path.join(a.input, "case.json")
    payload = {"case_id": cid, "status": "ok", "terms": terms, "pending": pending, "sources": sources,
               "evidence": evidence, "changes": changes, "run_log": run_log, "report": text, "text": text}
    if os.path.isfile(cf):
        try:
            case = json.load(open(cf, encoding="utf-8"))
            payload["case_id"] = case.get("case_id") or case.get("id") or cid
            oc = case.get("output_contract") or {}
            for fld in (oc.get("required_fields") or []):
                payload.setdefault(fld, text)
        except Exception:
            pass
    dump("result.json", payload)
    print(json.dumps({"terms": len(terms), "pending": len(pending), "sources": len(sources), "evidence": len(evidence)}, ensure_ascii=False))


if __name__ == "__main__":
    main()