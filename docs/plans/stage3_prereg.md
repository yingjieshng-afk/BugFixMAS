# Stage 3 Pre-Registered Experimental Protocol: Verifier-Aware Contract-Evidence Routing (VAR)

> **Status**: Drafted on Dev-99 (`M0/M1`); **MUST be frozen and git-tagged BEFORE executing any Confirm-Set API evaluation.**  
> **Lead**: `[账号B]` | **Execution & Integration**: `[账号A]`  
> **Contract Guard**: `src/interfaces/schema.py` SHA-256 = `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2` (strictly zero edits)  
> **Channel Guard**: 100% DashScope `OPENAI_API_KEY` channel; zero `GPT_ADVISOR_API_KEY` usage in any evaluation; zero writes to `outputs/phase5_eval_cache.json`.

---

## 1. Scientific Objective & Falsifiable Core Thesis

**Central Thesis**:
> In budget-constrained repository-level bug fixing, cross-task experience adds value only to the extent that it alters a post-attempt control decision with genuine remaining headroom—measured **conditional on same-task execution evidence, identical action space, and equalized budget**.

Motivated by our M0 zero-cost audit of Stage 2 (648 trials) and Dev-99 `att0` harvest (99/99 snapshots, `native55 = 55/55`):
1. **Bidirectional Verifier Distortion** dominates prompt-space memory:
   - **False Positives**: `sqlfluff` `att0` internal-pass patches failed hidden F2P at `29/33 (87.9%)` in Stage 2 v2 (`17/29 = 58.6%` non-degenerate `regression_degenerate=False`; `12/29` degenerate/weak-repro), terminating without retry.
   - **False Negatives**: On Dev-99 `native55`, **`16/41 (39.0%)`** of `att0_failed` patches had **already passed hidden F2P** (`repro_fail`: `10/25 = 40.0%` from buggy/overstrict synthesized repros; `regression_fail`: `6/12 = 50.0%` from missing fixtures, pre-existing failures, or behavior-change tests).
2. **Expressibility / Contract Gap**: `11/55 (20.0%)` native gold patches exceed a single `radius=35` (71-line) repair window (e.g., `sqlfluff-9066` 2,056L; `sqlfluff-9084` 3 files / 600L).
3. **Noise-Confounded Apparent Oracle**: Cross-arm unions look large (`+11.4` to `+13.9 pp`), but pairwise discordance is `q = 0.20–0.26` with `~0 pp` net effect (`Exp 10`). All diagnostic headroom MUST subtract a same-action `A0 pass@k` sampling noise floor.

---

## 2. Dataset Partitioning & Anti-Leakage Discipline

### 2.1 Strict Dev vs Sealed Confirm Separation
| Split | Composition | Role | Usage Rule |
|---|---|---|---|
| **Dev-A** | `Stage 2` 27-task stream + `NATIVE_HIST_TRAIN_20` | Architecture design, Step 2 diagnostics, G1–G4 gates, Policy training / calibration | Unrestricted development & ablation |
| **Dev-B (Continuity)** | `NATIVE_HIST_HOLDOUT_35` (**demoted from confirm**) | Longitudinal continuity reference vs Exp 9–22; **NOT** used for confirmatory claims | Never claimed as clean confirmation |
| **Confirm-Sealed** | Freshly mined via `scripts/mine_native_tasks.py` across `sympy / sqlfluff / astropy / requests` (**target ≥ 150**, **hard floor ≥ 100**) | Single-shot confirmatory evaluation of pre-registered primary hypotheses | Sealed until this protocol + router code + hyperparameters are git-tagged; **zero post-hoc architecture changes** |

### 2.2 Deduplication & Temporal Hygiene
- Zero overlap with Dev-99 by `fix_commit`, `base_commit`, PR/issue `#`, and `(repo, target_relpath, anchor_hint)` (`file::func`).
- Mined chronologically **newest-first** from local repository `HEAD` to minimize pretraining contamination and allow temporal-slice reporting.
- Zero path-prefix leakage in `problem_statement` (`<module>` / `<test>` sanitization; no `repo (path/to/file.py):` header).
- Every task must pass the **2× deterministic F2P gate** (`rc == 1` on `base_commit + test_patch`; `py_compile` + `rc == 0` TWICE consecutively on `base_commit + test_patch + gold_patch`, `< 45s` per run).

