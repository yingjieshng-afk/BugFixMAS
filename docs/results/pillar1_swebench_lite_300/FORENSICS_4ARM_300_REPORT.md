# SWE-bench Lite 300 × 4-Arm Step 1 Zero-Cost Forensics & Full Reconciliation Report

- **Generated UTC**: `2026-12-09T13:36:14.814235+00:00`
- **Reconciliation Gate**: **1,200 / 1,200 runs reconciled**, `0` missing pairs, `0` eval errors, `100%` billing ledger token-to-USD arithmetic verified (`|delta| < $1e-4`), **no-gold-path input**.

## 1. Reconciled 300 × 4 End-to-End Table & 3-Scenario Counterfactual Cost Replay

| Architecture | Resolved (/300) | Non-Empty & Applied (/300) | F2P-Pass/P2P-Fail | Calls | Input Tok Cache Hit (Token Denom.) | Actual API USD (80% cache disc.) | Moderate Replay (50% disc.) | No-Cache Counterfactual (0% disc.) | Gen Wall Time (min) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `Group_A_SingleAgent` | **39/300 (13.00%)** | 156/300 | 2 | 300 | 0.00% | `$0.0936` (`$0.00031/t`) | `$0.0936` | `$0.0936` | 10.2 |
| `Group_B4_Standard4Stage` | **74/300 (24.67%)** | 239/300 | 8 | 1200 | 0.00% | `$0.4394` (`$0.00146/t`) | `$0.4394` | `$0.4394` | 51.5 |
| `NSGA2_Hybrid_Build2_CUR` | **150/300 (50.00%)** | 266/300 | 7 | 4682 | 89.84% | `$1.6576` (`$0.00553/t`) | `$3.0303` | `$5.3182` | 161.3 |
| `Build2_Vanilla_Ablation` | **153/300 (51.00%)** | 273/300 | 4 | 4813 | 90.32% | `$1.5680` (`$0.00523/t`) | `$2.8712` | `$5.0431` | 162.3 |

![Cost vs Resolution Frontier](swebench_lite_300_cost_frontier_3scenarios.svg)

## 2. All 6 Pairwise Comparisons (Exact McNemar, Paired 95% CI, Holm-Bonferroni)

| Comparison | Wins (`hi : lo`) | Both / Neither | Paired Diff (95% CI) | `p_raw` | `p_holm` |
|---|---:|---:|---|---:|---:|
| `Build2_Vanilla_Ablation` vs `Group_A_SingleAgent` | `116 : 2` | 37 / 145 | +38.00 pp [+32.35, +43.65] | `4.226e-32` | `2.536e-31` |
| `NSGA2_Hybrid_Build2_CUR` vs `Group_A_SingleAgent` | `113 : 2` | 37 / 148 | +37.00 pp [+31.38, +42.62] | `3.212e-31` | `1.606e-30` |
| `Build2_Vanilla_Ablation` vs `Group_B4_Standard4Stage` | `82 : 3` | 71 / 144 | +26.33 pp [+21.10, +31.57] | `5.295e-21` | `2.118e-20` |
| `NSGA2_Hybrid_Build2_CUR` vs `Group_B4_Standard4Stage` | `82 : 6` | 68 / 144 | +25.33 pp [+19.92, +30.75] | `3.771e-18` | `1.131e-17` |
| `Group_B4_Standard4Stage` vs `Group_A_SingleAgent` | `44 : 9` | 30 / 217 | +11.67 pp [+7.10, +16.24] | `1.221e-06` | `2.442e-06` |
| `Build2_Vanilla_Ablation` vs `NSGA2_Hybrid_Build2_CUR` | `27 : 24` | 126 / 123 | +1.00 pp [-3.66, +5.66] | `0.7798` | `0.7798` |

## 3. Full 51-Flip Forensic Audit (`Build2_Vanilla` 27 vs `Full_Bundled` 24) & `ADAPT / FREE` Stratification

### 3.1 Complete Stratified Denominators by Ontogeny Routing Mode (`ADAPT` vs `FREE`)

| Full-Arm Mode Stratum | Tasks | `Build2_Vanilla` | `Full_Bundled` | Vanilla-only : Full-only | Paired Diff (95% CI) | `p_mcnemar` |
|---|---:|---:|---:|---:|---|---:|
| `ADAPT` | 74 | 46/74 (62.2%) | 35/74 (47.3%) | `15 : 4` | +14.86 pp [+3.83, +25.90] | `0.0192` |
| `FREE` | 226 | 107/226 (47.3%) | 115/226 (50.9%) | `12 : 20` | -3.54 pp [-8.42, +1.34] | `0.2153` |

