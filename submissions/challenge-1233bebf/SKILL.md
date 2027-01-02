---
name: g02-relation-graph-arrow-layout
description: 核对关系图的节点与正确关系清单，修正错误箭头方向与连接对象，并按横版/竖版/网格/环形等目标版面重排节点与连线，完整保留全部节点、标签和关系，输出可直接使用的关系图、修改说明与符合 output_contract 的 result.json。
---

# G02 关系图的箭头校正与版面重排

## 任务目标

输入会给出：已有关系图图片、节点与关系清单、正确的箭头方向与含义、目标版面要求（如横版改竖版、左右改上下、分层/网格/环形）以及输出契约。你要做到：

1. **关系以输入清单为唯一真值**：按正确关系清单重绘所有连线与箭头，箭头从 source 指向 target（双向关系两端都有箭头）；不自行判断生物学机制，不新增、不删减任何正确关系。
2. **节点、标签、关系完整**：所有节点及其文字标签逐字保留，不翻译、不改写、不缩写；每条关系的起点、终点、方向、关系标签完整呈现；不靠删除内容腾空间。
3. **版面满足目标要求**：横版/竖版/方形方向、流方向（LR/RL/TB/BT）、布局样式与画布比例按输入执行；节点不重叠、文字不溢出、连线不穿过无关节点、标签不压住节点。
4. **交付真实可用图稿**：输出真实图片文件，以及修改说明和满足 `output_contract` 的 `result.json`。

## 输入通常长什么样

`/input/case.json` 可能包含：

- `nodes`：列表或字典，每项有 `id`、`label`/`name`/`text`，可选 `shape`、`group`、`fill`；
- `relations` / `edges` / `correct_relations`：`{from, to, label}` 或 `"A -> B: 激活"`、`"A <-> B: 反馈"` 等写法；
- `observed_relations` / `existing_arrows` / `wrong_arrows`：原图中画错或画反的箭头及说明；
- `target_layout` / `layout` / `target_orientation`：如 `"竖版"`、`"portrait"`、`"TB"`、`"landscape 16:9"`、`{"orientation":"portrait","style":"layered"}`；
- `output_contract`：要求的结果字段；
- 原关系图图片（可能有错误箭头、旧版面）及 `task.md`。

字段名可能有变体；先运行探查命令确认真实结构。

## 执行流程（必须按顺序）

### 第 1 步：只读探查案例

```bash
python /skills/weekly-skill/scripts/build_graph.py --inspect /input
```

确认输出中的：

- `nodes` 是否全部识别（id 与 label 是否与输入一致）；
- `relations` 是否条数、方向、标签完整，是否出现 `auto_created_nodes`（若出现说明关系里引用了清单之外的节点名，需核对是否同一节点的别名，不得随意增删节点）；
- `observed_edges`、`error_specs_count` 是否抓到错误箭头信息；
- `layout` 的 `orientation`（landscape/portrait/square）、`direction`（LR/RL/TB/BT）、`style`（layered/grid/circular）与 `width`/`height` 是否符合目标版面；
- `output_contract_fields` 要求哪些字段。

若自动解析结果不全（比如字段名特殊、布局要求只写在 `task.md` 里），读 `/input/case.json` 与 `/input/task.md`，在 `/app/work/graph.json` 写显式规范，再对 `/app/work` 运行主程序：

```json
{
  "case_id": "case-xxx",
  "title": "图标题（仅当输入给出时填写）",
  "nodes": [
    {"id": "N1", "label": "上游信号", "group": "输入"},
    {"id": "N2", "label": "受体激活", "group": "输入"},
    {"id": "N3", "label": "中间激酶", "group": "处理"}
  ],
  "relations": [
    {"from": "N1", "to": "N2", "label": "激活"},
    {"from": "N2", "to": "N3", "label": "促进"},
    {"from": "N2", "to": "N4", "label": "双向调控", "direction": "both"}
  ],
  "observed_relations": [
    {"from": "N2", "to": "N1", "label": "激活"}
  ],
  "target_layout": {"orientation": "portrait", "direction": "TB", "style": "layered", "aspect_ratio": "3:4"},
  "output_contract": {"required": ["modified_image", "change_notes"]}
}
```

