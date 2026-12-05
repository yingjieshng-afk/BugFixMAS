# BugFixMAS 全阶段成果总汇、预注册实证发现与论文/申报书推进总纲（Stage 1–3）

> **更新日期**：2026-12-05 ｜ **代码基线**：`dev-eval`（衔接 [`final_results_for_application.md`](./final_results_for_application.md) 与 [`FINAL_PUBLICATION_TABLES.md`](./results/FINAL_PUBLICATION_TABLES.md)）  
> **接口契约与工程守卫**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（全程零改动，全库 **125 项**离线单测通过，实验通道 100% 隔离为 DashScope `OPENAI_API_KEY`）  
> **总数据集规模**：**295 道确定性 Fail-to-Pass 仓库级真题**（覆盖 `sympy / sqlfluff / astropy / requests` 四大真实开源库，含 **99 道 Dev/历史基准题**［其中 55 道跨 4 仓 100% 原生历史 `base_commit` 真题］ + **196 道全新挖掘且严格封盲的 2026 原生确认集真题**，零提交/零文件函数重叠，全量通过 2× 确定性 F2P 门禁）  
> **累计真实大模型评测规模**：**超过 17,500 次**真机评测（Stage 1 & Phase 9 `10,395` 次 + Stage 2 & Exp 9A–22 `~3,600` 次 + Stage 3 Dev/Confirm/Aux/G2 `~3,670` 次），全部原始汇总、统计脚本与矢量图均归档于 [`docs/results/`](./results/README.md)。

---

## 执行摘要（一页看懂全项目三大阶段硬核结论）

以 [`final_results_for_application.md`](./final_results_for_application.md)（第一段收官基线）与 [`FINAL_PUBLICATION_TABLES.md`](./results/FINAL_PUBLICATION_TABLES.md)（第二段去混杂主表）为起点，项目已完整走通 **「多目标工作流进化（Stage 1） → 零先验多跳检索与非破坏性护栏边界解耦（Stage 2） → 严格预注册封盲确认实验与验证器失真机理审计（Stage 3）」** 三阶段闭环，确立了四条可经受顶会最严格审稿检验的核心实证结论：

1. **Stage 1（真·等预算 2D 帕累托前沿覆盖，BCa CI 严格 > 0）**：在 `Train-20 → Holdout-35`（`M = 35` 原生历史留出题）严格 `1:1` 等评估预算下，**`NSGA-II (HV = 0.4511)`** 以簇级 BCa 95% CI 严格大于零显著击败 `Scalar-Sweep K=3 (Top-3: 0.3509, +0.1002)`、`All-Archive (0.3803, +0.0707)` 与静态基线前沿（`0.3480, +0.1031`）；单流最高达 **`51.4% @ $0.00057`**（较最贵 5 阶段静态流便宜 **`8.5×`**），学习型路由器 `LearnedWorkflowSelector v2` 在未见新仓库零样本迁移（LORO-64）上达 **`p = 0.0001***`**。
2. **Stage 2（去混杂・全脱路径工程边界确立，Exp 14–22）**：在移除人工路径前缀后的统一盲测视图（`1,050` 题次、跨 3 模型 / 2 家族）上，多跳 ReAct 检索相对关键词 grep 均带来大幅端到端盲修提升：**`qwen-plus` `+16.19 pp`**、**`deepseek-v4.1-flash` `+21.90 pp`**（`$0.00309`/fix）、**`gpt-6.2-sol` `+40.00 pp`**（`65.7%`, Holm `p = 0.0010`）；在严格固定 3 轮的 4 架构解耦对照（`840` 题次）中，非破坏性护栏 Guard v2 将含 `reviewer` 多阶段深流（`B4 + B5`）的编译破坏压降 **`-92.3%`（`13 -> 1`）**，并在 `B5` 上将修复率由 `34.3%` 提至 `40.0%`（单修复降费 `-17.7%`）。
3. **Stage 3 — G1 预注册封盲确认实验（`v3.0-FROZEN`，`N = 196` 全新 2026 提交，`1,510` 条配对分支，`$0.6841`，`0` 报错）**：
   - 在历史 Dev-55（`m = 41`）上经历 `v1 -> v2 -> v3` 迭代通过毕业门禁的 `A3v3_scope_complete_stack`（`+6.50 pp` vs Default、`+8.13 pp` vs Lexical），在完全封盲的 2026 Confirm-196（`m = 146` D1 任务，任务级单次抽样期望解决率）上回落至 **`+0.91 pp`** vs Default（优效 `p_1s = 0.3003`；**±5 pp 边际等价 `p_tost = 0.0001`**，BCa 95% CI `[-1.14, +3.88] pp`）与 **`+0.23 pp`** vs Lexical（优效 `p_1s = 0.5000`；**`p_tost < 0.0001`**，BCa 95% CI `[-1.60, +2.51] pp`）——正式裁决 **`PRACTICAL_SUPERIORITY_RULED_OUT`**（在该 `sympy` 主导的 2026 混合分布下，实证排除了 ≥5 pp 实用增益，并有力揭露了小样本 Dev 迭代的选择乐观与新提交分布漂移）。
   - **同时保住两项硬实测资产**：① `A3v3_scope_complete_stack` 以 **少 `51.8%` 切片 token**（`520` vs `1,079`）、**低 `18.6%` 重试花费**（`$0.175` vs `$0.215`）与 **少 `32.9%` 空补丁**（`49` vs `73`）与等预算 Lexical 打平；② 在预注册 §4.2.4 的 **30 题 `repo_search` 零先验辅助切片**（`$0.1535`，共享冻结定位输出，定位命中率 `86.7%`，定位失败计入分母）上，探索性排序呈现 `A_STOP (16.67%) < A0 (18.89%) < A2 (22.22%) < A3v3 (25.56%)`（D1 `+9.09 pp` vs Default，含检索单修复成本 `$0.00698` 全场最低），为未来"不完整定位场景下的作用域补全"留下清晰探索线索（严格不推翻 G1 主裁决）。
