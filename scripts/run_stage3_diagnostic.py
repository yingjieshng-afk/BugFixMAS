#!/usr/bin/env python3
"""Stage 3 M2b: Paired Counterfactual D1/D2 Diagnostic Runner -> branch_table.jsonl.

Lead upgrades over initial draft:
- Adds zero-cost D1 arm `A_STOP_keep_att0` directly from `hidden_eval_map` (captures the ~39%
  internal verifier False Negative baseline where keeping att0 beats retrying!).
- Runs `k_samples` (default 3) on D2 `V1_verify_more` with `repro_guard_v2=True` + script-side
  API-bug filtering so D2 measures both false-pass catch rate and sampling variance.
- Wraps `build_structural_slice` / `build_lexical_slice` to capture exact `EvidencePack`
  metadata (`unresolved_counts`, `est_tokens`, `n_unknown`, `n_ambiguous`, `n_items`) into
  `extra_meta["evidence_pack_meta"]` for Step 3 offline ContractEvidenceRouter replay.

Hard invariants:
1. Verifies src/interfaces/schema.py SHA-256 unchanged.
2. Enforces DashScope-only endpoint (OPENAI_API_KEY); refuses any GPT Advisor relay.
3. Never touches outputs/phase5_eval_cache.json; outputs strictly under outputs/stage3_A_diag/.
4. Runs strictly on frozen Att0Snapshot records so all arms share byte-identical att0 state.
5. Uses 1 worker per repository (up to 4 parallel workers) for zero .git/worktrees lock contention.
6. Supports resumable checkpointing keyed by (snapshot_id, decision_point, action, sample_idx)
   with zero-token API error protection.
"""

from __future__ import annotations

import argparse
import ast
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Callable, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import assert_schema_contract_integrity
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from scripts.run_stage3_snapshot_harvest import (
    NATIVE55_SET,
    assert_dashscope_only_channel,
    task_pool_label,
)
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HISTORICAL_55_GOLD_PATCHES,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.att0_snapshot import (
    Att0Snapshot,
    estimate_tokens_usd,
    load_snapshots_jsonl,
    sha256_text,
)
from src.evaluation.dag_llm_evaluator import (
    LLMClient,
    MultiAgentDAGEvaluator,
    _build_multi_file_context,
    _extract_python_script,
    strip_synthetic_path_prefix,
)
from src.evaluation.repo_search_tools import is_test_path

OUT_DIR = PROJECT_ROOT / "outputs" / "stage3_A_diag"
B_MIRROR_DIR = Path("/home/eternity/swe_bench_b/stage3_b_work/inputs/outputs/stage3_A_diag")

D1_ALL_ARMS: tuple[str, ...] = (
    "A_STOP_keep_att0",
    "A0_cheap_stack_T0",
    "A0_cheap_stack",
    "A1_cheap_nostack",
    "A2_cheap_lexical",
    "A2_cheap_lexical_nostack",
    "A3_cheap_struct",
    "A3v2_cheap_struct_stack",
    "A3v2_cheap_struct_nostack",
    "A3v3_scope_complete_stack",
    "A3v3_scope_complete_nostack",
    "A4_strong_stack",
    "A5_strong_struct",
    "A6_oracle_ctx_diag",
)
D1_NO_SLICE_ARMS: tuple[str, ...] = (
    "A_STOP_keep_att0",
    "A0_cheap_stack_T0",
    "A0_cheap_stack",
    "A1_cheap_nostack",
    "A4_strong_stack",
    "A6_oracle_ctx_diag",
)
D2_ALL_ARMS: tuple[str, ...] = ("V0_accept", "V1_verify_more")


def _load_slice_providers() -> tuple[Callable[..., Any] | None, Callable[..., Any] | None, Callable[..., Any] | None]:
    try:
        from src.evaluation.current_repo_index import (  # type: ignore
            build_lexical_slice,
            build_scope_complete_slice,
            build_structural_slice,
        )
        return build_lexical_slice, build_structural_slice, build_scope_complete_slice
    except ImportError:
        return None, None, None


