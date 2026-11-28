# BugFixMAS 4 仓库 12 题跨仓库多目标进化实验报告

**生成日期**：2026-11-27  
**工程目录**：`/home/eternity/ai_projects/BugFixMAS`（任务集同步沉淀至 `/home/eternity/swe_bench_b`）  
**运行入口**：`./scripts/run_unified.sh scripts/verify_bugfixmas_e2e.py --stage evolve --suite 12 --pop-size 3 --generations 1 --smoke-test-size 4 --seed 42`  
**总耗时**：`648.61s`（6 个唯一工作流 × 12 题 = **72 次真实跨仓库 LLM 评测**）

---

## 一、扩充后的 4 仓库 12 题跨仓库 F2P 任务集

全部 12 题已固化在 `src/dataset/f2p_patch_evaluator.py`（`CROSS_REPO_F2P_TASK_IDS`），覆盖 4 个真实开源 Python 仓库、9 个不同源码文件、10+ 类典型软件缺陷，且 **12/12 全部通过确定性 `precheck_failed=True -> fix_resolved=True` 冒烟校验**（见 `outputs/f2p_smoke_12tasks.json`）及 `42/42` 全量单测回归：

| # | 任务 ID | 仓库 | 目标文件 | 锚点 | 注入缺陷类别 |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `requests__f2p_super_len` | `requests` | `src/requests/utils.py` | `super_len` | 算术 off-by-one（`len(o) + 1`） |
| 2 | `requests__f2p_encoding_headers` | `requests` | `src/requests/utils.py` | `get_encoding_from_headers` | 早返回短路（多余 `return None`） |
| 3 | `requests__f2p_case_insensitive_dict` | `requests` | `src/requests/structures.py` | `CaseInsensitiveDict` | 双点关联缺陷（`__getitem__`/`__delitem__` 遗漏 `.lower()`） |
| 4 | `sympy__f2p_is_palindromic` | `sympy` | `sympy/utilities/iterables.py` | `is_palindromic` | 镜像索引偏移错误（`j - 2 - k`） |
| 5 | `sympy__f2p_flatten_levels` | `sympy` | `sympy/utilities/iterables.py` | `flatten` | 递归深度边界错误（`levels > 1` 误抛 `ValueError`） |
| 6 | `sympy__f2p_ordinal_teens` | `sympy` | `sympy/utilities/misc.py` | `ordinal` | 双点边界缺陷（遗漏 `abs(n)` + `11 <= k < 13` 漏掉 13） |
| 7 | `sqlfluff__f2p_findall` | `sqlfluff` | `src/sqlfluff/core/helpers/string.py` | `findall` | 步长跳过重叠匹配（`idx + 2`） |
| 8 | `sqlfluff__f2p_dict_diff` | `sqlfluff` | `src/sqlfluff/core/helpers/dict.py` | `dict_diff` | 双点递归字典缺陷（空子字典泄漏 + 左右取值颠倒） |
| 9 | `sqlfluff__f2p_slice_overlaps` | `sqlfluff` | `src/sqlfluff/core/helpers/slice.py` | `slice_overlaps` | 双点闭区间端点不等号错误（`>` 代替 `>=`） |
| 10 | `astropy__f2p_minversion` | `astropy` | `astropy/utils/introspection.py` | `minversion` | 布尔逻辑反转（`not comp(...)`） |
| 11 | `astropy__f2p_homogeneous_list` | `astropy` | `astropy/utils/collections.py` | `HomogeneousList` | 生成器切片赋值未物化（校验阶段提前耗尽迭代器） |
| 12 | `astropy__f2p_isinstancemethod` | `astropy` | `astropy/utils/introspection.py` | `isinstancemethod` | 静态方法判定反转（遗漏 `not`） |

---

## 二、6 个候选工作流在 12 题上的真实实测对照

