# BugFixMAS 大创项目阶段性成果总览（纯成果脱敏归档版，2026-12-13）

> **安全与边界声明**：本归档仅汇总已公开核验的实验成效、可视化展示素材、完整性验证证书与软件著作权设计说明书，**不含任何源码本体、私有实验设计/协议、API 密钥凭证或未公开论文原始数据**。

---

## 一、大创核心指标达成总览

对照项目研究与实施计划，核心研发、多阶段实证验证与关键交付物已全面落地：

| 考核维度 | 核心达成情况 | 佐证归档入口 |
| :--- | :--- | :--- |
| **工程平台与自动化测试** | 核心平台已完成 M1–M8 八大模块集成；`src/interfaces/schema.py` 契约 SHA-256 守卫零漂移；全量离线自动化单元测试 **262 项全部通过（0 失败）**；571 文件密钥安全扫描 **0 泄漏** | [`bugfixmas_bench_verification_certificate.json`](./bugfixmas_bench_verification_certificate.json)<br>[`pytest_260_passed_terminal.png`](../results/pillar1_swebench_lite_300/defense_assets/pytest_260_passed_terminal.png) |
| **多目标工作流拓扑进化** | 等预算二维留出前沿（原生跨仓 `M=35`）NSGA-II 超体积较标量扫参提升 **`+0.1002`**（BCa 95% CI 严格 > 0）；Stage 4 混合前沿 `Holdout-20` 达 **`75.0%`**；离线单种子搜索费用（`$0.5016`）在在线部署 **`54–209`** 题内相对静态重流回本 | [`phase9_breakthroughs/`](../results/phase9_breakthroughs/)<br>[`pillar3_billing_breakeven/`](../results/pillar3_billing_breakeven/) |
| **官方 300 题容器化实证** | 官方 SWE-bench Lite 12 仓 300 题 × 4 架构 = **1,200 场**断网 Docker 容器评测（无标准答案路径输入，0 评测报错）：`Group_A` `13.00%` → `Group_B4` `24.67%` → 有界交互收敛流 `50.00%` / 精简交互基线 **`51.00%`**（较 4 阶段静态流 `82:3`, `p_holm = 2.12e-20`），缓存命中率 **`89.8%–90.3%`**，300 题总实付仅 **`$1.57–$1.66`** | [`SWEBENCH_LITE_300_LIVE_DOCKER_REPORT.md`](../results/pillar1_swebench_lite_300/SWEBENCH_LITE_300_LIVE_DOCKER_REPORT.md)<br>[`case_card_sklearn_13779.png`](../results/pillar1_swebench_lite_300/defense_assets/case_card_sklearn_13779.png) |
| **五大核心实证主线（Pillar 1–5）** | ① Pillar 1 断网 Docker 并发底座；② Pillar 2 跨文件 AST 上下文（次要文件 Recall@3 `21.4% → 38.1%`, Recall@5 `47.6%`，攻克双文件真题 `sympy-19783`）；③ Pillar 3 真实逐调用缓存账本与盈亏平衡；④ Pillar 4 检索不确定性跨仓选流器 v3（`LORO-35 45.7%` 超 `StaticBest`）；⑤ Pillar 5 936 场复现门禁取证 + `ReproGuard v3`（深流编译失败清零） | [`BUGFIXMAS_BENCH_OPEN_SOURCE_PACK.md`](./BUGFIXMAS_BENCH_OPEN_SOURCE_PACK.md)<br>[`docs/results/README.md`](../results/README.md) |
| **答辩补强对照（安全交叉 & 定向变异）** | ① 安全子图交叉 `500` 组配对双子代全合法率 **`100.0%`**（裸随机 `14.4%` / 类型匹配 `40.8%`，有效交换率 `62.8%`，配对 `110:0, p < 1e-33`）；② 跨 4 仓 × 3 种子 `Exp 9B` 定向变异端到端 **`+17.8 pp`**（`p=0.0215*`）、同路由 `StaticBest` 纯档案 **`+11.1 pp`（5 胜 0 负）**、跨种子方差收敛 `35%–52%` | [`PATCH1_SAFE_CROSSOVER_COMPATIBILITY_REPORT.md`](../results/defense_patches/PATCH1_SAFE_CROSSOVER_COMPATIBILITY_REPORT.md)<br>[`PATCH2_DIRECTED_MUTATION_ABLATION_RESTATEMENT.md`](../results/defense_patches/PATCH2_DIRECTED_MUTATION_ABLATION_RESTATEMENT.md) |
| **软件著作权（V1.0）材料就绪** | 已完成《**多智能体软件缺陷自动修复工作流进化与评测平台V1.0**》全套 CPCC 申报基础材料，其中 **18 页图文版《软件设计说明书》PDF** 已同步归档至本目录（60 页源代码鉴别材料严格留存本地） | [`SOFTWARE_COPYRIGHT_TECH_SPEC.md`](./SOFTWARE_COPYRIGHT_TECH_SPEC.md)<br>[`software_copyright/多智能体软件缺陷自动修复工作流进化与评测平台V1.0_软件设计说明书.pdf`](./software_copyright/%E5%A4%9A%E6%99%BA%E8%83%BD%E4%BD%93%E8%BD%AF%E4%BB%B6%E7%BC%BA%E9%99%B7%E8%87%AA%E5%8A%A8%E4%BF%AE%E5%A4%8D%E5%B7%A5%E4%BD%9C%E6%B5%81%E8%BF%9B%E5%8C%96%E4%B8%8E%E8%AF%84%E6%B5%8B%E5%B9%B3%E5%8F%B0V1.0_%E8%BD%AF%E4%BB%B6%E8%AE%BE%E8%AE%A1%E8%AF%B4%E6%98%8E%E4%B9%A6.pdf) |

