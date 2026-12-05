"""Stage 4 Build 2: Bounded Execution-Guided Multi-File Interactive Repair Agent.

Replaces single-turn static diff emission with a bounded, transactional read/search/edit/run loop
operating strictly on the pre-fix `base_commit` checkout (zero access to hidden `test_patch` or
`gold_patch`).

Tools exposed to the agent inside its isolated git worktree:
  1. search_code(query, path_prefix="")        - grep across base repo (source + base tests)
  2. read_file(path, start_line=1, end_line=120) - read numbered lines from any base repo file
  3. edit_file(path, old_str, new_str)         - transactional exact replace + instant py_compile
                                                 check (auto-reverts on syntax error) + diff preview
  4. run_python(code)                          - run a bounded Python snippet in worktree (15s cap)
  5. run_pytest(target, k_expr="")             - run existing base-repo pytest tests (25s cap)
  6. get_diff()                                - inspect current accumulated multi-file `git diff`
  7. finish(summary)                           - stop and return current `git diff`

Design invariants:
  - Strictly zero edits to `src/interfaces/schema.py`.
  - Enforces hard step cap (`max_steps`), wall-time cap (`max_wall_s`), and no-progress stop rule.
  - Emits rich failure-mode telemetry (whether base tests were read, pytest run, edit failures,
    syntax reverts, multi-file edits, total tokens & USD).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

from src.evaluation.att0_snapshot import estimate_tokens_usd
from src.evaluation.dag_llm_evaluator import LLMClient, strip_synthetic_path_prefix
from src.evaluation.repo_search_tools import RepoSearchError, safe_repo_path

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_JSON_FENCE_RE = re.compile(r"```(?:json|action)?\s*(\{.*?\})\s*```", re.S)
_DSML_INVOKE_RE = re.compile(
    r"<[｜|]DSML[｜|]\s*invoke\s+name=[\"']([^\"']+)[\"']\s*>(.*?)</[｜|]DSML[｜|]\s*invoke>",
    re.S,
)
_DSML_PARAM_RE = re.compile(
    r"<[｜|]DSML[｜|]\s*parameter\s+name=[\"']([^\"']+)[\"'](?:\s+string=[\"'](true|false)[\"'])?\s*>(.*?)</[｜|]DSML[｜|]\s*parameter>",
    re.S,
)


@dataclass
class InteractiveRepairResult:
    task_id: str
    repo: str
    model_id: str
    resolved: bool
    patch_diff: str
    n_steps: int
    stop_reason: str
    files_read: list[str] = field(default_factory=list)
    files_edited: list[str] = field(default_factory=list)
    read_base_test: bool = False
    ran_pytest: bool = False
    ran_python: bool = False
    edits_attempted: int = 0
    edits_applied: int = 0
    edit_match_failures: int = 0
    syntax_reverts: int = 0
    tool_parse_failures: int = 0
    in_tokens: int = 0
    out_tokens: int = 0
    usd: float = 0.0
    wall_s: float = 0.0
    failure_categories: list[str] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_tool_call(text: str) -> tuple[str, dict[str, Any]] | None:
    """Extract a single tool call `(name, args)` from JSON, fenced JSON, or DeepSeek DSML output."""
    raw = (text or "").strip()
    if not raw:
        return None

    # 1. DeepSeek DSML native invoke syntax
    dm = _DSML_INVOKE_RE.search(raw)
    if dm:
        tname = dm.group(1).strip()
        body = dm.group(2)
        dargs: dict[str, Any] = {}
        for pm in _DSML_PARAM_RE.finditer(body):
            pname = pm.group(1).strip()
            is_str = (pm.group(2) or "true").lower() == "true"
            pval_raw = pm.group(3)
            if not is_str:
                try:
                    dargs[pname] = json.loads(pval_raw.strip())
                except Exception:
                    dargs[pname] = pval_raw
            else:
                dargs[pname] = pval_raw
        return tname, dargs

    # 2. JSON / <tool_call> / fenced json
    candidates: list[str] = []
    m = _TOOL_CALL_RE.search(raw)
    if m:
        candidates.append(m.group(1))
    for fm in _JSON_FENCE_RE.finditer(raw):
        candidates.append(fm.group(1))
    first_brace = raw.find("{")
    last_brace = raw.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(raw[first_brace : last_brace + 1])

    for cand in candidates:
        try:
            obj = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("name"), str):
            args = obj.get("args")
            if args is None:
                args = obj.get("arguments")
            if args is None:
                args = {k: v for k, v in obj.items() if k != "name"}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            if isinstance(args, dict):
                return obj["name"].strip(), args
    return None


def _is_test_like(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    parts = low.split("/")
    return ("tests" in parts) or ("test" in parts) or parts[-1].startswith("test_")


def _tool_search_code(wt_dir: Path, query: str, path_prefix: str = "", max_hits: int = 25) -> str:
    q = (query or "").strip()
    if not q:
        return "ERROR: empty query"
    search_root = wt_dir
    if path_prefix.strip():
        try:
            search_root = safe_repo_path(wt_dir, path_prefix.strip())
        except RepoSearchError as exc:
            return f"ERROR: invalid path_prefix: {exc}"
    if not search_root.exists():
        return f"ERROR: path_prefix not found: {path_prefix}"

    hits: list[str] = []
    # Use git grep when available for speed and .git exclusion
    cmd = ["git", "-C", str(wt_dir), "grep", "-n", "-I", "-F", q]
    if path_prefix.strip():
        cmd.extend(["--", path_prefix.strip()])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    if proc.returncode in (0, 1):
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        for ln in lines[:max_hits]:
            hits.append(ln[:220])
        if not hits:
            # Retry case-insensitive
            cmd_i = ["git", "-C", str(wt_dir), "grep", "-n", "-i", "-I", "-F", q]
            if path_prefix.strip():
                cmd_i.extend(["--", path_prefix.strip()])
            proc_i = subprocess.run(cmd_i, capture_output=True, text=True, timeout=10)
            lines = [ln for ln in proc_i.stdout.splitlines() if ln.strip()]
            for ln in lines[:max_hits]:
                hits.append(ln[:220])
        if not hits:
            return f"No matches for {q!r} under {path_prefix or '<repo>'}."
        extra = f"\n... ({len(lines) - len(hits)} more matches omitted)" if len(lines) > len(hits) else ""
        return "\n".join(hits) + extra
    return f"ERROR: git grep failed (rc={proc.returncode}): {proc.stderr[:200]}"


def _tool_read_file(wt_dir: Path, rel_path: str, start_line: int = 1, end_line: int = 120) -> str:
    try:
        fpath = safe_repo_path(wt_dir, rel_path)
    except RepoSearchError as exc:
        return f"ERROR: invalid path: {exc}"
    if not fpath.is_file():
        return f"ERROR: file not found: {rel_path}"
    lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    s = max(1, int(start_line or 1))
    e = min(total, max(s, int(end_line or (s + 119))))
    if e - s + 1 > 160:
        e = s + 159
    numbered = [f"{ln_no:4d}: {lines[ln_no - 1]}" for ln_no in range(s, e + 1)]
    return f"FILE {rel_path} (lines {s}-{e} of {total}):\n" + "\n".join(numbered)


def _tool_edit_file(wt_dir: Path, rel_path: str, old_str: str, new_str: str) -> tuple[bool, str, str]:
    """Transactional exact replacement with instant py_compile guard.

    Returns (applied, status_tag, message).
    """
    try:
        fpath = safe_repo_path(wt_dir, rel_path)
    except RepoSearchError as exc:
        return False, "invalid_path", f"ERROR: invalid path: {exc}"
    if not fpath.is_file():
        return False, "missing_file", f"ERROR: file not found: {rel_path}"
    if not old_str:
        return False, "empty_old", "ERROR: old_str must be non-empty exact code from the file."
    if old_str == new_str:
        return False, "noop", "ERROR: new_str is identical to old_str."

    original = fpath.read_text(encoding="utf-8", errors="replace")
    count = original.count(old_str)
    if count == 0:
        return (
            False,
            "match_failed",
            f"ERROR: old_str not found verbatim in {rel_path}. Use read_file to copy exact lines/indentation.",
        )
    if count > 1:
        return (
            False,
            "ambiguous_match",
            f"ERROR: old_str matched {count} times in {rel_path}. Include 2-3 surrounding lines to make it unique.",
        )

    updated = original.replace(old_str, new_str, 1)
    fpath.write_text(updated, encoding="utf-8")

    # Instant syntax guard for Python files with automatic transactional rollback
    if fpath.suffix == ".py":
        try:
            py_compile.compile(str(fpath), doraise=True)
        except py_compile.PyCompileError as exc:
            fpath.write_text(original, encoding="utf-8")
            return False, "syntax_reverted", f"ERROR: edit caused Python SyntaxError and was REVERTED:\n{exc.msg}"

    diff_proc = subprocess.run(
        ["git", "-C", str(wt_dir), "diff", "--", rel_path],
        capture_output=True,
        text=True,
        timeout=10,
    )
    diff_preview = (diff_proc.stdout or "")[:1800]
    return True, "applied", f"OK: applied edit to {rel_path} (syntax valid).\nCurrent diff for {rel_path}:\n{diff_preview}"


_FORBIDDEN_PYTHON_RE = re.compile(
    r"\b(?:subprocess|os\.system|os\.popen|pty|commands)\b|['\"](?:git|pip)['\"]|\.git\b|git\s+(?:log|show|diff|blame|rev-list|cat-file)",
    re.I,
)


def _tool_run_python(
    wt_dir: Path,
    python_exe: str,
    code: str,
    worktree_env: Mapping[str, str] | None = None,
    timeout_sec: float = 15.0,
) -> str:
    snippet = (code or "").strip()
    if not snippet:
        return "ERROR: empty python code"
    if _FORBIDDEN_PYTHON_RE.search(snippet):
        return (
            "ERROR: run_python forbids subprocess/git/pip/shell invocations. "
            "Import repository modules directly and run pure Python assertions."
        )
    env = dict(worktree_env) if worktree_env is not None else dict(os.environ)
    if worktree_env is None:
        src_dir = wt_dir / "src"
        env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
    try:
        proc = subprocess.run(
            [python_exe, "-c", snippet],
            cwd=str(wt_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if len(out) > 2200:
            out = out[:1000] + "\n...[truncated]...\n" + out[-1000:]
        return f"EXIT_CODE={proc.returncode}\n{out or '(no output)'}"
    except subprocess.TimeoutExpired:
        return f"ERROR: run_python timed out after {timeout_sec}s."


def _tool_run_pytest(
    wt_dir: Path,
    python_exe: str,
    target: str,
    k_expr: str = "",
    worktree_env: Mapping[str, str] | None = None,
    timeout_sec: float = 25.0,
) -> str:
    tgt = (target or "").strip()
    if not tgt:
        return "ERROR: specify a test file path (e.g. sympy/core/tests/test_expr.py)."
    try:
        safe_repo_path(wt_dir, tgt.split("::")[0])
    except RepoSearchError as exc:
        return f"ERROR: invalid test target: {exc}"
    cmd = [python_exe, "-m", "pytest", "-q", "--tb=short", "--maxfail=3", tgt]
    if (k_expr or "").strip():
        cmd.extend(["-k", k_expr.strip()])
    env = dict(worktree_env) if worktree_env is not None else dict(os.environ)
    if worktree_env is None:
        src_dir = wt_dir / "src"
        env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(wt_dir),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        if len(out) > 2400:
            out = out[:900] + "\n...[truncated]...\n" + out[-1300:]
        return f"PYTEST_EXIT_CODE={proc.returncode}\n{out or '(no output)'}"
    except subprocess.TimeoutExpired:
        return f"ERROR: pytest timed out after {timeout_sec}s; narrow with -k <pattern>."


def _find_adjacent_base_test_hints(wt_dir: Path, target_relpath: str) -> list[str]:
    """Return existing pre-fix base test file paths near target_relpath (100% legal base files)."""
    rel = target_relpath.replace("\\", "/")
    p = Path(rel)
    stem = p.stem
    parent = p.parent
    cands: list[str] = []
    # Common Python repo layouts: <pkg>/tests/test_<stem>.py or test/<pkg>/test_<stem>.py
    probe_paths = [
        parent / "tests" / f"test_{stem}.py",
        parent.parent / "tests" / f"test_{stem}.py" if len(parent.parts) >= 2 else None,
        Path("test") / parent / f"test_{stem}.py",
    ]
    for cand in probe_paths:
        if cand is not None and (wt_dir / cand).is_file():
            cands.append(str(cand).replace("\\", "/"))
    if not cands:
        # Fast git ls-files lookup for test_<stem>.py
        proc = subprocess.run(
            ["git", "-C", str(wt_dir), "ls-files", f"*test*{stem}*.py"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0:
            for ln in proc.stdout.splitlines():
                if ln.strip() and ln.strip() not in cands:
                    cands.append(ln.strip())
                    if len(cands) >= 3:
                        break
    return cands[:3]


SYSTEM_PROMPT = """You are an expert Python repository debugging engineer operating inside a real git checkout.
You solve bugs through disciplined execution-guided investigation, NOT blind single-shot guessing.

