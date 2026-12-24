"""Official SWE-bench Container-Backed Zero-Oracle Runner (Sanitized DaChuang V1.2 Edition).

Unifies the DaChuang evaluation infrastructure for zero-oracle SWE-bench evaluation:
  - Zero-Oracle Localization: ranks candidate production `.py` files strictly from
    `problem_statement` and pre-fix `/testbed` (ZERO access to `gold_patch` or `test_patch`).
  - Docker Sandbox: runs `run_python` and `run_pytest` (with native Django
    `./tests/runtests.py` and SymPy `./bin/test` translation) directly inside each task's
    official hardened SWE-bench Docker container (`--network=none`, `--memory=2g`, `--cpus=2`).
  - Cross-File AST Context: seeds 2-hop cross-file AST call-chain briefing and on-demand
    `cross_file_call_chain` tool from the retrieved candidate file.
  - Real Provider Billing: records every API call's real `prompt_tokens`,
    `cached_tokens`, and cache-discounted USD into `BillingLedger`.
  - Official Grading: evaluates generated `predictions.jsonl` batches directly through
    `swebench.harness.run_evaluation` using `--namespace docker.1ms.run/swebench`.
"""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.evaluation.cross_file_ast_context import CrossFileASTBuild2Controller
from src.evaluation.dag_llm_evaluator import LLMClient
from src.evaluation.interactive_repair_agent import (
    _FORBIDDEN_PYTHON_RE,
    InteractiveRepairResult,
    RepairSession,
    _preload_anchor_snippet,
    _tool_edit_file,
)
from src.evaluation.repo_search_tools import (
    extract_issue_keywords,
    extract_symbol_hints_from_text,
    is_test_path,
)

DEFAULT_IMAGE_NAMESPACE = "docker.1ms.run/swebench"
GHCR_EPOCH_PREFIX = "ghcr.io/epoch-research/swe-bench.eval.x86_64."
GHCR_BASE_ANCHOR_TAG = "bugfixmas-ghcr-base-anchor:latest"
FALLBACK_IMAGE_NAMESPACES = ("docker.1ms.run/swebench",)
DEFAULT_CONDA_PYTHON = "/opt/miniconda3/envs/testbed/bin/python"

_DOCKER_PULL_LOCK = threading.Lock()

_PY_PATH_RE = re.compile(r"([A-Za-z0-9_./-]+\.py)\b")
_DOTTED_MOD_RE = re.compile(r"\b([a-z][a-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){1,5})\b")
_NON_PROD_DIR_RE = re.compile(
    r"(?:^|/)(?:tests?|testing|docs?|doc|examples?|benchmarks?|scripts?|setup\.py|conftest\.py|migrations)(?:/|$)",
    re.I,
)
_GENERIC_STOP_SYMS = frozenset(
    {
        "python",
        "error",
        "value",
        "result",
        "return",
        "object",
        "class",
        "function",
        "method",
        "module",
        "file",
        "line",
        "self",
        "args",
        "kwargs",
        "none",
        "true",
        "false",
        "list",
        "dict",
        "tuple",
        "type",
        "name",
        "data",
        "test",
        "tests",
        "issue",
        "bug",
        "fix",
        "code",
        "import",
        "from",
        "print",
        "traceback",
        "most",
        "recent",
        "call",
        "last",
        "raise",
        "exception",
    }
)


@dataclass(frozen=True)
class SWEBenchPublicTask:
    """Strictly public SWE-bench Lite task record (NO gold_patch, NO test_patch)."""

    instance_id: str
    repo: str
    base_commit: str
    version: str
    problem_statement: str

    @property
    def repo_name(self) -> str:
        return self.repo.split("/")[-1].strip().lower()


@dataclass
class LocalizationResult:
    """Zero-oracle repository localization result derived solely from issue + pre-fix checkout."""

    primary_relpath: str
    anchor_hint: str
    top_files: List[Tuple[str, float, str]] = field(default_factory=list)
    confidence_margin: float = 0.5
    exact_path_mentioned: bool = False
    n_prod_files: int = 0
    elapsed_sec: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def official_image_name(instance_id: str, namespace: str = DEFAULT_IMAGE_NAMESPACE) -> str:
    """Return official SWE-bench x86_64 instance image URI under `namespace`."""
    safe_id = instance_id.replace("__", "_1776_").lower()
    ns = (namespace or "").strip().rstrip("/")
    prefix = f"{ns}/" if ns and ns.lower() != "none" else ""
    return f"{prefix}sweb.eval.x86_64.{safe_id}:latest"


