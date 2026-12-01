from __future__ import annotations

from pathlib import Path
import subprocess

import pytest

from scripts.run_phase5_experiments import (
    build_flagship_max_workflow,
    build_single_agent_workflow,
)
from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator, F2PTaskSpec
from src.dataset.swebench_historical_tasks import SWEBENCH_HISTORICAL_SPECS_RAW
from src.dataset.stratified_scale_tasks import EXTENDED_STRATIFIED_24_SPECS_RAW
from src.evaluation.dag_llm_evaluator import (
    MultiAgentDAGEvaluator,
    validate_subgraph_port_payload,
)
from src.evaluation.repo_search_tools import (
    RepoSearchError,
    execute_tool_call,
    hidden_test_names_from_patch,
    safe_repo_path,
    search_code,
)
from src.evolution.archive import ParetoArchive
from src.evolution.engine import (
    EngineConfig,
    EvolutionEngine,
    compute_workflow_usd_cost,
)
from src.evolution.nsga2 import Individual, ObjectiveVector
from src.evolution.selector import DefectFeatures, LearnedWorkflowSelector
from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    EvaluationResult,
    FeedbackPolicy,
    FunctionalSubgraphSpec,
    SubgraphPortSpec,
    SubgraphType,
    TestSummary as SchemaTestSummary,
    TokenUsage,
    ToolPermission,
    WorkflowConfig,
    WorkflowEdge,
)


def _init_mini_git_repo(repos_root: Path, repo_name: str = "minirepo") -> tuple[Path, str]:
    """Create a fast self-contained local git repo for deterministic offline evaluator unit tests."""
    repo_dir = repos_root / repo_name
    pkg_dir = repo_dir / "src" / repo_name
    tests_dir = repo_dir / "tests"
    pkg_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    (pkg_dir / "__init__.py").write_text("from .calc import clamp_positive, scale_items\n", encoding="utf-8")
    (pkg_dir / "calc.py").write_text(
        "def clamp_positive(val: int, floor: int = 0) -> int:\n"
        "    if val <= floor:\n"
        "        return floor - 1\n"
        "    return val\n\n"
        "def scale_items(items: list[int], factor: int) -> list[int]:\n"
        "    return [x * factor for x in items]\n",
        encoding="utf-8",
    )
    (pkg_dir / "helpers.py").write_text(
        "def format_tag(label: str) -> str:\n"
        "    return label.strip().lower()\n",
        encoding="utf-8",
    )
    (tests_dir / "test_calc.py").write_text(
        "from minirepo.calc import scale_items\n\n"
        "def test_scale_items_regression():\n"
        "    assert scale_items([1, 2, 3], 2) == [2, 4, 6]\n",
        encoding="utf-8",
    )

    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "initial buggy base"], cwd=repo_dir, check=True, capture_output=True)
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_dir, text=True).strip()
    return repo_dir, sha


def _build_hidden_test_patch(repo_dir: Path, extra_test_src: str) -> str:
    test_fp = repo_dir / "tests" / "test_calc.py"
    orig = test_fp.read_text(encoding="utf-8")
    updated = (
        "from minirepo.calc import clamp_positive, scale_items\n\n"
        "def test_scale_items_regression():\n"
        "    assert scale_items([1, 2, 3], 2) == [2, 4, 6]\n\n"
        + extra_test_src.strip()
        + "\n"
    )
    test_fp.write_text(updated, encoding="utf-8")
    diff = subprocess.check_output(["git", "diff", "--", "tests/test_calc.py"], cwd=repo_dir, text=True)
    test_fp.write_text(orig, encoding="utf-8")
    return diff


# =====================================================================
# I-1: B-7 cleanup + strict_single_writer reviewer + context_bus ports
# =====================================================================

def test_i1_b7_no_hardcoded_python_and_worktree_fallback(tmp_path: Path) -> None:
    for item in SWEBENCH_HISTORICAL_SPECS_RAW:
        assert item.get("python_executable") is None
    for item in EXTENDED_STRATIFIED_24_SPECS_RAW:
        assert item.get("python_executable") is None

    _, base_sha = _init_mini_git_repo(tmp_path)
    spec = F2PTaskSpec(
        task_id="minirepo__b7",
        repo_name="minirepo",
        target_relpath="src/minirepo/calc.py",
        pytest_args=["tests/test_calc.py"],
        bug_patch="",
        python_executable="/nonexistent_host_dir/miniconda3/bin/python",
        base_commit=base_sha,
    )
    f2p = F2PPatchEvaluator(repos_dir=str(tmp_path), tasks={"minirepo__b7": spec})
    ev = MultiAgentDAGEvaluator(f2p_evaluator=f2p)
    resolved_py = ev._resolve_worktree_python(tmp_path / "minirepo", spec)
    assert Path(resolved_py).exists()

    port = SubgraphPortSpec(port_name="loc_out", required_fields=["candidate_files", "evidence"])
    ok_valid, missing_valid = validate_subgraph_port_payload(
        port, {"candidate_files": ["a.py"], "evidence": "root cause"}
    )
    assert ok_valid is True and missing_valid == []
    ok_bad, missing_bad = validate_subgraph_port_payload(port, {"candidate_files": [], "evidence": ""})
    assert ok_bad is False and set(missing_bad) == {"candidate_files", "evidence"}


