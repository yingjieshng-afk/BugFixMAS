# Agent Evolution v4 Pre-Registered Frozen Protocol (`agent_evo_v4_0_DISCOVERY_RELIABILITY_FROZEN`)

**Date**: 2026-12-06  
**Authorization**: Designed and locked directly per Astra (`gpt-6.2-astra`) protocol audit [`ASTRA_REVIEW_20261206_V4_DESIGN.md`](../../handoff/inbox/ASTRA_REVIEW_20261206_V4_DESIGN.md).  
**Model**: `deepseek-v4.1-flash` (`Qwen3-8B` alias, 100% DashScope API; frozen price `$0.14 / 1M` input, `$0.28 / 1M` output).

---

## 1. Scientific Estimand & Two-Arm Comparison

This study evaluates the **complete `Policy B` package** (reserved reflection allowance + compact reflection handoff + family-label-free, correctness-feedback-aware observable-cost trigger + fast-path exit on clean AST `PASS`) against **`Policy A`** (frozen v3.1 online evolution baseline) under **strictly equal hard entitlements**:

- **Hard Per-Task Cap (Both Arms)**: `16,000` gross (`input + output`) tokens, `32` LLM calls, `60.0s` CPU.
- **Hard Per-Run Lifecycle Cap (Both Arms)**: `N_tasks × 16,000` tokens, `N_tasks × 32` calls, `USD <= (N_tasks × 16,000 × 0.28) / 1e6` (`42` tasks = `672k` tokens in Pilot; `54` tasks = `864k` tokens in Confirmatory). If ever hit, remaining scheduled tasks are scored `0` and never dropped.
- **Immutable Registry Caps (Both Arms)**: `<= 6` admitted slots, `<= 12` submissions; zero replacement after admission; identical Tier 1 + Tier 2 validator and host-canonicalized tool descriptions.
- **Symmetric Decoder & 100% N/N Audit (Both Arms)**: `parse_tool_call_audited` schema-aware single-unwrap decoder + `100%` raw emission logging reconciled offline by independent reference contract decoder.
- **Identical Frozen Blind Solver (Both Arms)**: `run_ast_solver_v31` at fixed temperature `0.15`, ZERO notes access, ZERO policy flags (only the frozen discovered tool registries differ).

### Exact `Policy B` Transition Table (Active ONLY While `slots_remaining > 0 and submissions_remaining > 0`)

| State / Event | Transition & Accounting |
|---|---|
| `not proposal_eligible` (`slots == 0` or `subs == 0`, rechecked after every registry mutation incl. mid-task) | **Reverts 100% to frozen `Policy A` behavior** (`16,000` / `32` solve allowance, passive up-to-2-turn post-feedback). |
| `proposal_eligible` solving preflight | Checks whether next admissible solve call fits within `(12,800` tokens, `31` calls`)` AND `cpu_s < 60s` AND lifecycle cap. |
| CPU cap (`>=60s`) or lifecycle cap hit | Terminates immediately (`ABORTED_HARD_OR_CPU_CAP` / `ABORTED_LIFECYCLE_CAP`); reserve NEVER creates CPU or overrides lifecycle cap. |
| Solve sub-cap not fitting (`< MIN_ACTION_OUT_TOKENS` or `calls == 31`) | Transitions to `outcome = "SOLVE_SUBCAP"` (`submitted=False, em_correct=False`), keeping `>= 3,200` tokens & `>= 1` call strictly inside `16,000 / 32`. |
| Valid `submit_ast_answer` on final fitting solve call (incl. call 31) | Submission takes precedence, scores normally (`PASS` or `FAIL`), rechecks `proposal_eligible`, then proceeds to Phase 2 trigger check. |
| Phase 2 Observable Trigger Bitmask (logged on EVERY Dev task) | `bit_solve_exhausted`: `outcome == "SOLVE_SUBCAP"`; `bit_fail`: `outcome == "FAIL"`; `bit_repeated_text`: `text_search_ops >= 2` (fires even on `PASS`!); `bit_text_without_ast`: `text_search_ops >= 1 and ast_nonempty_calls == 0`. `text_search_ops` counts host actions `{list_files, grep_text, read_file, read_output_page}` incl. errors & pagination. |
| `proposal_eligible` AND `trigger_fired` | Builds bounded compact reflection prompt (`<= 2,100` est tokens via deterministic truncation preserving mandatory fields; ZERO oracle outputs / family IDs / fixture traces / privileged bindings). Executes AT MOST **1** reflection call clamped to `<= 1,000` completion tokens inside the SAME `16,000` hard cap (`HardBudgetMeter`). Malformed/rejected proposals are NOT retried for free. |
| `proposal_eligible` AND `not trigger_fired` (clean AST `PASS`) | **Fast-path `CLEAN_SKIP`**: exits task immediately with `0` post-feedback calls and **NO implicit notes write**. |

---

## 2. Six Frozen Canonical Families (`Q1..Q6a`) & Coverage Adjudicator

All 6 families live strictly inside the already-frozen restricted AST DSL (zero new DSL operators):
1. `Q1` (`sync_defs_by_name`): `FunctionDef`, `name_eq` -> `List<Loc>`
2. `Q2` (`direct_subclasses`): `ClassDef`, `has_base` -> `List<Record>(name, loc)`
3. `Q3` (`decorated_sync_methods`): `SyncMethodDef`, `has_decorator` -> `List<Record>(name, owner, loc)`
4. `Q4` (`class_methods_by_owner`): `MethodDef`, `owner_eq` -> `List<Record>(name, loc)`
5. `Q5` (`methods_by_name_owners`): `MethodDef`, `name_eq` -> `List<Record>(owner, loc)`
6. `Q6a` (`imports_by_name`): `Import`, `name_eq` -> `List<Loc>`
   - **Frozen `Q6a` Semantics**: `import a.b [as c]` -> `"a.b"` (ignores local `as` alias); `from mod import sym [as s]` -> `"mod.sym"` (when `module` non-empty) or `"sym"` (when `module` empty), ignoring `as` alias; multi-name statements emit one entry per imported name at the statement's `[rel_path, line_1based, char_col_0based]` location; `distinct | sort`. (`Q6b` is predeclared ONLY as offline fallback if `Q6a` fails Gate 0 semantic alignment.)

