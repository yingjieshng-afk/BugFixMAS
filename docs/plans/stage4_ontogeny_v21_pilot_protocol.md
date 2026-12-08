# Stage 4 Ontogeny `v2.1` Disjoint Blind Pilot Protocol（`ontogeny-v2.1-PILOT-FROZEN`）

> **冻结日期**：2026-12-06 ｜ **前置依据**：`ontogeny-v2.0-FROZEN`（Gate 1–3 全量完成）与 `gpt-6.2-astra` 脱敏终审（[`ASTRA_REVIEW_20261206_ONTOGENY_GATE123.md`](../../handoff/inbox/ASTRA_REVIEW_20261206_ONTOGENY_GATE123.md)）。
> **定位声明**：本实验为 **continuation pilot（续研判别试验）**，用于检验“单题内相位门控信念切换（`ADAPT_V21`）能否在新盲测集上正净胜纯静态 `ALWAYS_CUR`”，**绝不宣称为统计确认证明**；严格将此前 `Formal-12` 降格为 `v2.1` 开发集，零复用。

---

## 1. 为何启动 `v2.1` Pilot（而非直接进入外层 NSGA-II）

1. **`v2.0` 的真实审计结论**：`v2.0` 通过了预注册 `50/50` 分叉门禁（`ΔQ_rec = +14.58 pp`，`Δ_policy = +7.29 pp`，`5/5/2`），但在 `54/57 (94.7%)` 分叉上退化为选 `CUR`，因此 **`ADAPT_v2.0 - ALWAYS_CUR = +0.00 pp`**，未证明“信念切换本身”优于静态 `ALWAYS_CUR`。
2. **已核验的可部署异质信号（`$0` Cap Audit 通过）**：在 `Formal-12` 分叉上，`CUR` 在单文件题（8 题）领先 `+26.46 pp (5/3/0)`，而 `DEP` 在多文件题（4 题）领先 `+9.17 pp (2/2/0)`，且全部 `10/10` 分歧分叉（含 `sqlfluff-9005` step 17 与 `sympy-30982` step 17 两次 `DEP` 胜出）均严格落在可部署步数上限 **`step <= 18`** 内。
3. **不花 `$8` 跑外层 NSGA-II**：按 Astra 终审，在尚未回答“动态切换能否打赢恒定 `CUR`”之前，不把 `v2.0` 送入外层多目标进化搜索。

---

## 2. `v2.1` 相位门控信念切换规范（零泄露，冻结参数）

仅做两项结构性修复（仅使用决策点前可观测的单题内状态，严禁接触隐藏测试或真值文件数）：

1. **相位门控决策规则**：
   - **Phase 1（尚未编辑主文件：`primary_edited_ever == False`）**：仅当存在强跨文件异常栈证据（`ell >= 1.0`，如 `E1 = +1.5`）时选 `DEP`，否则选 `CUR` 以尽快收束产出首轮局部修补；
   - **Phase 2（已编辑主文件：`primary_edited_ever == True`）**：在 `T2_post_edit_fail` 或 `T3_no_edit_5steps` 触发且尚未编辑外部生产文件、但已读取 `>= 1` 个外部生产文件时，触发确定性证据 **`E6_post_primary_dep_stall`（`ΔLLR = +1.2`，每题最多一次）**；选 `DEP` 当且仅当 `ell >= 0.5` 或（`len(read_deps) >= 1` 且 `ell > -1.0`），否则选 `CUR`。
2. **证据消耗与 `DEP` 门控修复**：
   - 主文件已编辑后，`read_file` 读取嫌疑文件不再清零 `ell`（仅在实际编辑外部嫌疑文件后消费该文件信用）；
   - 若此前已读取 `>= 1` 外部生产文件，进入 `DEP` 微周期时免除冗余二次强制读门控，允许直接开展跨文件协同编辑；
   - **严格可部署视界上限**：仅在 `step <= max_steps - 2`（即 `step <= 16`）触发决策，所有分叉微周期严格执行 **`k_eff = min(5, max_steps - fork_step)`** 且受同一 `max_usd_cap = $0.025` 约束（零超步数视界外溢）。

---

## 3. 全新零交集盲测集 `Pilot-V21-12` 与实验设计

- **盲测题池（严格零交集）**：从 Gate 0.2 已完成 `2× --junitxml` 确定性核验的剩余 `24` 道未触碰 Confirm 题（严格排除 `Dev-4`、`Formal-12`、`Triage-20`、`Pilot-50`）中，以 `seed = 2026120621` 抽取 **`12` 题**（**显式富集 41.7% 多文件占比**：纳入全部剩余 **`5` 道 `MF`** 题 + 分层抽取 **`7` 道 `SF`** 题，覆盖 `1 astropy + 2 sqlfluff + 9 sympy`）。
- **端到端三臂实跑（`12 × 3 种子 {101,202,303} × 3 臂 = 108` 次，预计 `~$1.65`）**：
  1. `FREE`（无门控 Build 2 v2 基座，`max_steps=18`, `max_usd_cap=$0.025`, `max_wall_s=240s`, `T=0.2`）；
  2. **`ALWAYS_CUR`**（静态恒定 `CUR` 门控对照，零信念切换）；
  3. **`ADAPT_V21`**（冻结 `v2.1` 控制器，同步保存全部触发决策点的 `ResumeState` 快照）。
- **分叉反事实评估（预计 `~$0.65`）**：在 `ADAPT_V21` 全部触发决策点执行可部署视界 `CUR` vs `DEP` 配对分叉（总预算约 **`$2.30–$2.60` USD**，严格 `< $3–$4` 上限）。

---

## 4. 预注册主估计量与续研判别规则（Continuation Rule）

- **主估计量（直接以有效编辑率百分点计，`ADAPT_V21` 相对 `ALWAYS_CUR` 的净切换增益）**：
  $$G = \frac{1}{12} \sum_{i=1}^{12} \frac{1}{|J_i|} \sum_{j \in J_i} S_j \cdot \bigl(E(\text{DEP}_j) - E(\text{CUR}_j)\bigr)$$
  其中 $S_j = \mathbb{I}[\text{v2.1 在决策点 } j \text{ 切换至 DEP}]$。同步报告 $G$ 的精确 `2^12` 符号翻转检验、题级 Cluster Bootstrap 95% CI、正/零/负题数、连续进度增量 $G_P$、分层切换率 $(r_M, r_S)$、捕获的 `DEP`-only 胜场 vs 牺牲的 `CUR`-only 胜场，以及端到端 `ADAPT_V21` vs `ALWAYS_CUR` vs `FREE` 对比。
- **冻结续研判别规则**：
  - **`CONTINUE_CANDIDATE`**：$G > 0$ **且** `n_pos_tasks >= 2` **且** `n_pos_tasks > n_neg_tasks` **且** 端到端满足部署护栏（`ADAPT_V21` 进展 `>= ALWAYS_CUR - 5.0 pp` 且 `ADAPT_V21` 均价 `<= FREE × 1.15`）；
  - **`STOP_NO_ADAPTATION_LIFT`**：其余情形 -> 彻底止损动态切换插件，如实汇报完整三段证据与静态 `CUR` 降本特性。
