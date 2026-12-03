"""Exp 11 离线单元测试：验证非破坏性复现守卫（Non-Destructive Repro Guard）分档打分与单调防覆写逻辑（0 API）。"""

from __future__ import annotations

from src.evaluation.dag_llm_evaluator import (
    MultiAgentDAGEvaluator,
    score_patch_verification_tier,
    should_replace_guarded_patch,
)
from types import SimpleNamespace


def test_verification_tier_strict_ordering() -> None:
    t0 = score_patch_verification_tier(compile_ok=False, regression_ok=False, repro_checked=False, repro_ok=False)
    t1 = score_patch_verification_tier(compile_ok=True, regression_ok=False, repro_checked=True, repro_ok=False)
    t2 = score_patch_verification_tier(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=False)
    t3 = score_patch_verification_tier(compile_ok=True, regression_ok=True, repro_checked=False, repro_ok=True)
    t4 = score_patch_verification_tier(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=True)
    assert (t0, t1, t2, t3, t4) == (0, 1, 2, 3, 4)


def test_default_guard_is_disabled() -> None:
    ev = MultiAgentDAGEvaluator(f2p_evaluator=SimpleNamespace(tasks={}))
    assert ev.non_destructive_repro_guard is False
    assert ev.repro_guard_min_remaining_tokens == 900


def test_strict_monotonic_guard_prevents_overstrict_overwrite_and_preserves_true_rescue() -> None:
    # 场景 A：过严复现脚本 -> att0(Tier 2) 不应被 att1(Tier 0/1/2) 覆写
    best_diff, best_tier, best_att = "", -1, -1
    for att, (diff, kw) in enumerate(
        [
            ("patch_att0_valid", dict(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=False)),
            ("patch_att1_corrupted", dict(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=False)),
            ("patch_att2_compile_fail", dict(compile_ok=False, regression_ok=False, repro_checked=False, repro_ok=False)),
        ]
    ):
        tier = score_patch_verification_tier(**kw)
        if tier > best_tier:
            best_tier, best_diff, best_att = tier, diff, att
    assert best_diff == "patch_att0_valid"
    assert best_tier == 2
    assert best_att == 0

    # 场景 B：真实救回 -> att1(Tier 4) 严格高于 att0(Tier 2)，立即胜出
    best_diff, best_tier, best_att = "", -1, -1
    for att, (diff, kw) in enumerate(
        [
            ("patch_att0_buggy", dict(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=False)),
            ("patch_att1_rescued", dict(compile_ok=True, regression_ok=True, repro_checked=True, repro_ok=True)),
        ]
    ):
        tier = score_patch_verification_tier(**kw)
        if tier > best_tier:
            best_tier, best_diff, best_att = tier, diff, att
    assert best_diff == "patch_att1_rescued"
    assert best_tier == 4
    assert best_att == 1


def test_guard_v2_tier1_unlock_keeps_tier2_locked() -> None:
    # Guard v2: Tier 1 允许新重试覆盖旧失败补丁，但不允许降级到 Tier 0
    assert should_replace_guarded_patch(cur_tier=1, best_tier=1, tier1_unlock=True) is True
    assert should_replace_guarded_patch(cur_tier=0, best_tier=1, tier1_unlock=True) is False
    # Guard v2: Tier >= 2 严格锁底牌，禁止同档覆盖，仅允许严格升级
    assert should_replace_guarded_patch(cur_tier=2, best_tier=2, tier1_unlock=True) is False
    assert should_replace_guarded_patch(cur_tier=4, best_tier=2, tier1_unlock=True) is True
    assert should_replace_guarded_patch(cur_tier=4, best_tier=4, tier1_unlock=True) is False

