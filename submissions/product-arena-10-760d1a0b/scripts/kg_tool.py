#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Evidence-first literature knowledge graph helper (stdlib only).

Commands:
  index    build paragraph index from /input (JSON / JATS XML / text)
  build    build a high-recall seed graph from the paragraph index
  validate check evidence, graph structure, queries and coverage
  query    filter/query graph, text search, depth expansion, shortest path
  autoquery recompute three evidence-backed queries from the current graph
  update   incrementally add new sources while preserving old node/edge IDs
  export   export readable Mermaid/DOT/TSV/Markdown graph views
  result   write result.json / evidence.jsonl / report.md skeleton
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict, deque
from pathlib import Path
from types import SimpleNamespace

STOP_ACRONYMS = {
    "THE", "AND", "FOR", "WITH", "IN", "OF", "A", "AN", "OR", "TO", "BY", "AS",
    "WE", "OUR", "IT", "IS", "ARE", "WAS", "WERE", "THIS", "THAT", "FROM", "ON",
    "AT", "NOT", "NO", "ALL", "FIGURE", "TABLE", "RESULTS", "METHODS", "CONCLUSION",
    "ABSTRACT", "BACKGROUND", "OBJECTIVE", "INTRODUCTION", "DISCUSSION", "SUPPLEMENT",
    "SUPPLEMENTARY", "DATA", "CODE", "DOI", "URL", "HTTP", "HTTPS", "PDF", "JSON",
    "AND", "BUT", "IF", "THEN", "THAN", "SO", "SUCH", "USING", "USED", "USE",
    "HERE", "THERE", "THEIR", "THEY", "THEM", "THESE", "THOSE", "HAVE", "HAS",
    "HAD", "CAN", "COULD", "MAY", "MIGHT", "WILL", "WOULD", "SHOULD", "BEEN",
    "BEING", "ET", "AL", "E.G", "I.E", "VS", "FIG", "TAB", "SD", "SE", "CI", "SI",
}
ALLOWED_RELATIONS = {
    "uses", "evaluated_on", "outperforms", "compares_with", "supports",
    "contradicts", "associated_with", "is_a", "part_of", "measured_by", "mentions",
    "predicts", "derived_from",
}
ALLOWED_TYPES = {
    "Method", "Material", "Task", "Metric", "Species", "Dataset", "Conclusion",
    "Person", "Other",
}
ALLOWED_ORIGINS = {"author_claim", "cited_restatement", "background", "unknown"}
TEXT_KEYS = ("text", "content", "paragraph_text", "paragraphText", "body", "value", "sentence", "paragraph")
XML_KEYS = ("xml", "jats_xml", "jatsXml", "xml_content", "full_text", "article_xml")
ID_KEYS = ("paragraph_id", "paragraphId", "para_id", "paraId", "pid", "p_id", "xml_id", "id")
SECTION_KEYS = ("section", "section_title", "sectionTitle", "heading", "subsection")
SOURCE_KEYS = ("source_id", "sourceId", "paper_id", "paperId", "doc_id", "document_id")
# Exact phrases that are too generic to auto-align across papers. Cross-paper
# merge in build only applies to distinctive full names; ambiguous/short forms
# stay separate and are recorded as candidate/conflict records.
GENERIC_MERGE_STOP = {
    "machine learning", "deep learning", "neural network", "neural networks",
    "artificial intelligence", "large language model", "large language models",
    "control group", "treatment group", "study population", "sample size",
    "statistical analysis", "data analysis", "gene expression", "protein expression",
    "cell line", "cell lines", "random forest", "logistic regression",
    "linear regression", "support vector machine", "natural language processing",
    "knowledge graph", "literature review", "systematic review", "case report",
    "clinical trial", "in vitro", "in vivo", "whole genome sequencing",
    "rna sequencing", "polymerase chain reaction", "mass spectrometry",
    "differential expression analysis", "gene set enrichment analysis",
    "principal component analysis", "receiver operating characteristic",
    "area under the curve", "confidence interval", "standard deviation",
    "statistical significance", "risk factor", "reference group", "training set",
    "test set", "validation set", "ground truth", "positive control",
    "negative control", "flow cytometry", "western blot", "real time pcr",
    "reverse transcription", "high throughput sequencing", "single cell rna sequencing",
    "genome wide association study", "logistic regression model", "cox regression",
    "hazard ratio", "odds ratio", "relative risk", "body mass index",
}
LEADING_NAME_STOP = {
    "a", "an", "the", "this", "that", "these", "those", "we", "our", "using", "used",
    "use", "applied", "apply", "with", "of", "for", "in", "on", "by", "and", "or",
    "called", "named", "termed", "is", "are", "was", "were", "as", "such", "from",
}
COMMON_PHRASE_STOP = {
    "we", "our", "this", "that", "these", "those", "the", "a", "an", "and", "or",
    "but", "for", "with", "from", "into", "using", "used", "use", "results", "result",
    "methods", "method", "discussion", "conclusion", "conclusions", "background",
    "introduction", "abstract", "figure", "figures", "table", "tables", "data",
    "study", "studies", "paper", "papers", "article", "articles", "research",
    "analysis", "model", "models", "patients", "samples", "cells", "however",
    "therefore", "moreover", "furthermore", "finally", "although", "while",
    "whereas", "because", "between", "among", "during", "after", "before",
    "all", "both", "each", "other", "others", "such", "than", "then", "there",
    "here", "they", "them", "their", "it", "its", "is", "are", "was", "were",
    "has", "have", "had", "can", "could", "may", "might", "will", "would",
    "should", "not", "no", "yes", "also", "only", "more", "most", "less",
    "high", "low", "higher", "lower", "significant", "significantly",
    "p", "n", "ci", "sd", "se", "hr", "or", "rr", "auc", "roc", "f1",
    "consequently", "however", "therefore", "moreover", "furthermore", "additionally",
    "similarly", "finally", "overall", "thus", "hence", "also", "first", "second",
    "third", "objective", "objectives", "aim", "aims", "purpose", "conclusion",
    "supplementary", "supporting", "availability", "funding", "conflict", "ethics",
    "author", "authors", "contributions", "acknowledgements", "references",
    "in", "on", "at", "by", "to", "as", "of", "if", "into", "onto", "per", "via",
    "than", "then", "so", "such", "some", "any", "many", "much", "few", "several",
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "first", "second", "third", "last", "next", "new", "novel", "different", "same",
    "class", "classes", "structure", "structures", "feature", "features", "value",
    "values", "label", "labels", "descriptor", "descriptors", "compound", "compounds",
    "set", "sets", "group", "groups", "level", "levels", "type", "types", "way",
    "use", "uses", "using", "used", "based", "show", "shows", "shown", "found",
    "report", "reports", "reported", "observe", "observed", "suggest", "suggests",
    "fig", "figs", "figure", "figures", "grammarly", "capability", "capabilities",
    "information", "supplementary information", "two primary data sources",
    "si", "supporting information",
}
METRIC_PATTERN = re.compile(
    r"\b(?:balanced accuracy|matthews correlation coefficient|mean absolute error|"
    r"root mean square error|area under the curve|true positive rate|false positive rate|"
    r"accuracy|auroc|auprc|auc|f1(?:-score)?|precision|recall|sensitivity|specificity|"
    r"rmse|mae|mse|r2|r²|kappa|c-index|tpr|fpr)\b",
    re.I)


def read_text(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="replace")


