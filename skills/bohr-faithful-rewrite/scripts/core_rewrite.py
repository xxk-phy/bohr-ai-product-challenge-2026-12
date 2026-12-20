"""core_rewrite.py — 保真改写核心：读 Word 原稿、定位编号/高亮目标段、规则化去 AI 味改写、保真核对。

仅依赖标准库。docx 用 zipfile 解析 word/document.xml；解析失败时退回 python-docx（如有）。
"""
import re
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*[%‰℃])?")
CITE_RE = re.compile(r"\[\d+(?:\s*[,\-–]\s*\d+)*\]|\((?:[A-Z][A-Za-z\-']+)(?:\s+et\s+al\.)?,?\s*\d{4}[a-z]?\)|（[^（）]{0,24}?\d{4}[a-z]?）")
NEG_RE = re.compile(r"不(?!断|同|仅|管|论|少|知|得不)|未(?!来)|无(?!论|疑|数)|没有|非(?!常|凡)")
HEDGE_RE = re.compile(r"可能|提示|相关|倾向于|有望|估计|约|或许|推测|潜在|似乎|是否")
COND_RE = re.compile(r"在[^，。]{1,20}(?:情况下|条件下|时)|当[^，。]{1,15}时|如果|若|倘若|前提")
ID_RE = re.compile(r"(?<![A-Za-z0-9])(?:E|e)(\d{1,2})(?![0-9])")


# ---------------------------------------------------------------- 读稿
def read_docx(path):
    """返回 [{text, highlighted, has_number}]。highlighted 为黄色等高亮 run 拼出的文本。"""
    paras = []
    try:
        z = zipfile.ZipFile(path)
        root = ET.fromstring(z.read("word/document.xml"))
        for p in root.iter(W + "p"):
            runs, hl = [], []
            for r in p.iter(W + "r"):
                t = "".join(x.text or "" for x in r.iter(W + "t"))
                if not t:
                    continue
                c = None
                rpr = r.find(W + "rPr")
                if rpr is not None:
                    h = rpr.find(W + "highlight")
                    if h is not None:
                        c = h.get(W + "val")
                runs.append(t)
                if c and c.lower() not in ("none",):
                    hl.append(t)
            text = "".join(runs).strip()
            if text:
                paras.append({"text": text, "highlighted": "".join(hl).strip()})
        return paras
    except Exception:
        pass
    try:
        import docx  # 可选依赖
        d = docx.Document(path)
        for p in d.paragraphs:
            text = (p.text or "").strip()
            if not text:
                continue
            hl = []
            for r in p.runs:
                try:
                    if r.font.highlight_color is not None:
                        hl.append(r.text or "")
                except Exception:
                    pass
            paras.append({"text": text, "highlighted": "".join(hl).strip()})
    except Exception as e:
        raise RuntimeError("无法解析 docx（标准库与 python-docx 均失败）：%s" % e)
    return paras


