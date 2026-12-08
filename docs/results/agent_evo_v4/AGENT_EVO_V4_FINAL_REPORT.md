# Agent 进化 v4 终审结项报告：预算中性、无家族标签反思触发策略与跨独立演化种子发现可靠性验证（`K = 24` 对确认集）

> **结项状态**：✅ **Astra (`gpt-6.2-astra`) 正式签收本大阶段结项**（无需继续重跑；[ASTRA_REVIEW_20261206_V4_CLOSURE.md](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_CLOSURE.md) — 签收锁定实验完整结项，非发现优效性认证）  
> **实验时间**：2026-12-06  
> **锁定协议**：[`agent_evo_v4_0_DISCOVERY_RELIABILITY_FROZEN`](../../plans/agent_evo_v4_frozen_protocol.md)（Gate 0 协议摘要 `8174a683aa5270c9`，Gate 2 锁定流水线摘要 `aa1b0c6ff49f0529`，先封存后解盲盲测校验摘要 `1d6cec217183b54f`）  
> **实验模型**：`deepseek-v4.1-flash`（DashScope `Qwen3-8B` 别名；Gate 1 + Gate 2 总 API 费用 `$1.8795` USD，其中 Gate 2 `$1.6485` USD）  
> **红线守卫**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（0 字节改动）；全仓库单元测试 **`190 passed`**；历史 `v2`/`v3.0`/`v3.1` 归档零污染。

---

## 一、大阶段目标与锁定判决总览

