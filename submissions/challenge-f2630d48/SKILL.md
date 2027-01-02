---
name: g04-scientific-label-bilingual-layout
description: 科研绘图 G04 专用技能：按输入给定的准确文字、科学符号和中英对照，修正科研图稿中的错字/单位/上下标并完成中文、英文或中英双语排版；通过局部擦除-重排-渲染保留原图非目标图形与指示关系，输出修改后的真实图片、逐标签核对结果和符合 output_contract 的 result.json。适用于 /input/case.json 与 task.md 给出的文字替换、符号修正、长标签换行与双语标签布局任务；不自行翻译未给定术语，不改动图形数据、颜色、曲线和箭头关系。
---

# G04 科研绘图：文字修正与中英双语排版

本技能解决的是“只改指定标签文字，其他科研图形保持不变，并把中文/英文/双语文字排清楚”的任务。核心做法不是整图重绘，而是：读取输入契约 → 逐标签定位 → 只擦除标签框内的旧字 → 用可核验的真实字体把给定准确文字重排进框 → 逐像素验证非目标区域未被改动 → 按 output_contract 写全交付物。

## 0. 评测开始先做的五件事（必须按顺序）

1. 列出并读取输入：`ls -R /input`；完整读取 `/input/case.json`、`/input/task.md` 以及 `environment/resources.yaml`（若存在）。不要只看题面中文概括，也不要把任务提示词的语言当成输出图稿语言。
2. 提取六类事实并记录下来：
   - 源图路径与画布尺寸；
   - 待修改标签清单：原文字、目标文字/中英对照、标签框或位置说明、字体要求；
   - 目标语言版本：`zh` / `en` / `bilingual`（以 case.json 的字段和 task.md 的明确要求为准）；
   - 允许修改范围与保护区域（protected/locked regions，或“其余图形和关系保持原样”的默认约束）；
   - 输出文件要求：`output_contract` 的全部必填字段、文件名、格式；
   - case_id。
3. 先运行只读探查（不会改文件）：
   ```bash
   python /skills/weekly-skill/scripts/edit_labels.py --inspect /input
   ```
   若脚本路径不同，用实际挂载路径；本技能包内的相对路径是 `scripts/edit_labels.py`。
4. 判断是否已有足够结构化的标签框（bbox）：
   - `missing_bbox_count == 0`：直接进入第 1 节自动流程；
   - 有标签缺少 bbox：先运行 `python scripts/visual_grid.py <源图> /app/work/bbox_grid.png` 生成坐标网格图，读图后把每个标签的像素框写入 `/app/work/edits.json`，再带 `--edits` 运行。不要凭空猜坐标后直接交付。
5. 确认目标语言。注意几个高频陷阱：
   - 题面用中文提问，不代表图稿要改中文；case.json 写 `en` 就必须保持英文。
   - “中英对照表”只提供术语用词，不代表一定要输出双语；以 case 的 `output_language` / `language` / `version` 字段和 task.md 为准。
   - 只输出被要求的语言版本，不要额外生成未要求的版本。

## 1. 首选可复现流程（局部像素编辑）

### 1.1 自动运行

```bash
mkdir -p /app/output
python /skills/weekly-skill/scripts/edit_labels.py \
  --input /input --output /app/output
```

可选参数：

```bash
# 结构化 case 缺少 bbox 时，提供手工核对后的 edits.json
python scripts/edit_labels.py --input /input --output /app/output --edits /app/work/edits.json
# 仅当输入明确要求且自动识别不到时才手动指定语言
python scripts/edit_labels.py --input /input --output /app/output --language en
# 指定衬线/无衬线字体（默认 auto）
python scripts/edit_labels.py --input /input --output /app/output --font-family serif
```

脚本会真实生成：
- 主输出图：优先使用 output_contract/case 明确指定的文件名；否则 `edited_figure.png`；
- `label_check.json`：逐标签核对结果与布局/像素保护审计；
- `label_check.csv`：标签核对表；
- `report.md`：修改报告；
- `edit_plan.json`：每个标签的原始框、实际用框、字体、行数和改动记录；
- `result.json`：含 case_id、status、output_image、language、labels、label_check、changes、files、report/text 以及 output_contract 的全部必填字段。

