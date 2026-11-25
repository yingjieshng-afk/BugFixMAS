import math
import random
from pathlib import Path

import pytest

from src.evolution.engine import EngineConfig, EvolutionEngine, load_seed_workflows
from src.evolution.metrics import (
    compute_hypervolume_2d,
    evaluate_pareto_front,
    render_pareto_front_svg,
    summarize_evolution_run,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.operators import attribute_crossover, find_swappable_pairs, subgraph_crossover
from src.interfaces.schema import ToolPermission, WorkflowConfig
from tests.test_engine_selector import TASKS, MockEvaluator


def test_seed_library_loads_and_supports_bidirectional_subgraph_crossover():
    seeds = load_seed_workflows("configs")
    ids = {s.workflow_id for s in seeds}
    assert {"wf_minimal_2stage", "wf_repair_baseline", "wf_deep_5stage"}.issubset(ids)

    by_id = {s.workflow_id: s for s in seeds}
    minimal, baseline, deep = (
        by_id["wf_minimal_2stage"],
        by_id["wf_repair_baseline"],
        by_id["wf_deep_5stage"],
    )

    # 验证极简 2 阶段流与深度 5 阶段流均可双向交换定位/修复功能子图，产生全新节点规模的合法拓扑
    pairs = find_swappable_pairs(minimal, deep)
    assert len(pairs) == 2
    cx = subgraph_crossover(minimal, deep, rng=random.Random(1))
    assert cx.swapped is not None
    # 2 节点父代移植了 2 节点子图后变为 3 节点混合拓扑（属性交叉永远做不到这一点）
    assert len(cx.child1.nodes) == 3
    assert len(cx.child2.nodes) == 4
    for child in (cx.child1, cx.child2):
        WorkflowConfig.model_validate(child.model_dump())
        assert sum(ToolPermission.WRITE_REPO in n.tool_permissions for n in child.nodes) == 1


def test_attribute_crossover_preserves_parent_topologies():
    seeds = {s.workflow_id: s for s in load_seed_workflows("configs")}
    minimal, deep = seeds["wf_minimal_2stage"], seeds["wf_deep_5stage"]
    cx = attribute_crossover(minimal, deep, rng=random.Random(2))
    assert cx.swapped is not None and cx.swapped[0] == "attr"
    # EvoMAS 属性交叉：子代节点数与边连接必须严格等于各自拓扑父代
    assert [n.agent_id for n in cx.child1.nodes] == [n.agent_id for n in minimal.nodes]
    assert [n.agent_id for n in cx.child2.nodes] == [n.agent_id for n in deep.nodes]
    # 且至少有一个同角色节点的属性发生了跨父代重组
    assert cx.child1.model_dump(exclude={"version", "description"}) != minimal.model_dump(exclude={"version", "description"})


def test_hypervolume_2d_exact_geometry():
    # 参考点 (rate=0.0, max_tokens=10000)，最大面积 = 10000
    # 点 A=(rate=0.5, tokens=2000) 支配 [0.0..0.5] x [2000..10000] = 0.5 * 8000 = 4000
    # 点 B=(rate=0.8, tokens=6000) 新增 [0.5..0.8] x [6000..10000] = 0.3 * 4000 = 1200
    # 被支配点 D=(rate=0.4, tokens=5000) 不应改变超体积 -> 总面积 = 5200，归一化 HV = 0.52
    pts = [
        Individual("A", ObjectiveVector(0.5, 2000.0)),
        Individual("B", ObjectiveVector(0.8, 6000.0)),
        Individual("D", ObjectiveVector(0.4, 5000.0)),
    ]
    hv_norm = compute_hypervolume_2d(pts, ref_resolved_rate=0.0, ref_max_tokens=10000.0, normalize=True)
    hv_raw = compute_hypervolume_2d(pts, ref_resolved_rate=0.0, ref_max_tokens=10000.0, normalize=False)
    assert math.isclose(hv_norm, 0.52, rel_tol=1e-6)
    assert math.isclose(hv_raw, 5200.0, rel_tol=1e-6)

    fm = evaluate_pareto_front(pts, ref_max_tokens=10000.0)
    assert fm.num_solutions == 2
    assert math.isclose(fm.rate_span, 0.3)
    assert math.isclose(fm.token_span, 4000.0)


def test_ablation_groups_run_audit_and_svg_plot(tmp_path: Path):
    seeds = load_seed_workflows("configs")
    group_fronts = {}
    for grp in ("C", "D", "G_rand", "H"):
        cfg = EngineConfig.for_experiment_group(grp, population_size=5, generations=2, seed=11)
        res = EvolutionEngine(MockEvaluator(), TASKS, cfg).run(seeds)
        audit = summarize_evolution_run(res, meta_search_tokens=120 if grp == "H" else 0, ref_max_tokens=30000.0)
        assert audit["token_accounting"]["system_total_tokens"] == (
            audit["token_accounting"]["task_execution_tokens"] + audit["token_accounting"]["meta_search_tokens"]
        )
        assert audit["pareto_front"]["hypervolume"] > 0.0
        if grp == "G_rand":
            # 纯随机变异对照组不应触发 guided_mutation
            assert audit["operator_breakdown"]["guided_mutation"] == 0
        group_fronts[f"Group {grp}"] = res.archive.members

    svg_file = render_pareto_front_svg(group_fronts, tmp_path / "pareto_ablation.svg")
    content = svg_file.read_text(encoding="utf-8")
    assert svg_file.exists() and "<svg" in content and "Group H" in content and "HV=" in content
