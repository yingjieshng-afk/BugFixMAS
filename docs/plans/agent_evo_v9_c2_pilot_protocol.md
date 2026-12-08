# Agent Evolution v9 Gate 1 Pilot Pre-Execution Locked Protocol (`v9-P1-FROZEN`, Mode S)

> **Astra Conditional Design Sign-Off (2026-12-08, `handoff/inbox/ASTRA_REVIEW_20261208_V9_C2_DESIGN.md`)**:
> Distinct C2 feasibility pilot (**1B, 3-arm pilot in Mode S**: `8 Train / 20 Qualification / 16 Fresh Blind = 44` unique `sympy` commits; arms: `RESET`, `EVOLVED_C2`, `STATIC_C2`). A pass funds a larger replication, NOT efficacy proof.

## 1. Data Sign-Off, Escrow Preservation & Gate 0 (Spec Audit v2)
- **Escrow Preservation**: All `16` untouched Blind commits from `v8-P1-FROZEN` remain **100% sealed in escrow** (`docs/results/agent_evo_v8/BLIND16_ESCROW_LEDGER.json`) and are excluded blindly via manifest hashing without inspecting any Blind-16 ID or content. All `28` retired v8 commits + all prior `Dev-99`, `Confirm-196`, `v5`, `v5.1`, `v6`, `v6.1`, `v7 Pilot`, `v7 Confirmatory` commits/PRs/subjects are excluded.
- **Spec Audit v2 (Strictly Blinded to `gold_patch` & `test_patch`)**:
  - Inherits all v6–v8 zero-leakage and observable-behavior checks.
  - Rejects unresolvable git-history meta-references (`previous/last/earlier/prior/recent/above commit|PR`).
  - Requires at least one concrete code/domain anchor token in Turn-0 text (CamelCase, `snake_case`, `func()`, dotted symbol, backticked identifier, or explicit symbolic/operator syntax).
  - Exact Spec Audit v2 rejection rate and reason counts are logged and reported in the Gate 0 manifest.
- **Pool Invariants**: `44` fresh `sympy` commits partitioned deterministically BEFORE execution into `8 Train / 20 Qualification / 16 Fresh Blind`, `100%` cross-split production-file disjointness (`Train ∩ Qual == Train ∩ Blind == Qual ∩ Blind == ∅`), zero file renames (`=>`), `max_tasks_per_file <= 3`, `f2p_precheck_repeats = 2`, `reject_flaky_comment_hints = True`, `2x` base P2P regression profiling.
- **Balanced Slot Orders**: All `3! = 6` permutations of `(reset, evolved_c2, static_c2)` preassigned as evenly as possible across Qualification (`20`) and Blind (`16`).

## 2. Three Symmetric Harness Hygiene Fixes (Identical Across All 3 Arms)
1. **Symmetric single-layer identical-wrapper unwrap**: Unwraps at most one identical `{"name": X, "args": {"name": X, "args": {...}}}` envelope across all arms, logged explicitly in `emissions`.
2. **Symmetric `PYTHONWARNINGS=ignore::SyntaxWarning`** in `base_env` across all arms.
3. **Pinned execution**: `deepseek-v4.1-flash`, `temperature = 0.0`, identical truncation limits, identical billing schedule, fresh worktree snapshot & clean context per arm.

## 3. Equal-Substrate Mode S Confined Diagnostic Runtime
- **Hard Per-Episode Caps (Identical Across All 3 Arms)**:
  - `max_steps = 20`: every attempted `diag_*` call costs **1 of 20 steps** (including errors/timeouts).
  - `max_sandbox_execs = 12` (`run_python` + `run_pytest`, unchanged across all 3 arms).
  - `max_diag_execs = 12` (separate static diagnostic attempt cap in `EVOLVED_C2` and `STATIC_C2`; `0` in `RESET`; zero nested tool calls).
  - `max_wall_s = 180.0`, `max_usd_per_task = $0.035` (all billed episode tokens including repeated tool schemas and observations charged).
