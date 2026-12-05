# Stage 3 Pre-Registered Confirmatory Report (`v3.0-FROZEN` — Option A)

> **Protocol Tag**: `v3.0-stage3-prereg-frozen` ([stage3_prereg.md](../../plans/stage3_prereg.md))  
> **Sealed Confirm Pool**: `N = 196` freshly mined 2026 tasks (`sympy = 165 [84.2%]`, `sqlfluff = 22 [11.2%]`, `astropy = 8 [4.1%]`, `requests = 1 [0.5%]`; `88` Challenge tasks with `is_multi_file OR exceeds_r35_window`; zero overlap with Dev-99)  
> **Frozen Shared Snapshots**: `196` `att0` snapshots (`D1 att0_failed = 146`, `D2 internal_pass = 50`; `0` errors)  
> **Branch Table**: `1,510` unique paired branch rows (`438 × 3` active D1 retry draws + `146` `A_STOP` + `50` `V0_accept`; `0` duplicates, `0` zero-token errors)  
> **Total DashScope API Cost (Full Study Execution)**: `$0.6841` USD (`$0.1623` for `196` `att0` harvests + `$0.5217` across all `1,314` active D1 retry draws; 100% `OPENAI_API_KEY` DashScope channel; zero `GPT_ADVISOR_API_KEY`; `src/interfaces/schema.py` SHA-256 unchanged)

---

## 1. Locked Primary Confirmatory Verdict (Section 4.1 — Superiority vs. Margin Equivalence)

- **Inferential Unit**: Task (`m = 146` independent D1 tasks; NOT `438` correlated draws).
- **Primary Estimand**: Expected **single-draw** hidden resolution rate averaged equally over D1 tasks, $\mathbb{E}[\bar{Y}_{i,a}]$ where $\bar{Y}_{i,a} = \frac{1}{3}\sum_{j=0}^{2} Y_{i,a,j}$ estimates the single-retry success probability on task $i$ (distinct from 3-attempt `oracle@3`).
- **Scope of Inference**: Conditional on this tested 2026 Confirm task mixture (heavily concentrated in `sympy`, `84.2%` of D1 tasks) under `oracle_window` localization and `deepseek-v4.1-flash`; equivalence does **not** establish cross-repository uniformity.

> **Formal Pre-Registered Verdict**: **`PRACTICAL_SUPERIORITY_RULED_OUT`**
> 1. **Superiority Test (Intersection-Union Conjunction vs. $0$)**: Failed to reject the composite null $H_{0,\text{sup}}: \Delta_{\text{def}} \le 0 \cup \Delta_{\text{lex}} \le 0$ (**Joint IUT `p_1s = 0.5000`**, `p_2s = 1.0000`). Superiority non-significance alone does *not* rule out practical gains; ruling out $\ge +5.0\text{ pp}$ rests on the margin equivalence tests below.
> 2. **Practical Margin / Equivalence Tests (TOST within $\pm 5.0\text{ pp}$ SESOI)**: **Both** components reject $|\Delta| \ge 5.0\text{ pp}$ at task level (`p_tost = 0.0001` vs Default, `p_tost < 0.0001` vs Lexical; both BCa 95% CI upper bounds strictly $< +5.0\text{ pp}$ and both BCa 90% CIs strictly inside $[-5.0, +5.0]\text{ pp}$).

