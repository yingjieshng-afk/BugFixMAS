# Astra Triage Audits 1 & 2: Probe-vs-Gold Adjudication & Prompt Provenance Comparison

> **Cost & Runtime**: `$0.01858` USD across `31` tasks (`21` Confirm D2 hidden-passes + `10` Confirm D2 hidden-failure controls), wall = `335.77s`.

## 1. Audit 2A: Prompt Provenance & Specification Richness (Dev-55 vs Confirm-196)

| Cohort | `n` | Median Chars (`p25–p75`, `max`) | Median Lines | Has Code Example | Has Traceback | Has `#Issue` Ref | `<150ch` Resolve | `150–400ch` Resolve | `>=400ch` Resolve |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dev-35 (Train20+Orig15 SWE-bench/PR)** | `35` | **`263`** (`216–304`, `426`) | `1` | `0/35` (`0.0%`) | `3/35` (`8.6%`) | `16/35` (`45.7%`) | `1/1` (`100.0%`) | `19/32` (`59.4%`) | `0/2` (`0.0%`) |
| **Dev-20 (EXT20 commit-mined)** | `20` | **`150`** (`122–214`, `501`) | `1.0` | `0/20` (`0.0%`) | `0/20` (`0.0%`) | `15/20` (`75.0%`) | `4/9` (`44.4%`) | `3/10` (`30.0%`) | `0/1` (`0.0%`) |
| **Dev-55 (historical)** | `55` | **`233`** (`154–293`, `501`) | `1` | `0/55` (`0.0%`) | `3/55` (`5.5%`) | `31/55` (`56.4%`) | `5/10` (`50.0%`) | `22/42` (`52.4%`) | `0/3` (`0.0%`) |
| **Confirm-196 (mined 2026)** | `196` | **`104`** (`86–226`, `380`) | `1.0` | `0/196` (`0.0%`) | `0/196` (`0.0%`) | `92/196` (`46.9%`) | `20/127` (`15.7%`) | `14/69` (`20.3%`) | `0/0` (`0.0%`) |

## 2. Audit 1: Adjudicating Valid Blind Probes on `(base, att0_patch, gold_patch)`

### 2.1 Confirm D2 Hidden-Passing Patches (`n = 21` tasks — Where Probes Caused 'False Alarms')
- **Task-level breakdown**: `{'vetoed_AND_gold_ALSO_FAILED__OVER_SPECIFIED_PROBE': 15, 'unknown_no_valid_probe': 1, 'accepted_all_probes_passed': 5}`
- **Probe-level breakdown (`35` valid probes)**: `{'fail_att0_AND_fail_gold__PROBE_WRONG_OR_UNSTATED': 21, 'pass_att0_AND_pass_gold__CONSISTENT_PASS': 14}`

### 2.2 Confirm D2 Hidden-Failing Patches (`n = 10` blind controls)
- **Task-level breakdown**: `{'unknown_no_valid_probe': 2, 'vetoed_AND_gold_ALSO_FAILED__OVER_SPECIFIED_PROBE': 4, 'accepted_all_probes_passed': 3, 'vetoed_AND_gold_PASSED__DEFENSIBLE_OR_REAL_GAP': 1}`
- **Probe-level breakdown (`14` valid probes)**: `{'fail_att0_AND_fail_gold__PROBE_WRONG_OR_UNSTATED': 6, 'pass_att0_AND_pass_gold__CONSISTENT_PASS': 6, 'pass_att0_BUT_fail_gold__DIVERGENT_CONTRACT': 1, 'fail_att0_BUT_pass_gold__REAL_DEFECT_MISSED_BY_HIDDEN': 1}`

### 2.3 Detailed Per-Probe Adjudication Ledger (All 21 Hidden-Passing Tasks)

| Task ID | Prompt Chars | Probe # | `att0` Pass? | **`gold_patch` Pass?** | Adjudication | Error on `att0` / `gold` |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- |
| `astropy__astropy-c83ac6576` | `105` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `NotImplementedError: cannot pass 'out' argument to 'take.` |
| `astropy__astropy-c83ac6576` | `105` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `NotImplementedError: cannot pass 'out' argument to 'take.` |
| `sqlfluff__sqlfluff-8460` | `110` | `—` | `—` | `—` | `unknown (0 valid probes)` | — |
| `sympy__sympy-23912` | `185` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Expected 'x mod (2 + 3)', got 'x mod 5'` |
| `sympy__sympy-23912` | `185` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-30815` | `244` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: (5,)` |
| `sympy__sympy-30815` | `244` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Base x missing from cpart: (5, 1)` |
| `sympy__sympy-31001` | `75` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Reconstruction failed: sin(x + y) + cos(x + y) != sin(x0) + cos(x0)` |
| `sympy__sympy-31012` | `104` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `ValueError:` |
| `sympy__sympy-31012` | `104` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: ArrayElementwiseApplyFunc._get_function_fdiff did not preserve the functio` |
| `sympy__sympy-31066` | `80` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: log2 precedence not preserved in power: 'mpmath.log(x)**2/mpmath.log(2)**2` |
| `sympy__sympy-31165` | `101` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Expected two <mi>x</mi> factors, got 0 in: <apply><power/><ci>x</ci><cn>2<` |
| `sympy__sympy-31165` | `101` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Expected a multiplication operator between repeated factors in MathML, but` |
| `sympy__sympy-c094da855` | `380` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError` |
| `sympy__sympy-c094da855` | `380` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: full-rank pinv mismatch: Matrix([[conjugate(a)/(a*conjugate(a) + b*conjuga` |
| `sympy__sympy-c1b69a934` | `71` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `ValueError: powers must be in decreasing order` |
| `sympy__sympy-c1b69a934` | `71` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `ValueError: powers must be in decreasing order` |
| `sympy__sympy-c34d402c2` | `116` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c34d402c2` | `116` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c430cb25d` | `94` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c430cb25d` | `94` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `ValueError: expected an expression convertible to a polynomial in Polynomial ring in x, y ` |
| `sympy__sympy-c4ae9d76a` | `124` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: 0.479425538604203` |
| `sympy__sympy-c4ae9d76a` | `124` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c59a5eaaf` | `226` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c5ab528a6` | `98` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c5ab528a6` | `98` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `ValueError: expected an expression convertible to a polynomial in Polynomial ring in x, y ` |
| `sympy__sympy-c6b05e5b5` | `69` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-c6b05e5b5` | `69` | `#1` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AttributeError: 'tuple' object has no attribute 'isdisjoint'` |
| `sympy__sympy-c8df4e695` | `76` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `AssertionError: Expected factorial(5), got factorial(5)` |
| `sympy__sympy-c8df4e695` | `76` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-cda45ad17` | `243` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-cda45ad17` | `243` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-ce2ca4e6b` | `252` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-cf2c39cb8` | `358` | `#0` | `False` | **`False`** | `PROBE_WRONG_OR_UNSTATED` | `NameError: name 'async_' is not defined` |
| `sympy__sympy-cf2c39cb8` | `358` | `#1` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
| `sympy__sympy-cf6929b52` | `238` | `#0` | `True` | **`True`** | `CONSISTENT_PASS` | `pass` |