def _wrap_capturing_provider(
    provider: Callable[..., Any],
    sink: dict[str, Any],
) -> Callable[..., Any]:
    """Wrap an EvidenceProvider so its EvidencePack metadata is guaranteed captured in `sink`."""

    def _wrapped(
        wt_dir: Path,
        snap: Att0Snapshot,
        token_cap: int = 1200,
        blocked_terms: Sequence[str] = (),
    ) -> Any:
        pack = provider(wt_dir, snap, token_cap=token_cap, blocked_terms=blocked_terms)
        if hasattr(pack, "unresolved_counts"):
            sink["est_tokens"] = int(getattr(pack, "est_tokens", 0) or 0)
            sink["n_unknown"] = int(getattr(pack, "n_unknown", 0) or 0)
            sink["n_ambiguous"] = int(getattr(pack, "n_ambiguous", 0) or 0)
            sink["n_items"] = len(getattr(pack, "items", ()) or ())
            sink["relations"] = sorted({str(getattr(it, "relation", "")) for it in (getattr(pack, "items", ()) or ())})
            sink["unresolved_counts"] = dict(getattr(pack, "unresolved_counts", {}) or {})
        return pack

    return _wrapped


def _parse_gold_patch_touched_lines(gold_patch: str) -> dict[str, list[int]]:
    """Parse modified file paths and original-file line numbers touched by gold_patch.

    DIAGNOSTIC ONLY (A6_oracle_ctx_diag): extracts ONLY current buggy function bodies
    so we can measure the 'sufficient-evidence upper bound' without ever exposing the fix diff.
    """
    touched: dict[str, list[int]] = defaultdict(list)
    cur_file = ""
    cur_line = 0
    for raw in (gold_patch or "").splitlines():
        if raw.startswith("--- a/"):
            cur_file = raw[6:].strip()
        elif raw.startswith("+++ b/"):
            cand = raw[6:].strip()
            if cand != "/dev/null":
                cur_file = cand
        elif raw.startswith("@@ "):
            m = re.search(r"-(\d+)(?:,(\d+))?", raw)
            if m:
                cur_line = int(m.group(1))
        elif cur_file and not is_test_path(cur_file):
            if raw.startswith("-") and not raw.startswith("---"):
                touched[cur_file].append(max(1, cur_line))
                cur_line += 1
            elif raw.startswith("+") and not raw.startswith("+++"):
                touched[cur_file].append(max(1, cur_line))
            elif not raw.startswith("\\"):
                cur_line += 1
    return touched


def make_oracle_context_diag_provider(gold_patches: dict[str, str]) -> Callable[..., Any]:
    """A6 diagnostic-only provider: returns full current buggy bodies of gold-touched functions.

    NEVER reveals gold diff lines or hidden tests; used strictly to separate retrieval ceiling
    from generation ceiling in Dev diagnostics (never enters production router).
    """

    def _provider(
        wt_dir: Path,
        snap: Att0Snapshot,
        token_cap: int = 1200,
        blocked_terms: Sequence[str] = (),
    ) -> str:
        gold_diff = gold_patches.get(snap.task_id, "")
        if not gold_diff:
            return ""
        touched = _parse_gold_patch_touched_lines(gold_diff)
        char_cap = max(800, int(token_cap) * 4)
        blocks: list[str] = []
        used = 0
        blocked_low = [t.lower() for t in blocked_terms if t]

        for rel, line_nums in sorted(touched.items()):
            fp = wt_dir / rel
            if not fp.exists() or not fp.is_file():
                continue
            src = fp.read_text(encoding="utf-8", errors="ignore")
            lines = src.splitlines()
            spans: list[tuple[int, int, str]] = []
            try:
                tree = ast.parse(src)
                for node in ast.walk(tree):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        s = int(getattr(node, "lineno", 1))
                        e = int(getattr(node, "end_lineno", s))
                        if any(s <= ln <= e for ln in line_nums):
                            if isinstance(node, ast.ClassDef) and (e - s) > 120:
                                continue
                            spans.append((s, e, getattr(node, "name", "symbol")))
            except SyntaxError:
                pass
            if not spans:
                for ln in line_nums[:3]:
                    s = max(1, ln - 20)
                    e = min(len(lines), ln + 25)
                    spans.append((s, e, f"lines_{s}_{e}"))
            spans.sort(key=lambda x: (x[1] - x[0], x[0]))
            picked: list[tuple[int, int, str]] = []
            for s, e, nm in spans:
                if any(ps <= s and e <= pe for ps, pe, _ in picked):
                    continue
                picked.append((s, e, nm))
            for s, e, nm in sorted(picked, key=lambda x: x[0]):
                snippet = "\n".join(lines[s - 1 : e])
                if any(bt in snippet.lower() for bt in blocked_low):
                    continue
                header = f"[oracle_enclosing_buggy {rel}:{s}-{e} ({nm})]\n"
                piece = header + snippet
                if used + len(piece) > char_cap:
                    rem = char_cap - used
                    if rem > 160:
                        blocks.append(piece[:rem] + "\n# ... [truncated]")
                    return "\n\n".join(blocks)
                blocks.append(piece)
                used += len(piece) + 2
        return "\n\n".join(blocks)

    return _provider


