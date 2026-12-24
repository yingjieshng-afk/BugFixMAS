#!/usr/bin/env python3
"""Phase 2C Mechanism-Driven Follow-Up Validation: Cache-Aware Billed Cap vs Raw List-Price Cap.

Explicitly labeled as post-Phase-2B mechanistic follow-up (does NOT retroactively overwrite frozen Phase 2B).
Causal design (strictly symmetric across Arm_A_Base and Arm_D_Full on the exact locked N=30 test batch):
- Switching from raw_usd_cap=$0.025 to cache_aware_billed_usd_cap=$0.015 is mathematically a no-op
  for any task that did NOT hit `stop_reason == 'usd_cap'` in Phase 2B (24/30 for Arm_A, 11/30 for Arm_D,
  all of which ended with billed_usd < $0.0085).
- Re-runs ONLY the exact tasks truncated by `usd_cap` in Phase 2B (6 tasks for Arm_A + 19 tasks for Arm_D = 25 runs)
  in official SWE-bench Docker containers with `cache_aware_usd_cap=True, max_usd_cap=0.015, max_steps=20`,
  followed by official `swebench.harness.run_evaluation` F2P+P2P grading.
- Single provider & model locked: DashScope OPENAI_API_KEY / deepseek-v4.1-flash; hard atomic fuse $0.80.
"""
from __future__ import annotations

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
from typing import Any, Dict, List, Mapping, Sequence, Set, Tuple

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
    SWEBenchPublicTask,
    ensure_instance_image,
    localize_zero_oracle,
    remove_instance_images,
    run_official_swebench_batch_eval,
)
from src.evolution.router_v4 import assert_not_in_readonly_root

READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
P2B_DIR = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30"
P2C_DIR = REPO_ROOT / "outputs_dachuang/phase2c_cache_aware_cap"
DOCS_P2B_DIR = REPO_ROOT / "docs/results/dachuang_phase2b_multifile_2x2"
DOCS_P2C_DIR = REPO_ROOT / "docs/results/dachuang_phase2c_cache_aware_cap"
PREREG_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"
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


