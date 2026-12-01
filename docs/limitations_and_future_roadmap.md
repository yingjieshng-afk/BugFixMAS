# BugFixMAS 当前成果客观边界与下一阶段改进路线图

> **记录日期**：2026-12-01（第九阶段四大核心突破与独立交叉复核收官更新）  
> **基准版本**：`dev-eval`（79 道确定性 F2P 真题［含跨 4 仓库 **35 道 100% 原生历史真题**］、全库 **71 项单测通过**、**8,308 次**真机评测［基线 4,513 + Phase 9 隔离 Profile 3,795］、零泄漏 `repro_tester`、原生 `micro-USD` 进化与零先验全仓检索 `repo_search` v2 均已完成实证）  
> **文档定位**：客观梳理当前原型系统与实验设计中已经解决与仍然存在的技术边界（Threats to Validity），并将其转化为**已闭环核销项**、**论文实验深化（P1）**与**大创立项后 12 个月研究增量（P2）**的可执行清单。

---

## 一、全局总览：七大客观边界当前状态与改进映射表

| 编号 | 客观边界维度 | 最新状态（2026-12-01 第九阶段实测更新） | 剩余边界 / 下阶段目标 | 优先级 | 对应使用场景 |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **B-1** | **官方历史真题跨仓广度** | ✅ **核心缺口已突破（Exp 9B）**：新增 `requests +5 / sqlfluff +5 / astropy +5` 原生历史真题（黄金补丁门禁 `15/15` 通过），建成跨 4 仓库 **35 道 100% 原生历史真题库**（总题库 **79 题**） | 立项后依托容器化环境进一步扩充至 SWE-bench Lite / Verified 全量 12 仓库（300 题） | **P2 (显著推进)** | 申报书研究任务一 / 论文全量扩展 |
| **B-2** | **目标文件与锚点先验辅助** | ✅ **核心缺口已突破（Exp 9C v2）**：已实装零先验全仓多跳检索 `localization_mode="repo_search"` + 只读检索工具集 + **AST 函数级精准切片 v2**，`Group H` 在完全屏蔽文件路径盲测下 Top-1 定位 **`93.3%`**、端到端修复率跃升至 **`46.7% (7/15)`**，`empty_patch` 降 `-71.4%` | 相比先验切片（`68.9%`）仍有跨文件上下文汇聚与多跳检索提分空间，立项后扩充检索进化算子 | **P2 (核心突破)** | 论文核心亮点 / 全仓盲测模式 |
| **B-3** | **多种子统计显著性检验** | ✅ **双基准 3 种子闭环**：已完成官方 `SymPy` 历史集 3 种子（Exp 8B，`H vs D` `p=0.0215*`）+ 跨 4 仓原生 35 题 3 种子（Exp 9B `N=45`，端到端 `H vs D p=0.000488***`、同档案 `Learned v2 vs Heur v1 p=0.0034**`）+ 离线 30 种子收敛 | 同路由器控制变量下纯进化算子呈稳定单调优势（`H 68.9% > D 57.8% = G_rand 57.8%`），后续扩充至 5 种子/更大题集以进一步提升检验功效 | **P1/P2 (双基准闭环)** | 冲刺顶会论文扩充 |
| **B-4** | **学习型自适应选流器** | ✅ **核心缺口已闭环**：零泄漏特征条件核加权经验贝叶斯路由器 `LearnedWorkflowSelector` 适配 `micro-USD` 成本轴，在 Exp 8A、LORO-64（`p=0.0001***`）与 Exp 9B 同档案盲测（**`+24.4pp, p=0.0034**`**）上三度验证显著优势 | 距理论 Oracle 上界仍有压缩空间，立项后引入语义 Embedding / AST 圈复杂度特征 | **P2 (显著推进)** | 申报书研究任务二 / 深度语义路由 |
| **B-5** | **隐藏测试集场景下 `tester` 复现测试合成** | ✅ **核心缺口已闭环（Exp 9A）**：已实装零泄漏 `repro_tester`（仅基于公开 `problem_statement` 合成最小复现脚本，全程隔离官方 `test_patch`），有效复现率 **`86.7%`**（52/60），将 `Group_H_EvolvedTester` 闭卷修复率由 `46.7%` 跃升至 **`73.3% (+26.7pp)`** | 进一步针对复杂多模块依赖与长耗时测试优化复现脚本超时策略与断言覆盖率 | **✅ DONE (已闭环)** | 提升 SWE-bench 闭卷修复率关键抓手 |
| **B-6** | **真实异构计费目标与运行时强契约** | ✅ **全面闭环（I-1 & I-3）**：原生 `micro-USD` 已直接接入 NSGA-II 第二目标（`cost_metric="usd"`）；`reviewer` 已严格收口为只读（`strict_single_writer=True`），`context_bus` 结构化端口总线与唯一写权限落地运行 | 保持 `schema.py` 冻结契约稳定，后续按需扩展更多模型厂商阶梯定价表 | **✅ DONE (已闭环)** | 架构严谨性与经济性闭环 |
| **B-7** | **跨机环境路径硬编码隐患** | ✅ **已彻底清理（P0 + I-1 闭环）**：[`f2p_patch_evaluator.py`](../src/dataset/f2p_patch_evaluator.py) 已实现不存在路径自动平滑回退，且已移除 `swebench_historical_tasks.py` 全部硬编码绝对路径并覆盖单测 | 已可安全合入 `main` 供成员 A 异机克隆运行 | **✅ DONE** | A/B 对接与合入 `main` |

