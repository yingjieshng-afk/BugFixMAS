# DaChuang V1.2 Sanitized Experiment Archive

This directory contains the sanitized, reproducible experiment artifacts for **BugFixMAS DaChuang V1.2**:
- `phase1_loro/`: Clean-255 12-repo LORO main results & zero-leakage features (`phase1_loro_main_results.json`)
- `phase2a_multifile_ast/`: 83-task multi-file AST v2 + pre-bug co-change offline audit
- `phase2b_multifile_2x2/`: Locked N=30 official Docker 2x2 paired ablation checkpoints, patches, ledgers, and per-task Docker `report.json`
- `phase2c_cache_aware_cap/`: Post-hoc cache-aware billing cap (`$0.015 billed`) validation
- `phase3c_independent_3repeat/`: Independent external 20-task x 3-repeat validation
- `r2_regrade_audit/`: R2 official Docker independent re-grading verification
- `v2_pilot_hetero_rescue/`, `tier2_pilot_a2_thinking/`, `tier2_pilot_c1_closed_loop/`: Low-cost V2.0 feasibility pilot runs & billing ledgers

Notes:
- Verbose raw pytest stdout (`test_output.txt` / `run_instance.log`), credentials, virtualenvs, and Docker images are intentionally excluded.
- All local filesystem paths have been sanitized (`<REPO_ROOT>`, `<HOME>`).
