# Stage 2 & Dev-99 Zero-Cost Evidence Audit Report (Stage 3 M0)

> **Generated UTC**: `2026-12-05T03:13:05.266832+00:00`  
> **Contract Guard**: `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2` (Expected unchanged)  
> **API Cost**: `$0.00` (100% offline deterministic audit of existing logs, gold patches, and Dev-99 snapshots)

---

## Executive Findings (Directly Governing Stage 3 Architecture)

1. **Bidirectional Verifier Distortion Is the #1 Bottleneck (Larger Than Prompt Memory or Model Escalation):**
   - **False Positives (Stage 2 v2, `t >= 2`)**: On `sqlfluff`, **`29/33 = 87.9%`** of `att0` internal-pass patches failed hidden F2P and were prematurely terminated without retry (`sympy`: `1/38`, `requests`: `0/8`). Crucially, **`17/29 (58.6%)`** of `sqlfluff` false passes occurred on **non-degenerate** tasks (`regression_degenerate=False`), proving D2 (`ACCEPT / VERIFY_MORE`) addresses a fundamental verifier weakness, not just an empty-test-list edge bug.
   - **False Negatives (Dev-99 `native55` harvest, `n=55`)**: Among `att0_failed` snapshots, **`16/41 = 39.0%`** had **already passed hidden F2P** (`repro_fail`: `10/25`, `regression_fail`: `6/12`), while **`3/14 = 21.4%`** of `internal_pass` snapshots were False Positives. This gives D1's `STOP (keep att0)` action an immediate `39.0%` zero-cost hidden resolve rate on `att0_failed`!
2. **Gold-Patch Window Expressibility Ceiling**: Across all `55` native historical tasks, **`11/55 (20.0%)`** have gold patches spanning `> 71` lines (exceeding a single `radius=35` repair window), including two of the 6 always-0 locked `sqlfluff` tasks (`sqlfluff-9066`: `2,056`-line span; `sqlfluff-9084`: `3` files, `600`-line span).
3. **`sqlfluff` 22.2% Lock-In**: `6/10` `sqlfluff` tasks scored **`0`** across all 4 arms × all seeds (`8834, 8944, 9066, 9077, 9084, 9244`), and none of those 6 are AST-visitor dispatch bugs (they span `noqa / reflow / cli / config / errors`). Therefore `CurrentRepoIndex` uses general cross-module relations (traceback frames, attr producer/consumer, config keys, callers/overrides/callees), not visitor-only rules.
4. **Apparent Multi-Arm Oracle vs Sampling Noise Floor**: Stage 2 v2 shows `+13.9 pp` cross-arm union over best fixed, and Exp 10 shows `+11.4 pp`, but `R0` alone varies by `+3.7 pp` across seeds and Exp 10 pairwise discordance is `q = 0.20–0.26` with `~0 pp` net gain. Step 2 therefore enforces a mandatory same-action `A0 pass@k` noise floor.

---

## 1. Stage 2 v2 Denominator Reconciliation & Stratified False-Pass Audit

### 1.1 Exact Reconciliation of `n = 72` (`t >= 2`)

| Arm | Total | `att0` Internal Pass | `att0` Direct Resolved | **Internal False Pass (No Retry)** | `att0` Internal Fail | **True `att0` Fail Denom** | Rescued on Retry | Rescue \| Int. Fail | **Rescue \| True Fail** | E2E Resolved |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **R0** | 72 | 18 | 11 | **7** | 54 | **61** | 25 | `46.3%` | **`41.0%`** | `50.0%` (36/72) |
| **R1** | 72 | 22 | 13 | **9** | 50 | **59** | 22 | `44.0%` | **`37.3%`** | `48.6%` (35/72) |
| **R2** | 72 | 20 | 12 | **8** | 52 | **60** | 23 | `44.2%` | **`38.3%`** | `48.6%` (35/72) |
| **R3** | 72 | 19 | 13 | **6** | 53 | **59** | 18 | `34.0%` | **`30.5%`** | `43.1%` (31/72) |

> **Reconciliation for Astra's audit question**: In `R0`, `72 - 11 = 61` tasks truly failed `att0`. Of those `61`, `54` were caught by the internal verifier and retried (`25/54 = 46.3%`), while the missing **`7` tasks** (`sqlfluff-8944 ×1, 9077 ×2, 9231 ×1, 9244 ×3`) passed internal checks (`attempts_used = 1`) and were prematurely terminated without retry. Using all `61` true `att0` failures as denominator gives **`25/61 = 41.0%`**.

### 1.2 Stratified False-Pass Matrix (`regression_degenerate` × `repro_valid`)

