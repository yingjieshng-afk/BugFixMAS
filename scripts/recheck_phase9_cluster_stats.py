"""第一段任务 1：全口径题级簇统计重算脚本（纯标准库，零 API 消耗）。

统计规范（对照 docs/two_stage_execution_plan_v2.md）：
1. 启动时硬校验 src/interfaces/schema.py 的 SHA-256 哈希，契约变动立即退出；
2. 解决同一题跨多种子/多工作流的相关性问题：按“题目”作为独立统计簇聚合；
3. 对每对比较计算：
   - 精确符号翻转置换检验（M <= 18 时枚举全部 2^M 种翻转，输出双尾与单侧精确 p 值）；
   - 簇级 BCa（Bias-Corrected and Accelerated）95% 自助法置信区间（B = 10,000, seed = 42）；
   - 题级 Cliff's delta（在 M 道题均分向量上重算）；
   - 双计数口径：题级 胜/平/负（/M）与 题次 胜/平/负（/S*M）及全部非零题明细。
4. 完整覆盖 Exp 9B（端到端 + 同路由器控制变量 + 同档案路由器增益 + 对静态基线）、
   Exp 8B（SymPy Hist-10 × 3 seeds）、Exp 9A（repro_tester 消融）与 Exp 9C v2（零先验盲测）。
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist
from typing import Any, Dict, List, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "src" / "interfaces" / "schema.py"
EXPECTED_SCHEMA_SHA256 = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"

PHASE9_DOCS_DIR = REPO_ROOT / "docs" / "results" / "phase9_breakthroughs"
PHASE9_OUT_DIR = REPO_ROOT / "outputs" / "phase9_breakthroughs"
PHASE8_DOCS_DIR = REPO_ROOT / "docs" / "results" / "phase5_step8_rigor"

_STD_NORM = NormalDist(0.0, 1.0)


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_schema_contract_integrity() -> str:
    actual = compute_file_sha256(SCHEMA_PATH)
    if actual != EXPECTED_SCHEMA_SHA256:
        raise RuntimeError(
            f"[CONTRACT VIOLATION] {SCHEMA_PATH} SHA-256 changed!\n"
            f"  expected: {EXPECTED_SCHEMA_SHA256}\n"
            f"  actual:   {actual}"
        )
    return actual


def exact_sign_flip_permutation_test(
    diffs: Sequence[float],
    max_exact_m: int = 18,
    mc_iters: int = 100_000,
    seed: int = 42,
) -> Dict[str, Any]:
    """对 M 道题的配对均值差执行精确符号翻转置换检验。"""
    vals = [float(d) for d in diffs]
    m = len(vals)
    if m == 0:
        return {
            "m_tasks": 0,
            "nonzero_tasks": 0,
            "observed_mean_diff": 0.0,
            "p_two_sided": 1.0,
            "p_one_sided_gt": 1.0,
            "method": "empty",
        }
    t_obs = sum(vals) / m
    nz_vals = [d for d in vals if abs(d) > 1e-12]
    nz_count = len(nz_vals)
    if nz_count == 0:
        return {
            "m_tasks": m,
            "nonzero_tasks": 0,
            "observed_mean_diff": 0.0,
            "p_two_sided": 1.0,
            "p_one_sided_gt": 1.0,
            "method": "exact_all_zero",
        }

    # 零差值翻转不影响和，因此在非零子集上精确枚举与全集 2^M 数学等价但更快！
    if nz_count <= max_exact_m:
        total = 1 << nz_count
        obs_sum = sum(nz_vals)
        abs_obs = abs(obs_sum)
        ge_two = 0
        ge_one = 0
        for mask in range(total):
            s = 0.0
            for idx, v in enumerate(nz_vals):
                s += v if (mask & (1 << idx)) else -v
            if abs(s) >= abs_obs - 1e-12:
                ge_two += 1
            if s >= obs_sum - 1e-12:
                ge_one += 1
        return {
            "m_tasks": m,
            "nonzero_tasks": nz_count,
            "observed_mean_diff": round(t_obs, 6),
            "p_two_sided": round(ge_two / total, 6),
            "p_one_sided_gt": round(ge_one / total, 6),
            "min_achievable_two_sided_p": round(2.0 / total, 6) if nz_count >= 1 else 1.0,
            "method": f"exact_sign_flip_2^{nz_count}",
        }

    rng = random.Random(seed)
    obs_sum = sum(nz_vals)
    abs_obs = abs(obs_sum)
    ge_two = 0
    ge_one = 0
    for _ in range(mc_iters):
        s = sum(v if rng.getrandbits(1) else -v for v in nz_vals)
        if abs(s) >= abs_obs - 1e-12:
            ge_two += 1
        if s >= obs_sum - 1e-12:
            ge_one += 1
    return {
        "m_tasks": m,
        "nonzero_tasks": nz_count,
        "observed_mean_diff": round(t_obs, 6),
        "p_two_sided": round((ge_two + 1) / (mc_iters + 1), 6),
        "p_one_sided_gt": round((ge_one + 1) / (mc_iters + 1), 6),
        "method": f"mc_sign_flip_{mc_iters}",
    }


def _percentile_sorted(sorted_vals: Sequence[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    q = max(0.0, min(1.0, q))
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, int(math.ceil(pos)))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def cluster_bca_ci(
    diffs: Sequence[float],
    n_boot: int = 10_000,
    alpha: float = 0.05,
    seed: int = 42,
) -> Dict[str, Any]:
    """按题目簇重采样的 BCa (Bias-Corrected and Accelerated) 95% 置信区间。"""
    vals = [float(d) for d in diffs]
    m = len(vals)
    if m == 0:
        return {"low": 0.0, "high": 0.0, "method": "empty"}
    theta_hat = sum(vals) / m
    if m == 1 or max(vals) - min(vals) < 1e-12:
        return {
            "low": round(theta_hat, 6),
            "high": round(theta_hat, 6),
            "percentile_low": round(theta_hat, 6),
            "percentile_high": round(theta_hat, 6),
            "method": "degenerate_constant",
        }

    rng = random.Random(seed)
    boot_means = [sum(rng.choices(vals, k=m)) / m for _ in range(n_boot)]
    boot_means.sort()

    pct_lo = _percentile_sorted(boot_means, alpha / 2.0)
    pct_hi = _percentile_sorted(boot_means, 1.0 - alpha / 2.0)

    # Bias-correction z0
    less = sum(1 for b in boot_means if b < theta_hat)
    equal = sum(1 for b in boot_means if abs(b - theta_hat) <= 1e-15)
    prop = (less + 0.5 * equal) / n_boot
    if prop <= 1e-6 or prop >= 1.0 - 1e-6:
        return {
            "low": round(pct_lo, 6),
            "high": round(pct_hi, 6),
            "percentile_low": round(pct_lo, 6),
            "percentile_high": round(pct_hi, 6),
            "method": "percentile_boundary_fallback",
        }
    z0 = _STD_NORM.inv_cdf(prop)

    # Acceleration factor a via leave-one-task-out jackknife
    total_sum = sum(vals)
    jack = [(total_sum - vals[i]) / (m - 1) for i in range(m)]
    jack_mean = sum(jack) / m
    num = sum((jack_mean - j) ** 3 for j in jack)
    den_sq = sum((jack_mean - j) ** 2 for j in jack)
    if den_sq <= 1e-15:
        a_hat = 0.0
    else:
        a_hat = num / (6.0 * (den_sq ** 1.5))

    z_lo = _STD_NORM.inv_cdf(alpha / 2.0)
    z_hi = _STD_NORM.inv_cdf(1.0 - alpha / 2.0)

    def _adj_q(z_alpha: float) -> float | None:
        denom = 1.0 - a_hat * (z0 + z_alpha)
        if abs(denom) <= 1e-9:
            return None
        return _STD_NORM.cdf(z0 + (z0 + z_alpha) / denom)

    q_lo = _adj_q(z_lo)
    q_hi = _adj_q(z_hi)
    if q_lo is None or q_hi is None or q_lo > q_hi:
        return {
            "low": round(pct_lo, 6),
            "high": round(pct_hi, 6),
            "percentile_low": round(pct_lo, 6),
            "percentile_high": round(pct_hi, 6),
            "method": "percentile_denom_fallback",
        }

    bca_lo = _percentile_sorted(boot_means, q_lo)
    bca_hi = _percentile_sorted(boot_means, q_hi)
    return {
        "low": round(bca_lo, 6),
        "high": round(bca_hi, 6),
        "percentile_low": round(pct_lo, 6),
        "percentile_high": round(pct_hi, 6),
        "z0": round(z0, 4),
        "acceleration": round(a_hat, 4),
        "method": "bca",
    }


def task_level_cliffs_delta(means_a: Sequence[float], means_b: Sequence[float]) -> Dict[str, Any]:
    """在 M 道题均分向量上重算非参数 Cliff's delta。"""
    na, nb = len(means_a), len(means_b)
    if na == 0 or nb == 0:
        return {"delta": 0.0, "magnitude": "negligible", "m_tasks": 0}
    gt = 0
    lt = 0
    for a in means_a:
        for b in means_b:
            if a > b + 1e-12:
                gt += 1
            elif a < b - 1e-12:
                lt += 1
    delta = (gt - lt) / (na * nb)
    ad = abs(delta)
    if ad < 0.147:
        mag = "negligible"
    elif ad < 0.33:
        mag = "small"
    elif ad < 0.474:
        mag = "medium"
    else:
        mag = "large"
    return {"delta": round(delta, 6), "magnitude": mag, "m_tasks": na}


