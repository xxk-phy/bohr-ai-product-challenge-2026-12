# bohr-anomaly-explain

实验结果解释与异常分析 Skill 的本地调用与产物说明。

用法：
    python scripts/run_case.py --case /input/case.json --out /app/output

输入：/input/case.json 指向的 csv/tsv 读数表（样本、批次/通道、组别、时间点、数值列）。
产物：result.json、report.md、anomalies.csv、validation.json。

判据：趋势（斜率/首末变化/最大跳变/平台期）；异常 |稳健 z|≥3.5（中位数/MAD）；原因候选按强/中/弱排序并附排除证据；复核步骤指向具体行号与列。