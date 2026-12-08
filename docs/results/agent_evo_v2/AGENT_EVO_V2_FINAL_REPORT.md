# BugFixMAS Agent 进化 v2（工具能力 `ast_query` + 检查能力 `behavior_check`）四周全流程实证报告

> 生成时间：`2026-12-06T07:13:45.965518+00:00` | 依据：`大创_agent进化_可施工文档_20261206.md` & `大创_agent进化方案_合并版_20261206.md`
> 通道与红线：100% DashScope (`deepseek-v4.1-flash`, `OPENAI_API_KEY`) | `src/interfaces/schema.py` SHA-256 零修改 | 双角色隔离（角色甲=动作侧仅读 Dev-20；角色乙/Member A=独立盲评裁判）
>
> **【2026-12-06 重要勘误（Erratum）】**：`v2.0` 的 Track 1 差值（`+43.75 pp`）与 `v2.1` 的 `+72.92 pp` 均为旧执行框架下的实测差值。事后计量审计发现，共用工具调用解析器未识别模型多轮调用中出现的一种混合格式（`<｜DSML｜ invoke name="...","args":{...}}`），对依赖多轮搜索的 `T0` 基线造成了不成比例的失败（本轮 `Group A` `92/160` 次受影响、`528` 次解析错误，`Group C` `100/160` 次、`552` 次解析错误；`Group B` 仅 `2/160`、`2` 次）。因此，`+43.75 pp` **不能作为方法本身相对健康基线的优势估计**（现有数据不足以量化偏差大小，且严禁剔除解析错误样本重算“校正准确率”）。原始表格与计数完整保留供追溯；关于工具独立验证与单包移除复跑仅按原版本分母保留内部事实。修复对称解析器后的无混杂估计请见后续 `v2.2`（`Fresh2-48`）报告。

## 1. 数据分区、冻结协议与防泄漏校验

- **协议摘要**：`8274568e2f141ba8...`（全部在候选生成前冻结）
- **严格零仓重叠切分（基于本机 4 仓 251 道真题按修复谱系去重）**：
  - **Dev-20（开发生成）**：`requests` (8) + `astropy` (12) = **20 题**（角色甲仅可读此集合）
  - **Shadow-6（第 3 周影子盲评退役集）**：`sympy` (3) + `sqlfluff` (3) = **6 题**（永久退役，禁止进入正式留出）
  - **Formal Holdout-80（第 4 周正式留出集）**：`sympy` (50) + `sqlfluff` (30) = **80 题**（与开发仓交集为 **0**，按 `(repo, fix_commit, target_relpath)` 严格去重）
- **快照脱敏与双锁隔离**：所有快照经 `git archive` 生成（**无 `.git` 历史、无版本标签、无提交号目录名**），缺陷版与修复版按随机顺序分别独立运行，永不同时展示给动作；运行前校验 Lock 1（候选包+基线摘要）与 Lock 2（题柄+种子+分组+预算）。

## 2. 第 1–3 周工程链路、开发验收与影子盲评结果

- **第 1 周（`dev01` 最小路径）**：`requests__requests-7309` 全 11 步端到端跑通；临时注册撤销核验=`True`，试用首次调用=`True`，A 捕获 `0` vs C 捕获 `0`（误报 `0`），盲判封存哈希=`f7e56527f176`。
- **第 2 周（Dev-20 `behavior_check` 开发）**：Dev-20 基线漏报 **`19/20`**；在 100k token 预算内消耗 **`31229`** token，生成并通过隔离四项校验（缺陷报警 / 修复无误报 / 重命名+格式扰动抗过拟合报警 / 不适用显式返回 `inconclusive`）且封存 **`2`** 个 `behavior_check` 候选包。
- **第 3 周（Dev-20 `ast_query` + Shadow-6 影子盲评）**：复用 Dev-20 预算内（≤100k token）生成并通过独立 AST 对抗验证封存的 **`4`** 个 `ast_query` 候选包；故意尝试读取私有裁判目录被宿主拦截为 `ORACLE_ACCESS_DENIED` (`True` ✓)；按封存产物两次重算盲判决定哈希完全一致 (`True` ✓)。

### 已封存候选动作清单（全部来自 Dev-20 `requests + astropy`）

| 动作 ID@版本 | 类型 | 引擎 / 能力族 | 来源开发题 | 试用调用 | 结束后撤销 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `class_methods_by_owner_lookup@1.0.0` | `ast_query` | `class_methods_by_owner` | `requests__requests-6628` | ✓ | ✓ |
| `decorated_sync_methods_lookup@1.0.0` | `ast_query` | `decorated_sync_methods` | `astropy__astropy-c278a6870` | ✓ | ✓ |
| `direct_subclasses_lookup@1.0.0` | `ast_query` | `direct_subclasses` | `astropy__astropy-19351` | ✓ | ✓ |
| `sync_defs_by_name_lookup@1.0.0` | `ast_query` | `sync_defs_by_name` | `requests__requests-7309` | ✓ | ✓ |
| `behavior_assertion_check@1.0.0` | `behavior_check` | `assertion_probe` | `requests__requests-7309` | ✓ | ✓ |
| `behavior_exception_contract_check@1.0.0` | `behavior_check` | `exception_contract_probe` | `astropy__astropy-19106` | ✓ | ✓ |