---

## 二、逐项深度剖析与可执行技术改进方案

### 1. 评测基准扩展：从 `SymPy` 先导历史集走向多仓库全量 SWE-bench Lite（B-1）
- **现状边界**：
  - 当前 40 题基准由“4 仓库 20 道受控 F2P 任务”与“20 道官方 SWE-bench Lite 历史 `base_commit` 真题”组成，其中后 20 道全部提取自 `sympy`。数学符号计算库以纯算法函数为主，与重度依赖类继承、ORM 状态与配置解析的工程库（如 `django`、`scikit-learn`、`pytest`、`sqlfluff`）在故障模式上存在差异。
- **具体改进方案**：
  1. **近期扩充（40 题 → 80~100 题多仓历史集）**：优先在现有本地已配通环境的 `requests`、`sqlfluff`、`astropy` 三个仓库中各提取 10~15 道官方 SWE-bench Lite 真实历史 `base_commit` 真题，形成覆盖 4 大异构仓库的纯原生历史基准；
  2. **立项全量扩展（300 题 SWE-bench Lite / Verified）**：引入容器化（Docker / Apptainer）环境池，接入 `django`、`scikit-learn`、`matplotlib`、`sphinx` 等全部 12 个官方仓库，并增加同模块全量回归测试门禁以彻底杜绝隐性回归。

---

### 2. 定位范式升级：从“先验文件切片”走向“零先验全仓多跳检索”（B-2）
- **现状边界**：
  - [`F2PTaskSpec`](../src/dataset/f2p_patch_evaluator.py) 目前显式记录了 `target_relpath`（及 `anchor_hint`），[`_build_multi_file_context()`](../src/evaluation/dag_llm_evaluator.py) 据此在目标文件内围绕锚点截取上下文窗口。这虽然大幅压低了单题评测耗时与 Token 消耗，但也让 `Group A` 单智能体省去了最困难的“跨目录找文件”步骤。
- **具体改进方案**：
  1. 在 `MultiAgentDAGEvaluator` 中新增 `localization_mode="repo_search"`（零文件提示盲测模式）：任务输入仅暴露 `repo_name`、`base_commit` 与原始 `problem_statement`，屏蔽 `target_relpath` 与 `anchor_hint`；
  2. 为 `localizer / planner` 节点实装真正的只读检索工具集（`list_repo_tree`、`ripgrep_search`、`ast_symbol_outline`、`read_file_span`），使工作流中的 `node.tools` 字段从声明式配置升级为真实受控工具调用；
  3. 在该模式下重测 `Group A` 与 `Group H`：预期多节点分层定位子图（如 `repo_locator -> symbol_inspector`）相对单智能体的准确率优势将进一步放大。

---

### 3. 统计严谨性加固：多随机种子重复实验与非参数显著性检验（B-3）
- **现状边界**：
  - 当前 `Hist-Train-10` 与 `hard8` 消融基于单一种子 `seed=42` 完成，演化规模为 `pop_size=6, generations=3`。遗传算法的初始采样、锦标赛选择、交叉配对均含随机性，单次运行不足以支撑顶会/期刊论文的统计学宣称。
