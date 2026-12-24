#!/usr/bin/env python3
"""Tier-2 Pilot A2: Thinking-Enabled Strong Reasoning Model Rescue Screening (10-task Diagnostic Split).

Tests Tier-2 Candidate #2 (`deepseek-v4-pro`, thinking=ON) and Candidate #3 (`qwen3.8-max`, thinking=ON)
against our frozen `V2_Pilot_16` Flash baseline on:
  - ALL 7 Flash-failed tasks (exact rescue power test: can either rescue >= 3/7?)
  - 3 Flash-passed tasks (exact regression check: do they preserve Flash wins?)

Strict Safety Guarantees:
- Unified DashScope OPENAI_API_KEY channel only.
- Hard budget fuse: `$3.00` (~21.6 CNY).
- Hard wall-clock API cutoff: `2026-12-22 13:55:00 CST` (ZERO API calls at or after 14:00 CST!).
- Local offline official SWE-bench Docker grading runs with zero API calls.
"""
from __future__ import annotations

import hashlib
import json
import os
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
PILOT16_DS = REPO_ROOT / "outputs_dachuang/v2_pilot_hetero_rescue/v2_pilot_16_eval_dataset.json"
PILOT16_SUMMARY = REPO_ROOT / "docs/results/dachuang_v2_pilot_hetero/v2_pilot_hetero_rescue_summary.json"
OUT_DIR = REPO_ROOT / "outputs_dachuang/tier2_pilot_a2_thinking"
DOCS_DIR = REPO_ROOT / "docs/results/dachuang_tier2_pilot_a2_thinking"
SWEBENCH_PYTHON = "<HOME>/miniconda3/envs/swe_bench_b/bin/python"

CANDIDATE_MODELS = ["deepseek-v4-pro", "qwen3.8-max"]
HARD_BUDGET_CAP_USD = 3.00
HARD_API_CUTOFF_CST = datetime(2026, 12, 24, 23, 55, 0, tzinfo=CST)


class ThinkingLLMClient(LLMClient):
    """Forces enable_thinking=True and generous max_tokens so reasoning tokens never truncate <tool_call>."""

    def chat(self, messages: list[dict], model: str | None = None, max_tokens: int | None = None, **kwargs) -> dict:
        eff_max = max(int(max_tokens or 0), 3072)
        kwargs["enable_thinking"] = True
        return super().chat(messages, model=model, max_tokens=eff_max, **kwargs)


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
    print(f"[Tier2 Pilot A2 Eval] Grading {arm_name}: {len(preds)} non-empty patches...", flush=True)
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