def evaluate_paired_clusters(
    task_ids: Sequence[str],
    trials_a: Sequence[Sequence[bool]],
    trials_b: Sequence[Sequence[bool]],
    n_boot: int = 10_000,
    seed: int = 42,
) -> Dict[str, Any]:
    """给定 S 轮重复 × M 道题的布尔矩阵，计算完整簇级统计报告。

    trials_a / trials_b: 形状 [S][M]，每行对应一个随机种子（或工作流重复），每列对应一道题。
    """
    n_repeats = len(trials_a)
    m = len(task_ids)
    assert len(trials_b) == n_repeats, "trials_a and trials_b repeat counts mismatch"
    means_a: List[float] = []
    means_b: List[float] = []
    diffs: List[float] = []
    nonzero_detail: List[Dict[str, Any]] = []

    trial_w = 0
    trial_t = 0
    trial_l = 0
    for j in range(m):
        sa = sum(1 for s in range(n_repeats) if trials_a[s][j])
        sb = sum(1 for s in range(n_repeats) if trials_b[s][j])
        ma = sa / n_repeats
        mb = sb / n_repeats
        d = ma - mb
        means_a.append(ma)
        means_b.append(mb)
        diffs.append(d)
        if abs(d) > 1e-12:
            nonzero_detail.append(
                {
                    "task_id": task_ids[j],
                    "a_wins_out_of_repeats": sa,
                    "b_wins_out_of_repeats": sb,
                    "repeats": n_repeats,
                    "mean_diff": round(d, 4),
                }
            )
        for s in range(n_repeats):
            va = bool(trials_a[s][j])
            vb = bool(trials_b[s][j])
            if va and not vb:
                trial_w += 1
            elif vb and not va:
                trial_l += 1
            else:
                trial_t += 1

    task_w = sum(1 for d in diffs if d > 1e-12)
    task_l = sum(1 for d in diffs if d < -1e-12)
    task_t = m - task_w - task_l

    perm = exact_sign_flip_permutation_test(diffs, seed=seed)
    bca = cluster_bca_ci(diffs, n_boot=n_boot, seed=seed)
    cd = task_level_cliffs_delta(means_a, means_b)

    return {
        "m_tasks": m,
        "repeats_per_task": n_repeats,
        "total_trials": m * n_repeats,
        "mean_rate_a": round(sum(means_a) / m, 6) if m else 0.0,
        "mean_rate_b": round(sum(means_b) / m, 6) if m else 0.0,
        "mean_diff": round(sum(diffs) / m, 6) if m else 0.0,
        "exact_sign_flip": perm,
        "bca_95_ci": bca,
        "task_level_cliffs_delta": cd,
        "task_level_counts": {"win": task_w, "tie": task_t, "loss": task_l, "total": m},
        "trial_level_counts": {
            "a_only": trial_w,
            "tie": trial_t,
            "b_only": trial_l,
            "total": m * n_repeats,
        },
        "nonzero_tasks": nonzero_detail,
    }