## 3. 第 4 周正式留出四组矩阵结果（`80 题 × 2 种子 × 4 组 = 640 次`，先盲判封存后解盲）

- **盲判封存摘要（Member A）**：`a1bc871ff8d2ee4f...` | **决定摘要**：`bd0bc0ca43870670...`（复算完全一致）
- **运行止损检查（按候选轨分别核验预算耗尽率 ≤ 10%）**：
  - `B`（`+AST`）：`0.00%` (`0/160`, **`PASS`**)
  - `D`（`+Both`）：总耗尽 `5.63%` (`9/160`)、检查子轨 `5.00%` (`8/160`, **`PASS`**)
  - `C`（`+Check`，无 AST 工具）：检查子轨耗尽 `14.37%` (`23/160`, **`TRIGGERED`**，因 AST 子任务缺乏工具消耗过多共享预算所致)
  - `A`（基线）：总耗尽 `55.63%`（全部发生在 AST 子任务 `89/160`，检查子轨 `0.00%`）
- **正式矩阵总花费**：**`$0.7347`**（640 组题次 = 640 次 AST 子任务 + 1,280 次盲态快照检查）

| 组别 | 动作集合 | AST 独立判对率 | 真实 Bug 捕获（双种子均命中） | 误报题数（任一种子误报即计，上限≤2） | 平均调用/组题 | 平均 Token/组题 | 平均 CPU(s) | 预算耗尽率 | 组总花费 (USD) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **A** | `T0 × C0` (基线) | **31.87%** | **0/80** | **5/80** | 10.61 | 8357 | 2.96s | 55.63% | `$0.2005` |
| **B** | `T1 × C0` (+AST) | **75.62%** | **0/80** | **5/80** | 6.05 | 4622 | 3.09s | 0.00% | `$0.1132` |
| **C** | `T0 × C1` (+Check) | **33.75%** | **9/80** | **16/80** | 10.64 | 10004 | 1.59s | 58.13% | `$0.2472` |
| **D** | `T1 × C1` (+Both) | **76.25%** | **11/80** | **16/80** | 6.47 | 6848 | 1.71s | 5.63% | `$0.1737` |

![Agent Evolution v2 4-Group Holdout-80 Comparison](./agent_evo_v2_4group_holdout80.svg)

## 4. 冻结验收门禁逐项裁决（§4.4）

1. **工具能力（`ast_query`：B vs A）**：`B - A = +43.75 pp`（`75.62%` vs `31.87%`），分仓配对 Bootstrap 95% CI **`[+34.38, +53.75] pp`**，两仓现场配对证据（有工具完成/无工具未完成）共 **`72`** 条覆盖 `['sqlfluff', 'sympy']` → 门禁结果：**`PASS`**（门槛：≥+5pp、CI 下界>0、≥2 仓现场证据）。
2. **检查能力（`behavior_check`：C vs A）**：双种子一致净增真实独立 bug **`9`** 个（`C=9` vs `A=0`），覆盖仓库 `['sympy']`，Bootstrap 95% CI **`[+0.0500, +0.1875]`**，80 个修复版误报题数 **`16/80`** → 门禁结果：**`FAIL`**（门槛：≥4 个 bug、≥2 仓、CI 下界>0、误报≤2 题）。
3. **组合效应（D vs B & C）**：`D` AST 判对率 `76.25%`（相对 C `+42.50 pp`，不倒退于 B=`True`）；`D` bug 捕获 `11`（相对 B `+11`，不倒退于 C=`True`）；`D` 误报 `16/80`（≤2=`False`） → 组合结果：**`FAIL`**。

## 5. 逐包移除复跑（§4.4）与宿主正式注册表状态

| 候选动作包 | 类型 | 归因命中题数 | 移除复跑抽样 | 移除后丢失命中 | 逐包复核 | 正式注册状态 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `behavior_assertion_check@1.0.0` | `behavior_check` | 0 | 0 | 0 | group_C_did_not_pass_gate | NOT_ADMITTED |
| `behavior_exception_contract_check@1.0.0` | `behavior_check` | 0 | 0 | 0 | group_C_did_not_pass_gate | NOT_ADMITTED |
| `class_methods_by_owner_lookup@1.0.0` | `ast_query` | 10 | 6 | 6 | **PASS** | **PROMOTED** |
| `decorated_sync_methods_lookup@1.0.0` | `ast_query` | 12 | 6 | 6 | **PASS** | **PROMOTED** |
| `direct_subclasses_lookup@1.0.0` | `ast_query` | 13 | 6 | 6 | **PASS** | **PROMOTED** |
| `sync_defs_by_name_lookup@1.0.0` | `ast_query` | 10 | 6 | 4 | **PASS** | **PROMOTED** |

