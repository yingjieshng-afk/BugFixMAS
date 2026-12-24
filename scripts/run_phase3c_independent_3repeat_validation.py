#!/usr/bin/env python3
"""Phase 3C: Frozen 3-Strategy x 3-Independent-Repeat External Validation.

Answers the decisive question on fresh, unseen tasks (0 overlap with Lite-300, Dev-99, MultiFile-50):
  Does frozen learned `PE1_Cascade` outperform `StaticBest` (Build2_Vanilla) and the zero-parameter
  `EmptyPatchOnly` rule across 3 independent repeated runs?

Design guarantees:
- Fresh external cohort: N=20 repo-stratified tasks (seed 20261222) from SWE-bench_Verified cached images,
  strictly disjoint from Lite-300, Dev-99, and MultiFile-50 (overlap with external sealed corpora unchecked by policy).
- 3 independent repeated runs per task (temperature=0.2, honestly labeled independent repeats, NOT fixed-seed deterministic).
- Shared Stage-1 trajectory (`Build2_Vanilla`, 60 runs) + on-demand Stage-2 (`NSGA2_Hybrid_Build2_CUR`) ONLY when
  triggered by frozen `PE1_Cascade` (fitted solely on Clean-255, ZERO refitting!) OR frozen `EmptyPatchOnly`.
- Hierarchical evaluation preserving task/repo structure (never pooling 20x3 as 60 independent tasks).
- Single provider & model locked: DashScope OPENAI_API_KEY / deepseek-v4.1-flash; hard atomic fuse $1.20.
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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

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
    run_docker_interactive_repair,
    run_docker_vanilla_interactive_ablation,
    run_official_swebench_batch_eval,
)
from src.evolution.router_v4 import (
    StandardizedRidge,
    assert_not_in_readonly_root,
    build_feature_vector,
    extract_observable_stage1_signals,
    extract_public_task_features,
)

READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
LITE300_ROOT = READONLY_DATA_ROOT / "swebench_lite_300"
MIRRORS_ROOT = LITE300_ROOT / "external_agentless/repo_mirrors"
PREREG_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
P1_FEAT_CACHE = REPO_ROOT / "outputs_dachuang/phase1_loro/features_300_zero_leakage.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/phase3c_independent_3repeat"
DOCS_DIR = REPO_ROOT / "docs/results/dachuang_phase3c_independent_3repeat"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"
PQ_PYTHON = "<BASE_REPO>/outputs/swebench_lite_300/external_agentless/.venv/bin/python"
MODEL_ID = "deepseek-v4.1-flash"
N_TASKS = 20
N_REPEATS = 3
HARD_BUDGET_CAP_USD = 1.20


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


def build_frozen_external_cohort(out_dir: Path) -> Tuple[Path, List[Dict[str, Any]]]:
    """Deterministically select N=20 fresh repo-stratified Verified tasks cached in Docker (seed 20261222)."""
    cohort_path = out_dir / "external_fresh_20_eval_dataset.json"
    if cohort_path.exists():
        rows = json.loads(cohort_path.read_text(encoding="utf-8"))
        return cohort_path, rows

    lite_ids = {t["instance_id"] for t in json.loads((LITE300_ROOT / "public_tasks_300.json").read_text())}
    mf50_ids = {t["instance_id"] for t in json.loads(MF50_PATH.read_text())["tasks"]}
    prereg = json.loads(PREREG_PATH.read_text())
    dev99_ov = set(prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["excluded_dev99_ids"])
    exclude = sorted(lite_ids | mf50_ids | dev99_ov)

    pq_path = glob.glob(
        str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
    )[0]
    imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout

    helper = f"""
import json, random
import pyarrow.parquet as pq
tbl = pq.read_table({pq_path!r})
rows = tbl.to_pylist()
exclude = set({exclude!r})
imgs = {imgs!r}
cands = [r for r in rows if r['instance_id'] not in exclude and (r['instance_id'].replace('__', '_1776_') in imgs or r['instance_id'] in imgs)]
by_repo = {{}}
for r in cands:
    by_repo.setdefault(r['repo'], []).append(r)
