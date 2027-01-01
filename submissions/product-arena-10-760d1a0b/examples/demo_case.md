# 合成最小示例（仅示意，不是正式案例答案）

本目录包含可直接运行的最小输入与示意输出，均明确标注为示例，不冒充平台固定案例或正式评测结果：

- `examples/minimal_input/`：合成两篇材料（S1/S2）、`case.json`、`corpus-manifest.json`。
- `examples/example_only_result.json`：上述输入由本 Skill v34 工具链实际跑出的示意 `result.json`（含 `example_only: true` 与 `notice`）。

## 运行命令

```bash
# v34 一键运行（推荐）
python scripts/kg_tool.py run --input examples/minimal_input --out output --work work

# 等价分步运行
python scripts/kg_tool.py index --input examples/minimal_input --out work
python scripts/kg_tool.py build --index work/paragraph_index.json --out work/graph.json
python scripts/kg_tool.py autoquery --graph work/graph.json --out work/queries.json
python scripts/kg_tool.py validate --graph work/graph.json --index work/paragraph_index.json --queries work/queries.json --out output/validation.json
python scripts/kg_tool.py result --case examples/minimal_input/case.json --graph work/graph.json --queries work/queries.json --validation output/validation.json --out output
```

## 合成输出摘要

- `sources`: 2（S1、S2 分别来自两个独立文件，DOI/标题/作者不混用）
- `nodes`: 9（如 GraphProbe[Method, S1]、PathNet[Method, S1]、TCGA-LUAD[Dataset, S1]、Gradient Projection[Method, S2]、Flux Balance Analysis[Method, S2]）
- `edges`: 7（`GraphProbe --outperforms--> PathNet`、`GraphProbe --is_a--> graph-based ranking method`、`Gradient Projection --outperforms--> Flux Balance Analysis`、`Gradient Projection --evaluated_on--> Recon3D` 等），每条含方向、`claim_origin`、条件线索、证据强度与独立来源短引
- `aliases`: 3（同篇来源内 GraphProbe/GP 等；缩写不跨篇自动合并）
- `conflicts`: 1（GP 在两篇来源中分别指 GraphProbe 与 Gradient Projection，保持独立，不自动合并）
- `queries`: 4（`autoquery` 从最终图谱重算 Q1 实体关系 / Q2 跨篇对齐候选 / Q3 冲突缺口 / Q4 来源覆盖审计，均带 `executed:true`、答案、证据与边界说明）
- `quality_audit`: 逐来源节点/边/证据统计、类型分布、证据绑定与短引完全匹配检查（`result.json` 中查看）
- `validation`: `pass:true, errors:0, warnings:0`（可用 `python scripts/selftest.py` 重新验证）

## 正式案例检查要点

1. 先读 `/input/task.md` 与 `/input/corpus-manifest.json`，确认两篇材料的实际字段名、`source_id`、JATS paragraph ID。
2. 运行 `run` 或 `index` 后核对 source 数量与段落数量；若第二篇被误当根元数据，停止并修正输入映射。JSON 包装内嵌 JATS XML 也会保留 `<p id>`，独立 `.xml/.nxml` 文件也已支持。
3. `build` 后逐段核对专名、缩写、关系方向、条件、证据强度与 `claim_origin`；自动草稿不要直接提交，发现的泛词节点/误连边应删除或修正。
4. 手动修改 `graph.json` 后先运行 `autoquery` 重算查询，再运行 `validate` 必须 `pass:true`；最后用 `result` 生成 `result.json`、`queries.json`、`evidence.jsonl`、`report.md`。
5. 确认 `result.json` 中包含 `validation`、`quality_audit`、`output_contract` 字段和全部不确定性说明。
