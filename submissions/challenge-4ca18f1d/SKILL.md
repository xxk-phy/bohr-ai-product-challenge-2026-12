---
name: bohr-glossary-builder
description: 专业领域中英术语库建设、审计与维护技能。读取 /input 中的领域说明、brief、来源索引、来源卡、旧表与变更请求，自动识别 C01 旧表审计 / C02 材料建表 / C03 变更维护，输出带稳定 ID、逐字原文引文、使用边界与待补证原因的术语库，生成 terms.json、pending.json、sources.json、evidence.json、changes.json、run-log.json、summary.md、audit.json、validation.json 与 result.json。适用于离线材料建表和旧表维护，不编造无原文依据的术语、引文或 DOI。
---

# 专业领域中英术语库建设（bohr-glossary-builder）

## 1. 何时使用

- 需要从领域材料中积累可靠的中英术语，保留可回查的原文证据。
- 需要审计已有术语表：合并重复词形、发现中英概念错配、清除无依据旧笔记。
- 需要按变更请求维护术语库：保留稳定 ID、记录合并去向与修改前后值、处理访问受限。
- 支持离线文本材料（md/txt/json/csv/tsv/yaml/tex/html）；不处理未转换的二进制论文全文。

## 2. 标准调用流程

1. 查看输入：`ls -R /input`，读取 `input.json` / `brief.json` / `sources.json` / 旧表 / `change-requests.json`，确认领域、数量目标、可用来源和输出契约。
2. 运行引擎（纯标准库）：

```bash
python scripts/build_glossary.py --input /input --out /app/output
```

脚本会自动判定案例类型：
- 有 `change-requests.json` → `C03_maintain`；
- 无变更请求但提供旧表 `existing-library.json` → `C01_audit`；
- 仅提供 brief 与原始来源材料 → `C02_build`。

3. 运行产物自检：

```bash
python scripts/validate_artifacts.py --out /app/output --input /input
```

4. 若自检失败，按 `validation.json` 的 `errors` 修正；若材料不足导致待补证，保留在 `pending.json` 并在 `summary.md` 写明缺口，不得为凑数编造术语。

5. 向调用方汇报：收录术语数、待补证数、实际读取来源数、变更请求处理结果、限制与未完成项，并附 `summary.md` 核心内容。

## 3. 引擎如何处理三类任务

### C01 旧表审计
- 保留旧表稳定 ID；相同归一化中英文词形合并，保留最早 ID，其余记入 `merged_from` 与 `aliases`。
- 逐条用旧证据回查来源原文；引文无法逐字匹配、来源缺失或中英对应与原文并列表达不一致时，移入 `pending.json`。
- 原因严格使用：`missing`（未提供/缺来源）、`unread`（已登记但未读取）、`access_failed`（访问失败/未取得全文）、`concept_mismatch`（概念或中英对应不匹配）。
- 旧表边界标注为待核对且材料有明确依据时，补全边界并写入 `changes.json` 前后值。

### C02 材料建表
- 从来源卡和文本材料抽取「中文（English）」/「English（中文）」并列写法，也支持来源卡 JSON 结构化术语字段。
- 每条候选生成逐字短引证据（来源 ID、文件、行号、阅读范围）；同一来源的同一核心句复用证据并保留更长引文。
- 同一英文/中文词形合并，保留稳定 ID 并累计出现次数。
- brief 指定但材料找不到可核验原文的主题进入 `pending.json`（`missing`），不补造定义。

### C03 变更维护
- 先保留旧版本语义，再按 `change-requests.json` 逐条处理并记录 `request_id / action / outcome / rationale`。
- 支持：中英对应修正（记录 before/after）、重复词形合并（记录 merged_to 与 merged_from）、同论文不同入口去重（保留主来源，其余 `duplicate_of`，不重复计证据）、边界核对更新（记录 before/after 与新增证据）、新增术语（有逐字证据才收录，否则 pending）、访问受限说明（记录影响且不编造引文）。

## 4. 输出字段约定

- `terms.json` 每条：`id, zh, en, subfield, definition, boundary, aliases, evidence_ids, status, review_status, occurrences`，合并条目还含 `merged_from`。
- `pending.json` 每条：`id, zh, en, reason, occurrences, detail`，来自旧表的还含 `source_term_id`。
- `sources.json` 每条：`id, file, title, chars, lines, exists, read_scope, access_status, sha256`，重复入口含 `duplicate_of` / `alias_source_ids`。
- `evidence.json` 每条：`id, term_id, term_zh, term_en, source_id, file, line, quote, read_scope, verified, issue`。
- `changes.json`：`version, time, action, outcome, rationale, terms_added, pending_added`，按需附 `before/after/term_id/merged_to/request_id` 等。
- `run-log.json`：执行时间、输入/输出目录、文件数、案例类型、工具、未完成项。
- `result.json`：汇总 `terms/pending/sources/evidence/changes/run_log/audit/validation` 等，并补齐 `input.json` 声明的 `output_contract.required_fields` 别名；空列表保持为空列表，不用文字占位。

## 5. 人工复核与补证

1. 先处理 `pending.json`：`unread` → 补读登记来源；`access_failed` → 记录访问失败并维持待补证；`missing` → 补充来源材料；`concept_mismatch` → 核对原文并列表达或领域口径。
2. 人工新增或修订时同步更新 `terms.json`、`evidence.json`、`changes.json`，保留原始输出与修订记录，不覆盖旧版本证据。
3. 重新运行自检脚本，确认 ID 唯一、证据引用有效、原因词表合规、引文可逐字匹配。

## 6. 验证与限制

- `python scripts/selftest.py` 会在临时目录复跑 C01/C02/C03 并检查：C01 4 条收录 + 2 条待补证（concept_mismatch、missing）；C02 6 条目标术语全部有证据；C03 修正孔容英文对应、合并重复词形、去重来源入口、更新孔宽边界、回滞环因全文未取得进入 access_failed 待补证。
- 引文核验只证明文字在来源材料中逐字存在，不等同于学术真理核验；定义与领域适用性仍需人工复核。
- 自动抽取依赖中英并列写法或结构化术语字段；非并列表述需人工补证。
- 不联网、不伪造 DOI/作者/年份/引文；公开任务来源卡为自编教学示例卡，明确标注非论文原文。
