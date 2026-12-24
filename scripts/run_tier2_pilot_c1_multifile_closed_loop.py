#!/usr/bin/env python3
"""Tier-2 Pilot C1: Multi-File Closed-Loop Verification & Automatic Rollback Pilot (N=12 Paired).

Directly tests Tier-2 Direction C (`MultiFileClosedLoopController`: AST v2 + Pre-Bug Co-Change +
Dynamic Edit Scope + Pre-Edit Snapshot Stack + `rollback_last_edit` + Pre-Finish Verification Guard)
against matched-budget `Base_CacheAware` on 12 deterministic multi-file tasks from `MultiFile-Verified-Clean-46`
under unified cache-aware billed cap (`$0.015 billed/task`, `deepseek-v4.1-flash`).

Safety fuses:
- Hard budget fuse: `$0.50` (~3.6 CNY).
- Hard wall-clock API cutoff: `2026-12-22 13:55:00 CST`.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.billing_ledger import BillingLedger
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.docker_interactive_runner import (
    DEFAULT_IMAGE_NAMESPACE,
    DockerRepairSession,
    DockerTestbedContainer,
    SWEBenchPublicTask,
    ensure_instance_image,
    localize_zero_oracle,
    run_official_swebench_batch_eval,
)
from src.evaluation.multifile_closed_loop_controller import MultiFileClosedLoopController
from src.evolution.router_v4 import assert_not_in_readonly_root

CST = timezone(timedelta(hours=8))
READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
PREREG_V1_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/tier2_pilot_c1_closed_loop"
DOCS_DIR = REPO_ROOT / "docs/results/dachuang_tier2_pilot_c1_closed_loop"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"
PQ_PYTHON = "<BASE_REPO>/outputs/swebench_lite_300/external_agentless/.venv/bin/python"

MODEL_ID = "deepseek-v4.1-flash"
N_PILOT_MF = 12
HARD_BUDGET_CAP_USD = 0.40
HARD_API_CUTOFF_CST = datetime(2026, 12, 24, 23, 55, 0, tzinfo=CST)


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


def _past_cutoff() -> bool:
    return datetime.now(CST) >= HARD_API_CUTOFF_CST


def read_ledger_totals(ledger_path: Path) -> Tuple[float, float, int]:
    if not ledger_path.exists():
        return 0.0, 0.0, 0
    tb = tr = 0.0
    c = 0
    for ln in ledger_path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            tb += float(r.get("billed_usd") or 0.0)
            tr += float(r.get("raw_usd") or 0.0)
            c += 1
    return tb, tr, c


def grade_arm(arm_name: str, recs: Dict[str, Dict[str, Any]], dataset_path: Path, eval_root: Path) -> Dict[str, bool]:
    cached = eval_root / arm_name / f"{arm_name}.{arm_name}_eval.json"
    if cached.exists():
        res_ids = set(json.loads(cached.read_text()).get("resolved_ids", []))
        return {iid: (iid in res_ids) for iid in recs}
    preds = [
        {"instance_id": iid, "model_name_or_path": arm_name, "model_patch": rec["patch_diff"]}
        for iid, rec in sorted(recs.items())
        if (rec.get("patch_diff") or "").strip()
    ]
    if not preds:
        return {iid: False for iid in recs}
    print(f"[Tier2 Pilot C1 Eval] Grading {arm_name}: {len(preds)} non-empty patches...", flush=True)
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
    return {iid: bool(emap.get(iid, {}).get("resolved", False)) for iid in recs}


def run_one_arm(
    *,
    container: DockerTestbedContainer,
    task: SWEBenchPublicTask,
    loc: Any,
    client: LLMClient,
    ledger: BillingLedger,
    arm_name: str,
    use_closed_loop: bool,
) -> Tuple[Any, Dict[str, Any]]:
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
        if use_closed_loop
        else None
    )
    with DockerRepairSession(
        container=container,
        localization=loc,
        task=task,
        client=client,
        model_id=MODEL_ID,
        model_map={MODEL_ID: MODEL_ID},
        max_steps=20,
        max_wall_s=160.0,
        temperature=0.0,
        max_usd_cap=0.015,
        cache_aware_usd_cap=True,
        billing_ledger=ledger,
        billing_phase="tier2_pilot_c1_multifile",
        billing_workflow_id=arm_name,
        ast_tool_controller=ctrl,
    ) as session:
        session.initialize_fresh()
        out = session.run_full()
        res = out[0] if isinstance(out, tuple) else out
    tel = ctrl.telemetry_dict() if ctrl is not None else {"arm_name": arm_name}
    return res, tel


def main() -> None:
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    assert api_key, "Missing OPENAI_API_KEY"

    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    # Build deterministic 12-task multi-file dataset from official SWE-bench_Verified parquet (Clean-46 subset cached in Docker)
    c1_ds = OUT_DIR / "tier2_c1_multifile_12_eval_dataset.json"
    if not c1_ds.exists():
        prereg_v1 = json.loads(PREREG_V1_PATH.read_text(encoding="utf-8"))
        clean46_ids = sorted(prereg_v1["phase2_multifile_ablation"]["test_set_clean_46"]["ids"])
        pq_path = glob.glob(
            str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
        )[0]
        imgs = subprocess.run(["docker", "images", "--format", "{{.Repository}}"], capture_output=True, text=True).stdout
        helper = f"""