def read_text(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    paras = [{"text": x.strip(), "highlighted": ""} for x in re.split(r"\n\s*\n|\n", t) if x.strip()]
    return paras


def read_any(path):
    return read_docx(path) if path.lower().endswith(".docx") else read_text(path)


# ---------------------------------------------------------------- 目标定位
def find_targets(paras):
    """按编号 E01… 或高亮片段定位目标段。返回 [{id, paragraph, span}]。"""
    by_id, order = {}, []
    for i, p in enumerate(paras):
        txt = p["text"]
        m = ID_RE.search(txt)
        if m:
            tid = "E%02d" % int(m.group(1))
        elif p.get("highlighted"):
            tid = None
        else:
            continue
        if tid:
            if tid in by_id:
                continue
            by_id[tid] = {"id": tid, "paragraph": txt, "span": p.get("highlighted") or txt}
        else:
            tid = "H%02d" % (len(order) + 1)
            by_id[tid] = {"id": tid, "paragraph": txt, "span": p.get("highlighted") or txt}
        order.append(tid)
    out = [by_id[t] for t in order]
    # 若编号在段落之外（如上一段独立成行的 "E01"），已按首现去重；同段多编号时按各编号切分
    return out


# ---------------------------------------------------------------- 保护与改写
def protected_tokens(text):
    return {
        "numbers": sorted(NUM_RE.findall(text)),
        "citations": sorted(CITE_RE.findall(text)),
        "negations": len(NEG_RE.findall(text)),
        "hedges": sorted(HEDGE_RE.findall(text)),
        "conditions": sorted(COND_RE.findall(text)),
    }


def is_safe_span(span):
    """被删/被替换的片段不得携带数字、引文、否定、限定、条件。"""
    if NUM_RE.search(span) or CITE_RE.search(span):
        return False
    if NEG_RE.search(span) or HEDGE_RE.search(span) or COND_RE.search(span):
        return False
    return True


def load_rules(path):
    import json
    return json.load(open(path, encoding="utf-8"))


def rewrite_text(text, rules):
    """逐条规则套用；每次替换前检查被删片段是否安全；返回 (new_text, applied, skipped)。"""
    applied, skipped = [], []
    cur = text
    for r in rules["rules"]:
        pat = re.compile(r["pattern"], re.I if r.get("icase") else 0)
        m = pat.search(cur)
        if not m:
            continue
        whole = m.group(0)
        reps = r.get("keep_groups")
        if r.get("guard", True):
            # 逐个匹配判断；只替换安全片段
            def _repl(mm):
                seg = mm.group(0)
                # 保留组时检查被替换掉的整段仍安全
                if not is_safe_span(seg):
                    skipped.append({"rule": r["id"], "reason": "片段含受保护要素", "seg": seg[:40]})
                    return seg
                new = seg
                for g in reps or []:
                    new = new.replace(g, "")
                for lit in r.get("literals") or []:
                    new = new.replace(lit, "")
                if r.get("to") is not None and not reps and not r.get("literals"):
                    new = mm.expand(r["to"])
                return new
            new = pat.sub(_repl, cur)
        else:
            new = pat.sub(r.get("to", ""), cur)
        if new != cur:
            applied.append({"rule": r["id"], "type": r.get("type", ""), "name": r.get("name", r["id"])})
            cur = new
    cur = re.sub(r"[ \t]{2,}", " ", cur)
    cur = re.sub(r"^[，,、；;：:]\s*", "", cur)
    cur = re.sub(r"([，,；;]){2,}", r"\1", cur)
    return cur.strip(), applied, skipped


def split_long(text, limit_cn=80, limit_en=220):
    """过长句在连接词处断句，不产生 <8 字碎句。返回 (new_text, split_count)。"""
    if len(text) <= limit_cn and len(text) <= limit_en:
        return text, 0
    if len(re.findall(r"[\u4e00-\u9fff]", text)) >= 20:
        parts = re.split(r"[，,]\s*(?=(?:同时|此外|并且|而且|从而|进而|因此|但|然而|另外))", text)
        if len(parts) <= 1:
            return text, 0
        out, buf = [], ""
        for i, p in enumerate(parts):
            if i == 0:
                buf = p
                continue
            cand = buf + "。" + p
            if len(cand) > limit_cn + 40 and len(buf) > 25:
                out.append(buf + "。")
                buf = p
            else:
                buf = cand
        out.append(buf if buf.endswith(("。", "！", "？", ".")) else buf + "。")
        res = "".join(out).replace("。。", "。")
        return res, len(out) - 1
    return text, 0


def reverify(before, after):
    """保真复核：数字/引文/否定数量/限定词/条件均须保留。返回 (ok, diffs)。"""
    diffs = []
    pb, pa = protected_tokens(before), protected_tokens(after)
    for k in ("numbers", "citations", "hedges", "conditions"):
        if pb[k] != pa[k]:
            missing = [x for x in pb[k] if x not in pa[k]]
            added = [x for x in pa[k] if x not in pb[k]]
            diffs.append({"kind": k, "missing": missing[:8], "added": added[:8]})
    if pb["negations"] != pa["negations"]:
        diffs.append({"kind": "negations", "before": pb["negations"], "after": pa["negations"]})
    return (len(diffs) == 0), diffs


def rewrite_target(t, rules):
    para = t["paragraph"]
    new, applied, skipped = rewrite_text(para, rules)
    new, nsplit = split_long(new)
    ok, diffs = reverify(para, new)
    if not ok:
        return {"id": t["id"], "original": para, "revised": para, "status": "保持原样",
                "applied": [], "protected": protected_tokens(para),
                "note": "改写触发保真回退，原样保留；差异：%s" % diffs}
    # 删除后残句过短（只删不立导致语义不完整）→ 回退原样并登记待复核
    cn_before = len(re.findall(r"[\u4e00-\u9fff]", para))
    cn_after = len(re.findall(r"[\u4e00-\u9fff]", new))
    if cn_before >= 20 and cn_after < max(12, 0.45 * cn_before):
        return {"id": t["id"], "original": para, "revised": para, "status": "保持原样",
                "applied": [], "protected": protected_tokens(para),
                "note": "删改后残句过短（%d→%d 汉字），回退原样，需人工改写" % (cn_before, cn_after)}
    if new.strip() == para.strip():
        return {"id": t["id"], "original": para, "revised": para, "status": "保持原样",
                "applied": [], "protected": protected_tokens(para),
                "note": "未命中需要处理的 AI 式表达，原样保留"}
    return {"id": t["id"], "original": para, "revised": new, "status": "已改写",
            "applied": applied, "split": nsplit, "protected": protected_tokens(para), "note": ""}


def process(paras, rules):
    targets = find_targets(paras)
    rows = [rewrite_target(t, rules) for t in targets]
    return rows