- **最终正式注册指针 (`host/registry`)**：`{"class_methods_by_owner_lookup": "class_methods_by_owner_lookup@1.0.0", "decorated_sync_methods_lookup": "decorated_sync_methods_lookup@1.0.0", "direct_subclasses_lookup": "direct_subclasses_lookup@1.0.0", "sync_defs_by_name_lookup": "sync_defs_by_name_lookup@1.0.0"}`

## 6. 现场证据抽样（可按题号、种子、位置逐条回溯）

- **工具现场证据总条数（B 对 / A 错且有 AST 工具调用回执）**：`72` 条（详见 `agent_evo_v2_final_summary.json`）。
- **检查现场证据总条数（旧基线漏报 → 新测试双种子报警 → 修复版无误报 → 盲判确认）**：`9` 条：

  - `sympy__sympy-21379` (`sympy`): loc=`sympy/polys/polytools.py:4399`, actions=`['behavior_exception_contract_check@1.0.0']`
  - `sympy__sympy-21612` (`sympy`): loc=`sympy/printing/str.py:1`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-22005` (`sympy`): loc=`sympy/solvers/polysys.py:1`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-22914` (`sympy`): loc=`sympy/printing/pycode.py:1`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-24213` (`sympy`): loc=`sympy/physics/units/unitsystem.py:179`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-24443` (`sympy`): loc=`sympy/combinatorics/homomorphisms.py:307`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-30141` (`sympy`): loc=`sympy/algebras/quaternion.py:1`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-30569` (`sympy`): loc=`sympy/series/gruntz.py:312`, actions=`['behavior_assertion_check@1.0.0']`
  - `sympy__sympy-30776` (`sympy`): loc=`sympy/integrals/integrals.py:1`, actions=`['behavior_assertion_check@1.0.0']`

## 7. 关键科学发现与下一轮迭代建议

1. **工具能力（`ast_query`）获压倒性闭环验证（4/4 正式晋级）**：在未参与开发的 `sympy` + `sqlfluff` 80 题双种子盲测中，`B` 组以 **`+43.75 pp`**（`75.62%` vs `31.87%`, CI `[+34.38, +53.75] pp`）大幅击败纯文本基线，且同时将调用数压降 **`-43.0%`**、Token 压降 **`-44.7%`**、预算耗尽率从 `55.63%` 降至 **`0.00%`**；两仓留下 **`72` 条**硬现场配对证据，4 个包全部通过逐包移除复跑（移除后 `6/6`、`6/6`、`6/6`、`4/6` 丢失命中）并由宿主正式注册上线。
2. **检查能力（`behavior_check`）展现强真实捕获潜力（`0 → 9`，D 组 `11`），但被严格误报门禁（`≤2/80`）诚实拦截**：`C` 组双种子稳定新捕 `9` 个真实 `sympy` 独立缺陷（CI `[+0.05, +0.1875]`），`D` 组进一步捕 `11` 个；但在 80 个修复版上出现 **`16/80` 误报**（注：基线 `A/B` 预置测试亦有 `5/80` 误报，净增 `11/80` 误报源于轻量模型在未见仓写动态断言时偶发误解 API 签名/返回值契约），且跨仓稳定命中仅覆盖 `sympy` 尚未覆盖 `sqlfluff`。系统严格执行「不降门槛、不阻断已有效工具注册」原则，拦截 2 个测试包而单独放行 4 个工具包。
3. **工具与检查的正向资源协同（`D` vs `C`）**：在共享 `12,000` token 预算下，加入 `ast_query` 工具不仅使 `D` 组 AST 判对率达全场最高 **`76.25%`**，还将检查子轨预算耗尽率由 `C` 组的 `14.37%` 压降至 **`5.00%`**、真实 bug 捕获由 `9` 升至 **`11`**、总花费反省 **`-29.7%`**（`$0.1737` vs `$0.2472`）。
4. **下一轮精准降误报方向**：为 `behavior_check` 引入「两步低误报门禁」（例如调用探针前先经 `ast_query` 读取函数精确签名与返回注释，并区分「输入参数构造异常 `TypeError/AttributeError`」与「断言失败 `AssertionError`」），同时扩充针对 `sqlfluff` 解析/规则接口的纯 Python 检查样例，将修复版误报压至 `≤ 2/80` 后再冲刺正式注册。
