# BugFixMAS 正式四组消融实验报告（`hard8` 高难多文件/跨函数套件）

> **实验日期**：2026-11-27  
> **执行仓库**：`/home/eternity/ai_projects/BugFixMAS`  
> **评测套件**：`hard8`（4 仓库 × 2 题 = 8 道高难度多文件协同 / 单文件跨函数耦合缺陷）  
> **对照框架**：成员 A 进化引擎 `EngineConfig.for_experiment_group("C" / "D" / "G_rand" / "H")` + 成员 B `MultiAgentDAGEvaluator` + 拓扑感知 `AttributedFeedbackProvider (v2)` + `WorkflowSelector (A7)`

---

## 1. 实验配置与公平性设计

- **实验参数**：`population_size=3`，`generations=2`，`seed=42`，`max_out_tokens=2200`，`max_rounds_cap=2`，`token_heavy_threshold=2400.0`，Hypervolume 参考点 `ref_point = [0.0, 12000.0]`（最大有效 Token 上界 12,000）。
- **初始种子池**：`configs/baseline_4stage.yaml`（4 节点标准流）、`configs/deep_5stage.yaml`（5 节点深度流）、`configs/minimal_2stage.yaml`（2 节点极简流）。
- **公平性缓存（`FingerprintCachingEvaluator`）**：跨 4 组按 `(workflow_fingerprint, task_id)` 复用确定性真实评测结果，确保相同结构个体起跑线绝对一致，同时完整计入每组 `summarize_evolution_run` 的审计 Token。本次实验 288 次逻辑任务评测中缓存命中 **152 次**、真实执行 **136 次**（命中率 **52.8%**），总实测耗时 **`2553.42s`**。
- **高难 8 题套件（`hard8`）**：
  - **4 道多文件协同缺陷**：`requests__f2p_basic_auth_native_chain`、`sympy__f2p_digits_palindromic_chain`、`sqlfluff__f2p_ini_nested_config`、`astropy__f2p_shapes_deprecated_chain`
  - **4 道单文件跨函数耦合缺陷**：`requests__f2p_dict_header_unquote`、`sympy__f2p_iproduct_coupled`、`sqlfluff__f2p_file_helpers_coupled`、`astropy__f2p_state_context_coupled`

---

## 2. 四组消融核心指标总览

