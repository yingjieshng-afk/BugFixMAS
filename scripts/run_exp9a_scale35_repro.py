#!/usr/bin/env python3
"""Exp 9A-Scale35：零泄漏复现测试合成（repro_tester）在扩容 35 道未见原生历史真题（M = 35）上的高统计功效消融实验。

动机：
- 原 Exp 9A 在 M=15 上已观察到含 tester 进化流与深度流 `+26.7pp` 强正向收益，但全组聚合受限于小簇样本量
  （exact cluster sign-flip p = 0.1484）。
- 本实验直接利用第一段扩容并黄金门禁 100% 通过的 `NATIVE_HIST_HOLDOUT_35_IDS`（M = 35，跨 4 仓库 100% 原生历史 PR），
  在 3 个含 tester 闭环的核心工作流（`Group_H_EvolvedTester`, `Group_B4_Standard4Stage`, `Group_B5_Deep5Stage`）上执行
  `enable_repro_test=False` vs `True` 的严格配对对照（3 × 2 × 35 = 210 题次），报告单流与跨流合并的
  精确/蒙特卡洛簇级符号翻转置换检验 + BCa 95% CI + 精确 McNemar 检验。

物理隔离铁律：
- 仅读写 `outputs/exp9a_scale35_repro/` 与 `docs/results/exp9a_scale35_repro/`，绝不触碰 `outputs/phase5_eval_cache.json`！
- 启动强制断言 `src/interfaces/schema.py` SHA-256 零改动。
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
from typing import Any, Dict, List, Mapping, Sequence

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
from src.evolution.engine import (
    DEFAULT_MODEL_PRICING_USD_PER_1M,
    compute_workflow_usd_cost,
    load_seed_workflows,
)
from src.evolution.metrics import mcnemar_exact_test
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "exp9a_scale35_repro"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp9a_scale35_repro"
PARTIAL_FILE = OUT_DIR / "exp9a_scale35_partial.json"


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


def build_target_workflows() -> Dict[str, WorkflowConfig]:
    yaml_seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    return {
        "Group_H_EvolvedTester": load_frozen_evolved_tester_workflow(),
        "Group_B4_Standard4Stage": yaml_seeds["wf_repair_baseline"],
        "Group_B5_Deep5Stage": yaml_seeds["wf_deep_5stage"],
    }


def _eval_one_task(
    evaluator: MultiAgentDAGEvaluator,
    wf: WorkflowConfig,
    task_id: str,
) -> Dict[str, Any]:
    res_one = None
    for net_try in range(3):
        res_list = evaluator.evaluate(wf, [task_id])
        res_one = res_list[0]
        has_err = (not res_one.resolved) and any(
            ev.category == "error" for ev in (res_one.failure_evidence or [])
        )
        if not has_err:
            break
        if net_try < 2:
            time.sleep(6.0 * (net_try + 1))
    assert res_one is not None
    tel_key = f"{wf.workflow_id}::{task_id}"
    repro_tel = dict(evaluator.repro_telemetry.get(tel_key) or {})
    rep_tel = dict(evaluator.repair_telemetry.get(tel_key) or {})
    task_usd, _ = compute_workflow_usd_cost(wf, [res_one], DEFAULT_MODEL_PRICING_USD_PER_1M)
    ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
    return {
        "task_id": task_id,
        "workflow_id": wf.workflow_id,
        "resolved": bool(res_one.resolved),
        "task_usd": round(task_usd, 8),
        "input_tokens": int(res_one.token_usage.input_tokens),
        "output_tokens": int(res_one.token_usage.output_tokens),
        "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
        "failure_categories": ev_cats,
        "repro_attempted": bool(repro_tel.get("attempted", False)),
        "repro_valid": bool(repro_tel.get("valid_repro", False)),
        "repro_caught_fp": bool(repro_tel.get("caught_false_positive", False)),
        "repro_rescued": bool(repro_tel.get("rescued_by_repro", False)),
        "att0_failed": bool(rep_tel.get("att0_failed", False)),
        "rescued_on_retry": bool(rep_tel.get("rescued_on_retry", False)),
        "attempts_used": int(rep_tel.get("attempts_used") or 1),
    }


def render_exp9a_scale35_svg(out_path: Path, per_wf: Mapping[str, Any], pooled: Mapping[str, Any]) -> None:
    w, h = 760, 380
    labels = list(per_wf.keys()) + ["Pooled_3WF"]
    short = {
        "Group_H_EvolvedTester": "H_EvolvedTester",
        "Group_B4_Standard4Stage": "B4_Std4Stage",
        "Group_B5_Deep5Stage": "B5_Deep5Stage",
        "Pooled_3WF": "Pooled (N=105)",
    }
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Exp 9A-Scale35: Zero-Leakage repro_tester Ablation on Native Holdout-35 (M=35)</text>',
        '<rect x="520" y="44" width="14" height="12" rx="2" fill="#94a3b8"/><text x="540" y="54" font-family="sans-serif" font-size="11" fill="#334155">Repro OFF</text>',
        '<rect x="625" y="44" width="14" height="12" rx="2" fill="#0f766e"/><text x="645" y="54" font-family="sans-serif" font-size="11" fill="#334155">Repro ON</text>',
    ]
    x0, y_base, plot_w, max_h = 65, 315, 640, 220
    parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+plot_w}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
    gw = plot_w / len(labels)
    bw = 46
    for i, lbl in enumerate(labels):
        rec = pooled if lbl == "Pooled_3WF" else per_wf[lbl]
        v_off = rec["off_resolved_rate"]
        v_on = rec["on_resolved_rate"]
        cx = x0 + (i + 0.5) * gw
        for offset, val, col in ((-bw - 4, v_off, "#94a3b8"), (4, v_on, "#0f766e")):
            bh = val * max_h
            bx = cx + offset
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{col}"/>')
            parts.append(
                f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#0f172a">{val*100:.1f}%</text>'
            )
        delta_pp = (v_on - v_off) * 100.0
        parts.append(
            f'<text x="{cx:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="bold" fill="#1e293b">{short.get(lbl, lbl)}</text>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{y_base+34}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#0f766e">Δ {delta_pp:+.1f} pp</text>'
        )
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# Exp 9A-Scale35：零泄漏 `repro_tester` 扩容闭卷消融报告（Unseen Native-Holdout-35, $M = 35$）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **盲测集**：`NATIVE_HIST_HOLDOUT_35_IDS`（$M = 35$ 道跨 4 仓库 100% 原生历史 PR，零泄漏隐藏测试）",
        "",
        "---",
        "",
        "## 一、主指标对照（Repro OFF vs Repro ON，$M = 35$）",
        "",
        "| 工作流组 | Workflow ID | Repro OFF | Repro ON | 净跃升 (Δ) | `n10:n01` (ON胜:OFF胜) | 有效复现率 | 拦截假阳性 | 单题均价 (ON, USD) | 簇级置换 $p$ (双尾) | BCa 95% CI |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for label, rec in summary["per_workflow"].items():
        sf = rec["cluster_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| **{label}** | `{rec['workflow_id']}` "
            f"| `{rec['off_resolved']}/35 ({rec['off_resolved_rate']*100:.1f}%)` "
            f"| **`{rec['on_resolved']}/35 ({rec['on_resolved_rate']*100:.1f}%)`** "
            f"| **`{rec['delta_pp']:+.1f} pp`** "
            f"| `{rec['mcnemar']['n10_a_only']}:{rec['mcnemar']['n01_b_only']}` "
            f"| `{rec['valid_repro_rate']*100:.1f}%` "
            f"| `{rec['caught_fp_count']}` "
            f"| `${rec['on_avg_usd']:.5f}` "
            f"| `{sf['p_two_sided']:.4f}` "
            f"| `[{ci['low']*100:+.1f}, {ci['high']*100:+.1f}]pp` |"
        )

    p = summary["pooled_cluster_M35"]
    psf = p["cluster_sign_flip"]
    pci = p["bca_95_ci"]
    lines.append(
        f"| **三流簇级聚合 ($M=35, N={p['n_pairs']}$)** | — "
        f"| `{p['off_resolved']}/{p['n_pairs']} ({p['off_resolved_rate']*100:.1f}%)` "
        f"| **`{p['on_resolved']}/{p['n_pairs']} ({p['on_resolved_rate']*100:.1f}%)`** "
        f"| **`{p['delta_pp']:+.1f} pp`** "
        f"| `{p['mcnemar']['n10_a_only']}:{p['mcnemar']['n01_b_only']}` "
        f"| `{p['valid_repro_rate']*100:.1f}%` "
        f"| `{p['caught_fp_count']}` "
        f"| `${p['on_avg_usd']:.5f}` "
        f"| **`{psf['p_two_sided']:.4f}`** "
        f"| **`[{pci['low']*100:+.1f}, {pci['high']*100:+.1f}]pp`** |"
    )

    lines += [
        "",
        "## 二、分仓库稳健性（Pooled ON vs OFF）",
        "",
        "| 仓库 | 题数 | Repro OFF 修复率 | Repro ON 修复率 | Δ | 有效复现率 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rp, rrec in summary["pooled_by_repo"].items():
        lines.append(
            f"| `{rp}` | {rrec['n_tasks']} | `{rrec['off_rate']*100:.1f}%` | **`{rrec['on_rate']*100:.1f}%`** "
            f"| **`{(rrec['on_rate']-rrec['off_rate'])*100:+.1f} pp`** | `{rrec['valid_repro_rate']*100:.1f}%` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 9A-Scale35: repro_tester 在 Native Holdout-35 上的配对消融")
    parser.add_argument(
        "--workflows",
        nargs="+",
        default=["Group_H_EvolvedTester", "Group_B4_Standard4Stage", "Group_B5_Deep5Stage"],
    )
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    all_wfs = build_target_workflows()
    selected = {k: all_wfs[k] for k in args.workflows}
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)

    ev_off = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=False,
        localization_mode="oracle_window",
    )
    ev_on = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
    )

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    print(
        f"[EXP 9A-SCALE35 INIT] schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, workflows={list(selected.keys())}",
        flush=True,
    )

    total_trials = len(selected) * 2 * len(holdout_ids)
    done = 0
    for label, wf in selected.items():
        for cond_name, ev in (("OFF", ev_off), ("ON", ev_on)):
            for idx, tid in enumerate(holdout_ids, 1):
                done += 1
                rkey = f"{label}::{cond_name}::{tid}"
                if rkey in records:
                    continue
                rec = _eval_one_task(ev, wf, tid)
                rec["label"] = label
                rec["cond"] = cond_name
                rec["repo"] = f2p.tasks[tid].repo_name
                records[rkey] = rec
                _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done}/{total_trials}] {label:24s} {cond_name:3s} {idx:2d}/35 {tid:26s} "
                    f"res={int(rec['resolved'])} valid_repro={int(rec['repro_valid'])} "
                    f"fp={int(rec['repro_caught_fp'])} usd=${rec['task_usd']:.5f}",
                    flush=True,
                )

    per_wf_summary: Dict[str, Any] = {}
    task_diffs_by_tid: Dict[str, List[float]] = defaultdict(list)
    pooled_off_vec: List[bool] = []
    pooled_on_vec: List[bool] = []
    pooled_on_usds: List[float] = []
    pooled_valid_repro = 0
    pooled_caught_fp = 0
    repo_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"n": 0, "off": 0, "on": 0, "valid": 0})

    for label, wf in selected.items():
        off_rows = [records[f"{label}::OFF::{tid}"] for tid in holdout_ids]
        on_rows = [records[f"{label}::ON::{tid}"] for tid in holdout_ids]
        off_vec = [bool(r["resolved"]) for r in off_rows]
        on_vec = [bool(r["resolved"]) for r in on_rows]
        diffs = [float(a) - float(b) for a, b in zip(on_vec, off_vec)]
        for tid, d, ro, rn in zip(holdout_ids, diffs, off_rows, on_rows):
            task_diffs_by_tid[tid].append(d)
            rp = ro["repo"]
            repo_stats[rp]["n"] += 1
            repo_stats[rp]["off"] += int(ro["resolved"])
            repo_stats[rp]["on"] += int(rn["resolved"])
            repo_stats[rp]["valid"] += int(rn["repro_valid"])
        pooled_off_vec.extend(off_vec)
        pooled_on_vec.extend(on_vec)
        pooled_on_usds.extend(r["task_usd"] for r in on_rows)
        valid_cnt = sum(1 for r in on_rows if r["repro_valid"])
        fp_cnt = sum(1 for r in on_rows if r["repro_caught_fp"])
        pooled_valid_repro += valid_cnt
        pooled_caught_fp += fp_cnt

        mc = mcnemar_exact_test(on_vec, off_vec)
        sf = exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42)
        ci = cluster_bca_ci(diffs, n_boot=10_000, seed=42)
        per_wf_summary[label] = {
            "workflow_id": wf.workflow_id,
            "m_tasks": len(holdout_ids),
            "off_resolved": sum(off_vec),
            "off_resolved_rate": round(sum(off_vec) / len(holdout_ids), 4),
            "on_resolved": sum(on_vec),
            "on_resolved_rate": round(sum(on_vec) / len(holdout_ids), 4),
            "delta_pp": round((sum(on_vec) - sum(off_vec)) / len(holdout_ids) * 100.0, 2),
            "off_avg_usd": round(sum(r["task_usd"] for r in off_rows) / len(holdout_ids), 6),
            "on_avg_usd": round(sum(r["task_usd"] for r in on_rows) / len(holdout_ids), 6),
            "valid_repro_count": valid_cnt,
            "valid_repro_rate": round(valid_cnt / len(holdout_ids), 4),
            "caught_fp_count": fp_cnt,
            "mcnemar": mc,
            "cluster_sign_flip": sf,
            "bca_95_ci": ci,
        }

    cluster_diffs = [sum(task_diffs_by_tid[tid]) / len(task_diffs_by_tid[tid]) for tid in holdout_ids]
    n_pairs = len(pooled_on_vec)
    pooled_summary = {
        "m_tasks": len(holdout_ids),
        "n_pairs": n_pairs,
        "off_resolved": sum(pooled_off_vec),
        "off_resolved_rate": round(sum(pooled_off_vec) / max(1, n_pairs), 4),
        "on_resolved": sum(pooled_on_vec),
        "on_resolved_rate": round(sum(pooled_on_vec) / max(1, n_pairs), 4),
        "delta_pp": round((sum(pooled_on_vec) - sum(pooled_off_vec)) / max(1, n_pairs) * 100.0, 2),
        "on_avg_usd": round(sum(pooled_on_usds) / max(1, n_pairs), 6),
        "valid_repro_count": pooled_valid_repro,
        "valid_repro_rate": round(pooled_valid_repro / max(1, n_pairs), 4),
        "caught_fp_count": pooled_caught_fp,
        "mcnemar": mcnemar_exact_test(pooled_on_vec, pooled_off_vec),
        "cluster_sign_flip": exact_sign_flip_permutation_test(cluster_diffs, max_exact_m=16, seed=42),
        "bca_95_ci": cluster_bca_ci(cluster_diffs, n_boot=10_000, seed=42),
    }

    pooled_by_repo = {
        rp: {
            "n_tasks": st["n"] // max(1, len(selected)),
            "n_pairs": st["n"],
            "off_rate": round(st["off"] / max(1, st["n"]), 4),
            "on_rate": round(st["on"] / max(1, st["n"]), 4),
            "valid_repro_rate": round(st["valid"] / max(1, st["n"]), 4),
        }
        for rp, st in sorted(repo_stats.items())
    }

    summary = {
        "experiment": "exp9a_scale35_repro_tester_ablation",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "workflows": list(selected.keys()),
        "per_workflow": per_wf_summary,
        "pooled_cluster_M35": pooled_summary,
        "pooled_by_repo": pooled_by_repo,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp9a_scale35_summary.json", summary)
        (d / "exp9a_scale35_report.md").write_text(md, encoding="utf-8")
        render_exp9a_scale35_svg(d / "exp9a_scale35_comparison.svg", per_wf_summary, pooled_summary)

    print("\n" + md, flush=True)
    print(f"[EXP 9A-SCALE35 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
