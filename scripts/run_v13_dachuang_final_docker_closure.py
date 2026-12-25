#!/usr/bin/env python3
"""DaChuang V1.3 Complete Official Docker Closure Suite (Exp A + C + B + D).

Runs four decisive, strictly budget-capped official SWE-bench Docker experiments using
the DashScope/Bailian OpenAI-compatible API key via `OPENAI_API_KEY` / `OPENAI_BASE_URL`
(or an optional local env file specified by `DACHUANG_ENV_FILE`):

  Exp A (`bestof3`, ~$0.65): MultiFile-30 Best-of-3 Execution-Grounded Patch Selection
    - Locked N=30 multi-file cohort (`K=3` stochastic candidates, `temp=0.35`, `$0.015 billed` cap).
    - Single-Pass `Pass@1 (mean ± SD)` vs Zero-Oracle `Select@3` vs `Pass@3` Oracle ceiling.

  Exp C (`c1_n30`, ~$0.45): Expanded Pilot C1 on FULL Locked MultiFile-30 Cohort (N=12 -> N=30)
    - Paired `MultiFileClosedLoopController` vs `Base_CacheAware` (`deepseek-v4.1-flash`, `$0.015 billed`).
    - Eliminates V1.2's N=12 small-sample power objection with exact paired McNemar & guard reachability.

  Exp B (`ext30`, ~$0.75): Fresh External N=30 x 3 Repeats (Expanding Phase 3C N=20 -> N=50 x 3 = 150 runs)
    - 30 brand-new unseen SWE-bench Verified tasks strictly disjoint from Lite-300, Dev-99,
      MultiFile-50, and Phase 3C's 20 tasks.
    - Frozen `StaticBest` vs `Frozen_PE1_Cascade` vs `Frozen_EmptyPatchOnly` + hierarchical 95% CI.

  Exp D (`a2_n16`, ~$3.00-$5.00): Unthrottled Thinking-Model Re-test on FULL V2_Pilot_16 (N=16)
    - Tests `deepseek-v4-pro (THINK=ON)` and `qwen3.8-max (THINK=ON)` with `max_wall_s=480.0s`
      (removing V1.2's 200s wall-timeout confound and expanding N=10 -> N=16).

Hard atomic budget fuse: `$15.00 USD` (~109 CNY, strictly under the 280 CNY user ceiling).
Strictly zero modifications to `src/interfaces/schema.py` and zero writes to READONLY_DATA_ROOT.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.run_phase3c_independent_3repeat_validation import (
    DEFAULT_IMAGE_NAMESPACE,
    LITE300_ROOT,
    MF50_PATH,
    MIRRORS_ROOT,
    MODEL_ID,
    PQ_PYTHON,
    PREREG_PATH,
    READONLY_DATA_ROOT,
    SWEBENCH_PYTHON,
    fit_frozen_pe1_gate_on_clean255,
    read_ledger_totals,
)
from scripts.run_tier2_pilot_a2_thinking_models import (
    PILOT16_DS,
    PILOT16_SUMMARY,
    ThinkingLLMClient,
)
from src.evaluation.billing_ledger import BillingLedger
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.docker_interactive_runner import (
    DockerRepairSession,
    DockerTestbedContainer,
    SWEBenchPublicTask,
    ensure_instance_image,
    localize_zero_oracle,
    run_docker_interactive_repair,
    run_docker_vanilla_interactive_ablation,
    run_official_swebench_batch_eval,
)
from src.evaluation.multifile_closed_loop_controller import MultiFileClosedLoopController
from src.evolution.router_v4 import (
    assert_not_in_readonly_root,
    build_feature_vector,
    extract_observable_stage1_signals,
    extract_public_task_features,
)

BAILIAN_ENV_PATH = Path(os.environ.get("DACHUANG_ENV_FILE", ".env"))
OUT_ROOT = REPO_ROOT / "outputs_dachuang/v13_final_closure"
DOCS_DIR = REPO_ROOT / "docs/results/dachuang_v13_final_closure"
P2B_DATASET_PATH = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/verified_multifile_eval_subset.json"
P3C_DATASET_PATH = REPO_ROOT / "outputs_dachuang/phase3c_independent_3repeat/external_fresh_20_eval_dataset.json"
P3C_S1_PATH = REPO_ROOT / "outputs_dachuang/phase3c_independent_3repeat/stage1_checkpoint.jsonl"
P3C_S2_PATH = REPO_ROOT / "outputs_dachuang/phase3c_independent_3repeat/stage2_checkpoint.jsonl"
P3C_EVAL_PATH = REPO_ROOT / "outputs_dachuang/phase3c_independent_3repeat/official_eval_checkpoint.jsonl"

HARD_TOTAL_BUDGET_USD = 15.00  # ~109 CNY, strictly under 280 CNY ceiling
N_CANDIDATES_BO3 = 3
N_EXT_NEW = 30
N_REPEATS_EXT = 3
THINKING_MODELS = ["deepseek-v4-pro", "qwen3.8-max"]


def load_dachuang_env() -> Tuple[str, str]:
    vals: Dict[str, str] = {}
    if BAILIAN_ENV_PATH.exists():
        for line in BAILIAN_ENV_PATH.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            vals[k.strip()] = v.strip().strip('"').strip("'")
    api_key = (os.environ.get("OPENAI_API_KEY") or vals.get("OPENAI_API_KEY", "")).strip()
    base_url = (
        os.environ.get("OPENAI_BASE_URL")
        or vals.get("OPENAI_BASE_URL")
        or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    ).strip()
    if not api_key:
        raise RuntimeError("Missing OPENAI_API_KEY (set via env var or DACHUANG_ENV_FILE).")
    return api_key, base_url


def check_docker_daemon() -> None:
    proc = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=15)
    if proc.returncode != 0:
        raise RuntimeError(f"Docker daemon unreachable: {proc.stderr.strip()}")
    print(f"[Docker] Connected to Docker Engine {proc.stdout.strip()}", flush=True)


def exact_mcnemar_p(n10: int, n01: int) -> float:
    n = n10 + n01
    if n == 0:
        return 1.0
    k = min(n10, n01)
    return min(1.0, 2.0 * sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n))


def task_cluster_bootstrap_ci(diffs: Sequence[float], n_boot: int = 10000, seed: int = 20261225) -> Tuple[float, float]:
    n = len(diffs)
    if n == 0:
        return 0.0, 0.0
    rng = random.Random(seed)
    means = [sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot)]
    means.sort()
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot)]


def _extract_edited_files_from_diff(patch_diff: str) -> List[str]:
    files: List[str] = []
    for line in (patch_diff or "").splitlines():
        if line.startswith("+++ b/"):
            f = line[6:].strip()
            if f and f not in files:
                files.append(f)
    return files


import urllib.error
import ssl

class RetryingLLMClient(LLMClient):
    """LLMClient with resilient exponential backoff on transient SSL/network EOFs."""

    def chat(self, messages: list[dict], model: str | None = None, max_tokens: int | None = None, **kwargs) -> dict:
        last_err: Optional[Exception] = None
        for attempt in range(5):
            try:
                return super().chat(messages, model=model, max_tokens=max_tokens, **kwargs)
            except (urllib.error.URLError, ssl.SSLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = e
                wait_s = min(30.0, 2.0 * (2 ** attempt))
                print(f"  [NET RETRY {attempt+1}/5] {type(e).__name__}: {str(e)[:120]} -> sleep {wait_s:.0f}s", flush=True)
                time.sleep(wait_s)
        assert last_err is not None
        raise last_err


class RetryingThinkingLLMClient(ThinkingLLMClient):
    """ThinkingLLMClient with resilient exponential backoff on transient SSL/network EOFs."""

    def chat(self, messages: list[dict], model: str | None = None, max_tokens: int | None = None, **kwargs) -> dict:
        last_err: Optional[Exception] = None
        for attempt in range(5):
            try:
                return super().chat(messages, model=model, max_tokens=max_tokens, **kwargs)
            except (urllib.error.URLError, ssl.SSLError, TimeoutError, ConnectionError, OSError) as e:
                last_err = e
                wait_s = min(30.0, 2.0 * (2 ** attempt))
                print(f"  [THINK NET RETRY {attempt+1}/5] {type(e).__name__}: {str(e)[:120]} -> sleep {wait_s:.0f}s", flush=True)
                time.sleep(wait_s)
        assert last_err is not None
        raise last_err


def _count_observable_passes(res: Any) -> Tuple[int, int]:
    pytest_ok = 0
    py_ok = 0
    for st in getattr(res, "trace", None) or []:
        if isinstance(st, dict):
            tool = str(st.get("tool") or st.get("action") or "")
            rc = st.get("returncode", st.get("exit_code"))
            ok_flag = st.get("ok")
            if rc == 0 or (rc is None and ok_flag is True):
                if "pytest" in tool:
                    pytest_ok += 1
                elif "python" in tool:
                    py_ok += 1
    if pytest_ok == 0 and getattr(res, "ran_pytest", False):
        # Fallback check if trace omitted rc but ran_pytest was logged
        for st in getattr(res, "trace", None) or []:
            if isinstance(st, dict) and "pytest" in str(st.get("tool", "")) and "passed" in str(st.get("obs_preview", "")).lower() and "failed" not in str(st.get("obs_preview", "")).lower():
                pytest_ok += 1
    return pytest_ok, py_ok


def score_candidate_observable(rec: Dict[str, Any]) -> Tuple[int, int, int, int, int, float]:
    nonempty = 1 if rec.get("patch_nonempty") else 0
    finished = 1 if rec.get("stop_reason") == "agent_finish" else 0
    verified_ok = 1 if (int(rec.get("obs_pytest_passed", 0)) > 0 or int(rec.get("obs_python_passed", 0)) > 0) else 0
    multifile = 1 if len(rec.get("edited_files", [])) >= 2 else 0
    return (nonempty, int(finished and verified_ok), finished, verified_ok, multifile, -float(rec.get("n_steps", 20)))


def grade_batch_official(
    arm_name: str,
    preds: List[Dict[str, str]],
    dataset_path: Path,
    eval_workdir: Path,
) -> Dict[str, Dict[str, Any]]:
    if not preds:
        return {}
    eval_workdir.mkdir(parents=True, exist_ok=True)
    print(f"  [Official Grade] {arm_name}: grading {len(preds)} non-empty patches...", flush=True)
    eout = run_official_swebench_batch_eval(
        predictions=preds,
        model_name=arm_name,
        run_id=f"{arm_name}_eval",
        eval_workdir=eval_workdir,
        dataset_path_or_name=str(dataset_path),
        swebench_python=SWEBENCH_PYTHON,
        namespace=DEFAULT_IMAGE_NAMESPACE,
        max_workers=4,
    )
    return eout.get("per_instance", {}) if isinstance(eout, dict) else {}


# =====================================================================
# EXP A: MultiFile-30 Best-of-3 Execution-Grounded Patch Selection
# =====================================================================
def run_exp_a_multifile30_bestof3(api_key: str, base_url: str, ledger: BillingLedger, ledger_path: Path) -> Dict[str, Any]:
    out_dir = OUT_ROOT / "exp_a_multifile30_bestof3"
    out_dir.mkdir(parents=True, exist_ok=True)
    gen_ckpt = out_dir / "candidates_checkpoint.jsonl"
    eval_ckpt = out_dir / "official_eval_checkpoint.jsonl"

    rows = sorted(json.loads(P2B_DATASET_PATH.read_text(encoding="utf-8")), key=lambda r: r["instance_id"])
    done_gen: Dict[str, Dict[str, Any]] = {}
    if gen_ckpt.exists():
        for line in gen_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_gen[f"{d['instance_id']}::k{d['cand_id']}"] = d

    stopped_by_fuse = False
    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        if all(f"{iid}::k{k}" in done_gen for k in range(1, N_CANDIDATES_BO3 + 1)):
            continue
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_TOTAL_BUDGET_USD:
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
            print(f"[ExpA WARN] Missing image for {iid}", flush=True)
            continue

        print(f"[ExpA Best-of-3] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for k in range(1, N_CANDIDATES_BO3 + 1):
                key = f"{iid}::k{k}"
                if key in done_gen:
                    continue
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_TOTAL_BUDGET_USD:
                    stopped_by_fuse = True
                    break
                container.reset_host_worktree()
                b0, r0, _ = read_ledger_totals(ledger_path)
                client = RetryingLLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                with DockerRepairSession(
                    container=container,
                    localization=loc,
                    task=task,
                    client=client,
                    model_id=MODEL_ID,
                    model_map={MODEL_ID: MODEL_ID},
                    max_steps=20,
                    max_wall_s=180.0,
                    temperature=0.20,
                    max_usd_cap=0.015,
                    cache_aware_usd_cap=True,
                    ast_tool_controller=None,
                    billing_ledger=ledger,
                    billing_phase="v13_exp_a_multifile30_bestof3",
                    billing_workflow_id=f"Build2_CacheAware_k{k}",
                    include_regression_guard=True,
                ) as sess:
                    sess.initialize_fresh()
                    out = sess.run_full(evaluate_hidden=False, check_base_regression=False)
                    res = out[0] if isinstance(out, tuple) else out
                b1, r1, _ = read_ledger_totals(ledger_path)
                pt_ok, py_ok = _count_observable_passes(res)
                patch_diff = res.patch_diff or ""
                rec = {
                    "instance_id": iid,
                    "repo": task.repo,
                    "cand_id": k,
                    "stop_reason": res.stop_reason,
                    "n_steps": res.n_steps,
                    "patch_nonempty": bool(patch_diff.strip()),
                    "edited_files": _extract_edited_files_from_diff(patch_diff),
                    "obs_pytest_passed": pt_ok,
                    "obs_python_passed": py_ok,
                    "patch_diff": patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                }
                with gen_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                done_gen[key] = rec
                print(
                    f"  k={k}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} nonempty={str(rec['patch_nonempty']):5s} "
                    f"files={len(rec['edited_files'])} obs_pt={pt_ok} billed=${rec['billed_usd']:.5f}",
                    flush=True,
                )

    done_eval: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt.exists():
        for line in eval_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_eval[f"{d['instance_id']}::k{d['cand_id']}"] = d

    for k in range(1, N_CANDIDATES_BO3 + 1):
        pending = [
            done_gen[f"{r['instance_id']}::k{k}"]
            for r in rows
            if f"{r['instance_id']}::k{k}" in done_gen and f"{r['instance_id']}::k{k}" not in done_eval
        ]
        if not pending:
            continue
        preds = []
        for p in pending:
            if not p["patch_nonempty"]:
                ev_r = {"instance_id": p["instance_id"], "cand_id": k, "resolved": False, "empty_patch": True, "p2p_failed": 0}
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{p['instance_id']}::k{k}"] = ev_r
            else:
                preds.append({"instance_id": p["instance_id"], "model_name_or_path": f"v13_bo3_k{k}", "model_patch": p["patch_diff"]})
        if preds:
            emap = grade_batch_official(f"v13_bo3_k{k}", preds, P2B_DATASET_PATH, out_dir / f"official_eval_k{k}")
            for p in preds:
                iid = p["instance_id"]
                info = emap.get(iid, {})
                ev_r = {
                    "instance_id": iid,
                    "cand_id": k,
                    "resolved": bool(info.get("resolved", False)),
                    "empty_patch": False,
                    "p2p_failed": int(info.get("p2p_failed", 0) or 0),
                }
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{iid}::k{k}"] = ev_r

    tids = [r["instance_id"] for r in rows if all(f"{r['instance_id']}::k{k}" in done_eval for k in range(1, N_CANDIDATES_BO3 + 1))]
    per_k_res = [sum(1 for t in tids if done_eval[f"{t}::k{k}"]["resolved"]) for k in range(1, N_CANDIDATES_BO3 + 1)]
    per_k_pct = [100.0 * c / max(1, len(tids)) for c in per_k_res]
    pass3_flags = [any(done_eval[f"{t}::k{k}"]["resolved"] for k in range(1, N_CANDIDATES_BO3 + 1)) for t in tids]
    select3_flags = []
    for t in tids:
        best_c = max((done_gen[f"{t}::k{k}"] for k in range(1, N_CANDIDATES_BO3 + 1)), key=score_candidate_observable)
        select3_flags.append(done_eval[f"{t}::k{best_c['cand_id']}"]["resolved"])
    k1_flags = [done_eval[f"{t}::k1"]["resolved"] for t in tids]
    n10 = sum(1 for a, b in zip(select3_flags, k1_flags) if a and not b)
    n01 = sum(1 for a, b in zip(select3_flags, k1_flags) if not a and b)
    tot_b = sum(done_gen[f"{t}::k{k}"]["billed_usd"] for t in tids for k in range(1, N_CANDIDATES_BO3 + 1))
    tot_r = sum(done_gen[f"{t}::k{k}"]["raw_usd"] for t in tids for k in range(1, N_CANDIDATES_BO3 + 1))

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cohort": "MultiFile-Locked-30",
        "n_completed": len(tids),
        "k_candidates": N_CANDIDATES_BO3,
        "stopped_by_fuse": stopped_by_fuse,
        "per_k_resolved": per_k_res,
        "per_k_pct": [round(x, 2) for x in per_k_pct],
        "pass1_mean_pct": round(statistics.mean(per_k_pct), 2) if per_k_pct else 0.0,
        "pass1_sd_pct": round(statistics.pstdev(per_k_pct), 2) if per_k_pct else 0.0,
        "select3_zero_oracle_resolved": sum(select3_flags),
        "select3_zero_oracle_pct": round(100.0 * sum(select3_flags) / max(1, len(tids)), 2),
        "pass3_oracle_resolved": sum(pass3_flags),
        "pass3_oracle_pct": round(100.0 * sum(pass3_flags) / max(1, len(tids)), 2),
        "select3_vs_k1_mcnemar": {"n10": n10, "n01": n01, "exact_p": round(exact_mcnemar_p(n10, n01), 6)},
        "total_billed_usd": round(tot_b, 6),
        "total_raw_usd": round(tot_r, 6),
        "mean_billed_usd_per_task_bo3": round(tot_b / max(1, len(tids)), 6),
        "mean_billed_usd_per_candidate": round(tot_b / max(1, len(tids) * N_CANDIDATES_BO3), 6),
    }
    (DOCS_DIR / "EXP_A_MULTIFILE30_BESTOF3_SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    md = [
        "# 大创 V1.3 收尾实验 A：MultiFile-30 Best-of-3 补丁选择上限与执行验证选择器",
        "",
        f"- **生成时间 (UTC)**：`{summary['generated_at_utc']}`（统一模型 `{MODEL_ID}`，`$0.015 billed/候选`，总实付 **`${summary['total_billed_usd']:.4f}`**）",
        "",
        f"| 策略 | 解决数 (`N={summary['n_completed']}`) | 修复率 (%) | 单题实付 (`billed`) | 说明 |",
        "|---|---:|---:|---:|---|",
        f"| 单次运行 `Pass@1` (3 次重复均值 ± SD) | `{per_k_res}` | **`{summary['pass1_mean_pct']}% ± {summary['pass1_sd_pct']}%`** | `${summary['mean_billed_usd_per_candidate']:.5f}` | 冻结 `Build2_CacheAware` (`temp=0.20`) |",
        f"| **零泄露执行选择器 `Select@3`** | **`{summary['select3_zero_oracle_resolved']}/{summary['n_completed']}`** | **`{summary['select3_zero_oracle_pct']}%`** | `${summary['mean_billed_usd_per_task_bo3']:.5f}` | 仅用容器内可观测执行信号选优（vs k1: `{n10}:{n01}, p={summary['select3_vs_k1_mcnemar']['exact_p']:.4f}`） |",
        f"| **3 候选并集 `Pass@3` Oracle 上限** | **`{summary['pass3_oracle_resolved']}/{summary['n_completed']}`** | **`{summary['pass3_oracle_pct']}%`** | `${summary['mean_billed_usd_per_task_bo3']:.5f}` | 冻结模型 3 次采样的理论补丁选择天花板 |",
    ]
    (DOCS_DIR / "EXP_A_MULTIFILE30_BESTOF3_REPORT.md").write_text("\n".join(md) + "\n")
    return summary


# =====================================================================
# EXP C: Expanded Pilot C1 (Closed-Loop vs Base) on FULL MultiFile-30
# =====================================================================
def run_exp_c_closed_loop_n30(api_key: str, base_url: str, ledger: BillingLedger, ledger_path: Path) -> Dict[str, Any]:
    out_dir = OUT_ROOT / "exp_c_closed_loop_n30"
    out_dir.mkdir(parents=True, exist_ok=True)
    gen_ckpt = out_dir / "gen_checkpoint.jsonl"
    eval_ckpt = out_dir / "official_eval_checkpoint.jsonl"

    rows = sorted(json.loads(P2B_DATASET_PATH.read_text(encoding="utf-8")), key=lambda r: r["instance_id"])
    arms = [("Base_CacheAware", False), ("ClosedLoop_Full", True)]

    done_gen: Dict[str, Dict[str, Any]] = {}
    if gen_ckpt.exists():
        for line in gen_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_gen[f"{d['arm']}::{d['instance_id']}"] = d

    stopped_by_fuse = False
    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        if all(f"{a}::{iid}" in done_gen for a, _ in arms):
            continue
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_TOTAL_BUDGET_USD:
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
            continue

        print(f"[ExpC C1-N30] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for arm_name, use_cl in arms:
                key = f"{arm_name}::{iid}"
                if key in done_gen:
                    continue
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_TOTAL_BUDGET_USD:
                    stopped_by_fuse = True
                    break
                container.reset_host_worktree()
                ctrl = (
                    MultiFileClosedLoopController(
                        arm_name=arm_name,
                        enable_ast_v2=True,
                        enable_dynamic_edit_contract=True,
                        enable_rollback_tool=True,
                        enable_finish_guard=True,
                        max_secondary_files=3,
                        turn0_max_chars=4400,
                    )
                    if use_cl
                    else None
                )
                b0, r0, _ = read_ledger_totals(ledger_path)
                client = RetryingLLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                with DockerRepairSession(
                    container=container,
                    localization=loc,
                    task=task,
                    client=client,
                    model_id=MODEL_ID,
                    model_map={MODEL_ID: MODEL_ID},
                    max_steps=20,
                    max_wall_s=180.0,
                    temperature=0.0,
                    max_usd_cap=0.015,
                    cache_aware_usd_cap=True,
                    billing_ledger=ledger,
                    billing_phase="v13_exp_c_closed_loop_n30",
                    billing_workflow_id=arm_name,
                    ast_tool_controller=ctrl,
                ) as sess:
                    sess.initialize_fresh()
                    out = sess.run_full(evaluate_hidden=False, check_base_regression=False)
                    res = out[0] if isinstance(out, tuple) else out
                b1, r1, _ = read_ledger_totals(ledger_path)
                tel = ctrl.telemetry_dict() if ctrl is not None else {}
                patch_diff = res.patch_diff or ""
                rec = {
                    "arm": arm_name,
                    "instance_id": iid,
                    "repo": task.repo,
                    "stop_reason": res.stop_reason,
                    "n_steps": res.n_steps,
                    "patch_nonempty": bool(patch_diff.strip()),
                    "edited_files": _extract_edited_files_from_diff(patch_diff),
                    "rollbacks": int(tel.get("rollbacks_executed", tel.get("rollback_calls", 0)) or 0),
                    "finish_guard_triggered": int(tel.get("finish_guard_triggered", 0) or 0),
                    "reached_finish": res.stop_reason == "agent_finish",
                    "patch_diff": patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                }
                with gen_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                done_gen[key] = rec
                print(
                    f"  {arm_name:15s}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} nonempty={str(rec['patch_nonempty']):5s} "
                    f"rb={rec['rollbacks']} guard={rec['finish_guard_triggered']} billed=${rec['billed_usd']:.5f}",
                    flush=True,
                )

    done_eval: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt.exists():
        for line in eval_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_eval[f"{d['arm']}::{d['instance_id']}"] = d

    for arm_name, _ in arms:
        pending = [
            done_gen[f"{arm_name}::{r['instance_id']}"]
            for r in rows
            if f"{arm_name}::{r['instance_id']}" in done_gen and f"{arm_name}::{r['instance_id']}" not in done_eval
        ]
        if not pending:
            continue
        preds = []
        for p in pending:
            if not p["patch_nonempty"]:
                ev_r = {"arm": arm_name, "instance_id": p["instance_id"], "resolved": False, "empty_patch": True, "p2p_failed": 0}
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{arm_name}::{p['instance_id']}"] = ev_r
            else:
                preds.append({"instance_id": p["instance_id"], "model_name_or_path": f"v13_c1_{arm_name}", "model_patch": p["patch_diff"]})
        if preds:
            emap = grade_batch_official(f"v13_c1_{arm_name}", preds, P2B_DATASET_PATH, out_dir / f"official_eval_{arm_name}")
            for p in preds:
                iid = p["instance_id"]
                info = emap.get(iid, {})
                ev_r = {
                    "arm": arm_name,
                    "instance_id": iid,
                    "resolved": bool(info.get("resolved", False)),
                    "empty_patch": False,
                    "p2p_failed": int(info.get("p2p_failed", 0) or 0),
                }
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{arm_name}::{iid}"] = ev_r

    tids = [r["instance_id"] for r in rows if all(f"{a}::{r['instance_id']}" in done_eval for a, _ in arms)]
    arm_stats = {}
    for arm_name, _ in arms:
        res_cnt = sum(1 for t in tids if done_eval[f"{arm_name}::{t}"]["resolved"])
        ne_cnt = sum(1 for t in tids if done_gen[f"{arm_name}::{t}"]["patch_nonempty"])
        fin_cnt = sum(1 for t in tids if done_gen[f"{arm_name}::{t}"]["reached_finish"])
        rb_tot = sum(done_gen[f"{arm_name}::{t}"]["rollbacks"] for t in tids)
        g_tot = sum(done_gen[f"{arm_name}::{t}"]["finish_guard_triggered"] for t in tids)
        tot_b = sum(done_gen[f"{arm_name}::{t}"]["billed_usd"] for t in tids)
        arm_stats[arm_name] = {
            "resolved": res_cnt,
            "resolve_pct": round(100.0 * res_cnt / max(1, len(tids)), 2),
            "nonempty": ne_cnt,
            "reached_finish": fin_cnt,
            "rollbacks_total": rb_tot,
            "guard_triggered_total": g_tot,
            "total_billed_usd": round(tot_b, 6),
            "mean_billed_usd": round(tot_b / max(1, len(tids)), 6),
        }
    n10 = sum(1 for t in tids if done_eval[f"ClosedLoop_Full::{t}"]["resolved"] and not done_eval[f"Base_CacheAware::{t}"]["resolved"])
    n01 = sum(1 for t in tids if not done_eval[f"ClosedLoop_Full::{t}"]["resolved"] and done_eval[f"Base_CacheAware::{t}"]["resolved"])

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cohort": "MultiFile-Locked-30 (Expanded C1 N=12 -> N=30)",
        "n_paired": len(tids),
        "stopped_by_fuse": stopped_by_fuse,
        "arms": arm_stats,
        "closedloop_vs_base_mcnemar": {"n10": n10, "n01": n01, "exact_p": round(exact_mcnemar_p(n10, n01), 6)},
    }
    (DOCS_DIR / "EXP_C_CLOSED_LOOP_N30_SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    md = [
        "# 大创 V1.3 收尾实验 C：多文件闭环控制器全量 N=30 扩容配对验证（扩自原 Pilot C1 N=12）",
        "",
        f"- **生成时间 (UTC)**：`{summary['generated_at_utc']}`（统一模型 `{MODEL_ID}`，`$0.015 billed` 缓存感知上限）",
        f"- **配对 McNemar 检验 (`ClosedLoop_Full vs Base_CacheAware`)**：`n10:n01 = {n10}:{n01}`, exact `p = {summary['closedloop_vs_base_mcnemar']['exact_p']:.4f}`",
        "",
        "| 试验臂 | 官方修复 (`N={n}`) | 修复率 (%) | 非空补丁 | 抵达 `finish` | 回滚次数 | Guard 触发 | 单题实付 `billed` |".format(n=len(tids)),
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for a, d in arm_stats.items():
        md.append(
            f"| `{a}` | **`{d['resolved']}/{len(tids)}`** | **`{d['resolve_pct']}%`** | `{d['nonempty']}/{len(tids)}` | `{d['reached_finish']}/{len(tids)}` | `{d['rollbacks_total']}` | `{d['guard_triggered_total']}` | `${d['mean_billed_usd']:.5f}` |"
        )
    (DOCS_DIR / "EXP_C_CLOSED_LOOP_N30_REPORT.md").write_text("\n".join(md) + "\n")
    return summary


# =====================================================================
# EXP B: Fresh External N=30 x 3 Repeats (Unified Fresh-50 with Phase 3C)
# =====================================================================
def build_fresh_ext30_cohort(out_dir: Path) -> Tuple[Path, List[Dict[str, Any]]]:
    cohort_path = out_dir / "external_fresh_30_eval_dataset.json"
    if cohort_path.exists():
        return cohort_path, json.loads(cohort_path.read_text(encoding="utf-8"))

    lite_ids = {t["instance_id"] for t in json.loads((LITE300_ROOT / "public_tasks_300.json").read_text())}
    mf50_ids = {t["instance_id"] for t in json.loads(MF50_PATH.read_text())["tasks"]}
    p3c_ids = {t["instance_id"] for t in json.loads(P3C_DATASET_PATH.read_text())}
    prereg = json.loads(PREREG_PATH.read_text())
    dev99_ov = set(prereg["phase1_loro_routing"]["cohorts"]["primary_clean_255"]["excluded_dev99_ids"])
    exclude = sorted(lite_ids | mf50_ids | p3c_ids | dev99_ov)

    pq_path = glob.glob(
        str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
    )[0]
    imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout

    helper = f"""
