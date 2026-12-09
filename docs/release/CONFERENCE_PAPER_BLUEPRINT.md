# BugFixMAS 会议论文投稿蓝图与全量实证溯源矩阵（SE / AI 顶会标准）

> **建议投稿目标**：ASE / ICSE / FSE / TOSEM / SANER / ICSME  
> **核心叙事主线（采纳 Astra Area Chair 终审定调）**：围绕**「在固定轻量基座与可审计真实 API 预算下，何时值得为仓库级缺陷修复增加一轮交互或一次执行验证？」**展开，以**官方全量 `SWE-bench_Lite` 12 仓 300 题 × 4 架构 = 1,200 场官方 Docker 评测（0 报错、无 gold 路径输入）**为旗舰主证：从单轮 `13.00% ($0.00031/题)` → 强 4 阶段静态验证流 `24.67% ($0.00147/题, p_holm=2.44e-6)` → 有界 18 步执行交互 `51.00% ($0.00523/题, 90.3% 缓存命中, p_holm=2.12e-20)`，并诚实披露「完整打包增强版 `50.00%` vs 无约束原生交互 `51.00%`（`27:24`, `p_holm=0.780`）」的零差消融、等预算 2D 帕累托工作流演化与跨仓选流负迁移边界。

---

## 一、推荐题目与核心贡献（4 条可验证主张）

**Working Title**:  
*BugFixMAS: Cost-Aware Multi-Objective Evolution of Multi-Agent Repair Workflows with Cross-File AST Context, Non-Destructive Verification Guards, and Full SWE-bench Lite Evaluation*

1. **C1 — Equal-Budget Multi-Objective Pareto Workflow Evolution & Full Official SWE-bench Lite 300-Task Validation**:  
   在精确 `1:1` 等评估预算与原生 `micro-USD` 成本轴下，NSGA-II 在 35 题未见原生历史缺陷（`M=35`）上自动覆盖低/中/高全预算档，留出 Hypervolume 显著超越三权重标量扫参（`+0.1002`, BCa 95% CI `[+0.0423, +0.1645]`）及全部静态基线（`+0.1031`）。在 Stage 4 混合前沿上，`NSGA-II × Build2 (ALWAYS_CUR)` 在 20 题开发盲测集取得 `75.0% (15/20)`（较 `FREE` `+10.0 pp` 且降费 `−19.9%`）；进一步扩展至**官方 `SWE-bench_Lite` 全量 12 仓 300 题（严格零 `gold_patch` 文件提示、官方 `swebench==4.0.4` Docker F2P+P2P 全量评测、600 次容器评测 0 报错）**，以单轻量基座 `deepseek-v4.1-flash` 斩获 **`150/300 (50.00%)`**（95% Wilson CI `[44.4%, 55.6%]`），以 **113 : 2** 压倒性击败零泄漏单轮基线 `Group_A_SingleAgent` **`39/300 (13.00%)`**（双侧精确 McNemar **`p = 3.212e-31`**），并在 12 个官方仓库上取得 **11 胜 1 平 0 负**（`django 61.4%`、`scikit-learn 60.9%`、`pytest 52.9%`、`astropy 50.0%`、`matplotlib 47.8%`、`sympy 41.6%`）。
2. **C2 — Real Per-Call Cache-Discounted Billing & Offline-Search vs Online-Deploy Break-Even Economics**:  
   首次在多智能体工作流进化评测中将一次性离线搜索费（`C_search`）与边际在线部署费（`c_deploy`）彻底分账，并实测 DashScope 隐式 Prompt Cache 热前缀命中率：在官方 300 题全量 4,982 次真实调用（`36.91M` 输入 tokens）中，Build2 多轮交互实测缓存命中率高达 **`89.84%`**，将 300 题原始费用 `$5.3182` 压降至 **`$1.6576`**（单题 `$0.00553`、**单次成功修复仅 `$0.01105`**）；计入 Stage 1 M=35 离线搜索开销（`$0.5016`）后，全量 300 题摊销总成本仅 **`$2.1591`（`$0.00720/题`）**，相对静态重流 `Flagship_Max / B-5 / B-4` 仅需 `54 / 118 / 209` 题即可完全回本。
