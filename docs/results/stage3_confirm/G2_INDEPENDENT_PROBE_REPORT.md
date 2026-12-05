# Stage 3 Gate G2: Independent Blind-to-Patch Behavioral Probe Experiment

> **Design**: Strictly blind-to-patch (`att0_patch` hidden), blind-to-frozen-check (`snap.repro_script` & `feedback_ctx` hidden), zero-test-leakage behavioral probes (`k_probe = 2`, `T = 0.4`, DashScope `deepseek-v4.1-flash`) gated by a 2× deterministic base-failure + script-bug reliability filter (`trusted / suspect / unknown`).
> **Execution**: Total `N = 155` fixed `att0` patches (`55` Dev + `100` Confirm unconditional `[ALL 50 D2 + 50 blind D1]`), total DashScope cost = **`$0.09576` USD**, wall = `1114.79s`, `errors = 0`.

## 1. Confirm-196 Unconditional Cohort (`N = 100`: ALL 50 D2 + 50 Blind D1)

- **Reliability Gate Coverage**: **`83/100` (`83.0%`)** produced ≥1 deterministic, script-bug-free behavioral probe on buggy base; **`17`** abstained (`unknown`). Total probe cost: **`$0.06313`** (`$0.00063`/task).

### Paired Measurement Comparison on Identical Fixed `att0` Patches

| Evaluator (`verdict = strict all-valid-pass`) | Scope (`n`) | `TP / FP / FN / TN` | **FDP** | **FOR** | **FPR** | **FNR** | Accuracy | F1 | Pearson `r` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Frozen Check (original `att0`) | All (`100`) | `21 / 29 / 5 / 45` | `58.0%` | `10.0%` | `39.2%` | `19.2%` | `66.0%` | `0.553` | `+0.365` |
| Independent Probe (`unknown -> frozen`) | All (`100`) | `9 / 15 / 17 / 59` | `62.5%` | `22.4%` | `20.3%` | `65.4%` | `68.0%` | `0.360` | `+0.147` |
| Corroborated D2 Gate (`frozen PASS & probe != suspect`) | All (`100`) | `8 / 14 / 18 / 60` | **`63.6%`** | `23.1%` | `18.9%` | `69.2%` | `68.0%` | `0.333` | `+0.126` |
| Frozen Check *(covered subset)* | Covered (`83`) | `20 / 22 / 4 / 37` | `52.4%` | `9.8%` | `37.3%` | `16.7%` | `68.7%` | `0.606` | `+0.417` |
| Independent Probe *(covered subset)* | Covered (`83`) | `8 / 8 / 16 / 51` | **`50.0%`** | `23.9%` | `13.6%` | `66.7%` | `71.1%` | `0.400` | `+0.227` |

- **Exact Paired McNemar on Hidden-Label Agreement**: All-task (`probe_fb vs frozen`): probe wins `16`, frozen wins `14`, exact two-sided **`p = 0.8555`**; Covered-only (`probe vs frozen`): probe wins `16`, frozen wins `14`, **`p = 0.8555`**.
- **D2 False-Pass Interception (`n = 50`, covered `42`)**: Baseline FDP = `58.0%` (`29/50`). Independent probe flagged **`15/29` (`51.7%`)** of false passes as `suspect` while false-alarming on **`13/21` (`61.9%`)** of true passes -> Post-gate (`!= suspect`) FDP = **`63.6%`** (`14/22`), Strict `trusted`-only FDP = **`50.0%`** (`7/14`), break-even wrong-delivery penalty ratio **`λ* = 0.87`**.
- **D1 Lock-In Rescue (`n = 50`, covered `41`)**: Flipped **`1/5` (`20.0%`)** of frozen-check False Negatives to `trusted`, while flipping **`1/45` (`2.2%`)** of True Negatives to `trusted` (new false passes).

## 2. Dev-55 Full Cohort (`N = 55`: 14 D2 + 41 D1)

- **Reliability Gate Coverage**: **`47/55` (`85.5%`)** produced ≥1 deterministic, script-bug-free behavioral probe on buggy base; **`8`** abstained (`unknown`). Total probe cost: **`$0.03263`** (`$0.00059`/task).

### Paired Measurement Comparison on Identical Fixed `att0` Patches