| 工作流 ID | 来源 / 血缘 | 解决数 / 总题数 | Resolved Rate | 平均 Input | 平均 Output | **平均 Total Tokens** | 外层重试次数 | 失败任务 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `wf_deep_5stage__g0002` | 种子（5 阶段深度流） | `12 / 12` | `1.0000` | `4171.9` | `677.0` | `4848.92` | `0` | 无 |
| `wf_repair_baseline__g0001` | 种子（4 阶段基线） | `12 / 12` | `1.0000` | `2871.2` | `304.4` | `3175.58` | `1`（`ordinal_teens` R2 修复） | 无 |
| `wf_minimal_2stage__g0003` | 种子（2 阶段极简流） | `12 / 12` | `1.0000` | `2377.9` | `155.8` | `2533.75` | `0` | 无 |
| **`wf_minimal_2stage__g0004`** ⭐ | **Gen1 子图交叉** (`g0003 x g0001: sg_loc`) | **`12 / 12`** | **`1.0000`** | **`2371.8`** | **`134.2`** | **`2506.00`** | **`0`** | **无** |
| `wf_repair_baseline__g0005` | Gen1 子图交叉另一半子代 | `11 / 12` | `0.9167` | `2878.4` | `244.8` | `3123.25` | `1` | `sympy__f2p_ordinal_teens` |
| `wf_minimal_2stage__g0006` | Gen1 预算调整 (`adjust_budget@loc_min`) | `11 / 12` | `0.9167` | `2382.8` | `147.6` | `2530.42` | `0` | `sympy__f2p_ordinal_teens` |

---

## 三、核心实验结论

1. **补丁对齐彻底稳健**：在 4 仓库 12 题累计 **72 次真实 LLM 评测**中，实现 **`0` 次 `patch_apply_failed`**、**`0` 次 `empty_patch`**，整体单次/重试通过率达 **`70/72 (97.2%)`**，较早期文档 v2.0（`17/20` 应用失败、`0/20` 通过）实现质变突破。
2. **多目标进化（功能子图交叉）真实降本提效**：
   - Gen 1 胜出前沿个体 `wf_minimal_2stage__g0004` 由 `crossover('sg_loc_min', 'sg_loc') <- wf_minimal_2stage__g0003 x wf_repair_baseline__g0001` 产生，将 4 阶段基线的定位子图 `sg_loc` 移植进 2 阶段修复流；
   - 在 **4 仓库全部 `3/3`（12/12 = 100%）满分解题**前提下，平均 Token 降至 **`2506.00`**：
     - 相比 5 阶段深度流（`4848.92`）节省 **`-48.3%`**；
     - 相比 4 阶段基线（`3175.58`）节省 **`-21.1%`**；
     - 相比 2 阶段极简流种子（`2533.75`）继续压降平均输出 Token **`-13.9%`**（`155.8 -> 134.2`）。
3. **高难度双点缺陷拉开能力区分度**：`sympy__f2p_ordinal_teens`（负数 `abs(n)` + `11..13` 边界双点缺陷）成功检验了多角色与重试机制价值——`wf_repair_baseline__g0001` 依赖 `tester` 触发 R2 重试修复通过，而次优子代 `g0005`/`g0006` 暴露出 `test_failed` 并被 NSGA-II 淘汰。

---

## 四、最优前沿 `wf_minimal_2stage__g0004` 分任务明细

| 任务 ID | 仓库 | 结果 | Input Tokens | Output Tokens | Total Tokens |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `requests__f2p_super_len` | `requests` | ✅ | `2709` | `107` | `2816` |
| `requests__f2p_encoding_headers` | `requests` | ✅ | `2612` | `93` | `2705` |
| `requests__f2p_case_insensitive_dict` | `requests` | ✅ | `2288` | `187` | `2475` |
| `sympy__f2p_is_palindromic` | `sympy` | ✅ | `2466` | `133` | `2599` |
| `sympy__f2p_flatten_levels` | `sympy` | ✅ | `2726` | `175` | `2901` |
| `sympy__f2p_ordinal_teens` | `sympy` | ✅ | `2731` | `137` | `2868` |
| `sqlfluff__f2p_findall` | `sqlfluff` | ✅ | `2182` | `119` | `2301` |
| `sqlfluff__f2p_dict_diff` | `sqlfluff` | ✅ | `2911` | `172` | `3083` |
| `sqlfluff__f2p_slice_overlaps` | `sqlfluff` | ✅ | `1534` | `126` | `1660` |
| `astropy__f2p_minversion` | `astropy` | ✅ | `2701` | `96` | `2797` |
| `astropy__f2p_homogeneous_list` | `astropy` | ✅ | `1370` | `168` | `1538` |
| `astropy__f2p_isinstancemethod` | `astropy` | ✅ | `2231` | `98` | `2329` |
| **12 题汇总 / 均值** | **4 仓库全 `3/3`** | **12 / 12** | **均值 `2371.8`** | **均值 `134.2`** | **均值 `2506.0`** |
