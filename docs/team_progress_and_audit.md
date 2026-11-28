# BugFixMAS 双人阶段成果与全量闭环核对报告（v2 收官版）

> **核对基准**：GitHub 仓库 `yingjieshng-afk/BugFixMAS`
> - 成员 A（进化搜索与选流）：完成 `A1–A7` + 消融指标/超体积绘图（`metrics.py`）+ 递进变异与未见测试集泛化对比（`generalization.py`）
> - 成员 B（多智能体评测与归因）：提交 `4887ed8`，完成 `B1–B7` 全套真实多智能体 DAG 调度器、跨 4 仓库 20 题 F2P 基准与四组真实 LLM 消融实证

---

## 一、成员 B 最新提交（`4887ed8`）深度核对结论

成员 B 在 `origin/dev-eval` 提交了 `+2,593` 行高质量代码与真实实验产物，**不仅修复了初版全部遗留问题，还完整交付了难度最高的任务 B3 与真实大模型消融实验**：

1. **真实多智能体拓扑调度器（`src/evaluation/dag_llm_evaluator.py`）**
   - 严格按 `WorkflowConfig` 的 Kahn 拓扑序依次调度 `localizer → repair → reviewer → tester`，并在独立 `git worktree` 中完成缺陷注入、测试验证与现场清理。
   - 设计了 `<<<FILE:...>>> <<<OLD...===...>>>NEW` 多文件/多函数精确替换协议并自动转为标准 `git diff`，在 **348 次真实大模型评测中实现 `patch_apply_failed = 0`**。
2. **4 仓库 20 题真实 F2P 评测集（`src/dataset/f2p_patch_evaluator.py`）**
   - 覆盖 `requests`、`sympy`、`sqlfluff`、`astropy` 四大真实开源仓库共 20 道 `fail-to-pass` 任务（含跨文件修复与同文件多处耦合缺陷），离线冒烟 `20/20` 全部通过。
3. **v2 拓扑感知故障归因（`src/evaluation/feedback_provider.py`）**
   - 修复了早期角色匹配问题，新增现有节点角色感知（避免重复无限堆叠 `reviewer/tester`）与高开销任务预算压缩建议。
4. **真实大模型端到端进化与四组消融实证（`docs/partner_b_handoff_and_pr.md`）**
   - **20 题进化闭环**：搜索出的精简强化工作流达到 **95.0%（19/20）修复率、平均 2,922.1 Token**，相比四阶段基线（90.0%, 3,856.1 Token）**成功率提升 +5.0 个百分点、Token 降低 -24.2%**；相比五阶段重型工作流（5,695.8 Token）**Token 降低 -48.7%**。
   - **`hard8` 四组对照消融（`C / D / G_rand / H`）**：完整版 **Group H** 取得最高超体积 **`HV = 0.75535`**（较普通属性交叉组提升 **+4.9%**），达到 **100%（8/8）最佳修复率**，且系统总 Token（`296,602`）比随机变异组低 **-7.6%**。

### 代码复核发现的 2 个后续可打磨小细节（不影响当前主干运行）
1. **多模型路由映射**：`dag_llm_evaluator.py` 内置兜底 `LLMClient.chat` 在构造 HTTP 请求体时固定使用了 `self.default_model`，尚未将节点上的逻辑模型名（如 `Qwen3-8B` / `DeepSeek-V4-Flash`）映射为云端 API 的实际模型名；若后续实验需测试跨模型异构进化（`change_model`），在 `LLMClient` 中加一层字典映射即可生效。
2. **偶发网络异常重试**：单次 API 网络抖动抛异常时当前按 `resolved=False, tokens=0` 记账，会轻微拉低算术平均 Token；正式跑最终论文大表前，可在 `LLMClient._send` 中增加 1～2 次指数退避重试。

---

## 二、成员 A 本轮收官升级内容

1. **递进式三档防卡死 Prompt 变异 + 可选轻量 Meta-LLM 语义改写算子（`src/evolution/operators.py`）**
   - 针对同一失败阶段连续触发 `modify_prompt` 时原策略文本不变的问题，新增三档互补通用排错策略（`tier 1 → tier 2 → tier 3`），并在三档用尽或无实质变更时自动顺延尝试下一变异算子（如切换模型、插入审查节点、调整预算），彻底消除原地踏步克隆；
   - 新增可选的轻量语义改写器 `LLMPromptRewriter`（命令行 `--enable-meta-rewriter` 开启）：调用前后执行双重正则脱敏防单题路径/测试名泄漏，自动将改写消耗累计至 `EvolutionResult.meta_search_tokens` 纳入系统总账，遇到异常或重复自动回退确定性三档策略库。
2. **跨格式仓库名归一化匹配（`src/evolution/selector.py`）**
   - 新增 `normalize_repo_name()`，同时兼容 SWE-bench（`sympy__sympy-20590`）与本地 F2P 任务（`requests__f2p_super_len`、`psf/requests`），确保训练集同仓库历史胜率加分在未见新题上精准生效。
3. **算子真实改进率统计、Group A 单智能体基线与未见测试集泛化评估（`src/evolution/generalization.py` + `scripts/run_experiment_groups.py`）**
   - 实现 `analyze_operator_effectiveness()`（自动统计各交叉/变异算子支配父代率与入档存活率）、`build_single_agent_baseline_workflow()`（实验组 A 单智能体合法基线）与 `evaluate_heldout_generalization()`（内置训练/测试集重叠防泄漏拦截，一键对比自适应选流器、静态最优基线与 Group A/B 在未见新题上的表现，对应计划书实验组 A/B/E/H）。

---

## 三、双人任务总看板（A1–A7 & B1–B7）

| 任务编号 | 模块内容 | 负责人 | 状态 |
| :---: | :--- | :---: | :---: |
| **A1–A3** | 工作流 DAG Schema、NSGA-II 核心算子、固定容量 Pareto 档案 | 成员 A | ✅ **100% 已完成** |
| **A4–A5** | 端口契约功能子图交叉、三档递进防泄漏定向变异 | 成员 A | ✅ **100% 已完成** |
| **A6–A7** | 两阶段早停进化主引擎、归一化自适应选流器、超体积绘图与泛化评估 | 成员 A | ✅ **100% 已完成** |
| **B1–B2** | 跨 4 仓库 20 题真实 Git Worktree 隔离 F2P 评测环境与基线门禁 | 成员 B | ✅ **100% 已完成** |
| **B3** | 按 `WorkflowConfig` 拓扑序真实调用大模型的 `MultiAgentDAGEvaluator` | 成员 B | ✅ **100% 已完成** |
| **B4–B7** | 结构化测试证据提取、v2 拓扑感知故障归因与四组真实 LLM 消融验证 | 成员 B | ✅ **100% 已完成** |
