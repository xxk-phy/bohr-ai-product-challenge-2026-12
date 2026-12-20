# 覆盖率与遗漏分析报告

- 案例：`cov_demo_001`　状态：**partial**
- 分母：参考集冻结 6 条（原始 6 条，去重 0 条，版本 ccc94047f847）
- 分子：命中 3 条　覆盖率 **0.5**　遗漏 3 条（灰区 0 条未计入）

## 遗漏归因

| 类别 | 条数 | 处置 |
|---|---|---|
| time_window | 1 | 放宽时间窗后重跑 |
| source_not_indexed | 1 | 补检索该库或换索引源 |
| query_term_gap | 1 | 补同义表达/主题词 |

## 补检

- 第 1 轮 `supp-r1`：新增术语 arpes / early / insulator / ions / models / optics，回收 0 条，边际收益 0.0，判定 stop
- 语料内补不回来的：3 条（需回数据源层）

## 复算方式

`coverage = n_hit / n_ref_frozen`，两个数字都在 `coverage.json` 与 `hit_matrix.csv` 里；每行命中都带 `rid` 与 `source`，可回到语料里的原始记录。
