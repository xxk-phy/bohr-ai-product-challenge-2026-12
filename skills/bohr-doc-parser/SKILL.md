---
name: bohr-doc-parser
description: 版式感知的科研 PDF/DOCX 解析。把论文拆成带页码与区块定位的正文、章节层级、表格行列；修正双栏阅读顺序、剔除页眉页脚、合并行末断词；扫描件如实标注无文本层不臆测。当用户说"解析这篇 PDF""把论文正文和表格抽出来""双栏顺序乱了""表格行列对不上""核对页码定位"时使用。
---

# 文献文档解析 Skill

## 0. 平台运行协议（评测时照这一节做）

评测时输入是 `/input/case.json`（同目录有 `task.md`，PDF/DOCX 在 `/input` 或 `/input/materials/` 下），
最终结果必须落在 `/app/output/result.json`（含 case_id 与 case.json 里 output_contract 的全部字段）。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，再一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动：读 case.json 的 case_id / output_contract / 材料路径 → 解析每一份 PDF/DOCX →
写 `structure.md`（阅读顺序正文，带 `[p<页> b<块>]` 定位符）、`tables.md`、`evidence.csv`、
`blocks.json`、`validation.json`，并把 `result.json` 按 output_contract 填好（`result.text` = 整篇
structure.md，`evidence` = 定位符清单，`uncertainties` = 扫描页/无文本层等不确定项）。

跑完后，把 `structure.md` 的正文作为答复主体交给用户，并在末尾如实列出 `result.json` 里的
`uncertainties`（例如"第 3 页无文本层，疑扫描件，未臆测内容"）。若 `status` 不是 `ok`，说明原因与可人工接管的位置。
不要编造无文本层的文字，也不要把示例当正式结果。

## 1. 这个 Skill 解决什么

基础 Agent 读 PDF 常见四种坏结果：段落被拼成一句、双栏串栏、表格行列塌成一行、给不出页码。本 Skill 用**版式几何**（块坐标）而不是纯文本流来决定阅读顺序，并给每个输出单元挂一个可回溯定位符 `[p<页> b<块>]`，使"提得全 / 排得对 / 拆得清 / 核得回"四件事变成可检查的机械结果。

适用：学术论文、技术报告、扫描版论文的正文与结构抽取。
不适用：需要理解图表科学含义的问答、需要 OCR 的纯图像页（本 Skill 只如实标注，不猜）。

## 2. 调用方式（三步）

第一步，确认输入。输入可以是 `/input` 目录下的任意 PDF / DOCX / TXT，也可以显式指定：

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --files paper.pdf --out /output
python scripts/run_case.py --case case.json --out /output      # case.json 可含 files/references/materials
```

第二步，读六个产物（全部落在 `--out`）：

| 文件 | 内容 | 用途 |
|---|---|---|
| `structure.md` | 按阅读顺序重建的正文，每段前置 `[p3 b12 heading]`，表格原地内联为 Markdown | 给人读，或作为后续问答/翻译的干净底稿 |
| `blocks.json` | 每页全量块：页码、块号、bbox、栏号、阅读序号、类型 | 给程序读，或核查顺序 |
| `tables.md` | 每张表的行列还原（含页码与序号 `p2t1`） | 参数、结果比对 |
| `evidence.csv` | 逐块一行：file/page/block/order/col/kind/bbox/文本 | 核验时逐条指回原文 |
| `result.json` | 案例级汇总：文件数、页数、块数、表数、章节数、uncertainties | 交付物主索引 |
| `validation.json` | 自检：每块有定位符、块数一致、无空文本、正文非空 | 失败时直接看这里 |

第三步，读 `result.json` 的 `uncertainties`，把无法从文本层得到的内容（扫描页、加密页、缺表）原样写进答复，不要补写。

## 3. 判据与阈值（读结果时要能解释）

- **栏检测**：左右两半各有 ≥2 个块，且横跨中缝的块 ≤ 总数 1/6，判双栏。双栏时先左栏自上而下，再右栏自上而下；跨栏块（宽度 > 版心 60%）按 y 归位。
- **页眉页脚**：顶部 7.5% 内的一律剔除；底部 12% 内且为页码形态或 ≤10 字符的剔除。被剔除的内容保留在 `blocks.json` 的 `dropped_header_footer`，可复查。
- **行内拼接**：同块多行按空格连接；行末 `-` 视为断词，直接连字符合并；中文行之间不加空格。这一条直接决定"逐字一致"。
- **表格**：以 `find_tables` 的 bbox 为准，落在表内的散块从正文剔除，原位插入 `[p2 table p2t1]` 与 Markdown 表体，避免"表格被拆成三行正文"。
- **类型**：标题 / 章节标题 / 摘要 / 关键词 / 题注 / 脚注 / 参考文献 / 表格 / 段落，八类。章号正则按 `1`、`1.2`、`1.2.1` 三层。

## 4. 模型请求预算（Harbor 64 次）怎么分配

脚本本身零模型调用，跑一次即可。剩下的预算用在"机器判不准的地方"，建议：

1 次 跑 `run_case.py`，拿到 structure.md 与 result.json。
8 次 逐节检查标题层级：章号跳号、把正文首句误判成标题、把表题判成标题，各记一条修正。
4 次 抽 3 页核对"逐字一致"：拿 structure.md 段落与 PDF 原文对照，重点看公式符号、希腊字母、上下标。
2 次 核对表格：合并单元格、多层表头、跨页续表是否被拆成两张。
2 次 收尾：把上述修正写进答复的"已知限制"，并确认 uncertainties 已如实转述。

原则：**能用脚本算的不用模型猜，模型只做机器规则覆盖不到的结构判断**。

## 5. 异常与边界

| 情况 | 行为 |
|---|---|
| 扫描件 / 无文本层 | 页号进 `no_text_pages`，`uncertainties` 写"需 OCR"，正文留空，不生成伪文本 |
| 加密 PDF | `parse_pdf` 抛错 → 该文件记 `status: error`，其余文件继续 |
| 公式上下标 | 保留文本层原样（如 `Eg (eV)`），不重排为 LaTeX；公式编号随段落保留 |
| 表格无框线 | `find_tables` 可能漏检，则散块保留在正文，此时 tables.md 写"未检出"，不臆造行列 |
| 页数 > 200 | 默认截断到 200 页，`result.json` 注明截断，避免超时 |
| 中英混排 | 中文行间不加空格，英文加空格；两侧混排按相邻字符判断 |

## 6. 依赖

`pip install pymupdf python-docx`（PyMuPDF 用于 PDF，python-docx 仅在 DOCX 输入时需要）。无其他依赖，不联网，不读环境变量里的任何密钥。

## 7. 自检样例

`tests/make_sample.py` 生成一篇双栏 + 页眉页脚 + 表格 + 参考文献的合成论文，`python tests/make_sample.py s.pdf && python scripts/run_case.py --files s.pdf --out out` 应得到：p1 判 2 栏、页眉 "Journal of..." 与页脚 "Page 1" 被剔除、表格以 `p2t1` 内联、正文段落无粘连词。样例输出留在 `examples/sample_run/`。