# BugFixMAS 第九阶段（Phase 9）四大技术突破与深度优化全景实验报告（3 种子 + AST 切片最终版）

- **最终收官时间**：2026-12-01 15:15 (+08:00)
- **执行账号**：`[账号B]`（代码分支：`dev-eval`，`src/interfaces/schema.py` **零改动**，全量回归单元测试 **`71/71` 全绿**）
- **评测缓存与数据完整性**：
  - `outputs/phase5_eval_cache.json` 共 **8,308** 条单题评测记录；
  - 历史基线 Profile 100% 完好无损（`hetero_v1`: 503 + `hetero_hist_v2`: 2,364 + `hetero_scale64_v1`: 1,646 = **4,513** 条，零写入污染）；
  - Phase 9 严格隔离 Profile 共 **3,795** 条真实 LLM 闭环评测记录：`hetero_phase9_norepro_v1`（60）、`hetero_phase9_repro_v1`（3,600）、`hetero_phase9_reposearch_v1`（60）、`hetero_phase9_reposearch_v2`（75）；
  - 细粒度遥测缓存 `outputs/phase9_breakthroughs/phase9_telemetry_cache.json` 共 **1,648** 条记录。

---

## 一、Phase I 四大结构性突破 + `repo_search` v2 工程验收（100% 完成，0 API）

| 突破模块 | 核心改动与验收结果 |
| :--- | :--- |
| **I-1 契约收口与 B-7 清理** | 清除历史题库写死 Python 解释器路径并补齐 `_resolve_worktree_python` 存在性回退；启用 `strict_single_writer=True` 阻断 `reviewer` 直接改写工作区并转 `REJECT` 回流 `repair`；实装 `context_bus[data_key]` 与 `SubgraphPortSpec.required_fields` 端口契约校验。 |
| **I-2 零泄漏复现测试合成（`repro_tester`）** | 在完全不可见隐藏 `test_patch` 条件下基于公开 Issue 描述与原始 Buggy 源码合成 `_bugfixmas_repro.py`，先在未打补丁原始快照上通过防幻觉门禁，再对候选补丁执行 `py_compile -> repro_script -> module_pytest` 双门禁拦截重试，并在 `finally` 中强制清理临时脚本杜绝 `git diff` 污染。 |
| **I-3 原生 USD 成本轴 + 分层 Niche 专才档案** | 在 `EngineConfig` 实装 `cost_metric="usd"`（以 `micro-USD` 参与 NSGA-II / Hypervolume / 拥挤度）与 `ParetoArchive(niche_slots=2)` 高难子集专才保底，并使 `LearnedWorkflowSelector` 原生对齐 `micro-USD` 后验成本估计。 |
| **I-4 零先验全仓多跳检索（`repo_search` v1 → v2 AST 精准切片）** | v1 构建纯标准库 + `git grep` + `ast` 只读沙箱检索工具链 + 隐藏测试拒绝名单 + 3 轮 ReAct 定位；**v2 优化版**进一步引入 `extract_ast_enclosing_spans` / `extract_symbol_hints_from_text` / `extract_line_hints_from_observations`，将 `localizer` 真实 `read_file_span` / `search_code` 观测与 `SYMBOL:` 锚定至完整 AST 函数体切片直传 `repair`，并增加多块无变更子块跳过与防空改写/防截断重试护栏。 |
| **I-5 跨 4 仓库 35 道 100% 原生历史真题库** | 加深拉取并挖掘 `requests`(+5)、`sqlfluff`(+5)、`astropy`(+5) 共 15 道真实历史 PR 修复真题，确定性黄金补丁门禁 **`15/15`（100%）通过**（`native_hist_15_smoke_report.json`），与 20 道 SymPy 官方历史真题组成严格零交集 `NATIVE_HIST_TRAIN_20_IDS` / `NATIVE_HIST_HOLDOUT_15_IDS`。 |

全量回归验证：`pytest -q tests/` → **`71 passed`**，`git diff origin/dev-eval -- src/interfaces/schema.py` 为空。

---

## 二、Exp 9A：突破 ① `repro_tester` 受控消融（Unseen Native-Holdout-15）

在完全屏蔽隐藏 `test_patch` 的 15 道未见跨 4 仓库原生历史真题上，对 4 组多阶段工作流进行 `enable_repro_test=False`（`hetero_phase9_norepro_v1`）vs `True`（`hetero_phase9_repro_v1`）配对对照：

