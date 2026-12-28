# BugFixMAS：面向真实推理成本约束的智能软件缺陷修复工作流优化与跨仓库自适应研究

> **文档用途**：国家级大学生创新训练计划项目（BugFixMAS）研究进展与完整实验数据汇报（导师审阅版，V1.4 — 增补 18 篇文献综述、多目标优化论证与 8 大外部论文基线实测闭环版）
> **报告日期**：2026 年 12 月 28 日
> **评测基准**：官方 SWE-bench Lite / SWE-bench Verified（12 个真实开源 Python 仓库，全量官方 Docker 容器沙箱隔离评测）
> **可复现校验**：核心不可变契约 `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（全程零修改）

---

## 一、项目背景与研究动机

### 1.1 研究领域背景：仓库级自动程序修复（Repository-Level APR）
近年来，基于大语言模型（LLM）的代码智能体在自动程序修复（Automated Program Repair, APR）领域发展迅速。与传统单函数代码补全不同，**仓库级缺陷修复**（以国际主流基准 **SWE-bench** 为代表）要求智能体直接面对数万至数十万行代码的真实开源项目（如 Django、Matplotlib、Scikit-learn、SymPy、Astropy 等），仅依据自然语言 Issue 描述与修复前代码仓库，自主完成**缺陷定位、跨文件依赖理解、补丁编写、容器内测试验证与提交**，最终在官方隔离 Docker 环境中通过隐藏的失败转通过测试（Fail-to-Pass, F2P）且不破坏既有回归测试（Pass-to-Pass, P2P）。

### 1.2 现有方法在真实部署中的三大核心痛点
当前主流智能体修复框架（如 SWE-agent、Agentless 及各类多智能体工作流）在真实落地中面临三个长期被忽视的瓶颈：

1. **真实计费经济性失真（前缀缓存反转效应）**：学术论文常以静态标价或总 Token 数评估成本，但主流大模型推理服务普遍采用**前缀缓存（Prompt Cache）阶梯计费**。多轮交互式智能体虽原始输入 Token 较多，却能获得极高缓存命中率；而角色拆分过细的多智能体流水线因频繁切换系统提示词反而破坏缓存，导致“名义原价（raw）”与“实付账单（billed）”的成本排序发生反转。
2. **多文件跨模块缺陷定位与转化脱节**：真实工业缺陷常涉及多个源文件的联动修改。单纯依赖词法搜索难以找齐次要关联文件；而即便将关联文件召回至上下文，大模型在实际编辑中仍易出现预算提前截断、只改主文件而漏改关联文件、或破坏既有测试的问题。
3. **复杂工作流与重型推理模型的收益边界不明**：在冻结基座模型参数的前提下，盲目增加复杂规则闭环控制器、细碎分工角色，或直接替换为单价高出 7–30 倍的深度思考模型，究竟能否稳定突破端到端修复上限，缺乏严格配对的官方 Docker 实证检验。

### 1.3 项目三大递进研究问题（RQ1 – RQ3）
- **RQ1（有限预算下的工作流优化与跨仓库自适应）**：在真实前缀缓存计费约束下，如何通过多目标工作流设计与零泄漏跨仓库级联策略，在显著降低实付成本的同时提升端到端修复率与线上容错韧性？
- **RQ2（跨文件结构化多文件定位）**：如何结合静态抽象语法树（AST）结构与零泄漏历史演化信息，显著提升多文件缺陷的次要文件召回能力？
- **RQ3（端到端转化漏斗与工程可行性边界）**：从定位到最终官方测试通过，失败究竟集中在哪一层？缓存感知熔断、多候选补丁选择（Best-of-K）、规则闭环控制器以及高价深度思考强模型各自的真实增益与成本边界在哪里？

---

### 1.4 国内外相关工作上文、已有方法局限与多目标优化优势论证

为严谨落实**“以研究现状为上文 → 剖析现有方法局限（尤其未做显式多目标优化的弊端）→ 论证本项目差异与多目标潜在好处 → 实测数据闭环支撑”**的学术逻辑，本节汇总 2024–2026 年 **18 篇**核心文献 `[1]–[18]`（完整 10 列横向表与开源地址见配套 `related_work_comparison.md` / `.xlsx`）：

1. **固定流水线修复**：`AutoCodeRover` [3]（ISSTA 2024）与 `Agentless` [4]（FSE 2025）通过人工预设的 AST 符号检索或三阶段流水线压低调用标价，但缺少容器内多轮反馈闭环与预算弹性。
2. **容器交互与复现验证**：`SWE-agent` [2]（NeurIPS 2024）、`OpenHands` [5]（ICLR 2025）、`RepairAgent` [6]（ICSE 2025）与 `SWT-Bench` [7]（NeurIPS 2024）强化了交互接口、状态机边界与复现过滤，但通常锁定单一重型配置。
3. **多文件代码图定位**：相较 `SWE-bench` 扁平 `BM25` [1]（ICLR 2024），`RepoGraph` [8]（ICLR 2025）、`LocAgent` [9]（ACL 2025）与 `CodexGraph` [10]（NAACL 2025）引入代码图或图数据库，但缺少 Python `__init__.py` 重导出穿透与 `≤base_commit` 零泄漏历史共变。
4. **自动工作流搜索与路由**：`ADAS` [12]（ICLR 2025）、`AFlow` [11]（ICLR 2025 Oral）与 `AgentSquare` [13]（ICLR 2025）面向通用任务且以单目标为主；**ICML 2026 两篇同名 `EvoMAS`** 中，Hu et al. [14]（`arXiv:2602.06511`, PMLR v306）采用标量加权奖励演化结构化配置（`Claude-4.5-Sonnet` 下 Verified `79.1%`），Wei et al. [15] 聚焦课程启发式通用工作流演化；路由侧 `MaAS` [16]（ICML 2025）、`MasRouter` [17]（ACL 2025）与 `FrugalGPT`/`RouteLLM` [18]（TMLR 2024 / ICLR 2025）缺乏跨未见代码仓库 LORO 与沙箱执行状态门控验证。

#### 1.4.1 现有方法的四大共性不足（重点：未做显式多目标优化的三大局限）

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

#### 1.4.2 本项目核心区别与显式多目标优化的三大潜在好处

针对上述四项局限，**BugFixMAS** 将**“显式 2D NSGA-II（修复率 ↑ × 实付成本 ↓，配合 `progress_score` 字典序决胜）+ 安全子图契约（Single-`WRITE_REPO`）+ 真实前缀缓存账本 + 沙箱执行反馈两阶段级联（`PE1_Cascade`）+ 跨文件 AST v2 检索”**有机耦合，带来显式多目标优化特有的**三大潜在好处**：

1. **一次等预算搜索同时交付低/中/高多档预算方案，免重调权重重搜**：部署方只需根据当下预算上限直接查前沿挑流，而无需为每个预算档位重新设定 `λ` 跑一整轮搜索（`Holdout-35` 中预算 `48.57%` vs `Scalar All-Archive 36.19%` / `Top-3 23.81%`，且低预算 `≤ $0.0005` 仍稳定保持 `28.57%` 覆盖）。
2. **天然保留异构互补工作流档案，支撑跨仓按需级联与容错救援**：单目标进化最终坍缩到单一最优架构，而 Pareto 档案同时保留轻量与重型异构候选，为 `PE1_Cascade` 级联升级提供互补池（`Clean-255` 内部 4 臂并集 Oracle 上限 **`58.04%`**、全 6 臂达 **`62.35%`**，显著高于任何单一静态臂 `50.59%`）。
3. **对计费与缓存体制变化具备事后免重搜稳健性，且搜索开销快速摊销**：保留全前沿后，当 API 定价或缓存命中率变化时可直接按新账单重排序而不必重跑昂贵进化；`Pillar 3` 实测单种子完整离线搜索仅 **`$0.5016`**，相对于 `B4` / `B5` / 旗舰 `qwen-max` 三阶段分别只需部署 **`209` / `118` / `54` 题**即可盈亏平衡回本（部署 500 题净省 `$0.70–$4.21`）。

> **跨模型不可直接对比说明**：原论文排行榜绝对分受基座模型代际与联网/计费设置强烈混杂，本项目仅将锁定统一基座模型（`deepseek-v4.1-flash`）+ `--network=none` 官方 Docker 或同一离线冻结账本的 **8 个具名论文基线**纳入定量对标。

---

## 二、系统架构与核心方法

本项目设计并实现了 **BugFixMAS** 系统，整体采用“不可变接口契约 + 真实容器沙箱 + 逐调用微美元级账本”的严谨工程架构：

### 2.1 不可变工作流 DAG 编码与多目标进化搜索（NSGA-II）
- **工作流有向无环图（DAG）建模**：通过 `WorkflowConfig` 将多智能体修复流程编码为带权限约束的 DAG（包含定位、规划、修复、审查、测试等节点角色、工具权限与条件回流边），并强制执行单写者隔离（Single-Writer Isolation），防止多角色并发篡改仓库。
- **NSGA-II 多目标进化引擎**：以**修复成功率（↑）**与**推理成本/Token（↓）**为双目标，结合功能子图交叉与测试证据驱动的定向变异，自动搜索 Pareto 前沿工作流，并在设计中显式抑制“角色过度碎片化”带来的缓存破坏与信息损耗。

### 2.2 零泄漏跨仓库自适应路由与轻量级联策略（Router v4 / `PE1_Cascade`）
- **严格留一仓库评估（Leave-One-Repo-Out, LORO）**：所有特征提取严格限制在修复前仓库快照与公开 Issue 文本（零接触金标补丁与隐藏测试），并在 12 个开源仓库上逐仓留出验证跨仓库泛化能力。
- **两阶段按需级联（`ModeB_Internal4 / PE1_Cascade`）**：第一阶段默认运行高性价比极简主干工作流（`StaticBest / Build2`）；仅当第一阶段出现**空补丁**或**未正常调用 `finish` 且冻结 Ridge 门控预测增益超过阈值 τ** 时，才按需触发第二阶段异构工作流（`NSGA2_Hybrid`）进行补救。同步构造零参数极简基线 **`EmptyPatchOnly`**（仅在第一阶段产出空补丁时升级）作为对照。

### 2.3 跨文件多文件定位增强模块（Cross-File AST v2 + 零泄漏历史共变）
- 面向跨文件缺陷，构建了融合三类结构化信号的 **AST v2** 定位器：
  1. **静态调用链与符号引用图**：解析 2-hop 跨文件调用依赖；
  2. **`__init__.py` 重导出穿透与同包兄弟类耦合**：解决 Python 大型库常见的包级导出遮蔽与基类/子类跨文件分散问题；
  3. **严格 `<= base_commit` 零泄漏历史共变**：仅检索缺陷修复前 Git 历史中与主文件高频协同修改的关联文件，彻底杜绝未来提交信息泄漏。

### 2.4 缓存感知实付熔断与四层端到端诊断漏斗
- **缓存感知实付熔断（Cache-Aware Billed Cap）**：将每题单次运行的预算熔断口径从“原始标价（`raw_usd`）”切换为“真实缓存折后实付（`billed_usd`）”，避免高缓存命中率的交互轨迹被原价门槛误杀。
- **四层转化漏斗诊断（L1 → L2 → L3 → L4）**：将每次修复拆解为 **L1（金标文件定位覆盖）→ L2（跨文件依赖召回）→ L3（多文件联合编辑与补丁应用）→ L4（官方 Docker F2P 通过且零回归）**，精准量化每一层的流失比例。
- **零泄露执行验证补丁选择器（Best-of-3 `Select@3`）**：针对冻结模型的多候选采样，仅利用容器内可观测信号（是否非空、是否正常 `agent_finish`、容器内 `pytest/python` 退出码、跨文件编辑完整度与步数）筛选最优候选补丁。

---

## 三、完整实验设计与真实实证数据（V1.0 – V1.3 全周期）

所有端到端代码修复评测均在**官方 SWE-bench Docker 隔离容器（`--network=none --memory=2g --cpus=2`）**中运行官方测试集判分；全部实付费用由 `BillingLedger` 逐 API 调用实时记录真实 `prompt_tokens`、`cached_tokens`、`billed_usd` 与 `raw_usd`。

### 3.1 主实验一：12 仓 `Clean-255` 零泄漏 LORO 主评测与 Oracle 上限（RQ1）

在剔除验证重叠与硬骨头开发集后的 `Clean-255`（12 个开源仓库，255 道真实缺陷，统一基座模型 `deepseek-v4.1-flash`）上，系统级对比结果如下：

| 策略 / 工作流 | 官方修复数 (`N=255`) | 微平均修复率 (12仓聚类 95% CI) | 12仓宏平均 | 回归率 | 单题实付 `billed` | 单题原价 `raw` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent`（单步基线） | `33/255` | `12.94%` `[2.4, 19.0]` | `5.39%` | `9.80%` | `$0.00031` | `$0.00031` |
| `External_Agentless (MV10)` [4]（Xia et al., FSE 2025 同源复现） | `102/255` | `40.00%` `[26.7, 46.7]` | `35.34%` | `18.04%` | `$0.00468` | `$0.00642` |
| `External_SWE-agent` [2]（Yang et al., NeurIPS 2024 同源复现） | `110/255` | `43.14%` `[24.7, 51.5]` | `33.47%` | `12.94%` | `$0.01336` | `$0.05137` |
| `NSGA2_Hybrid_Build2_CUR`（进化混合） | `127/255` | `49.80%` `[32.7, 57.6]` | `37.53%` | `8.63%` | `$0.00551` | `$0.01768` |
| **`StaticBest_Fold`（极简主干 `Build2`）** | **`129/255`** | **`50.59%`** `[33.8, 58.1]` | **`38.30%`** | **`6.27%`** | **`$0.00524`** | `$0.01686` |
| `ModeA_PreExec`（纯执行前静态路由） | `124/255` | `48.63%` `[30.0, 58.6]` | `34.29%` | `9.02%` | `$0.00516` | `$0.01635` |
| **`ModeB_Internal4`（`PE1` 级联主终点）** | **`133/255`** | **`52.16%`** `[35.0, 59.9]` | **`39.21%`** | `7.84%` | **`$0.00618`** | `$0.01990` |
| `EmptyPatchOnly`（零参数空补丁升级） | `134/255` | `52.55%` | — | — | `$0.00585` | `$0.01881` |


