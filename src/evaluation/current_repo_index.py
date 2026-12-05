"""Stage 3 M1/v2: Lightweight Current-Version Structural Contract Slicer & Lexical Control.

v2 upgrades (driven directly by Step 2 G3=FIX_INDEX_FIRST forensic audit, +9.17 pp oracle_ctx gap):
1. Nested-function AST indexing (`parent_func_uid`): recurses into nested `FunctionDef`s so edits
   inside nested helpers (e.g. `Mod.eval -> doit`, `tree_cse -> _find_repeated`, `_scan -> f`)
   immediately retrieve their enclosing outer function header, local imports, and call context
   (`relation="enclosing_scope"`).
2. Import-block recovery (`relation="module_imports"`): when `feedback_ctx` reports `NameError`,
   `ImportError`, or `UnboundLocalError`, includes the target file's top-level import block.
3. Same-file contract priority BEFORE any cross-file noise:
   - Out-of-window same-file symbols referenced in `loc_report` (`relation="same_file_symbol"`),
   - Full head/tail of long edited functions exceeding `radius=35` (`relation="enclosing_scope"`),
   - Same-file callers, callees, subclasses, and overrides (`caller`, `callee`, `override`).
4. IDF-filtered attribute relations demoted to LAST priority (`MAX_ATTR_DF = 5`): drops ubiquitous
   generic attributes (e.g., SymPy `.args`, `.func`, `.shape`, `.expr`) that previously saturated
   the 1200-token cap on 34/40 tasks.

Hard invariants (unchanged from v1):
- Current-version only (zero `git log`/`git blame`), per-task lifetime, pure stdlib (`ast`+`configparser`).
- Zero test leakage (`is_test_path`, `safe_repo_path`, `_bugfixmas_repro.py`, `blocked_terms`).
- Explicit uncertainty (`MAX_AMBIGUOUS_CANDIDATES = 3`, `n_ambiguous`, `n_unknown`).
- Strict `token_cap` enforcement and equal-budget `build_lexical_slice` control.
"""

from __future__ import annotations

import ast
import configparser
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Iterable, Sequence

from src.evaluation.repo_search_tools import (
    RepoSearchError,
    extract_ast_enclosing_spans,
    extract_issue_keywords,
    extract_symbol_hints_from_text,
    is_test_path,
    safe_repo_path,
    search_code,
)

__all__ = [
    "EvidenceItem",
    "EvidencePack",
    "SymbolDef",
    "CurrentRepoIndex",
    "build_structural_slice",
    "build_lexical_slice",
    "estimate_tokens",
]

MAX_AMBIGUOUS_CANDIDATES = 3
MAX_ATTR_DF = 5  # Drop ubiquitous attributes appearing in > 5 indexed symbols (IDF filter)
DEFAULT_MAX_INDEXED_FILES = 180
DEFAULT_ITEM_TOKEN_CAP = 360
_SKIP_DIR_PARTS = {
    ".git",
    "__pycache__",
    ".tox",
    ".eggs",
    "build",
    "dist",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".venv",
    "venv",
}
_TRIVIAL_ATTRS = {
    "append", "extend", "insert", "pop", "remove", "clear", "copy", "sort", "reverse",
    "get", "items", "keys", "values", "update", "setdefault", "add", "discard",
    "strip", "lstrip", "rstrip", "split", "rsplit", "splitlines", "join", "replace",
    "lower", "upper", "startswith", "endswith", "format", "encode", "decode", "find",
    "index", "count", "isdigit", "isalpha", "isalnum", "isspace", "read", "write",
    "close", "open", "exists", "is_file", "is_dir", "resolve", "relative_to",
    "group", "groups", "match", "search", "findall", "sub", "compile",
    "info", "debug", "warning", "error", "exception",
    # Ubiquitous AST/math/container properties across sympy/sqlfluff/astropy
    "args", "func", "expr", "free_symbols", "shape", "dtype", "size", "raw",
    "segments", "parent", "children", "name", "value", "type", "data",
}
_TRIVIAL_CALLS = _TRIVIAL_ATTRS | {
    "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple", "frozenset",
    "range", "enumerate", "zip", "map", "filter", "any", "all", "min", "max", "sum",
    "sorted", "reversed", "isinstance", "issubclass", "hasattr", "getattr", "setattr",
    "delattr", "type", "super", "print", "repr", "id", "hash", "abs", "round",
    "next", "iter", "object", "ValueError", "TypeError", "KeyError", "AttributeError",
    "RuntimeError", "NotImplementedError", "IndexError", "AssertionError",
}
_TRACEBACK_FRAME_RE = re.compile(r'File\s+"([^"]+)",\s+line\s+(\d+),\s+in\s+([A-Za-z0-9_<>.]+)')
_DIFF_FILE_RE = re.compile(r"^\+\+\+\s+b/([^\n]+)$", re.M)
_DIFF_HUNK_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@", re.M)
_CONFIG_CALL_NAMES = {"get", "get_section", "set_value", "get_config", "config_get"}
_TYPE_TAG_CALL_NAMES = {"is_type", "get_child", "get_children", "recursive_crawl", "recursive_crawl_all"}


def estimate_tokens(text: str) -> int:
    """Deterministic lightweight token count proxy (~4 chars/token)."""
    s = text or ""
    if not s:
        return 0
    return max(1, (len(s) + 3) // 4)


def _is_skipped_rel(rel: str) -> bool:
    parts = [p for p in str(rel).replace("\\", "/").split("/") if p]
    return any(p in _SKIP_DIR_PARTS for p in parts)


def _contains_blocked(text: str, blocked_low: Sequence[str]) -> bool:
    if not blocked_low:
        return False
    low = (text or "").lower()
    return any(term in low for term in blocked_low)


@dataclass
class EvidenceItem:
    """Single provenance-tagged evidence slice from the current repository worktree."""

    relation: str  # enclosing_scope | module_imports | same_file_symbol | traceback_frame | caller | callee | override | base_class | config_producer | config_consumer | attr_producer | attr_consumer | lexical
    src: str
    dst: str
    file: str
    line: int
    snippet: str


@dataclass
class EvidencePack:
    """Bounded, provenance-rich evidence block returned by any EvidenceProvider."""

    text: str
    items: list[EvidenceItem]
    est_tokens: int
    n_unknown: int
    n_ambiguous: int
    unresolved_counts: dict[str, int] = field(default_factory=dict)


@dataclass
class SymbolDef:
    """Indexed Python class / function / method / nested-function definition."""

    relpath: str
    name: str
    qualname: str
    kind: str  # class | function | method | nested_function
    start_line: int
    end_line: int
    signature: str
    class_name: str | None = None
    parent_func_uid: str | None = None
    bases: tuple[str, ...] = ()
    attrs_written: set[str] = field(default_factory=set)
    attrs_read: set[str] = field(default_factory=set)
    calls: set[str] = field(default_factory=set)
    config_keys_read: set[str] = field(default_factory=set)
    config_keys_written: set[str] = field(default_factory=set)
    type_tags: set[str] = field(default_factory=set)

    @property
    def uid(self) -> str:
        return f"{self.relpath}::{self.qualname}"


def _extract_attr_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Attribute):
        name = str(node.attr or "")
        if name and not (name.startswith("__") and name.endswith("__")):
            return name
    return None


def _base_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _base_name(node.value)
    return ""


def _extract_str_constants(node: ast.AST) -> list[str]:
    out: list[str] = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        s = node.value.strip()
        if 2 <= len(s) <= 64 and re.match(r"^[A-Za-z0-9_.:-]+$", s):
            out.append(s)
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for elt in node.elts[:8]:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                s = elt.value.strip()
                if 2 <= len(s) <= 64 and re.match(r"^[A-Za-z0-9_.:-]+$", s):
                    out.append(s)
    return out


def _normalize_tb_path(wt_dir: Path, raw_path: str) -> str | None:
    p = str(raw_path or "").strip().replace("\\", "/")
    if not p or p.startswith("<") or "site-packages" in p or "/lib/python" in p:
        return None
    if "_bugfixmas_repro.py" in p:
        return None

    root = wt_dir.resolve()
    candidates: list[str] = []
    root_posix = root.as_posix().rstrip("/") + "/"
    if p.startswith(root_posix):
        candidates.append(p[len(root_posix):])
    for marker in ("/wt/", "/repo/"):
        if marker in p:
            candidates.append(p.split(marker, 1)[1])
    if not p.startswith("/"):
        candidates.append(p)

    for cand in candidates:
        cand = cand.lstrip("./")
        if not cand or is_test_path(cand) or _is_skipped_rel(cand):
            continue
        try:
            fp = safe_repo_path(root, cand, must_exist=True)
            if fp.is_file():
                rel = fp.relative_to(root).as_posix()
                if not is_test_path(rel):
                    return rel
        except RepoSearchError:
            continue
    return None


