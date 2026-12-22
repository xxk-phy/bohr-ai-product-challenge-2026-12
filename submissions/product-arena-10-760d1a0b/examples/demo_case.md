# 合成示例（仅示意，不是正式案例答案）

## 输入目录

```
input/
  case.json
  task.md
  corpus-manifest.json
  primary-material.json     # S1: 含 GraphProbe(缩略 GP) 与 TCGA-LUAD
  secondary-material.json   # S2: 含 Gradient Projection(缩略 GP) 与 Recon3D
  materials/
```

## 运行命令

```bash
python scripts/kg_tool.py index --input input --out work
python scripts/kg_tool.py build --index work/paragraph_index.json --out work/graph_seed.json
python scripts/kg_tool.py validate --graph work/graph_seed.json --index work/paragraph_index.json --out work/validation.json
python scripts/kg_tool.py result --case input/case.json --graph work/graph_seed.json --out output --validation work/validation.json
```

## 合成输出摘要

- `sources`: 2（S1、S2 分别来自两个独立文件）
- `nodes`: 9（如 GraphProbe[Method, S1]、PathNet[Method, S1]、TCGA-LUAD[Dataset, S1]、Gradient Projection[Method, S2]、Flux Balance Analysis[Method, S2]）
- `edges`: 5（`GraphProbe --outperforms--> PathNet`、`GraphProbe --is_a--> graph-based ranking method`、`Gradient Projection --outperforms--> Flux Balance Analysis` 等）
- `aliases`: 4（同篇来源内 GraphProbe/GP 等）
- `conflicts`: 1（GP 在两篇来源中分别指 GraphProbe 与 Gradient Projection，保持独立）
- `queries`: 3（均带 `executed:true`、答案、证据与边界说明）
- `validation`: `pass:true, errors:0, warnings:0`（可用 `python scripts/selftest.py` 重新验证）

## 正式案例检查要点

1. 先读 `task.md` 与 `corpus-manifest.json`，确认两篇材料的实际字段名、`source_id`、JATS paragraph ID。
2. 运行 `index` 后核对 source 数量与段落数量；若第二篇被误当根元数据，停止并修正输入映射。
3. `build` 后逐段核对专名、缩写、关系方向、条件与证据强度；不要直接提交草稿。
4. 确认 `queries.json` 至少 3 个真实执行过的查询；每条答案都能通过 evidence 回查。
5. 运行 `validate` 必须 `pass:true`；最后用 `result` 生成 `result.json`、`queries.json`、`evidence.jsonl`、`report.md`。