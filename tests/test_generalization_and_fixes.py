import random

import pytest

from src.evolution.archive import ParetoArchive
from src.evolution.engine import EngineConfig, EvolutionEngine, load_seed_workflows
from src.evolution.generalization import (
    analyze_operator_effectiveness,
    build_single_agent_baseline_workflow,
    evaluate_heldout_generalization,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.operators import FEEDBACK_MARKER, FeedbackMutator, LLMPromptRewriter, MutationType
from src.evolution.selector import DefectFeatures, WorkflowSelector, normalize_repo_name
from src.interfaces.schema import EvaluationResult, FailureEvidence, MutationFeedback, WorkflowConfig
from tests.test_engine_selector import TASKS, MockEvaluator
from tests.test_schema import build_sample_workflow


def test_progressive_prompt_tiers_and_automatic_fallback_on_exhaustion():
    wf = build_sample_workflow()
    mutator = FeedbackMutator(model_pool=["Qwen3-8B", "DeepSeek-V4-Flash", "GLM-4"], rng=random.Random(0))
    ev = FailureEvidence(
        evidence_id="ev_u1",
        stage="unit_test",
        category="assertion_failure",
        message="AssertionError",
    )

    def _fb(cur_wf: WorkflowConfig) -> MutationFeedback:
        return MutationFeedback(
            workflow_id=cur_wf.workflow_id,
            trigger_evidence_id="ev_u1",
            target_candidates=["fix_1"],
            mutation_type_candidates=["modify_prompt", "change_model"],
            rationale="boundary case failed",
            confidence=0.85,  # 高置信度不洗牌，严格验证档位耗尽后自动顺延到 change_model
        )

    # 连续 3 次同阶段变异应产生 3 个互不相同的递进策略文本，且始终只保留 1 个 FEEDBACK_MARKER
    cur = wf
    seen_prompts = set()
    for expected_tier in (1, 2, 3):
        out = mutator.mutate(cur, _fb(cur), ev)
        assert out.applied is not None
        assert out.applied.mutation_type == MutationType.MODIFY_PROMPT
        prompt = next(n for n in out.workflow.nodes if n.agent_id == "fix_1").prompt_template
        assert prompt.count(FEEDBACK_MARKER) == 1
        assert f"tier {expected_tier}" in prompt
        assert prompt not in seen_prompts
        seen_prompts.add(prompt)
        cur = out.workflow

    # 第 4 次同阶段变异：3 档策略已用尽，不应返回克隆死循环，而应自动顺延应用第 2 候选 change_model
    out4 = mutator.mutate(cur, _fb(cur), ev)
    assert out4.applied is not None
    assert out4.applied.mutation_type == MutationType.CHANGE_MODEL
    assert any("策略档位已用尽" in s for s in out4.skipped)


def test_normalize_repo_name_matches_f2p_and_swebench_formats():
    assert normalize_repo_name("requests__f2p_super_len") == "requests"
    assert normalize_repo_name("requests__f2p_basic_auth_native_chain") == "requests"
    assert normalize_repo_name("requests/f2p_super_len") == "requests"
    assert normalize_repo_name("psf/requests") == "requests"
    assert normalize_repo_name("sympy__sympy-20590") == "sympy"
    assert normalize_repo_name("sympy/sympy") == "sympy"

    # 验证训练集中 requests__f2p_super_len 的历史表现可准确加分到未见的 requests__f2p_dict_header_unquote
    arch = ParetoArchive()
    arch.update([
        Individual("wf_A", ObjectiveVector(0.60, 4000.0)),
        Individual("wf_B", ObjectiveVector(0.61, 4050.0)),
    ])
    train_hist = {
        "wf_A": [
            EvaluationResult.model_validate({
                "task_id": "requests__f2p_super_len",
                "workflow_id": "wf_A",
                "resolved": True,
                "test_summary": {"compile_passed": True},
                "token_usage": {"input_tokens": 100, "output_tokens": 50},
            })
        ],
        "wf_B": [
            EvaluationResult.model_validate({
                "task_id": "requests__f2p_super_len",
                "workflow_id": "wf_B",
                "resolved": False,
                "test_summary": {"compile_passed": True},
                "token_usage": {"input_tokens": 100, "output_tokens": 50},
            })
        ],
    }
    sel = WorkflowSelector(arch, eval_history=train_hist)
    picked = sel.select(DefectFeatures("requests__f2p_dict_header_unquote", difficulty=0.5))
    assert picked.individual.workflow_id == "wf_A"


def test_operator_effectiveness_and_heldout_generalization():
    seeds = load_seed_workflows("configs")
    cfg = EngineConfig.for_experiment_group("H", population_size=5, generations=2, seed=21)
    evo_res = EvolutionEngine(MockEvaluator(), TASKS[:6], cfg).run(seeds)

    op_stats = analyze_operator_effectiveness(evo_res)
    assert op_stats  # 至少记录了一类交叉或变异算子的统计
    for stat in op_stats.values():
        assert 0.0 <= stat["dominates_parent_rate"] <= 1.0
        assert 0.0 <= stat["archive_survival_rate"] <= 1.0

    # 构造独立测试集泛化评估（验证训练/测试重叠检测 + 四策略对比）
    with pytest.raises(ValueError, match="数据泄漏"):
        evaluate_heldout_generalization(
            evo_res.archive,
            MockEvaluator(),
            [DefectFeatures(TASKS[0], difficulty=0.2)],
            train_eval_history=evo_res.eval_cache,
        )

    heldout = [
        DefectFeatures(
            task_id="requests__f2p_heldout_easy",
            issue_text="Traceback (most recent call last): ValueError in utils.py",
            token_budget=4500.0,
        ),
        DefectFeatures(
            task_id="sympy__f2p_heldout_hard",
            issue_text="Complex cross-module symbolic failure across a.py b.py c.py d.py without stack trace",
            difficulty=0.95,
        ),
    ]
    gen_report = evaluate_heldout_generalization(
        evo_res.archive,
        MockEvaluator(),
        heldout,
        train_eval_history=evo_res.eval_cache,
        include_single_agent_baseline=True,
    )
    assert gen_report["num_heldout_tasks"] == 2
    policies = gen_report["policies"]
    assert set(policies.keys()) == {
        "adaptive_selector",
        "static_best_accuracy",
        "static_best_efficiency",
        "static_best_scalar",
        "group_A_single_agent",
    }
    # 自适应选流应比全程死用最高开销模型更省 Token
    assert policies["adaptive_selector"]["avg_tokens"] <= policies["static_best_accuracy"]["avg_tokens"]


def test_meta_llm_prompt_rewriter_sanitizes_and_tracks_tokens():
    class FakeMetaClient:
        def __init__(self):
            self.calls = 0

        def chat(self, messages, max_tokens=128):
            self.calls += 1
            # 故意在 LLM 返回中混入敏感路径与测试函数名，验证双重脱敏防泄漏
            return {
                "content": "Check edge types before mutating astropy/modeling/separable.py in test_separability on astropy__astropy-12907.",
                "input_tokens": 85,
                "output_tokens": 25,
            }

    wf = build_sample_workflow()
    fake_client = FakeMetaClient()
    rewriter = LLMPromptRewriter(fake_client)
    mutator = FeedbackMutator(rng=random.Random(0), prompt_rewriter=rewriter)

    ev = FailureEvidence(
        evidence_id="ev_meta",
        stage="unit_test",
        category="assertion_failure",
        message="AssertionError",
    )
    fb = MutationFeedback(
        workflow_id=wf.workflow_id,
        trigger_evidence_id="ev_meta",
        target_candidates=["fix_1"],
        mutation_type_candidates=["modify_prompt"],
        rationale="failed test_separability in src/requests/utils.py",
        confidence=0.9,
    )
    out = mutator.mutate(wf, fb, ev)
    assert out.applied is not None and out.applied.mutation_type == MutationType.MODIFY_PROMPT
    prompt = next(n for n in out.workflow.nodes if n.agent_id == "fix_1").prompt_template
    assert "[meta-llm]" in prompt
    assert "separable.py" not in prompt
    assert "test_separability" not in prompt
    assert "astropy__astropy-12907" not in prompt
    assert mutator.meta_tokens_used == 110

    # 验证重复返回同一句时自动降级到确定性 tier 1，不会死循环
    out2 = mutator.mutate(out.workflow, fb.model_copy(update={"workflow_id": out.workflow.workflow_id}), ev)
    prompt2 = next(n for n in out2.workflow.nodes if n.agent_id == "fix_1").prompt_template
    assert "[tier 1]" in prompt2

    # 验证 Single-Agent 基线工作流结构合法
    sa_wf = build_single_agent_baseline_workflow()
    assert len(sa_wf.nodes) == 1 and sa_wf.edges == []
