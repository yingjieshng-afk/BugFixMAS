# BugFixMAS 第五阶段全景实验报告：严格跨集泛化、异构三模型池与官方 SWE-bench Lite 历史基准实证

> **完成日期**：2026-11-28  
> **代码分支**：`dev-eval`（已无冲突合入 `origin/main` `0b0c9dd`，零侵入共享契约 `src/interfaces/schema.py`，全库离线单测 **`55 passed`（0 warnings）**）  
> **异构模型池**：阿里云百炼真实三梯队路由 — `Qwen3-8B -> deepseek-v4.1-flash`（轻量高速）、`DeepSeek-V4-Flash -> qwen-plus`（均衡中坚）、`Qwen-Max -> qwen-max`（重型旗舰）  
> **数据集总规模**：**30 道确定性 Fail-to-Pass 仓库级缺陷任务**（20 道 4 仓库单/多文件/跨函数任务 + **10 道官方 SWE-bench Lite 真实历史 `base_commit` 任务**）

---

## 一、对标原方案设想「四大缺口」的逐项闭环核销

| 此前盘点的核心缺口 | 本阶段实验设计 | 核心实证结果 | 闭环状态 |
| :--- | :--- | :--- | :---: |
| **缺口 1：缺少严格的 `Train → Unseen Test` 跨集泛化验证** | 20 题分层零交集切分为 `Train 10`（进化搜索）与 `Hold-out Test 10`（零进化盲测），同台对比 Group A / B / C / H | Group H 进化出的混合架构 `g0005` 在**未见测试集斩获全场唯一 `10/10 (100%)`**（较 5 阶段基线 `+30.0pp`、省 `-23.1%` Token）；自适应档 `80% @ 1408.8 tok`（较 2 阶段同分省 `-57.3%` Token） | ✅ **完全闭环** |
| **缺口 2：`change_model` 未接入真实异构价格/能力梯队** | 打通百炼 `deepseek-v4.1-flash` / `qwen-plus` / `qwen-max` 真实三模型路由 + 45s 快超时自动重连 | 成功演化出 `qwen-plus` 宽视野定位 + `deepseek-v4.1-flash` 修复审查的跨模型混合工作流，兼顾定位深度与生成效率 | ✅ **完全闭环** |
| **缺口 3：缺少多点阶梯状 Pareto 前沿（此前单点塌缩）** | 引入 `Group A (wf_single_agent)` 左端极低耗锚点与 `wf_flagship_max` 右端旗舰锚点 | 在 Train-10（3 解，span `3373 tok`）与官方 SWE-bench 历史集（3 解，`30%@1154 -> 50%@4418 -> 60%@5097`）均跑出饱满阶梯状 Pareto 前沿 | ✅ **完全闭环** |
| **缺口 4：缺少官方 SWE-bench Lite 真实历史 `base_commit` 基准** | 从本地 SymPy 历史库提取 10 道官方 SWE-bench Lite 真实 PR 的 `base_commit` + 隐藏 `test_patch` 盲测验收 | 10/10 黄金补丁确定性闭环通过；进化后修复率从单智能体/4阶段基线的 **`30.0%` 翻倍跃升至 `60.0%`（`+30.0pp`）**，并涌现解出全部父代均失败的 `sympy-21612` | ✅ **完全闭环** |

---

## 二、第 2 步实验：`Train 10 → Unseen Hold-out Test 10` 严格跨集泛化对比

### 2.1 分层零交集切分设计
- **训练集 `TRAIN_10`（10 题，覆盖 4 仓库，含 2 多文件 + 2 跨函数）**：用于运行 `Group C (Scalar EvoMAS, β=8e-5)` 与 `Group H (Full BugFixMAS)`（`pop_size=4, generations=2, seed=42`）。
- **独立盲测集 `TEST_10`（10 题，覆盖 4 仓库，含另外 2 多文件 + 2 跨函数，训练期 0 接触）**：冻结训练产出档案，由 `A7 WorkflowSelector` 仅根据公开缺陷描述与目标文件数零训练在线路由。
- **训练期档案超体积对比**：**Group H `HV = 0.7574`**（3 个非支配解：`0.70 @ 1203.9`、`0.80 @ 1252.9`、`0.90 @ 4577.0`）显著优于 **Group C `HV = 0.7388`**。

### 2.2 未见测试集 `Hold-out Test 10` 全家桶同台盲测结果

| 方法组别 | 具体工作流 / 在线选流策略 | Train-10 修复率 | **Unseen Test-10 盲测修复率 ↑** | **Unseen Test-10 平均 Token ↓** | 泛化表现核心评析 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| **Group A** | `wf_single_agent`（单智能体直接修复） | `70.0%` (7/10) | `70.0%` (7/10) | **`1375.9`** | Token 最低，但复杂题准确率封顶 70% |
| **Group B-4** | `wf_repair_baseline`（手工 4 阶段标准流） | `70.0%` (7/10) | `70.0%` (7/10) | `4106.0` | 开销是单智能体 3 倍，盲测未涨点 |
| **Group B-5** | `wf_deep_5stage`（手工 5 阶段深度流） | `90.0%` (9/10) | `70.0%` (7/10) | `6168.6` | 训练高分但盲测掉点 -20pp，且能耗最高 |
| **Group B-2** | `wf_minimal_2stage`（手工 2 阶段极简流） | `80.0%` (8/10) | `80.0%` (8/10) | `3298.7` | 固定手工基线中盲测表现最好，但均耗 3.3k |
| **Group C** | `EvoMAS Scalar Best` (`wf_single_agent__g0010`) | `80.0%` (8/10) | `80.0%` (8/10) | `1416.7` | 标量权重强行塌缩至低耗单点，丢失高准上限 |
| **Group H (Economy)** | `BugFixMAS + Selector (budget≤2400)` | — | `70.0%` (7/10) | `1397.9` | 严格满足硬预算约束 |
| **Group H (Adaptive)** | **`BugFixMAS + Selector (默认自适应 α)`** | — | **`80.0%` (8/10)** | **`1408.8`** | **与 2 阶段基线同达 80%，Token 暴降 `-57.3%`！** |
| **Group H (HighRel)** | **`BugFixMAS + Selector (min_rate≥0.85)`** | `90.0%` (9/10) | **`100.0%` (10/10)** | **`4743.1`** | **全场唯一盲测满分！较 5 阶段流 `+30.0pp` 且省 `-23.1%`！** |

