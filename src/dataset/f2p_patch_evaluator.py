from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from src.interfaces.schema import (
    EvaluationResult,
    FailureEvidence,
    TestSummary,
    TokenUsage,
)


@dataclass(frozen=True)
class F2PTaskSpec:
    task_id: str
    repo_name: str
    target_relpath: str
    pytest_args: list[str]
    bug_patch: str


DEFAULT_F2P_TASKS: dict[str, F2PTaskSpec] = {
    "requests__f2p_super_len": F2PTaskSpec(
        task_id="requests__f2p_super_len",
        repo_name="requests",
        target_relpath="src/requests/utils.py",
        pytest_args=["tests/test_utils.py", "-k", "super_len"],
        bug_patch="\n".join([
            "--- a/src/requests/utils.py",
            "+++ b/src/requests/utils.py",
            "@@ -167,7 +167,7 @@",
            '         o = o.encode("utf-8")',
            " ",
            '     if hasattr(o, "__len__"):',
            "-        total_length = len(o)",
            "+        total_length = len(o) + 1",
            " ",
            '     elif hasattr(o, "len"):',
            "         total_length = o.len",
        ]) + "\n",
    ),
    "requests__f2p_encoding_headers": F2PTaskSpec(
        task_id="requests__f2p_encoding_headers",
        repo_name="requests",
        target_relpath="src/requests/utils.py",
        pytest_args=["tests/test_utils.py", "-k", "get_encoding_from_headers"],
        bug_patch="\n".join([
            "--- a/src/requests/utils.py",
            "+++ b/src/requests/utils.py",
            "@@ -576,8 +576,9 @@",
            '     content_type = headers.get("content-type")',
            " ",
            "     if not content_type:",
            "         return None",
            " ",
            "+    return None",
            "     content_type, params = _parse_content_type_header(content_type)",
            " ",
            '     if "charset" in params:',
        ]) + "\n",
    ),
}


