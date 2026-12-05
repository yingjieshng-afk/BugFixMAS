#!/usr/bin/env python3
"""Stage 3 M2: Deterministic Chronological Native Historical Task Miner.

Mines fresh, non-overlapping, 100% deterministic Fail-to-Pass (F2P) tasks from local git
repositories (`sympy`, `sqlfluff`, `requests`, `astropy`) to build a sealed confirmation
benchmark (target >= 150 tasks, hard floor >= 100 tasks) strictly disjoint from Dev-99.

Pure Python standard library (zero external dependencies). Enforces:
1. Strict exclusion of all existing Dev-99 tasks by `fix_commit`, `base_commit`, PR/issue #,
   and `(repo, target_relpath, anchor_hint)` (`file::func` dedup).
2. Chronological newest-first scanning (mitigating pretraining contamination & enabling temporal audit).
3. Zero path-prefix leakage in `problem_statement` (no `repo (path/to/file.py):` prefix, no test names).
4. Hard 2x deterministic F2P gate (< 45s per pytest run):
   - Base commit + `test_patch` MUST fail with `rc == 1` (rejects collection error rc=2, no-tests rc=5, timeout rc=124).
   - Base commit + `test_patch` + `code_patch` MUST compile and pass `rc == 0` TWICE consecutively.
5. Resumable JSONL checkpointing + 1 worker per repo (zero `.git/worktrees` lock contention).
6. Exports an importable Python dataset module matching `native_holdout_ext20_tasks.py`.
"""

from __future__ import annotations

import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pprint
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Mapping, Sequence

EXPECTED_SCHEMA_SHA256 = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"
DEFAULT_REPOS: tuple[str, ...] = ("sympy", "sqlfluff", "requests", "astropy")
DEFAULT_QUOTAS: dict[str, int] = {
    "sympy": 65,
    "sqlfluff": 45,
    "astropy": 35,
    "requests": 20,
}

_TEST_DIR_PARTS = {"tests", "test", "testing", "__tests__"}
_SKIP_SUBJECT_RE = re.compile(
    r"^(?:docs?|ci|chore|build|style|revert|release|bump|typo|merge|wip|test|tests|lint|format)\b",
    re.IGNORECASE,
)
_PR_NUM_RE = re.compile(r"#(\d{2,7})\b")
_ADDED_TEST_DEF_RE = re.compile(r"^\+\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(", re.M)
_HUNK_CTX_TEST_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+\d+(?:,\d+)?\s+@@.*\bdef\s+(test_[A-Za-z0-9_]+)\b", re.M)
_HUNK_CTX_CODE_RE = re.compile(r"^@@\s+-\d+(?:,\d+)?\s+\+\d+(?:,\d+)?\s+@@.*\b(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.M)
_DISALLOWED_EXTS = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".pyx", ".pxd", ".f", ".f90", ".rs", ".go", ".js", ".ts"}
_PY_PATH_RE = re.compile(r"\b[A-Za-z0-9_./-]+\.py\b")


