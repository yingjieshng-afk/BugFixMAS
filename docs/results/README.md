# BugFixMAS 真机实验结果与帕累托图表归档索引（`docs/results/`）

> **说明**：由于仓库 `.gitignore` 默认忽略运行态输出与大体量日志缓存目录 `outputs/`，为便于团队成员同步审阅、核对实测指标以及直接引用矢量图撰写立项申报书与论文，本目录集中归档了全部经真机验证的核心实验汇总（`.json`）、分析报告（`.md`）、进化最优工作流配置（`.yaml`）及帕累托前沿对比矢量图（`.svg`），总计约 `400 KB`（不含任何 API Key 或运行缓存）。

---

## 一、目录结构与《研究与实施指南（1.1）》映射总表

| 归档子目录 / 文件 | 对应指南实验组与验收标准 | 核心真机指标摘要 | 关键文件入口 |
| :--- | :--- | :--- | :--- |
| [`smoke/`](./smoke/) | **第 3–4 月**：隔离沙箱与确定性黄金补丁门禁 | 4 仓库 20 题 (`20/20`) + 官方 SWE-bench Lite 历史 20 题 (`10/10` + `10/10`) 黄金补丁确定性闭环 **40/40 (100%)** 全通过 | [`f2p_smoke_20tasks.json`](./smoke/f2p_smoke_20tasks.json)<br>[`swebench_hist_smoke_10.json`](./smoke/swebench_hist_smoke_10.json)<br>[`swebench_hist_holdout_smoke_10.json`](./phase5_step6_full_8groups/swebench_hist_holdout_smoke_10.json) |
| [`pareto_front_12tasks/`](./pareto_front_12tasks/) | **第 6–8 月**：12 题跨 4 仓库多目标进化验证 | 演化出 `wf_minimal_2stage__g0004` 达 **`100%` (12/12) @ `2959.2 tok`**，较 4 阶段基线省 `-22.4%` Token | [`report_12tasks.md`](./pareto_front_12tasks/report_12tasks.md)<br>[`evolution_summary.json`](./pareto_front_12tasks/evolution_summary.json) |
| [`pareto_front_20tasks/`](./pareto_front_20tasks/) | **Group B vs H**：4 仓库 20 题全量进化实测（含多文件/跨函数题） | 演化出 `wf_minimal_2stage__g0003` 达 **`95.0%` (19/20) @ `2922.1 tok`**（较 4/5 阶段流 **`+5.0pp`**，省 **`-24.2%` / `-48.7%`** Token），120 次评测 0 补丁崩溃 | [`report_20tasks.md`](./pareto_front_20tasks/report_20tasks.md)<br>[`evolution_summary.json`](./pareto_front_20tasks/evolution_summary.json)<br>[`wf_minimal_2stage__g0003.yaml`](./pareto_front_20tasks/wf_minimal_2stage__g0003.yaml) |
| [`ablation_groups_hard8/`](./ablation_groups_hard8/) | **Group C / D / G_rand / H**：8 道高难耦合题正式四组消融（验收标准 2/3/4/6） | **Group H** 取得最高 **`HV = 0.75535`**（较属性交叉 C/D `+4.9%`）、最高修复率 **`100%` (8/8)**，系统总 Token 全场最低 **`296,602`**（较随机变异省 `-7.6%`） | [`report_ablation_groups.md`](./ablation_groups_hard8/report_ablation_groups.md)<br>[`ablation_groups_summary.json`](./ablation_groups_hard8/ablation_groups_summary.json)<br>[`pareto_groups_comparison.svg`](./ablation_groups_hard8/pareto_groups_comparison.svg) |
| [`ablation_groups_train12_balanced/`](./ablation_groups_train12_balanced/) | **Group A / B / E / H**：主干标准泛化命令 `train12_balanced --eval-heldout`（验收标准 5） | 12 题训练集 **`100%` @ `2962.3 tok` (`HV = 0.7531`)**，`guided_mutation` 支配父代率 `50.0%`；同步完成跨分布 8 高难题与 Group A/B 对照评估 | [`heldout_generalization_group_H.json`](./ablation_groups_train12_balanced/heldout_generalization_group_H.json)<br>[`ablation_groups_summary.json`](./ablation_groups_train12_balanced/ablation_groups_summary.json)<br>[`pareto_groups_comparison.svg`](./ablation_groups_train12_balanced/pareto_groups_comparison.svg) |
| [`phase5_step2_generalization/`](./phase5_step2_generalization/) | **Group A / B / C / E / H**：同分布分层零交集 `Train 10 → Unseen Test 10` 严格泛化盲测（验收标准 2/3/5） | 训练期 Group H `HV=0.7574 > C 0.7388`；未见测试集上自适应档 **`80%` @ `1408.8 tok`**（较 2 阶段同分省 **`-57.3%`**），高可靠档选中子图交叉混合流 `g0005` 斩获全场唯一 **`10/10 (100%)`** | [`step2_generalization_summary.json`](./phase5_step2_generalization/step2_generalization_summary.json)<br>[`generalization_test10_comparison.svg`](./phase5_step2_generalization/generalization_test10_comparison.svg)<br>[`train10_archive_group_H.json`](./phase5_step2_generalization/train10_archive_group_H.json) |
| [`phase5_step3_hetero_models/`](./phase5_step3_hetero_models/) | **异构三模型池消融**：真实三梯队 API 模型路由 + 两阶段早停验证 | 两代内将挑战集从 `62.5%` 提升至 **`75.0%` @ `1252.1 tok` (`HV = 0.6717`)**，实证触发 `smoke_aborted` 早停止损 | [`step3_hetero_models_summary.json`](./phase5_step3_hetero_models/step3_hetero_models_summary.json)<br>[`pareto_hetero_C_vs_D_vs_H.svg`](./phase5_step3_hetero_models/pareto_hetero_C_vs_D_vs_H.svg) |
| [`phase5_step4_swebench_hist/`](./phase5_step4_swebench_hist/) | **官方 SWE-bench Lite 历史真题先导进化**：10 道真实 `base_commit` (`pop=4, gen=2`) | 演化出 3 点阶梯前沿（`30%@1154 → 50%@4418 → 60%@5097, HV=0.4550`），最高修复率较基线翻倍至 `60.0%`，涌现攻克 `sympy-21612` | [`step4_swebench_hist_summary.json`](./phase5_step4_swebench_hist/step4_swebench_hist_summary.json)<br>[`pareto_swebench_historical_10.svg`](./phase5_step4_swebench_hist/pareto_swebench_historical_10.svg) |
| [`phase5_step5_hist_scaleup/`](./phase5_step5_hist_scaleup/) | **官方 SWE-bench Lite 历史真题大种群四组对照 (`C / D / H / H_meta`)**：`pop=6, gen=3` + 异构三模型池 + `LLMPromptRewriter` | **彻底拉开四组阶梯差距**：`Group C` (`HV=0.3974, 50%`) → `Group D` (`HV=0.4843, +21.9%, 60%`) → **`Group H` (`HV=0.5719, +43.9%, 70.0% @ 3526 tok`)**；`Group H_meta` 仅耗 **`608` 元搜索 Token** 即演化出 `30%→40%→50%→60%→70%` **五级满阶梯前沿** | [`step5_hist_scaleup_summary.json`](./phase5_step5_hist_scaleup/step5_hist_scaleup_summary.json)<br>[`pareto_swebench_scaleup_C_D_H_Hmeta.svg`](./phase5_step5_hist_scaleup/pareto_swebench_scaleup_C_D_H_Hmeta.svg) |
| [`phase5_step6_full_8groups/`](./phase5_step6_full_8groups/) | **40 题收官大满贯：官方历史真题 `Train-10 → Unseen Holdout-10` 闭卷泛化与 `Group A～H` 全八组统一对比** | 训练期五组严格单调递增：`C (0.3974) < D (0.4843) < G_rand (0.5019) < H (0.5719)`；**在 10 道全新未见官方历史真题上，`Group H` (`50.0% @ 3665 tok`) 与 `H_meta + Selector` (`50.0% @ 3996 tok`) 大幅击败全部静态基线与属性交叉组（封顶 `10%–30%`），并独家攻克 `sympy-23117 / 21379 / 23413`** | [`step6_full_8groups_summary.json`](./phase5_step6_full_8groups/step6_full_8groups_summary.json)<br>[`pareto_train10_5groups_C_D_Grand_H_Hmeta.svg`](./phase5_step6_full_8groups/pareto_train10_5groups_C_D_Grand_H_Hmeta.svg)<br>[`generalization_holdout10_all_8groups.svg`](./phase5_step6_full_8groups/generalization_holdout10_all_8groups.svg) |
| [`phase5_step7_scale64/`](./phase5_step7_scale64/) | **64 题跨四仓库三层复杂度规模扩展：`Train-40 → Unseen Holdout-24`**（C / D / H / H_meta + 静态基线簇，含分仓库 / 分难度层统计） | 训练期 `C 0.5614 < H_meta 0.6651 < H 0.6974 ≈ D 0.7110`；闭卷 Holdout-24 上 **D 静态最优 `75.0% @ 3443 tok`**（较最强静态基线 B-5 `50.0% @ 7324 tok` 高 `+25pp` 且省 `-53%` Token），H / H_meta 静态最优 `54.2%`，C 仅 `29.2%`。**负面发现**：本规模单种子下 H 未优于 D；规则型选择器低于静态最优 `17–21pp` | [`step7_scale64_summary.json`](./phase5_step7_scale64/step7_scale64_summary.json)<br>[`pareto_train40_scaleup_C_D_H_Hmeta.svg`](./phase5_step7_scale64/pareto_train40_scaleup_C_D_H_Hmeta.svg)<br>[`generalization_holdout24_cross_repo.svg`](./phase5_step7_scale64/generalization_holdout24_cross_repo.svg) |
| [`phase5_step8_rigor/`](./phase5_step8_rigor/) | **第 8 步统计严谨性与路由升级**：Exp 8A（学习型期望效用路由 v2 零泄漏同档案消融）+ Exp 8B（官方历史真题 **3 独立随机种子 `42/100/2025` × 4 组消融**） | ① **8A**：`LearnedWorkflowSelector (v2)` 在 Holdout-24 合并 72 题次显著击败旧启发式 v1（`p=0.0118*`，Group H HighRel 达 **`58.3% @ 3787`** 严格帕累托支配 `StaticBest`），在 Hist-Holdout-10 上 Group H_meta 冲至 **`60.0% (6/10) @ 4248`**（超 `StaticBest +20pp` 且省 `-10.2%`，合并 30 题次 `p=0.0127*`）；② **8B（3 种子真机）**：闭卷均值 **`H (43.3±11.5%) > G_rand (36.7±20.8%) > C (26.7±15.3%) > D (16.7±11.5%)`**，合并 30 题次精确 McNemar 检验 **`H vs D` 达统计学显著（`p=0.0215*`, Cliff's `δ=+0.889` Large）**，`G_rand vs D`（`p=0.0313*`），`H vs A`（`p=0.0225*`） | [`exp8a_learned_router_summary.json`](./phase5_step8_rigor/exp8a_learned_router_summary.json)<br>[`exp8b_multiseed_hist10_summary.json`](./phase5_step8_rigor/exp8b_multiseed_hist10_summary.json)<br>[`exp8a_learned_router_vs_heuristic_holdout24.svg`](./phase5_step8_rigor/exp8a_learned_router_vs_heuristic_holdout24.svg)<br>[`exp8b_multiseed_hist10_pareto.svg`](./phase5_step8_rigor/exp8b_multiseed_hist10_pareto.svg) |
| [`phase5_offline_rigor/`](./phase5_offline_rigor/) | **五项全离线（零网络、零 API）严谨深化套件 O-1～O-5**：真实 USD 计费成本建模、路由器 λ 曲线/特征消融/LORO-64 跨新仓零样本泛化、4,513 次评测故障谱系取证、30 种子离线代理收敛、全项目 McNemar 统计总表 | ① **真实云端 USD 成本**：Holdout-24 上进化解较 B-5 省 **`-76%～-80%`**、较 `FlagshipMax` 省 **`-89%～-90%`**（每修复一题低至 `$0.70 mUSD` vs `$10.87 mUSD`，**便宜 15.6 倍**）；Hist-10 上 Group H 比 `FlagshipMax` 每修一题便宜 **18.0 倍**；② **LORO-64 未见新仓库零样本路由**：v2 在全部三档案上显著超越 v1（`+21.8pp～+25.0pp`, **`p=0.0001～0.0026`**）；③ **故障机理**：Holdout-24 上 `empty_patch` 由单智能体 `50%` / B-5 `37.5%` 骤降至进化后 **`0%～4.2%`** | [`offline_rigor_suite_summary.json`](./phase5_offline_rigor/offline_rigor_suite_summary.json)<br>[`o1_monetary_cost_pareto_holdout24.svg`](./phase5_offline_rigor/o1_monetary_cost_pareto_holdout24.svg)<br>[`o2_router_operating_curve_and_ablation.svg`](./phase5_offline_rigor/o2_router_operating_curve_and_ablation.svg)<br>[`o4_offline_30seed_convergence_pareto.svg`](./phase5_offline_rigor/o4_offline_30seed_convergence_pareto.svg) |
| [`phase5_full_report.md`](./phase5_full_report.md) | **第五～八阶段与全离线严谨性全景实验报告** | 完整记录 64 题基准、4,513 次真实大模型评测、3 独立种子非参数检验、学习型路由与真实云端 USD 成本全量实证 | [`phase5_full_report.md`](./phase5_full_report.md) |
| [`phase9_breakthroughs/`](./phase9_breakthroughs/) | **第九阶段突破 + 第一段收官冻结（Exp 9A / 9B / 9C v2 + 簇级重算 + 真·等预算 `M=35` 留出前沿）**：99 题库（含 **55 道** 100% 原生历史真题）、10,395 次真机评测、SHA-256 契约冻结与一键主表重建校验 | ① **Exp 9A / 9C v2**：`repro_tester` 有效复现 **`86.7%`**（进化含测流达 **`73.3%, +26.7pp`**）；零先验全仓检索 v2 `Group H` Top-1 **`93.3%`**、闭卷 **`46.7%`**；② **全口径题级簇重算**：Exp 9B `H vs D` 精确 $2^{15}$ 翻转 **`p=0.0156*`**（BCa `[+13.3, +46.7]pp`）；③ **真·等预算 2D 留出前沿（`M=35`）**：`NSGA-II (HV=0.4511)` 以 BCa 95% CI 严格 > 0 显著击败 `Scalar-Sweep K=3 (Top-3: 0.3509, +0.1002, CI [+0.0423,+0.1645])`、`All-Archive (0.3803, +0.0707, CI [+0.0154,+0.1552])` 与静态基线（`0.3480, +0.1031`），无泄漏中预算帽胜率 **`48.6%`**，单流最高 **`51.4% @ $0.00057`**（较 B-5 便宜 `8.5×`） | [`phase9_final_report.md`](./phase9_breakthroughs/phase9_final_report.md)<br>[`phase9_stats_recheck.md`](./phase9_breakthroughs/phase9_stats_recheck.md)<br>[`frontier_coverage_report.json`](./phase9_breakthroughs/frontier_coverage_report.json)<br>[`frontier_coverage_m35.svg`](./phase9_breakthroughs/frontier_coverage_m35.svg)<br>[`MANIFEST.json`](./phase9_breakthroughs/MANIFEST.json) |
| [`stage2_cross_task_memory/`](./stage2_cross_task_memory/) | **第二段 v1（跨题定位能力发育 G0/G1/G2/G3）**：3 仓库 27 题 × 3 随机排列 = **324 题次**受控对照 | 跑通增量 `LocalizationMemoryManager` 与脱路径三道门禁（拦截 `34.9%` 路径/文件名泄漏，放行规则触发后 Top-1 **`100%`**，全程提炼总费 `$0.00715`）；同时诚实揭示 `repo_search v2` 在单文件 `unseen_file` 定位上已触及 **`98.2%`** 天花板（`G3` 与 `G0/G1/G2` 步数持平，`p=0.59~0.86`），明确转向失败驱动 `repair` 方向 | [`stage2_memory_report.md`](./stage2_cross_task_memory/stage2_memory_report.md)<br>[`stage2_memory_summary.json`](./stage2_cross_task_memory/stage2_memory_summary.json)<br>[`stage2_memory_comparison.svg`](./stage2_cross_task_memory/stage2_memory_comparison.svg) |
| [`stage2_v2_repair_memory/`](./stage2_v2_repair_memory/) | **第二段 v2（失败驱动 Repair 能力发育 R0/R1/R2/R3）**：3 仓库 27 题 × 3 随机排列 = **324 题次**受控对照 | 冻结 `wf_minimal_2stage__g0021` 严格验证 `att0` 零锚定（直通率 `15.3%–18.1%` 齐平），`R0` 仅凭 `repro_tester` 报错栈即救回 **`46.3%`** 首轮失败题（`$0.00096`/题）；实证揭示廉价模型上纯文本跨题提示（`R1` 100% 注入 `48.6%`, `p=0.828`；`R2` 90.4% 注入 `48.6%`, `p=1.000`）对复杂仓（`sqlfluff` 锁死 `22.2%`）无额外增益，`R3` 触发后救回 `2/4 (50.0%)` | [`stage2_v2_repair_report.md`](./stage2_v2_repair_memory/stage2_v2_repair_report.md)<br>[`stage2_v2_repair_summary.json`](./stage2_v2_repair_memory/stage2_v2_repair_summary.json)<br>[`stage2_v2_repair_comparison.svg`](./stage2_v2_repair_memory/stage2_v2_repair_comparison.svg) |
| [`exp9a_scale35_repro/`](./exp9a_scale35_repro/) | **Exp 9A-Scale35（`repro_tester` 扩容高功效消融）**：`NATIVE_HIST_HOLDOUT_35_IDS` ($M = 35$) × 3 工作流 = **210 题次**零异常配对对照 | `valid_repro = 82.9%`（87/105），精准揭示 **进化紧凑拓扑 vs 重型静态深流** 的抗噪分化：仅进化 3 节点流 `Group_H_EvolvedTester`（`$0.00093`）保持正向净增益（`42.9% -> 45.7%, +2.9pp, compile_fail=0`）并夺全场最高，而静态深流 `B4`（`-5.7pp`）与 `B5`（`-14.3pp`, `compile_fail 1->4`）暴露过严断言误杀合法首轮补丁与预算耗尽边界 | [`exp9a_scale35_report.md`](./exp9a_scale35_repro/exp9a_scale35_report.md)<br>[`exp9a_scale35_summary.json`](./exp9a_scale35_repro/exp9a_scale35_summary.json)<br>[`exp9a_scale35_comparison.svg`](./exp9a_scale35_repro/exp9a_scale35_comparison.svg) |
| [`exp10_failure_gated_escalation/`](./exp10_failure_gated_escalation/) | **Exp 10（失败门控自适应模型升阶）**：`NATIVE_HIST_HOLDOUT_35_IDS` ($M = 35$) × 4 梯队策略 = **140 题次**精确分模型账本对照 | 失败门控升阶 **`E1_Escalate_Plus`**（`42.9% @ $0.00140`）与 **`E2_Escalate_Max`**（`42.9% @ $0.00288`）双双在精度与成本上**支配全程旗舰 `E3_AllMax_Repair`**（`40.0% @ $0.00582`），省费 **`75.9% / 50.6%`**（单修复成本便宜 **`4.4×`**）；并实证跨仓库异构能力互补（`sqlfluff` 升阶翻倍 `20% -> 40%`，`sympy` 保留轻量数学优势 `50% vs 35%`） | [`exp10_escalation_report.md`](./exp10_failure_gated_escalation/exp10_escalation_report.md)<br>[`exp10_escalation_summary.json`](./exp10_failure_gated_escalation/exp10_escalation_summary.json)<br>[`exp10_escalation_pareto.svg`](./exp10_failure_gated_escalation/exp10_escalation_pareto.svg) |

