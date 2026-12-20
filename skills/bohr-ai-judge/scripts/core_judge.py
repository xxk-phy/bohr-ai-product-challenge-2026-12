"""core_judge.py — 候选锚点的语境判别。

输出对每个候选项只做两件事：
  1. 判"应修改"或"应保留"（二选一，不给中间档）；
  2. 写清语境功能、可回查依据、处理方向。

原则：形式命中 ≠ 应修改。承担定义、方法顺序、证据限定、结论边界、引用、阴性结果的表达一律保护；
只有"形式痕迹且不承载信息"的才判修改。判不出证据时保守判保留，并写明理由。
"""
import json
import re


def load_rules(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_candidates(path):
    """候选清单：JSON（[{id, quote, type}] 或 {candidates:[...]}）或 MD/CSV 表格。"""
    if path.lower().endswith(".json"):
        data = json.load(open(path, encoding="utf-8"))
        if isinstance(data, dict):
            for k in ("candidates", "items", "anchors", "rows"):
                if isinstance(data.get(k), list):
                    data = data[k]
                    break
        out = []
        for i, c in enumerate(data, start=1):
            out.append({"id": str(c.get("id") or c.get("candidate_id") or "C%03d" % i),
                        "quote": (c.get("quote") or c.get("text") or c.get("sentence") or "").strip(),
                        "type": (c.get("type") or c.get("pattern") or "").strip()})
        return out
    text = open(path, encoding="utf-8", errors="replace").read()
    rows = []
    for line in text.splitlines():
        if "|" in line and not re.match(r"^\s*\|?[\s:-]+\|", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0] and cells[0].lower() not in ("id", "编号", "candidate"):
                rows.append({"id": cells[0], "quote": cells[1], "type": cells[2] if len(cells) > 2 else ""})
    return rows


def judge_one(cand, rules):
    q = cand["quote"]
    prot, mod = [], []
    for p in rules["protect_markers"]:
        m = re.search(p["pattern"], q, re.I)
        if m:
            prot.append({"id": p["id"], "category": p["category"], "function": p["function"],
                         "direction": p["direction"], "matched": m.group(0)})
    for p in rules["modify_markers"]:
        m = re.search(p["pattern"], q, re.I)
        if m:
            mod.append({"id": p["id"], "category": p["category"], "function": p["function"],
                        "direction": p["direction"], "matched": m.group(0)})
    if prot:
        basis = "；".join("%s「%s」→ %s" % (p["id"], p["matched"], p["function"]) for p in prot)
        return {"id": cand["id"], "quote": q, "type": cand.get("type", ""),
                "decision": "应保留",
                "function": prot[0]["function"],
                "basis": basis,
                "direction": prot[0]["direction"],
                "rules": [p["id"] for p in prot] + [m["id"] for m in mod],
                "note": "含可改形式但同时承担实质功能，按保护优先判保留" if mod else ""}
    if mod:
        basis = "；".join("%s「%s」→ %s" % (m["id"], m["matched"], m["function"]) for m in mod)
        return {"id": cand["id"], "quote": q, "type": cand.get("type", ""),
                "decision": "应修改",
                "function": mod[0]["function"],
                "basis": basis,
                "direction": mod[0]["direction"],
                "rules": [m["id"] for m in mod], "note": ""}
    return {"id": cand["id"], "quote": q, "type": cand.get("type", ""),
            "decision": "应保留",
            "function": "未发现形式问题或实质功能冲突",
            "basis": "候选引文中既未命中保护标记，也未命中可改标记；按保守原则保留，避免误伤",
            "direction": "保留原文；如需处理请人工确认",
            "rules": [], "note": "低置信，保守"}


def summarize(results):
    n = len(results)
    n_mod = sum(1 for r in results if r["decision"] == "应修改")
    n_keep = n - n_mod
    cats = {}
    for r in results:
        cats[r["function"]] = cats.get(r["function"], 0) + 1
    return {"n_candidates": n, "n_modify": n_mod, "n_keep": n_keep,
            "modify_ratio": round(n_mod / n, 3) if n else 0.0,
            "function_distribution": cats}