"""Phase 9 / I-4：零先验全仓多跳检索的只读沙箱工具集（纯标准库 + 本地 `git grep`）。

设计约束：
1. **严格只读**：本模块不包含任何写文件/执行任意命令的能力，仅调用 `git ls-files` / `git grep`；
2. **路径沙箱**：所有路径参数必须解析到 `wt_dir` 内部，拒绝绝对路径、`..` 越界与 `.git` 目录；
3. **零测试泄漏**：`list_repo_files` / `search_code` 自动过滤测试目录与测试文件，并支持传入
   `blocked_terms`（隐藏 test_patch 中新增的测试函数名）拒绝检索，杜绝暴露隐藏测试；
4. 工具调用协议：`TOOL: search_code("...")` / `TOOL: outline_python_file("...")` /
   `TOOL: read_file_span("...", 10, 80)` / `TOOL: list_repo_files("subdir")`。
"""
from __future__ import annotations

import ast
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Iterable, Sequence

__all__ = [
    "RepoSearchError",
    "is_test_path",
    "safe_repo_path",
    "list_repo_files",
    "search_code",
    "outline_python_file",
    "read_file_span",
    "parse_tool_calls",
    "execute_tool_call",
    "extract_issue_keywords",
    "keyword_seed_snippets",
    "hidden_test_names_from_patch",
    "rank_files_from_observations",
]

MAX_SPAN_LINES = 120
_TEST_DIR_PARTS = {"tests", "test", "testing", "__tests__"}
_SKIP_DIR_PARTS = {".git", "__pycache__", ".tox", ".eggs", "build", "dist", "node_modules", ".mypy_cache", ".pytest_cache"}
_TOOL_RE = re.compile(r"TOOL:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\((.*)\)\s*$", re.M)
_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{3,}\b")
_BACKTICK_RE = re.compile(r"`([^`\n]{2,80})`")
_HIDDEN_TEST_DEF_RE = re.compile(r"^\+\s*(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)", re.M)
_REPRO_FILENAME = "_bugfixmas_repro.py"

_STOPWORDS = {
    "this", "that", "with", "from", "when", "then", "than", "should", "would", "could", "instead", "returns",
    "return", "raise", "raises", "error", "errors", "value", "values", "issue", "fails", "fail", "failing",
    "because", "which", "where", "while", "there", "their", "these", "those", "into", "only", "also", "does",
    "have", "has", "been", "being", "were", "will", "what", "about", "after", "before", "under", "over",
    "true", "false", "none", "self", "class", "def", "import", "python", "function", "method", "object",
    "objects", "expected", "actual", "result", "results", "using", "used", "like", "some", "more", "most",
    "make", "makes", "made", "case", "cases", "test", "tests", "file", "files", "line", "lines", "code",
    "call", "calls", "called", "type", "types", "list", "dict", "string", "number", "work", "works",
    "correct", "correctly", "properly", "wrong", "incorrect", "bug", "fix", "fixed", "support", "supports",
}


class RepoSearchError(ValueError):
    """越界路径 / 非法参数等工具调用错误。"""


def is_test_path(relpath: str) -> bool:
    rel = str(relpath).replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p]
    if not parts:
        return False
    if any(p in _TEST_DIR_PARTS for p in parts[:-1]):
        return True
    name = parts[-1]
    return name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py" or name == _REPRO_FILENAME


def _is_skipped(relpath: str) -> bool:
    parts = [p for p in str(relpath).replace("\\", "/").split("/") if p]
    return any(p in _SKIP_DIR_PARTS for p in parts)


def safe_repo_path(wt_dir: Path | str, relpath: str, *, must_exist: bool = True) -> Path:
    """把模型给出的相对路径解析到 wt_dir 内；越界、绝对路径或 .git 一律拒绝。"""
    root = Path(wt_dir).resolve()
    raw = str(relpath or "").strip().strip("'\"").replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise RepoSearchError(f"absolute paths are not allowed: {relpath!r}")
    while raw.startswith("./"):
        raw = raw[2:]
    target = (root / raw).resolve()
    if target != root and not target.is_relative_to(root):
        raise RepoSearchError(f"path escapes the repository sandbox: {relpath!r}")
    if ".git" in target.relative_to(root).parts:
        raise RepoSearchError(f"access to .git is not allowed: {relpath!r}")
    if must_exist and not target.exists():
        raise RepoSearchError(f"path does not exist: {relpath!r}")
    return target


