# BugFixMAS 成员 A → 成员 B 对接说明

> 版本：2026-11-24 ｜ 作者：成员 A
> 目的：说明 A 侧进化引擎已就绪的部分，以及 B 侧需要实现的接口，以便尽快端到端联调。

---

## 0. 获取代码与协作方式

仓库：https://github.com/yingjieshng-afk/BugFixMAS

```bash
git clone https://github.com/yingjieshng-afk/BugFixMAS.git
cd BugFixMAS
conda create -n bugfixmas python=3.11 -y && conda activate bugfixmas
pip install -r requirements.txt
pytest                      # 应看到 33 passed
git checkout -b dev-eval    # B 的开发分支，从 main 拉出
```

| 分支 | 用途 |
|---|---|
| `main` | 稳定分支，只通过 PR 合入 |
| `dev-evolution` | 成员 A：进化引擎 |
| `dev-eval` | 成员 B：评测器 / 证据提取 / 反馈生成 |

约定：

- B 的代码放在 `src/evaluation/` 下（如 `local_swe_evaluator.py`、`feedback_provider.py`），测试放 `tests/test_evaluation_*.py`。
- **`src/interfaces/schema.py` 是双方共享契约，修改前先沟通**，改动单独提 PR。
- API Key 只通过环境变量 `DASHSCOPE_API_KEY` / `.env` 传入，`.env` 已被忽略，切勿提交。
- 数据集、SWE-bench 仓库克隆放 `datasets/`、`repos/`，实验输出放 `outputs/`，均已被 `.gitignore` 忽略。

---

## 1. A 侧当前进度

| 计划任务 | 文件 | 状态 |
|---|---|---|
| A2 工作流编码 | `src/interfaces/schema.py` | ✅ DAG 校验、WRITE_REPO 隔离、子图边界、EvoMAS 导出、A/B 联调数据结构 |
| A3 NSGA-II | `src/evolution/nsga2.py` | ✅ |
| A4 Pareto 档案 | `src/evolution/archive.py` | ✅ |
| A5/A6 子图接口检查 + 交叉 + 定向变异 | `src/evolution/operators.py` | ✅ |
| 阶段 4 进化主循环 | `src/evolution/engine.py` | ✅（目前用模拟评测器跑通） |
| A7 自适应工作流选择器 | `src/evolution/selector.py` | ✅ |

单元测试 33 个全部通过（`pytest`）。**A 侧目前只差接入真实评测器。**

整体数据流：

```mermaid
flowchart LR
    E["EvolutionEngine (A)"] -- "WorkflowConfig + task_ids" --> V["Evaluator (B: LocalSweEvaluator)"]
    V -- "List[EvaluationResult]" --> E
    E -- "WorkflowConfig + EvaluationResult" --> F["FeedbackProvider (B: B6/B7)"]
    F -- "MutationFeedback + FailureEvidence" --> M["FeedbackMutator (A)"]
    M --> E
    E --> AR["ParetoArchive"] --> S["WorkflowSelector (A7)"]
```

---

## 2. B 需要实现的两个接口

数据结构全部已在 `src/interfaces/schema.py` 中定义，**请直接 import 使用，不要另起结构**；如需加字段请先和 A 商量。

### 接口 ①：评测器（对应 B3 + B4 + B5）—— 最优先

```python
from typing import List, Sequence
from src.interfaces.schema import WorkflowConfig, EvaluationResult

class Evaluator(Protocol):
    def evaluate(self, workflow: WorkflowConfig, task_ids: Sequence[str]) -> List[EvaluationResult]:
        ...
```

最简单的做法是给现有 `LocalSweEvaluator` 包一层适配器：

```python
class SweEvaluatorAdapter:
    def __init__(self, evaluator):
        self.ev = evaluator

    def evaluate(self, workflow, task_ids):
        return [self.ev.run_single(workflow, t) for t in task_ids]
```

**要求：**

1. **按工作流真正执行（B3 的核心）**：`run_single` 需要读取 `WorkflowConfig` 的 `nodes`（角色 / prompt_template / model_id / tools / max_tokens）和 `edges`（拓扑顺序 + data_key），按 DAG 拓扑序调度各 Agent。也可以用 `workflow.to_evomas_dict()` 交给 EvoMAS MasRuntime 执行。
   - 进化过程中节点数量、Prompt、模型、预算都会变化，执行器**不能写死**为固定的四个角色。
   - 只有持有 `ToolPermission.WRITE_REPO` 的节点可以改仓库（schema 已保证最多一个）。
2. **外层重试**：测试失败后的回流由 `workflow.feedback_policy` 控制（`max_outer_retries`、`route_on_*_fail`，值为角色名，如 `"repair"`、`"reviewer"`），**图本身不会有回边**。
3. **返回 `EvaluationResult`**，每道题一个：
   - `task_id`：SWE-bench 实例 id，如 `sympy__sympy-20590`（选择器会据此解析仓库名）
   - `workflow_id`：原样回填传入的 `workflow.workflow_id`
   - `resolved`：FAIL_TO_PASS 全部通过且 PASS_TO_PASS 不退化
   - `token_usage`：**该工作流所有 Agent、所有重试轮次的 Token 总和**（这是第二优化目标，必须如实统计）
   - `failure_evidence`：未解决时至少给一条