- **Tool Limits & Real Confinement (Identical for `EVOLVED_C2` and `STATIC_C2`)**:
  - `1..3` tools (`diag_<snake_case>`, `name <= 48 B`, `description <= 240 B`, `params_desc <= 240 B`, `code <= 4,096 B` and `<= 120` lines).
  - Executed in a fresh OS read-only snapshot (`chmod -R a-w`, `.git` stripped, sanitized `env`, isolated `HOME`) with worker-verified root-jail confinement blocking any path outside `repo_root` (`../`, `/etc/passwd`, symlinks, `.git`), `RLIMIT_CPU = 10s`, `RLIMIT_AS = 1024 MB`, `RLIMIT_FSIZE = 0`, `MAX_SCAN_FILES = 600`, `MAX_READ_BYTES = 5 MB`, `MAX_OUTPUT_BYTES = 3,500 B`.
  - Schema-valid deterministic dict output: `{"ok": bool, "kind": str, "summary": str, "items": list[dict]}`.
- **Pre-Locked `STATIC_C2` Reference (Frozen Before Train Feedback)**:
  1. `diag_file_outline` (explicit `"syntactic_bases"`),
  2. `diag_symbol_graph` (explicit `"definition"`, `"syntactic_override"`, `"possible_call_site"`),
  3. `diag_find_test_examples` (matching `test_*.py` functions and compact call/assertion snippets).

## 4. Stage 1 Offline Synthesis & Fixture-Perturbation Self-Test Gate
- Run `RESET` on `N_train = 8` -> pre-seal -> offline grade -> build strictly typed, zero-free-text `V9TypedTrainTelemetry`.
- Offline paid authoring turn (`max 1 initial + 1 bounded repair on validation/self-test failure`, cost reported separately from marginal episode cost): author `1..3` reusable Python diagnostic tools.
- Every tool must pass AST security, anti-leakage, AND **deterministic fixture-perturbation self-test** on synthetic `/tmp` repos (`toy_pkg` vs line-shifted/renamed `toy_pkg_mut`: determinism, real verified file/line match on `toy_pkg`, perturbed line/symbol sensitivity on `toy_pkg_mut`, clean negative check).
- **No manual subset selection**; zero admissible tools -> **`SYNTHESIS_STOP`** (zero Qual/Blind spend).
- Freeze single `EVOLVED_C2` toolset, `STATIC_C2`, prompts, fixtures, and hashes BEFORE any Qualification run.

## 5. Locked Gate 1 Decision Table (EVOLVED_C2 vs RESET; Independent Blocks, No Pooling)

| Mandatory Condition (`EVOLVED_C2` vs `RESET`) | Qualification (`N = 20`) | Fresh Blind (`N = 16`) |
|---|---:|---:|
| Valid paired block (`0` harness, replay, isolation, cap, or grading faults) | Required | Required |
| Successful diagnostic uptake (distinct tasks with `>= 1` schema-valid repo-grounded result) | `>= 6` tasks | `>= 5` tasks |
| Paired clean gain `W - L` | `>= 2` | `>= 2` |
| Evolved-only base-broken tasks | `0` | `0` |
| Net base-broken tasks (`evolved - reset`) | `<= 0` | `<= 0` |
| Aggregate evolved episode USD / aggregate RESET episode USD | `<= 1.15` | `<= 1.15` |

- Valid Qual miss -> **`QUALIFICATION_STOP`** (Fresh Blind `16` remains 100% sealed).
- Valid Qual pass -> run all 3 frozen arms once on Fresh Blind `16`. Valid Blind miss -> **`GATE1_STOP`**.
- Pass BOTH blocks independently -> **`GO_TO_REPLICATION`**.
- `STATIC_C2` **never admits, rescues, or vetoes** `EVOLVED_C2`; `STATIC vs RESET` and `EVOLVED vs STATIC` paired results, `3x3` transition tables (`zero_edit`, `edited_not_clean`, `clean`), and mechanism traces (`returned_location -> edit`, `returned_test -> pytest`) are reported on every opened block.
