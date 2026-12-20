"""core_stats.py — 描述统计、假设检验、效应量、置信区间与结果解释（纯标准库）。

确定性实现：不插补缺失（整列按可用值计算并报告 n/missing）；重复行按整行完全一致去重并记录；
异常值按 IQR(1.5) 与 |z|>3 双标记，不剔除；两组比较按方差齐性选 Student 或 Welch t；非正态
（n<8 或 |偏度|>1）改用 Mann-Whitney U 正态近似；多组用单因素 ANOVA + eta^2 + Bonferroni 两两 Welch。
"""
import csv
import math
import re


# ---------------------------------------------------------------- 数值工具
def _betacf(a, b, x):
    MAXIT, EPS, FPMIN = 200, 3e-12, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < FPMIN:
        d = FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < FPMIN:
            d = FPMIN
        c = 1.0 + aa / c
        if abs(c) < FPMIN:
            c = FPMIN
        d = 1.0 / d
        de = d * c
        h *= de
        if abs(de - 1.0) < EPS:
            break
    return h


def betai(a, b, x):
    """正则化不完全 Beta I_x(a,b)。"""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1 - x) / b


def t_p2(t, df):
    """双侧 p 值。"""
    if df <= 0:
        return float("nan")
    x = df / (df + t * t)
    return betai(df / 2.0, 0.5, x)


def f_p(F, d1, d2):
    if F <= 0 or d1 <= 0 or d2 <= 0:
        return float("nan")
    x = d2 / (d2 + d1 * F)
    return betai(d2 / 2.0, d1 / 2.0, x)


def norm_p2(z):
    return math.erfc(abs(z) / math.sqrt(2.0))


def mean(xs):
    return sum(xs) / len(xs) if xs else float("nan")


def var(xs, ddof=1):
    if len(xs) <= ddof:
        return float("nan")
    m = mean(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - ddof)


def sd(xs, ddof=1):
    v = var(xs, ddof)
    return math.sqrt(v) if v == v and v >= 0 else float("nan")


def quantile(xs, q):
    """线性插值分位数（与 numpy 默认一致）。"""
    if not xs:
        return float("nan")
    s = sorted(xs)
    h = (len(s) - 1) * q
    lo, hi = int(math.floor(h)), int(math.ceil(h))
    return s[lo] + (h - lo) * (s[hi] - s[lo])


def skew(xs):
    n = len(xs)
    if n < 3:
        return float("nan")
    m, s = mean(xs), sd(xs)
    if not s:
        return 0.0
    return sum(((x - m) / s) ** 3 for x in xs) * n / ((n - 1) * (n - 2))


def fmt(x, nd=3):
    if x is None or (isinstance(x, float) and (x != x or x in (float("inf"), float("-inf")))):
        return "NA"
    return ("%." + str(nd) + "f") % x


# ---------------------------------------------------------------- 读数据
NUM_RE = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$")


def parse_num(s):
    if s is None:
        return None
    t = str(s).strip().replace(",", "").replace("％", "%")
    if t in ("", "-", "—", "–", "NA", "na", "N/A", "n/a", "NaN", "null", "None", "缺失", "未测", "未检测"):
        return None
    if t.endswith("%"):
        t = t[:-1]
    if NUM_RE.match(t):
        try:
            v = float(t)
            if v != v:
                return None
            return v
        except Exception:
            return None
    return None


def read_table(path):
    if path.lower().endswith((".tsv", ".tab")):
        rows = list(csv.reader(open(path, encoding="utf-8-sig", errors="replace"), delimiter="\t"))
    else:
        rows = list(csv.reader(open(path, encoding="utf-8-sig", errors="replace")))
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return [], []
    headers = [h.strip() for h in rows[0]]
    data = []
    for r in rows[1:]:
        r = (r + [""] * len(headers))[:len(headers)]
        data.append({headers[i]: r[i].strip() for i in range(len(headers))})
    return headers, data


# ---------------------------------------------------------------- 分析
GROUP_HINTS = ("group", "组", "groupname", "arm", "condition", "treatment", "class", "类别", "分组", "category", "cohort")
PAIR_HINTS = ("subject", "subject_id", "受试者", "被试", "id", "编号", "sample_id", "patient")


