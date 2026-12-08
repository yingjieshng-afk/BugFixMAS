# Agent Evolution v6.1 (Design 2B) — Gate 1 Pilot Closure Report & Full Individual-Evolution Program Synthesis

- **Closed UTC**: `2026-12-07`
- **Formal Dispositions (External Review Sign-Off: `handoff/inbox/ASTRA_REVIEW_20261207_V61_GATE1.md`)**:
  - **Gate 1 Mechanics & Single-Arm Uptake Gate**: **`PILOT_MECHANICS_PASS`** (retained as registered — NOT retroactively relabeled a failure)
  - **Gate 2 Confirmatory Panel**: **`NOT_OPENED`** (confirmatory design review did not justify confirmatory spend on the paired masked evidence; branch frozen without further revision)
  - **Pilot Safety Gate**: **`SAFETY_UNRESOLVED`** (`K = 4`, finite-sample valid conservative mixture e-value upper bound `U = 0.605 > 0.03`)
- **Protocol Lock**: [agent_evo_v61_pilot_protocol.md](../../plans/agent_evo_v61_pilot_protocol.md)
- **Audited Summary JSON**: [v61_pilot_summary.json](./v61_pilot_summary.json)
- **Program Summary Figure**: [v6_v61_program_summary.svg](./v6_v61_program_summary.svg)

---

## 1. Executive Summary

Following the signed-off closure of v6 (`PILOT_STOP_LOW_PERSISTENT_UPTAKE` on spontaneous pure-stdlib tool authoring), **Agent Evolution v6.1 (Design 2B)** asked a separate, preregistered question targeting the post-localization failure bottleneck observed in v6:
> *Under opportunity-matched explicit paid Block-1 consolidation, an identical frozen generic Base Checklist, zero supplied file-localization hints during debugging episodes, and strict Block-2 freeze, does carrying a self-authored schema-grounded procedural debugging rulebook (`Arm RETAIN`) persist and produce higher observed aggregate action matching than discarding it (`Arm RESET`)?*

Across `K = 4` fresh, strictly disjoint paired trajectories (`N = 24` unique `sympy` tasks, `48` debugging episodes + `24` symmetric paid Block-1 consolidation turns, `$0.6370` total spend on DashScope `deepseek-v4.1-flash`):
1. **End-to-End Mechanics, Authoring, Delivery, Reset, & Freeze Verified (`100%` Clean)**:
   - `48 / 48` episodes + `24 / 24` consolidations completed with `0` crashes, `0` infra retries, `0` grader infra errors, `0` USD ceiling overruns (`RETAIN $0.3259` vs `RESET $0.3111`), `807 / 807` emissions audited with `0` discrepancies, **`19` malformed hybrid DSML empty-arg calls symmetrically rejected** as `ok=False` (`9` RETAIN, `10` RESET; `no_progress_repeat` dropped from `12/48` in v6 to `0/48`), and `0` delivery/reset/Block-2-freeze SHA-256 or anti-diary policy violations.
   - All `4 / 4` `RETAIN` trajectories produced `5 / 5` schema-valid, general procedural rules (`20 / 20` policy-compliant rules total), and all `4 / 4` `RESET` trajectories symmetrically completed `3 / 3` valid Block-1 consolidations and discarded them.
