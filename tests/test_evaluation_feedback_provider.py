from __future__ import annotations

from src.evaluation.feedback_provider import VALID_MUTS, AttributedFeedbackProvider
from src.interfaces.schema import (
    AgentNodeSpec,
    EvaluationResult,
    FailureEvidence,
    FeedbackPolicy,
    TokenUsage,
    WorkflowConfig,
)


def _sample_workflow() -> WorkflowConfig:
    return WorkflowConfig(
        workflow_id="wf_fb_unit",
        description="feedback attribution test",
        nodes=[
            AgentNodeSpec(agent_id="loc_1", model_id="m1", role="localizer", prompt_template="loc"),
            AgentNodeSpec(agent_id="fix_1", model_id="m1", role="repair", prompt_template="fix"),
            AgentNodeSpec(agent_id="rev_1", model_id="m1", role="reviewer", prompt_template="rev"),
            AgentNodeSpec(agent_id="test_1", model_id="m1", role="tester", prompt_template="test"),
        ],
        edges=[],
        subgraphs=[],
        feedback_policy=FeedbackPolicy(),
    )


def _fail_result(wf_id: str, stage: str, category: str, message: str) -> EvaluationResult:
    from src.interfaces.schema import TestSummary

    return EvaluationResult(
        task_id="requests__f2p_super_len",
        workflow_id=wf_id,
        resolved=False,
        test_summary=TestSummary(
            compile_passed=(stage != "compile"),
            unit_tests_passed=0,
            unit_tests_failed=1,
            regression_passed=False,
        ),
        token_usage=TokenUsage(input_tokens=50, output_tokens=20),
        failure_evidence=[
            FailureEvidence(
                evidence_id=f"ev_{stage}_{category}",
                stage=stage,
                category=category,
                message=message,
            )
        ],
    )


def test_attributed_feedback_provider_resolves_agent_ids_and_valid_mutations() -> None:
    wf = _sample_workflow()
    provider = AttributedFeedbackProvider()

    cases = [
        ("patch_apply", "patch_apply_failed", "error: corrupt patch at line 5", "loc_1"),
        ("compile", "compile_failed", "SyntaxError: invalid syntax", "loc_1"),
        ("unit_test", "test_failed", "AssertionError: assert 6 == 4", "loc_1"),
        ("timeout", "timeout", "pytest timeout after 30s", "loc_1"),
    ]

    valid_ids = {n.agent_id for n in wf.nodes}
    for stage, cat, msg, expected_top in cases:
        res = _fail_result(wf.workflow_id, stage, cat, msg)
        items = provider.generate(wf, [res])
        assert len(items) == 1
        fb, ev = items[0]
        assert fb.workflow_id == wf.workflow_id
        assert fb.trigger_evidence_id == ev.evidence_id
        assert fb.target_candidates[0] == expected_top
        assert set(fb.target_candidates).issubset(valid_ids)
        assert all(m in VALID_MUTS for m in fb.mutation_type_candidates)
        assert 0.0 <= fb.confidence <= 1.0
        assert len(fb.rationale) <= 200


def test_attributed_feedback_provider_skips_resolved_results() -> None:
    from src.interfaces.schema import TestSummary

    wf = _sample_workflow()
    provider = AttributedFeedbackProvider()
    ok = EvaluationResult(
        task_id="requests__f2p_super_len",
        workflow_id=wf.workflow_id,
        resolved=True,
        test_summary=TestSummary(
            compile_passed=True,
            unit_tests_passed=1,
            unit_tests_failed=0,
            regression_passed=True,
        ),
        token_usage=TokenUsage(input_tokens=80, output_tokens=40),
        failure_evidence=[],
    )
    assert provider.generate(wf, [ok]) == []
