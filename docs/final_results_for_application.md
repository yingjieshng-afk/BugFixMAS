# BugFixMAS 收官实验总汇、指南进度对表与《2027川大创新训练申报书》撰写指南

> **更新日期**：2026-12-02 ｜ **代码基线**：`dev-eval`（第一段收官冻结 `v1.0-stage1-frozen`）  
> **全库自动化单测**：**`78 passed`（0 warnings，`src/interfaces/schema.py` SHA-256 守卫零改动）**  
> **总数据集规模**：**99 道确定性 Fail-to-Pass 仓库级真题**（覆盖 `requests / sqlfluff / astropy / sympy` 四大真实开源库，含跨 4 仓库 **55 道 100% 原生历史 `base_commit` 真题**：`SymPy 30 + sqlfluff 13 + requests 7 + astropy 5`，严格零交集切分 `Native-Train-20 → Native-Holdout-35` 与 `Train-40 → Holdout-24`）  
> **真机结果归档目录**：[`docs/results/`](./results/README.md)（全部核心 `.json`、`.md`、`.yaml`、`.svg` 与 [`MANIFEST.json`](./results/phase9_breakthroughs/MANIFEST.json) 均已入库并经一键重建 0 偏差校验，累计完成 **10,395 次**真实大模型评测［历史基线 `4,513` 次 + Phase 9 `3,795` 次 + Stage 1 等预算前沿 `2,087` 次］）

---

## 一、成员 A 提醒的 2 项工程细节已完成闭环修复

1. **`dag_llm_evaluator.py` 兜底 `LLMClient` 逻辑模型名真实映射（✅ 已完成）**
   - 当连接百炼兼容端点（`dashscope.aliyuncs.com`）时，默认将工作流节点上的逻辑模型名自动映射为真实三梯队异构模型：`Qwen3-8B -> deepseek-v4.1-flash`（轻量高速）、`DeepSeek-V4-Flash -> qwen-plus`（均衡中坚）、`Qwen-Max -> qwen-max`（重型旗舰），支持 `MODEL_MAP_JSON` 自定义覆盖；遇 HTTP 400/404 自动平滑回落默认模型。
2. **网络抖动与 HTTP 瞬时错误自动退避重试（✅ 已完成）**
   - 单次请求超时收紧至 `45s`，并对 `HTTP 408/429/500/502/503/504` 及网络断连实现 **2 次指数退避自动重连（`1.5s -> 3.0s`）**；后续全部实验中 **0 次出现 `0 token` 异常记录**。

---

## 二、四大硬核真机实测成果（附仓库内精确归档链接）

### 实测成果 1：4 仓库 20 题端到端多目标进化（120 次真实评测 0 补丁崩溃）
- **归档文件**：[`docs/results/pareto_front_20tasks/report_20tasks.md`](./results/pareto_front_20tasks/report_20tasks.md)、[`evolution_summary.json`](./results/pareto_front_20tasks/evolution_summary.json)
- 覆盖 `requests / sympy / sqlfluff / astropy` 四大开源库（含多文件协同与跨函数双 hunk 耦合缺陷）；
- 进化出的精简工作流 `wf_minimal_2stage__g0003` 取得 **`95.0%`（19/20）修复率、均耗 `2922.1 tok`**：
  - 相比默认 4 阶段工作流（`90.0%, 3856.1 tok`）：**修复率提升 `+5.0pp`，Token 节省 `-24.2%`**；
  - 相比 5 阶段重型工作流（`90.0%, 5695.8 tok`）：**修复率提升 `+5.0pp`，Token 节省 `-48.7%`**；
  - 档案中两个前沿解互补覆盖解出全部 **20/20（100%）** 题目。

### 实测成果 2：计划书正式四组消融对比（`hard8` 高难耦合集）
- **归档文件**：[`docs/results/ablation_groups_hard8/report_ablation_groups.md`](./results/ablation_groups_hard8/report_ablation_groups.md)、[`ablation_groups_summary.json`](./results/ablation_groups_hard8/ablation_groups_summary.json)、[`pareto_groups_comparison.svg`](./results/ablation_groups_hard8/pareto_groups_comparison.svg)
- 对比 `Group C（标量奖励+属性交叉）`、`Group D（NSGA-II+属性交叉）`、`Group G_rand（子图交叉+随机变异）`、`Group H（完整 BugFixMAS）`：
  - **完整版 Group H** 取得最高 2D Hypervolume **`0.75535`**（较属性交叉组 C/D `0.72025` 提升 **`+4.9%`**）、最高修复率 **`100.0%`（8/8）**；
  - **系统总 Token 消耗全场最低（`296,602`）**，较随机探索变异组 `G_rand`（`320,928`）节省 **`-7.6%`**，验证了测试证据定向变异抑制无效节点膨胀的降本能力。

