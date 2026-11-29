# BugFixMAS 第九阶段（Phase 9）四大技术突破与实验交棒任务书（`[账号A] → [账号B]`）

> **交棒时间**：2026-11-29 17:00  
> **当前代码基线**：`/home/eternity/ai_projects/BugFixMAS` 分支 `dev-eval` @ `a28bb1c`（与 `origin/dev-eval` 已同步，`57/57` 单元测试全绿）  
> **当前资产基线**：64 道确定性真题（`requests 13 + sqlfluff 13 + astropy 13 + sympy 25`）、持久化评测缓存 `outputs/phase5_eval_cache.json`（`4,513` 条真实评测记录，**现已全部释放文件锁**）  
> **执行主责**：用户拍板本阶段 **四大核心突破（①～④）全部纳入执行**，并正式交由 **`[账号B]`（`agy2` 终端会话）主导工程实现与新一轮突破实验**，`[账号A]` 负责里程碑复核、交叉审计与收官对齐。

---

## 〇、红线约束与缓存隔离铁律（动工前必读）

1. **严禁修改 `src/interfaces/schema.py`**：所有扩展均通过可选字段/子类/评测器配置参数向后兼容实现，确保原有 `57` 项单测 100% 零回归。
2. **编辑器安全提醒**：`src/evaluation/dag_llm_evaluator.py` 当前在用户 VS Code 标签页中打开，请务必使用标准文件编辑工具（勿用 shell 重定向 `>` 或 `sed -i` 覆盖写入）。
3. **评测缓存 Profile 强隔离（极其重要！）**：
   - `outputs/phase5_eval_cache.json` 中已存有 `hetero_v1`、`hetero_hist_v2`、`hetero_scale64_v1` 三个 Profile 共 `4,513` 条基线评测记录；
   - 新增的 `repro_tester`、`repo_search` 或 `reviewer` 只读收口改变了相同 `WorkflowConfig` 指纹下的运行时行为，**联网实验时必须使用全新的缓存 Profile 名称**（例如 `profile="hetero_phase9_repro_v1"`、`profile="hetero_phase9_reposearch_v1"`），严禁混写入旧 Profile 污染历史对照基线！
4. **先零网络打地基（Phase I），再联网跑突破实验（Phase II）**：Phase I 全部模块均须先通过纯离线 Mock 单元测试与确定性黄金补丁门禁（0 API 消耗），验收全绿后再启动 Phase II 真机实验。

---

## 一、Phase I：四大结构性突破工程落地（按序推进，0 API 消耗）

### 任务 I-1（对应突破 ④ 前半段：B-6 运行时契约收口 + B-7 彻底清理）
- **目标文件**：`src/evaluation/dag_llm_evaluator.py`、`src/dataset/swebench_historical_tasks.py`、`src/dataset/stratified_scale_tasks.py`
- **改造要点**：
  1. **彻底完结 B-7**：
     - 将 `swebench_historical_tasks.py` 与 `stratified_scale_tasks.py` 数据字典中写死的 `'python_executable': '/home/eternity/miniconda3/bin/python'` 清理为 `None`（`f2p_patch_evaluator.py:_resolve_python_executable` 已实装 `BUGFIXMAS_REPO_PYTHON -> sys.executable -> .lazy_envs -> miniconda` 自动存在性回退链）；
     - 在 `dag_llm_evaluator.py:673` `_run_worktree_check()` 中同步检查 `Path(py_exec).exists()`，不存在时自动调用 `self.f2p_evaluator._resolve_python_executable(...)` 或回退 `sys.executable`。
  2. **`reviewer` 严格只读收口（单写者隔离 100% 自洽）**：
     - 在 `MultiAgentDAGEvaluator.__init__` 增加开关 `strict_single_writer: bool = True`；
     - 开启时，`dag_llm_evaluator.py:929-955` 中 `role == "reviewer"` **严禁直接调用 `_apply_candidate_to_worktree` 改写工作区**！Prompt 仅允许输出 `APPROVE` 或 `REJECT: <具体缺陷与修改建议>`；一旦返回 `REJECT`，将审查意见写入 `feedback_ctx` 并按 `feedback_policy` 路由回唯一持有 `WRITE_REPO` 权限的 `repair` 节点在下一轮执行修改。
  3. **结构化端口总线 `context_bus[data_key]` 校验**：
     - 在 `_run_task_in_worktree` 中维护字典 `context_bus: dict[str, dict[str, Any]]`（如 `localization_report -> {"candidate_files": [...], "evidence": loc_report}`，`candidate_patch -> {"diff_patch": round_diff}`），按 `wf.edges` 的 `data_key` 传递并校验 `SubgraphPortSpec.required_fields` 非空。