### 1.2 edits.json 的推荐格式

当 case.json 的字段名不是常见名称，或只有文字说明没有像素框时，自己写一个 `/app/work/edits.json`。支持以下两种形态：

```json
{
  "edits": [
    {
      "id": "label-1",
      "old_text": "Temprature (C)",
      "new_text": "Temperature (°C)",
      "bbox": [x0, y0, x1, y1],
      "font_family": "sans",
      "align": "center"
    },
    {
      "id": "label-2",
      "old_text": "CO2 uptake",
      "zh": "CO₂ 吸附量",
      "en": "CO₂ uptake",
      "bbox": [x0, y0, x1, y1]
    }
  ]
}
```

说明：
- `bbox` 是原图像素坐标 `[x0, y0, x1, y1]`；也接受 `[x, y, width, height]` 形式的字典或 0–1 归一化坐标（加 `"normalized": true` 或在 case 中已有 normalized 标记）。
- 同一标签有中英两份文字时可写 `zh` + `en`（或 `chinese` + `english`、`translation_zh` + `translation_en`），脚本会按目标语言组合成双语两行。
- 已有字段 `new_text` / `correct_text` 时按原样精确渲染；不要自己改写大小写、单位或符号。
- 若同一文字出现在多处，分别列多个 edit，各自给 bbox。

## 2. 文字与科学符号正确性规则（最高优先级）

1. **逐字使用输入给定的替换文字**。原文是 `new_text`、`correct_text`、`replacement` 还是 `zh`/`en`，最终输出必须与给定值逐字符一致，不擅自增删限定语、不缩写、不改单位大小写、不改百分比/温度符号。
2. **科学符号排版**：
   - 优先直接渲染输入提供的 Unicode 符号：`CO₂`、`m²`、`μm`、`µg`、`°C`、`2θ`、`α`、`β`、`≈`、`±`、`→` 等；
   - 若原文字使用 LaTeX/HTML 标记（`CO$_{2}$`、`m^2`、`H<sub>2</sub>O`、`cm<sup>−2</sup>`），脚本会解析为真正的下标/上标绘制；不要用普通字符 `_2` 直接画在图上；
   - 不要为了凑宽度把 `μ` 改成 `u`、把 `°C` 改成 `C`、把 `CO₂` 改成 `CO2` 或删掉单位；
   - 若输入的中英对照里英文与中文顺序有指定（如 `order: en_zh`、`zh_first`），按指定顺序排两行；无指定时默认中文在上、英文在下（`zh\nen`）。
3. **语言版本严格一致**：`en` 只画英文；`zh` 只画中文；`bilingual` 必须同时有中文和英文，且不能漏任一行。若输入只给了一种语言而要求双语，使用 case 中另一语言的对照；若两语言都缺，记录缺口而不是编造翻译。
4. **保留原有图形逻辑**：除标签框内文字之外，不重画曲线、坐标轴、图例符号、箭头、节点、颜色或指示关系。不得因为文字变长就移动整幅图或删除其他标签。

## 3. 排版与避免遮挡规则

1. **先算排版再绘制**。脚本按以下顺序自动决策：
   - 在标签框内从可用最大字号向下试排直至最小 8 px；
   - 多行换行优先在空格、`/`、连字符与 CJK 字符边界发生，不截断单词；
   - 若在框内会缩到明显失衡的小字号，则在保护区域之外寻找邻近空白扩张标签框；
   - 扩张候选按“覆盖到非背景图形像素的比例”评分，优先向上/下/侧边空白方向扩张，避开附近曲线、坐标轴、箭头和其他标签；
   - 最终仍放不下时记录 `needs_review`，不要谎报通过。
2. **框内擦除**：
   - 均匀背景用局部中位数色填充；
   - 渐变/非均匀背景按左右边界逐行插值，避免出现突兀白块；
   - 文字颜色从原标签的墨色像素估计，保持与原图配色一致；不要无故把黑字改成蓝字。
