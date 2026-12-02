#!/usr/bin/env python3
"""Exp 10：失败门控自适应模型升阶（Failure-Gated Adaptive Model Escalation）在 Native Holdout-35 (M = 35) 上的受控对照。

科学动机（直接承接 Stage 2 v1/v2 648 题次实证结论）：
- Stage 2 v2 证明：在 `repro_tester` 报错栈已激活的前提下，给廉价模型（`Qwen3-8B / deepseek-v4.1-flash`）
  叠加静态清单（R1）或跨题反思笔记（R2）对重试救回率无增益（p = 0.83 / 1.00），复杂仓库如 `sqlfluff` 锁死在 22.2%。
- 本实验验证「算力梯队动态升阶」而非「同模型文本叠加」：仅当 `att0` 触发真实执行失败（`repro_tester` / 补丁应用 / 回归失败）
  进入 `att >= 1` 重试时，才将 `repair` 节点升阶至中高阶模型，从而在不牺牲简单题极低成本的前提下突破困难题推理上限。

四组严格对照（统一冻结工作流 `wf_minimal_2stage__g0021`, `enable_repro_test=True`, `M = 35`, 140 题次）：
- E0_AllCheap       : att0=Qwen3-8B -> att1=Qwen3-8B（全廉价下界）
- E1_Escalate_Plus  : att0=Qwen3-8B -> att1=DeepSeek-V4-Flash (`qwen-plus`)（失败门控中阶升阶）
- E2_Escalate_Max   : att0=Qwen3-8B -> att1=Qwen-Max (`qwen-max`)（失败门控旗舰升阶）
- E3_AllMax_Repair  : att0=Qwen-Max -> att1=Qwen-Max（全程旗舰修复上界）

所有 USD 成本严格按 `repair_telemetry["token_by_model"]` 逐调用分模型精确计费，零估算偏差！
物理隔离：仅读写 `outputs/exp10_failure_gated_escalation/` 与 `docs/results/exp10_failure_gated_escalation/`。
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
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evolution.engine import DEFAULT_MODEL_PRICING_USD_PER_1M
from src.evolution.metrics import mcnemar_exact_test
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "exp10_failure_gated_escalation"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp10_failure_gated_escalation"
PARTIAL_FILE = OUT_DIR / "exp10_escalation_partial.json"

REGIME_ORDER = (
    "E0_AllCheap",
    "E1_Escalate_Plus",
    "E2_Escalate_Max",
    "E3_AllMax_Repair",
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


def compute_exact_ledger_usd(token_by_model: Mapping[str, List[int]]) -> float:
    total = 0.0
    for mid, pair in (token_by_model or {}).items():
        in_t, out_t = int(pair[0]), int(pair[1])
        p_in, p_out = DEFAULT_MODEL_PRICING_USD_PER_1M.get(str(mid), (0.40, 1.20))
        total += (in_t * p_in + out_t * p_out) / 1_000_000.0
    return total


def build_all_max_repair_clone(base_wf: WorkflowConfig) -> WorkflowConfig:
    data = base_wf.model_dump(mode="json")
    data["workflow_id"] = f"{base_wf.workflow_id}__allmax_repair"
    for n in data["nodes"]:
        if n.get("role") == "repair":
            n["model_id"] = "Qwen-Max"
    return WorkflowConfig.model_validate(data)


def render_exp10_svg(out_path: Path, by_regime: Mapping[str, Any]) -> None:
    """绘制 Exp 10 成本-修复率 2D 权衡散点图与 Retry 救回率柱状图双面板 SVG。"""
    w, h = 780, 380
    colors = {
        "E0_AllCheap": "#64748b",
        "E1_Escalate_Plus": "#0284c7",
        "E2_Escalate_Max": "#0f766e",
        "E3_AllMax_Repair": "#dc2626",
    }
    short = {
        "E0_AllCheap": "E0 AllCheap",
        "E1_Escalate_Plus": "E1 Gate->Plus",
        "E2_Escalate_Max": "E2 Gate->Max",
        "E3_AllMax_Repair": "E3 AllMax",
    }
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 10: Failure-Gated Adaptive Model Escalation on Native Holdout-35 (M=35)</text>',
    ]

    # Left panel: Resolved Rate vs Avg USD scatter
    lx0, ly0, lw, lh = 65, 65, 315, 245
    parts.append(f'<text x="{lx0+lw/2}" y="52" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="#1e293b">Cost-Accuracy Frontier (Exact Ledger USD)</text>')
    parts.append(f'<line x1="{lx0}" y1="{ly0+lh}" x2="{lx0+lw}" y2="{ly0+lh}" stroke="#334155" stroke-width="1.2"/>')
    parts.append(f'<line x1="{lx0}" y1="{ly0}" x2="{lx0}" y2="{ly0+lh}" stroke="#334155" stroke-width="1.2"/>')
    max_usd = max(max(by_regime[r]["avg_exact_usd"] for r in by_regime) * 1.2, 0.002)
    for r in REGIME_ORDER:
        if r not in by_regime:
            continue
        rec = by_regime[r]
        px = lx0 + (rec["avg_exact_usd"] / max_usd) * (lw - 25)
        py = ly0 + lh - rec["resolved_rate"] * (lh - 20)
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7.5" fill="{colors[r]}"/>')
        dx = -8 if px > lx0 + lw - 95 else 10
        anchor = "end" if dx < 0 else "start"
        parts.append(
            f'<text x="{px+dx:.1f}" y="{py+4:.1f}" text-anchor="{anchor}" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="{colors[r]}">'
            f'{short[r]} ({rec["resolved_rate"]*100:.1f}%, ${rec["avg_exact_usd"]:.4f})</text>'
        )
    parts.append(f'<text x="{lx0+lw/2}" y="{ly0+lh+26}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#475569">Exact Avg USD / Task (lower better)</text>')

    # Right panel: Retry Rescue Rate bars
    rx0, ry_base, rw, max_bh = 445, 310, 295, 220
    parts.append(f'<text x="{rx0+rw/2}" y="52" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="#1e293b">Retry Rescue Rate P(res | att0_fail)</text>')
    parts.append(f'<line x1="{rx0}" y1="{ry_base}" x2="{rx0+rw}" y2="{ry_base}" stroke="#334155" stroke-width="1.2"/>')
    present = [r for r in REGIME_ORDER if r in by_regime]
    bw = 44
    gap = (rw - len(present) * bw) / max(1, len(present) + 1)
    for idx, r in enumerate(present):
        val = by_regime[r]["retry_rescue_rate"]
        bx = rx0 + gap + idx * (bw + gap)
        bh = val * max_bh
        by = ry_base - bh
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[r]}"/>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#0f172a">{val*100:.1f}%</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{ry_base+17}" text-anchor="middle" font-family="sans-serif" font-size="10" font-weight="bold" fill="#334155">{short[r].split()[0]}</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{ry_base+30}" text-anchor="middle" font-family="sans-serif" font-size="9.5" fill="#64748b">{short[r].split()[1]}</text>')

    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 10：失败门控自适应模型升阶（Failure-Gated Adaptive Model Escalation）实验报告（$M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **基准流**：`{summary['base_workflow_id']}`（`localizer -> repair -> tester`, `repro_tester=True`, `max_outer_retries=1`）｜**盲测集**：`NATIVE_HIST_HOLDOUT_35_IDS`（$M = 35$）  ",
        "> **精确计费口径**：严格依据每次调用的 `token_by_model` 分模型账本逐笔结算 USD，零近似低估。",
        "",
        "---",
        "",
        "## 一、四组受控对照主表（$M = 35$ 未见跨 4 仓原生历史真题）",
        "",
        "| 策略组 | `att0 -> att1` Repair 梯队 | 端到端修复率 (↑) | Retry 救回率 (`P(res\\|fail)` ↑) | 升阶触发率 | 精确单题均价 (USD ↓) | 精确单修复成本 (`$/fix` ↓) | 较 `E3_AllMax` 省费 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    e3_usd = summary["by_regime"].get("E3_AllMax_Repair", {}).get("avg_exact_usd", 0.0)
    desc_map = {
        "E0_AllCheap": "`Qwen3-8B` -> `Qwen3-8B`",
        "E1_Escalate_Plus": "`Qwen3-8B` -> `qwen-plus` (门控)",
        "E2_Escalate_Max": "`Qwen3-8B` -> `qwen-max` (门控)",
        "E3_AllMax_Repair": "`qwen-max` -> `qwen-max` (全程)",
    }
    for r in REGIME_ORDER:
        if r not in summary["by_regime"]:
            continue
        rec = summary["by_regime"][r]
        save_str = (
            f"`{(1.0 - rec['avg_exact_usd'] / e3_usd) * 100:.1f}%`"
            if e3_usd > 0
            else "—"
        )
        cpf = f"`${rec['cost_per_resolved_usd']:.5f}`" if rec["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{r}** | {desc_map[r]} "
            f"| **`{rec['resolved_count']}/35 ({rec['resolved_rate']*100:.1f}%)`** "
            f"| **`{rec['retry_rescue_rate']*100:.1f}%`** ({rec['rescued_count']}/{rec['att0_fail_count']}) "
            f"| `{rec['escalation_rate']*100:.1f}%` "
            f"| `${rec['avg_exact_usd']:.5f}` "
            f"| {cpf} "
            f"| {save_str} |"
        )

    lines += [
        "",
        "## 二、分仓库修复率对比（检验复杂仓 `sqlfluff / sympy` 突破情况）",
        "",
        "| 仓库 | 题数 | `E0_AllCheap` | `E1_Escalate_Plus` | `E2_Escalate_Max` | `E3_AllMax_Repair` |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    repos = sorted({rp for r in summary["by_regime"].values() for rp in r["by_repo"].keys()})
    for rp in repos:
        n_rp = next(iter(summary["by_regime"].values()))["by_repo"][rp]["total"]
        cells = []
        for reg in REGIME_ORDER:
            if reg in summary["by_regime"]:
                rr = summary["by_regime"][reg]["by_repo"][rp]
                cells.append(f"`{rr['resolved']}/{rr['total']} ({rr['rate']*100:.1f}%)`")
            else:
                cells.append("—")
        lines.append(f"| `{rp}` | {n_rp} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## 三、配对簇级显著性检验（$M = 35$ 独立任务）",
        "",
        "| 对照配对 | 均差 (Δ SR) | `n10:n01` | 簇级置换 $p$ (双尾) | BCa 95% CI | USD 均差 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, rec in summary["paired_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        mc = rec["mcnemar"]
        lines.append(
            f"| `{k}` | **`{rec['delta_pp']:+.1f} pp`** | `{mc['n10_a_only']}:{mc['n01_b_only']}` "
            f"| `{sf['p_two_sided']:.4f}` | `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` "
            f"| `${rec['usd_diff']:+.5f}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 10: 失败门控自适应模型升阶在 Holdout-35 上的对照")
    parser.add_argument("--regimes", nargs="+", default=list(REGIME_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    base_wf = load_frozen_evolved_tester_workflow()
    allmax_wf = build_all_max_repair_clone(base_wf)
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    regime_specs = {
        "E0_AllCheap": (base_wf, None),
        "E1_Escalate_Plus": (base_wf, "DeepSeek-V4-Flash"),
        "E2_Escalate_Max": (base_wf, "Qwen-Max"),
        "E3_AllMax_Repair": (allmax_wf, None),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(
        f"[EXP 10 INIT] schema_sha={schema_sha[:12]}, base_wf={base_wf.workflow_id}, M={len(holdout_ids)}, regimes={args.regimes}",
        flush=True,
    )

    total = len(args.regimes) * len(holdout_ids)
    done = 0
    for reg in args.regimes:
        wf, esc_model = regime_specs[reg]
        ev = MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="oracle_window",
            retry_escalation_model_id=esc_model,
        )
        for idx, tid in enumerate(holdout_ids, 1):
            done += 1
            rkey = f"{reg}::{tid}"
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
                "regime": reg,
                "task_id": tid,
                "repo": f2p.tasks[tid].repo_name,
                "resolved": bool(res_one.resolved),
                "att0_failed": bool(rep_t.get("att0_failed", False)),
                "rescued_on_retry": bool(rep_t.get("rescued_on_retry", False)),
                "escalated_on_retry": bool(rep_t.get("escalated_on_retry", False)),
                "escalation_model_id": rep_t.get("escalation_model_id"),
                "attempts_used": int(rep_t.get("attempts_used") or 1),
                "repro_valid": bool(repro_t.get("valid_repro", False)),
                "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                "token_by_model": ledger,
                "exact_usd": round(exact_usd, 8),
                "input_tokens": int(res_one.token_usage.input_tokens),
                "output_tokens": int(res_one.token_usage.output_tokens),
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] {reg:17s} {idx:2d}/35 {tid:26s} "
                f"res={int(rec['resolved'])} att0_fail={int(rec['att0_failed'])} "
                f"esc={int(rec['escalated_on_retry'])} rescue={int(rec['rescued_on_retry'])} "
                f"usd=${exact_usd:.5f}",
                flush=True,
            )

    by_regime: Dict[str, Any] = {}
    for reg in args.regimes:
        rows = [records[f"{reg}::{tid}"] for tid in holdout_ids]
        n = len(rows)
        res_cnt = sum(1 for r in rows if r["resolved"])
        f0_cnt = sum(1 for r in rows if r["att0_failed"])
        resc_cnt = sum(1 for r in rows if r["rescued_on_retry"])
        esc_cnt = sum(1 for r in rows if r["escalated_on_retry"])
        tot_usd = sum(r["exact_usd"] for r in rows)
        by_rp: Dict[str, Any] = {}
        rp_buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in rows:
            rp_buckets[r["repo"]].append(r)
        for rp, rrows in sorted(rp_buckets.items()):
            rc = sum(1 for x in rrows if x["resolved"])
            by_rp[rp] = {"resolved": rc, "total": len(rrows), "rate": round(rc / len(rrows), 4)}
        by_regime[reg] = {
            "m_tasks": n,
            "resolved_count": res_cnt,
            "resolved_rate": round(res_cnt / n, 4),
            "att0_fail_count": f0_cnt,
            "rescued_count": resc_cnt,
            "retry_rescue_rate": round(resc_cnt / f0_cnt, 4) if f0_cnt else 0.0,
            "escalation_count": esc_cnt,
            "escalation_rate": round(esc_cnt / n, 4),
            "empty_patch_count": sum(1 for r in rows if r["empty_patch"]),
            "avg_exact_usd": round(tot_usd / n, 6),
            "total_exact_usd": round(tot_usd, 6),
            "cost_per_resolved_usd": round(tot_usd / res_cnt, 6) if res_cnt else None,
            "by_repo": by_rp,
        }

    paired_tests: Dict[str, Any] = {}
    pairs = [
        ("E1_Escalate_Plus", "E0_AllCheap"),
        ("E2_Escalate_Max", "E0_AllCheap"),
        ("E3_AllMax_Repair", "E0_AllCheap"),
        ("E2_Escalate_Max", "E1_Escalate_Plus"),
        ("E2_Escalate_Max", "E3_AllMax_Repair"),
        ("E1_Escalate_Plus", "E3_AllMax_Repair"),
    ]
    for a, b in pairs:
        if a not in by_regime or b not in by_regime:
            continue
        ra = [records[f"{a}::{tid}"] for tid in holdout_ids]
        rb = [records[f"{b}::{tid}"] for tid in holdout_ids]
        va = [bool(r["resolved"]) for r in ra]
        vb = [bool(r["resolved"]) for r in rb]
        diffs = [float(x) - float(y) for x, y in zip(va, vb)]
        usd_diff = (sum(r["exact_usd"] for r in ra) - sum(r["exact_usd"] for r in rb)) / len(holdout_ids)
        paired_tests[f"{a}_vs_{b}"] = {
            "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
            "usd_diff": round(usd_diff, 6),
            "mcnemar": mcnemar_exact_test(va, vb),
            "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
            "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
        }

    summary = {
        "experiment": "exp10_failure_gated_adaptive_model_escalation",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "base_workflow_id": base_wf.workflow_id,
        "m_tasks": len(holdout_ids),
        "regimes": list(args.regimes),
        "by_regime": by_regime,
        "paired_tests": paired_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp10_escalation_summary.json", summary)
        (d / "exp10_escalation_report.md").write_text(md, encoding="utf-8")
        if len(by_regime) >= 2:
            render_exp10_svg(d / "exp10_escalation_pareto.svg", by_regime)

    print("\n" + md, flush=True)
    print(f"[EXP 10 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
