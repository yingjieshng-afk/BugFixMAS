"""接口契约零改动守卫与第一段簇级统计函数单元测试。"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.recheck_phase9_cluster_stats import (
    EXPECTED_SCHEMA_SHA256,
    SCHEMA_PATH,
    assert_schema_contract_integrity,
    cluster_bca_ci,
    evaluate_paired_clusters,
    exact_sign_flip_permutation_test,
    task_level_cliffs_delta,
)


def test_schema_contract_sha256_is_frozen() -> None:
    """硬约束：src/interfaces/schema.py 严禁任何改动。"""
    actual = hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()
    assert actual == EXPECTED_SCHEMA_SHA256
    assert assert_schema_contract_integrity() == EXPECTED_SCHEMA_SHA256


def test_exact_sign_flip_matches_known_analytic_values() -> None:
    # 4 道非零题全为正：双尾精确 p = 2 / 2^4 = 0.125，单侧精确 p = 1 / 16 = 0.0625
    res4 = exact_sign_flip_permutation_test([1.0, 1.0, 1.0, 1.0, 0.0, 0.0])
    assert res4["nonzero_tasks"] == 4
    assert abs(res4["p_two_sided"] - 0.125) < 1e-6
    assert abs(res4["p_one_sided_gt"] - 0.0625) < 1e-6

    # 7 道非零题全为正：双尾精确 p = 2 / 2^7 = 0.015625
    res7 = exact_sign_flip_permutation_test([0.333333] * 7 + [0.0] * 8)
    assert res7["nonzero_tasks"] == 7
    assert abs(res7["p_two_sided"] - (2.0 / 128.0)) < 1e-6

    # 全零无差异：p = 1.0
    res0 = exact_sign_flip_permutation_test([0.0] * 10)
    assert res0["p_two_sided"] == 1.0


def test_cluster_bca_ci_and_cliffs_delta_behavior() -> None:
    diffs = [0.0] * 5 + [0.5, 0.5, 1.0, 1.0, 1.0]
    ci = cluster_bca_ci(diffs, n_boot=4000, seed=42)
    assert ci["low"] > 0.0
    assert ci["high"] <= 1.0
    assert ci["low"] < ci["high"]

    # 常量边界安全退化，不抛异常
    ci_const = cluster_bca_ci([0.0] * 8, n_boot=500, seed=42)
    assert ci_const["low"] == 0.0 and ci_const["high"] == 0.0

    cd = task_level_cliffs_delta([1.0, 1.0, 0.5, 0.0], [0.0, 0.0, 0.0, 0.0])
    assert cd["delta"] > 0.5 and cd["magnitude"] == "large"


def test_evaluate_paired_clusters_dual_counting() -> None:
    tids = ["t1", "t2", "t3", "t4"]
    # 3 seeds x 4 tasks: A beats B on t1 (3/3) and t2 (1/3), ties on t3/t4
    trials_a = [
        [True, True, False, True],
        [True, False, False, True],
        [True, False, False, True],
    ]
    trials_b = [
        [False, False, False, True],
        [False, False, False, True],
        [False, False, False, True],
    ]
    rep = evaluate_paired_clusters(tids, trials_a, trials_b, n_boot=2000, seed=42)
    assert rep["task_level_counts"] == {"win": 2, "tie": 2, "loss": 0, "total": 4}
    assert rep["trial_level_counts"] == {"a_only": 4, "tie": 8, "b_only": 0, "total": 12}
    assert abs(rep["exact_sign_flip"]["p_two_sided"] - 0.5) < 1e-6


def test_native_holdout_35_is_disjoint_from_train_20() -> None:
    """确认新增 20 道原生历史留出题与训练集及既有留出 15 题严格零交集。"""
    from src.dataset.cross_repo_native_historical_tasks import (
        NATIVE_HIST_HOLDOUT_15_IDS,
        NATIVE_HIST_TRAIN_20_IDS,
    )
    from src.dataset.native_holdout_ext20_tasks import (
        NATIVE_HIST_HOLDOUT_35_IDS,
        NATIVE_HOLDOUT_EXT20_IDS,
        NATIVE_HOLDOUT_EXT20_TASKS,
    )

    assert len(NATIVE_HOLDOUT_EXT20_IDS) == 20
    assert len(NATIVE_HIST_HOLDOUT_35_IDS) == 35
    assert len(set(NATIVE_HIST_HOLDOUT_35_IDS)) == 35
    assert set(NATIVE_HIST_TRAIN_20_IDS).isdisjoint(set(NATIVE_HIST_HOLDOUT_35_IDS))
    assert set(NATIVE_HIST_HOLDOUT_15_IDS).isdisjoint(set(NATIVE_HOLDOUT_EXT20_IDS))
    # 确保全部 20 题均无硬编码 python_executable 且为原生历史 base_commit
    for tid in NATIVE_HOLDOUT_EXT20_IDS:
        spec = NATIVE_HOLDOUT_EXT20_TASKS[tid]
        assert spec.python_executable is None
        assert spec.bug_patch == ""
        assert spec.base_commit and len(spec.base_commit) == 40


def test_exact_hv_2d_min_analytic_rectangle_sum() -> None:
    """验证最小化 2D 超体积（f1=1-SR, f2=USD）的精确矩形面积计算。"""
    from scripts.run_stage1_frontier_benchmark import compute_exact_hv_2d_min

    # 单点 (f1=0.2, f2=0.5) 相对参考点 (1.0, 1.0): 面积 = (1 - 0.5) * (1 - 0.2) = 0.40
    assert abs(compute_exact_hv_2d_min([(0.2, 0.5)], ref_f1=1.0, ref_f2=1.0) - 0.40) < 1e-6
    # 两点非支配: (0.4, 0.2) 和 (0.1, 0.6), 含被支配点 (0.5, 0.7) 应自动过滤
    # 矩形和 = (0.6 - 0.2)*(1 - 0.4) + (1.0 - 0.6)*(1 - 0.1) = 0.24 + 0.36 = 0.60
    pts = [(0.4, 0.2), (0.1, 0.6), (0.5, 0.7)]
    assert abs(compute_exact_hv_2d_min(pts, ref_f1=1.0, ref_f2=1.0) - 0.60) < 1e-6
    # 超出参考点的解自动剔除
    assert compute_exact_hv_2d_min([(0.2, 1.5)], ref_f1=1.0, ref_f2=1.0) == 0.0


def test_stage2_cross_task_streams_integrity() -> None:
    """验证第二段三仓库跨题顺序流均引用合法原生历史真题，且 seen/unseen 标注准确。"""
    from src.dataset.native_holdout_ext20_tasks import NATIVE_HISTORICAL_55_TASKS
    from src.dataset.stage2_cross_task_streams import (
        STAGE2_REPO_STREAMS,
        build_permuted_stream,
        summarize_stage2_streams,
    )

    for repo, tids in STAGE2_REPO_STREAMS.items():
        assert len(tids) == len(set(tids))
        for tid in tids:
            assert tid in NATIVE_HISTORICAL_55_TASKS
            assert NATIVE_HISTORICAL_55_TASKS[tid].repo_name == repo

    s42 = build_permuted_stream("sympy", 42)
    s100 = build_permuted_stream("sympy", 100)
    assert [x.task_id for x in s42] != [x.task_id for x in s100]
    assert s42[0].is_seen_file is False
    assert s42[0].is_primary_eval_step is False

    summary = summarize_stage2_streams()
    assert summary["total_unique_tasks"] == 27
    assert summary["total_trials_per_group"] == 81
    assert summary["primary_t_ge2_unseen_file_trials_per_group"] >= 55


