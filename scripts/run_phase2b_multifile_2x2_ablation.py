#!/usr/bin/env python3
"""Phase 2B Runner & G3 Auditor: Budgeted 2x2 Paired Multi-File Ablation (A/B/C/D + Diagnostic Arm O).

Strictly enforces DACHUANG_PREREGISTRATION_V1.json:
- Single provider & model locked: DashScope OPENAI_API_KEY / deepseek-v4.1-flash (NEVER GPT advisor key)
- Read-only / writable root isolation: writes ONLY to outputs_dachuang/phase2b_multifile_2x2 & docs/results/dachuang_phase2b_multifile_2x2
- Mode 1 (`--mode calibrate_pilot`): 3 fixed Dev tasks (MultiFile-Local-33) x 4 arms = 12 runs, hard fuse $0.25
- Mode 2 (`--mode test_batch`): Pre-registered locked N=30 tasks from MultiFile-Verified-Clean-46 (seed 20261222)
  x 4 deployable arms (120 runs) + strictly segregated Diagnostic Arm O on fixed N=15 (15 runs) = 135 runs,
  hard atomic ledger fuse <= $3.00 total, zero optional stopping, idempotent resume, official Docker grading.
- Emits 4-Layer Diagnostic Funnel (L1 File Recall -> L2 Dep Precision -> L3 Joint Edit Coverage -> L4 Resolve/Regression/Cost).
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.billing_ledger import BillingLedger
from src.evaluation.cross_file_ast_context_v2 import MultiFile2x2Controller
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.docker_interactive_runner import (
    DEFAULT_IMAGE_NAMESPACE,
    DockerRepairSession,
    DockerTestbedContainer,
    LocalizationResult,
    SWEBenchPublicTask,
    ensure_instance_image,
    localize_zero_oracle,
    remove_instance_images,
    run_official_swebench_batch_eval,
)
from src.evaluation.interactive_repair_agent import run_interactive_repair
from src.evaluation.swebench_docker_harness import export_predictions_jsonl
from src.evolution.router_v4 import assert_not_in_readonly_root

READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
LOCAL_REPOS_ROOT = Path("<BASE_REPO>/dataset/repos")
PREREG_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2"
DOCS_RESULT_DIR = REPO_ROOT / "docs/results/dachuang_phase2b_multifile_2x2"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"

DEPLOYABLE_ARMS = [
    ("Arm_A_Base", False, False),
    ("Arm_B_ASTv2", True, False),
    ("Arm_C_DynamicEdit", False, True),
    ("Arm_D_Full", True, True),
]
DIAGNOSTIC_ARM_O = ("Arm_O_DiagnosticOracle", True, True)
MODEL_ID = "deepseek-v4.1-flash"
_TEST_PATH_RE = re.compile(r"(^|/)tests?(/|_)|_test\.py$|test_[^/]+\.py$|conftest\.py$", re.I)


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        # Strictly load ONLY regular experiment channel variables
        if k in ("OPENAI_API_KEY", "OPENAI_BASE_URL") and k not in os.environ:
            os.environ[k] = v


def _exact_mcnemar(a: Sequence[bool], b: Sequence[bool]) -> Dict[str, Any]:
    n11 = n10 = n01 = n00 = 0
    for x, y in zip(a, b):
        if x and y:
            n11 += 1
        elif x and not y:
            n10 += 1
        elif not x and y:
            n01 += 1
        else:
            n00 += 1
    m = n10 + n01
    p = 1.0 if m == 0 else min(1.0, 2.0 * sum(math.comb(m, i) for i in range(min(n10, n01) + 1)) / (2.0 ** m))
    return {
        "n": len(a),
        "n11": n11,
        "n10_a_only": n10,
        "n01_b_only": n01,
        "n00": n00,
        "delta_pp": round(100.0 * (n10 - n01) / max(1, len(a)), 2),
        "p_value": round(p, 6),
    }


def _extract_edited_prod_files(patch_diff: str) -> List[str]:
    files = []
    for line in (patch_diff or "").splitlines():
        if line.startswith("+++ b/"):
            p = line[6:].strip()
            if p.endswith(".py") and not _TEST_PATH_RE.search(p) and p not in files:
                files.append(p)
    return files


def read_ledger_totals(ledger_path: Path) -> Tuple[float, float, int]:
    """Atomically read cumulative billed_usd, raw_usd, and call count from ledger JSONL."""
    if not ledger_path.exists():
        return 0.0, 0.0, 0
    tot_b = tot_r = 0.0
    calls = 0
    for line in ledger_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        tot_b += float(r.get("billed_usd") or 0.0)
        tot_r += float(r.get("raw_usd") or 0.0)
        calls += 1
    return tot_b, tot_r, calls


def ensure_verified_eval_dataset(out_dir: Path, needed_ids: Set[str]) -> Tuple[Path, Dict[str, Dict[str, Any]]]:
    """Export official SWE-bench_Verified subset JSON (from local HF parquet) for official Docker grading."""
    eval_path = out_dir / "verified_multifile_eval_subset.json"
    if eval_path.exists():
        rows = json.loads(eval_path.read_text(encoding="utf-8"))
        by_id = {r["instance_id"]: r for r in rows}
        if needed_ids.issubset(by_id.keys()):
            return eval_path, by_id

    import glob
    pq_path = glob.glob(
        str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
    )[0]
    py_pq = "<BASE_REPO>/outputs/swebench_lite_300/external_agentless/.venv/bin/python"
    helper = f"""
