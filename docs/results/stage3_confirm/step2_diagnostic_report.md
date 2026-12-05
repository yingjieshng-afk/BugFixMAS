# Stage 3 Step 2 Counterfactual Diagnostic Report

> **Active Shared Snapshots**: `n = 55` (`D1 att0_failed = 41`, `D2 internal_pass = 14`)  
> **Best Fixed Arms**: D1 = `A1_cheap_nostack`, D2 = `V1_verify_more`

## 1. Pre-Registered Investment Decision Gates (G1–G4)

| Gate | Status | Key Quantitative Evidence |
| :--- | :--- | :--- |
| **G1 (Routing Headroom)** | `PASS (Proceed to Router)` | Denoised E2E oracle = `+5.45 pp`, 95% CI `[1.82, 9.09]`, Cross-fit learnable = `-4.85` pp (A0 noise floor = `2.44 pp`) |
| **G2 (Verifier Priority)** | `TRIGGERED (Verifier/Selection Priority #1)` | D1 `STOP` FN rate = `39.0%`, D2 `V0` FP rate = `21.4%`, max `oracle@k - sel@1` = `7.14 pp` |
| **G3 (Structural Index)** | `FIX_INDEX_FIRST` | `struct - lexical` = `1.63` pp; `oracle_ctx - struct` = `8.94` pp |
| **G4 (Model Escalation)** | `PRUNE_STRONG_MODEL` | `strong - cheap` = `-5.69` pp; `strong_struct - cheap_struct` = `-6.5` pp |

## 2. Per-Arm Counterfactual Performance (D1 & D2)

| DP::Arm | Tasks | Trials | Task Mean Rate | `oracle@k` | `selected@1` | Gap (`o-s`) | Vis Pass | Vis FP Rate | Mean E2E USD | `$/fix` | Wall P50/P95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `D1::A0_cheap_stack` | 41 | 123 | **`41.5%`** | `43.9%` | `39.0%` | `+4.9pp` | `0.0%` | `0.0%` | `$0.00099` | `$0.00239` | `5.6s/9.0s` |
| `D1::A0_cheap_stack_T0` | 41 | 41 | **`43.9%`** | `43.9%` | `43.9%` | `+0.0pp` | `2.4%` | `0.0%` | `$0.00098` | `$0.00223` | `5.2s/8.5s` |
| `D1::A1_cheap_nostack` | 41 | 123 | **`44.7%`** | `46.3%` | `43.9%` | `+2.4pp` | `3.2%` | `0.0%` | `$0.00098` | `$0.00218` | `5.6s/8.9s` |
| `D1::A2_cheap_lexical` | 41 | 123 | **`39.8%`** | `46.3%` | `46.3%` | `+0.0pp` | `2.4%` | `66.7%` | `$0.00118` | `$0.00296` | `6.3s/9.9s` |
| `D1::A2_cheap_lexical_nostack` | 41 | 123 | **`43.1%`** | `43.9%` | `43.9%` | `+0.0pp` | `1.6%` | `100.0%` | `$0.00116` | `$0.00269` | `6.1s/9.3s` |
| `D1::A3_cheap_struct` | 41 | 123 | **`41.5%`** | `46.3%` | `43.9%` | `+2.4pp` | `3.2%` | `25.0%` | `$0.00115` | `$0.00278` | `6.3s/9.4s` |
| `D1::A3v2_cheap_struct_nostack` | 41 | 123 | **`43.1%`** | `48.8%` | `46.3%` | `+2.4pp` | `3.2%` | `50.0%` | `$0.00114` | `$0.00264` | `6.0s/9.7s` |
| `D1::A3v2_cheap_struct_stack` | 41 | 123 | **`42.3%`** | `43.9%` | `43.9%` | `+0.0pp` | `3.2%` | `50.0%` | `$0.00115` | `$0.00271` | `6.1s/9.9s` |
| `D1::A3v3_scope_complete_nostack` | 41 | 123 | **`47.1%`** | `53.7%` | `51.2%` | `+2.4pp` | `9.8%` | `58.3%` | `$0.00105` | `$0.00223` | `6.3s/10.1s` |
| `D1::A3v3_scope_complete_stack` | 41 | 123 | **`48.0%`** | `51.2%` | `46.3%` | `+4.9pp` | `8.1%` | `20.0%` | `$0.00106` | `$0.00221` | `6.5s/10.0s` |
| `D1::A4_strong_stack` | 41 | 123 | **`35.8%`** | `41.5%` | `36.6%` | `+4.9pp` | `1.6%` | `100.0%` | `$0.00373` | `$0.01043` | `6.6s/15.4s` |
| `D1::A5_strong_struct` | 41 | 123 | **`35.0%`** | `36.6%` | `36.6%` | `+0.0pp` | `3.2%` | `100.0%` | `$0.00561` | `$0.01604` | `7.1s/17.2s` |
| `D1::A6_oracle_ctx_diag` | 41 | 123 | **`50.4%`** | `53.7%` | `48.8%` | `+4.9pp` | `9.8%` | `33.3%` | `$0.00110` | `$0.00218` | `6.1s/10.5s` |
| `D1::A_STOP_keep_att0` | 41 | 41 | **`39.0%`** | `39.0%` | `39.0%` | `+0.0pp` | `0.0%` | `0.0%` | `$0.00076` | `$0.00195` | `0.0s/0.0s` |
| `D2::V0_accept` | 14 | 14 | **`78.6%`** | `78.6%` | `78.6%` | `+0.0pp` | `100.0%` | `21.4%` | `$0.00077` | `$0.00098` | `0.0s/0.0s` |
| `D2::V1_verify_more` | 14 | 42 | **`81.0%`** | `85.7%` | `78.6%` | `+7.1pp` | `59.5%` | `28.0%` | `$0.00159` | `$0.00196` | `12.4s/17.8s` |