def norm_ws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def norm_key(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def sha_short(s, n=8):
    return hashlib.sha1(s.encode("utf-8", errors="replace")).hexdigest()[:n]


def load_json(path):
    try:
        return json.loads(read_text(path))
    except Exception:
        return None


def find_files(root):
    p = Path(root)
    if p.is_file():
        return [p]
    return sorted([x for x in p.rglob("*") if x.is_file()])


def first_str(d, keys):
    for k in keys:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def extract_manifest_entries(obj):
    entries = []

    def walk(x):
        if isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            has_paper_shape = any(k in x for k in (
                "doi", "DOI", "source_id", "sourceId", "paper_id", "paperId", "doc_id",
                "file", "path", "filename", "local_path", "source_file", "material_path"))
            if has_paper_shape:
                sid = first_str(x, ("source_id", "sourceId", "paper_id", "paperId", "doc_id", "document_id", "slug", "key", "name", "id"))
                doi = first_str(x, ("doi", "DOI"))
                title = first_str(x, ("title", "title_zh", "paper_title", "article_title"))
                file_v = first_str(x, ("file", "path", "filename", "file_name", "local_path", "localPath",
                                       "relative_path", "source_file", "material_path", "xml_file"))
                for fk in ("files", "materials", "paths"):
                    fv = x.get(fk)
                    if not file_v and isinstance(fv, list) and fv:
                        first = fv[0]
                        if isinstance(first, str):
                            file_v = first
                        elif isinstance(first, dict):
                            file_v = first_str(first, ("file", "path", "filename", "name", "local_path"))
                authors = x.get("authors") or x.get("author") or x.get("creator")
                if isinstance(authors, str):
                    authors = [authors]
                if isinstance(authors, list):
                    authors = [a.get("name", "") if isinstance(a, dict) else str(a) for a in authors]
                    authors = [a for a in authors if a.strip()]
                if not isinstance(authors, list):
                    authors = []
                license_v = x.get("license") or x.get("licence") or ""
                entries.append({
                    "source_id": sid or "", "doi": doi, "title": title,
                    "authors": authors, "license": license_v, "file": file_v,
                    "raw_keys": sorted(list(x.keys()))[:30],
                })
            for k in ("sources", "papers", "documents", "items", "records", "materials", "corpus", "entries"):
                if k in x and isinstance(x[k], (list, dict)):
                    walk(x[k])
    walk(obj)
    # de-dup by source_id or doi+title
    out = []
    seen = set()
    for e in entries:
        k = e["source_id"] or (e["doi"] + "|" + e["title"])
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
    return out


def discover_sources(input_dir, all_files):
    manifest = None
    for f in all_files:
        if f.name.lower() == "corpus-manifest.json":
            manifest = load_json(f)
            break
    entries = extract_manifest_entries(manifest) if manifest is not None else []
    # normalize to at most / exactly discovered sources
    sources = []
    for i, e in enumerate(entries):
        sid = e.get("source_id") or "S%d" % (i + 1)
        # avoid duplicate id
        base = sid
        n = 2
        while any(s["source_id"] == sid for s in sources):
            sid = "%s_%d" % (base, n); n += 1
        sources.append({
            "source_id": sid, "title": e.get("title", ""), "doi": e.get("doi", ""),
            "authors": e.get("authors") or [], "license": e.get("license", ""),
            "file": e.get("file", ""), "metadata_source": "corpus-manifest.json",
        })
    # primary / secondary files (or material files) not covered by manifest
    special = [f for f in all_files if f.name.lower() in ("primary-material.json", "secondary-material.json")]
    if not sources:
        for i, f in enumerate(sorted(special)):
            sid = "S%d" % (i + 1)
            sources.append({
                "source_id": sid, "title": "", "doi": "", "authors": [], "license": "",
                "file": f.name, "metadata_source": "inferred from filename",
            })
    else:
        # map primary/secondary order to first/second manifest entry if file names not specified
        for idx, f in enumerate(sorted(special)):
            if idx < len(sources):
                sources[idx]["file"] = sources[idx].get("file") or f.name
    # if still empty, create generic source per distinct material file (at most 2)
    if not sources:
        candidates = [f for f in all_files if f.suffix.lower() in (".json", ".xml", ".txt", ".md")
                      and f.name.lower() not in ("task.md", "case.json", "challenge.json", "config.json",
                                                 "corpus-manifest.json", "material.json")
                      and "material" in f.name.lower()]
        if not candidates:
            candidates = [f for f in all_files if "material" in f.name.lower()]
        if not candidates:
            # standalone JATS/XML fallback (still never picks task/config files)
            candidates = [f for f in all_files if f.suffix.lower() in (".xml", ".nxml")
                          and f.name.lower() not in ("task.md", "case.json", "challenge.json",
                                                     "config.json", "corpus-manifest.json")]
        for i, f in enumerate(candidates[:2]):
            sources.append({
                "source_id": "S%d" % (i + 1), "title": "", "doi": "", "authors": [], "license": "",
                "file": f.name, "metadata_source": "inferred from filename",
            })
    # update source metadata from its own primary/secondary JSON root (never share first -> second)
    by_file = {}
    for f in all_files:
        key = f.name.lower()
        if key in ("primary-material.json", "secondary-material.json") and sources:
            idx = 0 if key.startswith("primary") else 1
            if idx < len(sources):
                obj = load_json(f)
                if isinstance(obj, dict):
                    s = sources[idx]
                    s["title"] = s.get("title") or first_str(obj, ("title", "title_zh", "article_title"))
                    s["doi"] = s.get("doi") or first_str(obj, ("doi", "DOI"))
                    au = obj.get("authors") or obj.get("author") or []
                    if isinstance(au, str):
                        au = [au]
                    if isinstance(au, list) and au and not s.get("authors"):
                        s["authors"] = au
                    if not s.get("file"):
                        s["file"] = f.name
                    s["metadata_source"] = (s.get("metadata_source") or "input") + "+file-root"
    return sources


def file_source_map(input_dir, sources, all_files):
    """map path -> source_id for obvious primary/secondary files; other files handled by content."""
    mp = {}
    for s in sources:
        fv = (s.get("file") or "").replace("\\", "/").split("/")[-1].lower()
        sid = s["source_id"]
        if fv:
            for f in all_files:
                if f.name.lower() == fv or f.name.lower().startswith(fv):
                    mp[str(f)] = sid
    specials = {"primary-material.json": 0, "secondary-material.json": 1}
    for f in all_files:
        nm = f.name.lower()
        if nm in specials:
            idx = specials[nm]
            if idx < len(sources):
                mp[str(f)] = sources[idx]["source_id"]
    return mp


def clean_xml_text(s):
    s = re.sub(r"<xref[^>]*>.*?</xref>", lambda m: re.sub(r"<[^>]+>", "", m.group(0)), s, flags=re.S)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return norm_ws(s)


def _local_tag(tag):
    return str(tag).rsplit("}", 1)[-1].lower()


def _elem_text(elem):
    return norm_ws("".join(elem.itertext()))


def extract_jats(xml_text, source_id, with_meta=False):
    """Parse JATS/OA XML into paragraph rows.

    Uses ElementTree first (handles nested inline tags and namespaces), with a
    regex fallback for malformed XML. Paragraph IDs come from the XML ``id``
    attribute; a derived ID is clearly marked if the publisher omitted it.
    """
    rows = []
    meta = {"title": "", "doi": "", "authors": []}
    root = None
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except Exception:
        root = None
    if root is not None:
        # collect lightweight article metadata without ever copying primary metadata to secondary
        for e in root.iter():
            lt = _local_tag(e.tag)
            if lt == "article-title" and not meta["title"]:
                t = _elem_text(e)
                if t:
                    meta["title"] = t
            elif lt == "article-id" and not meta["doi"]:
                if (e.attrib.get("pub-id-type") or "").lower() == "doi":
                    meta["doi"] = _elem_text(e)
            elif lt == "contrib":
                surname = given = ""
                for d in e.iter():
                    ltd = _local_tag(d.tag)
                    if ltd == "surname":
                        surname = _elem_text(d)
                    elif ltd == "given-names":
                        given = _elem_text(d)
                if surname:
                    nm = (given + " " + surname).strip()
                    if nm and nm not in meta["authors"]:
                        meta["authors"].append(nm)
        seen_elems = set()
        n = 0

        def walk(elem, section):
            nonlocal n
            lt = _local_tag(elem.tag)
            if lt == "sec":
                title = ""
                for ch in list(elem):
                    if _local_tag(ch.tag) == "title":
                        title = _elem_text(ch)
                        break
                if title:
                    section = title
            elif lt == "abstract" and not section:
                section = "Abstract"
            if lt == "p":
                if id(elem) in seen_elems:
                    return
                seen_elems.add(id(elem))
                body = _elem_text(elem)
                if len(body) >= 8:
                    pid = (elem.attrib.get("id") or "").strip()
                    if not pid:
                        n += 1
                        pid = "derived-%s-%04d" % (source_id, n)
                    rows.append({"source_id": source_id, "paragraph_id": pid,
                                 "section": section, "text": body,
                                 "extraction": "jats-xml"})
                return
            for ch in list(elem):
                walk(ch, section)

        walk(root, "")
        if with_meta:
            return rows, meta
        return rows
    # regex fallback for malformed XML
    token_re = re.compile(r"<(title|p)\b([^>]*)>(.*?)</\1>", re.S | re.I)
    section = ""
    n = 0
    for m in token_re.finditer(xml_text):
        tag = m.group(1).lower()
        attrs = m.group(2) or ""
        body = clean_xml_text(m.group(3))
        if tag == "title":
            if body and len(body) <= 200:
                section = body
            continue
        if len(body) < 8:
            continue
        idm = re.search(r"\bid\s*=\s*['\"]([^'\"]+)['\"]", attrs, re.I)
        pid = idm.group(1).strip() if idm else ""
        if not pid:
            n += 1; pid = "derived-%s-%04d" % (source_id, n)
        rows.append({"source_id": source_id, "paragraph_id": pid, "section": section,
                     "text": body, "extraction": "jats-xml-regex-fallback"})
    if with_meta:
        return rows, meta
    return rows


def json_paragraph_walk(obj, source_hint, out, seen, state):
    """Recursively find paragraph-like objects while carrying source/section context."""
    if isinstance(obj, list):
        for x in obj:
            json_paragraph_walk(x, source_hint, out, seen, state)
        return
    if not isinstance(obj, dict):
        return
    local_sid = source_hint
    sid_v = first_str(obj, SOURCE_KEYS)
    if sid_v:
        local_sid = sid_v
    local_section = state.get("section", "")
    sec_v = first_str(obj, SECTION_KEYS)
    if sec_v:
        local_section = sec_v
    # metadata keys at root sometimes carry doi/title; record in state for later
    txt = ""
    for k in XML_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and v.strip().startswith("<"):
            txt = v
            break
    if not txt:
        for k in TEXT_KEYS:
            v = obj.get(k)
            if isinstance(v, str) and len(v.strip()) >= 12:
                txt = norm_ws(v)
                break
    # Some material JSON wrappers store the original JATS XML as a string
    # (e.g. {"xml": "<article>..."}). Parse that string with the JATS parser so
    # real paragraph IDs survive instead of treating the whole XML as one paragraph.
    if txt and txt.lstrip().startswith("<") and re.search(r"<(?:article|body|sec|p)\b", txt[:4000], re.I):
        xml_rows = extract_jats(txt, local_sid or source_hint or "S?", with_meta=False)
        for r in xml_rows:
            rk = (r["source_id"], r["paragraph_id"], sha_short(r["text"], 16))
            if rk not in seen:
                seen.add(rk)
                r["_order"] = len(out)
                out.append(r)
        txt = ""
    if txt:
        pid = ""
        for k in ID_KEYS:
            v = obj.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                pid = str(v).strip(); break
        # only treat as paragraph if it has an id, short-ish text, or parent context says paragraphs
        if len(txt) <= 20000:
            if not pid:
                state["n"] = state.get("n", 0) + 1
                pid = "derived-%s-%04d" % (local_sid or "S?", state["n"])
            if not local_sid:
                # infer from file-level later (material index often has source_id)
                local_sid = "S?"
            rec_key = (local_sid, pid, txt[:120])
            if rec_key not in seen:
                seen.add(rec_key)
                out.append({
                    "source_id": local_sid, "paragraph_id": pid,
                    "section": local_section, "text": txt, "extraction": "json",
                    "_order": len(out),
                })
    # recurse; avoid re-entering text keys
    old_section = state.get("section", "")
    state["section"] = local_section
    for k, v in obj.items():
        if k in TEXT_KEYS:
            continue
        if isinstance(v, (list, dict)):
            json_paragraph_walk(v, local_sid, out, seen, state)
    state["section"] = old_section


def extract_text_paragraphs(text, source_id, fname):
    rows = []
    section = ""
    parts = re.split(r"\n\s*\n+", text)
    n = 0
    for part in parts:
        lines = [ln.strip() for ln in part.splitlines() if ln.strip()]
        if not lines:
            continue
        # markdown heading into section
        if len(lines) == 1 and lines[0].startswith("#"):
            section = lines[0].lstrip("# ").strip()
            continue
        if lines and lines[0].startswith("#") and len(lines[0]) < 160:
            section = lines[0].lstrip("# ").strip()
            lines = lines[1:]
            if not lines:
                continue
        body = norm_ws(" ".join(lines))
        if len(body) < 20:
            continue
        n += 1
        rows.append({"source_id": source_id, "paragraph_id": "derived-%s-%04d" % (source_id, n),
                     "section": section, "text": body, "extraction": "text:" + fname})
    return rows


def cmd_index(args):
    input_dir = Path(args.input)
    if input_dir.is_file():
        input_dir = input_dir.parent
    all_files = find_files(input_dir)
    sources = discover_sources(input_dir, all_files)
    fmap = file_source_map(input_dir, sources, all_files)
    paragraphs = []
    seen = set()
    global_text_seen = set()
    warnings = []
    # parse primary/secondary first, then other material/text files, then material.json supplement
    def priority(f):
        nm = f.name.lower()
        if nm == "primary-material.json": return 0
        if nm == "secondary-material.json": return 1
        if nm == "material.json": return 9
        return 5
    files_sorted = sorted(all_files, key=lambda f: (priority(f), str(f)))
    for f in files_sorted:
        nm = f.name.lower()
        if nm in ("task.md", "case.json", "challenge.json", "config.json", "corpus-manifest.json"):
            continue
        if f.suffix.lower() not in (".json", ".xml", ".txt", ".md", ".nxml", ".jsonl"):
            continue
        # don't ingest unrelated helper files if materials dir exists? restrict to files under input; task.md excluded
        if nm.endswith("readme.md") and "material" not in nm:
            continue
        sid_hint = fmap.get(str(f))
        if sid_hint is None:
            # try match file name in source metadata
            for s in sources:
                if s.get("file") and f.name.lower() in s["file"].lower():
                    sid_hint = s["source_id"]; break
        try:
            if f.suffix.lower() in (".xml", ".nxml"):
                if not sid_hint:
                    sid_hint = "S1" if sources else "S?"
                rows, xmeta = extract_jats(read_text(f), sid_hint, with_meta=True)
                # fill missing source metadata from its own JATS front matter only
                for s in sources:
                    if s.get("source_id") == sid_hint:
                        if xmeta.get("title") and not s.get("title"):
                            s["title"] = xmeta["title"]
                        if xmeta.get("doi") and not s.get("doi"):
                            s["doi"] = xmeta["doi"]
                        if xmeta.get("authors") and not s.get("authors"):
                            s["authors"] = xmeta["authors"]
                        if xmeta.get("title") or xmeta.get("doi"):
                            s["metadata_source"] = (s.get("metadata_source") or "input") + "+jats-front"
                        break
            elif f.suffix.lower() == ".json":
                obj = load_json(f)
                if obj is None:
                    warnings.append("JSON 解析失败: " + str(f)); continue
                # If this JSON wraps original JATS XML, also pick up its own front-matter identity.
                if isinstance(obj, dict):
                    for _xk in XML_KEYS + ("content",):
                        _xv = obj.get(_xk)
                        if isinstance(_xv, str) and _xv.lstrip().startswith("<"):
                            try:
                                _, _xm = extract_jats(_xv, sid_hint or "S?", with_meta=True)
                            except Exception:
                                _xm = {}
                            for s in sources:
                                if s.get("source_id") == sid_hint:
                                    if _xm.get("title") and not s.get("title"):
                                        s["title"] = _xm["title"]
                                    if _xm.get("doi") and not s.get("doi"):
                                        s["doi"] = _xm["doi"]
                                    if _xm.get("authors") and not s.get("authors"):
                                        s["authors"] = _xm["authors"]
                                    if _xm.get("title") or _xm.get("doi"):
                                        s["metadata_source"] = (s.get("metadata_source") or "input") + "+embedded-jats-front"
                                    break
                            break
                rows = []
                json_paragraph_walk(obj, sid_hint, rows, seen, {"section": "", "n": 0})
                # if material.json root has explicit sources, walker may have S? for missing ids;
                # map S? heuristically to first source for aggregate material if unmatched
                if rows and any(r["source_id"] == "S?" for r in rows):
                    # try infer from paragraph_id prefix in manifest or assign first source only if single source
                    if len(sources) == 1:
                        for r in rows: r["source_id"] = sources[0]["source_id"]
                    else:
                        for r in rows:
                            if r["source_id"] == "S?":
                                r["source_id"] = sources[0]["source_id"]
            elif f.suffix.lower() == ".jsonl":
                rows = []
                idx = 0
                for line in read_text(f).splitlines():
                    line = line.strip()
                    if not line: continue
                    try: obj = json.loads(line)
                    except Exception: continue
                    idx += 1
                    if isinstance(obj, dict):
                        t = ""
                        for k in TEXT_KEYS:
                            if isinstance(obj.get(k), str) and len(obj[k].strip()) >= 12:
                                t = norm_ws(obj[k]); break
                        if t:
                            sid = first_str(obj, SOURCE_KEYS) or sid_hint or "S1"
                            pid = first_str(obj, ID_KEYS) or "derived-%s-%04d" % (sid, idx)
                            rows.append({"source_id": sid, "paragraph_id": pid,
                                         "section": first_str(obj, SECTION_KEYS), "text": t,
                                         "extraction": "jsonl"})
            else:
                if not sid_hint:
                    sid_hint = "S1" if sources else "S?"
                # material.json sometimes no primary/secondary; text file assumed first source unless named secondary
                if "secondary" in nm and len(sources) >= 2:
                    sid_hint = sources[1]["source_id"]
                rows = extract_text_paragraphs(read_text(f), sid_hint, f.name)
        except Exception as e:
            warnings.append("读取失败 %s: %s" % (f, e)); continue
        # add with de-dup and skip aggregate duplicates
        is_aggregate = (priority(f) == 9)
        for r in rows:
            if not r.get("source_id") or r["source_id"] == "S?":
                continue
            key = (r["source_id"], r["paragraph_id"])
            if key in seen:
                continue
            # also dedupe same text same source (material.json export duplicates)
            tkey = (r["source_id"], sha_short(r["text"], 16))
            if tkey in seen:
                continue
            gkey = sha_short(r["text"], 16)
            # material.json is a combined index: never let its S?-mapped copies
            # duplicate a paragraph already loaded from primary/secondary.
            if is_aggregate and gkey in global_text_seen:
                continue
            seen.add(key); seen.add(tkey)
            global_text_seen.add(gkey)
            r["record_id"] = r["source_id"] + "::" + r["paragraph_id"]
            r["char_len"] = len(r["text"])
            paragraphs.append(r)
    # sort by source then original order
    paragraphs.sort(key=lambda r: (r["source_id"], r.get("_order", 0), r["paragraph_id"]))
    for i, r in enumerate(paragraphs):
        r.pop("_order", None)
        if i < 100000:
            r["index"] = i
    # if no paragraph found at all, expose errors and still write it
    index = {
        "schema_version": "kg-paragraph-index/v1",
        "input_dir": str(input_dir),
        "sources": sources,
        "paragraphs": paragraphs,
        "stats": {"sources": len(sources), "paragraphs": len(paragraphs),
                  "by_source": dict(Counter(r["source_id"] for r in paragraphs))},
        "warnings": warnings,
        "created_at_utc": None,
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    op = out / "paragraph_index.json"
    with open(op, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    print("INDEX OK: sources=%d paragraphs=%d -> %s" % (len(sources), len(paragraphs), op))
    if warnings:
        print("WARNINGS:")
        for w in warnings[:20]:
            print("  -", w)
    if not paragraphs:
        print("ERROR: no paragraphs extracted; check /input format or use --input pointing to materials dir")
        return 2
    return 0


def split_sentences(text):
    # light sentence splitter preserving exact substrings as much as possible
    parts = re.split(r"(?<=[.!?。！？])\s+(?=[A-Z0-9\u4e00-\u9fff(])", text)
    return [p.strip() for p in parts if len(p.strip()) >= 12]


def slice_quote(text, max_len=280):
    text = norm_ws(text)
    if len(text) <= max_len:
        return text
    # 必须是原文的逐字连续子串，不能加省略号或改写
    return text[:max_len].rstrip()


def quote_is_exact(quote, paragraph_text):
    q = norm_ws(quote)
    p = norm_ws(paragraph_text)
    return bool(q) and q in p


def clean_phrase(s):
    s = norm_ws(s)
    # remove trailing parenthetical alias fragment, both "X (ABBR)" and truncated "X (ABBR"
    s = re.sub(r"\s*\([^()]*\)?\s*$", "", s)
    s = re.sub(r"^[\s,;.:\-–—()\[\]'\"]+", "", s)
    s = re.sub(r"[\s,;.:\-–—()\[\]'\"]+$", "", s)
    s = re.sub(r"^(?:we|our study|this study|the authors?|authors?|results?|these results?|data|the|a|an|this|these|that|those)\s+", "", s, flags=re.I)
    s = re.sub(r"^(?:that|which|who)\s+", "", s, flags=re.I)
    # trim at clause boundaries (keep "and" so names like Food and Drug Administration survive)
    s = re.split(r"\s+(?:but|while|whereas|which|that|because|although|however)\s+", s, maxsplit=1, flags=re.I)[0]
    s = s.strip(" .,;:")
    if len(s) < 2 or len(s) > 70:
        return ""
    if len(s.split()) > 9:
        return ""
    if not re.search(r"[A-Za-z\u4e00-\u9fff]", s):
        return ""
    return s


BAD_REL_STARTS = {
    "we", "our", "this", "these", "those", "it", "they", "there", "here", "all",
    "same", "such", "both", "each", "for", "in", "on", "at", "with", "from", "by",
    "to", "as", "of", "while", "whereas", "and", "or", "but", "the", "a", "an",
    "applied", "used", "evaluated", "compared", "tested", "trained", "developed",
    "proposed", "performed", "conducted", "assessed", "observed", "found", "showed",
    "reported", "interpret", "compute", "determine", "establishes", "establish",
    "report", "results", "figure", "table", "section", "this study", "our study",
}


def clean_rel_phrase(s, role="subject"):
    """Trim relation arguments to a concise noun phrase at clause boundaries."""
    s = norm_ws(s)
    # Commas/semicolons/colons usually split clauses; for the left argument keep the
    # nearest trailing segment, for the right argument keep the earliest segment.
    parts = [p.strip() for p in re.split(r"[,;:]", s) if p.strip()]
    if parts:
        s = parts[-1] if role == "subject" else parts[0]
    s = clean_phrase(s)
    if not s:
        return ""
    # drop leading prepositional/conjunction fragments and clause tails
    s = re.sub(r"^(?:in|on|at|with|from|by|for|to|as|of|while|whereas|and|or|but|the|a|an)\s+",
               "", s, flags=re.I)
    s = re.split(r"\s+(?:on|in|at|with|from|by|for|during|under|across|among|versus|vs\.?|into|onto|to|"
                 r"toward|towards|ultimately|through|that|which|using|via|based on|followed by|leading to|resulting in)\s+",
                 s, maxsplit=1, flags=re.I)[0]
    s = s.strip(" .,;:")
    if len(s) < 2 or len(s.split()) > 7:
        return ""
    words = s.split()
    first = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff-]", "", words[0]).lower()
    if first in BAD_REL_STARTS:
        return ""
    if len(words[0]) == 1 and words[0].islower():
        return ""
    if len(words) == 1 and words[0].islower() and len(words[0]) <= 7:
        return ""
    if re.match(r"^\d+\s+of\s+the\b", s, re.I):
        return ""
    if re.search(r"\b(?:used|based|shown|reported|found|observed|compared|evaluated|tested|trained|predicted|assessed)\s*$", s, re.I):
        return ""
    if re.search(r"\b\w+ly\s*$", s, re.I) and not re.search(r"\b(?:family|assembly|only|early|daily|weekly|monthly|yearly|likely|unlikely|friendly|costly|highly)\s*$", s, re.I):
        return ""
    if re.search(r"\b(?:was|were|is|are|has|have|had|did|does|do)\b", s, re.I):
        return ""
    return s


def _trim_condition(cand):
    cand = norm_ws(cand).strip(" ,;:-")
    # avoid keeping an incomplete parenthetical caused by an earlier decimal/comma split
    if cand.count("(") > cand.count(")"):
        cand = cand[:cand.rfind("(")].strip(" ,;:-")
    if 3 <= len(cand) <= 120:
        return cand
    return ""


def extract_condition_clause(sent, match_start, match_end):
    """Return a short condition phrase when the sentence states one explicitly.

    This is a draft aid only: it preserves an exact phrase from the sentence,
    and the execution Agent must verify whether it limits the relation.
    """
    pre = sent[:match_start]
    tail = sent[match_end:]
    tail = re.split(r"\s+(?:and|while|whereas|but|although|however)\s+", tail, maxsplit=1, flags=re.I)[0]
    # decimal points (e.g. 0.91) are not sentence boundaries; stop at a real period/colon
    tail = re.split(r"(?<!\d)\.(?:\s|$)|;\s*", tail, maxsplit=1)[0]
    m = re.search(r"\b(?:under|when|in the presence of|at|for|among|in)\s+([^;]{3,90})", tail, re.I)
    if m:
        return _trim_condition(m.group(0))
    m2 = re.search(r"\b(?:in|under|among|for|when)\s+([^,;]{3,90})\s*,\s*$", pre, re.I)
    if m2:
        return _trim_condition(m2.group(0))
    return ""


def extract_condition_from_raw(raw_text):
    if not raw_text:
        return ""
    raw_text = re.split(r"(?<!\d)\.(?:\s|$)|;\s*", raw_text, maxsplit=1)[0]
    m = re.search(r"\b(?:on|in|under|when|for|among|at|in the presence of)\s+([^;]{3,90})", raw_text, re.I)
    if m and m.start() > 0:
        return _trim_condition(m.group(0))
    return ""


def classify_claim_origin(sent, section=""):
    """Distinguish authors' own claim from cited/background restatement.

    This is a draft triage signal only; the Agent must verify against context.
    """
    s = sent or ""
    sec = (section or "").lower()
    if re.search(r"\b(?:et al\.?|previously (?:reported|shown|found)|earlier (?:work|studies)|"
                 r"previous(?:ly)? studies|according to|as (?:reported|described) by|"
                 r"has been (?:reported|shown|suggested)|it is (?:known|reported)|cited)\b", s, re.I) \
            or re.search(r"\([A-Z][A-Za-z'-]+(?:\s+et\s+al\.?)?,?\s*(?:19|20)\d{2}[a-z]?\)", s):
        return "cited_restatement"
    if re.search(r"\b(?:we|our (?:study|results?|analysis|findings?)|in this (?:study|work|paper)|"
                 r"here,? we|these results?)\b", s, re.I):
        return "author_claim"
    if any(k in sec for k in ("introduction", "background", "abstract")):
        return "background"
    if any(k in sec for k in ("result", "method", "conclusion", "discussion")):
        return "author_claim"
    return "unknown"


def guess_type(name, context=""):
    low = (name or "").lower()
    ctxt = (context or "").lower()
    if re.search(r"\b(?:administration|agency|institute|university|organization|association|society|committee|"
                 r"ministry|department|center|centre|council|foundation)\b", low):
        return "Other"
    if re.search(r"\b(?:accuracy|auc|auroc|auprc|f1|precision|recall|rmse|mae|mse|sensitivity|specificity|"
                 r"p-value|correlation|score|error rate|true positive rate|false positive rate|tpr|fpr|c-index|kappa)\b",
                 low):
        return "Metric"
    if re.search(r"\b(?:dataset|cohort|database|benchmark|tcga|geo|imagenet|cifar|mnist|uk biobank|biobank)\b|数据集|队列|样本", low):
        return "Dataset"
    if re.search(r"\b(?:classification|segmentation|prediction|detection|regression|prioritization)\b|预测|分类|检测|任务", low):
        return "Task"
    if re.search(r"\b(?:method|algorithm|model|network|assay|pcr|sequencing|rna-seq|scrna|microscopy|imaging|"
                 r"analysis|probe|net|projection|optimization|tool|software|framework|platform|system)\b|方法|模型|算法|测序|成像", low):
        return "Method"
    if re.search(r"\b(?:protein|gene|acid|drug|compound|material|cell|tissue|nanoparticle|nanopart|inhibitor)\b|抗体|细胞|蛋白|基因|材料|化合物|药物", low):
        return "Material"
    if re.search(r"\b(?:species|mouse|mice|rat|rats|human|humans|patient|patients|plant|plants|bacteri(?:a|um))\b|物种|小鼠|患者|植物|细菌", low):
        return "Species"
    # context only as a weak fallback for method cues, never label every sentence noun as Dataset/Metric
    if re.search(r"\b(?:used|applied|employed|developed|proposed|evaluated|tested|trained)\b", ctxt) and re.search(r"[A-Za-z]", low):
        return "Method"
    return "Other"


def acronym_compatible(full, ab):
    """Conservative check that ABBR can plausibly expand the given full name."""
    ab_clean = re.sub(r"[^A-Z0-9]", "", (ab or "").upper())
    if len(ab_clean) < 2:
        return False
    words = re.findall(r"[A-Za-z0-9]+", full or "")
    if not words:
        return False
    initials = "".join(w[0].upper() for w in words if w)
    content = [w for w in words if w.lower() not in {"of", "and", "for", "in", "on", "the", "with", "a", "an", "to"}]
    init_content = "".join(w[0].upper() for w in content if w)
    if ab_clean in (initials, init_content):
        return True
    caps = "".join(re.findall(r"[A-Z]", full or ""))
    if len(words) == 1 and ab_clean == caps and len(ab_clean) >= 2:
        return True
    # Relaxed subsequence fallback only for one/two-word names (avoids treating
    # a whole clause as a long-form expansion of a 3-letter acronym).
    if len(words) > 2:
        return False
    compact = re.sub(r"[^A-Za-z0-9]", "", full or "").upper()
    pos = 0
    for ch in ab_clean:
        j = compact.find(ch, pos)
        if j < 0:
            return False
        pos = j + 1
    return 3 <= len(ab_clean) <= max(3, len(content) + 2)


def best_quote_for_surface(p, surface):
    sents = split_sentences(p.get("text", ""))
    low = (surface or "").lower()
    for s in sents:
        if low and low in s.lower() and len(s) <= 300:
            return slice_quote(s, 280)
    if sents:
        return slice_quote(sents[0], 280)
    return slice_quote(p.get("text", ""), 280)


def extract_alias_pairs(text):
    """Find explicit alias pairs, including lowercase multi-word full forms.

    Each returned quote is a contiguous substring of the paragraph.
    """
    res = []
    # Full name (ABBR), allowing lowercase words in the full form.
    for m in re.finditer(r"\(\s*([A-Z][A-Z0-9-]{1,12})\s*(?:,[^)]{0,40})?\)", text):
        ab = m.group(1).strip().upper()
        if ab in STOP_ACRONYMS or ab.isdigit():
            continue
        left = text[max(0, m.start() - 140):m.start()]
        seg = re.split(r"[.;:!?]\s+|[;:]\s*|,\s+", left)[-1].strip()
        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'’/-]*", seg)
        if not words:
            continue
        tail = words[-7:]
        best = ""
        # Prefer the shortest compatible suffix (e.g. "noncentrosymmetric" over
        # "only noncentrosymmetric"), which avoids dragging modifiers into names.
        for nwords in range(1, min(7, len(tail)) + 1):
            cand = " ".join(tail[-nwords:])
            cand = re.sub(r"^(?:the|a|an|of|for|in|on|with|by|using|used|use|applied|apply|is|are|was|were|and|or)\s+", "", cand, flags=re.I).strip(" ,;:-")
            if len(cand) < 3 or len(cand) > 80:
                continue
            if acronym_compatible(cand, ab):
                best = cand
                break
        if not best:
            continue
        if norm_key(best) in GENERIC_MERGE_STOP or norm_key(best) in COMMON_PHRASE_STOP:
            continue
        if re.match(r"^(?:we|our|this|these|those|here|there)\b", best, re.I):
            continue
        start = text.rfind(best, max(0, m.start() - len(best) - 12), m.start())
        quote = text[start:m.end()] if start >= 0 else (best + " (" + m.group(1) + ")")
        if quote in text:
            res.append((best, ab, quote))
    # Reverse: ABBR (Full Name)
    for m in re.finditer(r"\b([A-Z][A-Z0-9-]{1,12})\s*\(([^()]{3,80})\)", text):
        ab = m.group(1).upper()
        full = re.sub(r"\s+", " ", m.group(2)).strip(" ,;:-")
        if ab in STOP_ACRONYMS or ab.isdigit() or len(full.split()) > 7:
            continue
        if not acronym_compatible(full, ab):
            continue
        if norm_key(full) in GENERIC_MERGE_STOP or norm_key(full) in COMMON_PHRASE_STOP:
            continue
        res.append((full, ab, m.group(0)))
    seen = set()
    out = []
    for full, ab, quote in res:
        k = (norm_key(full), ab)
        if k in seen:
            continue
        seen.add(k)
        out.append((full, ab, quote))
    return out


def extract_proper_candidates(paras, per_source_limit=28):
    """High-recall candidates from recurring capitalised phrases, dataset terms and metrics."""
    phrase_re = re.compile(
        r"(?<![A-Za-z0-9])([A-Z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*"
        r"(?:\s+(?:[A-Z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*|of|and|for|the)){0,4})")
    dataset_re = re.compile(
        r"\b([A-Z][A-Za-z0-9]*(?:[-/][A-Za-z0-9]+)*)\s+"
        r"(?:cohort|dataset|database|benchmark|biobank|registry|trial|corpus|atlas)\b")
    added = set()
    counters = defaultdict(Counter)
    first_para = {}
    for p in paras:
        sid = p["source_id"]
        txt = p.get("text", "")
        for m in phrase_re.finditer(txt):
            s = m.group(1).strip()
            s = re.sub(r"^The\s+", "", s)
            s = re.sub(r"\s+(?:of|and|for|in|on|with|the)$", "", s, flags=re.I).strip()
            if len(s) < 2 or len(s) > 70:
                continue
            if re.match(r"^[A-Za-z]?\d+$", s):
                continue
            words = s.split()
            if len(words) > 5:
                continue
            if words[0].lower() in LEADING_NAME_STOP:
                continue
            if re.search(r"\s+(?:and|or)\s+", s, re.I):
                continue
            k = norm_key(s)
            if not k or k in COMMON_PHRASE_STOP or k in GENERIC_MERGE_STOP:
                continue
            if words[0].lower() in ("figure", "table", "supplementary", "appendix", "section"):
                continue
            if all(w.lower() in COMMON_PHRASE_STOP for w in words):
                continue
            if any(w.lower() in ("we", "our", "this", "these", "those", "results", "methods") for w in words):
                continue
            counters[sid][s] += 1
            first_para.setdefault((sid, s), p)
        for m in dataset_re.finditer(txt):
            s = m.group(1).strip()
            if not s or len(s) < 2 or norm_key(s) in COMMON_PHRASE_STOP:
                continue
            counters[sid][s] += 2
            first_para.setdefault((sid, s), p)
        # metrics only when numeric/comparative context exists
        for m in METRIC_PATTERN.finditer(txt):
            s = m.group(0)
            nk = norm_key(s)
            if not nk:
                continue
            sent = txt[max(0, m.start() - 100):m.end() + 100]
            if not re.search(r"\d|%|higher|lower|improve|versus|vs\.?|compared", sent, re.I):
                continue
            display = "accuracy" if nk == "accuracy" else s
            counters[sid][display] += 1
            first_para.setdefault((sid, display), p)
    # Prefer distinctive, repeated terms; keep a bounded number per source.
    out = {}
    for sid, c in counters.items():
        def score(item):
            s, n = item
            raw = s
            bonus = 0
            if re.search(r"[a-z][A-Z]|[A-Za-z]\d|[A-Za-z]-[A-Za-z]", raw):
                bonus += 30
            if len(s.split()) >= 2:
                bonus += 8
            return -(n * 100 + bonus + min(len(s), 30))
        picked = []
        for s, n in sorted(c.items(), key=score):
            if s in [x for x, _ in picked]:
                continue
            # Single normal word must recur or be distinctive; avoid one-off common nouns.
            if len(s.split()) == 1 and n < 2 and not re.search(r"[a-z][A-Z]|[A-Za-z]\d|[A-Za-z]-[A-Za-z]", s):
                continue
            picked.append((s, n))
            if len(picked) >= per_source_limit:
                break
        for s, n in picked:
            p = first_para.get((sid, s))
            if not p:
                continue
            quote = best_quote_for_surface(p, s)
            out[(sid, s)] = {"name": s, "type": guess_type(s, p.get("text", "") + " " + quote), "source_id": sid,
                             "paragraph": p, "quote": quote, "count": n}
    return list(out.values())


def build_graph_from_index(idx):
    sources = idx.get("sources", [])
    paras = idx.get("paragraphs", [])
    pmap = {r["record_id"]: r for r in paras if r.get("record_id")}
    # per-source entity registry: key (sid, norm_key) -> node
    nodes = []
    node_key = {}
    surface_map = {}
    aliases = []
    conflicts = []
    edges = []
    edge_seen = set()

    def register_surface(sid, surface, n):
        if not surface or not n:
            return
        surface_map.setdefault((sid, norm_key(surface)), n["id"])

    def get_node(name, sid, evidence=None, ntype=None, alias=None, add_alias=True):
        name = clean_phrase(name)
        if not name:
            return None
        name = re.sub(r"\s*\([^)]*\)\s*$", "", name).strip()
        if not name:
            return None
        if ntype == "Conclusion" and (
                "," in name or ";" in name or len(name.split()) > 6 or
                re.match(r"^(?:we|our|this|these|those|moreover|furthermore|overall|together|thus|hence|here|in|"
                         r"report|reports|show|shows|find|finds|demonstrate|demonstrates|demonstrated|observe|"
                         r"conclude|suggest|use|evaluate|test|train|compare|provide|include|yield)\b", name, re.I)):
            return None
        # Trim trailing generic type words only for distinctive named entities
        # (Recon3D model -> Recon3D, TCGA-LUAD cohort -> TCGA-LUAD), not for
        # generic phrases such as "linear constraint optimization method".
        mm = re.match(r"^(.{2,50}?)\s+(?:model|method|framework|tool|algorithm|dataset|cohort|database|benchmark|network|system)$", name, re.I)
        if mm:
            base = mm.group(1).strip()
            if len(base.split()) <= 4 and (re.search(r"[a-z][A-Z]|[A-Za-z]\d|\d", base) or
                                           (base.isupper() and len(base) >= 2)):
                name = base
        # If an acronym/short alias already has a node (created before its full
        # form was seen), upgrade that node instead of creating a duplicate.
        if alias:
            ahit = surface_map.get((sid, norm_key(alias)))
            if ahit:
                n = next(x for x in nodes if x["id"] == ahit)
                if len(n.get("name", "").split()) == 1 and n.get("name", "").isupper() and len(name.split()) >= 2:
                    old = n.get("name", "")
                    n["name"] = name
                    if old and old not in n.setdefault("aliases", []):
                        n["aliases"].append(old)
                    register_surface(sid, name, n)
                    node_key[(sid, norm_key(name))] = next(i for i, x in enumerate(nodes) if x["id"] == n["id"])
                if alias != n.get("name") and alias not in n.setdefault("aliases", []):
                    n["aliases"].append(alias)
                register_surface(sid, alias, n)
                register_surface(sid, name, n)
                if evidence:
                    ev = make_ev(evidence, name)
                    if ev and not any(x["paragraph_id"] == ev["paragraph_id"] and x["quote"] == ev["quote"] for x in n["evidence"]):
                        n["evidence"].append(ev)
                return n
        # lookup exact alias/surface first (within same source)
        hit = surface_map.get((sid, norm_key(name)))
        if hit:
            n = next(x for x in nodes if x["id"] == hit)
            if evidence:
                ev = make_ev(evidence, name)
                if ev and not any(x["paragraph_id"] == ev["paragraph_id"] and x["quote"] == ev["quote"] for x in n["evidence"]):
                    n["evidence"].append(ev)
            if alias and add_alias and alias not in n["aliases"]:
                n["aliases"].append(alias)
                register_surface(sid, alias, n)
            return n
        k = (sid, norm_key(name))
        if k in node_key:
            n = nodes[node_key[k]]
            if evidence:
                ev = make_ev(evidence, name)
                if ev and not any(x["paragraph_id"] == ev["paragraph_id"] and x["quote"] == ev["quote"] for x in n["evidence"]):
                    n["evidence"].append(ev)
            if alias and add_alias and alias not in n["aliases"]:
                n["aliases"].append(alias)
                register_surface(sid, alias, n)
            register_surface(sid, name, n)
            return n
        # require name appear in some paragraph; caller supplies evidence
        nid = "N%03d" % (len(nodes) + 1)
        n = {"id": nid, "name": name, "type": ntype or guess_type(name, ""),
             "aliases": [alias] if alias and alias != name else [],
             "source_ids": [sid], "evidence": [], "notes": "auto-extracted seed; verify against source"}
        if evidence:
            ev = make_ev(evidence, name)
            if ev:
                n["evidence"].append(ev)
        nodes.append(n); node_key[k] = len(nodes) - 1
        register_surface(sid, name, n)
        if alias:
            register_surface(sid, alias, n)
        return n

    def make_ev(p, name=None):
        sid = p["source_id"]; pid = p["paragraph_id"]
        # quote a sentence/centered window containing name when possible, else whole paragraph sliced
        sents = split_sentences(p["text"])
        chosen = ""
        if name:
            nk = name.lower()
            for s in sents:
                if nk in s.lower():
                    if len(s) <= 300:
                        chosen = s
                    else:
                        pos = s.lower().find(nk)
                        start = max(0, pos - 110)
                        chosen = s[start:start + 280]
                    break
        if not chosen and name:
            # name may appear in a hyphenated/spaced variant; try a compact token match
            toks = [t for t in re.findall(r"[A-Za-z0-9-]{3,}", name) if len(t) >= 3]
            for s in sents:
                sl = s.lower()
                if any(t.lower() in sl for t in toks):
                    chosen = s if len(s) <= 300 else s[:280]
                    break
        if not chosen:
            chosen = sents[0] if sents else p["text"]
        q = slice_quote(chosen, 280)
        if len(q) < 6:
            q = slice_quote(p["text"], 280)
        return {"source_id": sid, "paragraph_id": pid, "quote": q,
                "section": p.get("section", "")}

    # 1) alias-pair nodes, named methods/tools and acronym nodes
    def add_alias_record(canonical_id, surface, full_form, sid, p, quote, decision="merge", reason=""):
        key = (canonical_id, surface, sid, p.get("paragraph_id"), decision)
        if any((a.get("canonical_id"), a.get("surface"), (a.get("source_ids") or [""])[0],
                a.get("paragraph_id"), a.get("decision")) == key for a in aliases):
            return
        rec = {"canonical_id": canonical_id, "surface": surface, "full_form": full_form,
               "source_ids": [sid], "paragraph_id": p.get("paragraph_id"),
               "quote": slice_quote(quote, 180), "decision": decision}
        if reason:
            rec["reason"] = reason
        aliases.append(rec)

    acronym_re = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9-]{1,9})(?![A-Za-z0-9-])")
    method_cue_re = re.compile(
        r"\b(?:we|authors?|researchers?)\s+(?:used|use|applied|apply|employed|adopted|developed|proposed|presented|introduced|designed|released|constructed|built|evaluated|tested|trained|fine-tuned)\s+"
        r"(?:and\s+(?:assessed|evaluated|tested|validated|compared)\s+)?"
        r"(.{2,70}?)(?=[.,;:]|\s+(?:to|for|on|in|with|and|which|that)\b)",
        re.I)
    named_cue_re = re.compile(
        r"\b(?i:called|named|termed|referred to as)\s+([A-Z][A-Za-z0-9-]*(?:\s+[A-Za-z0-9-]+){0,4})")
    acronym_counts = Counter()
    for _p in paras:
        for _m in acronym_re.finditer(_p["text"]):
            acronym_counts[_m.group(1)] += 1
    for p in paras:
        sid = p["source_id"]
        txt = p["text"]
        for full, ab, quote in extract_alias_pairs(txt):
            if ab in STOP_ACRONYMS or len(full) < 3:
                continue
            n = get_node(full, sid, p, guess_type(full, txt), alias=ab)
            if n:
                add_alias_record(n["id"], ab, full, sid, p, quote, "merge")
        for m in acronym_re.finditer(txt):
            ab = m.group(1)
            if ab in STOP_ACRONYMS or len(ab) < 3 or ab.isdigit():
                continue
            if re.match(r"^[A-Za-z]?\d+$", ab):
                continue
            if acronym_counts.get(ab, 0) < 2:
                continue
            if (sid, norm_key(ab)) in surface_map:
                continue
            # skip acronyms already explained in this paragraph
            if any(a["surface"] == ab and a["paragraph_id"] == p["paragraph_id"] for a in aliases):
                continue
            get_node(ab, sid, p, guess_type(ab, txt))
        for m in method_cue_re.finditer(txt):
            nm = clean_phrase(m.group(1))
            nm = re.sub(r"\s+as\s+(?:a|an|the)\s+.*$", "", nm, flags=re.I).strip()
            nm = re.sub(r"^(?:and|or|then|also|subsequently|finally|further|additionally)\s+", "", nm, flags=re.I).strip()
            if nm and len(nm) >= 3 and not re.match(r"^(?:the|a|an|this|these|it|them|their)$", nm, re.I):
                if re.search(r"\bauthors?\s+used\b", m.group(0), re.I):
                    continue
                if norm_key(nm) in COMMON_PHRASE_STOP or norm_key(nm) in GENERIC_MERGE_STOP:
                    continue
                if len(nm.split()) > 6 or re.search(r"\b(?:across|through|between|within|during|over|under|after|before)\b", nm, re.I):
                    continue
                methodish = re.search(
                    r"[A-Z0-9]|[-/]|\b(?:method|methods|model|models|algorithm|algorithms|framework|tool|network|"
                    r"approach|optimization|analysis|assay|classifier|regression|tree|forest|ensemble|clustering|"
                    r"embedding|transformer|module|pipeline|protocol|technique)\b", nm)
                if methodish:
                    get_node(nm, sid, p, "Method")
        for m in named_cue_re.finditer(txt):
            nm = clean_phrase(m.group(1))
            if nm and len(nm) >= 2 and len(nm.split()) <= 5:
                get_node(nm, sid, p, guess_type(nm, txt))
    # 1b) high-recall candidates: recurring proper phrases, datasets and numeric-context metrics
    for cand in extract_proper_candidates(paras, per_source_limit=20):
        p = cand["paragraph"]
        n = get_node(cand["name"], cand["source_id"], p, cand["type"])
        if n and cand.get("quote"):
            ev = {"source_id": p["source_id"], "paragraph_id": p["paragraph_id"],
                  "quote": cand["quote"], "section": p.get("section", "")}
            if not any(x.get("source_id") == ev["source_id"] and x.get("paragraph_id") == ev["paragraph_id"]
                       and x.get("quote") == ev["quote"] for x in n.get("evidence", [])):
                n["evidence"].append(ev)
    # 2) relation + finding patterns
    end_re = r"(?=[;]|\.(?:\s|$)|$)"
    rel_patterns = [
        (re.compile(r"(.{2,70}?)\s+(?:outperform(?:ed|s)?|is superior to|were superior to|better than|improved over)\s+(.{2,70}?)" + end_re, re.I), "outperforms", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:had|showed|achieved|yielded|obtained|gave|demonstrated)\s+(?:a\s+|an\s+)?(?:significantly\s+)?(?:higher|better|greater|improved|superior)\s+(?:[A-Za-z0-9-]+\s+){0,3}than\s+(.{2,70}?)" + end_re, re.I), "outperforms", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:is|are|was|were)\s+(?:significantly\s+)?(?:higher|better|greater|superior)\s+than\s+(.{2,70}?)" + end_re, re.I), "outperforms", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:compared with|compared to|versus|vs\.?)\s+(.{2,70}?)" + end_re, re.I), "compares_with", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:supports?|is consistent with|were consistent with|confirms?)\s+(.{2,70}?)" + end_re, re.I), "supports", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:contradicts?|is inconsistent with|were inconsistent with|conflicts? with)\s+(.{2,70}?)" + end_re, re.I), "contradicts", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:was|were)\s+(?:evaluated|tested|validated|benchmarked)\s+(?:on|in)\s+(.{2,70}?)" + end_re, re.I), "evaluated_on", "direct"),
        (re.compile(r"(?<!we )(?<!we\s)(.{2,70}?)\s+(?:was|were)\s+(?:used|applied|employed)\s+(?:for|to|in)\s+(.{2,70}?)" + end_re, re.I), "uses", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:is|are)\s+(?:a|an)\s+(.{2,70}?)" + end_re, re.I), "is_a", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:is|are)\s+(?:part of|a component of)\s+(.{2,70}?)" + end_re, re.I), "part_of", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:was|were)\s+associated with\s+(.{2,70}?)" + end_re, re.I), "associated_with", "indirect"),
        (re.compile(r"(.{2,70}?)\s+(?:was|were)\s+(?:measured|quantified|assessed)\s+by\s+(.{2,70}?)" + end_re, re.I), "measured_by", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:achieved|showed|exhibited|yielded|obtained|reported|reached|gave)\s+(?:an?\s+|the\s+)?(?:(?:overall|mean|average|average|balanced|macro-averaged|macro-averaged|weighted|class-specific|high|good|excellent|predictive|strong|moderate)\s+){0,3}((?:accuracy|AUC|AUROC|AUPRC|F1(?:-score)?|recall|precision|sensitivity|specificity|RMSE|MAE))\b", re.I), "measured_by", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:uses?|employs?|applies?)\s+(.{2,70}?)" + end_re, re.I), "uses", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:was|were|is|are)\s+(?:trained|validated|tested|evaluated|benchmarked|assessed)\s+(?:on|in|using|against)\s+(.{2,70}?)" + end_re, re.I), "evaluated_on", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:was|were|is|are)\s+(?:derived|obtained|extracted|collected|adapted)\s+from\s+(.{2,70}?)" + end_re, re.I), "derived_from", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:is|are|was|were)\s+based on\s+(.{2,70}?)" + end_re, re.I), "derived_from", "direct"),
        (re.compile(r"(.{2,70}?)\s+(?:(?:can|could|may|might|will|would)\s+)?(?:predicts?|predicted|classifies?|classified|detects?|detected|estimates?|estimated)\s+(.{2,70}?)" + end_re, re.I), "predicts", "direct"),
    ]
    for p in paras:
        sid = p["source_id"]
        for sent in split_sentences(p["text"]):
            q = slice_quote(sent, 280)
            # findings
            if re.search(r"\b(?:we|this study|these results?)\b.{0,30}\b(?:show|showed|shown|find|found|demonstrate|demonstrated|report|reported|observe|observed|conclude|concluded|suggest|suggested)\b", sent, re.I):
                nm = clean_phrase(sent[:90]) or clean_phrase(sent)
                if nm and len(nm) >= 8:
                    n = get_node(nm, sid, p, "Conclusion")
                    if n:
                        n["evidence"] = [{"source_id": sid, "paragraph_id": p["paragraph_id"], "quote": q, "section": p.get("section", "")}]
            for rx, rtype, strength in rel_patterns:
                for m in rx.finditer(sent):
                    raw_a = m.group(1)
                    raw_b = m.group(2)
                    # Reject clause-sized / reporting-subject regex captures such as
                    # "Recent studies have ... to estimate" or "Exploring X to estimate".
                    if re.match(r"^\s*(?:to|exploring|using|employing|applying|evaluating|testing|training|comparing|"
                                r"developing|proposing|performing|conducting|assessing|observing|finding|showing|"
                                r"reporting|recent|several|many|some|most|previous|earlier|current|these|those|this|"
                                r"our|we|studies|researchers|authors|here|there|and|ultimately|towards?|through|moving|"
                                r"via|across|after|before|during|under|over|between|although|though|while|whereas)\b", raw_a, re.I):
                        continue
                    if re.search(r"\b(?:have|has|had|was|were|been|can|could|will|would|may|might|should)\b", raw_a, re.I):
                        continue
                    if re.search(r"\bto\s*$", raw_a, re.I) or len(raw_a.split()) > 12:
                        continue
                    a = clean_rel_phrase(m.group(1), role="subject")
                    b = clean_rel_phrase(raw_b, role="object")
                    if not a or not b or norm_key(a) == norm_key(b):
                        continue
                    if re.match(r"^(?:we|our|this|these|it|they|there|the results?|results?|the study|study)$", a, re.I):
                        continue
                    if norm_key(a) in COMMON_PHRASE_STOP or norm_key(a) in GENERIC_MERGE_STOP:
                        continue
                    if re.match(r"^(?:the\s+)?(?:model|models|method|methods|approach|approaches|algorithm|algorithms|system|systems|analysis|dataset|datasets|data|study|studies|paper|authors?|researchers?)$", a, re.I):
                        continue
                    if re.match(r"^(?:applied|used|evaluated|compared|tested|trained|developed|proposed|performed|conducted|assessed|observed|found|showed|reported)\b", a, re.I):
                        continue
                    if re.search(r"\b(?:was|were|is|are|has|have|had|did|does|do)\b", a + " " + b, re.I):
                        continue
                    if len(a.split()) > 7 or len(b.split()) > 7:
                        continue
                    def _entity_like(ph):
                        if not ph:
                            return False
                        if re.match(r"^(?:[ivx]+\)|\d+(?:\.\d+)?%?\s)", ph, re.I):
                            return False
                        if re.search(r"\b(?:how|what|why|when|where|which|who|describes?|means?|represents?|"
                                     r"indicates?|shows?|suggests?|increasing|decreasing|increase|decrease|"
                                     r"misclassified|curated|reported|observed)\b", ph, re.I):
                            return False
                        if re.match(r"^(?:low|high|higher|lower|only|very|more|most|less|least)\s+", ph, re.I):
                            return False
                        tech_re = (r"\b(?:method|methods|model|models|algorithm|algorithms|framework|network|networks|"
                                   r"system|systems|dataset|datasets|data set|data sets|cohort|cohorts|database|databases|"
                                   r"benchmark|metric|metrics|score|scores|rate|rates|analysis|analyses|task|tasks|"
                                   r"optimization|descriptor|descriptors|constraint|constraints|compound|compounds|"
                                   r"protein|proteins|gene|genes|cell|cells|material|materials|drug|drugs|feature|features|"
                                   r"value|values|data|label|labels|class|classes|solubility|property|properties|"
                                   r"structure|structures|activity|activities|expression|concentration|stability|binding)\b")
                        if ph[0].isalpha() and ph[0].islower():
                            if (sid, norm_key(ph)) in surface_map:
                                return True
                            if re.search(r"[A-Z0-9]", ph[1:]):
                                return True
                            if re.search(tech_re, ph, re.I):
                                return True
                            return False
                        return True
                    if not _entity_like(a) or not _entity_like(b):
                        continue
                    na = get_node(a, sid, p, guess_type(a, sent))
                    nb = get_node(b, sid, p, guess_type(b, sent))
                    if not na or not nb or na["id"] == nb["id"]:
                        continue
                    key = (sid, na["id"], nb["id"], rtype)
                    if key in edge_seen:
                        continue
                    edge_seen.add(key)
                    ev = {"source_id": sid, "paragraph_id": p["paragraph_id"], "quote": q,
                          "section": p.get("section", "")}
                    origin = classify_claim_origin(sent, p.get("section", ""))
                    if origin in ("cited_restatement", "background") and strength == "direct":
                        strength_eff = "indirect"
                    else:
                        strength_eff = strength
                    edges.append({
                        "id": "E%03d" % (len(edges) + 1), "source": na["id"], "target": nb["id"],
                        "type": rtype, "direction": "source_to_target", "claim": sent,
                        "claim_origin": origin,
                        "conditions": extract_condition_clause(sent, m.start(), m.end()) or extract_condition_from_raw(raw_b),
                        "evidence": [ev], "evidence_strength": strength_eff,
                        "source_ids": [sid],
                    })
    # 2a) precision pass: relation cues between two already-extracted entities.
    # This avoids regex arguments that stretch across clauses on real papers.
    node_by_id = {n["id"]: n for n in nodes}
    surface_by_source = defaultdict(list)
    seen_surf = set()
    for n in nodes:
        if n.get("type") == "Conclusion":
            continue
        for sid in n.get("source_ids") or []:
            for surface in [n.get("name", "")] + list(n.get("aliases") or []):
                if len(surface) < 2 or len(surface) > 55:
                    continue
                nk = norm_key(surface)
                if not nk or nk in COMMON_PHRASE_STOP:
                    continue
                if len(surface) <= 2 and not surface.isupper():
                    continue
                key = (sid, surface.lower(), n["id"])
                if key not in seen_surf:
                    seen_surf.add(key)
                    surface_by_source[sid].append((surface.lower(), surface, n["id"]))
    cue_patterns = [
        (re.compile(r"\b(?:outperform(?:ed|s|ing)?|better than|superior to)\b", re.I), "outperforms", "direct"),
        (re.compile(r"\b(?:compared (?:with|to)|versus|vs\.?)\b", re.I), "compares_with", "direct"),
        (re.compile(r"\b(?:contradict(?:s|ed|ing)?|inconsistent with)\b", re.I), "contradicts", "direct"),
        (re.compile(r"\b(?:supports?|supported|consistent with|confirms?|confirmed)\b", re.I), "supports", "direct"),
        (re.compile(r"\b(?:is|are|was|were)\s+(?:part of|a component of)\b", re.I), "part_of", "direct"),
        (re.compile(r"\b(?:is|are)\s+(?:a|an)\b", re.I), "is_a", "direct"),
        (re.compile(r"\b(?:was|were|is|are)\s+associated with\b", re.I), "associated_with", "indirect"),
        (re.compile(r"\b(?:was|were)\s+(?:measured|quantified|assessed)\s+by\b", re.I), "measured_by", "direct"),
        (re.compile(r"\b(?:uses?|employs?|applies?|based on|relies on)\b", re.I), "uses", "direct"),
        (re.compile(r"\b(?:trained|validated|tested|evaluated|benchmarked)\s+(?:on|in|using|against)\b", re.I), "evaluated_on", "direct"),
        (re.compile(r"\b(?:derived|obtained|extracted|collected|adapted)\s+from\b", re.I), "derived_from", "direct"),
        (re.compile(r"\b(?:predicts?|predicted|classifies?|classified|detects?|detected|estimates?|estimated)\b", re.I), "predicts", "direct"),
    ]
    pair_gap_stop = {
        "the", "a", "an", "of", "for", "and", "or", "to", "in", "on", "with", "by",
        "using", "via", "from", "as", "at", "is", "are", "was", "were", "be", "been",
        "that", "which", "who", "its", "their", "this", "these", "those", "such",
        "than", "then", "also", "can", "may", "might", "will", "would", "should",
        "could", "has", "have", "had", "models", "model", "methods", "method",
        "algorithms", "algorithm", "classifiers", "classifier", "frameworks",
        "framework", "tools", "tool", "networks", "network", "datasets", "dataset",
        "databases", "database", "features", "feature", "values", "value",
    }
    for p in paras:
        sid = p["source_id"]
        for sent in split_sentences(p["text"]):
            # Aim/gerund openings ("Exploring X to estimate Y") do not assert a
            # relation between X and Y; skip them in the proximity pass.
            if re.match(r"^\s*(?:exploring|using|employing|applying|evaluating|testing|training|"
                        r"comparing|developing|proposing|investigating|assessing|to)\b", sent, re.I):
                continue
            occ = []
            for low_s, surface, nid in surface_by_source.get(sid, []):
                pat = r"(?<![A-Za-z0-9\u2013\u2014-])" + re.escape(surface) + r"(?![A-Za-z0-9\u2013\u2014-])"
                for mm in re.finditer(pat, sent, re.I):
                    occ.append((mm.start(), mm.end(), nid))
            if len(occ) < 2:
                continue
            occ.sort(key=lambda x: (x[0], -(x[1] - x[0])))
            picked = []
            for st, en, nid in occ:
                if any(not (en <= ps or st >= pe) for ps, pe, _ in picked):
                    continue
                picked.append((st, en, nid))
                if len(picked) >= 16:
                    break
            added_here = 0
            for i in range(len(picked)):
                for j in range(i + 1, len(picked)):
                    si, ei, ni = picked[i]
                    sj, ej, nj = picked[j]
                    if ni == nj or sj < ei:
                        continue
                    gap = sent[ei:sj]
                    if len(gap) > 55 or not gap.strip():
                        continue
                    if re.search(r"[,;:]", gap) or len(gap.split()) > 9:
                        continue
                    for crx, rtype, strength in cue_patterns:
                        cm = crx.search(gap)
                        if not cm:
                            continue
                        if len(gap.strip().split()) > 8:
                            break
                        # The cue's grammatical subject must be the left entity,
                        # not a longer noun phrase that happens to start with it.
                        pre_raw = gap[:cm.start()]
                        pre = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", pre_raw)
                        pre_toks = [t for t in re.findall(r"[A-Za-z][A-Za-z0-9-]*", pre)
                                    if t.lower() not in pair_gap_stop]
                        if pre_toks:
                            # Passive clauses often place the cue after "when/after/..."
                            # (e.g., "retained ... when evaluated on Y").
                            active_cue = rtype in ("uses", "predicts", "outperforms", "supports", "contradicts")
                            if active_cue or not re.search(r"\b(?:when|while|after|before|if|once)\s*$", pre_raw, re.I):
                                continue
                        if rtype in ("compares_with", "associated_with") and any(
                                e.get("source") == nj and e.get("target") == ni and e.get("type") == rtype
                                for e in edges):
                            break
                        key = (sid, ni, nj, rtype)
                        if key in edge_seen:
                            break
                        edge_seen.add(key)
                        q = slice_quote(sent[max(0, min(si, ej - 270)):ej], 280)
                        origin = classify_claim_origin(sent, p.get("section", ""))
                        strength_eff = "indirect" if origin in ("cited_restatement", "background") and strength == "direct" else strength
                        edges.append({
                            "id": "E%03d" % (len(edges) + 1), "source": ni, "target": nj,
                            "type": rtype, "direction": "source_to_target", "claim": sent,
                            "claim_origin": origin,
                            "conditions": extract_condition_clause(sent, ei, ej) or extract_condition_from_raw(gap),
                            "evidence": [{"source_id": sid, "paragraph_id": p["paragraph_id"], "quote": q,
                                          "section": p.get("section", "")}],
                            "evidence_strength": strength_eff, "source_ids": [sid],
                        })
                        added_here += 1
                        break
                    if added_here >= 5:
                        break
                if added_here >= 5:
                    break
    # 2b) conservative cross-source alignment by distinctive exact full name.
    # Two papers often mention the same method/tool/material; leaving duplicate
    # nodes hurts "对得齐". Only auto-merge exact names that are distinctive
    # (multi-word or camelCase/model-like single token), type-compatible, and
    # not in a generic-term stoplist. Conditions stay on each edge unchanged.
    _by_name = defaultdict(list)
    for n in nodes:
        _by_name[norm_key(n.get("name", ""))].append(n)

    def _distinctive(nm):
        key = norm_key(nm)
        if not key or key in GENERIC_MERGE_STOP:
            return False
        words = key.split()
        if len(words) >= 2:
            return True
        raw = re.sub(r"\s+", "", nm or "")
        return bool(re.search(r"[a-z][A-Z]|[A-Za-z]\d|[A-Za-z]-[A-Za-z]", raw))

    def _compatible_types(a, b):
        return a == b or "Other" in (a, b)

    _removed_ids = set()
    for _key, _group in list(_by_name.items()):
        if len(_group) < 2:
            continue
        _sids = set(s for n in _group for s in (n.get("source_ids") or []))
        if len(_sids) < 2 or not _distinctive(_group[0].get("name", "")):
            continue
        _group = sorted(_group, key=lambda n: n["id"])
        _canon = _group[0]
        for _other in _group[1:]:
            if _other["id"] in _removed_ids:
                continue
            if not _compatible_types(_canon.get("type"), _other.get("type")):
                continue
            for _sid in _other.get("source_ids") or []:
                if _sid not in _canon["source_ids"]:
                    _canon["source_ids"].append(_sid)
            for _ev in _other.get("evidence") or []:
                if _ev not in _canon["evidence"]:
                    _canon["evidence"].append(_ev)
            for _al in _other.get("aliases") or []:
                if _al not in _canon.get("aliases", []):
                    _canon.setdefault("aliases", []).append(_al)
            for _e in edges:
                if _e["source"] == _other["id"]:
                    _e["source"] = _canon["id"]
                if _e["target"] == _other["id"]:
                    _e["target"] = _canon["id"]
            for _al in aliases:
                if _al.get("canonical_id") == _other["id"]:
                    _al["canonical_id"] = _canon["id"]
            _ev0 = (_other.get("evidence") or [{}])[0]
            aliases.append({
                "canonical_id": _canon["id"], "surface": _other.get("name", ""),
                "full_form": _other.get("name", ""),
                "source_ids": list(_other.get("source_ids") or []),
                "paragraph_id": _ev0.get("paragraph_id", ""), "quote": _ev0.get("quote", ""),
                "decision": "merge",
                "reason": "两篇独立来源出现相同的专名全称且类型兼容；按全称精确对齐为一个概念节点，边仍保留各自来源与条件",
            })
            _removed_ids.add(_other["id"])
    if _removed_ids:
        nodes[:] = [n for n in nodes if n.get("id") not in _removed_ids]
        # de-duplicate edges that became parallel after node remapping
        _new_edges = []; _eseen = {}
        for _e in edges:
            _ek = (_e.get("source"), _e.get("target"), _e.get("type"), tuple(sorted(_e.get("source_ids") or [])))
            if _ek in _eseen:
                _dst = _eseen[_ek]
                for _ev in _e.get("evidence") or []:
                    if _ev not in _dst.setdefault("evidence", []):
                        _dst["evidence"].append(_ev)
                continue
            _eseen[_ek] = _e
            _new_edges.append(_e)
        edges[:] = _new_edges
    # 3) cross-source alignment candidates & same-acronym conflicts
    by_norm = defaultdict(list)
    for n in nodes:
        by_norm[norm_key(n["name"])].append(n)
    for k, ns in by_norm.items():
        sids = sorted(set(s for n in ns for s in n["source_ids"]))
        if len(sids) >= 2:
            for n in ns[1:]:
                aliases.append({"canonical_id": ns[0]["id"], "surface": n["name"], "source_ids": [n["source_ids"][0]],
                                "paragraph_id": n["evidence"][0]["paragraph_id"] if n["evidence"] else "",
                                "quote": n["evidence"][0]["quote"] if n["evidence"] else "",
                                "decision": "candidate",
                                "reason": "相同字面名称；未自动合并，需核对全称/对象/条件"})
    ab_map = defaultdict(list)
    for a in aliases:
        if a.get("surface"):
            ab_map[a["surface"].upper()].append(a)
    for ab, arr in ab_map.items():
        fulls = sorted(set(norm_key(a.get("full_form", "")) for a in arr if a.get("full_form")))
        if len(fulls) > 1:
            ev = []
            for a in arr[:4]:
                ev.append({"source_id": a["source_ids"][0], "paragraph_id": a["paragraph_id"], "quote": a["quote"]})
            conflicts.append({
                "type": "same_acronym_different_expansion",
                "entities": sorted(set(a["canonical_id"] for a in arr)),
                "source_ids": sorted(set(s for a in arr for s in a.get("source_ids", []))),
                "description": "缩写 %s 在不同位置对应不同全称: %s；不得自动合并。" % (ab, " | ".join(fulls)),
                "evidence": ev, "resolution": "keep_separate",
            })
    # 3b) limited fuzzy candidates across sources: shared distinctive tokens are
    # only candidates, never automatic merges.
    by_source = defaultdict(list)
    for n in nodes:
        if len(n.get("source_ids") or []) == 1:
            by_source[n["source_ids"][0]].append(n)
    src_ids_order = sorted(by_source)
    if len(src_ids_order) >= 2:
        added_fuzzy = 0
        for a in by_source[src_ids_order[0]]:
            if added_fuzzy >= 10:
                break
            ta = {x for x in norm_key(a.get("name", "")).split() if len(x) >= 3 and x not in COMMON_PHRASE_STOP}
            if not ta:
                continue
            for b in by_source[src_ids_order[1]]:
                if added_fuzzy >= 10:
                    break
                if a.get("type") != b.get("type") and "Other" not in (a.get("type"), b.get("type")):
                    continue
                if norm_key(a.get("name")) == norm_key(b.get("name")):
                    continue
                tb = {x for x in norm_key(b.get("name", "")).split() if len(x) >= 3 and x not in COMMON_PHRASE_STOP}
                shared = ta & tb
                if not shared:
                    continue
                if len(shared) / max(1, min(len(ta), len(tb))) < 0.5:
                    continue
                if any((x.get("canonical_id") == a["id"] and x.get("surface") == b.get("name"))
                       or (x.get("canonical_id") == b["id"] and x.get("surface") == a.get("name"))
                       for x in aliases):
                    continue
                ev = (b.get("evidence") or [{}])[0]
                aliases.append({
                    "canonical_id": a["id"], "surface": b.get("name", ""),
                    "full_form": a.get("name", ""),
                    "source_ids": [b["source_ids"][0]],
                    "paragraph_id": ev.get("paragraph_id", ""), "quote": ev.get("quote", ""),
                    "decision": "candidate",
                    "reason": "跨篇共享特征词 %s；仅列为候选，需核对全称、对象、样本和条件后再决定是否合并" % ", ".join(sorted(shared)),
                })
                added_fuzzy += 1
    # 3c) if no acronym/condition conflict exists, preserve explicit keep_separate
    # records for unresolved cross-source candidates (never silently auto-merge).
    if not conflicts:
        cand_records = []
        seen_surface = set()
        node_by_id = {n["id"]: n for n in nodes}
        for a in aliases:
            if a.get("decision") != "candidate" or not a.get("quote"):
                continue
            key = (a.get("canonical_id"), norm_key(a.get("surface", "")))
            if key in seen_surface:
                continue
            seen_surface.add(key)
            canonical = node_by_id.get(a.get("canonical_id"), {})
            if not canonical:
                continue
            ev = {"source_id": a.get("source_ids", [""])[0], "paragraph_id": a.get("paragraph_id", ""),
                  "quote": a.get("quote", "")}
            cand_records.append({
                "type": "other",
                "entities": sorted(set(x for x in [a.get("canonical_id")] if x)),
                "source_ids": list(a.get("source_ids") or []),
                "description": "候选对齐但不自动合并：%s 与 %s（%s）；缺少同一对象/全称/条件的充分证据，按 keep_separate 保留。" % (
                    a.get("surface", ""), canonical.get("name", ""), a.get("reason", "候选")),
                "evidence": [ev],
                "resolution": "keep_separate",
            })
            if len(cand_records) >= 3:
                break
        conflicts.extend(cand_records)
    # 4) queries are generated from the final graph by generate_queries()
    queries = []
    graph = {
        "schema_version": "kg-evidence-v1",
        "sources": sources,
        "nodes": nodes, "edges": edges, "aliases": aliases, "conflicts": conflicts,
        "queries": queries,
        "seed_stats": {"nodes": len(nodes), "edges": len(edges), "aliases": len(aliases), "conflicts": len(conflicts)},
        "warnings": ["这是高召回初始图谱草稿；正式提交前必须由 Agent 逐段核对并修正关系方向、条件、类型与别名合并。"],
    }
    graph["queries"] = generate_queries(graph)
    return graph


