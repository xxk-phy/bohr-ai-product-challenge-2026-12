# -*- coding: utf-8 -*-
"""export_artwork.py — 按技术要求导出科研图稿并实测预检。

用法：
    python export_artwork.py <要求.json> <作图脚本.py> <输出目录>
    python export_artwork.py --auto <输入目录> <输出目录>     # 自动找 requirements 与含 make_figure 的脚本
产物：<输出目录>/<file_name>、preflight.json、result.json
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import figlib


def find_spec_file(indir):
    cands = []
    for pat in ("*.json",):
        for p in glob.glob(os.path.join(indir, "**", pat), recursive=True):
            try:
                d = json.load(open(p, encoding="utf-8"))
            except Exception:
                continue
            if isinstance(d, dict):
                flat = figlib._flat(d)
                if any(k in flat for k in ("file_name", "filename", "output_name")) or ("format" in flat and any("dpi" in k for k in flat)):
                    cands.append(p)
    return cands[0] if cands else None


def find_figure_script(indir):
    cands = []
    for p in glob.glob(os.path.join(indir, "**", "*.py"), recursive=True):
        if os.path.basename(p) in ("export_artwork.py", "preflight.py", "figlib.py"):
            continue
        try:
            t = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if "def make_figure" in t:
            cands.append(p)
    return cands[0] if cands else None


def run_one(spec_path, script_path, outdir, case_file=None, verbose=True):
    os.makedirs(outdir, exist_ok=True)
    raw = json.load(open(spec_path, encoding="utf-8"))
    spec = figlib.parse_spec(raw)
    figlib.apply_style(spec)
    mod = figlib.load_figure_module(script_path)
    fig = None
    for call in (lambda: mod.make_figure(), lambda: mod.make_figure(spec), lambda: mod.make_figure(raw)):
        try:
            fig = call()
            break
        except TypeError:
            continue
    if fig is None:
        raise RuntimeError("make_figure() 未返回 Figure；请检查作图脚本")
    figures = fig if isinstance(fig, (list, tuple)) else [fig]
    files = []
    for i, f in enumerate(figures):
        sp = dict(spec)
        if i > 0:
            base, ext = os.path.splitext(spec["file_name"])
            sp["file_name"] = "%s-%d%s" % (base, i + 1, ext)
        files.append(figlib.export_figure(f, sp, outdir))
    pf = figlib.preflight(spec, files[0])
    pf["generated_files"] = [os.path.basename(x) for x in files]
    json.dump(pf, open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    lines = ["# 导出与预检报告", "", "- 要求文件：%s" % os.path.basename(spec_path),
             "- 作图脚本：%s" % os.path.basename(script_path),
             "- 输出文件：%s" % ", ".join(pf["generated_files"]),
             "- 预检结论：%s" % ("全部通过" if pf["all_pass"] else "存在未通过项"),
             "", "| 检查项 | 要求 | 实测 | 结果 |", "|---|---|---|---|"]
    for c in pf["checks"]:
        lines.append("| %s | %s | %s | %s |" % (c["name"], c["required"], c["measured"], "PASS" if c["pass"] else "FAIL"))
    text = "\n".join(lines)
    open(os.path.join(outdir, "preflight.md"), "w", encoding="utf-8").write(text)
    payload = {"status": "ok", "files": pf["generated_files"], "preflight": pf, "all_pass": pf["all_pass"],
               "report": text, "text": text}
    figlib.write_result(outdir, payload, case_file or ("/input/case.json" if os.path.exists("/input/case.json") else None))
    if verbose:
        print(json.dumps({"files": pf["generated_files"], "all_pass": pf["all_pass"], "checks": len(pf["checks"])}, ensure_ascii=False))
    return pf


def main():
    a = sys.argv[1:]
    if not a:
        print("用法：export_artwork.py <要求.json> <作图脚本.py> <输出目录> | --auto <输入目录> <输出目录>")
        return
    if a[0] == "--auto":
        indir = a[1] if len(a) > 1 else "/input"
        outdir = a[2] if len(a) > 2 else "/app/output"
        sp = find_spec_file(indir)
        sc = find_figure_script(indir)
        if not sp or not sc:
            print(json.dumps({"status": "not_found", "spec": sp, "script": sc}, ensure_ascii=False))
            return
        run_one(sp, sc, outdir)
    else:
        run_one(a[0], a[1], a[2] if len(a) > 2 else "/app/output")


if __name__ == "__main__":
    main()