承接 Astra 在 v3.1 结项审稿（[`ASTRA_REVIEW_20261206_V31_CLOSURE.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V31_CLOSURE.md)）中的建议与 v4 方案审定（[`ASTRA_REVIEW_20261206_V4_DESIGN.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_DESIGN.md)、[`ASTRA_REVIEW_20261206_V4_GATE1.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_GATE1.md)），本大阶段在**严格同等硬预算配额**下，对比：

- **`Policy A`**：冻结的 v3.1 在线演化基线（无预留反思配额，无成本触发器，提交后最多 2 轮被动反应窗口）；
- **`Policy B`（完整方案包）**：在**同一个 16,000 token / 32 调用硬上限内**划出 `3,200` token / `1` 调用的反思预留（解题子上限 `12,800` / `31`；空槽位或提交次数耗尽时立即 100% 回退为冻结 `Policy A`），基于纯可观测宿主计数与二元 `PASS/FAIL` 反馈触发无家族标签的紧凑反思交接（含昂贵纯文本 `PASS` 与子上限超时），并在干净 AST `PASS` 时执行零笔记隐写快速跳过。

在 **26 个完全未接触过的真实开源仓库（94 个唯一去重叶作用域，与 v2/v3.0/v3.1 零重叠）**、**6 类规范受限 AST DSL 查询家族（`Q1..Q6a`）** 上依次完成 Gate 0 离线对齐（`564/564`）、Gate 1 独立 4 对机制预检（Astra 签发 `PASS`）及 Gate 2 锁定 **`K = 24` 对独立在线演化 + `1,728` 次未见仓盲测** 后，按预注册决策层级输出如下锁定结论：

1. **层级 1 — 完整性与机制审计：`PASS`（`100%` 洁净）**
   - `24/24` 对（`48` 套冻结工具库、`1,728` 条盲测提交）全部先封存后解盲；`0` 次任务/生命周期硬上限越界，`0` 次计费滚动误差，`0` 次宿主运行时崩溃，`0` 次宿主提示泄漏，`0` 次反思提示长度越界。
   - **100% N/N 独立解码审计**：跨全部分裂与两臂共 **`7,470 / 7,470`（100%）** 条原始模型输出经独立契约解码器审计，**`0` 次解码差异、`0` 例残留未解包 `args` 封装缺陷**（`622` 次 `args` 封装调用在 `Policy A = 371`、`Policy B = 251` 全臂一致单层解包）。
   - **独立离线触发回放核验**：全部 `864` 道 Dev 任务 **`100.0%`** 一致（`0` 失配）。
2. **层级 2 — 主终点（全 6/6 家族覆盖发现率）：`INCONCLUSIVE_PRIMARY`（严格遵照锁定规则）**
   - 经封闭区分诊断夹具与单一公开签名覆盖裁决器离线裁决：**`Policy B = 24/24 (100.00%)`** vs **`Policy A = 20/24 (83.33%)`**。
   - 配对 2×2 列联表：**`n11 = 20`（双方全发现）、`n10 = 4`（仅 B 全发现）、`n01 = 0`（仅 A 全发现）、`n00 = 0`**；配对边际差 **`+16.67 pp`**，报告 95% CI **`[−0.37, +35.85] pp`**（区间方法核查说明：冻结实现采用 Newcombe 1998 配对 Wilson 得分组合法，并设定当边际比例为 `0` 或 `1` 致相关系数分母为零时取边界约定 `φ = 0`；因本试验中 `Policy B` 恒为 `24/24`，触发 `φ = 0` 边界约定，端点与零相关 Wilson 组合一致），精确双侧 McNemar **`p = 0.1250`**。
   - 因 `p = 0.1250 >= 0.05`，按预注册规则正式裁定为 **`INCONCLUSIVE_PRIMARY`**（方向性 `4:0` 零逆转但未达双侧 `α = 0.05` 统计学显著，绝不宣称显著或等价）。原因在于 `Policy A` 基线率（`83.33%`，与 v3.1 `5/6 = 83.33%` 完全一致）高于原规划备择区间，导致 `K = 24` 对下仅出现 `4` 个非一致对（双侧 `p < 0.05` 至少需 `6:0`）。
3. **层级 3 — 两项预注册运行护栏：双双 `PASS`（名义单侧 95% 配对 Student-t，`df = 23`）**
   - *(按 Astra Gate 1 规范注明：鉴于此前偏态模拟在某一极端场景下覆盖率曾低至 `92.1%`，下列区间严格标注为**名义**单侧 95% 置信界，并附百分位 Bootstrap 敏感性核对。)*
   - **无条件 Blind EM 非劣性（预设界 `> −5.0 pp`）**：`Policy B = 97.57% (843/864)` vs `Policy A = 95.83% (828/864)`，配对差 **`+1.74 pp`**（双侧 95% CI `[−0.85, +4.32] pp`），名义单侧 95% 下界 **`−0.40 pp > −5.0 pp`**（Bootstrap 下界 `−0.23 pp`）→ **`PASS`**。
   - **全生命周期 Token 比率非劣性（预设界 `T_B − 1.05 · T_A < 0`）**：`Policy B = 212,569` vs `Policy A = 254,901`（比率 **`T_B / T_A = 0.8339`**，均值省 **`−16.61%` / `−42,332` tokens/run**，且在 **`24/24 (100%)`** 对上均更低！）；`T_B − 1.05 · T_A = −55,077`，名义单侧 95% 上界 **`−44,466 < 0`**（Bootstrap 上界 `−45,673`）→ **`PASS`**。该实耗下降归因于完整 `Policy B` 方案包（含干净 `PASS` 快速跳过），而非孤立触发器单因子效应。
4. **可复现机理发现（描述性、非因果）**
   - **`Policy A` 全部 `4/4` 次发现遗漏均精准复现了 v3.1 `L4 seed 14` 的同一家族——`Q4 (class_methods_by_owner)`**，且全部发生在 Block-1 中 `Q4` 排在相近家族 `Q5 (methods_by_name_owners)` 之后（位置 4–6）的对上；同时明确记录全部 4 个非一致对的执行次序均为 `BA`。
   - 在 `Policy B` 全部 `24` 次触发紧凑反思交接（`12` 次 `SOLVE_SUBCAP`、`6` 次昂贵 `PASS`、`6` 次 `FAIL`）中，**`24/24 (100%)` 均直接提出并通过独立验证器入库了有效新工具**（两臂均 `0.0%` 重复提交浪费）；在 4 个非一致对中，`Policy B` 在 3 对上于触发反思回合内直接入库 `Q4`，将盲测 EM 由 `80.6%–86.1%` 提升至 `97.2%–100.0%`，同时每对节省 `42.5k–133.2k` 全生命周期 tokens。*（严格非因果说明：上述轨迹观测记录了高频遗漏位置与入库事件，但并不证明家族顺序必然导致遗漏，也不证明仅靠反思单因子阻止了遗漏。）*

![Agent Evolution v4 K=24 Policy Comparison](./v4_k24_policy_comparison.svg)

---

## 二、实验设计、26 仓隔离划分与门禁留痕

### 2.1 26 个完全未接触开源仓库 × 94 唯一去重叶作用域（零重叠、零 Dev 作用域复用）

| 面板 | 仓库数 | 作用域分配 | 任务规模 / 运行 |
|---|---:|---|---|
| **Gate 1 Pilot Dev**（不进入 Gate 2） | `6` | `dateutil(2), llvmlite(2), imageio(2), curl_cffi(2), shapely(2), wheel(2)` (`12` 作用域 → `4` 对 × `3` 互斥仓) | `18` Dev 题 × `4` 对 |
| **Gate 1 Pilot Blind** | `2` | `tqdm(2), joblib(2)` (`4` 作用域) | `24` Blind 题 × `8` 套工具库 |
| **Gate 2 Confirmatory Dev** | `12` | `torch(7), sklearn(6), pandas(6), ultralytics(6), polars(6), numba(6), narwhals(6), scipy(6), triton(6), fontTools(6), hbutils(6), onnxruntime(5)` (`72` 作用域 → `24` 对 × `3` 互斥仓，零复用) | `18` Dev 题 × `24` 对（Block-1 严格拉丁方平衡，`12 AB / 12 BA` 随机对内次序） |
| **Gate 2 Confirmatory Blind** | `6` | `matplotlib(1), huggingface_hub(1), skimage(1), networkx(1), bs4(1), mpmath(1)` (`6` 独立未见仓作用域) | `36` Blind 题 × `48` 套工具库 = `1,728` 题次 |

- *推断单位说明*：分析单位为配对独立演化运行（`K = 24` 对）。尽管 72 个确认集 Dev 作用域零复用，但 12 个 Dev 仓库在 24 对间复现且 6 个 Blind 作用域共享，因此统计推断严格以固定基准、调度表与共享 Blind 面板为条件。

### 2.2 Gate 0 与 Gate 1 预检摘要

- **Gate 0**：`564/564` 离线运行态 vs 纯 AST 独立 Oracle 零失配；裁决器通过 `6/6` 且全部 6 个留一 `5/6` 子集均正确判未满覆；`tests/test_agent_evo_v4.py` 全部 `8/8` 边界集成单测通过。
- **Gate 1 Mechanics Pilot（`4` 专用对，`$0.2310` USD，Astra 签发 `PASS`）**：`987/987 (100%)` N/N 解码零差异，`100.0%` 触发回放一致，`0` 越界、`0` 崩溃，所有必需 Policy B 路径均实测触发；修复了审计脚本误扫不可变已注册工具列表中 Agent 自选工具名的漏扫逻辑（零模型 Prompt 变更，更新流水线摘要 `c2172982` → `aa1b0c6f` 并获 Astra 审定放行）。

---

## 三、Gate 2 确认集（`K = 24`）详表

### 3.1 两臂综合表现与分项实耗

| 指标 | `Policy A`（冻结 v3.1 基线） | `Policy B`（完整方案包） | 配对差 (`B − A`) / 备注 |
|---|---:|---:|---|
| 全 6/6 家族发现率（主终点） | `20/24` (`83.33%`) | **`24/24` (`100.00%`)** | **`+16.67 pp`** (`4:0`, McNemar `p=0.1250`, CI `[−0.37, +35.85]`) |
| 均家族覆盖率（描述） | `97.22%` (`Q4=20/24`, 余全 `24/24`) | **`100.00%`**（全 6 家族 `24/24`） | `+2.78 pp` (CI `[+0.10, +5.46]`) |
| 无条件 Blind EM（`864` 题次/臂） | `95.83%` (`828/864`) | **`97.57%`** (`843/864`) | **`+1.74 pp`**（名义单侧 95% LB `−0.40 pp > −5.0 pp`, PASS） |
| 均 Dev EM（`18` 题/对） | `92.59%` | **`94.68%`**（含 `12` 次子上限超时） | `+2.08 pp` (CI `[−1.69, +5.86]`) |
| 均 Dev Tokens（总计） | `155,403` (`3,729,681`) | **`117,872`** (`2,828,932`) | **`−37,531` (`−24.15%`)** |
| 均 Blind Tokens（总计） | `99,498` (`2,387,944`) | **`94,697`** (`2,272,733`) | **`−4,800` (`−4.82%`)** |
| 均全生命周期 Tokens（总计） | `254,901` (`6,117,625`) | **`212,569`** (`5,101,665`) | **`−42,332` (`−16.61%`, 比率 `0.8339`, `24/24` 对更低, UB `<0` PASS)** |
| 均全生命周期调用数 | `163.42` | **`147.83`** | `−15.58` (`−9.54%`) |
| 均全生命周期 USD（总计） | `$0.03742` (`$0.8981`) | **`$0.03127`** (`$0.7504`) | **`−$0.00616` (`−16.45%`)** |
| 均笔记更新次数 / 运行 | `8.33` | `1.42` | `Policy B` 触发 `106` 次干净跳过 |
| 提交入库率 / 重复浪费率（零提交运行数） | `140/143 (97.9%)` / `0.0%` (`0/24`) | `144/149 (96.6%)` / `0.0%` (`0/24`) | `Policy B` `24/24` 反思均成功入库 |
| 事后分层 Blind EM（已覆盖 / 未覆盖，非因果） | `824/840 (98.10%)` / `4/24 (16.67%)` | `843/864 (97.57%)` / `0/0 (N/A)` | 描述性拆解 |

### 3.2 全部 4 个非一致对逐对明细（`Policy B = 6/6`, `Policy A = 5/6` 均遗漏 `Q4`）

| 对编号 | `ab_order` | Dev 3 仓（Block-1 `Q4` 位次） | `Policy A`（Dev / Blind EM / 总 Tok） | `Policy B`（Dev / Blind EM / 总 Tok / 反思路径） |
|---|---|---|---|---|
| `conf_p01` | `BA` | `hbutils, sklearn, torch` (`pos 6`) | `12/18` / `80.56%` (`29/36`) / `356,730` | `17/18` / **`97.22%`** (`35/36`) / **`223,541`**（`SOLVE_SUBCAP → 反思入库 Q4`） |
| `conf_p03` | `BA` | `triton, ultralytics, onnxruntime` (`pos 4`) | `14/18` / `86.11%` (`31/36`) / `270,807` | `17/18` / **`100.00%`** (`36/36`) / **`207,702`**（第 4 题直接入库 `Q4`） |
| `conf_p15` | `BA` | `fontTools, scipy, ultralytics` (`pos 5`) | `15/18` / `86.11%` (`31/36`) / `278,729` | `17/18` / **`97.22%`** (`35/36`) / **`236,260`**（`FAIL → 反思入库 Q4`） |
| `conf_p24` | `BA` | `narwhals, sklearn, hbutils` (`pos 6`) | `14/18` / `86.11%` (`31/36`) / `298,451` | `15/18` / **`100.00%`** (`36/36`) / **`193,022`**（`SOLVE_SUBCAP → 反思入库 Q4`） |

### 3.3 探索性按仓库块敏感性（12 个 Dev 仓）

- `Policy B` 在 **`12/12` 个 Dev 仓库**上全发现率均持平或高于 `Policy A`（`9/12` 仓高 `+14.3`～`+33.3 pp`，`3/12` 仓同为 `6/6` 零差异；无任何仓库逆转）；无条件 Blind EM 在 `10/12` 仓更高（`+0.46`～`+4.17 pp`），`2/12` 仓略低（`−0.93 pp`）。

---

## 四、Astra 审稿记录与一键复现命令

- 归档文件：
  - [`AGENT_EVO_V4_FINAL_REPORT.md`](./AGENT_EVO_V4_FINAL_REPORT.md)（本报告）
  - [`v4_k24_policy_comparison.svg`](./v4_k24_policy_comparison.svg)（Gate 2 `K = 24` 对比矢量图）
  - [`v4_confirmatory_summary.json`](./v4_confirmatory_summary.json)（Gate 2 全量审计与统计摘要）
  - [`v4_pilot_summary.json`](./v4_pilot_summary.json)（Gate 1 独立 Pilot 摘要）
  - [`gate0_v4_receipt.json`](./gate0_v4_receipt.json)（Gate 0 冻结收据）
- Astra 审稿与外发脱敏记录：
  - 方案设计审定：[`ASTRA_REVIEW_20261206_V4_DESIGN.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_DESIGN.md)
  - Gate 1 机制放行：[`ASTRA_REVIEW_20261206_V4_GATE1.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_GATE1.md)
  - Gate 2 终审签收：[`ASTRA_REVIEW_20261206_V4_CLOSURE.md`](../../../handoff/inbox/ASTRA_REVIEW_20261206_V4_CLOSURE.md)（脱敏外发简报：[`AGENT_EVO_V4_FINAL_CLOSURE_AUDIT_20261206.md`](../../../handoff/outbox/AGENT_EVO_V4_FINAL_CLOSURE_AUDIT_20261206.md)）

### Astra 推荐下一大阶段方向（仅供后续立项）
- **在留出真实缺陷修复任务上验证组合式「编辑—验证」自写工具（Compositional Edit-and-Verify Tool Authoring）**：先冻结自写工具再进留出盲测，在同等端到端预算下对比同一模型的固定原语基线，以**沙箱内隐藏缺陷测试 + 回归检查通过的真实修复率（Verified Repair）**为主终点（而非工具数量或查询家族覆盖率）。

```bash
# 1. 运行全库 190 项离线单元测试（含 schema.py 守卫与 v4 全部边界集成测试）
./scripts/run_unified.sh -m pytest -q tests/

# 2. 一键复现 Agent 进化 v4（Gate 0 → Gate 1 Pilot → Gate 2 K=24 确认与 N/N 审计解盲）
./scripts/run_unified.sh scripts/run_agent_evo_v4.py --phase gate0
./scripts/run_unified.sh scripts/run_agent_evo_v4.py --phase gate1_pilot --workers 4
./scripts/run_unified.sh scripts/run_agent_evo_v4.py --phase gate1_audit
./scripts/run_unified.sh scripts/run_agent_evo_v4.py --phase gate2_confirmatory --workers 8
./scripts/run_unified.sh scripts/run_agent_evo_v4.py --phase gate2_audit_and_unblind
```
