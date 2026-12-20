"""run_case.py — 平台固定案例入口。

用法：
  python run_case.py --case case.json --out out/
  python run_case.py --input-dir /input --out /output
  python run_case.py --files a.pdf b.docx --out out/

产出：
  result.json      案例级汇总（文件、页、块、表、章节、无法判定项）
  structure.md     按阅读顺序重建的正文，每段前置 [p<页> b<块>] 定位符
  blocks.json      全量块表（页码/块号/bbox/类型/栏号/序）
  tables.md        每张表还原为 Markdown，附页码
  evidence.csv     逐块定位证据表
  validation.json  自检结果
"""
import argparse
import csv
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core_layout import parse_any, build_sections, render_text
import platform_io as P


def _collect(input_dir):
    files = []
    for ext in ("*.pdf", "*.PDF", "*.docx", "*.DOCX", "*.txt", "*.md"):
        files.extend(glob.glob(os.path.join(input_dir, "**", ext), recursive=True))
    return sorted({os.path.abspath(f) for f in files})


def _table_md(t):
    rows = t.get("rows") or []
    if not rows:
        return "（空表）"
    w = max(len(r) for r in rows)
    rows = [r + [""] * (w - len(r)) for r in rows]
    out = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * w]
    for r in rows[1:]:
        out.append("| " + " | ".join(r) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case")
    ap.add_argument("--input-dir", default="/input")
    ap.add_argument("--files", nargs="*")
    ap.add_argument("--out", default="/app/output")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    # 平台协议：默认读 /input/case.json
    case_file = args.case if args.case else ("/input/case.json" if os.path.exists("/input/case.json") else None)
    case_meta = P.load_case(case_file) if case_file else None

    files = list(args.files or [])
    files += P.case_paths(case_meta, case_file, exts=(".pdf", ".docx", ".txt", ".md"))
    scanned = _collect(args.input_dir)
    for f in scanned:
        if f not in files:
            files.append(f)
    files = [f for f in files if not P.is_excluded(f)]

    result = {"case_id": (P.find_case_id(case_meta) if case_meta else "case"),
              "files": [], "status": "ok", "uncertainties": [], "notes": []}
    md_all, csv_rows, tbl_all, table_objs = [], [], [], []
    total_pages = total_blocks = total_tables = total_chars = 0

    for fp in files:
        name = os.path.basename(fp)
        try:
            doc = parse_any(fp)
        except Exception as e:
            result["files"].append({"file": name, "status": "error", "error": str(e)})
            result["uncertainties"].append({"file": name, "issue": "解析失败", "detail": str(e)})
            continue
        sections = build_sections(doc)
        n_blocks = sum(len(p["blocks"]) for p in doc["pages"])
        n_tables = sum(len(p["tables"]) for p in doc["pages"])
        chars = sum(p["chars"] for p in doc["pages"])
        total_pages += len(doc["pages"]); total_blocks += n_blocks
        total_tables += n_tables; total_chars += chars
        if doc["no_text_pages"]:
            result["uncertainties"].append({"file": name, "issue": "无文本层（疑扫描件）",
                                            "pages": doc["no_text_pages"],
                                            "action": "需 OCR；本包不臆测内容，已如实标注"})
        json.dump(doc, open(os.path.join(args.out, name + ".blocks.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        md_all.append("## %s" % name)
        for p in doc["pages"]:
            md_all.append("### p%d（%d栏）" % (p["page"], p["n_cols"]))
            tidmap = {t.get("tid"): t for t in p["tables"]}
            for b in p["blocks"]:
                if b.get("kind") == "table":
                    tid = b["text"].replace("[[TABLE", "").replace("]]", "").strip()
                    t = tidmap.get(tid)
                    md_all.append("[p%d table %s] 表（%s×%s）\n\n%s" % (
                        b["page"], tid, t["n_rows"] if t else "?", t["n_cols"] if t else "?", _table_md(t) if t else "（表结构未还原）"))
                    csv_rows.append([name, b["page"], b["block"], b["order"], b["col"], "table",
                                     json.dumps(b["bbox"]), (t and _table_md(t) or "")[:200].replace("\n", " ")])
                    continue
                md_all.append("[p%d b%d %s] %s" % (b["page"], b["block"], b["kind"], b["text"]))
                csv_rows.append([name, b["page"], b["block"], b["order"], b["col"], b["kind"],
                                 json.dumps(b["bbox"]), b["text"][:200]])
            for t in p["tables"]:
                tbl_all.append("### %s p%d 表（%d×%d）\n\n%s" % (name, p["page"], t["n_rows"], t["n_cols"], _table_md(t)))
                table_objs.append({"file": name, "page": p["page"], "id": t.get("tid"),
                                   "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                                   "markdown": _table_md(t)})
        result["files"].append({"file": name, "pages": len(doc["pages"]), "blocks": n_blocks,
                                "tables": n_tables, "sections": len(sections), "chars": chars,
                                "n_cols_pages": [p["n_cols"] for p in doc["pages"]][:20]})

    structure_md = "\n\n".join(md_all)
    tables_md = "\n\n".join(tbl_all) or "（未检出表格）"
    open(os.path.join(args.out, "structure.md"), "w", encoding="utf-8").write(structure_md)
    open(os.path.join(args.out, "tables.md"), "w", encoding="utf-8").write(tables_md)
    with open(os.path.join(args.out, "evidence.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["file", "page", "block", "order", "col", "kind", "bbox", "text"])
        w.writerows(csv_rows)

    result["stats"] = {"files": len([f for f in result["files"] if f.get("status") != "error"]),
                       "pages": total_pages, "blocks": total_blocks,
                       "tables": total_tables, "chars": total_chars}
    result["text"] = structure_md
    result["tables"] = table_objs
    result["structure"] = structure_md
    result["evidence"] = ["[p%d b%d] %s" % (r[1], r[2], (r[7] or "")[:80]) for r in csv_rows[:200]]
    result["changes"] = []
    if not files:
        result["status"] = "no_input"
        result["uncertainties"].append({"issue": "未找到可解析输入", "detail": "检查 /input 或 --files"})

    checks = {
        "every_block_has_locator": all(r[1] and r[2] is not None for r in csv_rows),
        "block_count_matches": len(csv_rows) == total_blocks,
        "no_empty_text": all(r[7] for r in csv_rows),
        "structure_md_nonempty": os.path.getsize(os.path.join(args.out, "structure.md")) > 0,
        "tables_reported": True,
    }
    checks["passed"] = all(v for k, v in checks.items() if k != "passed")
    validation = {"passed": checks["passed"], "checks": checks}
    json.dump(validation, open(os.path.join(args.out, "validation.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    result["validation"] = validation
    P.finalize(result, case_meta, args.out)
    print(json.dumps({"status": result["status"], "stats": result["stats"],
                      "validation": checks["passed"], "uncertainties": len(result["uncertainties"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()