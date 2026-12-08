# Stage 4 Step 2 (Astra Rank 2): 50-Task Unconditioned Blind Paired Pilot

> **Astra Hard Kill-Rule Verdict**: **`KILL_LOOP_EXPANSION`**
> **Blind Sampling Protocol**: `N = 50` unconditioned tasks drawn strictly from the `176` untouched Confirm-196 tasks (`seed = 20261205`, **0 overlap with Triage-20**), stratified proportionally by `(repo, challenge)`. Zero exclusions from denominator (`0` dropped).
> **DashScope-Only Channel**: `deepseek-v4.1-flash` (`OPENAI_API_KEY` only); Equal-Spend Static = sequential `k = 10` `A3v3_scope_complete_stack` (stop on first `visible_pass`, else `att0`).

## 1. Main Paired Comparison & Stratified Results

| Stratum | `Static_STOP` | `Static_ScopeV3` (1-draw) | `Static_EqualSpend` (Deployable `k=10`) | `Static_Oracle@10` (Hindsight) | **`Build2_Interactive_Flash`** | `Delta vs Static1` (95% CI) | `Delta vs EqualSpend` (McNemar) | Marginal `$/extra` (vs St1 / Eq) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Overall (Unconditioned)** (`n=50`) | `20.0%` | `20.0%` (`$0.00107`) | `20.0%` (`$0.00261`) | `24.0%` | **`28.0%`** (`14/50`, `$0.01924`) | **`+8.00 pp`** `[-2.0, +18.7]` | **`+8.00 pp`** (`p_1s=0.1445`) | `$0.22712` / `$0.20789` |
| **Non-Challenge** (`n=28`) | `32.1%` | `32.1%` (`$0.00095`) | `32.1%` (`$0.00221`) | `39.3%` | **`46.4%`** (`13/28`, `$0.01692`) | **`+14.29 pp`** `[-3.6, +33.3]` | **`+14.29 pp`** (`p_1s=0.1445`) | `$0.11179` / `$0.10293` |
| **Challenge (`mf` or `>r35`)** (`n=22`) | `4.5%` | `4.5%` (`$0.00123`) | `4.5%` (`$0.00312`) | `4.5%` | **`4.5%`** (`1/22`, `$0.02220`) | **`+0.00 pp`** `[+0.0, +0.0]` | **`+0.00 pp`** (`p_1s=1.0000`) | `n/a` / `n/a` |
| **Multi-File (`0/28` barrier)** (`n=6`) | `0.0%` | `0.0%` (`$0.00158`) | `0.0%` (`$0.00370`) | `0.0%` | **`0.0%`** (`0/6`, `$0.02387`) | **`+0.00 pp`** `[+0.0, +0.0]` | **`+0.00 pp`** (`p_1s=1.0000`) | `n/a` / `n/a` |

## 2. Per-Repository Breakdown

| Repo | `Static_STOP` | `Static_ScopeV3` (1-draw) | `Static_EqualSpend` (`k=10`) | `Static_Oracle@10` | **`Build2_Interactive_Flash`** | `Delta vs Static1` | `Delta vs EqualSpend` | Marginal `$/extra` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **astropy** (`n=2`) | `0.0%` | `0.0%` (`$0.00120`) | `0.0%` (`$0.00456`) | `0.0%` | **`0.0%`** (`0/2`, `$0.02700`) | **`+0.00 pp`** `[+0.0, +0.0]` | **`+0.00 pp`** (`p_1s=1.0000`) | `n/a` / `n/a` |
| **requests** (`n=1`) | `0.0%` | `0.0%` (`$0.00124`) | `0.0%` (`$0.00176`) | `0.0%` | **`100.0%`** (`1/1`, `$0.01886`) | **`+100.00 pp`** `[+100.0, +100.0]` | **`+100.00 pp`** (`p_1s=0.5000`) | `$0.01762` / `$0.01710` |
| **sqlfluff** (`n=6`) | `0.0%` | `0.0%` (`$0.00109`) | `0.0%` (`$0.00282`) | `0.0%` | **`0.0%`** (`0/6`, `$0.02165`) | **`+0.00 pp`** `[+0.0, +0.0]` | **`+0.00 pp`** (`p_1s=1.0000`) | `n/a` / `n/a` |
| **sympy** (`n=41`) | `24.4%` | `24.4%` (`$0.00106`) | `24.4%` (`$0.00251`) | `29.3%` | **`31.7%`** (`13/41`, `$0.01852`) | **`+7.32 pp`** `[-4.1, +20.3]` | **`+7.32 pp`** (`p_1s=0.2266`) | `$0.23864` / `$0.21886` |