def test_i1_strict_single_writer_blocks_reviewer_direct_write_and_routes_to_repair(tmp_path: Path) -> None:
    repo_dir, base_sha = _init_mini_git_repo(tmp_path)
    hidden_test_patch = _build_hidden_test_patch(
        repo_dir,
        "def test_clamp_positive_floor():\n    assert clamp_positive(-5, 0) == 0\n",
    )
    spec = F2PTaskSpec(
        task_id="minirepo__rev_readonly",
        repo_name="minirepo",
        target_relpath="src/minirepo/calc.py",
        pytest_args=["tests/test_calc.py", "-k", "test_clamp_positive_floor or test_scale_items_regression"],
        bug_patch="",
        anchor_hint="clamp_positive",
        problem_statement="clamp_positive returns floor - 1 instead of floor when val <= floor.",
        base_commit=base_sha,
        test_patch=hidden_test_patch,
    )
    f2p = F2PPatchEvaluator(repos_dir=str(tmp_path), tasks={spec.task_id: spec})
    wf = WorkflowConfig.load_yaml("configs/baseline_4stage.yaml")

    calls: list[dict] = []

    class ReviewerWriteAttemptMock:
        def chat(self, messages, task_id="t", workflow_id="w", node_id="n", model=None, max_tokens=None):
            prompt = messages[0]["content"]
            calls.append({"node_id": node_id, "prompt": prompt})
            if node_id == "loc_1":
                return {"content": "LINE: 3\nclamp_positive subtracts 1 from floor.", "input_tokens": 50, "output_tokens": 12}
            if node_id == "fix_1":
                fix_idx = sum(1 for c in calls if c["node_id"] == "fix_1")
                if fix_idx == 1:
                    # Round 1: incomplete / wrong fix (returns floor + 99)
                    return {
                        "content": "<<<OLD\n        return floor - 1\n===\n        return floor + 99\n>>>NEW",
                        "input_tokens": 80,
                        "output_tokens": 20,
                    }
                # Round 2: after receiving reviewer REJECT feedback, repair emits exact fix
                assert "reviewer_reject:" in prompt
                return {
                    "content": "<<<OLD\n        return floor - 1\n===\n        return floor\n>>>NEW",
                    "input_tokens": 90,
                    "output_tokens": 20,
                }
            if node_id == "rev_1":
                rev_idx = sum(1 for c in calls if c["node_id"] == "rev_1")
                if rev_idx == 1:
                    # Reviewer tries to directly overwrite with a SABOTAGED edit block!
                    # Under strict_single_writer=True, this MUST NOT overwrite the worktree,
                    # and instead must convert into REJECT feedback back to repair.
                    return {
                        "content": "<<<OLD\n        return floor + 99\n===\n        return -999999\n>>>NEW",
                        "input_tokens": 60,
                        "output_tokens": 20,
                    }
                return {"content": "APPROVE", "input_tokens": 60, "output_tokens": 5}
            return {"content": "", "input_tokens": 0, "output_tokens": 0}

    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=ReviewerWriteAttemptMock(),
        strict_single_writer=True,
    )
    res = ev.evaluate(wf, [spec.task_id])[0]
    assert res.resolved is True
    assert [c["node_id"] for c in calls] == ["loc_1", "fix_1", "rev_1", "fix_1", "rev_1"]
    # Verify context_bus captured data_keys and passed SubgraphPortSpec checks
    assert "localization_report" in ev.last_context_bus
    assert "candidate_patch" in ev.last_context_bus
    assert "reviewed_patch" in ev.last_context_bus
    assert ev.last_context_bus["reviewed_patch"]["verdict"] == "APPROVE"
    assert ev.last_context_bus["_port_checks"]["violations"] == []


# =====================================================================
# I-2: Zero-leakage repro_tester synthesis + anti-hallucination gate
# =====================================================================

