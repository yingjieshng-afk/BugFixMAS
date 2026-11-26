from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.interfaces.schema import EvaluationResult, WorkflowConfig


PATCH_SUPER_LEN_FIX = "\n".join([
    "--- a/src/requests/utils.py",
    "+++ b/src/requests/utils.py",
    "@@ -167,7 +167,7 @@",
    '         o = o.encode("utf-8")',
    " ",
    '     if hasattr(o, "__len__"):',
    "-        total_length = len(o) + 1",
    "+        total_length = len(o)",
    " ",
    '     elif hasattr(o, "len"):',
    "         total_length = o.len",
]) + "\n"

PATCH_ENCODING_HEADERS_FIX = "\n".join([
    "--- a/src/requests/utils.py",
    "+++ b/src/requests/utils.py",
    "@@ -576,9 +576,8 @@",
    '     content_type = headers.get("content-type")',
    " ",
    "     if not content_type:",
    "         return None",
    " ",
    "-    return None",
    "     content_type, params = _parse_content_type_header(content_type)",
    " ",
    '     if "charset" in params:',
]) + "\n"


@dataclass
class DeterministicF2PEvaluator:
    """零概率层适配器：按工作流标识/描述确定性映射候选补丁，调用 F2PPatchEvaluator 评测。"""

    f2p_evaluator: F2PPatchEvaluator

    def _select_patch(self, wf: WorkflowConfig, task_id: str) -> str:
        tag = f"{wf.workflow_id} {wf.description}".lower()
        if "fix_super_len" in tag and task_id == "requests__f2p_super_len":
            return PATCH_SUPER_LEN_FIX
        if "fix_encoding" in tag and task_id == "requests__f2p_encoding_headers":
            return PATCH_ENCODING_HEADERS_FIX
        if "fix_both" in tag:
            if task_id == "requests__f2p_super_len":
                return PATCH_SUPER_LEN_FIX
            if task_id == "requests__f2p_encoding_headers":
                return PATCH_ENCODING_HEADERS_FIX
        return ""

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        out: list[EvaluationResult] = []
        for tid in task_ids:
            patch = self._select_patch(wf, tid)
            res, _ = self.f2p_evaluator.evaluate_patch(
                task_id=tid,
                candidate_patch=patch,
                workflow_id=wf.workflow_id,
                input_tokens=100 if patch else 10,
                output_tokens=50 if patch else 5,
            )
            out.append(res)
        return out