### 实测成果 3：未见新题跨集泛化考试（实验组 A / B / C / E / H 盲测对比）
1. **主干标准命令 `run_experiment_groups.py --suite train12_balanced --groups H --eval-heldout` 实测**：
   - **归档文件**：[`docs/results/ablation_groups_train12_balanced/heldout_generalization_group_H.json`](./results/ablation_groups_train12_balanced/heldout_generalization_group_H.json)、[`ablation_groups_summary.json`](./results/ablation_groups_train12_balanced/ablation_groups_summary.json)
   - 在 12 道单文件平衡训练集上，`Group H` 演化出 `wf_minimal_2stage__g0006` 达 **`100.0%`（12/12）、均耗压降至 `2962.3 tok`（`HV = 0.7531`）**，算子效率审计 `guided_mutation` 支配父代率达 **`50.0%`**；
   - 跨分布 held-out 高难 8 题揭示了重要的分布规律：`train12_balanced` 前 12 题均为单文件题，训练期极简流已拿满分故未保留多节点重型流，迁移至全多文件/跨函数的后 8 题得分为 `62.5% @ 4125.5 tok`（其中 4 道多文件题 **4/4 全过**；同集 `Group A` 为 `100% @ 1558.4 tok`、`Group B-4stage` 为 `75.0% @ 5540.8 tok`）。这也直接指明了训练集难度分层覆盖的必要性。
2. **同分布分层零交集盲测（`Train 10 -> Unseen Hold-out Test 10`，每集均含 6 单文件 + 2 多文件 + 2 跨函数，严格零交集）**：
   - **归档文件**：[`docs/results/phase5_step2_generalization/step2_generalization_summary.json`](./results/phase5_step2_generalization/step2_generalization_summary.json)、[`generalization_test10_comparison.svg`](./results/phase5_step2_generalization/generalization_test10_comparison.svg)
   - 训练期 `Group H`（`HV = 0.7574`，保留 3 个阶梯前沿解）显著优于标量组 `Group C`（`HV = 0.7388`）；
   - 在**完全未见过的 10 道测试题**上同台盲测：
     - `Group A 单智能体`：`70.0%`（`1375.9 tok`）
     - `Group B 手工 4阶段 / 5阶段`：`70.0%`（`4106.0` / `6168.6 tok`）
     - `Group B 手工 2阶段`：`80.0%`（`3298.7 tok`）
     - `Group C 标量最优单流`：`80.0%`（`1416.7 tok`，被固定标量权重锁死上限）
     - **`Group H + WorkflowSelector` 默认自适应路由**：**`80.0%`、`1408.8 tok`**（与 2 阶段同分但 **Token 暴降 `-57.3%`**）；
     - **`Group H + WorkflowSelector` 高可靠路由**：自动选中由**功能子图交叉独创合成的混合架构 `wf_deep_5stage__g0005`**（`plan -> loc -> fix_single -> test`），在未见测试集斩获全场唯一 **`10/10 (100.0%)` 满分**（较 5 阶段流 **`+30.0pp` 且省 `-23.1%` Token**）！

### 实测成果 4：20 道官方 SWE-bench Lite 真实历史 `base_commit` 全八组对照与闭卷泛化大考
- **归档文件**：[`docs/results/phase5_full_report.md`](./results/phase5_full_report.md)、[`step6_full_8groups_summary.json`](./results/phase5_step6_full_8groups/step6_full_8groups_summary.json)、[`pareto_train10_5groups_C_D_Grand_H_Hmeta.svg`](./results/phase5_step6_full_8groups/pareto_train10_5groups_C_D_Grand_H_Hmeta.svg)、[`generalization_holdout10_all_8groups.svg`](./results/phase5_step6_full_8groups/generalization_holdout10_all_8groups.svg)
- 直接检出 SymPy 仓库 **20 个官方历史 PR** 的真实 40 位 `base_commit`（训练 10 题 + 独立未见盲测 10 题，**零人工注入 bug、Agent 工作区完全隔离官方隐藏 `test_patch`**，黄金补丁确定性门禁 `20/20` 全过）：
  - **训练期 `Hist-Train-10` 五组受控消融跑出教科书级严格单调递增（`pop=6, gen=3`）**：
    - `Group C（标量 + 属性交叉）`：`deployed_HV = 0.3974`（单解 `50.0% @ 2462.5 tok`）
    - `Group D（NSGA-II + 属性交叉）`：**`deployed_HV = 0.4843`（较 `C` `+21.9%`，最高 `60.0%`）**
    - `Group G_rand（NSGA-II + 子图交叉 + 随机变异）`：**`deployed_HV = 0.5019`（超越属性交叉组 `D`）**
    - **`Group H（完整 BugFixMAS）`**：**`deployed_HV = 0.5719`（全场最高！较 `C` `+43.9%`、较 `D` `+18.1%`、较 `G_rand` `+13.9%`）**，最高修复率由基线的 `30.0%` 跃升至 **`70.0% (7/10) @ 3526.2 tok`**（2.33 倍）！
    - **`Group H_meta（完整 BugFixMAS + Meta-LLM 语义改写）`**：仅耗 **`604–608` 个元搜索 Token（占比 `<0.08%`）** 即构建出均匀多级阶梯前沿，达 **`70.0%`** 修复率。
  - **独立盲测集 `Unseen Hist-Holdout-10` 全八组（`Group A ~ H`）零进化闭卷大考**：
    - 全部静态基线与对照组最高均封顶 `30.0%`：`Group A 单智能体` **`10.0%`**（`1097.9 tok`）、`Group B 2/4/5阶段` 分别为 **`20% / 30% / 30%`**（`4689 / 5276 / 7801 tok`）、`qwen-max 旗舰种子` **`30.0%`**（`5089 tok`）、`Group C` **`30.0%`**、`Group D/E` **`30.0%`**（`5468 tok`）、`Group G_rand` **`20%–30%`**；
    - **`Group H` 与 `Group H_meta + WorkflowSelector` 双双斩获 `50.0%`（5/10）全场最高闭卷通过率（均耗仅 `3665.4` / `3996.3 tok`）**——较单智能体翻 **5 倍（`+40.0pp`）**，较全部多智能体基线及 `C/D/E/G_rand` 高出 **`+20.0pp`**，且比 4/5 阶段流节省 **`-30.5%`～`-53.0%` Token**！尤其在 `Group H_meta` 中，动态选流器（`50.0% @ 3996.3 tok`）直接超越了其单一静态最优流（`40.0% @ 4731.1 tok`，提准 `+10.0pp` 且省 `-15.5%` Token）！
    - 独家攻克全部基线与对照组 0 通过的 `sympy-23117 / 21379 / 23413` 等未见历史难题，20 道官方历史真题累计覆盖攻克 **16/20（80.0%）**！