def _git_ls_files(wt_dir: Path) -> list[str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(wt_dir), "ls-files", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if proc.returncode == 0:
            return [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    except (OSError, subprocess.TimeoutExpired):
        pass
    out: list[str] = []
    root = Path(wt_dir)
    for fp in root.rglob("*"):
        if fp.is_file():
            out.append(fp.relative_to(root).as_posix())
    return out


def list_repo_files(wt_dir: Path | str, subdir: str = "", max_entries: int = 80) -> list[str]:
    """列出 `subdir` 下的直接子目录（以 `/` 结尾，附 .py 文件计数）与非测试 .py 源文件。"""
    root = Path(wt_dir).resolve()
    base = safe_repo_path(root, subdir or ".", must_exist=True)
    if not base.is_dir():
        raise RepoSearchError(f"not a directory: {subdir!r}")
    prefix = base.relative_to(root).as_posix()
    prefix = "" if prefix == "." else prefix.rstrip("/") + "/"

    dir_counts: Counter[str] = Counter()
    files: list[str] = []
    for rel in _git_ls_files(root):
        if not rel.endswith(".py") or is_test_path(rel) or _is_skipped(rel):
            continue
        if prefix and not rel.startswith(prefix):
            continue
        tail = rel[len(prefix):]
        if "/" in tail:
            dir_counts[prefix + tail.split("/", 1)[0] + "/"] += 1
        else:
            files.append(rel)
    entries = [f"{d} ({n} py files)" for d, n in sorted(dir_counts.items())] + sorted(files)
    if len(entries) > max_entries:
        entries = entries[:max_entries] + [f"... ({len(entries) - max_entries} more entries truncated)"]
    return entries


def hidden_test_names_from_patch(test_patch: str) -> list[str]:
    """提取隐藏 test_patch 中新增的测试函数名（用于检索拒绝名单，绝不注入 Prompt）。"""
    return sorted(set(_HIDDEN_TEST_DEF_RE.findall(test_patch or "")))


def search_code(
    wt_dir: Path | str,
    pattern: str,
    max_hits: int = 25,
    *,
    blocked_terms: Sequence[str] = (),
    regex: bool = False,
) -> list[str]:
    """`git grep -n` 检索非测试 .py 源码，返回 `relpath:line: text` 行（自动排除测试文件）。"""
    pat = str(pattern or "").strip()
    if len(pat) < 2:
        raise RepoSearchError("search pattern too short")
    low = pat.lower()
    for term in blocked_terms:
        if term and term.lower() in low:
            raise RepoSearchError("search pattern refers to a hidden evaluation test and is blocked")
    root = Path(wt_dir).resolve()
    cmd = ["git", "-C", str(root), "grep", "-n", "-I", "--untracked", "--no-color"]
    cmd += ["-E" if regex else "-F", "-e", pat, "--", "*.py"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired as exc:
        raise RepoSearchError(f"search timeout: {exc}") from exc
    if proc.returncode not in (0, 1):
        raise RepoSearchError((proc.stderr or "git grep failed").strip()[:200])
    hits: list[str] = []
    for ln in proc.stdout.splitlines():
        parts = ln.split(":", 2)
        if len(parts) < 3:
            continue
        rel, lineno, text = parts
        if is_test_path(rel) or _is_skipped(rel):
            continue
        hits.append(f"{rel}:{lineno}: {text.strip()[:160]}")
        if len(hits) >= max_hits:
            break
    return hits


def outline_python_file(wt_dir: Path | str, relpath: str, max_items: int = 120) -> list[str]:
    """用 `ast` 提取类 / 函数及其起止行号。"""
    fp = safe_repo_path(wt_dir, relpath)
    if not fp.is_file():
        raise RepoSearchError(f"not a file: {relpath!r}")
    src = fp.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        raise RepoSearchError(f"cannot parse {relpath!r}: {exc.msg}") from exc
    items: list[str] = []

    def _walk(nodes: Iterable[ast.AST], depth: int) -> None:
        for node in nodes:
            if len(items) >= max_items:
                return
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = "class" if isinstance(node, ast.ClassDef) else "def"
                end = getattr(node, "end_lineno", node.lineno)
                items.append(f"{'  ' * depth}{kind} {node.name} (L{node.lineno}-L{end})")
                if isinstance(node, ast.ClassDef) and depth < 2:
                    _walk(node.body, depth + 1)

    _walk(tree.body, 0)
    total = src.count("\n") + 1
    return [f"# {relpath} ({total} lines)"] + items


def read_file_span(wt_dir: Path | str, relpath: str, start_line: int, end_line: int) -> str:
    """读取 [start_line, end_line] 行（1-based，最多 120 行，带行号）。"""
    fp = safe_repo_path(wt_dir, relpath)
    if not fp.is_file():
        raise RepoSearchError(f"not a file: {relpath!r}")
    lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
    try:
        s = max(1, int(start_line))
        e = int(end_line)
    except (TypeError, ValueError) as exc:
        raise RepoSearchError("start_line/end_line must be integers") from exc
    e = min(len(lines), max(s, e), s + MAX_SPAN_LINES - 1)
    if s > len(lines):
        raise RepoSearchError(f"start_line {s} beyond end of file ({len(lines)} lines)")
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))


def parse_tool_calls(text: str, max_calls: int = 3) -> list[tuple[str, tuple]]:
    """解析 `TOOL: name(args...)` 行，参数以 Python 字面量解析（安全 literal_eval）。"""
    calls: list[tuple[str, tuple]] = []
    for m in _TOOL_RE.finditer(text or ""):
        name, raw_args = m.group(1), m.group(2).strip()
        try:
            args = ast.literal_eval(f"({raw_args},)") if raw_args else ()
        except (ValueError, SyntaxError):
            args = (raw_args.strip("'\""),)
        if not isinstance(args, tuple):
            args = (args,)
        calls.append((name, args))
        if len(calls) >= max_calls:
            break
    return calls


def execute_tool_call(
    wt_dir: Path | str,
    name: str,
    args: Sequence,
    *,
    blocked_terms: Sequence[str] = (),
    max_chars: int = 1800,
) -> str:
    """执行单次只读工具调用并返回文本观测（异常转为 `ERROR: ...` 观测，绝不抛出）。"""
    try:
        if name == "search_code":
            hits = search_code(wt_dir, str(args[0]) if args else "", blocked_terms=blocked_terms)
            body = "\n".join(hits) if hits else "(no matches in non-test source files)"
        elif name == "outline_python_file":
            body = "\n".join(outline_python_file(wt_dir, str(args[0]) if args else ""))
        elif name == "read_file_span":
            if len(args) < 3:
                raise RepoSearchError("read_file_span(relpath, start_line, end_line) needs 3 arguments")
            body = read_file_span(wt_dir, str(args[0]), args[1], args[2])
        elif name == "list_repo_files":
            body = "\n".join(list_repo_files(wt_dir, str(args[0]) if args else ""))
        else:
            raise RepoSearchError(f"unknown tool {name!r}")
    except RepoSearchError as exc:
        body = f"ERROR: {exc}"
    except Exception as exc:  # 防御：任何意外都转为观测文本
        body = f"ERROR: {type(exc).__name__}: {str(exc)[:200]}"
    if len(body) > max_chars:
        body = body[:max_chars] + "\n... (truncated)"
    return body


def extract_issue_keywords(problem_statement: str, max_terms: int = 8) -> list[str]:
    """从公开问题描述中提取检索关键词（反引号符号优先，其次 CamelCase / snake_case 标识符）。"""
    text = problem_statement or ""
    terms: list[str] = []
    for m in _BACKTICK_RE.finditer(text):
        frag = m.group(1)
        for ident in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", frag):
            if ident.lower() not in _STOPWORDS:
                terms.append(ident)
    scored: list[tuple[int, str]] = []
    for ident in _IDENT_RE.findall(text):
        if ident.lower() in _STOPWORDS:
            continue
        score = 0
        if "_" in ident:
            score += 2
        if re.search(r"[a-z][A-Z]", ident) or (ident[0].isupper() and any(c.islower() for c in ident[1:])):
            score += 2
        if len(ident) >= 8:
            score += 1
        scored.append((score, ident))
    for _, ident in sorted(scored, key=lambda x: -x[0]):
        terms.append(ident)
    out: list[str] = []
    for t in terms:
        if t not in out:
            out.append(t)
        if len(out) >= max_terms:
            break
    return out


def rank_files_from_observations(observations: Sequence[str]) -> list[str]:
    """按检索观测中各源文件出现频次排序候选文件（用于定位兜底）。"""
    counter: Counter[str] = Counter()
    for obs in observations:
        for ln in (obs or "").splitlines():
            m = re.match(r"^([\w./-]+\.py):\d+:", ln.strip())
            if m and not is_test_path(m.group(1)):
                counter[m.group(1)] += 1
    return [f for f, _ in counter.most_common()]


def keyword_seed_snippets(
    wt_dir: Path | str,
    problem_statement: str,
    top_k: int = 3,
    radius: int = 25,
    *,
    blocked_terms: Sequence[str] = (),
) -> tuple[list[str], str]:
    """无专门定位子图时的单步盲修上下文：问题描述关键词 `git grep` Top-k 文件片段。

    返回 (候选文件列表, 带行号代码片段文本)。定义行（def/class）命中权重更高。
    """
    root = Path(wt_dir).resolve()
    file_score: Counter[str] = Counter()
    first_hit: dict[str, int] = {}
    for kw in extract_issue_keywords(problem_statement):
        try:
            hits = search_code(root, kw, max_hits=40, blocked_terms=blocked_terms)
        except RepoSearchError:
            continue
        for h in hits:
            rel, lineno, text = h.split(":", 2)
            is_def = bool(re.search(rf"\b(?:def|class)\s+{re.escape(kw)}\b", text))
            file_score[rel] += 5 if is_def else 1
            if is_def or rel not in first_hit:
                if is_def or rel not in first_hit:
                    first_hit.setdefault(rel, int(lineno))
                    if is_def:
                        first_hit[rel] = int(lineno)
    files = [f for f, _ in file_score.most_common(top_k)]
    sections: list[str] = []
    for rel in files:
        center = first_hit.get(rel, 1)
        try:
            span = read_file_span(root, rel, max(1, center - radius // 3), center + radius)
        except RepoSearchError:
            continue
        sections.append(f"=== FILE: {rel} (keyword search hit near line {center}) ===\n{span}")
    return files, "\n\n".join(sections)