3. **保护区域**：若 case 提供 `protected_regions` / `keep_regions` / `do_not_change`，它们会作为不可覆盖区域参与扩张与重叠检查。没有显式列表时，也必须保证其他标签、坐标轴、曲线和箭头不被新文字覆盖。
4. **指示关系**：标签带引线/箭头指向对象时，新文字的中心应保持在原标签位置附近；扩张时优先沿远离箭头尖端的空白方向，不移动箭头端点。若 bbox 穿过一条线或边框，把 bbox 收紧到文字本身（宁可分多次局部擦除，也不要把线擦掉）。
5. **检查结果**：必须查看 `label_check.json`：
   - `all_labels_verified == true`；
   - 每个 `checks[i].fits_box == true` 且 `exact_text_match == true`；
   - `layout_checks.outside_planned_changed_pixels == 0`；
   - `layout_checks.overlaps == []`；
   - 若出现 `needs_review`，优先调整 edits.json 的 bbox/换行拆分，再次运行；不要直接把带警告的结果当最终通过。

## 4. 调用生图/图像编辑模型的标准流程（平台模型路线与局部修补）

平台会让 AI 按本 Skill 调用生图模型。若 harness 提供 image edit / image generation / inpaint 工具，按下面流程调用，并始终用本包的局部脚本兜底与验收：

1. **先完成第 0–1 节的结构化核对**：拿到每个标签的精确替换文字（含中文/英文/上下标/单位）与像素框 bbox，不要直接对整图丢一句“帮我改文字”。
2. **生成精确提示词**（一条标签一次或同框多标签一次，不要一次改全图所有无关内容）：
   - 任务：`Edit only the text label inside the target region of this scientific figure.`
   - 必须替换为的准确文字（逐字符写进引号）：`Replace the old text "Temprature (C)" with exactly "Temperature (°C)"`；双语则写明两行顺序 `line 1: 温度 / line 2: Temperature (°C)`，要求保留 `°`、`₂`、上下标、单位大小写与全部限定语，不翻译不改写。
   - 排版要求：居中、自动换行、字号尽量与周围标签协调、不要遮挡曲线/坐标轴/箭头/其他标签。
   - 硬性保护：`Keep every pixel outside the label region unchanged: keep axes, curves, arrows, legends, background, colors and all other labels identical. Do not redraw or restyle the whole figure.`
3. **调用图像编辑工具**：优先传原图（或前一步局部修补图）+ 目标 bbox 裁片 + 上述提示词；若工具支持 mask，只把目标框设为可编辑区；输出保存到 `/app/work/model_edit_<id>.png`。若一次生成整图，不要直接拿它当最终图。
4. **局部回贴 + 严格保护**：用本包脚本只取目标框区域覆盖回原图（框外逐像素强制保持原样）：

```bash
python /skills/weekly-skill/scripts/composite_region.py \
  --base /input/figure.png --edited /app/work/model_edit_label1.png \
  --out /app/work/label1_fixed.png --bbox 300 520 560 575 --feather 2 \
  --protect "80,600,1500,900" --audit /app/work/label1_fixed.audit.json
```

   检查返回的 `passed=true`、`outside_bbox_changed_pixels=0`、`protected_changed_pixels=0`。多标签时以 `label1_fixed.png` 为新的 base 继续处理下一个标签，最后把结果保存为 `/app/output/` 下的主输出图。
5. **逐字验收模型结果**：核对中文/英文/符号逐字正确（尤其是 `°C`、`CO₂`、`μ`、上下标、不能出现乱码或错字）、双语两行齐全、文字未溢出标签框、未遮挡图形。模型若写错字/漏字/改错单位/压住曲线：最多调整提示词重试一次；仍不合格则**弃用该模型图**，直接用第 1 节 `edit_labels.py` 的局部擦除重绘结果。
6. **如实记录**：`report.md` 里写明是否调用了生图模型、调用了哪个标签、是否通过验收；未调用或调用失败改用规则脚本时如实说明。若没有生图工具可用，不要卡住：直接用 `edit_labels.py` 的局部擦除重绘，或对复杂纹理背景用邻域背景克隆再渲染文字，并在报告中说明限制。