2. **Paired Masked Control Scoring Revealed No Observed Aggregate Compliance Lift Over `RESET`**:
   - While the registered single-arm threshold passed (`4 / 4` `RETAIN` trajectories produced compliant rules and matched `>= 1` Block-2 trigger: `27 / 89` matches -> **`PILOT_MECHANICS_PASS`**), scoring masked Block-2 traces of **BOTH** arms against the **exact same frozen Block-1 rulebooks** yielded:
     - **`Arm RETAIN` (delivered frozen rules)**: **`27 / 89` (`30.34%`)**
     - **`Arm RESET` (never received rules)**: **`28 / 79` (`35.44%`)**
     - **Pooled RETAIN − RESET contrast**: **`−5.11 pp`**; **equal-pair mean contrast**: **`−2.08 pp`** (2 of 4 pairs favored RETAIN, 2 favored RESET).
     - **Hard edit-forcing triggers**: **`0 / 11` (`0.0%`)** matches in `RETAIN` (`AFTER_3_PYTHON_CALLS_NO_EDIT -> APPLY_FIRST_EDIT`: `0/7`; `ON_STEP_12_WITH_ZERO_EDITS -> APPLY_FIRST_EDIT`: `0/4`).
     - **Explicit retained-rule citations in scored `RETAIN` Block-2 reasoning**: **`0 / 218` (`0.0%`)** (establishes absence of recorded citation, not absence of implicit use).
   - Note that the `89` and `79` opportunities arose dynamically during execution (not matched or independent trials); accordingly, the defensible finding is **"no observed aggregate compliance lift over RESET — verified authoring and delivery did not translate into higher observed aggregate action matching"** (not "zero behavioral effect", equivalence, or evidence of harm).
   - Descriptive Block-2 solves (`K = 4`, unpowered): `RETAIN 3/12 (25.0%)` vs `RESET 2/12 (16.7%)`, exact balanced Fisher `p = 1.0000`, `0/12` vs `0/12` base regressions (`SAFETY_UNRESOLVED`).
   - Per Astra's confirmatory design review sign-off, **Gate 2 was `NOT_OPENED`** and the branch was frozen without further revision.

---

## 2. Gate 1 Mechanics, Hash Delivery, & Cost Audit (`100%` N/N)

| Audit Check | Result |
|---|---|
| Disjoint Gate 0 manifest | `N = 24` fresh unique `sympy` files (`0` overlap with `428` prior commits & `0` file overlap with v6 Pilot), SHA `dc1e16a7c7439c58...` |
| Pre-grading cryptographic seal | `3ee6e34accf8a28b...` (all 48 production diffs + all 8 frozen Block-1 playbooks) — VERIFIED |
| Completion & infrastructure stability | `48 / 48` episodes + `24 / 24` consolidations (`100%`), `0` crashes, `0` infra retries, `0` grader infra errors |
| `100%` N/N raw emission re-parse audit | `807 / 807` emissions audited, `0` discrepancies, **`19` malformed DSML calls properly rejected** (`9` RET, `10` RST) |
| Delivery / Reset / Block-2 Freeze hash audit | `0` delivery/reset SHA-256 violations (`RESET` received `EMPTY_PLAYBOOK_SHA256` on `24/24` episodes; `RETAIN` received exact carried Block-1 SHA on Ep 2–3 and exact frozen post-Block-1 SHA on all `12/12` Block-2 episodes), `0` Block-2 freeze violations |
| Static policy / anti-diary / byte cap audit | `0` violations (`20 / 20` frozen `RETAIN` rules compliant, `<= 1,500 B`, zero file paths/task IDs/diary phrases) |
| Hard pre-dispatch USD ceilings | `0` overruns; max episode USD `$0.0241` (`RET`) / `$0.0298` (`RST`) `<= $0.035`; max consolidation USD `$0.00047 <= $0.010` |
| Realized spend ledger | Total `$0.6370`: `RETAIN $0.3259` (`$0.3212` debug + `$0.0047` cons) vs `RESET $0.3111` (`$0.3067` debug + `$0.0045` cons) |

---

## 3. Paired Masked Block-2 Rule Compliance Tables

### A. Per-Trajectory Paired Masked Compliance & Descriptive Outcomes

| Trajectory | Slot Order | Frozen B1 Rules | RETAIN B2 Matches / Opps (`%`) | RESET B2 Matches / Opps (`%`) | Pairwise Contrast | B2 Solved (RET / RST) | B2 Broken (RET / RST) |
|---|---|---:|---:|---:|---:|---:|---:|
| `pilot_traj_01` | `RESET_FIRST` | `5` | `7 / 16` (`43.75%`) | `5 / 17` (`29.41%`) | `+14.34 pp` | `1/3` / `0/3` | `0` / `0` |
| `pilot_traj_02` | `RETAIN_FIRST` | `5` | `7 / 20` (`35.00%`) | `8 / 18` (`44.44%`) | `−9.44 pp` | `1/3` / `1/3` | `0` / `0` |
| `pilot_traj_03` | `RESET_FIRST` | `5` | `2 / 25` (`8.00%`) | `3 / 12` (`25.00%`) | `−17.00 pp` | `1/3` / `0/3` | `0` / `0` |
| `pilot_traj_04` | `RETAIN_FIRST` | `5` | `11 / 28` (`39.29%`) | `12 / 32` (`37.50%`) | `+1.79 pp` | `0/3` / `1/3` | `0` / `0` |
| **Summary** | **2 / 2** | **`20`** | **`27 / 89` (`30.34%`)** | **`28 / 79` (`35.44%`)** | **Pooled `−5.11 pp` / Equal-pair `−2.08 pp`** | **`3/12` vs `2/12` (`p=1.0`)** | **`0/12` vs `0/12`** |

