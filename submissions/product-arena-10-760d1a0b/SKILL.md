---
name: literature-kg-evidence
description: 从科研论文材料构建可核验的文献知识图谱：抽取实体与有向关系、绑定独立 source_id/paragraph_id/原文短引、处理跨篇别名对齐与同名冲突、执行至少 3 个可回查查询并输出 result.json。用于“文献知识图谱构建”“Reading 15”“实体关系抽取”“证据绑定”“科研论文图谱”“跨篇对齐”等任务。
---

# 文献知识图谱构建 Skill（证据优先版）

把输入论文材料转成**可查询、可回查、可复核**的知识图谱。核心不是写一篇综述，而是产出真实的实体、关系、证据定位、跨篇对齐记录和实际查询结果。默认直接完成 `/app/output/result.json` 与配套文件，不反问我“要不要继续”。

## 0. 运行协议（评测时最高优先级）

1. 先读 `/input/task.md` 和 `/input/case.json`：记下 `case_id`、`output_contract` 全部必填字段、材料路径和题面约束。
2. 先跑索引脚本（不提交任何预先写好的答案）：
   ```
   python /skills/weekly-skill/scripts/kg_tool.py index --input /input --out /app/work
   ```
   得到 `/app/work/paragraph_index.json`：每个段落的 `record_id`、`source_id`、`paragraph_id`、`section`、`text`。**所有段落定位以这个索引和原始输入为准；没有 JATS 段落 ID 时只能用派生 ID 并写明不确定性，不能把自建页面编号说成 PDF 页码。**
3. 阅读 `paragraph_index.json` 和所有原始材料；用 `kg_tool.py build` 生成初始图谱草稿：
   ```
   python /skills/weekly-skill/scripts/kg_tool.py build --index /app/work/paragraph_index.json --out /app/work/graph_seed.json
   ```
   草稿只是高召回起点，必须逐段人工/模型复核：删除泛词与未见实体，补足至少 2 篇材料的实体/关系/证据，修改关系方向或类型。工具会保守地按“相同专名全称且类型兼容”对齐跨篇节点（在 `aliases` 写 `decision:"merge"`，各边条件保持独立）；缩写、短名、泛词（如 machine learning）一律不自动合并。
4. 将最终图谱写为 `/app/output/graph.json`（结构见第 2 节）。若你手动改过节点/边/别名/冲突，先重建查询，让所有查询 ID 指向最终图谱：
   ```
   python /skills/weekly-skill/scripts/kg_tool.py autoquery --graph /app/output/graph.json --out /app/output/queries.json
   ```
   然后跑严格校验：
   ```
   python /skills/weekly-skill/scripts/kg_tool.py validate --graph /app/output/graph.json --index /app/work/paragraph_index.json --queries /app/output/queries.json --out /app/output/validation.json
   ```
   把所有 `errors` 清零；`warnings` 在 `uncertainties` 说明。不要伪造 `paragraph_id` 或原文短引。
5. 直接运行 `kg_tool.py result` 生成 `/app/output/result.json`、`report.md`、`evidence.jsonl`（它会自动读取同目录 `validation.json`，也建议显式传 `--validation`；必须把真实图谱与查询写进去）：
   ```
   python /skills/weekly-skill/scripts/kg_tool.py result --case /input/case.json --graph /app/output/graph.json --queries /app/output/queries.json --validation /app/output/validation.json --out /app/output
   ```
6. 交付前逐条自检：
   - [ ] `result.json` 的 `case_id` 与 `/input/case.json` 一致，`output_contract` 的每个字段存在且非空。
   - [ ] 每篇独立论文有独立 `source_id`，根 DOI/title/authors 只属于第一篇，未套到第二篇。
   - [ ] 每个实质节点和每条边至少有 1 条可验证证据（独立论文 `source_id` + `paragraph_id` + 原文短引），短引是索引原文的逐字子串。
   - [ ] 没有把共现、综述转述、常识补全或模型推测写成直接关系；每边写明方向、证据强度与适用条件（如有）。
   - [ ] 至少 3 个实际查询，包含结果子图/节点/边、支撑证据，以及无法确定或信息不足之处。
   - [ ] 有跨篇对齐记录：明确哪些合并、哪些只是候选、哪些绝不能合并（同名异物、缩写冲突、条件/样本不同）。
   - [ ] 未报告项写“材料未提供”，源内/跨源冲突显式保留，不把不同论文的条件、样本或数值合成一个结论。
   - [ ] 输入有缺失、解析失败或字段歧义时，在 `uncertainties` 逐条说明并保留部分结果，不静默丢弃。