4. **Stage 3 — G2 验证器失真、候选选择天花板与独立盲测探针实证（`N = 155` 固定补丁，`$0.0958`，`0` 报错）**：
   - **验证器失真跨集强复现**：Confirm-196 冻结 `att0` 假发现率 **FDP = `58.0%`（`29/50`）**、假阴性率 **FNR = `38.2%`（`13/34`）**；在 `1,314` 次 D1 重试中，可见通过者高达 **`75.9%`（`101/133`）为假通过**（Pearson `r = +0.140`），在线代理冻结护栏自动保持锁止（`H2 = +0.00 pp`），跨仓库学习路由无额外增益（`H1 = -0.17 pp`）。
   - **零成本选择天花板与功效体检**：在 Confirm-196 可部署单臂候选池（`att0 + k=3`）上，事后最优候选选择的全任务天花板仅 **`+1.53 pp`（`3/196` 题）**；按实际捕获率（60%，0.3 pp 回退 -> 净 `+0.62 pp`）测算，80% 功效检验 $\Delta > 0$ 需 **`1,966` 题**、检验 $\Delta > +1.0\text{ pp}$ 在数学上不可行，果断避免了低功效伪确认实验。
   - **独立盲测行为探针揭露廉价自验证认知天花板**：采用严格盲测（屏蔽 `att0_patch` 与原 `repro_script`）、2× 确定性失败门禁的独立行为探针（`k = 2`，门禁覆盖率 `83.0%–85.5%`）评测同一批固定 `att0` 补丁：**在 Dev-55 上表现亮眼**（宽松 `any_pass` 规则下覆盖子集 `FDP 21.4% -> 14.3%`, `F1 0.550 -> 0.766`, `r +0.305 -> +0.550`, `McNemar 9:2, p = 0.0654`），**但在全新 2026 Confirm-100 上彻底失效**（`strict` 规则在 D2 拦截 `51.7% [15/29]` 假通过的同时误杀 **`61.9% [13/21]`** 真通过，放行后 FDP 反升至 **`63.6%`**；即便 `any_pass` 亦呈 `47.6%` 误杀 > `44.8%` 拦截，放行后 FDP `59.3%`，`McNemar p = 0.7011`）。直接用实验证实了：**验证器频繁出错，并不意味着廉价二次自验证就能分辨该改哪一条决策**。