def _parse_traceback_frames(wt_dir: Path, feedback_ctx: str) -> list[tuple[str, int, str]]:
    frames: list[tuple[str, int, str]] = []
    seen: set[tuple[str, int, str]] = set()
    for m in _TRACEBACK_FRAME_RE.finditer(feedback_ctx or ""):
        rel = _normalize_tb_path(wt_dir, m.group(1))
        if not rel:
            continue
        ln = int(m.group(2))
        fn = m.group(3).strip()
        key = (rel, ln, fn)
        if key not in seen:
            seen.add(key)
            frames.append(key)
    frames.reverse()
    return frames


def _parse_patch_hunks_and_tokens(
    wt_dir: Path, patch_text: str
) -> tuple[dict[str, list[tuple[int, int]]], set[str], set[str]]:
    hunks: dict[str, list[tuple[int, int]]] = defaultdict(list)
    touched_attrs: set[str] = set()
    touched_keys: set[str] = set()
    cur_rel: str | None = None

    for raw in (patch_text or "").splitlines():
        if raw.startswith("+++ b/"):
            cand = raw[6:].strip()
            if cand != "/dev/null" and not is_test_path(cand) and not _is_skipped_rel(cand):
                try:
                    fp = safe_repo_path(wt_dir, cand, must_exist=True)
                    if fp.is_file():
                        cur_rel = fp.relative_to(wt_dir.resolve()).as_posix()
                    else:
                        cur_rel = None
                except RepoSearchError:
                    cur_rel = None
            else:
                cur_rel = None
        elif raw.startswith("@@ ") and cur_rel:
            m = _DIFF_HUNK_RE.match(raw)
            if m:
                old_s = int(m.group(1))
                old_len = int(m.group(2)) if m.group(2) is not None else 1
                hunks[cur_rel].append((max(1, old_s), max(1, old_s + max(old_len - 1, 0))))
        elif cur_rel and (raw.startswith("+") or raw.startswith("-")) and not raw.startswith(("+++ ", "--- ")):
            body = raw[1:]
            for am in re.finditer(r"\.([A-Za-z_][A-Za-z0-9_]{2,})\b", body):
                attr = am.group(1)
                if attr not in _TRIVIAL_ATTRS and not (attr.startswith("__") and attr.endswith("__")):
                    touched_attrs.add(attr)
            for km in re.finditer(r"""['"]([a-z][a-z0-9_.:-]{2,40})['"]""", body):
                touched_keys.add(km.group(1))

    return dict(hunks), touched_attrs, touched_keys


def _extract_anchor_files(wt_dir: Path, snap: Any) -> list[str]:
    root = wt_dir.resolve()
    ordered: list[str] = []

    def _add(rel: str | None) -> None:
        if not rel or is_test_path(rel) or _is_skipped_rel(rel):
            return
        try:
            fp = safe_repo_path(root, rel, must_exist=True)
            if fp.is_file() and fp.suffix == ".py":
                norm = fp.relative_to(root).as_posix()
                if norm not in ordered and not is_test_path(norm):
                    ordered.append(norm)
        except RepoSearchError:
            pass

    patch_text = str(getattr(snap, "att0_patch", "") or "")
    for m in _DIFF_FILE_RE.finditer(patch_text):
        _add(m.group(1).strip())

    for rel, _, _ in _parse_traceback_frames(root, str(getattr(snap, "feedback_ctx", "") or "")):
        _add(rel)

    for rel in (getattr(snap, "search_candidate_files", None) or ()):
        _add(str(rel))

    loc_report = str(getattr(snap, "loc_report", "") or "")
    for m in re.finditer(r"([A-Za-z0-9_./-]+\.py)", loc_report):
        _add(m.group(1))

    return ordered


def _resolve_import_to_relpath(wt_dir: Path, importer_rel: str, module: str | None, level: int) -> list[str]:
    root = wt_dir.resolve()
    imp_parts = Path(importer_rel).parts[:-1]
    candidates: list[Path] = []
    if level > 0:
        up = max(0, len(imp_parts) - (level - 1))
        base_dir = root.joinpath(*imp_parts[:up]) if up > 0 else root
        mod_parts = module.split(".") if module else []
        target_base = base_dir.joinpath(*mod_parts)
        candidates.extend([target_base.with_suffix(".py"), target_base / "__init__.py"])
    elif module:
        mod_parts = module.split(".")
        for prefix in (root, root / "src"):
            target_base = prefix.joinpath(*mod_parts)
            candidates.extend([target_base.with_suffix(".py"), target_base / "__init__.py"])
            if len(mod_parts) >= 2:
                parent_base = prefix.joinpath(*mod_parts[:-1])
                candidates.append(parent_base.with_suffix(".py"))

    resolved: list[str] = []
    for cand in candidates:
        try:
            r = cand.resolve()
            if r.is_file() and r.is_relative_to(root):
                rel = r.relative_to(root).as_posix()
                if not is_test_path(rel) and not _is_skipped_rel(rel) and rel not in resolved:
                    resolved.append(rel)
        except OSError:
            continue
    return resolved


