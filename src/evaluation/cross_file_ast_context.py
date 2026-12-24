"""跨函数/跨文件 AST 切片与符号调用链上下文构造器（大创核心主线 Pillar 2）。

设计原则（严格零泄漏，纯标准库实现，零改动 src/interfaces/schema.py）：
1. 仅读取公开 `issue_text` 与缺陷发生前的生产源码（支持实时 worktree 目录或 git base_commit 只读快照），
   严格排除全部 `tests/` / `*_test.py` 路径，绝不接触 `gold_patch` 或 `test_patch`；
2. 对种子定位文件执行 AST 解析，提取类/函数/方法定义区间、继承基类、体内调用符号与相对/绝对 import；
3. 沿两跳符号调用链自动发现跨文件强关联生产模块：
   - Hop 1（上游被调用定义与基类）：将 `from ... import ...` 与 `import ...` 精准解析至仓内生产 `.py` 文件，
     定位种子锚点函数直接调用的外部符号定义与父类定义；
   - Hop 2（下游调用方与同包耦合模块）：基于种子锚点符号与异常/接口线索在同包及仓内生产文件做有界只读反查，
     定位引用同一符号或共享数据结构/派发表的跨文件调用方；
4. 按调用链相关度与 Issue 符号重叠度排序，在给定字符/Token 预算内输出带显式调用链边表与行号标注的
   跨文件完整 AST 函数/类切片，直传多智能体 `repair` 节点攻克多文件补丁正确率瓶颈。
"""
from __future__ import annotations

import ast
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")
_FILE_REF_RE = re.compile(r"[\w./-]+\.py\b")
_TEST_PATH_RE = re.compile(r"(^|/)tests?(/|_)|_test\.py$|conftest\.py$", re.I)

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "when", "what", "which", "where", "how",
    "should", "would", "could", "does", "did", "can", "will", "into", "out",
    "use", "using", "used", "also", "only", "more", "than", "then", "return",
    "returns", "value", "values", "true", "false", "none", "self", "cls",
    "def", "class", "import", "line", "file", "code", "issue", "bug", "error",
    "test", "tests", "expected", "actual", "result", "args", "kwargs", "str",
    "int", "float", "list", "dict", "set", "tuple", "bool", "len", "type",
    "isinstance", "getattr", "setattr", "hasattr", "super", "print", "range",
    "enumerate", "zip", "map", "filter", "sorted", "any", "all", "min", "max",
})


@dataclass(frozen=True)
class ASTImportEdge:
    """单个文件内解析出的 Python import 语句。"""

    module: str           # 例如 "sympy.polys.polytools" 或 "utils"
    level: int            # 0=绝对导入, >=1=相对导入点数
    names: Tuple[str, ...]  # 导入的符号名（不含别名）
    aliases: Tuple[str, ...]  # 本地可见名（含 as 别名）
    lineno: int


@dataclass(frozen=True)
class ASTSymbolDef:
    """单个文件内的函数/方法/类 AST 定义及其调用特征。"""

    file_path: str
    qualname: str
    name: str
    kind: str  # "function" | "method" | "class"
    start_line: int
    end_line: int
    signature: str
    called_names: Tuple[str, ...]
    base_classes: Tuple[str, ...]


@dataclass
class ParsedFileAST:
    """单文件 AST 结构化索引。"""

    file_path: str
    source_lines: List[str]
    imports: List[ASTImportEdge] = field(default_factory=list)
    symbols: List[ASTSymbolDef] = field(default_factory=list)
    parse_ok: bool = True


@dataclass(frozen=True)
class CallChainEdge:
    """跨文件符号调用链边（用于可解释上下文头部展示）。"""

    src_file: str
    src_symbol: str
    relation: str  # "imports_callee" | "inherits_base" | "called_by" | "sibling_symbol"
    dst_file: str
    dst_symbol: str
    score: float


@dataclass
class CrossFileSliceResult:
    """跨文件 AST 切片与符号调用链构造结果。"""

    seed_files: List[str]
    selected_secondary_files: List[str]
    all_ranked_candidates: List[Tuple[str, float, str]]
    call_chain_edges: List[CallChainEdge]
    slices: List[Dict[str, Any]]
    rendered_context: str
    total_chars: int


