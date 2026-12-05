# Stage 3 Step 2 Counterfactual Diagnostic Report

> **Active Shared Snapshots**: `n = 196` (`D1 att0_failed = 146`, `D2 internal_pass = 50`)  
> **Best Fixed Arms**: D1 = `A2_cheap_lexical`, D2 = `V0_accept`

## 1. Pre-Registered Investment Decision Gates (G1–G4)

| Gate | Status | Key Quantitative Evidence |
| :--- | :--- | :--- |
| **G1 (Routing Headroom)** | `STOP (Oracle Upper < +5pp)` | Denoised E2E oracle = `+1.36 pp`, 95% CI `[0.34, 2.89]`, Cross-fit learnable = `-0.17` pp (A0 noise floor = `3.20 pp`) |
| **G2 (Verifier Priority)** | `TRIGGERED (Verifier/Selection Priority #1)` | D1 `STOP` FN rate = `8.9%`, D2 `V0` FP rate = `58.0%`, max `oracle@k - sel@1` = `3.42 pp` |
| **G3 (Structural Index)** | `OPTIONAL_OR_PRUNE_STRUCT` | `struct - lexical` = `None` pp; `oracle_ctx - struct` = `None` pp |
| **G4 (Model Escalation)** | `PRUNE_STRONG_MODEL` | `strong - cheap` = `None` pp; `strong_struct - cheap_struct` = `None` pp |

## 2. Per-Arm Counterfactual Performance (D1 & D2)

| DP::Arm | Tasks | Trials | Task Mean Rate | `oracle@k` | `selected@1` | Gap (`o-s`) | Vis Pass | Vis FP Rate | Mean E2E USD | `$/fix` | Wall P50/P95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `D1::A0_cheap_stack` | 146 | 438 | **`10.5%`** | `13.7%` | `10.3%` | `+3.4pp` | `7.5%` | `81.8%` | `$0.00113` | `$0.01076` | `7.0s/14.9s` |
| `D1::A2_cheap_lexical` | 146 | 438 | **`11.2%`** | `15.1%` | `13.0%` | `+2.0pp` | `10.5%` | `76.1%` | `$0.00132` | `$0.01182` | `7.5s/17.0s` |
| `D1::A3v3_scope_complete_stack` | 146 | 438 | **`11.4%`** | `14.4%` | `12.3%` | `+2.0pp` | `12.3%` | `72.2%` | `$0.00123` | `$0.01078` | `8.1s/17.1s` |
| `D1::A_STOP_keep_att0` | 146 | 146 | **`8.9%`** | `8.9%` | `8.9%` | `+0.0pp` | `0.0%` | `0.0%` | `$0.00083` | `$0.00933` | `0.0s/0.0s` |
| `D2::V0_accept` | 50 | 50 | **`42.0%`** | `42.0%` | `42.0%` | `+0.0pp` | `100.0%` | `58.0%` | `$0.00082` | `$0.00196` | `0.0s/0.0s` |

## 2b. D1 Breakdown by `att0_stage` (Did Retrying Rescue or Destroy Already-Correct Patches?)

| `att0_stage` | Tasks | `A_STOP` | `A0_stack` | `A1_nostack` | `A2_lexical` | `A3_struct` | `A4_strong` | `A5_str+str` | `A6_oracle` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `compile` | 5 | `0.0%` | `26.7%` | - | `33.3%` | - | - | - | - |
| `empty_delta` | 23 | `0.0%` | `1.5%` | - | `0.0%` | - | - | - | - |
| `patch_apply` | 16 | `0.0%` | `0.0%` | - | `0.0%` | - | - | - | - |
| `regression_fail` | 21 | `14.3%` | `15.9%` | - | `19.1%` | - | - | - | - |
| `repro_fail` | 81 | `12.3%` | `12.8%` | - | `13.2%` | - | - | - | - |

## 2c. Paired Rescues & Regressions vs `A_STOP_keep_att0` & Exact Verifier Rates (Astra Audit)

> **Frozen `att0` Verifier Confusion**: `TP=21`, `FP=29`, `FN=13`, `TN=133` | **FDP** (FP among vis-pass) = `58.0%`, **FOR** (FN among vis-fail) = `8.9%` | Conventional **FPR** = `17.9%`, **FNR** = `38.2%`.