def classify_columns(headers, data):
    num_cols, cat_cols = [], []
    for h in headers:
        vals = [parse_num(d.get(h, "")) for d in data]
        n_num = sum(1 for v in vals if v is not None)
        nonempty = sum(1 for d in data if str(d.get(h, "")).strip())
        if nonempty and n_num >= max(1, int(0.8 * nonempty)) and nonempty >= 2:
            num_cols.append(h)
        else:
            cat_cols.append(h)
    return num_cols, cat_cols


def pick_group(cat_cols, data, num_cols):
    for h in cat_cols:
        levels = [d.get(h, "") for d in data if str(d.get(h, "")).strip()]
        uniq = list(dict.fromkeys(levels))
        if 2 <= len(uniq) <= 6 and len(levels) >= len(uniq):
            low = h.lower()
            if any(k in low for k in GROUP_HINTS):
                return h
    # 次选：任何 2–5 水平的低基数类别列（跳过 id 类）
    for h in cat_cols:
        low = h.lower()
        if any(k in low for k in PAIR_HINTS) and not any(k in low for k in GROUP_HINTS):
            continue
        uniq = list(dict.fromkeys(d.get(h, "") for d in data if str(d.get(h, "")).strip() and str(d.get(h, "")).strip() != ""))
        if 2 <= len(uniq) <= 5 and len(data) >= 3 * len(uniq):
            return h
    return None


def desc(xs):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n == 0:
        return {"n": 0}
    return {"n": n, "mean": mean(xs), "sd": sd(xs) if n > 1 else 0.0, "se": (sd(xs) / math.sqrt(n)) if n > 1 else 0.0,
            "median": quantile(xs, 0.5), "q1": quantile(xs, 0.25), "q3": quantile(xs, 0.75),
            "min": min(xs), "max": max(xs), "skew": skew(xs) if n >= 3 else float("nan")}


def outliers_iqr_z(xs):
    xs = [x for x in xs if x is not None]
    n = len(xs)
    if n < 4:
        return [], [], []
    q1, q3 = quantile(xs, 0.25), quantile(xs, 0.75)
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    m, s = mean(xs), sd(xs)
    o_iqr = [(x, "超 IQR 界[%s,%s]" % (fmt(lo), fmt(hi))) for x in xs if x < lo or x > hi]
    o_z = [(x, "|z|>3") for x in xs if s and abs((x - m) / s) > 3]
    return o_iqr, o_z, (lo, hi)


def welch_test(a, b):
    na, nb = len(a), len(b)
    ma, mb = mean(a), mean(b)
    va, vb = var(a), var(b)
    se2 = va / na + vb / nb
    t = (ma - mb) / math.sqrt(se2)
    df = (se2 ** 2) / ((va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1))
    p = t_p2(t, df)
    return {"t": t, "df": df, "p": p, "diff": ma - mb, "se": math.sqrt(se2)}


def student_test(a, b):
    na, nb = len(a), len(b)
    va, vb = var(a), var(b)
    df = na + nb - 2
    sp2 = ((na - 1) * va + (nb - 1) * vb) / df
    se = math.sqrt(sp2 * (1.0 / na + 1.0 / nb))
    t = (mean(a) - mean(b)) / se
    return {"t": t, "df": df, "p": t_p2(t, df), "diff": mean(a) - mean(b), "se": se}


def t_crit95(df):
    """双侧 0.95 的 t 临界值（二分法）。"""
    lo, hi = 0.0, 100.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if t_p2(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def cohen_d_ci(a, b, welch_df=None):
    na, nb = len(a), len(b)
    va, vb = var(a), var(b)
    sp = math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))
    d = (mean(a) - mean(b)) / sp if sp else float("nan")
    j = 1 - 3.0 / (4 * (na + nb) - 9) if na + nb > 3 else 1.0
    g = d * j
    se_d = math.sqrt((na + nb) / (na * nb) + d * d / (2 * (na + nb)))
    df = welch_df or (na + nb - 2)
    tc = t_crit95(df)
    return {"d": d, "hedges_g": g, "ci_low": d - tc * se_d, "ci_high": d + tc * se_d}