def test_i2_repro_tester_intercepts_wrong_patch_without_test_leakage_and_cleans_temp_file(tmp_path: Path) -> None:
    _, base_sha = _init_mini_git_repo(tmp_path)
    secret_test_fn = "test_secret_clamp_floor_9911"
    hidden_test_patch = (
        "diff --git a/tests/test_calc.py b/tests/test_calc.py\n"
        "--- a/tests/test_calc.py\n"
        "+++ b/tests/test_calc.py\n"
        "@@ -1,4 +1,8 @@\n"
        "-from minirepo.calc import scale_items\n"
        "+from minirepo.calc import clamp_positive, scale_items\n\n"
        " def test_scale_items_regression():\n"
        "     assert scale_items([1, 2, 3], 2) == [2, 4, 6]\n"
        "+\n"
        f"+def {secret_test_fn}():\n"
        "+    assert clamp_positive(-3, 0) == 0\n"
        "+    assert clamp_positive(0, 0) == 0\n"
    )
    spec = F2PTaskSpec(
        task_id="minirepo__repro_rescue",
        repo_name="minirepo",
        target_relpath="src/minirepo/calc.py",
        pytest_args=["tests/test_calc.py", "-k", f"{secret_test_fn} or test_scale_items_regression"],
        bug_patch="",
        anchor_hint="clamp_positive",
        problem_statement="`clamp_positive(val, floor)` returns `floor - 1` instead of `floor` when `val <= floor`.",
        base_commit=base_sha,
        test_patch=hidden_test_patch,
    )
    f2p = F2PPatchEvaluator(repos_dir=str(tmp_path), tasks={spec.task_id: spec})
    wf = build_flagship_max_workflow()  # loc_max -> fix_max -> test_max, max_outer_retries=2

    prompts_seen: list[tuple[str, str]] = []

    class ReproRescueMock:
        def chat(self, messages, task_id="t", workflow_id="w", node_id="n", model=None, max_tokens=None):
            p = messages[0]["content"]
            prompts_seen.append((node_id, p))
            assert secret_test_fn not in p, "Hidden test_patch leaked into prompt!"
            if node_id == "loc_max":
                return {"content": "LINE: 2\nclamp_positive returns floor - 1.", "input_tokens": 40, "output_tokens": 10}
            if node_id == "fix_max":
                fix_cnt = sum(1 for nid, _ in prompts_seen if nid == "fix_max")
                if fix_cnt == 1:
                    # Round 1: only fixes val < floor, still broken for val == floor!
                    # Notice existing test_scale_items_regression would PASS without repro_tester!
                    return {
                        "content": "<<<OLD\n    if val <= floor:\n        return floor - 1\n===\n    if val < floor:\n        return floor\n    if val == floor:\n        return floor - 1\n>>>NEW",
                        "input_tokens": 80,
                        "output_tokens": 30,
                    }
                assert "repro_test_failed" in p
                return {
                    "content": "<<<OLD\n    if val <= floor:\n        return floor - 1\n===\n    if val <= floor:\n        return floor\n>>>NEW",
                    "input_tokens": 90,
                    "output_tokens": 20,
                }
            if node_id == "test_max":
                return {
                    "content": (
                        "```python\n"
                        "from minirepo.calc import clamp_positive\n"
                        "assert clamp_positive(-3, 0) == 0\n"
                        "assert clamp_positive(0, 0) == 0\n"
                        "```"
                    ),
                    "input_tokens": 60,
                    "output_tokens": 25,
                }
            return {"content": "", "input_tokens": 0, "output_tokens": 0}

    ev = MultiAgentDAGEvaluator(f2p_evaluator=f2p, llm_client=ReproRescueMock(), enable_repro_test=True)
    res = ev.evaluate(wf, [spec.task_id])[0]
    assert res.resolved is True
    # Synthesized only ONCE across both rounds:
    assert sum(1 for nid, _ in prompts_seen if nid == "test_max") == 1
    tel = ev.repro_telemetry[f"{wf.workflow_id}::{spec.task_id}"]
    assert tel["valid_repro"] is True
    assert tel["caught_false_positive"] is True
    assert tel["rescued_by_repro"] is True
    assert "_bugfixmas_repro.py" not in ev.last_context_bus["candidate_patch"]["diff_patch"]