> **表 3.1 外部论文基线同源复现方法学说明**：上表 `External_Agentless (MV10)` [4]（FSE 2025）与 `External_SWE-agent` [2]（NeurIPS 2024）均已替换为统一基座模型 **`deepseek-v4.1-flash`**，并在相同 **`--network=none` 官方 Docker 沙箱**与同一 `BillingLedger` 前缀缓存计费口径下完成 255 题实测。

**Clean-255 工作流池 Oracle 上限与互补分析（V1.3 补齐）**：
- **核心优势**：相比外部 `SWE-agent`（`43.14% @ $0.01336`），本系统主干及级联工作流将修复率提升 **`+7.45 ~ +9.02 pp`**，同时将单题实付 API 成本降低 **`53.7% ~ 60.8%`**（计入离线搜索成本约 70 题即可回本）。
- **前缀缓存反转现象**：`Build2` 原价高达 `$0.01686`（约为 `Agentless $0.00642` 的 2.6 倍），但凭借近 **70% 的真实前缀缓存折扣**，实付仅 `$0.00524`，与 `Agentless` 基本持平而修复率高出 `+10.59 pp`。
- **Oracle 天花板与硬骨头边界**：内部 4 臂并集 Oracle 上限为 **`148/255 (58.04%)`**，全部 6 臂（含 `Agentless` 与 `SWE-agent`）并集 Oracle 上限为 **`159/255 (62.35%)`**（较单臂 `Build2` 存在 `+11.76 pp` 互补选择空间）；但仍有 **`96/255 (37.65%)`** 的任务被全部 6 套静态工作流共同漏掉，标定了冻结基座模型的能力上限。

