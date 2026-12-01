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
    "extract_symbol_hints_from_text",
    "extract_line_hints_from_observations",
    "extract_ast_enclosing_spans",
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


def extract_symbol_hints_from_text(text: str, max_terms: int = 8) -> list[str]:
    """从定位报告或问题描述中提取函数 / 方法 / 类符号名（显式 SYMBOL: / def / 反引号优先）。"""
    raw = text or ""
    ordered: list[str] = []

    def _push(sym: str) -> None:
        s = (sym or "").strip().strip("`'\"()[].,;:")
        if not s or len(s) < 3 or s.endswith(".py") or "/" in s:
            return
        if "." in s:
            parts = [p for p in s.split(".") if re.match(r"^[A-Za-z_][A-Za-z0-9_]{2,}$", p)]
            # 方法名 / 末段符号更精确，优先入列
            if parts:
                tail = parts[-1]
                if tail.lower() not in _STOPWORDS and tail not in ordered:
                    ordered.append(tail)
                if len(parts) >= 2:
                    qual = ".".join(parts[-2:])
                    if qual not in ordered:
                        ordered.append(qual)
            return
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{2,}$", s):
            return
        if s.lower() in _STOPWORDS:
            return
        if s not in ordered:
            ordered.append(s)

    for m in re.finditer(r"SYMBOL\s*:\s*([A-Za-z_][A-Za-z0-9_.]*)", raw, flags=re.IGNORECASE):
        _push(m.group(1))
    for m in re.finditer(r"\b(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", raw):
        _push(m.group(1))
    for m in _BACKTICK_RE.finditer(raw):
        frag = m.group(1).strip()
        for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", frag):
            _push(tok)
    for m in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*)\b", raw):
        _push(m.group(1))
    for kw in extract_issue_keywords(raw, max_terms=max_terms):
        _push(kw)
    return ordered[:max_terms]