@pytest.mark.parametrize(
    "bad_repro_script,expected_status",
    [
        ("```python\ndef broken_syntax(:\n    pass\n```", "syntax_error"),
        ("```python\nimport nonexistent_module_xyz_987\n```", "module_not_found"),
        ("```python\nassert 1 + 1 == 2\n```", "passed"),
    ],
)
def test_i2_anti_hallucination_gate_discards_invalid_repro_scripts_without_killing_good_patch(
    tmp_path: Path,
    bad_repro_script: str,
    expected_status: str,
) -> None:
    repo_dir, base_sha = _init_mini_git_repo(tmp_path)
    hidden_test_patch = _build_hidden_test_patch(
        repo_dir,
        "def test_clamp_ok():\n    assert clamp_positive(-1, 0) == 0\n",
    )
    spec = F2PTaskSpec(
        task_id="minirepo__halluc_gate",
        repo_name="minirepo",
        target_relpath="src/minirepo/calc.py",
        pytest_args=["tests/test_calc.py"],
        bug_patch="",
        anchor_hint="clamp_positive",
        problem_statement="clamp_positive returns floor - 1 when val <= floor.",
        base_commit=base_sha,
        test_patch=hidden_test_patch,
    )
    f2p = F2PPatchEvaluator(repos_dir=str(tmp_path), tasks={spec.task_id: spec})
    wf = build_flagship_max_workflow()

    class HallucReproMock:
        def chat(self, messages, task_id="t", workflow_id="w", node_id="n", **kw):
            if node_id == "loc_max":
                return {"content": "LINE: 2", "input_tokens": 20, "output_tokens": 5}
            if node_id == "fix_max":
                return {
                    "content": "<<<OLD\n        return floor - 1\n===\n        return floor\n>>>NEW",
                    "input_tokens": 40,
                    "output_tokens": 15,
                }
            if node_id == "test_max":
                return {"content": bad_repro_script, "input_tokens": 30, "output_tokens": 15}
            return {"content": "", "input_tokens": 0, "output_tokens": 0}

    ev = MultiAgentDAGEvaluator(f2p_evaluator=f2p, llm_client=HallucReproMock(), enable_repro_test=True)
    res = ev.evaluate(wf, [spec.task_id])[0]
    assert res.resolved is True
    tel = ev.repro_telemetry[f"{wf.workflow_id}::{spec.task_id}"]
    assert tel["valid_repro"] is False
    assert tel["status_on_buggy"] == expected_status


# =====================================================================
# I-3: Native USD cost axis + Stratified Niche specialist archive
# =====================================================================

def test_i3_usd_cost_axis_distinguishes_flash_from_flagship_models() -> None:
    wf_flash = build_single_agent_workflow()      # Qwen3-8B -> $0.14 / $0.28 per 1M
    wf_max = build_flagship_max_workflow()        # repair=Qwen-Max ($1.60 / $6.40 per 1M)

    # Give wf_flash MORE raw tokens (4000) than wf_max (2500):
    res_flash = [
        EvaluationResult(
            task_id="t1",
            workflow_id=wf_flash.workflow_id,
            resolved=True,
            test_summary=SchemaTestSummary(compile_passed=True, unit_tests_passed=1, unit_tests_failed=0),
            token_usage=TokenUsage(input_tokens=3000, output_tokens=1000),
        )
    ]
    res_max = [
        EvaluationResult(
            task_id="t1",
            workflow_id=wf_max.workflow_id,
            resolved=True,
            test_summary=SchemaTestSummary(compile_passed=True, unit_tests_passed=1, unit_tests_failed=0),
            token_usage=TokenUsage(input_tokens=1500, output_tokens=1000),
        )
    ]
    usd_flash, micro_flash = compute_workflow_usd_cost(wf_flash, res_flash)
    usd_max, micro_max = compute_workflow_usd_cost(wf_max, res_max)
    assert micro_flash < micro_max * 0.25  # Flash is >4x cheaper in USD despite using 60% more tokens!
    assert usd_flash > 0 and usd_max > usd_flash


