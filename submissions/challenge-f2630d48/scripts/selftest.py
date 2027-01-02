#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end synthetic regression test for the G04 label editor (no binary files shipped)."""
import json
import os
import shutil
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import edit_labels
import figtext


def make_demo(path):
    w, h = 900, 620
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    try:
        f = ImageFont.truetype(figtext.find_font("English", "sans", False)[0], 26)
    except Exception:
        f = ImageFont.load_default()
    d.rectangle([90, 70, 830, 520], outline=(40, 40, 40), width=3)
    for i in range(5):
        y = 480 - i * 85
        d.line([(90, y), (830, y)], fill=(225, 225, 225), width=1)
    d.line([(200, 480), (330, 350), (480, 300), (620, 180), (760, 150)], fill=(31, 119, 180), width=5)
    d.text((320, 535), "Temprature (C)", fill=(10, 10, 10), font=f)
    d.text((120, 155), "CO2 uptake", fill=(10, 10, 10), font=f)
    d.text((570, 410), "Sampl A", fill=(10, 10, 10), font=f)
    im.save(path, dpi=(300, 300))


def main():
    report_path = None
    if "--report" in sys.argv:
        i = sys.argv.index("--report")
        if i + 1 < len(sys.argv):
            report_path = sys.argv[i + 1]
    tmp = tempfile.mkdtemp(prefix="g04_selftest_")
    try:
        inp = os.path.join(tmp, "input")
        out = os.path.join(tmp, "output")
        os.makedirs(inp)
        img = os.path.join(inp, "figure.png")
        make_demo(img)
        case = {
            "case_id": "G04-SYN-01",
            "input_image": "figure.png",
            "target_language": "bilingual",
            "font": {"family": "sans"},
            "output_contract": {
                "required": ["edited_image", "label_check", "language", "report"],
                "fields": {
                    "edited_image": "string path to the edited image",
                    "label_check": "object containing label audit checks",
                    "language": "string output language version",
                    "report": "string summary",
                },
            },
            "labels": [
                {"id": "temp", "old_text": "Temprature (C)", "zh": "温度", "en": "Temperature (°C)",
                 "bbox": [300, 520, 560, 575]},
                {"id": "co2", "old_text": "CO2 uptake", "zh": "CO₂ 吸附量", "en": "CO₂ uptake",
                 "bbox": [105, 140, 330, 190]},
                {"id": "sample", "old_text": "Sampl A", "correct_text": "Sample A",
                 "bbox": [550, 395, 730, 445]},
            ],
        }
        with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
            json.dump(case, f, ensure_ascii=False, indent=2)
        with open(os.path.join(inp, "task.md"), "w", encoding="utf-8") as f:
            f.write("# G04 文字修正与中英双语排版\n将错误标签修正为给定准确文字，并按中英双语排版。\n")
        info = edit_labels.inspect_case(inp)
        assert info["edit_count"] == 3, info
        assert info["missing_bbox_count"] == 0
        res = edit_labels.run(inp, out)
        assert res["overall_pass"] is True, res
        assert res["language"] == "bilingual"
        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            r = json.load(f)
        for k in ("edited_image", "label_check", "language", "report", "case_id"):
            assert k in r, (k, r.keys())
        assert r["edited_image"] == "edited_figure.png"
        im0 = np.array(Image.open(img).convert("RGB"))
        im1 = np.array(Image.open(os.path.join(out, "edited_figure.png")).convert("RGB"))
        assert im0.shape == im1.shape
        diff = np.any(im0 != im1, axis=2)
        assert diff.sum() > 0
        # Outside all bboxes: zero changes
        allowed = np.zeros(diff.shape, bool)
        for c in json.load(open(os.path.join(out, "edit_plan.json"), encoding="utf-8"))["changes"]:
            x0, y0, x1, y1 = c["bbox_px"]
            allowed[y0:y1, x0:x1] = True
        assert int((diff & ~allowed).sum()) == 0
        check = json.load(open(os.path.join(out, "label_check.json"), encoding="utf-8"))
        assert check["all_labels_verified"] is True
        assert check["layout_checks"]["outside_planned_changed_pixels"] == 0
        # Unit-test rich text normalization without corrupting identifiers
        assert figtext.normalize_text("CO_2 uptake") == "CO_{2} uptake"
        assert figtext.normalize_text("sample_name") == "sample_name"
        assert figtext.parse_rich_line("m^2")[1].style == "sup"
        summary_payload = {
            "selftest": "PASS",
            "scope": "synthetic case only; no hidden-test score claims",
            "input": {"size": [900, 620], "labels": 3, "language": "bilingual"},
            "assertions": {
                "result_json_contract_fields_present": ["edited_image", "label_check", "language", "report", "case_id"],
                "label_check_all_labels_verified": True,
                "outside_planned_changed_pixels": 0,
                "output_dimensions_unchanged": True,
                "rich_text_normalization_unit_tests": ["CO_2", "sample_name preserved", "m^2 superscript"],
            },
            "label_summary": [
                {"id": c["id"], "font_size": c["font_size"], "expanded": c["expanded"],
                 "fits_box": c["fits_box"], "exact_text_match": c["exact_text_match"],
                 "status": c["status"]}
                for c in res["check"]["checks"]
            ],
            "totals": res["check"]["totals"],
            "overall_pass": bool(res["overall_pass"]),
        }
        if report_path:
            os.makedirs(os.path.dirname(os.path.abspath(report_path)) or ".", exist_ok=True)
            with open(report_path, "w", encoding="utf-8") as f:
                json.dump(summary_payload, f, ensure_ascii=False, indent=2)
        print(json.dumps({"selftest": "PASS", "summary": res["check"]["totals"],
                          "language": res["language"], "overall_pass": res["overall_pass"],
                          "report": os.path.abspath(report_path) if report_path else None}, ensure_ascii=False))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