def wilcoxon_rank_sum(a, b):
    """Mann-Whitney U 正态近似（含连续性校正与结校正）。"""
    allv = [(x, 0) for x in a] + [(x, 1) for x in b]
    allv.sort()
    n = len(allv)
    ranks = [0.0] * n
    i, tie_sum = 0, 0.0
    while i < n:
        j = i
        while j + 1 < n and allv[j + 1][0] == allv[i][0]:
            j += 1
        avg = (i + j) / 2.0 + 1
        for k in range(i, j + 1):
            ranks[k] = avg
        t = j - i + 1
        if t > 1:
            tie_sum += t ** 3 - t
        i = j + 1
    ra = sum(ranks[k] for k in range(n) if allv[k][1] == 0)
    na, nb = len(a), len(b)
    u = ra - na * (na + 1) / 2.0
    mu = na * nb / 2.0
    sd_u = math.sqrt(na * nb / 12.0 * ((na + nb + 1) - tie_sum / ((na + nb) * (na + nb - 1))))
    z = (u - mu - 0.5 * (1 if u > mu else -1)) / sd_u if sd_u else 0.0
    return {"U": u, "z": z, "p": norm_p2(z)}


def anova(groups):
    allx = [x for g in groups for x in g]
    k, N = len(groups), len(allx)
    grand = mean(allx)
    ssb = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ssw = sum(sum((x - mean(g)) ** 2 for x in g) for g in groups)
    d1, d2 = k - 1, N - k
    msb, msw = ssb / d1, ssw / d2
    F = msb / msw if msw else float("nan")
    eta2 = ssb / (ssb + ssw) if (ssb + ssw) else float("nan")
    return {"F": F, "df1": d1, "df2": d2, "p": f_p(F, d1, d2) if F == F else float("nan"),
            "eta_squared": eta2, "ss_between": ssb, "ss_within": ssw}


def analyze(headers, data, opts=None):
    opts = opts or {}
    notes, uncertainties = [], []
    num_cols, cat_cols = classify_columns(headers, data)
    # 1. 重复整行
    seen, dup_rows = {}, []
    for i, d in enumerate(data):
        key = tuple(str(d.get(h, "")) for h in headers)
        if key in seen:
            dup_rows.append(i + 2)
        else:
            seen[key] = i
    if dup_rows:
        notes.append("发现整行完全一致的重复记录 %d 条（行号 %s），已去重后分析。" % (len(dup_rows), dup_rows[:10]))
        data = [d for i, d in enumerate(data) if (i + 2) not in dup_rows]
    # 2. 分组列
    gcol = opts.get("group") or pick_group(cat_cols, data, num_cols)
    groups_idx = {}
    if gcol:
        for d in data:
            g = str(d.get(gcol, "")).strip() or "(空白)"
            groups_idx.setdefault(g, []).append(d)
    # 3. 描述统计 + 异常值
    desc_out, outlier_out = {}, {}
    for h in num_cols:
        xs = [parse_num(d.get(h, "")) for d in data]
        vals = [x for x in xs if x is not None]
        st = desc(vals)
        st["missing"] = len(xs) - len(vals)
        st["unit"] = ""
        desc_out[h] = st
        o_iqr, o_z, bounds = outliers_iqr_z(vals)
        if o_iqr or o_z:
            outlier_out[h] = {"iqr_outliers": [x for x, _ in o_iqr][:20], "iqr_n": len(o_iqr),
                              "z_outliers": [x for x, _ in o_z][:20], "z_n": len(o_z),
                              "bounds": bounds}
    # 4. 推断统计
    tests = {}
    for h in num_cols:
        if not gcol or len(groups_idx) < 2:
            break
        gvals = {}
        for g, rows in groups_idx.items():
            gv = [parse_num(r.get(h, "")) for r in rows]
            gvals[g] = [x for x in gv if x is not None]
        kept = {g: v for g, v in gvals.items() if len(v) >= 2}
        dropped = {g: len(v) for g, v in gvals.items() if len(v) < 2}
        if dropped:
            uncertainties.append({"item": h, "note": "组样本量<2 未纳入检验：%s" % dropped})
        if len(kept) < 2:
            tests[h] = {"skipped": True, "reason": "有效分组不足 2 组（每组 n≥2）"}
            continue
        allv = [x for v in kept.values() for x in v]
        sk = skew(allv) if len(allv) >= 3 else float("nan")
        normal = len(allv) >= 8 and (sk != sk or abs(sk) <= 1)
        rec = {"groups": {g: {"n": len(v), "mean": mean(v), "sd": sd(v)} for g, v in kept.items()},
               "normality_screen": {"skew": sk, "criterion": "n≥8 且 |偏度|≤1 视为近似正态", "normal": normal}}
        gnames = list(kept.keys())
        if len(kept) == 2:
            a, b = kept[gnames[0]], kept[gnames[1]]
            va, vb = var(a), var(b)
            Fv = max(va, vb) / min(va, vb) if min(va, vb) > 0 else float("nan")
            # Levene 型（Brown-Forsythe）：绝对离差做 ANOVA 近似
            da = [abs(x - quantile(a, 0.5)) for x in a]
            db = [abs(x - quantile(b, 0.5)) for x in b]
            try:
                lev = anova([da, db])
                lev_p = lev["p"]
            except Exception:
                lev_p = float("nan")
            equal_var = (lev_p == lev_p and lev_p >= 0.05)
            rec["variance_check"] = {"F_ratio": Fv, "brown_forsythe_p": lev_p,
                                     "equal_var_assumed": bool(equal_var)}
            if normal:
                r = student_test(a, b) if equal_var else welch_test(a, b)
                rec.update({"method": "Student t 检验" if equal_var else "Welch t 检验", **r})
            else:
                r = wilcoxon_rank_sum(a, b)
                rec.update({"method": "Mann-Whitney U 检验（正态近似）", **r})
            dci = cohen_d_ci(a, b, rec.get("df") if rec.get("df") else (len(a) + len(b) - 2))
            rec["effect_size"] = dci
            diff = mean(a) - mean(b)
            if rec.get("df"):
                se = rec.get("se") or math.sqrt(var(a) / len(a) + var(b) / len(b))
                tc = t_crit95(rec["df"])
                rec["ci95_diff"] = [diff - tc * se, diff + tc * se]
            rec["pairwise"] = [{"pair": "%s vs %s" % (gnames[0], gnames[1]), "p": rec.get("p"),
                                "p_bonferroni": rec.get("p")}]
        else:
            res = anova([kept[g] for g in gnames])
            rec.update({"method": "单因素 ANOVA + Bonferroni 两两 Welch", **res})
            pairs = []
            m = len(gnames) * (len(gnames) - 1) / 2.0
            for i in range(len(gnames)):
                for j in range(i + 1, len(gnames)):
                    a, b = kept[gnames[i]], kept[gnames[j]]
                    w = welch_test(a, b)
                    pairs.append({"pair": "%s vs %s" % (gnames[i], gnames[j]), "t": w["t"], "df": w["df"],
                                  "p": w["p"], "p_bonferroni": min(1.0, w["p"] * m),
                                  "diff": w["diff"], "effect_d": cohen_d_ci(a, b, w["df"])})
            rec["pairwise"] = pairs
        tests[h] = rec
    return {"num_cols": num_cols, "cat_cols": cat_cols, "group_col": gcol,
            "n_rows": len(data), "n_input_rows": len(data) + len(dup_rows), "dup_rows": dup_rows,
            "descriptives": desc_out, "outliers": outlier_out, "tests": tests, "notes": notes,
            "uncertainties": uncertainties}