4. **`FailureEvidence.stage` 只能取**：`patch_apply` / `compile` / `unit_test` / `regression_test` / `timeout` / `other`。
5. **可复现**：同一工作流、同一题尽量固定 temperature/seed；每题评测前仓库回到干净的 `base_commit`（你已有的 clean 校验 + 自动回滚即可）。
6. **不要抛异常中断进化**：单题崩溃请返回 `resolved=False` + `stage="other"` 的证据。

### 接口 ②：反馈生成器（对应 B6 + B7）—— 可以晚一点

```python
from src.interfaces.schema import MutationFeedback, FailureEvidence

class FeedbackProvider(Protocol):
    def generate(self, workflow: WorkflowConfig, results: Sequence[EvaluationResult]
                 ) -> List[Tuple[MutationFeedback, Optional[FailureEvidence]]]:
        ...
```

**要求：**

- `workflow_id` = 传入工作流的 id。
- `trigger_evidence_id` = 触发这条建议的 `FailureEvidence.evidence_id`。
- `target_candidates`：按可疑程度排序的 **`agent_id` 列表，必须是工作流中真实存在的节点**（这就是 B6 故障归因的输出）。
- `mutation_type_candidates`：按优先级排序，**只能使用以下 7 个取值**：

| 取值 | A 侧会做什么 |
|---|---|
| `modify_prompt` | 把 rationale + 证据（stage/category/message/test_name/file_path）注入目标节点 Prompt |
| `change_model` | 目标节点换模型池中另一个模型 |
| `adjust_budget` | stage 为 `timeout` 或 category 含 `truncat` 时加预算 ×1.5，否则减预算 |
| `add_reviewer` | 在目标节点后插入只读审查节点 |
| `add_tester` | 在目标节点后插入测试验证节点（会用证据里的 `test_name`） |
| `remove_node` | 删除目标节点并旁路连接（修复节点受保护） |
| `add_test_feedback_edge` | 修改 `feedback_policy` 把对应失败阶段路由到目标角色 |

- `rationale`：一句人话原因，会写进 Prompt，建议 ≤ 200 字。
- `confidence`：0~1。< 0.3 时 A 侧会打乱候选顺序做探索。
- 返回元组的第二项请带上对应的 `FailureEvidence`，`modify_prompt` / `adjust_budget` / `add_tester` 会用到。

> 在 B6/B7 完成前，A 侧用 `engine.HeuristicFeedbackProvider`（按 stage 查规则表）顶替，**联调不必等 B6/B7**。它的规则表也可以作为 B6 的初版参考。

---

## 3. 联调步骤

**Step 1（B）基线能跑**：用仓库里的 4 节点基线工作流，在 1 道题上调 `adapter.evaluate(wf, [task_id])`，检查返回的 `EvaluationResult` 合法：

```python
from src.interfaces.schema import WorkflowConfig, EvaluationResult
wf = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")   # loc_1 -> fix_1 -> rev_1 -> test_1
results = adapter.evaluate(wf, ["sympy__sympy-20590"])
EvaluationResult.model_validate(results[0].model_dump())
```

可参考 `tests/test_engine_selector.py` 中的 `MockEvaluator`，它就是一个满足接口的最小评测器示例。

**Step 2（A+B）冒烟测试**：5～10 道已检出 `base_commit` 的 sympy / sqlfluff 题：

```python
from src.evolution.engine import EvolutionEngine, EngineConfig
from src.interfaces.schema import WorkflowConfig
from src.evaluation.local_swe_evaluator import LocalSweEvaluator, SweEvaluatorAdapter  # B 提供

def build_sample_workflow():
    return WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")

engine = EvolutionEngine(
    evaluator=SweEvaluatorAdapter(LocalSweEvaluator(...)),
    task_ids=TASKS,
    config=EngineConfig(population_size=4, generations=2, seed=0),
)
result = engine.run([build_sample_workflow()])
result.archive.save_json("outputs/pareto_smoke.json")
print(result.history)
print(result.lineage)
```

**Step 3** 扩大规模，与单 Agent 基线 / 固定 Multi-Agent 基线对比 Pareto 前沿。

**Step 4** B6/B7 完成后替换 `HeuristicFeedbackProvider`，做"定向变异 vs 随机变异"消融。

---

## 4. 需要 B 回复确认的问题

1. `run_single` 目前的签名是什么？能否改为接收 `WorkflowConfig`？
2. B3 打算自己写 DAG 调度器，还是走 EvoMAS MasRuntime（`to_evomas_dict()`）？
3. 单题平均评测耗时与 Token 大约多少？（决定种群规模和代数）
4. 第一批冒烟测试用哪几道题？

---

5. B 侧依赖（smolagents / deepseek_harness 等）的版本，请补进 `requirements.txt`。

---

## 5. 关键文件速查

| 文件 | B 需要关注的内容 |
|---|---|
| `src/interfaces/schema.py` | `WorkflowConfig`、`EvaluationResult`、`FailureEvidence`、`MutationFeedback` |
| `configs/baseline_4stage.yaml` | 联调用基线工作流 |
| `src/evolution/engine.py` | `Evaluator` / `FeedbackProvider` 协议；`HeuristicFeedbackProvider`（B6 规则表参考） |
| `src/evolution/operators.py` | `MutationType` 七种变异的具体实现 |
| `tests/test_engine_selector.py` | `MockEvaluator` 示例 |

## 6. 运行环境

- conda 环境：`bugfixmas`（Python 3.11），`pip install -r requirements.txt`
- 在项目根目录运行 `pytest`（`pytest.ini` 已限定只跑 `tests/`）
- 导入方式统一用 `from src.xxx import ...`，从项目根目录运行