---

## 二、一键复现实验命令速查

```bash
# 1. 运行全库 90 项离线单元测试（含 schema.py SHA-256 契约守卫与分模型账本单测，零网络依赖）
python -m pytest -q tests/

# 2. 复现主干标准泛化对比实验（12 题训练 + 8 题未见新题考试，含 Group A/B 对照）
python scripts/run_experiment_groups.py --suite train12_balanced --groups H --eval-heldout

# 3. 复现 hard8 高难集四组正式消融实验（Group C / D / G_rand / H）
python scripts/run_experiment_groups.py --suite hard8 --groups C D G_rand H

# 4. 复现第五阶段：分层 Train10->Test10 泛化、异构三模型池与 10 道官方 SWE-bench Lite 历史真题进化
python scripts/run_phase5_experiments.py --step smoke_hist
python scripts/run_phase5_experiments.py --step all

# 5. 复现第 7 步：64 题跨四仓库三层复杂度分层进化与 Holdout-24 闭卷泛化
python scripts/run_phase5_experiments.py --step smoke_scale64
python scripts/run_phase5_experiments.py --step step7_scale64 --pop-size 6 --generations 2 --smoke-test-size 8 --smoke-min-progress 0.48

# 6. 复现第 8 步：学习型路由器消融 (8A) 与 3 独立种子官方历史真题统计实验 (8B)
python scripts/run_step8_rigor_experiments.py --step exp8a_learned_router
python scripts/run_step8_rigor_experiments.py --step exp8b_multiseed_hist10 --seeds 42 100 2025 --pop-size 6 --generations 3

# 7. 一键秒级复现全部 5 项全离线（零网络、零 API）严谨实验套件 (O-1 ~ O-5)
python scripts/run_offline_rigor_suite.py

# 8. 复现第九阶段四大突破与第一段冻结校验（全口径题级簇重算 + M=35 等预算前沿 + MANIFEST 重建）
python scripts/run_phase9_breakthrough_experiments.py --step smoke_native15
python scripts/run_phase9_breakthrough_experiments.py --step exp9a
python scripts/run_phase9_breakthrough_experiments.py --step exp9b --seeds 42 100 2025 --pop-size 6 --generations 3
python scripts/run_phase9_breakthrough_experiments.py --step exp9c_v2
python scripts/recheck_phase9_cluster_stats.py
python scripts/run_stage1_frontier_benchmark.py --eval-from-frozen
python scripts/rebuild_phase9_tables.py

# 9. 复现第二段跨题记忆 (v1/v2) 与 M=35 扩容深化消融 (Exp 9A-Scale35 / Exp 10 / Exp 9C-Scale35)
python scripts/run_stage2_cross_task_memory.py --repos sympy sqlfluff requests --seeds 42 100 2025
python scripts/run_stage2_v2_repair_memory.py --repos sympy sqlfluff requests --seeds 42 100 2025
python scripts/run_exp9a_scale35_repro.py
python scripts/run_exp10_failure_gated_escalation.py
python scripts/run_exp9c_scale35_reposearch.py
```
