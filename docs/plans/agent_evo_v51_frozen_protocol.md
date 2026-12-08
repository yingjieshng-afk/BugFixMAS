# Agent Evolution v5.1 Frozen Pre-Registration Protocol: N = 150 Paired Replication of Frozen Compositional Edit-and-Verify Macro Library

**Date**: 2026-12-07 (Locked BEFORE first live LLM run)  
**Design Sign-Off**: Astra (`gpt-6.2-astra`) — `handoff/inbox/ASTRA_REVIEW_20261207_V51_DESIGN.md`  
**Primary Model**: `deepseek-v4.1-flash` (`Qwen3-8B` alias, 100% DashScope `OPENAI_API_KEY`, `temperature = 0.2`)  
**Gate 0 Manifest SHA-256**: `44bcec44e8fafd1d0045d1bddb7ebefb69fb39be233ae4b532efb0eaf4c7e5ec`  
**Frozen v5 Registry Digest**: `4f97cad4fac0a2e277143c5d51dadafd01972151da9d4a81aeb7f7900669afac`  
**Schema Integrity SHA-256**: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`

---

## 1. Frozen Estimand & Scope Statement (Locked Pre-Run)

> *"The primary contrast estimates the effect of making this frozen library available to this model under these caps on the locked, miner-eligible task mix (`149/150` sympy, `1/150` sqlfluff), with one run per arm per task. It does not establish an average effect across repositories, models, budgets, or macro libraries."*

- **Byte-for-Byte Frozen Intervention**:
  - `src/agent_evo_v5/dsl.py` (`f869a8c5413db9c0...`) and `src/agent_evo_v5/controller.py` (`220f04faea17c925...`) are 100% unchanged from v5.
  - **Arm A**: 11 equal-parity base primitives (`search_code`, `find_symbol_refs`, `read_file`, `edit_file`, `run_python`, `run_pytest`, `get_diff`, `save_checkpoint`, `restore_checkpoint`, `ast_check`, `finish`).
  - **Arm B**: Identical 11 base primitives + the exact 3 frozen host-canonicalized Dev-authored macros from v5 (`v5_macro_1`, `v5_macro_2`, `v5_macro_3`; zero re-authoring, zero prompt or parameter retuning on v5's 20 tasks).
  - **Identical Caps & Sandboxing**: `max_steps = 18`, `max_sandbox_execs = 12` (metered at dispatch), `max_wall_s = 120.0s`, `max_usd_cap = $0.030`; every python/pytest call runs inside a fresh disposable copy (`.git` excluded, credentials stripped, zero write-back).

---

## 2. Gate 0 Locked Pool, Provenance & Residual Clustering Disclosure

- **Uniform Eligibility Applied Across Both Vintages (Zero Challenge Quotas)**:
  - **E1 (Disjointness & Cleanliness)**: Zero overlap with ALL prior pools (`Dev-99`, all prior Stage 4 runs, v5 Dev-6, v5 Holdout-20) AND 100% within-pool uniqueness on `task_id`, `fix_commit`, `repo#PR`, normalized commit subject (blocking backports/cherry-picks), and **every touched production file** `(repo, relpath)` including multi-file `extra_relpaths`; zero commit file renames (`=>`).
  - **E2 (2× Deterministic Hidden F2P)**: Base + `test_patch` fails (`rc == 1`); base + `test_patch` + `gold_patch` compiles and passes TWICE consecutively (`rc == 0`, `rc == 0`).
  - **E3 (Prespecified Base-Passing Regression Suite)**: Run existing pre-fix test file(s) WITHOUT `test_patch` TWICE on unpatched `base_commit` (`timeout = 35s`); exclude test functions modified by `test_patch`; require `0` flakiness, `>= 1` passing base test, and `0` regressions under `gold_patch`.
- **Realized Pool (`N = 150`, `300` runs)**:
  - Existing Confirm-196 untouched audit: `32/76` strict survivors (`39` prior file-family overlap, `3` within-pool file-family overlap, `2` zero base-passing tests; dates `2026-07-17 .. 2026-11-22`).
  - Chronological refill from `sympy` strictly before cutoff `6c27595df562cfe9d17484f0374673360ce2fe17^` (`417e4c0c1796`, `2026-07-08T11:52:04-06:00`; `9,387` commits scanned, stopping immediately at `N = 150`): `118` freshly mined `sympy` tasks (`2022-03-15 .. 2026-06-29`).
  - **Strata & Blocked AB/BA Assignment (`seed = 20261207`)**:
    - `existing_confirm196__nc`: `20` (`10 AB / 10 BA`)
    - `existing_confirm196__chal`: `12` (`6 AB / 6 BA`)
    - `fresh_mined_sympy__nc`: `73` (`36 AB / 37 BA`)
    - `fresh_mined_sympy__chal`: `45` (`23 AB / 22 BA`)
    - **Total**: `93 NC (62.0%) + 57 Chal (38.0%)`, **`75 AB / 75 BA`**, `149 sympy + 1 sqlfluff`.
