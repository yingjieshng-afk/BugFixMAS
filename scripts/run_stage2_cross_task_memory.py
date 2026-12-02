#!/usr/bin/env python3
"""第二段「同仓库跨题能力发育」最小闭环真机对照实验驱动器（G0 / G1 / G2 / G3）。

严格遵循 docs/two_stage_execution_plan_v2.md：
1. 启动硬校验 src/interfaces/schema.py SHA-256 哈希；
2. 100% 物理隔离缓存与断点文件：仅写入 outputs/stage2_cross_task_memory/，绝不触碰第一段
   outputs/phase5_eval_cache.json（历史 10,395 条基线零污染）；
3. 基准工作流：冻结使用第一段 Exp 9C v2 全场第一的零先验进化工作流 `wf_minimal_2stage__g0016`
   （来自 exp9b_archive_H_seed42.json，Top-1=93.3%, 46.7%, $0.00112/题）；
4. 四组增量受控对照（同仓库跨题顺序流 × 3 种随机排列种子 42/100/2025）：
   - G0: 冻结 repo_search v2 基线（无记忆）
   - G1: 跨题热点路径/目录频率缓存（零 LLM 提炼）
   - G2: G1 + 等长自由反思笔记（<= 400 tokens，deepseek-v4.1-flash 同触发门槛提炼）
   - G3: G1 + 脱路径结构化规则库（三道门禁 + Top-K=8 强度衰退淘汰）
5. 主指标（聚焦 t >= 2 且 unseen_file 全新未修文件子集）：
   - 平均检索工具步数 (tool_calls)、平均 ReAct 轮数 (loc_react_steps)、定位阶段美元成本 (loc_usd)、
     首步命中率 (first_step_hit_rate)、Top-1 定位率；
   - 次要指标：端到端修复率安全底线（G3 vs G1 BCa 95% CI）、含提炼总 USD 成本、
     脱路径合格率 / 规则触发率 / 有效命中率，以及自动三路归因诊断。
"""

from __future__ import annotations

import argparse
import json
import math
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
    STAGE2_REPO_STREAMS,
    build_permuted_stream,
    summarize_stage2_streams,
)
from src.evaluation.dag_llm_evaluator import LLMClient, MultiAgentDAGEvaluator
from src.evaluation.localization_memory import (
    DISTILL_MODEL_PRICING_USD_PER_1M,
    LocalizationMemoryManager,
    MemoryMode,
)
from src.evolution.engine import DEFAULT_MODEL_PRICING_USD_PER_1M, compute_workflow_usd_cost
from src.interfaces.schema import WorkflowConfig

OUT_DIR = PROJECT_ROOT / "outputs" / "stage2_cross_task_memory"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "stage2_cross_task_memory"
PARTIAL_FILE = OUT_DIR / "stage2_partial.json"

MODES: tuple[MemoryMode, ...] = ("G0", "G1", "G2", "G3")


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


def load_frozen_repo_search_workflow() -> WorkflowConfig:
    """加载 Exp 9C v2 零先验全场第一的冻结工作流 `wf_minimal_2stage__g0016`（回退 seed_minimal_2stage）。"""
    arch_path = PROJECT_ROOT / "docs" / "results" / "phase9_breakthroughs" / "exp9b_archive_H_seed42.json"
    if arch_path.exists():
        items = json.loads(arch_path.read_text(encoding="utf-8"))
        for obj in items:
            if obj.get("workflow_id") == "wf_minimal_2stage__g0016":
                return WorkflowConfig.model_validate(obj)
        if items:
            return WorkflowConfig.model_validate(items[0])
    return WorkflowConfig.load_yaml(PROJECT_ROOT / "configs" / "seed_minimal_2stage.yaml")


def make_cheap_distill_fn(client: LLMClient) -> Any:
    """使用最廉价梯队模型 deepseek-v4.1-flash 执行题末提炼（G2 与 G3 共享完全相同的函数与单价）。"""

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


def compute_loc_usd(wf: WorkflowConfig, loc_in: int, loc_out: int) -> float:
    """按工作流 localizer 节点模型单价计算定位阶段美元成本。"""
    model_id = "deepseek-v4.1-flash"
    for n in wf.nodes:
        if n.role.value in ("localizer", "planner"):
            model_id = n.model_id
            break
    p_in, p_out = DEFAULT_MODEL_PRICING_USD_PER_1M.get(model_id, (0.40, 1.20))
    return (loc_in * p_in + loc_out * p_out) / 1_000_000.0


