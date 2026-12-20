# bohr-academic-universal（v3）

学术科研通用技能包：一个入口按题面路由到 8 个确定性引擎；不属于这 8 类的科研任务由执行 Agent 按 SKILL.md §0.5 亲自产出真实交付物，并用 selfcheck.py 自检。

## 用法

    python scripts/run_case.py --case /input/case.json --out /app/output
    python scripts/run_case.py --case /input/case.json --out /app/output --mode stats
    python scripts/selfcheck.py --case /input/case.json --out /app/output

## 结构

- SKILL.md：平台运行协议、路由表、通用任务六步法、评分维度落实清单、输出文件清单、异常处理
- SUBMISSION.md：好任务 / 好作品 / 好效果说明
- scripts/run_case.py：路由入口
- scripts/selfcheck.py：交付前契约自检
- scripts/{judge,hedge,rewrite,stats,anomaly,clean,manuscript,doc}_run.py + core_*.py：8 个确定性引擎
- scripts/platform_io.py：case_id 与 output_contract 字段映射
- rules/*.json：四份规则表

## 产物

result.json（case_id/status/mode/text/evidence/uncertainties/validation + output_contract 全部字段）、report.md、validation.json，以及各引擎的 csv / 证据文件。

## 限制

路由依据题面关键词；图片生成与二进制 Office 排版不在本包范围；PDF 解析依赖 pymupdf，缺失时回落通用模式并记录缺口。不编造数据或隐藏案例分数。