---

### 3.2 主实验二：独立外部多仓泛化验证（`Fresh-50 × 3 次重复 = 150` 次官方 Docker 运行，V1.3 扩容）

为彻底排除对 `Clean-255` 的任何过拟合质疑，从官方 `SWE-bench_Verified` 确定性分层抽取 **`N=50` 道全新零交集外部任务**（Phase 3C `N=20` + V1.3 扩容 `N=30`，与 `Lite-300 / Dev-99 / MultiFile-50` 严格零交集），在**所有策略参数与门控权重 100% 冻结**的条件下执行 **3 次独立重复（共 `150` 次官方 Docker 评测）**，采用任务层级聚类 Bootstrap 计算 95% 置信区间（绝不将 `50×3` 误作 150 道独立题）：

| 队列规模 | 冻结策略 | 3 次独立重复修复率 (%) | 均值 ± SD (%) | 升级率 (次数) | 救援:破坏 | 单次实付 `billed` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Phase 3C** (`N=20 × 3`) | `StaticBest` | `[60.0, 65.0, 65.0]` | `63.33% ± 2.36%` | `0.0%` (0) | `0:0` | `$0.00477` |
| (`$0.3097`) | `Frozen_PE1_Cascade` | `[60.0, 65.0, 70.0]` | `65.00% ± 4.08%` | `8.3%` (5) | `1:0` | `$0.00516` |
| **V1.3 新增** (`N=30 × 3`) | `StaticBest` | `[36.67, 33.33, 36.67]` | `35.56% ± 1.57%` | `0.0%` (0) | `0:0` | `$0.00509` |
| | **`Frozen_PE1_Cascade`** | `[43.33, 40.00, 43.33]` | **`42.22% ± 1.57%`** | `51.1%` (46) | **`7:1`** | `$0.00740` |
| | **`Frozen_EmptyPatchOnly`** | `[43.33, 40.00, 46.67]` | **`43.33% ± 2.72%`** | `44.4%` (40) | **`7:0`** | `$0.00705` |
| **合并总队列** (`N=50 × 3`) | `StaticBest` | `[46.00, 46.00, 48.00]` | `46.67% ± 0.94%` | `0.0%` (0) | `0:0` | `$0.00496` |
| **(`150` 次官方评测)** | **`Frozen_PE1_Cascade`** | **`[50.00, 50.00, 54.00]`** | **`51.33% ± 1.89%`** | `34.0%` (51) | **`8:1`** | **`$0.00651`** |
| | **`Frozen_EmptyPatchOnly`** | **`[50.00, 50.00, 54.00]`** | **`51.33% ± 1.89%`** | `26.7%` (40) | **`7:0`** | **`$0.00614`** |

