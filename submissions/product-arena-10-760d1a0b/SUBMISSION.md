# 好任务 · 好作品 · 好效果

## 好任务：这个 Skill 解决什么问题

文献知识图谱任务不是“把两篇 PDF 丢进通用摘要器”。组织方会提供两篇来源独立的论文材料，要求抽取实体与有向关系，把每条实质结论绑定到 JATS 段落 ID 和逐字原文短引，处理跨篇别名和同名异物，并用真实查询证明图谱可查。通用学术 Agent 容易犯三类错：把两篇的 DOI/作者/队列混在一起；只有节点没有可回查证据；把共现或背景引用写成支持/优于关系。

`literature-kg-evidence` 把上述易错点变成固定流程和可执行校验：
- `run`：一条命令依次执行 `index -> build -> autoquery -> validate -> result -> export`，直接输出完整交付目录，减少评测 Agent 漏步骤或重复劳动；每一步也可单独运行。
- `index`：按材料清单把不同来源的段落独立映射到 `source_id + paragraph_id + section`，不混用两篇元数据；对全局段落文本做哈希去重，避免 `material.json` 重复汇总把同一段写成两篇来源证据；JATS/NXML 用 ElementTree 解析并保留 `p id`/章节/自身 front matter 元数据，JSON 包装内嵌的 JATS XML 也会自动按段落解析，独立 `.xml/.nxml` 文件同样支持，解析失败才回退正则。
- `build`：生成高召回实体/关系/别名/冲突草稿，记录条件短语、关系方向与 `claim_origin`（作者自述/他人转述/背景）；对两篇来源中相同的专名全称且类型兼容者保守自动对齐（记录 `decision:"merge"`，保留各自来源和边条件），缩写、短名、泛词绝不自动合并；先出现缩写、后出现全称时升级节点并合并；对无法确认的跨篇同名/缩写写入 `conflicts` 的 `keep_separate` 记录；正式提交前由 Agent 按规则逐条核对。
- `autoquery` / `validate`：节点/边改动后从当前图谱重算 4 个真实查询（Q1 实体关系、Q2 跨篇对齐候选、Q3 冲突与不确定性、Q4 来源覆盖审计），避免查询引用过期 ID；校验每个节点/边/别名/冲突的 `source_id`、`paragraph_id`、逐字短引、来源一致性、转述边界、关系类型、证据强度与查询完整性；重复 DOI、篡改短引、错误来源都会报错。
- `query` / `result`：支持实体/类型/来源/关系过滤、文本检索、邻居扩展、两实体最短路径；`result` 自动读取 `validation.json`，生成含 `case_id`、图谱、4 个查询、证据、`quality_audit`、不确定性、状态与 `output_contract` 字段的 `result.json`。
- `update` / `export`：增量追加新来源时保留全部旧节点/边编号，`update_log` 记录新增/合并/冲突处置；导出 Mermaid、Graphviz DOT、节点/边 TSV 与 Markdown 摘要。
- `selftest.py`：离线端到端回归测试，覆盖两篇 JSON、JSON 内嵌 JATS XML、JATS 命名空间、跨篇专名对齐、别名冲突、篡改短引拦截、文本/路径查询、`autoquery`、增量更新和 `output_contract` 字段填充。

## 好作品：设计与创新

