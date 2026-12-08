# Stage 4 主线闭环报告：外层 NSGA-II × 内层 Build 2 交互基座与静态 `ALWAYS_CUR` 收敛算子混合前沿

> 生成时间：`2026-12-06T04:53:35.662221+00:00` | 通道：100% DashScope (`OPENAI_API_KEY`) | `schema.py` SHA-256 校验通过（0 字节修改）

## 1. 实验设计（零泄漏 Train-12 -> Unseen Holdout-20）

- **训练集 (`Train-12`)**：严格取自 `NATIVE_HIST_TRAIN_20_IDS`（四仓分层：`sympy 4 + astropy 3 + requests 3 + sqlfluff 2`）。
- **盲测留出集 (`Holdout-20`)**：严格取自 `NATIVE_HIST_HOLDOUT_35_IDS`（四仓分层：`sympy 11 + requests 4 + sqlfluff 4 + astropy 1`，与训练集交集为 0）。
- **外层进化算子**：新增可逆变异算子 `TOGGLE_INTERACTIVE_BACKEND`（静态 DAG <-> Build 2 交互执行基座）与 `TOGGLE_CONVERGENCE_GUARD`（`FREE` <-> 静态 `ALWAYS_CUR` 有界 `K=5` 收敛微循环），`max_tokens` 连续映射至交互步数帽 `[12, 15, 18, 20]`，直接沿真实 USD 成本轴 (`cost_metric="usd"`) 优化 `(resolved_rate, avg_usd)`。
- **缓存与开销**：严格写入独立目录 `outputs/stage4_hybrid_frontier/`（零触碰历史 `phase5_eval_cache.json`）；本次新增真实评测花费 **`$2.2353`**（命中缓存 0 次，新跑 280 次）。

## 2. 核心量化结论（Unseen Holdout-20 一次性闭卷）

- **2D Hypervolume (`ref_err=1.0`, `ref_cost=$0.02911`)**:
  - 混合进化前沿 (Hybrid NSGA-II) vs 纯静态工作流前沿：**`HV = 0.018941` vs `0.015583`**，`ΔHV = +0.003358` (Bootstrap 95% CI `[-0.000058, +0.005902]`, one-sided `p = 0.0375`)。
  - 混合进化前沿 (含 `ALWAYS_CUR` + 进化预算) vs 静态 + Build 2 `FREE`：**`HV = 0.018941` vs `0.016978`**，`ΔHV = +0.001963` (95% CI `[-0.000768, +0.004647]`)。
- **静态 `ALWAYS_CUR` vs `FREE` 直接配对（Holdout-20）**：
  - `wf_build2_free_18`: **13/20 (65.0%)**, `$0.01516`/题
  - `wf_build2_cur_18`: **15/20 (75.0%)**, `$0.01214`/题
  - 对比：`ΔResolved = +10.00 pp`，成本变化 **`-19.92%`**（降本 `+19.92%`）。

## 3. 冻结候选工作流在 Train-12 与 Holdout-20 全景表

| 工作流 | 模式 | 修复模型 | Train-12 通过率 | Train-12 均价 | Holdout-20 通过率 | Holdout-20 均价 | Train Archive | Holdout Pareto |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `wf_static_2stage` | `static(localizer+repair)` | `Qwen3-8B` | 66.7% | `$0.00054` | **8/20 (40.0%)** | `$0.00060` | ✓ | **★** |
| `wf_static_3stage_tester` | `static(localizer+repair+tester)` | `Qwen3-8B` | 50.0% | `$0.00115` | **11/20 (55.0%)** | `$0.00125` | — | **★** |
| `evolved_4_static` | `static(localizer+repair)` | `DeepSeek-V4-Flash` | 75.0% | `$0.00176` | **11/20 (55.0%)** | `$0.00150` | ✓ | — |
| `wf_build2_cur_18` | `interactive_CUR(s=18)` | `Qwen3-8B` | 75.0% | `$0.00940` | **15/20 (75.0%)** | `$0.01214` | ✓ | **★** |
| `wf_build2_free_18` | `interactive_FREE(s=18)` | `Qwen3-8B` | 83.3% | `$0.01307` | **13/20 (65.0%)** | `$0.01516` | ✓ | — |

## 4. 三档硬成本帽胜者（严格按 Train-12 成本筛选，防泄漏）

| 成本档位 | 硬成本帽 | Train-12 选中工作流 | 模式 | Train 通过率 | Holdout-20 通过率 | Holdout-20 均价 |
| :--- | :---: | :--- | :--- | :---: | :---: | :---: |
| `low` | `<= $0.0020` | `evolved_4_static` | `static(localizer+repair)` | 75.0% | **11/20 (55.0%)** | `$0.00150` |
| `mid` | `<= $0.0120` | `evolved_4_static` | `static(localizer+repair)` | 75.0% | **11/20 (55.0%)** | `$0.00150` |
| `high` | `<= $0.0250` | `wf_build2_free_18` | `interactive_FREE(s=18)` | 83.3% | **13/20 (65.0%)** | `$0.01516` |

## 5. Holdout-20 二维 Pareto 前沿图

![Stage 4 Hybrid Pareto Frontier](./hybrid_pareto_frontier.svg)

## 6. 进化轨迹（Train-12）

| 代数 | 新评估个体 | Archive 大小 | 新入档 | 最高通过率 | 最低成本 (micro-USD) |
| :---: | :---: | :---: | :---: | :---: | :---: |
| Gen 0 | 5 | 3 | 5 | 83.3% | 538.0 |
| Gen 1 | 5 | 4 | 1 | 83.3% | 538.0 |
| Gen 2 | 5 | 4 | 0 | 83.3% | 538.0 |
