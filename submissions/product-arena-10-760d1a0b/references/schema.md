# 图谱 Schema 与评分点对照

## 1. 节点类型

| type | 含义 | 典型证据 |
|---|---|---|
| Method | 方法、模型、算法、检测/分析流程 | 方法段落中作者使用的名称 |
| Material | 材料、化合物、药物、细胞/蛋白/基因等研究对象 | 原文中的物质或生物实体 |
| Task | 预测、分类、检测、分割等任务 | 任务描述句 |
| Metric | 指标或测量结果 | 指标定义或结果句 |
| Species | 物种、人群、样本来源 | 样本人群/物种描述 |
| Dataset | 数据集、队列、数据库、基准 | 数据/队列段落 |
| Conclusion | 作者明确陈述的结论 | “we found/showed...”句 |
| Person | 在正文/元数据中明确出现的人物 | 作者或研究者 |
| Other | 其他有原文依据的实体 | 原文短引 |

## 2. 关系类型（有向）

- `uses`：A 使用/采用 B；A 是主体，B 是被用工具/方法/材料。
- `evaluated_on`：A 在 B 上评估/测试/验证；B 是数据、队列、材料或样本。
- `outperforms`：A 优于 B；方向 A→B，必须有比较结果原文。
- `compares_with`：A 与 B 被比较；不暗示优劣。
- `supports`：A 支持 B；不要把同向叙述或背景引用当成支持。
- `contradicts`：A 与 B 矛盾/相反；注意条件与对象是否同一。
- `associated_with`：A 与 B 相关；必须标为间接证据，不能推出因果。
- `is_a`：A 是 B 的一种/一项。
- `part_of`：A 是 B 的一部分。
- `measured_by`：A 由 B 指标测量。
- `predicts`：A 预测/分类/估计 B；方向为模型/方法→目标或性质。
- `derived_from`：A 来自/基于/提取自 B（数据、模型或方法）；方向为结果/数据→来源。
- `mentions`：仅表示文本提及/共现；正式论证尽量少用，不能用它冒充关系证据。

每条边必须包含：`id`、`source`、`target`、`type`、`direction`、`claim`、`claim_origin`、`conditions`、`evidence[{source_id,paragraph_id,quote,section}]`、`evidence_strength(direct/indirect/uncertain)`、`source_ids`。

`claim_origin` 区分 `author_claim`（作者自述）、`cited_restatement`（他人转述，例如“X et al. reported…”）、`background`（引言/背景综述）、`unknown`（无法判断）。转述或背景关系不得标成 `direct`；validate 会对这种组合告警。

## 3. 证据与定位

- `source_id`：每篇独立论文的稳定 ID，与 `sources` 中一致；两篇不共享 DOI。
- `paragraph_id`：组织方 JATS 段落 ID。没有正式 ID 时使用索引派生 ID 并在 uncertainties 说明；不能冒充 PDF 页码。
- `quote`：原段落中的逐字连续子串，建议 ≤280 字符；禁止改写、拼接或加省略号。
- `evidence_strength`：`direct`（原文直接陈述）/`indirect`（需推理或转述）/`uncertain`（不能确定或存在冲突）。
- 合并节点需有 `aliases` 中的 `decision:"merge"` 与依据；不能合并的写入 `conflicts` 并保持独立。

## 4. 评分维度对应

| 评分维度 | 分值 | 本 Skill 的对应设计 | 交付证据位置 |
|---|---:|---|---|
| 实际效果 | 40 | 两篇独立来源；实体/关系/别名/冲突/证据；≥4 个查询（实体关系、跨篇对齐、冲突缺口、来源审计） | graph.json、queries.json、result.json |
| 使用增益 | 25 | 一键 `run` 管线（index→build→autoquery→validate→result→export）减少漏读、错配、遗漏步骤与证据返工 | validation.json、report.md、changes |
| 创新增益 | 15 | 别名与同名异物分离、缩写全称升级合并、条件/证据强度字段、可回查短引、keep_separate 候选记录 | aliases、conflicts、evidence |
| 可靠体验 | 10 | `quality_audit` 逐来源统计/短引校验、缺文件/解析失败/无结果/字段歧义保留 partial 与原因 | quality_audit、uncertainties、status、validation |
| 生态贡献 | 10 | SKILL.md、schema、脚本、最小示例、README/SUBMISSION、公开仓库 | 本包及 GitHub |

## 5. 增量更新约定（update）

- 旧图谱中的 `Nxxx`/`Exxx` 编号永不重排或重编号；新节点/边从现有最大编号继续递增。
- 新来源中的短名/缩写（单词或全大写）即使与旧节点同名也只记 `aliases[].decision="candidate"`，保持独立节点，不自动合并。
- 默认保守策略：新实体独立新增；只有显式 `--merge-exact` 且为多词全称、类型一致时，才合并到旧节点并记录 `decision="merge"` 与依据。
- 每次更新追加 `update_log`，写明 `new_source_ids`、`preserved_node_ids`、`preserved_edge_ids`、`added_nodes`、`merged_nodes`、`added_edges`、`skipped_duplicate_edges`、`added_aliases`、`added_conflicts` 与策略。
- 新增 `queries` 追加一条增量摘要查询；旧查询保持可执行，不改变旧结果。
- `export` 生成 `graph.mmd`、`graph.dot`、`nodes.tsv`、`edges.tsv`、`graph_summary.md`，便于阅读与复核；不替代 JSON 主图谱。

## 6. 常见错误（validate 会拦截）

- 引用了索引中不存在的 `paragraph_id` 或 `source_id`。
- `quote` 被改写、超出段落、带省略号或不足以定位。
- 把共同出现写成 `supports` / `outperforms`；把 `associated_with` 当因果。
- 同一缩写跨篇直接合并；只合并同名节点但未写 `aliases`。
- 只有 `no_result` 但未说明边界；查询不是 3 个或没有 `executed:true`。
- 把第一篇的 DOI/title 复制给第二篇；把两篇数值/样本合成一个结论。

## 7. 质量审计字段（result.json 的 quality_audit）

- `per_source`：每个 `source_id` 的节点数、边数、证据数，便于核对两篇是否均有实质内容。
- `node_types`：节点类型分布（Method/Material/Task/Metric/Species/Dataset/Conclusion/Person/Other）。
- `relationship_types`：边类型分布。
- `evidence_bindings`：节点/边绑定证据总数与未绑定数量。
- `quote_checks`：全部证据短引与对应段落原文的完全子串匹配检查结果（matched/total）。
- `alias_decisions`：merge/candidate/keep_separate 数量汇总，配合 `aliases`/`conflicts` 复核跨篇对齐决策。