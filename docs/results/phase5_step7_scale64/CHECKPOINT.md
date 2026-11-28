# 第 7 步（64 题跨四仓库三层复杂度）阶段性存档

- 存档时间：2026-11-29 00:32（实验仍在运行，Holdout-24 闭卷泛化评测进行中）
- 实验命令：`scripts/run_phase5_experiments.py --step step7_scale64 --pop-size 6 --generations 2 --smoke-test-size 8 --smoke-min-progress 0.48`
- 当前状态：`step7_scale64_partial.json` → `status = completed_train40_H_meta`（缓存 2316 命中 / 1484 未命中）
- 题库：64 题 = requests 13 + sqlfluff 13 + astropy 13 + sympy 25；Train-40 / Holdout-24 零交集

## STEP 7.1 静态基线（Train-40 → Holdout-24）

| 组 | Train-40 | Holdout-24 |
|---|---|---|
| Group A 单智能体 | 25/40 = 62.5% @ 1313.7 tok | 5/24 = 20.8% @ 1253.5 tok |
| Group B 2 阶段 | 24/40 = 60.0% @ 3947.8 tok | 9/24 = 37.5% @ 3985.5 tok |
| Group B 4 阶段 | 24/40 = 60.0% @ 4446.5 tok | 11/24 = 45.8% @ 4903.6 tok |
| Group B 5 阶段 | 24/40 = 60.0% @ 7201.8 tok | 12/24 = 50.0% @ 7324.2 tok |
| Seed_FlagshipMax | 20/40 = 50.0% @ 4525.1 tok | 12/24 = 50.0% @ 4551.0 tok |

## STEP 7.2 Train-40 进化对照（pop=6, gen=2）

| 组 | deployed_HV | 前沿解数 | 最高修复率 | 最低 Token | 系统 Token | 耗时 |
|---|---|---|---|---|---|---|
| Group C 单目标标量 | 0.5614 | 1 | 65.0% | 1363.0 | 2,021,135 | 3863 s |
| Group D 同质 NSGA-II | 0.7110 | 3 | 87.5% | 1313.7 | 2,403,115 | 2291 s |
| Group H 异构协同进化 | 0.6974 | 6 | 85.0% | 1313.7 | 2,157,524 | 3531 s |
| Group H_meta 元搜索 | 0.6651 | 5 | 80.0% | 1313.7 | 2,074,852（meta=522） | 2242 s |

要点：Group C 搜索中出现过 80% 的个体，但标量奖励最终坍缩到低成本单节点解（单解前沿）；多目标组同时保留高准确率端和低成本端。

## 待补（实验完成后）

- STEP 7.3 Unseen Holdout-24 闭卷泛化（by_repo / by_layer）
- `step7_scale64_summary.json` 与 `generalization_holdout24_cross_repo.svg`
