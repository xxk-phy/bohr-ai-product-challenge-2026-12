# 提交说明：bohr-stats-interpret

好任务：面向"拿到实验/随访表格，要描述统计 + 组间检验 + 效应量 + 能看懂的解读"的科研数据分析场景。输入是含分组列和数值列的 csv/tsv，产出是带方法、统计量、自由度、p、效应量、置信区间和边界的统计报告。不处理：实验方案设计、样本量估算、论文写作。

好作品：SKILL.md 写明平台运行协议与方法选择口径；scripts/core_stats.py 纯标准库实现描述统计、偏度、IQR/|z| 异常标记、Brown-Forsythe 方差齐性、Student/Welch t、Mann-Whitney U、单因素 ANOVA、Cohen's d/Hedges g 与 t 分布置信区间（正则化不完全 Beta）；scripts/run_case.py 读 case.json、组织报告与 result.json；scripts/platform_io.py 做契约字段映射。

好效果：用合成 11 行（含 1 条重复行、2 个缺失、分组 control/treat）的 panel 模拟评测布局跑通：识别重复行并去重、3 个变量各出检验（BMI p=0.00079 d=-3.31；CRP p=1e-05 d=-5.60；年龄 p=0.187 不显著）、validation passed。限制：只支持两组/多组独立样本与 2–6 水平分组列；配对设计与重复测量需人工处理并在 uncertainties 注明。