# Gate G2 Candidate-Selection Ceiling & Prospective Power Feasibility Audit (Zero API Cost)

> **Role & Data Hygiene**: Zero new LLM/API calls. Computed directly from archived paired branch tables on **Dev (`native55`, `N = 55`)** and **Confirm (`N = 196`)**. Confirm-196 is treated strictly as **seen diagnostic data** for G2 feasibility and power sizing (never as an independent confirmation set for any G2 policy).
> **Primary Deployable Endpoint**: All-task paired hidden-correct delivery yield $\Delta = \mathbb{E}[Y(P_1) - Y(P_0)]$, where $Y = 1$ iff the delivered patch passes hidden F2P (abstention = `0`; D2 uses `att0` alone unless replacement is budgeted).

## 1. Exact Hindsight Candidate-Selection Ceiling on Deployable Slates

Baseline $P_0$ picks the first D1 retry passing the frozen visible check; if none pass, we evaluate both fallback rules: `first_retry` (replace failed `att0` with `retry_0`) and `keep_att0` (keep `att0` unless a retry passes the visible check). Hindsight Oracle $P^*$ selects a hidden-correct patch from `[att0] + retry_slate` whenever one exists.

### 1.1 Confirm-196 (`N = 196`: `146` D1 + `50` D2 — Seen Diagnostic)

