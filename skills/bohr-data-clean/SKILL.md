---
name: bohr-data-clean
description: 文献抽取数据的清洗与标准化。把不同文献/不同抽取工具给出的表格统一到同一字段、同一单位、同一允许值集合，逐条记录单位换算的规则号与公式，把缺值、区间值、越界值、无法解析值单列待确认，并按"物质+指标+条件"判定重复记录与重复实验。当用户说"把这几篇论文的数据表合并成一张""单位不统一怎么统一""有重复录入要合并""哪些值需要人工确认"时使用。
---

# 文献数据清洗与标准化 Skill

## 0. 平台运行协议（评测时照这一节做）

评测时输入是 `/input/case.json`（同目录有 `task.md`，数据表在 `/input` 或 `/input/materials/` 下，也可能是 case.json 里的记录数组），
最终结果必须落在 `/app/output/result.json`（含 case_id 与 case.json 里 output_contract 的全部字段）。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，再一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动：读 case.json 的 case_id / output_contract / 材料路径 → 读 CSV/TSV/JSON 表（或 case.json 内嵌记录）→
按规则库清洗 → 写 `clean.csv`、`changelog.csv`、`pending.csv`、`field_mapping.json`、`report.md`、`validation.json`，
并把 `result.json` 按 output_contract 填好（`result.text` = 清洗报告全文，`rows` = 干净表全部行，
`changes` = 逐条变更，`uncertainties` = 待确认项，`validation` = 六项自检）。

跑完后，把清洗后的表（或干净表所在文件 + 关键统计）与 `pending.csv` 里需要人工确认的项一并汇报；
待确认项要原样列出（缺值/区间/越界/复合单位/同键异值），不得用 0 或均值填补。`status` 不是 `ok` 时说明原因。

## 1. 这个 Skill 做什么

输入的是一批从论文里抽出来的表（列名各写各的、单位混着 meV/eV、°C/K、um/nm、小数/百分数，还有 `-`、`abc`、`55 %` 这类脏值）。输出是一张可直接统计的干净表，加上三份可复核的旁证：每条改动都能沿规则号回到原行，每个不敢确认的值都单独列出。

四问对应四种机制：

- **规得齐**：10 条字段规则把 `Band Gap / Eg / 带隙` 等写法映射成 `bandgap_eV`，未命中的列进 unmapped 清单，不静默丢弃。
- **换得准**：16 条单位规则带公式；原值一律保留在 `<字段>_raw` 列；复合单位（mA/cm2、Ω·cm2 等）不硬换算，标 X001 待确认。
- **合得对**：去重键 =（material_norm, metric_norm, condition）。同键同值 → 重复记录（D001）；同键异值 → 重复实验（D002，不合并，列待确认）。
- **追得回**：changelog.csv 每行含 row_id / 原值 / 原单位 / 目标单位 / 新值 / 规则号 / 公式。

## 2. 调用方式

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --files a.csv b.json --out /output
python scripts/run_case.py --input-dir /input --rules rules/rules.json --out /output
```

输入支持 CSV / TSV / JSON（JSON 可为行数组，或含 rows/records/data/items/table 键的对象）。

产物：

| 文件 | 内容 |
|---|---|
| `clean.csv` | 干净表：每列含 `<canon>_raw`（原文）与 `<canon>`（标准化后），另加 row_id、material_norm、metric_norm |
| `changelog.csv` | 行级变更：原值、原单位、目标单位、新值、规则号、换算公式 |
| `pending.csv` | 待确认：缺值 M001、区间值 M002、不可解析 M003、复合单位 X001、未知单位 X002、越界 R0xx、去重 D001/D002 |
| `field_mapping.json` | 每张表的列名映射、未映射列、重复组与冲突组明细 |
| `report.md` | 一页报告：映射概况、按规则汇总的变更、待确认样本、去重结论 |
| `result.json` | 汇总统计与 uncertainties |
| `validation.json` | 六项自检（见下） |

## 3. 规则库结构（rules/rules.json）

- `field_rules`（F001–F010）：pattern → canonical + 目标单位。
- `unit_rules`（U001–U016）：from/to + factor 或 offset + 人读公式。含 meV↔eV、J→eV、°C→K、MPa/kPa/bar/atm→Pa、um/μm/mm→nm、min/h→s、fraction→%。
- `range_rules`（R001–R006）：字段的合理区间，越界进待确认而不是删行。
- `synonym_rules`（S001–S004）：物质与指标的同名归一（MAPbI3 / CH3NH3PbI3 / CH₃NH₃PbI₃ 归一）。
- `compound_unit_blacklist`：复合单位白名单外不换算。
- `dedup`：同值容差 2%。

加规则只需往 JSON 里追加一条，编号连续即可；脚本不改。

## 4. 自检（validation.json）

1. 每条变更都有规则号；2. 每条变更都有公式；3. 每行都保留原文；4. 缺值不填（保持空串并进 pending）；5. pending.csv 存在；6. 行数守恒（输出行数 = 输入行数，绝不因去重而删行）。

## 5. 实测样例（tests/panel.csv，6 行）

- `1550 meV → 1.55 eV`（U001）；`0.214 fraction → 21.4 %`（U016）；`100 C → 373.15 K`（U003）；`0.5 um → 500 nm`（U010）；`1 h → 3600 s`（U014）；`2 mm → 2e6 nm`（U012）。
- `-50 C` 正确解析为负值 → `223.15 K`（符号不丢失）。
- `-` 判缺值 M001；`abc` 判不可解析 M003；`55 %` 与 `200000 h` 越界 R002/R006，保留原值并标注。
- MAPbI3 与 CH3NH3PbI3 归一后同键同值 → 判重复记录 D001。
- FAPbI3 两组带隙 1.48 / 1.52 同键异值 → 判重复实验 D002，不合并。

## 6. 异常与边界

| 情况 | 行为 |
|---|---|
| 列名完全超出规则库 | 进 unmapped，原文保留，不猜字段含义 |
| 单位不在换算表 | X002，保留原值 + 待确认，不按"看起来像"换算 |
| 复合单位 | X001，不换算（例如 mA/cm2 换算需要面积基准，属科学冲突） |
| 区间值 `1.5-2.0` | 拆为 `<字段>_low/_high`，主值留空，M002 |
| 近似符 `<0.1`、`≈1.5` | 正常换算，`approximate` 标记保留 |
| 空表 / 无输入 | `status: no_input`，不产出伪数据 |
| 数值与文字混排的单元格 | 取首个数值，余下字符视为单位，解析不清即 M003 |

## 7. 依赖

仅标准库。不需要网络、不需要 API Key。

## 8. 模型请求预算（Harbor 64 次）

1 次 跑脚本拿全量产物。
8 次 逐列核对字段映射是否合理（同名列在中文/英文表头下是否指向同一 canonical）。
6 次 抽查变更：随机 5 条 changelog 回算公式，确认精度。
4 次 看 pending 是否被误判（真缺值 vs 有值但格式怪）。
2 次 收尾：把"未映射列 / 科学冲突"如实写进答复。