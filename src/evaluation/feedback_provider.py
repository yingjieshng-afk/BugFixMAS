from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from src.interfaces.schema import EvaluationResult, FailureEvidence, MutationFeedback, WorkflowConfig

VALID_MUTS = {"modify_prompt", "change_model", "adjust_budget", "add_reviewer", "add_tester", "remove_node", "add_test_feedback_edge"}


def _node_ids(wf: WorkflowConfig) -> List[str]:
    ids = [str(getattr(n, "agent_id", None) or getattr(n, "node_id", None) or getattr(n, "id", None) or getattr(n, "role", "")) for n in (getattr(wf, "nodes", None) or [])]
    return [i for i in dict.fromkeys(ids) if i]


def _role_map(wf: Optional[WorkflowConfig]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for n in getattr(wf, "nodes", None) or []:
        nid = str(
            getattr(n, "agent_id", None)
            or getattr(n, "node_id", None)
            or getattr(n, "id", None)
            or ""
        ).strip()
        raw_role = getattr(n, "role", "")
        role_val = getattr(raw_role, "value", raw_role)
        role_str = str(role_val or "").strip().lower()
        if "." in role_str:
            role_str = role_str.rsplit(".", 1)[-1]
        if nid:
            mapping[nid] = role_str
    return mapping


def _suspects(
    node_ids: List[str],
    ev: FailureEvidence,
    wf: Optional[WorkflowConfig] = None,
) -> List[str]:
    stage = (getattr(ev, "stage", "") or "").lower()
    msg = (getattr(ev, "message", "") or "").lower()
    if stage in {"unit_test", "regression_test"} and "truncat" not in msg and stage != "timeout":
        roles = ["tester", "repair", "localizer", "reviewer"]
    else:
        roles = ["repair", "localizer", "reviewer", "tester"]

    nid_to_role = _role_map(wf)
    ranked: List[str] = []
    for r in roles:
        for nid in node_ids:
            n_role = nid_to_role.get(nid, "")
            if n_role == r or r in n_role:
                ranked.append(nid)
    return list(dict.fromkeys(ranked + list(node_ids)))

def _muts(ev: FailureEvidence) -> Tuple[List[str], str, float]:
    stage = (getattr(ev, "stage", "") or "other").lower()
    cat = (getattr(ev, "category", "") or "").lower()
    short = (getattr(ev, "message", "") or "").replace("\n", " ")[:100]
    if stage == "timeout" or "truncat" in cat:
        return ["adjust_budget", "modify_prompt", "change_model"], f"预算/超时风险({short})"[:200], 0.85
    if stage == "patch_apply":
        return ["modify_prompt", "add_reviewer", "change_model"], f"补丁应用失败({short})"[:200], 0.80
    if stage == "compile":
        return ["modify_prompt", "change_model", "add_reviewer"], f"编译/导入失败({short})"[:200], 0.78
    if stage in {"unit_test", "regression_test"}:
        return ["add_tester", "modify_prompt", "add_test_feedback_edge"], f"测试失败({short})"[:200], 0.75
    return ["modify_prompt", "change_model", "add_reviewer"], f"其他失败({short})"[:200], 0.45


class AttributedFeedbackProvider:
    def generate(self, workflow: WorkflowConfig, results: Sequence[EvaluationResult]) -> List[Tuple[MutationFeedback, Optional[FailureEvidence]]]:
        wf_id = getattr(workflow, "workflow_id", "wf_default")
        nids = _node_ids(workflow)
        out: List[Tuple[MutationFeedback, Optional[FailureEvidence]]] = []
        for r in results:
            if getattr(r, "resolved", False):
                continue
            for ev in (getattr(r, "failure_evidence", None) or []):
                sus = _suspects(nids, ev, workflow)
                if not sus:
                    continue
                muts, rat, conf = _muts(ev)
                fb = MutationFeedback(
                    workflow_id=wf_id,
                    trigger_evidence_id=getattr(ev, "evidence_id", "ev_0"),
                    target_candidates=sus,
                    mutation_type_candidates=[m for m in muts if m in VALID_MUTS],
                    rationale=rat,
                    confidence=conf,
                )
                out.append((fb, ev))
        return out
