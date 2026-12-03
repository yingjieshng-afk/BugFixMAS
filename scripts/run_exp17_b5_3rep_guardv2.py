#!/usr/bin/env python3
"""Exp 17：重型深流 `Group_B5_Deep5Stage` × Guard v2 三独立重复泛化验证（M = 35 × 3 = 210 题次）。

动机（云端 Gemini 4 Neon Round 3 拍板收官加分实验，零新代码风险）：
- 补齐 Guard v2 在不同脆弱度架构上的「三级泛化阶梯（Table 3）」：
  紧凑廉价流 `Group_H` (+2.86pp, 防 3R 退化) → 易崩旗舰 `qwen-max` (+5.71pp, cf 10->5) → 重型深流 `B5`（3 重复验证 cf 压降与 reviewer 误拒拦截）。
- 在 `NATIVE_HIST_HOLDOUT_35_IDS` (M = 35) 上对 `wf_deep_5stage` 执行 3 独立重复配对对照：
  1. `B5_Legacy_Repro`  : `enable_repro_test=True, non_destructive_repro_guard=False`（105 题次）
  2. `B5_GuardV2_Repro` : `enable_repro_test=True, non_destructive_repro_guard=True, repro_guard_v2=True`（105 题次）

物理隔离铁律：仅读写 `outputs/exp17_b5_3rep_guardv2/` 与 `docs/results/exp17_b5_3rep_guardv2/`。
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
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evolution.engine import load_seed_workflows

OUT_DIR = PROJECT_ROOT / "outputs" / "exp17_b5_3rep_guardv2"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp17_b5_3rep_guardv2"
PARTIAL_FILE = OUT_DIR / "exp17_b5_3rep_partial.json"

ARM_ORDER = ("B5_Legacy_Repro", "B5_GuardV2_Repro")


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


def render_exp17_svg(out_path: Path, by_arm: Mapping[str, Any], repeats: int = 3, m_tasks: int = 35) -> None:
    w, h = 680, 360
    colors = {"B5_Legacy_Repro": "#dc2626", "B5_GuardV2_Repro": "#0f766e"}
    tot_trials = m_tasks * repeats * max(1, len(by_arm))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 17: Guard v2 on Deep 5-Stage Pipeline (B5, M={m_tasks} x {repeats} = {tot_trials} trials)</text>',
    ]
    panels = [
        ("Resolved Rate % (Mean ± Std)", "resolved_rate_mean", "resolved_rate_std", 60, 250, True),
        ("Total Compile Failures (lower better)", "compile_fail_count", None, 370, 250, False),
    ]
    present = [a for a in ARM_ORDER if a in by_arm]
    for title, key, skey, x0, pw, is_pct in panels:
        y_base, max_bh = 290, 200
        parts.append(f'<text x="{x0+pw/2}" y="54" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        vals = [by_arm[a][key] for a in present]
        vmax = 0.60 if is_pct else max(max(vals) * 1.3, 5.0)
        bw = 66
        gap = (pw - len(present) * bw) / max(1, len(present) + 1)
        for idx, a in enumerate(present):
            val = by_arm[a][key]
            bx = x0 + gap + idx * (bw + gap)
            bh = min(max_bh, (val / vmax) * max_bh) if vmax > 0 else 0
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[a]}"/>')
            lbl = f"{val*100:.1f}%" if is_pct else f"{int(val)}"
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{max(64, by-8):.1f}" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="bold" fill="#0f172a">{lbl}</text>')
            short_lbl = "B5 Legacy" if "Legacy" in a else "B5 Guard v2"
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#334155">{short_lbl}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    rep_n = int(summary["repeats"])
    m_n = int(summary["m_tasks"])
    per_arm_n = rep_n * m_n
    tot_n = per_arm_n * max(1, len(summary.get("by_arm") or {}))
    lines = [
        f"# Exp 17：重型深流 `Group_B5_Deep5Stage` × Guard v2 {rep_n} 独立重复泛化验证报告（$M = {m_n} \\times {rep_n} = {tot_n}$ 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **工作流**：`wf_deep_5stage`（5 阶段深度流含 `planner + reviewer + tester`, `max_outer_retries = 2`），{rep_n} 独立重复 × `M = {m_n}`。",
        "",
        "---",
        "",
        f"## 一、主表对比（Mean ± Std，每组 `N = {per_arm_n}` 题次）",
        "",
        f"| 实验组 | {rep_n} 轮总通过 | **修复率 (Mean ± Std)** | 逐轮明细 | **`compile_fail` (↓)** | `empty_patch` | 守卫回退数 | 预算早停数 | 精确单题均价 | 单修复成本 (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in summary["by_arm"]:
            continue
        r = summary["by_arm"][arm]
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_rates"])
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | `{r['total_resolved']}/{r['total_trials']}` "
            f"| **`{r['resolved_rate_mean']*100:.1f}% ± {r['resolved_rate_std']*100:.1f}%`** "
            f"| `{per_rep}` | **`{r['compile_fail_count']}`** | `{r['empty_patch_count']}` "
            f"| `{r['rollback_count']}` | `{r['budget_early_stop_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    if summary.get("paired_test"):
        rec = summary["paired_test"]
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines += [
            "",
            "## 二、题级簇配对显著性检验（`B5_GuardV2_Repro vs B5_Legacy_Repro`, $M = 35$ 独立簇）",
            "",
            f"- 修复率均差：**`{rec['delta_pp']:+.2f} pp`**（题级 胜/平/负 = **`{rec['wins']}/{rec['ties']}/{rec['losses']}`**）",
            f"- 簇级符号翻转置换：双尾 **`p = {sf['p_two_sided']:.4f}`**，单侧 **`p = {sf['p_one_sided_gt']:.4f}`**",
            f"- 簇级 BCa 95% CI：**`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`**",
            f"- 单题精确成本差：**`${rec['usd_diff']:+.5f}`**（得益于 Tier-4 短路与预算早停）",
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 17: B5 深流 × Guard v2 三独立重复泛化验证 (210 trials)")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_b5 = yaml_seeds["wf_deep_5stage"]
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_evs = {
        "B5_Legacy_Repro": MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="oracle_window",
            non_destructive_repro_guard=False,
        ),
        "B5_GuardV2_Repro": MultiAgentDAGEvaluator(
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
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(f"[EXP 17 B5-3REP INIT] schema_sha={schema_sha[:12]}, wf={wf_b5.workflow_id}, M={len(holdout_ids)}, repeats={args.repeats}", flush=True)

    total = args.repeats * len(args.arms) * len(holdout_ids)
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for arm in args.arms:
            ev = arm_evs[arm]
            for idx, tid in enumerate(holdout_ids, 1):
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                res_one = None
                for net_try in range(3):
                    res_list = ev.evaluate(wf_b5, [tid])
                    res_one = res_list[0]
                    has_err = (not res_one.resolved) and any(
                        e.category == "error" for e in (res_one.failure_evidence or [])
                    )
                    if not has_err:
                        break
                    if net_try < 2:
                        time.sleep(6.0 * (net_try + 1))
                assert res_one is not None
                tel_key = f"{wf_b5.workflow_id}::{tid}"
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
                    "budget_early_stopped": bool(rtel.get("budget_early_stopped", False)),
                    "best_patch_tier": int(rtel.get("best_patch_tier", -1)),
                    "attempts_used": int(rtel.get("attempts_used") or 1),
                    "exact_usd": round(exact_usd, 8),
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or exact_usd == 0.0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done}/{total}] r{rep_idx} {arm:17s} {idx:2d}/35 {tid:26s} "
                    f"res={int(rec['resolved'])} att={rec['attempts_used']} tier={rec['best_patch_tier']} "
                    f"cf={int(rec['compile_failed'])} rb={int(rec['repro_guard_rollback'])} usd=${exact_usd:.5f}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    t_sr: Dict[str, Dict[str, float]] = {}
    t_usd: Dict[str, Dict[str, float]] = {}
    for arm in args.arms:
        per_rep_rates: List[float] = []
        all_rows: List[Dict[str, Any]] = []
        by_tid_sr: Dict[str, List[float]] = defaultdict(list)
        by_tid_usd: Dict[str, List[float]] = defaultdict(list)
        for r_i in range(1, args.repeats + 1):
            rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
            per_rep_rates.append(round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4))
            all_rows.extend(rrows)
            for x in rrows:
                by_tid_sr[x["task_id"]].append(float(x["resolved"]))
                by_tid_usd[x["task_id"]].append(float(x["exact_usd"]))
        m_sr, s_sr = _mean_std(per_rep_rates)
        tot_res = sum(1 for x in all_rows if x["resolved"])
        tot_usd = sum(x["exact_usd"] for x in all_rows)
        by_arm[arm] = {
            "total_trials": len(all_rows),
            "total_resolved": tot_res,
            "resolved_rate_mean": round(m_sr, 4),
            "resolved_rate_std": round(s_sr, 4),
            "per_repeat_rates": per_rep_rates,
            "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
            "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
            "rollback_count": sum(1 for x in all_rows if x["repro_guard_rollback"]),
            "budget_early_stop_count": sum(1 for x in all_rows if x["budget_early_stopped"]),
            "avg_exact_usd": round(tot_usd / len(all_rows), 6),
            "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
        }
        t_sr[arm] = {tid: sum(by_tid_sr[tid]) / len(by_tid_sr[tid]) for tid in holdout_ids}
        t_usd[arm] = {tid: sum(by_tid_usd[tid]) / len(by_tid_usd[tid]) for tid in holdout_ids}

    paired_test = None
    if "B5_GuardV2_Repro" in by_arm and "B5_Legacy_Repro" in by_arm:
        diffs = [t_sr["B5_GuardV2_Repro"][tid] - t_sr["B5_Legacy_Repro"][tid] for tid in holdout_ids]
        usd_diff = sum(t_usd["B5_GuardV2_Repro"][tid] - t_usd["B5_Legacy_Repro"][tid] for tid in holdout_ids) / len(holdout_ids)
        paired_test = {
            "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
            "wins": sum(1 for d in diffs if d > 1e-9),
            "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
            "losses": sum(1 for d in diffs if d < -1e-9),
            "usd_diff": round(usd_diff, 6),
            "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
            "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
        }

    summary = {
        "experiment": "exp17_b5_3rep_guardv2",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf_b5.workflow_id,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "by_arm": by_arm,
        "paired_test": paired_test,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp17_b5_3rep_summary.json", summary)
        (d / "exp17_b5_3rep_report.md").write_text(md, encoding="utf-8")
        render_exp17_svg(d / "exp17_b5_3rep_comparison.svg", by_arm, repeats=args.repeats, m_tasks=len(holdout_ids))

    print("\n" + md, flush=True)
    print(f"[EXP 17 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
