# Agent 进化 v2.1 预注册冻结实验协议（依据 `ASTRA_REVIEW_20261206_AGENT_EVO_V2.md`）

> **冻结日期**：2026-12-06 ｜ **模型与通道**：100% DashScope (`deepseek-v4.1-flash`, `OPENAI_API_KEY`) ｜ **硬费用上限**：`$4.00 USD`  
> **定位声明**：本轮在 `sympy` 与 `sqlfluff` 两个仓库的**全新零重叠样本（`Fresh-48`）**上独立回答两个核心科学问题（**不做四臂组合实验**，且明确这是**同两库的新任务验证**，不声称为再一次新仓库泛化）：
> 1. **Track 1（主实验）**：给纯文本搜索基线扩大预算后（`T0_large`：3× tokens / 2× calls），已晋级的 4 个结构化 `ast_query` 动作在紧凑预算（`T1_compact`）下是否仍然显著占优且更省费？在新家族与双动作组合压力题上表现如何？
> 2. **Track 2（诊断实验，不设晋级出口）**：在**同样能执行隔离 Python** 的条件下（匹配 `C0_raw_exec`），结构化行为探针包装（`C1_open`）究竟增加了什么？严格弃权门控（`C1_strict`）在压降误报时付出了多大召回代价？

---

## 0. 零成本前期描述性审计（已揭盲 Holdout-80，仅作背景，绝不当新召回预测）

对 v2.0 已揭盲的 `Holdout-80` 日志核查发现：
- `Group C` 的 `9` 个双种子干净捕获（`sympy` 9/50，`sqlfluff` 0/30）中：`5/9` 为生产代码内运行时异常（`PolynomialError`/`ValueError`/`NotImplementedError`/`AttributeError`），`4/9` 为可见规格中明确给出的可判定输出/异常/无 NaN 契约；`0/9` 依赖猜测未言明的格式细节。
- `Group C/D` 的 `16/80` 固定快照假警任务中：`12–13/16` 为轻量模型在短规格（`sympy` 中位 `205` 字符、`sqlfluff` 中位 `104` 字符、`0%` 含代码样例）下写出的语义错误 `AssertionError`（加 `1` 个反转异常契约）；仅 `1–2/16` 为调用层 `TypeError/ValueError`；基线 `A/B` 的 `5/80` 假警全部来自 `--noconftest` 破坏仓库自身 `conftest.py`（已于非新集 fixture 验证去掉盲目 `--noconftest` 可立即消除 `4/5` 历史假警）。

---

## 1. 全新零重叠数据集冻结（`Fresh-48`，固定种子 `2026120621`）

- **离线挖掘与严格排除规则**（由独立数据管理员模块 `src/agent_evo/v21_miner.py` 执行）：
  - 排除 v2.0 的全部 `Dev-20`、`Shadow-6`、`Holdout-80`（按 `task_id`、`base_commit`、`fix_commit`、PR 编号、`(repo, target_relpath, anchor_hint)` 及归一化生产代码 diff SHA-256 严格去重，并排除 merge/revert/backport/docs/ci/chore 提交）。
  - 在 `sqlfluff` 本地历史离线挖掘并经 `2×` 确定性 F2P 门禁验证后，连同剩余 2 道未用任务合计合格池 **`36`** 题（`≥ 24` 达标）；`sympy` 未用合格池 **`134`** 题。**严禁按规格长短、能否抓虫或工具能否答对选样。**
  - 按固定种子 `2026120621` 从合格池随机抽取 **`Fresh-48`（`sympy = 24, sqlfluff = 24`）**，再按固定种子预抽 **Track 2 子集 `Track-2-24`（`sympy = 12, sqlfluff = 12`）**。
- **预注册规格丰富度分层（`2B`）**：在运行任何新实验前，按冻结规则 `classify_spec_richness` 仅依据可见 issue 文本划分 `rich_contract` vs `sparse_title`，主表始终保留全样本，同时如实报告 `repo × richness` 分母（若 `rich_contract` 分母过小或单仓，绝不宣称识别出规格丰富度的独立效应）。

---

## 2. Track 1 冻结设计（主实验：`48 题 × 2 查询 × 3 臂 × 2 种子 = 576 次查询`）