rng = random.Random(20261222)
for rp in by_repo:
    by_repo[rp].sort(key=lambda x: x['instance_id'])
    rng.shuffle(by_repo[rp])
selected = []
repos_sorted = sorted(by_repo.keys())
idx = {{r: 0 for r in repos_sorted}}
while len(selected) < {N_TASKS}:
    prog = False
    for r in repos_sorted:
        if idx[r] < len(by_repo[r]) and len(selected) < {N_TASKS}:
            selected.append(by_repo[r][idx[r]])
            idx[r] += 1
            prog = True
    if not prog:
        break
selected.sort(key=lambda x: x['instance_id'])
open({str(cohort_path)!r}, 'w').write(json.dumps(selected, ensure_ascii=False))
print(f'Selected {{len(selected)}} fresh external tasks across {{len(set(x["repo"] for x in selected))}} repos')
"""
    proc = subprocess.run([PQ_PYTHON, "-c", helper], capture_output=True, text=True, timeout=60, check=True)
    print(f"[Phase 3C] {proc.stdout.strip()}", flush=True)
    rows = json.loads(cohort_path.read_text(encoding="utf-8"))
    return cohort_path, rows


def fit_frozen_pe1_gate_on_clean255() -> Tuple[StandardizedRidge, float]:
    """Fit the exact frozen PE1 Ridge escalation gate ONCE on Clean-255 (ZERO external task leakage)."""
    prereg = json.loads(PREREG_PATH.read_text())
    clean_ids = prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["ids"]
    id_set = set(clean_ids)
    feats_300 = json.loads(P1_FEAT_CACHE.read_text())

    outcomes: Dict[str, Dict[str, bool]] = defaultdict(dict)
    for line in (LITE300_ROOT / "eval_checkpoint.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if r["instance_id"] in id_set:
                outcomes[r["arm"]][r["instance_id"]] = bool(r.get("resolved", False))
    gens_b2: Dict[str, Dict[str, Any]] = {}
    for line in (LITE300_ROOT / "gen_checkpoint.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if r["arm"] == "Build2_Vanilla_Ablation" and r["instance_id"] in id_set:
                gens_b2[r["instance_id"]] = r

    X_tr = []
    y_tr = []
    for iid in clean_ids:
        sig = extract_observable_stage1_signals(gens_b2[iid])
        X_tr.append(build_feature_vector(feats_300[iid]) + list(sig["vec"]))
        y1 = 1 if outcomes["Build2_Vanilla_Ablation"][iid] else 0
        y2 = 1 if outcomes["NSGA2_Hybrid_Build2_CUR"][iid] else 0
        y_tr.append(0.5 + 0.5 * (y2 - y1))

    # Frozen median outer-fold hyperparameter from Clean-255 LORO (alpha=5.0, tau=0.06, non_finish_plus_ridge)
    mdl = StandardizedRidge(alpha=5.0).fit(X_tr, y_tr)
    return mdl, 0.06


def main() -> None:
    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    _load_dotenv(Path("<BASE_REPO>/.env"))
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY missing!")

    dataset_path, rows = build_frozen_external_cohort(OUT_DIR)
    ids_20 = [r["instance_id"] for r in rows]
    ids_sha = hashlib.sha256(("\n".join(sorted(ids_20)) + "\n").encode()).hexdigest()
    print(f"[Phase 3C] Cohort N={len(ids_20)}, repos={len(set(r['repo'] for r in rows))}, SHA={ids_sha[:16]}...", flush=True)

    # Fit frozen PE1 gate solely on Clean-255
    pe1_mdl, pe1_tau = fit_frozen_pe1_gate_on_clean255()

    # Extract zero-leakage S0+S2+S3 features for the 20 fresh tasks from read-only git mirrors
    ext_feats_path = OUT_DIR / "external_20_zero_leakage_features.json"
    if ext_feats_path.exists():
        ext_feats = json.loads(ext_feats_path.read_text())
    else:
        ext_feats = {}
        for r in rows:
            pub = {k: r[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}
            ext_feats[r["instance_id"]] = extract_public_task_features(pub, MIRRORS_ROOT)
        ext_feats_path.write_text(json.dumps(ext_feats, indent=2))

    ledger_path = OUT_DIR / "billing_ledger.jsonl"
    s1_ckpt_path = OUT_DIR / "stage1_checkpoint.jsonl"
    s2_ckpt_path = OUT_DIR / "stage2_checkpoint.jsonl"
    eval_ckpt_path = OUT_DIR / "official_eval_checkpoint.jsonl"
    ledger = BillingLedger(ledger_path=ledger_path)

    s1_done: Dict[str, Dict[str, Any]] = {}
    if s1_ckpt_path.exists():
        for line in s1_ckpt_path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                s1_done[f"{d['instance_id']}::r{d['repeat_id']}"] = d
    s2_done: Dict[str, Dict[str, Any]] = {}
    if s2_ckpt_path.exists():
        for line in s2_ckpt_path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                s2_done[f"{d['instance_id']}::r{d['repeat_id']}"] = d

    stopped_by_fuse = False
    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        # Check if all 3 repeats (both stage1 and any triggered stage2) are already done
        task = SWEBenchPublicTask(
            instance_id=iid,
            repo=row["repo"],
            base_commit=row["base_commit"],
            version=str(row.get("version", "")),
            problem_statement=str(row["problem_statement"]),
        )
        # Skip container startup if all 3 repeats done and no pending s2
        need_container = False
        for rep in range(1, N_REPEATS + 1):
            k = f"{iid}::r{rep}"
            if k not in s1_done:
                need_container = True
                break
            if (s1_done[k]["pe1_trigger"] or s1_done[k]["empty_trigger"]) and k not in s2_done:
                need_container = True
                break
        if not need_container:
            continue

        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_BUDGET_CAP_USD:
            print(f"[Phase 3C FUSE] Hit ${cum_b:.4f} >= ${HARD_BUDGET_CAP_USD:.4f}; stopping.", flush=True)
            stopped_by_fuse = True
            break

        ok_img, img_uri, _ = ensure_instance_image(iid, namespace=DEFAULT_IMAGE_NAMESPACE)
        if not ok_img:
            print(f"  [WARN] Image missing for {iid}", flush=True)
            continue

        print(f"[Phase 3C] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for rep in range(1, N_REPEATS + 1):
                k = f"{iid}::r{rep}"
                # Stage 1: Frozen StaticBest (Build2_Vanilla)
                if k not in s1_done:
                    cum_b, _, _ = read_ledger_totals(ledger_path)
                    if cum_b >= HARD_BUDGET_CAP_USD:
                        stopped_by_fuse = True
                        break
                    b0, r0, _ = read_ledger_totals(ledger_path)
                    client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                    res1, _ = run_docker_vanilla_interactive_ablation(
                        container=container,
                        task=task,
                        localization=loc,
                        client=client,
                        model_id=MODEL_ID,
                        max_steps=18,
                        max_wall_s=160.0,
                        temperature=0.2,
                        max_usd_cap=0.030,
                        billing_ledger=ledger,
                        billing_phase="phase3c_stage1_staticbest",
                        billing_workflow_id=f"StaticBest_r{rep}",
                    )
                    b1, r1, _ = read_ledger_totals(ledger_path)
                    s1_gen = {
                        "patch_nonempty": bool((res1.patch_diff or "").strip()),
                        "stop_reason": res1.stop_reason,
                        "n_steps": res1.n_steps,
                        "patch_diff": res1.patch_diff,
                    }
                    sig = extract_observable_stage1_signals(s1_gen)
                    x_gate = build_feature_vector(ext_feats[iid]) + list(sig["vec"])
                    p_gain = 2.0 * pe1_mdl.predict(x_gate) - 1.0
                    empty_trig = not sig["patch_nonempty"]
                    pe1_trig = empty_trig or (sig["stop_reason"] != "agent_finish" and p_gain >= pe1_tau)

                    rec1 = {
                        "instance_id": iid,
                        "repo": task.repo,
                        "repeat_id": rep,
                        "stage": "stage1_staticbest",
                        "patch_nonempty": s1_gen["patch_nonempty"],
                        "stop_reason": res1.stop_reason,
                        "n_steps": res1.n_steps,
                        "patch_diff": res1.patch_diff,
                        "p_gain": round(p_gain, 4),
                        "pe1_trigger": bool(pe1_trig),
                        "empty_trigger": bool(empty_trig),
                        "billed_usd": round(b1 - b0, 6),
                        "raw_usd": round(r1 - r0, 6),
                    }
                    with s1_ckpt_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec1, ensure_ascii=False) + "\n")
                    s1_done[k] = rec1
                    print(
                        f"    r{rep} Stage1: steps={res1.n_steps:2d} stop={res1.stop_reason:12s} nonempty={str(rec1['patch_nonempty']):5s} "
                        f"pe1_trig={str(pe1_trig):5s} empty_trig={str(empty_trig):5s} billed=${rec1['billed_usd']:.5f}",
                        flush=True,
                    )

                # Stage 2 (ON-DEMAND ONLY if triggered by PE1 or EmptyPatchOnly!)
                rec1 = s1_done[k]
                if (rec1["pe1_trigger"] or rec1["empty_trigger"]) and k not in s2_done:
                    cum_b, _, _ = read_ledger_totals(ledger_path)
                    if cum_b >= HARD_BUDGET_CAP_USD:
                        stopped_by_fuse = True
                        break
                    b0, r0, _ = read_ledger_totals(ledger_path)
                    client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                    res2, _ = run_docker_interactive_repair(
                        container=container,
                        task=task,
                        localization=loc,
                        client=client,
                        model_id=MODEL_ID,
                        max_steps=16,
                        max_wall_s=160.0,
                        temperature=0.2,
                        max_usd_cap=0.025,
                        billing_ledger=ledger,
                        billing_phase="phase3c_stage2_nsga2",
                        billing_workflow_id=f"NSGA2_Stage2_r{rep}",
                    )
                    b1, r1, _ = read_ledger_totals(ledger_path)
                    rec2 = {
                        "instance_id": iid,
                        "repo": task.repo,
                        "repeat_id": rep,
                        "stage": "stage2_nsga2",
                        "patch_nonempty": bool((res2.patch_diff or "").strip()),
                        "stop_reason": res2.stop_reason,
                        "n_steps": res2.n_steps,
                        "patch_diff": res2.patch_diff,
                        "billed_usd": round(b1 - b0, 6),
                        "raw_usd": round(r1 - r0, 6),
                    }
                    with s2_ckpt_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec2, ensure_ascii=False) + "\n")
                    s2_done[k] = rec2
                    print(
                        f"    r{rep} Stage2 (ESCALATED): steps={res2.n_steps:2d} stop={res2.stop_reason:12s} "
                        f"nonempty={str(rec2['patch_nonempty']):5s} billed=${rec2['billed_usd']:.5f}",
                        flush=True,
                    )
            if stopped_by_fuse:
                break

    # Official Docker Grading per (stage, repeat)
    eval_done: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt_path.exists():
        for line in eval_ckpt_path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                eval_done[f"{d['stage']}::{d['instance_id']}::r{d['repeat_id']}"] = d

    for st_name, src_map in [("stage1_staticbest", s1_done), ("stage2_nsga2", s2_done)]:
        for rep in range(1, N_REPEATS + 1):
            batch_recs = [v for v in src_map.values() if v["repeat_id"] == rep and f"{st_name}::{v['instance_id']}::r{rep}" not in eval_done]
            if not batch_recs:
                continue
            nonempty = []
            for rec in batch_recs:
                if not rec["patch_nonempty"]:
                    ev = {"stage": st_name, "instance_id": rec["instance_id"], "repeat_id": rep, "resolved": False, "empty_patch": True, "p2p_failed": 0}
                    with eval_ckpt_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(ev) + "\n")
                    eval_done[f"{st_name}::{rec['instance_id']}::r{rep}"] = ev
                else:
                    nonempty.append({"instance_id": rec["instance_id"], "model_name_or_path": f"p3c-{st_name}-r{rep}", "model_patch": rec["patch_diff"]})
            if nonempty:
                print(f"[Phase 3C Eval] Grading {st_name} r{rep}: {len(nonempty)} non-empty patches...", flush=True)
                run_id = f"dachuang_p3c_{st_name}_r{rep}_{int(time.time())}"
                eout = run_official_swebench_batch_eval(
                    predictions=nonempty,
                    model_name=f"p3c-{st_name}-r{rep}",
                    run_id=run_id,
                    eval_workdir=OUT_DIR / "official_eval",
                    dataset_path_or_name=str(dataset_path),
                    swebench_python=SWEBENCH_PYTHON,
                    namespace=DEFAULT_IMAGE_NAMESPACE,
                    max_workers=2,
                )
                emap = eout.get("per_instance", {})
                for p in nonempty:
                    iid = p["instance_id"]
                    info = emap.get(iid, {})
                    ev = {
                        "stage": st_name,
                        "instance_id": iid,
                        "repeat_id": rep,
                        "resolved": bool(info.get("resolved", False)),
                        "empty_patch": False,
                        "p2p_failed": int(info.get("p2p_failed", 0) or 0),
                    }
                    with eval_ckpt_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(ev) + "\n")
                    eval_done[f"{st_name}::{iid}::r{rep}"] = ev

    # Hierarchical Evaluation (preserving task & repeat structure — NEVER pooling 20x3 as 60 independent tasks!)
    completed_tasks = [
        iid for iid in ids_20
        if all(f"stage1_staticbest::{iid}::r{r}" in eval_done for r in range(1, N_REPEATS + 1))
    ]
    strategies = ["StaticBest", "Frozen_PE1_Cascade", "Frozen_EmptyPatchOnly"]
    strat_summary: Dict[str, Any] = {}

    for st in strategies:
        rep_rates = []
        task_pass_means = []
        tot_b = tot_r = 0.0
        n_esc = n_rescue = n_damage = n_reg = 0
        for rep in range(1, N_REPEATS + 1):
            r_pass = 0
            for iid in completed_tasks:
                k = f"{iid}::r{rep}"
                r1 = s1_done[k]
                y1 = eval_done[f"stage1_staticbest::{iid}::r{rep}"]["resolved"]
                reg1 = eval_done[f"stage1_staticbest::{iid}::r{rep}"].get("p2p_failed", 0) > 0
                trig = (st == "Frozen_PE1_Cascade" and r1["pe1_trigger"]) or (st == "Frozen_EmptyPatchOnly" and r1["empty_trigger"])
                if trig and f"stage2_nsga2::{iid}::r{rep}" in eval_done:
                    n_esc += 1
                    r2 = s2_done[k]
                    y2 = eval_done[f"stage2_nsga2::{iid}::r{rep}"]["resolved"]
                    reg2 = eval_done[f"stage2_nsga2::{iid}::r{rep}"].get("p2p_failed", 0) > 0
                    if (not y1) and y2:
                        n_rescue += 1
                    elif y1 and (not y2):
                        n_damage += 1
                    y_fin, reg_fin = y2, reg2
                    tot_b += r1["billed_usd"] + r2["billed_usd"]
                    tot_r += r1["raw_usd"] + r2["raw_usd"]
                else:
                    y_fin, reg_fin = y1, reg1
                    tot_b += r1["billed_usd"]
                    tot_r += r1["raw_usd"]
                r_pass += int(y_fin)
                n_reg += int(reg_fin)
            rep_rates.append(round(100.0 * r_pass / max(1, len(completed_tasks)), 2))

        for iid in completed_tasks:
            t_passes = 0
            for rep in range(1, N_REPEATS + 1):
                k = f"{iid}::r{rep}"
                r1 = s1_done[k]
                trig = (st == "Frozen_PE1_Cascade" and r1["pe1_trigger"]) or (st == "Frozen_EmptyPatchOnly" and r1["empty_trigger"])
                if trig and f"stage2_nsga2::{iid}::r{rep}" in eval_done:
                    y_fin = eval_done[f"stage2_nsga2::{iid}::r{rep}"]["resolved"]
                else:
                    y_fin = eval_done[f"stage1_staticbest::{iid}::r{rep}"]["resolved"]
                t_passes += int(y_fin)
            task_pass_means.append(t_passes / N_REPEATS)

        mean_rate = round(100.0 * sum(task_pass_means) / max(1, len(task_pass_means)), 2)
        sd_rep = round(math.sqrt(sum((x - mean_rate) ** 2 for x in rep_rates) / max(1, len(rep_rates))), 2)
        n_runs_tot = len(completed_tasks) * N_REPEATS
        strat_summary[st] = {
            "n_tasks": len(completed_tasks),
            "n_independent_repeats": N_REPEATS,
            "per_repeat_resolve_pct": rep_rates,
            "mean_resolve_pct": mean_rate,
            "sd_across_repeats_pp": sd_rep,
            "mean_billed_usd": round(tot_b / max(1, n_runs_tot), 6),
            "mean_raw_usd": round(tot_r / max(1, n_runs_tot), 6),
            "regression_rate_pct": round(100.0 * n_reg / max(1, n_runs_tot), 2),
            "total_escalations": n_esc,
            "escalation_rate_pct": round(100.0 * n_esc / max(1, n_runs_tot), 2),
            "rescued_fail_to_pass": n_rescue,
            "damaged_pass_to_fail": n_damage,
        }

    # Task-level paired bootstrap 95% CI (resampling tasks, NOT 60 pooled runs!)
    def _task_paired_delta(st_a: str, st_b: str) -> Dict[str, Any]:
        diffs = []
        for iid in completed_tasks:
            va = vb = 0.0
            for rep in range(1, N_REPEATS + 1):
                k = f"{iid}::r{rep}"
                r1 = s1_done[k]
                for st_x, is_a in [(st_a, True), (st_b, False)]:
                    trig = (st_x == "Frozen_PE1_Cascade" and r1["pe1_trigger"]) or (st_x == "Frozen_EmptyPatchOnly" and r1["empty_trigger"])
                    y = eval_done[f"stage2_nsga2::{iid}::r{rep}"]["resolved"] if (trig and f"stage2_nsga2::{iid}::r{rep}" in eval_done) else eval_done[f"stage1_staticbest::{iid}::r{rep}"]["resolved"]
                    if is_a:
                        va += float(y) / N_REPEATS
                    else:
                        vb += float(y) / N_REPEATS
            diffs.append(100.0 * (va - vb))
        pt = sum(diffs) / max(1, len(diffs))
        rng = random.Random(20261222)
        boots = sorted(sum(diffs[rng.randrange(len(diffs))] for _ in range(len(diffs))) / len(diffs) for _ in range(3000))
        return {
            "delta_pp": round(pt, 2),
            "task_bootstrap_95ci": [round(boots[int(0.025 * 3000)], 2), round(boots[int(0.975 * 3000)], 2)],
            "tasks_improved": sum(1 for d in diffs if d > 0),
            "tasks_worsened": sum(1 for d in diffs if d < 0),
        }

    tot_b_all, tot_r_all, tot_calls = read_ledger_totals(ledger_path)
    out_obj = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cohort_name": "Fresh_External_Verified_20_x_3Repeats",
        "cohort_ids_sha256": ids_sha,
        "disjoint_from_lite300_dev99_mf50": True,
        "sealed_corpus_boundary_note": "Overlap with sealed external corpora unchecked by policy (zero read of sealed files).",
        "repeat_disclosure": "3 independent repeated runs (temperature=0.2); evaluated hierarchically by task (NOT pooled as 60 independent tasks).",
        "total_billed_usd": round(tot_b_all, 6),
        "total_raw_usd": round(tot_r_all, 6),
        "total_api_calls": tot_calls,
        "stopped_by_fuse": stopped_by_fuse,
        "strategies": strat_summary,
        "hierarchical_task_paired_deltas": {
            "PE1_vs_StaticBest": _task_paired_delta("Frozen_PE1_Cascade", "StaticBest"),
            "EmptyPatchOnly_vs_StaticBest": _task_paired_delta("Frozen_EmptyPatchOnly", "StaticBest"),
            "PE1_vs_EmptyPatchOnly": _task_paired_delta("Frozen_PE1_Cascade", "Frozen_EmptyPatchOnly"),
        },
        "task_ids": completed_tasks,
    }
    json_p = DOCS_DIR / "phase3c_independent_3repeat_summary.json"
    json_p.write_text(json.dumps(out_obj, indent=2, ensure_ascii=False))

    md = [
        "# 大创 Phase 3C 独立外部泛化验证报告：冻结三策略 × 3 次独立重复（Fresh External N=20）",
        "",
        f"- **生成时间 (UTC)**：`{out_obj['generated_at_utc']}`（总实付仅 **`${tot_b_all:.4f}`**，原价 `${tot_r_all:.4f}`，硬熔断触发=`{stopped_by_fuse}`）",
        f"- **外部独立队列**：从官方 `SWE-bench_Verified` 确定性分层抽取 `N={len(completed_tasks)}` 题（SHA-256 = `{ids_sha}`），与 `Lite-300`、`Dev-99` 及 `MultiFile-50` **零交集**；所有策略参数与路由权重完全冻结（零外部再拟合）。",
        "- **层级统计声明**：每题执行 3 次独立重复运行（`temperature=0.2`，诚实称为独立重复而非严格固定随机种子）；所有配对检验与 Bootstrap 95% CI 均按 **20 道独立任务层级**重采样（绝不将 `20×3` 误作 60 个独立任务）。",
        "",
        "## 一、冻结三策略独立外部验证汇总表（共享 Stage 1 轨迹 + 按需 Stage 2 升级）",
        "",
        "| 冻结策略 | 3 次独立重复修复率 (%) | 均值 ± SD (%) | 升级率 | 救援:破坏 | 回归率 | 单次实付 `billed` | 单次原价 `raw` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for st in strategies:
        s = strat_summary[st]
        md.append(
            f"| `{st}` | `{s['per_repeat_resolve_pct']}` | **`{s['mean_resolve_pct']:.2f}% ± {s['sd_across_repeats_pp']:.2f}`** | "
            f"`{s['escalation_rate_pct']:.1f}%` ({s['total_escalations']}) | `{s['rescued_fail_to_pass']}:{s['damaged_pass_to_fail']}` | "
            f"`{s['regression_rate_pct']:.2f}%` | `${s['mean_billed_usd']:.5f}` | `${s['mean_raw_usd']:.5f}` |"
        )
    md += ["", "## 二、任务级配对差异（Task-Clustered Bootstrap 95% CI）", ""]
    for k, v in out_obj["hierarchical_task_paired_deltas"].items():
        md.append(f"- `{k}`: **`{v['delta_pp']:+.2f} pp`**, 95% CI `{v['task_bootstrap_95ci']}` pp（改善任务数 `{v['tasks_improved']}` / 变差任务数 `{v['tasks_worsened']}`）")

    md_p = DOCS_DIR / "PHASE3C_INDEPENDENT_3REPEAT_REPORT.md"
    md_p.write_text("\n".join(md) + "\n")
    (DOCS_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([json_p, md_p])) + "\n"
    )
    print("\n=== PHASE 3C INDEPENDENT 3-REPEAT SUMMARY ===")
    for st in strategies:
        s = strat_summary[st]
        print(f"  {st:24s}: {s['mean_resolve_pct']:5.2f}% ± {s['sd_across_repeats_pp']:.2f} {s['per_repeat_resolve_pct']} | esc={s['total_escalations']} ({s['rescued_fail_to_pass']}:{s['damaged_pass_to_fail']}) | billed=${s['mean_billed_usd']:.5f}")
    print(f"  Total billed=${tot_b_all:.4f} | deltas={out_obj['hierarchical_task_paired_deltas']}")


if __name__ == "__main__":
    main()
