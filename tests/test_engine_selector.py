import random

import pytest

from src.evolution.archive import ParetoArchive
from src.evolution.engine import (
    EngineConfig,
    EvolutionEngine,
    HeuristicFeedbackProvider,
    workflow_fingerprint,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.selector import DefectFeatures, WorkflowSelector, estimate_difficulty
from src.interfaces.schema import AgentRole, EvaluationResult, WorkflowConfig
from tests.test_operators import build_variant_workflow
from tests.test_schema import build_sample_workflow

TASKS = [f"sympy__sympy-{i}" for i in range(6)] + [f"sqlfluff__sqlfluff-{i}" for i in range(4)]


class MockEvaluator:
    """模拟 LocalSweEvaluator：审查/验证节点与 Prompt 反馈提高成功率，节点预算决定 Token"""

    def __init__(self):
        self.calls = 0

    def evaluate(self, wf: WorkflowConfig, task_ids):
        self.calls += 1
        roles = [n.role for n in wf.nodes]
        skill = 0.2 + 0.15 * roles.count(AgentRole.REVIEWER) + 0.15 * roles.count(AgentRole.TESTER)
        skill += 0.1 * sum("[Structured feedback]" in n.prompt_template for n in wf.nodes)
        tokens = sum(n.max_tokens for n in wf.nodes) // 2
        rng = random.Random(workflow_fingerprint(wf))
        out = []
        for i, t in enumerate(task_ids):
            ok = rng.random() < min(skill, 0.95)
            out.append(EvaluationResult.model_validate({
                "task_id": t, "workflow_id": wf.workflow_id, "resolved": ok,
                "test_summary": {"compile_passed": True, "unit_tests_passed": 5, "unit_tests_failed": 0 if ok else 1},
                "token_usage": {"input_tokens": tokens, "output_tokens": tokens // 4},
                "failure_evidence": [] if ok else [{
                    "evidence_id": f"ev_{i}", "stage": "unit_test" if i % 3 else "timeout",
                    "category": "assertion_failure", "message": "AssertionError", "test_name": f"test_{i}",
                }],
            }))
        return out


def test_archive_bug_fixed():
    arch = ParetoArchive()
    arch.update([Individual("a", ObjectiveVector(0.5, 100)), Individual("b", ObjectiveVector(0.4, 200))])
    assert [m.workflow_id for m in arch.members] == ["a"]


def test_heuristic_feedback_maps_stage_to_targets():
    wf = build_sample_workflow()
    results = MockEvaluator().evaluate(wf, TASKS)
    items = HeuristicFeedbackProvider().generate(wf, results)
    stages = {ev.stage for _, ev in items}
    assert stages <= {"unit_test", "timeout"} and items
    for fb, _ in items:
        assert set(fb.target_candidates) <= {n.agent_id for n in wf.nodes}


def test_engine_runs_and_improves_front():
    ev = MockEvaluator()
    engine = EvolutionEngine(ev, TASKS, EngineConfig(population_size=6, generations=4, seed=7))
    res = engine.run([build_sample_workflow(), build_variant_workflow()])

    assert len(res.population) == 6
    assert len(res.history) >= 2
    assert res.history[-1].best_resolved_rate >= res.history[0].best_resolved_rate
    ids = [ind.workflow_id for ind in res.population]
    assert len(ids) == len(set(ids))
    # 所有个体都是合法工作流，且来源可追溯
    for ind in res.archive.members + res.population:
        WorkflowConfig.model_validate(ind.payload.model_dump())
        assert ind.workflow_id in res.lineage
    # 结构去重 → 评测次数等于唯一个体数
    assert ev.calls == len(res.eval_cache)
    assert any(o.startswith(("mutate", "crossover", "explore")) for o in res.lineage.values())


def test_engine_requires_seed():
    with pytest.raises(ValueError):
        EvolutionEngine(MockEvaluator(), TASKS).run([])


# ------------------------------------------------------------------
# WorkflowSelector
# ------------------------------------------------------------------

def _archive():
    arch = ParetoArchive()
    arch.update([
        Individual("cheap", ObjectiveVector(0.3, 2000)),
        Individual("mid", ObjectiveVector(0.5, 5000)),
        Individual("strong", ObjectiveVector(0.7, 12000)),
    ])
    return arch


def test_difficulty_estimate_ordering():
    easy = DefectFeatures("t", issue_text="Traceback (most recent call last): ValueError in a.py")
    hard = DefectFeatures("t", issue_text="x" * 3000 + " a.py b.py c.py d.py e.py")
    assert estimate_difficulty(easy) < estimate_difficulty(hard)


def test_selector_prefers_by_difficulty():
    sel = WorkflowSelector(_archive())
    assert sel.select(DefectFeatures("t", difficulty=0.1)).individual.workflow_id == "cheap"
    assert sel.select(DefectFeatures("t", difficulty=0.95)).individual.workflow_id == "strong"


def test_selector_respects_constraints_and_relaxes():
    sel = WorkflowSelector(_archive())
    r = sel.select(DefectFeatures("t", difficulty=1.0, token_budget=6000))
    assert r.individual.workflow_id == "mid"
    r = sel.select(DefectFeatures("t", difficulty=0.5, token_budget=100))
    assert "放宽" in r.reason


def test_selector_repo_history_bonus():
    arch = ParetoArchive()
    arch.update([Individual("A", ObjectiveVector(0.5, 5000)), Individual("B", ObjectiveVector(0.52, 5100))])

    def res(wf, task, ok):
        return EvaluationResult.model_validate({
            "task_id": task, "workflow_id": wf, "resolved": ok,
            "test_summary": {"compile_passed": True}, "token_usage": {"input_tokens": 1, "output_tokens": 1},
        })

    history = {
        "A": [res("A", "sympy__sympy-1", True), res("A", "sympy__sympy-2", True)],
        "B": [res("B", "sympy__sympy-1", False), res("B", "sympy__sympy-2", False)],
    }
    sel = WorkflowSelector(arch, eval_history=history)
    assert sel.select(DefectFeatures("sympy__sympy-99", difficulty=0.5)).individual.workflow_id == "A"