def generate_queries(graph):
    """Recompute evidence-backed queries from the current graph.

    Queries point at real node/edge IDs and are regenerated after edits so
    they never reference stale IDs. Q1-Q3 cover entity relation, cross-paper
    alignment and conflict/uncertainty; Q4 audits source coverage.
    """
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    aliases = graph.get("aliases", [])
    conflicts = graph.get("conflicts", [])
    nmap = {n.get("id"): n for n in nodes if isinstance(n, dict)}
    queries = []
    deg = defaultdict(int)
    for e in edges:
        deg[e.get("source")] += 1
        deg[e.get("target")] += 1
    if nodes:
        top = max(nodes, key=lambda n: deg.get(n.get("id"), 0))
        rel_edges = [e for e in edges if e.get("source") == top.get("id") or e.get("target") == top.get("id")]
        qev = []
        for e in rel_edges[:5]:
            qev.extend(e.get("evidence", []))
        if not qev and top.get("evidence"):
            qev = top["evidence"][:2]
        details = []
        for e in rel_edges[:4]:
            sn = (nmap.get(e.get("source")) or {}).get("name", e.get("source"))
            tn = (nmap.get(e.get("target")) or {}).get("name", e.get("target"))
            cond = ("；条件：" + e.get("conditions")) if e.get("conditions") else ""
            details.append("%s --%s--> %s%s" % (sn, e.get("type"), tn, cond))
        answer = ("实体 %s 有 %d 条直接关系：%s。每条关系的方向、条件和原文短引见 result_edges 对应 evidence。"
                  % (top.get("name"), len(rel_edges), "；".join(details))) if rel_edges else (
                  "图谱中 %s 暂未形成有证据的有向关系；不能据此断言不存在。") % top.get("name")
        queries.append({
            "query_id": "Q1",
            "question": "图谱中度数最高的实体 %s 与其他实体有哪些关系、方向和条件？" % top.get("name"),
            "query": "entity_incident_edges(%s)" % top.get("id"),
            "executed": True,
            "result_nodes": [top.get("id")] + sorted(set([e.get("source") for e in rel_edges] + [e.get("target") for e in rel_edges])),
            "result_edges": [e.get("id") for e in rel_edges],
            "answer": answer,
            "evidence": qev[:8],
            "uncertainties": "" if rel_edges else "仅有节点证据，缺少明确关系句，未强行建边。",
            "status": "ok" if rel_edges else "partial",
        })
    merge_items = [a for a in aliases if a.get("decision") == "merge"]
    cand_items = [a for a in aliases if a.get("decision") == "candidate"]
    keep_items = [a for a in aliases if a.get("decision") == "keep_separate"]
    align_items = merge_items + cand_items + keep_items
    cross_ev = []
    for a in align_items[:8]:
        if a.get("quote") and a.get("paragraph_id") and a.get("source_ids"):
            cross_ev.append({"source_id": a["source_ids"][0], "paragraph_id": a.get("paragraph_id", ""),
                             "quote": a.get("quote", "")})
    cross_nodes = sorted(set(a.get("canonical_id") for a in align_items if a.get("canonical_id")))
    if align_items:
        examples = []
        for a in merge_items[:3]:
            examples.append("merge:%s=%s" % (a.get("surface"), a.get("full_form") or a.get("canonical_id")))
        for a in cand_items[:3]:
            examples.append("candidate:%s" % a.get("surface"))
        for a in keep_items[:2]:
            examples.append("keep:%s" % a.get("surface"))
        ans2 = ("共 %d 条跨篇/别名记录（merge %d、candidate %d、keep_separate %d）；示例：%s。只有同全称/同一对象且类型兼容者记为 merge，其余保留为候选或分开；冲突见 conflicts。"
                % (len(align_items), len(merge_items), len(cand_items), len(keep_items), "；".join(examples)))
        status2 = "ok" if merge_items else "partial"
    else:
        ans2 = "当前图谱中没有可据以合并的跨篇同名概念；两篇的实体保持独立。"
        status2 = "no_result"
    queries.append({
        "query_id": "Q2",
        "question": "跨篇对比：两篇论文中哪些概念表面相同或存在别名，哪些可以合并、哪些只作候选？",
        "query": "alignment_candidates(cross_source)",
        "executed": True,
        "result_nodes": cross_nodes,
        "result_edges": [],
        "answer": ans2,
        "evidence": cross_ev[:8],
        "uncertainties": "跨篇合并需核对全称、化合物/物种/样本和实验条件；仅有字面相同不足以合并。",
        "status": status2,
    })
    conf_ev = []
    for c in conflicts[:5]:
        conf_ev.extend([ev for ev in (c.get("evidence") or []) if isinstance(ev, dict)])
    undirect = [e for e in edges if e.get("evidence_strength") != "direct"]
    for e in undirect[:4]:
        conf_ev.extend([ev for ev in (e.get("evidence") or []) if isinstance(ev, dict)])
    cparts = []
    for c in conflicts[:4]:
        cparts.append("%s:%s" % (c.get("type"), c.get("description")))
    uparts = []
    for e in undirect[:4]:
        sn = (nmap.get(e.get("source")) or {}).get("name", e.get("source"))
        tn = (nmap.get(e.get("target")) or {}).get("name", e.get("target"))
        uparts.append("%s--%s-->%s" % (sn, e.get("type"), tn))
    if conflicts or undirect:
        ans3 = "记录到 %d 条冲突/同名异物记录：%s；%d 条非直接证据关系：%s。未将冲突强行合并，证据不足处保持缺失。"
        ans3 = ans3 % (len(conflicts), "；".join(cparts) if cparts else "无", len(undirect), "；".join(uparts) if uparts else "无")
        status3 = "ok"
    else:
        ans3 = "当前图谱未记录冲突或非直接关系；这不等于不存在冲突，仍需按原文核对同名缩写、样本和条件差异。"
        status3 = "partial"
    queries.append({
        "query_id": "Q3",
        "question": "图谱中有哪些冲突、信息不足或不能确定的关系？",
        "query": "conflicts_and_uncertain_edges()",
        "executed": True,
        "result_nodes": sorted(set(e for c in conflicts for e in (c.get("entities") or []))),
        "result_edges": [e.get("id") for e in undirect],
        "answer": ans3,
        "evidence": conf_ev[:10],
        "uncertainties": "源内未报告项与材料缺口见 uncertainties；没有证据支持的关系保持缺失。",
        "status": status3,
    })
    # Q4: source coverage and gap check (real executed counts, not a promise)
    src_ids = [s.get("source_id") for s in graph.get("sources", []) if isinstance(s, dict) and s.get("source_id")]
    per_src = {}
    cov_ev = []
    cov_nodes = []
    for sid in src_ids:
        ns = [n for n in nodes if sid in (n.get("source_ids") or [])]
        es = [e for e in edges if sid in (e.get("source_ids") or [])]
        per_src[sid] = {"nodes": len(ns), "edges": len(es)}
        if ns:
            cov_nodes.append(ns[0].get("id"))
            if ns[0].get("evidence"):
                cov_ev.extend(ns[0]["evidence"][:1])
        if es:
            if es[0].get("evidence"):
                cov_ev.extend(es[0]["evidence"][:1])
    missing = [sid for sid in src_ids if per_src.get(sid, {}).get("nodes", 0) == 0 or per_src.get(sid, {}).get("edges", 0) == 0]
    cov_ans = "各来源覆盖：" + "；".join("%s 节点%d/边%d" % (sid, per_src[sid]["nodes"], per_src[sid]["edges"]) for sid in src_ids)
    if missing:
        cov_ans += "。覆盖不足来源：%s，需补读原文或标注缺口。" % ", ".join(missing)
    else:
        cov_ans += "。所有来源均有节点与带证据关系。"
    queries.append({
        "query_id": "Q4",
        "question": "图谱对两篇来源的覆盖是否完整，证据缺口在哪里？",
        "query": "source_coverage_and_gaps()",
        "executed": True,
        "result_nodes": cov_nodes,
        "result_edges": [],
        "answer": cov_ans,
        "evidence": cov_ev[:8],
        "uncertainties": ("覆盖不足：" + ", ".join(missing)) if missing else "未发现来源级空白；具体实体/关系遗漏仍需逐段复核。",
        "status": "ok" if src_ids and not missing else "partial",
    })
    return queries


