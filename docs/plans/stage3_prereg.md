# Stage 3 Pre-Registered Confirmatory Protocol (v3.0-FROZEN — Option A)

> **Working Title**: *Scope-Aware Context Improves Python Repair Retries: A Paired Confirmatory Study from Frozen Agent Snapshots*  
> **Status**: **READY TO FREEZE & GIT-TAG (`v3.0-stage3-prereg-frozen`) BEFORE MINING OR EVALUATING ANY CONFIRM-SET TASK.**  
> **Lead**: `[账号B]` | **Main-Repo Integration & Execution**: `[账号A]`  
> **External Methodological Audit**: `gpt-6.2-astra` (`ASTRA_REVIEW_20261205_STAGE2_STAGE3.md` & `ASTRA_REVIEW_20261205_STEP2_DECISION.md`)  
> **Contract Guard**: `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2` (strictly zero edits)  
> **Channel Guard**: 100% DashScope `OPENAI_API_KEY` (`deepseek-v4.1-flash`); strictly ZERO `GPT_ADVISOR_API_KEY` usage in any evaluation; strictly ZERO writes to `outputs/phase5_eval_cache.json`.

---

## 1. Empirical Grounding on Dev-99 (`native55`, 1,614 Unique Paired Branches, 0 Errors)

All architecture selection, pruning, and power sizing were completed strictly on Dev-99 (`native55`, `n = 55` frozen `Att0Snapshot` records: `41` D1 `att0_failed` + `14` D2 `internal_pass`) BEFORE mining or viewing any Confirmation task.

### 1.1 Directions Formally Pruned on Dev (Not Carried Into Primary Confirmation)
1. **Strong-Model Escalation (Gate G4 — PRUNED)**: Escalating retries to `qwen-max` degraded resolve rate at 12–13× retry cost (`A4_strong_stack = 35.8%`, `-5.69 pp [-17.9, +0.0]` vs `A0_cheap_stack`; `A5_strong_struct = 35.0%`, `-6.50 pp [-17.9, -1.6]` vs `A3_cheap_struct`; 11/8 compile failures).
2. **Cross-Task Learned Routing (Gate G1 Learnable Check — PRUNED)**: Leave-one-repo-out cross-fitted learned routing (`P2_VAR_Frozen_CrossRepo`) underperformed the best fixed arm (`H1 = -1.21 pp [-7.3, +0.0]`, upper CI `< +5.0 pp`).
3. **Online Value Updating from Visible Proxy (Automatic Freeze Guard — VERIFIED)**: Reusing the failed `att0` check on D1 retries decoupled visible pass rate (`0–10%`) from hidden F2P resolution (`39–50%`, Pearson `r = 0.112`). `VisibleProxyCalibrator`'s freeze guard automatically froze both value and cost updates (`online_value_frozen = True`, `H2 = +0.00 pp [+0.0, +0.0]`).
4. **Degenerate-Only D2 Adversarial Verification (Kept Descriptive)**: `D2::V1_verify_more` raised overall D2 resolve rate from `78.6%` (`V0_accept`) to `81.0%` (`+2.38 pp`), rescuing `sqlfluff-9231` (`0% -> 66.7%`) in the `regression_degenerate=True, repro_valid=False` stratum (`n = 1`), while slightly hurting non-degenerate tasks (`88.9% -> 85.2%`) due to `12/27` false alarms. Kept as a descriptive secondary audit rather than a primary confirmatory claim.
5. **Cross-File Cluttered Structural Context (`v1` & `v2` — FAILED Dev Graduation)**: `A3_cheap_struct` (`41.5%`, `+0.00 pp` vs Default) and `A3v2_cheap_struct_stack` (`42.3%`, `+0.81 pp` vs Default, `+2.44 pp` vs Lexical, mean `1,004` slice tokens) failed Astra's locked Dev Graduation Gate (`>= +5.0 pp` vs EACH of matched Default & Lexical) because truncating long target functions and padding remaining budget up to `1,200` tokens with cross-file callers/callees/attributes diluted small-model attention.

### 1.2 Winning Candidate That Passed Astra's Locked Dev Graduation Gate (`v3_stack`)
Eliminating cross-file clutter and providing **complete, untruncated, raw enclosing function scope** in the target file (`build_scope_complete_slice`, `A3v3_scope_complete_stack`, zero leakage, zero external caller/callee padding) simultaneously **passed EVERY criterion of Astra's locked Dev Graduation Rule**:

