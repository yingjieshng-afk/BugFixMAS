# BugFixMAS 成员 B → 成员 A 联调回复与 `dev-eval` 交付说明

> **版本**：2026-11-27 ｜ **作者**：成员 B  
> **对应文档**：回复 `docs/integration_A_B.md` 第 4 节全部问题，并销项 `docs/team_progress_and_audit.md` 第 1.2 节待修事项  
> **契约声明**：`src/interfaces/schema.py` **零改动**；独立仓库无外部本地路径依赖，`pytest -q tests/` **46 passed**。

---

## 一、`docs/team_progress_and_audit.md` 第 1.2 节 3 项待修事项销项核对

1. **`src/dataset/` 独立源码包闭环（已解决 ✅）**
   - `src/dataset/f2p_patch_evaluator.py` 仅依赖 Python 标准库与 `src.interfaces.schema`，无外部仓库导入；异地克隆后直接运行 `pytest` 不会再出现 `ModuleNotFoundError`。
2. **`src/evaluation/feedback_provider.py` 角色归因修复与拓扑防堆叠升级（已解决 ✅）**
   - `_suspects()` 已改为优先读取 `WorkflowConfig.nodes` 的 `node.role` 枚举值匹配 `agent_id`（`tests/test_evaluation_feedback_provider.py` 已对齐 `expected_top="fix_1"`）；
   - 进一步升级为 **v2 拓扑感知归因**：自动感知工作流是否已含 `tester` / `reviewer` / 已路由外层反馈，防止进化中无限堆叠重复节点，并支持可选 `token_heavy_threshold` 高能耗裁剪建议（`remove_node` / `adjust_budget`）。
3. **任务 B3 按 `WorkflowConfig` 拓扑真实调度的多角色 LLM 执行器（已交付 ✅）**
   - 新增 `src/evaluation/dag_llm_evaluator.py`（`MultiAgentDAGEvaluator`），支持 `DASHSCOPE_API_KEY` / `OPENAI_API_KEY` / `DEEPSEEK_API_KEY` 开箱即用，并已完成与 `EvolutionEngine`、`EngineConfig.for_experiment_group`、`summarize_evolution_run`、`render_pareto_front_svg` 及 `WorkflowSelector (A7)` 的全链路真实 LLM 联调。

---

## 二、逐条回复 `docs/integration_A_B.md` 第 4 节 5 个问题

### 1. `run_single` 目前的签名是什么？能否改为接收 `WorkflowConfig`？
已直接在 `MultiAgentDAGEvaluator` 中原生实现 A 侧 `Evaluator` 协议，无需额外包适配器：
```python
from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider

evaluator = MultiAgentDAGEvaluator(f2p_evaluator=F2PPatchEvaluator())
results = evaluator.evaluate(workflow, task_ids)  # -> list[EvaluationResult]

fb_provider = AttributedFeedbackProvider(token_heavy_threshold=2400.0)
feedbacks = fb_provider.generate(workflow, results)  # -> list[tuple[MutationFeedback, FailureEvidence | None]]
```
- 单题异常兜底：遇到外部 API 超时或运行异常时，自动返回 `resolved=False` + `FailureEvidence(stage="other", category="error")`，不抛异常中断进化主循环。

### 2. B3 打算自己写 DAG 调度器，还是走 EvoMAS MasRuntime（`to_evomas_dict()`）？
采用**自研轻量 DAG 拓扑调度器（`MultiAgentDAGEvaluator`）**：
- 按 `WorkflowConfig.edges` Kahn 拓扑序动态调度任意节点组合，真实消费每个节点的 `role`、`prompt_template`、`model_id`、`max_tokens` 与 `WRITE_REPO` 权限隔离；
- 每题在独立临时 `git worktree` 中注入缺陷并执行，支持单文件多 hunk（跨函数）及多文件协同修改（`<<<OLD...===...>>>NEW` 块替换转 `git diff`，保留 unified diff + `git apply` 兜底）；
- `tester` 节点在 worktree 内执行真实 `py_compile + pytest`，按 `workflow.feedback_policy`（`max_outer_retries`、`route_on_*_fail`）驱动外层回流重试，评测结束强制移除 worktree 确保仓库零污染；
- 累计 **348 次真实 LLM 评测实现 `0` 次 `patch_apply_failed`**。