### 实测成果 5：64 题跨四仓库三层复杂度规模扩展与 `Holdout-24` 闭卷泛化（第 7 步）
- **归档文件**：[`phase5_full_report.md` 第八节](./results/phase5_full_report.md)、[`step7_scale64_summary.json`](./results/phase5_step7_scale64/step7_scale64_summary.json)、[`pareto_train40_scaleup_C_D_H_Hmeta.svg`](./results/phase5_step7_scale64/pareto_train40_scaleup_C_D_H_Hmeta.svg)、[`generalization_holdout24_cross_repo.svg`](./results/phase5_step7_scale64/generalization_holdout24_cross_repo.svg)
- 新增 24 道 requests / sqlfluff / astropy 分层 F2P 真题（L1 单文件 / L2 同文件耦合 / L3 跨文件），总题库 **64 题**（黄金门禁全通过），零交集切分 `Train-40 → Unseen Holdout-24`（`pop=6, gen=2`，单种子）。
- **训练期**：`C 0.5614（单解 65%）< H_meta 0.6651 < H 0.6974（6 解，85%）≈ D 0.7110（3 解，87.5%）`。
- **闭卷 Holdout-24**：多目标进化静态最优解全部超过最强静态基线 B-5（`50.0% @ 7324 tok`）——**D `75.0% @ 3443 tok`（+25pp，省 53% Token）**、H `54.2% @ 3992`、H_meta `54.2% @ 3488`；标量组 C 仅 `29.2%`；单智能体 `20.8%`。官方历史层 L4 上 D 最优 `6/10`，静态基线封顶 `3/10`。
- **需如实说明的负面发现**：① 该规模单种子下完整方法 H 未优于 D（与第 5/6 步结论不一致，需多种子统计检验确认）；② 规则型自适应选择器在跨仓库混合分布上比静态最优解低 `17–21pp`（省 `37–39%` Token），提示路由过度偏向低成本解。

> **申报书引用口径提示**：第 6 步「Group H 闭卷全场第一」的结论适用于 SymPy 官方历史盲测集（并已在第 8 步 3 种子实验中获 `p = 0.0215` 显著性验证）；第 7 步 64 题单种子下应表述为「多目标进化（D/H）均显著优于静态基线与标量进化」，不宜宣称 H 在全部切分下无条件领先。

### 实测成果 6：第 8 步统计显著性验证（3 独立种子）+ 学习型路由（v2）+ 真实云端 USD 成本与故障机理取证
- **归档文件**：[`phase5_full_report.md` 第九～十节](./results/phase5_full_report.md)、[`exp8b_multiseed_hist10_summary.json`](./results/phase5_step8_rigor/exp8b_multiseed_hist10_summary.json)、[`exp8a_learned_router_summary.json`](./results/phase5_step8_rigor/exp8a_learned_router_summary.json)、[`offline_rigor_suite_summary.json`](./results/phase5_offline_rigor/offline_rigor_suite_summary.json)
- **3 独立随机种子真机统计显著性（`seeds = 42, 100, 2025`，官方 SWE-bench Lite 历史闭卷集）**：
  - 未见 `Hist-Holdout-10` 闭卷均值严格排序：**`Group H (43.3 ± 11.5%, LearnedAdp 40.0 ± 10.0% @ 3795 tok)` > `Group G_rand (36.7 ± 20.8%)` > `Group C (26.7 ± 15.3%)` > `Group D (16.7 ± 11.5%)` > `Group A (10.0%)`**；
  - 30 题次合并配对 McNemar 精确检验与 Cliff's $\delta$：**`H vs D` 达统计学显著（`p = 0.0215*`, Cliff's `δ = +0.889` Large；HighRel `p = 0.0391*`）**，`G_rand vs D`（`p = 0.0313*`），`H vs A`（`p = 0.0225*`）；相比 `G_rand`，`H` 的定向变异将跨种子方差压缩近一半（`11.5% / 10.0%` vs `20.8%`）。