def is_test_path(relpath: str) -> bool:
    rel = str(relpath).replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p]
    if not parts:
        return False
    if any(p in _TEST_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _extract_first_literals(py_path: Path, target_names: set[str]) -> dict[str, Any]:
    if not py_path.exists():
        return {}
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for node in tree.body:
        name: str | None = None
        val: ast.AST | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, val = node.targets[0].id, node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            name, val = node.target.id, node.value
        if name in target_names and name not in out and val is not None:
            try:
                out[name] = ast.literal_eval(val)
            except Exception:
                pass
    return out


def load_existing_exclusions(repo_root: Path) -> dict[str, set[str]]:
    """Collect all existing Dev-99 commits, PR numbers, task_ids, and file::func keys to guarantee zero overlap."""
    ex = {
        "task_ids": set(),
        "commits": set(),
        "pr_keys": set(),
        "file_func_keys": set(),
    }
    ds = repo_root / "src" / "dataset"
    specs_list: list[dict[str, Any]] = []

    sw_path = ds / "swebench_historical_tasks.py"
    if sw_path.exists():
        ns: dict[str, Any] = {}
        try:
            exec(sw_path.read_text(encoding="utf-8"), ns)
            specs_list.extend(list(ns.get("SWEBENCH_HISTORICAL_SPECS_RAW") or ()))
        except Exception:
            pass

    for fname, var_name in (
        ("cross_repo_native_historical_tasks.py", "CROSS_REPO_NATIVE_HIST_15_SPECS_RAW"),
        ("native_holdout_ext20_tasks.py", "NATIVE_HOLDOUT_EXT20_SPECS_RAW"),
        ("stratified_scale_tasks.py", "EXTENDED_STRATIFIED_24_SPECS_RAW"),
    ):
        lit = _extract_first_literals(ds / fname, {var_name})
        specs_list.extend(list(lit.get(var_name) or ()))

    for s in specs_list:
        tid = str(s.get("task_id") or "")
        repo = str(s.get("repo_name") or "")
        if tid:
            ex["task_ids"].add(tid)
            m_tid = re.search(r"-(\d{3,7})$", tid)
            if m_tid and repo:
                ex["pr_keys"].add(f"{repo}#{m_tid.group(1)}")
        for k in ("base_commit", "fix_commit"):
            sha = str(s.get(k) or "").strip()
            if sha and sha != "HEAD":
                ex["commits"].add(sha)
                ex["commits"].add(sha[:12])
        prob = str(s.get("problem_statement") or "")
        for pr in _PR_NUM_RE.findall(prob):
            if repo:
                ex["pr_keys"].add(f"{repo}#{pr}")
        target = str(s.get("target_relpath") or "")
        anchor = str(s.get("anchor_hint") or "")
        if repo and target and anchor:
            ex["file_func_keys"].add(f"{repo}::{target}::{anchor}")
    return ex


def sanitize_problem_statement(repo: str, subject: str, body: str, test_names: Sequence[str]) -> str:
    """Produce a clean, path-free, zero-leakage problem description from commit metadata."""
    clean_subj = re.sub(r"\s+", " ", (subject or "").strip())
    clean_subj = _PY_PATH_RE.sub("<module>", clean_subj)
    for tn in test_names:
        if tn:
            clean_subj = re.sub(rf"\b{re.escape(tn)}\b", "<test>", clean_subj, flags=re.IGNORECASE)

    extra_lines: list[str] = []
    for raw in (body or "").splitlines():
        ln = raw.strip()
        if not ln:
            continue
        low = ln.lower()
        if any(
            low.startswith(pref)
            for pref in (
                "signed-off-by:",
                "co-authored-by:",
                "reviewed-by:",
                "fixes #",
                "closes #",
                "pr #",
                "merge ",
                "cherry picked from",
                "backport",
            )
        ):
            continue
        if _PY_PATH_RE.search(ln) or "test_" in low or "http://" in low or "https://" in low:
            continue
        extra_lines.append(ln)
        if len(extra_lines) >= 2:
            break

    desc = f"Historical bug fix in `{repo}`: {clean_subj}."
    if extra_lines:
        desc += " Details: " + " ".join(extra_lines)[:260]
    return desc


def _extract_primary_anchor(code_patch: str) -> str | None:
    m = _HUNK_CTX_CODE_RE.search(code_patch or "")
    if m:
        return m.group(1)
    m2 = re.search(r"^[+-]\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", code_patch or "", re.M)
    if m2:
        return m2.group(1)
    m3 = re.search(r"^[+-]\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\b", code_patch or "", re.M)
    if m3:
        return m3.group(1)
    return None


def _parse_gold_span_and_deg(code_patch: str, test_patch: str, test_files: Sequence[str]) -> tuple[int, bool]:
    max_span = 0
    cur_hunks: list[tuple[int, int]] = []
    for ln in (code_patch or "").splitlines():
        if ln.startswith("diff --git "):
            if cur_hunks:
                max_span = max(max_span, max(e for _, e in cur_hunks) - min(s for s, _ in cur_hunks) + 1)
            cur_hunks = []
        elif ln.startswith("@@ "):
            m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", ln)
            if m:
                s = int(m.group(1))
                l = int(m.group(2)) if m.group(2) is not None else 1
                cur_hunks.append((s, s + max(l - 1, 0)))
    if cur_hunks:
        max_span = max(max_span, max(e for _, e in cur_hunks) - min(s for s, _ in cur_hunks) + 1)

    new_test_files: set[str] = set()
    cur_tf: str | None = None
    for ln in (test_patch or "").splitlines():
        if ln.startswith("diff --git "):
            m = re.search(r" b/(.+)$", ln)
            cur_tf = m.group(1).strip() if m else None
        elif ln.startswith("new file mode") and cur_tf:
            new_test_files.add(cur_tf)
    reg_deg = len([tf for tf in test_files if tf not in new_test_files]) == 0
    return max_span, reg_deg


def _extract_test_names_from_patch(test_patch: str) -> list[str]:
    names: list[str] = []
    for rx in (_ADDED_TEST_DEF_RE, _HUNK_CTX_TEST_RE):
        for m in rx.finditer(test_patch or ""):
            nm = m.group(1).strip()
            if nm and nm not in names:
                names.append(nm)
    return names


def _resolve_repo_python(
    wt_dir: Path,
    repo_name: str,
    repo_root: Path,
    explicit_python: str | None = None,
) -> str:
    env = os.environ.copy()
    src_dir = wt_dir / "src"
    env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
    guard_code = (
        f"import importlib, pathlib; m=importlib.import_module({repo_name!r}); "
        "p=pathlib.Path(m.__file__).resolve(); "
        "assert p.is_relative_to(pathlib.Path.cwd().resolve()), f'wrong import: {p}'"
    )
    candidates: list[str] = []
    for cand in (
        explicit_python,
        os.environ.get("BUGFIXMAS_REPO_PYTHON", "").strip(),
        str((repo_root / ".lazy_envs" / repo_name / "bin" / "python").resolve()),
        sys.executable,
        "/home/eternity/miniconda3/bin/python",
    ):
        if cand and cand not in candidates and Path(cand).exists():
            candidates.append(cand)
    if not candidates:
        candidates.append(sys.executable)

    last_err = ""
    for cand in candidates:
        try:
            proc = subprocess.run(
                [cand, "-c", guard_code],
                cwd=wt_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=12,
            )
            if proc.returncode == 0:
                return cand
            last_err = (proc.stderr or proc.stdout or "").strip()[-200:]
        except Exception as exc:
            last_err = str(exc)
    raise RuntimeError(f"No valid python interpreter for {repo_name}: {last_err}")


def _run_pytest_check(
    wt_dir: Path,
    py_exec: str,
    pytest_args: Sequence[str],
    timeout_sec: int,
) -> tuple[int, str, float]:
    env = os.environ.copy()
    src_dir = wt_dir / "src"
    env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [py_exec, "-m", "pytest", "-q", *pytest_args, "--tb=short"],
            cwd=wt_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return proc.returncode, ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip(), round(time.perf_counter() - t0, 3)
    except subprocess.TimeoutExpired:
        return 124, f"timeout after {timeout_sec}s", round(time.perf_counter() - t0, 3)


def verify_candidate_in_worktree(
    *,
    repo_dir: Path,
    repo_name: str,
    repo_root: Path,
    base_commit: str,
    code_patch: str,
    test_patch: str,
    code_files: Sequence[str],
    pytest_args: Sequence[str],
    timeout_sec: int = 45,
    explicit_python: str | None = None,
    use_unittest_fallback: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """Run hard 2x deterministic F2P gate: fail on base (rc==1) -> pass on gold twice (rc==0, rc==0)."""
    wt_prefix = os.getenv("BUGFIX_WT_PREFIX") or "mine_wt_"
    tmp_root = Path(tempfile.mkdtemp(prefix=wt_prefix))
    wt_dir = tmp_root / "wt"
    diag: dict[str, Any] = {}
    try:
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_commit],
            check=True,
            capture_output=True,
            text=True,
        )
        tp = subprocess.run(
            ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
            input=test_patch,
            capture_output=True,
            text=True,
        )
        if tp.returncode != 0:
            return False, f"test_patch_apply_failed:{tp.stderr.strip()[:120]}", diag

        py_exec = _resolve_repo_python(wt_dir, repo_name, repo_root, explicit_python=explicit_python)
        diag["python_exec"] = py_exec

        def _exec_tests() -> tuple[int, str, float]:
            rc, out, dt = _run_pytest_check(wt_dir, py_exec, pytest_args, timeout_sec)
            if use_unittest_fallback and rc != 0 and "No module named pytest" in out:
                # Pure-stdlib unittest fallback strictly for synthetic sandbox unit tests
                env = os.environ.copy()
                src_dir = wt_dir / "src"
                env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
                t0 = time.perf_counter()
                test_file = next((a for a in pytest_args if str(a).endswith(".py")), "")
                proc = subprocess.run(
                    [py_exec, "-m", "unittest", test_file],
                    cwd=wt_dir,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_sec,
                )
                return proc.returncode, (proc.stdout + "\n" + proc.stderr).strip(), round(time.perf_counter() - t0, 3)
            return rc, out, dt

        # Gate 1: Must fail cleanly on base_commit (rc == 1)
        rc_base, out_base, dt_base = _exec_tests()
        diag["base_rc"] = rc_base
        diag["base_wall_s"] = dt_base
        if rc_base != 1:
            return False, f"base_gate_rejected:rc={rc_base}:{out_base[-120:]}", diag

        # Apply gold code_patch
        cp = subprocess.run(
            ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
            input=code_patch,
            capture_output=True,
            text=True,
        )
        if cp.returncode != 0:
            return False, f"code_patch_apply_failed:{cp.stderr.strip()[:120]}", diag

        # Syntax check modified code files
        comp = subprocess.run(
            [py_exec, "-m", "py_compile", *code_files],
            cwd=wt_dir,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if comp.returncode != 0:
            return False, f"compile_failed:{comp.stderr.strip()[:120]}", diag

        # Gate 2 & 3: Must pass TWICE consecutively (2x determinism)
        rc_gold1, out_gold1, dt_gold1 = _exec_tests()
        diag["gold1_rc"] = rc_gold1
        diag["gold1_wall_s"] = dt_gold1
        if rc_gold1 != 0:
            return False, f"gold_run1_failed:rc={rc_gold1}:{out_gold1[-120:]}", diag

        rc_gold2, out_gold2, dt_gold2 = _exec_tests()
        diag["gold2_rc"] = rc_gold2
        diag["gold2_wall_s"] = dt_gold2
        if rc_gold2 != 0:
            return False, f"gold_run2_flaky:rc={rc_gold2}:{out_gold2[-120:]}", diag

        return True, "ok_2x_deterministic", diag
    except Exception as exc:
        return False, f"exception:{type(exc).__name__}:{str(exc)[:140]}", diag
    finally:
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)],
            capture_output=True,
            text=True,
        )
        shutil.rmtree(tmp_root, ignore_errors=True)