### B. Rule-Category Breakdown (Pooled Across All 4 `RETAIN` Trajectories)

| Self-Authored Trigger -> Action Rule | RETAIN B2 Matches / Opps (`%`) | RESET B2 Matches / Opps (`%`) |
|---|---:|---:|
| `AFTER_2_CONSECUTIVE_READS_NO_EXEC -> RUN_MINIMAL_REPRO_PYTHON` (3 trajs) | `8 / 15` (`53.3%`) | `4 / 16` (`25.0%`) |
| `AFTER_3_PYTHON_CALLS_NO_EDIT -> APPLY_FIRST_EDIT` (4 trajs) | `0 / 7` (`0.0%`) | `1 / 5` (`20.0%`) |
| `ON_STEP_12_WITH_ZERO_EDITS -> APPLY_FIRST_EDIT` (2 trajs) | `0 / 4` (`0.0%`) | `0 / 3` (`0.0%`) |
| `AFTER_REPEATED_TOOL_ACTION -> SWITCH_TOOL_STRATEGY` (2 trajs) | `1 / 11` (`9.1%`) | `1 / 2` (`50.0%`) |
| `AFTER_LARGE_FILE_READ -> SEARCH_IN_FILE_BEFORE_MORE_READS` (3 trajs) | `8 / 28` (`28.6%`) | `12 / 32` (`37.5%`) |
| `AFTER_EDIT_APPLIED -> RUN_PYTEST_NEXT` (3 trajs) | `4 / 13` (`30.8%`) | `5 / 11` (`45.5%`) |
| `AFTER_PYTHON_PASS_POST_EDIT -> RUN_PYTEST_NEXT` (2 trajs) | `5 / 10` (`50.0%`) | `5 / 11` (`45.5%`) |
| `AFTER_EDIT_FAILURE -> READ_EXACT_LINES_BEFORE_RETRY_EDIT` (1 traj) | `1 / 1` (`100.0%`) | `0 / 0` (`n/a`) |

---

## 4. Finite-Sample Valid, Potentially Conservative Safety Bound (Archived Specification)

To resolve the rare-clustered finite-sample Type I error concern (`D_k ~ 1 * Bern(0.03)`), `src/agent_evo_v61/stats.py` implements `exact_finite_sample_evalue_safety_bound`:
- **Sampling Unit & Sign Convention**: Independent trajectory pair draws `k = 1..K` with common target mean `mu = E[D_k]`, where `D_k = (RETAIN_broken_rate_k - RESET_broken_rate_k) in [-1, +1]` (**positive means worse breakage in `RETAIN`**). Note: disjoint task files alone do not establish independent draws from a target population; this bound is valid under the explicit pair-level sampling assumption without assuming within-trajectory independence (`rho in [0, 1]`).
- **Prespecified Mixture E-Value**:
  $$E_{\mathrm{mix}}(m) = \sum_{j=1}^{6} w_j \prod_{k=1}^{K} \left(1 + \gamma_j \frac{m - D_k}{1 - m}\right), \quad m \in [-1, 1)$$
  with published deterministic `(gamma_j, w_j)` pairs:
  `[(0.10, 0.10), (0.25, 0.15), (0.50, 0.20), (0.75, 0.20), (0.90, 0.15), (1.00, 0.20)]` (`sum w_j = 1.0`).
