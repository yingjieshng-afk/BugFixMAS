# BugFixMAS 4 仓库 20 题高难度（含多文件/跨函数）跨仓库进化实验报告

**生成日期**：2026-11-27  
**工程目录**：`/home/eternity/ai_projects/BugFixMAS`（任务集与评测器同步沉淀至 `/home/eternity/swe_bench_b`）  
**运行入口**：`./scripts/run_unified.sh scripts/verify_bugfixmas_e2e.py --stage evolve --suite 20 --pop-size 3 --generations 1 --smoke-test-size 6 --seed 42`  
**评测规模**：6 个工作流 × 20 道跨仓库题 = **120 次真实 LLM 端到端评测**（总耗时 `1783.59s`）  
**单测与冒烟回归**：`BugFixMAS` `42 passed`、`swe_bench_b` `43 passed`、确定性 F2P 冒烟 **20/20 全通过**（`outputs/f2p_smoke_20tasks.json`）

---

## 一、20 题高难度跨仓库任务集全景（4 仓库 × 5 题）

任务集已固化于双仓 `src/dataset/f2p_patch_evaluator.py`（`CROSS_REPO_F2P_TASK_IDS`），在保留前 12 题的基础上新增 **4 道真实多文件协同缺陷**（`extra_relpaths` + 双文件联合 `bug_patch`）与 **4 道单文件跨函数耦合缺陷**（双 hunk 联动修复）：

### 1.1 新增 8 道高难度任务（#13–#20）

| # | 仓库 | Task ID | 难度类别 | 涉及文件 | 耦合缺陷摘要 |
| :-: | :--- | :--- | :---: | :--- | :--- |
| 13 | `requests` | `requests__f2p_basic_auth_native_chain` | **多文件** | `src/requests/auth.py` + `src/requests/_internal_utils.py` | `_basic_auth_str` 分隔符误为 `b";"` + `to_native_string` 对 bytes 误用 `str()` |
| 14 | `requests` | `requests__f2p_dict_header_unquote` | **跨函数** | `src/requests/utils.py`（2 hunks） | `parse_dict_header` 无值键误设为 `""` + `unquote_header_value` UNC 条件 `or` 误为 `and` |
| 15 | `sympy` | `sympy__f2p_digits_palindromic_chain` | **多文件** | `sympy/ntheory/digits.py` + `sympy/utilities/iterables.py` | `digits.is_palindromic` 起始索引 `0` 未跳过进制位 + `iterables.is_palindromic` 漏检偶数长中心对 |
| 16 | `sympy` | `sympy__f2p_iproduct_coupled` | **跨函数** | `sympy/utilities/iterables.py`（2 hunks） | `_iproduct2` 下界偏移 `n-len(elems1)+2` 漏项 + `iproduct` 单迭代器误 `yield e` |
| 17 | `sqlfluff` | `sqlfluff__f2p_ini_nested_config` | **多文件** | `src/sqlfluff/core/config/ini.py` + `src/sqlfluff/core/helpers/dict.py` | `load_ini_string` 未按 `.` 拆分键名 + `records_to_nested_dict` 遍历 `key[:-2]` 丢层 |
| 18 | `sqlfluff` | `sqlfluff__f2p_file_helpers_coupled` | **跨函数** | `src/sqlfluff/core/helpers/file.py`（2 hunks） | `get_encoding` UTF-8 BOM 误返 `"utf-8"` + `iter_intermediate_paths` `is_dir()` 取反 |
| 19 | `astropy` | `astropy__f2p_shapes_deprecated_chain` | **多文件** | `astropy/utils/shapes.py` + `astropy/utils/decorators.py` | `check_broadcast` 遗漏 `reversed(shape)` 右对齐 + `deprecate_function` 颠倒告警类型 |
| 20 | `astropy` | `astropy__f2p_state_context_coupled` | **跨函数** | `astropy/utils/state.py`（2 hunks） | `ScienceState.set` 先覆写再建上下文 + `_ScienceStateContext.__exit__` 反向赋值 |

