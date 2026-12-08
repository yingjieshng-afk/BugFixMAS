# Agent Evolution v9 Gate 1 先导实验正式结项报告（C2 Mode S，Astra 签收 `VALID_NO_GO` / 方案 `A` 收官）

> **Astra 终审正式裁决（2026-12-08）**：
> **`VALID_NO_GO`（`QUALIFICATION_STOP`），双盲测集（`v8 Blind-16` 与 `v9 Fresh Blind-16`）分别整块加密托管，采纳方案 `A`：在当前 `deepseek-v4.1-flash` 与单题预算体制下正式关闭本轮 Agent 进化先导系列，新增实验预算 `$0`，不启封任何盲测集。**
>
> **可发表的核心结论（Astra 签收原文口径）**：
> *“在 `20` 道配对 Spec-v2 `sympy` 资格考真题上，`EVOLVED_C2` 取得 `10/20` 纯净修复，对比 `RESET` 的 `7/20`（`5` 胜 `2` 负），单轮费用比 `1.0407×`；合成诊断工具通过了全部预注册准入检验，并在 `6` 道题上达成有效仓库落地采纳；因出现 `2` 例候选臂独有基线破坏（`evolved_only_base_broken = 2 > 0`），按预注册规则触发 `QUALIFICATION_STOP`；未执行任何盲测评测。”*
>
> **最强收官定性（Astra 界定）**：
> *“工具合成通过了工程自检；调用具有选择性且仅集中在极早期步数；完整干预未通过入库资格；未证实由诊断信息中介带来的修复增益。”*

---

## 一、核心审计与预注册门禁结果（`v9-P1-FROZEN`, Mode S）

1. **100% 完整性、零误差审计与独立费用账本**：
   - **Gate 0 选池（Spec Audit v2 + 第一父 PR 合并提交）**：扫描 `2,490` 个 `sympy` PR 合并提交（拦截 `241` 个含子提交历史重叠的 PR），对 `539` 个候选执行严格盲态 Spec Audit v2，拒收 **`438 / 539 (81.26%)`**（`missing_observable_behavior_description = 202`、`insufficient_specification_detail = 185`、`spec_v2_missing_concrete_anchor = 19`、`subject_contains_path_or_test = 15`、`subject_leaks_solution = 10`、`vague_commit_subject = 7`），锁定 `44` 道全新真题（`22 chal / 22 nc`，`43` 唯一生产文件，`28` 子包），按 `8 Train / 20 Qualification / 16 Fresh Blind` 实现三池生产文件 `100%` 互斥（含全部 `extra_relpaths`），盲排全部历史池及 `v8 Blind-16` 托管块。
   - **冻结前工程透明记录**：在 Gate 0 清单锁档及任何真机运行之前，为 `STATIC_C2` 补充 `<= 4.5 MB` 扫描预算软截断防护（并在合成系统提示中对称告知相同上限），修复机制遥测对 `run_pytest` `file.py::test_fn` 节点 ID 的匹配，以及将畸形空 DSML 拒收对称扩展至 `diag_*` 调用；冻结前全仓 `238 / 238` 单元测试全绿。
   - **全量 N/N 独立审计**：Stage 1 Train `8/8`（`136/136` 发射）+ Stage 2 Qualification `60/60`（`1,024/1,024` 发射）= **`68` 场真机运行 + `1` 次离线工具合成周期（`2` 次尝试）**，实现 **`0` 解析差异、`0` 机制回放差异、`0` 步数/沙箱/诊断/USD/时长超帽、`0` 隔离或哈希违例、`0` 崩溃、`0` 评分基础设施误差、`0` 重试**。
   - **分离费用账本（[`v9_pilot_final_summary.json`](./v9_pilot_final_summary.json)）**：
     - Train 情景费：`$0.097416`
     - 离线合成费（单独列账）：`$0.002660`
     - Qualification 三臂情景费：`$0.756326`（`RESET $0.249707`、`EVOLVED_C2 $0.259876`、`STATIC_C2 $0.246743`）
     - Fresh Blind 费用：`$0.000000`（`blind_opened = false`）
     - 全程总账单：**`$0.856402`**

2. **Stage 2 资格考三臂配对结果（`N = 20`，[`v9_pilot_qual_summary.json`](./v9_pilot_qual_summary.json)）**：