| Metric (`Dev native55`, `n_D1 = 41`, `k = 3`, `T = 0.7`, `token_cap = 1200`) | `A_STOP_keep_att0` | `A0_cheap_stack` (Default) | `A2_cheap_lexical` (Lexical) | **`A3v3_scope_complete_stack` (LOCKED)** | `A6_oracle_ctx_diag` (Upper Bound) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Task Mean Hidden Resolve Rate | `39.02%` | `41.46%` | `39.84%` | **`47.97%`** | `50.41%` |
| `oracle@3` / `selected@1` | `39.0% / 39.0%` | `43.9% / 39.0%` | `46.3% / 46.3%` | **`51.2% / 46.3%`** | `53.7% / 48.8%` |
| Paired Δ vs `A0_cheap_stack` (Default) | `-2.44 pp` | `—` | `-1.63 pp` | **`+6.50 pp`** (`[+0.0, +16.3]`, **PASS >= +5pp**) | `+8.94 pp` |
| Paired Δ vs `A2_cheap_lexical` (Lexical) | `-0.81 pp` | `+1.63 pp` | `—` | **`+8.13 pp`** (`[+1.6, +17.1]`, **PASS >= +5pp**) | `+10.57 pp` |
| Leave-One-Repo-Out Min Δ (vs Def / vs Lex) | `—` | `—` | `—` | **`+4.90 pp / +6.67 pp`** (0 single-repo dominance) | `—` |
| Per-Repo Δ vs Def / vs Lex (`astropy / requests / sqlfluff / sympy`) | `—` | `—` | `—` | **`+16.7/+33.3`, `+14.3/+9.5`, `+0.0/+0.0`, `+6.3/+9.5`** | `—` |
| Paired Rescues / Regressions vs `A_STOP` | `0 / 0` | `+1.67 / -0.67` (`+2.44pp`) | `+1.33 / -1.00` (`+0.81pp`) | **`+4.67 / -1.00` (`+8.94 pp`)** | `+5.33 / -0.67` (`+11.38pp`) |
| Mean Slice Tokens (`est_tokens`) | `0` | `0` | `1,081` | **`470`** (**-56.5% fewer tokens than Lexical!**) | `~550` |
| Total D1 Retry USD (`123` trials) / E2E `$/fix` | `$0.0000` / `$0.00195` | `$0.0283` / `$0.00239` | `$0.0511` / `$0.00296` | **`$0.0369`** (**-28% vs Lex**) / **`$0.00221`** | `$0.0412` / `$0.00218` |
| Compile Fails / Empty Patches (`123` trials) | `0 / 0` | `1 / 9` | `1 / 8` | **`1 / 9`** | `0 / 5` |

- **Exact Symmetry Guarantee**: Fixing `retry_feedback_mode="full"` across all three active retry arms (`A0_cheap_stack`, `A2_cheap_lexical`, `A3v3_scope_complete_stack`) eliminates any NoStack retriever-isolation ambiguity; all three arms receive the exact same `att0` snapshot, model, temperature, prompt template, and feedback mode, differing **solely** in the same-task context slice.
- **Dev Code Freeze**: `src/evaluation/current_repo_index.py` (`build_scope_complete_slice` and `build_lexical_slice`) and `src/evaluation/dag_llm_evaluator.py` are **FROZEN AS GRADUATED ON DEV** before mining or unsealing Confirm-Set. Zero slicer or prompt edits are permitted after git tag `v3.0-stage3-prereg-frozen`.

---

## 2. Sealed Confirmation Set: Power Sizing, Mining & Anti-Leakage Rules

### 2.1 Empirical Power Sizing (Locked from Dev Paired SDs)
From Dev `native55` (`m = 41` D1 tasks), empirical paired task-difference standard deviations are:
- `sd_def` (`A3v3_scope_complete_stack - A0_cheap_stack`) = **`0.261`** -> one-sided $\alpha = 0.05$, 80% power requires `n_D1 = 168` at $\Delta = +5.0\text{ pp}$ (or **`n_D1 = 100`** at observed $\Delta = +6.5\text{ pp}$).
- `sd_lex` (`A3v3_scope_complete_stack - A2_cheap_lexical`) = **`0.245`** -> one-sided $\alpha = 0.05$, 80% power requires `n_D1 = 149` at $\Delta = +5.0\text{ pp}$ (or **`n_D1 = 57`** at observed $\Delta = +8.1\text{ pp}$).
- Dev `att0` failure yield (`D1` entry rate) = `41 / 55 = 74.5%`.

### 2.2 Locked Mining Specification (`scripts/mine_native_tasks.py`)
- **Per-repo mining quotas** (target **`N_total = 200`** -> expected **`n_D1 ≈ 145–155`**, giving `~92%` power at `+6.5 pp` vs Default, `~99%` power at `+8.1 pp` vs Lexical, and `~76–80%` power even at the conservative `+5.0 pp` SESOI):
  - `sympy = 75`
  - `sqlfluff = 55`
  - `astropy = 45`
  - `requests = 25`