## 3. Build 2 Telemetry, Discordance & Base-Test Regression Safety

- **Paired vs `Static_EqualSpend`**: Rescues = **`+6`**, Regressions = **`-2`** (`p_1s = 0.14453`, `p_2s = 0.28906`)
- **Paired vs `Static_STOP` (`att0`)**: Rescues = **`+6`**, Regressions = **`-2`** (`p_1s = 0.14453`)
- **Expected vs `Static_ScopeV3` (1-draw)**: Expected Rescues = **`+6.0`**, Expected Regressions = **`-2.0`**
- **Newly Broken Pre-Fix Base Tests**: **`2/33`** checked non-empty patches broke any focused base test (total newly broken tests = `2`)
- **Tool Usage & Costs**: `mean_steps = 17.1`, `edits>=1 = 44/50`, `multi_file_edited = 3`, `find_symbol_refs = 44.0%`, `read_base_test = 66.0%`, `ran_pytest = 66.0%`, `test_edits_blocked = 0`
- **Stop Reasons**: `{'max_steps': 21, 'agent_finish': 25, 'no_progress_repeat': 4}`
- **Total Spend**: Build 2 = **`$0.96215`** (`$0.01924/task`, mean wall `47.5s`); Static EqualSpend = `$0.13060` (`$0.00261/task`)

## 4. Per-Task Paired Ledger (`N = 50`)