| D1 Arm | Tasks | Expected Rescues (`0->1`) | Expected Regressions (`1->0`) | Net Gain (Tasks / pp) |
| :--- | :---: | :---: | :---: | :---: |
| `A0_cheap_stack` | 146 | `+3.33` | `-1.00` | **`+2.33` (`+1.60 pp`)** |
| `A2_cheap_lexical` | 146 | `+5.33` | `-2.00` | **`+3.33` (`+2.28 pp`)** |
| `A3v3_scope_complete_stack` | 146 | `+5.33` | `-1.67` | **`+3.67` (`+2.51 pp`)** |

## 2d. Astra Locked Dev Graduation Gate (`>= +5.0 pp` vs EACH of Matched Default & Lexical + LORO)

| Candidate Setting | Δ vs Def | Δ vs Lex | Min LORO (Def/Lex) | Mean Slice Tok | Paired SD (Def/Lex) | Confirm D1 `n` (80%@5pp) | Graduates? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `v3_stack` (`A3v3_scope_complete_stack`) | **`+0.91 pp`** | **`+0.23 pp`** | `-1.45 / -0.26` | `520` | `0.151 / 0.127` | `57 / 40` | FAIL |

## 3. Stratified D2 Verification (`regression_degenerate` × `orig_repro_valid`)

| Stratum | Tasks | `V0_accept` | `V1_verify_more` | Δ (pp) | `V1` Caught FP Trials |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `deg=False|repro_valid=False` | 21 | `28.6%` | `0.0%` | `-28.6` | 0/0 |
| `deg=False|repro_valid=True` | 27 | `55.6%` | `0.0%` | `-55.6` | 0/0 |
| `deg=True|repro_valid=False` | 2 | `0.0%` | `0.0%` | `+0.0` | 0/0 |

## 4. Key Causal Contrasts (Paired Cluster Sign-Flip + BCa 95% CI + TOST)

| Contrast | Arm A vs Arm B | `m` | Mean Δ | Two-Sided `p` | BCa 95% CI | Formal Classification |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `scope_v3_stack_vs_default_stack` | `A3v3_scope_complete_stack` vs `A0_cheap_stack` | 146 | **`+0.91 pp`** | `0.6006` | `[-1.1, +3.9]` | Equivalent within +/-5pp (TOST) |
| `scope_v3_stack_vs_lexical_stack` | `A3v3_scope_complete_stack` vs `A2_cheap_lexical` | 146 | **`+0.23 pp`** | `1.0000` | `[-1.6, +2.5]` | Equivalent within +/-5pp (TOST) |
| `retry_vs_keep_att0` | `A0_cheap_stack` vs `A_STOP_keep_att0` | 146 | **`+1.60 pp`** | `0.2012` | `[-0.2, +4.1]` | Equivalent within +/-5pp (TOST) |

## 5. Pre-Registered Option A Intersection-Union Conjunction Test (`A3v3_scope_complete_stack`)

> **Intersection-Union Conjunction Verdict**: `PRACTICAL_SUPERIORITY_RULED_OUT (at least one 95% CI upper < +5pp)`  
> **Joint IUT `p_one_sided` = `0.5000`** (exact FWER $\alpha=0.05$ with zero multiplicity penalty) | Joint `p_two_sided` = `1.0000`

| Conjunction Component | `m` (D1) | Mean Δ | One-Sided `p` | Two-Sided `p` | BCa 95% CI | Sample-0 Δ (`p_1s`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1: `A3v3_scope_complete_stack` vs `A0_cheap_stack`** | 146 | **`+0.91 pp`** | `0.3003` | `0.6006` | `[-1.1, +3.9]` | `+3.42 pp` (`0.0625`) |
| **C2: `A3v3_scope_complete_stack` vs `A2_cheap_lexical`** | 146 | **`+0.23 pp`** | `0.5000` | `1.0000` | `[-1.6, +2.5]` | `+1.37 pp` (`0.3438`) |

![Step 2 Task x Intervention Heatmap](step2_task_arm_heatmap.svg)
