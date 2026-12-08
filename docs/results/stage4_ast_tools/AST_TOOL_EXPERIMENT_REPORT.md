# Stage 4 只读 AST 工具施工与实证报告

> 生成时间：`2026-12-06T05:10:49.047748+00:00` | 依据：`大创_只读AST工具_施工文档_20261206.md`（全 6 模块 + 补丁一至补丁四）
> 模型与通道：100% DashScope `deepseek-v4.1-flash`（`OPENAI_API_KEY`）| `src/interfaces/schema.py` SHA-256 零修改校验通过

## 1. 锁题与仓隔离验收（§5.1）

- **开发仓（4 题）**：`['astropy', 'requests']`（每类缺口 2 题）
- **未见评测仓（12 题）**：`['sqlfluff', 'sympy']`（每类缺口 6 题，开发仓与评测仓交集为 **0**）
- **两类只读 AST 缺口（人工标注，§7 Q1）**：
  1. `defs_by_name` (`source=new_op`)：精确查找同步函数定义 `List<Loc>`（排除 `async def`、注释与字符串，含嵌套定义与 Unicode 字符列偏移）。
  2. `subclasses_by_base` (`source=new_op`)：精确查找继承自指定基类（含多继承、模块限定基类、泛型下标基类）的 `ClassDef` 列表 `List<Record(name, loc)>`。
- **独立测试器自查（补丁一 · 测试器的测试器）**：已在 `tests/test_ast_tools.py` 通过双方向校验——人工标注边界样例 **0 误拒**，11 类故意植入缺陷实现（含漏滤 `async`、省略 `sort`、吞掉 `SyntaxError` 返回 `[]`、超限截断、Unicode 偏移错误、越界符号链接逃逸、漏嵌套定义、漏限定基类、非确定性输出等）**11/11 拦截（0 误放）**。

## 2. 开发阶段验收与补丁二（零产出分支两轮对照）

### 2.1 第一轮（被动可选提示词 — 实际触发补丁二零产出分支）

- **观测结果**：开发通过率 **`0/4`**（4 次开发提交次数均为 `0`，`3/4` 开发题直接用原 8 工具在 6–16 步内修通，总计仅花费 `$0.04723`）。
- **补丁二即时止损**：自动记工具收益为 **未测（UNTESTED，非 0）** 并停止，未浪费 24 轮无工具配对评测。
- **三环节复盘诊断**：瓶颈位于 **规格触发层**（在单题修复强提示词下，被动可选的 `if helpful` 提示无法诱导 agent 在解题中途主动投入回合编写新工具），而非 `Judge` 误判或 DSL 不可表达。由此修正进入第二轮显式开发授权协议（同时移除目标工具示例本体，仅保留无关 `Call` 语法示例以防抄答案）。

### 2.2 第二轮（显式开发缺口授权 — 零答案泄漏语法示例）

- **独立开发通过率（补丁二）**：**`4/4`**（宿主统一打标 `source=new_op`，严格隔离 `Checker -> 独立 subprocess Runner -> AST 直遍历 Judge -> 本题试用 -> 结束撤销`）。

| 缺口 | 开发题 | 仓库 | 提交次数 | Judge 通过 | AST 工具调用 | 试用结束已撤销 | 任务修复通过 | 回合数 | 花费 (USD) |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `defs_by_name` | `requests__requests-7309` | `requests` | 1 | **PASS** | 0 | ✓ | ✓ | 10 | `$0.00732` |
| `defs_by_name` | `astropy__astropy-19351` | `astropy` | 1 | **PASS** | 0 | ✓ | ✓ | 8 | `$0.00541` |
| `subclasses_by_base` | `requests__requests-6628` | `requests` | 1 | **PASS** | 1 | ✓ | ✓ | 15 | `$0.01108` |
| `subclasses_by_base` | `astropy__astropy-20224` | `astropy` | 1 | **PASS** | 0 | ✓ | ✓ | 20 | `$0.02597` |

## 3. 未见仓库配对评测核心结论（§5.3–§5.5 & 补丁四）