| Stratum (`repo \| regression_degenerate \| repro_valid`) | False-Pass Count (`t >= 2`, 4 arms) | Interpretation |
| :--- | :---: | :--- |
| `sqlfluff|deg=False|repro_valid=False` | **17** | Non-degenerate existing tests ran & passed on buggy code; repro synthesis failed |
| `sqlfluff|deg=True|repro_valid=False` | **1** | New-file hidden test -> empty regression list (`py_compile` only) + no valid repro |
| `sqlfluff|deg=True|repro_valid=True` | **11** | New-file hidden test + **non-discriminative weak repro** (`sqlfluff-9244` 11/12!) |
| `sympy|deg=False|repro_valid=False` | **1** | Non-degenerate existing tests passed; repro synthesis failed (`sympy-31181`) |

---

## 2. `sqlfluff` Per-Task Matrix & Pairwise `2×2` Overlap

| Task ID | `R0` | `R1` | `R2` | `R3` | Total Hits | Locked-0? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `sqlfluff__sqlfluff-8624` | 0/3 | 2/3 | 0/3 | 0/3 | 2 | no |
| `sqlfluff__sqlfluff-8834` | 0/3 | 0/3 | 0/3 | 0/3 | 0 | **YES** |
| `sqlfluff__sqlfluff-8871` | 3/3 | 1/3 | 2/3 | 2/3 | 8 | no |
| `sqlfluff__sqlfluff-8944` | 0/3 | 0/3 | 0/3 | 0/3 | 0 | **YES** |
| `sqlfluff__sqlfluff-9066` | 0/3 | 0/3 | 0/3 | 0/3 | 0 | **YES** |
| `sqlfluff__sqlfluff-9077` | 0/3 | 0/3 | 0/3 | 0/3 | 0 | **YES** |
| `sqlfluff__sqlfluff-9084` | 0/2 | 0/2 | 0/2 | 0/2 | 0 | **YES** |
| `sqlfluff__sqlfluff-9231` | 1/2 | 1/2 | 2/2 | 1/2 | 5 | no |
| `sqlfluff__sqlfluff-9244` | 0/3 | 0/3 | 0/3 | 0/3 | 0 | **YES** |
| `sqlfluff__sqlfluff-9259` | 2/2 | 2/2 | 2/2 | 2/2 | 8 | no |

### Pairwise `2×2` Cell Agreement (`t >= 2`)

| Scope | Pair | `n` | `n11` | `n10` (A only) | `n01` (B only) | `n00` | Discordance `q` | Net Δ (pp) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `ALL` | `R1_vs_R0` | 72 | 28 | 7 | 8 | 29 | `0.208` | `-1.39` |
| `ALL` | `R2_vs_R0` | 72 | 34 | 1 | 2 | 35 | `0.042` | `-1.39` |
| `ALL` | `R3_vs_R0` | 72 | 27 | 4 | 9 | 32 | `0.181` | `-6.94` |
| `ALL` | `R2_vs_R1` | 72 | 28 | 7 | 7 | 30 | `0.194` | `+0.00` |
| `sqlfluff` | `R1_vs_R0` | 27 | 3 | 3 | 3 | 18 | `0.222` | `+0.00` |
| `sqlfluff` | `R2_vs_R0` | 27 | 5 | 1 | 1 | 20 | `0.074` | `+0.00` |
| `sqlfluff` | `R3_vs_R0` | 27 | 4 | 1 | 2 | 20 | `0.111` | `-3.70` |
| `sqlfluff` | `R2_vs_R1` | 27 | 4 | 2 | 2 | 19 | `0.148` | `+0.00` |
| `sympy` | `R1_vs_R0` | 27 | 15 | 3 | 2 | 7 | `0.185` | `+3.70` |
| `sympy` | `R2_vs_R0` | 27 | 17 | 0 | 0 | 10 | `0.000` | `+0.00` |
| `sympy` | `R3_vs_R0` | 27 | 12 | 1 | 5 | 9 | `0.222` | `-14.81` |
| `sympy` | `R2_vs_R1` | 27 | 15 | 2 | 3 | 7 | `0.185` | `-3.70` |
| `requests` | `R1_vs_R0` | 18 | 10 | 1 | 3 | 4 | `0.222` | `-11.11` |
| `requests` | `R2_vs_R0` | 18 | 12 | 0 | 1 | 5 | `0.056` | `-5.56` |
| `requests` | `R3_vs_R0` | 18 | 11 | 2 | 2 | 3 | `0.222` | `+0.00` |
| `requests` | `R2_vs_R1` | 18 | 9 | 3 | 2 | 4 | `0.278` | `+5.56` |

---

## 3. Apparent Multi-Arm Oracle vs Sampling Noise Floor (Stage 2 v2 & Exp 10)