- **关键发现（功能子图交叉的结构创新价值）**：拿满未见集 10/10 的 `wf_deep_5stage__g0005` 并非任何初始种子，而是由 `crossover('sg_fix_deep', 'sg_fix_single')` 将 5 阶段流的双节点臃肿修复块替换为单节点精炼修复块 `fix_single`，合成出全新的 4 节点拓扑 `plan_deep -> loc_deep -> fix_single -> test_deep`——直接实证了**里氏替换子图交叉超越单父代属性交叉的结构创造力**與**正则脱敏防泄漏设计的跨集泛化性**。
- **原始数据与矢量图**：[`outputs/phase5_step2_generalization/step2_generalization_summary.json`](./phase5_step2_generalization/step2_generalization_summary.json)、[`generalization_test10_comparison.svg`](./phase5_step2_generalization/generalization_test10_comparison.svg)。

---

## 三、第 3 步实验：异构三模型池与工程诊断复盘

在由 4 道跨仓耦合题 + 4 道官方历史题构成的 8 题挑战集（`pop=4, gen=2, smoke_test_size=4, seed=42`）上运行异构三模型池消融（[`step3_hetero_models_summary.json`](./phase5_step3_hetero_models/step3_hetero_models_summary.json)）：
1. **定向变异在两代内将通过率从 Gen0 `62.5%` 推升至 Gen2 `75.0%`**（`wf_single_agent__g0010`，均耗从 `1284.1` 降至 `1252.1 tok`，`HV=0.6717`），且在 Group C 中触发了 1 次 `smoke_aborted` 两阶段早停止损。
2. **关键工程复盘与突破**：分析第 3 步 `patch_traces` 发现，在包含上百行 docstring 的真实历史 SymPy 大文件（如 `itermonomials`）上，短对称切片（`±35` 行）仅覆盖函数文档而漏掉第 127 行的核心循环，使多阶段流未能发挥定位器搜索优势。据此为 `localizer` 升级了**向下函数体宽视野搜索（`140` 行前向偏置）**与**无缩进唯一块自动补齐（`reindent`）**，直接在第 4 步官方 SWE-bench Lite 全量历史基准上释放出多智能体进化的巨大威力。

---

## 四、第 4 步实验：10 道官方 SWE-bench Lite 真实历史 `base_commit` 基准实测

### 4.1 基准严谨性说明（100% 原生 SWE-bench 盲测协议）
- 全部 10 道任务直接检出自 SymPy 官方 Git 历史的真实缺陷父提交 `base_commit`（40 位 SHA），**零人工 `bug_patch` 注入**；
- **严格防测试泄漏**：Agent 工作区仅检出 `base_commit` 源码与真实 Issue 症状描述，**绝不注入官方评估 `test_patch`**；仅在最终 `F2PPatchEvaluator.evaluate_patch()` 独立验收 worktree 中打上官方 `test_patch` 与候选补丁判定 `FAIL_TO_PASS` 与 `PASS_TO_PASS`（前置确定性黄金补丁校验 **10/10 全通过**，见 [`swebench_hist_smoke_10.json`](./phase5_step4_swebench_hist/swebench_hist_smoke_10.json)）。

### 4.2 基线对照与多目标进化 Pareto 前沿总表（`pop=4, gen=2, seed=42`）

| 类别 | 工作流 ID / 组别 | 模型与拓扑配置 | **官方历史题修复率 ↑** | 细粒度进展分 | 平均 Token ↓ | 来源 / 演化谱系 (`lineage`) |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| 静态基线 | `Group B-2` (`wf_minimal_2stage`) | `flash(loc) -> plus(fix)` | `20.0%` (2/10) | — | `4398.2` | 手工固定 2 阶段流 |
| 静态基线 | `Group B-4` (`wf_repair_baseline`) | `flash(loc) -> plus(fix) -> flash(rev/test)` | `30.0%` (3/10) | — | `4382.4` | 手工固定 4 阶段标准流 |
| 静态基线 | `Seed_FlagshipMax` (`wf_flagship_max`) | `plus(loc) -> max(fix) -> flash(test)` | `40.0%` (4/10) | — | `4470.9` | 初始重型旗舰种子 |
| **Pareto 解 ①** | **`wf_single_agent__g0001`** *(Group A)* | `flash(fix_single)` | **`30.0%` (3/10)** | `0.38` | **`1153.5`** | 经济极速档左端锚点（较 4 阶段同分省 **-73.7%** Token） |
| **Pareto 解 ②** | **`wf_flagship_max__g0011`** *(Evolved)* | `plus(loc_max) -> flash(fix_single) -> flash(test_max)` | **`50.0%` (5/10)** | `0.66` | **`4418.4`** | `mutate[modify_prompt] + crossover('sg_fix_single','sg_fix_max')`（较 4 阶段同成本 **`+20.0pp`**） |
| **Pareto 解 ③** | **`wf_flagship_max__g0008`** *(Evolved)* | `plus(loc_max) -> flash(fix_single) -> flash(rev) -> flash(test_max)` | **`60.0%` (6/10)** | **`0.72`** | **`5097.4`** | `mutate[add_reviewer] + crossover('sg_fix_single','sg_fix_max')`（**较单智能体与 4 阶段基线翻倍 `+100%`！**） |

- **进化动态（逐代跃升）**：Gen 0 最高 `40.0%`（2 个档案解）→ **Gen 1 跃升至 `60.0%`（3 个档案解，2D Hypervolume 达 `0.4550`，跨度 `rate_span=0.30`、`token_span=3943.9 tok`）**！

### 4.3 逐题攻克矩阵与「遗传重组涌现（Emergent Fix）」案例

