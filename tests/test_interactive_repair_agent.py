"""Unit tests for Stage 4 Build 2 bounded interactive repair agent primitives."""

from pathlib import Path
import subprocess

from src.evaluation.interactive_repair_agent import (
    _tool_edit_file,
    _tool_read_file,
    _tool_run_python,
    _tool_search_code,
    parse_tool_call,
)


def _init_temp_git_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "t"], check=True)
    (repo / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
    return repo


def test_parse_tool_call_formats() -> None:
    p1 = parse_tool_call('Thinking...\n<tool_call>{"name": "read_file", "args": {"path": "mod.py"}}</tool_call>')
    assert p1 == ("read_file", {"path": "mod.py"})

    p2 = parse_tool_call('```json\n{"name": "finish", "args": {"summary": "done"}}\n```')
    assert p2 == ("finish", {"summary": "done"})

    p3 = parse_tool_call(
        'Thinking...\n<｜DSML｜ calls>\n<｜DSML｜ invoke name="read_file">\n'
        '<｜DSML｜ parameter name="path" string="true">sympy/core/expr.py</｜DSML｜ parameter>\n'
        '<｜DSML｜ parameter name="start_line" string="false">1</｜DSML｜ parameter>\n'
        '<｜DSML｜ parameter name="end_line" string="false">80</｜DSML｜ parameter>\n'
        '</｜DSML｜ invoke>\n</｜DSML｜ calls>'
    )
    assert p3 == ("read_file", {"path": "sympy/core/expr.py", "start_line": 1, "end_line": 80})

    assert parse_tool_call("no tool call here") is None


def test_transactional_edit_and_syntax_rollback(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path)

    # Syntax error must auto-revert cleanly
    ok, tag, msg = _tool_edit_file(repo, "mod.py", "return a - b", "return a + (")
    assert not ok
    assert tag == "syntax_reverted"
    assert "REVERTED" in msg
    assert "return a - b" in (repo / "mod.py").read_text(encoding="utf-8")

    # Valid edit must apply and show diff
    ok2, tag2, msg2 = _tool_edit_file(repo, "mod.py", "return a - b", "return a + b")
    assert ok2
    assert tag2 == "applied"
    assert "+    return a + b" in msg2


def test_read_and_search_tools(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path)
    out = _tool_read_file(repo, "mod.py", 1, 10)
    assert "1: def add(a, b):" in out
    hits = _tool_search_code(repo, "def add")
    assert "mod.py:1:" in hits


def test_run_python_blocks_git_history_cheat(tmp_path: Path) -> None:
    repo = _init_temp_git_repo(tmp_path)
    out = _tool_run_python(repo, "python3", 'import subprocess; subprocess.run(["git", "log"])')
    assert "forbids subprocess/git/pip/shell" in out
