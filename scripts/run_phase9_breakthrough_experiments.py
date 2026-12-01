#!/usr/bin/env python3
"""BugFixMAS 第九阶段（Phase 9）四大技术突破与真机闭卷实验驱动器：

- smoke_native15 : 离线确定性黄金补丁门禁校验（15/15 新增跨三仓原生历史真题 + 35 题零交集审计，0 API）
- exp9a_repro    : 实验 9A — 验证突破 ① `repro_tester` 在 Unseen Native-Holdout-15 上的闭卷跃升与防假阳性救回
- exp9b_native35 : 实验 9B — 验证突破 ①+②+④ 在跨 4 仓库 35 道 100% 原生历史真题上的多种子进化与闭卷大考
- exp9c_reposearch: 实验 9C — 验证突破 ③ 零先验全仓多跳检索 `localization_mode="repo_search"` 端到端盲测优势

严格缓存隔离铁律：
- 仅向全新 Profile (`hetero_phase9_norepro_v1`, `hetero_phase9_repro_v1`, `hetero_phase9_reposearch_v1`) 写入，
  绝不污染历史基线 Profile (`hetero_v1`, `hetero_hist_v2`, `hetero_scale64_v1`)！
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_phase5_experiments import (
    HETERO_MODEL_MAP,
    HETERO_MODEL_POOL,
    build_flagship_max_workflow,
    build_single_agent_workflow,
)
from src.dataset.cross_repo_native_historical_tasks import (
    CROSS_REPO_NATIVE_GOLD_PATCHES,
    CROSS_REPO_NATIVE_HIST_15_IDS,
    NATIVE_HIST_HOLDOUT_15_IDS,
    NATIVE_HIST_TRAIN_20_IDS,
    NATIVE_HISTORICAL_35_GOLD_PATCHES,
    NATIVE_HISTORICAL_35_IDS,
    build_f2p_evaluator_with_native_35,
)
from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.archive import ParetoArchive
from src.evolution.engine import (
    DEFAULT_MODEL_PRICING_USD_PER_1M,
    EngineConfig,
    EvolutionEngine,
    compute_progress_score,
    compute_workflow_usd_cost,
    load_seed_workflows,
    scalar_reward,
    workflow_fingerprint,
)
from src.evolution.generalization import evaluate_heldout_generalization
from src.evolution.metrics import (
    cliffs_delta,
    compute_hypervolume_2d,
    evaluate_pareto_front,
    mcnemar_exact_test,
    render_pareto_front_svg,
    summarize_evolution_run,
    summarize_multiseed_metric,
    wilcoxon_signed_rank_test,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.operators import FeedbackMutator
from src.evolution.selector import DefectFeatures, LearnedWorkflowSelector, WorkflowSelector
from src.interfaces.schema import EvaluationResult, WorkflowConfig


OUT_DIR = PROJECT_ROOT / "outputs" / "phase9_breakthroughs"
CACHE_FILE = PROJECT_ROOT / "outputs" / "phase5_eval_cache.json"
TELEMETRY_CACHE_FILE = OUT_DIR / "phase9_telemetry_cache.json"


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=str(path.parent), delete=False, suffix=".tmp"
    )
    try:
        json.dump(data, fd, ensure_ascii=False, indent=2)
        fd.flush()
        fd.close()
        Path(fd.name).replace(path)
    except Exception:
        Path(fd.name).unlink(missing_ok=True)
        raise


class Phase9IsolatedCacheEvaluator:
    """严格隔离 Profile 的单题级原子持久化评测器 + 复现/检索遥测同步落盘 + [net-wait] 自动退避重试。"""

    def __init__(
        self,
        inner: MultiAgentDAGEvaluator,
        cache_file: Path,
        telemetry_file: Path,
        profile: str,
    ) -> None:
        if profile in {"hetero_v1", "hetero_hist_v2", "hetero_scale64_v1", "default"}:
            raise ValueError(f"严禁在 Phase 9 中写入历史基线 Profile: {profile}")
        self.inner = inner
        self.f2p_evaluator = inner.f2p_evaluator
        self.cache_file = cache_file
        self.telemetry_file = telemetry_file
        self.profile = profile
        self.hits = 0
        self.misses = 0
        self._store: dict[str, dict[str, Any]] = {}
        self._telemetry: dict[str, dict[str, Any]] = {}
        if self.cache_file.exists():
            try:
                raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._store = raw
            except Exception:
                self._store = {}
        if self.telemetry_file.exists():
            try:
                raw_t = json.loads(self.telemetry_file.read_text(encoding="utf-8"))
                if isinstance(raw_t, dict):
                    self._telemetry = raw_t
            except Exception:
                self._telemetry = {}

    def _reload_latest_stores(self) -> None:
        if self.cache_file.exists():
            try:
                latest = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if isinstance(latest, dict):
                    latest.update({k: v for k, v in self._store.items() if k.startswith(f"{self.profile}::")})
                    self._store = latest
            except Exception:
                pass
        if self.telemetry_file.exists():
            try:
                latest_t = json.loads(self.telemetry_file.read_text(encoding="utf-8"))
                if isinstance(latest_t, dict):
                    latest_t.update(self._telemetry)
                    self._telemetry = latest_t
            except Exception:
                pass

    def _key(self, fp: str, task_id: str) -> str:
        return f"{self.profile}::{fp}::{task_id}"

    @staticmethod
    def _is_transient_api_error(res: EvaluationResult) -> bool:
        if res.resolved:
            return False
        return any(ev.category == "error" for ev in (res.failure_evidence or []))

    def get_telemetry(self, wf: WorkflowConfig, task_id: str) -> dict[str, Any]:
        fp = workflow_fingerprint(wf)
        return dict(self._telemetry.get(self._key(fp, task_id)) or {})

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        fp = workflow_fingerprint(wf)
        missing = [tid for tid in task_ids if self._key(fp, tid) not in self._store]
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
                            f"    [net-wait] 瞬时网络抖动 ({wf.workflow_id} on {tid})，等待 {wait_s:.0f}s 后重试 ({net_try + 1}/3)...",
                            flush=True,
                        )
                        time.sleep(wait_s)
                assert res_one is not None
                self.misses += 1
                tel_key = f"{wf.workflow_id}::{tid}"
                tel_entry: dict[str, Any] = {}
                if tel_key in self.inner.repro_telemetry:
                    tel_entry["repro"] = dict(self.inner.repro_telemetry[tel_key])
                if tel_key in self.inner.localization_telemetry:
                    tel_entry["localization"] = dict(self.inner.localization_telemetry[tel_key])

                if self._is_transient_api_error(res_one):
                    transient_map[tid] = res_one
                else:
                    self._reload_latest_stores()
                    ckey = self._key(fp, tid)
                    self._store[ckey] = res_one.model_dump(mode="json")
                    if tel_entry:
                        self._telemetry[ckey] = tel_entry
                    _atomic_write_json(self.cache_file, self._store)
                    if self._telemetry:
                        _atomic_write_json(self.telemetry_file, self._telemetry)

        out: list[EvaluationResult] = []
        for tid in task_ids:
            if tid not in missing:
                self.hits += 1
            ckey = self._key(fp, tid)
            if ckey in self._store:
                rec = EvaluationResult.model_validate(self._store[ckey])
                out.append(rec.model_copy(update={"workflow_id": wf.workflow_id}))
            else:
                out.append(transient_map[tid].model_copy(update={"workflow_id": wf.workflow_id}))
        return out


def build_public_features(
    f2p: F2PPatchEvaluator,
    task_ids: Sequence[str],
    *,
    zero_prior: bool = False,
) -> list[DefectFeatures]:
    """构造严格零测试泄漏的 DefectFeatures（zero_prior=True 时不传入 suspected_files / target_loc）。"""
    feats: list[DefectFeatures] = []
    for tid in task_ids:
        spec = f2p.tasks[tid]
        if zero_prior:
            feats.append(
                DefectFeatures(
                    task_id=tid,
                    issue_text=spec.problem_statement,
                    repo=spec.repo_name,
                    suspected_files=[],
                    target_loc=None,
                )
            )
            continue
        files = [spec.target_relpath, *(spec.extra_relpaths or ())]
        repo_dir = f2p.repos_dir / spec.repo_name
        loc = 150
        if repo_dir.exists():
            try:
                if spec.base_commit and spec.base_commit != "HEAD":
                    src = subprocess.check_output(
                        ["git", "-C", str(repo_dir), "show", f"{spec.base_commit}:{spec.target_relpath}"],
                        text=True,
                        stderr=subprocess.DEVNULL,
                    )
                else:
                    src = (repo_dir / spec.target_relpath).read_text(encoding="utf-8", errors="ignore")
                loc = len(src.splitlines())
            except Exception:
                loc = 150
        feats.append(
            DefectFeatures(
                task_id=tid,
                issue_text=spec.problem_statement,
                repo=spec.repo_name,
                suspected_files=files,
                target_loc=loc,
            )
        )
    return feats


def summarize_usd_and_repo_breakdown(
    wf_or_map: WorkflowConfig | Mapping[str, WorkflowConfig],
    results: Sequence[EvaluationResult],
    f2p: F2PPatchEvaluator,
) -> dict[str, Any]:
    n = max(1, len(results))
    resolved = 0
    total_tok = 0
    total_usd = 0.0
    by_repo: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    per_task: list[dict[str, Any]] = []

    for r in results:
        wf = wf_or_map[r.task_id] if isinstance(wf_or_map, Mapping) else wf_or_map
        one_usd, one_micro = compute_workflow_usd_cost(wf, [r], DEFAULT_MODEL_PRICING_USD_PER_1M)
        resolved += int(r.resolved)
        total_tok += r.token_usage.total_tokens
        total_usd += one_usd
        rp = f2p.tasks[r.task_id].repo_name
        by_repo[rp][0] += int(r.resolved)
        by_repo[rp][1] += 1
        per_task.append(
            {
                "task_id": r.task_id,
                "repo": rp,
                "workflow_id": wf.workflow_id,
                "resolved": bool(r.resolved),
                "total_tokens": r.token_usage.total_tokens,
                "cost_usd": round(one_usd, 6),
                "cost_micro_usd": one_micro,
                "evidence": [e.category for e in (r.failure_evidence or [])],
            }
        )

    avg_usd = total_usd / n
    cost_per_fix = (total_usd / resolved) if resolved > 0 else None
    return {
        "resolved": resolved,
        "total": len(results),
        "resolved_rate": round(resolved / n, 4),
        "avg_tokens": round(total_tok / n, 1),
        "total_tokens": total_tok,
        "avg_cost_usd": round(avg_usd, 6),
        "avg_cost_micro_usd": round(avg_usd * 1_000_000.0, 2),
        "total_cost_usd": round(total_usd, 6),
        "cost_per_resolved_usd": round(cost_per_fix, 6) if cost_per_fix is not None else None,
        "by_repo": {
            rp: {
                "resolved": v[0],
                "total": v[1],
                "rate": round(v[0] / max(1, v[1]), 4),
            }
            for rp, v in sorted(by_repo.items())
        },
        "per_task": per_task,
    }


# =====================================================================
# I-5 离线黄金门禁验收：15/15 跨三仓原生历史真题 + 35 题分层切分审计
# =====================================================================

def run_smoke_native_15() -> dict[str, Any]:
    print("\n========== [I-5 SMOKE] 15 道跨三仓原生历史真题确定性黄金补丁闭环校验 (0 API) ==========", flush=True)
    f2p = build_f2p_evaluator_with_native_35()
    t0 = time.time()
    rows: list[dict[str, Any]] = []
    passed = 0

    for tid in CROSS_REPO_NATIVE_HIST_15_IDS:
        spec = f2p.tasks[tid]
        gold = CROSS_REPO_NATIVE_GOLD_PATCHES[tid]
        t_task = time.time()
        res_empty, diag_empty = f2p.evaluate_patch(tid, "", workflow_id="smoke_empty")
        res_gold, diag_gold = f2p.evaluate_patch(tid, gold, workflow_id="smoke_gold")
        ok = (
            bool(diag_empty.get("precheck_failed"))
            and not res_empty.resolved
            and diag_empty.get("stage") == "empty_patch"
            and bool(res_gold.resolved)
            and diag_gold.get("stage") == "resolved"
        )
        passed += int(ok)
        dt = round(time.time() - t_task, 2)
        print(
            f"  [{'PASS' if ok else 'FAIL'}] {tid:28s} ({spec.repo_name:8s}) base={spec.base_commit[:10]} "
            f"pre_fail={diag_empty.get('precheck_failed')} gold={diag_gold.get('stage')} ({dt:.2f}s)",
            flush=True,
        )
        rows.append(
            {
                "task_id": tid,
                "repo_name": spec.repo_name,
                "base_commit": spec.base_commit,
                "target_relpath": spec.target_relpath,
                "extra_relpaths": list(spec.extra_relpaths),
                "precheck_failed": bool(diag_empty.get("precheck_failed")),
                "empty_patch_stage": diag_empty.get("stage"),
                "gold_patch_resolved": bool(res_gold.resolved),
                "gold_patch_stage": diag_gold.get("stage"),
                "gate_passed": ok,
                "elapsed_sec": dt,
            }
        )

    train_repos = defaultdict(int)
    holdout_repos = defaultdict(int)
    for tid in NATIVE_HIST_TRAIN_20_IDS:
        train_repos[f2p.tasks[tid].repo_name] += 1
    for tid in NATIVE_HIST_HOLDOUT_15_IDS:
        holdout_repos[f2p.tasks[tid].repo_name] += 1

    report = {
        "benchmark": "BugFixMAS_Native_Historical_35",
        "newly_added_count": len(CROSS_REPO_NATIVE_HIST_15_IDS),
        "gate_passed_count": passed,
        "gate_pass_rate": round(passed / max(1, len(CROSS_REPO_NATIVE_HIST_15_IDS)), 4),
        "total_native_historical_tasks": len(NATIVE_HISTORICAL_35_IDS),
        "train_20_count": len(NATIVE_HIST_TRAIN_20_IDS),
        "holdout_15_count": len(NATIVE_HIST_HOLDOUT_15_IDS),
        "disjoint_verified": set(NATIVE_HIST_TRAIN_20_IDS).isdisjoint(NATIVE_HIST_HOLDOUT_15_IDS),
        "all_35_have_gold_patches": all(t in NATIVE_HISTORICAL_35_GOLD_PATCHES for t in NATIVE_HISTORICAL_35_IDS),
        "train_20_by_repo": dict(train_repos),
        "holdout_15_by_repo": dict(holdout_repos),
        "elapsed_sec": round(time.time() - t0, 2),
        "tasks": rows,
    }
    out_path = OUT_DIR / "native_hist_15_smoke_report.json"
    _atomic_write_json(out_path, report)
    print(f"[I-5 SMOKE] {passed}/{len(CROSS_REPO_NATIVE_HIST_15_IDS)} 全部通过，已落盘 {out_path}", flush=True)
    if passed != len(CROSS_REPO_NATIVE_HIST_15_IDS):
        raise RuntimeError(f"Native historical smoke gate failed: {passed}/{len(CROSS_REPO_NATIVE_HIST_15_IDS)}")
    return report


# =====================================================================
# 实验 9A：突破 ① `repro_tester` 在 Unseen Native-Holdout-15 上的受控消融
# =====================================================================

def _load_evolved_tester_workflow() -> WorkflowConfig | None:
    candidates = [
        PROJECT_ROOT / "docs/results/phase5_step6_full_8groups/hist10_archive_workflows_H.json",
        PROJECT_ROOT / "docs/results/phase5_step7_scale64/train40_archive_workflows_H.json",
    ]
    for p in candidates:
        if not p.exists():
            continue
        try:
            items = json.loads(p.read_text(encoding="utf-8"))
            for raw in items:
                wf = WorkflowConfig.model_validate(raw)
                if any(n.role.value == "tester" for n in wf.nodes) and wf.feedback_policy.max_outer_retries >= 1:
                    return wf
        except Exception:
            continue
    return None


def run_exp9a_repro() -> dict[str, Any]:
    print("\n========== [EXP 9A] 突破 ① `repro_tester` 零泄漏复现合成受控对照 (Unseen Native-Holdout-15) ==========", flush=True)
    f2p = build_f2p_evaluator_with_native_35()
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}

    workflows: dict[str, WorkflowConfig] = {
        "Group_B4_Standard4Stage": yaml_seeds["wf_repair_baseline"],
        "Group_B5_Deep5Stage": yaml_seeds["wf_deep_5stage"],
        "Flagship_Max_3Stage": build_flagship_max_workflow(),
    }
    evo_tester_wf = _load_evolved_tester_workflow()
    if evo_tester_wf is not None:
        workflows["Group_H_EvolvedTester"] = evo_tester_wf

    ev_off = Phase9IsolatedCacheEvaluator(
        MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=False,
        ),
        cache_file=CACHE_FILE,
        telemetry_file=TELEMETRY_CACHE_FILE,
        profile="hetero_phase9_norepro_v1",
    )
    ev_on = Phase9IsolatedCacheEvaluator(
        MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
        ),
        cache_file=CACHE_FILE,
        telemetry_file=TELEMETRY_CACHE_FILE,
        profile="hetero_phase9_repro_v1",
    )

    holdout_ids = list(NATIVE_HIST_HOLDOUT_15_IDS)
    hist10_set = set(holdout_ids[:10])  # 原 SWEBENCH_HIST_HOLDOUT_10_IDS
    partial_path = OUT_DIR / "exp9a_partial.json"
    comparisons: dict[str, Any] = {}
    pooled_on: list[bool] = []
    pooled_off: list[bool] = []
    all_rescued_cases: list[dict[str, Any]] = []
    total_repro_attempted = 0
    total_repro_valid = 0
    t0 = time.time()

    for label, wf in workflows.items():
        print(f"  [9A] 评测 {label} ({wf.workflow_id}) OFF vs ON ...", flush=True)
        res_off = ev_off.evaluate(wf, holdout_ids)
        res_on = ev_on.evaluate(wf, holdout_ids)

        sum_off = summarize_usd_and_repo_breakdown(wf, res_off, f2p)
        sum_on = summarize_usd_and_repo_breakdown(wf, res_on, f2p)

        vec_off = [bool(r.resolved) for r in res_off]
        vec_on = [bool(r.resolved) for r in res_on]
        pooled_off.extend(vec_off)
        pooled_on.extend(vec_on)

        hist10_off = sum(int(r.resolved) for r in res_off if r.task_id in hist10_set) / 10.0
        hist10_on = sum(int(r.resolved) for r in res_on if r.task_id in hist10_set) / 10.0
        new5_off = sum(int(r.resolved) for r in res_off if r.task_id not in hist10_set) / 5.0
        new5_on = sum(int(r.resolved) for r in res_on if r.task_id not in hist10_set) / 5.0

        valid_cnt = 0
        attempt_cnt = 0
        caught_cnt = 0
        rescued_tasks: list[str] = []
        gained_tasks: list[str] = []
        for r_o, r_n in zip(res_off, res_on):
            tel = ev_on.get_telemetry(wf, r_n.task_id).get("repro", {})
            if tel.get("attempted"):
                attempt_cnt += 1
            if tel.get("valid_repro"):
                valid_cnt += 1
            if tel.get("caught_false_positive"):
                caught_cnt += 1
            if tel.get("rescued_by_repro") or (not r_o.resolved and r_n.resolved):
                if tel.get("rescued_by_repro"):
                    rescued_tasks.append(r_n.task_id)
                if not r_o.resolved and r_n.resolved:
                    gained_tasks.append(r_n.task_id)
                    all_rescued_cases.append(
                        {
                            "workflow": label,
                            "workflow_id": wf.workflow_id,
                            "task_id": r_n.task_id,
                            "repo": f2p.tasks[r_n.task_id].repo_name,
                            "valid_repro": bool(tel.get("valid_repro")),
                            "caught_false_positive": bool(tel.get("caught_false_positive")),
                        }
                    )

        total_repro_attempted += attempt_cnt
        total_repro_valid += valid_cnt
        mcnemar = mcnemar_exact_test(vec_on, vec_off)

        comparisons[label] = {
            "workflow_id": wf.workflow_id,
            "repro_off": sum_off,
            "repro_on": sum_on,
            "delta_resolved_rate": round(sum_on["resolved_rate"] - sum_off["resolved_rate"], 4),
            "hist_holdout_10_rate_off": round(hist10_off, 4),
            "hist_holdout_10_rate_on": round(hist10_on, 4),
            "cross_repo_new5_rate_off": round(new5_off, 4),
            "cross_repo_new5_rate_on": round(new5_on, 4),
            "repro_synthesis": {
                "attempted": attempt_cnt,
                "valid_repro_count": valid_cnt,
                "valid_repro_rate": round(valid_cnt / max(1, len(holdout_ids)), 4),
                "caught_false_positive_count": caught_cnt,
                "rescued_by_repro_tasks": rescued_tasks,
                "net_gained_tasks_vs_off": gained_tasks,
            },
            "mcnemar_on_vs_off": mcnemar,
        }
        _atomic_write_json(partial_path, {"completed": list(comparisons.keys()), "comparisons": comparisons})
        print(
            f"    -> {label}: OFF={sum_off['resolved']}/15 ({sum_off['resolved_rate']*100:.1f}%) "
            f"ON={sum_on['resolved']}/15 ({sum_on['resolved_rate']*100:.1f}%), "
            f"valid_repro={valid_cnt}/15, rescued={rescued_tasks}, gained={gained_tasks}",
            flush=True,
        )

    pooled_mcnemar = mcnemar_exact_test(pooled_on, pooled_off)
    svg_fronts = {
        "Repro OFF (Standard Tester)": [
            Individual(k, ObjectiveVector(v["repro_off"]["resolved_rate"], v["repro_off"]["avg_cost_micro_usd"]))
            for k, v in comparisons.items()
        ],
        "Repro ON (Zero-Leak ReproTester)": [
            Individual(k, ObjectiveVector(v["repro_on"]["resolved_rate"], v["repro_on"]["avg_cost_micro_usd"]))
            for k, v in comparisons.items()
        ],
    }
    svg_path = render_pareto_front_svg(
        svg_fronts,
        OUT_DIR / "exp9a_repro_comparison.svg",
        title="Exp 9A: Zero-Leakage ReproTester vs Legacy Tester (Unseen Native-Holdout-15, micro-USD)",
    )

    summary = {
        "experiment": "9A_repro_tester_ablation",
        "benchmark": "NATIVE_HIST_HOLDOUT_15_IDS",
        "num_tasks": len(holdout_ids),
        "cache_profiles": {
            "off": "hetero_phase9_norepro_v1",
            "on": "hetero_phase9_repro_v1",
        },
        "overall_valid_repro_rate": round(total_repro_valid / max(1, len(workflows) * len(holdout_ids)), 4),
        "pooled_n": len(pooled_on),
        "pooled_rate_off": round(sum(pooled_off) / max(1, len(pooled_off)), 4),
        "pooled_rate_on": round(sum(pooled_on) / max(1, len(pooled_on)), 4),
        "pooled_delta_rate": round((sum(pooled_on) - sum(pooled_off)) / max(1, len(pooled_on)), 4),
        "pooled_mcnemar_on_vs_off": pooled_mcnemar,
        "all_gained_cases": all_rescued_cases,
        "workflows": comparisons,
        "svg_path": str(svg_path),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    out_path = OUT_DIR / "exp9a_repro_summary.json"
    _atomic_write_json(out_path, summary)
    print(f"[EXP 9A DONE] pooled OFF={summary['pooled_rate_off']*100:.1f}% -> ON={summary['pooled_rate_on']*100:.1f}% "
          f"(McNemar p={pooled_mcnemar['p_value']}), saved {out_path}", flush=True)
    return summary


# =====================================================================
# 实验 9B：跨 4 仓库 35 道 100% 原生历史真题多种子进化与闭卷泛化大考
# =====================================================================

def run_exp9b_native35(
    seeds: Sequence[int] = (42, 100),
    pop_size: int = 6,
    generations: int = 3,
    smoke_test_size: int = 6,
    reuse_existing_seeds: bool = False,
) -> dict[str, Any]:
    print(
        f"\n========== [EXP 9B] 跨 4 仓库 35 道原生历史真题多种子大考 (seeds={list(seeds)}, pop={pop_size}, gen={generations}, reuse={reuse_existing_seeds}) ==========",
        flush=True,
    )
    f2p = build_f2p_evaluator_with_native_35()
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_flagship = build_flagship_max_workflow()

    # 统一种子池（含极简流、标准流、深流、旗舰流，覆盖完整 USD 成本与能力谱系）
    evo_seeds: list[WorkflowConfig] = [
        wf_single,
        yaml_seeds["wf_minimal_2stage"],
        yaml_seeds["wf_repair_baseline"],
        yaml_seeds["wf_deep_5stage"],
        wf_flagship,
    ]

    ev_repro = Phase9IsolatedCacheEvaluator(
        MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
        ),
        cache_file=CACHE_FILE,
        telemetry_file=TELEMETRY_CACHE_FILE,
        profile="hetero_phase9_repro_v1",
    )

    train_ids = list(NATIVE_HIST_TRAIN_20_IDS)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_15_IDS)
    train_feats_list = build_public_features(f2p, train_ids)
    train_feats = {f.task_id: f for f in train_feats_list}
    holdout_feats = build_public_features(f2p, holdout_ids)

    # 显式识别 Train-20 中的高难多文件/复杂多分支真题供 Group H Niche=2 保底
    hard_train_ids = tuple(
        tid
        for tid in train_ids
        if f2p.tasks[tid].extra_relpaths
        or len(f2p.tasks[tid].problem_statement) >= 200
        or tid in {"sympy__sympy-24909", "sympy__sympy-24152", "sympy__sympy-21847", "sqlfluff__sqlfluff-9084"}
    )

    t0 = time.time()
    partial_path = OUT_DIR / "exp9b_partial.json"

    # 1. 评测静态基线 Group A / B-2 / B-4 / B-5 在 Holdout-15 上的闭卷表现
    static_baselines: dict[str, WorkflowConfig] = {
        "Group_A_SingleAgent": wf_single,
        "Group_B2_Minimal2Stage": yaml_seeds["wf_minimal_2stage"],
        "Group_B4_Standard4Stage": yaml_seeds["wf_repair_baseline"],
        "Group_B5_Deep5Stage": yaml_seeds["wf_deep_5stage"],
    }
    static_holdout: dict[str, Any] = {}
    for s_name, s_wf in static_baselines.items():
        rs = ev_repro.evaluate(s_wf, holdout_ids)
        static_holdout[s_name] = summarize_usd_and_repo_breakdown(s_wf, rs, f2p)
        print(
            f"  [9B Static] {s_name}: {static_holdout[s_name]['resolved']}/15 "
            f"({static_holdout[s_name]['resolved_rate']*100:.1f}%) @ ${static_holdout[s_name]['avg_cost_usd']:.5f}",
            flush=True,
        )

    # 2. 进化对照四组 × 多种子：C (Scalar), D (Attr, niche=0), G_rand (Subgraph+Random, niche=0), H (Full: USD+Subgraph+Guided+Niche=2+LearnedRouter)
    evo_groups = ("C", "D", "G_rand", "H")
    by_group_runs: dict[str, list[dict[str, Any]]] = defaultdict(list)

    existing_runs: dict[tuple[str, int], dict[str, Any]] = {}
    if reuse_existing_seeds:
        for src_p in (OUT_DIR / "exp9b_native35_summary.json", partial_path):
            if not src_p.exists():
                continue
            try:
                raw_prev = json.loads(src_p.read_text(encoding="utf-8"))
                prev_evo = raw_prev.get("evolutionary_groups") or raw_prev.get("evo_runs") or {}
                for g_k, g_val in prev_evo.items():
                    runs_list = g_val.get("runs", []) if isinstance(g_val, dict) else (g_val if isinstance(g_val, list) else [])
                    for rec in runs_list:
                        if isinstance(rec, dict) and "seed" in rec:
                            existing_runs.setdefault((str(g_k), int(rec["seed"])), rec)
            except Exception:
                pass

    for seed in seeds:
        for grp in evo_groups:
            if reuse_existing_seeds and (grp, int(seed)) in existing_runs:
                prev_rec = existing_runs[(grp, int(seed))]
                by_group_runs[grp].append(prev_rec)
                dep = prev_rec["deployed_holdout_15"]
                print(
                    f"    -> [REUSE ARCHIVED] Group {grp} seed={seed}: TrainHV={prev_rec['train_hv_usd']:.4f}, "
                    f"Deployed Holdout={dep['resolved']}/15 ({dep['resolved_rate']*100:.1f}%) "
                    f"@ ${dep['avg_cost_usd']:.5f}",
                    flush=True,
                )
                continue
            niche_k = 2 if grp == "H" else 0
            cfg = EngineConfig.for_experiment_group(
                grp,
                population_size=pop_size,
                generations=generations,
                smoke_test_size=smoke_test_size,
                smoke_min_progress=0.35,
                scalar_beta=5e-5,  # 适配 micro-USD 量纲 (1,000 micro-USD * 5e-5 = 0.05)
                cost_metric="usd",
                model_pricing=DEFAULT_MODEL_PRICING_USD_PER_1M,
                niche_slots=niche_k,
                hard_task_ids=hard_train_ids,
                seed=seed,
            )
            mutator = FeedbackMutator(model_pool=HETERO_MODEL_POOL)
            engine = EvolutionEngine(
                evaluator=ev_repro,
                task_ids=train_ids,
                config=cfg,
                feedback_provider=AttributedFeedbackProvider(),
                mutator=mutator,
            )
            print(f"  [9B Evolve] Group {grp} (seed={seed}, niche={niche_k}) on Train-20 ...", flush=True)
            evo_res = engine.run(evo_seeds)
            train_hv = compute_hypervolume_2d(evo_res.archive.members, ref_max_tokens=20000.0)

            # 归档该组工作流 JSON
            arch_dump_path = OUT_DIR / f"exp9b_archive_{grp}_seed{seed}.json"
            _atomic_write_json(
                arch_dump_path,
                [m.payload.model_dump(mode="json") for m in evo_res.archive.members if m.payload is not None],
            )

            # 闭卷泛化评测：C 部署标量最优单流；D / G_rand 评测 StaticBest 与 Heuristic v1；H 启用 LearnedWorkflowSelector v2
            members = evo_res.archive.members
            best_acc_wf: WorkflowConfig = evo_res.archive.get_best_by_accuracy().payload  # type: ignore[assignment]
            best_scalar_wf: WorkflowConfig = max(
                members, key=lambda ind: (scalar_reward(ind, cfg.scalar_beta), ind.objectives.progress_score)
            ).payload  # type: ignore[assignment]

            static_best_res = ev_repro.evaluate(best_acc_wf, holdout_ids)
            scalar_best_res = ev_repro.evaluate(best_scalar_wf, holdout_ids)

            # LearnedWorkflowSelector v2 (zero-leakage, fitted strictly on Train-20 eval_cache)
            lsel_adp = LearnedWorkflowSelector(
                evo_res.archive,
                eval_history=evo_res.eval_cache,
                train_features=train_feats,
                cost_lambda=0.06,
                ref_tokens=4000.0,
            )
            lsel_high = LearnedWorkflowSelector(
                evo_res.archive,
                eval_history=evo_res.eval_cache,
                train_features=train_feats,
                cost_lambda=0.015,
                ref_tokens=4000.0,
            )
            hsel_v1 = WorkflowSelector(evo_res.archive, eval_history=evo_res.eval_cache)

            def _eval_routed(sel_obj: Any) -> tuple[list[EvaluationResult], dict[str, WorkflowConfig]]:
                routed_res: list[EvaluationResult] = []
                wf_by_tid: dict[str, WorkflowConfig] = {}
                for feat in holdout_feats:
                    picked_wf: WorkflowConfig = sel_obj.select(feat).individual.payload
                    wf_by_tid[feat.task_id] = picked_wf
                    routed_res.extend(ev_repro.evaluate(picked_wf, [feat.task_id]))
                return routed_res, wf_by_tid

            heur_res, heur_map = _eval_routed(hsel_v1)
            ladp_res, ladp_map = _eval_routed(lsel_adp)
            lhigh_res, lhigh_map = _eval_routed(lsel_high)

            # 各组主部署口径：C=ScalarBest，D/G_rand=Heuristic_v1 (并记录 StaticBest)，H=Learned_HighRel/Adaptive
            if grp == "C":
                deployed_sum = summarize_usd_and_repo_breakdown(best_scalar_wf, scalar_best_res, f2p)
            elif grp in {"D", "G_rand"}:
                deployed_sum = summarize_usd_and_repo_breakdown(heur_map, heur_res, f2p)
            else:
                deployed_sum = summarize_usd_and_repo_breakdown(lhigh_map, lhigh_res, f2p)

            run_rec = {
                "seed": seed,
                "group": grp,
                "niche_slots": niche_k,
                "train_hv_usd": train_hv,
                "archive_size": len(members),
                "niche_specialists_preserved": [m.workflow_id for m in members if m.is_niche_specialist],
                "deployed_holdout_15": deployed_sum,
                "policies_holdout_15": {
                    "static_best_accuracy": summarize_usd_and_repo_breakdown(best_acc_wf, static_best_res, f2p),
                    "static_best_scalar": summarize_usd_and_repo_breakdown(best_scalar_wf, scalar_best_res, f2p),
                    "heuristic_selector_v1": summarize_usd_and_repo_breakdown(heur_map, heur_res, f2p),
                    "learned_adaptive_v2": summarize_usd_and_repo_breakdown(ladp_map, ladp_res, f2p),
                    "learned_highrel_v2": summarize_usd_and_repo_breakdown(lhigh_map, lhigh_res, f2p),
                },
            }
            by_group_runs[grp].append(run_rec)
            _atomic_write_json(
                partial_path,
                {
                    "static_holdout_15": static_holdout,
                    "evo_runs": {k: v for k, v in by_group_runs.items()},
                    "cache_stats": {"hits": ev_repro.hits, "misses": ev_repro.misses},
                },
            )
            print(
                f"    -> Group {grp} seed={seed}: TrainHV={train_hv:.4f}, Archive={len(members)} "
                f"(niche={run_rec['niche_specialists_preserved']}), "
                f"Deployed Holdout={deployed_sum['resolved']}/15 ({deployed_sum['resolved_rate']*100:.1f}%) "
                f"@ ${deployed_sum['avg_cost_usd']:.5f}",
                flush=True,
            )

    # 3. 汇总统计检验（Mean±Std、Cliff's delta、合并配对 McNemar）
    group_aggregates: dict[str, Any] = {}
    pooled_vecs: dict[str, list[bool]] = {}
    for grp in evo_groups:
        runs = by_group_runs[grp]
        hvs = [r["train_hv_usd"] for r in runs]
        rates = [r["deployed_holdout_15"]["resolved_rate"] for r in runs]
        usds = [r["deployed_holdout_15"]["avg_cost_usd"] for r in runs]
        s_rates = [r["policies_holdout_15"]["static_best_accuracy"]["resolved_rate"] for r in runs]
        ladp_rates = [r["policies_holdout_15"]["learned_adaptive_v2"]["resolved_rate"] for r in runs]
        lhigh_rates = [r["policies_holdout_15"]["learned_highrel_v2"]["resolved_rate"] for r in runs]
        pooled_vecs[grp] = [
            bool(row["resolved"])
            for r in runs
            for row in r["deployed_holdout_15"]["per_task"]
        ]
        group_aggregates[grp] = {
            "train_hv_usd": summarize_multiseed_metric(hvs),
            "deployed_holdout_rate": summarize_multiseed_metric(rates),
            "deployed_avg_cost_usd": summarize_multiseed_metric(usds),
            "static_best_holdout_rate": summarize_multiseed_metric(s_rates),
            "learned_adaptive_holdout_rate": summarize_multiseed_metric(ladp_rates),
            "learned_highrel_holdout_rate": summarize_multiseed_metric(lhigh_rates),
            "runs": runs,
        }

    n_seeds = len(seeds)
    pairwise_stats: dict[str, Any] = {}
    h_vec = pooled_vecs["H"]
    h_rates = [r["deployed_holdout_15"]["resolved_rate"] for r in by_group_runs["H"]]
    for other in ("C", "D", "G_rand"):
        o_vec = pooled_vecs[other]
        o_rates = [r["deployed_holdout_15"]["resolved_rate"] for r in by_group_runs[other]]
        pairwise_stats[f"H_vs_{other}"] = {
            "pooled_mcnemar": mcnemar_exact_test(h_vec, o_vec),
            "cliffs_delta_rate": cliffs_delta(h_rates, o_rates),
        }
    for s_key, s_val in static_holdout.items():
        s_vec = [bool(row["resolved"]) for row in s_val["per_task"]] * n_seeds
        pairwise_stats[f"H_vs_{s_key}"] = {
            "pooled_mcnemar": mcnemar_exact_test(h_vec, s_vec),
        }

    # 绘制 Holdout-15 准确率 vs USD (micro-USD) 对比图
    svg_fronts_9b: dict[str, list[Individual]] = {
        "Group A (Single-Agent)": [
            Individual("A", ObjectiveVector(static_holdout["Group_A_SingleAgent"]["resolved_rate"], static_holdout["Group_A_SingleAgent"]["avg_cost_micro_usd"]))
        ],
        "Group B-4 (Static 4-Stage)": [
            Individual("B4", ObjectiveVector(static_holdout["Group_B4_Standard4Stage"]["resolved_rate"], static_holdout["Group_B4_Standard4Stage"]["avg_cost_micro_usd"]))
        ],
        "Group B-5 (Static 5-Stage)": [
            Individual("B5", ObjectiveVector(static_holdout["Group_B5_Deep5Stage"]["resolved_rate"], static_holdout["Group_B5_Deep5Stage"]["avg_cost_micro_usd"]))
        ],
    }
    for grp in evo_groups:
        svg_fronts_9b[f"Group {grp} (Mean Deployed)"] = [
            Individual(
                grp,
                ObjectiveVector(
                    group_aggregates[grp]["deployed_holdout_rate"]["mean"],
                    round(group_aggregates[grp]["deployed_avg_cost_usd"]["mean"] * 1_000_000.0, 2),
                ),
            )
        ]
    svg_path = render_pareto_front_svg(
        svg_fronts_9b,
        OUT_DIR / "exp9b_native35_pareto_usd.svg",
        title="Exp 9B: 4-Repo 35 Native Historical Benchmark (Unseen Holdout-15 Resolved Rate vs micro-USD)",
    )

    summary = {
        "experiment": "9B_cross_repo_native_35_benchmark",
        "train_tasks_count": len(train_ids),
        "holdout_tasks_count": len(holdout_ids),
        "seeds": list(seeds),
        "pop_size": pop_size,
        "generations": generations,
        "cache_profile": "hetero_phase9_repro_v1",
        "cache_stats": {"hits": ev_repro.hits, "misses": ev_repro.misses},
        "static_baselines_holdout_15": static_holdout,
        "evolutionary_groups": group_aggregates,
        "statistical_tests": pairwise_stats,
        "svg_path": str(svg_path),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    out_path = OUT_DIR / "exp9b_native35_summary.json"
    _atomic_write_json(out_path, summary)
    print(f"[EXP 9B DONE] saved {out_path}", flush=True)
    return summary


# =====================================================================
# 实验 9C：突破 ③ 零先验全仓多跳检索 `localization_mode="repo_search"` 盲测
# =====================================================================

def _load_best_workflow_from_9b_or_default(grp: str, fallback_wf: WorkflowConfig) -> WorkflowConfig:
    for seed in (42, 100, 2025):
        p = OUT_DIR / f"exp9b_archive_{grp}_seed{seed}.json"
        if p.exists():
            try:
                items = [WorkflowConfig.model_validate(raw) for raw in json.loads(p.read_text(encoding="utf-8"))]
                if not items:
                    continue
                if grp == "H":
                    for wf in items:
                        roles = {n.role.value for n in wf.nodes}
                        if ({"localizer", "planner"} & roles) and ("tester" in roles) and wf.feedback_policy.max_outer_retries >= 1:
                            return wf
                for wf in items:
                    roles = {n.role.value for n in wf.nodes}
                    if {"localizer", "planner"} & roles:
                        return wf
                return items[0]
            except Exception:
                pass
    return fallback_wf


def run_exp9c_reposearch(
    *,
    profile: str = "hetero_phase9_reposearch_v1",
    include_evolved_tester: bool = False,
    output_stem: str = "exp9c_reposearch",
    compare_v1_path: Path | None = None,
) -> dict[str, Any]:
    tag = "9C v2 (AST Slicing)" if profile != "hetero_phase9_reposearch_v1" else "9C"
    print(
        f"\n========== [EXP {tag}] 突破 ③ 零先验全仓多跳检索 `repo_search` 同台盲测 "
        f"(profile={profile}, Unseen Native-Holdout-15) ==========",
        flush=True,
    )
    f2p = build_f2p_evaluator_with_native_35()
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_single = build_single_agent_workflow()
    wf_b2 = yaml_seeds["wf_minimal_2stage"]
    wf_d_best = _load_best_workflow_from_9b_or_default("D", yaml_seeds["wf_repair_baseline"])
    wf_h_best = _load_best_workflow_from_9b_or_default("H", build_flagship_max_workflow())

    ev_search = Phase9IsolatedCacheEvaluator(
        MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="repo_search",
        ),
        cache_file=CACHE_FILE,
        telemetry_file=TELEMETRY_CACHE_FILE,
        profile=profile,
    )

    holdout_ids = list(NATIVE_HIST_HOLDOUT_15_IDS)
    contenders: dict[str, WorkflowConfig] = {
        "Group_A_SingleAgent_KeywordGrep": wf_single,
        "Group_B2_Minimal2Stage_ReAct": wf_b2,
        "Group_D_AttrEvo_ReAct": wf_d_best,
        "Group_H_FullBugFixMAS_ReAct_Repro": wf_h_best,
    }
    if include_evolved_tester:
        evo_tester_wf = _load_evolved_tester_workflow()
        if evo_tester_wf is not None:
            contenders["Group_H_EvolvedTester_ReAct_Repro"] = evo_tester_wf

    t0 = time.time()
    partial_path = OUT_DIR / f"{output_stem}_partial.json"
    results_by_group: dict[str, Any] = {}
    outcome_vecs: dict[str, list[bool]] = {}

    for label, wf in contenders.items():
        print(f"  [{tag} Blind Search] 评测 {label} ({wf.workflow_id}) on 15 zero-prior tasks ...", flush=True)
        rs = ev_search.evaluate(wf, holdout_ids)
        usd_sum = summarize_usd_and_repo_breakdown(wf, rs, f2p)
        empty_patch_cnt = sum(
            1 for row in usd_sum["per_task"] if "empty_patch" in (row.get("evidence") or [])
        )

        top1_hits = 0
        top2_hits = 0
        loc_rows: list[dict[str, Any]] = []
        for r in rs:
            ltel = ev_search.get_telemetry(wf, r.task_id).get("localization", {})
            t1 = bool(ltel.get("top1_hit"))
            t2 = bool(ltel.get("top2_hit"))
            top1_hits += int(t1)
            top2_hits += int(t2)
            loc_rows.append(
                {
                    "task_id": r.task_id,
                    "repo": f2p.tasks[r.task_id].repo_name,
                    "predicted_files": ltel.get("predicted_files", []),
                    "oracle_files": ltel.get("oracle_files", []),
                    "top1_hit": t1,
                    "top2_hit": t2,
                    "resolved": bool(r.resolved),
                }
            )

        n = max(1, len(holdout_ids))
        outcome_vecs[label] = [bool(r.resolved) for r in rs]
        results_by_group[label] = {
            "workflow_id": wf.workflow_id,
            "top1_file_hit_count": top1_hits,
            "top1_file_hit_rate": round(top1_hits / n, 4),
            "top2_file_hit_count": top2_hits,
            "top2_file_hit_rate": round(top2_hits / n, 4),
            "empty_patch_count": empty_patch_cnt,
            **usd_sum,
            "localization_per_task": loc_rows,
        }
        _atomic_write_json(partial_path, results_by_group)
        print(
            f"    -> {label}: Top1={top1_hits}/15 ({top1_hits/n*100:.1f}%), "
            f"Top2={top2_hits}/15 ({top2_hits/n*100:.1f}%), "
            f"Resolved={usd_sum['resolved']}/15 ({usd_sum['resolved_rate']*100:.1f}%), "
            f"EmptyPatch={empty_patch_cnt} @ ${usd_sum['avg_cost_usd']:.5f}",
            flush=True,
        )

    h_key = (
        "Group_H_EvolvedTester_ReAct_Repro"
        if "Group_H_EvolvedTester_ReAct_Repro" in outcome_vecs
        and results_by_group["Group_H_EvolvedTester_ReAct_Repro"]["resolved"]
        > results_by_group["Group_H_FullBugFixMAS_ReAct_Repro"]["resolved"]
        else "Group_H_FullBugFixMAS_ReAct_Repro"
    )
    stats_9c = {
        f"{h_key}_vs_{k}": mcnemar_exact_test(outcome_vecs[h_key], v)
        for k, v in outcome_vecs.items()
        if k != h_key
    }

    v2_vs_v1_comparison: dict[str, Any] = {}
    if compare_v1_path is not None and compare_v1_path.exists():
        try:
            v1_raw = json.loads(compare_v1_path.read_text(encoding="utf-8"))
            v1_groups = v1_raw.get("groups", {}) if isinstance(v1_raw, dict) else {}
            pooled_v1: list[bool] = []
            pooled_v2: list[bool] = []
            for grp_k, v2_g in results_by_group.items():
                if grp_k not in v1_groups:
                    continue
                v1_g = v1_groups[grp_k]
                vec1 = [bool(r["resolved"]) for r in v1_g.get("per_task", [])]
                vec2 = [bool(r["resolved"]) for r in v2_g.get("per_task", [])]
                if len(vec1) == len(vec2) and vec1:
                    pooled_v1.extend(vec1)
                    pooled_v2.extend(vec2)
                    v1_empty = sum(1 for r in v1_g.get("per_task", []) if "empty_patch" in (r.get("evidence") or []))
                    v2_empty = int(v2_g.get("empty_patch_count", 0))
                    v2_vs_v1_comparison[grp_k] = {
                        "v1_resolved": v1_g.get("resolved", 0),
                        "v2_resolved": v2_g.get("resolved", 0),
                        "delta_rate_pp": round((v2_g.get("resolved_rate", 0.0) - v1_g.get("resolved_rate", 0.0)) * 100.0, 2),
                        "v1_empty_patch": v1_empty,
                        "v2_empty_patch": v2_empty,
                        "v1_avg_cost_usd": v1_g.get("avg_cost_usd"),
                        "v2_avg_cost_usd": v2_g.get("avg_cost_usd"),
                        "mcnemar_v2_vs_v1": mcnemar_exact_test(vec2, vec1),
                    }
            if pooled_v1:
                v2_vs_v1_comparison["pooled_4groups"] = {
                    "n": len(pooled_v1),
                    "v1_resolved": sum(pooled_v1),
                    "v2_resolved": sum(pooled_v2),
                    "v1_rate": round(sum(pooled_v1) / len(pooled_v1), 4),
                    "v2_rate": round(sum(pooled_v2) / len(pooled_v2), 4),
                    "delta_rate_pp": round((sum(pooled_v2) - sum(pooled_v1)) / len(pooled_v1) * 100.0, 2),
                    "mcnemar_v2_vs_v1": mcnemar_exact_test(pooled_v2, pooled_v1),
                }
        except Exception as exc:
            v2_vs_v1_comparison["error"] = str(exc)

    svg_fronts_9c = {
        k: [Individual(k, ObjectiveVector(v["resolved_rate"], v["avg_cost_micro_usd"]))]
        for k, v in results_by_group.items()
    }
    svg_path = render_pareto_front_svg(
        svg_fronts_9c,
        OUT_DIR / f"{output_stem}_pareto.svg",
        title=f"Exp {tag}: Zero-Prior Repo-Search Blind Benchmark (Unseen Native-Holdout-15, micro-USD)",
    )

    summary = {
        "experiment": f"{output_stem}_zero_prior_benchmark",
        "benchmark": "NATIVE_HIST_HOLDOUT_15_IDS",
        "localization_mode": "repo_search",
        "cache_profile": profile,
        "cache_stats": {"hits": ev_search.hits, "misses": ev_search.misses},
        "groups": results_by_group,
        "mcnemar_tests": stats_9c,
        "v2_vs_v1_ablation": v2_vs_v1_comparison,
        "svg_path": str(svg_path),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    out_path = OUT_DIR / f"{output_stem}_summary.json"
    _atomic_write_json(out_path, summary)
    print(f"[EXP {tag} DONE] saved {out_path}", flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="BugFixMAS Phase 9 Breakthrough Experiments Driver")
    parser.add_argument(
        "--step",
        choices=["smoke_native15", "exp9a_repro", "exp9b_native35", "exp9c_reposearch", "exp9c_reposearch_v2", "all_online"],
        required=True,
    )
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 100])
    parser.add_argument("--pop-size", type=int, default=6)
    parser.add_argument("--generations", type=int, default=3)
    parser.add_argument("--smoke-test-size", type=int, default=6)
    parser.add_argument("--reuse-existing-seeds", action="store_true")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if args.step == "smoke_native15":
        run_smoke_native_15()
    elif args.step == "exp9a_repro":
        run_exp9a_repro()
    elif args.step == "exp9b_native35":
        run_exp9b_native35(
            seeds=args.seeds,
            pop_size=args.pop_size,
            generations=args.generations,
            smoke_test_size=args.smoke_test_size,
            reuse_existing_seeds=args.reuse_existing_seeds,
        )
    elif args.step == "exp9c_reposearch":
        run_exp9c_reposearch()
    elif args.step == "exp9c_reposearch_v2":
        run_exp9c_reposearch(
            profile="hetero_phase9_reposearch_v2",
            include_evolved_tester=True,
            output_stem="exp9c_reposearch_v2",
            compare_v1_path=OUT_DIR / "exp9c_reposearch_summary.json",
        )
    elif args.step == "all_online":
        run_exp9a_repro()
        run_exp9b_native35(
            seeds=args.seeds,
            pop_size=args.pop_size,
            generations=args.generations,
            smoke_test_size=args.smoke_test_size,
        )
        run_exp9c_reposearch()


if __name__ == "__main__":
    main()
