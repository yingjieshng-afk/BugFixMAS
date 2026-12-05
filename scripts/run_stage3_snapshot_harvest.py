#!/usr/bin/env python3
"""Stage 3 M2a: Harvest frozen post-att0 snapshots across the Dev-99 task pool.

Hard invariants:
1. Verifies src/interfaces/schema.py SHA-256 unchanged.
2. Enforces DashScope-only endpoint (OPENAI_API_KEY); refuses any GPT Advisor relay.
3. Never touches outputs/phase5_eval_cache.json; outputs strictly under outputs/stage3_A_snapshots/.
4. Separates pure Att0Snapshot records (zero hidden test labels) from independent hidden-test
   evaluation records (dev99_att0_hidden_eval.jsonl), preserving strict information-flow isolation.
5. Partitions concurrency strictly 1 worker per repository (astropy / requests / sqlfluff / sympy)
   to achieve ~3-4x speedup with zero .git/worktrees lock contention.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import assert_schema_contract_integrity
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.cross_repo_native_historical_tasks import NATIVE_HIST_HOLDOUT_15_IDS
from src.dataset.f2p_patch_evaluator import (
    DEFAULT_F2P_TASKS,
    EXTENDED_STRATIFIED_24_TASKS,
    SWEBENCH_HISTORICAL_TASKS,
)
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HISTORICAL_55_TASKS,
    NATIVE_HOLDOUT_EXT20_TASKS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.att0_snapshot import (
    Att0Snapshot,
    load_snapshots_jsonl,
    sha256_text,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "stage3_A_snapshots"
B_MIRROR_DIR = Path("/home/eternity/swe_bench_b/stage3_b_work/inputs/outputs/stage3_A_snapshots")

ORIG15_SET = frozenset(NATIVE_HIST_HOLDOUT_15_IDS)
EXT20_SET = frozenset(NATIVE_HOLDOUT_EXT20_TASKS.keys())
TRAIN20_SET = frozenset(SWEBENCH_HISTORICAL_TASKS.keys())
NATIVE55_SET = frozenset(NATIVE_HISTORICAL_55_TASKS.keys())
SYNTH44_SET = frozenset(DEFAULT_F2P_TASKS.keys()) | frozenset(EXTENDED_STRATIFIED_24_TASKS.keys())


def assert_dashscope_only_channel(client: LLMClient) -> None:
    base = (getattr(client, "base_url", "") or "").lower()
    if "kitool" in base or "gpt_advisor" in base:
        raise RuntimeError(f"BLOCKED: Experimental runner MUST NOT use GPT Advisor relay ({base})")
    if "dashscope.aliyuncs.com" not in base:
        raise RuntimeError(f"BLOCKED: Experimental runner requires DashScope endpoint, got {base!r}")
    if not (getattr(client, "api_key", "") or "").strip():
        raise RuntimeError("BLOCKED: Missing DashScope OPENAI_API_KEY")


def task_pool_label(task_id: str) -> str:
    if task_id in ORIG15_SET:
        return "native_orig15"
    if task_id in EXT20_SET:
        return "native_ext20"
    if task_id in TRAIN20_SET:
        return "native_train20"
    if task_id in SYNTH44_SET:
        return "synthetic_44"
    return "other"


def _load_hidden_evals(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        row = json.loads(s)
        tid = str(row.get("task_id", ""))
        if tid:
            out[tid] = row
    return out


def summarize_harvest(
    snapshots: list[Att0Snapshot],
    hidden_evals: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    by_repo: dict[str, dict[str, Any]] = {}
    by_pool: dict[str, dict[str, Any]] = {}
    stage_counts: Counter[str] = Counter()
    total_usd = 0.0

    for snap in snapshots:
        ev = hidden_evals.get(snap.task_id, {})
        hidden_ok = bool(ev.get("att0_hidden_resolved", False))
        pool = task_pool_label(snap.task_id)
        stage_counts[snap.att0_stage] += 1
        total_usd += float(snap.att0_usd or 0.0)

        for bucket_map, key in ((by_repo, snap.repo), (by_pool, pool)):
            b = bucket_map.setdefault(
                key,
                {
                    "n": 0,
                    "att0_failed": 0,
                    "internal_pass": 0,
                    "internal_pass_hidden_resolved": 0,
                    "internal_false_pass": 0,
                    "internal_false_pass_degenerate": 0,
                    "internal_false_pass_non_degenerate": 0,
                    "att0_hidden_resolved": 0,
                    "repro_valid": 0,
                    "regression_degenerate": 0,
                    "usd": 0.0,
                },
            )
            b["n"] += 1
            b["usd"] = round(b["usd"] + float(snap.att0_usd or 0.0), 6)
            if snap.repro_valid:
                b["repro_valid"] += 1
            if snap.regression_degenerate:
                b["regression_degenerate"] += 1
            if hidden_ok:
                b["att0_hidden_resolved"] += 1
            if snap.att0_failed:
                b["att0_failed"] += 1
            else:
                b["internal_pass"] += 1
                if hidden_ok:
                    b["internal_pass_hidden_resolved"] += 1
                else:
                    b["internal_false_pass"] += 1
                    if snap.regression_degenerate:
                        b["internal_false_pass_degenerate"] += 1
                    else:
                        b["internal_false_pass_non_degenerate"] += 1

    # Add false-pass rates
    for bucket_map in (by_repo, by_pool):
        for b in bucket_map.values():
            ip = b["internal_pass"]
            b["internal_false_pass_rate"] = round(b["internal_false_pass"] / ip, 4) if ip else 0.0
            b["att0_hidden_resolve_rate"] = round(b["att0_hidden_resolved"] / b["n"], 4) if b["n"] else 0.0

    # Native-55 specific false-pass breakdown by repo
    native_by_repo: dict[str, dict[str, Any]] = {}
    for snap in snapshots:
        if snap.task_id not in NATIVE55_SET:
            continue
        ev = hidden_evals.get(snap.task_id, {})
        hidden_ok = bool(ev.get("att0_hidden_resolved", False))
        b = native_by_repo.setdefault(
            snap.repo,
            {
                "n": 0,
                "att0_failed": 0,
                "internal_pass": 0,
                "internal_false_pass": 0,
                "internal_false_pass_degenerate": 0,
                "internal_false_pass_non_degenerate": 0,
                "att0_hidden_resolved": 0,
                "repro_valid": 0,
                "regression_degenerate": 0,
            },
        )
        b["n"] += 1
        if snap.repro_valid:
            b["repro_valid"] += 1
        if snap.regression_degenerate:
            b["regression_degenerate"] += 1
        if hidden_ok:
            b["att0_hidden_resolved"] += 1
        if snap.att0_failed:
            b["att0_failed"] += 1
        else:
            b["internal_pass"] += 1
            if not hidden_ok:
                b["internal_false_pass"] += 1
                if snap.regression_degenerate:
                    b["internal_false_pass_degenerate"] += 1
                else:
                    b["internal_false_pass_non_degenerate"] += 1
    for b in native_by_repo.values():
        ip = b["internal_pass"]
        b["internal_false_pass_rate"] = round(b["internal_false_pass"] / ip, 4) if ip else 0.0

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_snapshots": len(snapshots),
        "total_usd": round(total_usd, 6),
        "stage_counts": dict(stage_counts),
        "by_repo_all": by_repo,
        "by_pool": by_pool,
        "native55_by_repo": native_by_repo,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Harvest Dev-99 or sealed Confirm att0 snapshots (DashScope only)")
    parser.add_argument("--dataset", choices=("dev99", "confirm"), default="dev99")
    parser.add_argument("--pool", choices=("native55", "dev99"), default="dev99")
    parser.add_argument("--sample-idx", type=int, default=0)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--out-dir", type=str, default="")
    parser.add_argument("--no-strip-prefix", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="Optional cap for smoke testing")
    args = parser.parse_args()

    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()

    client = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(client)

    wf = load_frozen_evolved_tester_workflow()
    if args.dataset == "confirm":
        from src.dataset.native_mined_confirm_tasks import (  # type: ignore
            NATIVE_MINED_CONFIRM_IDS,
            build_f2p_evaluator_with_confirm,
        )
        f2p = build_f2p_evaluator_with_confirm(timeout_sec=args.timeout_sec)
        all_tids = list(NATIVE_MINED_CONFIRM_IDS)
        file_prefix = "confirm"
        out_dir = Path(args.out_dir) if args.out_dir else (PROJECT_ROOT / "outputs" / "stage3_confirm")
        mirror_dir = Path("/home/eternity/swe_bench_b/stage3_b_work/inputs/outputs/stage3_confirm")
    else:
        f2p = build_f2p_evaluator_with_native_55(timeout_sec=args.timeout_sec)
        if args.pool == "native55":
            all_tids = list(NATIVE_HISTORICAL_55_TASKS.keys())
        else:
            native_list = [tid for tid in f2p.tasks if tid in NATIVE55_SET]
            synth_list = [tid for tid in f2p.tasks if tid not in NATIVE55_SET]
            all_tids = native_list + synth_list
        file_prefix = args.pool
        out_dir = Path(args.out_dir) if args.out_dir else OUT_DIR
        mirror_dir = B_MIRROR_DIR

    if args.limit > 0:
        all_tids = all_tids[: args.limit]

    out_dir.mkdir(parents=True, exist_ok=True)
    snap_path = out_dir / f"{file_prefix}_att0_snapshots.jsonl"
    eval_path = out_dir / f"{file_prefix}_att0_hidden_eval.jsonl"
    summary_path = out_dir / f"{file_prefix}_harvest_summary.json"

    existing_snaps = {
        s.task_id: s
        for s in load_snapshots_jsonl(snap_path)
        if (s.att0_in_tokens > 0 or s.att0_out_tokens > 0)
    }
    existing_evals = _load_hidden_evals(eval_path)
    done_tids = set(existing_snaps.keys()) & set(existing_evals.keys())
    pending_tids = [tid for tid in all_tids if tid not in done_tids]

    print(
        f"[HARVEST] wf={wf.workflow_id} pool={args.pool} total={len(all_tids)} "
        f"resumed={len(done_tids)} pending={len(pending_tids)} base={client.base_url}",
        flush=True,
    )

    write_lock = threading.Lock()
    by_repo_queues: dict[str, list[str]] = defaultdict(list)
    for tid in pending_tids:
        by_repo_queues[f2p.tasks[tid].repo_name].append(tid)

    t_start = time.perf_counter()
    completed_count = len(done_tids)
    errors: list[str] = []

    def _run_repo_queue(repo_name: str, tids: list[str]) -> None:
        nonlocal completed_count
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)
        for tid in tids:
            captured: list[Att0Snapshot] = []
            ev = MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=local_client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="oracle_window",
                strip_synthetic_path_prefix=(not args.no_strip_prefix),
                att0_snapshot_sink=captured.append,
                stop_after_att0=True,
                snapshot_sample_idx=args.sample_idx,
            )
            results = ev.evaluate(wf, [tid])
            res = results[0]
            if not captured:
                err_msg = f"[WARN] {tid}: no snapshot captured (evidence={res.failure_evidence})"
                print(err_msg, flush=True)
                with write_lock:
                    errors.append(err_msg)
                continue
            snap = captured[0]
            if snap.att0_in_tokens <= 0 and snap.att0_out_tokens <= 0:
                err_msg = f"[WARN] {tid}: zero tokens (API error), not checkpointing"
                print(err_msg, flush=True)
                with write_lock:
                    errors.append(err_msg)
                continue
            eval_row = {
                "snapshot_id": snap.snapshot_id,
                "task_id": snap.task_id,
                "repo": snap.repo,
                "pool": "confirm_sealed" if args.dataset == "confirm" else task_pool_label(snap.task_id),
                "is_native_hidden": True if args.dataset == "confirm" else (snap.task_id in NATIVE55_SET),
                "att0_stage": snap.att0_stage,
                "att0_failed": snap.att0_failed,
                "repro_valid": snap.repro_valid,
                "repro_status_on_buggy": snap.repro_status_on_buggy,
                "regression_degenerate": snap.regression_degenerate,
                "n_regression_files": snap.n_regression_files,
                "att0_hidden_resolved": bool(res.resolved),
                "att0_patch_sha": sha256_text(snap.att0_patch),
                "att0_usd": snap.att0_usd,
                "att0_wall_s": snap.att0_wall_s,
                "failure_categories": [
                    str(getattr(e, "category", e)) for e in (res.failure_evidence or [])
                ],
            }
            with write_lock:
                existing_snaps[snap.task_id] = snap
                existing_evals[snap.task_id] = eval_row
                with snap_path.open("a", encoding="utf-8") as fh:
                    fh.write(snap.to_json_line() + "\n")
                with eval_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(eval_row, ensure_ascii=False, sort_keys=True) + "\n")
                completed_count += 1
                fp_tag = " [FALSE_PASS!]" if (not snap.att0_failed and not res.resolved) else ""
                print(
                    f"[{completed_count}/{len(all_tids)}] {repo_name} | {tid} | "
                    f"stage={snap.att0_stage} repro_valid={snap.repro_valid} "
                    f"reg_deg={snap.regression_degenerate} hidden={res.resolved} "
                    f"usd=${snap.att0_usd:.5f} ({snap.att0_wall_s:.1f}s){fp_tag}",
                    flush=True,
                )

    if by_repo_queues:
        with ThreadPoolExecutor(max_workers=len(by_repo_queues)) as pool_ex:
            futs = [
                pool_ex.submit(_run_repo_queue, repo, tids)
                for repo, tids in sorted(by_repo_queues.items())
            ]
            for fut in as_completed(futs):
                fut.result()

    # Deduplicate/canonicalize outputs in deterministic task order
    ordered_snaps = [existing_snaps[tid] for tid in all_tids if tid in existing_snaps]
    ordered_evals = [existing_evals[tid] for tid in all_tids if tid in existing_evals]
    with snap_path.open("w", encoding="utf-8") as fh:
        for s in ordered_snaps:
            fh.write(s.to_json_line() + "\n")
    with eval_path.open("w", encoding="utf-8") as fh:
        for row in ordered_evals:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    summary = summarize_harvest(ordered_snaps, existing_evals)
    summary["elapsed_wall_s"] = round(time.perf_counter() - t_start, 2)
    summary["errors"] = errors
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Mirror pure Att0Snapshot JSONL + aggregate summary for Account B (skip on smoke --limit runs)
    if args.limit == 0 and mirror_dir.parent.exists():
        mirror_dir.mkdir(parents=True, exist_ok=True)
        (mirror_dir / snap_path.name).write_text(snap_path.read_text(encoding="utf-8"), encoding="utf-8")
        (mirror_dir / eval_path.name).write_text(eval_path.read_text(encoding="utf-8"), encoding="utf-8")
        (mirror_dir / summary_path.name).write_text(summary_path.read_text(encoding="utf-8"), encoding="utf-8")

    print(
        f"\n[DONE] Harvested {len(ordered_snaps)}/{len(all_tids)} snapshots | "
        f"USD=${summary['total_usd']:.5f} | wall={summary['elapsed_wall_s']}s | errors={len(errors)}",
        flush=True,
    )
    print(
        json.dumps(
            summary["by_repo_all"] if args.dataset == "confirm" else summary["native55_by_repo"],
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
