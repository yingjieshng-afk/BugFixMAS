# Pillar 2 实证报告：30–50 题多文件真实缺陷子集与跨函数/跨文件 AST 符号调用链上下文构造

- **生成时间**：`2026-12-08T10:27:00.842988+00:00`
- **契约校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`（零改动）
- **核心实现**：`src/evaluation/cross_file_ast_context.py` + `src/evaluation/dag_llm_evaluator.py`（`enable_cross_file_ast_context` 可选钩子）

---

## 一、两套严格去重的多文件真实缺陷子集（2–4 个生产文件）

1. **官方跨 10 仓 `MultiFile-Verified-50`**（`multifile_verified_50_manifest.json`，SHA-256=`b2549471a38f154d`）：从官方 `SWE-bench_Verified (500)` 中筛出全部 `67` 道改 2–4 个生产文件且与 `Dev-99` 及 `SWE-bench_Lite 300` 严格零交集的真题，分层抽取 **`50` 题**（文件数分布：`{'2': 31, '3': 12, '4': 7}`，覆盖 10 个仓库：`{'astropy/astropy': 3, 'django/django': 14, 'matplotlib/matplotlib': 4, 'mwaskom/seaborn': 1, 'pydata/xarray': 5, 'pylint-dev/pylint': 5, 'pytest-dev/pytest': 2, 'scikit-learn/scikit-learn': 2, 'sphinx-doc/sphinx': 8, 'sympy/sympy': 6}`）。
2. **本地可确定性真机执行 `MultiFile-Local-33`**（`multifile_local_33_manifest.json`，SHA-256=`a3f6ff660f666680`）：本地 4 仓已通过 2× 确定性 F2P+P2P 黄金门禁且严格零重叠于 `Dev-99` 与全部 `32` 题封存 `Blind-16` 的 **`33` 道**多文件真实历史 PR（文件数分布：`{'2': 24, '3': 9}`，仓库分布：`{'astropy': 2, 'sqlfluff': 7, 'sympy': 24}`）。

---

## 二、离线零泄漏跨文件召回审计（`MultiFile-Local-33`, 仅给 Top-1 单种子文件）

对全部 `33` 道多文件真题（共 `42` 个隐藏次要真改文件），仅向构造器提供第 1 个主定位文件与公开 Issue 描述（严格屏蔽次要真改文件与全部测试文件）：

| 上下文构造方法 | 次要真改文件 Recall@3 | 次要真改文件 Recall@5 | 至少命中 1 个次要文件题数 (@3) | 覆盖全部真改文件题数 (@3) | 平均调用链边数 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Single-File Flat（单文件基线） | `0.0%` | `0.0%` | `0/33` (`0.0%`) | `0/33` | `0.0` |
| Path-Lexical Baseline（纯文件名词法初检） | `21.4%` | `28.6%` | `7/33` (`21.2%`) | `6/33` | `0.0` |
| **Pillar 2 跨文件 AST 符号调用链（2-hop）** | **`38.1%`** | **`47.6%`** | **`15/33` (`45.5%`)** | **`13/33`** | **`7.18`** |

- 精确 McNemar 检验（跨文件 AST 调用链 vs 纯路径词法基线，题级 Any-Hit@3）：`n10:n01 = 11:3`，**`p = 0.057373`**。

---

## 三、受控真机 LLM 多文件修复 A/B 对照（`N = 12`, `qwen-plus`, 零次要文件 Oracle）

| 实验臂 | 真机 F2P+P2P 修复率 | 平均 Token | 原始估算费用 (USD) | 真实含缓存实付 (USD) | 单题实付均价 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Arm A: Single-File Seed Baseline | `0/12` (`0.0%`) | `1705` | `$0.01286` | `$0.01286` | `$0.00107` |
| **Arm B: Cross-File AST Call-Chain** | **`0/12` (`0.0%`)** | `5975` | `$0.03894` | `$0.03865` | `$0.00322` |

- 端到端多文件修复率净变化：**`+0.0 pp`**（配对 McNemar `n10:n01 = 0:0`, `p = 1.0000`）；Arm B 在 **`7/12 (58.3%)`** 道题上自动经由 2 跳 AST 调用链把隐藏的次要真改文件无泄漏注入了 `repair` 上下文。

### 真机 A/B 深度失败取证（揭示两大关键工程机理）
1. **模块级常量/导出切片缺口（已即时修补并单测锁死）**：取证 `astropy__astropy-ce6180fef` 补丁轨迹发现，Arm B 准确通过调用链发现了隐藏次要文件 `numpycompat.py` 并推理出需同步修改 `__all__` 与 `COPY_IF_NEEDED`，但旧版切片器仅切取 `def/class` 而未切取模块级赋值语句（`__all__ = [...]`、`COPY_IF_NEEDED = ...`）。现已在 `src/evaluation/cross_file_ast_context.py` 补齐模块级 `Assign / AnnAssign` 切片并通过专项回归测试。
2. **简短单行 Commit 标题下的单轮静态修补天花板**：`MultiFile-Local-33` 源自严格零泄漏的本地历史 PR（`problem_statement` 仅含简短 1 行标题、无报错栈与复现脚本），单轮非交互静态修补在双臂均录得 `0/12`（Arm A 出现 2 次 `empty_patch` + 1 次 `compile_failed`，Arm B 降为 1 次 `empty_patch` + `0` 次 `compile_failed`）。这直接印证：攻克多文件真实缺陷需要将 **Pillar 2 跨文件 AST 调用链上下文** 与 **Stage 4 Build 2 交互式多步执行 + Pillar 5 ReproGuard v3** 深度耦合。
