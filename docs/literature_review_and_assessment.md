# BugFixMAS 深度文献调研、创新性客观评估与大创可行性报告

> **调研范围**：覆盖 2002–2026 年间 **多智能体系统（MAS）、多智能体架构/工作流自动搜索、代码缺陷自动修复（APR & SWE-bench）、进化/遗传算法、多目标 Pareto 优化（NSGA-II）、基于执行反馈优化与故障归因** 六大交叉方向的核心文献（含经典奠基作与 ICLR / ICML / NeurIPS / ICSE / FSE / ISSTA 2024–2026 最新工作），并结合仓库 `src/` 下的真实源码进行逐项比对。

---

## 一、 全景学术脉络梳理（概念 · 方法 · 实验深度拆解）

`BugFixMAS` 处于 **AI4SE（软件缺陷修复） $\times$ 自动多智能体搜索（AutoMAS） $\times$ 多目标进化计算（MOEA）** 的三岔路口。理解这三条脉络各自走到了哪一步，才能看清项目的真实学术坐标。

```mermaid
flowchart TD
    subgraph P1["脉络 A：多智能体协作与工作流搜索"]
        M1["手工固定拓扑<br/>MetaGPT / ChatDev / AutoGen (2023-2024)"] --> M2["图/超网自动搜索<br/>GPTSwarm / DyLAN / AgentSquare / MaAS / MASS (2024-2026)"]
        M1 --> M3["代码/树搜索与配置进化<br/>ADAS / AFlow / EvoAgent / EvoMAS (2025-2026)"]
    end

    subgraph P2["脉络 B：自动程序修复 (APR) 与 SWE-bench"]
        S1["传统遗传程序修复<br/>GenProg (2012) & 过拟合批判 Qi/Smith (2015)"] --> S2["仓库级 Agent 与精简流水线<br/>SWE-agent / AutoCodeRover / RepairAgent / Agentless (2024-2025)"]
        S2 --> S3["推理期搜索与自进化编码智能体<br/>SWE-Search / SE-Agent / Darwin Gödel Machine (2025)"]
    end

    subgraph P3["脉络 C：多目标 Pareto 与执行反馈归因"]
        E1["经典进化与类型化子图基础<br/>STGP (1995) / NSGA-II (2002) / MAP-Elites (2015)"] --> E2["LLM 路由与工作流 Pareto 优化<br/>FrugalGPT / RouteLLM / MOPO / Cognify / GEPA (2023-2026)"]
        F1["单智能体执行反馈<br/>Reflexion / Self-Debugging (2023-2024)"] --> F2["计算图文本梯度与 MAS 故障归因<br/>Trace (OptoPrime) / TextGrad / Who&When (2024-2025)"]
    end

    M3 & S2 & E2 & F2 ==> BFM["本项目 BugFixMAS<br/>NSGA-II 双目标 + 契约化功能子图交叉 + 测试证据定向变异"]
```

---

### 1.1 多智能体系统（MAS）与自动工作流优化