def extract_line_hints_from_observations(observations: Sequence[str], relpath: str) -> list[int]:
    """从 ReAct 检索观测中提取命中 `relpath` 的行号（`read_file_span` 中心行与 `search_code` 命中行）。"""
    target_norm = str(relpath or "").replace("\\", "/").lstrip("./")
    if not target_norm:
        return []
    out: list[int] = []

    def _add(ln: int) -> None:
        if ln >= 1 and ln not in out:
            out.append(ln)

    esc = re.escape(target_norm)
    span_re = re.compile(rf"\[read_file_span\(\s*['\"]\.?/?{esc}['\"]\s*,\s*(\d+)\s*,\s*(\d+)\s*\)\]")
    hit_re = re.compile(rf"^\.?/?{esc}:(\d+):")

    for obs in reversed(list(observations or ())):
        if not obs:
            continue
        m_span = span_re.search(obs)
        if m_span:
            s, e = int(m_span.group(1)), int(m_span.group(2))
            _add((s + e) // 2)
            _add(s)
        for ln in obs.splitlines():
            m_hit = hit_re.match(ln.strip())
            if m_hit:
                _add(int(m_hit.group(1)))
    return out[:10]


def extract_ast_enclosing_spans(
    wt_dir: Path | str,
    relpath: str,
    *,
    target_lines: Sequence[int] = (),
    symbol_hints: Sequence[str] = (),
    inspected_spans: Sequence[tuple[int, int]] = (),
    max_total_lines: int = 180,
    max_func_lines: int = 125,
    fallback_radius: int = 40,
) -> list[tuple[int, int, str]]:
    """基于 Python AST 提取包裹目标符号/行号的完整函数或方法切片（1-based 闭区间）。

    严格零先验（只读 wt_dir 内单个非测试源码文件），解决超长源码文件下固定窗口截断函数体的瓶颈。
    返回 `[(start_line, end_line, label), ...]`，已合并重叠/相邻区间并受 `max_total_lines` 约束。
    """
    fp = safe_repo_path(wt_dir, relpath, must_exist=True)
    if not fp.is_file() or is_test_path(relpath):
        return []
    src = fp.read_text(encoding="utf-8", errors="ignore")
    lines = src.splitlines()
    n_lines = len(lines)
    if n_lines == 0:
        return []

    if n_lines <= max_total_lines:
        return [(1, n_lines, "full_file")]

    # AST 节点索引：(is_class, name, qualname, start_ln, end_ln)
    ast_defs: list[tuple[bool, str, str, int, int]] = []
    try:
        tree = ast.parse(src)

        def _collect(body: Iterable[ast.AST], prefix: str = "") -> None:
            for node in body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    dec_starts = [getattr(d, "lineno", node.lineno) for d in (getattr(node, "decorator_list", None) or ())]
                    s_ln = min([node.lineno, *dec_starts])
                    e_ln = int(getattr(node, "end_lineno", node.lineno) or node.lineno)
                    qual = f"{prefix}.{node.name}" if prefix else node.name
                    ast_defs.append((isinstance(node, ast.ClassDef), node.name, qual, s_ln, e_ln))
                    if isinstance(node, ast.ClassDef):
                        _collect(node.body, qual)
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        _collect(node.body, qual)

        _collect(tree.body)
    except SyntaxError:
        ast_defs = []

    valid_targets = [int(ln) for ln in target_lines if isinstance(ln, int) and 1 <= ln <= n_lines]

    def _enclosing_node(ln: int) -> tuple[bool, str, str, int, int] | None:
        funcs = [d for d in ast_defs if not d[0] and d[3] <= ln <= d[4]]
        if funcs:
            # 取最内层函数（跨度最小）
            return min(funcs, key=lambda d: (d[4] - d[3], -d[3]))
        classes = [d for d in ast_defs if d[0] and d[3] <= ln <= d[4]]
        if classes:
            return min(classes, key=lambda d: (d[4] - d[3], -d[3]))
        return None

    def _node_to_intervals(node: tuple[bool, str, str, int, int], focus_line: int | None = None) -> list[tuple[int, int, str]]:
        is_cls, _, qual, s_ln, e_ln = node
        span_len = e_ln - s_ln + 1
        if not is_cls and span_len <= max_func_lines:
            return [(max(1, s_ln - 1), min(n_lines, e_ln + 1), f"ast:{qual}")]
        if is_cls and span_len <= max_func_lines:
            return [(max(1, s_ln), min(n_lines, e_ln), f"ast:{qual}")]
        # 超长函数 / 类：保留头部签名 + 目标行附近大窗口
        if focus_line is not None and s_ln <= focus_line <= e_ln:
            win_s = max(s_ln, focus_line - 50)
            win_e = min(e_ln, focus_line + 60)
            res: list[tuple[int, int, str]] = []
            if win_s > s_ln + 10:
                res.append((s_ln, min(e_ln, s_ln + 8), f"ast:{qual}:header"))
            res.append((win_s, win_e, f"ast:{qual}:L{focus_line}"))
            return res
        cap = max_func_lines if not is_cls else min(max_func_lines, 75)
        return [(s_ln, min(e_ln, s_ln + cap - 1), f"ast:{qual}")]

    raw_candidates: list[tuple[int, int, str]] = []

    # 1. 优先：定位报告 / 问题描述中明确命中的 AST 函数或方法
    for sym in symbol_hints:
        s_clean = str(sym or "").strip()
        if not s_clean:
            continue
        exact_funcs = [d for d in ast_defs if not d[0] and (d[2] == s_clean or d[1] == s_clean)]
        if exact_funcs:
            for d in exact_funcs[:2]:
                focus = next((t for t in valid_targets if d[3] <= t <= d[4]), None)
                raw_candidates.extend(_node_to_intervals(d, focus_line=focus))
            continue
        exact_classes = [d for d in ast_defs if d[0] and (d[2] == s_clean or d[1] == s_clean)]
        if exact_classes:
            d = exact_classes[0]
            focus = next((t for t in valid_targets if d[3] <= t <= d[4]), None)
            if focus is not None:
                inner = _enclosing_node(focus)
                raw_candidates.extend(_node_to_intervals(inner or d, focus_line=focus))
            else:
                raw_candidates.extend(_node_to_intervals(d, focus_line=None))

    # 2. 次优：目标行号（LINE: / rel:line / search_code 命中行）包裹的 AST 函数
    for t_ln in valid_targets[:4]:
        enc = _enclosing_node(t_ln)
        if enc is not None:
            raw_candidates.extend(_node_to_intervals(enc, focus_line=t_ln))
        else:
            raw_candidates.append(
                (max(1, t_ln - fallback_radius), min(n_lines, t_ln + fallback_radius), f"line:L{t_ln}")
            )

    # 3. 保留 localizer 真实 read_file_span 观测过的区间（对齐 AST 边界防漏看）
    for sp_s, sp_e in list(inspected_spans or ())[-3:]:
        s_c = max(1, min(n_lines, int(sp_s)))
        e_c = max(s_c, min(n_lines, int(sp_e)))
        mid = (s_c + e_c) // 2
        enc = _enclosing_node(mid)
        if enc is not None and not enc[0] and (enc[4] - enc[3] + 1) <= max_func_lines:
            raw_candidates.append((max(1, min(s_c, enc[3] - 1)), min(n_lines, max(e_c, enc[4] + 1)), f"ast:{enc[2]}"))
        else:
            raw_candidates.append((s_c, min(n_lines, max(e_c, s_c + 60)), f"inspected:L{s_c}-L{e_c}"))

    if not raw_candidates:
        return [(1, min(n_lines, max(fallback_radius * 2, 80)), "file_head")]

    # 按优先级贪心纳入并合并重叠/相邻区间，严格遵守 max_total_lines 预算
    accepted: list[tuple[int, int, str]] = []
    used = 0
    for s, e, lbl in raw_candidates:
        s = max(1, min(n_lines, s))
        e = max(s, min(n_lines, e))
        # 计算与已有区间的增量行数
        merged_preview = sorted([*accepted, (s, e, lbl)], key=lambda x: x[0])
        collapsed: list[tuple[int, int, str]] = []
        for cs, ce, cl in merged_preview:
            if collapsed and cs <= collapsed[-1][1] + 6:
                ps, pe, pl = collapsed[-1]
                new_lbl = pl if cl in pl else f"{pl}+{cl}"
                collapsed[-1] = (ps, max(pe, ce), new_lbl)
            else:
                collapsed.append((cs, ce, cl))
        new_used = sum(ce - cs + 1 for cs, ce, _ in collapsed)
        if new_used <= max_total_lines:
            accepted = collapsed
            used = new_used
        elif not accepted:
            accepted = [(s, min(e, s + max_total_lines - 1), lbl)]
            used = accepted[0][1] - accepted[0][0] + 1
        elif used < max_total_lines - 20:
            rem = max_total_lines - used
            # 检查不重叠部分能否截断塞入
            if all(e < as_ or s > ae for as_, ae, _ in accepted):
                clipped_e = min(e, s + rem - 1)
                accepted = sorted([*accepted, (s, clipped_e, lbl)], key=lambda x: x[0])
                used = sum(ce - cs + 1 for cs, ce, _ in accepted)

    return accepted


def keyword_seed_snippets(
    wt_dir: Path | str,
    problem_statement: str,
    top_k: int = 3,
    radius: int = 25,
    *,
    blocked_terms: Sequence[str] = (),
) -> tuple[list[str], str]:
    """无专门定位子图时的单步盲修上下文：问题描述关键词 `git grep` Top-k 文件 + AST 函数级精准切片。

    返回 (候选文件列表, 带行号代码片段文本)。定义行（def/class）命中权重更高。
    """
    root = Path(wt_dir).resolve()
    file_score: Counter[str] = Counter()
    hit_lines: dict[str, list[int]] = {}
    kws = extract_issue_keywords(problem_statement)
    for kw in kws:
        try:
            hits = search_code(root, kw, max_hits=40, blocked_terms=blocked_terms)
        except RepoSearchError:
            continue
        for h in hits:
            rel, lineno, text = h.split(":", 2)
            ln_int = int(lineno)
            is_def = bool(re.search(rf"\b(?:def|class)\s+{re.escape(kw)}\b", text))
            file_score[rel] += 5 if is_def else 1
            lst = hit_lines.setdefault(rel, [])
            if is_def:
                lst.insert(0, ln_int)
            elif ln_int not in lst:
                lst.append(ln_int)
    files = [f for f, _ in file_score.most_common(top_k)]
    sections: list[str] = []
    for idx, rel in enumerate(files):
        t_lines = hit_lines.get(rel, [1])
        try:
            spans = extract_ast_enclosing_spans(
                root,
                rel,
                target_lines=t_lines[:3],
                symbol_hints=kws[:5],
                max_total_lines=(110 if idx == 0 else 75),
                max_func_lines=95,
                fallback_radius=max(20, radius),
            )
            file_lines = safe_repo_path(root, rel).read_text(encoding="utf-8", errors="ignore").splitlines()
        except RepoSearchError:
            continue
        for s_ln, e_ln, lbl in spans:
            body = "\n".join(f"{i}: {file_lines[i - 1]}" for i in range(s_ln, min(e_ln, len(file_lines)) + 1))
            sections.append(f"=== FILE: {rel} (lines {s_ln}-{e_ln}, {lbl}) ===\n{body}")
    return files, "\n\n".join(sections)
