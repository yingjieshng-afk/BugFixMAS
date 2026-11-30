# BugFixMAS 第九阶段（Phase 9）四大技术突破全景实验报告

- **收官时间**：2026-11-30 22:30 (+08:00)
- **执行账号**：`[账号B]`（代码分支：`dev-eval`，`src/interfaces/schema.py` **零改动**，全量回归单元测试 **`70/70` 全绿**）
- **评测缓存与数据完整性**：
  - `outputs/phase5_eval_cache.json` 共 **7,313** 条单题评测记录；
  - 历史基线 Profile 100% 完好无损（`hetero_v1`: 503 + `hetero_hist_v2`: 2,364 + `hetero_scale64_v1`: 1,646 = **4,513** 条，零写入污染）；
  - Phase 9 严格隔离 Profile 新增 **2,800** 条真实 LLM 闭环评测记录：`hetero_phase9_norepro_v1`（60）、`hetero_phase9_repro_v1`（2,680）、`hetero_phase9_reposearch_v1`（60）；
  - 细粒度遥测缓存 `outputs/phase9_breakthroughs/phase9_telemetry_cache.json` 共 **1,079** 条记录。

---

## 一、Phase I 四大结构性突破离线工程验收（100% 完成，0 API）

| 突破模块 | 核心改动与验收结果 |
| :--- | :--- |
| **I-1 契约收口与 B-7 清理** | 清除历史题库写死 Python 解释器路径并补齐 `_resolve_worktree_python` 存在性回退；启用 `strict_single_writer=True` 阻断 `reviewer` 直接改写工作区并转 `REJECT` 回流 `repair`；实装 `context_bus[data_key]` 与 `SubgraphPortSpec.required_fields` 端口契约校验。 |
| **I-2 零泄漏复现测试合成（`repro_tester`）** | 在完全不可见隐藏 `test_patch` 条件下基于公开 Issue 描述与原始 Buggy 源码合成 `_bugfixmas_repro.py`，先在未打补丁原始快照上通过防幻觉门禁，再对候选补丁执行 `py_compile -> repro_script -> module_pytest` 双门禁拦截重试，并在 `finally` 中强制清理临时脚本杜绝 `git diff` 污染。 |
| **I-3 原生 USD 成本轴 + 分层 Niche 专才档案** | 在 `EngineConfig` 实装 `cost_metric="usd"`（以 `micro-USD` 参与 NSGA-II / Hypervolume / 拥挤度）与 `ParetoArchive(niche_slots=2)` 高难子集专才保底，并使 `LearnedWorkflowSelector` 原生对齐 `micro-USD` 后验成本估计。 |
| **I-4 零先验全仓多跳检索（`repo_search`）** | 构建纯标准库 + `git grep` + Python `ast` 只读沙箱检索工具链（`list_repo_files` / `search_code` / `outline_python_file` / `read_file_span`）+ 隐藏测试拒绝名单 + 3 轮 ReAct 检索定位（无定位节点时退化为单次关键词 grep 公平对照）。 |
| **I-5 跨 4 仓库 35 道 100% 原生历史真题库** | 加深拉取并挖掘 `requests`(+5)、`sqlfluff`(+5)、`astropy`(+5) 共 15 道真实历史 PR 修复真题，确定性黄金补丁门禁 **`15/15`（100%）通过**（`native_hist_15_smoke_report.json`），与 20 道 SymPy 官方历史真题组成严格零交集 `NATIVE_HIST_TRAIN_20_IDS` / `NATIVE_HIST_HOLDOUT_15_IDS`。 |

全量回归验证：`pytest -q tests/` → **`70 passed in 11.45s`**，`git diff origin/dev-eval -- src/interfaces/schema.py` 为空。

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

## 三、Exp 9B：跨 4 仓库 35 道 100% 原生历史真题多种子进化与闭卷大考

配置：`NATIVE_HIST_TRAIN_20_IDS`（20 题进化）→ `NATIVE_HIST_HOLDOUT_15_IDS`（15 题严格闭卷盲测），`seeds=[42, 100]`，`pop=6, gen=3, smoke_test_size=6`，全程开启 `cost_metric="usd"`（micro-USD）、`strict_single_writer=True`、`enable_repro_test=True`。

### 3.1 静态基线与四组进化方法闭卷表现汇总（Unseen Native-Holdout-15）

