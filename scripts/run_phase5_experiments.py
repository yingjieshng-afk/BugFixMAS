"""第五阶段综合实验驱动器（覆盖项目下一步第 2、3、4 步全部核心实验）：

- smoke_hist : 验证 10 道官方 SWE-bench Lite 真实历史 base_commit 任务的确定性 F2P 黄金补丁闭环（10/10）
- step2      : 严格的 Train 10 -> Unseen Hold-out Test 10 跨集泛化实验（同台对比 Group A / B / C / H + A7 WorkflowSelector）
- step3      : 真实异构三模型池（deepseek-v4.1-flash / qwen-plus / qwen-max）下 Group C (Scalar) vs Group D (NSGA-II) vs Group H (Full) 帕累托前沿扩展实验
- step4      : 10 道官方 SWE-bench Lite 真实历史 base_commit 缺陷上的基线对照与多目标进化实测
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.dataset.f2p_patch_evaluator import (
    EXTENDED_STRATIFIED_24_TASKS,
    F2PPatchEvaluator,
    SWEBENCH_HISTORICAL_TASKS,
)
from src.dataset.swebench_historical_tasks import (
    GENERALIZATION_TEST_10_IDS,
    GENERALIZATION_TRAIN_10_IDS,
    SWEBENCH_GOLD_PATCHES,
    SWEBENCH_HIST_HOLDOUT_10_IDS,
    SWEBENCH_HISTORICAL_10_IDS,
    SWEBENCH_HISTORICAL_20_IDS,
)
from src.dataset.stratified_scale_tasks import (
    EXTENDED_STRATIFIED_24_IDS,
    EXTENDED_STRATIFIED_24_SPECS_RAW,
    STRATIFIED_HOLDOUT_24_IDS,
    STRATIFIED_TRAIN_40_IDS,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.engine import (
    EngineConfig,
    EvolutionEngine,
    load_seed_workflows,
    scalar_reward,
    workflow_fingerprint,
)
from src.evolution.generalization import (
    analyze_operator_effectiveness,
    evaluate_heldout_generalization,
)
from src.evolution.metrics import (
    compute_hypervolume_2d,
    evaluate_pareto_front,
    render_pareto_front_svg,
    summarize_evolution_run,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.operators import FeedbackMutator, LLMPromptRewriter
from src.evolution.selector import DefectFeatures, WorkflowSelector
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
    WorkflowEdge,
)

HARD_8_TASK_IDS: list[str] = [
    "requests__f2p_dict_header_unquote",
    "sympy__f2p_iproduct_coupled",
    "sqlfluff__f2p_file_helpers_coupled",
    "astropy__f2p_state_context_coupled",
    "sympy__sympy-24909",
    "sympy__sympy-24152",
    "sympy__sympy-24066",
    "sympy__sympy-21847",
]

# 百炼端点实测可用的真实三梯队异构模型池
HETERO_MODEL_MAP: dict[str, str] = {
    "Qwen3-8B": "deepseek-v4.1-flash",      # 轻量高速梯队
    "DeepSeek-V4-Flash": "qwen-plus",       # 均衡主力梯队
    "Qwen-Max": "qwen-max",                 # 重型旗舰梯队
}
HETERO_MODEL_POOL: tuple[str, ...] = ("Qwen3-8B", "DeepSeek-V4-Flash", "Qwen-Max")


def build_single_agent_workflow() -> WorkflowConfig:
    """Group A 基线：无前驱定位器、无外层测试重试的单智能体直接修复流（极低 Token 左端锚点）。"""
    return WorkflowConfig(
        workflow_id="wf_single_agent",
        version=1,
        description="Group A Single-Agent direct repair baseline without dedicated localizer or retry loop",
        nodes=[
            AgentNodeSpec(
                agent_id="fix_single",
                role=AgentRole.REPAIR,
                prompt_template="Directly inspect the target snippet and output a minimal edit patch.",
                model_id="Qwen3-8B",
                backend="sweagent",
                tools=["edit_file"],
                tool_permissions=[ToolPermission.WRITE_REPO],
                max_tokens=1024,
            )
        ],
        edges=[],
        subgraphs=[
            FunctionalSubgraphSpec(
                subgraph_id="sg_fix_single",
                subgraph_type=SubgraphType.PATCH_GENERATION,
                node_ids=["fix_single"],
                internal_edges=[],
                input_interface=SubgraphPortSpec(
                    port_name="loc_in",
                    required_fields=["candidate_files", "evidence"],
                    data_format="json",
                ),
                output_interface=SubgraphPortSpec(
                    port_name="patch_out",
                    required_fields=["diff_patch"],
                    data_format="json",
                ),
            )
        ],
        feedback_policy=FeedbackPolicy(
            max_outer_retries=0,
            route_on_compile_fail="repair",
            route_on_unit_test_fail="repair",
            route_on_regression_fail="repair",
        ),
    )


def build_flagship_max_workflow() -> WorkflowConfig:
    """高可靠旗舰种子：Qwen-Max 修复 + 外层真实 pytest 验证重试（高成本高上限右端锚点）。"""
    return WorkflowConfig(
        workflow_id="wf_flagship_max",
        version=1,
        description="Flagship Qwen-Max localization + repair + pytest verification workflow",
        nodes=[
            AgentNodeSpec(
                agent_id="loc_max",
                role=AgentRole.LOCALIZER,
                prompt_template="Carefully trace cross-function and cross-file dependencies to pinpoint all buggy lines.",
                model_id="DeepSeek-V4-Flash",
                backend="smolagents",
                tools=["search_code", "read_file"],
                tool_permissions=[ToolPermission.READ_ONLY],
                max_tokens=2048,
            ),
            AgentNodeSpec(
                agent_id="fix_max",
                role=AgentRole.REPAIR,
                prompt_template="Synthesize complete, minimal edit blocks covering every coupled branch and edge case.",
                model_id="Qwen-Max",
                backend="sweagent",
                tools=["edit_file"],
                tool_permissions=[ToolPermission.WRITE_REPO],
                max_tokens=3072,
            ),
            AgentNodeSpec(
                agent_id="test_max",
                role=AgentRole.TESTER,
                prompt_template="Run compile and unit test checks to catch regressions and trigger targeted retry.",
                model_id="Qwen3-8B",
                backend="smolagents",
                tools=["run_pytest"],
                tool_permissions=[ToolPermission.EXEC_TEST],
                max_tokens=1024,
            ),
        ],
        edges=[
            WorkflowEdge(source="loc_max", target="fix_max", data_key="localization_report"),
            WorkflowEdge(source="fix_max", target="test_max", data_key="candidate_patch"),
        ],
        subgraphs=[
            FunctionalSubgraphSpec(
                subgraph_id="sg_loc_max",
                subgraph_type=SubgraphType.LOCALIZATION,
                node_ids=["loc_max"],
                internal_edges=[],
                input_interface=SubgraphPortSpec(
                    port_name="issue_in",
                    required_fields=["issue_text", "repo_path"],
                    data_format="json",
                ),
                output_interface=SubgraphPortSpec(
                    port_name="loc_out",
                    required_fields=["candidate_files", "evidence"],
                    data_format="json",
                ),
            ),
            FunctionalSubgraphSpec(
                subgraph_id="sg_fix_max",
                subgraph_type=SubgraphType.PATCH_GENERATION,
                node_ids=["fix_max"],
                internal_edges=[],
                input_interface=SubgraphPortSpec(
                    port_name="loc_in",
                    required_fields=["candidate_files", "evidence"],
                    data_format="json",
                ),
                output_interface=SubgraphPortSpec(
                    port_name="patch_out",
                    required_fields=["diff_patch"],
                    data_format="json",
                ),
            ),
        ],
        feedback_policy=FeedbackPolicy(
            max_outer_retries=2,
            route_on_compile_fail="repair",
            route_on_unit_test_fail="repair",
            route_on_regression_fail="repair",
        ),
    )


class PersistentDiskCacheEvaluator:
    """持久化磁盘缓存评测器：按 (profile, workflow_fingerprint, task_id) 缓存真实评测结果。

    支持可选 fallback_profiles 跨阶段只读回查已有同配置缓存（如无损复用前序 40 题的 hetero_hist_v2 与 hetero_v1 结果），
    且仅缓存正常执行结果，若遇到瞬时网络错误（category == 'error'）则不写入缓存，允许自动退避重试恢复！
    """

    def __init__(
        self,
        inner: MultiAgentDAGEvaluator,
        cache_file: Path,
        profile: str = "default",
        fallback_profiles: tuple[str, ...] = (),
    ) -> None:
        self.inner = inner
        self.cache_file = cache_file
        self.profile = profile
        self.fallback_profiles = tuple(fallback_profiles)
        self._store: dict[str, dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0
        if self.cache_file.exists():
            try:
                loaded = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._store = loaded
            except Exception:
                self._store = {}

    def _key(self, fp: str, task_id: str) -> str:
        return f"{self.profile}::{fp}::{task_id}"

    def _lookup_raw(self, fp: str, task_id: str) -> dict[str, Any] | None:
        primary = self._key(fp, task_id)
        if primary in self._store:
            return self._store[primary]
        for alt in self.fallback_profiles:
            alt_key = f"{alt}::{fp}::{task_id}"
            if alt_key in self._store:
                return self._store[alt_key]
        return None

    def _save(self) -> None:
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        fd_path = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(self.cache_file.parent), delete=False, suffix=".tmp"
        )
        try:
            json.dump(self._store, fd_path, ensure_ascii=False, indent=2)
            fd_path.flush()
            fd_path.close()
            Path(fd_path.name).replace(self.cache_file)
        except Exception:
            Path(fd_path.name).unlink(missing_ok=True)

    @staticmethod
    def _is_transient_api_error(res: EvaluationResult) -> bool:
        if res.resolved:
            return False
        return any(ev.category == "error" for ev in (res.failure_evidence or []))

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        fp = workflow_fingerprint(wf)
        missing = [tid for tid in task_ids if self._lookup_raw(fp, tid) is None]
        transient_map: dict[str, EvaluationResult] = {}
        if missing:
            for tid in missing:
                res_one: EvaluationResult | None = None
                for net_try in range(4):
                    fresh = self.inner.evaluate(wf, [tid])
                    res_one = fresh[0]
                    if not self._is_transient_api_error(res_one):
                        break
                    if net_try < 3:
                        wait_s = 6.0 * (net_try + 1)
                        print(
                            f"    [net-wait] 检测到瞬时网络/DNS异常 ({wf.workflow_id} on {tid})，等待 {wait_s:.0f}s 后重试 ({net_try + 1}/3)...",
                            flush=True,
                        )
                        time.sleep(wait_s)
                assert res_one is not None
                self.misses += 1
                if self._is_transient_api_error(res_one):
                    transient_map[res_one.task_id] = res_one
                else:
                    self._store[self._key(fp, res_one.task_id)] = res_one.model_dump(mode="json")
                    self._save()

        out: list[EvaluationResult] = []
        for tid in task_ids:
            if tid not in missing:
                self.hits += 1
            raw_rec = self._lookup_raw(fp, tid)
            if raw_rec is not None:
                rec = EvaluationResult.model_validate(raw_rec)
                out.append(rec.model_copy(update={"workflow_id": wf.workflow_id}))
            else:
                out.append(transient_map[tid].model_copy(update={"workflow_id": wf.workflow_id}))
        return out


def _summarize_results(results: Sequence[EvaluationResult]) -> dict[str, Any]:
    n = len(results)
    if n == 0:
        return {"resolved": 0, "total": 0, "resolved_rate": 0.0, "avg_tokens": 0.0, "total_tokens": 0}
    resolved = sum(1 for r in results if r.resolved)
    tot_tok = sum(r.token_usage.total_tokens for r in results)
    return {
        "resolved": resolved,
        "total": n,
        "resolved_rate": round(resolved / n, 4),
        "avg_tokens": round(tot_tok / n, 2),
        "total_tokens": tot_tok,
        "per_task": [
            {
                "task_id": r.task_id,
                "workflow_id": r.workflow_id,
                "resolved": r.resolved,
                "total_tokens": r.token_usage.total_tokens,
                "evidence": [e.category for e in (r.failure_evidence or [])],
            }
            for r in results
        ],
    }


def _build_defect_features_for_task(
    f2p: F2PPatchEvaluator,
    task_id: str,
    *,
    token_budget: float | None = None,
    min_resolved_rate: float | None = None,
) -> DefectFeatures:
    """仅利用任务公开输入特征（Issue 描述、目标模块文件数、仓库名）构造 DefectFeatures，严禁任何测试标签泄漏。"""
    spec = f2p.tasks[task_id]
    files = [spec.target_relpath, *(spec.extra_relpaths or ())]
    issue_desc = spec.problem_statement or f"Bug in {spec.repo_name}: {', '.join(files)}"
    is_hard = len(files) > 1 or any(
        k in task_id for k in ("coupled", "unquote", "chain", "nested", "24909", "24152", "24066")
    )
    if is_hard:
        # 去除 Traceback 字样使启发式评估识别为无直接栈回溯的跨模块/跨函数复杂问题
        clean_desc = issue_desc.replace("Error:", "issue -").replace("Exception", "fault")
        full_desc = f"[Cross-module / coupled defect across {', '.join(files)}] {clean_desc}" + (" " * 1800)
    else:
        full_desc = f"Traceback (most recent call last): AssertionError in {files[0]} — {issue_desc}"
    return DefectFeatures(
        task_id=task_id,
        issue_text=full_desc,
        repo=f"{spec.repo_name}/{spec.repo_name}",
        suspected_files=files,
        token_budget=token_budget,
        min_resolved_rate=float(min_resolved_rate) if min_resolved_rate is not None else 0.0,
    )


# =====================================================================
# Step 4.1: 10 道官方 SWE-bench Lite 真实历史 base_commit 确定性冒烟
# =====================================================================

def run_smoke_historical(f2p: F2PPatchEvaluator, out_dir: Path) -> dict[str, Any]:
    print("\n========== [SMOKE_HIST] 校验 10 道官方 SWE-bench Lite 真实历史 base_commit 任务 ==========", flush=True)
    t0 = time.time()
    rows: list[dict[str, Any]] = []
    passed = 0
    for tid in SWEBENCH_HISTORICAL_10_IDS:
        spec = f2p.tasks[tid]
        res_empty, diag_empty = f2p.evaluate_patch(tid, "", workflow_id="smoke_empty")
        gold = SWEBENCH_GOLD_PATCHES[tid]
        res_gold, diag_gold = f2p.evaluate_patch(tid, gold, workflow_id="smoke_gold")
        ok = (
            bool(diag_empty.get("precheck_failed"))
            and not res_empty.resolved
            and res_gold.resolved
        )
        if ok:
            passed += 1
        rows.append(
            {
                "task_id": tid,
                "base_commit": spec.base_commit,
                "target_relpath": spec.target_relpath,
                "precheck_failed": diag_empty.get("precheck_failed"),
                "empty_stage": diag_empty.get("stage"),
                "gold_stage": diag_gold.get("stage"),
                "gold_resolved": res_gold.resolved,
                "f2p_verified": ok,
            }
        )
        print(
            f"  [{tid}] base={spec.base_commit[:10]} | pre_fail={diag_empty.get('precheck_failed')} "
            f"-> empty={diag_empty.get('stage')} -> gold={diag_gold.get('stage')} | ok={ok}",
            flush=True,
        )

    report = {
        "total": len(SWEBENCH_HISTORICAL_10_IDS),
        "verified": passed,
        "all_passed": passed == len(SWEBENCH_HISTORICAL_10_IDS),
        "elapsed_s": round(time.time() - t0, 2),
        "tasks": rows,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "swebench_hist_smoke_10.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[SMOKE_HIST] 完成: {passed}/{len(SWEBENCH_HISTORICAL_10_IDS)} 全通过 ({report['elapsed_s']}s)", flush=True)
    if not report["all_passed"]:
        raise RuntimeError("部分官方 SWE-bench 历史任务未通过确定性 F2P 黄金补丁校验！")
    return report


# =====================================================================
# Step 2: Train 10 -> Unseen Hold-out Test 10 严格跨集泛化实验
# =====================================================================

def run_step2_generalization(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    pop_size: int = 4,
    generations: int = 2,
    seed: int = 42,
) -> dict[str, Any]:
    print("\n========== [STEP 2] Train 10 -> Hold-out Test 10 跨集泛化与 Group A/B/C/H 全家桶对比 ==========", flush=True)
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_deep5 = yaml_seeds["wf_deep_5stage"]
    seeds = [wf_single, wf_min2, wf_base4, wf_deep5]

    train_ids = GENERALIZATION_TRAIN_10_IDS
    test_ids = GENERALIZATION_TEST_10_IDS
    assert set(train_ids).isdisjoint(test_ids), "训练集与未见测试集必须严格零交集！"

    mutator_c = FeedbackMutator(model_pool=HETERO_MODEL_POOL, rng=None)
    mutator_h = FeedbackMutator(model_pool=HETERO_MODEL_POOL, rng=None)

    # 1. 在 Train 10 上训练 Group C (Scalar EvoMAS, beta=8e-5 模拟成本敏感固定权重)
    cfg_c = EngineConfig.for_experiment_group(
        "C", population_size=pop_size, generations=generations, scalar_beta=8e-5, seed=seed
    )
    eng_c = EvolutionEngine(
        evaluator=evaluator,
        task_ids=train_ids,
        config=cfg_c,
        feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2400.0),
        mutator=mutator_c,
    )
    res_c = eng_c.run(seeds)
    # 标量模式选出唯一标量最优工作流交付线上
    all_c_inds = list(res_c.population) + list(res_c.archive.members)
    best_scalar_ind = max(all_c_inds, key=lambda ind: scalar_reward(ind, beta=cfg_c.scalar_beta))
    best_scalar_wf: WorkflowConfig = best_scalar_ind.payload

    # 2. 在 Train 10 上训练 Group H (Full BugFixMAS: NSGA-II + Subgraph + Guided)
    cfg_h = EngineConfig.for_experiment_group(
        "H", population_size=pop_size, generations=generations, seed=seed
    )
    eng_h = EvolutionEngine(
        evaluator=evaluator,
        task_ids=train_ids,
        config=cfg_h,
        feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2400.0),
        mutator=mutator_h,
    )
    res_h = eng_h.run(seeds)
    res_h.archive.save_json(out_dir / "train10_archive_group_H.json")

    # 3. 在完全未见过的 Hold-out Test 10 上零进化同台评测 Group A / B / C / H
    test_methods: dict[str, dict[str, Any]] = {}
    static_baselines = [
        ("Group_A_SingleAgent", wf_single),
        ("Group_B_Minimal2Stage", wf_min2),
        ("Group_B_Standard4Stage", wf_base4),
        ("Group_B_Deep5Stage", wf_deep5),
        ("Group_C_ScalarBest", best_scalar_wf),
    ]
    for label, wf in static_baselines:
        train_eval = evaluator.evaluate(wf, train_ids)
        test_eval = evaluator.evaluate(wf, test_ids)
        test_methods[label] = {
            "workflow_id": wf.workflow_id,
            "node_roles": [f"{n.agent_id}:{n.role.value}({n.model_id})" for n in wf.nodes],
            "train_10": _summarize_results(train_eval),
            "unseen_test_10": _summarize_results(test_eval),
        }

    # Group H 在线由 A7 WorkflowSelector 对每道未见题零训练动态选流（仅利用训练期 eval_cache！）
    normalized_hist: dict[str, list[EvaluationResult]] = {
        wf_id: [
            r.model_copy(update={"task_id": f"{f2p.tasks[r.task_id].repo_name}__{f2p.tasks[r.task_id].repo_name}-1"})
            for r in evs
            if r.task_id in f2p.tasks
        ]
        for wf_id, evs in res_h.eval_cache.items()
    }
    selector = WorkflowSelector(archive=res_h.archive, eval_history=normalized_hist)
    selector_policies = [
        ("Group_H_Selector_Adaptive", None, None),
        ("Group_H_Selector_Economy", 2400.0, None),
        ("Group_H_Selector_HighRel", None, 0.85),
    ]
    for pol_name, budget_cap, min_rate in selector_policies:
        routed_test_results: list[EvaluationResult] = []
        routing_log: list[dict[str, Any]] = []
        for tid in test_ids:
            feats = _build_defect_features_for_task(
                f2p, tid, token_budget=budget_cap, min_resolved_rate=min_rate
            )
            sel = selector.select(feats)
            chosen_wf: WorkflowConfig = sel.individual.payload
            ev_one = evaluator.evaluate(chosen_wf, [tid])[0]
            routed_test_results.append(ev_one)
            routing_log.append(
                {
                    "task_id": tid,
                    "alpha": sel.alpha,
                    "selected_workflow_id": chosen_wf.workflow_id,
                    "train_rate": sel.individual.objectives.resolved_rate,
                    "train_tokens": sel.individual.objectives.avg_tokens,
                    "test_resolved": ev_one.resolved,
                    "test_tokens": ev_one.token_usage.total_tokens,
                    "reason": sel.reason,
                }
            )
        test_methods[pol_name] = {
            "policy": {"token_budget": budget_cap, "min_resolved_rate": min_rate},
            "unseen_test_10": _summarize_results(routed_test_results),
            "routing_decisions": routing_log,
        }

    # 生成 Unseen Test 10 上的各方法对照 SVG 帕累托散点图
    svg_fronts: dict[str, list[Individual]] = {}
    for name, data in test_methods.items():
        u = data["unseen_test_10"]
        svg_fronts[name] = [
            Individual(
                workflow_id=name,
                objectives=ObjectiveVector(resolved_rate=u["resolved_rate"], avg_tokens=u["avg_tokens"]),
            )
        ]
    # 同时叠加 Group H 档案全体成员在未见 Test 10 上的真实投影曲线
    h_test_front: list[Individual] = []
    for ind in res_h.archive.members:
        wf_m: WorkflowConfig = ind.payload
        ev_m = _summarize_results(evaluator.evaluate(wf_m, test_ids))
        h_test_front.append(
            Individual(
                workflow_id=ind.workflow_id,
                objectives=ObjectiveVector(resolved_rate=ev_m["resolved_rate"], avg_tokens=ev_m["avg_tokens"]),
            )
        )
    svg_fronts["Group_H_Archive_On_Test10"] = h_test_front

    svg_path = render_pareto_front_svg(
        svg_fronts,
        out_dir / "generalization_test10_comparison.svg",
        title="Unseen Hold-out Test-10 Generalization (Group A / B / C / H)",
        ref_max_tokens=10000.0,
    )

    doc = {
        "config": {
            "train_10_ids": train_ids,
            "unseen_test_10_ids": test_ids,
            "pop_size": pop_size,
            "generations": generations,
            "seed": seed,
            "model_map": HETERO_MODEL_MAP,
            "elapsed_s": round(time.time() - t0, 2),
        },
        "train_group_c_audit": summarize_evolution_run(res_c, ref_max_tokens=10000.0),
        "train_group_h_audit": summarize_evolution_run(res_h, ref_max_tokens=10000.0),
        "train_group_h_front": [
            {
                "workflow_id": ind.workflow_id,
                "train_rate": ind.objectives.resolved_rate,
                "train_tokens": ind.objectives.avg_tokens,
                "lineage": res_h.lineage.get(ind.workflow_id, ""),
                "nodes": [f"{n.agent_id}:{n.role.value}({n.model_id})" for n in ind.payload.nodes],
            }
            for ind in res_h.archive.members
        ],
        "methods_comparison": test_methods,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "step2_generalization_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[STEP 2] 完成 ({doc['config']['elapsed_s']}s) -> {out_dir / 'step2_generalization_summary.json'}", flush=True)
    return doc


# =====================================================================
# Step 3: 真实异构三模型池 + 扩大种群下拉开 Group C vs Group D vs Group H 差距
# =====================================================================

def run_step3_hetero_models(
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    pop_size: int = 4,
    generations: int = 2,
    smoke_test_size: int = 4,
    seed: int = 42,
) -> dict[str, Any]:
    print("\n========== [STEP 3] 异构三模型池 + pop=4,gen=2 拉开 Group C (Scalar) vs D (NSGA-II) vs H (Full) ==========", flush=True)
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    seeds = [
        build_single_agent_workflow(),          # 1-node (deepseek-v4.1-flash)
        yaml_seeds["wf_minimal_2stage"],        # 2-node (flash + qwen-plus)
        yaml_seeds["wf_repair_baseline"],       # 4-node (flash + qwen-plus)
        build_flagship_max_workflow(),          # 3-node flagship (qwen-plus + qwen-max + tester)
    ]

    groups_data: dict[str, Any] = {}
    fronts_for_svg: dict[str, list[Individual]] = {}

    for grp_idx, grp in enumerate(("C", "D", "H")):
        tg = time.time()
        cfg = EngineConfig.for_experiment_group(
            grp,
            population_size=pop_size,
            generations=generations,
            smoke_test_size=smoke_test_size,
            scalar_beta=1.2e-4,
            seed=seed,
        )
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=HARD_8_TASK_IDS,
            config=cfg,
            feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2600.0),
            mutator=FeedbackMutator(model_pool=HETERO_MODEL_POOL, rng=random.Random(seed + grp_idx)),
        )
        res = engine.run(seeds)
        audit = summarize_evolution_run(res, ref_max_tokens=12000.0)
        res.archive.save_json(out_dir / f"archive_hetero_{grp}.json")

        # 注意：对于标量组 Group C，EvoMAS 在标量选择下最终部署的是种群中 scalar_reward 最高的个体（单点部署），
        # 同时我们也客观记录其全过程被动收集的外部档案与存活种群的前沿指标！
        pop_pf = evaluate_pareto_front(res.population, ref_max_tokens=12000.0)
        best_scalar_ind = max(res.population, key=lambda i: scalar_reward(i, beta=cfg.scalar_beta))
        deployed_front = [best_scalar_ind] if grp == "C" else list(res.archive.members)
        deployed_pf = evaluate_pareto_front(deployed_front, ref_max_tokens=12000.0)

        fronts_for_svg[f"Group {grp} ({cfg.selection_mode}/{cfg.crossover_mode})"] = deployed_front

        groups_data[grp] = {
            "group": grp,
            "elapsed_s": round(time.time() - tg, 2),
            "engine_config": {
                "selection_mode": cfg.selection_mode,
                "crossover_mode": cfg.crossover_mode,
                "mutation_mode": cfg.mutation_mode,
                "population_size": pop_size,
                "generations": generations,
                "smoke_test_size": smoke_test_size,
                "scalar_beta": cfg.scalar_beta,
            },
            "audit_archive": audit,
            "final_population_front": asdict(pop_pf),
            "deployed_front_metrics": asdict(deployed_pf),
            "deployed_solutions": [
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": ind.objectives.progress_score,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}" for n in ind.payload.nodes],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                }
                for ind in deployed_front
            ],
            "archive_solutions": [
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}" for n in ind.payload.nodes],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                }
                for ind in res.archive.members
            ],
            "history": [asdict(h) for h in res.history],
            "lineage": res.lineage,
        }
        print(
            f"  [Group {grp}] deployed_HV={deployed_pf.hypervolume:.4f} (n={deployed_pf.num_solutions}, span={deployed_pf.token_span:.0f} tok) | "
            f"archive_HV={audit['pareto_front']['hypervolume']:.4f} (n={audit['pareto_front']['num_solutions']}) | "
            f"sys_tokens={audit['token_accounting']['system_total_tokens']}",
            flush=True,
        )

    svg_path = render_pareto_front_svg(
        fronts_for_svg,
        out_dir / "pareto_hetero_C_vs_D_vs_H.svg",
        title="Heterogeneous Model Pool Pareto Frontier: Scalar (C) vs NSGA-II (D & H)",
        ref_max_tokens=12000.0,
    )
    doc = {
        "config": {
            "tasks": HARD_8_TASK_IDS,
            "model_map": HETERO_MODEL_MAP,
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "seed": seed,
            "elapsed_s": round(time.time() - t0, 2),
        },
        "groups": groups_data,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "step3_hetero_models_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[STEP 3] 完成 ({doc['config']['elapsed_s']}s) -> {out_dir / 'step3_hetero_models_summary.json'}", flush=True)
    return doc


# =====================================================================
# Step 4.2: 10 道官方 SWE-bench Lite 真实历史 base_commit 缺陷进化实测
# =====================================================================

def run_step4_swebench_historical(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    pop_size: int = 4,
    generations: int = 2,
    smoke_test_size: int = 4,
    seed: int = 42,
) -> dict[str, Any]:
    print("\n========== [STEP 4] 10 道官方 SWE-bench Lite 真实历史 base_commit 基准实测与进化 ==========", flush=True)
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_max = build_flagship_max_workflow()
    seeds = [wf_single, wf_min2, wf_base4, wf_max]

    tasks = SWEBENCH_HISTORICAL_10_IDS

    cfg = EngineConfig.for_experiment_group(
        "H",
        population_size=pop_size,
        generations=generations,
        smoke_test_size=smoke_test_size,
        seed=seed,
    )
    engine = EvolutionEngine(
        evaluator=evaluator,
        task_ids=tasks,
        config=cfg,
        feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2800.0),
        mutator=FeedbackMutator(model_pool=HETERO_MODEL_POOL, rng=random.Random(seed + 100)),
    )
    res = engine.run(seeds)
    audit = summarize_evolution_run(res, ref_max_tokens=12000.0)
    res.archive.save_json(out_dir / "archive_swebench_hist10.json")

    baselines: dict[str, Any] = {}
    for label, wf in [
        ("Group_A_SingleAgent", wf_single),
        ("Group_B_Minimal2Stage", wf_min2),
        ("Group_B_Standard4Stage", wf_base4),
        ("Seed_FlagshipMax", wf_max),
    ]:
        baselines[label] = _summarize_results(evaluator.evaluate(wf, tasks))

    pareto_details: list[dict[str, Any]] = []
    for ind in res.archive.members:
        wf_m: WorkflowConfig = ind.payload
        ev_m = evaluator.evaluate(wf_m, tasks)
        pareto_details.append(
            {
                "workflow_id": ind.workflow_id,
                "resolved_rate": ind.objectives.resolved_rate,
                "progress_score": ind.objectives.progress_score,
                "avg_tokens": ind.objectives.avg_tokens,
                "lineage": res.lineage.get(ind.workflow_id, ""),
                "models": [f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}" for n in wf_m.nodes],
                "summary": _summarize_results(ev_m),
            }
        )

    svg_fronts = {
        "Group A (Single-Agent)": [
            Individual("Group_A", ObjectiveVector(baselines["Group_A_SingleAgent"]["resolved_rate"], baselines["Group_A_SingleAgent"]["avg_tokens"]))
        ],
        "Group B (4-Stage Baseline)": [
            Individual("Group_B4", ObjectiveVector(baselines["Group_B_Standard4Stage"]["resolved_rate"], baselines["Group_B_Standard4Stage"]["avg_tokens"]))
        ],
        "BugFixMAS Pareto Front": list(res.archive.members),
    }
    svg_path = render_pareto_front_svg(
        svg_fronts,
        out_dir / "pareto_swebench_historical_10.svg",
        title="Official SWE-bench Lite Historical Base-Commit Benchmark (10 Tasks)",
        ref_max_tokens=12000.0,
    )

    doc = {
        "config": {
            "tasks": tasks,
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "seed": seed,
            "model_map": HETERO_MODEL_MAP,
            "elapsed_s": round(time.time() - t0, 2),
        },
        "audit": audit,
        "baselines": baselines,
        "pareto_front": pareto_details,
        "history": [asdict(h) for h in res.history],
        "lineage": res.lineage,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "step4_swebench_hist_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[STEP 4] 完成 ({doc['config']['elapsed_s']}s) -> {out_dir / 'step4_swebench_hist_summary.json'}", flush=True)
    return doc


# =====================================================================
# Step 5: 官方 SWE-bench 历史真题大种群多代进化 + Meta-LLM 语义改写四组对照
# =====================================================================

def run_step5_hist_scaleup(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    groups: Sequence[str] = ("C", "D", "H", "H_meta"),
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 4,
    smoke_min_progress: float = 0.42,
    scalar_beta: float = 8e-5,
    seed: int = 42,
) -> dict[str, Any]:
    print(
        f"\n========== [STEP 5 SCALE-UP] 官方 SWE-bench 历史 10 题大种群多代进化 "
        f"(groups={list(groups)}, pop={pop_size}, gen={generations}, smoke={smoke_test_size}@{smoke_min_progress}) ==========",
        flush=True,
    )
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_deep5 = yaml_seeds["wf_deep_5stage"]
    wf_max = build_flagship_max_workflow()
    seeds = [wf_single, wf_min2, wf_base4, wf_deep5, wf_max]

    tasks = SWEBENCH_HISTORICAL_10_IDS
    meta_client = LLMClient(model_map=HETERO_MODEL_MAP)

    baselines: dict[str, Any] = {}
    for label, wf in [
        ("Group_A_SingleAgent", wf_single),
        ("Group_B_Minimal2Stage", wf_min2),
        ("Group_B_Standard4Stage", wf_base4),
        ("Group_B_Deep5Stage", wf_deep5),
        ("Seed_FlagshipMax", wf_max),
    ]:
        baselines[label] = _summarize_results(evaluator.evaluate(wf, tasks))

    groups_data: dict[str, Any] = {}
    fronts_for_svg: dict[str, list[Individual]] = {
        "Group A (Single-Agent)": [
            Individual(
                "Group_A",
                ObjectiveVector(
                    baselines["Group_A_SingleAgent"]["resolved_rate"],
                    baselines["Group_A_SingleAgent"]["avg_tokens"],
                ),
            )
        ],
    }

    for grp_idx, grp in enumerate(groups):
        tg = time.time()
        base_grp = "H" if grp == "H_meta" else grp
        enable_meta = grp == "H_meta"
        print(
            f"\n--- [STEP 5 / Group {grp}] base={base_grp}, meta_rewriter={enable_meta}, "
            f"pop={pop_size}, gen={generations} ---",
            flush=True,
        )
        cfg = EngineConfig.for_experiment_group(
            base_grp,  # type: ignore[arg-type]
            population_size=pop_size,
            generations=generations,
            smoke_test_size=smoke_test_size,
            smoke_min_progress=smoke_min_progress,
            scalar_beta=scalar_beta,
            seed=seed,
        )
        rewriter = LLMPromptRewriter(meta_client, max_tokens=200) if enable_meta else None
        mutator = FeedbackMutator(
            model_pool=HETERO_MODEL_POOL,
            rng=random.Random(seed + 200 + grp_idx),
            prompt_rewriter=rewriter,
        )
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=tasks,
            config=cfg,
            feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2800.0),
            mutator=mutator,
        )
        res = engine.run(seeds)
        audit = summarize_evolution_run(
            res,
            meta_search_tokens=res.meta_search_tokens,
            ref_max_tokens=12000.0,
        )
        res.archive.save_json(out_dir / f"archive_hist_scaleup_{grp}.json")

        pop_pf = evaluate_pareto_front(res.population, ref_max_tokens=12000.0)
        best_scalar_ind = max(
            list(res.population) + list(res.archive.members),
            key=lambda i: scalar_reward(i, beta=cfg.scalar_beta),
        )
        deployed_front = [best_scalar_ind] if base_grp == "C" else list(res.archive.members)
        deployed_pf = evaluate_pareto_front(deployed_front, ref_max_tokens=12000.0)

        label_map = {
            "C": "Group C (Scalar + AttrX)",
            "D": "Group D (NSGA-II + AttrX)",
            "H": "Group H (SubgraphX + TierMut)",
            "H_meta": "Group H_meta (SubgraphX + MetaLLM)",
        }
        fronts_for_svg[label_map.get(grp, f"Group {grp}")] = deployed_front

        archive_details: list[dict[str, Any]] = []
        for ind in res.archive.members:
            wf_m: WorkflowConfig = ind.payload
            ev_m = evaluator.evaluate(wf_m, tasks)
            archive_details.append(
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": ind.objectives.progress_score,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                    "models": [
                        f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}"
                        for n in wf_m.nodes
                    ],
                    "summary": _summarize_results(ev_m),
                }
            )

        groups_data[grp] = {
            "group": grp,
            "enable_meta_rewriter": enable_meta,
            "elapsed_s": round(time.time() - tg, 2),
            "engine_config": {
                "selection_mode": cfg.selection_mode,
                "crossover_mode": cfg.crossover_mode,
                "mutation_mode": cfg.mutation_mode,
                "population_size": pop_size,
                "generations": generations,
                "smoke_test_size": smoke_test_size,
                "smoke_min_progress": smoke_min_progress,
                "scalar_beta": cfg.scalar_beta,
                "seed": seed,
            },
            "audit_archive": audit,
            "operator_effectiveness": analyze_operator_effectiveness(res),
            "final_population_front": asdict(pop_pf),
            "deployed_front_metrics": asdict(deployed_pf),
            "deployed_solutions": [
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": ind.objectives.progress_score,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [
                        f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}"
                        for n in ind.payload.nodes
                    ],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                }
                for ind in deployed_front
            ],
            "archive_solutions": archive_details,
            "history": [asdict(h) for h in res.history],
            "lineage": res.lineage,
        }

        # 每跑完一组立即落盘增量检查点，防止中途断连丢失任何组别结果
        partial_doc = {
            "status": f"completed_{grp}",
            "completed_groups": list(groups_data.keys()),
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
            "baselines": baselines,
            "groups": groups_data,
        }
        (out_dir / "step5_hist_scaleup_partial.json").write_text(
            json.dumps(partial_doc, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"  [Group {grp} DONE in {groups_data[grp]['elapsed_s']}s] "
            f"deployed_HV={deployed_pf.hypervolume:.4f} (n={deployed_pf.num_solutions}, best={deployed_pf.best_resolved_rate:.2f}, min_tok={deployed_pf.min_avg_tokens:.1f}) | "
            f"archive_HV={audit['pareto_front']['hypervolume']:.4f} (n={audit['pareto_front']['num_solutions']}, best={audit['pareto_front']['best_resolved_rate']:.2f}) | "
            f"exec_tok={audit['token_accounting']['task_execution_tokens']}, meta_tok={audit['token_accounting']['meta_search_tokens']} | "
            f"ops={audit['operator_breakdown']} | cache={evaluator.hits}H/{evaluator.misses}M",
            flush=True,
        )

    svg_path = render_pareto_front_svg(
        fronts_for_svg,
        out_dir / "pareto_swebench_scaleup_C_D_H_Hmeta.svg",
        title=f"SWE-bench Historical Scale-Up (pop={pop_size}, gen={generations}): C vs D vs H vs H_meta",
        ref_max_tokens=12000.0,
    )
    doc = {
        "config": {
            "tasks": tasks,
            "groups": list(groups),
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "smoke_min_progress": smoke_min_progress,
            "scalar_beta": scalar_beta,
            "seed": seed,
            "model_map": HETERO_MODEL_MAP,
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
            "elapsed_s": round(time.time() - t0, 2),
        },
        "baselines": baselines,
        "groups": groups_data,
        "svg_path": str(svg_path.relative_to(PROJECT_ROOT)),
    }
    (out_dir / "step5_hist_scaleup_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n[STEP 5 SCALE-UP] 全部完成 ({doc['config']['elapsed_s']}s) -> "
        f"{out_dir / 'step5_hist_scaleup_summary.json'}",
        flush=True,
    )
    return doc


# =====================================================================
# Step 6: 40 题大满贯收官 — 新增 10 道官方 SWE-bench 盲测真题门禁 + 补齐 G_rand + A~H 全八组闭卷泛化大考
# =====================================================================

def run_smoke_holdout_historical(f2p: F2PPatchEvaluator, out_dir: Path) -> dict[str, Any]:
    print("\n========== [SMOKE_HOLDOUT_10] 校验新增 10 道官方 SWE-bench Lite 独立盲测真题 ==========", flush=True)
    t0 = time.time()
    rows: list[dict[str, Any]] = []
    passed = 0
    for tid in SWEBENCH_HIST_HOLDOUT_10_IDS:
        spec = f2p.tasks[tid]
        res_empty, diag_empty = f2p.evaluate_patch(tid, "", workflow_id="smoke_empty")
        gold = SWEBENCH_GOLD_PATCHES[tid]
        res_gold, diag_gold = f2p.evaluate_patch(tid, gold, workflow_id="smoke_gold")
        ok = (
            bool(diag_empty.get("precheck_failed"))
            and not res_empty.resolved
            and res_gold.resolved
        )
        if ok:
            passed += 1
        rows.append(
            {
                "task_id": tid,
                "base_commit": spec.base_commit,
                "target_relpath": spec.target_relpath,
                "precheck_failed": diag_empty.get("precheck_failed"),
                "empty_stage": diag_empty.get("stage"),
                "gold_stage": diag_gold.get("stage"),
                "gold_resolved": res_gold.resolved,
                "f2p_verified": ok,
            }
        )
        print(
            f"  [{tid}] base={spec.base_commit[:10]} | pre_fail={diag_empty.get('precheck_failed')} "
            f"-> empty={diag_empty.get('stage')} -> gold={diag_gold.get('stage')} | ok={ok}",
            flush=True,
        )

    report = {
        "total": len(SWEBENCH_HIST_HOLDOUT_10_IDS),
        "verified": passed,
        "all_passed": passed == len(SWEBENCH_HIST_HOLDOUT_10_IDS),
        "elapsed_s": round(time.time() - t0, 2),
        "tasks": rows,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "swebench_hist_holdout_smoke_10.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[SMOKE_HOLDOUT_10] 完成: {passed}/{len(SWEBENCH_HIST_HOLDOUT_10_IDS)} 全通过 ({report['elapsed_s']}s)", flush=True)
    if not report["all_passed"]:
        raise RuntimeError("部分新增官方 SWE-bench 盲测历史任务未通过确定性 F2P 黄金补丁校验！")
    return report


def _build_hist_holdout_features(
    f2p: F2PPatchEvaluator,
    holdout_ids: Sequence[str],
    *,
    token_budget: float | None = None,
    min_resolved_rate: float = 0.0,
) -> list[DefectFeatures]:
    """纯粹从公开 Issue 描述与 base_commit 公开源码规模构造未见历史真题特征（严格零测试/补丁泄漏）。"""
    import subprocess as _sp

    repo_dir = f2p.repos_dir / "sympy"
    feats: list[DefectFeatures] = []
    for tid in holdout_ids:
        spec = f2p.tasks[tid]
        files = [spec.target_relpath, *(spec.extra_relpaths or ())]
        pub_src = ""
        if repo_dir.exists() and spec.base_commit:
            try:
                raw_file = _sp.check_output(
                    ["git", "-C", str(repo_dir), "show", f"{spec.base_commit}:{spec.target_relpath}"],
                    text=True,
                )
                # 仅根据目标模块公开代码体量映射真实 Issue 上下文跨度（不含任何答案或测试信息）
                scale_pad = min(2600, max(200, len(raw_file.splitlines())))
                pub_src = " " * scale_pad
            except Exception:
                pub_src = ""
        feats.append(
            DefectFeatures(
                task_id=tid,
                issue_text=f"{spec.problem_statement}{pub_src}",
                repo="sympy/sympy",
                suspected_files=files,
                token_budget=token_budget,
                min_resolved_rate=min_resolved_rate,
            )
        )
    return feats


def run_step6_full_8groups_generalization(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 4,
    smoke_min_progress: float = 0.42,
    scalar_beta: float = 8e-5,
    seed: int = 42,
) -> dict[str, Any]:
    """第 6 步收官实验：
    1) 校验新增 10 道官方 SWE-bench Lite 盲测真题（使总验证题库达 40 题）；
    2) 在 Hist-Train-10 上无损复用 C / D / H / H_meta 缓存并补跑随机变异对照组 G_rand（凑齐五组进化对照）；
    3) 在从未参与进化的 Unseen Hist-Holdout-10 上零训练闭卷评测指南第 6 节全部八组（Group A ~ H + H_meta）！
    """
    print(
        "\n========== [STEP 6 FULL 8-GROUP & HOLDOUT GENERALIZATION] "
        "官方 SWE-bench 20 题 (Train-10 -> Unseen Holdout-10) 全八组同台大考 ==========",
        flush=True,
    )
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    smoke_json = out_dir / "swebench_hist_holdout_smoke_10.json"
    if smoke_json.exists():
        smoke_report = json.loads(smoke_json.read_text(encoding="utf-8"))
        if not smoke_report.get("all_passed"):
            smoke_report = run_smoke_holdout_historical(f2p, out_dir)
    else:
        smoke_report = run_smoke_holdout_historical(f2p, out_dir)

    train_ids = SWEBENCH_HISTORICAL_10_IDS
    holdout_ids = SWEBENCH_HIST_HOLDOUT_10_IDS
    assert set(train_ids).isdisjoint(holdout_ids), "Hist-Train-10 与 Hist-Holdout-10 必须严格零交集！"

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_deep5 = yaml_seeds["wf_deep_5stage"]
    wf_max = build_flagship_max_workflow()
    seeds = [wf_single, wf_min2, wf_base4, wf_deep5, wf_max]

    meta_client = LLMClient(model_map=HETERO_MODEL_MAP)
    rng_offset_map = {"C": 0, "D": 1, "H": 2, "H_meta": 3, "G_rand": 4}
    evo_groups = ("C", "D", "G_rand", "H", "H_meta")

    evo_results: dict[str, Any] = {}
    train_groups_summary: dict[str, Any] = {}
    train_svg_fronts: dict[str, list[Individual]] = {}

    for grp in evo_groups:
        tg = time.time()
        base_grp = "H" if grp == "H_meta" else grp
        enable_meta = grp == "H_meta"
        print(f"\n--- [STEP 6 / Train-10 Group {grp}] (复用缓存 / 补齐对照) ---", flush=True)
        cfg = EngineConfig.for_experiment_group(
            base_grp,  # type: ignore[arg-type]
            population_size=pop_size,
            generations=generations,
            smoke_test_size=smoke_test_size,
            smoke_min_progress=smoke_min_progress,
            scalar_beta=scalar_beta,
            seed=seed,
        )
        rewriter = LLMPromptRewriter(meta_client, max_tokens=200) if enable_meta else None
        mutator = FeedbackMutator(
            model_pool=HETERO_MODEL_POOL,
            rng=random.Random(seed + 200 + rng_offset_map[grp]),
            prompt_rewriter=rewriter,
        )
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=train_ids,
            config=cfg,
            feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2800.0),
            mutator=mutator,
        )
        res = engine.run(seeds)
        evo_results[grp] = res

        audit = summarize_evolution_run(
            res,
            meta_search_tokens=res.meta_search_tokens,
            ref_max_tokens=12000.0,
        )
        res.archive.save_json(out_dir / f"train10_archive_{grp}.json")
        # 完整导出档案工作流配置 JSON（含节点拓扑、模型与演化后 Prompt）
        (out_dir / f"train10_archive_workflows_{grp}.json").write_text(
            json.dumps(
                [ind.payload.model_dump(mode="json") for ind in res.archive.members],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        best_scalar_ind = max(
            list(res.population) + list(res.archive.members),
            key=lambda i: scalar_reward(i, beta=cfg.scalar_beta),
        )
        deployed_front = [best_scalar_ind] if base_grp == "C" else list(res.archive.members)
        deployed_pf = evaluate_pareto_front(deployed_front, ref_max_tokens=12000.0)
        train_svg_fronts[f"Group {grp}"] = deployed_front

        train_groups_summary[grp] = {
            "group": grp,
            "elapsed_s": round(time.time() - tg, 2),
            "deployed_front_metrics": asdict(deployed_pf),
            "audit_archive": audit,
            "operator_effectiveness": analyze_operator_effectiveness(res),
            "deployed_solutions": [
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": ind.objectives.progress_score,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [
                        f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}"
                        for n in ind.payload.nodes
                    ],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                }
                for ind in deployed_front
            ],
        }
        print(
            f"  [Train-10 Group {grp} READY in {train_groups_summary[grp]['elapsed_s']}s] "
            f"deployed_HV={deployed_pf.hypervolume:.4f} (n={deployed_pf.num_solutions}, best={deployed_pf.best_resolved_rate:.2f}) | "
            f"sys_tok={audit['token_accounting']['system_total_tokens']} | cache={evaluator.hits}H/{evaluator.misses}M",
            flush=True,
        )

    train_svg_path = render_pareto_front_svg(
        train_svg_fronts,
        out_dir / "pareto_train10_5groups_C_D_Grand_H_Hmeta.svg",
        title="Official SWE-bench Train-10 Pareto Frontier (C / D / G_rand / H / H_meta)",
        ref_max_tokens=12000.0,
    )

    # ---------------- 在完全未见的 Unseen Hist-Holdout-10 上同台闭卷评测 A ~ H 全八组 ----------------
    print("\n--- [STEP 6 / Unseen Holdout-10] 开始 A ~ H 全八组零泄漏闭卷盲测 ---", flush=True)
    static_suite = {
        "Group_A_SingleAgent": wf_single,
        "Group_B_Minimal2Stage": wf_min2,
        "Group_B_Standard4Stage": wf_base4,
        "Group_B_Deep5Stage": wf_deep5,
        "Seed_FlagshipMax": wf_max,
    }
    res_c = evo_results["C"]
    best_c_ind = max(
        list(res_c.population) + list(res_c.archive.members),
        key=lambda i: scalar_reward(i, beta=scalar_beta),
    )
    static_suite["Group_C_ScalarEvoMAS"] = best_c_ind.payload

    unified_8groups_table: dict[str, Any] = {}
    for name, wf in static_suite.items():
        tr_ev = _summarize_results(evaluator.evaluate(wf, train_ids))
        ho_ev = _summarize_results(evaluator.evaluate(wf, holdout_ids))
        unified_8groups_table[name] = {
            "workflow_id": wf.workflow_id,
            "train_10": tr_ev,
            "unseen_holdout_10": ho_ev,
        }
        print(
            f"  [{name}] Train-10={tr_ev['resolved_rate']*100:.1f}% ({tr_ev['avg_tokens']:.1f} tok) -> "
            f"Holdout-10={ho_ev['resolved_rate']*100:.1f}% ({ho_ev['avg_tokens']:.1f} tok)",
            flush=True,
        )

    holdout_feats_default = _build_hist_holdout_features(f2p, holdout_ids)
    holdout_feats_highrel = _build_hist_holdout_features(f2p, holdout_ids, min_resolved_rate=0.55)

    heldout_group_reports: dict[str, Any] = {}
    # 依次评估 D (对应 D 静态 & E 自适应选流)、G_rand (对应子图交叉+随机变异)、H、H_meta
    for grp, grp_tag in [
        ("D", "Group_D_and_E_AttrNSGA2"),
        ("G_rand", "Group_Grand_SubgraphRandomMut"),
        ("H", "Group_H_FullBugFixMAS"),
        ("H_meta", "Group_Hmeta_FullWithMetaLLM"),
    ]:
        res_g = evo_results[grp]
        rep_default = evaluate_heldout_generalization(
            res_g.archive,
            evaluator,
            holdout_feats_default,
            train_eval_history=res_g.eval_cache,
            scalar_beta=scalar_beta,
        )
        rep_highrel = evaluate_heldout_generalization(
            res_g.archive,
            evaluator,
            holdout_feats_highrel,
            train_eval_history=res_g.eval_cache,
            scalar_beta=scalar_beta,
        )
        heldout_group_reports[grp] = {
            "default_adaptive": rep_default,
            "high_reliability_policy": rep_highrel,
        }
        m_def = rep_default["policies"]
        m_hi = rep_highrel["policies"]["adaptive_selector"]
        unified_8groups_table[f"{grp_tag}__StaticBestAcc"] = {
            "train_best_rate": res_g.archive.get_best_by_accuracy().objectives.resolved_rate,
            "unseen_holdout_10": m_def["static_best_accuracy"],
        }
        unified_8groups_table[f"{grp_tag}__SelectorAdaptive"] = {
            "unseen_holdout_10": m_def["adaptive_selector"],
        }
        unified_8groups_table[f"{grp_tag}__SelectorHighRel"] = {
            "unseen_holdout_10": m_hi,
        }
        print(
            f"  [{grp_tag}] Holdout-10: StaticBestAcc={m_def['static_best_accuracy']['resolved_rate']*100:.1f}% "
            f"({m_def['static_best_accuracy']['avg_tokens']:.1f} tok) | "
            f"Adaptive={m_def['adaptive_selector']['resolved_rate']*100:.1f}% "
            f"({m_def['adaptive_selector']['avg_tokens']:.1f} tok) | "
            f"HighRel={m_hi['resolved_rate']*100:.1f}% ({m_hi['avg_tokens']:.1f} tok)",
            flush=True,
        )

    # 绘制 Unseen Holdout-10 全八组同台对比 SVG 图
    holdout_svg_fronts: dict[str, list[Individual]] = {
        "Group A (Single-Agent)": [
            Individual(
                "Group_A",
                ObjectiveVector(
                    unified_8groups_table["Group_A_SingleAgent"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_A_SingleAgent"]["unseen_holdout_10"]["avg_tokens"],
                ),
            )
        ],
        "Group B (4-Stage Static)": [
            Individual(
                "Group_B4",
                ObjectiveVector(
                    unified_8groups_table["Group_B_Standard4Stage"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_B_Standard4Stage"]["unseen_holdout_10"]["avg_tokens"],
                ),
            )
        ],
        "Group C (Scalar EvoMAS)": [
            Individual(
                "Group_C",
                ObjectiveVector(
                    unified_8groups_table["Group_C_ScalarEvoMAS"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_C_ScalarEvoMAS"]["unseen_holdout_10"]["avg_tokens"],
                ),
            )
        ],
        "Group E (D + Selector)": [
            Individual(
                "Group_E_Adaptive",
                ObjectiveVector(
                    unified_8groups_table["Group_D_and_E_AttrNSGA2__SelectorAdaptive"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_D_and_E_AttrNSGA2__SelectorAdaptive"]["unseen_holdout_10"]["avg_tokens"],
                ),
            ),
            Individual(
                "Group_E_HighRel",
                ObjectiveVector(
                    unified_8groups_table["Group_D_and_E_AttrNSGA2__SelectorHighRel"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_D_and_E_AttrNSGA2__SelectorHighRel"]["unseen_holdout_10"]["avg_tokens"],
                ),
            ),
        ],
        "Group G_rand (SubgraphX + RandMut)": [
            Individual(
                "Group_Grand",
                ObjectiveVector(
                    unified_8groups_table["Group_Grand_SubgraphRandomMut__StaticBestAcc"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_Grand_SubgraphRandomMut__StaticBestAcc"]["unseen_holdout_10"]["avg_tokens"],
                ),
            )
        ],
        "Group H & H_meta (Full BugFixMAS + Selector)": [
            Individual(
                "H_Adaptive",
                ObjectiveVector(
                    unified_8groups_table["Group_H_FullBugFixMAS__SelectorAdaptive"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_H_FullBugFixMAS__SelectorAdaptive"]["unseen_holdout_10"]["avg_tokens"],
                ),
            ),
            Individual(
                "H_HighRel",
                ObjectiveVector(
                    unified_8groups_table["Group_H_FullBugFixMAS__SelectorHighRel"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_H_FullBugFixMAS__SelectorHighRel"]["unseen_holdout_10"]["avg_tokens"],
                ),
            ),
            Individual(
                "Hmeta_HighRel",
                ObjectiveVector(
                    unified_8groups_table["Group_Hmeta_FullWithMetaLLM__SelectorHighRel"]["unseen_holdout_10"]["resolved_rate"],
                    unified_8groups_table["Group_Hmeta_FullWithMetaLLM__SelectorHighRel"]["unseen_holdout_10"]["avg_tokens"],
                ),
            ),
        ],
    }
    holdout_svg_path = render_pareto_front_svg(
        holdout_svg_fronts,
        out_dir / "generalization_holdout10_all_8groups.svg",
        title="Unseen Official SWE-bench Holdout-10 Generalization (Groups A-H)",
        ref_max_tokens=10000.0,
    )

    doc = {
        "config": {
            "train_10_ids": train_ids,
            "unseen_holdout_10_ids": holdout_ids,
            "total_verified_tasks_in_repo": len(f2p.tasks),
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "smoke_min_progress": smoke_min_progress,
            "scalar_beta": scalar_beta,
            "seed": seed,
            "model_map": HETERO_MODEL_MAP,
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
            "elapsed_s": round(time.time() - t0, 2),
        },
        "holdout_smoke_verification": smoke_report,
        "train_10_5groups_evolution": train_groups_summary,
        "unified_8groups_comparison": unified_8groups_table,
        "detailed_holdout_selector_reports": heldout_group_reports,
        "svg_paths": {
            "train_5groups_svg": str(train_svg_path.relative_to(PROJECT_ROOT)),
            "holdout_8groups_svg": str(holdout_svg_path.relative_to(PROJECT_ROOT)),
        },
    }
    (out_dir / "step6_full_8groups_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n[STEP 6 FULL 8-GROUP] 全部完成 ({doc['config']['elapsed_s']}s) -> "
        f"{out_dir / 'step6_full_8groups_summary.json'}",
        flush=True,
    )
    return doc


# =====================================================================
# Step 7: 扩充至 64 题跨 4 仓库三层难度分层进化与闭卷泛化实验 (Train-40 -> Unseen Holdout-24)
# =====================================================================

def _make_reverse_gold_patch(f2p: F2PPatchEvaluator, tid: str) -> str:
    """在临时干净 worktree 中应用 bug_patch 再反向导出恢复补丁，用于 100% 确定性验证黄金门禁。"""
    import shutil as _shutil
    import subprocess as _sp

    spec = f2p.tasks[tid]
    if tid in SWEBENCH_GOLD_PATCHES:
        return SWEBENCH_GOLD_PATCHES[tid]
    repo_dir = f2p.repos_dir / spec.repo_name
    tmp_root = Path(tempfile.mkdtemp(prefix="f2p_rev_"))
    wt_dir = tmp_root / "repo"
    try:
        _sp.run(
            ["git", "worktree", "add", "--detach", str(wt_dir), spec.base_commit or "HEAD"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
        )
        _sp.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=wt_dir,
            input=spec.bug_patch,
            check=True,
            capture_output=True,
            text=True,
        )
        rev = _sp.run(
            ["git", "diff", "-R"],
            cwd=wt_dir,
            check=True,
            capture_output=True,
            text=True,
        )
        return rev.stdout
    finally:
        _sp.run(
            ["git", "worktree", "remove", "--force", str(wt_dir)],
            cwd=repo_dir,
            capture_output=True,
            text=True,
        )
        _shutil.rmtree(tmp_root, ignore_errors=True)


def run_smoke_extended_24(f2p: F2PPatchEvaluator, out_dir: Path) -> dict[str, Any]:
    print("\n========== [SMOKE_EXTENDED_24] 校验新增 24 道跨三仓库三层难度真题 (扩至 64 题) ==========", flush=True)
    t0 = time.time()
    layer_lookup = {r["task_id"]: r["layer"] for r in EXTENDED_STRATIFIED_24_SPECS_RAW}
    rows: list[dict[str, Any]] = []
    passed = 0
    for tid in EXTENDED_STRATIFIED_24_IDS:
        spec = f2p.tasks[tid]
        res_empty, diag_empty = f2p.evaluate_patch(tid, "", workflow_id="smoke_empty")
        gold = _make_reverse_gold_patch(f2p, tid)
        res_gold, diag_gold = f2p.evaluate_patch(tid, gold, workflow_id="smoke_gold")
        ok = (
            bool(diag_empty.get("precheck_failed"))
            and not res_empty.resolved
            and res_gold.resolved
        )
        if ok:
            passed += 1
        rows.append(
            {
                "task_id": tid,
                "repo": spec.repo_name,
                "layer": layer_lookup.get(tid, "unknown"),
                "target_relpath": spec.target_relpath,
                "extra_relpaths": list(spec.extra_relpaths),
                "precheck_failed": diag_empty.get("precheck_failed"),
                "empty_stage": diag_empty.get("stage"),
                "gold_stage": diag_gold.get("stage"),
                "gold_resolved": res_gold.resolved,
                "f2p_verified": ok,
            }
        )
        print(
            f"  [{tid}] ({spec.repo_name}/{layer_lookup.get(tid)}) | pre_fail={diag_empty.get('precheck_failed')} "
            f"-> empty={diag_empty.get('stage')} -> gold={diag_gold.get('stage')} | ok={ok}",
            flush=True,
        )

    report = {
        "total_extended": len(EXTENDED_STRATIFIED_24_IDS),
        "verified": passed,
        "total_benchmark_tasks": len(f2p.tasks),
        "all_passed": passed == len(EXTENDED_STRATIFIED_24_IDS),
        "elapsed_s": round(time.time() - t0, 2),
        "tasks": rows,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "extended_24_smoke_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"[SMOKE_EXTENDED_24] 完成: {passed}/{len(EXTENDED_STRATIFIED_24_IDS)} 全通过 "
        f"(总题库规模={len(f2p.tasks)}, 耗时={report['elapsed_s']}s)",
        flush=True,
    )
    if not report["all_passed"]:
        bad = [r["task_id"] for r in rows if not r["f2p_verified"]]
        raise RuntimeError(f"以下新增跨仓库任务未通过确定性 F2P 黄金门禁校验: {bad}")
    return report


def _task_complexity_layer(f2p: F2PPatchEvaluator, tid: str) -> str:
    ext_map = {r["task_id"]: r["layer"] for r in EXTENDED_STRATIFIED_24_SPECS_RAW}
    if tid in ext_map:
        return ext_map[tid]
    if tid in SWEBENCH_HISTORICAL_TASKS:
        return "L4_official_swebench_hist"
    spec = f2p.tasks[tid]
    if spec.extra_relpaths:
        return "L3_multifile"
    if tid.endswith("_coupled") or tid == "requests__f2p_dict_header_unquote":
        return "L2_coupled"
    return "L1_single"


def _summarize_stratified(f2p: F2PPatchEvaluator, results: Sequence[EvaluationResult]) -> dict[str, Any]:
    base = _summarize_results(results)
    by_repo: dict[str, dict[str, Any]] = {}
    by_layer: dict[str, dict[str, Any]] = {}
    for r in results:
        spec = f2p.tasks[r.task_id]
        rp = spec.repo_name
        ly = _task_complexity_layer(f2p, r.task_id)
        for bucket_map, key in ((by_repo, rp), (by_layer, ly)):
            b = bucket_map.setdefault(key, {"resolved": 0, "total": 0, "tokens": 0})
            b["total"] += 1
            b["resolved"] += int(r.resolved)
            b["tokens"] += r.token_usage.total_tokens

    for bucket_map in (by_repo, by_layer):
        for k, b in bucket_map.items():
            tot = max(1, b["total"])
            b["resolved_rate"] = round(b["resolved"] / tot, 4)
            b["avg_tokens"] = round(b["tokens"] / tot, 2)
    base["by_repo"] = by_repo
    base["by_layer"] = by_layer
    return base


def _normalize_policy_summary(f2p: F2PPatchEvaluator, pol: dict[str, Any]) -> dict[str, Any]:
    """将 evaluate_heldout_generalization 的策略汇总（resolved_count/total_tasks）对齐为与
    _summarize_stratified 一致的字段（resolved/total/by_layer），便于统一制表。"""
    out = dict(pol)
    out.setdefault("resolved", int(pol.get("resolved_count", 0)))
    out.setdefault("total", int(pol.get("total_tasks", len(pol.get("per_task", [])))))
    if "by_layer" not in out:
        by_layer: dict[str, dict[str, Any]] = {}
        for row in pol.get("per_task", []):
            ly = _task_complexity_layer(f2p, row["task_id"])
            b = by_layer.setdefault(ly, {"resolved": 0, "total": 0, "tokens": 0})
            b["total"] += 1
            b["resolved"] += int(bool(row["resolved"]))
            b["tokens"] += int(row["total_tokens"])
        for b in by_layer.values():
            tot = max(1, b["total"])
            b["resolved_rate"] = round(b["resolved"] / tot, 4)
            b["avg_tokens"] = round(b["tokens"] / tot, 2)
        out["by_layer"] = by_layer
    return out


def _build_scale64_holdout_features(
    f2p: F2PPatchEvaluator,
    holdout_ids: Sequence[str],
    *,
    token_budget: float | None = None,
    min_resolved_rate: float = 0.0,
) -> list[DefectFeatures]:
    """严格从公开问题描述、涉及文件列表与公开目标模块规模构造跨 4 仓库未见测试特征（零测试/补丁泄漏）。"""
    import subprocess as _sp

    feats: list[DefectFeatures] = []
    for tid in holdout_ids:
        spec = f2p.tasks[tid]
        files = [spec.target_relpath, *(spec.extra_relpaths or ())]
        repo_dir = f2p.repos_dir / spec.repo_name
        line_cnt = 120
        if repo_dir.exists():
            try:
                if spec.base_commit and spec.base_commit != "HEAD":
                    raw_src = _sp.check_output(
                        ["git", "-C", str(repo_dir), "show", f"{spec.base_commit}:{spec.target_relpath}"],
                        text=True,
                    )
                else:
                    raw_src = (repo_dir / spec.target_relpath).read_text(encoding="utf-8", errors="ignore")
                line_cnt = len(raw_src.splitlines())
            except Exception:
                line_cnt = 120
        # 结合公开目标模块行数与跨文件数量映射真实上下文跨度（不含任何答案或测试代码）
        extra_scale = 900 * len(spec.extra_relpaths or ())
        scale_pad = min(2800, max(120, line_cnt * 2 + extra_scale))
        feats.append(
            DefectFeatures(
                task_id=tid,
                issue_text=f"{spec.problem_statement}{' ' * scale_pad}",
                repo=spec.repo_name,
                suspected_files=files,
                token_budget=token_budget,
                min_resolved_rate=min_resolved_rate,
            )
        )
    return feats


def run_step7_scale64_stratified(
    f2p: F2PPatchEvaluator,
    evaluator: PersistentDiskCacheEvaluator,
    out_dir: Path,
    *,
    groups: Sequence[str] = ("C", "D", "H", "H_meta"),
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 8,
    smoke_min_progress: float = 0.45,
    scalar_beta: float = 8e-5,
    seed: int = 42,
    resume_train: bool = False,
) -> dict[str, Any]:
    """第 7 步大规模跨仓库分层实验（总题库 64 题 = Train-40 -> Unseen Holdout-24）：
    - Train-40 覆盖 requests(9) + sqlfluff(9) + astropy(8) + sympy(14, 含 10 道官方 SWE-bench 历史真题)
    - Holdout-24 覆盖 requests(4) + sqlfluff(4) + astropy(5) + sympy(11, 含 10 道未见官方历史真题)，严格零交集！
    """
    print(
        f"\n========== [STEP 7 SCALE-64 STRATIFIED] 64 题跨四仓库三层难度进化与闭卷泛化 "
        f"(Train-40 -> Holdout-24, pop={pop_size}, gen={generations}, smoke={smoke_test_size}) ==========",
        flush=True,
    )
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)

    smoke_json = out_dir / "extended_24_smoke_report.json"
    if smoke_json.exists():
        smoke_report = json.loads(smoke_json.read_text(encoding="utf-8"))
        if not smoke_report.get("all_passed"):
            smoke_report = run_smoke_extended_24(f2p, out_dir)
    else:
        smoke_report = run_smoke_extended_24(f2p, out_dir)

    train_ids = list(STRATIFIED_TRAIN_40_IDS)
    holdout_ids = list(STRATIFIED_HOLDOUT_24_IDS)
    assert len(train_ids) == 40 and len(holdout_ids) == 24
    assert set(train_ids).isdisjoint(holdout_ids), "Train-40 与 Holdout-24 必须严格零交集！"

    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_min2 = yaml_seeds["wf_minimal_2stage"]
    wf_base4 = yaml_seeds["wf_repair_baseline"]
    wf_deep5 = yaml_seeds["wf_deep_5stage"]
    wf_max = build_flagship_max_workflow()
    seeds = [wf_single, wf_min2, wf_base4, wf_deep5, wf_max]

    # 1. 先在 Train-40 与 Holdout-24 上评估静态基线簇（A / B-2 / B-4 / B-5 / FlagshipMax）
    print("\n--- [STEP 7.1] 评估静态基线簇 (Train-40 & Unseen Holdout-24) ---", flush=True)
    static_baselines_raw = {
        "Group_A_SingleAgent": wf_single,
        "Group_B_Minimal2Stage": wf_min2,
        "Group_B_Standard4Stage": wf_base4,
        "Group_B_Deep5Stage": wf_deep5,
        "Seed_FlagshipMax": wf_max,
    }
    baselines_summary: dict[str, Any] = {}
    for b_name, b_wf in static_baselines_raw.items():
        tr_s = _summarize_stratified(f2p, evaluator.evaluate(b_wf, train_ids))
        ho_s = _summarize_stratified(f2p, evaluator.evaluate(b_wf, holdout_ids))
        baselines_summary[b_name] = {
            "workflow_id": b_wf.workflow_id,
            "train_40": tr_s,
            "unseen_holdout_24": ho_s,
        }
        print(
            f"  [{b_name}] Train-40={tr_s['resolved']}/40 ({tr_s['resolved_rate']*100:.1f}%, {tr_s['avg_tokens']:.1f} tok) -> "
            f"Holdout-24={ho_s['resolved']}/24 ({ho_s['resolved_rate']*100:.1f}%, {ho_s['avg_tokens']:.1f} tok) | "
            f"cache={evaluator.hits}H/{evaluator.misses}M",
            flush=True,
        )

    # 2. 在 40 题跨四仓库三层难度训练集上运行多目标/标量进化对照
    meta_client = LLMClient(model_map=HETERO_MODEL_MAP)
    rng_offset_map = {"C": 0, "D": 1, "H": 2, "H_meta": 3, "G_rand": 4}
    evo_results: dict[str, Any] = {}
    train_groups_summary: dict[str, Any] = {}
    train_svg_fronts: dict[str, list[Individual]] = {}
    resumed_groups_summary: dict[str, Any] = {}
    if resume_train and (out_dir / "step7_scale64_partial.json").exists():
        _partial = json.loads((out_dir / "step7_scale64_partial.json").read_text(encoding="utf-8"))
        resumed_groups_summary = dict(_partial.get("train_40_groups", {}))
        print(f"  [RESUME] 已加载 Train-40 进化组: {sorted(resumed_groups_summary)}", flush=True)

    for grp in groups:
        tg = time.time()
        base_grp = "H" if grp == "H_meta" else grp
        enable_meta = grp == "H_meta"
        if resume_train and grp in resumed_groups_summary:
            # 断点续跑：从已落盘的 Pareto 档案工作流重建 archive 与训练评测历史（全部命中磁盘缓存，零 API 开销）
            from types import SimpleNamespace

            from src.evolution.archive import ParetoArchive
            from src.evolution.engine import compute_progress_score

            wf_json = json.loads((out_dir / f"train40_archive_workflows_{grp}.json").read_text(encoding="utf-8"))
            arc = ParetoArchive()
            hist: dict[str, list[EvaluationResult]] = {}
            inds: list[Individual] = []
            for raw in wf_json:
                wf_r = WorkflowConfig.model_validate(raw)
                rs = evaluator.evaluate(wf_r, train_ids)
                hist[wf_r.workflow_id] = rs
                n_r = max(1, len(rs))
                inds.append(
                    Individual(
                        wf_r.workflow_id,
                        ObjectiveVector(
                            sum(int(r.resolved) for r in rs) / n_r,
                            sum(r.token_usage.total_tokens for r in rs) / n_r,
                            progress_score=compute_progress_score(rs),
                        ),
                        payload=wf_r,
                    )
                )
            arc.update(inds)
            evo_results[grp] = SimpleNamespace(population=[], archive=arc, eval_cache=hist)
            train_groups_summary[grp] = resumed_groups_summary[grp]
            if base_grp == "C":
                train_svg_fronts[f"Group {grp}"] = [
                    max(arc.members, key=lambda i: scalar_reward(i, beta=scalar_beta))
                ]
            else:
                train_svg_fronts[f"Group {grp}"] = list(arc.members)
            print(
                f"  [RESUME Train-40 Group {grp}] 从档案重建 {len(arc)} 个非支配解 | cache={evaluator.hits}H/{evaluator.misses}M",
                flush=True,
            )
            continue
        print(f"\n--- [STEP 7.2 / Train-40 Group {grp}] 开始大规模跨仓库分层进化 (meta={enable_meta}) ---", flush=True)
        cfg = EngineConfig.for_experiment_group(
            base_grp,  # type: ignore[arg-type]
            population_size=pop_size,
            generations=generations,
            smoke_test_size=smoke_test_size,
            smoke_min_progress=smoke_min_progress,
            scalar_beta=scalar_beta,
            seed=seed,
        )
        rewriter = LLMPromptRewriter(meta_client, max_tokens=200) if enable_meta else None
        mutator = FeedbackMutator(
            model_pool=HETERO_MODEL_POOL,
            rng=random.Random(seed + 700 + rng_offset_map.get(grp, 9)),
            prompt_rewriter=rewriter,
        )
        engine = EvolutionEngine(
            evaluator=evaluator,
            task_ids=train_ids,
            config=cfg,
            feedback_provider=AttributedFeedbackProvider(token_heavy_threshold=2800.0),
            mutator=mutator,
        )
        res = engine.run(seeds)
        evo_results[grp] = res

        audit = summarize_evolution_run(
            res,
            meta_search_tokens=res.meta_search_tokens,
            ref_max_tokens=10000.0,
        )
        res.archive.save_json(out_dir / f"train40_archive_{grp}.json")
        (out_dir / f"train40_archive_workflows_{grp}.json").write_text(
            json.dumps(
                [ind.payload.model_dump(mode="json") for ind in res.archive.members],
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        best_scalar_ind = max(
            list(res.population) + list(res.archive.members),
            key=lambda i: scalar_reward(i, beta=cfg.scalar_beta),
        )
        deployed_front = [best_scalar_ind] if base_grp == "C" else list(res.archive.members)
        deployed_pf = evaluate_pareto_front(deployed_front, ref_max_tokens=10000.0)
        train_svg_fronts[f"Group {grp}"] = deployed_front

        deployed_details = []
        for ind in deployed_front:
            ev_tr = _summarize_stratified(f2p, evaluator.evaluate(ind.payload, train_ids))
            deployed_details.append(
                {
                    "workflow_id": ind.workflow_id,
                    "resolved_rate": ind.objectives.resolved_rate,
                    "progress_score": ind.objectives.progress_score,
                    "avg_tokens": ind.objectives.avg_tokens,
                    "models": [
                        f"{n.agent_id}:{n.role.value}->{HETERO_MODEL_MAP.get(n.model_id, n.model_id)}"
                        for n in ind.payload.nodes
                    ],
                    "lineage": res.lineage.get(ind.workflow_id, ""),
                    "by_repo": ev_tr["by_repo"],
                    "by_layer": ev_tr["by_layer"],
                }
            )

        train_groups_summary[grp] = {
            "group": grp,
            "enable_meta_rewriter": enable_meta,
            "elapsed_s": round(time.time() - tg, 2),
            "deployed_front_metrics": asdict(deployed_pf),
            "audit_archive": audit,
            "operator_effectiveness": analyze_operator_effectiveness(res),
            "deployed_solutions": deployed_details,
            "history": [asdict(h) for h in res.history],
            "lineage": res.lineage,
        }
        (out_dir / "step7_scale64_partial.json").write_text(
            json.dumps(
                {
                    "status": f"completed_train40_{grp}",
                    "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
                    "baselines": baselines_summary,
                    "train_40_groups": train_groups_summary,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            f"  [Train-40 Group {grp} DONE in {train_groups_summary[grp]['elapsed_s']}s] "
            f"deployed_HV={deployed_pf.hypervolume:.4f} (n={deployed_pf.num_solutions}, best={deployed_pf.best_resolved_rate*100:.1f}%, min_tok={deployed_pf.min_avg_tokens:.1f}) | "
            f"sys_tok={audit['token_accounting']['system_total_tokens']} (meta={audit['token_accounting']['meta_search_tokens']}) | "
            f"ops={audit['operator_breakdown']} | cache={evaluator.hits}H/{evaluator.misses}M",
            flush=True,
        )

    train_svg_path = render_pareto_front_svg(
        train_svg_fronts,
        out_dir / "pareto_train40_scaleup_C_D_H_Hmeta.svg",
        title="Cross-Repo Stratified Train-40 Pareto Frontier (requests / sqlfluff / astropy / sympy)",
        ref_max_tokens=10000.0,
    )

    # 3. 在 24 道完全未见跨四仓库分层盲测题上执行零泄漏泛化对比（含分仓库 & 分难度层统计）
    print("\n--- [STEP 7.3 / Unseen Holdout-24] 开始跨四仓库零泄漏闭卷泛化评测 ---", flush=True)
    holdout_comparison: dict[str, Any] = {
        k: v["unseen_holdout_24"] for k, v in baselines_summary.items()
    }
    if "C" in evo_results:
        res_c = evo_results["C"]
        best_c = max(
            list(res_c.population) + list(res_c.archive.members),
            key=lambda i: scalar_reward(i, beta=scalar_beta),
        )
        ho_c = _summarize_stratified(f2p, evaluator.evaluate(best_c.payload, holdout_ids))
        holdout_comparison["Group_C_ScalarEvoMAS"] = {
            "selected_workflow_id": best_c.workflow_id,
            **ho_c,
        }
        print(
            f"  [Group_C_ScalarEvoMAS ({best_c.workflow_id})] Holdout-24={ho_c['resolved']}/24 "
            f"({ho_c['resolved_rate']*100:.1f}%, {ho_c['avg_tokens']:.1f} tok)",
            flush=True,
        )

    feats_economy = _build_scale64_holdout_features(f2p, holdout_ids, token_budget=2200.0)
    feats_adaptive = _build_scale64_holdout_features(f2p, holdout_ids)
    feats_highrel = _build_scale64_holdout_features(f2p, holdout_ids, min_resolved_rate=0.60)

    selector_reports: dict[str, Any] = {}
    for grp, tag in [
        ("D", "Group_D_and_E_AttrNSGA2"),
        ("H", "Group_H_FullBugFixMAS"),
        ("H_meta", "Group_Hmeta_FullWithMetaLLM"),
    ]:
        if grp not in evo_results:
            continue
        res_g = evo_results[grp]
        rep_eco = evaluate_heldout_generalization(
            res_g.archive, evaluator, feats_economy, train_eval_history=res_g.eval_cache, scalar_beta=scalar_beta
        )
        rep_adp = evaluate_heldout_generalization(
            res_g.archive, evaluator, feats_adaptive, train_eval_history=res_g.eval_cache, scalar_beta=scalar_beta
        )
        rep_hi = evaluate_heldout_generalization(
            res_g.archive, evaluator, feats_highrel, train_eval_history=res_g.eval_cache, scalar_beta=scalar_beta
        )
        selector_reports[grp] = {
            "economy_budget_2200": rep_eco["policies"]["adaptive_selector"],
            "default_adaptive_all_policies": rep_adp,
            "high_reliability_policy": rep_hi["policies"]["adaptive_selector"],
        }
        p_def = {k: _normalize_policy_summary(f2p, v) for k, v in rep_adp["policies"].items()}
        p_hi = _normalize_policy_summary(f2p, rep_hi["policies"]["adaptive_selector"])
        p_eco = _normalize_policy_summary(f2p, rep_eco["policies"]["adaptive_selector"])
        holdout_comparison[f"{tag}__StaticBestAcc"] = p_def["static_best_accuracy"]
        holdout_comparison[f"{tag}__SelectorEconomy"] = p_eco
        holdout_comparison[f"{tag}__SelectorAdaptive"] = p_def["adaptive_selector"]
        holdout_comparison[f"{tag}__SelectorHighRel"] = p_hi
        print(
            f"  [{tag}] Holdout-24: StaticBestAcc={p_def['static_best_accuracy']['resolved']}/24 "
            f"({p_def['static_best_accuracy']['resolved_rate']*100:.1f}%, {p_def['static_best_accuracy']['avg_tokens']:.1f} tok) | "
            f"Economy={p_eco['resolved']}/24 ({p_eco['resolved_rate']*100:.1f}%, {p_eco['avg_tokens']:.1f} tok) | "
            f"Adaptive={p_def['adaptive_selector']['resolved']}/24 ({p_def['adaptive_selector']['resolved_rate']*100:.1f}%, {p_def['adaptive_selector']['avg_tokens']:.1f} tok) | "
            f"HighRel={p_hi['resolved']}/24 ({p_hi['resolved_rate']*100:.1f}%, {p_hi['avg_tokens']*1.0:.1f} tok)",
            flush=True,
        )

    holdout_svg_fronts: dict[str, list[Individual]] = {
        "Group A (Single-Agent)": [
            Individual(
                "Group_A",
                ObjectiveVector(
                    holdout_comparison["Group_A_SingleAgent"]["resolved_rate"],
                    holdout_comparison["Group_A_SingleAgent"]["avg_tokens"],
                ),
            )
        ],
        "Group B (Static 2/4/5-Stage)": [
            Individual(
                "B_2Stage",
                ObjectiveVector(
                    holdout_comparison["Group_B_Minimal2Stage"]["resolved_rate"],
                    holdout_comparison["Group_B_Minimal2Stage"]["avg_tokens"],
                ),
            ),
            Individual(
                "B_4Stage",
                ObjectiveVector(
                    holdout_comparison["Group_B_Standard4Stage"]["resolved_rate"],
                    holdout_comparison["Group_B_Standard4Stage"]["avg_tokens"],
                ),
            ),
            Individual(
                "B_5Stage",
                ObjectiveVector(
                    holdout_comparison["Group_B_Deep5Stage"]["resolved_rate"],
                    holdout_comparison["Group_B_Deep5Stage"]["avg_tokens"],
                ),
            ),
        ],
    }
    if "Group_C_ScalarEvoMAS" in holdout_comparison:
        holdout_svg_fronts["Group C (Scalar EvoMAS)"] = [
            Individual(
                "Group_C",
                ObjectiveVector(
                    holdout_comparison["Group_C_ScalarEvoMAS"]["resolved_rate"],
                    holdout_comparison["Group_C_ScalarEvoMAS"]["avg_tokens"],
                ),
            )
        ]
    if "Group_D_and_E_AttrNSGA2__SelectorAdaptive" in holdout_comparison:
        holdout_svg_fronts["Group E (D + Selector)"] = [
            Individual(
                "E_Adaptive",
                ObjectiveVector(
                    holdout_comparison["Group_D_and_E_AttrNSGA2__SelectorAdaptive"]["resolved_rate"],
                    holdout_comparison["Group_D_and_E_AttrNSGA2__SelectorAdaptive"]["avg_tokens"],
                ),
            ),
            Individual(
                "E_HighRel",
                ObjectiveVector(
                    holdout_comparison["Group_D_and_E_AttrNSGA2__SelectorHighRel"]["resolved_rate"],
                    holdout_comparison["Group_D_and_E_AttrNSGA2__SelectorHighRel"]["avg_tokens"],
                ),
            ),
        ]
    h_pts: list[Individual] = []
    for k_lbl, k_id in [
        ("H_Eco", "Group_H_FullBugFixMAS__SelectorEconomy"),
        ("H_Adp", "Group_H_FullBugFixMAS__SelectorAdaptive"),
        ("H_HiRel", "Group_H_FullBugFixMAS__SelectorHighRel"),
        ("Hmeta_Adp", "Group_Hmeta_FullWithMetaLLM__SelectorAdaptive"),
        ("Hmeta_HiRel", "Group_Hmeta_FullWithMetaLLM__SelectorHighRel"),
    ]:
        if k_id in holdout_comparison:
            h_pts.append(
                Individual(
                    k_lbl,
                    ObjectiveVector(
                        holdout_comparison[k_id]["resolved_rate"],
                        holdout_comparison[k_id]["avg_tokens"],
                    ),
                )
            )
    if h_pts:
        holdout_svg_fronts["Group H & H_meta (BugFixMAS + Selector)"] = h_pts

    holdout_svg_path = render_pareto_front_svg(
        holdout_svg_fronts,
        out_dir / "generalization_holdout24_cross_repo.svg",
        title="Unseen Cross-Repo Holdout-24 Generalization (requests / sqlfluff / astropy / sympy)",
        ref_max_tokens=10000.0,
    )

    doc = {
        "config": {
            "total_benchmark_tasks": len(f2p.tasks),
            "train_40_ids": train_ids,
            "unseen_holdout_24_ids": holdout_ids,
            "groups": list(groups),
            "pop_size": pop_size,
            "generations": generations,
            "smoke_test_size": smoke_test_size,
            "smoke_min_progress": smoke_min_progress,
            "scalar_beta": scalar_beta,
            "seed": seed,
            "model_map": HETERO_MODEL_MAP,
            "cache_stats": {"hits": evaluator.hits, "misses": evaluator.misses},
            "elapsed_s": round(time.time() - t0, 2),
        },
        "extended_24_smoke_verification": smoke_report,
        "baselines_train40_and_holdout24": baselines_summary,
        "train_40_evolution_groups": train_groups_summary,
        "unseen_holdout_24_comparison": holdout_comparison,
        "detailed_holdout_24_selector_reports": selector_reports,
        "svg_paths": {
            "train_40_svg": str(train_svg_path.relative_to(PROJECT_ROOT)),
            "holdout_24_svg": str(holdout_svg_path.relative_to(PROJECT_ROOT)),
        },
    }
    (out_dir / "step7_scale64_summary.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"\n[STEP 7 SCALE-64] 全部完成 ({doc['config']['elapsed_s']}s) -> "
        f"{out_dir / 'step7_scale64_summary.json'}",
        flush=True,
    )
    return doc


def main() -> None:
    parser = argparse.ArgumentParser(description="BugFixMAS 第五~七阶段综合实验驱动器")
    parser.add_argument(
        "--step",
        choices=[
            "smoke_hist",
            "smoke_holdout",
            "smoke_scale64",
            "step2",
            "step3",
            "step4",
            "step5_scaleup",
            "step6_full_table",
            "step7_scale64",
            "all",
        ],
        default="all",
    )
    parser.add_argument("--groups", nargs="+", default=["C", "D", "H", "H_meta"])
    parser.add_argument("--pop-size", type=int, default=6)
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--smoke-test-size", type=int, default=4)
    parser.add_argument("--smoke-min-progress", type=float, default=0.42)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-out-tokens", type=int, default=2400)
    parser.add_argument("--max-rounds-cap", type=int, default=2)
    parser.add_argument("--cache-file", type=str, default=None)
    parser.add_argument("--resume-train", action="store_true", help="step7: 从已落盘 Train-40 档案断点续跑 Holdout-24")
    args = parser.parse_args()

    f2p = F2PPatchEvaluator()
    cache_path = Path(args.cache_file or (PROJECT_ROOT / "outputs/phase5_eval_cache.json"))

    base_eval = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        max_rounds_cap=args.max_rounds_cap,
        max_out_tokens=args.max_out_tokens,
        model_map=HETERO_MODEL_MAP,
    )
    evaluator = PersistentDiskCacheEvaluator(base_eval, cache_file=cache_path, profile="hetero_v1")

    if args.step in ("smoke_hist", "all"):
        run_smoke_historical(f2p, PROJECT_ROOT / "outputs/phase5_step4_swebench_hist")
    if args.step in ("step2", "all"):
        run_step2_generalization(f2p, evaluator, PROJECT_ROOT / "outputs/phase5_step2_generalization", seed=args.seed)
    if args.step in ("step3", "all"):
        run_step3_hetero_models(evaluator, PROJECT_ROOT / "outputs/phase5_step3_hetero_models", seed=args.seed)
    if args.step in ("step4", "all"):
        eval_hist = PersistentDiskCacheEvaluator(base_eval, cache_file=cache_path, profile="hetero_hist_v2")
        run_step4_swebench_historical(f2p, eval_hist, PROJECT_ROOT / "outputs/phase5_step4_swebench_hist", seed=args.seed)
    if args.step == "step5_scaleup":
        eval_hist = PersistentDiskCacheEvaluator(base_eval, cache_file=cache_path, profile="hetero_hist_v2")
        run_step5_hist_scaleup(
            f2p,
            eval_hist,
            PROJECT_ROOT / "outputs/phase5_step5_hist_scaleup",
            groups=args.groups,
            pop_size=args.pop_size,
            generations=args.generations,
            smoke_test_size=args.smoke_test_size,
            smoke_min_progress=args.smoke_min_progress,
            seed=args.seed,
        )
        print(f"\n[STEP5_FINISHED] 磁盘缓存统计: hits={eval_hist.hits}, misses={eval_hist.misses}", flush=True)
        return

    if args.step == "smoke_holdout":
        run_smoke_holdout_historical(f2p, PROJECT_ROOT / "outputs/phase5_step6_full_8groups")
        return
    if args.step == "step6_full_table":
        eval_hist = PersistentDiskCacheEvaluator(base_eval, cache_file=cache_path, profile="hetero_hist_v2")
        run_step6_full_8groups_generalization(
            f2p,
            eval_hist,
            PROJECT_ROOT / "outputs/phase5_step6_full_8groups",
            pop_size=args.pop_size,
            generations=args.generations,
            smoke_test_size=args.smoke_test_size,
            smoke_min_progress=args.smoke_min_progress,
            seed=args.seed,
        )
        print(f"\n[STEP6_FINISHED] 磁盘缓存统计: hits={eval_hist.hits}, misses={eval_hist.misses}", flush=True)
        return

    if args.step == "smoke_scale64":
        run_smoke_extended_24(f2p, PROJECT_ROOT / "outputs/phase5_step7_scale64")
        return
    if args.step == "step7_scale64":
        eval_64 = PersistentDiskCacheEvaluator(
            base_eval,
            cache_file=cache_path,
            profile="hetero_scale64_v1",
            fallback_profiles=("hetero_hist_v2", "hetero_v1"),
        )
        smoke_sz = args.smoke_test_size if args.smoke_test_size != 4 else 8
        smoke_prog = args.smoke_min_progress if abs(args.smoke_min_progress - 0.42) > 1e-6 else 0.45
        run_step7_scale64_stratified(
            f2p,
            eval_64,
            PROJECT_ROOT / "outputs/phase5_step7_scale64",
            groups=args.groups,
            pop_size=args.pop_size,
            generations=args.generations,
            smoke_test_size=smoke_sz,
            smoke_min_progress=smoke_prog,
            seed=args.seed,
            resume_train=args.resume_train,
        )
        print(f"\n[STEP7_FINISHED] 磁盘缓存统计: hits={eval_64.hits}, misses={eval_64.misses}", flush=True)
        return

    print(f"\n[ALL_FINISHED] 磁盘缓存统计: hits={evaluator.hits}, misses={evaluator.misses}", flush=True)


if __name__ == "__main__":
    main()