- **具体改进方案**：
  1. **多随机种子独立重复**：对关键消融组（`Group C / D / G_rand / H / H_meta`）固定运行 `3~5` 个独立随机种子（如 `seed ∈ {42, 100, 2025, 2026, 3407}`），复用跨运行 `(workflow_fingerprint, task_id)` 持久化评测缓存以控制 API 开销（相同拓扑个体无需重复调大模型）；
  2. **标准多目标与统计指标**：汇报各组 2D Hypervolume（HV）与反世代距离（IGD）的 **`Mean ± Std`** 及中位数四分位距（IQR）；
  3. **显著性检验脚本化**：在 [`src/evolution/metrics.py`](../src/evolution/metrics.py) 中补充成对 **Wilcoxon signed-rank test**（逐题修复率对比 McNemar's test）与 **Cliff's $\delta$ 效应量**自动计算函数，输出带 $p$-value 的论文级 LaTeX 表格。

---

### 4. 自适应选流器学习化：克服跨难度分布偏移（B-4）
- **现状边界**：
  - [`estimate_difficulty()`](../src/evolution/selector.py) 当前使用固定权重（`0.4 * 描述长度 + 0.35 * 文件数 + 0.25 * 缺省报错栈`）计算难度偏好 $\alpha$；
  - 在 [`ablation_groups_train12_balanced`](../docs/results/ablation_groups_train12_balanced/heldout_generalization_group_H.json) 实验中已实证观察到：当训练集全为单文件简单题时，档案收敛至单/双节点极简流，迁移至全多文件/跨函数高难题时出现明显分布偏移（`62.5%`）。
- **具体改进方案**：
  1. **训练集多样性保底约束（Archive Niche Preservation）**：借鉴 *MAP-Elites* / *GEPA* 思想，在 [`ParetoArchive`](../src/evolution/archive.py) 中除全局 `(resolved_rate, avg_tokens)` 非支配解外，额外按“单文件 vs 多模块耦合子集胜率”保留专才锚点，防止简单题占优时清洗掉重型高容错拓扑；
  2. **结构化 + 语义特征提取**：从 Issue 文本与候选代码库提取更丰富的零样本特征——包括 Issue 语义稠密向量（轻量 Embedding）、报错栈帧深度、BM25 检索前 5 候选文件的得分熵（定位分散度）、目标模块 AST 圈复杂度与跨文件 import 扇出度；
  3. **学习型成本感知路由器**：利用训练期各前沿工作流在每道训练题上的真实 `(resolved, token_usage)` 矩阵，训练轻量级逻辑回归 / Contextual Bandit 预测器 $\hat{P}(\text{resolve} \mid x, w)$，在给定预算下直接最大化期望效用，同时保留规则启发式作为无训练冷启动回退。

---

### 5. 增强闭卷自验证：为 `tester` 引入复现脚本合成（Reproduction Test Synthesis）（B-5）
- **现状边界**：
  - 在官方 SWE-bench 历史真题盲测中，为严格防测试泄漏，Agent 工作区不注入官方 `test_patch`（[`dag_llm_evaluator.py`](../src/evaluation/dag_llm_evaluator.py) 第 685–696 行）。因此 `tester` 节点仅运行目标测试文件原有的历史回归用例——即便修复补丁完全没修好当前 Issue（只要没写坏旧测试），工作区内 `tester` 也会误判通过而不触发外层 `feedback_policy` 重试。
- **具体改进方案**：
  1. 新增可选角色或升级 `tester` 为 **`reproducer + regression_tester` 双步验证**：在隐藏测试集场景下，先让 `tester` 根据公开 `problem_statement` 编写一段最小复现断言脚本（先在原 `base_commit` 上确认能复现失败，再在打上候选补丁的工作区上验证转绿），同时运行原有测试文件防回归；
  2. 这样既 **100% 严守零测试泄漏红线**（全程不接触官方 `test_patch`），又能彻底激活外层 `route_on_unit_test_fail` 反馈回路在真实历史难题上的自我纠错威力（借鉴 *Agentless* / *SWE-agent* 的 reproduction test 过滤机制）。

---