def _extract_9b_matrix(runs: List[Dict[str, Any]], policy: str | None) -> Tuple[List[str], List[List[bool]]]:
    task_ids = [row["task_id"] for row in runs[0]["deployed_holdout_15"]["per_task"]]
    mat: List[List[bool]] = []
    for r in runs:
        src = r["deployed_holdout_15"]["per_task"] if policy is None else r["policies_holdout_15"][policy]["per_task"]
        assert [row["task_id"] for row in src] == task_ids
        mat.append([bool(row["resolved"]) for row in src])
    return task_ids, mat


def recheck_exp9b() -> Dict[str, Any]:
    d9b = json.loads((PHASE9_DOCS_DIR / "exp9b_native35_summary.json").read_text())
    runs = {g: d9b["evolutionary_groups"][g]["runs"] for g in ("C", "D", "G_rand", "H")}
    n_seeds = len(runs["H"])
    task_ids, h_dep = _extract_9b_matrix(runs["H"], None)

    out: Dict[str, Any] = {
        "m_tasks": len(task_ids),
        "seeds": d9b["seeds"],
        "system_deployed": {},
        "same_router_learned_highrel_v2": {},
        "same_router_learned_adaptive_v2": {},
        "same_router_static_best_accuracy": {},
        "within_group_router_gain_highrel_vs_heurv1": {},
        "vs_static_baselines": {},
    }

    for other in ("D", "G_rand", "C"):
        _, o_dep = _extract_9b_matrix(runs[other], None)
        out["system_deployed"][f"H_vs_{other}"] = evaluate_paired_clusters(task_ids, h_dep, o_dep)

        for pol, bucket in (
            ("learned_highrel_v2", "same_router_learned_highrel_v2"),
            ("learned_adaptive_v2", "same_router_learned_adaptive_v2"),
            ("static_best_accuracy", "same_router_static_best_accuracy"),
        ):
            _, ha = _extract_9b_matrix(runs["H"], pol)
            _, ob = _extract_9b_matrix(runs[other], pol)
            out[bucket][f"H_vs_{other}"] = evaluate_paired_clusters(task_ids, ha, ob)

    for g in ("H", "C", "D", "G_rand"):
        _, g_hi = _extract_9b_matrix(runs[g], "learned_highrel_v2")
        _, g_he = _extract_9b_matrix(runs[g], "heuristic_selector_v1")
        out["within_group_router_gain_highrel_vs_heurv1"][g] = evaluate_paired_clusters(task_ids, g_hi, g_he)

    for sname, sinfo in d9b["static_baselines_holdout_15"].items():
        s_vec = [bool(row["resolved"]) for row in sinfo["per_task"]]
        s_mat = [s_vec for _ in range(n_seeds)]
        out["vs_static_baselines"][f"H_vs_{sname}"] = evaluate_paired_clusters(task_ids, h_dep, s_mat)

    return out


