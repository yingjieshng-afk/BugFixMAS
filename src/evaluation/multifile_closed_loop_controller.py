"""Tier-2 Direction C: Multi-File Closed-Loop Verification & Automatic Rollback Controller.

Extends `MultiFile2x2Controller` (AST v2 + Pre-Bug Co-Change + Dynamic Edit Scope) with three
execution-time reliability mechanisms targeting L3 -> L4 multi-file conversion & late over-editing:
1. Pre-Edit Worktree Snapshot Stack: snapshots clean `git diff` before every `edit_file` attempt.
2. `rollback_last_edit` Tool: lossless rollback of the latest regressing or broken edit back to
   the previous verified snapshot (`git checkout -- .` + `git apply` of prior diff).
3. Pre-Finish Local Verification Guard: intercepts the FIRST premature `finish` call if the agent
   has applied edits without subsequently running `run_python` or `run_pytest` to verify the fix
   and check for local regressions (never blocks a second `finish` call to prevent infinite loops).

Zero changes to immutable `src/interfaces/schema.py`.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.evaluation.cross_file_ast_context_v2 import MultiFile2x2Controller


def _git_diff_worktree(wt_dir: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(wt_dir), "diff"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    return proc.stdout if proc.returncode == 0 else ""


def _git_restore_diff(wt_dir: Path, target_diff: str) -> Tuple[bool, str]:
    """Reset tracked files to HEAD and replay `target_diff` (empty string resets to clean base)."""
    r1 = subprocess.run(
        ["git", "-C", str(wt_dir), "checkout", "--", "."],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if r1.returncode != 0:
        return False, f"git checkout failed: {r1.stderr.strip()}"
    if not (target_diff or "").strip():
        return True, "Rolled back cleanly to unmodified base commit."
    with tempfile.NamedTemporaryFile("w", suffix=".patch", delete=False, encoding="utf-8") as tf:
        tf.write(target_diff)
        patch_path = Path(tf.name)
    try:
        r2 = subprocess.run(
            ["git", "-C", str(wt_dir), "apply", "--whitespace=nowarn", str(patch_path)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if r2.returncode != 0:
            return False, f"git apply snapshot failed: {r2.stderr.strip()}"
        return True, "Rolled back cleanly to previous pre-edit snapshot."
    finally:
        patch_path.unlink(missing_ok=True)


class MultiFileClosedLoopController(MultiFile2x2Controller):
    """Closed-loop multi-file repair controller with snapshot/rollback and pre-finish verification guard."""

    TOOL_ROLLBACK = "rollback_last_edit"

    def __init__(
        self,
        *,
        arm_name: str = "ClosedLoop_Full",
        enable_ast_v2: bool = True,
        enable_dynamic_edit_contract: bool = True,
        enable_rollback_tool: bool = True,
        enable_finish_guard: bool = True,
        max_secondary_files: int = 3,
        turn0_max_chars: int = 4400,
    ) -> None:
        super().__init__(
            arm_name=arm_name,
            enable_ast_v2=enable_ast_v2,
            enable_dynamic_edit_contract=enable_dynamic_edit_contract,
            max_secondary_files=max_secondary_files,
            turn0_max_chars=turn0_max_chars,
        )
        self.enable_rollback_tool = bool(enable_rollback_tool)
        self.enable_finish_guard = bool(enable_finish_guard)
        self._diff_snapshots: List[str] = []
        self._verified_since_last_edit: bool = True
        self._has_edited: bool = False
        self._finish_guard_triggered_count: int = 0
        self.rollback_calls: int = 0
        self.rollback_successes: int = 0
        self.snapshots_captured: int = 0

    def system_prompt_addendum(self) -> str:
        base = super().system_prompt_addendum()
        extra: List[str] = []
        if self.enable_rollback_tool:
            extra.append(
                "Closed-Loop Verification & Safe Rollback Tool:\n"
                f"- {self.TOOL_ROLLBACK}({{\"reason\": \"why reverting the latest edit\"}}): "
                "Before each edit_file, the harness automatically snapshots your clean worktree diff. "
                "If run_pytest or run_python shows a regression or broken patch after an edit, call rollback_last_edit "
                "immediately to restore the previous clean state instead of piling broken patches on top."
            )
        if self.enable_finish_guard:
            extra.append(
                "Verification Discipline: After your final edit_file, ALWAYS verify with run_python or run_pytest "
                "(checking both the bug reproduction and adjacent base tests) before calling finish."
            )
        parts = [p for p in (base, "\n\n".join(extra)) if p]
        return "\n\n".join(parts)

    def intercept_tool_call(
        self,
        tname: str,
        targs: Mapping[str, Any],
        *,
        session: Any,
    ) -> Tuple[bool, Dict[str, Any]]:
        """Observe edit/verification events to maintain the pre-edit snapshot stack cleanly."""
        wt_dir = getattr(session, "wt_dir", None)
        if tname == "edit_file" and wt_dir is not None and self.enable_rollback_tool:
            cur_diff = _git_diff_worktree(Path(wt_dir))
            self._diff_snapshots.append(cur_diff)
            if len(self._diff_snapshots) > 12:
                self._diff_snapshots.pop(0)
            self.snapshots_captured += 1
            self._has_edited = True
            self._verified_since_last_edit = False
        elif tname in {"run_python", "run_pytest"}:
            self._verified_since_last_edit = True
        # Never block built-in execution here; return intercepted=False so normal execution proceeds
        return False, {}

    def check_finish_allowed(self, *, session: Any, summary: str = "") -> Tuple[bool, str]:
        """Guard against premature unverified finish after editing (fires at most once)."""
        if not self.enable_finish_guard:
            return True, ""
        wt_dir = getattr(session, "wt_dir", None)
        has_diff = bool(_git_diff_worktree(Path(wt_dir)).strip()) if wt_dir is not None else self._has_edited
        if has_diff and (not self._verified_since_last_edit) and self._finish_guard_triggered_count == 0:
            self._finish_guard_triggered_count += 1
            msg = (
                "VERIFICATION GUARD: You edited production code but have NOT yet run `run_python` or `run_pytest` "
                "after your latest edit. Before finishing, run a quick reproduction / focused base test check "
                "(and confirm all coupled files in your declared scope are consistent). If the test exposes a "
                f"regression, you may call `{self.TOOL_ROLLBACK}` to restore the previous clean snapshot."
            )
            return False, msg
        return True, ""

    def handle_tool_call(self, tname: str, targs: Mapping[str, Any], *, wt_dir: Path) -> Tuple[bool, str]:
        if tname == self.TOOL_ROLLBACK and self.enable_rollback_tool:
            self.rollback_calls += 1
            if not self._diff_snapshots:
                ok, msg = _git_restore_diff(wt_dir, "")
                if ok:
                    self.rollback_successes += 1
                    self._verified_since_last_edit = True
                return True, f"ROLLBACK ({'OK' if ok else 'FAIL'}): {msg}"
            prev_diff = self._diff_snapshots.pop()
            ok, msg = _git_restore_diff(wt_dir, prev_diff)
            if ok:
                self.rollback_successes += 1
                self._verified_since_last_edit = True
            reason = str(targs.get("reason") or "").strip()
            suffix = f" Reason: {reason[:160]}." if reason else ""
            return True, f"ROLLBACK ({'OK' if ok else 'FAIL'}): {msg}{suffix} Remaining snapshots: {len(self._diff_snapshots)}."
        return super().handle_tool_call(tname, targs, wt_dir=wt_dir)

    def telemetry_dict(self) -> Dict[str, Any]:
        d = super().telemetry_dict()
        d.update(
            {
                "enable_rollback_tool": self.enable_rollback_tool,
                "enable_finish_guard": self.enable_finish_guard,
                "snapshots_captured": self.snapshots_captured,
                "rollback_calls": self.rollback_calls,
                "rollback_successes": self.rollback_successes,
                "finish_guard_triggered": self._finish_guard_triggered_count,
            }
        )
        return d
