from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.dataset.f2p_patch_evaluator import (
    CROSS_REPO_5_TASK_IDS,
    CROSS_REPO_F2P_TASK_IDS,
    LEGACY_2_TASK_IDS,
    F2PPatchEvaluator,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.evaluation.feedback_provider import AttributedFeedbackProvider
from src.evolution.engine import EngineConfig, EvolutionEngine, load_seed_workflows
from src.interfaces.schema import EvaluationResult, WorkflowConfig

SUITES: dict[str, list[str]] = {
    "2": LEGACY_2_TASK_IDS,
    "5": CROSS_REPO_5_TASK_IDS,
    "12": CROSS_REPO_F2P_TASK_IDS[:12],
    "20": CROSS_REPO_F2P_TASK_IDS,
}


def _invert_unified_diff(bug_patch: str) -> str:
    """将单/多文件、单/多 hunk 的 bug_patch 精确反转为恢复修复补丁，用于零成本验证 F2P precheck -> postcheck。"""
    hunk_re = re.compile(r"^@@\s*-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s*@@(.*)$")
    out: list[str] = []
    for ln in bug_patch.splitlines():
        if ln.startswith(("diff --git ", "--- ", "+++ ")):
            out.append(ln)
            continue
        m = hunk_re.match(ln)
        if m:
            o_start, o_cnt, n_start, n_cnt, tail = (
                m.group(1),
                m.group(2) or "1",
                m.group(3),
                m.group(4) or "1",
                m.group(5) or "",
            )
            out.append(f"@@ -{n_start},{n_cnt} +{o_start},{o_cnt} @@{tail}")
        elif ln.startswith("+"):
            out.append("-" + ln[1:])
        elif ln.startswith("-"):
            out.append("+" + ln[1:])
        else:
            out.append(ln)
    return "\n".join(out) + "\n"


def check_syntax() -> None:
    targets = [
        PROJECT_ROOT / "src/dataset/f2p_patch_evaluator.py",
        PROJECT_ROOT / "src/evaluation/dag_llm_evaluator.py",
        PROJECT_ROOT / "src/evaluation/feedback_provider.py",
    ]
    for path in targets:
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec")
    print("[STEP 1] compile() 语法校验通过:", [str(p.relative_to(PROJECT_ROOT)) for p in targets], flush=True)


def run_pytest() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    print(proc.stdout.strip(), flush=True)
    if proc.stderr.strip():
        print(proc.stderr.strip(), file=sys.stderr, flush=True)
    if proc.returncode != 0:
        raise RuntimeError(f"pytest 失败 (exit={proc.returncode})")
    print("[STEP 2] pytest 全量单元测试通过！", flush=True)


def run_deterministic_smoke(tasks: list[str]) -> dict[str, Any]:
    f2p = F2PPatchEvaluator()
    report: dict[str, Any] = {}
    failed: list[str] = []
    for tid in tasks:
        spec = f2p.tasks[tid]
        empty_res, empty_diag = f2p.evaluate_patch(tid, "", workflow_id="wf_smoke_empty")
        fix_patch = _invert_unified_diff(spec.bug_patch)
        fix_res, fix_diag = f2p.evaluate_patch(tid, fix_patch, workflow_id="wf_smoke_fix")
        ok = bool(
            empty_diag["precheck_failed"]
            and empty_diag["stage"] == "empty_patch"
            and not empty_res.resolved
            and fix_diag["precheck_failed"]
            and fix_diag["patch_applied"]
            and fix_diag["compile_passed"]
            and fix_diag["postcheck_passed"]
            and fix_res.resolved
        )
        report[tid] = {
            "repo": spec.repo_name,
            "target": spec.target_relpath,
            "anchor": spec.anchor_hint,
            "precheck_failed": fix_diag["precheck_failed"],
            "empty_stage": empty_diag["stage"],
            "fix_stage": fix_diag["stage"],
            "ok": ok,
        }
        print(
            f"[SMOKE] {tid:<36} repo={spec.repo_name:<8} precheck_fail={fix_diag['precheck_failed']} "
            f"empty={empty_diag['stage']} fix={fix_diag['stage']} ok={ok}",
            flush=True,
        )
        if not ok:
            failed.append(tid)

    out_file = PROJECT_ROOT / f"outputs/f2p_smoke_{len(tasks)}tasks.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if failed:
        raise RuntimeError(f"确定性 F2P 校验失败任务: {failed}")
    print(f"[SMOKE] 全部 {len(tasks)}/{len(tasks)} 题确定性 F2P precheck->postcheck 校验通过！", flush=True)
    return report


def run_single_tasks(tasks: list[str], out_dir: Path) -> dict[str, Any]:
    wf = WorkflowConfig.load_yaml(PROJECT_ROOT / "configs/baseline_4stage.yaml")
    f2p = F2PPatchEvaluator()
    evaluator = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        max_rounds_cap=2,
        max_out_tokens=2400,
    )
    report: dict[str, Any] = {}
    resolved_cnt = 0
    total_tok = 0
    for tid in tasks:
        t0 = time.time()
        res = evaluator.evaluate(wf, [tid])[0]
        EvaluationResult.model_validate(res.model_dump())
        elapsed = round(time.time() - t0, 2)
        ev_list = [
            {"stage": e.stage, "category": e.category, "message": e.message[:200]}
            for e in (res.failure_evidence or [])
        ]
        if res.resolved:
            resolved_cnt += 1
        total_tok += res.token_usage.total_tokens
        report[tid] = {
            "repo": f2p.tasks[tid].repo_name,
            "resolved": res.resolved,
            "input_tokens": res.token_usage.input_tokens,
            "output_tokens": res.token_usage.output_tokens,
            "total_tokens": res.token_usage.total_tokens,
            "elapsed_s": elapsed,
            "evidence": ev_list,
        }
        print(
            f"[SINGLE] {tid:<36} resolved={str(res.resolved):<5} "
            f"tokens={res.token_usage.input_tokens}+{res.token_usage.output_tokens}={res.token_usage.total_tokens} "
            f"({elapsed}s) evidence={[e['category'] for e in ev_list]}",
            flush=True,
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "workflow_id": wf.workflow_id,
        "total_tasks": len(tasks),
        "resolved_count": resolved_cnt,
        "resolved_rate": round(resolved_cnt / max(1, len(tasks)), 4),
        "avg_tokens": round(total_tok / max(1, len(tasks)), 2),
        "per_task": report,
    }
    (out_dir / "baseline_single_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"[SINGLE] 基线汇总: {resolved_cnt}/{len(tasks)} ({summary['resolved_rate']*100:.1f}%) "
        f"avg_tokens={summary['avg_tokens']}",
        flush=True,
    )
    return summary


