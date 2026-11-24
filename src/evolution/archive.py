from __future__ import annotations

import json
from pathlib import Path
from typing import List, Optional

from src.evolution.nsga2 import (
    Individual,
    ObjectiveVector,
    assign_crowding_distance,
    dominates,
)


class ParetoArchive:
    """外部 Pareto 非支配档案（名人堂）：保存进化全周期的 Rank-0 最优工作流集合"""

    def __init__(self, max_size: int = 30, eps: float = 1e-9) -> None:
        self.max_size = max_size
        self.eps = eps
        self._members: List[Individual] = []

    @property
    def members(self) -> List[Individual]:
        """按修复成功率与细粒度进展从高到低排序返回当前档案成员"""
        return sorted(
            self._members,
            key=lambda ind: (
                -ind.objectives.resolved_rate,
                -ind.objectives.progress_score,
                ind.objectives.avg_tokens,
            ),
        )

    def __len__(self) -> int:
        return len(self._members)

    def _is_duplicate(self, candidate: Individual, existing: Individual) -> bool:
        """判断两个方案是否在 ID 或目标值上重复"""
        if candidate.workflow_id == existing.workflow_id:
            return True
        same_rate = abs(candidate.objectives.resolved_rate - existing.objectives.resolved_rate) <= self.eps
        same_prog = abs(candidate.objectives.progress_score - existing.objectives.progress_score) <= self.eps
        same_tokens = abs(candidate.objectives.avg_tokens - existing.objectives.avg_tokens) <= self.eps
        return same_rate and same_prog and same_tokens

    def update(self, candidates: List[Individual]) -> int:
        """
        将一批新个体合入档案，过滤被支配解与重复解，超容时按拥挤距离裁剪。
        返回本次新进入档案的个体数量。
        """
        old_ids = {m.workflow_id for m in self._members}
        pool: List[Individual] = list(self._members)

        for cand in candidates:
            if not any(self._is_duplicate(cand, exist) for exist in pool):
                pool.append(cand)

        # 筛选所有互不被支配的个体（全局 Rank 0）
        non_dominated: List[Individual] = []
        for i, ind_i in enumerate(pool):
            is_dominated = False
            for j, ind_j in enumerate(pool):
                if i != j and dominates(ind_j, ind_i):
                    is_dominated = True
                    break
            if not is_dominated:
                ind_i.rank = 0
                non_dominated.append(ind_i)

        # 若前沿解数量超过容量上限，按拥挤距离保留多样性最好的 max_size 个
        if len(non_dominated) > self.max_size:
            assign_crowding_distance(non_dominated)
            non_dominated.sort(key=lambda ind: ind.crowding_distance, reverse=True)
            non_dominated = non_dominated[: self.max_size]

        assign_crowding_distance(non_dominated)
        self._members = non_dominated

        new_ids = {m.workflow_id for m in self._members}
        return len(new_ids - old_ids)

    def get_best_by_accuracy(self) -> Optional[Individual]:
        """获取档案中修复成功率最高的方案（平局按细粒度进展与低 Token 决胜）"""
        if not self._members:
            return None
        return max(
            self._members,
            key=lambda ind: (
                ind.objectives.resolved_rate,
                ind.objectives.progress_score,
                -ind.objectives.avg_tokens,
            ),
        )

    def get_best_by_efficiency(self) -> Optional[Individual]:
        """在满足最低成功率门槛的前提下，获取最省 Token 的方案"""
        if not self._members:
            return None
        return min(
            self._members,
            key=lambda ind: (
                ind.objectives.avg_tokens,
                -ind.objectives.resolved_rate,
                -ind.objectives.progress_score,
            ),
        )

    def save_json(self, path: str | Path) -> None:
        """将当前 Pareto 前沿指标导出为 JSON 供画图与实验分析"""
        records = [
            {
                "workflow_id": ind.workflow_id,
                "resolved_rate": ind.objectives.resolved_rate,
                "progress_score": round(ind.objectives.progress_score, 4),
                "avg_tokens": ind.objectives.avg_tokens,
                "crowding_distance": (
                    None if ind.crowding_distance == float("inf") else ind.crowding_distance
                ),
            }
            for ind in self.members
        ]
        Path(path).write_text(
            json.dumps(records, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