| 官方 SWE-bench 实例 ID | 真实 `base_commit` | 缺陷模块 | Group A 单智能体 (3/10) | Group B 4阶段 (3/10) | 旗舰种子 Max (4/10) | 进化解 ② `g0011` (5/10) | **进化解 ③ `g0008` (6/10)** | 档案并集覆盖 |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `sympy__sympy-24909` | `3dedb84c08` | `units/prefixes.py` | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| `sympy__sympy-24213` | `e5643bff23` | `units/unitsystem.py` | ✅ | ❌ | ❌ | ❌ | ❌ | ✅ |
| `sympy__sympy-24152` | `7a4b412559` | `quantum/tensorproduct.py` | ✅ | ✅ | ❌ | ✅ | ✅ | ✅ |
| `sympy__sympy-24066` | `f9d0844c43` | `units/unitsystem.py` | ❌ | ❌ | ✅ | ✅ | ❌ | ✅ |
| `sympy__sympy-23262` | `fdc707f73a` | `utilities/lambdify.py` | ❌ | ❌ | ❌ | ✅ | ✅ | ✅ |
| `sympy__sympy-22714` | `7741bb1666` | `geometry/point.py` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `sympy__sympy-22005` | `2c83657ff1` | `solvers/polysys.py` | ❌ | ❌ | ✅ | ❌ | ✅ | ✅ |
| `sympy__sympy-21847` | `782b80f3a6` | `polys/monomials.py` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |
| `sympy__sympy-21614` | `b4777fdcef` | `core/function.py` | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| **`sympy__sympy-21612`** | `11621060da` | `printing/str.py` | ❌ | ❌ | ❌ | ❌ | **🌟 ✅ (涌现突破)** | ✅ |
| **合计通过数** | — | **8/10 (80%) 被档案覆盖** | **3/10** | **3/10** | **4/10** | **5/10** | **6/10** | **8/10 (80%)** |

> **🌟 亮点案例（`sympy__sympy-21612` 遗传重组涌现修复）**：在 Gen 0 的全部 4 个初始种子（单智能体、2 阶段、4 阶段、旗舰 Max）上，`sympy__sympy-21612`（分母嵌套未求值 `Pow(1/y, -1)` 打印缺括号缺陷）**0/4 全军覆没**；而在 Gen 1 中，通过子图交叉将 `wf_flagship_max` 的 `qwen-plus` 宽视野定位子图与 `wf_single_agent` 的精炼编辑子图结合，再经测试证据定向插入 `add_reviewer@fix_single` 审查括号边界，`wf_flagship_max__g0008` 成功攻克该题——直观证明了进化算子并非简单筛选已有种子，而是真正创造出了超越所有父代个体的新能力。
- **原始数据与矢量图**：[`outputs/phase5_step4_swebench_hist/step4_swebench_hist_summary.json`](./phase5_step4_swebench_hist/step4_swebench_hist_summary.json)、[`pareto_swebench_historical_10.svg`](./phase5_step4_swebench_hist/pareto_swebench_historical_10.svg)。

---

## 五、一键复现入口

```bash
# 1. 全库 55 项离线单元测试（零外部依赖，0 warnings）
python -m pytest -q tests/

# 2. 10 道官方 SWE-bench Lite 真实历史 base_commit 确定性黄金补丁闭环校验（10/10）
python scripts/run_phase5_experiments.py --step smoke_hist

# 3. 复现第 2 / 3 / 4 步实验（若本地存在 outputs/phase5_eval_cache.json 则自动复用持久化缓存）
python scripts/run_phase5_experiments.py --step all

# 4. 复现第 5 步：10 道官方 SWE-bench Lite 历史真题大种群多代四组对照（C / D / H / H_meta，pop=6, gen=3）
python scripts/run_phase5_experiments.py --step step5_scaleup
```

---

## 六、第 5 步扩充实验：官方历史真题大种群多代四组消融与 Meta-LLM 语义改写验证（`pop=6, gen=3`）

在 10 道官方 SWE-bench Lite 历史 `base_commit` 真题上，将初始种子扩充为全部 5 类代表拓扑（`wf_single_agent`、`wf_minimal_2stage`、`wf_repair_baseline`、`wf_deep_5stage`、`wf_flagship_max`），放大种群与代数至 **`pop_size=6, generations=3`**，开启两阶段冒烟早停（`smoke_test_size=4, smoke_min_progress=0.42`）与三梯队异构模型池，同台对比 **`Group C`、`Group D`、`Group H`、`Group H_meta`（启用 `LLMPromptRewriter`）**：

| 组别 / 基线 | 核心机制 (`sel / xover / mut`) | 部署前沿超体积 (`deployed_HV`) ↑ | 前沿解数 | **最高修复率 ↑** | 最低均耗 ↓ | 执行 Token | 元搜索 Token | 核心结论 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `Group A` | 单智能体静态基线 | — | 1 | `30.0%` (3/10) | `1153.5` | — | 0 | 极低成本锚点，复杂历史题封顶 30% |
| `Group B-4 / B-5` | 手工 4 阶段 / 5 阶段静态流 | — | 1 | `30.0%` / `20.0%` | `4382.4` / `7541.2` | — | 0 | 静态重型流水线噪声累积，5 阶段反降至 20% |
| `Seed_FlagshipMax` | `qwen-max` 旗舰静态种子 | — | 1 | `40.0%` (4/10) | `4470.9` | — | 0 | 单靠堆叠旗舰模型封顶 40% |
| **`Group C`** | `scalar / attribute / tier` | `0.3974` | `1` | `50.0%` (5/10) | `2462.5` | `533,030` | `0` | 标量奖励强行塌缩至单点，丢失高精与极简两端 |
| **`Group D`** | `nsga2 / attribute / tier` | **`0.4843`** *(+21.9% vs C)* | `4` | `60.0%` (6/10) | **`1145.0`** | `758,677` | `0` | 放大种群后彻底拉开 NSGA-II 相对标量基线优势 |
| **`Group H`** | `nsga2 / subgraph / tier` | **`0.5719`** *(+43.9% vs C, +18.1% vs D)* | `3` | **`70.0%` (7/10)** | `1153.5` | **`727,872`** | `0` | **全场最高 HV！`g0023` 以纯轻量模型斩获 `70% @ 3526.2 tok`（较 4 阶段流 `+40pp` 且省 `-19.5%` Token）** |
| **`Group H_meta`** | `nsga2 / subgraph / meta-llm` | **`0.5572`** *(+40.2% vs C)* | **`5`** | **`70.0%` (7/10)** | `1153.5` | `770,076` | **`608`** | **仅耗 `608` 元搜索 Token（占比 `<0.08%`）即演化出 `30%→40%→50%→60%→70%` 五级满阶梯前沿，`guided_mutation` 提准率升至 `40.0%`** |

