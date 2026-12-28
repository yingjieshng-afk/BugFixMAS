# BugFixMAS 相关工作综述、多目标优化论证与八大外部论文基线实测对比报告（V1.4 完结版）

> **适用范围**：国家级大学生创新训练计划项目 `BugFixMAS` — ① 呈交指导教师（周尧副教授）的 V1.4 文献调研与外部论文基线实测专篇；② 对应协作手册 `docs/teammate_tasks/TEAMMATE_TASK_HANDBOOK.md` **Task 3** 标准交付文件（已同步提交至仓库 `docs/teammate_tasks/related_work_comparison.md`）。  
> **核验原则**：所列 18 篇代表性论文 `[1]–[18]` 均附真实发表年份、会议/期刊出处及官方开源链接；**累计完成 8 个具名顶会论文基线的同口径实测对标**（V1.3 实测 `Agentless` [4] / `SWE-agent` [2]；V1.4 新增零成本 `$0.00` API 实测 `BM25` [1] / `RepoGraph PPR` [8] / `RouteLLM` [18] / `FrugalGPT` [18] / `AFlow-MCTS` [11] / `EvoMAS-Scalar` [14]）。

---

## 一、研究现状上文：2024–2026 四大技术脉络综述（18 篇代表论文）

1. **固定流水线仓库级修复**：`AutoCodeRover` [3]（ISSTA 2024）与 `Agentless` [4]（FSE 2025）通过人工预设的 AST 符号检索或三阶段分层流水线实现较低标价修复，透明可控，但无法按预算弹性伸缩，且缺少容器内多轮执行纠偏闭环。
2. **容器交互式智能体与复现验证**：`SWE-agent` [2]（NeurIPS 2024）、`OpenHands` [5]（ICLR 2025）与 `RepairAgent` [6]（ICSE 2025）推进了交互接口与有限状态机约束；`SWT-Bench` [7]（NeurIPS 2024）证实复现测试过滤误补丁可将 `SWE-agent` 精度提升约 2 倍。然而现有系统普遍锁定单一重型配置。
3. **多文件跨依赖与仓库代码图定位**：相较 `SWE-bench` 原论文扁平词频检索 `BM25` [1]（ICLR 2024），`RepoGraph` [8]（ICLR 2025）、`LocAgent` [9]（ACL 2025）与 `CodexGraph` [10]（NAACL 2025）借助代码图或图数据库增强跨文件召回，但或依赖多轮 LLM 图查询/外部数据库，或未引入包级重导出穿透与历史共变信号。
4. **自动工作流搜索与成本感知路由**：`ADAS` [12]（ICLR 2025）、`AFlow` [11]（ICLR 2025 Oral）与 `AgentSquare` [13]（ICLR 2025）推进了工作流自动设计，主要面向数学、QA 或短代码基准。**特别区分 ICML 2026 两篇同名 `EvoMAS`**：Hu et al. [14]（`arXiv:2602.06511`, PMLR v306）在结构化配置空间用标量加权奖励演化（配合 `Claude-4.5-Sonnet` 在 Verified 达 `79.1%`）；Wei et al. [15] 则侧重启发式课程引导的通用工作流演化。路由侧 `FrugalGPT` / `RouteLLM` [18]（TMLR 2024 / ICLR 2025）、`MaAS` [16]（ICML 2025）与 `MasRouter` [17]（ACL 2025）主要面向查询级/通用基准。

> **为何不能直接跨论文抄排行榜分数？** 不同论文采用的基座模型代际（`Claude-4.5-Sonnet` / `GPT-4o` / `GPT-4` / `Claude 2` vs 本项目 `deepseek-v4.1-flash`）、联网隔离与计费口径迥异；唯有锁定同一基座模型、同一 `--network=none` 沙箱或同一离线冻结账本复现，才是严谨有效的学术对比。

---

## 二、从现状到立项：已有方法局限与显式多目标优化优势论证

### 2.1 现有方法的四大共性不足（重点：未做显式多目标优化的三大局限）

在系统梳理上述四条技术脉络后，现有工作面向真实软件仓库落地仍存在**四大结构性不足**，其中**前三项均根源于“未做显式多目标优化或成本目标失真”**：

1. **局限一（单目标或固定标量加权漏失非凸帕累托膝点与低预算可行解）**：
   - 如 `AFlow` [11]（单目标精度 UCT）、`ADAS` [12] 与 `EvoMAS-Scalar` [14]（固定权重合并指标、Token 与延迟），本质上都在寻找单一标量峰顶。一旦成本—修复率前沿呈**非凸阶梯形态**，线性加权 `R = acc − λ·cost` 在几何上只能接触凸包顶点，会系统性丢弃低/中预算下的“高性价比膝点”。
   - **实证印证**：在 `Stage 1 Holdout-35` 真机等预算实验中，`Scalar Top-3` 有 **2/3 随机种子在低预算档（`≤ $0.0005/题`）覆盖率直接跌至 `0.0%`**（平均仅 `10.48%`），中预算档（`≤ $0.0012/题`）仅 `23.81%`（`All-Archive` 为 `36.19%`）；在 V1.4 `Suite C` 5-Seed 等预算对比中，即使 `AFlow-MCTS` 与 `EvoMAS K=3` 达到略高的单点修复率代理（`75.00%` vs `73.89%`），其整体 2D 超体积 HV 仍被显著压缩（`0.5278 / 0.5284` vs `0.5521`，`5/5` 种子全负，Cliff's `δ = +1.0`）。