| Conjunction Component (`D1`, `m = 146` tasks, `438` draws/arm) | Arm A (`draws`) | Arm B (`draws`) | Mean Paired Δ (Task Unit) | Superiority `p_1s` / `p_2s` | Margin `p_upper<5pp` / **TOST `p`** | BCa 90% CI | BCa 95% CI | Sample-0 Sensitivity (`p_1s`, `p_tost`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **C1: `A3v3_scope_complete_stack` vs `A0_cheap_stack`** | `11.42%` (`50/438`) | `10.50%` (`46/438`) | **`+0.91 pp`** | `0.3003` / `0.6006` | `0.0001` / **`0.0001`** | `[-0.91, +3.20] pp` | `[-1.14, +3.88] pp` | `+3.42 pp` (`0.0625`, `0.2073`) |
| **C2: `A3v3_scope_complete_stack` vs `A2_cheap_lexical`** | `11.42%` (`50/438`) | `11.19%` (`49/438`) | **`+0.23 pp`** | `0.5000` / `1.0000` | `<0.0001` / **`<0.0001`** | `[-1.37, +2.05] pp` | `[-1.60, +2.51] pp` | `+1.37 pp` (`0.3438`, `0.0146`) |

---

## 2. Deployment Trade-Off vs `A_STOP_keep_att0` (Section 4.2.1 — Exact Denominators & Cost Boundaries)

- **Cost boundary**: `Mean 1× E2E USD` prices **one deployable run** per incoming task (`att0` on all `196` tasks + `1` retry draw on `146` D1 tasks, i.e., `total_D1_retry_usd / 3`, zero extra spend on `50` D2 tasks). `oracle@3` and `selected@1` require paying for all `3` D1 draws (`3×` retry spend) and are reported diagnostically alongside single-draw task mean.
- **Rescue/Regression unit**: Expected **task counts per single retry draw** out of `m = 146` D1 tasks (NOT percentage points); percentage-point net gain divides net task count by `146`.

| Arm (`D1`, `m = 146` tasks) | Single-Draw Task Mean (`draws`) | `oracle@3` (`tasks`) | `selected@1` (`tasks`) | Gap (`o - s`) | Mean Tasks/Draw: Rescues (`0->1`) / Regressions (`1->0`) | Net Gain vs `A_STOP` (tasks / pp, `p_1s`, 95% CI) | All-196 E2E Single-Draw Resolve (`tasks/196`) | Mean 1× E2E USD (`$/fix`) | Retry Wall P50 / P95 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A_STOP_keep_att0` | `8.90%` (`13/146`) | `8.9%` (`13/146`) | `8.9%` (`13/146`) | `+0.0 pp` | `0.00 / 0.00` | `—` | `17.35%` (`34.00/196`) | `$0.00083` (`$0.00478`) | `0.0s / 0.0s` |
| `A0_cheap_stack` | `10.50%` (`46/438`) | `13.7%` (`20/146`) | `10.3%` (`15/146`) | `+3.4 pp` | `+3.33 / -1.00` | `+2.33` tasks (`+1.60 pp`, `0.1006`, `[-0.2, +4.1]`) | `18.54%` (`36.33/196`) | `$0.00105` (`$0.00567`) | `7.0s / 14.9s` |
| `A2_cheap_lexical` | `11.19%` (`49/438`) | `15.1%` (`22/146`) | `13.0%` (`19/146`) | `+2.0 pp` | `+5.33 / -2.00` | `+3.33` tasks (`+2.28 pp`, `0.0951`, `[-0.5, +5.5]`) | `19.05%` (`37.33/196`) | `$0.00119` (`$0.00627`) | `7.5s / 17.0s` |
| `A3v3_scope_complete_stack` | **`11.42%`** (`50/438`) | `14.4%` (`21/146`) | `12.3%` (`18/146`) | `+2.0 pp` | **`+5.33 / -1.67`** | **`+3.67`** tasks (**`+2.51 pp`**, `0.0696`, `[-0.0, +6.2]`) | **`19.22%`** (`37.67/196`) | `$0.00113` (`$0.00586`) | `8.1s / 17.1s` |
| `D2::V0_accept` (`m = 50`) | `42.00%` (`21/50`) | `42.0%` (`21/50`) | `42.0%` (`21/50`) | `+0.0 pp` | `—` | `—` | *(included above)* | `$0.00082` (`$0.00196`) | `0.0s / 0.0s` |

---

## 3. Confirm-Set Verifier Distortion Audit (Section 4.2.2 — Measured Diagnostic Finding)

*(Note: Verifier distortion is reported as an independently measured diagnostic property of the workflow's visible checks, NOT as a causal explanation for the G1 context null.)*

1. **Frozen `att0` Confusion Matrix (`N = 196` tasks)**:
   - `TP = 21`, `FP = 29`, `FN = 13`, `TN = 133`
   - **FDP** (`FP / (TP + FP)`) = **`58.0%`** (`29/50` internally passing patches fail hidden F2P tests)
   - **FOR** (`FN / (FN + TN)`) = **`8.9%`** (`13/146` internally failing patches actually pass hidden F2P tests)
   - Conventional **FPR** (`FP / (FP + TN)`) = **`17.9%`** (`29/162`)
   - Conventional **FNR** (`FN / (FN + TP)`) = **`38.2%`** (`13/34`)
2. **D1 Retry Visible-Check Decoupling (`1,314` active retry draws pooled across 3 arms)**:
   - Visible pass rate = `10.12%` (`133/1,314`), of which `TP = 32` and `FP = 101` -> **Retry FDP = `75.9%`** (`A0: 81.8% [27/33]`, `A2: 76.1% [35/46]`, `A3v3: 72.2% [39/54]`).
   - Pooled visible-vs-hidden Pearson correlation = **`r = +0.140`** (`A0: +0.072`, `A2: +0.138`, `A3v3: +0.193`).
3. **Policy Replay & Online Freeze Guard (`step3_policy_replay_report.md`)**:
   - Gate G1 (`STOP`): Denoised E2E oracle routing headroom = **`+1.36 pp`** (95% CI `[+0.34, +2.89]`, strictly `< +5 pp`).
   - Learned cross-repo routing (`H1_P2_CrossRepo_vs_P0`): **`-0.17 pp`** (Holm `p = 1.0000`, 95% CI `[-0.9, +0.0]`, TOST-equivalent).
   - Online value updating (`H2_P3_Online_vs_P2_Init`): **`+0.00 pp`** (`online_value_frozen = True` abstained from updating under decoupled visible proxy).

---

## 4. Mechanism & Robustness Breakdown (Section 4.2.3 — Descriptive Outcome Ledger)

### 4.1 Context Efficiency & Failure Mode Profile (`D1`, `438` draws/arm)

| Arm | Mean (Median) Slice `est_tokens` | Mean Prompt In / Out Tokens | Total D1 Retry USD (`438` draws) | `empty_patch` | `compile_failed` | `test_failed` | `error` / `timeout` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A0_cheap_stack` | `0.0` (`0`) | `1,541 / 298` | `$0.1311` | `73` (`16.7%`) | `6` (`1.4%`) | `305` | `8 / 0` |
| `A2_cheap_lexical` | `1,078.7` (`1,088`) | `2,872 / 320` | `$0.2154` | `68` (`15.5%`) | `2` (`0.5%`) | `310` | `8 / 1` |
| `A3v3_scope_complete_stack` | **`519.9` (`454`)** (**-51.8% vs Lex**) | `2,171 / 343` | **`$0.1752`** (**-18.6% vs Lex**) | **`49` (`11.2%`)** (**-32.9% vs A0**) | `9` (`2.1%`) | `323` | `6 / 1` |

- **Measured efficiency result**: `A3v3_scope_complete_stack` matched equal-cap `A2_cheap_lexical` within ±5 pp (`+0.23 pp`, `50/438` vs `49/438`) using **51.8% fewer slice tokens** and **18.6% lower retry API spend**, while reducing empty patches by **32.9%** vs Default (`49` vs `73`).

### 4.2 Two-Layer Pre-Declared Stratification (`is_multi_file OR exceeds_r35_window`) — Exact Draw Ledger

| Stratum | `att0` Resolve (All `196`) | `n_D1` (`draws/arm`) | `A_STOP` (`tasks`) | `A0_stack` (`draws`) | `A2_lexical` (`draws`) | `A3v3_scope` (`draws`) | Δ vs Def (`p_1s`, 95% CI) | Δ vs Lex (`p_1s`, 95% CI) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Natural Stream (All)** | `34/196` (`17.35%`) | `146` (`438`) | `8.90%` (`13/146`) | `10.50%` (`46/438`) | `11.19%` (`49/438`) | `11.42%` (`50/438`) | `+0.91 pp` (`0.300`, `[-1.1, +3.9]`) | `+0.23 pp` (`0.500`, `[-1.6, +2.5]`) |
| **Challenge (`multi_file OR >r35`)** | `3/88` (`3.41%`) | `80` (`240`) | `2.50%` (`2/80`) | `2.92%` (`7/240`) | `3.75%` (`9/240`) | `3.75%` (`9/240`) | `+0.83 pp` (`0.250`, `[+0.0, +2.1]`) | `+0.00 pp` (`0.750`, `[-1.7, +0.8]`) |
| — Sub: `exceeds_r35_window=True` | `3/88` (`3.41%`) | `80` (`240`) | `2.50%` (`2/80`) | `2.92%` (`7/240`) | `3.75%` (`9/240`) | `3.75%` (`9/240`) | `+0.83 pp` (`0.250`, `[+0.0, +2.1]`) | `+0.00 pp` (`0.750`, `[-1.7, +0.8]`) |
| — Sub: `is_multi_file=True` | `0/28` (`0.00%`) | `28` (`84`) | `0.00%` (`0/28`) | `0.00%` (`0/84`) | `1.19%` (`1/84`) | `0.00%` (`0/84`) | `+0.00 pp` (`1.000`, `[+0.0, +0.0]`) | `-1.19 pp` (`1.000`, `[-7.1, +0.0]`) |
| **Non-Challenge (`single-file & <=r35`)** | `31/108` (`28.70%`) | `66` (`198`) | `16.67%` (`11/66`) | `19.70%` (`39/198`) | `20.20%` (`40/198`) | `20.71%` (`41/198`) | `+1.01 pp` (`0.430`, `[-3.0, +7.6]`) | `+0.51 pp` (`0.500`, `[-3.0, +5.6]`) |

*(Ledger check: `7 + 39 = 46`, `9 + 40 = 49`, `9 + 41 = 50`. In Non-Challenge, `A3v3` vs `A2` differs by exactly **1 draw** (`41` vs `40` out of `198`), which is sampling noise, not an independently replicated subgroup effect.)*

### 4.3 Per-Repository & Leave-One-Repo-Out (LORO) Breakdown

| Repository | `n_D1` (`draws/arm`) | `A_STOP` (`tasks`) | `A0_stack` (`draws`) | `A2_lexical` (`draws`) | `A3v3_scope` (`draws`) | Δ vs Def | Δ vs Lex | LORO (Drop Repo) Δ Def / Δ Lex |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `sympy` | `123` (`369`) | `7.32%` (`9/123`) | `9.21%` (`34/369`) | `10.84%` (`40/369`) | `10.57%` (`39/369`) | `+1.36 pp` | `-0.27 pp` | `-1.45 pp / +2.90 pp` (`n=23`) |
| `sqlfluff` | `16` (`48`) | `18.75%` (`3/16`) | `18.75%` (`9/48`) | `16.67%` (`8/48`) | `20.83%` (`10/48`) | `+2.08 pp` | `+4.17 pp` | `+0.77 pp / -0.26 pp` (`n=130`) |
| `astropy` | `6` (`18`) | `16.67%` (`1/6`) | `16.67%` (`3/18`) | `5.56%` (`1/18`) | `5.56%` (`1/18`) | `-11.11 pp` | `+0.00 pp` | `+1.43 pp / +0.24 pp` (`n=140`) |
| `requests` | `1` (`3`) | `0.00%` (`0/1`) | `0.00%` (`0/3`) | `0.00%` (`0/3`) | `0.00%` (`0/3`) | `+0.00 pp` | `+0.00 pp` | `+0.92 pp / +0.23 pp` (`n=145`) |

### 4.4 Breakdown by `att0_stage` (`m = 146`)

| `att0_stage` | `n_D1` (`draws/arm`) | `A_STOP` | `A0_stack` | `A2_lexical` | `A3v3_scope` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `compile` | `5` (`15`) | `0.0%` | `26.7%` | `33.3%` | `40.0%` |
| `patch_apply` | `16` (`48`) | `0.0%` | `0.0%` | `0.0%` | `6.2%` |
| `empty_delta` | `23` (`69`) | `0.0%` | `1.4%` | `0.0%` | `0.0%` |
| `regression_fail` | `21` (`63`) | `14.3%` | `15.9%` | `19.0%` | `15.9%` |
| `repro_fail` | `81` (`243`) | `12.3%` | `12.8%` | `13.2%` | `12.8%` |

---

## 5. Descriptive Interpretation & Scope Caveats

1. **Observed Shrinkage from Dev (`+6.50 / +8.13 pp`) to Confirm (`+0.91 / +0.23 pp`)**: On Confirm-196, `att0` baseline resolution was `17.35%` (`34/196`, vs `~50%` on historical Dev-55), and `121/146` (`82.9%`) D1 tasks had zero observed hidden solves across all sampled draws (`25/146` had ≥1 observed solve; `11` discordant tasks for `v3 vs A0`, `10` for `v3 vs A2`). Note that "no observed solve in sampled draws" is not "unsolvable." Both Dev selection optimism (iterating `v1 -> v2 -> v3` on `n_D1 = 41`) and distribution shift (repo concentration + 2026 commit difficulty) are consistent with the observed shrinkage; this study design does not separately identify their individual contributions.
2. **Independent Replicated Measurements**:
   - **Verifier Error Rates**: High visible-check false discovery (`58.0%` on `att0` passes; `75.9%` on pooled D1 retry passes, `r = +0.140`) and high `att0` false negative rate (`38.2%`) were directly observed on Confirm-196.
   - **Token/Cost Parity**: `A3v3_scope_complete_stack` used `51.8%` fewer slice tokens and `18.6%` lower retry spend than `A2_cheap_lexical` while remaining statistically equivalent within ±5 pp (`+0.23 pp`).
   - **Repository Concentration**: `sympy` comprised `84.2%` of Confirm D1 (`123/146`), limiting cross-repository generalizability claims.

---

## 6. Generated Artifacts in This Directory

- [confirm_diagnostic_report.md](confirm_diagnostic_report.md) & [confirm_diagnostic_summary.json](confirm_diagnostic_summary.json)
- [step3_policy_replay_report.md](step3_policy_replay_report.md) & [step3_policy_replay_summary.json](step3_policy_replay_summary.json)
- [confirm_task_arm_heatmap.svg](confirm_task_arm_heatmap.svg) & [step3_pareto_frontier.svg](step3_pareto_frontier.svg)
- [mined_confirm_summary.json](mined_confirm_summary.json)
- Auxiliary Zero-Prior Transfer Slice: [AUX_REPOSEARCH_REPORT.md](AUX_REPOSEARCH_REPORT.md) *(see Section 4.2.4)*
- Gate G2 Selection-Ceiling & Power Feasibility Audit: [G2_FEASIBILITY_AND_POWER_AUDIT.md](G2_FEASIBILITY_AND_POWER_AUDIT.md)