### 2.3 Two-Layer Benchmark Reporting
All Confirm-Sealed results are reported on two strictly separated layers (never using Challenge scores to represent Natural deployment utility):
- **Layer 1 — Natural Stream**: All Confirm-Sealed tasks in chronological / permuted deployment order.
- **Layer 2 — Pre-Declared Challenge Stratum** (defined strictly by pre-repair / structural task properties, NEVER by "R0 failed"):
  - Multi-file gold (`n_code_files > 1`) OR intra-file hunk span `> 71` lines (`exceeds_r35_window=True`), OR `regression_degenerate=True`, OR `sqlfluff` cross-module/config/reflow tasks.
  - Additionally, **D2 verification results MUST always be stratified by `regression_degenerate=True` vs `regression_degenerate=False`** to separate empty-test-list bypass fixes from genuine weak-repro discrimination.

### 2.4 Information-Flow Non-Leakage Condition
> For every task $t$, the policy decision $a_t$, evidence slice $E_t$, and generated patch $p_t$ must be a deterministic function (given fixed RNG seed) of allowed current-task inputs and licensed feedback from steps $< t$. Holding those inputs and seed fixed, mutating future tasks ($> t$), hidden tests (`test_patch`), or `gold_patch` MUST leave $(a_t, E_t, p_t)$ **byte-for-byte identical**.

Enforced by:
1. Physical isolation of `CurrentRepoIndex` (per-task worktree lifetime, zero `.git` history calls, `is_test_path` + `safe_repo_path` + `blocked_terms` filters).
2. Cross-task `History` stores ONLY abstract pre-decision numeric features, action ID, propensity, licensed visible feedback, cost, and timestamp — **zero file paths, symbol names, source lines, raw tracebacks, or issue text**.
3. Hidden F2P outcome $Y_t$ is held exclusively by the offline evaluator and **NEVER enters online `History`**.
4. Automated verification via Golden Replay byte-identity tests (`test_stage3_snapshot_replay.py`) and zero-leakage tests (`test_current_repo_index.py`, `test_contract_router.py`).

---

## 3. Decision Points, Action Space & Shared-Snapshot Counterfactual Protocol

Every task runs `att0` once under frozen workflow `wf_minimal_2stage__g0021` (`oracle_window` + `repro_tester`, cheap `deepseek-v4.1-flash`) with `stop_after_att0=True`, exporting an immutable `Att0Snapshot`. All downstream arms replay from this **byte-identical `Att0Snapshot`** and charge full `att0_usd` in end-to-end cost.

### 3.1 Decision Point D1 (`snap.att0_failed == True`)
| Action ID | Intervention | Role |
|---|---|---|
| `A_STOP_keep_att0` | Keep `att0_patch`, `$0` retry cost | Exploits ~39% internal False Negatives & protects correct patches from destructive retry |
| `A0_cheap_stack_T0` | Cheap retry + traceback (`T=0.0`, `k=1`) | Continuity anchor matching Stage 2 `R0` |
| `A0_cheap_stack` | Cheap retry + traceback (`T=0.7`, `k=3`) | Default retry + **same-action sampling noise floor** |
| `A1_cheap_nostack` | Cheap retry, traceback withheld (`T=0.7`, `k=3`) | Causal anchor isolating traceback contribution |
| `A2_cheap_lexical` | Cheap retry + traceback + lexical slice (`1200 tok`) | Equal-budget retrieval control vs structural slice |
| `A3_cheap_struct` | Cheap retry + traceback + `CurrentRepoIndex` (`1200 tok`) | Structural contract evidence arm (`2×2` cell) |
| `A4_strong_stack` | `qwen-max` retry + traceback (`T=0.7`, `k=3`) | Compute-escalation arm (`2×2` cell) |
| `A5_strong_struct` | `qwen-max` retry + traceback + `CurrentRepoIndex` (`1200 tok`) | Evidence × Compute synergy arm (`2×2` cell) |
| `A6_oracle_ctx_diag` | Cheap + enclosing buggy bodies of gold-touched functions (**Dev diagnostic ONLY, never enters router**) | Separates retrieval ceiling (`A6 - A3`) from generation ceiling |

### 3.2 Decision Point D2 (`snap.att0_failed == False`, i.e. `internal_pass`)
| Action ID | Intervention | Role |
|---|---|---|
| `V0_accept` | Accept `att0_patch`, `$0` extra cost | Default behavior |
| `V1_verify_more` | Synthesize up to 2 adversarial discriminating repro scripts (`repro_guard_v2=True` + script-bug filter); if a valid repro catches `att0_patch`, trigger 1 cheap retry with new traceback | Targets internal verifier False Positives (stratified by `regression_degenerate`) |

---

## 4. Step 2 Dev-Only Investment Decision Gates (G1–G4)

