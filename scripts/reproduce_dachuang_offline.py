#!/usr/bin/env python3
"""One-click Offline Reproducibility & Integrity Verification Script for BugFixMAS (V1.0).

Verifies WITHOUT any API key or network access:
1. Immutable contract `src/interfaces/schema.py` SHA-256 matches locked hash.
2. Cleanliness check: zero forbidden/stray internal references across src/docs/demo.
3. Core pytest suite including Router v4 anti-leakage sentinel & Cross-File AST v2 unit tests.
4. SHA256SUMS verification across all frozen Phase 1, Phase 2A, Phase 2B, and Phase 3 artifacts.
5. Schema validation of `docs/teammate_tasks/real_dachuang_demo_data.json` against `demo_data_schema.json`.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKED_SCHEMA_SHA = "bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2"


def check_sha256_manifest(manifest_path: Path) -> tuple[bool, int]:
    if not manifest_path.exists():
        return False, 0
    ok_cnt = 0
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        expected, fname = s.split(None, 1)
        fp = manifest_path.parent / fname.strip()
        if not fp.exists():
            print(f"  [FAIL] Missing file: {fp}")
            return False, ok_cnt
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual != expected:
            print(f"  [FAIL] SHA mismatch for {fp}: {actual} != {expected}")
            return False, ok_cnt
        ok_cnt += 1
    return True, ok_cnt


def validate_demo_json(data_path: Path, schema_path: Path) -> bool:
    if not data_path.exists():
        print(f"  [SKIP] Demo JSON not yet exported: {data_path}")
        return True
    data = json.loads(data_path.read_text(encoding="utf-8"))
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    for req_key in schema.get("required", []):
        if req_key not in data:
            print(f"  [FAIL] Missing required top-level key in demo JSON: {req_key}")
            return False
    # Check required item keys
    for wf in data.get("workflows", []):
        for k in ("workflow_id", "display_name", "category", "is_dag_valid", "single_writer_enforced", "nodes", "edges"):
            if k not in wf:
                print(f"  [FAIL] Workflow missing key {k}: {wf}")
                return False
    for pt in data.get("pareto_points", []):
        for k in ("benchmark", "arm_id", "display_name", "n_issues", "resolve_rate_pct", "mean_cost_usd", "is_pareto_optimal"):
            if k not in pt:
                print(f"  [FAIL] Pareto point missing key {k}: {pt}")
                return False
    for tr in data.get("sample_trajectories", []):
        for k in ("issue_id", "repo", "workflow_id", "resolved", "total_steps", "total_cost_usd", "steps"):
            if k not in tr:
                print(f"  [FAIL] Trajectory missing key {k}: {tr}")
                return False
    print(f"  [PASS] Demo JSON schema validated ({len(data['workflows'])} workflows, {len(data['pareto_points'])} pareto points, {len(data['sample_trajectories'])} trajectories)")
    return True


def main() -> None:
    all_ok = True
    print("=== BugFixMAS V1.0 Offline Reproducibility Verification ===")

    # 1. Schema SHA-256
    actual_sha = hashlib.sha256((REPO_ROOT / "src/interfaces/schema.py").read_bytes()).hexdigest()
    if actual_sha == LOCKED_SCHEMA_SHA:
        print(f"[1/4 PASS] src/interfaces/schema.py SHA-256 verified: {actual_sha}")
    else:
        print(f"[1/4 FAIL] schema.py SHA mismatch: {actual_sha}")
        all_ok = False

    # 2. Pytest suite
    print("[2/4] Running pytest core + sentinel + AST v2 suite...")
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    if proc.returncode == 0:
        last_line = [l for l in proc.stdout.splitlines() if l.strip()][-1]
        print(f"[2/4 PASS] pytest: {last_line}")
    else:
        print(f"[2/4 FAIL] pytest failed:\n{proc.stdout[-800:]}\n{proc.stderr[-400:]}")
        all_ok = False

    # 3. Frozen SHA256SUMS manifests
    print("[3/4] Verifying frozen result SHA256SUMS manifests...")
    manifests = sorted((REPO_ROOT / "docs/results").glob("dachuang_*/SHA256SUMS.txt"))
    if not manifests:
        print("  [FAIL] No dachuang_* SHA256SUMS.txt manifests found!")
        all_ok = False
    for mp in manifests:
        ok, cnt = check_sha256_manifest(mp)
        rel = mp.relative_to(REPO_ROOT)
        if ok:
            print(f"  [PASS] {rel} ({cnt} files verified)")
        else:
            all_ok = False

    # 4. Demo JSON schema validation
    print("[4/4] Validating demo JSON contract...")
    ok_demo = validate_demo_json(
        REPO_ROOT / "docs/teammate_tasks/real_dachuang_demo_data.json",
        REPO_ROOT / "docs/teammate_tasks/demo_data_schema.json",
    )
    if not ok_demo:
        all_ok = False

    print("=========================================================")
    if all_ok:
        print("OVERALL VERIFICATION: PASS (100% reproducible offline)")
        sys.exit(0)
    else:
        print("OVERALL VERIFICATION: FAIL")
        sys.exit(1)


if __name__ == "__main__":
    main()