def recheck_exp8b() -> Dict[str, Any]:
    path = PHASE8_DOCS_DIR / "exp8b_multiseed_hist10_summary.json"
    d8b = json.loads(path.read_text())
    runs = d8b["runs_by_group"]
    n_seeds = len(runs["H"])
    sample_tasks = runs["H"][0]["holdout_10"]["static_best_accuracy"]["per_task"]
    task_ids = [row["task_id"] for row in sample_tasks]

    def _mat(grp: str, mode: str) -> List[List[bool]]:
        res = []
        for r in runs[grp]:
            rows = r["holdout_10"][mode]["per_task"]
            assert [x["task_id"] for x in rows] == task_ids
            res.append([bool(x["resolved"]) for x in rows])
        return res

    out: Dict[str, Any] = {
        "m_tasks": len(task_ids),
        "seeds": d8b["config"]["seeds"],
        "static_best_accuracy": {},
        "learned_adaptive": {},
        "learned_highrel": {},
        "vs_static_baselines_static_best": {},
    }
    for mode in ("static_best_accuracy", "learned_adaptive", "learned_highrel"):
        h_mat = _mat("H", mode)
        for other in ("D", "G_rand", "C"):
            out[mode][f"H_vs_{other}"] = evaluate_paired_clusters(task_ids, h_mat, _mat(other, mode))

    h_sb = _mat("H", "static_best_accuracy")
    for sname, sinfo in d8b["static_baselines_holdout10"].items():
        s_vec = [bool(row["resolved"]) for row in sinfo["per_task"]]
        out["vs_static_baselines_static_best"][f"H_vs_{sname}"] = evaluate_paired_clusters(
            task_ids, h_sb, [s_vec for _ in range(n_seeds)]
        )
    return out