def extract_issue_symbols(issue_text: str) -> List[str]:
    """从公开 Issue 描述中按优先级提取有辨识度的 Python 符号名（驼峰、下划线、方法调用、反引号标识符）。"""
    text = issue_text or ""
    priority: List[str] = []
    seen: Set[str] = set()

    def _add(tok: str) -> None:
        t = tok.strip()
        if len(t) >= 3 and t.lower() not in _STOPWORDS and t not in seen:
            seen.add(t)
            priority.append(t)

    # 1. 反引号中的符号或属性访问
    for m in re.findall(r"`([A-Za-z_][A-Za-z0-9_.]*)`", text):
        parts = m.split(".")
        for p in reversed(parts):
            _add(p)
    # 2. 函数调用形式 foo_bar(
    for m in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\s*\(", text):
        _add(m)
    # 3. 驼峰或带下划线标识符
    for m in re.findall(r"\b(?:[a-z]+_[a-z0-9_]+|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z0-9]{2,})\b", text):
        _add(m)
    # 4. 其余较长普通标识符
    for m in _IDENT_RE.findall(text):
        if len(m) >= 5:
            _add(m)
    return priority[:40]


def _extract_called_names(node: ast.AST) -> Tuple[str, ...]:
    names: List[str] = []
    seen: Set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            fn = sub.func
            cand = ""
            if isinstance(fn, ast.Name):
                cand = fn.id
            elif isinstance(fn, ast.Attribute):
                cand = fn.attr
            if cand and len(cand) >= 3 and cand.lower() not in _STOPWORDS and cand not in seen:
                seen.add(cand)
                names.append(cand)
        elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
            if len(sub.id) >= 3 and sub.id[0].isupper() and sub.id not in seen:
                seen.add(sub.id)
                names.append(sub.id)
    return tuple(names)


def _format_signature(node: ast.AST, lines: Sequence[str]) -> str:
    ln = getattr(node, "lineno", 1)
    if 1 <= ln <= len(lines):
        return lines[ln - 1].strip()
    return getattr(node, "name", "")


def parse_file_ast_index(relpath: str, source_text: str) -> ParsedFileAST:
    """解析单个 Python 生产文件的 import 与函数/类 AST 定义。"""
    lines = source_text.splitlines()
    parsed = ParsedFileAST(file_path=relpath, source_lines=lines)
    try:
        tree = ast.parse(source_text)
    except SyntaxError:
        parsed.parse_ok = False
        return parsed

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                parsed.imports.append(
                    ASTImportEdge(
                        module=alias.name,
                        level=0,
                        names=(),
                        aliases=(alias.asname or alias.name.split(".")[-1],),
                        lineno=int(getattr(node, "lineno", 1)),
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            names = tuple(a.name for a in node.names if a.name != "*")
            aliases = tuple((a.asname or a.name) for a in node.names if a.name != "*")
            parsed.imports.append(
                ASTImportEdge(
                    module=node.module or "",
                    level=int(node.level or 0),
                    names=names,
                    aliases=aliases,
                    lineno=int(getattr(node, "lineno", 1)),
                )
            )

    def _visit_body(body: Sequence[ast.stmt], prefix: str = "") -> None:
        for stmt in body:
            if isinstance(stmt, ast.ClassDef):
                qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                bases: List[str] = []
                for b in stmt.bases:
                    if isinstance(b, ast.Name):
                        bases.append(b.id)
                    elif isinstance(b, ast.Attribute):
                        bases.append(b.attr)
                parsed.symbols.append(
                    ASTSymbolDef(
                        file_path=relpath,
                        qualname=qname,
                        name=stmt.name,
                        kind="class",
                        start_line=int(stmt.lineno),
                        end_line=int(getattr(stmt, "end_lineno", stmt.lineno)),
                        signature=_format_signature(stmt, lines),
                        called_names=_extract_called_names(stmt),
                        base_classes=tuple(bases),
                    )
                )
                _visit_body(stmt.body, prefix=qname)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qname = f"{prefix}.{stmt.name}" if prefix else stmt.name
                parsed.symbols.append(
                    ASTSymbolDef(
                        file_path=relpath,
                        qualname=qname,
                        name=stmt.name,
                        kind="method" if prefix else "function",
                        start_line=int(stmt.lineno),
                        end_line=int(getattr(stmt, "end_lineno", stmt.lineno)),
                        signature=_format_signature(stmt, lines),
                        called_names=_extract_called_names(stmt),
                        base_classes=(),
                    )
                )
            elif not prefix and isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                # 捕获模块级常量、派发表与 __all__ 导出定义（攻克跨文件模块导出/注册表盲区）
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                for tgt in targets:
                    if isinstance(tgt, ast.Name) and (tgt.id == "__all__" or len(tgt.id) >= 4):
                        parsed.symbols.append(
                            ASTSymbolDef(
                                file_path=relpath,
                                qualname=tgt.id,
                                name=tgt.id,
                                kind="module_var",
                                start_line=int(stmt.lineno),
                                end_line=int(getattr(stmt, "end_lineno", stmt.lineno)),
                                signature=_format_signature(stmt, lines),
                                called_names=_extract_called_names(stmt),
                                base_classes=(),
                            )
                        )

    _visit_body(tree.body)
    return parsed


def resolve_import_to_repo_files(
    source_relpath: str,
    imp: ASTImportEdge,
    repo_py_set: Set[str],
    pkg_prefixes: Sequence[str] = ("", "src/"),
) -> List[Tuple[str, Tuple[str, ...]]]:
    """将 Python 绝对或相对 import 语句精准解析到仓内存在的生产 `.py` 文件路径。

    返回列表 `[(target_relpath, imported_symbol_names_in_that_file), ...]`。
    """
    candidates: List[Tuple[str, Tuple[str, ...]]] = []
    seen: Set[str] = set()

    def _try_add(base_mod_path: str, syms: Tuple[str, ...]) -> None:
        clean = base_mod_path.strip("/")
        if not clean:
            return
        for pref in pkg_prefixes:
            for cand in (f"{pref}{clean}.py", f"{pref}{clean}/__init__.py"):
                if cand in repo_py_set and cand != source_relpath and cand not in seen and not _TEST_PATH_RE.search(cand):
                    seen.add(cand)
                    candidates.append((cand, syms))
                    return

    if imp.level > 0:
        # 相对导入：level=1 表示当前目录，level=2 表示上一级目录
        parts = source_relpath.split("/")
        # 去掉文件名自身；若为 __init__.py 同样位于当前目录
        dir_parts = parts[:-1]
        up = imp.level - 1
        if up > len(dir_parts):
            return []
        base_parts = dir_parts[: len(dir_parts) - up] if up > 0 else dir_parts
        mod_parts = [p for p in imp.module.split(".") if p] if imp.module else []
        full_prefix = "/".join(base_parts + mod_parts)
        if full_prefix:
            _try_add(full_prefix, imp.names)
        # `from . import foo, bar` 可能直接导入同级模块 foo.py / bar.py
        for nm in imp.names:
            sub = f"{full_prefix}/{nm}" if full_prefix else nm
            _try_add(sub, (nm,))
    else:
        mod_path = imp.module.replace(".", "/")
        if mod_path:
            _try_add(mod_path, imp.names)
            for nm in imp.names:
                _try_add(f"{mod_path}/{nm}", (nm,))
    return candidates


class CrossFileASTContextBuilder:
    """跨函数/跨文件 AST 切片与符号调用链上下文构造器（支持工作区与 git 只读快照双后端）。"""

    def __init__(
        self,
        *,
        worktree_dir: Optional[Path] = None,
        git_repo_dir: Optional[Path] = None,
        git_commit: Optional[str] = None,
        prod_files: Optional[Sequence[str]] = None,
        file_reader: Optional[Callable[[str], Optional[str]]] = None,
    ) -> None:
        self.worktree_dir = Path(worktree_dir) if worktree_dir is not None else None
        self.git_repo_dir = Path(git_repo_dir) if git_repo_dir is not None else None
        self.git_commit = git_commit
        self._custom_reader = file_reader
        self._file_cache: Dict[str, Optional[str]] = {}
        self._ast_cache: Dict[str, ParsedFileAST] = {}

        if prod_files is not None:
            self.prod_files = sorted(p for p in prod_files if p.endswith(".py") and not _TEST_PATH_RE.search(p))
        else:
            self.prod_files = self._discover_prod_files()
        self.prod_file_set: Set[str] = set(self.prod_files)

    def _discover_prod_files(self) -> List[str]:
        if self.worktree_dir is not None and self.worktree_dir.exists():
            out: List[str] = []
            for p in self.worktree_dir.rglob("*.py"):
                rel = p.relative_to(self.worktree_dir).as_posix()
                if rel.startswith(".") or "/." in rel:
                    continue
                if not _TEST_PATH_RE.search(rel):
                    out.append(rel)
            return sorted(out)
        if self.git_repo_dir is not None and self.git_commit:
            try:
                proc = subprocess.run(
                    ["git", "ls-tree", "-r", "--name-only", self.git_commit],
                    cwd=str(self.git_repo_dir),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if proc.returncode == 0:
                    return sorted(
                        line.strip()
                        for line in proc.stdout.splitlines()
                        if line.strip().endswith(".py") and not _TEST_PATH_RE.search(line.strip())
                    )
            except Exception:
                return []
        return []

    def read_file(self, relpath: str) -> Optional[str]:
        if relpath in self._file_cache:
            return self._file_cache[relpath]
        txt: Optional[str] = None
        if self._custom_reader is not None:
            txt = self._custom_reader(relpath)
        elif self.worktree_dir is not None:
            fp = self.worktree_dir / relpath
            if fp.is_file():
                try:
                    txt = fp.read_text(encoding="utf-8", errors="replace")
                except Exception:
                    txt = None
        elif self.git_repo_dir is not None and self.git_commit:
            try:
                proc = subprocess.run(
                    ["git", "show", f"{self.git_commit}:{relpath}"],
                    cwd=str(self.git_repo_dir),
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                if proc.returncode == 0:
                    txt = proc.stdout
            except Exception:
                txt = None
        self._file_cache[relpath] = txt
        return txt

    def get_ast(self, relpath: str) -> Optional[ParsedFileAST]:
        if relpath in self._ast_cache:
            return self._ast_cache[relpath]
        txt = self.read_file(relpath)
        if txt is None:
            return None
        parsed = parse_file_ast_index(relpath, txt)
        self._ast_cache[relpath] = parsed
        return parsed

    def _git_grep_callers(self, symbols: Sequence[str], exclude_files: Set[str], max_hits: int = 12) -> Dict[str, List[str]]:
        """有界只读反查：寻找仓内生产文件中引用核心锚点符号的下游调用文件（严格排除 tests/）。"""
        hits: Dict[str, List[str]] = {}
        top_syms = [s for s in symbols if len(s) >= 4][:6]
        if not top_syms:
            return hits

        if self.git_repo_dir is not None and self.git_commit:
            for sym in top_syms:
                try:
                    proc = subprocess.run(
                        ["git", "grep", "-l", "-F", "-w", sym, self.git_commit, "--", "*.py"],
                        cwd=str(self.git_repo_dir),
                        capture_output=True,
                        text=True,
                        timeout=6,
                        check=False,
                    )
                    if proc.returncode != 0:
                        continue
                    for line in proc.stdout.splitlines():
                        # 格式 "<commit>:<relpath>"
                        rel = line.split(":", 1)[1].strip() if ":" in line else line.strip()
                        if rel in self.prod_file_set and rel not in exclude_files and not _TEST_PATH_RE.search(rel):
                            hits.setdefault(rel, []).append(sym)
                except Exception:
                    continue
        elif self.worktree_dir is not None:
            # 优先扫描同级/父级包目录下的生产 .py 文件以保证极速响应
            pkg_dirs = {str(Path(f).parent) for f in exclude_files}
            parent_dirs = {str(Path(d).parent) for d in pkg_dirs if d and d != "."}
            scoped = [
                p for p in self.prod_files
                if p not in exclude_files
                and (str(Path(p).parent) in pkg_dirs or str(Path(p).parent) in parent_dirs)
            ][:160]
            for rel in scoped:
                txt = self.read_file(rel)
                if not txt:
                    continue
                for sym in top_syms:
                    if re.search(rf"\b{re.escape(sym)}\b", txt):
                        hits.setdefault(rel, []).append(sym)
        # 裁剪最相关的前 max_hits 个调用方文件
        ranked = sorted(hits.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:max_hits]
        return dict(ranked)

    def _rank_symbols_in_file(
        self,
        parsed: ParsedFileAST,
        issue_syms_low: Set[str],
        extra_focus_syms: Set[str],
    ) -> List[Tuple[float, ASTSymbolDef]]:
        scored: List[Tuple[float, ASTSymbolDef]] = []
        for sym in parsed.symbols:
            s = 0.0
            n_low = sym.name.lower()
            if sym.name in extra_focus_syms or n_low in extra_focus_syms:
                s += 8.0
            if n_low in issue_syms_low:
                s += 6.0
            else:
                # 子串/下划线片段命中
                parts = {p for p in re.split(r"[_]", n_low) if len(p) >= 4}
                overlap = parts & issue_syms_low
                if overlap:
                    s += 2.5 * min(len(overlap), 3)
            called_overlap = {c.lower() for c in sym.called_names} & (issue_syms_low | extra_focus_syms)
            if called_overlap:
                s += 1.5 * min(len(called_overlap), 4)
            span_len = max(1, sym.end_line - sym.start_line + 1)
            # 温和偏好紧凑具体的函数/方法而非 1500 行整类
            if sym.kind in ("function", "method") and span_len <= 140:
                s += 1.0
            elif sym.kind == "class" and span_len > 250:
                s -= 1.5
            if s > 0.0:
                scored.append((s, sym))
        scored.sort(key=lambda x: (-x[0], x[1].end_line - x[1].start_line, x[1].start_line))
        return scored

    def build_context(
        self,
        *,
        seed_files: Sequence[str],
        issue_text: str,
        anchor_symbols: Sequence[str] = (),
        max_secondary_files: int = 3,
        max_slices_per_file: int = 3,
        max_lines_per_slice: int = 85,
        max_context_chars: int = 14000,
    ) -> CrossFileSliceResult:
        """从种子文件出发，沿 2 跳跨文件 AST 符号调用链构造多文件精准切片上下文。"""
        clean_seeds = [
            f for f in dict.fromkeys(seed_files)
            if f in self.prod_file_set and not _TEST_PATH_RE.search(f)
        ]
        issue_syms = extract_issue_symbols(issue_text)
        explicit_file_refs = set(_FILE_REF_RE.findall(issue_text or ""))
        issue_syms_low = {s.lower() for s in issue_syms} | {s.lower() for s in anchor_symbols if s}
        focus_syms_exact = set(anchor_symbols) | set(issue_syms[:12])

        seed_asts: Dict[str, ParsedFileAST] = {}
        seed_focus_symbols: List[ASTSymbolDef] = []
        seed_called_all: Set[str] = set()
        seed_bases_all: Set[str] = set()
        seed_exported_names: List[str] = []

        for sf in clean_seeds:
            pa = self.get_ast(sf)
            if pa is None:
                continue
            seed_asts[sf] = pa
            ranked_syms = self._rank_symbols_in_file(pa, issue_syms_low, focus_syms_exact)
            top_syms = [s for _, s in ranked_syms[:4]] or pa.symbols[:3]
            seed_focus_symbols.extend(top_syms)
            for sym in top_syms:
                seed_called_all.update(sym.called_names)
                seed_bases_all.update(sym.base_classes)
                if sym.name not in seed_exported_names and not sym.name.startswith("__"):
                    seed_exported_names.append(sym.name)

        cand_scores: Dict[str, float] = {}
        cand_reasons: Dict[str, List[str]] = {}
        cand_focus_syms: Dict[str, Set[str]] = {}
        edges: List[CallChainEdge] = []
        seed_set = set(clean_seeds)

        # ------------------------------------------------------------------
        # Hop 1: 种子文件 import 的上游定义与继承基类（callee / base class）
        # ------------------------------------------------------------------
        for sf, pa in seed_asts.items():
            for imp in pa.imports:
                resolved_targets = resolve_import_to_repo_files(sf, imp, self.prod_file_set)
                for target_path, imp_syms in resolved_targets:
                    if target_path in seed_set:
                        continue
                    score = 1.5  # 基础直接依赖边
                    reasons = ["direct_import"]
                    matched_syms: Set[str] = set()

                    for nm in imp_syms:
                        if nm in seed_called_all:
                            score += 5.0
                            matched_syms.add(nm)
                            reasons.append(f"callee:{nm}")
                            edges.append(CallChainEdge(sf, "seed_anchor", "imports_callee", target_path, nm, 5.0))
                        if nm in seed_bases_all:
                            score += 4.5
                            matched_syms.add(nm)
                            reasons.append(f"base:{nm}")
                            edges.append(CallChainEdge(sf, "seed_class", "inherits_base", target_path, nm, 4.5))
                        if nm.lower() in issue_syms_low:
                            score += 3.5
                            matched_syms.add(nm)
                            reasons.append(f"issue_sym:{nm}")

                    # 检查目标文件路径与 issue 文本及显式路径匹配
                    low_tp = target_path.lower()
                    for ef in explicit_file_refs:
                        if ef.lower() in low_tp or Path(ef).name.lower() == Path(low_tp).name:
                            score += 8.0
                            reasons.append(f"issue_file_ref:{ef}")
                    stem_toks = {t for t in re.split(r"[/._-]+", low_tp[:-3]) if len(t) >= 4}
                    path_overlap = stem_toks & issue_syms_low
                    if path_overlap:
                        score += 2.0 * min(len(path_overlap), 3)
                        reasons.append(f"path_overlap:{','.join(sorted(path_overlap)[:2])}")

                    cand_scores[target_path] = cand_scores.get(target_path, 0.0) + score
                    cand_reasons.setdefault(target_path, []).extend(reasons)
                    cand_focus_syms.setdefault(target_path, set()).update(matched_syms | set(imp_syms))

        # ------------------------------------------------------------------
        # Hop 2: 下游调用方与同包反向引用（git grep + 同包 AST 符号耦合）
        # ------------------------------------------------------------------
        query_syms_for_callers = list(dict.fromkeys(seed_exported_names + [s for s in anchor_symbols if s] + issue_syms[:4]))
        caller_hits = self._git_grep_callers(query_syms_for_callers, exclude_files=seed_set, max_hits=16)
        seed_dirs = {str(Path(sf).parent) for sf in clean_seeds}

        for caller_path, hit_syms in caller_hits.items():
            same_pkg = str(Path(caller_path).parent) in seed_dirs
            score = (3.5 if same_pkg else 2.0) * min(len(hit_syms), 3)
            # 若下游文件也直接 import 了种子文件，额外强加权
            caller_ast = self.get_ast(caller_path)
            imports_seed = False
            if caller_ast is not None:
                for imp in caller_ast.imports:
                    for tgt, _ in resolve_import_to_repo_files(caller_path, imp, self.prod_file_set):
                        if tgt in seed_set:
                            imports_seed = True
                            break
                    if imports_seed:
                        break
            if imports_seed:
                score += 4.5
            # 检查 caller 自身定义符号是否与 issue 重合
            if caller_ast is not None:
                def_names = {s.name.lower() for s in caller_ast.symbols}
                def_overlap = def_names & issue_syms_low
                if def_overlap:
                    score += 3.0 * min(len(def_overlap), 3)

            cand_scores[caller_path] = cand_scores.get(caller_path, 0.0) + score
            cand_reasons.setdefault(caller_path, []).append(
                f"{'direct_importer' if imports_seed else 'caller'}({','.join(hit_syms[:2])})"
            )
            cand_focus_syms.setdefault(caller_path, set()).update(hit_syms)
            edges.append(
                CallChainEdge(
                    caller_path,
                    hit_syms[0],
                    "called_by",
                    clean_seeds[0] if clean_seeds else "",
                    hit_syms[0],
                    score,
                )
            )

        # ------------------------------------------------------------------
        # 补充：Issue 显式提及但尚未被 import/caller 捕获的其他生产文件
        # ------------------------------------------------------------------
        for ef in explicit_file_refs:
            ef_low = ef.lower()
            ef_name = Path(ef_low).name
            for pf in self.prod_files:
                if pf in seed_set:
                    continue
                if pf.lower().endswith(ef_low) or Path(pf).name.lower() == ef_name:
                    cand_scores[pf] = cand_scores.get(pf, 0.0) + 7.5
                    cand_reasons.setdefault(pf, []).append(f"explicit_issue_ref:{ef}")

        # 对排名靠前的候选文件再做一次 AST 符号定义加权精排
        pre_ranked = sorted(cand_scores.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
        refined: List[Tuple[str, float, str]] = []
        for path, sc in pre_ranked:
            pa = self.get_ast(path)
            bonus = 0.0
            if pa is not None:
                top_s = self._rank_symbols_in_file(pa, issue_syms_low, cand_focus_syms.get(path, set()))
                if top_s:
                    bonus = min(6.0, top_s[0][0] * 0.45)
            total_sc = round(sc + bonus, 3)
            rsn = "; ".join(dict.fromkeys(cand_reasons.get(path, [])))[:120]
            refined.append((path, total_sc, rsn))
        refined.sort(key=lambda x: (-x[1], x[0]))

        selected_secondary = [p for p, _, _ in refined[:max_secondary_files]]

        # ------------------------------------------------------------------
        # 按预算渲染结构化跨文件 AST 切片上下文
        # ------------------------------------------------------------------
        slices_meta: List[Dict[str, Any]] = []
        blocks: List[str] = ["[CROSS-FILE AST CALL-CHAIN CONTEXT]"]

        # 1. 调用链摘要边表
        top_edges = sorted(
            [e for e in edges if e.src_file in set(clean_seeds + selected_secondary) and e.dst_file in set(clean_seeds + selected_secondary)],
            key=lambda e: -e.score,
        )[:10]
        if top_edges:
            blocks.append("Symbol Call-Chain Edges:")
            for e in top_edges:
                blocks.append(f"  - {e.src_file}::{e.src_symbol} --[{e.relation}]--> {e.dst_file}::{e.dst_symbol}")

        used_chars = sum(len(b) + 1 for b in blocks)
        ordered_files = [(sf, "seed") for sf in clean_seeds] + [(pf, "cross_file_dep") for pf in selected_secondary]

        for relpath, role_tag in ordered_files:
            pa = self.get_ast(relpath)
            if pa is None or not pa.source_lines:
                continue
            focus_for_file = focus_syms_exact | cand_focus_syms.get(relpath, set())
            ranked_syms = self._rank_symbols_in_file(pa, issue_syms_low, focus_for_file)
            chosen_syms = [s for _, s in ranked_syms[:max_slices_per_file]]
            if not chosen_syms and pa.symbols:
                chosen_syms = pa.symbols[:2]

            # 若文件无顶层函数/类，取头部窗口
            spans: List[Tuple[int, int, str]] = []
            if chosen_syms:
                for sym in chosen_syms:
                    st = max(1, sym.start_line)
                    en = min(len(pa.source_lines), min(sym.end_line, st + max_lines_per_slice - 1))
                    spans.append((st, en, sym.qualname))
            else:
                spans.append((1, min(len(pa.source_lines), max_lines_per_slice), "<module_head>"))

            # 合并重叠行区间
            spans.sort(key=lambda x: x[0])
            merged: List[Tuple[int, int, str]] = []
            for st, en, qn in spans:
                if merged and st <= merged[-1][1] + 2:
                    pst, pen, pqn = merged[-1]
                    merged[-1] = (pst, max(pen, en), f"{pqn}, {qn}")
                else:
                    merged.append((st, en, qn))

            for st, en, qn in merged:
                numbered = "\n".join(
                    f"{ln}: {pa.source_lines[ln - 1]}"
                    for ln in range(st, en + 1)
                )
                header = f"\n--- {role_tag.upper()} FILE: {relpath} | SYMBOL(S): {qn} (L{st}-L{en}) ---\n"
                chunk = header + numbered
                if used_chars + len(chunk) > max_context_chars:
                    avail = max_context_chars - used_chars - len(header) - 40
                    if avail < 200:
                        continue
                    chunk = header + numbered[:avail] + "\n... [truncated by cross-file AST budget]"
                blocks.append(chunk)
                used_chars += len(chunk) + 1
                slices_meta.append(
                    {
                        "file": relpath,
                        "role": role_tag,
                        "symbols": qn,
                        "start_line": st,
                        "end_line": en,
                        "chars": len(chunk),
                    }
                )

        rendered = "\n".join(blocks)
        return CrossFileSliceResult(
            seed_files=clean_seeds,
            selected_secondary_files=selected_secondary,
            all_ranked_candidates=refined,
            call_chain_edges=top_edges,
            slices=slices_meta,
            rendered_context=rendered,
            total_chars=len(rendered),
        )


class CrossFileASTBuild2Controller:
    """将 Pillar 2 跨文件 AST 符号调用链无缝接入 Stage 4 Build 2 (`RepairSession`) 的插件控制器。

    核心能力（严格零泄漏，仅从单种子文件与公开 Issue 出发）：
    1. Turn-0 注入结构化跨文件符号调用链边表 + Top-3 关联生产文件紧凑 AST 切片（含模块级 __all__/常量）；
    2. 注册只读按需工具 `cross_file_call_chain({"file": "...", "symbol": "..."})`，允许 Agent 在多步交互中
       随时沿 2 跳 import/继承/调用链展开任意新发现文件的跨文件依赖；
    3. 全程记录遥测：注入次要文件列表、调用链边数、工具调用次数与解析误差计数。
    """

    TOOL_NAME = "cross_file_call_chain"

    def __init__(
        self,
        *,
        max_secondary_files: int = 3,
        turn0_max_chars: int = 4800,
        tool_max_chars: int = 3600,
    ) -> None:
        self.max_secondary_files = int(max_secondary_files)
        self.turn0_max_chars = int(turn0_max_chars)
        self.tool_max_chars = int(tool_max_chars)
        self._builder: Optional[CrossFileASTContextBuilder] = None
        self._turn0_result: Optional[CrossFileSliceResult] = None
        self._issue_text: str = ""
        self.tool_calls: int = 0
        self.builtin_calls: int = 0
        self.parse_errors: int = 0
        self.mis_selections: int = 0

    def on_session_start(self, session: Any) -> None:
        wt_dir = getattr(session, "wt_dir", None)
        spec = getattr(session, "spec", None)
        if wt_dir is None or spec is None:
            return
        self._issue_text = str(getattr(spec, "problem_statement", "") or "")
        seed = str(getattr(spec, "target_relpath", "") or "").strip()
        anchor = str(getattr(spec, "anchor_hint", "") or "").strip()
        self._builder = CrossFileASTContextBuilder(worktree_dir=Path(wt_dir))
        if seed:
            self._turn0_result = self._builder.build_context(
                seed_files=[seed],
                issue_text=self._issue_text,
                anchor_symbols=[anchor] if anchor else (),
                max_secondary_files=self.max_secondary_files,
                max_slices_per_file=2,
                max_lines_per_slice=55,
                max_context_chars=self.turn0_max_chars,
            )

    def system_prompt_addendum(self) -> str:
        return (
            f"Additional read-only cross-file AST tool:\n"
            f"- {self.TOOL_NAME}({{\"file\": \"relative/path.py\", \"symbol\": \"optional_symbol_name\"}}): "
            "Expand 2-hop cross-file AST imports, base classes, callees, and downstream callers for a production file. "
            "Use this whenever a fix may span multiple coupled modules (e.g., subclass/base, re-export/__all__, helper/caller)."
        )

    def user_prompt_prefix(self) -> str:
        if self._turn0_result is None or not self._turn0_result.selected_secondary_files:
            return ""
        # 仅保留简明调用链导航 + 次要文件切片（主种子文件已由 Build 2 自身 preload 注入，避免重复）
        res = self._turn0_result
        lines = ["=== CROSS-FILE AST CALL-CHAIN BRIEFING (ZERO-LEAKAGE 2-HOP ANALYSIS) ==="]
        lines.append("Top coupled production files from seed module:")
        for path, sc, reason in res.all_ranked_candidates[: self.max_secondary_files]:
            lines.append(f"  - {path} (score={sc:.1f}; {reason})")
        if res.call_chain_edges:
            lines.append("Key symbol call-chain edges:")
            for e in res.call_chain_edges[:6]:
                lines.append(f"  - {e.src_file}::{e.src_symbol} --[{e.relation}]--> {e.dst_file}::{e.dst_symbol}")
        # 附加次要文件的精准 AST 片段（跳过 seed 文件自身的冗余片段）
        sec_blocks: List[str] = []
        used = sum(len(x) + 1 for x in lines)
        if self._builder is not None:
            for sl in res.slices:
                if sl.get("role") != "cross_file_dep":
                    continue
                pa = self._builder.get_ast(sl["file"])
                if pa is None:
                    continue
                st, en = int(sl["start_line"]), int(sl["end_line"])
                snippet = "\n".join(f"{ln}: {pa.source_lines[ln - 1]}" for ln in range(st, min(en, len(pa.source_lines)) + 1))
                hdr = f"\n--- COUPLED FILE: {sl['file']} | {sl['symbols']} (L{st}-L{en}) ---\n"
                chunk = hdr + snippet
                if used + len(chunk) > self.turn0_max_chars:
                    avail = self.turn0_max_chars - used - len(hdr) - 32
                    if avail < 160:
                        continue
                    chunk = hdr + snippet[:avail] + "\n... [use read_file for more]"
                sec_blocks.append(chunk)
                used += len(chunk) + 1
        return "\n".join(lines + sec_blocks) + "\n=== END CROSS-FILE BRIEFING ===\n\n"

    def handle_tool_call(self, tname: str, targs: Mapping[str, Any], *, wt_dir: Path) -> Tuple[bool, str]:
        if tname != self.TOOL_NAME:
            return False, ""
        self.tool_calls += 1
        rel = str(targs.get("file", "") or targs.get("path", "")).strip()
        sym = str(targs.get("symbol", "") or "").strip()
        if not rel:
            return True, f"ERROR: {self.TOOL_NAME} requires non-empty 'file' argument."
        builder = self._builder or CrossFileASTContextBuilder(worktree_dir=wt_dir)
        if rel not in builder.prod_file_set:
            return True, f"ERROR: production file {rel!r} not found in repository."
        res = builder.build_context(
            seed_files=[rel],
            issue_text=self._issue_text,
            anchor_symbols=[sym] if sym else (),
            max_secondary_files=self.max_secondary_files,
            max_slices_per_file=2,
            max_lines_per_slice=45,
            max_context_chars=self.tool_max_chars,
        )
        return True, res.rendered_context[: self.tool_max_chars]

    def record_builtin_call(self, tname: str) -> None:
        self.builtin_calls += 1

    def record_parse_error(self) -> None:
        self.parse_errors += 1

    def record_mis_selection(self, tname: str, reason: str = "") -> None:
        self.mis_selections += 1

    def on_session_close(self) -> None:
        pass

    def telemetry_dict(self) -> Dict[str, Any]:
        return {
            "turn0_secondary_files": list(self._turn0_result.selected_secondary_files) if self._turn0_result else [],
            "turn0_edges": len(self._turn0_result.call_chain_edges) if self._turn0_result else 0,
            "turn0_chars": len(self.user_prompt_prefix()),
            "on_demand_tool_calls": self.tool_calls,
            "builtin_calls": self.builtin_calls,
            "parse_errors": self.parse_errors,
            "mis_selections": self.mis_selections,
        }