def image_exists_locally(image_uri: str, docker_bin: str = "docker") -> bool:
    proc = subprocess.run(
        [docker_bin, "image", "inspect", image_uri],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    return proc.returncode == 0


def ghcr_epoch_image_name(instance_id: str) -> str:
    """Return Epoch AI official SWE-bench x86_64 image URI on ghcr.io (uses `__`, not `_1776_`)."""
    return f"{GHCR_EPOCH_PREFIX}{instance_id.lower()}:latest"


def ensure_instance_image(
    instance_id: str,
    *,
    namespace: str = DEFAULT_IMAGE_NAMESPACE,
    fallback_namespaces: Sequence[str] = FALLBACK_IMAGE_NAMESPACES,
    docker_bin: str = "docker",
    pull_timeout_sec: int = 900,
    retries: int = 2,
    prefer_ghcr_first: bool = True,
) -> Tuple[bool, str, float]:
    """Ensure the official SWE-bench instance image is cached locally under `namespace`.

    Pull priority:
      1. Local cache hit under `namespace` (instant).
      2. `ghcr.io/epoch-research/swe-bench.eval.x86_64.<instance_id>:latest` (fast Azure/GitHub CDN,
         immune to domestic Docker Hub mirror throttling), re-tagged to `namespace` and pinning
         a shared base-layer anchor tag (`bugfixmas-ghcr-base-anchor:latest`).
      3. `namespace` (`docker.1ms.run/swebench/...`) fallback for any Lite instance absent on ghcr.io.
    Serializes pulls via `_DOCKER_PULL_LOCK` so sibling same-version tasks reuse conda layers.
    """
    primary_uri = official_image_name(instance_id, namespace=namespace)
    t0 = time.perf_counter()
    if image_exists_locally(primary_uri, docker_bin=docker_bin):
        return True, primary_uri, round(time.perf_counter() - t0, 2)

    ghcr_uri = ghcr_epoch_image_name(instance_id)
    candidates: List[Tuple[str, str, int]] = []
    if prefer_ghcr_first:
        candidates.append(("ghcr_epoch", ghcr_uri, min(pull_timeout_sec, 600)))
    candidates.append((namespace, primary_uri, pull_timeout_sec))
    for fb in fallback_namespaces:
        if fb and fb != namespace:
            candidates.append((fb, official_image_name(instance_id, namespace=fb), pull_timeout_sec))

    last_err = ""
    with _DOCKER_PULL_LOCK:
        if image_exists_locally(primary_uri, docker_bin=docker_bin):
            return True, primary_uri, round(time.perf_counter() - t0, 2)
        for attempt in range(max(1, retries)):
            for src_kind, uri, t_lim in candidates:
                try:
                    # Fast path: if ghcr image already exists locally, tag immediately without pulling
                    if uri != primary_uri and image_exists_locally(uri, docker_bin=docker_bin):
                        proc_rc = 0
                        proc_err = ""
                    else:
                        proc = subprocess.run(
                            [docker_bin, "pull", uri],
                            capture_output=True,
                            text=True,
                            timeout=t_lim,
                            check=False,
                        )
                        proc_rc = proc.returncode
                        proc_err = ((proc.stderr or "") + " " + (proc.stdout or "")).strip()[:300]
                    if proc_rc == 0:
                        if uri != primary_uri:
                            subprocess.run(
                                [docker_bin, "tag", uri, primary_uri],
                                capture_output=True,
                                text=True,
                                timeout=30,
                                check=False,
                            )
                            if src_kind == "ghcr_epoch" and not image_exists_locally(
                                GHCR_BASE_ANCHOR_TAG, docker_bin=docker_bin
                            ):
                                subprocess.run(
                                    [docker_bin, "tag", uri, GHCR_BASE_ANCHOR_TAG],
                                    capture_output=True,
                                    text=True,
                                    timeout=30,
                                    check=False,
                                )
                            subprocess.run(
                                [docker_bin, "rmi", uri],
                                capture_output=True,
                                text=True,
                                timeout=30,
                                check=False,
                            )
                        return True, primary_uri, round(time.perf_counter() - t0, 2)
                    last_err = proc_err
                    # If ghcr returns manifest unknown / unauthorized (instance not hosted there), skip retrying ghcr
                    if src_kind == "ghcr_epoch" and any(
                        tok in proc_err.lower() for tok in ("not found", "manifest unknown", "denied", "unauthorized")
                    ):
                        continue
                except subprocess.TimeoutExpired:
                    last_err = f"pull timeout after {t_lim}s for {uri}"
            if attempt + 1 < retries:
                time.sleep(5.0 * (attempt + 1))

    return False, f"PULL_FAILED({primary_uri}): {last_err}", round(time.perf_counter() - t0, 2)


def remove_instance_images(
    image_uris: Sequence[str],
    *,
    keep_images: Sequence[str] = (),
    docker_bin: str = "docker",
) -> int:
    """Remove finished instance image tags while preserving anchor images that keep base layers warm."""
    keep_set = set(keep_images)
    targets = [u for u in dict.fromkeys(image_uris) if u and u not in keep_set]
    if not targets:
        return 0
    removed = 0
    for uri in targets:
        proc = subprocess.run(
            [docker_bin, "rmi", uri],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if proc.returncode == 0:
            removed += 1
    return removed


def translate_django_test_target(target: str, k_expr: str = "") -> List[str]:
    """Translate pytest-style or path-style Django test target into `./tests/runtests.py` args."""
    tgt = (target or "").strip()
    if tgt.startswith("./"):
        tgt = tgt[2:]
    extra_suffix = ""
    if "::" in tgt:
        file_part, *node_parts = tgt.split("::")
        tgt = file_part
        extra_suffix = "." + ".".join(p.strip() for p in node_parts if p.strip())

    if tgt.startswith("tests/"):
        tgt = tgt[len("tests/") :]
    if tgt.endswith(".py"):
        tgt = tgt[:-3]
    label = tgt.strip("/").replace("/", ".") + extra_suffix
    cmd = ["./tests/runtests.py", "--verbosity", "2", "--settings=test_sqlite", "--parallel", "1"]
    if (k_expr or "").strip():
        cmd.extend(["-k", k_expr.strip()])
    if label:
        cmd.append(label)
    return cmd


def _is_production_py(rel: str) -> bool:
    norm = rel.replace("\\", "/").lstrip("./")
    if not norm.endswith(".py"):
        return False
    if is_test_path(norm) or _NON_PROD_DIR_RE.search(norm):
        return False
    return True


def localize_zero_oracle(
    wt_dir: Path,
    problem_statement: str,
    repo_name: str = "",
    *,
    max_grep_symbols: int = 10,
) -> LocalizationResult:
    """Rank production `.py` files strictly from `problem_statement` and pre-fix `wt_dir`."""
    t0 = time.perf_counter()
    ls_proc = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(wt_dir), "ls-files", "*.py"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if ls_proc.returncode == 0 and ls_proc.stdout.strip():
        all_py = [ln.strip() for ln in ls_proc.stdout.splitlines() if ln.strip()]
    else:
        all_py = [
            p.relative_to(wt_dir).as_posix()
            for p in wt_dir.rglob("*.py")
            if not p.relative_to(wt_dir).as_posix().startswith(".")
        ]
    prod_files = sorted(p for p in all_py if _is_production_py(p))
    if not prod_files:
        prod_files = sorted(p for p in all_py if p.endswith(".py"))
    prod_set = set(prod_files)

    # Index by path suffixes and basename for fast resolution
    by_basename: Dict[str, List[str]] = {}
    for p in prod_files:
        by_basename.setdefault(Path(p).name, []).append(p)

    scores: Dict[str, float] = {}
    reasons: Dict[str, List[str]] = {}
    exact_path_mentioned = False

    def _add(rel: str, pts: float, reason: str) -> None:
        if rel not in prod_set:
            return
        scores[rel] = scores.get(rel, 0.0) + pts
        rlist = reasons.setdefault(rel, [])
        if reason not in rlist and len(rlist) < 4:
            rlist.append(reason)

    text = problem_statement or ""

    # Signal 1: Explicit `.py` path or traceback path mentions
    for m in _PY_PATH_RE.finditer(text):
        raw_p = m.group(1).replace("\\", "/").lstrip("./")
        if raw_p in prod_set:
            _add(raw_p, 35.0, f"exact_path:{raw_p}")
            exact_path_mentioned = True
            continue
        # Match suffix (e.g. /usr/lib/.../django/db/models/query.py -> django/db/models/query.py)
        matched_suffix = False
        parts = [x for x in raw_p.split("/") if x]
        for start in range(1, len(parts)):
            cand = "/".join(parts[start:])
            if cand in prod_set:
                _add(cand, 32.0, f"traceback_path:{cand}")
                exact_path_mentioned = True
                matched_suffix = True
                break
        if not matched_suffix:
            bname = Path(raw_p).name
            cands = by_basename.get(bname, [])
            if len(cands) == 1:
                _add(cands[0], 22.0, f"unique_basename:{bname}")
            elif 1 < len(cands) <= 4:
                for c in cands:
                    _add(c, 8.0 / len(cands), f"basename:{bname}")

    # Signal 2: Dotted module mentions (e.g., `django.db.models.sql.query`, `sympy.utilities.lambdify`)
    pkg_prefixes = ("", "src/", "lib/")
    for m in _DOTTED_MOD_RE.finditer(text):
        mod = m.group(1)
        segs = mod.split(".")
        for end in (len(segs), len(segs) - 1):
            if end < 2:
                continue
            sub = "/".join(segs[:end])
            for pref in pkg_prefixes:
                for cand in (f"{pref}{sub}.py", f"{pref}{sub}/__init__.py"):
                    if cand in prod_set:
                        pts = 20.0 if end == len(segs) else 14.0
                        _add(cand, pts, f"module:{mod}")
                        break

    # Signal 3: Symbol hints & identifier git grep (IDF-weighted) + path token overlap
    raw_syms = list(extract_symbol_hints_from_text(text))
    raw_kws = list(extract_issue_keywords(text))
    # Prioritize CamelCase / multi-word snake_case / rare identifiers
    ordered_syms: List[str] = []
    seen_sym: set[str] = set()
    for sym in raw_syms + raw_kws:
        s = (sym or "").strip()
        if len(s) < 3 or s.lower() in _GENERIC_STOP_SYMS or s.lower() in seen_sym:
            continue
        seen_sym.add(s.lower())
        ordered_syms.append(s)

    def _sym_priority(s: str) -> Tuple[int, int]:
        is_camel = int(any(c.isupper() for c in s[1:]) and any(c.islower() for c in s))
        has_under = int("_" in s)
        return (is_camel * 3 + has_under * 2, min(len(s), 24))

    ordered_syms.sort(key=_sym_priority, reverse=True)
    top_syms = ordered_syms[:max_grep_symbols]

    sym_hits_by_file: Dict[str, List[str]] = {}
    for sym in top_syms:
        gp = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(wt_dir), "grep", "-l", "-F", "-w", sym, "--", "*.py"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if gp.returncode not in (0, 1):
            continue
        matched_prod = [ln.strip() for ln in gp.stdout.splitlines() if ln.strip() in prod_set]
        df = len(matched_prod)
        if df == 0 or df > 120:
            continue
        idf = 12.0 / math.log2(2.0 + df)
        # Check AST definition bonus when df is small
        for rel in matched_prod[:35]:
            _add(rel, idf, f"sym:{sym}")
            sym_hits_by_file.setdefault(rel, []).append(sym)

    # Path token match bonus
    kw_set = {k.lower() for k in ordered_syms[:20] if len(k) >= 4}
    for rel in prod_files:
        stem_tokens = {t.lower() for t in re.split(r"[/_.]+", rel[:-3]) if len(t) >= 4}
        overlap = kw_set & stem_tokens
        if overlap:
            _add(rel, 3.5 * min(3, len(overlap)), f"path_kw:{','.join(sorted(overlap)[:2])}")

    # AST definition boost on top 12 candidates to distinguish defining file vs mere caller
    pre_ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:12]
    top_sym_low = {s.lower(): s for s in top_syms}
    anchor_by_file: Dict[str, str] = {}
    for rel, _ in pre_ranked:
        fp = wt_dir / rel
        if not fp.is_file():
            continue
        try:
            tree = ast.parse(fp.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        matched_defs: List[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                nl = node.name.lower()
                if nl in top_sym_low:
                    matched_defs.append(node.name)
        if matched_defs:
            uniq_defs = list(dict.fromkeys(matched_defs))
            _add(rel, 10.0 + min(8.0, 2.0 * len(uniq_defs)), f"ast_def:{','.join(uniq_defs[:2])}")
            anchor_by_file[rel] = uniq_defs[0]

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    if not ranked:
        fallback = prod_files[0] if prod_files else ""
        return LocalizationResult(
            primary_relpath=fallback,
            anchor_hint=top_syms[0] if top_syms else "",
            top_files=[(fallback, 0.0, "fallback")] if fallback else [],
            confidence_margin=0.0,
            exact_path_mentioned=False,
            n_prod_files=len(prod_files),
            elapsed_sec=round(time.perf_counter() - t0, 3),
        )

    top_files = [(rel, round(sc, 2), "; ".join(reasons.get(rel, []))) for rel, sc in ranked[:5]]
    primary = top_files[0][0]
    s1 = ranked[0][1]
    s2 = ranked[1][1] if len(ranked) >= 2 else 0.0
    margin = round(s1 / (s1 + s2), 4) if (s1 + s2) > 0 else 0.5
    anchor = (
        anchor_by_file.get(primary)
        or (sym_hits_by_file.get(primary, [""])[0])
        or (top_syms[0] if top_syms else "")
    )
    return LocalizationResult(
        primary_relpath=primary,
        anchor_hint=str(anchor or ""),
        top_files=top_files,
        confidence_margin=margin,
        exact_path_mentioned=exact_path_mentioned,
        n_prod_files=len(prod_files),
        elapsed_sec=round(time.perf_counter() - t0, 3),
    )


class DockerTestbedContainer:
    """Hardened short-lived SWE-bench container backing host-side editing & container-side execution."""

    def __init__(
        self,
        *,
        instance_id: str,
        repo_name: str,
        image_uri: str,
        docker_bin: str = "docker",
        memory_limit: str = "2g",
        cpus: str = "2",
        pids_limit: int = 256,
        container_ttl_sec: int = 2400,
    ) -> None:
        self.instance_id = str(instance_id)
        self.repo_name = str(repo_name).lower()
        self.image_uri = str(image_uri)
        self.docker_bin = docker_bin
        self.memory_limit = memory_limit
        self.cpus = cpus
        self.pids_limit = int(pids_limit)
        self.container_ttl_sec = int(container_ttl_sec)

        self.container_name: str = ""
        self.tmp_parent: Optional[Path] = None
        self.wt_dir: Optional[Path] = None
        self.python_exe: str = DEFAULT_CONDA_PYTHON
        self.has_pytest: bool = True
        self.is_django: bool = self.repo_name == "django"
        self._last_synced_diff: Optional[str] = None

    def __enter__(self) -> "DockerTestbedContainer":
        slug = re.sub(r"[^a-zA-Z0-9_.-]", "_", self.instance_id)[:40]
        self.container_name = f"bfm_live_{slug}_{uuid.uuid4().hex[:8]}"
        run_cmd = [
            self.docker_bin,
            "run",
            "-d",
            "--rm",
            "--network=none",
            f"--memory={self.memory_limit}",
            f"--cpus={self.cpus}",
            f"--pids-limit={self.pids_limit}",
            "--name",
            self.container_name,
            self.image_uri,
            "sleep",
            str(self.container_ttl_sec),
        ]
        proc = subprocess.run(run_cmd, capture_output=True, text=True, timeout=45, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Failed to start container {self.container_name} ({self.image_uri}): {proc.stderr.strip()}"
            )

        self.tmp_parent = Path(tempfile.mkdtemp(prefix="bfm_docker_wt_"))
        self.wt_dir = self.tmp_parent / "testbed"
        cp_proc = subprocess.run(
            [self.docker_bin, "cp", f"{self.container_name}:/testbed", str(self.wt_dir)],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        if cp_proc.returncode != 0 or not self.wt_dir.is_dir():
            self.close()
            raise RuntimeError(f"Failed to copy /testbed from {self.container_name}: {cp_proc.stderr.strip()}")

        # Ensure git treats copied directory safely on host
        subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(self.wt_dir), "config", "--local", "core.fileMode", "false"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )

        # Probe container conda python & pytest availability
        probe = subprocess.run(
            [
                self.docker_bin,
                "exec",
                "-w",
                "/testbed",
                self.container_name,
                "bash",
                "-lc",
                (
                    f"if [ -x {DEFAULT_CONDA_PYTHON} ]; then PY={DEFAULT_CONDA_PYTHON}; "
                    "else PY=$(which python3 || which python); fi; "
                    "echo PY=$PY; "
                    "$PY -m pytest --version >/dev/null 2>&1 && echo HAS_PYTEST=1 || echo HAS_PYTEST=0"
                ),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        for ln in (probe.stdout or "").splitlines():
            if ln.startswith("PY=") and ln[3:].strip():
                self.python_exe = ln[3:].strip()
            elif ln.startswith("HAS_PYTEST="):
                self.has_pytest = ln.strip().endswith("1")
        if (self.wt_dir / "tests" / "runtests.py").is_file():
            self.is_django = True
        return self

    def close(self) -> None:
        if self.container_name:
            subprocess.run(
                [self.docker_bin, "rm", "-f", self.container_name],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.container_name = ""
        if self.tmp_parent is not None:
            shutil.rmtree(self.tmp_parent, ignore_errors=True)
            self.tmp_parent = None
            self.wt_dir = None

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def reset_host_worktree(self) -> None:
        """Reset host worktree tracked files to clean base_commit (for running multiple arms sequentially)."""
        if self.wt_dir is None:
            return
        subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(self.wt_dir), "checkout", "--", "."],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        self._last_synced_diff = None

    def sync_host_diff_to_container(self) -> Tuple[bool, str]:
        """Sync host `git diff` into `/testbed` inside container WITHOUT touching untracked compiled `.so` files."""
        assert self.wt_dir is not None and self.container_name
        diff_proc = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", str(self.wt_dir), "diff"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        diff_txt = diff_proc.stdout or ""
        if diff_txt == self._last_synced_diff:
            return True, ""

        # Reset tracked files in container, then apply current host diff if non-empty
        reset_proc = subprocess.run(
            [self.docker_bin, "exec", "-w", "/testbed", self.container_name, "git", "checkout", "--", "."],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if reset_proc.returncode != 0:
            return False, f"container git checkout failed: {reset_proc.stderr.strip()[:200]}"

        if diff_txt.strip():
            ap = subprocess.run(
                [
                    self.docker_bin,
                    "exec",
                    "-i",
                    "-w",
                    "/testbed",
                    self.container_name,
                    "git",
                    "apply",
                    "--whitespace=nowarn",
                    "-",
                ],
                input=diff_txt,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            if ap.returncode != 0:
                return False, f"container git apply failed: {ap.stderr.strip()[:200]}"

        self._last_synced_diff = diff_txt
        return True, ""

    def run_python(self, code: str, timeout_sec: float = 20.0) -> Tuple[str, str, Optional[int]]:
        snippet = (code or "").strip()
        if not snippet:
            msg = "ERROR: empty python code"
            return msg, msg, None
        if _FORBIDDEN_PYTHON_RE.search(snippet):
            msg = (
                "ERROR: run_python forbids subprocess/git/pip/shell invocations. "
                "Import repository modules directly and run pure Python assertions."
            )
            return msg, msg, None
        ok, err = self.sync_host_diff_to_container()
        if not ok:
            msg = f"ERROR: {err}"
            return msg, msg, None
        try:
            proc = subprocess.run(
                [self.docker_bin, "exec", "-w", "/testbed", self.container_name, self.python_exe, "-c", snippet],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
            raw_out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            disp = raw_out
            if len(disp) > 2200:
                disp = disp[:1000] + "\n...[truncated]...\n" + disp[-1000:]
            return f"EXIT_CODE={proc.returncode}\n{disp or '(no output)'}", raw_out, int(proc.returncode)
        except subprocess.TimeoutExpired:
            msg = f"ERROR: run_python timed out after {timeout_sec}s."
            return msg, msg, None

    def run_pytest(self, target: str, k_expr: str = "", timeout_sec: float = 40.0) -> Tuple[str, str, Optional[int]]:
        tgt = (target or "").strip()
        if not tgt:
            msg = "ERROR: specify a test file path (e.g. tests/model_fields/test_uuid.py or sympy/core/tests/test_expr.py)."
            return msg, msg, None
        if ".." in tgt.split("/") or tgt.startswith("/"):
            msg = f"ERROR: invalid test target path: {tgt}"
            return msg, msg, None

        ok, err = self.sync_host_diff_to_container()
        if not ok:
            msg = f"ERROR: {err}"
            return msg, msg, None

        if self.is_django:
            inner_cmd = [self.python_exe, *translate_django_test_target(tgt, k_expr=k_expr)]
        elif self.has_pytest:
            inner_cmd = [self.python_exe, "-m", "pytest", "-q", "--tb=short", "--maxfail=3", tgt]
            if (k_expr or "").strip():
                inner_cmd.extend(["-k", k_expr.strip()])
        elif self.repo_name == "sympy":
            inner_cmd = [self.python_exe, "bin/test", tgt]
            if (k_expr or "").strip():
                inner_cmd.extend(["-k", k_expr.strip()])
        else:
            inner_cmd = [self.python_exe, "-m", "unittest", tgt]

        try:
            proc = subprocess.run(
                [self.docker_bin, "exec", "-w", "/testbed", self.container_name, *inner_cmd],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
            raw_out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            disp = raw_out
            if len(disp) > 2400:
                disp = disp[:900] + "\n...[truncated]...\n" + disp[-1300:]
            return f"PYTEST_EXIT_CODE={proc.returncode}\n{disp or '(no output)'}", raw_out, int(proc.returncode)
        except subprocess.TimeoutExpired:
            msg = f"ERROR: test run timed out after {timeout_sec}s; narrow with k_expr."
            return msg, msg, None


@dataclass
class _DockerTaskSpecShim:
    """Minimal spec adapter for `RepairSession` backed by zero-oracle localization."""

    task_id: str
    repo_name: str
    target_relpath: str
    anchor_hint: str
    problem_statement: str
    base_commit: str
    extra_relpaths: Tuple[str, ...] = ()
    bug_patch: str = ""
    python_executable: Optional[str] = None


class DockerRepairSession(RepairSession):
    """Build 2 Interactive `RepairSession` backed by an active `DockerTestbedContainer`."""

    def __init__(
        self,
        *,
        container: DockerTestbedContainer,
        localization: LocalizationResult,
        task: SWEBenchPublicTask,
        client: LLMClient,
        model_id: str,
        model_map: Mapping[str, str],
        max_steps: int = 16,
        max_wall_s: float = 160.0,
        temperature: float = 0.0,
        max_usd_cap: Optional[float] = 0.025,
        cache_aware_usd_cap: bool = False,
        extra_system_guidance: str = "",
        ast_tool_controller: Optional[Any] = None,
        billing_ledger: Optional[Any] = None,
        billing_phase: str = "online_deploy",
        billing_workflow_id: str = "DaChuang_Docker_Interactive",
        include_regression_guard: bool = True,
    ) -> None:
        spec_shim = _DockerTaskSpecShim(
            task_id=task.instance_id,
            repo_name=task.repo_name,
            target_relpath=localization.primary_relpath,
            anchor_hint=localization.anchor_hint,
            problem_statement=task.problem_statement,
            base_commit=task.base_commit,
        )
        top_cand_lines = "\n".join(
            f"  {idx + 1}. {path} (score={sc:.1f}; {rsn})"
            for idx, (path, sc, rsn) in enumerate(localization.top_files[:5])
        )
        django_note = (
            "\n- Django repo note: `run_pytest` automatically invokes `./tests/runtests.py` inside the container "
            "(pass e.g. `tests/<app>/tests.py` or `tests/<app>/test_<mod>.py`)."
            if container.is_django
            else ""
        )
        if include_regression_guard:
            search_tools_hint = "`search_code`, `find_symbol_refs`, or `cross_file_call_chain`"
            reg_guard_line = (
                "\n- REGRESSION GUARD: After applying your minimal fix and verifying your reproduction script with `run_python`, "
                "ALWAYS run the adjacent existing test module with `run_pytest` to ensure ZERO regressions on existing tests before calling `finish`."
            )
        else:
            search_tools_hint = "`search_code` or `find_symbol_refs`"
            reg_guard_line = ""
        guidance = (
            "Zero-oracle repository execution guidance:\n"
            "- The preloaded candidate file below is an AUTOMATED search suggestion (NOT guaranteed oracle truth). "
            f"If the root cause is in another file, use {search_tools_hint} to locate it.\n"
            f"- Top automated localization candidates:\n{top_cand_lines}"
            + reg_guard_line
            + django_note
        )
        if extra_system_guidance.strip():
            guidance = guidance + "\n" + extra_system_guidance.strip()

        super().__init__(
            spec=spec_shim,
            f2p=None,
            client=client,
            model_id=model_id,
            model_map=model_map,
            max_steps=max_steps,
            max_wall_s=max_wall_s,
            temperature=temperature,
            give_target_hint=bool(localization.primary_relpath),
            max_usd_cap=max_usd_cap,
            cache_aware_usd_cap=cache_aware_usd_cap,
            extra_system_guidance=guidance,
            ast_tool_controller=ast_tool_controller,
            billing_ledger=billing_ledger,
            billing_phase=billing_phase,
            billing_workflow_id=billing_workflow_id,
        )
        self._container = container

    def _create_base_worktree(self) -> None:
        assert self._container.wt_dir is not None
        self.wt_dir = self._container.wt_dir
        self.tmp_parent = None  # lifecycle owned by DockerTestbedContainer
        self.python_exe = self._container.python_exe
        self.worktree_env = dict(os.environ)

    def close(self) -> None:
        if self.ast_tool_controller is not None:
            try:
                self.ast_tool_controller.on_session_close()
            except Exception:
                pass
        # Do NOT delete self.wt_dir — container manager owns it so multiple arms can reuse it cleanly
        self.wt_dir = None

    def _exec_run_python(self, code: str) -> Tuple[str, str, Optional[int]]:
        return self._container.run_python(code, timeout_sec=20.0)

    def _exec_run_pytest(self, target: str, k_expr: str = "") -> Tuple[str, str, Optional[int]]:
        return self._container.run_pytest(target, k_expr=k_expr, timeout_sec=40.0)


def run_docker_vanilla_interactive_ablation(
    *,
    container: DockerTestbedContainer,
    task: SWEBenchPublicTask,
    localization: LocalizationResult,
    client: LLMClient,
    model_id: str = "deepseek-v4.1-flash",
    model_map: Mapping[str, str] | None = None,
    max_steps: int = 18,
    max_wall_s: float = 180.0,
    temperature: float = 0.0,
    max_usd_cap: Optional[float] = 0.030,
    billing_ledger: Optional[Any] = None,
    billing_phase: str = "online_deploy",
    billing_workflow_id: str = "Build2_Vanilla_Ablation",
) -> Tuple[InteractiveRepairResult, Dict[str, Any]]:
    """Causal ablation: identical 18-step Docker interactive agent WITHOUT Cross-File AST or Regression Guard."""
    container.reset_host_worktree()
    mmap = dict(model_map or {model_id: model_id})

    with DockerRepairSession(
        container=container,
        localization=localization,
        task=task,
        client=client,
        model_id=model_id,
        model_map=mmap,
        max_steps=max_steps,
        max_wall_s=max_wall_s,
        temperature=temperature,
        max_usd_cap=max_usd_cap,
        ast_tool_controller=None,
        billing_ledger=billing_ledger,
        billing_phase=billing_phase,
        billing_workflow_id=billing_workflow_id,
        include_regression_guard=False,
    ) as sess:
        sess.initialize_fresh()
        res, _ = sess.run_full(evaluate_hidden=False, check_base_regression=False)
        extra_meta = {
            "ast_telemetry": {"turn0_secondary_files": [], "on_demand_tool_calls": 0},
        }
        return res, extra_meta


def _extract_json_dict(text: str) -> Optional[Dict[str, Any]]:
    raw = (text or "").strip()
    if not raw:
        return None
    m = _JSON_OBJ_RE.search(raw)
    cand = m.group(1) if m else raw
    dec = json.JSONDecoder()
    for idx, ch in enumerate(cand):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(cand[idx:])
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return None


def _extract_edit_list(text: str, default_path: str = "") -> List[Dict[str, str]]:
    obj = _extract_json_dict(text)
    if obj is None:
        return []
    if isinstance(obj.get("edits"), list):
        out: List[Dict[str, str]] = []
        for item in obj["edits"]:
            if isinstance(item, dict) and "old_str" in item and "new_str" in item:
                out.append(
                    {
                        "path": str(item.get("path", "") or default_path).strip(),
                        "old_str": str(item.get("old_str", "") or ""),
                        "new_str": str(item.get("new_str", "") or ""),
                    }
                )
        return out
    if "old_str" in obj and "new_str" in obj:
        return [
            {
                "path": str(obj.get("path", "") or default_path).strip(),
                "old_str": str(obj.get("old_str", "") or ""),
                "new_str": str(obj.get("new_str", "") or ""),
            }
        ]
    return []


def run_docker_b4_standard4stage(
    *,
    container: DockerTestbedContainer,
    task: SWEBenchPublicTask,
    localization: LocalizationResult,
    client: LLMClient,
    model_id: str = "deepseek-v4.1-flash",
    billing_ledger: Optional[Any] = None,
    billing_phase: str = "online_deploy",
    billing_workflow_id: str = "Group_B4_Standard4Stage",
) -> Dict[str, Any]:
    """Strong 4-stage zero-oracle static multi-agent baseline: Localizer -> Planner -> Repair -> Verify+Reviewer."""
    assert container.wt_dir is not None
    container.reset_host_worktree()
    t0 = time.perf_counter()
    total_in = 0
    total_out = 0

    def _call(node_id: str, sys_p: str, usr_p: str, max_tok: int = 1600) -> str:
        nonlocal total_in, total_out
        resp = client.chat(
            [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}],
            model=model_id,
            max_tokens=max_tok,
            temperature=0.0,
        )
        if billing_ledger is not None and hasattr(billing_ledger, "record_response"):
            billing_ledger.record_response(
                phase=billing_phase,
                workflow_id=billing_workflow_id,
                task_id=task.instance_id,
                node_id=node_id,
                requested_model=model_id,
                resp=resp,
            )
        total_in += int(resp.get("input_tokens", 0) or 0)
        total_out += int(resp.get("output_tokens", 0) or 0)
        return str(resp.get("content", "") or "")

    top_files = [p for p, _, _ in localization.top_files[:5]]
    cand_lines = "\n".join(f"- {p} (score={sc:.1f}; {rsn})" for p, sc, rsn in localization.top_files[:5])
    primary_snip = ""
    if localization.primary_relpath:
        primary_snip = _preload_anchor_snippet(
            container.wt_dir,
            localization.primary_relpath,
            localization.anchor_hint,
            task.problem_statement,
        )

    # Stage 1: Localizer — pick up to 2 target files + anchor symbol from zero-oracle candidates
    loc_raw = _call(
        "stage1_localizer",
        (
            "You are Stage 1 (Localizer) of a 4-stage bug-fixing pipeline. "
            "Given the issue and candidate files, select up to 2 most likely production Python files and the key symbol. "
            'Return JSON inside ```json ... ```: {"files": ["path1.py"], "symbol": "func_or_class"}'
        ),
        (
            f"Repo: {task.repo}\nIssue:\n{task.problem_statement[:4000]}\n\n"
            f"Automated candidates:\n{cand_lines}\n\n{primary_snip[:3000]}"
        ),
        max_tok=512,
    )
    loc_obj = _extract_json_dict(loc_raw) or {}
    chosen_files: List[str] = []
    for f in (loc_obj.get("files") or []):
        fs = str(f).strip().lstrip("./")
        if fs and (container.wt_dir / fs).is_file() and not is_test_path(fs) and fs not in chosen_files:
            chosen_files.append(fs)
    if not chosen_files and localization.primary_relpath:
        chosen_files = [localization.primary_relpath]
    # Also include 2nd top candidate if Stage 1 only picked 1 and another high-scoring candidate exists
    if len(chosen_files) < 2 and len(top_files) >= 2 and top_files[1] not in chosen_files:
        chosen_files.append(top_files[1])
    chosen_sym = str(loc_obj.get("symbol") or localization.anchor_hint or "").strip()

    snippets: List[str] = []
    for rel in chosen_files[:2]:
        sn = _preload_anchor_snippet(container.wt_dir, rel, chosen_sym, task.problem_statement)
        if sn:
            snippets.append(sn)
    context_block = "\n\n".join(snippets)

    # Stage 2: Planner — root-cause diagnosis, minimal edit plan, and pure-Python repro script
    plan_raw = _call(
        "stage2_planner",
        (
            "You are Stage 2 (Planner) of a 4-stage bug-fixing pipeline. "
            "Analyze the root cause, write a concise minimal fix plan, and provide a short self-contained pure-Python "
            "verification snippet (no subprocess/git/pip) that raises AssertionError on the bug and exits 0 when fixed. "
            'Return JSON inside ```json ... ```: {"plan": "...", "verify_python": "..."}'
        ),
        f"Repo: {task.repo}\nIssue:\n{task.problem_statement[:4500]}\n\nCode context:\n{context_block[:6500]}",
        max_tok=1024,
    )
    plan_obj = _extract_json_dict(plan_raw) or {}
    plan_txt = str(plan_obj.get("plan") or plan_raw)[:2000]
    verify_py = str(plan_obj.get("verify_python") or "").strip()

    # Stage 3: Repair — emit minimal transactional edit(s)
    repair_raw = _call(
        "stage3_repair",
        (
            "You are Stage 3 (Repair Engineer) of a 4-stage bug-fixing pipeline. "
            "Implement the plan as minimal exact search-replace edit(s) to production Python file(s) ONLY. "
            'Return JSON inside ```json ... ```: {"edits": [{"path": "rel/path.py", "old_str": "verbatim lines", "new_str": "replacement"}]}'
        ),
        (
            f"Repo: {task.repo}\nIssue:\n{task.problem_statement[:3500]}\n\n"
            f"Repair plan:\n{plan_txt}\n\nCode context:\n{context_block[:6500]}"
        ),
        max_tok=2048,
    )
    stage3_edits = _extract_edit_list(repair_raw, default_path=chosen_files[0] if chosen_files else "")
    applied_stage3 = 0
    for ed in stage3_edits[:3]:
        ok, _, _ = _tool_edit_file(container.wt_dir, ed["path"], ed["old_str"], ed["new_str"], allow_test_edits=False)
        if ok:
            applied_stage3 += 1

    dp3 = subprocess.run(
        ["git", "-c", "safe.directory=*", "-C", str(container.wt_dir), "diff"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    stage3_diff = dp3.stdout or ""

    # Stage 4: Container verification + Reviewer/Refiner with non-destructive rollback
    verify_obs = "(no verification script)"
    verify_rc: Optional[int] = None
    if verify_py and stage3_diff.strip():
        verify_obs, _, verify_rc = container.run_python(verify_py, timeout_sec=20.0)

    rev_raw = _call(
        "stage4_reviewer",
        (
            "You are Stage 4 (Code Reviewer & Refiner) of a 4-stage bug-fixing pipeline. "
            "Inspect the current diff and container verification output. "
            'If the diff is correct, return ```json {"accept": true} ```. '
            'Otherwise return ```json {"accept": false, "edits": [{"path": "...", "old_str": "...", "new_str": "..."}]} ``` '
            "with corrected exact edits against the BASE file snippet."
        ),
        (
            f"Repo: {task.repo}\nIssue:\n{task.problem_statement[:3000]}\n\n"
            f"Current diff:\n{stage3_diff[:2500] or '(empty diff)'}\n\n"
            f"Container verification (exit={verify_rc}):\n{verify_obs[:1500]}\n\n"
            f"Base code context:\n{context_block[:4500]}"
        ),
        max_tok=2048,
    )
    rev_obj = _extract_json_dict(rev_raw) or {}
    final_diff = stage3_diff
    status = "stage3_accepted" if stage3_diff.strip() else "empty_stage3"

    if not rev_obj.get("accept", True):
        rev_edits = _extract_edit_list(rev_raw, default_path=chosen_files[0] if chosen_files else "")
        if rev_edits:
            container.reset_host_worktree()
            applied_rev = 0
            for ed in rev_edits[:3]:
                ok, _, _ = _tool_edit_file(
                    container.wt_dir, ed["path"], ed["old_str"], ed["new_str"], allow_test_edits=False
                )
                if ok:
                    applied_rev += 1
            if applied_rev > 0:
                dp4 = subprocess.run(
                    ["git", "-c", "safe.directory=*", "-C", str(container.wt_dir), "diff"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                cand_diff = dp4.stdout or ""
                if cand_diff.strip():
                    # Non-destructive guard: if Stage 3 already passed verification and Stage 4 fails, keep Stage 3
                    keep_rev = True
                    if verify_py and verify_rc == 0:
                        _, _, rev_rc = container.run_python(verify_py, timeout_sec=20.0)
                        if rev_rc != 0:
                            keep_rev = False
                    if keep_rev:
                        final_diff = cand_diff
                        status = "stage4_revised"
                    else:
                        status = "stage4_reverted_nd_guard"

    container.reset_host_worktree()
    return {
        "instance_id": task.instance_id,
        "repo": task.repo,
        "arm": billing_workflow_id,
        "patch_diff": final_diff,
        "patch_nonempty": bool(final_diff.strip()),
        "edit_status": status,
        "in_tokens": total_in,
        "out_tokens": total_out,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
        "n_steps": 4,
    }


_JSON_OBJ_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def _extract_single_agent_edit_json(text: str) -> Optional[Dict[str, str]]:
    raw = (text or "").strip()
    if not raw:
        return None
    m = _JSON_OBJ_RE.search(raw)
    cand = m.group(1) if m else raw
    dec = json.JSONDecoder()
    for idx, ch in enumerate(cand):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(cand[idx:])
                if isinstance(obj, dict) and "old_str" in obj and "new_str" in obj:
                    return {
                        "path": str(obj.get("path", "") or "").strip(),
                        "old_str": str(obj.get("old_str", "") or ""),
                        "new_str": str(obj.get("new_str", "") or ""),
                    }
            except json.JSONDecodeError:
                continue
    return None


def run_docker_single_agent_baseline(
    *,
    container: DockerTestbedContainer,
    task: SWEBenchPublicTask,
    localization: LocalizationResult,
    client: LLMClient,
    model_id: str = "deepseek-v4.1-flash",
    billing_ledger: Optional[Any] = None,
    billing_phase: str = "online_deploy",
    billing_workflow_id: str = "Group_A_SingleAgent",
) -> Dict[str, Any]:
    """Run zero-oracle single-turn `Group_A_SingleAgent` baseline on the same host checkout."""
    assert container.wt_dir is not None
    container.reset_host_worktree()
    t0 = time.perf_counter()

    preloaded = ""
    if localization.primary_relpath:
        preloaded = _preload_anchor_snippet(
            container.wt_dir,
            localization.primary_relpath,
            localization.anchor_hint,
            task.problem_statement,
        )
    cand_lines = "\n".join(f"- {p}" for p, _, _ in localization.top_files[:3])
    sys_msg = (
        "You are a Python bug-fixing engineer. Given an issue description and a candidate source file snippet, "
        "produce a single minimal production code fix as ONE JSON object wrapped in ```json ... ``` with exact keys:\n"
        '{"path": "relative/path.py", "old_str": "exact verbatim lines from the file", "new_str": "replacement lines"}\n'
        "Do NOT edit test files. Copy indentation and lines verbatim for `old_str`."
    )
    usr_msg = (
        f"Repo: {task.repo}\n"
        f"Problem statement:\n{task.problem_statement[:5000]}\n\n"
        f"Top localized candidate files:\n{cand_lines}\n\n"
        f"{preloaded}\n\n"
        "Return ONLY the ```json {\"path\": ..., \"old_str\": ..., \"new_str\": ...} ``` edit."
    )
    resp = client.chat(
        [{"role": "system", "content": sys_msg}, {"role": "user", "content": usr_msg}],
        model=model_id,
        max_tokens=2048,
        temperature=0.0,
    )
    if billing_ledger is not None and hasattr(billing_ledger, "record_response"):
        billing_ledger.record_response(
            phase=billing_phase,
            workflow_id=billing_workflow_id,
            task_id=task.instance_id,
            node_id="single_shot_repair",
            requested_model=model_id,
            resp=resp,
        )

    in_tok = int(resp.get("input_tokens", 0) or 0)
    out_tok = int(resp.get("output_tokens", 0) or 0)
    content = str(resp.get("content", "") or "")

    patch_diff = ""
    edit_status = "parse_failed"
    parsed = _extract_single_agent_edit_json(content)
    if parsed is not None:
        target_path = parsed["path"] or localization.primary_relpath
        ok, tag, _ = _tool_edit_file(
            container.wt_dir,
            target_path,
            parsed["old_str"],
            parsed["new_str"],
            allow_test_edits=False,
        )
        edit_status = tag
        if ok:
            dp = subprocess.run(
                ["git", "-c", "safe.directory=*", "-C", str(container.wt_dir), "diff"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            patch_diff = dp.stdout or ""

    container.reset_host_worktree()
    return {
        "instance_id": task.instance_id,
        "repo": task.repo,
        "arm": billing_workflow_id,
        "patch_diff": patch_diff,
        "patch_nonempty": bool(patch_diff.strip()),
        "edit_status": edit_status,
        "in_tokens": in_tok,
        "out_tokens": out_tok,
        "elapsed_sec": round(time.perf_counter() - t0, 2),
    }


def run_official_swebench_batch_eval(
    *,
    predictions: Sequence[Mapping[str, Any]],
    model_name: str,
    run_id: str,
    eval_workdir: Path,
    dataset_path_or_name: str,
    swebench_python: str = "<HOME>/miniconda3/envs/swe_bench_b/bin/python",
    namespace: str = DEFAULT_IMAGE_NAMESPACE,
    max_workers: int = 2,
    timeout_per_instance: int = 300,
) -> Dict[str, Any]:
    """Run official `swebench.harness.run_evaluation` on a batch of predictions and parse per-instance status."""
    eval_workdir.mkdir(parents=True, exist_ok=True)
    pred_path = eval_workdir / f"preds_{run_id}.jsonl"
    nonempty_preds: List[Dict[str, str]] = []
    empty_ids: List[str] = []
    all_ids: List[str] = []

    for row in predictions:
        iid = str(row["instance_id"])
        patch = str(row.get("model_patch", "") or "")
        all_ids.append(iid)
        if patch.strip():
            nonempty_preds.append(
                {
                    "instance_id": iid,
                    "model_name_or_path": model_name,
                    "model_patch": patch,
                }
            )
        else:
            empty_ids.append(iid)

    per_instance: Dict[str, Dict[str, Any]] = {}
    for iid in empty_ids:
        per_instance[iid] = {
            "instance_id": iid,
            "resolved": False,
            "empty_patch": True,
            "patch_applied": False,
            "f2p_passed": 0,
            "f2p_failed": 0,
            "p2p_passed": 0,
            "p2p_failed": 0,
            "error": False,
        }

    if not nonempty_preds:
        return {
            "run_id": run_id,
            "model_name": model_name,
            "submitted": len(all_ids),
            "resolved_ids": [],
            "unresolved_ids": list(all_ids),
            "empty_patch_ids": empty_ids,
            "error_ids": [],
            "per_instance": per_instance,
            "returncode": 0,
        }

    with pred_path.open("w", encoding="utf-8") as fh:
        for item in nonempty_preds:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    cmd = [
        swebench_python,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        str(dataset_path_or_name),
        "--predictions_path",
        str(pred_path.resolve()),
        "--namespace",
        str(namespace),
        "--max_workers",
        str(max(1, int(max_workers))),
        "--timeout",
        str(int(timeout_per_instance)),
        "--cache_level",
        "instance",
        "--clean",
        "False",
        "--run_id",
        str(run_id),
    ]
    batch_timeout = max(300, len(nonempty_preds) * (timeout_per_instance + 60))
    proc = subprocess.run(
        cmd,
        cwd=str(eval_workdir),
        capture_output=True,
        text=True,
        timeout=batch_timeout,
        check=False,
    )

    safe_model = model_name.replace("/", "__")
    summary_json = eval_workdir / f"{safe_model}.{run_id}.json"
    summary_data: Dict[str, Any] = {}
    if summary_json.exists():
        summary_data = json.loads(summary_json.read_text(encoding="utf-8"))

    resolved_set = set(summary_data.get("resolved_ids", []))
    error_set = set(summary_data.get("error_ids", []))

    for item in nonempty_preds:
        iid = item["instance_id"]
        inst_rep_path = eval_workdir / "logs" / "run_evaluation" / run_id / safe_model / iid / "report.json"
        rec: Dict[str, Any] = {
            "instance_id": iid,
            "resolved": iid in resolved_set,
            "empty_patch": False,
            "patch_applied": False,
            "f2p_passed": 0,
            "f2p_failed": 0,
            "p2p_passed": 0,
            "p2p_failed": 0,
            "error": iid in error_set,
        }
        if inst_rep_path.exists():
            try:
                ir = json.loads(inst_rep_path.read_text(encoding="utf-8")).get(iid, {})
                rec["resolved"] = bool(ir.get("resolved", rec["resolved"]))
                rec["patch_applied"] = bool(ir.get("patch_successfully_applied", False))
                ts = ir.get("tests_status", {}) or {}
                f2p = ts.get("FAIL_TO_PASS", {}) or {}
                p2p = ts.get("PASS_TO_PASS", {}) or {}
                rec["f2p_passed"] = len(f2p.get("success", []) or [])
                rec["f2p_failed"] = len(f2p.get("failure", []) or [])
                rec["p2p_passed"] = len(p2p.get("success", []) or [])
                rec["p2p_failed"] = len(p2p.get("failure", []) or [])
            except Exception:
                pass
        per_instance[iid] = rec

    resolved_ids = sorted(iid for iid, r in per_instance.items() if r["resolved"])
    unresolved_ids = sorted(iid for iid, r in per_instance.items() if not r["resolved"])
    return {
        "run_id": run_id,
        "model_name": model_name,
        "submitted": len(all_ids),
        "resolved_ids": resolved_ids,
        "unresolved_ids": unresolved_ids,
        "empty_patch_ids": empty_ids,
        "error_ids": sorted(error_set),
        "per_instance": per_instance,
        "returncode": int(proc.returncode),
        "stdout_tail": (proc.stdout or "")[-1200:],
        "stderr_tail": (proc.stderr or "")[-800:],
    }
