# 第 8 步（机制升级 + 学习型路由 + 三随机种子统计严谨性验证）阶段性存档

- **存档时间**：2026-11-29 15:14（后台任务 `task-1918` 持续运行不中断，当前 `10/12` 已完成）
- **升级模块**（全库 `57/57` 单元测试通过）：
  - `src/evolution/selector.py`：新增零泄漏特征条件核加权经验贝叶斯期望效用路由器 `LearnedWorkflowSelector` 与静态特征提取 `extract_defect_feature_vector`
  - `src/evolution/generalization.py`：`evaluate_heldout_generalization` 支持学习型路由对比与 `train_features` 零交集泄漏拦截
  - `src/evolution/operators.py` & `src/evaluation/feedback_provider.py`：修复单题 pytest/stderr 原文泄漏，为 `unit_test` / `regression_test` 补齐 `change_model`，并为 `max_tokens <= 1024` 节点自动优先触发 `adjust_budget`
  - `src/evolution/metrics.py`：新增 `summarize_multiseed_metric`、`cliffs_delta`、`wilcoxon_signed_rank_test`、`mcnemar_exact_test`
  - `src/dataset/f2p_patch_evaluator.py`：修复 P0 跨机隐患（B-7），不存在的 `python_executable` 自动平滑回退至 `BUGFIXMAS_REPO_PYTHON` / `sys.executable` / `.lazy_envs`

---

## 一、实验 8A（已完成）：学习型路由器 v2 vs 原规则启发式 v1 零泄漏同档案消融

### 1.1 `Unseen Holdout-24`（冻结第 7 步跨四仓库档案）

| 进化档案 | 静态最优 `StaticBest` | 旧规则启发式 `Heuristic_v1` | `Learned_v2 (Adaptive)` | `Learned_v2 (HighRel)` |
| :--- | :---: | :---: | :---: | :---: |
| **Group D** | `18/24 (75.0%) @ 3443` | `13/24 (54.2%) @ 2162` | `16/24 (66.7%) @ 3086` (+12.5pp vs v1) | `16/24 (66.7%) @ 3202` |
| **Group H** | `13/24 (54.2%) @ 3992` | `9/24 (37.5%) @ 2476` | `11/24 (45.8%) @ 3190` (+8.3pp vs v1) | **`14/24 (58.3%) @ 3787`** *(严格帕累托支配 `StaticBest`：+4.1pp 且省 -5.1%；较 v1 +20.8pp)* |
| **Group H_meta** | `13/24 (54.2%) @ 3488` | `8/24 (33.3%) @ 2139` | `11/24 (45.8%) @ 2826` (+12.5pp vs v1) | `12/24 (50.0%) @ 3283` (+16.7pp vs v1) |

### 1.2 `Unseen Hist-Holdout-10`（冻结第 6 步官方历史档案，0 次新 API）

| 进化档案 | 静态最优 `StaticBest` | 旧规则启发式 `Heuristic_v1` | `Learned_v2 (Adaptive)` | `Learned_v2 (HighRel)` |
| :--- | :---: | :---: | :---: | :---: |
| **Group D** | `3/10 @ 5468` | `1/10 @ 1198` | `3/10 (30.0%) @ 4901` (-10.4% tok) | `3/10 @ 5468` |
| **Group H** | `5/10 @ 3665` | `1/10 @ 1198` | `5/10 (50.0%) @ 3665` *(Eco: `5/10 @ 3418`)* | `5/10 @ 3665` |
| **Group H_meta** | `4/10 @ 4731` | `1/10 @ 1198` | **`6/10 (60.0%) @ 4248`** *(超 `StaticBest` +20.0pp 且省 -10.2% tok)* | `5/10 (50.0%) @ 4443` |

---

## 二、实验 8B（进行中，`10/12` 已落盘）：官方 SWE-bench Lite 历史真题 3 独立种子统计实验

| 种子 | Group C (`HV` / 闭卷) | Group D (`HV` / 闭卷) | Group G_rand (`HV` / 闭卷) | Group H (`HV` / 闭卷) |
| :---: | :---: | :---: | :---: | :---: |
| **42** | `0.4505` / `3/10 @ 4995` | `0.5264` / `1/10 @ 5313` | `0.5317` / `3/10 @ 1134` | **`0.5478` / `5/10 @ 3379`** |
| **100** | `0.4377` / `4/10 @ 3763` | `0.4191` / `3/10 @ 1402` | **`0.6222` / `6/10 @ 3673`** | `0.3925` / `5/10 @ 3780` *(Adp `4/10`)* |
| **2025** | `0.4033` / `1/10 @ 5313` | `0.5264` / `1/10 @ 5313` | ⏳ 收尾中 | ⏳ 待运行 |

---

## 三、待补清单（实验 8B / 8C 跑完后自动收官）
1. 补齐 `seed=2025` 最后两组（`G_rand` & `H`），生成 `exp8b_multiseed_hist10_summary.json`（含 `Mean ± Std`、Cliff's δ、Wilcoxon 与 30 题次合并 McNemar）与 `exp8b_multiseed_hist10_pareto.svg`；
2. 衔接实验 8C（64 题大样本 v2 复测 `D_v2 vs H_v2`, `pop=6, gen=3, seed=100`）；
3. 同步更新 `docs/results/README.md`、`docs/results/phase5_full_report.md`、`docs/final_results_for_application.md`、`docs/limitations_and_future_roadmap.md` 并产出最终全量备份与正式提交。

断点续跑命令（如遇中断自动跳过已完成种子）：
```bash
/home/eternity/ai_projects/BugFixMAS/scripts/run_unified.sh scripts/run_step8_rigor_experiments.py --step exp8b_multiseed_hist10 --seeds 42 100 2025 --pop-size 6 --generations 3
```