## 1. 输入识别与来源隔离

- 先列出 `/input` 下全部文件（`materials/`、`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`、`task.md`、`case.json`）。
- `corpus-manifest.json` 可能包含每个 `source_id`、DOI、标题、作者、文件、哈希和许可证。为两篇独立论文分别建立 `sources` 条目；`source_id` 用题面清单中的 ID（若有），否则用稳定短 ID 如 `S1`/`S2`，并记录来源文件名和 DOI。
- `material.json` 是正文段落汇总索引时，可用来交叉提取 `paragraph_id`；`primary-material.json` 和 `secondary-material.json` 保留各自原论文（可能是段落列表，也可能是内嵌 JATS XML 字符串，`index` 两种都会识别）。不要把两篇原文中相同文件格式当成两篇证据，也不要把第一篇的根元数据复制到第二篇。
- 段落位置使用组织方 **JATS 段落 ID**（如 `sec-1-p-2`、`p-004`）并记录 `section`（若有）；本任务包没有 PDF 页码，不得推测页码。若原文只有行或段落文本，使用索引生成的 `derived-...` ID，并在 `uncertainties` 说明“没有正式段落 ID，使用索引派生定位”。

## 2. 图谱数据模型（写入 graph.json）

最小结构：
```json
{
  "schema_version": "kg-evidence-v1",
  "sources": [
    {"source_id":"S1","title":"...","doi":"...","authors":["..."],"file":"...","metadata_source":"corpus-manifest.json"}
  ],
  "nodes": [
    {"id":"N1","name":"规范名","type":"Method|Material|Task|Metric|Species|Dataset|Conclusion|Person|Other",
     "aliases":["全称","缩写"],"source_ids":["S1"],
     "evidence":[{"source_id":"S1","paragraph_id":"p-004","quote":"逐字原文短引","section":"Methods"}],
     "notes":"可选：定义/边界"}
  ],
  "edges": [
    {"id":"E1","source":"N1","target":"N2","type":"uses|evaluated_on|outperforms|compares_with|supports|contradicts|associated_with|is_a|part_of|measured_by|mentions",
     "direction":"source_to_target","claim":"作者直接陈述/支持/比较/矛盾等关系的短句概括",
     "claim_origin":"author_claim|cited_restatement|background|unknown",
     "conditions":"适用条件、样本、剂量、时间窗等；无则空字符串",
     "evidence":[{"source_id":"S1","paragraph_id":"p-004","quote":"逐字原文短引","section":"Results"}],
     "evidence_strength":"direct|indirect|uncertain",
     "source_ids":["S1"]}
  ],
  "aliases": [
    {"canonical_id":"N1","surface":"...","source_ids":["S1"],"paragraph_id":"p-004","quote":"...","decision":"merge|keep_separate|candidate"}
  ],
  "conflicts": [
    {"type":"same_acronym_different_expansion|different_condition|different_sample|contradictory_finding|other",
     "entities":["N1","N2"],"description":"...","evidence":[{"source_id":"...","paragraph_id":"...","quote":"..."}],
     "resolution":"keep_separate|flag_uncertain|needs_review"}
  ],
  "queries": [
    {"query_id":"Q1","question":"...","executed":true,"result_nodes":["N1"],
     "result_edges":["E1"],"answer":"...","evidence":[...],"uncertainties":"...","status":"ok|partial|no_result"}
  ]
}
```

