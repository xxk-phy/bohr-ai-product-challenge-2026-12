---
name: g03-local-edit-version-protection
description: 对科研图稿执行可追溯的局部对象修改（颜色、材质、形状或替换素材），严格基于指定底图版本逐轮保存新版本，保护未指定区域与此前已确认修改，并输出修改后图、前后对照、修改记录与符合 output_contract 的 result.json。
---

# G03 局部修改与连续版本保护

## 任务目标

根据 `/input` 中的原图、底图版本、目标对象说明、修改要求、受保护区域与输出契约，逐轮只修改目标对象（改颜色 / 材质 / 形状 / 替换素材），并做到：

1. **底图版本正确**：每轮读取题目指定的底图版本（例如已确认的 `v1`），不能误用原始图或旧版本；如果未指定，则第一轮用原始图、后续轮次用上一轮输出。
2. **只改目标对象**：目标框/目标蒙版以外的像素与原底图逐像素一致；受保护区域逐像素一致。
3. **保留此前确认修改**：链式修改时，前几轮已改好的区域在后续轮次中保持不变；每一轮输出另存为新文件，不覆盖任何旧版本。
4. **真实出图**：输出真实修改后的图片，不得只写文字描述或伪造结果。
5. **按契约交付**：生成 `result.json`，字段与 `output_contract` 对齐，同时保留通用字段 `modified_image`、`comparison_image`、`change_record`、`change_log`、`version_history`、`checks`。

## 输入通常长什么样

`/input` 下可能有：

- `case.json`（或 `input.json`）：`case_id`、`versions`/`images`、`rounds`/`operations`/`modifications`/`steps`、`target`/`bbox`、`instruction`/`change`、`protected_regions`、`output_contract`。
- 多张版本图，例如 `figure_v0.png`（原始）、`figure_v1.png`（已确认版本）；也可能只有一个 `input.png` 加多轮文字指令。
- 替换素材图或 mask 图（文件名可能含 `replacement` / `texture` / `mask`）。
- 某些字段名是变体（如 `base_version` / `base_image` / `from_version`）；先运行探查命令确认真实结构。

## 执行流程（必须按顺序）

### 第 1 步：只读探查输入

```bash
python /skills/weekly-skill/scripts/local_edit.py --inspect /input
```

查看返回的 `images_found`、`version_aliases`、`original_image`、`rounds_found` 和 `output_contract_fields`。如果自动探查没识别出预期轮次或目标框，用 `Read`/`ls` 直接查看 `/input/case.json` 和 `task.md`，并准备写手工 `edits.json`（见下文）。

### 第 2 步：写清每轮计划（必要时手工兜底）

自动模式会从 `case.json` 里提取 `rounds`/`operations`、`base_version`、`output_version`、`bbox`、`change.type` 等。若案例字段特殊或没有 bbox，自己在 `/app/work/edits.json` 写显式计划（每项一轮）：

```json
{
  "rounds": [
    {
      "id": "r1", "base": "v1", "output": "v2",
      "op": "recolor", "bbox": [510, 120, 710, 320],
      "old_color": "#2f6fd0", "new_color": "#2ca02c",
      "protect": [[330, 360, 800, 460]]
    },
    {
      "id": "r2", "base": "v2", "output": "v3",
      "op": "material", "bbox": [80, 120, 280, 260],
      "material": "metallic", "base_color": "#2ca02c",
      "protect": [[330, 360, 800, 460]]
    }
  ]
}
```

