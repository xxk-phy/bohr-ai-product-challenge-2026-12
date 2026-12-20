"""core_layout.py — 版式感知的 PDF/DOCX 解析核心。

目标不是"抽出一段看起来像全文的文本"，而是给出可回溯的结构：
  每个文本块带页码、块号、bbox、类型（标题/正文/题注/脚注/参考文献）、
  所属栏号与阅读序号；表格单独还原行列；扫描件明确报无文本层。

只依赖 PyMuPDF（pymupdf / fitz）与 python-docx，均为可选依赖。
"""
import os
import re

HEAD_PATTERNS = [
    (re.compile(r"^\s*(摘\s*要|Abstract)\s*$", re.I), "abstract"),
    (re.compile(r"^\s*(关键词|Keywords?)\b", re.I), "keywords"),
    (re.compile(r"^\s*(参考文献|References)\s*$", re.I), "references"),
    (re.compile(r"^\s*(\d+(\.\d+)*)[\.\s、]+[A-Z\u4e00-\u9fa5]", re.I), "heading"),
    (re.compile(r"^\s*(图|表|Figure|Table)\s*\d+", re.I), "caption"),
    (re.compile(r"^\s*(注|Note)[:：]", re.I), "footnote"),
]
SECTION_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)[\.\s、]+\s*([^\n]{1,60})$")


def _norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def classify(text, font_size=None, is_bold=False, page_h=800):
    t = _norm(text)
    if not t:
        return "empty"
    for pat, kind in HEAD_PATTERNS:
        if pat.match(t):
            return kind
    if font_size and font_size >= 14 and len(t) <= 80:
        return "title"
    if is_bold and len(t) <= 60 and not t.endswith(("。", ".", "；", ";", "，")):
        return "heading"
    if len(t) <= 40 and t.endswith(("。", ".")) and re.match(r"^(图|表|Figure|Table)", t):
        return "caption"
    return "paragraph"


PAGENO_RE = re.compile(r"^(page|p\.?|第)?\s*[-–]?\s*\d{1,4}\s*[-–]?\s*(页|of\s+\d+)?$", re.I)


def _is_header_footer(block, page_h, page_w):
    y0, y1 = block["bbox"][1], block["bbox"][3]
    t = _norm(block.get("text", ""))
    short = len(t) <= 80
    if y1 <= page_h * 0.075:
        return True
    if y0 >= page_h * 0.88 and short and (PAGENO_RE.match(t) or len(t) <= 10):
        return True
    return False


def _column_of(block, page_w, n_cols, gutter):
    x0, x1 = block["bbox"][0], block["bbox"][2]
    if n_cols == 1:
        return 0
    mid = page_w / 2.0
    # 跨栏块（宽度超过版心 60%）单独标记
    if (x1 - x0) > page_w * 0.6:
        return -1
    return 0 if (x0 + x1) / 2 < mid else 1


