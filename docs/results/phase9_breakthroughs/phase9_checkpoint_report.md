# BugFixMAS 第九阶段（Phase 9）阶段收官与断点归档报告

- **归档时间**：2026-11-29 23:47:38 (+08:00)
- **执行账号**：`[账号B]`（代码分支：`dev-eval`，`src/interfaces/schema.py` 零改动，全量回归单测 `70/70` 通过）
- **评测缓存完整性**：`outputs/phase5_eval_cache.json` 共 **4,709** 条记录（历史基线 `4,513` 条 100% 完好无损；新增隔离 Profile `hetero_phase9_norepro_v1` `60` 条、`hetero_phase9_repro_v1` `136` 条；遥测缓存 `66` 条）。

---

## 一、已完成模块与里程碑总览

1. **Phase I 四大结构性突破离线工程（100% 完成，`70/70` 单测全绿）**：
   - **I-1 契约收口与 B-7 清理**：彻底清理写死解释器路径，实装 `strict_single_writer=True` 单写者隔离（阻断 `reviewer` 直接改写工作区并转 `REJECT` 回流 `repair`）及 `context_bus[data_key]` 端口字段校验。
   - **I-2 零泄漏复现测试合成（`repro_tester`）**：在不可见隐藏 `test_patch` 条件下基于公开 Issue 与原始 Buggy 源码合成 `_bugfixmas_repro.py`，通过原始 Buggy 状态防幻觉门禁后对候选补丁执行 `py_compile -> repro_script -> module_pytest` 双门禁校验，并在 `finally` 中清理临时脚本确保零 `git diff` 污染。
   - **I-3 原生 USD 成本轴与分层 Niche 专才保底**：支持 `cost_metric='usd'`（`micro-USD`）与 `ParetoArchive(niche_slots=2)` 高难子集专才保底，并使 `LearnedWorkflowSelector` 原生对齐 `micro-USD` 后验成本估计。
   - **I-4 零先验全仓多跳检索（`localization_mode='repo_search'`）**：只读沙箱 `list_repo_files` / `search_code` / `outline_python_file` / `read_file_span` 工具链 + 隐藏测试拒绝名单 + 3 轮 ReAct 检索定位。
   - **I-5 跨 4 仓库 35 道 100% 原生历史真题库**：新增 `requests`(+5)、`sqlfluff`(+5)、`astropy`(+5) 共 15 道真实历史 PR 修复真题，确定性黄金补丁门禁 **`15/15`（100%）通过**，与 20 道官方 SymPy 历史真题组成零交集 `Train-20` / `Unseen Holdout-15`。

2. **Phase II 真机实验进展**：
   - **Exp 9A（突破 ① `repro_tester` 受控消融，Unseen Native-Holdout-15）**：**100% 完整收官**。
   - **Exp 9B（跨 4 仓 35 题多种子进化大考）**：**已完成全部静态基线（Group A / B-2 / B-4 / B-5 / Flagship）Holdout-15 闭卷评测** 及 `Train-20` 前序种子单题级缓存落盘，支持零 API 损耗秒级断点续跑。
   - **Exp 9C（`repo_search` 零先验多跳检索盲测）**：驱动与单测已就绪，待续跑。

---

## 二、Exp 9A 完整实验结果（Unseen Native-Holdout-15 受控消融）

