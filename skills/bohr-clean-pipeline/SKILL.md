---
name: bohr-clean-pipeline
description: 科研数据清洗流水线：读数据字典与字段规则，对宽表做缺失值分级标记（未检测/低于检出限/录入缺失/真值0）、异常值按物理上下限判定、近似重复按真实主键去重、单位与编码无损换算并留映射，最后生成与结果表逐项勾稽一致的数据质量报告。不插补缺失、不推断总体统计。当用户说"把这份实验宽表洗干净并出质量报告""缺失和 -999 别按均值填""去重、单位换算、异常标记要能复核"时使用。
---

# 科研数据清洗与处理 Skill（结果 + 计算依据 + 质量报告）

## 0. 平台运行协议（评测时照这一节做，先做完再回答）

评测时输入在 `/input`：`/input/case.json`（含 case_id 与 output_contract）+ `/input/task.md` + `/input/materials/`
下的原始宽表（csv/tsv/json）、数据字典、单位/QC 规则与清洗工单。**最终结果必须写进 `/app/output/result.json`**。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动做：读 case.json → 收集材料表（排除规则/工单）→ 字段映射（列名缩写→标准字段）→ 缺失值保留原值并分级标记
（缺失的原样留空并写入 pending，**不做均值填充、不推断总体统计**）→ 异常值按 rules 的物理上下限判定并写理由 →
近似重复按主键聚类去重（保留来源优先级最高的一条，记录被合并行）→ 单位换算留换算因子与映射表 →
写 `clean_table.csv`、`changelog.csv`、`pending.csv`、`report.md`、`dq_report.md`、`validation.json`，
并把 `result.json` 按 output_contract 填好：`result.text` = 清洗报告（含质量报告数字勾稽），`rows` = 清洗后数据，
`changes` = 逐条改动记录，`mapping` = 单位/字段映射，`evidence` = 变更摘要，`uncertainties` = 待人工确认项。

**回复必须包含**：(1) 清洗后数据表或明确的产物路径；(2) 字段级质量报告（缺失率、异常条数、重复组、转换记录），
其中每个数字都必须能由结果表复算；(3) 未插补、未擅自改值的声明与待确认清单。不要静默修改原值。
`status` 不是 ok 时，说明原因与可人工接管的位置。

## 1. 五类处理口径

1. **缺失值**：区分「未检测」「低于检出限」「录入缺失」「真值 0」。`NA/空/-/n.a./—` 等置为缺失并标 `missing_kind`；
   `ND/<LOD` 类文本单独登记为 `below_lod`，不参与数值统计；**不做插补**，缺省策略是保留缺失并标记。
2. **异常值**：按 rules 中字段的物理上下限（phys_min/phys_max）与量纲判断；超出只标记 `outlier_flag` 并给出理由
   （超物理限/疑似加样失误/单位错误），保留原值，不剔除、不盖帽，交由人工确认。
3. **重复记录**：按样品编号+时间戳等真实主键判定；比较前统一大小写、去空白、统一单位写法，近似重复归为一组，
   保留信息最完整的一条，其余行入 changelog。
4. **格式与单位**：数值/文本混排、科学计数法、千分位统一为数值列；日期统一 ISO 8601；单位按 rules 换算并记录
   换算因子（可逆）；不静默丢精度。
5. **质量报告**：字段级缺失率、异常条数、重复组数、转换条数，全部由清洗后结果表现场计算；报告与表同源，逐项勾稽。

## 2. 产物

`result.json`（契约字段见 §0）、`clean_table.csv`、`changelog.csv`、`pending.csv`、`report.md`、`dq_report.md`、`validation.json`。

## 3. 本地自测

`python scripts/run_case.py --input-dir tests/_case --out out`（tests/_case 放一张 panel.csv 即可）。