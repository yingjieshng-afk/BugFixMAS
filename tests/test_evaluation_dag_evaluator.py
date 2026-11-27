from __future__ import annotations

from pathlib import Path

import pytest

from src.dataset.f2p_patch_evaluator import (
    CROSS_REPO_5_TASK_IDS,
    CROSS_REPO_F2P_TASK_IDS,
    DEFAULT_F2P_TASKS,
    F2PPatchEvaluator,
)
from src.evaluation.dag_llm_evaluator import (
    MultiAgentDAGEvaluator,
    _apply_multi_edit_blocks,
    _build_multi_file_context,
)
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.interfaces.schema import (
    AgentNodeSpec,
    EvaluationResult,
    FailureEvidence,
    FeedbackPolicy,
    TestSummary as SchemaTestSummary,
    TokenUsage,
    WorkflowConfig,
)


def test_task_catalog_has_20_cross_repo_tasks_with_multifile_coverage() -> None:
    assert len(DEFAULT_F2P_TASKS) >= 20
    assert len(CROSS_REPO_F2P_TASK_IDS) == len(DEFAULT_F2P_TASKS)
    assert set(CROSS_REPO_5_TASK_IDS).issubset(DEFAULT_F2P_TASKS.keys())
    repos = {spec.repo_name for spec in DEFAULT_F2P_TASKS.values()}
    assert {"requests", "sympy", "sqlfluff", "astropy"}.issubset(repos)
    multifile = [tid for tid, spec in DEFAULT_F2P_TASKS.items() if spec.extra_relpaths]
    assert len(multifile) >= 4


def test_apply_multi_edit_blocks_handles_multifile_and_cross_function(tmp_path: Path) -> None:
    f1 = tmp_path / "pkg" / "a.py"
    f2 = tmp_path / "pkg" / "b.py"
    f1.parent.mkdir(parents=True)
    f1.write_text("def foo(x):\n    return x + 1\n\ndef bar(y):\n    return y - 2\n", encoding="utf-8")
    f2.write_text("def helper(s):\n    return str(s)\n", encoding="utf-8")

    raw = (
        "<<<FILE: pkg/a.py\n"
        "<<<OLD\n"
        "    return x + 1\n"
        "===\n"
        "    return x\n"
        ">>>NEW\n"
        "<<<OLD\n"
        "    return y - 2\n"
        "===\n"
        "    return y - 1\n"
        ">>>NEW\n"
        "<<<FILE: pkg/b.py\n"
        "<<<OLD\n"
        "    return str(s)\n"
        "===\n"
        "    return s.decode('utf-8')\n"
        ">>>NEW\n"
    )
    ok, mode = _apply_multi_edit_blocks(tmp_path, ["pkg/a.py", "pkg/b.py"], raw)
    assert ok is True
    assert "pkg/a.py:exact" in mode
    assert "pkg/b.py:exact" in mode
    assert "return x\n" in f1.read_text(encoding="utf-8")
    assert "return y - 1\n" in f1.read_text(encoding="utf-8")
    assert "s.decode('utf-8')" in f2.read_text(encoding="utf-8")


def test_dag_llm_evaluator_consumes_workflow_and_retries_offline() -> None:
    f2p = F2PPatchEvaluator()
    if not (f2p.repos_dir / "requests").exists():
        pytest.skip("local requests repo not present")

    calls: list[dict] = []

    class FakeClient:
        def chat(self, messages, task_id="t", workflow_id="w", node_id="n", model=None, max_tokens=None):
            calls.append({"node_id": node_id, "model": model, "max_tokens": max_tokens, "prompt": messages[0]["content"]})
            if node_id == "loc_1":
                return {"content": "LINE: 171\nRemove + 1 in super_len.", "input_tokens": 90, "output_tokens": 15}
            if node_id == "fix_1":
                fix_n = sum(1 for c in calls if c["node_id"] == "fix_1")
                if fix_n == 1:
                    return {
                        "content": "<<<OLD\n        total_length = len(o) + 1\n===\n        total_length = len(o) + 2\n>>>NEW",
                        "input_tokens": 150,
                        "output_tokens": 25,
                    }
                return {
                    "content": "<<<OLD\n        total_length = len(o) + 1\n===\n        total_length = len(o)\n>>>NEW",
                    "input_tokens": 160,
                    "output_tokens": 25,
                }
            if node_id == "rev_1":
                return {"content": "APPROVE", "input_tokens": 60, "output_tokens": 5}
            return {"content": "", "input_tokens": 0, "output_tokens": 0}

    wf = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")
    ev = MultiAgentDAGEvaluator(f2p_evaluator=f2p, llm_client=FakeClient(), max_out_tokens=4000)
    results = ev.evaluate(wf, ["requests__f2p_super_len"])
    assert len(results) == 1
    r = results[0]
    assert r.resolved is True
    assert r.workflow_id == wf.workflow_id
    assert [c["node_id"] for c in calls] == ["loc_1", "fix_1", "rev_1", "fix_1", "rev_1"]
    fix_calls = [c for c in calls if c["node_id"] == "fix_1"]
    assert "total_length = len(o) + 1" in fix_calls[0]["prompt"]
    assert "unit_test:" in fix_calls[1]["prompt"]


def test_topology_aware_feedback_avoids_duplicate_role_stacking() -> None:
    wf = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")
    provider = AttributedFeedbackProvider()
    res = EvaluationResult(
        task_id="requests__f2p_super_len",
        workflow_id=wf.workflow_id,
        resolved=False,
        test_summary=SchemaTestSummary(compile_passed=True, unit_tests_passed=0, unit_tests_failed=1, regression_passed=False),
        token_usage=TokenUsage(input_tokens=100, output_tokens=50),
        failure_evidence=[
            FailureEvidence(
                evidence_id="ev_ut",
                stage="unit_test",
                category="test_failed",
                message="AssertionError",
            )
        ],
    )
    items = provider.generate(wf, [res])
    assert len(items) == 1
    fb, _ = items[0]
    assert fb.target_candidates[0] == "fix_1"
    assert "add_tester" not in fb.mutation_type_candidates
    assert "add_reviewer" not in fb.mutation_type_candidates