class F2PPatchEvaluator:
    """零概率层的确定性 Fail-to-Pass 补丁评测器（基于 git worktree + git apply + pytest）。"""

    def __init__(
        self,
        repos_dir: str = "dataset/repos",
        tasks: dict[str, F2PTaskSpec] | None = None,
        timeout_sec: int = 30,
    ) -> None:
        self.repos_dir = Path(repos_dir).resolve()
        self.tasks = tasks or DEFAULT_F2P_TASKS
        self.timeout_sec = timeout_sec

    def _worktree_env(self, wt_dir: Path) -> dict[str, str]:
        env = os.environ.copy()
        src_dir = wt_dir / "src"
        env["PYTHONPATH"] = str(src_dir if src_dir.exists() else wt_dir)
        return env

    def _run_pytest(self, wt_dir: Path, pytest_args: list[str]) -> tuple[int, str]:
        env = self._worktree_env(wt_dir)
        guard = subprocess.run(
            [
                sys.executable,
                "-c",
                "import pathlib, requests; p=pathlib.Path(requests.__file__).resolve(); "
                "assert p.is_relative_to(pathlib.Path.cwd().resolve()), f'wrong import: {p}'",
            ],
            cwd=wt_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if guard.returncode != 0:
            raise RuntimeError(f"Worktree import guard failed: {guard.stderr.strip()}")

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", *pytest_args, "--tb=short"],
                cwd=wt_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
            )
            output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            return proc.returncode, output
        except subprocess.TimeoutExpired as exc:
            return 124, f"pytest timeout after {self.timeout_sec}s: {exc}"

    def evaluate_patch(
        self,
        task_id: str,
        candidate_patch: str,
        workflow_id: str = "wf_f2p",
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> tuple[EvaluationResult, dict[str, object]]:
        spec = self.tasks[task_id]
        repo_dir = self.repos_dir / spec.repo_name
        tmp_root = Path(tempfile.mkdtemp(prefix="f2p_wt_"))
        wt_dir = tmp_root / "repo"
        diag: dict[str, object] = {
            "task_id": task_id,
            "precheck_failed": False,
            "patch_applied": False,
            "compile_passed": False,
            "postcheck_passed": False,
            "stage": "init",
        }

        try:
            subprocess.run(
                ["git", "worktree", "add", "--detach", str(wt_dir), "HEAD"],
                cwd=repo_dir,
                check=True,
                capture_output=True,
                text=True,
            )

            bug_proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", "-"],
                cwd=wt_dir,
                input=spec.bug_patch,
                capture_output=True,
                text=True,
            )
            if bug_proc.returncode != 0:
                raise RuntimeError(f"Bug injection failed for {task_id}: {bug_proc.stderr.strip()}")

            pre_rc, pre_out = self._run_pytest(wt_dir, spec.pytest_args)
            diag["precheck_failed"] = pre_rc != 0
            if pre_rc == 0:
                diag["stage"] = "precheck_not_failing"
                return self._fail_result(
                    task_id, workflow_id, "other", "precheck_not_failing",
                    f"Baseline buggy state unexpectedly passed tests: {pre_out[-200:]}",
                    False, input_tokens, output_tokens,
                ), diag

            if not (candidate_patch or "").strip():
                diag["stage"] = "empty_patch"
                return self._fail_result(
                    task_id, workflow_id, "patch_apply", "empty_patch",
                    "Candidate patch is empty.",
                    False, input_tokens, output_tokens,
                ), diag

            apply_proc = subprocess.run(
                ["git", "apply", "--whitespace=nowarn", "-"],
                cwd=wt_dir,
                input=candidate_patch,
                capture_output=True,
                text=True,
            )
            if apply_proc.returncode != 0:
                diag["stage"] = "patch_apply_failed"
                return self._fail_result(
                    task_id, workflow_id, "patch_apply", "patch_apply_failed",
                    apply_proc.stderr.strip()[-300:],
                    False, input_tokens, output_tokens,
                ), diag
            diag["patch_applied"] = True

            comp_proc = subprocess.run(
                [sys.executable, "-m", "py_compile", spec.target_relpath],
                cwd=wt_dir,
                capture_output=True,
                text=True,
            )
            if comp_proc.returncode != 0:
                diag["stage"] = "compile_failed"
                return self._fail_result(
                    task_id, workflow_id, "compile", "compile_failed",
                    comp_proc.stderr.strip()[-300:],
                    False, input_tokens, output_tokens,
                ), diag
            diag["compile_passed"] = True

            post_rc, post_out = self._run_pytest(wt_dir, spec.pytest_args)
            diag["postcheck_passed"] = post_rc == 0
            if post_rc == 0:
                diag["stage"] = "resolved"
                return EvaluationResult(
                    task_id=task_id,
                    workflow_id=workflow_id,
                    resolved=True,
                    test_summary=TestSummary(
                        compile_passed=True,
                        unit_tests_passed=1,
                        unit_tests_failed=0,
                        regression_passed=True,
                    ),
                    token_usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
                    failure_evidence=[],
                ), diag

            cat = "timeout" if post_rc == 124 else "test_failed"
            diag["stage"] = cat
            return self._fail_result(
                task_id, workflow_id, "unit_test", cat,
                post_out[-300:],
                True, input_tokens, output_tokens,
            ), diag
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(wt_dir)],
                cwd=repo_dir,
                capture_output=True,
                text=True,
            )
            shutil.rmtree(tmp_root, ignore_errors=True)

    @staticmethod
    def _fail_result(
        task_id: str,
        workflow_id: str,
        stage: str,
        category: str,
        message: str,
        compile_passed: bool,
        input_tokens: int,
        output_tokens: int,
    ) -> EvaluationResult:
        return EvaluationResult(
            task_id=task_id,
            workflow_id=workflow_id,
            resolved=False,
            test_summary=TestSummary(
                compile_passed=compile_passed,
                unit_tests_passed=0,
                unit_tests_failed=1,
                regression_passed=False,
            ),
            token_usage=TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens),
            failure_evidence=[
                FailureEvidence(
                    evidence_id=f"ev_{task_id}_{category}",
                    stage=stage,
                    category=category,
                    message=message,
                )
            ],
        )
