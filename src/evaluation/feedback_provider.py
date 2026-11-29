from __future__ import annotations

from typing import Any, List, Optional, Sequence, Tuple

from src.interfaces.schema import EvaluationResult, FailureEvidence, MutationFeedback, WorkflowConfig

VALID_MUTS = {
    "modify_prompt",
    "change_model",
    "adjust_budget",
    "add_reviewer",
    "add_tester",
    "remove_node",
    "add_test_feedback_edge",
}

_STAGE_ROLE_PRIORITY: dict[str, list[str]] = {
    "patch_apply": ["repair", "reviewer", "localizer", "tester"],
    "compile": ["repair", "reviewer", "localizer", "tester"],
    "unit_test": ["repair", "tester", "localizer", "reviewer"],
    "regression_test": ["repair", "reviewer", "tester", "localizer"],
    "timeout": ["repair", "localizer", "reviewer", "tester"],
    "other": ["repair", "localizer", "reviewer", "tester"],
}


def _node_id(node: Any) -> str:
    return str(
        getattr(node, "agent_id", None)
        or getattr(node, "node_id", None)
        or getattr(node, "id", None)
        or _node_role(node)
    )


def _node_role(node: Any) -> str:
    role = getattr(node, "role", None)
    if role is None:
        return ""
    val = getattr(role, "value", role)
    return str(val).strip().lower().removeprefix("agentrole.")


def _node_ids(wf: WorkflowConfig) -> List[str]:
    ids = [_node_id(n) for n in (getattr(wf, "nodes", None) or [])]
    return [i for i in dict.fromkeys(ids) if i]


def _workflow_state(wf: WorkflowConfig) -> dict[str, Any]:
    nodes = list(getattr(wf, "nodes", None) or [])
    role_counts: dict[str, int] = {}
    repair_has_feedback = False
    repair_low_budget = False
    for n in nodes:
        r = _node_role(n)
        if r:
            role_counts[r] = role_counts.get(r, 0) + 1
        if r == "repair":
            tpl = (getattr(n, "prompt_template", "") or "").lower()
            if "[structured feedback]" in tpl:
                repair_has_feedback = True
            if int(getattr(n, "max_tokens", 2048) or 2048) <= 1024:
                repair_low_budget = True

    policy = getattr(wf, "feedback_policy", None)
    has_routed_feedback = bool(
        policy is not None
        and (
            int(getattr(policy, "max_outer_retries", 1) or 0) > 1
            or getattr(policy, "route_on_compile_fail", "repair") != "repair"
            or getattr(policy, "route_on_unit_test_fail", "repair") != "repair"
            or getattr(policy, "route_on_regression_fail", "reviewer") != "reviewer"
        )
    )
    return {
        "has_tester": role_counts.get("tester", 0) > 0,
        "has_reviewer": role_counts.get("reviewer", 0) > 0,
        "repair_has_feedback": repair_has_feedback,
        "repair_low_budget": repair_low_budget,
        "has_routed_feedback": has_routed_feedback,
    }


def _suspects(wf: WorkflowConfig, ev: FailureEvidence) -> List[str]:
    nodes = list(getattr(wf, "nodes", None) or [])
    node_ids = _node_ids(wf)
    if not node_ids:
        return []

    stage = (getattr(ev, "stage", "") or "other").lower()
    cat = (getattr(ev, "category", "") or "").lower()
    msg = (getattr(ev, "message", "") or "").lower()
    if stage == "timeout" or "truncat" in cat or "truncat" in msg:
        roles = _STAGE_ROLE_PRIORITY["timeout"]
    else:
        roles = _STAGE_ROLE_PRIORITY.get(stage, _STAGE_ROLE_PRIORITY["other"])

    by_role: dict[str, list[str]] = {}
    for n in nodes:
        nid = _node_id(n)
        r = _node_role(n)
        if nid and r:
            by_role.setdefault(r, []).append(nid)

    ranked_by_role = [nid for r in roles for nid in by_role.get(r, [])]
    ranked_by_name = [nid for r in roles for nid in node_ids if r in nid.lower()]
    return list(dict.fromkeys(ranked_by_role + ranked_by_name + node_ids))


def _filter_topology_muts(cands: List[str], state: dict[str, Any]) -> List[str]:
    eligible: List[str] = []
    for m in cands:
        if m == "add_tester" and state["has_tester"]:
            continue
        if m == "add_reviewer" and state["has_reviewer"]:
            continue
        if m in VALID_MUTS and m not in eligible:
            eligible.append(m)

    def _priority(m: str) -> int:
        if m == "modify_prompt" and state["repair_has_feedback"]:
            return 2
        if m == "add_test_feedback_edge" and state["has_routed_feedback"]:
            return 2
        return 0

    eligible.sort(key=_priority)
    return eligible or ["modify_prompt", "adjust_budget", "change_model"]


