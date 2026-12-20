"""core_anomaly.py — 实验结果解释与异常分析（纯标准库）。

输入：含标识列（样本/批次/通道/孔位/时间点）与数值读数列的表格。
输出：趋势描述、稳健 z（MAD）异常点、按证据强度排序的原因候选、可执行复核步骤、后续实验建议。
所有结论都能回指到数据行号与列名；不做无依据的机理断言。
"""
import csv
import math
import re

NUM_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")
CONTROL_WORDS = ("control", "ctrl", "对照", "blank", "阴性", "vehicle", "mock", "wt", "正常", "基线")
TIME_HINTS = ("time", "时间", "hour", "day", "cycle", "min", "sec", "分钟", "小时", "天", "轮次", "周期", "iteration")
ID_HINTS = ("sample", "id", "样本", "编号", "孔", "well", "name", "名称")
BATCH_HINTS = ("batch", "批", "lot", "plate", "板", "批次")
CHAN_HINTS = ("channel", "通道", "孔位", "well", "lane", "group", "组", "arm", "treatment", "处理")


def parse_num(s):
    if s is None:
        return None
    t = str(s).strip().replace(",", "")
    if t in ("", "-", "—", "NA", "na", "N/A", "null", "None", "NaN", "缺失"):
        return None
    if NUM_RE.match(t):
        try:
            v = float(t)
            return v if v == v else None
        except Exception:
            return None
    return None


def load_table(path, delim=None):
    text = open(path, encoding="utf-8-sig", errors="replace").read().splitlines()
    if not text:
        return [], []
    if delim is None:
        delim = "\t" if ("\t" in text[0] and "," not in text[0]) else ","
    rows = list(csv.reader(text, delimiter=delim))
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    headers = [h.strip() for h in rows[0]]
    data = []
    for i, r in enumerate(rows[1:], start=2):
        r = (r + [""] * len(headers))[:len(headers)]
        d = {headers[j]: r[j].strip() for j in range(len(headers))}
        d["_row"] = i
        data.append(d)
    return headers, data


