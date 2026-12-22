# literature-kg-evidence — 文献知识图谱构建 Skill

面向“文献知识图谱构建 / Reading 15”任务的可运行 Skill。它把两篇独立论文材料转成带证据的实体—关系图，绑定 JATS 段落 ID 与原文短引，记录跨篇别名对齐/同名异物冲突，执行至少 3 个真实查询，并生成可复核的 `result.json`。

## 文件结构

```
SKILL.md                 主技能说明（frontmatter + 执行协议 + 数据模型 + 自检）
scripts/kg_tool.py       纯标准库工具：index / build / autoquery / validate / query / update / export / result
scripts/selftest.py      离线端到端回归测试（JSON/JATS、内嵌 XML、跨篇对齐、别名冲突、篡改校验、文本/路径查询、增量更新）
references/schema.md     节点与关系类型、证据规则、claim_origin、评分维度对照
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
python /skills/weekly-skill/scripts/kg_tool.py index --input /input --out /app/work
python /skills/weekly-skill/scripts/kg_tool.py build --index /app/work/paragraph_index.json --out /app/work/graph_seed.json
# 生成/复核最终 graph.json 后，重建 3 个查询并校验：
python /skills/weekly-skill/scripts/kg_tool.py autoquery --graph /app/output/graph.json --out /app/output/queries.json
python /skills/weekly-skill/scripts/kg_tool.py validate --graph /app/output/graph.json --index /app/work/paragraph_index.json --queries /app/output/queries.json --out /app/output/validation.json
python /skills/weekly-skill/scripts/kg_tool.py update --graph /app/output/graph.json --index /app/work/paragraph_index_new.json --out /app/output/graph_updated.json
python /skills/weekly-skill/scripts/kg_tool.py export --graph /app/output/graph.json --out /app/output/graph_views
python /skills/weekly-skill/scripts/kg_tool.py result --case /input/case.json --graph /app/output/graph.json --queries /app/output/queries.json --validation /app/output/validation.json --out /app/output

# 本地回归（不需要输入数据或网络）
python scripts/selftest.py
# 用合成最小输入跑一遍：
python scripts/kg_tool.py index --input examples/minimal_input --out /tmp/kg_example_work
```

`build` 生成的是高召回草稿，正式提交前执行 Agent 必须按 `SKILL.md` 第 2–3 节逐段核对；`validate` 只验证证据可回查和结构完整，不替代语义判断。

## 支持输入

- `corpus-manifest.json` + `primary-material.json` / `secondary-material.json` / `material.json`（JSON 段落结构，按文件名/清单映射独立 `source_id`）。
- JATS/NXML XML（按 `<p id="...">` 抽取正文段落及 `<title>` 章节）。
- 纯文本/Markdown 材料（按段落分割，生成派生定位 ID 并标注不确定性）。

## 限制

- 不做 PDF 页码推断（题包没有 PDF 页码）。
- 自动实体抽取是启发式高召回草稿；专有名词、复杂缩写和跨篇条件仍需模型/人工逐条核对。
- 不预置任何正式案例答案；`examples/` 只用合成示意材料。
- 不编造未报告数据、数值、图谱边或基准分数。

## 维护

- 版本：`kg-evidence-v1`（2026-12-22）。
- 修改 schema 时同步更新 `references/schema.md`、`SKILL.md` 与 `kg_tool.py` 的 `ALLOWED_RELATIONS/ALLOWED_TYPES`。
- 修改脚本后用 `python -m py_compile scripts/kg_tool.py` 与 `examples/demo_case.md` 的流程回归测试。