def mine_single_repo(
    *,
    repo_name: str,
    repos_dir: Path,
    repo_root: Path,
    quota: int,
    scan_limit: int,
    timeout_sec: int,
    exclusions: Mapping[str, set[str]],
    out_accepted_path: Path,
    out_rejected_path: Path,
    write_lock: threading.Lock,
    already_seen_commits: set[str],
    existing_accepted_for_repo: list[dict[str, Any]],
    since: str = "",
    until: str = "",
    explicit_python: str | None = None,
    use_unittest_fallback: bool = False,
) -> list[dict[str, Any]]:
    repo_dir = (repos_dir / repo_name).resolve()
    if not repo_dir.exists():
        print(f"[MINE][WARN] repo directory not found: {repo_dir}", flush=True)
        return list(existing_accepted_for_repo)

    accepted = list(existing_accepted_for_repo)
    seen_pr = set(exclusions["pr_keys"])
    seen_ff = set(exclusions["file_func_keys"])
    seen_subjects: set[str] = set()
    for item in accepted:
        for pr in _PR_NUM_RE.findall(str(item.get("commit_subject") or "")):
            seen_pr.add(f"{repo_name}#{pr}")
        if item.get("target_relpath") and item.get("anchor_hint"):
            seen_ff.add(f"{repo_name}::{item['target_relpath']}::{item['anchor_hint']}")

    if len(accepted) >= quota:
        print(f"[MINE] {repo_name}: already satisfied quota {len(accepted)}/{quota}", flush=True)
        return accepted

    log_cmd = [
        "git",
        "-C",
        str(repo_dir),
        "log",
        "--no-merges",
        f"-n{int(scan_limit)}",
        "--format=%H%x09%P%x09%cI%x09%s",
    ]
    if since:
        log_cmd.append(f"--since={since}")
    if until:
        log_cmd.append(f"--until={until}")
    log_cmd.append("HEAD")

    proc = subprocess.run(log_cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f"git log failed for {repo_name}: {proc.stderr.strip()}")

    def _log_reject(fix_sha: str, reason: str) -> None:
        rec = {"repo": repo_name, "fix_commit": fix_sha, "reason": reason}
        with write_lock:
            with out_rejected_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    for line in proc.stdout.splitlines():
        if len(accepted) >= quota:
            break
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        fix_sha, parents_s, commit_date, subject = parts
        parents = parents_s.strip().split()
        if len(parents) != 1:
            continue
        base_sha = parents[0]

        if fix_sha in already_seen_commits or fix_sha in exclusions["commits"] or fix_sha[:12] in exclusions["commits"]:
            continue
        if base_sha in exclusions["commits"] or base_sha[:12] in exclusions["commits"]:
            continue
        if _SKIP_SUBJECT_RE.match(subject.strip()):
            continue

        prs = _PR_NUM_RE.findall(subject)
        if any(f"{repo_name}#{pr}" in seen_pr for pr in prs):
            continue
        norm_subj = re.sub(r"[^a-z0-9]+", " ", _PR_NUM_RE.sub("", subject).lower()).strip()
        if norm_subj and norm_subj in seen_subjects:
            continue

        # Fast numstat prescreen
        ns_proc = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", "--numstat", base_sha, fix_sha],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if ns_proc.returncode != 0:
            continue
        code_files: list[str] = []
        test_files: list[str] = []
        code_churn = 0
        test_churn = 0
        bad_file = False
        for nln in ns_proc.stdout.splitlines():
            cols = nln.split("\t")
            if len(cols) < 3:
                continue
            add_s, del_s, rel = cols[0], cols[1], cols[2].strip()
            if add_s == "-" or del_s == "-" or "=>" in rel:
                bad_file = True
                break
            ext = Path(rel).suffix.lower()
            if ext in _DISALLOWED_EXTS:
                bad_file = True
                break
            if ext != ".py":
                continue
            churn = int(add_s) + int(del_s)
            if is_test_path(rel):
                test_files.append(rel)
                test_churn += churn
            else:
                code_files.append(rel)
                code_churn += churn

        if bad_file:
            continue
        if not (1 <= len(code_files) <= 3) or not (1 <= len(test_files) <= 3):
            continue
        if not (2 <= code_churn <= 120) or not (3 <= test_churn <= 220):
            continue

        code_patch = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", base_sha, fix_sha, "--", *code_files],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
        test_patch = subprocess.run(
            ["git", "-C", str(repo_dir), "diff", base_sha, fix_sha, "--", *test_files],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
        if not code_patch.strip() or not test_patch.strip():
            continue

        test_names = _extract_test_names_from_patch(test_patch)
        if not (1 <= len(test_names) <= 6):
            continue

        anchor_hint = _extract_primary_anchor(code_patch)
        target_rel = code_files[0]
        ff_key = f"{repo_name}::{target_rel}::{anchor_hint}" if anchor_hint else ""
        if ff_key and ff_key in seen_ff:
            continue

        # Construct deterministic task_id
        suffix = prs[0] if prs else f"c{fix_sha[:8]}"
        task_id = f"{repo_name}__{repo_name}-{suffix}"
        if task_id in exclusions["task_ids"] or any(a["task_id"] == task_id for a in accepted):
            task_id = f"{repo_name}__{repo_name}-c{fix_sha[:8]}"

        pytest_args = (
            ["-c", "/dev/null", "--noconftest", *test_files, "-k", " or ".join(test_names)]
            if repo_name == "astropy"
            else [*test_files, "-k", " or ".join(test_names)]
        )
        ok, reason, diag = verify_candidate_in_worktree(
            repo_dir=repo_dir,
            repo_name=repo_name,
            repo_root=repo_root,
            base_commit=base_sha,
            code_patch=code_patch,
            test_patch=test_patch,
            code_files=code_files,
            pytest_args=pytest_args,
            timeout_sec=timeout_sec,
            explicit_python=explicit_python,
            use_unittest_fallback=use_unittest_fallback,
        )
        already_seen_commits.add(fix_sha)
        if not ok:
            _log_reject(fix_sha, reason)
            continue

        body = subprocess.run(
            ["git", "-C", str(repo_dir), "show", "-s", "--format=%b", fix_sha],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        prob_stmt = sanitize_problem_statement(repo_name, subject, body, test_names)
        max_span, reg_deg = _parse_gold_span_and_deg(code_patch, test_patch, test_files)

        record = {
            "task_id": task_id,
            "repo_name": repo_name,
            "target_relpath": target_rel,
            "extra_relpaths": tuple(code_files[1:]),
            "base_commit": base_sha,
            "fix_commit": fix_sha,
            "commit_date_iso": commit_date,
            "commit_subject": subject,
            "anchor_hint": anchor_hint,
            "problem_statement": prob_stmt,
            "pytest_args": pytest_args,
            "python_executable": None,
            "test_patch": test_patch,
            "gold_patch": code_patch,
            "meta": {
                "n_code_files": len(code_files),
                "is_multi_file": len(code_files) > 1,
                "code_churn_lines": code_churn,
                "gold_max_span_lines": max_span,
                "exceeds_r35_window": (len(code_files) > 1 or max_span > 71),
                "regression_degenerate": reg_deg,
                "pr_numbers": prs,
                "verify_diag": diag,
            },
        }
        for pr in prs:
            seen_pr.add(f"{repo_name}#{pr}")
        if ff_key:
            seen_ff.add(ff_key)
        if norm_subj:
            seen_subjects.add(norm_subj)
        accepted.append(record)

        with write_lock:
            with out_accepted_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            print(
                f"[MINE][OK] {repo_name} ({len(accepted)}/{quota}) | {task_id} | "
                f"date={commit_date[:10]} files={len(code_files)} span={max_span}L deg={reg_deg} "
                f"wall={diag.get('gold1_wall_s', 0):.1f}s/{diag.get('gold2_wall_s', 0):.1f}s",
                flush=True,
            )

    return accepted


def export_dataset_python_module(out_py: Path, records: Sequence[Mapping[str, Any]]) -> None:
    """Generate a clean, self-contained dataset module compatible with F2PPatchEvaluator."""
    out_py.parent.mkdir(parents=True, exist_ok=True)
    specs_raw = [
        {
            "task_id": r["task_id"],
            "repo_name": r["repo_name"],
            "target_relpath": r["target_relpath"],
            "extra_relpaths": tuple(r.get("extra_relpaths") or ()),
            "base_commit": r["base_commit"],
            "fix_commit": r["fix_commit"],
            "anchor_hint": r.get("anchor_hint"),
            "problem_statement": r["problem_statement"],
            "pytest_args": list(r["pytest_args"]),
            "python_executable": None,
            "test_patch": r["test_patch"],
        }
        for r in records
    ]
    golds = {r["task_id"]: r["gold_patch"] for r in records}
    meta = {
        r["task_id"]: {
            "commit_date_iso": r.get("commit_date_iso", ""),
            **(r.get("meta") or {}),
        }
        for r in records
    }
    by_repo = Counter(r["repo_name"] for r in records)
    repo_summary = ", ".join(f"{k}={v}" for k, v in sorted(by_repo.items()))
    content = (
        f'"""Stage 3 Sealed Confirmation Dataset: {len(records)} freshly mined native historical F2P tasks.\n\n'
        f"Distribution: {repo_summary}\n"
        f"Generated UTC: {datetime.now(timezone.utc).isoformat()}\n"
        "Every task passed the 2x deterministic F2P gate (fail rc=1 on base_commit -> pass rc=0 twice on gold).\n"
        "Strictly disjoint from Dev-99 (0 commit, PR, or file::func overlap) and zero path-prefix leakage.\n"
        '"""\n\n'
        "from __future__ import annotations\n\n"
        "from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator, F2PTaskSpec\n\n"
        f"NATIVE_MINED_CONFIRM_SPECS_RAW: list[dict] = {pprint.pformat(specs_raw, width=110, sort_dicts=True)}\n\n"
        f"NATIVE_MINED_CONFIRM_GOLD_PATCHES: dict[str, str] = {pprint.pformat(golds, width=110, sort_dicts=True)}\n\n"
        f"NATIVE_MINED_CONFIRM_META: dict[str, dict] = {pprint.pformat(meta, width=110, sort_dicts=True)}\n\n"
        'NATIVE_MINED_CONFIRM_IDS: list[str] = [item["task_id"] for item in NATIVE_MINED_CONFIRM_SPECS_RAW]\n\n'
        "NATIVE_MINED_CONFIRM_TASKS: dict[str, F2PTaskSpec] = {\n"
        '    item["task_id"]: F2PTaskSpec(\n'
        '        task_id=item["task_id"],\n'
        '        repo_name=item["repo_name"],\n'
        '        target_relpath=item["target_relpath"],\n'
        '        pytest_args=list(item["pytest_args"]),\n'
        '        bug_patch="",\n'
        '        anchor_hint=item.get("anchor_hint"),\n'
        '        problem_statement=item.get("problem_statement", ""),\n'
        "        python_executable=None,\n"
        '        extra_relpaths=tuple(item.get("extra_relpaths", ())),\n'
        '        base_commit=item["base_commit"],\n'
        '        test_patch=item["test_patch"],\n'
        "    )\n"
        "    for item in NATIVE_MINED_CONFIRM_SPECS_RAW\n"
        "}\n\n\n"
        "def build_f2p_evaluator_with_confirm(\n"
        '    repos_dir: str = "dataset/repos",\n'
        "    timeout_sec: int = 45,\n"
        ") -> F2PPatchEvaluator:\n"
        "    return F2PPatchEvaluator(repos_dir=repos_dir, tasks=dict(NATIVE_MINED_CONFIRM_TASKS), timeout_sec=timeout_sec)\n"
    )
    out_py.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3 M2: Deterministic Native Historical Task Miner")
    default_root = Path(__file__).resolve().parents[1]
    parser.add_argument("--repo-root", type=str, default=str(default_root))
    parser.add_argument("--repos-dir", type=str, default="")
    parser.add_argument("--repos", type=str, default=",".join(DEFAULT_REPOS))
    parser.add_argument("--quotas", type=str, default="", help="Override quotas, e.g. sympy=65,sqlfluff=45,astropy=35,requests=20")
    parser.add_argument("--scan-limit", type=int, default=1200)
    parser.add_argument("--timeout-sec", type=int, default=45)
    parser.add_argument("--since", type=str, default="")
    parser.add_argument("--until", type=str, default="")
    parser.add_argument("--out-dir", type=str, default="")
    parser.add_argument("--export-py", type=str, default="")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    schema_path = repo_root / "src" / "interfaces" / "schema.py"
    if schema_path.exists():
        sha = hashlib.sha256(schema_path.read_bytes()).hexdigest()
        if sha != EXPECTED_SCHEMA_SHA256:
            raise RuntimeError(f"schema.py SHA-256 mismatch: {sha}")

    repos_dir = Path(args.repos_dir).resolve() if args.repos_dir else (repo_root / "dataset" / "repos")
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (repo_root / "outputs" / "stage3_mined_confirm")
    out_dir.mkdir(parents=True, exist_ok=True)
    export_py = Path(args.export_py).resolve() if args.export_py else (repo_root / "src" / "dataset" / "native_mined_confirm_tasks.py")

    repos = [r.strip() for r in args.repos.split(",") if r.strip()]
    quotas = dict(DEFAULT_QUOTAS)
    if args.quotas.strip():
        for pair in args.quotas.split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                quotas[k.strip()] = int(v.strip())

    exclusions = load_existing_exclusions(repo_root)
    acc_path = out_dir / "mined_candidates.jsonl"
    rej_path = out_dir / "mined_rejected.jsonl"

    existing_by_repo: dict[str, list[dict[str, Any]]] = {r: [] for r in repos}
    already_seen: set[str] = set()
    if acc_path.exists():
        for ln in acc_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            obj = json.loads(ln)
            already_seen.add(str(obj.get("fix_commit") or ""))
            if obj.get("repo_name") in existing_by_repo:
                existing_by_repo[obj["repo_name"]].append(obj)
    if rej_path.exists():
        for ln in rej_path.read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            obj = json.loads(ln)
            already_seen.add(str(obj.get("fix_commit") or ""))

    active_quotas = {k: quotas.get(k, 25) for k in repos}
    print(
        f"[MINE] repos={repos} quotas={active_quotas} | "
        f"excluded_dev_tasks={len(exclusions['task_ids'])} resumed_seen={len(already_seen)}",
        flush=True,
    )

    write_lock = threading.Lock()
    all_accepted: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, len(repos))) as ex:
        futs = {
            ex.submit(
                mine_single_repo,
                repo_name=r,
                repos_dir=repos_dir,
                repo_root=repo_root,
                quota=active_quotas[r],
                scan_limit=args.scan_limit,
                timeout_sec=args.timeout_sec,
                exclusions=exclusions,
                out_accepted_path=acc_path,
                out_rejected_path=rej_path,
                write_lock=write_lock,
                already_seen_commits=set(already_seen),
                existing_accepted_for_repo=existing_by_repo[r],
                since=args.since,
                until=args.until,
            ): r
            for r in repos
        }
        for fut in as_completed(futs):
            all_accepted.extend(fut.result())

    all_accepted.sort(key=lambda r: (r["repo_name"], r.get("commit_date_iso", ""), r["task_id"]))
    export_dataset_python_module(export_py, all_accepted)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_mined": len(all_accepted),
        "by_repo": dict(Counter(r["repo_name"] for r in all_accepted)),
        "multi_file_count": sum(1 for r in all_accepted if r["meta"]["is_multi_file"]),
        "exceeds_r35_count": sum(1 for r in all_accepted if r["meta"]["exceeds_r35_window"]),
        "regression_degenerate_count": sum(1 for r in all_accepted if r["meta"]["regression_degenerate"]),
        "export_py": str(export_py),
    }
    (out_dir / "mined_confirm_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"[MINE DONE] {json.dumps(summary)}", flush=True)


if __name__ == "__main__":
    main()