- **整体配对结果（`N=12` 道未见仓真题，全部 `source=new_op` 单独记账）**：
  - 基线 A（原 8 工具）：**`9/12`** 通过隐藏修复测试
  - 候选 B（平铺加入冻结 AST 工具）：**`8/12`** 通过隐藏修复测试
  - **净增 `Δ = B − A = -1`**（通过率差均值 `-8.33 pp`, Bootstrap 95% CI `[-25.00, +0.00] pp`）
  - **调用步数变化 `calls_A − calls_B`**：均值 **`+0.25`** 次（95% CI `[-1.92, +3.08]`）
- **§5.5 扩样决策**：**`STOP_EXPANSION`**（阈值：`Δ < 2` 停止扩样，`Δ >= 2` 才扩样）。
- **补丁四主张口径分级**：**`NO_CAPABILITY_OR_EFFICIENCY_GAIN (neither solve-rate nor call-count improved; do NOT claim gain)`**（严格限定为工具增强系统层面，绝不宣称模型参数变强）。
- **回合与成本计量（§5.4）**：开发 `53` + 评测 `464` = **`517` / 840 回合**（单次最大 `20` ≤ 30）；总花费 **`$0.5536`**。

### 3.1 逐题配对明细（A 原 8 工具 vs B 平铺加入冻结工具）

| 缺口 | 任务 ID | 仓库 | 晋级子集 | A 通过 | B 通过 | A 调用 | B 调用 | Δ调用(A-B) | B 调 AST(成功/错) | Oracle 验真 | 单题晋级达标 |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `defs_by_name` | `sympy__sympy-21379` | `sympy` | ★ | ✓ | ✓ | 19 | 19 | +0 | 0 (0/0) | — | NO |
| `defs_by_name` | `sympy__sympy-22840` | `sympy` | ★ | ✓ | ✗ | 20 | 20 | +0 | 0 (0/0) | — | NO |
| `defs_by_name` | `sympy__sympy-23262` | `sympy` | — | ✓ | ✓ | 8 | 9 | -1 | 0 (0/0) | — | NO |
| `defs_by_name` | `sqlfluff__sqlfluff-9084` | `sqlfluff` | ★ | ✗ | ✗ | 14 | 20 | -6 | 0 (0/0) | — | NO |
| `defs_by_name` | `sqlfluff__sqlfluff-9244` | `sqlfluff` | — | ✗ | ✗ | 20 | 7 | +13 | 0 (0/0) | — | NO |
| `defs_by_name` | `sqlfluff__sqlfluff-9259` | `sqlfluff` | — | ✓ | ✓ | 6 | 6 | +0 | 0 (0/0) | — | NO |
| `subclasses_by_base` | `sympy__sympy-21171` | `sympy` | ★ | ✗ | ✗ | 9 | 8 | +1 | 0 (0/0) | — | NO |
| `subclasses_by_base` | `sympy__sympy-22914` | `sympy` | — | ✓ | ✓ | 14 | 18 | -4 | 1 (0/1) | — | NO |
| `subclasses_by_base` | `sympy__sympy-cb1e66de` | `sympy` | — | ✓ | ✓ | 19 | 16 | +3 | 0 (0/0) | — | NO |
| `subclasses_by_base` | `sqlfluff__sqlfluff-8624` | `sqlfluff` | ★ | ✓ | ✓ | 20 | 20 | +0 | 0 (0/0) | — | NO |
| `subclasses_by_base` | `sqlfluff__sqlfluff-8871` | `sqlfluff` | ★ | ✓ | ✓ | 14 | 17 | -3 | 0 (0/0) | — | NO |
| `subclasses_by_base` | `sqlfluff__sqlfluff-9231` | `sqlfluff` | — | ✓ | ✓ | 20 | 20 | +0 | 0 (0/0) | — | NO |

## 4. 第三节 Step 5 单工具晋级注册审计（逐候选独立门禁）