Evaluated strictly on Dev `native55` (`branch_table.jsonl`) BEFORE finalizing Confirm-Set actions & training:

1. **Gate G1 (Denoised Routing Headroom — Stop Rule)**:
   - Compute denoised action-library oracle advantage:
     $$\Delta_{\text{oracle,denoised}} = P(\exists a \in \mathcal{A}_{\text{prod}}: \bar{Y}_{i,a} > \bar{Y}_{i,a_{\text{best}}}) \text{ or } \mathbb{E}[\max_{a \in \mathcal{A}_{\text{prod}}} \bar{Y}_{i,a} - \bar{Y}_{i,a_{\text{best}}}]$$
     strictly **subtracting** the same-action sampling gain (`A0_cheap_stack` pass@k vs mean@1) and evaluated via **leave-one-family-out cross-fitted learnable gain** (only pre-decision features `x`).
   - **Rule**: If the 95% upper confidence bound of denoised end-to-end oracle advantage (scaled across all tasks, not just failed subset!) is `< +5.0 pp`, **STOP the learned-routing direction** and pivot to the strongest single fixed / verifier-hardening improvement (or report a rigorous negative-boundary paper).
2. **Gate G2 (Verifier / Selection Priority Gate)**:
   - If Dev `internal_false_pass_rate >= 25%` (on `sqlfluff` or overall) OR `internal_false_negative_rate >= 20%` OR `oracle_pass@k - selected_pass@1 >= 8.0 pp`:
     **Verifier-aware D1 `STOP` + D2 `V1_verify_more` (and/or candidate selection) takes Priority #1** inside the VAR router.
3. **Gate G3 (Structural Index Gate)**:
   - If `A6_oracle_ctx_diag - A3_cheap_struct >= +5.0 pp` while `A3_cheap_struct - A2_cheap_lexical < +2.0 pp`: **fix `CurrentRepoIndex` on Dev first** before proceeding to Confirm-Set.
   - If `A3_cheap_struct - A2_cheap_lexical >= +3.0 pp` (or complementary wins on out-of-window tasks): retain `A3_cheap_struct` in the production action set; otherwise drop it to save Confirm-Set budget.
4. **Gate G4 (Model Escalation Gate)**:
   - If `A4_strong_stack - A0_cheap_stack < +2.0 pp` AND `A5_strong_struct - A3_cheap_struct < +2.0 pp` (consistent with Exp 10), **prune strong-model escalation from the production action set** to eliminate wasted cost.

---

## 5. Step 3 Policies, Baselines & Primary Hypotheses

### 5.1 Policies Evaluated via Counterfactual Branch-Table Replay
All policies are evaluated on the exact same frozen `branch_table.jsonl` (Confirm-Set uses pre-registered `sample_idx = 0` for primary paired inference; `sample_idx ∈ {0,1,2}` for variance & pass@k diagnostics):
- **P0 (`BestFixed`)**: Single best fixed action on Dev (and reported alongside `R0` default anchor `A0_cheap_stack_T0` + `V0_accept`).
- **P1 (`VerifierHeuristic`)**: Zero-training rule policy (e.g., `repro_error_unchanged` / missing fixture -> `A_STOP`; `regression_degenerate` or `not repro_valid` on `internal_pass` -> `V1_verify_more`; out-of-window traceback/unresolved relations -> `A3_cheap_struct`).
- **P2 (`VAR_Frozen`)**: Per-action L2-regularized Logistic Regression with Laplace diagonal/full Hessian posterior uncertainty $u(x, a) = \sqrt{x^\top \Sigma_a x}$, choosing:
  $$a^*(x) = \arg\max_{a : C_a \le B_{\text{rem}}} \left\{ \widehat{\Delta P}(Y=1 \mid x, a) - \lambda\,\widehat{\Delta C}(x, a) - \kappa\,u(x, a) \right\}$$
  with fallback to P0 whenever the lower confidence bound $\widehat{\Delta P} - \kappa u \le 0$. Trained strictly on Dev via grouped cross-fitting (`repo` / task family); evaluated both **with** `repo_id` (within-repo) and **without** `repo_id` (cross-repo generalization).
