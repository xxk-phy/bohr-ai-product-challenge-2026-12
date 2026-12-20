# 提交说明：bohr-anomaly-explain

好任务：面向"一轮实验跑完，手上是读数表，要回答趋势、哪个点异常、可能原因、下一步复核什么"的实验结果解释场景。输入是含样本/批次/通道/时间点与数值读数的 csv/tsv，产出是带行号与阈值的解释报告。不处理：实验方案的从零设计、统计建模与假设检验、论文写作。

好作品：SKILL.md 写明平台运行协议与阈值口径；scripts/core_anomaly.py 纯标准库实现趋势拟合、稳健 z（中位数/MAD）、对照 SD 偏离、原因候选排序（支持+排除证据）、复核步骤与后续建议生成；scripts/run_case.py 读 case.json 并写 result.json 与报告/CSV；scripts/platform_io.py 做契约字段映射。

好效果：用合成 12 行生长曲线（od600/viability × 对照/处理 × B1/B2 批 × 0/6/12 时间点，含 1 个 10 倍录入异常 S10）跑通：定位 5 个异常点，S10 被排为"录入或单位错误（强）"，报告含趋势斜率、最大跳变、逐条复核步骤，validation passed。限制：样本量小（n<10）时 MAD 不稳定；未识别到时间列/对照列时对应分析跳过并写入 uncertainties。