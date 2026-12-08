# Agent Evolution v8 Gate 1 Pilot Pre-Execution Locked Protocol (`v8-P1-FROZEN`)

> **Astra Conditional Sign-Off (2026-12-07)**: Feasibility pilot for a **book-selection policy** (`P1: 1 lineage, 8 Train / 20 Qualification / 16 Blind = 44 fresh unique sympy tasks`). A passing pilot earns a fresh Gate 2 confirmatory experiment, NOT adoption.

## 1. Gate 0 Pool & Anti-Leakage Invariants (Locked Before Any LLM Execution)
- **Total Pool**: `44` fresh unique `sympy` commits partitioned deterministically BEFORE execution into **`8 Train / 20 Qualification / 16 Blind`**.
- **Zero Overlap**: Excludes ALL prior `Dev-99`, `Confirm-196`, `v5`, `v5.1`, `v6`, `v6.1`, `v7 Pilot`, AND `v7 Confirmatory` commits/PRs/subjects (zero v7 forensic tasks anywhere!).
- **Strict Cross-Split File-Disjointness**: `max_tasks_per_file <= 3`, zero file renames (`=>` rejected), deterministic connected-component packing guaranteeing 100% file-disjointness across ALL touched production files (`target_relpath` + `extra_relpaths`) between Train, Qualification, and Blind splits (`Train ∩ Qual == Train ∩ Blind == Qual ∩ Blind == ∅`).
- **Anti-Flake Curation**: `f2p_precheck_repeats = 2` (base test must fail deterministically twice), `reject_flaky_comment_hints = True`, plus `2x` deterministic base P2P regression profiling.

## 2. Upgraded Corrective Rule Space (`V8CorrectiveRuleEvaluator`)
- **Catalog**: Exact **7 triggers × 7 distinct action labels**, explicit **16-edge allowlist** (`max 4` rules/playbook, zero duplicate triggers including different `K`).
  - Pruned v7 harm/noise: `AFTER_LARGE_FILE_READ`, `AFTER_FIRST_SEARCH_HIT`, ALL blind `APPLY_FIRST_EDIT` triggers, and `SEARCH_RELATED_TESTS` removed from mixed read/search trigger.
  - Per-rule fire caps: `<= 2` per episode (`1` for one-shot `AFTER_K_READ_OR_SEARCH_NO_EXEC`).
- **Semantic Repro Chain & Anti-Cycling**:
  - `edit_epoch` increments on every successful `edit_file`, invalidating stale post-edit repro/pytest state.
  - State-aware repeat detection uses `(edit_epoch, tool, normalized_args)` so necessary post-edit reruns are NOT flagged as loops.
  - `VERIFY_RECORDED_REPRO_PYTHON`, `AFTER_PYTHON_PASS_POST_EDIT`, and `AFTER_PYTHON_FAIL_POST_EDIT` bind strictly to an observed pre-edit non-infra failing `run_python` repro (suppressed if none exists; `<= 1` repro-result notice per `edit_epoch`; `AFTER_PYTHON_PASS_POST_EDIT -> RUN_PYTEST_NEXT` suppressed if pytest already passed in the same epoch).
  - Every fired notice AND every suppressed opportunity is logged by `edit_epoch` and independently replay-verified (`0` discrepancies required).
- **Independently Scoreable Argument-Aware `+1`**: Checks tool arguments (`path` + line span on `READ_EXACT_LINES_BEFORE_RETRY_EDIT`, recorded-repro symbol overlap on `VERIFY_RECORDED_REPRO_PYTHON`, non-empty `target` on `RUN_PYTEST_NEXT`, `'test'` token on `SEARCH_RELATED_TESTS`).

## 3. Frozen Two-Candidate Nonadaptive Qualification Exam ("入库考试", `N = 20`)
1. **Stage 1 (`N_train = 8`)**: Run `RESET` -> seal -> offline grade -> construct strictly typed zero-free-text `V8TypedTrainEpisodeOutcome` records + joint `(outcome_status x failure_tags)` co-occurrence table -> ONE paid grounded batch consolidation producing frozen `P_raw` (1..4 rules) and an optional train-nominated `P_singleton` (deduplicated if `len(P_raw) == 1`). Hash manifest, code, prompts, and candidates BEFORE any qualification run.
2. **Stage 2 (`N_qual = 20`)**: Run frozen `RESET`, `P_raw`, and (if distinct) `P_singleton` in balanced execution slot order with identical hard caps (`max_steps=20, max_sandbox_execs=12, max_wall_s=180s, max_usd=$0.035`). Apply in strict order:
   - **Rule 1 (Integrity first)**: Any split leak, grader failure, missing pair, or emission/cap/replay/suppressed mismatch -> `INVALID_MECHANICS` (zero selection).
   - **Rule 2 (Eligibility)**: `W - L >= 2` (paired `clean_resolved` wins minus losses vs `RESET`), `net_base_broken <= 0`, **Pilot safety veto `cand_only_base_broken == 0`**, and `aggregate_cand_usd / aggregate_reset_usd <= 1.15` (all tokens including JIT notice tokens included; timeouts counted as outcomes).
   - **Rule 3 (Preference)**: Prefer `P_raw` if eligible; use `P_singleton` ONLY if `P_raw` fails AND `P_singleton` qualifies (never maximize observed gain among passers).
   - **Rule 4 (Stop-Loss)**: If neither qualifies (or `P_raw` empty) -> `QUALIFICATION_STOP_NO_ADMITTED_RULE` (`REJECT_FALLBACK_RESET`); **STOP before touching the 16-task Blind Holdout**.

## 4. Blind Holdout Check (`N = 16`) & Exact Gate 1 Go/Stop Table
- Opened ONLY if Stage 2 admitted a non-empty book: 2 balanced arms (`RESET` vs `Admitted`) if `P_raw` was admitted, or 3 balanced arms (`RESET` vs `Admitted` vs `Raw Unqualified`) if `P_singleton` rescued a rejected `P_raw`.
- Open Gate 2 design review (`GO_V8_GATE2_DESIGN_REVIEW`) **ONLY IF ALL 4 PASS**:
  1. **Mechanics**: 100% clean audit across Train, Qualification, and Blind (`0` emission/cap/priority/`+1`/suppressed replay errors) AND `>= 1` admitted-book notice exercised on Blind tasks.
  2. **Qualification**: Non-empty book admitted under the frozen procedure above.
  3. **Blind Benefit**: Admitted vs `RESET` `W - L >= 1` on `16` (and if singleton rescued raw, `admitted_clean >= raw_clean`).
  4. **Blind Safety & Cost**: `0` admitted-only base-broken tasks vs `RESET`, `0` hard cap violations, and `admitted_usd / reset_usd <= 1.15`.
- Any clean failure -> `VALID_NO_GO`; any audit/integrity failure -> `INVALID_MECHANICS` (zero tuning on the same holdout).
