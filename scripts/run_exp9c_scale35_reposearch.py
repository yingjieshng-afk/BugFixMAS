#!/usr/bin/env python3
"""Exp 9C-Scale35：零先验全仓多跳检索（localization_mode="repo_search" v2）在扩容 Native Holdout-35 (M = 35) 上的闭卷盲测对照。

动机：
- Phase 9 原 Exp 9C v2 仅在 M=15 上验证了零先验盲测（Group H 46.7% vs Group A 20.0%），簇样本量偏小。
- 本实验在完全屏蔽 `target_relpath` 与 `anchor_hint` 且启用隐藏测试拒绝名单的 `repo_search` 模式下，
  于 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35）对比三组零先验代表流（3 × 35 = 105 题次）：
  1. `Group_A_KeywordGrep`        : 单智能体关键词 grep 基线（`wf_single_agent`）
  2. `Group_B2_Minimal2Stage`     : 静态 2 阶段 ReAct（`wf_minimal_2stage`）
  3. `Group_H_Evolved_ReAct_Repro`: 进化 3 节点 ReAct + `repro_tester`（`wf_minimal_2stage__g0021`）

物理隔离铁律：
- 仅读写 `outputs/exp9c_scale35_reposearch/` 与 `docs/results/exp9c_scale35_reposearch/`，绝不触碰 `outputs/phase5_eval_cache.json`！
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
from scripts.run_phase5_experiments import HETERO_MODEL_MAP, build_single_agent_workflow
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evolution.engine import DEFAULT_MODEL_PRICING_USD_PER_1M, load_seed_workflows
from src.evolution.metrics import mcnemar_exact_test
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "exp9c_scale35_reposearch"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp9c_scale35_reposearch"
PARTIAL_FILE = OUT_DIR / "exp9c_scale35_partial.json"

GROUP_ORDER = (
    "Group_A_KeywordGrep",
    "Group_B2_Minimal2Stage",
    "Group_H_Evolved_ReAct_Repro",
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


def build_groups() -> Dict[str, WorkflowConfig]:
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    return {
        "Group_A_KeywordGrep": build_single_agent_workflow(),
        "Group_B2_Minimal2Stage": yaml_seeds["wf_minimal_2stage"],
        "Group_H_Evolved_ReAct_Repro": load_frozen_evolved_tester_workflow(),
    }


def render_exp9c_scale35_svg(out_path: Path, by_group: Mapping[str, Any]) -> None:
    w, h = 760, 370
    colors = {
        "Group_A_KeywordGrep": "#64748b",
        "Group_B2_Minimal2Stage": "#0284c7",
        "Group_H_Evolved_ReAct_Repro": "#0f766e",
    }
    short = {
        "Group_A_KeywordGrep": "Group A",
        "Group_B2_Minimal2Stage": "Group B-2",
        "Group_H_Evolved_ReAct_Repro": "Group H",
    }
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="26" text-anchor="middle" font-family="sans-serif" font-size="14.5" font-weight="bold" fill="#0f172a">Exp 9C-Scale35: Zero-Prior Full-Repo Search &amp; Blind Repair on Native Holdout-35 (M=35)</text>',
    ]
    panels = [
        ("Top-1 Localization Rate %", "top1_rate", 60, 200),
        ("End-to-End Blind Resolved %", "resolved_rate", 285, 200),
        ("Empty Patch Rate % (lower better)", "empty_patch_rate", 510, 200),
    ]
    present = [g for g in GROUP_ORDER if g in by_group]
    for title, key, x0, pw in panels:
        y_base, max_bh = 300, 210
        parts.append(f'<text x="{x0+pw/2}" y="54" text-anchor="middle" font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        bw = 44
        gap = (pw - len(present) * bw) / max(1, len(present) + 1)
        for idx, g in enumerate(present):
            val = by_group[g][key]
            bx = x0 + gap + idx * (bw + gap)
            bh = val * max_bh
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[g]}"/>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#0f172a">{val*100:.1f}%</text>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="10.5" font-weight="bold" fill="#334155">{short[g]}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 9C-Scale35：零先验全仓多跳检索与端到端盲修扩容报告（Unseen Native-Holdout-35, $M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **零先验模式**：`localization_mode=\"repo_search\"`（完全屏蔽 `target_relpath` 与 `anchor_hint`，强制隐藏测试拒绝名单）",
        "",
        "---",
        "",
        "## 一、三组零先验盲测全景对比（$M = 35$）",
        "",
        "| 实验组 | Workflow ID | Top-1 定位率 | Top-2 定位率 | **端到端盲修率** (↑) | `empty_patch` 率 (↓) | 精确单题均价 (USD) | 精确单修复成本 (`$/fix`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for g in GROUP_ORDER:
        if g not in summary["by_group"]:
            continue
        r = summary["by_group"][g]
        cpf = f"`${r['cost_per_resolved_usd']:.5f}`" if r["cost_per_resolved_usd"] is not None else "—"
        lines.append(
            f"| **{g}** | `{r['workflow_id']}` "
            f"| **`{r['top1_count']}/35 ({r['top1_rate']*100:.1f}%)`** "
            f"| `{r['top2_count']}/35 ({r['top2_rate']*100:.1f}%)` "
            f"| **`{r['resolved_count']}/35 ({r['resolved_rate']*100:.1f}%)`** "
            f"| `{r['empty_patch_count']}/35 ({r['empty_patch_rate']*100:.1f}%)` "
            f"| `${r['avg_exact_usd']:.5f}` "
            f"| {cpf} |"
        )

    lines += [
        "",
        "## 二、配对簇级显著性检验（$M = 35$ 独立任务）",
        "",
        "| 对照配对 | 指标 | 均差 | `n10:n01` | 簇级置换 $p$ (双尾) | BCa 95% CI |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for k, rec in summary["paired_tests"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        mc = rec["mcnemar"]
        lines.append(
            f"| `{k}` | `{rec['metric']}` | **`{rec['delta_pp']:+.1f} pp`** | `{mc['n10_a_only']}:{mc['n01_b_only']}` "
            f"| **`{sf['p_two_sided']:.4f}`** | `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 9C-Scale35: 零先验全仓多跳检索扩容 M=35 盲测")
    parser.add_argument("--groups", nargs="+", default=list(GROUP_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    all_groups = build_groups()
    selected = {k: all_groups[k] for k in args.groups}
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

    print(f"[EXP 9C-SCALE35 INIT] schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, groups={list(selected.keys())}", flush=True)
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="repo_search",
    )

    total = len(selected) * len(holdout_ids)
    done = 0
    for gname, wf in selected.items():
        for idx, tid in enumerate(holdout_ids, 1):
            done += 1
            rkey = f"{gname}::{tid}"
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
                "group": gname,
                "workflow_id": wf.workflow_id,
                "task_id": tid,
                "repo": f2p.tasks[tid].repo_name,
                "top1_hit": bool(ltel.get("top1_hit", False)),
                "top2_hit": bool(ltel.get("top2_hit", False)),
                "first_step_hit": bool(ltel.get("first_step_hit", False)),
                "tool_calls_count": len(ltel.get("tool_calls") or []),
                "resolved": bool(res_one.resolved),
                "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                "exact_usd": round(exact_usd, 8),
                "token_by_model": ledger,
            }
            records[rkey] = rec
            if not (("error" in ev_cats) or exact_usd == 0.0):
                _atomic_write_json(PARTIAL_FILE, {"records": records})
            print(
                f"  [{done}/{total}] {gname:27s} {idx:2d}/35 {tid:26s} "
                f"top1={int(rec['top1_hit'])} res={int(rec['resolved'])} "
                f"empty={int(rec['empty_patch'])} usd=${exact_usd:.5f}",
                flush=True,
            )

    by_group: Dict[str, Any] = {}
    for gname, wf in selected.items():
        rows = [records[f"{gname}::{tid}"] for tid in holdout_ids]
        n = len(rows)
        res_cnt = sum(1 for r in rows if r["resolved"])
        t1 = sum(1 for r in rows if r["top1_hit"])
        t2 = sum(1 for r in rows if r["top2_hit"])
        emp = sum(1 for r in rows if r["empty_patch"])
        tot_usd = sum(r["exact_usd"] for r in rows)
        by_rp = {}
        buckets = defaultdict(list)
        for r in rows:
            buckets[r["repo"]].append(r)
        for rp, rrows in sorted(buckets.items()):
            by_rp[rp] = {
                "top1_rate": round(sum(1 for x in rrows if x["top1_hit"]) / len(rrows), 4),
                "resolved_rate": round(sum(1 for x in rrows if x["resolved"]) / len(rrows), 4),
                "total": len(rrows),
            }
        by_group[gname] = {
            "workflow_id": wf.workflow_id,
            "m_tasks": n,
            "top1_count": t1,
            "top1_rate": round(t1 / n, 4),
            "top2_count": t2,
            "top2_rate": round(t2 / n, 4),
            "resolved_count": res_cnt,
            "resolved_rate": round(res_cnt / n, 4),
            "empty_patch_count": emp,
            "empty_patch_rate": round(emp / n, 4),
            "avg_exact_usd": round(tot_usd / n, 6),
            "cost_per_resolved_usd": round(tot_usd / res_cnt, 6) if res_cnt else None,
            "by_repo": by_rp,
        }

    paired_tests: Dict[str, Any] = {}
    for a, b in (
        ("Group_H_Evolved_ReAct_Repro", "Group_A_KeywordGrep"),
        ("Group_H_Evolved_ReAct_Repro", "Group_B2_Minimal2Stage"),
        ("Group_B2_Minimal2Stage", "Group_A_KeywordGrep"),
    ):
        if a not in by_group or b not in by_group:
            continue
        for metric in ("resolved", "top1_hit"):
            va = [bool(records[f"{a}::{tid}"][metric]) for tid in holdout_ids]
            vb = [bool(records[f"{b}::{tid}"][metric]) for tid in holdout_ids]
            diffs = [float(x) - float(y) for x, y in zip(va, vb)]
            paired_tests[f"{a}_vs_{b}__{metric}"] = {
                "metric": metric,
                "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
                "mcnemar": mcnemar_exact_test(va, vb),
                "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
                "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
            }

    summary = {
        "experiment": "exp9c_scale35_zero_prior_reposearch",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "groups": list(selected.keys()),
        "by_group": by_group,
        "paired_tests": paired_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp9c_scale35_summary.json", summary)
        (d / "exp9c_scale35_report.md").write_text(md, encoding="utf-8")
        if len(by_group) >= 2:
            render_exp9c_scale35_svg(d / "exp9c_scale35_comparison.svg", by_group)

    print("\n" + md, flush=True)
    print(f"[EXP 9C-SCALE35 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