def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return float("nan")
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def mad(xs, med=None):
    if not xs:
        return float("nan")
    med = median(xs) if med is None else med
    return median([abs(x - med) for x in xs])


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def sd(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def fmt(x, nd=3):
    if x is None or (isinstance(x, float) and (x != x or x in (float("inf"), float("-inf")))):
        return "NA"
    return ("%." + str(nd) + "f") % x


def classify(headers, data):
    num_cols, cat_cols = [], []
    for h in headers:
        vals = [parse_num(d.get(h, "")) for d in data]
        nn = sum(1 for v in vals if v is not None)
        ne = sum(1 for d in data if str(d.get(h, "")).strip())
        if ne and nn >= max(1, int(0.8 * ne)) and ne >= 2:
            num_cols.append(h)
        else:
            cat_cols.append(h)
    return num_cols, cat_cols


def find_id_col(cat_cols, data):
    for h in cat_cols:
        low = h.lower()
        if any(k in low for k in ID_HINTS):
            return h
    for h in cat_cols:
        uniq = len(set(d.get(h, "") for d in data))
        if uniq >= max(2, int(0.8 * len(data))):
            return h
    return cat_cols[0] if cat_cols else None


def find_time_col(num_cols, headers, cat_cols, data):
    for h in num_cols:
        if any(k in h.lower() for k in TIME_HINTS):
            return h
    for h in cat_cols:
        if any(k in h.lower() for k in TIME_HINTS):
            return h
    return None


def find_control_col(cat_cols, data, id_col):
    for h in cat_cols:
        if h == id_col:
            continue
        levels = set(str(d.get(h, "")).strip().lower() for d in data)
        for w in CONTROL_WORDS:
            if any(w == lv or w in lv for lv in levels):
                return h
    return None


def is_control_val(v):
    lv = str(v).strip().lower()
    return any(w == lv or w in lv for w in CONTROL_WORDS)


def robust_z(vals_by_key, key_fn):
    groups = {}
    for d, v in vals_by_key:
        groups.setdefault(key_fn(d), []).append((d, v))
    out = {}
    for g, items in groups.items():
        xs = [v for _, v in items]
        med = median(xs)
        m = mad(xs, med)
        for d, v in items:
            z = 0.6745 * (v - med) / m if m > 0 else (0.0 if v == med else float("inf"))
            out[(d["_row"], g)] = {"median": med, "mad": m, "z": z}
    return out


def best_dim(cat_cols, data, id_col, control_col):
    """挑一个用于稳健 z 分组的维度：批次/通道/组优先，否则全局。"""
    for h in cat_cols:
        if h in (id_col, control_col):
            continue
        low = h.lower()
        if any(k in low for k in BATCH_HINTS + CHAN_HINTS):
            lv = set(d.get(h, "") for d in data)
            if 2 <= len(lv) <= max(2, len(data) // 2):
                return h
    return None


def analyze(headers, data, opts=None):
    opts = opts or {}
    num_cols, cat_cols = classify(headers, data)
    id_col = find_id_col(cat_cols, data)
    control_col = opts.get("control") or find_control_col(cat_cols, data, id_col)
    time_col = opts.get("time") or find_time_col(num_cols, headers, cat_cols, data)
    dim = opts.get("dim") or best_dim(cat_cols, data, id_col, control_col)
    res = {"id_col": id_col, "control_col": control_col, "time_col": time_col, "dim": dim,
           "num_cols": num_cols, "measures": {}, "n_rows": len(data)}
    for h in num_cols:
        if h in (time_col,):
            continue
        pairs = [(d, parse_num(d.get(h, ""))) for d in data]
        pairs = [(d, v) for d, v in pairs if v is not None]
        xs = [v for _, v in pairs]
        if len(xs) < 3:
            continue
        med, m = median(xs), mad(xs)
        zmap = robust_z(pairs, (lambda d: d.get(dim, "")) if dim else (lambda d: "_all"))
        # 全局 z 也留一份
        gmed, gm = median(xs), mad(xs)
        anomalies = []
        for d, v in pairs:
            gz = 0.6745 * (v - gmed) / gm if gm > 0 else 0.0
            k = d["_row"]
            zz = min((zz["z"] for (r, g), zz in zmap.items() if r == k), default=gz)
            if abs(gz) >= 3.5 or abs(zz) >= 3.5:
                anomalies.append({"row": d["_row"], "id": d.get(id_col, "") if id_col else "row%d" % d["_row"],
                                  "value": v, "global_z": gz, "group_z": zz, "group": d.get(dim, "") if dim else "",
                                  "raw": {c: d.get(c, "") for c in headers if c != "_row" and c not in num_cols},
                                  "dev_from_median_pct": (100.0 * (v - med) / med) if med else None})
        # 对照偏离
        ctrl_stats = None
        if control_col:
            cv = [v for d, v in pairs if is_control_val(d.get(control_col, ""))]
            if len(cv) >= 2:
                ctrl_stats = {"n": len(cv), "mean": mean(cv), "sd": sd(cv)}
                for a in anomalies:
                    a["dev_from_control_sd"] = ((a["value"] - ctrl_stats["mean"]) / ctrl_stats["sd"]) if ctrl_stats["sd"] else None
        # 趋势
        trend = None
        if time_col:
            tp = []
            for d, v in pairs:
                tv = parse_num(d.get(time_col, "")) if isinstance(d.get(time_col, ""), str) else None
                tv = v if tv is None and isinstance(d.get(time_col), (int, float)) else tv
                if tv is not None:
                    tp.append((tv, v))
            tp.sort()
            if len(tp) >= 3:
                ts = [t for t, _ in tp]
                vs = [v for _, v in tp]
                mt, mv = mean(ts), mean(vs)
                den = sum((t - mt) ** 2 for t in ts)
                slope = sum((t - mt) * (v - mv) for t, v in zip(ts, vs)) / den if den else 0.0
                jumps = [(abs(vs[i + 1] - vs[i]), ts[i], vs[i], ts[i + 1], vs[i + 1]) for i in range(len(vs) - 1)]
                jmax = max(jumps) if jumps else None
                rng = max(vs) - min(vs)
                tail = vs[-3:]
                plateau = rng > 0 and (max(tail) - min(tail)) <= 0.1 * rng
                trend = {"n_points": len(tp), "slope": slope,
                         "change_pct": (100.0 * (vs[-1] - vs[0]) / vs[0]) if vs[0] else None,
                         "first": (ts[0], vs[0]), "last": (ts[-1], vs[-1]),
                         "max_jump": {"abs": jmax[0], "from": [jmax[1], jmax[2]], "to": [jmax[3], jmax[4]]} if jmax else None,
                         "plateau_tail": plateau}
        res["measures"][h] = {"n": len(xs), "median": med, "mad": m, "min": min(xs), "max": max(xs),
                              "control": ctrl_stats, "anomalies": anomalies, "trend": trend}
    return res


def candidates_for(res, mname, a, all_anom_ids):
    """按证据强度给出该异常点的原因候选（每条含支持证据与排除/反证）。"""
    me = res["measures"][mname]
    dim = res["dim"]
    id_col = res["id_col"]
    cands = []
    same_dim = [x for x in me["anomalies"] if x is not a and dim and x["group"] == a["group"]]
    if dim and len(same_dim) >= 1:
        cands.append({"cause": "批次/维度效应（%s=%s）" % (dim, a["group"]), "strength": "强",
                      "support": "同一 %s=%s 下有 %d 个异常点（%s）" % (
                          dim, a["group"], len(same_dim) + 1, ", ".join(x["id"] for x in same_dim[:4])),
                      "exclude": "若该 %s 的对照/校准日志正常，则不能仅凭同组异常归因，需平行重复验证" % dim})
    if abs(a["global_z"]) >= 10 or (a.get("dev_from_median_pct") is not None and abs(a["dev_from_median_pct"]) >= 300):
        cands.append({"cause": "录入或单位错误（小数点/数量级）", "strength": "强" if abs(a["global_z"]) >= 10 else "中",
                      "support": "稳健 z=%s，相对中位数偏离 %s%%" % (fmt(a["global_z"], 1), fmt(a.get("dev_from_median_pct"), 0)),
                      "exclude": "若原始仪器导出与录入一致且重复实验可复现，则排除录入错误"})
    if len(me["anomalies"]) == 1:
        cands.append({"cause": "单点随机离群 / 加样或操作失误", "strength": "中",
                      "support": "该指标仅此 1 个异常点（稳健 z=%s），其余样本均在阈值内" % fmt(a["global_z"], 1),
                      "exclude": "若该样本平行重复仍异常，则不是随机离群"})
    if a.get("dev_from_control_sd") is not None and abs(a["dev_from_control_sd"]) >= 3:
        cands.append({"cause": "处理响应异常（超出对照分布）", "strength": "中",
                      "support": "偏离对照均值 %s 个 SD（对照 n=%d）" % (fmt(a["dev_from_control_sd"], 1), me["control"]["n"]),
                      "exclude": "若异常也出现在对照组样本或空白中，则更可能是测量/批次问题而非处理效应"})
    if me.get("trend") and me["trend"]["slope"] and a["value"] is not None:
        # 若最近时间点出现异常，提示时间漂移
        tr = me["trend"]
        if tr["first"][0] is not None and tr["last"][0] is not None and abs(tr["slope"]) > 0:
            cands.append({"cause": "时间漂移 / 仪器响应变化", "strength": "弱",
                          "support": "该指标随 %s 的线性斜率=%s，首末变化 %s%%" % (res["time_col"], fmt(tr["slope"], 4), fmt(tr["change_pct"], 1)),
                          "exclude": "若异常点不在漂移方向末端或斜率的符号与异常方向相反，则证据不足"})
    if not cands:
        cands.append({"cause": "原因不明（证据不足）", "strength": "弱", "support": "现有数据未命中任何可归因模式",
                      "exclude": "需补充对照、重复或设备日志后再判断"})
    order = {"强": 0, "中": 1, "弱": 2}
    cands.sort(key=lambda x: order.get(x["strength"], 3))
    return cands


def verification_steps(res, mname, a):
    id_col = res["id_col"] or "行号"
    me = res["measures"][mname]
    steps = [
        "回查原始数据第 %d 行（%s=%s）的 %s 列读数，与仪器导出文件逐位核对是否一致。" % (
            a["row"], id_col, a["id"], mname),
        "核对所在 %s=%s 的校准记录、试剂批次与设备日志，确认同期是否有维护/换液/换批。" % (
            res["dim"] or "分组", a["group"]) if res["dim"] else "核对采集时段（第 %d 行前后）的设备日志与校准记录。" % a["row"],
    ]
    if a.get("dev_from_control_sd") is not None:
        steps.append("把该点与对照组（%s=%s，n=%d，均值 %s，SD %s）对照，确认偏离方向与大小；检查对照行是否有同类偏离。" % (
            res["control_col"], "对照", me["control"]["n"], fmt(me["control"]["mean"]), fmt(me["control"]["sd"])))
    steps.append("对 %s=%s 补做至少 3 个平行重复：重复正常→判为加样/操作失误；重复仍异常→判为样本或处理真实差异。" % (id_col, a["id"]))
    if len([x for x in me["anomalies"] if x is not a and res["dim"] and x["group"] == a["group"]]) >= 1:
        steps.append("抽查同一 %s=%s 下的其余样本（含正常点），确认是否是整组偏移。" % (res["dim"], a["group"]))
    return steps


def followups(res, mname, a):
    out = ["下一轮补做该样本的 3 个独立平行重复，并在报告中保留原始读数与行号。"]
    if res["dim"]:
        out.append("在 %s 维度上随机化分配样本/顺序，避免 %s=%s 系统性偏移再次影响结论。" % (res["dim"], res["dim"], a["group"]))
    if res["control_col"]:
        out.append("每块/每批加设内对照或空白孔，便于区分批次效应与处理效应。")
    if res["time_col"] and res["measures"][mname].get("trend") and abs(res["measures"][mname]["trend"]["slope"] or 0) > 0:
        out.append("在 %s 轴上加密采样点（尤其在最大跳变附近），以区分真实拐点与漂移。" % res["time_col"])
    if abs(a["global_z"]) >= 10:
        out.append("下一轮上机前增加数据录入复核（双人核对或自动校验数量级）。")
    return out