硬性规则：
1. 节点名必须真的出现在其证据短引/原文段落中；不把模型常识补出的概念当节点。
2. 每条实质边必须有独立 `source_id`、`paragraph_id` 和原文短引；方向按原文。`evidence_strength`：作者原文直接证明为 `direct`；需要推断/转述为 `indirect`；不能确定或冲突为 `uncertain`。`claim_origin` 区分 `author_claim`（作者自述）、`cited_restatement`（他人转述）、`background`（背景综述）、`unknown`；转述/背景不得标成 direct。不要把 `associated_with` 自动降级或升级成因果。
3. 关系类型只用 `uses`（使用/采用）、`evaluated_on`（在某个数据/材料/样本上评价）、`outperforms`（优于/超过）、`compares_with`（与…比较）、`supports`（支持/一致）、`contradicts`（矛盾/相反）、`associated_with`（相关，非因果）、`is_a`（类型）、`part_of`（部分）、`measured_by`（用某指标测量）、`mentions`（仅共现/提及）。若原文关系不明确，宁可不建边，放到 `uncertainties` 或 `conflicts`。
4. 同一对象跨篇处理：先在每篇内独立建节点；只有两篇中明确出现**同一全称/同一化合物标识/同一 DOI 对象**且没有冲突时，才可合并为同一 canonical 节点，并在 `aliases` 记录 `decision:"merge"` 及依据。仅缩写相同但全称不同、或同名但样本/物种/材料不同，必须保持不同节点并写入 `conflicts`（`same_acronym_different_expansion` / `different_sample` / `different_condition`）。通用词（如 "model"、"method"、"dataset"）不得仅因字面相同合并。
5. 不要把两篇论文的数值结果、样本量、条件合并成单一结论。每条结论保留 `source_ids`；跨篇结论只能写“两篇分别报告……”，并分别附证据。
6. 每篇至少保留若干实质节点和边，但宁可少而准，也不堆砌低证据节点。至少覆盖题目强调的四类：实体、关系、别名/冲突、证据绑定查询。

## 3. 抽取与对齐工作流

### 3.1 实体
- 优先从 Methods/Results 段抽取：方法、材料/药物/化合物、任务、指标、数据集/队列、物种/样本、结论；人物（作者）只有在正文或元数据明确出现时建节点，且不把作者=结论。
- 每发现一个节点，立刻从原文复制 ≤280 字符的「原文短引」到 `evidence.quote`；不要改写短引，不要加上原文没有的内容。
- 检测 `全称 (ABC)` 别名；把全称和缩写放入同一节点 `aliases`，记录证据与合并决定。缩写跨篇要单独核对扩展全称，不能自动合并。

### 3.2 关系
- 只对有明确谓词的句子建边：
  - `X was used/applied/employed for Y` → `uses`（按原文实际语义，必要时保留条件）。
  - `X was evaluated/tested on Y` 或 `in Y` → `evaluated_on`。
  - `X outperformed/improved/achieved higher than Y` → `outperforms`，方向 source→target；相反则反向。
  - `X compared with Y` → `compares_with`。
  - `X supports/is consistent with/confirms Y` → `supports`。
  - `X contradicts/is inconsistent with Y` → `contradicts`。
  - `X was associated with Y` → `associated_with`，注明“相关非因果”。
  - `X is a/an Y` → `is_a`；包含关系 → `part_of`。
- 共现（同段/同句出现）不等于关系；摘要/引言的背景性转述不要写成“本文证明”。
- 每条边填写 `conditions`（样本、物种、剂量、时间、平台、统计口径等原文条件）和 `evidence_strength`；不明确就写空/uncertain。

### 3.3 跨篇对齐与冲突记录
- 建 `aliases`：每个别名出现处记录 `surface`、`source_id`、`paragraph_id`、`quote`、`decision`（merge / candidate / keep_separate）和理由。
- 建 `conflicts`：同名异物、缩写歧义、条件不同、样本不同、结论相反/不一致分别记录；无法判断时 `resolution:"needs_review"`，并在 `uncertainties` 中说明。
- 至少做一次两篇之间的候选对齐分析：列出 2–5 个候选同一概念或表面相似术语，并逐项给出“合并 / 不合并 / 仅候选”的理由；不要把这一步省略成一句“已对齐”。
- `build` 的自动合并只限“专名全称完全相同 + 类型兼容”；你要核对 `aliases.decision=="merge"` 是否确实同一对象、是否只是同名异物；若错合，拆回独立节点并改为 `keep_separate`/`conflicts`。通用方法/材料词（如 machine learning）即使同名也保持独立，不因字面相同合并。

### 3.4 查询（至少 3 个，必须真实执行）
用最终 `graph.json` 运行查询（可用脚本）并写入 `queries.json`；每个查询必须给出：
- `question`、`query`（图遍历/过滤表达式或等价说明）、`executed: true`；
- `result_nodes` / `result_edges`（真实 ID）；
- `answer`：基于图谱的中文回答，逐句对应证据；
- `evidence`：来自节点/边的真实证据；
- `uncertainties`：无法确定或无结果的边界；
- `status`: ok/partial/no_result。