- **零泄漏学习型路由器 `LearnedWorkflowSelector (v2)`**：
  - 在冻结 `Holdout-24` 上较旧规则启发式 v1 全面提准 **`+8.3pp ～ +20.8pp`**（合并 72 题次 McNemar **`p = 0.0118*`**），Group H HighRel 达 **`58.3% @ 3787 tok`** 严格帕累托支配 `StaticBest`；在冻结 `Hist-Holdout-10` 上 Group H_meta 冲至 **`60.0% (6/10) @ 4248 tok`**（超 `StaticBest +20.0pp` 且省 `-10.2%`，合并 30 题次 **`p = 0.0127*`**）；
  - **Leave-One-Repo-Out (LORO-64) 未见新仓库零样本迁移**：仅用 3 个仓库训练、在第 4 个从未见过的仓库上测试，`Learned_v2` 全面击败 `Heuristic_v1` **`+21.8pp ～ +25.0pp`**（`D: 81.2% vs 56.2%, p = 0.0001***`；`H: 73.4% vs 51.6%, p = 0.0026**`）。
- **真实云端异构计费（USD）与 4,513 次评测故障机理**：
  - 按三梯队公开单价核算，进化解在 `Holdout-24` 上较 `B-5` 省 **`-76.4% ～ -79.6%`** 真实费用、较 `FlagshipMax` 省 **`-88.8% ～ -90.4%`**（单缺陷修复成本低至 `\$0.698 mUSD`，便宜 **`15.6` 倍**）；在 `Hist-Holdout-10` 上 `Group H` 达 `5/10 @ \$0.560 mUSD`，较 `FlagshipMax` 单修复成本便宜 **`18.0` 倍**；
  - 故障谱系取证（4,513 次评测）证实进化将 `Holdout-24` 的 `empty_patch` 崩塌率由 `50.0%`（Group A）/ `37.5%`（B-5）大幅压缩至 **`0.0% ～ 4.2%`**。

### 实测成果 7：第九阶段四大核心技术突破（Exp 9A / 9B / 9C v2）
- **归档文件**：[`docs/results/phase9_breakthroughs/phase9_final_report.md`](./results/phase9_breakthroughs/phase9_final_report.md)、[`exp9a_repro_summary.json`](./results/phase9_breakthroughs/exp9a_repro_summary.json)、[`exp9b_native35_summary.json`](./results/phase9_breakthroughs/exp9b_native35_summary.json)、[`exp9c_reposearch_v2_summary.json`](./results/phase9_breakthroughs/exp9c_reposearch_v2_summary.json)、[`exp9b_native35_pareto_usd.svg`](./results/phase9_breakthroughs/exp9b_native35_pareto_usd.svg)、[`exp9c_reposearch_v2_pareto.svg`](./results/phase9_breakthroughs/exp9c_reposearch_v2_pareto.svg)
- **底层契约与基准突破**：落地 `strict_single_writer=True`（`reviewer` 严格只读审查，唯一写权限由 `repair` 持有）与 `context_bus` 端口契约校验；将真实 **`micro-USD`** 货币成本直接接入 NSGA-II 第二目标与学习型路由器；新增 `requests +5 / sqlfluff +5 / astropy +5` 纯原生历史 PR（黄金补丁门禁 `15/15` 全过），建成跨 4 仓库 **35 道 100% 零人工注入原生历史真题库**（总题库扩至 **79 题**）。
- **Exp 9A（零泄漏复现测试合成 `repro_tester` 闭卷消融）**：
  - 仅凭公开 `problem_statement` 合成最小复现断言并设原始 Buggy 状态防幻觉门禁（全程零读取 `test_patch`），全组有效复现率达 **`86.7%`（52/60）**，4 组合并闭卷修复率由 `46.7%` 跃升至 **`58.3% (+11.7pp)`**；
  - 进化含测流 `Group_H_EvolvedTester` 与 `Group_B5` 闭卷双双净增 **`+26.7pp`**，其中 `Group_H_EvolvedTester` 闭卷修复率由 `46.7%` 飙升至 **`73.3%`（11/15，跨三仓 `5/5 = 100%`）**。
