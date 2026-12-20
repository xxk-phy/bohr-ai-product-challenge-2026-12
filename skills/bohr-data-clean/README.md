# bohr-data-clean

文献抽取数据的清洗与标准化 Skill：统一字段、单位与允许值集合，逐条记录换算规则与公式，缺值/区间/越界/乱值单列待确认，重复记录与重复实验分开判定。

## 用法

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --files panel.csv --out out
```

产物：clean.csv、changelog.csv、pending.csv、field_mapping.json、report.md、result.json、validation.json。

## 自检

```
python scripts/run_case.py --input-dir tests/_case --out tests/_out
```

预期：15 条变更全带规则号，6 条待确认，重复记录 1 组、重复实验 1 组，validation 通过。

## 目录

```
SKILL.md              Agent 调用契约与四问机制
SUBMISSION.md         提交说明
rules/rules.json      规则库（字段/单位/区间/同义/黑名单/去重）
scripts/core_clean.py 清洗核心
scripts/run_case.py   入口
tests/                合成案例与运行输出
```

## 限制

仅标准库；复合单位不换算只标注；区间值不取中位；新写法需补规则。