`target_layout` 也可以直接写字符串，如 `"竖版 自上而下 分层布局 3:4"`、`"横版 left-to-right 16:9"`、`"grid 网格 横版"`、`"竖版 环形布局"`。`direction` 可取 `both`/`<->`/`双向` 表示双向箭头。

### 第 2 步：结构化重排并生成准确关系图（主路线）

```bash
python /skills/weekly-skill/scripts/build_graph.py --input /input --output /app/output
```

程序会按以下规则生成高分辨率抗锯齿图：

- **分层布局**：把反馈边当作回边（不因环把整张图压成一层），按主流方向分层；层内用重心法减少交叉；LR/RL 自左/右分列，TB/BT 自上/下分行；
- **目标版面**：竖版默认 TB（1100×1500 左右），横版默认 LR（1600×980 左右），方形/显式宽高/比例按输入换算；自动缩放字号与节点尺寸直到全部适配，不删减内容；
- **节点**：圆角矩形默认，也支持 `diamond`、`circle`、`pill`、`hexagon`；按 `group` 用稳定配色并自动生成底部图例；文字精确居中、自动换行；尺寸按文字测量；
- **连线与箭头**：相邻节点直线连接，起点/终点精确裁剪到节点边框，箭头三角形尖端落在目标节点边界；长边、回边、同层边自动绕顶部/底部（竖版绕左/右）留白通道，避免从节点背后穿过；互相相反的一对关系画成两条相反弧线；双向关系两端都有箭头；网格/环形布局使用障碍规避 A* 正交路由；
- **输出**：`corrected_relation_graph.png`（及契约指定文件名）、`before_after.png`（有原图时）、`change_notes.md`、`change_notes.json`、`graph_spec.json`、`audit.json`、`image_edit_prompt.md`、`manifest.json`、`result.json`。

### 第 3 步：按需调用生图/图像编辑模型（风格增强或非结构化补充）

平台测试允许 AI 调用生图模型。若 harness 提供图像编辑/生图工具，且你需要保留原图视觉风格或题目明确要求模型改图，可执行：

1. 读取程序刚生成的 `/app/output/image_edit_prompt.md`（已包含目标版面、逐节点精确文字、逐条箭头方向、硬性约束），把它作为编辑指令；
2. 调用可用的图像编辑/生图工具，传入原关系图（若有）与上述提示词，要求“只修正连线/箭头并重排版面，完整保留所有节点与精确文字”，把结果存到 `/app/work/model_diagram.png`；
3. **必须逐项验收模型输出**：文字是否逐字正确（尤其是中文、上下标、英文缩写）、节点数是否齐全、每条箭头方向与端点是否与 `graph_spec.json` 一致、目标版面方向是否正确、有无乱码/多余节点/漏箭头/重叠。生成模型容易改错中文文字或画反箭头，**任何一项不通过就不得用模型图覆盖程序化结果**；
4. 若模型输出完全通过核对，可将其作为 `modified_image` 并同步更新 `result.json` 与 `manifest.json`，在 `change_notes.md` 简述“采用生图模型重绘并通过逐项核对”；否则保留 `build_graph.py` 生成的结构化精确图作为最终交付（它同样真实生成图片且箭头/标签/布局可审计），并在说明中如实记录模型尝试未采用的原因。

没有生图工具时直接使用第 2 步结果，不虚构模型调用。

### 第 4 步：核对修改说明与结果文件

打开 `/app/output/change_notes.md`、`change_notes.json`、`result.json`、`audit.json`，确认：

