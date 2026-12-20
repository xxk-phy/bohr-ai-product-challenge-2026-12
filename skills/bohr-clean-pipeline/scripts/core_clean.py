"""core_clean.py — 文献抽取数据的清洗与标准化核心。

设计原则（对应题面四问）：
  规得齐  字段靠 rules.field_rules 映射到 canonical 名，未命中的进 unmapped 清单；
  换得准  单位换算保留原值、规则号与公式，复合单位不硬换只标记；
  合得对  去重键 = (material_norm, metric_norm, condition)，同键异值判"重复实验"而非"重复记录"；
  追得回  每个改动写进 changelog（行号/字段/原值/新值/规则/公式），不敢确认的进 pending。

不编造：解析失败、区间值、越界值一律保留原样并标注，不用均值或插值填补。
"""
import csv
import json
import math
import os
import re

NUM_RE = re.compile(r"^([<>=~≈±])?\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)")
RANGE_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:-|–|~|至|to)\s*([+-]?\d+(?:\.\d+)?)\s*$")
MISSING_TOKENS = {"", "-", "—", "–", "na", "n/a", "n.a.", "nd", "n.d.", "null", "none", "?", "缺", "未报告", "未给出"}


def load_rules(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_table(path):
    """返回 (rows, headers, source_name)。支持 csv/tsv/json。"""
    ext = os.path.splitext(path)[1].lower()
    name = os.path.basename(path)
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        with open(path, encoding="utf-8-sig", newline="") as f:
            rd = list(csv.DictReader(f, delimiter=delim))
        headers = list(rd[0].keys()) if rd else []
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in rd]
        return rows, headers, name
    if ext == ".json":
        data = json.load(open(path, encoding="utf-8"))
        if isinstance(data, dict):
            for k in ("rows", "records", "data", "items", "table"):
                if isinstance(data.get(k), list):
                    data = data[k]
                    break
        if not isinstance(data, list):
            raise ValueError("JSON 结构无法识别为行列表")
        keys = []
        for r in data:
            if isinstance(r, dict):
                for k in r:
                    if k not in keys:
                        keys.append(k)
        rows = [{k: str(r.get(k, "")).strip() for k in keys} for r in data if isinstance(r, dict)]
        return rows, keys, name
    raise ValueError("不支持的表格式：%s" % ext)


def map_fields(headers, rules):
    """列名 → canonical。返回 mapping{原列: canonical+规则}、unmapped[]。"""
    mapping, unmapped = {}, []
    for h in headers:
        low = h.strip().lower()
        hit = None
        for r in rules["field_rules"]:
            if any(p in low for p in r["pattern"]):
                hit = r
                break
        if hit:
            mapping[h] = {"canonical": hit["canonical"], "unit": hit.get("unit", ""), "rule": hit["id"]}
        else:
            unmapped.append(h)
    return mapping, unmapped


def split_value_unit(raw):
    """拆出数值与单位。返回 (num, unit, raw_flags)。区间值返回 (low, high) 标记。"""
    s = (raw or "").strip()
    if s.lower() in MISSING_TOKENS:
        return None, "", {"missing": True}
    m = RANGE_RE.match(s)
    if m and s[0] not in "-−":
        return (float(m.group(1)), float(m.group(2))), "", {"range": True}
    m = NUM_RE.match(s)
    if not m:
        return None, "", {"unparsed": True}
    num = float(m.group(2))
    rest = s[m.end():].strip()
    unit = rest.strip() if rest else ""
    flags = {}
    if m.group(1):
        flags["approximate"] = m.group(1)
    return num, unit, flags


def convert(num, unit, target, rules, field_rule_id):
    """按单位规则换算，返回 (new_num, rule_id, formula) 或 (None, code, note)。"""
    u = (unit or "").strip()
    if not u:
        return num, "U000", "无单位，按目标单位原样解释"
    if target == "":
        return num, "U000", "非数值字段"
    for cu in rules.get("compound_unit_blacklist", []):
        if cu.lower().replace(" ", "") in u.lower().replace(" ", ""):
            return None, "X001", "复合单位（%s）不硬换算，保留原值并待确认" % cu
    if u == target:
        return num, "U000", "单位与目标一致，未改动"
    for r in rules["unit_rules"]:
        if r["from"] == u and r["to"] == target:
            if "offset" in r:
                return num + r["offset"], r["id"], r["formula"]
            return num * r["factor"], r["id"], r["formula"]
    return None, "X002", "未收录单位「%s」到「%s」的换算，保留原值待确认" % (u, target)


def norm_material(text, rules):
    t = (text or "").strip()
    if not t:
        return ""
    low = t.lower().replace(" ", "")
    for r in rules.get("synonym_rules", []):
        if r["field"] != "material":
            continue
        for canon, variants in r["map"].items():
            if isinstance(variants, dict):
                continue
            for v in (variants if isinstance(variants, list) else []):
                if v.lower().replace(" ", "").replace("₃", "3").replace("α-", "") == low.replace("₃", "3").replace("α-", ""):
                    return canon
    return t