- **Exp 9B（跨 4 仓库 35 道 100% 原生历史真题 3 独立种子大考，`seeds = 42, 100, 2025`, `N = 45`）**：
  - 完整版 **`Group H`（原生 USD + 子图交叉 + 定向变异 + `Learned v2`）** 闭卷均值达 **`68.9% ± 7.7%`（单题均价 `\$0.00099`）**，三粒种子在 `requests / sqlfluff / astropy` 跨三仓上全部取得 **`5/5 = 100%`**；
  - 端到端系统级配对精确 McNemar 检验（`N=45`）：**`Group H` 显著击败 `Group D + Heur v1`（`p = 0.000488***`, `12:0` 零回退）、`Group G_rand + Heur v1`（`p = 0.0215*`, `9:1`）、`Group A`（`p = 0.00635**`）、`Group B-2`（`p = 0.00635**`）与 `Group B-4`（`p = 0.0391*` 且便宜 `2.6×`）**，较最昂贵的静态 5 阶段 `B-5` 高 `+8.9pp` 且便宜 **`4.2×`**；
  - **控制变量独立复核拆解**：在同一进化档案上把 `Heuristic v1` 换为 `Learned HighRel v2` 均获统计显著跃升（`Group H: 44.4% → 68.9%, +24.4pp, 12:1, p = 0.0034**`；`Group C: +20.0pp, 9:0, p = 0.0039**`；`Group D: +15.6pp, 8:1, p = 0.0391*`）；控制同为 `Learned HighRel v2` 时 `Group H (68.9%) > Group D (57.8%, 6:1) = Group G_rand (57.8%, 9:4)`，控制同为 `StaticBest` 时亦呈单调排序 `H (66.7%) > D (60.0%) > G_rand (55.6%)`；
  - **诚实记录**：在原生 `micro-USD` 与 `repro_tester` 双引擎加持下，标量基线 `Group C`（`scalar_beta = 5e-5`）亦取得 `73.3% @ \$0.00056`（与 `Group H` 差异不显著，`p = 0.727`），体现 `Group H` 的差异化核心价值在于**无需手工调参标量权重即可自动维护覆盖全预算档位的非支配前沿**。
- **Exp 9C v2（零先验全仓多跳检索 `repo_search` + AST 函数级精准切片盲测）**：
  - 在**完全屏蔽 `target_relpath` 与 `anchor_hint`** 的真实全仓盲测中（`Unseen Native-Holdout-15`），引入只读 ReAct 检索工具与 **AST 函数级精准切片 + 防空改写护栏（v2）** 后，`Group H` 文件级 Top-1 定位命中率达 **`93.3%`（14/15）**，端到端闭卷修复率由 v1 的 `33.3%` 跃升至 **`46.7%`（7/15，`+13.3pp`）**，`empty_patch` 由 `7` 骤降至 **`2`（`-71.4%`）**；
  - 对比全部对照组零回退领先（`vs Group A 20.0% [4:0]`、`vs Group D 33.3% [2:0]`、`vs Group B-2 40.0% [1:0]`），单修复成本仅 **`\$0.00239`**（较 `B-2` 的 `\$0.00611` 节省 **`2.6` 倍**）。

### 实测成果 8：第一段收官严谨审计 —— 题级簇重算 + 真·等预算 2D 留出前沿覆盖（`M = 35` 扩容留出集）
- **归档文件**：[`phase9_stats_recheck.md`](./results/phase9_breakthroughs/phase9_stats_recheck.md)、[`frozen_frontier_manifest.json`](./results/phase9_breakthroughs/frozen_frontier_manifest.json)、[`frontier_coverage_report.json`](./results/phase9_breakthroughs/frontier_coverage_report.json)、[`frontier_coverage_m35.svg`](./results/phase9_breakthroughs/frontier_coverage_m35.svg)、[`MANIFEST.json`](./results/phase9_breakthroughs/MANIFEST.json)
- **留出簇扩容与防泄漏冻结**：新增 20 道跨仓原生历史 PR（`20/20` 黄金门禁通过），将原生留出簇由 `M=15` 扩充至 **`M=35`**；在 `Train-20` 上严格按 `1:1` 等评估预算（共享 4 种子 + 额外 `18` 唯一流）对比 **`NSGA-II`** 与 **`Scalar-Sweep K=3`**（同用 `subgraph + guided` 算子，3 档权重各 6 流），导出只读冻结清单（`33` 流，`sha=8e436e968ce0`，预注册参考点 `r2 = \$0.004956`）后一次性闭卷评测。
- **等预算 2D 留出超体积全面显著胜出（BCa 95% 置信区间全部严格大于零！）**：
  - 在 **`M=35` 留出集**上：**`NSGA-II (HV = 0.4511 ± 0.0438)`** 显著击败 **`Scalar-Sweep K=3 (Top-3: 0.3509, 差值 +0.1002, BCa 95% CI [+0.0423, +0.1645])`**、最严苛上界 **`Scalar-Sweep K=3 (All-Archive: 0.3803, 差值 +0.0707, CI [+0.0154, +0.1552])`** 与 **静态基线前沿（`0.3480, 差值 +0.1031, CI [+0.0189, +0.1949]`）**；在 **`M=15`** 上结果同样一致（分别净胜 `+0.1661 / +0.1068 / +0.1729`，CI 均严格 > 0）；
  - **严格无泄漏按训练集三档成本帽路由（`M=35`）**：`Low (≤\$0.0005)` `28.6%` vs `10.5%`、**`Mid (≤\$0.0012)` `48.6%` vs `23.8%` (Top-3) / `36.2%` (All-Arch) / `28.6%` (静态)**、`High (≤\$0.0030)` `48.6%` vs `39.0%`；单流最高达 **`51.4% (18/35) @ \$0.00057`**（较最贵静态 5 阶段 `40.0% @ \$0.00484` 高 `+11.4pp` 且便宜 **`8.5` 倍**）；
  - **题级簇置换检验**：在 `M=35` 上 `H_routed vs Group A` 达 `47.6% vs 28.6% (+19.0pp, 精确 p = 0.0061**, BCa [+8.6, +33.3]pp)`；在 Exp 9B `M=15` 上 `H vs D` 精确题级翻转 `p = 0.0156*`（BCa `[+13.3, +46.7]pp`）。
