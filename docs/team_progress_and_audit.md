# BugFixMAS 成员 B 提交核对与双人阶段成果整合汇报

> **核对基准**：GitHub 仓库 `yingjieshng-afk/BugFixMAS`
> - 成员 A 分支：`main` / `dev-evolution`
> - 成员 B 分支：`origin/dev-eval`（提交 `14a0ca4`，新增 4 个文件、291 行代码）
> - 结合材料：成员 B 前期两份受控评测与原型实验归档

---

## 第一部分：成员 B 新提交代码（`origin/dev-eval`）深度核对报告

### 1.1 提交内容与合规亮点

成员 B 基于最新主干切出了 `dev-eval` 分支，新增以下 4 个文件，**未侵入或破坏任何公共契约或 A 侧代码**：

| 文件路径 | 行数 | 对应计划任务 | 合规与亮点核验 |
| :--- | :---: | :---: | :--- |
| `src/evaluation/f2p_engine_adapter.py` | 71 | **B4 对接适配器** | 实现 `docs/integration_A_B.md` 约定的 `Evaluator.evaluate(wf, task_ids) -> list[EvaluationResult]` 协议；打通 `requests` 仓库两道真实 `fail-to-pass`（`requests__f2p_super_len`、`requests__f2p_encoding_headers`）的补丁落盘与回归验证。 |
| `src/evaluation/feedback_provider.py` | 62 | **B6 + B7 初版** | 实现 `AttributedFeedbackProvider.generate(...)` 协议；输出的 `MutationFeedback` 与 `schema.py` 100% 对齐，变异候选严格限定在 7 种 `MutationType` 枚举内，置信度（`0.45–0.85`）和 `rationale` 长度（`≤200`）均合规。 |
| `tests/test_evaluation_f2p_adapter.py` | 59 | **A↔B 闭环单测** | 验证了“评测失败产出 `FailureEvidence` → `AttributedFeedbackProvider` 归因 → A 侧 `FeedbackMutator` 变异工作流 → 复测通过”的跨模块数据闭环。 |
| `tests/test_evaluation_feedback_provider.py` | 99 | **B6/B7 独立单测** | 覆盖 `patch_apply`、`compile`、`unit_test`、`timeout` 四类失败阶段及 `resolved=True` 跳过逻辑。 |

---

### 1.2 沙箱实测查出的待修事项（合入 `main` 前需成员 B 同步修复）

1. **补提交被旧版 `.gitignore` 误拦截的 `src/dataset/` 源码包（A 侧已修复 `.gitignore`）**
   - `src/evaluation/f2p_engine_adapter.py` 导入了 `from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator`。此前根目录 `.gitignore` 写了无前导斜杠的 `dataset/`，导致 Git 把 `src/dataset/` 静默忽略未上传，异地跑 `pytest` 报 `ModuleNotFoundError: No module named 'src.dataset'`。
   - **现状**：A 侧已将 `.gitignore` 改为 `/dataset/` 放行 `src/dataset/`，成员 B 拉取最新 `main` 后补 `git add src/dataset/`（及依赖的 `src/utils/` 源码）即可。

2. **修复 `src/evaluation/feedback_provider.py` 中 `_suspects()` 角色匹配与条件短路 Bug**
   - **问题原因**：原 `_suspects()` 用角色名（`"repair"`、`"tester"`）去子串匹配 `agent_id`（`"fix_1"`、`"test_1"`），导致 `ranked` 恒为空列表 `[]`，永远退化为把排在第一位的 `"loc_1"` 当成头号可疑节点；同时 `or "truncat" not in msg` 条件恒真导致把 `tester` 排在 `patch_apply / compile` 首位。
   - **推荐替换代码**（直接读取 `WorkflowConfig.nodes` 上的 `node.role` 枚举值）：
     ```python
     STAGE_ROLE_ORDER = {
         "patch_apply": ["repair", "reviewer", "localizer"],
         "compile": ["repair", "reviewer", "localizer"],
         "unit_test": ["repair", "localizer", "tester"],
         "regression_test": ["repair", "reviewer", "tester"],
         "timeout": ["repair", "localizer", "reviewer", "tester"],
     }

     def _suspects(workflow: WorkflowConfig, ev: FailureEvidence) -> List[str]:
         stage = (getattr(ev, "stage", "") or "other").lower()
         msg = (getattr(ev, "message", "") or "").lower()
         roles = (
             STAGE_ROLE_ORDER["timeout"]
             if "truncat" in msg
             else STAGE_ROLE_ORDER.get(stage, ["repair", "localizer", "reviewer", "tester"])
         )
         nodes = getattr(workflow, "nodes", None) or []
         all_ids = [n.agent_id for n in nodes]
         ranked = [
             n.agent_id
             for r in roles
             for n in nodes
             if (n.role.value if hasattr(n.role, "value") else str(n.role)).lower() == r
         ]
         return list(dict.fromkeys(ranked + all_ids))
     ```
     *(注：同步将 `test_evaluation_feedback_provider.py` 中 `cases` 的 `expected_top` 从 `"loc_1"` 更新为 `"fix_1"`。)*

