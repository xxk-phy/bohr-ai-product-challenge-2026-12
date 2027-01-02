# 提交说明：G03 科研绘图·局部修改与连续版本保护

## 好任务

本技能处理科研图稿的**连续局部修改**：给定多个底图版本（原始图、已确认版本）、每一轮的目标对象与修改要求（改颜色、改材质、改形状或替换素材）、受保护区域以及输出契约，要求每轮基于指定版本只改目标对象，不能误用旧底图导致前面确认的修改丢失，也不能碰保护区域。

它值得做，是因为真实改图往往是多轮的：第一轮把对象改成绿色，第二轮把另一对象改成金属质感，第三轮还要从最新确认版继续，任何一轮选错底图或整图重绘，都会让前几轮成果作废、坐标轴/文字/指示箭头被破坏。把版本链、局部蒙版编辑和逐像素保护审计做成可复用技能，能让科研图稿修改既快又可控可查。

## 好作品

入口 `SKILL.md` 提供五步执行流程与手工 `edits.json` 规范；脚本全部本地可运行、无网络依赖：

- `scripts/local_edit.py`：主引擎。递归解析 `case.json` 的常见字段变体（`rounds`/`operations`/`modifications`/`steps`、`base_version`/`base_image`/`from_version`、`target.bbox`/`bbox`/`polygon`、`change.type`/`instruction` 等），也支持完全手工的 `edits.json`；按版本别名解析底图并记录 `base_sha256`；逐轮把输出写成 `versions/<version>.png` 新文件，绝不覆盖旧版本；支持换色、材质、形状、替换素材；自动映射 `output_contract` 字段，输出 `result.json`、`change_log.json/.md/.csv`、单轮对照图 `comparison_<id>.png`、总对照 `before_after.png`、改动叠加图 `changed_pixels_overlay.png` 和 `manifest.json`。
- `scripts/figutils.py`：目标框/多边形/蒙版、背景估计、颜色解析（hex/rgb/中英文色名）、对象蒙版与背景—旧颜色连线 alpha 抠像（保留框内黑字与白色镂空）、换色保留明暗、材质近似（金属高光/玻璃/哑光/渐变/替换纹理）、4× 超采样抗锯齿形状绘制、前后对照拼图。
- `scripts/composite_local_edit.py`：当 harness 有图像编辑模型时，可把模型输出限制在目标 bbox 内回贴原底图，并强制保护区域与框外像素零改动，输出审计 `passed`。
- `scripts/selftest.py`：合成 900×600 图真实运行两轮（输入含 `v0` 原始与 `v1` 已确认版本）：第一轮从 `v1` 把红色圆形改为橙色圆角矩形并输出 `v2`；第二轮从 `v2` 把绿色矩形改为金属材质并输出 `v3`；另跑一次 `edits.json` 归一化 bbox 换色烟测。

## 好效果

本地合成回归实际运行结果（`examples/validation_summary.json`，由 `selftest.py` 写出，不是隐藏测试分数）：

- 两轮全部应用；第一轮底图 SHA-256 与输入已确认版 `figure_v1.png` 一致，第二轮底图与第一轮输出 `v2.png` 一致；
- 两轮改动像素均非零；每轮 `outside_target_changed_pixels=0`、`protected_changed_pixels=0`；最终图与原始图尺寸一致；
- 受保护箭头/坐标区域与原始图逐像素相同；第一轮不动左侧绿色矩形区域；第二轮金属材质保留第一轮橙色圆角形状区域；金属化后框内黑色字母 "A" 保留比例 1.0；
- `result.json` 含 `modified_image`、`comparison_image`、`change_record` 等契约字段且对应文件真实存在；
- 手工 `edits.json` 单轮换色模式通过保护检查与框外零改动检查。

已知限制（如实说明）：
- 材质/形状为确定性图像处理近似（金属高光、玻璃半透明、哑光颗粒、几何形状重绘），不保证照片级真实感；对照片纹理/复杂实物材质，SKILL.md 指导优先配合 harness 图像编辑模型并用 `composite_local_edit.py` 做局部回贴与保护审计。
- 自动解析覆盖常见字段命名；完全自定义的 schema 需要按 SKILL.md 写 `edits.json`。
- 目标无显式 bbox 时会用文字颜色/左右位置做颜色连通域猜测，并在记录中标注来源；复杂多对象场景需读图写精确 bbox。
- 形状替换会重绘目标框内对象（含框内文字），若原对象上有必须保留的标签文字，优先只做换色/材质或用局部模型修补并人工复核。
- 未对隐藏测试集做任何成绩声称；本包为纯文本文件，不内嵌字体或二进制测试图。