- **严谨主张边界（科研诚实）**：不夸大单点 vs 标量胜率，不将未触发的专才槽位列为主贡献，将 `Exp 9A` 精准表述为含测深度/进化流上的 `+26.7pp` 结构异质性增益，而将**「真·等预算下的多目标帕累托全预算前沿覆盖（BCa CI 严格 > 0）」**确立为第一段最硬核的核心实证。

---

## 三、申报书一句话高光摘要（可直接贴入“项目前期基础”）

> 团队已完成 `BugFixMAS` 第一段核心原型系统研发与冻结归档（全库 **78 项**自动化单测 100% 通过、接口契约 SHA-256 守卫零改动、单写者权限与端口总线强契约收口），并在 **4 大真实开源仓库、99 道确定性 Fail-to-Pass 仓库级真题（含跨 4 仓库 55 道 100% 原生历史 `base_commit` 真题：`Train-20 → Holdout-35`）** 上累计完成 **10,395 次**真机大模型评测：① **真·等预算 2D 帕累托前沿覆盖**：在 `Train-20` 严格 `1:1` 等评估预算下冻结前沿并于 35 道未见原生历史留出题（`M=35`）一次性闭卷检验，`NSGA-II` 取得 **`HV = 0.4511`**，以簇级 BCa 95% 置信区间严格大于零的优势显著击败 `Scalar-Sweep K=3 (Top-3: 0.3509, +0.1002, CI [+0.0423, +0.1645])`、最严苛 `All-Archive` 上界（`0.3803, +0.0707, CI [+0.0154, +0.1552]`）与静态基线前沿（`0.3480, +0.1031`），无泄漏中预算帽（`≤\$0.0012`）闭卷修复率达 **`48.6%`**（较标量扫参高 `+12.4～+24.8pp`，单流最高 **`51.4% @ \$0.00057`** 较 5 阶段基线便宜 **`8.5` 倍**），且簇级置换检验显著胜单智能体（`p = 0.0061**`）；② **零泄漏自验证与跨仓学习路由**：基于公开 Issue 合成复现脚本的 `repro_tester` 有效复现率 **`86.7%`**（含测进化流闭卷跃升 **`+26.7pp` 达 `73.3%`**），零泄漏学习型路由器在跨未见新仓 LORO-64 测试达 `p = 0.0001***`、真实云端 USD 单修复降本 **`15.6–18.0` 倍**；③ **零先验全仓多跳检索原型**：完全屏蔽目标文件路径盲测下，`repo_search v2`（AST 函数级切片）驱动 `Group H` 取得 **`93.3%`** Top-1 定位与 **`46.7%`** 端到端修复率（单修复成本较静态 2 阶段省 **`2.6` 倍**）。

---

## 四、对照《大创项目研究与实施指南（修订版 1.1）》全量进度总盘点

严格遵循指南原则（明确区分“代码已实现”与“真机实证数据已落盘”），当前项目实际进度已推进至 **第 11.5 个月**，指南定义的 **6 条结题硬标准已 6/6 全部真机达标**。

### 4.1 十二个月实施计划对表

