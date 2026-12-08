# Agent Evolution v5 终审归档报告：真实沙盒修 Bug 组合编辑-验证工具自写配对检查点

**日期**：2026-12-06  
**状态**：**已完成并获 Astra（`gpt-6.2-astra`）方法学可行性签收**（`handoff/inbox/ASTRA_REVIEW_20261206_V5_CLOSURE.md`）  
**预注册运行裁决**：**`INCONCLUSIVE_CHECKPOINT`**（方法学完全有效、宏工具采纳率 `12/20 = 60.0%`、基线回归护栏通过 `0 vs 2`、真实修 Bug 净增益 `+1` 未达 `w−l ≥ 2` 扩增门槛，不宣称疗效显著优于或等价于原语基线）  
**受测模型**：`deepseek-v4.1-flash`（别名 `Qwen3-8B`，100% DashScope 通道，`temperature = 0.2`）

---

## 一、实验定位与 Astra 审前条件全量落地

紧承 v4 结项裁决，v5 将评测舞台由结构化代码查询整体迁移至 **真实历史开源仓沙盒修 Bug（`Confirm-196` 中完全未触碰的 `102` 题池）**，以 **隐藏 Bug 专属 F2P + 基线 P2P 回归测试（Verified Repair）** 作为唯一主终点。实验在启动 Gate 1 前逐条落地了 Astra 设计审阅（`handoff/inbox/ASTRA_REVIEW_20261206_V5_DESIGN.md`）的全部强制前置条件：

1. **单共享解释器与 1:1 原语绝对对等**：`Arm A`（11 个对等原语：`search_code / find_symbol_refs / read_file / edit_file / run_python / run_pytest / get_diff / save_checkpoint / restore_checkpoint / ast_check / finish`）与 `Arm B`（完全相同的 11 个原语 + 至多 3 个宿主规范化 Dev 自写组合宏）共用同一个 `StageInterpreter`（`src/agent_evo_v5/dsl.py`）。其中 `save_checkpoint / restore_checkpoint` 位于宿主机内存并**精确保留调用前已有的合法修改**（而非粗暴 `git checkout HEAD`）；`ast_check` 为纯静态 `ast.parse`（零 `import` 执行）。
2. **DSL 下层强隔离（一次性副本零回写）**：两臂每一次 `run_python / run_repro_probe` 与 `run_pytest / run_focused_pytest` 均在临时 `shutil.copytree` 副本（剔除 `.git`、剥离全部凭证环境变量、退出即销毁）内执行，禁止向工作树写回、禁止接触隐藏测试/金补丁/宿主计数器。
3. **派发时计量与事务中途预算回滚**：两臂共享完全一致的端到端硬帽（`max_steps = 18`、`max_sandbox_execs = 12` 含失败/超时在派发瞬间扣减、`max_wall_s = 120.0s` 截断进每个子进程超时、`max_usd_cap = $0.030` 实付账单）；若事务中途预算耗尽且宏声明了 `rollback_on_fail`，自动原子回滚至调用前状态（`MACRO_BUDGET_EXPIRED_ROLLED_BACK`）。
4. **严格宿主规范化与防泄漏分层切分**：
   - 宏名称（`v5_macro_1..3`）、描述、参数 schema 与诊断信息**完全由宿主机依据通过验证的 `stages` 确定性生成**，作者自由文本一律丢弃。
   - **Gate 0 离线资格测试套件**：`7/7` 通过（**冻结资格套件零观测验证误差**；覆盖已修改工作树回滚、越权写文件零回写、预算到期回滚、作者自由文本剥离）。
   - **零重叠比例分层切分**（`manifest_sha256 = 9495074ce16e89e7...`）：从 `102` 道此前 Stage 4 零 LLM 运行的 `Confirm-196` 真实题（`61` Non-Challenge + `41` Challenge）中划出 `Dev = 6`（覆盖全部 3 仓与两难度层）和 `Holdout = 20`（严格比例 **`12` Non-Challenge + `8` Challenge**，受限 Hamilton 舍入、平衡随机顺序 `10 AB / 10 BA`，Dev 与 Holdout 在 `task_id`、`fix_commit` 及 `(repo, target_relpath)` 文件家族层面均 `0` 重叠）。

---

