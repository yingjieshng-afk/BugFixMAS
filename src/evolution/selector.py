"""自适应工作流选择器（任务 A7）

根据新缺陷的特征，从 ParetoArchive 中挑选最合适的工作流：
1. 硬约束：Token 预算、最低修复成功率
2. 难度估计 → 偏好权重 α ∈ [0,1]（越难越偏向成功率，越简单越偏向省 Token）
3. 在 Pareto 前沿上做归一化加权打分；若有同仓库/同类别历史表现则加分
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from src.evolution.archive import ParetoArchive
from src.evolution.nsga2 import Individual
from src.interfaces.schema import EvaluationResult


@dataclass
class DefectFeatures:
    task_id: str
    issue_text: str = ""
    repo: Optional[str] = None                 # 例如 "sympy/sympy"
    suspected_files: List[str] = field(default_factory=list)
    token_budget: Optional[float] = None       # 单题平均 Token 上限
    min_resolved_rate: float = 0.0
    difficulty: Optional[float] = None         # 外部给定难度 [0,1]，为空时自动估计


@dataclass
class SelectionResult:
    individual: Individual
    score: float
    alpha: float
    reason: str
    ranking: List[Tuple[str, float]] = field(default_factory=list)


_TRACEBACK = re.compile(r"Traceback \(most recent call last\)|Error:|Exception", re.I)
_FILE_REF = re.compile(r"[\w/]+\.py\b")


def estimate_difficulty(features: DefectFeatures) -> float:
    """启发式难度估计：描述长度、涉及文件数、是否缺少报错栈"""
    if features.difficulty is not None:
        return min(1.0, max(0.0, features.difficulty))
    text = features.issue_text or ""
    files = set(features.suspected_files) | set(_FILE_REF.findall(text))
    length_score = min(len(text) / 3000.0, 1.0)
    file_score = min(max(len(files) - 1, 0) / 4.0, 1.0)
    no_trace = 0.0 if _TRACEBACK.search(text) else 1.0   # 没有报错栈 → 定位更难
    return round(0.4 * length_score + 0.35 * file_score + 0.25 * no_trace, 4)


def normalize_repo_name(raw: str) -> str:
    """统一归一化不同格式的仓库名/任务 ID，确保同仓库历史表现加分准确命中：

    - SWE-bench 实例 ID: "sympy__sympy-12345" -> "sympy"
    - 本地 F2P 任务 ID:  "requests__f2p_super_len" -> "requests"
    - Owner/Repo 格式:   "psf/requests" 或 "sympy/sympy" -> "requests" / "sympy"
    - 任务路径变体:      "requests/f2p_super_len" -> "requests"
    """
    s = (raw or "").strip().lower()
    if not s:
        return ""
    if "__" in s:
        return s.split("__", 1)[0]
    if "/" in s:
        parts = [p for p in s.split("/") if p]
        if not parts:
            return ""
        if parts[-1].startswith(("f2p_", "bug_", "fix_")):
            return parts[0]
        return parts[-1]
    return s.split("-", 1)[0]


def _repo_of(task_id: str) -> str:
    return normalize_repo_name(task_id)


class WorkflowSelector:
    def __init__(
        self,
        archive: ParetoArchive,
        eval_history: Optional[Dict[str, Sequence[EvaluationResult]]] = None,
        repo_bonus: float = 0.15,
    ) -> None:
        self.archive = archive
        self.repo_bonus = repo_bonus
        # workflow_id -> repo -> (resolved, total)
        self._repo_stats: Dict[str, Dict[str, Tuple[int, int]]] = {}
        for wf_id, results in (eval_history or {}).items():
            stats: Dict[str, Tuple[int, int]] = {}
            for r in results:
                repo = _repo_of(r.task_id)
                ok, tot = stats.get(repo, (0, 0))
                stats[repo] = (ok + int(r.resolved), tot + 1)
            self._repo_stats[wf_id] = stats

    def select(self, features: DefectFeatures) -> SelectionResult:
        members = self.archive.members
        if not members:
            raise ValueError("Pareto 档案为空，无法选择工作流")

        feasible = [
            m for m in members
            if (features.token_budget is None or m.objectives.avg_tokens <= features.token_budget)
            and m.objectives.resolved_rate >= features.min_resolved_rate
        ]
        relaxed = not feasible
        if relaxed:  # 约束无法满足时退化：取最省 Token 的方案（预算优先）或最准的方案
            feasible = members

        alpha = estimate_difficulty(features)
        rates = [m.objectives.resolved_rate for m in feasible]
        tokens = [m.objectives.avg_tokens for m in feasible]
        r_lo, r_hi = min(rates), max(rates)
        t_lo, t_hi = min(tokens), max(tokens)
        repo = normalize_repo_name(features.repo) if features.repo else _repo_of(features.task_id)

        ranking: List[Tuple[Individual, float]] = []
        for m in feasible:
            nr = 1.0 if r_hi == r_lo else (m.objectives.resolved_rate - r_lo) / (r_hi - r_lo)
            nt = 0.0 if t_hi == t_lo else (m.objectives.avg_tokens - t_lo) / (t_hi - t_lo)
            score = alpha * nr - (1 - alpha) * nt
            ok, tot = self._repo_stats.get(m.workflow_id, {}).get(repo, (0, 0))
            if tot:
                score += self.repo_bonus * (ok / tot)
            ranking.append((m, score))
        ranking.sort(key=lambda x: (-x[1], x[0].objectives.avg_tokens))

        best, best_score = ranking[0]
        reason = (
            f"difficulty α={alpha:.2f}; rate={best.objectives.resolved_rate:.2f}, "
            f"tokens={best.objectives.avg_tokens:.0f}"
            + ("; 约束不可满足，已放宽" if relaxed else "")
        )
        return SelectionResult(
            individual=best, score=best_score, alpha=alpha, reason=reason,
            ranking=[(m.workflow_id, round(s, 4)) for m, s in ranking],
        )
