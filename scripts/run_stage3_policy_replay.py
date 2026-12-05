#!/usr/bin/env python3
"""Stage 3 M3: Unified Step 2 Counterfactual Diagnostic & Step 3 Policy Replay Engine.

Pure Python standard library (zero external dependencies). Consumes frozen `branch_table.jsonl`
and `snapshots.jsonl` to produce:
  1. Step 2 Diagnostic Report (`step2_diagnostic_report.md`, `step2_diagnostic_summary.json`,
     `step2_task_arm_heatmap.svg`):
     - Per-arm resolve rate, oracle-pass@k vs selected-pass@1, visible false-pass rate, $/fix, wall P50/P95
     - Stratified D2 table (`regression_degenerate=True` vs `False`)
     - 2x2 factorial + causal contrasts (traceback, structural vs lexical, escalation, oracle ceiling, STOP)
     - Denoised action-library oracle upper bound (subtracting A0 pass@k noise floor) + cross-fitted learnable gain
     - Automated G1-G4 pre-registered investment gate verdicts
  2. Step 3 Counterfactual Policy Replay Report (`step3_policy_replay_report.md`,
     `step3_policy_replay_summary.json`, `step3_pareto_frontier.svg`):
     - Evaluates R0_Anchor, P0_BestFixed, P1_VerifierHeuristic, P2_VAR_Frozen (within-repo & cross-repo),
       P3_VAR_Online (identical init to P2, visible-only Dev-calibrated proxy + freeze guard),
       Abl_MismatchedHistory, Abl_RandomMatched, and Abl_StrongFirst
     - Dual budget regimes: per-task hard cap + fixed stream total budget tiers (1.0x, 1.25x, 1.5x, 2.0x R0)
     - Paired cluster sign-flip permutation, Holm-Bonferroni correction, BCa 95%/90% CIs, TOST verdicts
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import random
import statistics
import sys
from typing import Any, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.evaluation.contract_router import (
    ContractEvidenceRouter,
    ContractFeaturizer,
    D1_PROD_ACTIONS,
    D2_PROD_ACTIONS,
    build_heuristic_decision,
)

SESOI_PP = 0.05


# ---------------------------------------------------------------------------
# Pure-stdlib statistics (self-contained so script runs standalone anywhere)
# ---------------------------------------------------------------------------

def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_ppf(p: float) -> float:
    if p <= 0.0:
        return -8.0
    if p >= 1.0:
        return 8.0
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00)
    if p < 0.02425:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)
    if p <= 0.97575:
        q = p - 0.5
        r = q * q
        return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0)


def exact_sign_flip_p(
    diffs: Sequence[float],
    *,
    null_shift: float = 0.0,
    alternative: str = "two-sided",
    max_exact_nonzero: int = 18,
    mc_iters: int = 20000,
    seed: int = 20261205,
) -> float:
    shifted = [float(d) - float(null_shift) for d in diffs]
    m = len(shifted)
    if m == 0:
        return 1.0
    obs = sum(shifted) / m
    nz = [x for x in shifted if abs(x) > 1e-12]
    k = len(nz)
    if k == 0:
        return 1.0
    eps = 1e-12
    if k <= max_exact_nonzero:
        total = 1 << k
        extreme = 0
        for mask in range(total):
            s = sum(val if ((mask >> j) & 1) else -val for j, val in enumerate(nz))
            stat = s / m
            if (alternative == "two-sided" and abs(stat) >= abs(obs) - eps) or (
                alternative == "less" and stat <= obs + eps
            ) or (alternative == "greater" and stat >= obs - eps):
                extreme += 1
        return extreme / total
    rng = random.Random(seed)
    extreme = 0
    for _ in range(mc_iters):
        s = sum(val if rng.getrandbits(1) else -val for val in nz)
        stat = s / m
        if (alternative == "two-sided" and abs(stat) >= abs(obs) - eps) or (
            alternative == "less" and stat <= obs + eps
        ) or (alternative == "greater" and stat >= obs - eps):
            extreme += 1
    return (extreme + 1) / (mc_iters + 1)


def cluster_bca_ci(
    diffs: Sequence[float],
    *,
    alpha: float = 0.05,
    n_boot: int = 3000,
    seed: int = 20261205,
) -> tuple[float, float]:
    vals = [float(d) for d in diffs]
    n = len(vals)
    if n == 0:
        return 0.0, 0.0
    if n == 1 or all(abs(v - vals[0]) < 1e-12 for v in vals):
        return vals[0], vals[0]
    obs = sum(vals) / n
    rng = random.Random(seed)
    boots = sorted(sum(vals[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    prop_less = min(max(sum(1 for b in boots if b < obs) / n_boot, 1.0 / (n_boot + 1)), n_boot / (n_boot + 1))
    z0 = _norm_ppf(prop_less)
    tot = sum(vals)
    jacks = [(tot - v) / (n - 1) for v in vals]
    j_mean = sum(jacks) / n
    num = sum((j_mean - j) ** 3 for j in jacks)
    den = sum((j_mean - j) ** 2 for j in jacks)
    acc = num / (6.0 * (den ** 1.5)) if den > 1e-15 else 0.0

    def _q(z_a: float) -> float:
        denom = 1.0 - acc * (z0 + z_a)
        return _norm_cdf(z_a) if abs(denom) < 1e-9 else _norm_cdf(z0 + (z0 + z_a) / denom)

    i_lo = min(max(int(round(_q(_norm_ppf(alpha / 2.0)) * (n_boot - 1))), 0), n_boot - 1)
    i_hi = min(max(int(round(_q(_norm_ppf(1.0 - alpha / 2.0)) * (n_boot - 1))), 0), n_boot - 1)
    return round(boots[i_lo], 6), round(boots[i_hi], 6)


def paired_inference(diffs: Sequence[float], *, sesoi: float = SESOI_PP, seed: int = 20261205) -> dict[str, Any]:
    vals = [float(d) for d in diffs]
    m = len(vals)
    mean_d = sum(vals) / m if m else 0.0
    sd_d = statistics.stdev(vals) if m > 1 else 0.0
    # Astra one-sided alpha=0.05, 80% power planning formula for 5pp superiority: ((1.645+0.842)*sd/0.05)^2
    n_req_d1_5pp = int(math.ceil(((2.487 * sd_d) / sesoi) ** 2)) if sd_d > 1e-6 else 0
    p_two = exact_sign_flip_p(vals, null_shift=0.0, alternative="two-sided", seed=seed)
    p_one_gt0 = exact_sign_flip_p(vals, null_shift=0.0, alternative="greater", seed=seed)
    p_up = exact_sign_flip_p(vals, null_shift=sesoi, alternative="less", seed=seed + 1)
    p_lo = exact_sign_flip_p(vals, null_shift=-sesoi, alternative="greater", seed=seed + 2)
    p_tost = max(p_up, p_lo)
    ci95 = list(cluster_bca_ci(vals, alpha=0.05, seed=seed))
    ci90 = list(cluster_bca_ci(vals, alpha=0.10, seed=seed + 3))
    if p_two < 0.05 and ci95[0] > 0.0 and mean_d >= sesoi:
        verdict = "Practical Advantage (>= +5pp)"
    elif p_two < 0.05 and ci95[0] > 0.0:
        verdict = "Statistically Positive (< +5pp)"
    elif p_tost < 0.05 and ci90[0] > -sesoi and ci90[1] < sesoi:
        verdict = "Equivalent within +/-5pp (TOST)"
    elif p_up < 0.05 or ci95[1] < sesoi:
        verdict = "Practical Gain Ruled Out (Upper < +5pp)"
    else:
        verdict = "Inconclusive (CI spans 0 and +5pp)"
    return {
        "m": m,
        "mean_diff": round(mean_d, 6),
        "sd_diff": round(sd_d, 6),
        "confirm_d1_n_80pct_power_5pp": n_req_d1_5pp,
        "p_one_sided_gt0": round(p_one_gt0, 4),
        "p_two_sided": round(p_two, 4),
        "p_upper_lt_sesoi": round(p_up, 4),
        "p_tost": round(p_tost, 4),
        "ci95": ci95,
        "ci90": ci90,
        "verdict": verdict,
    }


def holm_adjust(p_values: Mapping[str, float]) -> dict[str, float]:
    items = sorted(p_values.items(), key=lambda kv: kv[1])
    m = len(items)
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for idx, (k, p) in enumerate(items):
        val = min(1.0, p * (m - idx))
        running_max = max(running_max, val)
        adjusted[k] = round(running_max, 4)
    return adjusted


def _percentile(vals: Sequence[float], pct: float) -> float:
    if not vals:
        return 0.0
    s = sorted(float(v) for v in vals)
    idx = min(len(s) - 1, max(0, int(round((pct / 100.0) * (len(s) - 1)))))
    return round(s[idx], 3)


# ---------------------------------------------------------------------------
# Data Loading Helpers
# ---------------------------------------------------------------------------

def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def build_branch_index(
    branch_rows: Sequence[Mapping[str, Any]],
) -> tuple[
    dict[tuple[str, str, str], list[dict[str, Any]]],
    dict[str, dict[str, Any]],
]:
    """Index branch rows by (snapshot_id, decision_point, action) with deterministic deduplication."""
    idx: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    seen_exact: set[tuple[str, str, str, int]] = set()
    ev_meta_by_snap: dict[str, dict[str, Any]] = {}
    for r in branch_rows:
        sid = str(r["snapshot_id"])
        dp = str(r["decision_point"])
        act = str(r["action"])
        sidx = int(r.get("sample_idx", 0))
        ek = (sid, dp, act, sidx)
        if ek in seen_exact:
            continue
        seen_exact.add(ek)
        idx[(sid, dp, act)].append(dict(r))
        em = r.get("extra_meta") or {}
        pack_meta = em.get("evidence_pack_meta") or em.get("evidence_meta")
        if isinstance(pack_meta, Mapping) and isinstance(pack_meta.get("unresolved_counts"), Mapping):
            if sid not in ev_meta_by_snap or "struct" in act or "scope" in act:
                ev_meta_by_snap[sid] = dict(pack_meta)
    for k in idx:
        idx[k].sort(key=lambda r: int(r.get("sample_idx", 0)))
    return idx, ev_meta_by_snap


def _visible_select(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Select first sample passing visible verification, else sample_idx=0 (zero hidden leakage)."""
    for r in rows:
        if bool(r.get("visible_pass")):
            return r
    return rows[0]


# ---------------------------------------------------------------------------
# Part I: Step 2 Diagnostic & G1-G4 Investment Gate Analysis
# ---------------------------------------------------------------------------