def test_i3_niche_slots_preserve_hard_specialist_and_break_single_workflow_ceiling() -> None:
    """80% easy tasks (8) + 20% hard tasks (2):
    - wf_minimal: 8/8 easy + 0/2 hard = 80% global @ 1000 tokens
    - wf_specialist: 6/8 easy + 2/2 hard = 80% global @ 4500 tokens (strictly dominated globally!)
    Verify:
    1) Default archive (niche_slots=0) wipes out wf_specialist -> ceiling = 80%;
    2) Niche archive (niche_slots=2) via EvolutionEngine retains both -> LearnedWorkflowSelector hits 100%!
    """
    wf_minimal = build_single_agent_workflow()
    wf_specialist = build_flagship_max_workflow()

    train_easy = [f"requests__easy_{i}" for i in range(8)]
    train_hard = [f"sympy__hard_coupled_{i}" for i in range(2)]
    train_ids = train_easy + train_hard

    test_easy = [f"requests__holdout_easy_{i}" for i in range(8)]
    test_hard = [f"sympy__holdout_hard_{i}" for i in range(2)]
    test_ids = test_easy + test_hard

    def _mk_res(wf: WorkflowConfig, tids: list[str]) -> list[EvaluationResult]:
        is_spec = len(wf.nodes) > 1
        out: list[EvaluationResult] = []
        for idx, tid in enumerate(tids):
            is_hard = "hard" in tid
            if not is_spec:
                ok = not is_hard
                tok = 1000
            else:
                # Specialist solves 100% of hard tasks, 75% (6/8) of easy tasks
                ok = True if is_hard else (idx % 4 != 0)
                tok = 4500
            out.append(
                EvaluationResult(
                    task_id=tid,
                    workflow_id=wf.workflow_id,
                    resolved=ok,
                    test_summary=SchemaTestSummary(compile_passed=True, unit_tests_passed=int(ok), unit_tests_failed=int(not ok)),
                    token_usage=TokenUsage(input_tokens=tok - 200, output_tokens=200),
                )
            )
        return out

    class SyntheticEval:
        def evaluate(self, wf: WorkflowConfig, tids):
            return _mk_res(wf, list(tids))

    # 1. Default archive (niche_slots=0) eliminates wf_specialist
    eng_default = EvolutionEngine(
        SyntheticEval(),
        train_ids,
        config=EngineConfig(population_size=2, generations=0, mutation_mode="none", crossover_mode="none", niche_slots=0, seed=42),
    )
    res_default = eng_default.run([wf_minimal, wf_specialist])
    assert len(res_default.archive.members) == 1
    assert len(res_default.archive.members[0].payload.nodes) == 1

    # 2. Niche archive (niche_slots=2) preserves BOTH wf_minimal and wf_specialist
    eng_niche = EvolutionEngine(
        SyntheticEval(),
        train_ids,
        config=EngineConfig(
            population_size=2,
            generations=0,
            mutation_mode="none",
            crossover_mode="none",
            cost_metric="usd",
            niche_slots=2,
            hard_task_ids=tuple(train_hard),
            seed=42,
        ),
    )
    res_niche = eng_niche.run([wf_minimal, wf_specialist])
    assert len(res_niche.archive.members) == 2
    assert any(m.is_niche_specialist for m in res_niche.archive.members)

    def _feat(tid: str) -> DefectFeatures:
        if "hard" in tid:
            return DefectFeatures(
                task_id=tid,
                issue_text="Traceback (most recent call last): Coupled multi-module failure across a.py and b.py in compute()",
                repo="sympy",
                suspected_files=["a.py", "b.py"],
                target_loc=1200,
            )
        return DefectFeatures(
            task_id=tid,
            issue_text="Minor boundary check in helper",
            repo="requests",
            suspected_files=["u.py"],
            target_loc=80,
        )

    train_feats = {t: _feat(t) for t in train_ids}
    selector = LearnedWorkflowSelector(
        res_niche.archive,
        eval_history=res_niche.eval_cache,
        train_features=train_feats,
        cost_lambda=0.05,
    )

    routed_ok = 0
    for tid in test_ids:
        picked_wf = selector.select(_feat(tid)).individual.payload
        ev_res = _mk_res(picked_wf, [tid])[0]
        routed_ok += int(ev_res.resolved)

    single_min_ok = sum(int(r.resolved) for r in _mk_res(wf_minimal, test_ids))
    single_spec_ok = sum(int(r.resolved) for r in _mk_res(wf_specialist, test_ids))
    assert single_min_ok == 8 and single_spec_ok == 8
    assert routed_ok == 10  # 100% > max(80%, 80%) single-workflow ceiling!


# =====================================================================
# I-4: Zero-prior multi-hop repo_search sandbox & end-to-end localization
# =====================================================================

def test_i4_repo_search_sandbox_blocks_escape_and_hidden_tests(tmp_path: Path) -> None:
    repo_dir, _ = _init_mini_git_repo(tmp_path)
    with pytest.raises(RepoSearchError):
        safe_repo_path(repo_dir, "../../etc/passwd")
    with pytest.raises(RepoSearchError):
        safe_repo_path(repo_dir, "/etc/passwd")
    with pytest.raises(RepoSearchError):
        safe_repo_path(repo_dir, ".git/config")

    obs_escape = execute_tool_call(repo_dir, "read_file_span", ("../../etc/passwd", 1, 20))
    assert obs_escape.startswith("ERROR:") and "escapes" in obs_escape

    hidden_patch = "+def test_ultra_secret_oracle_case():\n+    assert clamp_positive(-2, 0) == 0\n"
    blocked = hidden_test_names_from_patch(hidden_patch)
    assert blocked == ["test_ultra_secret_oracle_case"]
    with pytest.raises(RepoSearchError, match="blocked"):
        search_code(repo_dir, "test_ultra_secret_oracle_case", blocked_terms=blocked)


