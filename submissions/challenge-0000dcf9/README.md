# G03 科研绘图·局部修改与连续版本保护

本目录是挑战 `challenge-0000dcf9`（G03）的专用技能包，入口为 `SKILL.md`。

## 文件

- `SKILL.md`：执行入口（YAML frontmatter、五步流程、手工 `edits.json` schema、质量规则、故障处理）。
- `scripts/local_edit.py`：主程序。解析多轮修改、按指定底图版本链式生成新版本，做局部换色/材质/形状/素材替换、像素级保护审计、前后对照、修改记录与 `result.json`。
- `scripts/figutils.py`：颜色/蒙版/背景估计、颜色线抠像（保留黑字）、对象换色、材质近似、形状绘制、前后对照拼图、哈希等工具库。
- `scripts/composite_local_edit.py`：当使用外部图像编辑模型时，把模型输出仅目标框区域回贴底图，并输出保护审计。
- `scripts/selftest.py`：合成图两轮版本链回归 + `edits.json` 模式烟测。
- `examples/validation_summary.json`：`selftest.py --report` 实际写出的本地验证摘要（非隐藏测试分数）。

## 运行

```bash
python /skills/weekly-skill/scripts/local_edit.py --inspect /input
python /skills/weekly-skill/scripts/local_edit.py --input /input --output /app/output
# 需要手工轮次计划时:
python /skills/weekly-skill/scripts/local_edit.py --input /input --output /app/output --edits /app/work/edits.json
# 本地回归:
python scripts/selftest.py --report examples/validation_summary.json
```

依赖 Python 3.9+、Pillow、numpy；带 mathtext 富文本的版本图由 `figtext.py` 在 G04 包中处理，本包不需要 matplotlib。无网络依赖。
