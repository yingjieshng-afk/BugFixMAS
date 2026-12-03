#!/usr/bin/env python3
"""Exp 16：2×2 因子严格解耦消融（3 独立重复 × M = 35，必跑双组 210 题次 + 可选 Guard v1 组 105 题次）。

设计依据（云端 Gemini 4 Neon Round 2 评审指令，堵死 Exp 14 变量耦合质疑）：
- Exp 14 已产出 `M0_Legacy_Cheap_2R` (44.8%), `M1_GuardV2_Cheap_3R` (46.7%), `M3_Legacy_AllMax_2R` (33.3%, cf=10)。
- 本实验在完全相同的 `NATIVE_HIST_HOLDOUT_35_IDS` (M = 35) × 3 独立重复口径下补齐：
  1. `M3_GuardV2_AllMax_3R` (`qwen-max × 3` + Guard v2, 105 题次)：
     * 与 `M1_GuardV2_Cheap_3R` 形成 **严格同条件（均 3R + Guard v2）公平对决**；
     * 与 `M3_Legacy_AllMax_2R` 对比验证 **Guard v2 对旗舰模型自身的模型无关泛化收益（cf 压降 + 精度挽回）**。
  2. `M0_Legacy_Cheap_3R` (`flash × 3` + Legacy, 105 题次)：
     * 与 `M1_GuardV2_Cheap_3R` 形成 **严格固定 `flash × 3` 的纯 Guard v2 因果消融**；
     * 与 `M0_Legacy_Cheap_2R` 对比检验 **无守卫强加第 3 轮是否退化**。
  3. 可选 `--include-v1` 追加 `M1_GuardV1_Cheap_3R` (`flash × 3` + Guard v1, 105 题次) 定量拆分 `v1 -> v2`。

物理隔离铁律：仅写入 `outputs/exp16_factorial_decoupling/` 与 `docs/results/exp16_factorial_decoupling/`，仅只读引用 Exp 14 断点。
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp10_failure_gated_escalation import (
    build_all_max_repair_clone,
    compute_exact_ledger_usd,
)
from scripts.run_exp13_progressive_cascade import clone_with_retries
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "exp16_factorial_decoupling"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp16_factorial_decoupling"
PARTIAL_FILE = OUT_DIR / "exp16_factorial_partial.json"
EXP14_PARTIAL = PROJECT_ROOT / "outputs" / "exp14_3rep_cascade_proof" / "exp14_3rep_cascade_partial.json"

CORE_ARMS = ("M0_Legacy_Cheap_3R", "M3_GuardV2_AllMax_3R")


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


def _mean_std(vals: Sequence[float]) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    if len(vals) < 2:
        return m, 0.0
    v = sum((x - m) ** 2 for x in vals) / (len(vals) - 1)
    return m, math.sqrt(v)


def render_exp16_svg(out_path: Path, all_arms: Mapping[str, Any]) -> None:
    w, h = 780, 390
    order = [
        "M0_Legacy_Cheap_2R",
        "M0_Legacy_Cheap_3R",
        "M1_GuardV2_Cheap_3R",
        "M3_Legacy_AllMax_2R",
        "M3_GuardV2_AllMax_3R",
    ]
    if "M1_GuardV1_Cheap_3R" in all_arms:
        order.insert(2, "M1_GuardV1_Cheap_3R")
    colors = {
        "M0_Legacy_Cheap_2R": "#94a3b8",
        "M0_Legacy_Cheap_3R": "#64748b",
        "M1_GuardV1_Cheap_3R": "#0ea5e9",
        "M1_GuardV2_Cheap_3R": "#0f766e",
        "M3_Legacy_AllMax_2R": "#ef4444",
        "M3_GuardV2_AllMax_3R": "#b91c1c",
    }
    short = {
        "M0_Legacy_Cheap_2R": "Cheap 2R Leg",
        "M0_Legacy_Cheap_3R": "Cheap 3R Leg",
        "M1_GuardV1_Cheap_3R": "Cheap 3R GV1",
        "M1_GuardV2_Cheap_3R": "Cheap 3R GV2",
        "M3_Legacy_AllMax_2R": "Max 2R Leg",
        "M3_GuardV2_AllMax_3R": "Max 3R GV2",
    }
    present = [a for a in order if a in all_arms]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 16: Strict 2x2 Factorial Decoupling (Model x Guard v2 x Retries, M=35 x 3)</text>',
    ]
    x0, y_base, pw, max_bh = 50, 305, 680, 220
    parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
    bw = 78 if len(present) <= 5 else 68
    gap = (pw - len(present) * bw) / max(1, len(present) + 1)
    vmax = 0.65
    for idx, a in enumerate(present):
        rec = all_arms[a]
        val = rec["resolved_rate_mean"]
        sd = rec["resolved_rate_std"]
        bx = x0 + gap + idx * (bw + gap)
        bh = min(max_bh, (val / vmax) * max_bh)
        by = y_base - bh
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[a]}"/>')
        if sd > 0:
            eh = (sd / vmax) * max_bh
            cx = bx + bw / 2
            parts.append(f'<line x1="{cx:.1f}" y1="{max(55, by-eh):.1f}" x2="{cx:.1f}" y2="{min(y_base, by+eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
            parts.append(f'<line x1="{cx-5:.1f}" y1="{max(55, by-eh):.1f}" x2="{cx+5:.1f}" y2="{max(55, by-eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
            parts.append(f'<line x1="{cx-5:.1f}" y1="{min(y_base, by+eh):.1f}" x2="{cx+5:.1f}" y2="{min(y_base, by+eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{max(52, by-10):.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#0f172a">{val*100:.1f}%</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+17}" text-anchor="middle" font-family="sans-serif" font-size="9.5" font-weight="bold" fill="#1e293b">{short[a]}</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+31}" text-anchor="middle" font-family="sans-serif" font-size="9" fill="#475569">cf={rec["compile_fail_count"]} | ${rec["avg_exact_usd"]:.4f}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 16：2×2 因子严格解耦消融报告（同条件 `3R + Guard v2` 公平对决 & 纯 Guard v2 因果增量，$M = 35 \\times 3$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **合并口径**：本实验新增组与 Exp 14 归档组（只读合并）共享完全相同的 `NATIVE_HIST_HOLDOUT_35_IDS` ($M=35$) × `3` 独立重复协议与分模型精确账本计费。",
        "",
        "---",
        "",
        "## 一、完整 2×2 因子解耦主表（Mean ± Std，每组 `N = 105` 题次）",
        "",
        "| 策略组 | 模型 × 轮数 × 守卫 | 3 轮总通过 | **修复率 (Mean ± Std)** | 逐轮明细 | `compile_fail` | `empty_patch` | 精确单题均价 | 单修复成本 (`$/fix`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    desc = {
        "M0_Legacy_Cheap_2R": "`flash × 2R` + Legacy *(Exp 14)*",
        "M0_Legacy_Cheap_3R": "`flash × 3R` + Legacy *(Exp 16)*",
        "M1_GuardV1_Cheap_3R": "`flash × 3R` + Guard v1 *(Exp 16)*",
        "M1_GuardV2_Cheap_3R": "`flash × 3R` + Guard v2 *(Exp 14)*",
        "M3_Legacy_AllMax_2R": "`qwen-max × 2R` + Legacy *(Exp 14)*",
        "M3_GuardV2_AllMax_3R": "`qwen-max × 3R` + Guard v2 *(Exp 16)*",
    }
    for arm in (
        "M0_Legacy_Cheap_2R",
        "M0_Legacy_Cheap_3R",
        "M1_GuardV1_Cheap_3R",
        "M1_GuardV2_Cheap_3R",
        "M3_Legacy_AllMax_2R",
        "M3_GuardV2_AllMax_3R",
    ):
        if arm not in summary["all_arms"]:
            continue
        r = summary["all_arms"][arm]
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_rates"])
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | {desc[arm]} | `{r['total_resolved']}/{r['total_trials']}` "
            f"| **`{r['resolved_rate_mean']*100:.1f}% ± {r['resolved_rate_std']*100:.1f}%`** "
            f"| `{per_rep}` | `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、核心精确解耦边配对簇级检验（按 `task_id` 聚类，$M = 35$ 独立簇）",
        "",
        "| 精确解耦对比边 | 解耦含义 | 均差 (Δ SR) | 题级 胜/平/负 | 簇级置换 $p$ (双尾) | 单侧 $p$ | BCa 95% CI | USD 均差 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    edge_meanings = {
        "M1_GuardV2_Cheap_3R_vs_M3_GuardV2_AllMax_3R": "固定 3R+Guard v2：纯模型与性价比对决",
        "M3_GuardV2_AllMax_3R_vs_M3_Legacy_AllMax_2R": "固定 AllMax：Guard v2+3R 对旗舰模型自身泛化增益",
        "M1_GuardV2_Cheap_3R_vs_M0_Legacy_Cheap_3R": "固定 flash×3R：纯 Guard v2 因果净增量",
        "M0_Legacy_Cheap_3R_vs_M0_Legacy_Cheap_2R": "固定 Legacy flash：无守卫强加第 3 轮效应",
        "M1_GuardV2_Cheap_3R_vs_M1_GuardV1_Cheap_3R": "固定 flash×3R：Guard v2 vs v1 (Tier-1 解锁增量)",
    }
    for k, rec in summary["paired_cluster_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| `{k}` | {edge_meanings.get(k, '—')} | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` "
            f"| **`{sf['p_two_sided']:.4f}`** | `{sf['p_one_sided_gt']:.4f}` "
            f"| **`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`** "
            f"| `${rec['usd_diff']:+.5f}` |"
        )
    lines.append("")
    return "\n".join(lines)


def _summarize_arm_records(
    records_by_key: Mapping[str, Mapping[str, Any]],
    arm: str,
    holdout_ids: Sequence[str],
    repeats: int,
) -> tuple[Dict[str, Any], Dict[str, float], Dict[str, float]]:
    per_rep_rates: List[float] = []
    all_rows: List[Mapping[str, Any]] = []
    by_tid_sr: Dict[str, List[float]] = defaultdict(list)
    by_tid_usd: Dict[str, List[float]] = defaultdict(list)
    by_rp: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for r_i in range(1, repeats + 1):
        rrows = [records_by_key[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
        per_rep_rates.append(round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4))
        all_rows.extend(rrows)
        for x in rrows:
            by_tid_sr[x["task_id"]].append(float(x["resolved"]))
            by_tid_usd[x["task_id"]].append(float(x["exact_usd"]))
            by_rp[x["repo"]].append(x)
    m_sr, s_sr = _mean_std(per_rep_rates)
    tot_res = sum(1 for x in all_rows if x["resolved"])
    tot_usd = sum(x["exact_usd"] for x in all_rows)
    stat = {
        "total_trials": len(all_rows),
        "total_resolved": tot_res,
        "resolved_rate_mean": round(m_sr, 4),
        "resolved_rate_std": round(s_sr, 4),
        "per_repeat_rates": per_rep_rates,
        "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
        "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
        "avg_exact_usd": round(tot_usd / len(all_rows), 6),
        "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
        "by_repo": {
            rp: {
                "resolved": sum(1 for x in rs if x["resolved"]),
                "total": len(rs),
                "rate": round(sum(1 for x in rs if x["resolved"]) / len(rs), 4),
            }
            for rp, rs in sorted(by_rp.items())
        },
    }
    t_sr = {tid: sum(by_tid_sr[tid]) / len(by_tid_sr[tid]) for tid in holdout_ids}
    t_usd = {tid: sum(by_tid_usd[tid]) / len(by_tid_usd[tid]) for tid in holdout_ids}
    return stat, t_sr, t_usd


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 16: 2x2 因子严格解耦消融 (M=35 x 3 repeats)")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(CORE_ARMS))
    parser.add_argument("--include-v1", action="store_true")
    args = parser.parse_args()

    run_arms = list(args.arms)
    if args.include_v1 and "M1_GuardV1_Cheap_3R" not in run_arms:
        run_arms.append("M1_GuardV1_Cheap_3R")

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf_2r = load_frozen_evolved_tester_workflow()
    wf_3r = clone_with_retries(wf_2r, max_outer_retries=2)
    wf_allmax_3r = clone_with_retries(build_all_max_repair_clone(wf_2r), max_outer_retries=2)
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_cfgs = {
        "M0_Legacy_Cheap_3R": (
            wf_3r,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="oracle_window",
                non_destructive_repro_guard=False,
            ),
        ),
        "M3_GuardV2_AllMax_3R": (
            wf_allmax_3r,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="oracle_window",
                non_destructive_repro_guard=True,
                repro_guard_v2=True,
                repro_guard_min_remaining_tokens=900,
            ),
        ),
        "M1_GuardV1_Cheap_3R": (
            wf_3r,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="oracle_window",
                non_destructive_repro_guard=True,
                repro_guard_v2=False,
                repro_guard_min_remaining_tokens=900,
            ),
        ),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(
        f"[EXP 16 FACTORIAL INIT] schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, "
        f"repeats={args.repeats}, arms={run_arms}",
        flush=True,
    )

    total = args.repeats * len(run_arms) * len(holdout_ids)
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for arm in run_arms:
            wf, ev = arm_cfgs[arm]
            for idx, tid in enumerate(holdout_ids, 1):
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                res_one = None
                for net_try in range(3):
                    res_list = ev.evaluate(wf, [tid])
                    res_one = res_list[0]
                    has_err = (not res_one.resolved) and any(
                        e.category == "error" for e in (res_one.failure_evidence or [])
                    )
                    if not has_err:
                        break
                    if net_try < 2:
                        time.sleep(6.0 * (net_try + 1))
                assert res_one is not None
                tel_key = f"{wf.workflow_id}::{tid}"
                rtel = dict(ev.repair_telemetry.get(tel_key) or {})
                ledger = dict(rtel.get("token_by_model") or {})
                exact_usd = compute_exact_ledger_usd(ledger)
                ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
                rec = {
                    "repeat": rep_idx,
                    "arm": arm,
                    "task_id": tid,
                    "repo": f2p.tasks[tid].repo_name,
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                    "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                    "best_patch_tier": int(rtel.get("best_patch_tier", -1)),
                    "attempts_used": int(rtel.get("attempts_used") or 1),
                    "exact_usd": round(exact_usd, 8),
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or exact_usd == 0.0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done}/{total}] r{rep_idx} {arm:21s} {idx:2d}/35 {tid:26s} "
                    f"res={int(rec['resolved'])} att={rec['attempts_used']} tier={rec['best_patch_tier']} "
                    f"cf={int(rec['compile_failed'])} usd=${exact_usd:.5f}",
                    flush=True,
                )

    merged_records: Dict[str, Any] = dict(records)
    if EXP14_PARTIAL.exists():
        e14 = json.loads(EXP14_PARTIAL.read_text(encoding="utf-8")).get("records", {})
        for k, v in e14.items():
            merged_records.setdefault(k, v)

    all_arms: Dict[str, Any] = {}
    t_sr_map: Dict[str, Dict[str, float]] = {}
    t_usd_map: Dict[str, Dict[str, float]] = {}
    candidate_arms = [
        "M0_Legacy_Cheap_2R",
        "M0_Legacy_Cheap_3R",
        "M1_GuardV1_Cheap_3R",
        "M1_GuardV2_Cheap_3R",
        "M3_Legacy_AllMax_2R",
        "M3_GuardV2_AllMax_3R",
    ]
    for arm in candidate_arms:
        if all(f"rep{r}::{arm}::{tid}" in merged_records for r in range(1, args.repeats + 1) for tid in holdout_ids):
            st, tsr, tusd = _summarize_arm_records(merged_records, arm, holdout_ids, args.repeats)
            all_arms[arm] = st
            t_sr_map[arm] = tsr
            t_usd_map[arm] = tusd

    paired_cluster_tests: Dict[str, Any] = {}
    edges = [
        ("M1_GuardV2_Cheap_3R", "M3_GuardV2_AllMax_3R"),
        ("M3_GuardV2_AllMax_3R", "M3_Legacy_AllMax_2R"),
        ("M1_GuardV2_Cheap_3R", "M0_Legacy_Cheap_3R"),
        ("M0_Legacy_Cheap_3R", "M0_Legacy_Cheap_2R"),
        ("M1_GuardV2_Cheap_3R", "M1_GuardV1_Cheap_3R"),
    ]
    for a, b in edges:
        if a not in all_arms or b not in all_arms:
            continue
        diffs = [t_sr_map[a][tid] - t_sr_map[b][tid] for tid in holdout_ids]
        usd_diff = sum(t_usd_map[a][tid] - t_usd_map[b][tid] for tid in holdout_ids) / len(holdout_ids)
        paired_cluster_tests[f"{a}_vs_{b}"] = {
            "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
            "wins": sum(1 for d in diffs if d > 1e-9),
            "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
            "losses": sum(1 for d in diffs if d < -1e-9),
            "usd_diff": round(usd_diff, 6),
            "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
            "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
        }

    summary = {
        "experiment": "exp16_2x2_factorial_decoupling",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "new_arms_run": run_arms,
        "all_arms": all_arms,
        "paired_cluster_tests": paired_cluster_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp16_factorial_summary.json", summary)
        (d / "exp16_factorial_report.md").write_text(md, encoding="utf-8")
        render_exp16_svg(d / "exp16_factorial_comparison.svg", all_arms)

    print("\n" + md, flush=True)
    print(f"[EXP 16 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