def run_single_stream(
    *,
    repo: str,
    seed: int,
    mode: MemoryMode,
    wf: WorkflowConfig,
    f2p: Any,
    client: LLMClient,
) -> Dict[str, Any]:
    """按固定排列顺序连续运行单个仓库的跨题顺序流，每题动态演进并记录全量遥测。"""
    steps = build_permuted_stream(repo, seed)
    mem = LocalizationMemoryManager(
        mode=mode,
        max_rules=8,
        max_inject_rules=2,
        max_note_words=260,
        distill_fn=make_cheap_distill_fn(client) if mode in ("G2", "G3") else None,
    )
    evaluator = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        model_map=HETERO_MODEL_MAP,
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="repo_search",
        localization_memory=mem if mode != "G0" else None,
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
        ltel = dict(evaluator.localization_telemetry.get(tel_key) or {})
        preds = list(ltel.get("predicted_files") or [])
        tcalls = list(ltel.get("tool_calls") or [])
        trig_ids = list(ltel.get("triggered_rule_ids") or [])
        loc_in = int(ltel.get("loc_in_tokens") or 0)
        loc_out = int(ltel.get("loc_out_tokens") or 0)
        loc_steps = int(ltel.get("loc_react_steps") or 0)
        top1 = bool(ltel.get("top1_hit", False))
        top2 = bool(ltel.get("top2_hit", False))
        first_hit = bool(ltel.get("first_step_hit", False))

        # 题末零泄漏更新：严禁传入 oracle_files，只使用 Agent 自身预测是否产出非空补丁 + 最终测试成败
        loc_signal = bool(res_one.resolved) or (len(preds) > 0 and not any(
            getattr(e, "category", "") == "empty_patch" for e in (res_one.failure_evidence or [])
        ))
        distill_info = mem.on_task_complete(
            repo=repo,
            task_id=st.task_id,
            problem_statement=f2p.tasks[st.task_id].problem_statement,
            predicted_files=preds,
            tool_call_log=tcalls,
            triggered_rule_ids=trig_ids,
            final_resolved=bool(res_one.resolved),
            loc_success_signal=loc_signal,
        )

        task_usd, _ = compute_workflow_usd_cost(wf, [res_one], DEFAULT_MODEL_PRICING_USD_PER_1M)
        loc_usd = compute_loc_usd(wf, loc_in, loc_out)
        d_usd = float(distill_info.get("distill_usd", 0.0))

        row = {
            "repo": repo,
            "seed": seed,
            "mode": mode,
            "step_index": st.step_index,
            "task_id": st.task_id,
            "oracle_relpath": st.oracle_relpath,
            "is_seen_file": st.is_seen_file,
            "is_seen_dir": st.is_seen_dir,
            "is_primary_unseen_t_ge2": st.is_primary_eval_step,
            "tool_calls_count": len(tcalls),
            "loc_react_steps": loc_steps,
            "loc_in_tokens": loc_in,
            "loc_out_tokens": loc_out,
            "loc_usd": round(loc_usd, 8),
            "first_step_hit": first_hit,
            "top1_hit": top1,
            "top2_hit": top2,
            "resolved": bool(res_one.resolved),
            "task_usd": round(task_usd, 8),
            "distill_usd": round(d_usd, 8),
            "total_usd_with_distill": round(task_usd + d_usd, 8),
            "triggered_rule_ids": trig_ids,
            "predicted_files": preds[:3],
        }
        rows.append(row)
        print(
            f"  [{repo} s={seed} {mode} t={st.step_index+1}/{len(steps)}] {st.task_id:26s} "
            f"unseen={not st.is_seen_file!s:5s} | calls={len(tcalls)} steps={loc_steps} "
            f"1st={int(first_hit)} top1={int(top1)} res={int(res_one.resolved)} "
            f"loc=${loc_usd:.5f} tot=${task_usd+d_usd:.5f} trig={trig_ids}",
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
    prim_rows = [r for r in all_rows if r["is_primary_unseen_t_ge2"]]
    seen_rows = [r for r in all_rows if r["step_index"] >= 1 and r["is_seen_file"]]
    t5_rows = [r for r in all_rows if r["step_index"] >= 4]

    def _slice_stats(rs: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        n = len(rs)
        if n == 0:
            return {"n": 0}
        return {
            "n": n,
            "avg_tool_calls": round(sum(r["tool_calls_count"] for r in rs) / n, 4),
            "avg_loc_react_steps": round(sum(r["loc_react_steps"] for r in rs) / n, 4),
            "avg_loc_usd": round(sum(r["loc_usd"] for r in rs) / n, 6),
            "first_step_hit_rate": round(sum(1 for r in rs if r["first_step_hit"]) / n, 4),
            "top1_hit_rate": round(sum(1 for r in rs if r["top1_hit"]) / n, 4),
            "top2_hit_rate": round(sum(1 for r in rs if r["top2_hit"]) / n, 4),
            "resolved_rate": round(sum(1 for r in rs if r["resolved"]) / n, 4),
            "avg_task_usd": round(sum(r["task_usd"] for r in rs) / n, 6),
            "avg_total_usd_with_distill": round(sum(r["total_usd_with_distill"] for r in rs) / n, 6),
        }

    # G3 规则统计汇总
    snaps = [rec["memory_snapshot"] for rec in stream_records]
    d_att = sum(s["distill_attempts"] for s in snaps)
    d_acc = sum(s["distill_accepted"] for s in snaps)
    trig_rows = [r for r in all_rows if r["triggered_rule_ids"]]
    trig_hit = [r for r in trig_rows if r["top1_hit"]]
    t_ge2_rows = [r for r in all_rows if r["step_index"] >= 1]

    return {
        "all_steps": _slice_stats(all_rows),
        "primary_t_ge2_unseen_file": _slice_stats(prim_rows),
        "t_ge2_seen_file": _slice_stats(seen_rows),
        "late_t_ge5": _slice_stats(t5_rows),
        "memory_diagnostics": {
            "distill_attempts": d_att,
            "distill_accepted": d_acc,
            "depath_pass_rate": round(d_acc / d_att, 4) if d_att else 0.0,
            "rule_trigger_rate_t_ge2": round(len(trig_rows) / len(t_ge2_rows), 4) if t_ge2_rows else 0.0,
            "rule_triggered_top1_hit_rate": round(len(trig_hit) / len(trig_rows), 4) if trig_rows else 0.0,
            "total_distill_cost_usd": round(sum(s["distill_cost_usd"] for s in snaps), 6),
        },
    }


def paired_task_cluster_metric_test(
    records_a: Sequence[Mapping[str, Any]],
    records_b: Sequence[Mapping[str, Any]],
    metric_key: str,
    subset_filter: str = "primary_t_ge2_unseen_file",
) -> Dict[str, Any]:
    """按 task_id 聚合跨排列种子的连续/布尔指标均差，执行精确符号翻转置换 + BCa 95% CI。"""

    def _by_task(recs: Sequence[Mapping[str, Any]]) -> Dict[str, List[float]]:
        out: Dict[str, List[float]] = {}
        for rec in recs:
            for r in rec["steps"]:
                if subset_filter == "primary_t_ge2_unseen_file" and not r["is_primary_unseen_t_ge2"]:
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


def render_stage2_svg(out_path: Path, agg_by_mode: Mapping[str, Any]) -> None:
    """绘制第二段 G0/G1/G2/G3 在 unseen_file(t>=2) 上的检索步数、定位成本与修复率对比 SVG。"""
    w, h = 760, 380
    modes = ["G0", "G1", "G2", "G3"]
    colors = {"G0": "#64748b", "G1": "#0284c7", "G2": "#d97706", "G3": "#0f766e"}
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{w/2}" y="28" text-anchor="middle" font-family="sans-serif" font-size="15" font-weight="bold" fill="#0f172a">Stage 2 Cross-Task Memory on Unseen Files (t &gt;= 2): G0 vs G1 vs G2 vs G3</text>',
    ]
    panels = [
        ("Avg Tool Calls (lower better)", "avg_tool_calls", 60, 210, False),
        ("First-Step Hit Rate % (higher better)", "first_step_hit_rate", 295, 210, True),
        ("End-to-End Resolved % (safety floor)", "resolved_rate", 530, 210, True),
    ]
    for title, key, x0, pw, is_pct in panels:
        y_base = 310
        bar_h_max = 210
        parts.append(f'<text x="{x0 + pw/2}" y="58" text-anchor="middle" font-family="sans-serif" font-size="12" font-weight="bold" fill="#1e293b">{title}</text>')
        parts.append(f'<line x1="{x0}" y1="{y_base}" x2="{x0+pw}" y2="{y_base}" stroke="#334155" stroke-width="1.2"/>')
        vals = [agg_by_mode[m]["primary_t_ge2_unseen_file"].get(key, 0.0) for m in modes]
        vmax = 1.0 if is_pct else max(max(vals) * 1.25, 1.0)
        bw = 34
        gap = (pw - 4 * bw) / 5.0
        for idx, (m, val) in enumerate(zip(modes, vals)):
            bx = x0 + gap + idx * (bw + gap)
            bh = (val / vmax) * bar_h_max if vmax > 0 else 0
            by = y_base - bh
            parts.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw}" height="{bh:.1f}" rx="4" fill="{colors[m]}"/>')
            lbl = f"{val*100:.1f}%" if is_pct else f"{val:.2f}"
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{by-6:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10.5" fill="#0f172a">{lbl}</text>')
            parts.append(f'<text x="{bx+bw/2:.1f}" y="{y_base+18}" text-anchor="middle" font-family="sans-serif" font-size="11" font-weight="bold" fill="#334155">{m}</text>')
    parts.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(parts), encoding="utf-8")


