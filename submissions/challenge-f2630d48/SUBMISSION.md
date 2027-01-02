# 提交说明：G04 科研绘图·文字修正与中英双语排版

## 好任务

本技能面向科研图稿中的**标签文字修正与中英双语排版**：输入为原图、目标标签位置/对象说明、准确的替换文字或中英对照表、字体与目标语言要求，输出为真实更新文字后的图片、逐标签核对结果和符合 `output_contract` 的 `result.json`。典型场景包括拼写错误、科学符号/上下标/单位写法修正、短标签替换为长标签后的换行与避让，以及中文、英文或中英双语标签排版。

它值得做，是因为科研插图常由多语言合作者反复改图：整图重生成容易改坏曲线、坐标轴与指示关系，而只改文字又容易出现旧字残留、字号失衡、文字压住图形或语言版本搞错。把“定位—局部擦除—精确重排—像素保护核验—契约输出”固化成可复用技能，能同时保证文字准确和图稿科学内容不被破坏。

明确不处理：不自行决定或翻译未给定的科学术语；不改变图形数据、曲线、颜色、节点/箭头关系；不处理文生图创作、照片重绘、整图风格迁移；不把题面中文误当作输出语言而擅自把要求英文的图改成中文。

## 好作品

入口为 `SKILL.md`（含有效 YAML frontmatter），以“五步流程 + 规则 + 检查清单”组织：

- **`scripts/edit_labels.py`**：主引擎。递归解析 `case.json` 的多种字段命名，识别源图、标签替换对、中英对照、语言、保护区域和 `output_contract`；支持自动从 case 提取 edits 或读取手工核对的 `edits.json`；只对标签框执行局部背景估计/擦除、字体适配与渲染；生成真实图片、`label_check.json/csv`、`report.md`、`edit_plan.json` 和 `result.json`，并把 output_contract 要求的字段按语义补齐。
- **`scripts/figtext.py`**：排版与像素工具。内置跨平台 CJK/拉丁字体查找；支持 `CO₂`、`m²`、`μ`、`°C`、`2θ`、`→` 等 Unicode 符号及 `_{2}` / `^{2}` / `$_{2}$` / `<sub>` 上下标富文本；按框宽自动换行并选择最大可读字号；框不够大时只在保护区域外、且优先不覆盖非背景图形像素的空白方向扩张；对逐标签文本框做互相重叠与保护区域重叠审计；统计框外改动像素数。
- **`scripts/visual_grid.py`**：当 case 只给对象位置描述没有像素 bbox 时，为源图绘制坐标网格，辅助读图确定 bbox 并写 `edits.json`。
- **`scripts/composite_region.py`**：配合 SKILL.md 第 4 节的生图模型调用流程，把模型输出仅目标 bbox 区域回贴原图，并输出框外/保护区域零改动审计。
- **`scripts/selftest.py`**：合成图端到端回归，真实生成图片并断言输出尺寸不变、框外改动为 0、标签 3/3 通过、result.json 满足契约字段、富文本规范化不破坏普通标识符。

调用方式：Linux 评测环境运行 `python /skills/weekly-skill/scripts/edit_labels.py --inspect /input` 核对输入，再运行 `python /skills/weekly-skill/scripts/edit_labels.py --input /input --output /app/output`；缺 bbox 时按 SKILL.md 生成 `edits.json` 后带 `--edits` 重跑。无网络、无 OCR 依赖；若环境提供生图/图像编辑模型，SKILL.md 也给出仅对目标框做局部修补并回贴原图的兜底规则。

## 好效果

已用自备合成样例实测（见 `examples/validation_summary.json`，由 `scripts/selftest.py` 实际运行写出，不是基准分数，也不声称隐藏测试成绩）：

- 合成 900×620 科研图，包含 3 个待改标签：`Temprature (C)` → 中文“温度”+英文 `Temperature (°C)` 双语两行、`CO2 uptake` → `CO₂ 吸附量`/`CO₂ uptake` 双语两行、`Sampl A` → `Sample A`；
- 运行结果：3/3 标签通过，`all_labels_verified=true`，`fits_box=true` 与 `exact_text_match=true`；框外改动像素为 0，输出尺寸保持 900×620；双行标签自动扩张到邻近空白后字号为 25 px / 24 px，单行标签保持 31 px；`result.json` 包含 `edited_image`、`label_check`、`language`、`report`、`case_id` 等契约字段；
- 另通过单元测试确认 `CO_2` 会规范化为真下标、`sample_name` 不被误改、`m^2` 识别为上标。

已知限制（如实说明）：
- 目前自动提取覆盖常见 `old/new/correct_text/zh/en/bbox` 及近似字段名；若隐藏案例的 `case.json` 使用完全不同的字段命名或只给自然语言区域说明，需要按 SKILL.md 用 `visual_grid.py` 读图并手写 `edits.json`。
- 均匀/渐变背景的局部擦除较稳；照片纹理、手写字或复杂图案背景可能出现轻微色差，需要按 SKILL.md 的局部修补兜底或收紧 bbox。
- 程序化核验的是“输入替换文字与实际绘制文本一致、框适配、重叠与像素保护”，没有声称运行 OCR 对最终图像逐字回读；若环境没有 CJK 字体且无法安装，中文渲染会失败并明确报错，不会伪造结果。
- 本包为文本类技能包，不包含合成测试生成的二进制图片；评测时的输入输出图均由运行时真实生成。
