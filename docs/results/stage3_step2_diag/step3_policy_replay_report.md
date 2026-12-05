# Stage 3 Policy Counterfactual Replay Report (`dev_cross_fitted`, `n = 55`)

> **Best Fixed on Dev**: `{'D1': 'A1_cheap_nostack', 'D2': 'V1_verify_more'}`  
> **Online Proxy Calibration on Dev**: Pearson `r = 0.096`, ECE = `0.005`, `proxy_decoupled = True`, `online_value_frozen = True`

## 1. Per-Task Regime Policy Comparison

| Policy | E2E Resolve Rate | Mean E2E USD | `$/fix` | Action Mix / Notes |
| :--- | :---: | :---: | :---: | :--- |
| **R0_Anchor** | **`52.73%`** | `$0.00093` | `$0.00176` | `{'D1:A0_cheap_stack_T0': 41, 'D2:V0_accept': 14}` |
| **P0_BestFixed** | **`53.94%`** | `$0.00113` | `$0.00210` | `{'D1:A1_cheap_nostack': 41, 'D2:V1_verify_more': 14}` |
| **P1_VerifierHeuristic** | **`52.73%`** | `$0.00094` | `$0.00178` | `{'D1:A0_cheap_stack': 25, 'D1:A_STOP_keep_att0': 16, 'D2:V0_accept': 9, 'D2:V1_verify_more` |
| **P2_VAR_Frozen_WithinRepo** | **`53.33%`** | `$0.00108` | `$0.00202` | `{'D1:A1_cheap_nostack': 37, 'D2:V1_verify_more': 11, 'D2:V0_accept': 3, 'D1:A_STOP_keep_at` |
| **P2_VAR_Frozen_CrossRepo** | **`52.73%`** | `$0.00108` | `$0.00205` | `{'D1:A1_cheap_nostack': 38, 'D2:V1_verify_more': 12, 'D1:A_STOP_keep_att0': 3, 'D2:V0_acce` |
| **P3_VAR_Online** | **`51.93%`** | `$0.00111` | `$0.00214` | `streams=8, SD=3.3pp, frozen=True` |
| **Abl_MismatchedHistory** | **`51.93%`** | `$0.00111` | `$0.00214` | `streams=8, SD=3.3pp, frozen=None` |
| **Abl_RandomMatched** | **`53.94%`** | `$0.00108` | `$0.00201` | `{'D1:A1_cheap_nostack': 37, 'D2:V1_verify_more': 13, 'D1:A_STOP_keep_att0': 4, 'D2:V0_acce` |
| **Abl_StrongFirst** | **`46.67%`** | `$0.00458` | `$0.00982` | `{'D1:A5_strong_struct': 41, 'D2:V1_verify_more': 14}` |

## 2. Pre-Registered Primary Comparisons (Holm-Bonferroni Corrected)

| Primary Hypothesis | `m` | Mean Δ | Raw `p` | **Holm `p`** | BCa 95% CI | Formal Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **H1_P2_CrossRepo_vs_P0** | 55 | **`-1.21 pp`** | `1.0000` | **`1.0000`** | `[-7.3, +0.0]` | Practical Gain Ruled Out (Upper < +5pp) |
| **H2_P3_Online_vs_P2_Init** | 8 | **`+0.00 pp`** | `1.0000` | **`1.0000`** | `[+0.0, +0.0]` | Equivalent within +/-5pp (TOST) |

## 3. Fixed Stream Total Budget Tiers (Cross-Task Resource Allocation Value)

| Budget Tier | Stream Cap (USD) | `R0_Anchor` | `P0_BestFixed` | `P1_Heuristic` | `P2_VAR_CrossRepo` | `Abl_StrongFirst` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `1.00x_R0` | `$0.0510` | `52.7%` | `50.9%` | `52.7%` | **`53.3%`** | `47.9%` |
| `1.25x_R0` | `$0.0637` | `52.7%` | `53.9%` | `52.7%` | **`52.7%`** | `49.1%` |
| `1.50x_R0` | `$0.0765` | `52.7%` | `53.9%` | `52.7%` | **`52.7%`** | `49.1%` |
| `2.00x_R0` | `$0.1020` | `52.7%` | `53.9%` | `52.7%` | **`52.7%`** | `48.5%` |

![Step 3 Pareto Frontier](step3_pareto_frontier.svg)