class CurrentRepoIndex:
    """Per-task, in-memory AST & config structural index over the current worktree state (v2)."""

    def __init__(
        self,
        wt_dir: Path | str,
        anchor_files: Sequence[str] = (),
        *,
        max_indexed_files: int = DEFAULT_MAX_INDEXED_FILES,
    ) -> None:
        self.wt_dir = Path(wt_dir).resolve()
        self.max_indexed_files = max(10, int(max_indexed_files))
        self.indexed_files: list[str] = []
        self.file_lines: dict[str, list[str]] = {}
        self.file_import_end_line: dict[str, int] = {}
        self.symbols: dict[str, SymbolDef] = {}
        self.symbols_by_file: dict[str, list[SymbolDef]] = defaultdict(list)
        self.symbols_by_name: dict[str, list[SymbolDef]] = defaultdict(list)
        self.classes_by_name: dict[str, list[SymbolDef]] = defaultdict(list)
        self.subclasses_by_base: dict[str, list[SymbolDef]] = defaultdict(list)
        self.callers_by_callee: dict[str, list[SymbolDef]] = defaultdict(list)
        self.attr_producers: dict[str, list[SymbolDef]] = defaultdict(list)
        self.attr_consumers: dict[str, list[SymbolDef]] = defaultdict(list)
        self.config_producers: dict[str, list[tuple[str, int, str, str]]] = defaultdict(list)
        self.config_consumers: dict[str, list[SymbolDef]] = defaultdict(list)
        self.type_tag_users: dict[str, list[SymbolDef]] = defaultdict(list)
        self.import_aliases: dict[str, dict[str, str]] = defaultdict(dict)
        self.parse_errors: int = 0

        self._build(anchor_files)

    def _discover_scope_files(self, anchor_files: Sequence[str]) -> list[str]:
        root = self.wt_dir
        selected: list[str] = []
        seen: set[str] = set()

        def _push(rel: str) -> None:
            if rel in seen or not rel.endswith(".py") or is_test_path(rel) or _is_skipped_rel(rel):
                return
            try:
                fp = safe_repo_path(root, rel, must_exist=True)
                if fp.is_file():
                    norm = fp.relative_to(root).as_posix()
                    if norm not in seen and not is_test_path(norm):
                        seen.add(norm)
                        selected.append(norm)
            except RepoSearchError:
                pass

        for rel in anchor_files:
            _push(str(rel))

        # 1-hop import closure from anchor files
        for rel in list(selected):
            try:
                src = (root / rel).read_text(encoding="utf-8", errors="ignore")
                tree = ast.parse(src)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for target in _resolve_import_to_relpath(root, rel, alias.name, 0):
                            _push(target)
                elif isinstance(node, ast.ImportFrom):
                    for target in _resolve_import_to_relpath(root, rel, node.module, int(node.level or 0)):
                        _push(target)
                    for alias in node.names:
                        if alias.name != "*":
                            sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
                            for target in _resolve_import_to_relpath(root, rel, sub_mod, int(node.level or 0)):
                                _push(target)

        search_dirs: list[Path] = []
        for rel in anchor_files:
            try:
                fp = safe_repo_path(root, rel, must_exist=True)
                d0 = fp.parent
                if d0 not in search_dirs:
                    search_dirs.append(d0)
                if d0.parent != root and d0.parent.is_relative_to(root) and d0.parent not in search_dirs:
                    search_dirs.append(d0.parent)
            except RepoSearchError:
                continue

        if not search_dirs:
            search_dirs.append(root)

        for sdir in search_dirs:
            if len(selected) >= self.max_indexed_files:
                break
            for fp in sorted(p for p in sdir.rglob("*.py") if p.is_file()):
                if len(selected) >= self.max_indexed_files:
                    break
                _push(fp.relative_to(root).as_posix())

        return selected[: self.max_indexed_files]

    def _index_config_files(self, anchor_files: Sequence[str]) -> None:
        root = self.wt_dir
        cfg_candidates: list[Path] = []
        seen_cfg: set[Path] = set()
        search_roots: list[Path] = []
        for rel in [*anchor_files, *self.indexed_files]:
            try:
                p = safe_repo_path(root, rel, must_exist=True).parent
                while p.is_relative_to(root):
                    if p not in search_roots:
                        search_roots.append(p)
                    if p == root:
                        break
                    p = p.parent
            except RepoSearchError:
                continue
        if root not in search_roots:
            search_roots.append(root)

        def _register_cfg(fp: Path) -> None:
            if not fp.is_file() or fp in seen_cfg or len(cfg_candidates) >= 6:
                return
            rel = fp.relative_to(root).as_posix()
            if is_test_path(rel) or _is_skipped_rel(rel):
                return
            seen_cfg.add(fp)
            cfg_candidates.append(fp)

        for fp in sorted(root.rglob("default_config.cfg")):
            _register_cfg(fp)
        for sr in search_roots:
            if len(cfg_candidates) >= 6:
                break
            for pattern in ("default_config.cfg", "*.cfg", "*.ini"):
                for fp in sorted(sr.glob(pattern)):
                    _register_cfg(fp)

        for fp in cfg_candidates[:6]:
            rel = fp.relative_to(root).as_posix()
            try:
                raw = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            raw_lines = raw.splitlines()
            parser = configparser.ConfigParser(interpolation=None)
            try:
                parser.read_string(raw)
            except configparser.Error:
                continue
            for section in parser.sections():
                sec_low = section.strip().lower()
                sec_ln = 1
                for idx, ln in enumerate(raw_lines, start=1):
                    if ln.strip().lower() == f"[{sec_low}]":
                        sec_ln = idx
                        break
                self.config_producers[sec_low].append((rel, sec_ln, f"[{section}]", f"[{section}]"))
                for key, val in parser.items(section):
                    k_low = key.strip().lower()
                    k_ln = sec_ln
                    for idx in range(sec_ln, min(len(raw_lines), sec_ln + 160) + 1):
                        line_txt = raw_lines[idx - 1].strip()
                        if line_txt.lower().startswith(f"{k_low}") and ("=" in line_txt or ":" in line_txt):
                            k_ln = idx
                            break
                    snip = f"[{section}]\n{k_ln}: {key} = {val}"
                    self.config_producers[k_low].append((rel, k_ln, f"{section}.{key}", snip))
                    self.config_producers[f"{sec_low}.{k_low}"].append((rel, k_ln, f"{section}.{key}", snip))

    def _build(self, anchor_files: Sequence[str]) -> None:
        self.indexed_files = self._discover_scope_files(anchor_files)
        for rel in self.indexed_files:
            self._index_py_file(rel)
        self._index_config_files(anchor_files)

    def _index_py_file(self, rel: str) -> None:
        fp = self.wt_dir / rel
        try:
            src = fp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return
        lines = src.splitlines()
        self.file_lines[rel] = lines
        try:
            tree = ast.parse(src)
        except SyntaxError:
            self.parse_errors += 1
            return

        last_imp_ln = 0
        for node in tree.body:
            if isinstance(node, ast.Import):
                last_imp_ln = max(last_imp_ln, int(getattr(node, "end_lineno", node.lineno) or node.lineno))
                for al in node.names:
                    self.import_aliases[rel][al.asname or al.name.split(".")[0]] = al.name
            elif isinstance(node, ast.ImportFrom):
                last_imp_ln = max(last_imp_ln, int(getattr(node, "end_lineno", node.lineno) or node.lineno))
                mod = node.module or ""
                for al in node.names:
                    if al.name != "*":
                        self.import_aliases[rel][al.asname or al.name] = f"{mod}.{al.name}" if mod else al.name
        self.file_import_end_line[rel] = last_imp_ln

        def _extract_body_relations(body: Sequence[ast.AST], sym: SymbolDef, is_class: bool = False) -> None:
            all_nodes = list(ast.walk(ast.Module(body=list(body), type_ignores=[])))
            call_attr_ids = {
                id(n.func) for n in all_nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            }
            for sub in all_nodes:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and is_class:
                    continue
                if isinstance(sub, ast.Assign):
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Attribute):
                            an = _extract_attr_name(tgt)
                            if an and an not in _TRIVIAL_ATTRS:
                                sym.attrs_written.add(an)
                        elif is_class and isinstance(tgt, ast.Name):
                            if tgt.id == "__slots__":
                                for s_val in _extract_str_constants(sub.value):
                                    sym.attrs_written.add(s_val)
                            elif tgt.id == "type":
                                for s_val in _extract_str_constants(sub.value):
                                    sym.type_tags.add(s_val)
                            elif tgt.id == "config_keywords":
                                for s_val in _extract_str_constants(sub.value):
                                    sym.config_keys_read.add(s_val.lower())
                            elif not tgt.id.startswith("__"):
                                sym.attrs_written.add(tgt.id)
                elif isinstance(sub, ast.AnnAssign):
                    if isinstance(sub.target, ast.Attribute):
                        an = _extract_attr_name(sub.target)
                        if an and an not in _TRIVIAL_ATTRS:
                            sym.attrs_written.add(an)
                    elif is_class and isinstance(sub.target, ast.Name) and not sub.target.id.startswith("__"):
                        sym.attrs_written.add(sub.target.id)
                elif isinstance(sub, ast.AugAssign):
                    if isinstance(sub.target, ast.Attribute):
                        an = _extract_attr_name(sub.target)
                        if an and an not in _TRIVIAL_ATTRS:
                            sym.attrs_written.add(an)
                elif isinstance(sub, ast.Attribute) and isinstance(sub.ctx, ast.Load) and id(sub) not in call_attr_ids:
                    an = _extract_attr_name(sub)
                    if an and an not in _TRIVIAL_ATTRS:
                        sym.attrs_read.add(an)
                elif isinstance(sub, ast.Call):
                    cname = ""
                    if isinstance(sub.func, ast.Name):
                        cname = sub.func.id
                    elif isinstance(sub.func, ast.Attribute):
                        cname = sub.func.attr
                    if cname and cname not in _TRIVIAL_CALLS:
                        sym.calls.add(cname)
                    if cname in _CONFIG_CALL_NAMES and sub.args:
                        for key_s in _extract_str_constants(sub.args[0]):
                            if cname == "set_value":
                                sym.config_keys_written.add(key_s.lower())
                            else:
                                sym.config_keys_read.add(key_s.lower())
                    if cname in _TYPE_TAG_CALL_NAMES:
                        for arg in sub.args[:4]:
                            for tag_s in _extract_str_constants(arg):
                                sym.type_tags.add(tag_s)

        def _visit_block(
            stmts: Sequence[ast.AST],
            *,
            cls_prefix: str | None = None,
            parent_func: SymbolDef | None = None,
            depth: int = 0,
        ) -> None:
            for node in stmts:
                if isinstance(node, ast.ClassDef):
                    dec_starts = [getattr(d, "lineno", node.lineno) for d in (node.decorator_list or ())]
                    s_ln = min([node.lineno, *dec_starts])
                    e_ln = int(getattr(node, "end_lineno", node.lineno) or node.lineno)
                    qual = f"{cls_prefix}.{node.name}" if cls_prefix else node.name
                    bases = tuple(b for b in (_base_name(x) for x in node.bases) if b)
                    sig = lines[node.lineno - 1].strip() if 1 <= node.lineno <= len(lines) else f"class {node.name}:"
                    csym = SymbolDef(
                        relpath=rel,
                        name=node.name,
                        qualname=qual,
                        kind="class",
                        start_line=s_ln,
                        end_line=e_ln,
                        signature=sig,
                        class_name=cls_prefix,
                        bases=bases,
                    )
                    direct_stmts = [
                        st for st in node.body if not isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                    ]
                    _extract_body_relations(direct_stmts, csym, is_class=True)
                    self._register_symbol(csym)
                    _visit_block(node.body, cls_prefix=qual, parent_func=None, depth=depth + 1)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    dec_starts = [getattr(d, "lineno", node.lineno) for d in (node.decorator_list or ())]
                    s_ln = min([node.lineno, *dec_starts])
                    e_ln = int(getattr(node, "end_lineno", node.lineno) or node.lineno)
                    if parent_func is not None:
                        qual = f"{parent_func.qualname}.{node.name}"
                        kind = "nested_function"
                    elif cls_prefix:
                        qual = f"{cls_prefix}.{node.name}"
                        kind = "method"
                    else:
                        qual = node.name
                        kind = "function"
                    sig = lines[node.lineno - 1].strip() if 1 <= node.lineno <= len(lines) else f"def {node.name}(...):"
                    fsym = SymbolDef(
                        relpath=rel,
                        name=node.name,
                        qualname=qual,
                        kind=kind,
                        start_line=s_ln,
                        end_line=e_ln,
                        signature=sig,
                        class_name=cls_prefix,
                        parent_func_uid=parent_func.uid if parent_func is not None else None,
                    )
                    _extract_body_relations(node.body, fsym, is_class=False)
                    self._register_symbol(fsym)
                    # Recurse up to 2 levels into nested functions (captures Mod.eval->doit, tree_cse->_find_repeated, etc.)
                    if depth < 3:
                        _visit_block(node.body, cls_prefix=cls_prefix, parent_func=fsym, depth=depth + 1)

        _visit_block(tree.body)

    def _register_symbol(self, sym: SymbolDef) -> None:
        self.symbols[sym.uid] = sym
        self.symbols_by_file[sym.relpath].append(sym)
        self.symbols_by_name[sym.name].append(sym)
        if sym.kind == "class":
            self.classes_by_name[sym.name].append(sym)
            for base in sym.bases:
                self.subclasses_by_base[base].append(sym)
        for callee in sym.calls:
            self.callers_by_callee[callee].append(sym)
        for attr in sym.attrs_written:
            self.attr_producers[attr].append(sym)
        for attr in sym.attrs_read:
            self.attr_consumers[attr].append(sym)
        for ck in sym.config_keys_read:
            self.config_consumers[ck].append(sym)
        for ck in sym.config_keys_written:
            self.config_producers[ck].append((sym.relpath, sym.start_line, sym.qualname, self.format_symbol_snippet(sym, max_lines=16)))
        for tt in sym.type_tags:
            self.type_tag_users[tt].append(sym)

    def enclosing_symbol(self, relpath: str, lineno: int) -> SymbolDef | None:
        syms = self.symbols_by_file.get(relpath, [])
        funcs = [s for s in syms if s.kind != "class" and s.start_line <= lineno <= s.end_line]
        if funcs:
            return min(funcs, key=lambda s: (s.end_line - s.start_line, -s.start_line))
        classes = [s for s in syms if s.kind == "class" and s.start_line <= lineno <= s.end_line]
        if classes:
            return min(classes, key=lambda s: (s.end_line - s.start_line, -s.start_line))
        return None

    def format_symbol_snippet(
        self,
        sym: SymbolDef,
        *,
        focus_line: int | None = None,
        max_lines: int = 32,
        head_only: bool = False,
    ) -> str:
        lines = self.file_lines.get(sym.relpath, [])
        if not lines:
            return sym.signature
        s = max(1, sym.start_line)
        e = min(len(lines), sym.end_line)
        if head_only:
            cap_e = min(e, s + max_lines - 1)
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, cap_e + 1))
            return body + ("\n# ..." if cap_e < e else "")
        if e - s + 1 <= max_lines:
            return "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))
        if focus_line is not None and s <= focus_line <= e:
            head_e = min(e, s + 6)
            win_s = max(head_e + 1, focus_line - (max_lines - 10) // 2)
            win_e = min(e, win_s + (max_lines - 10))
            parts = [f"{i}: {lines[i - 1]}" for i in range(s, head_e + 1)]
            if win_s > head_e + 1:
                parts.append("# ...")
            parts.extend(f"{i}: {lines[i - 1]}" for i in range(win_s, win_e + 1))
            return "\n".join(parts)
        return "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, min(e, s + max_lines - 1) + 1)) + "\n# ..."

    def _rank_candidates(
        self,
        candidates: Sequence[SymbolDef],
        anchor_files: Sequence[str],
    ) -> list[SymbolDef]:
        anchor_dirs = {Path(f).parent.as_posix() for f in anchor_files}
        anchor_set = set(anchor_files)
        seen: set[str] = set()
        uniq: list[SymbolDef] = []
        for c in candidates:
            if c.uid not in seen:
                seen.add(c.uid)
                uniq.append(c)

        def _sort_key(c: SymbolDef) -> tuple[int, int, str, int]:
            same_file = 0 if c.relpath in anchor_set else 1
            same_dir = 0 if Path(c.relpath).parent.as_posix() in anchor_dirs else 1
            return (same_file, same_dir, c.relpath, c.start_line)

        return sorted(uniq, key=_sort_key)

    def build_slice(
        self,
        snap: Any,
        *,
        token_cap: int = 1200,
        blocked_terms: Sequence[str] = (),
        window_radius: int = 35,
    ) -> EvidencePack:
        blocked_low = [str(t).lower() for t in (blocked_terms or ()) if t]
        anchor_files = _extract_anchor_files(self.wt_dir, snap)
        fb_ctx = str(getattr(snap, "feedback_ctx", "") or "")
        loc_rep = str(getattr(snap, "loc_report", "") or "")
        tb_frames = _parse_traceback_frames(self.wt_dir, fb_ctx)
        patch_hunks, patch_attrs, patch_keys = _parse_patch_hunks_and_tokens(
            self.wt_dir, str(getattr(snap, "att0_patch", "") or "")
        )
        loc_syms = extract_symbol_hints_from_text(loc_rep, max_terms=10)

        visible_windows: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for rel, spans in patch_hunks.items():
            for s_ln, e_ln in spans:
                mid = (s_ln + e_ln) // 2
                visible_windows[rel].append((max(1, mid - window_radius), mid + window_radius))

        def _is_inside_visible(rel: str, lineno: int) -> bool:
            for ws, we in visible_windows.get(rel, ()):
                if ws <= lineno <= we:
                    return True
            return False

        # Collect anchor SymbolDefs: edited inner symbols + their outer parent functions + traceback + loc hints
        anchor_syms: list[SymbolDef] = []
        anchor_uids: set[str] = set()

        def _add_anchor(sym: SymbolDef | None) -> None:
            if sym is not None and sym.uid not in anchor_uids:
                anchor_uids.add(sym.uid)
                anchor_syms.append(sym)

        edited_files = set(patch_hunks.keys())
        primary_files = list(edited_files) if edited_files else list(anchor_files[:1])
        edited_func_uids: set[str] = set()
        outer_parent_syms: list[SymbolDef] = []

        for rel, spans in patch_hunks.items():
            for s_ln, e_ln in spans:
                enc = self.enclosing_symbol(rel, (s_ln + e_ln) // 2)
                if enc is not None:
                    edited_func_uids.add(enc.uid)
                    _add_anchor(enc)
                    # Walk up enclosing parent functions (e.g., doit -> Mod.eval, _find_repeated -> tree_cse)
                    p_uid = enc.parent_func_uid
                    while p_uid and p_uid in self.symbols:
                        psym = self.symbols[p_uid]
                        if psym not in outer_parent_syms:
                            outer_parent_syms.append(psym)
                        _add_anchor(psym)
                        p_uid = psym.parent_func_uid

        for rel, ln, _ in tb_frames:
            _add_anchor(self.enclosing_symbol(rel, ln))

        # Match loc_report hints: exact qualname first, then same-file symbols
        same_file_hint_syms: list[SymbolDef] = []
        for hint in loc_syms:
            exact_q = [s for s in self.symbols.values() if s.qualname == hint]
            if exact_q:
                for sym in self._rank_candidates(exact_q, anchor_files)[:1]:
                    _add_anchor(sym)
                    if sym.relpath in primary_files and sym.uid not in edited_func_uids:
                        same_file_hint_syms.append(sym)
                continue
            sf_cands = [s for s in self.symbols_by_name.get(hint, ()) if s.relpath in primary_files]
            if sf_cands:
                for sym in self._rank_candidates(sf_cands, anchor_files)[:2]:
                    if sym.uid not in edited_func_uids and sym not in same_file_hint_syms:
                        same_file_hint_syms.append(sym)
                    if not edited_func_uids:
                        _add_anchor(sym)

        exclude_uids = edited_func_uids or anchor_uids

        tb_in_edited_file = any(rel in edited_files for rel, _, _ in tb_frames)
        tb_in_edited_func = any(
            (enc := self.enclosing_symbol(rel, ln)) is not None and enc.uid in edited_func_uids
            for rel, ln, _ in tb_frames
        )
        tb_frames_outside = sum(1 for rel, ln, _ in tb_frames if not _is_inside_visible(rel, ln))

        callers_outside_uids: set[str] = set()
        callees_outside_uids: set[str] = set()
        overrides_outside_uids: set[str] = set()
        attr_consumers_outside_uids: set[str] = set()
        config_links_outside = 0

        items: list[EvidenceItem] = []
        item_tags: list[str] = []
        seen_item_keys: set[tuple[str, str, int]] = set()
        n_unknown = 0
        n_ambiguous = 0
        used_tokens = 0
        effective_cap = max(120, int(token_cap) - 40)
        item_tok_cap = min(DEFAULT_ITEM_TOKEN_CAP, max(100, effective_cap // 3))

        def _try_add_item(item: EvidenceItem, note_tag: str = "") -> bool:
            nonlocal used_tokens
            if is_test_path(item.file) or _is_skipped_rel(item.file):
                return False
            if (
                _contains_blocked(item.snippet, blocked_low)
                or _contains_blocked(item.file, blocked_low)
                or _contains_blocked(item.dst, blocked_low)
            ):
                return False
            dedup_k = (item.file, item.dst, item.line)
            if dedup_k in seen_item_keys:
                return False

            snip = item.snippet.strip()
            max_chars = item_tok_cap * 4
            if len(snip) > max_chars:
                snip = snip[:max_chars].rstrip() + "\n# ... [truncated]"
                item = EvidenceItem(
                    relation=item.relation,
                    src=item.src,
                    dst=item.dst,
                    file=item.file,
                    line=item.line,
                    snippet=snip,
                )
            tag_s = f" [{note_tag}]" if note_tag else ""
            block = f"### [{item.relation}]{tag_s} {item.src} -> {item.dst} ({item.file}:L{item.line})\n{item.snippet}"
            tok = estimate_tokens(block) + 4
            if used_tokens + tok > effective_cap:
                if not items and effective_cap >= 80:
                    allowed_chars = max(160, (effective_cap - 24) * 4)
                    clipped = item.snippet[:allowed_chars].rstrip() + "\n# ... [cap]"
                    item = EvidenceItem(
                        relation=item.relation,
                        src=item.src,
                        dst=item.dst,
                        file=item.file,
                        line=item.line,
                        snippet=clipped,
                    )
                    seen_item_keys.add(dedup_k)
                    items.append(item)
                    item_tags.append(tag_s)
                    used_tokens += estimate_tokens(clipped) + 20
                    return True
                return False
            seen_item_keys.add(dedup_k)
            items.append(item)
            item_tags.append(tag_s)
            used_tokens += tok
            return True

        def _cap_ambiguous(cands: Sequence[SymbolDef]) -> tuple[list[SymbolDef], str]:
            nonlocal n_ambiguous
            ranked = self._rank_candidates(cands, anchor_files)
            if len(ranked) > MAX_AMBIGUOUS_CANDIDATES:
                n_ambiguous += 1
                return ranked[:MAX_AMBIGUOUS_CANDIDATES], f"ambiguous(n={len(ranked)})"
            return ranked, ""

        # =====================================================================
        # PRIORITY 1: Enclosing outer function scope & missing-name module imports
        # (Closes Mod.eval->doit, tree_cse->_find_repeated, _scan_iterable_shape->f)
        # =====================================================================
        if any(err in fb_ctx for err in ("NameError", "ImportError", "UnboundLocalError")):
            for rel in primary_files[:1]:
                imp_end = self.file_import_end_line.get(rel, 0)
                flines = self.file_lines.get(rel, [])
                if imp_end >= 1 and flines and not _is_inside_visible(rel, 1):
                    end_l = min(imp_end, 30, len(flines))
                    snip = "\n".join(f"{i}: {flines[i - 1]}" for i in range(1, end_l + 1))
                    _try_add_item(
                        EvidenceItem(
                            relation="module_imports",
                            src=rel,
                            dst="top_level_imports",
                            file=rel,
                            line=1,
                            snippet=snip,
                        )
                    )

        for psym in outer_parent_syms:
            if not _is_inside_visible(psym.relpath, psym.start_line):
                _try_add_item(
                    EvidenceItem(
                        relation="enclosing_scope",
                        src="outer_function",
                        dst=psym.qualname,
                        file=psym.relpath,
                        line=psym.start_line,
                        snippet=self.format_symbol_snippet(psym, max_lines=30, head_only=True),
                    )
                )

        # Also recover truncated head of long edited functions (> 71 lines) whose def/imports scrolled out
        for uid in sorted(edited_func_uids):
            esym = self.symbols.get(uid)
            if esym is not None and (esym.end_line - esym.start_line + 1) > (window_radius * 2):
                if not _is_inside_visible(esym.relpath, esym.start_line):
                    _try_add_item(
                        EvidenceItem(
                            relation="enclosing_scope",
                            src=esym.qualname,
                            dst=f"{esym.qualname}:header",
                            file=esym.relpath,
                            line=esym.start_line,
                            snippet=self.format_symbol_snippet(esym, max_lines=22, head_only=True),
                        )
                    )

        # =====================================================================
        # PRIORITY 2: Out-of-window SAME-FILE symbols from loc_report + same-file call/class links
        # (Closes SymPyPrinter in pycode.py, NDimArray.__new__, disable_warnings_logging)
        # =====================================================================
        for ssym in same_file_hint_syms:
            if not _is_inside_visible(ssym.relpath, ssym.start_line):
                _try_add_item(
                    EvidenceItem(
                        relation="same_file_symbol",
                        src="localization_hint",
                        dst=ssym.qualname,
                        file=ssym.relpath,
                        line=ssym.start_line,
                        snippet=self.format_symbol_snippet(ssym, max_lines=26),
                    )
                )

        # =====================================================================
        # PRIORITY 3: Out-of-window Traceback Frames (repo code only)
        # =====================================================================
        if not tb_frames and getattr(snap, "att0_failed", True):
            n_unknown += 1
        for rel, ln, fn in tb_frames:
            enc = self.enclosing_symbol(rel, ln)
            if enc is not None:
                snip = self.format_symbol_snippet(enc, focus_line=ln, max_lines=26)
                dst_lbl = enc.qualname
                line_num = enc.start_line
            else:
                flines = self.file_lines.get(rel) or (self.wt_dir / rel).read_text(encoding="utf-8", errors="ignore").splitlines()
                s = max(1, ln - 10)
                e = min(len(flines), ln + 12)
                snip = "\n".join(f"{i}: {flines[i - 1]}" for i in range(s, e + 1))
                dst_lbl = fn
                line_num = ln
            if not _is_inside_visible(rel, ln) or not visible_windows:
                _try_add_item(
                    EvidenceItem(
                        relation="traceback_frame",
                        src="traceback",
                        dst=dst_lbl,
                        file=rel,
                        line=line_num,
                        snippet=snip,
                    )
                )

        # =====================================================================
        # PRIORITY 4: Structural Callers, Callees, Overrides, Base Classes (same-file ranked first!)
        # =====================================================================
        for asym in anchor_syms:
            if asym.kind == "class":
                continue
            callers = [
                c
                for c in self.callers_by_callee.get(asym.name, ())
                if c.uid not in exclude_uids and c.uid != asym.uid and not _is_inside_visible(c.relpath, c.start_line)
            ]
            for c in callers:
                callers_outside_uids.add(c.uid)
            if callers:
                picked, tag = _cap_ambiguous(callers)
                for c in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="caller",
                            src=asym.qualname,
                            dst=c.qualname,
                            file=c.relpath,
                            line=c.start_line,
                            snippet=self.format_symbol_snippet(c, max_lines=24),
                        ),
                        note_tag=tag,
                    )
            else:
                n_unknown += 1

        for asym in anchor_syms:
            cls_name = asym.name if asym.kind == "class" else asym.class_name
            if not cls_name:
                continue
            base_cls_objs = self.classes_by_name.get(cls_name.split(".")[-1], ())
            for cobj in base_cls_objs:
                aliases = self.import_aliases.get(cobj.relpath, {})
                for bname in cobj.bases:
                    canonical_bname = aliases.get(bname, bname).split(".")[-1]
                    bdefs = [b for b in self.classes_by_name.get(canonical_bname, ()) if b.uid not in exclude_uids]
                    if not bdefs and canonical_bname != bname:
                        bdefs = [b for b in self.classes_by_name.get(bname, ()) if b.uid not in exclude_uids]
                    if not bdefs:
                        n_unknown += 1
                        continue
                    picked, tag = _cap_ambiguous(bdefs)
                    for bdef in picked:
                        if asym.kind == "method":
                            meth = next(
                                (
                                    m
                                    for m in self.symbols_by_file.get(bdef.relpath, ())
                                    if m.kind == "method" and m.class_name == bdef.qualname and m.name == asym.name
                                ),
                                None,
                            )
                            target_sym = meth or bdef
                            rel_lbl = "override" if meth is not None else "base_class"
                        else:
                            target_sym = bdef
                            rel_lbl = "base_class"
                        if not _is_inside_visible(target_sym.relpath, target_sym.start_line):
                            overrides_outside_uids.add(target_sym.uid)
                            _try_add_item(
                                EvidenceItem(
                                    relation=rel_lbl,
                                    src=asym.qualname,
                                    dst=target_sym.qualname,
                                    file=target_sym.relpath,
                                    line=target_sym.start_line,
                                    snippet=self.format_symbol_snippet(target_sym, max_lines=22),
                                ),
                                note_tag=tag,
                            )
            if asym.kind == "method":
                sub_overrides: list[SymbolDef] = []
                for sub_cls in self.subclasses_by_base.get(cls_name.split(".")[-1], ()):
                    for m in self.symbols_by_file.get(sub_cls.relpath, ()):
                        if m.kind == "method" and m.class_name == sub_cls.qualname and m.name == asym.name and m.uid not in exclude_uids:
                            sub_overrides.append(m)
                for m in sub_overrides:
                    if not _is_inside_visible(m.relpath, m.start_line):
                        overrides_outside_uids.add(m.uid)
                if sub_overrides:
                    picked, tag = _cap_ambiguous(sub_overrides)
                    for m in picked:
                        if not _is_inside_visible(m.relpath, m.start_line):
                            _try_add_item(
                                EvidenceItem(
                                    relation="override",
                                    src=asym.qualname,
                                    dst=m.qualname,
                                    file=m.relpath,
                                    line=m.start_line,
                                    snippet=self.format_symbol_snippet(m, max_lines=22),
                                ),
                                note_tag=tag,
                            )

        for asym in anchor_syms:
            for callee_name in sorted(asym.calls):
                cdefs = [
                    d
                    for d in self.symbols_by_name.get(callee_name, ())
                    if d.uid not in exclude_uids and d.uid != asym.uid and not _is_inside_visible(d.relpath, d.start_line)
                ]
                if not cdefs:
                    if callee_name not in self.symbols_by_name:
                        n_unknown += 1
                    continue
                for d in cdefs:
                    callees_outside_uids.add(d.uid)
                picked, tag = _cap_ambiguous(cdefs)
                for d in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="callee",
                            src=asym.qualname,
                            dst=d.qualname,
                            file=d.relpath,
                            line=d.start_line,
                            snippet=self.format_symbol_snippet(d, max_lines=22),
                        ),
                        note_tag=tag,
                    )

        # =====================================================================
        # PRIORITY 5: Config keys & segment/type tags
        # =====================================================================
        target_attrs: set[str] = set(patch_attrs)
        target_cfg_keys: set[str] = {k.lower() for k in patch_keys}
        target_type_tags: set[str] = set()
        for sym in anchor_syms:
            target_attrs.update(sym.attrs_written)
            target_attrs.update(sym.attrs_read)
            target_cfg_keys.update(sym.config_keys_read)
            target_cfg_keys.update(sym.config_keys_written)
            target_type_tags.update(sym.type_tags)

        for ck in sorted(target_cfg_keys):
            cprods = self.config_producers.get(ck, ())
            ccons = [s for s in self.config_consumers.get(ck, ()) if s.uid not in exclude_uids and not _is_inside_visible(s.relpath, s.start_line)]
            if cprods:
                config_links_outside += len(cprods)
                tag = f"ambiguous(n={len(cprods)})" if len(cprods) > MAX_AMBIGUOUS_CANDIDATES else ""
                if tag:
                    n_ambiguous += 1
                for rel, ln, dst_lbl, snip in cprods[:MAX_AMBIGUOUS_CANDIDATES]:
                    _try_add_item(
                        EvidenceItem(
                            relation="config_producer",
                            src=f"config:{ck}",
                            dst=dst_lbl,
                            file=rel,
                            line=ln,
                            snippet=snip,
                        ),
                        note_tag=tag,
                    )
            if ccons:
                config_links_outside += len(ccons)
                picked, tag = _cap_ambiguous(ccons)
                for s in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="config_consumer",
                            src=f"config:{ck}",
                            dst=s.qualname,
                            file=s.relpath,
                            line=s.start_line,
                            snippet=self.format_symbol_snippet(s, max_lines=20),
                        ),
                        note_tag=tag,
                    )

        for tt in sorted(target_type_tags):
            users = [s for s in self.type_tag_users.get(tt, ()) if s.uid not in exclude_uids and not _is_inside_visible(s.relpath, s.start_line)]
            if users:
                config_links_outside += len(users)
                picked, tag = _cap_ambiguous(users)
                for s in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="config_consumer",
                            src=f"type_tag:{tt}",
                            dst=s.qualname,
                            file=s.relpath,
                            line=s.start_line,
                            snippet=self.format_symbol_snippet(s, max_lines=20),
                        ),
                        note_tag=tag,
                    )

        # =====================================================================
        # PRIORITY 6 (LAST + IDF-filtered): Low-DF Attribute Producers & Consumers
        # =====================================================================
        for attr in sorted(target_attrs):
            total_df = len(self.attr_producers.get(attr, ())) + len(self.attr_consumers.get(attr, ()))
            if total_df > MAX_ATTR_DF * 2:
                # Skip ubiquitous generic attributes (IDF filter)
                continue
            prods = [s for s in self.attr_producers.get(attr, ()) if s.uid not in exclude_uids and not _is_inside_visible(s.relpath, s.start_line)]
            cons = [s for s in self.attr_consumers.get(attr, ()) if s.uid not in exclude_uids and not _is_inside_visible(s.relpath, s.start_line)]
            for c in cons:
                attr_consumers_outside_uids.add(c.uid)
            if prods and len(prods) <= MAX_ATTR_DF:
                picked, tag = _cap_ambiguous(prods)
                for s in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="attr_producer",
                            src=f"attr:{attr}",
                            dst=s.qualname,
                            file=s.relpath,
                            line=s.start_line,
                            snippet=self.format_symbol_snippet(s, max_lines=20),
                        ),
                        note_tag=tag,
                    )
            if cons and len(cons) <= MAX_ATTR_DF:
                picked, tag = _cap_ambiguous(cons)
                for s in picked:
                    _try_add_item(
                        EvidenceItem(
                            relation="attr_consumer",
                            src=f"attr:{attr}",
                            dst=s.qualname,
                            file=s.relpath,
                            line=s.start_line,
                            snippet=self.format_symbol_snippet(s, max_lines=20),
                        ),
                        note_tag=tag,
                    )

        if not tb_frames:
            min_hops = -1
        elif tb_in_edited_func:
            min_hops = 0
        elif tb_in_edited_file:
            min_hops = 1
        else:
            tb_uids = {
                enc.uid
                for rel, ln, _ in tb_frames
                if (enc := self.enclosing_symbol(rel, ln)) is not None
            }
            one_hop_neighbors = (
                callers_outside_uids | callees_outside_uids | overrides_outside_uids | attr_consumers_outside_uids
            )
            min_hops = 1 if (tb_uids & one_hop_neighbors) else 2

        unresolved_counts = {
            "callers_outside": len(callers_outside_uids),
            "callees_outside": len(callees_outside_uids),
            "overrides_outside": len(overrides_outside_uids),
            "attr_consumers_outside": len(attr_consumers_outside_uids),
            "config_links_outside": int(config_links_outside),
            "traceback_frames_outside": int(tb_frames_outside),
            "traceback_in_edited_file": int(tb_in_edited_file),
            "traceback_in_edited_func": int(tb_in_edited_func),
            "min_ast_hops_tb_to_edit": int(min_hops),
            "indexed_files": len(self.indexed_files),
        }

        rendered_blocks = [
            f"### [{it.relation}]{tag} {it.src} -> {it.dst} ({it.file}:L{it.line})\n{it.snippet}"
            for it, tag in zip(items, item_tags)
        ]
        footer = (
            f"\n\n[index_meta: mode=structural_v2 items={len(items)} "
            f"unknown={n_unknown} ambiguous={n_ambiguous}]"
        )
        if rendered_blocks:
            body_text = "\n\n".join(rendered_blocks)
            max_chars_total = max(120, int(token_cap) * 4 - len(footer) - 20)
            if len(body_text) > max_chars_total:
                body_text = body_text[:max_chars_total].rstrip() + "\n# ... [cap]"
            full_text = body_text + footer
        else:
            full_text = (
                f"[index_meta: mode=structural_v2 items=0 unknown={n_unknown} ambiguous={n_ambiguous} "
                "(no additional out-of-window structural contract links resolved)]"
            )

        return EvidencePack(
            text=full_text,
            items=items,
            est_tokens=estimate_tokens(full_text),
            n_unknown=n_unknown,
            n_ambiguous=n_ambiguous,
            unresolved_counts=unresolved_counts,
        )


