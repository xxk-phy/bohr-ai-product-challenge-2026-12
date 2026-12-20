# bohr-ai-judge

AI 特征语境判别：对候选锚点逐条判"应修改/应保留"，保护定义、方法顺序、证据限定、结论边界、引用与阴性结果，不改写原文。

## 用法

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --candidates candidates.json --out out
```

产物：decisions.csv、result.json、report.md、validation.json。

## 判据

保护优先：P101 定义 / P102 方法顺序 / P103 证据限定 / P104 结论边界 / P105 引用 / P106 阴性结果。
仅可改：M101 空洞强调 / M102 无数据比较 / M103 绝对化 / M104 机械三段 / M105 冗余总结 / M106 连接词堆积。
两者都不中 → 保守保留并标注低置信。

## 限制

句式正则，同义改写需补规则；不做改写；不扩大候选范围。