| 工作流组 | Repro OFF 修复率 | Repro ON 修复率 | 净跃升 (Δ) | 有效复现率 (`valid_repro`) | 假阳性拦截数 | 单题均价 (ON, USD) | 单修复成本 (ON, USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Group_B4_Standard4Stage` | 8/15 (53.3%) | **8/15 (53.3%)** | **+0.0 pp** | 14/15 (93.3%) | 8 | $0.00262 | $0.00491 |
| `Group_B5_Deep5Stage` | 5/15 (33.3%) | **9/15 (60.0%)** | **+26.7 pp** | 13/15 (86.7%) | 6 | $0.00419 | $0.00697 |
| `Flagship_Max_3Stage` | 8/15 (53.3%) | **7/15 (46.7%)** | **-6.7 pp** | 13/15 (86.7%) | 6 | $0.00999 | $0.02141 |
| `Group_H_EvolvedTester` | 7/15 (46.7%) | **11/15 (73.3%)** | **+26.7 pp** | 12/15 (80.0%) | 5 | $0.00093 | $0.00127 |
| **四组配对汇总 (Pooled N=60)** | **28/60 (46.7%)** | **35/60 (58.3%)** | **+11.7 pp** | **52/60 (86.7%)** | **25** | — | — |

### 核心实证发现
- **高可靠防幻觉复现合成**：在完全屏蔽隐藏 `test_patch` 的前提下，首轮合成复现脚本在原始未打补丁 Buggy 快照上的有效复现率高达 **`86.7%`（`52/60`）**，累计拦截 **`25`** 次“旧回归测试全过但当前 Issue 未修好”的假阳性候选补丁。
- **进化工作流闭卷修复率冲上 `73.3%`**：`Group_H_EvolvedTester`（`wf_minimal_2stage__g0018`）开启 `repro_tester` 后，未见盲测集修复率由 `46.7%`（`7/15`）飙升至 **`73.3%`（`11/15`，`+26.7 pp`）**——其中跨三仓原生盲测题 **`5/5`（`100%`）** 全过、官方 SymPy 历史盲测题达 **`6/10`（`60.0%`）**，且单修复真实美元成本反而由 `$0.001365` 下降至 **`$0.001271`**（比 `Flagship_Max_3Stage` 便宜 **16.8 倍**，修复率还高出 **+26.6 pp**）。
- **深层静态流显著受益**：`Group_B5_Deep5Stage` 修复率同样由 `33.3%`（`5/15`）跃升至 **`60.0%`（`9/15`，`+26.7 pp`）**，新增攻克 `sympy-24443`、`requests-6628`、`sqlfluff-8871`、`astropy-19106`。

---

## 三、Exp 9B 已落盘基线对照（Unseen Native-Holdout-15，启用 `repro_tester`）

| 基线/对照组 | Unseen Holdout-15 修复率 | 平均 Token | 单题均价 (USD) | 单修复真实成本 (USD) |
| :--- | :---: | :---: | :---: | :---: |
| `Group_A_SingleAgent` | 7/15 (46.7%) | 1185.7 | $0.00019 | $0.00042 |
| `Group_B2_Minimal2Stage` | 7/15 (46.7%) | 3806.2 | $0.00142 | $0.00305 |
| `Group_B4_Standard4Stage` | 8/15 (53.3%) | 8633.8 | $0.00262 | $0.00491 |
| `Group_B5_Deep5Stage` | 9/15 (60.0%) | 11799.1 | $0.00419 | $0.00697 |
| `Flagship_Max_3Stage` | 7/15 (46.7%) | 7995.3 | $0.00999 | $0.02141 |
| **`Group_H_EvolvedTester` (Exp 9A 参照)** | **11/15 (73.3%)** | **5895.0** | **$0.00093** | **$0.00127** |

---

## 四、后续无缝恢复指令（零重复计费）

所有已跑完的单题评测与遥测记录均已原子持久化于 `outputs/phase5_eval_cache.json` 与 `outputs/phase9_breakthroughs/phase9_telemetry_cache.json`。下次继续实验仅需执行：

```bash
cd /home/eternity/ai_projects/BugFixMAS
# 1. 续跑 Exp 9B（自动秒级命中已完成的 Holdout-15 基线与 Train-20 种子缓存）
./scripts/run_unified.sh scripts/run_phase9_breakthrough_experiments.py --step exp9b_native35 --seeds 42 100 --pop-size 6 --generations 3 --smoke-test-size 6
# 2. 运行 Exp 9C（零先验全仓多跳检索盲测）
./scripts/run_unified.sh scripts/run_phase9_breakthrough_experiments.py --step exp9c_reposearch
```
