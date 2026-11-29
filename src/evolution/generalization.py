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
from src.evolution.selector import (
    DefectFeatures,
    LearnedWorkflowSelector,
    WorkflowSelector,
    normalize_repo_name,
)
from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    EvaluationResult,
    FeedbackPolicy,
    FunctionalSubgraphSpec,
    SubgraphPortSpec,
    SubgraphType,
    ToolPermission,
    WorkflowConfig,
)


def build_single_agent_baseline_workflow(
    model_id: str = "Qwen3-8B",
    max_tokens: int = 4096,
) -> WorkflowConfig:
    """构造计划书第 8 节实验组 A（Single-Agent 单智能体基线）合法工作流配置。

    仅含单一修复节点（兼顾代码阅读与补丁生成，无定位/审查/测试分工与外层回流重试）。
    """
    return WorkflowConfig(
        workflow_id="wf_single_agent_baseline",
        version=1,
        description="Group A: Single-Agent end-to-end bug repair baseline",
        nodes=[
            AgentNodeSpec(
                agent_id="fix_single",
                role=AgentRole.REPAIR,
                model_id=model_id,
                prompt_template=(
                    "Inspect the failing issue and code directly, identify the root cause, "
                    "and emit a minimal, cohesive fix patch."
                ),
                tools=["file_viewer", "code_editor"],
                tool_permissions=[ToolPermission.READ_ONLY, ToolPermission.WRITE_REPO],
                max_tokens=max_tokens,
            )
        ],
        edges=[],
        subgraphs=[
            FunctionalSubgraphSpec(
                subgraph_id="sg_fix",
                subgraph_type=SubgraphType.PATCH_GENERATION,
                node_ids=["fix_single"],
                input_interface=SubgraphPortSpec(port_name="in_issue", required_fields=["issue"]),
                output_interface=SubgraphPortSpec(port_name="out_patch", required_fields=["patch_diff"]),
                internal_edges=[],
            )
        ],
        feedback_policy=FeedbackPolicy(max_outer_retries=0),
    )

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
    extra_baselines: Optional[Mapping[str, WorkflowConfig]] = None,
    include_single_agent_baseline: bool = False,
    train_features: Optional[Mapping[str, DefectFeatures]] = None,
    include_learned_selector: bool = False,
    learned_cost_lambdas: Optional[Mapping[str, float]] = None,
) -> Dict[str, Any]:
    """在未参与进化的独立验证/测试集上评估自适应工作流选择器的泛化效果（对应实验组 A / B / E / H）。

    严格隔离原则：
    - WorkflowSelector / LearnedWorkflowSelector 仅读取 train_eval_history 与 train_features 中的训练集信息，
      绝不读取 heldout_features 的评测结果；
    - 自动缓存各候选工作流在未见测试题上的评测结果，公平对比规则自适应选流、学习型期望效用选流、静态最优解及外部基线。
    """
    members = archive.members
    if not members:
        raise ValueError("Pareto 档案为空，无法执行泛化评估")
    if not heldout_features:
        raise ValueError("独立测试任务列表不能为空")

    heldout_id_set = {f.task_id for f in heldout_features}
    train_task_ids = {
        r.task_id
        for seq in (train_eval_history or {}).values()
        for r in seq
    } | set((train_features or {}).keys())
    overlap = train_task_ids & heldout_id_set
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

    learned_picks_by_policy: Dict[str, Dict[str, Any]] = {}
    if include_learned_selector:
        lambdas = dict(
            learned_cost_lambdas
            or {
                "learned_economy": 0.45,
                "learned_adaptive": 0.15,
                "learned_highrel": 0.03,
            }
        )
        for pol_name, lam in lambdas.items():
            lsel = LearnedWorkflowSelector(
                archive=archive,
                eval_history=train_eval_history,
                train_features=train_features,
                cost_lambda=lam,
            )
            learned_picks_by_policy[pol_name] = {f.task_id: lsel.select(f) for f in heldout_features}

    external_wfs: Dict[str, WorkflowConfig] = dict(extra_baselines or {})
    if include_single_agent_baseline and "group_A_single_agent" not in external_wfs:
        external_wfs["group_A_single_agent"] = build_single_agent_baseline_workflow()

    # 仅对至少被一种策略选中的工作流执行未见测试题评测，按 (workflow_id, task_id) 缓存
    needed_by_wf: Dict[str, List[str]] = defaultdict(list)
    wf_lookup: Dict[str, WorkflowConfig] = {}
    for m in members:
        if m.payload is not None:
            wf_lookup[m.workflow_id] = m.payload
    for policy_key, ext_wf in external_wfs.items():
        ext_id = f"__ext__{policy_key}__{ext_wf.workflow_id}"
        wf_lookup[ext_id] = ext_wf

    for f in heldout_features:
        picked_ids = {
            adaptive_picks[f.task_id].individual.workflow_id,
            best_acc_ind.workflow_id,
            best_eff_ind.workflow_id,
            best_scalar_ind.workflow_id,
        }
        for l_picks in learned_picks_by_policy.values():
            picked_ids.add(l_picks[f.task_id].individual.workflow_id)
        for policy_key, ext_wf in external_wfs.items():
            picked_ids.add(f"__ext__{policy_key}__{ext_wf.workflow_id}")
        for wid in picked_ids:
            needed_by_wf[wid].append(f.task_id)

    heldout_cache: Dict[tuple[str, str], EvaluationResult] = {}
    for wid, tids in needed_by_wf.items():
        wf_obj = wf_lookup.get(wid)
        if wf_obj is None:
            raise ValueError(f"工作流 {wid} 未挂载 WorkflowConfig payload")
        unique_tids = list(dict.fromkeys(tids))
        for res in evaluator.evaluate(wf_obj, unique_tids):
            heldout_cache[(wid, res.task_id)] = res

    def _summarize_policy(policy_fn) -> Dict[str, Any]:
        per_task = []
        by_repo: Dict[str, Dict[str, float]] = defaultdict(lambda: {"resolved": 0, "total": 0, "tokens": 0})
        for f in heldout_features:
            wid = policy_fn(f)
            res = heldout_cache[(wid, f.task_id)]
            display_wid = wf_lookup[wid].workflow_id if wid.startswith("__ext__") else wid
            repo = normalize_repo_name(f.repo or f.task_id) or "unknown"
            by_repo[repo]["total"] += 1
            by_repo[repo]["resolved"] += int(res.resolved)
            by_repo[repo]["tokens"] += res.token_usage.total_tokens
            per_task.append(
                {
                    "task_id": f.task_id,
                    "repo": repo,
                    "selected_workflow_id": display_wid,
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
    for pol_name, l_picks in learned_picks_by_policy.items():
        policies[pol_name] = _summarize_policy(lambda f, _lp=l_picks: _lp[f.task_id].individual.workflow_id)
    for policy_key, ext_wf in external_wfs.items():
        ext_id = f"__ext__{policy_key}__{ext_wf.workflow_id}"
        policies[policy_key] = _summarize_policy(lambda f, _eid=ext_id: _eid)
    out_report: Dict[str, Any] = {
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
    if learned_picks_by_policy:
        out_report["learned_routing_details"] = {
            pol_name: [
                {
                    "task_id": f.task_id,
                    "score": l_picks[f.task_id].score,
                    "selected_workflow_id": l_picks[f.task_id].individual.workflow_id,
                    "reason": l_picks[f.task_id].reason,
                }
                for f in heldout_features
            ]
            for pol_name, l_picks in learned_picks_by_policy.items()
        }
    return out_report
