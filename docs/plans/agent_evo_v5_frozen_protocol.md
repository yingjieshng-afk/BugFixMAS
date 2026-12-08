# Agent Evolution v5 Frozen Protocol: Compositional Edit-and-Verify Tool Authoring on Held-Out Real Bug Fixes

**Date**: 2026-12-06  
**Status**: Pre-Registered Paired Feasibility Checkpoint (Approved Conditionally by Astra; All Parity & Isolation Conditions Implemented Before Gate 1)  
**Primary Model**: `deepseek-v4.1-flash` (`Qwen3-8B` alias, DashScope `OPENAI_API_KEY`, `temperature=0.2`)

---

## 1. Research Question & Scope Boundary

This checkpoint tests:
> *Does offering a frozen, Dev-authored compositional edit-and-verify macro library improve Verified Repair on held-out real sandboxed bug fixes over primitive-only interaction under identical deployment caps?*

Explicit interpretive boundary (per Astra audit):
- A two-arm comparison (`Arm A: Fixed Equal-Parity Primitives` vs `Arm B: Identical Primitives + Frozen Dev-Authored Macros`) evaluates the deployed Dev-authored macro library against primitive-only repair; separating *learning* compositions from *offering fixed hand-crafted macros* requires an additional fixed-library comparator in a follow-up scale-up.
- Gate 0 unit tests establish **zero observed validator errors on the frozen qualification suite**, not population false-accept/reject rates.

---

## 2. Single StageInterpreter & 100% Primitive Parity

Both `Arm A` and `Arm B` execute through ONE shared `StageInterpreter` (`src/agent_evo_v5/dsl.py`):
- **11 Identical Base Primitives in Both Arms**: `search_code`, `find_symbol_refs`, `read_file`, `edit_file`, `run_python`, `run_pytest`, `get_diff`, `save_checkpoint` (host-side pre-call byte snapshot of modified production files, preserving prior valid edits), `restore_checkpoint` (atomic pre-call restore preserving prior edits), `ast_check` (pure static `ast.parse`, zero import execution), and `finish`.
- **7 Compositional DSL Stages (`2–6` distinct stages, strict causal order)**: `snapshot_worktree`, `apply_edit`, `ast_check_edited_files`, `run_repro_probe`, `run_focused_pytest`, `rollback_on_fail`, `inspect_diff` — every stage delegates 1:1 to the exact same elementary interpreter method available directly in `Arm A`.
- **Enforcement Below the DSL**: Every `run_python`/`run_repro_probe` and `run_pytest`/`run_focused_pytest` executes inside a fresh disposable `shutil.copytree` worktree copy (`.git` excluded, credential env vars stripped, deleted in `finally:`) with ZERO write-back to `wt_dir`, ZERO hidden grader assets, and ZERO access to host checkpoints/counters.
- **Dispatch-Time Metering & Mid-Transaction Budget Policy**:
  - `max_steps = 18` LLM calls; `max_sandbox_execs = 12` (metered **AT DISPATCH**, counting failures and timeouts); `max_wall_s = 120.0s` (remaining deadline clipped into every subprocess timeout); `max_usd_cap = $0.030` (actual billed USD including schema & observation tokens).
  - If sandbox/wall budget expires mid-macro before verification finishes and `rollback_on_fail` is declared, the interpreter atomically restores the pre-call checkpoint (`BUDGET_EXPIRED_ROLLED_BACK`).
- **Strict Host Canonicalization**: Macro names (`v5_macro_1..3`), descriptions, parameter schemas, and diagnostics are generated deterministically from the validated `stages` list ONLY — author free text, examples, and task constants are discarded.

---

## 3. Stratified Split & Pre-Registered Operational Decision Table

- **Source Pool**: Strictly untouched `Confirm-196` real sandboxed tasks (`102` tasks with `0` prior Stage 4 LLM runs: `61` Non-Challenge, `41` Challenge).
- **Gate 1 Dev (`N_dev = 6`)**: Stratified across all `3` repos & both difficulty strata (`1` astropy NC, `1` sqlfluff NC, `1` sqlfluff Chal, `2` sympy NC, `1` sympy Chal). Binary sandbox pass/fail feedback ONLY (zero hidden test source or gold patch shown). Bounded immutable registry (`<= 3` slots, `<= 6` submissions), frozen before touching Holdout.
- **Gate 2 Holdout (`N_holdout = 20`, `40` runs)**: Strictly disjoint from Dev on `task_id`, `fix_commit`, AND `(repo, target_relpath)` family keys. Proportional **`12` Non-Challenge + `8` Challenge** (`60%/40%`) allocated across `(repo × stratum)` by documented constrained Hamilton rounding (`seed = 20261206`). Balanced randomized order (`10 AB / 10 BA`), completely reset worktree/conversation/controller per run, production diffs cryptographically SHA-256 sealed BEFORE hidden F2P+P2P sandbox grading on fresh base checkouts.
- **Ordered Operational Decision Table** (all 20 pairs retained in primary analysis; `w = B-only verified repairs`, `l = A-only verified repairs`, two-sided exact McNemar `p` & Newcombe paired 95% CI):
  1. `admitted_tools == 0` -> `UNTESTED_ZERO_TOOLS` (preserve Holdout)
  2. Incomplete `100% N/N` emission audit, harness crash, leakage, grading failure, or cap overrun -> `INVALID_CHECKPOINT`
  3. `< 4/20` Arm B tasks dispatching an admitted macro -> `STOP_LOW_ADOPTION`
  4. `w - l >= 2` AND `0` B-only newly broken base-test tasks -> `GO_SCALEUP`
  5. `w - l <= 0` -> `STOP_NO_GAIN`
  6. Otherwise -> `INCONCLUSIVE_CHECKPOINT`
