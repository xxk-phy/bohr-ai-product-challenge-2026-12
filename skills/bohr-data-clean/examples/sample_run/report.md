# 清洗报告

输入 1 个文件、6 行；输出 6 行干净表、15 条变更、6 条待确认。

## 字段映射

- panel.csv：8 列已映射，未映射 无

## 变更（按规则）

- U001 ×1，例：panel.csv#r2 bandgap_eV 1550.0→1.55 eV（value_eV = value_meV * 0.001）
- U003 ×4，例：panel.csv#r1 temperature_K 100.0→373.15 K（value_K = value_C + 273.15）
- U004 ×1，例：panel.csv#r3 temperature_K 150.0→423.15 K（value_K = value_C + 273.15）
- U010 ×2，例：panel.csv#r2 thickness_nm 0.5→500.0 nm（value_nm = value_um * 1000）
- U011 ×1，例：panel.csv#r3 thickness_nm 1.2→1200.0 nm（value_nm = value_um * 1000）
- U012 ×1，例：panel.csv#r5 thickness_nm 2.0→2000000.0 nm（value_nm = value_mm * 1e6）
- U013 ×1，例：panel.csv#r1 time_s 30.0→1800.0 s（value_s = value_min * 60）
- U014 ×3，例：panel.csv#r3 time_s 1.0→3600.0 s（value_s = value_h * 3600）
- U016 ×1，例：panel.csv#r2 pce_pct 0.214→21.4 %（value_pct = value_fraction * 100）

## 待确认

- panel.csv#r4｜thickness_nm｜缺值｜原文「-」｜M001
- panel.csv#r5｜bandgap_eV｜无法解析为数值｜原文「abc」｜M003
- panel.csv#r5｜pce_pct｜越界：pce_pct 不在 [0.0, 47.6]｜原文「55 %」｜R002
- panel.csv#r5｜time_s｜越界：time_s 不在 [0.0, 10000000.0]｜原文「200000 h」｜R006
- panel.csv#r3,panel.csv#r6｜dedup｜同键异值，判重复实验或条件差异，需人工确认，不合并｜原文「1.48; 1.52」｜D002
- panel.csv#r1,panel.csv#r2｜dedup｜判重复记录，建议保留首行｜原文「1.55; 1.55」｜D001

## 去重

- 重复记录 1 组（同键同值，建议保留首行）
- 重复实验/条件差异 1 组（同键异值，不合并，已列 pending）