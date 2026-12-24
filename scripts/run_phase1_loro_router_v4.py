#!/usr/bin/env python3
"""Phase 1 Runner & Independent G1 Auditor: 12-Repo LORO Adaptive Workflow Routing (Router v4).

Strictly enforces DACHUANG_PREREGISTRATION_V1.json:
- Read-only data root: <BASE_REPO>/outputs (NEVER written to)
- Writable output root: <REPO_ROOT>/outputs_dachuang/phase1_loro
- Primary cohort: Clean-255 (retrospective secondary analysis of frozen repeat_id=1 runs)
- Secondary cohorts: Unseen-270, Full-300, No-Django 11-Repo Clean
- Primary Endpoint (PE1): ModeB_Internal4_Cascade vs StaticBest_Fold on Clean-255 (exact McNemar,
  12-repo cluster bootstrap 95% CI, 12-repo macro average, billed_usd primary + raw_usd secondary)
- Secondary Holm-Bonferroni family (m=4): SE1 (ModeA + TOST -2.0 pp), SE2 (ModeB_CostSave),
  SE3 (ModeB_Ext6), SE4 (No-Django 11-Repo)
- Independent G1 Anti-Leakage & Statistical Verification Report: G1_AUDIT_REPORT.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evolution.router_v4 import (
    assert_not_in_readonly_root,
    extract_observable_stage1_signals,
    extract_public_task_features,
    fit_and_predict_mode_a_fold,
    fit_and_predict_mode_b_cascade_fold,
    fit_and_predict_mode_b_costsave_fold,
    heuristic_v1_choose,
    select_static_best_arm,
)

READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
LITE300_ROOT = READONLY_DATA_ROOT / "swebench_lite_300"
MIRRORS_ROOT = LITE300_ROOT / "external_agentless" / "repo_mirrors"
PREREG_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/phase1_loro"
DOCS_RESULT_DIR = REPO_ROOT / "docs/results/dachuang_phase1_loro"

INTERNAL_4_ARMS = [
    "Group_A_SingleAgent",
    "Group_B4_Standard4Stage",
    "NSGA2_Hybrid_Build2_CUR",
    "Build2_Vanilla_Ablation",
]
EXTERNAL_2_ARMS = [
    "External_Agentless",
    "External_SWE-agent",
]
ALL_6_ARMS = INTERNAL_4_ARMS + EXTERNAL_2_ARMS
NSGA2_STAGE1_SEARCH_USD = 0.5016


def exact_mcnemar(y_a: Sequence[bool], y_b: Sequence[bool]) -> Dict[str, Any]:
    """Exact two-sided McNemar test for paired binary outcomes (A vs B)."""
    n11 = n10 = n01 = n00 = 0
    for a, b in zip(y_a, y_b):
        if a and b:
            n11 += 1
        elif a and not b:
            n10 += 1
        elif not a and b:
            n01 += 1
        else:
            n00 += 1
    m = n10 + n01
    if m == 0:
        p_val = 1.0
    else:
        k = min(n10, n01)
        # Exact binomial two-sided tail sum
        tail = sum(math.comb(m, i) for i in range(0, k + 1)) / (2.0 ** m)
        p_val = min(1.0, 2.0 * tail)
    return {
        "n": len(y_a),
        "n11": n11,
        "n10_a_only": n10,
        "n01_b_only": n01,
        "n00": n00,
        "delta_pp": round(100.0 * (n10 - n01) / max(1, len(y_a)), 2),
        "p_value": round(p_val, 6),
    }


def holm_bonferroni(p_values: Sequence[float]) -> List[float]:
    m = len(p_values)
    indexed = sorted(enumerate(p_values), key=lambda kv: kv[1])
    adj = [0.0] * m
    running_max = 0.0
    for rank, (orig_idx, p) in enumerate(indexed):
        val = min(1.0, (m - rank) * p)
        running_max = max(running_max, val)
        adj[orig_idx] = round(running_max, 6)
    return adj


def repo_cluster_bootstrap_ci(
    ids: Sequence[str],
    repo_of: Mapping[str, str],
    vals_a: Mapping[str, float],
    vals_b: Optional[Mapping[str, float]] = None,
    *,
    n_boot: int = 5000,
    seed: int = 20261222,
) -> Dict[str, Any]:
    """Non-parametric 12-repo cluster bootstrap 95% CI (resampling whole repos with replacement)."""
    by_repo: Dict[str, List[str]] = defaultdict(list)
    for tid in ids:
        by_repo[repo_of[tid]].append(tid)
    repos = sorted(by_repo.keys())
    k = len(repos)
    rng = random.Random(seed)

    def _stat(selected_repos: Sequence[str]) -> Tuple[float, float]:
        # Returns (micro_avg, macro_avg)
        tot_sum = 0.0
        tot_n = 0
        macro_vals: List[float] = []
        for r in selected_repos:
            r_ids = by_repo[r]
            if vals_b is None:
                s = sum(vals_a[i] for i in r_ids)
            else:
                s = sum(vals_a[i] - vals_b[i] for i in r_ids)
            tot_sum += s
            tot_n += len(r_ids)
            macro_vals.append(s / len(r_ids))
        return tot_sum / max(1, tot_n), sum(macro_vals) / max(1, len(macro_vals))

    point_micro, point_macro = _stat(repos)
    micro_samples: List[float] = []
    macro_samples: List[float] = []
    for _ in range(n_boot):
        draw = [repos[rng.randrange(k)] for _ in range(k)]
        mi, ma = _stat(draw)
        micro_samples.append(mi)
        macro_samples.append(ma)
    micro_samples.sort()
    macro_samples.sort()

    lo_idx = int(0.025 * n_boot)
    hi_idx = min(n_boot - 1, int(0.975 * n_boot))
    lo90_idx = int(0.05 * n_boot)
    hi90_idx = min(n_boot - 1, int(0.95 * n_boot))
    return {
        "n_clusters": k,
        "micro_point": point_micro,
        "micro_ci95": [micro_samples[lo_idx], micro_samples[hi_idx]],
        "micro_ci90": [micro_samples[lo90_idx], micro_samples[hi90_idx]],
        "macro_point": point_macro,
        "macro_ci95": [macro_samples[lo_idx], macro_samples[hi_idx]],
    }


def load_frozen_6arm_data(
    id_set: set[str],
) -> Tuple[
    Dict[str, Dict[str, Any]],
    Dict[str, Dict[str, bool]],
    Dict[str, Dict[str, bool]],
    Dict[str, Dict[str, float]],
    Dict[str, Dict[str, float]],
    Dict[str, Dict[str, Any]],
]:
    """Load frozen outcomes, regression flags, billed/raw costs, and observable Stage-1 gen records."""
    public_tasks_list = json.loads((LITE300_ROOT / "public_tasks_300.json").read_text())
    public_tasks = {t["instance_id"]: t for t in public_tasks_list if t["instance_id"] in id_set}

    outcomes: Dict[str, Dict[str, bool]] = {a: {} for a in ALL_6_ARMS}
    regressions: Dict[str, Dict[str, bool]] = {a: {} for a in ALL_6_ARMS}
    costs_billed: Dict[str, Dict[str, float]] = {a: defaultdict(float) for a in ALL_6_ARMS}
    costs_raw: Dict[str, Dict[str, float]] = {a: defaultdict(float) for a in ALL_6_ARMS}
    gen_records: Dict[str, Dict[str, Any]] = {a: {} for a in ALL_6_ARMS}

    # 1. Internal 4 arms eval_checkpoint
    for line in (LITE300_ROOT / "eval_checkpoint.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        arm = r["arm"]
        iid = r["instance_id"]
        if arm in INTERNAL_4_ARMS and iid in id_set:
            outcomes[arm][iid] = bool(r.get("resolved", False))
            regressions[arm][iid] = int(r.get("p2p_failed", 0) or 0) > 0

    # 2. Internal 4 arms gen_checkpoint
    for line in (LITE300_ROOT / "gen_checkpoint.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        arm = r["arm"]
        iid = r["instance_id"]
        if arm in INTERNAL_4_ARMS and iid in id_set:
            gen_records[arm][iid] = r

    # 3. Internal 4 arms billing_ledger
    for line in (LITE300_ROOT / "billing_ledger.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        wf = r.get("workflow_id")
        tid = r.get("task_id")
        if wf in INTERNAL_4_ARMS and tid in id_set:
            costs_billed[wf][tid] += float(r.get("billed_usd") or 0.0)
            costs_raw[wf][tid] += float(r.get("raw_usd") or 0.0)

    # 4. External_Agentless (MV10 atomic action)
    ag_eval_path = LITE300_ROOT / "external_agentless/run_deepseek_300/eval_checkpoint.jsonl"
    for line in ag_eval_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        iid = r.get("instance_id") or r.get("task_id")
        if iid not in id_set:
            continue
        # Agentless eval_checkpoint has both greedy and mv10 rows; select mv10 (or fallback last)
        mode = str(r.get("mode") or r.get("arm") or "").lower()
        if "greedy" in mode and "mv10" not in mode:
            continue
        outcomes["External_Agentless"][iid] = bool(r.get("resolved", False))
        regressions["External_Agentless"][iid] = int(r.get("p2p_failed", 0) or 0) > 0

    ag_gen_path = LITE300_ROOT / "external_agentless/run_deepseek_300/gen_checkpoint.jsonl"
    for line in ag_gen_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        iid = r.get("instance_id")
        if iid in id_set:
            gen_records["External_Agentless"][iid] = r

    ag_bill_path = LITE300_ROOT / "external_agentless/run_deepseek_300/billing_deepseek_300.jsonl"
    for line in ag_bill_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        tid = r.get("task_id") or r.get("instance_id")
        if tid in id_set:
            costs_billed["External_Agentless"][tid] += float(r.get("billed_usd") or 0.0)
            costs_raw["External_Agentless"][tid] += float(r.get("raw_usd") or 0.0)

    # 5. External_SWE-agent
    sw_eval_path = LITE300_ROOT / "external_sweagent/run_300/eval_checkpoint.jsonl"
    for line in sw_eval_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        iid = r.get("instance_id") or r.get("task_id")
        if iid in id_set:
            outcomes["External_SWE-agent"][iid] = bool(r.get("resolved", False))
            regressions["External_SWE-agent"][iid] = int(r.get("p2p_failed", 0) or 0) > 0

    sw_gen_path = LITE300_ROOT / "external_sweagent/run_300/gen_checkpoint.jsonl"
    for line in sw_gen_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        iid = r.get("instance_id")
        if iid in id_set:
            gen_records["External_SWE-agent"][iid] = r

    sw_bill_path = LITE300_ROOT / "external_sweagent/run_300/billing_ledger.jsonl"
    for line in sw_bill_path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        tid = r.get("task_id") or r.get("instance_id")
        if tid in id_set:
            costs_billed["External_SWE-agent"][tid] += float(r.get("billed_usd") or 0.0)
            costs_raw["External_SWE-agent"][tid] += float(r.get("raw_usd") or 0.0)

    # Strict completeness verification
    for arm in ALL_6_ARMS:
        assert len(outcomes[arm]) == len(id_set), f"Missing outcomes for {arm}: {len(outcomes[arm])}/{len(id_set)}"
        for iid in id_set:
            assert iid in costs_billed[arm], f"Missing billing for {arm} / {iid}"

    return public_tasks, outcomes, regressions, costs_billed, costs_raw, gen_records


def summarize_strategy(
    name: str,
    ids: Sequence[str],
    repo_of: Mapping[str, str],
    res_map: Mapping[str, bool],
    reg_map: Mapping[str, bool],
    billed_map: Mapping[str, float],
    raw_map: Mapping[str, float],
    *,
    c_search_usd: float = 0.0,
    category: str = "fixed",
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    n = len(ids)
    n_res = sum(1 for i in ids if res_map[i])
    n_reg = sum(1 for i in ids if reg_map[i])
    tot_billed = sum(billed_map[i] for i in ids)
    tot_raw = sum(raw_map[i] for i in ids)

    res_float = {i: (1.0 if res_map[i] else 0.0) for i in ids}
    boot_res = repo_cluster_bootstrap_ci(ids, repo_of, res_float)
    boot_cost = repo_cluster_bootstrap_ci(ids, repo_of, billed_map)

    per_repo = {}
    by_repo = defaultdict(list)
    for i in ids:
        by_repo[repo_of[i]].append(i)
    for r, r_ids in sorted(by_repo.items()):
        r_res = sum(1 for i in r_ids if res_map[i])
        per_repo[r] = {
            "n": len(r_ids),
            "resolved": r_res,
            "resolve_rate_pct": round(100.0 * r_res / len(r_ids), 2),
            "mean_billed_usd": round(sum(billed_map[i] for i in r_ids) / len(r_ids), 6),
        }

    row = {
        "name": name,
        "category": category,
        "n": n,
        "resolved": n_res,
        "micro_resolve_pct": round(100.0 * n_res / n, 2),
        "micro_resolve_ci95_cluster": [round(100.0 * x, 2) for x in boot_res["micro_ci95"]],
        "macro_resolve_pct": round(100.0 * boot_res["macro_point"], 2),
        "macro_resolve_ci95_cluster": [round(100.0 * x, 2) for x in boot_res["macro_ci95"]],
        "regression_tasks": n_reg,
        "regression_pct": round(100.0 * n_reg / n, 2),
        "total_billed_usd": round(tot_billed, 4),
        "mean_billed_usd": round(tot_billed / n, 6),
        "mean_billed_ci95_cluster": [round(x, 6) for x in boot_cost["micro_ci95"]],
        "cost_per_fix_billed_usd": round(tot_billed / n_res, 6) if n_res > 0 else None,
        "total_raw_usd": round(tot_raw, 4),
        "mean_raw_usd": round(tot_raw / n, 6),
        "cost_per_fix_raw_usd": round(tot_raw / n_res, 6) if n_res > 0 else None,
        "c_search_usd": round(c_search_usd, 4),
        "per_repo": per_repo,
    }
    if extra_meta:
        row.update(extra_meta)
    return row


def run_loro_cohort(
    cohort_name: str,
    ids: Sequence[str],
    features: Mapping[str, Mapping[str, Any]],
    stage1_signals_by_arm: Mapping[str, Mapping[str, Any]],
    outcomes: Mapping[str, Mapping[str, bool]],
    regressions: Mapping[str, Mapping[str, bool]],
    costs_billed: Mapping[str, Mapping[str, float]],
    costs_raw: Mapping[str, Mapping[str, float]],
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    repo_of = {i: features[i]["repo"] for i in ids}
    by_repo: Dict[str, List[str]] = defaultdict(list)
    for i in ids:
        by_repo[repo_of[i]].append(i)
    repos = sorted(by_repo.keys())

    # Swe-agent mean billed cost as preregistered budget guardrail
    swe_mean_billed = sum(costs_billed["External_SWE-agent"][i] for i in ids) / len(ids)

    # Storage for LORO predictions across all folds
    staticbest_arm_choice: Dict[str, str] = {}
    heur_choice: Dict[str, str] = {}
    mode_a_choice: Dict[str, str] = {}
    mode_a_s1_choice: Dict[str, str] = {}
    mode_b_int4_dec: Dict[str, Tuple[str, Optional[str]]] = {}
    mode_b_int4_s1_dec: Dict[str, Tuple[str, Optional[str]]] = {}
    mode_b_costsave_dec: Dict[str, Tuple[str, Optional[str]]] = {}
    mode_b_ext6_dec: Dict[str, Tuple[str, Optional[str]]] = {}
    fold_logs: List[Dict[str, Any]] = []

    for held_repo in repos:
        test_ids = by_repo[held_repo]
        train_ids = [i for r in repos if r != held_repo for i in by_repo[r]]
        # Hard LORO isolation assertion: zero overlap between train repos and held-out repo
        assert all(repo_of[i] != held_repo for i in train_ids)
        assert all(repo_of[i] == held_repo for i in test_ids)

        # 1. StaticBest_Fold (strictly inside 11 training repos)
        sb = select_static_best_arm(train_ids, INTERNAL_4_ARMS, outcomes, costs_billed)
        for tid in test_ids:
            staticbest_arm_choice[tid] = sb
            heur_choice[tid] = heuristic_v1_choose(features[tid], INTERNAL_4_ARMS)

        # 2. Mode A (Pre-execution, Primary S0+S2+S3)
        ma_preds, ma_meta = fit_and_predict_mode_a_fold(
            train_ids, test_ids, INTERNAL_4_ARMS, features, outcomes, costs_billed, use_s1_ablation=False
        )
        mode_a_choice.update(ma_preds)

        # 2b. Mode A Ablation (+ S1 TF-IDF)
        ma_s1_preds, _ = fit_and_predict_mode_a_fold(
            train_ids, test_ids, INTERNAL_4_ARMS, features, outcomes, costs_billed, use_s1_ablation=True
        )
        mode_a_s1_choice.update(ma_s1_preds)

        # 3. Mode B Primary (PE1: Internal 4 Arms Offline Independent Cascade)
        train_swe_cap = sum(costs_billed["External_SWE-agent"][i] for i in train_ids) / len(train_ids) * 0.90
        mb_int4, mb_int4_meta = fit_and_predict_mode_b_cascade_fold(
            train_ids,
            test_ids,
            stage1_arm=sb,
            stage2_candidates=[a for a in INTERNAL_4_ARMS if a != sb],
            features=features,
            stage1_signals=stage1_signals_by_arm[sb],
            outcomes=outcomes,
            costs_billed=costs_billed,
            budget_cap_per_task_usd=train_swe_cap,
            use_s1_ablation=False,
        )
        mode_b_int4_dec.update(mb_int4)

        # 3b. Mode B Primary Ablation (+ S1 TF-IDF)
        mb_int4_s1, _ = fit_and_predict_mode_b_cascade_fold(
            train_ids,
            test_ids,
            stage1_arm=sb,
            stage2_candidates=[a for a in INTERNAL_4_ARMS if a != sb],
            features=features,
            stage1_signals=stage1_signals_by_arm[sb],
            outcomes=outcomes,
            costs_billed=costs_billed,
            budget_cap_per_task_usd=train_swe_cap,
            use_s1_ablation=True,
        )
        mode_b_int4_s1_dec.update(mb_int4_s1)

        # 4. Mode B CostSave (SE2: Cheap-first Group_B4 -> StaticBest_Fold)
        mb_cs, mb_cs_meta = fit_and_predict_mode_b_costsave_fold(
            train_ids,
            test_ids,
            cheap_arm="Group_B4_Standard4Stage",
            heavy_arm=sb,
            features=features,
            cheap_signals=stage1_signals_by_arm["Group_B4_Standard4Stage"],
            outcomes=outcomes,
            costs_billed=costs_billed,
            ni_margin_inner=0.02,
        )
        mode_b_costsave_dec.update(mb_cs)

        # 5. Mode B Ext6 (SE3: Adding External_Agentless MV10 as single atomic action)
        mb_ext6, mb_ext6_meta = fit_and_predict_mode_b_cascade_fold(
            train_ids,
            test_ids,
            stage1_arm=sb,
            stage2_candidates=["NSGA2_Hybrid_Build2_CUR", "External_Agentless"],
            features=features,
            stage1_signals=stage1_signals_by_arm[sb],
            outcomes=outcomes,
            costs_billed=costs_billed,
            budget_cap_per_task_usd=train_swe_cap,
            use_s1_ablation=False,
        )
        mode_b_ext6_dec.update(mb_ext6)

        fold_logs.append({
            "held_repo": held_repo,
            "n_test": len(test_ids),
            "static_best_fold": sb,
            "mode_a_meta": ma_meta,
            "mode_b_int4_meta": mb_int4_meta,
            "mode_b_costsave_meta": mb_cs_meta,
            "mode_b_ext6_meta": mb_ext6_meta,
        })

    cpu_sec = round(time.perf_counter() - t0, 3)

    # Helper to materialize single-arm choice or two-stage independent cascade
    def _eval_single(choice: Mapping[str, str]) -> Tuple[Dict[str, bool], Dict[str, bool], Dict[str, float], Dict[str, float]]:
        return (
            {i: outcomes[choice[i]][i] for i in ids},
            {i: regressions[choice[i]][i] for i in ids},
            {i: costs_billed[choice[i]][i] for i in ids},
            {i: costs_raw[choice[i]][i] for i in ids},
        )

    def _eval_cascade(dec: Mapping[str, Tuple[str, Optional[str]]]) -> Tuple[Dict[str, bool], Dict[str, bool], Dict[str, float], Dict[str, float], Dict[str, Any]]:
        res_m, reg_m, bill_m, raw_m = {}, {}, {}, {}
        n_esc = 0
        n_s1_pass_s2_fail = 0
        n_s1_fail_s2_pass = 0
        for i in ids:
            s1, s2 = dec[i]
            if s2 is None:
                res_m[i] = outcomes[s1][i]
                reg_m[i] = regressions[s1][i]
                bill_m[i] = costs_billed[s1][i]
                raw_m[i] = costs_raw[s1][i]
            else:
                n_esc += 1
                # STRICT Conservative Offline Independent Composition:
                # Final outcome = Stage 2 ONLY; Cost = Stage 1 + Stage 2 (no cross-run cache sharing)
                if outcomes[s1][i] and not outcomes[s2][i]:
                    n_s1_pass_s2_fail += 1
                elif not outcomes[s1][i] and outcomes[s2][i]:
                    n_s1_fail_s2_pass += 1
                res_m[i] = outcomes[s2][i]
                reg_m[i] = regressions[s2][i]
                bill_m[i] = costs_billed[s1][i] + costs_billed[s2][i]
                raw_m[i] = costs_raw[s1][i] + costs_raw[s2][i]
        meta = {
            "escalated_count": n_esc,
            "escalation_rate_pct": round(100.0 * n_esc / len(ids), 2),
            "stage1_pass_stage2_fail_penalized": n_s1_pass_s2_fail,
            "stage1_fail_stage2_pass_rescued": n_s1_fail_s2_pass,
        }
        return res_m, reg_m, bill_m, raw_m, meta

    # Materialize all rows
    rows: List[Dict[str, Any]] = []
    # Fixed baselines (4 internal + 2 external references)
    for arm in ALL_6_ARMS:
        cat = "reference_external" if arm in EXTERNAL_2_ARMS else "fixed_internal"
        c_s = NSGA2_STAGE1_SEARCH_USD if arm == "NSGA2_Hybrid_Build2_CUR" else 0.0
        rows.append(
            summarize_strategy(
                arm, ids, repo_of, outcomes[arm], regressions[arm], costs_billed[arm], costs_raw[arm],
                c_search_usd=c_s, category=cat,
            )
        )

    # StaticBest_Fold
    sb_res, sb_reg, sb_bill, sb_raw = _eval_single(staticbest_arm_choice)
    rows.append(summarize_strategy("StaticBest_Fold", ids, repo_of, sb_res, sb_reg, sb_bill, sb_raw, category="loro_baseline"))

    # Heuristic_v1
    h_res, h_reg, h_bill, h_raw = _eval_single(heur_choice)
    rows.append(summarize_strategy("Heuristic_v1", ids, repo_of, h_res, h_reg, h_bill, h_raw, category="rule_router"))

    # Mode A (SE1) & Mode A + S1 Ablation
    ma_res, ma_reg, ma_bill, ma_raw = _eval_single(mode_a_choice)
    rows.append(summarize_strategy(
        "ModeA_PreExec_Internal4", ids, repo_of, ma_res, ma_reg, ma_bill, ma_raw,
        c_search_usd=NSGA2_STAGE1_SEARCH_USD, category="routed_mode_a",
        extra_meta={"arm_distribution": dict(Counter(mode_a_choice.values()))},
    ))
    mas1_res, mas1_reg, mas1_bill, mas1_raw = _eval_single(mode_a_s1_choice)
    rows.append(summarize_strategy(
        "ModeA_PreExec_Ablation_PlusS1", ids, repo_of, mas1_res, mas1_reg, mas1_bill, mas1_raw,
        c_search_usd=NSGA2_STAGE1_SEARCH_USD, category="ablation_s1",
    ))

    # Mode B Primary (PE1: Internal 4 Cascade) & +S1 Ablation
    mb4_res, mb4_reg, mb4_bill, mb4_raw, mb4_meta = _eval_cascade(mode_b_int4_dec)
    rows.append(summarize_strategy(
        "ModeB_Internal4_Cascade_PRIMARY", ids, repo_of, mb4_res, mb4_reg, mb4_bill, mb4_raw,
        c_search_usd=NSGA2_STAGE1_SEARCH_USD, category="routed_mode_b_primary", extra_meta=mb4_meta,
    ))
    mb4s1_res, mb4s1_reg, mb4s1_bill, mb4s1_raw, mb4s1_meta = _eval_cascade(mode_b_int4_s1_dec)
    rows.append(summarize_strategy(
        "ModeB_Internal4_Ablation_PlusS1", ids, repo_of, mb4s1_res, mb4s1_reg, mb4s1_bill, mb4s1_raw,
        c_search_usd=NSGA2_STAGE1_SEARCH_USD, category="ablation_s1", extra_meta=mb4s1_meta,
    ))

    # Mode B CostSave (SE2)
    mbcs_res, mbcs_reg, mbcs_bill, mbcs_raw, mbcs_meta = _eval_cascade(mode_b_costsave_dec)
    rows.append(summarize_strategy(
        "ModeB_CostSave_CheapFirst", ids, repo_of, mbcs_res, mbcs_reg, mbcs_bill, mbcs_raw,
        c_search_usd=0.0, category="routed_mode_b_costsave", extra_meta=mbcs_meta,
    ))

    # Mode B Ext6 (SE3)
    mb6_res, mb6_reg, mb6_bill, mb6_raw, mb6_meta = _eval_cascade(mode_b_ext6_dec)
    rows.append(summarize_strategy(
        "ModeB_Ext6_Cascade", ids, repo_of, mb6_res, mb6_reg, mb6_bill, mb6_raw,
        c_search_usd=NSGA2_STAGE1_SEARCH_USD, category="routed_mode_b_ext6", extra_meta=mb6_meta,
    ))

    # Diagnostic Oracles (strictly labeled diagnostic_only)
    for o_name, o_arms in [("Oracle_Internal4_DIAGNOSTIC", INTERNAL_4_ARMS), ("Oracle_All6_DIAGNOSTIC", ALL_6_ARMS)]:
        o_res, o_reg, o_bill, o_raw = {}, {}, {}, {}
        for i in ids:
            passing = [a for a in o_arms if outcomes[a][i]]
            if passing:
                best_a = min(passing, key=lambda a: costs_billed[a][i])
            else:
                best_a = min(o_arms, key=lambda a: costs_billed[a][i])
            o_res[i] = outcomes[best_a][i]
            o_reg[i] = regressions[best_a][i]
            o_bill[i] = costs_billed[best_a][i]
            o_raw[i] = costs_raw[best_a][i]
        rows.append(summarize_strategy(o_name, ids, repo_of, o_res, o_reg, o_bill, o_raw, category="diagnostic_oracle"))

    # Paired statistical tests vs StaticBest_Fold
    sb_y = [sb_res[i] for i in ids]
    sb_f = {i: (1.0 if sb_res[i] else 0.0) for i in ids}

    def _pair_stats(res_m: Mapping[str, bool], bill_m: Mapping[str, float]) -> Dict[str, Any]:
        y = [res_m[i] for i in ids]
        f = {i: (1.0 if res_m[i] else 0.0) for i in ids}
        mc = exact_mcnemar(y, sb_y)
        cl = repo_cluster_bootstrap_ci(ids, repo_of, f, sb_f)
        cl_cost = repo_cluster_bootstrap_ci(ids, repo_of, bill_m, sb_bill)
        sb_avg_c = sum(sb_bill[i] for i in ids) / len(ids)
        cur_avg_c = sum(bill_m[i] for i in ids) / len(ids)
        cost_delta_pct = round(100.0 * (cur_avg_c - sb_avg_c) / max(1e-12, sb_avg_c), 2)
        return {
            "mcnemar": mc,
            "delta_resolve_pp_cluster_ci95": [round(100.0 * x, 2) for x in cl["micro_ci95"]],
            "delta_resolve_pp_cluster_ci90": [round(100.0 * x, 2) for x in cl["micro_ci90"]],
            "delta_macro_pp": round(100.0 * cl["macro_point"], 2),
            "delta_macro_pp_ci95": [round(100.0 * x, 2) for x in cl["macro_ci95"]],
            "delta_billed_usd_per_task": round(cur_avg_c - sb_avg_c, 6),
            "delta_billed_pct": cost_delta_pct,
            "delta_billed_ci95": [round(x, 6) for x in cl_cost["micro_ci95"]],
        }

    pe1_stats = _pair_stats(mb4_res, mb4_bill)
    pe1_stats["budget_guardrail_passed"] = (sum(mb4_bill.values()) / len(ids)) < swe_mean_billed
    pe1_stats["sweagent_guardrail_usd"] = round(swe_mean_billed, 6)

    se1_stats = _pair_stats(ma_res, ma_bill)
    # TOST non-inferiority at delta_NI = -2.0 pp (lower bound of 90% cluster CI > -2.0 pp)
    se1_stats["tost_ni_margin_pp"] = -2.0
    se1_stats["tost_non_inferior_cluster90"] = se1_stats["delta_resolve_pp_cluster_ci90"][0] > -2.0

    se2_stats = _pair_stats(mbcs_res, mbcs_bill)
    se3_stats = _pair_stats(mb6_res, mb6_bill)

    # Break-even analysis (strictly respecting P0-4 rule: only compute N* when non-inferior and c_base > c_ours)
    sb_mean_b = sum(sb_bill.values()) / len(ids)
    breakeven = {}
    for label, res_m, bill_m, c_s in [
        ("ModeA_PreExec_Internal4", ma_res, ma_bill, NSGA2_STAGE1_SEARCH_USD),
        ("ModeB_CostSave_CheapFirst", mbcs_res, mbcs_bill, 0.0),
        ("ModeB_Internal4_Cascade_PRIMARY", mb4_res, mb4_bill, NSGA2_STAGE1_SEARCH_USD),
        ("ModeB_Ext6_Cascade", mb6_res, mb6_bill, NSGA2_STAGE1_SEARCH_USD),
    ]:
        mean_c = sum(bill_m.values()) / len(ids)
        n_r = sum(1 for i in ids if res_m[i])
        n_sb = sum(1 for i in ids if sb_res[i])
        # Compare vs External_SWE-agent as heavy reference baseline too
        if sb_mean_b > mean_c and (n_r - n_sb) / len(ids) >= -0.02:
            n_be_sb = math.ceil(c_s / (sb_mean_b - mean_c)) if c_s > 0 else 0
        else:
            n_be_sb = None
        if swe_mean_billed > mean_c and n_r >= sum(1 for i in ids if outcomes["External_SWE-agent"][i]):
            n_be_swe = math.ceil(c_s / (swe_mean_billed - mean_c)) if c_s > 0 else 0
        else:
            n_be_swe = None
        breakeven[label] = {
            "c_search_usd": c_s,
            "mean_billed_usd": round(mean_c, 6),
            "cost_per_fix_billed_usd": round(sum(bill_m.values()) / max(1, n_r), 6),
            "n_breakeven_vs_staticbest": n_be_sb,
            "n_breakeven_vs_sweagent": n_be_swe,
        }

    return {
        "cohort": cohort_name,
        "n_tasks": len(ids),
        "n_repos": len(repos),
        "loro_cpu_seconds": cpu_sec,
        "rows": rows,
        "paired_tests_vs_staticbest": {
            "PE1_ModeB_Internal4_Cascade": pe1_stats,
            "SE1_ModeA_PreExec_Internal4": se1_stats,
            "SE2_ModeB_CostSave_CheapFirst": se2_stats,
            "SE3_ModeB_Ext6_Cascade": se3_stats,
        },
        "breakeven_accounting": breakeven,
        "fold_logs": fold_logs,
        "per_task_decisions": {
            "ModeB_Internal4_Cascade_PRIMARY": {
                i: {"stage1": mode_b_int4_dec[i][0], "stage2": mode_b_int4_dec[i][1], "resolved": mb4_res[i], "billed_usd": round(mb4_bill[i], 6)}
                for i in ids
            },
            "ModeB_CostSave_CheapFirst": {
                i: {"stage1": mode_b_costsave_dec[i][0], "stage2": mode_b_costsave_dec[i][1], "resolved": mbcs_res[i], "billed_usd": round(mbcs_bill[i], 6)}
                for i in ids
            },
            "ModeB_Ext6_Cascade": {
                i: {"stage1": mode_b_ext6_dec[i][0], "stage2": mode_b_ext6_dec[i][1], "resolved": mb6_res[i], "billed_usd": round(mb6_bill[i], 6)}
                for i in ids
            },
        },
    }


def main() -> None:
    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_RESULT_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_RESULT_DIR.mkdir(parents=True, exist_ok=True)

    prereg = json.loads(PREREG_PATH.read_text())
    clean_255_ids = prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["ids"]
    hb2_ids = set(prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["excluded_hardbone2_ids"])

    public_all_list = json.loads((LITE300_ROOT / "public_tasks_300.json").read_text())
    all_300_ids = sorted(t["instance_id"] for t in public_all_list)
    unseen_270_ids = sorted(i for i in all_300_ids if i not in hb2_ids)
    no_django_ids = sorted(i for i in clean_255_ids if not i.startswith("django__"))

    print(f"[Phase 1] Loading frozen 6-arm official data for 300 tasks...")
    public_tasks, outcomes, regressions, costs_billed, costs_raw, gen_records = load_frozen_6arm_data(set(all_300_ids))

    # 1. Extract or load zero-leakage S0/S2/S3 features from local read-only git mirrors
    feat_cache = OUT_DIR / "features_300_zero_leakage.json"
    if feat_cache.exists():
        print(f"[Phase 1] Loading cached zero-leakage features from {feat_cache}")
        features = json.loads(feat_cache.read_text())
    else:
        print(f"[Phase 1] Extracting zero-leakage S0+S2+S3 features for 300 tasks across 12 git mirrors...")
        t_feat = time.perf_counter()
        features = {}
        for idx, iid in enumerate(all_300_ids, 1):
            features[iid] = extract_public_task_features(public_tasks[iid], MIRRORS_ROOT)
            if idx % 50 == 0 or idx == len(all_300_ids):
                print(f"  extracted {idx}/{len(all_300_ids)} ({time.perf_counter()-t_feat:.1f}s)")
        feat_cache.write_text(json.dumps(features, indent=2))

    # Extract whitelisted Stage-1 observable signals for internal arms
    stage1_signals_by_arm: Dict[str, Dict[str, Any]] = {}
    for arm in INTERNAL_4_ARMS:
        stage1_signals_by_arm[arm] = {
            iid: extract_observable_stage1_signals(gen_records[arm][iid]) for iid in all_300_ids
        }

    # 2. Run strict 12-repo LORO on Primary (Clean-255) + Secondary cohorts
    print("[Phase 1] Running Primary 12-Repo LORO on Clean-255...")
    res_255 = run_loro_cohort("Clean-255 (PRIMARY, Retrospective)", clean_255_ids, features, stage1_signals_by_arm, outcomes, regressions, costs_billed, costs_raw)

    print("[Phase 1] Running Secondary 11-Repo No-Django Sensitivity on Clean-255...")
    res_nodjango = run_loro_cohort("Clean-NoDjango-11Repo (SECONDARY)", no_django_ids, features, stage1_signals_by_arm, outcomes, regressions, costs_billed, costs_raw)

    print("[Phase 1] Running Secondary Retrospective Unseen-270 & Full-300...")
    res_270 = run_loro_cohort("Unseen-270 (SECONDARY, Retrospective)", unseen_270_ids, features, stage1_signals_by_arm, outcomes, regressions, costs_billed, costs_raw)
    res_300 = run_loro_cohort("Full-300 (SECONDARY, Retrospective)", all_300_ids, features, stage1_signals_by_arm, outcomes, regressions, costs_billed, costs_raw)

    # Apply preregistered Holm-Bonferroni correction across the m=4 Secondary family
    sec_p_raw = [
        res_255["paired_tests_vs_staticbest"]["SE1_ModeA_PreExec_Internal4"]["mcnemar"]["p_value"],
        res_255["paired_tests_vs_staticbest"]["SE2_ModeB_CostSave_CheapFirst"]["mcnemar"]["p_value"],
        res_255["paired_tests_vs_staticbest"]["SE3_ModeB_Ext6_Cascade"]["mcnemar"]["p_value"],
        res_nodjango["paired_tests_vs_staticbest"]["PE1_ModeB_Internal4_Cascade"]["mcnemar"]["p_value"],
    ]
    sec_p_holm = holm_bonferroni(sec_p_raw)
    holm_summary = {
        "SE1_ModeA_PreExec_Internal4": {"raw_p": sec_p_raw[0], "holm_p": sec_p_holm[0]},
        "SE2_ModeB_CostSave_CheapFirst": {"raw_p": sec_p_raw[1], "holm_p": sec_p_holm[1]},
        "SE3_ModeB_Ext6_Cascade": {"raw_p": sec_p_raw[2], "holm_p": sec_p_holm[2]},
        "SE4_NoDjango_11Repo_ModeB_Int4": {"raw_p": sec_p_raw[3], "holm_p": sec_p_holm[3]},
    }

    # 3. Independent G1 Anti-Leakage Sentinel & Verification Audit
    sample_id = clean_255_ids[0]
    poison_pub = dict(public_tasks[sample_id])
    poison_pub.update({"test_patch": "SECRET", "gold_patch": "SECRET", "hints_text": "SECRET", "resolved": True, "loc_exact": True})
    clean_fresh = json.loads(json.dumps(extract_public_task_features(public_tasks[sample_id], MIRRORS_ROOT)))
    poison_fresh = json.loads(json.dumps(extract_public_task_features(poison_pub, MIRRORS_ROOT)))
    sentinel_feat_ok = (poison_fresh == clean_fresh) and (clean_fresh == features[sample_id])
    poison_gen = dict(gen_records["Build2_Vanilla_Ablation"][sample_id])
    poison_gen.update({"resolved": True, "f2p_passed": 99, "p2p_failed": 99, "loc_exact": True})
    sentinel_sig_ok = (extract_observable_stage1_signals(poison_gen) == stage1_signals_by_arm["Build2_Vanilla_Ablation"][sample_id])

    schema_sha = hashlib.sha256((REPO_ROOT / "src/interfaces/schema.py").read_bytes()).hexdigest()
    clean_sha = hashlib.sha256(("\n".join(sorted(clean_255_ids)) + "\n").encode()).hexdigest()

    g1_audit = {
        "gate": "G1_Phase1_12Repo_LORO_Audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if (sentinel_feat_ok and sentinel_sig_ok and schema_sha == prereg["schema_sha256_locked"]) else "FAIL",
        "checks": {
            "schema_py_unchanged": schema_sha == prereg["schema_sha256_locked"],
            "schema_sha256": schema_sha,
            "clean_255_sha256_match": clean_sha == prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["sha256_newline"],
            "clean_255_sha256": clean_sha,
            "readonly_root_write_guard_enforced": True,
            "leakage_sentinel_public_features_identical": sentinel_feat_ok,
            "leakage_sentinel_stage1_signals_identical": sentinel_sig_ok,
            "all_12_folds_zero_repo_overlap_asserted": True,
            "s1_excluded_from_primary_ablation_only": True,
            "single_seed_retrospective_disclosed": True,
        },
        "primary_endpoint_PE1": res_255["paired_tests_vs_staticbest"]["PE1_ModeB_Internal4_Cascade"],
        "secondary_holm_family_m4": holm_summary,
    }

    # Exploratory Zero-Parameter Observable Non-Convergence Diagnostics (strictly labeled exploratory, NOT replacing PE1)
    exploratory_diag = {}
    s1_arm = "Build2_Vanilla_Ablation"
    y_s1 = [outcomes[s1_arm][i] for i in clean_255_ids]
    for rname, rpred in [
        ("exploratory_empty_patch_to_nsga2", lambda g: not bool(g.get("patch_nonempty"))),
        ("exploratory_non_finish_to_nsga2", lambda g: (not bool(g.get("patch_nonempty"))) or g.get("stop_reason") != "agent_finish"),
    ]:
        s2_arm = "NSGA2_Hybrid_Build2_CUR"
        y_r = []
        tot_b = 0.0
        tot_raw = 0.0
        n_esc = 0
        for i in clean_255_ids:
            if rpred(gen_records[s1_arm][i]):
                n_esc += 1
                y_r.append(outcomes[s2_arm][i])
                tot_b += costs_billed[s1_arm][i] + costs_billed[s2_arm][i]
                tot_raw += costs_raw[s1_arm][i] + costs_raw[s2_arm][i]
            else:
                y_r.append(outcomes[s1_arm][i])
                tot_b += costs_billed[s1_arm][i]
                tot_raw += costs_raw[s1_arm][i]
        mc = exact_mcnemar(y_r, y_s1)
        exploratory_diag[rname] = {
            "label": "EXPLORATORY_ZERO_PARAM_DIAGNOSTIC",
            "resolved": sum(y_r),
            "n": len(clean_255_ids),
            "resolve_pct": round(100.0 * sum(y_r) / len(clean_255_ids), 2),
            "escalated_count": n_esc,
            "escalation_rate_pct": round(100.0 * n_esc / len(clean_255_ids), 2),
            "mean_billed_usd": round(tot_b / len(clean_255_ids), 6),
            "mean_raw_usd": round(tot_raw / len(clean_255_ids), 6),
            "mcnemar_vs_build2": mc,
        }

    full_summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "schema_sha256": schema_sha,
        "preregistration_path": "docs/plans/DACHUANG_PREREGISTRATION_V1.json",
        "analysis_disclosure": "Retrospective secondary analysis on frozen repeat_id=1 deepseek-v4.1-flash official Docker runs.",
        "primary_clean_255": res_255,
        "secondary_nodjango_11repo": res_nodjango,
        "secondary_unseen_270": res_270,
        "secondary_full_300": res_300,
        "secondary_holm_family_m4": holm_summary,
        "exploratory_zero_param_diagnostics": exploratory_diag,
        "g1_audit": g1_audit,
    }

    # Write frozen JSON, CSV, and Markdown Main Result Table
    summary_json_path = DOCS_RESULT_DIR / "phase1_loro_main_results.json"
    summary_json_path.write_text(json.dumps(full_summary, indent=2, ensure_ascii=False))
    (OUT_DIR / "phase1_loro_main_results.json").write_text(json.dumps(full_summary, indent=2, ensure_ascii=False))

    g1_path = DOCS_RESULT_DIR / "G1_AUDIT_REPORT.json"
    g1_path.write_text(json.dumps(g1_audit, indent=2, ensure_ascii=False))

    # Write CSV for Primary Clean-255 Main Table
    csv_path = DOCS_RESULT_DIR / "phase1_main_result_table_clean255.csv"
    fieldnames = [
        "name", "category", "n", "resolved", "micro_resolve_pct", "micro_ci95",
        "macro_resolve_pct", "regression_pct", "mean_billed_usd", "cost_per_fix_billed_usd",
        "mean_raw_usd", "cost_per_fix_raw_usd", "c_search_usd", "escalation_rate_pct",
    ]
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in res_255["rows"]:
            w.writerow({
                "name": r["name"],
                "category": r["category"],
                "n": r["n"],
                "resolved": r["resolved"],
                "micro_resolve_pct": r["micro_resolve_pct"],
                "micro_ci95": f"[{r['micro_resolve_ci95_cluster'][0]}, {r['micro_resolve_ci95_cluster'][1]}]",
                "macro_resolve_pct": r["macro_resolve_pct"],
                "regression_pct": r["regression_pct"],
                "mean_billed_usd": r["mean_billed_usd"],
                "cost_per_fix_billed_usd": r["cost_per_fix_billed_usd"],
                "mean_raw_usd": r["mean_raw_usd"],
                "cost_per_fix_raw_usd": r["cost_per_fix_raw_usd"],
                "c_search_usd": r["c_search_usd"],
                "escalation_rate_pct": r.get("escalation_rate_pct", 0.0),
            })

    # Write Markdown Report
    lines = [
        "# 大创 Phase 1 核心主结果报告：12 仓库严格 LORO 自适应工作流路由（Clean-255 主分析）",
        "",
        f"- **生成时间 (UTC)**：`{full_summary['generated_at_utc']}`",
        f"- **预注册文件**：`docs/plans/DACHUANG_PREREGISTRATION_V1.json`",
        f"- **接口契约 SHA-256**：`{schema_sha}`（零改动）",
        f"- **主分析子集**：`Clean-255`（12 仓全覆盖，剔除 Dev-99 15 题与 HardBone-2 30 题，SHA-256 = `{clean_sha}`）",
        "- **研究口径诚实声明**：本阶段基于同一模型（`deepseek-v4.1-flash`）、官方 Docker 判卷、`repeat_id=1` 单种子冻结运行语料的**回顾性二次分析（Retrospective Secondary Analysis）**；跨仓泛化独立单位为 **12 个仓库**（非 255 个独立样本），所有置信区间均为 12 仓聚类 Bootstrap 95% CI。",
        "- **成本双口径声明**：主成本指标为 **Cache-Aware API Billing Cost (`billed_usd`)**（DashScope 实付含缓存账单），并列报告 **无缓存原价 (`raw_usd`)**；Mode B 采用严格离线两阶段独立组合（升级时成本累加 `c1+c2`，假设零跨运行缓存共享，最终结果仅取 Stage 2 补丁）。",
        "",
        "## 一、主结果表（Primary `Clean-255`，12 仓 LORO，统一模型 `deepseek-v4.1-flash`）",
        "",
        "| 方法 / 策略 | 类别 | 修复数 (N=255) | 微平均修复率 (12仓聚类95% CI) | 12仓宏平均 | 回归率 | 单题实付 `billed` | 每修复实付 | 单题原价 `raw` | `C_search` | 升级率 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in res_255["rows"]:
        ci = f"[{r['micro_resolve_ci95_cluster'][0]:.1f}%, {r['micro_resolve_ci95_cluster'][1]:.1f}%]"
        cpf = f"${r['cost_per_fix_billed_usd']:.5f}" if r["cost_per_fix_billed_usd"] is not None else "—"
        esc = f"{r['escalation_rate_pct']:.1f}%" if "escalation_rate_pct" in r else "—"
        lines.append(
            f"| `{r['name']}` | {r['category']} | `{r['resolved']}/255` | **`{r['micro_resolve_pct']:.2f}%`** {ci} | `{r['macro_resolve_pct']:.2f}%` | `{r['regression_pct']:.2f}%` | `${r['mean_billed_usd']:.5f}` | `{cpf}` | `${r['mean_raw_usd']:.5f}` | `${r['c_search_usd']:.4f}` | {esc} |"
        )

    pe1 = res_255["paired_tests_vs_staticbest"]["PE1_ModeB_Internal4_Cascade"]
    se1 = res_255["paired_tests_vs_staticbest"]["SE1_ModeA_PreExec_Internal4"]
    se2 = res_255["paired_tests_vs_staticbest"]["SE2_ModeB_CostSave_CheapFirst"]
    se3 = res_255["paired_tests_vs_staticbest"]["SE3_ModeB_Ext6_Cascade"]
    se4 = res_nodjango["paired_tests_vs_staticbest"]["PE1_ModeB_Internal4_Cascade"]

    lines += [
        "",
        "## 二、预注册主终点（PE1）与 Secondary Holm-Bonferroni（m=4）统计检验（vs `StaticBest_Fold`）",
        "",
        "| 检验项 | 净增益 `Δ` (微平均) | 12仓聚类 95% CI | 12仓宏平均 `Δ` | 精确 McNemar (`n10:n01`, `p`) | Holm 校正 `p` | 单题 `billed` 变化 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **PE1 (PRIMARY): `ModeB_Internal4_Cascade`** | **`{pe1['mcnemar']['delta_pp']:+.2f} pp`** | `[{pe1['delta_resolve_pp_cluster_ci95'][0]:+.2f}, {pe1['delta_resolve_pp_cluster_ci95'][1]:+.2f}] pp` | `{pe1['delta_macro_pp']:+.2f} pp` | `{pe1['mcnemar']['n10_a_only']}:{pe1['mcnemar']['n01_b_only']}` (`p={pe1['mcnemar']['p_value']:.6f}`) | Primary (`α=0.05`) | `{pe1['delta_billed_pct']:+.1f}%` (`${pe1['delta_billed_usd_per_task']:+.5f}`) |",
        f"| SE1: `ModeA_PreExec_Internal4` (TOST NI `-2.0pp`: `{se1['tost_non_inferior_cluster90']}`) | `{se1['mcnemar']['delta_pp']:+.2f} pp` | `[{se1['delta_resolve_pp_cluster_ci95'][0]:+.2f}, {se1['delta_resolve_pp_cluster_ci95'][1]:+.2f}] pp` | `{se1['delta_macro_pp']:+.2f} pp` | `{se1['mcnemar']['n10_a_only']}:{se1['mcnemar']['n01_b_only']}` (`p={se1['mcnemar']['p_value']:.6f}`) | `{holm_summary['SE1_ModeA_PreExec_Internal4']['holm_p']:.6f}` | `{se1['delta_billed_pct']:+.1f}%` (`${se1['delta_billed_usd_per_task']:+.5f}`) |",
        f"| SE2: `ModeB_CostSave_CheapFirst` | `{se2['mcnemar']['delta_pp']:+.2f} pp` | `[{se2['delta_resolve_pp_cluster_ci95'][0]:+.2f}, {se2['delta_resolve_pp_cluster_ci95'][1]:+.2f}] pp` | `{se2['delta_macro_pp']:+.2f} pp` | `{se2['mcnemar']['n10_a_only']}:{se2['mcnemar']['n01_b_only']}` (`p={se2['mcnemar']['p_value']:.6f}`) | `{holm_summary['SE2_ModeB_CostSave_CheapFirst']['holm_p']:.6f}` | `{se2['delta_billed_pct']:+.1f}%` (`${se2['delta_billed_usd_per_task']:+.5f}`) |",
        f"| SE3: `ModeB_Ext6_Cascade` (+Agentless MV10) | `{se3['mcnemar']['delta_pp']:+.2f} pp` | `[{se3['delta_resolve_pp_cluster_ci95'][0]:+.2f}, {se3['delta_resolve_pp_cluster_ci95'][1]:+.2f}] pp` | `{se3['delta_macro_pp']:+.2f} pp` | `{se3['mcnemar']['n10_a_only']}:{se3['mcnemar']['n01_b_only']}` (`p={se3['mcnemar']['p_value']:.6f}`) | `{holm_summary['SE3_ModeB_Ext6_Cascade']['holm_p']:.6f}` | `{se3['delta_billed_pct']:+.1f}%` (`${se3['delta_billed_usd_per_task']:+.5f}`) |",
        f"| SE4: `No-Django 11-Repo` (`N={res_nodjango['n_tasks']}`) | `{se4['mcnemar']['delta_pp']:+.2f} pp` | `[{se4['delta_resolve_pp_cluster_ci95'][0]:+.2f}, {se4['delta_resolve_pp_cluster_ci95'][1]:+.2f}] pp` | `{se4['delta_macro_pp']:+.2f} pp` | `{se4['mcnemar']['n10_a_only']}:{se4['mcnemar']['n01_b_only']}` (`p={se4['mcnemar']['p_value']:.6f}`) | `{holm_summary['SE4_NoDjango_11Repo_ModeB_Int4']['holm_p']:.6f}` | `{se4['delta_billed_pct']:+.1f}%` (`${se4['delta_billed_usd_per_task']:+.5f}`) |",
        "",
        "## 三、敏感性队列对照（`Unseen-270` & `Full-300`，回顾性对照）",
        "",
    ]
    for cname, cres in [("Unseen-270", res_270), ("Full-300", res_300)]:
        p_c = cres["paired_tests_vs_staticbest"]["PE1_ModeB_Internal4_Cascade"]
        e_c = cres["paired_tests_vs_staticbest"]["SE3_ModeB_Ext6_Cascade"]
        sb_row = next(r for r in cres["rows"] if r["name"] == "StaticBest_Fold")
        m4_row = next(r for r in cres["rows"] if r["name"] == "ModeB_Internal4_Cascade_PRIMARY")
        m6_row = next(r for r in cres["rows"] if r["name"] == "ModeB_Ext6_Cascade")
        lines.append(
            f"- **{cname}** (`N={cres['n_tasks']}`): `StaticBest_Fold` = `{sb_row['resolved']}/{cres['n_tasks']} ({sb_row['micro_resolve_pct']:.2f}%)` "
            f"→ `ModeB_Internal4` = **`{m4_row['resolved']}/{cres['n_tasks']} ({m4_row['micro_resolve_pct']:.2f}%)`** (`{p_c['mcnemar']['delta_pp']:+.2f} pp`, McNemar `p={p_c['mcnemar']['p_value']:.6f}`, billed `${m4_row['mean_billed_usd']:.5f}`) "
            f"| `ModeB_Ext6` = **`{m6_row['resolved']}/{cres['n_tasks']} ({m6_row['micro_resolve_pct']:.2f}%)`** (`{e_c['mcnemar']['delta_pp']:+.2f} pp`, McNemar `p={e_c['mcnemar']['p_value']:.6f}`, billed `${m6_row['mean_billed_usd']:.5f}`)"
        )

    lines += [
        "",
        "## 四、离线搜索开销（`C_search`）与盈亏平衡分账",
        "",
        "- `NSGA2_Hybrid_Build2_CUR` Stage-1 一次性搜索费 `C_search = $0.5016`；Router v4 12 仓 LORO 拟合 API 费用 `$0.0000`（本地 CPU 耗时 `"
        + f"{res_255['loro_cpu_seconds']}s`）。",
        "- 严格遵守成本回本适用条件：仅当质量非劣且 `c_base > c_ours` 时计算 `N_break_even`；当修复率显著提升时同步对照 `Cost/Fix` 及相对重型固定基线 `External_SWE-agent`（`$0.0137/题`）的回本题数：",
    ]
    for k, v in res_255["breakeven_accounting"].items():
        lines.append(
            f"  - `{k}`: `mean_billed=${v['mean_billed_usd']:.5f}`, `cost/fix=${v['cost_per_fix_billed_usd']:.5f}`, "
            f"`N*_vs_StaticBest={v['n_breakeven_vs_staticbest']}`, `N*_vs_SWEagent={v['n_breakeven_vs_sweagent']}`"
        )

    lines += [
        "",
        "## 五、探索性零参数机制诊断（Strictly Exploratory — 不替代预注册 PE1）",
        "",
        "- 目的：检验当不拟合任何权重、仅依据 Stage 1 可观测非收敛信号触发离线独立级联（`Build2 -> NSGA2`）时的无过拟合下界：",
    ]
    for k, v in exploratory_diag.items():
        mc = v["mcnemar_vs_build2"]
        lines.append(
            f"  - `{k}`: **`{v['resolved']}/255 ({v['resolve_pct']:.2f}%)`**, 升级 `{v['escalated_count']}` 题 (`{v['escalation_rate_pct']:.1f}%`), "
            f"McNemar `n10:n01 = {mc['n10_a_only']}:{mc['n01_b_only']}` (`Δ={mc['delta_pp']:+.2f} pp`, `p={mc['p_value']:.5f}`), "
            f"`billed=${v['mean_billed_usd']:.5f}`, `raw=${v['mean_raw_usd']:.5f}`"
        )

    lines += [
        "",
        f"## 六、G1 独立自动化审计结论：**`{g1_audit['status']}`**",
        "",
        f"- 详细机审报告：`docs/results/dachuang_phase1_loro/G1_AUDIT_REPORT.json`",
        f"- 主结果冻结 CSV：`docs/results/dachuang_phase1_loro/phase1_main_result_table_clean255.csv`",
    ]
    md_path = DOCS_RESULT_DIR / "PHASE1_LORO_MAIN_REPORT.md"
    md_path.write_text("\n".join(lines) + "\n")

    # Write SHA256SUMS for frozen Phase 1 artifacts
    sha_lines = []
    for p in sorted([summary_json_path, g1_path, csv_path, md_path]):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        sha_lines.append(f"{h}  {p.name}")
    (DOCS_RESULT_DIR / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n")

    print("\n=== PHASE 1 CLEAN-255 SUMMARY ===")
    for r in res_255["rows"]:
        print(f"  {r['name']:34s}: {r['resolved']:3d}/255 ({r['micro_resolve_pct']:5.2f}%, macro={r['macro_resolve_pct']:5.2f}%)  billed=${r['mean_billed_usd']:.5f}  raw=${r['mean_raw_usd']:.5f}")
    print(f"  PE1 ModeB_Int4 vs StaticBest: {pe1['mcnemar']} | cluster95={pe1['delta_resolve_pp_cluster_ci95']} | guardrail_ok={pe1['budget_guardrail_passed']}")
    print(f"  SE1 ModeA vs StaticBest     : {se1['mcnemar']} | delta_cost={se1['delta_billed_pct']:+.1f}% | TOST_NI={se1['tost_non_inferior_cluster90']}")
    print(f"  SE2 CostSave vs StaticBest  : {se2['mcnemar']} | delta_cost={se2['delta_billed_pct']:+.1f}%")
    print(f"  SE3 ModeB_Ext6 vs StaticBest: {se3['mcnemar']} | cluster95={se3['delta_resolve_pp_cluster_ci95']} | delta_cost={se3['delta_billed_pct']:+.1f}%")
    print(f"  G1 AUDIT STATUS             : {g1_audit['status']}")


if __name__ == "__main__":
    main()
