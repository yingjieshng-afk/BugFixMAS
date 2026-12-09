# BugFixMAS-Bench v1.0 实证基准清册与复现概览

> **项目名称**：BugFixMAS —— 面向软件缺陷自动修复的多目标多智能体工作流拓扑进化与评测基准平台  
> **安全与隔离原则**：远端公开仓库仅同步 `docs/` 下的实验报告、图表、冻结基准清册与复现概览文档，不含源码本体、API 密钥或私有分支内容。

---

## 一、核心基准成果总览（已全部核验归档）

| 实证主线 | 基准规模与评测环境 | 核心实证结论 | 报告产物路径 |
| :--- | :--- | :--- | :--- |
| **Pillar 1：官方 SWE-bench Lite 300 题 4 架构全量评测** | 官方 12 仓 300 题 × 4 架构 = **1,200 次**官方 `swebench==4.0.4` Docker 容器评测（无 gold 路径输入，0 报错） | `Group_A` `39/300 (13.0%)` → `Group_B4` `74/300 (24.7%, p_holm=2.44e-6)` → `NSGA2_Hybrid_Build2_CUR` `150/300 (50.0%)` vs `Build2_Vanilla` **`153/300 (51.0%, 90.3% 缓存命中, $1.568 总实付, vs B4 82:3 p_holm=2.12e-20)`** | `docs/results/pillar1_swebench_lite_300/SWEBENCH_LITE_300_LIVE_DOCKER_REPORT.md`、`swebench_lite_300_4arm_rigor_audit.json`、`swebench_lite_300_per_repo_chart.svg` |
| **Pillar 2：多文件真实缺陷子集 + 跨文件 AST** | 官方 `MultiFile-Verified-50` + 本地 `MultiFile-Local-33` + `N=16` 配对交互 A/B | 隐藏次要文件 Recall@3 `21.4% → 38.1%`（Recall@5 `47.6%`）；官方 Verified 多文件 `sympy-19783` 实现双文件纯净修复 | `docs/results/pillar2_multifile_ast_context/PILLAR2_MULTIFILE_AST_REPORT.md`、`docs/results/hardbone1_multifile_build2_ab/HARDBONE1_MULTIFILE_BUILD2_REPORT.md` |
| **Pillar 3：真实逐调用账单 + 盈亏平衡** | DashScope 实时缓存探针 + 全量 300 题 4,982 次真实调用账本 | 热前缀缓存直省 `36.7%–74.5%`；Stage 1 单种子搜索费 `$0.5016` 在 `54 / 118 / 209` 题即可相对重流回本，300 题摊销全口径仅 `$0.00720/题` | `docs/results/pillar3_billing_breakeven/PILLAR3_BILLING_BREAKEVEN_REPORT.md`、`breakeven_amortized_cost_curve.svg` |
| **Pillar 4：跨仓任务级自适应选流** | 严格留一仓库 LORO-64 / Native-55 / Native-35 + 300 题不确定性门控 | 证实域语义词袋在 LORO 下存在跨仓负迁移；仓库无关检索不确定性特征在 `LORO-35` 超越 `StaticBest (+2.9 pp)` 与 `v2 (+5.7 pp)` | `docs/results/pillar4_semantic_selector/PILLAR4_SEMANTIC_SELECTOR_REPORT.md`、`pillar4_loro_selector_comparison.svg` |
| **Pillar 5：复现门禁取证 + ReproGuard v3** | `936` 场全量历史遥测取证 + 非破坏性守卫对照 | 深流编译崩溃 `5 → 0`，`M=35` 静态单流达 `48.6% (17/35) @ $0.00143/题`；官方 300 题 F2P 过/P2P 退化压至 `7/300 (2.3%)` | `docs/results/pillar5_repro_forensics/PILLAR5_REPRO_FORENSICS_REPORT.md` |

---

## 二、冻结基准清册与验证证书索引

1. `docs/results/pillar1_swebench_lite_300/swebench_lite_300_manifest.json`：官方 `princeton-nlp/SWE-bench_Lite` 12 仓 300 题冻结清册（含 Dev-99 去重标记）。
2. `docs/results/pillar1_swebench_lite_300/swebench_lite_300_live_summary.json`：官方 300 题全量 Docker 评测结构化总表（含逐仓、统计检验与真实账单）。
3. `docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json` & `multifile_local_33_manifest.json`：多文件真实缺陷冻结清册。
4. `docs/results/phase9_breakthroughs/frozen_frontier_manifest.json`：Stage 1 等预算 2D 帕累托前沿冻结清册（`M=15/35`）。
5. `docs/results/agent_evo_v8/BLIND16_ESCROW_LEDGER.json` & `docs/results/agent_evo_v9/BLIND16_ESCROW_LEDGER.json`：两批完好封存的独立盲测台账。
6. `docs/release/bugfixmas_bench_verification_certificate.json`：自动化完整性与零密钥扫描验证证书。