*(注：前 12 题为原 4 仓库 × 3 题基础与双点边界缺陷，见 `outputs/pareto_front_12tasks/report_12tasks.md`。)*

---

## 二、6 个工作流在 20 题上的真实实测全景对比

| 工作流 ID | 来源 (`lineage`) | 20 题通过数 / 率 | 平均 Total Tokens | 原 12 题 | 4 多文件题 | 4 跨函数题 | 重试救回 | 未通过任务 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`wf_minimal_2stage__g0003`** ⭐ | `seed:wf_minimal_2stage`（Pareto 胜出） | **`19/20 (95.0%)`** | **`2922.05`** | `12/12` | **`4/4`** | `3/4` | `0` | `file_helpers_coupled` (`test_failed`) |
| `wf_minimal_2stage__g0004` | `crossover(sg_loc_min, sg_loc)` | **`19/20 (95.0%)`** | `3129.10` | `12/12` | **`4/4`** | `3/4` | `1` | `iproduct_coupled` (`empty_patch`) |
| `wf_minimal_2stage__g0006` | `mutate[modify_prompt@fix_min]` | `18/20 (90.0%)` | `3123.20` | `11/12` | **`4/4`** | `3/4` | `0` | `flatten_levels`, `iproduct_coupled` |
| `wf_repair_baseline__g0001` | `seed:wf_repair_baseline`（4 阶段） | `18/20 (90.0%)` | `3856.10` | `11/12` | **`4/4`** | `3/4` | `1` | `flatten_levels`, `iproduct_coupled` |
| `wf_repair_baseline__g0005` | `crossover(sg_loc_min, sg_loc)` | `16/20 (80.0%)` | `4065.70` | `11/12` | **`4/4`** | `1/4` | `2` | `dict_diff`, `dict_header_unquote`, `iproduct_coupled`, `file_helpers_coupled` |
| `wf_deep_5stage__g0002` | `seed:wf_deep_5stage`（5 阶段） | `18/20 (90.0%)` | `5695.80` | `12/12` | **`4/4`** | `2/4` | `2` | `iproduct_coupled`, `file_helpers_coupled` |

---

## 三、核心实验洞见（面向大创汇报与成员 A 联调）

1. **多文件协同补丁引擎 100% 稳健**：
   - 在全部 120 次真实跨仓库评测中，实现 **`0` 次 `patch_apply_failed`**、总通过率 **`108/120 (90.0%)`**；
   - 新增的 4 道真正多文件协同任务（同时修改 2 个文件）在全部 6 个工作流上取得 **`24/24 (100%)`** 全通过，充分验证了 `_build_multi_file_context()` 与 `_apply_multi_edit_blocks()` + `git diff -- *relpaths` 机制的通用性与可靠性。
2. **成功打破 100% 天花板，构建出具备真实区分度的基准**：
   - 新增高难跨函数耦合题有效拉开了不同拓扑与提示词策略的能力差距：`sympy__f2p_iproduct_coupled`（仅 `1/6` 通过）、`sqlfluff__f2p_file_helpers_coupled`（`3/6`）、`sympy__f2p_flatten_levels`（`4/6`）、`requests__f2p_dict_header_unquote`（`5/6`）。
   - 更关键的是，**20/20 题全部被实证可解**——`wf_minimal_2stage__g0003`（解出 `iproduct_coupled`）与 `wf_minimal_2stage__g0004`（解出 `file_helpers_coupled`）形成严格互补、联合覆盖 **20/20 (100%)**，直接支撑成员 A 的 `WorkflowSelector (A7)` 按任务/仓库自适应路由多工作流前沿的设计价值！