- **原始数据与矢量图**：[`step5_hist_scaleup_summary.json`](./phase5_step5_hist_scaleup/step5_hist_scaleup_summary.json)、[`pareto_swebench_scaleup_C_D_H_Hmeta.svg`](./phase5_step5_hist_scaleup/pareto_swebench_scaleup_C_D_H_Hmeta.svg)。

---

## 七、第 6 步收官大满贯：扩充至 20 道官方 SWE-bench Lite 历史真题（总题库 40 题）与 `Group A～H` 全八组闭卷泛化大考

从本地 SymPy 完整历史库新增提取 **10 道全新的官方 SWE-bench Lite 真实历史 `base_commit` 独立盲测真题**（`sympy-24443 / 23534 / 23413 / 23191 / 23117 / 22914 / 22840 / 21379 / 21171 / 20801`，与训练 10 题严格零交集，确定性黄金补丁校验 `10/10` 全通过，使仓库总确定性验证题库达 **40/40**），补齐 `Group G_rand` 随机变异对照，并在完全未见的 `Unseen Holdout-10` 上零进化同台评测指南第 6 节全部八组（`Group A ~ H`）：

### 7.1 训练期五组进化单调递增链（`Hist-Train-10`, `pop=6, gen=3`）
- **`Group C`（标量 + 属性交叉）**：`deployed_HV = 0.3974`（单解 `50.0%`）
- **`Group D`（NSGA-II + 属性交叉）**：`deployed_HV = 0.4843`（`+21.9% vs C`，4 解，最高 `60.0%`）
- **`Group G_rand`（NSGA-II + 子图交叉 + 随机变异）**：`deployed_HV = 0.5019`（`+3.6% vs D`，验证子图交叉超越属性交叉）
- **`Group H`（完整 BugFixMAS：NSGA-II + 子图交叉 + 定向变异）**：**`deployed_HV = 0.5719`**（`+13.9% vs G_rand`、`+43.9% vs C`，最高 **`70.0%`**）
- **`Group H_meta`（完整 BugFixMAS + Meta-LLM 语义改写）**：**`deployed_HV = 0.5684`**（4 解，最高 **`70.0%`**，元搜索仅耗 `604 tok`）

### 7.2 未见测试集 `Unseen Hist-Holdout-10` 全八组闭卷盲测总表

| 指南组别 | 具体方法 / 选流策略 | `Train-10` 修复率 | **`Unseen Holdout-10` 闭卷修复率 ↑** | **`Unseen Holdout-10` 平均 Token ↓** | 闭卷泛化关键发现 |
| :---: | :--- | :---: | :---: | :---: | :--- |
| **Group A** | `wf_single_agent`（单智能体基线） | `30.0%` | `10.0%` (1/10) | **`1097.9`** | 长函数与多处耦合历史缺陷几乎全败 |
| **Group B-2** | `wf_minimal_2stage`（手工 2 阶段流） | `20.0%` | `20.0%` (2/10) | `4689.0` | 训练/测试一致停留在 20% |
| **Group B-4** | `wf_repair_baseline`（手工 4 阶段流） | `30.0%` | `30.0%` (3/10) | `5275.8` | 静态手工多智能体天花板封顶 30% |
| **Group B-5** | `wf_deep_5stage`（手工 5 阶段重型流） | `20.0%` | `30.0%` (3/10) | `7800.9` | Token 开销最高（7.8k），准确率仍卡在 30% |
| **Seed Max** | `wf_flagship_max`（`qwen-max` 旗舰种子） | `40.0%` | `30.0%` (3/10) | `5089.0` | 单靠堆叠旗舰模型在盲测集同样封顶 30% |
| **Group C** | `Scalar EvoMAS`（标量最优工作流） | `50.0%` | `30.0%` (3/10) | `2164.0` | 标量单解未能迁移复杂结构能力 |
| **Group D / E** | `AttrX + NSGA-II + WorkflowSelector` | `60.0%` | `30.0%` (3/10) | `5468.1` *(Adaptive: `20%@2203`)* | 属性交叉受限于固定父代拓扑，盲测封顶 30% |
| **Group G_rand** | `SubgraphX + RandomMut + Selector` | `60.0%` | `30.0%` (3/10) | `1797.4` *(BestAcc: `20%@5438`)* | 纯随机变异缺乏故障靶向性，盲测封顶 30% |
| **Group H** | **`Full BugFixMAS + Selector (HighRel)`** | **`70.0%`** | **`50.0%` (5/10)** | **`3665.4`** | **全场并列第一！较单智能体翻 5 倍（`+40pp`），较 B-4/B-5/C/D/E/G_rand 全面高出 `+20.0pp` 且较 4/5 阶段流省 `-30.5%`～`-53.0%` Token！** |
| **Group H_meta** | **`Full + MetaLLM + Selector (HighRel)`** | **`70.0%`** | **`50.0%` (5/10)** | **`3996.3`** *(StaticBest: `40%@4731`)* | **动态选流（`50%@3996`）超越自身单一静态最优流（`40%@4731`，提准 `+10pp` 且省 `-15.5%` Token）！** |

