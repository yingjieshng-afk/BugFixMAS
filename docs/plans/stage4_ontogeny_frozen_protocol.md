# 大创「个体发育」单题内自适应修复插件：定稿冻结实验协议（`ontogeny-v2.0-FROZEN`）

> **定稿日期**：2026-12-06 ｜ **状态**：**Gate 0 离线零成本验证已 100% 通过，协议已冻结待实施（未启动联网实验）**  
> **前置依据**：[`大创_个体发育_路线判断与最小实验_20261205.md`](./大创_个体发育_路线判断与最小实验_20261205.md)、`70` 条真实 Build 2 v2 轨迹（Triage-20 v2 + Pilot-50）、Gate 0 离线实证（[`gate0_offline_results.json`](../../outputs/stage4_ontogeny_audit/gate0_offline_results.json)）与冻结盲测清单（[`formal12_dev4_frozen_manifest.json`](../../outputs/stage4_ontogeny_audit/formal12_dev4_frozen_manifest.json)）。  
> **工程红线（全程零妥协）**：
> 1. `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零字节改动）；
> 2. 全部在线实验 100% 独占 DashScope `OPENAI_API_KEY`（`deepseek-v4.1-flash`，严禁混用 `GPT_ADVISOR_API_KEY`）；
> 3. 严禁污染历史基线缓存 `outputs/phase5_eval_cache.json`；全部新产物写入独立目录 `outputs/stage4_ontogeny/`；
> 4. 严禁跨题持久化权重或修改模型参数，严禁向 Agent 暴露隐藏 `test_patch` / `gold_patch` / 含提交哈希的 `task_id`。

---

## 一、核心定稿结论与对原方案的 5 项关键升级

本协议严格保留原方案的**一句话研究定义**与**答辩三道防线**（单题内、题目结束清空权重、不更新模型参数，外层 NSGA-II 保持解耦），同时基于两轮算法审校与 Gate 0 离线实证，定稿以下 5 项硬修正：

1. **算法定稿：单题内贝叶斯定位信念（含证据消耗）替代乘性权重 Bandit**
   - 驳回普通 Bandit/EXP3 的数学理由：单题决策点仅 `1–3` 次（样本极少），且“读依赖文件”具有边际收益递减与非平稳性（读完嫌疑文件后，继续读依赖的价值骤降）；此前 4 类过程信号实质是**状态证据**而非动作奖励，硬套 Bandit 会把“读依赖发现线索”归因为“继续只读依赖”。
   - 定稿方案：显式维护隐变量 $Z \in \{0,1\}$（“正确修复需要查看/修改主目标文件以外的生产代码”）的对数几率信念 $\ell_t = \operatorname{logit} P(Z=1 \mid \mathcal{H}_t)$，每题初始化 $\ell_0 = 0$（最大熵 $b_0 = 0.5$，对应动作权重 $w_t = (1-b_t, b_t)$），采用预注册对数似然比（$\Delta\text{LLR}$）加法更新 + **读完嫌疑文件即扣回证据**，题目结束即销毁。
2. **动作定义定稿：事件触发的有界宏动作（`K = 5` 步微周期），且 `DEP` 允许跨文件编辑**
   - `70` 条真实 Build 2 v2 轨迹证实：在 `13` 道金标多文件题上，基座已主动读过其他生产文件的达 `10/13 (76.9%)`，但改全 `>=2` 文件的仅 `4/13`、解出的仅 `1/13`，且占全量失败 `78%` 的症结是“第 10 步仍 `edits=0`”。
   - 因此 **只在事件触发的决策点介入**（每题最多 `3` 次，间隔 `>= 3` 步），其余步骤保持 Build 2 v2 自由运行；`CUR` 聚焦收束探索、修改主文件，`DEP` 强制先定位/读取至少 `1` 个外部生产文件，**并允许直接修改依赖文件**（否则单步“查依赖”永远产不出编辑）。
3. **三臂对照定稿（`FREE` / `FIXED` / `ADAPT`）消除稻草人风险**
   - 仅对比 `ADAPT` vs `FIXED(0.5)` 无法排除“强制门控本身损害基座，`ADAPT` 只是少害了一点”的稻草人偏差。必须加入无门控基座 `FREE`（原版 Build 2 v2 + 被动信念日志）：机制成立要求 **`ADAPT > FIXED`**，可部署性要求 **`ADAPT >= FREE`（非劣）且单题成本增幅 `<= +15%`**。
4. **分叉估计器定稿：每分叉点双动作各跑一次（`ΔQ_rec`），零策略稀释**
   - 若在分叉点分别按 $w_{\text{fork}}$ 与 $0.5$ 随机采样动作，两支选出不同动作的概率至多 $|b_{\text{fork}} - 0.5| \le 0.35$，超过 `65%` 的分叉完全重合、效应被严重稀释。
   - 定稿在每个实际触发的决策点冻结 `ResumeState`，对 **`CUR` 与 `DEP` 两个宏动作各执行一次 `K=5` 步微周期**，直接估计推荐动作优势 $\Delta Q_{\text{rec}} = \mathbb{E}[E(\text{rec}) - E(\text{nonrec})]$。由于 `ADAPT` 为确定性决策而初始基线为 $0.5/0.5$，两者存在严格恒等换算：
     $$\Delta_{\text{policy}} = \sum_{a \in \{\text{CUR}, \text{DEP}\}} \bigl[\pi_{\text{ADAPT}}(a) - 0.5\bigr]\, Q(a) = \frac{1}{2}\,\Delta Q_{\text{rec}}$$
     故**原方案分叉止损线 `Δ_policy < 3 pp` 严格等价于 `ΔQ_rec < 6.0 pp`**。
5. **逐项验收与止损定稿：`--junitxml` 集合差（含 `P2P` 回归集）+ 地板效应分流**
   - 用 `pytest --junitxml` 取代 `-v` 正则解析，并对每道题在 `base_commit + test_patch` 上做 **2× 确定性校验**，同时追踪受触及测试文件中的稳定通过集 `P2P_base`；止损门禁明确区分 `PASS`、`NEGATIVE` 与 `INCONCLUSIVE_FLOOR`（地板占比 `>80%` 时不误判为“无效应”）。

---

## 二、Gate 0 离线零成本实证结果（全部 PASS，已落盘）

在零联网、零 LLM API 费用下已执行完三项前置可行性审计（[`gate0_offline_results.json`](../../outputs/stage4_ontogeny_audit/gate0_offline_results.json)）：

| Gate 0 子项 | 审计对象 | 实测关键指标 | 结论 |
|---|---|---|---|
| **Gate 0.1（主指标部分进展出现率）** | 已落盘 `70` 条 Build 2 v2 轨迹中全部 `40` 个非空未全解补丁（含 `15` 道 `\|F_base\| >= 2` 多失败题） | **`6 / 15`（`40.0%`）** 达成严格 `Partial EffectiveEdit`（失败项减少且 `new_fails = 0`，如 `astropy-cd26c6412: 18->4`、`sympy-30680: 4->1`、`sympy-c933d3a07: 6->4`、`sympy-c2056b30d/30886/31061: 2->1`）；另 `1/15` 发生新增失败（`sqlfluff-8529: 7->8, new_f=4`）被集合差精准拦截 | **PASS**：主指标在多失败题上具备高达 `40%` 的子任务分辨率，绝不退化为 0/1 二元通过率，且在多文件题上尤其敏感！ |
| **Gate 0.2（`--junitxml` 2× 确定性与 P2P 核验）** | `Dev-55` 多失败池（`11` 题）与 `Untouched-126` 多失败池（`36` 题，严格剔除 Triage-20 与 Pilot-50） | **`Dev-55`：`11/11` 确定性通过**（`0` flaky、`0` collect_err、`10/11` 含非空 `P2P`）；**`Untouched-126`：`36/36`（100%）确定性通过**（`0` flaky、`0` collect_err、**`36/36` 100% 含非空 `P2P`**） | **PASS**：两池完全零交集、零不稳定用例，所有候选均满足 `\|F_base\| >= 2` 且“无新增失败”非空可检！ |
| **Gate 0.3（离线信念追踪器回放）** | `70` 条真实 Build 2 v2 轨迹（截断 240 字符 `obs_preview` 下界估计） | 决策点触发覆盖率 **`66/70 (94.3%)`**（均值 `2.64` 决策点/次）；即使在截断预览下信念偏移覆盖率已达 **`40/70 (57.1%)`**（`E3=34, E5=30, E4=15, E2=8`）；动作推荐 **`CUR = 149 / DEP = 36`**（完整 stdout 下 `E1` 激活后偏移率与 `DEP` 占比将进一步提升） | **PASS**：彻底根除 Stage 2 v2 的 `7.5%` 低触发率顽疾！ |

---

## 三、完整算法规范（预注册冻结参数）

### 3.1 单题内贝叶斯定位信念与证据表

每道题独立初始化 $\ell_0 = 0.0$、嫌疑依赖文件表 $\mathcal{S} = \{\}$、已读外部生产文件集 $\mathcal{R}_{\text{dep}} = \varnothing$。插件每步**读取工具返回的完整 stdout/stderr 文本**（不读日志预览），按以下固定表更新 $\ell$（另在消融分析中对全体 $|\Delta\text{LLR}|$ 做 $\pm 50\%$ 敏感性核查，不作为主结论选择依据）：

| 编号 | 确定性过程证据事件（零合成探针、零 FDP） | $\Delta\text{LLR}$ | 附加状态更新 |
|---|---|---:|---|
| **E1** | `run_python` / `run_pytest` 抛出异常，异常栈**经过主目标文件**，且最内层工作区生产帧落在另一非测试生产文件 `F`（过滤 `<string>` / `site-packages` / 测试路径，防止脚本自身调错 API 污染） | **`+1.5`** | 若 `F ∉ R_dep`，将 `(F, +1.5)` 计入嫌疑集 $\mathcal{S}$ |
| **E2** | 同上异常栈的最内层工作区生产帧落在**主目标文件本身** | **`-0.7`** | — |
| **E3** | 主目标文件已有 `>= 1` 次成功编辑，紧接着的 `run_python` / `run_pytest` 仍以**相同异常类型**失败（或发生 `syntax_reverted` / `match_failed`） | **`+0.8`** | 标记局部修补受阻 |
| **E4** | `find_symbol_refs` 命中 `>= 2` 个非测试生产文件里的定义或兄弟实现（每题最多计一次） | **`+0.5`** | 将其他命中生产文件以权重 `0.5` 加入嫌疑集 $\mathcal{S}$ |
| **E5** | 主目标文件编辑后，此前失败的 `run_python` / `run_pytest` 转为 `EXIT_CODE=0` | **`-1.0`** | — |
| **E_consume** | **证据消耗**：`read_file` 成功读取嫌疑集 $\mathcal{S}$ 中的某个外部生产文件 `F`（每文件最多扣回一次） | **`-LLR(F)`** | `R_dep.add(F)`；从待查嫌疑集中移除 `F` |

信念值 $b_t = \sigma(\operatorname{clip}(\ell_t, -6, 6)) = \frac{1}{1 + e^{-\ell_t}}$，对外暴露的可解释权重为 $w_t = (w_{\text{cur}}, w_{\text{dep}}) = (1 - b_t, b_t)$。

### 3.2 决策点触发与三臂策略

**统一决策点触发器**（三臂共用，仅依赖观察事件，与权重无关；每次运行最多 **`3`** 个决策点，相邻决策点至少间隔 **`3`** 步）：
- **T1（信念显著偏移）**：`step >= 4` 且 $|\ell_t - \ell_{\text{last\_dec}}| \ge 0.5$；
- **T2（编辑后验证失败）**：主目标文件刚完成一次编辑后紧接的 `run_python` / `run_pytest` 返回非零退出；
- **T3（探索停滞）**：自开局或上次决策以来连续 `5` 步无成功编辑（`steps_since_edit >= 5` 且 `step >= 5`）。

**三臂行为定义**：
1. **`FREE`（无门控可部署基座）**：原版 Build 2 v2，不施加任何工具掩码或模式指令；信念追踪器仅被动记录日志（`max_steps = 18`，单题硬美元上限 `$0.025`，`max_wall_s = 240s`）。
2. **`FIXED`（不更新权重的固定初始权重对照）**：在每个触发决策点用公共随机数 $u = H(\text{task\_id}, \text{seed}, \text{decision\_idx}) \in [0,1)$ 按固定权重 $w_0 = (0.5, 0.5)$ 抽取 `CUR`（$u < 0.5$）或 `DEP`（$u \ge 0.5$），执行一个 `K = 5` 步有界微周期。
3. **`ADAPT`（单题内信念自适应）**：在每个触发决策点按确定性规则选动作：
   $$\text{action}_t = \begin{cases} \text{DEP}, & \text{if } b_t \ge 0.5 \land \bigl(\mathcal{S}_{\text{unread}} \neq \varnothing \lor \ell_t \ge 0.5\bigr) \\ \text{CUR}, & \text{otherwise} \end{cases}$$
   执行同一个 `K = 5` 步有界微周期；周期结束后恢复自由探索直至下一决策点或 `finish`。

### 3.3 有界宏动作工具掩码规范（`K = 5` 步微周期）

| 宏动作 | 允许工具子集 | 周期内硬约束 | 对称护栏与记账 |
|---|---|---|---|
| **`CUR`（聚焦当前文件修复）** | `read_file`（仅限主文件或邻近 base test）、`edit_file`（仅限主文件）、`run_python`、`run_pytest`、`get_diff`、`finish` | 禁用跨文件 `search_code` 与 `find_symbol_refs`；提示聚焦最小局部修补并验证 | 越权工具调用返回清晰拒绝消息并**消耗 1 步**（记录 `mask_violation_rate`）；与 `DEP` 共享完全相同的步数/美元上限、Guard v2 语法回滚与禁改测试文件守卫 |
| **`DEP`（跨文件依赖排查与协同修复）** | 全部 8 个工具开放，指令优先列出嫌疑集 $\mathcal{S}_{\text{unread}}$ 中最高分文件 | 本周期内在**读取至少 1 个非目标生产文件之前**禁止对主文件调用 `edit_file`；**允许直接编辑依赖文件**并在读完后编辑主/依赖文件；外部 `read_file` 单次限 `<= 100` 行防上下文爆炸 | 同上 |

---

## 四、冻结盲测题单与逐项验收器规格

### 4.1 永久冻结题单（`seed = 20261206`，已落盘 [`formal12_dev4_frozen_manifest.json`](../../outputs/stage4_ontogeny_audit/formal12_dev4_frozen_manifest.json)）

两套题单均经 Gate 0.2 **2× `--junitxml` 确定性检验通过（`0` flaky、`0` collect_err、`100%` 含非空 `P2P` 回归测试）**，且 **`Dev-4`、`Formal-12`、`Triage-20`、`Pilot-50` 四集两两严格零交集**：

- **开发调通集 `Dev-4`（严格不用于正式结论，源自 `Dev-55`）**：
  1. `astropy__astropy-20174`（`2` F2P / `1` P2P）
  2. `sqlfluff__sqlfluff-8944`（`9` F2P / `69` P2P）
  3. `sympy__sympy-23117`（`2` F2P / `3` P2P）
  4. `sympy__sympy-23413`（`2` F2P / `2` P2P）
- **正式盲测集 `Formal-12`（源自 `Untouched-126`，跨 3 仓：`1 astropy + 3 sqlfluff + 8 sympy`；难度均衡：`6` Non-Challenge + `2` `>r35` + `4` Multi-File）**：

| # | Task ID | Repo | Stratum | `\|F_base\|`（2× 确定） | `P2P` 用例数 |
|---:|---|:---:|:---:|---:|---:|
| 1 | `astropy__astropy-c28ab34da` | `astropy` | `MF` | `2` | `241` |
| 2 | `sqlfluff__sqlfluff-8753` | `sqlfluff` | `NC` | `9` | `2` |
| 3 | `sqlfluff__sqlfluff-8849` | `sqlfluff` | `R35` | `2` | `4` |
| 4 | `sqlfluff__sqlfluff-9005` | `sqlfluff` | `MF` | `3` | `3` |
| 5 | `sympy__sympy-30596` | `sympy` | `NC` | `3` | `2` |
| 6 | `sympy__sympy-30905` | `sympy` | `MF` | `2` | `1` |
| 7 | `sympy__sympy-30957` | `sympy` | `NC` | `3` | `4` |
| 8 | `sympy__sympy-30982` | `sympy` | `MF` | `3` | `1` |
| 9 | `sympy__sympy-c695279b8` | `sympy` | `NC` | `2` | `2` |
| 10 | `sympy__sympy-c96198e27` | `sympy` | `R35` | `2` | `5` |
| 11 | `sympy__sympy-ce95b4156` | `sympy` | `NC` | `2` | `36` |
| 12 | `sympy__sympy-cebff5004` | `sympy` | `NC` | `2` | `1` |

### 4.2 独立逐项验收器与指标公式

新增 `src/evaluation/itemized_acceptance.py`（零改动 `schema.py`），在隔离 worktree 内以 `pytest --junitxml` 执行隐藏 `test_patch`（含同文件 `P2P` 回归集）：
- **二元主指标 `EffectiveEdit`**（分叉前 `patch_before` -> 微周期后 `patch_after`）：
  $$E(a) = \mathbb{I}\!\Big[\text{applied} \land \text{compile\_ok} \land \neg\text{collect\_err} \land \bigl(|F_{\text{after}}| < |F_{\text{before}}|\bigr) \land \bigl(F_{\text{after}} \setminus F_{\text{before}} = \varnothing\bigr) \land \bigl(P^{\text{broken}}_{\text{after}} \subseteq P^{\text{broken}}_{\text{before}}\bigr)\Big]$$
- **连续次要指标 `ProgressDelta`**：
  $$P(a) = \frac{|F_{\text{before}}| - |F_{\text{after}}| - |F_{\text{after}} \setminus F_{\text{before}}| - |P^{\text{broken}}_{\text{after}} \setminus P^{\text{broken}}_{\text{before}}|}{|F_{\text{base}}|} \in [-1, 1]$$
- **分叉主估计量与统计检验**：
  - 在 `ADAPT` 运行的每个实际触发决策点，从冻结 `ResumeState` 分别跑 1 次 `CUR` 微周期和 1 次 `DEP` 微周期，得 $D_j = E(\text{rec}_j) - E(\text{nonrec}_j) \in \{-1, 0, +1\}$；
  - 题级聚合：$\bar{D}_i = \frac{1}{|J_i|} \sum_{j \in J_i} D_j$（`i = 1..12` 独立样本），主估计量 $\Delta Q_{\text{rec}} = \frac{1}{12}\sum_{i=1}^{12} \bar{D}_i$，同步报告等价策略增量 $\Delta_{\text{policy}} = \frac{1}{2}\Delta Q_{\text{rec}}$；
  - 精确推断：对 $\{\bar{D}_i\}_{i=1}^{12}$ 做全枚举 $2^{12} = 4096$ **符号翻转置换检验** + 题级配对 Bootstrap 95% CI + 快照复原保真检验（对比原 `ADAPT` 在分叉点后自带的 `rec` 微周期与快照重放的 `rec` 微周期）。
  - **随机性诚实声明**：DashScope API 当前不保证同 `seed` 逐字节复现；本协议严格保证**分叉起点（worktree diff SHA-256、对话历史、计数器、剩余预算）逐字节一致**，分叉后采样随机性纳入 $Q(a)$ 方差估计；`temperature = 0.2`，3 种子 `{101, 202, 303}` 控制 `FIXED` 的公共随机数与独立重复采样。

---

## 五、代码架构与 NSGA-II 零契约改动衔接方案

1. **会话与快照重构（修复此前计数器清零缺陷）**：
   - 将 [interactive_repair_agent.py](../../src/evaluation/interactive_repair_agent.py) 重构为可单步执行的 `RepairSession` + `ResumeState`（含 `messages`、`worktree_diff`、`diff_sha256`、`step_idx`、全量计数器 `edits_applied/files_read/files_edited/steps_since_edit`、`plugin_state`、`usd_spent`、`trigger_history`）；
   - 快照复原时新建 worktree -> `git apply` -> **重算 `git diff` SHA-256 强制断言与快照逐字节一致** -> 完整还原全部计数器与插件内部状态；
   - 保持现有 `run_interactive_repair(...)` 对外函数签名 100% 向后兼容。
2. **核心新模块（零改动 `src/interfaces/schema.py`）**：
   - `src/evaluation/ontogeny_plugin.py`：`IntraTaskOntogenyPlugin`（纯标准库实现异常栈路径归一化解析器、E1–E5/E_consume 信念引擎、T1–T3 决策器、工具掩码与公共随机数哈希 `H(task_id, seed, decision_idx)`）；
   - `src/evaluation/itemized_acceptance.py`：`evaluate_patch_itemized()`（`--junitxml` 解析、2× 确定性缓存、`F2P/P2P` 集合差）；
   - `tests/test_ontogeny_plugin.py`：离线单测全覆盖异常栈解析、跨文件/脚本错 API 过滤、证据消耗、越权拒绝、`ResumeState` 往返 SHA-256 一致性、集合差验收与 `schema.py` 哈希守卫。
3. **与外层 NSGA-II 的严格两阶段衔接（不改 `schema.py`）**：
   - **概念边界**：单题内自适应是 `AgentRole.REPAIR` 节点的**运行时能力**（内层），而非替换 `FeedbackMutator`；外层对应的是在 `src/evolution/operators.py` 新增可逆变异算子 `toggle_intra_task_adaptive`（扩展 `MutationType` 枚举，该文件非冻结契约）；
   - **配置编码**：唯一持有 `ToolPermission.WRITE_REPO` 的 `AgentRole.REPAIR` 节点设 `backend="build2_interactive"`，通过 `tools` 列表是否含 `"intra_task_adaptive"` 切换插件开关（`WorkflowConfig` 校验器与 `workflow_fingerprint()` 天然兼容，零改 `schema.py`）；
   - **评测适配层**：仅当 Gate 1–3 全部通过后，在 `MultiAgentDAGEvaluator` 增加 `backend == "build2_interactive"` 分发路径，把修复阶段委托给 `RepairSession` 并汇总标准 `EvaluationResult` 供 `EvolutionEngine` 在 `(resolved_rate, total_usd)` 双目标下搜索（外层预算约 `$12`，前置门禁不通过则绝不启动）。

---

## 六、分阶段执行门禁、预算与硬止损规则

| 门禁 | 实验规模 | 预计成本（DashScope） | 放行 / 止损判据（全部预注册冻结） |
|---|---|---:|---|
| **Gate 0（离线，已完成）** | `70` 补丁部分进展 + `47` 题 2× `--junitxml` + `70` 轨迹信念回放 | **`$0.00`** | **已 100% PASS**（`40.0%` 部分进展、`36/36` 确定性且含 P2P、`94.3%` 触发率） |
| **Gate 1（开发调通）** | `Dev-4` × `3` 臂（`FREE/FIXED/ADAPT`）× `1` 种子 + 分叉复原检验（`12` 全程 + `~18` 分叉） | `~$0.40` | **放行要求**：决策触发率 `>= 60%`、越权率 `< 20%`、快照往返 SHA-256 `100%` 一致、`ADAPT` 均价 `<= FREE × 1.15`、轨迹与美元账单可读 |
| **Gate 2（端到端三臂正式成对）** | `Formal-12` × `3` 种子 × `3` 臂 = **`108` 次运行**（同步从 `ADAPT` 采集全部触发分叉快照） | `~$2.20` | **安全非劣与成本门禁**：① `ADAPT` 平均进展分 `>= FREE - 5.0 pp`；② `ADAPT` 单题均价 `<= FREE × 1.15`（超 `+15%` 即触发**止损线 #3**）；③ 报告 `ADAPT - FIXED` 方向（不因二元全解地板效应误杀，交 Gate 3 终审） |
| **Gate 3（主指标：分叉双动作对照）** | `Formal-12` 全部触发决策点（约 `36–72` 个）× `2` 动作（`CUR` vs `DEP`）× `K=5` 步微周期 | `~$1.60` | **三态终审裁决**：<br>• **`PASS`**：`ΔQ_rec >= +6.0 pp`（等价原文 `Δ_policy >= +3.0 pp`）**且** `n_pos_tasks > n_neg_tasks` **且** `n_pos_tasks >= 3` -> 机制成立，可进入条件触发的 NSGA-II 阶段 5；<br>• **`INCONCLUSIVE_FLOOR`**：`E(rec) = E(nonrec) = 0` 的全零分叉占比 `> 80%` -> 诚实报告测力受地板限制，不宣称有效也不误判为负效应；<br>• **`NEGATIVE`（止损）**：其余情形 -> 立即砍掉自适应插件，仅保留「可观测轨迹 + 成本轴 + 诚实负结果」交付申报书与答辩！ |

> **总计内层全套验证预算（Gate 1–3）**：约 **`$4.20` USD**（纯 DashScope `deepseek-v4.1-flash`，`OPENAI_API_KEY` 独占），全程断点续传、零污染历史缓存。

---

## 七、与现有资产的关系（申报书口径同步）

- **Stage 1（NSGA-II 等预算 2D 前沿）**：已冻结完成（`HV = 0.4511`, BCa CI 严格 `> 0`），外层框架不动；
- **Stage 2（零先验 ReAct 检索 + Guard v2 护栏 + 跨题记忆负结果）**：均已归档，跨题记忆止损作为转向“单题内个体发育”的直接实证动机；
- **Stage 3（Confirm-196 `A3v3` 等价裁决 + 验证器双向失真 58%–76% FDP）**：直接支撑本协议“禁用高 FDP 合成探针、仅用确定性过程证据 + 独立 `--junitxml` 验收”；
- **Stage 4 前序（Build 2 v2 基座与 Pilot-50）**：Triage-20 破局已提升至 **`6/20 (+30.0 pp)`**（含多文件 `sympy-30590`），Pilot-50 达 **`28.0%` vs 静态 `1-draw 20.0%` / 等花费 `k=10 20.0%` / `Oracle@10 24.0%`**（Non-Challenge `+14.29 pp`、Challenge `+0.00 pp`），为本协议提供了现成的工业级交互基座与清晰的问题动机。