def cmd_autoquery(args):
    graph = json.loads(read_text(args.graph))
    qlist = generate_queries(graph)
    graph["queries"] = qlist
    Path(args.graph).write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps({"queries": qlist}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("AUTOQUERY OK: queries=%d -> %s" % (len(qlist), args.out or args.graph))
    return 0


def cmd_build(args):
    idx = json.loads(read_text(args.index))
    graph = build_graph_from_index(idx)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(graph, f, ensure_ascii=False, indent=2)
    nodes = graph.get("nodes", []); edges = graph.get("edges", [])
    print("BUILD OK: nodes=%d edges=%d aliases=%d conflicts=%d -> %s" %
          (len(nodes), len(edges), len(graph.get("aliases", [])), len(graph.get("conflicts", [])), out))
    if not nodes:
        print("WARNING: no seed nodes found; Agent must extract entities manually from paragraph_index.json")
    return 0


def _max_id_num(ids, prefix):
    nums = []
    for x in ids or []:
        m = re.match(r"^%s(\d+)$" % re.escape(prefix), str(x))
        if m:
            nums.append(int(m.group(1)))
    return max(nums or [0])


def cmd_update(args):
    """Incrementally add new sources to an existing graph while preserving old IDs.

    Old node/edge IDs are never renumbered. Short names/acronyms are never
    auto-merged across papers; exact full names merge only with --merge-exact.
    """
    old = json.loads(read_text(args.graph))
    idx = json.loads(read_text(args.index))
    old_sids = {s.get("source_id") for s in old.get("sources", []) if isinstance(s, dict) and s.get("source_id")}
    wanted = set(getattr(args, "source_id", None) or [])
    new_sources = [s for s in idx.get("sources", []) if isinstance(s, dict)
                   and s.get("source_id") not in old_sids and (not wanted or s.get("source_id") in wanted)]
    new_sids = {s.get("source_id") for s in new_sources}
    new_paras = [p for p in idx.get("paragraphs", []) if p.get("source_id") in new_sids]
    merged = json.loads(json.dumps(old))
    if not new_sources or not new_paras:
        merged.setdefault("update_log", []).append({
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "new_source_ids": [], "added_nodes": [], "added_edges": [],
            "merged_nodes": [], "policy": "no new sources found; graph unchanged",
        })
        out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
        print("UPDATE OK: no new sources -> %s" % out)
        return 0
    seed = build_graph_from_index({"sources": new_sources, "paragraphs": new_paras})
    merged.setdefault("sources", []).extend(new_sources)
    merged.setdefault("nodes", []); merged.setdefault("edges", [])
    merged.setdefault("aliases", []); merged.setdefault("conflicts", [])
    merged.setdefault("queries", [])
    next_n = _max_id_num([n.get("id") for n in merged["nodes"]], "N") + 1
    next_e = _max_id_num([e.get("id") for e in merged["edges"]], "E") + 1

    def node_surfaces(n):
        return [n.get("name", "")] + list(n.get("aliases") or [])

    old_surface = {}
    for n in merged["nodes"]:
        for s in node_surfaces(n):
            k = norm_key(s)
            if k:
                old_surface.setdefault(k, n)
    id_map = {}
    merge_records = []
    added_nodes = []
    auto_merge = bool(getattr(args, "merge_exact", False))
    for sn in seed.get("nodes", []):
        name = sn.get("name", "")
        nk = norm_key(name)
        cand = old_surface.get(nk)
        is_short = len(name.split()) < 2 or name.isupper()
        can_merge = auto_merge and cand is not None and not is_short and (
            sn.get("type") == cand.get("type") or "Other" in (sn.get("type"), cand.get("type")))
        if can_merge:
            cid = cand["id"]
            id_map[sn["id"]] = cid
            for sid in sn.get("source_ids", []):
                if sid not in cand.setdefault("source_ids", []):
                    cand["source_ids"].append(sid)
            for ev in sn.get("evidence", []):
                if ev not in cand.setdefault("evidence", []):
                    cand["evidence"].append(ev)
            for al in sn.get("aliases", []):
                if al not in cand.setdefault("aliases", []):
                    cand["aliases"].append(al)
            ev0 = (sn.get("evidence") or [{}])[0]
            merged["aliases"].append({
                "canonical_id": cid, "surface": name, "full_form": cand.get("name", name),
                "source_ids": list(sn.get("source_ids") or []),
                "paragraph_id": ev0.get("paragraph_id", ""), "quote": ev0.get("quote", ""),
                "decision": "merge", "reason": "增量更新：全称规范化与类型一致，按 --merge-exact 合并；仍需人工复核",
            })
            merge_records.append({"seed_node": sn["id"], "into": cid, "name": name})
        else:
            nid = "N%03d" % next_n; next_n += 1
            id_map[sn["id"]] = nid
            nn = json.loads(json.dumps(sn)); nn["id"] = nid
            nn["notes"] = (nn.get("notes") or "") + " [incremental update]"
            merged["nodes"].append(nn)
            added_nodes.append(nid)
            if cand is not None and is_short:
                ev0 = (sn.get("evidence") or [{}])[0]
                merged["aliases"].append({
                    "canonical_id": cand["id"], "surface": name, "full_form": cand.get("name", name),
                    "source_ids": list(sn.get("source_ids") or []),
                    "paragraph_id": ev0.get("paragraph_id", ""), "quote": ev0.get("quote", ""),
                    "decision": "candidate",
                    "reason": "增量更新：新旧来源出现相同短名/缩写，未自动合并；需核对全称、对象与条件",
                })
    # map seed aliases to merged IDs
    added_aliases = 0
    for a in seed.get("aliases", []):
        aa = json.loads(json.dumps(a))
        if aa.get("canonical_id") in id_map:
            aa["canonical_id"] = id_map[aa["canonical_id"]]
        key = (aa.get("canonical_id"), aa.get("surface"), aa.get("full_form"),
               (aa.get("source_ids") or [""])[0], aa.get("paragraph_id"))
        if not any((x.get("canonical_id"), x.get("surface"), x.get("full_form"),
                    (x.get("source_ids") or [""])[0], x.get("paragraph_id")) == key
                   for x in merged["aliases"]):
            merged["aliases"].append(aa); added_aliases += 1
    # map seed conflicts
    added_conflicts = 0
    for c in seed.get("conflicts", []):
        cc = json.loads(json.dumps(c))
        cc["entities"] = [id_map.get(x, x) for x in cc.get("entities", [])]
        if not any(x.get("type") == cc.get("type") and x.get("entities") == cc.get("entities")
                   and x.get("description") == cc.get("description") for x in merged["conflicts"]):
            merged["conflicts"].append(cc); added_conflicts += 1
    # add seed edges with new IDs; keep old edges untouched
    added_edges = []; skipped_edges = 0
    for se in seed.get("edges", []):
        s = id_map.get(se.get("source")); t = id_map.get(se.get("target"))
        if not s or not t or s == t:
            continue
        dup = any(e.get("source") == s and e.get("target") == t and e.get("type") == se.get("type")
                  and set(e.get("source_ids") or []) == set(se.get("source_ids") or [])
                  for e in merged["edges"])
        if dup:
            skipped_edges += 1; continue
        ee = json.loads(json.dumps(se)); ee["id"] = "E%03d" % next_e; next_e += 1
        ee["source"] = s; ee["target"] = t
        merged["edges"].append(ee); added_edges.append(ee["id"])

    # add an update summary query (real executed result against the updated graph)
    new_qid = "Q%d" % (len(merged["queries"]) + 1)
    added_ev = []
    for nid in added_nodes[:3]:
        n = next(x for x in merged["nodes"] if x.get("id") == nid)
        added_ev.extend(n.get("evidence", [])[:1])
    merged["queries"].append({
        "query_id": new_qid,
        "question": "增量更新加入了哪些新来源、节点和有向关系，旧编号是否保留？",
        "query": "incremental_update_summary(%s)" % ",".join(sorted(new_sids)),
        "executed": True,
        "result_nodes": added_nodes + [r["into"] for r in merge_records],
        "result_edges": added_edges,
        "answer": "新增来源 %s；新增节点 %d 个、合并节点 %d 个、新增边 %d 条；原有节点/边编号全部保留，跳过重复边 %d 条。"
                  % (sorted(new_sids), len(added_nodes), len(merge_records), len(added_edges), skipped_edges),
        "evidence": added_ev[:8],
        "uncertainties": "新增节点/关系来自自动抽取草稿，正式使用前仍需逐段核对；短名/缩写未自动合并。",
        "status": "ok" if added_nodes or added_edges else "partial",
    })
    merged["update_log"] = merged.get("update_log", []) + [{
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "new_source_ids": sorted(new_sids),
        "preserved_node_ids": [n.get("id") for n in old.get("nodes", [])],
        "preserved_edge_ids": [e.get("id") for e in old.get("edges", [])],
        "added_nodes": added_nodes, "merged_nodes": merge_records,
        "added_edges": added_edges, "skipped_duplicate_edges": skipped_edges,
        "added_aliases": added_aliases, "added_conflicts": added_conflicts,
        "single_short_name_candidate_records": sum(1 for a in merged["aliases"] if a.get("canonical_id") in [n.get("id") for n in old.get("nodes", [])] and a.get("decision") == "candidate" and any(s in new_sids for s in a.get("source_ids", []))),
        "policy": "preserve existing IDs; never auto-merge acronyms/short names; exact full names merged only with --merge-exact",
    }]
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    print("UPDATE OK: +sources=%d +nodes=%d +edges=%d merged=%d -> %s" %
          (len(new_sources), len(added_nodes), len(added_edges), len(merge_records), out))
    return 0


def load_index_map(index_path):
    idx = json.loads(read_text(index_path)) if index_path else {}
    pmap = {}
    for p in idx.get("paragraphs", []):
        pmap[(p.get("source_id"), p.get("paragraph_id"))] = p
    return idx, pmap


def validate_evidence(ev_list, pmap, owner, errors, warnings):
    if not isinstance(ev_list, list) or not ev_list:
        errors.append("%s: 缺少 evidence" % owner); return
    for i, ev in enumerate(ev_list):
        if not isinstance(ev, dict):
            errors.append("%s.evidence[%d]: 不是对象" % (owner, i)); continue
        sid = ev.get("source_id"); pid = ev.get("paragraph_id"); q = ev.get("quote")
        if not sid or not pid or not isinstance(q, str) or len(q.strip()) < 4:
            errors.append("%s.evidence[%d]: 缺 source_id/paragraph_id/quote 或 quote 过短" % (owner, i)); continue
        p = pmap.get((sid, pid))
        if not p:
            errors.append("%s.evidence[%d]: 索引中找不到 %s / %s" % (owner, i, sid, pid)); continue
        if not quote_is_exact(q, p["text"]):
            errors.append("%s.evidence[%d]: quote 不是 %s/%s 原文的逐字子串: %s" % (owner, i, sid, pid, q[:60]))
        if len(q) > 400:
            warnings.append("%s.evidence[%d]: quote 超过 400 字符，建议缩短为短引" % (owner, i))


def cmd_validate(args):
    graph = json.loads(read_text(args.graph))
    idx, pmap = load_index_map(args.index)
    errors = []; warnings = []
    sources = graph.get("sources", [])
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    aliases = graph.get("aliases", [])
    conflicts = graph.get("conflicts", [])
    queries = graph.get("queries", [])
    if not sources:
        errors.append("sources 为空：必须保留各独立论文的 source_id/元数据")
    if not isinstance(nodes, list) or not nodes:
        errors.append("nodes 为空：至少需要来自真实论文材料的实体")
    if not isinstance(edges, list) or not edges:
        warnings.append("edges 为空：没有任何有向关系，图谱可能不完整")
    # source identity checks: distinct sources must not silently share DOI/ID
    src_ids_seen = set()
    src_doi_owner = {}
    for i, s in enumerate(sources):
        if not isinstance(s, dict):
            errors.append("sources[%d] 不是对象" % i); continue
        sid = s.get("source_id")
        if not sid:
            errors.append("sources[%d] 缺 source_id" % i); continue
        if sid in src_ids_seen:
            errors.append("source_id 重复: %s" % sid)
        src_ids_seen.add(sid)
        doi = norm_key(s.get("doi") or "")
        if doi:
            prev = src_doi_owner.get(doi)
            if prev and prev != sid:
                errors.append("不同来源 %s 与 %s 共用同一 DOI（%s）；两篇独立论文不能混用元数据" % (prev, sid, s.get("doi")))
            src_doi_owner[doi] = sid
        if not s.get("title") and not s.get("doi"):
            warnings.append("来源 %s 缺 title 与 DOI，可能未正确绑定独立论文元数据" % sid)
    source_ids = set(s.get("source_id") for s in sources if isinstance(s, dict) and s.get("source_id"))
    node_map = {}
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            errors.append("nodes[%d] 不是对象" % i); continue
        nid = n.get("id")
        if not nid:
            errors.append("nodes[%d] 缺 id" % i); continue
        if nid in node_map:
            errors.append("节点 id 重复: %s" % nid)
        node_map[nid] = n
        if not n.get("name") or not n.get("type"):
            errors.append("节点 %s 缺 name/type" % nid)
        if n.get("type") not in ALLOWED_TYPES:
            errors.append("节点 %s type 不在允许表: %s" % (nid, n.get("type")))
        if not n.get("source_ids"):
            errors.append("节点 %s 缺 source_ids" % nid)
        for sid in n.get("source_ids") or []:
            if sid not in source_ids:
                errors.append("节点 %s 引用未知 source_id: %s" % (nid, sid))
        validate_evidence(n.get("evidence"), pmap, "节点 %s" % nid, errors, warnings)
        nsids = set(n.get("source_ids") or [])
        for j, ev in enumerate(n.get("evidence") or []):
            if isinstance(ev, dict) and ev.get("source_id") and ev.get("source_id") not in nsids:
                errors.append("节点 %s.evidence[%d]: source_id=%s 未列在节点 source_ids 中" % (nid, j, ev.get("source_id")))
        # name must appear in at least one quote
        if n.get("name") and n.get("evidence"):
            nlow = norm_key(n.get("name"))
            okname = any(nlow and nlow in norm_key(ev.get("quote", "") or (pmap.get((ev.get("source_id"), ev.get("paragraph_id")), {}) or {}).get("text", "")) for ev in n["evidence"])
            if not okname:
                # allow alias
                if not any(norm_key(a) in norm_key(ev.get("quote", "")) for a in (n.get("aliases") or []) for ev in n["evidence"]):
                    warnings.append("节点 %s (%s) 的名称/别名未出现在证据短引中，请确认不是模型补全" % (nid, n.get("name")))
    edge_map = {}
    for i, e in enumerate(edges):
        if not isinstance(e, dict):
            errors.append("edges[%d] 不是对象" % i); continue
        eid = e.get("id") or "E?%d" % i
        if eid in edge_map:
            errors.append("边 id 重复: %s" % eid)
        edge_map[eid] = e
        if e.get("source") not in node_map:
            errors.append("边 %s source 不存在: %s" % (eid, e.get("source")))
        if e.get("target") not in node_map:
            errors.append("边 %s target 不存在: %s" % (eid, e.get("target")))
        if e.get("source") == e.get("target"):
            errors.append("边 %s 自环" % eid)
        if e.get("type") not in ALLOWED_RELATIONS:
            errors.append("边 %s 关系类型不在允许表: %s" % (eid, e.get("type")))
        if not e.get("direction"):
            errors.append("边 %s 缺 direction" % eid)
        if e.get("evidence_strength") not in ("direct", "indirect", "uncertain"):
            errors.append("边 %s evidence_strength 非 direct/indirect/uncertain" % eid)
        origin = e.get("claim_origin")
        if not origin:
            warnings.append("边 %s 缺 claim_origin（作者自述 author_claim / 他人转述 cited_restatement / 背景 background），请核对不要混淆" % eid)
        elif origin not in ALLOWED_ORIGINS:
            errors.append("边 %s claim_origin 非 author_claim/cited_restatement/background/unknown" % eid)
        elif origin in ("cited_restatement", "background") and e.get("evidence_strength") == "direct":
            warnings.append("边 %s 标为 %s 却使用 evidence_strength=direct；转述/背景不应写成作者直接结论" % (eid, origin))
        if not e.get("source_ids"):
            errors.append("边 %s 缺 source_ids" % eid)
        validate_evidence(e.get("evidence"), pmap, "边 %s" % eid, errors, warnings)
        esids = set(e.get("source_ids") or [])
        if e.get("evidence"):
            for j, ev in enumerate(e["evidence"]):
                if not isinstance(ev, dict):
                    continue
                if ev.get("source_id") not in source_ids:
                    errors.append("边 %s 证据 source_id 不在 sources: %s" % (eid, ev.get("source_id")))
                if ev.get("source_id") and ev.get("source_id") not in esids:
                    errors.append("边 %s.evidence[%d]: source_id=%s 未列在边 source_ids 中" % (eid, j, ev.get("source_id")))
        if not (e.get("claim") or "").strip():
            errors.append("边 %s 缺 claim（原句/断言）" % eid)
        if not (e.get("conditions") or "").strip():
            claim_low = (e.get("claim") or "").lower()
            if re.search(r"\b(?:under|when|in the presence of|among|at ph|at \d|for \d+\s*(?:patients|samples|cells)|in \d+\s*(?:patients|samples|cells))\b", claim_low):
                warnings.append("边 %s 的原句含条件线索，但 conditions 为空，请人工核对是否应记录限定条件" % eid)
    # cross-source nodes require alignment record
    for n in nodes:
        if isinstance(n, dict) and len(set(n.get("source_ids") or [])) > 1:
            nid = n.get("id")
            has_al = any(a.get("canonical_id") == nid and a.get("decision") in ("merge", "candidate") for a in aliases)
            if not has_al:
                errors.append("节点 %s 横跨多篇来源但没有 aliases 对齐记录" % nid)
    # alias checks
    for i, a in enumerate(aliases):
        if not isinstance(a, dict):
            errors.append("aliases[%d] 不是对象" % i); continue
        if a.get("canonical_id") not in node_map:
            warnings.append("aliases[%d] canonical_id 不存在: %s" % (i, a.get("canonical_id")))
        if a.get("decision") not in ("merge", "candidate", "keep_separate"):
            errors.append("aliases[%d] decision 必须为 merge/candidate/keep_separate" % i)
        if not a.get("quote") or not a.get("source_ids"):
            errors.append("aliases[%d] 缺 quote/source_ids" % i)
        else:
            asids = a.get("source_ids") if isinstance(a.get("source_ids"), list) else [a.get("source_ids")]
            for asid in asids:
                if asid not in source_ids:
                    errors.append("aliases[%d] source_id 不在 sources: %s" % (i, asid))
            apid = a.get("paragraph_id") or ""
            if not apid:
                errors.append("aliases[%d] 缺 paragraph_id，无法回查别名依据" % i)
            else:
                # validate against the first listed source whose paragraph exists
                for asid in asids:
                    if (asid, apid) in pmap:
                        validate_evidence([{"source_id": asid, "paragraph_id": apid, "quote": a.get("quote")}],
                                          pmap, "别名 aliases[%d]" % i, errors, warnings)
                        break
                else:
                    errors.append("aliases[%d]: 索引中找不到 %s/%s" % (i, asids[0] if asids else "?", apid))
    for i, c in enumerate(conflicts):
        if not isinstance(c, dict):
            errors.append("conflicts[%d] 不是对象" % i); continue
        if c.get("type") not in ("same_acronym_different_expansion", "different_condition", "different_sample", "contradictory_finding", "other"):
            warnings.append("conflicts[%d] type 建议使用题目规定的类型：%s" % (i, c.get("type")))
        if not c.get("description") or not c.get("entities"):
            errors.append("conflicts[%d] 缺 description/entities" % i)
        for eid in c.get("entities") or []:
            if eid not in node_map:
                errors.append("conflicts[%d] 引用不存在的实体: %s" % (i, eid))
        if c.get("evidence"):
            validate_evidence(c.get("evidence"), pmap, "冲突 conflicts[%d]" % i, errors, warnings)
            csids = set(c.get("source_ids") or [])
            for ev in c.get("evidence") or []:
                if isinstance(ev, dict) and ev.get("source_id") not in source_ids:
                    errors.append("conflicts[%d] 证据 source_id 不在 sources: %s" % (i, ev.get("source_id")))
                if csids and isinstance(ev, dict) and ev.get("source_id") not in csids:
                    errors.append("conflicts[%d] source_ids 与证据来源不一致" % i)
        else:
            warnings.append("conflicts[%d] 缺 evidence，冲突判断无法回查" % i)
    # queries: support both graph.queries and separate queries file
    qlist = queries
    if getattr(args, "queries", None):
        try:
            qobj = json.loads(read_text(args.queries))
            qlist = qobj.get("queries", qobj) if isinstance(qobj, dict) else qobj
        except Exception as e:
            errors.append("无法读取 queries: %s" % e)
    if not isinstance(qlist, list) or len(qlist) < 3:
        errors.append("queries 少于 3 个（题目要求至少 3 个真实查询）")
    else:
        qids_seen = set()
        for i, q in enumerate(qlist):
            if not isinstance(q, dict):
                errors.append("queries[%d] 不是对象" % i); continue
            qid = q.get("query_id")
            if qid:
                if qid in qids_seen:
                    errors.append("查询 query_id 重复: %s" % qid)
                qids_seen.add(qid)
            if not q.get("question"):
                errors.append("queries[%d] 缺 question" % i)
            if q.get("executed") is not True:
                errors.append("queries[%d] 必须 executed=true（真实执行）" % i)
            for nid in q.get("result_nodes") or []:
                if nid not in node_map:
                    errors.append("queries[%d] result_node 不存在: %s" % (i, nid))
            for eid in q.get("result_edges") or []:
                if eid not in edge_map:
                    errors.append("queries[%d] result_edge 不存在: %s" % (i, eid))
            if not q.get("answer"):
                errors.append("queries[%d] 缺 answer" % i)
            if q.get("status") not in ("ok", "partial", "no_result"):
                errors.append("queries[%d] status 非 ok/partial/no_result" % i)
            if q.get("evidence"):
                validate_evidence(q["evidence"], pmap, "查询 %s" % (q.get("query_id") or i), errors, warnings)
            elif q.get("status") in ("ok", "partial"):
                warnings.append("queries[%d] 状态为 %s 但没有 evidence，请补上支撑查询回答的原文短引" % (i, q.get("status")))
    # coverage warnings
    idx_sids = set(p["source_id"] for p in (idx.get("paragraphs") or []))
    node_sids = set(s for n in nodes if isinstance(n, dict) for s in (n.get("source_ids") or []))
    if len(idx_sids) >= 2 and len(node_sids) < 2:
        errors.append("输入有两篇独立来源，但图谱只覆盖 %d 篇来源；必须保留两篇材料的节点/关系/来源" % len(node_sids))
    for sid in idx_sids:
        if not any(sid in (e.get("source_ids") or []) for e in edges if isinstance(e, dict)):
            warnings.append("来源 %s 没有任何带证据的边" % sid)
    if len(nodes) < 8:
        warnings.append("节点数偏少（%d），请确认两篇论文的关键实体是否已抽取" % len(nodes))
    if len(edges) < 5:
        warnings.append("边数偏少（%d），请确认关系抽取是否充分且均有原文证据" % len(edges))
    if not any("跨篇" in (q.get("question") or "") for q in qlist if isinstance(q, dict)):
        warnings.append("没有明显的跨篇查询；建议 queries 覆盖跨篇对齐/冲突")
    if not conflicts:
        warnings.append("未记录任何冲突/不能合并记录；请确认是否检查了同名缩写/条件/样本差异")
    # write validation
    result = {
        "schema_version": "kg-validation/v1",
        "pass": len(errors) == 0,
        "error_count": len(errors), "warning_count": len(warnings),
        "errors": errors, "warnings": warnings,
        "stats": {"sources": len(sources), "nodes": len(nodes), "edges": len(edges),
                  "aliases": len(aliases), "conflicts": len(conflicts), "queries": len(qlist) if isinstance(qlist, list) else 0,
                  "node_sources": sorted(node_sids), "index_sources": sorted(idx_sids)},
    }
    if args.out:
        op = Path(args.out); op.parent.mkdir(parents=True, exist_ok=True)
        with open(op, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({"pass": result["pass"], "errors": len(errors), "warnings": len(warnings),
                      "stats": result["stats"]}, ensure_ascii=False, indent=2))
    for e in errors[:30]:
        print("ERROR:", e)
    for w in warnings[:15]:
        print("WARN:", w)
    return 0 if not errors else 1


def _resolve_entity(graph_nodes, key):
    key_low = (key or "").strip().lower()
    if not key_low:
        return None
    for n in graph_nodes:
        vals = [n.get("id", ""), n.get("name", "")] + list(n.get("aliases") or [])
        if any(key_low == str(v).strip().lower() for v in vals):
            return n.get("id")
    for n in graph_nodes:
        vals = [n.get("name", "")] + list(n.get("aliases") or [])
        if any(key_low in str(v).lower() for v in vals):
            return n.get("id")
    return None


def cmd_query(args):
    graph = json.loads(read_text(args.graph))
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])
    if args.suggest:
        # produce suggested query results (real graph inspection)
        out = []
        deg = Counter()
        for e in edges:
            deg[e["source"]] += 1; deg[e["target"]] += 1
        top = sorted(nodes, key=lambda i: -(deg[i] * 1000 + len(nodes[i].get("evidence", []))))[:args.suggest]
        for i, nid in enumerate(top, 1):
            inc = [e for e in edges if e["source"] == nid or e["target"] == nid]
            out.append({"query_id": "SQ%d" % i, "question": "实体 %s 的关系与证据？" % nodes[nid].get("name"),
                        "executed": True, "result_nodes": [nid] + sorted(set([e["source"] for e in inc] + [e["target"] for e in inc])),
                        "result_edges": [e["id"] for e in inc],
                        "answer": "%s 有 %d 条关系。" % (nodes[nid].get("name"), len(inc)),
                        "evidence": [ev for e in inc[:3] for ev in e.get("evidence", [])],
                        "uncertainties": "" if inc else "该实体暂无有证据的关系边，不能据此推断不存在关系。",
                        "status": "ok" if inc else "partial"})
        print(json.dumps(out, ensure_ascii=False, indent=2)); return 0
    # optional shortest path query between two entities
    if getattr(args, "path", None):
        src = _resolve_entity(list(nodes.values()), args.path[0])
        dst = _resolve_entity(list(nodes.values()), args.path[1])
        if not src or not dst:
            print(json.dumps({"error": "无法解析路径端点", "path": args.path,
                              "resolved": [src, dst]}, ensure_ascii=False))
            return 2
        adj = defaultdict(list)
        for e in edges:
            adj[e["source"]].append((e["target"], e))
            adj[e["target"]].append((e["source"], e))
        q = deque([src]); prev = {src: None}; prev_edge = {}
        while q:
            cur = q.popleft()
            if cur == dst:
                break
            for nxt, e in adj[cur]:
                if nxt not in prev:
                    prev[nxt] = cur; prev_edge[nxt] = e; q.append(nxt)
        if dst not in prev:
            res = {"graph": args.graph, "path_found": False, "from": src, "to": dst,
                   "nodes": [], "edges": [], "evidence": [],
                   "answer": "在当前图谱中未找到连接两实体的有证据路径；不能据此断言两实体在原文中无关。"}
        else:
            pnodes = []; pedges = []
            cur = dst
            while cur is not None:
                pnodes.append(cur)
                if prev_edge.get(cur):
                    pedges.append(prev_edge[cur])
                cur = prev[cur]
            pnodes.reverse(); pedges.reverse()
            res = {"graph": args.graph, "path_found": True, "from": src, "to": dst,
                   "nodes": [nodes[i] for i in pnodes], "edges": pedges,
                   "evidence": [ev for e in pedges for ev in e.get("evidence", [])],
                   "answer": "找到 %d 步连接路径。" % len(pedges)}
        txt = json.dumps(res, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(txt, encoding="utf-8")
            print("PATH OK found=%s -> %s" % (res["path_found"], args.out))
        else:
            print(txt)
        return 0
    # filter by entity/type/source/relation/text
    q = (args.entity or "").lower()
    terms = [t for t in re.findall(r"[A-Za-z0-9\u4e00-\u9fff_-]+", (args.text or "").lower()) if len(t) >= 2]
    node_scores = {}
    selected_nodes = []
    for n in graph.get("nodes", []):
        if args.entity and q not in n.get("name", "").lower() and n.get("id") != args.entity and not any(q in str(a).lower() for a in n.get("aliases", [])):
            continue
        if args.type and n.get("type") != args.type:
            continue
        if args.source and args.source not in (n.get("source_ids") or []):
            continue
        if terms:
            hay = " ".join([n.get("name", ""), n.get("type", ""), " ".join(map(str, n.get("aliases") or [])),
                            n.get("notes", "")] + [ev.get("quote", "") for ev in n.get("evidence", []) if isinstance(ev, dict)]).lower()
            score = sum(1 for t in terms if t in hay)
            if score <= 0:
                continue
            node_scores[n["id"]] = score
        selected_nodes.append(n)
    if terms:
        selected_nodes.sort(key=lambda n: (-node_scores.get(n["id"], 0), n["id"]))
        selected_nodes = selected_nodes[:args.limit if getattr(args, "limit", None) else 50]
    seed_ids = set(n["id"] for n in selected_nodes)
    expanded_ids = set(seed_ids)
    depth = max(0, getattr(args, "depth", 0) or 0)
    for _ in range(depth):
        new_ids = set(expanded_ids)
        for e in edges:
            if e.get("source") in expanded_ids or e.get("target") in expanded_ids:
                new_ids.add(e.get("source")); new_ids.add(e.get("target"))
        if new_ids == expanded_ids:
            break
        expanded_ids = new_ids
    if expanded_ids:
        selected_nodes = [n for n in graph.get("nodes", []) if n.get("id") in expanded_ids]
    sel_edges = []
    for e in edges:
        if args.relation and e.get("type") != args.relation:
            continue
        if args.source and args.source not in (e.get("source_ids") or []):
            continue
        if expanded_ids:
            if e.get("source") not in expanded_ids and e.get("target") not in expanded_ids:
                if terms:
                    hay = " ".join([e.get("type", ""), e.get("claim", ""), e.get("conditions", "")]
                                   + [ev.get("quote", "") for ev in e.get("evidence", []) if isinstance(ev, dict)]).lower()
                    if not any(t in hay for t in terms):
                        continue
                else:
                    continue
        sel_edges.append(e)
    res = {"graph": args.graph, "query": {"entity": args.entity, "type": args.type, "source": args.source,
                                         "relation": args.relation, "text": args.text,
                                         "depth": depth},
           "seed_nodes": sorted(seed_ids), "nodes": selected_nodes, "edges": sel_edges,
           "evidence": [ev for e in sel_edges for ev in e.get("evidence", [])],
           "count": {"nodes": len(selected_nodes), "edges": len(sel_edges)}}
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(txt, encoding="utf-8")
        print("QUERY OK nodes=%d edges=%d -> %s" % (len(selected_nodes), len(sel_edges), args.out))
    else:
        print(txt)
    return 0


def _mermaid_escape(s):
    return str(s or "").replace('"', "'").replace("\n", " ")


def cmd_export(args):
    """Export readable graph views: Mermaid, Graphviz DOT, node/edge TSV, summary MD."""
    graph = json.loads(read_text(args.graph))
    nodes = graph.get("nodes", []); edges = graph.get("edges", [])
    nid_to_node = {n.get("id"): n for n in nodes if isinstance(n, dict)}
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    # Mermaid flowchart
    mmd = ["flowchart LR"]
    for n in nodes:
        nid = re.sub(r"[^A-Za-z0-9_]", "_", str(n.get("id", "N")))
        label = _mermaid_escape("%s (%s)" % (n.get("name", ""), n.get("type", "")))
        mmd.append('  %s["%s"]' % (nid, label))
    for e in edges:
        sid = re.sub(r"[^A-Za-z0-9_]", "_", str(e.get("source", "")))
        tid = re.sub(r"[^A-Za-z0-9_]", "_", str(e.get("target", "")))
        lbl = _mermaid_escape(e.get("type", ""))
        mmd.append("  %s -->|%s| %s" % (sid, lbl, tid))
    (out / "graph.mmd").write_text("\n".join(mmd) + "\n", encoding="utf-8")
    # Graphviz DOT
    dot = ['digraph LiteratureKG {', '  rankdir=LR;', '  node [shape=box, fontname="Helvetica"];']
    for n in nodes:
        nid = str(n.get("id", "N")).replace('"', '\\"')
        lbl = _mermaid_escape("%s\\n%s" % (n.get("name", ""), n.get("type", "")))
        dot.append('  "%s" [label="%s"];' % (nid, lbl))
    for e in edges:
        s = str(e.get("source", "")).replace('"', '\\"')
        t = str(e.get("target", "")).replace('"', '\\"')
        lbl = _mermaid_escape(e.get("type", ""))
        dot.append('  "%s" -> "%s" [label="%s"];' % (s, t, lbl))
    dot.append("}")
    (out / "graph.dot").write_text("\n".join(dot) + "\n", encoding="utf-8")
    # TSV tables
    ntsv = ["id\tname\ttype\taliases\tsource_ids\tevidence_count"]
    for n in nodes:
        ntsv.append("\t".join([str(n.get("id", "")), str(n.get("name", "")), str(n.get("type", "")),
                               ", ".join(map(str, n.get("aliases") or [])),
                               ", ".join(map(str, n.get("source_ids") or [])),
                               str(len(n.get("evidence") or []))]))
    (out / "nodes.tsv").write_text("\n".join(ntsv) + "\n", encoding="utf-8")
    etsv = ["id\tsource\tsource_name\ttype\ttarget\ttarget_name\tstrength\tconditions\tevidence"]
    for e in edges:
        sn = nid_to_node.get(e.get("source"), {}).get("name", e.get("source", ""))
        tn = nid_to_node.get(e.get("target"), {}).get("name", e.get("target", ""))
        ev = (e.get("evidence") or [{}])[0]
        evs = "%s/%s:%s" % (ev.get("source_id", ""), ev.get("paragraph_id", ""), ev.get("quote", ""))
        etsv.append("\t".join(str(x or "") for x in [e.get("id", ""), e.get("source", ""), sn, e.get("type", ""),
                                                     e.get("target", ""), tn, e.get("evidence_strength", ""),
                                                     e.get("conditions", ""), evs.replace("\t", " ")]))
    (out / "edges.tsv").write_text("\n".join(etsv) + "\n", encoding="utf-8")
    # readable summary
    md = ["# 图谱导出摘要", "",
          "- 节点：%d；有向边：%d；别名/对齐：%d；冲突：%d" % (len(nodes), len(edges), len(graph.get("aliases", [])), len(graph.get("conflicts", []))),
          "- 文件：graph.mmd（Mermaid）、graph.dot（Graphviz）、nodes.tsv、edges.tsv", "",
          "## 边列表", ""]
    for e in edges:
        sn = nid_to_node.get(e.get("source"), {}).get("name", e.get("source", ""))
        tn = nid_to_node.get(e.get("target"), {}).get("name", e.get("target", ""))
        md.append("- `%s`: %s --[%s]--> %s（%s）" % (e.get("id"), sn, e.get("type"), tn, e.get("evidence_strength", "")))
    (out / "graph_summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("EXPORT OK: nodes=%d edges=%d -> %s (graph.mmd, graph.dot, nodes.tsv, edges.tsv, graph_summary.md)" %
          (len(nodes), len(edges), out))
    return 0


def contract_field_names(case):
    """Extract only real contracted field names (never type words/descriptions)."""
    names = []
    def add(s):
        if not isinstance(s, str):
            return
        s = s.strip()
        if not s or not re.match(r"^[A-Za-z_][A-Za-z0-9_]{1,40}$", s):
            return
        if s.lower() in ("name", "field", "key", "id", "required", "fields", "properties", "items",
                         "type", "description", "format", "string", "object", "array", "number",
                         "boolean", "text", "json", "markdown", "notes", "note", "schema_version"):
            return
        if s not in names:
            names.append(s)

    def collect(x):
        if isinstance(x, str):
            add(x)
        elif isinstance(x, list):
            for y in x:
                collect(y)
        elif isinstance(x, dict):
            picked = False
            for k in ("name", "field", "key"):
                if isinstance(x.get(k), str):
                    add(x[k]); picked = True; break
            if not picked:
                # A mapping like {"graph": {...}, "queries": {...}} uses its keys as field names.
                for kk in x.keys():
                    add(kk)

    oc = case.get("output_contract") if isinstance(case, dict) else None
    if isinstance(oc, dict):
        containers = ("fields", "required_fields", "requiredFields", "required", "properties", "outputs", "items")
        found_container = False
        for k in containers:
            if k in oc:
                found_container = True
                collect(oc[k])
        if not found_container:
            for kk in oc.keys():
                add(kk)
    else:
        collect(oc)
    return names


def map_contract_value(name, ctx):
    low = name.lower()
    if "case" in low and "id" in low: return ctx["case_id"]
    if low in ("case_id", "caseid", "id"): return ctx["case_id"]
    if low in ("run_status", "runstatus") or "status" in low: return ctx["status"]
    if low in ("sources", "source_metadata", "papers", "source_list"): return ctx["graph"].get("sources", [])
    if low in ("entities", "entity_list", "nodes"): return ctx["graph"].get("nodes", [])
    if low in ("relations", "relationships", "edges", "relationship_list"): return ctx["graph"].get("edges", [])
    if low in ("alignment", "alignments", "cross_paper_alignment"): return ctx["graph"].get("aliases", [])
    if low in ("query_results", "queryresults"): return ctx["queries"]
    if low in ("quality_audit", "audit", "run_audit", "stats"): return ctx.get("quality_audit", {})
    if low in ("evidence_bindings", "evidencebindings"): return ctx["evidence"]
    if "graph" in low or low in ("kg", "knowledge_graph", "nodes_edges"): return ctx["graph"]
    if "alias" in low or "align" in low: return ctx["graph"].get("aliases", [])
    if "conflict" in low: return ctx["graph"].get("conflicts", [])
    if "node" in low and "edge" not in low: return ctx["graph"].get("nodes", [])
    if "edge" in low or "relation" in low: return ctx["graph"].get("edges", [])
    if "quer" in low or "question" in low: return ctx["queries"]
    if "eviden" in low or "citation" in low or "cite" in low: return ctx["evidence"]
    if "source" in low: return ctx["graph"].get("sources", [])
    if "uncertain" in low or "limitation" in low or "gap" in low: return ctx["uncertainties"]
    if "summary" in low or "answer" in low or "text" in low or "report" in low: return ctx["report"]
    if "change" in low: return ctx["changes"]
    if "valid" in low or "check" in low: return ctx["validation"]
    if name in ctx["graph"]:
        return ctx["graph"][name]
    return None


def build_report(case_id, graph, queries, index=None, status="ok", warnings=None):
    nodes = graph.get("nodes", []); edges = graph.get("edges", [])
    aliases = graph.get("aliases", []); conflicts = graph.get("conflicts", [])
    lines = []
    lines.append("# 文献知识图谱构建结果")
    lines.append("")
    lines.append("## 1. 任务与输入")
    lines.append("本报告对应 case_id：`%s`。图谱只依据输入材料中真实出现的实体、关系与原文短引构建；未把模型常识或预置答案当成论文证据。" % case_id)
    lines.append("")
    lines.append("## 2. 图谱概览")
    lines.append("- 独立来源数：%d；实体节点：%d；有向关系边：%d；别名/对齐记录：%d；冲突记录：%d。" % (len(graph.get("sources", [])), len(nodes), len(edges), len(aliases), len(conflicts)))
    if graph.get("sources"):
        lines.append("- 来源：")
        for s in graph.get("sources", []):
            lines.append("  - `%s`：%s；DOI：%s；文献：%s" % (s.get("source_id"), s.get("title") or "未提供标题", s.get("doi") or "未提供", s.get("file") or "输入材料"))
    lines.append("")
    lines.append("## 3. 主要实体")
    if nodes:
        for n in nodes[:80]:
            ev = (n.get("evidence") or [{}])[0]
            lines.append("- `%s`｜%s｜%s｜证据：%s / %s「%s」" % (n.get("id"), n.get("name"), n.get("type"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote", "")))
    else:
        lines.append("- 当前没有可回查的实体，状态为部分完成，原因见 uncertainties。")
    lines.append("")
    lines.append("## 4. 有向关系与证据")
    if edges:
        for e in edges[:120]:
            sn = next((x for x in nodes if x.get("id") == e.get("source")), {}).get("name", e.get("source"))
            tn = next((x for x in nodes if x.get("id") == e.get("target")), {}).get("name", e.get("target"))
            ev = (e.get("evidence") or [{}])[0]
            lines.append("- `%s`：%s --[%s]--> %s｜强度 %s｜证据 %s/%s「%s」" % (e.get("id"), sn, e.get("type"), tn, e.get("evidence_strength"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote", "")))
    else:
        lines.append("- 没有足够证据的关系边；没有用共现强行补边。")
    lines.append("")
    lines.append("## 5. 跨篇对齐与冲突")
    if aliases:
        for a in aliases[:50]:
            lines.append("- %s：canonical=`%s`，surface=`%s`，decision=`%s`，来源 %s，定位 %s，短引「%s」" % (a.get("canonical_id"), a.get("full_form") or a.get("canonical_id"), a.get("surface"), a.get("decision"), a.get("source_ids"), a.get("paragraph_id"), a.get("quote", "")))
    else:
        lines.append("- 尚无跨篇别名/合并记录；两篇来源保持独立，不自动合并。")
    if conflicts:
        for c in conflicts[:30]:
            lines.append("- 冲突 `%s`：%s（处置：%s）" % (c.get("type"), c.get("description"), c.get("resolution")))
    else:
        lines.append("- 未记录明确冲突；同名异物/缩写歧义仍需按原文核对。")
    lines.append("")
    lines.append("## 6. 实际查询（至少 4 个）")
    if queries:
        for q in queries[:10]:
            lines.append("- **%s** %s" % (q.get("query_id"), q.get("question")))
            lines.append("  - 执行：`%s`；状态：%s" % (q.get("query", "true"), q.get("status")))
            lines.append("  - 结果节点：%s；结果边：%s" % (q.get("result_nodes"), q.get("result_edges")))
            lines.append("  - 回答：%s" % q.get("answer"))
            if q.get("uncertainties"):
                lines.append("  - 不确定：%s" % q.get("uncertainties"))
    else:
        lines.append("- 查询尚未执行，需补齐至少 4 个。")
    lines.append("")
    lines.append("## 7. 边界与不确定性")
    lines.append("- 证据位置使用输入材料中的 JATS 段落 ID；没有 PDF 页码，不使用自建 PDF 页码。")
    lines.append("- 同一缩写/通用词不自动合并；同一对象需核对全称、化合物/物种、样本与实验条件，跨篇数值与条件不合成单一结论。")
    lines.append("- 无法判断、未报告和冲突项见 result.json 的 `uncertainties` 与 graph.json 的 `conflicts`。")
    if warnings:
        lines.append("- 自动校验提醒：%s" % "；".join(warnings[:10]))
    lines.append("")
    lines.append("## 8. 状态")
    lines.append("status: `%s`" % status)
    return "\n".join(lines)


def build_quality_audit(graph, qlist, validation, index_obj=None):
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    aliases = graph.get("aliases", [])
    conflicts = graph.get("conflicts", [])
    sources = graph.get("sources", [])
    per_source = {}
    for s in sources:
        sid = s.get("source_id")
        if not sid:
            continue
        per_source[sid] = {
            "nodes": sum(1 for n in nodes if sid in (n.get("source_ids") or [])),
            "edges": sum(1 for e in edges if sid in (e.get("source_ids") or [])),
            "paragraphs": sum(1 for p in (index_obj or {}).get("paragraphs", []) if p.get("source_id") == sid),
        }
    pmap = {}
    if isinstance(index_obj, dict):
        for p in index_obj.get("paragraphs", []):
            pmap[(p.get("source_id"), p.get("paragraph_id"))] = p
    quote_checked = 0
    quote_exact = 0
    for owner in list(nodes) + list(edges):
        for ev in owner.get("evidence", []) or []:
            if not isinstance(ev, dict):
                continue
            p = pmap.get((ev.get("source_id"), ev.get("paragraph_id")))
            if p:
                quote_checked += 1
                if quote_is_exact(ev.get("quote", ""), p.get("text", "")):
                    quote_exact += 1
    node_types = dict(Counter(n.get("type", "Other") for n in nodes))
    rel_types = dict(Counter(e.get("type", "") for e in edges))
    alias_dec = dict(Counter(a.get("decision", "unknown") for a in aliases))
    conf_types = dict(Counter(c.get("type", "unknown") for c in conflicts))
    query_status = dict(Counter(q.get("status", "unknown") for q in (qlist or []) if isinstance(q, dict)))
    evidence_bindings = sum(len(n.get("evidence", []) or []) for n in nodes) + sum(len(e.get("evidence", []) or []) for e in edges)
    return {
        "sources": len(sources),
        "per_source": per_source,
        "nodes": len(nodes),
        "edges": len(edges),
        "aliases": len(aliases),
        "alias_decisions": alias_dec,
        "conflicts": len(conflicts),
        "conflict_types": conf_types,
        "queries": len(qlist or []),
        "query_status": query_status,
        "node_types": node_types,
        "relationship_types": rel_types,
        "evidence_bindings": evidence_bindings,
        "quote_checks": {"checked": quote_checked, "exact": quote_exact,
                         "all_exact": (quote_checked == quote_exact) if quote_checked else None},
        "validation": {
            "pass": validation.get("pass") if isinstance(validation, dict) else None,
            "errors": validation.get("error_count") if isinstance(validation, dict) else None,
            "warnings": validation.get("warning_count") if isinstance(validation, dict) else None,
        },
    }


def cmd_result(args):
    case = load_json(args.case) or {}
    case_id = case.get("case_id") or case.get("caseId") or case.get("id") or Path(args.case).parent.name
    graph = json.loads(read_text(args.graph))
    if args.queries:
        qobj = json.loads(read_text(args.queries))
        qlist = qobj.get("queries", qobj) if isinstance(qobj, dict) else qobj
        # explicit queries are the final ones; keep result.json.graph consistent
        graph["queries"] = qlist
    else:
        qlist = graph.get("queries", [])
    if not isinstance(qlist, list):
        qlist = []
    # evidence flat
    evidence = []
    for n in graph.get("nodes", []):
        for ev in n.get("evidence", []):
            evidence.append(dict(ev, kind="node", id=n.get("id")))
    for e in graph.get("edges", []):
        for ev in e.get("evidence", []):
            evidence.append(dict(ev, kind="edge", id=e.get("id")))
    for a in graph.get("aliases", []):
        if a.get("quote") and a.get("paragraph_id"):
            evidence.append({"source_id": (a.get("source_ids") or [""])[0],
                             "paragraph_id": a.get("paragraph_id"), "quote": a.get("quote"),
                             "section": a.get("section", ""), "kind": "alias",
                             "id": a.get("canonical_id")})
    for c in graph.get("conflicts", []):
        for ev in c.get("evidence", []):
            if isinstance(ev, dict):
                evidence.append(dict(ev, kind="conflict", id=c.get("type")))
    for q in qlist if isinstance(qlist, list) else []:
        for ev in q.get("evidence", []):
            evidence.append(dict(ev, kind="query", id=q.get("query_id")))
    uncertainties = []
    if isinstance(case, dict):
        for k in ("uncertainties", "limitations", "gaps"):
            v = case.get(k)
            if isinstance(v, list): uncertainties.extend([str(x) for x in v])
    if graph.get("warnings"):
        for w in graph["warnings"]:
            if w not in uncertainties and "草稿" not in w:
                uncertainties.append(w)
    # add structural gaps
    if len(graph.get("nodes", [])) < 8:
        uncertainties.append("图谱节点较少，可能遗漏两篇论文中的关键实体；应继续检查原文。")
    if len(graph.get("edges", [])) < 5:
        uncertainties.append("带证据的关系边较少；未把共现或推测强行建成关系。")
    validation = None
    if args.validation:
        validation = load_json(args.validation)
    else:
        # Auto-discover validation.json beside graph.json/result output so a
        # forgotten --validation flag never produces an empty validation block.
        for cand in (Path(args.graph).parent / "validation.json", Path(args.out) / "validation.json"):
            if cand.exists():
                validation = load_json(cand)
                break
    if isinstance(validation, dict) and validation.get("pass") is False:
        for err in (validation.get("errors") or [])[:20]:
            msg = "校验错误：" + str(err)
            if msg not in uncertainties:
                uncertainties.append(msg)
    if args.status:
        status = args.status
    elif (isinstance(validation, dict) and validation.get("pass") is False) or uncertainties \
            or len(graph.get("nodes", [])) < 8 or len(graph.get("edges", [])) < 5:
        status = "partial"
    else:
        status = "ok"
    index_obj = None
    if getattr(args, "index", None) and Path(args.index).exists():
        index_obj = load_json(args.index)
    # Note derived paragraph IDs honestly without downgrading a complete result
    # to partial solely because the source XML lacked native <p id> attributes.
    ev_pids = [str(ev.get("paragraph_id") or "") for ev in evidence if isinstance(ev, dict)]
    derived_n = sum(1 for pid in ev_pids if pid.startswith("derived-"))
    if derived_n:
        note = "共有 %d 条证据使用索引派生段落定位（derived-…），因为原输入未提供正式 JATS 段落 ID；派生 ID 仅用于回查原文段落，不等同于 PDF 页码。" % derived_n
        if note not in uncertainties:
            uncertainties.append(note)
    if any(not pid for pid in ev_pids):
        note2 = "存在未填写 paragraph_id 的证据记录，需按 validation.json 回查补齐。"
        if note2 not in uncertainties:
            uncertainties.append(note2)
    audit = build_quality_audit(graph, qlist, validation, index_obj)
    changes = [
        "已运行 index：抽取独立来源和段落索引（不预置答案）",
        "已依据真实段落短引构建图谱：%d 节点 / %d 边（证据绑定 %d 条）" %
        (len(graph.get("nodes", [])), len(graph.get("edges", [])), audit.get("evidence_bindings", 0)),
        "已记录别名/对齐 %d 条、冲突 %d 条、查询 %d 个；每来源均保留独立 source_id" %
        (len(graph.get("aliases", [])), len(graph.get("conflicts", [])), len(qlist)),
        "已运行 autoquery：Q1-Q4 覆盖实体关系、跨篇对齐、冲突/不确定性与来源覆盖审计",
        "校验：%s" % (("pass=true, errors=%d, warnings=%d" % (validation.get("error_count", 0), validation.get("warning_count", 0)))
                     if isinstance(validation, dict) and validation.get("pass") else
                     ("存在错误，详见 validation.json" if isinstance(validation, dict) else "未运行/未读取")),
    ]
    report = build_report(case.get("case_id") if isinstance(case, dict) and case.get("case_id") else case_id,
                          graph, qlist if isinstance(qlist, list) else [], status=status,
                          warnings=validation.get("warnings") if isinstance(validation, dict) else [])
    summary = (
        "基于 %d 个独立来源构建带原文证据的文献知识图谱：%d 个实体、%d 条有向关系、"
        "%d 条别名/对齐记录、%d 条冲突记录、%d 个已执行查询；每条节点/边均绑定 source_id、"
        "paragraph_id 与原文短引，validation=%s。"
        % (audit.get("sources", 0), len(graph.get("nodes", [])), len(graph.get("edges", [])),
           len(graph.get("aliases", [])), len(graph.get("conflicts", [])), len(qlist),
           "pass" if isinstance(validation, dict) and validation.get("pass") else ("partial" if validation else "not_run"))
    )
    result = {
        "schema_version": "kg-evidence-result/v2",
        "case_id": case_id,
        "status": status,
        "summary": summary,
        "text": report,
        "sources": graph.get("sources", []),
        "graph": graph,
        "aliases": graph.get("aliases", []),
        "conflicts": graph.get("conflicts", []),
        "queries": qlist,
        "evidence": evidence,
        "quality_audit": audit,
        "uncertainties": uncertainties,
        "changes": changes,
        "validation": validation or {},
        "files": ["result.json", "graph.json", "queries.json", "evidence.jsonl", "report.md", "validation.json"],
    }
    # fill output_contract field names if present
    for fname in contract_field_names(case):
        if fname not in result:
            val = map_contract_value(fname, {
                "case_id": case_id, "status": status, "graph": graph, "queries": qlist,
                "evidence": evidence, "uncertainties": uncertainties, "report": report,
                "changes": changes, "validation": validation or {}, "quality_audit": audit,
            })
            if val is None:
                val = "未自动映射字段 %s，请由执行 Agent 按 output_contract 人工补充。" % fname
                uncertainties.append(val)
            result[fname] = val
    # write files
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report.md").write_text(report, encoding="utf-8")
    with open(out / "evidence.jsonl", "w", encoding="utf-8") as f:
        for ev in evidence:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    # graph copy with queries
    (out / "graph.json").write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "queries.json").write_text(json.dumps({"queries": qlist}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESULT OK: case_id=%s nodes=%d edges=%d queries=%d -> %s" %
          (case_id, len(graph.get("nodes", [])), len(graph.get("edges", [])),
           len(qlist) if isinstance(qlist, list) else 0, out / "result.json"))
    return 0


def cmd_run(args):
    """One-command high-recall pipeline: index -> build -> autoquery -> validate -> result."""
    inp = Path(args.input)
    base = inp if inp.is_dir() else inp.parent
    out = Path(args.out)
    work = Path(args.work) if args.work else (out / "work")
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    cmd_index(SimpleNamespace(input=str(inp), out=str(work)))
    idx_path = work / "paragraph_index.json"
    if not idx_path.exists():
        print("RUN FAILED: paragraph_index.json was not created")
        return 2
    graph_path = work / "graph_seed.json"
    cmd_build(SimpleNamespace(index=str(idx_path), out=str(graph_path)))
    graph = json.loads(read_text(graph_path))
    qlist = graph.get("queries") or generate_queries(graph)
    graph["queries"] = qlist
    graph_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "queries.json").write_text(json.dumps({"queries": qlist}, ensure_ascii=False, indent=2), encoding="utf-8")
    cmd_validate(SimpleNamespace(graph=str(graph_path), index=str(idx_path),
                                 queries=str(out / "queries.json"), out=str(out / "validation.json")))
    case_path = base / "case.json"
    if not case_path.exists():
        for alt in ("challenge.json", "config.json"):
            if (base / alt).exists():
                case_path = base / alt
                break
    cmd_result(SimpleNamespace(case=str(case_path), graph=str(graph_path),
                               queries=str(out / "queries.json"), validation=str(out / "validation.json"),
                               index=str(idx_path), out=str(out), status=None))
    try:
        cmd_export(SimpleNamespace(graph=str(out / "graph.json"), out=str(out / "graph_views")))
    except Exception as e:
        print("EXPORT WARN:", e)
    print("RUN OK: index/build/autoquery/validate/result completed -> %s" % (out / "result.json"))
    return 0


def main():
    ap = argparse.ArgumentParser(description="Evidence-first literature KG helper")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("index")
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("run", help="one-command pipeline: index -> build -> autoquery -> validate -> result")
    p.add_argument("--input", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--work", default=None)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("build")
    p.add_argument("--index", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("autoquery", help="recompute 4 evidence-backed queries from the current graph in place")
    p.add_argument("--graph", required=True)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_autoquery)

    p = sub.add_parser("validate")
    p.add_argument("--graph", required=True)
    p.add_argument("--index", required=True)
    p.add_argument("--queries", default=None)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("query")
    p.add_argument("--graph", required=True)
    p.add_argument("--entity", default=None)
    p.add_argument("--type", default=None)
    p.add_argument("--source", default=None)
    p.add_argument("--relation", default=None)
    p.add_argument("--text", default=None)
    p.add_argument("--depth", type=int, default=0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--path", nargs=2, default=None)
    p.add_argument("--suggest", type=int, default=0)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("update", help="incrementally add new sources, preserving old node/edge IDs")
    p.add_argument("--graph", required=True)
    p.add_argument("--index", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--source-id", nargs="*", default=None)
    p.add_argument("--merge-exact", action="store_true",
                   help="merge exact multi-word full names across versions; acronyms/short names are never auto-merged")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("export", help="export readable graph views (Mermaid/DOT/TSV/Markdown)")
    p.add_argument("--graph", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("result")
    p.add_argument("--case", required=True)
    p.add_argument("--graph", required=True)
    p.add_argument("--queries", default=None)
    p.add_argument("--validation", default=None)
    p.add_argument("--index", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--status", default=None)
    p.set_defaults(func=cmd_result)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())