- **Scan parameters**: `--scan-limit 2000 --timeout-sec 45`, chronologically **newest-first** from local repository `HEAD`.
- **Hard sample floor & no-peeking rule**:
  - If any repository exhausts clean deterministic historical commits within `--scan-limit 2000` below its quota, record the exact exhaustion count in `mined_confirm_summary.json` and proceed with the mined pool (hard floor **`N_total >= 120`** / **`n_D1 >= 90`**; if `requests` yields `< 25` within 2,000 commits, optional pre-unsealing quota rebalance ONLY BEFORE running `att0` harvest, adding shortfall to `sympy`/`astropy` to reach `200`).
  - **NEVER peek at `att0` or retry outcomes and add/drop tasks.** Once `confirm_att0_snapshots.jsonl` harvest starts, the Confirm-Set task ID list is permanently sealed.
- **Strict Disjointness & Hygiene Gates (enforced deterministically by `mine_native_tasks.py`)**:
  1. Zero overlap with Dev-99 (`99` tasks) by `fix_commit`, `base_commit`, PR/issue `#`, and `(repo, target_relpath, anchor_hint)` (`file::func`).
  2. Zero path-prefix leakage in `problem_statement` (`<module>` / `<test>` sanitization).
  3. Hard **2× deterministic F2P gate** (`rc == 1` on `base_commit + test_patch`; `py_compile` + `rc == 0` TWICE consecutively on `base_commit + test_patch + gold_patch`, `< 45s` per run).

---

## 3. Locked Confirmatory Experimental Design

### 3.1 Frozen Shared-Snapshot `att0` Harvest
Run `att0` ONCE per Confirm-Set task under frozen workflow `wf_minimal_2stage__g0021` (`localization_mode="oracle_window"`, `enable_repro_test=True`, `strip_synthetic_path_prefix=True`, cheap `deepseek-v4.1-flash`, `stop_after_att0=True`), exporting immutable `outputs/stage3_confirm/confirm_att0_snapshots.jsonl` and `confirm_att0_hidden_eval.jsonl`.

### 3.2 Confirmatory Arms (100% Symmetric Stack Setting, Cheap `deepseek-v4.1-flash` Only)
All D1 arms replay from the byte-identical `Att0Snapshot` with `retry_feedback_mode="full"`, `temperature=0.7`, `k_samples=3`, `token_cap=1200`:

| Decision Point | Arm ID | `k` | `T` | Context Slice | Role in Confirmatory Study |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **D1** (`att0_failed`) | `A3v3_scope_complete_stack` | `3` | `0.7` | `build_scope_complete_slice` (`cap=1200`, zero cross-file padding) | **PRIMARY CANDIDATE** |
| **D1** (`att0_failed`) | `A0_cheap_stack` | `3` | `0.7` | None (default retry + traceback) | **PRIMARY BASELINE 1 (Default)** |
| **D1** (`att0_failed`) | `A2_cheap_lexical` | `3` | `0.7` | `build_lexical_slice` (`cap=1200`) | **PRIMARY BASELINE 2 (Equal-Cap Lexical)** |
| **D1** (`att0_failed`) | `A_STOP_keep_att0` | `1` | `0.0` | Keep `att0_patch` (`$0` retry cost) | **SECONDARY DEPLOYMENT BASELINE** |
| **D2** (`internal_pass`) | `V0_accept` | `1` | `0.0` | Accept `att0_patch` (`$0` extra cost) | **DESCRIPTIVE VERIFIER AUDIT (Exact Confirm FDP)** |

*(Estimated total DashScope API cost for `N = 200`, `n_D1 ≈ 150`: `~$0.15` for `att0` harvest + `~$0.43` for 1,350 D1 retry branches = **`~$0.58` USD total**.)*

### 3.3 Missing / Invalid Output Scoring Rule
- Any 0-token API/network transport failure is retried automatically via checkpointing until `errors == 0`.
- Any model-side compile error, empty diff, or patch-apply failure is retained and scored deterministically as $Y_{i,a,j} = 0$ (never dropped post-hoc!).

---

## 4. Pre-Registered Statistical Inference & Verdict Rules

### 4.1 Primary Confirmatory Test: Intersection-Union Conjunction Test (Zero Multiplicity Penalty)
Unit of analysis: every Confirm-Set task $i \in D_1$ (`att0_failed == True`, `m = n_D1`).  
Per-task arm score: $\bar{Y}_{i,a} = \frac{1}{3}\sum_{j=0}^{2} Y_{i,a,j} \in \{0, \frac{1}{3}, \frac{2}{3}, 1\}$.