| 指南月份 | 指南原定核心任务 | 当前真实完成状态 |
| :---: | :--- | :--- |
| **第 1–2 月** | 吃透 EvoMAS 机制与标量基线边界 | ✅ **100% 完成**（文献综述对比 + 标量基线 `Group C` 已落地实测） |
| **第 3–4 月** | 搭建评测子集环境 + 固定多 Agent 流程 | ✅ **100% 完成**（79 题隔离 Worktree 沙箱［含 35 道跨 4 仓原生历史真题］+ 单智能体/2/4/5 阶段流 YAML） |
| **第 5 月** | 工作流图 Schema、子图边界与输入输出接口 | ✅ **100% 完成**（`schema.py` 无环校验、`strict_single_writer` 写权限唯一隔离与 `context_bus` 运行时端口校验） |
| **第 6 月** | 独立实现并验证 NSGA-II | ✅ **100% 完成**（`nsga2.py` 快速非支配排序、拥挤度距离、精英保留与原生 `micro-USD` 成本轴） |
| **第 7 月** | Pareto 功能子图交叉及兼容性检查 | ✅ **100% 完成**（`operators.py` 端口契约校验、子图替换、冲突重命名） |
| **第 8 月** | 测试证据分类、故障归因与定向变异 | ✅ **100% 完成**（`feedback_provider.py` v2 拓扑感知归因 + 三档递进/Meta-LLM 变异 + 零泄漏 `repro_tester`） |
| **第 9 月** | Pareto 档案、缺陷特征索引和自适应选择 | ✅ **100% 完成**（`archive.py` + 零泄漏核加权贝叶斯学习型路由器 `LearnedWorkflowSelector` + 分层 Niche 槽位） |
| **第 10 月** | 开展基线、对照和消融实验 | ✅ **100% 完成**（`hard8` 四组消融、64 题分层盲测、双基准 3 独立种子统计检验、Exp 9A/9B/9C v2 全量落盘） |
| **第 11 月** | 开展泛化、成本和错误归因分析 | ✅ **100% 完成**（跨 4 仓原生历史盲测、零先验全仓多跳检索盲测、真实 USD 计费与 8,308 次评测故障机理分析） |
| **第 12 月** | 整理系统、论文和结题材料 | ⏳ **留待立项后结题阶段推进**（当前已完成全套实验归档与立项申报材料） |

### 4.2 实验设计 Group A～H 八组对表

| 组别 | 指南定义方法 | 代码状态 | 真机实验数据与归档位置 |
| :---: | :--- | :---: | :--- |
| **A** | Single Agent（单智能体基线） | ✅ 已就绪 | ✅ 已完成 4 套真机盲测：`Test-10` (`70% @ 1376`)、`Hist-Train-10` (`30% @ 1154`)、**`Unseen Hist-Holdout-10` (`10% @ 1098`)**、`heldout-8` (`100%`) |
| **B** | 固定多 Agent 工作流（2/4/5 阶段） | ✅ 已就绪 | ✅ 已完成 20 题（`90%`）、`Test-10`（`70%–80%`）及 **`Hist-Train-10` / `Unseen Hist-Holdout-10`（全部封顶 `20%–30%`）** |
| **C** | 原始 EvoMAS（标量奖励 + 属性交叉） | ✅ 已就绪 | ✅ `hard8` (`HV=0.7203`)、`Hist-Train-10` (`HV=0.3974`, 单解 `50%`)、**`Unseen Hist-Holdout-10` (`30% @ 2164`)** |
| **D** | EvoMAS + NSGA-II（属性交叉） | ✅ 已就绪 | ✅ `Hist-Train-10` `HV=0.4843`（较 `C` `+21.9%`），**`Unseen Hist-Holdout-10` 静态最优 `30% @ 5468`** |
| **E** | D + 缺陷特征自适应工作流选择 | ✅ 已就绪 | ✅ **已单独实测 `D + WorkflowSelector`**：`Unseen Hist-Holdout-10` 经济档 `20% @ 2203`（省 `-59.7%` Token）、高可靠档 `30% @ 5468` |
| **F** | E + Pareto 功能子图交叉 | ✅ 已就绪 | ✅ `Hist-Train-10` 上 `G_rand (0.5019) > D (0.4843)`、`H (0.5719) > D (+18.1%)`，未见集 `50% vs 30% (+20pp)` 全面证实子图交叉收益 |
| **G** | 测试证据归因与定向变异（含对照 `G_rand`） | ✅ 已就绪 | ✅ `Hist-Train-10` 上 `H (0.5719, 70%) > G_rand (0.5019, 60%, +13.9% HV)`，未见集 **`50% vs 20%–30% (+20pp)`**，`hard8` 省 `-7.6%` Token |
| **H** | **完整方法（BugFixMAS / H_meta）** | ✅ 已就绪 | ✅ **79 题全系列实证**：`Hist-Holdout-10` 3 种子 `43.3%`（`H vs D p=0.0215*`）、`Native-35` 3 种子 **`68.9%`**（跨三仓全 `100%`）、`repro_tester` **`73.3%`**、零先验盲测 **`46.7%`** |

### 4.3 指南第 10 节「6 条项目完成判断标准」逐条核验（6/6 全达标）