2. **局限二（先验静态权重与云端前缀缓存实付账单严重失配）**：
   - 现有方法多在搜索前按“名义标价 Token”预设惩罚系数，但现代云端推理服务普遍实施**前缀缓存（Prompt Cache）阶梯折价**。角色拆分过细的多智能体流水线频繁切换系统提示词反而破坏缓存，导致名义原价（`raw`）与实付账单（`billed`）的排序发生**反转**。
   - **实证印证**：`Clean-255` 上 `Build2` 原价 `$0.01686` 是 `Agentless` `$0.00642` 的 `2.6×`，但因 `deepseek-v4.1-flash` 热轮实测缓存命中率高达 **`97.1%`（省费 `74.48%`）**，实付仅 `$0.00524` 基本持平而修复率高 `+10.59 pp`；Phase 2B 中按 `raw_usd` 熔断误杀了 **`63.3% (19/30)`** 多文件轨迹，切换至 `billed_usd` 后误杀归零（`0/30`）。
3. **局限三（小样本离散同分退化与无契约结构交叉崩溃）**：
   - 真实仓库 Docker 单测成本高昂，每代只能评估小样本题目，二元通过率容易产生大量并列 `0` 分个体，导致单目标或纯标量搜索陷入平台期或盲目保留极简废流；同时，缺乏类型/端口契约与唯一写锁约束的自由重组会产生大量非法 DAG。
   - **实证印证**：`Patch #1`（`N=500` 配对 / `1,000` 子代）实测表明，裸随机子图交叉双子代合法率仅 **`14.40%`**，即便预先限制同类型匹配的裸交叉也仅有 **`40.80%`**（`454/1,000` 非法逃逸）。
4. **局限四（跨文件静态图缺失重导出/共变且查询级路由缺少沙箱执行状态信号）**：
   - 静态代码图方法（如 `RepoGraph` [8]）未处理 Python 包级 `__init__.py` 重导出穿透及 `<= base_commit` 零泄漏历史共变，而纯执行前查询级路由（如 `RouteLLM` / `FrugalGPT` [18]、`MasRouter` [17]）缺乏“空补丁 / 非正常结束”等廉价沙箱执行反馈门控，在跨未见代码仓库（12 仓 LORO）上易产生泛化退化。

### 2.2 本项目核心区别与显式多目标优化的三大潜在好处

针对上述四项局限，**BugFixMAS** 将**“显式 2D NSGA-II（修复率 ↑ × 实付成本 ↓，配合 `progress_score` 字典序决胜）+ 安全子图契约（Single-`WRITE_REPO`）+ 真实前缀缓存账本 + 沙箱执行反馈两阶段级联（`PE1_Cascade`）+ 跨文件 AST v2 检索”**有机耦合，带来显式多目标优化特有的**三大潜在好处**：

1. **一次等预算搜索同时交付低/中/高多档预算方案，免重调权重重搜**：部署方只需根据当下预算上限直接查前沿挑流，而无需为每个预算档位重新设定 `λ` 跑一整轮搜索（`Holdout-35` 中预算 `48.57%` vs `Scalar All-Archive 36.19%` / `Top-3 23.81%`，且低预算 `≤ $0.0005` 仍稳定保持 `28.57%` 覆盖）。
2. **天然保留异构互补工作流档案，支撑跨仓按需级联与容错救援**：单目标进化最终坍缩到单一最优架构，而 Pareto 档案同时保留轻量与重型异构候选，为 `PE1_Cascade` 级联升级提供互补池（`Clean-255` 内部 4 臂并集 Oracle 上限 **`58.04%`**、全 6 臂达 **`62.35%`**，显著高于任何单一静态臂 `50.59%`）。
3. **对计费与缓存体制变化具备事后免重搜稳健性，且搜索开销快速摊销**：保留全前沿后，当 API 定价或缓存命中率变化时可直接按新账单重排序而不必重跑昂贵进化；`Pillar 3` 实测单种子完整离线搜索仅 **`$0.5016`**，相对于 `B4` / `B5` / 旗舰 `qwen-max` 三阶段分别只需部署 **`209` / `118` / `54` 题**即可盈亏平衡回本（部署 500 题净省 `$0.70–$4.21`）。

---

## 三、实证闭环支撑：V1.4 新增六大具名外部论文基线实测结果（`$0.00` API）

### 3.x V1.4 新增零成本外部论文基线实测闭环（Suite A / B / C，`$0.00` API）

为彻底回应“是否包含具体论文基线”并验证上述多目标论证，V1.4 在不改动 `src/` 与 `schema.py` 的前提下，于本地离线环境新增完成 **6 个具名顶会论文基线**的严格零泄漏复现（叠加 V1.3 已实测的 `Agentless` [4] 与 `SWE-agent` [2]，累计覆盖 **8 个具名论文基线**）：

#### （A）Suite A：RQ2 多文件缺陷定位盲测（`Clean-46`，`N=46`，`71` 个次要金标文件）