| 代表论文 | 发表会议/年份 | 核心概念与方法机制 | 实验设置与关键结论 | 与本项目的核心关系 |
| :--- | :--- | :--- | :--- | :--- |
| **MetaGPT** (Hong et al.) | ICLR 2024 | **SOP 编码 + 结构化通信接口**：把人类软件公司角色固化为流水线，强制 Agent 间传递带 Schema 的结构化文档而非自由闲聊，抑制级联幻觉。 | HumanEval (85.9%)、MBPP (87.7%)、SoftwareDev 项目生成。证明**接口结构化**对软件工程多 Agent 至关重要。 | 在 [schema.py](../src/interfaces/schema.py) 中设计的 `SubgraphPortSpec`（`required_fields`）正是这一思想在可进化子图上的延伸。 |
| **GPTSwarm** (Zhuge et al.) | ICML 2024 | **计算图优化**：节点为函数/Prompt，边为连续概率参数；用 **REINFORCE 策略梯度**学通信边连接，同时用文本优化节点 Prompt。 | MMLU、HumanEval、GAIA。证明图连接可自动学习，但连续边采样在严格先后依赖的仓库修改任务中容易产生非法边。 | 提供了将 MAS 建模为有向图 $G=(V,E)$ 的早期理论基准。 |
| **ADAS** (Hu, Lu, Clune) | ICLR 2025 | **Meta Agent Search（代码空间进化）**：直接把 Agent 工作流表示为图灵完备的 Python 代码，由 Meta-Agent 读历史档案不断编写新 Agent 代码。 | ARC、DROP、MGSM、MMLU，跨领域与跨模型零样本迁移极强。**痛点**：自由写 Python 代码极易出现语法报错、死循环和执行崩溃。 | 解释了为什么本项目和 EvoMAS 选择**受约束配置图空间**而不是自由代码空间。 |
| **AFlow** (Zhang et al.) | ICLR 2025 (Oral) | **MCTS + 算子级代码工作流**：预定义 Review/Revise/Ensemble 等算子节点，用**蒙特卡洛树搜索（MCTS）**加执行反馈回传搜索工作流。 | 6 个基准（HumanEval、MBPP、MATH、GSM8K、HotPotQA、DROP）；使小模型以更低 API 成本超越 GPT-4o。 | 自动工作流领域的强基线；但面向单题/短代码生成，未处理仓库级写隔离与多阶段测试证据。 |
| **AgentSquare** (Shang et al.) | ICLR 2025 | **模块化空间 MoLAS + 统一 I/O 接口**：将单 Agent 拆成 Planning / Reasoning / Tool Use / Memory 四类标准 I/O 模块做**模块重组（Recombination）**，并用上下文代理预测器跳过差候选。 | WebShop、ALFWorld、ScienceWorld 等平均涨点 17.2%，大幅节省真实评测成本。 | **高度相关！** 已提出“统一 I/O 接口下的模块重组”，但它是单 Agent 内部固定四模块，不是多节点 DAG 子图。 |
| **MaAS** (Zhang et al.) | ICML 2025 | **Agentic Supernet（智能体超网）**：维护工作流概率超网，根据每道输入题目的难度**动态采样轻量或重型子架构**，联合惩罚成本。 | GSM8K、MATH、HumanEval 等，**仅需静态自动工作流 6%–45% 的推理 Token 成本**，准确率反升 0.5%–11.8%。 | **核心竞争思路！** 它用神经网络控制器做“按题选子网”，本项目用 `ParetoArchive + WorkflowSelector` 做非参数化检索。 |
| **MASS** (Zhou et al., Google) | ICLR 2026 | **三阶段剪枝搜索**：发现 Prompt 质量比纯拓扑更敏感，采用“局部块 Prompt 优化 $\to$ 拓扑组合搜索 $\to$ 全局工作流 Prompt 微调”的分阶段优化。 | 多语言推理、数学与编码任务显著优于随机/单阶段联合搜索。 | **重要警示**：如果不先调好单节点基础 Prompt 就盲目变拓扑，拓扑收益会被烂 Prompt 掩盖。 |
| **EvoMAS** (Hu et al., Amazon) | PMLR v306 (2026) | **结构化配置空间进化**：配置池 + 经验记忆；每次 **Mutation** 让 Meta-LLM 读轨迹瓶颈并只改一类组件；**Crossover** 完整继承一个父代拓扑、仅重组节点属性；标量奖励 $R = \text{Metrics} - \beta(\text{Token}+\alpha\text{Latency})$。 | BBEH、WorkBench、**SWE-Bench-Verified**（配合 Claude-4.5-Sonnet 达 79.1%）。 | **本项目的直接基座**。三大改进点全部针对它的三个结构性局限而设。 |

---

### 1.2 代码缺陷修复（APR）与 SWE-bench 智能体

