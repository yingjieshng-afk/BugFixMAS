#!/usr/bin/env python3
"""BugFixMAS 第八阶段严谨性深化实验驱动器：

三大模块：
1. exp8a_learned_router   — 在已冻结的第 7 步（Holdout-24）与第 6 步（Hist-Holdout-10）真实 Pareto 档案上，
                            零泄漏同档案对比 Heuristic Selector (v1) 与 LearnedWorkflowSelector (v2)，
                            输出精确配对 McNemar 检验 p-value 与 Token 降耗比；
2. exp8b_multiseed_hist10 — 官方 SWE-bench Lite 历史真题 3 独立随机种子 (42, 100, 2025) × 四组消融
                            (Group C / D / G_rand / H) 统计严谨性实验，输出 HV 与闭卷泛化 Mean ± Std、
                            Cliff's δ 效应量、Wilcoxon 检验与合并 30 题次 McNemar 精确检验；
3. exp8c_scale64_v2_retest— 基于第 7 步负面发现根因修复（脱敏防 Prompt 过拟合 + unit_test 补齐 change_model
                            + 低预算自动扩容），在 64 题大样本 Train-40 -> Unseen Holdout-24 上以新种子与
                            pop=6, gen=3 复测 Group D_v2 vs Group H_v2 并验证学习型路由器端到端收益。
"""
from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_phase5_experiments import (
    HETERO_MODEL_MAP,
    HETERO_MODEL_POOL,
    PersistentDiskCacheEvaluator,
    _normalize_policy_summary,
    _summarize_stratified,
    build_flagship_max_workflow,
    build_single_agent_workflow,
)
from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.dataset.swebench_historical_tasks import (
    SWEBENCH_HIST_HOLDOUT_10_IDS,
    SWEBENCH_HISTORICAL_10_IDS,
)
from src.dataset.stratified_scale_tasks import (
    STRATIFIED_HOLDOUT_24_IDS,
    STRATIFIED_TRAIN_40_IDS,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.archive import ParetoArchive
from src.evolution.engine import (
    EngineConfig,
    EvolutionEngine,
    compute_progress_score,
    load_seed_workflows,
    scalar_reward,
)
from src.evolution.generalization import (
    analyze_operator_effectiveness,
    evaluate_heldout_generalization,
)
from src.evolution.metrics import (
    cliffs_delta,
    evaluate_pareto_front,
    mcnemar_exact_test,
    render_pareto_front_svg,
    summarize_evolution_run,
    summarize_multiseed_metric,
    wilcoxon_signed_rank_test,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.operators import FeedbackMutator
from src.evolution.selector import DefectFeatures
from src.interfaces.schema import EvaluationResult, WorkflowConfig


def build_public_defect_features(
    f2p: F2PPatchEvaluator,
    task_ids: Sequence[str],
    *,
    token_budget: float | None = None,
    min_resolved_rate: float = 0.0,
) -> list[DefectFeatures]:
    """严格从公开问题描述、涉及文件列表与基线 commit 目标文件行数构造零泄漏 DefectFeatures。"""
    feats: list[DefectFeatures] = []
    for tid in task_ids:
        spec = f2p.tasks[tid]
        files = [spec.target_relpath, *(spec.extra_relpaths or ())]
        repo_dir = f2p.repos_dir / spec.repo_name
        line_cnt = 120
        if repo_dir.exists():
            try:
                if spec.base_commit and spec.base_commit != "HEAD":
                    raw_src = subprocess.check_output(
                        ["git", "-C", str(repo_dir), "show", f"{spec.base_commit}:{spec.target_relpath}"],
                        text=True,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    raw_src = (repo_dir / spec.target_relpath).read_text(encoding="utf-8", errors="ignore")
                line_cnt = len(raw_src.splitlines())
            except Exception:
                line_cnt = 120
        feats.append(
            DefectFeatures(
                task_id=tid,
                issue_text=spec.problem_statement,
                repo=spec.repo_name,
                suspected_files=files,
                token_budget=token_budget,
                min_resolved_rate=min_resolved_rate,
                target_loc=line_cnt,
            )
        )
    return feats


def _load_archive_from_workflows_json(
    wf_json_path: Path,
    evaluator: PersistentDiskCacheEvaluator,
    train_ids: Sequence[str],
) -> tuple[ParetoArchive, dict[str, list[EvaluationResult]]]:
    raw_list = json.loads(wf_json_path.read_text(encoding="utf-8"))
    arc = ParetoArchive()
    hist: dict[str, list[EvaluationResult]] = {}
    inds: list[Individual] = []
    for raw in raw_list:
        wf = WorkflowConfig.model_validate(raw)
        rs = evaluator.evaluate(wf, train_ids)
        hist[wf.workflow_id] = rs
        n = max(1, len(rs))
        inds.append(
            Individual(
                wf.workflow_id,
                ObjectiveVector(
                    sum(int(r.resolved) for r in rs) / n,
                    sum(r.token_usage.total_tokens for r in rs) / n,
                    progress_score=compute_progress_score(rs),
                ),
                payload=wf,
            )
        )
    arc.update(inds)
    return arc, hist


def _paired_outcomes(pol: dict[str, Any], task_order: Sequence[str]) -> list[bool]:
    lookup = {row["task_id"]: bool(row["resolved"]) for row in pol.get("per_task", [])}
    return [lookup[t] for t in task_order]


def run_exp8a_learned_router(
    f2p: F2PPatchEvaluator,
    eval_scale64: PersistentDiskCacheEvaluator,
    eval_hist: PersistentDiskCacheEvaluator,
    out_dir: Path,
) -> dict[str, Any]:
    """实验 8A：在已冻结的第 7 步 (Holdout-24) 与第 6 步 (Hist-Holdout-10) 真实 Pareto 档案上，
    严格零泄漏对比 Heuristic Selector (v1) 与 LearnedWorkflowSelector (v2)。"""
    print("\n========== [EXP 8A] Learned Utility Router (v2) vs Heuristic Selector (v1) 零泄漏同档案消融 ==========", flush=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # 1. Benchmark 1: Step 7 Cross-Repo 64-Task (Train-40 -> Unseen Holdout-24)
    train40_feats_list = build_public_defect_features(f2p, STRATIFIED_TRAIN_40_IDS)
    train40_feats = {f.task_id: f for f in train40_feats_list}
    holdout24_feats = build_public_defect_features(f2p, STRATIFIED_HOLDOUT_24_IDS)

    step7_dir = PROJECT_ROOT / "docs/results/phase5_step7_scale64"
    step7_summary = json.loads((step7_dir / "step7_scale64_summary.json").read_text(encoding="utf-8"))
    b_a_24 = step7_summary["unseen_holdout_24_comparison"]["Group_A_SingleAgent"]
    b_b5_24 = step7_summary["unseen_holdout_24_comparison"]["Group_B_Deep5Stage"]
    b_c_24 = step7_summary["unseen_holdout_24_comparison"]["Group_C_ScalarEvoMAS"]
    out_a_24 = _paired_outcomes(b_a_24, STRATIFIED_HOLDOUT_24_IDS)
    out_b5_24 = _paired_outcomes(b_b5_24, STRATIFIED_HOLDOUT_24_IDS)
    out_c_24 = _paired_outcomes(b_c_24, STRATIFIED_HOLDOUT_24_IDS)

    scale64_router_cmp: dict[str, Any] = {}
    svg_fronts_24: dict[str, list[Individual]] = {
        "Group A (Single)": [Individual("A", ObjectiveVector(b_a_24["resolved_rate"], b_a_24["avg_tokens"]))],
        "Group B-5 (Static 5-Stage)": [Individual("B5", ObjectiveVector(b_b5_24["resolved_rate"], b_b5_24["avg_tokens"]))],
        "Group C (Scalar EvoMAS)": [Individual("C", ObjectiveVector(b_c_24["resolved_rate"], b_c_24["avg_tokens"]))],
    }

    for grp in ("D", "H", "H_meta"):
        wf_path = step7_dir / f"train40_archive_workflows_{grp}.json"
        arc, hist = _load_archive_from_workflows_json(wf_path, eval_scale64, STRATIFIED_TRAIN_40_IDS)
        rep = evaluate_heldout_generalization(
            arc,
            eval_scale64,
            holdout24_feats,
            train_eval_history=hist,
            train_features=train40_feats,
            include_learned_selector=True,
            learned_cost_lambdas={
                "learned_economy": 0.45,
                "learned_adaptive": 0.15,
                "learned_highrel": 0.03,
            },
        )
        pols = {k: _normalize_policy_summary(f2p, v) for k, v in rep["policies"].items()}
        # 与 Step 7 原版带空格填充特征的 Heuristic v1 对比（也同时记录无填充特征的 Heuristic v1）
        step7_key_map = {
            "D": "Group_D_and_E_AttrNSGA2",
            "H": "Group_H_FullBugFixMAS",
            "H_meta": "Group_Hmeta_FullWithMetaLLM",
        }
        v1_orig = step7_summary["unseen_holdout_24_comparison"][f"{step7_key_map[grp]}__SelectorAdaptive"]
        v1_clean = pols["adaptive_selector"]
        v2_eco = pols["learned_economy"]
        v2_adp = pols["learned_adaptive"]
        v2_hi = pols["learned_highrel"]
        st_acc = pols["static_best_accuracy"]

        out_v1_orig = _paired_outcomes(v1_orig, STRATIFIED_HOLDOUT_24_IDS)
        out_v2_adp = _paired_outcomes(v2_adp, STRATIFIED_HOLDOUT_24_IDS)
        out_v2_hi = _paired_outcomes(v2_hi, STRATIFIED_HOLDOUT_24_IDS)
        out_st = _paired_outcomes(st_acc, STRATIFIED_HOLDOUT_24_IDS)

        scale64_router_cmp[grp] = {
            "static_best_accuracy": st_acc,
            "heuristic_v1_step7_orig": v1_orig,
            "heuristic_v1_clean_feat": v1_clean,
            "learned_v2_economy": v2_eco,
            "learned_v2_adaptive": v2_adp,
            "learned_v2_highrel": v2_hi,
            "learned_routing_details": rep.get("learned_routing_details", {}),
            "mcnemar_tests": {
                "v2_adaptive_vs_v1_orig": mcnemar_exact_test(out_v2_adp, out_v1_orig),
                "v2_highrel_vs_v1_orig": mcnemar_exact_test(out_v2_hi, out_v1_orig),
                "v2_adaptive_vs_static_best": mcnemar_exact_test(out_v2_adp, out_st),
                "v2_adaptive_vs_group_A": mcnemar_exact_test(out_v2_adp, out_a_24),
                "v2_adaptive_vs_group_B5": mcnemar_exact_test(out_v2_adp, out_b5_24),
                "v2_adaptive_vs_group_C": mcnemar_exact_test(out_v2_adp, out_c_24),
            },
            "token_savings_vs_static_best_pct": {
                "v2_economy": round((1.0 - v2_eco["avg_tokens"] / max(1.0, st_acc["avg_tokens"])) * 100.0, 2),
                "v2_adaptive": round((1.0 - v2_adp["avg_tokens"] / max(1.0, st_acc["avg_tokens"])) * 100.0, 2),
                "v2_highrel": round((1.0 - v2_hi["avg_tokens"] / max(1.0, st_acc["avg_tokens"])) * 100.0, 2),
            },
        }
        print(
            f"  [Holdout-24 Group {grp}] StaticBest={st_acc['resolved']}/24 ({st_acc['resolved_rate']*100:.1f}%, {st_acc['avg_tokens']:.0f} tok) | "
            f"Heuristic_v1={v1_orig['resolved']}/24 ({v1_orig['resolved_rate']*100:.1f}%, {v1_orig['avg_tokens']:.0f} tok) -> "
            f"Learned_v2[Eco={v2_eco['resolved']}/24@{v2_eco['avg_tokens']:.0f}, "
            f"Adp={v2_adp['resolved']}/24 ({v2_adp['resolved_rate']*100:.1f}%)@{v2_adp['avg_tokens']:.0f}, "
            f"HiRel={v2_hi['resolved']}/24 ({v2_hi['resolved_rate']*100:.1f}%)@{v2_hi['avg_tokens']:.0f}] | "
            f"McNemar(v2_Adp vs v1) p={scale64_router_cmp[grp]['mcnemar_tests']['v2_adaptive_vs_v1_orig']['p_value']:.4f}",
            flush=True,
        )
        svg_fronts_24[f"Group {grp} (Learned v2 Curve)"] = [
            Individual(f"{grp}_Eco", ObjectiveVector(v2_eco["resolved_rate"], v2_eco["avg_tokens"])),
            Individual(f"{grp}_Adp", ObjectiveVector(v2_adp["resolved_rate"], v2_adp["avg_tokens"])),
            Individual(f"{grp}_HiRel", ObjectiveVector(v2_hi["resolved_rate"], v2_hi["avg_tokens"])),
        ]

    svg_path_24 = render_pareto_front_svg(
        svg_fronts_24,
        out_dir / "exp8a_learned_router_vs_heuristic_holdout24.svg",
        title="Unseen Holdout-24: Learned Utility Router (v2) Pareto Operating Curves",
        ref_max_tokens=10000.0,
    )

    # 2. Benchmark 2: Step 6 Official SWE-bench Historical (Hist-Train-10 -> Unseen Hist-Holdout-10)
    train10_feats_list = build_public_defect_features(f2p, SWEBENCH_HISTORICAL_10_IDS)
    train10_feats = {f.task_id: f for f in train10_feats_list}
    holdout10_feats = build_public_defect_features(f2p, SWEBENCH_HIST_HOLDOUT_10_IDS)
    step6_dir = PROJECT_ROOT / "docs/results/phase5_step6_full_8groups"

    hist10_router_cmp: dict[str, Any] = {}
    for grp in ("D", "G_rand", "H", "H_meta"):
        wf_path = step6_dir / f"train10_archive_workflows_{grp}.json"
        if not wf_path.exists():
            continue
        arc, hist = _load_archive_from_workflows_json(wf_path, eval_hist, SWEBENCH_HISTORICAL_10_IDS)
        rep = evaluate_heldout_generalization(
            arc,
            eval_hist,
            holdout10_feats,
            train_eval_history=hist,
            train_features=train10_feats,
            include_learned_selector=True,
            learned_cost_lambdas={
                "learned_economy": 0.45,
                "learned_adaptive": 0.15,
                "learned_highrel": 0.03,
            },
        )
        pols = {k: _normalize_policy_summary(f2p, v) for k, v in rep["policies"].items()}
        hist10_router_cmp[grp] = {
            "static_best_accuracy": pols["static_best_accuracy"],
            "heuristic_v1_clean_feat": pols["adaptive_selector"],
            "learned_v2_economy": pols["learned_economy"],
            "learned_v2_adaptive": pols["learned_adaptive"],
            "learned_v2_highrel": pols["learned_highrel"],
            "mcnemar_v2_adp_vs_v1": mcnemar_exact_test(
                _paired_outcomes(pols["learned_adaptive"], SWEBENCH_HIST_HOLDOUT_10_IDS),
                _paired_outcomes(pols["adaptive_selector"], SWEBENCH_HIST_HOLDOUT_10_IDS),
            ),
        }
        print(
            f"  [Hist-Holdout-10 Group {grp}] StaticBest={pols['static_best_accuracy']['resolved']}/10@{pols['static_best_accuracy']['avg_tokens']:.0f} | "
            f"Heuristic_v1={pols['adaptive_selector']['resolved']}/10@{pols['adaptive_selector']['avg_tokens']:.0f} -> "
            f"Learned_v2[Eco={pols['learned_economy']['resolved']}/10@{pols['learned_economy']['avg_tokens']:.0f}, "
            f"Adp={pols['learned_adaptive']['resolved']}/10@{pols['learned_adaptive']['avg_tokens']:.0f}, "
            f"HiRel={pols['learned_highrel']['resolved']}/10@{pols['learned_highrel']['avg_tokens']:.0f}]",
            flush=True,
        )

    doc = {
        "config": {
            "elapsed_s": round(time.time() - t0, 2),
            "cache_scale64": {"hits": eval_scale64.hits, "misses": eval_scale64.misses},
            "cache_hist10": {"hits": eval_hist.hits, "misses": eval_hist.misses},
        },
        "holdout_24_router_comparison": scale64_router_cmp,
        "hist_holdout_10_router_comparison": hist10_router_cmp,
        "svg_path": str(svg_path_24.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "exp8a_learned_router_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"[EXP 8A DONE in {doc['config']['elapsed_s']}s] -> {out_dir / 'exp8a_learned_router_summary.json'} "
        f"| cache64={eval_scale64.hits}H/{eval_scale64.misses}M, cache10={eval_hist.hits}H/{eval_hist.misses}M",
        flush=True,
    )
    return doc


def run_exp8b_multiseed_hist10(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    seeds_list: Sequence[int] = (42, 100, 2025),
    groups: Sequence[str] = ("C", "D", "G_rand", "H"),
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 4,
    smoke_min_progress: float = 0.42,
    scalar_beta: float = 8e-5,
) -> dict[str, Any]:
    """实验 8B：官方 SWE-bench Lite 历史真题 3 独立种子 × 4 消融组统计严谨性验证。"""
    print(
        f"\n========== [EXP 8B] 官方历史真题多种子统计严谨性实验 "
        f"(seeds={list(seeds_list)}, groups={list(groups)}, pop={pop_size}, gen={generations}) ==========",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    train_ids = list(SWEBENCH_HISTORICAL_10_IDS)
    holdout_ids = list(SWEBENCH_HIST_HOLDOUT_10_IDS)
    train_feats = {f.task_id: f for f in build_public_defect_features(f2p, train_ids)}
    holdout_feats = build_public_defect_features(f2p, holdout_ids)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_deep5 = yaml_seeds["wf_deep_5stage"]
    wf_max = build_flagship_max_workflow()
    seed_wfs = [wf_single, wf_min2, wf_base4, wf_deep5, wf_max]

    # 先评估静态基线在 Holdout-10 的逐题结果（全部命中缓存）
    static_ho: dict[str, dict[str, Any]] = {}
    for b_name, b_wf in (
        ("Group_A_SingleAgent", wf_single),
        ("Group_B_Standard4Stage", wf_base4),
        ("Group_B_Deep5Stage", wf_deep5),
    ):
        static_ho[b_name] = _summarize_stratified(f2p, evaluator.evaluate(b_wf, holdout_ids))

    partial_path = out_dir / "exp8b_multiseed_hist10_partial.json"
    runs_by_group: dict[str, list[dict[str, Any]]] = {g: [] for g in groups}
    if partial_path.exists():
        prev = json.loads(partial_path.read_text(encoding="utf-8"))
        for g in groups:
            if g in prev.get("runs_by_group", {}):
                runs_by_group[g] = list(prev["runs_by_group"][g])
        print(
            "  [RESUME] 已加载断点记录: "
            + ", ".join(f"{g}:{len(runs_by_group[g])}seeds" for g in groups),
            flush=True,
        )

    rng_offset = {"C": 0, "D": 1, "G_rand": 2, "H": 3}

    for sd in seeds_list:
        for grp in groups:
            if any(r["seed"] == sd for r in runs_by_group[grp]):
                print(f"  [SKIP] seed={sd} Group {grp} 已在断点中完成", flush=True)
                continue
            tg = time.time()
            print(f"\n--- [EXP 8B] Running seed={sd} | Group {grp} ---", flush=True)
            cfg = EngineConfig.for_experiment_group(
                grp,  # type: ignore[arg-type]
                population_size=pop_size,
                generations=generations,
                smoke_test_size=smoke_test_size,
                smoke_min_progress=smoke_min_progress,
                scalar_beta=scalar_beta,
                seed=sd,
            )
            mutator = FeedbackMutator(
                model_pool=HETERO_MODEL_POOL,
                rng=random.Random(sd + 800 + rng_offset.get(grp, 9)),
            )
            engine = EvolutionEngine(
                evaluator=evaluator,
                task_ids=train_ids,
                config=cfg,
                feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=3200.0),
                mutator=mutator,
            )
            res = engine.run(seed_wfs)
            audit = summarize_evolution_run(res, meta_search_tokens=res.meta_search_tokens, ref_max_tokens=10000.0)

            best_scalar = max(
                list(res.population) + list(res.archive.members),
                key=lambda i: scalar_reward(i, beta=cfg.scalar_beta),
            )
            deployed_front = [best_scalar] if grp == "C" else list(res.archive.members)
            deployed_pf = evaluate_pareto_front(deployed_front, ref_max_tokens=10000.0)

            if grp == "C":
                ho_c = _summarize_stratified(f2p, evaluator.evaluate(best_scalar.payload, holdout_ids))
                ho_eval = {
                    "static_best_accuracy": ho_c,
                    "learned_adaptive": ho_c,
                    "learned_highrel": ho_c,
                    "heuristic_v1": ho_c,
                }
            else:
                rep = evaluate_heldout_generalization(
                    res.archive,
                    evaluator,
                    holdout_feats,
                    train_eval_history=res.eval_cache,
                    train_features=train_feats,
                    scalar_beta=scalar_beta,
                    include_learned_selector=True,
                    learned_cost_lambdas={
                        "learned_economy": 0.45,
                        "learned_adaptive": 0.15,
                        "learned_highrel": 0.03,
                    },
                )
                pols = {k: _normalize_policy_summary(f2p, v) for k, v in rep["policies"].items()}
                ho_eval = {
                    "static_best_accuracy": pols["static_best_accuracy"],
                    "learned_adaptive": pols["learned_adaptive"],
                    "learned_highrel": pols["learned_highrel"],
                    "heuristic_v1": pols["adaptive_selector"],
                }

            rec = {
                "seed": sd,
                "group": grp,
                "elapsed_s": round(time.time() - tg, 2),
                "deployed_front_metrics": asdict(deployed_pf),
                "audit_archive": audit,
                "operator_effectiveness": analyze_operator_effectiveness(res),
                "holdout_10": ho_eval,
                "archive_points": [
                    {
                        "workflow_id": ind.workflow_id,
                        "resolved_rate": ind.objectives.resolved_rate,
                        "avg_tokens": ind.objectives.avg_tokens,
                        "lineage": res.lineage.get(ind.workflow_id, ""),
                    }
                    for ind in deployed_front
                ],
            }
            runs_by_group[grp].append(rec)
            partial_path.write_text(
                json.dumps(
                    {
                        "seeds": list(seeds_list),
                        "groups": list(groups),
                        "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
                        "runs_by_group": runs_by_group,
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(
                f"  [DONE seed={sd} Group {grp} in {rec['elapsed_s']}s] "
                f"Train_HV={deployed_pf.hypervolume:.4f} (best={deployed_pf.best_resolved_rate*100:.1f}%, n={deployed_pf.num_solutions}) | "
                f"Holdout-10: StaticBest={ho_eval['static_best_accuracy']['resolved']}/10@{ho_eval['static_best_accuracy']['avg_tokens']:.0f}, "
                f"LearnedAdp={ho_eval['learned_adaptive']['resolved']}/10@{ho_eval['learned_adaptive']['avg_tokens']:.0f}, "
                f"LearnedHiRel={ho_eval['learned_highrel']['resolved']}/10@{ho_eval['learned_highrel']['avg_tokens']:.0f} | "
                f"cache={evaluator.hits}H/{evaluator.misses}M",
                flush=True,
            )

    # 统计汇总（Mean ± Std, Cliff's delta, Wilcoxon, Pooled McNemar）
    agg_stats: dict[str, Any] = {}
    svg_fronts: dict[str, list[Individual]] = {}
    for grp in groups:
        recs = sorted(runs_by_group[grp], key=lambda r: r["seed"])
        hvs = [r["deployed_front_metrics"]["hypervolume"] for r in recs]
        tr_bests = [r["deployed_front_metrics"]["best_resolved_rate"] for r in recs]
        ho_st = [r["holdout_10"]["static_best_accuracy"]["resolved_rate"] for r in recs]
        ho_st_tok = [r["holdout_10"]["static_best_accuracy"]["avg_tokens"] for r in recs]
        ho_adp = [r["holdout_10"]["learned_adaptive"]["resolved_rate"] for r in recs]
        ho_adp_tok = [r["holdout_10"]["learned_adaptive"]["avg_tokens"] for r in recs]
        ho_hi = [r["holdout_10"]["learned_highrel"]["resolved_rate"] for r in recs]
        ho_hi_tok = [r["holdout_10"]["learned_highrel"]["avg_tokens"] for r in recs]
        sys_toks = [r["audit_archive"]["token_accounting"]["system_total_tokens"] for r in recs]

        agg_stats[grp] = {
            "seeds": [r["seed"] for r in recs],
            "train_deployed_hv": summarize_multiseed_metric(hvs),
            "train_best_rate": summarize_multiseed_metric(tr_bests),
            "holdout_static_best_rate": summarize_multiseed_metric(ho_st),
            "holdout_static_best_tokens": summarize_multiseed_metric(ho_st_tok),
            "holdout_learned_adp_rate": summarize_multiseed_metric(ho_adp),
            "holdout_learned_adp_tokens": summarize_multiseed_metric(ho_adp_tok),
            "holdout_learned_highrel_rate": summarize_multiseed_metric(ho_hi),
            "holdout_learned_highrel_tokens": summarize_multiseed_metric(ho_hi_tok),
            "system_total_tokens": summarize_multiseed_metric(sys_toks),
        }
        # 将全部种子的非支配前沿合并绘制代表包络
        all_pts = [
            Individual(
                f"{grp}_s{r['seed']}_{pt['workflow_id']}",
                ObjectiveVector(pt["resolved_rate"], pt["avg_tokens"]),
            )
            for r in recs
            for pt in r["archive_points"]
        ]
        svg_fronts[f"Group {grp} (3-Seed Mean HV={agg_stats[grp]['train_deployed_hv']['mean']:.3f})"] = all_pts

    # 成对非参数检验
    def _pooled_outcomes(grp: str, pol_key: str) -> list[bool]:
        out: list[bool] = []
        for r in sorted(runs_by_group[grp], key=lambda x: x["seed"]):
            out.extend(_paired_outcomes(r["holdout_10"][pol_key], holdout_ids))
        return out

    pairwise_tests: dict[str, Any] = {}
    for a, b in (("H", "C"), ("H", "D"), ("H", "G_rand"), ("D", "C"), ("G_rand", "D")):
        if a in runs_by_group and b in runs_by_group:
            hvs_a = [r["deployed_front_metrics"]["hypervolume"] for r in sorted(runs_by_group[a], key=lambda x: x["seed"])]
            hvs_b = [r["deployed_front_metrics"]["hypervolume"] for r in sorted(runs_by_group[b], key=lambda x: x["seed"])]
            ho_a = [r["holdout_10"]["learned_highrel"]["resolved_rate"] for r in sorted(runs_by_group[a], key=lambda x: x["seed"])]
            ho_b = [r["holdout_10"]["learned_highrel"]["resolved_rate"] for r in sorted(runs_by_group[b], key=lambda x: x["seed"])]
            pairwise_tests[f"{a}_vs_{b}"] = {
                "train_hv_cliffs_delta": cliffs_delta(hvs_a, hvs_b),
                "train_hv_wilcoxon": wilcoxon_signed_rank_test(hvs_a, hvs_b),
                "holdout_highrel_cliffs_delta": cliffs_delta(ho_a, ho_b),
                "holdout_pooled_mcnemar_highrel": mcnemar_exact_test(
                    _pooled_outcomes(a, "learned_highrel"),
                    _pooled_outcomes(b, "learned_highrel"),
                ),
                "holdout_pooled_mcnemar_static_best": mcnemar_exact_test(
                    _pooled_outcomes(a, "static_best_accuracy"),
                    _pooled_outcomes(b, "static_best_accuracy"),
                ),
            }

    # 同时补充 H vs 静态基线 A / B-4 / B-5 的 30 题次合并 McNemar 检验
    if "H" in runs_by_group:
        n_s = len(runs_by_group["H"])
        h_pool_hi = _pooled_outcomes("H", "learned_highrel")
        for b_name in ("Group_A_SingleAgent", "Group_B_Standard4Stage", "Group_B_Deep5Stage"):
            b_pool = _paired_outcomes(static_ho[b_name], holdout_ids) * n_s
            pairwise_tests[f"H_vs_{b_name}"] = {
                "holdout_pooled_mcnemar_highrel": mcnemar_exact_test(h_pool_hi, b_pool),
            }

    svg_path = render_pareto_front_svg(
        svg_fronts,
        out_dir / "exp8b_multiseed_hist10_pareto.svg",
        title="Official SWE-bench Hist-Train-10: 3-Seed Pareto Envelope (C / D / G_rand / H)",
        ref_max_tokens=10000.0,
    )

    doc = {
        "config": {
            "seeds": list(seeds_list),
            "groups": list(groups),
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "smoke_min_progress": smoke_min_progress,
            "scalar_beta": scalar_beta,
            "elapsed_s": round(time.time() - t0, 2),
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
        },
        "static_baselines_holdout10": static_ho,
        "aggregate_stats_by_group": agg_stats,
        "pairwise_nonparametric_tests": pairwise_tests,
        "runs_by_group": runs_by_group,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "exp8b_multiseed_hist10_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[EXP 8B DONE in {doc['config']['elapsed_s']}s] -> {out_dir / 'exp8b_multiseed_hist10_summary.json'}", flush=True)
    return doc


def run_exp8c_scale64_v2_retest(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    groups: Sequence[str] = ("D", "H"),
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 8,
    smoke_min_progress: float = 0.48,
    scalar_beta: float = 8e-5,
    seed: int = 100,
) -> dict[str, Any]:
    """实验 8C：64 题大样本 (Train-40 -> Unseen Holdout-24) v2 机制修复后双组靶向复测 (D_v2 vs H_v2, gen=3)。"""
    print(
        f"\n========== [EXP 8C] 64 题 v2 升级机制靶向复测 "
        f"(groups={list(groups)}, seed={seed}, pop={pop_size}, gen={generations}) ==========",
        flush=True,
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    train_ids = list(STRATIFIED_TRAIN_40_IDS)
    holdout_ids = list(STRATIFIED_HOLDOUT_24_IDS)
    train_feats = {f.task_id: f for f in build_public_defect_features(f2p, train_ids)}
    holdout_feats = build_public_defect_features(f2p, holdout_ids)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    seed_wfs = [
        build_single_agent_workflow(),
        yaml_seeds["wf_minimal_2stage"],
        yaml_seeds["wf_repair_baseline"],
        yaml_seeds["wf_deep_5stage"],
        build_flagship_max_workflow(),
    ]

    partial_path = out_dir / "exp8c_scale64_v2_partial.json"
    group_summaries: dict[str, Any] = {}
    if partial_path.exists():
        group_summaries = json.loads(partial_path.read_text(encoding="utf-8")).get("groups", {})
        print(f"  [RESUME] 已加载 8C 断点组: {sorted(group_summaries)}", flush=True)

    rng_offset = {"D": 1, "H": 2}
    svg_train: dict[str, list[Individual]] = {}
    svg_ho: dict[str, list[Individual]] = {}

    for grp in groups:
        if grp in group_summaries:
            print(f"  [SKIP] Group {grp}_v2 已在断点中完成", flush=True)
            for pt in group_summaries[grp]["deployed_solutions"]:
                svg_train.setdefault(f"Group {grp}_v2 (Train-40)", []).append(
                    Individual(pt["workflow_id"], ObjectiveVector(pt["resolved_rate"], pt["avg_tokens"]))
                )
            ho = group_summaries[grp]["holdout_24"]
            svg_ho[f"Group {grp}_v2 (Learned Router Curve)"] = [
                Individual(f"{grp}_Eco", ObjectiveVector(ho["learned_economy"]["resolved_rate"], ho["learned_economy"]["avg_tokens"])),
                Individual(f"{grp}_Adp", ObjectiveVector(ho["learned_adaptive"]["resolved_rate"], ho["learned_adaptive"]["avg_tokens"])),
                Individual(f"{grp}_HiRel", ObjectiveVector(ho["learned_highrel"]["resolved_rate"], ho["learned_highrel"]["avg_tokens"])),
            ]
            continue

        tg = time.time()
        print(f"\n--- [EXP 8C] Running Train-40 Group {grp}_v2 (seed={seed}, gen={generations}) ---", flush=True)
        cfg = EngineConfig.for_experiment_group(
            grp,  # type: ignore[arg-type]
            population_size=pop_size,
            generations=generations,
            smoke_test_size=smoke_test_size,
            smoke_min_progress=smoke_min_progress,
            scalar_beta=scalar_beta,
            seed=seed,
        )
        mutator = FeedbackMutator(
            model_pool=HETERO_MODEL_POOL,
            rng=random.Random(seed + 900 + rng_offset.get(grp, 9)),
        )
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=train_ids,
            config=cfg,
            feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2800.0),
            mutator=mutator,
        )
        res = engine.run(seed_wfs)
        audit = summarize_evolution_run(res, meta_search_tokens=res.meta_search_tokens, ref_max_tokens=10000.0)
        res.archive.save_json(out_dir / f"exp8c_train40_archive_{grp}_v2.json")
        (out_dir / f"exp8c_train40_archive_workflows_{grp}_v2.json").write_text(
            json.dumps(
                [ind.payload.model_dump(mode="json") for ind in res.archive.members],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        deployed_pf = evaluate_pareto_front(res.archive.members, ref_max_tokens=10000.0)
        svg_train[f"Group {grp}_v2 (Train-40)"] = list(res.archive.members)

        rep = evaluate_heldout_generalization(
            res.archive,
            evaluator,
            holdout_feats,
            train_eval_history=res.eval_cache,
            train_features=train_feats,
            scalar_beta=scalar_beta,
            include_learned_selector=True,
            learned_cost_lambdas={
                "learned_economy": 0.45,
                "learned_adaptive": 0.15,
                "learned_highrel": 0.03,
            },
        )
        pols = {k: _normalize_policy_summary(f2p, v) for k, v in rep["policies"].items()}

        deployed_details = []
        for ind in res.archive.members:
            ev_tr = _summarize_stratified(f2p, evaluator.evaluate(ind.payload, train_ids))
            deployed_details.append(
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [
                        f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}(max={n.max_tokens})"
                        for n in ind.payload.nodes
                    ],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                    "by_repo": ev_tr["by_repo"],
                    "by_layer": ev_tr["by_layer"],
                }
            )

        group_summaries[grp] = {
            "group": f"{grp}_v2",
            "seed": seed,
            "elapsed_s": round(time.time() - tg, 2),
            "deployed_front_metrics": asdict(deployed_pf),
            "audit_archive": audit,
            "operator_effectiveness": analyze_operator_effectiveness(res),
            "deployed_solutions": deployed_details,
            "lineage": res.lineage,
            "holdout_24": {
                "static_best_accuracy": pols["static_best_accuracy"],
                "heuristic_v1": pols["adaptive_selector"],
                "learned_economy": pols["learned_economy"],
                "learned_adaptive": pols["learned_adaptive"],
                "learned_highrel": pols["learned_highrel"],
            },
            "learned_routing_details": rep.get("learned_routing_details", {}),
        }
        svg_ho[f"Group {grp}_v2 (Learned Router Curve)"] = [
            Individual(f"{grp}_Eco", ObjectiveVector(pols["learned_economy"]["resolved_rate"], pols["learned_economy"]["avg_tokens"])),
            Individual(f"{grp}_Adp", ObjectiveVector(pols["learned_adaptive"]["resolved_rate"], pols["learned_adaptive"]["avg_tokens"])),
            Individual(f"{grp}_HiRel", ObjectiveVector(pols["learned_highrel"]["resolved_rate"], pols["learned_highrel"]["avg_tokens"])),
        ]
        partial_path.write_text(
            json.dumps(
                {
                    "seed": seed,
                    "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
                    "groups": group_summaries,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            f"  [EXP 8C Group {grp}_v2 DONE in {group_summaries[grp]['elapsed_s']}s] "
            f"Train_HV={deployed_pf.hypervolume:.4f} (best={deployed_pf.best_resolved_rate*100:.1f}%, n={deployed_pf.num_solutions}) | "
            f"Holdout-24: StaticBest={pols['static_best_accuracy']['resolved']}/24 ({pols['static_best_accuracy']['resolved_rate']*100:.1f}%)@{pols['static_best_accuracy']['avg_tokens']:.0f} | "
            f"Heuristic_v1={pols['adaptive_selector']['resolved']}/24@{pols['adaptive_selector']['avg_tokens']:.0f} | "
            f"Learned_v2[Adp={pols['learned_adaptive']['resolved']}/24@{pols['learned_adaptive']['avg_tokens']:.0f}, "
            f"HiRel={pols['learned_highrel']['resolved']}/24@{pols['learned_highrel']['avg_tokens']:.0f}] | "
            f"cache={evaluator.hits}H/{evaluator.misses}M",
            flush=True,
        )

    mcnemar_cmp: dict[str, Any] = {}
    if "D" in group_summaries and "H" in group_summaries:
        for pk in ("static_best_accuracy", "learned_adaptive", "learned_highrel"):
            mcnemar_cmp[f"H_v2_vs_D_v2__{pk}"] = mcnemar_exact_test(
                _paired_outcomes(group_summaries["H"]["holdout_24"][pk], holdout_ids),
                _paired_outcomes(group_summaries["D"]["holdout_24"][pk], holdout_ids),
            )
    step7_path = PROJECT_ROOT / "docs/results/phase5_step7_scale64/step7_scale64_summary.json"
    if step7_path.exists():
        s7 = json.loads(step7_path.read_text(encoding="utf-8"))["unseen_holdout_24_comparison"]
        for grp in groups:
            if grp in group_summaries:
                for b_key in ("Group_A_SingleAgent", "Group_B_Deep5Stage", "Group_C_ScalarEvoMAS"):
                    mcnemar_cmp[f"{grp}_v2_highrel_vs_{b_key}"] = mcnemar_exact_test(
                        _paired_outcomes(group_summaries[grp]["holdout_24"]["learned_highrel"], holdout_ids),
                        _paired_outcomes(s7[b_key], holdout_ids),
                    )
        svg_ho["Group B-5 (Static 5-Stage)"] = [
            Individual("B5", ObjectiveVector(s7["Group_B_Deep5Stage"]["resolved_rate"], s7["Group_B_Deep5Stage"]["avg_tokens"]))
        ]
        svg_ho["Group C (Scalar EvoMAS)"] = [
            Individual("C", ObjectiveVector(s7["Group_C_ScalarEvoMAS"]["resolved_rate"], s7["Group_C_ScalarEvoMAS"]["avg_tokens"]))
        ]

    svg_tr_path = render_pareto_front_svg(
        svg_train,
        out_dir / "exp8c_train40_v2_D_vs_H.svg",
        title="Scale-64 Train-40 (v2 De-leaked Feedback + gen=3, seed=100): D_v2 vs H_v2",
        ref_max_tokens=10000.0,
    )
    svg_ho_path = render_pareto_front_svg(
        svg_ho,
        out_dir / "exp8c_holdout24_v2_D_vs_H.svg",
        title="Unseen Holdout-24 (v2 + Learned Router): D_v2 vs H_v2 vs Baselines",
        ref_max_tokens=10000.0,
    )

    doc = {
        "config": {
            "groups": list(groups),
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "smoke_min_progress": smoke_min_progress,
            "seed": seed,
            "elapsed_s": round(time.time() - t0, 2),
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
        },
        "groups": group_summaries,
        "mcnemar_tests": mcnemar_cmp,
        "svg_paths": {
            "train_40_svg": str(svg_tr_path.relative_to(PROJECT_ROOT)),
            "holdout_24_svg": str(svg_ho_path.relative_to(PROJECT_ROOT)),
        },
    }
    (out_dir / "exp8c_scale64_v2_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[EXP 8C DONE in {doc['config']['elapsed_s']}s] -> {out_dir / 'exp8c_scale64_v2_summary.json'}", flush=True)
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description="BugFixMAS 第八阶段严谨性深化实验驱动器")
    parser.add_argument(
        "--step",
        choices=["exp8a_learned_router", "exp8b_multiseed_hist10", "exp8c_scale64_v2_retest", "all"],
        required=True,
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 100, 2025])
    parser.add_argument("--groups", nargs="+", default=None)
    parser.add_argument("--pop-size", type=int, default=6)
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--seed", type=int, default=100)
    parser.add_argument("--max-out-tokens", type=int, default=2400)
    parser.add_argument("--max-rounds-cap", type=int, default=2)
    parser.add_argument("--cache-file", type=str, default=None)
    args = parser.parse_args()

    f2p = F2PPatchEvaluator()
    cache_path = Path(args.cache_file or (PROJECT_ROOT / "outputs/phase5_eval_cache.json"))
    out_dir = PROJECT_ROOT / "outputs/phase5_step8_rigor"

    base_eval = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        max_rounds_cap=args.max_rounds_cap,
        max_out_tokens=args.max_out_tokens,
        model_map=HETERO_MODEL_MAP,
    )
    eval_scale64 = PersistentDiskCacheEvaluator(
        base_eval,
        cache_file=cache_path,
        profile="hetero_scale64_v1",
        fallback_profiles=("hetero_hist_v2", "hetero_v1"),
    )
    eval_hist = PersistentDiskCacheEvaluator(
        base_eval,
        cache_file=cache_path,
        profile="hetero_hist_v2",
        fallback_profiles=("hetero_scale64_v1", "hetero_v1"),
    )

    if args.step in ("exp8a_learned_router", "all"):
        run_exp8a_learned_router(f2p, eval_scale64, eval_hist, out_dir)
    if args.step in ("exp8b_multiseed_hist10", "all"):
        run_exp8b_multiseed_hist10(
            f2p,
            eval_hist,
            out_dir,
            seeds_list=args.seeds,
            groups=args.groups or ("C", "D", "G_rand", "H"),
            pop_size=args.pop_size,
            generations=args.generations,
        )
    if args.step in ("exp8c_scale64_v2_retest", "all"):
        run_exp8c_scale64_v2_retest(
            f2p,
            eval_scale64,
            out_dir,
            groups=args.groups or ("D", "H"),
            pop_size=args.pop_size,
            generations=args.generations,
            seed=args.seed,
        )


if __name__ == "__main__":
    main()