只有以下情况值得优先用生图模型局部修补：标签位于照片、显微镜纹理、复杂渐变或手写/艺术字上，纯背景填充会留下明显色块；旧字无法用规则 bbox 完整覆盖或字体差异明显。白底/浅色底、规整印刷体科研图优先用 `edit_labels.py`，因为可保证非目标图形逐像素不变且文字零差错。

## 5. output_contract 与交付物收尾清单

交付前逐项确认：

- [ ] `/app/output/result.json` 存在且为合法 JSON；包含 `case_id`（值等于输入 case_id）；
- [ ] result.json 包含 `output_contract` 要求的全部字段；若字段名特殊，按语义手工补齐（图片路径、label_check、language、report 等）；
- [ ] 主输出图真实存在、可打开、尺寸与原图一致、不是 0 字节；
- [ ] 图中所有目标标签已替换为输入给定文字，没有残留旧错字；
- [ ] 语言版本符合 case 要求（特别检查 `en` / `zh` / `bilingual`）；
- [ ] 非目标图形/文字/箭头/颜色未改变（`outside_planned_changed_pixels == 0`，或人工复核 diff 仅限目标框）；
- [ ] `label_check.json` 中每个标签 `fits_box=true`、`exact_text_match=true`；
- [ ] `report.md` 如实写明实际改动、验证结果和限制；不写未做过的 OCR 检查或基准分数；
- [ ] 不把中间调试文件或二进制大文件写入技能包；运行产物放 `/app/output` 即可。

## 6. 常见故障处理

- **No input image found**：检查 `/input` 全部文件；case.json 的图片字段可能叫 `figure`、`source`、`file` 或嵌套在 `input.files[0]`。把实际路径补进 `edits.json` 旁的自定义流程，或给 `edit_labels.py` 传入含 `input_image` 的简化 case。
- **Label 缺少 bbox / OCR 不可用**：运行 `scripts/visual_grid.py` 看坐标网格，读图定位文字区域后写 `edits.json`。框要略大于文字，但不要把坐标轴线/箭头框进去。
- **`No TrueType/OpenType font found`**：Linux 环境尝试 `apt-get update && apt-get install -y fonts-noto-cjk`（无网络时寻找 `/usr/share/fonts` 已有 CJK 字体并通过 `FIGURE_FONT` 指定）；无法安装时在报告写明缺口，切勿用默认位图字体画中文。
- **中文显示为方框**：说明用了不含 CJK 字形的字体；脚本会优先选择 Noto Sans CJK/思源黑体/文泉驿/微软雅黑，必要时把 `font_path` 指向已有中文字体。交付前打开输出图确认无方框。
- **文字仍溢出**：缩小 bbox 周围保护区域限制、把长标签手动拆成两行写进 `new_text`（保留全部词），或略微扩张空白处 bbox；不得删词。
- **改到了旧字以外**：重新收紧 bbox 到文字墨迹范围；检查框是否压在曲线上；对旧字背景只在文字像素内做局部修补，不整块擦除。

## 7. 可直接复用的最小示例

输入 case.json：

```json
{
  "case_id": "G04-demo",
  "input_image": "figure.png",
  "output_language": "bilingual",
  "labels": [
    {"id": "x", "old_text": "Temprature (C)", "zh": "温度", "en": "Temperature (°C)", "bbox": [300, 520, 560, 575]},
    {"id": "y", "old_text": "CO2 uptake", "zh": "CO₂ 吸附量", "en": "CO₂ uptake", "bbox": [105, 140, 330, 190]}
  ],
  "output_contract": {"required": ["edited_image", "label_check", "language", "report"]}
}
```

运行：

```bash
python scripts/edit_labels.py --input /input --output /app/output
```

结束后读取 `/app/output/result.json`，确认 `overall_pass` 为 true 且 `all_labels_verified` 为 true；若为 false，读取 `label_check.json` 的 `notes` 调整 bbox 后重跑。
