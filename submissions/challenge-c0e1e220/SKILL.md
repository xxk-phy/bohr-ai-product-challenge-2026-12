---
name: bohr-academic-universal
description: 学术科研通用技能包 v3（多引擎路由 + 通用任务亲自完成 + 交付自检）：入口 run_case.py 读取 /input/case.json 与 task.md，按题面关键词自动路由到 8 个确定性引擎——语境判别、去防御性表达、保真改写、统计分析与结果解读、实验结果异常分析、科研数据清洗、论文写作组装、文献文档解析；不属于这 8 类的题（检索、阅读、翻译、写作、PPT、可视化、知识图谱、实验设计、数据分析代码、总课题等）由执行 Agent 按 §0.5 亲自产出真实交付物并逐条对照评分维度。当用户让 Agent 处理科研材料、数据表、稿件或文献并要交付可复核 result.json 时使用。
---

# 学术科研通用技能包 v3（多引擎路由 + 通用任务亲自完成 + 交付自检）

本 Skill 用于所有"给科研材料 → 产出可复核交付物 → 写 /app/output/result.json"的科研产品任务。核心原则：**真实执行、真实交付物、逐条对照评分维度、不编造、不把研判报告当最终答案。**

## 0. 平台运行协议（评测时最高优先级，先照这一节做）

评测时输入在 `/input`：`/input/case.json`（含 case_id + output_contract）+ `/input/task.md` + `/input/materials/…`；Skill 装在 `/skills/weekly-skill`。输出目录是 `/app/output`，最终结果必须写入 `/app/output/result.json`。

**第一步（必做）**：先 `cd /skills/weekly-skill`，执行：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

该脚本读 task.md + case.json 文本，按下表命中第一个匹配的引擎；`--mode` 可强制指定：

| mode | 触发关键词（题面） | 引擎脚本 |
|---|---|---|
| judge | 语境判别、应修改、应保留、候选锚点 | judge_run.py |
| hedge | 防御性表达 | hedge_run.py |
| rewrite | 保真改写、改写稿、AI 味 | rewrite_run.py |
| stats | 统计分析与结果解读、效应量、置信区间、假设检验 | stats_run.py |
| anomaly | 异常分析、实验结果解释、异常点、趋势、读数 | anomaly_run.py |
| clean | 数据清洗、缺失值、异常值、重复记录、单位换算、数据质量报告 | clean_run.py |
| manuscript | 论文写作、手稿、章节、学术写作 | manuscript_run.py |
| doc | 文档解析、PDF 解析、版面、表格结构 | doc_run.py |
| generic | 以上都不匹配 | 内置材料研判（仅为底稿，**不是最终交付**） |

**判断规则**：
- 若 `result.json` 的 `mode` 不是 `generic`：对应引擎已产出该题型的交付物。你仍需通读 `/input/task.md`，检查引擎输出是否覆盖题面全部要求，缺什么补什么（直接改 `/app/output/result.json` 与 `/app/output/` 下的产物），并在 `text` 中补齐逐项回应。
- 若 `mode` 是 `generic`：**不要**把脚本生成的材料研判报告当最终答案。立即继续执行下面 §0.5，由你亲自完成任务本体，覆盖写回 `/app/output/result.json`。

## 0.5 不属于 8 个引擎的题（检索、阅读、翻译、写作、PPT、可视化、知识图谱、实验设计、总课题等）——由执行任务的你亲自完成

按下面六步做，一步不能少：

1. **通读输入**：读 `/input/case.json`（记下 `case_id` 与 `output_contract` 的每个必填字段名及其类型要求）、`/input/task.md`（尤其是"评分维度""交付要求""输出要求"）、`/input/materials/…` 全部材料、以及 `/input/environment/resources.yaml`（若有）。用 `ls -R /input` 确认没有漏读的文件。
2. **先写产物文件**：按题面逐项产出**真实交付物**（不是计划、不是清单、不是"建议怎么做"）。工作目录 `/app/work`，最终产物放 `/app/output`：
   - 文档/写作/翻译类：`/app/output/report.md`（完整正文，可直接使用）；有译文则整篇译完，术语首次出现给原文并保持全篇一致。
   - 数据/分析类：`/app/output/tables/*.csv`（保留原始列名与单位）、`/app/output/code/*.py`（可复跑脚本）、`/app/output/logs/run.log`（真实运行输出）。
   - 图表/可视化类：`/app/output/figures/*.png`（真实生成的图，不是规格描述）、生成脚本放 `code/`。
   - 检索/阅读/证据类：`/app/output/evidence/sources.jsonl` 或 `sources.md`（每条含来源文件+行号/页码+原文短引）。
   - PPT/可编辑文档类：源文件（.md/.tex/.html/.py 等文本格式）+ 真实的 PDF/PNG 预览放 `/app/output/preview/`。
   - 资料管理/查询类：实际执行得到的目录树/元数据清单/查询结果 CSV/操作日志。