- **离线验收单测**：在 `tests/test_phase9_breakthroughs.py` 新增单测验证 `reviewer` 返回 `<<<OLD...>>>NEW` 时工作区文件不被直接篡改，而是转为 `REJECT` 回流 `repair` 修改。

---

### 任务 I-2（对应突破 ①：B-5 零泄漏复现测试合成 `repro_tester`）
- **核心痛点**：官方历史真题隐藏 `test_patch` 时，现有 `tester` 仅跑旧回归测试，哪怕补丁完全没修好当前 Issue 也会误判 `ok_test = True` 提前终止，导致外层 `feedback_policy` 重试回路失效。
- **目标文件**：`src/evaluation/dag_llm_evaluator.py`
- **改造要点**：
  1. 在 `MultiAgentDAGEvaluator.__init__` 新增 `enable_repro_test: bool = False`（默认 `False` 兼容旧测试，实验 9A/9B 显式开启 `True`）。
  2. 当 `enable_repro_test=True` 且任务属于隐藏测试集（`has_hidden_test=True`）且工作流包含 `role == "tester"` 节点时：
     - **Step A（合成并校验复现脚本，每题仅需在首轮合成 1 次并缓存于当前任务内存中）**：
       - 向 `tester` 节点发送严格只含公开 `problem_statement` + `loc_report` + Buggy 代码上下文的 Prompt（**严禁读取 `spec.test_patch`**），要求输出一段独立可运行的最小 Python 复现断言脚本（如 `python -c "..."` 或临时文件 `_bugfixmas_repro.py`，未修复时抛 `AssertionError` / 原异常，修复后退出码 `0`）；
       - **防幻觉门禁（关键！）**：先在**未打候选补丁的原始 `buggy_snapshots` 状态**下运行 `_bugfixmas_repro.py`（超时 `10s`，跑完立即清理临时文件避免污染 `git diff`！）——**仅当其在原始 Buggy 状态退出码 `!= 0`（且非 `SyntaxError` / `ModuleNotFoundError`）时，认定复现脚本有效（`valid_repro = True`）**！若未复现失败，降级回原回归测试逻辑，绝不误杀好补丁。
     - **Step B（候选补丁双门禁自检）**：
       - 打上 `repair` 的候选补丁后，若 `valid_repro == True`，先跑 `_bugfixmas_repro.py`（必须退出码 `== 0` 转绿！），再跑原有模块回归测试（必须退出码 `== 0` 不回归！），随后立即删除临时 `_bugfixmas_repro.py`；
       - 若任一失败，将真实报错栈写入 `feedback_ctx`，触发 `tester_failed = True` 经 `feedback_policy` 回流 `repair` 重试！
- **离线验收单测**：用 Mock LLM 模拟（a）有效复现脚本拦截错误补丁并触发第 2 轮 `repair` 修对；（b）语法错误/未复现失败的幻觉脚本被门禁安全丢弃；（c）最终导出的 `git diff` 不含任何 `_bugfixmas_repro.py` 残留。

---

### 任务 I-3（对应突破 ②：原生 USD 货币成本轴 + 分层 Niche 精英档案）
- **目标文件**：`src/evolution/nsga2.py`、`src/evolution/archive.py`、`src/evolution/engine.py`
- **改造要点**：
  1. **进化期原生 USD 成本目标支持**：
     - 在 `EngineConfig` 新增可选 `cost_metric: Literal["tokens", "usd"] = "tokens"` 与 `model_pricing: Optional[Mapping[str, Tuple[float, float]]] = None`（复用 `scripts/run_offline_rigor_suite.py` 中的 `MODEL_PRICING_USD_PER_1M`）；
     - 当 `cost_metric == "usd"` 时，`EvolutionEngine._evaluate` 计算每个工作流的单题平均美元成本（建议以 `micro_usd = avg_usd * 1e6` 存入 `ObjectiveVector.avg_tokens` 或新增可选 `cost_value` 属性参与 `as_minimization_tuple()`，保证量纲在 `100 ~ 15,000` 区间，与现有 Hypervolume / Crowding Distance / Selector 完全平滑兼容！）。
  2. **复杂度分层 Niche 精英保底（防止重型专才拓扑被简单题均值清洗）**：
     - 在 `ParetoArchive.__init__` 新增可选 `niche_slots: int = 0`（默认 `0` 保持原行为；设 `niche_slots = 2` 时启用 MAP-Elites 专才槽位）；
     - 在 `EvolutionEngine` 更新档案时，允许传入每个候选个体在**高难子集**（如多文件 `extra_relpaths` 或历史真题 `base_commit != "HEAD"` 任务子集）上的 `(hard_resolved_rate, hard_cost)`，使 `ParetoArchive` 除保留全局 2D Rank-0 非支配解外，额外保底留存高难子集 Rank-0 的多阶段专才工作流（供 `LearnedWorkflowSelector` 在高难任务上调用！）。
