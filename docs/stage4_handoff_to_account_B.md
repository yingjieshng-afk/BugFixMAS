# BugFixMAS 阶段三收官与阶段四（Astra Build 2 交互式多文件修复）全盘交棒任务书（`[账号A] → [账号B]`）

> **交棒时间**：2026-12-05 21:35  
> **接管范围**：全盘移交项目后续全部工程研发、实验调度、结果审计与代码/文档归档主导权至 **`[账号B]`**（本交棒同步释放 `[账号A]` 全部文件锁）。  
> **代码基线**：`/home/eternity/ai_projects/BugFixMAS` 分支 `dev-eval`（待本地认证后可执行 `git push origin dev-eval --tags` 同步至 GitHub `origin`，含冻结标签 `v3.0-stage3-prereg-frozen`）。  
> **工程红线（持续生效）**：
> 1. `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（严禁修改，单测自动守卫）；
> 2. 评测通道 100% 独占 DashScope `OPENAI_API_KEY`（严禁将 `GPT_ADVISOR_API_KEY` 用于任何实验评测）；
> 3. 严禁写入或污染历史基线缓存 `outputs/phase5_eval_cache.json`；
> 4. 严禁向外部 `gpt-6.2-astra` / `gpt-6.2-sol` 粘贴核心源码、私有提示词或内部类名。

---

## 一、已完成工作与全量资产清点（已落盘并镜像至 `stage3_b_work/inputs/`）

### 1. Stage 3 预注册封盲确认集（Option A, `v3.0-FROZEN`）—— 100% 闭环归档
- **原始数据**：`outputs/stage3_confirm/branch_table.jsonl`（**`1,510 / 1,510`** 唯一分支，`0` 重复、`0` 报错，总花费 `$0.6841` USD）；已镜像至 `/home/eternity/swe_bench_b/stage3_b_work/inputs/outputs/stage3_confirm/`。
- **正式裁决（[`docs/results/stage3_confirm/CONFIRM_FINAL_REPORT.md`](./results/stage3_confirm/CONFIRM_FINAL_REPORT.md)，已按 Astra 3 项统计措辞修订）**：
  - **`PRACTICAL_SUPERIORITY_RULED_OUT`**（任务级推断单元 `m = 146` D1 题，估计量为单次抽样期望解决率）：
    - `A3v3_scope_complete_stack (11.42%)` vs `A0_cheap_stack (10.50%)`：`+0.91 pp`，优效 `p_1s = 0.3003`，**±5 pp TOST `p = 0.0001`**，BCa 95% CI `[-1.14, +3.88] pp`；
    - `A3v3_scope_complete_stack (11.42%)` vs `A2_cheap_lexical (11.19%)`：`+0.23 pp`，优效 `p_1s = 0.5000`，**±5 pp TOST `p < 0.0001`**，BCa 95% CI `[-1.60, +2.51] pp`；
    - 联合优效 IUT `p_1s = 0.5000`；全量 196 题 E2E 单次抽样解决率 `A_STOP 17.35% → A0 18.54% → A2 19.05% → A3v3 19.22%`。
  - **已保留实测资产**：`A3v3` 相对 Lexical 节省 **`51.8%`** 切片 token（`520` vs `1,079`）、低 **`18.6%`** 重试成本、空补丁较 Default 减少 **`32.9%`**；**按 Astra Q4 结论冻结保留为低成本基线即可，不再投入专项优化周期**。
- **预注册 §4.2.4 30 题 `repo_search` 零先验辅助切片（[`AUX_REPOSEARCH_REPORT.md`](./results/stage3_confirm/AUX_REPOSEARCH_REPORT.md)，`$0.1535`，0 报错）**：
  - 冻结协议见 [`docs/plans/stage3_aux_reposearch_protocol.md`](./plans/stage3_aux_reposearch_protocol.md)，脚本 [`scripts/run_stage3_aux_reposearch.py`](../scripts/run_stage3_aux_reposearch.py)。
  - 零先验定位命中 `26/30 (86.7%)`（`4` 题失败保留在分母）；全 30 题 E2E 探索排序 `A_STOP 16.67% < A0 18.89% < A2 22.22% < A3v3 25.56%`（`A3v3 - A0 = +6.67 pp` E2E / `+9.09 pp` D1，`$/fix = $0.00698` 全场最低）。仅作探索线索与协议闭环，不推翻 G1 主裁决。

### 2. Gate G2 验证器失真、选择天花板与独立探针审计 —— 100% 闭环归档
- **零 API 成本选择天花板与功效体检（[`G2_FEASIBILITY_AND_POWER_AUDIT.md`](./results/stage3_confirm/G2_FEASIBILITY_AND_POWER_AUDIT.md)，脚本 [`scripts/audit_stage3_g2_feasibility.py`](../scripts/audit_stage3_g2_feasibility.py)）**：
  - Confirm-196 单臂可部署选池（`att0 + k=3`）全任务事后最优选择天花板仅 **`+1.53 pp`（`3/196` 题）**；按 60% 捕获率 + 0.3 pp 回退测算，80% 功效检验 $\Delta > 0$ 需 `1,966` 题、检验 $\Delta > +1.0\text{ pp}$ 数学不可行 -> **彻底放弃做重试候选排序器**。
- **独立盲测行为探针实验（[`G2_INDEPENDENT_PROBE_REPORT.md`](./results/stage3_confirm/G2_INDEPENDENT_PROBE_REPORT.md)，`$0.0958`，`N = 155`，0 报错，脚本 [`scripts/run_stage3_g2_probe_experiment.py`](../scripts/run_stage3_g2_probe_experiment.py)）**：
  - 历史 Dev-55 上 `any_pass` 看似强效（`F1 0.550 → 0.766, r +0.305 → +0.550, McNemar 9:2, p=0.0654`），但在 Confirm-100（全部 50 D2 + 盲抽 50 D1）上彻底失灵：D2 误杀真通过率（`strict 61.9%` / `any_pass 47.6%`）高于拦截假通过率（`51.7%` / `44.8%`），门禁后 FDP 反升至 `63.6% / 59.3%` -> **立即禁用廉价探针一票否决权（Veto）**。

### 3. 全阶段汇总主文档（已入库 commit `ef9f4ea`）
- 主总纲：[`docs/BUGFIXMAS_FULL_PROGRESS_AND_FINDINGS_20261205.md`](./BUGFIXMAS_FULL_PROGRESS_AND_FINDINGS_20261205.md)（以 `final_results_for_application.md` 与 `FINAL_PUBLICATION_TABLES.md` 为起点整合 Stage 1–3 全量实证）。
- 两次 `gpt-6.2-astra` 脱敏技术评审原文：
  - `handoff/inbox/ASTRA_REVIEW_20261205_CONFIRM_VERDICT.md`
  - `handoff/inbox/ASTRA_REVIEW_20261205_NEXT_TECH_ROADMAP.md`（纯技术路线图，**下一步工作核心指南**）

---

## 二、Astra 体检 1+2 裁决与 Build 2 首个突破（刚完成）

### 1. 体检 1+2 结论（[`docs/results/stage3_confirm/ASTRA_AUDIT12_REPORT.md`](./results/stage3_confirm/ASTRA_AUDIT12_REPORT.md)，`$0.0186`）
- **体检 1（探针在 `base` / `att0` / 官方 `gold_patch` 三方裁决）**：在 `21` 道 Confirm D2 隐藏通过题上，**`21/21`（100.0%）** 拒收 `att0` 的有效探针在官方 `gold_patch` 上也全部失败（`0/21` 抓到真缺陷）；在 `10` 道隐藏失败对照题上，拒收探针中也有 `6/7`（85.7%）同样在 `gold_patch` 上失败！
- **体检 2（Prompt 来源与全零题结构对比）**：
  - Confirm-196 Prompt 中位数仅 **`104` 字符（1 行 commit 标题，0% 代码示例，0% 报错栈）**；
  - `121` 道 Confirm D1 全零题 vs `25` 道已解题的结构鸿沟：**`is_multi_file = 22.3% vs 4.0%`**（5.6×）、**`exceeds_r35 = 62.0% vs 20.0%`**（3.1×）、`gold_patch` 改动行数中位数 `17` 行 / `p75 = 47` 行（已解题仅 `9` 行 / `p75 = 13` 行），且 **54.5% 根本无 `#issue` 引用**，但 **100%（121/121）本地 base 仓自带邻近单元测试** -> 按 Astra 分支条件，**直接推进 Build 2（有界执行驱动多文件交互修复循环）**！