def main() -> None:
    assert_not_in_readonly_root(P2C_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_P2C_DIR, READONLY_DATA_ROOT)
    P2C_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_P2C_DIR.mkdir(parents=True, exist_ok=True)

    _load_dotenv(Path("<BASE_REPO>/.env"))
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY missing!")

    prereg = json.loads(PREREG_PATH.read_text())
    ids_30: List[str] = list(prereg["phase2_multifile_ablation"]["phase2b_locked_design"]["locked_test_batch"]["ids_30"])
    mf50_by_id = {t["instance_id"]: t for t in json.loads(MF50_PATH.read_text())["tasks"]}
    eval_dataset_path = P2B_DIR / "verified_multifile_eval_subset.json"
    eval_rows_by_id = {r["instance_id"]: r for r in json.loads(eval_dataset_path.read_text())}

    # Load frozen Phase 2B records
    p2b_gen = {}
    for line in (P2B_DIR / "paired_gen_checkpoint.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            p2b_gen[f"{r['arm']}::{r['instance_id']}"] = r
    p2b_eval = {}
    for line in (P2B_DIR / "official_eval_checkpoint.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            p2b_eval[f"{r['arm']}::{r['instance_id']}"] = r

    # Identify EXACT symmetric set of usd_cap-truncated tasks for Arm_A_Base and Arm_D_Full
    arms_spec = [
        ("Arm_A_CacheAwareCap", "Arm_A_Base", False, False),
        ("Arm_D_CacheAwareCap", "Arm_D_Full", True, True),
    ]
    rerun_targets: Dict[str, List[Tuple[str, str, bool, bool]]] = {}
    for new_arm, old_arm, use_ast, use_dyn in arms_spec:
        for iid in ids_30:
            if p2b_gen[f"{old_arm}::{iid}"]["stop_reason"] == "usd_cap":
                rerun_targets.setdefault(iid, []).append((new_arm, old_arm, use_ast, use_dyn))

    tot_target_runs = sum(len(v) for v in rerun_targets.values())
    print(f"[Phase 2C] Symmetric cache-aware billed cap ($0.015 billed): {len(rerun_targets)} tasks, {tot_target_runs} live runs (Arm_A usd_cap={sum(1 for i in ids_30 if p2b_gen[f'Arm_A_Base::{i}']['stop_reason']=='usd_cap')}, Arm_D usd_cap={sum(1 for i in ids_30 if p2b_gen[f'Arm_D_Full::{i}']['stop_reason']=='usd_cap')})", flush=True)

    ledger_path = P2C_DIR / "billing_ledger.jsonl"
    gen_ckpt_path = P2C_DIR / "gen_checkpoint.jsonl"
    eval_ckpt_path = P2C_DIR / "eval_checkpoint.jsonl"
    hard_cap_usd = 0.80

    gen_done: Dict[str, Dict[str, Any]] = {}
    if gen_ckpt_path.exists():
        for line in gen_ckpt_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                gen_done[f"{r['arm']}::{r['instance_id']}"] = r

    ledger = BillingLedger(ledger_path=ledger_path)
    preexisting_imgs = set(
        subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout.splitlines()
    )

    stopped_by_fuse = False
    for idx, iid in enumerate(sorted(rerun_targets.keys()), 1):
        pending = [a for a in rerun_targets[iid] if f"{a[0]}::{iid}" not in gen_done]
        if not pending:
            continue
        cum_b, _, _ = read_ledger_totals(ledger_path)
        if cum_b >= hard_cap_usd:
            print(f"[Phase 2C FUSE] Reached ${cum_b:.4f} >= ${hard_cap_usd:.4f}; stopping safely.", flush=True)
            stopped_by_fuse = True
            break

        row = eval_rows_by_id[iid]
        gold_prod_files = list(mf50_by_id[iid]["prod_files"])
        task = SWEBenchPublicTask(
            instance_id=iid,
            repo=row["repo"],
            base_commit=row["base_commit"],
            version=str(row.get("version", "")),
            problem_statement=str(row["problem_statement"]),
        )
        print(f"[Phase 2C] ({idx}/{len(rerun_targets)}) {iid} (pending={len(pending)}, cum_billed=${cum_b:.4f})...", flush=True)
        ok_img, img_uri, _ = ensure_instance_image(iid, namespace=DEFAULT_IMAGE_NAMESPACE)
        if not ok_img:
            print(f"  [WARN] Image unavailable for {iid}", flush=True)
            continue

        with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
            assert container.wt_dir is not None
            loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
            for new_arm, old_arm, use_ast, use_dyn in pending:
                cum_b, _, _ = read_ledger_totals(ledger_path)
                if cum_b >= hard_cap_usd:
                    stopped_by_fuse = True
                    break
                container.reset_host_worktree()
                b_before, r_before, _ = read_ledger_totals(ledger_path)
                ctrl = (
                    MultiFile2x2Controller(arm_name=new_arm, enable_ast_v2=use_ast, enable_dynamic_edit_contract=use_dyn)
                    if (use_ast or use_dyn)
                    else None
                )
                client = LLMClient(api_key=api_key, base_url=base_url, default_model=MODEL_ID)
                t0 = time.perf_counter()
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
                    ast_tool_controller=ctrl,
                    billing_ledger=ledger,
                    billing_phase="phase2c_cache_aware_cap",
                    billing_workflow_id=new_arm,
                    include_regression_guard=True,
                ) as session:
                    session.initialize_fresh()
                    res, _ = session.run_full(evaluate_hidden=False, check_base_regression=False)
                b_after, r_after, _ = read_ledger_totals(ledger_path)
                edited = _extract_edited_prod_files(res.patch_diff)
                gold_set = set(gold_prod_files)
                sec_gold = set(gold_prod_files[1:])
                tel = ctrl.telemetry_dict() if ctrl else {}
                turn0_files = list(tel.get("turn0_secondary_files") or [])
                all_loc_files = set([loc.primary_relpath] + [p for p, _, _ in loc.top_files[:3]] + turn0_files)
                rec = {
                    "arm": new_arm,
                    "instance_id": iid,
                    "repo": task.repo,
                    "reused_uncapped_from_p2b": False,
                    "gold_prod_files": gold_prod_files,
                    "loc_primary": loc.primary_relpath,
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
                    "telemetry": tel,
                }
                with gen_ckpt_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                gen_done[f"{new_arm}::{iid}"] = rec
                print(
                    f"    {new_arm:22s}: steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} "
                    f"edited={len(edited)} (gold={rec['l3_gold_files_edited']}/{len(gold_prod_files)}) "
                    f"billed=${rec['billed_usd']:.5f} raw=${rec['raw_usd']:.5f}",
                    flush=True,
                )
        if stopped_by_fuse:
            break

    # Official Docker grading for newly generated Phase 2C runs
    eval_done: Dict[str, Dict[str, Any]] = {}
    if eval_ckpt_path.exists():
        for line in eval_ckpt_path.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                eval_done[f"{r['arm']}::{r['instance_id']}"] = r

    for new_arm, _, _, _ in arms_spec:
        to_eval = [v for v in gen_done.values() if v["arm"] == new_arm and f"{new_arm}::{v['instance_id']}" not in eval_done]
        if not to_eval:
            continue
        nonempty = []
        for r in to_eval:
            if not r["patch_nonempty"]:
                ev = {"arm": new_arm, "instance_id": r["instance_id"], "resolved": False, "empty_patch": True, "p2p_failed": 0}
                with eval_ckpt_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev) + "\n")
                eval_done[f"{new_arm}::{r['instance_id']}"] = ev
            else:
                nonempty.append({"instance_id": r["instance_id"], "model_name_or_path": f"bugfixmas-{new_arm.lower()}", "model_patch": r["patch_diff"]})
        if nonempty:
            print(f"[Phase 2C Eval] Official Docker grading {new_arm}: {len(nonempty)} non-empty patches...", flush=True)
            run_id = f"dachuang_p2c_{new_arm.lower()}_{int(time.time())}"
            eval_out = run_official_swebench_batch_eval(
                predictions=nonempty,
                model_name=f"bugfixmas-{new_arm.lower()}",
                run_id=run_id,
                eval_workdir=P2C_DIR / "official_eval",
                dataset_path_or_name=str(eval_dataset_path),
                swebench_python=SWEBENCH_PYTHON,
                namespace=DEFAULT_IMAGE_NAMESPACE,
                max_workers=2,
            )
            emap = eval_out.get("per_instance", {})
            for p in nonempty:
                iid = p["instance_id"]
                info = emap.get(iid, {})
                ev = {
                    "arm": new_arm,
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
                eval_done[f"{new_arm}::{iid}"] = ev

    # Clean up any newly pulled images
    post_imgs = set(
        subprocess.run(["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"], capture_output=True, text=True).stdout.splitlines()
    )
    newly_pulled = sorted(i for i in (post_imgs - preexisting_imgs) if "sweb" in i)
    if newly_pulled:
        remove_instance_images(newly_pulled)

    # Assemble full N=30 matched comparison: (reused uncapped tasks + newly re-run cache-aware cap tasks)
    merged_gen: Dict[str, Dict[str, Any]] = {}
    merged_eval: Dict[str, Dict[str, Any]] = {}
    for new_arm, old_arm, _, _ in arms_spec:
        for iid in ids_30:
            k_new = f"{new_arm}::{iid}"
            k_old = f"{old_arm}::{iid}"
            if k_new in gen_done and k_new in eval_done:
                merged_gen[k_new] = gen_done[k_new]
                merged_eval[k_new] = eval_done[k_new]
            else:
                # Task never hit usd_cap in Phase 2B -> mathematically identical trajectory under billed cap $0.015
                g_copy = dict(p2b_gen[k_old])
                g_copy["arm"] = new_arm
                g_copy["reused_uncapped_from_p2b"] = True
                merged_gen[k_new] = g_copy
                e_copy = dict(p2b_eval[k_old])
                e_copy["arm"] = new_arm
                merged_eval[k_new] = e_copy

    def _agg(arm_name: str, g_src: Mapping[str, Any], e_src: Mapping[str, Any]) -> Dict[str, Any]:
        g_rows = [g_src[f"{arm_name}::{i}"] for i in ids_30]
        e_rows = [e_src[f"{arm_name}::{i}"] for i in ids_30]
        n = len(ids_30)
        n_res = sum(1 for e in e_rows if e["resolved"])
        n_clean = sum(1 for e in e_rows if e["resolved"] and int(e.get("p2p_failed", 0)) == 0)
        tot_b = sum(g["billed_usd"] for g in g_rows)
        tot_r = sum(g["raw_usd"] for g in g_rows)
        return {
            "arm": arm_name,
            "n": n,
            "usd_cap_stops": sum(1 for g in g_rows if g["stop_reason"] == "usd_cap"),
            "empty_patches": sum(1 for g in g_rows if not g["patch_nonempty"]),
            "agent_finish_count": sum(1 for g in g_rows if g["stop_reason"] == "agent_finish"),
            "l3_multifile_edit_count": sum(1 for g in g_rows if g["l3_multifile_edited"]),
            "l3_full_gold_edit_count": sum(1 for g in g_rows if g["l3_full_gold_edited"]),
            "l4_resolved": n_res,
            "l4_resolve_rate_pct": round(100.0 * n_res / n, 2),
            "l4_clean_resolved": n_clean,
            "l4_mean_billed_usd": round(tot_b / n, 6),
            "l4_mean_raw_usd": round(tot_r / n, 6),
            "avg_steps": round(sum(g["n_steps"] for g in g_rows) / n, 2),
            "resolved_ids": [i for i in ids_30 if e_src[f"{arm_name}::{i}"]["resolved"]],
        }

    s_a_raw = _agg("Arm_A_Base", p2b_gen, p2b_eval)
    s_d_raw = _agg("Arm_D_Full", p2b_gen, p2b_eval)
    s_a_cc = _agg("Arm_A_CacheAwareCap", merged_gen, merged_eval)
    s_d_cc = _agg("Arm_D_CacheAwareCap", merged_gen, merged_eval)

    y_a_raw = [p2b_eval[f"Arm_A_Base::{i}"]["resolved"] for i in ids_30]
    y_d_raw = [p2b_eval[f"Arm_D_Full::{i}"]["resolved"] for i in ids_30]
    y_a_cc = [merged_eval[f"Arm_A_CacheAwareCap::{i}"]["resolved"] for i in ids_30]
    y_d_cc = [merged_eval[f"Arm_D_CacheAwareCap::{i}"]["resolved"] for i in ids_30]

    p2c_b, p2c_r, p2c_calls = read_ledger_totals(ledger_path)
    out_obj = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "label": "POST_PHASE2B_MECHANISM_VALIDATION_PHASE2C",
        "disclosure": "Mechanism-driven follow-up testing Cache-Aware Billed Cap ($0.015 billed) symmetrically on all usd_cap-truncated tasks of Arm_A (6 runs) and Arm_D (19 runs); uncapped tasks reused verbatim.",
        "phase2c_live_runs": len(gen_done),
        "phase2c_billed_usd": round(p2c_b, 6),
        "phase2c_raw_usd": round(p2c_r, 6),
        "phase2c_api_calls": p2c_calls,
        "stopped_by_fuse": stopped_by_fuse,
        "arms": {
            "Arm_A_RawCap_P2B": s_a_raw,
            "Arm_D_RawCap_P2B": s_d_raw,
            "Arm_A_CacheAwareCap_P2C": s_a_cc,
            "Arm_D_CacheAwareCap_P2C": s_d_cc,
        },
        "mcnemar": {
            "ArmD_CacheAware_vs_ArmD_Raw": _exact_mcnemar(y_d_cc, y_d_raw),
            "ArmA_CacheAware_vs_ArmA_Raw": _exact_mcnemar(y_a_cc, y_a_raw),
            "ArmD_CacheAware_vs_ArmA_CacheAware": _exact_mcnemar(y_d_cc, y_a_cc),
        },
    }
    json_p = DOCS_P2C_DIR / "phase2c_cache_aware_cap_summary.json"
    json_p.write_text(json.dumps(out_obj, indent=2, ensure_ascii=False))

    md = [
        "# 大创 Phase 2C 机制闭环验证报告：缓存感知实付熔断（Cache-Aware Billed Cap）对多文件修复的因果效应",
        "",
        f"- **生成时间 (UTC)**：`{out_obj['generated_at_utc']}`",
        f"- **实验定位声明**：本实验为 **Phase 2B 后置机制验证（Mechanism-Driven Follow-Up）**，不覆盖已冻结的 Phase 2B 2×2 主表。严格对称地对 Phase 2B 中因原始标价 `$0.025 raw` 被截断的全部任务（`Arm_A` 6 题 + `Arm_D` 19 题 = `25` 次在线 Docker 运行，实付仅 **`${p2c_b:.4f}`**）改用缓存感知实付熔断（`cache_aware_usd_cap=True, max_usd_cap=$0.015 billed`），未触发截断的任务保持原结果不变。",
        "",
        "## 一、原始标价熔断 vs 缓存感知实付熔断（`N=30` 锁定批，同模型 `deepseek-v4.1-flash`）",
        "",
        "| 试验臂 | 熔断口径 | `usd_cap` 截断率 | 空补丁数 | L3 多文件编辑 | L3 完整金标编辑 | **L4 官方修复率** | 单题 `billed` | 单题 `raw` | 平均步数 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for label, s, cap_str in [
        ("Arm_A_Base (P2B)", s_a_raw, "`$0.025 raw`"),
        ("Arm_D_Full (P2B)", s_d_raw, "`$0.025 raw`"),
        ("**Arm_A_CacheAwareCap (P2C)**", s_a_cc, "**`$0.015 billed`**"),
        ("**Arm_D_CacheAwareCap (P2C)**", s_d_cc, "**`$0.015 billed`**"),
    ]:
        md.append(
            f"| {label} | {cap_str} | `{s['usd_cap_stops']}/30` ({100*s['usd_cap_stops']/30:.1f}%) | `{s['empty_patches']}/30` | "
            f"`{s['l3_multifile_edit_count']}/30` | `{s['l3_full_gold_edit_count']}/30` | "
            f"**`{s['l4_resolved']}/30 ({s['l4_resolve_rate_pct']:.2f}%)`** | `${s['l4_mean_billed_usd']:.5f}` | `${s['l4_mean_raw_usd']:.5f}` | `{s['avg_steps']:.1f}` |"
        )
    md += ["", "## 二、配对精确 McNemar 检验", ""]
    for k, v in out_obj["mcnemar"].items():
        md.append(f"- `{k}`: `n10:n01 = {v['n10_a_only']}:{v['n01_b_only']}` (`Δ={v['delta_pp']:+.2f} pp`, exact McNemar `p={v['p_value']:.6f}`)")
    md_p = DOCS_P2C_DIR / "PHASE2C_CACHE_AWARE_CAP_REPORT.md"
    md_p.write_text("\n".join(md) + "\n")

    sha_lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([json_p, md_p])]
    (DOCS_P2C_DIR / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n")

    print("\n=== PHASE 2C SUMMARY ===")
    for k, s in out_obj["arms"].items():
        print(f"  {k:26s}: resolved={s['l4_resolved']:2d}/30 ({s['l4_resolve_rate_pct']:5.2f}%) usd_cap={s['usd_cap_stops']:2d} empty={s['empty_patches']:2d} mf_edit={s['l3_multifile_edit_count']:2d} full_gold={s['l3_full_gold_edit_count']:2d} billed=${s['l4_mean_billed_usd']:.5f}")
    print(f"  Phase 2C billed=${p2c_b:.4f}, raw=${p2c_r:.4f} | McNemar={out_obj['mcnemar']}")


if __name__ == "__main__":
    main()