| 代表论文 | 发表会议/年份 | 核心概念与方法机制 | 实验设置与关键结论 | 对本项目的关键启示 |
| :--- | :--- | :--- | :--- | :--- |
| **GenProg** (Le Goues et al.) & **Qi et al. / Smith et al.** | ICSE 2012 / ISSTA 2015 / FSE 2015 | **遗传编程修 Bug 鼻祖 + 过拟合大反思**：GenProg 用测试通过数做适应度、按故障定位权重做 AST 交叉变异；2015 年两篇经典论文用独立测试集揭露：**大量通过原测试的补丁（Plausible）语义上是错的（删除功能/硬编码特判）**。 | C 语言真实缺陷集（ManyBugs/IntroClass）。确立了软件修复铁律：**训练集测试反馈极易导致过拟合，必须用未见过的测试验证**。 | 不仅补丁会过拟合测试，**工作流 Prompt 也会过拟合训练 Bug**（见第 2.2 节防泄漏设计）。 |
| **SWE-agent** (Yang et al.) & **AutoCodeRover** (Zhang et al.) | NeurIPS 2024 / ISSTA 2024 | **ACI 交互界面 vs AST 结构化检索**：SWE-agent 设计专用文件浏览/编辑命令行接口；AutoCodeRover 用 AST 按类/方法符号跳转缩小上下文，单题成本约 \$0.70。 | SWE-bench Lite / Verified。证明**工具集设计（`tools`）**直接决定了定位准确率与 Token 消耗。 | 节点属性包含 `tools`，定位节点给符号级搜索工具远比给泛用 bash 省 Token。 |
| **RepairAgent** (Bouzenia et al.) | ICSE 2025 | **有限状态机引导的测试反馈修复**：用状态机约束 Agent 在“读 Issue $\to$ 定位 $\to$ 写假设 $\to$ 改代码 $\to$ 跑测试”间切换，防止无序乱撞。 | Defects4J（修出 164 个 Bug），证明在软件修复中**显式阶段边界优于完全自由的 ReAct 循环**。 | 支撑了将工作流显式划分为定位、修复、审查、验证四类功能子图的合理性。 |
| **Agentless** (Xia et al.) | FSE 2025 | **极简反 Agent 流水线**：彻底抛弃复杂多轮工具循环，固定三步（分层定位文件/函数/行 $\to$ 采样多个 Diff $\to$ 回归测试+复现测试过滤）。 | SWE-bench Lite/Verified 上以 **\$0.34/题** 的极低成本击败众多高开销复杂多智能体系统！ | **审稿人头号质问来源**：“既然固定 3 步这么强又便宜，为什么要进化复杂多智能体？”Pareto 前沿左端必须能演化出类似极简流！ |
| **SWE-Search** / **Darwin Gödel Machine (DGM)** | ICLR 2025 / Sakana AI 2025 | **推理期树搜索 vs 开放式自改代码进化**：SWE-Search 在单题上用 MCTS + Value/Discriminator 多智能体辩论（相对提升 23%）；DGM 让编码智能体直接修改自身 Python 工具链代码，在验证集上建进化树，SWE-bench 从 20% 涨到 50%。 | DGM 效果极震撼，但**搜索算力极其昂贵**且需要重型沙箱防自毁。 | DGM 证明了“在 SWE-bench 上做进化搜索确实能大幅涨点”，而配置级进化是高校算力可承受的轻量安全路线。 |

---

### 1.3 进化算法、多目标 Pareto 优化与执行反馈归因

