"""Stage 2 v2：失败门控 Repair 记忆模块（R0 / R1 / R2 / R3）全离线单元测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.repair_memory import (
    R1_STATIC_CHECKLIST,
    RepairMemoryManager,
    check_depathized_repair_rule,
    extract_repair_failure_condition,
)


def test_att0_is_strictly_zero_injection_across_all_modes() -> None:
    """硬约束：att0（首轮修复）在 R0/R1/R2/R3 下绝不注入任何记忆，彻底杜绝简单题锚定干扰。"""
    for mode in ("R0", "R1", "R2", "R3"):
        mem = RepairMemoryManager(mode=mode)  # type: ignore[arg-type]
        mem.free_notes.append("some note")
        hint, trigs = mem.build_retry_hint(
            repo="sympy",
            attempt=0,
            feedback_ctx="repro_failed: AssertionError",
            problem_statement="Wrong boundary value",
        )
        assert hint == "" and trigs == []


def test_r1_static_checklist_injects_on_retry_with_zero_distill() -> None:
    calls = []
    mem = RepairMemoryManager(mode="R1", distill_fn=lambda p: (calls.append(p) or "x", 10, 5))
    hint, trigs = mem.build_retry_hint(
        repo="requests",
        attempt=1,
        feedback_ctx="patch_apply:block_failed",
        problem_statement="leading slash bug",
    )
    assert hint == R1_STATIC_CHECKLIST and trigs == ["R1_STATIC"]
    st = mem.on_task_complete(
        repo="requests",
        task_id="r1",
        target_relpath="src/requests/adapters.py",
        problem_statement="leading slash bug",
        att0_failed=True,
        att0_failure_reason="patch_apply:block_failed",
        triggered_rule_ids=trigs,
        final_resolved=True,
        repro_verified=True,
    )
    assert st["distill_in_tokens"] == 0 and len(calls) == 0


def test_r3_depath_and_desymbol_gates_block_leaks() -> None:
    good = {
        "condition": {"failure_stage": "repro_assertion", "bug_pattern": "boundary_or_edge"},
        "action": [
            {"primitive": "trace_repro_assertion", "hint": "verify failing edge case branch before patching"},
            {"primitive": "check_boundary_inputs", "hint": "guard leading delimiter and empty strings"},
        ],
        "rationale": "Abstract retry rule checking boundary logic before writing edits.",
    }
    ok, reason = check_depathized_repair_rule(
        good,
        forbidden_paths=["src/requests/utils.py"],
        forbidden_symbols=["should_bypass_proxies"],
    )
    assert ok, reason

    # 1. 含具体题面函数名泄漏 -> 拒收
    bad_sym = json.loads(json.dumps(good))
    bad_sym["rationale"] = "Fix should_bypass_proxies domain boundary check."
    ok, reason = check_depathized_repair_rule(
        bad_sym, forbidden_symbols=["should_bypass_proxies"]
    )
    assert not ok and "issue_symbol_leak" in reason

    # 2. 含路径或补丁标记 -> 拒收
    bad_patch = json.loads(json.dumps(good))
    bad_patch["action"][0]["hint"] = "emit <<<OLD without line 120"
    ok, reason = check_depathized_repair_rule(bad_patch)
    assert not ok and "leak" in reason

    # 3. 非法原语 -> 拒收
    bad_prim = json.loads(json.dumps(good))
    bad_prim["action"][0]["primitive"] = "rewrite_whole_repo"
    ok, reason = check_depathized_repair_rule(bad_prim)
    assert not ok and "disallowed_primitive" in reason


def test_r3_rescue_distill_trigger_and_strength_eviction() -> None:
    rule_json = json.dumps(
        {
            "condition": {"failure_stage": "format_or_empty", "bug_pattern": "any"},
            "action": [
                {"primitive": "strip_line_numbers_in_old", "hint": "omit line numbers from verbatim lines"},
                {"primitive": "minimal_exact_old_block", "hint": "keep block to 3-8 exact lines"},
            ],
            "rationale": "Avoid empty patch mismatch on retry.",
        }
    )
    mem = RepairMemoryManager(mode="R3", max_rules=4, distill_fn=lambda p: (rule_json, 100, 50))

    # att0 未失败且无冷启动需求时，如果失败任务不提炼
    mem.on_task_complete(
        repo="sqlfluff",
        task_id="fail_only",
        target_relpath="src/sqlfluff/core/errors.py",
        problem_statement="some bug",
        att0_failed=True,
        att0_failure_reason="empty_patch",
        triggered_rule_ids=[],
        final_resolved=False,
        repro_verified=False,
    )
    assert len(mem.rules) == 0

    # 反转救回轨迹 (att0_failed=True -> final_resolved=True) 触发提炼入库
    mem.on_task_complete(
        repo="sqlfluff",
        task_id="rescue_1",
        target_relpath="src/sqlfluff/core/errors.py",
        problem_statement="some bug",
        att0_failed=True,
        att0_failure_reason="patch_apply:block_failed",
        triggered_rule_ids=[],
        final_resolved=True,
        repro_verified=True,
    )
    assert len(mem.rules) == 1 and mem.rules[0].rule_id == "rep_01"
    assert mem.distill_from_rescue == 1

    # 新题 att1 遇到 empty_patch 命中触发
    hint, trigs = mem.build_retry_hint(
        repo="sqlfluff",
        attempt=1,
        feedback_ctx="patch_apply:empty_delta_diff",
        problem_statement="another bug",
    )
    assert trigs == ["rep_01"] and "strip_line_numbers_in_old" in hint

    # 连续 3 次二次仍败：strength 1.5 - 0.5*3 = 0.0 -> 自动淘汰
    for i in range(3):
        mem.on_task_complete(
            repo="sqlfluff",
            task_id=f"f{i}",
            target_relpath="src/sqlfluff/cli/commands.py",
            problem_statement="another bug",
            att0_failed=True,
            att0_failure_reason="patch_apply:empty_delta_diff",
            triggered_rule_ids=["rep_01"],
            final_resolved=False,
            repro_verified=False,
        )
    assert len(mem.rules) == 0


def test_extract_repair_failure_condition() -> None:
    c1 = extract_repair_failure_condition("patch_apply:block_failed", "leading slash bug")
    assert c1 == {"failure_stage": "format_or_empty", "bug_pattern": "boundary_or_edge"}
    c2 = extract_repair_failure_condition("repro_failed: AssertionError: expected True", "wrong return value")
    assert c2 == {"failure_stage": "repro_assertion", "bug_pattern": "logic_or_math"}
    c3 = extract_repair_failure_condition("TypeError: bad operand", "subclass config keyword")
    assert c3 == {"failure_stage": "runtime_exception", "bug_pattern": "type_or_api"}
