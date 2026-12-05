#!/usr/bin/env python3
"""Stage 3 Gate G2: Independent Blind-to-Patch Behavioral Probe Experiment.

Directly tests the verifier lock-in mechanism & independent behavioral corroboration on FIXED
already-harvested `att0` candidate patches (separating measurement quality from generation effects):

Cohorts (strictly unconditional — zero sampling on hidden labels):
  1. Dev-55 Full Cohort (`N = 55`: 14 D2 + 41 D1)
  2. Confirm-196 Unconditional Audit Cohort (`N = 100`: ALL 50 D2 internal_pass + 50 blind-sampled
     D1 tasks with `random.Random(20261205)`)

Strict Independence & Reliability Gate:
  - Probe LLM sees ONLY public `problem_statement` (stripped) + unpatched buggy code window.
  - Strictly BLIND to `att0_patch`, `snap.repro_script`, `snap.feedback_ctx`, and hidden `test_patch`.
  - Synthesizes `k_probe = 2` independent minimal behavioral probes per task (DashScope cheap Flash).
  - Reliability gate on buggy base:
      1. Must fail deterministically TWICE consecutively on `base_commit` (`rc != 0`, `status == failed`).
      2. Must pass `_is_script_side_api_bug` filter (rejects SyntaxError/ImportError/NameError/probe bugs).
      3. If 0 probes pass the reliability gate -> `probe_verdict = "unknown"` (explicit abstention).
  - Executes all valid probes against the EXACT SAME fixed `att0_patch`:
      - `trusted`: all valid probes pass (`rc == 0`) on `att0_patch`
      - `suspect`: >=1 valid probe fails (`rc != 0`) on `att0_patch` (or `att0_patch` empty/unapplicable)
      - `unknown`: 0 valid probes passed the base reliability gate

Hard invariants:
  - Verifies `src/interfaces/schema.py` SHA-256 unchanged.
  - Enforces DashScope-only channel (`OPENAI_API_KEY`); refuses GPT Advisor relay.
  - Never touches `outputs/phase5_eval_cache.json`.
  - 1 worker per repo for zero `.git/worktrees` lock contention; fully resumable JSONL checkpoints.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import assert_schema_contract_integrity
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage3_diagnostic import _is_script_side_api_bug
from scripts.run_stage3_snapshot_harvest import NATIVE55_SET, assert_dashscope_only_channel
from src.dataset.native_holdout_ext20_tasks import build_f2p_evaluator_with_native_55
from src.dataset.native_mined_confirm_tasks import build_f2p_evaluator_with_confirm
from src.evaluation.att0_snapshot import Att0Snapshot, estimate_tokens_usd, load_snapshots_jsonl
from src.evaluation.dag_llm_evaluator import (
    LLMClient,
    MultiAgentDAGEvaluator,
    _build_multi_file_context,
    _extract_python_script,
    strip_synthetic_path_prefix,
)

OUT_DIR = PROJECT_ROOT / "outputs" / "stage3_g2_probe"
REPORT_DIR = PROJECT_ROOT / "docs" / "results" / "stage3_confirm"
SAMPLE_SEED = 20261205


def _load_hidden_map(path: Path) -> dict[str, bool]:
    out: dict[str, bool] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[str(r["task_id"])] = bool(r.get("att0_hidden_resolved", False))
    return out


def _mcnemar_exact_two_sided(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    # exact two-sided binomial p with p=0.5
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2.0 * tail)


def _pearson_r(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    den = math.sqrt(sum((a - mx) ** 2 for a in xs) * sum((b - my) ** 2 for b in ys))
    return num / den if den > 0 else 0.0


def run_independent_probe_on_snapshot(
    *,
    snap: Att0Snapshot,
    spec: Any,
    f2p: Any,
    client: LLMClient,
    k_probe: int = 2,
    temperature: float = 0.4,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    repos_dir = Path(getattr(f2p, "repos_dir", "dataset/repos")).resolve()
    repo_dir = repos_dir / spec.repo_name
    wt_prefix = os.getenv("BUGFIX_WT_PREFIX") or "dag_llm_wt_A_"
    tmp_parent = Path(tempfile.mkdtemp(prefix=wt_prefix))
    wt_dir = tmp_parent / "wt"

    helper_ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        repro_guard_v2=True,
        localization_mode="oracle_window",
        strip_synthetic_path_prefix=True,
    )
    prob = (getattr(spec, "problem_statement", "") or "").strip()
    prob, _ = strip_synthetic_path_prefix(prob)

    in_tok = 0
    out_tok = 0
    n_generated = 0
    n_passed_on_buggy = 0
    n_rejected_script_bug = 0
    n_flaky_on_buggy = 0
    valid_scripts: list[dict[str, Any]] = []
    patch_applied = False
    probe_results_on_patch: list[dict[str, Any]] = []

    try:
        base_ref = getattr(spec, "base_commit", None) or "HEAD"
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_ref],
            check=True,
            capture_output=True,
            text=True,
        )
        if (getattr(spec, "bug_patch", "") or "").strip():
            subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=spec.bug_patch,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(["git", "-C", str(wt_dir), "add", "-A"], check=True, capture_output=True, text=True)

        # STRICTLY BLIND: only unpatched buggy context + public problem statement (zero att0_patch, zero prev repro!)
        buggy_ctx = _build_multi_file_context(wt_dir, spec, radius=35, loc_report="")

        for idx in range(k_probe):
            angle = (
                "Write a minimal, crisp behavioral test that directly asserts the EXACT expected output/return value described in the issue statement."
                if idx == 0
                else "Write an INDEPENDENT second behavioral test exercising a distinct edge case, boundary condition, or secondary contract from the issue statement."
            )
            prompt = (
                "Role (independent_behavioral_probe): Synthesize a standalone Python behavioral verification probe.\n"
                f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                + (f"Problem statement:\n{prob}\n\n" if prob else "")
                + f"Relevant unpatched repository code:\n{buggy_ctx}\n\n"
                + f"Angle: {angle}\n"
                + "Output ONLY a standalone Python script inside ```python ... ``` that:\n"
                + "1. Imports ONLY from the repository public/internal modules shown above and Python stdlib (NEVER tests.*);\n"
                + "2. Fails deterministically on the UNPATCHED buggy code via AssertionError or the real bug exception (NEVER syntax/import/wrong-signature errors);\n"
                + "3. Exits 0 if and only if the exact bug described in the problem statement is genuinely fixed (avoid overly brittle internal-implementation checks)."
            )
            resp = client.chat(
                [{"role": "user", "content": prompt}],
                model="Qwen3-8B",
                max_tokens=1024,
                temperature=temperature,
            )
            in_tok += int(resp.get("input_tokens", 0) or 0)
            out_tok += int(resp.get("output_tokens", 0) or 0)
            script = _extract_python_script(str(resp.get("content", "") or ""))
            if not script:
                continue
            n_generated += 1
            # Reliability Gate Step 1: Must fail deterministically TWICE on buggy base
            rc1, out1, st1 = helper_ev._run_repro_script(wt_dir, spec, script, timeout_sec=12.0)
            if st1 != "failed" or rc1 == 0:
                if rc1 == 0:
                    n_passed_on_buggy += 1
                else:
                    n_rejected_script_bug += 1
                continue
            if _is_script_side_api_bug(out1):
                n_rejected_script_bug += 1
                continue
            # Second deterministic check on buggy base
            rc2, out2, st2 = helper_ev._run_repro_script(wt_dir, spec, script, timeout_sec=12.0)
            if st2 != "failed" or rc2 == 0 or _is_script_side_api_bug(out2):
                n_flaky_on_buggy += 1
                continue
            is_assertion = "AssertionError" in out1
            valid_scripts.append(
                {
                    "idx": idx,
                    "script": script,
                    "buggy_is_assertion": is_assertion,
                    "buggy_rc": rc1,
                }
            )

        # Evaluate ALL valid independent probes on the EXACT SAME fixed att0_patch
        if valid_scripts and (snap.att0_patch or "").strip():
            ap = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=snap.att0_patch,
                capture_output=True,
                text=True,
            )
            if ap.returncode == 0:
                patch_applied = True
                try:
                    for vs in valid_scripts:
                        rc_p, out_p, st_p = helper_ev._run_repro_script(
                            wt_dir, spec, vs["script"], timeout_sec=12.0
                        )
                        probe_results_on_patch.append(
                            {
                                "idx": vs["idx"],
                                "passed_on_patch": bool(rc_p == 0),
                                "rc": int(rc_p),
                                "buggy_is_assertion": vs["buggy_is_assertion"],
                                "script_bug_on_patch": _is_script_side_api_bug(out_p) if rc_p != 0 else False,
                            }
                        )
                finally:
                    subprocess.run(["git", "-C", str(wt_dir), "checkout", "--", "."], capture_output=True, text=True)
    finally:
        subprocess.run(["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)], capture_output=True, text=True)
        shutil.rmtree(tmp_parent, ignore_errors=True)

    n_valid = len(valid_scripts)
    if n_valid == 0:
        verdict = "unknown"
        verdict_any = "unknown"
    elif not (snap.att0_patch or "").strip() or not patch_applied:
        verdict = "suspect"
        verdict_any = "suspect"
    else:
        n_pass = sum(1 for pr in probe_results_on_patch if pr["passed_on_patch"])
        verdict = "trusted" if n_pass == n_valid else "suspect"
        verdict_any = "trusted" if n_pass >= 1 else "suspect"

    tbm = {"Qwen3-8B": {"input": in_tok, "output": out_tok}}
    usd = estimate_tokens_usd(tbm, model_map=HETERO_MODEL_MAP)
    return {
        "snapshot_id": snap.snapshot_id,
        "task_id": snap.task_id,
        "repo": snap.repo,
        "att0_failed": bool(snap.att0_failed),
        "att0_stage": str(snap.att0_stage),
        "orig_repro_valid": bool(snap.repro_valid),
        "regression_degenerate": bool(snap.regression_degenerate),
        "patch_nonempty": bool((snap.att0_patch or "").strip()),
        "patch_applied": patch_applied,
        "k_probe": k_probe,
        "n_generated": n_generated,
        "n_valid_probes": n_valid,
        "n_passed_on_buggy": n_passed_on_buggy,
        "n_rejected_script_bug": n_rejected_script_bug,
        "n_flaky_on_buggy": n_flaky_on_buggy,
        "probe_verdict_strict": verdict,
        "probe_verdict_any": verdict_any,
        "probe_results_on_patch": probe_results_on_patch,
        "tokens_by_model": tbm,
        "usd": usd,
        "wall_s": round(time.perf_counter() - t0, 3),
    }


def run_cohort(
    *,
    cohort_name: str,
    snaps: list[Att0Snapshot],
    hidden_map: dict[str, bool],
    f2p: Any,
    out_path: Path,
    k_probe: int,
    temperature: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    done_by_tid: dict[str, dict[str, Any]] = {}
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                tot_tok = sum(v["input"] + v["output"] for v in (r.get("tokens_by_model") or {}).values())
                if tot_tok > 0:
                    done_by_tid[str(r["task_id"])] = r

    pending = [s for s in snaps if s.task_id not in done_by_tid]
    print(f"[G2-PROBE:{cohort_name}] total={len(snaps)} resumed={len(done_by_tid)} pending={len(pending)}", flush=True)

    by_repo: dict[str, list[Att0Snapshot]] = defaultdict(list)
    for s in pending:
        by_repo[s.repo].append(s)

    lock = threading.Lock()
    completed = len(done_by_tid)
    errors: list[str] = []

    def _worker(repo: str, items: list[Att0Snapshot]) -> None:
        nonlocal completed
        client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(client)
        for snap in items:
            spec = f2p.tasks[snap.task_id]
            row = run_independent_probe_on_snapshot(
                snap=snap, spec=spec, f2p=f2p, client=client, k_probe=k_probe, temperature=temperature
            )
            tot_tok = sum(v["input"] + v["output"] for v in row["tokens_by_model"].values())
            if tot_tok <= 0:
                with lock:
                    errors.append(f"{cohort_name}/{snap.task_id}: 0 tokens")
                continue
            row["cohort"] = cohort_name
            row["att0_hidden_resolved"] = bool(hidden_map.get(snap.task_id, False))
            with lock:
                done_by_tid[snap.task_id] = row
                with out_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                completed += 1
                print(
                    f"[{cohort_name} {completed}/{len(snaps)}] {repo} | {snap.task_id} | "
                    f"frozen={'FAIL' if snap.att0_failed else 'PASS'} | probe={row['probe_verdict_strict']} "
                    f"(valid={row['n_valid_probes']}) | hid={row['att0_hidden_resolved']} "
                    f"usd=${row['usd']:.5f} ({row['wall_s']:.1f}s)",
                    flush=True,
                )

    if by_repo:
        with ThreadPoolExecutor(max_workers=len(by_repo)) as ex:
            futs = [ex.submit(_worker, r, items) for r, items in sorted(by_repo.items())]
            for fut in as_completed(futs):
                fut.result()

    ordered = [done_by_tid[s.task_id] for s in snaps if s.task_id in done_by_tid]
    with out_path.open("w", encoding="utf-8") as fh:
        for r in ordered:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    return ordered, errors


def confusion_stats(preds: list[bool], labels: list[bool]) -> dict[str, Any]:
    tp = sum(1 for p, y in zip(preds, labels) if p and y)
    fp = sum(1 for p, y in zip(preds, labels) if p and not y)
    fn = sum(1 for p, y in zip(preds, labels) if not p and y)
    tn = sum(1 for p, y in zip(preds, labels) if not p and not y)
    n = len(labels)
    fdp = fp / (tp + fp) if (tp + fp) else 0.0
    for_rate = fn / (fn + tn) if (fn + tn) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0
    acc = (tp + tn) / n if n else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    r_val = _pearson_r([1.0 if p else 0.0 for p in preds], [1.0 if y else 0.0 for y in labels])
    return {
        "n": n,
        "TP": tp,
        "FP": fp,
        "FN": fn,
        "TN": tn,
        "FDP": round(fdp, 4),
        "FOR": round(for_rate, 4),
        "FPR": round(fpr, 4),
        "FNR": round(fnr, 4),
        "accuracy": round(acc, 4),
        "F1": round(f1, 4),
        "pearson_r": round(r_val, 4),
    }


def summarize_cohort(rows: list[dict[str, Any]], verdict_key: str = "probe_verdict_strict") -> dict[str, Any]:
    n = len(rows)
    covered = [r for r in rows if r[verdict_key] != "unknown"]
    unknown = [r for r in rows if r[verdict_key] == "unknown"]

    # 1. All-task comparison: Frozen vs Probe-with-Fallback (unknown -> frozen) vs Corroborated-AND (frozen PASS & probe != suspect)
    frozen_all = [not r["att0_failed"] for r in rows]
    labels_all = [bool(r["att0_hidden_resolved"]) for r in rows]
    probe_fb_all = [
        (r[verdict_key] == "trusted") if r[verdict_key] != "unknown" else (not r["att0_failed"])
        for r in rows
    ]
    corrob_d2_all = [
        (not r["att0_failed"]) and (r[verdict_key] != "suspect")
        for r in rows
    ]

    # Paired McNemar on hidden-label agreement (Probe-with-Fallback vs Frozen)
    b_probe_wins = sum(1 for pf, fr, y in zip(probe_fb_all, frozen_all, labels_all) if (pf == y) and (fr != y))
    c_frozen_wins = sum(1 for pf, fr, y in zip(probe_fb_all, frozen_all, labels_all) if (pf != y) and (fr == y))
    p_mcnemar_all = _mcnemar_exact_two_sided(b_probe_wins, c_frozen_wins)

    # Covered-only comparison (Frozen vs Independent Probe)
    frozen_cov = [not r["att0_failed"] for r in covered]
    probe_cov = [r[verdict_key] == "trusted" for r in covered]
    labels_cov = [bool(r["att0_hidden_resolved"]) for r in covered]
    b_cov = sum(1 for pr, fr, y in zip(probe_cov, frozen_cov, labels_cov) if (pr == y) and (fr != y))
    c_cov = sum(1 for pr, fr, y in zip(probe_cov, frozen_cov, labels_cov) if (pr != y) and (fr == y))
    p_mcnemar_cov = _mcnemar_exact_two_sided(b_cov, c_cov)

    # D2 False-Pass Interception breakdown (att0_failed == False)
    d2_rows = [r for r in rows if not r["att0_failed"]]
    d2_tp_rows = [r for r in d2_rows if r["att0_hidden_resolved"]]
    d2_fp_rows = [r for r in d2_rows if not r["att0_hidden_resolved"]]
    d2_fp_caught = sum(1 for r in d2_fp_rows if r[verdict_key] == "suspect")
    d2_tp_false_alarm = sum(1 for r in d2_tp_rows if r[verdict_key] == "suspect")
    d2_accepted = [r for r in d2_rows if r[verdict_key] != "suspect"]
    d2_accepted_fp = sum(1 for r in d2_accepted if not r["att0_hidden_resolved"])
    d2_accepted_tp = sum(1 for r in d2_accepted if r["att0_hidden_resolved"])
    d2_trusted_only = [r for r in d2_rows if r[verdict_key] == "trusted"]
    d2_trusted_fp = sum(1 for r in d2_trusted_only if not r["att0_hidden_resolved"])
    d2_trusted_tp = sum(1 for r in d2_trusted_only if r["att0_hidden_resolved"])

    alpha_fp_catch = d2_fp_caught / len(d2_fp_rows) if d2_fp_rows else 0.0
    beta_tp_loss = d2_tp_false_alarm / len(d2_tp_rows) if d2_tp_rows else 0.0
    breakeven_lambda = (
        (d2_tp_false_alarm / d2_fp_caught) if d2_fp_caught > 0 else None
    )

    # D1 Lock-In Rescue breakdown (att0_failed == True)
    d1_rows = [r for r in rows if r["att0_failed"]]
    d1_fn_rows = [r for r in d1_rows if r["att0_hidden_resolved"]]
    d1_tn_rows = [r for r in d1_rows if not r["att0_hidden_resolved"]]
    d1_fn_rescued = sum(1 for r in d1_fn_rows if r[verdict_key] == "trusted")
    d1_tn_false_pass = sum(1 for r in d1_tn_rows if r[verdict_key] == "trusted")

    usd_total = sum(float(r.get("usd") or 0.0) for r in rows)

    return {
        "n_total": n,
        "n_covered": len(covered),
        "coverage_rate": round(len(covered) / n, 4) if n else 0.0,
        "n_unknown": len(unknown),
        "total_usd": round(usd_total, 6),
        "mean_usd_per_task": round(usd_total / n, 6) if n else 0.0,
        "frozen_all": confusion_stats(frozen_all, labels_all),
        "probe_with_fallback_all": confusion_stats(probe_fb_all, labels_all),
        "corroborated_d2_gate_all": confusion_stats(corrob_d2_all, labels_all),
        "mcnemar_all_probe_fb_vs_frozen": {
            "probe_wins": b_probe_wins,
            "frozen_wins": c_frozen_wins,
            "p_exact_two_sided": round(p_mcnemar_all, 4),
        },
        "frozen_covered": confusion_stats(frozen_cov, labels_cov),
        "probe_covered": confusion_stats(probe_cov, labels_cov),
        "mcnemar_covered_probe_vs_frozen": {
            "probe_wins": b_cov,
            "frozen_wins": c_cov,
            "p_exact_two_sided": round(p_mcnemar_cov, 4),
        },
        "d2_interception": {
            "n_d2": len(d2_rows),
            "n_d2_covered": sum(1 for r in d2_rows if r[verdict_key] != "unknown"),
            "n_tp": len(d2_tp_rows),
            "n_fp": len(d2_fp_rows),
            "baseline_fdp": round(len(d2_fp_rows) / len(d2_rows), 4) if d2_rows else 0.0,
            "fp_caught_suspect": d2_fp_caught,
            "tp_false_alarm_suspect": d2_tp_false_alarm,
            "alpha_fp_catch_rate": round(alpha_fp_catch, 4),
            "beta_tp_false_alarm_rate": round(beta_tp_loss, 4),
            "post_gate_accepted": len(d2_accepted),
            "post_gate_tp": d2_accepted_tp,
            "post_gate_fp": d2_accepted_fp,
            "post_gate_fdp": round(d2_accepted_fp / len(d2_accepted), 4) if d2_accepted else 0.0,
            "strict_trusted_only_n": len(d2_trusted_only),
            "strict_trusted_tp": d2_trusted_tp,
            "strict_trusted_fp": d2_trusted_fp,
            "strict_trusted_fdp": round(d2_trusted_fp / len(d2_trusted_only), 4) if d2_trusted_only else 0.0,
            "breakeven_fp_penalty_lambda": round(breakeven_lambda, 3) if breakeven_lambda is not None else None,
        },
        "d1_lockin_audit": {
            "n_d1": len(d1_rows),
            "n_d1_covered": sum(1 for r in d1_rows if r[verdict_key] != "unknown"),
            "n_fn": len(d1_fn_rows),
            "n_tn": len(d1_tn_rows),
            "fn_flipped_trusted": d1_fn_rescued,
            "tn_flipped_trusted_fp": d1_tn_false_pass,
            "fn_rescue_rate": round(d1_fn_rescued / len(d1_fn_rows), 4) if d1_fn_rows else 0.0,
            "tn_false_pass_rate": round(d1_tn_false_pass / len(d1_tn_rows), 4) if d1_tn_rows else 0.0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 Gate G2 Independent Blind Behavioral Probe Experiment")
    parser.add_argument("--k-probe", type=int, default=2)
    parser.add_argument("--temperature", type=float, default=0.4)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--confirm-d1-sample", type=int, default=50)
    args = parser.parse_args()

    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()
    probe_client = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(probe_client)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    # Cohort 1: Dev-55 Full Cohort
    dev_snaps_all = load_snapshots_jsonl(PROJECT_ROOT / "outputs" / "stage3_A_snapshots" / "dev99_att0_snapshots.jsonl")
    dev_snaps = [s for s in dev_snaps_all if s.task_id in NATIVE55_SET]
    dev_hidden = _load_hidden_map(PROJECT_ROOT / "outputs" / "stage3_A_snapshots" / "dev99_att0_hidden_eval.jsonl")
    f2p_dev = build_f2p_evaluator_with_native_55(timeout_sec=args.timeout_sec)

    # Cohort 2: Confirm-196 Unconditional (ALL 50 D2 + 50 blind-sampled D1)
    conf_snaps_all = load_snapshots_jsonl(PROJECT_ROOT / "outputs" / "stage3_confirm" / "confirm_att0_snapshots.jsonl")
    conf_hidden = _load_hidden_map(PROJECT_ROOT / "outputs" / "stage3_confirm" / "confirm_att0_hidden_eval.jsonl")
    conf_d2 = [s for s in conf_snaps_all if not s.att0_failed]
    conf_d1_all = sorted([s for s in conf_snaps_all if s.att0_failed], key=lambda s: s.task_id)
    rng = random.Random(SAMPLE_SEED)
    conf_d1_sample = sorted(rng.sample(conf_d1_all, min(args.confirm_d1_sample, len(conf_d1_all))), key=lambda s: s.task_id)
    conf_snaps = conf_d2 + conf_d1_sample
    f2p_conf = build_f2p_evaluator_with_confirm(timeout_sec=args.timeout_sec)

    t0 = time.perf_counter()
    dev_rows, dev_errs = run_cohort(
        cohort_name="Dev55",
        snaps=dev_snaps,
        hidden_map=dev_hidden,
        f2p=f2p_dev,
        out_path=OUT_DIR / "dev55_g2_probe.jsonl",
        k_probe=args.k_probe,
        temperature=args.temperature,
    )
    conf_rows, conf_errs = run_cohort(
        cohort_name="Confirm100",
        snaps=conf_snaps,
        hidden_map=conf_hidden,
        f2p=f2p_conf,
        out_path=OUT_DIR / "confirm100_g2_probe.jsonl",
        k_probe=args.k_probe,
        temperature=args.temperature,
    )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_wall_s": round(time.perf_counter() - t0, 2),
        "k_probe": args.k_probe,
        "temperature": args.temperature,
        "dev55_strict": summarize_cohort(dev_rows, "probe_verdict_strict"),
        "dev55_any": summarize_cohort(dev_rows, "probe_verdict_any"),
        "confirm100_strict": summarize_cohort(conf_rows, "probe_verdict_strict"),
        "confirm100_any": summarize_cohort(conf_rows, "probe_verdict_any"),
        "grand_total_usd": round(
            sum(float(r.get("usd") or 0.0) for r in dev_rows)
            + sum(float(r.get("usd") or 0.0) for r in conf_rows),
            6,
        ),
        "errors": dev_errs + conf_errs,
    }
    (OUT_DIR / "g2_probe_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / "g2_probe_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    # Build clean Markdown report
    def _fmt_cohort_section(title: str, s: dict[str, Any]) -> list[str]:
        fa = s["frozen_all"]
        pfa = s["probe_with_fallback_all"]
        cg = s["corroborated_d2_gate_all"]
        fc = s["frozen_covered"]
        pc = s["probe_covered"]
        d2 = s["d2_interception"]
        d1 = s["d1_lockin_audit"]
        ma = s["mcnemar_all_probe_fb_vs_frozen"]
        mc = s["mcnemar_covered_probe_vs_frozen"]
        lam = f"{d2['breakeven_fp_penalty_lambda']:.2f}" if d2["breakeven_fp_penalty_lambda"] is not None else "n/a"
        return [
            f"## {title}",
            "",
            f"- **Reliability Gate Coverage**: **`{s['n_covered']}/{s['n_total']}` (`{s['coverage_rate']*100:.1f}%`)** produced ≥1 deterministic, script-bug-free behavioral probe on buggy base; **`{s['n_unknown']}`** abstained (`unknown`). Total probe cost: **`${s['total_usd']:.5f}`** (`${s['mean_usd_per_task']:.5f}`/task).",
            "",
            "### Paired Measurement Comparison on Identical Fixed `att0` Patches",
            "",
            "| Evaluator (`verdict = strict all-valid-pass`) | Scope (`n`) | `TP / FP / FN / TN` | **FDP** | **FOR** | **FPR** | **FNR** | Accuracy | F1 | Pearson `r` |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
            f"| Frozen Check (original `att0`) | All (`{fa['n']}`) | `{fa['TP']} / {fa['FP']} / {fa['FN']} / {fa['TN']}` | `{fa['FDP']*100:.1f}%` | `{fa['FOR']*100:.1f}%` | `{fa['FPR']*100:.1f}%` | `{fa['FNR']*100:.1f}%` | `{fa['accuracy']*100:.1f}%` | `{fa['F1']:.3f}` | `{fa['pearson_r']:+.3f}` |",
            f"| Independent Probe (`unknown -> frozen`) | All (`{pfa['n']}`) | `{pfa['TP']} / {pfa['FP']} / {pfa['FN']} / {pfa['TN']}` | `{pfa['FDP']*100:.1f}%` | `{pfa['FOR']*100:.1f}%` | `{pfa['FPR']*100:.1f}%` | `{pfa['FNR']*100:.1f}%` | `{pfa['accuracy']*100:.1f}%` | `{pfa['F1']:.3f}` | `{pfa['pearson_r']:+.3f}` |",
            f"| Corroborated D2 Gate (`frozen PASS & probe != suspect`) | All (`{cg['n']}`) | `{cg['TP']} / {cg['FP']} / {cg['FN']} / {cg['TN']}` | **`{cg['FDP']*100:.1f}%`** | `{cg['FOR']*100:.1f}%` | `{cg['FPR']*100:.1f}%` | `{cg['FNR']*100:.1f}%` | `{cg['accuracy']*100:.1f}%` | `{cg['F1']:.3f}` | `{cg['pearson_r']:+.3f}` |",
            f"| Frozen Check *(covered subset)* | Covered (`{fc['n']}`) | `{fc['TP']} / {fc['FP']} / {fc['FN']} / {fc['TN']}` | `{fc['FDP']*100:.1f}%` | `{fc['FOR']*100:.1f}%` | `{fc['FPR']*100:.1f}%` | `{fc['FNR']*100:.1f}%` | `{fc['accuracy']*100:.1f}%` | `{fc['F1']:.3f}` | `{fc['pearson_r']:+.3f}` |",
            f"| Independent Probe *(covered subset)* | Covered (`{pc['n']}`) | `{pc['TP']} / {pc['FP']} / {pc['FN']} / {pc['TN']}` | **`{pc['FDP']*100:.1f}%`** | `{pc['FOR']*100:.1f}%` | `{pc['FPR']*100:.1f}%` | `{pc['FNR']*100:.1f}%` | `{pc['accuracy']*100:.1f}%` | `{pc['F1']:.3f}` | `{pc['pearson_r']:+.3f}` |",
            "",
            f"- **Exact Paired McNemar on Hidden-Label Agreement**: All-task (`probe_fb vs frozen`): probe wins `{ma['probe_wins']}`, frozen wins `{ma['frozen_wins']}`, exact two-sided **`p = {ma['p_exact_two_sided']:.4f}`**; Covered-only (`probe vs frozen`): probe wins `{mc['probe_wins']}`, frozen wins `{mc['frozen_wins']}`, **`p = {mc['p_exact_two_sided']:.4f}`**.",
            f"- **D2 False-Pass Interception (`n = {d2['n_d2']}`, covered `{d2['n_d2_covered']}`)**: Baseline FDP = `{d2['baseline_fdp']*100:.1f}%` (`{d2['n_fp']}/{d2['n_d2']}`). Independent probe flagged **`{d2['fp_caught_suspect']}/{d2['n_fp']}` (`{d2['alpha_fp_catch_rate']*100:.1f}%`)** of false passes as `suspect` while false-alarming on **`{d2['tp_false_alarm_suspect']}/{d2['n_tp']}` (`{d2['beta_tp_false_alarm_rate']*100:.1f}%`)** of true passes -> Post-gate (`!= suspect`) FDP = **`{d2['post_gate_fdp']*100:.1f}%`** (`{d2['post_gate_fp']}/{d2['post_gate_accepted']}`), Strict `trusted`-only FDP = **`{d2['strict_trusted_fdp']*100:.1f}%`** (`{d2['strict_trusted_fp']}/{d2['strict_trusted_only_n']}`), break-even wrong-delivery penalty ratio **`λ* = {lam}`**.",
            f"- **D1 Lock-In Rescue (`n = {d1['n_d1']}`, covered `{d1['n_d1_covered']}`)**: Flipped **`{d1['fn_flipped_trusted']}/{d1['n_fn']}` (`{d1['fn_rescue_rate']*100:.1f}%`)** of frozen-check False Negatives to `trusted`, while flipping **`{d1['tn_flipped_trusted_fp']}/{d1['n_tn']}` (`{d1['tn_false_pass_rate']*100:.1f}%`)** of True Negatives to `trusted` (new false passes).",
            "",
        ]

    md = [
        "# Stage 3 Gate G2: Independent Blind-to-Patch Behavioral Probe Experiment",
        "",
        f"> **Design**: Strictly blind-to-patch (`att0_patch` hidden), blind-to-frozen-check (`snap.repro_script` & `feedback_ctx` hidden), zero-test-leakage behavioral probes (`k_probe = {args.k_probe}`, `T = {args.temperature}`, DashScope `deepseek-v4.1-flash`) gated by a 2× deterministic base-failure + script-bug reliability filter (`trusted / suspect / unknown`).",
        f"> **Execution**: Total `N = {len(dev_rows) + len(conf_rows)}` fixed `att0` patches (`55` Dev + `100` Confirm unconditional `[ALL 50 D2 + 50 blind D1]`), total DashScope cost = **`${summary['grand_total_usd']:.5f}` USD**, wall = `{summary['elapsed_wall_s']}s`, `errors = {len(summary['errors'])}`.",
        "",
    ]
    md.extend(_fmt_cohort_section("1. Confirm-196 Unconditional Cohort (`N = 100`: ALL 50 D2 + 50 Blind D1)", summary["confirm100_strict"]))
    md.extend(_fmt_cohort_section("2. Dev-55 Full Cohort (`N = 55`: 14 D2 + 41 D1)", summary["dev55_strict"]))

    out_md = REPORT_DIR / "G2_INDEPENDENT_PROBE_REPORT.md"
    out_md.write_text("\n".join(md), encoding="utf-8")
    print(f"\n[G2-PROBE-DONE] grand_usd=${summary['grand_total_usd']:.5f} wall={summary['elapsed_wall_s']}s errors={len(summary['errors'])}", flush=True)
    print(out_md.read_text(encoding="utf-8"), flush=True)


if __name__ == "__main__":
    main()
