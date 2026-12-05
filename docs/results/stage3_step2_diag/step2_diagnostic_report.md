# Stage 3 Step 2 Counterfactual Diagnostic Report

> **Active Shared Snapshots**: `n = 55` (`D1 att0_failed = 41`, `D2 internal_pass = 14`)  
> **Best Fixed Arms**: D1 = `A0_cheap_stack`, D2 = `V1_verify_more`

## 1. Pre-Registered Investment Decision Gates (G1–G4)

| Gate | Status | Key Quantitative Evidence |
| :--- | :--- | :--- |
| **G1 (Routing Headroom)** | `PASS (Proceed to Router)` | Denoised E2E oracle = `+4.85 pp`, 95% CI `[1.82, 8.48]`, Cross-fit learnable = `-1.85` pp (A0 noise floor = `2.50 pp`) |
| **G2 (Verifier Priority)** | `TRIGGERED (Verifier/Selection Priority #1)` | D1 `STOP` FN rate = `39.0%`, D2 `V0` FP rate = `21.4%`, max `oracle@k - sel@1` = `7.14 pp` |
| **G3 (Structural Index)** | `FIX_INDEX_FIRST` | `struct - lexical` = `1.67` pp; `oracle_ctx - struct` = `9.17` pp |
| **G4 (Model Escalation)** | `PRUNE_STRONG_MODEL` | `strong - cheap` = `-5.83` pp; `strong_struct - cheap_struct` = `-6.67` pp |

## 2. Per-Arm Counterfactual Performance (D1 & D2)

| DP::Arm | Tasks | Trials | Task Mean Rate | `oracle@k` | `selected@1` | Gap (`o-s`) | Vis Pass | Vis FP Rate | Mean E2E USD | `$/fix` | Wall P50/P95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `D1::A0_cheap_stack` | 40 | 120 | **`42.5%`** | `45.0%` | `40.0%` | `+5.0pp` | `0.0%` | `0.0%` | `$0.00099` | `$0.00234` | `5.6s/9.0s` |
| `D1::A0_cheap_stack_T0` | 40 | 40 | **`45.0%`** | `45.0%` | `45.0%` | `+0.0pp` | `2.5%` | `0.0%` | `$0.00098` | `$0.00218` | `5.2s/8.4s` |
| `D1::A1_cheap_nostack` | 40 | 120 | **`45.8%`** | `47.5%` | `45.0%` | `+2.5pp` | `3.3%` | `0.0%` | `$0.00098` | `$0.00213` | `5.5s/8.9s` |
| `D1::A2_cheap_lexical` | 40 | 120 | **`40.8%`** | `47.5%` | `47.5%` | `+0.0pp` | `2.5%` | `66.7%` | `$0.00118` | `$0.00289` | `6.1s/9.9s` |
| `D1::A3_cheap_struct` | 40 | 120 | **`42.5%`** | `47.5%` | `45.0%` | `+2.5pp` | `3.3%` | `25.0%` | `$0.00115` | `$0.00271` | `6.3s/9.4s` |
| `D1::A4_strong_stack` | 40 | 120 | **`36.7%`** | `42.5%` | `37.5%` | `+5.0pp` | `1.7%` | `100.0%` | `$0.00374` | `$0.01020` | `6.6s/15.4s` |
| `D1::A5_strong_struct` | 41 | 121 | **`35.0%`** | `36.6%` | `36.6%` | `+0.0pp` | `3.3%` | `100.0%` | `$0.00561` | `$0.01578` | `7.0s/17.2s` |
| `D1::A6_oracle_ctx_diag` | 41 | 121 | **`50.4%`** | `53.7%` | `48.8%` | `+4.9pp` | `9.9%` | `33.3%` | `$0.00110` | `$0.00222` | `6.1s/10.5s` |
| `D1::A_STOP_keep_att0` | 41 | 41 | **`39.0%`** | `39.0%` | `39.0%` | `+0.0pp` | `0.0%` | `0.0%` | `$0.00076` | `$0.00195` | `0.0s/0.0s` |
| `D2::V0_accept` | 14 | 14 | **`78.6%`** | `78.6%` | `78.6%` | `+0.0pp` | `100.0%` | `21.4%` | `$0.00077` | `$0.00098` | `0.0s/0.0s` |
| `D2::V1_verify_more` | 14 | 42 | **`81.0%`** | `85.7%` | `78.6%` | `+7.1pp` | `59.5%` | `28.0%` | `$0.00159` | `$0.00196` | `12.4s/17.8s` |

## 2b. D1 Breakdown by `att0_stage` (Did Retrying Rescue or Destroy Already-Correct Patches?)

| `att0_stage` | Tasks | `A_STOP` | `A0_stack` | `A1_nostack` | `A2_lexical` | `A3_struct` | `A4_strong` | `A5_str+str` | `A6_oracle` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `empty_delta` | 3 | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` |
| `patch_apply` | 1 | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` | `0.0%` |
| `regression_fail` | 12 | `50.0%` | `54.5%` | `57.6%` | `54.5%` | `51.5%` | `48.5%` | `41.7%` | `55.6%` |
| `repro_fail` | 25 | `40.0%` | `44.0%` | `48.0%` | `41.3%` | `45.3%` | `37.3%` | `37.3%` | `56.0%` |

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
| `traceback_causal_value` | `A0_cheap_stack` vs `A1_cheap_nostack` | 40 | **`-3.33 pp`** | `0.5312` | `[-13.3, +1.7]` | Practical Gain Ruled Out (Upper < +5pp) |
| `struct_vs_lexical_same_budget` | `A3_cheap_struct` vs `A2_cheap_lexical` | 40 | **`+1.67 pp`** | `0.6875` | `[-2.5, +5.8]` | Inconclusive (CI spans 0 and +5pp) |
| `struct_vs_default_stack` | `A3_cheap_struct` vs `A0_cheap_stack` | 40 | **`+0.00 pp`** | `1.0000` | `[-5.8, +5.8]` | Inconclusive (CI spans 0 and +5pp) |
| `compute_escalation_value` | `A4_strong_stack` vs `A0_cheap_stack` | 40 | **`-5.83 pp`** | `0.2812` | `[-18.3, +0.0]` | Practical Gain Ruled Out (Upper < +5pp) |
| `strong_given_struct` | `A5_strong_struct` vs `A3_cheap_struct` | 40 | **`-6.67 pp`** | `0.1875` | `[-18.3, -1.7]` | Practical Gain Ruled Out (Upper < +5pp) |
| `retrieval_ceiling_gap` | `A6_oracle_ctx_diag` vs `A3_cheap_struct` | 40 | **`+9.17 pp`** | `0.0781` | `[+1.7, +19.2]` | Inconclusive (CI spans 0 and +5pp) |
| `retry_vs_keep_att0` | `A0_cheap_stack` vs `A_STOP_keep_att0` | 40 | **`+2.50 pp`** | `0.6250` | `[-2.5, +10.8]` | Inconclusive (CI spans 0 and +5pp) |
| `d2_verify_more_vs_accept` | `V1_verify_more` vs `V0_accept` | 14 | **`+2.38 pp`** | `1.0000` | `[-4.8, +14.3]` | Inconclusive (CI spans 0 and +5pp) |

![Step 2 Task x Intervention Heatmap](step2_task_arm_heatmap.svg)
