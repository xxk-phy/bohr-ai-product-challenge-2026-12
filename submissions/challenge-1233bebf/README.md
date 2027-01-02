# G02 科研绘图·关系图的箭头校正与版面重排

本目录是挑战 `challenge-1233bebf`（G02）的专用技能包，入口为 `SKILL.md`。

## 文件

- `SKILL.md`：执行入口（YAML frontmatter、五步流程、生图模型提示与验收规则、质量规则、故障处理）。
- `scripts/build_graph.py`：主程序。解析 `case.json` 的正确节点/关系/错误箭头/目标版面/输出契约；调度布局渲染；生成修改说明、审计、图规范和 `result.json`。
- `scripts/graphlib.py`：解析器与基础工具。节点/关系多格式解析（列表、字典、字符串 `A -> B: 标签`、`<->`、`direction: both`、reversed 等）、目标版面解析（横竖版、LR/RL/TB/BT、layered/grid/circular、画布/比例）、字体查找、文本换行测量。
- `scripts/renderer.py`：分层（DFS 回边忽略 + 最长路径 + 重心排序）、网格、环形布局；节点形状绘制；gap-aware 正交绕行边路由 + A* 障碍规避回退；双向/反向成弧/自环；箭头绘制；边标签避让；质量审计。
- `scripts/selftest.py`：合成图端到端回归（含中文标签、长边、反馈边、双向边、错误箭头修正、横版→竖版 3:4）与解析 schema 单元测试。
- `examples/validation_summary.json`：`selftest.py --report` 实际输出摘要（非隐藏测试分数）。

## 运行

```bash
python /skills/weekly-skill/scripts/build_graph.py --inspect /input
python /skills/weekly-skill/scripts/build_graph.py --input /input --output /app/output
# 本地回归:
python scripts/selftest.py --report examples/validation_summary.json
```

依赖 Python 3.9+、Pillow、numpy；系统需有 Noto Sans CJK / 文泉驿 / 微软雅黑等 CJK 字体（脚本会自动搜索，兼容 matplotlib 自带 DejaVu 兜底拉丁文本）。无网络依赖。