3. **下一步推进真实多角色 LLM 执行器（任务 B3）**
   - 当前 `DeterministicF2PEvaluator` 为零 LLM 契约验证器；合入 `main` 后下一步需接入按 `WorkflowConfig` 拓扑真实调用大模型的 DAG 执行器。

---

## 第二部分：双人项目阶段性成果全景整合汇报

### 2.1 四大核心阶段成果与实证指标

1. **受领域安全契约约束的多智能体工作流表示体系（成员 A 主责，双方冻结）**
   - 完成 `WorkflowConfig` Schema v0.1（[schema.py](../src/interfaces/schema.py)）与四阶段基线配置（[baseline_4stage.yaml](../configs/baseline_4stage.yaml)），固化 **Kahn 无环校验**、**全局唯一 `WRITE_REPO` 写权限隔离**、**功能子图边界校验** 与外层无环 `FeedbackPolicy`。
2. **防退化、防过拟合的多目标工作流进化引擎与自适应选流器（成员 A 主责）**
   - 实现里氏替换端口契约子图交叉与 7 类正则脱敏防泄漏定向变异（[operators.py](../src/evolution/operators.py)）；构建融合细粒度进展分字典序决胜、结构哈希缓存与两阶段冒烟早停的 `EvolutionEngine`（[engine.py](../src/evolution/engine.py)）及缺陷难度自适应选流器 `WorkflowSelector`（[selector.py](../src/evolution/selector.py)），**35 项自动化单测 100% 通过**。
3. **本地多仓库 SWE-bench 受控评测门禁与 59.1% Token 压降实证（成员 B 主责）**
   - 打通 `sqlfluff`、`sympy` 与 `requests` 真实 `fail-to-pass` 评测环境，落地 **`clean` 基线前置校验**、**`applied=True` 精确落盘门禁** 与 **自动回滚保护**；
   - 两题对照实测输出 Token 合计从 `74,574` 压降至 `30,501`（**总降幅 -59.1%**，其中 `sqlfluff-1725` 降幅 **-68.0%**、耗时从 `259.6s` 降至 `66.2s`）；
   - 在 5 类构造单/跨文件缺陷原型上实现 `FTP=1.0` 闭环，验证放宽熔断上限配合 `NSGA-II` 筛选可将胜出方案平均输出 Token 从 `2014.8` 进一步降至 `1628.2`（**-19.2%**）。
4. **A↔B 跨模块“评测证据 → 故障归因 → 定向变异”接口闭环打通（双方协同）**
   - `DeterministicF2PEvaluator`、`AttributedFeedbackProvider` 与 `FeedbackMutator` 已完成契约联调验证。

---

### 2.2 计划任务看板（A1–A7 & B1–B7）最新状态

| 任务编号 | 任务名称 | 负责人 | 当前完成度 | 下一步动作 |
| :---: | :--- | :---: | :---: | :--- |
| **A1–A7** | 工作流编码、NSGA-II、档案、子图交叉、防泄漏变异、进化主引擎、选流器 | 成员 A | ✅ **100%** | 配合 B 开展端到端真实进化联调 |
| **B1–B2** | SWE-bench 环境、三道门禁与单 Agent 基线 | 成员 B | ✅ **95%** | 扩充 10～30 道真实 F2P 任务清单 |
| **B3** | 按 `WorkflowConfig` 调度的多角色 LLM 执行器 | 成员 B | ⏳ **待接入** | 将零概率适配器升级为真实多 Agent DAG 调度 |
| **B4–B5** | 自动化测试评估与结构化失败证据提取 | 成员 B | ✅ **90%** | 补推 `src/dataset/` 源码包 |
| **B6–B7** | 故障归因与结构化变异建议输出 | 成员 B | 🟡 **80%** | 修复 `_suspects()` 角色匹配后合入 `main` |
