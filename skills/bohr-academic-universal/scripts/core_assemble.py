"""core_assemble.py — 学术论文写作：把分散材料组装成可追溯的章节稿（纯标准库）。

原则：只做"有来源的组装与标注"，不编造数据、不补写文献；缺材料的章节显式标注【缺材料】。
每段正文都带来源定位（file:line 或 F 编号），每个数字进事实登记表，文末给一致性检查与待核清单。
"""
import csv
import os
import re

NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*(?:%|‰|℃|mg|g|kg|mL|μL|L|mM|μM|nM|nm|μm|mm|cm|km|h|min|s|K|Pa|eV|Hz|V|mV|A|Ω|mol|cd|Gy|Sv))?")
SEC_RULES = [
    ("摘要", ("摘要", "abstract")),
    ("引言", ("引言", "introduction", "背景", "background")),
    ("方法", ("方法", "methods", "method", "材料与方法", "materials and methods", "实验设计")),
    ("结果", ("结果", "results", "result")),
    ("讨论", ("讨论", "discussion")),
    ("结论", ("结论", "conclusion", "conclusions")),
    ("数据可得性", ("数据可得性", "data availability", "数据可用性")),
    ("参考文献", ("参考文献", "references", "reference")),
]
ORDER = ["摘要", "引言", "方法", "结果", "讨论", "结论", "数据可得性", "参考文献"]
MD_HEAD = re.compile(r"^\s{0,3}(#{1,4})\s*(.+?)\s*$")


def norm_section(title):
    t = title.strip().lower()
    for name, keys in SEC_RULES:
        for k in keys:
            if k in t:
                return name
    return None


def read_material(path):
    """返回 [{file, line, text, heading, kind}]；csv 每行合成一条文本。"""
    ext = os.path.splitext(path)[1].lower()
    out = []
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.reader(open(path, encoding="utf-8-sig", errors="replace"), delimiter=delim))
        if not rows:
            return out
        head = [h.strip() for h in rows[0]]
        for i, r in enumerate(rows[1:], start=2):
            if not any(str(c).strip() for c in r):
                continue
            txt = "；".join("%s=%s" % (head[j] if j < len(head) else "列%d" % j, r[j].strip())
                           for j in range(len(r)) if str(r[j]).strip())
            out.append({"file": os.path.basename(path), "line": i, "text": txt, "heading": None, "kind": "table_row"})
        return out
    lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
    cur = None
    for i, ln in enumerate(lines, start=1):
        s = ln.strip()
        if not s:
            continue
        m = MD_HEAD.match(s)
        if m:
            cur = m.group(2).strip()
            out.append({"file": os.path.basename(path), "line": i, "text": s, "heading": cur, "kind": "heading"})
            continue
        # 罗马数字/中文编号 章节行（如 "1 引言"、"2.1 方法"）
        if len(s) <= 30 and re.match(r"^(\d+(\.\d+)*|[一二三四五六七八九十]+)[\.、\s]\s*\S+", s) and norm_section(s):
            cur = s
            out.append({"file": os.path.basename(path), "line": i, "text": s, "heading": cur, "kind": "heading"})
            out.append({"file": os.path.basename(path), "line": i, "text": s, "heading": cur, "kind": "heading"})
            continue
        kind = "reference" if (re.match(r"^\[?\d+\]?[\.\s、]", s) and re.search(r"(19|20)\d{2}", s)) or "doi" in s.lower() else "para"
        out.append({"file": os.path.basename(path), "line": i, "text": s, "heading": cur, "kind": kind})
    return out


def classify(text, heading):
    if heading:
        ns = norm_section(heading)
        if ns:
            return ns
    low = text.lower()
    if any(k in low for k in ("doi", "et al", "等.", "（20", "(20")) and len(text) < 300:
        return "参考文献"
    if any(k in low for k in ("我们采用", "采用", "随机", "样本量", "统计", "方法", "实验设计", "we used", "method")):
        return "方法"
    if any(k in low for k in ("结果显示", "结果表明", "p=", "p<", "显著", "results show", "compared with", "增加", "降低")) or NUM_RE.search(text):
        return "结果"
    if any(k in low for k in ("综上", "本研究", "结论", "conclusion")):
        return "结论"
    if any(k in low for k in ("讨论", "机制", "可能原因", "局限", "discussion")):
        return "讨论"
    return "引言"


def process(materials):
    items = []
    for p in materials:
        items += read_material(p)
    facts, gaps = [], []
    sections = {k: [] for k in ORDER}
    refs = []
    fid = 0
    for it in items:
        if it["kind"] == "heading":
            continue
        txt = it["text"]
        if it["kind"] == "reference" or (classify(txt, it["heading"]) == "参考文献" and re.search(r"(19|20)\d{2}", txt)):
            refs.append({"file": it["file"], "line": it["line"], "text": txt})
            continue
        sec = classify(txt, it["heading"])
        nums = NUM_RE.findall(txt)
        fid += 1
        f = {"fid": "F%03d" % fid, "file": it["file"], "line": it["line"], "section": sec,
             "numbers": nums, "text": txt}
        facts.append(f)
        sections[sec].append(f)
    for s in ("摘要", "引言", "方法", "结果", "讨论", "结论", "数据可得性"):
        if not sections[s]:
            gaps.append({"section": s, "note": "材料中未找到该章节内容，已显式标注缺材料，未编造"})
    if not refs:
        gaps.append({"section": "参考文献", "note": "材料中未找到文献条目，未编造引用"})
    return {"facts": facts, "sections": sections, "refs": refs, "gaps": gaps}


def build_manuscript(res, title):
    L = ["# %s" % title, ""]
    for s in ORDER:
        L.append("## %s" % s)
        L.append("")
        fs = res["sections"].get(s, [])
        if s == "参考文献":
            if res["refs"]:
                for i, r in enumerate(res["refs"], 1):
                    L.append("%d. %s" % (i, r["text"]))
            else:
                L.append("【缺材料：未提供参考文献条目，待作者补充；本稿未编造引用】")
            L.append("")
            continue
        if s == "数据可得性":
            if fs:
                for f in fs:
                    L.append(f["text"])
            else:
                L.append("【缺材料：材料未提供数据可得性声明，待作者补充】")
            L.append("")
            continue
        if not fs:
            L.append("【缺材料：%s 章节未在给定材料中找到依据，待作者补充；本稿不编造】" % s)
            L.append("")
            continue
        for f in fs:
            L.append("<!-- %s | %s:%d -->" % (f["fid"], f["file"], f["line"]))
            L.append(f["text"])
            L.append("")
    return "\n".join(L)


def consistency(res, manuscript):
    """一致性检查：数字总数、逐节数字、摘要与结果数字交集、引用计数。"""
    allnums = [n for f in res["facts"] for n in f["numbers"]]
    abs_n = set(n for f in res["sections"].get("摘要", []) for n in f["numbers"])
    res_n = set(n for f in res["sections"].get("结果", []) for n in f["numbers"])
    only_abs = sorted(abs_n - res_n) if abs_n and res_n else []
    checks = {
        "numbers_in_registry": len(allnums),
        "abstract_numbers_not_in_results": only_abs,
        "references_count": len(res["refs"]),
        "paragraphs_with_source_marker": manuscript.count("<!-- F"),
        "has_unfilled_gap_marker": "【缺材料" in manuscript,
    }
    return checks