---

## 一、Stage 1 & Phase 9 基线奠基（承接 `final_results_for_application.md`）

完整细节见 [`docs/final_results_for_application.md`](./final_results_for_application.md) 与 [`docs/results/phase9_breakthroughs/phase9_final_report.md`](./results/phase9_breakthroughs/phase9_final_report.md)，核心里程碑汇总如下：

| 实验阶段与归档 | 基准规模与评测设计 | 核心量化结果 | 关键归档入口 |
| :--- | :--- | :--- | :--- |
| **多目标工作流进化 & 消融（Step 1–8）** | `hard8`、`Train-10 → Test-10`、`Hist-Holdout-10`（3 种子）、`Train-40 → Holdout-24` | `Hist-Holdout-10` 3 种子闭卷均值 `H (43.3%) > G_rand (36.7%) > C (26.7%) > D (16.7%) > A (10.0%)`；**`H vs D` 精确 McNemar `p = 0.0215*`（Cliff's `δ = +0.889`）**；单修复 USD 较 `FlagshipMax` 便宜 **`15.6–18.0×`** | [`phase5_full_report.md`](./results/phase5_full_report.md)<br>[`offline_rigor_suite_summary.json`](./results/phase5_offline_rigor/offline_rigor_suite_summary.json) |
| **跨未见新仓零样本路由（Exp 8A + O-2）** | `LearnedWorkflowSelector v2` 在 `Holdout-24`、`Hist-10` 与 `LORO-64`（3 仓训、第 4 仓零样本测） | `Holdout-24` 击败旧启发式 v1（`p = 0.0118*`）；**`LORO-64` 跨未见新仓全面提升 `+21.8～+25.0 pp`（`p = 0.0001*** ～ 0.0026**`）** | [`exp8a_learned_router_summary.json`](./results/phase5_step8_rigor/exp8a_learned_router_summary.json) |
| **真·等预算 2D 留出前沿（Stage 1 冻结）** | `Train-20` 严格 `1:1` 等评估预算冻结 `33` 流，在 `M = 35` 原生历史留出集一次性闭卷检验 | **`NSGA-II (HV = 0.4511)`** 严格显著击败 `Scalar-Sweep K=3 Top-3 (0.3509, +0.1002, BCa CI [+0.0423,+0.1645])`、`All-Archive (0.3803, +0.0707, CI [+0.0154,+0.1552])` 与静态前沿（`0.3480, +0.1031`）；单流最高 **`51.4% @ $0.00057`**（较 `B-5` 便宜 **`8.5×`**） | [`frontier_coverage_report.json`](./results/phase9_breakthroughs/frontier_coverage_report.json)<br>[`frontier_coverage_m35.svg`](./results/phase9_breakthroughs/frontier_coverage_m35.svg) |

---

## 二、Stage 2 & Exp 9A–22：去混杂・全脱路径工程边界确立（承接 `FINAL_PUBLICATION_TABLES.md`）

完整自动生成四主表（含 LaTeX `booktabs`）见 [`docs/results/FINAL_PUBLICATION_TABLES.md`](./results/FINAL_PUBLICATION_TABLES.md)。核心边界发现如下：

### 2.1 跨模型 / 跨家族脱路径零先验检索主表（共享语料哈希 `01e155f0310088e4`，共 1,050 题次）

| 模型骨架 | `Z0_KeywordGrep` | **`Z0b_StaticB2_ReAct`** | `H_Legacy (2R/3R)` | ReAct vs Grep 净增益 |
| :--- | :---: | :---: | :---: | :---: |
| `deepseek-v4.1-flash`（Exp 18, 3×35） | `15.2%` (`16/105`) | **`37.1%`** (`39/105`, `$0.00309`/fix) | `34.3%` / **`38.1%`** (`40/105`) | **`+21.90 pp`**（Top-1 `17.1% -> 85.7%`） |
| `qwen-plus`（Exp 21, 3×35） | `11.4%` (`12/105`) | **`27.6%`** (`29/105`, `$0.01264`/fix) | **`28.6%`** (`30/105`) | **`+16.19 pp`**（名义 `p = 0.0312`） |
| `gpt-6.2-sol`（Exp 20A, 1×35） | `25.7%` (`9/35`) | **`65.7%`** (`23/35`, Top-1 `91.4%`) | `65.7%`（Top-1 `97.1%`, `ORIG15 73.3%`） | **`+40.00 pp`**（**Holm `p = 0.0010`**） |

