# BugFixMAS 会议论文投稿蓝图与全量实证溯源矩阵（SE / AI 顶会标准）

> **建议投稿目标**：ASE / ISSTA / ICSE-SEIP / FSE / NeurIPS Datasets & Benchmarks Track  
> **核心叙事主线**：不只汇报正向涨分，而是以**严格等预算多目标帕累托前沿 + 题级簇统计检验 + 真实搜索/部署盈亏平衡分账 + 跨仓选流特征负迁移规律 + 复现门禁与个体进化边界测绘**构成高严谨度实证系统论文。

---

## 一、推荐题目与核心贡献（4 条可验证主张）

**Working Title**:  
*BugFixMAS: Cost-Aware Multi-Objective Evolution of Multi-Agent Repair Workflows with Cross-File AST Context, Non-Destructive Verification Guards, and Empirical Boundary Mapping*

1. **C1 — Equal-Budget Multi-Objective Pareto Workflow Evolution (NSGA-II vs Scalar Sweep)**:  
   在精确 `1:1` 等评估预算与原生 `micro-USD` 成本轴下，NSGA-II 在 35 题未见原生历史缺陷（`M=35`）上自动覆盖低/中/高全预算档，留出 Hypervolume 显著超越三权重标量扫参（`+0.1002`, BCa 95% CI `[+0.0423, +0.1645]`）及全部静态基线（`+0.1031`）。在 Stage 4 混合前沿上，`NSGA-II × Build2 (ALWAYS_CUR)` 取得 `75.0% (15/20)`（较 `FREE` `+10.0 pp` 且降费 `−19.9%`）。
2. **C2 — Real Per-Call Cache-Discounted Billing & Offline-Search vs Online-Deploy Break-Even Economics**:  
   首次在多智能体工作流进化评测中将一次性离线搜索费（`C_search`）与边际在线部署费（`c_deploy`）彻底分账，并实测 DashScope 隐式 Prompt Cache 热前缀命中率（`48.1%–97.1%`，热轮省费 `36.7%–74.5%`），证明单种子搜索费用（`$0.5016`）相对 `Flagship_Max / B-5 / B-4` 仅需 `54 / 118 / 209` 题即可完全回本。
3. **C3 — Cross-File AST Call-Chain Context & Non-Destructive ReproGuard v3**:  
   构建严格去重的 `MultiFile-Verified-50`（官方 10 仓）与 `MultiFile-Local-33`（本地可确定性执行）多文件子集，2 跳跨文件 AST 调用链构造器在仅给单种子文件时将隐藏次要文件 Recall@3 从 `21.4%` 提升至 `38.1%`（Recall@5 `47.6%`）；全量 `936` 场复现门禁遥测取证揭示深流过严覆写根因，ReproGuard v3 配合非破坏性锁盘将深流编译崩溃清零（`5 → 0`）。
4. **C4 — Honest Empirical Laws on Cross-Repo Routing & Frozen-API Individual Evolution Boundaries**:  
   严格留一仓库（LORO-64 / Native-55 / Native-35）消融揭示**域语义词袋特征因与仓库身份共线导致跨仓负迁移**，而仓库无关的检索不确定性特征配合内折嵌套 LORO 择优在 `LORO-35` 上超越 `StaticBest (+2.9 pp)` 与旧 `Learned v2 (+5.7 pp)`；同步呈现 `v2.2 → v9` 受限代码分析（`+45~+69 pp`）vs 真实仓库修 Bug 个体进化（100% 发射审计零差）的完整边界测绘。

---

## 二、论文图表与仓库实证文件一一溯源矩阵