| Task ID | Repo | Stratum | `att0` | `St_V3(1d)` | `St_Eq(k=10)` | `Ora@10` | **`Build2`** | Steps / Stop | USD | BaseReg |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :---: | :---: |
| `astropy__astropy-c106b194c` | `astropy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0236` | `0` |
| `astropy__astropy-cd26c6412` | `astropy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0304` | `0` |
| `requests__requests-c60389df6` | `requests` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `20 (agent_finish)` | `$0.0189` | `0` |
| `sqlfluff__sqlfluff-8295` | `sqlfluff` | `NC` | `0` | `0.00` | `0` | `0` | fail | `19 (agent_finish)` | `$0.0258` | `0` |
| `sqlfluff__sqlfluff-8529` | `sqlfluff` | `MF` | `0` | `0.00` | `0` | `0` | fail | `19 (agent_finish)` | `$0.0252` | `0` |
| `sqlfluff__sqlfluff-8562` | `sqlfluff` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0175` | `0` |
| `sqlfluff__sqlfluff-8789` | `sqlfluff` | `MF` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0283` | `0` |
| `sqlfluff__sqlfluff-8841` | `sqlfluff` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0196` | `0` |
| `sqlfluff__sqlfluff-9098` | `sqlfluff` | `NC` | `0` | `0.00` | `0` | `0` | fail | `14 (no_progress_repeat)` | `$0.0137` | `0` |
| `sympy__sympy-30141` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `5 (agent_finish)` | `$0.0022` | `0` |
| `sympy__sympy-30591` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (agent_finish)` | `$0.0215` | `0` |
| `sympy__sympy-30605` | `sympy` | `MF` | `0` | `0.00` | `0` | `0` | fail | `20 (agent_finish)` | `$0.0300` | `0` |
| `sympy__sympy-30642` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0204` | `0` |
| `sympy__sympy-30815` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `15 (agent_finish)` | `$0.0090` | `0` |
| `sympy__sympy-30886` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0195` | `0` |
| `sympy__sympy-30895` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0198` | `0` |
| `sympy__sympy-30961` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `20 (max_steps)` | `$0.0170` | `0` |
| `sympy__sympy-31061` | `sympy` | `MF` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0212` | `0` |
| `sympy__sympy-31063` | `sympy` | `NC` | `1` | `0.67` | `1` | `1` | fail | `20 (max_steps)` | `$0.0177` | `1` |
| `sympy__sympy-31166` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `11 (agent_finish)` | `$0.0097` | `0` |
| `sympy__sympy-c07aa2346` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `20 (agent_finish)` | `$0.0225` | `0` |
| `sympy__sympy-c167a6a97` | `sympy` | `NC` | `0` | `0.00` | `0` | `1` | fail | `19 (agent_finish)` | `$0.0186` | `0` |
| `sympy__sympy-c20e9f839` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (agent_finish)` | `$0.0245` | `0` |
| `sympy__sympy-c3218cb5c` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `19 (agent_finish)` | `$0.0216` | `0` |
| `sympy__sympy-c34d402c2` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `10 (agent_finish)` | `$0.0056` | `0` |
| `sympy__sympy-c361db994` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `18 (agent_finish)` | `$0.0189` | `0` |
| `sympy__sympy-c3e21eaf1` | `sympy` | `MF` | `0` | `0.00` | `0` | `0` | fail | `20 (agent_finish)` | `$0.0211` | `0` |
| `sympy__sympy-c430cb25d` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `8 (agent_finish)` | `$0.0051` | `0` |
| `sympy__sympy-c496d7fe2` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0321` | `0` |
| `sympy__sympy-c59a5eaaf` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `10 (agent_finish)` | `$0.0097` | `0` |
| `sympy__sympy-c5ab528a6` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `7 (agent_finish)` | `$0.0041` | `0` |
| `sympy__sympy-c5d5c2469` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `8 (agent_finish)` | `$0.0054` | `0` |
| `sympy__sympy-c66eccd54` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0314` | `0` |
| `sympy__sympy-c6b05e5b5` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | fail | `20 (max_steps)` | `$0.0211` | `0` |
| `sympy__sympy-c7397c7fc` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0269` | `0` |
| `sympy__sympy-c74975569` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `9 (no_progress_repeat)` | `$0.0049` | `0` |
| `sympy__sympy-c7de10299` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `20 (agent_finish)` | `$0.0270` | `0` |
| `sympy__sympy-c836d8879` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0267` | `0` |
| `sympy__sympy-c933d3a07` | `sympy` | `MF` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0175` | `0` |
| `sympy__sympy-c9ae1d006` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0308` | `0` |
| `sympy__sympy-c9fa6372f` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `17 (agent_finish)` | `$0.0166` | `0` |
| `sympy__sympy-caa1004e2` | `sympy` | `NC` | `0` | `0.33` | `0` | `1` | fail | `20 (max_steps)` | `$0.0308` | `0` |
| `sympy__sympy-cb9d3e057` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | **PASS** | `20 (agent_finish)` | `$0.0204` | `0` |
| `sympy__sympy-cc8863f69` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `13 (no_progress_repeat)` | `$0.0160` | `0` |
| `sympy__sympy-cd9c4af96` | `sympy` | `NC` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0309` | `1` |
| `sympy__sympy-ce332ddfe` | `sympy` | `Chal` | `1` | `1.00` | `1` | `1` | **PASS** | `17 (agent_finish)` | `$0.0159` | `0` |
| `sympy__sympy-ced5e2f9b` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (max_steps)` | `$0.0261` | `0` |
| `sympy__sympy-cef9356ec` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `20 (agent_finish)` | `$0.0231` | `0` |
| `sympy__sympy-cf181c657` | `sympy` | `Chal` | `0` | `0.00` | `0` | `0` | fail | `10 (no_progress_repeat)` | `$0.0124` | `0` |
| `sympy__sympy-cf6929b52` | `sympy` | `NC` | `1` | `1.00` | `1` | `1` | **PASS** | `7 (agent_finish)` | `$0.0035` | `0` |