| Source / Scope | Units | Best Fixed | Any-Arm Union | Apparent Oracle Gain | Same-Arm / Pairwise Noise Reference |
| :--- | :---: | :---: | :---: | :---: | :--- |
| Stage2 v2 `ALL` | 72 | 36 | 46 | **`+13.9 pp`** | R0 cross-seed gap `+3.7 pp` (2/27 tasks flip across seeds) |
| Stage2 v2 `sqlfluff` | 27 | 6 | 9 | **`+11.1 pp`** | Includes prompt-perturbation sampling variance |
| Stage2 v2 `sympy` | 27 | 18 | 21 | **`+11.1 pp`** | Includes prompt-perturbation sampling variance |
| Stage2 v2 `requests` | 18 | 13 | 16 | **`+16.7 pp`** | Includes prompt-perturbation sampling variance |
| Exp 10 `M=35` (`E0..E3`) | 35 | 15 | 19 | **`+11.4 pp`** | E1 vs E0 `q=0.257` (`5:4`), E3 vs E0 `q=0.229` (`4:4`) |

---

## 4. Gold-Patch Expressibility & Stage 2 v1 Necessary-File Recall (`55` Native Tasks)

| Repo | Native Tasks | Multi-File Gold | **Exceeds `radius=35` (71L)** | Exceeds `radius=140` (281L) | `regression_degenerate` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `astropy` | 5 | 0 | **1** | 1 | 0 |
| `requests` | 7 | 0 | **0** | 0 | 0 |
| `sqlfluff` | 13 | 1 | **4** | 3 | 2 |
| `sympy` | 30 | 0 | **6** | 3 | 0 |
| **TOTAL** | **55** | **1** | **11 (20.0%)** | **7** | **2** |

### Stage 2 v1 All-Necessary-File Recall (`primary_t_ge2_unseen_file`, `n = 57`)

| Arm | Top-1 Any Gold File | Top-2 **All** Necessary Files | Top-3 **All** Necessary Files | Multi-File (`sqlfluff-9084`, 3 files) Top-2 / Top-3 All Recall |
| :--- | :---: | :---: | :---: | :---: |
| **G0** | `98.2%` | `96.5%` | `98.2%` | `0/2` / `1/2` |
| **G1** | `98.2%` | `96.5%` | `98.2%` | `0/2` / `1/2` |
| **G2** | `98.2%` | `94.7%` | `98.2%` | `0/2` / `2/2` |
| **G3** | `98.2%` | `96.5%` | `96.5%` | `0/2` / `0/2` |

---

## 5. Stage 2 v1 Step-Count Estimator Reconciliation

- **Record-weighted mean (`n = 57`)**: `G0 = 3.7018`, `G3 = 3.5965`, raw diff = **`-0.1053`**.
- **Task-cluster equal-weighted mean (`m = 24` clusters, multiplicity `{'1x': 4, '2x': 7, '3x': 13}`)**: `G0 = 3.6458`, `G3 = 3.6042`, cluster diff = **`-0.0416`**.
- **Conclusion**: Not a transcription error — the main table reports record-weighted means while the paired permutation table reports equal-weighted task-cluster means. Both will be explicitly labeled in manuscript captions.

---

## 6. TOST Equivalence & One-Sided Upper-Bound Analysis (`SESOI = ±5.0 pp`)

| Experiment & Contrast | Clusters `m` | Mean Δ | Two-Sided `p` | Upper `p` (`Δ < +5pp`) | TOST `p` | BCa 90% CI | BCa 95% CI | Formal Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| Stage2-v2 `R1_vs_R0__resolved` | 27 | `-1.85 pp` | `0.8281` | `0.1128` | `0.2912` | `[-10.5, +6.8]` | `[-11.7, +9.3]` | Inconclusive (CI spans 0 and +5pp) |
| Stage2-v2 `R2_vs_R0__resolved` | 27 | `-0.62 pp` | `1.0000` | `0.0183` | `0.0548` | `[-4.9, +3.7]` | `[-5.6, +4.3]` | Practical Gain Ruled Out (Upper < +5pp) |
| Stage2-v2 `R3_vs_R0__resolved` | 27 | `-8.02 pp` | `0.2812` | `0.0237` | `0.6759` | `[-21.6, -0.0]` | `[-24.1, +2.5]` | Practical Gain Ruled Out (Upper < +5pp) |
| Stage2-v1 `G1_vs_G0__resolved` | 24 | `-5.56 pp` | `0.5469` | `0.0924` | `0.5309` | `[-20.1, +4.9]` | `[-22.2, +6.9]` | Inconclusive (CI spans 0 and +5pp) |
| Stage2-v1 `G2_vs_G0__resolved` | 24 | `-4.86 pp` | `0.5000` | `0.0514` | `0.5003` | `[-17.4, +2.1]` | `[-20.8, +3.5]` | Practical Gain Ruled Out (Upper < +5pp) |
| Stage2-v1 `G3_vs_G0__resolved` | 24 | `-4.17 pp` | `0.6172` | `0.0935` | `0.4591` | `[-16.0, +4.9]` | `[-20.1, +6.2]` | Inconclusive (CI spans 0 and +5pp) |
| Exp10 `E1_Escalate_Plus_vs_E0__resolved` | 35 | `+2.86 pp` | `1.0000` | `0.4615` | `0.4615` | `[-14.3, +14.3]` | `[-14.3, +17.1]` | Inconclusive (CI spans 0 and +5pp) |
| Exp10 `E2_Escalate_Max_vs_E0__resolved` | 35 | `+2.86 pp` | `1.0000` | `0.4545` | `0.4545` | `[-11.4, +14.3]` | `[-14.3, +14.3]` | Inconclusive (CI spans 0 and +5pp) |
| Exp10 `E3_AllMax_Repair_vs_E0__resolved` | 35 | `+0.00 pp` | `1.0000` | `0.3310` | `0.3310` | `[-17.1, +11.4]` | `[-20.0, +14.3]` | Inconclusive (CI spans 0 and +5pp) |