在 10 仓精确 `<base_commit>` 快照（`46/46` 全部缓存并验证 `PathLexical` `0/46` 差异复现）上对比：

| 定位方法 | 论文来源 | `Recall@3` | `Recall@5` | 任务命中 `Any@3` | 全覆盖 `Full@3` | 全覆盖 `Full@5` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `SingleFile_Flat` | 单文件下界 | `0.00%` | `0.00%` | `0/46` (0.0%) | `0/46` | `0/46` |
| `PathLexical_Baseline` | Phase 2A 内部词法基线 | `16.90%` (`12/71`) | `22.54%` (`16/71`) | `11/46` (23.9%) | `8/46` | `9/46` |
| **`SWE-bench_BM25`** | **ICLR 2024 [1]** | **`40.85%` (`29/71`)** | **`56.34%` (`40/71`)** | `23/46` (50.0%) | **`18/46`** | **`23/46`** |
| **`RepoGraph_PPR`** | **ICLR 2025 [8]** | `26.76%` (`19/71`) | `39.44%` (`28/71`) | `19/46` (41.3%) | `11/46` | `14/46` |
| `CrossFile_AST_v1` | 本项目 V1 | `35.21%` (`25/71`) | `46.48%` (`33/71`) | `24/46` (52.2%) | `13/46` | `15/46` |
| **`CrossFile_AST_v2`** | **本项目 V2** | **`38.03%` (`27/71`)** | `47.89%` (`34/71`) | **`24/46` (52.2%)** | `14/46` | `16/46` |

- **诚实科研发现**：`AST v2` 明确领先词法基线（`Any@3 16:3, p=0.0044`）以及纯定义-引用图 `RepoGraph_PPR` [8]（`R@3 +11.27 pp`，文件级 `14:6, p=0.1153`，任务级 `9:4, p=0.2668`）。同时必须如实披露：基于**全仓库生产 `.py` 正文词频**的标准 `SWE-bench_BM25` [1] 在次要文件 `Recall@3`（`40.85%` vs `38.03%`）与 `Recall@5`（`56.34%` vs `47.89%`）上略高于 `AST v2`，而 `AST v2` 在任务级 `Any@3` 略优（`24/46` vs `23/46`）。**配对检验 `Any@3 = 12:11`（文件级 `Hit@3 = 15:17`）揭示了结构图+历史共变与全文 BM25 的极强正交互补性**，下一步将直接构建零 API 的 `BM25 + AST v2` 混合排序器。

#### （B）Suite B：RQ1 跨仓库路由与级联（`Clean-255`，12 仓严格 LORO）

> 成本口径透明披露：`217/255` 非升级 `Build2` 与 `10/255` 非升级 `B4` 使用冻结 Phase 1 精确逐题 `billed_usd`，其余轨迹回退使用 Phase 1 同臂均值 `billed_usd`（结果源自 `external_baselines_summary.json`）。

