#!/usr/bin/env python3
"""Astra Audit 1 + Audit 2: Adjudicate Blind Probes on (base, att0_patch, gold_patch)
and Compare Dev-55 vs Confirm-196 Prompt Provenance & Contract Structure.

Runs on:
  - ALL 21 Confirm-196 D2 hidden-passing tasks (where att0 passed both frozen check & hidden tests)
  - 10 blind-sampled Confirm-196 D2 hidden-failing tasks as controls (seed=20261205)
Total = 31 tasks (~$0.018 USD, ~90s across 4 parallel repo workers).

For every valid independent probe (2x deterministic base failure + script-bug filter):
  - Executes on base_commit, att0_patch, AND official maintainer gold_patch under identical env
    (NEVER exposing gold_patch or test_patch to the probe LLM!).
  - Records exact failing assertion/exception line for each run and classifies every veto:
      * fail_att0 & fail_gold  -> probe asserted unstated/wrong/over-specified behavior
      * fail_att0 & pass_gold  -> probe caught a REAL defect in att0 missed by hidden tests
      * pass_att0 & fail_gold  -> divergent contract / representation
      * pass_att0 & pass_gold  -> consistent agreement
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import assert_schema_contract_integrity
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage3_diagnostic import _is_script_side_api_bug
from scripts.run_stage3_snapshot_harvest import NATIVE55_SET, assert_dashscope_only_channel
from src.dataset.native_holdout_ext20_tasks import build_f2p_evaluator_with_native_55
from src.dataset.native_mined_confirm_tasks import (
    NATIVE_MINED_CONFIRM_GOLD_PATCHES,
    build_f2p_evaluator_with_confirm,
)
from src.evaluation.att0_snapshot import Att0Snapshot, estimate_tokens_usd, load_snapshots_jsonl
from src.evaluation.dag_llm_evaluator import (
    LLMClient,
    MultiAgentDAGEvaluator,
    _build_multi_file_context,
    _extract_python_script,
    strip_synthetic_path_prefix,
)

OUT_DIR = PROJECT_ROOT / "outputs" / "stage3_g2_audit"
REPORT_DIR = PROJECT_ROOT / "docs" / "results" / "stage3_confirm"
SAMPLE_SEED = 20261205


def _last_error_line(out: str) -> str:
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    for ln in reversed(lines):
        if any(tok in ln for tok in ("Error", "Exception", "Assertion", "assert ", "FAIL", "Traceback")):
            return ln[:200]
    return lines[-1][:200] if lines else ""


def _profile_prompts(name: str, specs_and_hid: list[tuple[str, str, bool]]) -> dict[str, Any]:
    lens, nlines = [], []
    n_code = n_ref = n_tr = 0
    buckets = Counter()
    solved_b = Counter()
    for tid, ps, hid in specs_and_hid:
        ps_clean = (ps or "").strip()
        c_len = len(ps_clean)
        c_ln = len([ln for ln in ps_clean.splitlines() if ln.strip()])
        lens.append(c_len)
        nlines.append(c_ln)
        if any(tok in ps_clean for tok in ("```", ">>>", "def ", "assert ")):
            n_code += 1
        if re.search(r"#\d{3,6}|Fixes|Closes|GH-\d+", ps_clean, re.I):
            n_ref += 1
        if ("Traceback" in ps_clean) or ("Error:" in ps_clean):
            n_tr += 1
        b = "<150ch" if c_len < 150 else ("150-400ch" if c_len < 400 else ">=400ch")
        buckets[b] += 1
        if hid:
            solved_b[b] += 1
    n = len(specs_and_hid)
    q = statistics.quantiles(lens) if n >= 4 else [0, 0, 0]
    return {
        "name": name,
        "n": n,
        "min_chars": min(lens) if lens else 0,
        "p25_chars": int(q[0]),
        "median_chars": int(statistics.median(lens)) if lens else 0,
        "p75_chars": int(q[2]),
        "max_chars": max(lens) if lens else 0,
        "median_lines": round(statistics.median(nlines), 1) if nlines else 0.0,
        "has_code_n": n_code,
        "has_code_pct": round(n_code / n * 100, 1) if n else 0.0,
        "has_issue_ref_n": n_ref,
        "has_issue_ref_pct": round(n_ref / n * 100, 1) if n else 0.0,
        "has_trace_n": n_tr,
        "has_trace_pct": round(n_tr / n * 100, 1) if n else 0.0,
        "by_bucket": {
            b: {"n": buckets[b], "solved": solved_b[b], "rate": round(solved_b[b] / buckets[b] * 100, 1) if buckets[b] else 0.0}
            for b in ("<150ch", "150-400ch", ">=400ch")
        },
    }


def adjudicate_task(
    *,
    snap: Att0Snapshot,
    spec: Any,
    gold_patch: str,
    att0_hidden_resolved: bool,
    f2p: Any,
    client: LLMClient,
    k_probe: int = 2,
    temperature: float = 0.4,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    repos_dir = Path(getattr(f2p, "repos_dir", "dataset/repos")).resolve()
    repo_dir = repos_dir / spec.repo_name
    wt_prefix = os.getenv("BUGFIX_WT_PREFIX") or "dag_llm_wt_A_"
    tmp_parent = Path(tempfile.mkdtemp(prefix=wt_prefix))
    wt_dir = tmp_parent / "wt"

    helper_ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        repro_guard_v2=True,
        localization_mode="oracle_window",
        strip_synthetic_path_prefix=True,
    )
    prob = (getattr(spec, "problem_statement", "") or "").strip()
    prob, _ = strip_synthetic_path_prefix(prob)

    in_tok = 0
    out_tok = 0
    probe_records: list[dict[str, Any]] = []

    try:
        base_ref = getattr(spec, "base_commit", None) or "HEAD"
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_ref],
            check=True,
            capture_output=True,
            text=True,
        )
        buggy_ctx = _build_multi_file_context(wt_dir, spec, radius=35, loc_report="")

        valid_scripts: list[dict[str, Any]] = []
        for idx in range(k_probe):
            angle = (
                "Write a minimal, crisp behavioral test that directly asserts the EXACT expected output/return value described in the issue statement."
                if idx == 0
                else "Write an INDEPENDENT second behavioral test exercising a distinct edge case, boundary condition, or secondary contract from the issue statement."
            )
            prompt = (
                "Role (independent_behavioral_probe): Synthesize a standalone Python behavioral verification probe.\n"
                f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                + (f"Problem statement:\n{prob}\n\n" if prob else "")
                + f"Relevant unpatched repository code:\n{buggy_ctx}\n\n"
                + f"Angle: {angle}\n"
                + "Output ONLY a standalone Python script inside ```python ... ``` that:\n"
                + "1. Imports ONLY from the repository public/internal modules shown above and Python stdlib (NEVER tests.*);\n"
                + "2. Fails deterministically on the UNPATCHED buggy code via AssertionError or the real bug exception (NEVER syntax/import/wrong-signature errors);\n"
                + "3. Exits 0 if and only if the exact bug described in the problem statement is genuinely fixed (avoid overly brittle internal-implementation checks)."
            )
            resp = client.chat(
                [{"role": "user", "content": prompt}],
                model="Qwen3-8B",
                max_tokens=1024,
                temperature=temperature,
            )
            in_tok += int(resp.get("input_tokens", 0) or 0)
            out_tok += int(resp.get("output_tokens", 0) or 0)
            script = _extract_python_script(str(resp.get("content", "") or ""))
            if not script:
                continue
            rc1, out1, st1 = helper_ev._run_repro_script(wt_dir, spec, script, timeout_sec=12.0)
            if st1 != "failed" or rc1 == 0 or _is_script_side_api_bug(out1):
                continue
            rc2, out2, st2 = helper_ev._run_repro_script(wt_dir, spec, script, timeout_sec=12.0)
            if st2 != "failed" or rc2 == 0 or _is_script_side_api_bug(out2):
                continue
            valid_scripts.append({"idx": idx, "script": script, "base_err": _last_error_line(out1)})

        def _eval_patch_scripts(patch_text: str) -> tuple[bool, dict[int, dict[str, Any]]]:
            res_map: dict[int, dict[str, Any]] = {}
            if not valid_scripts or not (patch_text or "").strip():
                return False, res_map
            ap = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=patch_text,
                capture_output=True,
                text=True,
            )
            if ap.returncode != 0:
                return False, res_map
            try:
                for vs in valid_scripts:
                    rc, out, _ = helper_ev._run_repro_script(wt_dir, spec, vs["script"], timeout_sec=12.0)
                    res_map[vs["idx"]] = {
                        "passed": bool(rc == 0),
                        "rc": int(rc),
                        "err_line": "" if rc == 0 else _last_error_line(out),
                    }
            finally:
                subprocess.run(["git", "-C", str(wt_dir), "checkout", "--", "."], capture_output=True, text=True)
            return True, res_map

        att0_applied, att0_map = _eval_patch_scripts(snap.att0_patch)
        gold_applied, gold_map = _eval_patch_scripts(gold_patch)

        for vs in valid_scripts:
            idx = vs["idx"]
            a_ok = bool(att0_map.get(idx, {}).get("passed", False))
            g_ok = bool(gold_map.get(idx, {}).get("passed", False))
            if (not a_ok) and (not g_ok):
                cls = "fail_att0_AND_fail_gold__PROBE_WRONG_OR_UNSTATED"
            elif (not a_ok) and g_ok:
                cls = "fail_att0_BUT_pass_gold__REAL_DEFECT_MISSED_BY_HIDDEN"
            elif a_ok and (not g_ok):
                cls = "pass_att0_BUT_fail_gold__DIVERGENT_CONTRACT"
            else:
                cls = "pass_att0_AND_pass_gold__CONSISTENT_PASS"
            probe_records.append(
                {
                    "idx": idx,
                    "base_err": vs["base_err"],
                    "att0_passed": a_ok,
                    "att0_err": att0_map.get(idx, {}).get("err_line", ""),
                    "gold_passed": g_ok,
                    "gold_err": gold_map.get(idx, {}).get("err_line", ""),
                    "adjudication": cls,
                    "script": vs["script"],
                }
            )
    finally:
        subprocess.run(["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)], capture_output=True, text=True)
        shutil.rmtree(tmp_parent, ignore_errors=True)

    tbm = {"Qwen3-8B": {"input": in_tok, "output": out_tok}}
    usd = estimate_tokens_usd(tbm, model_map=HETERO_MODEL_MAP)
    return {
        "task_id": snap.task_id,
        "repo": snap.repo,
        "att0_hidden_resolved": att0_hidden_resolved,
        "prompt_len": len(prob),
        "problem_statement": prob,
        "n_valid_probes": len(probe_records),
        "probes": probe_records,
        "usd": usd,
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def main() -> None:
    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()
    probe_client = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(probe_client)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    f2p_dev = build_f2p_evaluator_with_native_55(timeout_sec=45)
    f2p_conf = build_f2p_evaluator_with_confirm(timeout_sec=45)

    # Part A: Exact Dev-55 vs Confirm-196 prompt provenance comparison
    dev_he = {
        r["task_id"]: bool(r["att0_hidden_resolved"])
        for r in [json.loads(l) for l in (PROJECT_ROOT / "outputs" / "stage3_A_snapshots" / "dev99_att0_hidden_eval.jsonl").read_text().splitlines() if l.strip()]
    }
    conf_he = {
        r["task_id"]: bool(r["att0_hidden_resolved"])
        for r in [json.loads(l) for l in (PROJECT_ROOT / "outputs" / "stage3_confirm" / "confirm_att0_hidden_eval.jsonl").read_text().splitlines() if l.strip()]
    }

    dev_specs = [(tid, f2p_dev.tasks[tid].problem_statement, dev_he.get(tid, False)) for tid in sorted(NATIVE55_SET)]
    conf_specs = [(tid, f2p_conf.tasks[tid].problem_statement, conf_he.get(tid, False)) for tid in sorted(f2p_conf.tasks.keys())]
    dev_prof = _profile_prompts("Dev-55 (historical)", dev_specs)
    conf_prof = _profile_prompts("Confirm-196 (mined 2026)", conf_specs)

    # Also split Dev-55 into ORIG15/Train20 (rich SWE-bench issues) vs EXT20 (commit-mined)
    from src.dataset.native_holdout_ext20_tasks import NATIVE_HOLDOUT_EXT20_TASKS
    ext20_set = set(NATIVE_HOLDOUT_EXT20_TASKS.keys())
    dev_rich = _profile_prompts("Dev-35 (Train20+Orig15 SWE-bench/PR)", [x for x in dev_specs if x[0] not in ext20_set])
    dev_ext20 = _profile_prompts("Dev-20 (EXT20 commit-mined)", [x for x in dev_specs if x[0] in ext20_set])

    # Part B: Audit 1 — ALL 21 Confirm D2 hidden-passes + 10 blind-sampled Confirm D2 hidden-failures
    conf_snaps = load_snapshots_jsonl(PROJECT_ROOT / "outputs" / "stage3_confirm" / "confirm_att0_snapshots.jsonl")
    d2_tp_snaps = sorted([s for s in conf_snaps if (not s.att0_failed) and conf_he.get(s.task_id, False)], key=lambda s: s.task_id)
    d2_fp_snaps = sorted([s for s in conf_snaps if (not s.att0_failed) and (not conf_he.get(s.task_id, False))], key=lambda s: s.task_id)
    rng = random.Random(SAMPLE_SEED)
    d2_fp_ctrl = sorted(rng.sample(d2_fp_snaps, min(10, len(d2_fp_snaps))), key=lambda s: s.task_id)
    audit_snaps = d2_tp_snaps + d2_fp_ctrl

    out_jsonl = OUT_DIR / "audit1_probe_vs_gold.jsonl"
    by_repo: dict[str, list[Att0Snapshot]] = defaultdict(list)
    for s in audit_snaps:
        by_repo[s.repo].append(s)

    lock = threading.Lock()
    results_map: dict[str, dict[str, Any]] = {}
    done_cnt = 0

    def _worker(repo: str, items: list[Att0Snapshot]) -> None:
        nonlocal done_cnt
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)
        for snap in items:
            spec = f2p_conf.tasks[snap.task_id]
            gp = NATIVE_MINED_CONFIRM_GOLD_PATCHES.get(snap.task_id, "")
            rec = adjudicate_task(
                snap=snap,
                spec=spec,
                gold_patch=gp,
                att0_hidden_resolved=conf_he.get(snap.task_id, False),
                f2p=f2p_conf,
                client=local_client,
            )
            with lock:
                results_map[snap.task_id] = rec
                done_cnt += 1
                adjs = [p["adjudication"].split("__")[1] for p in rec["probes"]]
                print(
                    f"[AUDIT1 {done_cnt}/{len(audit_snaps)}] {repo} | {snap.task_id} | "
                    f"hid={rec['att0_hidden_resolved']} valid={rec['n_valid_probes']} adjs={adjs} usd=${rec['usd']:.5f}",
                    flush=True,
                )

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(by_repo)) as ex:
        futs = [ex.submit(_worker, r, items) for r, items in sorted(by_repo.items())]
        for f in as_completed(futs):
            f.result()

    ordered_recs = [results_map[s.task_id] for s in audit_snaps]
    with out_jsonl.open("w", encoding="utf-8") as fh:
        for r in ordered_recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Aggregate Audit 1 breakdown separately for D2 Hidden-Passes (21) and D2 Hidden-Failures (10 controls)
    def _agg(recs: list[dict[str, Any]]) -> dict[str, Any]:
        probe_counts = Counter()
        task_veto_counts = Counter()
        for r in recs:
            ps = r["probes"]
            for p in ps:
                probe_counts[p["adjudication"]] += 1
            if not ps:
                task_veto_counts["unknown_no_valid_probe"] += 1
            elif all(p["att0_passed"] for p in ps):
                task_veto_counts["accepted_all_probes_passed"] += 1
            else:
                failed_ps = [p for p in ps if not p["att0_passed"]]
                if any(p["gold_passed"] for p in failed_ps):
                    task_veto_counts["vetoed_AND_gold_PASSED__DEFENSIBLE_OR_REAL_GAP"] += 1
                else:
                    task_veto_counts["vetoed_AND_gold_ALSO_FAILED__OVER_SPECIFIED_PROBE"] += 1
        return {
            "n_tasks": len(recs),
            "n_valid_probes": sum(len(r["probes"]) for r in recs),
            "probe_level": dict(probe_counts),
            "task_level": dict(task_veto_counts),
        }

    tp_agg = _agg([r for r in ordered_recs if r["att0_hidden_resolved"]])
    fp_agg = _agg([r for r in ordered_recs if not r["att0_hidden_resolved"]])
    total_usd = round(sum(r["usd"] for r in ordered_recs), 6)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "elapsed_wall_s": round(time.perf_counter() - t0, 2),
        "total_usd": total_usd,
        "prompt_provenance": {
            "dev55": dev_prof,
            "dev35_rich": dev_rich,
            "dev20_ext20": dev_ext20,
            "confirm196": conf_prof,
        },
        "audit1_d2_hidden_passes_21": tp_agg,
        "audit1_d2_hidden_failures_10_ctrl": fp_agg,
    }
    (REPORT_DIR / "astra_audit12_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    md = [
        "# Astra Triage Audits 1 & 2: Probe-vs-Gold Adjudication & Prompt Provenance Comparison",
        "",
        f"> **Cost & Runtime**: `${total_usd:.5f}` USD across `31` tasks (`21` Confirm D2 hidden-passes + `10` Confirm D2 hidden-failure controls), wall = `{summary['elapsed_wall_s']}s`.",
        "",
        "## 1. Audit 2A: Prompt Provenance & Specification Richness (Dev-55 vs Confirm-196)",
        "",
        "| Cohort | `n` | Median Chars (`p25–p75`, `max`) | Median Lines | Has Code Example | Has Traceback | Has `#Issue` Ref | `<150ch` Resolve | `150–400ch` Resolve | `>=400ch` Resolve |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for p in (dev_rich, dev_ext20, dev_prof, conf_prof):
        b1, b2, b3 = p["by_bucket"]["<150ch"], p["by_bucket"]["150-400ch"], p["by_bucket"][">=400ch"]
        md.append(
            f"| **{p['name']}** | `{p['n']}` | **`{p['median_chars']}`** (`{p['p25_chars']}–{p['p75_chars']}`, `{p['max_chars']}`) | "
            f"`{p['median_lines']}` | `{p['has_code_n']}/{p['n']}` (`{p['has_code_pct']}%`) | "
            f"`{p['has_trace_n']}/{p['n']}` (`{p['has_trace_pct']}%`) | `{p['has_issue_ref_n']}/{p['n']}` (`{p['has_issue_ref_pct']}%`) | "
            f"`{b1['solved']}/{b1['n']}` (`{b1['rate']}%`) | `{b2['solved']}/{b2['n']}` (`{b2['rate']}%`) | `{b3['solved']}/{b3['n']}` (`{b3['rate']}%`) |"
        )

    md.extend(
        [
            "",
            "## 2. Audit 1: Adjudicating Valid Blind Probes on `(base, att0_patch, gold_patch)`",
            "",
            "### 2.1 Confirm D2 Hidden-Passing Patches (`n = 21` tasks — Where Probes Caused 'False Alarms')",
            f"- **Task-level breakdown**: `{tp_agg['task_level']}`",
            f"- **Probe-level breakdown (`{tp_agg['n_valid_probes']}` valid probes)**: `{tp_agg['probe_level']}`",
            "",
            "### 2.2 Confirm D2 Hidden-Failing Patches (`n = 10` blind controls)",
            f"- **Task-level breakdown**: `{fp_agg['task_level']}`",
            f"- **Probe-level breakdown (`{fp_agg['n_valid_probes']}` valid probes)**: `{fp_agg['probe_level']}`",
            "",
            "### 2.3 Detailed Per-Probe Adjudication Ledger (All 21 Hidden-Passing Tasks)",
            "",
            "| Task ID | Prompt Chars | Probe # | `att0` Pass? | **`gold_patch` Pass?** | Adjudication | Error on `att0` / `gold` |",
            "| :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
        ]
    )
    for r in ordered_recs:
        if not r["att0_hidden_resolved"]:
            continue
        if not r["probes"]:
            md.append(f"| `{r['task_id']}` | `{r['prompt_len']}` | `—` | `—` | `—` | `unknown (0 valid probes)` | — |")
        for p in r["probes"]:
            tag = p["adjudication"].split("__")[1]
            err_note = (p["att0_err"] or p["gold_err"] or "pass").replace("|", "/")[:90]
            md.append(
                f"| `{r['task_id']}` | `{r['prompt_len']}` | `#{p['idx']}` | `{p['att0_passed']}` | **`{p['gold_passed']}`** | `{tag}` | `{err_note}` |"
            )

    out_md = REPORT_DIR / "ASTRA_AUDIT12_REPORT.md"
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n" + out_md.read_text(encoding="utf-8"), flush=True)


if __name__ == "__main__":
    main()