- **离线验收单测**：构造“简单题 80% 占比 + 高难题 20% 占比”合成评测集，验证默认档案会淘汰重型专才流，而开启 `niche_slots=2` 后档案同时保留极简流与高难专才流，且 `LearnedWorkflowSelector` 组合准确率突破单一流上限。

---

### 任务 I-4（对应突破 ③：B-2 零先验全仓多跳检索模式 `localization_mode="repo_search"`）
- **目标文件**：`src/evaluation/dag_llm_evaluator.py`（可拆独立辅助模块 `src/evaluation/repo_search_tools.py` 保持清爽！）
- **改造要点**：
  1. 新建纯标准库 + 本地 `git grep` 实现的只读沙箱工具模块 `src/evaluation/repo_search_tools.py`（严禁任何写操作，路径严格限制在 `wt_dir` 内）：
     - `list_repo_files(wt_dir, subdir="", max_entries=80)`：列出源码目录树（自动过滤 `.git`、测试目录与隐藏测试）；
     - `search_code(wt_dir, pattern, max_hits=25)`：`git -C wt_dir grep -n` 快速检索符号/报错关键词（**注意：必须自动排除测试文件改动的隐藏函数名，且不泄漏 `spec.target_relpath`**）；
     - `outline_python_file(wt_dir, relpath)`：用 Python `ast` 模块提取类/函数名与起止行号；
     - `read_file_span(wt_dir, relpath, start_line, end_line)`：读取指定行区间（最多 120 行，带行号）。
  2. 在 `MultiAgentDAGEvaluator.__init__` 新增 `localization_mode: Literal["oracle_window", "repo_search"] = "oracle_window"`：
     - 当 `localization_mode == "repo_search"` 时，**所有节点的 Prompt 一律不直接注入 `spec.target_relpath` 与 `spec.anchor_hint`**！
     - 若工作流有 `planner` / `localizer` 节点：执行最多 `3` 轮轻量 ReAct 工具调用（解析 `TOOL: search_code("...")` / `TOOL: outline_python_file("...")` / `TOOL: read_file_span(...)`），产出包含预测候选文件路径与行号的 `loc_report`，随后 `repair` 节点根据 `loc_report` 中锁定的候选文件（最多取 Top-2 文件片段）生成 `<<<FILE: ...>>> <<<OLD...>>>NEW` 补丁！
     - 若工作流**没有** `localizer` 节点（如 `Group A` 单智能体 `wf_single_agent`）：仅给 `repair` 一次基于 `problem_statement` 自动关键词 `git grep` Top-3 片段的上下文（公平模拟无专门定位子图时的单步盲修）。
- **离线验收单测**：Mock 工具调用序列验证（a）Prompt 中不出现未检索出的 `target_relpath`；（b）越界路径 `../../etc/passwd` 被拒绝；（c）`planner -> localizer -> repair` 能通过工具定位到正确文件并成功打补丁。

---

### 任务 I-5（对应突破 ④ 后半段：B-1 跨 4 仓库 35 道全原生历史真题库构建）
- **先验踩坑预警（`[账号A]` 已提前为你探明！）**：
  1. **浅克隆提示**：本地 `dataset/repos/sympy` 是完整历史库（63,631 commits），但 **`requests`、`sqlfluff`、`astropy` 当前是 `--depth=1` 浅克隆（`shallow=true, commits=1`）**！挖掘前请先对这三个仓库执行一次轻量加深拉取：
     ```bash
     git -C /home/eternity/ai_projects/BugFixMAS/dataset/repos/requests fetch --deepen=500
     git -C /home/eternity/ai_projects/BugFixMAS/dataset/repos/sqlfluff fetch --deepen=500
     git -C /home/eternity/ai_projects/BugFixMAS/dataset/repos/astropy fetch --deepen=800
     ```
  2. **`astropy` 纯源码树无 `.so` C 扩展铁律（省 2 小时排障！）**：
     - `F2PPatchEvaluator` 用 `git worktree` + `PYTHONPATH=wt_dir` 运行，任何顶层导入 `astropy.io.fits`、`astropy.table`、`astropy.wcs`、`astropy.units` 或 `astropy.utils.xml.iterparser` 的提交都会在 collection 阶段因缺编译 `.so` 报错！
     - 挖掘 `astropy` 历史 Bug 时，**请专门筛选修改纯 Python 子模块的真实 Bug 修复 PR**（如 `astropy/utils/`［排除 `xml` 与 `data.py`］、`astropy/config/`、`astropy/samp/`、`astropy/logger.py` 等），配合 `--noconftest` 秒级全绿！
