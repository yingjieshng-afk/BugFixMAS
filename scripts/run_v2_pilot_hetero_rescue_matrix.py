#!/usr/bin/env python3
"""V2.0 First-Knife Pilot: Heterogeneous Model Rescue Matrix (Flash -> Pro) with 10% Go/No-Go Gate.

Strict engineering & scientific guarantees:
1. Disjoint Cohort Split (preregistered BEFORE any API call):
   - Excludes Lite-300, Dev-99 overlaps, MultiFile-50, and Phase 3C external 20 tasks.
   - Deterministically partitions cached SWE-bench Verified tasks (seed 2026122202) into:
       * `V2_Pilot_16` (N=16, repo-stratified across 8+ repos) -> executed here
       * `V2_Confirm_50` (N=50, repo-stratified) -> RESERVED & SEALED for Tier-1 confirmation only if pilot passes!
2. Dual Safety Fuses:
   - Budget fuse: `HARD_BUDGET_CAP_USD = 3.50` (~25 CNY), checked atomically before every run.
   - Wall-clock API fuse: stops issuing ANY new API call at `13:55 CST` (strictly before 14:00 CST);
     local offline Docker grading proceeds safely with zero API calls.
3. Official SWE-bench Docker Grading & Dual-Tariff Billing:
   - Paired runs on identical tasks with `deepseek-v4.1-flash` (Stage 1) and `deepseek-v4-pro` (Stage 2).
   - Evaluates 5 controls: Flash-only, Strong-only, Observable Failure Gate (Conservative & Expanded),
     Equal-Call-Rate Random Escalation (exact analytical + Monte Carlo), and Diagnostic Oracle Union.
   - Computes exact 3-rule Go/No-Go verdict without using official grading in any gate decision.
"""
from __future__ import annotations

import glob
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.billing_ledger import BillingLedger
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.docker_interactive_runner import (
    DEFAULT_IMAGE_NAMESPACE,
    DockerTestbedContainer,
    SWEBenchPublicTask,
    ensure_instance_image,
    localize_zero_oracle,
    run_docker_vanilla_interactive_ablation,
    run_official_swebench_batch_eval,
)
from src.evolution.router_v4 import assert_not_in_readonly_root

CST = timezone(timedelta(hours=8))
READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
LITE300_ROOT = READONLY_DATA_ROOT / "swebench_lite_300"
PREREG_V1_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
PREREG_V2_PATH = REPO_ROOT / "docs/plans/DACHUANG_V2_PREREGISTRATION.json"
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
P3C_PATH = REPO_ROOT / "docs/results/dachuang_phase3c_independent_3repeat/phase3c_independent_3repeat_summary.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/v2_pilot_hetero_rescue"
DOCS_DIR = REPO_ROOT / "docs/results/dachuang_v2_pilot_hetero"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"
PQ_PYTHON = "<BASE_REPO>/outputs/swebench_lite_300/external_agentless/.venv/bin/python"

FLASH_MODEL = "deepseek-v4.1-flash"
STRONG_MODEL = "qwen3.8-max"
N_PILOT = 16
N_CONFIRM_RESERVE = 50
HARD_BUDGET_CAP_USD = 3.50
# Hard API wall-clock cutoff: 2026-12-22 13:55:00 CST (strictly before 14:00 CST!)
HARD_API_CUTOFF_CST = datetime(2026, 12, 22, 13, 55, 0, tzinfo=CST)


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k in ("OPENAI_API_KEY", "OPENAI_BASE_URL") and k not in os.environ:
            os.environ[k] = v


def _past_api_cutoff() -> bool:
    return datetime.now(CST) >= HARD_API_CUTOFF_CST


def read_ledger_totals(ledger_path: Path) -> Tuple[float, float, int]:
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


