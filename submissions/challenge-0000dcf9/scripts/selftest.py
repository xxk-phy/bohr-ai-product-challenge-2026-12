#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Synthetic end-to-end regression for G03 versioned local edits."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import figutils as fu  # noqa: E402


def make_base(path: str):
    w, h = 900, 600
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    # Left blue rectangle with black label "A"
    d.rectangle([80, 120, 280, 260], fill=(47, 111, 208), outline=(30, 70, 150), width=3)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 48)
    except Exception:
        font = ImageFont.load_default()
    d.text((165, 160), "A", fill=(10, 10, 10), font=font)
    # Right red circle
    d.ellipse([520, 130, 700, 310], fill=(214, 48, 47), outline=(150, 30, 30), width=3)
    # Protected black arrow / axis at bottom
    d.line([(340, 410), (780, 410)], fill=(0, 0, 0), width=5)
    d.polygon([(780, 410), (755, 398), (755, 422)], fill=(0, 0, 0))
    d.text((500, 380), "x", fill=(0, 0, 0), font=font)
    im.save(path, dpi=(150, 150))


def main():
    report_path = None
    if "--report" in sys.argv:
        report_path = sys.argv[sys.argv.index("--report") + 1]
    tmp = tempfile.mkdtemp(prefix="g03_selftest_")
    inp = os.path.join(tmp, "input")
    out = os.path.join(tmp, "output")
    os.makedirs(inp)
    v0 = os.path.join(inp, "figure_v0.png")
    make_base(v0)
    arr0, _, dpi = fu.load_rgb(v0)
    # Confirmed snapshot v1: left rectangle already recolored blue -> green; right circle & arrow unchanged.
    v1_arr, _, meta1 = fu.recolor(arr0, (80, 120, 280, 260), (44, 160, 44), old_color=(47, 111, 208))
    v1 = os.path.join(inp, "figure_v1.png")
    fu.save_like(v1_arr, v1, dpi=dpi)
    case = {
        "case_id": "selftest-g03-multiround",
        "task_type": "local_edit_version_protection",
        "versions": [
            {"version": "v0", "image": "figure_v0.png", "role": "original"},
            {"version": "v1", "image": "figure_v1.png", "role": "confirmed_base", "confirmed": True},
        ],
        "output_contract": {"required": ["modified_image", "comparison_image", "change_record"]},
        "rounds": [
            {
                "id": "r1", "base_version": "v1", "output_version": "v2",
                "target": {"description": "右侧红色圆形", "bbox": [515, 125, 705, 315]},
                "instruction": "把右侧红色圆形改成橙色圆角矩形",
                "change": {"type": "shape", "to_shape": "rounded_rect", "to_color": "#f08c1e"},
                "protected_regions": [{"bbox": [330, 360, 800, 460]}],
            },
            {
                "id": "r2", "base_version": "v2", "output_version": "v3",
                "target": {"description": "左侧绿色矩形", "bbox": [74, 114, 286, 266]},
                "instruction": "将左侧绿色矩形改为金属质感材质",
                "change": {"type": "material", "material": "metallic", "base_color": "#2ca02c"},
                "protected_regions": [{"bbox": [330, 360, 800, 460]}],
            },
        ],
    }
    with open(os.path.join(inp, "case.json"), "w", encoding="utf-8") as f:
        json.dump(case, f, ensure_ascii=False, indent=2)
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "local_edit.py")
    res = subprocess.run([sys.executable, script, "--input", inp, "--output", out],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        print(json.dumps({"selftest": "FAIL", "stage": "run", "stdout": res.stdout[-2000:], "stderr": res.stderr[-2000:]}, ensure_ascii=False))
        sys.exit(1)
    result = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
    final_arr, _, _ = fu.load_rgb(os.path.join(out, result["modified_image"]))
    v2_arr, _, _ = fu.load_rgb(os.path.join(out, "versions", "v2.png"))
    v3_arr, _, _ = fu.load_rgb(os.path.join(out, "versions", "v3.png"))
    # assertions
    checks = result["checks"]
    assert checks["all_rounds_applied"] and checks["rounds_applied"] == 2
    assert checks["all_rounds_changed_pixels_nonzero"], checks
    assert checks["protected_regions_unchanged"] is True
    assert checks["outside_target_changed_pixels"] == 0
    assert checks["previous_confirmed_changes_preserved"] is True
    assert checks["final_size_matches_original"] is True
    # round1 base must be the explicit confirmed v1 snapshot, not v0
    r1 = result["rounds"][0]
    r2 = result["rounds"][1]
    assert r1["base_sha256"] == fu.sha256_file(v1), (r1["base_sha256"], fu.sha256_file(v1))
    assert r2["base_sha256"] == fu.sha256_file(os.path.join(out, "versions", "v2.png"))
    # protected arrow region must equal v0/v1 exactly in final
    px0, py0, px1, py1 = 330, 360, 800, 460
    prot_same = bool(np.array_equal(final_arr[py0:py1, px0:px1], arr0[py0:py1, px0:px1]))
    assert prot_same
    # round 1 must not touch green rect region (outside target box) -> equals v1
    rg_same_after_r1 = bool(np.array_equal(v2_arr[120:260, 80:280], v1_arr[120:260, 80:280]))
    assert rg_same_after_r1
    # round 2 material must preserve round1 orange shape region
    orange_region_same = bool(np.array_equal(v3_arr[125:315, 515:705], v2_arr[125:315, 515:705]))
    assert orange_region_same
    # black label "A" inside left rect should survive material edit (neutral text preserved)
    label_a_pixels = (arr0[155:210, 155:205].max(axis=2) < 45)
    label_kept = float(np.all(np.abs(v3_arr[155:210, 155:205].astype(int) - 10) < 60, axis=2)[label_a_pixels].mean()) if label_a_pixels.any() else 0.0
    assert label_a_pixels.any() and label_kept > 0.9, label_kept
    # outputs exist and contract fields present
    for key in ("modified_image", "comparison_image", "change_record"):
        assert key in result, key
    assert os.path.isfile(os.path.join(out, result["modified_image"]))
    assert os.path.isfile(os.path.join(out, result["comparison_image"]))
    assert os.path.isfile(os.path.join(out, result["change_record"]))
    assert os.path.isfile(os.path.join(out, "change_log.json"))
    # edits.json manual mode smoke test (single recolor on v0, normalized bbox)
    edits = {"rounds": [{"id": "manual1", "base": "v0", "output": "manual_out",
                          "op": "recolor", "bbox": [0.09, 0.20, 0.31, 0.43], "new_color": "#1f77b4",
                          "old_color": "#2f6fd0", "protect": [[330, 360, 800, 460]]}]}
    edits_path = os.path.join(tmp, "edits.json")
    json.dump(edits, open(edits_path, "w", encoding="utf-8"))
    out2 = os.path.join(tmp, "output_manual")
    res2 = subprocess.run([sys.executable, script, "--input", inp, "--output", out2, "--edits", edits_path],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert res2.returncode == 0, res2.stderr[-1500:]
    r2res = json.load(open(os.path.join(out2, "result.json"), encoding="utf-8"))
    assert r2res["rounds"][0]["diff"]["changed_pixels"] > 500
    assert r2res["checks"]["protected_regions_unchanged"] is True
    assert r2res["checks"]["outside_target_changed_pixels"] == 0
    summary_payload = {
        "selftest": "PASS",
        "scope": "synthetic two-round case + manual edits.json smoke test; no hidden-test score claims",
        "input": {"size": [900, 600], "versions": ["v0", "v1(confirmed)"], "rounds": 2},
        "rounds": [
            {"id": r["id"], "op": r["op"], "base_version": r["base_version"], "output_version": r["output_version"],
             "changed_pixels": r["diff"]["changed_pixels"], "protected_changed_pixels": r["diff"]["protected_changed_pixels"],
             "outside_target_changed_pixels": r["diff"]["outside_allowed_changed_pixels"],
             "previous_preserved": r["checks"]["previous_confirmed_changes_preserved"]}
            for r in result["rounds"]
        ],
        "assertions": {
            "explicit_confirmed_base_v1_used": True,
            "round2_base_is_round1_output_v2": True,
            "protected_arrow_pixels_identical_to_original": prot_same,
            "round1_leaves_confirmed_green_rect_untouched": rg_same_after_r1,
            "round2_preserves_round1_orange_shape_region": orange_region_same,
            "neutral_black_label_inside_recolored_material_object_preserved": round(label_kept, 4),
            "manual_edits_json_mode_passed": True,
            "contract_fields_present": ["modified_image", "comparison_image", "change_record"],
        },
        "checks": checks,
        "overall_pass": True,
    }
    if report_path:
        os.makedirs(os.path.dirname(os.path.abspath(report_path)) or ".", exist_ok=True)
        json.dump(summary_payload, open(report_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"selftest": "PASS", "rounds": len(result["rounds"]),
                      "protected_unchanged": checks["protected_regions_unchanged"],
                      "label_kept": round(label_kept, 4), "report": os.path.abspath(report_path) if report_path else None}, ensure_ascii=False))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
