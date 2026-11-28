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
