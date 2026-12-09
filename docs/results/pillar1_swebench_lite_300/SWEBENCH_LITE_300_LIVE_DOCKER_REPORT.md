# Official SWE-bench Lite Docker Evaluation Report (full300, N=300/300)

- **Generated UTC**: `2026-12-09T05:41:07.179855+00:00`
- **Protocol**: Strictly **Zero-Oracle** (NO `gold_patch` file hints, NO `test_patch` visibility) + Official `swebench==4.0.4` Docker Grading (`--namespace docker.1ms.run/swebench`, full `FAIL_TO_PASS` + `PASS_TO_PASS`).
- **Frozen Contract SHA-256 (`src/interfaces/schema.py`)**: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`

## 1. Overall Paired Comparison (Official Docker Resolved Rate & Real DashScope Billing)

| Architecture | Resolved | Rate | 95% Wilson CI | Applied | F2P-Pass / P2P-Fail | Avg Steps | Cache Hit | Billed USD | USD / Task | USD / Fix |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `Group_A_SingleAgent` | **39/300** | **13.00%** | [9.7%, 17.3%] | 156 | 2 | 1.00 | 0.0% | `$0.0936` | `$0.00031` | `$0.00240` |
| `NSGA2_Hybrid_Build2_CUR` | **150/300** | **50.00%** | [44.4%, 55.6%] | 266 | 7 | 15.60 | 89.8% | `$1.6576` | `$0.00553` | `$0.01105` |

### Paired Statistical Significance (`NSGA2_Hybrid_Build2_CUR` vs `Group_A_SingleAgent`)
- Build2-only wins (`n10`): **113**, Group_A-only wins (`n01`): **2**, Both (`n11`): **37**, Neither (`n00`): **148**
- Exact two-sided McNemar p-value: **`3.212e-31`**

## 2. Per-Repository Breakdown (All 12 Official Repositories)

| Repository | Tasks | `Group_A_SingleAgent` | `NSGA2_Hybrid_Build2_CUR` | Delta |
|---|---:|---:|---:|---:|
| `astropy/astropy` | 6 | 1/6 (16.7%) | **3/6 (50.0%)** | +2 |
| `django/django` | 114 | 26/114 (22.8%) | **70/114 (61.4%)** | +44 |
| `matplotlib/matplotlib` | 23 | 0/23 (0.0%) | **11/23 (47.8%)** | +11 |
| `mwaskom/seaborn` | 4 | 0/4 (0.0%) | **1/4 (25.0%)** | +1 |
| `pallets/flask` | 3 | 0/3 (0.0%) | **1/3 (33.3%)** | +1 |
| `psf/requests` | 6 | 0/6 (0.0%) | **0/6 (0.0%)** | +0 |
| `pydata/xarray` | 5 | 0/5 (0.0%) | **1/5 (20.0%)** | +1 |
| `pylint-dev/pylint` | 6 | 0/6 (0.0%) | **2/6 (33.3%)** | +2 |
| `pytest-dev/pytest` | 17 | 1/17 (5.9%) | **9/17 (52.9%)** | +8 |
| `scikit-learn/scikit-learn` | 23 | 3/23 (13.0%) | **14/23 (60.9%)** | +11 |
| `sphinx-doc/sphinx` | 16 | 0/16 (0.0%) | **6/16 (37.5%)** | +6 |
| `sympy/sympy` | 77 | 8/77 (10.4%) | **32/77 (41.6%)** | +24 |

![Per-Repo Resolution Chart](swebench_lite_300_per_repo_chart.svg)

## 3. Pillar 3 Real Billing & Pillar 4 Uncertainty-Gated Ontogeny Telemetry
- **Ontogeny routing (`ADAPT` vs `FREE`)**: `{"FREE": 226, "ADAPT": 74}`
- **Real DashScope Prompt Cache Savings**: raw `$5.3182` -> billed `$1.6576` (cache hit **89.8%**)
- **Amortized Full-300 Cost (incl. Stage 1 M=35 Search `$0.5016`)**: `$2.1591` total (`$0.00720/task`)
