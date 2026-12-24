"""Cross-File AST v2 Dependency Resolver & Dynamic Multi-File Edit Contract (Phase 2).

Four principled, domain-agnostic, strictly zero-leakage upgrades over AST v1:
1. __init__.py Re-Export Penetration (Hop 1.5): resolves `from .submod import X` inside facade
   `__init__.py` files (both when seed is an `__init__.py` and when Hop-1 imports hit an `__init__.py`),
   transferring coupling weight to the actual implementation module while dampening bare facade hubs.
2. Issue-Guided Production Symbol & Module Definition Lookup: extracts high-specificity identifiers,
   dotted module paths, and backtick/call symbols from `problem_statement`, locating production `.py`
   files that define `class <sym>` / `def <sym>` (strictly excluding tests/).
3. Same-Package Sibling AST & Shared-Base Coupling: inspects bounded same-directory sibling modules
   for direct seed coupling, shared base classes / subclass overrides, and issue-aligned definitions.
4. Generic Hub Dampening & Bare Git Mirror Support: supports worktree, regular git checkout, and
   bare `.git` mirrors seamlessly; gently dampens ultra-generic high-fanin facade files unless
   directly implicated by issue symbol definitions.

Zero changes to src/interfaces/schema.py. Zero access to test_patch, gold_patch, or hints_text.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from src.evaluation.cross_file_ast_context import (
    ASTSymbolDef,
    CallChainEdge,
    CrossFileASTContextBuilder,
    CrossFileSliceResult,
    ParsedFileAST,
    _FILE_REF_RE,
    _STOPWORDS,
    _TEST_PATH_RE,
    extract_issue_symbols,
    parse_file_ast_index,
    resolve_import_to_repo_files,
)

_DOTTED_MOD_RE = re.compile(r"\b([a-z][a-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*){1,5})\b")
_DEF_LINE_RE = re.compile(r"^(?:class|def|async\s+def)\s+([A-Za-z_][A-Za-z0-9_]*)\b")
_GENERIC_HUB_NAMES = frozenset({
    "__init__.py",
    "basic.py",
    "expr.py",
    "sympify.py",
    "numbers.py",
    "errors.py",
    "exceptions.py",
    "compat.py",
    "utils.py",
    "common.py",
})


def _is_bare_git_dir(p: Path) -> bool:
    return p.suffix == ".git" or ((p / "HEAD").is_file() and (p / "objects").is_dir() and not (p / ".git").exists())


class CrossFileASTv2Builder(CrossFileASTContextBuilder):
    """Upgraded Zero-Leakage Cross-File AST v2 Builder (backwards-compatible with v1)."""

    def __init__(
        self,
        *,
        worktree_dir: Optional[Path] = None,
        git_repo_dir: Optional[Path] = None,
        git_commit: Optional[str] = None,
        prod_files: Optional[Sequence[str]] = None,
        file_reader: Optional[Callable[[str], Optional[str]]] = None,
    ) -> None:
        self._is_bare = bool(git_repo_dir is not None and _is_bare_git_dir(Path(git_repo_dir)))
        super().__init__(
            worktree_dir=worktree_dir,
            git_repo_dir=git_repo_dir,
            git_commit=git_commit,
            prod_files=prod_files,
            file_reader=file_reader,
        )

    def _git_cmd(self, args: Sequence[str], *, timeout: int = 8) -> Optional[str]:
        if self.git_repo_dir is None:
            return None
        cmd = ["git", "--git-dir", str(self.git_repo_dir), *args] if self._is_bare else ["git", *args]
        cwd = None if self._is_bare else str(self.git_repo_dir)
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, check=False)
            if proc.returncode == 0:
                return proc.stdout
        except Exception:
            return None
        return None

    def _discover_prod_files(self) -> List[str]:
        if self.worktree_dir is not None and self.worktree_dir.exists():
            return super()._discover_prod_files()
        if self.git_repo_dir is not None and self.git_commit:
            out = self._git_cmd(["ls-tree", "-r", "--name-only", self.git_commit], timeout=12)
            if out:
                return sorted(
                    line.strip()
                    for line in out.splitlines()
                    if line.strip().endswith(".py") and not _TEST_PATH_RE.search(line.strip())
                )
        return []

    def read_file(self, relpath: str) -> Optional[str]:
        if relpath in self._file_cache:
            return self._file_cache[relpath]
        if self._custom_reader is not None or self.worktree_dir is not None:
            return super().read_file(relpath)
        txt = None
        if self.git_repo_dir is not None and self.git_commit:
            txt = self._git_cmd(["show", f"{self.git_commit}:{relpath}"], timeout=8)
        self._file_cache[relpath] = txt
        return txt

    def _git_grep_callers(self, symbols: Sequence[str], exclude_files: Set[str], max_hits: int = 16) -> Dict[str, List[str]]:
        if self.worktree_dir is not None or self.git_repo_dir is None or not self.git_commit:
            return super()._git_grep_callers(symbols, exclude_files, max_hits=max_hits)
        hits: Dict[str, List[str]] = {}
        top_syms = [s for s in symbols if len(s) >= 4][:6]
        for sym in top_syms:
            out = self._git_cmd(["grep", "-l", "-F", "-w", sym, self.git_commit, "--", "*.py"], timeout=8)
            if not out:
                continue
            for line in out.splitlines():
                rel = line.split(":", 1)[1].strip() if ":" in line else line.strip()
                if rel in self.prod_file_set and rel not in exclude_files and not _TEST_PATH_RE.search(rel):
                    hits.setdefault(rel, []).append(sym)
        ranked = sorted(hits.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:max_hits]
        return dict(ranked)

    def _mine_prebug_cochange(
        self,
        seed_files: Sequence[str],
        exclude_files: Set[str],
        *,
        max_commits: int = 80,
        max_files_per_commit: int = 15,
    ) -> Dict[str, Tuple[float, int]]:
        """Mine strictly pre-bug (<= base_commit) evolutionary co-change coupling.

        Zero-leakage invariant: uses `git log <base_commit> -- <seed>`, which ONLY traverses
        ancestors strictly at or before base_commit (never future commits or gold_patch).
        Returns {relpath: (weighted_cochange_score, n_shared_commits)}.
        """
        if self.git_repo_dir is None and self.worktree_dir is None:
            return {}
        commit_ref = self.git_commit or "HEAD"
        co_score: Dict[str, float] = {}
        co_count: Dict[str, int] = {}

        def _run_git(args: Sequence[str], timeout: int = 10) -> Optional[str]:
            if self.git_repo_dir is not None:
                return self._git_cmd(args, timeout=timeout)
            assert self.worktree_dir is not None
            try:
                proc = subprocess.run(
                    ["git", *args],
                    cwd=str(self.worktree_dir),
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
                return proc.stdout if proc.returncode == 0 else None
            except Exception:
                return None

        for sf in seed_files:
            out_h = _run_git(["log", "-n", str(max_commits), "--pretty=format:%H", commit_ref, "--", sf], timeout=10)
            if not out_h:
                continue
            hashes = [h.strip() for h in out_h.splitlines() if h.strip()]
            if not hashes:
                continue
            out_f = _run_git(
                ["log", "--no-walk=unsorted", "--name-only", "--pretty=format:===C===", *hashes],
                timeout=15,
            )
            if not out_f:
                continue
            for rank, block in enumerate(out_f.split("===C===")):
                fs = [
                    l.strip()
                    for l in block.splitlines()
                    if l.strip().endswith(".py")
                    and not _TEST_PATH_RE.search(l.strip())
                    and l.strip() != sf
                    and l.strip() in self.prod_file_set
                    and l.strip() not in exclude_files
                ]
                if 1 <= len(fs) <= max_files_per_commit:
                    w = (0.97 ** rank) / (len(fs) ** 0.5)
                    for f in fs:
                        co_score[f] = co_score.get(f, 0.0) + w
                        co_count[f] = co_count.get(f, 0) + 1

        if not co_score:
            return {}
        max_val = max(co_score.values())
        return {
            f: (round(10.0 * (sc / max(max_val, 1e-6)), 3), co_count[f])
            for f, sc in sorted(co_score.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        }

    def _find_issue_symbol_definitions(
        self,
        issue_syms: Sequence[str],
        exclude_files: Set[str],
        max_syms: int = 12,
    ) -> Dict[str, List[str]]:
        """Locate production .py files defining `class <sym>` or `def <sym>` for specific issue symbols."""
        hits: Dict[str, List[str]] = {}
        # Prioritize distinctive symbols (CamelCase, snake_case, len>=4)
        filtered = [
            s for s in issue_syms
            if len(s) >= 4 and s.lower() not in _STOPWORDS and not s.isdigit()
        ][:max_syms]
        if not filtered:
            return hits

        if self.git_repo_dir is not None and self.git_commit:
            # Combined ERE regex for fast single-pass git grep on definitions
            escaped = "|".join(re.escape(s) for s in filtered)
            pattern = rf"^[[:space:]]*(def|class)[[:space:]]+({escaped})\b"
            out = self._git_cmd(["grep", "-E", pattern, self.git_commit, "--", "*.py"], timeout=10)
            if out:
                for line in out.splitlines():
                    # Format: <commit>:<relpath>:<matched line>
                    parts = line.split(":", 2)
                    if len(parts) < 3:
                        continue
                    rel, code = parts[1].strip(), parts[2].strip()
                    if rel not in self.prod_file_set or rel in exclude_files or _TEST_PATH_RE.search(rel):
                        continue
                    m = _DEF_LINE_RE.match(code)
                    if m:
                        hits.setdefault(rel, []).append(m.group(1))
        elif self.worktree_dir is not None:
            pat = re.compile(r"^\s*(?:def|class)\s+(" + "|".join(re.escape(s) for s in filtered) + r")\b", re.M)
            # Scan repo prod files (fast text scan)
            for rel in self.prod_files:
                if rel in exclude_files:
                    continue
                txt = self.read_file(rel)
                if not txt:
                    continue
                for m in pat.finditer(txt):
                    hits.setdefault(rel, []).append(m.group(1))

        # Deduplicate matched symbol lists per file
        return {k: list(dict.fromkeys(v)) for k, v in hits.items()}

    def _penetrate_init_reexports(
        self,
        init_path: str,
        requested_syms: Set[str],
        issue_syms_low: Set[str],
        seed_set: Set[str],
    ) -> List[Tuple[str, float, str, Set[str]]]:
        """Hop 1.5: Follow imports inside an `__init__.py` facade to real implementation modules."""
        pa = self.get_ast(init_path)
        if pa is None:
            return []
        req_low = {s.lower() for s in requested_syms}
        out: List[Tuple[str, float, str, Set[str]]] = []
        for imp in pa.imports:
            targets = resolve_import_to_repo_files(init_path, imp, self.prod_file_set)
            for tgt, imp_syms in targets:
                if tgt in seed_set or tgt == init_path:
                    continue
                matched_req = [nm for nm in imp_syms if nm in requested_syms or nm.lower() in req_low]
                matched_issue = [nm for nm in imp_syms if nm.lower() in issue_syms_low]
                stem_low = Path(tgt).stem.lower()
                stem_hit = stem_low in issue_syms_low or stem_low in req_low
                if matched_req or matched_issue or stem_hit or init_path in seed_set:
                    sc = 2.0
                    rsns = [f"reexport_via:{Path(init_path).parent.name}/__init__.py"]
                    if matched_req:
                        sc += 5.5 * min(len(matched_req), 2)
                        rsns.append(f"reexport_sym:{','.join(matched_req[:2])}")
                    if matched_issue:
                        sc += 4.0 * min(len(matched_issue), 2)
                        rsns.append(f"reexport_issue:{','.join(matched_issue[:2])}")
                    if stem_hit:
                        sc += 3.5
                        rsns.append(f"reexport_mod:{stem_low}")
                    out.append((tgt, sc, ";".join(rsns), set(matched_req) | set(matched_issue)))
        return out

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
        """Build Cross-File AST v2 ranked secondary files, call-chain edges, and bounded slices."""
        clean_seeds = [
            f for f in dict.fromkeys(seed_files)
            if f in self.prod_file_set and not _TEST_PATH_RE.search(f)
        ]
        seed_set = set(clean_seeds)
        issue_syms = extract_issue_symbols(issue_text)
        explicit_file_refs = set(_FILE_REF_RE.findall(issue_text or ""))
        dotted_refs = _DOTTED_MOD_RE.findall(issue_text or "")
        issue_syms_low = {s.lower() for s in issue_syms} | {s.lower() for s in anchor_symbols if s}
        # Include snake_case sub-tokens of issue symbols for path matching
        issue_subtokens = set(issue_syms_low)
        for s in list(issue_syms_low):
            for p in re.split(r"[_]", s):
                if len(p) >= 4 and p not in _STOPWORDS:
                    issue_subtokens.add(p)
        focus_syms_exact = set(anchor_symbols) | set(issue_syms[:15])

        seed_asts: Dict[str, ParsedFileAST] = {}
        seed_called_all: Set[str] = set()
        seed_bases_all: Set[str] = set()
        seed_exported_names: List[str] = []
        seed_imported_modules: Set[str] = set()

        for sf in clean_seeds:
            pa = self.get_ast(sf)
            if pa is None:
                continue
            seed_asts[sf] = pa
            ranked_syms = self._rank_symbols_in_file(pa, issue_syms_low, focus_syms_exact)
            top_syms = [s for _, s in ranked_syms[:5]] or pa.symbols[:4]
            for sym in top_syms:
                seed_called_all.update(sym.called_names)
                seed_bases_all.update(sym.base_classes)
                if sym.name not in seed_exported_names and not sym.name.startswith("__"):
                    seed_exported_names.append(sym.name)
            for imp in pa.imports:
                for tgt, _ in resolve_import_to_repo_files(sf, imp, self.prod_file_set):
                    seed_imported_modules.add(tgt)

        cand_scores: Dict[str, float] = {}
        cand_reasons: Dict[str, List[str]] = {}
        cand_focus_syms: Dict[str, Set[str]] = {}
        edges: List[CallChainEdge] = []

        def _add_score(path: str, sc: float, reason: str, syms: Iterable[str] = ()) -> None:
            if path in seed_set or path not in self.prod_file_set or _TEST_PATH_RE.search(path):
                return
            cand_scores[path] = cand_scores.get(path, 0.0) + sc
            cand_reasons.setdefault(path, []).append(reason)
            if syms:
                cand_focus_syms.setdefault(path, set()).update(syms)

        # ------------------------------------------------------------------
        # 1. Hop 1 + Hop 1.5: Direct imports & __init__.py re-export penetration
        # ------------------------------------------------------------------
        for sf, pa in seed_asts.items():
            # If seed itself is __init__.py, penetrate all its re-exports directly!
            if sf.endswith("/__init__.py") or sf == "__init__.py":
                for tgt, sc, rsn, msyms in self._penetrate_init_reexports(sf, focus_syms_exact, issue_syms_low, seed_set):
                    _add_score(tgt, sc + 3.0, rsn, msyms)
                    edges.append(CallChainEdge(sf, "__init__", "reexports", tgt, next(iter(msyms), Path(tgt).stem), sc))

            for imp in pa.imports:
                resolved_targets = resolve_import_to_repo_files(sf, imp, self.prod_file_set)
                for target_path, imp_syms in resolved_targets:
                    if target_path in seed_set:
                        continue
                    score = 1.6
                    reasons = ["direct_import"]
                    matched_syms: Set[str] = set()
                    for nm in imp_syms:
                        if nm in seed_called_all:
                            score += 4.5
                            matched_syms.add(nm)
                            reasons.append(f"callee:{nm}")
                            edges.append(CallChainEdge(sf, "seed_anchor", "imports_callee", target_path, nm, 4.5))
                        if nm in seed_bases_all:
                            score += 5.0
                            matched_syms.add(nm)
                            reasons.append(f"base:{nm}")
                            edges.append(CallChainEdge(sf, "seed_class", "inherits_base", target_path, nm, 5.0))
                        if nm.lower() in issue_syms_low:
                            score += 3.5
                            matched_syms.add(nm)
                            reasons.append(f"issue_sym:{nm}")

                    stem_toks = {t for t in re.split(r"[/._-]+", target_path.lower()[:-3]) if len(t) >= 4}
                    path_overlap = stem_toks & issue_subtokens
                    if path_overlap:
                        score += 2.2 * min(len(path_overlap), 3)
                        reasons.append(f"path_overlap:{','.join(sorted(path_overlap)[:2])}")

                    _add_score(target_path, score, ";".join(reasons), matched_syms | set(imp_syms))

                    # Hop 1.5: If target is an __init__.py facade, penetrate into its real submodule(s)!
                    if target_path.endswith("/__init__.py"):
                        req = set(imp_syms) | matched_syms | focus_syms_exact
                        for real_tgt, rsc, rrsn, rmsyms in self._penetrate_init_reexports(
                            target_path, req, issue_syms_low, seed_set
                        ):
                            _add_score(real_tgt, rsc, rrsn, rmsyms)
                            edges.append(
                                CallChainEdge(
                                    sf,
                                    next(iter(rmsyms), "reexport"),
                                    "reexport_callee",
                                    real_tgt,
                                    next(iter(rmsyms), Path(real_tgt).stem),
                                    rsc,
                                )
                            )

        # ------------------------------------------------------------------
        # 2. Hop 2: Same-Package Sibling AST & Shared-Base Coupling (fast local scan)
        # ------------------------------------------------------------------
        seed_dirs = {str(Path(sf).parent) for sf in clean_seeds}
        seed_parent_dirs = {str(Path(d).parent) for d in seed_dirs if d and d != "."}
        siblings = [
            p for p in self.prod_files
            if p not in seed_set and str(Path(p).parent) in seed_dirs and not p.endswith("/__init__.py")
        ][:35]

        for sib in siblings:
            sib_ast = self.get_ast(sib)
            if sib_ast is None:
                continue
            sib_score = 0.0
            sib_reasons: List[str] = []
            sib_syms: Set[str] = set()

            # (a) Does sibling import seed directly?
            imports_seed = False
            shared_imports = 0
            for imp in sib_ast.imports:
                for tgt, imp_syms in resolve_import_to_repo_files(sib, imp, self.prod_file_set):
                    if tgt in seed_set:
                        imports_seed = True
                        sib_syms.update(imp_syms)
                    elif tgt in seed_imported_modules:
                        shared_imports += 1
            if imports_seed:
                sib_score += 5.0
                sib_reasons.append("sibling_imports_seed")
                edges.append(CallChainEdge(sib, Path(sib).stem, "sibling_imports", clean_seeds[0], Path(clean_seeds[0]).stem, 5.0))
            if shared_imports >= 1:
                sib_score += min(3.0, 1.0 * shared_imports)
                sib_reasons.append(f"shared_imports:{shared_imports}")

            # (b) Shared base classes / subclassing seed class
            sib_bases = {b for s in sib_ast.symbols for b in s.base_classes}
            if sib_bases & set(seed_exported_names):
                hit_b = sib_bases & set(seed_exported_names)
                sib_score += 6.0
                sib_reasons.append(f"subclasses_seed:{next(iter(hit_b))}")
                sib_syms.update(hit_b)
                edges.append(CallChainEdge(sib, next(iter(hit_b)), "inherits_seed", clean_seeds[0], next(iter(hit_b)), 6.0))
            elif sib_bases & seed_bases_all:
                hit_b = sib_bases & seed_bases_all
                sib_score += 3.0
                sib_reasons.append(f"shared_base:{next(iter(hit_b))}")
                sib_syms.update(hit_b)

            # (c) Sibling filename or defined symbols match issue_text
            stem_low = Path(sib).stem.lower()
            if stem_low in issue_subtokens and len(stem_low) >= 4:
                sib_score += 5.5
                sib_reasons.append(f"sibling_stem:{stem_low}")
            sib_def_low = {s.name.lower(): s.name for s in sib_ast.symbols}
            def_hits = set(sib_def_low.keys()) & issue_syms_low
            if def_hits:
                sib_score += 4.0 * min(len(def_hits), 3)
                matched_names = [sib_def_low[k] for k in sorted(def_hits)[:2]]
                sib_reasons.append(f"sibling_def:{','.join(matched_names)}")
                sib_syms.update(matched_names)

            if sib_score > 0.0:
                _add_score(sib, sib_score, ";".join(sib_reasons), sib_syms)

        # ------------------------------------------------------------------
        # 3. Hop 2b: Repo-Wide Downstream Callers of Seed Symbols
        # ------------------------------------------------------------------
        query_syms_for_callers = list(dict.fromkeys(seed_exported_names[:4] + [s for s in anchor_symbols if s]))
        caller_hits = self._git_grep_callers(query_syms_for_callers, exclude_files=seed_set, max_hits=16)
        for caller_path, hit_syms in caller_hits.items():
            same_pkg = str(Path(caller_path).parent) in seed_dirs
            near_pkg = str(Path(caller_path).parent) in seed_parent_dirs
            base_w = 3.0 if same_pkg else (2.2 if near_pkg else 1.4)
            score = base_w * min(len(hit_syms), 3)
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
                    score += 3.5
                def_names = {s.name.lower() for s in caller_ast.symbols}
                def_overlap = def_names & issue_syms_low
                if def_overlap:
                    score += 3.0 * min(len(def_overlap), 3)
            _add_score(
                caller_path,
                score,
                f"{'direct_importer' if imports_seed else 'caller'}({','.join(hit_syms[:2])})",
                hit_syms,
            )
            edges.append(CallChainEdge(caller_path, hit_syms[0], "called_by", clean_seeds[0] if clean_seeds else "", hit_syms[0], score))

        # ------------------------------------------------------------------
        # 4. Pre-Bug Evolutionary Co-Change Coupling (strictly <= base_commit, ZERO leakage!)
        # ------------------------------------------------------------------
        cochange_map = self._mine_prebug_cochange(clean_seeds, exclude_files=seed_set, max_commits=80)
        for path, (norm_sc, n_commits) in cochange_map.items():
            # Require either >=2 co-commits or strong relative weight; blend with issue/package proximity
            if n_commits >= 2 or norm_sc >= 3.5:
                sc = min(9.5, 0.75 * norm_sc + min(2.5, 0.5 * n_commits))
                stem_toks = {t for t in re.split(r"[/._-]+", path.lower()[:-3]) if len(t) >= 4}
                if stem_toks & issue_subtokens:
                    sc += 2.5
                _add_score(path, sc, f"prebug_cochange:{n_commits}c")
                edges.append(
                    CallChainEdge(
                        clean_seeds[0] if clean_seeds else "",
                        Path(clean_seeds[0]).stem if clean_seeds else "",
                        "prebug_cochange",
                        path,
                        f"{n_commits}_commits",
                        sc,
                    )
                )

        # ------------------------------------------------------------------
        # 5. High-Precision Rare Issue Symbol Definitions & Dotted Module Paths
        # ------------------------------------------------------------------
        # Keep ONLY high-specificity symbols (CamelCase or snake_case with >=5 chars) to prevent generic noise
        specific_syms = [
            s for s in issue_syms
            if (len(s) >= 5) and (("_" in s) or (any(c.isupper() for c in s) and any(c.islower() for c in s)))
        ]
        def_hits_map = self._find_issue_symbol_definitions(specific_syms, exclude_files=seed_set, max_syms=10)
        sym_file_freq: Dict[str, int] = {}
        for _, syms in def_hits_map.items():
            for s in syms:
                sym_file_freq[s] = sym_file_freq.get(s, 0) + 1

        for path, syms in def_hits_map.items():
            sc = 0.0
            for s in syms:
                freq = sym_file_freq.get(s, 1)
                if freq <= 2:
                    sc += 6.5
                elif freq <= 4:
                    sc += 3.0
            if sc >= 2.5:
                if str(Path(path).parent) in seed_dirs:
                    sc += 2.0
                _add_score(path, min(sc, 12.0), f"issue_def:{','.join(syms[:2])}", syms)
                edges.append(CallChainEdge(clean_seeds[0] if clean_seeds else "", "issue", "issue_symbol_def", path, syms[0], min(sc, 12.0)))

        # Explicit file mentions & dotted module references in issue_text
        for ef in explicit_file_refs:
            ef_low = ef.lower().lstrip("./")
            ef_name = Path(ef_low).name
            for pf in self.prod_files:
                if pf in seed_set:
                    continue
                if pf.lower().endswith(ef_low):
                    _add_score(pf, 11.0, f"explicit_issue_path:{ef}")
                elif Path(pf).name.lower() == ef_name and ef_name not in _GENERIC_HUB_NAMES:
                    _add_score(pf, 6.5, f"explicit_issue_file:{ef}")

        for dref in dotted_refs:
            mod_rel = dref.replace(".", "/")
            for pref in ("", "src/"):
                cand = f"{pref}{mod_rel}.py"
                if cand in self.prod_file_set and cand not in seed_set:
                    _add_score(cand, 9.0, f"dotted_mod_ref:{dref}")
                # Also try stripping last attribute (e.g. pkg.mod.func -> pkg/mod.py)
                parent_mod = "/".join(dref.split(".")[:-1])
                if parent_mod:
                    cand2 = f"{pref}{parent_mod}.py"
                    if cand2 in self.prod_file_set and cand2 not in seed_set:
                        _add_score(cand2, 7.5, f"dotted_sym_ref:{dref}", [dref.split(".")[-1]])

        # ------------------------------------------------------------------
        # 5. Generic Hub Dampening & Final AST Reranking
        # ------------------------------------------------------------------
        explicit_mentions_init = "__init__.py" in (issue_text or "").lower() or "__all__" in (issue_text or "")
        pre_ranked = sorted(cand_scores.items(), key=lambda kv: (-kv[1], kv[0]))[:25]
        refined: List[Tuple[str, float, str]] = []
        for path, sc in pre_ranked:
            fname = Path(path).name.lower()
            has_issue_def = any(r.startswith(("issue_def:", "explicit_issue_", "dotted_")) for r in cand_reasons.get(path, []))
            adj_sc = sc
            if fname == "__init__.py" and not explicit_mentions_init:
                adj_sc *= 0.30
            elif fname in _GENERIC_HUB_NAMES and not has_issue_def:
                adj_sc *= 0.55

            pa = self.get_ast(path)
            bonus = 0.0
            if pa is not None:
                top_s = self._rank_symbols_in_file(pa, issue_syms_low, cand_focus_syms.get(path, set()))
                if top_s:
                    bonus = min(5.0, top_s[0][0] * 0.35)
            total_sc = round(adj_sc + bonus, 3)
            rsn = "; ".join(dict.fromkeys(cand_reasons.get(path, [])))[:140]
            refined.append((path, total_sc, rsn))
        refined.sort(key=lambda x: (-x[1], x[0]))

        selected_secondary = [p for p, _, _ in refined[:max_secondary_files]]

        # Render structured context (reusing v1 bounded slice renderer logic)
        slices_meta: List[Dict[str, Any]] = []
        blocks: List[str] = ["[CROSS-FILE AST v2 CALL-CHAIN & RE-EXPORT CONTEXT]"]
        kept_files = set(clean_seeds + selected_secondary)
        top_edges = sorted(
            [e for e in edges if e.src_file in kept_files and e.dst_file in kept_files],
            key=lambda e: -e.score,
        )[:12]
        if top_edges:
            blocks.append("Symbol & Module Dependency Edges:")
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

            spans: List[Tuple[int, int, str]] = []
            if chosen_syms:
                for sym in chosen_syms:
                    st = max(1, sym.start_line)
                    en = min(len(pa.source_lines), min(sym.end_line, st + max_lines_per_slice - 1))
                    spans.append((st, en, sym.qualname))
            else:
                spans.append((1, min(len(pa.source_lines), max_lines_per_slice), "<module_head>"))

            spans.sort(key=lambda x: x[0])
            merged: List[Tuple[int, int, str]] = []
            for st, en, qn in spans:
                if merged and st <= merged[-1][1] + 2:
                    pst, pen, pqn = merged[-1]
                    merged[-1] = (pst, max(pen, en), f"{pqn}, {qn}")
                else:
                    merged.append((st, en, qn))

            for st, en, qn in merged:
                numbered = "\n".join(f"{ln}: {pa.source_lines[ln - 1]}" for ln in range(st, en + 1))
                header = f"\n--- {role_tag.upper()} FILE: {relpath} | SYMBOL(S): {qn} (L{st}-L{en}) ---\n"
                chunk = header + numbered
                if used_chars + len(chunk) > max_context_chars:
                    avail = max_context_chars - used_chars - len(header) - 40
                    if avail < 200:
                        continue
                    chunk = header + numbered[:avail] + "\n... [truncated by cross-file AST budget]"
                blocks.append(chunk)
                used_chars += len(chunk) + 1
                slices_meta.append({
                    "file": relpath,
                    "role": role_tag,
                    "symbols": qn,
                    "start_line": st,
                    "end_line": en,
                    "chars": len(chunk),
                })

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


class MultiFile2x2Controller:
    """Clean 2x2 Factorized Controller for Phase 2B Multi-File Paired Ablation (Arms A/B/C/D/O).

    Factor 1 (enable_ast_v2):
      - Turn-0 zero-leakage AST v2 briefing (re-export penetration + sibling + issue-def edges)
      - On-demand `cross_file_call_chain` tool backed by CrossFileASTv2Builder
    Factor 2 (enable_dynamic_edit_contract):
      - Explicitly instructs & tracks multi-file impact scoping before editing,
        exposes `declare_edit_scope(files, rationale)` tool to unlock & coordinate joint edits,
        and warns before finish() if coupled dependency files were never inspected.
    Diagnostic Factor (oracle_scope_files — ONLY for strictly segregated Arm O):
      - Provides exact target file list ONLY for diagnostic upper-bound isolation.
    """

    TOOL_CALL_CHAIN = "cross_file_call_chain"
    TOOL_DECLARE_SCOPE = "declare_edit_scope"

    def __init__(
        self,
        *,
        arm_name: str,
        enable_ast_v2: bool,
        enable_dynamic_edit_contract: bool,
        oracle_scope_files: Optional[Sequence[str]] = None,
        max_secondary_files: int = 3,
        turn0_max_chars: int = 5200,
    ) -> None:
        self.arm_name = arm_name
        self.enable_ast_v2 = bool(enable_ast_v2)
        self.enable_dynamic_edit_contract = bool(enable_dynamic_edit_contract)
        self.oracle_scope_files = list(oracle_scope_files) if oracle_scope_files else None
        self.max_secondary_files = int(max_secondary_files)
        self.turn0_max_chars = int(turn0_max_chars)
        self._builder: Optional[CrossFileASTv2Builder] = None
        self._turn0_result: Optional[CrossFileSliceResult] = None
        self._issue_text: str = ""
        self.declared_scope_files: List[str] = []
        self.tool_calls: int = 0
        self.scope_calls: int = 0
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
        self._builder = CrossFileASTv2Builder(worktree_dir=Path(wt_dir))
        if self.enable_ast_v2 and seed:
            self._turn0_result = self._builder.build_context(
                seed_files=[seed],
                issue_text=self._issue_text,
                anchor_symbols=[anchor] if anchor else (),
                max_secondary_files=self.max_secondary_files,
                max_slices_per_file=2,
                max_lines_per_slice=50,
                max_context_chars=self.turn0_max_chars,
            )

    def system_prompt_addendum(self) -> str:
        parts: List[str] = []
        if self.enable_ast_v2:
            parts.append(
                f"Additional read-only cross-file AST v2 tool:\n"
                f"- {self.TOOL_CALL_CHAIN}({{\"file\": \"relative/path.py\", \"symbol\": \"optional_symbol\"}}): "
                "Expand 2-hop cross-file AST imports, __init__.py re-exports, sibling classes, and issue-referenced definitions."
            )
        if self.enable_dynamic_edit_contract:
            parts.append(
                "Dynamic Multi-File Edit Scope Protocol:\n"
                f"- {self.TOOL_DECLARE_SCOPE}({{\"files\": [\"file1.py\", \"file2.py\"], \"rationale\": \"why each file must be checked/edited\"}}): "
                "BEFORE editing, inspect callers/callees/subclasses/re-exports and declare ALL production files involved in this bug. "
                "Many real defects require coordinated edits across 2+ coupled modules (e.g., interface + implementation, base + subclass, caller + callee). "
                "Do NOT stop after editing only one file until you have verified every coupled module in your declared scope with read_file and pytest/python."
            )
        return "\n\n".join(parts)

    def user_prompt_prefix(self) -> str:
        blocks: List[str] = []
        if self.oracle_scope_files:
            blocks.append(
                "=== [DIAGNOSTIC ORACLE FILE SCOPE — UPPER BOUND EVALUATION ONLY] ===\n"
                "All production files known to require inspection/coordinated edits:\n"
                + "\n".join(f"  - {f}" for f in self.oracle_scope_files)
                + "\n=== END DIAGNOSTIC FILE SCOPE ==="
            )
        if self.enable_ast_v2 and self._turn0_result and self._turn0_result.selected_secondary_files:
            res = self._turn0_result
            lines = ["=== CROSS-FILE AST v2 BRIEFING (ZERO-LEAKAGE RE-EXPORT & CALL-CHAIN ANALYSIS) ==="]
            lines.append("Top coupled production modules discovered from seed file & issue:")
            for path, sc, reason in res.all_ranked_candidates[: self.max_secondary_files]:
                lines.append(f"  - {path} (score={sc:.1f}; {reason})")
            if res.call_chain_edges:
                lines.append("Key dependency edges:")
                for e in res.call_chain_edges[:6]:
                    lines.append(f"  - {e.src_file}::{e.src_symbol} --[{e.relation}]--> {e.dst_file}::{e.dst_symbol}")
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
                    lines.append(chunk)
                    used += len(chunk) + 1
            lines.append("=== END CROSS-FILE AST v2 BRIEFING ===")
            blocks.append("\n".join(lines))

        if self.enable_dynamic_edit_contract:
            blocks.append(
                "[MULTI-FILE WORKFLOW CHECKLIST]: Before editing, (1) check whether sibling/coupled modules need coordinated changes; "
                "(2) call declare_edit_scope with all target production files; (3) apply coordinated edits across every needed file and verify via run_python/run_pytest."
            )
        return ("\n\n".join(blocks) + "\n\n") if blocks else ""

    def user_prompt_suffix(self, session: Any = None) -> str:
        if not self.enable_dynamic_edit_contract:
            return ""
        return (
            "REQUIRED MULTI-FILE EDIT CONTRACT: "
            "(1) Before your first edit_file, inspect coupled/sibling modules (from the briefing or find_symbol_refs/search_code) "
            "and call declare_edit_scope({\"files\": [...], \"rationale\": \"...\"}) listing ALL production files affected by this issue. "
            "(2) Apply coordinated edit_file patches across EVERY required production file in scope — do NOT stop after patching only one file if a caller/callee/subclass/re-export also needs updating. "
            "(3) Verify end-to-end with run_python and run_pytest before calling finish."
        )

    def handle_tool_call(self, tname: str, targs: Mapping[str, Any], *, wt_dir: Path) -> Tuple[bool, str]:
        if tname == self.TOOL_CALL_CHAIN and self.enable_ast_v2:
            self.tool_calls += 1
            rel = str(targs.get("file", "") or targs.get("path", "")).strip()
            sym = str(targs.get("symbol", "") or "").strip()
            if not rel:
                return True, f"ERROR: {self.TOOL_CALL_CHAIN} requires non-empty 'file'."
            builder = self._builder or CrossFileASTv2Builder(worktree_dir=wt_dir)
            if rel not in builder.prod_file_set:
                return True, f"ERROR: production file {rel!r} not found."
            res = builder.build_context(
                seed_files=[rel],
                issue_text=self._issue_text,
                anchor_symbols=[sym] if sym else (),
                max_secondary_files=self.max_secondary_files,
                max_slices_per_file=2,
                max_lines_per_slice=45,
                max_context_chars=3600,
            )
            return True, res.rendered_context[:3600]

        if tname == self.TOOL_DECLARE_SCOPE and self.enable_dynamic_edit_contract:
            self.scope_calls += 1
            files = targs.get("files") or []
            if isinstance(files, str):
                files = [files]
            rationale = str(targs.get("rationale") or "").strip()
            builder = self._builder or CrossFileASTv2Builder(worktree_dir=wt_dir)
            valid = [str(f).strip() for f in files if str(f).strip() in builder.prod_file_set]
            missing = [str(f).strip() for f in files if str(f).strip() and str(f).strip() not in builder.prod_file_set]
            for vf in valid:
                if vf not in self.declared_scope_files:
                    self.declared_scope_files.append(vf)
            msg = f"DECLARED EDIT SCOPE UPDATED ({len(self.declared_scope_files)} prod files): {self.declared_scope_files}"
            if missing:
                msg += f"\nWARNING: unknown/non-prod paths ignored: {missing}"
            if rationale:
                msg += f"\nRationale recorded: {rationale[:240]}"
            msg += "\nProceed to read_file and coordinate edits across all necessary files in scope."
            return True, msg

        return False, ""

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
            "arm_name": self.arm_name,
            "enable_ast_v2": self.enable_ast_v2,
            "enable_dynamic_edit_contract": self.enable_dynamic_edit_contract,
            "is_diagnostic_oracle": bool(self.oracle_scope_files),
            "turn0_secondary_files": list(self._turn0_result.selected_secondary_files) if self._turn0_result else [],
            "turn0_edges": len(self._turn0_result.call_chain_edges) if self._turn0_result else 0,
            "declared_scope_files": list(self.declared_scope_files),
            "ast_tool_calls": self.tool_calls,
            "scope_tool_calls": self.scope_calls,
            "builtin_calls": self.builtin_calls,
            "parse_errors": self.parse_errors,
            "mis_selections": self.mis_selections,
        }