import json
from collections import defaultdict
import pyarrow.parquet as pq
keep = set({json.dumps(clean46_ids)})
imgs = {json.dumps(imgs)}
rows = [r for r in pq.read_table({json.dumps(pq_path)}).to_pylist() if r["instance_id"] in keep and r["instance_id"].replace("__", "_1776_").lower() in imgs]
by_repo = defaultdict(list)
for r in sorted(rows, key=lambda x: x["instance_id"]):
    by_repo[r["repo"]].append(r)
sel = []
repos = sorted(by_repo.keys())
while len(sel) < {N_PILOT_MF}:
    prog = False
    for repo in repos:
        if by_repo[repo] and len(sel) < {N_PILOT_MF}:
            sel.append(by_repo[repo].pop(0))
            prog = True
    if not prog:
        break
print(json.dumps(sel))
"""
        proc = subprocess.run([PQ_PYTHON, "-c", helper], capture_output=True, text=True, check=True)
        selected = json.loads(proc.stdout)
        c1_ds.write_text(json.dumps(selected, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        selected = json.loads(c1_ds.read_text(encoding="utf-8"))

    ledger_path = OUT_DIR / "billing_ledger.jsonl"
    ledger = BillingLedger(ledger_path)

    arms = [("Base_CacheAware", False), ("ClosedLoop_Full", True)]
    ckpts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    ckpt_paths: Dict[str, Path] = {}
    for arm_name, _ in arms:
        p = OUT_DIR / f"{arm_name}.jsonl"
        ckpt_paths[arm_name] = p
        d: Dict[str, Dict[str, Any]] = {}
        if p.exists():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    rec = json.loads(ln)
                    d[rec["instance_id"]] = rec
        ckpts[arm_name] = d

    print(f"[Tier2 Pilot C1] Paired N={len(selected)} multi-file tasks (Base vs ClosedLoop_Full, cache-aware $0.015 billed) | Cutoff=13:55 CST", flush=True)
    stopped_fuse = False
    stopped_clock = False

    for idx, row in enumerate(selected, 1):
        iid = row["instance_id"]
        if all(iid in ckpts[a] for a, _ in arms):
            continue
        if _past_cutoff():
            stopped_clock = True
            break
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= HARD_BUDGET_CAP_USD:
            stopped_fuse = True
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

        print(f"[Pilot C1] ({idx}/{len(selected)}) {iid} (cum=${cum_b:.4f}, {datetime.now(CST).strftime('%H:%M:%S')})...", flush=True)
        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for arm_name, use_cl in arms:
                if iid in ckpts[arm_name]:
                    continue
                if _past_cutoff():
                    stopped_clock = True
                    break
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= HARD_BUDGET_CAP_USD:
                    stopped_fuse = True
                    break
                b0, r0, _ = read_ledger_totals(ledger_path)
                t0 = time.time()
                client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID, model_map={MODEL_ID: MODEL_ID})
                res, tel = run_one_arm(
                    container=container,
                    task=task,
                    loc=loc,
                    client=client,
                    ledger=ledger,
                    arm_name=arm_name,
                    use_closed_loop=use_cl,
                )
                b1, r1, _ = read_ledger_totals(ledger_path)
                rec = {
                    "instance_id": iid,
                    "repo": row["repo"],
                    "arm": arm_name,
                    "n_steps": res.n_steps,
                    "stop_reason": res.stop_reason,
                    "patch_nonempty": bool((res.patch_diff or "").strip()),
                    "patch_diff": res.patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                    "wall_s": round(time.time() - t0, 2),
                    "telemetry": tel,
                }
                with ckpt_paths[arm_name].open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                ckpts[arm_name][iid] = rec
                print(
                    f"    {arm_name:16s}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} nonempty={rec['patch_nonempty']} "
                    f"billed=${rec['billed_usd']:.5f} guard={tel.get('finish_guard_triggered', 0)} rb={tel.get('rollback_calls', 0)}",
                    flush=True,
                )

    paired_ids = sorted(set(ckpts["Base_CacheAware"].keys()) & set(ckpts["ClosedLoop_Full"].keys()))
    eval_root = OUT_DIR / "official_eval"
    base_res = grade_arm("t2_c1_base", {k: ckpts["Base_CacheAware"][k] for k in paired_ids}, c1_ds, eval_root)
    cl_res = grade_arm("t2_c1_closedloop", {k: ckpts["ClosedLoop_Full"][k] for k in paired_ids}, c1_ds, eval_root)

    n = len(paired_ids)
    base_pass = sum(1 for i in paired_ids if base_res.get(i))
    cl_pass = sum(1 for i in paired_ids if cl_res.get(i))
    n10 = [i for i in paired_ids if cl_res.get(i) and (not base_res.get(i))]
    n01 = [i for i in paired_ids if base_res.get(i) and (not cl_res.get(i))]
    guard_hits = sum(int(ckpts["ClosedLoop_Full"][i]["telemetry"].get("finish_guard_triggered", 0)) for i in paired_ids)
    rb_calls = sum(int(ckpts["ClosedLoop_Full"][i]["telemetry"].get("rollback_calls", 0)) for i in paired_ids)
    mean_b_base = sum(ckpts["Base_CacheAware"][i]["billed_usd"] for i in paired_ids) / n if n else 0.0
    mean_b_cl = sum(ckpts["ClosedLoop_Full"][i]["billed_usd"] for i in paired_ids) / n if n else 0.0
    tot_b, tot_r, tot_calls = read_ledger_totals(ledger_path)

    go_c = (cl_pass > base_pass) and (len(n10) > len(n01))
    summary = {
        "generated_at_cst": datetime.now(CST).isoformat(),
        "n_paired": n,
        "total_billed_usd": round(tot_b, 6),
        "total_raw_usd": round(tot_r, 6),
        "total_api_calls": tot_calls,
        "stopped_by_fuse": stopped_fuse,
        "stopped_by_clock_cutoff": stopped_clock,
        "Base_CacheAware": {"resolved": base_pass, "resolve_pct": round(100.0 * base_pass / n, 2) if n else 0.0, "mean_billed_usd": round(mean_b_base, 6)},
        "ClosedLoop_Full": {
            "resolved": cl_pass,
            "resolve_pct": round(100.0 * cl_pass / n, 2) if n else 0.0,
            "mean_billed_usd": round(mean_b_cl, 6),
            "finish_guard_triggers": guard_hits,
            "rollback_calls": rb_calls,
        },
        "paired_delta_pp": round(100.0 * (cl_pass - base_pass) / n, 2) if n else 0.0,
        "n10_closedloop_wins": n10,
        "n01_base_wins": n01,
        "GO_FOR_BRANCH_C_SCALE": go_c,
    }
    json_path = DOCS_DIR / "tier2_pilot_c1_closed_loop_summary.json"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# Tier-2 先导 C1：多文件闭环验证与自动回滚机制先导报告（配对 N=12）",
        "",
        f"- **生成时间 (CST)**：`{summary['generated_at_cst']}`（累计实付 **`${tot_b:.4f}`** ≈ ¥{tot_b*7.2:.2f}，原价 `${tot_r:.4f}`，13:55 停机=`{stopped_clock}`）",
        f"- **统一预算与模型**：`{MODEL_ID}`，两臂严格统一缓存感知实付上限 `$0.015 billed/task`",
        "",
        "| 实验臂 | 官方 Docker 修复数 | 修复率 (%) | 均实付 `billed` | 闭环守卫触发 | 自动回滚调用 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| `Base_CacheAware` | `{base_pass}/{n}` | `{summary['Base_CacheAware']['resolve_pct']:.2f}%` | `${mean_b_base:.5f}` | — | — |",
        f"| **`ClosedLoop_Full`** | **`{cl_pass}/{n}`** | **`{summary['ClosedLoop_Full']['resolve_pct']:.2f}%`** | `${mean_b_cl:.5f}` | `{guard_hits}` | `{rb_calls}` |",
        "",
        f"- **配对胜负 (`n10 : n01`)**：**`{len(n10)} : {len(n01)}`**（净增益 **`{summary['paired_delta_pp']:+.2f} pp`**；ClosedLoop 独胜 `{n10 or '无'}`；Base 独胜 `{n01 or '无'}`）",
        f"- **Tier-2 分支 C 放行结论 (`GO_FOR_BRANCH_C_SCALE`)**：**`{go_c}`**",
    ]
    md_path = DOCS_DIR / "TIER2_PILOT_C1_CLOSED_LOOP_REPORT.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    (DOCS_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([json_path, md_path])) + "\n",
        encoding="utf-8",
    )
    print("\n=== TIER-2 PILOT C1 CLOSED-LOOP SUMMARY ===", flush=True)
    print(f"  Paired N={n} | Base={base_pass}/{n} ({summary['Base_CacheAware']['resolve_pct']:.2f}%) vs ClosedLoop={cl_pass}/{n} ({summary['ClosedLoop_Full']['resolve_pct']:.2f}%) | n10:n01={len(n10)}:{len(n01)} | guard={guard_hits} rb={rb_calls} | billed=${tot_b:.4f} | GO={go_c}", flush=True)


if __name__ == "__main__":
    main()
