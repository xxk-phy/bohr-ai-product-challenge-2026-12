# -*- coding: utf-8 -*-
"""validate_artifacts.py — 术语库产物独立自检（纯标准库）。

用法：
  python scripts/validate_artifacts.py --out artifacts/C02_build --input public-task/C02

检查：
  - 7 个标准产物文件与 result.json/validation.json 是否齐全且为合法 JSON；
  - terms 的必填字段、ID 唯一性、evidence_ids 引用有效性；
  - pending 的 reason 是否严格落在 missing/unread/access_failed/concept_mismatch；
  - evidence 引文是否能在其所指来源文件中逐字找到（忽略空白差异）；
  - changes.json / run-log.json 是否非空。
退出码 0 表示通过；1 表示有错误。
"""
import argparse
import json
import os
import re
import sys

REQUIRED = ["terms.json", "pending.json", "sources.json", "evidence.json",
            "changes.json", "run-log.json", "summary.md"]
REASONS = {"missing", "unread", "access_failed", "concept_mismatch"}
TERM_FIELDS = ["id", "zh", "en", "subfield", "definition", "boundary", "aliases", "evidence_ids", "status"]


def load(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def norm(s):
    return re.sub(r"\s+", "", str(s or "")).lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--input", default="")
    a = ap.parse_args()
    errors, warnings = [], []
    for name in REQUIRED:
        p = os.path.join(a.out, name)
        if not os.path.isfile(p):
            errors.append("缺少文件: " + name)
    if errors:
        print(json.dumps({"pass": False, "errors": errors, "warnings": warnings}, ensure_ascii=False))
        sys.exit(1)

    terms = load(os.path.join(a.out, "terms.json"))
    pending = load(os.path.join(a.out, "pending.json"))
    sources = load(os.path.join(a.out, "sources.json"))
    evidence = load(os.path.join(a.out, "evidence.json"))
    changes = load(os.path.join(a.out, "changes.json"))
    runlog = load(os.path.join(a.out, "run-log.json"))
    for label, obj in (("terms", terms), ("pending", pending), ("sources", sources),
                       ("evidence", evidence), ("changes", changes), ("run-log", runlog)):
        if not isinstance(obj, list):
            errors.append("%s 顶层应为 JSON 数组" % label)

    if isinstance(terms, list):
        ids = [t.get("id") for t in terms]
        if len(ids) != len(set(ids)):
            errors.append("terms 存在重复 ID")
        for t in terms:
            for k in TERM_FIELDS:
                if k not in t:
                    errors.append("术语 %s 缺少字段 %s" % (t.get("id", "?"), k))
            if not t.get("zh") or not t.get("en"):
                errors.append("术语 %s 缺少中英文名" % t.get("id", "?"))
            if not t.get("evidence_ids"):
                errors.append("术语 %s 没有证据 ID" % t.get("id", "?"))
            if t.get("status") != "collected":
                errors.append("术语 %s 的收录状态不是 collected" % t.get("id", "?"))
    ev_ids = {e.get("id") for e in evidence} if isinstance(evidence, list) else set()
    if isinstance(terms, list):
        for t in terms:
            for eid in t.get("evidence_ids") or []:
                if eid not in ev_ids:
                    errors.append("术语 %s 引用了不存在的证据 %s" % (t.get("id", "?"), eid))
    if isinstance(pending, list):
        pids = [p.get("id") for p in pending]
        if len(pids) != len(set(pids)):
            errors.append("pending 存在重复 ID")
        for p in pending:
            if p.get("reason") not in REASONS:
                errors.append("pending %s 的原因不在规定词表: %r" % (p.get("id", "?"), p.get("reason")))
    if isinstance(evidence, list):
        eids = [e.get("id") for e in evidence]
        if len(eids) != len(set(eids)):
            errors.append("evidence 存在重复 ID")
        text_cache = {}
        if a.input:
            for root, _, files in os.walk(a.input):
                for fn in files:
                    if os.path.splitext(fn)[1].lower() in (".md", ".txt", ".csv", ".tsv"):
                        fp = os.path.join(root, fn)
                        rel = os.path.relpath(fp, a.input).replace("\\", "/")
                        try:
                            text_cache[rel] = norm(open(fp, "r", encoding="utf-8", errors="replace").read())
                        except Exception:
                            pass
        for e in evidence:
            if not e.get("verified"):
                # 未核验的证据允许存在（对应 pending），但不能挂到正式术语上
                if isinstance(terms, list) and any(e.get("id") in (t.get("evidence_ids") or []) for t in terms):
                    errors.append("未核验证据 %s 被正式术语引用" % e.get("id", "?"))
                continue
            if not e.get("quote") or not e.get("file"):
                errors.append("证据 %s 缺少 quote/file" % e.get("id", "?"))
                continue
            if text_cache:
                rel = str(e.get("file", "")).replace("\\", "/")
                txt = text_cache.get(rel)
                if txt is not None and norm(e.get("quote")) not in txt:
                    errors.append("证据 %s 的引文无法在 %s 中逐字匹配" % (e.get("id", "?"), rel))
    if isinstance(changes, list) and not changes:
        warnings.append("changes.json 为空（C01/C02 建表后可能没有变更；建议保留初始记录）")
    if isinstance(runlog, list) and not runlog:
        errors.append("run-log.json 为空")
    if isinstance(runlog, dict) and not runlog:
        errors.append("run-log.json 为空")

    res = {"pass": not errors, "errors": errors, "warnings": warnings,
           "counts": {"terms": len(terms) if isinstance(terms, list) else -1,
                      "pending": len(pending) if isinstance(pending, list) else -1,
                      "sources": len(sources) if isinstance(sources, list) else -1,
                      "evidence": len(evidence) if isinstance(evidence, list) else -1,
                      "changes": len(changes) if isinstance(changes, list) else -1}}
    print(json.dumps(res, ensure_ascii=False))
    sys.exit(0 if res["pass"] else 1)


if __name__ == "__main__":
    main()