- `base` / `output`：版本别名（`v0`/`v1`/`v2`、输入文件名或上一轮自定输出名）。**必须逐轮确认 `base` 指向的图确实是题目要求的底图。** 若输入目录同时有旧版（如 `v0_original.png`）和已确认版（如 `v1_confirmed.png`），第二轮应从 `v2`（第一轮输出）或题目指定的 `v1` 继续，绝不能回退到 `v0`。
- `bbox`：目标对象的像素坐标 `[x0,y0,x1,y1]`；也支持归一化 `[0..1]`；若给出 `mask_path` 则用蒙版，若给出 `polygon` 则用多边形。
- `op`：`recolor`（换色）、`material`（材质）、`shape`（形状）、`replace`（替换素材）。
- 颜色支持 `#RRGGBB`、`rgb(...)`、英文/中文常见色名（`red/红/蓝色/橙色...`）。
- `shape` 可取 `circle` / `ellipse` / `rectangle` / `rounded_rect` / `triangle` / `diamond` / `hexagon` / `star`。
- `material` 可取 `metallic` / `glossy` / `matte` / `frosted` / `glass` / `wood` / `gradient`；若有替换纹理素材，加 `"replacement_asset": "/input/..."`。
- `protect`：受保护区域列表，每项为 `[x0,y0,x1,y1]` 或 `{"bbox":[...]}`。题目中 `protected_regions` / `keep_unchanged` / `do_not_modify` 的区域必须全部列入。

没有 bbox 时，先根据目标描述里的位置/颜色（如“左侧蓝色矩形”）生成坐标网格图或读图量取像素框，不要凭空猜；也可让 `local_edit.py` 的自动颜色连通域猜测兜底，但自动猜测后要读 `change_log.json` 的 `target.bbox` 确认。

### 第 3 步：执行局部修改（默认程序化精确编辑）

```bash
python /skills/weekly-skill/scripts/local_edit.py --input /input --output /app/output
```

或手工计划：

```bash
python /skills/weekly-skill/scripts/local_edit.py --input /input --output /app/output --edits /app/work/edits.json
```

程序会：

1. 解析并校验每轮底图版本（记录 `base_sha256`、底图别名来源）；
2. 用局部对象蒙版，仅对目标框/蒙版内对象换色（保留原明暗、抗锯齿边缘、框内黑色文字与白色镂空）；
3. 材质模式提供金属高光、玻璃半透明、哑光颗粒、渐变/纹理和替换纹理贴图等确定性近似；
4. 形状模式先还原目标框背景，再绘制带描边与抗锯齿的新形状；替换素材模式把素材按目标区域贴入；
5. 强制将保护区域与目标区域外像素恢复为底图像素，保证逐像素零改动；
6. 每轮生成 `output/versions/<version>.png`、`comparison_<round>.png`，最终另存 `final_edited.png`、`before_after.png`、`changed_pixels_overlay.png`、`change_log.json/.md/.csv`、`manifest.json`、`result.json`。

**不要整图重新生成**：整图重绘会破坏文字、坐标轴、误差线和受保护对象，是这道题最常见的失败原因。

### 第 4 步：调用生图/图像编辑模型完成局部修改（平台模型路线与质量增强）

平台会让 AI 按本 Skill 调用生图模型。当 harness 提供图像编辑/生图工具时，对材质真实感、照片纹理或复杂素材替换，可按以下标准流程调用；程序化 `local_edit.py` 同时作为结构基准与回退：

1. **明确本轮底图**：确认本轮指定的底图文件（如 `versions/v1.png`，即已确认版本；不要把原图或旧版本传给模型）。同时记下目标 bbox、保护区域 bbox 和本轮要保留的此前已确认修改区域。
2. **生成局部修改提示词**（每次只改本轮一个目标对象）：
   - 底图说明：`Use the provided base figure image. This is version <vX>; preserve all previously confirmed edits in it.`
   - 局部修改：只改 bbox 内目标对象；写清修改动作与准确参数，例如 `Change only the right red circle inside [515,125,705,315] into an orange (#f08c1e) rounded rectangle; keep its position and size approximately unchanged.` 或 `Change only the left green rectangle inside [74,114,286,266] to a metallic/silver material with a soft specular highlight, keeping its shape and label.`
   - 受保护内容：`Do not change any pixel outside the target region; keep protected regions [x0,y0,x1,y1] identical, keep axes/arrows/text/background/other objects exactly unchanged, keep resolution and framing identical.`
3. **调用图像编辑/生成工具**：传入底图（及必要时目标裁片）与上述提示词，输出整图保存为 `/app/work/model_round<k>.png`。不要用模型输出覆盖输入图或旧版本。
4. **只取目标区域回贴并强制保护**：

