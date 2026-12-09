# Official SWE-bench Lite Docker Evaluation Report (full300, N=300/300)

- **Generated UTC**: `2026-12-09T12:46:34.458702+00:00`
- **Protocol**: Strictly **Zero-Oracle** (NO `gold_patch` file hints, NO `test_patch` visibility) + Official `swebench==4.0.4` Docker Grading (`--namespace docker.1ms.run/swebench`, full `FAIL_TO_PASS` + `PASS_TO_PASS`).
- **Frozen Contract SHA-256 (`src/interfaces/schema.py`)**: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`

## 1. Overall Paired Comparison (Official Docker Resolved Rate & Real DashScope Billing)

| Architecture | Resolved | Rate | 95% Wilson CI | Applied | F2P-Pass / P2P-Fail | Avg Steps | Cache Hit | Billed USD | USD / Task | USD / Fix |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `Group_A_SingleAgent` | **39/300** | **13.00%** | [9.7%, 17.3%] | 156 | 2 | 1.00 | 0.0% | `$0.0936` | `$0.00031` | `$0.00240` |
| `Group_B4_Standard4Stage` | **74/300** | **24.67%** | [20.1%, 29.8%] | 239 | 8 | 4.00 | 0.0% | `$0.4394` | `$0.00146` | `$0.00594` |
| `NSGA2_Hybrid_Build2_CUR` | **150/300** | **50.00%** | [44.4%, 55.6%] | 266 | 7 | 15.60 | 89.8% | `$1.6576` | `$0.00553` | `$0.01105` |
| `Build2_Vanilla_Ablation` | **153/300** | **51.00%** | [45.4%, 56.6%] | 273 | 4 | 16.04 | 90.3% | `$1.5680` | `$0.00523` | `$0.01025` |

### Paired Statistical Significance (Exact Two-Sided McNemar)
- **`NSGA2_Hybrid_Build2_CUR` vs `Group_A_SingleAgent`**: wins `113` : `2` (both=37, neither=148), exact p-value = **`3.212e-31`**
- **`NSGA2_Hybrid_Build2_CUR` vs `Group_B4_Standard4Stage`**: wins `82` : `6` (both=68, neither=144), exact p-value = **`3.771e-18`**
- **`NSGA2_Hybrid_Build2_CUR` vs `Build2_Vanilla_Ablation`**: wins `24` : `27` (both=126, neither=123), exact p-value = **`0.779768`**

## 2. Per-Repository Breakdown (All 12 Official Repositories)

| Repository | Tasks | `Group_A_SingleAgent` | `Group_B4_Standard4Stage` | `NSGA2_Hybrid_Build2_CUR` | `Build2_Vanilla_Ablation` |
|---|---:|---:|---:|---:|---:|
| `astropy/astropy` | 6 | 1/6 (16.7%) | 2/6 (33.3%) | **3/6 (50.0%)** | 3/6 (50.0%) |
| `django/django` | 114 | 26/114 (22.8%) | 42/114 (36.8%) | **70/114 (61.4%)** | 69/114 (60.5%) |
| `matplotlib/matplotlib` | 23 | 0/23 (0.0%) | 6/23 (26.1%) | **11/23 (47.8%)** | 11/23 (47.8%) |
| `mwaskom/seaborn` | 4 | 0/4 (0.0%) | 2/4 (50.0%) | **1/4 (25.0%)** | 2/4 (50.0%) |
| `pallets/flask` | 3 | 0/3 (0.0%) | 1/3 (33.3%) | **1/3 (33.3%)** | 1/3 (33.3%) |
| `psf/requests` | 6 | 0/6 (0.0%) | 0/6 (0.0%) | **0/6 (0.0%)** | 0/6 (0.0%) |
| `pydata/xarray` | 5 | 0/5 (0.0%) | 0/5 (0.0%) | **1/5 (20.0%)** | 1/5 (20.0%) |
| `pylint-dev/pylint` | 6 | 0/6 (0.0%) | 0/6 (0.0%) | **2/6 (33.3%)** | 0/6 (0.0%) |
| `pytest-dev/pytest` | 17 | 1/17 (5.9%) | 4/17 (23.5%) | **9/17 (52.9%)** | 8/17 (47.1%) |
| `scikit-learn/scikit-learn` | 23 | 3/23 (13.0%) | 2/23 (8.7%) | **14/23 (60.9%)** | 16/23 (69.6%) |
| `sphinx-doc/sphinx` | 16 | 0/16 (0.0%) | 1/16 (6.2%) | **6/16 (37.5%)** | 8/16 (50.0%) |
| `sympy/sympy` | 77 | 8/77 (10.4%) | 14/77 (18.2%) | **32/77 (41.6%)** | 34/77 (44.2%) |

![Per-Repo Resolution Chart](swebench_lite_300_per_repo_chart.svg)

## 3. Pillar 3 Real Billing & Pillar 4 Uncertainty-Gated Ontogeny Telemetry
- **Ontogeny routing (`ADAPT` vs `FREE`)**: `{"FREE": 226, "ADAPT": 74}`
- **Real DashScope Prompt Cache Savings**: raw `$5.3182` -> billed `$1.6576` (cache hit **89.8%**)
- **Amortized Full-300 Cost (incl. Stage 1 M=35 Search `$0.5016`)**: `$2.1591` total (`$0.00720/task`)

## 4. Rigor Audit: Holm-Corrected All-Pairs McNemar, 12-Repo Macro-Average & Strict Unseen-270 Sensitivity

| Architecture | Full 300 | 12-Repo Macro-Avg | Non-Django (`N=186`) | Strict Unseen (`N=270`, excl. HardBone-2 30) |
|---|---:|---:|---:|---:|
| `Group_A_SingleAgent` | 39/300 (13.00%) | 5.73% | 13/186 (6.99%) | 36/270 (13.33%) |
| `Group_B4_Standard4Stage` | 74/300 (24.67%) | 19.69% | 32/186 (17.20%) | 66/270 (24.44%) |
| `NSGA2_Hybrid_Build2_CUR` | 150/300 (50.00%) | 38.65% | 80/186 (43.01%) | 135/270 (50.00%) |
| `Build2_Vanilla_Ablation` | 153/300 (51.00%) | 39.37% | 84/186 (45.16%) | 139/270 (51.48%) |

### All-Pairs Exact Two-Sided McNemar Tests (Holm-Bonferroni Corrected across 6 Comparisons)

| Comparison | Wins (`hi : lo`) | `p_raw` | `p_holm` | Interpretation |
|---|---:|---:|---:|---|
| `Build2_Vanilla_Ablation` vs `Group_A_SingleAgent` | `116 : 2` | `4.226e-32` | `2.536e-31` | Highly significant |
| `NSGA2_Hybrid_Build2_CUR` vs `Group_A_SingleAgent` | `113 : 2` | `3.212e-31` | `1.606e-30` | Highly significant |
| `Build2_Vanilla_Ablation` vs `Group_B4_Standard4Stage` | `82 : 3` | `5.295e-21` | `2.118e-20` | Highly significant |
| `NSGA2_Hybrid_Build2_CUR` vs `Group_B4_Standard4Stage` | `82 : 6` | `3.771e-18` | `1.131e-17` | Highly significant |
| `Group_B4_Standard4Stage` vs `Group_A_SingleAgent` | `44 : 9` | `1.221e-06` | `2.442e-06` | Highly significant |
| `Build2_Vanilla_Ablation` vs `NSGA2_Hybrid_Build2_CUR` | `27 : 24` | `0.7798` | `0.7798` | Statistically tied (null) |

### Key Empirical Takeaways (1,200 Official Docker Runs, 0 Errors)
- **Deployment Pareto Ladder**: Single-shot (`13.00%`, `$0.00031/task`) -> 4-Stage Static Pipeline with Container Verify & Review (`24.67%`, `$0.00147/task`, `+11.67 pp`, `p_holm=2.44e-6`, marginal `$0.00988/extra fix`) -> Bounded 18-Step Execution-Guided Interactive Agent (`51.00%`, `$0.00523/task`, `+26.33 pp` over 4-Stage Static, `p_holm=2.12e-20`, marginal `$0.01429/extra fix`).
- **Honest Ablation Finding (`Build2_Vanilla_Ablation` vs `NSGA2_Hybrid_Build2_CUR`)**: Removing the bundled Turn-0 AST briefing, uncertainty-gated ontogeny mode mask (`ADAPT` locked 74 tasks), and explicit regression-guard prompt achieved **statistically indistinguishable resolution (`153/300 = 51.00%` vs `150/300 = 50.00%`, `27:24`, `p_holm=0.780`)** while saving **5.4% API cost (`$1.568` vs `$1.658`, `90.32%` cache hit)** and incurring fewer P2P regressions (`4` vs `7`). This demonstrates that on single-file-dominated SWE-bench Lite, clean execution-guided interaction + prompt caching drives the primary `+26.3 pp` leap over 4-stage static workflows, whereas extra heuristic prompt/mask constraints add token overhead without net resolution gain.
