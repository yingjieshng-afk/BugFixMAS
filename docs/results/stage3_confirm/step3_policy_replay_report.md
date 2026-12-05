# Stage 3 Policy Counterfactual Replay Report (`confirm_sealed`, `n = 196`)

> **Best Fixed on Dev**: `{'D1': 'A1_cheap_nostack', 'D2': 'V1_verify_more'}`  
> **Online Proxy Calibration on Dev**: Pearson `r = 0.096`, ECE = `0.005`, `proxy_decoupled = True`, `online_value_frozen = True`

## 1. Per-Task Regime Policy Comparison

| Policy | E2E Resolve Rate | Mean E2E USD | `$/fix` | Action Mix / Notes |
| :--- | :---: | :---: | :---: | :--- |
| **R0_Anchor** | **`18.54%`** | `$0.00105` | `$0.00567` | `{'D1:A0_cheap_stack': 146, 'D2:V0_accept': 50}` |
| **P0_BestFixed** | **`17.35%`** | `$0.00083` | `$0.00477` | `{'D1:A_STOP_keep_att0': 146, 'D2:V0_accept': 50}` |
| **P1_VerifierHeuristic** | **`18.03%`** | `$0.00094` | `$0.00523` | `{'D1:A_STOP_keep_att0': 82, 'D1:A0_cheap_stack': 64, 'D2:V0_accept': 50}` |
| **P2_VAR_Frozen_WithinRepo** | **`17.18%`** | `$0.00083` | `$0.00484` | `{'D1:A_STOP_keep_att0': 143, 'D2:V0_accept': 50, 'D1:A0_cheap_stack': 3}` |
| **P2_VAR_Frozen_CrossRepo** | **`17.18%`** | `$0.00084` | `$0.00486` | `{'D1:A_STOP_keep_att0': 140, 'D2:V0_accept': 50, 'D1:A0_cheap_stack': 6}` |
| **P3_VAR_Online** | **`17.18%`** | `$0.00084` | `$0.00486` | `streams=8, SD=0.0pp, frozen=True` |
| **Abl_MismatchedHistory** | **`17.18%`** | `$0.00084` | `$0.00486` | `streams=8, SD=0.0pp, frozen=None` |
| **Abl_RandomMatched** | **`17.35%`** | `$0.00084` | `$0.00482` | `{'D1:A_STOP_keep_att0': 142, 'D2:V0_accept': 50, 'D1:A0_cheap_stack': 4}` |
| **Abl_StrongFirst** | **`17.35%`** | `$0.00083` | `$0.00477` | `{'D1:A_STOP_keep_att0': 146, 'D2:V0_accept': 50}` |

## 2. Pre-Registered Primary Comparisons (Holm-Bonferroni Corrected)

| Primary Hypothesis | `m` | Mean Δ | Raw `p` | **Holm `p`** | BCa 95% CI | Formal Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **H1_P2_CrossRepo_vs_P0** | 196 | **`-0.17 pp`** | `1.0000` | **`1.0000`** | `[-0.9, +0.0]` | Equivalent within +/-5pp (TOST) |
| **H2_P3_Online_vs_P2_Init** | 8 | **`+0.00 pp`** | `1.0000` | **`1.0000`** | `[+0.0, +0.0]` | Equivalent within +/-5pp (TOST) |

## 3. Fixed Stream Total Budget Tiers (Cross-Task Resource Allocation Value)

| Budget Tier | Stream Cap (USD) | `R0_Anchor` | `P0_BestFixed` | `P1_Heuristic` | `P2_VAR_CrossRepo` | `Abl_StrongFirst` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `1.00x_R0` | `$0.2060` | `18.5%` | `17.3%` | `18.0%` | **`17.2%`** | `17.3%` |
| `1.25x_R0` | `$0.2575` | `18.5%` | `17.3%` | `18.0%` | **`17.2%`** | `17.3%` |
| `1.50x_R0` | `$0.3090` | `18.5%` | `17.3%` | `18.0%` | **`17.2%`** | `17.3%` |
| `2.00x_R0` | `$0.4121` | `18.5%` | `17.3%` | `18.0%` | **`17.2%`** | `17.3%` |

![Step 3 Pareto Frontier](step3_pareto_frontier.svg)