- **统计显著的外部泛化与容错韧性**：在合并 `Fresh-50 × 3` 独立外部总队列上，冻结 `PE1_Cascade` 相对 `StaticBest` 取得 **`+4.67 pp`** 净增益，任务层级聚类 95% 置信区间为 **`[+0.67, +8.67] pp`（严格大于 0，统计显著）**；其中在新增 30 题上实测遇到在线模型偶发工具格式解析漂移，级联策略成功救回 `7` 次失败且仅产生 `1` 次破坏（零参数 `EmptyPatchOnly` 为 `7:0` 零破坏），实证了轻量级联机制在真实生产环境下的**高性价比容错价值**。

---

### 3.3 主实验三：跨文件多文件定位盲测（RQ2）

在严格零调参、10 仓库覆盖的多文件盲测集 `MultiFile-Verified-Clean-46`（46 道跨文件修改任务）上，对比次要关联文件的召回能力：

| 定位方法 | 次要文件 `Recall@3` | 相对基线增益 | 次要文件 `Recall@5` | 任务级 `Any@3`（至少召回1个次要金标） | 精确配对 McNemar 检验 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `PathLexical`（词法路径基线） | `16.90%` | — | — | `23.9%` | — |
| `CrossFile AST v1`（基础调用链） | `35.21%` | `+18.31 pp` | — | — | — |
| **`CrossFile AST v2 + 零泄漏共变`** | **`38.03%`** | **`+21.13 pp` (`2.25×`)** | **`47.89%`** | **`52.2%` (`+28.26 pp`)** | **`16:3, p = 0.004425`** |

