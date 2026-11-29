"""自适应工作流选择器（任务 A7）

根据新缺陷的特征，从 ParetoArchive 中挑选最合适的工作流：
1. 硬约束：Token 预算、最低修复成功率
2. 难度估计 → 偏好权重 α ∈ [0,1]（越难越偏向成功率，越简单越偏向省 Token）
3. 在 Pareto 前沿上做归一化加权打分；若有同仓库/同类别历史表现则加分
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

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
    target_loc: Optional[int] = None           # 可选：公开目标文件代码行数（零测试/补丁泄漏）


@dataclass
class SelectionResult:
    individual: Individual
    score: float
    alpha: float
    reason: str
    ranking: List[Tuple[str, float]] = field(default_factory=list)


_TRACEBACK = re.compile(r"Traceback \(most recent call last\)|Error:|Exception", re.I)
_FILE_REF = re.compile(r"[\w/]+\.py\b")
_SYMBOL_CALL = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\s*\(")
_CODE_BLOCK = re.compile(r"```|>>>|\bdef\s+\w+|\bclass\s+\w+|\bassert\s+")


def extract_defect_feature_vector(features: DefectFeatures) -> Tuple[str, Tuple[float, ...]]:
    """提取严格无泄漏的公开静态缺陷特征向量（仅依赖公开问题描述与目标模块规模）。"""
    repo = normalize_repo_name(features.repo) if features.repo else _repo_of(features.task_id)
    text = (features.issue_text or "").strip()
    files = set(features.suspected_files) | set(_FILE_REF.findall(text))
    n_files = max(1, len(files))
    is_multifile = 1.0 if n_files > 1 else 0.0
    file_count_norm = min(n_files, 5) / 5.0
    issue_len_norm = min(len(text), 3000) / 3000.0
    has_traceback = 1.0 if _TRACEBACK.search(text) else 0.0
    has_code_block = 1.0 if _CODE_BLOCK.search(text) else 0.0
    symbol_density = min(len(set(_SYMBOL_CALL.findall(text))), 12) / 12.0
    loc_norm = min(max(features.target_loc, 0), 1500) / 1500.0 if features.target_loc is not None else 0.25
    is_hist_issue = 1.0 if (re.search(r"__\w+-\d+$", features.task_id) is not None) else 0.0
    vec = (
        is_multifile,
        file_count_norm,
        issue_len_norm,
        has_traceback,
        has_code_block,
        symbol_density,
        loc_norm,
        is_hist_issue,
    )
    return repo, vec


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


class LearnedWorkflowSelector:
    """特征条件核加权经验贝叶斯期望效用路由器（零测试泄漏、纯标准库实现）。

    原理：
    - 仅在训练集历史评测记录 `eval_history`（与可选 `train_features`）上拟合；
    - 对新缺陷 x，基于公开静态特征（仓库、文件数、描述密度、代码/报错栈特征、目标文件规模）
      计算与每道训练题的 RBF 核相似度 + 同仓库亲和度，给出每个 Pareto 工作流 w 的
      后验修复概率估计 p_hat(w|x) 与后验 Token 估计 t_hat(w|x)；
    - 直接最大化成本感知期望效用 U(w|x) = p_hat(w|x) - cost_lambda * (t_hat(w|x) / ref_tokens)；
    - 若无训练历史（冷启动），平滑回退至规则启发式 WorkflowSelector。
    """

    def __init__(
        self,
        archive: ParetoArchive,
        eval_history: Optional[Mapping[str, Sequence[EvaluationResult]]] = None,
        train_features: Optional[Mapping[str, DefectFeatures]] = None,
        *,
        cost_lambda: float = 0.15,
        ref_tokens: float = 5000.0,
        prior_strength: float = 1.0,
        repo_affinity: float = 4.0,
        bandwidth: float = 0.55,
        min_relative_rate: Optional[float] = None,
    ) -> None:
        self.archive = archive
        self.cost_lambda = max(0.0, float(cost_lambda))
        self.ref_tokens = max(1.0, float(ref_tokens))
        self.prior_strength = max(0.1, float(prior_strength))
        self.repo_affinity = max(0.0, float(repo_affinity))
        self.bandwidth = max(0.1, float(bandwidth))
        self.min_relative_rate = min_relative_rate
        self._fallback = WorkflowSelector(archive=archive, eval_history=dict(eval_history or {}))

        # 预处理训练样本特征与每个工作流的训练记录 (task_id, repo, vec, resolved, tokens)
        self._train_task_ids: set[str] = set()
        raw_vecs: Dict[str, Tuple[str, Tuple[float, ...]]] = {}
        for tid, feat in (train_features or {}).items():
            raw_vecs[tid] = extract_defect_feature_vector(feat)
            self._train_task_ids.add(tid)

        self._wf_records: Dict[str, List[Tuple[str, str, Optional[Tuple[float, ...]], float, float]]] = {}
        wf_ind_map: Dict[str, Individual] = {m.workflow_id: m for m in archive.members}
        for wf_id, results in (eval_history or {}).items():
            recs: List[Tuple[str, str, Optional[Tuple[float, ...]], float, float]] = []
            ind_ref = wf_ind_map.get(wf_id)
            use_usd_cost = ind_ref is not None and ind_ref.objectives.avg_cost_usd is not None
            usd_fn = None
            if use_usd_cost and ind_ref is not None and ind_ref.payload is not None:
                from src.evolution.engine import compute_workflow_usd_cost

                usd_fn = compute_workflow_usd_cost
            for r in results:
                self._train_task_ids.add(r.task_id)
                if r.task_id in raw_vecs:
                    rp, vec = raw_vecs[r.task_id]
                else:
                    rp, vec = _repo_of(r.task_id), None
                if usd_fn is not None and ind_ref is not None and ind_ref.payload is not None:
                    _, y_cost = usd_fn(ind_ref.payload, [r])
                elif use_usd_cost and ind_ref is not None and ind_ref.objectives.raw_avg_tokens:
                    scale = float(ind_ref.objectives.avg_tokens) / max(1.0, float(ind_ref.objectives.raw_avg_tokens))
                    y_cost = float(r.token_usage.total_tokens) * scale
                else:
                    y_cost = float(r.token_usage.total_tokens)
                recs.append((r.task_id, rp, vec, 1.0 if r.resolved else 0.0, y_cost))
            if recs:
                self._wf_records[wf_id] = recs

        # 仅在训练特征上计算标准化均值与标准差（防止量纲失衡，绝不触碰测试集）
        vecs_list = [v for _, v in raw_vecs.values()]
        if vecs_list:
            dim = len(vecs_list[0])
            means = [sum(v[j] for v in vecs_list) / len(vecs_list) for j in range(dim)]
            stds = []
            for j in range(dim):
                var = sum((v[j] - means[j]) ** 2 for v in vecs_list) / len(vecs_list)
                stds.append(math.sqrt(var) if var > 1e-9 else 1.0)
            self._feat_mean: Optional[Tuple[float, ...]] = tuple(means)
            self._feat_std: Optional[Tuple[float, ...]] = tuple(stds)
        else:
            self._feat_mean = None
            self._feat_std = None

    def _standardize(self, vec: Tuple[float, ...]) -> Tuple[float, ...]:
        if self._feat_mean is None or self._feat_std is None:
            return vec
        return tuple((v - m) / s for v, m, s in zip(vec, self._feat_mean, self._feat_std))

    def predict(self, m: Individual, features: DefectFeatures) -> Tuple[float, float]:
        """预测工作流 m 在任务 features 上的 (修复概率 p_hat, 期望 Token t_hat)。"""
        prior_p = float(m.objectives.resolved_rate)
        prior_t = float(m.objectives.avg_tokens)
        recs = self._wf_records.get(m.workflow_id)
        if not recs:
            return prior_p, prior_t

        q_repo, q_vec_raw = extract_defect_feature_vector(features)
        q_vec = self._standardize(q_vec_raw)
        two_sigma2 = 2.0 * (self.bandwidth ** 2) * max(1, len(q_vec))

        w_sum = self.prior_strength
        p_num = self.prior_strength * prior_p
        t_num = self.prior_strength * prior_t

        for _, r_repo, r_vec_raw, y_ok, y_tok in recs:
            repo_mult = (1.0 + self.repo_affinity) if (q_repo and r_repo == q_repo) else 1.0
            if r_vec_raw is not None:
                r_vec = self._standardize(r_vec_raw)
                dist2 = sum((a - b) ** 2 for a, b in zip(q_vec, r_vec))
                k = math.exp(-dist2 / two_sigma2) * repo_mult
            else:
                k = repo_mult if (q_repo and r_repo == q_repo) else 0.25
            w_sum += k
            p_num += k * y_ok
            t_num += k * y_tok

        return p_num / w_sum, t_num / w_sum

    def select(self, features: DefectFeatures) -> SelectionResult:
        members = self.archive.members
        if not members:
            raise ValueError("Pareto 档案为空，无法选择工作流")
        if not self._wf_records:
            return self._fallback.select(features)

        max_rate = max(m.objectives.resolved_rate for m in members)
        eff_min_rate = float(features.min_resolved_rate)
        if self.min_relative_rate is not None:
            eff_min_rate = max(eff_min_rate, max_rate - self.min_relative_rate)

        feasible = [
            m for m in members
            if (features.token_budget is None or m.objectives.avg_tokens <= features.token_budget)
            and m.objectives.resolved_rate >= eff_min_rate
        ]
        relaxed = not feasible
        if relaxed:
            feasible = members

        # 若显式传入 token_budget，进一步将超预期样本约束纳入惩罚
        ranking: List[Tuple[Individual, float, float, float]] = []
        for m in feasible:
            p_hat, t_hat = self.predict(m, features)
            utility = p_hat - self.cost_lambda * (t_hat / self.ref_tokens)
            ranking.append((m, utility, p_hat, t_hat))
        ranking.sort(key=lambda x: (-x[1], -x[2], x[3]))

        best, best_u, best_p, best_t = ranking[0]
        alpha = round(1.0 / (1.0 + self.cost_lambda * 2.0), 4)
        reason = (
            f"learned_utility p_hat={best_p:.2f}, t_hat={best_t:.0f}, "
            f"lambda={self.cost_lambda:.2f}, u={best_u:.3f}"
            + ("; 约束不可满足，已放宽" if relaxed else "")
        )
        return SelectionResult(
            individual=best,
            score=round(best_u, 4),
            alpha=alpha,
            reason=reason,
            ranking=[(m.workflow_id, round(u, 4)) for m, u, _, _ in ranking],
        )
