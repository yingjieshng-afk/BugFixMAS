#!/usr/bin/env python3
"""第一段任务 2：真·等预算前沿对照（NSGA-II vs Scalar-Sweep K=3）+ 35 题原生历史留出闭卷评测。

严格遵循 docs/two_stage_execution_plan_v2.md：
1. 启动硬校验 src/interfaces/schema.py SHA-256 哈希，契约变动立即退出；
2. 严守缓存隔离铁律：旧 Profile `hetero_phase9_repro_v1` 严格只读热启动，全部新评测写入
   全新隔离 Profile `hetero_stage1_frontier_v1`，绝不污染历史 8,308 条基线缓存；
3. 真·1:1 等评估预算：
   - 公共初始种子（4 个基线工作流）共享评估；
   - NSGA-II (Group H) 额外预算上限 E_extra = 24 个唯一工作流评估；
   - Scalar-Sweep (K=3 档权重: 2e-4, 5e-5, 5e-6) 同用 subgraph+guided 算子，每档严格分配 8 个
     额外唯一工作流评估（3×8 = 24），总唯一流预算与 NSGA-II 精确 1:1 相等；
   - 同步提供两套 Scalar-Sweep 前沿口径：
     (a) `scalar_sweep_top3`: 每档取训练集标量最优 1 个流（共 ≤3 个）的训练集非支配集；
     (b) `scalar_sweep_all_archive`: 合并 3 档探索过的所有流取训练集非支配集（最严苛上界）；
4. 防泄漏冻结：全部候选流严格仅在 NATIVE_HIST_TRAIN_20_IDS 上搜索并冻结至
   `frozen_frontier_manifest.json`，预注册参考点 r1=1.0, r2=1.2*max(Train-20 基线成本)；
5. 一次性闭卷评测：在 `M=15`（原 Holdout-15）与 `M=35`（扩容 Holdout-35）上评估冻结前沿，
   输出精确 2D HV、簇级 BCa 95% HV 差区间、三档硬成本帽（Low≤$0.0005 / Mid≤$0.0012 / High≤$0.0030）
   胜率（严格按训练集成本帽筛选防泄漏），及 M=35 簇级置换检验报告。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    evaluate_paired_clusters,
)
from scripts.run_phase5_experiments import (
    HETERO_MODEL_MAP,
    HETERO_MODEL_POOL,
    build_single_agent_workflow,
)
from scripts.run_phase9_breakthrough_experiments import (
    CACHE_FILE,
    TELEMETRY_CACHE_FILE,
    build_public_features,
    summarize_usd_and_repo_breakdown,
)
from src.dataset.cross_repo_native_historical_tasks import (
    NATIVE_HIST_HOLDOUT_15_IDS,
    NATIVE_HIST_TRAIN_20_IDS,
)
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    NATIVE_HOLDOUT_EXT20_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.archive import ParetoArchive
from src.evolution.engine import (
    DEFAULT_MODEL_PRICING_USD_PER_1M,
    EngineConfig,
    EvolutionEngine,
    compute_workflow_usd_cost,
    load_seed_workflows,
    scalar_reward,
    workflow_fingerprint,
)
from src.evolution.nsga2 import Individual, ObjectiveVector, fast_non_dominated_sort
from src.evolution.operators import FeedbackMutator
from src.evolution.selector import LearnedWorkflowSelector
from src.interfaces.schema import EvaluationResult, WorkflowConfig

DOCS_OUT_DIR = PROJECT_ROOT / "docs" / "results" / "phase9_breakthroughs"
LOCAL_OUT_DIR = PROJECT_ROOT / "outputs" / "phase9_breakthroughs"
NEW_PROFILE = "hetero_stage1_frontier_v1"
WARM_READONLY_PROFILE = "hetero_phase9_repro_v1"

COST_CAPS_USD: dict[str, float] = {
    "low": 0.0005,
    "mid": 0.0012,
    "high": 0.0030,
}

SCALAR_BETAS_K3: list[tuple[str, float]] = [
    ("low_cost_w", 2.0e-4),
    ("balanced_w", 5.0e-5),
    ("high_rel_w", 5.0e-6),
]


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


class WarmReadOnlyIsolatedEvaluator:
    """只读复用历史同配置缓存，全部新评测严格写入独立 Profile，零污染历史基线。"""

    def __init__(
        self,
        inner: MultiAgentDAGEvaluator,
        cache_file: Path,
        telemetry_file: Path,
        write_profile: str = NEW_PROFILE,
        warm_read_profile: str = WARM_READONLY_PROFILE,
    ) -> None:
        if write_profile in {"hetero_v1", "hetero_hist_v2", "hetero_scale64_v1", "default", warm_read_profile}:
            raise ValueError(f"严禁覆盖旧基线 Profile: {write_profile}")
        self.inner = inner
        self.f2p_evaluator = inner.f2p_evaluator
        self.cache_file = cache_file
        self.telemetry_file = telemetry_file
        self.write_profile = write_profile
        self.warm_read_profile = warm_read_profile
        self.hits = 0
        self.warm_hits = 0
        self.misses = 0
        self._store: dict[str, dict[str, Any]] = {}
        self._telemetry: dict[str, dict[str, Any]] = {}
        if self.cache_file.exists():
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._store = raw
        if self.telemetry_file.exists():
            raw_t = json.loads(self.telemetry_file.read_text(encoding="utf-8"))
            if isinstance(raw_t, dict):
                self._telemetry = raw_t

    def _wkey(self, fp: str, task_id: str) -> str:
        return f"{self.write_profile}::{fp}::{task_id}"

    def _rkey(self, fp: str, task_id: str) -> str:
        return f"{self.warm_read_profile}::{fp}::{task_id}"

    def _lookup(self, fp: str, task_id: str) -> tuple[dict[str, Any] | None, str]:
        wk = self._wkey(fp, task_id)
        if wk in self._store:
            return self._store[wk], "new"
        rk = self._rkey(fp, task_id)
        if rk in self._store:
            return self._store[rk], "warm"
        return None, "miss"

    @staticmethod
    def _is_transient_api_error(res: EvaluationResult) -> bool:
        if res.resolved:
            return False
        return any(ev.category == "error" for ev in (res.failure_evidence or []))

    def evaluate(self, wf: WorkflowConfig, task_ids: Sequence[str]) -> list[EvaluationResult]:
        fp = workflow_fingerprint(wf)
        out: list[EvaluationResult] = []
        for tid in task_ids:
            cached, src = self._lookup(fp, tid)
            if cached is not None:
                if src == "new":
                    self.hits += 1
                else:
                    self.warm_hits += 1
                rec = EvaluationResult.model_validate(cached)
                out.append(rec.model_copy(update={"workflow_id": wf.workflow_id}))
                continue

            res_one: EvaluationResult | None = None
            for net_try in range(4):
                fresh = self.inner.evaluate(wf, [tid])
                res_one = fresh[0]
                if not self._is_transient_api_error(res_one):
                    break
                if net_try < 3:
                    wait_s = 6.0 * (net_try + 1)
                    print(
                        f"    [net-wait] 瞬时错误 ({wf.workflow_id} on {tid})，等 {wait_s:.0f}s 重试 ({net_try+1}/3)...",
                        flush=True,
                    )
                    time.sleep(wait_s)
            assert res_one is not None
            self.misses += 1
            if not self._is_transient_api_error(res_one):
                wk = self._wkey(fp, tid)
                self._store[wk] = res_one.model_dump(mode="json")
                _atomic_write_json(self.cache_file, self._store)
                tel_key = f"{wf.workflow_id}::{tid}"
                if tel_key in self.inner.repro_telemetry:
                    self._telemetry[wk] = {"repro": dict(self.inner.repro_telemetry[tel_key])}
                    _atomic_write_json(self.telemetry_file, self._telemetry)
            out.append(res_one.model_copy(update={"workflow_id": wf.workflow_id}))
        return out


class BudgetCappedEvolutionEngine(EvolutionEngine):
    """在标准 EvolutionEngine 基础上施加精确的唯一工作流评估次数硬上限（不改变任何算法内核）。"""

    def __init__(
        self,
        *args: Any,
        max_extra_unique_evals: int,
        shared_seed_fps: set[str],
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.max_extra_unique_evals = int(max_extra_unique_evals)
        self.shared_seed_fps = set(shared_seed_fps)
        self.extra_unique_evals_used = 0
        self.evaluated_extra_fps: list[str] = []
        self.all_evaluated_inds: list[Individual] = []

    def _evaluate(self, wf: WorkflowConfig, origin: str, allow_smoke: bool = True) -> Individual:
        fp = workflow_fingerprint(wf)
        if fp in self._fp_to_ind:
            return self._fp_to_ind[fp]
        is_extra = fp not in self.shared_seed_fps
        if is_extra and self.extra_unique_evals_used >= self.max_extra_unique_evals:
            # 预算耗尽：返回已有最优个体占位（不调用 evaluator、不新增评估）
            if self.all_evaluated_inds:
                return self.all_evaluated_inds[0]
            raise RuntimeError("预算耗尽且无可用个体")
        ind = super()._evaluate(wf, origin, allow_smoke=allow_smoke)
        if is_extra:
            self.extra_unique_evals_used += 1
            self.evaluated_extra_fps.append(fp)
        self.all_evaluated_inds.append(ind)
        return ind


def compute_exact_hv_2d_min(points: Sequence[tuple[float, float]], ref_f1: float, ref_f2: float) -> float:
    """精确 2D 最小化超体积，f1 = 1 - SR ∈ [0,1], f2 = USD/task，按 (ref_f1, ref_f2) 归一化至 [0,1]。"""
    valid: list[tuple[float, float]] = []
    for f1, f2 in points:
        nf1 = f1 / ref_f1
        nf2 = f2 / ref_f2
        if nf1 <= 1.0 + 1e-12 and nf2 <= 1.0 + 1e-12:
            valid.append((min(1.0, max(0.0, nf1)), min(1.0, max(0.0, nf2))))
    if not valid:
        return 0.0
    # Filter non-dominated in minimization space (nf1, nf2)
    valid.sort(key=lambda p: (p[1], p[0]))  # sort by cost ascending
    nd: list[tuple[float, float]] = []
    best_f1 = float("inf")
    for nf1, nf2 in valid:
        if nf1 < best_f1 - 1e-12:
            nd.append((nf1, nf2))
            best_f1 = nf1
    # Exact rectangle sum to reference point (1.0, 1.0)
    hv = 0.0
    for i, (nf1, nf2) in enumerate(nd):
        next_f2 = nd[i + 1][1] if i + 1 < len(nd) else 1.0
        width = max(0.0, next_f2 - nf2)
        height = max(0.0, 1.0 - nf1)
        hv += width * height
    return round(hv, 6)


def select_train_nondominated(inds: Sequence[Individual]) -> list[Individual]:
    """按 (resolved_rate↑, avg_cost_usd↓) 严格筛选训练集 Rank-0 非支配前沿并按成本升序去重。"""
    by_fp: dict[str, Individual] = {}
    for ind in inds:
        if ind.payload is None:
            continue
        fp = workflow_fingerprint(ind.payload)
        if fp not in by_fp:
            by_fp[fp] = ind
    uniq = list(by_fp.values())
    if not uniq:
        return []
    fronts = fast_non_dominated_sort(uniq)
    rank0 = fronts[0] if fronts else []
    rank0.sort(key=lambda x: (x.objectives.effective_cost(), -x.objectives.resolved_rate))
    return rank0


def evaluate_frontier_on_subset(
    frontier_fps: Sequence[str],
    wf_metrics_by_fp: Mapping[str, dict[str, Any]],
    task_indices: Sequence[int],
    ref_f1: float,
    ref_f2: float,
) -> dict[str, Any]:
    """在指定留出题索引子集上计算一个冻结前沿的留出 HV、三档成本帽胜率与最高单流胜率。"""
    n_sub = len(task_indices)
    pts: list[tuple[float, float]] = []
    per_wf: list[dict[str, Any]] = []
    for fp in frontier_fps:
        m = wf_metrics_by_fp[fp]
        res_vec = [m["resolved_vec"][i] for i in task_indices]
        usd_vec = [m["usd_vec"][i] for i in task_indices]
        sr = sum(1 for x in res_vec if x) / n_sub
        usd = sum(usd_vec) / n_sub
        pts.append((1.0 - sr, usd))
        per_wf.append(
            {
                "fp": fp,
                "workflow_id": m["workflow_id"],
                "train_sr": m["train_sr"],
                "train_usd": m["train_usd"],
                "holdout_sr": round(sr, 6),
                "holdout_usd": round(usd, 6),
            }
        )

    hv = compute_exact_hv_2d_min(pts, ref_f1, ref_f2)

    # 三档硬成本帽：同时算 (a) 严格无泄漏按训练集成本帽筛选后在留出集上的胜率；(b) 留出实测成本帽下前沿覆盖最高胜率
    caps_train_routed: dict[str, float] = {}
    caps_holdout_oracle: dict[str, float] = {}
    for cname, cap in COST_CAPS_USD.items():
        # (a) 严格无泄漏：仅看训练集均价 <= cap 的冻结流，选其中训练集 SR 最高者（平手选训练集更便宜者）
        elig_train = [w for w in per_wf if w["train_usd"] <= cap + 1e-12]
        if elig_train:
            picked = max(elig_train, key=lambda w: (w["train_sr"], -w["train_usd"]))
            caps_train_routed[cname] = picked["holdout_sr"]
        else:
            caps_train_routed[cname] = 0.0
        # (b) 留出实测成本 <= cap 下的前沿最高胜率
        elig_ho = [w for w in per_wf if w["holdout_usd"] <= cap + 1e-12]
        caps_holdout_oracle[cname] = max((w["holdout_sr"] for w in elig_ho), default=0.0)

    return {
        "hv": hv,
        "best_sr": round(max((w["holdout_sr"] for w in per_wf), default=0.0), 6),
        "caps_train_routed": caps_train_routed,
        "caps_holdout_covered": caps_holdout_oracle,
        "points": per_wf,
    }


def cluster_bootstrap_hv_diff_bca(
    frontiers_a_by_seed: Sequence[Sequence[str]],
    frontiers_b_by_seed: Sequence[Sequence[str]],
    wf_metrics_by_fp: Mapping[str, dict[str, Any]],
    m_tasks: int,
    ref_f1: float,
    ref_f2: float,
    n_boot: int = 4000,
    seed: int = 42,
) -> dict[str, Any]:
    """在 M 道留出题簇上对 3 种子平均留出 HV 差值执行簇级 BCa 95% 区间估计。"""
    full_idx = list(range(m_tasks))

    def _mean_hv_diff(indices: Sequence[int]) -> float:
        hva = sum(
            evaluate_frontier_on_subset(f_a, wf_metrics_by_fp, indices, ref_f1, ref_f2)["hv"]
            for f_a in frontiers_a_by_seed
        ) / len(frontiers_a_by_seed)
        hvb = sum(
            evaluate_frontier_on_subset(f_b, wf_metrics_by_fp, indices, ref_f1, ref_f2)["hv"]
            for f_b in frontiers_b_by_seed
        ) / len(frontiers_b_by_seed)
        return hva - hvb

    obs = _mean_hv_diff(full_idx)
    rng = random.Random(seed)
    boots = sorted(_mean_hv_diff(rng.choices(full_idx, k=m_tasks)) for _ in range(n_boot))
    pct_lo = boots[int(0.025 * (n_boot - 1))]
    pct_hi = boots[int(0.975 * (n_boot - 1))]

    # BCa adjustment via leave-one-task-out jackknife
    from statistics import NormalDist

    norm = NormalDist(0.0, 1.0)
    less = sum(1 for b in boots if b < obs)
    eq = sum(1 for b in boots if abs(b - obs) <= 1e-15)
    prop = (less + 0.5 * eq) / n_boot
    method = "bca"
    lo, hi = pct_lo, pct_hi
    if 1e-5 < prop < 1.0 - 1e-5:
        z0 = norm.inv_cdf(prop)
        jack = [_mean_hv_diff([j for j in full_idx if j != i]) for i in full_idx]
        jm = sum(jack) / m_tasks
        num = sum((jm - jv) ** 3 for jv in jack)
        den = sum((jm - jv) ** 2 for jv in jack)
        a_hat = num / (6.0 * (den ** 1.5)) if den > 1e-15 else 0.0
        z_lo, z_hi = norm.inv_cdf(0.025), norm.inv_cdf(0.975)
        d1 = 1.0 - a_hat * (z0 + z_lo)
        d2 = 1.0 - a_hat * (z0 + z_hi)
        if abs(d1) > 1e-9 and abs(d2) > 1e-9:
            q1 = max(0.0, min(1.0, norm.cdf(z0 + (z0 + z_lo) / d1)))
            q2 = max(0.0, min(1.0, norm.cdf(z0 + (z0 + z_hi) / d2)))
            if q1 <= q2:
                lo = boots[int(q1 * (n_boot - 1))]
                hi = boots[int(q2 * (n_boot - 1))]
            else:
                method = "percentile_fallback"
        else:
            method = "percentile_fallback"
    else:
        method = "percentile_fallback"

    return {
        "observed_hv_diff": round(obs, 6),
        "ci95_low": round(lo, 6),
        "ci95_high": round(hi, 6),
        "percentile_low": round(pct_lo, 6),
        "percentile_high": round(pct_hi, 6),
        "method": method,
        "n_boot": n_boot,
        "m_tasks": m_tasks,
    }


def render_frontier_svg(
    out_path: Path,
    title: str,
    ref_f2: float,
    series: dict[str, list[tuple[float, float]]],
) -> None:
    """生成论文级留出集 2D 前沿覆盖 SVG（X=单题 USD 成本，Y=留出修复率 %）。"""
    w, h = 760, 460
    ml, mr, mt, mb = 78, 36, 52, 68
    pw, ph = w - ml - mr, h - mt - mb
    colors = {
        "NSGA-II (Equal Budget)": "#0f766e",
        "Scalar-Sweep K=3 (Top-3)": "#dc2626",
        "Scalar-Sweep K=3 (All-Archive)": "#ea580c",
        "Static Baselines (A/B2/B4/B5)": "#475569",
    }

    def sx(usd: float) -> float:
        return ml + min(1.0, max(0.0, usd / ref_f2)) * pw

    def sy(sr: float) -> float:
        return mt + (1.0 - min(1.0, max(0.0, sr))) * ph

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="16" font-weight="bold" fill="#0f172a">{title}</text>',
    ]
    # Grid lines
    for i in range(6):
        sr_val = i * 0.2
        y = sy(sr_val)
        parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{w-mr}" y2="{y:.1f}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{ml-10}" y="{y+4:.1f}" text-anchor="end" font-family="sans-serif" font-size="11" fill="#475569">{sr_val*100:.0f}%</text>')
    for i in range(6):
        u_val = ref_f2 * i / 5.0
        x = sx(u_val)
        parts.append(f'<line x1="{x:.1f}" y1="{mt}" x2="{x:.1f}" y2="{h-mb}" stroke="#e2e8f0" stroke-width="1"/>')
        parts.append(f'<text x="{x:.1f}" y="{h-mb+18}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#475569">${u_val:.4f}</text>')

    # Cost cap vertical dashed lines
    for cname, cap in COST_CAPS_USD.items():
        if cap <= ref_f2:
            x = sx(cap)
            parts.append(f'<line x1="{x:.1f}" y1="{mt}" x2="{x:.1f}" y2="{h-mb}" stroke="#94a3b8" stroke-dasharray="4,4" stroke-width="1"/>')
            parts.append(f'<text x="{x+3:.1f}" y="{mt+14}" font-family="sans-serif" font-size="10" fill="#64748b">{cname}</text>')

    # Axes
    parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{h-mb}" stroke="#334155" stroke-width="1.5"/>')
    parts.append(f'<line x1="{ml}" y1="{h-mb}" x2="{w-mr}" y2="{h-mb}" stroke="#334155" stroke-width="1.5"/>')
    parts.append(f'<text x="{ml + pw/2}" y="{h-18}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#1e293b">Average Cost per Task (USD, ref r2=${ref_f2:.4f})</text>')
    parts.append(f'<text x="20" y="{mt + ph/2}" text-anchor="middle" font-family="sans-serif" font-size="12" fill="#1e293b" transform="rotate(-90 20 {mt + ph/2})">Unseen Holdout Resolved Rate (%)</text>')

    # Plot series
    for name, pts in series.items():
        col = colors.get(name, "#2563eb")
        pts_sorted = sorted(pts, key=lambda p: p[0])
        if len(pts_sorted) >= 2 and "Static" not in name:
            poly = " ".join(f"{sx(u):.1f},{sy(sr):.1f}" for u, sr in pts_sorted)
            dash = ' stroke-dasharray="6,3"' if "Scalar" in name else ""
            parts.append(f'<polyline points="{poly}" fill="none" stroke="{col}" stroke-width="2.2"{dash}/>')
        for u, sr in pts_sorted:
            r = 5.5 if "NSGA" in name else 4.5
            parts.append(f'<circle cx="{sx(u):.1f}" cy="{sy(sr):.1f}" r="{r}" fill="{col}" stroke="#ffffff" stroke-width="1.2"/>')

    # Legend
    lx, ly = w - mr - 235, h - mb - 95
    parts.append(f'<rect x="{lx}" y="{ly}" width="228" height="86" rx="6" fill="#ffffff" fill-opacity="0.92" stroke="#cbd5e1"/>')
    for idx, (name, _) in enumerate(series.items()):
        col = colors.get(name, "#2563eb")
        yy = ly + 20 + idx * 19
        parts.append(f'<circle cx="{lx+14}" cy="{yy-4}" r="4.5" fill="{col}"/>')
        parts.append(f'<text x="{lx+26}" y="{yy}" font-family="sans-serif" font-size="11" fill="#1e293b">{name}</text>')

    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="第一段任务 2：真·等预算前沿对照 + M=35 原生历史留出闭卷评测")
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 100, 2025])
    parser.add_argument("--extra-budget", type=int, default=18, help="除 4 个公共种子外的额外唯一工作流评估次数（须为 3 的倍数）")
    parser.add_argument("--smoke-test-size", type=int, default=6, help="对称两阶段冒烟题数（两组完全对称，0 表示禁用）")
    parser.add_argument("--dry-run-freeze-only", action="store_true", help="仅做训练集等预算搜索并导出冻结清单，暂不跑留出集")
    parser.add_argument("--eval-from-frozen", action="store_true", help="直接加载已冻结的 frozen_frontier_manifest.json 续跑 Holdout-35 闭卷评测")
    args = parser.parse_args()
    smoke_sz = args.smoke_test_size if args.smoke_test_size > 0 else None

    assert args.extra_budget % len(SCALAR_BETAS_K3) == 0, "--extra-budget 必须能被 3 整除"
    per_weight_budget = args.extra_budget // len(SCALAR_BETAS_K3)

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    print(f"[INIT] schema.py SHA-256 verified: {schema_sha}", flush=True)
    print(f"[INIT] Train-20={len(NATIVE_HIST_TRAIN_20_IDS)}, Holdout-15={len(NATIVE_HIST_HOLDOUT_15_IDS)}, Holdout-35={len(NATIVE_HIST_HOLDOUT_35_IDS)}", flush=True)
    assert set(NATIVE_HIST_TRAIN_20_IDS).isdisjoint(set(NATIVE_HIST_HOLDOUT_35_IDS)), "严禁训练与留出集交集！"

    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    inner = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
    )
    ev = WarmReadOnlyIsolatedEvaluator(
        inner=inner,
        cache_file=CACHE_FILE,
        telemetry_file=TELEMETRY_CACHE_FILE,
        write_profile=NEW_PROFILE,
        warm_read_profile=WARM_READONLY_PROFILE,
    )

    # 1. 加载 4 个公共初始种子并在 Train-20 上先评估（预注册参考点 r2 严格来自训练集基线！）
    seed_wfs = load_seed_workflows(PROJECT_ROOT / "configs")
    single_wf = build_single_agent_workflow()
    by_id = {w.workflow_id: w for w in seed_wfs}
    base_baselines: dict[str, WorkflowConfig] = {
        "Group_A_SingleAgent": single_wf,
        "Group_B2_Minimal2Stage": by_id["wf_minimal_2stage"],
        "Group_B4_Standard4Stage": by_id["wf_repair_baseline"],
        "Group_B5_Deep5Stage": by_id["wf_deep_5stage"],
    }
    evo_seeds: list[WorkflowConfig] = list(base_baselines.values())
    shared_seed_fps = {workflow_fingerprint(w) for w in evo_seeds}

    frozen_path = DOCS_OUT_DIR / "frozen_frontier_manifest.json"
    if args.eval_from_frozen and frozen_path.exists():
        manifest = json.loads(frozen_path.read_text(encoding="utf-8"))
        ref_f1 = float(manifest["preregistered_reference_point"]["r1_one_minus_sr"])
        ref_f2 = float(manifest["preregistered_reference_point"]["r2_usd_per_task"])
        train_baseline_costs = dict(manifest["preregistered_reference_point"]["train_baseline_costs_usd"])
        seed_records = dict(manifest["seed_frozen_frontiers"])
        train_meta_by_fp = dict(manifest["train_metrics_by_fp"])
        frozen_workflows = dict(manifest["frozen_workflows_by_fp"])
        manifest_hash = str(manifest["frozen_manifest_sha256"])
        assert manifest_hash == hashlib.sha256(json.dumps(seed_records, sort_keys=True).encode("utf-8")).hexdigest(), "冻结清单 SHA-256 校验失败！"
        print(f"[RESUME FROZEN] Loaded {frozen_path} ({len(frozen_workflows)} unique workflows, sha={manifest_hash[:12]}, r2=${ref_f2:.6f})", flush=True)
    else:
        print("\n=== Step 1: Pre-register Reference Point r2 from Train-20 Static Baselines ===", flush=True)
        train_baseline_costs: dict[str, float] = {}
        for bname, bwf in base_baselines.items():
            bres = ev.evaluate(bwf, NATIVE_HIST_TRAIN_20_IDS)
            avg_usd, _ = compute_workflow_usd_cost(bwf, bres, DEFAULT_MODEL_PRICING_USD_PER_1M)
            sr = sum(1 for r in bres if r.resolved) / len(bres)
            train_baseline_costs[bname] = round(avg_usd, 6)
            print(f"  [Train-20 Baseline] {bname:26s}: SR={sr*100:5.1f}%, avg_usd=${avg_usd:.5f}", flush=True)

        ref_f1 = 1.0
        ref_f2 = round(1.2 * max(train_baseline_costs.values()), 6)
        print(f"  -> Pre-registered Reference Point: r1={ref_f1}, r2=${ref_f2:.6f}", flush=True)

        # 2. 等预算训练搜索（严格在 Train-20 上冻结全部前沿工作流）
        print(f"\n=== Step 2: Equal-Budget Training Search on Train-20 (shared=4, extra={args.extra_budget}, K=3x{per_weight_budget}) ===", flush=True)
        frozen_workflows: dict[str, dict[str, Any]] = {}
        train_meta_by_fp: dict[str, dict[str, Any]] = {}
        seed_records: dict[str, dict[str, Any]] = {}

        def _register_ind(ind: Individual) -> str:
            assert ind.payload is not None
            fp = workflow_fingerprint(ind.payload)
            if fp not in frozen_workflows:
                frozen_workflows[fp] = ind.payload.model_dump(mode="json")
            if fp not in train_meta_by_fp:
                train_meta_by_fp[fp] = {
                    "workflow_id": ind.workflow_id,
                    "train_sr": round(ind.objectives.resolved_rate, 6),
                    "train_usd": round(ind.objectives.avg_cost_usd or (ind.objectives.effective_cost() / 1e6), 6),
                }
            return fp

        # Register static baselines too
        for bname, bwf in base_baselines.items():
            fp = workflow_fingerprint(bwf)
            frozen_workflows[fp] = bwf.model_dump(mode="json")
            bres = ev.evaluate(bwf, NATIVE_HIST_TRAIN_20_IDS)
            avg_usd, _ = compute_workflow_usd_cost(bwf, bres, DEFAULT_MODEL_PRICING_USD_PER_1M)
            train_meta_by_fp[fp] = {
                "workflow_id": bwf.workflow_id,
                "train_sr": round(sum(1 for r in bres if r.resolved) / len(bres), 6),
                "train_usd": round(avg_usd, 6),
            }

        train_feats_list = build_public_features(f2p, NATIVE_HIST_TRAIN_20_IDS, zero_prior=False)
        train_feats = {f.task_id: f for f in train_feats_list}
        holdout_feats_35 = build_public_features(f2p, NATIVE_HIST_HOLDOUT_35_IDS, zero_prior=False)

        for sd in args.seeds:
            print(f"\n--- Seed {sd} ---", flush=True)
            # (A) NSGA-II (Group H: subgraph + guided + USD)
            cfg_nsga = EngineConfig(
                population_size=6,
                generations=5,  # 上限 30，硬截断在 extra_budget=24
                selection_mode="nsga2",
                crossover_mode="subgraph",
                mutation_mode="guided",
                smoke_test_size=smoke_sz,
                smoke_min_progress=0.35,
                cost_metric="usd",
                model_pricing=DEFAULT_MODEL_PRICING_USD_PER_1M,
                niche_slots=0,
                seed=sd,
            )
            eng_nsga = BudgetCappedEvolutionEngine(
                evaluator=ev,
                task_ids=NATIVE_HIST_TRAIN_20_IDS,
                config=cfg_nsga,
                feedback_provider=AttributedFeedbackProvider(),
                mutator=FeedbackMutator(model_pool=HETERO_MODEL_POOL),
                max_extra_unique_evals=args.extra_budget,
                shared_seed_fps=shared_seed_fps,
            )
            res_nsga = eng_nsga.run(evo_seeds)
            nsga_nd = select_train_nondominated(res_nsga.archive.members)
            nsga_fps = [_register_ind(ind) for ind in nsga_nd]
            print(
                f"  [NSGA-II] extra_evals={eng_nsga.extra_unique_evals_used}/{args.extra_budget}, "
                f"train_frontier_size={len(nsga_fps)}, fps={nsga_fps}",
                flush=True,
            )

            # (B) Scalar-Sweep K=3 (完全同算子 subgraph+guided+USD，3 档权重每档精确 per_weight_budget)
            scalar_top_inds: list[Individual] = []
            scalar_all_inds: list[Individual] = []
            scalar_extra_total = 0
            per_w_summary: dict[str, Any] = {}
            for w_idx, (w_name, beta) in enumerate(SCALAR_BETAS_K3):
                cfg_sc = EngineConfig(
                    population_size=4,
                    generations=3,  # 硬截断在 per_weight_budget=8
                    selection_mode="scalar",
                    scalar_beta=beta,
                    crossover_mode="subgraph",
                    mutation_mode="guided",
                    smoke_test_size=smoke_sz,
                smoke_min_progress=0.35,
                    cost_metric="usd",
                    model_pricing=DEFAULT_MODEL_PRICING_USD_PER_1M,
                    niche_slots=0,
                    seed=sd + 1000 * (w_idx + 1),
                )
                eng_sc = BudgetCappedEvolutionEngine(
                    evaluator=ev,
                    task_ids=NATIVE_HIST_TRAIN_20_IDS,
                    config=cfg_sc,
                    feedback_provider=AttributedFeedbackProvider(),
                    mutator=FeedbackMutator(model_pool=HETERO_MODEL_POOL),
                    max_extra_unique_evals=per_weight_budget,
                    shared_seed_fps=shared_seed_fps,
                )
                res_sc = eng_sc.run(evo_seeds)
                scalar_extra_total += eng_sc.extra_unique_evals_used
                valid_sc_inds = [
                    ind for ind in eng_sc.all_evaluated_inds if ind.workflow_id not in eng_sc._aborted_ids
                ] or eng_sc.all_evaluated_inds
                best_sc = max(
                    valid_sc_inds,
                    key=lambda ind: (scalar_reward(ind, beta), ind.objectives.progress_score),
                )
                scalar_top_inds.append(best_sc)
                scalar_all_inds.extend(valid_sc_inds)
                per_w_summary[w_name] = {
                    "beta": beta,
                    "extra_evals_used": eng_sc.extra_unique_evals_used,
                    "best_fp": _register_ind(best_sc),
                    "best_train_sr": round(best_sc.objectives.resolved_rate, 4),
                    "best_train_usd": round(best_sc.objectives.avg_cost_usd or 0.0, 6),
                }

            sc_top_nd = select_train_nondominated(scalar_top_inds)
            sc_all_nd = select_train_nondominated(scalar_all_inds)
            sc_top_fps = [_register_ind(ind) for ind in sc_top_nd]
            sc_all_fps = [_register_ind(ind) for ind in sc_all_nd]
            print(
                f"  [Scalar-Sweep K=3] extra_evals={scalar_extra_total}/{args.extra_budget}, "
                f"top3_nd={len(sc_top_fps)} ({sc_top_fps}), all_arch_nd={len(sc_all_fps)} ({sc_all_fps})",
                flush=True,
            )

            # (C) 同预算 Group D (NSGA-II + attribute crossover) 供 M=35 消融扩展
            cfg_d = EngineConfig(
                population_size=6,
                generations=5,
                selection_mode="nsga2",
                crossover_mode="attribute",
                mutation_mode="guided",
                smoke_test_size=smoke_sz,
                smoke_min_progress=0.35,
                cost_metric="usd",
                model_pricing=DEFAULT_MODEL_PRICING_USD_PER_1M,
                niche_slots=0,
                seed=sd,
            )
            eng_d = BudgetCappedEvolutionEngine(
                evaluator=ev,
                task_ids=NATIVE_HIST_TRAIN_20_IDS,
                config=cfg_d,
                feedback_provider=AttributedFeedbackProvider(),
                mutator=FeedbackMutator(model_pool=HETERO_MODEL_POOL),
                max_extra_unique_evals=args.extra_budget,
                shared_seed_fps=shared_seed_fps,
            )
            res_d = eng_d.run(evo_seeds)
            d_nd = select_train_nondominated(res_d.archive.members)
            d_fps = [_register_ind(ind) for ind in d_nd]
            print(
                f"  [Group D Attr-NSGA2] extra_evals={eng_d.extra_unique_evals_used}/{args.extra_budget}, "
                f"train_frontier_size={len(d_fps)}",
                flush=True,
            )

            # 训练期零泄漏拟合 LearnedWorkflowSelector (HighRel) 冻结每道留出题的路由选择（纯训练特征+训练评估缓存，零测试泄漏！）
            lsel_nsga = LearnedWorkflowSelector(
                res_nsga.archive, eval_history=res_nsga.eval_cache, train_features=train_feats, cost_lambda=0.015, ref_tokens=4000.0
            )
            lsel_d = LearnedWorkflowSelector(
                res_d.archive, eval_history=res_d.eval_cache, train_features=train_feats, cost_lambda=0.015, ref_tokens=4000.0
            )
            nsga_routed_map_35: dict[str, str] = {}
            d_routed_map_35: dict[str, str] = {}
            for feat in holdout_feats_35:
                w_h = lsel_nsga.select(feat).individual.payload
                w_d = lsel_d.select(feat).individual.payload
                assert w_h is not None and w_d is not None
                fp_h = workflow_fingerprint(w_h)
                fp_d = workflow_fingerprint(w_d)
                if fp_h not in frozen_workflows:
                    frozen_workflows[fp_h] = w_h.model_dump(mode="json")
                if fp_d not in frozen_workflows:
                    frozen_workflows[fp_d] = w_d.model_dump(mode="json")
                nsga_routed_map_35[feat.task_id] = fp_h
                d_routed_map_35[feat.task_id] = fp_d

            seed_records[str(sd)] = {
                "seed": sd,
                "nsga2": {
                    "extra_evals_used": eng_nsga.extra_unique_evals_used,
                    "frontier_fps": nsga_fps,
                    "learned_highrel_routed_fp_by_task": nsga_routed_map_35,
                },
                "scalar_sweep_k3": {
                    "extra_evals_used": scalar_extra_total,
                    "per_weight": per_w_summary,
                    "top3_nondominated_fps": sc_top_fps,
                    "all_archive_nondominated_fps": sc_all_fps,
                },
                "group_d_attr_nsga2": {
                    "extra_evals_used": eng_d.extra_unique_evals_used,
                    "frontier_fps": d_fps,
                    "learned_highrel_routed_fp_by_task": d_routed_map_35,
                },
            }

        # 3. 导出只读冻结清单（严禁留出集参与任何筛选）
        manifest = {
            "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "schema_sha256": schema_sha,
            "train_tasks": list(NATIVE_HIST_TRAIN_20_IDS),
            "holdout_15_tasks": list(NATIVE_HIST_HOLDOUT_15_IDS),
            "holdout_35_tasks": list(NATIVE_HIST_HOLDOUT_35_IDS),
            "budget_protocol": {
                "shared_seed_evals": len(shared_seed_fps),
                "extra_unique_evals_per_method": args.extra_budget,
                "scalar_k": len(SCALAR_BETAS_K3),
                "scalar_extra_per_weight": per_weight_budget,
                "scalar_betas": SCALAR_BETAS_K3,
            },
            "preregistered_reference_point": {
                "r1_one_minus_sr": ref_f1,
                "r2_usd_per_task": ref_f2,
                "train_baseline_costs_usd": train_baseline_costs,
            },
            "preregistered_cost_caps_usd": COST_CAPS_USD,
            "seed_frozen_frontiers": seed_records,
            "train_metrics_by_fp": train_meta_by_fp,
            "frozen_workflows_by_fp": frozen_workflows,
        }
        manifest_hash = hashlib.sha256(
            json.dumps(manifest["seed_frozen_frontiers"], sort_keys=True).encode("utf-8")
        ).hexdigest()
        manifest["frozen_manifest_sha256"] = manifest_hash

        for out_dir in (DOCS_OUT_DIR, LOCAL_OUT_DIR):
            _atomic_write_json(out_dir / "frozen_frontier_manifest.json", manifest)
        print(f"\n[FROZEN] Exported frozen_frontier_manifest.json ({len(frozen_workflows)} unique workflows, sha={manifest_hash[:12]})", flush=True)

    if args.dry_run_freeze_only:
        print("[DRY-RUN] Freeze only complete. Exiting before holdout evaluation.", flush=True)
        return

    # 4. 一次性闭卷评测：在 Holdout-35 上评估全部冻结唯一工作流
    print(f"\n=== Step 3: One-Shot Blind Holdout-35 Evaluation ({len(frozen_workflows)} unique frozen workflows x 35 tasks) ===", flush=True)
    wf_metrics_by_fp: dict[str, dict[str, Any]] = {}
    for idx_w, (fp, wf_dict) in enumerate(frozen_workflows.items(), 1):
        wf_obj = WorkflowConfig.model_validate(wf_dict)
        res_35 = ev.evaluate(wf_obj, NATIVE_HIST_HOLDOUT_35_IDS)
        resolved_vec = [bool(r.resolved) for r in res_35]
        usd_vec: list[float] = []
        for r in res_35:
            u_one, _ = compute_workflow_usd_cost(wf_obj, [r], DEFAULT_MODEL_PRICING_USD_PER_1M)
            usd_vec.append(u_one)
        sr15 = sum(resolved_vec[:15]) / 15.0
        sr35 = sum(resolved_vec) / 35.0
        usd35 = sum(usd_vec) / 35.0
        tm = train_meta_by_fp.get(fp, {"workflow_id": wf_obj.workflow_id, "train_sr": 0.0, "train_usd": usd35})
        wf_metrics_by_fp[fp] = {
            "fp": fp,
            "workflow_id": wf_obj.workflow_id,
            "train_sr": tm["train_sr"],
            "train_usd": tm["train_usd"],
            "holdout15_sr": round(sr15, 6),
            "holdout35_sr": round(sr35, 6),
            "holdout35_usd": round(usd35, 6),
            "resolved_vec": resolved_vec,
            "usd_vec": [round(u, 8) for u in usd_vec],
        }
        print(
            f"  [{idx_w:2d}/{len(frozen_workflows)}] {wf_obj.workflow_id:28s} ({fp}) | "
            f"H15={sr15*100:5.1f}% | H35={sr35*100:5.1f}% ({sum(resolved_vec):2d}/35) @ ${usd35:.5f}",
            flush=True,
        )

    # 5. 计算 M=15 与 M=35 留出前沿覆盖 HV、簇级 BCa 95% 区间与三档成本帽胜率
    print("\n=== Step 4: Computing Frontier HV, Cluster BCa 95% CI, and Cost-Cap Coverage ===", flush=True)
    nsga_fronts = [seed_records[str(sd)]["nsga2"]["frontier_fps"] for sd in args.seeds]
    sc_top_fronts = [seed_records[str(sd)]["scalar_sweep_k3"]["top3_nondominated_fps"] for sd in args.seeds]
    sc_all_fronts = [seed_records[str(sd)]["scalar_sweep_k3"]["all_archive_nondominated_fps"] for sd in args.seeds]
    d_fronts = [seed_records[str(sd)]["group_d_attr_nsga2"]["frontier_fps"] for sd in args.seeds]
    static_fps = [workflow_fingerprint(w) for w in base_baselines.values()]

    def _summarize_split(split_name: str, indices: list[int]) -> dict[str, Any]:
        m_cnt = len(indices)
        methods = {
            "nsga2_equal_budget": nsga_fronts,
            "scalar_sweep_k3_top3": sc_top_fronts,
            "scalar_sweep_k3_all_archive": sc_all_fronts,
            "group_d_attr_equal_budget": d_fronts,
            "static_baselines_4": [static_fps for _ in args.seeds],
        }
        per_method: dict[str, Any] = {}
        for mname, fronts in methods.items():
            seed_evals = [
                evaluate_frontier_on_subset(f_fps, wf_metrics_by_fp, indices, ref_f1, ref_f2)
                for f_fps in fronts
            ]
            hvs = [e["hv"] for e in seed_evals]
            mean_hv = sum(hvs) / len(hvs)
            std_hv = math.sqrt(sum((x - mean_hv) ** 2 for x in hvs) / max(1, len(hvs) - 1)) if len(hvs) > 1 else 0.0
            caps_tr = {
                c: round(sum(e["caps_train_routed"][c] for e in seed_evals) / len(seed_evals), 6)
                for c in COST_CAPS_USD
            }
            caps_ho = {
                c: round(sum(e["caps_holdout_covered"][c] for e in seed_evals) / len(seed_evals), 6)
                for c in COST_CAPS_USD
            }
            per_method[mname] = {
                "mean_hv": round(mean_hv, 6),
                "std_hv": round(std_hv, 6),
                "per_seed_hv": hvs,
                "mean_caps_train_routed": caps_tr,
                "mean_caps_holdout_covered": caps_ho,
                "per_seed_detail": seed_evals,
            }

        # Cluster BCa 95% CI on HV differences
        hv_diffs = {
            "nsga2_vs_scalar_top3": cluster_bootstrap_hv_diff_bca(
                nsga_fronts, sc_top_fronts, wf_metrics_by_fp, m_cnt, ref_f1, ref_f2
            ),
            "nsga2_vs_scalar_all_archive": cluster_bootstrap_hv_diff_bca(
                nsga_fronts, sc_all_fronts, wf_metrics_by_fp, m_cnt, ref_f1, ref_f2
            ),
            "nsga2_vs_group_d_attr": cluster_bootstrap_hv_diff_bca(
                nsga_fronts, d_fronts, wf_metrics_by_fp, m_cnt, ref_f1, ref_f2
            ),
            "nsga2_vs_static_baselines": cluster_bootstrap_hv_diff_bca(
                nsga_fronts, [static_fps for _ in args.seeds], wf_metrics_by_fp, m_cnt, ref_f1, ref_f2
            ),
        }

        # Also compute task-level cluster permutation tests for LearnedHighRel routed H vs D & vs static baselines
        sub_tids = [NATIVE_HIST_HOLDOUT_35_IDS[i] for i in indices]
        h_routed_mat = [
            [wf_metrics_by_fp[seed_records[str(sd)]["nsga2"]["learned_highrel_routed_fp_by_task"][tid]]["resolved_vec"][i] for i, tid in zip(indices, sub_tids)]
            for sd in args.seeds
        ]
        d_routed_mat = [
            [wf_metrics_by_fp[seed_records[str(sd)]["group_d_attr_nsga2"]["learned_highrel_routed_fp_by_task"][tid]]["resolved_vec"][i] for i, tid in zip(indices, sub_tids)]
            for sd in args.seeds
        ]
        routed_tests: dict[str, Any] = {
            "H_routed_vs_D_routed": evaluate_paired_clusters(sub_tids, h_routed_mat, d_routed_mat),
        }
        for bname, bwf in base_baselines.items():
            bfp = workflow_fingerprint(bwf)
            b_vec = [wf_metrics_by_fp[bfp]["resolved_vec"][i] for i in indices]
            routed_tests[f"H_routed_vs_{bname}"] = evaluate_paired_clusters(
                sub_tids, h_routed_mat, [b_vec for _ in args.seeds]
            )

        return {
            "split": split_name,
            "m_tasks": m_cnt,
            "methods": per_method,
            "hv_diff_cluster_bca": hv_diffs,
            "routed_cluster_tests": routed_tests,
        }

    summary_m15 = _summarize_split("NATIVE_HIST_HOLDOUT_15", list(range(15)))
    summary_m35 = _summarize_split("NATIVE_HIST_HOLDOUT_35", list(range(35)))

    # Render SVG for Holdout-35 (pooled union non-dominated frontier across 3 seeds for clear visualization)
    def _union_nd_points(fronts: Sequence[Sequence[str]]) -> list[tuple[float, float]]:
        uniq_fps = sorted({fp for f in fronts for fp in f})
        raw = [(wf_metrics_by_fp[fp]["holdout35_usd"], wf_metrics_by_fp[fp]["holdout35_sr"]) for fp in uniq_fps]
        raw.sort(key=lambda x: (x[0], -x[1]))
        nd: list[tuple[float, float]] = []
        best_sr = -1.0
        for u, sr in raw:
            if sr > best_sr + 1e-12:
                nd.append((u, sr))
                best_sr = sr
        return nd

    svg_series = {
        "NSGA-II (Equal Budget)": _union_nd_points(nsga_fronts),
        "Scalar-Sweep K=3 (Top-3)": _union_nd_points(sc_top_fronts),
        "Scalar-Sweep K=3 (All-Archive)": _union_nd_points(sc_all_fronts),
        "Static Baselines (A/B2/B4/B5)": [
            (wf_metrics_by_fp[fp]["holdout35_usd"], wf_metrics_by_fp[fp]["holdout35_sr"]) for fp in static_fps
        ],
    }
    for out_dir in (DOCS_OUT_DIR, LOCAL_OUT_DIR):
        render_frontier_svg(
            out_dir / "frontier_coverage_m35.svg",
            f"Equal-Budget Frontier Coverage on Unseen Native Holdout-35 (E={4+args.extra_budget})",
            ref_f2,
            svg_series,
        )

    report = {
        "experiment": "stage1_task2_equal_budget_frontier_and_holdout35",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "frozen_manifest_sha256": manifest_hash,
        "cache_profile": NEW_PROFILE,
        "warm_read_profile": WARM_READONLY_PROFILE,
        "cache_stats": {"new_hits": ev.hits, "warm_hits": ev.warm_hits, "api_misses": ev.misses},
        "preregistered_reference_point": {"r1": ref_f1, "r2_usd": ref_f2},
        "preregistered_cost_caps_usd": COST_CAPS_USD,
        "holdout_15": summary_m15,
        "holdout_35": summary_m35,
        "workflow_holdout35_table": {
            fp: {k: v for k, v in m.items() if k not in ("resolved_vec", "usd_vec")}
            for fp, m in wf_metrics_by_fp.items()
        },
        "elapsed_sec": round(time.time() - t0, 2),
    }

    for out_dir in (DOCS_OUT_DIR, LOCAL_OUT_DIR):
        _atomic_write_json(out_dir / "frontier_coverage_report.json", report)

    print("\n=== SUMMARY (Holdout-35, M=35) ===", flush=True)
    for mname, info in summary_m35["methods"].items():
        print(
            f"  {mname:30s}: HV={info['mean_hv']:.4f}±{info['std_hv']:.4f} | "
            f"TrainRoutedCaps={info['mean_caps_train_routed']} | "
            f"HoldoutCaps={info['mean_caps_holdout_covered']}",
            flush=True,
        )
    print("\nHV Diff Cluster BCa 95% CI (M=35):", flush=True)
    for k, v in summary_m35["hv_diff_cluster_bca"].items():
        print(f"  {k:32s}: diff={v['observed_hv_diff']:+.4f}, CI95=[{v['ci95_low']:+.4f}, {v['ci95_high']:+.4f}] ({v['method']})", flush=True)
    print("\nRouted Cluster Permutation Tests (M=35):", flush=True)
    for k, v in summary_m35["routed_cluster_tests"].items():
        sf = v["exact_sign_flip"]
        ci = v["bca_95_ci"]
        print(
            f"  {k:32s}: {v['mean_rate_a']*100:.1f}% vs {v['mean_rate_b']*100:.1f}% "
            f"({v['mean_diff']*100:+.1f}pp), W/T/L={v['task_level_counts']['win']}/{v['task_level_counts']['tie']}/{v['task_level_counts']['loss']}, "
            f"p2={sf['p_two_sided']:.4f}, BCa=[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp",
            flush=True,
        )
    print(f"\n[DONE] Saved frontier_coverage_report.json in {report['elapsed_sec']}s (api_misses={ev.misses})", flush=True)


if __name__ == "__main__":
    main()
