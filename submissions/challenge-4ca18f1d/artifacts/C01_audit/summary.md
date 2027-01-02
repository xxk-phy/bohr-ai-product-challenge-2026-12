# 专业领域中英术语库建设总结

- 案例类型：C01 旧表审计
- 领域/子方向：多孔材料的气体吸附与孔结构表征
- 实际读取材料：8 个文本/JSON 文件；登记来源 3 个
- 收录术语：4 条（terms.json）；待补证：2 条（pending.json）；证据条目：7 条（evidence.json）
- 收录标准：术语必须在所给材料中出现可逐字核验的双语表达或来源表项，且引文能在来源文件/来源卡中定位；否则进入 pending 并写明原因。
- 说明：本技能只使用离线材料，不声称联网检索；所有引文保留 file/line/source_id，学术核验状态与整理状态分开记录。

## 术语表

| ID | 中文 | English | 子方向 | 证据 | 收录状态 |
|---|---|---|---|---|---|
| T001 | 比表面积 | specific surface area | 多孔材料的气体吸附与孔结构表征 | E001 | collected |
| T003 | 孔宽 | pore width | 多孔材料的气体吸附与孔结构表征 | E003,E008 | collected |
| T005 | 吸脱附等温线 | adsorption-desorption isotherm | 多孔材料的气体吸附与孔结构表征 | E005 | collected |
| T006 | 孔径分布 | pore size distribution | 多孔材料的气体吸附与孔结构表征 | E006 | collected |

## 待补证表

| ID | 中文候选 | 英文候选 | 原因 | 详情 |
|---|---|---|---|---|
| P001 | 孔容 | pore size | concept_mismatch | 旧表英文对应“pore size”与原文并列表达“孔容（pore volume）”不一致，需人工核对 |
| P002 | 无依据旧笔记术语 | unsupported note term | missing | 旧条目引用的来源或原文未提供，无法核验 |

## 来源清单

| ID | 文件 | 标题 | 读取范围 | 状态 |
|---|---|---|---|---|
| S01 | source-cards/S01-surface-pore.md | 气体吸附基础术语：比表面积与孔容 | 全文 | 已读取 |
| S02 | source-cards/S02-pore-width.md | 孔宽与孔分级 | 全文 | 已读取 |
| S03 | source-cards/S03-isotherm.md | 吸脱附等温线与孔径分布 | 全文 | 已读取 |

## 变更与维护记录

| 时间 | 动作 | 请求 | 结果/依据 |
|---|---|---|---|
| auto | merge_duplicate_word_forms |  | 归一化词形相同；合并别名、证据与出现次数，保留稳定 ID |
| C01 | update_boundary_from_material | audit_boundary | 旧表边界标注为待核对；依据来源卡原文补全孔宽分级与适用范围 |

## 限制与未完成项

- 共有 2 条待补证条目（原因见 pending.json），不得当作已核验术语引用。