- **AST Mechanism Adoption Telemetry (`Full_Bundled`)**: Turn-0 2-hop cross-file AST briefing injected on **300/300** tasks; on-demand `cross_file_call_chain` tool invoked on **0/300** tasks (resolved: Full `0` vs Vanilla `0`).

### 3.1b Post-Hoc 2×2 Mechanistic Breakdown: Mode Locking (`ADAPT`/`FREE`) × Static Localizer Hit/Miss Gold File

> *Post-hoc error analysis only (gold patch file paths were never exposed at inference time; strictly no-gold-path inputs).*

| Mode Stratum | Static `loc_primary` vs Gold File | Tasks | `Build2_Vanilla` | `Full_Bundled` | `Vanilla : Full` Wins | Paired Diff (95% CI) | `p_mcnemar` | Empty Premature `agent_finish` (Full vs Van) |
|---|---|---:|---:|---:|---:|---|---:|---:|
| `ADAPT` | HIT gold file | 44 | 30/44 (68.2%) | 28/44 (63.6%) | `4 : 2` | +4.55 pp [-6.28, +15.37] | `0.6875` | **0** vs 0 |
| `ADAPT` | **MISS gold file** | 30 | 16/30 (53.3%) | 7/30 (23.3%) | `11 : 2` | +30.00 pp [+9.03, +50.97] | `0.0225` | **10** vs 0 |
| `FREE` | HIT gold file | 89 | 51/89 (57.3%) | 55/89 (61.8%) | `5 : 9` | -4.49 pp [-12.68, +3.69] | `0.4240` | **1** vs 0 |
| `FREE` | **MISS gold file** | 137 | 56/137 (40.9%) | 60/137 (43.8%) | `7 : 11` | -2.92 pp [-8.97, +3.13] | `0.4807` | **0** vs 0 |

### 3.2 First-Observable Divergence Categories Across ALL 51 Flipped Tasks (Zero Cherry-Picking)

| First-Observable Divergence Category (in Losing Arm) | Vanilla Wins (Full Lost, `n=27`) | Full Wins (Vanilla Lost, `n=24`) |
|---|---:|---:|
| `edited_different_file` | 6 | 3 |
| `empty_patch_max_steps_exhausted` | 2 | 5 |
| `empty_patch_no_progress` | 0 | 2 |
| `empty_patch_premature_agent_finish` | 6 | 0 |
| `f2p_passed_but_p2p_regressed` | 3 | 1 |
| `partial_file_overlap_wrong_scope` | 0 | 3 |
| `same_file_max_steps_unfinished` | 5 | 2 |
| `same_file_wrong_patch_logic` | 5 | 8 |

## 4. Leave-One-Repo-Out (12-Repo) Sensitivity Analysis

| Dropped Repo | Remaining `N` | `Group_A` | `Group_B4` | `Full_Bundled` | `Build2_Vanilla` | `Vanilla - B4` (wins) | `Vanilla - Full` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `astropy/astropy` | 294 | 12.9% | 24.5% | 50.0% | **51.0%** | +26.53 pp (`81:3`) | +1.02 pp |
| `django/django` | 186 | 7.0% | 17.2% | 43.0% | **45.2%** | +27.96 pp (`54:2`) | +2.15 pp |
| `matplotlib/matplotlib` | 277 | 14.1% | 24.6% | 50.2% | **51.3%** | +26.71 pp (`77:3`) | +1.08 pp |
| `mwaskom/seaborn` | 296 | 13.2% | 24.3% | 50.3% | **51.0%** | +26.69 pp (`81:2`) | +0.67 pp |
| `pallets/flask` | 297 | 13.1% | 24.6% | 50.2% | **51.2%** | +26.60 pp (`82:3`) | +1.01 pp |
| `psf/requests` | 294 | 13.3% | 25.2% | 51.0% | **52.0%** | +26.87 pp (`82:3`) | +1.02 pp |
| `pydata/xarray` | 295 | 13.2% | 25.1% | 50.5% | **51.5%** | +26.45 pp (`81:3`) | +1.02 pp |
| `pylint-dev/pylint` | 294 | 13.3% | 25.2% | 50.3% | **52.0%** | +26.87 pp (`82:3`) | +1.70 pp |
| `pytest-dev/pytest` | 283 | 13.4% | 24.7% | 49.8% | **51.2%** | +26.51 pp (`78:3`) | +1.42 pp |
| `scikit-learn/scikit-learn` | 277 | 13.0% | 26.0% | 49.1% | **49.5%** | +23.47 pp (`68:3`) | +0.36 pp |
| `sphinx-doc/sphinx` | 284 | 13.7% | 25.7% | 50.7% | **51.1%** | +25.36 pp (`75:3`) | +0.36 pp |
| `sympy/sympy` | 223 | 13.9% | 26.9% | 52.9% | **53.4%** | +26.45 pp (`61:2`) | +0.45 pp |