- **独家攻克未见历史难题实证**：在 `Unseen Holdout-10` 中，`sympy__sympy-23117`（空数组维度与一维索引耦合 Bug）、`sympy__sympy-21379`（131 行深层 `Mod.eval` `Piecewise` 多项式异常）与 `sympy__sympy-23413`（Hermite 标准型行循环截断）在全部静态基线与 `C/D/E/G_rand` 上 **0 通过**，唯独被 `Group H` / `Group H_meta` 进化流成功攻克；在全部 20 道官方 SWE-bench Lite 历史真题上，进化档案累计覆盖攻克 **16/20（80.0%）**！
- **原始数据与矢量图**：[`step6_full_8groups_summary.json`](./phase5_step6_full_8groups/step6_full_8groups_summary.json)、[`pareto_train10_5groups_C_D_Grand_H_Hmeta.svg`](./phase5_step6_full_8groups/pareto_train10_5groups_C_D_Grand_H_Hmeta.svg)、[`generalization_holdout10_all_8groups.svg`](./phase5_step6_full_8groups/generalization_holdout10_all_8groups.svg)。


---

## 八、第 7 步规模扩展：64 题跨四仓库三层复杂度分层进化与 `Holdout-24` 闭卷泛化

### 8.1 基准设计

- 在原 40 题基础上，为 `requests` / `sqlfluff` / `astropy` 各新增 8 道确定性 F2P 真题（每仓库 3 道 `L1_single` 单文件 + 3 道 `L2_coupled` 同文件双 hunk 耦合 + 2 道 `L3_multifile` 双文件跨模块），共 +24 题，黄金补丁门禁 `24/24` 通过（[`extended_24_smoke_report.json`](./phase5_step7_scale64/extended_24_smoke_report.json)）。
- 总题库 **64 题** = requests 13 + sqlfluff 13 + astropy 13 + sympy 25；复杂度四层 = `L1_single` / `L2_coupled` / `L3_multifile` / `L4_official_swebench_hist`（官方 SWE-bench Lite 历史真题）。
- 零交集切分：`Train-40`（requests 9 + sqlfluff 9 + astropy 8 + sympy 14）→ `Unseen Holdout-24`（requests 4 + sqlfluff 4 + astropy 5 + sympy 11，含全部 10 道第 6 步未见官方历史真题）。
- 进化配置：`pop=6, gen=2, smoke_test_size=8, smoke_min_progress=0.48, seed=42`，异构三模型池，单随机种子。

### 8.2 `Train-40` 四组进化对照

| 组 | deployed_HV | 前沿解数 | 最高修复率 | 最低 Token | 系统 Token | 算子分布 |
|---|---|---|---|---|---|---|
| Group C 标量 + 属性交叉 | 0.5614 | 1 | 65.0% | 1363.0 | 2,021,135 | attr×3, guided×11 |
| **Group D NSGA-II + 属性交叉** | **0.7110** | 3 | **87.5%** | 1313.7 | 2,403,115 | attr×7, guided×8 |
| Group H 完整 BugFixMAS | 0.6974 | **6** | 85.0% | 1313.7 | 2,157,524 | subgraph×5, guided×11 |
| Group H_meta + Meta-LLM 改写 | 0.6651 | 5 | 80.0% | 1313.7 | 2,074,852（meta 522） | subgraph×7, guided×10 |

- **标量坍缩再次复现**：Group C 搜索中曾出现 `80.0%–82.5%` 的 4 阶段子代，但标量奖励最终部署的是 `65.0% @ 1363 tok` 的单节点解。
- **D 与 H 在该规模下未拉开差距**：D 的 HV 略高（0.7110 vs 0.6974），H 前沿更稠密（6 解 vs 3 解）且系统 Token 少约 24.6 万。与第 5/6 步（10 题官方历史集上 `H 0.5719 > D 0.4843`）的结论不一致。

### 8.3 `Unseen Holdout-24` 闭卷泛化（分仓库 / 分复杂度层）

| 组 / 策略 | 总体 | 平均 Token | requests | sqlfluff | astropy | sympy | L1 | L2 | L3 | L4 官方历史 |
|---|---|---|---|---|---|---|---|---|---|---|
| A 单智能体 | 5/24 (20.8%) | 1253 | 1/4 | 1/4 | 1/5 | 2/11 | 3/8 | 1/3 | 0/3 | 1/10 |
| B-2 两阶段 | 9/24 (37.5%) | 3986 | 2/4 | 2/4 | 2/5 | 3/11 | 6/8 | 1/3 | 0/3 | 2/10 |
| B-4 四阶段 | 11/24 (45.8%) | 4904 | 2/4 | 1/4 | 4/5 | 4/11 | 7/8 | 0/3 | 1/3 | 3/10 |
| B-5 五阶段 | 12/24 (50.0%) | 7324 | 3/4 | 1/4 | 4/5 | 4/11 | 6/8 | 2/3 | 1/3 | 3/10 |
| Seed FlagshipMax | 12/24 (50.0%) | 4551 | 3/4 | 1/4 | 5/5 | 3/11 | 6/8 | 2/3 | 1/3 | 3/10 |
| C 标量最优 | 7/24 (29.2%) | 1308 | 1/4 | 1/4 | 2/5 | 3/11 | 4/8 | 1/3 | 0/3 | 2/10 |
| **D 静态最优精度** (`wf_minimal_2stage__g0014`) | **18/24 (75.0%)** | **3443** | **4/4** | 2/4 | **5/5** | **7/11** | **8/8** | 2/3 | 2/3 | **6/10** |
| D/E 自适应选择器 | 13/24 (54.2%) | 2162 | 3/4 | 1/4 | 5/5 | 4/11 | 6/8 | 2/3 | 2/3 | 3/10 |
| H 静态最优精度 (`wf_minimal_2stage__g0018`) | 13/24 (54.2%) | 3992 | 4/4 | 2/4 | 4/5 | 3/11 | 6/8 | 2/3 | 2/3 | 3/10 |
| H 自适应选择器 | 9/24 (37.5%) | 2476 | 2/4 | 1/4 | 4/5 | 2/11 | 5/8 | 1/3 | 2/3 | 1/10 |
| H_meta 静态最优精度 | 13/24 (54.2%) | 3488 | 3/4 | 2/4 | 5/5 | 3/11 | 8/8 | 2/3 | 1/3 | 2/10 |
| H_meta 自适应选择器 | 8/24 (33.3%) | 2139 | 1/4 | 1/4 | 4/5 | 2/11 | 6/8 | 1/3 | 0/3 | 1/10 |