def detect_columns(blocks, page_w):
    """双栏判据：左右两半各有多块，且几乎没有块横跨中缝（中缝是一条垂直空白带）。"""
    bs = [b for b in blocks if b.get("text")]
    if len(bs) < 5:
        return 1
    mid = page_w / 2.0
    left = sum(1 for b in bs if b["bbox"][2] <= mid + 2)
    right = sum(1 for b in bs if b["bbox"][0] >= mid - 2)
    cross = sum(1 for b in bs if b["bbox"][0] < mid - 8 and b["bbox"][2] > mid + 8)
    if left >= 2 and right >= 2 and cross <= max(1, len(bs) // 6):
        return 2
    return 1


def parse_pdf(path, max_pages=200):
    try:
        import pymupdf as fitz
    except Exception:
        try:
            import fitz
        except Exception as e:
            raise RuntimeError("需要 PyMuPDF：pip install pymupdf（%s）" % e)
    doc = fitz.open(path)
    pages = []
    no_text_pages = []
    for pno in range(min(doc.page_count, max_pages)):
        page = doc[pno]
        w, h = page.rect.width, page.rect.height
        raw = page.get_text("dict")
        blocks = []
        for b in raw.get("blocks", []):
            if b.get("type") != 0:
                continue
            txt_parts = []
            max_size = 0
            bold = False
            for line in b.get("lines", []):
                piece = "".join(span.get("text", "") for span in line.get("spans", []))
                for span in line.get("spans", []):
                    max_size = max(max_size, span.get("size", 0))
                    if "Bold" in (span.get("font") or ""):
                        bold = True
                txt_parts.append(piece)
            txt = ""
            for piece in txt_parts:
                piece = piece.strip()
                if not piece:
                    continue
                if not txt:
                    txt = piece
                elif txt.endswith("-"):
                    txt = txt[:-1] + piece          # 行末断词连字符：合并
                elif re.search(r"[\u4e00-\u9fa5]$", txt) and re.match(r"[\u4e00-\u9fa5]", piece):
                    txt += piece                    # 中文行间不加空格
                else:
                    txt += " " + piece
            if not txt:
                continue
            blocks.append({"text": txt, "bbox": list(b["bbox"]), "size": round(max_size, 1),
                           "bold": bold, "page": pno + 1, "block": len(blocks)})
        if not blocks:
            no_text_pages.append(pno + 1)
        body = [b for b in blocks if not _is_header_footer(b, h, w)]
        dropped = [b for b in blocks if _is_header_footer(b, h, w)]
        tables = []
        try:
            for ti, t in enumerate(page.find_tables().tables):
                rows = t.extract()
                tables.append({"tid": "p%dt%d" % (pno + 1, ti + 1), "page": pno + 1, "bbox": list(t.bbox),
                               "n_rows": len(rows), "n_cols": len(rows[0]) if rows else 0,
                               "rows": [[_norm(c) if c else "" for c in r] for r in rows]})
        except Exception:
            pass
        if tables:
            def _in_table(b):
                cx = (b["bbox"][0] + b["bbox"][2]) / 2
                cy = (b["bbox"][1] + b["bbox"][3]) / 2
                for t in tables:
                    x0, y0, x1, y1 = t["bbox"]
                    if x0 - 2 <= cx <= x1 + 2 and y0 - 2 <= cy <= y1 + 2:
                        return True
                return False
            kept = [b for b in body if not _in_table(b)]
            for idx, t in enumerate(tables):
                kept.append({"text": "[[TABLE %s]]" % t["tid"], "bbox": list(t["bbox"]),
                             "page": pno + 1, "block": 900 + idx, "size": 0,
                             "bold": False, "kind": "table"})
            body = kept
        n_cols = detect_columns(body, w)
        for b in body:
            b["col"] = _column_of(b, w, n_cols, w * 0.04)
            if b.get("kind") != "table":
                b["kind"] = classify(b["text"], b["size"], b["bold"], h)
        def _key(b):
            col = b["col"] if b["col"] >= 0 else 0
            return (col, round(b["bbox"][1], 1), round(b["bbox"][0], 1))
        ordered = sorted(body, key=_key)
        for i, b in enumerate(ordered):
            b["order"] = i
        pages.append({"page": pno + 1, "width": round(w, 1), "height": round(h, 1),
                      "n_cols": n_cols, "blocks": ordered,
                      "dropped_header_footer": [{"text": b["text"][:80], "bbox": b["bbox"]} for b in dropped],
                      "tables": tables,
                      "chars": sum(len(b["text"]) for b in ordered)})
    doc.close()
    return {"pages": pages, "no_text_pages": no_text_pages}


def parse_docx(path):
    try:
        import docx
    except Exception as e:
        raise RuntimeError("需要 python-docx：pip install python-docx（%s）" % e)
    d = docx.Document(path)
    blocks = []
    for i, p in enumerate(d.paragraphs):
        t = p.text.strip()
        if not t:
            continue
        style = (p.style.name or "").lower()
        kind = "heading" if "heading" in style or "标题" in style else classify(t)
        if style.startswith("title"):
            kind = "title"
        blocks.append({"text": t, "bbox": [0, 0, 0, 0], "page": 1, "block": i,
                       "col": 0, "order": len(blocks), "kind": kind, "size": 0, "bold": False})
    tables = []
    for t in d.tables:
        rows = [[_norm(c.text) for c in r.cells] for r in t.rows]
        tables.append({"page": 1, "bbox": [0, 0, 0, 0], "n_rows": len(rows),
                       "n_cols": len(rows[0]) if rows else 0, "rows": rows})
    return {"pages": [{"page": 1, "width": 0, "height": 0, "n_cols": 1, "blocks": blocks,
                       "dropped_header_footer": [], "tables": tables,
                       "chars": sum(len(b["text"]) for b in blocks)}],
            "no_text_pages": []}


def parse_any(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return parse_pdf(path)
    if ext == ".docx":
        return parse_docx(path)
    if ext in (".md", ".txt", ".json"):
        txt = open(path, encoding="utf-8", errors="replace").read()
        blocks = []
        for i, para in enumerate([p for p in txt.split("\n\n") if p.strip()]):
            t = para.strip()
            blocks.append({"text": t, "bbox": [0, 0, 0, 0], "page": 1, "block": i, "col": 0,
                           "order": i, "kind": classify(t), "size": 0, "bold": False})
        return {"pages": [{"page": 1, "width": 0, "height": 0, "n_cols": 1, "blocks": blocks,
                           "dropped_header_footer": [], "tables": [], "chars": len(txt)}],
                "no_text_pages": []}
    raise RuntimeError("不支持的输入类型：%s" % ext)


def build_sections(doc):
    """按标题块切章节，保留层级编号。"""
    sections = []
    cur = {"key": "S0", "title": "（未编号开头）", "level": 0, "blocks": []}
    for page in doc["pages"]:
        for b in page["blocks"]:
            if b["kind"] in ("heading", "abstract", "references", "keywords") or b["kind"] == "title":
                m = SECTION_RE.match(b["text"])
                if b["kind"] == "title":
                    continue
                if cur["blocks"] or cur["level"] == 0:
                    sections.append(cur)
                cur = {"key": "S%d" % (len(sections) + 1), "title": _norm(b["text"]),
                       "level": len((m.group(1) if m else "").split(".")) if m else 1,
                       "blocks": [b]}
            else:
                cur["blocks"].append(b)
    sections.append(cur)
    return [s for s in sections if s["blocks"]]


def render_text(doc, sections=None):
    out = []
    for page in doc["pages"]:
        for b in page["blocks"]:
            out.append(b["text"])
    return "\n".join(out)