def recheck_exp9a() -> Dict[str, Any]:
    d9a = json.loads((PHASE9_DOCS_DIR / "exp9a_repro_summary.json").read_text())
    wfs = d9a["workflows"]
    first_wf = next(iter(wfs.values()))
    task_ids = [row["task_id"] for row in first_wf["repro_on"]["per_task"]]

    per_workflow: Dict[str, Any] = {}
    all_on: List[List[bool]] = []
    all_off: List[List[bool]] = []
    for wf_name, info in wfs.items():
        vec_on = [bool(row["resolved"]) for row in info["repro_on"]["per_task"]]
        vec_off = [bool(row["resolved"]) for row in info["repro_off"]["per_task"]]
        all_on.append(vec_on)
        all_off.append(vec_off)
        per_workflow[wf_name] = evaluate_paired_clusters(task_ids, [vec_on], [vec_off])

    pooled_clustered = evaluate_paired_clusters(task_ids, all_on, all_off)
    return {
        "m_tasks": len(task_ids),
        "num_workflows": len(wfs),
        "pooled_clustered_across_4_workflows": pooled_clustered,
        "per_workflow": per_workflow,
    }


def recheck_exp9c() -> Dict[str, Any]:
    d1 = json.loads((PHASE9_DOCS_DIR / "exp9c_reposearch_summary.json").read_text())
    d2 = json.loads((PHASE9_DOCS_DIR / "exp9c_reposearch_v2_summary.json").read_text())
    h_key = "Group_H_FullBugFixMAS_ReAct_Repro"
    task_ids = [row["task_id"] for row in d2["groups"][h_key]["per_task"]]
    h_vec = [bool(row["resolved"]) for row in d2["groups"][h_key]["per_task"]]

    v2_pairwise: Dict[str, Any] = {}
    for gname, ginfo in d2["groups"].items():
        if gname == h_key:
            continue
        o_vec = [bool(row["resolved"]) for row in ginfo["per_task"]]
        v2_pairwise[f"H_vs_{gname}"] = evaluate_paired_clusters(task_ids, [h_vec], [o_vec])

    shared = [g for g in d1["groups"] if g in d2["groups"]]
    mat_v2 = [[bool(row["resolved"]) for row in d2["groups"][g]["per_task"]] for g in shared]
    mat_v1 = [[bool(row["resolved"]) for row in d1["groups"][g]["per_task"]] for g in shared]
    v2_vs_v1_pooled = evaluate_paired_clusters(task_ids, mat_v2, mat_v1)

    return {
        "m_tasks": len(task_ids),
        "v2_pairwise": v2_pairwise,
        "v2_vs_v1_clustered_across_4_groups": v2_vs_v1_pooled,
    }


def _fmt_row(label: str, rec: Dict[str, Any]) -> str:
    sf = rec["exact_sign_flip"]
    ci = rec["bca_95_ci"]
    cd = rec["task_level_cliffs_delta"]
    tc = rec["task_level_counts"]
    tr = rec["trial_level_counts"]
    p2 = sf["p_two_sided"]
    sig = "***" if p2 < 0.001 else ("**" if p2 < 0.01 else ("*" if p2 < 0.05 else ""))
    return (
        f"| {label} | `{rec['mean_rate_a']*100:.1f}%` vs `{rec['mean_rate_b']*100:.1f}%` "
        f"| **`{rec['mean_diff']*100:+.1f}pp`** "
        f"| `{tc['win']}/{tc['tie']}/{tc['loss']}` (/{tc['total']}) "
        f"| `{tr['a_only']}:{tr['b_only']}` (/{tr['total']}) "
        f"| **`{p2:.4f}`{sig}** (`1s={sf['p_one_sided_gt']:.4f}`) "
        f"| `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]` ({ci['method']}) "
        f"| `{cd['delta']:+.3f}` ({cd['magnitude']}) |"
    )