## 二、Gate 1 Dev 组合工具自写与冻结结果

在 `6` 题真实 Dev 任务（仅提供二值沙盒通过/失败反馈，零隐藏测试源码与金补丁暴露）中，Agent 独立修复 `3/6 (50.0%)`，并基于真实修 Bug 摩擦提交 `3/6` 次、**`3/3` 全量通过 Tier 1 静态检查 + Tier 2 独立迷你仓五项事务契约测试（`c1`–`c5` 全绿）**，冻结为不可变宏库（`freeze_digest = 4f97cad4fac0a2e2...`，Dev 求解 + 反思总计 `696,545` tokens、实付 **`$0.1003`**）：

| 规范工具名 | 指纹 | 验证通过的声明式阶段流水线 | 产出 Dev 任务 | Holdout 调用次数 |
| :--- | :--- | :--- | :--- | :---: |
| **`v5_macro_1`** | `d7f2f53896416542` | `snapshot_worktree -> apply_edit -> ast_check_edited_files -> run_repro_probe -> rollback_on_fail` | `astropy-c987d44ff` | `4` |
| **`v5_macro_2`** | `3c38e5a7c272e221` | `snapshot_worktree -> apply_edit -> ast_check_edited_files -> run_focused_pytest -> rollback_on_fail` | `sqlfluff-8464` | `1` |
| **`v5_macro_3`** | `63886c14bd0706b6` | `snapshot_worktree -> apply_edit -> ast_check_edited_files -> run_repro_probe -> run_focused_pytest -> rollback_on_fail` | `sqlfluff-6430` | `14` |

---

## 三、Gate 2 盲测配对检查点核心结果（`N = 20` 真实题，`40` 轮隔离运行）

全部 `40` 份 Holdout 生产补丁在离线隐藏评分前先做加密封存（`sealed_diffs_sha256 = d3e55a294bd72680...`，`seal_integrity_verified = True`），随后在全新基准 worktree 上运行隐藏 F2P + P2P 沙盒评分与 `100% N/N` 原始发射独立重解析审计。

![Agent Evolution v5 Paired Checkpoint](./v5_compositional_repair_checkpoint.svg)

### 3.1 有效性、审计与封存前基础设施重试透明披露
- **100% N/N 独立原始发射审计**：**`643/643`（100%）** 覆盖，`0` 解码/派发差异、`0` 步数超帽、`0` 沙盒执行超帽、`0` 框架崩溃、`audit_clean = True`。
- **封存前 DNS 故障重试披露**：首轮 10 并发运行中，有 `12/40` 轮在**尚未封存、尚未解盲评分（`0` 轮已评分）**前因宿主机 WSL2 瞬时 DNS 解析错误（`URLError: [Errno -3] Temporary failure in name resolution`）中断（累计失败尝试残余 `86` 步，单独披露不混入 40 轮完成账本）；该 12 轮按未评分断点续跑规则降为 4 并发重跑后全部干净完成（`40/40` 零崩溃）并统一封存。Astra 审阅确认该基础设施重试不破坏对照有效性。

### 3.2 主终点（Verified Repair）与统计检验
| 指标 | Arm A（等对等原语） | Arm B（原语 + 冻结自写宏） | 差异 / 统计量 |
| :--- | :---: | :---: | :--- |
| **Verified Repair（隐藏 F2P+P2P）** | `5/20 (25.0%)` | **`6/20 (30.0%)`** | **`+5.00 pp`**（`w − l = +1`） |
| **配对 2×2 列联表** | — | — | `both = 5`, `B-only (w) = 1`, `A-only (l) = 0`, `neither = 14` |
| **Newcombe 配对 Wilson 95% CI** | — | — | **`[−9.36, +19.59] pp`**（连续校正相关 `φ_cc = 0.7559`；普通四格 `φ = 0.8819`） |
| **精确双侧 McNemar `p`** | — | — | `p = 1.0000`（单对分歧） |
| **基线测试新增回归护栏（唯一破坏题数）** | `A-only = 2` 题 | **`B-only = 0` 题** | **护栏 PASS**（Arm B 0 例独有破坏） |
| **预注册运行裁决** | — | — | **`INCONCLUSIVE_CHECKPOINT`** |

