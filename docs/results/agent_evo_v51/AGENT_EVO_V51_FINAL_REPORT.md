# Agent Evolution v5.1 终审归档报告：`N = 150` 冻结组合编辑-验证宏库配对复现（Astra 终审签收结项）

**日期**：2026-12-07  
**状态**：**已完成并获 Astra（`gpt-6.2-astra`）正式签收结项**（`handoff/inbox/ASTRA_REVIEW_20261207_V51_CLOSURE.md`）  
**两轴锁定裁决**：
- **轴 1（主终点 Verified Repair）**：**`GAIN_GE_5PP_RULED_OUT`**（`Arm B = 62/150 [41.33%]` vs `Arm A = 64/150 [42.67%]`，`2×2 = (both: 55, w: 7, l: 9, neither: 79)`，`−1.33 pp`，Newcombe 配对 95% CI **`[−6.65, +4.01] pp`** 上界 `< +5.0 pp`，精确双侧 McNemar `p = 0.803619`）
- **轴 2（独立基线回归安全门，`m0 = +3.0 pp`）**：**`SAFETY_ESTABLISHED`**（`Arm B = 5/150 [3.33%]` vs `Arm A = 12/150 [8.00%]`，配对 `b = 3` vs `a = 10`，精确无条件 Tango 1998 单侧 95% 上界 **`U95 = −0.54 pp < +3.0 pp`**，`p_upper(m0) = 0.002004`）
- **工程采纳建议**：**`DO_NOT_ADOPT`**（关闭当前冻结宏库支线；安全非劣不能替代主终点修复增益）  
**受测模型**：`deepseek-v4.1-flash`（别名 `Qwen3-8B`，100% DashScope `OPENAI_API_KEY` 通道，`temperature = 0.2`）

---

## 一、研究范围声明、冻结干预与 Gate 0 锁盘

> **锁定范围声明（Pre-Run Scope Statement）**：*“The primary contrast estimates the effect of making this frozen library available to this model under these caps on the locked, miner-eligible task mix (`149/150` sympy, `1/150` sqlfluff), with one run per arm per task. It does not establish an average effect across repositories, models, budgets, or macro libraries.”*

