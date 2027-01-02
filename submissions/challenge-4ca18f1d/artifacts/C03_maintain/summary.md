# 专业领域中英术语库建设总结

- 案例类型：C03 变更维护
- 领域/子方向：多孔材料的气体吸附与孔结构表征
- 实际读取材料：10 个文本/JSON 文件；登记来源 5 个
- 收录术语：5 条（terms.json）；待补证：2 条（pending.json）；证据条目：7 条（evidence.json）
- 收录标准：术语必须在所给材料中出现可逐字核验的双语表达或来源表项，且引文能在来源文件/来源卡中定位；否则进入 pending 并写明原因。
- 说明：本技能只使用离线材料，不声称联网检索；所有引文保留 file/line/source_id，学术核验状态与整理状态分开记录。

## 术语表

| ID | 中文 | English | 子方向 | 证据 | 收录状态 |
|---|---|---|---|---|---|
| T001 | 比表面积 | specific surface area | 多孔材料的气体吸附与孔结构表征 | E001 | collected |
| T002 | 孔容 | pore volume | 多孔材料的气体吸附与孔结构表征 | E002 | collected |
| T003 | 孔宽 | pore width | 多孔材料的气体吸附与孔结构表征 | E003,E008 | collected |
| T005 | 孔径分布 | pore size distribution | 多孔材料的气体吸附与孔结构表征 | E005 | collected |
| T006 | 吸脱附等温线 | adsorption-desorption isotherm | 多孔材料的气体吸附与孔结构表征 | E006 | collected |

## 待补证表

| ID | 中文候选 | 英文候选 | 原因 | 详情 |
|---|---|---|---|---|
| P001 | 无依据旧笔记术语 | unsupported note term | missing | 旧条目引用的来源或原文未提供，无法核验 |
| P002 | 回滞环 | hysteresis loop | access_failed | C03 请求新增，但现有材料中没有可逐字核验的原句；未取得全文时不编造引文 |

## 来源清单

| ID | 文件 | 标题 | 读取范围 | 状态 |
|---|---|---|---|---|
| S01 | source-cards/S01-surface-pore.md | 气体吸附基础术语：比表面积与孔容 | 全文 | 已读取 |
| S02 | source-cards/S02-pore-width.md | 孔宽与孔分级 | 全文 | 已读取 |
| S03 | source-cards/S03-isotherm.md | 吸脱附等温线与孔径分布 | 全文 | 已读取 |
| S04 | source-cards/S04-surface-pore-mirror.md | 气体吸附基础术语：比表面积与孔容 | 全文 | 已读取 |
| S05 | source-cards/S05-hysteresis-fulltext.md | 多孔材料气体吸附回滞环研究（题录） | unread | 缺失/未读取 |

## 变更与维护记录

| 时间 | 动作 | 请求 | 结果/依据 |
|---|---|---|---|
| auto | merge_duplicate_word_forms |  | 归一化词形相同；合并别名、证据与出现次数，保留稳定 ID |
| C03 | correct_correspondence | R1 | 依据材料中“孔容 / pore volume”的逐字对应更正英文名 |
| C03 | merge_duplicate_word_forms | R2 | 重复词形按归一化中英文键合并；保留最早稳定 ID，其余 ID 记入 merged_from 与 aliases |
| C03 | deduplicate_source_entries | R3 | 以 DOI + 标题归一化识别同论文重复入口；保留主来源 ID，其余映射为 source_alias，不重复计证据 |
| C03 | check_and_update_boundary | R4 | 边界已按证据中的限定语句更新 |
| C03 | add_new_term | R5 | 无逐字原文证据（access_failed），按规则进入待补证表 |
| C03 | record_access_limitation | R6 | 未取得全文/访问受限已在待补证表与不确定性中记录；仅使用实际读到的本地材料，未编造引文 |

## 限制与未完成项

- 共有 2 条待补证条目（原因见 pending.json），不得当作已核验术语引用。
- 来源清单中以下条目未能读取本地文件或来源卡：S05。
- C03 维护记录保留在 changes.json；未取得全文的来源仅按本地已读材料处理，未补造引文。