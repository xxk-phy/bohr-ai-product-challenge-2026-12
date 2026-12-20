# bohr-doc-parser

版式感知的科研 PDF/DOCX 解析 Skill：把论文拆成带页码与区块定位的正文、章节层级与表格行列。

## 安装

```
pip install pymupdf python-docx
```

## 用法

```
python scripts/run_case.py --input-dir /input --out /output
python scripts/run_case.py --files paper.pdf --out /output
```

产物：`structure.md`（阅读顺序正文，带 `[p3 b12 heading]` 定位符）、`blocks.json`（全量块表）、`tables.md`（表格还原）、`evidence.csv`（逐块证据）、`result.json`（汇总与不确定项）、`validation.json`（自检）。

## 自检

```
python tests/make_sample.py s.pdf
python scripts/run_case.py --files s.pdf --out out
```

预期：p1 判 2 栏，页眉页脚被剔除，表格以 `p2t1` 内联，正文无粘连词，validation 通过。

## 目录

```
SKILL.md              Agent 调用契约与判据阈值
SUBMISSION.md         提交说明（任务/作品/效果）
scripts/core_layout.py 版式核心
scripts/run_case.py    案例入口
tests/make_sample.py   合成双栏样本生成器
examples/sample_run/   样例运行输出
```

## 限制

- 公式按文本层原样保留，不做 LaTeX 重排。
- 扫描件不 OCR，只标注 `no_text_pages`。
- 无框线表格可能漏检，此时不臆造行列。
- 单文件默认解析前 200 页。