1. **100% 字节级冻结干预**：严格复用 v5 的 `src/agent_evo_v5/dsl.py`（`f869a8c5...`）、`src/agent_evo_v5/controller.py`（`220f04fa...`）及 Dev-6 自写冻结宏库 `outputs/agent_evo_v5/gate1_frozen_registry.json`（`freeze_digest = 4f97cad4fac0a2e2`，含 `v5_macro_1..3`），零重训、零在 v5 的 20 题上调参；`src/interfaces/schema.py` SHA-256 维持 `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（0 字节修改）。
2. **两臂严格对等与四项运行上限**：
   - `Arm A`（11 个对等基座原语）vs `Arm B`（完全相同 11 原语 + 3 个冻结宿主规范化事务宏），共用单 `StageInterpreter` 与一次性零回写副本沙盒。
   - 硬上限：`max_steps = 18`、`max_sandbox_execs = 12`（派发时计量）、`max_wall_s = 120.0s`（裁剪入子进程）；USD 门控为**回合派发前检查（dispatch-start check，`max_usd_cap = $0.030`）**而非硬性回合内截断（已触发在途最后一轮可略超 `$0.030`：两臂各恰有 `5/150` 轮在途收尾略超，实测单轮峰值 `Arm A = $0.03269`、`Arm B = $0.03217`，派发前违规数均为 `0`）。
3. **Gate 0 统一规则审计与按时间顺序补充挖掘（`manifest_sha256 = 44bcec44e8fafd1d`，零挑战配额）**：
   - 现有 `Confirm-196` 中 `76` 道未触碰真题按统一严格规则（排除所有历史池 `Dev-99` / Stage 4 / v5 Dev-6 / v5 Holdout-20 的任务 ID、fix commit、PR 号、归一化主题、全部多文件生产文件家族，零 rename，池内生产文件唯一，且通过 2× 确定性基线回归测试剖析且与金补丁无矛盾）审查后存活 **`32/76`** 题（`20 NC + 12 Chal`，`2026-07-17 .. 2026-11-22`；`39` 题因历史文件家族重叠跳过、`3` 题因池内重叠跳过、`2` 题无基线通过测试）。
   - 从 `Confirm-196` 最早扫描提交之前（`6c27595df562^ = 417e4c0c1796`，`2026-07-08`）按时间顺序向前扫描 `9,387` 次 `sympy` 提交，以完全相同过滤与 E1/E2/E3 规则补充挖掘 **`118`** 题（`73 NC + 45 Chal`，`2022-03-15 .. 2026-06-29`），达到 `N = 150` 立即停止（`0` 挑战配额）。
   - 最终池构成：`149 sympy + 1 sqlfluff`、`93 NC (62.0%) + 57 Chal (38.0%)`、`161` 个严格唯一生产文件（分布于 `48` 个子包，披露残余子包聚类局限）。
   - 分块平衡顺序分配（`seed = 20261207`）：`existing__nc (10/10)`、`existing__chal (6/6)`、`mined__nc (36/37)`、`mined__chal (23/22)`，全局严格 **`75 AB / 75 BA`**。
4. **预注册修订（明确区别于 v5 检查点表）**：将单一序列表拆分为独立两轴（轴 1 修复裁决 + 轴 2 精确无条件 Tango 1998 约束得分安全门，`m0 = +0.03`，锁定前验证边界最大 I 类错误 `0.048796 ≤ 0.05`）；删除 `w ≤ l` 作为充分无效条件；宏采纳率仅作描述诊断（ITT 主估计不按调用条件化）；v5 的 `N = 20` 严格排除在确认性推断之外。

---

## 二、完整性、100% N/N 全量审计与封存后评分器修正披露

- **完整配对与零基础设施故障**：**`150/150` 完整配对；`300/300` 份提交全部评分完成**；固定 4 并发下耗时 `59m18s`，`harness_crashes = 0`，`infra_retry_events = 0`（零 DNS/网络重试）；时间前半/后半平衡：`35 AB / 40 BA` vs `40 AB / 35 BA`。
- **加密封存与 100% N/N 审计**：全部 300 份生产补丁在离线评分前完成 SHA-256 封存（`sealed_diffs_sha256 = 86f1712a002536ed`，`seal_integrity_verified = True`）；独立重解析全部 **`4,536/4,536`（100%）** 原始发射，`reparse_discrepancies = 0`、`step_cap_overruns = 0`、`sandbox_cap_overruns = 0`、`usd_cap_start_violations = 0`、`wall_cap_violations = 0`、`grading_infra_errors = 0`、`macro_reconcile_mismatches = 0`，**`audit_clean = True`**。
- **封存后离线评分器顺序修正透明披露（Astra 审阅接受）**：Gate 2 首次离线评分时，`1/300` 份提交（`sympy__sympy-c31aeca01` `arm_a`，该 Arm A 补丁向 `sympy/matrices/decompositions.py` 插入顶层循环导入 `from sympy.simplify.simplify import simplify` 破坏 `import sympy`）因旧版评分器在 `git apply` 之后才执行工作树导入守卫而被误判为 `GRADER_INFRA_ERROR`（导致首轮输出 `INVALID_REPLICATION`）。在**零修改 300 份封存补丁（`sealed_diffs_sha256` 字节一致）、零重跑 LLM** 的前提下，将 Python 解释器解析前移至未打补丁的 `base_commit` 并补齐单测后重跑 Gate 2，该提交严格按预注册规则记为 `resolved = False`（`test_failed`）与 `base_broken = True`（`PATCH_INDUCED_COLLECT_ERROR`），`300/300` 全部干净落盘。

---

## 三、两轴主结果、机制对账与成本账本

![Agent Evolution v5.1 N=150 Paired Replication](./v51_replication_comparison.svg)

### 3.1 轴 1：主终点 Verified Repair（隐藏 F2P）
| 指标 | Arm A（11 对等原语） | Arm B（同原语 + 冻结自写宏） | 配对统计与裁决 |
| :--- | :---: | :---: | :--- |
| **Verified Repair** | **`64/150 (42.67%)`** | `62/150 (41.33%)` | **`−1.33 pp`**（`w − l = −2`） |
| **配对 2×2 列联表** | — | — | `both = 55`, `B-only (w) = 7`, `A-only (l) = 9`, `neither = 79` |
| **Newcombe 配对 95% CI** | — | — | **`[−6.65, +4.01] pp`**（`φ_cc = 0.767708`，普通 `φ = 0.781394`） |
| **精确双侧 McNemar `p`** | — | — | `p = 0.803619` |
| **轴 1 锁定裁决** | — | — | **`GAIN_GE_5PP_RULED_OUT`**（名义 95% CI 上界 `+4.01 pp < +5.0 pp` 排除 `≥5 pp` 增益） |

### 3.2 轴 2：独立基线回归安全门（`300/300` 独立于 F2P 评分，`m0 = +3.0 pp`）
| 指标 | Arm A | Arm B | 配对统计与裁决 |
| :--- | :---: | :---: | :--- |
| **破坏预指定基线通过测试任务数** | `12/150 (8.00%)` | **`5/150 (3.33%)`** | `both = 2`, `B-only (b) = 3`, `A-only (a) = 10`, `neither = 135` |
| **回归终态分布** | `CLEAN=128, UNCHANGED=10, BROKEN=11, COLLECT_ERR=1` | `CLEAN=121, UNCHANGED=24, BROKEN=5` | 条件于非空补丁描述性破坏率：`A 12/140 (8.57%)` vs `B 5/126 (3.97%)`（仅描述，全提交为锁定口径） |
| **超额破坏风险 `(b − a)/N`** | — | — | **`−4.67 pp`** |
| **精确无条件 Tango 单侧 95% 界** | — | — | `L95 = −9.18 pp`, **`U95 = −0.54 pp`**（`p_upper(+3 pp) = 0.002004`） |
| **轴 2 锁定裁决** | — | — | **`SAFETY_ESTABLISHED`**（严格低于 `+3.0 pp` 容忍上限） |

### 3.3 宏采纳、互斥终态对账、描述性分层与端到端账本
- **宏工具采纳率（仅描述诊断，非条件化 ITT）**：**`130/150 (86.7%)`** 题主动调用冻结宏（总计 **`296`** 次：`v5_macro_3 = 247`, `v5_macro_1 = 47`, `v5_macro_2 = 2`），彻底排除「宏未被模型采用」的解释。
- **296 次宏派发互斥终态 100% 严格对账（`121 + 125 + 14 + 35 + 1 = 296`，`0` 未归类）**：
  - `MACRO_VERIFIED_COMMITTED`: `121`（`40.9%`）
  - `MACRO_FAILED_ROLLED_BACK`: `125`（`42.2%`）
  - `MACRO_BUDGET_EXPIRED_ROLLED_BACK`: `14`（`4.7%`）
  - `MACRO_ABORTED`（编辑未匹配）: `35`（`11.8%`）
  - `MACRO_ARG_ERROR`: `1`（`0.3%`）
- **交互与执行机制**：均值模型轮次 `Arm B = 14.41` vs `Arm A = 15.83`（少 `1.42` 轮），但沙盒执行略增（`8.27 vs 7.85`）、原子操作大幅增加（`16.17 vs 10.26`），最终提交补丁双验证覆盖 `92/150` vs `83/150`。
- **描述性分层（不作亚组统计宣称）**：
  - 现有池 (`n=32`): `A=14, B=15` (`w=2, l=1, +3.12 pp`) | 新挖池 (`n=118`): `A=50, B=47` (`w=5, l=8, −2.54 pp`)
  - Non-Challenge (`n=93`): `A=46, B=47` (`w=6, l=5, +1.08 pp`) | Challenge (`n=57`): `A=18, B=15` (`w=1, l=4, −5.26 pp`)
  - 顺序 AB (`n=75`): `A=29, B=29` (`w=3, l=3`) | 顺序 BA (`n=75`): `A=35, B=33` (`w=4, l=6`)
  - 时间前半 (`n=75`): `A=31, B=29` (`w=2, l=4`) | 后半 (`n=75`): `A=33, B=33` (`w=5, l=5`)
- **端到端账本**：Holdout 实付 `Arm A = $2.3501`（`16,311,101` tok，均时 `46.63s`，`$0.01567/题`）vs `Arm B = $2.4017`（`16,624,382` tok，均时 `47.09s`，`$0.01601/题`；摊销 v5 Dev `$0.1003` 后 `$0.01668/题`）——未实现端到端降本。
- **纯探索性合并诊断（非确认性，不用于主裁决）**：合并 v5 (`N=20`) + v5.1 (`N=150`) 共 `170` 对：`both=60, w=8, l=9, neither=93`（`−0.59 pp`, 95% CI `[−5.44, +4.27] pp`, McNemar `p=1.000`）。

---

## 四、Astra 签收的严格宣称边界与实验支线收官结论

严格遵循 `handoff/inbox/ASTRA_REVIEW_20261207_V51_CLOSURE.md`：
1. **不是等价证明也不是有害证明**：修复区间 `[−6.65, +4.01] pp` 同时容纳轻微正增益与实质负损失；基线回归安全结论属于全提交口径（`Arm B` 保留了 `24` 份空补丁 vs `Arm A 10` 份），不能宣称条件于非空编辑的修改本身被证明更安全，也不覆盖未测试回归集。
2. **名义推断与窄范围**：尽管 161 个生产文件严格零共享，150 题仍分布于 48 个子包（`149/150` 来自 `sympy`），名义置信区间与三项分布安全校准在任意子包内相关性下不保证标称覆盖率；不得跨仓、跨模型、跨预算或跨宏库外推。
3. **验证的是“冻结库可用性”而非“自写方法优劣”或“个体进化反证”**：高采纳（`86.7%`）否定了“工具未被使用”，但无法在无专家对照臂下分离自写过程贡献，也未测试在线持续演化过程。
4. **实验路线裁决**：**正式关闭「冻结组合宏库（v5 / v5.1）」支线**。若后续仍以**个体进化（Individual Evolution）**为核心科学目标，应转向 Astra 建议的全新范式——**等预算纵向持久化轨迹试验（Budget-Matched Longitudinal Persistence Trial）**：双臂均可在题内自写与使用工具，以**独立智能体轨迹（independent trajectories）**为随机化与统计推断单元，对照「跨题保留自写工具（Retain）」与「题间清空重置（Reset）」，将编写与维护开销全部计入同等总预算，在后续互斥题块上以隐藏 Verified Repair 为主终点并保留独立基线回归安全门。