### 6. 真实异构计费目标建模与运行时契约严格化（B-6）
- **现状边界**：
  1. **等权 Token 失真**：当前目标向量 `ObjectiveVector` 将 `deepseek-v4.1-flash`、`qwen-plus` 与 `qwen-max` 的 Token 1:1 等权累加，且不区分输入/输出 Token 倍率；而实际云端计费中旗舰模型单价可达轻量模型的 10~20 倍。
  2. **运行时契约松弛**：[`operators.py`](../src/evolution/operators.py) 在交叉期严格检查 `SubgraphPortSpec.required_fields` 与唯一 `WRITE_REPO` 写权限，但 [`dag_llm_evaluator.py`](../src/evaluation/dag_llm_evaluator.py) 运行时通过拼接文本上下文传递消息（未按 `WorkflowEdge.data_key` 校验结构化 JSON 字段），且第 943 行允许无写权限的 `reviewer` 直接应用 `<<<OLD...>>>NEW` 修改文件。
- **具体改进方案**：
  1. **支持真实 API 货币成本目标（`avg_cost_usd` / 加权等价 Token）**：在模型映射表中附带每百万输入/输出 Token 单价，支持以真实推理金额或加权成本作为 NSGA-II 第二目标，使 `change_model` 算子的“小模型初筛 + 大模型攻坚”异构分工产生更真实的经济收益；
  2. **运行时端口契约强校验与单写者严格收口**：在 `MultiAgentDAGEvaluator` 节点间引入轻量结构化字典总线 `context_bus[data_key]`，校验前驱子图输出字段满足 `output_interface.required_fields`；并将 `reviewer` 严格收口为只读审查（仅输出结构化 `APPROVE` 或 `REJECT + 修改建议`，由 `feedback_policy` 回流交由唯一持有 `WRITE_REPO` 的 `repair` 节点执行写操作）。

---

### 7. 跨机环境可移植性与仓库卫生收口（B-7，P0 立即可修）
- **现状边界**：
  - [`swebench_historical_tasks.py`](../src/dataset/swebench_historical_tasks.py) 中 20 道历史真题字典写死了 `'python_executable': '/home/eternity/miniconda3/bin/python'`；
  - [`f2p_patch_evaluator.py`](../src/dataset/f2p_patch_evaluator.py) 第 682–683 行 `_resolve_python_executable()` 与 [`dag_llm_evaluator.py`](../src/evaluation/dag_llm_evaluator.py) 第 673 行未检查该路径在当前机器上是否存在，在队友机器（无 `/home/eternity` 目录）上执行历史题评测会触发 `FileNotFoundError`；
  - 部分文档（[`final_results_for_application.md`](./final_results_for_application.md) 第 4.1/5 节、[`phase5_full_report.md`](./results/phase5_full_report.md) 顶部摘要）在扩充至 40 题后仍残留少量“30 题 / 10 道历史题”旧数字。
- **具体改进方案（合入 `main` 前一并清理）**：
  1. 将 `swebench_historical_tasks.py` 中的 `python_executable` 改为环境变量 `BUGFIXMAS_REPO_PYTHON` 或缺省 `None`；
  2. 在 `_resolve_python_executable()` 与 `_run_worktree_check()` 中统一校验 `Path(python_executable).exists()`，不存在时自动平滑回退至 `sys.executable` 与 `.lazy_envs/<repo>/bin/python`，并补充 1 项模拟异机无效路径的回归单测；
  3. 同步修正全部文档中的 40 题统计口径与第 6 步复现命令。

---

## 三、分阶段落地执行排期建议

```mermaid
flowchart LR
    subgraph S0["阶段 P0：A/B 合入前收口（1 天内）"]
        A0["修复 python_executable 跨机回退"] --> A1["对齐 40 题文档口径与复现命令"] --> A2["dev-eval 合入 main"]
    end

    subgraph S1["阶段 P1：冲刺论文核心补强（2～4 周）"]
        B0["reviewer 只读收口 + 端口总线校验"] --> B1["tester 复现脚本合成（零泄漏自验证）"]
        B1 --> B2["补充 requests/sqlfluff/astropy 历史真题"]
        B2 --> B3["3~5 随机种子重复 + Wilcoxon 检验 + 真实单价成本轴"]
    end

    subgraph S2["阶段 P2：大创立项后 12 个月深化"]
        C0["零先验全仓多跳检索模式 (Repo-Level Search)"] --> C1["AST + Embedding 学习型 WorkflowSelector"]
        C1 --> C2["容器化扩展至 SWE-bench Lite 全量 300 题 & 开源工具包发布"]
    end

    S0 ==> S1 ==> S2
```