### 2.2 严格固定 3 轮下 Guard v2 四架构配对解耦（共 840 题次，零轮数混杂）

| 架构配置（`35 × 3 = 105`/臂） | Legacy 3R | **Guard v2 3R** | Δ SR | `cf` (Legacy → v2) | 边界结论 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| Compact 3-Node `Group_H` (`flash`, 无 `reviewer`) | `43.8% ± 1.6%` | **`46.7% ± 4.4%`** | `+2.86 pp` | `0 -> 1` | 紧凑流上与 Legacy 持平略优，单修复 `$0.00233` |
| Compact 3-Node `qwen-max`（无 `reviewer`, Exp 19） | `39.0% ± 1.6%` | `39.0% ± 3.3%` | `+0.00 pp` | `4 -> 5` | 纠偏确认原 `+5.71 pp` 来自 `2R -> 3R` 增轮 |
| 4-Stage `Group_B4`（含 `reviewer`, Exp 22） | `39.0% ± 7.2%` | `36.2% ± 1.6%` | `-2.86 pp` | **`6 -> 1` (`-83.3%`)** | 编译破坏大幅压降，跨轮 SD 压缩 `4.5×` |
| 5-Stage `Group_B5`（含 `planner+reviewer`, Exp 17） | `34.3% ± 2.9%` | **`40.0% ± 5.7%`** | **`+5.71 pp`** | **`7 -> 0` (`-100%`)** | 深流收益最大，`B4+B5` 合并 `cf` 降 **`-92.3% (13->1)`** |

- **跨题记忆边界（Stage 2 v1/v2，648 题次）**：实证揭示纯文本跨题经验提示在廉价模型复杂仓（`sqlfluff`）上无额外收益（`p = 0.828 ~ 1.000`），推动研究重心正式转向 Stage 3 同题配对反事实诊断。

---

## 三、Stage 3：冻结快照配对反事实诊断、预注册封盲确认实验与 Gate G2 审计（2026-12-05 最新成果）

### 3.1 Dev-55 配对反事实诊断（`1,614` 条唯一配对分支，`0` 报错）与前置剪枝

在挖掘或查看任何确认集任务之前，全部架构筛选、剪枝与功效定容均在 Dev-55（`n = 55`：`41` D1 + `14` D2）上完成并冻结 git tag `v3.0-stage3-prereg-frozen`（[`stage3_prereg.md`](./plans/stage3_prereg.md)）：
- **正式剪枝方向**：① 强模型升阶（`G4`：`qwen-max` 重试反降 `-5.69 / -6.50 pp` 且贵 `12–13×`）；② 跨仓库学习路由（`G1`：`H1 = -1.21 pp`）；③ 跨文件杂乱结构切片 `v1 / v2`（`+0.00 / +0.81 pp`，未过 ≥5 pp Dev 毕业门禁）。
- **Dev 毕业候选（`A3v3_scope_complete_stack`）**：消除跨文件填充噪声，仅提供目标文件完整未截断闭合函数作用域，在 Dev-55 上以 `47.97%` 击败 Default（`41.46%`, **`+6.50 pp`**）与 Lexical（`39.84%`, **`+8.13 pp`**），切片 token 均值较 Lexical 减少 **`-56.5%`**（`470` vs `1,081`）。

### 3.2 预注册封盲确认集主检验（Confirm-196，`1,510` 分支，`$0.6841`，`0` 报错）

完整账本与分层表见 [`CONFIRM_FINAL_REPORT.md`](./results/stage3_confirm/CONFIRM_FINAL_REPORT.md) 与 [`confirm_diagnostic_report.md`](./results/stage3_confirm/confirm_diagnostic_report.md)。