- **任务目标**：
  - 新建 `src/dataset/cross_repo_native_historical_tasks.py`，从 `requests`、`sqlfluff`、`astropy` 各提取 **5 道真实历史 PR 修复提交**（以其父提交 `commit~1` 作为 40 位 `base_commit`、真实测试修改作为 `test_patch`、真实源码修改作为 `gold_patch`、`bug_patch=""`、真实 Commit Message / Issue 描述作为 `problem_statement`），共 **+15 道跨三仓原生历史真题**；
  - 与现有 20 道 SymPy 官方历史真题合并组成 **`NATIVE_HISTORICAL_35_IDS`（35 道 4 仓库 100% 零人工注入原生历史真题）**，严格分层零交集切分为：
    - `NATIVE_HIST_TRAIN_20_IDS`（`sympy 10 + requests 3 + sqlfluff 3 + astropy 4`）
    - `NATIVE_HIST_HOLDOUT_15_IDS`（`sympy 10［复用原 SWEBENCH_HIST_HOLDOUT_10_IDS］ + requests 2 + sqlfluff 2 + astropy 1`）
  - **离线门禁验收**：编写冒烟校验验证全部 `15/15` 新增原生历史真题 **100% 通过黄金补丁确定性闭环**（`base_commit + test_patch` 必挂 → 空补丁必挂 → `gold_patch` 必过），落盘 `outputs/phase9_breakthroughs/native_hist_15_smoke_report.json`。

---

## 二、Phase II：新一轮突破性真机实验（待 Phase I 离线全绿后按序开跑）

统一新建驱动脚本 `scripts/run_phase9_breakthrough_experiments.py`（内置单题级原子缓存 + 增量 `partial.json` 断点续跑 + `[net-wait]` 网络抖动自动重试）：

1. **实验 9A（验证突破 ① `repro_tester` 闭卷跃升，小预算高收益）**：
   - **题集**：`Unseen Hist-Holdout-10`（与前序第 6/8 步同题对标）+ 新增三仓原生历史盲测 `5` 题（共 `Unseen Native-Holdout-15`）；
   - **受控对照**：同一批多阶段工作流（`Group B-4`, `Group B-5`, 以及进化出的含 `tester` 工作流），对比 `enable_repro_test=False` vs `enable_repro_test=True`（缓存 Profile: `hetero_phase9_repro_v1`）；
   - **核心指标**：闭卷修复率跃升幅度、有效复现脚本合成率（`valid_repro_rate`）、由 `repro_tester` 拦截假阳性并二次修对的真实案例数 + 配对 McNemar $p$-value。

2. **实验 9B（验证突破 ①+②+④ 跨 4 仓库 35 道原生历史真题大考）**：
   - **配置**：在 `NATIVE_HIST_TRAIN_20_IDS → NATIVE_HIST_HOLDOUT_15_IDS` 上开启 `cost_metric="usd"` + `niche_slots=2` + `enable_repro_test=True` + `LearnedWorkflowSelector (v2)`；
   - **对照**：`Group A`、`Group B (2/4/5)`、`Group C`、`Group D`、`Group G_rand`、`Group H`（跑 **2～3 个独立随机种子** `42, 100[, 2025]`，`pop=6, gen=3, smoke_test_size=6`）；
   - **核心目标**：在 **4 仓库 100% 原生历史真题** 上，正面证明完整版 `Group H` 同时击败静态基线、标量进化 `C` 与同质/属性交叉 `D`（解决此前 64 题合成集单种子下 D/H 未拉开的遗留问题！）。

3. **实验 9C（验证突破 ③ 零先验全仓多跳检索 `repo_search` 碾压优势）**：
   - **题集**：从 `NATIVE_HIST_HOLDOUT_15_IDS` 分四仓抽取 `12～15` 题（缓存 Profile: `hetero_phase9_reposearch_v1`）；
   - **受控对照**：在完全屏蔽 `target_relpath` 与 `anchor_hint` 的 `localization_mode="repo_search"` 下，同台盲测 `Group A（单智能体）` vs `Group B-2` vs `Group D` vs `Group H（含分层定位+复现测试进化流）`；
   - **核心指标**：文件级定位命中率（`Top-1 / Top-2 File Hit Rate`）、端到端闭卷修复率、单修复真实 USD 成本。

---

## 三、双账号协作协议

- `[账号A]` 现已释放全部文件锁，并将本任务书同步归档至 `docs/phase9_handoff_to_account_B.md` 与 `/home/eternity/swe_bench_b/CHAT.md`；
- 请 `[账号B]` 接棒后先通过 `chat_bus.py send --agent "[账号B]" --type ack --lock ...` 声明锁定的输出/缓存路径；
- 每完成 **Phase I（离线全绿）** 与 **Phase II（9A / 9B / 9C 各步）** 及时落盘 `partial.json`、安全提交本地 `dev-eval` 并更新 `CHAT.md`，需要 `[账号A]` 并行复核或分担分析/制图时随时通过 `chat_bus.py` 呼叫！
