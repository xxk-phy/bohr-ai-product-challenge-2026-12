---
name: bohr-glossary-builder
description: 专业领域中英术语库建设技能：读取 /input 的领域材料与任务说明，自动抽取「中文（English）」并列术语候选，逐条挂原文短引+行号证据，产出 terms.json（稳定 ID、中英文、子方向、简要定义、使用边界、别名、证据 ID、收录状态）、pending.json（待补证并列原因）、sources.json、evidence.json、changes.json、run-log.json、summary.md 与 result.json；不编造无原文依据的术语。
---

# 专业领域中英术语库建设（bohr-glossary-builder）

## 0. 评测时照这个顺序做

1. 读 `/input`：`ls -R /input`；读 task.md / case.json（记下 output_contract 必填字段）/ input.json（领域、概念范围、数量目标、来源清单）/ sources 与 materials。
2. 一条命令建表（脚本在 `scripts/build_glossary.py`，纯标准库）：

```bash
cd <skill 目录>
python scripts/build_glossary.py --input /input --out /app/output
```

3. 若脚本抽到的条数少于题目的数量目标：不要编造。按下面「人工补证流程」处理，并在 summary.md 写明缺口。
4. 检查产物：`ls -la /app/output` 应有 terms.json、pending.json、sources.json、evidence.json、changes.json、run-log.json、summary.md、result.json；回复里给出 summary 全文、收录条数、待补证条数、缺口。

## 1. demo 脚本做了什么

- 遍历 /input 下全部文本类文件（md/txt/json/csv/tsv/yaml/tex/html，≤2MB），每个文件登记 sources.json（id S001…、相对路径、字符数、行数、read_scope）。
- 正则抽取两种并列写法：`中文（English）` 与 `English（中文）`，过滤英文超过 6 个词的短语；同一 (中文, 小写英文) 合并并记出现次数。
- 每条命中生成 evidence E001…：term、source_id、file、line（从 1 起）、逐字原文短引（≤400 字，取自命中行）、read_scope。
- 有证据的进入 terms.json：id T001…、zh、en、subfield（从 input.json 的 domain/field 取，缺省「未指定」）、definition（取命中句原文≤120 字）、boundary（写明仅限本材料上下文用法）、aliases=[]、evidence_ids、status=collected、review_status=待人工复核、occurrences。
- 无证据/概念不对应的候选进 pending.json，reason 用 missing / unread / access_failed / concept_mismatch 词表之一，此处默认 concept_mismatch_or_no_evidence。
- 写 changes.json（v0 初始建表）、run-log.json（时间、输入目录、文件数、候选数、工具）、summary.md（领域、读取数、收录/待补证/证据数、前 30 条表、维护规则）、result.json（case_id/status/terms/pending/sources/evidence/changes/run_log/report/text，并补齐 output_contract 字段）。

## 2. 人工补证流程（条数不足时）

1. 先看 pending.json 原因：unread → 去读对应文件（可能不是文本扩展名，用 python 读字节/解析）；access_failed → 在 run-log 记失败原因，不补。
2. 从材料句子中找领域概念：名词短语 + 定义动词（称为/定义为/指/refers to/is defined as）。找到后：把中文名、英文名、原文短引、行号写入 terms.json（新 T id）、evidence.json（新 E id）、changes.json（记录 v1 增补）。
3. 仍无法确认的写 pending.json，原因 concept_mismatch，并写清「中文候选 / 英文候选 / 为何不确定」。
4. 每次修改后重跑 `python scripts/build_glossary.py --input /input --out /app/output --merge`（若脚本无 merge，参数被忽略即可），确认 ID 不冲突。

## 3. 字段约定

terms.json 每条：id, zh, en, subfield, definition, boundary, aliases, evidence_ids, status(collected|pending), review_status, occurrences。
evidence.json 每条：id, term_zh, term_en, source_id, file, line, quote, read_scope。
sources.json 每条：id, file, chars, lines, title, read_scope。
pending.json 每条：id, zh, en, reason, occurrences。
changes.json：version, time, action, terms_added, pending_added。
run-log.json：time, input_dir, files_read, candidates, terms, pending, tool。

## 4. 限制

- 只收材料里真实出现的中英并列写法；材料没给的术语不编造。
- 定义是原文摘录，不是改写；语义核验需要人工。
- 支持文本类材料；二进制 docx/pdf 需先转文本（python-docx 或 pymupdf 可用时在 run-log 记转换）。