- **Residual Clustering Disclosure**: `161` unique production files (`0` shared production files across all 150 tasks and all prior pools) spanning `48` distinct subpackages (largest subpackages: `sympy/physics/mechanics = 13`, `sympy/polys = 12`, `sympy/matrices = 9`). Nominal McNemar inference treats paired tasks as independent; residual subpackage clustering is disclosed as a limitation.

---

## 3. Pre-Registered Amendments vs v5 & Two-Axis Decision Rules

Recorded explicitly as pre-run amendments relative to the v5 checkpoint decision table:
1. **Separate Two Reporting Axes (After Validity Gate Passes)**:
   - **Validity Gate**: `300/300` paired runs complete; `100% N/N` independent raw-emission re-parse audit (`0` discrepancies); `0` step/sandbox/USD-start/wall-runaway cap violations; `0` harness crashes; `0` grader infra errors; `100%` mutually exclusive macro dispatch reconciliation; `seal_integrity_verified == True`; `0` leakage. Failing any item yields `INVALID_REPLICATION`.
   - **Axis 1 — Primary Verified Repair** (`F2PPatchEvaluator` on SHA-256 sealed production diffs; exact two-sided McNemar $\alpha = 0.05$ + Newcombe Method 10 matched-pair 95% CI reporting BOTH `phi_cc` and ordinary `phi` — explicitly `None` when a marginal is constant):
     1. `p < 0.05` and `w > l` $\rightarrow$ **`CONFIRMED_SUPERIORITY`** (always report CI relative to `+5 pp`)
     2. `p < 0.05` and `l > w` $\rightarrow$ **`CONFIRMED_INFERIORITY`**
     3. Neither above, and paired 95% CI upper bound `< +5.0 pp` $\rightarrow$ **`GAIN_GE_5PP_RULED_OUT`**
     4. Otherwise $\rightarrow$ **`INCONCLUSIVE_REPAIR`** (`w <= l` is NOT sufficient for futility)
   - **Axis 2 — Independent Base-Passing Regression Safety Gate (`m0 = +0.03`)**:
     - Graded offline on **every single submission (`300/300`) independently of F2P success**: unchanged diff $\rightarrow$ clean; patch-induced compile/collect/timeout (`60s`) $\rightarrow$ broken; any prespecified `base_p2p_tests` failure $\rightarrow$ broken; grader OS/env failure $\rightarrow$ `GRADER_INFRA_ERROR` (missing evidence, fails Validity Gate).
     - **Exact Unconditional Tango (1998) Constrained-Score Trinomial Inversion** on `(B-only broken = b, A-only broken = a, concordant = N - b - a)` (verified max boundary Type I error = `0.048796 <= 0.05`):
       - `p_upper(m0=+0.03) <= 0.05` (i.e. $U_{95} < +3.0\text{ pp}$) $\rightarrow$ **`SAFETY_ESTABLISHED`**
       - `p_lower(m0=+0.03) <= 0.05` (i.e. $L_{95} > +3.0\text{ pp}$) $\rightarrow$ **`UNACCEPTABLE_EXCESS_ESTABLISHED`**
       - Otherwise $\rightarrow$ **`SAFETY_UNRESOLVED`**
   - **Operational Adoption Recommendation**: **`ADOPT`** iff Validity PASS AND `CONFIRMED_SUPERIORITY` AND `SAFETY_ESTABLISHED`; otherwise **`DO_NOT_ADOPT`**.
2. **Macro Uptake & Exploratory Pooling**:
   - Macro uptake is strictly diagnostic (ITT primary estimand never conditions on invocation).
   - v5's `N = 20` checkpoint is strictly excluded from confirmatory inference (any combined `N = 170` calculation is labeled strictly exploratory).
3. **Operational Safeguards**:
   - Fixed 4-way concurrency throughout Gate 1; temporal first-half vs second-half AB/BA balance monitored; pre-specified transient infrastructure-only retries (max 3 attempts with backoff) logged separately in `gate1_infra_retry_ledger.jsonl` strictly before sealing/grading.
4. **Pre-Lock Power & Guardrail Pass Probabilities (`N = 150`)**:
   - Exact McNemar power ($\Delta = +10\text{ pp}$): `0.9981` (`d=0.10`), `0.8847` (`d=0.15`), `0.7455` (`d=0.20`), `0.6429` (`d=0.25`); ($\Delta = +8\text{ pp}$): `0.8844 / 0.6683 / 0.5245 / 0.4404`; ($\Delta = +12\text{ pp}$): `0.9814` (`d=0.15`), `0.9028` (`d=0.20`), `0.8161` (`d=0.25`).
   - Exact Tango Safety Gate pass probability (`P(SAFETY_ESTABLISHED)` at $m_0=+0.03$): `(0.00, 0.00) -> 1.000`, `(0.01, 0.05) -> 0.971`, `(0.01, 0.03) -> 0.889`, `(0.02, 0.05) -> 0.845`, `(0.01, 0.01) -> 0.603`, `(0.04, 0.01) -> 0.039`, `(0.06, 0.01) -> 0.004`.
