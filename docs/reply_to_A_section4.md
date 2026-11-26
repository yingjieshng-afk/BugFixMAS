# B 侧对接回复（对应 `integration_A_B.md` 第 4 节）

Hi，B 侧目前的评测隔离、失败证据提取和归因反馈模块（`AttributedFeedbackProvider` 与 `DeterministicF2PEvaluator`）已按 `schema.py` 契约跑通本地闭环（`patch_apply` / `compile` / `unit_test` / `timeout` 归因与 `FeedbackMutator` 定向变异联调已验证），代码与单元测试已推送至 `dev-eval` 分支。针对第 4 节的 5 个问题同步如下：

1. **`run_single` 签名**：已统一收口为接收 `WorkflowConfig`（外层通过 `Evaluator.evaluate(workflow, task_ids) -> List[EvaluationResult]` 批量调用），返回值严格通过 `EvaluationResult.model_validate` 校验，`workflow_id` 原样回填。
2. **DAG 调度器实现方式**：B3 计划基于 `WorkflowConfig` 的 `nodes`、`edges` 和 `feedback_policy` 实现轻量拓扑调度器（支持按 `data_key` 传递中间产物、限定仅持有 `ToolPermission.WRITE_REPO` 的节点写仓库，以及按 `max_outer_retries` 和 `route_on_*_fail` 控制外层重试回流），确保节点增删或角色变化时不写死固定四阶段。
3. **单题平均评测耗时与 Token**：基于 `git worktree` 隔离 + `pytest` 定向用例执行，单题单轮评测耗时约 **1～3 秒**（纯本地测试开销）；接入真实 LLM 调用后，预计单题完整工作流（含重试）平均耗时约 **15～40 秒**，平均 Token 消耗约 **3k～12k tokens**（随模型档位和重试次数浮动），建议首轮真实冒烟先设 `population_size=4, generations=2`。
4. **第一批冒烟测试题目**：先用本地已完成 `git worktree` 隔离验证的 `requests` F2P 任务（`requests__f2p_super_len`、`requests__f2p_encoding_headers` 等）做零概率/随机扰动基线校验，随后切入 `sympy` 与 `sqlfluff` 已检出 `base_commit` 的 5～8 道题（如 `sympy__sympy-20590` 等）做真实模型联调。
5. **B 侧依赖补充**：B 侧核心评测与归因仅依赖标准库、`pydantic` 和 `pytest`；后续接入大模型调用客户端（如 `openai` 兼容接口 / `deepseek` 客户端）时，会把具体版本号补充更新到 `requirements.txt` 并同步通知。