```bash
python /skills/weekly-skill/scripts/composite_local_edit.py \
  --base /app/output/versions/v1.png --edited /app/work/model_round1.png \
  --out /app/work/model_v2.png --bbox 510 120 710 320 \
  --protect "330,360,800,460" --audit /app/work/model_v2.audit.json
```

   `--edited` 若是整图会先缩放到底图尺寸；若本身是目标框大小的局部裁片会自动贴入 bbox。检查 `passed=true`、`outside_target_changed_pixels=0`、`protected_changed_pixels=0` 后，才可把 `model_v2.png` 作为本轮的 `base` 继续下一轮或作为最终候选图。
5. **逐项验收**：目标对象的颜色/材质/形状/素材是否符合指令；受保护区域与框外是否逐像素不变；此前已确认修改是否保留；是否出现新文字、额外装饰、整体风格漂移或分辨率变化。模型结果若不合格，调整提示词最多重试一次；仍不合格或没有生图工具时，直接使用 `local_edit.py` 的确定性局部结果并如实记录。
6. **版本衔接**：如果用模型结果作为某轮输出，下一轮的指定底图应是该模型结果的局部回贴版（而不是未回贴的整图或原图）；在 `change_log.json` 中记录该轮输出路径与 SHA-256，确保版本链可追溯。

### 第 5 步：核对交付与结果文件

`local_edit.py` 结束后读取 `/app/output/result.json` 和 `/app/output/change_log.json`，确认：

- `checks.all_rounds_applied`、`checks.all_rounds_changed_pixels_nonzero`、`checks.protected_regions_unchanged`、`checks.previous_confirmed_changes_preserved` 为 `true`，`checks.outside_target_changed_pixels` 为 `0`；
- `checks.final_size_matches_original` 为 `true`；
- 每轮 `base_sha256` 等于对应底图文件（尤其第二轮不要等于旧版或原始图）；
- `output_contract` 中要求的字段都在 `result.json` 顶层或 `contract_fields` 中；若 contract 要求特定文件名，程序会尝试按该名另存并映射；
- 最终图、前后对照图、修改记录文件均真实存在。

若某轮 `changed_pixels == 0`，检查：颜色是否与原来相同、bbox 是否框错、`old_color` 是否写错、材质关键词是否生效；修正 `edits.json` 后重新运行到新输出目录并复核。若保护区域太大把目标也覆盖了，核对题目保护范围，不得擅自缩小保护区域。

## 质量规则

- **保护优先**：任何修改都不得改动保护区域一个像素；不要为了“好看”扩图、裁切、锐化整图或改变分辨率。
- **版本只增不改**：只能新建版本文件，禁止覆盖输入图或旧版本；输出必须保留版本链记录。
- **目标明确**：换色保留对象形状与文字；材质只作用在对象像素上；形状修改只影响目标框内，不移动周围元素或标签。
- **贴近指令**：按题目给出的目标颜色/材质/形状/素材执行，不擅自改颜色风格，不添加多余装饰、文字或水印。
- **如实报告**：没有做过的验证不要写通过；若某步为置信度不足的手工估计，在 `change_log.json` 的 `target.source` 和最终说明中标注。

## 故障处理

| 现象 | 处理 |
|---|---|
| `no input image found` | 确认 `--input` 指向含图的目录；图片可能在子目录 `case-*/input/`，程序会自动递归查找 |
| 自动识别轮次为空或字段缺失 | 读 `case.json`/`task.md`，按上面 schema 写 `/app/work/edits.json` 并用 `--edits` 运行 |
| `bbox` 框到了错误对象 | 用图像坐标网格或读图重新量取 `[x0,y0,x1,y1]`，写进 `edits.json` |
| 换色后对象内部黑字变色 | 确认传了正确的 `old_color`（或让自动模式检测彩色主色）；程序已用背景—对象颜色线 alpha 抠像保留中性黑字 |
| 材质关键词没生效 | 用标准词 `metallic`/`glossy`/`matte`/`frosted`/`glass`/`gradient`，或给 `replacement_asset` |
| 运行报缺少 Pillow/numpy | 评测环境一般已装；本地可 `pip install -r requirements.txt` |
| 需要处理多轮但某轮参考旧图 | 在 `edits.json` 明确写每轮 `base` 与 `output`，并检查输出 `change_log.json` 中 `base_file`/`base_sha256` |
