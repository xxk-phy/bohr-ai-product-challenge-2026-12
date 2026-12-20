# bohr-stats-interpret

统计分析与结果解读 Skill 的本地调用与产物说明。

用法：
    python scripts/run_case.py --case /input/case.json --out /app/output

输入：/input/case.json 指向的 csv/tsv 数据表（自动识别 2–6 水平分组列，可用 --group 指定）。
产物：result.json、report.md、descriptives.csv、tests.json、validation.json。

方法：偏度筛查正态性 → Brown-Forsythe 方差齐性 → Student/Welch t 或 Mann-Whitney U；多组 ANOVA + eta² + Bonferroni 两两 Welch；效应量 Cohen's d / Hedges g 与 95% CI。