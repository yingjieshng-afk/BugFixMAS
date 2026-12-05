#!/usr/bin/env python3
"""Stage 4 Astra Audit 3 + Build 2 Crossed Mechanism Triage.

Tests our new Bounded Execution-Guided Multi-File Interactive Repair Agent (`Build 2`) on 20
explicit-contract Confirm-196 D1 tasks that scored **0/20 (0.0%)** across ALL 10 static single-turn
attempts (`STOP` + `A0` + `A2` + `A3v3` × 3):
  - 10 Non-Challenge (`single-file & <=r35`) all-zero tasks
  - 10 Challenge (`multi_file` / `>r35`) all-zero tasks (incl. 7 multi-file tasks across 3 repos!)

Crossed Model Comparison (100% DashScope OPENAI_API_KEY; ZERO GPT Advisor usage):
  - `B2_Flash`: Bounded Interactive Loop (`max_steps=12`) + `Qwen3-8B` (`deepseek-v4.1-flash`)
  - `B2_Plus`:  Bounded Interactive Loop (`max_steps=12`) + `DeepSeek-V4-Flash` (`qwen-plus`)

Logs exact failure diagnostics (`read_base_test`, `ran_pytest`, `ran_python`, `edits_applied`,
`edit_match_failures`, `syntax_reverts`, `files_edited`, `stop_reason`, `usd`, `wall_s`) so we
immediately separate tool/loop gains from model reasoning gains.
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
from scripts.run_stage3_snapshot_harvest import assert_dashscope_only_channel
from src.dataset.native_mined_confirm_tasks import build_f2p_evaluator_with_confirm
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.interactive_repair_agent import run_interactive_repair

OUT_DIR = PROJECT_ROOT / "outputs" / "stage4_build2_triage"
REPORT_DIR = PROJECT_ROOT / "docs" / "results" / "stage4_build2"

# 20 explicit-contract Confirm-196 D1 tasks that were 0/10 under static single-turn retries
NON_CHALLENGE_10: tuple[str, ...] = (
    "sympy__sympy-30514",
    "sympy__sympy-30575",
    "sympy__sympy-30950",
    "sympy__sympy-c58b1641f",
    "sympy__sympy-c694151f9",
    "sympy__sympy-c6bc5cbb1",
    "sympy__sympy-cee5150f9",
    "sympy__sympy-cf28b6da3",
    "sympy__sympy-30711",
    "sympy__sympy-30776",
)
CHALLENGE_10: tuple[str, ...] = (
    "astropy__astropy-ce6180fef",
    "sqlfluff__sqlfluff-8615",
    "sqlfluff__sqlfluff-8796",
    "sympy__sympy-30590",
    "sympy__sympy-30680",
    "sympy__sympy-31044",
    "sympy__sympy-c2056b30d",
    "sympy__sympy-c7d16ea06",
    "sympy__sympy-cbb515afe",
    "sympy__sympy-cfbb63340",
)
TRIAGE_20: tuple[str, ...] = NON_CHALLENGE_10 + CHALLENGE_10

ARMS: tuple[tuple[str, str], ...] = (
    ("B2_Flash", "Qwen3-8B"),
    ("B2_Plus", "DeepSeek-V4-Flash"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 4 Astra Audit 3 + Build 2 Crossed Triage (20 all-zero tasks)")
    parser.add_argument("--max-steps", type=int, default=16)
    parser.add_argument("--max-wall-s", type=float, default=210.0)
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--arms", type=str, default="B2_Flash,B2_Plus")
    args = parser.parse_args()

    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()
    probe = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(probe)

    wanted_arms = {a.strip() for a in args.arms.split(",") if a.strip()}
    active_arms = [(name, mid) for name, mid in ARMS if name in wanted_arms]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    jsonl_path = OUT_DIR / "triage20_results.jsonl"

    done_keys: set[tuple[str, str]] = set()
    existing_rows: list[dict[str, Any]] = []
    if jsonl_path.exists():
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if int(r.get("in_tokens", 0)) > 0 or int(r.get("out_tokens", 0)) > 0:
                done_keys.add((str(r["arm"]), str(r["task_id"])))
                existing_rows.append(r)

    f2p = build_f2p_evaluator_with_confirm(timeout_sec=args.timeout_sec)

    jobs_by_repo: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for arm_name, model_id in active_arms:
        for tid in TRIAGE_20:
            if (arm_name, tid) not in done_keys:
                repo = str(f2p.tasks[tid].repo_name)
                jobs_by_repo[repo].append((arm_name, model_id, tid))

    total_pending = sum(len(v) for v in jobs_by_repo.values())
    print(
        f"[BUILD2-TRIAGE] tasks={len(TRIAGE_20)} arms={[a[0] for a in active_arms]} "
        f"resumed={len(done_keys)} pending={total_pending}",
        flush=True,
    )

    lock = threading.Lock()
    completed = 0
    errors: list[str] = []
    t0 = time.perf_counter()

    def _worker(repo: str, jobs: list[tuple[str, str, str]]) -> None:
        nonlocal completed
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)
        for arm_name, model_id, tid in jobs:
            spec = f2p.tasks[tid]
            res = run_interactive_repair(
                spec=spec,
                f2p=f2p,
                client=local_client,
                model_id=model_id,
                model_map=HETERO_MODEL_MAP,
                max_steps=args.max_steps,
                max_wall_s=args.max_wall_s,
                temperature=args.temperature,
                give_target_hint=True,
            )
            if res.in_tokens <= 0 and res.out_tokens <= 0:
                with lock:
                    errors.append(f"{arm_name}/{tid}: 0 tokens ({res.stop_reason})")
                continue
            row = res.to_dict()
            row["arm"] = arm_name
            row["stratum"] = "challenge" if tid in CHALLENGE_10 else "non_challenge"
            row["actual_model"] = HETERO_MODEL_MAP.get(model_id, model_id)
            with lock:
                existing_rows.append(row)
                with jsonl_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                completed += 1
                print(
                    f"[{completed}/{total_pending}] {arm_name:8s} | {repo:8s} | {tid:26s} | "
                    f"SOLVED={str(res.resolved):5s} | steps={res.n_steps:2d} ({res.stop_reason}) | "
                    f"edits={res.edits_applied}/{res.edits_attempted} test={res.ran_pytest} py={res.ran_python} "
                    f"usd=${res.usd:.5f} ({res.wall_s:.1f}s)",
                    flush=True,
                )

    if jobs_by_repo:
        with ThreadPoolExecutor(max_workers=len(jobs_by_repo)) as ex:
            futs = [ex.submit(_worker, r, j) for r, j in sorted(jobs_by_repo.items())]
            for f in as_completed(futs):
                f.result()

    # Summarize results
    by_arm: dict[str, dict[str, Any]] = {}
    for arm_name, _ in active_arms:
        arows = [r for r in existing_rows if r["arm"] == arm_name]
        n = len(arows)
        sol_all = sum(1 for r in arows if r["resolved"])
        sol_nc = sum(1 for r in arows if r["resolved"] and r["stratum"] == "non_challenge")
        sol_ch = sum(1 for r in arows if r["resolved"] and r["stratum"] == "challenge")
        usd_tot = sum(float(r["usd"]) for r in arows)
        by_arm[arm_name] = {
            "n": n,
            "resolved": sol_all,
            "resolve_rate": round(sol_all / n, 4) if n else 0.0,
            "non_challenge_resolved": sol_nc,
            "challenge_resolved": sol_ch,
            "mean_steps": round(sum(r["n_steps"] for r in arows) / n, 1) if n else 0.0,
            "read_base_test_rate": round(sum(1 for r in arows if r["read_base_test"]) / n, 3) if n else 0.0,
            "ran_pytest_rate": round(sum(1 for r in arows if r["ran_pytest"]) / n, 3) if n else 0.0,
            "ran_python_rate": round(sum(1 for r in arows if r["ran_python"]) / n, 3) if n else 0.0,
            "edits_applied_tasks": sum(1 for r in arows if r["edits_applied"] > 0),
            "multi_file_edited_tasks": sum(1 for r in arows if len(r["files_edited"]) >= 2),
            "syntax_reverts_total": sum(int(r["syntax_reverts"]) for r in arows),
            "edit_match_failures_total": sum(int(r["edit_match_failures"]) for r in arows),
            "stop_reasons": dict(Counter(r["stop_reason"] for r in arows)),
            "total_usd": round(usd_tot, 6),
            "mean_usd_per_task": round(usd_tot / n, 6) if n else 0.0,
            "usd_per_fix": round(usd_tot / sol_all, 6) if sol_all > 0 else None,
            "solved_tasks": sorted(r["task_id"] for r in arows if r["resolved"]),
        }

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_wall_s": round(time.perf_counter() - t0, 2),
        "static_baseline_on_same_20": "0/20 (0.0%) across all 10 Confirm static attempts",
        "arms": by_arm,
        "errors": errors,
    }
    (REPORT_DIR / "build2_triage20_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    md = [
        "# Stage 4 Build 2 Crossed Mechanism Triage (`N = 20` Previously All-Zero Confirm Tasks)",
        "",
        "> **Baseline on These Exact 20 Tasks**: **`0/20` (`0.0%`)** across ALL 10 Confirm-196 static single-turn attempts (`STOP` + `A0/A2/A3v3 × 3`).",
        f"> **Setup**: Bounded interactive loop (`max_steps = {args.max_steps}`, `T = {args.temperature}`, DashScope-only) with `search_code`, `read_file`, transactional `edit_file` (+ auto syntax rollback), `run_python`, and `run_pytest` on base repo. `errors = {len(errors)}`.",
        "",
        "## 1. Crossed Results (Static 0% vs Build 2 Interactive × Model)",
        "",
        "| Arm | Model | **All-20 Solved** | Non-Challenge (`10`) | Challenge (`10`) | Mean Steps | Read Base Test | Ran Pytest | Ran Python | Edits Applied (`>=1`) | Multi-File Edits | Syntax Reverts | Mean USD/Task (`$/fix`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        "| `Static_Confirm_All10` | `deepseek-v4.1-flash` | **`0/20` (`0.0%`)** | `0/10` | `0/10` | `1` | `0%` | `0%` | `0%` | `—` | `0` | `—` | `$0.00113` (`—`) |",
    ]
    for arm_name, mid in active_arms:
        s = by_arm[arm_name]
        upf = f"${s['usd_per_fix']:.5f}" if s["usd_per_fix"] is not None else "n/a"
        md.append(
            f"| **`{arm_name}`** | `{HETERO_MODEL_MAP.get(mid, mid)}` | **`{s['resolved']}/{s['n']}` (`{s['resolve_rate']*100:.1f}%`)** | "
            f"`{s['non_challenge_resolved']}/10` | `{s['challenge_resolved']}/10` | `{s['mean_steps']}` | "
            f"`{s['read_base_test_rate']*100:.0f}%` | `{s['ran_pytest_rate']*100:.0f}%` | `{s['ran_python_rate']*100:.0f}%` | "
            f"`{s['edits_applied_tasks']}/{s['n']}` | `{s['multi_file_edited_tasks']}` | `{s['syntax_reverts_total']}` | "
            f"`${s['mean_usd_per_task']:.5f}` (`{upf}`) |"
        )

    md.extend(["", "## 2. Per-Task Ledger (`20` Previously All-Zero Confirm Tasks)", ""])
    md.append("| Task ID | Stratum | `B2_Flash` | `B2_Plus` |")
    md.append("| :--- | :---: | :--- | :--- |")
    row_idx = {(r["arm"], r["task_id"]): r for r in existing_rows}
    for tid in TRIAGE_20:
        st = "Challenge" if tid in CHALLENGE_10 else "Non-Chal"
        cells = []
        for arm_name, _ in active_arms:
            r = row_idx.get((arm_name, tid))
            if not r:
                cells.append("—")
            else:
                tag = "**SOLVED**" if r["resolved"] else f"fail ({r['stop_reason']}, ed={r['edits_applied']})"
                cells.append(f"{tag} [{r['n_steps']}st, ${r['usd']:.4f}]")
        md.append(f"| `{tid}` | `{st}` | " + " | ".join(cells) + " |")

    out_md = REPORT_DIR / "BUILD2_TRIAGE20_REPORT.md"
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n" + out_md.read_text(encoding="utf-8"), flush=True)


if __name__ == "__main__":
    main()
