---
name: bohr-paper-audit
description: 论文质量审查引擎。读取稿件或案例包，先跑 48 条确定性规则（引用事实、方法统计、论证逻辑、学术规范），再按五面清单人工复核补漏，输出逐条可定位的问题清单：稳定定位符、原文逐字引文、缺陷类型、严重度、判断依据与可执行修改建议。支持 MD/TXT/JSON/DOCX/PDF，无需联网，结果可复核可重跑。
---

# 论文质量审查（bohr-paper-audit）

目标是把一篇稿子跑成一份能交给作者逐条回复的审查单，不是读后感。硬约束有三条：每条问题必须能落回原文位置；严重度必须与缺陷性质相称；第三方按记录能独立重跑复现。

## 一、执行协议（按顺序做，不要跳步）

平台把案例放在 `/input/case.json`（同目录可能还有 `task.md` 与 PDF/DOCX 附件），结果写到 `/app/output`。

1. **先读输入，不要猜**。读 `/input/task.md` 与 `/input/case.json`，确认 `case_id`、正文所在字段、`output_contract` 要求。

2. **一条命令跑完规则审查**（先进入 Skill 根目录，平台一般装在 `/skills/weekly-skill`）：

```
cd /skills/weekly-skill
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本内部按自身路径找依赖，不依赖当前工作目录。这条命令会自动完成：识别正文（字符串字段 / 附件 / PDF / DOCX）→ 抽文本 → 跑 48 条规则 → 写 `result.json`（含 `case_id` 与 `output_contract`）→ 渲染报告、问题清单、自检结果 → 写 `input_manifest.json`。加 `--mode citation` 会自动带 `--full`，追加引用台账与四档支持判定；方法与逻辑题默认只交 4 件核心文件。

3. **人工复核补漏（必做，这是得分主要来源）**。读 `audit_report.md` 与原文，按第五节五面清单逐面核对。只补规则没抓到、但你能给出原文逐字引文的问题，写成 `agent_findings.json`，再执行：

```
python scripts/add_findings.py --text /app/output/_normalized_case.json \
    --out /app/output/audit --add /app/output/agent_findings.json
python scripts/run_case.py --case /input/case.json --out /app/output --reuse-audit
```

`add_findings.py` 会算定位符、校验引文逐字命中、去重、重编号、重渲染报告、重跑自检；引文对不上原文的条目会被拒绝并给出原因，**不允许编造引文**。若规则命中经核对是误报（例如把观察性研究判成未随机的硬伤、把合理的样本量差异判成矛盾），在同一份 `agent_findings.json` 里加 `"drop": [{"id": "A003", "reason": "…"}]`，脚本会在重编号前剔除并记录原因。剔除必须有依据。

4. **收尾自检**。确认 `result.json` 存在、`case_id` 正确、`status` 为 `ok` 或 `partial`、`findings` 非空；确认 `validation.json` 的 `passed` 为 true。任一步失败就保留已产出的部分结果，把原因写进 `result.json` 的 `uncertainty`，不要伪造通过。

时间预算按 900 秒、64 次模型请求规划：规则引擎 1–3 秒，剩余时间全部留给人工复核，不要反复重跑全量。

## 二、质量门槛（提交前逐条打勾）

- 每条 finding 都有 `locator` + 原文逐字 `quote` + `evidence`（判断依据）+ `fix`（可执行改法），缺一项就不算完成。
- 精确率优先：主清单只放“确定”级判定；规则命中但需人工确认的条目自动进入报告附录“待复核观察”，不计入问题数。宁可少报一条，也不把不确定的当确定的交出去。
- 严重度校准：`high` 只用在该问题会改变结论或数据可信度时；`medium` 是需修回但不推翻结论；`low` 是规范与表达。宁降勿升。
- 覆盖优先于条数：五面中每一面只要有可核实的缺陷就至少落一条；没找到就写“本面未见可核实缺陷”，不要为凑数造条目。
- 结论性判断必须带边界：相关性设计不能写成因果，阴性结果不能写成无效，单案例不能写成普适规律。
- 报告里要写清覆盖说明（跑了哪些规则、哪些面未检出、哪些条目待复核）。

## 三、本地快速开始

```
# 单案例（JSON / MD / TXT / DOCX / PDF / 目录）
python scripts/run_case.py --case paper.md --out out

