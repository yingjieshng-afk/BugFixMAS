#!/usr/bin/env python3
"""Exp 11：非破坏性复现守卫（Non-Destructive Repro Guard）与失败门控升阶协同验证（M = 35, 140 题次）。

科学动机（直击 Exp 9A-Scale35 揭示的真实工程失效边界）：
- Exp 9A-Scale35 实证发现：旧版破坏性复现门禁在重型深流 `Group_B4`（-5.7pp）与 `Group_B5`（-14.3pp, compile_fail 1->4）上
  因「过严合成断言误杀首轮合法补丁」及「深流三轮耗尽输出预算」产生显著回退。
- 本实验启用 `non_destructive_repro_guard=True`（零泄漏分层打分 Tier 0..4 + 严格单调替换防覆写 + 剩余预算 < 900 tok 早停回退），
  在 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35）上对比：
  1. `Group_H_ND_Repro`       : `wf_minimal_2stage__g0021` + Non-Destructive Repro Guard
  2. `Group_B4_ND_Repro`      : `wf_repair_baseline` + Non-Destructive Repro Guard
  3. `Group_B5_ND_Repro`      : `wf_deep_5stage` + Non-Destructive Repro Guard
  4. `Group_H_ND_Repro_EscPlus`: `wf_minimal_2stage__g0021` + Non-Destructive Repro Guard + 失败门控升阶 `qwen-plus`（双突破协同！）
  并与只读加载的 Exp 9A-Scale35 归档基线（OFF / Legacy Repro ON）做逐题配对簇级检验（精确/MC 符号翻转 + BCa 95% CI）。

物理隔离铁律：
- 仅写入 `outputs/exp11_non_destructive_repro_guard/` 与 `docs/results/exp11_non_destructive_repro_guard/`，绝不触碰历史缓存！
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp10_failure_gated_escalation import compute_exact_ledger_usd
from scripts.run_exp9a_scale35_repro import build_target_workflows
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evolution.metrics import mcnemar_exact_test

OUT_DIR = PROJECT_ROOT / "outputs" / "exp11_non_destructive_repro_guard"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp11_non_destructive_repro_guard"
PARTIAL_FILE = OUT_DIR / "exp11_nd_repro_partial.json"
EXP9A_PARTIAL = PROJECT_ROOT / "outputs" / "exp9a_scale35_repro" / "exp9a_scale35_partial.json"

ARM_ORDER = (
    "Group_H_ND_Repro",
    "Group_B4_ND_Repro",
    "Group_B5_ND_Repro",
    "Group_H_ND_Repro_EscPlus",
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


def render_exp11_svg(out_path: Path, wf_triplets: Mapping[str, Any], combo: Mapping[str, Any] | None) -> None:
    """绘制三组工作流 OFF vs Legacy Repro ON vs Non-Destructive Repro Guard ON 对比柱状图 SVG。"""
    w, h = 780, 385
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 11: Non-Destructive Repro Guard vs Legacy Repro vs OFF (Native Holdout-35, M=35)</text>',
        '<rect x="360" y="42" width="13" height="11" rx="2" fill="#94a3b8"/><text x="378" y="51" font-family="sans-serif" font-size="10.5" fill="#334155">Repro OFF</text>',
        '<rect x="460" y="42" width="13" height="11" rx="2" fill="#f59e0b"/><text x="478" y="51" font-family="sans-serif" font-size="10.5" fill="#334155">Legacy Repro ON</text>',
        '<rect x="595" y="42" width="13" height="11" rx="2" fill="#0f766e"/><text x="613" y="51" font-family="sans-serif" font-size="10.5" fill="#334155">ND Repro Guard (New)</text>',
    ]
    labels = list(wf_triplets.keys())
    if combo is not None:
        labels.append("H_ND+EscPlus")
    x0, y_base, plot_w, max_bh = 60, 315, 660, 225
    parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+plot_w}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
    gw = plot_w / max(1, len(labels))
    bw = 36
    short = {
        "Group_H_EvolvedTester": "Group H (Evolved)",
        "Group_B4_Standard4Stage": "Group B4 (4-Stage)",
        "Group_B5_Deep5Stage": "Group B5 (5-Stage)",
        "H_ND+EscPlus": "H ND+EscPlus",
    }
    for i, lbl in enumerate(labels):
        cx = x0 + (i + 0.5) * gw
        if lbl == "H_ND+EscPlus" and combo is not None:
            val = combo["resolved_rate"]
            bh = val * max_bh
            bx = cx - bw / 2
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="#0284c7"/>')
            parts.append(f'<text x="{cx:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#0f172a">{val*100:.1f}%</text>')
            parts.append(f'<text x="{cx:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#1e293b">{short[lbl]}</text>')
            parts.append(f'<text x="{cx:.1f}" y="{y_base+33}" text-anchor="middle" font-family="sans-serif" font-size="10" fill="#0284c7">${combo["avg_exact_usd"]:.4f}/task</text>')
            continue
        tr = wf_triplets[lbl]
        for off, val, col in (
            (-bw * 1.5 - 3, tr["off_rate"], "#94a3b8"),
            (-bw * 0.5, tr["legacy_on_rate"], "#f59e0b"),
            (bw * 0.5 + 3, tr["nd_on_rate"], "#0f766e"),
        ):
            bx = cx + off
            bh = val * max_bh
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{col}"/>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-5:.1f}" text-anchor="middle" font-family="sans-serif" font-size="9.5" fill="#0f172a">{val*100:.1f}%</text>')
        parts.append(f'<text x="{cx:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#1e293b">{short.get(lbl, lbl)}</text>')
        d_leg = (tr["nd_on_rate"] - tr["legacy_on_rate"]) * 100.0
        parts.append(f'<text x="{cx:.1f}" y="{y_base+33}" text-anchor="middle" font-family="sans-serif" font-size="10" fill="#0f766e">vs Legacy {d_leg:+.1f} pp</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 11：非破坏性复现守卫（Non-Destructive Repro Guard）与失败门控升阶协同报告（$M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **核心机制**：零泄漏分层验证打分（Tier 0..4）+ 严格单调替换防覆写（`cur_tier > best_tier`）+ 剩余预算 `< 900 tok` 预算守卫早停回退。",
        "",
        "---",
        "",
        "## 一、四组新架构真机结果（$M = 35$ 未见跨 4 仓原生历史真题）",
        "",
        "| 实验组 | 端到端修复率 (↑) | `compile_fail` (↓) | `empty_patch` | 有效复现率 | 守卫回退触发数 | 预算早停数 | 精确单题均价 (USD) | 单修复成本 (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in summary["by_arm"]:
            continue
        r = summary["by_arm"][arm]
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{arm}** | **`{r['resolved_count']}/35 ({r['resolved_rate']*100:.1f}%)`** "
            f"| `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `{r['valid_repro_rate']*100:.1f}%` | `{r['rollback_count']}` | `{r['budget_early_stop_count']}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    if summary["vs_exp9a_comparison"]:
        lines += [
            "",
            "## 二、同流配对对比：Repro OFF vs Legacy Repro ON vs Non-Destructive Repro Guard（$M = 35$）",
            "",
            "| 工作流 | Repro OFF | Legacy Repro ON | **ND Repro Guard** | ND vs Legacy (Δ) | `n10:n01` | 簇级置换 $p$ | BCa 95% CI | `compile_fail` (Legacy→ND) |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for wf_lbl, tr in summary["vs_exp9a_comparison"].items():
            sf = tr["nd_vs_legacy_sign_flip"]
            ci = tr["nd_vs_legacy_bca"]
            mc = tr["nd_vs_legacy_mcnemar"]
            lines.append(
                f"| **{wf_lbl}** | `{tr['off_rate']*100:.1f}%` | `{tr['legacy_on_rate']*100:.1f}%` "
                f"| **`{tr['nd_on_rate']*100:.1f}%`** | **`{tr['delta_vs_legacy_pp']:+.1f} pp`** "
                f"| `{mc['n10_a_only']}:{mc['n01_b_only']}` | `{sf['p_two_sided']:.4f}` "
                f"| `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` "
                f"| `{tr['legacy_compile_fail']} -> {tr['nd_compile_fail']}` |"
            )

    if summary.get("pooled_nd_vs_legacy"):
        p = summary["pooled_nd_vs_legacy"]
        sf = p["cluster_sign_flip"]
        ci = p["bca_95_ci"]
        mc = p["mcnemar"]
        lines += [
            "",
            f"- **三流簇级聚合（$M=35, N={p['n_pairs']}$）**：Legacy Repro ON `{p['legacy_resolved']}/{p['n_pairs']} ({p['legacy_rate']*100:.1f}%)` → **ND Repro Guard `{p['nd_resolved']}/{p['n_pairs']} ({p['nd_rate']*100:.1f}%)`**（净提升 **`{p['delta_pp']:+.1f} pp`**, `n10:n01 = {mc['n10_a_only']}:{mc['n01_b_only']}`, 精确/MC 簇级置换 **`p = {sf['p_two_sided']:.4f}`**, BCa 95% CI **`[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp`**；`compile_fail`: `{p['legacy_compile_fail']} -> {p['nd_compile_fail']}`）。",
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 11: 非破坏性复现守卫与失败门控升阶协同验证 (M=35)")
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wfs = build_target_workflows()
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_specs = {
        "Group_H_ND_Repro": (wfs["Group_H_EvolvedTester"], None, "Group_H_EvolvedTester"),
        "Group_B4_ND_Repro": (wfs["Group_B4_Standard4Stage"], None, "Group_B4_Standard4Stage"),
        "Group_B5_ND_Repro": (wfs["Group_B5_Deep5Stage"], None, "Group_B5_Deep5Stage"),
        "Group_H_ND_Repro_EscPlus": (wfs["Group_H_EvolvedTester"], "DeepSeek-V4-Flash", None),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(f"[EXP 11 INIT] schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, arms={args.arms}", flush=True)

    total = len(args.arms) * len(holdout_ids)
    done = 0
    for arm in args.arms:
        wf, esc_model, _ = arm_specs[arm]
        ev = MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="oracle_window",
            retry_escalation_model_id=esc_model,
            non_destructive_repro_guard=True,
            repro_guard_min_remaining_tokens=900,
        )
        for idx, tid in enumerate(holdout_ids, 1):
            done += 1
            rkey = f"{arm}::{tid}"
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
            rep_t = dict(ev.repair_telemetry.get(tel_key) or {})
            repro_t = dict(ev.repro_telemetry.get(tel_key) or {})
            ledger = dict(rep_t.get("token_by_model") or {})
            exact_usd = compute_exact_ledger_usd(ledger)
            ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
            rec = {
                "arm": arm,
                "workflow_id": wf.workflow_id,
                "task_id": tid,
                "repo": f2p.tasks[tid].repo_name,
                "resolved": bool(res_one.resolved),
                "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                "failure_categories": ev_cats,
                "repro_valid": bool(repro_t.get("valid_repro", False)),
                "repro_caught_fp": bool(repro_t.get("caught_false_positive", False)),
                "repro_guard_rollback": bool(rep_t.get("repro_guard_rollback", False)),
                "best_patch_tier": int(rep_t.get("best_patch_tier", -1)),
                "best_patch_attempt": int(rep_t.get("best_patch_attempt", -1)),
                "budget_early_stopped": bool(rep_t.get("budget_early_stopped", False)),
                "escalated_on_retry": bool(rep_t.get("escalated_on_retry", False)),
                "attempts_used": int(rep_t.get("attempts_used") or 1),
                "exact_usd": round(exact_usd, 8),
                "token_by_model": ledger,
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] {arm:25s} {idx:2d}/35 {tid:26s} "
                f"res={int(rec['resolved'])} tier={rec['best_patch_tier']} rb={int(rec['repro_guard_rollback'])} "
                f"bstop={int(rec['budget_early_stopped'])} cf={int(rec['compile_failed'])} usd=${exact_usd:.5f}",
                flush=True,
            )

    by_arm: Dict[str, Any] = {}
    for arm in args.arms:
        rows = [records[f"{arm}::{tid}"] for tid in holdout_ids]
        n = len(rows)
        res_cnt = sum(1 for r in rows if r["resolved"])
        tot_usd = sum(r["exact_usd"] for r in rows)
        by_arm[arm] = {
            "m_tasks": n,
            "resolved_count": res_cnt,
            "resolved_rate": round(res_cnt / n, 4),
            "compile_fail_count": sum(1 for r in rows if r["compile_failed"]),
            "empty_patch_count": sum(1 for r in rows if r["empty_patch"]),
            "valid_repro_rate": round(sum(1 for r in rows if r["repro_valid"]) / n, 4),
            "rollback_count": sum(1 for r in rows if r["repro_guard_rollback"]),
            "budget_early_stop_count": sum(1 for r in rows if r["budget_early_stopped"]),
            "avg_exact_usd": round(tot_usd / n, 6),
            "cost_per_resolved_usd": round(tot_usd / res_cnt, 6) if res_cnt else None,
        }

    # 与只读 Exp 9A-Scale35 基线逐流配对对比
    vs_exp9a: Dict[str, Any] = {}
    pooled_nd_vs_legacy: Dict[str, Any] | None = None
    if EXP9A_PARTIAL.exists():
        e9 = json.loads(EXP9A_PARTIAL.read_text(encoding="utf-8")).get("records", {})
        pair_map = [
            ("Group_H_EvolvedTester", "Group_H_ND_Repro"),
            ("Group_B4_Standard4Stage", "Group_B4_ND_Repro"),
            ("Group_B5_Deep5Stage", "Group_B5_ND_Repro"),
        ]
        task_diffs: Dict[str, List[float]] = defaultdict(list)
        pool_leg_vec: List[bool] = []
        pool_nd_vec: List[bool] = []
        pool_leg_cf = 0
        pool_nd_cf = 0
        for wf_lbl, nd_arm in pair_map:
            if nd_arm not in by_arm:
                continue
            off_rows = [e9[f"{wf_lbl}::OFF::{tid}"] for tid in holdout_ids]
            leg_rows = [e9[f"{wf_lbl}::ON::{tid}"] for tid in holdout_ids]
            nd_rows = [records[f"{nd_arm}::{tid}"] for tid in holdout_ids]
            off_vec = [bool(r["resolved"]) for r in off_rows]
            leg_vec = [bool(r["resolved"]) for r in leg_rows]
            nd_vec = [bool(r["resolved"]) for r in nd_rows]
            diffs = [float(a) - float(b) for a, b in zip(nd_vec, leg_vec)]
            for tid, d in zip(holdout_ids, diffs):
                task_diffs[tid].append(d)
            pool_leg_vec.extend(leg_vec)
            pool_nd_vec.extend(nd_vec)
            lcf = sum(1 for r in leg_rows if "compile_failed" in (r.get("failure_categories") or []))
            ncf = sum(1 for r in nd_rows if r["compile_failed"])
            pool_leg_cf += lcf
            pool_nd_cf += ncf
            vs_exp9a[wf_lbl] = {
                "off_rate": round(sum(off_vec) / len(holdout_ids), 4),
                "legacy_on_rate": round(sum(leg_vec) / len(holdout_ids), 4),
                "nd_on_rate": round(sum(nd_vec) / len(holdout_ids), 4),
                "delta_vs_legacy_pp": round((sum(nd_vec) - sum(leg_vec)) / len(holdout_ids) * 100.0, 2),
                "delta_vs_off_pp": round((sum(nd_vec) - sum(off_vec)) / len(holdout_ids) * 100.0, 2),
                "legacy_compile_fail": lcf,
                "nd_compile_fail": ncf,
                "nd_vs_legacy_mcnemar": mcnemar_exact_test(nd_vec, leg_vec),
                "nd_vs_legacy_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
                "nd_vs_legacy_bca": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
            }
        if pool_nd_vec:
            cdiffs = [sum(task_diffs[tid]) / len(task_diffs[tid]) for tid in holdout_ids]
            pooled_nd_vs_legacy = {
                "n_pairs": len(pool_nd_vec),
                "legacy_resolved": sum(pool_leg_vec),
                "legacy_rate": round(sum(pool_leg_vec) / len(pool_nd_vec), 4),
                "nd_resolved": sum(pool_nd_vec),
                "nd_rate": round(sum(pool_nd_vec) / len(pool_nd_vec), 4),
                "delta_pp": round((sum(pool_nd_vec) - sum(pool_leg_vec)) / len(pool_nd_vec) * 100.0, 2),
                "legacy_compile_fail": pool_leg_cf,
                "nd_compile_fail": pool_nd_cf,
                "mcnemar": mcnemar_exact_test(pool_nd_vec, pool_leg_vec),
                "cluster_sign_flip": exact_sign_flip_permutation_test(cdiffs, max_exact_m=16, seed=42),
                "bca_95_ci": cluster_bca_ci(cdiffs, n_boot=10_000, seed=42),
            }

    summary = {
        "experiment": "exp11_non_destructive_repro_guard",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "arms": list(args.arms),
        "by_arm": by_arm,
        "vs_exp9a_comparison": vs_exp9a,
        "pooled_nd_vs_legacy": pooled_nd_vs_legacy,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp11_nd_repro_summary.json", summary)
        (d / "exp11_nd_repro_report.md").write_text(md, encoding="utf-8")
        if vs_exp9a:
            render_exp11_svg(d / "exp11_nd_repro_comparison.svg", vs_exp9a, by_arm.get("Group_H_ND_Repro_EscPlus"))

    print("\n" + md, flush=True)
    print(f"[EXP 11 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
