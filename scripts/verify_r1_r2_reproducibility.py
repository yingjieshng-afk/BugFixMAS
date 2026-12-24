#!/usr/bin/env python3
"""R1 (Offline Independent Recomputation) + R2 (Optional Official Docker Re-Grading Audit) Verifier.

Usage:
  python3 scripts/verify_r1_r2_reproducibility.py --level r1
  python3 scripts/verify_r1_r2_reproducibility.py --level r1_r2
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

READONLY_LITE300 = Path("<BASE_REPO>/outputs/swebench_lite_300")
P1_JSON = REPO_ROOT / "docs/results/dachuang_phase1_loro/phase1_loro_main_results.json"
P2B_GEN = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/paired_gen_checkpoint.jsonl"
P2B_EVAL = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/official_eval_checkpoint.jsonl"
P2B_DATASET = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/verified_multifile_eval_subset.json"
OUT_AUDIT = REPO_ROOT / "docs/results/dachuang_phase3b_attribution/R1_R2_REPRO_AUDIT.json"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"


def run_r1_offline_recomputation() -> dict:
    """R1: Independently recompute Clean-255 counts, PE1 escalation table, schema & all SHA256SUMS."""
    p1 = json.loads(P1_JSON.read_text(encoding="utf-8"))
    dec = p1["primary_clean_255"]["per_task_decisions"]["ModeB_Internal4_Cascade_PRIMARY"]
    clean_ids = sorted(dec.keys())
    clean_sha = hashlib.sha256(("\n".join(clean_ids) + "\n").encode()).hexdigest()
    assert len(clean_ids) == 255
    assert clean_sha == "b6c358dae899e86475f76f71287ddd5096fd7c027eb022853c6b7174148d78ba"

    # Recompute directly from raw frozen eval_checkpoint.jsonl
    id_set = set(clean_ids)
    raw_res = defaultdict(dict)
    for line in (READONLY_LITE300 / "eval_checkpoint.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            if r["instance_id"] in id_set:
                raw_res[r["arm"]][r["instance_id"]] = bool(r.get("resolved"))

    b2_cnt = sum(1 for i in clean_ids if raw_res["Build2_Vanilla_Ablation"][i])
    ns_cnt = sum(1 for i in clean_ids if raw_res["NSGA2_Hybrid_Build2_CUR"][i])
    pe1_cnt = sum(1 for i in clean_ids if (raw_res[dec[i]["stage2"]][i] if dec[i]["stage2"] else raw_res[dec[i]["stage1"]][i]))
    rescued = sum(1 for i in clean_ids if dec[i]["stage2"] and (not raw_res[dec[i]["stage1"]][i]) and raw_res[dec[i]["stage2"]][i])
    damaged = sum(1 for i in clean_ids if dec[i]["stage2"] and raw_res[dec[i]["stage1"]][i] and (not raw_res[dec[i]["stage2"]][i]))
    n_esc = sum(1 for i in clean_ids if dec[i]["stage2"] is not None)

    assert b2_cnt == 129 and ns_cnt == 127 and pe1_cnt == 133 and n_esc == 38 and rescued == 6 and damaged == 2

    # Run core offline script
    proc = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/reproduce_dachuang_offline.py")], capture_output=True, text=True)
    assert proc.returncode == 0, f"Offline repro failed:\n{proc.stdout}\n{proc.stderr}"

    return {
        "level": "R1_offline_recomputation",
        "status": "PASS",
        "clean_255_sha256": clean_sha,
        "recomputed_counts": {
            "Build2_Vanilla_Ablation": b2_cnt,
            "NSGA2_Hybrid_Build2_CUR": ns_cnt,
            "PE1_ModeB_Internal4": pe1_cnt,
            "escalations": n_esc,
            "rescued": rescued,
            "damaged": damaged,
        },
        "offline_verifier_passed": True,
    }


def run_r2_docker_regrade_sample() -> dict:
    """R2: Independently re-grade 4 sampled Phase 2B patches (2 PASS + 2 FAIL) in official Docker."""
    from src.evaluation.docker_interactive_runner import DEFAULT_IMAGE_NAMESPACE, run_official_swebench_batch_eval

    gens = {f"{r['arm']}::{r['instance_id']}": r for l in P2B_GEN.read_text().splitlines() if l.strip() for r in [json.loads(l)]}
    evals = {f"{r['arm']}::{r['instance_id']}": r for l in P2B_EVAL.read_text().splitlines() if l.strip() for r in [json.loads(l)]}

    # Deterministically pick 2 PASS and 2 FAIL non-empty patches from Arm_B_ASTv2
    pass_keys = sorted(k for k, v in evals.items() if k.startswith("Arm_B_ASTv2::") and v.get("resolved") and gens[k]["patch_nonempty"])[:2]
    fail_keys = sorted(k for k, v in evals.items() if k.startswith("Arm_B_ASTv2::") and (not v.get("resolved")) and gens[k]["patch_nonempty"])[:2]
    sample_keys = pass_keys + fail_keys
    preds = [
        {"instance_id": gens[k]["instance_id"], "model_name_or_path": "r2-regrade-audit", "model_patch": gens[k]["patch_diff"]}
        for k in sample_keys
    ]
    run_id = f"dachuang_r2_regrade_{int(time.time())}"
    eout = run_official_swebench_batch_eval(
        predictions=preds,
        model_name="r2-regrade-audit",
        run_id=run_id,
        eval_workdir=REPO_ROOT / "outputs_dachuang/r2_regrade_audit",
        dataset_path_or_name=str(P2B_DATASET),
        swebench_python=SWEBENCH_PYTHON,
        namespace=DEFAULT_IMAGE_NAMESPACE,
        max_workers=2,
    )
    emap = eout.get("per_instance", {})
    checks = []
    matches = 0
    for k in sample_keys:
        iid = gens[k]["instance_id"]
        orig_res = bool(evals[k]["resolved"])
        new_res = bool(emap.get(iid, {}).get("resolved", False))
        ok = (orig_res == new_res)
        if ok:
            matches += 1
        checks.append({"instance_id": iid, "original_resolved": orig_res, "regraded_resolved": new_res, "concordant": ok})
    return {
        "level": "R2_official_docker_regrade_sample",
        "status": "PASS" if matches == len(sample_keys) else "FAIL",
        "concordance": f"{matches}/{len(sample_keys)}",
        "samples": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--level", choices=["r1", "r1_r2"], default="r1")
    args = parser.parse_args()

    res = {"generated_at_utc": datetime.now(timezone.utc).isoformat()}
    res["r1"] = run_r1_offline_recomputation()
    print(f"[R1] {res['r1']['status']} — {res['r1']['recomputed_counts']}")
    if args.level == "r1_r2":
        res["r2"] = run_r2_docker_regrade_sample()
        print(f"[R2] {res['r2']['status']} — concordance={res['r2']['concordance']}")
    OUT_AUDIT.parent.mkdir(parents=True, exist_ok=True)
    OUT_AUDIT.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved R1/R2 audit to {OUT_AUDIT}")


if __name__ == "__main__":
    main()