- **明确的正向技术突破**：AST v2 在严格零泄漏前提下，将多文件次要关联文件的 `Recall@3` 提升至基线的 **`2.25` 倍**，任务级 `Any@3` 提升 `+28.26 pp`（统计高度显著，`p = 0.0044`）。

---

### 3.4 主实验四：多文件端到端四层漏斗、补丁选择与闭环控制器全量验证（RQ3）

在锁定多文件官方 Docker 队列 **`MultiFile-Locked-30`（`N=30`）** 上，系统开展了四阶段递进实证：

#### （1）2×2 官方 Docker 消融与缓存感知实付熔断干预（Phase 2B & 2C）
| 试验臂 | 熔断口径 | 预算截断率 | 空补丁 | L1 全金标覆盖 | L3 多文件编辑 | **L4 官方修复率** | 单题 `billed` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Arm_A_Base` (P2B) | `$0.025 raw` | `6/30` (20.0%) | `0/30` | `38.7%` | `6/30` | `7/30 (23.33%)` | `$0.00635` |
| `Arm_D_Full` (P2B, AST v2+动态编辑) | `$0.025 raw` | `19/30` (63.3%) | `5/30` | `53.3%` | `3/30` | `5/30 (16.67%)` | `$0.00725` |
| `Arm_A_CacheAwareCap` (P2C) | `$0.015 billed` | **`0/30` (0.0%)** | `0/30` | — | `7/30` | `5/30 (16.67%)` | `$0.00641` |
| **`Arm_D_CacheAwareCap` (P2C)** | **`$0.015 billed`** | **`0/30` (0.0%)** | `3/30` | `53.3%` | `3/30` | **`6/30 (20.00%)`** | `$0.00778` |

- **关键发现**：原始标价熔断导致携带跨文件上下文的 `Arm_D` 有 `63.3%` 轨迹被误杀截断；切换为缓存感知实付熔断后，**截断率彻底归零（`0/30`）**，但 `Arm_D` 仍停留在 `20.00%`（相对同口径 `Arm_A +3.33 pp, p=1.0`）。

#### （2）MultiFile-30 全量四层互斥失败归因（V1.3 离线精细审计）
对 `Arm_D_CacheAwareCap` 全部 30 道题进行互斥层级归因：
- **L4 修复成功**：`6/30 (20.0%)`
- **L1 定位覆盖不全**（未能召回全部金标文件）：**`15/30 (50.0%)`**
- **L3 仅改单文件、漏改跨文件义务**（全金标已进上下文，但冻结模型只改了 1 个文件）：**`4/30 (13.3%)`**
- **L0 步数耗尽空补丁**：`3/30 (10.0%)`
- **L3 次要文件选错**：`1/30 (3.3%)`；**L4 全金标改对但引入 P2P 回归**：`1/30 (3.3%)`
- **多臂并集上限**：Phase 2B+2C 共 6 个可部署臂并集可解 **`10/30 (33.33%)`**，说明多候选补丁选择存在一定空间，但其余 `20/30 (66.7%)` 属于单靠静态工作流重排无法攻克的硬骨头。

#### （3）V1.3 Best-of-3 补丁选择（Exp A）与多文件闭环控制器全量 `N=30` 扩容验证（Exp C）
| 实证项目（`MultiFile-Locked-30`, `N=30`） | 试验配置 | 官方 L4 修复数 | 修复率 (%) | 统计检验 / 关键机制指标 | 单题实付 `billed` |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **V1.3 Exp A：Best-of-3 补丁选择** | 单次 `Pass@1` (`3` 次重复均值 ± SD) | `[2, 2, 1]` | `5.56% ± 1.57%` | 冻结 `Build2_CacheAware (temp=0.20)` | `$0.00530` |
| （总实付 `$0.4769`） | **零泄露执行选择器 `Select@3`** | **`3/30`** | **`10.00%`** | 较 `k1` `2:1, p=1.0`，接近 `Pass@3` 上限 | `$0.01590` |
| | 3 候选并集 `Pass@3` Oracle 上限 | `4/30` | `13.33%` | 冻结模型多采样理论补丁选择天花板 | `$0.01590` |
| **V1.2 原 Pilot C1** (`N=12`, `$0.1908`) | `Base_CacheAware` vs `ClosedLoop_Full` | `3/12` vs `2/12` | `25.0%` vs `16.7%` | `1:2, p=1.0`，`rb=4, guard=0`，贵 `+39.2%` | `$0.0062` vs `$0.0087` |
| **V1.3 Exp C：闭环控制器全量扩容** | `Base_CacheAware` (`N=30`) | `2/30` | `6.67%` | 非空 `13/30`，抵达 `finish` `3/30` | `$0.00555` |
| （`N=12 → 全量 N=30` 配对） | `ClosedLoop_Full` (`N=30`) | `3/30` | `10.00%` | `n10:n01 = 2:1, p=1.0`，非空 `6/30`，`finish 0/30, guard=0` | `$0.00563` |

*(客观实验披露：V1.3 运行当日在线 `deepseek-v4.1-flash` 端点的工具格式解析漂移率高于 V1.0 早期，导致 `Exp A` 与 `Exp C` 整体绝对通过率低于 Phase 2C，但严格配对的相对结论高度一致——`Select@3` 将单次修复率近乎翻倍至逼近 `Pass@3` 上限，而叠加复杂规则回滚与提交门控的 `ClosedLoop_Full` 即使扩至全量 `N=30` 依然无统计显著收益，且 `0/30` 抵达预期 `finish_guard` 保护路径。)*

---

### 3.5 主实验五：强模型与深度思考模型替换的成本-收益边界复验（Stage 0 / V1.2 A2 / V1.3 Exp D）

为检验“直接将轻量模型 `deepseek-v4.1-flash` 替换为高价强模型或深度思考模型”能否突破多轮代码修复上限，项目在 `V2_Pilot_16`（16 道官方任务，其中 Flash 基线通过 **`9/16 = 56.25%`**、失败 `7/16`，单题均价约 `$0.005`）上开展了三轮递进实测——并在 **V1.3 Exp D** 中专门将单次 HTTP 超时从 `45s` 放宽至 **`180s`**、单题墙钟从 `200s` 放宽至 **`480s`**，彻底排除了 V1.2 中的超时截断混杂：

| 验证阶段与模型 | 样本与时间窗配置 | 总官方通过 | 非空补丁 | 墙钟超时 | 救回 Flash 失败 | 保住 Flash 通过 | 总实付 `billed` | 单题均价 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **基线 `deepseek-v4.1-flash`** | `V2_Pilot_16` (`N=16`) | **`9/16 (56.25%)`** | `16/16` | `0/16` | — | `9/9` | `~$0.08` | `~$0.0050` |
| **Stage 0** `qwen3.8-max (THINK=OFF)` | `N=16` 非思考强模型 | `6/16 (37.50%)` | — | — | `0/7` | `6/9` (`0:3` 退化) | `$1.2500` | `$0.0781` |
| **V1.2 A2** `deepseek-v4-pro (THINK=ON)` | `N=10` (`200s` 墙钟) | `0/10 (0.00%)` | `3/10` | `2/10` | `0/7` | `0/3` | `$0.3333` | `$0.0333` |
| **V1.2 A2** `qwen3.8-max (THINK=ON)` | `N=10` (`200s` 墙钟) | `1/10 (10.00%)` | `3/10` | `9/10` | `1/7` | `0/3` | `$1.1306` | `$0.1131` |
| **V1.3 Exp D** `deepseek-v4-pro (THINK=ON)` | **全量 `N=16` (`480s` 墙钟, `180s` HTTP)** | **`6/16 (37.50%)`** | `9/16` | **`0/16`** | **`0/7`** | `6/9` | `$0.6233` | **`$0.0390`** (`7.8×`) |
| **V1.3 Exp D** `qwen3.8-max (THINK=ON)` | **全量 `N=16` (`480s` 墙钟, `180s` HTTP)** | **`5/16 (31.25%)`** | `9/16` | `7/16` | **`2/7`** | `3/9` | `$2.5447` | **`$0.1590`** (`31.8×`) |

- **决定性结论（彻底消除样本量与超时争议）**：
  1. **`deepseek-v4-pro (THINK=ON)`** 在放宽至 `480s` 后实现 **`0/16` 零超时**（平均耗时 `179.8s`），但仍救回 **`0/7`** 道 Flash 失败题，且丢失 `3/9` 道原通过题，最终 `37.50%` 明显低于 Flash 基线 `56.25%`，单题成本却高达 `7.8×`；
  2. **`qwen3.8-max (THINK=ON)`** 放宽后确实救回了 `2/7` 道难题（`matplotlib__matplotlib-24177` 与 `sphinx-doc__sphinx-8265`），但由于深度思考单步延迟极高（平均 `444.1s`/题，仍有 `7/16` 触发 `480s` 墙钟上限），反而丢失了 `6/9` 道 Flash 轻松解出的题，总修复率仅 `31.25%`，单题实付高达 `$0.1590`（约为 Flash 的 **`31.8` 倍**）。
  3. 这组完整对照充分证明：**在多轮工具交互式代码修复场景中，低延迟、高缓存命中率的轻量主干 + 按需级联架构，在修复率、延迟与实付成本三个维度上全面压制“盲目替换为重型深度思考模型”的朴素方案。**

---

### 3.6 进化稳定性与多级可复现审计

- **NSGA-II 5-Seed 离线进化稳定性审计（V1.3）**：在真实工作流配置与 Clean-255 标定代理评估器上完成 5 独立随机种子（`42, 101, 202, 303, 404`）× 3 组消融对比：`Full_NSGA2_Subgraph_Guided` 2D 超体积 `0.5521 ± 0.0083`（V1.4 已按 `NSGA2_5SEED_STABILITY_AUDIT.json` 精确校准）、`Ablation_RandomMut_NSGA2` `0.5631`、`Ablation_ScalarGA_Guided` `0.5442`，验证了多目标搜索流程的跨种子收敛稳定性。
- **R1 / R2 多级独立复现验收**：
  - **R1 离线复算**：全量 `Clean-255` 计数 `100%` 吻合、单元测试 `73 passed`、全部 `SHA256SUMS.txt` 校验通过；
  - **R2 官方 Docker 抽样复判**：`4/4 = 100%` 与原始评测一致；
  - **全周期微美元级账本闭合**：V1.3 新增 4 组官方 Docker 扩容实验共计 `5,289` 次 API 调用，实付仅 **`$4.9903`（≈ ¥36.4）**，原价 `$12.2890`（真实缓存节流 `59.4%`），全程严守预算熔断零超支。

---

### 3.7 V1.4 新增零成本外部论文基线实测闭环（Suite A / B / C，`$0.00` API）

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

## 四、主要结论、研究边界与后续展望

### 4.1 核心研究成果总结
1. **高性价比主干与级联工作流（已获统计显著外部复现）**：在 `Clean-255` 12 仓官方评测中较 `SWE-agent` 修复率高 `+7.45 ~ +9.02 pp`、实付降本 `53.7% ~ 60.8%`；在独立 `Fresh-50 × 3 = 150` 次外部评测中，冻结 `PE1_Cascade` 实现 **`+4.67 pp`（95% CI `[+0.67, +8.67]` 统计显著）**、`8:1` 救援:破坏比，证明了极简主干 + 轻量级联在真实生产中的泛化与容错优势。
2. **跨文件多文件定位显著突破**：`CrossFile AST v2 + 零泄漏历史共变` 将盲测次要文件 `Recall@3` 翻倍至 **`38.03%`（`2.25×`）**，`Any@3` 提升 `+28.26 pp`（`p = 0.0044`）。
3. **系统化工程诊断与预算止损方法论**：揭示前缀缓存计费反转效应，通过缓存感知实付熔断将 `Arm_D` 预算误杀截断率从 `63.3%` 降至 `0%`；同时通过全量 `N=30` 闭环扩容、`Best-of-3` 补丁选择与 `480s` 全量 `N=16` 深度思考模型复验，清晰划定了“冻结基座模型 + 静态规则工作流”的真实天花板。

### 4.2 客观研究边界与未来方向
- **静态工作流与冻结模型的固有天花板**：实验清晰表明，在基座模型参数完全冻结的前提下，当主干工作流足够干净后，继续堆叠细碎多 Agent 角色、硬规则回滚闭环，或单靠替换为 8–30 倍高价的深度思考模型，均难以在多文件跨模块语义协调问题上实现范式级突破（`Clean-255` 上 6 臂并集仍有 `37.65%` 硬骨头未解，`MultiFile-30` 上仍有 `63.3%` 失败停留在 L1 定位覆盖不全或 L3 漏改关联文件）。
- **V1.4 外部基线新揭示的直接研究机会**：Suite A 诚实揭示了全文 **`SWE-bench_BM25` [1]**（`R@3 40.85% / R@5 56.34%`）与结构化 **`CrossFile AST v2`**（`Any@3 24/46`，与 BM25 配对 `12:11` 强互补）的融合红利；下一步可在零 API 条件下构建 `BM25 + AST v2 + 历史共变` 混合排序器，并在预算允许时补充闭源强基座模型的分层抽样对标。
- **未来展望**：要真正打破多文件代码修复的端到端转化天花板，未来研究应从“静态工作流规则编排”转向**基于真实测试执行反馈的轻量参数自适应与局部引导学习**——在冻结大主脑保护长上下文工具协议的前提下，利用轻量可学习引导模块从真实执行反馈中习得跨文件变更义务与局部纠偏策略。

---

## 附录：仓库核心数据与代码索引（脱敏归档）

| 模块 | 仓库相对路径 | 说明 |
| :--- | :--- | :--- |
| **V1.3 导师审阅总汇报（本文件）** | `docs/deliverables/BugFixMAS_DaChuang_Advisor_Research_and_Data_Report_V1_3.md` | 完整背景、方法与 V1.0–V1.3 全部实证数据 |
| **V1.3 扩容与离线审计目录** | `docs/results/dachuang_v13_final_closure/` | Clean-255 Oracle、MultiFile-30 归因、NSGA-II 5-Seed 及 Exp A/B/C/D 完整 JSON/MD 报告 |
| **Phase 1–3 冻结结果目录** | `docs/results/dachuang_phase1_loro/` 等 10 个子目录 | Clean-255 LORO、AST v2、2×2 消融、Phase 2C/3B/3C 与 R1/R2 复现档案 |
| **核心评测与沙箱模块** | `src/evaluation/`、`src/evolution/`、`src/interfaces/schema.py` | 不可变 DAG 契约、NSGA-II、Router v4、AST v2、缓存账本与官方 Docker 评测器 |
| **软件著作权与演示系统** | `docs/deliverables/copyright_ready/`、`demo/` | V1.0 软著 30+30 页源代码与设计说明书、零依赖本地交互演示台 |

---

## 五、参考文献（References `[1]–[18]`）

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