- **样本与协议**：新鲜挖掘 2026 提交 `N = 196`（`sympy 165 [84.2%]`, `sqlfluff 22 [11.2%]`, `astropy 8 [4.1%]`, `requests 1 [0.5%]`；`88` 题 Challenge 分层），冻结 `att0` 产生 `146` D1 + `50` D2，三组重试臂在**逐字节相同的冻结 `Att0Snapshot`** 上以 `k = 3, T = 0.7, cap = 1200, feedback = full` 对称回放。
- **推断单元与估计量**：推断单元为 **task（`m = 146`）**；主估计量为任务平均的**单次随机重试期望解决率** $\mathbb{E}[\bar{Y}_{i,a}]$（非 `oracle@3`）；等价性结论严格限定于本测试混合分布（`sympy` 主导）。

| 联合检验分项（`D1`, `m = 146` 题, `438` 次抽样/臂） | Arm A | Arm B | 配对均值 Δ | 优效 `p_1s` / `p_2s` | **±5 pp 等价 TOST `p`** | BCa 90% CI | BCa 95% CI | 正式分类 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1**: `A3v3_scope_complete_stack` vs `A0_cheap_stack` | `11.42%` (`50/438`) | `10.50%` (`46/438`) | **`+0.91 pp`** | `0.3003` / `0.6006` | **`0.0001`** | `[-0.91, +3.20] pp` | `[-1.14, +3.88] pp` | **±5 pp 等价** |
| **C2**: `A3v3_scope_complete_stack` vs `A2_cheap_lexical` | `11.42%` (`50/438`) | `11.19%` (`49/438`) | **`+0.23 pp`** | `0.5000` / `1.0000` | **`< 0.0001`** | `[-1.37, +2.05] pp` | `[-1.60, +2.51] pp` | **±5 pp 等价** |

- **锁定主裁决**：**`PRACTICAL_SUPERIORITY_RULED_OUT`**（联合优效 IUT `p_1s = 0.5000`，且双边 TOST 均在任务级拒绝 $|\Delta| \ge 5\text{ pp}$）。
- **端到端与效率对比（`N = 196`，含 `D2::V0_accept = 21/50 = 42.0%`）**：
  - 全量 E2E 单次抽样解决率：`A_STOP 17.35% ($0.00083)` → `A0 18.54% ($0.00105)` → `A2 19.05% ($0.00119)` → **`A3v3 19.22% ($0.00113)`**；
  - 对比 `A_STOP`（`8.90%`），`A3v3` 单次抽样均值净救回最多（`+5.33` 救回 / `-1.67` 回退 = `+3.67` 题 / **`+2.51 pp`**, `p_1s = 0.0696`）；
  - **效率硬实测**：`A3v3` 以 **少 `51.8%` 切片 token**（`520` vs `1,079`）、**低 `18.6%` 重试费**（`$0.175` vs `$0.215`）及 **少 `32.9%` 空补丁**（`49` vs `73`）达到与 Lexical 的 ±5 pp 等价。
- **描述性衰减观察**：Confirm-196 的 `att0` 基线仅 `17.35%`（`34/196`；Challenge 分层 `3/88 = 3.41%`，Non-Challenge `31/108 = 28.70%`），`121/146 (82.9%)` D1 题在采样中未观测到解决；且在 Non-Challenge（`n_D1 = 66, 198` 次抽样）中 `A3v3`（`41`）仅比 `A2`（`40`）多 `1` 次抽样。Dev 选择乐观与新提交分布漂移均与该衰减兼容（本设计不强行拆解二者各自占比）。

### 3.3 预注册 §4.2.4 30 题 `repo_search` 零先验辅助切片（`$0.1535`，`0` 报错，探索性闭环）

严格按事前冻结协议 [`stage3_aux_reposearch_protocol.md`](./plans/stage3_aux_reposearch_protocol.md)（`seed = 20261205`，盲抽 `requests=1, astropy=4, sqlfluff=8, sympy=17`，配对臂共用同一份冻结 `repo_search` 定位快照、定位失败计入分母、全量计入检索成本）执行，完整报告见 [`AUX_REPOSEARCH_REPORT.md`](./results/stage3_confirm/AUX_REPOSEARCH_REPORT.md)：

