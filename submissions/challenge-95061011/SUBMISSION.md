# 提交说明：bohr-academic-universal（v3）

## 好任务
面向玻尔 AI 产品挑战赛中「给科研材料与任务说明，要求产出可复核结构化结果」的一类真实任务：语境判别、去防御性表达、保真改写、统计分析与结果解读、实验结果异常分析、科研数据清洗、论文写作组装、文献文档解析，以及同系列的检索、阅读、翻译、写作、可视化、知识图谱、实验设计、资料管理、数据分析代码、领域总课题等。这类任务的共同难点是：交付物必须真实可用且可核验，而不是一段建议或计划；基础 Agent 容易出现口径错、只交文本不交产物、无来源、漏读材料、把未完成写成完成。本 Skill 把"读契约 → 路由/亲自完成 → 产出真实文件 → 逐条对照评分维度 → 自检"固化成可重复流程，直接面向这些痛点。

## 好作品
- 入口 SKILL.md：§0 平台运行协议（/input → /app/output/result.json、mode 路由表、generic 不是最终交付）；§0.5 非 8 引擎题由执行 Agent 亲自完成的六步法；§0.6 对应 100 分评分维度的交付完整度清单；§0.7 输出文件清单；§1 八个引擎说明；§2 异常处理。
- scripts/run_case.py：读 task.md + case.json 自动路由到 8 个确定性引擎（judge/hedge/rewrite/stats/anomaly/clean/manuscript/doc），或回落 generic 材料研判；--mode 可强制。
- scripts/ 下 8 个引擎及各自 core_*.py、rules/ 下 4 份规则表：确定性、纯标准库、可离线复跑。
- scripts/platform_io.py：读 case_id 与 output_contract，把必填字段并入 result.json。
- scripts/selfcheck.py（v3 新增）：交付前核对 result.json 合法性、case_id 一致、契约字段非空、text 非空、report.md 存在，并写 validation.json。
- README.md / SUBMISSION.md / GITHUB_URL.txt：调用方式、结构说明、使用限制、公开仓库链接。
适用条件：平台提供 /input/case.json（或 task.md 中有等价输出契约）的文本/表格/PDF 科研任务。不适用：纯图像生成、二进制 Office 精美排版等无法用文本与标准库完成的任务（会在 limitations 中如实说明）。

## 好效果
- 已验证：合成样例上 stats 路由（11 行表、3 个变量检验、validation passed）与 generic 模式（材料清单+可引用片段+缺口）跑通；8 个引擎在模拟评测布局下分别跑通；v3 新增 selfcheck.py 在本地样例上可准确报出缺失字段与通过状态。
- 此前多轮平台提交用于校准说明与流程；本文件不引用、不编造任何隐藏案例分数或白板结果。
- 已知限制：关键词路由可能在边界题上选错引擎（可用 --mode 指定，或按 §0.5 亲自完成）；PDF 解析依赖 pymupdf，缺失时自动回落并记缺口；规则表为确定性规则，不能替代领域专家判断。

## 版本
v3（2026-12-20）：强化 §0.5 六步法、新增 §0.6 评分维度逐项落实清单与 §0.7 输出文件清单、新增 selfcheck.py、补异常处理与生态文档；公开仓库见 GITHUB_URL.txt。