| 方法 / 实验组 | 训练期 `TrainHV (USD)` | Holdout-15 主部署修复率 | `StaticBest` 修复率 | `LearnedAdp/High v2` | 平均单题成本 (USD) | 跨三仓 (`req/sql/ast`) | SymPy (10 题) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent`（静态单流） | — | 7/15 (46.7%) | 46.7% | — | $0.00019 | 3/5 (60.0%) | 4/10 (40.0%) |
| `Group_B2_Minimal2Stage`（静态 2 阶段） | — | 7/15 (46.7%) | 46.7% | — | $0.00142 | 3/5 (60.0%) | 4/10 (40.0%) |
| `Group_B4_Standard4Stage`（静态 4 阶段） | — | 8/15 (53.3%) | 53.3% | — | $0.00262 | 4/5 (80.0%) | 4/10 (40.0%) |
| `Group_B5_Deep5Stage`（静态 5 阶段） | — | 9/15 (60.0%) | 60.0% | — | $0.00419 | 5/5 (100%) | 4/10 (40.0%) |
| `Group D`（属性交叉 + Heuristic v1） | `0.6616 ± 0.0306` | **40.0% ± 0.0%** (6/15, 6/15) | 53.3% ± 18.9% | 56.7% / 50.0% | $0.00034 | 3/5, 3/5 | 3/10, 3/10 |
| `Group G_rand`（子图 + 随机变异 + Heuristic v1） | `0.6888 ± 0.0692` | **53.3% ± 9.4%** (7/15, 9/15) | 56.7% ± 14.1% | 60.0% / 60.0% | $0.00033 | 3/5, 5/5 | 4/10, 4/10 |
| `Group C`（标量 USD + 子图 + 反馈变异） | `0.7121 ± 0.0342` | **73.3% ± 0.0%** (11/15, 11/15) | 66.7% ± 9.4% | 73.3% / 73.3% | $0.00056 | 5/5, 5/5 | 6/10, 6/10 |
| **`Group H`（完整版：USD + 子图 + 反馈 + Niche + Learned v2）** | **`0.7093 ± 0.0300`** | **`66.7% ± 9.4%`** (11/15, 9/15) | **66.7% ± 9.4%** | **66.7% / 66.7%** | **$0.00104** | **5/5, 5/5 (100%)** | **6/10, 4/10** |

### 3.2 非参数统计显著性检验（两粒种子合并配对 $N=30$）

| 对照配对 | `n11` | `n10` (`H` 独胜) | `n01` (对手独胜) | `n00` | 精确 McNemar $p$ | Cliff's $\delta$（按种子率） |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Group H` vs `Group D`** | 12 | **8** | **0** | 10 | **`0.007812`** (`**`) | **`+1.000` (Large)** |
| `Group H` vs `Group G_rand` | 15 | 5 | 1 | 9 | `0.21875` | `+0.750` (Large) |
| `Group H` vs `Group_A_SingleAgent` | 13 | 7 | 1 | 9 | `0.07031` | — |
| `Group H` vs `Group_B2_Minimal2Stage` | 13 | 7 | 1 | 9 | `0.07031` | — |
| `Group H` vs `Group_B4_Standard4Stage` | 15 | 5 | 1 | 9 | `0.21875` | — |
| `Group H` vs `Group_B5_Deep5Stage` | 17 | 3 | 1 | 9 | `0.62500` | — |
| `Group H` vs `Group C` | 18 | 2 | 4 | 6 | `0.68750` | `-0.500` |

### 3.3 深度机理与诚实负面发现分析
1. **彻底扭转第 7 步遗留问题，`Group H` 统计显著击败 `Group D`（$p = 0.0078$）**：在 4 仓库 100% 原生历史真题上，`Group H` 闭卷均值达 **`66.7%`**（跨三仓两粒种子均 **`5/5 = 100%`**），比 `Group D`（`40.0%`）高出 **`+26.7 pp`** 且 **`n10=8, n01=0` 零回退**；同时以仅 **`$0.00104`** 的单题成本（比静态 5 阶段 `B-5` `$0.00419` 便宜 **4.0 倍**）超越全部静态基线。
2. **学习型路由器（v2）较启发式（v1）同档案跃升 `+20.0 pp`**：在 `Group H` 同一进化档案上，`Heuristic v1` 两粒种子均被拉低至 `46.7%`（`7/15`，偏向过度保守的单流），而 `LearnedWorkflowSelector v2` 在 `seed=42/100` 上分别精准拉升至 `73.3% / 60.0%`（均值 `+20.0 pp`）。
3. **诚实记录 `Group C` 与 `Niche` 机制表现**：
   - 启用原生 `micro-USD` 成本轴后，`Qwen3-8B` 性价比优势极大（`$0.05/$0.20 per 1M`），标量化目标 `Group C`（同享子图交叉 + 反馈变异 + `repro_tester`）在两粒种子上均锁定 `wf_minimal_2stage (localizer:Qwen3-8B -> repair:Qwen3-8B, retries=1)` 取得 **`73.3% @ $0.00056`**；而 `Group H (seed=100)` 在训练集上演化出更高 `TrainHV=0.7305` 的 4 阶段工作流 `wf_deep_5stage__g0023`（`planner->localizer->tester->repair, retries=4`），其在未见 SymPy 集上出现轻度过拟合（`4/10` vs `6/10`）。这说明在 `Train-20` 样本量下，强正则化的轻量成本权重与 Pareto 前沿选择之间仍存在泛化-复杂度权衡；
   - `niche_specialists_preserved` 在本轮两粒种子中均为 `[]`，审计档案成员表明最高难子集胜出工作流（如 `wf_deep_5stage__g0023` / `wf_minimal_2stage__g0016`）本身已处于全局 Rank-0 前沿，无需额外专才槽位兜底。

