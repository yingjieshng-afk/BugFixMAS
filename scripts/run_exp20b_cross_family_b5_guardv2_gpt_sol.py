#!/usr/bin/env python3
r"""Exp 20B：跨模型家族重型 5 阶段流水线 `B5` × Guard v2 配对验证（`gpt-6.2-sol`, 35 任务 × 3 轮 = 210 题次）。

动机：
- Exp 17（Qwen 系列）证明在含 `planner + reviewer + tester` 的重型 5 阶段流水线 `wf_deep_5stage` 上，
  Guard v2 实现 `+5.71 pp`（34.3% -> 40.0%）与 `compile_fail 7 -> 0` 彻底清零；
- 本实验在完全不同的 `gpt-6.2-sol` 模型家族上，以完全交错配对方式复现 `Sol_B5_Legacy` vs `Sol_B5_GuardV2`（固定 3R），
  验证 Guard v2 在重型深流上的防破坏与防误拒增益是否跨模型家族成立。

物理隔离铁律：仅读写 `outputs/exp20b_cross_family_b5_gpt_sol/` 与 `docs/results/exp20b_cross_family_b5_gpt_sol/`。
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, Dict, List, Mapping, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp20a_cross_family_zero_prior_gpt_sol import GPT62SolClient
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evolution.engine import load_seed_workflows

OUT_DIR = PROJECT_ROOT / "outputs" / "exp20b_cross_family_b5_gpt_sol"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp20b_cross_family_b5_gpt_sol"
PARTIAL_FILE = OUT_DIR / "exp20b_b5_gpt_sol_partial.json"

ARM_ORDER = ("Sol_B5_Legacy", "Sol_B5_GuardV2")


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


def _run_sd(vals: Sequence[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = sum(vals) / len(vals)
    return math.sqrt(sum((x - m) ** 2 for x in vals) / (len(vals) - 1))


def build_report_md(summary: Mapping[str, Any]) -> str:
    rep_n = int(summary["repeats"])
    per_arm_n = rep_n * int(summary["m_tasks"])
    lines = [
        f"# Exp 20B：跨模型家族重型 5 阶段流水线 `B5` × Guard v2 配对验证（`{summary['model']}`, 35 任务 × {rep_n} 轮 = {per_arm_n * 2} 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        "> **统计口径**：比率直接由原始计数 `total_resolved / total_trials` 舍入至一位小数，`±` 为运行间样本标准差（SD），按 35 任务聚簇推断。",
        "",
        "---",
        "",
        f"## 一、主表对比（`{summary['model']}`，交错配对，每臂 `N = {per_arm_n}`）",
        "",
        "| 实验臂 | 总通过 | **修复率 (Mean ± SD)** | 逐轮明细 | **`cf` (↓)** | `empty` | 回滚数 | 预算早停 | 均总 Tok |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        r = summary["by_arm"][arm]
        pct = (r["total_resolved"] / r["total_trials"]) * 100.0
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_rates"])
        lines.append(
            f"| **{arm}** | `{r['total_resolved']}/{r['total_trials']}` "
            f"| **`{pct:.1f}% ± {r['resolved_rate_sd']*100:.1f}%`** | `{per_rep}` "
            f"| **`{r['compile_fail_count']}`** | `{r['empty_patch_count']}` "
            f"| `{r['rollback_count']}` | `{r['budget_early_stop_count']}` | `{r['avg_total_tokens']:.0f}` |"
        )
    pt = summary["paired_test"]
    sf = pt["cluster_sign_flip"]
    ci = pt["bca_95_ci"]
    lines += [
        "",
        "## 二、任务级配对检验（`Sol_B5_GuardV2 vs Sol_B5_Legacy`，35 个独立任务簇）",
        "",
        f"- 修复率均差：**`{pt['delta_pp']:+.2f} pp`**（胜/平/负 = **`{pt['wins']}/{pt['ties']}/{pt['losses']}`**）",
        f"- 名义双尾簇置换 $p$：**`{sf['p_two_sided']:.4f}`**；任务级 BCa 95% CI：**`[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp`**",
        f"- 均总 Token 差：**`{pt['tok_diff']:+.1f}`**",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 20B: Cross-model-family B5 Guard v2 paired validation (gpt-6.2-sol)")
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)
    seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_b5 = seeds["wf_deep_5stage"]
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = GPT62SolClient(timeout=120.0)

    arm_evs = {
        "Sol_B5_Legacy": MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=client.model_map,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="oracle_window",
            non_destructive_repro_guard=False,
        ),
        "Sol_B5_GuardV2": MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=client.model_map,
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

    total = args.repeats * len(holdout_ids) * len(ARM_ORDER)
    print(
        f"[EXP 20B B5-GPT-SOL INIT] model={client.model}, schema_sha={schema_sha[:12]}, M={len(holdout_ids)}, repeats={args.repeats} (INTERLEAVED)",
        flush=True,
    )
    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for t_idx, tid in enumerate(holdout_ids, 1):
            for arm in ARM_ORDER:
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                ev = arm_evs[arm]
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
                in_tok = sum(int(v[0]) for v in ledger.values())
                out_tok = sum(int(v[1]) for v in ledger.values())
                tot_tok = in_tok + out_tok
                ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
                rec = {
                    "repeat": rep_idx,
                    "arm": arm,
                    "model": client.model,
                    "task_id": tid,
                    "repo": f2p.tasks[tid].repo_name,
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
                    "repro_guard_rollback": bool(rtel.get("repro_guard_rollback", False)),
                    "budget_early_stopped": bool(rtel.get("budget_early_stopped", False)),
                    "attempts_used": int(rtel.get("attempts_used") or 1),
                    "prompt_tokens": in_tok,
                    "completion_tokens": out_tok,
                    "total_tokens": tot_tok,
                    "token_by_model": ledger,
                }
                records[rkey] = rec
                if not (("error" in ev_cats) or tot_tok == 0):
                    _atomic_write_json(PARTIAL_FILE, {"records": records})
                print(
                    f"  [{done:3d}/{total}] r{rep_idx} {t_idx:2d}/35 {arm:15s} {tid:26s} "
                    f"res={int(rec['resolved'])} att={rec['attempts_used']} cf={int(rec['compile_failed'])} "
                    f"rb={int(rec['repro_guard_rollback'])} tok={in_tok}+{out_tok}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    t_sr: Dict[str, Dict[str, float]] = {}
    t_tok: Dict[str, Dict[str, float]] = {}
    for arm in ARM_ORDER:
        per_rep_rates: List[float] = []
        all_rows: List[Dict[str, Any]] = []
        by_tid_sr: Dict[str, List[float]] = defaultdict(list)
        by_tid_tok: Dict[str, List[float]] = defaultdict(list)
        for r_i in range(1, args.repeats + 1):
            rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in holdout_ids]
            per_rep_rates.append(sum(1 for x in rrows if x["resolved"]) / len(rrows))
            all_rows.extend(rrows)
            for x in rrows:
                by_tid_sr[x["task_id"]].append(float(x["resolved"]))
                by_tid_tok[x["task_id"]].append(float(x["total_tokens"]))
        tot_n = len(all_rows)
        tot_res = sum(1 for x in all_rows if x["resolved"])
        by_arm[arm] = {
            "total_trials": tot_n,
            "total_resolved": tot_res,
            "resolved_rate_mean": round(tot_res / tot_n, 6) if tot_n else 0.0,
            "resolved_rate_sd": round(_run_sd(per_rep_rates), 6),
            "per_repeat_rates": [round(x, 4) for x in per_rep_rates],
            "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
            "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
            "rollback_count": sum(1 for x in all_rows if x["repro_guard_rollback"]),
            "budget_early_stop_count": sum(1 for x in all_rows if x["budget_early_stopped"]),
            "avg_total_tokens": round(sum(x["total_tokens"] for x in all_rows) / tot_n, 1) if tot_n else 0.0,
        }
        t_sr[arm] = {tid: sum(by_tid_sr[tid]) / len(by_tid_sr[tid]) for tid in holdout_ids}
        t_tok[arm] = {tid: sum(by_tid_tok[tid]) / len(by_tid_tok[tid]) for tid in holdout_ids}

    diffs = [t_sr["Sol_B5_GuardV2"][tid] - t_sr["Sol_B5_Legacy"][tid] for tid in holdout_ids]
    tok_diff = sum(t_tok["Sol_B5_GuardV2"][tid] - t_tok["Sol_B5_Legacy"][tid] for tid in holdout_ids) / len(holdout_ids)
    paired_test = {
        "delta_pp": round(sum(diffs) / len(diffs) * 100.0, 2),
        "wins": sum(1 for d in diffs if d > 1e-9),
        "ties": sum(1 for d in diffs if abs(d) <= 1e-9),
        "losses": sum(1 for d in diffs if d < -1e-9),
        "tok_diff": round(tok_diff, 1),
        "cluster_sign_flip": exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42),
        "bca_95_ci": cluster_bca_ci(diffs, n_boot=10_000, seed=42),
    }

    summary = {
        "experiment": "exp20b_cross_family_b5_gpt_sol",
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "by_arm": by_arm,
        "paired_test": paired_test,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp20b_b5_gpt_sol_summary.json", summary)
        (d / "exp20b_b5_gpt_sol_report.md").write_text(md, encoding="utf-8")

    print("\n" + md, flush=True)
    print(f"[EXP 20B DONE] Saved to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