建议覆盖以下三类，便于评审看到完整性：
1. 实体/关系查询：某实体与哪些方法/材料/指标相连，方向与条件是什么。
2. 跨篇查询/对齐查询：两篇共同出现或表面相似的术语，哪些可合并、哪些不能合并、依据是什么。
3. 冲突/缺口查询：哪些关系是 uncertain、矛盾或材料未报告；没有结果也要如实写 `no_result` 并说明图谱中没有支持边。

可运行：
```
python /skills/weekly-skill/scripts/kg_tool.py query --graph /app/output/graph.json --entity "N1" --depth 1 --out /app/work/query_sample.json
python /skills/weekly-skill/scripts/kg_tool.py query --graph /app/output/graph.json --text "GraphProbe cohort" --depth 1 --out /app/work/query_text.json
python /skills/weekly-skill/scripts/kg_tool.py query --graph /app/output/graph.json --path "GraphProbe" "PathNet" --out /app/work/query_path.json
```
脚本帮助生成子图与证据；最终 `queries.json` 仍要由你核对答案与证据。`--text` 按名称/别名/证据文本匹配并可选 `--depth` 扩展邻居；`--path` 返回两实体间的有证据最短路径，若无路径要如实写 `no_result`。

## 4. 输出文件与 result.json

至少生成：
- `/app/output/graph.json`：最终图谱（含 sources/nodes/edges/aliases/conflicts）。
- `/app/output/queries.json`：至少 3 个已执行查询。
- `/app/output/evidence.jsonl`：把每个节点/边/查询的证据扁平化，每行 `{kind,id,source_id,paragraph_id,quote}`，便于复核。
- `/app/output/validation.json`：校验结果。
- `/app/output/report.md`：一页说明（数据来源、方法、图谱统计、关键发现、跨篇对齐/冲突、查询、限制、自检）。
- `/app/output/result.json`：主交付物。顶层包含：
  - `case_id`：必须来自 `/input/case.json`（无则取目录名）；
  - `status`：`ok|partial|failed`；
  - `summary`：2–4 句结论；
  - `text`：完整中文报告正文（不要只写“见 report.md”）；
  - `graph`：完整图谱对象（与 graph.json 一致）；
  - `queries`：至少 3 个查询对象；
  - `evidence`：证据汇总（可复用 graph 中 evidence 扁平列表）；
  - `uncertainties`：数组，列明材料缺失、未报告、无法判断、冲突；
  - `changes`：本次实际执行了哪些步骤（例如索引了多少段、建了多少节点边、修正了哪些草稿错误）；
  - `validation`：校验摘要；
  - 同时把 `/input/case.json` 中 `output_contract` 要求的每个字段按原名填为顶层字段（若题面字段名不同，两者都保留；不要遗漏）。

如果 `output_contract` 字段与其他任务无关，按实际题意映射：`answer/text`→报告全文；`graph/nodes/edges`→图谱；`sources/evidence`→证据；`queries`→查询；`uncertainty/uncertainties`→不确定性；`status`→状态。无法确定字段语义时，在 `uncertainties` 中写明并给出合理别名，不删字段。

## 5. 脚本用法（纯 Python 标准库，无需联网）

脚本路径：`/skills/weekly-skill/scripts/kg_tool.py`（本地开发时是相对路径 `scripts/kg_tool.py`）。

