"""core_hedge.py — 冗余防御性表达的识别与最小编辑。

三道闸门：
  1. 候选：句内命中 H 类短语（rules.hedge_patterns）；
  2. 保护：句内含 KEEP 标记（设计/统计/阴性/限制/数字）→ 整句保留并登记；
     例外：纯修辞类（众所周知/值得注意的是/可以说/似乎…）即使句内有 KEEP 也可删，因为它们不携带信息；
  3. 最小编辑：逐条删除后重扫，句首残留标点清理，删后过短或语法残缺 → 回退保留并进待确认。

不按否定词数量或删除字数计分。
"""
import json
import re

PURE_RHETORIC = {"H102", "H103", "H108", "H109", "H110", "H202", "H301"}
LEAD_PUNCT = "，、；：,;："
TAIL_PUNCT = "，、；：,;"


def load_rules(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def split_sentences(text):
    """按句末标点与换行切句，保留原文分隔符，保证可无损拼回。"""
    spans, buf, start = [], "", 0
    for i, ch in enumerate(text):
        buf += ch
        if ch in "。！？!?":
            spans.append((buf, start, i + 1))
            buf, start = "", i + 1
        elif ch == "." and (i + 1 == len(text) or text[i + 1] in " \n\t"):
            spans.append((buf, start, i + 1))
            buf, start = "", i + 1
        elif ch == "\n":
            spans.append((buf, start, i + 1))
            buf, start = "", i + 1
    if buf:
        spans.append((buf, start, len(text)))
    return spans


def keep_hits(sentence, rules):
    hits = []
    for cat, pats in rules["keep_markers"].items():
        for p in pats:
            if re.search(p, sentence, re.I):
                hits.append({"category": cat, "marker": p})
    return hits


def hedge_hits(sentence, rules):
    hits = []
    for r in rules["hedge_patterns"]:
        rep = r.get("replace", "")
        if "$" in rep:
            rep = re.sub(r"\$(\d)", r"\\\1", rep)
        for m in re.finditer(r["pattern"], sentence, re.I):
            try:
                out = m.expand(rep) if rep else ""
            except Exception:
                out = ""
            hits.append({"id": r["id"], "type": r["type"], "text": m.group(0),
                         "start": m.start(), "end": m.end(), "note": r["note"], "replace": out})
    return sorted(hits, key=lambda h: h["start"])


def tidy(s):
    s = re.sub(r"^[\s" + LEAD_PUNCT + r"]+", "", s)
    s = re.sub(r"[，、；：,;]{2,}", "，", s)
    s = re.sub(r"([。！？!?])[，、；：,;]+", r"\1", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\s+([，。！？；：])", r"\1", s)
    s = re.sub(r"([，。！？；：])\s+", r"\1", s)
    s = re.sub(r"（\s+", "（", s)
    s = re.sub(r"\s+）", "）", s)
    if s and not re.match(r"[\u4e00-\u9fa5]", s[0]):
        s = s[0].upper() + s[1:]
    return s


def valid(s):
    core = re.sub(r"[\s，。、；：,.;:！？!?（）()\"“”‘’]", "", s)
    if not core:
        return False
    if re.search(r"[\u4e00-\u9fa5]", core):
        return len(core) >= 8
    words = re.findall(r"[A-Za-z][A-Za-z\-']+", s)
    return len(words) >= 4 and s.lstrip()[:1].isupper()


def process_sentence(body, rules, done_ids=None):
    cur, removed = body, []
    done = set(done_ids or [])
    for _ in range(12):
        hits = [h for h in hedge_hits(cur, rules) if h["id"] not in done]
        if not hits:
            break
        progressed = False
        for h in hits:
            trial = tidy(cur[:h["start"]] + h["replace"] + cur[h["end"]:])
            if valid(trial):
                cur = trial
                removed.append(h)
                done.add(h["id"])
                progressed = True
                break
            done.add(h["id"])
        if not progressed:
            break
    return cur, removed, done


def process(text, rules):
    changes, keeps, pending, out = [], [], [], []
    for idx, (sent, s, e) in enumerate(split_sentences(text), start=1):
        tail = sent[len(sent.rstrip("\n")):] if sent.endswith("\n") else ""
        body = sent.rstrip("\n")
        hits = hedge_hits(body, rules)
        sid = "S%03d" % idx
        if not hits or not body.strip():
            out.append(sent)
            continue
        khits = keep_hits(body, rules)
        non_rhetoric = [h for h in hits if h["id"] not in PURE_RHETORIC]
        if khits and non_rhetoric:
            keeps.append({"sentence_id": sid, "sentence": body.strip(),
                          "keep_markers": khits,
                          "hedge_seen": [h["text"] for h in hits],
                          "decision": "保留：句内含设计/统计/阴性/限制/数字标记，且 H 类短语可能承载真实限定"})
            out.append(sent)
            continue
        new_body, removed, _ = process_sentence(body, rules)
        if not removed:
            pending.append({"sentence_id": sid, "sentence": body.strip(),
                            "issue": "命中 H 类但删除后句子不再成立，改为保留，待人工确认",
                            "candidates": [h["text"] for h in hits]})
            out.append(sent)
            continue
        for h in removed:
            changes.append({"sentence_id": sid, "rule": h["id"], "type": h["type"],
                            "removed_text": h["text"], "before": body.strip(), "after": new_body.strip(),
                            "note": h["note"]})
        out.append(new_body + tail)
    return "".join(out), changes, keeps, pending


def verify_preserved(original, revised, rules):
    def tokens(t):
        return re.findall(r"\d+(?:\.\d+)?\s*(?:%|mg|ml|kg|mmol|μm|nm|°C|K|h|min|s)?", t)
    o, r = tokens(original), tokens(revised)
    missing = [x for x in o if x not in r]
    return {"numbers_in_original": len(o), "numbers_in_revised": len(r), "missing": missing,
            "ok": len(missing) == 0}