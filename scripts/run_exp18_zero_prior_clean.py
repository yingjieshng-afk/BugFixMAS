#!/usr/bin/env python3
r"""Exp 18：严格剥离人工路径前缀后的零先验六臂全栈对照与 2×2 因子解耦（35 任务 × 3 轮 × 6 臂 = 630 题次）。

预注册协议（启动前冻结，严守三道验收门）：
1. **输入契约（Gate 1）**：使用 `strip_synthetic_path_prefix=True` 仅剥离 EXT20 构造期精确模板前缀
   `Native historical bug fix in \`<repo>\` (\`<relpath>\`): `，绝不用金标 `target_relpath` 全文替换；
   开跑前断言恰好剥离 20/35 题（ORIG15 逐字节不变），输出 `exp18_input_manifest.json`（含逐题哈希与离线审计）。
   保留 `requests__requests-c74ea7cf` 在主分母中，不事后删题。
2. **六臂交错执行（同盲测视图，消除时段漂移）**：
   按 `for rep in 1..3: for tid in holdout_35: for arm in ARM_ORDER` 交错采样：
   - `Z0_KeywordGrep`    : 历史锚点（单智能体关键词 grep，`wf_single_agent`）
   - `Z0b_StaticB2_ReAct`: 主动静态 ReAct 基线（`wf_minimal_2stage` 全节点模型对齐至 `Qwen3-8B` / `deepseek-v4.1-flash`, 2R, 同工具/6000 token 上限）
   - `H_Legacy_2R` (L2)  : 进化 3 节点流 `wf_minimal_2stage__g0021`（2R, Legacy）
   - `H_Legacy_3R` (L3)  : 进化 3 节点流 `wf_minimal_2stage__g0021__r2`（3R, Legacy）
   - `H_GuardV2_2R` (G2) : 进化 3 节点流 `wf_minimal_2stage__g0021`（2R, Guard v2）
   - `H_GuardV2_3R` (G3) : 进化 3 节点流 `wf_minimal_2stage__g0021__r2`（3R, Guard v2）
3. **唯一主终点与两项预注册确认性主检验（Holm-Bonferroni 校正 + 按来源分层任务级配对 Bootstrap 95% CI）**：
   - 主终点：`Blind Resolve`（每题 3 次运行均值的 35 题等权平均）。
   - Primary 1（整套工作流净收益）：`H_Legacy_2R - Z0b_StaticB2_ReAct`（注：同时含拓扑、提示词与 `repro_tester` 的整体净差）。
   - Primary 2（固定 2R 下 Guard v2 净效应）：`H_GuardV2_2R - H_Legacy_2R`。
4. **因子分解与次要指标（描述性，不另做全臂显著性筛选）**：
   - 报告 `G3 - L2 = (L3 - L2) + (G3 - L3)`、交互量 `(G3 - L3) - (G2 - L2)` 及分层配对 bootstrap 区间；
   - 按来源分层（`ORIG15` vs `EXT20_stripped`）汇报 Blind Resolve、Top-1、`cf`（定义：`not resolved and 'compile_failed' in ev_cats`，分母 `N=105`）、`empty_patch`、回滚数及精确分模型账本成本。

物理隔离铁律：仅读写 `outputs/exp18_zero_prior_clean/` 与 `docs/results/exp18_zero_prior_clean/`。
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import tempfile
import time
from typing import Any, Dict, List, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp10_failure_gated_escalation import compute_exact_ledger_usd
from scripts.run_exp13_progressive_cascade import clone_with_retries
from scripts.run_phase5_experiments import HETERO_MODEL_MAP, build_single_agent_workflow
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.cross_repo_native_historical_tasks import NATIVE_HIST_HOLDOUT_15_IDS
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import (
    LLMClient,
    MultiAgentDAGEvaluator,
    strip_synthetic_path_prefix,
)
from src.evolution.engine import load_seed_workflows
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "exp18_zero_prior_clean"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp18_zero_prior_clean"
PARTIAL_FILE = OUT_DIR / "exp18_zero_prior_clean_partial.json"

ARM_ORDER = (
    "Z0_KeywordGrep",
    "Z0b_StaticB2_ReAct",
    "H_Legacy_2R",
    "H_Legacy_3R",
    "H_GuardV2_2R",
    "H_GuardV2_3R",
)

ORIG15_SET = frozenset(NATIVE_HIST_HOLDOUT_15_IDS)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(path.parent), delete=False, suffix=".tmp"
    )
    try:
        json.dump(data, fd, ensure_ascii=False, indent=2)
        fd.flush()
        fd.close()
        Path(fd.name).replace(path)
    except Exception:
        Path(fd.name).unlink(missing_ok=True)
        raise


def _run_sd(vals: Sequence[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = sum(vals) / len(vals)
    return math.sqrt(sum((x - m) ** 2 for x in vals) / (len(vals) - 1))


def build_aligned_static_b2_workflow() -> WorkflowConfig:
    """构造与 H_Legacy_2R 完全对齐模型（全部 Qwen3-8B -> deepseek-v4.1-flash）与轮数（2R）的静态 B2 基线。"""
    seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    b2 = seeds["wf_minimal_2stage"].model_copy(deep=True)
    b2.workflow_id = "wf_minimal_2stage__aligned_flash"
    for node in b2.nodes:
        node.model_id = "Qwen3-8B"
    b2.feedback_policy.max_outer_retries = 1
    return b2


def build_and_verify_input_manifest(f2p: Any, holdout_ids: Sequence[str], schema_sha: str) -> Dict[str, Any]:
    """Gate 1：生成并校验严格清洗输入清单（断言恰好 20/35 题剥离，ORIG15 逐字节不变）。"""
    rows: List[Dict[str, Any]] = []
    stripped_count = 0
    remaining_exact_path = 0
    remaining_basename = 0
    concat_cleaned: List[str] = []

    for tid in holdout_ids:
        spec = f2p.tasks[tid]
        raw_prob = (spec.problem_statement or "").strip()
        cleaned, did_strip = strip_synthetic_path_prefix(raw_prob)
        source_stratum = "ORIG15" if tid in ORIG15_SET else "EXT20_stripped"
        if source_stratum == "ORIG15":
            assert not did_strip and cleaned == raw_prob, f"Gate 1 failed on ORIG15 {tid}"
        else:
            assert did_strip, f"Gate 1 failed: EXT20 {tid} did not match synthetic prefix"
            assert spec.target_relpath not in cleaned, f"Gate 1 failed: target_relpath remains in {tid}"
            stripped_count += 1

        has_exact_path = spec.target_relpath in cleaned
        has_basename = Path(spec.target_relpath).name in cleaned
        remaining_exact_path += int(has_exact_path)
        remaining_basename += int(has_basename)
        concat_cleaned.append(f"{tid}::{cleaned}")
        rows.append(
            {
                "task_id": tid,
                "repo": spec.repo_name,
                "source_stratum": source_stratum,
                "stripped_synthetic_prefix": did_strip,
                "raw_sha256": hashlib.sha256(raw_prob.encode("utf-8")).hexdigest()[:16],
                "cleaned_sha256": hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16],
                "offline_audit_target_relpath_in_cleaned": has_exact_path,
                "offline_audit_basename_in_cleaned": has_basename,
                "cleaned_problem_statement": cleaned,
            }
        )

    assert stripped_count == 20, f"Gate 1 failed: expected exactly 20 stripped, got {stripped_count}"
    assert remaining_exact_path == 0, f"Gate 1 failed: exact target_relpath remains in {remaining_exact_path} tasks"
    assert "requests__requests-c74ea7cf" in holdout_ids, "Must retain requests__requests-c74ea7cf in main denominator"

    return {
        "experiment": "exp18_zero_prior_clean",
        "schema_sha256": schema_sha,
        "sanitize_rule": r"^Native historical bug fix in `[^`]+` \(`[^`]+`\):\s*",
        "m_tasks": len(holdout_ids),
        "orig15_count": sum(1 for r in rows if r["source_stratum"] == "ORIG15"),
        "ext20_stripped_count": stripped_count,
        "offline_audit_exact_path_remaining": remaining_exact_path,
        "offline_audit_basename_remaining": remaining_basename,
        "cleaned_corpus_sha256": hashlib.sha256("\n".join(concat_cleaned).encode("utf-8")).hexdigest(),
        "primary_endpoint": "blind_resolve_rate",
        "primary_comparisons_holm": [
            "H_Legacy_2R_vs_Z0b_StaticB2_ReAct",
            "H_GuardV2_2R_vs_H_Legacy_2R",
        ],
        "tasks": rows,
    }


def stratified_paired_bootstrap_ci(
    diffs_by_tid: Mapping[str, float],
    orig15_ids: Sequence[str],
    ext20_ids: Sequence[str],
    n_boot: int = 10_000,
    seed: int = 42,
) -> Dict[str, float]:
    """按来源层（ORIG15 / EXT20_stripped）在任务层面配对重抽样，返回 95% 百分位区间。"""
    rng = random.Random(seed)
    n1, n2 = len(orig15_ids), len(ext20_ids)
    tot = n1 + n2
    if tot == 0:
        return {"low": 0.0, "high": 0.0}
    v1 = [float(diffs_by_tid[t]) for t in orig15_ids]
    v2 = [float(diffs_by_tid[t]) for t in ext20_ids]
    boots: List[float] = []
    for _ in range(n_boot):
        s1 = sum(v1[rng.randrange(n1)] for _ in range(n1)) if n1 else 0.0
        s2 = sum(v2[rng.randrange(n2)] for _ in range(n2)) if n2 else 0.0
        boots.append((s1 + s2) / tot)
    boots.sort()
    lo_idx = max(0, int(0.025 * n_boot))
    hi_idx = min(n_boot - 1, int(0.975 * n_boot))
    return {"low": round(boots[lo_idx], 6), "high": round(boots[hi_idx], 6)}


def holm_bonferroni_adjust(p_map: Mapping[str, float]) -> Dict[str, float]:
    items = sorted(p_map.items(), key=lambda kv: kv[1])
    m = len(items)
    adj: Dict[str, float] = {}
    running_max = 0.0
    for idx, (k, p) in enumerate(items):
        val = min(1.0, (m - idx) * float(p))
        running_max = max(running_max, val)
        adj[k] = round(running_max, 6)
    return adj


def _summarize_arm_subset(
    records: Mapping[str, Mapping[str, Any]],
    arm: str,
    tids: Sequence[str],
    repeats: int,
) -> tuple[Dict[str, Any], Dict[str, float], Dict[str, float]]:
    per_rep_res: List[float] = []
    per_rep_t1: List[float] = []
    all_rows: List[Mapping[str, Any]] = []
    t_res: Dict[str, List[float]] = defaultdict(list)
    t_usd: Dict[str, List[float]] = defaultdict(list)
    for r_i in range(1, repeats + 1):
        rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in tids]
        per_rep_res.append(sum(1 for x in rrows if x["resolved"]) / len(rrows))
        per_rep_t1.append(sum(1 for x in rrows if x["top1_hit"]) / len(rrows))
        all_rows.extend(rrows)
        for x in rrows:
            t_res[x["task_id"]].append(float(x["resolved"]))
            t_usd[x["task_id"]].append(float(x["exact_usd"]))
    tot_n = len(all_rows)
    tot_res = sum(1 for x in all_rows if x["resolved"])
    tot_t1 = sum(1 for x in all_rows if x["top1_hit"])
    tot_usd = sum(float(x["exact_usd"]) for x in all_rows)
    stat = {
        "total_trials": tot_n,
        "total_resolved": tot_res,
        "resolved_rate_mean": round(tot_res / tot_n, 6) if tot_n else 0.0,
        "resolved_rate_sd": round(_run_sd(per_rep_res), 6),
        "per_repeat_resolved_rates": [round(x, 4) for x in per_rep_res],
        "total_top1": tot_t1,
        "top1_rate_mean": round(tot_t1 / tot_n, 6) if tot_n else 0.0,
        "top1_rate_sd": round(_run_sd(per_rep_t1), 6),
        "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
        "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
        "rollback_count": sum(1 for x in all_rows if x["repro_guard_rollback"]),
        "avg_exact_usd": round(tot_usd / tot_n, 6) if tot_n else 0.0,
        "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
    }
    return (
        stat,
        {tid: sum(t_res[tid]) / len(t_res[tid]) for tid in tids},
        {tid: sum(t_usd[tid]) / len(t_usd[tid]) for tid in tids},
    )


def build_report_md(summary: Mapping[str, Any]) -> str:
    arms = summary["by_arm"]
    lines = [
        "# Exp 18：剥离人工路径前缀后的零先验六臂对照与 2×2 因子分解报告（35 任务 × 3 轮 = 630 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **输入清洗门禁**：恰好剥离 `{summary['input_manifest_summary']['ext20_stripped_count']}/35` 题人工模板前缀（`ORIG15` 15 题逐字节不变；清洗后精确定位路径残留 `{summary['input_manifest_summary']['offline_audit_exact_path_remaining']}`；语料哈希 `{summary['input_manifest_summary']['cleaned_corpus_sha256'][:16]}`）。`requests__requests-c74ea7cf`（极简合并公告标题）保留于主分析分母。  ",
        "> **统计口径**：所有比率均由原始计数 `total_resolved / total_trials` 直接舍入至一位小数，`±` 为 3 次运行样本标准差（SD），区间为按来源层（`ORIG15` / `EXT20_stripped`）的任务级配对 Bootstrap 95% CI。",
        "",
        "---",
        "",
        "## 一、全集 35 题六臂主表（每臂 `N = 105`，交错运行）",
        "",
        "| 实验臂 | **Blind Resolve (Mean ± SD)** | 总通过 | 逐轮明细 | Top-1 (Mean ± SD) | `cf` (`N=105`) | `empty` | 回滚数 | 单题均价 | `$/fix` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in arms:
            continue
        r = arms[arm]
        res_pct = (r["total_resolved"] / r["total_trials"]) * 100.0
        t1_pct = (r["total_top1"] / r["total_trials"]) * 100.0
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_resolved_rates"])
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | **`{res_pct:.1f}% ± {r['resolved_rate_sd']*100:.1f}%`** "
            f"| `{r['total_resolved']}/{r['total_trials']}` | `{per_rep}` "
            f"| `{t1_pct:.1f}% ± {r['top1_rate_sd']*100:.1f}%` "
            f"| `{r['compile_fail_count']}` | `{r['empty_patch_count']}` | `{r['rollback_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、预注册两项确认性主检验（唯一主终点：Blind Resolve，Holm-Bonferroni 校正）",
        "",
        "| 预注册主检验 | 科学问题 | Δ Blind Resolve | 胜/平/负 | 原始双尾 $p$ | **Holm 校正 $p$** | 分层任务级 Bootstrap 95% CI | USD 均差 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    prim_desc = {
        "H_Legacy_2R_vs_Z0b_StaticB2_ReAct": "整套进化流净差 vs 主动静态 ReAct 基线（同模型同 2R）",
        "H_GuardV2_2R_vs_H_Legacy_2R": "固定 2R 下 Guard v2 净效应（消除轮数混杂）",
    }
    for k, rec in summary["primary_confirmatory_tests"].items():
        ci = rec["stratified_bootstrap_95_ci"]
        lines.append(
            f"| `{k}` | {prim_desc.get(k, '—')} | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` "
            f"| `{rec['p_two_sided_raw']:.4f}` | **`{rec['p_two_sided_holm']:.4f}`** "
            f"| `[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp` | `${rec['usd_diff']:+.5f}` |"
        )

    lines += [
        "",
        "## 三、Group H 2×2 因子分解与交互项（描述性，不另作多重显著性筛选）",
        "",
        "| 分解项（记 `L2, L3, G2, G3`） | 含义 | 点估计 (pp) | 胜/平/负 | 分层任务级 Bootstrap 95% CI |",
        "| :--- | :--- | :---: | :---: | :---: |",
    ]
    for k, rec in summary["factorial_decomposition"].items():
        ci = rec["stratified_bootstrap_95_ci"]
        wtl = f"`{rec['wins']}/{rec['ties']}/{rec['losses']}`" if "wins" in rec else "—"
        lines.append(
            f"| `{k}` | {rec['meaning']} | **`{rec['delta_pp']:+.2f} pp`** | {wtl} "
            f"| `[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp` |"
        )

    lines += [
        "",
        "## 四、按任务来源分层结果（描述性：`ORIG15` 15 题 vs `EXT20_stripped` 20 题）",
        "",
        "| 实验臂 | `ORIG15` Top-1 (`N=45`) | `ORIG15` Blind Resolve (`N=45`) | `EXT20_stripped` Top-1 (`N=60`) | `EXT20_stripped` Blind Resolve (`N=60`) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in arms:
            continue
        s1 = summary["by_source_stratum"]["ORIG15"][arm]
        s2 = summary["by_source_stratum"]["EXT20_stripped"][arm]
        lines.append(
            f"| **{arm}** | `{s1['total_top1']}/{s1['total_trials']} ({s1['top1_rate_mean']*100:.1f}%)` "
            f"| **`{s1['total_resolved']}/{s1['total_trials']} ({s1['resolved_rate_mean']*100:.1f}%)`** "
            f"| `{s2['total_top1']}/{s2['total_trials']} ({s2['top1_rate_mean']*100:.1f}%)` "
            f"| **`{s2['total_resolved']}/{s2['total_trials']} ({s2['resolved_rate_mean']*100:.1f}%)`** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 18: 剥离人工路径前缀后的零先验六臂对照 (630 trials)")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    parser.add_argument("--manifest-only", action="store_true", help="仅运行 Gate 1 清单校验并落盘，不调用 LLM")
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)
    orig15_ids = [t for t in holdout_ids if t in ORIG15_SET]
    ext20_ids = [t for t in holdout_ids if t not in ORIG15_SET]

    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    manifest = build_and_verify_input_manifest(f2p, holdout_ids, schema_sha)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp18_input_manifest.json", manifest)

    if args.manifest_only:
        print(
            f"[EXP 18 GATE 1 OK] stripped={manifest['ext20_stripped_count']}/35, "
            f"exact_path_remaining={manifest['offline_audit_exact_path_remaining']}, "
            f"corpus_sha={manifest['cleaned_corpus_sha256'][:16]}",
            flush=True,
        )
        return

    wf_a = build_single_agent_workflow()
    wf_b2 = build_aligned_static_b2_workflow()
    wf_h2 = load_frozen_evolved_tester_workflow()
    wf_h3 = clone_with_retries(wf_h2, max_outer_retries=2)
    client = LLMClient(model_map=HETERO_MODEL_MAP)

    def _make_ev(*, guard_v2: bool) -> MultiAgentDAGEvaluator:
        return MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="repo_search",
            strip_synthetic_path_prefix=True,
            non_destructive_repro_guard=guard_v2,
            repro_guard_v2=guard_v2,
            repro_guard_min_remaining_tokens=900,
        )

    arm_cfgs = {
        "Z0_KeywordGrep": (wf_a, _make_ev(guard_v2=False)),
        "Z0b_StaticB2_ReAct": (wf_b2, _make_ev(guard_v2=False)),
        "H_Legacy_2R": (wf_h2, _make_ev(guard_v2=False)),
        "H_Legacy_3R": (wf_h3, _make_ev(guard_v2=False)),
        "H_GuardV2_2R": (wf_h2, _make_ev(guard_v2=True)),
        "H_GuardV2_3R": (wf_h3, _make_ev(guard_v2=True)),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    run_arms = [a for a in ARM_ORDER if a in args.arms]
    total = args.repeats * len(holdout_ids) * len(run_arms)
    print(
        f"[EXP 18 CLEAN ZERO-PRIOR INIT] schema_sha={schema_sha[:12]}, corpus_sha={manifest['cleaned_corpus_sha256'][:12]}, "
        f"M={len(holdout_ids)}, repeats={args.repeats}, arms={run_arms} (INTERLEAVED)",
        flush=True,
    )

    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for t_idx, tid in enumerate(holdout_ids, 1):
            for arm in run_arms:
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                wf, ev = arm_cfgs[arm]
                res_one = None
                for net_try in range(3):
                    res_list = ev.evaluate(wf, [tid])
                    res_one = res_list[0]
                    has_err = (not res_one.resolved) and any(
                        e.category == "error" for e in (res_one.failure_evidence or [])
                    )
                    if not has_err:
                        break
                    if net_try < 2:
                        time.sleep(6.0 * (net_try + 1))
                assert res_one is not None
                tel_key = f"{wf.workflow_id}::{tid}"
                ltel = dict(ev.localization_telemetry.get(tel_key) or {})
                rtel = dict(ev.repair_telemetry.get(tel_key) or {})
                ledger = dict(rtel.get("token_by_model") or {})
                exact_usd = compute_exact_ledger_usd(ledger)
                ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
                rec = {
                    "repeat": rep_idx,
                    "arm": arm,
                    "task_id": tid,
                    "repo": f2p.tasks[tid].repo_name,
                    "source_stratum": "ORIG15" if tid in ORIG15_SET else "EXT20_stripped",
                    "top1_hit": bool(ltel.get("top1_hit", False)),
                    "top2_hit": bool(ltel.get("top2_hit", False)),
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                    "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                    "attempts_used": int(rtel.get("attempts_used") or 1),
                    "exact_usd": round(exact_usd, 8),
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or exact_usd == 0.0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done:3d}/{total}] r{rep_idx} {t_idx:2d}/35 {arm:19s} {tid:26s} "
                    f"t1={int(rec['top1_hit'])} res={int(rec['resolved'])} cf={int(rec['compile_failed'])} "
                    f"rb={int(rec['repro_guard_rollback'])} usd=${exact_usd:.5f}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    t_res_map: Dict[str, Dict[str, float]] = {}
    t_usd_map: Dict[str, Dict[str, float]] = {}
    by_source: Dict[str, Dict[str, Any]] = {"ORIG15": {}, "EXT20_stripped": {}}

    for arm in run_arms:
        st, tres, tusd = _summarize_arm_subset(records, arm, holdout_ids, args.repeats)
        by_arm[arm] = st
        t_res_map[arm] = tres
        t_usd_map[arm] = tusd
        by_source["ORIG15"][arm], _, _ = _summarize_arm_subset(records, arm, orig15_ids, args.repeats)
        by_source["EXT20_stripped"][arm], _, _ = _summarize_arm_subset(records, arm, ext20_ids, args.repeats)

    # Pre-registered Primary Confirmatory Tests (2 comparisons + Holm-Bonferroni)
    primary_specs = [
        ("H_Legacy_2R_vs_Z0b_StaticB2_ReAct", "H_Legacy_2R", "Z0b_StaticB2_ReAct"),
        ("H_GuardV2_2R_vs_H_Legacy_2R", "H_GuardV2_2R", "H_Legacy_2R"),
    ]
    raw_p_map: Dict[str, float] = {}
    primary_tests: Dict[str, Any] = {}
    for pname, a, b in primary_specs:
        if a not in t_res_map or b not in t_res_map:
            continue
        diffs_map = {tid: t_res_map[a][tid] - t_res_map[b][tid] for tid in holdout_ids}
        diffs = [diffs_map[tid] for tid in holdout_ids]
        usd_diff = sum(t_usd_map[a][tid] - t_usd_map[b][tid] for tid in holdout_ids) / len(holdout_ids)
        sf = exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42)
        raw_p_map[pname] = float(sf["p_two_sided"])
        primary_tests[pname] = {
            "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
            "wins": sum(1 for d in diffs if d > 1e-9),
            "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
            "losses": sum(1 for d in diffs if d < -1e-9),
            "usd_diff": round(usd_diff, 6),
            "p_two_sided_raw": round(float(sf["p_two_sided"]), 6),
            "p_two_sided_holm": None,
            "stratified_bootstrap_95_ci": stratified_paired_bootstrap_ci(
                diffs_map, orig15_ids, ext20_ids, n_boot=10_000, seed=42
            ),
        }
    holm_p = holm_bonferroni_adjust(raw_p_map)
    for pname, adj_p in holm_p.items():
        primary_tests[pname]["p_two_sided_holm"] = adj_p

    # Descriptive 2x2 Factorial Decomposition (L2, L3, G2, G3)
    decomp: Dict[str, Any] = {}
    if all(a in t_res_map for a in ("H_Legacy_2R", "H_Legacy_3R", "H_GuardV2_2R", "H_GuardV2_3R")):
        def _add_pair(key: str, meaning: str, dmap: Dict[str, float], include_wtl: bool = True) -> None:
            ds = [dmap[t] for t in holdout_ids]
            entry: Dict[str, Any] = {
                "meaning": meaning,
                "delta_pp": round(sum(ds) / len(ds) * 100.0, 2),
                "stratified_bootstrap_95_ci": stratified_paired_bootstrap_ci(
                    dmap, orig15_ids, ext20_ids, n_boot=10_000, seed=42
                ),
            }
            if include_wtl:
                entry["wins"] = sum(1 for d in ds if d > 1e-9)
                entry["ties"] = sum(1 for d in ds if abs(d) <= 1e-9)
                entry["losses"] = sum(1 for d in ds if d < -1e-9)
            decomp[key] = entry

        _add_pair("L3 - L2", "纯轮数效应 (Legacy 下 2R -> 3R)", {t: t_res_map["H_Legacy_3R"][t] - t_res_map["H_Legacy_2R"][t] for t in holdout_ids})
        _add_pair("G3 - L3", "纯 Guard v2 效应 (固定 3R)", {t: t_res_map["H_GuardV2_3R"][t] - t_res_map["H_Legacy_3R"][t] for t in holdout_ids})
        _add_pair("G2 - L2", "纯 Guard v2 效应 (固定 2R，同 Primary 2)", {t: t_res_map["H_GuardV2_2R"][t] - t_res_map["H_Legacy_2R"][t] for t in holdout_ids})
        _add_pair("G3 - G2", "纯轮数效应 (Guard v2 下 2R -> 3R)", {t: t_res_map["H_GuardV2_3R"][t] - t_res_map["H_GuardV2_2R"][t] for t in holdout_ids})
        _add_pair("G3 - L2", "对角线总差 = (L3 - L2) + (G3 - L3)", {t: t_res_map["H_GuardV2_3R"][t] - t_res_map["H_Legacy_2R"][t] for t in holdout_ids})
        _add_pair(
            "(G3 - L3) - (G2 - L2)",
            "2×2 交互项（Guard 效应是否随轮数改变）",
            {
                t: (t_res_map["H_GuardV2_3R"][t] - t_res_map["H_Legacy_3R"][t])
                - (t_res_map["H_GuardV2_2R"][t] - t_res_map["H_Legacy_2R"][t])
                for t in holdout_ids
            },
            include_wtl=False,
        )

    summary = {
        "experiment": "exp18_zero_prior_clean",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "input_manifest_summary": {
            "orig15_count": manifest["orig15_count"],
            "ext20_stripped_count": manifest["ext20_stripped_count"],
            "offline_audit_exact_path_remaining": manifest["offline_audit_exact_path_remaining"],
            "offline_audit_basename_remaining": manifest["offline_audit_basename_remaining"],
            "cleaned_corpus_sha256": manifest["cleaned_corpus_sha256"],
        },
        "by_arm": by_arm,
        "by_source_stratum": by_source,
        "primary_confirmatory_tests": primary_tests,
        "factorial_decomposition": decomp,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp18_zero_prior_clean_summary.json", summary)
        (d / "exp18_zero_prior_clean_report.md").write_text(md, encoding="utf-8")

    print("\n" + md, flush=True)
    print(f"[EXP 18 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