def run_multitask_evolution(
    tasks: list[str],
    out_dir: Path,
    generations: int,
    pop_size: int,
    seed: int,
    smoke_test_size: int | None = None,
) -> dict[str, Any]:
    t0 = time.time()
    f2p = F2PPatchEvaluator()
    evaluator = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        max_rounds_cap=2,
        max_out_tokens=2200,
    )
    fb_provider = AttributedFeedbackProvider(token_heavy_threshold=2000.0)
    seeds = load_seed_workflows(PROJECT_ROOT / "configs")
    if not seeds:
        seeds = [WorkflowConfig.load_yaml(PROJECT_ROOT / "configs/baseline_4stage.yaml")]

    cfg = EngineConfig(
        population_size=pop_size,
        generations=generations,
        smoke_test_size=smoke_test_size,
        seed=seed,
    )
    engine = EvolutionEngine(
        evaluator=evaluator,
        task_ids=tasks,
        config=cfg,
        feedback_provider=fb_provider,
    )
    evo = engine.run(seeds)
    elapsed = round(time.time() - t0, 2)

    out_dir.mkdir(parents=True, exist_ok=True)
    for old_f in out_dir.glob("wf_*"):
        if old_f.is_file():
            old_f.unlink()

    evo.archive.save_json(out_dir / "archive_dump.json")

    pareto_members: list[dict[str, Any]] = []
    for ind in evo.archive.members:
        wf: WorkflowConfig = ind.payload
        wf.save_yaml(out_dir / f"{ind.workflow_id}.yaml")
        evals = evo.eval_cache.get(ind.workflow_id, [])
        per_task = [
            {
                "task_id": r.task_id,
                "repo": f2p.tasks[r.task_id].repo_name if r.task_id in f2p.tasks else "unknown",
                "resolved": r.resolved,
                "input_tokens": r.token_usage.input_tokens,
                "output_tokens": r.token_usage.output_tokens,
                "total_tokens": r.token_usage.total_tokens,
                "evidence": [e.category for e in (r.failure_evidence or [])],
            }
            for r in evals
        ]
        per_repo: dict[str, dict[str, int]] = {}
        for pt in per_task:
            st = per_repo.setdefault(pt["repo"], {"resolved": 0, "total": 0})
            st["total"] += 1
            if pt["resolved"]:
                st["resolved"] += 1
        member_doc = {
            "workflow_id": ind.workflow_id,
            "resolved_rate": ind.objectives.resolved_rate,
            "progress_score": round(ind.objectives.progress_score, 4),
            "avg_tokens": ind.objectives.avg_tokens,
            "crowding_distance": None if ind.crowding_distance == float("inf") else ind.crowding_distance,
            "node_roles": [f"{n.agent_id}:{n.role.value}" for n in wf.nodes],
            "lineage": evo.lineage.get(ind.workflow_id, ""),
            "per_repo": per_repo,
            "per_task": per_task,
            "workflow": wf.model_dump(mode="json"),
        }
        (out_dir / f"{ind.workflow_id}.json").write_text(
            json.dumps(member_doc, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        pareto_members.append(member_doc)

    summary = {
        "config": {
            "tasks": tasks,
            "num_tasks": len(tasks),
            "repos": sorted({f2p.tasks[t].repo_name for t in tasks}),
            "generations": generations,
            "population_size": pop_size,
            "smoke_test_size": smoke_test_size,
            "seed": seed,
            "seed_ids": [s.workflow_id for s in seeds],
            "elapsed_s": elapsed,
        },
        "history": [asdict(h) for h in evo.history],
        "lineage": evo.lineage,
        "pareto_front": pareto_members,
    }
    (out_dir / "evolution_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[EVOLVE] {len(tasks)} 题跨仓库进化完成 ({elapsed}s)，前沿成员数={len(pareto_members)}", flush=True)
    for h in evo.history:
        print(
            f"  gen={h.generation} evaluated={h.evaluated} archive_size={h.archive_size} "
            f"archive_new={h.archive_new} best_resolved_rate={h.best_resolved_rate} "
            f"min_avg_tokens={h.min_avg_tokens}",
            flush=True,
        )
    for m in pareto_members:
        print(
            f"  Archive {m['workflow_id']}: rate={m['resolved_rate']} prog={m['progress_score']} "
            f"avg_tokens={m['avg_tokens']} per_repo={m['per_repo']} roles={m['node_roles']} lineage={m['lineage']}",
            flush=True,
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="BugFixMAS 端到端验证与跨仓库多任务进化")
    parser.add_argument("--stage", choices=["smoke", "single", "evolve", "all"], default="all")
    parser.add_argument("--suite", choices=["2", "5", "12", "20"], default="20")
    parser.add_argument("--tasks", nargs="+", default=None)
    parser.add_argument("--generations", type=int, default=2)
    parser.add_argument("--pop-size", type=int, default=3)
    parser.add_argument("--smoke-test-size", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=str, default=None)
    args = parser.parse_args()

    tasks = args.tasks or SUITES[args.suite]
    out_dir = Path(
        args.out_dir
        or (
            PROJECT_ROOT / "outputs/pareto_front_multitask"
            if len(tasks) == 2 and tasks == LEGACY_2_TASK_IDS
            else PROJECT_ROOT / f"outputs/pareto_front_{len(tasks)}tasks"
        )
    )

    check_syntax()
    run_pytest()
    if args.stage in ("smoke", "all"):
        run_deterministic_smoke(tasks)
    if args.stage in ("single", "all"):
        run_single_tasks(tasks, out_dir)
    if args.stage in ("evolve", "all"):
        run_multitask_evolution(
            tasks,
            out_dir,
            generations=args.generations,
            pop_size=args.pop_size,
            seed=args.seed,
            smoke_test_size=args.smoke_test_size,
        )


if __name__ == "__main__":
    main()
