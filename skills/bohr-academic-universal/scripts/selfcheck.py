"""selfcheck.py — 交付前自检：核对 /app/output/result.json 是否满足平台输出契约。

用法: python scripts/selfcheck.py --case /input/case.json --out /app/output
只读检查，不改动交付物；输出 JSON 报告并写 validation.json。
"""
import argparse
import json
import os
import sys


def load(fp):
    try:
        with open(fp, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def contract_keys(case):
    c = None
    if isinstance(case, dict):
        c = case.get("output_contract")
        if not c:
            for v in case.values():
                if isinstance(v, dict) and v.get("output_contract"):
                    c = v["output_contract"]
                    break
    keys = []
    if isinstance(c, dict):
        keys = list(c.keys())
    elif isinstance(c, list):
        for it in c:
            if isinstance(it, str):
                keys.append(it)
            elif isinstance(it, dict):
                k = it.get("name") or it.get("field") or it.get("key")
                if k:
                    keys.append(k)
    return keys


def nonempty(v):
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict, tuple)):
        return len(v) > 0
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--out", default="/app/output")
    a = ap.parse_args()
    case = load(a.case) or {}
    rj = os.path.join(a.out, "result.json")
    res = load(rj)
    problems = []
    if res is None:
        problems.append("result.json 缺失或不是合法 JSON")
        res = {}
    keys = contract_keys(case)
    missing = [k for k in keys if not nonempty(res.get(k))]
    if missing:
        problems.append("output_contract 必填字段为空: " + ", ".join(missing))
    cid = None
    for k in ("case_id", "caseId", "id"):
        if isinstance(case.get(k), (str, int)) and str(case.get(k)).strip():
            cid = str(case.get(k))
            break
    if cid and str(res.get("case_id", "")) != cid:
        problems.append("case_id 不一致: result=%r case=%r" % (res.get("case_id"), cid))
    if not nonempty(res.get("text")):
        problems.append("text 为空（应为完整正文）")
    for k in ("evidence", "uncertainties"):
        if k not in res:
            problems.append("缺少字段: " + k)
    files = []
    for root, _d, fs in os.walk(a.out):
        for f in fs:
            files.append(os.path.relpath(os.path.join(root, f), a.out).replace("\\", "/"))
    if "report.md" not in files:
        problems.append("缺少 /app/output/report.md（完整正文）")
    report = {"passed": not problems, "checked_case": a.case, "contract_keys": keys,
              "missing_contract_fields": missing, "output_files": sorted(files),
              "problems": problems,
              "note": "自检只验证交付格式与完整性，不替代真实计算与来源核对。"}
    try:
        json.dump(report, open(os.path.join(a.out, "validation.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    except Exception:
        pass
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())