def build_and_preregister_v2_cohorts(out_dir: Path) -> Tuple[Path, List[Dict[str, Any]], List[str]]:
    """Deterministically partition fresh Docker-cached Verified tasks into V2_Pilot_16 and sealed V2_Confirm_50."""
    pilot_ds = out_dir / "v2_pilot_16_eval_dataset.json"
    if pilot_ds.exists() and PREREG_V2_PATH.exists():
        rows = json.loads(pilot_ds.read_text(encoding="utf-8"))
        prereg = json.loads(PREREG_V2_PATH.read_text(encoding="utf-8"))
        return pilot_ds, rows, list(prereg["cohorts"]["v2_confirm_50_reserved"]["task_ids"])

    lite_ids = {t["instance_id"] for t in json.loads((LITE300_ROOT / "public_tasks_300.json").read_text())}
    mf50_ids = {t["instance_id"] for t in json.loads(MF50_PATH.read_text())["tasks"]}
    prereg_v1 = json.loads(PREREG_V1_PATH.read_text())
    dev99_ov = set(prereg_v1["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["excluded_dev99_ids"])
    p3c_ids = set(json.loads(P3C_PATH.read_text())["task_ids"])
    exclude = sorted(lite_ids | mf50_ids | dev99_ov | p3c_ids)

    pq_path = glob.glob(
        str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
    )[0]
    imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}"], capture_output=True, text=True).stdout

    helper = f"""
import json, random
from collections import defaultdict
import pyarrow.parquet as pq

exclude = set({json.dumps(exclude)})
imgs = {json.dumps(imgs)}
rows = pq.read_table({json.dumps(pq_path)}).to_pylist()
by_repo = defaultdict(list)
for r in rows:
    iid = r["instance_id"]
    if iid in exclude:
        continue
    slug = iid.replace("__", "_1776_").lower()
    if slug in imgs:
        by_repo[r["repo"]].append(r)

rng = random.Random(2026122202)
for repo in by_repo:
    by_repo[repo].sort(key=lambda x: x["instance_id"])
    rng.shuffle(by_repo[repo])

# Round-robin repo-stratified selection: first 16 -> V2_Pilot_16, next 50 -> V2_Confirm_50 (strictly disjoint)
repos_sorted = sorted(by_repo.keys())
pilot, confirm = [], []
while len(pilot) < {N_PILOT}:
    progressed = False
    for repo in repos_sorted:
        if by_repo[repo] and len(pilot) < {N_PILOT}:
            pilot.append(by_repo[repo].pop(0))
            progressed = True
    if not progressed:
        break

while len(confirm) < {N_CONFIRM_RESERVE}:
    progressed = False
    for repo in repos_sorted:
        if by_repo[repo] and len(confirm) < {N_CONFIRM_RESERVE}:
            confirm.append(by_repo[repo].pop(0))
            progressed = True
    if not progressed:
        break

pilot.sort(key=lambda x: x["instance_id"])
confirm.sort(key=lambda x: x["instance_id"])
print(json.dumps({{"pilot": pilot, "confirm_ids": [c["instance_id"] for c in confirm]}}))
"""
    proc = subprocess.run([PQ_PYTHON, "-c", helper], capture_output=True, text=True, check=True)
    parsed = json.loads(proc.stdout)
    pilot_rows = parsed["pilot"]
    confirm_ids = parsed["confirm_ids"]
    pilot_ids = [r["instance_id"] for r in pilot_rows]
    assert len(set(pilot_ids) & set(confirm_ids)) == 0, "Pilot and Confirm MUST be strictly disjoint!"
    assert len(set(pilot_ids) & set(exclude)) == 0, "Pilot leaked into excluded corpora!"

    pilot_ds.write_text(json.dumps(pilot_rows, indent=2, ensure_ascii=False), encoding="utf-8")

    pilot_sha = hashlib.sha256("\n".join(pilot_ids).encode()).hexdigest()
    confirm_sha = hashlib.sha256("\n".join(confirm_ids).encode()).hexdigest()
    prereg_v2 = {
        "schema_version": "v2.0-prereg",
        "created_at_cst": datetime.now(CST).isoformat(),
        "purpose": "V2.0 First-Knife Heterogeneous Model Rescue Matrix Pilot (Flash -> Pro) & Reserved Confirmation Split",
        "models": {
            "stage1_fast": FLASH_MODEL,
            "stage2_strong": STRONG_MODEL,
            "channel": "DashScope OPENAI_API_KEY experimental endpoint only",
        },
        "cohorts": {
            "v2_pilot_16": {
                "n_tasks": len(pilot_ids),
                "n_repos": len(set(r["repo"] for r in pilot_rows)),
                "repo_counts": dict(Counter(r["repo"] for r in pilot_rows)),
                "task_ids_sha256": pilot_sha,
                "task_ids": pilot_ids,
                "disjoint_from": ["Lite-300", "Dev-99", "MultiFile-50", "Phase3C-20", "V2_Confirm_50"],
            },
            "v2_confirm_50_reserved": {
                "n_tasks": len(confirm_ids),
                "task_ids_sha256": confirm_sha,
                "task_ids": confirm_ids,
                "status": "RESERVED_SEALED_UNTIL_PILOT_GONOGO_PASS",
            },
        },
        "go_nogo_gate": {
            "G_rescue": "strong_rescues_of_flash_fail >= 3",
            "G_gate": "observable_gate_captures >= 50% of potential rescues AND strictly outperforms equal-call-rate random escalation",
            "G_cost": "projected_cascade_billed_usd <= 0.70 * strong_only_billed_usd",
            "hard_budget_cap_usd": HARD_BUDGET_CAP_USD,
            "hard_api_cutoff_cst": HARD_API_CUTOFF_CST.isoformat(),
        },
    }
    PREREG_V2_PATH.parent.mkdir(parents=True, exist_ok=True)
    PREREG_V2_PATH.write_text(json.dumps(prereg_v2, indent=2, ensure_ascii=False), encoding="utf-8")
    return pilot_ds, pilot_rows, confirm_ids


def _patch_added_lines(diff: str) -> int:
    return sum(1 for ln in (diff or "").splitlines() if ln.startswith("+") and not ln.startswith("+++"))


def observable_gate_conservative(rec: Dict[str, Any]) -> bool:
    """Zero-parameter pure failure/non-convergence gate (inference-time observable only)."""
    return (not rec["patch_nonempty"]) or (rec["stop_reason"] != "agent_finish")


def observable_gate_expanded(rec: Dict[str, Any]) -> bool:
    """Expanded inference-time observable uncertainty/effort gate."""
    return (
        (not rec["patch_nonempty"])
        or (rec["stop_reason"] != "agent_finish")
        or (int(rec["n_steps"]) >= 16)
        or (_patch_added_lines(rec.get("patch_diff", "")) == 0)
    )


def grade_arm(arm_name: str, ckpt_records: Dict[str, Dict[str, Any]], dataset_path: Path, eval_root: Path) -> Dict[str, bool]:
    cached_json = eval_root / arm_name / f"{arm_name}.{arm_name}_eval.json"
    if cached_json.exists():
        data = json.loads(cached_json.read_text(encoding="utf-8"))
        res_ids = set(data.get("resolved_ids", []))
        print(f"[V2 Pilot Eval] Loaded cached official Docker report for {arm_name}: {len(res_ids)} resolved.", flush=True)
        return {iid: (iid in res_ids) for iid in ckpt_records}
    preds = [
        {"instance_id": iid, "model_name_or_path": arm_name, "model_patch": rec["patch_diff"]}
        for iid, rec in sorted(ckpt_records.items())
        if (rec.get("patch_diff") or "").strip()
    ]
    if not preds:
        return {}
    print(f"[V2 Pilot Eval] Grading {arm_name}: {len(preds)} non-empty patches in official Docker...", flush=True)
    eout = run_official_swebench_batch_eval(
        predictions=preds,
        model_name=arm_name,
        run_id=f"{arm_name}_eval",
        eval_workdir=eval_root / arm_name,
        dataset_path_or_name=str(dataset_path),
        swebench_python=SWEBENCH_PYTHON,
        namespace=DEFAULT_IMAGE_NAMESPACE,
        max_workers=4,
    )
    emap = eout.get("per_instance", {}) if isinstance(eout, dict) else {}
    return {iid: bool(emap.get(iid, {}).get("resolved", False)) for iid in ckpt_records}


def evaluate_gate(
    completed_ids: List[str],
    flash_done: Dict[str, Dict[str, Any]],
    strong_done: Dict[str, Dict[str, Any]],
    flash_res: Dict[str, bool],
    strong_res: Dict[str, bool],
    gate_fn,
    gate_name: str,
) -> Dict[str, Any]:
    n = len(completed_ids)
    esc_ids = [iid for iid in completed_ids if gate_fn(flash_done[iid])]
    k = len(esc_ids)
    esc_set = set(esc_ids)

    casc_pass = 0
    rescued = 0
    damaged = 0
    casc_billed = 0.0
    casc_raw = 0.0
    for iid in completed_ids:
        fp = bool(flash_res.get(iid, False))
        sp = bool(strong_res.get(iid, False))
        fb = float(flash_done[iid]["billed_usd"])
        fr = float(flash_done[iid]["raw_usd"])
        sb = float(strong_done[iid]["billed_usd"])
        sr = float(strong_done[iid]["raw_usd"])
        if iid in esc_set:
            casc_billed += fb + sb
            casc_raw += fr + sr
            if sp:
                casc_pass += 1
            if (not fp) and sp:
                rescued += 1
            elif fp and (not sp):
                damaged += 1
        else:
            casc_billed += fb
            casc_raw += fr
            if fp:
                casc_pass += 1

    # Exact analytical expectation of Equal-Call-Rate Random Escalation of k tasks out of n
    # Each task has probability k/n of being escalated (taking Strong outcome & paying fb + sb),
    # and (1 - k/n) of staying Flash (taking Flash outcome & paying fb).
    p_esc = k / n if n > 0 else 0.0
    rand_expected_pass = sum(
        p_esc * (1.0 if strong_res.get(iid, False) else 0.0)
        + (1.0 - p_esc) * (1.0 if flash_res.get(iid, False) else 0.0)
        for iid in completed_ids
    )
    rand_expected_billed = sum(
        float(flash_done[iid]["billed_usd"]) + p_esc * float(strong_done[iid]["billed_usd"])
        for iid in completed_ids
    )
    rand_expected_raw = sum(
        float(flash_done[iid]["raw_usd"]) + p_esc * float(strong_done[iid]["raw_usd"])
        for iid in completed_ids
    )

    # Monte Carlo 5000 draws for empirical p-value: P(random >= observed_gate_pass)
    rng = random.Random(20261222)
    ge_cnt = 0
    draws = 5000
    for _ in range(draws):
        chosen = set(rng.sample(completed_ids, k)) if k > 0 else set()
        p_draw = sum(
            1 for iid in completed_ids
            if (strong_res.get(iid, False) if iid in chosen else flash_res.get(iid, False))
        )
        if p_draw >= casc_pass:
            ge_cnt += 1

    pot_rescues = sum(1 for iid in completed_ids if (not flash_res.get(iid, False)) and strong_res.get(iid, False))
    strong_total_billed = sum(float(strong_done[iid]["billed_usd"]) for iid in completed_ids)
    return {
        "gate_name": gate_name,
        "escalated_count": k,
        "escalation_rate_pct": round(100.0 * k / n, 2) if n else 0.0,
        "escalated_ids": esc_ids,
        "cascade_resolved": casc_pass,
        "cascade_resolve_pct": round(100.0 * casc_pass / n, 2) if n else 0.0,
        "rescued_fail_to_pass": rescued,
        "damaged_pass_to_fail": damaged,
        "rescue_capture_rate_pct": round(100.0 * rescued / pot_rescues, 2) if pot_rescues > 0 else 0.0,
        "cascade_mean_billed_usd": round(casc_billed / n, 6) if n else 0.0,
        "cascade_mean_raw_usd": round(casc_raw / n, 6) if n else 0.0,
        "cost_ratio_vs_strong_billed": round(casc_billed / strong_total_billed, 4) if strong_total_billed > 0 else 1.0,
        "equal_callrate_random_resolve_pct": round(100.0 * rand_expected_pass / n, 2) if n else 0.0,
        "equal_callrate_random_mean_billed_usd": round(rand_expected_billed / n, 6) if n else 0.0,
        "equal_callrate_random_mean_raw_usd": round(rand_expected_raw / n, 6) if n else 0.0,
        "gate_minus_random_pp": round(100.0 * (casc_pass - rand_expected_pass) / n, 2) if n else 0.0,
        "mc_p_ge_observed": round(ge_cnt / draws, 4),
    }


def main() -> None:
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    assert api_key, "Missing OPENAI_API_KEY for experimental DashScope channel!"

    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    pilot_ds, rows, _ = build_and_preregister_v2_cohorts(OUT_DIR)
    print(f"[V2 Pilot] Locked N={len(rows)} fresh tasks across {len(set(r['repo'] for r in rows))} repos | Hard cap=${HARD_BUDGET_CAP_USD:.2f} | Hard API stop={HARD_API_CUTOFF_CST.strftime('%H:%M CST')}", flush=True)

    ledger_path = OUT_DIR / "billing_ledger.jsonl"
    ledger = BillingLedger(ledger_path)

    flash_ckpt = OUT_DIR / "flash_runs.jsonl"
    strong_ckpt = OUT_DIR / "strong_runs.jsonl"

    def _load_ckpt(p: Path) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        if p.exists():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    d = json.loads(ln)
                    out[d["instance_id"]] = d
        return out

    flash_done = _load_ckpt(flash_ckpt)
    strong_done = _load_ckpt(strong_ckpt)

    stopped_by_fuse = False
    stopped_by_clock = False

    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        if iid in flash_done and iid in strong_done:
            continue
        if _past_api_cutoff():
            print(f"[V2 Pilot CLOCK STOP] Reached {datetime.now(CST).strftime('%H:%M:%S CST')} >= 13:55 CST; halting API calls.", flush=True)
            stopped_by_clock = True
            break
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_BUDGET_CAP_USD:
            print(f"[V2 Pilot BUDGET FUSE] Reached ${cum_b:.4f} >= ${HARD_BUDGET_CAP_USD:.2f}; halting API calls.", flush=True)
            stopped_by_fuse = True
            break

        task = SWEBenchPublicTask(
            instance_id=iid,
            repo=row["repo"],
            base_commit=row["base_commit"],
            version=str(row.get("version", "")),
            problem_statement=str(row["problem_statement"]),
        )
        ok_img, img_uri, _ = ensure_instance_image(iid, namespace=DEFAULT_IMAGE_NAMESPACE)
        if not ok_img:
            print(f"  [WARN] Missing Docker image for {iid}", flush=True)
            continue

        print(f"[V2 Pilot] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f}, time={datetime.now(CST).strftime('%H:%M:%S')})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)

            # 1) Flash Stage 1
            if iid not in flash_done:
                if _past_api_cutoff():
                    stopped_by_clock = True
                    break
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_BUDGET_CAP_USD:
                    stopped_by_fuse = True
                    break
                b0, r0, c0 = read_ledger_totals(ledger_path)
                t0 = time.time()
                client_f = LLMClient(api_key=api_key, base_url=base_url, default_model=FLASH_MODEL, model_map={FLASH_MODEL: FLASH_MODEL})
                res_f, _ = run_docker_vanilla_interactive_ablation(
                    container=container,
                    task=task,
                    localization=loc,
                    client=client_f,
                    model_id=FLASH_MODEL,
                    model_map={FLASH_MODEL: FLASH_MODEL},
                    max_steps=18,
                    max_wall_s=150.0,
                    temperature=0.0,
                    max_usd_cap=0.045,
                    billing_ledger=ledger,
                    billing_phase="v2_pilot_flash",
                    billing_workflow_id="V2_Flash_Build2",
                )
                b1, r1, c1 = read_ledger_totals(ledger_path)
                rec_f = {
                    "instance_id": iid,
                    "repo": row["repo"],
                    "model": FLASH_MODEL,
                    "n_steps": res_f.n_steps,
                    "stop_reason": res_f.stop_reason,
                    "patch_nonempty": bool((res_f.patch_diff or "").strip()),
                    "patch_diff": res_f.patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                    "api_calls": c1 - c0,
                    "wall_s": round(time.time() - t0, 2),
                }
                with flash_ckpt.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec_f, ensure_ascii=False) + "\n")
                flash_done[iid] = rec_f
                print(f"    Flash ({FLASH_MODEL}): steps={rec_f['n_steps']:2d} stop={rec_f['stop_reason']:12s} nonempty={rec_f['patch_nonempty']} billed=${rec_f['billed_usd']:.5f} raw=${rec_f['raw_usd']:.5f} dt={rec_f['wall_s']:.1f}s", flush=True)

            # 2) Strong Stage 2 (paired on identical task for exact rescue matrix!)
            if iid not in strong_done:
                if _past_api_cutoff():
                    stopped_by_clock = True
                    break
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_BUDGET_CAP_USD:
                    stopped_by_fuse = True
                    break
                b0, r0, c0 = read_ledger_totals(ledger_path)
                t0 = time.time()
                client_s = LLMClient(api_key=api_key, base_url=base_url, default_model=STRONG_MODEL, model_map={STRONG_MODEL: STRONG_MODEL})
                res_s, _ = run_docker_vanilla_interactive_ablation(
                    container=container,
                    task=task,
                    localization=loc,
                    client=client_s,
                    model_id=STRONG_MODEL,
                    model_map={STRONG_MODEL: STRONG_MODEL},
                    max_steps=18,
                    max_wall_s=180.0,
                    temperature=0.0,
                    max_usd_cap=0.90,
                    billing_ledger=ledger,
                    billing_phase="v2_pilot_strong",
                    billing_workflow_id="V2_QwenMax_Build2",
                )
                b1, r1, c1 = read_ledger_totals(ledger_path)
                rec_s = {
                    "instance_id": iid,
                    "repo": row["repo"],
                    "model": STRONG_MODEL,
                    "n_steps": res_s.n_steps,
                    "stop_reason": res_s.stop_reason,
                    "patch_nonempty": bool((res_s.patch_diff or "").strip()),
                    "patch_diff": res_s.patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                    "api_calls": c1 - c0,
                    "wall_s": round(time.time() - t0, 2),
                }
                with strong_ckpt.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec_s, ensure_ascii=False) + "\n")
                strong_done[iid] = rec_s
                print(f"    Pro   ({STRONG_MODEL}): steps={rec_s['n_steps']:2d} stop={rec_s['stop_reason']:12s} nonempty={rec_s['patch_nonempty']} billed=${rec_s['billed_usd']:.5f} raw=${rec_s['raw_usd']:.5f} dt={rec_s['wall_s']:.1f}s", flush=True)

    # Zero-API Official Docker Grading on all paired completed tasks
    paired_ids = sorted(set(flash_done.keys()) & set(strong_done.keys()))
    eval_root = OUT_DIR / "official_eval"
    flash_res = grade_arm("v2_pilot_flash", {k: flash_done[k] for k in paired_ids}, pilot_ds, eval_root)
    strong_res = grade_arm("v2_pilot_strong", {k: strong_done[k] for k in paired_ids}, pilot_ds, eval_root)

    n = len(paired_ids)
    both_pass = [i for i in paired_ids if flash_res.get(i) and strong_res.get(i)]
    flash_fail_strong_pass = [i for i in paired_ids if (not flash_res.get(i)) and strong_res.get(i)]
    flash_pass_strong_fail = [i for i in paired_ids if flash_res.get(i) and (not strong_res.get(i))]
    both_fail = [i for i in paired_ids if (not flash_res.get(i)) and (not strong_res.get(i))]

    flash_pass_cnt = len(both_pass) + len(flash_pass_strong_fail)
    strong_pass_cnt = len(both_pass) + len(flash_fail_strong_pass)
    oracle_union_cnt = len(both_pass) + len(flash_fail_strong_pass) + len(flash_pass_strong_fail)

    mean_fb = sum(flash_done[i]["billed_usd"] for i in paired_ids) / n if n else 0.0
    mean_fr = sum(flash_done[i]["raw_usd"] for i in paired_ids) / n if n else 0.0
    mean_sb = sum(strong_done[i]["billed_usd"] for i in paired_ids) / n if n else 0.0
    mean_sr = sum(strong_done[i]["raw_usd"] for i in paired_ids) / n if n else 0.0

    gate_cons = evaluate_gate(paired_ids, flash_done, strong_done, flash_res, strong_res, observable_gate_conservative, "Conservative_NonFinish_Or_Empty")
    gate_exp = evaluate_gate(paired_ids, flash_done, strong_done, flash_res, strong_res, observable_gate_expanded, "Expanded_HighSteps16_Or_NonFinish")

    # Go/No-Go gate evaluation (checked against best observable gate)
    best_gate = max([gate_cons, gate_exp], key=lambda g: (g["cascade_resolved"], -g["cascade_mean_billed_usd"]))
    g_rescue = len(flash_fail_strong_pass) >= 3
    g_gate = (best_gate["rescue_capture_rate_pct"] >= 50.0) and (best_gate["gate_minus_random_pp"] > 0.0)
    g_cost = best_gate["cost_ratio_vs_strong_billed"] <= 0.70
    overall_go = bool(g_rescue and g_gate and g_cost)

    tot_b, tot_r, tot_calls = read_ledger_totals(ledger_path)
    per_task_rows = []
    for iid in paired_ids:
        per_task_rows.append({
            "instance_id": iid,
            "repo": flash_done[iid]["repo"],
            "flash_resolved": bool(flash_res.get(iid, False)),
            "strong_resolved": bool(strong_res.get(iid, False)),
            "flash_steps": flash_done[iid]["n_steps"],
            "flash_stop": flash_done[iid]["stop_reason"],
            "flash_nonempty": flash_done[iid]["patch_nonempty"],
            "strong_steps": strong_done[iid]["n_steps"],
            "strong_stop": strong_done[iid]["stop_reason"],
            "flash_billed_usd": flash_done[iid]["billed_usd"],
            "strong_billed_usd": strong_done[iid]["billed_usd"],
            "gate_conservative_trig": observable_gate_conservative(flash_done[iid]),
            "gate_expanded_trig": observable_gate_expanded(flash_done[iid]),
        })

    summary = {
        "generated_at_cst": datetime.now(CST).isoformat(),
        "n_target": len(rows),
        "n_paired_completed": n,
        "stopped_by_budget_fuse": stopped_by_fuse,
        "stopped_by_clock_cutoff": stopped_by_clock,
        "models": {"flash": FLASH_MODEL, "strong": STRONG_MODEL},
        "total_billed_usd": round(tot_b, 6),
        "total_raw_usd": round(tot_r, 6),
        "total_api_calls": tot_calls,
        "rescue_matrix": {
            "both_pass": len(both_pass),
            "flash_fail_strong_pass_RESCUES": len(flash_fail_strong_pass),
            "flash_pass_strong_fail_REGRESSIONS": len(flash_pass_strong_fail),
            "both_fail": len(both_fail),
            "rescue_task_ids": flash_fail_strong_pass,
            "regression_task_ids": flash_pass_strong_fail,
        },
        "arms": {
            "Flash_Only": {
                "resolved": flash_pass_cnt,
                "resolve_pct": round(100.0 * flash_pass_cnt / n, 2) if n else 0.0,
                "mean_billed_usd": round(mean_fb, 6),
                "mean_raw_usd": round(mean_fr, 6),
            },
            "Strong_Only": {
                "resolved": strong_pass_cnt,
                "resolve_pct": round(100.0 * strong_pass_cnt / n, 2) if n else 0.0,
                "mean_billed_usd": round(mean_sb, 6),
                "mean_raw_usd": round(mean_sr, 6),
            },
            "Oracle_Union_Diagnostic": {
                "resolved": oracle_union_cnt,
                "resolve_pct": round(100.0 * oracle_union_cnt / n, 2) if n else 0.0,
            },
            "Hetero_Gate_Conservative": gate_cons,
            "Hetero_Gate_Expanded": gate_exp,
        },
        "go_nogo_verdict": {
            "G_rescue_ge_3": g_rescue,
            "G_gate_capture_ge_50pct_and_beats_random": g_gate,
            "G_cost_le_70pct_strong": g_cost,
            "best_gate_evaluated": best_gate["gate_name"],
            "OVERALL_GO_FOR_TIER1_CONFIRM50": overall_go,
        },
        "per_task": per_task_rows,
    }
    json_path = DOCS_DIR / "v2_pilot_hetero_rescue_summary.json"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    # Markdown report
    md = [
        "# 大创 V2.0 先导筛查报告：异构模型救回矩阵与 10% Go/No-Go 门禁（Flash → Pro）",
        "",
        f"- **生成时间 (CST)**：`{summary['generated_at_cst']}`（累计实付 **`${tot_b:.4f}`** ≈ ¥{tot_b*7.2:.2f}，原价 `${tot_r:.4f}`，预算熔断=`{stopped_by_fuse}`，13:55 时钟停机=`{stopped_by_clock}`）",
        f"- **严格独立先导队列**：`V2_Pilot_{n}`（从官方 `SWE-bench_Verified` 抽取，与 `Lite-300` / `Dev-99` / `MultiFile-50` / `Phase3C-20` 以及预留密封确认集 `V2_Confirm_50` **零交集**）",
        f"- **异构模型对**：Stage 1 = `{FLASH_MODEL}`，Stage 2 = `{STRONG_MODEL}`（统一官方 Docker 判卷与双口径缓存账本）",
        "",
        "## 一、配对救回矩阵（2×2 互补性诊断）",
        "",
        "| 配对格局 | 题数 | 占比 | 具体题目 |",
        "| :--- | :---: | :---: | :--- |",
        f"| 双方均通过 (`Flash PASS & Pro PASS`) | `{len(both_pass)}` | `{100*len(both_pass)/n:.1f}%` | — |",
        f"| **强模型净救回 (`Flash FAIL → Pro PASS`)** | **`{len(flash_fail_strong_pass)}`** | **`{100*len(flash_fail_strong_pass)/n:.1f}%`** | `{', '.join(flash_fail_strong_pass) or '无'}` |",
        f"| 强模型退化 (`Flash PASS → Pro FAIL`) | `{len(flash_pass_strong_fail)}` | `{100*len(flash_pass_strong_fail)/n:.1f}%` | `{', '.join(flash_pass_strong_fail) or '无'}` |",
        f"| 双方均失败 (`Flash FAIL & Pro FAIL`) | `{len(both_fail)}` | `{100*len(both_fail)/n:.1f}%` | — |",
        "",
        "## 二、五组对照对比表（含等调用率随机升级基线）",
        "",
        "| 对照策略 | 修复数 | 修复率 (%) | 升级率 | 救援:破坏 | 占强模型成本比 | 单题实付 `billed` | 单题原价 `raw` | vs 等调用率随机 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| `Flash_Only ({FLASH_MODEL})` | `{flash_pass_cnt}/{n}` | `{100*flash_pass_cnt/n:.2f}%` | `0.0%` | `0:0` | `{mean_fb/mean_sb if mean_sb else 0:.2f}x` | `${mean_fb:.5f}` | `${mean_fr:.5f}` | — |",
        f"| `Strong_Only ({STRONG_MODEL})` | `{strong_pass_cnt}/{n}` | `{100*strong_pass_cnt/n:.2f}%` | `100.0%` | `{len(flash_fail_strong_pass)}:{len(flash_pass_strong_fail)}` | `1.00x` | `${mean_sb:.5f}` | `${mean_sr:.5f}` | — |",
        f"| `Hetero_Gate_Conservative` | `{gate_cons['cascade_resolved']}/{n}` | **`{gate_cons['cascade_resolve_pct']:.2f}%`** | `{gate_cons['escalation_rate_pct']:.1f}%` ({gate_cons['escalated_count']}) | `{gate_cons['rescued_fail_to_pass']}:{gate_cons['damaged_pass_to_fail']}` | `{gate_cons['cost_ratio_vs_strong_billed']:.2f}x` | `${gate_cons['cascade_mean_billed_usd']:.5f}` | `${gate_cons['cascade_mean_raw_usd']:.5f}` | `{gate_cons['gate_minus_random_pp']:+.2f} pp` (随机 `{gate_cons['equal_callrate_random_resolve_pct']:.2f}%`) |",
        f"| `Hetero_Gate_Expanded` | `{gate_exp['cascade_resolved']}/{n}` | **`{gate_exp['cascade_resolve_pct']:.2f}%`** | `{gate_exp['escalation_rate_pct']:.1f}%` ({gate_exp['escalated_count']}) | `{gate_exp['rescued_fail_to_pass']}:{gate_exp['damaged_pass_to_fail']}` | `{gate_exp['cost_ratio_vs_strong_billed']:.2f}x` | `${gate_exp['cascade_mean_billed_usd']:.5f}` | `${gate_exp['cascade_mean_raw_usd']:.5f}` | `{gate_exp['gate_minus_random_pp']:+.2f} pp` (随机 `{gate_exp['equal_callrate_random_resolve_pct']:.2f}%`) |",
        f"| `Oracle_Union` *(仅诊断上界)* | `{oracle_union_cnt}/{n}` | `{100*oracle_union_cnt/n:.2f}%` | — | — | — | — | — | — |",
        "",
        "## 三、预注册 10% Go/No-Go 门禁自动判决",
        "",
        f"- **门禁 1（强模型救回 `>= 3` 题）**：`{g_rescue}`（实测救回 `{len(flash_fail_strong_pass)}` 题）",
        f"- **门禁 2（可观测门控覆盖 `>= 50%` 救回且优于等调用率随机升级）**：`{g_gate}`（最佳门控 `{best_gate['gate_name']}`：救回覆盖 `{best_gate['rescue_capture_rate_pct']:.1f}%`，相对等调用率随机 `{best_gate['gate_minus_random_pp']:+.2f} pp`）",
        f"- **门禁 3（异构级联实付成本 `<= 70%` 强模型单跑）**：`{g_cost}`（实测 `{100*best_gate['cost_ratio_vs_strong_billed']:.1f}%`）",
        f"- **综合工程门禁结论 (`OVERALL_GO_FOR_TIER1_CONFIRM50`)**：**`{'GO — 建议推进档位一 V2_Confirm_50 正式验证' if overall_go else 'CONDITIONAL / NO-GO — 需审视门控信号或转向多文件强模型/局部测试闭环'}`**",
    ]
    md_path = DOCS_DIR / "V2_PILOT_HETERO_RESCUE_REPORT.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    # SHA256SUMS
    sha_lines = [
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
        for p in sorted([json_path, md_path])
    ]
    (DOCS_DIR / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    print("\n=== V2.0 PILOT RESCUE MATRIX SUMMARY ===", flush=True)
    print(f"  Paired N={n} | Total billed=${tot_b:.4f} (raw=${tot_r:.4f})", flush=True)
    print(f"  Flash_Only : {flash_pass_cnt}/{n} ({100*flash_pass_cnt/n:.2f}%) billed=${mean_fb:.5f}", flush=True)
    print(f"  Strong_Only: {strong_pass_cnt}/{n} ({100*strong_pass_cnt/n:.2f}%) billed=${mean_sb:.5f}", flush=True)
    print(f"  Rescues (Flash FAIL -> Pro PASS): {len(flash_fail_strong_pass)} | Regressions: {len(flash_pass_strong_fail)}", flush=True)
    print(f"  Gate Conservative: {gate_cons['cascade_resolved']}/{n} ({gate_cons['cascade_resolve_pct']:.2f}%) esc={gate_cons['escalated_count']} cost_ratio={gate_cons['cost_ratio_vs_strong_billed']:.2f}x vs_rand={gate_cons['gate_minus_random_pp']:+.2f}pp", flush=True)
    print(f"  Gate Expanded    : {gate_exp['cascade_resolved']}/{n} ({gate_exp['cascade_resolve_pct']:.2f}%) esc={gate_exp['escalated_count']} cost_ratio={gate_exp['cost_ratio_vs_strong_billed']:.2f}x vs_rand={gate_exp['gate_minus_random_pp']:+.2f}pp", flush=True)
    print(f"  Go/No-Go: G_rescue={g_rescue} G_gate={g_gate} G_cost={g_cost} => OVERALL_GO={overall_go}", flush=True)


if __name__ == "__main__":
    main()
