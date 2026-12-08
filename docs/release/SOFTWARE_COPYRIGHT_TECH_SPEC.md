# 软件著作权登记技术说明书（草案定稿版）

## 一、软件基本信息

- **软件全称**：BugFixMAS 多智能体软件缺陷自动修复拓扑进化与评测平台
- **软件简称**：BugFixMAS
- **版本号**：V1.0
- **开发语言与运行环境**：Python 3.11+（纯标准库核心 + Pydantic v2 + PyYAML + Git Worktree / Docker 容器化沙箱），支持 Linux / WSL2 / macOS
- **核心接口契约守卫**：统一数据契约模块 `src/interfaces/schema.py`（由 SHA-256 自动化守卫测试 `tests/test_contract_integrity.py` 保障接口零漂移）

---

## 二、软件设计目标与总体架构

本软件面向真实开源代码仓库（Python）中的自动化软件缺陷定位、补丁合成、回归测试与成本控制问题，通过**双目标帕累托进化（准确率 vs 真实美元成本）**自动搜索紧凑高效的多智能体有向无环图（DAG）协作工作流，并配套**零泄漏跨文件 AST 调用链上下文构造、非破坏性复现测试守卫、真实逐调用缓存账单核算、任务级跨仓选流器与容器化并发评测沙箱**。

```mermaid
flowchart LR
    A["公开 Issue + Base Commit"] --> B["跨文件 AST 符号调用链构造器 (Pillar 2)"]
    A --> C["任务级跨仓选流器 v3 (Pillar 4)"]
    D["NSGA-II 双目标拓扑进化引擎 (src/evolution/)"] --> E["ParetoArchive 多预算前沿档案"]
    E --> C
    C --> F["MultiAgentDAGEvaluator 拓扑执行器"]
    B --> F
    F --> G["ReproGuard v3 非破坏性复现门禁 (Pillar 5)"]
    F --> H["BillingLedger 真实逐调用缓存账单 (Pillar 3)"]
    G --> I["Git Worktree / Docker 300 题并发沙箱 (Pillar 1)"]
    I --> D
```

---

## 三、八大核心功能模块清单

| 编号 | 模块名称 | 核心源码路径 | 核心技术与创新功能 |
| :---: | :--- | :--- | :--- |
| **M1** | 统一数据结构与接口契约守卫 | `src/interfaces/schema.py`、`tests/test_contract_integrity.py` | 定义 `WorkflowConfig`、`AgentNodeSpec`、`FunctionalSubgraphSpec`、`EvaluationResult`、`MutationFeedback` 强类型 Schema 及 SHA-256 防篡改守卫 |
| **M2** | 双目标 NSGA-II 拓扑进化与算子引擎 | `src/evolution/{engine,nsga2,operators,archive,metrics}.py` | 实现 `S_progress` 阶段进度同分决胜、Hypervolume 指标、功能子图端口契约交叉（唯一写锁安全）与失败证据定向变异 |
| **M3** | 任务级跨仓自适应选流器（v1/v2/v3） | `src/evolution/{selector,selector_v3,generalization}.py` | 提取零泄漏静态、AST 复杂度与初检不确定性特征，结合不确定性成本护盾与内折嵌套 LORO 自动择优实现跨仓工作流路由 |
| **M4** | 多智能体 DAG 拓扑执行与零先验检索 | `src/evaluation/{dag_llm_evaluator,repo_search_tools,current_repo_index}.py` | 严格单写者契约收口（`strict_single_writer`）、`context_bus` 端口校验、多跳只读仓内检索与 AST 函数级精准切片 |
| **M5** | 跨函数/跨文件 AST 符号调用链上下文构造器 | `src/evaluation/cross_file_ast_context.py` | 解析相对/绝对 import、基类继承与函数调用图，沿 2 跳符号调用链自动发现并按预算切片跨文件关联生产模块 |
| **M6** | 非破坏性复现测试门禁与 ReproGuard v3 | `src/evaluation/repro_guard_v3.py` | 零泄漏合成复现脚本防幻觉验证、毫秒级静态 AST 预审、仓库自适应超时、脆性断言软护盾与严格单调 Tier 0..4 防覆写锁盘 |
| **M7** | 真实逐调用账单与搜索/部署盈亏平衡核算 | `src/evaluation/billing_ledger.py` | 兼容解析 OpenAI/DashScope/DeepSeek `cached_tokens` 实付折扣，严格拆分离线搜索与在线部署费用并计算盈亏平衡题数 `N*` 及 Bootstrap 95% CI |
| **M8** | 确定性 F2P+P2P 沙箱与 SWE-bench Lite 300 并发底座 | `src/dataset/f2p_patch_evaluator.py`、`src/evaluation/swebench_docker_harness.py`、`docker/Dockerfile.swebench_worker` | 临时 git worktree 隔离执行 + 强隔离 Docker 并发评测调度（`--network=none`、CPU/内存/进程限额、断点续跑与官方 `predictions.jsonl` 导出） |

---

## 四、技术指标与测试验收（实测核验）

- **自动化单元测试覆盖**：全仓回归测试 **`≥ 260` 项 100% 通过**（远超立项承诺 `≥ 100` 项），覆盖契约守卫、NSGA-II 支配排序、子图交叉唯一写锁、选流器零泄漏、账单缓存折扣、跨文件 AST 调用链解析、Docker 容器硬隔离与 ReproGuard v3 预审。
- **端到端核心实证指标**：
  - Stage 1 等预算 2D 留出前沿（`M=35` 跨 4 仓原生历史真题）：NSGA-II 留出 Hypervolume 较标量扫参高 **`+0.1002`**（BCa 95% CI `[+0.0423, +0.1645]`，严格不跨零）；
  - 真实离线搜索与在线部署盈亏平衡：单种子搜索开销 `$0.5016`，相对 `Flagship_Max / B-5 / B-4` 仅需 **`54 / 118 / 209` 题**即可完全回本；DashScope 热前缀缓存实测直省 **`36.7%–74.5%`**；
  - 跨文件 AST 符号调用链（`MultiFile-Local-33`）：仅给 Top-1 种子文件时次要真改文件 Recall@3 由词法基线 `21.4%` 提升至 **`38.1%`**（Recall@5 达 **`47.6%`**）；
  - 非破坏性复现守卫：将深流编译失败彻底清零（`5 → 0`），结合失败门控升阶在 `M=35` 创下单流 **`48.6% (17/35) @ $0.00143/题`** 新高。