# 只要规则审查、不要平台封装
python scripts/audit_cli.py run --input paper.md --out out --mode all

# 单赛道
python scripts/audit_cli.py run --input paper.md --out out_method --mode method

# 复核（12 项自检）
python scripts/audit_cli.py validate --out out
```

## 四、输入识别与适用边界

- 支持：`.json`（`paper_text` / `text` / `content` / `manuscript`）、`.md`、`.txt`、`.docx`、`.pdf`（PyMuPDF / pdfminer / pypdf 任一可用即可）、目录（自动找正文与 `refs.json`）。
- 不适用：纯图片扫描件（无文本层）、需要外部数据库实时检索才能确认的“引用是否支持结论”、代写审稿结论或投稿决策。
- PDF 抽不出文字时返回 `failed`（完全无文本）或 `partial`（仅少量文本），并在 `uncertainty.warnings` 写明需 OCR，不要凭空补正文。
- 正文不足 200 字或没有章节结构：仍按单节审查，报告注明“结构不足，结论以人工为准”。
- 语言混杂、公式表格错位：定位符仍按字符区间给出，表格内容以抽取文本为准并标待复核。

## 五、五面检查清单（人工复核按此逐面过）

1. **研究设计**：设计类型是否写清；随机化方法、分配隐藏、盲法、对照设置是否成立；主要终点与假设是否事先声明。
2. **变量定义**：暴露/结局/协变量的操作性定义、测量时点、编码与切点；单位换算；缺失值处理；变量类型与模型是否匹配。
3. **统计方法**：检验方法与数据结构、分布假设、独立性是否匹配；三组以上是否用方差分析及事后校正；重复测量、交互项、多重比较、敏感性分析是否处理。
4. **样本量与效能**：样本量估算依据（α、power、效应量来源）；实际入组与估算量差异；失访、脱落、剔除与 ITT/PP 口径。
5. **结果报告**：效应量与 95%CI、精确 p 值、统计量与自由度；图表与正文数值一致；阴性结果是否报告；是否满足对应报告规范。

补充条目用四类判定：`事实错误`（稿件内部或与常识直接冲突）、`证据不足`（未报告/无法确认，不判成做错）、`规范问题`（报告规范/格式）、`建议`（可改进但非缺陷）。

## 六、规则覆盖（48 条，脚本已实现，此处给分组与代表项）

- **引用事实 citation（16 条）**：`CIT-DANGLING` 引用不存在编号（high）、`CIT-REF-MISSING` 有引用无文献表（high）、`CIT-AUTHOR-DANGLING` 作者-年份对不上（high）、`CIT-DUP-NUM` 两条共用一编号（medium）、`CIT-NUM-SOURCE-MISMATCH` 句中数字在来源片段找不到（medium）、`CIT-WEAK-SUPPORT` 引文与来源用词重叠 <12%（medium）、`CIT-DOI-INVALID`、`CIT-FIG-MISSING`、`CIT-TAB-NOCAP`、`CIT-UNCITED`、`CIT-DUP`、`CIT-META`、`CIT-NUM-ORDER`、`CIT-GAP-NUM`、`CIT-FIG-NOCAP`、`CIT-TAB-MISSING`。
- **方法统计 method（19 条）**：`MET-P-CONFLICT` 同句 p>0.05 却称显著（high）、`MET-CI-POINT` 均值落在自身 95%CI 外（high）、`MET-N-MISMATCH` 摘要与方法样本量不一致（high）、`MET-TTEST-GROUPS` 三组以上用两样本 t 检验（high）、`MET-PAIRED-MISMATCH` 前后测用独立样本检验（high）、`MET-DF-MISMATCH` 自由度对不上（medium）、`MET-CHI-CONT` 连续变量用卡方（medium）、`MET-EFFECT` 无效应量或 CI（medium）、`MET-RANDOM`、`MET-BLIND`、`MET-ETHICS`、`MET-DROPOUT`、`MET-POWER-MISSING`、`MET-MULTI-NOCORR`、`MET-MISSING-HANDLING`、`MET-P000` 报 p=0.000、`MET-N-MISSING`、`MET-DISPERSION`、`MET-PM-UNDEFINED`。
- **论证逻辑 logic（8 条）**：`LOG-DIR-CONFLICT` 同指标跨章节方向相反（high）、`LOG-ABS-SIG` 摘要显著 vs 结果不显著（high）、`LOG-MAG` 同指标幅度差 ≥5 个百分点（medium）、`LOG-CAUSAL` 相关性用因果措辞（medium）、`LOG-NEWNUM` 结论出现结果里没有的数字（medium）、`LOG-NOVELTY` 首创/最优无检索依据、`LOG-OVERGEN` 全称判断无边界、`LOG-CITE-PILE` 单句引用 ≥5 条。
- **规范 shared（5 条，三种模式都跑）**：`CIT-RETRACTED` 所引文献带撤稿标记（high）、`GEN-DUP-PARA` 两段词面重合 ≥60%（medium）、`COMP-COI`、`COMP-DATA`、`COMP-AUTHOR`。

## 七、定位符与自检

定位符格式 `S{节}/P{段}/Q{句}#{起}-{止}`，例如 `S4/P2/Q3#496-524`，字符区间 0 基。任何 `quote` 必须能在原文逐字命中，忽略空白后命中亦可。

