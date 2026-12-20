# 提交说明：bohr-manuscript-assembly

好任务：面向"手上有实验记录、数据表和文献条目，要起一份可继续编辑、每句可回溯来源的论文初稿"的写作场景。输入是 md/txt/csv 材料，产出是 8 章节齐全、逐段带来源定位的 manuscript.md 与事实登记表。不处理：无材料依据的扩写、文献检索与补造、统计重算。

好作品：SKILL.md 写明平台运行协议与四项口径（写得实/引得对/全得起来/改得动）；scripts/core_assemble.py 纯标准库实现材料读取（含 csv 行转文本）、章节归类、事实编号与数字登记、稿件组装、一致性检查；scripts/run_case.py 读 case.json 并写 result.json/manuscript.md/fact_map.csv/references.csv；scripts/platform_io.py 做契约字段映射。

好效果：用合成 notes.md（4 条事实 + 1 条文献）跑通：归入方法 2 段、结果 2 段、参考文献 1 条，其余 5 个章节显式标注【缺材料】，逐段带 F 编号与 file:line 标记，validation passed、status ok。限制：章节归类是关键词启发式，跨学科模板需要人工微调；不生成摘要（材料没有摘要时只标注缺材料）。