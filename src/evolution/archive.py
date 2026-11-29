from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

from src.evolution.nsga2 import (
    Individual,
    ObjectiveVector,
    assign_crowding_distance,
    dominates,
)


class ParetoArchive:
    """外部 Pareto 非支配档案（名人堂）：保存进化全周期的 Rank-0 最优工作流集合 + 可选高难子集 Niche 专才槽位"""

    def __init__(self, max_size: int = 30, eps: float = 1e-9, niche_slots: int = 0) -> None:
        self.max_size = max_size
        self.eps = eps
        self.niche_slots = max(0, int(niche_slots))
        self._members: List[Individual] = []
        self._niche_scores: Dict[str, Tuple[float, float]] = {}

    @property
    def members(self) -> List[Individual]:
        """按修复成功率与细粒度进展从高到低排序返回当前档案成员"""
        return sorted(
            self._members,
            key=lambda ind: (
                -ind.objectives.resolved_rate,
                -ind.objectives.progress_score,
                ind.objectives.effective_cost(),
            ),
        )

    def __len__(self) -> int:
        return len(self._members)

    def get_niche_score(self, workflow_id: str) -> Optional[Tuple[float, float]]:
        return self._niche_scores.get(workflow_id)

    def _is_duplicate(self, candidate: Individual, existing: Individual) -> bool:
        """判断两个方案是否在 ID 或目标值上重复"""
        if candidate.workflow_id == existing.workflow_id:
            return True
        same_rate = abs(candidate.objectives.resolved_rate - existing.objectives.resolved_rate) <= self.eps
        same_prog = abs(candidate.objectives.progress_score - existing.objectives.progress_score) <= self.eps
        same_tokens = abs(candidate.objectives.effective_cost() - existing.objectives.effective_cost()) <= self.eps
        if not (same_rate and same_prog and same_tokens):
            return False
        if self.niche_slots > 0:
            nc = candidate.niche_objectives or self._niche_scores.get(candidate.workflow_id)
            ne = existing.niche_objectives or self._niche_scores.get(existing.workflow_id)
            if nc is not None and ne is not None:
                if abs(nc[0] - ne[0]) > self.eps or abs(nc[1] - ne[1]) > self.eps:
                    return False
        return True

    def _select_hard_niche_specialists(
        self,
        pool: List[Individual],
        global_ids: set[str],
    ) -> List[Individual]:
        """从高难子集 (hard_resolved_rate ↑, hard_cost ↓) 的 Rank-0 非支配前沿中保底挑选专才个体。"""
        if self.niche_slots <= 0:
            return []
        scored: List[Tuple[Individual, float, float]] = []
        for ind in pool:
            ns = ind.niche_objectives or self._niche_scores.get(ind.workflow_id)
            if ns is None:
                continue
            h_rate, h_cost = float(ns[0]), float(ns[1])
            if h_rate <= 0.0:
                continue
            ind.niche_objectives = (h_rate, h_cost)
            scored.append((ind, h_rate, h_cost))
        if not scored:
            return []

        # 计算整个候选池在高难子集上的真实 Rank-0 非支配集（若某全局前沿解已在高难子集上支配某重型解，则不保底冗余被支配解）
        hard_rank0: List[Tuple[Individual, float, float]] = []
        for i, (ind_i, r_i, c_i) in enumerate(scored):
            dom = False
            for j, (_, r_j, c_j) in enumerate(scored):
                if i == j:
                    continue
                if (r_j >= r_i - self.eps and c_j <= c_i + self.eps) and (
                    r_j > r_i + self.eps or c_j < c_i - self.eps
                ):
                    dom = True
                    break
            if not dom:
                hard_rank0.append((ind_i, r_i, c_i))

        rescued = [
            (ind, r, c)
            for ind, r, c in hard_rank0
            if ind.workflow_id not in global_ids
        ]
        rescued.sort(key=lambda item: (-item[1], item[2], -item[0].objectives.resolved_rate))
        chosen: List[Individual] = []
        seen_niche_pts: List[Tuple[float, float]] = [
            (r, c) for ind, r, c in hard_rank0 if ind.workflow_id in global_ids
        ]
        for ind, r, c in rescued:
            if any(abs(r - pr) <= self.eps and abs(c - pc) <= self.eps for pr, pc in seen_niche_pts):
                continue
            ind.is_niche_specialist = True
            chosen.append(ind)
            seen_niche_pts.append((r, c))
            if len(chosen) >= self.niche_slots:
                break
        return chosen

    def update(
        self,
        candidates: List[Individual],
        niche_metrics: Optional[Mapping[str, Tuple[float, float]]] = None,
    ) -> int:
        """
        将一批新个体合入档案，过滤被支配解与重复解，超容时按拥挤距离裁剪。
        当 niche_slots > 0 时，额外保底保留高难子集 Rank-0 的多阶段专才工作流。
        返回本次新进入档案的个体数量。
        """
        if niche_metrics:
            for wid, tup in niche_metrics.items():
                self._niche_scores[str(wid)] = (float(tup[0]), float(tup[1]))
        for cand in candidates:
            if cand.niche_objectives is not None:
                self._niche_scores[cand.workflow_id] = (
                    float(cand.niche_objectives[0]),
                    float(cand.niche_objectives[1]),
                )

        old_ids = {m.workflow_id for m in self._members}
        pool: List[Individual] = list(self._members)

        for cand in candidates:
            if not any(self._is_duplicate(cand, exist) for exist in pool):
                pool.append(cand)

        # 筛选所有互不被支配的个体（全局 Rank 0）
        non_dominated: List[Individual] = []
        for i, ind_i in enumerate(pool):
            ind_i.is_niche_specialist = False
            is_dominated = False
            for j, ind_j in enumerate(pool):
                if i != j and dominates(ind_j, ind_i):
                    is_dominated = True
                    break
            if not is_dominated:
                ind_i.rank = 0
                non_dominated.append(ind_i)

        global_ids = {m.workflow_id for m in non_dominated}
        specialists = self._select_hard_niche_specialists(pool, global_ids)

        global_cap = max(1, self.max_size - len(specialists)) if specialists else self.max_size
        if len(non_dominated) > global_cap:
            assign_crowding_distance(non_dominated)
            non_dominated.sort(key=lambda ind: ind.crowding_distance, reverse=True)
            non_dominated = non_dominated[:global_cap]

        assign_crowding_distance(non_dominated)
        self._members = non_dominated + specialists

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