def build_markdown_report(payload: Dict[str, Any]) -> str:
    lines = [
        "# Phase 9 全口径题级簇统计重算报告（`phase9_stats_recheck`）",
        "",
        f"> **生成时间**：{payload['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{payload['schema_sha256']}`（校验通过，零改动）  ",
        "> **方法**：按“题目”为独立簇聚合跨种子/跨流结果 → 精确枚举全部 $2^M$ 符号翻转置换检验 + 簇级 BCa 95% 自助法区间（`B = 10,000, seed = 42`）+ 题级 Cliff's $\\delta$。",
        "",
        "---",
        "",
        "## 一、Exp 9B：跨 4 仓库 35 题原生历史真题（`M = 15` 留出题 × `3` 种子 = 45 题次）",
        "",
        "| 比较配对 | 均值 A vs B | 均差 | 题级 胜/平/负 | 题次 A独:B独 | 精确符号翻转 $p$ (双尾/单侧) | 簇级 BCa 95% CI (pp) | 题级 Cliff's $\\delta$ |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    b9 = payload["exp9b_native35"]
    for k, rec in b9["system_deployed"].items():
        lines.append(_fmt_row(f"**[端到端主部署]** `{k}`", rec))
    for k, rec in b9["vs_static_baselines"].items():
        lines.append(_fmt_row(f"[端到端 vs 静态] `{k}`", rec))
    for k, rec in b9["same_router_learned_highrel_v2"].items():
        lines.append(_fmt_row(f"**[同路由 LearnedHigh]** `{k}`", rec))
    for k, rec in b9["same_router_static_best_accuracy"].items():
        lines.append(_fmt_row(f"[同路由 StaticBest] `{k}`", rec))
    for g, rec in b9["within_group_router_gain_highrel_vs_heurv1"].items():
        lines.append(_fmt_row(f"**[同档案路由增益]** `{g}: Learned vs HeurV1`", rec))

    lines += [
        "",
        "---",
        "",
        "## 二、Exp 8B：官方 SWE-bench Lite SymPy 历史集（`M = 10` 留出题 × `3` 种子 = 30 题次）",
        "",
        "| 比较配对 | 均值 A vs B | 均差 | 题级 胜/平/负 | 题次 A独:B独 | 精确符号翻转 $p$ (双尾/单侧) | 簇级 BCa 95% CI (pp) | 题级 Cliff's $\\delta$ |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    b8 = payload["exp8b_sympy_hist10"]
    for k, rec in b8["static_best_accuracy"].items():
        lines.append(_fmt_row(f"**[StaticBest]** `{k}`", rec))
    for k, rec in b8["learned_highrel"].items():
        lines.append(_fmt_row(f"[LearnedHigh] `{k}`", rec))
    for k, rec in b8["vs_static_baselines_static_best"].items():
        lines.append(_fmt_row(f"[vs 静态] `{k}`", rec))

    lines += [
        "",
        "---",
        "",
        "## 三、Exp 9A（`repro_tester` 消融）与 Exp 9C v2（零先验全仓检索，`M = 15`）",
        "",
        "| 比较配对 | 均值 A vs B | 均差 | 题级 胜/平/负 | 题次 A独:B独 | 精确符号翻转 $p$ (双尾/单侧) | 簇级 BCa 95% CI (pp) | 题级 Cliff's $\\delta$ |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    a9 = payload["exp9a_repro_tester"]
    lines.append(_fmt_row("**[Exp 9A 跨 4 流簇聚合]** `repro ON vs OFF`", a9["pooled_clustered_across_4_workflows"]))
    for wf, rec in a9["per_workflow"].items():
        lines.append(_fmt_row(f"[Exp 9A 单流] `{wf}`", rec))
    c9 = payload["exp9c_reposearch_v2"]
    lines.append(_fmt_row("**[Exp 9C 跨 4 组簇聚合]** `v2(AST) vs v1`", c9["v2_vs_v1_clustered_across_4_groups"]))
    for k, rec in c9["v2_pairwise"].items():
        lines.append(_fmt_row(f"[Exp 9C v2] `{k}`", rec))

    return "\n".join(lines) + "\n"


def main() -> None:
    sha = assert_schema_contract_integrity()
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": sha,
        "methodology": {
            "cluster_unit": "task_id",
            "permutation_test": "exact_sign_flip_over_nonzero_tasks",
            "ci_method": "cluster_bootstrap_bca_B10000_seed42",
            "effect_size": "task_level_cliffs_delta",
        },
        "exp9b_native35": recheck_exp9b(),
        "exp8b_sympy_hist10": recheck_exp8b(),
        "exp9a_repro_tester": recheck_exp9a(),
        "exp9c_reposearch_v2": recheck_exp9c(),
    }

    md_text = build_markdown_report(payload)
    for out_dir in (PHASE9_DOCS_DIR, PHASE9_OUT_DIR):
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "phase9_stats_recheck.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (out_dir / "phase9_stats_recheck.md").write_text(md_text, encoding="utf-8")

    print(f"[OK] schema.py SHA-256 verified: {sha}")
    print(f"[OK] saved {PHASE9_DOCS_DIR / 'phase9_stats_recheck.json'}")
    print(f"[OK] saved {PHASE9_DOCS_DIR / 'phase9_stats_recheck.md'}")


if __name__ == "__main__":
    main()
