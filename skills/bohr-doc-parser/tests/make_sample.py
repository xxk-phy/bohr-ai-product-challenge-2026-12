"""make_sample.py — 生成合成测试 PDF（双栏 + 页眉页脚 + 表格 + 分节），用于自检。

python make_sample.py out.pdf
"""
import sys

import pymupdf as fitz


BODY = [
    ("1 Introduction", "Wide-bandgap perovskites have attracted attention for tandem photovoltaics. "
     "The bandgap tunability enables integration with silicon bottom cells and improves efficiency."),
    ("2 Methods", "Films were spin-coated at 3000 rpm for 30 s and annealed at 100 degrees Celsius. "
     "Characterization used XRD, SEM and steady-state photoluminescence."),
    ("3 Results", "The champion device reached 21.4 percent efficiency with a fill factor of 0.81. "
     "Stability tests over 500 hours retained 92 percent of initial performance."),
]


def build(path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((200, 30), "Journal of Synthetic Examples, Vol. 1", fontsize=8)
    page.insert_text((40, 70), "Synthetic Two-Column Article", fontsize=16, fontname="helv")
    page.insert_text((40, 90), "A. Author, B. Author", fontsize=9)
    page.insert_text((40, 760), "Page 1", fontsize=8)
    left, right = 40, 310
    y_l = y_r = 120
    for i, (head, body) in enumerate(BODY):
        target_x = left if i % 2 == 0 else right
        if i % 2 == 0:
            page.insert_text((target_x, y_l), head, fontsize=11)
            page.insert_textbox(fitz.Rect(target_x, y_l + 6, target_x + 245, y_l + 90), body, fontsize=9)
            y_l += 100
        else:
            page.insert_text((target_x, y_r), head, fontsize=11)
            page.insert_textbox(fitz.Rect(target_x, y_r + 6, target_x + 245, y_r + 90), body, fontsize=9)
            y_r += 100
    page2 = doc.new_page(width=595, height=842)
    page2.insert_text((40, 70), "4 Table and References", fontsize=11)
    y = 100
    for row in [["Sample", "Eg (eV)", "PCE (%)"], ["A", "1.68", "19.1"], ["B", "1.72", "21.4"]]:
        x = 40
        for cell in row:
            page2.insert_text((x, y), cell, fontsize=9)
            x += 110
        y += 18
    page2.insert_text((40, y + 20), "References", fontsize=10)
    page2.insert_text((40, y + 36), "[1] Doe J. et al. Nature 2024, 1, 1-10.", fontsize=8)
    doc.save(path)
    doc.close()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "sample.pdf")
    print("ok")