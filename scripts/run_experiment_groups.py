from __future__ import annotations

import argparse
import json
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.dataset.f2p_patch_evaluator import (
    CROSS_REPO_5_TASK_IDS,
    CROSS_REPO_F2P_TASK_IDS,
    DEFAULT_F2P_TASKS,
    F2PPatchEvaluator,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.engine import (
    EngineConfig,
    EvolutionEngine,
    load_seed_workflows,
    workflow_fingerprint,
)
from src.evolution.generalization import (
    analyze_operator_effectiveness,
    build_single_agent_baseline_workflow,
    evaluate_heldout_generalization,
)
from src.evolution.metrics import render_pareto_front_svg, summarize_evolution_run
from src.evolution.operators import FeedbackMutator, LLMPromptRewriter
from src.evolution.selector import DefectFeatures, WorkflowSelector
from src.interfaces.schema import EvaluationResult, WorkflowConfig

HARD_8_TASK_IDS: list[str] = [
    "requests__f2p_basic_auth_native_chain",
    "requests__f2p_dict_header_unquote",
    "sympy__f2p_digits_palindromic_chain",
    "sympy__f2p_iproduct_coupled",
    "sqlfluff__f2p_ini_nested_config",
    "sqlfluff__f2p_file_helpers_coupled",
    "astropy__f2p_shapes_deprecated_chain",
    "astropy__f2p_state_context_coupled",
]


def _build_balanced_train12() -> list[str]:
    by_repo: dict[str, list[str]] = {}
    for tid in CROSS_REPO_F2P_TASK_IDS:
        repo = DEFAULT_F2P_TASKS[tid].repo_name
        by_repo.setdefault(repo, []).append(tid)
    selected: list[str] = []
    for repo_tasks in by_repo.values():
        selected.extend(repo_tasks[:3])
    return selected


SUITES: dict[str, list[str]] = {
    "hard8": HARD_8_TASK_IDS,
    "5": CROSS_REPO_5_TASK_IDS,
    "12": CROSS_REPO_F2P_TASK_IDS[:12],
    "train12_balanced": _build_balanced_train12(),
    "20": CROSS_REPO_F2P_TASK_IDS,
}


class FingerprintCachingEvaluator:
    """跨实验组按 (workflow_fingerprint, task_id) 缓存真实评测结果，保证公平起跑线并节省重复 API 消耗。"""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self._cache: dict[tuple[str, str], EvaluationResult] = {}
        self.cache_hits = 0
        self.cache_misses = 0

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        fp = workflow_fingerprint(wf)
        missing = [tid for tid in task_ids if (fp, tid) not in self._cache]
        if missing:
            fresh = self.inner.evaluate(wf, missing)
            for res in fresh:
                self._cache[(fp, res.task_id)] = res
                self.cache_misses += 1
        out: list[EvaluationResult] = []
        for tid in task_ids:
            if tid not in missing:
                self.cache_hits += 1
            cached = self._cache[(fp, tid)]
            out.append(cached.model_copy(update={"workflow_id": wf.workflow_id}))
        return out


def run_selector_demo(
    archive: Any,
    eval_cache: dict[str, list[EvaluationResult]],
    f2p: F2PPatchEvaluator,
    tasks: list[str],
) -> list[dict[str, Any]]:
    selector = WorkflowSelector(archive=archive, eval_history=eval_cache)
    scenarios = [
        {
            "scenario": "low_budget_single_file",
            "features": DefectFeatures(
                task_id="requests__f2p_super_len",
                issue_text="Traceback (most recent call last): AssertionError in src/requests/utils.py",
                repo="requests/f2p_super_len",
                suspected_files=["src/requests/utils.py"],
                token_budget=3500.0,
                min_resolved_rate=0.5,
            ),
        },
        {
            "scenario": "hard_multifile_no_trace",
            "features": DefectFeatures(
                task_id="sqlfluff__f2p_ini_nested_config",
                issue_text="INI config loading loses nested keys across ini.py and dict.py when sections contain dots.",
                repo="sqlfluff/f2p_ini_nested_config",
                suspected_files=[
                    "src/sqlfluff/core/config/ini.py",
                    "src/sqlfluff/core/helpers/dict.py",
                ],
                token_budget=None,
                min_resolved_rate=0.75,
            ),
        },
        {
            "scenario": "high_difficulty_coupled_sympy",
            "features": DefectFeatures(
                task_id="sympy__f2p_iproduct_coupled",
                issue_text="iproduct skips boundary pairs and yields bare elements for single iterable.",
                repo="sympy/f2p_iproduct_coupled",
                suspected_files=["sympy/utilities/iterables.py"],
                difficulty=0.95,
            ),
        },
    ]
    demos: list[dict[str, Any]] = []
    for item in scenarios:
        sel = selector.select(item["features"])
        demos.append(
            {
                "scenario": item["scenario"],
                "task_id": item["features"].task_id,
                "selected_workflow_id": sel.individual.workflow_id,
                "selected_resolved_rate": sel.individual.objectives.resolved_rate,
                "selected_avg_tokens": sel.individual.objectives.avg_tokens,
                "alpha": sel.alpha,
                "score": round(sel.score, 4),
                "reason": sel.reason,
                "ranking": sel.ranking,
            }
        )
    return demos


def main() -> None:
    parser = argparse.ArgumentParser(description="BugFixMAS 计划书第 8 节正式消融实验组（Group C/D/E/F/G_rand/H）")
    parser.add_argument("--suite", choices=["hard8", "5", "12", "train12_balanced", "20"], default="hard8")
    parser.add_argument("--groups", nargs="+", choices=["C", "D", "E", "F", "G_rand", "H"], default=["C", "D", "G_rand", "H"])
    parser.add_argument("--pop-size", type=int, default=3)
    parser.add_argument("--generations", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-out-tokens", type=int, default=2200)
    parser.add_argument("--max-rounds-cap", type=int, default=2)
    parser.add_argument("--token-heavy-threshold", type=float, default=2400.0)
    parser.add_argument("--ref-max-tokens", type=float, default=12000.0)
    parser.add_argument("--eval-heldout", action="store_true", help="在剩余未见任务上评估 WorkflowSelector 与 Group A/B 泛化对比")
    parser.add_argument("--heldout-token-budget", type=float, default=None, help="未见测试集可选的统一 Token 预算约束")
    parser.add_argument("--enable-meta-rewriter", action="store_true", help="启用可选的轻量 Meta-LLM 语义提示词改写算子")
    parser.add_argument("--no-shared-cache", action="store_true")
    parser.add_argument("--out-dir", type=str, default=None)
    args = parser.parse_args()

    tasks = SUITES[args.suite]
    out_dir = Path(args.out_dir or (PROJECT_ROOT / f"outputs/ablation_groups_{args.suite}"))
    out_dir.mkdir(parents=True, exist_ok=True)

    f2p = F2PPatchEvaluator()
    base_eval = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        max_rounds_cap=args.max_rounds_cap,
        max_out_tokens=args.max_out_tokens,
    )
    evaluator: Any = base_eval if args.no_shared_cache else FingerprintCachingEvaluator(base_eval)
    seeds = load_seed_workflows(PROJECT_ROOT / "configs")

    group_reports: dict[str, Any] = {}
    fronts_for_svg: dict[str, Any] = {}
    selector_demos: list[dict[str, Any]] = []

    t_all = time.time()
    for grp in args.groups:
        t0 = time.time()
        print(f"\n========== [GROUP {grp}] 开始运行 ({len(tasks)} 题, pop={args.pop_size}, gen={args.generations}) ==========", flush=True)
        cfg = EngineConfig.for_experiment_group(
            grp,
            population_size=args.pop_size,
            generations=args.generations,
            seed=args.seed,
        )
        fb_provider = AttributedFeedbackProvider(token_heavy_threshold=args.token_heavy_threshold)
        rewriter = (
            LLMPromptRewriter(base_eval.llm_client or LLMClient())
            if args.enable_meta_rewriter
            else None
        )
        mutator = FeedbackMutator(rng=random.Random(args.seed), prompt_rewriter=rewriter)
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=tasks,
            config=cfg,
            feedback_provider=fb_provider,
            mutator=mutator,
        )
        res = engine.run(seeds)
        elapsed = round(time.time() - t0, 2)

        audit = summarize_evolution_run(
            res,
            meta_search_tokens=res.meta_search_tokens,
            ref_max_tokens=args.ref_max_tokens,
        )
        fronts_for_svg[f"Group {grp}"] = list(res.archive.members)
        res.archive.save_json(out_dir / f"archive_group_{grp}.json")

        pareto_members: list[dict[str, Any]] = []
        for ind in res.archive.members:
            wf: WorkflowConfig = ind.payload
            evals = res.eval_cache.get(ind.workflow_id, [])
            pareto_members.append(
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": round(ind.objectives.progress_score, 4),
                    "avg_tokens": ind.objectives.avg_tokens,
                    "node_roles": [f"{n.agent_id}:{n.role.value}" for n in wf.nodes],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                    "per_task": [
                        {
                            "task_id": r.task_id,
                            "resolved": r.resolved,
                            "total_tokens": r.token_usage.total_tokens,
                            "evidence": [e.category for e in (r.failure_evidence or [])],
                        }
                        for r in evals
                    ],
                }
            )

        group_reports[grp] = {
            "group": grp,
            "elapsed_s": elapsed,
            "engine_config": {
                "selection_mode": cfg.selection_mode,
                "crossover_mode": cfg.crossover_mode,
                "mutation_mode": cfg.mutation_mode,
                "population_size": cfg.population_size,
                "generations": cfg.generations,
                "seed": cfg.seed,
            },
            "audit": audit,
            "operator_effectiveness": analyze_operator_effectiveness(res),
            "history": [asdict(h) for h in res.history],
            "lineage": res.lineage,
            "pareto_front": pareto_members,
        }
        pf = audit["pareto_front"]
        print(
            f"[GROUP {grp}] 完成 ({elapsed}s) | HV={pf['hypervolume']:.4f} | "
            f"best_rate={pf['best_resolved_rate']:.4f} | min_tokens={pf['min_avg_tokens']:.1f} | "
            f"solutions={pf['num_solutions']} | ops={audit['operator_breakdown']}",
            flush=True,
        )
        if grp == "H" or (grp == args.groups[-1] and not selector_demos):
            selector_demos = run_selector_demo(res.archive, res.eval_cache, f2p, tasks)
            if args.eval_heldout:
                heldout_ids = [tid for tid in CROSS_REPO_F2P_TASK_IDS if tid not in set(tasks)]
                if heldout_ids:
                    heldout_features = [
                        DefectFeatures(
                            task_id=tid,
                            issue_text=DEFAULT_F2P_TASKS[tid].problem_statement,
                            repo=DEFAULT_F2P_TASKS[tid].repo_name,
                            suspected_files=[
                                DEFAULT_F2P_TASKS[tid].target_relpath,
                                *DEFAULT_F2P_TASKS[tid].extra_relpaths,
                            ],
                            token_budget=args.heldout_token_budget,
                        )
                        for tid in heldout_ids
                    ]
                    extra_baselines = {
                        "group_A_single_agent": build_single_agent_baseline_workflow(),
                    }
                    baseline_4_path = PROJECT_ROOT / "configs" / "baseline_4stage.yaml"
                    if baseline_4_path.exists():
                        extra_baselines["group_B_static_4stage"] = WorkflowConfig.load_yaml(baseline_4_path)
                    heldout_report = evaluate_heldout_generalization(
                        res.archive,
                        evaluator,
                        heldout_features,
                        train_eval_history=res.eval_cache,
                        extra_baselines=extra_baselines,
                    )
                    group_reports[grp]["heldout_generalization"] = heldout_report
                    (out_dir / f"heldout_generalization_group_{grp}.json").write_text(
                        json.dumps(heldout_report, ensure_ascii=False, indent=2), encoding="utf-8"
                    )

    svg_path = render_pareto_front_svg(
        fronts_for_svg,
        out_dir / "pareto_groups_comparison.svg",
        title=f"BugFixMAS Ablation Pareto Frontier ({args.suite}, {len(tasks)} tasks)",
        ref_max_tokens=args.ref_max_tokens,
    )

    summary_doc: dict[str, Any] = {
        "config": {
            "suite": args.suite,
            "tasks": tasks,
            "groups": args.groups,
            "pop_size": args.pop_size,
            "generations": args.generations,
            "seed": args.seed,
            "max_out_tokens": args.max_out_tokens,
            "max_rounds_cap": args.max_rounds_cap,
            "token_heavy_threshold": args.token_heavy_threshold,
            "ref_max_tokens": args.ref_max_tokens,
            "shared_cache": not args.no_shared_cache,
            "cache_stats": (
                {"hits": evaluator.cache_hits, "misses": evaluator.cache_misses}
                if isinstance(evaluator, FingerprintCachingEvaluator)
                else None
            ),
            "total_elapsed_s": round(time.time() - t_all, 2),
        },
        "groups": group_reports,
        "selector_demo": selector_demos,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "ablation_groups_summary.json").write_text(
        json.dumps(summary_doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "selector_demo.json").write_text(
        json.dumps(selector_demos, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[DONE] 四组消融汇总已写入 {out_dir / 'ablation_groups_summary.json'} 与 {svg_path}", flush=True)


if __name__ == "__main__":
    main()