| 代表论文 | 发表会议/年份 | 核心概念与方法机制 | 实验设置与关键结论 | 与本项目的对比 |
| :--- | :--- | :--- | :--- | :--- |
| **STGP** (Montana) & **NSGA-II** (Deb et al.) & **MAP-Elites** (Mouret & Clune) | Evol. Comput. 1995 / IEEE TEVC 2002 / 2015 | **强类型遗传编程（STGP）**要求子树交叉必须满足父子节点输入输出类型契约；**NSGA-II** 提出 $O(MN^2)$ 快速非支配排序与拥挤距离；**MAP-Elites** 按特征网格维护高质量多样解集。 | 进化计算三大基石。注意 NSGA-II 已知局限：**当目标值高度离散（如 5 道题成功率为 0.2 的倍数）时，大量个体同分，排序易退化为纯拼省 Token**。 | STGP 是子图端口检查的理论鼻祖；MAP-Elites 对应按缺陷类别维护档案多样性的需求。 |
| **EvoPrompt** (Guo et al.) & **EvoAgent** (Yuan et al.) | ICLR 2024 / NAACL 2025 | **LLM 充当遗传算子**：不靠规则拼接字符串，而是让大模型对两个父代 Prompt/角色做语义融合（交叉）和改写（变异）。 | 31 个 NLP 数据集与多智能体任务上最高提升 25%。 | 对比之下，当前 [operators.py](../src/evolution/operators.py) 采用确定性规则模板变异，省搜索 Token，后续可扩展可选的 LLM 语义算子。 |
| **FrugalGPT** / **RouteLLM** / **MOPO** / **Cognify** | TMLR 2023 / ICLR 2025 / 2024–2025 | **成本–质量 Pareto 前沿**：FrugalGPT 级联小大模型省 98% 成本；RouteLLM 按查询难度二元路由省 2–5 倍成本；MOPO 用 NSGA-II 搜多目标 Prompt；**Cognify** 分层搜索生成式工作流的成本–质量 Pareto 前沿。 | 确立了以 **Cost (X轴) – Accuracy (Y轴) Pareto 曲线与超体积（Hypervolume）** 评价 LLM 系统的标准范式。 | **重要提醒**：不能宣称“首次将 NSGA-II / Pareto 引入 LLM 工作流”，已有 MOPO、Cognify 等先例。 |
| **GEPA** (Agrawal et al.) | arXiv 2025.07 / ICLR 2026 | **Genetic-Pareto 反思进化**：用自然语言读取失败执行轨迹反思改写复合工作流中的各模块 Prompt，同时在**任务子集维度维护 Pareto 前沿**（保留擅长不同题型的专才配置再融合）。 | 仅用强化学习（GRPO）**1/35 的采样次数**即超越 GRPO 和 MIPROv2。 | **强烈推荐精读！** 其“提炼通用规则 + 小批量 Pareto 评估”思想极具借鉴价值。 |
| **Reflexion** / **Trace (OptoPrime)** / **TextGrad** | NeurIPS 2023 / NeurIPS 2024 / Nature 2025 | **执行反馈与文本反向传播**：Reflexion 把单测报错转成口头反思存入记忆重试当前题；Trace 与 TextGrad 把系统看成计算图，将终端报错沿边反向传播修改上游节点参数/Prompt。 | 证明结构化执行反馈远强于只给一个 0/1 分数。 | 它们用昂贵的 LLM 反向传播做归因；本项目在软件修复中用编译/测试阶段确定性信号做轻量化归因。 |
| **Who&When** (Zhang et al.) | ICML 2025 (Spotlight) | **MAS 自动故障归因基准**：在 127 个多智能体系统的失败日志上评测“谁错了（Who）”和“哪一步错了（When）”。 | **震撼结论**：哪怕用 OpenAI o1 和 DeepSeek-R1 读完整聊天轨迹，定位责任 Agent 准确率最高仅 **53.5%**，定位具体错误步仅 **14.2%**！后续工作提倡**多候选列表归因**而非强行单点定罪。 | **最强理论背书！** 直接证明了 EvoMAS 那种“让大模型读轨迹猜唯一瓶颈”不可靠，有力支撑本项目“基于确定性测试阶段 + 多候选置信度归因”的设计！ |

---

## 二、 客观审视本项目：真正的创新点 vs 必须正视的不足

### 2.1 真正站得住脚的 3 个创新点（立项与论文叙事主线）

> [!IMPORTANT]
> **核心定位策略**：不要分开宣称“首次用 NSGA-II”、“首次做模块化交叉”、“首次用测试反馈”——单拆开每一项，2024–2026 年都已有文献发表。本项目真正的创新在于 **面向仓库级代码缺陷修复（SWE-bench）的领域约束协同设计（Domain-Constrained Co-Design）**：

1. **带端口里氏替换契约与仓库写权限隔离的功能子图交叉（优于 EvoMAS & AgentSquare & ADAS）**
   - *现有方法短板*：EvoMAS 交叉锁死单一父代拓扑；ADAS 自由改代码经常运行崩溃；AgentSquare 虽有统一 I/O 接口，但仅限单 Agent 内部固定四模块，且没有软件工程的多节点子图与工作区并发冲突概念。
   - *本项目实现*：在 [operators.py](../src/evolution/operators.py) 中实现了局部有向子图 $S=(V_S, E_S, I_S, O_S)$ 的整块移植，显式执行**输入逆变（`donor_in ⊆ host_in`）、输出协变（`donor_out ⊇ host_out`）、全局唯一 `WRITE_REPO` 写权限隔离、弱连通与 Kahn 无环校验**。这使单节点子图（如 `loc_1`）能安全替换为多节点协作子图（如 `plan_a -> loc_a`），在理论上继承了强类型遗传编程（STGP），在工程上消灭了多 Agent 污染 Git 工作区的痛点。

2. **以确定性软件测试阶段替代黑盒轨迹猜测的“多候选故障归因 + 外层无环反馈路由”（优于 EvoMAS & TextGrad，获 Who&When 背书）**
   - *现有方法短板*：ICML 2025 *Who&When* 已证实，靠大模型硬读长轨迹做单点归因又贵又不准（步级仅 14.2%）；同时普通图搜索一旦给“测试 $\to$ 修复”加回边就会破坏 DAG 拓扑排序。
   - *本项目实现*：利用软件工程独有的强验证信号（`patch_apply` / `compile` / `unit_test` / `regression_test` / `timeout`），零额外 Token 提取结构化 `FailureEvidence`，映射为带 `confidence` 的多候选列表 `MutationFeedback`；并把测试回流解耦到外层 `FeedbackPolicy`（保持底层通信图严格 DAG）。