| 工作流组 | Repro OFF 修复率 | Repro ON 修复率 | 净跃升 (Δ) | 有效复现率 (`valid_repro`) | 假阳性拦截数 | 单题均价 (ON, USD) | 单修复成本 (ON, USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_B4_Standard4Stage` | 8/15 (53.3%) | **8/15 (53.3%)** | +0.0 pp | 14/15 (93.3%) | 8 | $0.00262 | $0.00491 |
| `Group_B5_Deep5Stage` | 5/15 (33.3%) | **9/15 (60.0%)** | **+26.7 pp** | 13/15 (86.7%) | 6 | $0.00419 | $0.00697 |
| `Flagship_Max_3Stage` | 8/15 (53.3%) | **7/15 (46.7%)** | -6.7 pp | 13/15 (86.7%) | 6 | $0.00999 | $0.02141 |
| `Group_H_EvolvedTester` | 7/15 (46.7%) | **11/15 (73.3%)** | **+26.7 pp** | 12/15 (80.0%) | 5 | **$0.00093** | **$0.00127** |
| **四组配对汇总 (Pooled N=60)** | **28/60 (46.7%)** | **35/60 (58.3%)** | **+11.7 pp** | **52/60 (86.7%)** | **25** | — | — |

### 关键结论
1. **高可靠零泄漏复现合成**：在不接触隐藏测试的前提下，原始 Buggy 状态有效复现率达 **`86.7%`（52/60）**，成功拦截 **25 次**旧测试全过但当前 Issue 未修好的假阳性补丁，配对合并净胜 11 例 vs 4 例（McNemar `p = 0.1185`）。
2. **进化工作流突破 73.3% 闭卷修复率**：`Group_H_EvolvedTester` 开启 `repro_tester` 后由 `46.7%` 跃升至 **`73.3%`（11/15，+26.7 pp）**，跨三仓原生盲测题 **`5/5`（100%）** 全过、SymPy 官方盲测达 **`6/10`（60.0%）**，单修复成本仅 **`$0.00127`**，比 `Flagship_Max_3Stage`（`$0.02141`）便宜 **16.8 倍**且修复率高出 **+26.6 pp**。

---

## 三、Exp 9B：跨 4 仓库 35 道 100% 原生历史真题三独立种子进化与闭卷大考（`seeds = 42, 100, 2025`, `N = 45`）

配置：`NATIVE_HIST_TRAIN_20_IDS`（20 题进化）→ `NATIVE_HIST_HOLDOUT_15_IDS`（15 题严格闭卷盲测），**3 粒独立随机种子 `seeds=[42, 100, 2025]`**，`pop=6, gen=3, smoke_test_size=6`，全程开启 `cost_metric="usd"`（micro-USD）、`strict_single_writer=True`、`enable_repro_test=True`。

### 3.1 静态基线与四组进化方法闭卷表现汇总（Unseen Native-Holdout-15，3 种子 Mean ± Std）

| 方法 / 实验组 | 训练期 `TrainHV (USD)` | Holdout-15 主部署修复率 | `StaticBest` | `LearnedAdp / High v2` | 平均单题成本 (USD) | 跨三仓 (`req/sql/ast`, 5 题) | SymPy (10 题) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent`（静态单流） | — | 7/15 (46.7%) | 46.7% | — | $0.00019 | 3/5 (60.0%) | 4/10 (40.0%) |
| `Group_B2_Minimal2Stage`（静态 2 阶段） | — | 7/15 (46.7%) | 46.7% | — | $0.00142 | 3/5 (60.0%) | 4/10 (40.0%) |
| `Group_B4_Standard4Stage`（静态 4 阶段） | — | 8/15 (53.3%) | 53.3% | — | $0.00262 | 4/5 (80.0%) | 4/10 (40.0%) |
| `Group_B5_Deep5Stage`（静态 5 阶段） | — | 9/15 (60.0%) | 60.0% | — | $0.00419 | 5/5 (100%) | 4/10 (40.0%) |
| `Group D`（属性交叉 + Heuristic v1） | `0.6866 ± 0.0485` | **42.2% ± 3.9%** (6, 6, 7 / 15) | 60.0% | 62.2% / 57.8% | $0.00029 | 3/5, 3/5, 3/5 | 3, 3, 4 / 10 |
| `Group G_rand`（子图 + 随机变异 + Heuristic v1） | `0.6882 ± 0.0490` | **51.1% ± 7.7%** (7, 9, 7 / 15) | 55.6% | 57.8% / 57.8% | $0.00029 | 3/5, 5/5, 3/5 | 4, 4, 4 / 10 |
| `Group C`（标量 USD + 属性交叉 + 反馈变异） | `0.7040 ± 0.0280` | **73.3% ± 0.0%** (11, 11, 11 / 15) | 68.9% | 73.3% / 73.3% | $0.00056 | 5/5, 5/5, 5/5 | 6, 6, 6 / 10 |
| **`Group H`（完整版：USD + 子图 + 反馈 + Niche + Learned v2）** | **`0.7021 ± 0.0246`** | **`68.9% ± 7.7%`** (11, 9, 11 / 15) | **66.7%** | **68.9% / 68.9%** | **$0.00099** | **5/5, 5/5, 5/5 (100%)** | **6, 4, 6 / 10** |

### 3.2 非参数统计显著性检验（三粒种子合并配对 $N = 45$）

| 对照配对 | `n11` | `n10` (`H` 独胜) | `n01` (对手独胜) | `n00` | 精确 McNemar $p$ | Cliff's $\delta$（按种子率） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Group H` vs `Group D`** | 19 | **12** | **0** | 14 | **`0.000488`** (`***`) | **`+1.000` (Large)** |
| **`Group H` vs `Group G_rand`** | 22 | **9** | **1** | 13 | **`0.021484`** (`*`) | **`+0.889` (Large)** |
| **`Group H` vs `Group_A_SingleAgent`** | 20 | **11** | **1** | 13 | **`0.006348`** (`**`) | — |
| **`Group H` vs `Group_B2_Minimal2Stage`** | 20 | **11** | **1** | 13 | **`0.006348`** (`**`) | — |
| **`Group H` vs `Group_B4_Standard4Stage`** | 23 | **8** | **1** | 13 | **`0.039062`** (`*`) | — |
| `Group H` vs `Group_B5_Deep5Stage` | 26 | **5** | **1** | 13 | `0.218750` | — |
| `Group H` vs `Group C` | 28 | 3 | 5 | 9 | `0.726562` | `-0.333` (Medium) |

### 3.3 深度机理与诚实发现分析
1. **端到端系统级统计显著优势与控制变量拆解（独立交叉复核口径）**：
   - **主部署（端到端系统级）对比**：补齐 `seed=2025`（`Group H` 取得 **`11/15 = 73.3% @ $0.00089`**）后，`Group H` 完整系统（子图交叉 + 反馈变异 + 生态位 + `Learned v2`）均值升至 **`68.9% ± 7.7%`**（三粒种子跨三仓全部 **`5/5 = 100%`**），在 $N=45$ 精确 McNemar 检验中**显著击败** `Group D + Heuristic v1`（$p = 0.000488^{***}$, `12:0` 零回退）、`Group G_rand + Heuristic v1`（$p = 0.0215^{*}$, `9:1`）、单智能体 `Group A`（$p = 0.00635^{**}$）、静态 2 阶段 `B-2`（$p = 0.00635^{**}$）与静态 4 阶段 `B-4`（$p = 0.0391^{*}$ 且便宜 **2.6 倍**），并较最昂贵静态 5 阶段 `B-5`（`$0.00419`）高出 **`+8.9 pp`** 且便宜 **4.2 倍**。
   - **控制变量拆解（同路由器口径 vs 路由器自身增量）**：鉴于主部署口径中 `Group H` 使用 `Learned v2` 而 `Group D / G_rand` 使用 `Heuristic v1`，独立复核进一步按**严格相同部署策略**拆解归因：
     - **学习型路由器 v2 的独立显著增益（同档案控制变量）**：在同一进化档案上将 `Heuristic v1` 替换为 `LearnedWorkflowSelector v2 (HighRel)`，`Group H` 由 `44.4% (20/45)` 跃升至 **`68.9% (31/45)`**（**`+24.4 pp`, `12:1`, 精确 McNemar $p = 0.0034^{**}$**）；`Group D` 由 `42.2%` 升至 **`57.8%`**（`+15.6 pp`, `8:1`, $p = 0.0391^{*}$）；`Group C` 由 `53.3%` 升至 **`73.3%`**（`+20.0 pp`, `9:0`, $p = 0.0039^{**}$）。
     - **纯进化算子的方向性优势（控制同为 `Learned HighRel v2` 或 `StaticBest`）**：当所有组均配备 `Learned HighRel v2` 时，`Group H (68.9%, 31/45)` 仍明确领先 `Group D (57.8%, 26/45, +11.1 pp, 6:1, p = 0.125)` 与 `Group G_rand (57.8%, 26/45, +11.1 pp, 9:4, p = 0.267)`；控制同为 `StaticBest` 时呈单调排序 **`H (66.7%) > D (60.0%) > G_rand (55.6%)`**。即纯进化算子在 $N=45$ 上保持稳定正向增量，与 `Learned v2` 协同后形成统计显著的端到端系统优势。
2. **诚实记录 `Group C` 与 `Niche` 机制表现**：
   - 在原生 `micro-USD` 成本轴（`scalar_beta = 5e-5`）与 `repro_tester` 双引擎加持下，标量化目标 `Group C`（`EngineConfig.for_experiment_group("C")`：标量 USD + 属性交叉 + 反馈变异）三粒种子均稳定锁定高性价比 2 阶段流取得 `73.3% @ $0.00056`（与 `Group H` 差异无统计显著性，$p = 0.727$）；`Group H` 在 `seed=42/2025` 均追平 `73.3%`，仅在 `seed=100` 上因 4 阶段工作流 `wf_deep_5stage__g0023` 在 `Train-20` 轻度过拟合略降至 `60.0%`。这说明 `micro-USD` 成本轴与 `repro_tester` 对全体系均有强抬升作用，而 `Group H` 的核心差异化价值在于无需手工调参标量权重 `scalar_beta` 即可自动产出覆盖多预算档位的非支配前沿；
   - `niche_specialists_preserved` 在三粒种子中均为 `[]`，审计表明高难子集胜出工作流本身已位于全局 Rank-0 帕累托前沿，无需额外专才槽位兜底。

---

## 四、Exp 9C（v1 基线 → v2 AST 函数级精准切片优化）：零先验全仓多跳检索 `repo_search` 同台盲测

在 **完全屏蔽 `target_relpath` 与 `anchor_hint`** 的 `localization_mode="repo_search"` 模式下，于 `Unseen Native-Holdout-15` 开展 **v1 固定窗口基线**（`hetero_phase9_reposearch_v1`, 60 次）vs **v2 AST 函数级精准切片 + 观测锚定 + 防空改写护栏**（`hetero_phase9_reposearch_v2`, 75 次）严格受控对照：

### 4.1 Exp 9C v2（AST 函数级精准切片）五组全景表现

| 对照组（零先验全仓检索 v2） | 代表工作流 | Top-1 定位 | Top-2 定位 | **端到端修复率 (v1 → v2)** | **`empty_patch` (v1 → v2)** | 单题均价 (USD) | 单修复成本 (USD) | 跨三仓 / SymPy |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent_KeywordGrep` | `wf_single_agent` | 3/15 (20.0%) | 5/15 (33.3%) | 13.3% → **20.0%** (3/15, **+6.7pp**) | 11 → **8** | $0.00041 | $0.00206 | 2/5 / 1/10 |
| `Group_D_AttrEvo_ReAct` | `wf_minimal_2stage__g0020` | 13/15 (86.7%) | 15/15 (100.0%) | 26.7% → **33.3%** (5/15, **+6.7pp**) | 5 → **3** | $0.00108 | $0.00325 | 4/5 / 1/10 |
| `Group_B2_Minimal2Stage_ReAct` | `wf_minimal_2stage` | **15/15 (100.0%)** | **15/15 (100.0%)** | 33.3% → **40.0%** (6/15, **+6.7pp**) | 4 → **2** | $0.00244 | $0.00611 | 4/5 / 2/10 |
| **`Group_H_FullBugFixMAS_ReAct_Repro`** | `wf_minimal_2stage__g0016` | **14/15 (93.3%)** | **14/15 (93.3%)** | 33.3% → **`46.7%`** (**7/15, +13.3pp**) | 7 → **`2` (-71.4%)** | **`$0.00112`** | **`$0.00239`** | **4/5 (80%) / 3/10** |
| `Group_H_EvolvedTester_ReAct_Repro` *(扩展对照)* | `wf_minimal_2stage__g0018` | **15/15 (100.0%)** | **15/15 (100.0%)** | — → **33.3%** (5/15) | — → **2** | $0.00172 | $0.00516 | 3/5 / 2/10 |
| **原四组同台汇总 (Pooled N=60)** | — | — | — | **26.7% (16/60) → `35.0%` (21/60, +8.3pp)** | **27 → `15` (-20.0pp)** | — | — | McNemar `6:1` (`p=0.125`) |

### 4.2 核心突破结论
1. **精准攻克「文件命中 100% → 行级补丁 33.3%」瓶颈**：引入 AST 完整函数切片、观测行/区间直传与防空改写护栏后，**全部四组零先验对照无一例外均获得正向提分**，四组汇总 `empty_patch` 由 `27/60 (45.0%)` 锐减至 `15/60 (25.0%)`。
2. **`Group H` 在零先验盲测下跃升至全场第一 `46.7%`（7/15）**：相比 v1（`5/15, 33.3%`）提升 **`+13.3 pp`**（配对 `2:0` 零回退），SymPy 盲修翻升 **3 倍**（`1/10 → 3/10`，SymPy `empty_patch` 由 `6/10` 骤降至 `1/10`），单修复成本由 `$0.00322` 压降至 **`$0.00239`（-25.8%）**；横向对比中对全部对照组保持**零回退**（vs `Group A` `4:0`、vs `Group B-2` `1:0` 且便宜 **2.2 倍**、vs `Group D` `2:0`）。

---

## 五、第一段收官审计：题级簇统计重算、真·等预算 2D 前沿覆盖（`M = 15 / 35`）与主张校准

> **契约冻结校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动，由 `tests/test_contract_integrity.py` 自动守卫）。  
> **独立缓存隔离**：本阶段全部新增评测写入全新 Profile `hetero_stage1_frontier_v1`（`2,087` 条），全库总缓存达 **`10,395` 条**（历史基线 `4,513` 条与 Phase 9 `3,795` 条 100% 完好无损）。

### 5.1 全口径题级簇重算摘要（详见 [`phase9_stats_recheck.md`](./phase9_stats_recheck.md)）
修正跨种子题次相关性后，以「题目」为独立簇枚举全部 $2^M$ 符号翻转置换并计算 BCa 95% 区间（`B = 10,000`）：
- **Exp 9B 端到端主部署 `H vs D`（`M=15`）**：均差 `+26.7pp`（题级 **`7/8/0`**），精确双尾 **`p = 0.0156*`**，BCa 95% CI **`[+13.3, +46.7]pp`**；
- **Exp 9B 同档案路由增益 `H: Learned vs HeurV1`（`M=15`）**：均差 `+24.4pp`（题级 **`5/10/0`**），单侧精确 `p = 0.0312*`（双尾受限于 5 题非零数学下限 $2/2^5 = 0.0625$），BCa 95% CI **`[+8.9, +48.9]pp`** 严格不跨零；
- **Exp 9B 同路由控制变量 `H vs D (LearnedHigh)`（`M=15`）**：均差 `+11.1pp`（题级 **`4/11/0`**），BCa 95% CI **`[+4.4, +24.4]pp`** 严格不跨零，双尾精确 `p = 0.1250`（受限于 4 题非零下限）。

### 5.2 真·1:1 等预算 2D 留出前沿覆盖（`Train-20` 冻结 → `Unseen Holdout-15 / Holdout-35` 一次性闭卷）
- **留出簇扩容**：新增 20 道跨仓原生历史 PR（`sympy +10 / sqlfluff +8 / requests +2`，黄金补丁门禁 **`20/20`** 通过），总确定性题库达 **99 题**（含 **55 道** 100% 原生历史真题），留出集扩至 **`NATIVE_HIST_HOLDOUT_35_IDS` (`M = 35`)**。
- **严格防泄漏等预算协议**：共享 4 个基础种子后，各法严格限制额外 **`18` 个唯一工作流评估**（`Scalar-Sweep K=3` 权重 `2e-4 / 5e-5 / 5e-6` 同用 `subgraph + guided` 算子，每档 `6` 个，总预算精确 `1:1` 相等）。全部 `33` 个唯一候选流在训练期冻结导出 [`frozen_frontier_manifest.json`](./frozen_frontier_manifest.json)（`sha = 8e436e968ce0`），预注册参考点 `r1 = 1.0, r2 = $0.004956`。

| 对照方法（3 种子 `42/100/2025`） | `M = 15` 留出 HV | `M = 35` 留出 HV | `M = 35` 严格无泄漏三档成本帽胜率 (`Low≤$0.0005 / Mid≤$0.0012 / High≤$0.0030`) |
| :--- | :---: | :---: | :---: |
| **`NSGA-II (Equal Budget)`** | **`0.6630 ± 0.0870`** | **`0.4511 ± 0.0438`** | **`28.6% / 48.6% / 48.6%`** |
| `Scalar-Sweep K=3 (Top-3)` | `0.4969 ± 0.0652` | `0.3509 ± 0.0272` | `10.5% / 23.8% / 39.0%` |
| `Scalar-Sweep K=3 (All-Archive 上界)` | `0.5562 ± 0.0435` | `0.3803 ± 0.0233` | `29.5% / 36.2% / 39.0%` |
| `Group D (Attr-NSGA2 Equal Budget)` | `0.6838 ± 0.0565` | `0.4607 ± 0.0297` | `28.6% / 48.6% / 48.6%` |
| `Static Baselines (A/B-2/B-4/B-5)` | `0.4901` | `0.3480` | `28.6% / 28.6% / 37.1%` |

- **簇级 BCa 95% 留出 HV 差区间（全部严格大于零，无一跨零！）**：
  - `NSGA-II vs Scalar-Sweep K=3 (Top-3)`：`M=35` **`+0.1002`**, CI **`[+0.0423, +0.1645]`**（`M=15` **`+0.1661`**, CI `[+0.0930, +0.2887]`）；
  - `NSGA-II vs Scalar-Sweep K=3 (All-Archive 最严苛上界)`：`M=35` **`+0.0707`**, CI **`[+0.0154, +0.1552]`**（`M=15` **`+0.1068`**, CI `[+0.0341, +0.2547]`）；
  - `NSGA-II vs Static Baselines`：`M=35` **`+0.1031`**, CI **`[+0.0189, +0.1949]`**（`M=15` **`+0.1729`**, CI `[+0.0729, +0.3741]`）；
  - `H_routed vs Group_A_SingleAgent`（`M=35` 簇级置换）：`47.6% vs 28.6% (+19.0pp)`，题级 `11/22/2`，**精确 `p = 0.0061**`**，BCa 95% CI `[+8.6, +33.3]pp`。
- **诚实主张边界校准**：
  1. **核心确立**：多目标帕累托搜索（NSGA-II）在等评估预算下对单目标标量扫参（含 All-Archive 最严苛上界）与静态基线均取得**统计显著的 2D 前沿覆盖优势**，无需手工调参权重即可覆盖低/中/高全预算档（Mid 预算帽达 `48.6%` vs 标量 `23.8%–36.2%`）；
  2. **诚实收缩**：① 专才槽位（Niche）在当前题集未触发，不作为主贡献；② `Exp 9A (repro_tester)` 在含测深度/进化流上呈现 `+26.7pp` 结构异质性增益，但全 4 流簇聚合在 `M=15` 下 `p = 0.1484` 未达全局 `0.05`；③ 在 `M=35` 等预算下 `NSGA-II (Subgraph)` 与 `Group D (Attr-NSGA2)` 留出前沿基本持平（HV 差 `-0.0096`, CI `[-0.0516, +0.0340]`），表明原生 USD 成本轴下最决定性的框架增益来源于**多目标帕累托搜索机制本身**。

---

## 六、第一段冻结归档产物清单

- 离线黄金门禁：`native_hist_15_smoke_report.json`、`native_holdout_ext20_smoke_report.json`（`15/15` + `20/20`）
- Exp 9A / 9B / 9C v1 & v2 产物：`exp9a_repro_summary.json`、`exp9b_native35_summary.json`、`exp9c_reposearch_v2_summary.json` 及对应 `.svg`
- 第一段严谨审计与等预算前沿产物：`phase9_stats_recheck.{json,md}`、`frozen_frontier_manifest.json`、`frontier_coverage_report.json`、`frontier_coverage_m35.svg`
- 冻结校验与清单：`MANIFEST.json`（由 `scripts/rebuild_phase9_tables.py` 一键重建 0 偏差核验）
