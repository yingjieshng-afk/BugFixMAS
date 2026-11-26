# BugFixMAS

面向自动化缺陷修复（SWE-bench）的**多目标进化多智能体工作流搜索**。

- 将多 Agent 修复工作流编码为带约束的 DAG（`WorkflowConfig`）
- 以 NSGA-II 同时优化 **修复成功率（↑）** 与 **平均 Token 消耗（↓）**
- 功能子图交叉 + 测试证据驱动的定向变异
- 根据新缺陷特征从 Pareto 前沿自适应选择工作流

## 目录结构

```
src/
  interfaces/schema.py   # 工作流编码 + A/B 联调数据结构（EvaluationResult / MutationFeedback）
  evolution/
    nsga2.py             # NSGA-II 算子
    archive.py           # Pareto 外部档案
    operators.py         # 子图接口检查 / 功能子图交叉 / 反馈定向变异
    engine.py            # 进化主循环 EvolutionEngine
    selector.py          # 自适应工作流选择器 WorkflowSelector
  evaluation/            # 成员 B：SWE-bench 评测与证据提取
configs/                 # 工作流 YAML 配置
docs/                    # 设计与对接文档
tests/                   # 单元测试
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
