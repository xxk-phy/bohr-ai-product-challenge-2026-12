# -*- coding: utf-8 -*-
"""selftest.py — 对冻结公开任务 C01/C02/C03 做端到端回归。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from validate_artifacts import main as _unused  # noqa: F401 (保证脚本同目录可导入)


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    if p.returncode != 0:
        raise RuntimeError("command failed: %s\n%s\n%s" % (" ".join(cmd), p.stdout, p.stderr))
    return p.stdout.strip()


def load(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def check_case(case_dir, out_dir):
    run([sys.executable, os.path.join(HERE, "build_glossary.py"), "--input", case_dir, "--out", out_dir])
    run([sys.executable, os.path.join(HERE, "validate_artifacts.py"), "--out", out_dir, "--input", case_dir])
    return {n: load(os.path.join(out_dir, n + ".json")) for n in
            ("terms", "pending", "sources", "evidence", "changes", "run-log", "result")}


def main():
    errors = []
    report = {}
    with tempfile.TemporaryDirectory(prefix="glossary-selftest-") as td:
        outputs = {}
        for cid in ("C01", "C02", "C03"):
            src = os.path.join(ROOT, "public-task", cid)
            out = os.path.join(td, "out_" + cid)
            data = check_case(src, out)
            outputs[cid] = data
            report[cid] = {"terms": len(data["terms"]), "pending": len(data["pending"]),
                           "sources": len(data["sources"]), "evidence": len(data["evidence"]),
                           "changes": len(data["changes"]), "validation_pass": data["result"]["validation"]["pass"]}
        c1, c2, c3 = outputs["C01"], outputs["C02"], outputs["C03"]
        if len(c1["terms"]) != 4 or len(c1["pending"]) != 2:
            errors.append("C01 rows: expected 4 collected / 2 pending")
        if {p["reason"] for p in c1["pending"]} != {"concept_mismatch", "missing"}:
            errors.append("C01 pending reason mismatch")
        t1 = next(t for t in c1["terms"] if t["id"] == "T001")
        if t1.get("merged_from") != ["T004"]:
            errors.append("C01 T004 merge target missing")
        if len(c2["terms"]) != 6 or len(c2["pending"]) != 0:
            errors.append("C02 rows: expected 6 terms / 0 pending")
        if {t["zh"] for t in c2["terms"]} != {"比表面积", "孔容", "孔径分布", "吸脱附等温线", "回滞环", "微孔"}:
            errors.append("C02 term set mismatch")
        t2 = next(t for t in c3["terms"] if t["id"] == "T002")
        t3 = next(t for t in c3["terms"] if t["id"] == "T003")
        if t2["en"] != "pore volume":
            errors.append("C03 T002 correspondence not corrected")
        if "2 nm" not in t3.get("boundary", "") or "50 nm" not in t3.get("boundary", ""):
            errors.append("C03 T003 boundary not updated")
        if not any(p.get("reason") == "access_failed" and p.get("zh") == "回滞环" for p in c3["pending"]):
            errors.append("C03 hysteresis access_failed pending missing")
        src4 = next((s for s in c3["sources"] if s["id"] == "S04"), {})
        if src4.get("duplicate_of") != "S01":
            errors.append("C03 duplicate source entry not mapped to S01")
        req_ids = {c.get("request_id") for c in c3["changes"] if c.get("version") == "C03"}
        if req_ids != {"R1", "R2", "R3", "R4", "R5", "R6"}:
            errors.append("C03 change requests not all logged: %s" % sorted(x for x in req_ids if x))
        for cid, data in outputs.items():
            if not data["result"].get("validation", {}).get("pass"):
                errors.append("%s result.validation missing" % cid)
    report["pass"] = not errors
    report["errors"] = errors
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if not errors else 1)


if __name__ == "__main__":
    main()
