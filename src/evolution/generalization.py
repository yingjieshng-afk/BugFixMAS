"""算子有效率统计与独立测试集泛化评估模块（任务 A7 闭环 + 计划书第 5.2 / 6.2 / 8 节实验组 E）

包含两部分：
1. analyze_operator_effectiveness：追踪血统谱系（lineage），统计功能子图交叉、属性交叉、
   测试证据定向变异与随机探索相对于父代的支配改进率、准确率增益率、降耗率与档案留存率。
2. evaluate_heldout_generalization：严格隔离训练任务与未见验证/测试任务（零测试集泄漏），
   对比自适应 WorkflowSelector 与三种静态单工作流策略（最高准确率、最低 Token、最高标量奖励）
   在未见缺陷上的修复成功率、平均 Token 消耗及分仓库表现。
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set

from src.evolution.archive import ParetoArchive
from src.evolution.engine import Evaluator, EvolutionResult, scalar_reward
from src.evolution.nsga2 import Individual, ObjectiveVector, dominates
from src.evolution.selector import DefectFeatures, WorkflowSelector, normalize_repo_name
from src.interfaces.schema import EvaluationResult

_PARENT_ID_RE = re.compile(r"\b[A-Za-z0-9_]+__g\d{4}\b")


def _classify_origin(origin: str) -> str:
    if origin.startswith("seed:"):
        return "seed"
    if "crossover('attr'" in origin or "attr_crossover" in origin:
        return "attribute_crossover"
    if "crossover(" in origin:
        return "subgraph_crossover"
    if origin.startswith("mutate["):
        return "guided_mutation"
    if origin.startswith("explore["):
        return "random_exploration"
    return "other"


def _ind_from_cache(wf_id: str, results: Sequence[EvaluationResult]) -> Individual:
    from src.evolution.engine import compute_progress_score

    rate = sum(r.resolved for r in results) / len(results)
    tok = sum(r.token_usage.total_tokens for r in results) / len(results)
    prog = compute_progress_score(results)
    return Individual(wf_id, ObjectiveVector(rate, tok, progress_score=prog))


def analyze_operator_effectiveness(result: EvolutionResult) -> Dict[str, Dict[str, Any]]:
    """分析各进化算子产出的子代相对于其直接父代的实际改进效果（支撑计划书 5.2 / 6.2 节）"""
    ind_map: Dict[str, Individual] = {
        wid: _ind_from_cache(wid, res_list)
        for wid, res_list in result.eval_cache.items()
        if res_list
    }
    archive_ids: Set[str] = {m.workflow_id for m in result.archive.members}

    buckets: Dict[str, List[Dict[str, bool]]] = defaultdict(list)
    for wid, origin in result.lineage.items():
        op_kind = _classify_origin(origin)
        if op_kind == "seed" or wid not in ind_map:
            continue
        child = ind_map[wid]
        parent_ids = [pid for pid in _PARENT_ID_RE.findall(origin) if pid != wid and pid in ind_map]
        parents = [ind_map[pid] for pid in parent_ids]

        dom_parent = any(dominates(child, p) for p in parents) if parents else False
        acc_gain = (
            child.objectives.effectiveness_key() < min(p.objectives.effectiveness_key() for p in parents)
            if parents
            else False
        )
        eff_gain = (
            child.objectives.resolved_rate >= max(p.objectives.resolved_rate for p in parents)
            and child.objectives.avg_tokens < min(p.objectives.avg_tokens for p in parents)
            if parents
            else False
        )
        buckets[op_kind].append(
            {
                "dominates_parent": dom_parent,
                "improves_accuracy": acc_gain,
                "improves_efficiency": eff_gain,
                "in_archive": wid in archive_ids,
            }
        )

    summary: Dict[str, Dict[str, Any]] = {}
    for op_kind, records in buckets.items():
        n = len(records)
        summary[op_kind] = {
            "count": n,
            "dominates_parent_rate": round(sum(r["dominates_parent"] for r in records) / n, 4),
            "accuracy_improvement_rate": round(sum(r["improves_accuracy"] for r in records) / n, 4),
            "efficiency_improvement_rate": round(sum(r["improves_efficiency"] for r in records) / n, 4),
            "archive_survival_rate": round(sum(r["in_archive"] for r in records) / n, 4),
        }
    return summary


def evaluate_heldout_generalization(
    archive: ParetoArchive,
    evaluator: Evaluator,
    heldout_features: Sequence[DefectFeatures],
    train_eval_history: Optional[Mapping[str, Sequence[EvaluationResult]]] = None,
    scalar_beta: float = 1e-5,
) -> Dict[str, Any]:
    """在未参与进化的独立验证/测试集上评估自适应工作流选择器的泛化效果（对应实验组 E / H）。

    严格隔离原则：
    - WorkflowSelector 仅读取 train_eval_history 中的训练集历史统计，绝不读取 heldout_features 的评测结果；
    - 自动缓存档案成员在各测试题上的评测结果，公平对比自适应选流与三种静态单工作流基线。
    """
    members = archive.members
    if not members:
        raise ValueError("Pareto 档案为空，无法执行泛化评估")
    if not heldout_features:
        raise ValueError("独立测试任务列表不能为空")

    train_task_ids = {
        r.task_id
        for seq in (train_eval_history or {}).values()
        for r in seq
    }
    overlap = train_task_ids & {f.task_id for f in heldout_features}
    if overlap:
        raise ValueError(f"检测到训练/测试集数据泄漏，重叠任务: {sorted(overlap)}")

    selector = WorkflowSelector(archive=archive, eval_history=dict(train_eval_history or {}))

    best_acc_ind = archive.get_best_by_accuracy()
    best_eff_ind = archive.get_best_by_efficiency()
    best_scalar_ind = max(
        members,
        key=lambda ind: (scalar_reward(ind, scalar_beta), ind.objectives.progress_score),
    )

    adaptive_picks = {f.task_id: selector.select(f) for f in heldout_features}

    # 仅对至少被一种策略选中的档案工作流执行未见测试题评测，按 (workflow_id, task_id) 缓存
    needed_by_wf: Dict[str, List[str]] = defaultdict(list)
    ind_by_id = {m.workflow_id: m for m in members}
    for f in heldout_features:
        picked_ids = {
            adaptive_picks[f.task_id].individual.workflow_id,
            best_acc_ind.workflow_id,
            best_eff_ind.workflow_id,
            best_scalar_ind.workflow_id,
        }
        for wid in picked_ids:
            needed_by_wf[wid].append(f.task_id)

    heldout_cache: Dict[tuple[str, str], EvaluationResult] = {}
    for wid, tids in needed_by_wf.items():
        wf_obj = ind_by_id[wid].payload
        if wf_obj is None:
            raise ValueError(f"档案个体 {wid} 未挂载 WorkflowConfig payload")
        unique_tids = list(dict.fromkeys(tids))
        for res in evaluator.evaluate(wf_obj, unique_tids):
            heldout_cache[(wid, res.task_id)] = res

    def _summarize_policy(policy_fn) -> Dict[str, Any]:
        per_task = []
        by_repo: Dict[str, Dict[str, float]] = defaultdict(lambda: {"resolved": 0, "total": 0, "tokens": 0})
        for f in heldout_features:
            wid = policy_fn(f)
            res = heldout_cache[(wid, f.task_id)]
            repo = normalize_repo_name(f.repo or f.task_id) or "unknown"
            by_repo[repo]["total"] += 1
            by_repo[repo]["resolved"] += int(res.resolved)
            by_repo[repo]["tokens"] += res.token_usage.total_tokens
            per_task.append(
                {
                    "task_id": f.task_id,
                    "repo": repo,
                    "selected_workflow_id": wid,
                    "resolved": res.resolved,
                    "total_tokens": res.token_usage.total_tokens,
                }
            )
        n = len(per_task)
        resolved_cnt = sum(x["resolved"] for x in per_task)
        total_tok = sum(x["total_tokens"] for x in per_task)
        repo_summary = {
            rp: {
                "total": int(st["total"]),
                "resolved": int(st["resolved"]),
                "resolved_rate": round(st["resolved"] / st["total"], 4),
                "avg_tokens": round(st["tokens"] / st["total"], 1),
            }
            for rp, st in sorted(by_repo.items())
        }
        return {
            "resolved_count": resolved_cnt,
            "total_tasks": n,
            "resolved_rate": round(resolved_cnt / n, 4),
            "avg_tokens": round(total_tok / n, 2),
            "by_repo": repo_summary,
            "per_task": per_task,
        }

    policies = {
        "adaptive_selector": _summarize_policy(lambda f: adaptive_picks[f.task_id].individual.workflow_id),
        "static_best_accuracy": _summarize_policy(lambda f: best_acc_ind.workflow_id),
        "static_best_efficiency": _summarize_policy(lambda f: best_eff_ind.workflow_id),
        "static_best_scalar": _summarize_policy(lambda f: best_scalar_ind.workflow_id),
    }
    return {
        "num_heldout_tasks": len(heldout_features),
        "policies": policies,
        "adaptive_routing_details": [
            {
                "task_id": f.task_id,
                "alpha": adaptive_picks[f.task_id].alpha,
                "selected_workflow_id": adaptive_picks[f.task_id].individual.workflow_id,
                "reason": adaptive_picks[f.task_id].reason,
            }
            for f in heldout_features
        ],
    }