| 指标（`N = 20` 配对 Spec-v2 资格考） | `RESET` | `EVOLVED_C2` | `STATIC_C2`（仅能力参照） | 锁定资格门禁（仅判 `EVOLVED vs RESET`） |
| :--- | :---: | :---: | :---: | :--- |
| 全量审计（`1,024/1,024` 发射零误差） | `True` | `True` | `True` | **PASS** |
| **纯净修复（`clean_resolved`）** | `7 / 20 (35.0%)` | **`10 / 20 (50.0%)`** | `6 / 20 (30.0%)` | — |
| 原始修复（含基线破坏） | `9 / 20 (45.0%)` | `10 / 20 (50.0%)` | `6 / 20 (30.0%)` | — |
| 基线破坏（`base_broken`） | `2 / 20`（均为 `RES+BRK`） | `2 / 20`（均为 `ED+BRK`） | `2 / 20`（均为 `ED+BRK`） | — |
| 零编辑运行（`zero_edit`） | `9 / 20` | `4 / 20` | `6 / 20` | — |
| 已编辑未纯净修复（`edited_not_clean`） | `4 / 20` | `6 / 20` | `8 / 20` | — |
| 目标文件读中（`read_gold`） / 改中（`edit_gold`） | `20/20` / `11/20` | `20/20` / `16/20` | `20/20` / `14/20` | — |
| 诊断调用次数 / 有效仓库落地采纳题数 | `0 / 0` | `9` 次 / **`6` 题** | **`0 / 0` 题** | **PASS**（`6 >= 6`） |
| `diag_loc_preceded_edit` / `diag_test_preceded_pytest` | `0 / 0` | `3 / 0` 题 | `0 / 0` 题 | — |
| 情景费用（比值 vs `RESET`） | `$0.2497` (`1.000×`) | `$0.2599` (`1.0407×`) | `$0.2467` (`0.9881×`) | **PASS**（`1.0407 <= 1.15`） |
| 配对 `W / L / W − L` vs `RESET`（`both, neither`） | — | **`5 / 2 / +3`** (`5, 8`) | `2 / 3 / −1` (`4, 11`) | **PASS**（`+3 >= 2`） |
| 配对 `cand_only_base_broken` / `net_base_broken` | — | **`2` / `0`** | `1` / `0` | **FAIL**（触发 `2 > 0` 题级安全否决） |

- **描述性 `EVOLVED_C2 vs STATIC_C2`**：`10/20` vs `6/20`（`both = 6, W = 4, L = 0, W − L = +4`；`cand_only_brk = 1, base_only_brk = 1, both_brk = 1`）。
- **配对 `3 × 3` 状态转移矩阵（`base -> cand`）**：
  - `RESET -> EVOLVED_C2`：`zero_edit (9) -> {zero: 3, ed_not_clean: 4, clean: 2}`；`ed_not_clean (4) -> {zero: 0, ed_not_clean: 1, clean: 3}`；`clean (7) -> {zero: 1, ed_not_clean: 1, clean: 5}`。
  - `RESET -> STATIC_C2`：`zero_edit (9) -> {zero: 5, ed_not_clean: 3, clean: 1}`；`ed_not_clean (4) -> {zero: 1, ed_not_clean: 2, clean: 1}`；`clean (7) -> {zero: 0, ed_not_clean: 3, clean: 4}`。
- **对称单层嵌套解包审计**：`RESET = 0`、`EVOLVED_C2 = 0`、`STATIC_C2 = 16`（全部集中在单题 `sympy__sympy-28544`，并经对称解包实现纯净修复）。

---

## 二、Stage 1 训练与离线工具合成记录（[`v9_pilot_frozen_tools.json`](./v9_pilot_frozen_tools.json)）

- **Stage 1 Train（`N = 8`, `RESET`）**：纯净修复 `1/8`，`zero_edit = 5/8`（全部 `5` 题均已读到目标文件），`edited_not_clean = 2/8`，`base_broken = 0/8`，费用 `$0.0974`，`136/136` 发射审计全绿（对称拦截 `4` 次畸形 DSML）。
- **离线付费合成（严格零自由文本结构化遥测，仅 `1` 次初始 + 最多 `1` 次有界修复）**：
  - **Attempt 1（`$0.001124`）**：一次性产出 `3` 个 AST 只读诊断工具（`diag_symbol_map`、`diag_test_usage`、`diag_file_outline`）。`diag_file_outline` 首次即通过全部安全校验与 Fixture A/B `+15` 行移位+重命名扰动自测（`3 -> 18`）；另两工具仅因目录跳过列表含字面量 `'.git'` 被反逃逸策略 `git_dir_access` 拦截。
  - **Attempt 2（唯一有界修复，`$0.001536`）**：模型移除多余 `'.git'` 字面量后，**`3 / 3` 工具全部通过** AST 安全门禁、反硬编码/反泄密校验、确定性复跑、负样本检验与 Fixture A/B 移位扰动自测（`16 -> 31`、`7 -> 22`、`3 -> 18`），以总合成费 `$0.002660` 冻结为 `EVOLVED_C2`（`ADMITTED_FOR_QUAL`）。

---

## 三、深度机理取证与三大严格方法学边界（Astra 终审校准）

> **为什么不得将表观 `W − L = +3` 误读为「静态诊断工具已证实有效」？**

