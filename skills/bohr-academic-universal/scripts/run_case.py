"""run_case.py — 通用学术技能包入口：按题面/材料自动路由到 8 个引擎之一，否则走通用材料研判。

评测时：python scripts/run_case.py --case /input/case.json --out /app/output
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import platform_io as P

ROUTES = [
    ("judge", ["语境判别", "应修改", "应保留", "候选锚点", "AI 特征是否构成编辑问题"], "judge_run"),
    ("hedge", ["防御性表达", "防御性", "hedging", "hedge"], "hedge_run"),
    ("rewrite", ["保真改写", "AI 特征如何改得更好", "改写稿", "去 AI 味", "AI味", "AI 味"], "rewrite_run"),
    ("stats", ["统计分析与结果解读", "效应量", "置信区间", "假设检验", "p 值", "描述统计", "推断统计"], "stats_run"),
    ("anomaly", ["异常分析", "实验结果解释", "异常点", "拐点", "平台期", "读数"], "anomaly_run"),
    ("clean", ["数据清洗", "缺失值", "异常值", "重复记录", "单位换算", "数据质量报告", "宽表"], "clean_run"),
    ("manuscript", ["论文写作", "手稿", "章节", "稿件初稿", "学术写作"], "manuscript_run"),
    ("doc", ["文档解析", "文献文档", "版面分析", "PDF 解析", "pdf解析", "表格结构"], "doc_run"),
]


def load_text_hints(case_file, case_meta):
    parts = []
    if case_file:
        d = os.path.dirname(os.path.abspath(case_file))
        for name in ("task.md", "task-instruction.txt", "task.txt", "readme.md"):
            fp = os.path.join(d, name)
            if os.path.isfile(fp):
                parts.append(open(fp, encoding="utf-8", errors="replace").read()[:20000])
    if isinstance(case_meta, dict):
        try:
            parts.append(json.dumps({k: v for k, v in case_meta.items() if k != "output_contract"},
                                    ensure_ascii=False)[:12000])
        except Exception:
            pass
    return "\n".join(parts)


def pick_mode(hints):
    for mode, keys, mod in ROUTES:
        if any(k in hints for k in keys):
            return mode, mod
    return "generic", None


def list_materials(in_dir, case_meta, case_file):
    files = []
    if case_meta is not None:
        try:
            for p in P.case_paths(case_meta, case_file):
                if os.path.isfile(p):
                    files.append(p)
        except Exception:
            pass
    if os.path.isdir(in_dir):
        for r, d, fs in os.walk(in_dir):
            d[:] = [x for x in d if x not in ("skills", "__pycache__", ".git")]
            for f in fs:
                fp = os.path.join(r, f)
                if P.is_excluded(fp) or fp in files:
                    continue
                files.append(fp)
    seen, out = set(), []
    for fp in sorted(files):
        k = os.path.normcase(os.path.abspath(fp))
        if k not in seen:
            seen.add(k)
            out.append(fp)
    return out


NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:\s*(?:%|‰|℃|mg|g|kg|mL|μL|L|mM|μM|nM|nm|μm|mm|cm|km|h|min|s|K|Pa|eV|Hz|V|mV|A|Ω))?")
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s，。；;]+")


def read_text_any(fp, max_chars=200000):
    ext = os.path.splitext(fp)[1].lower()
    if ext in (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml", ".tex", ".py", ".html", ".xml"):
        try:
            return open(fp, encoding="utf-8", errors="replace").read()[:max_chars]
        except Exception:
            return ""
    if ext == ".docx":
        try:
            import zipfile
            from xml.etree import ElementTree as ET
            z = zipfile.ZipFile(fp)
            root = ET.fromstring(z.read("word/document.xml"))
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            return "\n".join("".join(t.text or "" for t in p.iter(ns + "t")) for p in root.iter(ns + "p"))[:max_chars]
        except Exception:
            return ""
    if ext == ".pdf":
        try:
            import fitz
            d = fitz.open(fp)
            return "\n".join(pg.get_text() for pg in d)[:max_chars]
        except Exception:
            return ""
    return ""


def generic_main(case_file, case_meta, in_dir, out_dir, hints):
    os.makedirs(out_dir, exist_ok=True)
    files = list_materials(in_dir, case_meta, case_file)
    inv, numbers, dois, headings, alltext = [], [], [], [], []
    for fp in files:
        txt = read_text_any(fp)
        name = os.path.basename(fp)
        inv.append({"file": name, "chars": len(txt)})
        alltext.append((name, txt))
        for ln in txt.splitlines():
            if ln.lstrip().startswith("#"):
                headings.append(ln.strip()[:100])
        numbers += NUM_RE.findall(txt)[:200]
        dois += DOI_RE.findall(txt)
    # 题面中的要求条目（编号行/要点行）
    reqs = [ln.strip() for ln in hints.splitlines() if re.match(r"^\s*(\d+[\.、)]|[-*•])\s+\S", ln)][:20]
    # 缺口：题面提到但材料中完全没出现的关键名词（粗筛）
    gap_words = [w for w in ("对照组", "参考文献", "DOI", "统计", "缺失", "异常", "图表", "单位", "样本量")
                 if w in hints and not any(w in t for _, t in alltext)]
    L = ["# 任务研判报告（通用模式）", "",
         "## 1. 材料清单", ""]
    for x in inv:
        L.append("- %s（%d 字符）" % (x["file"], x["chars"]))
    if not inv:
        L.append("- 未在 /input 下发现可读材料。")
    L += ["", "## 2. 题面要求条目（逐条对照）", ""]
    L += ["- %s" % r for r in reqs] or ["- 题面未解析到编号要求条目。"]
    L += ["", "## 3. 材料中可直接引用的事实片段", ""]
    shown = 0
    for name, txt in alltext:
        for ln in txt.splitlines():
            s = ln.strip()
            if s and NUM_RE.search(s) and len(s) <= 220:
                L.append("- [%s] %s" % (name, s))
                shown += 1
                if shown >= 40:
                    break
        if shown >= 40:
            break
    if shown == 0:
        L.append("- 未抽取到含数字的陈述句。")
    L += ["", "## 4. 章节/标题线索", ""]
    L += ["- %s" % h for h in headings[:20]] or ["- 无 Markdown 标题。"]
    L += ["", "## 5. 缺口与待确认", ""]
    L += ["- 题面提及但材料未出现的关键词：%s" % ("、".join(gap_words) if gap_words else "无")]
    L.append("- DOI 条目：%d 条" % len(dois))
    L.append("- 本模式为通用研判，未对领域结论做推断；涉及数值结论请以材料原文为准。")
    text = "\n".join(L)
    open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8").write(text)
    checks = {"materials_found": bool(files), "report_written": True}
    checks["passed"] = bool(files)
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(out_dir, "validation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    result = {"case_id": P.find_case_id(case_meta) if case_meta else "case",
              "status": "ok" if files else "no_input", "mode": "generic",
              "stats": {"materials": len(files), "numbers": len(numbers), "dois": len(dois)},
              "text": text, "inventory": inv, "evidence": [{"file": x["file"]} for x in inv],
              "uncertainties": [{"note": "通用模式仅做材料研判，未执行领域专用引擎"}], "validation": validation}
    P.finalize(result, case_meta, out_dir)
    print(json.dumps({"status": result["status"], "mode": "generic", "stats": result["stats"]}, ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--case")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--mode", default=None)
    args, _unknown = ap.parse_known_args()
    os.makedirs(args.out, exist_ok=True)
    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None
    in_dir = args.input_dir
    if not os.path.isdir(in_dir) and case_file:
        in_dir = os.path.dirname(os.path.abspath(case_file))
    hints = load_text_hints(case_file, case_meta)
    mode, mod = pick_mode(hints) if not args.mode else (args.mode, next((m for k, ks, m in ROUTES if k == args.mode), None))

    if mode == "generic" or mod is None:
        generic_main(case_file, case_meta, in_dir, args.out, hints)
        return
    # 调用对应引擎的 main：把 argv 改成它认识的参数
    sys.argv = [mod + ".py", "--case", case_file or "/input/case.json", "--out", args.out]
    if "--input-dir" in sys.argv:
        pass
    m = __import__(mod)
    try:
        m.main()
    except SystemExit as e:
        if e.code not in (0, None):
            raise
    # 补写 mode 字段
    rj = os.path.join(args.out, "result.json")
    if os.path.isfile(rj):
        try:
            d = json.load(open(rj, encoding="utf-8"))
            d["mode"] = mode
            json.dump(d, open(rj, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        except Exception:
            pass


if __name__ == "__main__":
    main()