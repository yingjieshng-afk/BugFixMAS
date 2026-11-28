# BugFixMAS

面向自动化缺陷修复（SWE-bench）的**多目标进化多智能体工作流搜索**。

- 将多 Agent 修复工作流编码为带约束的 DAG（`WorkflowConfig`）
- 以 NSGA-II 同时优化 **修复成功率（↑）** 与 **平均 Token 消耗（↓）**
- 功能子图交叉 + 测试证据驱动的定向变异
- 根据新缺陷特征从 Pareto 前沿自适应选择工作流

## 目录结构

```
src/
  interfaces/schema.py             # 工作流 DAG 编码 + A/B 联调契约（EvaluationResult / MutationFeedback）
  evolution/                       # 成员 A：多目标进化搜索与自适应选流
    nsga2.py                       # NSGA-II 快速非支配排序与拥挤度算子
    archive.py                     # 固定容量 Pareto 外部档案
    operators.py                   # 子图端口契约检查 / 功能子图交叉 / 递进式反馈定向变异
    engine.py                      # 进化主循环 EvolutionEngine（支持消融实验组配置与两阶段早停）
    selector.py                    # 基于缺陷特征的自适应工作流选择器 WorkflowSelector
    metrics.py                     # 2D 超体积（Hypervolume）、消融汇总表与原生 SVG 演化图生成
    generalization.py              # 算子真实改进率分析与未见测试集泛化对比评估（防数据泄漏）
  dataset/
    f2p_patch_evaluator.py         # 成员 B：跨仓库 20 题真实 Git Worktree 隔离 F2P 补丁评测器
  evaluation/                      # 成员 B：真实多智能体 DAG 调度与故障归因
    dag_llm_evaluator.py           # 按拓扑序执行 WorkflowConfig 的多 Agent LLM 评测器
    feedback_provider.py           # 拓扑感知的测试失败归因与结构化变异建议生成
configs/                           # 异构种子工作流库（2/4/5 阶段 YAML 配置）
scripts/                           # 端到端闭环验证与多组消融实验运行脚本
docs/                              # 架构设计、文献综述、联调契约与阶段交接文档
tests/                             # 单元测试与集成测试套件
```

## 快速开始

```bash
conda create -n bugfixmas python=3.11 -y
conda activate bugfixmas
pip install -r requirements.txt
pytest            # 在项目根目录运行
```

运行 Agent 脚本需设置环境变量 `DASHSCOPE_API_KEY`（不要提交到仓库，可放在 `.env`）。

## 协作

- `main`：稳定分支；`dev-evolution`：成员 A；`dev-eval`：成员 B（建议）
- 修改 `src/interfaces/schema.py` 前请先沟通
- 对接说明：[docs/integration_A_B.md](docs/integration_A_B.md)
- 文献调研与创新性评估：[docs/literature_review_and_assessment.md](docs/literature_review_and_assessment.md)
- 阶段成果整合与联调核对：[docs/team_progress_and_audit.md](docs/team_progress_and_audit.md)