3. **C3 — Cross-File AST Call-Chain Context & Non-Destructive ReproGuard v3**:  
   构建严格去重的 `MultiFile-Verified-50`（官方 10 仓）与 `MultiFile-Local-33`（本地可确定性执行）多文件子集，2 跳跨文件 AST 调用链构造器在仅给单种子文件时将隐藏次要文件 Recall@3 从 `21.4%` 提升至 `38.1%`（Recall@5 `47.6%`）；全量 `936` 场复现门禁遥测取证揭示深流过严覆写根因，ReproGuard v3 配合非破坏性锁盘将深流编译崩溃清零（`5 → 0`）；在 300 题官方 Docker 评测中配合容器内相邻测试回归守卫，将 F2P 通过但 P2P 退化压低至仅 `7/300 (2.3%)`，且 266 份非空补丁 100% 干净应用。
4. **C4 — Honest Empirical Laws on Cross-Repo Routing & Frozen-API Individual Evolution Boundaries**:  
   严格留一仓库（LORO-64 / Native-55 / Native-35）消融揭示**域语义词袋特征因与仓库身份共线导致跨仓负迁移**，而仓库无关的检索不确定性特征配合内折嵌套 LORO 择优在 `LORO-35` 上超越 `StaticBest (+2.9 pp)` 与旧 `Learned v2 (+5.7 pp)`，并在 300 题零泄漏运行中自动将高确定性定位路由至 `ADAPT`（74 题）、歧义定位解锁至 `FREE`（226 题）；同步呈现 `v2.2 → v9` 受限代码分析（`+45~+69 pp`）vs 真实仓库修 Bug 个体进化（100% 发射审计零差）的完整边界测绘。

---

## 二、论文图表与仓库实证文件一一溯源矩阵

