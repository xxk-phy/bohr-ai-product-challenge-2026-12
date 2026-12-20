# bohr-hedge-trim

清理科研稿件中的冗余防御性表达：删除无据疑虑、空泛退让、先立后否与冗余提示语，同时保护设计限定、统计事实、阴性结果与真实限制。

## 用法

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --files manuscript.md --out out
```

产物：revised.md（完整修订稿）、changes.csv（改动+规则号）、keeps.csv（保护句+依据）、pending.csv、report.md、result.json、validation.json。

## 自检

```
python scripts/run_case.py --input-dir tests/_case --out out
```

预期：5 处删除、0 误删、数字零丢失、validation 通过。

## 判据

候选（H101–H301）→ 保护（design/statistics/negative/limitation/number/hedge_verb）→ 最小编辑（逐条删除、标点清理、语法校验）。纯修辞类即使同句有数字也删。

## 限制

句内判断，跨句矛盾需人工/模型复核；英文只处理前缀型冗余。