3. **跨规模演进对比（2 题 → 12 题 → 20 题）**：
   - Pareto 最优 2 阶段工作流 `wf_minimal_2stage__g0003` 在 20 题上达到 **`95.0%` 解决率（`requests 5/5`, `sympy 5/5`, `sqlfluff 4/5`, `astropy 5/5`，`progress_score=0.97`）**，平均总消耗仅 **`2922.05` tokens**：
     - 相比 4 阶段基线（`90.0%, 3856.10 tok`）：解决率 **`+5.0pp`**，Token 降耗 **`-24.2%`**；
     - 相比 5 阶段深度流（`90.0%, 5695.80 tok`）：解决率 **`+5.0pp`**，Token 降耗 **`-48.7%`**。
   - 同时发现，对于需要单文件同时输出 2 个跨函数修改块的高难任务（如 `iproduct_coupled` / `file_helpers_coupled`），当 `reviewer` 引入额外长对话轮次或预算偏紧时更容易漏改第二个 hunk；后续可重点探索「多轮 tester 驱动定向补齐未修复断言」的 3 阶段（`localizer -> repair -> tester`）结构。

---

## 四、Pareto 最优 `wf_minimal_2stage__g0003` 20 题分任务实测明细

| # | 任务 ID | 仓库 | 类别 | 结果 | Input | Output | Total Tokens |
| :-: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| 1 | `requests__f2p_super_len` | `requests` | 单文件 | ✅ | `2805` | `123` | `2928` |
| 2 | `requests__f2p_encoding_headers` | `requests` | 单文件 | ✅ | `2670` | `113` | `2783` |
| 3 | `requests__f2p_case_insensitive_dict` | `requests` | 单文件双点 | ✅ | `2367` | `227` | `2594` |
| 4 | `sympy__f2p_is_palindromic` | `sympy` | 单文件 | ✅ | `2560` | `182` | `2742` |
| 5 | `sympy__f2p_flatten_levels` | `sympy` | 单文件 | ✅ | `2832` | `269` | `3101` |
| 6 | `sympy__f2p_ordinal_teens` | `sympy` | 单文件双点 | ✅ | `2838` | `191` | `3029` |
| 7 | `sqlfluff__f2p_findall` | `sqlfluff` | 单文件 | ✅ | `2303` | `190` | `2493` |
| 8 | `sqlfluff__f2p_dict_diff` | `sqlfluff` | 单文件双点 | ✅ | `3020` | `215` | `3235` |
| 9 | `sqlfluff__f2p_slice_overlaps` | `sqlfluff` | 单文件双点 | ✅ | `1715` | `179` | `1894` |
| 10 | `astropy__f2p_minversion` | `astropy` | 单文件 | ✅ | `2754` | `106` | `2860` |
| 11 | `astropy__f2p_homogeneous_list` | `astropy` | 单文件 | ✅ | `1484` | `189` | `1673` |
| 12 | `astropy__f2p_isinstancemethod` | `astropy` | 单文件 | ✅ | `2350` | `175` | `2525` |
| 13 | `requests__f2p_basic_auth_native_chain` | `requests` | **多文件** | ✅ | `3517` | `235` | `3752` |
| 14 | `requests__f2p_dict_header_unquote` | `requests` | **跨函数** | ✅ | `3081` | `219` | `3300` |
| 15 | `sympy__f2p_digits_palindromic_chain` | `sympy` | **多文件** | ✅ | `3375` | `245` | `3620` |
| 16 | `sympy__f2p_iproduct_coupled` | `sympy` | **跨函数** | ✅ | `2835` | `308` | `3143` |
| 17 | `sqlfluff__f2p_ini_nested_config` | `sqlfluff` | **多文件** | ✅ | `3634` | `210` | `3844` |
| 18 | `sqlfluff__f2p_file_helpers_coupled` | `sqlfluff` | **跨函数** | ❌ (`test_failed`) | `2594` | `260` | `2854` |
| 19 | `astropy__f2p_shapes_deprecated_chain` | `astropy` | **多文件** | ✅ | `3646` | `232` | `3878` |
| 20 | `astropy__f2p_state_context_coupled` | `astropy` | **跨函数** | ✅ | `1861` | `332` | `2193` |
| **汇总** | **20 题全量（4 仓库 × 5 题）** | **4 仓库** | **全覆盖** | **19/20 (`95.0%`)** | **均值 `2712.0`** | **均值 `210.0`** | **均值 `2922.05`** |
