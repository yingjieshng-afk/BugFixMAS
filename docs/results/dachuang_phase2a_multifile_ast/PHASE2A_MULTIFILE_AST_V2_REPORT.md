# 大创 Phase 2A 报告：83 题多文件缺陷第 1/2 层离线诊断与跨文件 AST v2 升级

- **生成时间 (UTC)**：`2026-12-21T17:03:48.873732+00:00`（耗时 `93.82s`，¥0 API）
- **Dev / Test 严格隔离**：AST v2 启发式全部基于 `Dev (MultiFile-Local-33 + 4 HB1 Verified)` 开发；`MultiFile-Verified-Clean-46`（46 题跨 10 仓，SHA-256 = `8f0cf4894881d2b1be1fc33a1f003f158e6c41ec15f9eafc99a5ffa1678e3273`）全程未参与任何调参。
- **67 → 50 样本溯源说明**：From 500 official SWE-bench_Verified tasks, excluding Dev-99 and SWE-bench_Lite-300 yields 67 eligible 2-4 prod-file tasks across 10 repos. All 36 non-Django tasks across 9 repos were retained intact, plus top 14 Django tasks sorted deterministically by (-n_prod_files, instance_id), excluding 17 excess Django tasks to preserve 10-repo diversity.

## 一、盲测独立测试集 `MultiFile-Verified-Clean-46`（`N=46`，零调参，主离线结果）

| 方法 | 次要文件 `Recall@3` | 次要文件 `Recall@5` | 任务命中 `Any@3` | 全多文件覆盖 `Full@3` | 全覆盖 `Full@5` | L2 依赖边召回@3 | L2 依赖边精度@3 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `SingleFile_Flat` | `0.00%` | `0.00%` | `0/46` | `0/46` | `0/46` | `0.00%` | `—` |
| `PathLexical_Baseline` | **`16.90%`** | **`22.54%`** | `11/46` (23.9%) | `8/46` | `9/46` | `0.00%` | `0.00%` |
| `CrossFile_AST_v1` | **`35.21%`** | **`46.48%`** | `24/46` (52.2%) | `13/46` | `15/46` | `35.21%` | `19.84%` |
| **`CrossFile_AST_v2`** | **`38.03%`** | **`47.89%`** | `24/46` (52.2%) | `14/46` | `16/46` | `38.03%` | `20.00%` |
- **盲测 `Clean-46` 配对 McNemar (`Any@3`)**：`AST v2 vs Lexical` = `16:3` (`Δ=+28.26 pp`, **`p=0.004425`**)；`AST v2 vs AST v1` = `5:5` (`Δ=+0.00 pp`, **`p=1.000000`**)。

## 二、Dev 开发集 `MultiFile-Local-33`（`N=33`）与 83 题全量汇总

| 数据集 | `Lexical Recall@3` | `AST v1 Recall@3` | **`AST v2 Recall@3`** | `AST v1 Recall@5` | **`AST v2 Recall@5`** | `v2 vs v1 (Any@3)` McNemar |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `DEV Local-33` (`N=33`) | `26.19%` | `33.33%` | **`40.48%`** | `42.86%` | **`52.38%`** | `5:2` (`p=0.45312`) |
| `BLIND TEST Clean-46` (`N=46`) | `16.90%` | `35.21%` | **`38.03%`** | `46.48%` | **`47.89%`** | `5:5` (`p=1.00000`) |
| `Combined All-83` (`N=83`) | `21.19%` | `34.75%` | **`38.98%`** | `44.92%` | **`49.15%`** | `10:7` (`p=0.629059`) |

## 三、G2 离线达标审计结论：**`PASS`**