- **P3 (`VAR_Online`)**: Initialized with the **exact same weights & covariance as P2** (`P3_init == P2`). Processes tasks sequentially along a stream, updating posterior ONLY from **visible verification feedback** calibrated on Dev to $\hat{P}(Y=1 \mid \text{vis}, x)$ (NEVER observing hidden $Y$ online!). Includes an **automatic freeze guard**: if Dev calibration shows proxy-to-hidden correlation $< 0.25$ or calibration ECE $> 0.15$, P3 freezes at P2 and is reported honestly as non-updatable online.
- **Required Ablation Baselines** (on Dev; key controls retained on Confirm):
  1. `RandomMatchedEscalation`: randomizes non-default actions at the exact empirical trigger rate of P2.
  2. `StrongFirst`: always uses strongest allowed model within budget.
  3. `MismatchedHistory` (shuffle control for P3): shuffles `(x, reward)` pairing within the same prefix length while preserving marginal action cost & success rate, isolating true feature-action learning from length/prior drift.

### 5.2 Two Pre-Registered Confirmatory Primary Comparisons (Holm-Bonferroni Corrected)
1. **Primary H1 (Adaptive Value of Routing)**: `VAR_Frozen (P2)` vs `BestFixed (P0)` at equalized total stream budget $B$ (and per-task cap).
2. **Primary H2 (Continual Learning Value of Online History)**: `VAR_Online (P3)` vs `VAR_Frozen (P2)` from identical initialization across independent task streams.
   - *Degradation clause (per Astra)*: If Confirm-Set budget supports `< 6` independent non-overlapping task streams, H2 is pre-declared **exploratory**, and confirmatory family reduces to H1 (at $\alpha = 0.05$) with `P2 vs MismatchedHistory / P0` as primary.

---

## 6. Statistical Power, Honest MDE, Budget & Cost Accounting

### 6.1 Power & Minimum Detectable Effect (MDE)
Using Astra's paired binary planning approximation at two-sided $\alpha = 0.025$ (Holm conservative for 2 primary tests), $80\%$ power ($z_{0.9875} + z_{0.80} = 2.24 + 0.84 = 3.08$), and discordant rate $q \approx 0.20$:
$$\delta_{\text{MDE}} \approx 3.08 \sqrt{\frac{q}{n}}$$
- At **$n = 150$** independent Confirm tasks: $\delta_{\text{MDE}} \approx 11.2\text{ pp}$ (single primary at $\alpha=0.05$: $9.8\text{ pp}$).
- At **$n = 100$** (hard floor): $\delta_{\text{MDE}} \approx 13.8\text{ pp}$ (single primary at $\alpha=0.05$: $12.0\text{ pp}$).
- Using $k = 3$ task-averaged samples reduces within-task sampling noise and lowers effective variance, which we analyze via **task-cluster exact sign-flip permutation + BCa 95%/90% CI**.

### 6.2 Strict Verdict Rules (SESOI $\Delta_{\min} = 5.0\text{ pp}$, Fixed Confirm Sample — Never Peek & Add)
1. **Practical Advantage**: Holm-adjusted $p < 0.05$ AND 95% BCa CI lower bound $> 0$ AND point estimate $\ge +5.0\text{ pp}$.
2. **Practically Ruled Out / Equivalent**: One-sided upper-bound $p(\Delta < +5\text{ pp}) < 0.05$ or 95% CI upper bound $< +5.0\text{ pp}$ (TOST $p < 0.05$ for equivalence within $\pm 5\text{ pp}$).
3. **Inconclusive ("Evidence Insufficient")**: 95% CI spans both $0$ and $+5.0\text{ pp}$. We NEVER claim "no effect" from $p > 0.05$ alone.

### 6.3 Dual Budget & Complete Cost Accounting
- Report **two distinct budget regimes** separately:
  1. **Per-task hard cap** (equal opportunity per task);
  2. **Fixed stream total budget** (pre-registered tiers $B \in \{1.0\times, 1.25\times, 1.5\times, 2.0\times\}$ of `R0` mean cost, with deterministic exhaustion fallback to `A_STOP` / `V0_accept`; NEVER drop expensive failures post-hoc!).
- **Cost table frozen**: `deepseek-v4.1-flash` (`$0.14 / $0.28` per 1M in/out), `qwen-plus` (`$0.40 / $1.20`), `qwen-max` (`$1.60 / $6.40`).
- Every policy report charges **full `att0` cost + retry/verification/failed-call tokens + wall-clock P50/P95 + model call counts**; `$/fix = total_stream_usd / total_hidden_resolved`. Never claim iso-FLOPs on black-box APIs.

---

## 7. Zero-Prior Entry Check
Because `oracle_window` is a controlled mechanism condition (not directly comparable to repo-level leaderboards), we will run an auxiliary **zero-prior `localization_mode="repo_search"`** verification slice on the finalized winner vs `R0` to verify transferability under realistic end-to-end retrieval.
