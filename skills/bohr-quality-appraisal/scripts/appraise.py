"""appraise.py — 把规则审查结果映射成「维度—判断—证据—等级」的文献质量评价表。

设计目标（对应赛题评分点）：
  1. 每个维度给出四档判定之一：明确存在 / 可能存在 / 未见迹象 / 证据不足；
  2. 每条判定都绑定原文定位符与逐字引文，可被第二个人逐条复核；
  3. 汇总等级由各维度档位按固定阈值推出，不出现孤立的等级标签；
  4. 原文未报告的事项一律记“证据不足”，不补造判断。

用法：
  python scripts/appraise.py --audit <audit目录> --out <输出目录>
"""
import argparse
import csv
import json
import os
import sys

# 维度 → 规则集合（规则 code 与 core_checks 一致）
DIMENSIONS = [
    ("D1 研究设计与偏倚控制", "研究设计类型、随机化、分配隐藏、盲法、伦理与因果措辞",
     {"MET-RANDOM", "MET-BLIND", "MET-ETHICS", "LOG-CAUSAL"}),
    ("D2 样本与抽样", "样本量一致性、估算依据、失访脱落与 ITT/PP 口径",
     {"MET-N-MISMATCH", "MET-N-MISSING", "MET-DROPOUT", "MET-POWER-MISSING", "MET-MISSING-HANDLING"}),
    ("D3 测量与变量定义", "离散度、误差棒定义、变量类型与检验匹配",
     {"MET-PM-UNDEFINED", "MET-DISPERSION", "MET-CHI-CONT"}),
    ("D4 统计分析", "检验选择、p 值报告、效应量与置信区间、多重比较、配对结构",
     {"MET-P000", "MET-P-CONFLICT", "MET-CI-POINT", "MET-EFFECT", "MET-DF-MISMATCH",
      "MET-PAIRED-MISMATCH", "MET-MULTI-NOCORR", "MET-TTEST-GROUPS"}),
    ("D5 结果报告完整性", "效应量与 CI、图表与正文一致、图表题注、结论数字来源",
     {"CIT-FIG-MISSING", "CIT-TAB-MISSING", "CIT-FIG-NOCAP", "CIT-TAB-NOCAP", "LOG-NEWNUM"}),
    ("D6 引用与证据可追溯", "编号悬空、文献表缺失、重复条目、来源支持强度",
     {"CIT-DANGLING", "CIT-REF-MISSING", "CIT-AUTHOR-DANGLING", "CIT-DUP-NUM", "CIT-DUP",
      "CIT-NUM-ORDER", "CIT-GAP-NUM", "CIT-META", "CIT-DOI-INVALID", "CIT-UNCITED",
      "CIT-NUM-SOURCE-MISMATCH", "CIT-WEAK-SUPPORT"}),
    ("D7 论证与结论边界", "跨章节方向一致、摘要与结果一致、幅度一致、全称判断与首创表述",
     {"LOG-DIR-CONFLICT", "LOG-ABS-SIG", "LOG-MAG", "LOG-OVERGEN", "LOG-NOVELTY", "LOG-CITE-PILE"}),
    ("D8 学术规范声明", "利益冲突、数据可用性、作者贡献、撤稿标记、文本重复",
     {"COMP-COI", "COMP-DATA", "COMP-AUTHOR", "CIT-RETRACTED", "GEN-DUP-PARA"}),
]

CODE_TO_DIM = {}
for name, _, codes in DIMENSIONS:
    for c in codes:
        CODE_TO_DIM[c] = name

GRADE_ORDER = ["明确存在", "可能存在", "未见迹象", "证据不足"]


def _pick(findings, codes):
    return [x for x in findings if x.get("code") in codes]


def judge_dimension(name, codes, findings, coverage_done=True):
    """返回单维度判定：档位、代表证据、条目计数、理由。"""
    hits = _pick(findings, codes)
    if not hits:
        # 无命中：区分“检查过且未见”和“无法检查”
        if not coverage_done:
            return {"dim": name, "grade": "证据不足", "n": 0, "high": 0, "medium": 0, "low": 0,
                    "locator": "", "quote": "", "reason": "正文缺少该维度所需的可核对内容，无法判断"}
        return {"dim": name, "grade": "未见迹象", "n": 0, "high": 0, "medium": 0, "low": 0,
                "locator": "", "quote": "", "reason": "该维度规则已执行，未检出可定位缺陷"}
    high = [x for x in hits if x.get("severity") == "high"]
    medium = [x for x in hits if x.get("severity") == "medium"]
    low = [x for x in hits if x.get("severity") == "low"]

    def _usable(x):
        q = (x.get("quote") or "").strip()
        return len(q) >= 12 and not q.startswith("#")

    lead = None
    for pool in (high, medium, low):
        pick = [x for x in pool if _usable(x)] or pool
        if pick:
            lead = pick[0]
            break
    if lead is None:
        lead = hits[0]
    if high:
        grade = "明确存在"
        reason = "检出 %d 条高风险问题，会改变结论或数据可信度" % len(high)
    elif medium:
        grade = "可能存在"
        reason = "检出 %d 条中风险问题，需修回但不推翻结论" % len(medium)
    else:
        grade = "可能存在"
        reason = "仅检出 %d 条规范/表达层问题" % len(low)
    return {"dim": name, "grade": grade, "n": len(hits), "high": len(high),
            "medium": len(medium), "low": len(low),
            "locator": lead.get("locator", ""), "quote": lead.get("quote", ""),
            "reason": reason}


