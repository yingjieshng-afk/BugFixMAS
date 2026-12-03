#!/usr/bin/env python3
"""Exp 13：三阶渐进失败门控级联升阶（Progressive 3-Tier Cascade + Non-Destructive Repro Guard, M = 35）。

科学动机（承接 Exp 10 异构互补 + Exp 11 超加性协同 48.6%）：
- Exp 11 在 `max_outer_retries = 1` 下证实「非破坏性复现守卫 × 失败门控 `qwen-plus` 升阶」创下 `17/35 (48.6%) @ $0.00143` 新高。
- 本实验进一步测试 `max_outer_retries = 2`（三轮机会）配合 **三阶渐进升阶阶梯** 与 **非破坏性守卫**：
  1. `C0_Cheap3Round_ND`   : `att0=flash -> att1=flash -> att2=flash` + ND Repro Guard（纯增多重试轮数对照）
  2. `C1_Plus3Round_ND`    : `att0=flash -> att1=qwen-plus -> att2=qwen-plus` + ND Repro Guard（两梯队三轮对照）
  3. `C2_Cascade3_ND`      : `att0=flash -> att1=qwen-plus -> att2=qwen-max` + ND Repro Guard（完整三阶渐进级联！）
  严格验证：多给 1 轮重试并按需逐阶升入旗舰模型（同时由非破坏性守卫兜底防覆写/防预算截断），能否在 `NATIVE_HIST_HOLDOUT_35_IDS`
  上突破 **`50%+`** 闭卷修复率且依然大幅便宜于全程旗舰 `E3_AllMax_Repair` (`$0.00582`)！

物理隔离：仅读写 `outputs/exp13_progressive_cascade/` 与 `docs/results/exp13_progressive_cascade/`。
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
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evolution.metrics import mcnemar_exact_test
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "exp13_progressive_cascade"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp13_progressive_cascade"
PARTIAL_FILE = OUT_DIR / "exp13_cascade_partial.json"
EXP10_PARTIAL = PROJECT_ROOT / "outputs" / "exp10_failure_gated_escalation" / "exp10_escalation_partial.json"
EXP11_PARTIAL = PROJECT_ROOT / "outputs" / "exp11_non_destructive_repro_guard" / "exp11_nd_repro_partial.json"

ARM_ORDER = (
    "C0_Cheap3Round_ND",
    "C1_Plus3Round_ND",
    "C2_Cascade3_ND",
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


def clone_with_retries(base_wf: WorkflowConfig, max_outer_retries: int) -> WorkflowConfig:
    data = base_wf.model_dump(mode="json")
    data["workflow_id"] = f"{base_wf.workflow_id}__r{max_outer_retries}"
    data["feedback_policy"]["max_outer_retries"] = int(max_outer_retries)
    return WorkflowConfig.model_validate(data)


def render_exp13_svg(out_path: Path, all_arms: Mapping[str, Any]) -> None:
    w, h = 780, 380
    order = ["E0_AllCheap_2R", "H_ND_EscPlus_2R", "C0_Cheap3Round_ND", "C1_Plus3Round_ND", "C2_Cascade3_ND", "E3_AllMax_2R"]
    colors = {
        "E0_AllCheap_2R": "#94a3b8",
        "H_ND_EscPlus_2R": "#0284c7",
        "C0_Cheap3Round_ND": "#64748b",
        "C1_Plus3Round_ND": "#0d9488",
        "C2_Cascade3_ND": "#0f766e",
        "E3_AllMax_2R": "#dc2626",
    }
    short = {
        "E0_AllCheap_2R": "E0(2R)",
        "H_ND_EscPlus_2R": "ND+Plus(2R)",
        "C0_Cheap3Round_ND": "C0:3R Cheap",
        "C1_Plus3Round_ND": "C1:3R Plus",
        "C2_Cascade3_ND": "C2:Cascade3",
        "E3_AllMax_2R": "E3:AllMax",
    }
    present = [k for k in order if k in all_arms]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 13: Progressive 3-Tier Cascade + Non-Destructive Repro Guard (M=35)</text>',
    ]
    x0, y_base, pw, max_bh = 50, 305, 680, 220
    parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
    bw = 74
    gap = (pw - len(present) * bw) / max(1, len(present) + 1)
    for idx, k in enumerate(present):
        rec = all_arms[k]
        val = rec["resolved_rate"]
        bx = x0 + gap + idx * (bw + gap)
        bh = val * max_bh
        by = y_base - bh
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[k]}"/>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#0f172a">{val*100:.1f}% ({rec["resolved_count"]}/35)</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10" font-weight="bold" fill="#1e293b">{short[k]}</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+32}" text-anchor="middle" font-family="sans-serif" font-size="9.5" fill="#475569">${rec["avg_exact_usd"]:.4f}/task</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 13：三阶渐进失败门控级联升阶（Progressive 3-Tier Cascade + ND Guard）报告（$M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **工作流**：`{summary['workflow_id']}`（`max_outer_retries = 2`，`non_destructive_repro_guard = True`，逐调用精确分模型账本计费）",
        "",
        "---",
        "",
        "## 一、全谱系对比总表（$M = 35$ 未见跨 4 仓原生历史真题）",
        "",
        "| 策略组 | 重试阶梯 (`att0 -> att1 -> att2`) | **端到端修复率** (↑) | `compile_fail` | `empty_patch` | 守卫回退数 | 预算早停数 | 精确单题均价 (USD) | 单修复成本 (`$/fix`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    desc = {
        "E0_AllCheap_2R": "`flash -> flash` (Exp 10)",
        "H_ND_EscPlus_2R": "`flash -> plus` + ND (Exp 11)",
        "C0_Cheap3Round_ND": "`flash -> flash -> flash` + ND",
        "C1_Plus3Round_ND": "`flash -> plus -> plus` + ND",
        "C2_Cascade3_ND": "`flash -> plus -> max` + ND",
        "E3_AllMax_2R": "`max -> max` (Exp 10)",
    }
    for k in ("E0_AllCheap_2R", "H_ND_EscPlus_2R", *ARM_ORDER, "E3_AllMax_2R"):
        if k not in summary["all_arms"]:
            continue
        r = summary["all_arms"][k]
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r.get("cost_per_resolved_usd") is not None else "—"
        lines.append(
            f"| **{k}** | {desc[k]} "
            f"| **`{r['resolved_count']}/35 ({r['resolved_rate']*100:.1f}%)`** "
            f"| `{r.get('compile_fail_count', 0)}` | `{r.get('empty_patch_count', 0)}` "
            f"| `{r.get('rollback_count', 0)}` | `{r.get('budget_early_stop_count', 0)}` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、配对簇级显著性检验（$M = 35$ 独立任务）",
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
            f"| **`{sf['p_two_sided']:.4f}`** | `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` "
            f"| `${rec['usd_diff']:+.5f}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 13: 三阶渐进失败门控级联升阶 + 非破坏性守卫 (M=35)")
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    base_wf = load_frozen_evolved_tester_workflow()
    wf_r2 = clone_with_retries(base_wf, max_outer_retries=2)
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_schedules = {
        "C0_Cheap3Round_ND": None,
        "C1_Plus3Round_ND": ("DeepSeek-V4-Flash", "DeepSeek-V4-Flash"),
        "C2_Cascade3_ND": ("DeepSeek-V4-Flash", "Qwen-Max"),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(f"[EXP 13 INIT] schema_sha={schema_sha[:12]}, wf={wf_r2.workflow_id}, M={len(holdout_ids)}, arms={args.arms}", flush=True)

    total = len(args.arms) * len(holdout_ids)
    done = 0
    for arm in args.arms:
        sched = arm_schedules[arm]
        ev = MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="oracle_window",
            retry_escalation_schedule=sched,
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
                res_list = ev.evaluate(wf_r2, [tid])
                res_one = res_list[0]
                has_err = (not res_one.resolved) and any(
                    e.category == "error" for e in (res_one.failure_evidence or [])
                )
                if not has_err:
                    break
                if net_try < 2:
                    time.sleep(6.0 * (net_try + 1))
            assert res_one is not None
            tel_key = f"{wf_r2.workflow_id}::{tid}"
            rtel = dict(ev.repair_telemetry.get(tel_key) or {})
            ledger = dict(rtel.get("token_by_model") or {})
            exact_usd = compute_exact_ledger_usd(ledger)
            ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
            rec = {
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
                "escalation_model_id": rtel.get("escalation_model_id"),
                "exact_usd": round(exact_usd, 8),
                "token_by_model": ledger,
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] {arm:19s} {idx:2d}/35 {tid:26s} "
                f"res={int(rec['resolved'])} att={rec['attempts_used']} tier={rec['best_patch_tier']} "
                f"rb={int(rec['repro_guard_rollback'])} cf={int(rec['compile_failed'])} usd=${exact_usd:.5f}",
                flush=True,
            )

    all_arms: Dict[str, Any] = {}
    vec_map: Dict[str, List[bool]] = {}
    usd_map: Dict[str, List[float]] = {}

    if EXP10_PARTIAL.exists():
        e10 = json.loads(EXP10_PARTIAL.read_text(encoding="utf-8")).get("records", {})
        for src_r, dst_k in (("E0_AllCheap", "E0_AllCheap_2R"), ("E3_AllMax_Repair", "E3_AllMax_2R")):
            rows = [e10[f"{src_r}::{tid}"] for tid in holdout_ids]
            rc = sum(1 for r in rows if r["resolved"])
            tot = sum(r["exact_usd"] for r in rows)
            all_arms[dst_k] = {
                "resolved_count": rc,
                "resolved_rate": round(rc / len(rows), 4),
                "empty_patch_count": sum(1 for r in rows if r["empty_patch"]),
                "compile_fail_count": 0,
                "rollback_count": 0,
                "budget_early_stop_count": 0,
                "avg_exact_usd": round(tot / len(rows), 6),
                "cost_per_resolved_usd": round(tot / rc, 6) if rc else None,
            }
            vec_map[dst_k] = [bool(r["resolved"]) for r in rows]
            usd_map[dst_k] = [float(r["exact_usd"]) for r in rows]

    if EXP11_PARTIAL.exists():
        e11 = json.loads(EXP11_PARTIAL.read_text(encoding="utf-8")).get("records", {})
        rows = [e11[f"Group_H_ND_Repro_EscPlus::{tid}"] for tid in holdout_ids]
        rc = sum(1 for r in rows if r["resolved"])
        tot = sum(r["exact_usd"] for r in rows)
        all_arms["H_ND_EscPlus_2R"] = {
            "resolved_count": rc,
            "resolved_rate": round(rc / len(rows), 4),
            "empty_patch_count": sum(1 for r in rows if r["empty_patch"]),
            "compile_fail_count": sum(1 for r in rows if r["compile_failed"]),
            "rollback_count": sum(1 for r in rows if r["repro_guard_rollback"]),
            "budget_early_stop_count": sum(1 for r in rows if r["budget_early_stopped"]),
            "avg_exact_usd": round(tot / len(rows), 6),
            "cost_per_resolved_usd": round(tot / rc, 6) if rc else None,
        }
        vec_map["H_ND_EscPlus_2R"] = [bool(r["resolved"]) for r in rows]
        usd_map["H_ND_EscPlus_2R"] = [float(r["exact_usd"]) for r in rows]

    for arm in args.arms:
        rows = [records[f"{arm}::{tid}"] for tid in holdout_ids]
        rc = sum(1 for r in rows if r["resolved"])
        tot = sum(r["exact_usd"] for r in rows)
        by_rp = {}
        buckets = defaultdict(list)
        for r in rows:
            buckets[r["repo"]].append(r)
        for rp, rrows in sorted(buckets.items()):
            by_rp[rp] = {
                "resolved": sum(1 for x in rrows if x["resolved"]),
                "total": len(rrows),
                "rate": round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4),
            }
        all_arms[arm] = {
            "resolved_count": rc,
            "resolved_rate": round(rc / len(rows), 4),
            "compile_fail_count": sum(1 for r in rows if r["compile_failed"]),
            "empty_patch_count": sum(1 for r in rows if r["empty_patch"]),
            "rollback_count": sum(1 for r in rows if r["repro_guard_rollback"]),
            "budget_early_stop_count": sum(1 for r in rows if r["budget_early_stopped"]),
            "avg_exact_usd": round(tot / len(rows), 6),
            "cost_per_resolved_usd": round(tot / rc, 6) if rc else None,
            "by_repo": by_rp,
        }
        vec_map[arm] = [bool(r["resolved"]) for r in rows]
        usd_map[arm] = [float(r["exact_usd"]) for r in rows]

    paired_tests: Dict[str, Any] = {}
    for a in ("C2_Cascade3_ND", "C1_Plus3Round_ND", "H_ND_EscPlus_2R"):
        if a not in vec_map:
            continue
        for b in ("E0_AllCheap_2R", "C0_Cheap3Round_ND", "E3_AllMax_2R", "H_ND_EscPlus_2R"):
            if a == b or b not in vec_map:
                continue
            va, vb = vec_map[a], vec_map[b]
            diffs = [float(x) - float(y) for x, y in zip(va, vb)]
            udiff = (sum(usd_map[a]) - sum(usd_map[b])) / len(holdout_ids)
            paired_tests[f"{a}_vs_{b}"] = {
                "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
                "usd_diff": round(udiff, 6),
                "mcnemar": mcnemar_exact_test(va, vb),
                "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
                "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
            }

    summary = {
        "experiment": "exp13_progressive_3tier_cascade",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf_r2.workflow_id,
        "m_tasks": len(holdout_ids),
        "arms": list(args.arms),
        "all_arms": all_arms,
        "paired_tests": paired_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp13_cascade_summary.json", summary)
        (d / "exp13_cascade_report.md").write_text(md, encoding="utf-8")
        render_exp13_svg(d / "exp13_cascade_comparison.svg", all_arms)

    print("\n" + md, flush=True)
    print(f"[EXP 13 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
