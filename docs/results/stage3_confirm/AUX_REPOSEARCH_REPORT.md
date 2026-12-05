# Stage 3 §4.2.4 Auxiliary 30-Task Zero-Prior (`repo_search`) Report

> **Protocol**: [stage3_aux_reposearch_protocol.md](../../plans/stage3_aux_reposearch_protocol.md) (`seed = 20261205`, blind stratified sample: `requests=1, astropy=4, sqlfluff=8, sympy=17`)  
> **Status & Interpretation Discipline**: **Exploratory secondary check ONLY** — does **NOT** reopen or overrule the sealed Confirm-196 primary verdict (`PRACTICAL_SUPERIORITY_RULED_OUT`). At `N = 30`, any ordering difference is a descriptive lead, and a null difference is not evidence of transfer equivalence.  
> **Shared Localization Guarantee**: All D1 arms replayed from the byte-identical frozen `repo_search` `Att0Snapshot`. **All localization failures are retained in every denominator.**  
> **Total DashScope API Cost (Search + `att0` + All Retries)**: `$0.1535` USD (`att0` incl. `repo_search`: `$0.0418`, `att0` tokens = `184,290` in / `56,966` out; retries: `$0.1118`; `errors = 0`).

## 1. Zero-Prior Localization & Frozen `att0` Audit (`N = 30`)

- **Target File Hit Rate (`repo_search`)**: **`26/30` (`86.7%`)** | Localization Misses (kept in denominator): **`4/30` (`13.3%`)** (empty candidate list: `0/30`).
- **Decision Split**: `D1 (att0_failed) = 22` (`loc_hit = 18/22`, `loc_miss = 4/22`) | `D2 (internal_pass) = 8` (`loc_hit = 8/8`).
- **Frozen `att0` Confusion (`N = 30`)**: `TP = 3`, `FP = 5`, `FN = 2`, `TN = 20` | `att0` hidden resolve = **`5/30` (`16.7%`)** | **FDP** = `62.5%` | **FOR** = `9.1%`.

## 2. Unconditional Paired D1 & All-30 E2E Outcomes (Localization Failures Included in Denominator)

| Arm (`D1`, `m = 22` tasks) | Unconditional D1 Mean (`draws`) | `oracle@3` | Loc-Hit D1 (`n=18`) | Loc-Miss D1 (`n=4`) | Mean Slice Tok | Empty Patches | All-30 E2E Resolve | Mean 1× Total Tokens (In/Out incl. Search) | Mean 1× Total USD (`$/fix`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A_STOP_keep_att0` | **`9.09%`** (`2/22`) | `9.1%` | `11.1%` | `0.0%` | `0` | `0/22` | **`16.67%`** | `6143 / 1899` | `$0.00139` (`$0.00835`) |
| `A0_cheap_stack` | **`12.12%`** (`8/66`) | `18.2%` | `13.0%` | `8.3%` | `0` | `9/66` | **`18.89%`** | `8387 / 2128` | `$0.00177` (`$0.00937`) |
| `A2_cheap_lexical` | **`16.67%`** (`11/66`) | `27.3%` | `16.7%` | `16.7%` | `952` | `12/66` | **`22.22%`** | `9090 / 2106` | `$0.00186` (`$0.00838`) |
| `A3v3_scope_complete_stack` | **`21.21%`** (`14/66`) | `27.3%` | `22.2%` | `16.7%` | `494` | `16/66` | **`25.56%`** | `8557 / 2095` | `$0.00178` (`$0.00698`) |

## 3. Paired Task-Level Contrasts (Descriptive Only, `m = 22` D1 Tasks)

| Contrast | `m` | Discordant Tasks | Mean Paired Δ | One-Sided `p` | Two-Sided `p` | BCa 95% CI |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `A3v3_vs_A0` | 22 | 4 | **`+9.09 pp`** | `0.0625` | `0.1250` | `[+1.5, +19.7] pp` |
| `A3v3_vs_A2` | 22 | 2 | **`+4.55 pp`** | `0.2500` | `0.5000` | `[+0.0, +13.6] pp` |
| `A3v3_vs_A_STOP` | 22 | 4 | **`+12.12 pp`** | `0.0625` | `0.1250` | `[+3.0, +25.8] pp` |
| `A2_vs_A0` | 22 | 3 | **`+4.55 pp`** | `0.1250` | `0.2500` | `[+0.0, +9.1] pp` |
| `A0_vs_A_STOP` | 22 | 2 | **`+3.03 pp`** | `0.2500` | `0.5000` | `[+0.0, +7.6] pp` |