### 2. 已落地的 Build 2 交互式多文件修复 Agent 与重大环境踩坑修复
- **核心代码（已通过单测）**：
  - [`src/evaluation/interactive_repair_agent.py`](../src/evaluation/interactive_repair_agent.py)：提供 7 个工具（`search_code`、`read_file`、事务性带 `py_compile` 自动回滚的 `edit_file`、`run_python`、`run_pytest`、`get_diff`、`finish`），支持 DeepSeek DSML 原生工具调用与 JSON 格式，内置：
    1. **精确仓环境解析**：调用 `f2p._resolve_python_executable` 与 `f2p._worktree_env`；
    2. **严格反作弊护栏（`_FORBIDDEN_PYTHON_RE`）**：`run_python` 硬拦截 `subprocess / git / pip / shell`，并从 Prompt 剥离含提交哈希的 `task_id`；
    3. **首轮预载**：自动预载目标锚点 ~95 行与邻近 pre-fix 单测文件路径；
    4. **评估器防崩溃兜底**：安全捕获因无限递归补丁触发的 import guard `RuntimeError`。
  - 单测：[`tests/test_interactive_repair_agent.py`](../tests/test_interactive_repair_agent.py)（4 项单测覆盖 DSML 解析、语法错误自动回滚、搜索/读文件、反作弊拦截）。