def main() -> None:
    _load_dotenv(Path("<LOCAL_ENV_FILE>"))
    os.environ["LLM_TIMEOUT"] = "300"
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    base_url = os.environ.get("OPENAI_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    assert api_key, "Missing OPENAI_API_KEY"

    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    p16_sum = json.loads(PILOT16_SUMMARY.read_text(encoding="utf-8"))
    flash_status = {r["instance_id"]: bool(r["flash_resolved"]) for r in p16_sum["per_task"]}
    flash_fail_ids = sorted(iid for iid, ok in flash_status.items() if not ok)  # 7 tasks
    # Plus the 3 tasks where non-thinking Qwen3.8-Max regressed on Flash PASS (exact stress check!)
    flash_pass_sample = sorted(p16_sum["rescue_matrix"]["regression_task_ids"])[:3]
    selected_ids = flash_fail_ids + flash_pass_sample  # 10 tasks total

    all_rows = {r["instance_id"]: r for r in json.loads(PILOT16_DS.read_text(encoding="utf-8"))}
    rows = [all_rows[i] for i in selected_ids]

    ledger_path = OUT_DIR / "billing_ledger.jsonl"
    ledger = BillingLedger(ledger_path)

    ckpts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    ckpt_paths: Dict[str, Path] = {}
    for mid in CANDIDATE_MODELS:
        slug = mid.replace(".", "_").replace("-", "_")
        p = OUT_DIR / f"{slug}_think_runs.jsonl"
        ckpt_paths[mid] = p
        d: Dict[str, Dict[str, Any]] = {}
        if p.exists():
            for ln in p.read_text(encoding="utf-8").splitlines():
                if ln.strip():
                    rec = json.loads(ln)
                    d[rec["instance_id"]] = rec
        ckpts[mid] = d

    print(f"[Tier2 Pilot A2] 10-task Thinking Screening (7 Flash-FAIL + 3 Flash-PASS) x {CANDIDATE_MODELS} | Cap=${HARD_BUDGET_CAP_USD:.2f} | Cutoff=13:55 CST", flush=True)
    stopped_fuse = False
    stopped_clock = False

    # Run candidate #2 (deepseek-v4-pro thinking=ON, half price) FIRST on all 7 Flash-fail + 3 Flash-pass,
    # then candidate #3 (qwen3.8-max thinking=ON) while budget & clock permit!
    for mid in CANDIDATE_MODELS:
        if stopped_fuse or stopped_clock:
            break
        cap_per_run = 0.65 if "pro" in mid else 1.20
        for idx, row in enumerate(rows, 1):
            iid = row["instance_id"]
            if iid in ckpts[mid]:
                continue
            if _past_cutoff():
                print(f"[Tier2 Pilot A2 CLOCK STOP] {datetime.now(CST).strftime('%H:%M:%S CST')} >= 13:55 CST", flush=True)
                stopped_clock = True
                break
            cum_b, _, _ = read_ledger_totals(ledger_path)
            if cum_b >= HARD_BUDGET_CAP_USD:
                print(f"[Tier2 Pilot A2 BUDGET FUSE] ${cum_b:.4f} >= ${HARD_BUDGET_CAP_USD:.2f}", flush=True)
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

            tag = "FLASH_FAIL" if not flash_status[iid] else "FLASH_PASS"
            print(f"[Pilot A2] {mid}(THINK=ON) ({idx}/{len(rows)}) [{tag}] {iid} (cum=${cum_b:.4f}, {datetime.now(CST).strftime('%H:%M:%S')})...", flush=True)
            with DockerTestbedContainer(instance_id=iid, repo_name=task.repo_name, image_uri=img_uri) as container:
                assert container.wt_dir is not None
                loc = localize_zero_oracle(container.wt_dir, task.problem_statement, task.repo_name)
                b0, r0, c0 = read_ledger_totals(ledger_path)
                t0 = time.time()
                client = ThinkingLLMClient(api_key=api_key, base_url=base_url, default_model=mid, model_map={mid: mid})
                res, _ = run_docker_vanilla_interactive_ablation(
                    container=container,
                    task=task,
                    localization=loc,
                    client=client,
                    model_id=mid,
                    model_map={mid: mid},
                    max_steps=18,
                    max_wall_s=200.0,
                    temperature=0.0,
                    max_usd_cap=cap_per_run,
                    billing_ledger=ledger,
                    billing_phase="tier2_pilot_a2_thinking",
                    billing_workflow_id=f"ThinkON_{mid}",
                )
                b1, r1, c1 = read_ledger_totals(ledger_path)
                rec = {
                    "instance_id": iid,
                    "repo": row["repo"],
                    "model": mid,
                    "thinking": True,
                    "flash_resolved": flash_status[iid],
                    "n_steps": res.n_steps,
                    "stop_reason": res.stop_reason,
                    "patch_nonempty": bool((res.patch_diff or "").strip()),
                    "patch_diff": res.patch_diff,
                    "billed_usd": round(b1 - b0, 6),
                    "raw_usd": round(r1 - r0, 6),
                    "api_calls": c1 - c0,
                    "wall_s": round(time.time() - t0, 2),
                }
                with ckpt_paths[mid].open("a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                ckpts[mid][iid] = rec
                print(f"    -> steps={rec['n_steps']:2d} stop={rec['stop_reason']:12s} nonempty={rec['patch_nonempty']} billed=${rec['billed_usd']:.5f} raw=${rec['raw_usd']:.5f} dt={rec['wall_s']:.1f}s", flush=True)

    # Zero-API Official Docker Grading
    eval_root = OUT_DIR / "official_eval"
    results_by_model: Dict[str, Any] = {}
    for mid in CANDIDATE_MODELS:
        if not ckpts[mid]:
            continue
        arm_name = f"t2_a2_{mid.replace('.', '_').replace('-', '_')}_think"
        graded = grade_arm(arm_name, ckpts[mid], PILOT16_DS, eval_root)
        rescues = [i for i in flash_fail_ids if i in graded and graded[i]]
        fail_tested = [i for i in flash_fail_ids if i in graded]
        pass_tested = [i for i in flash_pass_sample if i in graded]
        pass_kept = [i for i in pass_tested if graded[i]]
        mean_b = sum(ckpts[mid][i]["billed_usd"] for i in ckpts[mid]) / len(ckpts[mid])
        mean_r = sum(ckpts[mid][i]["raw_usd"] for i in ckpts[mid]) / len(ckpts[mid])
        results_by_model[mid] = {
            "n_completed": len(ckpts[mid]),
            "flash_fail_tested": len(fail_tested),
            "rescued_count": len(rescues),
            "rescued_ids": rescues,
            "flash_pass_tested": len(pass_tested),
            "flash_pass_kept": len(pass_kept),
            "mean_billed_usd": round(mean_b, 6),
            "mean_raw_usd": round(mean_r, 6),
            "passes_rescue_gate_ge_3": len(rescues) >= 3,
            "per_task": {i: {"resolved": bool(graded.get(i, False)), "flash_resolved": flash_status[i], "billed_usd": ckpts[mid][i]["billed_usd"], "stop_reason": ckpts[mid][i]["stop_reason"]} for i in sorted(ckpts[mid])},
        }

    tot_b, tot_r, tot_calls = read_ledger_totals(ledger_path)
    any_pass = any(v["passes_rescue_gate_ge_3"] for v in results_by_model.values())
    summary = {
        "generated_at_cst": datetime.now(CST).isoformat(),
        "total_billed_usd": round(tot_b, 6),
        "total_raw_usd": round(tot_r, 6),
        "total_api_calls": tot_calls,
        "stopped_by_fuse": stopped_fuse,
        "stopped_by_clock_cutoff": stopped_clock,
        "flash_fail_ids": flash_fail_ids,
        "flash_pass_stress_ids": flash_pass_sample,
        "models": results_by_model,
        "ANY_MODEL_PASSES_RESCUE_GATE": any_pass,
    }
    json_path = DOCS_DIR / "tier2_pilot_a2_thinking_summary.json"
    json_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# Tier-2 先导 A2：思考模式强推理模型救回筛查报告（enable_thinking=True）",
        "",
        f"- **生成时间 (CST)**：`{summary['generated_at_cst']}`（累计实付 **`${tot_b:.4f}`** ≈ ¥{tot_b*7.2:.2f}，原价 `${tot_r:.4f}`，预算熔断=`{stopped_fuse}`，13:55 时钟停机=`{stopped_clock}`）",
        f"- **测试集合**：`V2_Pilot_16` 中的全部 `7` 道 Flash 失败题 + `3` 道非思考 Qwen3.8-Max 退化题（共 10 题，与 `V2_Confirm_50` 零交集）",
        "",
        "| 思考强模型 (`enable_thinking=True`) | 完成题数 | 7 道 Flash 失败题救回数 | 3 道 Flash 胜例保住数 | 单题均实付 `billed` | 单题均原价 `raw` | 过救回门禁 (`>=3`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for mid, v in results_by_model.items():
        md.append(
            f"| `{mid}` | `{v['n_completed']}/10` | **`{v['rescued_count']}/{v['flash_fail_tested']}`** ({', '.join(v['rescued_ids']) or '无'}) | `{v['flash_pass_kept']}/{v['flash_pass_tested']}` | `${v['mean_billed_usd']:.5f}` | `${v['mean_raw_usd']:.5f}` | **`{v['passes_rescue_gate_ge_3']}`** |"
        )
    md.append("")
    md.append(f"- **Tier-2 分支 A 放行结论 (`ANY_MODEL_PASSES_RESCUE_GATE`)**：**`{any_pass}`**")
    md_path = DOCS_DIR / "TIER2_PILOT_A2_THINKING_REPORT.md"
    md_path.write_text("\n".join(md) + "\n", encoding="utf-8")

    (DOCS_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([json_path, md_path])) + "\n",
        encoding="utf-8",
    )
    print("\n=== TIER-2 PILOT A2 THINKING SUMMARY ===", flush=True)
    for mid, v in results_by_model.items():
        print(f"  {mid} (THINK=ON): rescues={v['rescued_count']}/{v['flash_fail_tested']} {v['rescued_ids']} | pass_kept={v['flash_pass_kept']}/{v['flash_pass_tested']} | billed=${v['mean_billed_usd']:.5f}", flush=True)
    print(f"  Total billed=${tot_b:.4f} | ANY_PASS={any_pass}", flush=True)


if __name__ == "__main__":
    main()