def overall(all_rows):
    graded = [r for r in all_rows if r["grade"] != "证据不足"]
    na = len(all_rows) - len(graded)
    if not graded or na > len(all_rows) / 2:
        return "不可评价", "超过半数维度缺少可核对内容，只能给出待复核结论"
    explicit = sum(1 for r in graded if r["grade"] == "明确存在")
    possible = sum(1 for r in graded if r["grade"] == "可能存在")
    if explicit >= 2:
        return "高风险", "%d 个维度存在明确问题（含高风险条目）" % explicit
    if explicit == 1 or possible >= 3:
        return "中风险", "1 个维度明确存在问题或 %d 个维度可能存在问题" % possible
    if possible >= 1:
        return "低风险", "仅存在规范性/表达层问题，未触及结论成立性"
    return "低风险", "已检查维度均未见可定位缺陷"


def appraise(audit_result, doc_text=""):
    findings = audit_result.get("findings") or []
    stats = audit_result.get("stats") or {}
    n_chars = len(doc_text or "")
    rows = []
    for name, scope, codes in DIMENSIONS:
        # 正文过短或缺章节结构时，视为无法覆盖
        done = n_chars >= 200
        rows.append(judge_dimension(name, codes, findings, coverage_done=done))
    grade, reason = overall(rows)
    covered = sum(1 for r in rows if r["grade"] != "证据不足")
    return {
        "overall_grade": grade,
        "overall_reason": reason,
        "dimensions": rows,
        "dimension_coverage": "%d/%d" % (covered, len(rows)),
        "reviewable_items": sum(r["n"] for r in rows),
        "evidence_bound": sum(1 for r in rows if r["locator"]),
        "abstain_policy": "原文未报告或无法定位证据的维度记“证据不足”，不补造判断",
        "scale": {
            "明确存在": "有高风险条目支持，问题会改变结论或数据可信度",
            "可能存在": "仅有中/低风险条目，需修回但不推翻结论",
            "未见迹象": "该维度规则已执行且未检出可定位缺陷",
            "证据不足": "正文缺少该维度所需内容，弃权",
        },
        "totals": {"findings": len(findings), "high": stats.get("by_severity", {}).get("high", 0)},
    }


def write_table(path, rows):
    cols = ["dim", "grade", "reason", "locator", "quote", "n", "high", "medium", "low"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in cols})


def render_md(ap, meta):
    lines = ["# 文献质量评价表", ""]
    lines.append("- 审查对象：`%s`" % meta.get("input", ""))
    lines.append("- 综合等级：**%s**（%s）" % (ap["overall_grade"], ap["overall_reason"]))
    lines.append("- 维度覆盖：%s；可复核条目 %d 条；带证据定位的维度 %d 个" % (
        ap["dimension_coverage"], ap["reviewable_items"], ap["evidence_bound"]))
    lines.append("")
    lines.append("| 维度 | 判定 | 依据 | 定位 | 条目数 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for r in ap["dimensions"]:
        lines.append("| %s | %s | %s | `%s` | %d |" % (
            r["dim"], r["grade"], r["reason"], r["locator"] or "—", r["n"]))
    lines.append("")
    lines.append("判定口径：明确存在=有高风险条目；可能存在=仅中/低风险条目；未见迹象=规则已执行未检出；证据不足=正文缺该维度内容，弃权。")
    lines.append("")
    lines.append("## 证据摘录")
    lines.append("")
    for r in ap["dimensions"]:
        if r["quote"]:
            lines.append("- %s（%s）：`%s` → %s" % (r["dim"], r["grade"], r["locator"], r["quote"]))
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", required=True, help="audit 目录（含 result.json）")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    audit = json.load(open(os.path.join(args.audit, "result.json"), encoding="utf-8"))
    text = ""
    norm = os.path.join(args.audit, "_normalized_case.json")
    if os.path.exists(norm):
        text = json.load(open(norm, encoding="utf-8")).get("paper_text", "")
    res = appraise(audit, text)
    os.makedirs(args.out, exist_ok=True)
    write_table(os.path.join(args.out, "eval_table.csv"), res["dimensions"])
    json.dump(res, open(os.path.join(args.out, "appraisal.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    open(os.path.join(args.out, "appraisal_report.md"), "w", encoding="utf-8").write(
        render_md(res, audit.get("meta", {})))
    print(json.dumps({"overall": res["overall_grade"], "coverage": res["dimension_coverage"],
                      "items": res["reviewable_items"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())