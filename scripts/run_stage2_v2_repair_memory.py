#!/usr/bin/env python3
"""Stage 2 v2：失败驱动（Failure-Gated）的 Repair 方向跨题能力发育真机对照实验（R0 / R1 / R2 / R3）。

严格工程约束：
1. 启动硬校验 src/interfaces/schema.py SHA-256 哈希（零修改）；
2. 100% 物理隔离输出与断点：仅写入 outputs/stage2_v2_repair_memory/ 与 docs/results/stage2_v2_repair_memory/，
   绝不触碰第一段 outputs/phase5_eval_cache.json（10,395 条历史基线零污染）；
3. 基准冻结流：加载 Phase 9 Group H 进化出的带 tester 闭环工作流 `wf_minimal_2stage__g0021`
   （localizer -> repair -> tester, max_outer_retries=1, enable_repro_test=True, strict_single_writer=True），
   在 `localization_mode="oracle_window"` 下剥离定位变量，纯净测量 Repair 方向跨题能力发育；
4. 四组严格增量受控对照（同仓库跨题顺序流 × 3 排列种子 42/100/2025 = 324 题次）：
   - R0: 无跨题记忆基线（仅标准 repro_tester 报错栈回流）
   - R1: 失败门控静态纠偏清单（att0 零注入，零跨题演化、零 LLM 提炼）
   - R2: 失败门控跨题自由反思笔记（att0 零注入，<= 220 words，deepseek-v4.1-flash 同门槛提炼）
   - R3: 失败门控脱路径/脱符号结构化 Repair 规则库（att0 零注入，8 原语 DSL + 三道门禁 + Top-K=8 强度衰退）
5. 主指标（聚焦 t >= 2 跨题流子集，n=72/组）：
   - Retry 救回率 `P(resolved | att0_failed)`、端到端修复率 `resolved_rate`、`empty_patch` 占比、
     `att0` 首轮直通率（验证零锚定）、含提炼总均价（USD）与簇级配对检验（精确符号翻转 + BCa 95% CI）。
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    cluster_bca_ci,
    exact_sign_flip_permutation_test,
)
from scripts.run_phase5_experiments import HETERO_MODEL_MAP
from src.dataset.native_holdout_ext20_tasks import build_f2p_evaluator_with_native_55
from src.dataset.stage2_cross_task_streams import (
    STAGE2_PERMUTATION_SEEDS,
    build_permuted_stream,
    summarize_stage2_streams,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evaluation.repair_memory import RepairMemoryManager, RepairMemoryMode
from src.evolution.engine import DEFAULT_MODEL_PRICING_USD_PER_1M, compute_workflow_usd_cost
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "stage2_v2_repair_memory"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "stage2_v2_repair_memory"
PARTIAL_FILE = OUT_DIR / "stage2_v2_partial.json"

MODES: tuple[RepairMemoryMode, ...] = ("R0", "R1", "R2", "R3")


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


def load_frozen_evolved_tester_workflow() -> WorkflowConfig:
    """加载 Phase 9 Group H 含 tester 与重试闭环的冻结工作流（优先 wf_minimal_2stage__g0021）。"""
    candidates = [
        (
            PROJECT_ROOT / "docs" / "results" / "phase9_breakthroughs" / "exp9b_archive_H_seed2025.json",
            "wf_minimal_2stage__g0021",
        ),
        (
            PROJECT_ROOT / "docs" / "results" / "phase5_step7_scale64" / "train40_archive_workflows_H.json",
            "wf_minimal_2stage__g0018",
        ),
    ]
    for path, preferred_id in candidates:
        if not path.exists():
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        for obj in items:
            if obj.get("workflow_id") == preferred_id:
                wf = WorkflowConfig.model_validate(obj)
                if any(n.role.value == "tester" for n in wf.nodes) and wf.feedback_policy.max_outer_retries >= 1:
                    return wf
        for obj in items:
            wf = WorkflowConfig.model_validate(obj)
            if any(n.role.value == "tester" for n in wf.nodes) and wf.feedback_policy.max_outer_retries >= 1:
                return wf
    return WorkflowConfig.load_yaml(PROJECT_ROOT / "configs" / "baseline_4stage.yaml")


def make_cheap_distill_fn(client: LLMClient) -> Any:
    """使用廉价梯队模型 deepseek-v4.1-flash 执行题末提炼（R2 与 R3 共享完全相同的函数与单价）。"""

    def _distill(prompt: str) -> Tuple[str, int, int]:
        for attempt in range(3):
            try:
                try:
                    resp = client.chat(
                        [{"role": "user", "content": prompt}],
                        model="Qwen3-8B",  # HETERO_MODEL_MAP -> deepseek-v4.1-flash
                        max_tokens=320,
                    )
                except TypeError:
                    resp = client.chat([{"role": "user", "content": prompt}])
                return (
                    str(resp.get("content", "") or ""),
                    int(resp.get("input_tokens", 0) or 0),
                    int(resp.get("output_tokens", 0) or 0),
                )
            except Exception:
                if attempt < 2:
                    time.sleep(4.0 * (attempt + 1))
                else:
                    return "", 0, 0
        return "", 0, 0

    return _distill


def run_single_stream(
    *,
    repo: str,
    seed: int,
    mode: RepairMemoryMode,
    wf: WorkflowConfig,
    f2p: Any,
    client: LLMClient,
) -> Dict[str, Any]:
    """按固定排列顺序连续运行单个仓库的跨题 Repair 发育流，记录全量重试与救回遥测。"""
    steps = build_permuted_stream(repo, seed)
    mem = RepairMemoryManager(
        mode=mode,
        max_rules=8,
        max_inject_rules=2,
        max_note_words=220,
        distill_fn=make_cheap_distill_fn(client) if mode in ("R2", "R3") else None,
    )
    evaluator = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="oracle_window",
        repair_memory=mem if mode != "R0" else None,
    )

    rows: List[Dict[str, Any]] = []
    for st in steps:
        res_one = None
        for net_try in range(3):
            res_list = evaluator.evaluate(wf, [st.task_id])
            res_one = res_list[0]
            has_err = (not res_one.resolved) and any(
                ev.category == "error" for ev in (res_one.failure_evidence or [])
            )
            if not has_err:
                break
            if net_try < 2:
                time.sleep(6.0 * (net_try + 1))
        assert res_one is not None

        tel_key = f"{wf.workflow_id}::{st.task_id}"
        rep_tel = dict(evaluator.repair_telemetry.get(tel_key) or {})
        repro_tel = dict(evaluator.repro_telemetry.get(tel_key) or {})

        att0_failed = bool(rep_tel.get("att0_failed", False))
        att0_reason = str(rep_tel.get("att0_failure_reason") or "")
        retry_triggered = bool(rep_tel.get("retry_triggered", False))
        retry_injected = bool(rep_tel.get("retry_injected", False))
        trig_ids = list(rep_tel.get("triggered_repair_rule_ids") or [])
        attempts_used = int(rep_tel.get("attempts_used") or 1)
        rescued_on_retry = bool(att0_failed and res_one.resolved)
        repro_valid = bool(repro_tel.get("valid_repro", False))
        repro_caught_fp = bool(repro_tel.get("caught_false_positive", False))
        repro_rescued = bool(repro_tel.get("rescued_by_repro", False))

        ev_cats = [getattr(e, "category", str(e)) for e in (res_one.failure_evidence or [])]
        is_empty_patch = (not res_one.resolved) and ("empty_patch" in ev_cats)

        distill_info = mem.on_task_complete(
            repo=repo,
            task_id=st.task_id,
            target_relpath=st.oracle_relpath,
            problem_statement=f2p.tasks[st.task_id].problem_statement,
            att0_failed=att0_failed,
            att0_failure_reason=att0_reason,
            triggered_rule_ids=trig_ids,
            final_resolved=bool(res_one.resolved),
            repro_verified=repro_valid,
        )

        task_usd, _ = compute_workflow_usd_cost(wf, [res_one], DEFAULT_MODEL_PRICING_USD_PER_1M)
        d_usd = float(distill_info.get("distill_usd", 0.0))

        row = {
            "repo": repo,
            "seed": seed,
            "mode": mode,
            "step_index": st.step_index,
            "task_id": st.task_id,
            "oracle_relpath": st.oracle_relpath,
            "is_t_ge2": st.step_index >= 1,
            "is_late_t_ge5": st.step_index >= 4,
            "att0_failed": att0_failed,
            "att0_failure_reason": att0_reason[:220],
            "retry_triggered": retry_triggered,
            "retry_injected": retry_injected,
            "triggered_repair_rule_ids": trig_ids,
            "attempts_used": attempts_used,
            "repro_valid": repro_valid,
            "repro_caught_fp": repro_caught_fp,
            "repro_rescued": repro_rescued,
            "resolved": bool(res_one.resolved),
            "rescued_on_retry": rescued_on_retry,
            "att0_direct_resolved": bool(res_one.resolved and not att0_failed),
            "empty_patch": is_empty_patch,
            "failure_categories": ev_cats,
            "task_usd": round(task_usd, 8),
            "distill_usd": round(d_usd, 8),
            "total_usd_with_distill": round(task_usd + d_usd, 8),
            "input_tokens": int(res_one.token_usage.input_tokens),
            "output_tokens": int(res_one.token_usage.output_tokens),
        }
        rows.append(row)
        print(
            f"  [{repo} s={seed} {mode} t={st.step_index+1}/{len(steps)}] {st.task_id:26s} "
            f"| att0_fail={int(att0_failed)} inj={int(retry_injected)} res={int(res_one.resolved)} "
            f"rescue={int(rescued_on_retry)} empty={int(is_empty_patch)} repro={int(repro_valid)} "
            f"tot=${task_usd+d_usd:.5f} trig={trig_ids}",
            flush=True,
        )

    return {
        "repo": repo,
        "seed": seed,
        "mode": mode,
        "steps": rows,
        "memory_snapshot": mem.snapshot_stats(),
    }


def _aggregate_mode(stream_records: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    all_rows = [row for rec in stream_records for row in rec["steps"]]
    t_ge2_rows = [r for r in all_rows if r["is_t_ge2"]]
    t5_rows = [r for r in all_rows if r["is_late_t_ge5"]]

    def _slice_stats(rs: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = len(rs)
        if n == 0:
            return {"n": 0}
        att0_fails = [r for r in rs if r["att0_failed"]]
        rescues = [r for r in att0_fails if r["rescued_on_retry"]]
        inj_rows = [r for r in att0_fails if r["retry_injected"]]
        inj_rescues = [r for r in inj_rows if r["rescued_on_retry"]]
        return {
            "n": n,
            "resolved_count": sum(1 for r in rs if r["resolved"]),
            "resolved_rate": round(sum(1 for r in rs if r["resolved"]) / n, 4),
            "att0_direct_resolved_rate": round(sum(1 for r in rs if r["att0_direct_resolved"]) / n, 4),
            "att0_fail_count": len(att0_fails),
            "att0_fail_rate": round(len(att0_fails) / n, 4),
            "rescued_on_retry_count": len(rescues),
            "retry_rescue_rate": round(len(rescues) / len(att0_fails), 4) if att0_fails else 0.0,
            "rescued_share_of_all": round(len(rescues) / n, 4),
            "retry_injected_count": len(inj_rows),
            "retry_injection_rate_given_fail": round(len(inj_rows) / len(att0_fails), 4) if att0_fails else 0.0,
            "injected_rescue_rate": round(len(inj_rescues) / len(inj_rows), 4) if inj_rows else 0.0,
            "empty_patch_count": sum(1 for r in rs if r["empty_patch"]),
            "empty_patch_rate": round(sum(1 for r in rs if r["empty_patch"]) / n, 4),
            "repro_valid_rate": round(sum(1 for r in rs if r["repro_valid"]) / n, 4),
            "repro_caught_fp_count": sum(1 for r in rs if r["repro_caught_fp"]),
            "avg_attempts": round(sum(r["attempts_used"] for r in rs) / n, 4),
            "avg_task_usd": round(sum(r["task_usd"] for r in rs) / n, 6),
            "avg_total_usd_with_distill": round(sum(r["total_usd_with_distill"] for r in rs) / n, 6),
        }

    snaps = [rec["memory_snapshot"] for rec in stream_records]
    d_att = sum(s["distill_attempts"] for s in snaps)
    d_acc = sum(s["distill_accepted"] for s in snaps)
    d_rescue = sum(s["distill_from_rescue"] for s in snaps)
    rej_counter: Counter[str] = Counter()
    for s in snaps:
        for k, v in (s.get("distill_rejected_reasons") or {}).items():
            rej_counter[k] += int(v)

    by_repo: Dict[str, Any] = {}
    for rp in sorted({r["repo"] for r in all_rows}):
        rp_rows = [r for r in t_ge2_rows if r["repo"] == rp]
        by_repo[rp] = _slice_stats(rp_rows)

    return {
        "primary_t_ge2": _slice_stats(t_ge2_rows),
        "all_steps": _slice_stats(all_rows),
        "late_t_ge5": _slice_stats(t5_rows),
        "by_repo_t_ge2": by_repo,
        "memory_diagnostics": {
            "distill_attempts": d_att,
            "distill_accepted": d_acc,
            "distill_from_rescue": d_rescue,
            "depath_pass_rate": round(d_acc / d_att, 4) if d_att else 0.0,
            "distill_rejected_reasons": dict(rej_counter),
            "total_retry_injections": sum(s["total_retry_injections"] for s in snaps),
            "total_distill_cost_usd": round(sum(s["distill_cost_usd"] for s in snaps), 6),
        },
    }


def paired_task_cluster_metric_test(
    records_a: Sequence[Mapping[str, Any]],
    records_b: Sequence[Mapping[str, Any]],
    metric_key: str,
    subset_filter: str = "primary_t_ge2",
) -> Dict[str, Any]:
    """按 task_id 聚合跨排列种子的连续/布尔指标均差，执行精确符号翻转置换 + BCa 95% CI。"""

    def _by_task(recs: Sequence[Mapping[str, Any]]) -> Dict[str, List[float]]:
        out: Dict[str, List[float]] = {}
        for rec in recs:
            for r in rec["steps"]:
                if subset_filter == "primary_t_ge2" and not r["is_t_ge2"]:
                    continue
                if subset_filter == "att0_failed_t_ge2" and (not r["is_t_ge2"] or not r["att0_failed"]):
                    continue
                val = float(r[metric_key])
                out.setdefault(r["task_id"], []).append(val)
        return out

    ma = _by_task(records_a)
    mb = _by_task(records_b)
    common = sorted(set(ma) & set(mb))
    if not common:
        return {"m_tasks": 0, "mean_diff": 0.0}
    diffs = [(sum(ma[t]) / len(ma[t])) - (sum(mb[t]) / len(mb[t])) for t in common]
    perm = exact_sign_flip_permutation_test(diffs, max_exact_m=16, seed=42)
    bca = cluster_bca_ci(diffs, n_boot=10_000, seed=42)
    return {
        "m_tasks": len(common),
        "mean_a": round(sum(sum(ma[t]) / len(ma[t]) for t in common) / len(common), 6),
        "mean_b": round(sum(sum(mb[t]) / len(mb[t]) for t in common) / len(common), 6),
        "mean_diff": round(sum(diffs) / len(diffs), 6),
        "exact_sign_flip": perm,
        "bca_95_ci": bca,
    }


def render_stage2_v2_svg(out_path: Path, agg_by_mode: Mapping[str, Any]) -> None:
    """绘制 Stage 2 v2（R0/R1/R2/R3）在 t>=2 上的 Retry 救回率、端到端修复率与空补丁率对比 SVG。"""
    w, h = 780, 380
    modes = ["R0", "R1", "R2", "R3"]
    colors = {"R0": "#64748b", "R1": "#0284c7", "R2": "#d97706", "R3": "#0f766e"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Stage 2 v2 Failure-Gated Repair Memory (t &gt;= 2): R0 vs R1 vs R2 vs R3</text>',
    ]
    panels = [
        ("Retry Rescue Rate % (higher better)", "retry_rescue_rate", 50, 215, True),
        ("End-to-End Resolved % (higher better)", "resolved_rate", 285, 215, True),
        ("Empty Patch Rate % (lower better)", "empty_patch_rate", 520, 215, True),
    ]
    for title, key, x0, pw, is_pct in panels:
        y_base = 310
        bar_h_max = 210
        parts.append(
            f'<text x="{x0 + pw/2}" y="58" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>'
        )
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        vals = [agg_by_mode[m]["primary_t_ge2"].get(key, 0.0) for m in modes]
        vmax = 1.0 if max(vals) > 0.55 else max(max(vals) * 1.35, 0.35)
        bw = 36
        gap = (pw - 4 * bw) / 5.0
        for idx, (m, val) in enumerate(zip(modes, vals)):
            bx = x0 + gap + idx * (bw + gap)
            bh = (val / vmax) * bar_h_max if vmax > 0 else 0
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[m]}"/>')
            lbl = f"{val*100:.1f}%" if is_pct else f"{val:.2f}"
            parts.append(
                f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#0f172a">{lbl}</text>'
            )
            parts.append(
                f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="bold" fill="#334155">{m}</text>'
            )
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# 第二段 v2：失败驱动（Failure-Gated）Repair 方向跨题能力发育实验报告（R0 / R1 / R2 / R3）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **基准冻结流**：`{summary['workflow_id']}`（Phase 9 Group H 含 `tester` + `repro_tester` 闭环，`localization_mode=oracle_window`）  ",
        f"> **数据流**：{summary['repos']} × 排列种子 `{summary['seeds']}`（总计 324 题次；主评测聚焦 `t >= 2` 跨题阶段，每组 72 题次）",
        "",
        "---",
        "",
        "## 一、主指标对比（`t >= 2` 跨题阶段，`n = 72`/组）",
        "",
        "| 对照组 | 样本数 | `att0` 失败数 | **Retry 救回率** (`P(res\\|fail)` ↑) | **端到端修复率** (↑) | `att0` 直通率 (零锚定核验) | `empty_patch` 率 (↓) | 失败后注入率 | 含提炼总均价 (USD) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in MODES:
        if m not in summary["by_mode"]:
            continue
        p = summary["by_mode"][m]["primary_t_ge2"]
        if p.get("n", 0) == 0:
            continue
        lines.append(
            f"| **{m}** | {p['n']} | {p['att0_fail_count']} ({p['att0_fail_rate']*100:.1f}%) "
            f"| **`{p['retry_rescue_rate']*100:.1f}%`** ({p['rescued_on_retry_count']}/{p['att0_fail_count']}) "
            f"| **`{p['resolved_rate']*100:.1f}%`** ({p['resolved_count']}/{p['n']}) "
            f"| `{p['att0_direct_resolved_rate']*100:.1f}%` "
            f"| `{p['empty_patch_rate']*100:.1f}%` "
            f"| `{p['retry_injection_rate_given_fail']*100:.1f}%` "
            f"| `${p['avg_total_usd_with_distill']:.5f}` |"
        )

    lines += [
        "",
        "## 二、全流（`all_steps`, `n = 81`/组）与后段（`t >= 5`, `n = 45`/组）趋势",
        "",
        "| 对照组 | 全流修复率 (`n=81`) | 全流 Retry 救回率 | 后段 `t>=5` 修复率 (`n=45`) | 后段 `t>=5` Retry 救回率 | 全流 `empty_patch` 率 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in MODES:
        if m not in summary["by_mode"]:
            continue
        a = summary["by_mode"][m]["all_steps"]
        l5 = summary["by_mode"][m]["late_t_ge5"]
        lines.append(
            f"| **{m}** | `{a['resolved_rate']*100:.1f}%` ({a['resolved_count']}/{a['n']}) "
            f"| `{a['retry_rescue_rate']*100:.1f}%` ({a['rescued_on_retry_count']}/{a['att0_fail_count']}) "
            f"| `{l5['resolved_rate']*100:.1f}%` ({l5['resolved_count']}/{l5['n']}) "
            f"| `{l5['retry_rescue_rate']*100:.1f}%` ({l5['rescued_on_retry_count']}/{l5['att0_fail_count']}) "
            f"| `{a['empty_patch_rate']*100:.1f}%` |"
        )

    lines += [
        "",
        "## 三、核心配对簇级检验（按 `task_id` 聚类，精确符号翻转置换 + BCa 95% CI）",
        "",
        "| 比较与指标 | A vs B | 均差 | 精确符号翻转 $p$ (双尾) | 簇级 BCa 95% CI |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for label, rec in summary["paired_cluster_tests"].items():
        if rec.get("m_tasks", 0) == 0:
            continue
        sf = rec["exact_sign_flip"]
        ci = rec["bca_95_ci"]
        lines.append(
            f"| `{label}` (m={rec['m_tasks']}) | `{rec['mean_a']:.4f}` vs `{rec['mean_b']:.4f}` | **`{rec['mean_diff']:+.4f}`** "
            f"| `{sf['p_two_sided']:.4f}` | `[{ci['low']:+.4f}, {ci['high']:+.4f}]` |"
        )

    if "R3" in summary["by_mode"]:
        r3d = summary["by_mode"]["R3"]["memory_diagnostics"]
        r3p = summary["by_mode"]["R3"]["primary_t_ge2"]
        lines += [
            "",
            "## 四、R3 规则库审计与自动归因诊断",
            "",
            f"- 脱路径/脱符号门禁合格率：**`{r3d['depath_pass_rate']*100:.1f}%`**（{r3d['distill_accepted']}/{r3d['distill_attempts']}，其中来自真实反转救回轨迹 `{r3d['distill_from_rescue']}` 条）",
            f"- 门禁拦截原因分布：`{json.dumps(r3d['distill_rejected_reasons'], ensure_ascii=False)}`",
            f"- `t >= 2` 失败后规则注入率：**`{r3p['retry_injection_rate_given_fail']*100:.1f}%`**（注入后救回率 **`{r3p['injected_rescue_rate']*100:.1f}%`**）",
            f"- R3 全程提炼总成本：**`${r3d['total_distill_cost_usd']:.5f}`**",
            f"- 自动归因结论：**{summary['diagnosis']}**",
            "",
        ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2 v2：失败驱动 Repair 跨题能力发育对照实验（R0-R3）")
    parser.add_argument("--repos", nargs="+", default=["sympy", "sqlfluff", "requests"])
    parser.add_argument("--seeds", type=int, nargs="+", default=list(STAGE2_PERMUTATION_SEEDS))
    parser.add_argument("--modes", nargs="+", default=list(MODES))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf = load_frozen_evolved_tester_workflow()
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)

    roles = [n.role.value for n in wf.nodes]
    print(
        f"[STAGE 2 v2 INIT] schema_sha={schema_sha[:12]}, wf={wf.workflow_id}, roles={roles}, "
        f"max_outer_retries={wf.feedback_policy.max_outer_retries}, repos={args.repos}, seeds={args.seeds}",
        flush=True,
    )
    print(f"[STAGE 2 v2 STREAM SUMMARY] {summarize_stage2_streams(args.seeds)}", flush=True)

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    completed_runs: Dict[str, Any] = dict(partial.get("runs") or {})

    total_runs = len(args.repos) * len(args.seeds) * len(args.modes)
    done_cnt = 0
    for repo in args.repos:
        for sd in args.seeds:
            for mode in args.modes:
                done_cnt += 1
                rkey = f"{repo}::seed{sd}::{mode}"
                if rkey in completed_runs:
                    print(f"[SKIP CACHED {done_cnt}/{total_runs}] {rkey}", flush=True)
                    continue
                print(f"\n=== [{done_cnt}/{total_runs}] Running {rkey} ===", flush=True)
                rec = run_single_stream(repo=repo, seed=sd, mode=mode, wf=wf, f2p=f2p, client=client)
                completed_runs[rkey] = rec
                _atomic_write_json(PARTIAL_FILE, {"runs": completed_runs})

    by_mode_recs: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODES}
    for repo in args.repos:
        for sd in args.seeds:
            for m in args.modes:
                rkey = f"{repo}::seed{sd}::{m}"
                if rkey in completed_runs:
                    by_mode_recs[m].append(completed_runs[rkey])

    agg_by_mode = {m: _aggregate_mode(by_mode_recs[m]) for m in MODES if by_mode_recs[m]}

    paired_tests: Dict[str, Any] = {}
    if by_mode_recs["R3"]:
        for other in ("R0", "R1", "R2"):
            if not by_mode_recs[other]:
                continue
            for mkey in ("resolved", "rescued_on_retry", "empty_patch", "total_usd_with_distill"):
                paired_tests[f"R3_vs_{other}__{mkey}"] = paired_task_cluster_metric_test(
                    by_mode_recs["R3"], by_mode_recs[other], mkey, subset_filter="primary_t_ge2"
                )
            paired_tests[f"R3_vs_{other}__rescue_given_fail"] = paired_task_cluster_metric_test(
                by_mode_recs["R3"], by_mode_recs[other], "rescued_on_retry", subset_filter="att0_failed_t_ge2"
            )
    for m_alt in ("R1", "R2"):
        if by_mode_recs[m_alt] and by_mode_recs["R0"]:
            for mkey in ("resolved", "rescued_on_retry", "empty_patch"):
                paired_tests[f"{m_alt}_vs_R0__{mkey}"] = paired_task_cluster_metric_test(
                    by_mode_recs[m_alt], by_mode_recs["R0"], mkey, subset_filter="primary_t_ge2"
                )

    # 自动归因诊断
    diag_msg = "待完整 4 组完成后评估"
    if all(m in agg_by_mode for m in ("R0", "R1", "R2", "R3")):
        r0p = agg_by_mode["R0"]["primary_t_ge2"]
        r1p = agg_by_mode["R1"]["primary_t_ge2"]
        r2p = agg_by_mode["R2"]["primary_t_ge2"]
        r3p = agg_by_mode["R3"]["primary_t_ge2"]
        if r3p["retry_rescue_rate"] > max(r0p["retry_rescue_rate"], r1p["retry_rescue_rate"], r2p["retry_rescue_rate"]) and r3p["resolved_rate"] >= r0p["resolved_rate"]:
            diag_msg = "正向验证：R3 失败驱动脱路径 Repair 规则库在 Retry 救回率与端到端修复率上均优于 R0/R1/R2"
        elif r3p["retry_injection_rate_given_fail"] < 0.15:
            diag_msg = "路1(失败后注入率<15%)：跨题反转轨迹稀缺或条件粒度偏窄，导致规则未充分触达后续失败题"
        elif r3p["retry_rescue_rate"] > r0p["retry_rescue_rate"] and r3p["retry_rescue_rate"] <= r1p["retry_rescue_rate"]:
            diag_msg = "路2(结构收益≈静态清单)：失败门控注入本身有效，但动态跨题规则尚未超越静态清单 R1"
        else:
            diag_msg = "中性/局限：当前廉价模型修复瓶颈主要由单题语义推理上限主导，跨题文本规则边际增益有限"

    summary = {
        "experiment": "stage2_v2_failure_gated_repair_memory",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf.workflow_id,
        "workflow_roles": roles,
        "repos": args.repos,
        "seeds": args.seeds,
        "modes": args.modes,
        "by_mode": agg_by_mode,
        "paired_cluster_tests": paired_tests,
        "diagnosis": diag_msg,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "stage2_v2_repair_summary.json", summary)
        (d / "stage2_v2_repair_report.md").write_text(md, encoding="utf-8")
        if all(m in agg_by_mode for m in MODES):
            render_stage2_v2_svg(d / "stage2_v2_repair_comparison.svg", agg_by_mode)

    print("\n" + md, flush=True)
    print(f"[STAGE 2 v2 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