| Evaluator (`verdict = strict all-valid-pass`) | Scope (`n`) | `TP / FP / FN / TN` | **FDP** | **FOR** | **FPR** | **FNR** | Accuracy | F1 | Pearson `r` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Frozen Check (original `att0`) | All (`55`) | `11 / 3 / 16 / 25` | `21.4%` | `39.0%` | `10.7%` | `59.3%` | `65.5%` | `0.537` | `+0.345` |
| Independent Probe (`unknown -> frozen`) | All (`55`) | `11 / 1 / 16 / 27` | `8.3%` | `37.2%` | `3.6%` | `59.3%` | `69.1%` | `0.564` | `+0.450` |
| Corroborated D2 Gate (`frozen PASS & probe != suspect`) | All (`55`) | `6 / 1 / 21 / 27` | **`14.3%`** | `43.8%` | `3.6%` | `77.8%` | `60.0%` | `0.353` | `+0.280` |
| Frozen Check *(covered subset)* | Covered (`47`) | `11 / 3 / 15 / 18` | `21.4%` | `45.5%` | `14.3%` | `57.7%` | `61.7%` | `0.550` | `+0.305` |
| Independent Probe *(covered subset)* | Covered (`47`) | `11 / 1 / 15 / 20` | **`8.3%`** | `42.9%` | `4.8%` | `57.7%` | `66.0%` | `0.579` | `+0.428` |

- **Exact Paired McNemar on Hidden-Label Agreement**: All-task (`probe_fb vs frozen`): probe wins `7`, frozen wins `5`, exact two-sided **`p = 0.7744`**; Covered-only (`probe vs frozen`): probe wins `7`, frozen wins `5`, **`p = 0.7744`**.
- **D2 False-Pass Interception (`n = 14`, covered `14`)**: Baseline FDP = `21.4%` (`3/14`). Independent probe flagged **`2/3` (`66.7%`)** of false passes as `suspect` while false-alarming on **`5/11` (`45.5%`)** of true passes -> Post-gate (`!= suspect`) FDP = **`14.3%`** (`1/7`), Strict `trusted`-only FDP = **`14.3%`** (`1/7`), break-even wrong-delivery penalty ratio **`λ* = 2.50`**.
- **D1 Lock-In Rescue (`n = 41`, covered `33`)**: Flipped **`5/16` (`31.2%`)** of frozen-check False Negatives to `trusted`, while flipping **`0/25` (`0.0%`)** of True Negatives to `trusted` (new false passes).
## 3. Sensitivity Check: Lenient Any-Valid-Pass Rule (`probe_verdict_any`)

To test whether the Confirm-100 degradation under `strict` (all valid probes must pass) was merely caused by requiring 2-of-2 consensus, we also evaluated `any_pass` (`trusted` if $\ge 1$ valid independent probe passes on `att0_patch`):

| Cohort (`any_pass`) | Covered (`n`) | Probe Covered `FDP` | Probe Covered `FNR` | Probe Covered `F1` | Probe Covered `r` | D2 FP Catch $\alpha$ | D2 TP False Alarm $\beta$ | Post-Gate D2 FDP (`!= suspect`) | All-Task McNemar (`probe_fb vs frozen`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Dev-55 (`N = 55`)** | `47/55` | **`14.3%`** *(vs 21.4%)* | **`30.8%`** *(vs 57.7%)* | **`0.766`** *(vs 0.550)* | **`+0.550`** *(vs +0.305)* | `33.3%` (`1/3`) | **`9.1%`** (`1/11`) | **`16.7%`** *(vs 21.4%)* | `9 vs 2` (`p = 0.0654`) |
| **Confirm-100 (`N = 100`)** | `83/100` | `47.8%` *(vs 52.4%)* | `50.0%` *(vs 16.7%)* | `0.511` *(vs 0.606)* | `+0.318` *(vs +0.417)* | `44.8%` (`13/29`) | **`47.6%`** (`10/21`) | **`59.3%`** *(worse than 58.0%!)* | `15 vs 12` (`p = 0.7011`) |

- **Core Takeaway**: Even under the lenient `any_pass` rule, **Dev-55** shows a large apparent verification jump (`F1 0.550 -> 0.766`, `r +0.305 -> +0.550`, `9 vs 2, p = 0.0654`), whereas **fresh 2026 Confirm-100** still exhibits **worse-than-chance D2 discrimination** (`47.6%` false alarms on true passes vs `44.8%` catch on false passes; post-gate FDP `58.0% -> 59.3%`; `McNemar p = 0.7011`). Cheap blind self-verification suffers the same Dev-to-fresh-commit generalization collapse as retry context engineering.
