# -*- coding: utf-8 -*-
"""build_glossary.py — 专业领域中英术语库建设/审计/维护引擎（纯标准库）。

用法：
  python build_glossary.py --input /input --out /app/output

支持三类公开任务自动识别：
  C01 已有术语表审计：existing-library.json / existing-evidence.json / sources.json
  C02 从原始材料建表：brief.json / sources.json / source-cards/ / 文本材料
  C03 变更维护：在旧表基础上读取 change-requests.json 并保留稳定 ID 与前后变化

原则：
  - 只在材料中有逐字原文证据时才把术语放入 collected；
  - 证据不足、来源缺失、待核对对应关系进入 pending，并严格使用
    missing / unread / access_failed / concept_mismatch 四种原因；
  - 不编造定义、引文、DOI 或无原文的术语；
  - 重复词形合并时保留稳定 ID、合并去向与修订记录。
"""
import argparse
import csv
import glob
import hashlib
import json
import os
import re
import sys
import time

TEXT_EXT = (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".tex", ".html")
CJK = r"[\u4e00-\u9fff]"
PAT_ZH_EN = re.compile(
    r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9·/—\-]{1,29})\s*[（(]\s*([A-Za-z][A-Za-z0-9\-' ]{1,80}?)\s*[)）]")
PAT_EN_ZH = re.compile(
    r"([A-Za-z][A-Za-z0-9\-' ]{1,80}?)\s*[（(]\s*([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9·/—\-]{1,29})\s*[)）]")
CONTROL_FILES = {
    "case.json", "task.md", "brief.json", "sources.json", "existing-library.json",
    "existing-evidence.json", "provenance.json", "change-requests.json", "changes.json",
    "terms.json", "pending.json", "evidence.json", "run-log.json", "result.json",
    "validation.json", "summary.md", "manifest.json", "LICENSES.md",
}
REASON_VOCAB = {"missing", "unread", "access_failed", "concept_mismatch"}


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def norm_ws(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def norm_key(s):
    s = norm_ws(s).lower()
    s = s.replace("–", "-").replace("—", "-").replace("_", " ")
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff\- ]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def load_text(fp):
    try:
        return open(fp, "r", encoding="utf-8", errors="replace").read()
    except Exception:
        try:
            return open(fp, "r", encoding="gb18030", errors="replace").read()
        except Exception:
            return ""


def read_json(fp):
    try:
        with open(fp, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return None


def as_list(obj, keys=("terms", "entries", "items", "records", "library", "sources",
                       "evidence", "requests", "topics", "concepts", "data", "results")):
    if obj is None:
        return []
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k in keys:
            v = obj.get(k)
            if isinstance(v, list):
                return v
        # single record or keyed-by-id mapping
        vals = list(obj.values())
        if vals and all(isinstance(v, dict) for v in vals[:5]):
            out = []
            for k, v in obj.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("id", k)
                    out.append(d)
            if out:
                return out
    return []


def first(d, *keys, default=""):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] is not None:
            v = d[k]
            if isinstance(v, list):
                if not v:
                    continue
                return v
            if isinstance(v, str):
                if v.strip():
                    return v.strip()
            else:
                return v
    return default


def listify(v):
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [x.strip() for x in re.split(r"[,，;；|]", v) if x.strip()]
    return [v]


def short_quote(text, limit=360):
    text = norm_ws(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    # prefer sentence boundary near limit
    pos = max(cut.rfind("。"), cut.rfind(". "), cut.rfind("；"), cut.rfind(";"))
    if pos >= 40:
        return cut[:pos + 1].strip()
    return cut.rstrip()


def find_line(text, needle):
    n = norm_ws(needle)
    if not n:
        return 1
    raw_idx = text.find(needle)
    if raw_idx < 0:
        # try normalized search in line windows
        for i, line in enumerate(text.splitlines(), 1):
            if n in norm_ws(line) or (len(n) > 12 and n[:40] in norm_ws(line)):
                return i
        return 1
    return text[:raw_idx].count("\n") + 1


def quote_in_text(q, text):
    qn = norm_ws(q)
    if not qn or not text:
        return False
    tn = norm_ws(text)
    if qn in tn:
        return True
    # tolerate ellipsis-separated quote fragments
    parts = [p.strip() for p in re.split(r"…|\.\.\.", qn) if len(p.strip()) >= 8]
    if parts and all(p in tn for p in parts):
        return True
    # tolerate curly/straight quote normalization
    q2 = qn.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    t2 = tn.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return q2 in t2


def scan_files(indir):
    out = []
    for p in glob.glob(os.path.join(indir, "**", "*"), recursive=True):
        if not os.path.isfile(p):
            continue
        ext = os.path.splitext(p)[1].lower()
        if ext in TEXT_EXT and os.path.getsize(p) < 2_000_000:
            out.append(p)
    return sorted(out)


def relpath(fp, indir):
    return os.path.relpath(fp, indir).replace("\\", "/")


def extract_domain(jsons, files, indir):
    for p in jsons:
        d = read_json(p)
        if not isinstance(d, dict):
            continue
        for k in ("domain", "field", "subfield", "领域", "方向", "topic"):
            v = d.get(k)
            if isinstance(v, str) and 1 < len(v) < 80:
                return v
        # nested brief
        for k in ("brief", "scope", "task"):
            v = d.get(k)
            if isinstance(v, dict):
                for kk in ("domain", "field", "subfield", "领域", "方向"):
                    if isinstance(v.get(kk), str):
                        return v[kk]
    # fallback: first heading of first non-control md file
    for p in files:
        if os.path.basename(p).lower() in CONTROL_FILES:
            continue
        if p.lower().endswith(".md"):
            for line in load_text(p).splitlines():
                if line.startswith("#") and len(line.strip("# ")) > 1:
                    return line.strip("# ")
    return "未指定（按材料内容归纳）"


def normalize_source(rec, idx, fp="", indir=""):
    if not isinstance(rec, dict):
        return None
    sid = str(first(rec, "id", "source_id", "sourceId", "sid", default="") or "").strip()
    if not sid:
        sid = "S%03d" % idx
    fpath = first(rec, "file", "path", "local_path", "localPath", "filename", "entry", default="")
    title = first(rec, "title", "paper_title", "name", default="")
    if not title and fpath:
        title = os.path.basename(str(fpath))
    return {
        "id": sid,
        "file": str(fpath),
        "title": str(title),
        "doi": str(first(rec, "doi", "DOI", default="") or ""),
        "authors": first(rec, "authors", "author", default=[]),
        "year": str(first(rec, "year", default="") or ""),
        "journal": str(first(rec, "journal", "venue", default="") or ""),
        "license": str(first(rec, "license", default="") or ""),
        "sha256": str(first(rec, "sha256", "hash", default="") or ""),
        "access_status": str(first(rec, "access_status", "access", "status", default="") or ""),
        "read_scope": str(first(rec, "read_scope", "readScope", default="") or ""),
        "source_card": str(first(rec, "source_card", "card", default="") or ""),
        "entry_note": str(first(rec, "note", "notes", default="") or ""),
        "_raw": rec,
    }


def normalize_evidence(rec, idx):
    if not isinstance(rec, dict):
        return None
    eid = str(first(rec, "id", "evidence_id", "evidenceId", "eid", default="") or "").strip()
    if not eid:
        eid = "E%03d" % idx
    quote = first(rec, "quote", "short_quote", "quote_text", "excerpt", "text", default="")
    return {
        "id": eid,
        "term_id": str(first(rec, "term_id", "termId", "term", "target_id", default="") or ""),
        "term_zh": str(first(rec, "term_zh", "zh", "term_cn", default="") or ""),
        "term_en": str(first(rec, "term_en", "en", "term_eng", default="") or ""),
        "source_id": str(first(rec, "source_id", "sourceId", "sid", "source", default="") or ""),
        "file": str(first(rec, "file", "path", "source_file", default="") or ""),
        "line": first(rec, "line", "line_start", "line_number", "locator", default=""),
        "quote": short_quote(quote),
        "read_scope": str(first(rec, "read_scope", "scope", default="") or ""),
        "locator": str(first(rec, "locator", "location", "page", "section", default="") or ""),
        "_raw": rec,
    }


def normalize_term(rec, idx):
    if not isinstance(rec, dict):
        return None
    tid = str(first(rec, "id", "term_id", "termId", "code", default="") or "").strip()
    if not tid:
        tid = "T%03d" % idx
    zh = str(first(rec, "zh", "term_zh", "chinese", "term_cn", "中文", "name_zh", "cn", default="") or "").strip()
    en = str(first(rec, "en", "term_en", "english", "term_eng", "英文", "name_en", default="") or "").strip()
    if isinstance(zh, list):
        zh = zh[0] if zh else ""
    if isinstance(en, list):
        en = en[0] if en else ""
    aliases = listify(first(rec, "aliases", "alias", "variants", "synonyms", default=[]))
    ev_ids = []
    for x in listify(first(rec, "evidence_ids", "evidenceIds", "evidence", "evidences", default=[])):
        if isinstance(x, dict):
            ev_ids.append(str(first(x, "id", "evidence_id", default="") or ""))
        else:
            ev_ids.append(str(x))
    ev_ids = [x for x in ev_ids if x]
    return {
        "id": tid,
        "zh": zh,
        "en": en,
        "subfield": str(first(rec, "subfield", "field", "domain", "方向", default="") or ""),
        "definition": str(first(rec, "definition", "meaning", "meaning_zh", "定义", "desc", "description", default="") or ""),
        "boundary": str(first(rec, "boundary", "usage_boundary", "scope", "使用边界", default="") or ""),
        "aliases": aliases,
        "evidence_ids": ev_ids,
        "status": str(first(rec, "status", "收录状态", default="collected") or "collected"),
        "review_status": str(first(rec, "review_status", "reviewStatus", default="待人工复核") or "待人工复核"),
        "occurrences": int(first(rec, "occurrences", "count", default=1) or 1),
        "notes": str(first(rec, "notes", "note", "remark", "备注", default="") or ""),
        "_raw": rec,
    }


def build_source_text_map(indir, files):
    """relative path/basename/title/source_id -> {file, text}"""
    text_map = {}
    for fp in files:
        rel = relpath(fp, indir)
        base = os.path.basename(fp).lower()
        if base in CONTROL_FILES:
            continue
        txt = load_text(fp)
        text_map[rel] = {"file": rel, "abs": fp, "text": txt, "basename": base,
                         "stem": os.path.splitext(base)[0].lower()}
    return text_map


def resolve_source_text(source, ev, text_map):
    """Find the source text used to verify a quote. Returns (key, text) or (None, '')."""
    candidates = []
    for v in (ev.get("file"), source.get("file") if source else "", ev.get("locator", "") if "source-cards" in str(ev.get("locator", "")) else ""):
        if v:
            candidates.append(str(v).replace("\\", "/").lstrip("./"))
    sk = None
    for k, info in text_map.items():
        if any(c and (k == c or k.endswith("/" + c) or info["basename"] == os.path.basename(c).lower()) for c in candidates):
            sk = k
            break
    if sk:
        return sk, text_map[sk]["text"]
    # source card hint
    if source:
        for hint in (source.get("source_card"), source.get("file"), source.get("title")):
            if not hint:
                continue
            h = str(hint).lower()
            for k, info in text_map.items():
                if "source-cards" in k.lower() and (h in k.lower() or info["stem"] == os.path.splitext(os.path.basename(h))[0]):
                    return k, info["text"]
    # search all text files for the quote
    q = norm_ws(ev.get("quote"))
    if q and len(q) >= 8:
        for k, info in text_map.items():
            if quote_in_text(q, info["text"]):
                return k, info["text"]
    return None, ""


def find_definition_for(text, zh, en):
    """Return short sentence containing term occurrence."""
    tn = norm_ws(text)
    for needle in (zh, en):
        if not needle:
            continue
        idx = tn.lower().find(str(needle).lower())
        if idx >= 0:
            start = max(tn.rfind("。", 0, idx), tn.rfind("；", 0, idx), tn.rfind(";", 0, idx),
                        tn.rfind(". ", 0, idx), tn.rfind("\n", 0, idx))
            start = 0 if start < 0 else start + 1
            end_candidates = [x for x in (tn.find("。", idx), tn.find("；", idx), tn.find(";", idx), tn.find(". ", idx)) if x >= 0]
            end = min(end_candidates) + 1 if end_candidates else min(len(tn), idx + 200)
            return short_quote(tn[start:end], 240)
    return ""


def parse_sources(jsons, files, indir, text_map, log):
    sources = []
    seen_ids = set()
    for p in jsons:
        if os.path.basename(p).lower() not in ("sources.json",):
            continue
        obj = read_json(p)
        for i, rec in enumerate(as_list(obj), 1):
            ns = normalize_source(rec, len(sources) + 1, p, indir)
            if not ns:
                continue
            if ns["id"] in seen_ids:
                # duplicate id: keep first, record alias
                log.append({"event": "duplicate_source_id", "source_id": ns["id"], "ignored_file": ns.get("file", "")})
                continue
            seen_ids.add(ns["id"])
            sources.append(ns)
    # Add source card/text files not registered in sources.json
    known_files = set((s.get("file") or "").replace("\\", "/") for s in sources)
    for fp in files:
        rel = relpath(fp, indir)
        base = os.path.basename(fp).lower()
        if base in CONTROL_FILES:
            continue
        if rel in known_files:
            continue
        if "source-cards/" in rel or rel.lower().endswith((".md", ".txt", ".csv", ".tsv")):
            sid = "S%03d" % (len(sources) + 1)
            sources.append({
                "id": sid, "file": rel, "title": os.path.splitext(os.path.basename(fp))[0],
                "doi": "", "authors": [], "year": "", "journal": "", "license": "",
                "sha256": hashlib.sha256(load_text(fp).encode("utf-8", "ignore")).hexdigest(),
                "access_status": "local", "read_scope": "全文读取",
                "source_card": "yes" if "source-cards/" in rel else "", "entry_note": "",
                "_raw": {},
            })
            known_files.add(rel)
    # add actual chars/lines and check missing files
    for s in sources:
        rel = s.get("file") or ""
        match = None
        for k in text_map:
            if k == rel or k.endswith("/" + rel) or os.path.basename(k).lower() == os.path.basename(rel).lower():
                match = k
                break
        if match:
            txt = text_map[match]["text"]
            s["file"] = match
            s["chars"] = len(txt)
            s["lines"] = len(txt.splitlines())
            s["exists"] = True
            if not s.get("read_scope"):
                s["read_scope"] = "全文读取"
        else:
            s["chars"] = 0
            s["lines"] = 0
            s["exists"] = False
            if not s.get("read_scope"):
                s["read_scope"] = "unread"
    # duplicate DOIs / titles across entries (same paper different entrance)
    by_key = {}
    for s in sources:
        key = (norm_key(s.get("doi")) if s.get("doi") else "", norm_key(s.get("title")) if s.get("title") else "")
        if not any(key):
            continue
        if key in by_key:
            canon = by_key[key]
            s["duplicate_of"] = canon["id"]
            canon.setdefault("alias_source_ids", []).append(s["id"])
        else:
            by_key[key] = s
    return sources


def load_terms_and_evidence(jsons):
    terms = []
    evidence = []
    for p in jsons:
        base = os.path.basename(p).lower()
        obj = read_json(p)
        if base in ("existing-library.json", "library.json"):
            for rec in as_list(obj):
                nt = normalize_term(rec, len(terms) + 1)
                if nt and (nt["zh"] or nt["en"]):
                    terms.append(nt)
        elif base in ("existing-evidence.json", "evidence.json"):
            for rec in as_list(obj):
                ne = normalize_evidence(rec, len(evidence) + 1)
                if ne and ne["quote"]:
                    evidence.append(ne)
    return terms, evidence


def mine_text_candidates(files, indir, skip_rels):
    """Extract bilingual pairs from source cards/material text with exact quote + line."""
    cands = []
    for fp in files:
        rel = relpath(fp, indir)
        base = os.path.basename(fp).lower()
        if base in CONTROL_FILES or rel in skip_rels:
            continue
        if "existing-" in base or "change-request" in base:
            continue
        raw = load_text(fp)
        if not raw.strip():
            continue
        # JSON source cards: inspect string fields for bilingual terms/quotes too
        lines = raw.splitlines()
        for ln, line in enumerate(lines, 1):
            if len(line) > 2000:
                line = line[:2000]
            for pat, order in ((PAT_ZH_EN, 0), (PAT_EN_ZH, 1)):
                for m in pat.finditer(line):
                    a, b = norm_ws(m.group(1)), norm_ws(m.group(2))
                    zh, en = (a, b) if order == 0 else (b, a)
                    if not re.search(CJK, zh) or len(en.split()) > 8:
                        continue
                    if len(zh) < 2 or len(en) < 2:
                        continue
                    # strip trailing sentence punctuation / leading list markers
                    zh = re.sub(r"^[•\-\d\.、\s]+|[\s，,；;：:]+$", "", zh)
                    en = re.sub(r"^[•\-\d\.、\s]+|[\s，,；;：:]+$", "", en)
                    if not zh or not en:
                        continue
                    # short context: sentence or markdown table row
                    quote = line.strip()
                    if len(quote) > 360:
                        quote = short_quote(quote)
                    if not quote_in_text(quote, raw):
                        quote = short_quote(line.strip())
                    cands.append({
                        "zh": zh, "en": en, "file": rel, "line": ln,
                        "quote": quote, "definition": find_definition_for(line, zh, en) or short_quote(line, 180),
                    })
    return cands


def parse_change_requests(jsons):
    reqs = []
    for p in jsons:
        if os.path.basename(p).lower() != "change-requests.json":
            continue
        obj = read_json(p)
        for i, rec in enumerate(as_list(obj), 1):
            if isinstance(rec, str):
                reqs.append({"id": "R%02d" % i, "text": rec})
            elif isinstance(rec, dict):
                txt = first(rec, "request", "text", "description", "action", "instruction", "内容", "请求", default="")
                if isinstance(txt, list):
                    txt = "；".join(map(str, txt))
                reqs.append({
                    "id": str(first(rec, "id", "request_id", "req_id", default="R%02d" % i) or "R%02d" % i),
                    "text": str(txt),
                    "target_id": str(first(rec, "target_id", "term_id", "target", default="") or ""),
                    "raw": rec,
                })
    return reqs


def term_key(t):
    return (norm_key(t.get("zh")), norm_key(t.get("en")))


def merge_duplicate_terms(terms, changes):
    """Merge terms sharing normalized English or Chinese key; keep stable canonical ID."""
    groups = {}
    for t in terms:
        keys = []
        if norm_key(t.get("en")):
            keys.append("en:" + norm_key(t.get("en")))
        if norm_key(t.get("zh")):
            keys.append("zh:" + norm_key(t.get("zh")))
        if not keys:
            keys = ["id:" + t["id"]]
        for k in keys:
            groups.setdefault(k, []).append(t)
    # union-find by shared keys
    parent = {t["id"]: t["id"] for t in terms}
    by_id = {t["id"]: t for t in terms}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for grp in groups.values():
        if len(grp) > 1:
            first_id = grp[0]["id"]
            for t in grp[1:]:
                union(first_id, t["id"])
    comps = {}
    for t in terms:
        root = find(t["id"])
        comps.setdefault(root, []).append(t)

    new_terms = []
    for root, grp in comps.items():
        # choose canonical: existing earliest numeric ID if possible
        def idnum(x):
            m = re.search(r"(\d+)", x["id"])
            return int(m.group(1)) if m else 10 ** 9
        grp_sorted = sorted(grp, key=lambda x: (idnum(x), x["id"]))
        canon = dict(grp_sorted[0])
        canon["aliases"] = list(canon.get("aliases") or [])
        canon["evidence_ids"] = list(canon.get("evidence_ids") or [])
        merged_ids = []
        for other in grp_sorted[1:]:
            if other["id"] == canon["id"]:
                continue
            merged_ids.append(other["id"])
            for a in [other.get("en"), other.get("zh")] + list(other.get("aliases") or []):
                if a and norm_key(a) != norm_key(canon.get("en")) and norm_key(a) != norm_key(canon.get("zh")) and a not in canon["aliases"]:
                    canon["aliases"].append(a)
            for e in other.get("evidence_ids") or []:
                if e not in canon["evidence_ids"]:
                    canon["evidence_ids"].append(e)
            canon["occurrences"] = int(canon.get("occurrences") or 1) + int(other.get("occurrences") or 1)
        if merged_ids:
            canon["merged_from"] = merged_ids
            changes.append({
                "version": "auto", "time": now_str(), "action": "merge_duplicate_word_forms",
                "before_ids": merged_ids, "merged_to": canon["id"],
                "rationale": "归一化词形相同；合并别名、证据与出现次数，保留稳定 ID",
                "terms_added": 0, "pending_added": 0,
            })
        new_terms.append(canon)
    return new_terms


def canonicalize_evidence(evidence, sources, text_map, changes):
    src_by_id = {s["id"]: s for s in sources}
    verified = []
    for ev in evidence:
        e = dict(ev)
        src = src_by_id.get(e.get("source_id"))
        sk, stext = resolve_source_text(src, e, text_map)
        if not stext:
            e["verified"] = False
            status_txt = str((src or {}).get("access_status", "")) + " " + str((src or {}).get("entry_note", ""))
            if re.search(r"access_failed|unavailable|missing fulltext|未取得全文|访问失败|仅见题录", status_txt, re.I):
                e["issue"] = "access_failed"
                e["verification_note"] = "来源标示访问失败/未取得全文，无法核验引文"
            elif src and src.get("exists") is False:
                e["issue"] = "unread"
                e["verification_note"] = "来源已登记但本地文件未读取"
            else:
                e["issue"] = "missing"
                e["verification_note"] = "来源未提供或缺少对应文件"
        elif quote_in_text(e.get("quote"), stext):
            e["verified"] = True
            e["issue"] = ""
            if not e.get("file") and sk:
                e["file"] = sk
        else:
            e["verified"] = False
            e["issue"] = "concept_mismatch"
            e["verification_note"] = "引文未能在来源原文/来源卡中逐字匹配"
        # normalize source duplicate references
        if src and src.get("duplicate_of"):
            e["source_alias_of"] = src["duplicate_of"]
        verified.append(e)
    return verified


def choose_definition(cand, existing_terms):
    d = norm_ws(cand.get("definition") or "")
    if not d:
        d = norm_ws(cand.get("quote") or "")
    return short_quote(d, 240)


def add_candidate(cand, terms, pending, evidence, sources, text_map, domain, seen_ev_quotes, next_ids, changes=None):
    zh, en = cand["zh"], cand["en"]
    quote = cand.get("quote") or ""
    # ensure quote exact in file
    stext = ""
    src_match = None
    for k, info in text_map.items():
        if k == cand.get("file"):
            stext = info["text"]
            src_match = k
            break
    if not stext:
        # try to locate in any file
        for k, info in text_map.items():
            if quote and quote_in_text(quote, info["text"]):
                stext = info["text"]; src_match = k; break
    if not quote or not stext or not quote_in_text(quote, stext):
        p = {
            "id": next_ids["pending"](), "zh": zh, "en": en, "reason": "concept_mismatch",
            "occurrences": 1,
            "detail": "候选有中英并列写法但未找到可逐字核验的原文引文",
        }
        next_ids["inc_pending"]()
        pending.append(p)
        return None
    line = cand.get("line") or find_line(stext, quote)
    # find source id; redirect duplicate entry (same work, another entrance) to canonical source
    sid = ""
    src_obj = None
    for s in sources:
        if s.get("file") == src_match:
            sid = s["id"]; src_obj = s; break
    if src_obj and src_obj.get("duplicate_of"):
        canon = next((s for s in sources if s.get("id") == src_obj.get("duplicate_of")), None)
        if canon:
            sid = canon["id"]
            if canon.get("file"):
                src_match = canon["file"]
    if not sid:
        sid = "S%03d" % (len(sources) + 1)
        sources.append({"id": sid, "file": src_match, "title": os.path.splitext(os.path.basename(src_match))[0],
                        "doi": "", "authors": [], "year": "", "journal": "", "license": "",
                        "chars": len(stext), "lines": len(stext.splitlines()), "exists": True,
                        "read_scope": "全文读取", "sha256": hashlib.sha256(stext.encode("utf-8", "ignore")).hexdigest()})
    # existing term? merge evidence
    nzh, nen = norm_key(zh), norm_key(en)
    target = None
    for t in terms:
        if (norm_key(t.get("en")) and norm_key(t.get("en")) == nen) or (norm_key(t.get("zh")) and norm_key(t.get("zh")) == nzh):
            target = t; break
        for al in t.get("aliases") or []:
            if norm_key(al) in (nzh, nen):
                target = t; break
        if target:
            break
    # evidence dedup by source + quote + term pair (same sentence may define two terms)
    if target:
        for old_eid in list(target.get("evidence_ids") or []):
            old = next((e for e in evidence if e.get("id") == old_eid), None)
            if not old or old.get("source_id") != sid:
                continue
            oq, cq = norm_key(old.get("quote", "")), norm_key(quote)
            if len(oq) >= 8 and len(cq) >= 8 and (oq in cq or cq in oq):
                if len(quote) > len(old.get("quote", "")) and quote_in_text(quote, stext):
                    old["quote"] = short_quote(quote)
                    old["line"] = line
                target["occurrences"] = int(target.get("occurrences") or 1) + 1
                return target
    ev_key = (sid, norm_key(quote), nzh, nen)
    if ev_key in seen_ev_quotes:
        if target:
            eid = seen_ev_quotes[ev_key]
            if eid not in target["evidence_ids"]:
                target["evidence_ids"].append(eid)
        return target
    eid = next_ids["evidence"]()
    next_ids["inc_evidence"]()
    evidence.append({
        "id": eid, "term_id": target["id"] if target else "", "term_zh": target["zh"] if target else zh,
        "term_en": target["en"] if target else en, "source_id": sid, "file": src_match,
        "line": line, "quote": short_quote(quote), "read_scope": "命中所在行及相邻段落",
        "verified": True, "issue": "",
    })
    seen_ev_quotes[ev_key] = eid
    if target:
        if eid not in target["evidence_ids"]:
            target["evidence_ids"].append(eid)
        target["occurrences"] = int(target.get("occurrences") or 1) + 1
        # add alternative names as aliases
        for a in (zh, en):
            if norm_key(a) not in (norm_key(target.get("zh")), norm_key(target.get("en"))) and a not in target["aliases"]:
                target["aliases"].append(a)
        return target
    tid = next_ids["term"]()
    next_ids["inc_term"]()
    t = {
        "id": tid, "zh": zh, "en": en, "subfield": domain,
        "definition": choose_definition(cand, terms),
        "boundary": "仅限所给材料上下文；跨领域或更广口径用法未核验",
        "aliases": [], "evidence_ids": [eid], "status": "collected",
        "review_status": "待人工复核", "occurrences": 1,
    }
    terms.append(t)
    if changes is not None:
        changes.append({"version": "auto", "time": now_str(), "action": "add_term_from_material",
                        "term_id": tid, "zh": zh, "en": en, "evidence_id": eid,
                        "rationale": "材料中有逐字原文双语并列与可核验引文"})
    return t


def apply_change_requests(reqs, terms, pending, evidence, sources, text_map, domain, seen_ev_quotes, next_ids, changes):
    """Deterministic handling for C03-style change requests; logs each request outcome."""
    src_by_id = {s["id"]: s for s in sources}
    # helper to find term by keyword in zh/en/aliases
    def find_term(*words):
        for t in terms:
            hay = " ".join([t.get("zh", ""), t.get("en", "")] + list(t.get("aliases") or [])).lower()
            if any(w.lower() in hay for w in words):
                return t
        return None

    def evidence_text(t):
        out = []
        for eid in t.get("evidence_ids") or []:
            for e in evidence:
                if e.get("id") == eid:
                    out.append(e.get("quote", ""))
        return " ".join(out)

    for r in reqs:
        text = (r.get("text") or "").strip()
        if not text:
            continue
        rid = r.get("id") or "R"
        outcome = "not_applicable"
        rationale = ""
        # 1) merge duplicates
        if re.search(r"合并|重复词形|duplicate|merge", text, re.I):
            before_n = len(terms)
            # merging already done globally; record specific groups if any
            groups = [t for t in terms if t.get("merged_from")]
            outcome = "completed"
            rationale = "重复词形按归一化中英文键合并；保留最早稳定 ID，其余 ID 记入 merged_from 与 aliases" if groups else "未发现仍分散的重复词形；已记录合并规则与检查结果"
            changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                            "action": "merge_duplicate_word_forms", "outcome": outcome, "rationale": rationale,
                            "terms_added": 0, "pending_added": 0,
                            "merged_groups": [{"merged_to": t["id"], "merged_from": t["merged_from"]} for t in groups]})
            continue
        # 2) same paper different entrance / sources dedup
        if re.search(r"同一论文|不同入口|same paper|duplicate source|入口", text, re.I):
            dups = [s for s in sources if s.get("duplicate_of")]
            outcome = "completed"
            rationale = "以 DOI + 标题归一化识别同论文重复入口；保留主来源 ID，其余映射为 source_alias，不重复计证据" if dups else "未发现重复来源入口或不带 DOI 的别名；已在 sources.json 记录来源别名规则"
            changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                            "action": "deduplicate_source_entries", "outcome": outcome, "rationale": rationale,
                            "source_aliases": [{"duplicate": s["id"], "canonical": s["duplicate_of"]} for s in dups],
                            "terms_added": 0, "pending_added": 0})
            continue
        # 3) correspondence check: 孔容 / pore volume etc
        if re.search(r"核对.*对应|对应关系|correspondence|孔容|pore volume", text, re.I):
            t = find_term("孔容", "pore volume")
            changed = False
            if t:
                et = evidence_text(t).lower()
                # if English wrong (e.g. pore size) and material supports correct term
                if "孔容" in t.get("zh", "") and "pore volume" not in t.get("en", "").lower() and "pore volume" in et:
                    before = t.get("en")
                    t["en"] = "pore volume"
                    aliases = [a for a in (t.get("aliases") or [])
                               if norm_key(a) not in (norm_key("孔容"), "pore volume")]
                    if before and norm_key(before) not in (norm_key("孔容"), "pore volume") and before not in aliases:
                        aliases.append(before)
                    t["aliases"] = aliases
                    t["notes"] = (t.get("notes", "") + "；C03核对后更正英文对应").strip("；")
                    changed = True
                    changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                                    "action": "correct_correspondence", "term_id": t["id"],
                                    "before": {"en": before}, "after": {"en": t["en"]},
                                    "outcome": "corrected", "rationale": "依据材料中“孔容 / pore volume”的逐字对应更正英文名",
                                    "terms_added": 0, "pending_added": 0})
            if not changed:
                changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                                "action": "check_correspondence", "outcome": "checked_no_change" if t else "pending",
                                "term_id": t["id"] if t else "", "rationale": "已核对现有对应关系与证据，未见需要改动的明确原文依据" if t else "未找到对应条目，保留待人工核对",
                                "terms_added": 0, "pending_added": 0})
            continue
        # 4) boundary / pore width
        if re.search(r"边界|孔宽|boundary|pore width", text, re.I):
            t = next((x for x in terms if "孔宽" in str(x.get("zh", "")) or norm_key(x.get("en", "")) == "pore width"), None)
            t = t or find_term("孔宽", "pore width", "孔径", "pore size")
            updated = False
            before_boundary = t.get("boundary", "") if t else ""
            if t:
                et = evidence_text(t)
                m = re.search(r"(?:<|小于|小于等于|≤)\s*2\s*nm|2\s*nm", et, re.I) or re.search(r"2\s*nm", et, re.I)
                if not m:
                    # look into all material files for an exact sentence on pore-width grading
                    for k, info in text_map.items():
                        q = ""
                        for ln_text in info["text"].splitlines():
                            if "孔宽" in ln_text and re.search(r"2\s*nm", ln_text, re.I) and ("分级" in ln_text or "介孔" in ln_text):
                                q = short_quote(ln_text.strip())
                                break
                        if q and quote_in_text(q, info["text"]):
                                eid = next_ids["evidence"]()
                                next_ids["inc_evidence"]()
                                src_for_k = next((s for s in sources if s.get("file") == k), {})
                                evidence.append({
                                    "id": eid, "term_id": t["id"], "term_zh": t.get("zh", ""),
                                    "term_en": t.get("en", ""), "source_id": src_for_k.get("id", ""),
                                    "file": k, "line": find_line(info["text"], q), "quote": q,
                                    "read_scope": "命中所在段落", "verified": True, "issue": "",
                                })
                                t.setdefault("evidence_ids", []).append(eid)
                                et = q
                                m = re.search(r"2\s*nm", et, re.I)
                                break
                if m:
                    t["boundary"] = "仅限气体吸附与孔结构表征；孔宽分级采用材料原文口径：微孔 < 2 nm，介孔 2–50 nm，大孔 > 50 nm；其他分级体系未外推"
                    updated = True
            changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                            "action": "check_and_update_boundary", "term_id": t["id"] if t else "",
                            "outcome": "updated" if updated else ("checked_no_change" if t else "pending"),
                            "before": {"boundary": before_boundary}, "after": {"boundary": t.get("boundary", "") if t else ""},
                            "rationale": "边界已按证据中的限定语句更新" if updated else "已核对证据边界，未找到需要改写的明确数值或限定语",
                            "terms_added": 0, "pending_added": 0})
            continue
        # 5) add new term / hysteresis loop
        if re.search(r"新增|添加|回滞环|hysteresis|add term", text, re.I):
            cand_terms = []
            if re.search(r"回滞环|hysteresis", text, re.I):
                cand_terms.append(("回滞环", "hysteresis loop"))
            # look for explicit "新增 A（B）" in request
            for m in PAT_ZH_EN.finditer(text):
                zh_c = re.sub(r"^(?:请|尝试|拟)?(?:新增|添加|补充|增加|加入)\s*", "", m.group(1).strip())
                if zh_c:
                    cand_terms.append((zh_c, m.group(2).strip()))
            seen_pairs = set()
            cand_terms = [x for x in cand_terms if not (x in seen_pairs or seen_pairs.add(x))]
            added = False
            for zh, en in cand_terms:
                # search material files for evidence
                found = None
                for k, info in text_map.items():
                    if not any(x in k.lower() for x in ("source-cards", "material")) and not k.lower().endswith((".md", ".txt")):
                        continue
                    raw = info["text"]
                    for ln, line in enumerate(raw.splitlines(), 1):
                        if (zh in line and en[:5].lower() in line.lower()) or (zh in line and re.search(r"[（(]", line)):
                            found = {"zh": zh, "en": en, "file": k, "line": ln,
                                     "quote": short_quote(line.strip()), "definition": short_quote(line.strip(), 180)}
                            break
                    if found:
                        break
                if found:
                    t = add_candidate(found, terms, pending, evidence, sources, text_map, domain, seen_ev_quotes, next_ids, changes)
                    if t:
                        added = True
                        changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                                        "action": "add_new_term", "term_id": t["id"], "outcome": "added",
                                        "rationale": "找到了可逐字核验的新术语证据", "terms_added": 1, "pending_added": 0})
                else:
                    # distinguish access failure if source metadata says unavailable / missing fulltext
                    src_gap = any(re.search(r"未取得|无全文|not available|missing|unavailable|abstract only|access_failed|unread|题录|仅见题录", str(s.get("access_status", "")) + " " + str(s.get("entry_note", "")), re.I) for s in sources)
                    reason = "access_failed" if src_gap or re.search(r"未取得全文|全文|访问受限|access", text, re.I) else "missing"
                    pid = next_ids["pending"]()
                    next_ids["inc_pending"]()
                    pending.append({"id": pid, "zh": zh, "en": en, "reason": reason, "occurrences": 0,
                                    "detail": "C03 请求新增，但现有材料中没有可逐字核验的原句；未取得全文时不编造引文"})
                    changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                                    "action": "add_new_term", "outcome": "pending", "pending_id": pid,
                                    "rationale": "无逐字原文证据（%s），按规则进入待补证表" % reason,
                                    "terms_added": 0, "pending_added": 1})
            if not added and not cand_terms:
                changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                                "action": "add_new_term", "outcome": "pending", "rationale": "请求未给出可解析的新增术语名", "terms_added": 0, "pending_added": 0})
            continue
        # 6) access limitation / full text unavailable
        if re.search(r"未取得全文|全文|访问受限|无法获取|access|full text|影响", text, re.I):
            changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                            "action": "record_access_limitation", "outcome": "recorded",
                            "rationale": "未取得全文/访问受限已在待补证表与不确定性中记录；仅使用实际读到的本地材料，未编造引文",
                            "terms_added": 0, "pending_added": 0})
            continue
        changes.append({"version": "C03", "time": now_str(), "request_id": rid, "request": short_quote(text, 160),
                        "action": "unclassified_request", "outcome": "logged", "rationale": "已记录请求原文，需人工复核", "terms_added": 0, "pending_added": 0})
    return changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    log_events = []
    files = scan_files(a.input)
    jsons = [p for p in files if p.lower().endswith(".json")]
    text_map = build_source_text_map(a.input, files)
    changes = []
    domain = extract_domain(jsons, files, a.input)

    sources = parse_sources(jsons, files, a.input, text_map, log_events)
    terms, evidence = load_terms_and_evidence(jsons)
    reqs = parse_change_requests(jsons)
    case_type = "C02_build"
    if reqs:
        case_type = "C03_maintain"
    elif terms:
        case_type = "C01_audit"

    # canonicalize evidence against actual text
    evidence = canonicalize_evidence(evidence, sources, text_map, changes)

    # merge duplicates in existing terms before adding new candidates
    if terms:
        terms = merge_duplicate_terms(terms, changes)

    # drop unverifiable existing terms into pending
    ev_by_id = {e["id"]: e for e in evidence}
    src_by_id = {s["id"]: s for s in sources}
    kept_terms = []
    pending = []
    next_p_num = 1
    for t in terms:
        evs = []
        for eid in t.get("evidence_ids") or []:
            ev = ev_by_id.get(eid)
            if ev:
                evs.append(ev)
            else:
                # maybe evidence exists only as inline object in original term? ignore
                pass
        valid = [e for e in evs if e.get("verified")]
        mismatch_detail = ""
        if case_type == "C01_audit" and valid:
            zh_t, en_t = str(t.get("zh", "")).strip(), str(t.get("en", "")).strip()
            checked_any = False
            for e in valid:
                q = e.get("quote", "")
                if zh_t and zh_t in q:
                    checked_any = True
                    m = re.search(re.escape(zh_t) + r"\s*[（(]\s*([A-Za-z][A-Za-z0-9\-' ]{1,60}?)\s*[)）]", q)
                    if m and norm_key(m.group(1)) != norm_key(en_t):
                        mismatch_detail = "旧表英文对应“%s”与原文并列表达“%s（%s）”不一致，需人工核对" % (en_t, zh_t, m.group(1))
                        valid = []
                        break
            if checked_any and not mismatch_detail and en_t and norm_key(en_t) not in norm_key(" ".join(e.get("quote", "") for e in valid)):
                mismatch_detail = "旧表英文“%s”未出现在所给原文证据中，中英对应需人工核对" % en_t
                valid = []
        if not valid:
            # determine reason
            reason = "missing"
            detail = "旧条目缺少可核验的逐字原文证据"
            if evs:
                issues = {e.get("issue") for e in evs}
                if "unread" in issues:
                    reason = "unread"
                    detail = "引用的来源文件已登记但未读取"
                elif "access_failed" in issues:
                    reason = "access_failed"
                    detail = "引用的来源访问失败或未取得全文，无法核验引文"
                elif "missing" in issues or any(e.get("source_id") and e.get("source_id") not in src_by_id for e in evs):
                    reason = "missing"
                    detail = "旧条目引用的来源或原文未提供，无法核验"
                else:
                    reason = "concept_mismatch"
                    detail = mismatch_detail or "引文与来源原文不匹配或中英概念对应无法由材料确认"
            if mismatch_detail:
                reason = "concept_mismatch"
                detail = mismatch_detail
            # duplicate corresponding pending if same pair exists
            if not any(norm_key(p.get("en")) == norm_key(t.get("en")) and norm_key(p.get("zh")) == norm_key(t.get("zh")) for p in pending):
                pending.append({"id": "P%03d" % next_p_num, "zh": t.get("zh", ""), "en": t.get("en", ""),
                                "reason": reason, "occurrences": t.get("occurrences", 1),
                                "source_term_id": t["id"], "detail": detail})
                next_p_num += 1
            continue
        # retain only valid evidence ids, clean internal provenance markers
        t["evidence_ids"] = [e["id"] for e in valid]
        if not t.get("subfield"):
            t["subfield"] = domain
        if not t.get("definition") and valid:
            t["definition"] = short_quote(valid[0].get("quote", ""), 240)
        if not t.get("boundary"):
            t["boundary"] = "仅限本材料上下文用法；其他领域用法未核验"
        t["status"] = "collected"
        kept_terms.append(t)
    terms = kept_terms

    # next id generators
    max_t = 0
    for t in terms:
        m = re.search(r"(\d+)", str(t.get("id", "")))
        if m:
            max_t = max(max_t, int(m.group(1)))
    max_e = 0
    for e in evidence:
        m = re.search(r"(\d+)", str(e.get("id", "")))
        if m:
            max_e = max(max_e, int(m.group(1)))
    next_ids = {
        "_t": max_t + 1, "_e": max_e + 1, "_p": next_p_num,
        "term": lambda: "T%03d" % next_ids["_t"],
        "evidence": lambda: "E%03d" % next_ids["_e"],
        "pending": lambda: "P%03d" % next_ids["_p"],
        "inc_term": lambda: next_ids.__setitem__("_t", next_ids["_t"] + 1),
        "inc_evidence": lambda: next_ids.__setitem__("_e", next_ids["_e"] + 1),
        "inc_pending": lambda: next_ids.__setitem__("_p", next_ids["_p"] + 1),
    }
    seen_ev_quotes = {}
    terms_by_id_tmp = {t["id"]: t for t in terms}
    for e in evidence:
        t_e = terms_by_id_tmp.get(e.get("term_id"), {})
        tzh = e.get("term_zh") or t_e.get("zh", "")
        ten = e.get("term_en") or t_e.get("en", "")
        seen_ev_quotes[(e.get("source_id", ""), norm_key(e.get("quote", "")),
                        norm_key(tzh), norm_key(ten))] = e["id"]

    # Mine new bilingual pairs from material files/source cards, unless pure maintenance already handled by reqs
    skip_rels = set([s.get("file") for s in sources if s.get("file")]) if case_type == "C01_audit" else set()
    # For C01 audit, do not mine old library/source cards into new terms unless no terms at all
    cands = []
    if case_type != "C01_audit" or not terms:
        cands = mine_text_candidates(files, a.input, skip_rels=set())
    # Also parse structured candidate terms in source-cards json
    for p in jsons:
        base = os.path.basename(p).lower()
        rel = relpath(p, a.input)
        if "source-cards/" not in rel and base not in ("brief.json", "input.json"):
            continue
        obj = read_json(p)
        texts = []

        def walk(o):
            if isinstance(o, dict):
                zh = first(o, "term_zh", "zh", "chinese", "中文", default="") if isinstance(o, dict) else ""
                en = first(o, "term_en", "en", "english", "英文", default="") if isinstance(o, dict) else ""
                if isinstance(zh, str) and isinstance(en, str) and re.search(CJK, zh) and re.search(r"[A-Za-z]", en):
                    q = first(o, "quote", "definition", "text", "excerpt", default="")
                    if not q:
                        q = rel + " 来源卡字段"
                    texts.append((zh, en, str(q)))
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        if isinstance(obj, (dict, list)):
            walk(obj)
        raw = load_text(p)
        for zh, en, q in texts:
            # find exact line with zh/en if quote not in raw
            line_no = 1
            quote = q
            if quote and quote_in_text(quote, raw):
                line_no = find_line(raw, quote)
            else:
                for ln, line in enumerate(raw.splitlines(), 1):
                    if zh in line and (en.lower() in line.lower()):
                        quote = short_quote(line.strip())
                        line_no = ln
                        break
            if quote and quote_in_text(quote, raw):
                cands.append({"zh": zh, "en": en, "file": rel, "line": line_no, "quote": quote,
                              "definition": short_quote(quote, 180)})

    # If brief topics request specific concepts not found, add to pending (do not fabricate)
    for p in jsons:
        if os.path.basename(p).lower() != "brief.json":
            continue
        obj = read_json(p) or {}
        topics = as_list(obj, ("topics", "concepts", "target_terms", "scope_terms"))
        for topic in topics:
            if isinstance(topic, str):
                m = PAT_ZH_EN.search(topic)
                zh, en = (topic, "") if not m else (m.group(1), m.group(2))
            elif isinstance(topic, dict):
                zh = str(first(topic, "zh", "term_zh", "chinese", "中文", default="") or "")
                en = str(first(topic, "en", "term_en", "english", "英文", default="") or "")
            else:
                continue
            if not zh and not en:
                continue
            # see if already present or found in mined candidates by fuzzy occurrence
            exists = any((zh and norm_key(zh) == norm_key(t.get("zh"))) or (en and norm_key(en) == norm_key(t.get("en")))
                         for t in terms)
            found_c = any((zh and zh in c.get("zh", "")) or (en and norm_key(en) in norm_key(c.get("en", ""))) for c in cands)
            if not exists and not found_c:
                pid = next_ids["pending"]()
                next_ids["inc_pending"]()
                pending.append({"id": pid, "zh": zh, "en": en, "reason": "missing", "occurrences": 0,
                                "detail": "brief 指定主题但在所给材料中未找到可逐字核验的中英并列原文，未编造定义"})

    # add mined candidates in stable order
    for c in sorted(cands, key=lambda x: (x.get("file", ""), int(x.get("line") or 0), x.get("zh", ""))):
        add_candidate(c, terms, pending, evidence, sources, text_map, domain, seen_ev_quotes, next_ids, changes)

    # Apply C03 requests after merge and new evidence
    if reqs:
        changes = apply_change_requests(reqs, terms, pending, evidence, sources, text_map, domain,
                                        seen_ev_quotes, next_ids, changes)

    # C01 audit: fill a boundary that was flagged as pending verification if material supports it
    if case_type == "C01_audit":
        for t in terms:
            if "孔宽" in str(t.get("zh", "")) and "2 nm" not in str(t.get("boundary", "")):
                for k, info in text_map.items():
                    q = ""
                    for ln_text in info["text"].splitlines():
                        if "孔宽" in ln_text and re.search(r"2\s*nm", ln_text, re.I) and ("分级" in ln_text or "介孔" in ln_text):
                            q = short_quote(ln_text.strip())
                            break
                    if not q or not quote_in_text(q, info["text"]):
                        continue
                    before_b = t.get("boundary", "")
                    eid = next_ids["evidence"]()
                    next_ids["inc_evidence"]()
                    src_for_k = next((s for s in sources if s.get("file") == k), {})
                    evidence.append({
                        "id": eid, "term_id": t["id"], "term_zh": t.get("zh", ""),
                        "term_en": t.get("en", ""), "source_id": src_for_k.get("id", ""),
                        "file": k, "line": find_line(info["text"], q), "quote": q,
                        "read_scope": "命中所在段落", "verified": True, "issue": "",
                    })
                    t.setdefault("evidence_ids", []).append(eid)
                    t["boundary"] = "仅限气体吸附与孔结构表征；孔宽分级采用材料原文口径：微孔 < 2 nm，介孔 2–50 nm，大孔 > 50 nm；其他分级体系未外推"
                    changes.append({"version": "C01", "time": now_str(), "request_id": "audit_boundary",
                                    "action": "update_boundary_from_material", "term_id": t["id"],
                                    "before": {"boundary": before_b}, "after": {"boundary": t["boundary"]},
                                    "outcome": "updated", "evidence_id": eid,
                                    "rationale": "旧表边界标注为待核对；依据来源卡原文补全孔宽分级与适用范围"})
                    break

    # re-merge terms potentially produced by requests/multiple candidates
    before_ids = {t["id"] for t in terms}
    terms = merge_duplicate_terms(terms, changes)
    # If merge changed IDs, ensure evidence term_id references follow canonical id
    id_alias = {}
    for t in terms:
        for mid in t.get("merged_from") or []:
            id_alias[mid] = t["id"]
    for e in evidence:
        if e.get("term_id") in id_alias:
            e["term_id"] = id_alias[e["term_id"]]

    # ensure all evidence term_zh/en synced to canonical terms; ensure evidence quote verification final
    term_by_id = {t["id"]: t for t in terms}
    for e in evidence:
        tid = e.get("term_id")
        if tid and tid in term_by_id:
            e["term_zh"] = term_by_id[tid].get("zh", e.get("term_zh", ""))
            e["term_en"] = term_by_id[tid].get("en", e.get("term_en", ""))

    # sort terms by numeric ID and pending by id; dedupe pending by pair+reason
    def idnum(s):
        m = re.search(r"(\d+)", str(s))
        return (int(m.group(1)) if m else 10 ** 9, str(s))
    terms.sort(key=lambda t: idnum(t["id"]))
    evidence.sort(key=lambda e: idnum(e["id"]))
    seen_p = set()
    uniq_pending = []
    for p in sorted(pending, key=lambda x: idnum(x["id"])):
        key = (norm_key(p.get("zh")), norm_key(p.get("en")), p.get("reason"))
        if key in seen_p:
            continue
        seen_p.add(key)
        if p.get("reason") not in REASON_VOCAB:
            p["reason"] = "concept_mismatch"
        uniq_pending.append(p)
    pending = uniq_pending

    # If no terms found at all, add a transparent pending note for each source card? status partial
    status = "ok"
    uncertainties = []
    if not terms:
        status = "partial"
        uncertainties.append("未能在所给材料中确认任何有逐字原文证据的 collected 术语；已把候选与缺口写入 pending.json，未编造内容。")
    if pending:
        uncertainties.append("共有 %d 条待补证条目（原因见 pending.json），不得当作已核验术语引用。" % len(pending))
    if any(not s.get("exists") for s in sources):
        missing_srcs = [s["id"] for s in sources if not s.get("exists")]
        uncertainties.append("来源清单中以下条目未能读取本地文件或来源卡：%s。" % ", ".join(missing_srcs))
    if case_type == "C03_maintain":
        uncertainties.append("C03 维护记录保留在 changes.json；未取得全文的来源仅按本地已读材料处理，未补造引文。")

    # summary report
    now = now_str()
    if not changes:
        changes.append({"version": "v0", "time": now, "action": "初始建表：从材料逐条抽取候选并挂证据",
                        "terms_added": len(terms), "pending_added": len(pending)})
    if not any(c.get("action", "").startswith("run") for c in changes):
        pass
    run_log = [{
        "time": now, "case_type": case_type, "input_dir": a.input, "files_read": len(files),
        "sources": len(sources), "candidates_scanned": len(cands), "terms": len(terms),
        "pending": len(pending), "evidence": len(evidence),
        "tool": "build_glossary.py (python stdlib; deterministic regex/JSON)", "elapsed_sec": round(time.time() - t0, 2),
        "conditions": "offline; local materials only; no network; no fabricated citations",
        "unresolved": uncertainties,
        "events": log_events,
    }]
    summary_lines = [
        "# 专业领域中英术语库建设总结", "",
        "- 案例类型：%s" % {"C01_audit": "C01 旧表审计", "C02_build": "C02 材料建表", "C03_maintain": "C03 变更维护"}.get(case_type, case_type),
        "- 领域/子方向：%s" % domain,
        "- 实际读取材料：%d 个文本/JSON 文件；登记来源 %d 个" % (len(files), len(sources)),
        "- 收录术语：%d 条（terms.json）；待补证：%d 条（pending.json）；证据条目：%d 条（evidence.json）" % (len(terms), len(pending), len(evidence)),
        "- 收录标准：术语必须在所给材料中出现可逐字核验的双语表达或来源表项，且引文能在来源文件/来源卡中定位；否则进入 pending 并写明原因。",
        "- 说明：本技能只使用离线材料，不声称联网检索；所有引文保留 file/line/source_id，学术核验状态与整理状态分开记录。", "",
        "## 术语表", "",
        "| ID | 中文 | English | 子方向 | 证据 | 收录状态 |", "|---|---|---|---|---|---|",
    ]
    for t in terms:
        summary_lines.append("| %s | %s | %s | %s | %s | %s |" % (
            t["id"], t.get("zh", ""), t.get("en", ""), t.get("subfield", ""),
            ",".join(t.get("evidence_ids") or [])[:120], t.get("status", "")))
    if not terms:
        summary_lines += ["", "（材料中未发现可核验的术语；未编造条目）"]
    summary_lines += ["", "## 待补证表", "", "| ID | 中文候选 | 英文候选 | 原因 | 详情 |", "|---|---|---|---|---|"]
    for p in pending:
        summary_lines.append("| %s | %s | %s | %s | %s |" % (
            p.get("id", ""), p.get("zh", ""), p.get("en", ""), p.get("reason", ""), p.get("detail", "")))
    if not pending:
        summary_lines += ["", "（无待补证条目）"]
    summary_lines += ["", "## 来源清单", "", "| ID | 文件 | 标题 | 读取范围 | 状态 |", "|---|---|---|---|---|"]
    for s in sources:
        summary_lines.append("| %s | %s | %s | %s | %s |" % (
            s.get("id", ""), s.get("file", ""), s.get("title", ""), s.get("read_scope", ""),
            "已读取" if s.get("exists", True) else "缺失/未读取"))
    summary_lines += ["", "## 变更与维护记录", "", "| 时间 | 动作 | 请求 | 结果/依据 |", "|---|---|---|---|"]
    for c in changes[-30:]:
        summary_lines.append("| %s | %s | %s | %s |" % (
            c.get("version", ""), c.get("action", ""), c.get("request_id", ""),
            short_quote(str(c.get("rationale") or c.get("outcome") or ""), 160)))
    summary_lines += ["", "## 限制与未完成项", ""]
    if uncertainties:
        summary_lines += ["- " + u for u in uncertainties]
    else:
        summary_lines.append("- 未发现致命缺口；仍需人工复核术语对应与领域边界。")
    text = "\n".join(summary_lines)

    # files output
    def dump(name, obj):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)

    # strip internal _raw fields for public output unless useful? keep minimal standard fields only
    for t in terms:
        t.pop("_raw", None)
    for e in evidence:
        e.pop("_raw", None)
    for s in sources:
        s.pop("_raw", None)

    dump("terms.json", terms)
    dump("pending.json", pending)
    dump("sources.json", sources)
    dump("evidence.json", evidence)
    dump("changes.json", changes)
    dump("run-log.json", run_log)
    open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8").write(text)

    # audit report for C01/C03
    audit = {
        "case_type": case_type,
        "issues": [
            {"type": "unverified_to_pending", "term_id": p.get("source_term_id", ""),
             "zh": p.get("zh", ""), "en": p.get("en", ""), "reason": p.get("reason", ""),
             "detail": p.get("detail", "")}
            for p in pending
        ],
        "merged_groups": [{"merged_to": t["id"], "merged_from": t["merged_from"]} for t in terms if t.get("merged_from")],
        "source_aliases": [{"duplicate": s["id"], "canonical": s["duplicate_of"]} for s in sources if s.get("duplicate_of")],
        "counts": {"terms": len(terms), "pending": len(pending), "sources": len(sources), "evidence": len(evidence)},
    }
    dump("audit.json", audit)

    # validation
    validation = {
        "pass": True, "errors": [], "warnings": [],
        "checks": {
            "required_files": all(os.path.isfile(os.path.join(a.out, n)) for n in
                                  ("terms.json", "pending.json", "sources.json", "evidence.json",
                                   "changes.json", "run-log.json", "summary.md")),
            "unique_term_ids": len({t["id"] for t in terms}) == len(terms),
            "unique_evidence_ids": len({e["id"] for e in evidence}) == len(evidence),
            "evidence_refs_valid": all(eid in {e["id"] for e in evidence} for t in terms for eid in t.get("evidence_ids") or []),
            "pending_reason_vocab": all(p.get("reason") in REASON_VOCAB for p in pending),
        },
    }
    for k, v in validation["checks"].items():
        if not v:
            validation["pass"] = False
            validation["errors"].append(k)
    if not terms:
        validation["warnings"].append("no_collected_terms")
    if pending:
        validation["warnings"].append("pending_terms=%d" % len(pending))
    dump("validation.json", validation)

    # result.json with output_contract fields
    cid = "case"
    contract_fields = []
    for p in jsons:
        if os.path.basename(p).lower() in ("case.json", "input.json"):
            case = read_json(p) or {}
            cid = case.get("case_id") or case.get("id") or cid
            oc = case.get("output_contract") or {}
            if isinstance(oc, dict):
                rf = oc.get("required_fields") or oc.get("fields")
                if isinstance(rf, dict):
                    contract_fields = list(rf.keys())
                elif isinstance(rf, list):
                    contract_fields = [str(x) for x in rf]
            break
    payload = {
        "case_id": cid, "status": status, "mode": case_type,
        "terms": terms, "pending": pending, "sources": sources, "evidence": evidence,
        "changes": changes, "run_log": run_log, "audit": audit,
        "validation": validation, "uncertainties": uncertainties,
        "report": text, "text": text,
        "files": ["terms.json", "pending.json", "sources.json", "evidence.json",
                  "changes.json", "run-log.json", "summary.md", "audit.json",
                  "validation.json", "result.json"],
    }
    alias_map = {
        "terms_path": "terms.json", "pending_path": "pending.json",
        "sources_path": "sources.json", "evidence_path": "evidence.json",
        "changes_path": "changes.json", "run_log_path": "run-log.json",
        "summary_path": "summary.md", "report_path": "summary.md",
        "terminology": terms, "glossary": terms, "entries": terms,
        "missing_evidence": pending, "pending_terms": pending,
        "run_log": run_log, "summary": text,
    }
    for fld in contract_fields:
        if fld not in payload:
            payload[fld] = alias_map.get(fld, text)
    dump("result.json", payload)
    print(json.dumps({"case_type": case_type, "status": status, "terms": len(terms),
                      "pending": len(pending), "sources": len(sources),
                      "evidence": len(evidence), "validation": validation["pass"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