| 论文表/图 | 内容与核心统计数字 | 仓库唯一真源产物路径 |
| :--- | :--- | :--- |
| **Table 1 (Main Flagship)** | **官方 `SWE-bench_Lite` 12 仓 300 题 × 4 架构（1,200 场官方 Docker 0 报错）**：`Group_A 13.00% ($0.09)` → `Group_B4 24.67% ($0.44, p_holm=2.44e-6)` → `NSGA2_Hybrid_Build2_CUR 50.00% ($1.66)` vs `Build2_Vanilla 51.00% ($1.57, 90.3% 缓存, vs B4 82:3 p_holm=2.12e-20, vs CUR 27:24 p_holm=0.780)`；含 12 仓宏平均（`39.37%`）、去 Django 186 题（`45.16%`）与严格未见 270 题（`51.48%`） | `docs/results/pillar1_swebench_lite_300/SWEBENCH_LITE_300_LIVE_DOCKER_REPORT.md`、`swebench_lite_300_live_summary.json`、`swebench_lite_300_4arm_rigor_audit.json`、`swebench_lite_300_per_repo_chart.svg` |
| **Table 2** | Stage 1 真·等预算 2D 留出前沿（`M=15/35`, 3 seeds, HV BCa 95% CI）与 Stage 4 混合前沿 `NSGA-II × Build2 ALWAYS_CUR`（`75.0%`, `−19.9%` USD） | `docs/results/phase9_breakthroughs/frontier_coverage_report.json`、`docs/results/stage4_hybrid_frontier/STAGE4_HYBRID_FRONTIER_REPORT.md` |
| **Table 3** | 官方严格未见 `SWE-bench_Lite` `N=30` × 4 架构 120 场真机对照（`NSGA2_Hybrid_Build2_CUR 60.0%` 击败 `Group_A 20.0% [p=0.0042**]` 与 `Group_B4 30.0% [p=0.0352*]`，单修复 `$0.00786` 反便宜于 `B-4 $0.01005`） | `docs/results/hardbone2_swebench_lite_live/HARDBONE2_SWEBENCH_LITE_LIVE_REPORT.md` |
| **Table 4 & Fig 1** | 真实逐调用缓存折扣探针 + 离线搜索/在线部署分账与盈亏平衡 `N*`（`54/118/209` 题） | `docs/results/pillar3_billing_breakeven/PILLAR3_BILLING_BREAKEVEN_REPORT.md`、`breakeven_amortized_cost_curve.svg` |
| **Table 5 & Fig 2** | LORO-64 / Native-55 / Native-35 选流器特征消融（S1 负迁移 vs S3 检索不确定性正向迁移） | `docs/results/pillar4_semantic_selector/PILLAR4_SEMANTIC_SELECTOR_REPORT.md`、`pillar4_loro_selector_comparison.svg` |
| **Table 6** | 多文件缺陷子集（50 官方 + 33 本地）跨文件 AST 调用链召回审计与 Build 2 交互配对破冰（官方 Verified `1/4 vs 0/4`，`sympy-19783` 双文件纯净修复，多轮缓存 `88.8%`） | `docs/results/pillar2_multifile_ast_context/PILLAR2_MULTIFILE_AST_REPORT.md`、`docs/results/hardbone1_multifile_build2_ab/HARDBONE1_MULTIFILE_BUILD2_REPORT.md` |
| **Table 7** | 复现门禁 `936` 场遥测取证 + Exp 9A (`M=15/35`) + Exp 11 非破坏性守卫（`compile_fail: 5→0`, `48.6%`）+ `v2.2 → v9` 边界总账 | `docs/results/pillar5_repro_forensics/PILLAR5_REPRO_FORENSICS_REPORT.md`、`docs/results/exp11_non_destructive_repro_guard/exp11_nd_repro_report.md`、`docs/results/BUGFIXMAS_INDIVIDUAL_EVOLUTION_V9_CLOSURE_FEEDBACK_20261208.md` |

---

## 三、Threats to Validity（评审预判与坦诚回应清单）

1. **全量 300 题 4 臂完整配对与外部基线边界**：已完成官方 300 题 × 4 架构（`Group_A` 单轮、`Group_B4` 4 阶段静态验证流、`NSGA2_Hybrid_Build2_CUR` 完整增强交互、`Build2_Vanilla_Ablation` 原生无约束交互，共 1,200 场官方 Docker 评测 0 报错）并报告 Holm 校正、12 仓宏平均、去 Django 敏感性与剔除旧 30 题后的严格未见 270 题纯净分；后续冲 CCF-A 主会时建议再补 1 条同基座外部开源框架（如 `SWE-agent`）对照以进一步增强外部效度。
2. **诚实披露打包机制零差消融与老仓边界**：在 300 题全集上，`Build2_Vanilla`（`153/300 = 51.00%`, `$1.568`）与完整打包版（`150/300 = 50.00%`, `$1.658`）在统计上打平（`27:24`, `p_holm=0.780`），表明在以单文件缺陷为主的 SWE-bench Lite 上，**干净的有界执行交互 + 90% 提示词缓存**贡献了相对 4 阶段静态流的全部 `+26.3 pp` 跃升，而额外启发式提示/模式锁反而增加了 5.4% 令牌开销；此外 `psf/requests`（6 道 2012–2013 年老环境题）四臂均为 `0/6`。
3. **术语严谨性与负结果透明披露**：统一采用“无 gold 路径输入”（不越界宣称排除预训练记忆）、“官方测试套件判定解决”与“实付 API 费用”（单列容器算力与时延）；完整报告 Niche 专才槽位未触发、S1 域语义词袋在 LORO 下负迁移，以及轻量模型 `v5.1–v9` 推理期过程规则/可选诊断工具未获净收益并正式止损封存两批独立盲测集。