**Frozen Coverage Adjudicator**: Sealed synthetic distinguishing fixtures (`Q1` vs `Q4` vs `Q5`, plus positive + near-miss `Q6a` cases; non-empty expected answers for every family). A *single* admitted tool covers family `f` iff its declared public signature has exact `(Path, Name)` params and it passes ALL positive and near-miss fixtures of `f` unmodified (zero evaluator predicates, zero post-filtering, zero per-fixture tool switching).

---

## 3. Repository Allocation (`26` Untouched Repos, `94` Unique Deduped Scopes), Schedules & Power

Zero overlap with `v2`, `v3.0`, or `v3.1`; zero repo/scope/normalized-file-hash overlap across Pilot Dev, Pilot Blind, Confirmatory Dev, and Confirmatory Blind:
- **Pilot Dev (`K_pilot = 4` pairs × `3` distinct-repo scopes = `12` scopes, `18` Dev tasks/run)**: `dateutil(2), llvmlite(2), imageio(2), curl_cffi(2), shapely(2), wheel(2)`.
- **Pilot Blind (`4` scopes = `24` Blind tasks/run)**: `tqdm(2), joblib(2)`.
- **Confirmatory Dev (`K = 24` pairs × `3` distinct-repo scopes = `72` unique scopes, ZERO Dev-scope reuse across pairs, `18` Dev tasks/run)**: `torch(7), sklearn(6), pandas(6), ultralytics(6), polars(6), numba(6), narwhals(6), scipy(6), triton(6), fontTools(6), hbutils(6), onnxruntime(5)`.
- **Confirmatory Blind (`6` completely disjoint repos × `1` scope = `6` Blind scopes, `36` Blind tasks/run)**: `matplotlib(1), huggingface_hub(1), skimage(1), networkx(1), bs4(1), mpmath(1)`.
- **Latin-Balanced Schedules & Randomized A/B Order**: Block 1 of every Dev schedule is Latin-square balanced across the 24 confirmatory pairs (each family `Q1..Q6a` appears in positions `1..6` exactly `4` times each); within each pair, `Policy A` and `Policy B` share exact scopes, task order, and temperature, with balanced randomized `ab_order` (`12 AB / 12 BA` in Gate 2; `2 AB / 2 BA` in Gate 1).

### Exact Unconditional Power Grid (`K = 24`, Directional `b > c` & Two-Sided Exact McNemar `p < 0.05`)
- `(p+ = 0.30, p- = 0.00)` -> `77.1%`; `(0.35, 0.00)` -> **`89.6%`**; `(0.40, 0.00)` -> **`96.0%`**; `(0.45, 0.05)` -> **`79.9%`**; `(0.50, 0.05)` -> **`87.3%`**.

### Small-`K` (`K = 24`) Guardrail Interval Calibration
Pre-registered paired Student-t (`df = 23`, one-sided 95% `t = 1.71387`) checked via 2,000-trial skewed discrete mixture simulation (`0.964` / `0.933` for right/left-skew Blind EM; `0.967` / `0.921` for left/right-skew token ratio margin — consistently outperforming percentile bootstrap across all four regimes).

---

## 4. Gates & Locked Decision Hierarchy

- **Gate 0 (Offline Qualification)**: `564/564` runtime-vs-oracle alignment, adjudicator `6/6` + all `5/6` LOO checks, zero overlap, unit/integration tests pass.
- **Gate 1 (Mechanics-Only Pilot, `K_pilot = 4` dedicated pairs; NEVER enters Gate 2)**: Require `0` cap overruns, `0` state leaks, `0` unauthorized reflection prompt fields, `0` meter discrepancies, `0` decoder disagreements (`N/N`), `0` host crashes, `100%` trigger/skip replay agreement; verify live paths (or scripted integration coverage); **do NOT gate on pilot discovery rate or favorable trend**. Pause and submit anonymized Gate 1 Mechanics Audit to Astra before Gate 2.
- **Gate 2 (Single Locked Confirmatory Analysis, `K = 24`, Sealed Before Unblinding)**:
  1. **Validity**: 100% pairs accounted for, hard caps obeyed, `N/N` emission audit (`0` discrepancies, `0` crashes).
  2. **Primary Discovery Superiority**: Positive `mean(D_B - D_A) > 0` AND two-sided exact McNemar `p < 0.05`; report `(n11, n10, n01, n00)` + Newcombe (1998, Method 10) matched-pair score 95% CI.
  3. **Operational Acceptance Guardrails**:
     - Unconditional Blind EM NI: paired Student-t one-sided 95% lower bound for `mean(EM_B - EM_A) > -5.0 pp`;
     - Lifecycle token ratio NI: paired Student-t one-sided 95% upper bound for `mean(T_B - 1.05 * T_A) < 0` (plus separate Dev/Blind tokens, calls, and priced USD).
  4. **Verdicts**: `OPERATIONAL_ACCEPTANCE` | `DISCOVERY_SUPERIORITY_DEPLOYMENT_NOT_ESTABLISHED` | `INCONCLUSIVE_PRIMARY` (never equivalence) | `INVALID_INTEGRITY_FAILURE`.