- **已修复的重大环境污染事件（极其重要，请 `[账号B]` 务必知悉！）**：
  - 首轮未禁 `pip` 时，`B2_Flash` 在 `20:29–20:31` 往 `/home/eternity/miniconda3/envs/swe_bench_b` 里误装了 `mpmath` 与 `sqlfluff` 11 个依赖，导致 `F2PPatchEvaluator._resolve_python_executable` 不再回退到带 `hypothesis` 的 `/home/eternity/miniconda3/bin/python`，造成所有 SymPy pytest 误报 `ImportError: hypothesis`。
  - **已彻底修复还原**：上述 11 个包已全部从 `swe_bench_b` 卸载完毕（确认 Stage 3 Confirm-196 / Aux-30 / G2-Probe 均在污染前完成，100% 干净）。
- **零成本重算已验证的 Build 2 真实突破（极其振奋！）**：
  - 还原环境后，对 `20` 道此前静态 10 次重试全部 **`0/20 (0.0%)`** 的 Confirm 全零题上已生成的补丁做零 API 成本重算：
    - **`B2_Flash` (`deepseek-v4.1-flash`) 已攻克 `4 / 20 (+20.0 pp!)`**（2 道 Non-Challenge：`sympy-30950`, `sympy-cf28b6da3` + **2 道 Challenge `>r35`：`sympy-c7d16ea06`, `sympy-cfbb63340`**，单题均价 `~$0.011`），**而且这还是在循环内部 `run_pytest` 处于 `hypothesis` 报错受损状态下跑出来的！**
    - **`B2_Plus` (`qwen-plus`)** 在前 11 道已完成题中攻克 `2/11`（`sympy-30950`, `sympy-cf28b6da3`，与 `B2_Flash` 完全重叠且贵 `3.5×`）。
  - 旧的受损轨迹已单独归档备份为 `outputs/stage4_build2_triage/triage20_broken_pytest_backup.jsonl`，主路径 `triage20_results.jsonl` 已清空，方便 `[账号B]` 直接以完全正常的 `run_pytest` 环境重跑干净版！

