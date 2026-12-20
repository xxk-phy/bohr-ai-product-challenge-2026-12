# 提交说明：bohr-clean-pipeline

好任务：面向科研宽表进入分析前的清洗环节——缺失值分级、异常值判定、近似重复去重、单位/编码无损换算、数据质量报告五类处理一次做对且可复核。不处理统计建模与假设检验、图表美化、实验方案设计。

好作品：SKILL.md 写明平台运行协议与五类处理口径；scripts/core_clean.py 实现字段映射、缺失分级、物理上下限异常标记、主键去重、单位换算与规则表加载；rules/rules.json 是外置的字段规则（别名、目标单位、物理限、主键、缺失 token）；scripts/run_case.py 按 /input/case.json 读材料、写 result.json 与全部 CSV/MD 产物；scripts/platform_io.py 做契约字段映射。

好效果：用含 6 行合成 panel（单位混写、-999 缺失、大小写重复）的模拟评测布局跑通：输出 rows=6、changes=15、pending=6、validation passed，报告数字由清洗后表复算。限制：不插补缺失、不剔除异常（只标记待人工确认）；未内置的数据字典字段需在 rules 中补充别名。