Available tools — emit EXACTLY ONE tool call per turn wrapped in <tool_call>{"name": "...", "args": {...}}</tool_call>:
1. search_code: {"query": "symbol_or_text", "path_prefix": "optional/subdir"}
2. read_file: {"path": "relative/path.py", "start_line": 1, "end_line": 120}
3. edit_file: {"path": "relative/path.py", "old_str": "exact verbatim text", "new_str": "replacement text"}
4. run_python: {"code": "python snippet to reproduce bug or test fix"}
5. run_pytest: {"target": "path/to/test_file.py", "k_expr": "optional_pytest_k_filter"}
6. get_diff: {}
7. finish: {"summary": "brief summary of verified fix"}

Mandatory workflow discipline:
- FIRST read the target function AND check adjacent existing unit tests (or callers via search_code) to learn exact repository conventions, types, and contracts before editing.
- Use run_python to observe the current buggy behavior on base BEFORE editing.
- If the bug involves callers, subclasses, or multiple files, search_code for all affected symbols and coordinate multi-file edits.
- After edit_file, verify your fix with run_python AND run focused adjacent base tests via run_pytest to ensure zero regressions.
- Never modify test files unless the task explicitly asks to fix a test; only fix production code.
- Always output concise reasoning (1-3 sentences) followed by ONE <tool_call>...</tool_call> JSON object.
"""


def _preload_anchor_snippet(wt_dir: Path, target_relpath: str, anchor_hint: str | None) -> str:
    """Preload ~90 lines around anchor_hint in target_relpath (matches oracle_window starting info)."""
    try:
        fpath = safe_repo_path(wt_dir, target_relpath)
    except RepoSearchError:
        return ""
    if not fpath.is_file():
        return ""
    lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return ""
    center = 1
    if anchor_hint:
        for i, ln in enumerate(lines, 1):
            if anchor_hint in ln:
                center = i
                break
    s = max(1, center - 20)
    e = min(len(lines), s + 95)
    numbered = [f"{ln_no:4d}: {lines[ln_no - 1]}" for ln_no in range(s, e + 1)]
    return f"PRELOADED {target_relpath} (lines {s}-{e} of {len(lines)}):\n" + "\n".join(numbered)


def run_interactive_repair(
    *,
    spec: Any,
    f2p: Any,
    client: LLMClient,
    model_id: str,
    model_map: Mapping[str, str],
    max_steps: int = 16,
    max_wall_s: float = 210.0,
    temperature: float = 0.2,
    give_target_hint: bool = True,
) -> InteractiveRepairResult:
    """Execute bounded interactive repair loop on an isolated base_commit worktree."""
    t0 = time.perf_counter()
    repos_dir = Path(getattr(f2p, "repos_dir", "dataset/repos")).resolve()
    repo_dir = repos_dir / spec.repo_name
    wt_prefix = os.getenv("BUGFIX_WT_PREFIX") or "dag_llm_wt_A_"
    tmp_parent = Path(tempfile.mkdtemp(prefix=wt_prefix))
    wt_dir = tmp_parent / "wt"

    prob, _ = strip_synthetic_path_prefix((getattr(spec, "problem_statement", "") or "").strip())

    files_read: list[str] = []
    files_edited: list[str] = []
    read_base_test = False
    ran_pytest = False
    ran_python = False
    edits_attempted = 0
    edits_applied = 0
    edit_match_failures = 0
    syntax_reverts = 0
    tool_parse_failures = 0
    in_tokens = 0
    out_tokens = 0
    trace: list[dict[str, Any]] = []
    stop_reason = "max_steps"
    final_diff = ""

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

        # Resolve exact repo Python venv + PYTHONPATH (mpmath / numpy / src/sqlfluff / pytest)
        worktree_env = f2p._worktree_env(wt_dir) if hasattr(f2p, "_worktree_env") else dict(os.environ)
        if hasattr(f2p, "_resolve_python_executable"):
            try:
                python_exe = f2p._resolve_python_executable(
                    wt_dir, str(spec.repo_name), getattr(spec, "python_executable", None)
                )
            except Exception:
                python_exe = str(getattr(spec, "python_executable", "") or sys.executable)
        else:
            python_exe = str(getattr(spec, "python_executable", "") or sys.executable)
        if not Path(python_exe).exists():
            python_exe = sys.executable

        adj_tests = _find_adjacent_base_test_hints(wt_dir, str(spec.target_relpath))
        hint_lines = []
        preloaded = ""
        if give_target_hint:
            hint_lines.append(f"Primary target file: {spec.target_relpath}")
            if getattr(spec, "anchor_hint", None):
                hint_lines.append(f"Anchor symbol hint: {spec.anchor_hint}")
            if adj_tests:
                hint_lines.append(f"Existing base test file(s) nearby (pre-fix): {', '.join(adj_tests)}")
            preloaded = _preload_anchor_snippet(wt_dir, str(spec.target_relpath), getattr(spec, "anchor_hint", None))
            if preloaded:
                files_read.append(str(spec.target_relpath))

        # Do NOT expose commit hash from task_id to prevent git-history leakage
        user_intro = (
            f"Repo: {spec.repo_name}\n"
            f"Problem statement:\n{prob}\n\n"
            + ("\n".join(hint_lines) + "\n\n" if hint_lines else "")
            + (preloaded + "\n\n" if preloaded else "")
            + f"Budget: at most {max_steps} tool steps. "
            "First reproduce with run_python and check relevant base tests/callers if needed, then apply minimal edit_file changes (across all affected files if multi-file) and verify with run_python + run_pytest before calling finish."
        )
        messages: list[dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_intro},
        ]

        no_progress_streak = 0
        last_action_sig = ""

        for step in range(1, max_steps + 1):
            if (time.perf_counter() - t0) >= max_wall_s:
                stop_reason = "wall_timeout"
                break

            resp = client.chat(
                messages,
                model=model_id,
                max_tokens=1200,
                temperature=temperature,
            )
            in_tokens += int(resp.get("input_tokens", 0) or 0)
            out_tokens += int(resp.get("output_tokens", 0) or 0)
            content = str(resp.get("content", "") or "")
            if not content and (resp.get("input_tokens", 0) == 0):
                stop_reason = "api_error"
                break

            messages.append({"role": "assistant", "content": content})
            parsed = parse_tool_call(content)
            if parsed is None:
                tool_parse_failures += 1
                no_progress_streak += 1
                obs = (
                    "ERROR: Could not parse a valid <tool_call>{...}</tool_call> JSON object. "
                    "Emit ONE valid <tool_call>{\"name\": \"...\", \"args\": {...}}</tool_call>."
                )
                trace.append({"step": step, "tool": "parse_error", "obs_preview": obs[:160]})
                messages.append({"role": "user", "content": obs})
                if no_progress_streak >= 3:
                    stop_reason = "no_progress_parse"
                    break
                continue

            tname, targs = parsed
            action_sig = f"{tname}:{json.dumps(targs, sort_keys=True)[:200]}"
            if action_sig == last_action_sig:
                no_progress_streak += 1
            else:
                no_progress_streak = 0
            last_action_sig = action_sig

            if tname == "finish":
                stop_reason = "agent_finish"
                trace.append({"step": step, "tool": "finish", "summary": str(targs.get("summary", ""))[:200]})
                break

            if tname == "search_code":
                obs = _tool_search_code(wt_dir, str(targs.get("query", "")), str(targs.get("path_prefix", "")))
            elif tname == "read_file":
                rp = str(targs.get("path", ""))
                obs = _tool_read_file(wt_dir, rp, int(targs.get("start_line", 1) or 1), int(targs.get("end_line", 120) or 120))
                if not obs.startswith("ERROR:"):
                    if rp not in files_read:
                        files_read.append(rp)
                    if _is_test_like(rp):
                        read_base_test = True
            elif tname == "edit_file":
                edits_attempted += 1
                rp = str(targs.get("path", ""))
                ok, tag, obs = _tool_edit_file(wt_dir, rp, str(targs.get("old_str", "")), str(targs.get("new_str", "")))
                if ok:
                    edits_applied += 1
                    no_progress_streak = 0
                    if rp not in files_edited:
                        files_edited.append(rp)
                elif tag == "syntax_reverted":
                    syntax_reverts += 1
                elif tag in ("match_failed", "ambiguous_match"):
                    edit_match_failures += 1
            elif tname == "run_python":
                ran_python = True
                obs = _tool_run_python(wt_dir, python_exe, str(targs.get("code", "")), worktree_env=worktree_env)
            elif tname == "run_pytest":
                ran_pytest = True
                obs = _tool_run_pytest(
                    wt_dir, python_exe, str(targs.get("target", "")), str(targs.get("k_expr", "")), worktree_env=worktree_env
                )
            elif tname == "get_diff":
                dp = subprocess.run(["git", "-C", str(wt_dir), "diff"], capture_output=True, text=True, timeout=10)
                obs = (dp.stdout or "(empty diff)")[:2600]
            else:
                obs = f"ERROR: unknown tool {tname!r}. Valid tools: search_code, read_file, edit_file, run_python, run_pytest, get_diff, finish."

            trace.append(
                {
                    "step": step,
                    "tool": tname,
                    "args_preview": json.dumps(targs, ensure_ascii=False)[:180],
                    "obs_preview": obs[:240],
                }
            )
            rem_steps = max_steps - step
            nudge = ""
            if edits_applied == 0 and step >= max_steps // 2:
                nudge = " You have made 0 edits so far — apply your best fix via edit_file soon so you have steps left to test it."
            elif rem_steps <= 2:
                nudge = " Wrap up and call finish once your edit is verified."
            suffix = f"\n[Step {step}/{max_steps} complete; {rem_steps} steps left.{nudge}]"
            messages.append({"role": "user", "content": obs + suffix})

            if no_progress_streak >= 3:
                stop_reason = "no_progress_repeat"
                break

        dp_final = subprocess.run(["git", "-C", str(wt_dir), "diff"], capture_output=True, text=True, timeout=10)
        final_diff = dp_final.stdout or ""
    finally:
        subprocess.run(["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)], capture_output=True, text=True)
        shutil.rmtree(tmp_parent, ignore_errors=True)

    # Evaluate final diff blind against hidden F2P evaluator (safely catch import-guard crashes)
    try:
        res_eval, _ = f2p.evaluate_patch(
            task_id=spec.task_id,
            candidate_patch=final_diff,
            workflow_id=f"interactive_build2_{model_id}",
            input_tokens=in_tokens,
            output_tokens=out_tokens,
        )
        resolved_flag = bool(res_eval.resolved)
        fail_cats = [str(getattr(e, "category", e)) for e in (res_eval.failure_evidence or [])]
    except Exception as exc:
        resolved_flag = False
        fail_cats = [f"eval_crash:{type(exc).__name__}"]

    tbm = {model_id: {"input": in_tokens, "output": out_tokens}}
    usd = estimate_tokens_usd(tbm, model_map=model_map)

    return InteractiveRepairResult(
        task_id=str(spec.task_id),
        repo=str(spec.repo_name),
        model_id=str(model_id),
        resolved=resolved_flag,
        patch_diff=final_diff,
        n_steps=len(trace),
        stop_reason=stop_reason,
        files_read=files_read,
        files_edited=files_edited,
        read_base_test=read_base_test,
        ran_pytest=ran_pytest,
        ran_python=ran_python,
        edits_attempted=edits_attempted,
        edits_applied=edits_applied,
        edit_match_failures=edit_match_failures,
        syntax_reverts=syntax_reverts,
        tool_parse_failures=tool_parse_failures,
        in_tokens=in_tokens,
        out_tokens=out_tokens,
        usd=usd,
        wall_s=round(time.perf_counter() - t0, 2),
        failure_categories=fail_cats,
        trace=trace,
    )
