#!/usr/bin/env python3
r"""Exp 20A：跨模型家族外部泛化验证（`gpt-6.2-sol` 零先验三臂交错对照，35 任务 × 3 轮 × 3 臂 = 315 题次）。

预注册协议（与 Exp 18 严格共享同一脱路径盲测视图 `corpus_sha = 01e155f0310088e4`）：
1. **跨模型家族动机**：Exp 14–19 均基于 Qwen / DashScope 系列模型；本实验切换至完全不同的 `gpt-6.2-sol` 模型家族，
   检验零先验多跳 ReAct 检索相对关键词 grep 的端到端收益，以及 `repro_tester` 3 节点流相对同模型主动静态 2 阶段流 `StaticB2_ReAct`
   在更强模型家族下的表现差异。
2. **数据隐私与防外泄红线**：
   - 发往 `gpt-6.2-sol` 的全部提示词仅包含公开开源仓库（`sympy/sqlfluff/requests/astropy`）代码片段与通用角色指令，
     绝不含项目私有源码、进化算子或内部标识符；
   - API 凭据严格从 gitignored `.env` 的 `GPT_ADVISOR_BASE_URL` / `GPT_ADVISOR_API_KEY` 读取，零硬编码。
3. **三臂交错执行（同模型、同 2R、同 6000 token 预算、同 `strip_synthetic_path_prefix=True`）**：
   - `Sol_Z0_KeywordGrep`    : 关键词 grep 单智能体锚点基线（`wf_single_agent`）
   - `Sol_Z0b_StaticB2_ReAct`: 主动静态 2 阶段 ReAct 基线（`localizer -> repair`, 2R, 无 `repro_tester`）
   - `Sol_H_Legacy_2R`       : 进化 3 节点 ReAct + `repro_tester`（`localizer -> repair -> tester`, 2R, Legacy）
4. **预注册唯一主终点与两项 Holm 校正主检验（按来源层 `ORIG15` / `EXT20_stripped` 任务级配对 Bootstrap 95% CI）**：
   - Primary 1：`Sol_Z0b_StaticB2_ReAct - Sol_Z0_KeywordGrep`（跨模型家族验证多跳 ReAct 检索端到端盲修净收益）
   - Primary 2：`Sol_H_Legacy_2R - Sol_Z0b_StaticB2_ReAct`（检验更强模型家族下 `repro_tester` 3 节点流相对主动 2 阶段流的净差异）

物理隔离铁律：仅读写 `outputs/exp20a_cross_family_zero_prior_gpt_sol/` 与 `docs/results/exp20a_cross_family_zero_prior_gpt_sol/`。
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
import urllib.error
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.ask_gpt_advisor import load_advisor_env
from scripts.recheck_phase9_cluster_stats import (
    assert_schema_contract_integrity,
    exact_sign_flip_permutation_test,
)
from scripts.run_exp18_zero_prior_clean import (
    ORIG15_SET,
    build_aligned_static_b2_workflow,
    build_and_verify_input_manifest,
    holm_bonferroni_adjust,
    stratified_paired_bootstrap_ci,
)
from scripts.run_phase5_experiments import build_single_agent_workflow
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator

OUT_DIR = PROJECT_ROOT / "outputs" / "exp20a_cross_family_zero_prior_gpt_sol"
DOCS_DIR = PROJECT_ROOT / "docs" / "results" / "exp20a_cross_family_zero_prior_gpt_sol"
PARTIAL_FILE = OUT_DIR / "exp20a_gpt_sol_partial.json"

ARM_ORDER = (
    "Sol_Z0_KeywordGrep",
    "Sol_Z0b_StaticB2_ReAct",
    "Sol_H_Legacy_2R",
)


class GPT62SolClient:
    """面向开源代码评测的 gpt-6.2-sol 轻量适配器（零密钥硬编码，仅传公开仓库片段与通用指令）。"""

    def __init__(self, model_name: str = "", timeout: float = 120.0) -> None:
        env = load_advisor_env()
        self.base_url = env.get("GPT_ADVISOR_BASE_URL", "").rstrip("/")
        self.api_key = env.get("GPT_ADVISOR_API_KEY", "")
        if not self.base_url or not self.api_key:
            raise RuntimeError("Missing GPT_ADVISOR_BASE_URL or GPT_ADVISOR_API_KEY in .env")
        self.model = model_name or env.get("GPT_ADVISOR_SOL_MODEL", "gpt-6.2-sol")
        self.timeout = float(timeout)
        self.model_map = {
            "Qwen3-8B": self.model,
            "DeepSeek-V4-Flash": self.model,
            "Qwen-Max": self.model,
        }

    def chat(
        self,
        messages: list[dict[str, Any]],
        model: str | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        cap = int(max_tokens) if (max_tokens is not None and int(max_tokens) > 0) else 2048
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_completion_tokens": cap,
        }
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "CodeBenchEval/1.0",
        }
        last_err: Exception | None = None
        for attempt_idx in range(4):
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                choices = raw.get("choices") or []
                content = ""
                if choices:
                    msg = choices[0].get("message") or {}
                    c = msg.get("content") or ""
                    if isinstance(c, list):
                        c = "".join(str(p.get("text", "")) for p in c if isinstance(p, dict))
                    content = str(c)
                usage = raw.get("usage") or {}
                return {
                    "content": content,
                    "input_tokens": int(usage.get("prompt_tokens", 0) or 0),
                    "output_tokens": int(usage.get("completion_tokens", 0) or 0),
                    "model": self.model,
                }
            except urllib.error.HTTPError as he:
                last_err = he
                if he.code in {408, 429, 500, 502, 503, 504} and attempt_idx < 3:
                    time.sleep(3.0 * (attempt_idx + 1))
                    continue
                raise
            except Exception as exc:
                last_err = exc
                if attempt_idx < 3:
                    time.sleep(3.0 * (attempt_idx + 1))
                    continue
        assert last_err is not None
        raise last_err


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


def _summarize_subset(
    records: Mapping[str, Mapping[str, Any]],
    arm: str,
    tids: Sequence[str],
    repeats: int,
) -> tuple[Dict[str, Any], Dict[str, float], Dict[str, float]]:
    per_rep_res: List[float] = []
    per_rep_t1: List[float] = []
    all_rows: List[Mapping[str, Any]] = []
    t_res: Dict[str, List[float]] = defaultdict(list)
    t_tok: Dict[str, List[float]] = defaultdict(list)
    for r_i in range(1, repeats + 1):
        rrows = [records[f"rep{r_i}::{arm}::{tid}"] for tid in tids]
        per_rep_res.append(sum(1 for x in rrows if x["resolved"]) / len(rrows))
        per_rep_t1.append(sum(1 for x in rrows if x["top1_hit"]) / len(rrows))
        all_rows.extend(rrows)
        for x in rrows:
            t_res[x["task_id"]].append(float(x["resolved"]))
            t_tok[x["task_id"]].append(float(x["total_tokens"]))
    tot_n = len(all_rows)
    tot_res = sum(1 for x in all_rows if x["resolved"])
    tot_t1 = sum(1 for x in all_rows if x["top1_hit"])
    tot_in = sum(int(x["prompt_tokens"]) for x in all_rows)
    tot_out = sum(int(x["completion_tokens"]) for x in all_rows)
    stat = {
        "total_trials": tot_n,
        "total_resolved": tot_res,
        "resolved_rate_mean": round(tot_res / tot_n, 6) if tot_n else 0.0,
        "resolved_rate_sd": round(_run_sd(per_rep_res), 6),
        "per_repeat_resolved_rates": [round(x, 4) for x in per_rep_res],
        "total_top1": tot_t1,
        "top1_rate_mean": round(tot_t1 / tot_n, 6) if tot_n else 0.0,
        "top1_rate_sd": round(_run_sd(per_rep_t1), 6),
        "compile_fail_count": sum(1 for x in all_rows if x["compile_failed"]),
        "empty_patch_count": sum(1 for x in all_rows if x["empty_patch"]),
        "avg_prompt_tokens": round(tot_in / tot_n, 1) if tot_n else 0.0,
        "avg_completion_tokens": round(tot_out / tot_n, 1) if tot_n else 0.0,
        "avg_total_tokens": round((tot_in + tot_out) / tot_n, 1) if tot_n else 0.0,
    }
    return (
        stat,
        {tid: sum(t_res[tid]) / len(t_res[tid]) for tid in tids},
        {tid: sum(t_tok[tid]) / len(t_tok[tid]) for tid in tids},
    )


def build_report_md(summary: Mapping[str, Any]) -> str:
    arms = summary["by_arm"]
    rep_n = int(summary["repeats"])
    per_arm_n = rep_n * int(summary["m_tasks"])
    lines = [
        f"# Exp 20A：跨模型家族外部泛化验证报告（`{summary['model']}` 零先验三臂交错，35 任务 × {rep_n} 轮 = {per_arm_n * len(arms)} 题次）",
        "",
        f"> **生成时间**：{summary['generated_at_utc']}  ",
        f"> **契约校验**：`src/interfaces/schema.py` SHA-256 = `{summary['schema_sha256']}`（零改动）  ",
        f"> **盲测视图一致性**：与 Exp 18 共享完全相同的脱路径语料哈希 `{summary['corpus_sha256'][:16]}`（剥离 20/35 人工路径前缀，保留 `requests__requests-c74ea7cf` 于主分母）。  ",
        "> **统计口径**：比率直接由原始计数 `total_resolved / total_trials` 舍入至一位小数，`±` 为运行间样本标准差（SD），区间为按来源分层任务级配对 Bootstrap 95% CI。",
        "",
        "---",
        "",
        f"## 一、全集 35 题三臂主表（`{summary['model']}`，每臂 `N = {per_arm_n}`）",
        "",
        "| 实验臂 | **Blind Resolve (Mean ± SD)** | 总通过 | 逐轮明细 | Top-1 (Mean ± SD) | `cf` | `empty` | 均输入 Tok | 均输出 Tok |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in arms:
            continue
        r = arms[arm]
        res_pct = (r["total_resolved"] / r["total_trials"]) * 100.0
        t1_pct = (r["total_top1"] / r["total_trials"]) * 100.0
        per_rep = " / ".join(f"{x*100:.1f}%" for x in r["per_repeat_resolved_rates"])
        lines.append(
            f"| **{arm}** | **`{res_pct:.1f}% ± {r['resolved_rate_sd']*100:.1f}%`** "
            f"| `{r['total_resolved']}/{r['total_trials']}` | `{per_rep}` "
            f"| `{t1_pct:.1f}% ± {r['top1_rate_sd']*100:.1f}%` "
            f"| `{r['compile_fail_count']}` | `{r['empty_patch_count']}` "
            f"| `{r['avg_prompt_tokens']:.0f}` | `{r['avg_completion_tokens']:.0f}` |"
        )

    lines += [
        "",
        "## 二、预注册两项确认性主检验（唯一主终点：Blind Resolve，Holm-Bonferroni 校正）",
        "",
        "| 预注册主检验 | 科学问题 | Δ Blind Resolve | 胜/平/负 | 原始双尾 $p$ | **Holm 校正 $p$** | 分层任务级 Bootstrap 95% CI |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    pdesc = {
        "Sol_Z0b_StaticB2_ReAct_vs_Sol_Z0_KeywordGrep": "跨模型家族验证：多跳 ReAct 检索相对关键词 grep 的端到端盲修净收益",
        "Sol_H_Legacy_2R_vs_Sol_Z0b_StaticB2_ReAct": "跨模型家族检验：进化 3 节点 + `repro_tester` 相对同模型主动 2 阶段 ReAct 流净差",
    }
    for k, rec in summary["primary_confirmatory_tests"].items():
        ci = rec["stratified_bootstrap_95_ci"]
        lines.append(
            f"| `{k}` | {pdesc.get(k, '—')} | **`{rec['delta_pp']:+.2f} pp`** "
            f"| `{rec['wins']}/{rec['ties']}/{rec['losses']}` "
            f"| `{rec['p_two_sided_raw']:.4f}` | **`{rec['p_two_sided_holm']:.4f}`** "
            f"| `[{ci['low']*100:+.2f}, {ci['high']*100:+.2f}]pp` |"
        )

    lines += [
        "",
        "## 三、按任务来源分层结果（描述性：`ORIG15` vs `EXT20_stripped`）",
        "",
        "| 实验臂 | `ORIG15` Top-1 | `ORIG15` Blind Resolve | `EXT20_stripped` Top-1 | `EXT20_stripped` Blind Resolve |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for arm in ARM_ORDER:
        if arm not in arms:
            continue
        s1 = summary["by_source_stratum"]["ORIG15"][arm]
        s2 = summary["by_source_stratum"]["EXT20_stripped"][arm]
        lines.append(
            f"| **{arm}** | `{s1['total_top1']}/{s1['total_trials']} ({s1['top1_rate_mean']*100:.1f}%)` "
            f"| **`{s1['total_resolved']}/{s1['total_trials']} ({s1['resolved_rate_mean']*100:.1f}%)`** "
            f"| `{s2['total_top1']}/{s2['total_trials']} ({s2['top1_rate_mean']*100:.1f}%)` "
            f"| **`{s2['total_resolved']}/{s2['total_trials']} ({s2['resolved_rate_mean']*100:.1f}%)`** |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exp 20A: Cross-model-family zero-prior validation with gpt-6.2-sol")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arms", nargs="+", default=list(ARM_ORDER))
    args = parser.parse_args()

    schema_sha = assert_schema_contract_integrity()
    t0 = time.time()
    holdout_ids = list(NATIVE_HIST_HOLDOUT_35_IDS)
    orig15_ids = [t for t in holdout_ids if t in ORIG15_SET]
    ext20_ids = [t for t in holdout_ids if t not in ORIG15_SET]

    f2p = build_f2p_evaluator_with_native_55(repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=30)
    manifest = build_and_verify_input_manifest(f2p, holdout_ids, schema_sha)

    client = GPT62SolClient(timeout=120.0)
    wf_a = build_single_agent_workflow()
    wf_b2 = build_aligned_static_b2_workflow()
    wf_h2 = load_frozen_evolved_tester_workflow()

    def _make_ev() -> MultiAgentDAGEvaluator:
        return MultiAgentDAGEvaluator(
            f2p_evaluator=f2p,
            llm_client=client,
            model_map=client.model_map,
            strict_single_writer=True,
            enable_repro_test=True,
            localization_mode="repo_search",
            strip_synthetic_path_prefix=True,
            non_destructive_repro_guard=False,
        )

    arm_cfgs = {
        "Sol_Z0_KeywordGrep": (wf_a, _make_ev()),
        "Sol_Z0b_StaticB2_ReAct": (wf_b2, _make_ev()),
        "Sol_H_Legacy_2R": (wf_h2, _make_ev()),
    }

    partial: Dict[str, Any] = {}
    if PARTIAL_FILE.exists():
        try:
            partial = json.loads(PARTIAL_FILE.read_text(encoding="utf-8"))
        except Exception:
            partial = {}
    records: Dict[str, Any] = dict(partial.get("records") or {})

    run_arms = [a for a in ARM_ORDER if a in args.arms]
    total = args.repeats * len(holdout_ids) * len(run_arms)
    print(
        f"[EXP 20A CROSS-FAMILY INIT] model={client.model}, schema_sha={schema_sha[:12]}, "
        f"corpus_sha={manifest['cleaned_corpus_sha256'][:12]}, M={len(holdout_ids)}, repeats={args.repeats}, arms={run_arms}",
        flush=True,
    )

    done = 0
    for rep_idx in range(1, args.repeats + 1):
        for t_idx, tid in enumerate(holdout_ids, 1):
            for arm in run_arms:
                done += 1
                rkey = f"rep{rep_idx}::{arm}::{tid}"
                if rkey in records:
                    continue
                wf, ev = arm_cfgs[arm]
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
                    "source_stratum": "ORIG15" if tid in ORIG15_SET else "EXT20_stripped",
                    "top1_hit": bool(ltel.get("top1_hit", False)),
                    "top2_hit": bool(ltel.get("top2_hit", False)),
                    "resolved": bool(res_one.resolved),
                    "compile_failed": (not res_one.resolved) and ("compile_failed" in ev_cats),
                    "empty_patch": (not res_one.resolved) and ("empty_patch" in ev_cats),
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
                    f"  [{done:3d}/{total}] r{rep_idx} {t_idx:2d}/35 {arm:23s} {tid:26s} "
                    f"t1={int(rec['top1_hit'])} res={int(rec['resolved'])} cf={int(rec['compile_failed'])} tok={in_tok}+{out_tok}",
                    flush=True,
                )

    by_arm: Dict[str, Any] = {}
    t_res_map: Dict[str, Dict[str, float]] = {}
    by_source: Dict[str, Dict[str, Any]] = {"ORIG15": {}, "EXT20_stripped": {}}
    for arm in run_arms:
        st, tres, _ = _summarize_subset(records, arm, holdout_ids, args.repeats)
        by_arm[arm] = st
        t_res_map[arm] = tres
        by_source["ORIG15"][arm], _, _ = _summarize_subset(records, arm, orig15_ids, args.repeats)
        by_source["EXT20_stripped"][arm], _, _ = _summarize_subset(records, arm, ext20_ids, args.repeats)

    primary_specs = [
        ("Sol_Z0b_StaticB2_ReAct_vs_Sol_Z0_KeywordGrep", "Sol_Z0b_StaticB2_ReAct", "Sol_Z0_KeywordGrep"),
        ("Sol_H_Legacy_2R_vs_Sol_Z0b_StaticB2_ReAct", "Sol_H_Legacy_2R", "Sol_Z0b_StaticB2_ReAct"),
    ]
    raw_p: Dict[str, float] = {}
    primary_tests: Dict[str, Any] = {}
    for pname, a, b in primary_specs:
        if a not in t_res_map or b not in t_res_map:
            continue
        dmap = {tid: t_res_map[a][tid] - t_res_map[b][tid] for tid in holdout_ids}
        ds = [dmap[tid] for tid in holdout_ids]
        sf = exact_sign_flip_permutation_test(ds, max_exact_m=16, seed=42)
        raw_p[pname] = float(sf["p_two_sided"])
        primary_tests[pname] = {
            "delta_pp": round(sum(ds) / len(ds) * 100.0, 2),
            "wins": sum(1 for d in ds if d > 1e-9),
            "ties": sum(1 for d in ds if abs(d) <= 1e-9),
            "losses": sum(1 for d in ds if d < -1e-9),
            "p_two_sided_raw": round(float(sf["p_two_sided"]), 6),
            "p_two_sided_holm": None,
            "stratified_bootstrap_95_ci": stratified_paired_bootstrap_ci(
                dmap, orig15_ids, ext20_ids, n_boot=10_000, seed=42
            ),
        }
    for pname, adj_p in holm_bonferroni_adjust(raw_p).items():
        primary_tests[pname]["p_two_sided_holm"] = adj_p

    summary = {
        "experiment": "exp20a_cross_family_zero_prior_gpt_sol",
        "model": client.model,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_sha256": schema_sha,
        "corpus_sha256": manifest["cleaned_corpus_sha256"],
        "m_tasks": len(holdout_ids),
        "repeats": args.repeats,
        "by_arm": by_arm,
        "by_source_stratum": by_source,
        "primary_confirmatory_tests": primary_tests,
        "elapsed_sec": round(time.time() - t0, 2),
    }

    md = build_report_md(summary)
    for d in (OUT_DIR, DOCS_DIR):
        _atomic_write_json(d / "exp20a_gpt_sol_summary.json", summary)
        (d / "exp20a_gpt_sol_report.md").write_text(md, encoding="utf-8")

    print("\n" + md, flush=True)
    print(f"[EXP 20A DONE] Saved to {DOCS_DIR} in {summary['elapsed_sec']}s", flush=True)


if __name__ == "__main__":
    main()
