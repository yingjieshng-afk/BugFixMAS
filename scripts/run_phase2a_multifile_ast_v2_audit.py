#!/usr/bin/env python3
"""Phase 2A Runner & G2 Auditor: 83-Task Offline Multi-File AST v2 Benchmark (Dev vs Clean-46 Test).

Strictly enforces DACHUANG_PREREGISTRATION_V1.json:
- Dev Set: MultiFile-Local-33 (33 tasks) + 4 Historical HardBone-1 Verified tasks (ZERO tuning on Clean-46)
- Frozen Official Clean Test Set: MultiFile-Verified-Clean-46 (46 tasks across 10 repos, 0 overlap with Lite-300 & HB1-16)
- Read-only data roots only; outputs written strictly to BugFixMAS-dachuang/outputs_dachuang & docs/results/dachuang_phase2a_multifile_ast
- Evaluates Layer 1 (File Recall@3/@5, Any-Hit@3, Full Multi-File Coverage@3/@5) &
  Layer 2 (Dependency Edge Recall & Precision@3) comparing:
  SingleFile_Flat vs PathLexical_Baseline vs CrossFile_AST_v1 vs CrossFile_AST_v2
- Emits MULTIFILE_PROVENANCE_AUDIT.json, G2_OFFLINE_RECALL_AUDIT.json, Markdown report, and SHA256SUMS.txt.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.evaluation.cross_file_ast_context import (
    CrossFileASTContextBuilder,
    _STOPWORDS,
    _TEST_PATH_RE,
    extract_issue_symbols,
)
from src.evaluation.cross_file_ast_context_v2 import CrossFileASTv2Builder
from src.evolution.router_v4 import assert_not_in_readonly_root

READONLY_DATA_ROOT = Path("<BASE_REPO>/outputs")
MIRRORS_ROOT = READONLY_DATA_ROOT / "swebench_lite_300/external_agentless/repo_mirrors"
LOCAL_REPOS_ROOT = Path("<BASE_REPO>/dataset/repos")
PREREG_PATH = REPO_ROOT / "docs/plans/DACHUANG_PREREGISTRATION_V1.json"
MF33_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_local_33_manifest.json"
MF50_PATH = REPO_ROOT / "docs/results/pillar2_multifile_ast_context/multifile_verified_50_manifest.json"
HB16_PATH = REPO_ROOT / "docs/results/hardbone1_multifile_build2_ab/hardbone1_multifile_build2_summary.json"
DOCS_RESULT_DIR = REPO_ROOT / "docs/results/dachuang_phase2a_multifile_ast"
OUT_DIR = REPO_ROOT / "outputs_dachuang/phase2a_multifile_ast"


def exact_mcnemar(a_hits: Sequence[bool], b_hits: Sequence[bool]) -> Dict[str, Any]:
    n11 = n10 = n01 = n00 = 0
    for a, b in zip(a_hits, b_hits):
        if a and b:
            n11 += 1
        elif a and not b:
            n10 += 1
        elif not a and b:
            n01 += 1
        else:
            n00 += 1
    m = n10 + n01
    if m == 0:
        p = 1.0
    else:
        k = min(n10, n01)
        p = min(1.0, 2.0 * sum(math.comb(m, i) for i in range(k + 1)) / (2.0 ** m))
    return {
        "n": len(a_hits),
        "n11": n11,
        "n10_a_only": n10,
        "n01_b_only": n01,
        "n00": n00,
        "delta_pp": round(100.0 * (n10 - n01) / max(1, len(a_hits)), 2),
        "p_value": round(p, 6),
    }


def load_verified_problem_statements(needed_ids: Set[str]) -> Dict[str, str]:
    """Load public problem_statement for MultiFile-Verified-50 from local cache JSON or HF parquet."""
    cache_json = OUT_DIR / "verified50_public_statements.json"
    if cache_json.exists():
        data = json.loads(cache_json.read_text())
        if all(i in data for i in needed_ids):
            return {i: str(data[i] or "") for i in needed_ids}
    import glob
    import pyarrow.parquet as pq  # type: ignore

    cands = glob.glob(
        str(Path.home() / ".cache/huggingface/hub/datasets--princeton-nlp--SWE-bench_Verified/snapshots/*/data/test-*.parquet")
    )
    if not cands:
        raise FileNotFoundError("Local SWE-bench_Verified parquet cache not found!")
    table = pq.read_table(cands[0], columns=["instance_id", "problem_statement"])
    iids = table["instance_id"].to_pylist()
    stmts = table["problem_statement"].to_pylist()
    out = {}
    for iid, stmt in zip(iids, stmts):
        if iid in needed_ids:
            out[iid] = str(stmt or "")
    assert len(out) == len(needed_ids), f"Missing problem statements: {len(out)}/{len(needed_ids)}"
    cache_json.parent.mkdir(parents=True, exist_ok=True)
    cache_json.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    return out


def load_local33_problem_statements() -> Dict[str, str]:
    """Load public problem_statement for MultiFile-Local-33 from local native dataset module."""
    import importlib.util
    mod_path = Path("<BASE_REPO>/src/dataset/native_mined_confirm_tasks.py")
    spec_obj = importlib.util.spec_from_file_location("_native_mined_confirm_tasks", mod_path)
    assert spec_obj is not None and spec_obj.loader is not None
    mod = importlib.util.module_from_spec(spec_obj)
    sys.modules["_native_mined_confirm_tasks"] = mod
    spec_obj.loader.exec_module(mod)
    return {tid: str(spec.problem_statement or "") for tid, spec in mod.NATIVE_MINED_CONFIRM_TASKS.items()}


def lexical_baseline_rank(seed_file: str, issue_text: str, prod_files: Sequence[str], k: int = 5) -> List[str]:
    """Zero-leakage path-lexical baseline (identical protocol to Pillar 2 baseline)."""
    syms = {s.lower() for s in extract_issue_symbols(issue_text)}
    seed_dir = str(Path(seed_file).parent)
    scored: List[Tuple[float, str]] = []
    for p in prod_files:
        if p == seed_file:
            continue
        toks = {t for t in re.split(r"[/._-]+", p.lower()[:-3]) if len(t) >= 3 and t not in _STOPWORDS}
        sc = float(len(toks & syms))
        if str(Path(p).parent) == seed_dir:
            sc += 0.5
        if sc > 0:
            scored.append((sc, p))
    scored.sort(key=lambda kv: (-kv[0], kv[1]))
    return [p for _, p in scored[:k]]


class BareCompatibleASTv1Builder(CrossFileASTContextBuilder):
    """Exact AST v1 algorithm with bare `.git` mirror reading enabled so v1 can run on Verified-50 too."""

    def __init__(self, *, git_repo_dir: Path, git_commit: str) -> None:
        self._is_bare = git_repo_dir.suffix == ".git"
        super().__init__(git_repo_dir=git_repo_dir, git_commit=git_commit)

    def _git_cmd(self, args: Sequence[str], timeout: int = 8) -> Optional[str]:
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
        if self.git_repo_dir is not None and self.git_commit:
            out = self._git_cmd(["ls-tree", "-r", "--name-only", self.git_commit], timeout=12)
            if out:
                return sorted(
                    l.strip() for l in out.splitlines() if l.strip().endswith(".py") and not _TEST_PATH_RE.search(l.strip())
                )
        return []

    def read_file(self, relpath: str) -> Optional[str]:
        if relpath in self._file_cache:
            return self._file_cache[relpath]
        txt = self._git_cmd(["show", f"{self.git_commit}:{relpath}"], timeout=8)
        self._file_cache[relpath] = txt
        return txt

    def _git_grep_callers(self, symbols: Sequence[str], exclude_files: Set[str], max_hits: int = 12) -> Dict[str, List[str]]:
        hits: Dict[str, List[str]] = {}
        for sym in [s for s in symbols if len(s) >= 4][:6]:
            out = self._git_cmd(["grep", "-l", "-F", "-w", sym, self.git_commit, "--", "*.py"], timeout=8)
            if not out:
                continue
            for line in out.splitlines():
                rel = line.split(":", 1)[1].strip() if ":" in line else line.strip()
                if rel in self.prod_file_set and rel not in exclude_files and not _TEST_PATH_RE.search(rel):
                    hits.setdefault(rel, []).append(sym)
        return dict(sorted(hits.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:max_hits])


def evaluate_subset(
    label: str,
    tasks: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Run SingleFile, Lexical, AST v1, and AST v2 on a task list and aggregate L1+L2 metrics."""
    per_task = []
    tot_sec = 0
    counts = {
        m: {"hit3": 0, "hit5": 0, "any3": 0, "any5": 0, "full3": 0, "full5": 0, "edge_hit": 0, "edge_tot": 0}
        for m in ("lexical", "ast_v1", "ast_v2")
    }
    any3_flags = {m: [] for m in ("lexical", "ast_v1", "ast_v2")}
    any5_flags = {m: [] for m in ("lexical", "ast_v1", "ast_v2")}
    by_repo = {}

    for idx, t in enumerate(tasks, 1):
        tid = t["task_id"]
        repo = t["repo"]
        git_dir = Path(t["git_dir"])
        commit = t["base_commit"]
        seed = t["seed_file"]
        sec_gold = list(t["secondary_gold"])
        sec_set = set(sec_gold)
        issue = t["problem_statement"]
        tot_sec += len(sec_gold)

        # Build v1 and v2 on exact same base_commit
        b_v1 = BareCompatibleASTv1Builder(git_repo_dir=git_dir, git_commit=commit)
        b_v2 = CrossFileASTv2Builder(git_repo_dir=git_dir, git_commit=commit, prod_files=b_v1.prod_files)

        lex_top5 = lexical_baseline_rank(seed, issue, b_v1.prod_files, k=5)
        r_v1 = b_v1.build_context(seed_files=[seed], issue_text=issue, max_secondary_files=5, max_context_chars=1200)
        r_v2 = b_v2.build_context(seed_files=[seed], issue_text=issue, max_secondary_files=5, max_context_chars=1200)

        v1_top5 = [p for p, _, _ in r_v1.all_ranked_candidates[:5]]
        v2_top5 = [p for p, _, _ in r_v2.all_ranked_candidates[:5]]

        rec = {
            "task_id": tid,
            "repo": repo,
            "seed_file": seed,
            "secondary_gold": sec_gold,
            "lex_top5": lex_top5,
            "v1_top5": v1_top5,
            "v2_top5": v2_top5,
            "v2_top3_reasons": [(p, sc, rsn) for p, sc, rsn in r_v2.all_ranked_candidates[:3]],
            "v2_edges_count": len(r_v2.call_chain_edges),
        }

        for mname, top5, edges in [
            ("lexical", lex_top5, []),
            ("ast_v1", v1_top5, r_v1.call_chain_edges),
            ("ast_v2", v2_top5, r_v2.call_chain_edges),
        ]:
            top3 = top5[:3]
            h3 = sum(1 for g in sec_gold if g in top3)
            h5 = sum(1 for g in sec_gold if g in top5)
            a3 = h3 > 0
            a5 = h5 > 0
            f3 = (h3 == len(sec_gold))
            f5 = (h5 == len(sec_gold))
            counts[mname]["hit3"] += h3
            counts[mname]["hit5"] += h5
            counts[mname]["any3"] += int(a3)
            counts[mname]["any5"] += int(a5)
            counts[mname]["full3"] += int(f3)
            counts[mname]["full5"] += int(f5)
            any3_flags[mname].append(a3)
            any5_flags[mname].append(a5)

            # Layer 2: Dependency edge precision & recall (edges touching top3 secondary targets)
            top3_set = set(top3)
            dep_targets = {e.dst_file for e in edges if e.dst_file in top3_set} | {e.src_file for e in edges if e.src_file in top3_set}
            e_hit = len(dep_targets & sec_set)
            counts[mname]["edge_hit"] += e_hit
            counts[mname]["edge_tot"] += len(dep_targets)
            rec[f"{mname}_hits_at3"] = h3
            rec[f"{mname}_hits_at5"] = h5

        rb = by_repo.setdefault(repo, {"tasks": 0, "sec_total": 0, "lex_h3": 0, "v1_h3": 0, "v2_h3": 0, "v2_h5": 0})
        rb["tasks"] += 1
        rb["sec_total"] += len(sec_gold)
        rb["lex_h3"] += rec["lexical_hits_at3"]
        rb["v1_h3"] += rec["ast_v1_hits_at3"]
        rb["v2_h3"] += rec["ast_v2_hits_at3"]
        rb["v2_h5"] += rec["ast_v2_hits_at5"]
        per_task.append(rec)

        if idx % 10 == 0 or idx == len(tasks):
            print(f"  [{label}] {idx}/{len(tasks)} done (v2 Recall@3={100*counts['ast_v2']['hit3']/max(1,tot_sec):.1f}%, @5={100*counts['ast_v2']['hit5']/max(1,tot_sec):.1f}%)")

    n = len(tasks)
    methods_summary = {}
    for m in ("lexical", "ast_v1", "ast_v2"):
        c = counts[m]
        methods_summary[m] = {
            "secondary_file_recall_at3": round(c["hit3"] / max(1, tot_sec), 4),
            "secondary_file_recall_at5": round(c["hit5"] / max(1, tot_sec), 4),
            "task_any_hit_at3": f"{c['any3']}/{n}",
            "task_any_hit_rate_at3": round(c["any3"] / max(1, n), 4),
            "task_any_hit_at5": f"{c['any5']}/{n}",
            "task_any_hit_rate_at5": round(c["any5"] / max(1, n), 4),
            "task_full_coverage_at3": f"{c['full3']}/{n}",
            "task_full_coverage_rate_at3": round(c["full3"] / max(1, n), 4),
            "task_full_coverage_at5": f"{c['full5']}/{n}",
            "task_full_coverage_rate_at5": round(c["full5"] / max(1, n), 4),
            "layer2_dep_edge_recall_at3": round(c["edge_hit"] / max(1, tot_sec), 4),
            "layer2_dep_edge_precision_at3": round(c["edge_hit"] / max(1, c["edge_tot"]), 4),
        }

    return {
        "subset": label,
        "n_tasks": n,
        "total_secondary_gold_files": tot_sec,
        "single_file_flat_recall": 0.0,
        "methods": methods_summary,
        "mcnemar_v2_vs_lexical_any_at3": exact_mcnemar(any3_flags["ast_v2"], any3_flags["lexical"]),
        "mcnemar_v2_vs_v1_any_at3": exact_mcnemar(any3_flags["ast_v2"], any3_flags["ast_v1"]),
        "mcnemar_v2_vs_v1_any_at5": exact_mcnemar(any5_flags["ast_v2"], any5_flags["ast_v1"]),
        "by_repo": {
            r: {
                **v,
                "lex_r3": round(v["lex_h3"] / max(1, v["sec_total"]), 4),
                "v1_r3": round(v["v1_h3"] / max(1, v["sec_total"]), 4),
                "v2_r3": round(v["v2_h3"] / max(1, v["sec_total"]), 4),
                "v2_r5": round(v["v2_h5"] / max(1, v["sec_total"]), 4),
            }
            for r, v in sorted(by_repo.items())
        },
        "per_task": per_task,
    }