- **三个实验臂**（全部使用完全相同的**无静默截断统一分页协议** `page_chars = 2400` + `OUTPUT_META` + `read_output_page`，分页调用与 token 统一计费）：
  1. `T0_compact`：纯文本基线（`list_files`, `grep_text`, `read_file`, `read_output_page`, `submit_ast_answer`），`12 calls / 3,600 tokens / 40s CPU`。
  2. `T0_large`（*expanded-budget baseline*，不预称“非饥饿”）：同上工具，**`24 calls (2×) / 10,800 tokens (3×) / 80s CPU`**。
  3. `T1_compact`：4 个已晋级 `ast_query` 动作 + 上述基线工具，`12 calls / 3,600 tokens / 40s CPU`。
- **每题 2 条查询（共 96 条独立查询，由独立 AST-direct oracle 封存答案，绝不以候选工具能否答对作为纳入条件）**：
  - **原四家族（`48` 条，每库每家族严格 `6` 条）**：`sync_defs_by_name`、`direct_subclasses`、`decorated_sync_methods`、`class_methods_by_owner`。
  - **压力查询（`48` 条，每库每类严格 `12` 条）**：
    1. 未见第五家族（`import_from_symbol_sites`）：查找 `scope` 内全部显式导入目标符号的 `ast.ImportFrom` 语句位置；
    2. 预定义双动作组合（`subclass_methods_composition`）：先找基类的全部直接子类、再找每个子类直接拥有的全部方法，强制审计 `used_both_composed_actions` 与 `chained_output_to_input`。
- **四级传输漏斗核对**：逐条记录 `oracle_answer` → `tool_full_return` → `agent_visible_content`（是否全部页已读）→ `final_submitted_answer`。
- **预注册唯一主比较与通过条件**：
  - 主比较：原四家族上 **`T1_compact − T0_large`**（每题先平均两种子，再库内成对重采样 4000 次，固定两库等权）。
  - 通过门槛：`diff >= +5.0 pp`、双侧 95% CI 下界 `> 0`、两库点差均为正、`T1_compact` 耗尽率 `<= 10%`。
  - 若宣称“更准且更省”，须同时满足实际平均 token 与同价表 USD 均更低并报告配对 CI。
  - 若主比较失败，绝不以 `T1_compact − T0_compact` 次比较替代；压力查询仅作迁移诊断，不显著不等于非劣。

---

## 3. Track 2 冻结设计（诊断实验：`24 题 × 2 种子 × 2 盲快照 × 4 臂 = 384 次快照检查`，不设晋级出口）

- **四个严格匹配的实验臂**（共享同一 Python 解释器、依赖、只读无网无密钥禁 oracle 沙箱、相同可见材料、相同 `9 calls / 4,200 tokens / 40s CPU` 预算；跨臂/跨快照零记忆）：
  1. `C0_base_fixed`：修复 `conftest` 处理后的既有仓库单测 runner（先在非新集 fixture 验证）。
  2. `C0_raw_exec`：同权限隔离原始 Python 代码执行工具（`run_python_snippet`）。
  3. `C1_open`：Dev-20 封存的开放行为探针（`behavior_assertion_check` + `behavior_exception_contract_check`，先于非新集验证参数 schema 校验修复）。
  4. `C1_strict`：严格弃权门控探针（`behavior_strict_contract_check`）：须引用公开文本中的 `evidence_source`，仅在有效调用触发生产代码内未处理崩溃或显式可见契约违背时报警；缺依据/模糊标题/调用方参数错误/环境初始化失败/超时均显式记为 `inconclusive`（弃权/基础设施失败）。
- **预注册报告口径（不设晋级出口）**：
  - 四臂作为 **4 个离散运行点**（不称连续 PR 曲线），主图横轴为固定快照任一种子假警任务率、纵轴为双种子干净捕获率；同时报告假警率精确单侧 95% Clopper-Pearson 上界（注：`0/24` 上界仍约 `11.7%`，绝不据此重开原 `<=2/80` 门槛）、弃权率、可执行率、预算耗尽率（`>10%` 标为工程失败，中途不改提示）。
  - 重点配对诊断 **`C1_open − C0_raw_exec`**（探针包装增益）与 **`C1_strict − C1_open`**（严格弃权代价），明确列出新增与丢失的任务 ID 清单。
  - 独立裁判先对匿名提交盲判并加密封存（`blind_verdicts_sealed.json` + `verdict_seal.sha256`），核验摘要后再揭盲分析。
