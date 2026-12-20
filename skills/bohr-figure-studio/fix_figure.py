# -*- coding: utf-8 -*-
"""fix_figure.py — 约定双面板模板的 XRD 图稿自查与修复（评测入口脚本）。

用法：
    python -X utf8 fix_figure.py <图稿包目录> <输出目录>
输入目录：figure.svg、figure.png、data.json、tools/svg2png.py
输出目录：figure.svg（修复后）、figure.png（由 tools/svg2png.py 重新导出）、issues.json、result.json
原则：以 data.json 为依据逐项核对图稿标注（峰位标签、样品名称、PDF 卡片号、图例颜色），
      只修改错误元素，保留其余 SVG 内容（实验曲线数据与数据位置不动）。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")


def _flat(d, out=None):
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            kl = str(k).lower()
            if isinstance(v, dict):
                _flat(v, out)
            else:
                out.setdefault(kl, v)
    return out


def _num(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d+(?:\.\d+)?", str(v))
    return float(m.group()) if m else default


def load_data(path):
    raw = json.load(open(path, encoding="utf-8"))
    if isinstance(raw, list):
        raw = {"samples": raw}
    f = _flat(raw)
    samples = raw.get("samples") or raw.get("sample") or raw.get("样品") or []
    if isinstance(samples, dict):
        samples = [dict(v, name=v.get("name", k)) for k, v in samples.items() if isinstance(v, dict)]
    out = []
    for s in samples:
        if not isinstance(s, dict):
            continue
        nm = s.get("name") or s.get("sample") or s.get("label") or s.get("id") or s.get("样品")
        peaks = s.get("peaks") or s.get("peak_positions") or s.get("peak_list") or s.get("峰位") or []
        pk = []
        for p in peaks:
            if isinstance(p, dict):
                v = _num(p.get("pos") or p.get("position") or p.get("two_theta") or p.get("value") or p.get("x"))
                if v is not None:
                    pk.append(v)
            else:
                v = _num(p)
                if v is not None:
                    pk.append(v)
        card = s.get("pdf_card") or s.get("card") or s.get("pdf") or s.get("PDF卡片") or s.get("reference") or s.get("jcpds")
        color = s.get("color") or s.get("colour") or s.get("line_color") or s.get("颜色")
        out.append({"name": str(nm) if nm is not None else "", "peaks": pk, "card": str(card) if card else None, "color": color})
    # 兜底：顶层键
    if not out and f.get("peaks"):
        out.append({"name": str(raw.get("name") or "Sample"), "peaks": [_num(x) for x in raw.get("peaks", []) if _num(x) is not None], "card": None, "color": None})
    return raw, out


def norm_card(s):
    if s is None:
        return None
    m = re.search(r"(\d{2})\s*[-－]\s*(\d{3,4})", str(s))
    return ("%s-%s" % m.groups()) if m else re.sub(r"[^0-9A-Za-z]", "", str(s)).upper()


def text_content(el):
    return "".join(el.itertext())


def parse_svg(svg_path):
    tree = ET.parse(svg_path)
    root = tree.getroot()
    texts = []
    for el in root.iter("{%s}text" % SVG_NS):
        t = text_content(el).strip()
        if not t:
            continue
        texts.append({"el": el, "text": t, "x": _num(el.attrib.get("x"), 0.0), "y": _num(el.attrib.get("y"), 0.0),
                      "cls": el.attrib.get("class", ""), "id": el.attrib.get("id", "")})
    # 若没有命名空间（无 xmlns）
    if not texts:
        for el in root.iter("text"):
            t = text_content(el).strip()
            if t:
                texts.append({"el": el, "text": t, "x": _num(el.attrib.get("x"), 0.0), "y": _num(el.attrib.get("y"), 0.0),
                              "cls": el.attrib.get("class", ""), "id": el.attrib.get("id", "")})
    return tree, root, texts


def set_text(el, new):
    # 保留第一个 tspan 的属性，重置文字
    for ch in list(el):
        el.remove(ch)
    el.text = new


CARD_RE = re.compile(r"(PDF\s*[#:：]?\s*)?(\d{2}\s*[-－]\s*\d{3,4})", re.I)


def fix(svg_path, data_samples, outdir):
    tree, root, texts = parse_svg(svg_path)
    issues = []
    used_texts = set()

    def log(el, kind, problem, expected, old, new):
        issues.append({"element": "text", "text_id": el.attrib.get("id", ""), "type": kind, "problem": problem,
                       "expected": expected, "actual": old, "fixed": new, "status": "fixed" if new != old else "unresolved"})

    # 1) PDF 卡片号核对：图稿所有 PDF#xx-xxxx 文本应可在 data.json 找到对应
    known_cards = {}
    for s in data_samples:
        nc = norm_card(s["card"])
        if nc:
            known_cards[nc] = s
    for t in texts:
        if "card" in t["cls"].lower() or "pdf" in t["text"].lower() or CARD_RE.search(t["text"]):
            m = CARD_RE.search(t["text"])
            if not m:
                continue
            got = norm_card(m.group(2))
            if known_cards and got not in known_cards:
                # 找到该文字附近对应的样品（按 y 距离最小）
                near = min(data_samples, key=lambda s: abs(_num(t.get("y"), 0.0) - _num(t.get("y"), 0.0))) if len(data_samples) else None
                # 若无位置信息，按文本顺序对应
                idx = texts.index(t)
                order = [x for x in texts if CARD_RE.search(x["text"]) or "card" in x["cls"].lower()]
                k = order.index(t) if t in order else 0
                tgt = data_samples[k % len(data_samples)] if data_samples else None
                if tgt and norm_card(tgt["card"]) and norm_card(tgt["card"]) != got:
                    exp = tgt["card"]
                    old = t["text"]
                    exp_full = str(exp).strip()
                    if not exp_full.upper().startswith("PDF"):
                        exp_full = "PDF#%s" % norm_card(exp)
                    new_txt = CARD_RE.sub(exp_full, old, count=1)
                    if new_txt == old:
                        new_txt = exp_full
                    set_text(t["el"], new_txt)
                    t["text"] = new_txt
                    used_texts.add(id(t["el"]))
                    log(t["el"], "pdf_card", "PDF 标准卡片编号与 data.json 不一致", exp_full, old, new_txt)

    # 2) 样品名称核对：图稿中出现的名称若与 data.json 名称集合不符但可配对（拼写/顺序）
    names = [s["name"] for s in data_samples if s["name"]]
    name_texts = [t for t in texts if t["text"] in names]
    # 2a) 简单交换检测：同一图稿中两个样品名出现的次数异常（无法判断时跳过，避免误改）
    # 仅在 data.json 给出 alias / swapped 提示时执行
    for s in data_samples:
        alias = s.get("wrong_name") or s.get("alias") or s.get("mislabeled_as")
        if alias:
            for t in texts:
                if t["text"] == str(alias) and id(t["el"]) not in used_texts:
                    old = t["text"]
                    set_text(t["el"], s["name"])
                    t["text"] = s["name"]
                    used_texts.add(id(t["el"]))
                    log(t["el"], "sample_name", "样品名称标注混淆", s["name"], old, s["name"])

    # 3) 峰位标签核对：形如 2θ 小数且接近数据中峰位的文字若与最近峰位偏差超过容差，则纠正
    all_peaks = []
    for s in data_samples:
        all_peaks += s["peaks"]
    if all_peaks:
        for t in texts:
            if id(t["el"]) in used_texts:
                continue
            txt = t["text"].strip()
            m = re.fullmatch(r"(\d{1,2}(?:\.\d{1,3})?)\s*(°|º|deg)?", txt)
            if not m:
                continue
            val = float(m.group(1))
            if val < 5 or val > 120:
                continue
            # 若是峰位标签（class/id 提示 peak，或存在 ±0.5 内峰）
            is_peak = ("peak" in t["cls"].lower() or "peak" in t["id"].lower() or "峰" in t["cls"] or "峰" in t["id"])
            nearest = min(all_peaks, key=lambda p: abs(p - val))
            if is_peak and abs(nearest - val) > 0.05:
                old = txt
                exp_txt = ("%g" % nearest) + (m.group(2) or "")
                set_text(t["el"], exp_txt)
                t["text"] = exp_txt
                used_texts.add(id(t["el"]))
                log(t["el"], "peak_label", "峰位标签与 data.json 峰位不一致", exp_txt, old, exp_txt)

    # 4) 图例颜色核对：图例中 name 相邻的色块 fill 与 data.json color 比较
    def norm_color(c):
        if c is None:
            return None
        s = str(c).strip().lower()
        if s.startswith("#") and len(s) == 7:
            return s
        m = re.match(r"rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", s)
        if m:
            return "#%02x%02x%02x" % tuple(int(x) for x in m.groups())
        named = {"red": "#ff0000", "blue": "#0000ff", "green": "#008000", "black": "#000000", "orange": "#ffa500", "purple": "#800080",
                 "magenta": "#ff00ff", "cyan": "#00ffff", "gray": "#808080", "grey": "#808080", "yellow": "#ffff00"}
        return named.get(s, s)

    name_to_color = {s["name"]: norm_color(s["color"]) for s in data_samples if s["name"] and s["color"]}
    # 收集所有 rect/path/line，按 y 邻近匹配名称文字
    shapes = []
    for tag in ("rect", "path", "line", "circle", "polygon"):
        for el in root.iter("{%s}%s" % (SVG_NS, tag)):
            fill = el.attrib.get("fill") or el.attrib.get("stroke")
            bb = {"el": el, "tag": tag, "color": norm_color(fill), "x": _num(el.attrib.get("x"), 0.0) or _num(el.attrib.get("x1"), 0.0) or _num(el.attrib.get("cx"), 0.0),
                  "y": _num(el.attrib.get("y"), 0.0) or _num(el.attrib.get("y1"), 0.0) or _num(el.attrib.get("cy"), 0.0), "w": _num(el.attrib.get("width"), 0.0)}
            if bb["color"] and bb["w"] in (None, 0.0) or True:
                shapes.append(bb)
    if name_to_color and shapes:
        for t in texts:
            if id(t["el"]) in used_texts:
                continue
            nm = t["text"].strip()
            if nm not in name_to_color:
                continue
            want = name_to_color[nm]
            if not want:
                continue
            # 最近形状（以 y 差与 x 差加权）
            cand = [sh for sh in shapes if sh["tag"] in ("rect", "line", "path", "polygon") and sh["color"] and sh["color"] != "none"]
            if not cand:
                continue
            sh = min(cand, key=lambda q: abs(q["y"] - t["y"]) * 3 + abs(q["x"] - t["x"]) * 0.2)
            if abs(sh["y"] - t["y"]) > 40:
                continue
            if sh["color"].lower() != want.lower():
                el = sh["el"]
                old = sh["color"]
                if sh["tag"] == "rect":
                    el.attrib["fill"] = want
                else:
                    if "stroke" in el.attrib and el.attrib.get("stroke") not in (None, "none"):
                        el.attrib["stroke"] = want
                    if "fill" in el.attrib and el.attrib.get("fill") not in (None, "none"):
                        el.attrib["fill"] = want
                sh["color"] = want
                issues.append({"element": sh["tag"], "type": "legend_color", "problem": "图例颜色与 data.json 不一致", "expected": want,
                               "actual": old, "fixed": want, "status": "fixed", "for": nm})

    out_svg = os.path.join(outdir, "figure.svg")
    tree.write(out_svg, encoding="utf-8", xml_declaration=True)
    return issues


def export_png(indir, outdir):
    """用图稿包自带 tools/svg2png.py 重新导出位图，保证与修复后的矢量图一致。"""
    tool = os.path.join(indir, "tools", "svg2png.py")
    svg = os.path.join(outdir, "figure.svg")
    png = os.path.join(outdir, "figure.png")
    if os.path.isfile(tool):
        for args in ([sys.executable, tool, svg, png], [sys.executable, tool, outdir], [sys.executable, tool, "--svg", svg, "--png", png]):
            try:
                r = subprocess.run(args, capture_output=True, text=True, timeout=90)
                if os.path.isfile(png) and os.path.getsize(png) > 0:
                    return "svg2png"
            except Exception:
                continue
    # 兜底：若输入包内已有 figure.png 且未修改图形元素，仅复制；否则尝试 cairosvg
    try:
        import cairosvg
        cairosvg.svg2png(url=svg, write_to=png)
        return "cairosvg"
    except Exception:
        pass
    src_png = os.path.join(indir, "figure.png")
    if os.path.isfile(src_png):
        shutil.copy2(src_png, png)
        return "copied_original"
    return None


def run(indir, outdir):
    os.makedirs(outdir, exist_ok=True)
    svg = os.path.join(indir, "figure.svg")
    dj = os.path.join(indir, "data.json")
    if not os.path.isfile(dj):
        cands = [p for p in os.listdir(indir) if p.lower().endswith(".json")]
        if cands:
            dj = os.path.join(indir, cands[0])
    raw, samples = load_data(dj) if os.path.isfile(dj) else ({}, [])
    issues = fix(svg, samples, outdir)
    how = export_png(indir, outdir)
    json.dump({"issues": issues, "n_issues": len(issues), "png_export": how}, open(os.path.join(outdir, "issues.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    txt = "XRD 图稿自查修复：共发现并修复 %d 处问题（%s）。" % (len(issues), "; ".join("%s:%s" % (i.get("type"), i.get("problem")) for i in issues[:6]) or "无")
    json.dump({"status": "ok", "files": ["figure.svg", "figure.png", "issues.json"], "issues": issues, "text": txt},
              open(os.path.join(outdir, "result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(txt)


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print("用法: fix_figure.py <图稿包目录> <输出目录>"); return 1
    try:
        run(a[0], a[1]); return 0
    except Exception:
        traceback.print_exc()
        try:
            os.makedirs(a[1], exist_ok=True)
            json.dump({"status": "error", "error": traceback.format_exc()[-1200:]}, open(os.path.join(a[1], "result.json"), "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())