#!/usr/bin/env python3
"""Exp 12：全栈零先验端到端联合消融（Zero-Prior `repo_search` + 非破坏性复现守卫 + 失败门控自适应升阶, M = 35）。

动机（承接 Exp 9C-Scale35 + Exp 10 + Exp 11）：
- Exp 9C-Scale35 证明 `Group H` 在零先验全仓多跳检索下已实现 `35/35 (100.0%)` Top-1 文件命中，但端到端盲修率为 `34.3% (12/35)`，
  其中失分日志暴露了廉价模型在 `att=1` 陷入相同 `OLD==NEW` 空改写死循环以及过严复现覆写问题。
- 本实验在 **完全零先验（`localization_mode="repo_search"`）** 条件下，于 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35）增量叠加：
  1. `Z1_ND_Guard`         : `wf_minimal_2stage__g0021` + `repo_search` + 非破坏性复现守卫
  2. `Z2_ND_Guard_EscPlus` : + 失败门控升阶 `qwen-plus`（仅 `att >= 1` 触发）
  3. `Z3_ND_Guard_EscMax`  : + 失败门控升阶 `qwen-max`（仅 `att >= 1` 触发）
  并与只读加载的 Exp 9C-Scale35 零先验基线（`Group_A_KeywordGrep` `17.1%`、`Group_H_Base` `34.3%`）执行逐题簇级配对检验。

物理隔离铁律：仅读写 `outputs/exp12_e2e_zero_prior_fullstack/` 与 `docs/results/exp12_e2e_zero_prior_fullstack/`。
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

OUT_DIR = PROJECT_ROOT / "outputs" / "exp12_e2e_zero_prior_fullstack"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp12_e2e_zero_prior_fullstack"
PARTIAL_FILE = OUT_DIR / "exp12_fullstack_partial.json"
EXP9C_PARTIAL = PROJECT_ROOT / "outputs" / "exp9c_scale35_reposearch" / "exp9c_scale35_partial.json"

ARM_ORDER = (
    "Z1_ND_Guard",
    "Z2_ND_Guard_EscPlus",
    "Z3_ND_Guard_EscMax",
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


def render_exp12_svg(out_path: Path, all_arms: Mapping[str, Any]) -> None:
    w, h = 780, 380
    order = ["Group_A_KeywordGrep", "Group_H_ZeroPrior_Base", "Z1_ND_Guard", "Z2_ND_Guard_EscPlus", "Z3_ND_Guard_EscMax"]
    colors = {
        "Group_A_KeywordGrep": "#94a3b8",
        "Group_H_ZeroPrior_Base": "#64748b",
        "Z1_ND_Guard": "#0284c7",
        "Z2_ND_Guard_EscPlus": "#0f766e",
        "Z3_ND_Guard_EscMax": "#7c3aed",
    }
    short = {
        "Group_A_KeywordGrep": "A:Grep",
        "Group_H_ZeroPrior_Base": "H:Base",
        "Z1_ND_Guard": "Z1:ND",
        "Z2_ND_Guard_EscPlus": "Z2:ND+Plus",
        "Z3_ND_Guard_EscMax": "Z3:ND+Max",
    }
    present = [k for k in order if k in all_arms]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 12: Full-Stack Zero-Prior End-to-End Repair on Native Holdout-35 (M=35)</text>',
    ]
    x0, y_base, pw, max_bh = 65, 305, 650, 220
    parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
    bw = 74
    gap = (pw - len(present) * bw) / max(1, len(present) + 1)
    for idx, k in enumerate(present):
        rec = all_arms[k]
        val = rec["resolved_rate"]
        bx = x0 + gap + idx * (bw + gap)
        bh = val * max_bh
        by = y_base - bh
        parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="5" fill="{colors[k]}"/>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="bold" fill="#0f172a">{val*100:.1f}% ({rec["resolved_count"]}/35)</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#1e293b">{short[k]}</text>')
        parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+33}" text-anchor="middle" font-family="sans-serif" font-size="9.5" fill="#475569">Top1 {rec["top1_rate"]*100:.0f}% | ${rec["avg_exact_usd"]:.4f}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 12：全栈零先验端到端盲修联合消融报告（`repo_search` + 非破坏性复现守卫 + 失败门控升阶，$M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **零先验协议**：`localization_mode=\"repo_search\"`（零目标文件提示、零锚点提示、零隐藏测试泄漏）",
        "",
        "---",
        "",
        "## 一、全栈零先验消融阶梯总表（$M = 35$ 未见跨 4 仓原生历史真题）",
        "",
        "| 实验组 | Top-1 定位率 | **端到端盲修率** (↑) | `empty_patch` (↓) | `compile_fail` | 回退保护数 | 升阶触发率 | 精确单题均价 (USD) | 单修复成本 (`$/fix`) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    order = ["Group_A_KeywordGrep", "Group_H_ZeroPrior_Base", *ARM_ORDER]
    for k in order:
        if k not in summary["all_arms"]:
            continue
        r = summary["all_arms"][k]
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r.get("cost_per_resolved_usd") is not None else "—"
        lines.append(
            f"| **{k}** | `{r['top1_rate']*100:.1f}%` "
            f"| **`{r['resolved_count']}/35 ({r['resolved_rate']*100:.1f}%)`** "
            f"| `{r['empty_patch_count']}` ({r['empty_patch_rate']*100:.1f}%) "
            f"| `{r.get('compile_fail_count', 0)}` "
            f"| `{r.get('rollback_count', 0)}` "
            f"| `{r.get('escalation_rate', 0.0)*100:.1f}%` "
            f"| `${r['avg_exact_usd']:.5f}` | {cpf} |"
        )

    lines += [
        "",
        "## 二、配对簇级显著性检验（$M = 35$ 独立任务）",
        "",
        "| 对照配对 | 均差 (Δ SR) | `n10:n01` | 簇级置换 $p$ (双尾) | BCa 95% CI |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for k, rec in summary["paired_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        mc = rec["mcnemar"]
        lines.append(
            f"| `{k}` | **`{rec['delta_pp']:+.1f} pp`** | `{mc['n10_a_only']}:{mc['n01_b_only']}` "
            f"| **`{sf['p_two_sided']:.4f}`** | `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 12: 全栈零先验端到端盲修联合消融 (M=35)")
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf = load_frozen_evolved_tester_workflow()
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    arm_specs = {
        "Z1_ND_Guard": None,
        "Z2_ND_Guard_EscPlus": "DeepSeek-V4-Flash",
        "Z3_ND_Guard_EscMax": "Qwen-Max",
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(f"[EXP 12 INIT] schema_sha={schema_sha[:12]}, wf={wf.workflow_id}, M={len(holdout_ids)}, arms={args.arms}", flush=True)

    total = len(args.arms) * len(holdout_ids)
    done = 0
    for arm in args.arms:
        esc_model = arm_specs[arm]
        ev = MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=HETERO_MODEL_MAP,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="repo_search",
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
            ltel = dict(ev.localization_telemetry.get(tel_key) or {})
            rtel = dict(ev.repair_telemetry.get(tel_key) or {})
            ledger = dict(rtel.get("token_by_model") or {})
            exact_usd = compute_exact_ledger_usd(ledger)
            ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
            rec = {
                "arm": arm,
                "task_id": tid,
                "repo": f2p.tasks[tid].repo_name,
                "top1_hit": bool(ltel.get("top1_hit", False)),
                "top2_hit": bool(ltel.get("top2_hit", False)),
                "resolved": bool(res_one.resolved),
                "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                "escalated_on_retry": bool(rtel.get("escalated_on_retry", False)),
                "exact_usd": round(exact_usd, 8),
                "token_by_model": ledger,
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] {arm:20s} {idx:2d}/35 {tid:26s} "
                f"top1={int(rec['top1_hit'])} res={int(rec['resolved'])} empty={int(rec['empty_patch'])} "
                f"rb={int(rec['repro_guard_rollback'])} esc={int(rec['escalated_on_retry'])} usd=${exact_usd:.5f}",
                flush=True,
            )

    all_arms: Dict[str, Any] = {}
    vec_map: Dict[str, List[bool]] = {}

    if EXP9C_PARTIAL.exists():
        e9c = json.loads(EXP9C_PARTIAL.read_text(encoding="utf-8")).get("records", {})
        for src_g, dst_k in (
            ("Group_A_KeywordGrep", "Group_A_KeywordGrep"),
            ("Group_H_Evolved_ReAct_Repro", "Group_H_ZeroPrior_Base"),
        ):
            rows = [e9c[f"{src_g}::{tid}"] for tid in holdout_ids]
            n = len(rows)
            rc = sum(1 for r in rows if r["resolved"])
            t1 = sum(1 for r in rows if r["top1_hit"])
            emp = sum(1 for r in rows if r["empty_patch"])
            tot_usd = sum(r["exact_usd"] for r in rows)
            all_arms[dst_k] = {
                "top1_rate": round(t1 / n, 4),
                "resolved_count": rc,
                "resolved_rate": round(rc / n, 4),
                "empty_patch_count": emp,
                "empty_patch_rate": round(emp / n, 4),
                "compile_fail_count": 0,
                "rollback_count": 0,
                "escalation_rate": 0.0,
                "avg_exact_usd": round(tot_usd / n, 6),
                "cost_per_resolved_usd": round(tot_usd / rc, 6) if rc else None,
            }
            vec_map[dst_k] = [bool(r["resolved"]) for r in rows]

    for arm in args.arms:
        rows = [records[f"{arm}::{tid}"] for tid in holdout_ids]
        n = len(rows)
        rc = sum(1 for r in rows if r["resolved"])
        t1 = sum(1 for r in rows if r["top1_hit"])
        emp = sum(1 for r in rows if r["empty_patch"])
        tot_usd = sum(r["exact_usd"] for r in rows)
        all_arms[arm] = {
            "top1_rate": round(t1 / n, 4),
            "resolved_count": rc,
            "resolved_rate": round(rc / n, 4),
            "empty_patch_count": emp,
            "empty_patch_rate": round(emp / n, 4),
            "compile_fail_count": sum(1 for r in rows if r["compile_failed"]),
            "rollback_count": sum(1 for r in rows if r["repro_guard_rollback"]),
            "escalation_rate": round(sum(1 for r in rows if r["escalated_on_retry"]) / n, 4),
            "avg_exact_usd": round(tot_usd / n, 6),
            "cost_per_resolved_usd": round(tot_usd / rc, 6) if rc else None,
        }
        vec_map[arm] = [bool(r["resolved"]) for r in rows]

    paired_tests: Dict[str, Any] = {}
    for a in args.arms:
        for b in ("Group_A_KeywordGrep", "Group_H_ZeroPrior_Base", "Z1_ND_Guard"):
            if a == b or b not in vec_map:
                continue
            va, vb = vec_map[a], vec_map[b]
            diffs = [float(x) - float(y) for x, y in zip(va, vb)]
            paired_tests[f"{a}_vs_{b}"] = {
                "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
                "mcnemar": mcnemar_exact_test(va, vb),
                "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
                "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
            }

    summary = {
        "experiment": "exp12_e2e_zero_prior_fullstack",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf.workflow_id,
        "m_tasks": len(holdout_ids),
        "arms": list(args.arms),
        "all_arms": all_arms,
        "paired_tests": paired_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp12_fullstack_summary.json", summary)
        (d / "exp12_fullstack_report.md").write_text(md, encoding="utf-8")
        render_exp12_svg(d / "exp12_fullstack_comparison.svg", all_arms)

    print("\n" + md, flush=True)
    print(f"[EXP 12 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