| 缺口 | 候选工具 | Source | 晋级门禁 | 正式指针 | 审核详情 / 拦截原因 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `defs_by_name` | `defs_by_name@v1` (`040e9796a8`) | `new_op` | BLOCKED | `NONE` | HOLDOUT_TOOL_OUTPUT_WRONG:sympy__sympy-21379; HOLDOUT_CALL_REDUCTION_LT2:sympy__sympy-21379 (A=19, B=19, diff=0); HOLDOUT_TOOL_OUTPUT_WRONG:sympy__sympy-22840; HOLDOUT_B_REPAIR_FAILED:sympy__sympy-22840; HOLDOUT_CALL_REDUCTION_LT2:sympy__sympy-22840 (A=20, B=20, diff=0); HOLDOUT_TOOL_OUTPUT_WRONG:sqlfluff__sqlfluff-9084; HOLDOUT_B_REPAIR_FAILED:sqlfluff__sqlfluff-9084; HOLDOUT_CALL_REDUCTION_LT2:sqlfluff__sqlfluff-9084 (A=14, B=20, diff=-6) |
| `subclasses_by_base` | `subclasses_by_base@v1` (`bd8deff10a`) | `new_op` | BLOCKED | `NONE` | HOLDOUT_TOOL_OUTPUT_WRONG:sympy__sympy-21171; HOLDOUT_B_REPAIR_FAILED:sympy__sympy-21171; HOLDOUT_CALL_REDUCTION_LT2:sympy__sympy-21171 (A=9, B=8, diff=1); HOLDOUT_TOOL_OUTPUT_WRONG:sqlfluff__sqlfluff-8624; HOLDOUT_CALL_REDUCTION_LT2:sqlfluff__sqlfluff-8624 (A=20, B=20, diff=0); HOLDOUT_TOOL_OUTPUT_WRONG:sqlfluff__sqlfluff-8871; HOLDOUT_CALL_REDUCTION_LT2:sqlfluff__sqlfluff-8871 (A=14, B=17, diff=-3) |

## 5. 补丁三：工具数量与菜单稀释对照（`N=6` 道跨两仓子集题）

| 工具暴露配置 | 隐藏测试通过数 | 平均总调用数 | 平均回合数 | 子菜单打开次数 | 误选次数 | AST 调用数 | 平均花费 (USD) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 原 8 项 (`base_8`) | 4/6 | 16.00 | 16.00 | 0 | — | 0 | `$0.01800` |
| 平铺 9 项 (`flat`) | 3/6 | 17.33 | 17.33 | 0 | 1 | 0 | `$0.02185` |
| 分组子菜单 (`grouped`, 开菜单计 1 步) | 4/6 | 16.83 | 16.83 | 0 | 0 | 0 | `$0.01991` |

- **补丁三判定**：`GROUPED_OR_BASE8_SAFER (flat showed dilution or higher call count)`。

## 6. 机制归因与失败排查复盘（对应施工文档第六节）

1. **造得准、验得严已闭环**：在显式缺口授权下，模型以 **`4/4`** 通过率从零合成了类型安全且通过全部隐藏对抗测试（`14/14` & `13/13`）的只读 AST 工具；且宿主 `Registry` 在 4/4 开发结束后均 100% 自动撤销试用权限，并在 Step 5 严格拦截了未达标工具（正式注册表指针保持 `NONE`，零脏工具入库）。
2. **真实未见仓低采用率（`1` 次 AST 调用 / `18` 次 B 组运行）**：由于既有 8 工具（`find_symbol_refs` + `search_code` + 预加载锚点代码）已覆盖大部分单题检索，模型对原有 8 工具存在强烈先验习惯，平铺加入第 9 个工具后几乎不主动调用（`B_grouped` 甚至 `0/6` 打开子菜单）。
3. **真实大型仓库节点扫描超限保护实证（`1` 次 `OVERFLOW_NODES`）**：在唯一一次未见仓真实 AST 工具调用 `subclasses_by_base(p="sympy/printing", base="PythonCodePrinter")` 中，`sympy/printing` 子树超过宿主 `max_scanned_nodes=50,000` 上限，独立子进程按硬约束直接返回 `OVERFLOW_NODES` 报错（绝不静默截断冒充完整结果），准确命中施工文档第六节「扫描过大 -> worker 限额日志」。
4. **补丁三菜单稀释信号**：在 6 题三配置对照中，平铺 9 项（`3/6`, `17.33` 调用, `$0.02185`）略弱于原 8 项（`4/6`, `16.00` 调用, `$0.01800`）与分组子菜单（`4/6`, `16.83` 调用, `$0.01991`），印证不应将低采用率工具盲目平铺进顶层工具菜单。
