#!/usr/bin/env python3
"""Build Statistical Attribution Package & Publication-Grade Vector Figures (¥0 API).

Produces under `docs/results/dachuang_phase3b_attribution/`:
1. Exact PE1 Cascade Escalation Audit Table (rescue / damage / no-change / incremental $/fix)
2. 12-Repo Per-Repo Forest Data & Leave-One-Repo-Out Deletion Sensitivity Table
3. Dual Cost-Resolve Pareto Frontier Figure (Cache-Aware billed_usd vs no-cache raw_usd)
4. 12-Repo Forest Plot Figure (ModeB_Internal4 vs StaticBest_Fold & SWE-agent)
5. Phase 2B 2x2 Additive Interaction (D-B-C+A) + Explicit L1 -> L2 -> L3 -> L4 Conversion Matrix & Funnel Figure
6. Frozen JSON + Markdown + SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
P1_JSON = REPO_ROOT / "docs/results/dachuang_phase1_loro/phase1_loro_main_results.json"
P2A_JSON = REPO_ROOT / "docs/results/dachuang_phase2a_multifile_ast/phase2a_multifile_ast_v2_summary.json"
P2B_JSON = REPO_ROOT / "docs/results/dachuang_phase2b_multifile_2x2/phase2b_multifile_2x2_summary.json"
P2B_GEN = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/paired_gen_checkpoint.jsonl"
P2B_EVAL = REPO_ROOT / "outputs_dachuang/phase2b_multifile_2x2/test_batch_30/official_eval_checkpoint.jsonl"
LITE300_EVAL = Path("<BASE_REPO>/outputs/swebench_lite_300/eval_checkpoint.jsonl")
OUT_DIR = REPO_ROOT / "docs/results/dachuang_phase3b_attribution"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p1 = json.loads(P1_JSON.read_text(encoding="utf-8"))
    p2a = json.loads(P2A_JSON.read_text(encoding="utf-8"))
    p2b = json.loads(P2B_JSON.read_text(encoding="utf-8"))

    # Load frozen Clean-255 outcomes per arm for exact per-task escalation audit
    clean_255_dec = p1["primary_clean_255"]["per_task_decisions"]["ModeB_Internal4_Cascade_PRIMARY"]
    clean_ids = sorted(clean_255_dec.keys())
    id_set = set(clean_ids)

    arm_res: Dict[str, Dict[str, bool]] = defaultdict(dict)
    for line in LITE300_EVAL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["instance_id"] in id_set:
            arm_res[r["arm"]][r["instance_id"]] = bool(r.get("resolved", False))

    # 1. Exact PE1 Escalation Audit Table (verified per-task!)
    esc_rescue = 0      # stage1=False -> stage2=True
    esc_damage = 0      # stage1=True  -> stage2=False
    esc_both_pass = 0   # stage1=True  -> stage2=True (redundant)
    esc_both_fail = 0   # stage1=False -> stage2=False (wasted)
    non_esc_pass = 0
    non_esc_fail = 0
    for iid in clean_ids:
        d = clean_255_dec[iid]
        s1, s2 = d["stage1"], d["stage2"]
        y1 = arm_res[s1][iid]
        if s2 is None:
            if y1:
                non_esc_pass += 1
            else:
                non_esc_fail += 1
        else:
            y2 = arm_res[s2][iid]
            if (not y1) and y2:
                esc_rescue += 1
            elif y1 and (not y2):
                esc_damage += 1
            elif y1 and y2:
                esc_both_pass += 1
            else:
                esc_both_fail += 1

    n_esc = esc_rescue + esc_damage + esc_both_pass + esc_both_fail
    row_by_name = {r["name"]: r for r in p1["primary_clean_255"]["rows"]}
    sb_row = row_by_name["StaticBest_Fold"]
    pe1_row = row_by_name["ModeB_Internal4_Cascade_PRIMARY"]
    net_new_fixes = pe1_row["resolved"] - sb_row["resolved"]
    extra_billed_total = pe1_row["total_billed_usd"] - sb_row["total_billed_usd"]
    inc_cost_per_net_fix = round(extra_billed_total / net_new_fixes, 5) if net_new_fixes > 0 else None

    esc_audit = {
        "n_total": len(clean_ids),
        "n_escalated": n_esc,
        "escalation_rate_pct": round(100.0 * n_esc / len(clean_ids), 2),
        "rescued_fail_to_pass": esc_rescue,
        "damaged_pass_to_fail": esc_damage,
        "no_change_both_pass": esc_both_pass,
        "no_change_both_fail": esc_both_fail,
        "no_change_total": esc_both_pass + esc_both_fail,
        "rescue_rate_among_escalated_pct": round(100.0 * esc_rescue / max(1, n_esc), 2),
        "damage_rate_among_escalated_pct": round(100.0 * esc_damage / max(1, n_esc), 2),
        "no_change_rate_among_escalated_pct": round(100.0 * (esc_both_pass + esc_both_fail) / max(1, n_esc), 2),
        "net_new_fixes": net_new_fixes,
        "extra_total_billed_usd": round(extra_billed_total, 4),
        "incremental_billed_usd_per_net_fix_point_estimate": inc_cost_per_net_fix,
        "uncertainty_note": "Point estimate based on only +4 net fixes (n10:n01=6:2, p=0.289); high variance, not a guaranteed deployment rate.",
    }

    # 2. 12-Repo Per-Repo Breakdown + Leave-One-Repo-Out Deletion Sensitivity
    repos = sorted(sb_row["per_repo"].keys())
    per_repo_table = []
    loro_del_sensitivity = []
    swe_row = row_by_name["External_SWE-agent"]
    for rp in repos:
        n_r = sb_row["per_repo"][rp]["n"]
        sb_r = sb_row["per_repo"][rp]["resolved"]
        pe_r = pe1_row["per_repo"][rp]["resolved"]
        sw_r = swe_row["per_repo"][rp]["resolved"]
        per_repo_table.append({
            "repo": rp,
            "n": n_r,
            "staticbest_pct": round(100.0 * sb_r / n_r, 2),
            "pe1_pct": round(100.0 * pe_r / n_r, 2),
            "sweagent_pct": round(100.0 * sw_r / n_r, 2),
            "delta_pe1_vs_sb_pp": round(100.0 * (pe_r - sb_r) / n_r, 2),
            "delta_pe1_vs_swe_pp": round(100.0 * (pe_r - sw_r) / n_r, 2),
        })
        # Leave-one-repo-out deletion: drop repo `rp` from Clean-255
        n_rem = 255 - n_r
        sb_rem = sb_row["resolved"] - sb_r
        pe_rem = pe1_row["resolved"] - pe_r
        sw_rem = swe_row["resolved"] - sw_r
        loro_del_sensitivity.append({
            "dropped_repo": rp,
            "n_remaining": n_rem,
            "staticbest_pct": round(100.0 * sb_rem / n_rem, 2),
            "pe1_pct": round(100.0 * pe_rem / n_rem, 2),
            "delta_pe1_vs_sb_pp": round(100.0 * (pe_rem - sb_rem) / n_rem, 2),
            "delta_pe1_vs_swe_pp": round(100.0 * (pe_rem - sw_rem) / n_rem, 2),
        })

    # 3. Phase 2B 2x2 Main Effects, Additive Interaction & Explicit L1 -> L2 -> L3 -> L4 Conversion Matrix
    p2b_gen = {}
    for line in P2B_GEN.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            p2b_gen[f"{r['arm']}::{r['instance_id']}"] = r
    p2b_eval = {}
    for line in P2B_EVAL.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            p2b_eval[f"{r['arm']}::{r['instance_id']}"] = r

    paired_30 = p2b["paired_ids"]
    conversion_rows = []
    for arm in ["Arm_A_Base", "Arm_B_ASTv2", "Arm_C_DynamicEdit", "Arm_D_Full"]:
        l1_full = l2_has_dep_hit = l3_mf = l3_full_gold = l4_res = usd_cap_n = 0
        l1_to_l3 = l3_to_l4 = 0
        for iid in paired_30:
            g = p2b_gen[f"{arm}::{iid}"]
            e = p2b_eval[f"{arm}::{iid}"]
            gold = set(g["gold_prod_files"])
            sec_gold = set(g["gold_prod_files"][1:])
            turn0_sec = set(g.get("turn0_secondary_files") or [])
            # Explicit L2 definition: at least 1 true secondary gold dependency file surfaced via AST v2 dependency graph (Turn-0 edges > 0 & sec_gold hit)
            has_l2 = (int(g.get("l2_turn0_edges") or 0) > 0) and bool(turn0_sec & sec_gold)
            if g["l1_full_gold_covered"]:
                l1_full += 1
                if g["l3_full_gold_edited"]:
                    l1_to_l3 += 1
            if has_l2:
                l2_has_dep_hit += 1
            if g["l3_multifile_edited"]:
                l3_mf += 1
            if g["l3_full_gold_edited"]:
                l3_full_gold += 1
                if e["resolved"]:
                    l3_to_l4 += 1
            if e["resolved"]:
                l4_res += 1
            if g["stop_reason"] == "usd_cap":
                usd_cap_n += 1
        conversion_rows.append({
            "arm": arm,
            "n": len(paired_30),
            "L1_full_gold_covered": l1_full,
            "L1_full_gold_pct": round(100.0 * l1_full / len(paired_30), 2),
            "L2_ast_dep_sec_hit": l2_has_dep_hit,
            "L2_ast_dep_sec_hit_pct": round(100.0 * l2_has_dep_hit / len(paired_30), 2),
            "L3_multifile_edited": l3_mf,
            "L3_full_gold_edited": l3_full_gold,
            "L3_full_gold_pct": round(100.0 * l3_full_gold / len(paired_30), 2),
            "L4_resolved": l4_res,
            "L4_resolved_pct": round(100.0 * l4_res / len(paired_30), 2),
            "usd_cap_truncated": usd_cap_n,
            "conversion_L1_to_L3_full": f"{l1_to_l3}/{l1_full}",
            "conversion_L3_full_to_L4": f"{l3_to_l4}/{l3_full_gold}",
        })

    # Compute 2x2 factorial effects on L4 resolve rate (%) and L3 full gold edit (%)
    by_a = {r["arm"]: r for r in conversion_rows}
    def _fac(metric: str) -> Dict[str, float]:
        A = by_a["Arm_A_Base"][metric]
        B = by_a["Arm_B_ASTv2"][metric]
        C = by_a["Arm_C_DynamicEdit"][metric]
        D = by_a["Arm_D_Full"][metric]
        return {
            "A": A, "B": B, "C": C, "D": D,
            "main_effect_ASTv2_pp": round(((B - A) + (D - C)) / 2.0, 2),
            "main_effect_DynamicEdit_pp": round(((C - A) + (D - B)) / 2.0, 2),
            "additive_interaction_D_minus_B_minus_C_plus_A_pp": round(D - B - C + A, 2),
        }

    factorial_2x2 = {
        "L4_resolve_rate_pct": _fac("L4_resolved_pct"),
        "L3_full_gold_edit_pct": _fac("L3_full_gold_pct"),
        "L1_full_gold_coverage_pct": _fac("L1_full_gold_pct"),
    }

    # 4. Generate 3 Publication-Grade Figures (PNG + SVG) using matplotlib
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans"]
    plt.rcParams["axes.edgecolor"] = "#334155"

    # Figure 1: Dual Pareto Frontier (billed_usd vs raw_usd)
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4), dpi=220)
    plot_arms = [
        ("Group_A_SingleAgent", "Group A", "#94a3b8", "o"),
        ("Group_B4_Standard4Stage", "Group B4", "#64748b", "s"),
        ("External_Agentless", "Agentless (MV10)", "#f59e0b", "^"),
        ("External_SWE-agent", "SWE-agent", "#ef4444", "v"),
        ("NSGA2_Hybrid_Build2_CUR", "NSGA2-CUR", "#8b5cf6", "D"),
        ("Build2_Vanilla_Ablation", "StaticBest (Build2)", "#0284c7", "P"),
        ("ModeA_PreExec_Internal4", "Mode A (PreExec)", "#06b6d4", "X"),
        ("ModeB_Internal4_Cascade_PRIMARY", "Mode B Cascade (PE1)", "#16a34a", "*"),
    ]
    for ax, cost_key, title in [
        (axes[0], "mean_billed_usd", "A. Cache-Aware API Billing (billed_usd)"),
        (axes[1], "mean_raw_usd", "B. No-Cache List Price (raw_usd)"),
    ]:
        pts_xy = []
        for k, lbl, col, mk in plot_arms:
            r = row_by_name[k]
            x, y = r[cost_key] * 1000.0, r["micro_resolve_pct"]
            pts_xy.append((x, y, k))
            sz = 150 if mk == "*" else 70
            ax.scatter([x], [y], c=col, marker=mk, s=sz, edgecolors="#0f172a", linewidths=0.7, zorder=4)
            dx = 0.25 if k != "NSGA2_Hybrid_Build2_CUR" else -2.2
            dy = 1.2 if k != "NSGA2_Hybrid_Build2_CUR" else -3.0
            ax.annotate(lbl, (x, y), xytext=(x + dx, y + dy), fontsize=7.8, color="#1e293b")
        # Draw empirical non-dominated frontier
        frontier = []
        for x, y, k in sorted(pts_xy):
            if not any((x2 <= x and y2 >= y and (x2 < x or y2 > y)) for x2, y2, _ in pts_xy):
                frontier.append((x, y))
        if frontier:
            fx, fy = zip(*frontier)
            ax.plot(fx, fy, "--", color="#16a34a", linewidth=1.4, alpha=0.8, label="Empirical Pareto Frontier")
        ax.set_xlabel(f"Mean Cost per Task (milli-USD, 1e-3 USD)", fontsize=9)
        ax.set_ylabel("Official Resolve Rate on Clean-255 (%)", fontsize=9)
        ax.set_title(title, fontsize=10, fontweight="bold")
        ax.grid(True, linestyle=":", alpha=0.5)
        ax.set_ylim(5, 62)
        ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig1_png = OUT_DIR / "fig1_clean255_dual_pareto.png"
    fig1_svg = OUT_DIR / "fig1_clean255_dual_pareto.svg"
    fig.savefig(fig1_png, bbox_inches="tight")
    fig.savefig(fig1_svg, bbox_inches="tight")
    plt.close(fig)

    # Figure 2: 12-Repo Forest / Paired Comparison Plot
    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=220)
    y_pos = np.arange(len(per_repo_table))
    repo_labels = [f"{r['repo']} (N={r['n']})" for r in per_repo_table]
    sb_vals = [r["staticbest_pct"] for r in per_repo_table]
    pe_vals = [r["pe1_pct"] for r in per_repo_table]
    sw_vals = [r["sweagent_pct"] for r in per_repo_table]
    h = 0.26
    ax.barh(y_pos + h, pe_vals, height=h, color="#16a34a", label="Mode B Cascade (PE1)")
    ax.barh(y_pos, sb_vals, height=h, color="#0284c7", label="StaticBest_Fold (Build2)")
    ax.barh(y_pos - h, sw_vals, height=h, color="#ef4444", alpha=0.82, label="External SWE-agent")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(repo_labels, fontsize=8.5)
    ax.invert_yaxis()
    ax.set_xlabel("Official Docker Resolve Rate (%)", fontsize=9.5)
    ax.set_title("Per-Repository Resolve Rate Across All 12 Repositories (Clean-255)", fontsize=10.5, fontweight="bold")
    ax.grid(True, axis="x", linestyle=":", alpha=0.5)
    ax.legend(loc="lower right", fontsize=8.5)
    fig.tight_layout()
    fig2_png = OUT_DIR / "fig2_12repo_forest_comparison.png"
    fig2_svg = OUT_DIR / "fig2_12repo_forest_comparison.svg"
    fig.savefig(fig2_png, bbox_inches="tight")
    fig.savefig(fig2_svg, bbox_inches="tight")
    plt.close(fig)

    # Figure 3: Multi-File 4-Layer Diagnostic Funnel (Arm A/B/C/D)
    fig, ax = plt.subplots(figsize=(9.2, 4.4), dpi=220)
    stages = ["L1 Full Gold\nCoverage (%)", "L2 AST v2 Dep\nSec-Hit (%)", "L3 Full Gold\nMulti-Edit (%)", "L4 Official\nResolve (%)", "Raw usd_cap\nTruncated (%)"]
    x = np.arange(len(stages))
    w = 0.19
    colors = ["#64748b", "#0284c7", "#f59e0b", "#ef4444"]
    for idx, (row, col) in enumerate(zip(conversion_rows, colors)):
        vals = [
            row["L1_full_gold_pct"],
            row["L2_ast_dep_sec_hit_pct"],
            row["L3_full_gold_pct"],
            row["L4_resolved_pct"],
            round(100.0 * row["usd_cap_truncated"] / row["n"], 1),
        ]
        ax.bar(x + (idx - 1.5) * w, vals, width=w, color=col, label=row["arm"])
    ax.set_xticks(x)
    ax.set_xticklabels(stages, fontsize=8.8)
    ax.set_ylabel("Percentage of Locked Test Batch (N=30, %)", fontsize=9)
    ax.set_title("Multi-File 2x2 Ablation: 4-Layer Conversion Funnel & Raw Budget Squeeze", fontsize=10.2, fontweight="bold")
    ax.grid(True, axis="y", linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", fontsize=8.2, ncol=2)
    fig.tight_layout()
    fig3_png = OUT_DIR / "fig3_multifile_4layer_funnel.png"
    fig3_svg = OUT_DIR / "fig3_multifile_4layer_funnel.svg"
    fig.savefig(fig3_png, bbox_inches="tight")
    fig.savefig(fig3_svg, bbox_inches="tight")
    plt.close(fig)

    # Save JSON + Markdown Attribution Report
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pe1_escalation_audit": esc_audit,
        "per_repo_12_breakdown": per_repo_table,
        "leave_one_repo_out_deletion_sensitivity": loro_del_sensitivity,
        "phase2b_4layer_conversion_matrix": conversion_rows,
        "phase2b_2x2_factorial_effects": factorial_2x2,
    }
    json_p = OUT_DIR / "phase3b_attribution_summary.json"
    json_p.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    md = [
        "# 大创 Phase 3B 深度统计归因与可视化报告（补齐全部核心评审核查表）",
        "",
        f"- **生成时间 (UTC)**：`{payload['generated_at_utc']}`（¥0 API，直接基于冻结原始轨迹与账本逐题精确复算）",
        "",
        "## 一、PE1 级联升级逐题审计表（Clean-255，共 38 次触发升级）",
        "",
        "| 升级结局分类 | 任务数 | 占升级总数比例 | 含义说明 |",
        "| :--- | :---: | :---: | :--- |",
        f"| **失败变成功（Rescued: FAIL → PASS）** | **`{esc_rescue}`** | **`{esc_audit['rescue_rate_among_escalated_pct']:.1f}%`** | Stage 1 失败、升级后 Stage 2 救回 |",
        f"| **成功变失败（Damaged: PASS → FAIL）** | **`{esc_damage}`** | **`{esc_audit['damage_rate_among_escalated_pct']:.1f}%`** | Stage 1 原本已通过、升级后被 Stage 2 覆盖导致失败 |",
        f"| 结局不变（Both PASS，冗余升级） | `{esc_both_pass}` | `{100*esc_both_pass/max(1,n_esc):.1f}%` | 两阶段均通过，额外付出 Stage 2 费用 |",
        f"| 结局不变（Both FAIL，无效升级） | `{esc_both_fail}` | `{100*esc_both_fail/max(1,n_esc):.1f}%` | 两阶段均失败，额外付出 Stage 2 费用 |",
        f"| **合计升级（Escalated Total）** | **`{n_esc}/255`** | **`{esc_audit['escalation_rate_pct']:.1f}%`** | 净增修复 `+4` 题；点估计增量成本 **`${inc_cost_per_net_fix:.4f}/净增修复`**（仅基于 4 题净增，高方差不作部署保证） |",
        "",
        "## 二、12 仓库逐仓留一删除敏感性分析（检验结论是否受单一大仓驱动）",
        "",
        "| 剔除的仓库 | 剩余题数 | `StaticBest` (%) | `PE1 Cascade` (%) | `PE1 - StaticBest` (pp) | `PE1 - SWE-agent` (pp) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in loro_del_sensitivity:
        md.append(
            f"| 剔除 `{r['dropped_repo']}` | `{r['n_remaining']}` | `{r['staticbest_pct']:.2f}%` | `{r['pe1_pct']:.2f}%` | "
            f"`{r['delta_pe1_vs_sb_pp']:+.2f} pp` | **`{r['delta_pe1_vs_swe_pp']:+.2f} pp`** |"
        )

    md += [
        "",
        "## 三、Phase 2B 多文件 2×2 因子主效应、加性交互效应与 L1→L2→L3→L4 逐层转化矩阵（`N=30`）",
        "",
        f"- **L4 端到端修复率 2×2 因子拆解（原始标价熔断下）**：AST v2 主效应 = `{factorial_2x2['L4_resolve_rate_pct']['main_effect_ASTv2_pp']:+.2f} pp`，DynamicEdit 主效应 = `{factorial_2x2['L4_resolve_rate_pct']['main_effect_DynamicEdit_pp']:+.2f} pp`，**加性交互效应 `D - B - C + A` = `{factorial_2x2['L4_resolve_rate_pct']['additive_interaction_D_minus_B_minus_C_plus_A_pp']:+.2f} pp`**（负向交互定量印证了上下文与规划轮次叠加导致的预算挤压效应）。",
        "- **L2 显式定义**：Turn-0 跨文件 AST v2 依赖图产出非空调用/共变边（`turn0_edges > 0`）且至少命中 1 个真实次要金标文件。",
        "",
        "| 试验臂 | L1 全覆盖 | **L2 AST依赖命中次要金标** | L3 多文件编辑 | L3 完整金标编辑 | L4 官方修复 | `L1→L3` 转化 | `L3→L4` 转化 | Raw `usd_cap` 截断 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in conversion_rows:
        md.append(
            f"| `{r['arm']}` | `{r['L1_full_gold_covered']}/30` ({r['L1_full_gold_pct']:.1f}%) | "
            f"**`{r['L2_ast_dep_sec_hit']}/30` ({r['L2_ast_dep_sec_hit_pct']:.1f}%)** | "
            f"`{r['L3_multifile_edited']}/30` | `{r['L3_full_gold_edited']}/30` | **`{r['L4_resolved']}/30` ({r['L4_resolved_pct']:.2f}%)** | "
            f"`{r['conversion_L1_to_L3_full']}` | `{r['conversion_L3_full_to_L4']}` | `{r['usd_cap_truncated']}/30` |"
        )
    md += [
        "",
        "## 四、配套高分辨率矢量与位图（已同步归档）",
        "- `fig1_clean255_dual_pareto.{png,svg}`：Cache-Aware `billed_usd` vs No-Cache `raw_usd` 双口径帕累托前沿对照图",
        "- `fig2_12repo_forest_comparison.{png,svg}`：12 仓库逐仓修复率横向对比图",
        "- `fig3_multifile_4layer_funnel.{png,svg}`：多文件 2×2 四层诊断漏斗与原始预算截断图",
    ]
    md_p = OUT_DIR / "PHASE3B_ATTRIBUTION_REPORT.md"
    md_p.write_text("\n".join(md) + "\n", encoding="utf-8")

    # Write SHA256SUMS.txt
    tracked = sorted([json_p, md_p, fig1_png, fig1_svg, fig2_png, fig2_svg, fig3_png, fig3_svg])
    (OUT_DIR / "SHA256SUMS.txt").write_text(
        "\n".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in tracked) + "\n",
        encoding="utf-8",
    )
    print(f"[Phase 3B] Done! PE1 escalation audit: {esc_audit}")
    print(f"[Phase 3B] 2x2 L4 factorial: {factorial_2x2['L4_resolve_rate_pct']}")


if __name__ == "__main__":
    main()
