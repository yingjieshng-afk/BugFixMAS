"""Stage 3 offline unit tests: Att0Snapshot contract, byte-identical Golden Replay,
D2 internal_pass + regression_degenerate capture, withheld feedback, evidence injection,
retry_temperature isolation, and schema.py SHA-256 invariance (0 API calls).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.dataset.f2p_patch_evaluator import F2PPatchEvaluator, F2PTaskSpec
from src.evaluation.att0_snapshot import (
    EXPECTED_SCHEMA_SHA256,
    Att0Snapshot,
    compute_schema_sha256,
    estimate_tokens_usd,
    load_snapshots_jsonl,
    make_snapshot_id,
    save_snapshots_jsonl,
)
from src.evaluation.dag_llm_evaluator import MultiAgentDAGEvaluator
from src.interfaces.schema import (
    AgentNodeSpec,
    AgentRole,
    FeedbackPolicy,
    ToolPermission,
    WorkflowConfig,
    WorkflowEdge,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _init_mini_repo(tmp_path: Path, *, with_existing_test: bool = True) -> tuple[Path, str]:
    repos_dir = tmp_path / "repos"
    repo = repos_dir / "minilib"
    (repo / "minilib").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "minilib" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "minilib" / "calc.py").write_text(
        "def add_one(x: int) -> int:\n"
        "    # buggy implementation\n"
        "    return x + 2\n",
        encoding="utf-8",
    )
    if with_existing_test:
        (repo / "tests" / "test_calc.py").write_text(
            "from minilib.calc import add_one\n\n"
            "def test_smoke():\n"
            "    assert isinstance(add_one(1), int)\n",
            encoding="utf-8",
        )
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init buggy")
    base_commit = _git(repo, "rev-parse", "HEAD")
    return repos_dir, base_commit


def _make_workflow(max_outer_retries: int = 1) -> WorkflowConfig:
    return WorkflowConfig(
        workflow_id="wf_stage3_test",
        nodes=[
            AgentNodeSpec(
                agent_id="fix_1",
                role=AgentRole.REPAIR,
                model_id="Qwen3-8B",
                tools=["read_file", "write_repo"],
                tool_permissions=[ToolPermission.READ_ONLY, ToolPermission.WRITE_REPO],
                max_tokens=1024,
                prompt_template="Fix {task_id} in {target_file}.",
            ),
            AgentNodeSpec(
                agent_id="test_1",
                role=AgentRole.TESTER,
                model_id="Qwen3-8B",
                tools=["run_pytest"],
                tool_permissions=[ToolPermission.READ_ONLY, ToolPermission.EXEC_TEST],
                max_tokens=1024,
                prompt_template="Test {task_id}.",
            ),
        ],
        edges=[WorkflowEdge(source="fix_1", target="test_1", data_key="candidate_patch")],
        feedback_policy=FeedbackPolicy(
            max_outer_retries=max_outer_retries,
            route_on_compile_fail="repair",
            route_on_unit_test_fail="repair",
            route_on_regression_fail="repair",
        ),
    )


def _hidden_test_patch(new_file: bool = False) -> str:
    if new_file:
        return (
            "diff --git a/tests/test_new_hidden.py b/tests/test_new_hidden.py\n"
            "new file mode 100644\n"
            "index 0000000..1111111\n"
            "--- /dev/null\n"
            "+++ b/tests/test_new_hidden.py\n"
            "@@ -0,0 +1,4 @@\n"
            "+from minilib.calc import add_one\n"
            "+\n"
            "+def test_hidden_new_case():\n"
            "+    assert add_one(3) == 4\n"
        )
    return (
        "diff --git a/tests/test_calc.py b/tests/test_calc.py\n"
        "--- a/tests/test_calc.py\n"
        "+++ b/tests/test_calc.py\n"
        "@@ -2,3 +2,6 @@ from minilib.calc import add_one\n"
        " \n"
        " def test_smoke():\n"
        "     assert isinstance(add_one(1), int)\n"
        "+\n"
        "+def test_hidden_add_one():\n"
        "+    assert add_one(3) == 4\n"
    )


def test_schema_sha256_strictly_unchanged() -> None:
    assert compute_schema_sha256() == EXPECTED_SCHEMA_SHA256


def test_snapshot_jsonl_roundtrip_and_pricing(tmp_path: Path) -> None:
    sid = make_snapshot_id("minilib__t1", "wf1", "deepseek-v4.1-flash", 0)
    assert sid == make_snapshot_id("minilib__t1", "wf1", "deepseek-v4.1-flash", 0)
    assert len(sid) == 64

    snap = Att0Snapshot(
        snapshot_id=sid,
        task_id="minilib__t1",
        repo="minilib",
        base_commit="abc1234",
        bug_patch_sha256="0" * 64,
        workflow_id="wf1",
        localization_mode="oracle_window",
        att0_model="deepseek-v4.1-flash",
        sample_idx=0,
        code_git_sha="deadbeef1234",
        schema_sha256=EXPECTED_SCHEMA_SHA256,
        loc_report="LINE: 3",
        search_candidate_files=["minilib/calc.py"],
        inspected_spans=[{"file": "minilib/calc.py", "start": 1, "end": 3}],
        att0_patch="diff --git a/minilib/calc.py b/minilib/calc.py\n",
        att0_apply_info={"info": "exact", "applied": True},
        att0_stage="repro_fail",
        feedback_ctx="unit_test:repro_test_failed",
        att0_failed=True,
        repro_script="from minilib.calc import add_one\nassert add_one(3) == 4\n",
        repro_valid=True,
        repro_status_on_buggy="failed",
        regression_degenerate=False,
        n_regression_files=1,
        att0_tokens_by_model={"Qwen3-8B": {"input": 1000, "output": 500}},
        att0_usd=estimate_tokens_usd({"Qwen3-8B": {"input": 1000, "output": 500}}),
        att0_wall_s=0.42,
        att0_in_tokens=1000,
        att0_out_tokens=500,
    )
    out_file = save_snapshots_jsonl(tmp_path / "snaps.jsonl", [snap])
    loaded = load_snapshots_jsonl(out_file)
    assert len(loaded) == 1
    assert loaded[0] == snap
    expected_usd = (1000 * 0.14 + 500 * 0.28) / 1_000_000.0
    assert abs(loaded[0].att0_usd - expected_usd) < 1e-12


def test_golden_replay_att1_prompt_byte_identical_and_info_flow_invariant(tmp_path: Path) -> None:
    repos_dir, base_commit = _init_mini_repo(tmp_path, with_existing_test=True)
    spec = F2PTaskSpec(
        task_id="minilib__add_one",
        repo_name="minilib",
        target_relpath="minilib/calc.py",
        anchor_hint="def add_one",
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=False),
        pytest_args=["tests/test_calc.py", "-k", "test_hidden_add_one"],
        problem_statement="add_one(3) should return 4 instead of 5.",
        base_commit=base_commit,
        python_executable=sys.executable,
    )
    f2p = F2PPatchEvaluator(repos_dir=repos_dir, tasks={spec.task_id: spec}, timeout_sec=30)
    wf = _make_workflow(max_outer_retries=1)

    repro_code = "```python\nfrom minilib.calc import add_one\nassert add_one(3) == 4\n```"
    bad_edit = "<<<OLD\n    return x + 2\n===\n    return x + 3\n>>>NEW"
    good_edit = "<<<OLD\n    return x + 2\n===\n    return x + 1\n>>>NEW"

    class RecordingClient:
        def __init__(self, repair_responses: list[str]) -> None:
            self.calls: list[dict] = []
            self._repair_iter = iter(repair_responses)

        def chat(self, messages, model=None, max_tokens=None, **kwargs):
            nid = kwargs.get("node_id", "")
            prompt = messages[0]["content"]
            self.calls.append(
                {
                    "node_id": nid,
                    "model": model,
                    "max_tokens": max_tokens,
                    "temperature": kwargs.get("temperature", "__UNSET__"),
                    "prompt": prompt,
                }
            )
            if nid == "test_1":
                return {"content": repro_code, "input_tokens": 110, "output_tokens": 40}
            return {"content": next(self._repair_iter), "input_tokens": 200, "output_tokens": 60}

    # 1) Production att0 -> att1 (also tapping att0_snapshot_sink on the exact same run)
    prod_snaps: list[Att0Snapshot] = []
    prod_client = RecordingClient([bad_edit, good_edit])
    ev_prod = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=prod_client,
        enable_repro_test=True,
        max_out_tokens=2000,
        att0_snapshot_sink=prod_snaps.append,
    )
    prod_res = ev_prod.evaluate(wf, [spec.task_id])
    assert prod_res[0].resolved is True
    assert len(prod_snaps) == 1
    prod_fix_calls = [c for c in prod_client.calls if c["node_id"] == "fix_1"]
    assert len(prod_fix_calls) == 2
    assert sum(1 for c in prod_client.calls if c["node_id"] == "test_1") == 1

    # 1b) Literal byte-for-byte Golden Replay from same-run snapshot (after JSONL roundtrip)
    prod_snap_file = save_snapshots_jsonl(tmp_path / "prod_att0_snap.jsonl", prod_snaps)
    prod_snap_loaded = load_snapshots_jsonl(prod_snap_file)[0]
    literal_replay_client = RecordingClient([good_edit])
    ev_literal = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=literal_replay_client,
        enable_repro_test=True,
        max_out_tokens=2000,
        replay_snapshot=prod_snap_loaded,
    )
    literal_res = ev_literal.evaluate(wf, [spec.task_id])
    assert literal_res[0].resolved is True
    assert len(literal_replay_client.calls) == 1
    assert literal_replay_client.calls[0]["prompt"] == prod_fix_calls[1]["prompt"]
    assert literal_replay_client.calls[0]["max_tokens"] == prod_fix_calls[1]["max_tokens"]
    assert literal_replay_client.calls[0]["model"] == prod_fix_calls[1]["model"]
    assert literal_replay_client.calls[0]["temperature"] == "__UNSET__"

    # 2) Separate harvest with stop_after_att0=True (zero att1 LLM calls)
    harvested: list[Att0Snapshot] = []
    harvest_client = RecordingClient([bad_edit])
    ev_harvest = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=harvest_client,
        enable_repro_test=True,
        max_out_tokens=2000,
        att0_snapshot_sink=harvested.append,
        stop_after_att0=True,
    )
    ev_harvest.evaluate(wf, [spec.task_id])
    assert len(harvested) == 1
    assert sum(1 for c in harvest_client.calls if c["node_id"] == "fix_1") == 1
    assert sum(1 for c in harvest_client.calls if c["node_id"] == "test_1") == 1

    snap_file = save_snapshots_jsonl(tmp_path / "att0_snaps.jsonl", harvested)
    snap = load_snapshots_jsonl(snap_file)[0]
    assert snap.att0_stage == "repro_fail"
    assert snap.att0_failed is True
    assert snap.repro_valid is True
    assert snap.repro_status_on_buggy == "failed"
    assert "AssertionError" in snap.repro_out_on_buggy
    assert snap.regression_degenerate is False
    assert snap.n_regression_files == 1
    assert snap.att0_out_tokens == 100
    assert snap.att0_usd > 0.0
    assert snap.schema_sha256 == EXPECTED_SCHEMA_SHA256

    # 3) Replay separate harvest snapshot -> byte-for-byte identical modulo random mkdtemp dir name
    import re as _re

    def _norm_wt(text: str) -> str:
        return _re.sub(r"dag_llm_wt_[A-Za-z0-9_]+", "dag_llm_wt_NORM", text)

    replay_client = RecordingClient([good_edit])
    ev_replay = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=replay_client,
        enable_repro_test=True,
        max_out_tokens=2000,
        replay_snapshot=snap,
    )
    replay_res = ev_replay.evaluate(wf, [spec.task_id])
    assert replay_res[0].resolved is True
    assert len(replay_client.calls) == 1  # No att0, no duplicate repro synthesis
    assert replay_client.calls[0]["node_id"] == "fix_1"
    assert _norm_wt(replay_client.calls[0]["prompt"]) == _norm_wt(prod_fix_calls[1]["prompt"])
    assert replay_client.calls[0]["max_tokens"] == prod_fix_calls[1]["max_tokens"]
    assert replay_client.calls[0]["model"] == prod_fix_calls[1]["model"]
    assert replay_client.calls[0]["temperature"] == "__UNSET__"

    # 4) Information-flow invariance: altering hidden test_patch does not change att1 prompt
    alt_spec = F2PTaskSpec(
        task_id=spec.task_id,
        repo_name=spec.repo_name,
        target_relpath=spec.target_relpath,
        anchor_hint=spec.anchor_hint,
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=False).replace("add_one(3) == 4", "add_one(99) == 100"),
        pytest_args=spec.pytest_args,
        problem_statement=spec.problem_statement,
        base_commit=spec.base_commit,
        python_executable=sys.executable,
    )
    f2p_alt = F2PPatchEvaluator(repos_dir=repos_dir, tasks={alt_spec.task_id: alt_spec}, timeout_sec=30)
    alt_client = RecordingClient([good_edit])
    ev_alt = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p_alt,
        llm_client=alt_client,
        enable_repro_test=True,
        max_out_tokens=2000,
        replay_snapshot=prod_snap_loaded,
    )
    ev_alt.evaluate(wf, [alt_spec.task_id])
    assert alt_client.calls[0]["prompt"] == prod_fix_calls[1]["prompt"]


def test_internal_pass_exports_snapshot_with_regression_degenerate_flag(tmp_path: Path) -> None:
    repos_dir, base_commit = _init_mini_repo(tmp_path, with_existing_test=False)
    spec = F2PTaskSpec(
        task_id="minilib__new_test_file",
        repo_name="minilib",
        target_relpath="minilib/calc.py",
        anchor_hint="def add_one",
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=True),
        pytest_args=["tests/test_new_hidden.py"],
        problem_statement="add_one(3) should return 4.",
        base_commit=base_commit,
        python_executable=sys.executable,
    )
    f2p = F2PPatchEvaluator(repos_dir=repos_dir, tasks={spec.task_id: spec}, timeout_sec=30)
    wf = _make_workflow(max_outer_retries=1)

    class FalsePassClient:
        def chat(self, messages, model=None, max_tokens=None, **kwargs):
            if kwargs.get("node_id") == "test_1":
                # Invalid repro that passes even on buggy code
                return {"content": "```python\nassert True\n```", "input_tokens": 50, "output_tokens": 20}
            return {
                "content": "<<<OLD\n    return x + 2\n===\n    return x + 3\n>>>NEW",
                "input_tokens": 80,
                "output_tokens": 30,
            }

    snaps: list[Att0Snapshot] = []
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=FalsePassClient(),
        enable_repro_test=True,
        att0_snapshot_sink=snaps.append,
    )
    res = ev.evaluate(wf, [spec.task_id])
    assert res[0].resolved is False  # Hidden test fails, demonstrating internal false pass
    assert len(snaps) == 1
    s = snaps[0]
    assert s.att0_stage == "internal_pass"
    assert s.att0_failed is False
    assert s.repro_valid is False
    assert s.regression_degenerate is True
    assert s.n_regression_files == 0


def test_withheld_feedback_evidence_provider_and_retry_temperature(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repos_dir, base_commit = _init_mini_repo(tmp_path, with_existing_test=True)
    spec = F2PTaskSpec(
        task_id="minilib__hooks",
        repo_name="minilib",
        target_relpath="minilib/calc.py",
        anchor_hint="def add_one",
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=False),
        pytest_args=["tests/test_calc.py", "-k", "test_hidden_add_one"],
        problem_statement="add_one(3) should return 4.",
        base_commit=base_commit,
        python_executable=sys.executable,
    )
    f2p = F2PPatchEvaluator(repos_dir=repos_dir, tasks={spec.task_id: spec}, timeout_sec=30)
    wf = _make_workflow(max_outer_retries=1)

    snap = Att0Snapshot(
        snapshot_id=make_snapshot_id(spec.task_id, wf.workflow_id, "Qwen3-8B", 0),
        task_id=spec.task_id,
        repo="minilib",
        base_commit=base_commit,
        bug_patch_sha256="",
        workflow_id=wf.workflow_id,
        localization_mode="oracle_window",
        att0_model="Qwen3-8B",
        sample_idx=0,
        code_git_sha="deadbeef",
        schema_sha256=EXPECTED_SCHEMA_SHA256,
        att0_stage="repro_fail",
        feedback_ctx="unit_test:repro_test_failed (exit=1): AssertionError: 5 != 4",
        att0_failed=True,
        repro_script="from minilib.calc import add_one\nassert add_one(3) == 4\n",
        repro_valid=True,
        repro_status_on_buggy="failed",
    )

    provider_seen: dict = {}

    def fake_provider(wt_dir: Path, s: Att0Snapshot, token_cap: int = 1200, blocked_terms=()):
        provider_seen["wt_dir_name"] = wt_dir.parent.name
        provider_seen["token_cap"] = token_cap
        provider_seen["blocked_terms"] = list(blocked_terms)
        return SimpleNamespace(
            text="[caller minilib/calc.py:1]\ndef add_one(x: int) -> int: ...",
            items=[{"relation": "caller", "file": "minilib/calc.py", "line": 1}],
            est_tokens=22,
            n_unknown=1,
            n_ambiguous=0,
            unresolved_counts={"callers_outside": 2},
        )

    captured_calls: list[dict] = []

    class CaptureClient:
        def chat(self, messages, model=None, max_tokens=None, **kwargs):
            captured_calls.append({"prompt": messages[0]["content"], "temperature": kwargs.get("temperature")})
            return {
                "content": "<<<OLD\n    return x + 2\n===\n    return x + 1\n>>>NEW",
                "input_tokens": 120,
                "output_tokens": 30,
            }

    monkeypatch.setenv("BUGFIX_WT_PREFIX", "dag_llm_wt_A_test_")
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=CaptureClient(),
        enable_repro_test=True,
        replay_snapshot=snap,
        retry_feedback_mode="withheld",
        retry_evidence_provider=fake_provider,
        retry_evidence_token_cap=900,
        retry_temperature=0.7,
    )
    res = ev.evaluate(wf, [spec.task_id])
    assert res[0].resolved is True
    assert len(captured_calls) == 1
    p = captured_calls[0]["prompt"]
    assert "AssertionError: 5 != 4" not in p
    assert "verification_failed: previous candidate did not pass verification." in p
    ev_pos = p.index("Structural evidence (current repo):\n[caller minilib/calc.py:1]")
    bug_pos = p.index("Buggy code:\n")
    assert ev_pos < bug_pos
    assert captured_calls[0]["temperature"] == pytest.approx(0.7)
    assert provider_seen["wt_dir_name"].startswith("dag_llm_wt_A_test_")
    assert provider_seen["token_cap"] == 900
    assert "test_hidden_add_one" in provider_seen["blocked_terms"]
    tel = ev.repair_telemetry[f"{wf.workflow_id}::{spec.task_id}"]
    assert tel["replay_mode"] is True
    assert tel["retry_feedback_mode"] == "withheld"
    assert tel["evidence_meta"]["unresolved_counts"] == {"callers_outside": 2}


def test_replay_snapshot_task_id_mismatch_raises(tmp_path: Path) -> None:
    repos_dir, base_commit = _init_mini_repo(tmp_path, with_existing_test=True)
    spec = F2PTaskSpec(
        task_id="minilib__actual",
        repo_name="minilib",
        target_relpath="minilib/calc.py",
        anchor_hint="def add_one",
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=False),
        pytest_args=["tests/test_calc.py"],
        problem_statement="fix it",
        base_commit=base_commit,
        python_executable=sys.executable,
    )
    f2p = F2PPatchEvaluator(repos_dir=repos_dir, tasks={spec.task_id: spec}, timeout_sec=30)
    wf = _make_workflow(max_outer_retries=1)
    bad_snap = Att0Snapshot(
        snapshot_id="x" * 64,
        task_id="minilib__OTHER",
        repo="minilib",
        base_commit=base_commit,
        bug_patch_sha256="",
        workflow_id=wf.workflow_id,
        localization_mode="oracle_window",
        att0_model="Qwen3-8B",
        sample_idx=0,
        code_git_sha="deadbeef",
        schema_sha256=EXPECTED_SCHEMA_SHA256,
    )

    class DummyClient:
        def chat(self, messages, **kwargs):
            return {"content": "", "input_tokens": 1, "output_tokens": 1}

    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=DummyClient(),
        replay_snapshot=bad_snap,
    )
    with pytest.raises(ValueError, match="task_id mismatch"):
        ev._run_task_in_worktree(wf, wf.nodes, spec, DummyClient())


def test_import_guard_runtime_error_converts_to_compile_feedback_and_allows_retry(tmp_path: Path) -> None:
    repos_dir, base_commit = _init_mini_repo(tmp_path, with_existing_test=True)
    # Make minilib/__init__.py eagerly import calc (mirrors sqlfluff/__init__.py -> errors.py)
    repo = repos_dir / "minilib"
    (repo / "minilib" / "__init__.py").write_text("from minilib.calc import add_one\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "eager import calc in __init__")
    base_commit = _git(repo, "rev-parse", "HEAD")

    spec = F2PTaskSpec(
        task_id="minilib__import_guard_crash",
        repo_name="minilib",
        target_relpath="minilib/calc.py",
        anchor_hint="def add_one",
        bug_patch="",
        test_patch=_hidden_test_patch(new_file=False),
        pytest_args=["tests/test_calc.py", "-k", "test_hidden_add_one"],
        problem_statement="add_one(3) should return 4.",
        base_commit=base_commit,
        python_executable=sys.executable,
    )
    f2p = F2PPatchEvaluator(repos_dir=repos_dir, tasks={spec.task_id: spec}, timeout_sec=30)
    wf = _make_workflow(max_outer_retries=1)

    # att0 breaks top-level import (NameError at class/module load time -> passes py_compile, fails import guard);
    # att1 fixes it cleanly.
    broken_import_edit = "<<<OLD\ndef add_one(x: int) -> int:\n===\nBROKEN_SENTINEL = UNDEFINED_BASE_NAME\ndef add_one(x: int) -> int:\n>>>NEW"
    good_edit = "<<<OLD\n    return x + 2\n===\n    return x + 1\n>>>NEW"

    class ImportCrashThenFixClient:
        def __init__(self) -> None:
            self.fix_prompts: list[str] = []

        def chat(self, messages, model=None, max_tokens=None, **kwargs):
            if kwargs.get("node_id") == "test_1":
                # Invalid repro so execution proceeds directly into _run_worktree_check -> _run_pytest
                return {"content": "```python\nassert True\n```", "input_tokens": 40, "output_tokens": 20}
            self.fix_prompts.append(messages[0]["content"])
            if len(self.fix_prompts) == 1:
                return {"content": broken_import_edit, "input_tokens": 100, "output_tokens": 30}
            return {"content": good_edit, "input_tokens": 110, "output_tokens": 30}

    snaps: list[Att0Snapshot] = []
    client = ImportCrashThenFixClient()
    ev = MultiAgentDAGEvaluator(
        f2p_evaluator=f2p,
        llm_client=client,
        enable_repro_test=True,
        att0_snapshot_sink=snaps.append,
    )
    res = ev.evaluate(wf, [spec.task_id])
    assert res[0].resolved is True
    assert len(snaps) == 1
    assert snaps[0].att0_stage == "compile"
    assert snaps[0].att0_failed is True
    assert "import_guard_failed:" in snaps[0].feedback_ctx
    assert "UNDEFINED_BASE_NAME" in snaps[0].feedback_ctx
    assert len(client.fix_prompts) == 2
    assert "import_guard_failed:" in client.fix_prompts[1]

    # Backward compatibility: snapshots serialized before repro_out_on_buggy default cleanly to ""
    raw = snaps[0].to_dict()
    raw.pop("repro_out_on_buggy", None)
    restored = Att0Snapshot.from_dict(raw)
    assert restored.repro_out_on_buggy == ""