1. **边界一 — 对比属于「臂级配置对比」，而非「获得诊断信息 vs 未获得诊断信息」的因果效应**：
   - 在 `EVOLVED_C2` 独胜 `RESET` 的 **`5` 道题中，有 `3` 道（`23296`, `23663`, `24355`）全程从未调用过任何 `diag_*` 工具（`diag = 0`）**；
   - 全部 `9` 次 `diag_symbol_map` 调用均发生在第 `1–2` 步（第 `2` 步之后调用率为 `0`）：其中 `3/9` 因默认 `path_glob = '*.py'` 撞上 `350` 文件字母序上限返回 `0` 条结果，`3/9` 仅返回非目标文件符号引用（`27287` 在未命中目标文件的情况下获胜），仅 `3/9` 返回了目标文件（`24338` 未修好、`26713` 编辑且破基线、**仅 `28417` 构成 `1` 例目标文件命中且后续编辑的净胜**）；
   - 同时，两例触发安全否决的 `evolved_only_base_broken`（`26360`, `26713`，均在 step 20 触顶且 `run_pytest = 0`）均落在该 `9` 题调用子集内。由于“是否调用工具”属于干预后行为（post-treatment），按调用者分层既不能估计工具的因果收益，也不能单独作为因果增害证明；`28417` 的序列仅与收益相容，不构成证实。
2. **边界二 — `STATIC_C2` 零调用却出现 `5` 题翻转，揭示「无调用分歧」，但不构成噪声基准标定**：
   - `STATIC_C2` 在全部 `20` 题上调用诊断工具 **`0 / 20` 次**（且第 1 步工具选择与 `RESET` `20/20` 完全一致），却仍在 `5/20` 题上与 `RESET` 结局不同（`W = 2, L = 3`）；
   - 同时在双工具臂合计 `40` 场运行中，**`diag_file_outline` 自发调用 `0 / 40`、`diag_test_usage / diag_find_test_examples` 自发调用 `0 / 40`**；
   - 按 Astra 严谨口径：首步相同不意味着后续轨迹必然一致；在缺乏同提示多次重复采样对照前，该现象证实存在“无诊断调用的臂间分歧”，但不能据此分离系统提示前缀效应与服务端采样波动，亦不得把 `5` 次翻转当作已标定的噪声下限。
3. **边界三 — 本批 Spec-v2 资格考上目标文件访问已饱和（`20/20`），而非文件检索已被普遍解决**：
   - 三臂在 `20/20` 资格考题上全部读到了目标生产文件（`0/60` 改错文件），说明在这组具象锚定的任务上，未解难题已彻底集中在**访问目标文件之后如何形成正确、无回归的补丁**（`RESET` 仍有 `9/20` 零编辑且均耗 `8.67` 次 `run_python` 与仅 `0.22` 次 `run_pytest`）；但该遥测本身并不唯一识别失败根因。

---

## 四、数据卫生与双盲测集独立托管账本（[`BLIND16_ESCROW_LEDGER.json`](./BLIND16_ESCROW_LEDGER.json)）

按 Astra 第 2 节强制裁决，立即完成数据锁档处置：
- **永久退役 `28` 题**（v9 `8 Train + 20 Qual` 及其等价 PR/提交）：永久排除出未来任何新鲜资格考与确认评测池，仅可作为显式标注的开发与取证数据；
- **整块加密托管 `v9 Fresh Blind-16`（与 `v8 Blind-16` 严格分块隔离）**：
  - `v9 Fresh Blind-16` 访问记录严格为 `0` 运行、`0` 评分、`0` 提示词/内容查看（`blind_opened = false`，`escrowed_blind16_ids_sha256 = 6fafc66d0120b3b4...`）；
  - 明确记录其源自「在资格考关闭的 `v9-P1-FROZEN`」；与 `v8 Blind-16`（[`agent_evo_v8/BLIND16_ESCROW_LEDGER.json`](../agent_evo_v8/BLIND16_ESCROW_LEDGER.json)）保持完全独立，**绝不拆散混入开发池**，亦**不得作为 v9 的第二次重考机会**；仅允许未来全新独立注册且任务分布兼容的新评测协议在盲筛核验隔离后整块启封并显式披露继承来源。

---

## 五、收官决策（Astra 方案 `A`）

正式关闭 `deepseek-v4.1-flash` + 当前 20 步 / `$0.035` 预算体制下的本轮 Agent 进化先导系列，不再追加新的可选诊断工具或单因素模型切换先导预算（`$0` 新增预算，不消耗两块封存盲测集）。至此，从 `v2.2 / v3.1 / v4`（受限代码分析任务上自写可执行 AST/DSL 工具取得大额净胜）到 `v5.1 / v6 / v6.1 / v7 / v8 / v9`（真实仓库修 Bug 场景下的宏库迁移、自发持久化、被动规则、即时软提醒、睁眼入库考试与 Mode S 离线诊断工具合成）的完整实证边界图谱已全量审计闭环。
