# bohr-clean-pipeline

科研数据清洗流水线 Skill 的本地调用与产物说明。

用法：
    python scripts/run_case.py --case /input/case.json --out /app/output

输入：/input/case.json 指向的原始宽表（csv/tsv/json）。
产物：result.json、clean_table.csv、changelog.csv、pending.csv、report.md、dq_report.md、validation.json。

规则：rules/rules.json（字段别名、目标单位、物理上下限、主键、缺失 token）。
口径：缺失只分级标记不插补；异常只标记保留原值；近似重复按主键去重；单位换算留因子；质量报告与结果表同源勾稽。