def norm_metric(text, rules):
    t = (text or "").strip()
    if not t:
        return ""
    low = t.lower()
    for r in rules.get("synonym_rules", []):
        if r["field"] != "metric":
            continue
        for canon, variants in r["map"].items():
            if isinstance(variants, dict):
                continue
            for v in (variants if isinstance(variants, list) else []):
                if v.lower() in low or low in v.lower():
                    return canon
    return t


def check_range(field, value, rules):
    for r in rules.get("range_rules", []):
        if r["field"] == field and isinstance(value, (int, float)):
            if value < r["min"] or value > r["max"]:
                return r["id"], "越界：%s 不在 [%s, %s]" % (field, r["min"], r["max"])
    return None, None


def clean_rows(rows, headers, source, rules):
    mapping, unmapped = map_fields(headers, rules)
    changelog, pending, clean = [], [], []
    for i, row in enumerate(rows, start=1):
        rid = "%s#r%d" % (source, i)
        out = {"row_id": rid, "source": source}
        for h, meta in mapping.items():
            raw = row.get(h, "")
            canon = meta["canonical"]
            out[canon + "_raw"] = raw
            if canon in ("material", "metric", "condition", "source"):
                if canon == "material":
                    out["material_norm"] = norm_material(raw, rules)
                elif canon == "metric":
                    out["metric_norm"] = norm_metric(raw, rules)
                else:
                    out[canon] = raw
                continue
            num, unit, flags = split_value_unit(raw)
            if flags.get("missing"):
                out[canon] = ""
                pending.append({"row_id": rid, "field": canon, "issue": "缺值", "raw": raw, "rule": "M001"})
                continue
            if flags.get("range"):
                low, high = num
                out[canon] = ""
                out[canon + "_low"], out[canon + "_high"] = low, high
                pending.append({"row_id": rid, "field": canon, "issue": "区间值（%s-%s），未取中位" % (low, high),
                                "raw": raw, "rule": "M002"})
                continue
            if flags.get("unparsed"):
                out[canon] = ""
                pending.append({"row_id": rid, "field": canon, "issue": "无法解析为数值", "raw": raw, "rule": "M003"})
                continue
            new, rid_rule, formula = convert(num, unit, meta["unit"], rules, meta["rule"])
            if new is None:
                out[canon] = num
                pending.append({"row_id": rid, "field": canon, "issue": formula, "raw": raw, "rule": rid_rule})
                continue
            if unit and unit != meta["unit"] or abs(new - num) > 1e-12:
                changelog.append({"row_id": rid, "field": canon, "raw_value": raw, "old": num,
                                  "unit_from": unit or "(无)", "unit_to": meta["unit"],
                                  "new": new, "rule": rid_rule, "formula": formula})
            out[canon] = round(new, 6)
            bad, why = check_range(canon, new, rules)
            if bad:
                pending.append({"row_id": rid, "field": canon, "issue": why, "raw": raw, "rule": bad})
        if "source" not in out or not out.get("source"):
            out["source"] = source
        clean.append(out)
    return clean, changelog, pending, mapping, unmapped


def dedup(clean, rules):
    """同键同值 = 重复记录；同键异值 = 重复实验（列 pending，不合并）。"""
    tol = rules.get("dedup", {}).get("same_value_tol", 0.02)
    groups, dups, conflicts = {}, [], []
    for r in clean:
        key = (r.get("material_norm", ""), r.get("metric_norm", ""), r.get("condition", ""))
        if not any(key):
            continue
        val = None
        for k, v in r.items():
            if k in ("row_id", "source") or k.endswith("_raw") or k.endswith("_norm"):
                continue
            if isinstance(v, (int, float)):
                val = (k, v)
                break
        if val is None:
            continue
        metric_key = key + (val[0],)
        if metric_key not in groups:
            groups[metric_key] = []
        groups[metric_key].append((r["row_id"], val[1]))
    for k, items in groups.items():
        if len(items) < 2:
            continue
        vals = [v for _, v in items]
        spread = max(vals) - min(vals)
        base = max(abs(min(vals)), 1e-9)
        if spread <= tol * base:
            dups.append({"key": list(k), "rows": [i for i, _ in items], "values": vals,
                         "action": "判重复记录，建议保留首行"})
        else:
            conflicts.append({"key": list(k), "rows": [i for i, _ in items], "values": vals,
                              "action": "同键异值，判重复实验或条件差异，需人工确认，不合并"})
    return dups, conflicts


def write_csv(path, rows, fields=None):
    if not rows:
        open(path, "w", encoding="utf-8-sig").write("\n")
        return 0
    if fields is None:
        fields = []
        for r in rows:
            for k in r:
                if k not in fields:
                    fields.append(k)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return len(rows)