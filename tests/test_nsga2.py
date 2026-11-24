import math
import random
from src.evolution.nsga2 import (
    Individual,
    ObjectiveVector,
    assign_crowding_distance,
    crowded_tournament_select,
    dominates,
    environmental_selection,
    fast_non_dominated_sort,
)


def make_ind(wf_id: str, resolved_rate: float, avg_tokens: float) -> Individual:
    return Individual(
        workflow_id=wf_id,
        objectives=ObjectiveVector(resolved_rate=resolved_rate, avg_tokens=avg_tokens),
    )


def test_pareto_dominance():
    # A 成功率更高且 Token 更少 -> 严格支配 B
    a = make_ind("A", 0.60, 4000)
    b = make_ind("B", 0.50, 5000)
    assert dominates(a, b) is True
    assert dominates(b, a) is False

    # C 成功率高但 Token 多 -> 与 A 互不支配
    c = make_ind("C", 0.70, 8000)
    assert dominates(a, c) is False
    assert dominates(c, a) is False

    # 相同目标值互不支配
    a_dup = make_ind("A_dup", 0.60, 4000)
    assert dominates(a, a_dup) is False


def test_fast_non_dominated_sort_2d_fronts():
    pop = [
        make_ind("f0_high_acc", 0.80, 9000),
        make_ind("f0_mid", 0.60, 5000),
        make_ind("f0_low_tok", 0.40, 2000),
        make_ind("f1_1", 0.70, 9500),
        make_ind("f1_2", 0.50, 5500),
        make_ind("f2_1", 0.45, 6000),
    ]
    fronts = fast_non_dominated_sort(pop)
    assert len(fronts) == 3
    assert {ind.workflow_id for ind in fronts[0]} == {"f0_high_acc", "f0_mid", "f0_low_tok"}
    assert {ind.workflow_id for ind in fronts[1]} == {"f1_1", "f1_2"}
    assert {ind.workflow_id for ind in fronts[2]} == {"f2_1"}


def test_crowding_distance_and_duplicate_objectives():
    f0 = [
        make_ind("p1", 0.80, 10000),
        make_ind("p2", 0.60, 6000),
        make_ind("p3", 0.40, 2000),
    ]
    assign_crowding_distance(f0)
    assert math.isinf(f0[0].crowding_distance)
    assert math.isinf(f0[2].crowding_distance)
    assert math.isclose(f0[1].crowding_distance, 2.0)

    # 重复目标样例（验证不会除以零崩溃）
    dup_front = [
        make_ind("d1", 0.50, 4000),
        make_ind("d2", 0.50, 4000),
        make_ind("d3", 0.50, 4000),
    ]
    assign_crowding_distance(dup_front)
    assert dup_front[1].crowding_distance == 0.0


def test_environmental_selection_and_tournament():
    pop = [
        make_ind("f0_1", 0.80, 10000),
        make_ind("f0_2", 0.60, 6000),
        make_ind("f0_3", 0.40, 2000),
        make_ind("f1_1", 0.70, 10500),
        make_ind("f1_2", 0.50, 6500),
    ]
    survivors = environmental_selection(pop, target_size=4)
    assert len(survivors) == 4
    survivor_ids = {ind.workflow_id for ind in survivors}
    assert {"f0_1", "f0_2", "f0_3"}.issubset(survivor_ids)

    parents = crowded_tournament_select(survivors, num_parents=3, rng=random.Random(42))
    assert len(parents) == 3