---

## 四、Exp 9C：突破 ③ 零先验全仓多跳检索 `repo_search` 同台盲测

在 **完全屏蔽 `target_relpath` 与 `anchor_hint`** 的 `localization_mode="repo_search"` 模式下，于 `Unseen Native-Holdout-15`（Profile: `hetero_phase9_reposearch_v1`，60 次全新零先验评测，耗时 791.4s）同台盲测四组代表工作流：

| 对照组（零先验全仓检索） | 代表工作流 | Top-1 文件命中率 | Top-2 文件命中率 | 端到端闭卷修复率 | 单题均价 (USD) | 单修复成本 (USD) | 跨三仓 (`req/sql/ast`) | SymPy (10 题) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent_KeywordGrep` | `wf_single_agent` | 3/15 (20.0%) | 5/15 (33.3%) | 2/15 (13.3%) | $0.00028 | $0.00213 | 2/5 (40.0%) | 0/10 (0.0%) |
| `Group_D_AttrEvo_ReAct` | `wf_minimal_2stage__g0020` | 13/15 (86.7%) | 14/15 (93.3%) | 4/15 (26.7%) | $0.00106 | $0.00399 | 3/5 (60.0%) | 1/10 (10.0%) |
| `Group_B2_Minimal2Stage_ReAct` | `wf_minimal_2stage` | **15/15 (100.0%)** | **15/15 (100.0%)** | **5/15 (33.3%)** | $0.00314 | $0.00943 | 3/5 (60.0%) | 2/10 (20.0%) |
| **`Group_H_FullBugFixMAS_ReAct_Repro`** | `wf_minimal_2stage__g0016` | **15/15 (100.0%)** | **15/15 (100.0%)** | **5/15 (33.3%)** | **$0.00108** | **$0.00322** | **4/5 (80.0%)** | 1/10 (10.0%) |

### 核心发现与瓶颈诊断
1. **多跳 ReAct 定位实现 100% 文件级命中跃升**：相比单智能体关键词检索（`Top-1 = 20.0%`、SymPy `0/10`），配备 `localizer` 只读沙箱工具链的 `Group H` 与 `Group B-2` 将零先验文件定位命中率提升 **`+80.0 pp`** 至 **`100.0%`（15/15）**，端到端闭卷修复率翻升 **2.5 倍**（`13.3% -> 33.3%`，McNemar `n10=3, n01=0` 零回退），跨三仓原生盲测题高达 **`4/5（80.0%）`**。
2. **严格帕累托支配静态 ReAct 基线（省 65.6% 费用）**：`Group H` 与 `Group B-2` 同获全场最高 `100.0%` Top-1 与 `33.3%` 修复率，但单题成本由 `$0.00314` 压降至 **`$0.00108`（便宜 2.9 倍、单修复省 65.8%）**；同时在等成本（`$0.00108` vs `$0.00106`）下全面超越 `Group D`（Top-1 `+13.3 pp`、修复率 `+6.6 pp`、`n10=1, n01=0`）。
3. **诚实暴露“文件命中 100% → 行级补丁 33.3%”的关键瓶颈**：对比 Oracle 窗口（`73.3%`）与零先验检索（`33.3%`）可见，在超长 SymPy 源码文件上，虽然 `localizer` 100% 定位到了正确文件，但传给 `repair` 的默认片段窗口未精准覆盖目标函数体导致 6/10 SymPy 题产出 `empty_patch`。未来在 `repo_search` 末端增加 **AST 函数级精准切片直传 `repair`** 是最直接的提分突破口。

---

## 五、归档产物清单

- 离线门禁：`outputs/phase9_breakthroughs/native_hist_15_smoke_report.json`
- Exp 9A 完整产物：`exp9a_repro_summary.json`、`exp9a_repro_comparison.svg`
- Exp 9B 完整产物：`exp9b_native35_summary.json`、`exp9b_native35_pareto_usd.svg`、`exp9b_archive_{C,D,G_rand,H}_seed{42,100}.json`
- Exp 9C 完整产物：`exp9c_reposearch_summary.json`、`exp9c_reposearch_pareto.svg`
- 遥测与报告：`phase9_telemetry_cache.json`、`phase9_final_report.md`（同步入库 `docs/results/phase9_breakthroughs/`）