| Arm（`m = 22` D1 题，含 `4` 题定位失败） | 无条件 D1 均值 (`draws`) | 定位命中 (`n=18`) | 定位失手 (`n=4`) | 切片 Token | 全 30 题 E2E | 1× 总成本（含检索） | **`$/fix`** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A_STOP_keep_att0` | `9.09%` (`2/22`) | `11.1%` | `0.0%` | `0` | `16.67%` | `$0.00139` | `$0.00835` |
| `A0_cheap_stack` | `12.12%` (`8/66`) | `13.0%` | `8.3%` | `0` | `18.89%` | `$0.00177` | `$0.00937` |
| `A2_cheap_lexical` | `16.67%` (`11/66`) | `16.7%` | `16.7%` | `952` | `22.22%` | `$0.00186` | `$0.00838` |
| **`A3v3_scope_complete_stack`** | **`21.21%`** (`14/66`) | **`22.2%`** | `16.7%` | **`494` (`-48.1%`)** | **`25.56%`** | `$0.00178` | **`$0.00698`** |

- **定位与验证器复现**：零先验 `repo_search` 目标文件命中率 **`26/30 (86.7%)`**；冻结 `att0` 假发现率 **FDP = `62.5%`（`5/8`）**、FOR = `9.1%`。
- **探索性定位**：配对 `A3v3 vs A0 = +9.09 pp`（`4` 分歧题，`p_1s = 0.0625`, CI `[+1.5, +19.7] pp`），`A3v3 vs A2 = +4.55 pp`（`2` 分歧题，`p_1s = 0.2500`）。严守纪律：**本 30 题切片仅作为探索性线索与协议完整性闭环，不重开或推翻 G1 主裁决**。

### 3.4 Gate G2：验证器失真、零成本选择天花板与独立盲测探针实验（`$0.0958`，`0` 报错）

完整报告见 [`G2_FEASIBILITY_AND_POWER_AUDIT.md`](./results/stage3_confirm/G2_FEASIBILITY_AND_POWER_AUDIT.md) 与 [`G2_INDEPENDENT_PROBE_REPORT.md`](./results/stage3_confirm/G2_INDEPENDENT_PROBE_REPORT.md)。

1. **零 API 成本候选选择天花板与前瞻功效体检**：
   - 在 Confirm-196 上，以全任务正确交付率 $\Delta = \mathbb{E}[Y(P_1) - Y(P_0)]$ 为主终点，单一可部署候选池（`att0 + k=3` 单臂重试）的事后最优选择天花板仅 **`+1.53 pp`（`A3v3`, `+3/196` 题）**～**`+2.55 pp`（`A0`, `+5/196` 题）**；即使在 `A3v3_k3` 上按强现实假设（60% 天花板捕获、0.3 pp 回退 -> 净 `+0.62 pp`），80% 功效验证 $\Delta > 0$ 亦需 **`n = 1,966` 道**独立新题，验证 $\Delta > +1.0\text{ pp}$ 则**数学上不可行**。
   - 同时确认仅靠 D2 弃权无法提升全任务正确交付率（拒掉 FP 为 `0->0`，误杀 TP 为 `1->0`），仅当错交惩罚权重 $\lambda > 0.724 \cdot (\beta/\alpha)$ 时才具备风险敏感效用增益。
2. **独立盲测行为探针实验（`N = 155` 固定 `att0` 补丁：`55` Dev + `100` Confirm 无条件队列 `[全部 50 D2 + 盲抽 50 D1]`）**：
   - 严格屏蔽 `att0_patch` 与原 `repro_script`，仅凭公开 Issue + 原始 buggy 代码合成 `k = 2` 独立探针，经 2× 确定性失败 + 脚本错误过滤门禁（覆盖率 Dev `85.5% [47/55]`、Confirm `83.0% [83/100]`），在同一批固定补丁上直接与冻结检查配对对比：

| 队列与判定规则 | 覆盖子集 `n` | 冻结检查 `FDP / F1 / r` | 独立探针 `FDP / F1 / r` | D2 假通过拦截率 $\alpha$ | D2 真通过误杀率 $\beta$ | D2 门禁后 FDP | 全量配对 McNemar |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dev-55 (`strict` 2/2 全过)** | `47/55` | `21.4% / 0.550 / +0.305` | **`8.3% / 0.579 / +0.428`** | `66.7%` (`2/3`) | `45.5%` (`5/11`) | **`14.3%`** | `7 vs 5` (`p=0.774`) |
| **Dev-55 (`any_pass` 任一过)** | `47/55` | `21.4% / 0.550 / +0.305` | **`14.3% / 0.766 / +0.550`** | `33.3%` (`1/3`) | **`9.1%`** (`1/11`) | **`16.7%`** | `9 vs 2` (`p=0.065`) |
| **Confirm-100 (`strict` 2/2 全过)** | `83/100` | `52.4% / 0.606 / +0.417` | `50.0% / 0.400 / +0.227` | `51.7%` (`15/29`) | **`61.9%`** (`13/21`) | **`63.6%`** *(恶化!)* | `16 vs 14` (`p=0.856`) |
| **Confirm-100 (`any_pass` 任一过)** | `83/100` | `52.4% / 0.606 / +0.417` | `47.8% / 0.511 / +0.318` | `44.8%` (`13/29`) | **`47.6%`** (`10/21`) | **`59.3%`** *(恶化!)* | `15 vs 12` (`p=0.701`) |

- **核心科学启示**：廉价模型独立行为探针与上下文切片一样，呈现出鲜明的 **「Dev 强幻觉 vs 新鲜 2026 提交失效」** 分化——在问题描述规范的历史 Dev-55 上，独立探针（`any_pass`）几乎达到统计显著（`9:2, p=0.0654`, `F1 0.550 -> 0.766`）；但迁移至新鲜 2026 Confirm-100 后，探针对真通过的误杀率（`47.6%–61.9%`）反而高于对假通过的拦截率（`44.8%–51.7%`），直接实证了**弱规格下的廉价自验证认知天花板**。

---

## 四、顶会论文投稿定位与大创申报更新建议

### 4.1 顶会论文 Go / No-Go 定位（结合外部方法学评审）
- **ICSE / FSE（SE 实证与系统工程顶会）—— 当前即可 GO，证据链完全自洽**：
  - **推荐主线**：*从多目标进化与零先验检索的真实帕累托前沿出发，通过预注册封盲配对反事实实验（2026 全新提交）系统界定小模型重试上下文切片、非破坏性护栏与廉价自验证器的真实收益边界与失效机理*。
  - **最强学术卖点**：① 严格封盲预注册协议 + 完整配对快照回放账本 + 任务级 TOST 边际等价检验（直接示范如何识破 Dev 选择乐观与低功效伪确认）；② 跨越 Stage 1–3 的正/负双面实证（多目标等预算 2D 前沿 `+0.1002`、跨家族多跳检索 `+16～+40 pp`、深流 Guard v2 `-92.3% cf`、Scope-Complete `-51.8%` 切片 token 节省 vs Confirm-196 `PRACTICAL_SUPERIORITY_RULED_OUT` 与廉价独立探针在新鲜提交上的误杀失灵）。
- **NeurIPS / ICLR（通用 ML 方法顶会）**：不建议直接拿单一廉价模型/单仓主导的 G1/G2 阴性结果硬包装成通用 ML 算法论文；若面向 ML 顶会，后续需以强推理验证模型或跨仓库/跨语言大规模前瞻基准（`n ≥ 1,000+`）重构核心方法。

### 4.2 大创申报书更新要点（延续"七分亮剑、三分留白"）
- **亮剑部分（前期研究基础）**：总真题库已扩至 **295 道（含 196 道 2026 全新封盲原生真题）**，全库单测升至 **125 项**，累计真机评测超 **17,500 次**；新增 Stage 2 跨三模型/两家族脱路径零先验主表与 Stage 3 预注册封盲方法学闭环，科研规范度达到顶会审稿水准。
- **留白部分（立项后研究增量）**：① **高规格异构验证与语义契约校验**（直击本次 Confirm-100 暴露的 `58%–76%` 验证器假发现率与廉价探针 `48%–62%` 误杀瓶颈，立项引入强推理校验模型与 AST/执行轨迹差分一致性验证）；② **零先验不完整定位下的作用域补全扩容验证**（将本次 30 题 `repo_search` 辅助切片中 `+9.09 pp` / `$0.00698/fix` 的探索性线索，在更均衡跨仓大样本与 Docker 全量 SWE-bench 上完成严格预注册确认）。

---

## 五、全量归档文件与一键复现索引

| 模块 | 关键文档与报告 | 关键数据 / 脚本 |
| :--- | :--- | :--- |
| **Stage 1 & Phase 9** | [`docs/final_results_for_application.md`](./final_results_for_application.md)<br>[`docs/results/phase9_breakthroughs/phase9_final_report.md`](./results/phase9_breakthroughs/phase9_final_report.md) | [`frontier_coverage_report.json`](./results/phase9_breakthroughs/frontier_coverage_report.json)<br>[`phase9_stats_recheck.md`](./results/phase9_breakthroughs/phase9_stats_recheck.md) |
| **Stage 2 & Exp 14–22** | [`docs/results/FINAL_PUBLICATION_TABLES.md`](./results/FINAL_PUBLICATION_TABLES.md)<br>[`docs/results/README.md`](./results/README.md) | [`FINAL_PUBLICATION_TABLES.tex`](./results/FINAL_PUBLICATION_TABLES.tex)<br>[`scripts/build_final_publication_tables.py`](../scripts/build_final_publication_tables.py) |
| **Stage 3 预注册与 Dev 诊断** | [`docs/plans/stage3_prereg.md`](./plans/stage3_prereg.md)<br>[`docs/results/stage3_step2_diag/step2_diagnostic_report.md`](./results/stage3_step2_diag/step2_diagnostic_report.md) | [`scripts/run_stage3_snapshot_harvest.py`](../scripts/run_stage3_snapshot_harvest.py)<br>[`scripts/run_stage3_diagnostic.py`](../scripts/run_stage3_diagnostic.py)<br>[`scripts/run_stage3_policy_replay.py`](../scripts/run_stage3_policy_replay.py) |
| **Stage 3 Confirm-196 封盲确认** | [`docs/results/stage3_confirm/CONFIRM_FINAL_REPORT.md`](./results/stage3_confirm/CONFIRM_FINAL_REPORT.md)<br>[`docs/results/stage3_confirm/confirm_diagnostic_report.md`](./results/stage3_confirm/confirm_diagnostic_report.md)<br>[`docs/results/stage3_confirm/step3_policy_replay_report.md`](./results/stage3_confirm/step3_policy_replay_report.md) | [`confirm_diagnostic_summary.json`](./results/stage3_confirm/confirm_diagnostic_summary.json)<br>[`step3_policy_replay_summary.json`](./results/stage3_confirm/step3_policy_replay_summary.json)<br>[`confirm_task_arm_heatmap.svg`](./results/stage3_confirm/confirm_task_arm_heatmap.svg) |
| **Stage 3 §4.2.4 零先验 30 题辅助切片** | [`docs/plans/stage3_aux_reposearch_protocol.md`](./plans/stage3_aux_reposearch_protocol.md)<br>[`docs/results/stage3_confirm/AUX_REPOSEARCH_REPORT.md`](./results/stage3_confirm/AUX_REPOSEARCH_REPORT.md) | [`aux_reposearch_summary.json`](./results/stage3_confirm/aux_reposearch_summary.json)<br>[`scripts/run_stage3_aux_reposearch.py`](../scripts/run_stage3_aux_reposearch.py) |
| **Stage 3 Gate G2 天花板与独立探针** | [`docs/results/stage3_confirm/G2_FEASIBILITY_AND_POWER_AUDIT.md`](./results/stage3_confirm/G2_FEASIBILITY_AND_POWER_AUDIT.md)<br>[`docs/results/stage3_confirm/G2_INDEPENDENT_PROBE_REPORT.md`](./results/stage3_confirm/G2_INDEPENDENT_PROBE_REPORT.md) | [`g2_feasibility_audit.json`](./results/stage3_confirm/g2_feasibility_audit.json)<br>[`g2_probe_summary.json`](./results/stage3_confirm/g2_probe_summary.json)<br>[`scripts/audit_stage3_g2_feasibility.py`](../scripts/audit_stage3_g2_feasibility.py)<br>[`scripts/run_stage3_g2_probe_experiment.py`](../scripts/run_stage3_g2_probe_experiment.py) |
