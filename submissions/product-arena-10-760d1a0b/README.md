# literature-kg-evidence — 文献知识图谱构建 Skill（v34）

面向“文献知识图谱构建 / Reading 15”任务的可运行 Skill。它把两篇独立论文材料转成带证据的实体—关系图，绑定 JATS 段落 ID 与原文短引，记录跨篇别名对齐/同名异物冲突，执行 4 个真实查询并做质量审计，最终生成可复核的 `result.json`。

## 文件结构

```
SKILL.md                 主技能说明（frontmatter + 执行协议 + 数据模型 + 自检）
scripts/kg_tool.py       纯标准库工具：run / index / build / autoquery / validate / query / update / export / result
scripts/selftest.py      离线端到端回归测试（JSON/JATS、内嵌 XML、跨篇对齐、别名升级、冲突候选、篡改校验、文本/路径查询、增量更新）
references/schema.md     节点与关系类型、证据规则、claim_origin、质量审计与评分维度对照
examples/demo_case.md    最小输入/输出示例（仅示意，不是正式答案）
examples/minimal_input/  可直接运行的合成最小输入（case/manifest/两篇材料）
examples/example_only_result.json  上述合成输入实际跑出的示意 result.json（含 example_only 标记）
README.md                安装、使用、限制与维护说明
SUBMISSION.md            好任务 / 好作品 / 好效果说明
GITHUB_URL.txt           公开仓库位置
```

## 安装与依赖

- 只需 Python 3（标准库，无第三方依赖，无需联网）。
- 将整个目录放入 `/skills/weekly-skill`（或任何可读技能目录）后，Agent 读取 `SKILL.md` 即可触发。
- 运行输入约定：`/input/case.json`、`/input/task.md`、`/input/materials/…`；输出目录 `/app/output`。

## 最小运行流程

```bash
# 一键端到端（推荐）：index -> build -> autoquery -> validate -> result -> export
python /skills/weekly-skill/scripts/kg_tool.py run --input /input --out /app/output --work /app/work

# 分步运行（需要人工/模型修订 graph.json 时使用）
python /skills/weekly-skill/scripts/kg_tool.py index --input /input --out /app/work
python /skills/weekly-skill/scripts/kg_tool.py build --index /app/work/paragraph_index.json --out /app/work/graph_seed.json
python /skills/weekly-skill/scripts/kg_tool.py autoquery --graph /app/output/graph.json --out /app/output/queries.json
python /skills/weekly-skill/scripts/kg_tool.py validate --graph /app/output/graph.json --index /app/work/paragraph_index.json --queries /app/output/queries.json --out /app/output/validation.json
python /skills/weekly-skill/scripts/kg_tool.py result --case /input/case.json --graph /app/output/graph.json --queries /app/output/queries.json --validation /app/output/validation.json --out /app/output
python /skills/weekly-skill/scripts/kg_tool.py update --graph /app/output/graph.json --index /app/work/paragraph_index_new.json --out /app/output/graph_updated.json
python /skills/weekly-skill/scripts/kg_tool.py export --graph /app/output/graph.json --out /app/output/graph_views

# 本地回归（不需要输入数据或网络）
python scripts/selftest.py
# 用合成最小输入跑一遍：
python scripts/kg_tool.py run --input examples/minimal_input --out /tmp/kg_example_out --work /tmp/kg_example_work
```

`run` 会生成 `result.json`、`graph.json`、`queries.json`、`evidence.jsonl`、`validation.json`、`report.md` 和 `graph_views/`。`build` 生成的是高召回草稿，正式提交前执行 Agent 必须按 `SKILL.md` 第 2–3 节逐段核对（删除泛词节点、核对关系方向与语义）；`validate` 只验证证据可回查和结构完整，不替代语义判断。`result.json` 内的 `quality_audit` 会给出逐来源统计、类型分布、证据绑定数、短引完全匹配检查与别名决策汇总，便于在提交前发现缺口。

## 支持输入

- `corpus-manifest.json` + `primary-material.json` / `secondary-material.json` / `material.json`（JSON 段落结构，按文件名/清单映射独立 `source_id`；`index` 对全局段落文本哈希去重，避免重复汇总把同一段重复写入两篇来源）。
- 独立 JATS/NXML `.xml`/`.nxml` 文件，以及 JSON 包装内嵌的 JATS XML（按 `<p id="...">` 抽取正文段落及 `<title>` 章节）。
- 纯文本/Markdown 材料（按段落分割，生成派生定位 ID 并标注不确定性）。

## v34 相对 v33 的主要增强

- 新增 `run` 一条命令跑通端到端管线，减少评测时手工步骤与遗漏。
- 实体抽取：缩写节点遇到全称时升级并合并（如先见 `MDS` 后见 `Maximum Dose Strength`）；支持小写全称别名与带逗号说明的缩写（`MP, release 2025`）；对重复专名、数据集/队列、数值语境指标补充候选；过滤停用词、句子性伪实体、泛化方法短语、两字母任意代码与过长非实体短语。
- 关系抽取：新增 `predicts`、`derived_from`、`measured_by` 指标句以及 `higher/better than` 比较模式；按主语/宾语角色清洗关系短语；对实体对做精度复筛，剔除动名词/报告性主语和过长主语造成的伪关系。
- 跨篇对齐与冲突：同全称跨篇保守合并，缩写/短名/同名泛词保持独立；对未解决的跨篇候选写入 `conflicts` 的 `keep_separate` 记录，避免静默合并。
- 查询：默认生成 4 个（Q1 实体关系、Q2 跨篇对齐候选、Q3 冲突与不确定性、Q4 来源覆盖审计），全部基于最终图谱真实 ID。
- 结果与审计：`result.json` 增加 `quality_audit`（逐来源统计、类型分布、证据绑定、短引校验、别名决策），自动说明派生段落 ID 定位限制，去除默认重复顶层字段以控制体积，并增强 `output_contract` 字段别名映射。

## 限制

- 不做 PDF 页码推断（题包没有 PDF 页码）。
- 自动实体抽取是启发式高召回草稿；专有名词、复杂缩写和跨篇条件仍需模型/人工逐条核对；必要时在执行阶段删减低质量节点与关系，再重跑 `autoquery`、`validate`、`result`。
- 不预置任何正式案例答案；`examples/` 只用合成示意材料。
- 不编造未报告数据、数值、图谱边或基准分数。

## 维护

- 版本：`kg-evidence-v1`（v34，2027-01-01）。
- 修改 schema 时同步更新 `references/schema.md`、`SKILL.md` 与 `kg_tool.py` 的 `ALLOWED_RELATIONS/ALLOWED_TYPES`。
- 修改脚本后用 `python -m py_compile scripts/kg_tool.py` 与 `python scripts/selftest.py` 回归。
