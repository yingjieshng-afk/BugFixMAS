#!/usr/bin/env python3
"""Stage 3 §4.2.4 Auxiliary 30-Task Zero-Prior (`repo_search`) Transfer Slice Runner.

Strictly follows `docs/plans/stage3_aux_reposearch_protocol.md`:
1. Deterministic blind 30-task stratified sample from Confirm-196 (`seed = 20261205`).
2. Harvests ONE frozen `Att0Snapshot` per task under `localization_mode="repo_search"` so all paired
   retry arms share the byte-identical localization output (candidate files, spans, loc_report).
3. Replays D1 arms (`A_STOP_keep_att0`, `A0_cheap_stack`, `A2_cheap_lexical`,
   `A3v3_scope_complete_stack`; k=3, T=0.7, token_cap=1200, retry_feedback_mode="full") and D2
   (`V0_accept`) unconditionally — localization failures stay in the denominator.
4. Enforces DashScope-only channel, schema SHA-256 integrity, zero writes to phase5_eval_cache.json,
   and 1 worker per repo for zero git worktree lock contention.
5. Writes full exploratory report to `docs/results/stage3_confirm/AUX_REPOSEARCH_REPORT.md` + JSON.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import statistics
import sys
import threading
import time
from typing import Any, Callable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import assert_schema_contract_integrity
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from scripts.run_stage3_diagnostic import _load_slice_providers, _wrap_capturing_provider
from scripts.run_stage3_policy_replay import cluster_bca_ci, exact_sign_flip_p
from scripts.run_stage3_snapshot_harvest import assert_dashscope_only_channel
from src.dataset.native_mined_confirm_tasks import (
    NATIVE_MINED_CONFIRM_IDS,
    build_f2p_evaluator_with_confirm,
)
from src.evaluation.att0_snapshot import (
    Att0Snapshot,
    estimate_tokens_usd,
    load_snapshots_jsonl,
    sha256_text,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "stage3_confirm_aux_reposearch"
REPORT_DIR = PROJECT_ROOT / "docs" / "results" / "stage3_confirm"
D1_ARMS: tuple[str, ...] = (
    "A_STOP_keep_att0",
    "A0_cheap_stack",
    "A2_cheap_lexical",
    "A3v3_scope_complete_stack",
)
D2_ARMS: tuple[str, ...] = ("V0_accept",)
QUOTAS: dict[str, int] = {"requests": 1, "astropy": 4, "sqlfluff": 8, "sympy": 17}
SAMPLE_SEED = 20261205


def select_blind_30_tasks(f2p: Any) -> list[str]:
    by_repo: dict[str, list[str]] = defaultdict(list)
    for tid in NATIVE_MINED_CONFIRM_IDS:
        spec = f2p.tasks[tid]
        by_repo[str(spec.repo_name)].append(tid)
    rng = random.Random(SAMPLE_SEED)
    chosen: list[str] = []
    for repo in sorted(QUOTAS):
        pool = sorted(by_repo[repo])
        q = min(QUOTAS[repo], len(pool))
        chosen.extend(sorted(rng.sample(pool, q)))
    return chosen


def _load_hidden_eval_map(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[str(row["task_id"])] = row
    return out


def harvest_reposearch_snapshots(
    *,
    f2p: Any,
    wf: Any,
    task_ids: list[str],
    out_dir: Path,
) -> tuple[list[Att0Snapshot], dict[str, dict[str, Any]], list[str]]:
    snap_path = out_dir / "aux30_att0_snapshots.jsonl"
    eval_path = out_dir / "aux30_att0_hidden_eval.jsonl"

    existing_snaps = {
        s.task_id: s
        for s in load_snapshots_jsonl(snap_path)
        if (s.att0_in_tokens > 0 or s.att0_out_tokens > 0)
    }
    existing_evals = _load_hidden_eval_map(eval_path)
    done_tids = set(existing_snaps.keys()) & set(existing_evals.keys())
    pending_tids = [tid for tid in task_ids if tid not in done_tids]

    print(
        f"[AUX-HARVEST] localization_mode=repo_search | total={len(task_ids)} "
        f"resumed={len(done_tids)} pending={len(pending_tids)}",
        flush=True,
    )

    write_lock = threading.Lock()
    completed = len(done_tids)
    errors: list[str] = []
    by_repo: dict[str, list[str]] = defaultdict(list)
    for tid in pending_tids:
        by_repo[str(f2p.tasks[tid].repo_name)].append(tid)

    def _worker(repo: str, tids: list[str]) -> None:
        nonlocal completed
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)
        for tid in tids:
            spec = f2p.tasks[tid]
            captured: list[Att0Snapshot] = []
            ev = MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=local_client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="repo_search",
                strip_synthetic_path_prefix=True,
                att0_snapshot_sink=captured.append,
                stop_after_att0=True,
                snapshot_sample_idx=0,
            )
            results = ev.evaluate(wf, [tid])
            res = results[0]
            if not captured:
                with write_lock:
                    errors.append(f"harvest {tid}: no snapshot captured")
                continue
            snap = captured[0]
            if snap.att0_in_tokens <= 0 and snap.att0_out_tokens <= 0:
                with write_lock:
                    errors.append(f"harvest {tid}: 0 tokens")
                continue
            cand_files = [str(p).replace("\\", "/") for p in (snap.search_candidate_files or [])]
            target_rel = str(spec.target_relpath).replace("\\", "/")
            extra_rels = [str(p).replace("\\", "/") for p in (getattr(spec, "extra_relpaths", None) or ())]
            all_gold_files = [target_rel] + [p for p in extra_rels if p and p != target_rel]
            target_file_hit = target_rel in cand_files
            any_gold_file_hit = any(g in cand_files for g in all_gold_files)
            all_gold_files_hit = all(g in cand_files for g in all_gold_files)
            eval_row = {
                "snapshot_id": snap.snapshot_id,
                "task_id": snap.task_id,
                "repo": snap.repo,
                "localization_mode": "repo_search",
                "target_relpath": target_rel,
                "n_gold_files": len(all_gold_files),
                "search_candidate_files": cand_files,
                "n_candidate_files": len(cand_files),
                "search_empty": len(cand_files) == 0,
                "target_file_hit": target_file_hit,
                "any_gold_file_hit": any_gold_file_hit,
                "all_gold_files_hit": all_gold_files_hit,
                "att0_stage": snap.att0_stage,
                "att0_failed": snap.att0_failed,
                "repro_valid": snap.repro_valid,
                "regression_degenerate": snap.regression_degenerate,
                "att0_hidden_resolved": bool(res.resolved),
                "att0_in_tokens": snap.att0_in_tokens,
                "att0_out_tokens": snap.att0_out_tokens,
                "att0_usd": snap.att0_usd,
                "att0_wall_s": snap.att0_wall_s,
                "failure_categories": [
                    str(getattr(e, "category", e)) for e in (res.failure_evidence or [])
                ],
            }
            with write_lock:
                existing_snaps[tid] = snap
                existing_evals[tid] = eval_row
                with snap_path.open("a", encoding="utf-8") as fh:
                    fh.write(snap.to_json_line() + "\n")
                with eval_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(eval_row, ensure_ascii=False, sort_keys=True) + "\n")
                completed += 1
                print(
                    f"[HARVEST {completed}/{len(task_ids)}] {repo} | {tid} | "
                    f"loc_hit={target_file_hit} ({len(cand_files)} files) | stage={snap.att0_stage} "
                    f"hid={res.resolved} usd=${snap.att0_usd:.5f} ({snap.att0_wall_s:.1f}s)",
                    flush=True,
                )

    if by_repo:
        with ThreadPoolExecutor(max_workers=len(by_repo)) as ex:
            futs = [ex.submit(_worker, r, tids) for r, tids in sorted(by_repo.items())]
            for fut in as_completed(futs):
                fut.result()

    ordered_snaps = [existing_snaps[tid] for tid in task_ids if tid in existing_snaps]
    ordered_evals = [existing_evals[tid] for tid in task_ids if tid in existing_evals]
    with snap_path.open("w", encoding="utf-8") as fh:
        for s in ordered_snaps:
            fh.write(s.to_json_line() + "\n")
    with eval_path.open("w", encoding="utf-8") as fh:
        for r in ordered_evals:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")

    return ordered_snaps, existing_evals, errors


def replay_reposearch_branches(
    *,
    f2p: Any,
    wf: Any,
    snaps: list[Att0Snapshot],
    hidden_evals: dict[str, dict[str, Any]],
    out_dir: Path,
    k_samples: int,
    temperature: float,
    token_cap: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    lex_provider, _, scope_v3_provider = _load_slice_providers()
    if lex_provider is None or scope_v3_provider is None:
        raise RuntimeError("Missing slice providers in src/evaluation/current_repo_index.py")

    branch_path = out_dir / "branch_table.jsonl"
    done_keys: set[tuple[str, str, str, int]] = set()
    existing_rows: list[dict[str, Any]] = []
    if branch_path.exists():
        for line in branch_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            done_keys.add((str(r["snapshot_id"]), str(r["decision_point"]), str(r["action"]), int(r["sample_idx"])))
            existing_rows.append(r)

    jobs_by_repo: dict[str, list[tuple[Att0Snapshot, str, str, int]]] = defaultdict(list)
    for s in snaps:
        if s.att0_failed:
            for arm in D1_ARMS:
                k_count = 1 if arm == "A_STOP_keep_att0" else k_samples
                for sidx in range(k_count):
                    if (s.snapshot_id, "D1", arm, sidx) not in done_keys:
                        jobs_by_repo[s.repo].append((s, "D1", arm, sidx))
        else:
            for arm in D2_ARMS:
                if (s.snapshot_id, "D2", arm, 0) not in done_keys:
                    jobs_by_repo[s.repo].append((s, "D2", arm, 0))

    total_pending = sum(len(v) for v in jobs_by_repo.values())
    print(
        f"[AUX-REPLAY] snaps={len(snaps)} (D1={sum(s.att0_failed for s in snaps)}, "
        f"D2={sum(not s.att0_failed for s in snaps)}) | resumed={len(done_keys)} pending={total_pending}",
        flush=True,
    )

    write_lock = threading.Lock()
    completed = 0
    errors: list[str] = []

    def _run_repo(repo: str, jobs: list[tuple[Att0Snapshot, str, str, int]]) -> None:
        nonlocal completed
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)
        for snap, dp, arm, sidx in jobs:
            he = hidden_evals.get(snap.task_id, {})
            if dp == "D1" and arm == "A_STOP_keep_att0":
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_aux30_reposearch",
                    "localization_mode": "repo_search",
                    "target_file_hit": bool(he.get("target_file_hit", False)),
                    "decision_point": "D1",
                    "action": arm,
                    "sample_idx": sidx,
                    "temperature": 0.0,
                    "patch_sha": sha256_text(snap.att0_patch),
                    "visible_pass": False,
                    "hidden_resolved": bool(he.get("att0_hidden_resolved", False)),
                    "usd": 0.0,
                    "tokens_by_model": {},
                    "wall_s": 0.0,
                    "att0_usd": snap.att0_usd,
                    "att0_in_tokens": snap.att0_in_tokens,
                    "att0_out_tokens": snap.att0_out_tokens,
                    "extra_meta": {
                        "att0_stage": snap.att0_stage,
                        "n_candidate_files": len(snap.search_candidate_files or []),
                    },
                }
            elif dp == "D2" and arm == "V0_accept":
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_aux30_reposearch",
                    "localization_mode": "repo_search",
                    "target_file_hit": bool(he.get("target_file_hit", False)),
                    "decision_point": "D2",
                    "action": arm,
                    "sample_idx": sidx,
                    "temperature": 0.0,
                    "patch_sha": sha256_text(snap.att0_patch),
                    "visible_pass": True,
                    "hidden_resolved": bool(he.get("att0_hidden_resolved", False)),
                    "usd": 0.0,
                    "tokens_by_model": {},
                    "wall_s": 0.0,
                    "att0_usd": snap.att0_usd,
                    "att0_in_tokens": snap.att0_in_tokens,
                    "att0_out_tokens": snap.att0_out_tokens,
                    "extra_meta": {
                        "n_candidate_files": len(snap.search_candidate_files or []),
                    },
                }
            else:
                t_item = time.perf_counter()
                pack_meta_sink: dict[str, Any] = {}
                ev_prov: Callable[..., Any] | None = None
                if arm == "A2_cheap_lexical":
                    ev_prov = _wrap_capturing_provider(lex_provider, pack_meta_sink)
                elif arm == "A3v3_scope_complete_stack":
                    ev_prov = _wrap_capturing_provider(scope_v3_provider, pack_meta_sink)

                ev = MultiAgentDAGEvaluator(
                    f2p_evaluator=f2p,
                    llm_client=local_client,
                    model_map=HETERO_MODEL_MAP,
                    strict_single_writer=True,
                    enable_repro_test=True,
                    localization_mode="repo_search",
                    strip_synthetic_path_prefix=True,
                    replay_snapshot=snap,
                    retry_feedback_mode="full",
                    retry_evidence_provider=ev_prov,
                    retry_evidence_token_cap=token_cap,
                    retry_temperature=temperature,
                )
                res = ev.evaluate(wf, [snap.task_id])[0]
                tel_key = f"{wf.workflow_id}::{snap.task_id}"
                rep_tel = ev.repair_telemetry.get(tel_key, {})
                tbm = {
                    str(k): {"input": int(v[0]), "output": int(v[1])}
                    for k, v in (rep_tel.get("token_by_model") or {}).items()
                }
                tot_tok = sum(v["input"] + v["output"] for v in tbm.values())
                if tot_tok <= 0:
                    with write_lock:
                        errors.append(f"replay {snap.task_id} {dp}/{arm}#{sidx}: 0 tokens")
                    continue
                cand_patch = str((ev.last_context_bus.get("candidate_patch") or {}).get("diff_patch") or "")
                tr = ev.last_context_bus.get("test_report") or {}
                usd = estimate_tokens_usd(tbm, model_map=HETERO_MODEL_MAP)
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_aux30_reposearch",
                    "localization_mode": "repo_search",
                    "target_file_hit": bool(he.get("target_file_hit", False)),
                    "decision_point": "D1",
                    "action": arm,
                    "sample_idx": sidx,
                    "temperature": temperature,
                    "patch_sha": sha256_text(cand_patch),
                    "visible_pass": bool(tr.get("test_passed", False)),
                    "hidden_resolved": bool(res.resolved),
                    "usd": usd,
                    "tokens_by_model": tbm,
                    "wall_s": round(time.perf_counter() - t_item, 3),
                    "att0_usd": snap.att0_usd,
                    "att0_in_tokens": snap.att0_in_tokens,
                    "att0_out_tokens": snap.att0_out_tokens,
                    "extra_meta": {
                        "att0_stage": snap.att0_stage,
                        "n_candidate_files": len(snap.search_candidate_files or []),
                        "evidence_meta": rep_tel.get("evidence_meta"),
                        "evidence_pack_meta": pack_meta_sink or None,
                        "failure_categories": [
                            str(getattr(e, "category", e)) for e in (res.failure_evidence or [])
                        ],
                    },
                }

            with write_lock:
                existing_rows.append(row)
                with branch_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                completed += 1
                print(
                    f"[REPLAY {completed}/{total_pending}] {repo} | {snap.task_id} | "
                    f"{dp}/{arm}#{sidx} | hit={row['target_file_hit']} vis={row['visible_pass']} "
                    f"hid={row['hidden_resolved']} usd=${row['usd']:.5f} ({row['wall_s']:.1f}s)",
                    flush=True,
                )

    if jobs_by_repo:
        with ThreadPoolExecutor(max_workers=len(jobs_by_repo)) as ex:
            futs = [ex.submit(_run_repo, r, j) for r, j in sorted(jobs_by_repo.items())]
            for fut in as_completed(futs):
                fut.result()

    return existing_rows, errors


def build_aux_report(
    *,
    snaps: list[Att0Snapshot],
    hidden_evals: dict[str, dict[str, Any]],
    rows: list[dict[str, Any]],
    harvest_errors: list[str],
    replay_errors: list[str],
) -> tuple[dict[str, Any], str]:
    n_total = len(snaps)
    d1_snaps = [s for s in snaps if s.att0_failed]
    d2_snaps = [s for s in snaps if not s.att0_failed]
    n_d1 = len(d1_snaps)
    n_d2 = len(d2_snaps)

    loc_hits_all = sum(1 for s in snaps if hidden_evals.get(s.task_id, {}).get("target_file_hit"))
    loc_miss_all = n_total - loc_hits_all
    loc_empty_all = sum(1 for s in snaps if hidden_evals.get(s.task_id, {}).get("search_empty"))
    loc_hits_d1 = sum(1 for s in d1_snaps if hidden_evals.get(s.task_id, {}).get("target_file_hit"))
    loc_hits_d2 = sum(1 for s in d2_snaps if hidden_evals.get(s.task_id, {}).get("target_file_hit"))

    att0_usd_total = sum(float(s.att0_usd or 0.0) for s in snaps)
    att0_in_total = sum(int(s.att0_in_tokens or 0) for s in snaps)
    att0_out_total = sum(int(s.att0_out_tokens or 0) for s in snaps)
    retry_usd_total = sum(float(r.get("usd") or 0.0) for r in rows)

    d2_resolved = sum(1 for s in d2_snaps if hidden_evals.get(s.task_id, {}).get("att0_hidden_resolved"))
    d1_att0_resolved = sum(1 for s in d1_snaps if hidden_evals.get(s.task_id, {}).get("att0_hidden_resolved"))
    att0_resolved_all = d2_resolved + d1_att0_resolved

    task_arm_draws: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["decision_point"] == "D1":
            task_arm_draws[r["task_id"]][r["action"]].append(1.0 if r["hidden_resolved"] else 0.0)
    d1_tids = sorted(task_arm_draws.keys())
    task_score = {t: {a: sum(v) / len(v) for a, v in task_arm_draws[t].items()} for t in d1_tids}

    arm_stats: dict[str, dict[str, Any]] = {}
    for arm in D1_ARMS:
        arows = [r for r in rows if r["decision_point"] == "D1" and r["action"] == arm]
        n_draws = len(arows)
        hid_draws = sum(1 for r in arows if r["hidden_resolved"])
        vis_draws = sum(1 for r in arows if r["visible_pass"])
        vis_fp = sum(1 for r in arows if r["visible_pass"] and not r["hidden_resolved"])
        retry_usd = sum(float(r.get("usd") or 0.0) for r in arows)
        retry_in = sum(sum(v["input"] for v in (r.get("tokens_by_model") or {}).values()) for r in arows)
        retry_out = sum(sum(v["output"] for v in (r.get("tokens_by_model") or {}).values()) for r in arows)
        slice_toks = [
            int(((r.get("extra_meta") or {}).get("evidence_pack_meta") or {}).get("est_tokens", 0))
            for r in arows
            if ((r.get("extra_meta") or {}).get("evidence_pack_meta") or {}).get("est_tokens") is not None
        ]
        fc = Counter()
        for r in arows:
            for c in ((r.get("extra_meta") or {}).get("failure_categories") or []):
                fc[c] += 1
        task_mean = sum(task_score[t][arm] for t in d1_tids) / n_d1 if n_d1 else 0.0
        oracle_k = sum(1 for t in d1_tids if any(v > 0 for v in task_arm_draws[t][arm])) / n_d1 if n_d1 else 0.0
        # Deployment 1x E2E across all 30 tasks (including search + att0 + 1 retry draw on D1)
        per_run_retry_usd = 0.0 if arm == "A_STOP_keep_att0" else retry_usd / 3.0
        per_run_retry_in = 0.0 if arm == "A_STOP_keep_att0" else retry_in / 3.0
        per_run_retry_out = 0.0 if arm == "A_STOP_keep_att0" else retry_out / 3.0
        e2e_resolve = (d2_resolved + task_mean * n_d1) / n_total if n_total else 0.0
        e2e_usd_mean = (att0_usd_total + per_run_retry_usd) / n_total if n_total else 0.0
        e2e_in_mean = (att0_in_total + per_run_retry_in) / n_total if n_total else 0.0
        e2e_out_mean = (att0_out_total + per_run_retry_out) / n_total if n_total else 0.0

        # Descriptive hit/miss breakdown
        hit_tids = [t for t in d1_tids if hidden_evals.get(t, {}).get("target_file_hit")]
        miss_tids = [t for t in d1_tids if not hidden_evals.get(t, {}).get("target_file_hit")]
        hit_rate = sum(task_score[t][arm] for t in hit_tids) / len(hit_tids) if hit_tids else 0.0
        miss_rate = sum(task_score[t][arm] for t in miss_tids) / len(miss_tids) if miss_tids else 0.0

        arm_stats[arm] = {
            "n_d1_tasks": n_d1,
            "n_draws": n_draws,
            "hidden_draws": hid_draws,
            "task_mean_rate": round(task_mean, 6),
            "oracle_pass_at_k": round(oracle_k, 6),
            "visible_pass_draws": vis_draws,
            "visible_false_pass_draws": vis_fp,
            "retry_usd_total": round(retry_usd, 6),
            "mean_slice_tokens": round(statistics.mean(slice_toks), 1) if slice_toks else 0.0,
            "median_slice_tokens": round(statistics.median(slice_toks), 1) if slice_toks else 0.0,
            "e2e_resolve_rate": round(e2e_resolve, 6),
            "e2e_mean_1x_usd": round(e2e_usd_mean, 6),
            "e2e_mean_1x_in_tokens": round(e2e_in_mean, 1),
            "e2e_mean_1x_out_tokens": round(e2e_out_mean, 1),
            "usd_per_fix": round(e2e_usd_mean / e2e_resolve, 6) if e2e_resolve > 0 else None,
            "loc_hit_d1_rate": round(hit_rate, 6),
            "loc_miss_d1_rate": round(miss_rate, 6),
            "failure_categories": dict(fc),
        }

    contrasts: dict[str, dict[str, Any]] = {}
    for label, a, b in (
        ("A3v3_vs_A0", "A3v3_scope_complete_stack", "A0_cheap_stack"),
        ("A3v3_vs_A2", "A3v3_scope_complete_stack", "A2_cheap_lexical"),
        ("A3v3_vs_A_STOP", "A3v3_scope_complete_stack", "A_STOP_keep_att0"),
        ("A2_vs_A0", "A2_cheap_lexical", "A0_cheap_stack"),
        ("A0_vs_A_STOP", "A0_cheap_stack", "A_STOP_keep_att0"),
    ):
        diffs = [task_score[t][a] - task_score[t][b] for t in d1_tids]
        m = len(diffs)
        mean_d = sum(diffs) / m if m else 0.0
        p1 = exact_sign_flip_p(diffs, alternative="greater")
        p2 = exact_sign_flip_p(diffs, alternative="two-sided")
        ci95 = cluster_bca_ci(diffs)
        contrasts[label] = {
            "arm_a": a,
            "arm_b": b,
            "m": m,
            "mean_diff": round(mean_d, 6),
            "p_one_sided_gt0": round(p1, 4),
            "p_two_sided": round(p2, 4),
            "ci95": [round(ci95[0], 6), round(ci95[1], 6)],
            "n_discordant": sum(1 for d in diffs if abs(d) > 1e-9),
        }

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "role": "exploratory_auxiliary_zero_prior_slice_non_confirmatory",
        "n_total": n_total,
        "n_d1": n_d1,
        "n_d2": n_d2,
        "localization": {
            "target_file_hit_all": loc_hits_all,
            "target_file_miss_all": loc_miss_all,
            "search_empty_all": loc_empty_all,
            "target_file_hit_rate_all": round(loc_hits_all / n_total, 4) if n_total else 0.0,
            "target_file_hit_d1": loc_hits_d1,
            "target_file_miss_d1": n_d1 - loc_hits_d1,
            "target_file_hit_d2": loc_hits_d2,
        },
        "att0_confusion": {
            "TP": d2_resolved,
            "FP": n_d2 - d2_resolved,
            "FN": d1_att0_resolved,
            "TN": n_d1 - d1_att0_resolved,
            "att0_hidden_resolve_rate": round(att0_resolved_all / n_total, 4) if n_total else 0.0,
            "FDP": round((n_d2 - d2_resolved) / n_d2, 4) if n_d2 else 0.0,
            "FOR": round(d1_att0_resolved / n_d1, 4) if n_d1 else 0.0,
        },
        "cost_totals": {
            "att0_including_search_usd": round(att0_usd_total, 6),
            "att0_including_search_in_tokens": att0_in_total,
            "att0_including_search_out_tokens": att0_out_total,
            "retry_all_draws_usd": round(retry_usd_total, 6),
            "grand_total_usd": round(att0_usd_total + retry_usd_total, 6),
        },
        "arms": arm_stats,
        "contrasts": contrasts,
        "harvest_errors": harvest_errors,
        "replay_errors": replay_errors,
    }

    md = [
        "# Stage 3 §4.2.4 Auxiliary 30-Task Zero-Prior (`repo_search`) Report",
        "",
        "> **Protocol**: [stage3_aux_reposearch_protocol.md](../../plans/stage3_aux_reposearch_protocol.md) (`seed = 20261205`, blind stratified sample: `requests=1, astropy=4, sqlfluff=8, sympy=17`)  ",
        "> **Status & Interpretation Discipline**: **Exploratory secondary check ONLY** — does **NOT** reopen or overrule the sealed Confirm-196 primary verdict (`PRACTICAL_SUPERIORITY_RULED_OUT`). At `N = 30`, any ordering difference is a descriptive lead, and a null difference is not evidence of transfer equivalence.  ",
        f"> **Shared Localization Guarantee**: All D1 arms replayed from the byte-identical frozen `repo_search` `Att0Snapshot`. **All localization failures are retained in every denominator.**  ",
        f"> **Total DashScope API Cost (Search + `att0` + All Retries)**: `${summary['cost_totals']['grand_total_usd']:.4f}` USD (`att0` incl. `repo_search`: `${att0_usd_total:.4f}`, `att0` tokens = `{att0_in_total:,}` in / `{att0_out_total:,}` out; retries: `${retry_usd_total:.4f}`; `errors = {len(harvest_errors) + len(replay_errors)}`).",
        "",
        "## 1. Zero-Prior Localization & Frozen `att0` Audit (`N = 30`)",
        "",
        f"- **Target File Hit Rate (`repo_search`)**: **`{loc_hits_all}/{n_total}` (`{loc_hits_all/n_total*100:.1f}%`)** | Localization Misses (kept in denominator): **`{loc_miss_all}/{n_total}` (`{loc_miss_all/n_total*100:.1f}%`)** (empty candidate list: `{loc_empty_all}/{n_total}`).",
        f"- **Decision Split**: `D1 (att0_failed) = {n_d1}` (`loc_hit = {loc_hits_d1}/{n_d1}`, `loc_miss = {n_d1 - loc_hits_d1}/{n_d1}`) | `D2 (internal_pass) = {n_d2}` (`loc_hit = {loc_hits_d2}/{n_d2}`).",
        f"- **Frozen `att0` Confusion (`N = 30`)**: `TP = {d2_resolved}`, `FP = {n_d2 - d2_resolved}`, `FN = {d1_att0_resolved}`, `TN = {n_d1 - d1_att0_resolved}` | `att0` hidden resolve = **`{att0_resolved_all}/{n_total}` (`{att0_resolved_all/n_total*100:.1f}%`)** | **FDP** = `{(n_d2 - d2_resolved)/n_d2*100 if n_d2 else 0:.1f}%` | **FOR** = `{d1_att0_resolved/n_d1*100 if n_d1 else 0:.1f}%`.",
        "",
        "## 2. Unconditional Paired D1 & All-30 E2E Outcomes (Localization Failures Included in Denominator)",
        "",
        "| Arm (`D1`, `m = " + str(n_d1) + "` tasks) | Unconditional D1 Mean (`draws`) | `oracle@3` | Loc-Hit D1 (`n=" + str(loc_hits_d1) + "`) | Loc-Miss D1 (`n=" + str(n_d1 - loc_hits_d1) + "`) | Mean Slice Tok | Empty Patches | All-30 E2E Resolve | Mean 1× Total Tokens (In/Out incl. Search) | Mean 1× Total USD (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in D1_ARMS:
        st = arm_stats[arm]
        upf = f"${st['usd_per_fix']:.5f}" if st["usd_per_fix"] is not None else "n/a"
        ep = st["failure_categories"].get("empty_patch", 0)
        md.append(
            f"| `{arm}` | **`{st['task_mean_rate']*100:.2f}%`** (`{st['hidden_draws']}/{st['n_draws']}`) | "
            f"`{st['oracle_pass_at_k']*100:.1f}%` | `{st['loc_hit_d1_rate']*100:.1f}%` | `{st['loc_miss_d1_rate']*100:.1f}%` | "
            f"`{st['mean_slice_tokens']:.0f}` | `{ep}/{st['n_draws']}` | **`{st['e2e_resolve_rate']*100:.2f}%`** | "
            f"`{st['e2e_mean_1x_in_tokens']:.0f} / {st['e2e_mean_1x_out_tokens']:.0f}` | "
            f"`${st['e2e_mean_1x_usd']:.5f}` (`{upf}`) |"
        )

    md.extend(
        [
            "",
            "## 3. Paired Task-Level Contrasts (Descriptive Only, `m = " + str(n_d1) + "` D1 Tasks)",
            "",
            "| Contrast | `m` | Discordant Tasks | Mean Paired Δ | One-Sided `p` | Two-Sided `p` | BCa 95% CI |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
    )
    for label, c in contrasts.items():
        md.append(
            f"| `{label}` | {c['m']} | {c['n_discordant']} | **`{c['mean_diff']*100:+.2f} pp`** | "
            f"`{c['p_one_sided_gt0']:.4f}` | `{c['p_two_sided']:.4f}` | "
            f"`[{c['ci95'][0]*100:+.1f}, {c['ci95'][1]*100:+.1f}] pp` |"
        )
    return summary, "\n".join(md) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 §4.2.4 Auxiliary 30-Task Zero-Prior Transfer Slice")
    parser.add_argument("--k-samples", type=int, default=3)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--token-cap", type=int, default=1200)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--out-dir", type=str, default=str(OUT_DIR))
    args = parser.parse_args()

    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()
    probe = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(probe)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    wf = load_frozen_evolved_tester_workflow()
    f2p = build_f2p_evaluator_with_confirm(timeout_sec=args.timeout_sec)
    task_ids = select_blind_30_tasks(f2p)
    (out_dir / "selected_30_tasks.json").write_text(
        json.dumps({"seed": SAMPLE_SEED, "quotas": QUOTAS, "task_ids": task_ids}, indent=2) + "\n",
        encoding="utf-8",
    )

    t0 = time.perf_counter()
    snaps, hidden_evals, h_errs = harvest_reposearch_snapshots(
        f2p=f2p, wf=wf, task_ids=task_ids, out_dir=out_dir
    )
    rows, r_errs = replay_reposearch_branches(
        f2p=f2p,
        wf=wf,
        snaps=snaps,
        hidden_evals=hidden_evals,
        out_dir=out_dir,
        k_samples=args.k_samples,
        temperature=args.temperature,
        token_cap=args.token_cap,
    )
    summary, md_text = build_aux_report(
        snaps=snaps,
        hidden_evals=hidden_evals,
        rows=rows,
        harvest_errors=h_errs,
        replay_errors=r_errs,
    )
    summary["elapsed_wall_s"] = round(time.perf_counter() - t0, 2)
    (out_dir / "aux_reposearch_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / "aux_reposearch_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (REPORT_DIR / "AUX_REPOSEARCH_REPORT.md").write_text(md_text, encoding="utf-8")
    print(f"\n[AUX-DONE] wall={summary['elapsed_wall_s']}s | grand_usd=${summary['cost_totals']['grand_total_usd']:.5f} | errors={len(h_errs)+len(r_errs)}", flush=True)
    print(md_text, flush=True)


if __name__ == "__main__":
    main()
