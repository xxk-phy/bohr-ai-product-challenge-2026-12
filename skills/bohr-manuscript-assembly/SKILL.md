---
name: bohr-manuscript-assembly
description: 学术论文写作（材料→可追溯章节稿）：把分散的实验记录、表格与文献条目按 摘要/引言/方法/结果/讨论/结论/数据可得性/参考文献 组装成可继续编辑的稿件初稿，每段带来源定位（F 编号 + file:line），每个数字进事实登记表，文献只列材料中真实提供的条目，缺材料的章节显式标注【缺材料】而不编造。当用户说"根据这些材料帮我起一份论文初稿""把实验记录和文献整理成手稿""每句话都要能指回材料"时使用。
---

# 学术论文写作：材料→可追溯章节稿 Skill

## 0. 平台运行协议（评测时照这一节做，先做完再回答）

评测时输入在 `/input`：`/input/case.json`（含 case_id 与 output_contract）+ `/input/task.md` + `/input/materials/`
下的实验记录、数据表、文献条目等文本材料。**最终结果必须写进 `/app/output/result.json`**。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动做：读全部文本材料（md/txt/csv/tsv）→ 按标题/关键词把段落归入 8 个章节 → 每段登记事实编号 F001… 并记录
来源 file:line 与其中的数字 → 组装 `manuscript.md`（逐段带 `<!-- Fxxx | file:line -->` 来源标记；缺材料的章节写
【缺材料：…待作者补充】，不编造）→ 抽取参考文献条目 → 一致性检查（摘要数字是否都在结果段出现、引用条目数、带来源
标记的段数）→ 写 `fact_map.csv`、`references.csv`、`validation.json`，并把 `result.json` 按 output_contract 填好：
`result.text` = 稿件全文，`facts` = 事实登记表，`references` = 文献条目，`gaps` = 缺材料清单，`evidence` = 每段来源定位，
`uncertainties` = 待核清单。

**回复必须包含**：(1) 完整稿件（8 个章节标题齐全，缺的章节保留【缺材料】标注）；(2) 事实登记表（F 编号→来源→数字）；
(3) 缺材料与待核清单。不得编造数据、文献或未提供的章节。`status` 不是 ok 时说明原因与可人工接管位置。

## 1. 口径

- **写得实**：正文只来自材料原文，不改数字、不改单位、不把相关写成因果。
- **引得对**：参考文献只列材料中给出（含年份/DOI 等特征）的条目；没有就标缺，不补造。
- **全得起来**：8 个章节标题必须齐全，空的显式标注。
- **改得动**：Markdown 章节层级 + 来源注释，作者可直接继续编辑并逐条回溯。

## 2. 产物

`result.json`、`manuscript.md`、`fact_map.csv`、`references.csv`、`validation.json`。

## 3. 本地自测

`python scripts/run_case.py --input-dir tests/_case --out out`（tests/_case 放 notes.md 即可）。