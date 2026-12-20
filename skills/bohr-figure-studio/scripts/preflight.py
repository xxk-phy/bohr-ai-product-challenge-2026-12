# -*- coding: utf-8 -*-
"""preflight.py — 对已导出的真实文件独立复检，输出 preflight.json。

用法：python preflight.py <要求.json> <图文件路径> [输出目录]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import figlib


def main():
    a = sys.argv[1:]
    if len(a) < 2:
        print("用法：preflight.py <要求.json> <图文件路径> [输出目录]")
        return
    raw = json.load(open(a[0], encoding="utf-8"))
    spec = figlib.parse_spec(raw)
    pf = figlib.preflight(spec, a[1])
    pf["generated_files"] = [os.path.basename(a[1])]
    outdir = a[2] if len(a) > 2 else os.path.dirname(os.path.abspath(a[1]))
    json.dump(pf, open(os.path.join(outdir, "preflight.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(json.dumps({"all_pass": pf["all_pass"], "checks": len(pf["checks"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()