3. **面向异构缺陷难度的显式 Accuracy–Token Pareto 档案与零训练自适应检索（优于 EvoMAS 标量奖励，比 MaAS 更轻量可解释）**
   - *现有方法短板*：EvoMAS 固定权重 $\beta$ 只能收敛到单一折中点，无法兼顾像 *Agentless* 那样几千 Token 搞定的简单 Bug 和需要“规划+定位+修复+审查+验证”的重型跨文件 Bug；而 *MaAS* 需要训练超网控制器参数。
   - *本项目实现*：NSGA-II 保留从“极简低耗流”到“重型高准流”的完整前沿，推理期由 [selector.py](../src/evolution/selector.py) 按硬预算约束、Issue 难度估计 $\alpha$ 与同仓库历史表现（`repo_bonus`）直接零成本选流。

---

### 2.2 客观存在的 6 个风险与不足（其中前 3 项源码隐患已完成升级修复）

> [!TIP]
> **已修复隐患 ①（防止单题特征泄漏到全局工作流 Prompt）**：
> 初版 `_modify_prompt` / `_add_tester` 会把某道失败题的具体测试名（如 `test_separability`）和文件路径（如 `astropy/modeling/separable.py`）拼进通用工作流模板，跨题迁移时会引发 *GenProg* 式过拟合。
> **当前已升级**：在 [operators.py](../src/evolution/operators.py) 中新增 `sanitize_feedback_rationale`（正则脱敏具体路径、测试函数名与实例 ID）与 `derive_general_guideline`（按阶段与角色注入通用排错准则），并加入了防泄漏回归单测。

2. **小样本下目标值高度离散，NSGA-II 早期退化风险（已加入字典序进展分决胜修复）**
   - 受限于 SWE-bench 评测成本，训练集较小时 `resolved_rate` 台阶很粗。初版中两个 `0.0` 修复率的方案比拼时，NSGA-II 会无脑偏好只花几百 Token 秒挂的废流，吞噬已通过编译和大部分单测的潜力流。
   - **当前已升级**：在 [engine.py](../src/evolution/engine.py) 中新增 `compute_progress_score`（补丁应用 `+0.15`、编译通过 `+0.25`、单测通过率 `×0.45`、回归 `+0.10`，上限 `0.95`），并在 [nsga2.py](../src/evolution/nsga2.py) 中对效果轴采用 `(-resolved_rate, -progress_score)` 字典序支配判断与同分拥挤距离回退——既保证真实修复率绝对优先，又保护高单测通过率子代不被廉价废流淘汰。

3. **变异算子目前是确定性规则模板，缺乏 LLM 语义级改写创造力（后续优化方向）**
   - 相比 *EvoPrompt*、*AFlow*、*EvoMAS*、*GEPA* 用 Meta-LLM 生成针对性策略指令，当前 `operators.py` 的 7 种变异基于规则与模板（零搜索 Token 开销，适合做消融基线）。后续联调稳定后，可为 `modify_prompt` 增加可选的轻量 Meta-LLM 策略提炼器（其消耗单独记入“进化搜索 Token”）。

4. **全量硬跑评测耗时高（已加入可选两阶段冒烟早停机制）**
   - 若每个子代都在全部训练题上跑满，API 与时间开销极大。
   - **当前已升级**：在 `EngineConfig` 中新增可选参数 `smoke_test_size` 与 `smoke_min_progress`（Successive Halving 思想）：子代先在少量冒烟题上试跑，若 0 修复且进展分低于阈值（如补丁全部无法应用）则立即止损跳过剩余题目，且未跑满全集的个体严禁进入 `ParetoArchive`，兼顾省算力与档案指标严谨性。

5. **静态端口字段检查 $\neq$ 运行时真实输出合规**
   - `SubgraphPortSpec` 目前只做静态字段集合包含检查（`required_fields`）。成员 B 编写执行器时需强制校验前驱 Agent 输出数据是否包含约定字段，避免运行时断链。