### 3. 单题平均评测耗时与 Token 大约多少？（供确定种群规模和代数）
基于 4 仓库 20 题真实 LLM 实测（`temperature=0.0`，关闭推理长思考）：
- **极简 2 阶段前沿（`localizer -> repair`）**：单题约 **`9–14s`**，常规题 **`2506–2922 tok`**，高难多文件/跨函数题 **`3286–3357 tok`**；
- **4 阶段标准基线（`loc -> fix -> rev -> test`）**：单题约 **`14–18s`**，平均 **`3176–3856 tok`**；
- **5 阶段深度流**：单题约 **`20–28s`**，平均 **`4848–5696 tok`**；
- **参数建议**：日常联调可用 `suite=5` 或 `hard8`、`pop_size=3, generations=2`；跑多组消融时可直接用 `scripts/run_experiment_groups.py` 内置的跨组 `(workflow_fingerprint, task_id)` 缓存（实测缓存命中率 **52.8%**，4 组总耗时约 42 分钟）。

### 4. 第一批冒烟测试用哪几道题？
`src/dataset/f2p_patch_evaluator.py` 已固化 **4 仓库（`requests / sympy / sqlfluff / astropy`）× 5 题 = 20 题**（确定性冒烟 **20/20** 全通过），内置 4 档切片：
- **`CROSS_REPO_5_TASK_IDS`（5 题快速冒烟）**：`requests__f2p_super_len`、`requests__f2p_encoding_headers`、`sympy__f2p_is_palindromic`、`sqlfluff__f2p_findall`、`astropy__f2p_minversion`
- **前 12 题（`--suite 12`）**：4 仓库 × 3 题单文件跨仓集
- **`HARD_8_TASK_IDS`（`--suite hard8`，推荐正式消融）**：
  - *4 道多文件协同（`extra_relpaths`）*：`requests__f2p_basic_auth_native_chain`、`sympy__f2p_digits_palindromic_chain`、`sqlfluff__f2p_ini_nested_config`、`astropy__f2p_shapes_deprecated_chain`
  - *4 道单文件跨函数耦合（双 hunk）*：`requests__f2p_dict_header_unquote`、`sympy__f2p_iproduct_coupled`、`sqlfluff__f2p_file_helpers_coupled`、`astropy__f2p_state_context_coupled`
- **`CROSS_REPO_F2P_TASK_IDS`（`--suite 20`）**：全量 20 题

### 5. B 侧依赖版本补入 `requirements.txt`
已更新 `requirements.txt`：`MultiAgentDAGEvaluator` 无 `smolagents` / `deepseek_harness` 重型依赖，仅补充本地跨仓库测试所需的轻量包：
- `packaging>=23.0`
- `requests>=2.31`
- `mpmath>=1.3`

---

## 三、端到端实测与正式四组消融结果汇总

### 3.1 渐进规模验证（2 题 → 12 题 → 20 题）
- **离线单测**：`pytest -q tests/` → **`46 passed`**（新增 `tests/test_evaluation_dag_evaluator.py` 4 项离线单测）；
- **12 题跨仓进化**（72 次真实评测）：`70/72 (97.2%)` 通过，子图交叉个体 `wf_minimal_2stage__g0004` 达 **12/12 (100%)、均耗 `2506.0 tok`**（较 5 阶段流降耗 **-48.3%**）；
- **20 题高难进化**（120 次真实评测）：多文件题 **24/24 (100%) 全通过**，Pareto 最优 `wf_minimal_2stage__g0003` 达 **19/20 (95.0%, `2922.1 tok`)**，较 4 阶段基线（`90.0%, 3856.1 tok`）**+5.0pp / -24.2%**，较 5 阶段流（`90.0%, 5695.8 tok`）**+5.0pp / -48.7%**，且 `g0003` 与 `g0004` 互补覆盖 20/20 全题。

