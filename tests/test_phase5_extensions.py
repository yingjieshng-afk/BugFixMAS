from __future__ import annotations

from pathlib import Path

import pytest

from scripts.run_phase5_experiments import (
    HETERO_MODEL_MAP,
    HETERO_MODEL_POOL,
    build_flagship_max_workflow,
    build_single_agent_workflow,
)
from src.dataset.f2p_patch_evaluator import (
    CROSS_REPO_F2P_TASK_IDS,
    DEFAULT_F2P_TASKS,
    EXTENDED_STRATIFIED_24_TASKS,
    F2PPatchEvaluator,
    SWEBENCH_HISTORICAL_TASKS,
)
from src.dataset.swebench_historical_tasks import (
    GENERALIZATION_TEST_10_IDS,
    GENERALIZATION_TRAIN_10_IDS,
    SWEBENCH_GOLD_PATCHES,
    SWEBENCH_HIST_HOLDOUT_10_IDS,
    SWEBENCH_HISTORICAL_10_IDS,
    SWEBENCH_HISTORICAL_20_IDS,
)
from src.dataset.stratified_scale_tasks import (
    EXTENDED_STRATIFIED_24_IDS,
    STRATIFIED_HOLDOUT_24_IDS,
    STRATIFIED_TRAIN_40_IDS,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evolution.operators import find_swappable_pairs
from src.interfaces.schema import WorkflowConfig


def test_64_task_catalog_and_disjoint_stratified_generalization_splits() -> None:
    f2p = F2PPatchEvaluator()
    assert len(DEFAULT_F2P_TASKS) == 20
    assert len(EXTENDED_STRATIFIED_24_TASKS) == 24
    assert len(SWEBENCH_HISTORICAL_TASKS) == 20
    assert len(f2p.tasks) == 64
    assert len(SWEBENCH_HISTORICAL_10_IDS) == 10
    assert len(SWEBENCH_HIST_HOLDOUT_10_IDS) == 10
    assert len(SWEBENCH_HISTORICAL_20_IDS) == 20
    assert set(SWEBENCH_HISTORICAL_10_IDS).isdisjoint(SWEBENCH_HIST_HOLDOUT_10_IDS)

    # 验证 64 题大规模分层切分 (Train-40 vs Unseen Holdout-24) 严格零交集且全覆盖 4 仓库
    assert len(STRATIFIED_TRAIN_40_IDS) == 40
    assert len(STRATIFIED_HOLDOUT_24_IDS) == 24
    assert set(STRATIFIED_TRAIN_40_IDS).isdisjoint(STRATIFIED_HOLDOUT_24_IDS)
    assert set(STRATIFIED_TRAIN_40_IDS) | set(STRATIFIED_HOLDOUT_24_IDS) == set(f2p.tasks.keys())
    assert set(SWEBENCH_HIST_HOLDOUT_10_IDS).issubset(STRATIFIED_HOLDOUT_24_IDS)
    for big_split in (STRATIFIED_TRAIN_40_IDS, STRATIFIED_HOLDOUT_24_IDS):
        assert {f2p.tasks[tid].repo_name for tid in big_split} == {"requests", "sympy", "sqlfluff", "astropy"}
        assert sum(1 for tid in big_split if f2p.tasks[tid].extra_relpaths) >= 3

    assert len(GENERALIZATION_TRAIN_10_IDS) == 10
    assert len(GENERALIZATION_TEST_10_IDS) == 10
    assert set(GENERALIZATION_TRAIN_10_IDS).isdisjoint(GENERALIZATION_TEST_10_IDS)
    assert set(GENERALIZATION_TRAIN_10_IDS) | set(GENERALIZATION_TEST_10_IDS) == set(CROSS_REPO_F2P_TASK_IDS)

    # 验证每个切分均覆盖全部 4 个仓库且包含多文件协同任务
    for split_ids in (GENERALIZATION_TRAIN_10_IDS, GENERALIZATION_TEST_10_IDS):
        repos = {f2p.tasks[tid].repo_name for tid in split_ids}
        assert repos == {"requests", "sympy", "sqlfluff", "astropy"}
        assert sum(1 for tid in split_ids if f2p.tasks[tid].extra_relpaths) == 2


def test_historical_swebench_specs_have_valid_40char_base_commits_and_gold_patches() -> None:
    assert len(SWEBENCH_HISTORICAL_20_IDS) == 20
    for tid in SWEBENCH_HISTORICAL_20_IDS:
        spec = SWEBENCH_HISTORICAL_TASKS[tid]
        assert len(spec.base_commit) == 40
        assert spec.bug_patch == ""
        assert "diff --git" in spec.test_patch
        assert tid in SWEBENCH_GOLD_PATCHES and "diff --git" in SWEBENCH_GOLD_PATCHES[tid]


def test_single_agent_and_flagship_workflows_validate_and_crossover() -> None:
    single = build_single_agent_workflow()
    flagship = build_flagship_max_workflow()
    baseline = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")

    WorkflowConfig.model_validate(single.model_dump())
    WorkflowConfig.model_validate(flagship.model_dump())
    assert len(single.nodes) == 1
    assert flagship.nodes[1].model_id in HETERO_MODEL_POOL
    # 验证单智能体基线与 4 阶段/旗舰流满足里氏替换端口契约可双向交叉
    assert len(find_swappable_pairs(single, baseline)) >= 1
    assert len(find_swappable_pairs(flagship, baseline)) == 2


def test_model_map_propagated_to_evaluator() -> None:
    f2p = F2PPatchEvaluator()
    ev = MultiAgentDAGEvaluator(f2p_evaluator=f2p, model_map=HETERO_MODEL_MAP)
    assert ev.model_map == HETERO_MODEL_MAP


def test_historical_base_commit_f2p_closed_loop_single_task() -> None:
    f2p = F2PPatchEvaluator()
    if not (f2p.repos_dir / "sympy").exists():
        pytest.skip("local sympy repo not present")

    tid = "sympy__sympy-23262"
    res_empty, diag_empty = f2p.evaluate_patch(tid, "", workflow_id="unit_empty")
    assert diag_empty["precheck_failed"] is True
    assert res_empty.resolved is False

    res_gold, diag_gold = f2p.evaluate_patch(tid, SWEBENCH_GOLD_PATCHES[tid], workflow_id="unit_gold")
    assert res_gold.resolved is True
    assert diag_gold["stage"] == "resolved"


def test_learned_workflow_selector_routes_by_repo_and_complexity_zero_leakage() -> None:
    from src.evolution.archive import ParetoArchive
    from src.evolution.generalization import evaluate_heldout_generalization
    from src.evolution.nsga2 import Individual, ObjectiveVector
    from src.evolution.selector import DefectFeatures, LearnedWorkflowSelector
    from src.interfaces.schema import EvaluationResult, TestSummary, TokenUsage

    wf_cheap = build_single_agent_workflow()
    wf_strong = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")
    arch = ParetoArchive()
    arch.update(
        [
            Individual(wf_cheap.workflow_id, ObjectiveVector(0.5, 1200.0), payload=wf_cheap),
            Individual(wf_strong.workflow_id, ObjectiveVector(0.9, 3600.0), payload=wf_strong),
        ]
    )

    def _ev(wf_id: str, tid: str, ok: bool, tok: int) -> EvaluationResult:
        return EvaluationResult(
            task_id=tid,
            workflow_id=wf_id,
            resolved=ok,
            test_summary=TestSummary(compile_passed=True, unit_tests_passed=int(ok), unit_tests_failed=int(not ok)),
            token_usage=TokenUsage(input_tokens=tok, output_tokens=100),
        )

    # 训练集：cheap 在 requests 上全对、在 sympy 历史难题上全挂；strong 两者皆高
    train_feats = {
        "requests__f2p_tr1": DefectFeatures("requests__f2p_tr1", "small helper bug", repo="requests", suspected_files=["a.py"], target_loc=80),
        "requests__f2p_tr2": DefectFeatures("requests__f2p_tr2", "small cookie bug", repo="requests", suspected_files=["b.py"], target_loc=90),
        "sympy__sympy-10001": DefectFeatures("sympy__sympy-10001", "Traceback (most recent call last): PolynomialError in Mod.eval", repo="sympy", suspected_files=["m.py"], target_loc=1100),
        "sympy__sympy-10002": DefectFeatures("sympy__sympy-10002", "Traceback (most recent call last): TypeError in LatexPrinter", repo="sympy", suspected_files=["l.py"], target_loc=1200),
    }
    train_hist = {
        wf_cheap.workflow_id: [
            _ev(wf_cheap.workflow_id, "requests__f2p_tr1", True, 1100),
            _ev(wf_cheap.workflow_id, "requests__f2p_tr2", True, 1200),
            _ev(wf_cheap.workflow_id, "sympy__sympy-10001", False, 1300),
            _ev(wf_cheap.workflow_id, "sympy__sympy-10002", False, 1200),
        ],
        wf_strong.workflow_id: [
            _ev(wf_strong.workflow_id, "requests__f2p_tr1", True, 3500),
            _ev(wf_strong.workflow_id, "requests__f2p_tr2", True, 3600),
            _ev(wf_strong.workflow_id, "sympy__sympy-10001", True, 3800),
            _ev(wf_strong.workflow_id, "sympy__sympy-10002", True, 3700),
        ],
    }

    sel = LearnedWorkflowSelector(arch, eval_history=train_hist, train_features=train_feats, cost_lambda=0.15)
    pick_easy = sel.select(DefectFeatures("requests__f2p_te1", "minor header bug", repo="requests", suspected_files=["h.py"], target_loc=85))
    pick_hard = sel.select(DefectFeatures("sympy__sympy-29999", "Traceback (most recent call last): ValueError in eval", repo="sympy", suspected_files=["e.py"], target_loc=1150))
    assert pick_easy.individual.workflow_id == wf_cheap.workflow_id
    assert pick_hard.individual.workflow_id == wf_strong.workflow_id

    # 校验 train_features 与 heldout_features 重叠时严格报错防泄漏
    class _DummyEval:
        def evaluate(self, wf, tids):
            return [_ev(wf.workflow_id, t, True, 1000) for t in tids]

    with pytest.raises(ValueError, match="数据泄漏"):
        evaluate_heldout_generalization(
            arch,
            _DummyEval(),
            [train_feats["requests__f2p_tr1"]],
            train_eval_history=train_hist,
            train_features=train_feats,
            include_learned_selector=True,
        )


def test_nonparametric_stats_and_feedback_deleaking_and_python_fallback() -> None:
    from src.evaluation.feedback_provider import AttributedFeedbackProvider
    from src.evolution.metrics import (
        cliffs_delta,
        mcnemar_exact_test,
        summarize_multiseed_metric,
        wilcoxon_signed_rank_test,
    )
    from src.evolution.operators import sanitize_feedback_rationale
    from src.interfaces.schema import EvaluationResult, FailureEvidence, TestSummary, TokenUsage

    # 1. 非参数检验正确性
    s = summarize_multiseed_metric([0.50, 0.60, 0.70])
    assert s["n"] == 3 and s["mean"] == 0.6 and s["std"] == 0.1
    cd = cliffs_delta([0.70, 0.72, 0.75], [0.40, 0.45, 0.48])
    assert cd["delta"] == 1.0 and cd["magnitude"] == "large"
    w = wilcoxon_signed_rank_test([0.7, 0.8, 0.9, 0.85, 0.75, 0.88], [0.4, 0.5, 0.55, 0.5, 0.45, 0.52])
    assert w["p_value"] < 0.05 and w["method"] == "exact"
    mc = mcnemar_exact_test([True] * 10, [True] * 2 + [False] * 8)
    assert mc["n10_a_only"] == 8 and mc["n01_b_only"] == 0 and mc["p_value"] < 0.01

    # 2. 反馈脱敏 & unit_test 动作空间补齐 change_model
    cleaned = sanitize_feedback_rationale("测试失败(lt' is not defined === short test summary === line 107)")
    assert "short test summary" not in cleaned and "line 107" not in cleaned
    wf = build_single_agent_workflow()
    ev = FailureEvidence(
        evidence_id="ev_u1",
        stage="unit_test",
        category="test_failed",
        message="NameError: name 'lt' is not defined === short test summary ===",
    )
    res = EvaluationResult(
        task_id="sympy__sympy-99999",
        workflow_id=wf.workflow_id,
        resolved=False,
        test_summary=TestSummary(compile_passed=True, unit_tests_passed=0, unit_tests_failed=1),
        token_usage=TokenUsage(input_tokens=100, output_tokens=50),
        failure_evidence=[ev],
    )
    items = AttributedFeedbackProvider().generate(wf, [res])
    assert items
    fb, _ = items[0]
    assert "lt" not in fb.rationale and "short test summary" not in fb.rationale
    assert "change_model" in fb.mutation_type_candidates
    assert fb.mutation_type_candidates[0] == "adjust_budget"  # single_agent max_tokens=1024 触发扩容优先

    # 3. 跨机不存在 python_executable 时平滑回退，不抛 FileNotFoundError
    f2p = F2PPatchEvaluator()
    if (f2p.repos_dir / "requests").exists():
        py = f2p._resolve_python_executable(
            f2p.repos_dir / "requests",
            "requests",
            python_executable="/nonexistent_machine_path/bin/python",
        )
        assert Path(py).exists()
