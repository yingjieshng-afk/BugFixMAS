"""Independent itemized test acceptance evaluator using pytest --junitxml.

Itemized evaluation protocol:
  - Strictly zero edits to `src/interfaces/schema.py`.
  - Runs hidden `test_patch` inside an isolated git worktree with `pytest --junitxml`.
  - Performs 2x deterministic base-state verification (F_base + P2P_base) and caches it.
  - Computes exact set-difference metrics between any `patch_before` and `patch_after`:
      EffectiveEdit(before -> after) in {0, 1}
      ProgressDelta(before -> after) in [-1.0, +1.0]
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Mapping, Sequence
import xml.etree.ElementTree as ET


_REPO_LOCKS_GUARD = threading.Lock()
_REPO_WORKTREE_LOCKS: dict[str, threading.Lock] = {}


def get_repo_worktree_lock(repo_dir: Path | str) -> threading.Lock:
    """Return a process-wide threading lock for git worktree add/remove on `repo_dir`."""
    key = str(Path(repo_dir).resolve())
    with _REPO_LOCKS_GUARD:
        lk = _REPO_WORKTREE_LOCKS.get(key)
        if lk is None:
            lk = threading.Lock()
            _REPO_WORKTREE_LOCKS[key] = lk
        return lk


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def strip_pytest_k_args(pytest_args: Sequence[str]) -> list[str]:
    """Remove `-k <expr>` / `--k=<expr>` from pytest_args to run full touched test file(s)."""
    out: list[str] = []
    i = 0
    args = list(pytest_args)
    while i < len(args):
        tok = str(args[i])
        if tok == "-k":
            i += 2
            continue
        if tok.startswith("-k=") or tok.startswith("--k="):
            i += 1
            continue
        out.append(tok)
        i += 1
    return out


def parse_junit_xml(xml_path: Path) -> tuple[set[str], set[str], set[str], bool]:
    """Parse pytest JUnit XML into `(failed_ids, passed_ids, skipped_ids, collect_error)`."""
    if not xml_path.is_file():
        return set(), set(), set(), True
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception:
        return set(), set(), set(), True

    failed: set[str] = set()
    passed: set[str] = set()
    skipped: set[str] = set()
    collect_error = False
    total_cases = 0

    for tc in root.iter("testcase"):
        total_cases += 1
        cname = (tc.attrib.get("classname") or "").strip()
        tname = (tc.attrib.get("name") or "").strip()
        cid = f"{cname}::{tname}" if cname else tname

        fail_el = tc.find("failure")
        err_el = tc.find("error")
        skip_el = tc.find("skipped")

        if err_el is not None:
            err_msg = (err_el.attrib.get("message") or "").lower()
            err_txt = (err_el.text or "").lower()
            if (
                tname == "collect"
                or tname == ""
                or "collection failure" in err_msg
                or "syntaxerror" in err_msg
                or "importerror" in err_msg
                or "error collecting" in err_txt
            ):
                collect_error = True
            failed.add(cid)
            passed.discard(cid)
        elif fail_el is not None:
            failed.add(cid)
            passed.discard(cid)
        elif skip_el is not None:
            if cid not in failed:
                skipped.add(cid)
        else:
            if cid not in failed:
                passed.add(cid)

    if total_cases == 0:
        collect_error = True

    return failed, passed, skipped, collect_error


@dataclass
class TaskBaseProfile:
    """2x deterministic baseline test profile for a task on `base_commit + bug_patch + test_patch`."""

    task_id: str
    repo_name: str
    base_commit: str
    f_base: list[str] = field(default_factory=list)
    k_passed_base: list[str] = field(default_factory=list)
    p2p_base: list[str] = field(default_factory=list)
    p2p_mode: str = "in_k"  # "in_k" or "file_all"
    deterministic: bool = False
    flaky_count: int = 0
    collect_error: bool = False
    verified_runs: int = 2

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TaskBaseProfile":
        return cls(
            task_id=str(data["task_id"]),
            repo_name=str(data["repo_name"]),
            base_commit=str(data.get("base_commit", "HEAD")),
            f_base=list(data.get("f_base", [])),
            k_passed_base=list(data.get("k_passed_base", [])),
            p2p_base=list(data.get("p2p_base", [])),
            p2p_mode=str(data.get("p2p_mode", "in_k")),
            deterministic=bool(data.get("deterministic", False)),
            flaky_count=int(data.get("flaky_count", 0)),
            collect_error=bool(data.get("collect_error", False)),
            verified_runs=int(data.get("verified_runs", 2)),
        )


@dataclass
class PatchItemizedResult:
    """Independent itemized acceptance result for one candidate patch on one task."""

    task_id: str
    patch_sha256: str
    applied: bool
    compile_ok: bool
    collect_err: bool
    timed_out: bool
    f_after: list[str]
    p_broken_after: list[str]
    n_f_base: int
    n_f_after: int
    n_p2p_base: int
    n_p_broken_after: int
    resolved_full: bool
    progress_from_base: float
    effective_from_base: bool
    wall_s: float = 0.0
    error_msg: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PatchItemizedResult":
        return cls(
            task_id=str(data["task_id"]),
            patch_sha256=str(data["patch_sha256"]),
            applied=bool(data["applied"]),
            compile_ok=bool(data["compile_ok"]),
            collect_err=bool(data["collect_err"]),
            timed_out=bool(data.get("timed_out", False)),
            f_after=list(data.get("f_after", [])),
            p_broken_after=list(data.get("p_broken_after", [])),
            n_f_base=int(data.get("n_f_base", 0)),
            n_f_after=int(data.get("n_f_after", 0)),
            n_p2p_base=int(data.get("n_p2p_base", 0)),
            n_p_broken_after=int(data.get("n_p_broken_after", 0)),
            resolved_full=bool(data.get("resolved_full", False)),
            progress_from_base=float(data.get("progress_from_base", 0.0)),
            effective_from_base=bool(data.get("effective_from_base", False)),
            wall_s=float(data.get("wall_s", 0.0)),
            error_msg=str(data.get("error_msg", "")),
        )


def compute_transition_metrics(
    before: PatchItemizedResult,
    after: PatchItemizedResult,
    n_f_base: int,
) -> dict[str, Any]:
    """Compute exact `EffectiveEdit` and `ProgressDelta` from `patch_before` -> `patch_after`.

    Metric definitions:
      E(a) = I[applied & compile_ok & ~collect_err
               & (|F_after| < |F_before|)
               & (F_after \\ F_before == empty)
               & (P_broken_after <= P_broken_before)]
      P(a) = (|F_before| - |F_after| - |F_after \\ F_before| - |P_broken_after \\ P_broken_before|)
             / |F_base|, clipped to [-1.0, +1.0]
    """
    denom = float(max(1, int(n_f_base)))
    before_valid = bool(before.applied and before.compile_ok and not before.collect_err)
    after_valid = bool(after.applied and after.compile_ok and not after.collect_err)

    f_before = set(before.f_after)
    f_after = set(after.f_after)
    pb_before = set(before.p_broken_after)
    pb_after = set(after.p_broken_after)

    if not after_valid:
        return {
            "effective_edit": False,
            "progress_delta": -1.0 if before_valid else 0.0,
            "n_f_before": len(f_before),
            "n_f_after": len(f_after),
            "n_new_f": len(f_after - f_before),
            "n_pb_before": len(pb_before),
            "n_pb_after": len(pb_after),
            "n_new_pb": len(pb_after - pb_before),
            "resolved_after": False,
            "after_valid": False,
        }

    new_f = f_after - f_before
    new_pb = pb_after - pb_before
    if not before_valid:
        # Transitioning from an invalid patch to a valid patch with fewer/zero errors
        effective = (len(f_after) < int(n_f_base)) and (len(pb_after) == 0)
        raw_prog = (int(n_f_base) - len(f_after) - len(pb_after)) / denom
    else:
        effective = (
            (len(f_after) < len(f_before))
            and (len(new_f) == 0)
            and pb_after.issubset(pb_before)
        )
        raw_prog = (len(f_before) - len(f_after) - len(new_f) - len(new_pb)) / denom

    prog = max(-1.0, min(1.0, round(raw_prog, 6)))
    return {
        "effective_edit": bool(effective),
        "progress_delta": float(prog),
        "n_f_before": len(f_before),
        "n_f_after": len(f_after),
        "n_new_f": len(new_f),
        "n_pb_before": len(pb_before),
        "n_pb_after": len(pb_after),
        "n_new_pb": len(new_pb),
        "resolved_after": bool(after.resolved_full),
        "after_valid": True,
    }


def _run_pytest_junit(
    wt_dir: Path,
    py_exec: str,
    pytest_args: Sequence[str],
    env: Mapping[str, str],
    xml_path: Path,
    timeout_sec: float = 60.0,
) -> tuple[int, set[str], set[str], set[str], bool, bool, str]:
    """Run pytest with --junitxml and return `(rc, failed, passed, skipped, collect_err, timed_out, tail)`."""
    if xml_path.exists():
        xml_path.unlink()
    cmd = [py_exec, "-m", "pytest", "-q", *list(pytest_args), f"--junitxml={xml_path}"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(wt_dir),
            env=dict(env),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        out_tail = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-600:]
        failed, passed, skipped, xml_collect_err = parse_junit_xml(xml_path)
        collect_err = bool(xml_collect_err or proc.returncode in (2, 3, 4, 5))
        return proc.returncode, failed, passed, skipped, collect_err, False, out_tail
    except subprocess.TimeoutExpired as exc:
        return 124, set(), set(), set(), True, True, f"pytest timeout after {timeout_sec}s: {exc}"


def _prepare_worktree(
    *,
    repo_dir: Path,
    wt_dir: Path,
    spec: Any,
    f2p: Any,
) -> tuple[str, dict[str, str]]:
    """Create detached worktree at base_commit, apply bug_patch & test_patch, resolve python & env."""
    base_ref = getattr(spec, "base_commit", None) or "HEAD"
    wt_lock = get_repo_worktree_lock(repo_dir)
    with wt_lock:
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "add", "--detach", str(wt_dir), base_ref],
            check=True,
            capture_output=True,
            text=True,
        )
    if (getattr(spec, "bug_patch", "") or "").strip():
        bp = subprocess.run(
            ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
            input=spec.bug_patch,
            capture_output=True,
            text=True,
        )
        if bp.returncode != 0:
            raise RuntimeError(f"bug_patch apply failed for {spec.task_id}: {bp.stderr.strip()}")
    if (getattr(spec, "test_patch", "") or "").strip():
        tp = subprocess.run(
            ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
            input=spec.test_patch,
            capture_output=True,
            text=True,
        )
        if tp.returncode != 0:
            raise RuntimeError(f"test_patch apply failed for {spec.task_id}: {tp.stderr.strip()}")

    env = f2p._worktree_env(wt_dir) if hasattr(f2p, "_worktree_env") else dict(os.environ)
    if not hasattr(f2p, "_worktree_env"):
        src_dir = wt_dir / "src"
        env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
    if hasattr(f2p, "_resolve_python_executable"):
        py_exec = f2p._resolve_python_executable(
            wt_dir, str(spec.repo_name), getattr(spec, "python_executable", None)
        )
    else:
        py_exec = str(getattr(spec, "python_executable", "") or sys.executable)
    return py_exec, env


def _cleanup_worktree(repo_dir: Path, wt_dir: Path, tmp_root: Path) -> None:
    wt_lock = get_repo_worktree_lock(repo_dir)
    with wt_lock:
        subprocess.run(
            ["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(wt_dir)],
            capture_output=True,
            text=True,
        )
    shutil.rmtree(tmp_root, ignore_errors=True)


class ItemizedAcceptanceEvaluator:
    """Thread-safe itemized `--junitxml` acceptance evaluator with base & patch caches."""

    def __init__(
        self,
        *,
        f2p: Any,
        base_cache_path: Path | str | None = None,
        patch_cache_path: Path | str | None = None,
        k_timeout_sec: float = 45.0,
        file_timeout_sec: float = 90.0,
    ) -> None:
        self.f2p = f2p
        self.repos_dir = Path(getattr(f2p, "repos_dir", "dataset/repos")).resolve()
        self.k_timeout_sec = float(k_timeout_sec)
        self.file_timeout_sec = float(file_timeout_sec)
        self.base_cache_path = Path(base_cache_path) if base_cache_path else None
        self.patch_cache_path = Path(patch_cache_path) if patch_cache_path else None
        self._lock = threading.Lock()
        self._base_profiles: dict[str, TaskBaseProfile] = {}
        self._patch_results: dict[tuple[str, str], PatchItemizedResult] = {}
        self._load_caches()

    def _load_caches(self) -> None:
        if self.base_cache_path and self.base_cache_path.is_file():
            try:
                raw = json.loads(self.base_cache_path.read_text(encoding="utf-8"))
                for tid, rec in (raw or {}).items():
                    self._base_profiles[str(tid)] = TaskBaseProfile.from_dict(rec)
            except Exception:
                pass
        if self.patch_cache_path and self.patch_cache_path.is_file():
            try:
                for ln in self.patch_cache_path.read_text(encoding="utf-8").splitlines():
                    if not ln.strip():
                        continue
                    rec = PatchItemizedResult.from_dict(json.loads(ln))
                    self._patch_results[(rec.task_id, rec.patch_sha256)] = rec
            except Exception:
                pass

    def _save_base_cache(self) -> None:
        if not self.base_cache_path:
            return
        self.base_cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {tid: prof.to_dict() for tid, prof in sorted(self._base_profiles.items())}
        tmp = self.base_cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.base_cache_path)

    def _append_patch_cache(self, res: PatchItemizedResult) -> None:
        if not self.patch_cache_path:
            return
        self.patch_cache_path.parent.mkdir(parents=True, exist_ok=True)
        with self.patch_cache_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(res.to_dict(), ensure_ascii=False, sort_keys=True) + "\n")

    def get_base_profile(self, spec: Any, force_recompute: bool = False) -> TaskBaseProfile:
        """Obtain 2x deterministic base profile (`F_base`, `P2P_base`) for `spec`."""
        tid = str(spec.task_id)
        if not force_recompute:
            with self._lock:
                cached = self._base_profiles.get(tid)
                if cached is not None:
                    return cached

        repo_dir = self.repos_dir / str(spec.repo_name)
        tmp_root = Path(tempfile.mkdtemp(prefix="itemized_base_"))
        wt_dir = tmp_root / "wt"
        try:
            py_exec, env = _prepare_worktree(repo_dir=repo_dir, wt_dir=wt_dir, spec=spec, f2p=self.f2p)
            _, f1, p1, _, ce1, _, _ = _run_pytest_junit(
                wt_dir, py_exec, spec.pytest_args, env, tmp_root / "k1.xml", timeout_sec=self.k_timeout_sec
            )
            _, f2, p2, _, ce2, _, _ = _run_pytest_junit(
                wt_dir, py_exec, spec.pytest_args, env, tmp_root / "k2.xml", timeout_sec=self.k_timeout_sec
            )
            flaky_k = (f1 ^ f2) | (p1 ^ p2)
            collect_err = bool(ce1 or ce2)
            stable_f = sorted(f1 & f2)
            stable_kp = sorted(p1 & p2)

            p2p_mode = "in_k"
            stable_p2p = list(stable_kp)
            flaky_file: set[str] = set()

            if not stable_kp and not collect_err:
                file_args = strip_pytest_k_args(spec.pytest_args)
                if file_args != list(spec.pytest_args):
                    _, ff1, fp1, _, fce1, _, _ = _run_pytest_junit(
                        wt_dir, py_exec, file_args, env, tmp_root / "f1.xml", timeout_sec=self.file_timeout_sec
                    )
                    _, ff2, fp2, _, fce2, _, _ = _run_pytest_junit(
                        wt_dir, py_exec, file_args, env, tmp_root / "f2.xml", timeout_sec=self.file_timeout_sec
                    )
                    if not fce1 and not fce2:
                        p2p_mode = "file_all"
                        # Exclude any test already in F_base from P2P_base
                        f_base_set = set(stable_f)
                        p2p_1 = fp1 - f_base_set
                        p2p_2 = fp2 - f_base_set
                        flaky_file = p2p_1 ^ p2p_2
                        stable_p2p = sorted(p2p_1 & p2p_2)

            flaky_cnt = len(flaky_k) + len(flaky_file)
            prof = TaskBaseProfile(
                task_id=tid,
                repo_name=str(spec.repo_name),
                base_commit=str(getattr(spec, "base_commit", "HEAD") or "HEAD"),
                f_base=stable_f,
                k_passed_base=stable_kp,
                p2p_base=stable_p2p,
                p2p_mode=p2p_mode,
                deterministic=(flaky_cnt == 0 and not collect_err and len(stable_f) >= 1),
                flaky_count=flaky_cnt,
                collect_error=collect_err,
                verified_runs=2,
            )
        finally:
            _cleanup_worktree(repo_dir, wt_dir, tmp_root)

        with self._lock:
            self._base_profiles[tid] = prof
            self._save_base_cache()
        return prof

    def base_as_patch_result(self, profile: TaskBaseProfile) -> PatchItemizedResult:
        """Represent the unpatched base state (empty patch) as a `PatchItemizedResult`."""
        return PatchItemizedResult(
            task_id=profile.task_id,
            patch_sha256=_sha256_text(""),
            applied=True,
            compile_ok=True,
            collect_err=profile.collect_error,
            timed_out=False,
            f_after=list(profile.f_base),
            p_broken_after=[],
            n_f_base=len(profile.f_base),
            n_f_after=len(profile.f_base),
            n_p2p_base=len(profile.p2p_base),
            n_p_broken_after=0,
            resolved_full=(len(profile.f_base) == 0 and not profile.collect_error),
            progress_from_base=0.0,
            effective_from_base=False,
            wall_s=0.0,
            error_msg="",
        )

    def evaluate_patch_itemized(
        self,
        spec: Any,
        candidate_patch: str,
        *,
        base_profile: TaskBaseProfile | None = None,
    ) -> PatchItemizedResult:
        """Evaluate `candidate_patch` independently via `--junitxml` against `spec`'s hidden tests."""
        prof = base_profile or self.get_base_profile(spec)
        patch_text = candidate_patch or ""
        if not patch_text.strip():
            return self.base_as_patch_result(prof)

        psha = _sha256_text(patch_text)
        tid = str(spec.task_id)
        with self._lock:
            cached = self._patch_results.get((tid, psha))
            if cached is not None:
                return cached

        t0 = time.perf_counter()
        repo_dir = self.repos_dir / str(spec.repo_name)
        tmp_root = Path(tempfile.mkdtemp(prefix="itemized_eval_"))
        wt_dir = tmp_root / "wt"
        p2p_set = set(prof.p2p_base)
        f_base_set = set(prof.f_base)

        try:
            py_exec, env = _prepare_worktree(repo_dir=repo_dir, wt_dir=wt_dir, spec=spec, f2p=self.f2p)
            ap = subprocess.run(
                ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", "-"],
                input=patch_text,
                capture_output=True,
                text=True,
            )
            if ap.returncode != 0:
                res = PatchItemizedResult(
                    task_id=tid,
                    patch_sha256=psha,
                    applied=False,
                    compile_ok=False,
                    collect_err=False,
                    timed_out=False,
                    f_after=list(prof.f_base),
                    p_broken_after=[],
                    n_f_base=len(prof.f_base),
                    n_f_after=len(prof.f_base),
                    n_p2p_base=len(prof.p2p_base),
                    n_p_broken_after=0,
                    resolved_full=False,
                    progress_from_base=-1.0,
                    effective_from_base=False,
                    wall_s=round(time.perf_counter() - t0, 3),
                    error_msg=f"patch_apply_failed: {ap.stderr.strip()[-300:]}",
                )
            else:
                # Compile all modified .py files plus declared target files
                mod_proc = subprocess.run(
                    ["git", "-C", str(wt_dir), "diff", "--name-only"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                mod_py = [
                    ln.strip()
                    for ln in (mod_proc.stdout or "").splitlines()
                    if ln.strip().endswith(".py") and (wt_dir / ln.strip()).is_file()
                ]
                compile_targets = list(
                    dict.fromkeys(
                        [
                            p
                            for p in [spec.target_relpath, *(getattr(spec, "extra_relpaths", ()) or ()), *mod_py]
                            if p and str(p).endswith(".py") and (wt_dir / str(p)).is_file()
                        ]
                    )
                )
                comp_ok = True
                comp_err = ""
                if compile_targets:
                    cp = subprocess.run(
                        [py_exec, "-m", "py_compile", *compile_targets],
                        cwd=str(wt_dir),
                        capture_output=True,
                        text=True,
                        timeout=20,
                    )
                    if cp.returncode != 0:
                        comp_ok = False
                        comp_err = cp.stderr.strip()[-300:]

                if not comp_ok:
                    res = PatchItemizedResult(
                        task_id=tid,
                        patch_sha256=psha,
                        applied=True,
                        compile_ok=False,
                        collect_err=False,
                        timed_out=False,
                        f_after=list(prof.f_base),
                        p_broken_after=[],
                        n_f_base=len(prof.f_base),
                        n_f_after=len(prof.f_base),
                        n_p2p_base=len(prof.p2p_base),
                        n_p_broken_after=0,
                        resolved_full=False,
                        progress_from_base=-1.0,
                        effective_from_base=False,
                        wall_s=round(time.perf_counter() - t0, 3),
                        error_msg=f"compile_failed: {comp_err}",
                    )
                else:
                    # Run `-k` test scope first (fast and exact for F_after)
                    _, f_k, p_k, _, ce_k, to_k, tail_k = _run_pytest_junit(
                        wt_dir, py_exec, spec.pytest_args, env, tmp_root / "eval_k.xml", timeout_sec=self.k_timeout_sec
                    )
                    collect_err = bool(ce_k)
                    timed_out = bool(to_k)
                    err_msg = tail_k if collect_err else ""

                    if prof.p2p_mode == "in_k":
                        # Partition failures into F_after (non-P2P scope, including any skipped/missing F_base) and broken P2P
                        f_after_set = (f_k - p2p_set) | (f_base_set - p_k)
                        p_broken_set = {t for t in p2p_set if t not in p_k}
                    else:
                        f_after_set = set(f_k) | (f_base_set - p_k)
                        if collect_err:
                            p_broken_set = set(p2p_set)
                        else:
                            file_args = strip_pytest_k_args(spec.pytest_args)
                            _, _, p_file, _, ce_f, to_f, tail_f = _run_pytest_junit(
                                wt_dir,
                                py_exec,
                                file_args,
                                env,
                                tmp_root / "eval_file.xml",
                                timeout_sec=self.file_timeout_sec,
                            )
                            if ce_f:
                                collect_err = True
                                timed_out = timed_out or to_f
                                err_msg = tail_f
                                p_broken_set = set(p2p_set)
                            else:
                                p_broken_set = {t for t in p2p_set if t not in p_file}

                    f_after_sorted = sorted(f_after_set)
                    p_broken_sorted = sorted(p_broken_set)
                    resolved_full = (
                        not collect_err and len(f_after_sorted) == 0 and len(p_broken_sorted) == 0
                    )
                    base_res = self.base_as_patch_result(prof)
                    tmp_res = PatchItemizedResult(
                        task_id=tid,
                        patch_sha256=psha,
                        applied=True,
                        compile_ok=True,
                        collect_err=collect_err,
                        timed_out=timed_out,
                        f_after=f_after_sorted,
                        p_broken_after=p_broken_sorted,
                        n_f_base=len(prof.f_base),
                        n_f_after=len(f_after_sorted),
                        n_p2p_base=len(prof.p2p_base),
                        n_p_broken_after=len(p_broken_sorted),
                        resolved_full=resolved_full,
                        progress_from_base=0.0,
                        effective_from_base=False,
                        wall_s=round(time.perf_counter() - t0, 3),
                        error_msg=err_msg,
                    )
                    tr = compute_transition_metrics(base_res, tmp_res, len(prof.f_base))
                    tmp_res.progress_from_base = float(tr["progress_delta"])
                    tmp_res.effective_from_base = bool(tr["effective_edit"])
                    res = tmp_res
        except Exception as exc:
            res = PatchItemizedResult(
                task_id=tid,
                patch_sha256=psha,
                applied=False,
                compile_ok=False,
                collect_err=True,
                timed_out=False,
                f_after=list(prof.f_base),
                p_broken_after=[],
                n_f_base=len(prof.f_base),
                n_f_after=len(prof.f_base),
                n_p2p_base=len(prof.p2p_base),
                n_p_broken_after=0,
                resolved_full=False,
                progress_from_base=-1.0,
                effective_from_base=False,
                wall_s=round(time.perf_counter() - t0, 3),
                error_msg=f"eval_exception: {type(exc).__name__}: {exc}",
            )
        finally:
            _cleanup_worktree(repo_dir, wt_dir, tmp_root)

        with self._lock:
            self._patch_results[(tid, psha)] = res
            self._append_patch_cache(res)
        return res
