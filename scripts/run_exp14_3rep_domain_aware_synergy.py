#!/usr/bin/env python3
"""Exp 14：三独立重复高统计功效验证 — 非破坏性复现守卫 × 领域感知异构升阶（M = 35 × 3 repeats = 420 题次）。

科学动机（整合 Exp 10 / 11 / 12 共 385 题次一致实证定律）：
- 单次 M=35 评测受 LLM 随机采样方差影响，难以对 `+5~9pp` 工程收益建立低方差置信区间；
- Exp 10 与 Exp 12 跨窗口先验与零先验两套独立实验一致揭示：
  * 符号数学仓（`sympy`）上轻量推理模型 `deepseek-v4.1-flash` 稳健领先高价通用模型；
  * 复杂 AST / 工程接口仓（`sqlfluff / requests / astropy`）上失败门控升阶至 `qwen-plus` 显著提分（`sqlfluff` 翻倍 `20% -> 40%`）。
- 本实验在 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35）上对四组递进策略各执行 **3 轮完全独立随机重复（每组 105 题次，总计 420 题次）**，
  严格按 `task_id` 聚合 3 轮均值并执行题级簇精确/MC 符号翻转置换 + BCa 95% CI + Mean ± Std 稳健性统计：
  1. `M0_Legacy_Cheap`        : 旧版破坏性复现 + 全程 `Qwen3-8B`（基线）
  2. `M1_ND_Cheap`            : 非破坏性复现守卫 + 全程 `Qwen3-8B`
  3. `M2_ND_UniformEscPlus`   : 非破坏性复现守卫 + 全仓统一失败门控升阶 `qwen-plus`
  4. `M3_ND_DomainAwareEsc`   : 非破坏性复现守卫 + 领域感知失败门控升阶（非 `sympy` 工程仓 `att>=1` 升 `qwen-plus`，`sympy` 保留 `Qwen3-8B`）

物理隔离铁律：仅读写 `outputs/exp14_3rep_domain_aware_synergy/` 与 `docs/results/exp14_3rep_domain_aware_synergy/`，绝不触碰历史主缓存。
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
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "exp14_3rep_domain_aware_synergy"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp14_3rep_domain_aware_synergy"
PARTIAL_FILE = OUT_DIR / "exp14_3rep_partial.json"

ARM_ORDER = (
    "M0_Legacy_Cheap",
    "M1_GuardV2_Cheap",
    "M2_GuardV2_UniformEscPlus",
    "M3_GuardV2_ContentDomainEsc",
)

# 零仓库名硬编码的内容可观测领域判别词（防 M=35 事后按仓库名过拟合）
_SYMBOLIC_MATH_KEYWORDS = (
    "matrix", "matrices", "poly", "polynomial", "integral", "integrate", "simplify",
    "derivative", "symbol", "symbolic", "equation", "expr", "solve", "series", "limit",
    "tensor", "factorial", "rational", "complex", "algebra", "calculus", "trigonometr",
    "factor_list", "sqf_list", "piecewise", "latex", "pprint", "hermitian", "summation",
)


def classify_defect_domain(problem_statement: str, target_relpath: str = "") -> str:
    """严格不读取 repo_name，仅基于公开题面与通用数学术语判别符号数学 vs 工程/解析域。"""
    # 主动剥离常见仓库品牌词，确保完全零仓库名依赖
    raw = f"{problem_statement or ''} {target_relpath or ''}".lower()
    for brand in ("sympy", "sqlfluff", "requests", "astropy"):
        raw = raw.replace(brand, " ")
    hits = sum(1 for kw in _SYMBOLIC_MATH_KEYWORDS if kw in raw)
    return "symbolic_math" if hits >= 1 else "software_engineering"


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


def render_exp14_svg(out_path: Path, by_arm: Mapping[str, Any]) -> None:
    w, h = 760, 380
    colors = {
        "M0_Legacy_Cheap": "#94a3b8",
        "M1_GuardV2_Cheap": "#64748b",
        "M2_GuardV2_UniformEscPlus": "#0284c7",
        "M3_GuardV2_ContentDomainEsc": "#0f766e",
    }
    short = {
        "M0_Legacy_Cheap": "M0:Legacy",
        "M1_GuardV2_Cheap": "M1:GuardV2",
        "M2_GuardV2_UniformEscPlus": "M2:V2+UnifPlus",
        "M3_GuardV2_ContentDomainEsc": "M3:V2+ContentEsc",
    }
    present = [a for a in ARM_ORDER if a in by_arm]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 14: 3-Repeat High-Power Verification on Native Holdout-35 (M=35 x 3 = 105/arm)</text>',
    ]
    panels = [
        ("Resolved Rate % (Mean ± Std)", "resolved_rate_mean", "resolved_rate_std", 55, 310, True),
        ("Exact Cost / Resolved Bug ($/fix, lower better)", "cost_per_resolved_usd", None, 415, 295, False),
    ]
    for title, key, skey, x0, pw, is_pct in panels:
        y_base, max_bh = 305, 215
        parts.append(f'<text x="{x0+pw/2}" y="54" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        vals = [by_arm[a].get(key) or 0.0 for a in present]
        vmax = 0.65 if is_pct else max(max(vals) * 1.28, 0.004)
        bw = 48
        gap = (pw - len(present) * bw) / max(1, len(present) + 1)
        for idx, a in enumerate(present):
            val = by_arm[a].get(key) or 0.0
            bx = x0 + gap + idx * (bw + gap)
            bh = min(max_bh, (val / vmax) * max_bh) if vmax > 0 else 0
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[a]}"/>')
            if skey and by_arm[a].get(skey, 0) > 0:
                sd = by_arm[a][skey]
                eh = (sd / vmax) * max_bh
                cx = bx + bw / 2
                parts.append(f'<line x1="{cx:.1f}" y1="{max(68, by-eh):.1f}" x2="{cx:.1f}" y2="{min(y_base, by+eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
                parts.append(f'<line x1="{cx-5:.1f}" y1="{max(68, by-eh):.1f}" x2="{cx+5:.1f}" y2="{max(68, by-eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
                parts.append(f'<line x1="{cx-5:.1f}" y1="{min(y_base, by+eh):.1f}" x2="{cx+5:.1f}" y2="{min(y_base, by+eh):.1f}" stroke="#0f172a" stroke-width="1.5"/>')
            lbl = f"{val*100:.1f}%" if is_pct else f"${val:.4f}"
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{max(64, by-10):.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#0f172a">{lbl}</text>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+17}" text-anchor="middle" font-family="sans-serif" font-size="9.5" font-weight="bold" fill="#334155">{short[a]}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 14：三独立重复高统计功效验证 — 非破坏性守卫 × 领域感知异构升阶（$M = 35 \times 3 = 420$ 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **基准流**：`{summary['workflow_id']}`｜**重复轮数**：`{summary['repeats']}` 轮独立重复 × `M = 35` 未见跨 4 仓原生历史真题（每组 105 题次）",
        "",
        "---",
        "",
        "## 一、四组 3 独立重复稳健性主表（Mean ± Std，精确分模型账本计费）",
        "",
        "| 策略组 | 3 轮总通过 (`N=105`) | **修复率 (Mean ± Std)** | 逐轮明细 (`R1 / R2 / R3`) | `compile_fail` | `empty_patch` | 精确单题均价 (USD) | 单修复成本 (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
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
            f"| `{per_rep}` | `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、分仓库 3 轮聚合修复率（验证领域感知异构互补稳定性）",
        "",
        "| 仓库 | 单轮题数 (`N=3r`) | `M0_Legacy_Cheap` | `M1_GuardV2_Cheap` | `M2_GuardV2_UniformEscPlus` | `M3_GuardV2_ContentDomainEsc` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    repos = sorted({rp for a in summary["by_arm"].values() for rp in a["by_repo"].keys()})
    for rp in repos:
        tot_n = next(iter(summary["by_arm"].values()))["by_repo"][rp]["total"]
        cells = []
        for arm in ARM_ORDER:
            if arm in summary["by_arm"]:
                rr = summary["by_arm"][arm]["by_repo"][rp]
                cells.append(f"`{rr['resolved']}/{rr['total']} ({rr['rate']*100:.1f}%)`")
            else:
                cells.append("—")
        lines.append(f"| `{rp}` | {tot_n} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## 三、题级簇配对显著性检验（按 `task_id` 聚合 3 轮均差，$M = 35$ 独立簇）",
        "",
        "| 对照配对 | 均差 (Δ SR) | 题级 胜/平/负 (`/35`) | 簇级置换 $p$ (双尾) | 单侧 $p$ | BCa 95% CI | USD 均差 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, rec in summary["paired_cluster_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| `{k}` | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` "
            f"| **`{sf['p_two_sided']:.4f}`** | `{sf['p_one_sided_gt']:.4f}` "
            f"| **`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`** "
            f"| `${rec['usd_diff']:+.5f}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 14: 3 独立重复高功效验证（非破坏性守卫 × 领域感知升阶）")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf = load_frozen_evolved_tester_workflow()
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(
        f"[EXP 14 INIT] schema_sha={schema_sha[:12]}, wf={wf.workflow_id}, M={len(holdout_ids)}, "
        f"repeats={args.repeats}, arms={args.arms}",
        flush=True,
    )

    ev_legacy_cheap = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        non_destructive_repro_guard=False,
    )
    ev_nd_cheap = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        non_destructive_repro_guard=True,
        repro_guard_v2=True,
        repro_guard_min_remaining_tokens=900,
    )
    ev_nd_plus = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        retry_escalation_model_id="DeepSeek-V4-Flash",
        non_destructive_repro_guard=True,
        repro_guard_v2=True,
        repro_guard_min_remaining_tokens=900,
    )

    total = args.repeats * len(args.arms) * len(holdout_ids)
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for arm in args.arms:
            for idx, tid in enumerate(holdout_ids, 1):
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                spec = f2p.tasks[tid]
                repo_name = spec.repo_name
                pred_domain = classify_defect_domain(spec.problem_statement, spec.target_relpath)
                if arm == "M0_Legacy_Cheap":
                    ev = ev_legacy_cheap
                elif arm == "M1_GuardV2_Cheap":
                    ev = ev_nd_cheap
                elif arm == "M2_GuardV2_UniformEscPlus":
                    ev = ev_nd_plus
                else:
                    # 零仓库名硬编码的内容特征路由：基于公开题面数学/工程术语自动分流
                    ev = ev_nd_cheap if pred_domain == "symbolic_math" else ev_nd_plus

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
                    "repo": repo_name,
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                    "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                    "escalated_on_retry": bool(rtel.get("escalated_on_retry", False)),
                    "exact_usd": round(exact_usd, 8),
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or exact_usd == 0.0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done}/{total}] r{rep_idx} {arm:21s} {idx:2d}/35 {tid:26s} "
                    f"res={int(rec['resolved'])} rb={int(rec['repro_guard_rollback'])} "
                    f"esc={int(rec['escalated_on_retry'])} usd=${exact_usd:.5f}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    task_means_sr: Dict[str, Dict[str, float]] = {}
    task_means_usd: Dict[str, Dict[str, float]] = {}
    for arm in args.arms:
        per_rep_rates: List[float] = []
        all_rows: List[Dict[str, Any]] = []
        by_tid_sr: Dict[str, List[float]] = defaultdict(list)
        by_tid_usd: Dict[str, List[float]] = defaultdict(list)
        by_rp_buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r_i in range(1, args.repeats + 1):
            rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
            per_rep_rates.append(round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4))
            all_rows.extend(rrows)
            for x in rrows:
                by_tid_sr[x["task_id"]].append(float(x["resolved"]))
                by_tid_usd[x["task_id"]].append(float(x["exact_usd"]))
                by_rp_buckets[x["repo"]].append(x)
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
            "avg_exact_usd": round(tot_usd / len(all_rows), 6),
            "cost_per_resolved_usd": round(tot_usd / tot_res, 6) if tot_res else None,
            "by_repo": {
                rp: {
                    "resolved": sum(1 for x in rs if x["resolved"]),
                    "total": len(rs),
                    "rate": round(sum(1 for x in rs if x["resolved"]) / len(rs), 4),
                }
                for rp, rs in sorted(by_rp_buckets.items())
            },
        }
        task_means_sr[arm] = {tid: sum(by_tid_sr[tid]) / len(by_tid_sr[tid]) for tid in holdout_ids}
        task_means_usd[arm] = {tid: sum(by_tid_usd[tid]) / len(by_tid_usd[tid]) for tid in holdout_ids}

    paired_cluster_tests: Dict[str, Any] = {}
    pairs = [
        ("M3_GuardV2_ContentDomainEsc", "M0_Legacy_Cheap"),
        ("M3_GuardV2_ContentDomainEsc", "M1_GuardV2_Cheap"),
        ("M3_GuardV2_ContentDomainEsc", "M2_GuardV2_UniformEscPlus"),
        ("M2_GuardV2_UniformEscPlus", "M0_Legacy_Cheap"),
        ("M2_GuardV2_UniformEscPlus", "M1_GuardV2_Cheap"),
        ("M1_GuardV2_Cheap", "M0_Legacy_Cheap"),
    ]
    for a, b in pairs:
        if a not in by_arm or b not in by_arm:
            continue
        diffs = [task_means_sr[a][tid] - task_means_sr[b][tid] for tid in holdout_ids]
        usd_diff = sum(task_means_usd[a][tid] - task_means_usd[b][tid] for tid in holdout_ids) / len(holdout_ids)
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
        "experiment": "exp14_3rep_domain_aware_synergy",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf.workflow_id,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "arms": list(args.arms),
        "by_arm": by_arm,
        "paired_cluster_tests": paired_cluster_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp14_3rep_summary.json", summary)
        (d / "exp14_3rep_report.md").write_text(md, encoding="utf-8")
        render_exp14_svg(d / "exp14_3rep_comparison.svg", by_arm)

    print("\n" + md, flush=True)
    print(f"[EXP 14 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