import json, random
import pyarrow.parquet as pq
rows = pq.read_table({pq_path!r}).to_pylist()
exclude = set({exclude!r})
imgs = {imgs!r}
cached = [r for r in rows if r['instance_id'] not in exclude and (r['instance_id'].replace('__', '_1776_') in imgs or r['instance_id'] in imgs)]
uncached = [r for r in rows if r['instance_id'] not in exclude and r['instance_id'] not in {{c['instance_id'] for c in cached}}]

def pick_stratified(pool, k, seed):
    by_repo = {{}}
    for r in pool:
        by_repo.setdefault(r['repo'], []).append(r)
    rng = random.Random(seed)
    for rp in by_repo:
        by_repo[rp].sort(key=lambda x: x['instance_id'])
        rng.shuffle(by_repo[rp])
    sel = []
    repos = sorted(by_repo.keys())
    idx = {{r: 0 for r in repos}}
    while len(sel) < k:
        prog = False
        for r in repos:
            if idx[r] < len(by_repo[r]) and len(sel) < k:
                sel.append(by_repo[r][idx[r]])
                idx[r] += 1
                prog = True
        if not prog:
            break
    return sel

selected = pick_stratified(cached, {N_EXT_NEW}, 20261225)
if len(selected) < {N_EXT_NEW}:
    selected += pick_stratified(uncached, {N_EXT_NEW} - len(selected), 20261225)
