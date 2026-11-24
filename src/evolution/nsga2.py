from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple


@dataclass
class ObjectiveVector:
    """双目标评价向量（保留原始语义，不提前合并成单一标量）"""
    resolved_rate: float   # 目标 1：修复成功率 [0.0, 1.0]，最大化
    avg_tokens: float      # 目标 2：平均执行 Token 消耗，最小化

    def as_minimization_tuple(self) -> Tuple[float, float]:
        """统一转化为最小化目标元组: (-resolved_rate, avg_tokens)"""
        return (-self.resolved_rate, self.avg_tokens)


@dataclass
class Individual:
    """NSGA-II 种群个体包装器"""
    workflow_id: str
    objectives: ObjectiveVector
    payload: Optional[object] = None  # 可挂载 WorkflowConfig 对象
    rank: int = field(default=0)
    crowding_distance: float = field(default=0.0)


def dominates(ind_a: Individual, ind_b: Individual) -> bool:
    """
    Pareto 支配判断：当且仅当 ind_a 在所有目标上不差于 ind_b，
    且至少在一个目标上严格优于 ind_b 时返回 True。
    """
    obj_a = ind_a.objectives.as_minimization_tuple()
    obj_b = ind_b.objectives.as_minimization_tuple()

    not_worse_in_all = all(a <= b for a, b in zip(obj_a, obj_b))
    strictly_better_in_one = any(a < b for a, b in zip(obj_a, obj_b))
    return not_worse_in_all and strictly_better_in_one


def fast_non_dominated_sort(population: Sequence[Individual]) -> List[List[Individual]]:
    """
    快速非支配排序 (Deb et al., 2002)。
    返回按 Pareto 等级排序的前沿列表 [F_0, F_1, ...]，并原地更新每个个体的 rank。
    """
    n = len(population)
    if n == 0:
        return []

    domination_sets: List[List[int]] = [[] for _ in range(n)]
    domination_counts: List[int] = [0] * n
    fronts_indices: List[List[int]] = [[]]

    for p in range(n):
        for q in range(n):
            if p == q:
                continue
            if dominates(population[p], population[q]):
                domination_sets[p].append(q)
            elif dominates(population[q], population[p]):
                domination_counts[p] += 1

        if domination_counts[p] == 0:
            population[p].rank = 0
            fronts_indices[0].append(p)

    i = 0
    while fronts_indices[i]:
        next_front: List[int] = []
        for p in fronts_indices[i]:
            for q in domination_sets[p]:
                domination_counts[q] -= 1
                if domination_counts[q] == 0:
                    population[q].rank = i + 1
                    next_front.append(q)
        i += 1
        fronts_indices.append(next_front)

    return [[population[idx] for idx in front] for front in fronts_indices if front]


def assign_crowding_distance(front: Sequence[Individual]) -> None:
    """
    计算同一 Pareto 前沿内所有个体的拥挤距离，并原地更新 crowding_distance。
    """
    size = len(front)
    if size == 0:
        return
    if size <= 2:
        for ind in front:
            ind.crowding_distance = math.inf
        return

    for ind in front:
        ind.crowding_distance = 0.0

    num_objectives = 2
    for m in range(num_objectives):
        sorted_front = sorted(
            front,
            key=lambda ind: ind.objectives.as_minimization_tuple()[m],
        )
        sorted_front[0].crowding_distance = math.inf
        sorted_front[-1].crowding_distance = math.inf

        f_min = sorted_front[0].objectives.as_minimization_tuple()[m]
        f_max = sorted_front[-1].objectives.as_minimization_tuple()[m]
        span = f_max - f_min

        # 边界保护：若该前沿在当前目标上所有解数值相同，跳过除法避免除以零
        if span == 0.0:
            continue

        for idx in range(1, size - 1):
            if math.isinf(sorted_front[idx].crowding_distance):
                continue
            prev_val = sorted_front[idx - 1].objectives.as_minimization_tuple()[m]
            next_val = sorted_front[idx + 1].objectives.as_minimization_tuple()[m]
            sorted_front[idx].crowding_distance += (next_val - prev_val) / span


def crowded_comparison_key(ind: Individual) -> Tuple[int, float]:
    """拥挤度比较算子排序键：rank 越小越优；同 rank 时 crowding_distance 越大越优"""
    return (ind.rank, -ind.crowding_distance)


def crowded_tournament_select(
    population: Sequence[Individual],
    num_parents: int,
    rng: Optional[random.Random] = None,
) -> List[Individual]:
    """
    二元锦标赛父代选择（需先完成非支配排序与拥挤距离赋值）。
    """
    if not population:
        raise ValueError("种群为空，无法执行父代选择")
    rng = rng or random.Random()
    selected: List[Individual] = []

    for _ in range(num_parents):
        cand_a, cand_b = rng.sample(population, 2) if len(population) >= 2 else (population[0], population[0])
        winner = cand_a if crowded_comparison_key(cand_a) <= crowded_comparison_key(cand_b) else cand_b
        selected.append(winner)

    return selected


def environmental_selection(
    combined_population: Sequence[Individual],
    target_size: int,
) -> List[Individual]:
    """
    NSGA-II 精英环境选择：
    合并父代与子代后，按 Pareto 层级依次纳入；临界层按拥挤距离从大到小截断。
    """
    if target_size <= 0:
        return []
    fronts = fast_non_dominated_sort(combined_population)
    next_generation: List[Individual] = []

    for front in fronts:
        assign_crowding_distance(front)
        if len(next_generation) + len(front) <= target_size:
            next_generation.extend(front)
        else:
            remaining = target_size - len(next_generation)
            sorted_by_crowd = sorted(front, key=crowded_comparison_key)
            next_generation.extend(sorted_by_crowd[:remaining])
            break

    return next_generation