import json
import pyarrow.parquet as pq
need = set({sorted(needed_ids)!r})
tbl = pq.read_table({pq_path!r})
rows = [r for r in tbl.to_pylist() if r['instance_id'] in need]
open({str(eval_path)!r}, 'w').write(json.dumps(rows, ensure_ascii=False))
print(f'Exported {{len(rows)}} Verified eval rows')
"""
    proc = subprocess.run([py_pq, "-c", helper], capture_output=True, text=True, timeout=60, check=True)
    print(f"[Phase 2B] {proc.stdout.strip()}", flush=True)
    rows = json.loads(eval_path.read_text(encoding="utf-8"))
    return eval_path, {r["instance_id"]: r for r in rows}


def run_calibration_pilot(api_key: str, base_url: str, max_usd: float = 0.25) -> Dict[str, Any]:
    """3-task Dev calibration micro-pilot on MultiFile-Local-33 (3x4=12 runs, hard cap $0.25)."""
    import importlib.util
    mod_path = Path("<BASE_REPO>/src/dataset/native_mined_confirm_tasks.py")
    spec_obj = importlib.util.spec_from_file_location("_native_mined_confirm_tasks", mod_path)
    assert spec_obj is not None and spec_obj.loader is not None
    mod = importlib.util.module_from_spec(spec_obj)
    sys.modules["_native_mined_confirm_tasks"] = mod
    spec_obj.loader.exec_module(mod)

    from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator

    # Fixed 3 Dev tasks (1 astropy, 1 sqlfluff, 1 sympy) from MultiFile-Local-33
    mf33 = json.loads((REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_local_33_manifest.json").read_text())
    picked = []
    seen_repos = set()
    for t in mf33["tasks"]:
        if t["repo"] not in seen_repos and t["task_id"] in mod.NATIVE_MINED_CONFIRM_TASKS:
            picked.append(t)
            seen_repos.add(t["repo"])
        if len(picked) == 3:
            break

    pilot_dir = OUT_DIR / "calibration_pilot"
    pilot_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = pilot_dir / "billing_ledger.jsonl"
    ckpt_path = pilot_dir / "pilot_checkpoint.jsonl"

    done: Dict[str, Dict[str, Any]] = {}
    if ckpt_path.exists():
        for line in ckpt_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                done[f"{r['arm']}::{r['task_id']}"] = r

    ledger = BillingLedger(ledger_path=ledger_path)
    f2p = F2PPatchEvaluator(repos_dir=str(LOCAL_REPOS_ROOT), timeout_sec=45)
    for t in picked:
        orig = mod.NATIVE_MINED_CONFIRM_TASKS[t["task_id"]]
        f2p.tasks[t["task_id"]] = dataclasses.replace(orig, target_relpath=t["primary_seed_file"], extra_relpaths=())

    stopped_by_fuse = False
    for t in picked:
        tid = t["task_id"]
        gold_files = list(t["prod_files"])
        sec_gold = set(t["secondary_gold_files"])
        spec = f2p.tasks[tid]
        for arm_name, use_ast, use_dyn in DEPLOYABLE_ARMS:
            key = f"{arm_name}::{tid}"
            if key in done:
                continue
            cum_b, cum_r, _ = read_ledger_totals(ledger_path)
            if cum_b >= max_usd:
                print(f"[Pilot FUSE] Reached billed ${cum_b:.4f} >= cap ${max_usd:.4f}; stopping safely.", flush=True)
                stopped_by_fuse = True
                break
            b_before, r_before, _ = read_ledger_totals(ledger_path)
            client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
            ctrl = (
                MultiFile2x2Controller(arm_name=arm_name, enable_ast_v2=use_ast, enable_dynamic_edit_contract=use_dyn)
                if (use_ast or use_dyn)
                else None
            )
            t0 = time.perf_counter()
            res = run_interactive_repair(
                spec=spec,
                f2p=f2p,
                client=client,
                model_id=MODEL_ID,
                model_map={MODEL_ID: MODEL_ID},
                max_steps=14,
                max_wall_s=130.0,
                temperature=0.0,
                give_target_hint=True,
                max_usd_cap=0.025,
                evaluate_hidden=True,
                check_base_regression=True,
                ast_tool_controller=ctrl,
                billing_ledger=ledger,
                billing_phase="phase2b_pilot",
                billing_workflow_id=arm_name,
            )
            b_after, r_after, _ = read_ledger_totals(ledger_path)
            edited = _extract_edited_prod_files(res.patch_diff)
            rec = {
                "arm": arm_name,
                "task_id": tid,
                "repo": t["repo"],
                "resolved": bool(res.resolved),
                "clean_resolved": bool(res.resolved and res.newly_broken_base_tests == 0),
                "n_steps": res.n_steps,
                "stop_reason": res.stop_reason,
                "edited_files": edited,
                "multifile_edited": len(edited) >= 2,
                "sec_gold_edited": len(set(edited) & sec_gold),
                "billed_usd": round(b_after - b_before, 6),
                "raw_usd": round(r_after - r_before, 6),
                "elapsed_sec": round(time.perf_counter() - t0, 2),
                "telemetry": ctrl.telemetry_dict() if ctrl else {},
            }
            with ckpt_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[key] = rec
            print(
                f"  [Pilot] {arm_name:18s} {tid:26s} res={rec['resolved']} mf_edit={rec['multifile_edited']} "
                f"steps={rec['n_steps']:2d} billed=${rec['billed_usd']:.5f} raw=${rec['raw_usd']:.5f}",
                flush=True,
            )
        if stopped_by_fuse:
            break

    cum_b, cum_r, calls = read_ledger_totals(ledger_path)
    by_arm = {}
    for arm_name, _, _ in DEPLOYABLE_ARMS:
        rows = [v for v in done.values() if v["arm"] == arm_name]
        if rows:
            by_arm[arm_name] = {
                "n": len(rows),
                "resolved": sum(1 for r in rows if r["resolved"]),
                "multifile_edited": sum(1 for r in rows if r["multifile_edited"]),
                "mean_billed_usd": round(sum(r["billed_usd"] for r in rows) / len(rows), 6),
                "mean_raw_usd": round(sum(r["raw_usd"] for r in rows) / len(rows), 6),
            }
    mean_b_all = sum(r["billed_usd"] for r in done.values()) / max(1, len(done))
    mean_r_all = sum(r["raw_usd"] for r in done.values()) / max(1, len(done))
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "n_completed_runs": len(done),
        "total_calls": calls,
        "total_billed_usd": round(cum_b, 6),
        "total_raw_usd": round(cum_r, 6),
        "mean_billed_usd_per_run": round(mean_b_all, 6),
        "mean_raw_usd_per_run": round(mean_r_all, 6),
        "projected_135_runs_billed_usd": round(135 * mean_b_all, 4),
        "projected_135_runs_worst_case_raw_usd": round(135 * mean_r_all, 4),
        "fits_within_3usd_hard_cap_billed": (135 * mean_b_all) < 2.75,
        "stopped_by_fuse": stopped_by_fuse,
        "by_arm": by_arm,
    }
    (pilot_dir / "calibration_pilot_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"[Pilot DONE] total_billed=${cum_b:.4f}, mean/run=${mean_b_all:.5f} (raw=${mean_r_all:.5f}) -> proj 135 runs=${135*mean_b_all:.3f} (worst raw=${135*mean_r_all:.3f})", flush=True)
    return report


def run_locked_test_batch(api_key: str, base_url: str, hard_cap_usd: float = 3.00) -> None:
    """Execute pre-registered locked N=30 test batch (4 deployable arms + N=15 diagnostic Arm O) in official Docker."""
    prereg = json.loads(PREREG_PATH.read_text())
    tb = prereg["phase2_multifile_ablation"]["phase2b_locked_design"]["locked_test_batch"]
    ids_30: List[str] = list(tb["ids_30"])
    ids_diag_15: Set[str] = set(tb["ids_diag_15"])
    sha_check = hashlib.sha256(("\n".join(sorted(ids_30)) + "\n").encode()).hexdigest()
    assert sha_check == tb["sha256_newline"], "Preregistration N=30 SHA mismatch!"

    mf50 = json.loads(MF50_PATH.read_text())
    mf50_by_id = {t["instance_id"]: t for t in mf50["tasks"]}

    test_dir = OUT_DIR / "test_batch_30"
    test_dir.mkdir(parents=True, exist_ok=True)
    DOCS_RESULT_DIR.mkdir(parents=True, exist_ok=True)

    eval_dataset_path, eval_rows_by_id = ensure_verified_eval_dataset(test_dir, set(ids_30))
    ledger_path = test_dir / "billing_ledger.jsonl"
    pilot_ledger_path = OUT_DIR / "calibration_pilot/billing_ledger.jsonl"
    gen_ckpt_path = test_dir / "paired_gen_checkpoint.jsonl"
    eval_ckpt_path = test_dir / "official_eval_checkpoint.jsonl"

    gen_done: Dict[str, Dict[str, Any]] = {}
    if gen_ckpt_path.exists():
        for line in gen_ckpt_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                gen_done[f"{r['arm']}::{r['instance_id']}"] = r

    ledger = BillingLedger(ledger_path=ledger_path)

    def _total_phase2b_billed() -> float:
        pb, _, _ = read_ledger_totals(pilot_ledger_path)
        tb_usd, _, _ = read_ledger_totals(ledger_path)
        return pb + tb_usd

    # Keep track of pre-existing images so we never delete user's cached base images, only newly pulled ones
    preexisting_imgs = set(
        subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout.splitlines()
    )

    # Phase 2B-1: Generation inside official SWE-bench Docker containers (zero-oracle localization for A/B/C/D!)
    stopped_by_fuse = False
    for idx, iid in enumerate(ids_30, 1):
        row = eval_rows_by_id[iid]
        gold_prod_files = list(mf50_by_id[iid]["prod_files"])
        arms_for_task = list(DEPLOYABLE_ARMS)
        if iid in ids_diag_15:
            arms_for_task.append(DIAGNOSTIC_ARM_O)

        pending = [a for a in arms_for_task if f"{a[0]}::{iid}" not in gen_done]
        if not pending:
            continue

        cum_total = _total_phase2b_billed()
        if cum_total >= hard_cap_usd:
            print(f"[Phase 2B FUSE] Cumulative billed ${cum_total:.4f} >= hard cap ${hard_cap_usd:.4f}; stopping safely.", flush=True)
            stopped_by_fuse = True
            break

        task = SWEBenchPublicTask(
            instance_id=iid,
            repo=row["repo"],
            base_commit=row["base_commit"],
            version=str(row.get("version", "")),
            problem_statement=str(row["problem_statement"]),
        )
        print(f"[Phase 2B] ({idx}/{len(ids_30)}) {iid} (pending={len(pending)}, cum_billed=${cum_total:.4f})...", flush=True)

        ok_img, img_uri, pull_sec = ensure_instance_image(iid, namespace=DEFAULT_IMAGE_NAMESPACE)
        if not ok_img:
            print(f"  [WARN] Image unavailable for {iid}: {img_uri}", flush=True)
            continue
        pull_sec = round(float(pull_sec), 2)

        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            # Zero-oracle localization ONCE per task shared identically across deployable arms A/B/C/D!
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)

            for arm_name, use_ast, use_dyn in pending:
                cum_total = _total_phase2b_billed()
                if cum_total >= hard_cap_usd:
                    print(f"  [FUSE] Hit hard cap ${cum_total:.4f} >= ${hard_cap_usd:.4f} mid-task; stopping.", flush=True)
                    stopped_by_fuse = True
                    break

                container.reset_host_worktree()
                b_before, r_before, _ = read_ledger_totals(ledger_path)
                is_diag = (arm_name == DIAGNOSTIC_ARM_O[0])
                arm_loc = (
                    LocalizationResult(
                        primary_relpath=gold_prod_files[0],
                        anchor_hint=loc.anchor_hint,
                        top_files=[(f, 100.0, "diagnostic_oracle_scope") for f in gold_prod_files],
                        confidence_margin=1.0,
                        exact_path_mentioned=True,
                        n_prod_files=loc.n_prod_files,
                    )
                    if is_diag
                    else loc
                )
                ctrl = (
                    MultiFile2x2Controller(
                        arm_name=arm_name,
                        enable_ast_v2=use_ast,
                        enable_dynamic_edit_contract=use_dyn,
                        oracle_scope_files=gold_prod_files if is_diag else None,
                    )
                    if (use_ast or use_dyn or is_diag)
                    else None
                )
                client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                t0 = time.perf_counter()
                with DockerRepairSession(
                    container=container,
                    localization=arm_loc,
                    task=task,
                    client=client,
                    model_id=MODEL_ID,
                    model_map={MODEL_ID: MODEL_ID},
                    max_steps=20,
                    max_wall_s=180.0,
                    temperature=0.0,
                    max_usd_cap=0.025,
                    ast_tool_controller=ctrl,
                    billing_ledger=ledger,
                    billing_phase="phase2b_test_30",
                    billing_workflow_id=arm_name,
                    include_regression_guard=True,
                ) as session:
                    session.initialize_fresh()
                    res, _ = session.run_full(evaluate_hidden=False, check_base_regression=False)
                b_after, r_after, _ = read_ledger_totals(ledger_path)
                edited = _extract_edited_prod_files(res.patch_diff)
                gold_set = set(gold_prod_files)
                sec_gold = set(gold_prod_files[1:])
                tel = ctrl.telemetry_dict() if ctrl else {}

                # L1/L2/L3 diagnostics
                turn0_files = list(tel.get("turn0_secondary_files") or [])
                all_loc_files = set([arm_loc.primary_relpath] + [p for p, _, _ in arm_loc.top_files[:3]] + turn0_files)
                rec = {
                    "arm": arm_name,
                    "is_diagnostic_oracle": is_diag,
                    "instance_id": iid,
                    "repo": task.repo,
                    "gold_prod_files": gold_prod_files,
                    "loc_primary": arm_loc.primary_relpath,
                    "turn0_secondary_files": turn0_files,
                    "l1_gold_files_hit": len(all_loc_files & gold_set),
                    "l1_full_gold_covered": gold_set.issubset(all_loc_files),
                    "l2_turn0_edges": int(tel.get("turn0_edges") or 0),
                    "l3_edited_files": edited,
                    "l3_multifile_edited": len(edited) >= 2,
                    "l3_gold_files_edited": len(set(edited) & gold_set),
                    "l3_full_gold_edited": gold_set.issubset(set(edited)),
                    "l3_sec_gold_edited": len(set(edited) & sec_gold),
                    "l3_extra_non_gold_edits": len(set(edited) - gold_set),
                    "patch_nonempty": bool((res.patch_diff or "").strip()),
                    "patch_diff": res.patch_diff,
                    "n_steps": res.n_steps,
                    "stop_reason": res.stop_reason,
                    "billed_usd": round(b_after - b_before, 6),
                    "raw_usd": round(r_after - r_before, 6),
                    "elapsed_sec": round(time.perf_counter() - t0, 2),
                    "pull_sec": pull_sec,
                    "telemetry": tel,
                }
                with gen_ckpt_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                gen_done[f"{arm_name}::{iid}"] = rec
                print(
                    f"    {arm_name:22s}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} "
                    f"edited={len(edited)} (gold={rec['l3_gold_files_edited']}/{len(gold_prod_files)}) "
                    f"billed=${rec['billed_usd']:.5f}",
                    flush=True,
                )

        if stopped_by_fuse:
            break

    # Phase 2B-2: Official SWE-bench Docker Grading for all generated arms!
    eval_done: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt_path.exists():
        for line in eval_ckpt_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                eval_done[f"{r['arm']}::{r['instance_id']}"] = r

    all_arm_names = [a[0] for a in DEPLOYABLE_ARMS] + [DIAGNOSTIC_ARM_O[0]]
    for arm_name in all_arm_names:
        arm_recs = [v for v in gen_done.values() if v["arm"] == arm_name]
        to_eval = [r for r in arm_recs if f"{arm_name}::{r['instance_id']}" not in eval_done]
        if not to_eval:
            continue
        # Empty patches fail immediately without needing Docker grading
        nonempty_preds = []
        for r in to_eval:
            if not r["patch_nonempty"]:
                ev = {
                    "arm": arm_name,
                    "instance_id": r["instance_id"],
                    "resolved": False,
                    "empty_patch": True,
                    "p2p_failed": 0,
                    "f2p_failed": 1,
                }
                with eval_ckpt_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev) + "\n")
                eval_done[f"{arm_name}::{r['instance_id']}"] = ev
            else:
                nonempty_preds.append({
                    "instance_id": r["instance_id"],
                    "model_name_or_path": f"bugfixmas-{arm_name.lower()}",
                    "model_patch": r["patch_diff"],
                })
        if nonempty_preds:
            print(f"[Phase 2B Eval] Official Docker grading {arm_name}: {len(nonempty_preds)} non-empty patches...", flush=True)
            run_id = f"dachuang_p2b_{arm_name.lower()}_{int(time.time())}"
            eval_out = run_official_swebench_batch_eval(
                predictions=nonempty_preds,
                model_name=f"bugfixmas-{arm_name.lower()}",
                run_id=run_id,
                eval_workdir=test_dir / "official_eval",
                dataset_path_or_name=str(eval_dataset_path),
                swebench_python=SWEBENCH_PYTHON,
                namespace=DEFAULT_IMAGE_NAMESPACE,
                max_workers=2,
            )
            eval_map = eval_out.get("per_instance", {})
            for p in nonempty_preds:
                iid = p["instance_id"]
                info = eval_map.get(iid, {})
                ev = {
                    "arm": arm_name,
                    "instance_id": iid,
                    "resolved": bool(info.get("resolved", False)),
                    "empty_patch": False,
                    "patch_applied": bool(info.get("patch_applied", False)),
                    "f2p_passed": int(info.get("f2p_passed", 0) or 0),
                    "f2p_failed": int(info.get("f2p_failed", 0) or 0),
                    "p2p_passed": int(info.get("p2p_passed", 0) or 0),
                    "p2p_failed": int(info.get("p2p_failed", 0) or 0),
                }
                with eval_ckpt_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev) + "\n")
                eval_done[f"{arm_name}::{iid}"] = ev

    # Clean up only newly pulled non-preexisting images after official grading finishes
    post_imgs = set(
        subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout.splitlines()
    )
    newly_pulled = sorted(i for i in (post_imgs - preexisting_imgs) if "sweb" in i)
    if newly_pulled:
        remove_instance_images(newly_pulled)

    # Phase 2B-3: Build 4-Layer Diagnostic Funnel Summary & Report (Arm O strictly segregated!)
    build_phase2b_report(ids_30, sorted(ids_diag_15), gen_done, eval_done, ledger_path, pilot_ledger_path, stopped_by_fuse)


def build_phase2b_report(
    ids_30: Sequence[str],
    ids_diag_15: Sequence[str],
    gen_done: Mapping[str, Dict[str, Any]],
    eval_done: Mapping[str, Dict[str, Any]],
    ledger_path: Path,
    pilot_ledger_path: Path,
    stopped_by_fuse: bool,
) -> None:
    # Restrict deployable comparison to paired tasks completed across ALL 4 deployable arms
    paired_ids = [
        iid for iid in ids_30
        if all(f"{a[0]}::{iid}" in gen_done and f"{a[0]}::{iid}" in eval_done for a in DEPLOYABLE_ARMS)
    ]

    def _agg_arm(arm_name: str, task_ids: Sequence[str]) -> Dict[str, Any]:
        n = len(task_ids)
        if n == 0:
            return {"arm": arm_name, "n": 0}
        g_rows = [gen_done[f"{arm_name}::{i}"] for i in task_ids]
        e_rows = [eval_done[f"{arm_name}::{i}"] for i in task_ids]
        tot_gold = sum(len(g["gold_prod_files"]) for g in g_rows)
        tot_sec = sum(max(0, len(g["gold_prod_files"]) - 1) for g in g_rows)
        n_res = sum(1 for e in e_rows if e["resolved"])
        n_clean = sum(1 for e in e_rows if e["resolved"] and int(e.get("p2p_failed", 0)) == 0)
        tot_b = sum(g["billed_usd"] for g in g_rows)
        tot_r = sum(g["raw_usd"] for g in g_rows)
        return {
            "arm": arm_name,
            "n": n,
            "l1_gold_file_recall": round(sum(g["l1_gold_files_hit"] for g in g_rows) / max(1, tot_gold), 4),
            "l1_full_gold_covered_rate": round(sum(1 for g in g_rows if g["l1_full_gold_covered"]) / n, 4),
            "l2_avg_turn0_edges": round(sum(g["l2_turn0_edges"] for g in g_rows) / n, 2),
            "l3_multifile_edit_count": sum(1 for g in g_rows if g["l3_multifile_edited"]),
            "l3_multifile_edit_rate": round(sum(1 for g in g_rows if g["l3_multifile_edited"]) / n, 4),
            "l3_sec_gold_edit_recall": round(sum(g["l3_sec_gold_edited"] for g in g_rows) / max(1, tot_sec), 4),
            "l3_full_gold_edit_count": sum(1 for g in g_rows if g["l3_full_gold_edited"]),
            "l3_full_gold_edit_rate": round(sum(1 for g in g_rows if g["l3_full_gold_edited"]) / n, 4),
            "l3_avg_extra_edits": round(sum(g["l3_extra_non_gold_edits"] for g in g_rows) / n, 2),
            "l4_resolved": n_res,
            "l4_resolve_rate_pct": round(100.0 * n_res / n, 2),
            "l4_clean_resolved": n_clean,
            "l4_clean_resolve_rate_pct": round(100.0 * n_clean / n, 2),
            "l4_mean_billed_usd": round(tot_b / n, 6),
            "l4_mean_raw_usd": round(tot_r / n, 6),
            "l4_total_billed_usd": round(tot_b, 4),
            "l4_cost_per_fix_billed_usd": round(tot_b / n_res, 6) if n_res > 0 else None,
            "avg_steps": round(sum(g["n_steps"] for g in g_rows) / n, 2),
        }

    deploy_summary = {a[0]: _agg_arm(a[0], paired_ids) for a in DEPLOYABLE_ARMS}
    # Paired McNemar tests on deployable arms
    y_by_arm = {a[0]: [eval_done[f"{a[0]}::{i}"]["resolved"] for i in paired_ids] for a in DEPLOYABLE_ARMS}
    mf_by_arm = {a[0]: [gen_done[f"{a[0]}::{i}"]["l3_full_gold_edited"] for i in paired_ids] for a in DEPLOYABLE_ARMS}
    paired_tests = {
        "D_vs_A_resolved": _exact_mcnemar(y_by_arm["Arm_D_Full"], y_by_arm["Arm_A_Base"]),
        "B_vs_A_resolved": _exact_mcnemar(y_by_arm["Arm_B_ASTv2"], y_by_arm["Arm_A_Base"]),
        "C_vs_A_resolved": _exact_mcnemar(y_by_arm["Arm_C_DynamicEdit"], y_by_arm["Arm_A_Base"]),
        "D_vs_B_resolved": _exact_mcnemar(y_by_arm["Arm_D_Full"], y_by_arm["Arm_B_ASTv2"]),
        "D_vs_A_full_gold_edit": _exact_mcnemar(mf_by_arm["Arm_D_Full"], mf_by_arm["Arm_A_Base"]),
        "C_vs_A_full_gold_edit": _exact_mcnemar(mf_by_arm["Arm_C_DynamicEdit"], mf_by_arm["Arm_A_Base"]),
    }

    # Strictly segregated Diagnostic Arm O summary
    diag_ids_done = [i for i in ids_diag_15 if f"{DIAGNOSTIC_ARM_O[0]}::{i}" in gen_done and f"{DIAGNOSTIC_ARM_O[0]}::{i}" in eval_done]
    diag_o_summary = _agg_arm(DIAGNOSTIC_ARM_O[0], diag_ids_done)
    diag_d_matched = _agg_arm("Arm_D_Full", diag_ids_done)

    pb, pr, pcalls = read_ledger_totals(pilot_ledger_path)
    tb, tr, tcalls = read_ledger_totals(ledger_path)
    schema_sha = hashlib.sha256((REPO_ROOT / "src/interfaces/schema.py").read_bytes()).hexdigest()

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "schema_sha256": schema_sha,
        "provider_model_locked": f"DashScope OPENAI_API_KEY / {MODEL_ID}",
        "locked_n_target": len(ids_30),
        "paired_n_completed": len(paired_ids),
        "stopped_by_budget_fuse": stopped_by_fuse,
        "billing_totals": {
            "pilot_billed_usd": round(pb, 6),
            "test_billed_usd": round(tb, 6),
            "grand_total_billed_usd": round(pb + tb, 6),
            "grand_total_raw_usd": round(pr + tr, 6),
            "total_api_calls": pcalls + tcalls,
        },
        "deployable_2x2_summary": deploy_summary,
        "paired_mcnemar_tests": paired_tests,
        "diagnostic_arm_o_SEGREGATED_UPPER_BOUND": {
            "warning": "DIAGNOSTIC UPPER BOUND ONLY — uses oracle file scope; NEVER mix with deployable arms.",
            "n_completed": len(diag_ids_done),
            "arm_o": diag_o_summary,
            "arm_d_matched_on_same_subset": diag_d_matched,
        },
        "paired_ids": paired_ids,
    }
    json_path = DOCS_RESULT_DIR / "phase2b_multifile_2x2_summary.json"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False))

    # Write Markdown Report
    md = [
        "# 大创 Phase 2B 报告：多文件真实缺陷 2×2 配对消融与四层诊断漏斗（官方 Docker 评测）",
        "",
        f"- **生成时间 (UTC)**：`{summary['generated_at_utc']}`",
        f"- **供应商与模型锁定**：`DashScope OPENAI_API_KEY / {MODEL_ID}`（总计实付 **`${pb+tb:.4f}`**，原价 `${pr+tr:.4f}`，硬熔断触发=`{stopped_by_fuse}`）",
        f"- **配对样本数**：锁定 `MultiFile-Verified-Clean-46` 分层测试批 `N={len(paired_ids)}/{len(ids_30)}`（零中途按效果扩样）",
        "",
        "## 一、可部署 2×2 配对消融四层诊断漏斗（Arm A / B / C / D）",
        "",
        "| 试验臂 | L1 文件召回 | L1 全覆盖 | L3 多文件编辑率 | L3 次要金标编辑召回 | L3 完整多文件编辑 | L3 额外非金标编辑 | **L4 官方修复率** | **L4 零回归修复率** | 单题 `billed` | 单题 `raw` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm_name, _, _ in DEPLOYABLE_ARMS:
        s = deploy_summary[arm_name]
        if s["n"] == 0:
            continue
        md.append(
            f"| `{arm_name}` | `{100*s['l1_gold_file_recall']:.1f}%` | `{100*s['l1_full_gold_covered_rate']:.1f}%` | "
            f"`{s['l3_multifile_edit_count']}/{s['n']}` ({100*s['l3_multifile_edit_rate']:.1f}%) | "
            f"`{100*s['l3_sec_gold_edit_recall']:.1f}%` | `{s['l3_full_gold_edit_count']}/{s['n']}` | `{s['l3_avg_extra_edits']:.2f}` | "
            f"**`{s['l4_resolved']}/{s['n']} ({s['l4_resolve_rate_pct']:.2f}%)`** | `{s['l4_clean_resolved']}/{s['n']} ({s['l4_clean_resolve_rate_pct']:.2f}%)` | "
            f"`${s['l4_mean_billed_usd']:.5f}` | `${s['l4_mean_raw_usd']:.5f}` |"
        )

    md += [
        "",
        "## 二、配对精确 McNemar 检验（可部署 4 臂）",
        "",
    ]
    for k, v in paired_tests.items():
        md.append(f"- `{k}`: `n10:n01 = {v['n10_a_only']}:{v['n01_b_only']}` (`Δ={v['delta_pp']:+.2f} pp`, exact McNemar `p={v['p_value']:.6f}`)")

    md += [
        "",
        "## 三、独立失败层诊断上界（`Arm O` — 严格隔离，严禁与可部署臂混报）",
        "",
        f"- 匹配子集 `N={len(diag_ids_done)}` 上：",
        f"  - `Arm_O_DiagnosticOracle`（已知正确文件范围上界）：L3 完整多文件编辑 `{diag_o_summary.get('l3_full_gold_edit_count', 0)}/{len(diag_ids_done)}`，L4 官方修复 **`{diag_o_summary.get('l4_resolved', 0)}/{len(diag_ids_done)} ({diag_o_summary.get('l4_resolve_rate_pct', 0.0):.2f}%)`**",
        f"  - `Arm_D_Full`（真实零泄漏部署方案，同子集）：L3 完整多文件编辑 `{diag_d_matched.get('l3_full_gold_edit_count', 0)}/{len(diag_ids_done)}`，L4 官方修复 **`{diag_d_matched.get('l4_resolved', 0)}/{len(diag_ids_done)} ({diag_d_matched.get('l4_resolve_rate_pct', 0.0):.2f}%)`**",
    ]
    md_path = DOCS_RESULT_DIR / "PHASE2B_MULTIFILE_2X2_REPORT.md"
    md_path.write_text("\n".join(md) + "\n")

    sha_lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([json_path, md_path])]
    (DOCS_RESULT_DIR / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n")
    print(f"[Phase 2B Report] Saved to {md_path} (grand_total_billed=${pb+tb:.4f})", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["calibrate_pilot", "test_batch"], required=True)
    parser.add_argument("--max-usd", type=float, default=3.00)
    args = parser.parse_args()

    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_RESULT_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_RESULT_DIR.mkdir(parents=True, exist_ok=True)

    _load_dotenv(Path("<BASE_REPO>/.env"))
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY missing!")

    if args.mode == "calibrate_pilot":
        run_calibration_pilot(api_key, base_url, max_usd=min(args.max_usd, 0.25))
    else:
        run_locked_test_batch(api_key, base_url, hard_cap_usd=args.max_usd)


if __name__ == "__main__":
    main()