```
# 1) 建立段落索引（递归读取 /input 下 JSON/XML/TXT，优先保留 JATS paragraph id）
python scripts/kg_tool.py index --input /input --out /app/work

# 2) 生成高召回初始图谱（之后必须人工/模型复核修正）
python scripts/kg_tool.py build --index /app/work/paragraph_index.json --out /app/work/graph_seed.json

# 3) 校验最终图谱：证据短引必须逐字出现在对应段落
python scripts/kg_tool.py validate --graph /app/output/graph.json --index /app/work/paragraph_index.json --out /app/output/validation.json

# 4) 查询某个实体/来源/关系、文本检索或路径查询
python scripts/kg_tool.py query --graph /app/output/graph.json --entity "N1" --depth 1
python scripts/kg_tool.py query --graph /app/output/graph.json --text "GraphProbe cohort" --depth 1
python scripts/kg_tool.py query --graph /app/output/graph.json --path "GraphProbe" "PathNet"
python scripts/kg_tool.py query --graph /app/output/graph.json --suggest 3

# 4b) 复核/修改图谱后重建 3 个带证据查询（直接更新 graph.json 的 queries 字段，并写 queries.json）
python scripts/kg_tool.py autoquery --graph /app/output/graph.json --out /app/output/queries.json

# 5) 增量更新：加入新来源时保留旧节点/边编号；短名/缩写不自动合并；全称精确合并需 --merge-exact
python scripts/kg_tool.py update --graph /app/output/graph.json --index /app/work/paragraph_index_new.json --out /app/output/graph_updated.json
python scripts/kg_tool.py update --graph /app/output/graph.json --index /app/work/paragraph_index_new.json --out /app/output/graph_updated.json --merge-exact

# 6) 导出可读图谱文件（Mermaid、Graphviz DOT、TSV、Markdown 摘要）
python scripts/kg_tool.py export --graph /app/output/graph.json --out /app/output/graph_views

# 7) 生成 result.json、evidence.jsonl、report.md（自动读取同目录 validation.json；仍需你复核并补全 output_contract）
python scripts/kg_tool.py result --case /input/case.json --graph /app/output/graph.json --queries /app/output/queries.json --validation /app/output/validation.json --out /app/output --index /app/work/paragraph_index.json

# 8) 本地回归测试（无需联网；验证 JSON/JATS 索引、别名冲突、校验、查询、增量更新与导出）
python scripts/selftest.py
```

脚本输出错误时先读 `/app/output/validation.json` 的 `errors`，回到原文修正，不要把错误藏到 `text` 中。若 `case.json` 或材料缺失，创建诚实的 partial 结果并写明原因；若文件不是 JSON/文本，不要猜内容。

## 6. 自动化校验规则（validate 会检查）

- `errors`（必须清零）：节点/边缺证据；引用的 `source_id`/`paragraph_id` 不存在；`quote` 不是该段原文的逐字子串或过短；节点/边/别名/冲突的证据来源不在其 `source_ids` 中；边端点不存在或自环；关系类型不在允许表；查询数 <3、`query_id` 重复或 `executed` 非 true；跨篇节点没有 `aliases` 记录；两篇独立来源错误共用同一 DOI；别名/冲突证据无法回查；覆盖不足两篇来源。
- `warnings`（写入 uncertainties）：节点数/边数偏少；没有覆盖 2 个来源；查询没有跨篇或冲突类；某来源没有实质边；原句含条件线索但 `conditions` 为空；冲突缺 evidence；存在疑似泛词节点。
- 校验只证明“证据可回查”，不替代语义判断：你必须自己核对关系方向、条件、缩写扩展和作者转述边界。

## 7. 最小示例（仅示意，不要冒充正式答案）

输入：两篇论文段落含 `"We applied GraphProbe (GP) to the TCGA cohort."`（S1/p2）和 `"GraphProbe was tested on the MET dataset."`（S2/p1）。
输出示意：
- 节点 `GraphProbe`（aliases: `GP`）证据分别为 S1/p2 与 S2/p1；
- 边 `GraphProbe --evaluated_on--> TCGA cohort`（S1/p2，conditions: 该篇队列），另一条 `GraphProbe --evaluated_on--> MET dataset`（S2/p1，conditions: 另一篇数据集）；
- 产生候选对齐 `GraphProbe` vs 另一篇同名缩写？只有在全称/对象证据一致时才 `merge`，否则写入 `conflicts` 或 `candidate` 并说明不能把两个队列结果合并。
- 查询 “GraphProbe 在哪些数据上评估？” 返回两条边及各自证据；查询 “TCGA 和 MET 是否可以直接合并结论？” 返回 `no_result` 或 `partial`，说明跨篇条件不同、不得合并数值结论。

这份示例只说明接口和证据粒度，**不要提交为正式案例答案**。

## 8. 失败与边界处理

- 文件缺失/无法解析：在 `status` 中写 `partial`/`failed`，`uncertainties` 写文件名、原因和人工接管位置；保留已完成的真实图谱。
- 同一段落有多个实体/关系：允许共享同一个 `paragraph_id`，但每条边仍需自己的短引与方向。
- 没有足够关系建边：不要硬凑；保留节点和 `mentions` 之外的空白，并把“图谱中没有支持某关系的边”写入查询的 `no_result`/`uncertainties`。
- 语言：优先中文报告；实体名保持原文拼写并保留别名；术语首次出现可加英文缩写。