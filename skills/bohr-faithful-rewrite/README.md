# bohr-faithful-rewrite

保真改写 Skill 的本地调用与产物说明。

用法：
    python scripts/run_case.py --case /input/case.json --out /app/output

输入：/input/case.json 指向的原稿 Word（含 E01… 编号或黄色高亮目标段）。
产物：result.json、revised.md、fidelity_checklist.md、rewrites.csv、checklist.csv、report.md、validation.json。

规则：rules/rewrite_rules.json（48 条：套话清理 / 机械结构 / 拔高降调 / 冗余压缩 / ……）。
保护：数字、单位、引文、否定词、限定词、条件从句；命中则跳过，改写后整段复核，不一致或残句过短回退原样。