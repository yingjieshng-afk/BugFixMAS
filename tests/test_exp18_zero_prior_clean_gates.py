"""Exp 18 零先验严格盲测三道验收门单元测试（输入契约、可见性契约、隔离契约）。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from src.dataset.cross_repo_native_historical_tasks import NATIVE_HIST_HOLDOUT_15_IDS
from src.dataset.native_holdout_ext20_tasks import (
    NATIVE_HIST_HOLDOUT_35_IDS,
    NATIVE_HOLDOUT_EXT20_SPECS_RAW,
    build_f2p_evaluator_with_native_55,
)
from src.evaluation.dag_llm_evaluator import (
    MultiAgentDAGEvaluator,
    strip_synthetic_path_prefix,
)
from src.evaluation.repo_search_tools import hidden_test_names_from_patch
from src.evolution.engine import load_seed_workflows
from scripts.run_phase5_experiments import build_single_agent_workflow
from scripts.run_stage2_v2_repair_memory import load_frozen_evolved_tester_workflow

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SCHEMA_SHA256 = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"


def test_exp18_gate1_input_contract_exact_20_stripped() -> None:
    """Gate 1：断言恰好剥离 20 道 EXT20 模板前缀，ORIG15 逐字节不变，EXT20 剩余文本不含精确 target_relpath。"""
    f2p = build_f2p_evaluator_with_native_55(
        repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=15
    )
    orig15_set = set(NATIVE_HIST_HOLDOUT_15_IDS)
    ext20_raw_map = {x["task_id"]: x for x in NATIVE_HOLDOUT_EXT20_SPECS_RAW}

    assert len(NATIVE_HIST_HOLDOUT_35_IDS) == 35
    assert "requests__requests-c74ea7cf" in NATIVE_HIST_HOLDOUT_35_IDS

    stripped_count = 0
    for tid in NATIVE_HIST_HOLDOUT_35_IDS:
        spec = f2p.tasks[tid]
        raw_prob = (spec.problem_statement or "").strip()
        cleaned, did_strip = strip_synthetic_path_prefix(raw_prob)
        if tid in orig15_set:
            assert not did_strip, f"ORIG15 task {tid} must not be stripped"
            assert cleaned == raw_prob, f"ORIG15 task {tid} changed byte content"
            assert spec.target_relpath not in cleaned, f"ORIG15 task {tid} unexpectedly contains target_relpath"
        else:
            stripped_count += int(did_strip)
            assert did_strip, f"EXT20 task {tid} failed to match synthetic prefix"
            assert "Native historical bug fix in `" not in cleaned
            assert spec.target_relpath not in cleaned, f"EXT20 cleaned text still leaks {spec.target_relpath}"
            assert len(cleaned) >= 15
            # 验证剥离结果逐字节等于原构造前缀之后的标题文本
            expected_prefix = f"Native historical bug fix in `{spec.repo_name}` (`{spec.target_relpath}`): "
            assert raw_prob.startswith(expected_prefix)
            assert cleaned == raw_prob[len(expected_prefix):].strip()
            assert tid in ext20_raw_map

    assert stripped_count == 20


def test_exp18_gate2_visibility_contract_zero_evaluator_injection() -> None:
    """Gate 2：验证 repo_search + strip_synthetic_path_prefix=True 时，evaluator 不向任何节点注入答案路径/锚点/隐藏测试。"""
    f2p = build_f2p_evaluator_with_native_55(
        repos_dir=str(PROJECT_ROOT / "dataset" / "repos"), timeout_sec=15
    )
    tid = "sympy__sympy-cb1e66de"
    spec = f2p.tasks[tid]
    raw_meta = next(x for x in NATIVE_HOLDOUT_EXT20_SPECS_RAW if x["task_id"] == tid)
    fix_commit = str(raw_meta.get("fix_commit") or "")
    hidden_names = hidden_test_names_from_patch(spec.test_patch or "")
    assert hidden_names, "Expected hidden test names from test_patch"

    captured_prompts: list[tuple[str, str]] = []

    class _CapturingClient:
        def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
            user_txt = "\n".join(str(m.get("content", "")) for m in messages)
            node_id = str(kwargs.get("node_id", ""))
            captured_prompts.append((node_id, user_txt))
            if "FINAL_LOCALIZATION" in user_txt:
                return {
                    "content": "FINAL_LOCALIZATION:\nCANDIDATE_FILE: sympy/core/basic.py\nSYMBOL: Basic\nLINE: 1",
                    "input_tokens": 100,
                    "output_tokens": 20,
                }
            if "repro_tester" in user_txt:
                return {
                    "content": "```python\nassert False\n```",
                    "input_tokens": 80,
                    "output_tokens": 15,
                }
            return {
                "content": "<<<FILE: sympy/core/basic.py\n<<<OLD\nNON_EXISTENT\n===\nNON_EXISTENT2\n>>>NEW",
                "input_tokens": 90,
                "output_tokens": 15,
            }

    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=_CapturingClient(),
        strict_single_writer=True,
        enable_repro_test=True,
        localization_mode="repo_search",
        strip_synthetic_path_prefix=True,
    )

    wf_h = load_frozen_evolved_tester_workflow()
    wf_a = build_single_agent_workflow()
    ev.evaluate(wf_h, [tid])
    ev.evaluate(wf_a, [tid])

    assert len(captured_prompts) >= 2
    for node_id, prompt_txt in captured_prompts:
        assert "Native historical bug fix in `" not in prompt_txt, f"Synthetic prefix leaked into {node_id}"
        assert spec.target_relpath not in prompt_txt, f"target_relpath leaked into {node_id}"
        assert (spec.anchor_hint or "") not in prompt_txt, f"anchor_hint leaked into {node_id}"
        if fix_commit:
            assert fix_commit not in prompt_txt, f"fix_commit leaked into {node_id}"
        for hname in hidden_names:
            assert hname not in prompt_txt, f"hidden test {hname} leaked into {node_id}"


def test_exp18_gate3_isolation_and_schema_integrity() -> None:
    """Gate 3：验证 schema.py 冻结哈希零改动、静态基线 B2 可对齐全部节点至同轻量模型。"""
    sha = hashlib.sha256((PROJECT_ROOT / "src/interfaces/schema.py").read_bytes()).hexdigest()
    assert sha == EXPECTED_SCHEMA_SHA256

    seeds = {s.workflow_id: s for s in load_seed_workflows(PROJECT_ROOT / "configs")}
    wf_b2 = seeds["wf_minimal_2stage"]
    wf_h = load_frozen_evolved_tester_workflow()
    assert wf_b2.feedback_policy.max_outer_retries == wf_h.feedback_policy.max_outer_retries == 1
    assert all(n.model_id == "Qwen3-8B" for n in wf_h.nodes)


def test_advisor_ip_leak_guardrail_blocks_core_code_and_identifiers() -> None:
    """确认外部 GPT 顾问脚本强制拦截核心源码文件、私有标识符与密钥，放行纯脱敏统计问题。"""
    import pytest
    from scripts.ask_gpt_advisor import assert_prompt_sanitized

    assert_prompt_sanitized("In a 35-task x 3-run paired 2x2 experiment, should we use Holm adjustment?")
    with pytest.raises(ValueError, match="BLOCKED"):
        assert_prompt_sanitized("Please review class MultiAgentDAGEvaluator")
    with pytest.raises(ValueError, match="BLOCKED"):
        assert_prompt_sanitized("general question", prompt_file="src/evaluation/dag_llm_evaluator.py")
    with pytest.raises(ValueError, match="BLOCKED"):
        assert_prompt_sanitized("Analyze BugFixMAS architecture")
