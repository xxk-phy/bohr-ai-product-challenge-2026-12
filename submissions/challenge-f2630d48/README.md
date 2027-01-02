# G04 科研绘图·文字修正与中英双语排版技能

本目录是挑战 `challenge-f2630d48`（G04）的专用技能包，入口为 `SKILL.md`。

## 目录结构

- `SKILL.md`：AI 执行入口（含 YAML frontmatter、五步流程、排版规则、生图模型局部修补兜底、交付检查清单）。
- `scripts/edit_labels.py`：主程序，读取 `/input/case.json`、`task.md`，只改标签框内像素并生成图、核对表、`result.json`。
- `scripts/figtext.py`：字体查找、中英/上下标富文本排版、背景估计、局部擦除、框选扩张与重叠/像素保护审计。
- `scripts/visual_grid.py`：给缺少 bbox 的图稿画坐标网格，辅助写 `edits.json`。
- `scripts/composite_region.py`：将生图/图像编辑模型返回的整图仅目标 bbox 区域回贴原图并做框外零改动审计（配合 SKILL.md 第 4 节模型调用流程）。
- `scripts/selftest.py`：合成样例端到端回归测试（真实生成一张含拼写错误与双语标签的图并验证）。
- `examples/validation_summary.json`：本地自检实际输出的摘要（由 `selftest.py` 写出，不是基准分数）。
- `README.md` / `SUBMISSION.md` / `GITHUB_URL.txt` / `requirements.txt` / `LICENSES.md`。

## 运行

Linux 评测环境（Harbor 约定 `/input`、`/app/output`、技能挂载 `/skills/weekly-skill`）：

```bash
python /skills/weekly-skill/scripts/edit_labels.py --inspect /input
python /skills/weekly-skill/scripts/edit_labels.py --input /input --output /app/output
```

缺少 bbox 时先生成网格图、写 `/app/work/edits.json`：

```bash
python /skills/weekly-skill/scripts/visual_grid.py /input/<image> /app/work/bbox_grid.png
python /skills/weekly-skill/scripts/edit_labels.py --input /input --output /app/output --edits /app/work/edits.json
```

本地回归：

```bash
python scripts/selftest.py --report examples/validation_summary.json
```

依赖：Python 3.9+、Pillow、numpy；可选 matplotlib（其自带 DejaVu 字体可兜底，但中文标签需系统 CJK 字体，如 Noto Sans CJK / 思源黑体 / 文泉驿 / 微软雅黑）。不需要联网，不需要 OCR；若环境提供 pytesseract，仅作为缺失 bbox 时的可选兜底。