## 2b. D1 Breakdown by `att0_stage` (Did Retrying Rescue or Destroy Already-Correct Patches?)

| `att0_stage` | Tasks | `A_STOP` | `A0_stack` | `A1_nostack` | `A2_lexical` | `A3_struct` | `A4_strong` | `A5_str+str` | `A6_oracle` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `empty_delta` | 3 | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` |
| `patch_apply` | 1 | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` |
| `regression_fail` | 12 | `50.0%` | `50.0%` | `52.8%` | `50.0%` | `47.2%` | `44.4%` | `41.7%` | `55.6%` |
| `repro_fail` | 25 | `40.0%` | `44.0%` | `48.0%` | `41.3%` | `45.3%` | `37.3%` | `37.3%` | `56.0%` |

## 2c. Paired Rescues & Regressions vs `A_STOP_keep_att0` & Exact Verifier Rates (Astra Audit)

> **Frozen `att0` Verifier Confusion**: `TP=11`, `FP=3`, `FN=16`, `TN=25` | **FDP** (FP among vis-pass) = `21.4%`, **FOR** (FN among vis-fail) = `39.0%` | Conventional **FPR** = `10.7%`, **FNR** = `59.3%`.

| D1 Arm | Tasks | Expected Rescues (`0->1`) | Expected Regressions (`1->0`) | Net Gain (Tasks / pp) |
| :--- | :---: | :---: | :---: | :---: |
| `A0_cheap_stack` | 41 | `+1.67` | `-0.67` | **`+1.00` (`+2.44 pp`)** |
| `A0_cheap_stack_T0` | 41 | `+3.00` | `-1.00` | **`+2.00` (`+4.88 pp`)** |
| `A1_cheap_nostack` | 41 | `+2.67` | `-0.33` | **`+2.33` (`+5.69 pp`)** |
| `A2_cheap_lexical` | 41 | `+1.33` | `-1.00` | **`+0.33` (`+0.81 pp`)** |
| `A2_cheap_lexical_nostack` | 41 | `+2.00` | `-0.33` | **`+1.67` (`+4.07 pp`)** |
| `A3_cheap_struct` | 41 | `+2.00` | `-1.00` | **`+1.00` (`+2.44 pp`)** |
| `A3v2_cheap_struct_nostack` | 41 | `+1.67` | `-0.00` | **`+1.67` (`+4.07 pp`)** |
| `A3v2_cheap_struct_stack` | 41 | `+1.33` | `-0.00` | **`+1.33` (`+3.25 pp`)** |
| `A3v3_scope_complete_nostack` | 41 | `+4.00` | `-0.67` | **`+3.33` (`+8.13 pp`)** |
| `A3v3_scope_complete_stack` | 41 | `+4.67` | `-1.00` | **`+3.67` (`+8.94 pp`)** |
| `A4_strong_stack` | 41 | `+0.67` | `-2.00` | **`-1.33` (`-3.25 pp`)** |
| `A5_strong_struct` | 41 | `+0.00` | `-1.67` | **`-1.67` (`-4.07 pp`)** |
| `A6_oracle_ctx_diag` | 41 | `+5.33` | `-0.67` | **`+4.67` (`+11.38 pp`)** |

