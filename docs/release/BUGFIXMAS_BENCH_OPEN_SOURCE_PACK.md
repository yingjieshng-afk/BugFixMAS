# BugFixMAS-Bench v1.0 一键复现与开源发布指南

> **项目名称**：BugFixMAS —— 面向软件缺陷自动修复的多目标多智能体工作流拓扑进化与评测基准平台  
> **核心契约冻结校验**：`src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`

---

## 一、环境准备与零泄漏配置

```bash
# 1. 创建独立 Python 环境（推荐 Python 3.11+）
pip install pydantic pyyaml pytest numpy

# 2. 如需运行实时 LLM 实验（仅在需要在线评测时配置，离线复现无需 API Key）
export OPENAI_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
export OPENAI_API_KEY="<YOUR_DASHSCOPE_API_KEY>"
```

> **安全红线**：所有评测脚本严格写入独立缓存 Profile 或独立目录 `outputs/<experiment>/`，严禁污染历史基准缓存；严禁提交任何 `.env` 或 API 密钥。

---

## 二、一键完整性自检与全量单元测试（零网络、零费用）

```bash
# 校验 schema.py 哈希、9 份冻结基准清册、零密钥扫描并运行全量回归测试（>= 260 项）
python3 scripts/bugfixmas_bench_reproduce.py --verify-all --run-pytest
```

验收通过后自动生成密码学校验证书 `docs/release/bugfixmas_bench_verification_certificate.json`。

---

## 三、五大核心主线一键复现命令矩阵

| 核心主线 | 复现命令（零污染独立输出） | 主要归档产物 |
| :--- | :--- | :--- |
| **Pillar 1：官方 SWE-bench Lite 300 题并发底座** | `python3 scripts/run_swebench_lite_300.py --freeze-and-audit`<br>（Docker 宿主机上追加 `--eval-docker --predictions <jsonl> --max-workers 4`） | `docs/results/pillar1_swebench_lite_300/swebench_lite_300_manifest.json`、`PILLAR1_SWEBENCH_LITE_300_REPORT.md`、`docker/Dockerfile.swebench_worker` |
| **Pillar 2：多文件真实缺陷子集 + 跨文件 AST 切片** | `python3 scripts/run_pillar2_multifile_ast_benchmark.py` | `multifile_verified_50_manifest.json`、`multifile_local_33_manifest.json`、`PILLAR2_MULTIFILE_AST_REPORT.md` |
| **Pillar 3：真实逐调用账单 + 缓存折扣 + 盈亏平衡** | `python3 scripts/run_pillar3_billing_breakeven.py --reuse-probe` | `PILLAR3_BILLING_BREAKEVEN_REPORT.md`、`breakeven_amortized_cost_curve.svg` |
| **Pillar 4：语义 + 检索不确定性 LORO 选流器** | `python3 scripts/run_pillar4_loro_selector.py` | `PILLAR4_SEMANTIC_SELECTOR_REPORT.md`、`pillar4_loro_selector_comparison.svg` |
| **Pillar 5：复现门禁根因剖析 + ReproGuard v3** | `python3 scripts/run_pillar5_repro_forensics.py` | `PILLAR5_REPRO_FORENSICS_REPORT.md`、`src/evaluation/repro_guard_v3.py` |

---

## 四、冻结基准清册索引

1. `docs/results/pillar1_swebench_lite_300/swebench_lite_300_manifest.json`：官方 `princeton-nlp/SWE-bench_Lite` 12 仓 300 题清册（含 Dev-99 去重标记与本地可达性审计）。
2. `docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json`：官方 `SWE-bench_Verified` 2–4 文件去重 50 题子集。
3. `docs/results/pillar2_multifile_ast_context/multifile_local_33_manifest.json`：本地 4 仓可确定性 F2P+P2P 真机执行的 33 题多文件历史真题子集。
4. `docs/results/phase9_breakthroughs/frozen_frontier_manifest.json`：Stage 1 等预算 2D 帕累托前沿冻结清册（`M=15/35`）。
5. `docs/results/agent_evo_v8/BLIND16_ESCROW_LEDGER.json` & `docs/results/agent_evo_v9/BLIND16_ESCROW_LEDGER.json`：两批完好未拆封的加密托管盲测台账。
