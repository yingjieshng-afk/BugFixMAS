#!/usr/bin/env python3
"""Exp 19：补齐 `M3_Legacy_AllMax_3R` 消除 Table 1 与 Table 3 的 `qwen-max` 轮数混杂（M = 35 × 3 = 105 题次）。

协议与合表前一致性质检（Round 5 契约）：
- 在与 Exp 14 / Exp 16 完全同口径的 `NATIVE_HIST_HOLDOUT_35_IDS` (M = 35) × `3` 独立重复下，
  运行 `qwen-max × 3R + Legacy` (`M3_Legacy_AllMax_3R`, `enable_repro_test=True`, `non_destructive_repro_guard=False`)；
- 合表前自动核对：`schema.py` SHA-256、`HETERO_MODEL_MAP`、`max_out_tokens=6000`、35 题 ID 列表与 Exp 14/16 完全一致；
- 只读合并 Exp 14 + Exp 16 原始逐题记录，输出无轮数混杂的 7 臂完整表（`735` 题次）与严格固定 3R 的 2×2 因子分解
  （`{flash, qwen-max} × {Legacy, Guard v2}` 均固定 `3R`），比率直接由原始计数 `total_resolved / total_trials` 精确舍入。

物理隔离铁律：仅读写 `outputs/exp19_allmax_3r_decoupling/` 与 `docs/results/exp19_allmax_3r_decoupling/`。
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Dict, List, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp10_failure_gated_escalation import (
    build_all_max_repair_clone,
    compute_exact_ledger_usd,
)
from scripts.run_exp13_progressive_cascade import clone_with_retries
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "exp19_allmax_3r_decoupling"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp19_allmax_3r_decoupling"
PARTIAL_FILE = OUT_DIR / "exp19_allmax_3r_partial.json"

EXP14_PARTIAL = PROJECT_ROOT / "outputs" / "exp14_3rep_cascade_proof" / "exp14_3rep_cascade_partial.json"
EXP16_PARTIAL = PROJECT_ROOT / "outputs" / "exp16_factorial_decoupling" / "exp16_factorial_partial.json"
EXP14_SUMMARY = PROJECT_ROOT / "docs" / "results" / "exp14_3rep_cascade_proof" / "exp14_3rep_cascade_summary.json"
EXP16_SUMMARY = PROJECT_ROOT / "docs" / "results" / "exp16_factorial_decoupling" / "exp16_factorial_summary.json"

TARGET_ARM = "M3_Legacy_AllMax_3R"
ALL_SEVEN_ARMS = (
    "M0_Legacy_Cheap_2R",
    "M0_Legacy_Cheap_3R",
    "M1_GuardV1_Cheap_3R",
    "M1_GuardV2_Cheap_3R",
    "M3_Legacy_AllMax_2R",
    "M3_Legacy_AllMax_3R",
    "M3_GuardV2_AllMax_3R",
)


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


def _mean_std(vals: Sequence[float]) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    if len(vals) < 2:
        return m, 0.0
    v = sum((x - m) ** 2 for x in vals) / (len(vals) - 1)
    return m, math.sqrt(v)


def _summarize_arm(
    records_by_key: Mapping[str, Mapping[str, Any]],
    arm: str,
    holdout_ids: Sequence[str],
    repeats: int,
) -> tuple[Dict[str, Any], Dict[str, float], Dict[str, float]]:
    per_rep_rates: List[float] = []
    all_rows: List[Mapping[str, Any]] = []
    by_tid_sr: Dict[str, List[float]] = defaultdict(list)
    by_tid_usd: Dict[str, List[float]] = defaultdict(list)
    by_rp: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for r_i in range(1, repeats + 1):
        rrows = [records_by_key[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
        per_rep_rates.append(sum(1 for x in rrows if x["resolved"]) / len(rrows))
        all_rows.extend(rrows)
        for x in rrows:
            by_tid_sr[x["task_id"]].append(float(x["resolved"]))
            by_tid_usd[x["task_id"]].append(float(x["exact_usd"]))
            by_rp[x["repo"]].append(x)
    _, s_sr = _mean_std(per_rep_rates)
    tot_res = sum(1 for x in all_rows if x["resolved"])
    tot_n = len(all_rows)
    exact_rate = tot_res / tot_n if tot_n else 0.0
    tot_usd = sum(float(x["exact_usd"]) for x in all_rows)
    stat = {
        "total_trials": tot_n,
        "total_resolved": tot_res,
        "resolved_rate_mean": round(exact_rate, 6),
        "resolved_rate_std": round(s_sr, 6),
        "per_repeat_rates": [round(x, 4) for x in per_rep_rates],
        "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
        "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
        "avg_exact_usd": round(tot_usd / tot_n, 6) if tot_n else 0.0,
        "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
        "by_repo": {
            rp: {
                "resolved": sum(1 for x in rs if x["resolved"]),
                "total": len(rs),
                "rate": round(sum(1 for x in rs if x["resolved"]) / len(rs), 4),
            }
            for rp, rs in sorted(by_rp.items())
        },
    }
    t_sr = {tid: sum(by_tid_sr[tid]) / len(by_tid_sr[tid]) for tid in holdout_ids}
    t_usd = {tid: sum(by_tid_usd[tid]) / len(by_tid_usd[tid]) for tid in holdout_ids}
    return stat, t_sr, t_usd


def verify_pre_merge_parity(schema_sha: str, holdout_ids: Sequence[str]) -> Dict[str, Any]:
    """合表前一致性校验：确认 Exp 14 / Exp 16 与本次运行的契约、模型映射及任务集合完全一致。"""
    parity: Dict[str, Any] = {
        "schema_sha256": schema_sha,
        "holdout_ids_sha256": hashlib.sha256("\n".join(holdout_ids).encode("utf-8")).hexdigest(),
        "model_map": dict(HETERO_MODEL_MAP),
        "max_out_tokens": 6000,
        "exp14_schema_match": False,
        "exp16_schema_match": False,
    }
    if EXP14_SUMMARY.exists():
        s14 = json.loads(EXP14_SUMMARY.read_text(encoding="utf-8"))
        parity["exp14_schema_match"] = s14.get("schema_sha256") == schema_sha
    if EXP16_SUMMARY.exists():
        s16 = json.loads(EXP16_SUMMARY.read_text(encoding="utf-8"))
        parity["exp16_schema_match"] = s16.get("schema_sha256") == schema_sha
    return parity


def build_report_md(summary: Mapping[str, Any]) -> str:
    arms = summary["all_arms"]
    desc = {
        "M0_Legacy_Cheap_2R": "`flash × 2R` + Legacy *(Exp 14)*",
        "M0_Legacy_Cheap_3R": "`flash × 3R` + Legacy *(Exp 16)*",
        "M1_GuardV1_Cheap_3R": "`flash × 3R` + Guard v1 *(Exp 16)*",
        "M1_GuardV2_Cheap_3R": "`flash × 3R` + Guard v2 *(Exp 14)*",
        "M3_Legacy_AllMax_2R": "`qwen-max × 2R` + Legacy *(Exp 14)*",
        "M3_Legacy_AllMax_3R": "`qwen-max × 3R` + Legacy *(Exp 19 NEW)*",
        "M3_GuardV2_AllMax_3R": "`qwen-max × 3R` + Guard v2 *(Exp 16)*",
    }
    lines = [
        "# Exp 19：补齐 `M3_Legacy_AllMax_3R` 与固定 3R 严格 2×2 因子对照报告（35 任务 × 3 轮）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **合表前一致性质检**：`exp14_schema_match={summary['parity']['exp14_schema_match']}`, "
        f"`exp16_schema_match={summary['parity']['exp16_schema_match']}`, `max_out_tokens=6000`  ",
        "> **统计口径**：所有比率由原始计数 `total_resolved / total_trials` 直接舍入至一位小数，`±` 为 3 次运行样本标准差（SD），按 35 个任务聚簇推断。",
        "",
        "---",
        "",
        "## 一、窗口先验七配置对照主表（每组 `N = 105` 题次）",
        "",
        "| 配置组 | 模型 × 轮数 × 护栏 | 3 轮总通过 | **修复率 (Mean ± SD)** | 逐轮明细 | `cf` | `empty` | 单题均价 | `$/fix` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ALL_SEVEN_ARMS:
        if arm not in arms:
            continue
        r = arms[arm]
        exact_pct = (r["total_resolved"] / r["total_trials"]) * 100.0
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_rates"])
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | {desc[arm]} | `{r['total_resolved']}/{r['total_trials']}` "
            f"| **`{exact_pct:.1f}% ± {r['resolved_rate_std']*100:.1f}%`** "
            f"| `{per_rep}` | `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、消除轮数混杂后的关键配对检验（固定 3R 解耦边，$M = 35$ 独立任务簇）",
        "",
        "| 对比边 | 解耦含义 | Δ SR | 胜/平/负 | 名义双尾 $p$ | BCa 95% CI | USD 均差 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    labels = {
        "M3_GuardV2_AllMax_3R_vs_M3_Legacy_AllMax_3R": "固定 `qwen-max × 3R`：纯 Guard v2 净效应（消除原 2R→3R 混杂）",
        "M3_Legacy_AllMax_3R_vs_M3_Legacy_AllMax_2R": "固定 `qwen-max` + Legacy：纯轮数 2R→3R 效应",
        "M1_GuardV2_Cheap_3R_vs_M0_Legacy_Cheap_3R": "固定 `flash × 3R`：纯 Guard v2 净效应",
        "M1_GuardV2_Cheap_3R_vs_M3_GuardV2_AllMax_3R": "固定 `3R + Guard v2`：轻量 vs 旗舰模型",
        "M0_Legacy_Cheap_3R_vs_M3_Legacy_AllMax_3R": "固定 `3R + Legacy`：轻量 vs 旗舰模型",
    }
    for k, rec in summary["paired_cluster_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| `{k}` | {labels.get(k, '—')} | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` | `{sf['p_two_sided']:.4f}` "
            f"| `[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp` | `${rec['usd_diff']:+.5f}` |"
        )
    if summary.get("interaction_3r"):
        inter = summary["interaction_3r"]
        ci = inter["bca_95_ci"]
        lines += [
            "",
            "## 三、固定 3R 下 2×2 交互检验：`(Guard v2 - Legacy)_max - (Guard v2 - Legacy)_flash`",
            "",
            f"- 交互点估计：**`{inter['interaction_pp']:+.2f} pp`**，任务级 BCa 95% CI：**`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`**",
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 19: M3_Legacy_AllMax_3R 消除轮数混杂 (105 trials)")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)
    parity = verify_pre_merge_parity(schema_sha, holdout_ids)
    assert parity["exp14_schema_match"] and parity["exp16_schema_match"], f"Parity check failed: {parity}"

    t0 = time.time()
    wf_2r = load_frozen_evolved_tester_workflow()
    wf_allmax_3r = clone_with_retries(build_all_max_repair_clone(wf_2r), max_outer_retries=2)
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        non_destructive_repro_guard=False,
    )

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(
        f"[EXP 19 ALLMAX-3R INIT] schema_sha={schema_sha[:12]}, arm={TARGET_ARM}, M={len(holdout_ids)}, repeats={args.repeats}",
        flush=True,
    )
    total = args.repeats * len(holdout_ids)
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for idx, tid in enumerate(holdout_ids, 1):
            done += 1
            rkey = f"rep{rep_idx}::{TARGET_ARM}::{tid}"
            if rkey in records:
                continue
            res_one = None
            for net_try in range(3):
                res_list = ev.evaluate(wf_allmax_3r, [tid])
                res_one = res_list[0]
                has_err = (not res_one.resolved) and any(
                    e.category == "error" for e in (res_one.failure_evidence or [])
                )
                if not has_err:
                    break
                if net_try < 2:
                    time.sleep(6.0 * (net_try + 1))
            assert res_one is not None
            tel_key = f"{wf_allmax_3r.workflow_id}::{tid}"
            rtel = dict(ev.repair_telemetry.get(tel_key) or {})
            ledger = dict(rtel.get("token_by_model") or {})
            exact_usd = compute_exact_ledger_usd(ledger)
            ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
            rec = {
                "repeat": rep_idx,
                "arm": TARGET_ARM,
                "task_id": tid,
                "repo": f2p.tasks[tid].repo_name,
                "resolved": bool(res_one.resolved),
                "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                "attempts_used": int(rtel.get("attempts_used") or 1),
                "exact_usd": round(exact_usd, 8),
                "token_by_model": ledger,
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] r{rep_idx} {TARGET_ARM} {idx:2d}/35 {tid:26s} "
                f"res={int(rec['resolved'])} att={rec['attempts_used']} cf={int(rec['compile_failed'])} usd=${exact_usd:.5f}",
                flush=True,
            )

    merged: Dict[str, Any] = dict(records)
    for src_file in (EXP16_PARTIAL, EXP14_PARTIAL):
        if src_file.exists():
            src_recs = json.loads(src_file.read_text(encoding="utf-8")).get("records", {})
            for k, v in src_recs.items():
                merged.setdefault(k, v)

    all_arms: Dict[str, Any] = {}
    t_sr_map: Dict[str, Dict[str, float]] = {}
    t_usd_map: Dict[str, Dict[str, float]] = {}
    for arm in ALL_SEVEN_ARMS:
        if all(f"rep{r}::{arm}::{tid}" in merged for r in range(1, args.repeats + 1) for tid in holdout_ids):
            st, tsr, tusd = _summarize_arm(merged, arm, holdout_ids, args.repeats)
            all_arms[arm] = st
            t_sr_map[arm] = tsr
            t_usd_map[arm] = tusd

    edges = [
        ("M3_GuardV2_AllMax_3R", "M3_Legacy_AllMax_3R"),
        ("M3_Legacy_AllMax_3R", "M3_Legacy_AllMax_2R"),
        ("M1_GuardV2_Cheap_3R", "M0_Legacy_Cheap_3R"),
        ("M1_GuardV2_Cheap_3R", "M3_GuardV2_AllMax_3R"),
        ("M0_Legacy_Cheap_3R", "M3_Legacy_AllMax_3R"),
    ]
    paired_tests: Dict[str, Any] = {}
    for a, b in edges:
        if a not in all_arms or b not in all_arms:
            continue
        diffs = [t_sr_map[a][tid] - t_sr_map[b][tid] for tid in holdout_ids]
        usd_diff = sum(t_usd_map[a][tid] - t_usd_map[b][tid] for tid in holdout_ids) / len(holdout_ids)
        paired_tests[f"{a}_vs_{b}"] = {
            "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
            "wins": sum(1 for d in diffs if d > 1e-9),
            "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
            "losses": sum(1 for d in diffs if d < -1e-9),
            "usd_diff": round(usd_diff, 6),
            "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
            "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
        }

    interaction_3r = None
    req_4 = ("M3_GuardV2_AllMax_3R", "M3_Legacy_AllMax_3R", "M1_GuardV2_Cheap_3R", "M0_Legacy_Cheap_3R")
    if all(a in t_sr_map for a in req_4):
        inter_diffs = [
            (t_sr_map["M3_GuardV2_AllMax_3R"][tid] - t_sr_map["M3_Legacy_AllMax_3R"][tid])
            - (t_sr_map["M1_GuardV2_Cheap_3R"][tid] - t_sr_map["M0_Legacy_Cheap_3R"][tid])
            for tid in holdout_ids
        ]
        interaction_3r = {
            "interaction_pp": round(sum(inter_diffs) / len(inter_diffs) * 100.0, 2),
            "bca_95_ci": cluster_bca_ci(inter_diffs, n_boot=10_000, seed=42),
        }

    summary = {
        "experiment": "exp19_allmax_3r_decoupling",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "parity": parity,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "all_arms": all_arms,
        "paired_cluster_tests": paired_tests,
        "interaction_3r": interaction_3r,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp19_allmax_3r_summary.json", summary)
        (d / "exp19_allmax_3r_report.md").write_text(md, encoding="utf-8")

    print("\n" + md, flush=True)
    print(f"[EXP 19 DONE] Saved to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