---

## 7. Dev-99 `att0` Harvest: Bidirectional Verifier Distortion (`native55`, `n = 55`)

- **Confusion Matrix (Internal Verifier vs Hidden F2P)**: `TP = 11`, **`FP = 3`** (`21.4%` of internal-pass), **`FN = 16`** (`39.0%` of `att0_failed`!), `TN = 25`.

### 7.1 `att0_stage` vs True Hidden Resolve Rate

| `att0_stage` | Count | Hidden F2P Resolved | Hidden Resolve Rate | Implication |
| :--- | :---: | :---: | :---: | :--- |
| `empty_delta` | 3 | 0 | **`0.0%`** | True failure (0% hidden resolved) |
| `internal_pass` | 14 | 11 | **`78.6%`** | Contains False Positives (D2 target) |
| `patch_apply` | 1 | 0 | **`0.0%`** | True failure (0% hidden resolved) |
| `regression_fail` | 12 | 6 | **`50.0%`** | 50.0% already fixed! Pre-existing/fixture/spec-changed failures (D1 STOP target) |
| `repro_fail` | 25 | 10 | **`40.0%`** | 40.0% already fixed! Spurious repro scripts trigger destructive retries (D1 STOP target) |

### 7.2 Root-Cause Breakdown of the 16 Internal False Negatives

| Root Cause Category | Count |
| :--- | :---: |
| `repro_script_overstrict_or_wrong_assertion` | **7** |
| `regression_preexisting_base_failure` | **2** |
| `regression_env_missing_fixture` | **2** |
| `repro_script_api_or_type_bug` | **2** |
| `regression_old_behavior_assertion` | **1** |
| `repro_script_missing_config_arg` | **1** |
| `regression_true_sibling_breakage` | **1** |

---

## 8. Structured Failure Taxonomy: 6 Always-0 Locked `sqlfluff` Tasks

| Task ID | Subsystem | Gold Files / Hunks / Max Span | Fits `r=35`? | `reg_deg`? | `att0` FP | `repro_valid` | `empty_patch` | Primary Bottleneck |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `sqlfluff__sqlfluff-8834` | noqa / directive range matching | `1f / 1h / 7L` | yes | no | 1/12 | 5/12 | 6/12 | `patch_apply_empty_delta_and_format` |
| `sqlfluff__sqlfluff-8944` | reflow / reindent empty inline templates | `1f / 2h / 15L` | yes | no | 2/12 | 1/12 | 0/12 | `semantic_generation_or_weak_repro` |
| `sqlfluff__sqlfluff-9066` | cli / commands render large-file skip | `1f / 3h / 2056L` | **NO** | no | 8/12 | 4/12 | 0/12 | `window_span_overflow_and_verifier_fp` |
| `sqlfluff__sqlfluff-9077` | reflow / respace templated whitespace | `1f / 1h / 10L` | yes | no | 6/12 | 6/12 | 0/12 | `verifier_false_pass_truncation` |
| `sqlfluff__sqlfluff-9084` | cross-module errors + linter + BaseRule | `3f / 6h / 600L` | **NO** | no | 0/8 | 8/8 | 0/8 | `multi_file_contract_and_window_overflow` |
| `sqlfluff__sqlfluff-9244` | config / FluffConfig.set_value scalar types | `1f / 2h / 22L` | yes | **YES** | 11/12 | 12/12 | 0/12 | `verifier_false_pass_truncation` |

---

![Stage 2 & Dev-99 Audit Overview](stage2_audit_overview.svg)