def _is_script_side_api_bug(out_bug: str) -> bool:
    """Reject discriminating repro scripts that clearly crash from wrong API usage inside the script itself."""
    txt = out_bug or ""
    if any(err in txt for err in ("ImportError:", "NameError:", "ModuleNotFoundError:", "SyntaxError:")):
        return True
    # Check if the innermost traceback frame is _bugfixmas_repro.py with AttributeError / TypeError
    frames = re.findall(r'File\s+"([^"]+)",\s+line\s+\d+', txt)
    if frames and "_bugfixmas_repro.py" in frames[-1]:
        if any(err in txt for err in ("AttributeError:", "TypeError:", "unexpected keyword argument")):
            return True
    return False


def _run_d2_verify_more(
    *,
    snap: Att0Snapshot,
    spec: Any,
    wf: Any,
    f2p: Any,
    client: LLMClient,
    k_repro: int = 2,
    temperature: float = 0.7,
) -> dict[str, Any]:
    """D2 action V1_verify_more on an internal_pass snapshot."""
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

    verify_in = 0
    verify_out = 0
    caught_repro_script = ""
    caught_repro_rc = 0
    caught_repro_out = ""
    n_valid_new_repros = 0
    n_rejected_script_bugs = 0
    verdict_note = "accepted_after_extra_verify"

    try:
        base_ref = getattr(spec, "base_commit", None) or "HEAD"
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_ref],
            check=True,
            capture_output=True,
            text=True,
        )
        if (getattr(spec, "bug_patch", "") or "").strip():
            subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=spec.bug_patch,
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(["git", "-C", str(wt_dir), "add", "-A"], check=True, capture_output=True, text=True)

        buggy_ctx = _build_multi_file_context(wt_dir, spec, radius=35, loc_report=snap.loc_report)
        prev_repro_note = (
            f"Previous repro script (which may have been too weak or invalid; status_on_buggy={snap.repro_status_on_buggy}):\n"
            f"```python\n{snap.repro_script}\n```\n"
            if snap.repro_script
            else "No valid repro script succeeded on attempt 0.\n"
        )
        candidate_patch_preview = (snap.att0_patch or "")[:1800]

        for idx in range(k_repro):
            angle = (
                "Focus on exact return values, AST/segment/config/CLI side effects, and edge-case inputs described in the problem statement."
                if idx == 0
                else "Try a DIFFERENT adversarial input/configuration that could expose a superficial or incomplete fix."
            )
            prompt = (
                "Role (verify_more/discriminating_repro): Synthesize a STRICT discriminating reproduction test script.\n"
                f"Task: {spec.task_id} | Repo: {spec.repo_name}\n"
                + (f"Problem: {prob}\n" if prob else "")
                + prev_repro_note
                + f"Candidate patch to scrutinize (do NOT trust it blindly):\n{candidate_patch_preview}\n\n"
                + f"Unpatched buggy code:\n{buggy_ctx}\n\n"
                + f"Verification angle: {angle}\n"
                + "Output ONLY a standalone Python script inside ```python ... ``` that:\n"
                + "1. Imports only from the repository and Python standard library (NEVER tests.*);\n"
                + "2. Strictly fails with AssertionError or the real bug exception on the UNPATCHED code (never crash due to wrong API/imports);\n"
                + "3. Checks the exact required semantic behavior (not just 'no crash') so an incomplete patch also fails, while a truly correct fix exits 0."
            )
            resp = client.chat(
                [{"role": "user", "content": prompt}],
                model="Qwen3-8B",
                max_tokens=1024,
                temperature=temperature,
            )
            verify_in += int(resp.get("input_tokens", 0) or 0)
            verify_out += int(resp.get("output_tokens", 0) or 0)
            cand_script = _extract_python_script(str(resp.get("content", "") or ""))
            if not cand_script:
                continue
            rc_bug, out_bug, status_bug = helper_ev._run_repro_script(wt_dir, spec, cand_script, timeout_sec=12.0)
            if status_bug != "failed" or rc_bug == 0:
                continue
            if _is_script_side_api_bug(out_bug):
                n_rejected_script_bugs += 1
                continue
            n_valid_new_repros += 1

            if (snap.att0_patch or "").strip():
                ap = subprocess.run(
                    ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                    input=snap.att0_patch,
                    capture_output=True,
                    text=True,
                )
                if ap.returncode == 0:
                    try:
                        rc_fix, out_fix, _ = helper_ev._run_repro_script(
                            wt_dir, spec, cand_script, timeout_sec=12.0
                        )
                    finally:
                        subprocess.run(["git", "-C", str(wt_dir), "checkout", "--", "."], capture_output=True, text=True)
                    if rc_fix != 0:
                        caught_repro_script = cand_script
                        caught_repro_rc = rc_fix
                        caught_repro_out = out_fix
                        verdict_note = f"caught_false_pass_on_k{idx}"
                        break
    finally:
        subprocess.run(["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)], capture_output=True, text=True)
        shutil.rmtree(tmp_parent, ignore_errors=True)

    tokens_by_model: dict[str, dict[str, int]] = {
        "Qwen3-8B": {"input": verify_in, "output": verify_out}
    }

    if not caught_repro_script:
        res_eval, _ = f2p.evaluate_patch(
            task_id=snap.task_id,
            candidate_patch=snap.att0_patch,
            workflow_id=wf.workflow_id,
            input_tokens=verify_in,
            output_tokens=verify_out,
        )
        usd = estimate_tokens_usd(tokens_by_model, model_map=HETERO_MODEL_MAP)
        return {
            "patch_sha": sha256_text(snap.att0_patch),
            "visible_pass": True,
            "hidden_resolved": bool(res_eval.resolved),
            "usd": usd,
            "tokens_by_model": tokens_by_model,
            "wall_s": round(time.perf_counter() - t0, 3),
            "extra_meta": {
                "verdict": verdict_note,
                "n_valid_new_repros": n_valid_new_repros,
                "n_rejected_script_bugs": n_rejected_script_bugs,
                "caught_false_pass": False,
                "regression_degenerate": snap.regression_degenerate,
                "orig_repro_valid": snap.repro_valid,
            },
        }

    derived_snap = replace(
        snap,
        att0_stage="repro_fail",
        att0_failed=True,
        repro_script=caught_repro_script,
        repro_valid=True,
        repro_status_on_buggy="failed",
        feedback_ctx=f"unit_test:repro_test_failed (exit={caught_repro_rc}): {caught_repro_out[-340:]}",
    )
    replay_ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        strip_synthetic_path_prefix=True,
        replay_snapshot=derived_snap,
        retry_temperature=temperature,
    )
    res_list = replay_ev.evaluate(wf, [snap.task_id])
    res = res_list[0]
    tel_key = f"{wf.workflow_id}::{snap.task_id}"
    rep_tel = replay_ev.repair_telemetry.get(tel_key, {})
    for mkey, pair in (rep_tel.get("token_by_model") or {}).items():
        slot = tokens_by_model.setdefault(str(mkey), {"input": 0, "output": 0})
        slot["input"] += int(pair[0])
        slot["output"] += int(pair[1])
    usd = estimate_tokens_usd(tokens_by_model, model_map=HETERO_MODEL_MAP)
    cand_patch = str((replay_ev.last_context_bus.get("candidate_patch") or {}).get("diff_patch") or "")
    tr = replay_ev.last_context_bus.get("test_report") or {}
    visible_pass = bool(tr.get("test_passed", False))
    return {
        "patch_sha": sha256_text(cand_patch or snap.att0_patch),
        "visible_pass": visible_pass,
        "hidden_resolved": bool(res.resolved),
        "usd": usd,
        "tokens_by_model": tokens_by_model,
        "wall_s": round(time.perf_counter() - t0, 3),
        "extra_meta": {
            "verdict": verdict_note,
            "n_valid_new_repros": n_valid_new_repros,
            "n_rejected_script_bugs": n_rejected_script_bugs,
            "caught_false_pass": True,
            "regression_degenerate": snap.regression_degenerate,
            "orig_repro_valid": snap.repro_valid,
            "failure_categories": [str(getattr(e, "category", e)) for e in (res.failure_evidence or [])],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 Step 2/Confirm D1/D2 Counterfactual Diagnostic Runner")
    parser.add_argument("--dataset", choices=("dev99", "confirm"), default="dev99")
    parser.add_argument(
        "--snapshots",
        type=str,
        default=str(PROJECT_ROOT / "outputs" / "stage3_A_snapshots" / "dev99_att0_snapshots.jsonl"),
    )
    parser.add_argument(
        "--hidden-eval",
        type=str,
        default=str(PROJECT_ROOT / "outputs" / "stage3_A_snapshots" / "dev99_att0_hidden_eval.jsonl"),
    )
    parser.add_argument("--out-dir", type=str, default=str(OUT_DIR))
    parser.add_argument("--pool-filter", choices=("all", "native55", "sqlfluff"), default="native55")
    parser.add_argument(
        "--d1-arms",
        type=str,
        default="all",
        help="Comma-separated D1 arms, or 'all' / 'none'",
    )
    parser.add_argument(
        "--d2-arms",
        type=str,
        default="all",
        help="Comma-separated D2 arms, or 'all' / 'none'",
    )
    parser.add_argument("--k-samples", type=int, default=3)
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--token-cap", type=int, default=1200)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--limit-snaps", type=int, default=0)
    args = parser.parse_args()

    os.environ.setdefault("BUGFIX_WT_PREFIX", "dag_llm_wt_A_")
    assert_schema_contract_integrity()

    probe_client = LLMClient(model_map=HETERO_MODEL_MAP)
    assert_dashscope_only_channel(probe_client)

    d1_arms: list[str] = []
    if args.d1_arms.strip().lower() == "all":
        d1_arms = list(D1_ALL_ARMS)
    elif args.d1_arms.strip().lower() not in ("", "none"):
        d1_arms = [a.strip() for a in args.d1_arms.split(",") if a.strip()]

    d2_arms: list[str] = []
    if args.d2_arms.strip().lower() == "all":
        d2_arms = list(D2_ALL_ARMS)
    elif args.d2_arms.strip().lower() not in ("", "none"):
        d2_arms = [a.strip() for a in args.d2_arms.split(",") if a.strip()]

    lex_provider, struct_provider, scope_v3_provider = _load_slice_providers()
    needs_slice = any(
        a
        in {
            "A2_cheap_lexical",
            "A2_cheap_lexical_nostack",
            "A3_cheap_struct",
            "A3v2_cheap_struct_stack",
            "A3v2_cheap_struct_nostack",
            "A3v3_scope_complete_stack",
            "A3v3_scope_complete_nostack",
            "A5_strong_struct",
        }
        for a in d1_arms
    )
    if needs_slice and (lex_provider is None or struct_provider is None or scope_v3_provider is None):
        raise RuntimeError(
            "Requested lexical/structural/v3 slice arms, but src/evaluation/current_repo_index.py "
            "is not yet integrated."
        )

    if args.dataset == "confirm":
        if "A6_oracle_ctx_diag" in d1_arms:
            raise RuntimeError("BLOCKED: A6_oracle_ctx_diag is forbidden on sealed Confirm dataset.")
        oracle_diag_provider = None
    else:
        oracle_diag_provider = make_oracle_context_diag_provider(NATIVE_HISTORICAL_55_GOLD_PATCHES)

    snaps = load_snapshots_jsonl(args.snapshots)
    if args.pool_filter == "native55":
        snaps = [s for s in snaps if s.task_id in NATIVE55_SET]
    elif args.pool_filter == "sqlfluff":
        snaps = [s for s in snaps if s.repo == "sqlfluff"]
    if args.limit_snaps > 0:
        snaps = snaps[: args.limit_snaps]

    hidden_eval_map: dict[str, dict[str, Any]] = {}
    he_path = Path(args.hidden_eval)
    if he_path.exists():
        for line in he_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                hidden_eval_map[str(row["snapshot_id"])] = row

    wf = load_frozen_evolved_tester_workflow()
    if args.dataset == "confirm":
        from src.dataset.native_mined_confirm_tasks import (  # type: ignore
            build_f2p_evaluator_with_confirm,
        )
        f2p = build_f2p_evaluator_with_confirm(timeout_sec=args.timeout_sec)
        mirror_dir = Path("/home/eternity/swe_bench_b/stage3_b_work/inputs/outputs/stage3_confirm")
    else:
        f2p = build_f2p_evaluator_with_native_55(timeout_sec=args.timeout_sec)
        mirror_dir = B_MIRROR_DIR

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    branch_path = out_dir / "branch_table.jsonl"
    summary_path = out_dir / "diagnostic_summary.json"

    done_keys: set[tuple[str, str, str, int]] = set()
    existing_rows: list[dict[str, Any]] = []
    if branch_path.exists():
        for line in branch_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            k = (str(r["snapshot_id"]), str(r["decision_point"]), str(r["action"]), int(r["sample_idx"]))
            done_keys.add(k)
            existing_rows.append(r)

    jobs_by_repo: dict[str, list[tuple[Att0Snapshot, str, str, int]]] = defaultdict(list)
    for s in snaps:
        if s.att0_failed:
            for arm in d1_arms:
                k_count = 1 if arm in {"A_STOP_keep_att0", "A0_cheap_stack_T0"} else int(args.k_samples)
                for sidx in range(k_count):
                    key = (s.snapshot_id, "D1", arm, sidx)
                    if key not in done_keys:
                        jobs_by_repo[s.repo].append((s, "D1", arm, sidx))
        else:
            for arm in d2_arms:
                k_count = 1 if arm == "V0_accept" else int(args.k_samples)
                for sidx in range(k_count):
                    key = (s.snapshot_id, "D2", arm, sidx)
                    if key not in done_keys:
                        jobs_by_repo[s.repo].append((s, "D2", arm, sidx))

    total_pending = sum(len(v) for v in jobs_by_repo.values())
    print(
        f"[DIAG] snaps={len(snaps)} (failed={sum(s.att0_failed for s in snaps)}, "
        f"internal_pass={sum(not s.att0_failed for s in snaps)}) | "
        f"d1={d1_arms} d2={d2_arms} | resumed={len(done_keys)} pending={total_pending}",
        flush=True,
    )

    write_lock = threading.Lock()
    completed = 0
    errors: list[str] = []
    t_start = time.perf_counter()

    def _run_repo_jobs(repo: str, jobs: list[tuple[Att0Snapshot, str, str, int]]) -> None:
        nonlocal completed
        local_client = LLMClient(model_map=HETERO_MODEL_MAP)
        assert_dashscope_only_channel(local_client)

        for snap, dp, arm, sidx in jobs:
            spec = f2p.tasks[snap.task_id]
            row: dict[str, Any] | None = None
            if dp == "D1" and arm == "A_STOP_keep_att0":
                he = hidden_eval_map.get(snap.snapshot_id, {})
                hidden_ok = bool(he.get("att0_hidden_resolved", False))
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_sealed" if args.dataset == "confirm" else task_pool_label(snap.task_id),
                    "decision_point": "D1",
                    "action": "A_STOP_keep_att0",
                    "sample_idx": sidx,
                    "temperature": 0.0,
                    "patch_sha": sha256_text(snap.att0_patch),
                    "visible_pass": False,
                    "hidden_resolved": hidden_ok,
                    "usd": 0.0,
                    "tokens_by_model": {},
                    "wall_s": 0.0,
                    "att0_usd": snap.att0_usd,
                    "extra_meta": {
                        "att0_stage": snap.att0_stage,
                        "repro_valid": snap.repro_valid,
                        "regression_degenerate": snap.regression_degenerate,
                    },
                }
            elif dp == "D2" and arm == "V0_accept":
                he = hidden_eval_map.get(snap.snapshot_id, {})
                hidden_ok = bool(he.get("att0_hidden_resolved", False))
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_sealed" if args.dataset == "confirm" else task_pool_label(snap.task_id),
                    "decision_point": "D2",
                    "action": "V0_accept",
                    "sample_idx": sidx,
                    "temperature": 0.0,
                    "patch_sha": sha256_text(snap.att0_patch),
                    "visible_pass": True,
                    "hidden_resolved": hidden_ok,
                    "usd": 0.0,
                    "tokens_by_model": {},
                    "wall_s": 0.0,
                    "att0_usd": snap.att0_usd,
                    "extra_meta": {
                        "regression_degenerate": snap.regression_degenerate,
                        "orig_repro_valid": snap.repro_valid,
                    },
                }
            elif dp == "D2" and arm == "V1_verify_more":
                d2_out = _run_d2_verify_more(
                    snap=snap,
                    spec=spec,
                    wf=wf,
                    f2p=f2p,
                    client=local_client,
                    k_repro=2,
                    temperature=float(args.temperature),
                )
                tot_tok = sum(v["input"] + v["output"] for v in d2_out["tokens_by_model"].values())
                if tot_tok <= 0:
                    with write_lock:
                        errors.append(f"{snap.task_id} D2/{arm}#{sidx}: 0 tokens")
                    continue
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_sealed" if args.dataset == "confirm" else task_pool_label(snap.task_id),
                    "decision_point": "D2",
                    "action": "V1_verify_more",
                    "sample_idx": sidx,
                    "temperature": float(args.temperature),
                    "patch_sha": d2_out["patch_sha"],
                    "visible_pass": d2_out["visible_pass"],
                    "hidden_resolved": d2_out["hidden_resolved"],
                    "usd": d2_out["usd"],
                    "tokens_by_model": d2_out["tokens_by_model"],
                    "wall_s": d2_out["wall_s"],
                    "att0_usd": snap.att0_usd,
                    "extra_meta": d2_out["extra_meta"],
                }
            else:
                t_item = time.perf_counter()
                temp = 0.0 if arm == "A0_cheap_stack_T0" else float(args.temperature)
                fb_mode = (
                    "withheld"
                    if arm
                    in {
                        "A1_cheap_nostack",
                        "A2_cheap_lexical_nostack",
                        "A3v2_cheap_struct_nostack",
                        "A3v3_scope_complete_nostack",
                    }
                    else "full"
                )
                esc_model = "Qwen-Max" if arm in {"A4_strong_stack", "A5_strong_struct"} else None
                pack_meta_sink: dict[str, Any] = {}
                ev_prov: Callable[..., Any] | None = None
                if arm in {"A2_cheap_lexical", "A2_cheap_lexical_nostack"} and lex_provider is not None:
                    ev_prov = _wrap_capturing_provider(lex_provider, pack_meta_sink)
                elif arm in {"A3_cheap_struct", "A3v2_cheap_struct_stack", "A3v2_cheap_struct_nostack", "A5_strong_struct"} and struct_provider is not None:
                    ev_prov = _wrap_capturing_provider(struct_provider, pack_meta_sink)
                elif arm in {"A3v3_scope_complete_stack", "A3v3_scope_complete_nostack"} and scope_v3_provider is not None:
                    ev_prov = _wrap_capturing_provider(scope_v3_provider, pack_meta_sink)
                elif arm == "A6_oracle_ctx_diag":
                    ev_prov = oracle_diag_provider

                ev = MultiAgentDAGEvaluator(
                    f2p_evaluator=f2p,
                    llm_client=local_client,
                    model_map=HETERO_MODEL_MAP,
                    strict_single_writer=True,
                    enable_repro_test=True,
                    localization_mode="oracle_window",
                    strip_synthetic_path_prefix=True,
                    replay_snapshot=snap,
                    retry_feedback_mode=fb_mode,
                    retry_evidence_provider=ev_prov,
                    retry_evidence_token_cap=int(args.token_cap),
                    retry_temperature=temp,
                    retry_escalation_model_id=esc_model,
                )
                res_list = ev.evaluate(wf, [snap.task_id])
                res = res_list[0]
                tel_key = f"{wf.workflow_id}::{snap.task_id}"
                rep_tel = ev.repair_telemetry.get(tel_key, {})
                tbm = {
                    str(k): {"input": int(v[0]), "output": int(v[1])}
                    for k, v in (rep_tel.get("token_by_model") or {}).items()
                }
                tot_tok = sum(v["input"] + v["output"] for v in tbm.values())
                if tot_tok <= 0:
                    with write_lock:
                        errors.append(f"{snap.task_id} D1/{arm}#{sidx}: 0 tokens")
                    continue
                cand_patch = str((ev.last_context_bus.get("candidate_patch") or {}).get("diff_patch") or "")
                tr = ev.last_context_bus.get("test_report") or {}
                visible_pass = bool(tr.get("test_passed", False))
                usd = estimate_tokens_usd(tbm, model_map=HETERO_MODEL_MAP)
                row = {
                    "snapshot_id": snap.snapshot_id,
                    "task_id": snap.task_id,
                    "repo": snap.repo,
                    "pool": "confirm_sealed" if args.dataset == "confirm" else task_pool_label(snap.task_id),
                    "decision_point": "D1",
                    "action": arm,
                    "sample_idx": sidx,
                    "temperature": temp,
                    "patch_sha": sha256_text(cand_patch),
                    "visible_pass": visible_pass,
                    "hidden_resolved": bool(res.resolved),
                    "usd": usd,
                    "tokens_by_model": tbm,
                    "wall_s": round(time.perf_counter() - t_item, 3),
                    "att0_usd": snap.att0_usd,
                    "extra_meta": {
                        "att0_stage": snap.att0_stage,
                        "repro_valid": snap.repro_valid,
                        "regression_degenerate": snap.regression_degenerate,
                        "evidence_meta": rep_tel.get("evidence_meta"),
                        "evidence_pack_meta": pack_meta_sink or None,
                        "failure_categories": [
                            str(getattr(e, "category", e)) for e in (res.failure_evidence or [])
                        ],
                    },
                }

            if row is not None:
                with write_lock:
                    existing_rows.append(row)
                    with branch_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                    completed += 1
                    print(
                        f"[{completed}/{total_pending}] {repo} | {snap.task_id} | "
                        f"{dp}/{arm}#{sidx} | vis={row['visible_pass']} hid={row['hidden_resolved']} "
                        f"usd=${row['usd']:.5f} ({row['wall_s']:.1f}s)",
                        flush=True,
                    )

    if jobs_by_repo:
        with ThreadPoolExecutor(max_workers=len(jobs_by_repo)) as ex:
            futs = [ex.submit(_run_repo_jobs, r, j) for r, j in sorted(jobs_by_repo.items())]
            for fut in as_completed(futs):
                fut.result()

    by_arm: dict[str, dict[str, Any]] = {}
    for r in existing_rows:
        akey = f"{r['decision_point']}::{r['action']}"
        b = by_arm.setdefault(
            akey,
            {
                "trials": 0,
                "hidden_resolved": 0,
                "visible_pass": 0,
                "visible_false_pass": 0,
                "usd": 0.0,
                "by_task": defaultdict(list),
                "by_repo": defaultdict(lambda: {"trials": 0, "hidden_resolved": 0, "visible_false_pass": 0}),
            },
        )
        b["trials"] += 1
        if r["hidden_resolved"]:
            b["hidden_resolved"] += 1
        if r["visible_pass"]:
            b["visible_pass"] += 1
            if not r["hidden_resolved"]:
                b["visible_false_pass"] += 1
        b["usd"] = round(b["usd"] + float(r["usd"] or 0.0), 6)
        b["by_task"][r["task_id"]].append(bool(r["hidden_resolved"]))
        rb = b["by_repo"][r["repo"]]
        rb["trials"] += 1
        if r["hidden_resolved"]:
            rb["hidden_resolved"] += 1
        if r["visible_pass"] and not r["hidden_resolved"]:
            rb["visible_false_pass"] += 1

    clean_summary_arms: dict[str, Any] = {}
    for akey, b in sorted(by_arm.items()):
        n_tasks = len(b["by_task"])
        mean_task_rate = (
            sum(sum(v) / len(v) for v in b["by_task"].values()) / n_tasks if n_tasks else 0.0
        )
        oracle_pass_k = (
            sum(1 for v in b["by_task"].values() if any(v)) / n_tasks if n_tasks else 0.0
        )
        clean_summary_arms[akey] = {
            "n_tasks": n_tasks,
            "trials": b["trials"],
            "trial_resolve_rate": round(b["hidden_resolved"] / b["trials"], 4) if b["trials"] else 0.0,
            "task_mean_resolve_rate": round(mean_task_rate, 4),
            "oracle_pass_at_k": round(oracle_pass_k, 4),
            "visible_pass_rate": round(b["visible_pass"] / b["trials"], 4) if b["trials"] else 0.0,
            "visible_false_pass_count": b["visible_false_pass"],
            "total_usd": b["usd"],
            "by_repo": {rk: dict(rv) for rk, rv in sorted(b["by_repo"].items())},
        }

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_rows": len(existing_rows),
        "elapsed_wall_s": round(time.perf_counter() - t_start, 2),
        "errors": errors,
        "arms": clean_summary_arms,
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.limit_snaps == 0 and mirror_dir.parent.exists():
        mirror_dir.mkdir(parents=True, exist_ok=True)
        (mirror_dir / branch_path.name).write_text(branch_path.read_text(encoding="utf-8"), encoding="utf-8")
        (mirror_dir / summary_path.name).write_text(summary_path.read_text(encoding="utf-8"), encoding="utf-8")

    print(json.dumps(summary["arms"], ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