def _muts(ev: FailureEvidence, state: dict[str, Any]) -> Tuple[List[str], str, float]:
    stage = (getattr(ev, "stage", "") or "other").lower()
    cat = (getattr(ev, "category", "") or "unknown").lower()
    # 使用结构化阶段/类别摘要，禁止将单题原始 pytest/stderr 文本直接注入工作流级 Prompt 导致过拟合
    tag = f"{stage}/{cat}"
    low_budget_prefix = ["adjust_budget"] if state.get("repair_low_budget") else []
    if stage == "timeout" or "truncat" in cat:
        raw = ["adjust_budget", "modify_prompt", "change_model"]
        return _filter_topology_muts(raw, state), f"预算/超时风险({tag})", 0.85
    if stage == "patch_apply":
        raw = [*low_budget_prefix, "modify_prompt", "change_model", "add_reviewer", "add_test_feedback_edge"]
        return _filter_topology_muts(raw, state), f"补丁应用失败({tag})", 0.80
    if stage == "compile":
        raw = [*low_budget_prefix, "modify_prompt", "change_model", "add_reviewer", "add_test_feedback_edge"]
        return _filter_topology_muts(raw, state), f"编译/导入失败({tag})", 0.78
    if stage == "regression_test":
        raw = ["add_reviewer", "change_model", "modify_prompt", "add_test_feedback_edge", "adjust_budget"]
        return _filter_topology_muts(raw, state), f"回归失败({tag})", 0.78
    if stage == "unit_test":
        raw = [*low_budget_prefix, "change_model", "modify_prompt", "add_tester", "add_test_feedback_edge", "add_reviewer", "adjust_budget"]
        return _filter_topology_muts(raw, state), f"测试失败({tag})", 0.75
    raw = ["modify_prompt", "change_model", "add_reviewer", "adjust_budget"]
    return _filter_topology_muts(raw, state), f"其他失败({tag})", 0.45


class AttributedFeedbackProvider:
    def __init__(self, token_heavy_threshold: Optional[float] = None) -> None:
        self.token_heavy_threshold = token_heavy_threshold

    def generate(
        self, workflow: WorkflowConfig, results: Sequence[EvaluationResult]
    ) -> List[Tuple[MutationFeedback, Optional[FailureEvidence]]]:
        wf_id = getattr(workflow, "workflow_id", "wf_default")
        state = _workflow_state(workflow)
        out: List[Tuple[MutationFeedback, Optional[FailureEvidence]]] = []
        stage_seen_count: dict[str, int] = {}

        for r in results:
            if getattr(r, "resolved", False):
                continue
            for ev in (getattr(r, "failure_evidence", None) or []):
                sus = _suspects(workflow, ev)
                if not sus:
                    continue
                muts, rat, conf = _muts(ev, state)
                stage_key = (getattr(ev, "stage", "") or "other").lower()
                idx = stage_seen_count.get(stage_key, 0)
                stage_seen_count[stage_key] = idx + 1
                if idx > 0 and len(muts) > 1:
                    shift = idx % len(muts)
                    muts = muts[shift:] + muts[:shift]

                fb = MutationFeedback(
                    workflow_id=wf_id,
                    trigger_evidence_id=getattr(ev, "evidence_id", "ev_0"),
                    target_candidates=sus,
                    mutation_type_candidates=[m for m in muts if m in VALID_MUTS],
                    rationale=rat,
                    confidence=conf,
                )
                out.append((fb, ev))

        if (
            self.token_heavy_threshold is not None
            and results
            and not out
        ):
            avg_tokens = sum(r.token_usage.total_tokens for r in results) / len(results)
            if avg_tokens > self.token_heavy_threshold:
                removable = [
                    _node_id(n)
                    for n in (getattr(workflow, "nodes", None) or [])
                    if _node_role(n) in {"reviewer", "tester"}
                ]
                targets = list(dict.fromkeys(removable)) or _node_ids(workflow)
                if targets:
                    muts = ["remove_node", "adjust_budget"] if removable else ["adjust_budget"]
                    out.append(
                        (
                            MutationFeedback(
                                workflow_id=wf_id,
                                trigger_evidence_id="efficiency",
                                target_candidates=targets,
                                mutation_type_candidates=muts,
                                rationale=f"全部通过但平均 Token {avg_tokens:.0f} 偏高，尝试精简或收敛预算"[:200],
                                confidence=0.45,
                            ),
                            None,
                        )
                    )
        return out
