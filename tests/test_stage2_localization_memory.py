"""第二段增量定位记忆模块（G0 / G1 / G2 / G3）全离线单元测试。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.localization_memory import (
    LocalizationMemoryManager,
    check_depathized_rule,
    extract_localization_condition,
)


def test_g0_is_zero_overhead_noop() -> None:
    calls = []
    mem = LocalizationMemoryManager(mode="G0", distill_fn=lambda p: (calls.append(p) or "{}", 10, 5))
    hint, trigs = mem.build_prompt_hint(
        repo="sympy",
        problem_statement="Wrong output in `SparseMatrix.solve`",
        react_step=0,
        search_observations=[],
        tool_call_log=[],
    )
    assert hint == "" and trigs == []
    st = mem.on_task_complete(
        repo="sympy",
        task_id="t1",
        problem_statement="Wrong output",
        predicted_files=["sympy/matrices/sparse.py"],
        tool_call_log=["search_code('solve') -> hit"],
        triggered_rule_ids=[],
        final_resolved=True,
        loc_success_signal=True,
    )
    assert st["distill_in_tokens"] == 0 and len(calls) == 0


def test_g1_tracks_hot_paths_without_llm_distill() -> None:
    calls = []
    mem = LocalizationMemoryManager(mode="G1", distill_fn=lambda p: (calls.append(p) or "note", 10, 5))
    mem.on_task_complete(
        repo="requests",
        task_id="r1",
        problem_statement="bug",
        predicted_files=["src/requests/utils.py"],
        tool_call_log=["search_code('proxy') -> ok"],
        triggered_rule_ids=[],
        final_resolved=True,
        loc_success_signal=True,
    )
    hint0, trigs0 = mem.build_prompt_hint(
        repo="requests",
        problem_statement="another bug",
        react_step=0,
        search_observations=[],
        tool_call_log=[],
    )
    assert "src/requests/utils.py (1x)" in hint0
    assert trigs0 == []
    assert len(calls) == 0  # G1 严禁调用 LLM 提炼


def test_g2_free_notes_respect_word_budget_cap() -> None:
    long_note = " ".join(f"word{i}" for i in range(120))
    mem = LocalizationMemoryManager(
        mode="G2",
        max_note_words=60,
        distill_fn=lambda p: (long_note, 100, 40),
    )
    for i in range(4):
        mem.on_task_complete(
            repo="sqlfluff",
            task_id=f"s{i}",
            problem_statement="bug",
            predicted_files=[f"src/sqlfluff/mod{i}.py"],
            tool_call_log=["search_code('x') -> hit"],
            triggered_rule_ids=[],
            final_resolved=True,
            loc_success_signal=True,
        )
    hint, _ = mem.build_prompt_hint(
        repo="sqlfluff",
        problem_statement="new bug",
        react_step=1,
        search_observations=["obs"],
        tool_call_log=[],
    )
    assert "Cross-task free-form localization notes:" in hint
    note_body = hint.split("Cross-task free-form localization notes:\n", 1)[1]
    assert len(note_body.split()) <= 60
    assert mem.distill_attempts == 4 and mem.distill_accepted == 4


def test_g3_depath_gate_rejects_paths_filenames_and_line_numbers() -> None:
    good_rule = {
        "condition": {
            "symptom": "wrong_value",
            "symbol_clue": "has_backtick_symbol",
            "prev_miss": "first_step",
        },
        "action": [
            {"primitive": "grep_def_func", "hint": "search def of quoted function name"},
            {"primitive": "outline_top_hit", "hint": "outline matched module before reading"},
        ],
        "rationale": "Locate definition directly before reading surrounding span.",
    }
    ok, reason = check_depathized_rule(good_rule, forbidden_paths=["src/requests/utils.py"])
    assert ok, reason

    # 1. 含 .py 文件名必须拒收
    bad_py = json.loads(json.dumps(good_rule))
    bad_py["rationale"] = "Check adapters.py first."
    ok, reason = check_depathized_rule(bad_py, forbidden_paths=["src/requests/adapters.py"])
    assert not ok and "leak" in reason

    # 2. 含斜杠路径必须拒收
    bad_slash = json.loads(json.dumps(good_rule))
    bad_slash["action"][0]["hint"] = "look under src/requests/utils"
    ok, _ = check_depathized_rule(bad_slash, forbidden_paths=["src/requests/utils.py"])
    assert not ok

    # 3. 含行号必须拒收
    bad_line = json.loads(json.dumps(good_rule))
    bad_line["rationale"] = "Jump to line 420 directly."
    ok, _ = check_depathized_rule(bad_line)
    assert not ok

    # 4. 含历史文件 stem（即便没写 .py）必须拒收
    bad_stem = json.loads(json.dumps(good_rule))
    bad_stem["rationale"] = "Always inspect homomorphisms module."
    ok, reason = check_depathized_rule(bad_stem, forbidden_paths=["sympy/combinatorics/homomorphisms.py"])
    assert not ok and "filename_stem_leak" in reason

    # 5. 非法原语必须拒收
    bad_prim = json.loads(json.dumps(good_rule))
    bad_prim["action"][0]["primitive"] = "run_bash_command"
    ok, reason = check_depathized_rule(bad_prim)
    assert not ok and "disallowed_primitive" in reason


def test_g3_rule_trigger_strength_update_and_eviction() -> None:
    valid_json = json.dumps(
        {
            "condition": {
                "symptom": "wrong_value",
                "symbol_clue": "has_backtick_symbol",
                "prev_miss": "first_step",
            },
            "action": [{"primitive": "grep_def_func", "hint": "grep def of quoted symbol"}],
            "rationale": "Jump straight to function definition.",
        }
    )
    mem = LocalizationMemoryManager(
        mode="G3",
        max_rules=2,
        max_inject_rules=2,
        distill_fn=lambda p: (valid_json, 120, 60),
    )
    mem.on_task_complete(
        repo="sympy",
        task_id="t1",
        problem_statement="Wrong value in `foo_bar`",
        predicted_files=["sympy/core/foo.py"],
        tool_call_log=["search_code('def foo_bar') -> hit"],
        triggered_rule_ids=[],
        final_resolved=True,
        loc_success_signal=True,
    )
    assert len(mem.rules) == 1
    assert mem.rules[0].rule_id == "frag_01"

    # 新题触发规则
    hint, trigs = mem.build_prompt_hint(
        repo="sympy",
        problem_statement="Incorrect return in `baz_qux` instead of expected",
        react_step=0,
        search_observations=[],
        tool_call_log=[],
    )
    assert trigs == ["frag_01"]
    assert "Matched transferable localization rules" in hint

    # 连续两次失败后 strength = 1.0 - 0.5 - 0.5 = 0.0 -> 自动淘汰防负迁移
    for k in range(2):
        mem.on_task_complete(
            repo="sympy",
            task_id=f"fail_{k}",
            problem_statement="Incorrect return in `baz_qux`",
            predicted_files=["sympy/core/wrong.py"],
            tool_call_log=["search_code('x') -> no matches"],
            triggered_rule_ids=["frag_01"],
            final_resolved=False,
            loc_success_signal=False,
        )
    assert len(mem.rules) == 0


def test_condition_extractor_covers_states() -> None:
    c0 = extract_localization_condition("Crash with TypeError on `MyClass`", 0, [], [])
    assert c0 == {"symptom": "exception", "symbol_clue": "has_backtick_symbol", "prev_miss": "first_step"}

    c1 = extract_localization_condition("Unexpected sorting behavior", 1, ["[search_code('x')]\n(no matches)"], [])
    assert c1["prev_miss"] == "grep_empty"

    c2 = extract_localization_condition("Unexpected sorting behavior", 1, ["\n".join(f"f{i}.py:{i}: hit" for i in range(20))], [])
    assert c2["prev_miss"] == "too_many_hits"
