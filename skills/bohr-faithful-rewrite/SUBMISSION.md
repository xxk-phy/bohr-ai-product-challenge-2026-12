# 提交说明：bohr-faithful-rewrite

好任务：面向"编辑已圈定 AI 式表达、需要可直接替换成稿"的科研改写场景。输入是带编号/高亮目标段的 Word 原稿，期望产出是逐段替换稿 + 保真核对表。不处理：未编号段落的润色、数据或引文的补写、需要新增论证的扩写。

好作品：入口 SKILL.md 说明平台运行协议与判据；scripts/core_rewrite.py 负责读 docx（标准库 zip+XML 解析，退回 python-docx）、定位目标、规则改写与保真复核；rules/rewrite_rules.json 收录 48 条套话/机械结构/拔高/冗余压缩/长句拆分规则；scripts/run_case.py 组装 result.json 与各类表格产物；scripts/platform_io.py 做契约字段映射。

好效果：用合成 docx（6 个编号段 + 1 个未编号段）实测：定位 6 个目标，5 段改写、1 段（删后残句过短）回退原样并登记待复核，未编号段落未被改动；数字 (n=120 / 2020—2024 / 95%)、引文 (Smith et al., 2023)、限定词（可能）全部保留，validation passed。限制：只做确定性短语级改写，不能像大模型那样重组句式；遇到需要语义重排的段落会保持原样并列入 uncertainties。