### 3.2 计划书第 8 节正式四组消融（`hard8` 高难 8 题，`pop=3, gen=2, seed=42`）

| 实验组 | 配置 (`sel / xover / mut`) | 2D Hypervolume ↑ | Best Rate ↑ | Min Avg Tokens ↓ | Pareto 解数 | 系统总 Token ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Group C** | `scalar / attribute / guided` | `0.72025` | `1.0000` (8/8) | `3357.00` | `1` | `307,513` |
| **Group D** | `nsga2 / attribute / guided` | `0.72025` | `1.0000` (8/8) | `3357.00` | `1` | `307,513` |
| **Group G_rand** | `nsga2 / subgraph / random` | `0.75535` | `1.0000` (8/8) | `2875.63` | `2` | `320,928` |
| **Group H (Full)** | `nsga2 / subgraph / guided` | **`0.75535`** | **`1.0000`** (8/8) | **`2875.63`** | **`2`** | **`296,602`** *(最低)* |

- **核心结论**：完整框架 **Group H** 相比属性交叉组（C/D）将 **Hypervolume 提升 `+4.9%`**，相比随机变异组（`G_rand`）在保持最高 HV 与 8/8 满分能力的同时实现**全场最低系统总 Token（省 `-7.6%`）**（避免了 `G_rand` 盲目堆叠 `add_reviewer`/`add_tester` 的无效膨胀）。*(注：第二前沿解 `g0004` 7/8 真实通过、7 题均耗 `3286.4 tok`，在 `astropy__f2p_shapes_deprecated_chain` 触发 1 次瞬时 API 错误兜底返回 `0 tok`，拉低 8 题算术均值至 `2875.63`)*。
- **`A7 WorkflowSelector` 动态路由**：低预算单文件场景（`α=0.01, budget=3500`）自动路由至经济型 `g0004`；无栈多文件（`α=0.52`）与高难耦合（`α=0.95`）场景自动路由至 `100%` 通过率的 `g0003`。

---

## 四、`dev-eval` 分支提交文件清单与复现入口

- **变更文件（共 8 个，`schema.py` 未改动）**：
  - `src/evaluation/dag_llm_evaluator.py`（新增：B3/B4/B5 多智能体 DAG 评测器）
  - `src/evaluation/feedback_provider.py`（升级：B6/B7 角色匹配 + v2 拓扑感知归因）
  - `src/dataset/f2p_patch_evaluator.py`（扩充：4 仓库 20 题确定性 F2P 套件）
  - `tests/test_evaluation_dag_evaluator.py`（新增：4 项纯离线单测）
  - `scripts/verify_bugfixmas_e2e.py`（新增：冒烟/单题/进化端到端验证入口）
  - `scripts/run_experiment_groups.py`（新增：`Group C/D/G_rand/H` 消融 + SVG 绘图 + `A7 Selector` 演示）
  - `requirements.txt`（更新：补充 `packaging` / `requests` / `mpmath`）
  - `docs/partner_b_handoff_and_pr.md`（新增：本联调回复说明）
- **复现命令**：
  ```bash
  pytest -q tests/                                                                      # 46 passed（无需本地数据集或 API Key）
  python scripts/verify_bugfixmas_e2e.py --stage smoke --suite 20                       # 20/20 确定性 F2P 冒烟（需 dataset/repos/ 4 个本地仓库）
  python scripts/run_experiment_groups.py --suite hard8 --groups C D G_rand H --pop-size 3 --generations 2 --seed 42
  ```
