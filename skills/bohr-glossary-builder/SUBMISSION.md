# 提交说明：bohr-glossary-builder

好任务：面向「专业领域中英术语库建设」——给定一个领域/子方向的文献材料与建表目标，输出可持续维护的中英术语库：terms.json（稳定 ID、中英文、子方向、简要定义、使用边界、别名、证据 ID、收录状态）、pending.json（待补证+原因）、sources.json、evidence.json（逐字短引+文件+行号+阅读范围）、changes.json、run-log.json、summary.md。不处理非文本材料（未转换的二进制）与无原文依据的造词。

好作品：入口 scripts/build_glossary.py 纯标准库确定性实现；SKILL.md 写明四步流程、字段约定、人工补证流程与限制。脚本扫描 /input 文本文件→登记来源→正则抽取「中文（English）」与「English（中文）」并列写法→同 (中文, 英文) 合并计数→每条命中生成 evidence（file:line+原文短引）→有证据进 terms、无证据进 pending→写 changes/run-log/summary→result.json 并入 case_id 与 output_contract 字段。不编造：无原文不进 terms。

好效果：本地合成样例（多孔材料氮气吸附领域 3 文件）实测：抽到 6 条术语（比表面积 BET specific surface area、孔隙率 porosity、吸附等温线 adsorption isotherm、孔径分布 pore size distribution、微孔 micropore、介孔 mesopore），6 条 evidence 逐条带 file:line 与原文，sources 3，pending 0，summary/result.json 全部生成；空样例时 terms=0、不编造、summary 写明缺口。限制：仅识别括号并列与表格两列写法，同义异名需人工合并（记 aliases）。