---

## 二、答辩可视化核心素材索引

1. **真实开源缺陷自动修复三栏案例卡**（选自官方 300 题中单轮与 4 阶段静态流均失败、交互沙箱 6 步精准修复且 20/20 官方测试全通过的代表实例）：
   - [`case_card_sklearn_13779.png`](../results/pillar1_swebench_lite_300/defense_assets/case_card_sklearn_13779.png) / [`case_card_sklearn_13779.svg`](../results/pillar1_swebench_lite_300/defense_assets/case_card_sklearn_13779.svg)
2. **自动化单元测试与基准完整性验证绿字终端展示**：
   - [`pytest_260_passed_terminal.png`](../results/pillar1_swebench_lite_300/defense_assets/pytest_260_passed_terminal.png) / [`pytest_260_passed_terminal.svg`](../results/pillar1_swebench_lite_300/defense_assets/pytest_260_passed_terminal.svg)
3. **软件著作权《软件设计说明书》V1.0（含 5 张 300 DPI 中文系统架构/双闭环/进化/守卫/验证成效图）**：
   - [`software_copyright/多智能体软件缺陷自动修复工作流进化与评测平台V1.0_软件设计说明书.pdf`](./software_copyright/%E5%A4%9A%E6%99%BA%E8%83%BD%E4%BD%93%E8%BD%AF%E4%BB%B6%E7%BC%BA%E9%99%B7%E8%87%AA%E5%8A%A8%E4%BF%AE%E5%A4%8D%E5%B7%A5%E4%BD%9C%E6%B5%81%E8%BF%9B%E5%8C%96%E4%B8%8E%E8%AF%84%E6%B5%8B%E5%B9%B3%E5%8F%B0V1.0_%E8%BD%AF%E4%BB%B6%E8%AE%BE%E8%AE%A1%E8%AF%B4%E6%98%8E%E4%B9%A6.pdf)
4. **安全子图交叉 500 次配对兼容率与违规拦截对照图（300 DPI）**：
   - [`crossover_compatibility_comparison.png`](../results/defense_patches/crossover_compatibility_comparison.png) / [`crossover_compatibility_comparison.svg`](../results/defense_patches/crossover_compatibility_comparison.svg)
5. **Stage-1 定向变异 vs 随机变异跨 4 组实机基准消融总览图（300 DPI）**：
   - [`directed_mutation_ablation_overview.png`](../results/defense_patches/directed_mutation_ablation_overview.png) / [`directed_mutation_ablation_overview.svg`](../results/defense_patches/directed_mutation_ablation_overview.svg)
