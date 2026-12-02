"""第二段「同仓库跨题能力发育」顺序流数据集定义与随机排列生成器（零外部依赖、零缓存冲突）。

基于现有 55 道 100% 原生历史真题构建 3 个独立仓库顺序流（共 27 题）：
- `sympy`    (10 题): 兼顾全新未见文件 (unseen_file) 与少量同文件复现 (seen_file)
- `sqlfluff` (10 题): 9 个不同源码文件 + 1 次复现，重度检验跨模块规则迁移
- `requests`  (7 题): 5 个不同源码文件 + 2 次 utils.py 复现，清晰区分 G1(热点路径缓存) vs G3(脱路径规则)

每个仓库流均支持按随机排列种子（如 42, 100, 2025）打乱题目到达顺序，并在每一步 t 自动标注
`is_seen_file` / `is_unseen_file` 与历史已见路径/目录集合，严格区分“死记路径”与“真·可迁移定位能力”。
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Sequence

from src.dataset.f2p_patch_evaluator import F2PTaskSpec
from src.dataset.native_holdout_ext20_tasks import NATIVE_HISTORICAL_55_TASKS

STAGE2_PERMUTATION_SEEDS: tuple[int, ...] = (42, 100, 2025)

# 精选 3 个仓库共 27 道 100% 原生历史真题（均已 100% 通过黄金补丁确定性门禁）
STAGE2_REPO_STREAMS: dict[str, list[str]] = {
    "sympy": [
        "sympy__sympy-24443",   # sympy/combinatorics/homomorphisms.py
        "sympy__sympy-23534",   # sympy/core/symbol.py
        "sympy__sympy-23413",   # sympy/polys/matrices/normalforms.py
        "sympy__sympy-23191",   # sympy/printing/pretty/pretty.py
        "sympy__sympy-22914",   # sympy/printing/pycode.py
        "sympy__sympy-ca1cc8de",# sympy/printing/pycode.py (seen_file test)
        "sympy__sympy-22840",   # sympy/simplify/cse_main.py
        "sympy__sympy-cb1e66de",# sympy/matrices/sparse.py
        "sympy__sympy-c76869de",# sympy/matrices/sparse.py (seen_file test)
        "sympy__sympy-31181",   # sympy/ntheory/modular.py
    ],
    "sqlfluff": [
        "sqlfluff__sqlfluff-9231",  # src/sqlfluff/rules/layout/LT12.py
        "sqlfluff__sqlfluff-9244",  # src/sqlfluff/core/config/fluffconfig.py
        "sqlfluff__sqlfluff-9084",  # src/sqlfluff/core/errors.py
        "sqlfluff__sqlfluff-9259",  # src/sqlfluff/utils/reflow/respace.py
        "sqlfluff__sqlfluff-9077",  # src/sqlfluff/utils/reflow/respace.py (seen_file test)
        "sqlfluff__sqlfluff-8871",  # src/sqlfluff/core/templaters/placeholder.py
        "sqlfluff__sqlfluff-9066",  # src/sqlfluff/cli/commands.py
        "sqlfluff__sqlfluff-8944",  # src/sqlfluff/utils/reflow/reindent.py
        "sqlfluff__sqlfluff-8624",  # src/sqlfluff/rules/layout/LT09.py
        "sqlfluff__sqlfluff-8834",  # src/sqlfluff/core/rules/noqa.py
    ],
    "requests": [
        "requests__requests-7427",      # src/requests/utils.py
        "requests__requests-7315",      # src/requests/adapters.py
        "requests__requests-6592",      # src/requests/status_codes.py
        "requests__requests-7309",      # src/requests/utils.py (seen_file test)
        "requests__requests-6628",      # src/requests/exceptions.py
        "requests__requests-7205",      # src/requests/utils.py (seen_file test)
        "requests__requests-c74ea7cf",  # requests/sessions.py
    ],
}


@dataclass(frozen=True)
class StreamStep:
    repo: str
    seed: int
    step_index: int        # 0-based; t = step_index + 1 (主指标聚焦 t >= 2)
    task_id: str
    oracle_relpath: str
    oracle_dir: str
    is_seen_file: bool     # 该题目标文件是否在前面 0..step_index-1 题中出现过
    is_seen_dir: bool      # 该题目标所在目录是否在前面出现过

    @property
    def is_primary_eval_step(self) -> bool:
        """主指标核心切口：t >= 2 且面向全新未修过的文件 (unseen_file)。"""
        return self.step_index >= 1 and (not self.is_seen_file)


def build_permuted_stream(
    repo: str,
    seed: int,
    tasks_map: Mapping[str, F2PTaskSpec] | None = None,
) -> List[StreamStep]:
    """按给定随机种子打乱单个仓库的题目到达顺序，并生成逐步 seen/unseen 标注。"""
    if repo not in STAGE2_REPO_STREAMS:
        raise KeyError(f"未知第二段仓库流: {repo}，可选: {sorted(STAGE2_REPO_STREAMS)}")
    tmap = tasks_map if tasks_map is not None else NATIVE_HISTORICAL_55_TASKS
    ids = list(STAGE2_REPO_STREAMS[repo])
    rng = random.Random(f"{repo}::perm::{seed}")
    rng.shuffle(ids)

    seen_files: set[str] = set()
    seen_dirs: set[str] = set()
    steps: List[StreamStep] = []
    for idx, tid in enumerate(ids):
        spec = tmap[tid]
        rel = spec.target_relpath
        parent_dir = str(Path(rel).parent)
        steps.append(
            StreamStep(
                repo=repo,
                seed=seed,
                step_index=idx,
                task_id=tid,
                oracle_relpath=rel,
                oracle_dir=parent_dir,
                is_seen_file=rel in seen_files,
                is_seen_dir=parent_dir in seen_dirs,
            )
        )
        seen_files.add(rel)
        seen_dirs.add(parent_dir)
    return steps


def summarize_stage2_streams(seeds: Sequence[int] = STAGE2_PERMUTATION_SEEDS) -> Dict[str, object]:
    """统计三仓库 × 三排列种子的总题次与核心未见文件评测切口数。"""
    total_trials = 0
    primary_unseen_trials = 0
    seen_file_trials = 0
    by_repo: Dict[str, Dict[str, int]] = {}
    for repo in STAGE2_REPO_STREAMS:
        r_tot = 0
        r_unseen = 0
        r_seen = 0
        for sd in seeds:
            steps = build_permuted_stream(repo, sd)
            r_tot += len(steps)
            r_unseen += sum(1 for s in steps if s.is_primary_eval_step)
            r_seen += sum(1 for s in steps if s.step_index >= 1 and s.is_seen_file)
        by_repo[repo] = {
            "tasks_per_stream": len(STAGE2_REPO_STREAMS[repo]),
            "trials_across_seeds": r_tot,
            "primary_t_ge2_unseen_file_trials": r_unseen,
            "t_ge2_seen_file_trials": r_seen,
        }
        total_trials += r_tot
        primary_unseen_trials += r_unseen
        seen_file_trials += r_seen
    return {
        "seeds": list(seeds),
        "total_unique_tasks": sum(len(v) for v in STAGE2_REPO_STREAMS.values()),
        "total_trials_per_group": total_trials,
        "primary_t_ge2_unseen_file_trials_per_group": primary_unseen_trials,
        "t_ge2_seen_file_trials_per_group": seen_file_trials,
        "by_repo": by_repo,
    }