def analyze_step2_diagnostics(
    branch_rows: Sequence[Mapping[str, Any]],
    snapshots: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    snap_by_id = {str(s["snapshot_id"]): s for s in snapshots}
    branch_idx, ev_meta_by_snap = build_branch_index(branch_rows)

    # Filter snapshots that actually appear in branch_rows
    active_sids = sorted({str(r["snapshot_id"]) for r in branch_rows if str(r["snapshot_id"]) in snap_by_id})
    active_snaps = [snap_by_id[sid] for sid in active_sids]
    d1_snaps = [s for s in active_snaps if bool(s.get("att0_failed"))]
    d2_snaps = [s for s in active_snaps if not bool(s.get("att0_failed"))]

    # Per-arm metrics
    arm_keys = sorted({(str(r["decision_point"]), str(r["action"])) for r in branch_rows})
    arms_summary: dict[str, Any] = {}
    for dp, act in arm_keys:
        sub_snaps = d1_snaps if dp == "D1" else d2_snaps
        task_means: list[float] = []
        task_oracle: list[float] = []
        task_sel: list[float] = []
        vis_pass_cnt = 0
        vis_fp_cnt = 0
        trials = 0
        hid_trials = 0
        retry_usds: list[float] = []
        e2e_usds: list[float] = []
        walls: list[float] = []
        by_repo: dict[str, dict[str, Any]] = {}

        for s in sub_snaps:
            rows = branch_idx.get((str(s["snapshot_id"]), dp, act), [])
            if not rows:
                continue
            ys = [1.0 if r["hidden_resolved"] else 0.0 for r in rows]
            task_means.append(sum(ys) / len(ys))
            task_oracle.append(1.0 if any(y > 0.5 for y in ys) else 0.0)
            sel = _visible_select(rows)
            task_sel.append(1.0 if sel["hidden_resolved"] else 0.0)
            trials += len(rows)
            hid_trials += sum(1 for y in ys if y > 0.5)
            vis_pass_cnt += sum(1 for r in rows if r["visible_pass"])
            vis_fp_cnt += sum(1 for r in rows if r["visible_pass"] and not r["hidden_resolved"])
            for r in rows:
                u = float(r.get("usd") or 0.0)
                a0 = float(r.get("att0_usd") or s.get("att0_usd") or 0.0)
                retry_usds.append(u)
                e2e_usds.append(u + a0)
                walls.append(float(r.get("wall_s") or 0.0))
            rb = by_repo.setdefault(str(s["repo"]), {"n_tasks": 0, "sum_task_rate": 0.0, "oracle_hits": 0})
            rb["n_tasks"] += 1
            rb["sum_task_rate"] += sum(ys) / len(ys)
            rb["oracle_hits"] += int(any(y > 0.5 for y in ys))

        n_t = len(task_means)
        tot_e2e_usd = sum(e2e_usds)
        arms_summary[f"{dp}::{act}"] = {
            "decision_point": dp,
            "action": act,
            "n_tasks": n_t,
            "trials": trials,
            "task_mean_resolve_rate": round(sum(task_means) / n_t, 4) if n_t else 0.0,
            "oracle_pass_at_k": round(sum(task_oracle) / n_t, 4) if n_t else 0.0,
            "selected_pass_at_1": round(sum(task_sel) / n_t, 4) if n_t else 0.0,
            "oracle_minus_selected_pp": round(100.0 * (sum(task_oracle) - sum(task_sel)) / n_t, 2) if n_t else 0.0,
            "visible_pass_rate": round(vis_pass_cnt / trials, 4) if trials else 0.0,
            "visible_false_pass_rate": round(vis_fp_cnt / vis_pass_cnt, 4) if vis_pass_cnt else 0.0,
            "mean_retry_usd": round(sum(retry_usds) / len(retry_usds), 6) if retry_usds else 0.0,
            "mean_e2e_usd": round(tot_e2e_usd / len(e2e_usds), 6) if e2e_usds else 0.0,
            "usd_per_fix": round(tot_e2e_usd / hid_trials, 6) if hid_trials else None,
            "wall_p50_s": _percentile(walls, 50),
            "wall_p95_s": _percentile(walls, 95),
            "by_repo": {
                rk: {
                    "n_tasks": rv["n_tasks"],
                    "mean_rate": round(rv["sum_task_rate"] / rv["n_tasks"], 4) if rv["n_tasks"] else 0.0,
                    "oracle_pass_k": round(rv["oracle_hits"] / rv["n_tasks"], 4) if rv["n_tasks"] else 0.0,
                }
                for rk, rv in sorted(by_repo.items())
            },
        }

    # Stratified D2 analysis by regression_degenerate & orig_repro_valid
    d2_strat: dict[str, dict[str, Any]] = {}
    for s in d2_snaps:
        sid = str(s["snapshot_id"])
        deg = bool(s.get("regression_degenerate", False))
        rv = bool(s.get("repro_valid", False))
        stratum = f"deg={deg}|repro_valid={rv}"
        slot = d2_strat.setdefault(stratum, {"n_tasks": 0, "v0_sum": 0.0, "v1_sum": 0.0, "v1_caught_fp": 0, "v1_trials": 0})
        v0 = branch_idx.get((sid, "D2", "V0_accept"), [])
        v1 = branch_idx.get((sid, "D2", "V1_verify_more"), [])
        if not v0 and not v1:
            continue
        slot["n_tasks"] += 1
        if v0:
            slot["v0_sum"] += sum(1.0 for r in v0 if r["hidden_resolved"]) / len(v0)
        if v1:
            slot["v1_sum"] += sum(1.0 for r in v1 if r["hidden_resolved"]) / len(v1)
            slot["v1_trials"] += len(v1)
            slot["v1_caught_fp"] += sum(1 for r in v1 if (r.get("extra_meta") or {}).get("caught_false_pass"))
    for slot in d2_strat.values():
        n = slot["n_tasks"]
        slot["v0_rate"] = round(slot["v0_sum"] / n, 4) if n else 0.0
        slot["v1_rate"] = round(slot["v1_sum"] / n, 4) if n else 0.0
        slot["delta_pp"] = round(100.0 * (slot["v1_rate"] - slot["v0_rate"]), 2)

    # Key causal paired contrasts (task-mean differences)
    def _paired_contrast(dp: str, arm_a: str, arm_b: str) -> dict[str, Any] | None:
        sub = d1_snaps if dp == "D1" else d2_snaps
        diffs: list[float] = []
        for s in sub:
            sid = str(s["snapshot_id"])
            ra = branch_idx.get((sid, dp, arm_a), [])
            rb = branch_idx.get((sid, dp, arm_b), [])
            if ra and rb:
                ma = sum(1.0 for r in ra if r["hidden_resolved"]) / len(ra)
                mb = sum(1.0 for r in rb if r["hidden_resolved"]) / len(rb)
                diffs.append(ma - mb)
        if not diffs:
            return None
        return paired_inference(diffs)

    contrast_specs = [
        ("D1", "A0_cheap_stack", "A1_cheap_nostack", "traceback_causal_value"),
        ("D1", "A3_cheap_struct", "A2_cheap_lexical", "struct_vs_lexical_same_budget"),
        ("D1", "A3_cheap_struct", "A0_cheap_stack", "struct_vs_default_stack"),
        ("D1", "A3v2_cheap_struct_stack", "A2_cheap_lexical", "struct_v2_vs_lexical_same_budget"),
        ("D1", "A3v2_cheap_struct_stack", "A0_cheap_stack", "struct_v2_vs_default_stack"),
        ("D1", "A3v2_cheap_struct_stack", "A3_cheap_struct", "struct_v2_vs_struct_v1"),
        ("D1", "A3v2_cheap_struct_nostack", "A1_cheap_nostack", "struct_v2_nostack_vs_nostack"),
        ("D1", "A3v2_cheap_struct_nostack", "A0_cheap_stack", "struct_v2_nostack_vs_default_stack"),
        ("D1", "A3v3_scope_complete_stack", "A0_cheap_stack", "scope_v3_stack_vs_default_stack"),
        ("D1", "A3v3_scope_complete_stack", "A2_cheap_lexical", "scope_v3_stack_vs_lexical_stack"),
        ("D1", "A6_oracle_ctx_diag", "A3v3_scope_complete_stack", "retrieval_ceiling_gap_v3_stack"),
        ("D1", "A3v3_scope_complete_nostack", "A1_cheap_nostack", "scope_v3_nostack_vs_default_nostack"),
        ("D1", "A3v3_scope_complete_nostack", "A2_cheap_lexical_nostack", "scope_v3_nostack_vs_lexical_nostack"),
        ("D1", "A3v3_scope_complete_nostack", "A0_cheap_stack", "scope_v3_nostack_vs_default_stack"),
        ("D1", "A6_oracle_ctx_diag", "A3v3_scope_complete_nostack", "retrieval_ceiling_gap_v3_nostack"),
        ("D1", "A3v3_scope_stack", "A0_cheap_stack", "scope_v3b_stack_vs_default_stack"),
        ("D1", "A3v3_scope_stack", "A2_cheap_lexical", "scope_v3b_stack_vs_lexical_stack"),
        ("D1", "A3v3_scope_true_nostack", "A1_cheap_nostack", "scope_v3b_nostack_vs_default_nostack"),
        ("D1", "A3v3_scope_true_nostack", "A2_lexical_true_nostack", "scope_v3b_nostack_vs_lexical_nostack"),
        ("D1", "A6_oracle_ctx_diag", "A3v2_cheap_struct_stack", "retrieval_ceiling_gap_v2"),
        ("D1", "A4_strong_stack", "A0_cheap_stack", "compute_escalation_value"),
        ("D1", "A5_strong_struct", "A3_cheap_struct", "strong_given_struct"),
        ("D1", "A6_oracle_ctx_diag", "A3_cheap_struct", "retrieval_ceiling_gap"),
        ("D1", "A0_cheap_stack", "A_STOP_keep_att0", "retry_vs_keep_att0"),
        ("D2", "V1_verify_more", "V0_accept", "d2_verify_more_vs_accept"),
    ]
    contrasts: dict[str, Any] = {}
    for dp, a, b, label in contrast_specs:
        res = _paired_contrast(dp, a, b)
        if res is not None:
            contrasts[label] = {"dp": dp, "arm_a": a, "arm_b": b, **res}

    # Denoised Action-Library Oracle Upper Bound (scaled across ALL active tasks: D1 + D2!)
    prod_d1 = [a for a in D1_PROD_ACTIONS if f"D1::{a}" in arms_summary]
    prod_d2 = [a for a in D2_PROD_ACTIONS if f"D2::{a}" in arms_summary]

    best_d1 = max(prod_d1, key=lambda a: arms_summary[f"D1::{a}"]["task_mean_resolve_rate"]) if prod_d1 else ""
    best_d2 = max(prod_d2, key=lambda a: arms_summary[f"D2::{a}"]["task_mean_resolve_rate"]) if prod_d2 else ""

    e2e_oracle_diffs: list[float] = []
    e2e_raw_union_hits = 0
    e2e_best_fixed_sum = 0.0
    for s in active_snaps:
        sid = str(s["snapshot_id"])
        dp = "D1" if bool(s.get("att0_failed")) else "D2"
        pool = prod_d1 if dp == "D1" else prod_d2
        best_a = best_d1 if dp == "D1" else best_d2
        rates_a: dict[str, float] = {}
        any_hit = False
        for a in pool:
            rs = branch_idx.get((sid, dp, a), [])
            if rs:
                r_mean = sum(1.0 for r in rs if r["hidden_resolved"]) / len(rs)
                rates_a[a] = r_mean
                if any(r["hidden_resolved"] for r in rs):
                    any_hit = True
        if not rates_a:
            continue
        best_task_rate = max(rates_a.values())
        fixed_rate = rates_a.get(best_a, 0.0)
        e2e_oracle_diffs.append(best_task_rate - fixed_rate)
        e2e_raw_union_hits += int(any_hit)
        e2e_best_fixed_sum += fixed_rate

    denoised_oracle = paired_inference(e2e_oracle_diffs)
    a0_info = arms_summary.get("D1::A0_cheap_stack", {})
    a0_noise_gap_pp = round(
        100.0 * (a0_info.get("oracle_pass_at_k", 0.0) - a0_info.get("task_mean_resolve_rate", 0.0)),
        2,
    )

    # Cross-fitted learnable gain on active_snaps (leave-one-repo-out + 5-fold grouped by task)
    cross_fit_diffs: list[float] = []
    n_active = len(active_snaps)
    if n_active >= 6 and prod_d1:
        fold_count = min(5, n_active)
        for fold in range(fold_count):
            test_sids = {str(active_snaps[i]["snapshot_id"]) for i in range(n_active) if i % fold_count == fold}
            train_rows = [r for r in branch_rows if str(r["snapshot_id"]) not in test_sids]
            router = ContractEvidenceRouter(
                featurizer=ContractFeaturizer(include_repo_id=False),
                d1_actions=prod_d1,
                d2_actions=prod_d2 or ("V0_accept",),
                cost_lambda=0.0,
                uncertainty_kappa=0.25,
                l2_reg=2.5,
            ).fit_from_branch_table(train_rows, snap_by_id, ev_meta_by_snap)

            for sid in sorted(test_sids):
                s = snap_by_id[sid]
                dp = "D1" if bool(s.get("att0_failed")) else "D2"
                pool = prod_d1 if dp == "D1" else prod_d2
                best_a = best_d1 if dp == "D1" else best_d2
                if not pool:
                    continue
                dec = router.select_action(s, decision_point=dp, allowed_actions=pool, evidence_meta=ev_meta_by_snap.get(sid))
                r_sel = branch_idx.get((sid, dp, dec.action), [])
                r_fix = branch_idx.get((sid, dp, best_a), [])
                if r_sel and r_fix:
                    y_sel = sum(1.0 for r in r_sel if r["hidden_resolved"]) / len(r_sel)
                    y_fix = sum(1.0 for r in r_fix if r["hidden_resolved"]) / len(r_fix)
                    cross_fit_diffs.append(y_sel - y_fix)
    learnable_gain = paired_inference(cross_fit_diffs) if cross_fit_diffs else None

    # Automated G1-G4 Pre-Registered Decision Gates
    oracle_ci95_hi = denoised_oracle["ci95"][1] if denoised_oracle["m"] else 0.0
    g1_pass = oracle_ci95_hi >= SESOI_PP
    # G2: Verifier distortion or oracle-pass@k - selected@1 >= 8pp
    d1_stop_rate = arms_summary.get("D1::A_STOP_keep_att0", {}).get("task_mean_resolve_rate", 0.0)
    d2_v0_fp = 1.0 - arms_summary.get("D2::V0_accept", {}).get("task_mean_resolve_rate", 1.0) if "D2::V0_accept" in arms_summary else 0.0
    max_sel_gap = max((v["oracle_minus_selected_pp"] for v in arms_summary.values()), default=0.0)
    g2_trigger = (d1_stop_rate >= 0.20) or (d2_v0_fp >= 0.20) or (max_sel_gap >= 8.0)

    c_ret = contrasts.get("retrieval_ceiling_gap", {})
    c_str_lex = contrasts.get("struct_vs_lexical_same_budget", {})
    g3_fix_index = (c_ret.get("mean_diff", 0.0) >= 0.05) and (c_str_lex.get("mean_diff", 0.0) < 0.02)
    g3_keep_struct = c_str_lex.get("mean_diff", 0.0) >= 0.03

    c_esc = contrasts.get("compute_escalation_value", {})
    c_esc_s = contrasts.get("strong_given_struct", {})
    g4_prune_strong = (c_esc.get("mean_diff", 0.0) < 0.02) and (c_esc_s.get("mean_diff", 0.0) < 0.02)

    gates = {
        "G1_routing_headroom": {
            "status": "PASS (Proceed to Router)" if g1_pass else "STOP (Oracle Upper < +5pp)",
            "denoised_e2e_oracle_pp": round(denoised_oracle["mean_diff"] * 100.0, 2),
            "denoised_e2e_ci95_pp": [round(x * 100.0, 2) for x in denoised_oracle["ci95"]],
            "learnable_crossfit_pp": round(learnable_gain["mean_diff"] * 100.0, 2) if learnable_gain else None,
        },
        "G2_verifier_selection_priority": {
            "status": "TRIGGERED (Verifier/Selection Priority #1)" if g2_trigger else "NORMAL",
            "d1_stop_fn_rate": round(d1_stop_rate, 4),
            "d2_v0_fp_rate": round(d2_v0_fp, 4),
            "max_oracle_minus_selected_pp": max_sel_gap,
        },
        "G3_structural_index": {
            "status": (
                "FIX_INDEX_FIRST" if g3_fix_index else ("KEEP_STRUCT_ACTION" if g3_keep_struct else "OPTIONAL_OR_PRUNE_STRUCT")
            ),
            "struct_vs_lexical_pp": round(c_str_lex.get("mean_diff", 0.0) * 100.0, 2) if c_str_lex else None,
            "oracle_ctx_minus_struct_pp": round(c_ret.get("mean_diff", 0.0) * 100.0, 2) if c_ret else None,
        },
        "G4_model_escalation": {
            "status": "PRUNE_STRONG_MODEL" if g4_prune_strong else "KEEP_STRONG_MODEL",
            "strong_vs_cheap_pp": round(c_esc.get("mean_diff", 0.0) * 100.0, 2) if c_esc else None,
            "strong_struct_vs_cheap_struct_pp": round(c_esc_s.get("mean_diff", 0.0) * 100.0, 2) if c_esc_s else None,
        },
    }

    # Per-stage breakdown on D1: A_STOP_keep_att0 vs A0_cheap_stack vs A3_cheap_struct vs A4_strong_stack
    d1_by_stage: dict[str, dict[str, Any]] = {}
    stage_arms = (
        "A_STOP_keep_att0",
        "A0_cheap_stack",
        "A1_cheap_nostack",
        "A2_cheap_lexical",
        "A3_cheap_struct",
        "A3v2_cheap_struct_stack",
        "A3v2_cheap_struct_nostack",
        "A3v3_scope_complete_stack",
        "A3v3_scope_complete_nostack",
        "A4_strong_stack",
        "A5_strong_struct",
        "A6_oracle_ctx_diag",
    )
    for s in d1_snaps:
        sid = str(s["snapshot_id"])
        st = str(s.get("att0_stage") or "other")
        slot = d1_by_stage.setdefault(st, {"n_tasks": 0, "arms": defaultdict(list)})
        slot["n_tasks"] += 1
        for a in stage_arms:
            rs = branch_idx.get((sid, "D1", a), [])
            if rs:
                slot["arms"][a].append(sum(1.0 for r in rs if r["hidden_resolved"]) / len(rs))
    d1_by_stage_clean: dict[str, Any] = {}
    for st, slot in sorted(d1_by_stage.items()):
        d1_by_stage_clean[st] = {
            "n_tasks": slot["n_tasks"],
            "arm_rates": {
                a: round(sum(vs) / len(vs), 4)
                for a, vs in slot["arms"].items()
                if vs
            },
        }

    # Paired rescues & regressions vs A_STOP_keep_att0 + Astra conventional FPR/FNR/FDP/FOR
    rescues_vs_stop: dict[str, Any] = {}
    for dp, act in arm_keys:
        if dp != "D1" or act == "A_STOP_keep_att0":
            continue
        resc = 0.0
        regr = 0.0
        n_common = 0
        for s in d1_snaps:
            sid = str(s["snapshot_id"])
            rs_a = branch_idx.get((sid, "D1", act), [])
            rs_s = branch_idx.get((sid, "D1", "A_STOP_keep_att0"), [])
            if rs_a and rs_s:
                n_common += 1
                ya = sum(1.0 for r in rs_a if r["hidden_resolved"]) / len(rs_a)
                ys = sum(1.0 for r in rs_s if r["hidden_resolved"]) / len(rs_s)
                if ya > ys:
                    resc += ya - ys
                elif ys > ya:
                    regr += ys - ya
        rescues_vs_stop[act] = {
            "n_tasks": n_common,
            "expected_rescues": round(resc, 3),
            "expected_regressions": round(regr, 3),
            "net_tasks": round(resc - regr, 3),
            "net_pp": round(100.0 * (resc - regr) / n_common, 2) if n_common else 0.0,
        }

    # Exact Astra verifier terminology on frozen att0 snapshots (TP/FP/FN/TN)
    tp_att0 = sum(
        1
        for s in d2_snaps
        if branch_idx.get((str(s["snapshot_id"]), "D2", "V0_accept"), [{}])[0].get("hidden_resolved", False)
    )
    fp_att0 = len(d2_snaps) - tp_att0
    fn_att0 = sum(
        1
        for s in d1_snaps
        if branch_idx.get((str(s["snapshot_id"]), "D1", "A_STOP_keep_att0"), [{}])[0].get("hidden_resolved", False)
    )
    tn_att0 = len(d1_snaps) - fn_att0
    verifier_rates = {
        "TP": tp_att0,
        "FP": fp_att0,
        "FN": fn_att0,
        "TN": tn_att0,
        "FDP_false_discovery_among_vis_pass": round(fp_att0 / (tp_att0 + fp_att0), 4) if (tp_att0 + fp_att0) else 0.0,
        "FOR_false_omission_among_vis_fail": round(fn_att0 / (fn_att0 + tn_att0), 4) if (fn_att0 + tn_att0) else 0.0,
        "FPR_conventional": round(fp_att0 / (fp_att0 + tn_att0), 4) if (fp_att0 + tn_att0) else 0.0,
        "FNR_conventional": round(fn_att0 / (fn_att0 + tp_att0), 4) if (fn_att0 + tp_att0) else 0.0,
    }

    # Astra Locked Dev Graduation Check (>= +5.0pp against EACH of matched Default and matched Lexical + LORO stability)
    dev_graduation: dict[str, Any] = {}
    for label, cand_arm, def_arm, lex_arm in (
        ("v3_stack", "A3v3_scope_complete_stack", "A0_cheap_stack", "A2_cheap_lexical"),
        ("v3_nostack", "A3v3_scope_complete_nostack", "A1_cheap_nostack", "A2_cheap_lexical_nostack"),
        ("v3b_stack", "A3v3_scope_stack", "A0_cheap_stack", "A2_cheap_lexical"),
        ("v3b_true_nostack", "A3v3_scope_true_nostack", "A1_cheap_nostack", "A2_lexical_true_nostack"),
        ("v2_stack", "A3v2_cheap_struct_stack", "A0_cheap_stack", "A2_cheap_lexical"),
    ):
        c_def = _paired_contrast("D1", cand_arm, def_arm)
        c_lex = _paired_contrast("D1", cand_arm, lex_arm)
        if c_def is not None and c_lex is not None:
            # Per-repo and leave-one-repo-out (LORO) stability checks per Astra
            by_repo_def: dict[str, list[float]] = defaultdict(list)
            by_repo_lex: dict[str, list[float]] = defaultdict(list)
            slice_toks: list[float] = []
            for s in d1_snaps:
                sid = str(s["snapshot_id"])
                rp = str(s["repo"])
                rc = branch_idx.get((sid, "D1", cand_arm), [])
                rd = branch_idx.get((sid, "D1", def_arm), [])
                rl = branch_idx.get((sid, "D1", lex_arm), [])
                if rc:
                    mc = sum(1.0 for r in rc if r["hidden_resolved"]) / len(rc)
                    for r in rc:
                        em = (r.get("extra_meta") or {}).get("evidence_pack_meta") or {}
                        if isinstance(em.get("est_tokens"), (int, float)):
                            slice_toks.append(float(em["est_tokens"]))
                    if rd:
                        md_v = sum(1.0 for r in rd if r["hidden_resolved"]) / len(rd)
                        by_repo_def[rp].append(mc - md_v)
                    if rl:
                        ml_v = sum(1.0 for r in rl if r["hidden_resolved"]) / len(rl)
                        by_repo_lex[rp].append(mc - ml_v)
            repos_all = sorted(set(by_repo_def) | set(by_repo_lex))
            loro_def_vals = []
            loro_lex_vals = []
            for drop_r in repos_all:
                rem_d = [v for rp, vs in by_repo_def.items() if rp != drop_r for v in vs]
                rem_l = [v for rp, vs in by_repo_lex.items() if rp != drop_r for v in vs]
                if rem_d:
                    loro_def_vals.append(sum(rem_d) / len(rem_d))
                if rem_l:
                    loro_lex_vals.append(sum(rem_l) / len(rem_l))
            min_loro_def_pp = round(min(loro_def_vals) * 100.0, 2) if loro_def_vals else 0.0
            min_loro_lex_pp = round(min(loro_lex_vals) * 100.0, 2) if loro_lex_vals else 0.0
            per_repo_def_pp = {rp: round((sum(vs) / len(vs)) * 100.0, 2) for rp, vs in sorted(by_repo_def.items()) if vs}
            per_repo_lex_pp = {rp: round((sum(vs) / len(vs)) * 100.0, 2) for rp, vs in sorted(by_repo_lex.items()) if vs}
            grad_pass = (c_def["mean_diff"] >= SESOI_PP) and (c_lex["mean_diff"] >= SESOI_PP)
            dev_graduation[label] = {
                "candidate": cand_arm,
                "vs_default": def_arm,
                "vs_lexical": lex_arm,
                "delta_vs_default_pp": round(c_def["mean_diff"] * 100.0, 2),
                "delta_vs_lexical_pp": round(c_lex["mean_diff"] * 100.0, 2),
                "min_loro_vs_default_pp": min_loro_def_pp,
                "min_loro_vs_lexical_pp": min_loro_lex_pp,
                "per_repo_delta_vs_default_pp": per_repo_def_pp,
                "per_repo_delta_vs_lexical_pp": per_repo_lex_pp,
                "mean_slice_est_tokens": round(sum(slice_toks) / len(slice_toks), 1) if slice_toks else None,
                "sd_vs_default": c_def["sd_diff"],
                "sd_vs_lexical": c_lex["sd_diff"],
                "confirm_d1_n_needed_default": c_def["confirm_d1_n_80pct_power_5pp"],
                "confirm_d1_n_needed_lexical": c_lex["confirm_d1_n_80pct_power_5pp"],
                "graduates_5pp_rule": grad_pass,
            }

    # Pre-Registered Option A Intersection-Union Conjunction Confirmation (v3_stack vs Default & Lexical)
    option_a_conjunction: dict[str, Any] = {}
    c_oa_def = _paired_contrast("D1", "A3v3_scope_complete_stack", "A0_cheap_stack")
    c_oa_lex = _paired_contrast("D1", "A3v3_scope_complete_stack", "A2_cheap_lexical")
    if c_oa_def is not None and c_oa_lex is not None:
        # Also compute sample_idx==0 single-trial sensitivity check
        s0_def_diffs: list[float] = []
        s0_lex_diffs: list[float] = []
        for s in d1_snaps:
            sid = str(s["snapshot_id"])
            rv = branch_idx.get((sid, "D1", "A3v3_scope_complete_stack"), [])
            rd = branch_idx.get((sid, "D1", "A0_cheap_stack"), [])
            rl = branch_idx.get((sid, "D1", "A2_cheap_lexical"), [])
            if rv and rd:
                s0_def_diffs.append((1.0 if rv[0]["hidden_resolved"] else 0.0) - (1.0 if rd[0]["hidden_resolved"] else 0.0))
            if rv and rl:
                s0_lex_diffs.append((1.0 if rv[0]["hidden_resolved"] else 0.0) - (1.0 if rl[0]["hidden_resolved"] else 0.0))
        p_iut_one = max(c_oa_def["p_one_sided_gt0"], c_oa_lex["p_one_sided_gt0"])
        p_iut_two = max(c_oa_def["p_two_sided"], c_oa_lex["p_two_sided"])
        both_ge_5pp = (c_oa_def["mean_diff"] >= SESOI_PP) and (c_oa_lex["mean_diff"] >= SESOI_PP)
        if p_iut_one < 0.05 and both_ge_5pp:
            oa_verdict = "CONFIRMED_PRACTICAL_SUPERIORITY (IUT one-sided p < 0.05 & both >= +5pp)"
        elif p_iut_one < 0.05:
            oa_verdict = "CONFIRMED_STATISTICAL_SUPERIORITY (IUT one-sided p < 0.05)"
        elif c_oa_def["ci95"][1] < SESOI_PP or c_oa_lex["ci95"][1] < SESOI_PP:
            oa_verdict = "PRACTICAL_SUPERIORITY_RULED_OUT (at least one 95% CI upper < +5pp)"
        else:
            oa_verdict = "INCONCLUSIVE_PRECISION_LIMITED (CI spans 0 and +5pp)"
        option_a_conjunction = {
            "candidate": "A3v3_scope_complete_stack",
            "vs_default": c_oa_def,
            "vs_lexical": c_oa_lex,
            "sample0_vs_default": paired_inference(s0_def_diffs) if s0_def_diffs else None,
            "sample0_vs_lexical": paired_inference(s0_lex_diffs) if s0_lex_diffs else None,
            "iut_p_one_sided": round(p_iut_one, 4),
            "iut_p_two_sided": round(p_iut_two, 4),
            "both_ge_5pp": both_ge_5pp,
            "verdict": oa_verdict,
        }

    # Build Task x Arm matrix for heatmap rendering
    task_arm_matrix: list[dict[str, Any]] = []
    for s in sorted(active_snaps, key=lambda x: (str(x["repo"]), str(x["att0_stage"]), str(x["task_id"]))):
        sid = str(s["snapshot_id"])
        dp = "D1" if bool(s.get("att0_failed")) else "D2"
        row_cells: dict[str, float | None] = {}
        for dp_k, act_k in arm_keys:
            if dp_k != dp:
                row_cells[act_k] = None
            else:
                rs = branch_idx.get((sid, dp_k, act_k), [])
                row_cells[act_k] = round(sum(1.0 for r in rs if r["hidden_resolved"]) / len(rs), 3) if rs else None
        task_arm_matrix.append(
            {
                "task_id": s["task_id"],
                "repo": s["repo"],
                "att0_stage": s["att0_stage"],
                "dp": dp,
                "cells": row_cells,
            }
        )

    return {
        "n_active_snapshots": len(active_snaps),
        "n_d1_failed": len(d1_snaps),
        "n_d2_internal_pass": len(d2_snaps),
        "best_fixed_d1": best_d1,
        "best_fixed_d2": best_d2,
        "arms": arms_summary,
        "verifier_rates_astra": verifier_rates,
        "rescues_and_regressions_vs_stop": rescues_vs_stop,
        "dev_graduation_checks": dev_graduation,
        "option_a_conjunction": option_a_conjunction,
        "d1_by_stage": d1_by_stage_clean,
        "d2_stratified": d2_strat,
        "contrasts": contrasts,
        "denoised_e2e_oracle": denoised_oracle,
        "a0_same_action_noise_floor_pp": a0_noise_gap_pp,
        "cross_fitted_learnable_gain": learnable_gain,
        "gates": gates,
        "task_arm_matrix": task_arm_matrix,
    }


# ---------------------------------------------------------------------------
# Part II: Step 3 Counterfactual Policy Replay (Dual Budget & Online Streams)
# ---------------------------------------------------------------------------

def _replay_policy_on_stream(
    *,
    policy_name: str,
    ordered_snaps: Sequence[Mapping[str, Any]],
    branch_idx: Mapping[tuple[str, str, str], list[dict[str, Any]]],
    ev_meta_by_snap: Mapping[str, Mapping[str, Any]],
    router: ContractEvidenceRouter | None,
    d1_actions: Sequence[str],
    d2_actions: Sequence[str],
    stream_budget_usd: float | None = None,
    per_task_cap_usd: float | None = None,
    sample_idx_mode: str = "mean",  # "sample0" (confirm primary) or "mean" (dev variance-reduced)
    matched_action_probs: Mapping[str, Mapping[str, float]] | None = None,
    seed: int = 20261205,
    online_mode: str = "none",  # "none" | "true" | "mismatched"
) -> dict[str, Any]:
    rng = random.Random(seed)
    rem_budget = float(stream_budget_usd) if stream_budget_usd is not None else 1e9
    active_router = router.clone() if (router is not None and online_mode in {"true", "mismatched"}) else router

    per_task_y: dict[str, float] = {}
    per_task_usd: dict[str, float] = {}
    action_counts: Counter[str] = Counter()
    walls: list[float] = []
    tot_usd = 0.0
    tot_y = 0.0
    n_budget_fallbacks = 0
    seen_feature_pool: list[list[float]] = []

    est_costs = {
        a: (active_router.mean_costs.get((dp, a), 0.0) if active_router else 0.0)
        for dp, pool in (("D1", d1_actions), ("D2", d2_actions))
        for a in pool
    }

    for step_idx, s in enumerate(ordered_snaps):
        sid = str(s["snapshot_id"])
        tid = str(s["task_id"])
        dp = "D1" if bool(s.get("att0_failed")) else "D2"
        pool = list(d1_actions if dp == "D1" else d2_actions)
        att0_u = float(s.get("att0_usd") or 0.0)

        # Charge full att0 cost to stream budget (shared across all policies)
        rem_budget = max(0.0, rem_budget - att0_u)
        eff_rem = min(rem_budget, float(per_task_cap_usd)) if per_task_cap_usd is not None else rem_budget
        fallback_act = "A_STOP_keep_att0" if dp == "D1" else "V0_accept"

        dec = None
        if policy_name == "R0_Anchor":
            pref = "A0_cheap_stack_T0" if dp == "D1" else "V0_accept"
            act = pref if (pref in branch_idx_actions(branch_idx, sid, dp) and est_costs.get(pref, 0.0) <= eff_rem) else (
                "A0_cheap_stack" if (dp == "D1" and "A0_cheap_stack" in pool and est_costs.get("A0_cheap_stack", 0.0) <= eff_rem) else fallback_act
            )
        elif policy_name == "P0_BestFixed":
            pref = active_router.best_fixed_action.get(dp, pool[0]) if active_router else pool[0]
            act = pref if est_costs.get(pref, 0.0) <= eff_rem + 1e-12 else fallback_act
        elif policy_name == "P1_VerifierHeuristic":
            dec = build_heuristic_decision(
                s,
                decision_point=dp,
                allowed_actions=pool,
                evidence_meta=ev_meta_by_snap.get(sid),
                remaining_budget_usd=eff_rem,
                estimated_costs=est_costs,
            )
            act = dec.action
        elif policy_name == "Abl_StrongFirst":
            order = ("A5_strong_struct", "A4_strong_stack", "A3_cheap_struct", "A0_cheap_stack", "A_STOP_keep_att0") if dp == "D1" else ("V1_verify_more", "V0_accept")
            act = next((a for a in order if a in pool and est_costs.get(a, 0.0) <= eff_rem + 1e-12), fallback_act)
        elif policy_name == "Abl_RandomMatched" and matched_action_probs is not None:
            probs = matched_action_probs.get(dp, {})
            feas = [a for a in pool if est_costs.get(a, 0.0) <= eff_rem + 1e-12]
            weights = [max(0.0, probs.get(a, 0.0)) for a in feas]
            if sum(weights) > 0:
                act = rng.choices(feas, weights=weights, k=1)[0]
            else:
                act = fallback_act
        else:
            assert active_router is not None
            dec = active_router.select_action(
                s,
                decision_point=dp,
                allowed_actions=pool,
                evidence_meta=ev_meta_by_snap.get(sid),
                remaining_budget_usd=eff_rem,
            )
            act = dec.action
            if dec.reason == "budget_exhausted":
                n_budget_fallbacks += 1

        rows = branch_idx.get((sid, dp, act), [])
        if not rows:
            # Graceful fallback if arm absent in partial branch table
            act = fallback_act
            rows = branch_idx.get((sid, dp, act), [])
        if not rows:
            continue

        if sample_idx_mode == "sample0":
            chosen = rows[0]
            y_val = 1.0 if chosen["hidden_resolved"] else 0.0
            act_usd = float(chosen.get("usd") or 0.0)
            vis_pass = bool(chosen.get("visible_pass"))
            wall = float(chosen.get("wall_s") or 0.0)
        else:
            y_val = sum(1.0 for r in rows if r["hidden_resolved"]) / len(rows)
            act_usd = sum(float(r.get("usd") or 0.0) for r in rows) / len(rows)
            vis_pass = bool(rows[0].get("visible_pass"))
            wall = sum(float(r.get("wall_s") or 0.0) for r in rows) / len(rows)

        rem_budget = max(0.0, rem_budget - act_usd)
        e2e_u = att0_u + act_usd
        per_task_y[tid] = y_val
        per_task_usd[tid] = e2e_u
        tot_usd += e2e_u
        tot_y += y_val
        walls.append(wall)
        action_counts[f"{dp}:{act}"] += 1

        # Online continual update (P3 or MismatchedHistory) — STRICTLY visible feedback only!
        if active_router is not None and online_mode in {"true", "mismatched"} and dec is not None:
            cur_x = active_router.featurizer.featurize(s, evidence_meta=ev_meta_by_snap.get(sid), remaining_budget_usd=eff_rem)
            seen_feature_pool.append(cur_x)
            feat_override = None
            if online_mode == "mismatched" and len(seen_feature_pool) >= 2:
                # Preserve prefix length & marginal rewards, but break (feature -> action_reward) correspondence
                feat_override = seen_feature_pool[rng.randrange(len(seen_feature_pool) - 1)]
            active_router.observe_online_feedback(
                step_idx=step_idx,
                snap=s,
                decision=dec,
                visible_pass=vis_pass,
                observed_usd=act_usd,
                evidence_meta=ev_meta_by_snap.get(sid),
                remaining_budget_usd=eff_rem,
                force_value_update=(online_mode == "mismatched" and not active_router.online_value_frozen),
                shuffled_features_override=feat_override,
            )

    if active_router is not None and online_mode in {"true", "mismatched"}:
        active_router.assert_history_leak_free()

    n = len(per_task_y)
    return {
        "policy": policy_name,
        "n_tasks": n,
        "e2e_resolve_rate": round(tot_y / n, 4) if n else 0.0,
        "total_resolved_expected": round(tot_y, 3),
        "total_e2e_usd": round(tot_usd, 6),
        "mean_e2e_usd": round(tot_usd / n, 6) if n else 0.0,
        "usd_per_fix": round(tot_usd / tot_y, 6) if tot_y > 1e-9 else None,
        "wall_p50_s": _percentile(walls, 50),
        "wall_p95_s": _percentile(walls, 95),
        "budget_fallbacks": n_budget_fallbacks,
        "action_counts": dict(action_counts.most_common()),
        "online_value_frozen": bool(active_router.online_value_frozen) if active_router else None,
        "per_task_y": per_task_y,
        "per_task_usd": per_task_usd,
    }


def branch_idx_actions(
    branch_idx: Mapping[tuple[str, str, str], list[dict[str, Any]]],
    sid: str,
    dp: str,
) -> set[str]:
    return {a for (s, d, a) in branch_idx.keys() if s == sid and d == dp}


def run_step3_policy_replay(
    *,
    dev_branch_rows: Sequence[Mapping[str, Any]],
    dev_snapshots: Sequence[Mapping[str, Any]],
    eval_branch_rows: Sequence[Mapping[str, Any]] | None = None,
    eval_snapshots: Sequence[Mapping[str, Any]] | None = None,
    cost_lambda: float = 15.0,
    uncertainty_kappa: float = 0.5,
    n_streams: int = 8,
    sample_idx_mode: str = "mean",
) -> dict[str, Any]:
    """Run full counterfactual replay (cross-fitted on Dev if no separate Confirm set supplied)."""
    is_confirm_mode = eval_branch_rows is not None and eval_snapshots is not None
    dev_snap_map = {str(s["snapshot_id"]): s for s in dev_snapshots}
    dev_bidx, dev_ev = build_branch_index(dev_branch_rows)

    avail_d1 = [a for a in D1_PROD_ACTIONS if any(r["decision_point"] == "D1" and r["action"] == a for r in dev_branch_rows)]
    avail_d2 = [a for a in D2_PROD_ACTIONS if any(r["decision_point"] == "D2" and r["action"] == a for r in dev_branch_rows)]
    if not avail_d1:
        avail_d1 = ["A0_cheap_stack"]
    if not avail_d2:
        avail_d2 = ["V0_accept"]

    if is_confirm_mode:
        target_rows = eval_branch_rows or ()
        target_snaps_all = eval_snapshots or ()
    else:
        target_rows = dev_branch_rows
        target_snaps_all = dev_snapshots

    target_snap_map = {str(s["snapshot_id"]): s for s in target_snaps_all}
    target_bidx, target_ev = build_branch_index(target_rows)
    active_sids = sorted({str(r["snapshot_id"]) for r in target_rows if str(r["snapshot_id"]) in target_snap_map})
    active_snaps = [target_snap_map[sid] for sid in active_sids]

    # Train full Dev routers (within-repo & cross-repo) for Confirm or Online stream base
    router_within = ContractEvidenceRouter(
        featurizer=ContractFeaturizer(include_repo_id=True),
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        cost_lambda=cost_lambda,
        uncertainty_kappa=uncertainty_kappa,
    ).fit_from_branch_table(dev_branch_rows, dev_snap_map, dev_ev)

    router_cross = ContractEvidenceRouter(
        featurizer=ContractFeaturizer(include_repo_id=False),
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        cost_lambda=cost_lambda,
        uncertainty_kappa=uncertainty_kappa,
    ).fit_from_branch_table(dev_branch_rows, dev_snap_map, dev_ev)

    # Helper for grouped cross-fitted P2 when evaluating on Dev (zero in-sample optimism!)
    def _eval_p2_crossfit(*, include_repo_id: bool, group_by_repo: bool, stream_budget_usd: float | None = None) -> dict[str, Any]:
        if is_confirm_mode:
            rtr = router_within if include_repo_id else router_cross
            return _replay_policy_on_stream(
                policy_name="P2_VAR_Frozen_WithinRepo" if include_repo_id else "P2_VAR_Frozen_CrossRepo",
                ordered_snaps=active_snaps,
                branch_idx=target_bidx,
                ev_meta_by_snap=target_ev,
                router=rtr,
                d1_actions=avail_d1,
                d2_actions=avail_d2,
                stream_budget_usd=stream_budget_usd,
                sample_idx_mode=sample_idx_mode,
            )

        # Dev mode: strict out-of-fold cross-fitting
        if group_by_repo:
            repos = sorted({str(s["repo"]) for s in active_snaps})
            folds = [[s for s in active_snaps if str(s["repo"]) == rp] for rp in repos]
        else:
            k_fold = min(5, max(2, len(active_snaps)))
            folds = [[active_snaps[i] for i in range(len(active_snaps)) if i % k_fold == f] for f in range(k_fold)]

        merged_y: dict[str, float] = {}
        merged_usd: dict[str, float] = {}
        act_counts: Counter[str] = Counter()
        walls: list[float] = []
        for test_fold in folds:
            if not test_fold:
                continue
            test_sids = {str(s["snapshot_id"]) for s in test_fold}
            train_rows = [r for r in dev_branch_rows if str(r["snapshot_id"]) not in test_sids]
            fold_router = ContractEvidenceRouter(
                featurizer=ContractFeaturizer(include_repo_id=include_repo_id),
                d1_actions=avail_d1,
                d2_actions=avail_d2,
                cost_lambda=cost_lambda,
                uncertainty_kappa=uncertainty_kappa,
            ).fit_from_branch_table(train_rows, dev_snap_map, dev_ev)
            fold_budget = (
                (stream_budget_usd * (len(test_fold) / len(active_snaps)))
                if stream_budget_usd is not None
                else None
            )
            res = _replay_policy_on_stream(
                policy_name="P2_fold",
                ordered_snaps=test_fold,
                branch_idx=target_bidx,
                ev_meta_by_snap=target_ev,
                router=fold_router,
                d1_actions=avail_d1,
                d2_actions=avail_d2,
                stream_budget_usd=fold_budget,
                sample_idx_mode=sample_idx_mode,
            )
            merged_y.update(res["per_task_y"])
            merged_usd.update(res["per_task_usd"])
            act_counts.update(res["action_counts"])
            walls.append(res["wall_p50_s"])

        n = len(merged_y)
        tot_y = sum(merged_y.values())
        tot_u = sum(merged_usd.values())
        return {
            "policy": "P2_VAR_Frozen_WithinRepo" if include_repo_id else "P2_VAR_Frozen_CrossRepo",
            "n_tasks": n,
            "e2e_resolve_rate": round(tot_y / n, 4) if n else 0.0,
            "total_resolved_expected": round(tot_y, 3),
            "total_e2e_usd": round(tot_u, 6),
            "mean_e2e_usd": round(tot_u / n, 6) if n else 0.0,
            "usd_per_fix": round(tot_u / tot_y, 6) if tot_y > 1e-9 else None,
            "wall_p50_s": round(statistics.mean(walls), 3) if walls else 0.0,
            "wall_p95_s": round(max(walls), 3) if walls else 0.0,
            "budget_fallbacks": 0,
            "action_counts": dict(act_counts.most_common()),
            "online_value_frozen": None,
            "per_task_y": merged_y,
            "per_task_usd": merged_usd,
        }

    # 1. Per-task regime (unconstrained stream total)
    r0_res = _replay_policy_on_stream(
        policy_name="R0_Anchor",
        ordered_snaps=active_snaps,
        branch_idx=target_bidx,
        ev_meta_by_snap=target_ev,
        router=router_cross,
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        sample_idx_mode=sample_idx_mode,
    )
    p0_res = _replay_policy_on_stream(
        policy_name="P0_BestFixed",
        ordered_snaps=active_snaps,
        branch_idx=target_bidx,
        ev_meta_by_snap=target_ev,
        router=router_cross,
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        sample_idx_mode=sample_idx_mode,
    )
    p1_res = _replay_policy_on_stream(
        policy_name="P1_VerifierHeuristic",
        ordered_snaps=active_snaps,
        branch_idx=target_bidx,
        ev_meta_by_snap=target_ev,
        router=router_cross,
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        sample_idx_mode=sample_idx_mode,
    )
    p2_within = _eval_p2_crossfit(include_repo_id=True, group_by_repo=False)
    p2_cross = _eval_p2_crossfit(include_repo_id=False, group_by_repo=True)
    strong_res = _replay_policy_on_stream(
        policy_name="Abl_StrongFirst",
        ordered_snaps=active_snaps,
        branch_idx=target_bidx,
        ev_meta_by_snap=target_ev,
        router=router_cross,
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        sample_idx_mode=sample_idx_mode,
    )

    # Compute P2 empirical trigger rates for Abl_RandomMatched
    matched_probs: dict[str, dict[str, float]] = {"D1": {}, "D2": {}}
    for dp_lbl in ("D1", "D2"):
        sub_c = {k.split(":", 1)[1]: v for k, v in p2_cross["action_counts"].items() if k.startswith(f"{dp_lbl}:")}
        tot_c = sum(sub_c.values())
        if tot_c > 0:
            matched_probs[dp_lbl] = {a: cnt / tot_c for a, cnt in sub_c.items()}

    rand_res = _replay_policy_on_stream(
        policy_name="Abl_RandomMatched",
        ordered_snaps=active_snaps,
        branch_idx=target_bidx,
        ev_meta_by_snap=target_ev,
        router=router_cross,
        d1_actions=avail_d1,
        d2_actions=avail_d2,
        matched_action_probs=matched_probs,
        sample_idx_mode=sample_idx_mode,
    )

    # 2. Multi-stream online continual replay: P3_VAR_Online vs P2_Frozen_Init vs Abl_MismatchedHistory
    # All three start from the EXACT SAME initial parameters!
    # In Dev mode (no separate Confirm set), use an honest 50/50 out-of-sample split per stream seed.
    p3_stream_rates: list[float] = []
    p2_init_stream_rates: list[float] = []
    mis_stream_rates: list[float] = []
    p3_task_y_accum: dict[str, list[float]] = defaultdict(list)
    p2_init_task_y_accum: dict[str, list[float]] = defaultdict(list)
    mis_task_y_accum: dict[str, list[float]] = defaultdict(list)
    p3_usds: list[float] = []
    mis_usds: list[float] = []

    for s_idx in range(n_streams):
        perm = list(active_snaps)
        random.Random(1000 + s_idx).shuffle(perm)
        if is_confirm_mode or len(perm) < 10:
            stream_router = router_cross
            stream_eval = perm
        else:
            half = len(perm) // 2
            train_sids = {str(s["snapshot_id"]) for s in perm[:half]}
            train_rows = [r for r in dev_branch_rows if str(r["snapshot_id"]) in train_sids]
            stream_router = ContractEvidenceRouter(
                featurizer=ContractFeaturizer(include_repo_id=False),
                d1_actions=avail_d1,
                d2_actions=avail_d2,
                cost_lambda=cost_lambda,
                uncertainty_kappa=uncertainty_kappa,
            ).fit_from_branch_table(train_rows, dev_snap_map, dev_ev)
            stream_eval = perm[half:]

        r_p2_i = _replay_policy_on_stream(
            policy_name="P2_InitFrozen",
            ordered_snaps=stream_eval,
            branch_idx=target_bidx,
            ev_meta_by_snap=target_ev,
            router=stream_router,
            d1_actions=avail_d1,
            d2_actions=avail_d2,
            sample_idx_mode=sample_idx_mode,
            online_mode="none",
        )
        r_p3 = _replay_policy_on_stream(
            policy_name="P3_VAR_Online",
            ordered_snaps=stream_eval,
            branch_idx=target_bidx,
            ev_meta_by_snap=target_ev,
            router=stream_router,
            d1_actions=avail_d1,
            d2_actions=avail_d2,
            sample_idx_mode=sample_idx_mode,
            seed=2000 + s_idx,
            online_mode="true",
        )
        r_mis = _replay_policy_on_stream(
            policy_name="Abl_MismatchedHistory",
            ordered_snaps=stream_eval,
            branch_idx=target_bidx,
            ev_meta_by_snap=target_ev,
            router=stream_router,
            d1_actions=avail_d1,
            d2_actions=avail_d2,
            sample_idx_mode=sample_idx_mode,
            seed=3000 + s_idx,
            online_mode="mismatched",
        )
        p2_init_stream_rates.append(r_p2_i["e2e_resolve_rate"])
        p3_stream_rates.append(r_p3["e2e_resolve_rate"])
        mis_stream_rates.append(r_mis["e2e_resolve_rate"])
        p3_usds.append(r_p3["mean_e2e_usd"])
        mis_usds.append(r_mis["mean_e2e_usd"])
        for t, y in r_p2_i["per_task_y"].items():
            p2_init_task_y_accum[t].append(y)
        for t, y in r_p3["per_task_y"].items():
            p3_task_y_accum[t].append(y)
        for t, y in r_mis["per_task_y"].items():
            mis_task_y_accum[t].append(y)

    p3_summary = {
        "policy": "P3_VAR_Online",
        "n_tasks": len(p3_task_y_accum),
        "n_streams": n_streams,
        "e2e_resolve_rate": round(statistics.mean(p3_stream_rates), 4) if p3_stream_rates else 0.0,
        "stream_sd": round(statistics.stdev(p3_stream_rates), 4) if len(p3_stream_rates) > 1 else 0.0,
        "mean_e2e_usd": round(statistics.mean(p3_usds), 6) if p3_usds else 0.0,
        "usd_per_fix": round(statistics.mean(p3_usds) / statistics.mean(p3_stream_rates), 6) if (p3_usds and statistics.mean(p3_stream_rates) > 1e-9) else None,
        "online_value_frozen": router_cross.online_value_frozen,
        "dev_proxy_pearson_r": round(router_cross.calibrator.dev_pearson_r, 4),
        "dev_proxy_ece": round(router_cross.calibrator.dev_ece, 4),
    }
    mis_summary = {
        "policy": "Abl_MismatchedHistory",
        "n_tasks": len(mis_task_y_accum),
        "n_streams": n_streams,
        "e2e_resolve_rate": round(statistics.mean(mis_stream_rates), 4) if mis_stream_rates else 0.0,
        "stream_sd": round(statistics.stdev(mis_stream_rates), 4) if len(mis_stream_rates) > 1 else 0.0,
        "mean_e2e_usd": round(statistics.mean(mis_usds), 6) if mis_usds else 0.0,
        "usd_per_fix": round(statistics.mean(mis_usds) / statistics.mean(mis_stream_rates), 6) if (mis_usds and statistics.mean(mis_stream_rates) > 1e-9) else None,
    }

    # 3. Fixed stream total budget tiers (1.0x, 1.25x, 1.5x, 2.0x of R0 total cost)
    r0_tot_usd = max(1e-6, r0_res["total_e2e_usd"])
    budget_tiers: dict[str, dict[str, Any]] = {}
    for mult in (1.0, 1.25, 1.5, 2.0):
        b_usd = r0_tot_usd * mult
        tier_key = f"{mult:.2f}x_R0"
        tier_rows: dict[str, Any] = {}
        for pname, rtr in (
            ("R0_Anchor", router_cross),
            ("P0_BestFixed", router_cross),
            ("P1_VerifierHeuristic", router_cross),
            ("Abl_StrongFirst", router_cross),
        ):
            rr = _replay_policy_on_stream(
                policy_name=pname,
                ordered_snaps=active_snaps,
                branch_idx=target_bidx,
                ev_meta_by_snap=target_ev,
                router=rtr,
                d1_actions=avail_d1,
                d2_actions=avail_d2,
                stream_budget_usd=b_usd,
                sample_idx_mode=sample_idx_mode,
            )
            tier_rows[pname] = {
                "e2e_resolve_rate": rr["e2e_resolve_rate"],
                "mean_e2e_usd": rr["mean_e2e_usd"],
                "usd_per_fix": rr["usd_per_fix"],
                "budget_fallbacks": rr["budget_fallbacks"],
            }
        p2_t = _eval_p2_crossfit(include_repo_id=False, group_by_repo=True, stream_budget_usd=b_usd)
        tier_rows["P2_VAR_Frozen_CrossRepo"] = {
            "e2e_resolve_rate": p2_t["e2e_resolve_rate"],
            "mean_e2e_usd": p2_t["mean_e2e_usd"],
            "usd_per_fix": p2_t["usd_per_fix"],
            "budget_fallbacks": p2_t["budget_fallbacks"],
        }
        budget_tiers[tier_key] = {"stream_budget_usd": round(b_usd, 6), "policies": tier_rows}

    # 4. Pre-registered primary comparisons with Holm-Bonferroni correction
    common_tids = sorted(set(p2_cross["per_task_y"]) & set(p0_res["per_task_y"]))
    h1_diffs = [p2_cross["per_task_y"][t] - p0_res["per_task_y"][t] for t in common_tids]
    h1_within_diffs = [p2_within["per_task_y"][t] - p0_res["per_task_y"][t] for t in common_tids]
    h1_heur_diffs = [p1_res["per_task_y"][t] - p0_res["per_task_y"][t] for t in common_tids]
    h1_r0_diffs = [p2_cross["per_task_y"][t] - r0_res["per_task_y"][t] for t in common_tids]
    # H2: stream-level paired diff (P3_VAR_Online vs identical-init P2_InitFrozen)
    h2_stream_diffs = [a - b for a, b in zip(p3_stream_rates, p2_init_stream_rates)]
    h2_vs_mis_diffs = [a - b for a, b in zip(p3_stream_rates, mis_stream_rates)]

    h1_res = paired_inference(h1_diffs)
    h2_res = paired_inference(h2_stream_diffs)
    holm = holm_adjust({"H1_P2_CrossRepo_vs_P0": h1_res["p_two_sided"], "H2_P3_Online_vs_P2_Init": h2_res["p_two_sided"]})
    h1_res["p_holm"] = holm["H1_P2_CrossRepo_vs_P0"]
    h2_res["p_holm"] = holm["H2_P3_Online_vs_P2_Init"]

    def _strip_task_maps(d: Mapping[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k not in {"per_task_y", "per_task_usd"}}

    return {
        "mode": "confirm_sealed" if is_confirm_mode else "dev_cross_fitted",
        "n_tasks": len(active_snaps),
        "available_d1_actions": avail_d1,
        "available_d2_actions": avail_d2,
        "best_fixed_on_dev": router_cross.best_fixed_action,
        "calibrator_dev_diagnostics": {
            "pearson_r": round(router_cross.calibrator.dev_pearson_r, 4),
            "ece": round(router_cross.calibrator.dev_ece, 4),
            "proxy_decoupled": router_cross.calibrator.proxy_decoupled,
            "online_value_frozen": router_cross.online_value_frozen,
        },
        "policies_per_task_regime": {
            "R0_Anchor": _strip_task_maps(r0_res),
            "P0_BestFixed": _strip_task_maps(p0_res),
            "P1_VerifierHeuristic": _strip_task_maps(p1_res),
            "P2_VAR_Frozen_WithinRepo": _strip_task_maps(p2_within),
            "P2_VAR_Frozen_CrossRepo": _strip_task_maps(p2_cross),
            "P3_VAR_Online": p3_summary,
            "Abl_MismatchedHistory": mis_summary,
            "Abl_RandomMatched": _strip_task_maps(rand_res),
            "Abl_StrongFirst": _strip_task_maps(strong_res),
        },
        "fixed_stream_budget_tiers": budget_tiers,
        "primary_holm_tests": {
            "H1_P2_CrossRepo_vs_P0": h1_res,
            "H2_P3_Online_vs_P2_Init": h2_res,
        },
        "secondary_contrasts": {
            "P2_WithinRepo_vs_P0": paired_inference(h1_within_diffs),
            "P1_Heuristic_vs_P0": paired_inference(h1_heur_diffs),
            "P2_CrossRepo_vs_R0": paired_inference(h1_r0_diffs),
            "P3_Online_vs_MismatchedHistory": paired_inference(h2_vs_mis_diffs),
        },
    }


# ---------------------------------------------------------------------------
# SVG Renderers (Task x Arm Heatmap + Pareto Frontier)
# ---------------------------------------------------------------------------

def render_task_arm_heatmap_svg(out_path: Path, diag: Mapping[str, Any]) -> None:
    rows = diag.get("task_arm_matrix") or []
    if not rows:
        return
    arm_order = [
        "A_STOP_keep_att0",
        "A0_cheap_stack_T0",
        "A0_cheap_stack",
        "A1_cheap_nostack",
        "A2_cheap_lexical",
        "A2_cheap_lexical_nostack",
        "A2_lexical_true_nostack",
        "A3_cheap_struct",
        "A3v2_cheap_struct_stack",
        "A3v2_cheap_struct_nostack",
        "A3v3_scope_complete_stack",
        "A3v3_scope_complete_nostack",
        "A3v3_scope_stack",
        "A3v3_scope_true_nostack",
        "A4_strong_stack",
        "A5_strong_struct",
        "A6_oracle_ctx_diag",
        "V0_accept",
        "V1_verify_more",
    ]
    present_arms = [a for a in arm_order if any(r["cells"].get(a) is not None for r in rows)]
    col_w = 64
    row_h = 18
    left_m = 210
    top_m = 95
    w = left_m + len(present_arms) * col_w + 30
    h = top_m + len(rows) * row_h + 40

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:Inter,DejaVu Sans,Arial,sans-serif;fill:#1f2937;}.t{font-size:15px;font-weight:700;}.lbl{font-size:10px;}.hdr{font-size:9px;font-weight:600;}.val{font-size:9px;font-weight:600;}</style>',
        '<text x="16" y="26" class="t">Step 2 Shared-Snapshot Task x Intervention Complementary Heatmap</text>',
        f'<text x="16" y="44" class="lbl" fill="#6b7280">Sorted by repo &amp; att0_stage | Cell = mean hidden resolve rate across k samples | G1={diag["gates"]["G1_routing_headroom"]["status"]}</text>',
    ]
    for ci, arm in enumerate(present_arms):
        short = arm.replace("_cheap_", "_c_").replace("_strong_", "_s_").replace("_keep_att0", "").replace("_diag", "")
        cx = left_m + ci * col_w + col_w / 2
        svg.append(f'<text x="{cx:.1f}" y="{top_m - 12}" text-anchor="middle" class="hdr">{short[:12]}</text>')

    for ri, r in enumerate(rows):
        y = top_m + ri * row_h
        lbl = f"{r['task_id'].split('__', 1)[-1]} [{r['att0_stage'][:6]}]"
        svg.append(f'<text x="{left_m - 8}" y="{y + 13}" text-anchor="end" class="lbl">{lbl[:30]}</text>')
        for ci, arm in enumerate(present_arms):
            val = r["cells"].get(arm)
            x = left_m + ci * col_w + 2
            if val is None:
                svg.append(f'<rect x="{x}" y="{y + 1}" width="{col_w - 4}" height="{row_h - 3}" rx="2" fill="#f3f4f6"/>')
            else:
                if val <= 0.0:
                    fill, tf = "#fee2e2", "#991b1b"
                elif val < 0.5:
                    fill, tf = "#fef3c7", "#92400e"
                elif val < 1.0:
                    fill, tf = "#bbf7d0", "#166534"
                else:
                    fill, tf = "#15803d", "#ffffff"
                svg.append(f'<rect x="{x}" y="{y + 1}" width="{col_w - 4}" height="{row_h - 3}" rx="2" fill="{fill}" stroke="#d1d5db"/>')
                svg.append(f'<text x="{x + (col_w - 4) / 2:.1f}" y="{y + 12}" text-anchor="middle" class="val" style="fill:{tf}">{val:.2f}</text>')

    svg.append("</svg>")
    out_path.write_text("\n".join(svg) + "\n", encoding="utf-8")


def render_pareto_svg(out_path: Path, replay: Mapping[str, Any]) -> None:
    pols = replay.get("policies_per_task_regime") or {}
    pts = [
        (name, float(d.get("mean_e2e_usd") or 0.0) * 1000.0, float(d.get("e2e_resolve_rate") or 0.0) * 100.0)
        for name, d in pols.items()
    ]
    if not pts:
        return
    w, h = 760, 420
    x0, y0, pw, ph = 80, 56, 630, 300
    max_x = max(p[1] for p in pts) * 1.15 + 0.1
    min_y = max(0.0, min(p[2] for p in pts) - 8.0)
    max_y = min(100.0, max(p[2] for p in pts) + 8.0)
    if max_y - min_y < 10.0:
        max_y = min(100.0, min_y + 15.0)

    colors = {
        "R0_Anchor": "#6b7280",
        "P0_BestFixed": "#374151",
        "P1_VerifierHeuristic": "#2563eb",
        "P2_VAR_Frozen_WithinRepo": "#059669",
        "P2_VAR_Frozen_CrossRepo": "#10b981",
        "P3_VAR_Online": "#7c3aed",
        "Abl_MismatchedHistory": "#d97706",
        "Abl_RandomMatched": "#9ca3af",
        "Abl_StrongFirst": "#dc2626",
    }
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<style>text{font-family:Inter,DejaVu Sans,Arial,sans-serif;fill:#1f2937;}.t{font-size:15px;font-weight:700;}.lbl{font-size:10px;}.ax{font-size:11px;font-weight:600;}</style>',
        f'<text x="20" y="28" class="t">Step 3 Counterfactual Replay Pareto Frontier ({replay["mode"]}, n={replay["n_tasks"]})</text>',
        f'<rect x="{x0}" y="{y0}" width="{pw}" height="{ph}" fill="#f9fafb" stroke="#d1d5db"/>',
        f'<text x="{x0 + pw / 2:.1f}" y="{h - 14}" text-anchor="middle" class="ax">Mean End-to-End Cost per Task (milli-USD, lower is better)</text>',
        f'<text x="22" y="{y0 + ph / 2:.1f}" text-anchor="middle" transform="rotate(-90 22 {y0 + ph / 2:.1f})" class="ax">E2E Hidden Resolve Rate (%)</text>',
    ]
    for name, mx, my in pts:
        cx = x0 + (mx / max_x) * pw
        cy = y0 + ph - ((my - min_y) / (max_y - min_y)) * ph
        col = colors.get(name, "#1f2937")
        svg.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{col}" stroke="#ffffff" stroke-width="1.5"/>')
        svg.append(f'<text x="{cx + 8:.1f}" y="{cy + 4:.1f}" class="lbl">{name} ({my:.1f}%, ${mx:.2f}m)</text>')
    svg.append("</svg>")
    out_path.write_text("\n".join(svg) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Markdown Report Builders
# ---------------------------------------------------------------------------

def build_step2_markdown(diag: Mapping[str, Any]) -> str:
    g = diag["gates"]
    md = [
        "# Stage 3 Step 2 Counterfactual Diagnostic Report",
        "",
        f"> **Active Shared Snapshots**: `n = {diag['n_active_snapshots']}` (`D1 att0_failed = {diag['n_d1_failed']}`, `D2 internal_pass = {diag['n_d2_internal_pass']}`)  ",
        f"> **Best Fixed Arms**: D1 = `{diag['best_fixed_d1']}`, D2 = `{diag['best_fixed_d2']}`",
        "",
        "## 1. Pre-Registered Investment Decision Gates (G1–G4)",
        "",
        "| Gate | Status | Key Quantitative Evidence |",
        "| :--- | :--- | :--- |",
        f"| **G1 (Routing Headroom)** | `{g['G1_routing_headroom']['status']}` | Denoised E2E oracle = `{g['G1_routing_headroom']['denoised_e2e_oracle_pp']:+.2f} pp`, 95% CI `{g['G1_routing_headroom']['denoised_e2e_ci95_pp']}`, Cross-fit learnable = `{g['G1_routing_headroom']['learnable_crossfit_pp']}` pp (A0 noise floor = `{diag['a0_same_action_noise_floor_pp']:.2f} pp`) |",
        f"| **G2 (Verifier Priority)** | `{g['G2_verifier_selection_priority']['status']}` | D1 `STOP` FN rate = `{g['G2_verifier_selection_priority']['d1_stop_fn_rate']*100:.1f}%`, D2 `V0` FP rate = `{g['G2_verifier_selection_priority']['d2_v0_fp_rate']*100:.1f}%`, max `oracle@k - sel@1` = `{g['G2_verifier_selection_priority']['max_oracle_minus_selected_pp']:.2f} pp` |",
        f"| **G3 (Structural Index)** | `{g['G3_structural_index']['status']}` | `struct - lexical` = `{g['G3_structural_index']['struct_vs_lexical_pp']}` pp; `oracle_ctx - struct` = `{g['G3_structural_index']['oracle_ctx_minus_struct_pp']}` pp |",
        f"| **G4 (Model Escalation)** | `{g['G4_model_escalation']['status']}` | `strong - cheap` = `{g['G4_model_escalation']['strong_vs_cheap_pp']}` pp; `strong_struct - cheap_struct` = `{g['G4_model_escalation']['strong_struct_vs_cheap_struct_pp']}` pp |",
        "",
        "## 2. Per-Arm Counterfactual Performance (D1 & D2)",
        "",
        "| DP::Arm | Tasks | Trials | Task Mean Rate | `oracle@k` | `selected@1` | Gap (`o-s`) | Vis Pass | Vis FP Rate | Mean E2E USD | `$/fix` | Wall P50/P95 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, a in sorted(diag["arms"].items()):
        upf = f"${a['usd_per_fix']:.5f}" if a["usd_per_fix"] is not None else "n/a"
        md.append(
            f"| `{k}` | {a['n_tasks']} | {a['trials']} | **`{a['task_mean_resolve_rate']*100:.1f}%`** | "
            f"`{a['oracle_pass_at_k']*100:.1f}%` | `{a['selected_pass_at_1']*100:.1f}%` | `{a['oracle_minus_selected_pp']:+.1f}pp` | "
            f"`{a['visible_pass_rate']*100:.1f}%` | `{a['visible_false_pass_rate']*100:.1f}%` | "
            f"`${a['mean_e2e_usd']:.5f}` | `{upf}` | `{a['wall_p50_s']:.1f}s/{a['wall_p95_s']:.1f}s` |"
        )

    md.extend(
        [
            "",
            "## 2b. D1 Breakdown by `att0_stage` (Did Retrying Rescue or Destroy Already-Correct Patches?)",
            "",
            "| `att0_stage` | Tasks | `A_STOP` | `A0_stack` | `A1_nostack` | `A2_lexical` | `A3_struct` | `A4_strong` | `A5_str+str` | `A6_oracle` |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for st, d in sorted((diag.get("d1_by_stage") or {}).items()):
        ar = d["arm_rates"]
        def _fmt(k: str) -> str:
            return f"`{ar[k]*100:.1f}%`" if k in ar else "-"
        md.append(
            f"| `{st}` | {d['n_tasks']} | {_fmt('A_STOP_keep_att0')} | {_fmt('A0_cheap_stack')} | "
            f"{_fmt('A1_cheap_nostack')} | {_fmt('A2_cheap_lexical')} | {_fmt('A3_cheap_struct')} | "
            f"{_fmt('A4_strong_stack')} | {_fmt('A5_strong_struct')} | {_fmt('A6_oracle_ctx_diag')} |"
        )

    md.extend(
        [
            "",
            "## 2c. Paired Rescues & Regressions vs `A_STOP_keep_att0` & Exact Verifier Rates (Astra Audit)",
            "",
        ]
    )
    vr = diag.get("verifier_rates_astra") or {}
    if vr:
        md.append(
            f"> **Frozen `att0` Verifier Confusion**: `TP={vr['TP']}`, `FP={vr['FP']}`, `FN={vr['FN']}`, `TN={vr['TN']}` | "
            f"**FDP** (FP among vis-pass) = `{vr['FDP_false_discovery_among_vis_pass']*100:.1f}%`, "
            f"**FOR** (FN among vis-fail) = `{vr['FOR_false_omission_among_vis_fail']*100:.1f}%` | "
            f"Conventional **FPR** = `{vr['FPR_conventional']*100:.1f}%`, **FNR** = `{vr['FNR_conventional']*100:.1f}%`."
        )
        md.append("")
    md.extend(
        [
            "| D1 Arm | Tasks | Expected Rescues (`0->1`) | Expected Regressions (`1->0`) | Net Gain (Tasks / pp) |",
            "| :--- | :---: | :---: | :---: | :---: |",
        ]
    )
    for act, d in sorted((diag.get("rescues_and_regressions_vs_stop") or {}).items()):
        md.append(
            f"| `{act}` | {d['n_tasks']} | `+{d['expected_rescues']:.2f}` | `-{d['expected_regressions']:.2f}` | **`{d['net_tasks']:+.2f}` (`{d['net_pp']:+.2f} pp`)** |"
        )

    dg = diag.get("dev_graduation_checks") or {}
    if dg:
        md.extend(
            [
                "",
                "## 2d. Astra Locked Dev Graduation Gate (`>= +5.0 pp` vs EACH of Matched Default & Lexical + LORO)",
                "",
                "| Candidate Setting | Δ vs Def | Δ vs Lex | Min LORO (Def/Lex) | Mean Slice Tok | Paired SD (Def/Lex) | Confirm D1 `n` (80%@5pp) | Graduates? |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        for lbl, d in sorted(dg.items()):
            tok_s = f"{d['mean_slice_est_tokens']:.0f}" if d.get("mean_slice_est_tokens") is not None else "n/a"
            md.append(
                f"| `{lbl}` (`{d['candidate']}`) | **`{d['delta_vs_default_pp']:+.2f} pp`** | **`{d['delta_vs_lexical_pp']:+.2f} pp`** | "
                f"`{d['min_loro_vs_default_pp']:+.2f} / {d['min_loro_vs_lexical_pp']:+.2f}` | `{tok_s}` | "
                f"`{d['sd_vs_default']:.3f} / {d['sd_vs_lexical']:.3f}` | `{d['confirm_d1_n_needed_default']} / {d['confirm_d1_n_needed_lexical']}` | "
                f"{'**PASS**' if d['graduates_5pp_rule'] else 'FAIL'} |"
            )

    md.extend(
        [
            "",
            "## 3. Stratified D2 Verification (`regression_degenerate` × `orig_repro_valid`)",
            "",
            "| Stratum | Tasks | `V0_accept` | `V1_verify_more` | Δ (pp) | `V1` Caught FP Trials |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for st, d in sorted(diag["d2_stratified"].items()):
        md.append(
            f"| `{st}` | {d['n_tasks']} | `{d['v0_rate']*100:.1f}%` | `{d['v1_rate']*100:.1f}%` | "
            f"`{d['delta_pp']:+.1f}` | {d['v1_caught_fp']}/{d['v1_trials']} |"
        )

    md.extend(
        [
            "",
            "## 4. Key Causal Contrasts (Paired Cluster Sign-Flip + BCa 95% CI + TOST)",
            "",
            "| Contrast | Arm A vs Arm B | `m` | Mean Δ | Two-Sided `p` | BCa 95% CI | Formal Classification |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        ]
    )
    for label, c in diag["contrasts"].items():
        md.append(
            f"| `{label}` | `{c['arm_a']}` vs `{c['arm_b']}` | {c['m']} | **`{c['mean_diff']*100:+.2f} pp`** | "
            f"`{c['p_two_sided']:.4f}` | `[{c['ci95'][0]*100:+.1f}, {c['ci95'][1]*100:+.1f}]` | {c['verdict']} |"
        )
    oa = diag.get("option_a_conjunction") or {}
    if oa:
        cd = oa["vs_default"]
        cl = oa["vs_lexical"]
        md.extend(
            [
                "",
                "## 5. Pre-Registered Option A Intersection-Union Conjunction Test (`A3v3_scope_complete_stack`)",
                "",
                f"> **Intersection-Union Conjunction Verdict**: `{oa['verdict']}`  ",
                f"> **Joint IUT `p_one_sided` = `{oa['iut_p_one_sided']:.4f}`** (exact FWER $\\alpha=0.05$ with zero multiplicity penalty) | Joint `p_two_sided` = `{oa['iut_p_two_sided']:.4f}`",
                "",
                "| Conjunction Component | `m` (D1) | Mean Δ | One-Sided `p` | Two-Sided `p` | BCa 95% CI | Sample-0 Δ (`p_1s`) |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
            ]
        )
        s0d = oa.get("sample0_vs_default")
        s0l = oa.get("sample0_vs_lexical")
        s0d_s = f"`{s0d['mean_diff']*100:+.2f} pp` (`{s0d['p_one_sided_gt0']:.4f}`)" if s0d else "n/a"
        s0l_s = f"`{s0l['mean_diff']*100:+.2f} pp` (`{s0l['p_one_sided_gt0']:.4f}`)" if s0l else "n/a"
        md.append(
            f"| **C1: `A3v3_scope_complete_stack` vs `A0_cheap_stack`** | {cd['m']} | **`{cd['mean_diff']*100:+.2f} pp`** | "
            f"`{cd['p_one_sided_gt0']:.4f}` | `{cd['p_two_sided']:.4f}` | `[{cd['ci95'][0]*100:+.1f}, {cd['ci95'][1]*100:+.1f}]` | {s0d_s} |"
        )
        md.append(
            f"| **C2: `A3v3_scope_complete_stack` vs `A2_cheap_lexical`** | {cl['m']} | **`{cl['mean_diff']*100:+.2f} pp`** | "
            f"`{cl['p_one_sided_gt0']:.4f}` | `{cl['p_two_sided']:.4f}` | `[{cl['ci95'][0]*100:+.1f}, {cl['ci95'][1]*100:+.1f}]` | {s0l_s} |"
        )
    md.extend(["", "![Step 2 Task x Intervention Heatmap](step2_task_arm_heatmap.svg)", ""])
    return "\n".join(md)


def build_step3_markdown(replay: Mapping[str, Any]) -> str:
    cal = replay["calibrator_dev_diagnostics"]
    md = [
        f"# Stage 3 Policy Counterfactual Replay Report (`{replay['mode']}`, `n = {replay['n_tasks']}`)",
        "",
        f"> **Best Fixed on Dev**: `{replay['best_fixed_on_dev']}`  ",
        f"> **Online Proxy Calibration on Dev**: Pearson `r = {cal['pearson_r']:.3f}`, ECE = `{cal['ece']:.3f}`, `proxy_decoupled = {cal['proxy_decoupled']}`, `online_value_frozen = {cal['online_value_frozen']}`",
        "",
        "## 1. Per-Task Regime Policy Comparison",
        "",
        "| Policy | E2E Resolve Rate | Mean E2E USD | `$/fix` | Action Mix / Notes |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ]
    for pname, d in replay["policies_per_task_regime"].items():
        upf = f"${d['usd_per_fix']:.5f}" if d.get("usd_per_fix") is not None else "n/a"
        note = (
            f"streams={d['n_streams']}, SD={d['stream_sd']*100:.1f}pp, frozen={d.get('online_value_frozen')}"
            if "n_streams" in d
            else str(d.get("action_counts", {}))[:90]
        )
        md.append(
            f"| **{pname}** | **`{d['e2e_resolve_rate']*100:.2f}%`** | `${d['mean_e2e_usd']:.5f}` | `{upf}` | `{note}` |"
        )

    md.extend(
        [
            "",
            "## 2. Pre-Registered Primary Comparisons (Holm-Bonferroni Corrected)",
            "",
            "| Primary Hypothesis | `m` | Mean Δ | Raw `p` | **Holm `p`** | BCa 95% CI | Formal Classification |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
    )
    for k, c in replay["primary_holm_tests"].items():
        md.append(
            f"| **{k}** | {c['m']} | **`{c['mean_diff']*100:+.2f} pp`** | `{c['p_two_sided']:.4f}` | "
            f"**`{c['p_holm']:.4f}`** | `[{c['ci95'][0]*100:+.1f}, {c['ci95'][1]*100:+.1f}]` | {c['verdict']} |"
        )

    md.extend(
        [
            "",
            "## 3. Fixed Stream Total Budget Tiers (Cross-Task Resource Allocation Value)",
            "",
            "| Budget Tier | Stream Cap (USD) | `R0_Anchor` | `P0_BestFixed` | `P1_Heuristic` | `P2_VAR_CrossRepo` | `Abl_StrongFirst` |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for tk, td in replay["fixed_stream_budget_tiers"].items():
        ps = td["policies"]
        md.append(
            f"| `{tk}` | `${td['stream_budget_usd']:.4f}` | "
            f"`{ps['R0_Anchor']['e2e_resolve_rate']*100:.1f}%` | "
            f"`{ps['P0_BestFixed']['e2e_resolve_rate']*100:.1f}%` | "
            f"`{ps['P1_VerifierHeuristic']['e2e_resolve_rate']*100:.1f}%` | "
            f"**`{ps['P2_VAR_Frozen_CrossRepo']['e2e_resolve_rate']*100:.1f}%`** | "
            f"`{ps['Abl_StrongFirst']['e2e_resolve_rate']*100:.1f}%` |"
        )
    md.extend(["", "![Step 3 Pareto Frontier](step3_pareto_frontier.svg)", ""])
    return "\n".join(md)


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 Step 2 Diagnostic & Step 3 Policy Replay Engine")
    parser.add_argument("--branch-table", type=str, required=True, help="Dev branch_table.jsonl path")
    parser.add_argument("--snapshots", type=str, required=True, help="Dev att0 snapshots.jsonl path")
    parser.add_argument("--confirm-branch-table", type=str, default="", help="Optional sealed Confirm branch_table.jsonl")
    parser.add_argument("--confirm-snapshots", type=str, default="", help="Optional sealed Confirm snapshots.jsonl")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for reports & SVGs")
    parser.add_argument("--cost-lambda", type=float, default=15.0)
    parser.add_argument("--uncertainty-kappa", type=float, default=0.5)
    parser.add_argument("--n-streams", type=int, default=8)
    parser.add_argument("--sample-idx-mode", choices=("mean", "sample0"), default="mean")
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    dev_rows = load_jsonl(Path(args.branch_table))
    dev_snaps = load_jsonl(Path(args.snapshots))
    if not dev_rows or not dev_snaps:
        raise RuntimeError(f"Empty inputs: branch_rows={len(dev_rows)}, snapshots={len(dev_snaps)}")

    diag = analyze_step2_diagnostics(dev_rows, dev_snaps)
    (out_dir / "step2_diagnostic_summary.json").write_text(json.dumps(diag, indent=2) + "\n", encoding="utf-8")
    render_task_arm_heatmap_svg(out_dir / "step2_task_arm_heatmap.svg", diag)
    (out_dir / "step2_diagnostic_report.md").write_text(build_step2_markdown(diag), encoding="utf-8")

    confirm_rows = load_jsonl(Path(args.confirm_branch_table)) if args.confirm_branch_table else None
    confirm_snaps = load_jsonl(Path(args.confirm_snapshots)) if args.confirm_snapshots else None
    if confirm_rows and confirm_snaps:
        cdiag = analyze_step2_diagnostics(confirm_rows, confirm_snaps)
        (out_dir / "confirm_diagnostic_summary.json").write_text(json.dumps(cdiag, indent=2) + "\n", encoding="utf-8")
        render_task_arm_heatmap_svg(out_dir / "confirm_task_arm_heatmap.svg", cdiag)
        (out_dir / "confirm_diagnostic_report.md").write_text(build_step2_markdown(cdiag), encoding="utf-8")

    replay = run_step3_policy_replay(
        dev_branch_rows=dev_rows,
        dev_snapshots=dev_snaps,
        eval_branch_rows=confirm_rows,
        eval_snapshots=confirm_snaps,
        cost_lambda=args.cost_lambda,
        uncertainty_kappa=args.uncertainty_kappa,
        n_streams=args.n_streams,
        sample_idx_mode=args.sample_idx_mode,
    )
    (out_dir / "step3_policy_replay_summary.json").write_text(json.dumps(replay, indent=2) + "\n", encoding="utf-8")
    render_pareto_svg(out_dir / "step3_pareto_frontier.svg", replay)
    (out_dir / "step3_policy_replay_report.md").write_text(build_step3_markdown(replay), encoding="utf-8")

    print(f"[REPLAY OK] generated Step 2 & Step 3 reports in {out_dir}")
    print(f"  G1={diag['gates']['G1_routing_headroom']['status']} | G2={diag['gates']['G2_verifier_selection_priority']['status']}")
    print(f"  G3={diag['gates']['G3_structural_index']['status']} | G4={diag['gates']['G4_model_escalation']['status']}")


if __name__ == "__main__":
    main()