## 2d. Astra Locked Dev Graduation Gate (`>= +5.0 pp` vs EACH of Matched Default & Lexical + LORO)

| Candidate Setting | Δ vs Def | Δ vs Lex | Min LORO (Def/Lex) | Mean Slice Tok | Paired SD (Def/Lex) | Confirm D1 `n` (80%@5pp) | Graduates? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `v2_stack` (`A3v2_cheap_struct_stack`) | **`+0.81 pp`** | **`+2.44 pp`** | `-1.67 / -1.67` | `1004` | `0.139 / 0.156` | `48 / 61` | FAIL |
| `v3_nostack` (`A3v3_scope_complete_nostack`) | **`+2.44 pp`** | **`+4.06 pp`** | `+0.85 / +0.98` | `470` | `0.173 / 0.238` | `75 / 141` | FAIL |
| `v3_stack` (`A3v3_scope_complete_stack`) | **`+6.50 pp`** | **`+8.13 pp`** | `+4.90 / +6.67` | `470` | `0.261 / 0.245` | `168 / 149` | **PASS** |

## 3. Stratified D2 Verification (`regression_degenerate` × `orig_repro_valid`)

| Stratum | Tasks | `V0_accept` | `V1_verify_more` | Δ (pp) | `V1` Caught FP Trials |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `deg=False|repro_valid=False` | 3 | `100.0%` | `100.0%` | `+0.0` | 4/9 |
| `deg=False|repro_valid=True` | 9 | `88.9%` | `85.2%` | `-3.7` | 12/27 |
| `deg=True|repro_valid=False` | 1 | `0.0%` | `66.7%` | `+66.7` | 2/3 |
| `deg=True|repro_valid=True` | 1 | `0.0%` | `0.0%` | `+0.0` | 0/3 |

## 4. Key Causal Contrasts (Paired Cluster Sign-Flip + BCa 95% CI + TOST)

