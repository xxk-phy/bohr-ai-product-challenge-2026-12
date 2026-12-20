---
name: bohr-anomaly-explain
description: 实验结果解释与异常分析：读读数表（样本/批次/通道/时间点 + 数值列），给出趋势（斜率、首末变化、最大跳变、平台期）、按稳健 z（中位数/MAD，阈值 3.5）逐行定位异常点并算偏离对照的 SD 倍数，按证据强度排序可能原因（附支持证据与排除/反证），再给出第二个人能执行的复核步骤与下一轮实验建议。异常只标记不改原值、不编造机理。当用户说"这组读数说明什么趋势""哪个点异常、凭什么""异常可能什么原因、下一步复核什么"时使用。
---

# 实验结果解释与异常分析 Skill

## 0. 平台运行协议（评测时照这一节做，先做完再回答）

评测时输入在 `/input`：`/input/case.json`（含 case_id 与 output_contract）+ `/input/task.md` + `/input/materials/`
下的读数表（csv/tsv，列含样本、批次/通道、组别、时间点、数值读数）与设备日志/说明。**最终结果必须写进 `/app/output/result.json`**。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动做：读表 → 识别标识列/对照列/时间列/分组维度 → 趋势拟合（最小二乘斜率、首末变化%、最大跳变、末段平台期）→
稳健 z = 0.6745×(x−中位数)/MAD，|z|≥3.5 记为异常（同时给全局与组内 z）→ 异常点相对对照均值的 SD 偏离 →
原因候选按证据强度排序（批次/维度效应、录入或单位错误、单点随机离群、处理响应异常、时间漂移），每条都写支持证据与
排除/反证 → 复核步骤（回查第 N 行原始读数、核对批次日志、补 3 个平行重复等）与后续实验建议 →
写 `report.md`、`anomalies.csv`、`validation.json`，并把 `result.json` 按 output_contract 填好：
`result.text` = 完整解释报告，`anomalies` = 异常点清单（含行号、值、z），`causes` = 原因候选，`steps` = 复核步骤与后续建议，
`evidence` = 阈值与判定依据，`uncertainties` = 样本量/未识别列等。

**回复必须包含**：(1) 趋势；(2) 异常点表（行号/样本/值/稳健 z/相对对照）；(3) 每条异常的原因候选（强/中/弱 + 支持 + 排除证据）；
(4) 可执行复核步骤与下一轮建议。不得把相关写成因果，不得剔除或改原值。`status` 不是 ok 时说明原因与可人工接管位置。

## 1. 判据与阈值

- 异常阈值：稳健 z ≥ 3.5（中位数与 MAD 口径），并同时报告组内（按批次/通道维度）z。
- 不给机理下结论：原因一律是候选，必须有支持证据与排除/反证；没有数据支撑就写"原因不明（证据不足）"。
- 每条复核步骤必须指向具体行号、具体列与具体动作（回查导出文件、核对批次日志、补平行重复）。

## 2. 产物

`result.json`、`report.md`、`anomalies.csv`、`validation.json`。

## 3. 本地自测

`python scripts/run_case.py --input-dir tests/_case --out out`（tests/_case 放一张含 sample,batch,group,timepoint 与数值列的 csv）。