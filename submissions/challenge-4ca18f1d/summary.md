# 专业领域中英术语库建设总结

- 案例类型：C02 材料建表
- 领域/子方向：多孔材料的气体吸附与孔结构表征
- 实际读取材料：7 个文本/JSON 文件；登记来源 3 个
- 收录术语：6 条（terms.json）；待补证：0 条（pending.json）；证据条目：8 条（evidence.json）
- 收录标准：术语必须在所给材料中出现可逐字核验的双语表达或来源表项，且引文能在来源文件/来源卡中定位；否则进入 pending 并写明原因。
- 说明：本技能只使用离线材料，不声称联网检索；所有引文保留 file/line/source_id，学术核验状态与整理状态分开记录。

## 术语表

| ID | 中文 | English | 子方向 | 证据 | 收录状态 |
|---|---|---|---|---|---|
| T001 | 比表面积 | specific surface area | 多孔材料的气体吸附与孔结构表征 | E001 | collected |
| T002 | 孔容 | pore volume | 多孔材料的气体吸附与孔结构表征 | E002 | collected |
| T003 | 孔径分布 | pore size distribution | 多孔材料的气体吸附与孔结构表征 | E003 | collected |
| T004 | 微孔 | micropore | 多孔材料的气体吸附与孔结构表征 | E004 | collected |
| T005 | 吸脱附等温线 | adsorption-desorption isotherm | 多孔材料的气体吸附与孔结构表征 | E005,E007 | collected |
| T006 | 回滞环 | hysteresis loop | 多孔材料的气体吸附与孔结构表征 | E006,E008 | collected |

## 待补证表

| ID | 中文候选 | 英文候选 | 原因 | 详情 |
|---|---|---|---|---|

（无待补证条目）

## 来源清单

| ID | 文件 | 标题 | 读取范围 | 状态 |
|---|---|---|---|---|
| S01 | source-cards/S01-surface-pore.md | 气体吸附基础术语：比表面积与孔容 | 全文 | 已读取 |
| S02 | source-cards/S02-structure-isotherm.md | 孔隙结构与等温线术语 | 全文 | 已读取 |
| S03 | source-cards/S03-isotherm-hysteresis.md | 吸脱附等温线与回滞环补充 | 全文 | 已读取 |

## 变更与维护记录

| 时间 | 动作 | 请求 | 结果/依据 |
|---|---|---|---|
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |
| auto | add_term_from_material |  | 材料中有逐字原文双语并列与可核验引文 |

## 限制与未完成项

- 未发现致命缺口；仍需人工复核术语对应与领域边界。