| Contrast | Arm A vs Arm B | `m` | Mean Δ | Two-Sided `p` | BCa 95% CI | Formal Classification |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `traceback_causal_value` | `A0_cheap_stack` vs `A1_cheap_nostack` | 41 | **`-3.25 pp`** | `0.5312` | `[-13.0, +1.6]` | Practical Gain Ruled Out (Upper < +5pp) |
| `struct_vs_lexical_same_budget` | `A3_cheap_struct` vs `A2_cheap_lexical` | 41 | **`+1.63 pp`** | `0.6875` | `[-2.4, +5.7]` | Inconclusive (CI spans 0 and +5pp) |
| `struct_vs_default_stack` | `A3_cheap_struct` vs `A0_cheap_stack` | 41 | **`+0.00 pp`** | `1.0000` | `[-5.7, +4.9]` | Practical Gain Ruled Out (Upper < +5pp) |
| `struct_v2_vs_lexical_same_budget` | `A3v2_cheap_struct_stack` vs `A2_cheap_lexical` | 41 | **`+2.44 pp`** | `0.5312` | `[-1.6, +8.1]` | Inconclusive (CI spans 0 and +5pp) |
| `struct_v2_vs_default_stack` | `A3v2_cheap_struct_stack` vs `A0_cheap_stack` | 41 | **`+0.81 pp`** | `1.0000` | `[-4.9, +4.1]` | Equivalent within +/-5pp (TOST) |
| `struct_v2_vs_struct_v1` | `A3v2_cheap_struct_stack` vs `A3_cheap_struct` | 41 | **`+0.81 pp`** | `1.0000` | `[-4.9, +6.5]` | Inconclusive (CI spans 0 and +5pp) |
| `struct_v2_nostack_vs_nostack` | `A3v2_cheap_struct_nostack` vs `A1_cheap_nostack` | 41 | **`-1.63 pp`** | `0.7500` | `[-8.9, +1.6]` | Practical Gain Ruled Out (Upper < +5pp) |
| `struct_v2_nostack_vs_default_stack` | `A3v2_cheap_struct_nostack` vs `A0_cheap_stack` | 41 | **`+1.63 pp`** | `0.8125` | `[-5.7, +7.3]` | Inconclusive (CI spans 0 and +5pp) |
| `scope_v3_stack_vs_default_stack` | `A3v3_scope_complete_stack` vs `A0_cheap_stack` | 41 | **`+6.50 pp`** | `0.1875` | `[+0.0, +16.3]` | Inconclusive (CI spans 0 and +5pp) |
| `scope_v3_stack_vs_lexical_stack` | `A3v3_scope_complete_stack` vs `A2_cheap_lexical` | 41 | **`+8.13 pp`** | `0.0625` | `[+1.6, +17.1]` | Inconclusive (CI spans 0 and +5pp) |
| `retrieval_ceiling_gap_v3_stack` | `A6_oracle_ctx_diag` vs `A3v3_scope_complete_stack` | 41 | **`+2.44 pp`** | `0.6562` | `[-2.4, +10.6]` | Inconclusive (CI spans 0 and +5pp) |
| `scope_v3_nostack_vs_default_nostack` | `A3v3_scope_complete_nostack` vs `A1_cheap_nostack` | 41 | **`+2.44 pp`** | `0.5625` | `[-2.4, +8.1]` | Inconclusive (CI spans 0 and +5pp) |
| `scope_v3_nostack_vs_lexical_nostack` | `A3v3_scope_complete_nostack` vs `A2_cheap_lexical_nostack` | 41 | **`+4.06 pp`** | `0.4062` | `[-2.4, +12.2]` | Inconclusive (CI spans 0 and +5pp) |
| `scope_v3_nostack_vs_default_stack` | `A3v3_scope_complete_nostack` vs `A0_cheap_stack` | 41 | **`+5.69 pp`** | `0.2031` | `[-0.8, +13.0]` | Inconclusive (CI spans 0 and +5pp) |
| `retrieval_ceiling_gap_v3_nostack` | `A6_oracle_ctx_diag` vs `A3v3_scope_complete_nostack` | 41 | **`+3.25 pp`** | `0.4688` | `[-2.4, +10.6]` | Inconclusive (CI spans 0 and +5pp) |
| `retrieval_ceiling_gap_v2` | `A6_oracle_ctx_diag` vs `A3v2_cheap_struct_stack` | 41 | **`+8.13 pp`** | `0.1484` | `[-0.0, +19.5]` | Inconclusive (CI spans 0 and +5pp) |
| `compute_escalation_value` | `A4_strong_stack` vs `A0_cheap_stack` | 41 | **`-5.69 pp`** | `0.2812` | `[-17.9, +0.0]` | Practical Gain Ruled Out (Upper < +5pp) |
| `strong_given_struct` | `A5_strong_struct` vs `A3_cheap_struct` | 41 | **`-6.50 pp`** | `0.1875` | `[-17.9, -1.6]` | Practical Gain Ruled Out (Upper < +5pp) |
| `retrieval_ceiling_gap` | `A6_oracle_ctx_diag` vs `A3_cheap_struct` | 41 | **`+8.94 pp`** | `0.0781` | `[+1.6, +19.5]` | Inconclusive (CI spans 0 and +5pp) |
| `retry_vs_keep_att0` | `A0_cheap_stack` vs `A_STOP_keep_att0` | 41 | **`+2.44 pp`** | `0.6250` | `[-2.4, +10.6]` | Inconclusive (CI spans 0 and +5pp) |
| `d2_verify_more_vs_accept` | `V1_verify_more` vs `V0_accept` | 14 | **`+2.38 pp`** | `1.0000` | `[-4.8, +14.3]` | Inconclusive (CI spans 0 and +5pp) |

## 5. Pre-Registered Option A Intersection-Union Conjunction Test (`A3v3_scope_complete_stack`)

> **Intersection-Union Conjunction Verdict**: `INCONCLUSIVE_PRECISION_LIMITED (CI spans 0 and +5pp)`  
> **Joint IUT `p_one_sided` = `0.0938`** (exact FWER $\alpha=0.05$ with zero multiplicity penalty) | Joint `p_two_sided` = `0.1875`

| Conjunction Component | `m` (D1) | Mean Δ | One-Sided `p` | Two-Sided `p` | BCa 95% CI | Sample-0 Δ (`p_1s`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1: `A3v3_scope_complete_stack` vs `A0_cheap_stack`** | 41 | **`+6.50 pp`** | `0.0938` | `0.1875` | `[+0.0, +16.3]` | `+7.32 pp` (`0.1875`) |
| **C2: `A3v3_scope_complete_stack` vs `A2_cheap_lexical`** | 41 | **`+8.13 pp`** | `0.0312` | `0.0625` | `[+1.6, +17.1]` | `+2.44 pp` (`0.5000`) |

![Step 2 Task x Intervention Heatmap](step2_task_arm_heatmap.svg)