12 项自检（`--full` 时 16 项）：编号唯一连续；引文逐字命中；类别合法；严重度合法；置信度合法；每条有修改建议；每条有判断依据；定位符格式合规；CSV 与结果条数一致；报告含全部条目；统计自洽；模式与条目匹配；`--full` 追加 4 项台账校验。

## 八、异常处理

- 找不到正文：报 `failed` 并列出已尝试的字段与文件，不要用任务说明当论文。
- PDF 无文本层：写 `partial`，`uncertainty.warnings` 注明需 OCR。
- 文献表缺失：只做正文引用一致性检查，`CIT-REF-MISSING` 标 high，语义支持类标待复核。
- 只有 p 值没有检验量：标 `证据不足`，不断言“算错了”。
- 依赖缺失：`.docx` 需 `python-docx`，PDF 需 `pymupdf` / `pdfminer.six` / `pypdf` 任一；缺依赖要在报告里写清，不要静默跳过。

## 九、输出契约

默认 4 件核心文件，`--full` 追加 3 件台账：

| 文件 | 内容 |
| --- | --- |
| `audit_findings.csv` | 逐条：id / category / severity / confidence / mode / check / locator / section / quote / evidence / impact / fix |
| `audit_report.md` | 人读版：总览 + 逐条（定位、引文、依据、影响、改法）+ 覆盖说明 + 边界 |
| `result.json` | 机器可读：case_id / status / summary / findings / evidence / uncertainty / stats / coverage / contract，平台案例额外带 output_contract |
| `validation.json` | 12 项（lean）/ 16 项（full）自检结果 |

状态口径：`ok`（自检全过）、`partial`（已产出但存在未检查项或抽取失败）、`failed`（无可用产出）。`uncertainty` 必须列出待复核条数、警告与未检查项。

## 十、版本与依赖

- 版本 2.1：13 个文件，规则 48 条，默认 4 件输出，`--full` 追加 3 件台账，引用题自动启用四档支持判定；主清单按“确定/待复核”分档，待复核进附录。
- 依赖：Python ≥3.9；可选 `python-docx`、`pymupdf`（或 `pdfminer.six` / `pypdf`）。仅标准库即可完成 MD/TXT/JSON 审查，无网络依赖。