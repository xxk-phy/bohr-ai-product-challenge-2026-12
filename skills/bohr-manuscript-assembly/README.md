# bohr-manuscript-assembly

学术论文写作（材料→可追溯章节稿）Skill 的本地调用与产物说明。

用法：
    python scripts/run_case.py --case /input/case.json --out /app/output

输入：/input/case.json 指向的 md/txt/csv/tsv 材料。
产物：result.json、manuscript.md、fact_map.csv、references.csv、validation.json。

口径：只组装材料原文并逐段标来源；缺章节显式标注【缺材料】；文献只列材料给出的条目；一致性检查摘要数字与结果段是否对齐。