| 论文表/图 | 内容与核心统计数字 | 仓库唯一真源产物路径 |
| :--- | :--- | :--- |
| **Table 1** | Stage 1 真·等预算 2D 留出前沿（`M=15/35`, 3 seeds, HV BCa 95% CI） | `docs/results/phase9_breakthroughs/frontier_coverage_report.json`、`phase9_final_report.md` |
| **Table 2** | Stage 4 混合前沿 `NSGA-II × Build2 ALWAYS_CUR`（`75.0%`, `−19.9%` USD） | `docs/results/stage4_hybrid_frontier/STAGE4_HYBRID_FRONTIER_REPORT.md` |
| **Table 3 & Fig 1** | 真实逐调用缓存折扣探针 + 离线搜索/在线部署分账与盈亏平衡 `N*`（`54/118/209` 题） | `docs/results/pillar3_billing_breakeven/PILLAR3_BILLING_BREAKEVEN_REPORT.md`、`breakeven_amortized_cost_curve.svg` |
| **Table 4 & Fig 2** | LORO-64 / Native-55 / Native-35 选流器特征消融（S1 负迁移 vs S3 检索不确定性正向迁移） | `docs/results/pillar4_semantic_selector/PILLAR4_SEMANTIC_SELECTOR_REPORT.md`、`pillar4_loro_selector_comparison.svg` |
| **Table 5** | 多文件缺陷子集（50 官方 + 33 本地）跨文件 AST 调用链召回审计与 Build 2 交互配对破冰（官方 Verified `1/4 vs 0/4`，`sympy-19783` 双文件纯净修复，多轮缓存 `88.8%`） | `docs/results/pillar2_multifile_ast_context/PILLAR2_MULTIFILE_AST_REPORT.md`、`docs/results/hardbone1_multifile_build2_ab/HARDBONE1_MULTIFILE_BUILD2_REPORT.md` |
| **Table 6** | 复现门禁 `936` 场遥测取证 + Exp 9A (`M=15/35`) + Exp 11 非破坏性守卫（`compile_fail: 5→0`, `48.6%`） | `docs/results/pillar5_repro_forensics/PILLAR5_REPRO_FORENSICS_REPORT.md`、`docs/results/exp11_non_destructive_repro_guard/exp11_nd_repro_report.md` |
| **Table 7** | 官方严格未见 `SWE-bench_Lite`（`N=30` × 4 架构 = 120 场真机：`NSGA2_Hybrid_Build2_CUR 60.0%` 显著击败 `Group_A 20.0% [p=0.0042**]` 与 `Group_B4 30.0% [p=0.0352*]`，实测 `88.4%` 缓存命中致单修复 `$0.00786` 反便宜于 `B-4 $0.01005`）+ 300 题 Docker 底座 + `v2.2 → v9` 边界总账 | `docs/results/hardbone2_swebench_lite_live/HARDBONE2_SWEBENCH_LITE_LIVE_REPORT.md`、`docs/results/pillar1_swebench_lite_300/PILLAR1_SWEBENCH_LITE_300_REPORT.md`、`docs/results/BUGFIXMAS_INDIVIDUAL_EVOLUTION_V9_CLOSURE_FEEDBACK_20261208.md` |

---

## 三、Threats to Validity（评审预判与坦诚回应清单）

1. **基准规模与 Docker 扩展性**：先导实证主实验运行于本地 4 仓确定性沙箱（`99` 题 Dev + `196` 题 Confirm + `33` 题 MultiFile）；本项目已冻结官方 `SWE-bench_Lite` 12 仓 300 题清册并交付完整容器化并发评测引擎（`src/evaluation/swebench_docker_harness.py` + `docker/Dockerfile.swebench_worker`），可在任意 Docker 宿主机无缝跑通全量 300 题。
2. **聚类相关性与非对称样本下限**：严格按“独立缺陷题”聚类执行精确 $2^M$ 符号翻转置换与 BCa Bootstrap，避免跨种子伪重复夸大显著性。
3. **负结果透明披露**：完整报告 Niche 专才槽位未触发、Holdout-15 复现门禁跨 4 流簇聚合 `p=0.1484`、S1 域语义词袋在 LORO 下负迁移，以及轻量模型 `v5.1–v9` 推理期过程规则/可选诊断工具未获净收益并正式止损封存盲测集。
