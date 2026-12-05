# Stage 3 Policy Counterfactual Replay Report (`dev_cross_fitted`, `n = 55`)

> **Best Fixed on Dev**: `{'D1': 'A0_cheap_stack', 'D2': 'V1_verify_more'}`  
> **Online Proxy Calibration on Dev**: Pearson `r = 0.125`, ECE = `0.007`, `proxy_decoupled = True`, `online_value_frozen = True`

## 1. Per-Task Regime Policy Comparison

| Policy | E2E Resolve Rate | Mean E2E USD | `$/fix` | Action Mix / Notes |
| :--- | :---: | :---: | :---: | :--- |
| **R0_Anchor** | **`52.73%`** | `$0.00092` | `$0.00175` | `{'D1:A0_cheap_stack_T0': 40, 'D2:V0_accept': 14, 'D1:A_STOP_keep_att0': 1}` |
| **P0_BestFixed** | **`51.52%`** | `$0.00114` | `$0.00221` | `{'D1:A0_cheap_stack': 40, 'D2:V1_verify_more': 14, 'D1:A_STOP_keep_att0': 1}` |
| **P1_VerifierHeuristic** | **`51.52%`** | `$0.00102` | `$0.00197` | `{'D1:A3_cheap_struct': 23, 'D1:A_STOP_keep_att0': 16, 'D2:V0_accept': 9, 'D2:V1_verify_mor` |
| **P2_VAR_Frozen_WithinRepo** | **`49.09%`** | `$0.00110` | `$0.00224` | `{'D1:A0_cheap_stack': 28, 'D2:V1_verify_more': 11, 'D1:A3_cheap_struct': 8, 'D1:A_STOP_kee` |
| **P2_VAR_Frozen_CrossRepo** | **`49.09%`** | `$0.00110` | `$0.00224` | `{'D1:A0_cheap_stack': 36, 'D2:V1_verify_more': 12, 'D1:A_STOP_keep_att0': 3, 'D1:A3_cheap_` |
| **P3_VAR_Online** | **`51.07%`** | `$0.00109` | `$0.00214` | `streams=10, SD=3.6pp, frozen=True` |
| **Abl_MismatchedHistory** | **`51.07%`** | `$0.00109` | `$0.00214` | `streams=10, SD=3.6pp, frozen=None` |
| **Abl_RandomMatched** | **`51.52%`** | `$0.00110` | `$0.00214` | `{'D1:A0_cheap_stack': 34, 'D2:V1_verify_more': 13, 'D1:A_STOP_keep_att0': 5, 'D1:A3_cheap_` |
| **Abl_StrongFirst** | **`46.67%`** | `$0.00458` | `$0.00982` | `{'D1:A5_strong_struct': 41, 'D2:V1_verify_more': 14}` |

## 2. Pre-Registered Primary Comparisons (Holm-Bonferroni Corrected)

| Primary Hypothesis | `m` | Mean Δ | Raw `p` | **Holm `p`** | BCa 95% CI | Formal Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **H1_P2_CrossRepo_vs_P0** | 55 | **`-2.42 pp`** | `0.5000` | **`1.0000`** | `[-9.7, -1.2]` | Practical Gain Ruled Out (Upper < +5pp) |
| **H2_P3_Online_vs_P2_Init** | 10 | **`-0.12 pp`** | `1.0000` | **`1.0000`** | `[-0.6, +0.0]` | Equivalent within +/-5pp (TOST) |

## 3. Fixed Stream Total Budget Tiers (Cross-Task Resource Allocation Value)

| Budget Tier | Stream Cap (USD) | `R0_Anchor` | `P0_BestFixed` | `P1_Heuristic` | `P2_VAR_CrossRepo` | `Abl_StrongFirst` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `1.00x_R0` | `$0.0508` | `52.7%` | `50.9%` | `52.7%` | **`50.3%`** | `47.9%` |
| `1.25x_R0` | `$0.0635` | `52.7%` | `51.5%` | `51.5%` | **`49.1%`** | `49.1%` |
| `1.50x_R0` | `$0.0762` | `52.7%` | `51.5%` | `51.5%` | **`49.1%`** | `50.3%` |
| `2.00x_R0` | `$0.1016` | `52.7%` | `51.5%` | `51.5%` | **`49.1%`** | `48.5%` |

![Step 3 Pareto Frontier](step3_pareto_frontier.svg)