| 策略 / 论文方法 | 修复数 (`N=255`) | 微平均修复率 (12仓聚类 95% CI) | 12仓宏平均 | 单题 `billed` | 升级/强臂率 | vs `StaticBest` (`p`) | vs `PE1` (`p`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `External_Agentless` [4] *(冻结)* | `102/255` | `40.00%` `[26.72, 46.69]` | `35.34%` | `$0.00468` | — | — | — |
| `External_SWE-agent` [2] *(冻结)* | `110/255` | `43.14%` `[24.74, 51.50]` | `33.47%` | `$0.01336` | — | — | — |
| `StaticBest_Fold` *(冻结)* | `129/255` | `50.59%` `[33.79, 58.06]` | `38.30%` | `$0.00524` | — | — | — |
| `ModeA_PreExec` *(冻结)* | `124/255` | `48.63%` `[30.00, 58.61]` | `34.29%` | `$0.00516` | — | — | — |
| **`ModeB_Internal4 / PE1_Cascade`** *(冻结)* | **`133/255`** | **`52.16%`** `[35.00, 59.89]` | **`39.21%`** | **`$0.00618`** | `14.9%` | — | — |
| `RouteLLM_PrefLR_B4_vs_Build2` [18] | `119/255` | `46.67%` `[29.58, 55.40]` | `34.42%` | `$0.00478` | 强臂 `89.8%` | `0:10` (`p=0.0020`) | `1:15` (**`p=0.0005`**) |
| `RouteLLM_PrefLR_Build2_vs_NSGA2` [18] | `128/255` | `50.20%` `[32.35, 58.13]` | `35.77%` | `$0.00516` | 强臂 `17.6%` | `2:3` (`p=1.0000`) | `1:6` (`p=0.1250`) |
| `FrugalGPT_Cascade_B4_to_Build2` [18] | `122/255` | `47.84%` `[33.85, 54.32]` | `37.78%` | `$0.00577` | `83.1%` | `0:7` (`p=0.0156`) | `2:13` (**`p=0.0074`**) |
| `FrugalGPT_Cascade_Build2_to_NSGA2` (15%对齐) [18] | `128/255` | `50.20%` `[31.82, 57.97]` | `34.43%` | `$0.00623` | `20.4%` | `4:5` (`p=1.0000`) | `3:8` (`p=0.2266`) |

- **结论**：基于执行失败信号（`empty_patch` / 非正常 `finish`）的 `PE1_Cascade` 在 12 仓 LORO 上全面超越 4 组经典论文路由/级联基线，其中相对 `RouteLLM(B4/B2)` 与 `FrugalGPT(B4→B2)` 统计高度显著（`p=0.0005` 与 `p=0.0074`），相对预算对齐的 `FrugalGPT(B2→NSGA2)` 多修好 `5` 题且单题实付反而略低（`$0.00618` vs `$0.00623`）。

#### （C）Suite C：5-Seed 等预算工作流搜索对比（`AFlow-MCTS` [11] & `EvoMAS-Scalar` [14]）

> 诚实边界说明：以下 5-Seed（`[42, 101, 202, 303, 404]`）在精确相同 `56.0` 候选评估次数下基于 Clean-255 经验标定离线代理评估器完成（`$0.00` API），须与 **`Stage 1 Holdout-35` 真机等预算 LLM 实测结果**联合解读（真机下 `NSGA-II HV = 0.4511 ± 0.0438` vs `Scalar All-Archive 0.3803 ± 0.0233` vs `Scalar Top-3 0.3509 ± 0.0272` vs `Static-4 0.3480`；同时如实披露常规 35 题集上 `Group D` 属性交叉 HV 为 `0.4607`，与子图交叉无统计显著差异，子图交叉的硬优势体现在 `Patch #1` 的 `100%` 合法率与 `62.80%` 有效交换率）。

| 搜索算法 | 2D Hypervolume (`mean ± SD`) | 中位数 `[min, max]` | 最优修复率代理 | 平均前沿规模 | 平均评估次数 | vs `NSGA-II` (Cliff's δ / Wilcoxon `p`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Full_NSGA2_Subgraph_Guided`** | **`0.5521 ± 0.0083`** | `0.5516` `[0.5392, 0.5617]` | `73.89% ± 2.49%` | `4.0` | `56.0` | 基准 |
| `AFlow_MCTS_SingleObj` [11] | `0.5278 ± 0.0001` | `0.5279` `[0.5277, 0.5279]` | **`75.00% ± 0.00%`** | `4.8` | `56.0` | `Δ=-0.0242` (`δ=+1.00`, `p=0.0625`) |
| `EvoMAS_Scalar_SingleWeight` [14] | `0.5103 ± 0.0236` | `0.5267` `[0.4840, 0.5279]` | `70.56% ± 6.09%` | `4.6` | `56.0` | `Δ=-0.0418` (`δ=+1.00`, `p=0.0625`) |
| `EvoMAS_Scalar_MultiWeight_K3` [14] | `0.5284 ± 0.0011` | `0.5279` `[0.5279, 0.5304]` | **`75.00% ± 0.00%`** | `5.0` | `56.0` | `Δ=-0.0237` (`δ=+1.00`, `p=0.0625`) |

- **注**：在样本量 `n = 5` 个随机种子下，`Wilcoxon` 双侧精确检验的数学最小可达 `p` 值即为 `2/2^5 = 0.0625`；`NSGA-II` 在全部 `5/5` 种子上一致战胜三个外部搜索基线（`Cliff's δ = +1.00`）。尤为关键的是，`AFlow` 与 `EvoMAS K=3` 虽摸到了略高的单点修复率（`75.00%`），却因单目标/固定权重坍缩丢掉了低成本帕累托前沿覆盖区域，**精准印证了“研究现状 → 单目标/标量化局限 → 显式多目标覆盖优势”的理论逻辑**。

---

## 四、18 篇代表方法与 `BugFixMAS` 多维横向对比总表

| 编号 | 方法名称 | 类别 | 发表年份与会议/期刊 | 是否多目标优化 | 真实Token与前缀缓存成本建模 | 跨仓库动态路由/级联 | 多文件跨依赖处理机制 | 评测基准与公开修复率（含原论文基座模型） | 官方开源地址与本项目同源对标状态 |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [1] | SWE-bench (BM25 Baseline) | 多文件/仓库级基准与词法检索定位 | 2024 · ICLR 2024 | 否 | 否 | 否 | 全文 Okapi BM25 文件级检索（无跨文件 AST 调用链与历史共变） | 原论文 Full 1.96% (Claude 2+BM25)；V1.4 Clean-46 同口径实测：Recall@3=40.85% (29/71)，Recall@5=56.34% (40/71)，Any@3=23/46 | 论文：https://arxiv.org/abs/2310.06770<br>代码：https://github.com/SWE-bench/SWE-bench<br>状态：已完成 V1.4 Suite A 实测（全文召回率高且与 AST v2 强互补：Any@3 12:11） |
| [2] | SWE-agent | 容器交互式修复流程 | 2024 · NeurIPS 2024 | 否（单目标解决率） | 仅设单题固定成本上限，未建模前缀缓存折扣反转 | 否（单一静态重型交互配置） | 支持容器内自由浏览与多文件编辑，无静态跨文件 AST 预召回 | 原论文 Lite 18.00% (GPT-4 Turbo)；本项目 Clean-255 同模型 (deepseek-v4.1-flash) 断网实测：43.14% (110/255)，实付 $0.01336/题 | 论文：https://arxiv.org/abs/2405.15793<br>代码：https://github.com/SWE-agent/SWE-agent<br>状态：已完成 V1.3 表 3.1 同源同控实测（PE1 较其 +9.02 pp、实付降本 53.7%） |
| [3] | AutoCodeRover | 固定/两阶段结构化检索修复 | 2024 · ISSTA 2024 | 否 | 报告单题均价约 $0.43，未建模前缀缓存阶梯计费 | 否 | 基于 AST 类/函数签名分层搜索，未融合历史演化共变与 __init__.py 重导出穿透 | SWE-bench Lite 19.00%（配合 SBFL 达 22.33%–30.67%，GPT-4） | 论文：https://arxiv.org/abs/2404.05427<br>代码：https://github.com/nus-apr/auto-code-rover<br>状态：文献对标（AST 符号检索先驱，凸显本项目 AST v2 增量） |
| [4] | Agentless | 固定无智能体三阶段流水线 | 2025 · FSE 2025 | 否（固定低成本流水线） | 报告单题标价 $0.34–$0.70，无缓存感知动态熔断 | 否 | 分层定位（文件→类/函数→编辑行）+ 多采样投票，无跨文件符号图穿透与交互试错 | 原论文 Lite 27.33%–32.00% (GPT-4o)；本项目 Clean-255 同模型 (deepseek-v4.1-flash) 断网实测 (MV10)：40.00% (102/255)，实付 $0.00468/题，回归率 18.04% | 论文：https://arxiv.org/abs/2407.01489<br>代码：https://github.com/OpenAutoCoder/Agentless<br>状态：已完成 V1.3 表 3.1 同源同控实测（Build2 实付持平、修复率 +10.59 pp、回归率 6.27%） |
| [5] | OpenHands (OpenDevin) | 通用容器交互式智能体平台 | 2025 · ICLR 2025 | 否 | 否（重型多轮 Bash/CodeAct 交互，Token 开销高） | 否 | 支持容器内多文件读写，无专门跨文件静态图谱召回 | SWE-bench Lite 26.0%+ (CodeActAgent w/ Claude-3.5-Sonnet / GPT-4o) | 论文：https://arxiv.org/abs/2407.16741<br>代码：https://github.com/All-Hands-AI/OpenHands<br>状态：文献对标（重型容器平台代表，对比凸显轻量约束主干性价比） |
| [6] | RepairAgent | 有限状态机约束的测试反馈修复 | 2025 · ICSE 2025 | 否 | 报告单 Bug 约 $0.14 (GPT-3.5)，无缓存计费建模 | 否 | 主要面向 Defects4J 单文件/单模块 Java 缺陷 | Defects4J (835 bugs) 修复 164 个缺陷 | 论文：https://arxiv.org/abs/2403.17134<br>代码：论文配套开源产物（Defects4J 环境）<br>状态：文献对标（支撑本项目有向无环图 DAG 阶段约束设计） |
| [7] | SWT-Bench | 复现测试生成与补丁过滤 | 2024 · NeurIPS 2024 | 否 | 否 | 否 | 聚焦 Issue→复现单测生成（F2P）与补丁精度过滤 | 将 SWE-agent 补丁筛选精度提升约 2×（SWE-bench Lite 复现基准） | 论文：https://arxiv.org/abs/2406.12952<br>代码：https://github.com/logic-star-ai/swt-bench<br>状态：文献对标（支撑改前必败复现验证 + Select@3 零泄漏补丁选择） |
| [8] | RepoGraph | 多文件/仓库级代码图结构检索 | 2025 · ICLR 2025 | 否 | 否 | 否 | 构建定义-引用与导入代码图并运行 Personalized PageRank（不含重导出穿透与历史共变） | 原论文结合 Agentless 达 29.67% (GPT-4o)；V1.4 Clean-46 同口径 PPR 实测：Recall@3=26.76% (19/71)，Recall@5=39.44% (28/71)，Any@3=19/46 | 论文：https://arxiv.org/abs/2410.14684<br>代码：https://github.com/ozyyshr/RepoGraph<br>状态：已完成 V1.4 Suite A 实测（AST v2 较其 R@3 +11.27 pp、Any@3 9:4 p=0.2668） |
| [9] | LocAgent | 异构代码图引导的多跳缺陷定位智能体 | 2025 · ACL 2025 | 否 | 借助轻量微调模型降本，未建模前缀缓存 | 否 | 构建导入/调用/继承有向异构图支持多跳符号导航 | SWE-bench Lite 文件级定位 Acc@5 达 ~92% | 论文：https://arxiv.org/abs/2503.09089<br>代码：https://github.com/gersteinlab/LocAgent<br>状态：文献对标（需多轮 Agent 图查询；本项目 AST v2 零 API 静态索引仅 93.8s） |
| [10] | CodexGraph | 图数据库（Cypher 查询）跨文件代码检索 | 2025 · NAACL 2025 | 否 | 否 | 否 | 基于 Neo4j 图数据库由 LLM 编写 Cypher 查询跨文件上下文 | CrossCodeEval / SWE-bench / EvoCodeBench 多任务增强 | 论文：https://arxiv.org/abs/2408.03910<br>代码：https://github.com/modelscope/CodexGraph<br>状态：文献对标（需外部图数据库；本项目 AST v2 轻量零依赖） |
| [11] | AFlow | 自动工作流搜索（MCTS 代码化工作流） | 2025 · ICLR 2025 (Oral) | 否（单目标精度驱动 UCT，无显式 Pareto 前沿） | 统计 API 标价，未建模前缀缓存反转与缓存感知熔断 | 否（每数据集搜单一静态工作流） | 否（评测 HumanEval/MBPP/MATH/QA，无仓库级并发写锁） | 原论文 6 基准平均 +5.7%；V1.4 Suite C 5-Seed 等预算实测 (56 calls)：HV=0.5278±0.0001，bestPR=75.00% | 论文：https://arxiv.org/abs/2410.10762<br>代码：https://github.com/FoundationAgents/AFlow<br>状态：已完成 V1.4 Suite C 代理等预算实测（单点最优高 +1.11 pp，但前沿覆盖 HV 低 0.0242，δ=+1.0） |
| [12] | ADAS | 自动工作流搜索（元智能体自由 Python 代码进化） | 2025 · ICLR 2025 | 否（单目标准确率） | 否 | 否 | 否（面向 ARC/MGSM/MMLU/DROP） | 多推理基准优于手工 Agent，自由生成代码易运行期崩溃 | 论文：https://arxiv.org/abs/2408.08435<br>代码：https://github.com/ShengranHu/ADAS<br>状态：文献对标（反证仓库级修复需受契约约束与 100% 合法子图算子） |
| [13] | AgentSquare | 模块化智能体空间自动搜索 | 2025 · ICLR 2025 | 否（性能预测器加速单目标搜索） | 减少搜索次数，无前缀缓存账单建模 | 否 | 否（固定单 Agent 四模块，评测 WebShop/ALFWorld） | 6 个决策/Web 任务平均相对提升 17.2% | 论文：https://arxiv.org/abs/2410.06153<br>代码：https://github.com/tsinghua-fib-lab/AgentSquare<br>状态：文献对标（未解决多节点 DAG 子图移植与唯一写锁隔离） |
| [14] | EvoMAS (Hu et al.) | 结构化配置空间多智能体进化 | 2026 · ICML 2026 (PMLR v306) | 标量加权奖励（单/固定权重合并精度与成本，非显式 Pareto） | 计入 Token 惩罚，未揭示前缀缓存成本排序反转 | 经验记忆池复用，无严格 12 仓 LORO 两阶段故障级联 | 依托 SWE-Agent 执行，无静态唯一写锁子图交叉与 AST+共变 | 原论文 Verified 79.1% (Claude-4.5-Sonnet)；V1.4 Suite C 等预算实测：单权重 HV=0.5103±0.0236 (bestPR=70.56%)；K=3 多权重 HV=0.5284±0.0011 (bestPR=75.00%) | 论文：https://arxiv.org/abs/2602.06511<br>代码：https://github.com/amazon-science/EvoMAS<br>状态：已完成 V1.4 Suite C 实测（NSGA-II HV 分别高 +0.0418 / +0.0237，5/5 种子全胜） |
| [15] | EvoMAS (Wei et al.) | 启发式课程引导的多智能体工作流进化 | 2026 · ICML 2026 | 否（角色级演化 + 课程难度缩放） | 否 | 否 | 否（通用推理与工作流任务，无 Docker 代码隔离评测） | 通用推理与多智能体基准提升 | 论文：ICML 2026 Proceedings<br>代码：作者开源实现<br>状态：文献辨析（明确区分 ICML 2026 两篇同名 EvoMAS 论文） |
| [16] | MaAS | 概率超网按题动态采样工作流 | 2025 · ICML 2025 | 成本惩罚联合优化 | 统计推理 Token（省 55%–94%），未建模云端前缀缓存实付反转 | 按查询动态采样子网（需训练连续超网），无跨仓 LORO 验证 | 否（评测 GSM8K/MATH/HumanEval） | HumanEval / MATH 以 6%–45% Token 成本超静态自动工作流 | 论文：https://arxiv.org/abs/2502.04180<br>代码：https://github.com/bingreeky/MaAS<br>状态：文献对标（本项目 PE1 零 LLM 路由开销、小样本跨仓更稳） |
| [17] | MasRouter | 多智能体协作模式与模型级联路由 | 2025 · ACL 2025 | 成本–性能权衡路由 | 计入 API Token 单价，未考虑前缀缓存折后账单反转 | 变分级联控制器决定拓扑/角色/模型，未跨未见仓库 LORO 验证 | 否（MBPP/HumanEval/MMLU/GSM8K） | HumanEval / MMLU 等降本最高 ~50% 且保准确率 | 论文：https://arxiv.org/abs/2502.11133<br>代码：https://github.com/yanweiyue/MasRouter<br>状态：文献对标（印证纯执行前路由易过拟合而执行反馈级联更稳） |
| [18] | FrugalGPT & RouteLLM | 经典大模型成本级联与偏好路由基线 | 2024 · TMLR 2024 / 2025 · ICLR 2025 | 成本–质量权衡曲线 | 按单轮 API 标价核算，无多轮 Agent 前缀缓存与工具轨迹熔断 | 单轮 Query 级联/偏好路由，无沙箱执行状态（empty_patch）门控 | 否 | V1.4 Clean-255 12仓 LORO 实测：RouteLLM(B4/B2)=119/255 (46.67%)；FrugalGPT(B4→B2)=122/255 (47.84%)；RouteLLM/FrugalGPT(B2/NSGA2) 均 128/255 (50.20%) | 论文：https://arxiv.org/abs/2305.05176 ；https://arxiv.org/abs/2406.18665<br>代码：https://github.com/lm-sys/RouteLLM<br>状态：已完成 V1.4 Suite B 实测（PE1 133/255 全面领先，较 B4/B2 显著 p=0.0005 / 0.0074） |
| Ours | BugFixMAS (本项目 V1.4) | 显式双目标进化 + 跨仓级联 + 跨文件定位 | 2026 · 大创 V1.4 完结版 | 是（显式 2D NSGA-II：修复率 ↑ × 实付成本 ↓ + 进展分决胜） | 是（逐调用真实前缀缓存账本 + 缓存感知实付熔断，截断率 63.3%→0%） | 是（严格 12 仓 LORO 两阶段故障门控级联 PE1_Cascade & Fresh-50×3 验证） | 是（AST v2 调用链 + __init__.py 重导出穿透 + ≤base_commit 共变 + 单写者隔离 100% 合法交叉） | Clean-255 (deepseek-v4.1-flash 断网)：Build2 50.59% @ $0.00524，PE1 52.16% @ $0.00618；Fresh-50×3：51.33% vs 46.67% (+4.67 pp)；Holdout-35 真机 HV 0.4511 vs 0.3803/0.3509；Suite C HV=0.5521±0.0083；Clean-46 AST v2 R@3=38.03% / Any@3=24/46 | 仓库：https://github.com/yingjieshng-afk/BugFixMAS<br>状态：已完成 8 个具名顶会论文基线同口径实测对标（新增 Suite A/B/C API 费用 $0.00） |

---

## 五、V1.4 八大具名论文基线同口径实测对标总览

| 对应模块/实验 | 已实测具名论文基线 | 评测口径与完成状态 | 核心实测结果与诚实发现 | 状态与新增费用 |
| :--- | :--- | :--- | :--- | :---: |
| 表 3.1<br>Clean-255 端到端缺陷修复（RQ1） | External_Agentless (MV10) [4]（FSE 2025）<br>External_SWE-agent [2]（NeurIPS 2024） | 已于 V1.3 完成同模型（deepseek-v4.1-flash）+ --network=none 官方 Docker 实测 | PE1 达 52.16% @ $0.00618（较 Agentless +12.16 pp、较 SWE-agent +9.02 pp 且实付降本 53.7%） | 已完成<br>（V1.3 冻结） |
| Suite B（表 3.1 / 3.2）<br>跨仓级联路由（RQ1，12 仓 LORO） | RouteLLM PrefLR [18]（ICLR 2025）<br>FrugalGPT Cascade [18]（TMLR 2024） | 已于 V1.4 完成冻结 6 臂账本 + 零泄漏公开特征 12 仓严格 LORO 重放（4 组配置） | RouteLLM(B4/B2) 46.67% (p=0.0005 vs PE1)；FrugalGPT(B4→B2) 47.84% (p=0.0074 vs PE1)；预算对齐 B2→NSGA2 均 50.20% ($0.00623 vs PE1 $0.00618) | 已完成<br>（$0.00 API） |
| Suite A（表 3.3）<br>多文件缺陷定位 Clean-46（RQ2） | SWE-bench BM25 [1]（ICLR 2024）<br>RepoGraph PPR [8]（ICLR 2025） | 已于 V1.4 在 46/46 精确 <base_commit> 快照上完成实测（PathLexical 0/46 差异核验） | AST v2 R@3=38.03% / Any@3=24/46，胜 RepoGraph (26.76% / 19/46, +11.27 pp)；诚实发现全文 BM25 R@3=40.85% / R@5=56.34%（Any@3 23/46）且与 AST v2 互补 (12:11) | 已完成<br>（$0.00 API） |
| Suite C（3.6 节 + Stage 1）<br>工作流进化搜索（5-Seed 等预算） | AFlow-MCTS [11]（ICLR 2025 Oral）<br>EvoMAS-Scalar [14]（ICML 2026，单权重 & K=3） | 已于 V1.4 在精确 56.0 eval_calls/种子下完成 5-Seed 对比，并联合 Holdout-35 真机结果互证 | NSGA-II HV=0.5521±0.0083 5/5 全胜 AFlow (0.5278) 与 EvoMAS 单权重/K=3 (0.5103/0.5284, δ=+1.0, p=0.0625)；真机 Holdout-35 HV=0.4511 vs 0.3803/0.3509 | 已完成<br>（$0.00 API） |

---

## 六、规范参考文献（References `[1]–[18]`）

[1] Jimenez C E, Yang J, Wettig A, et al. SWE-bench: Can Language Models Resolve Real-World GitHub Issues?[C]//International Conference on Learning Representations (ICLR). 2024. https://arxiv.org/abs/2310.06770 (Code: https://github.com/SWE-bench/SWE-bench)

[2] Yang J, Jimenez C E, Wettig A, et al. SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering[C]//Advances in Neural Information Processing Systems (NeurIPS). 2024. https://arxiv.org/abs/2405.15793 (Code: https://github.com/SWE-agent/SWE-agent)

[3] Zhang Y, Ruan H, Fan Z, Roychoudhury A. AutoCodeRover: Autonomous Program Improvement[C]//Proceedings of the 33rd ACM SIGSOFT International Symposium on Software Testing and Analysis (ISSTA). 2024. https://arxiv.org/abs/2404.05427 (Code: https://github.com/nus-apr/auto-code-rover)

[4] Xia C S, Deng Y, Dunn S, Zhang L. Agentless: Demystifying LLM-based Software Engineering Agents[C]//Proceedings of the ACM on Software Engineering (FSE). 2025. https://arxiv.org/abs/2407.01489 (Code: https://github.com/OpenAutoCoder/Agentless)

[5] Wang X, Li B, Song Y, et al. OpenHands: An Open Platform for AI Software Developers as Generalist Agents[C]//International Conference on Learning Representations (ICLR). 2025. https://arxiv.org/abs/2407.16741 (Code: https://github.com/All-Hands-AI/OpenHands)

[6] Bouzenia I, Devanbu P, Pradel M. RepairAgent: An Autonomous, LLM-Based Agent for Program Repair[C]//IEEE/ACM International Conference on Software Engineering (ICSE). 2025. https://arxiv.org/abs/2403.17134

[7] Mündler N, Müller M N, He J, Vechev M. SWT-Bench: Testing and Validating Real-World Bug-Fixes with Code Agents[C]//Advances in Neural Information Processing Systems (NeurIPS). 2024. https://arxiv.org/abs/2406.12952 (Code: https://github.com/logic-star-ai/swt-bench)

[8] Ouyang S, Yu W, Ma K, et al. RepoGraph: Enhancing AI Software Engineering with Repository-level Code Graph[C]//International Conference on Learning Representations (ICLR). 2025. https://arxiv.org/abs/2410.14684 (Code: https://github.com/ozyyshr/RepoGraph)

[9] Chen Z, Tang X, Ma X, et al. LocAgent: Graph-Guided LLM Agents for Code Localization[C]//Annual Meeting of the Association for Computational Linguistics (ACL). 2025. https://arxiv.org/abs/2503.09089 (Code: https://github.com/gersteinlab/LocAgent)

[10] Liu X, Lan B, Hu Z, et al. CodexGraph: Bridging Large Language Models and Code Repositories via Code Graph Databases[C]//Annual Conference of the Nations of the Americas Chapter of the Association for Computational Linguistics (NAACL). 2025. https://arxiv.org/abs/2408.03910 (Code: https://github.com/modelscope/CodexGraph)

[11] Zhang J, Xiang J, Yu Z, et al. AFlow: Automating Agentic Workflow Generation[C]//International Conference on Learning Representations (ICLR, Oral). 2025. https://arxiv.org/abs/2410.10762 (Code: https://github.com/FoundationAgents/AFlow)

[12] Hu S, Lu C, Clune J. Automated Design of Agentic Systems[C]//International Conference on Learning Representations (ICLR). 2025. https://arxiv.org/abs/2408.08435 (Code: https://github.com/ShengranHu/ADAS)

[13] Shang Y, Li Y, Zhao K, et al. AgentSquare: Automatic LLM Agent Search in Modular Design Space[C]//International Conference on Learning Representations (ICLR). 2025. https://arxiv.org/abs/2410.06153 (Code: https://github.com/tsinghua-fib-lab/AgentSquare)

[14] Hu Y, Zhang Y, Trager M, et al. EvoMAS: Evolutionary Generation of Multi-Agent Systems[C]//Proceedings of the 43rd International Conference on Machine Learning (ICML), PMLR v306. 2026. https://arxiv.org/abs/2602.06511 (Code: https://github.com/amazon-science/EvoMAS)

[15] Wei Y, et al. EvoMAS: Heuristics in the Loop—Evolving Smarter Agentic Workflows[C]//Proceedings of the 43rd International Conference on Machine Learning (ICML). 2026.

[16] Zhang G, Niu L, Fang J, et al. Multi-agent Architecture Search via Agentic Supernet[C]//International Conference on Machine Learning (ICML). 2025. https://arxiv.org/abs/2502.04180 (Code: https://github.com/bingreeky/MaAS)

[17] Yue Y, Zhang G, Liu B, et al. MasRouter: Learning to Route LLMs for Multi-Agent Systems[C]//Annual Meeting of the Association for Computational Linguistics (ACL). 2025. https://arxiv.org/abs/2502.11133 (Code: https://github.com/yanweiyue/MasRouter)

[18] Chen L, Zaharia M, Zou J. FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance[J]. Transactions on Machine Learning Research (TMLR), 2024. https://arxiv.org/abs/2305.05176 ; Ong I, Almahairi A, Wu V, et al. RouteLLM: Learning to Route LLMs with Preference Data[C]//International Conference on Learning Representations (ICLR). 2025. https://arxiv.org/abs/2406.18665 (Code: https://github.com/lm-sys/RouteLLM)