1. **证据优先的数据模型**：节点、边、别名、冲突和查询都强制绑定原文位置与逐字 quote；没有证据的推断只能进 `uncertainties`，不能伪装成 direct 关系。
2. **两篇独立来源隔离**：根 DOI/title/authors 只属于第一篇；第二篇从清单或正文重建身份。跨篇同名/同缩写只在明确依据下对齐，并记录 `aliases`；不能确认的写入 `conflicts`，保留独立节点。
3. **关系语义与来源边界**：区分 `outperforms`、`compares_with`、`evaluated_on`、`associated_with`，并新增 `predicts`（预测/分类）与 `derived_from`（来自/基于某数据或方法）；不允许把共现写成因果或方向相反；`claim_origin` 区分作者自述、他人转述与背景综述，转述/背景自动降为 indirect，避免把引用句写成“本文证明”；关系短语按主语/宾语角色清洗并做实体对精度复筛。
4. **真实查询闭环**：`autoquery` 在最终图谱修改后重算 4 个带证据查询，覆盖实体关系、跨篇对齐、冲突缺口、来源覆盖审计；所有 result_nodes/result_edges 都指向现存 ID；查询不是给评分器看的空壳；支持实体/文本/路径查询与邻居扩展；`result.json` 另附 `quality_audit` 逐来源统计、类型分布、证据绑定、短引完全匹配与别名决策，方便执行 Agent 自查后再提交。
5. **增量更新与可读导出**：`update` 在新论文加入时保留全部既有节点/边编号，新增节点续接编号，短名/缩写只记 candidate 不自动合并，多词全称精确合并需显式 `--merge-exact` 并写入 `update_log`；`export` 输出 Mermaid、Graphviz DOT、节点/边 TSV 与 Markdown 摘要。
6. **可运行、可复核、可复用**：纯 Python 标准库，无网络与第三方依赖；同一工具可处理 JSON、JSON 内嵌 JATS、独立 JATS XML、纯文本；输出契约字段自动映射但不发明类型词；缺文件或解析失败保留 partial 与错误原因。

## 好效果：交付与验证

- 离线回归 `scripts/selftest.py` 已通过：两篇 JSON 案例生成 9 节点/7 边/3 别名/1 同名缩写冲突，`validate pass=true errors=0 warnings=0`；JSON 内嵌 JATS XML 包装案例正确保留 `wp-1`/`wp-2` 并把两篇都提到的 GraphGlow 对齐为单节点（`source_ids=["S1","S2"]`、`aliases.decision="merge"`）；JATS 命名空间案例正确保留 `p-1`/`p-2`、章节 `Methods` 与自身标题/DOI/作者；篡改短引/别名证据的负例被校验拦截；文本检索与最短路径查询返回证据；增量更新加入第三篇来源时旧节点/边编号全部保留、`update_log` 记录新增来源、`--merge-exact` 合并多词全称并保留原 ID；export 成功生成 Mermaid/DOT/TSV/Markdown 五种可读文件；`result` 自动读取 validation，`output_contract` 不再把 `string/object/array` 等类型词误当字段名。
- 真实开放获取 JATS 压力测试（Europe PMC PMC13894283 / PMC13878683 两篇论文，临时下载、不入包）：`run` 成功，`validation pass=true errors=0 warnings=0`，得到 55 节点/5 条经原文核对的有向边/31 别名/3 条 keep_separate 候选记录，`result.json` 约 160KB；标题、章节、段落 ID、缩写全称（MDS、BDDCS、SMILES、Materials Project 等）被正确保留，错误候选与重复节点已清理。额外在量子计量与蛋白质预测两对开放论文上做鲁棒性测试，均 `validation pass=true errors=0`（仅因关系边偏少给出可解释的 warning），未出现错误关系边。
- 合成最小示例 `examples/minimal_input/` 可独立运行，`examples/example_only_result.json` 是实际运行的示意输出并带 `example_only` 标记，不冒充正式案例答案或平台分数。
- 校验不是“跑完就算”：`validate` 逐条比对 quote 是否为所属段落的连续子串、source/paragraph 是否存在、节点/边类型是否合法、别名是否指向有效节点、冲突是否保留独立实体、查询是否≥3 且带答案和证据。
- 与通用 Skill 的区别：本包按官方 `task.md` 的输入约定、段落定位和评分维度（实际效果 40 / 使用增益 25 / 创新增益 15 / 可靠体验 10 / 生态贡献 10）逐项落地，而不是把通用学术回复换标题。
- 局限透明：自动 build 是启发式草稿，正式效果依赖执行 Agent 逐段核对；本包不编造基准分数，不包含正式案例答案，也不做 PDF 页码猜测。

## 可运行证据

- 公开仓库：见 `GITHUB_URL.txt`。
- 本地回归：`python -m py_compile scripts/kg_tool.py` 通过；`examples/demo_case.md` 记录合成案例的输入结构与输出字段。
- 正式输出契约：`/app/output/result.json` 包含 `case_id`、三张表、别名、冲突、4 个查询、质量审计、不确定说明与状态；`queries.json` 可直接复核每个查询答案的证据。