def build_structural_slice(
    wt_dir: Path | str,
    snap: Any,
    token_cap: int = 1200,
    blocked_terms: Sequence[str] = (),
) -> EvidencePack:
    """Primary Stage 3 structural EvidenceProvider (v2, per-task, zero-leakage, token-capped)."""
    root = Path(wt_dir).resolve()
    anchor_files = _extract_anchor_files(root, snap)
    idx = CurrentRepoIndex(root, anchor_files=anchor_files)
    return idx.build_slice(snap, token_cap=token_cap, blocked_terms=blocked_terms)


def _fallback_lexical_search(
    wt_dir: Path,
    pattern: str,
    *,
    max_hits: int = 25,
    blocked_low: Sequence[str] = (),
) -> list[str]:
    hits: list[str] = []
    pat = str(pattern or "").strip()
    if len(pat) < 2 or _contains_blocked(pat, blocked_low):
        return hits
    for fp in sorted(wt_dir.rglob("*.py")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(wt_dir).as_posix()
        if is_test_path(rel) or _is_skipped_rel(rel):
            continue
        try:
            lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for i, ln in enumerate(lines, start=1):
            if pat in ln and not _contains_blocked(ln, blocked_low):
                hits.append(f"{rel}:{i}: {ln.strip()[:160]}")
                if len(hits) >= max_hits:
                    return hits
    return hits


def build_lexical_slice(
    wt_dir: Path | str,
    snap: Any,
    token_cap: int = 1200,
    blocked_terms: Sequence[str] = (),
) -> EvidencePack:
    """Equal-budget lexical retrieval baseline (A2_cheap_lexical control vs A3_cheap_struct)."""
    root = Path(wt_dir).resolve()
    blocked_low = [str(t).lower() for t in (blocked_terms or ()) if t]
    patch_hunks, _, _ = _parse_patch_hunks_and_tokens(root, str(getattr(snap, "att0_patch", "") or ""))
    visible_windows: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for rel, spans in patch_hunks.items():
        for s_ln, e_ln in spans:
            mid = (s_ln + e_ln) // 2
            visible_windows[rel].append((max(1, mid - 35), mid + 35))

    def _is_inside_visible(rel: str, lineno: int) -> bool:
        return any(ws <= lineno <= we for ws, we in visible_windows.get(rel, ()))

    query_blob = "\n".join(
        [
            str(getattr(snap, "feedback_ctx", "") or ""),
            str(getattr(snap, "loc_report", "") or ""),
            str(getattr(snap, "att0_patch", "") or "")[:1200],
        ]
    )
    raw_terms = extract_symbol_hints_from_text(query_blob, max_terms=6) + extract_issue_keywords(query_blob, max_terms=6)
    terms: list[str] = []
    for t in raw_terms:
        if len(t) >= 3 and t not in terms and not _contains_blocked(t, blocked_low):
            terms.append(t)

    file_hits: dict[str, list[int]] = defaultdict(list)
    file_score: Counter[str] = Counter()
    n_unknown = 0
    for term in terms[:8]:
        hits: list[str] = []
        try:
            hits = search_code(root, term, max_hits=30, blocked_terms=blocked_terms)
        except RepoSearchError:
            hits = _fallback_lexical_search(root, term, max_hits=30, blocked_low=blocked_low)
        if not hits:
            n_unknown += 1
            continue
        for h in hits:
            parts = h.split(":", 2)
            if len(parts) < 3:
                continue
            rel, ln_s, txt = parts[0], parts[1], parts[2]
            if is_test_path(rel) or _is_skipped_rel(rel) or _contains_blocked(txt, blocked_low):
                continue
            try:
                ln_int = int(ln_s)
            except ValueError:
                continue
            if _is_inside_visible(rel, ln_int):
                continue
            weight = 4 if re.search(rf"\b(?:def|class)\s+{re.escape(term)}\b", txt) else 1
            file_score[rel] += weight
            if ln_int not in file_hits[rel]:
                file_hits[rel].append(ln_int)

    items: list[EvidenceItem] = []
    used_tokens = 0
    effective_cap = max(120, int(token_cap) - 40)
    item_tok_cap = min(DEFAULT_ITEM_TOKEN_CAP, max(100, effective_cap // 3))

    for rel, _ in file_score.most_common(8):
        if used_tokens >= effective_cap:
            break
        try:
            fp = safe_repo_path(root, rel, must_exist=True)
            lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
            spans = extract_ast_enclosing_spans(
                root,
                rel,
                target_lines=file_hits[rel][:3],
                symbol_hints=terms[:5],
                max_total_lines=45,
                max_func_lines=32,
                fallback_radius=15,
            )
        except (RepoSearchError, OSError):
            continue
        for s_ln, e_ln, lbl in spans:
            if _is_inside_visible(rel, (s_ln + e_ln) // 2):
                continue
            snip = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_ln, min(e_ln, len(lines)) + 1))
            if _contains_blocked(snip, blocked_low):
                continue
            if len(snip) > item_tok_cap * 4:
                snip = snip[: item_tok_cap * 4].rstrip() + "\n# ... [truncated]"
            block = f"### [lexical] query -> {lbl} ({rel}:L{s_ln})\n{snip}"
            tok = estimate_tokens(block) + 4
            if used_tokens + tok > effective_cap:
                if not items and effective_cap >= 80:
                    clipped = snip[: max(160, (effective_cap - 24) * 4)].rstrip() + "\n# ... [cap]"
                    items.append(
                        EvidenceItem(
                            relation="lexical",
                            src="query",
                            dst=lbl,
                            file=rel,
                            line=s_ln,
                            snippet=clipped,
                        )
                    )
                    used_tokens += estimate_tokens(clipped) + 20
                break
            items.append(
                EvidenceItem(
                    relation="lexical",
                    src="query",
                    dst=lbl,
                    file=rel,
                    line=s_ln,
                    snippet=snip,
                )
            )
            used_tokens += tok

    rendered = [f"### [{it.relation}] {it.src} -> {it.dst} ({it.file}:L{it.line})\n{it.snippet}" for it in items]
    footer = f"\n\n[index_meta: mode=lexical items={len(items)} unknown={n_unknown}]"
    if rendered:
        body_text = "\n\n".join(rendered)
        max_chars_total = max(120, int(token_cap) * 4 - len(footer) - 20)
        if len(body_text) > max_chars_total:
            body_text = body_text[:max_chars_total].rstrip() + "\n# ... [cap]"
        full_text = body_text + footer
    else:
        full_text = f"[index_meta: mode=lexical items=0 unknown={n_unknown}]"

    return EvidencePack(
        text=full_text,
        items=items,
        est_tokens=estimate_tokens(full_text),
        n_unknown=n_unknown,
        n_ambiguous=0,
        unresolved_counts={"lexical_matched_files": len(file_score)},
    )


def _extract_loc_line_anchors(loc_report: str) -> list[int]:
    lines_out: list[int] = []
    for m in re.finditer(r"(?:\bLINE\s*:\s*|\.py\s*:\s*)(\d+)", loc_report or "", flags=re.IGNORECASE):
        ln = int(m.group(1))
        if ln > 0 and ln not in lines_out:
            lines_out.append(ln)
    return lines_out[:6]


def build_scope_complete_slice(
    wt_dir: Path,
    snap: Any,
    token_cap: int = 1200,
    blocked_terms: Sequence[str] = (),
) -> EvidencePack:
    """v3 Zero-Filler AST Enclosing-Scope Completion slicer (strictly zero-leakage).

    Design principle (motivated by Step 2 forensic evidence that budget-saturating
    1-hop caller/callee/attribute expansion distracts small LLMs while leaving the
    active function truncated):
      1. Emit the COMPLETE, raw (unnumbered, copy-ready for <<<OLD) AST enclosing
         function body covering attempt-0 hunks and localization anchors, promoting
         nested helpers to their outer enclosing function (or outer header + inner
         body when the outer function exceeds token_cap).
      2. Conditionally emit top-level imports on NameError / ImportError / UnboundLocalError.
      3. Emit any non-test repository traceback frame enclosing function not yet included.
      4. STOP EARLY — never pad unused token budget with speculative callers/callees/attrs.
    """
    root = Path(wt_dir).resolve()
    blocked_low = [str(t).lower() for t in (blocked_terms or ()) if t]
    fb_ctx = str(getattr(snap, "feedback_ctx", "") or "")
    loc_rep = str(getattr(snap, "loc_report", "") or "")
    att0_patch = str(getattr(snap, "att0_patch", "") or "")

    anchor_files = _extract_anchor_files(root, snap)
    patch_hunks, _, _ = _parse_patch_hunks_and_tokens(root, att0_patch)
    tb_frames = _parse_traceback_frames(root, fb_ctx)
    loc_lines = _extract_loc_line_anchors(loc_rep)
    loc_syms = extract_symbol_hints_from_text(loc_rep, max_terms=6)

    # Index only the primary/traceback files (fast, zero cross-file filler)
    target_files: list[str] = []
    for rel in [*patch_hunks.keys(), *anchor_files, *(f for f, _, _ in tb_frames)]:
        if rel and rel not in target_files and not is_test_path(rel) and not _is_skipped_rel(rel):
            if (root / rel).is_file():
                target_files.append(rel)

    idx = CurrentRepoIndex(root, anchor_files=())
    for rel in target_files[:8]:
        idx._index_py_file(rel)

    char_cap = max(480, int(token_cap) * 4)
    items: list[EvidenceItem] = []
    seen_spans: set[tuple[str, int, int]] = set()
    used_chars = 0
    n_unknown = 0

    def _raw_lines(rel: str, s_ln: int, e_ln: int) -> str:
        flines = idx.file_lines.get(rel, [])
        if not flines:
            return ""
        s = max(1, s_ln)
        e = min(len(flines), e_ln)
        return "\n".join(flines[s - 1 : e])

    def _add_raw_block(relation: str, src_lbl: str, dst_lbl: str, rel: str, s_ln: int, e_ln: int) -> bool:
        nonlocal used_chars
        if is_test_path(rel) or _is_skipped_rel(rel):
            return False
        if (rel, s_ln, e_ln) in seen_spans:
            return False
        # Skip if strictly enclosed inside an already emitted span in the same file
        if any(f == rel and ps <= s_ln and e_ln <= pe for f, ps, pe in seen_spans):
            return False
        snippet = _raw_lines(rel, s_ln, e_ln)
        if not snippet.strip():
            return False
        if _contains_blocked(snippet, blocked_low) or _contains_blocked(rel, blocked_low):
            return False
        header = f"[{relation} {rel}:{s_ln}-{e_ln} ({dst_lbl})]\n"
        piece = header + snippet
        if used_chars + len(piece) > char_cap:
            rem = char_cap - used_chars
            if not items and rem > 200:
                clipped = snippet[: max(120, rem - len(header) - 24)].rstrip() + "\n# ... [truncated]"
                items.append(
                    EvidenceItem(
                        relation=relation,
                        src=src_lbl,
                        dst=dst_lbl,
                        file=rel,
                        line=s_ln,
                        snippet=clipped,
                    )
                )
                seen_spans.add((rel, s_ln, e_ln))
                used_chars += len(header) + len(clipped) + 2
                return True
            return False
        items.append(
            EvidenceItem(
                relation=relation,
                src=src_lbl,
                dst=dst_lbl,
                file=rel,
                line=s_ln,
                snippet=snippet,
            )
        )
        seen_spans.add((rel, s_ln, e_ln))
        used_chars += len(piece) + 2
        return True

    def _emit_promoted_symbol(sym: SymbolDef, src_lbl: str, focus_line: int | None = None) -> None:
        # Promote nested functions to their outermost enclosing function when feasible
        outer = sym
        while outer.parent_func_uid and outer.parent_func_uid in idx.symbols:
            outer = idx.symbols[outer.parent_func_uid]
        outer_text = _raw_lines(outer.relpath, outer.start_line, outer.end_line)
        # If the full outer function fits comfortably within remaining budget (or is the first item and <= cap), emit it whole!
        if outer_text and (used_chars + len(outer_text) + 80 <= char_cap or (not items and len(outer_text) + 80 <= char_cap)):
            _add_raw_block("enclosing_complete", src_lbl, outer.qualname, outer.relpath, outer.start_line, outer.end_line)
            return
        # Outer function is larger than token_cap: emit outer header (def + local imports) + full inner function
        if outer.uid != sym.uid:
            head_end = min(outer.end_line, outer.start_line + 28)
            _add_raw_block("enclosing_header", src_lbl, f"{outer.qualname}:header", outer.relpath, outer.start_line, head_end)
            _add_raw_block("enclosing_complete", src_lbl, sym.qualname, sym.relpath, sym.start_line, sym.end_line)
            return
        # Single very long function > token_cap: emit header + focused window around hunk/anchor (raw unnumbered)
        head_end = min(outer.end_line, outer.start_line + 24)
        _add_raw_block("enclosing_header", src_lbl, f"{outer.qualname}:header", outer.relpath, outer.start_line, head_end)
        if focus_line is not None and outer.start_line <= focus_line <= outer.end_line:
            w_s = max(head_end + 1, focus_line - 35)
            w_e = min(outer.end_line, focus_line + 45)
            if w_s <= w_e:
                _add_raw_block("enclosing_window", src_lbl, f"{outer.qualname}:focus", outer.relpath, w_s, w_e)

    # Tier 1a: Active enclosing function(s) of attempt-0 hunks
    primary_files = list(patch_hunks.keys()) if patch_hunks else list(anchor_files[:1])
    for rel, spans in patch_hunks.items():
        for s_ln, e_ln in spans:
            mid = (s_ln + e_ln) // 2
            enc = idx.enclosing_symbol(rel, mid)
            if enc is not None and enc.kind != "class":
                _emit_promoted_symbol(enc, "att0_hunk", focus_line=mid)
            elif enc is not None:
                # Class-level edit: include concise window around hunk
                _add_raw_block("enclosing_window", "att0_hunk", enc.qualname, rel, max(1, s_ln - 15), e_ln + 20)

    # Tier 1b: Explicit LINE anchors in loc_report on primary file(s)
    for rel in primary_files[:2]:
        for ln in loc_lines:
            enc = idx.enclosing_symbol(rel, ln)
            if enc is not None and enc.kind != "class":
                _emit_promoted_symbol(enc, "loc_line", focus_line=ln)

    # Tier 1c: If still empty (e.g. empty_delta/patch_apply without LINE:), match primary-file symbol from loc_report
    if not items:
        for hint in loc_syms:
            cands = [
                s
                for s in idx.symbols.values()
                if s.relpath in primary_files and s.kind != "class" and (s.qualname == hint or s.name == hint)
            ]
            for sym in sorted(cands, key=lambda x: (x.relpath, x.start_line))[:2]:
                _emit_promoted_symbol(sym, "loc_symbol")
            if items:
                break

    # Tier 2: Conditional top-level imports ONLY on NameError / ImportError / UnboundLocalError
    if any(err in fb_ctx for err in ("NameError", "ImportError", "UnboundLocalError")):
        for rel in primary_files[:1]:
            imp_end = idx.file_import_end_line.get(rel, 0)
            if imp_end >= 1:
                _add_raw_block("module_imports", rel, "top_level_imports", rel, 1, min(imp_end, 25))

    # Tier 3: Out-of-scope repo traceback frames (strictly non-test repo files only)
    for rel, ln, fn in tb_frames:
        enc = idx.enclosing_symbol(rel, ln)
        if enc is not None and enc.kind != "class":
            _emit_promoted_symbol(enc, "traceback", focus_line=ln)
        elif rel in idx.file_lines:
            _add_raw_block("traceback_window", "traceback", fn, rel, max(1, ln - 10), ln + 12)

    if not items:
        n_unknown += 1

    blocks = [
        f"[{it.relation} {it.file}:{it.line} ({it.dst})]\n{it.snippet}"
        for it in items
    ]
    full_text = "\n\n".join(blocks)
    return EvidencePack(
        text=full_text,
        items=items,
        est_tokens=estimate_tokens(full_text),
        n_unknown=n_unknown,
        n_ambiguous=0,
        unresolved_counts={
            "indexed_files": len(idx.file_lines),
            "scope_complete_items": len(items),
            "traceback_frames_in_repo": len(tb_frames),
        },
    )