- `audit.json` 中 `passed` 为 `true`；重点字段：
  - `all_nodes_present`、`all_relations_present`、`all_node_labels_exact` 为 `true`；
  - `node_overlaps == 0`、`edge_node_occlusions == 0`、`edge_label_overlaps_nodes == 0`、`all_node_text_fits` 为 `true`；
  - `arrow_directions_match_input` 为 `true`，`bidirectional_edges_rendered_with_two_heads` 等于双向关系数；
  - `layout_orientation_matches_target` 为 `true`，`layout_style`/`flow_direction` 符合要求；
- `change_notes.md` 已列出每条错误箭头的类型与修正（反向 / 连错对象 / 起点错 / 多余错误连线 / 补全确认），以及版面调整和完整节点/关系清单；
- `result.json` 含 `case_id`、`modified_image`、`change_notes` 及 `output_contract` 要求的全部字段，且指向的文件真实存在、图片可打开；
- 若你手工修改过节点坐标或最终图，重新核对图片尺寸与方向，确保不是旧版残留。

若审计有 `false`：
- `node_overlaps > 0` 或 `all_node_text_fits=false`：通常是节点文字太长或节点过多；脚本已自动缩字号/扩画布，仍失败时检查是否有异常超长标签（保留原文字，不要删字）；必要时手工调大画布（保持目标方向）或改用 `style: "grid"`；
- `edge_node_occlusions > 0`：检查是否有过长标签/异常布局；可调整样式为分层或让 `build_graph.py` 重跑（A* 会兜底绕开）；
- `all_relations_present=false`：检查 `relations` 里是否有重复或自环被漏识，读 `graph_spec.json` 对照原清单补全后重跑。

## 质量与科学内容规则

- **科学关系零改动**：正确关系完全由输入给定；不自行“纠正”输入的正确关系，不增加推测性的新箭头，不删除任何节点或关系，不翻译关系标签；箭头含义标签（如“激活”“抑制”“促进”“负反馈”）必须逐字显示在对应边旁。
- **箭头必须连对且方向正确**：每条单向边一个箭头且指向 `to`，双向边两端各一个箭头，反向一对关系分别成弧避免重叠。
- **版面优先可读**：不重叠节点、不压字、连线不穿无关节点、标题/图例不遮挡节点；横竖版切换后保持清晰间距。
- **不伪造**：未调用生图模型就不写已调用；未通过的审计不写通过；不编造原始图里不存在的节点或关系。

## 故障处理

| 现象 | 处理 |
|---|---|
| `--inspect` 中 `nodes` 为空 | 读 `case.json`/`task.md` 看实际字段名，按上面显式 schema 写 `/app/work/graph.json` 后对该目录运行 |
| 关系里出现 `auto_created_nodes` | 关系端点用了别名或错别字；核对节点表，把关系里的名字改成节点表中的 `id` 或精确 `label`，或在 `nodes` 中补上真正缺失的节点（仅当输入确实给了该节点） |
| 自动布局样式不对 | 在 `graph.json` 的 `target_layout` 明确写 `orientation`、`direction`、`style`、`aspect_ratio`；横版用 `landscape`+`LR`，竖版用 `portrait`+`TB` |
| 节点过多或标签太长 | 保留全部文字，允许脚本缩字号/换行/扩大同方向画布；不要删除节点或截断文字 |
| 双向箭头没画成双箭头 | 确认关系写法为 `"direction": "both"` 或字符串 `A <-> B`；脚本按 `bidirectional` 画两端箭头 |
| 中文字体缺失/方块 | 确保系统有 Noto Sans CJK / 文泉驿 / 微软雅黑之一；脚本会自动搜索系统与 matplotlib 字体 |
| 生图模型输出文字乱码 | 弃用该模型图，保留结构化渲染图 `corrected_relation_graph.png` 作为最终交付 |
| 输出契约有特殊字段名 | `result.json` 的 `contract_fields` 已按语义映射（image/notes/layout/nodes/relations/checks）；仍缺时手工写入 `result.json` 并再次核对文件存在 |
