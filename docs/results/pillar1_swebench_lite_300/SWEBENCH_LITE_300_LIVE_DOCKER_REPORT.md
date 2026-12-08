# Official SWE-bench Lite Docker Evaluation Report (full300_checkpoint_N102, N=102/300)

- **Generated UTC**: `2026-12-08T15:43:48.716319+00:00`
- **Protocol**: Strictly **Zero-Oracle** (NO `gold_patch` file hints, NO `test_patch` visibility) + Official `swebench==4.0.4` Docker Grading (`--namespace docker.1ms.run/swebench`, full `FAIL_TO_PASS` + `PASS_TO_PASS`).
- **Frozen Contract SHA-256 (`src/interfaces/schema.py`)**: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`

## 1. Overall Paired Comparison (Official Docker Resolved Rate & Real DashScope Billing)

| Architecture | Resolved | Rate | 95% Wilson CI | Applied | F2P-Pass / P2P-Fail | Avg Steps | Cache Hit | Billed USD | USD / Task | USD / Fix |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `Group_A_SingleAgent` | **18/102** | **17.65%** | [11.5%, 26.2%] | 58 | 2 | 1.00 | 0.0% | `$0.0297` | `$0.00029` | `$0.00165` |
| `NSGA2_Hybrid_Build2_CUR` | **60/102** | **58.82%** | [49.1%, 67.9%] | 88 | 3 | 15.50 | 89.7% | `$0.5443` | `$0.00534` | `$0.00907` |

### Paired Statistical Significance (`NSGA2_Hybrid_Build2_CUR` vs `Group_A_SingleAgent`)
- Build2-only wins (`n10`): **43**, Group_A-only wins (`n01`): **1**, Both (`n11`): **17**, Neither (`n00`): **41**
- Exact two-sided McNemar p-value: **`0`**

## 2. Per-Repository Breakdown (All 12 Official Repositories)

| Repository | Tasks | `Group_A_SingleAgent` | `NSGA2_Hybrid_Build2_CUR` | Delta |
|---|---:|---:|---:|---:|
| `astropy/astropy` | 6 | 1/6 (16.7%) | **3/6 (50.0%)** | +2 |
| `django/django` | 86 | 17/86 (19.8%) | **54/86 (62.8%)** | +37 |
| `matplotlib/matplotlib` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `mwaskom/seaborn` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `pallets/flask` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `psf/requests` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `pydata/xarray` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `pylint-dev/pylint` | 1 | 0/1 (0.0%) | **1/1 (100.0%)** | +1 |
| `pytest-dev/pytest` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `scikit-learn/scikit-learn` | 1 | 0/1 (0.0%) | **1/1 (100.0%)** | +1 |
| `sphinx-doc/sphinx` | 1 | 0/1 (0.0%) | **0/1 (0.0%)** | +0 |
| `sympy/sympy` | 1 | 0/1 (0.0%) | **1/1 (100.0%)** | +1 |

![Per-Repo Resolution Chart](swebench_lite_300_per_repo_chart.svg)

## 3. Pillar 3 Real Billing & Pillar 4 Uncertainty-Gated Ontogeny Telemetry
- **Ontogeny routing (`ADAPT` vs `FREE`)**: `{"FREE": 78, "ADAPT": 24}`
- **Real DashScope Prompt Cache Savings**: raw `$1.7358` -> billed `$0.5443` (cache hit **89.7%**)
- **Amortized Full-300 Cost (incl. Stage 1 M=35 Search `$0.5016`)**: `$2.1024` total (`$0.00701/task`)