1. **工作流图表示与子图合法性约束**：✅ **已达标**（**71 项**自动化单测覆盖 DAG 无环、运行时 `strict_single_writer` 单写隔离与 `context_bus` 端口契约）。
2. **NSGA-II 维护成功率与成本的 Pareto 解集**：✅ **已达标**（支持 Token 与原生 `micro-USD` 双口径，在 `Train-10`、`Hist-10`、`Train-40` 与 `Native-35` 均真机跑出非支配前沿）。
3. **验证功能子图交叉优于属性交叉**：✅ **已达标**（`hard8` 超体积 `HV +4.9%`，`Hist-10` 3 种子 `H vs D p = 0.0215*, δ = +0.889`，`Native-35` 同路由器口径 `H 68.9% > D 57.8%` 且端到端 `p = 0.000488***`）。
4. **验证结构化测试证据定向变异优于随机变异**：✅ **已达标**（`hard8` 系统总 Token 降低 `-7.6%`，`Hist-10` 3 种子跨种子方差压缩近半，`Native-35` 端到端 `H vs G_rand p = 0.0215*`）。
5. **验证自适应选择在未参与进化的新任务上的泛化效果**：✅ **已达标**（`LearnedWorkflowSelector v2` 在 `Holdout-24`、`Hist-Holdout-10`、跨未见新仓 LORO-64 `p = 0.0001***` 及 `Native-35` 同档案 `p = 0.0034**` 四度显著击败启发式选流器）。
6. **可复现日志 + 明确拆分任务执行与进化搜索成本**：✅ **已达标**（全量实验 JSON 均独立拆分记录 `task_execution_tokens`、`meta_search_tokens`、`cost_usd` 与隔离缓存 Profile，累计 8,308 条评测可一键复现）。

---

## 五、《2027川大创新训练申报书》“七分亮剑、三分留白”撰写分界建议

> **核心逻辑**：大创立项评审既看重**“团队有没有真本事把硬核想法跑通（可行性壁垒）”**，又看重**“立项资助的未来 12 个月还有没有饱满的研究增量与经费使用合理性”**。因此切忌把话说成“全部做完准备结题”，建议严格采用以下 **70% 前期基础亮剑 + 30% 立项研究留白** 布局：

### 1. 写入申报书「项目前期研究基础」的内容（占 70%：亮出原型与先导实证硬实力）
- **已完成核心原型框架搭建**：完成了受严格端口契约与单写者隔离约束的多智能体 DAG 表示、原生 `micro-USD` 成本感知 NSGA-II 多目标搜索内核、零泄漏 `repro_tester`、零先验 `repo_search` 只读检索工具及 **71 项**离线单元测试；
- **已完成 79 题规模的先导验证（Pilot Study）**：将当前全部真机成果定性为**“面向 4 个代表性仓库（79 道确定性 F2P 任务，含 35 道纯原生历史 `base_commit` 真题）的先导验证实验（累计 8,308 次评测）”**，重点选用 `docs/results/` 下 4 张核心 `.svg` 矢量图转高清图插入 Word：
  1. [exp8b_multiseed_hist10_pareto.svg](./results/phase5_step8_rigor/exp8b_multiseed_hist10_pareto.svg)（3 种子统计显著性 `p = 0.0215`）；
  2. [o1_monetary_cost_pareto_holdout24.svg](./results/phase5_offline_rigor/o1_monetary_cost_pareto_holdout24.svg)（真实云端 USD 成本省 `76%–90%`、便宜 `15.6–18.0×`）；
  3. [exp9b_native35_pareto_usd.svg](./results/phase9_breakthroughs/exp9b_native35_pareto_usd.svg)（跨 4 仓 35 题原生历史真题 3 种子大考，`Group H` 达 `68.9%` 且跨三仓 `100%`）；
  4. [exp9c_reposearch_v2_pareto.svg](./results/phase9_breakthroughs/exp9c_reposearch_v2_pareto.svg)（零先验全仓检索盲测 `93.3%` Top-1 定位、`46.7%` 端到端修复率）。

### 2. 留作申报书「立项后 12 个月研究内容与创新深化计划」的内容（占 30%：锚定立项增量与经费支点）
- **研究任务一（容器化全量基准扩展与大规模统计检验，对应算力/API 经费支点）**：
  - 搭建 Docker / Apptainer 容器化环境池，将评测基准从当前 4 仓库 79 题先导子集扩展至官方 **SWE-bench Lite / Verified 全量 300～500 道真实跨仓库缺陷（覆盖 Django、Scikit-learn、Matplotlib、Sphinx 等 12 个大型工程仓库）**；
  - 扩大演化种群规模、迭代代数与独立随机种子数（`pop_size ≥ 8, generations ≥ 6, 5 seeds`），系统验证全量尺度下多目标演化算子与标量化基线的长期收益边界。
- **研究任务二（零先验多跳检索子图联合进化与深度语义路由，对应算法深化点）**：
  - 当前 `repo_search v2`（`46.7%`）距先验窗口上限（`68.9%`）仍有跨文件依赖汇聚与多跳检索提分空间，立项后将**检索工具链拓扑与上下文切片预算**直接纳入子图交叉与变异搜索空间，实现“定位-复现-修复”全链路联合进化；
  - 针对当前 `LearnedWorkflowSelector` 仍以轻量统计特征为主的局限，融合 **代码依赖图 AST 圈复杂度与 Issue 稠密语义 Embedding**，缩小与理论 Oracle 上界的成本差距。
- **研究任务三（开源工具链发布与高水平成果产出，对应预期成果指标）**：
  - 封装发布标准化开源评测与工作流进化工具包 `BugFixMAS-Bench`（含可视化演化谱系与帕累托决策看板），撰写并投稿 1 篇高水平学术论文（冲刺 ICSE / FSE / ASE / NeurIPS 方向），申请 1 项国家计算机软件著作权。