def interpret(group_col, tests, desc_out):
    """把统计结果翻译成科研人员能判断的表述（确定性模板，不夸大）。"""
    lines = []
    for h, t in tests.items():
        if t.get("skipped"):
            lines.append("- %s：%s" % (h, t["reason"]))
            continue
        p = t.get("p")
        d = (t.get("effect_size") or {}).get("d") if "effect_size" in t else t.get("eta_squared")
        if p is None or p != p:
            lines.append("- %s：检验无法计算（样本量或方差为 0）。" % h)
            continue
        sig = p < 0.05
        if "effect_size" in t:
            dd = t["effect_size"]
            lines.append("- %s（%s）：p=%s，%s；均值差 %s（95%% CI %s～%s），Cohen's d=%s（Hedges g=%s）。%s" % (
                h, t["method"], fmt(p, 4), "差异有统计学意义" if sig else "差异无统计学意义",
                fmt(t.get("diff")), fmt(t.get("ci95_diff", [float("nan")])[0]),
                fmt(t.get("ci95_diff", [float("nan"), float("nan")])[1]),
                fmt(dd.get("d")), fmt(dd.get("hedges_g")),
                "统计显著不等于实际意义，需结合效应量与专业阈值判断。" if sig else "不能据此认为两组等价，只说明未检出差异。"))
        else:
            lines.append("- %s（%s）：F(%d,%d)=%s，p=%s，eta²=%s；两两比较见 pairwise（已做 Bonferroni 校正）。" % (
                h, t["method"], t.get("df1", 0), t.get("df2", 0), fmt(t.get("F")), fmt(p, 4), fmt(d)))
    for h, st in desc_out.items():
        if st.get("missing"):
            lines.append("- %s：缺失 %d 条，按可用值计算（未插补）。" % (h, st["missing"]))
    return lines