def test_i4_repo_search_planner_localizer_repair_zero_oracle_end_to_end(tmp_path: Path) -> None:
    repo_dir, base_sha = _init_mini_git_repo(tmp_path)
    hidden_test_patch = _build_hidden_test_patch(
        repo_dir,
        "def test_clamp_zero_prior():\n    assert clamp_positive(-7, 2) == 2\n",
    )
    spec = F2PTaskSpec(
        task_id="minirepo__zero_prior",
        repo_name="minirepo",
        target_relpath="src/minirepo/calc.py",
        pytest_args=["tests/test_calc.py"],
        bug_patch="",
        anchor_hint="SECRET_ORACLE_ANCHOR_DO_NOT_LEAK",
        problem_statement="Calling `clamp_positive(val, floor)` with `val <= floor` returns `floor - 1` instead of `floor`.",
        base_commit=base_sha,
        test_patch=hidden_test_patch,
    )
    f2p = F2PPatchEvaluator(repos_dir=str(tmp_path), tasks={spec.task_id: spec})

    wf = WorkflowConfig(
        workflow_id="wf_plan_loc_fix",
        version=1,
        description="3-stage planner -> localizer -> repair for repo_search test",
        nodes=[
            AgentNodeSpec(
                agent_id="plan_1",
                role=AgentRole.PLANNER,
                prompt_template="Plan search for {task_id} in {target_file}.",
                model_id="Qwen3-8B",
                tool_permissions=[ToolPermission.READ_ONLY],
            ),
            AgentNodeSpec(
                agent_id="loc_1",
                role=AgentRole.LOCALIZER,
                prompt_template="Locate bug in {target_file}.",
                model_id="Qwen3-8B",
                tool_permissions=[ToolPermission.READ_ONLY],
            ),
            AgentNodeSpec(
                agent_id="fix_1",
                role=AgentRole.REPAIR,
                prompt_template="Fix bug in {target_file}.",
                model_id="DeepSeek-V4-Flash",
                tool_permissions=[ToolPermission.WRITE_REPO],
            ),
        ],
        edges=[
            WorkflowEdge(source="plan_1", target="loc_1", data_key="localization_report"),
            WorkflowEdge(source="loc_1", target="fix_1", data_key="localization_report"),
        ],
        feedback_policy=FeedbackPolicy(max_outer_retries=1),
    )

    recorded_prompts: list[tuple[str, str]] = []

    class RepoSearchMockLLM:
        def chat(self, messages, task_id="t", workflow_id="w", node_id="n", **kw):
            prompt = messages[0]["content"]
            recorded_prompts.append((node_id, prompt))
            assert "SECRET_ORACLE_ANCHOR_DO_NOT_LEAK" not in prompt
            assert "test_clamp_zero_prior" not in prompt

            if node_id == "plan_1":
                step = sum(1 for nid, _ in recorded_prompts if nid == "plan_1")
                if step == 1:
                    # Before any search, target_relpath MUST NOT appear anywhere in prompt!
                    assert "src/minirepo/calc.py" not in prompt
                    return {
                        "content": (
                            'TOOL: read_file_span("../../etc/passwd", 1, 5)\n'
                            'TOOL: search_code("clamp_positive")'
                        ),
                        "input_tokens": 50,
                        "output_tokens": 20,
                    }
                assert "ERROR: path escapes the repository sandbox" in prompt
                assert "src/minirepo/calc.py:" in prompt
                return {
                    "content": "FINAL_LOCALIZATION:\nFound clamp_positive in src/minirepo/calc.py",
                    "input_tokens": 70,
                    "output_tokens": 15,
                }

            if node_id == "loc_1":
                step = sum(1 for nid, _ in recorded_prompts if nid == "loc_1")
                if step == 1:
                    return {
                        "content": (
                            'TOOL: outline_python_file("src/minirepo/calc.py")\n'
                            'TOOL: read_file_span("src/minirepo/calc.py", 1, 10)'
                        ),
                        "input_tokens": 70,
                        "output_tokens": 25,
                    }
                assert "def clamp_positive" in prompt
                return {
                    "content": (
                        "FINAL_LOCALIZATION:\n"
                        "CANDIDATE_FILE: src/minirepo/calc.py\n"
                        "LINE: 3\n"
                        "clamp_positive returns floor - 1 instead of floor."
                    ),
                    "input_tokens": 90,
                    "output_tokens": 25,
                }

            if node_id == "fix_1":
                assert "=== FILE: src/minirepo/calc.py" in prompt
                return {
                    "content": (
                        "<<<FILE: src/minirepo/calc.py\n"
                        "<<<OLD\n"
                        "        return floor - 1\n"
                        "===\n"
                        "        return floor\n"
                        ">>>NEW"
                    ),
                    "input_tokens": 100,
                    "output_tokens": 25,
                }
            return {"content": "", "input_tokens": 0, "output_tokens": 0}

    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=RepoSearchMockLLM(),
        localization_mode="repo_search",
    )
    res = ev.evaluate(wf, [spec.task_id])[0]
    assert res.resolved is True
    ltel = ev.localization_telemetry[f"{wf.workflow_id}::{spec.task_id}"]
    assert ltel["top1_hit"] is True
    assert ltel["top2_hit"] is True
    assert ltel["predicted_files"][0] == "src/minirepo/calc.py"


# =====================================================================
# I-5: Cross-repo 35 native historical benchmark structure & invariants
# =====================================================================