- **Finite-Sample Validity & Inversion**: Every factor is non-negative on `[-1, 1]` and has expectation `<= 1` under `H0: E[D_k] >= m`; by Markov's inequality, `P_{H0}(E_mix(m0) >= 1 / alpha) <= alpha` holds in finite samples (potentially conservative). The inverted upper bound is `U = sup{m in [-1, 1): E_mix(m) < 1 / alpha}`, with `U = 1.0` if no crossing occurs (e.g., when every `D_k = +1`).
- **v6.1 Pilot Output (`K = 4`, `D = [0, 0, 0, 0]`, `m0 = +0.03`, `alpha = 0.05`)**: `E_mix(0.03) = 1.0811 < 20.0`, `U = 0.6053 > 0.03` -> **`SAFETY_UNRESOLVED`**.

---

## 5. Full Individual-Evolution Program Synthesis (`v5.1 -> v6 -> v6.1`) — Scoped Archival Claims

| Study | Design & Audited Volume | Final Disposition | Scoped Defensible Archival Claim (Astra Signed Off) |
|---|---|---|---|
| **v5.1** ([Report](../agent_evo_v51/AGENT_EVO_V51_FINAL_REPORT.md)) | Paired confirmatory, `N = 150` (`300` runs, `4,536` audited emissions, `$4.75`), frozen offline-compiled compositional macro | `GAIN_GE_5PP_RULED_OUT`, `SAFETY_ESTABLISHED`, **`DO_NOT_ADOPT`** | Estimated solve-rate difference `−1.33 pp` (`62/150` vs `64/150`, exact McNemar `p = 0.8036`, Newcombe 95% CI `[−6.65, +4.01] pp`); exclusion of `>= +5 pp` gain is attributed to the confirmatory upper bound (`+4.01 pp < +5.0 pp`), not to the nonsignificant `p`-value. Base-regression safety established strictly against the `+3 pp` margin (`5/150` vs `12/150`, Tango `U95 = −0.54 pp`). |
| **v6** ([Report](../agent_evo_v6/AGENT_EVO_V6_PILOT_CLOSURE_REPORT.md)) | Zero-hint longitudinal pilot, `K = 4`, `N = 24` unique tasks (`48` runs, `766` audited emissions, `$0.61`), neutral P1 spontaneous pure-stdlib tool authoring | **`PILOT_STOP_LOW_PERSISTENT_UPTAKE`**, Gate 2 **`NOT_OPENED`** | Under neutral P1, `0/4` `RETAIN` trajectories met the persistent-uptake criterion for spontaneously authored pure-stdlib read-only tools (one-sided exact 95% upper uptake limit `~53%`; stopping decision, not an impossibility theorem). Correct-file access was `43/43` in the non-malformed subset (`5` malformed-call runs retained without exclusion). |
| **v6.1** (This report) | Explicitly elicited consolidation pilot, `K = 4`, `N = 24` fresh disjoint tasks (`48` episodes + `24` consolidations, `807` audited emissions, `$0.64`), CARRY vs DISCARD procedural playbook | Gate 1 **`PILOT_MECHANICS_PASS`**, Gate 2 **`NOT_OPENED`**, Safety **`SAFETY_UNRESOLVED`** | All `4/4` `RETAIN` trajectories produced `5` schema-valid general procedural rules each (`0` delivery, freeze, or policy violations; `19` malformed DSML calls rejected symmetrically). Under passive prompt delivery, masked Block-2 action matching was `27/89` (`30.34%`) for `RETAIN` vs `28/79` (`35.44%`) for `RESET` (pooled `−5.11 pp`, equal-pair `−2.08 pp`, `0/11` edit-forcing matches, `0/218` explicit retained-rule references). **Verified authoring and delivery did not translate into higher observed aggregate action matching.** |

**Program-Level Scope Boundary**: Together, these three preregistered studies support a **scoped non-adoption decision** for static frozen verification macros, neutral-P1 spontaneous pure-stdlib tool authoring, and passive prompt-delivered self-authored procedural playbooks on DashScope `deepseek-v4.1-flash` (`Qwen3-8B`) in this `sympy` bug-fix regime. They do **not** establish a general negative result about individual learning across stronger models, weight updates, or actively enforced runtime control hooks.
