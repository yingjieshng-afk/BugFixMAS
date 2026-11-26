from __future__ import annotations

import pytest

from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.evaluation.f2p_engine_adapter import DeterministicF2PEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.operators import FeedbackMutator
from src.interfaces.schema import (
    AgentNodeSpec,
    EvaluationResult,
    FeedbackPolicy,
    WorkflowConfig,
    WorkflowEdge,
)


def _make_wf(wf_id: str, desc: str) -> WorkflowConfig:
    return WorkflowConfig(
        workflow_id=wf_id,
        description=desc,
        nodes=[
            AgentNodeSpec(agent_id="loc_1", model_id="m_zero", role="localizer", prompt_template="localize"),
            AgentNodeSpec(agent_id="fix_1", model_id="m_zero", role="repair", prompt_template="repair"),
        ],
        edges=[WorkflowEdge(source="loc_1", target="fix_1", data_key="loc_out")],
        subgraphs=[],
        feedback_policy=FeedbackPolicy(),
    )


def test_deterministic_f2p_evaluator_contract_and_closed_loop() -> None:
    evaluator = F2PPatchEvaluator()
    if not (evaluator.repos_dir / "requests").exists():
        pytest.skip("local requests repo not present")

    adapter = DeterministicF2PEvaluator(evaluator)
    wf_empty = _make_wf("wf_empty", "empty baseline")
    results = adapter.evaluate(wf_empty, ["requests__f2p_super_len"])
    assert len(results) == 1
    validated = EvaluationResult.model_validate(results[0].model_dump())
    assert validated.resolved is False
    assert validated.workflow_id == "wf_empty"
    assert len(validated.failure_evidence) >= 1

    # 归因 -> 定向变异 -> 复测闭环
    fbs = AttributedFeedbackProvider().generate(wf_empty, results)
    assert len(fbs) == 1
    fb, ev = fbs[0]
    outcome = FeedbackMutator().mutate(wf_empty, fb, ev)
    assert outcome.workflow is not None
    mutated_prompts = {n.agent_id: n.prompt_template for n in outcome.workflow.nodes}
    orig_prompts = {n.agent_id: n.prompt_template for n in wf_empty.nodes}
    assert mutated_prompts != orig_prompts

    wf_fixed = _make_wf("wf_fix_both", "fix_both")
    ok_results = adapter.evaluate(wf_fixed, ["requests__f2p_super_len"])
    assert ok_results[0].resolved is True
    assert ok_results[0].failure_evidence == []