### 8.4 结论（含负面发现）

1. **多目标进化的泛化收益在 64 题规模上成立**：D / H / H_meta 的静态最优精度解（`54.2%–75.0%`）全部超过最强静态基线 B-5（`50.0% @ 7324 tok`），Token 降低 `45.5%–53.0%`；D 的最优解以 `75.0% @ 3443 tok` 领先 B-5 **+25.0pp**，并在官方历史层 L4 达 `6/10`（静态基线封顶 `3/10`）。
2. **标量进化泛化最差**：Group C 在 Holdout-24 仅 `29.2%`，低于全部多阶段静态基线，复现了「标量坍缩 → 结构能力丢失」。
3. **负面发现①：本规模下 H 未优于 D**。训练 HV 与闭卷精度均为 D 领先（`75.0%` vs `54.2%`）。由于仅单随机种子、`gen=2`，无法判断这是子图交叉在大规模异质训练集上的真实劣势还是种子方差；需多种子重复与显著性检验（已列入立项后研究任务一）。
4. **负面发现②：自适应选择器在跨仓库分层盲测上全面低于各自的静态最优解**（D `-20.8pp`、H `-16.7pp`、H_meta `-20.8pp`），换来的是 `37%–39%` 的 Token 节省。说明当前基于规则特征的 `WorkflowSelector` 在多仓库、多复杂度层混合的分布下路由偏向低成本解过度；这与第 6 步单仓库历史集上「H_meta 选流器 > 静态最优」的结论不同，直接支撑立项后「学习型缺陷路由」研究任务的必要性。
5. **复杂度分层**：L1 单文件题上进化解与强基线均接近满分；差距主要出现在 L4 官方历史层（D 最优 `6/10` vs 基线 `1–3/10`）。

### 8.5 复现与原始数据

```bash
python scripts/run_phase5_experiments.py --step smoke_scale64
python scripts/run_phase5_experiments.py --step step7_scale64 --pop-size 6 --generations 2 --smoke-test-size 8 --smoke-min-progress 0.48
# 若 Train-40 已完成而 Holdout 阶段中断：追加 --resume-train，从已落盘 Pareto 档案重建（全部命中缓存）
```

- 汇总：[`step7_scale64_summary.json`](./phase5_step7_scale64/step7_scale64_summary.json)
- 图表：[`pareto_train40_scaleup_C_D_H_Hmeta.svg`](./phase5_step7_scale64/pareto_train40_scaleup_C_D_H_Hmeta.svg)、[`generalization_holdout24_cross_repo.svg`](./phase5_step7_scale64/generalization_holdout24_cross_repo.svg)
- 运行说明：首次运行在 Holdout 阶段打印汇总时因字段名不一致（`resolved_count` vs `resolved`）报错退出；修复后以 `--resume-train` 从已落盘的 4 组档案重建并完成评测，训练阶段 0 次额外 API 调用，Holdout 结果与首次运行已缓存的评测完全一致。


---

## 九、第 8 步诊断驱动机制升级：学习型期望效用路由（8A）与三随机种子统计显著性验证（8B）

针对第 7 步暴露的两项负面发现与路线图短板（B-3 / B-4 / B-7），完成四项定向升级并通过全库 **`57/57`** 单元测试：
1. **零泄漏学习型路由器 `LearnedWorkflowSelector`（`src/evolution/selector.py`）**：严格仅在训练集历史评测记录与公开静态特征（仓库、文件数、描述密度、代码/报错栈特征、基线 commit 目标文件行数 `target_loc`）上拟合特征条件核加权经验贝叶斯预测器 $(\hat{p}(w\mid x), \hat{t}(w\mid x))$，最大化成本感知期望效用 $U_\lambda(w\mid x)=\hat{p}-\lambda\cdot\hat{t}/T_{\text{ref}}$；
2. **去泄漏反馈与动作空间补齐（`src/evolution/operators.py`, `src/evaluation/feedback_provider.py`）**：清除单题 pytest/stderr 原文向工作流 Prompt 的泄漏，为 `unit_test` / `regression_test` 补齐 `change_model`，并为 `max_tokens <= 1024` 节点自动优先扩容；
3. **非参数统计检验工具箱（`src/evolution/metrics.py`）**：纯标准库实现 `summarize_multiseed_metric`、`cliffs_delta`、`wilcoxon_signed_rank_test` 与精确双侧 `mcnemar_exact_test`；
4. **跨机路径平滑回退（`src/dataset/f2p_patch_evaluator.py`，彻底关闭 B-7）**：不存在的 `python_executable` 自动平滑回退至 `BUGFIXMAS_REPO_PYTHON` / `sys.executable` / `.lazy_envs`。

### 9.1 实验 8A：学习型路由器 v2 vs 原规则启发式 v1（冻结档案零泄漏同台消融）

| 基准与冻结档案 | `StaticBest` | 旧启发式 `Heuristic_v1` | **`Learned_v2 (Adaptive, λ=0.15)`** | **`Learned_v2 (HighRel, λ=0.03)`** | 关键结论 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Holdout-24 · Group D** | `18/24 (75.0%) @ 3443` | `13/24 (54.2%) @ 2162` | **`16/24 (66.7%) @ 3086`** *(+12.5pp vs v1)* | `16/24 (66.7%) @ 3202` | 较 `StaticBest` 省 `-10.4%` Token |
| **Holdout-24 · Group H** | `13/24 (54.2%) @ 3992` | `9/24 (37.5%) @ 2476` | `11/24 (45.8%) @ 3190` *(+8.3pp vs v1)* | **`14/24 (58.3%) @ 3787`** | **严格帕累托支配 `StaticBest`（`+4.1pp` 且省 `-5.1%`）；较 v1 `+20.8pp`** |
| **Holdout-24 · Group H_meta** | `13/24 (54.2%) @ 3488` | `8/24 (33.3%) @ 2139` | `11/24 (45.8%) @ 2826` *(+12.5pp vs v1)* | `12/24 (50.0%) @ 3283` *(+16.7pp vs v1)* | 较 `StaticBest` 省 `-5.9%` Token |
| **Hist-Holdout-10 · Group D** | `3/10 @ 5468` | `1/10 @ 1198` | **`3/10 (30.0%) @ 4901`** *(同准省 -10.4%)* | `3/10 @ 5468` | 0 新 API 调用 |
| **Hist-Holdout-10 · Group H** | `5/10 @ 3665` | `1/10 @ 1198` | **`5/10 (50.0%) @ 3665`** *(Eco: `5/10@3418`)* | `5/10 @ 3665` | 较 v1 `+40.0pp` |
| **Hist-Holdout-10 · Group H_meta** | `4/10 @ 4731` | `1/10 @ 1198` | **`6/10 (60.0%) @ 4248`** | `5/10 (50.0%) @ 4443` | **全场新高！超 `StaticBest +20.0pp` 且省 `-10.2%` Token（较 B-5 省 `-45.5%`）** |