---

## 三、`[账号B]` 接管后的清晰执行路线（严格遵循 Astra 技术路线图）

### Step 1（立即执行，预计 10 分钟、`$0.15`）：干净环境重跑 Build 2 20 题全零题分诊（`B2_Flash` 优先）
现在 `swe_bench_b` 已还原且 `run_pytest` 正常可用、反作弊拦截已生效，先跑通 `B2_Flash`（20 题仅 `~$0.15`），再按需补 `B2_Plus` 或探索 DashScope 强编码模型（如测试 `qwen-max` 或检查 DashScope 可用 `qwen3-coder-plus`）：
```bash
./scripts/run_unified.sh -u scripts/run_stage4_triage_build2.py --arms B2_Flash
```
- **验收观察点**：记录干净 `run_pytest` 下 `B2_Flash` 在 20 道静态 `0/20` 全零题上的突破率（此前受损环境已达 `4/20 = +20 pp`，预期干净环境进一步提升），同时检查失败轨迹里的首个失败点（是否缺少多文件引用追踪？是否 `max_steps=16` 不够？还是契约缺失？）。

### Step 2（核心升级，Astra Rank 2 达标验证）：50 题无条件配对 Pilot（Build 2 vs 静态冻结基线）
若 Step 1 干净分诊在全零题上稳定 `>= 4/20 (+20 pp)`，立即按 Astra 规范设计并执行 **50 题无条件配对 Pilot**（从 Confirm-196 中按仓库分层盲抽 50 题，包含原本静态能解与不能解的题，**绝不丢弃定位失败/超时/回退**，冻结单题美元与耗时上限）：
- 对比臂（同起点、同 Prompt、同 DashScope 通道）：
  1. `Static_ScopeV3_Frozen`（冻结基线，含等花费多次采样对照）；
  2. `Build2_Interactive_Flash`（有界执行驱动多文件交互循环，必要时做 2 项针对性强化：
     - **多文件引用定位增强**：在 `search_code` 中补充 AST 符号定义/调用者查询工具，专门攻克 `0/28` 多文件壁垒；
     - **聚焦邻近测试自动引导**：首步自动提示与目标函数名最匹配的 pre-fix base test 函数名，让 Agent 1 步拿到真实 API 契约，避免盲猜！）。
- **Astra 硬淘汰门禁（Kill Rule）**：
  - 整体无条件 50 题隐藏解决率相对静态基线净增 **`>= +10 pp`**，**或**预声明 Challenge 面板净增 **`>= +10 pp`** 且整体无回退；否则停止继续扩张循环。

### Step 3（条件触发，Astra Rank 3）：在跑通的 Build 2 接口上验证强编码模型停滞态升阶
仅当 Step 2 的 Build 2 工具与写回接口彻底跑稳后，才在**同一套工具接口**上测试 DashScope 强编码模型（如 `qwen-max` / `qwen3-coder-plus`）对停滞状态（如“已应用 1 次有效编辑但仍复现失败或 8 步无进展”）的单一确定性触发升阶：
- 先小规模对比全便宜 vs 全强模型，再对触发态等剩余预算配对对比“继续便宜 vs 升阶”；
- **Kill Rule**：端到端净增 `< +10 pp` 且未能消除 `>= 50%` 停滞失败类（或边际 `$/extra_solve` 过高）则果断砍掉。

### Step 4（GitHub 同步提醒）
本机终端尚未配置 GitHub HTTPS/SSH 凭据，当前本地 `dev-eval` 已提交全部 Stage 3–4 资产；用户认证后运行 `git push origin dev-eval --tags` 即可一次性同步至远端。
