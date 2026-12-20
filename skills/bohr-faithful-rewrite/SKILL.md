---
name: bohr-faithful-rewrite
description: 对科研稿件中已圈定的 AI 式表达（编号 E01… 或高亮段）做保真改写：在编辑目标内删套话、拆长句、降拔高，把段落改成可直接替换的成稿，同时用确定性规则保护数字、引文、否定、限定词与条件从句，并输出逐段保真核对表。当用户说"把这段 AI 味的写法改好""只要改圈出来的编号段落""改得顺一点但别丢事实"时使用。
---

# 保真改写 Skill（AI 特征如何改得更好）

## 0. 平台运行协议（评测时照这一节做，先做完再回答）

评测时输入在 `/input`：`/input/case.json`（含 case_id 与 output_contract）+ `/input/task.md` + `/input/materials/`
下含编辑要求的完整原稿 Word（编号 E01… 或黄色高亮标出目标段）。**最终结果必须写进 `/app/output/result.json`**。
Skill 一般装在 `/skills/weekly-skill`，先 `cd` 过去，一条命令跑完：

```
python scripts/run_case.py --case /input/case.json --out /app/output
```

脚本会自动做：读 docx（标准库解析 document.xml，失败退回 python-docx；也可读 md/txt）→ 仅定位编号/高亮目标段 →
逐条套用规则（套话清理 / 机械结构 / 拔高降调 / 冗余压缩 / 长句拆分）→ 每步先查被删片段是否含数字、引文、否定、
限定词、条件，命中则跳过 → 整段复核数字/引文/否定数量/限定词/条件一致，不一致或残句过短则整段回退原样 →
写 `revised.md`（逐段替换稿）、`fidelity_checklist.md`、`rewrites.csv`、`checklist.csv`、`report.md`、`validation.json`，
并把 `result.json` 按 output_contract 填好：`result.text` = 逐段替换稿 + 保真核对表，`rewrites` = 每段原文/改后/状态/规则，
`checklist` = 保真核对，`evidence` = 每条改动的规则与前后对比，`uncertainties` = 回退或保持原样的段及原因。

**回复必须包含**：(1) 每个编号段落的完整替换文本（可直接粘贴，不省略）；(2) 保真核对表（编号｜状态｜改动类型｜
数字/引文/否定/限定/条件是否一致｜说明）；(3) 保持原样的段落要写明理由，不得为了凑改动而改。只动编号段，未编号段落不输出。
`status` 不是 ok 时，说明原因与可人工接管的位置。

## 1. 判据

- **只改圈定段**：段落内有 `E01`…`E08` 编号或高亮 run 才进入输出；其余段落只读，不在结果里改写。
- **删的是纯修辞**：值得注意的是、众所周知、综上所述、随着……的不断发展、首先/其次、极大地、充分证明了……
  这些片段不含信息，删掉不伤命题。
- **护的是硬事实**：数字与单位、引文与归属、否定词（不/未/无/没有/非）、限定词（可能/提示/相关/有望…）、
  条件从句（在……条件下/当……时/如果）——任何改动碰到这些就跳过该片段。
- **改写要成句**：删后残句过短（汉字 < 12 或不足原句 45%）视为语义不完整，整段回退原样并在 uncertainties 登记。

## 2. 产物

`result.json`（契约字段见 §0）、`revised.md`、`fidelity_checklist.md`、`rewrites.csv`、`checklist.csv`、`report.md`、`validation.json`。

## 3. 本地自测

`python scripts/run_case.py --input-dir tests/_case --out out`（tests/_case 放一份含 E01… 的 md/docx 即可）。