- **合并配对 McNemar 精确检验**：
  - `Holdout-24` 三档案合并 72 题次：`Learned_v2 (HighRel)` vs `Heuristic_v1` → **`n10=16 vs n01=4, p = 0.0118 (*)`**（显著）；
  - `Hist-Holdout-10` 三档案合并 30 题次：`Learned_v2 (Adaptive)` vs `Heuristic_v1` → **`n10=14 vs n01=3, p = 0.0127 (*)`**（显著）。

### 9.2 实验 8B：官方 SWE-bench Lite 历史真题 3 独立随机种子统计严谨性大考（`seeds = 42, 100, 2025`, `pop=6, gen=3`）

| 实验组（3 种子均值 ± 标准差） | `Train-10` `deployed_HV` | `Train-10` 最高修复率 | **`Unseen Holdout-10` `StaticBest` ↑** | **`Unseen Holdout-10` `LearnedAdp` ↑** | `Unseen Holdout-10` 均耗 Token ↓ |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Group C**（标量 + 属性交叉） | `0.4305 ± 0.0244` | `73.3 ± 5.8%` | `26.7 ± 15.3%` *(8/30)* | `26.7 ± 15.3%` | `4690` |
| **Group D**（NSGA-II + 属性交叉） | `0.4906 ± 0.0619` | `63.3 ± 11.5%` | `16.7 ± 11.5%` *(5/30)* | `16.7 ± 11.5%` | `4009` *(Static: 4918)* |
| **Group G_rand**（NSGA-II + 子图交叉 + 随机变异） | **`0.5315 ± 0.0908`** | `66.7 ± 11.5%` | `36.7 ± 20.8%` *(11/30)* | `36.7 ± 20.8%` | **`3325`** *(方差极大: 2/10, 3/10, 6/10)* |
| **Group H**（完整 BugFixMAS v2） | `0.4885 ± 0.0839` *(中位 `0.5251`)* | `63.3 ± 11.5%` | **`43.3 ± 11.5%` *(13/30)*** | **`40.0 ± 10.0%` *(12/30)*** | `3795` *(Static: 4194；较 B-5 省 `-51.4%`)* |

- **3 种子 30 题次合并非参数显著性检验（严格诚实披露显著与非显著项）**：
  - **`Group H vs Group D`（功能子图交叉 vs 属性交叉）**：闭卷 **Cliff's $\delta = +0.889$（Large）**，合并 McNemar 精确检验 **`StaticBest`: `n10=9 vs n01=1, p = 0.0215 (*)`**、**`LearnedHighRel`: `n10=8 vs n01=1, p = 0.0391 (*)`** —— **在多种子下统计学显著证实功能子图交叉大幅抑制过拟合并提升闭卷泛化！**
  - **`Group G_rand vs Group D`（纯子图交叉隔离）**：**Cliff's $\delta = +0.667$（Large）**，合并 McNemar **`n10=6 vs n01=0, p = 0.0313 (*)`**（显著）；
  - **`Group H vs Group A（单智能体）`**：合并 McNemar **`n10=11 vs n01=2, p = 0.0225 (*)`**（显著）；
  - **`Group H vs Group G_rand`（定向变异 vs 随机变异）**：`H` 闭卷均值更高（`43.3%` vs `36.7%`, Cliff's $\delta=+0.222$）且 **跨种子标准差压缩近一半（`11.5% / 10.0%` vs `20.8%`）**；但 3 种子样本量下 McNemar `p = 0.7266` 尚未达显著阈值，提示定向变异在小样本历史集上的核心贡献是**稳健性与低方差**，而非单靠变异压倒随机搜索。
- **原始数据与矢量图**：[`exp8a_learned_router_summary.json`](./phase5_step8_rigor/exp8a_learned_router_summary.json)、[`exp8b_multiseed_hist10_summary.json`](./phase5_step8_rigor/exp8b_multiseed_hist10_summary.json)、[`exp8a_learned_router_vs_heuristic_holdout24.svg`](./phase5_step8_rigor/exp8a_learned_router_vs_heuristic_holdout24.svg)、[`exp8b_multiseed_hist10_pareto.svg`](./phase5_step8_rigor/exp8b_multiseed_hist10_pareto.svg)。

---

## 十、全离线（零网络、零 API）五项严谨深化实证套件（O-1 ～ O-5）

依托本地持久化的 **4,513 条真实大模型评测记录**（累计 `13,614,904` Token）与 **2,456 份补丁诊断轨迹**，在 10.36 秒内完成 5 项零网络离线实验（归档于 [`phase5_offline_rigor/offline_rigor_suite_summary.json`](./phase5_offline_rigor/offline_rigor_suite_summary.json)）：