We test the **conjunction** that `A3v3_scope_complete_stack` outperforms **BOTH** matched Default (`A0_cheap_stack`) **AND** matched Lexical (`A2_cheap_lexical`):
- **Component C1**: $d_{i,\text{def}} = \bar{Y}_{i,\text{v3}} - \bar{Y}_{i,\text{A0}}$ ($H_{0,\text{def}}: \mathbb{E}[d_{i,\text{def}}] \le 0$ vs $H_{1,\text{def}} > 0$)
- **Component C2**: $d_{i,\text{lex}} = \bar{Y}_{i,\text{v3}} - \bar{Y}_{i,\text{A2}}$ ($H_{0,\text{lex}}: \mathbb{E}[d_{i,\text{lex}}] \le 0$ vs $H_{1,\text{lex}} > 0$)

By the **Intersection-Union Test (IUT; Berger 1982)**, rejecting the composite null $H_0 = H_{0,\text{def}} \cup H_{0,\text{lex}}$ if and only if **BOTH** one-sided exact paired task-cluster sign-flip permutation tests satisfy $p_{\text{1s,def}} < 0.05$ AND $p_{\text{1s,lex}} < 0.05$ (`20,000` Monte Carlo permutations, fixed `seed = 20261205`) strictly controls FWER at exact $\alpha = 0.05$ with zero multiplicity penalty. We additionally report exact **two-sided `p`**, **BCa 95% and 90% CIs**, and **`sample_idx = 0` single-trial sensitivity**.

**Locked Formal Verdict Mapping** (SESOI $\Delta_{\min} = +5.0\text{ pp}$):
1. **`CONFIRMED_PRACTICAL_SUPERIORITY`**: $p_{\text{IUT,1s}} = \max(p_{\text{1s,def}}, p_{\text{1s,lex}}) < 0.05$ AND both point estimates $\hat{\Delta}_{\text{def}} \ge +5.0\text{ pp}$ and $\hat{\Delta}_{\text{lex}} \ge +5.0\text{ pp}$.
2. **`CONFIRMED_STATISTICAL_SUPERIORITY`**: $p_{\text{IUT,1s}} < 0.05$ (statistically positive over both controls, with honest reporting of magnitude if either point estimate is $< +5.0\text{ pp}$).
3. **`PRACTICAL_SUPERIORITY_RULED_OUT`**: At least one 95% BCa CI upper bound $< +5.0\text{ pp}$ (or TOST equivalence within $\pm 5\text{ pp}$).
4. **`INCONCLUSIVE_PRECISION_LIMITED`**: CI spans both $0$ and $+5.0\text{ pp}$; reported candidly as precision-limited without post-hoc sample expansion.

### 4.2 Pre-Registered Secondary & Mechanism Analyses (Reported Alongside Primary)
1. **Deployment Trade-Off vs `A_STOP_keep_att0`**: Exact paired rescues (`0 -> 1`), paired regressions (`1 -> 0`), net task gain, mean E2E USD (`att0 + retry`), `$/fix`, and Wall P50/P95 for every D1 arm.
2. **Confirm-Set Verifier Distortion Audit**: Frozen `att0` confusion matrix (`TP, FP, FN, TN`), **FDP** (`FP / (TP + FP)`), **FOR** (`FN / (FN + TN)`), conventional **FPR** (`FP / (FP + TN)`), conventional **FNR** (`FN / (FN + TP)`), plus visible-vs-hidden correlation on retries.
3. **Mechanism & Robustness Verification**:
   - Mean actual slice `est_tokens` (`A3v3_scope_complete_stack` vs `A2_cheap_lexical`) — testing whether scope-complete slicing wins with *strictly fewer* context tokens.
   - Compile-error and empty-patch rates across arms.
   - Per-repo breakdown and **Leave-One-Repo-Out (LORO)** minimum deltas across `sympy / sqlfluff / astropy / requests`.
   - Two-layer stratification: **Natural Stream** (all Confirm tasks) vs **Pre-Declared Challenge Stratum** (`is_multi_file == True OR exceeds_r35_window == True`).
4. **Auxiliary Zero-Prior Transfer Check (Post-Confirm)**: After sealed Confirm evaluation completes and is archived, run a compact `localization_mode="repo_search"` slice (`30` Confirm tasks, strictly separate report file) comparing `A3v3_scope_complete_stack` vs `A0_cheap_stack` and `A2_cheap_lexical` to test transferability beyond `oracle_window`.