- **分层观测（仅作描述，不宣称亚组效应）**：Non-Challenge（`n=12`）`A=4, B=4`（`w=0, l=0`，B 采纳 `8/12`）；Challenge（`n=8`）`A=1, B=2`（`w=1, l=0`，B 采纳 `4/8`，独胜题为 `sympy__sympy-ce23b86c9`）；顺序 AB（`n=10`）`A=3, B=3`，顺序 BA（`n=10`）`A=2, B=3`。

### 3.3 宏采纳、互斥终态对账与效率成本账本
- **宏工具真实采纳率**：**`12/20 (60.0%)`** 的真实未见 Bug 任务主动调用了 Dev 自写组合宏（历史对照背景：前期只读 AST 查找工具在 8 原语下采纳率仅 `1/18 = 5.6%`）。
- **全部 `19` 次宏派发的互斥终态严格对账（`6 + 10 + 2 + 1 = 19`）**：
  1. `MACRO_VERIFIED_COMMITTED`：**`6`** 次（`31.6%`）— 编辑并通过 AST + 沙盒验证后提交；
  2. `MACRO_FAILED_ROLLED_BACK`：**`10`** 次（`52.6%`）— 沙盒验证失败，原子回滚至调用前状态；
  3. `MACRO_BUDGET_EXPIRED_ROLLED_BACK`：**`2`** 次（`10.5%`）— 事务中途触达沙盒执行帽，按预设策略原子回滚；
  4. `MACRO_ABORTED`（`apply_edit` 匹配失败，未进入验证）：**`1`** 次（`5.3%`）。
- **回合压缩与最终 Diff 验证机制**：
  - 均值模型交互步数：**`Arm B = 15.30`** vs `Arm A = 16.85`（**减少 `1.55` 轮**），但完成的原子操作数更多（**`13.80` vs `11.20`**），沙盒执行次数略低（`9.05` vs `9.40`，均低于上限 `12`）。
  - 最终提交生产 diff 验证覆盖：有效复现 `A = 9/20, B = 8/20`；非空聚焦 pytest `A = 2/20, B = 3/20`；双项全过 `A = 2/20, B = 3/20`（混合结果，不足以宣称已证明验证机制收益）。
- **端到端计费与摊销账本**：
  - 仅 Holdout 实付：`Arm A = $0.3167`（`2,191,775` tok，均时 `49.12s`）vs `Arm B = $0.3164`（`2,192,727` tok，均时 `47.68s`）— 单题几乎齐平（`$0.01583` vs `$0.01582`）。
  - 计入 Dev 自写成本（`$0.1003`）摊销后：`N=20` 时 Arm B 为 `$0.02084/题`，`N=100` 时降至 `$0.01682/题`（**未证实计入自写成本后的端到端省费**）。

---

## 四、Astra 签收声明边界与下一阶段建议

严格遵循 `handoff/inbox/ASTRA_REVIEW_20261206_V5_CLOSURE.md` 边界：
- **已支持结论**：在共享单解释器、对等原语、一次性副本强隔离与同预算硬帽下，仅经 6 题真实 Dev 自写并冻结的组合编辑-验证宏库在 20 题互斥真实 Bug 上具备工程可行性，获得 `12/20 (60.0%)` 真实采纳，平均以更少模型轮次执行更多原子操作（`15.30` 步 / `13.80` 操作 vs `16.85` 步 / `11.20` 操作），`B-only` 基线回归为 `0`，Verified Repair 点估计为 `6/20 vs 5/20`（`+5.0 pp`, 95% CI `[−9.36, +19.59] pp`）。
- **明确不支持的过度宣称**：单对分歧（`w=1, l=0`）不能证明疗效优势、非劣、等价或零回归风险；不能证明宏调用因果带来该次独胜；不能区分「Dev 自写宏」与「人工预设固定宏库」的价值（需三臂对照）；不构成计入自写成本后的端到端省费证明。
- **后续最高价值动作（留待下一实验时段）**：**冻结同一套宏库、单解释器、端点、预算帽与裁决表**，在**全新未触碰、更大规模的真实 Bug 池（如剩余 `76` 题中按功效计算的独立盲测集）**上做一次充分功效的预注册配对复现（不针对这 20 题调参），并在扩增时引入固定手写宏库对照臂以分离「学习组合」与「固定组合」的贡献。
