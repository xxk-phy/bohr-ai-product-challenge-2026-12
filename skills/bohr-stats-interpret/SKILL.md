---
name: bohr-stats-interpret
description: 科研数据的统计分析与结果解读：输出描述统计（n/缺失/均值/标准差/中位数/四分位/偏度）、按分布与设计选检验（Student / Welch t、Mann-Whitney U、单因素 ANOVA）、给出效应量与 95% 置信区间、多组比较做 Bonferroni 校正，并把统计结论翻译成科研人员能判断的表述。缺失不插补、异常只标记不剔除、不把未检出差异说成等价。当用户说"这组数据帮我算一下统计""两组有没有显著差异、效应量多少""解读一下结果，别夸大"时使用。
---

# 统计分析与结果解读 Skill

## 0. 平台运行协议（评测时照这一节做，先做完再回答）

评测时输入在 `/input`：`/input/case.json`（含 case_id 与 output_contract）+ `/input/task.md` + `/input/materials/`
下的数据表（csv/tsv）、数据字典与任务说明。**最终结果必须写进 `/app/output/result.json`**。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动做：读数据表 → 整行重复检测并去重（记行号）→ 缺失保留不插补 → 描述统计 → IQR 与 |z|>3 异常值只标记 →
偏度筛查正态性、Brown-Forsythe 检验方差齐性 → 两组按假设选 Student 或 Welch t（非正态改 Mann-Whitney U）→
多组单因素 ANOVA + eta² + Bonferroni 两两 Welch → Cohen's d（Hedges g）及 95% CI、均值差 95% CI →
写 `report.md`、`descriptives.csv`、`tests.json`、`validation.json`，并把 `result.json` 按 output_contract 填好：
`result.text` = 完整统计报告（含方法、统计量、自由度、p、效应量、区间、解释与边界），`statistics` = 结构化结果，
`evidence` = 每个检验的方法与统计量，`uncertainties` = 缺失/样本不足/未识别分组等。

**回复必须包含**：(1) 描述统计表；(2) 每个检验的方法名、统计量、自由度、p 值；(3) 效应量与 95% 置信区间；
(4) 结果解释与适用边界（显著≠实际意义，p≥0.05≠等价，不把区间读成个体范围）。缺失不插补、异常不剔除。
`status` 不是 ok 时，说明原因与可人工接管的位置。

## 1. 方法选择口径

- 近似正态（n≥8 且 |偏度|≤1）且方差齐（Brown-Forsythe p≥0.05）→ Student t；方差不齐 → Welch t。
- 不满足正态 → Mann-Whitney U（正态近似，含结校正）。
- ≥3 组 → 单因素 ANOVA + eta²，两两用 Welch t 并乘比较次数做 Bonferroni 校正。
- 效应量：两组 Cohen's d 与 Hedges g 小样本校正，附 95% CI；均值差附 95% CI（Welch–Satterthwaite 自由度）。

## 2. 产物

`result.json`、`report.md`、`descriptives.csv`、`tests.json`、`validation.json`。

## 3. 本地自测

`python scripts/run_case.py --input-dir tests/_case --out out`（tests/_case 放一张含分组列与数值列的 csv）。