6. **自适应选择器 `WorkflowSelector` 目前依赖手工正则启发式**
   - [selector.py](../src/evolution/selector.py) 用 Issue 长度、`.py` 出现次数、有无 `Traceback` 加权算难度 $\alpha$。后续需在验证集上检验难度估计与单 Agent 失败率的相关性，或引入轻量 Embedding 检索。

---

## 三、 大创立项与结项可能性客观评估

### 3.1 立项可能性评估

| 申报级别 | 预计成功率 | 核心加分项（绝对优势） | 潜在扣分点 / 答辩必问风险 |
| :--- | :---: | :--- | :--- |
| **校级 / 省级立项** | **85% – 95%（极稳）** | 1. **选题正中靶心**：AI4SE（大模型自动修真实开源软件 Bug + 算力降本）兼具学术前沿性与工业痛点。<br/>2. **碾压级前期基础**：已有规范 GitHub 仓库、完整 Schema/NSGA-II/算子源码与全套单测，且成员 B 已跑通本地仓库受控修复循环并压降 59% Token。 | 1. **团队仅 2 人**：需用已完成的核心模块代码证明 2 人足以按期交付。<br/>2. **API 算力经费来源**：需写明使用高性价比开源模型（Qwen3/DeepSeek）+ 两阶段冒烟早停 + 大创/课题组算力支持。 |
| **国家级立项（国创）** | **65% – 80%（中高）** | 同上，且项目文档严谨区分了 EvoMAS 原有机制与本项目的增量假设，学术规范度高。 | 受学院指标、导师往年带队记录与答辩通俗度影响较大；答辩宜用“1 张架构图 + 1 个真实 Bug 省钱修好案例”直观展示。 |

### 3.2 结项与评优可能性评估

* **按期合格结项：90% 以上** —— 只要成员 B 接通多角色执行器（B3），在 20～30 道 SWE-bench 小子集上跑出完整进化数据，整理出原型系统 + 实验报告 + **申请 1 项软件著作权（软著）**，即可稳妥结题。
* **冲击“优秀结项”或发表正式学术论文：55% – 70%（关键在时间窗口管理）** —— 国际会议/核心期刊审稿周期普遍需 3～6 个月，建议在未来 1～2 个月内跑完 30～50 题核心消融实验，第 4～5 个月投出会议论文（如 APSEC、COMPSAC、ISSRE、SANER 或顶会 Workshop），同时申请软著保底。

---

## 四、 分级精读书单（共 12 篇，按优先级排序）

### 第一梯队：必读精读（4 篇，直接决定方法深度与实验成败）
1. **EvoMAS** — *Evolutionary Generation of Multi-Agent Systems* (Hu et al., Amazon Science, PMLR v306, 2026)
2. **GEPA** — *GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning* (Agrawal et al., 2025 / ICLR 2026)
3. **Agentless** — *Agentless: Demystifying LLM-based Software Engineering Agents* (Xia et al., FSE 2025)
4. **Who&When** — *Which Agent Causes Task Failures and When? On Automated Failure Attribution of LLM Multi-Agent Systems* (Zhang et al., ICML 2025 Spotlight)

### 第二梯队：相关工作与写法对照必读（5 篇，写论文 Related Work 与对标用）
5. **AFlow** — *AFlow: Automating Agentic Workflow Generation* (Zhang et al., ICLR 2025 Oral)
6. **AgentSquare** — *AgentSquare: Automatic LLM Agent Search in Modular Design Space* (Shang et al., ICLR 2025)
7. **MaAS** — *Multi-agent Architecture Search via Agentic Supernet* (Zhang et al., ICML 2025)
8. **MASS** — *Multi-Agent Design: Optimizing Agents with Better Prompts and Topologies* (Zhou et al., ICLR 2026)
9. **RepairAgent** — *RepairAgent: An Autonomous, LLM-Based Agent for Program Repair* (Bouzenia et al., ICSE 2025) / **AutoCodeRover** (ISSTA 2024)

### 第三梯队：经典理论奠基选读（3 篇，夯实算法功底与防坑意识）
10. **NSGA-II 原论文** — *A Fast and Elitist Multiobjective Genetic Algorithm: NSGA-II* (Deb et al., IEEE TEVC, 2002)
11. **APR 过拟合经典批判** — *Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair* (Smith, Barr, Le Goues, Brun, ESEC/FSE 2015)
12. **MetaGPT** — *MetaGPT: Meta Programming for a Multi-Agent Collaborative Framework* (Hong et al., ICLR 2024)