| Deployable Slate | Fallback | $P_0$ All-Task Yield | Oracle $P^*$ Yield | **Selection Ceiling $\Delta_{\max}$ (All-Task)** | D1 Ceiling | 95% CI (All-Task) | Max Discordance $q_{\max}$ | Full Slate USD/Task |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Slate_A0_k3` | `first_retry` | `36/196` (`18.37%`) | `41/196` (`20.92%`) | **`+2.55 pp`** (`+5`) | `+3.42 pp` | `[+0.51, +4.59] pp` | `0.0255` | `$0.00150` |
| `Slate_A0_k3` | `keep_att0` | `38/196` (`19.39%`) | `41/196` (`20.92%`) | **`+1.53 pp`** (`+3`) | `+2.05 pp` | `[+0.00, +3.57] pp` | `0.0153` | `$0.00150` |
| `Slate_A2_k3` | `first_retry` | `40/196` (`20.41%`) | `43/196` (`21.94%`) | **`+1.53 pp`** (`+3`) | `+2.05 pp` | `[+0.00, +3.57] pp` | `0.0153` | `$0.00193` |
| `Slate_A2_k3` | `keep_att0` | `39/196` (`19.90%`) | `43/196` (`21.94%`) | **`+2.04 pp`** (`+4`) | `+2.74 pp` | `[+0.51, +4.08] pp` | `0.0204` | `$0.00193` |
| `Slate_A3v3_k3` | `first_retry` | `39/196` (`19.90%`) | `42/196` (`21.43%`) | **`+1.53 pp`** (`+3`) | `+2.05 pp` | `[+0.00, +3.57] pp` | `0.0153` | `$0.00172` |
| `Slate_A3v3_k3` | `keep_att0` | `39/196` (`19.90%`) | `42/196` (`21.43%`) | **`+1.53 pp`** (`+3`) | `+2.05 pp` | `[+0.00, +3.06] pp` | `0.0153` | `$0.00172` |
| `Slate_A3v3_k1` | `first_retry` | `39/196` (`19.90%`) | `41/196` (`20.92%`) | **`+1.02 pp`** (`+2`) | `+1.37 pp` | `[+0.00, +2.55] pp` | `0.0102` | `$0.00113` |
| `Slate_A3v3_k1` | `keep_att0` | `39/196` (`19.90%`) | `41/196` (`20.92%`) | **`+1.02 pp`** (`+2`) | `+1.37 pp` | `[+0.00, +2.55] pp` | `0.0102` | `$0.00113` |
| `Slate_Pooled9_Diag_NonAffordable` *(non-affordable)* | `first_retry` | `38/196` (`19.39%`) | `46/196` (`23.47%`) | **`+4.08 pp`** (`+8`) | `+5.48 pp` | `[+1.53, +7.14] pp` | `0.0408` | `$0.00349` |
| `Slate_Pooled9_Diag_NonAffordable` *(non-affordable)* | `keep_att0` | `39/196` (`19.90%`) | `46/196` (`23.47%`) | **`+3.57 pp`** (`+7`) | `+4.79 pp` | `[+1.02, +6.12] pp` | `0.0357` | `$0.00349` |

### 1.2 Dev-55 (`native55`, `N = 55`: `41` D1 + `14` D2 — Development Benchmark)

| Deployable Slate | Fallback | $P_0$ All-Task Yield | Oracle $P^*$ Yield | **Selection Ceiling $\Delta_{\max}$ (All-Task)** | D1 Ceiling | 95% CI (All-Task) | Max Discordance $q_{\max}$ | Full Slate USD/Task |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Slate_A0_k3` | `first_retry` | `27/55` (`49.09%`) | `29/55` (`52.73%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00128` |
| `Slate_A0_k3` | `keep_att0` | `27/55` (`49.09%`) | `29/55` (`52.73%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00128` |
| `Slate_A2_k3` | `first_retry` | `30/55` (`54.55%`) | `30/55` (`54.55%`) | **`+0.00 pp`** (`+0`) | `+0.00 pp` | `[+0.00, +0.00] pp` | `0.0000` | `$0.00169` |
| `Slate_A2_k3` | `keep_att0` | `28/55` (`50.91%`) | `30/55` (`54.55%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00169` |
| `Slate_A3v3_k3` | `first_retry` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00144` |
| `Slate_A3v3_k3` | `keep_att0` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00144` |
| `Slate_A3v3_k1` | `first_retry` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00099` |
| `Slate_A3v3_k1` | `keep_att0` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00099` |
| `Slate_Pooled9_Diag_NonAffordable` *(non-affordable)* | `first_retry` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00288` |
| `Slate_Pooled9_Diag_NonAffordable` *(non-affordable)* | `keep_att0` | `30/55` (`54.55%`) | `32/55` (`58.18%`) | **`+3.64 pp`** (`+2`) | `+4.88 pp` | `[+0.00, +9.09] pp` | `0.0364` | `$0.00288` |

## 2. Where Does the Selection Ceiling Actually Come From? (Recoverable Task Forensic Breakdown)

For the best deployable slate (`Slate_A3v3_k3`, `att0 + 3` retries):
- **Confirm-196 (`first_retry` fallback, `+3` tasks = `+1.53 pp`)**: `{'both_att0_and_retry_correct_but_p0_picked_wrong': 2, 'visible_false_pass_beat_hidden_correct_retry': 1}`
- **Confirm-196 (`keep_att0` fallback, `+3` tasks = `+1.53 pp`)**: `{'visible_false_pass_beat_hidden_correct_retry': 1, 'frozen_check_fn_all_retries_failed_vis': 2}`
- **Dev-55 (`first_retry` fallback, `+2` tasks = `+3.64 pp`)**: `{'both_att0_and_retry_correct_but_p0_picked_wrong': 2}`

Notice a striking zero-cost baseline finding immediately visible in Table 1.1:
- Simply switching $P_0$'s fallback rule from `first_retry` (`39/196 = 19.90%`) to `keep_att0` (`39/196 = 19.90%`) changes baseline yield by **`+0.00 pp`** (`+0` tasks) at `$0` extra cost!

## 3. Prospective Holdout Power & Sample-Size Planning (One-Sided $\alpha = 0.05$, 80% Power)

### 3.1 Anchored on Confirm-196 `Slate_A3v3_k3` (`first_retry`, Ceiling = `+1.53 pp`)

| Scenario | Gain $p_{10}$ | Regress $p_{01}$ | Net $\Delta_{\text{alt}}$ | Discordance $q$ | Required $n$ ($\Delta > 0$) | Est. API USD | Required $n$ ($\Delta > +1.0\text{ pp}$) | Est. API USD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Optimistic (80% ceiling capture, 0.2pp regression) | `+1.22 pp` | `-0.20 pp` | **`+1.02 pp`** | `0.0142` | `834` | `$1.94` | `1517211` | `$3522.96` |
| Strong realistic (60% ceiling capture, 0.3pp regression) | `+0.92 pp` | `-0.30 pp` | **`+0.62 pp`** | `0.0122` | `1966` | `$4.57` | `infeasible (<1pp)` | `—` |
| Moderate realistic (50% ceiling capture, 0.5pp regression) | `+0.77 pp` | `-0.50 pp` | **`+0.27 pp`** | `0.0127` | `11131` | `$25.85` | `infeasible (<1pp)` | `—` |
| Conservative (40% ceiling capture, 0.5pp regression) | `+0.61 pp` | `-0.50 pp` | **`+0.11 pp`** | `0.0111` | `54801` | `$127.25` | `infeasible (<1pp)` | `—` |
| Perfect Oracle Upper Bound (100% capture, 0pp regression) | `+1.53 pp` | `-0.00 pp` | **`+1.53 pp`** | `0.0153` | `398` | `$0.92` | `3316` | `$7.70` |

### 3.2 Anchored on Confirm-196 `Slate_A3v3_k3` (`keep_att0`, Ceiling = `+1.53 pp`)

| Scenario | Gain $p_{10}$ | Regress $p_{01}$ | Net $\Delta_{\text{alt}}$ | Discordance $q$ | Required $n$ ($\Delta > 0$) | Est. API USD | Required $n$ ($\Delta > +1.0\text{ pp}$) | Est. API USD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Optimistic (80% ceiling capture, 0.2pp regression) | `+1.22 pp` | `-0.20 pp` | **`+1.02 pp`** | `0.0142` | `834` | `$1.94` | `1517211` | `$3522.96` |
| Strong realistic (60% ceiling capture, 0.3pp regression) | `+0.92 pp` | `-0.30 pp` | **`+0.62 pp`** | `0.0122` | `1966` | `$4.57` | `infeasible (<1pp)` | `—` |
| Moderate realistic (50% ceiling capture, 0.5pp regression) | `+0.77 pp` | `-0.50 pp` | **`+0.27 pp`** | `0.0127` | `11131` | `$25.85` | `infeasible (<1pp)` | `—` |
| Conservative (40% ceiling capture, 0.5pp regression) | `+0.61 pp` | `-0.50 pp` | **`+0.11 pp`** | `0.0111` | `54801` | `$127.25` | `infeasible (<1pp)` | `—` |
| Perfect Oracle Upper Bound (100% capture, 0pp regression) | `+1.53 pp` | `-0.00 pp` | **`+1.53 pp`** | `0.0153` | `398` | `$0.92` | `3316` | `$7.70` |

### 3.3 Anchored on Dev-55 `Slate_A3v3_k3` (`first_retry`, Ceiling = `+3.64 pp`)

| Scenario | Gain $p_{10}$ | Regress $p_{01}$ | Net $\Delta_{\text{alt}}$ | Discordance $q$ | Required $n$ ($\Delta > 0$) | Est. API USD | Required $n$ ($\Delta > +1.0\text{ pp}$) | Est. API USD |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Optimistic (80% ceiling capture, 0.2pp regression) | `+2.91 pp` | `-0.20 pp` | **`+2.71 pp`** | `0.0311` | `256` | `$0.52` | `641` | `$1.31` |
| Strong realistic (60% ceiling capture, 0.3pp regression) | `+2.18 pp` | `-0.30 pp` | **`+1.88 pp`** | `0.0248` | `427` | `$0.87` | `1938` | `$3.95` |
| Moderate realistic (50% ceiling capture, 0.5pp regression) | `+1.82 pp` | `-0.50 pp` | **`+1.32 pp`** | `0.0232` | `818` | `$1.67` | `13903` | `$28.31` |
| Conservative (40% ceiling capture, 0.5pp regression) | `+1.46 pp` | `-0.50 pp` | **`+0.96 pp`** | `0.0196` | `1318` | `$2.68` | `infeasible (<1pp)` | `—` |
| Perfect Oracle Upper Bound (100% capture, 0pp regression) | `+3.64 pp` | `-0.00 pp` | **`+3.64 pp`** | `0.0364` | `164` | `$0.33` | `312` | `$0.64` |

## 4. D2 False-Pass Rejection Trade-Off (Why Abstention Alone Cannot Raise All-Task Yield)

| Dataset | D2 Internal Passes | True Passes (`TP`) | False Passes (`FP`) | Conditional FDP | False Deliveries / Incoming Task | True Deliveries / Incoming Task |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Dev-55 (`N=55`) | `14` | `11` | `3` | `21.4%` | `5.45%` | `20.00%` |
| Confirm-196 (`N=196`) | `50` | `21` | `29` | `58.0%` | `14.80%` | `10.71%` |

- On Confirm-196, **14.80% of all incoming tasks (`29/196`)** end in a D2 false delivery (`att0` passes internal checks but fails hidden tests), while **10.71% (`21/196`)** are true D2 deliveries.
- Under an abstention-only D2 gate, rejecting a false pass converts `0 -> 0` on all-task yield, while any false alarm on a true pass converts `1 -> 0`. Therefore:
  1. Under **all-task hidden-correct yield** ($Y \in \{0, 1\}$), a G2 probe can only deliver positive gain via **D1 candidate selection** (choosing a hidden-correct patch among `[att0, retry_0..k-1]`) or **D2 reject-and-repair** (generating a replacement patch after catching a false pass).
  2. Under a **risk-sensitive utility** $U = +1 \cdot \text{TP} - \lambda \cdot \text{FP}$ (where abstaining scores `0`), an independent D2 probe that catches fraction $\alpha$ of FPs while falsely rejecting fraction $\beta$ of TPs has positive net utility iff $\lambda > \frac{21 \beta}{29 \alpha} = 0.724 \cdot (\beta / \alpha)$.