### 10.1 O-1：真实异构 API 货币计费建模（解决路线图 B-6）
采用公开云端三梯队输入/输出单价（`deepseek-v4.1-flash`: \$0.14/\$0.28、`qwen-plus`: \$0.40/\$1.20、`qwen-max`: \$1.60/\$6.40 per 1M tokens）：
- **`Holdout-24`**：`Seed_FlagshipMax` 单题均价 `\$5.433 mUSD`（每修好一题 `\$10.866 mUSD`），`Group B-5` 单题 `\$2.567 mUSD`（每修一题 `\$5.133 mUSD`）；而进化解 **`Group D` 单题仅 `\$0.523 mUSD`（较 B-5 省 `-79.6%`、较 `FlagshipMax` 省 `-90.4%`，每修一题 `\$0.698 mUSD` 便宜 `15.6` 倍！）**，**`Group H` 单题仅 `\$0.606 mUSD`（较 B-5 省 `-76.4%`、较 `FlagshipMax` 省 `-88.8%`）**。
- **`Hist-Holdout-10`**：`Seed_FlagshipMax` `3/10 @ \$6.064 mUSD`（`\$20.21 mUSD/fix`），`Group D` `3/10 @ \$3.539 mUSD`，而 **`Group H` 斩获 `5/10 @ \$0.560 mUSD`（较 `FlagshipMax` 省 `-90.8%`、较 B-5 省 `-78.6%`、较 D 省 `-84.2%`，单缺陷修复成本便宜 `18.0` 倍！）**。矢量图：[`o1_monetary_cost_pareto_holdout24.svg`](./phase5_offline_rigor/o1_monetary_cost_pareto_holdout24.svg)。

### 10.2 O-2：路由器 11 档 λ 曲线、Oracle 上界、特征消融与 LORO-64 未见新仓零样本路由（解决路线图 B-4）
- **Leave-One-Repo-Out (LORO-64) 完全未见第 4 仓库零样本路由**（仅用 3 个仓库拟合路由器，测试在从未见过的第 4 个仓库上）：
  - `Group D` 档案：`Learned_v2` **`52/64 (81.2%)`** vs `Heuristic_v1` `36/64 (56.2%)` → **`+25.0pp`, 精确 McNemar `p = 0.0001 (***)`**；
  - `Group H` 档案：`Learned_v2` **`47/64 (73.4%)`** vs `Heuristic_v1` `33/64 (51.6%)` → **`+21.8pp`, `p = 0.0026 (**)`**；
  - `Group H_meta` 档案：`Learned_v2` **`44/64 (68.8%)`** vs `Heuristic_v1` `30/64 (46.9%)` → **`+21.9pp`, `p = 0.0026 (**)`**。
- **理论 Oracle 上界**：`Holdout-24` 档案 Oracle 为 `18/24@1890`（D）/ `16/24@1885`（H），表明学习型路由虽已显著领先启发式规则，距离理论 Oracle 仍有约 `1.3k～2.0k tok` 压缩空间（直接支撑后续语义 Embedding 路由研究）。矢量图：[`o2_router_operating_curve_and_ablation.svg`](./phase5_offline_rigor/o2_router_operating_curve_and_ablation.svg)。

### 10.3 O-3：4,513 次真实评测故障谱系取证
- **全局 4,513 次真实评测分布**：`resolved = 2,275 (50.4%)`、`empty_patch = 1,195 (26.5%)`、`test_failed = 951 (21.1%)`、`compile_failed = 85 (1.9%)`、`timeout = 7 (0.2%)`；按复杂度层，`L4_official_swebench_hist`（`n=2,772`）通过率 `35.8%`、`empty_patch` 占比高达 `32.8%`，远难于 `L1–L3`（`69.3%～79.9%`）。
- **进化提准的核心机理证据（`Holdout-24`）**：`Group A`（`12/24 = 50.0% empty_patch`）与 `Group B-5`（`9/24 = 37.5% empty_patch`）大量栽在空补丁/截断崩塌；而多目标进化冠军将 **`empty_patch` 骤降至 `0/24 (0.0%)`（Group D）与 `1/24 (4.2%)`（Group H）**（降幅 `-89%～-100%`），清晰揭示了进化增益的结构性机理。

### 10.4 O-4：30 随机种子 × 10 代离线校准代理长周期收敛验证（明确标注为离线代理）
> 说明：本项采用基于真机规律校准的确定性离线代理评测器（零网络），专门检验长周期 30 种子动力学（区别于 9.2 节的真机大模型 3 种子实测）。
- `Group C`：`HV = 0.4586 ± 0.0160`（`n=1.0`）；`Group G_rand`：`HV = 0.6498 ± 0.0455`；`Group H`：**`HV = 0.6720 ± 0.0196`**（`BestRate = 99.2 ± 1.7%` 最高，`n = 6.4` 最丰富，**较 C Wilcoxon `p = 0.000002`, Cliff's `δ = +1.000`**，较 `G_rand` 标准差压缩 **`-56.9%`**）；`Group D`：`HV = 0.6785 ± 0.0158`（`H vs D` `p = 0.118`，印证种子拓扑齐备时二者训练 HV 接近，而 `H` 的核心优势体现在 9.2 节的未见泛化 `p = 0.0215`）。矢量图：[`o4_offline_30seed_convergence_pareto.svg`](./phase5_offline_rigor/o4_offline_30seed_convergence_pareto.svg)。

### 10.5 O-5：64 题完整性审计（7/7 全过）与全项目真机 McNemar 显著性总表
- **已达统计学显著（$p < 0.05$）的真机配对检验汇总**：
  - `Holdout-24`: `D_BestAcc vs A_Single` (`p = 0.000244 ***`), `D_BestAcc vs C_Scalar` (`p = 0.000977 ***`), `H_LearnedHiRel vs A_Single` (`p = 0.0225 *`)；
  - `Exp 8A 路由消融`: `Holdout-24 合并 72 题次 v2 vs v1` (`p = 0.0118 *`), `Hist-10 合并 30 题次 v2 vs v1` (`p = 0.0127 *`)；
  - `O-2 LORO-64 未见新仓`: `v2 vs v1` (`D: p = 0.0001 ***`, `H: p = 0.0026 **`, `H_meta: p = 0.0026 **`)；
  - `Exp 8B 3 种子官方历史集 30 题次`: `H vs D (StaticBest)` (`p = 0.0215 *`), `H vs D (HighRel)` (`p = 0.0391 *`), `G_rand vs D` (`p = 0.0313 *`), `H vs A` (`p = 0.0225 *`)。