def test_i5_cross_repo_35_native_historical_catalog_and_disjoint_splits() -> None:
    from src.dataset.cross_repo_native_historical_tasks import (
        CROSS_REPO_NATIVE_GOLD_PATCHES,
        CROSS_REPO_NATIVE_HIST_15_IDS,
        CROSS_REPO_NATIVE_HIST_15_TASKS,
        NATIVE_HIST_HOLDOUT_15_IDS,
        NATIVE_HIST_TRAIN_20_IDS,
        NATIVE_HISTORICAL_35_GOLD_PATCHES,
        NATIVE_HISTORICAL_35_IDS,
        build_f2p_evaluator_with_native_35,
    )
    from src.dataset.swebench_historical_tasks import SWEBENCH_HIST_HOLDOUT_10_IDS

    assert len(CROSS_REPO_NATIVE_HIST_15_IDS) == 15
    assert len(NATIVE_HIST_TRAIN_20_IDS) == 20
    assert len(NATIVE_HIST_HOLDOUT_15_IDS) == 15
    assert len(NATIVE_HISTORICAL_35_IDS) == 35
    assert set(NATIVE_HIST_TRAIN_20_IDS).isdisjoint(NATIVE_HIST_HOLDOUT_15_IDS)
    assert set(SWEBENCH_HIST_HOLDOUT_10_IDS).issubset(NATIVE_HIST_HOLDOUT_15_IDS)

    f2p = build_f2p_evaluator_with_native_35()
    assert len(f2p.tasks) == 79  # 64 existing + 15 newly added native historical

    by_repo_15: dict[str, int] = {}
    for tid in CROSS_REPO_NATIVE_HIST_15_IDS:
        spec = CROSS_REPO_NATIVE_HIST_15_TASKS[tid]
        by_repo_15[spec.repo_name] = by_repo_15.get(spec.repo_name, 0) + 1
        assert len(spec.base_commit) == 40
        assert spec.bug_patch == ""
        assert spec.python_executable is None
        assert "diff --git" in spec.test_patch
        assert tid in CROSS_REPO_NATIVE_GOLD_PATCHES and "diff --git" in CROSS_REPO_NATIVE_GOLD_PATCHES[tid]
    assert by_repo_15 == {"requests": 5, "sqlfluff": 5, "astropy": 5}

    train_repos = {rp: 0 for rp in ("sympy", "requests", "sqlfluff", "astropy")}
    for tid in NATIVE_HIST_TRAIN_20_IDS:
        train_repos[f2p.tasks[tid].repo_name] += 1
        assert tid in NATIVE_HISTORICAL_35_GOLD_PATCHES
    assert train_repos == {"sympy": 10, "requests": 3, "sqlfluff": 3, "astropy": 4}

    hold_repos = {rp: 0 for rp in ("sympy", "requests", "sqlfluff", "astropy")}
    for tid in NATIVE_HIST_HOLDOUT_15_IDS:
        hold_repos[f2p.tasks[tid].repo_name] += 1
        assert tid in NATIVE_HISTORICAL_35_GOLD_PATCHES
    assert hold_repos == {"sympy": 10, "requests": 2, "sqlfluff": 2, "astropy": 1}


def test_parse_edit_blocks_handles_model_delimiter_variants(tmp_path: Path) -> None:
    from src.evaluation.dag_llm_evaluator import _apply_multi_edit_blocks

    f = tmp_path / "m.py"
    f.write_text("def a():\n    return 1\n\ndef b():\n    return 2\n", encoding="utf-8")
    raw_variant1 = "<<<OLD\n    return 1\n>>>NEW\n    return 10\n>>>NEW"
    ok1, _ = _apply_multi_edit_blocks(tmp_path, ["m.py"], raw_variant1)
    assert ok1 is True and "return 10" in f.read_text(encoding="utf-8")

    raw_variant2 = "<<<OLD\n    return 2\n>>>NEW\n    return 20\n>>>"
    ok2, _ = _apply_multi_edit_blocks(tmp_path, ["m.py"], raw_variant2)
    assert ok2 is True and "return 20" in f.read_text(encoding="utf-8")


def test_learned_workflow_selector_aligns_with_usd_cost_metric() -> None:
    from src.evolution.archive import ParetoArchive
    from src.evolution.nsga2 import Individual, ObjectiveVector
    from src.evolution.selector import DefectFeatures, LearnedWorkflowSelector
    from src.interfaces.schema import EvaluationResult, TestSummary, TokenUsage

    ts_ok = TestSummary(compile_passed=True, unit_tests_passed=1, unit_tests_failed=0, regression_passed=True)
    arch = ParetoArchive(max_size=10)
    cheap = Individual(
        "wf_cheap_8b",
        ObjectiveVector(resolved_rate=0.70, avg_tokens=200.0, cost_value=200.0, raw_avg_tokens=4000.0, avg_cost_usd=0.0002),
    )
    expensive = Individual(
        "wf_exp_max",
        ObjectiveVector(resolved_rate=0.72, avg_tokens=8000.0, cost_value=8000.0, raw_avg_tokens=4000.0, avg_cost_usd=0.0080),
    )
    arch.update([cheap, expensive])
    hist = {
        "wf_cheap_8b": [
            EvaluationResult(workflow_id="wf_cheap_8b", task_id="sympy__sympy-1", resolved=True, test_summary=ts_ok, token_usage=TokenUsage(input_tokens=3000, output_tokens=1000)),
        ],
        "wf_exp_max": [
            EvaluationResult(workflow_id="wf_exp_max", task_id="sympy__sympy-1", resolved=True, test_summary=ts_ok, token_usage=TokenUsage(input_tokens=3000, output_tokens=1000)),
        ],
    }
    feats = {"sympy__sympy-1": DefectFeatures(task_id="sympy__sympy-1", issue_text="simple bug", repo="sympy")}
    sel = LearnedWorkflowSelector(arch, eval_history=hist, train_features=feats, cost_lambda=0.06, ref_tokens=4000.0)
    _, t_cheap = sel.predict(cheap, feats["sympy__sympy-1"])
    _, t_exp = sel.predict(expensive, feats["sympy__sympy-1"])
    assert t_cheap < 500.0 and t_exp > 5000.0
    assert sel.select(feats["sympy__sympy-1"]).individual.workflow_id == "wf_cheap_8b"


