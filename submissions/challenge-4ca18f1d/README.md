# bohr-glossary-builder

面向科研写作的中英专业术语库建设、审计与维护技能包。纯 Python 标准库实现，离线可复跑。

## 包内容

- `SKILL.md`：Agent 调用入口与操作规则。
- `SUBMISSION.md`：按赛题要求撰写的「好任务 / 好作品 / 好效果」说明。
- `scripts/build_glossary.py`：C01 旧表审计、C02 材料建表、C03 变更维护引擎。
- `scripts/validate_artifacts.py`：独立产物自检（文件、字段、ID 关联、原因词表、引文逐字匹配）。
- `scripts/selftest.py`：C01/C02/C03 端到端回归。
- `scripts/init_public_task.py`：重建冻结公开任务材料。
- `public-task/C01|C02|C03/`：提前冻结的公开任务输入（含 `input.json`、`brief.json`、旧表、来源索引、来源卡、变更请求）。
- `artifacts/C01_audit.result.json|summary.md`、`artifacts/C03_maintain.result.json|summary.md|changes.json`：C01/C03 公开任务的完整结构化结果、摘要与变更记录（result.json 内含 terms/pending/sources/evidence/run_log 等全部字段）；C02 的完整输出即包根目录同名文件。
- 包根目录的 `terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`：由 C02 公开建表任务实际运行得到的已积累术语表及其证据、待补证表和运行记录。
- `artifacts/selftest-report.json`：最近一次端到端自检结果。

## 快速开始

```bash
# 建表 / 审计 / 维护（自动识别 C01/C02/C03）
python scripts/build_glossary.py --input public-task/C02 --out /tmp/glossary_c02

# 独立自检
python scripts/validate_artifacts.py --out /tmp/glossary_c02 --input public-task/C02

# 三案端到端回归
python scripts/selftest.py
```

默认输入/输出路径兼容赛题约定：`--input /input --out /app/output`。

## 输出契约

每次运行都会写出：`terms.json`、`pending.json`、`sources.json`、`evidence.json`、`changes.json`、`run-log.json`、`summary.md`、`audit.json`、`validation.json`、`result.json`。

- `terms.json`：稳定 ID、中文、英文、子方向、简要定义、使用边界、别名、证据 ID、收录状态、复核状态。
- `pending.json`：待补证候选，原因严格使用 `missing / unread / access_failed / concept_mismatch`。
- `sources.json`：来源标识、文件、标题、读取范围、状态、重复入口映射。
- `evidence.json`：逐条原文短引、文件、行号、来源 ID、实际阅读范围、核验状态。
- `changes.json`：建表动作及 C03 每项变更的请求、动作、前后值、合并去向与依据。
- `run-log.json`、`summary.md`：运行条件、读取范围、缺口与限制。
- `result.json`：与各 JSON 文件一致的结构化总结果，并补齐输入 `input.json` 的 `output_contract` 字段。

## 已知限制

- 离线模式只使用输入目录中已提供的文本材料，不联网检索，不声称完成外部文献搜集。
- 自动抽取面向「中文（English）」/「English（中文）」并列写法、结构化来源卡字段及旧表条目；未并列给出的概念需要人工补证。
- 定义优先采用原文句子或来源卡原句，不做自由改写；领域适用性仍需人工复核。
- 本包所附公开任务来源卡为自编教学示例卡（非论文原文），用于冻结流程与可复现验证；不冒充期刊引文。