def main() -> None:
    assert_not_in_readonly_root(OUT_DIR, READONLY_DATA_ROOT)
    assert_not_in_readonly_root(DOCS_RESULT_DIR, READONLY_DATA_ROOT)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_RESULT_DIR.mkdir(parents=True, exist_ok=True)

    prereg = json.loads(PREREG_PATH.read_text())
    mf33 = json.loads(MF33_PATH.read_text())
    mf50 = json.loads(MF50_PATH.read_text())
    hb16 = json.loads(HB16_PATH.read_text())
    hb16_ids = {x["task_id"] for x in hb16["per_task"]}

    # Load public problem statements
    stmts_33 = load_local33_problem_statements()
    stmts_50 = load_verified_problem_statements({t["instance_id"] for t in mf50["tasks"]})

    # Assemble Dev Local-33
    dev_local33_tasks = []
    for t in mf33["tasks"]:
        tid = t["task_id"]
        dev_local33_tasks.append({
            "task_id": tid,
            "repo": t["repo"],
            "git_dir": str(LOCAL_REPOS_ROOT / t["repo"]),
            "base_commit": t["base_commit"],
            "seed_file": t["primary_seed_file"],
            "secondary_gold": t["secondary_gold_files"],
            "problem_statement": stmts_33[tid],
        })

    # Split MF-50 into Dev-HB1-Overlap-4 vs Frozen Clean-46 Test
    dev_hb1_v4_tasks = []
    test_clean46_tasks = []
    for t in mf50["tasks"]:
        iid = t["instance_id"]
        entry = {
            "task_id": iid,
            "repo": t["repo"],
            "git_dir": str(MIRRORS_ROOT / f"{t['repo'].replace('/', '__')}.git"),
            "base_commit": t["base_commit"],
            "seed_file": t["prod_files"][0],
            "secondary_gold": t["prod_files"][1:],
            "problem_statement": stmts_50[iid],
        }
        if iid in hb16_ids:
            dev_hb1_v4_tasks.append(entry)
        else:
            test_clean46_tasks.append(entry)

    assert len(dev_local33_tasks) == 33
    assert len(dev_hb1_v4_tasks) == 4
    assert len(test_clean46_tasks) == 46

    # 1. Provenance Audit Manifest (resolving provenance checks P1-3 completely)
    def _sha_ids(ids: Sequence[str]) -> str:
        return hashlib.sha256(("\n".join(sorted(ids)) + "\n").encode()).hexdigest()

    provenance = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "schema_sha256": hashlib.sha256((REPO_ROOT / "src/interfaces/schema.py").read_bytes()).hexdigest(),
        "verified_67_to_50_selection_rule": (
            "From 500 official SWE-bench_Verified tasks, excluding Dev-99 and SWE-bench_Lite-300 yields 67 eligible "
            "2-4 prod-file tasks across 10 repos. All 36 non-Django tasks across 9 repos were retained intact, "
            "plus top 14 Django tasks sorted deterministically by (-n_prod_files, instance_id), excluding 17 excess Django tasks "
            "to preserve 10-repo diversity."
        ),
        "hardbone1_16_composition": {
            "total": 16,
            "from_local33": 12,
            "from_verified50": 4,
            "verified50_overlap_ids": sorted(t["task_id"] for t in dev_hb1_v4_tasks),
        },
        "strict_dev_test_split": {
            "dev_local33_n": 33,
            "dev_local33_sha256": _sha_ids([t["task_id"] for t in dev_local33_tasks]),
            "dev_hb1_verified4_n": 4,
            "test_verified_clean46_n": 46,
            "test_verified_clean46_sha256": _sha_ids([t["task_id"] for t in test_clean46_tasks]),
            "prereg_clean46_sha256_match": _sha_ids([t["task_id"] for t in test_clean46_tasks])
            == prereg["phase2_multifile_ablation"]["test_set_clean_46"]["sha256_newline"],
            "sealed_corpus_note": "Overlap with sealed external corpora is unchecked by policy (zero read of sealed files).",
        },
    }
    prov_path = DOCS_RESULT_DIR / "MULTIFILE_PROVENANCE_AUDIT.json"
    prov_path.write_text(json.dumps(provenance, indent=2, ensure_ascii=False))

    # 2. Run Dev (Local-33) and Blind Test (Clean-46) + Dev-HB1-4
    t0 = time.perf_counter()
    print("[Phase 2A] Evaluating DEV MultiFile-Local-33...")
    res_dev33 = evaluate_subset("DEV_MultiFile_Local_33", dev_local33_tasks)
    print("[Phase 2A] Evaluating BLIND TEST MultiFile-Verified-Clean-46 (ZERO tuning)...")
    res_test46 = evaluate_subset("TEST_MultiFile_Verified_Clean_46", test_clean46_tasks)
    print("[Phase 2A] Evaluating DEV Historical Verified-4...")
    res_dev4 = evaluate_subset("DEV_HB1_Verified_4", dev_hb1_v4_tasks)
    elapsed = round(time.perf_counter() - t0, 2)

    # Combined 83-task aggregate
    all_83_sec = res_dev33["total_secondary_gold_files"] + res_test46["total_secondary_gold_files"] + res_dev4["total_secondary_gold_files"]
    all_83_summary = {}
    for m in ("lexical", "ast_v1", "ast_v2"):
        h3 = sum(sum(t[f"{m}_hits_at3"] for t in r["per_task"]) for r in (res_dev33, res_test46, res_dev4))
        h5 = sum(sum(t[f"{m}_hits_at5"] for t in r["per_task"]) for r in (res_dev33, res_test46, res_dev4))
        a3 = sum(sum(1 for t in r["per_task"] if t[f"{m}_hits_at3"] > 0) for r in (res_dev33, res_test46, res_dev4))
        a5 = sum(sum(1 for t in r["per_task"] if t[f"{m}_hits_at5"] > 0) for r in (res_dev33, res_test46, res_dev4))
        all_83_summary[m] = {
            "secondary_file_recall_at3": round(h3 / max(1, all_83_sec), 4),
            "secondary_file_recall_at5": round(h5 / max(1, all_83_sec), 4),
            "task_any_hit_at3": f"{a3}/83",
            "task_any_hit_rate_at3": round(a3 / 83.0, 4),
            "task_any_hit_at5": f"{a5}/83",
            "task_any_hit_rate_at5": round(a5 / 83.0, 4),
        }

    # Paired McNemar on combined 83 tasks
    v2_83 = [t["ast_v2_hits_at3"] > 0 for r in (res_dev33, res_test46, res_dev4) for t in r["per_task"]]
    v1_83 = [t["ast_v1_hits_at3"] > 0 for r in (res_dev33, res_test46, res_dev4) for t in r["per_task"]]
    lx_83 = [t["lexical_hits_at3"] > 0 for r in (res_dev33, res_test46, res_dev4) for t in r["per_task"]]

    # G2 Audit Verdict
    dev_r3 = res_dev33["methods"]["ast_v2"]["secondary_file_recall_at3"]
    test_r3 = res_test46["methods"]["ast_v2"]["secondary_file_recall_at3"]
    test_r3_v1 = res_test46["methods"]["ast_v1"]["secondary_file_recall_at3"]
    test_r5 = res_test46["methods"]["ast_v2"]["secondary_file_recall_at5"]
    g2_pass = (
        provenance["strict_dev_test_split"]["prereg_clean46_sha256_match"]
        and dev_r3 > res_dev33["methods"]["ast_v1"]["secondary_file_recall_at3"]
        and test_r3 > test_r3_v1
        and (res_test46["mcnemar_v2_vs_lexical_any_at3"]["p_value"] < 0.05)
    )
    g2_audit = {
        "gate": "G2_Phase2A_Offline_MultiFile_AST_v2_Audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "elapsed_sec": elapsed,
        "status": "PASS" if g2_pass else "REVIEW_NEEDED",
        "dev_local33_v2_vs_v1": {
            "v1_recall_at3": res_dev33["methods"]["ast_v1"]["secondary_file_recall_at3"],
            "v2_recall_at3": dev_r3,
            "v1_recall_at5": res_dev33["methods"]["ast_v1"]["secondary_file_recall_at5"],
            "v2_recall_at5": res_dev33["methods"]["ast_v2"]["secondary_file_recall_at5"],
            "mcnemar_v2_vs_v1_any3": res_dev33["mcnemar_v2_vs_v1_any_at3"],
            "mcnemar_v2_vs_lex_any3": res_dev33["mcnemar_v2_vs_lexical_any_at3"],
        },
        "blind_test_clean46_v2_vs_v1": {
            "lex_recall_at3": res_test46["methods"]["lexical"]["secondary_file_recall_at3"],
            "v1_recall_at3": test_r3_v1,
            "v2_recall_at3": test_r3,
            "v1_recall_at5": res_test46["methods"]["ast_v1"]["secondary_file_recall_at5"],
            "v2_recall_at5": test_r5,
            "mcnemar_v2_vs_v1_any3": res_test46["mcnemar_v2_vs_v1_any_at3"],
            "mcnemar_v2_vs_lex_any3": res_test46["mcnemar_v2_vs_lexical_any_at3"],
        },
        "combined_83_summary": all_83_summary,
        "mcnemar_83_v2_vs_v1_any3": exact_mcnemar(v2_83, v1_83),
        "mcnemar_83_v2_vs_lex_any3": exact_mcnemar(v2_83, lx_83),
    }

    full_out = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": provenance,
        "dev_local33": res_dev33,
        "test_verified_clean46": res_test46,
        "dev_hb1_verified4": res_dev4,
        "combined_83": all_83_summary,
        "g2_audit": g2_audit,
    }
    full_path = DOCS_RESULT_DIR / "phase2a_multifile_ast_v2_summary.json"
    full_path.write_text(json.dumps(full_out, indent=2, ensure_ascii=False))
    (OUT_DIR / "phase2a_multifile_ast_v2_summary.json").write_text(json.dumps(full_out, indent=2, ensure_ascii=False))
    g2_path = DOCS_RESULT_DIR / "G2_OFFLINE_RECALL_AUDIT.json"
    g2_path.write_text(json.dumps(g2_audit, indent=2, ensure_ascii=False))

    # Write Markdown Report
    md_lines = [
        "# 大创 Phase 2A 报告：83 题多文件缺陷第 1/2 层离线诊断与跨文件 AST v2 升级",
        "",
        f"- **生成时间 (UTC)**：`{full_out['generated_at_utc']}`（耗时 `{elapsed}s`，¥0 API）",
        f"- **Dev / Test 严格隔离**：AST v2 启发式全部基于 `Dev (MultiFile-Local-33 + 4 HB1 Verified)` 开发；`MultiFile-Verified-Clean-46`（46 题跨 10 仓，SHA-256 = `{provenance['strict_dev_test_split']['test_verified_clean46_sha256']}`）全程未参与任何调参。",
        f"- **67 → 50 样本溯源说明**：{provenance['verified_67_to_50_selection_rule']}",
        "",
        "## 一、盲测独立测试集 `MultiFile-Verified-Clean-46`（`N=46`，零调参，主离线结果）",
        "",
        "| 方法 | 次要文件 `Recall@3` | 次要文件 `Recall@5` | 任务命中 `Any@3` | 全多文件覆盖 `Full@3` | 全覆盖 `Full@5` | L2 依赖边召回@3 | L2 依赖边精度@3 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        "| `SingleFile_Flat` | `0.00%` | `0.00%` | `0/46` | `0/46` | `0/46` | `0.00%` | `—` |",
    ]
    for m, lbl in [("lexical", "`PathLexical_Baseline`"), ("ast_v1", "`CrossFile_AST_v1`"), ("ast_v2", "**`CrossFile_AST_v2`**")]:
        ms = res_test46["methods"][m]
        md_lines.append(
            f"| {lbl} | **`{100*ms['secondary_file_recall_at3']:.2f}%`** | **`{100*ms['secondary_file_recall_at5']:.2f}%`** | "
            f"`{ms['task_any_hit_at3']}` ({100*ms['task_any_hit_rate_at3']:.1f}%) | `{ms['task_full_coverage_at3']}` | `{ms['task_full_coverage_at5']}` | "
            f"`{100*ms['layer2_dep_edge_recall_at3']:.2f}%` | `{100*ms['layer2_dep_edge_precision_at3']:.2f}%` |"
        )
    mc_t_v1 = res_test46["mcnemar_v2_vs_v1_any_at3"]
    mc_t_lx = res_test46["mcnemar_v2_vs_lexical_any_at3"]
    md_lines += [
        f"- **盲测 `Clean-46` 配对 McNemar (`Any@3`)**：`AST v2 vs Lexical` = `{mc_t_lx['n10_a_only']}:{mc_t_lx['n01_b_only']}` (`Δ={mc_t_lx['delta_pp']:+.2f} pp`, **`p={mc_t_lx['p_value']:.6f}`**)；`AST v2 vs AST v1` = `{mc_t_v1['n10_a_only']}:{mc_t_v1['n01_b_only']}` (`Δ={mc_t_v1['delta_pp']:+.2f} pp`, **`p={mc_t_v1['p_value']:.6f}`**)。",
        "",
        "## 二、Dev 开发集 `MultiFile-Local-33`（`N=33`）与 83 题全量汇总",
        "",
        "| 数据集 | `Lexical Recall@3` | `AST v1 Recall@3` | **`AST v2 Recall@3`** | `AST v1 Recall@5` | **`AST v2 Recall@5`** | `v2 vs v1 (Any@3)` McNemar |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| `DEV Local-33` (`N=33`) | `{100*res_dev33['methods']['lexical']['secondary_file_recall_at3']:.2f}%` | `{100*res_dev33['methods']['ast_v1']['secondary_file_recall_at3']:.2f}%` | **`{100*dev_r3:.2f}%`** | `{100*res_dev33['methods']['ast_v1']['secondary_file_recall_at5']:.2f}%` | **`{100*res_dev33['methods']['ast_v2']['secondary_file_recall_at5']:.2f}%`** | `{res_dev33['mcnemar_v2_vs_v1_any_at3']['n10_a_only']}:{res_dev33['mcnemar_v2_vs_v1_any_at3']['n01_b_only']}` (`p={res_dev33['mcnemar_v2_vs_v1_any_at3']['p_value']:.5f}`) |",
        f"| `BLIND TEST Clean-46` (`N=46`) | `{100*res_test46['methods']['lexical']['secondary_file_recall_at3']:.2f}%` | `{100*test_r3_v1:.2f}%` | **`{100*test_r3:.2f}%`** | `{100*res_test46['methods']['ast_v1']['secondary_file_recall_at5']:.2f}%` | **`{100*test_r5:.2f}%`** | `{mc_t_v1['n10_a_only']}:{mc_t_v1['n01_b_only']}` (`p={mc_t_v1['p_value']:.5f}`) |",
        f"| `Combined All-83` (`N=83`) | `{100*all_83_summary['lexical']['secondary_file_recall_at3']:.2f}%` | `{100*all_83_summary['ast_v1']['secondary_file_recall_at3']:.2f}%` | **`{100*all_83_summary['ast_v2']['secondary_file_recall_at3']:.2f}%`** | `{100*all_83_summary['ast_v1']['secondary_file_recall_at5']:.2f}%` | **`{100*all_83_summary['ast_v2']['secondary_file_recall_at5']:.2f}%`** | `{g2_audit['mcnemar_83_v2_vs_v1_any3']['n10_a_only']}:{g2_audit['mcnemar_83_v2_vs_v1_any3']['n01_b_only']}` (`p={g2_audit['mcnemar_83_v2_vs_v1_any3']['p_value']:.6f}`) |",
        "",
        f"## 三、G2 离线达标审计结论：**`{g2_audit['status']}`**",
    ]
    md_path = DOCS_RESULT_DIR / "PHASE2A_MULTIFILE_AST_V2_REPORT.md"
    md_path.write_text("\n".join(md_lines) + "\n")

    sha_lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted([prov_path, full_path, g2_path, md_path])]
    (DOCS_RESULT_DIR / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n")

    print("\n=== PHASE 2A SUMMARY ===")
    print(f"  DEV Local-33  : Lex R@3={100*res_dev33['methods']['lexical']['secondary_file_recall_at3']:.2f}% -> v1={100*res_dev33['methods']['ast_v1']['secondary_file_recall_at3']:.2f}% -> v2={100*dev_r3:.2f}% (R@5={100*res_dev33['methods']['ast_v2']['secondary_file_recall_at5']:.2f}%)")
    print(f"  TEST Clean-46 : Lex R@3={100*res_test46['methods']['lexical']['secondary_file_recall_at3']:.2f}% -> v1={100*test_r3_v1:.2f}% -> v2={100*test_r3:.2f}% (R@5={100*test_r5:.2f}%) | v2 vs v1 McNemar p={mc_t_v1['p_value']:.6f}")
    print(f"  COMBINED 83   : Lex R@3={100*all_83_summary['lexical']['secondary_file_recall_at3']:.2f}% -> v1={100*all_83_summary['ast_v1']['secondary_file_recall_at3']:.2f}% -> v2={100*all_83_summary['ast_v2']['secondary_file_recall_at3']:.2f}% (R@5={100*all_83_summary['ast_v2']['secondary_file_recall_at5']:.2f}%) | v2 vs v1 p={g2_audit['mcnemar_83_v2_vs_v1_any3']['p_value']:.6f}")
    print(f"  G2 AUDIT      : {g2_audit['status']}")


if __name__ == "__main__":
    main()