3. **写 result.json**：`case_id` 必须与输入一致；`output_contract` 的每个必填字段都必须有非空、类型正确、与产物一致的值；`status` 如实（ok / partial / failed）；`text` 放完整正文（不是摘要、不是"详见报告"）；同时写 `evidence`（每条事实标来源：文件名+行号或原文短引；材料没有的写「材料未提供」）、`uncertainties`（不确定项与边界）、`changes`（改了什么、为什么）。不得编造数字、文献、结果或未完成的软件状态。
4. **逐条回应评分维度**：题面通常有评分表（实际效果 / 使用增益 / 创新增益 / 可靠体验 / 生态贡献 等）。在 `text` 末尾用编号逐项给出本案例对应的证据与位置（例如"任务完成度：见 report.md 第 2 节表 1；结果核验：见 logs/run.log 第 12 行"），并写一条自检表：每个必填输出 → 文件路径 → 是否已完成。
5. **交付前自检**：运行 `python scripts/selfcheck.py --case /input/case.json --out /app/output`，按输出补齐缺失项，直到 `pass` 为 true；并 `ls -R /app/output` 确认所有产物存在。
6. **回复评审**：正文 = `result.json` 中 `text` 全文 + 限制与未自动化部分说明 + 产物清单。`status` 不是 ok 时说明原因与可人工接管的位置。

## 0.6 交付完整度清单（对应 100 分评分维度，逐项落实）

- **实际效果 40 分（任务完成度15 / 正确性15 / 完整性5 / 可核验性5）**：每个题面要求都有对应产物文件；数字与原始材料逐项可复算；没有静默跳过任何输入文件或子问题；每条结论能回查到来源。宁可在 uncertainties 明说缺口，也不把未完成写成完成。
- **使用增益 25 分（质量15 / 效率5 / 可验证5）**：用本 Skill 固定流程（读数据字典→执行→自检）避免基础 Agent 常见的口径错、漏文件、无证据结论；在 `text` 中写明关键规则依据（来自哪条题面/数据字典）。不编造基准分数。
- **创新增益 15 分（新增能力5 / 方法改进5 / 证据5）**：优先使用本包的确定性脚本（judge/hedge/rewrite/stats/anomaly/clean/manuscript/doc）与规则表，它们提供基础 Agent 没有的规则化、可复跑能力；并说明方法边界。
- **可靠体验 10 分（触发3 / 稳定4 / 异常处理3）**：明确处理空结果、缺文件、权限不足、字段歧义、重复记录、编码/单位不一致；对无法读取的文件在 `uncertainties` 逐条记录，不静默丢弃；重复运行结果一致。
- **生态贡献 10 分（文档3 / 可复用4 / 分享3）**：本包附 SKILL.md、SUBMISSION.md、README.md、规则表、示例与限制说明；公开仓库见 GITHUB_URL.txt。

## 0.7 输出文件建议清单（尽量全部产出，缺一不可者至少 result.json + report.md）

```
/app/output/result.json       # 必需：case_id + output_contract 全部字段 + status/text/evidence/uncertainties/changes
/app/output/report.md         # 完整正文/报告
/app/output/tables/*.csv      # 数据类：清洗表、统计表、查询结果
/app/output/figures/*.png     # 图表类：真实图件
/app/output/code/*.py         # 实际运行的脚本（可复跑）
/app/output/logs/*.log        # 运行日志
/app/output/evidence/*        # 来源定位（文件名+行号/页码/原文短引）
/app/output/preview/*         # 可编辑文档的 PDF/PNG 预览
/app/output/validation.json   # 自检结果
```

## 1. 引擎说明（全部确定性、纯标准库；docx 解析用 zipfile，PDF 解析需 pymupdf，缺失时自动回落通用模式）

- judge_run：候选逐条「应修改/应保留」+ 语境功能 + 可回查依据 + 处理方向（rules/judge_rules.json）。
- hedge_run：删冗余防御性短语，保护数字/引文/否定/限定/条件（rules/hedge_rules.json）。
- rewrite_run：定位 E01… 编号或高亮段，规则化改写 + 保真核对（rules/rewrite_rules.json）。
- stats_run：描述统计、Student/Welch t、Mann-Whitney U、ANOVA、Cohen's d/Hedges g、95% CI。
- anomaly_run：趋势、稳健 z（中位数/MAD）异常、原因候选（附排除证据）、复核步骤与后续建议。
- clean_run：字段映射、缺失分级不插补、物理上下限异常标记、主键去重、单位换算（rules/rules.json）。
- manuscript_run：材料→8 章节稿，逐段来源标记，缺材料显式标注。
- doc_run：PDF 版面块、表格抽取、结构文档。

## 2. 异常处理

- `/input/case.json` 缺失：在 `/input` 下查找 `case.json`/`task.json`，或在 task.md 中找契约；仍没有则创建最小 result.json（case_id=目录名，status=partial，text=已完成的真实交付 + 缺口说明）。
- 材料读不了（扫描 PDF/加密/二进制）：记入 `uncertainties`，写明文件名与原因，不猜内容。
- 脚本引擎运行报错：保留报错日志到 `/app/output/logs/`，按 §0.5 亲自完成任务，`status=partial`。
- 可选依赖缺失（pymupdf 等）：改用标准库可做的部分（zipfile/文本抽取），其余记缺口。

## 3. 本地自测

`python scripts/run_case.py --case /input/case.json --out out`
`python scripts/selfcheck.py --case /input/case.json --out out`