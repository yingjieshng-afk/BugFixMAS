#!/usr/bin/env python3
"""Exp 15：100% 零先验全栈端到端 3 独立重复终极验证（M = 35 × 3 = 315 题次）。

协议（与 Exp 14/16 完全同口径，直接支撑论文 Table 2 零先验主表）：
- 严格 `localization_mode="repo_search"`（零目标文件提示、零锚点提示、强制隐藏测试拒绝名单）；
- 在 `NATIVE_HIST_HOLDOUT_35_IDS` (M = 35) 上对三组架构执行 **3 轮完全独立重复（每组 105 题次，总计 315 题次）**：
  1. `Z0_GroupA_KeywordGrep`        : 单智能体关键词 grep 基线（`wf_single_agent`）
  2. `Z1_GroupH_ZeroPrior_Legacy2R` : 进化 3 节点 ReAct + Legacy Repro（`wf_minimal_2stage__g0021`, 2R）
  3. `Z2_GroupH_ZeroPrior_GuardV2_3R`: 进化 3 节点 ReAct + **Guard v2** + 3R（`wf_minimal_2stage__g0021__r2`, 3R）
- 同步报告 Top-1 定位率（Mean ± Std）、端到端盲修率（Mean ± Std）、`compile_fail`、`empty_patch`、精确单题/单修复成本及题级簇 `p` + BCa 95% CI。

物理隔离铁律：仅读写 `outputs/exp15_3rep_zero_prior_proof/` 与 `docs/results/exp15_3rep_zero_prior_proof/`。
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
from scripts.run_exp10_failure_gated_escalation import compute_exact_ledger_usd
from scripts.run_exp13_progressive_cascade import clone_with_retries
from scripts.run_phase5_experiments import HETERO_MODEL_MAP, build_single_agent_workflow
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "exp15_3rep_zero_prior_proof"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp15_3rep_zero_prior_proof"
PARTIAL_FILE = OUT_DIR / "exp15_3rep_zero_prior_partial.json"

ARM_ORDER = (
    "Z0_GroupA_KeywordGrep",
    "Z1_GroupH_ZeroPrior_Legacy2R",
    "Z2_GroupH_ZeroPrior_GuardV2_3R",
)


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


def render_exp15_svg(out_path: Path, by_arm: Mapping[str, Any]) -> None:
    w, h = 760, 380
    colors = {
        "Z0_GroupA_KeywordGrep": "#94a3b8",
        "Z1_GroupH_ZeroPrior_Legacy2R": "#0284c7",
        "Z2_GroupH_ZeroPrior_GuardV2_3R": "#0f766e",
    }
    short = {
        "Z0_GroupA_KeywordGrep": "Z0: Group A",
        "Z1_GroupH_ZeroPrior_Legacy2R": "Z1: H Legacy2R",
        "Z2_GroupH_ZeroPrior_GuardV2_3R": "Z2: H GuardV2+3R",
    }
    present = [a for a in ARM_ORDER if a in by_arm]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 15: 3-Repeat Zero-Prior Full-Repo End-to-End Proof (M=35 x 3 = 315 trials)</text>',
    ]
    panels = [
        ("Top-1 Zero-Prior Localization % (Mean ± Std)", "top1_rate_mean", "top1_rate_std", 55, 305, 1.05),
        ("End-to-End Blind Resolved % (Mean ± Std)", "resolved_rate_mean", "resolved_rate_std", 410, 305, 0.65),
    ]
    for title, key, skey, x0, pw, vmax in panels:
        y_base, max_bh = 305, 215
        parts.append(f'<text x="{x0+pw/2}" y="54" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        bw = 62
        gap = (pw - len(present) * bw) / max(1, len(present) + 1)
        for idx, a in enumerate(present):
            val = by_arm[a][key]
            sd = by_arm[a][skey]
            bx = x0 + gap + idx * (bw + gap)
            bh = min(max_bh, (val / vmax) * max_bh)
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[a]}"/>')
            if sd > 0:
                eh = (sd / vmax) * max_bh
                cx = bx + bw / 2
                parts.append(f'<line x1="{cx:.1f}" y1="{max(64, by-eh):.1f}" x2="{cx:.1f}" y2="{min(y_base, by+eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{max(62, by-8):.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#0f172a">{val*100:.1f}%</text>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+17}" text-anchor="middle" font-family="sans-serif" font-size="9.5" font-weight="bold" fill="#334155">{short[a]}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 15：100% 零先验全栈端到端 3 独立重复终极验证报告（$M = 35 \\times 3 = 315$ 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **零先验协议**：`localization_mode=\"repo_search\"`（零目标文件提示、零锚点提示、隐藏测试拒绝名单），3 独立重复 × `M = 35`。",
        "",
        "---",
        "",
        "## 一、三组零先验 3 独立重复主表（Mean ± Std，每组 `N = 105`）",
        "",
        "| 实验组 | **Top-1 定位率 (Mean ± Std)** | **端到端盲修率 (Mean ± Std)** | 逐轮盲修明细 | `compile_fail` | `empty_patch` | 精确单题均价 | 单修复成本 (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in summary["by_arm"]:
            continue
        r = summary["by_arm"][arm]
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_resolved_rates"])
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | **`{r['top1_rate_mean']*100:.1f}% ± {r['top1_rate_std']*100:.1f}%`** "
            f"| **`{r['resolved_rate_mean']*100:.1f}% ± {r['resolved_rate_std']*100:.1f}%`** (`{r['total_resolved']}/105`) "
            f"| `{per_rep}` | `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、题级簇配对显著性检验（$M = 35$ 独立簇）",
        "",
        "| 对照配对 | 指标 | 均差 | 题级 胜/平/负 | 簇级置换 $p$ (双尾) | 单侧 $p$ | BCa 95% CI |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, rec in summary["paired_cluster_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| `{k}` | `{rec['metric']}` | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` "
            f"| **`{sf['p_two_sided']:.4f}`** | `{sf['p_one_sided_gt']:.4f}` "
            f"| **`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 15: 100% 零先验全栈端到端 3 独立重复验证 (315 trials)")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf_a = build_single_agent_workflow()
    wf_h2 = load_frozen_evolved_tester_workflow()
    wf_h3 = clone_with_retries(wf_h2, max_outer_retries=2)
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_cfgs = {
        "Z0_GroupA_KeywordGrep": (
            wf_a,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="repo_search",
                non_destructive_repro_guard=False,
            ),
        ),
        "Z1_GroupH_ZeroPrior_Legacy2R": (
            wf_h2,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="repo_search",
                non_destructive_repro_guard=False,
            ),
        ),
        "Z2_GroupH_ZeroPrior_GuardV2_3R": (
            wf_h3,
            MultiAgentDAGEvaluator(
                f2p_evaluator=f2p,
                llm_client=client,
                model_map=HETERO_MODEL_MAP,
                strict_single_writer=True,
                enable_repro_test=True,
                localization_mode="repo_search",
                non_destructive_repro_guard=True,
                repro_guard_v2=True,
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
        f"[EXP 15 ZERO-PRIOR 3REP INIT] schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, "
        f"repeats={args.repeats}, arms={args.arms}",
        flush=True,
    )

    total = args.repeats * len(args.arms) * len(holdout_ids)
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for arm in args.arms:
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
                ltel = dict(ev.localization_telemetry.get(tel_key) or {})
                rtel = dict(ev.repair_telemetry.get(tel_key) or {})
                ledger = dict(rtel.get("token_by_model") or {})
                exact_usd = compute_exact_ledger_usd(ledger)
                ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
                rec = {
                    "repeat": rep_idx,
                    "arm": arm,
                    "task_id": tid,
                    "repo": f2p.tasks[tid].repo_name,
                    "top1_hit": bool(ltel.get("top1_hit", False)),
                    "top2_hit": bool(ltel.get("top2_hit", False)),
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                    "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                    "exact_usd": round(exact_usd, 8),
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or exact_usd == 0.0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done}/{total}] r{rep_idx} {arm:30s} {idx:2d}/35 {tid:26s} "
                    f"top1={int(rec['top1_hit'])} res={int(rec['resolved'])} empty={int(rec['empty_patch'])} "
                    f"cf={int(rec['compile_failed'])} usd=${exact_usd:.5f}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    t_res_map: Dict[str, Dict[str, float]] = {}
    t_top1_map: Dict[str, Dict[str, float]] = {}
    for arm in args.arms:
        rep_res_rates: List[float] = []
        rep_t1_rates: List[float] = []
        all_rows: List[Dict[str, Any]] = []
        by_tid_res: Dict[str, List[float]] = defaultdict(list)
        by_tid_t1: Dict[str, List[float]] = defaultdict(list)
        for r_i in range(1, args.repeats + 1):
            rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
            rep_res_rates.append(round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4))
            rep_t1_rates.append(round(sum(1 for x in rrows if x["top1_hit"]) / len(rrows), 4))
            all_rows.extend(rrows)
            for x in rrows:
                by_tid_res[x["task_id"]].append(float(x["resolved"]))
                by_tid_t1[x["task_id"]].append(float(x["top1_hit"]))
        m_res, s_res = _mean_std(rep_res_rates)
        m_t1, s_t1 = _mean_std(rep_t1_rates)
        tot_res = sum(1 for x in all_rows if x["resolved"])
        tot_usd = sum(x["exact_usd"] for x in all_rows)
        by_arm[arm] = {
            "total_trials": len(all_rows),
            "total_resolved": tot_res,
            "top1_rate_mean": round(m_t1, 4),
            "top1_rate_std": round(s_t1, 4),
            "resolved_rate_mean": round(m_res, 4),
            "resolved_rate_std": round(s_res, 4),
            "per_repeat_resolved_rates": rep_res_rates,
            "per_repeat_top1_rates": rep_t1_rates,
            "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
            "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
            "avg_exact_usd": round(tot_usd / len(all_rows), 6),
            "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
        }
        t_res_map[arm] = {tid: sum(by_tid_res[tid]) / len(by_tid_res[tid]) for tid in holdout_ids}
        t_top1_map[arm] = {tid: sum(by_tid_t1[tid]) / len(by_tid_t1[tid]) for tid in holdout_ids}

    paired_cluster_tests: Dict[str, Any] = {}
    for a, b in (
        ("Z2_GroupH_ZeroPrior_GuardV2_3R", "Z0_GroupA_KeywordGrep"),
        ("Z2_GroupH_ZeroPrior_GuardV2_3R", "Z1_GroupH_ZeroPrior_Legacy2R"),
        ("Z1_GroupH_ZeroPrior_Legacy2R", "Z0_GroupA_KeywordGrep"),
    ):
        if a not in by_arm or b not in by_arm:
            continue
        for metric, mdata in (("resolved", t_res_map), ("top1_hit", t_top1_map)):
            diffs = [mdata[a][tid] - mdata[b][tid] for tid in holdout_ids]
            paired_cluster_tests[f"{a}_vs_{b}__{metric}"] = {
                "metric": metric,
                "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
                "wins": sum(1 for d in diffs if d > 1e-9),
                "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
                "losses": sum(1 for d in diffs if d < -1e-9),
                "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
                "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
            }

    summary = {
        "experiment": "exp15_3rep_zero_prior_fullstack_proof",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "arms": list(args.arms),
        "by_arm": by_arm,
        "paired_cluster_tests": paired_cluster_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp15_3rep_zero_prior_summary.json", summary)
        (d / "exp15_3rep_zero_prior_report.md").write_text(md, encoding="utf-8")
        render_exp15_svg(d / "exp15_3rep_zero_prior_comparison.svg", by_arm)

    print("\n" + md, flush=True)
    print(f"[EXP 15 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