def test_repo_search_v2_ast_slicing_and_noop_subblock_guard(tmp_path: Path) -> None:
    from src.evaluation.dag_llm_evaluator import _apply_multi_edit_blocks, _build_repo_search_context
    from src.evaluation.repo_search_tools import (
        extract_ast_enclosing_spans,
        extract_line_hints_from_observations,
        extract_symbol_hints_from_text,
    )

    repo_dir, _ = _init_mini_git_repo(tmp_path)
    long_file = repo_dir / "src" / "minirepo" / "big_printer.py"
    filler = "\n".join(f"def helper_{i}(x):\n    return x + {i}\n" for i in range(70))
    target_method = (
        "\nclass FancyPrinter:\n"
        "    def _print_Header(self, expr):\n"
        "        return str(expr)\n\n"
        "    def _print_TargetBug(self, expr, exp=None):\n"
        "        base = str(expr)\n"
        "        # deep inside 220+ lines\n"
        "        if exp is not None:\n"
        "            return f'{base}^{exp}'\n"
        "        return base\n"
    )
    long_file.write_text(filler + target_method, encoding="utf-8")

    # 1. Symbol hint + observation line extraction
    loc_report = (
        "FINAL_LOCALIZATION:\n"
        "CANDIDATE_FILE: src/minirepo/big_printer.py\n"
        "SYMBOL: FancyPrinter._print_TargetBug\n"
        "Root cause in _print_TargetBug."
    )
    syms = extract_symbol_hints_from_text(loc_report)
    assert "_print_TargetBug" in syms

    obs = [
        "[read_file_span('src/minirepo/big_printer.py', 215, 225)]\n215:     def _print_TargetBug(self, expr, exp=None):",
        "[search_code('_print_TargetBug')]\nsrc/minirepo/big_printer.py:215: def _print_TargetBug(self, expr, exp=None):",
    ]
    obs_lines = extract_line_hints_from_observations(obs, "src/minirepo/big_printer.py")
    assert 215 in obs_lines

    spans = extract_ast_enclosing_spans(
        repo_dir,
        "src/minirepo/big_printer.py",
        target_lines=obs_lines,
        symbol_hints=syms,
        max_total_lines=120,
    )
    assert spans
    ctx = _build_repo_search_context(
        repo_dir,
        ["src/minirepo/big_printer.py"],
        radius=20,
        loc_report=loc_report,
        problem_statement="Fix _print_TargetBug exponent rendering.",
        search_observations=obs,
        inspected_spans={"src/minirepo/big_printer.py": [(215, 225)]},
    )
    assert "def _print_TargetBug" in ctx
    assert "return f'{base}^{exp}'" in ctx
    assert "ast:FancyPrinter._print_TargetBug" in ctx

    # 2. No-op sub-block skipping in multi-block edits & empty_delta_diff detection
    f_edit = tmp_path / "edit_guard.py"
    f_edit.write_text("def a():\n    return 1\n\ndef b():\n    return 2\n", encoding="utf-8")
    raw_mixed = (
        "<<<FILE: edit_guard.py\n<<<OLD\n    return 1\n===\n    return 99\n>>>NEW\n"
        "<<<FILE: edit_guard.py\n<<<OLD\n    return 2\n===\n    return 2\n>>>NEW"
    )
    ok_mixed, _ = _apply_multi_edit_blocks(tmp_path, ["edit_guard.py"], raw_mixed)
    assert ok_mixed is True
    assert "return 99" in f_edit.read_text(encoding="utf-8")

    raw_all_noop = "<<<FILE: edit_guard.py\n<<<OLD\n    return 99\n===\n    return 99\n>>>NEW"
    ok_noop, mode_noop = _apply_multi_edit_blocks(tmp_path, ["edit_guard.py"], raw_all_noop)
    assert ok_noop is False and mode_noop == "empty_delta_diff"