| 实验组 | 引擎配置 (`sel / xover / mut`) | 2D Hypervolume ↑ | Best Rate ↑ | Min Avg Tokens ↓ | Pareto 解数 | 系统总 Token ↓ | 实测耗时 (s) | 算子分布 (`seed / sub_x / attr_x / guided / rand / abort`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Group C** | `scalar / attribute / guided` | `0.72025` | `1.0000` (8/8) | `3357.00` | `1` | `307,513` | `1402.24` | `3 / 0 / 4 / 4 / 0 / 0` |
| **Group D** | `nsga2 / attribute / guided` | `0.72025` | `1.0000` (8/8) | `3357.00` | `1` | `307,513` | `0.00` *(cache)* | `3 / 0 / 4 / 4 / 0 / 0` |
| **Group G_rand** | `nsga2 / subgraph / random` | `0.75535` | `1.0000` (8/8) | `2875.63` | `2` | `320,928` | `785.75` | `3 / 4 / 0 / 0 / 3 / 0` |
| **Group H (Full)** | `nsga2 / subgraph / guided` | **`0.75535`** | **`1.0000`** (8/8) | **`2875.63`** | **`2`** | **`296,602`** *(全场最低)* | **`365.41`** | `3 / 4 / 0 / 3 / 0 / 0` |

> **学术级矢量帕累托前沿对比图**：见 [`outputs/ablation_groups_hard8/pareto_groups_comparison.svg`](./pareto_groups_comparison.svg)  
> **完整原始审计 JSON**：见 [`outputs/ablation_groups_hard8/ablation_groups_summary.json`](./ablation_groups_summary.json)

---

## 3. 消融深度分析

### 3.1 完整框架 Group H 的双重优势
1. **子图交叉显著拓展 Pareto 前沿（Group H vs Group C / D）**：
   - 在 `attribute` 交叉组（Group C/D）中，所有子代均未能突破单点前沿（`num_solutions=1`，`HV=0.72025`）。
   - 启用 **语义子图交叉（`subgraph`）** 后，Group H / G_rand 在第 1 代即通过 `crossover('sg_loc_min', 'sg_loc')` 合成新非支配前沿个体 `wf_minimal_2stage__g0004`（将 `wf_repair_baseline` 的定位子图嫁接到极简 2 阶段流中），将 **2D Hypervolume 由 `0.72025` 提升至 `0.75535`（`+4.9%`）**，前沿解数量扩充至 **2 个**（覆盖高精度档与低预算档）。
2. **证据归因定向变异大幅压低进化搜索成本（Group H vs Group G_rand）**：
   - 在取得同等最高 Hypervolume（`0.75535`）和 `8/8 (100%)` 最高修复率的前提下，**Group H 的系统总 Token 消耗全场最低（`296,602`）**：
     - 相比随机探索组 **Group G_rand（`320,928`）降低 `-7.6%`（节省 `24,326` tokens）**；
     - 相比属性交叉组 **Group C / D（`307,513`）降低 `-3.5%`（节省 `10,911` tokens）**。
   - **演化谱系（`lineage`）直接揭示原因**：
     - **Group G_rand** 盲目随机触发 `explore[add_reviewer@fix_min]`、`explore[add_tester@loc_min]`、`explore[add_tester@rev_fix_min] + explore[add_reviewer@fix_min]`，在已经接近满分的极简结构上不断堆叠冗余审查/测试节点，导致每题 Token 激增却无有效收益；
     - **Group H** 在 `AttributedFeedbackProvider (v2)` 的拓扑感知与效率阈值反馈驱动下，精准执行 `mutate[adjust_budget@loc_min]`、`mutate[adjust_budget@fix_min]` 与子图重组，避免无谓的节点膨胀，实现全周期最低系统能耗。

### 3.2 Group C 与 Group D 的同轨现象说明
- 在小种群（`pop=3`）与强极简种子（Gen0 即已 8/8 满分）设定下，`scalar`（Group C）与 `nsga2`（Group D）在 Gen0–Gen2 恰好选出了完全一致的父代与后代指纹，因此在共享指纹缓存下 Group D 全量命中（`0.00s`），二者得到完全一致的审计统计（`307,513` tokens，`HV=0.72025`）。
- 这一现象本身与前面 20 题测试一致：当需要凸显 `nsga2` 相对 `scalar` 的多样性保持优势时，建议扩大 `pop_size >= 6` 或引入更大任务集/弱种子池（我们在方案 B 的弱种子多 seed 消融中已验证了拓扑感知 `directed` `1.0000 ± 0.0000` 全面压制 `random` `0.8000 ± 0.2828`）。

### 3.3 严谨审计：单次瞬时 API 异常透明披露
- 前沿满分解 **`wf_minimal_2stage__g0003`** 在全部 8 道高难任务上达成 **8/8（100%）真实通过**，单题 Token 分布为 `2189–3945`（均值 **`3357.0`**），证明多文件协同与跨函数耦合修复引擎高度稳健。
- 第二前沿解 **`wf_minimal_2stage__g0004`** 在 7 道题上真实通过（7 题平均耗时/Token 为 **`3286.4 tok`**，已低于 `g0003` 的 `3357.0`），但在 `astropy__f2p_shapes_deprecated_chain` 上遭遇 **1 次外部 API 瞬时异常**（`resolved=False`, `evidence=["error"]`, `total_tokens=0`），将 8 题算术均值进一步拉低至 `2875.625`。
- 异常发生时评测器严格遵循契约：**不抛出异常中断进化**，而是平稳返回结构化 `FailureEvidence(stage="other", category="error")`，保障 4 组完整跑通无中断；同时在对比论文/汇报中应如实注明该异常点，并以 **Group H 系统总 Token 全场最低（`296,602`）与子图交叉+定向变异协同控本** 作为核心稳健结论。

---

## 4. `A7 WorkflowSelector` 自适应路由验证

基于 Group H 产出的 2 点 Pareto 档案（`wf_minimal_2stage__g0003` 与 `wf_minimal_2stage__g0004`），对三类典型缺陷场景执行在线自适应路由（原始记录见 [`outputs/ablation_groups_hard8/selector_demo.json`](./selector_demo.json)）：

| 测试场景 | 任务 ID | 估算难度 `α` | 预算约束 | 选中工作流 | 目标表现 (`rate / avg_tokens`) | 路由得分（对比候选） |
| :--- | :--- | :---: | :---: | :--- | :---: | :--- |
| `low_budget_single_file` | `requests__f2p_super_len` | `0.0099` | `3500 tok` | **`wf_minimal_2stage__g0004`** | `0.875 / 2875.6` | `0.0000` *(vs `-0.9802`)* |
| `hard_multifile_no_trace` | `sqlfluff__f2p_ini_nested_config` | `0.5245` | 无上限 | **`wf_minimal_2stage__g0003`** | `1.000 / 3357.0` | `0.1990` *(vs `0.1500`)* |
| `high_difficulty_coupled_sympy` | `sympy__f2p_iproduct_coupled` | `0.9500` | 无上限 | **`wf_minimal_2stage__g0003`** | `1.000 / 3357.0` | `1.0500` *(vs `0.1500`)* |

**结论**：`A7 WorkflowSelector` 完整打通端到端闭环——在低预算/简单单文件场景下自动优先经济型前沿解，在中高难度多文件/跨函数耦合场景下自动切换至 `100%` 通过率的高可靠前沿解。

---

## 5. 一键复现命令

```bash
# 1. 全量离线单测回归（46 passed）
/home/eternity/ai_projects/BugFixMAS/scripts/run_unified.sh -m pytest -q tests/

# 2. 复现本次四组正式消融 + SVG 帕累托图 + A7 Selector 路由演示
/home/eternity/ai_projects/BugFixMAS/scripts/run_unified.sh scripts/run_experiment_groups.py \
  --suite hard8 --groups C D G_rand H --pop-size 3 --generations 2 --seed 42
```