selected.sort(key=lambda x: x['instance_id'])
open({str(cohort_path)!r}, 'w').write(json.dumps(selected, ensure_ascii=False))
print(f'Selected {{len(selected)}} fresh external tasks (cached={{sum(1 for x in selected if x in cached)}}) across {{len(set(x["repo"] for x in selected))}} repos')
"""
    proc = subprocess.run([PQ_PYTHON, "-c", helper], capture_output=True, text=True, timeout=60, check=True)
    print(f"[ExpB] {proc.stdout.strip()}", flush=True)
    return cohort_path, json.loads(cohort_path.read_text(encoding="utf-8"))


def run_exp_b_fresh_ext30(api_key: str, base_url: str, ledger: BillingLedger, ledger_path: Path) -> Dict[str, Any]:
    out_dir = OUT_ROOT / "exp_b_fresh_ext30"
    out_dir.mkdir(parents=True, exist_ok=True)
    dataset_path, rows = build_fresh_ext30_cohort(out_dir)

    pe1_mdl, pe1_tau = fit_frozen_pe1_gate_on_clean255()
    ext_feats_path = out_dir / "external_30_zero_leakage_features.json"
    if ext_feats_path.exists():
        ext_feats = json.loads(ext_feats_path.read_text(encoding="utf-8"))
    else:
        ext_feats = {}
        for r in rows:
            pub = {k: r[k] for k in ("instance_id", "repo", "base_commit", "problem_statement")}
            ext_feats[r["instance_id"]] = extract_public_task_features(pub, MIRRORS_ROOT)
        ext_feats_path.write_text(json.dumps(ext_feats, indent=2))

    s1_ckpt = out_dir / "stage1_checkpoint.jsonl"
    s2_ckpt = out_dir / "stage2_checkpoint.jsonl"
    eval_ckpt = out_dir / "official_eval_checkpoint.jsonl"

    s1_done: Dict[str, Dict[str, Any]] = {}
    if s1_ckpt.exists():
        for line in s1_ckpt.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                s1_done[f"{d['instance_id']}::r{d['repeat_id']}"] = d
    s2_done: Dict[str, Dict[str, Any]] = {}
    if s2_ckpt.exists():
        for line in s2_ckpt.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                s2_done[f"{d['instance_id']}::r{d['repeat_id']}"] = d

    stopped_by_fuse = False
    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        need = any(
            (f"{iid}::r{rep}" not in s1_done)
            or ((s1_done[f"{iid}::r{rep}"]["pe1_trigger"] or s1_done[f"{iid}::r{rep}"]["empty_trigger"]) and f"{iid}::r{rep}" not in s2_done)
            for rep in range(1, N_REPEATS_EXT + 1)
        )
        if not need:
            continue
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_TOTAL_BUDGET_USD:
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
            print(f"[ExpB WARN] Image unavailable for {iid}", flush=True)
            continue

        print(f"[ExpB Ext-30] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for rep in range(1, N_REPEATS_EXT + 1):
                k = f"{iid}::r{rep}"
                if k not in s1_done:
                    cum_b, _, _ = read_ledger_totals(ledger_path)
                    if cum_b >= HARD_TOTAL_BUDGET_USD:
                        stopped_by_fuse = True
                        break
                    b0, r0, _ = read_ledger_totals(ledger_path)
                    client = RetryingLLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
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
                        billing_phase="v13_exp_b_stage1_staticbest",
                        billing_workflow_id=f"StaticBest_r{rep}",
                    )
                    b1, r1, _ = read_ledger_totals(ledger_path)
                    s1_gen = {
                        "patch_nonempty": bool((res1.patch_diff or "").strip()),
                        "stop_reason": res1.stop_reason,
                        "n_steps": res1.n_steps,
                        "patch_diff": res1.patch_diff or "",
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
                        "patch_diff": s1_gen["patch_diff"],
                        "p_gain": round(p_gain, 4),
                        "pe1_trigger": bool(pe1_trig),
                        "empty_trigger": bool(empty_trig),
                        "billed_usd": round(b1 - b0, 6),
                        "raw_usd": round(r1 - r0, 6),
                    }
                    with s1_ckpt.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec1, ensure_ascii=False) + "\n")
                    s1_done[k] = rec1
                    print(
                        f"  r{rep} S1: steps={rec1['n_steps']:2d} stop={rec1['stop_reason']:12s} nonempty={str(rec1['patch_nonempty']):5s} "
                        f"pe1={str(pe1_trig):5s} billed=${rec1['billed_usd']:.5f}",
                        flush=True,
                    )

                if (s1_done[k]["pe1_trigger"] or s1_done[k]["empty_trigger"]) and k not in s2_done:
                    cum_b, _, _ = read_ledger_totals(ledger_path)
                    if cum_b >= HARD_TOTAL_BUDGET_USD:
                        stopped_by_fuse = True
                        break
                    b0, r0, _ = read_ledger_totals(ledger_path)
                    client = RetryingLLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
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
                        billing_phase="v13_exp_b_stage2_nsga2",
                        billing_workflow_id=f"NSGA2_Hybrid_r{rep}",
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
                        "patch_diff": res2.patch_diff or "",
                        "billed_usd": round(b1 - b0, 6),
                        "raw_usd": round(r1 - r0, 6),
                    }
                    with s2_ckpt.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(rec2, ensure_ascii=False) + "\n")
                    s2_done[k] = rec2
                    print(
                        f"  r{rep} S2: steps={rec2['n_steps']:2d} stop={rec2['stop_reason']:12s} nonempty={str(rec2['patch_nonempty']):5s} "
                        f"billed=${rec2['billed_usd']:.5f}",
                        flush=True,
                    )

    done_eval: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt.exists():
        for line in eval_ckpt.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                done_eval[f"{d['stage']}::{d['instance_id']}::r{d['repeat_id']}"] = d

    for stage, store in [("stage1_staticbest", s1_done), ("stage2_nsga2", s2_done)]:
        for rep in range(1, N_REPEATS_EXT + 1):
            pending = [
                v for v in store.values()
                if v["repeat_id"] == rep and f"{stage}::{v['instance_id']}::r{rep}" not in done_eval
            ]
            if not pending:
                continue
            preds = []
            for p in pending:
                if not p["patch_nonempty"]:
                    ev_r = {"stage": stage, "instance_id": p["instance_id"], "repeat_id": rep, "resolved": False, "p2p_failed": 0}
                    with eval_ckpt.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(ev_r) + "\n")
                    done_eval[f"{stage}::{p['instance_id']}::r{rep}"] = ev_r
                else:
                    preds.append({"instance_id": p["instance_id"], "model_name_or_path": f"v13_{stage}_r{rep}", "model_patch": p["patch_diff"]})
            if preds:
                emap = grade_batch_official(f"v13_{stage}_r{rep}", preds, dataset_path, out_dir / f"official_eval_{stage}_r{rep}")
                for p in preds:
                    iid = p["instance_id"]
                    info = emap.get(iid, {})
                    ev_r = {
                        "stage": stage,
                        "instance_id": iid,
                        "repeat_id": rep,
                        "resolved": bool(info.get("resolved", False)),
                        "p2p_failed": int(info.get("p2p_failed", 0) or 0),
                    }
                    with eval_ckpt.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(ev_r) + "\n")
                    done_eval[f"{stage}::{iid}::r{rep}"] = ev_r

    def eval_cohort(s1_map, s2_map, ev_map, tids):
        strat_res = {s: [] for s in ("StaticBest", "Frozen_PE1_Cascade", "Frozen_EmptyPatchOnly")}
        strat_cost = {s: 0.0 for s in strat_res}
        esc_cnt = {s: 0 for s in strat_res}
        rescue_cnt = {s: 0 for s in strat_res}
        damage_cnt = {s: 0 for s in strat_res}
        per_task_delta_pe1 = []
        for rep in range(1, N_REPEATS_EXT + 1):
            c_stat = c_pe1 = c_emp = 0
            for t in tids:
                k = f"{t}::r{rep}"
                r1 = s1_map[k]
                y1 = bool(ev_map[f"stage1_staticbest::{t}::r{rep}"]["resolved"])
                c_stat += int(y1)
                strat_cost["StaticBest"] += r1["billed_usd"]
                if r1["pe1_trigger"] and k in s2_map and f"stage2_nsga2::{t}::r{rep}" in ev_map:
                    y2 = bool(ev_map[f"stage2_nsga2::{t}::r{rep}"]["resolved"])
                    esc_cnt["Frozen_PE1_Cascade"] += 1
                    strat_cost["Frozen_PE1_Cascade"] += r1["billed_usd"] + s2_map[k]["billed_usd"]
                    rescue_cnt["Frozen_PE1_Cascade"] += int(y2 and not y1)
                    damage_cnt["Frozen_PE1_Cascade"] += int((not y2) and y1)
                    c_pe1 += int(y2)
                else:
                    strat_cost["Frozen_PE1_Cascade"] += r1["billed_usd"]
                    c_pe1 += int(y1)
                if r1["empty_trigger"] and k in s2_map and f"stage2_nsga2::{t}::r{rep}" in ev_map:
                    y2 = bool(ev_map[f"stage2_nsga2::{t}::r{rep}"]["resolved"])
                    esc_cnt["Frozen_EmptyPatchOnly"] += 1
                    strat_cost["Frozen_EmptyPatchOnly"] += r1["billed_usd"] + s2_map[k]["billed_usd"]
                    rescue_cnt["Frozen_EmptyPatchOnly"] += int(y2 and not y1)
                    damage_cnt["Frozen_EmptyPatchOnly"] += int((not y2) and y1)
                    c_emp += int(y2)
                else:
                    strat_cost["Frozen_EmptyPatchOnly"] += r1["billed_usd"]
                    c_emp += int(y1)
            strat_res["StaticBest"].append(100.0 * c_stat / len(tids))
            strat_res["Frozen_PE1_Cascade"].append(100.0 * c_pe1 / len(tids))
            strat_res["Frozen_EmptyPatchOnly"].append(100.0 * c_emp / len(tids))
        for t in tids:
            d_t = 0.0
            for rep in range(1, N_REPEATS_EXT + 1):
                k = f"{t}::r{rep}"
                y1 = 1.0 if ev_map[f"stage1_staticbest::{t}::r{rep}"]["resolved"] else 0.0
                y2 = (1.0 if ev_map[f"stage2_nsga2::{t}::r{rep}"]["resolved"] else 0.0) if (s1_map[k]["pe1_trigger"] and f"stage2_nsga2::{t}::r{rep}" in ev_map) else y1
                d_t += (y2 - y1) / N_REPEATS_EXT
            per_task_delta_pe1.append(100.0 * d_t)
        ci_lo, ci_hi = task_cluster_bootstrap_ci(per_task_delta_pe1)
        n_runs = len(tids) * N_REPEATS_EXT
        return {
            "n_tasks": len(tids),
            "n_runs": n_runs,
            "strategies": {
                s: {
                    "per_repeat_pct": [round(x, 2) for x in strat_res[s]],
                    "mean_pct": round(statistics.mean(strat_res[s]), 2),
                    "sd_pct": round(statistics.pstdev(strat_res[s]), 2),
                    "escalation_count": esc_cnt[s],
                    "escalation_rate_pct": round(100.0 * esc_cnt[s] / n_runs, 2),
                    "rescue_count": rescue_cnt[s],
                    "damage_count": damage_cnt[s],
                    "mean_billed_usd": round(strat_cost[s] / n_runs, 6),
                }
                for s in strat_res
            },
            "pe1_vs_static_delta_pp": round(statistics.mean(per_task_delta_pe1), 2),
            "pe1_vs_static_ci95_pp": [round(ci_lo, 2), round(ci_hi, 2)],
        }

    ext30_tids = sorted(
        r["instance_id"] for r in rows
        if all(f"stage1_staticbest::{r['instance_id']}::r{rep}" in done_eval for rep in range(1, N_REPEATS_EXT + 1))
    )
    res_ext30 = eval_cohort(s1_done, s2_done, done_eval, ext30_tids) if ext30_tids else {}

    comb_s1, comb_s2, comb_ev = dict(s1_done), dict(s2_done), dict(done_eval)
    p3c_tids = []
    if P3C_S1_PATH.exists() and P3C_EVAL_PATH.exists():
        for line in P3C_S1_PATH.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                comb_s1[f"{d['instance_id']}::r{d['repeat_id']}"] = d
                if d["instance_id"] not in p3c_tids:
                    p3c_tids.append(d["instance_id"])
        if P3C_S2_PATH.exists():
            for line in P3C_S2_PATH.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    comb_s2[f"{d['instance_id']}::r{d['repeat_id']}"] = d
        for line in P3C_EVAL_PATH.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                st = d.get("stage", "stage1_staticbest")
                comb_ev[f"{st}::{d['instance_id']}::r{d['repeat_id']}"] = d
    comb_tids = [t for t in sorted(set(ext30_tids) | set(p3c_tids)) if all(f"stage1_staticbest::{t}::r{rep}" in comb_ev for rep in range(1, N_REPEATS_EXT + 1))]
    res_comb50 = eval_cohort(comb_s1, comb_s2, comb_ev, comb_tids) if comb_tids else {}

    summary = {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "stopped_by_fuse": stopped_by_fuse, "fresh_ext30_standalone": res_ext30, "unified_fresh_ext50": res_comb50}
    (DOCS_DIR / "EXP_B_FRESH_EXT50_SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    lines = ["# 大创 V1.3 收尾实验 B：独立外部多仓泛化扩容验证（Fresh-30 + 合并 Fresh-50 × 3 次重复）", "", f"- **生成时间 (UTC)**：`{summary['generated_at_utc']}`", ""]
    for title, block in [("一、新增 Fresh-30 独立队列", res_ext30), ("二、合并 Fresh-50 独立外部总队列（N=50 × 3 = 150 次运行）", res_comb50)]:
        if not block:
            continue
        lines += [
            f"## {title}",
            "",
            f"- 样本：`N={block['n_tasks']}` 题 × 3 次重复 = `{block['n_runs']}` 次官方 Docker 评测；`PE1 vs StaticBest` = **`{block['pe1_vs_static_delta_pp']:+.2f} pp`**, 95% CI `{block['pe1_vs_static_ci95_pp']}`",
            "",
            "| 冻结策略 | 3 次重复 (%) | 均值 ± SD (%) | 升级率 | 救援:破坏 | 单次 `billed` |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for s, d in block["strategies"].items():
            lines.append(f"| `{s}` | `{d['per_repeat_pct']}` | **`{d['mean_pct']}% ± {d['sd_pct']}%`** | `{d['escalation_rate_pct']}%` ({d['escalation_count']}) | `{d['rescue_count']}:{d['damage_count']}` | `${d['mean_billed_usd']:.5f}` |")
        lines.append("")
    (DOCS_DIR / "EXP_B_FRESH_EXT50_REPORT.md").write_text("\n".join(lines) + "\n")
    return summary


# =====================================================================
# EXP D: Unthrottled Thinking-Model Re-test (max_wall_s=480s, FULL N=16)
# =====================================================================
def run_exp_d_unthrottled_thinking_n16(api_key: str, base_url: str, ledger: BillingLedger, ledger_path: Path) -> Dict[str, Any]:
    out_dir = OUT_ROOT / "exp_d_thinking_unthrottled_n16"
    out_dir.mkdir(parents=True, exist_ok=True)
    gen_ckpt = out_dir / "gen_checkpoint.jsonl"
    eval_ckpt = out_dir / "official_eval_checkpoint.jsonl"

    rows = sorted(json.loads(PILOT16_DS.read_text(encoding="utf-8")), key=lambda r: r["instance_id"])
    p16_sum = json.loads(PILOT16_SUMMARY.read_text(encoding="utf-8"))
    flash_res = p16_sum.get("flash_per_task_resolved", {})
    if not flash_res and "per_task" in p16_sum:
        pt = p16_sum["per_task"]
        if isinstance(pt, dict):
            flash_res = {k: bool(v.get("flash_resolved", False)) for k, v in pt.items()}
        elif isinstance(pt, list):
            flash_res = {str(item["instance_id"]): bool(item.get("flash_resolved", False)) for item in pt if isinstance(item, dict) and "instance_id" in item}

    done_gen: Dict[str, Dict[str, Any]] = {}
    if gen_ckpt.exists():
        for line in gen_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_gen[f"{d['model']}::{d['instance_id']}"] = d

    stopped_by_fuse = False
    for idx, row in enumerate(rows, 1):
        iid = row["instance_id"]
        if all(f"{m}::{iid}" in done_gen for m in THINKING_MODELS):
            continue
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_TOTAL_BUDGET_USD:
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
            continue

        print(f"[ExpD A2-Unthrottled-N16] ({idx}/{len(rows)}) {iid} (cum_billed=${cum_b:.4f})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for model_id in THINKING_MODELS:
                key = f"{model_id}::{iid}"
                if key in done_gen:
                    continue
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_TOTAL_BUDGET_USD:
                    stopped_by_fuse = True
                    break
                b0, r0, _ = read_ledger_totals(ledger_path)
                t0 = time.time()
                client = RetryingThinkingLLMClient(api_key=api_key, base_url=base_url, default_model=model_id)
                res, _ = run_docker_vanilla_interactive_ablation(
                    container=container,
                    task=task,
                    localization=loc,
                    client=client,
                    model_id=model_id,
                    model_map={model_id: model_id},
                    max_steps=18,
                    max_wall_s=480.0,  # 2.4x wider wall clock to remove V1.2's 200s Qwen cutoff!
                    temperature=0.0,
                    max_usd_cap=0.45,
                    billing_ledger=ledger,
                    billing_phase="v13_exp_d_thinking_unthrottled_n16",
                    billing_workflow_id=f"ThinkON_{model_id}",
                )
                elapsed = time.time() - t0
                b1, r1, _ = read_ledger_totals(ledger_path)
                patch_diff = res.patch_diff or ""
                rec = {
                    "model": model_id,
                    "instance_id": iid,
                    "repo": task.repo,
                    "flash_baseline_resolved": bool(flash_res.get(iid, False)),
                    "stop_reason": res.stop_reason,
                    "n_steps": res.n_steps,
                    "elapsed_sec": round(elapsed, 2),
                    "patch_nonempty": bool(patch_diff.strip()),
                    "patch_diff": patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                }
                with gen_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                done_gen[key] = rec
                print(
                    f"  {model_id:16s}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:14s} nonempty={str(rec['patch_nonempty']):5s} "
                    f"wall={rec['elapsed_sec']:5.1f}s billed=${rec['billed_usd']:.4f}",
                    flush=True,
                )

    done_eval: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt.exists():
        for line in eval_ckpt.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                done_eval[f"{d['model']}::{d['instance_id']}"] = d

    for model_id in THINKING_MODELS:
        pending = [
            done_gen[f"{model_id}::{r['instance_id']}"]
            for r in rows
            if f"{model_id}::{r['instance_id']}" in done_gen and f"{model_id}::{r['instance_id']}" not in done_eval
        ]
        if not pending:
            continue
        preds = []
        for p in pending:
            if not p["patch_nonempty"]:
                ev_r = {"model": model_id, "instance_id": p["instance_id"], "resolved": False, "empty_patch": True}
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{model_id}::{p['instance_id']}"] = ev_r
            else:
                preds.append({"instance_id": p["instance_id"], "model_name_or_path": f"v13_think_{model_id}", "model_patch": p["patch_diff"]})
        if preds:
            emap = grade_batch_official(f"v13_think_{model_id}", preds, PILOT16_DS, out_dir / f"official_eval_{model_id}")
            for p in preds:
                iid = p["instance_id"]
                info = emap.get(iid, {})
                ev_r = {"model": model_id, "instance_id": iid, "resolved": bool(info.get("resolved", False)), "empty_patch": False}
                with eval_ckpt.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev_r) + "\n")
                done_eval[f"{model_id}::{iid}"] = ev_r

    model_stats = {}
    for model_id in THINKING_MODELS:
        tids = [r["instance_id"] for r in rows if f"{model_id}::{r['instance_id']}" in done_eval]
        res_all = sum(1 for t in tids if done_eval[f"{model_id}::{t}"]["resolved"])
        ne_all = sum(1 for t in tids if done_gen[f"{model_id}::{t}"]["patch_nonempty"])
        wt_all = sum(1 for t in tids if done_gen[f"{model_id}::{t}"]["stop_reason"] == "wall_timeout")
        rescued = sum(1 for t in tids if done_eval[f"{model_id}::{t}"]["resolved"] and not done_gen[f"{model_id}::{t}"]["flash_baseline_resolved"])
        retained = sum(1 for t in tids if done_eval[f"{model_id}::{t}"]["resolved"] and done_gen[f"{model_id}::{t}"]["flash_baseline_resolved"])
        f_fail = sum(1 for t in tids if not done_gen[f"{model_id}::{t}"]["flash_baseline_resolved"])
        f_pass = sum(1 for t in tids if done_gen[f"{model_id}::{t}"]["flash_baseline_resolved"])
        tot_b = sum(done_gen[f"{model_id}::{t}"]["billed_usd"] for t in tids)
        model_stats[model_id] = {
            "n_tasks": len(tids),
            "resolved": res_all,
            "resolve_pct": round(100.0 * res_all / max(1, len(tids)), 2),
            "nonempty": ne_all,
            "wall_timeouts": wt_all,
            "rescued_vs_flash_fail": f"{rescued}/{f_fail}",
            "retained_vs_flash_pass": f"{retained}/{f_pass}",
            "total_billed_usd": round(tot_b, 6),
            "mean_billed_usd": round(tot_b / max(1, len(tids)), 6),
        }

    summary = {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "max_wall_s": 480.0, "stopped_by_fuse": stopped_by_fuse, "models": model_stats}
    (DOCS_DIR / "EXP_D_THINKING_UNTHROTTLED_N16_SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    lines = [
        "# 大创 V1.3 收尾实验 D：放宽墙钟（480s）全量 N=16 深度思考强模型复验（扩自原 Pilot A2 N=10）",
        "",
        f"- **生成时间 (UTC)**：`{summary['generated_at_utc']}`（`max_wall_s = 480.0s`，解除 V1.2 `200s` 截断混杂）",
        "",
        "| 思考模型 (`THINK=ON`) | 总通过 (`N`) | 非空补丁 | 墙钟超时 | 救回 Flash 失败 | 保住 Flash 通过 | 总实付 `billed` | 单题均价 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m, d in model_stats.items():
        lines.append(
            f"| `{m}` | **`{d['resolved']}/{d['n_tasks']} ({d['resolve_pct']}%)`** | `{d['nonempty']}/{d['n_tasks']}` | `{d['wall_timeouts']}/{d['n_tasks']}` | `{d['rescued_vs_flash_fail']}` | `{d['retained_vs_flash_pass']}` | `${d['total_billed_usd']:.4f}` | `${d['mean_billed_usd']:.4f}` |"
        )
    (DOCS_DIR / "EXP_D_THINKING_UNTHROTTLED_N16_REPORT.md").write_text("\n".join(lines) + "\n")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exp", choices=["all", "bestof3", "c1_n30", "ext30", "a2_n16"], default="all")
    args = parser.parse_args()

    # Bypass local VPN/proxy strictly for Alibaba DashScope domestic endpoint to avoid proxy TLS EOF drops
    for env_k in ("NO_PROXY", "no_proxy"):
        cur = os.environ.get(env_k, "")
        add = "dashscope.aliyuncs.com,.aliyuncs.com"
        if "dashscope.aliyuncs.com" not in cur:
            os.environ[env_k] = f"{cur},{add}" if cur else add

    assert_not_in_readonly_root(OUT_ROOT, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_DIR, READONLY_DATA_ROOT)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    check_docker_daemon()
    api_key, base_url = load_dachuang_env()
    ledger_path = OUT_ROOT / "billing_ledger.jsonl"
    ledger = BillingLedger(ledger_path=ledger_path)

    if args.exp in ("all", "bestof3"):
        s = run_exp_a_multifile30_bestof3(api_key, base_url, ledger, ledger_path)
        print("[ExpA DONE]", json.dumps(s, ensure_ascii=False), flush=True)
    if args.exp in ("all", "c1_n30"):
        s = run_exp_c_closed_loop_n30(api_key, base_url, ledger, ledger_path)
        print("[ExpC DONE]", json.dumps(s, ensure_ascii=False), flush=True)
    if args.exp in ("all", "ext30"):
        s = run_exp_b_fresh_ext30(api_key, base_url, ledger, ledger_path)
        print("[ExpB DONE]", json.dumps(s.get("unified_fresh_ext50", {}), ensure_ascii=False), flush=True)
    if args.exp in ("all", "a2_n16"):
        s = run_exp_d_unthrottled_thinking_n16(api_key, base_url, ledger, ledger_path)
        print("[ExpD DONE]", json.dumps(s, ensure_ascii=False), flush=True)

    tot_b, tot_r, n_calls = read_ledger_totals(ledger_path)
    print(f"=== V1.3 DOCKER CLOSURE ALL DONE: calls={n_calls}, billed=${tot_b:.4f}, raw=${tot_r:.4f} ===", flush=True)


if __name__ == "__main__":
    main()