def build_report_md(summary: Mapping[str, Any]) -> str:
    lines = [
        "# 第二段「同仓库跨题能力发育」最小闭环实验报告（G0 / G1 / G2 / G3）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **基准冻结流**：`{summary['workflow_id']}`（Exp 9C v2 零先验全场第一）｜**数据流**：{summary['repos']} × 排列种子 `{summary['seeds']}`",
        "",
        "---",
        "",
        "## 一、主指标对比（聚焦 `t >= 2` 且 `unseen_file` 全新未修过的文件）",
        "",
        "| 对照组 | 样本数 | 平均工具步数 (`tool_calls` ↓) | ReAct 轮数 (↓) | 定位成本 (`loc_usd` ↓) | 首步命中率 (↑) | Top-1 定位率 (↑) | 端到端修复率 (安全底线) | 含提炼总均价 (USD) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for m in MODES:
        p = summary["by_mode"][m]["primary_t_ge2_unseen_file"]
        if p.get("n", 0) == 0:
            continue
        lines.append(
            f"| **{m}** | {p['n']} | **`{p['avg_tool_calls']:.2f}`** | `{p['avg_loc_react_steps']:.2f}` "
            f"| `${p['avg_loc_usd']:.5f}` | **`{p['first_step_hit_rate']*100:.1f}%`** | `{p['top1_hit_rate']*100:.1f}%` "
            f"| `{p['resolved_rate']*100:.1f}%` | `${p['avg_total_usd_with_distill']:.5f}` |"
        )

    lines += [
        "",
        "## 二、核心配对簇级检验（G3 vs G0 / G1 / G2，`unseen_file, t >= 2`）",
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
            f"| `{label}` | `{rec['mean_a']:.4f}` vs `{rec['mean_b']:.4f}` | **`{rec['mean_diff']:+.4f}`** "
            f"| `{sf['p_two_sided']:.4f}` | `[{ci['low']:+.4f}, {ci['high']:+.4f}]` |"
        )

    g3d = summary["by_mode"]["G3"]["memory_diagnostics"]
    lines += [
        "",
        "## 三、G3 规则质量与三路归因诊断",
        "",
        f"- 脱路径门禁合格率：**`{g3d['depath_pass_rate']*100:.1f}%`**（{g3d['distill_accepted']}/{g3d['distill_attempts']}）",
        f"- `t >= 2` 规则触发率：**`{g3d['rule_trigger_rate_t_ge2']*100:.1f}%`**",
        f"- 触发后 Top-1 有效命中率：**`{g3d['rule_triggered_top1_hit_rate']*100:.1f}%`**",
        f"- G3 全程提炼总成本：**`${g3d['total_distill_cost_usd']:.5f}`**",
        f"- 自动三路归因结论：**{summary['three_way_diagnosis']}**",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="第二段：同仓库跨题顺序流 G0/G1/G2/G3 真机对照实验")
    parser.add_argument("--repos", nargs="+", default=["sympy", "sqlfluff", "requests"])
    parser.add_argument("--seeds", type=int, nargs="+", default=list(STAGE2_PERMUTATION_SEEDS))
    parser.add_argument("--modes", nargs="+", default=list(MODES))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    wf = load_frozen_repo_search_workflow()
    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    client = LLMClient(model_map=HETERO_MODEL_MAP)

    print(f"[STAGE 2 INIT] schema_sha={schema_sha[:12]}, wf={wf.workflow_id}, repos={args.repos}, seeds={args.seeds}", flush=True)
    print(f"[STAGE 2 STREAM SUMMARY] {summarize_stage2_streams(args.seeds)}", flush=True)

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

    # 汇总分析
    by_mode_recs: Dict[str, List[Dict[str, Any]]] = {m: [] for m in MODES}
    for repo in args.repos:
        for sd in args.seeds:
            for m in args.modes:
                rkey = f"{repo}::seed{sd}::{m}"
                if rkey in completed_runs:
                    by_mode_recs[m].append(completed_runs[rkey])

    agg_by_mode = {m: _aggregate_mode(by_mode_recs[m]) for m in MODES if by_mode_recs[m]}

    paired_tests: Dict[str, Any] = {}
    if by_mode_recs["G3"]:
        for other in ("G0", "G1", "G2"):
            if not by_mode_recs[other]:
                continue
            for mkey in ("tool_calls_count", "loc_usd", "first_step_hit", "top1_hit", "resolved", "total_usd_with_distill"):
                paired_tests[f"G3_vs_{other}__{mkey}"] = paired_task_cluster_metric_test(
                    by_mode_recs["G3"], by_mode_recs[other], mkey, subset_filter="primary_t_ge2_unseen_file"
                )

    # 自动三路归因诊断
    diag_msg = "OK: 指标正向推进"
    if "G3" in agg_by_mode and "G1" in agg_by_mode:
        g3_d = agg_by_mode["G3"]["memory_diagnostics"]
        g3_p = agg_by_mode["G3"]["primary_t_ge2_unseen_file"]
        g1_p = agg_by_mode["G1"]["primary_t_ge2_unseen_file"]
        if g3_d["rule_trigger_rate_t_ge2"] < 0.15:
            diag_msg = "路1(触发率<15%): 规则条件粒度仍偏窄，建议放宽通配匹配"
        elif g3_d["rule_triggered_top1_hit_rate"] < 0.30:
            diag_msg = "路2(有效命中<30%): 规则存在噪音/过拟合，建议引入反事实复验入库门禁"
        elif g3_p.get("avg_tool_calls", 99) < g1_p.get("avg_tool_calls", 99) and g3_p.get("avg_total_usd_with_distill", 99) >= g1_p.get("avg_total_usd_with_distill", 0):
            diag_msg = "路3(步数降但总USD持平/上升): 提炼开销摊薄不足，应在更长跨题流(t>=5)上考察净成本"
        elif g3_p.get("avg_tool_calls", 99) <= g1_p.get("avg_tool_calls", 99) and g3_p.get("first_step_hit_rate", 0) >= g1_p.get("first_step_hit_rate", 0):
            diag_msg = "正向验证: G3 在全新未见文件上实现检索提速/首步提准且守住修复率安全底线"
        else:
            diag_msg = "中性/持平: 跨题规则收益尚不显著，需结合日志定位瓶颈"

    summary = {
        "experiment": "stage2_cross_task_localization_memory",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "workflow_id": wf.workflow_id,
        "repos": args.repos,
        "seeds": args.seeds,
        "modes": args.modes,
        "by_mode": agg_by_mode,
        "paired_cluster_tests": paired_tests,
        "three_way_diagnosis": diag_msg,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "stage2_memory_summary.json", summary)
        (d / "stage2_memory_report.md").write_text(md, encoding="utf-8")
        if all(m in agg_by_mode for m in MODES):
            render_stage2_svg(d / "stage2_memory_comparison.svg", agg_by_mode)

    print("\n" + md, flush=True)
    print(f"[STAGE 2 DONE] Saved results to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
