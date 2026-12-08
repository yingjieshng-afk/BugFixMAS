# Agent Evolution v7 — Gate 2 Confirmatory 3-Arm Protocol Lock (`RESET` vs `OWN_JIT` vs `STATIC_JIT`, `K = 24`)

- **Locked UTC**: `2026-12-07` (pre-execution, zero live Gate 2 LLM runs completed)
- **External Review Sign-Off Basis**: Astra v7 Gate 1/Gate 2 Review (`handoff/inbox/ASTRA_REVIEW_20261207_V7_GATE1_TO_GATE2.md`), signing off Gate 1 (`GO_CONFIRMATORY_DESIGN_REVIEW`, `D = +51.77 pp`, `6/6` positive pairs, `0` replay discrepancies) and approving `G2-B` (`K = 24, M1 = 3, M2 = 5`, 3 arms) with `clean_resolved` as single primary efficacy endpoint, exact conditional 3-arm Fisher randomization tests (`343,000` exact assignments), and the verbatim 4-row adoption decision table below.
- **Scoped Claim**: **New-task, within-repository (`sympy`) confirmatory evaluation** on DashScope `deepseek-v4.1-flash` (`Qwen3-8B`). `OWN_JIT − STATIC_JIT` evaluates the agent-acquired policy against **this particular pre-locked frozen modal comparator** (it does not claim individual trajectory matching, which would require an `OTHER_JIT` derangement arm).

## 1. Frozen Gate 0 Confirmatory Panel & Comparator Provenance

- **Manifest**: `outputs/agent_evo_v7/gate0_v6_confirmatory_manifest.json`
- **Manifest SHA-256**: `9df4d48ab1fe2137e3a4a16ad7851d313336c0a16986f70b871dc13f456ee7fc`
- **Panel Geometry**: `K = 24` forks × (`M1 = 3` common Block-1 acquisition episodes + `M2 = 5` forked held-out Block-2 episodes) = **`192` strictly unique fresh `sympy/` commits** (`120` held-out Block-2 tasks per arm; `72` acquisition runs + `360` deployment runs = **`432` debugging runs** + **`72` paid Block-1 consolidations**; worst-case USD ceiling `$15.84`, expected `~$4.80`).
- **Disjointness & Historical Path Disclosure**:
  - `0` commit/PR/task_id/subject-duplicate overlap with all `488` prior commits (`Dev-99`, `Confirm-196`, `v5`, `v5.1`, `v6`, `v6.1`, `v7` Pilot).
  - **`100%` disjoint gold production files within EVERY single fork (`k = 1..24`)** across all `target_relpath + extra_relpaths` of all `8` tasks in the fork; `131` unique `sympy/` production files across `45` subpackages (`max_tasks_per_file = 3` across distinct forks; `87 chal / 105 nc`; `historical_pilot_path_overlap_count = 63` explicitly recorded).
- **Randomization Law**: Uniform random shuffle of the exact multiset of `24` slot orders (**`4` exact replicates of each of the `3! = 6` permutations** of `("reset", "own_jit", "static_jit")`), frozen strictly after task curation and independent of potential outcomes.
- **Pre-Locked Static Comparator**: Canonical modal v6.1 5-rule playbook (`V7_CANONICAL_STATIC_MODAL_V61_PLAYBOOK`), locked BEFORE v7 Gate 1 ran — SHA-256: `5f1e769abbdf750fcb5a8bef2a278c901a677babbac3cab29229a83b8dbb2e1b`.
- **Frozen Harness Fingerprints**:
  - `src/interfaces/schema.py`: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`
  - `src/agent_evo_v7/policy.py`: `a91ccea501995f47382e4ded46820e2285a539a307bf19b91c42386fd0795c1e`
  - `src/agent_evo_v7/session.py`: `5b45c1a0ee3b4f46284b687bb1437abd6e53dfb2f49f6602ff846737d26b1ba8`
  - `src/agent_evo_v7/stats.py`: `31479b3f7f1495730545898d6fba776839bb29cd599487365eab570621e9bd3c`
  - `src/agent_evo_v7/confirmatory.py`: `f2d9e766e8471d10a813afda783fdf24e4ed1b5b11bc0f94f2de46cc3d148f34`

## 2. Single Primary Endpoint, Exact Conditional 3-Arm Randomization Tests & Separate Safety Gate

- **Single Primary Efficacy Endpoint**: **`clean_resolved = resolved AND (not base_broken)`** scored over ALL `120` assigned Block-2 tasks per arm (`5` per fork). Also reports raw `resolved`, `base_broken`, and the full `2×2` joint table (`resolved × base_broken`) by arm.
- **Exact Pairwise Conditional Fisher Randomization Tests (Sharp No-Effect Null, `343,000` Exact Assignments)**:
  - For each pairwise contrast, **hold the third (nuisance) arm's slot fixed in every fork** (3 strata of `8` forks each) and enumerate all $\binom{8}{4}^3 = 70^3 = 343{,}000$ equally likely balanced orientations of the two tested arms (`exact_conditional_3arm_fisher_test` in `src/agent_evo_v7/stats.py`). Two-sided exact `p = Pr(|T*| >= |T_obs|)` including ties; superiority requires positive observed difference and `p <= 0.05`.
  - **Ordered Contrast 1 (Primary)**: `OWN_JIT − RESET` (conditioning on `STATIC_JIT`'s slot).
  - **Ordered Contrast 2 (Hierarchical Secondary — tested confirmatorily ONLY if Contrast 1 is positive with `p <= 0.05`, otherwise descriptive)**: `OWN_JIT − STATIC_JIT` (conditioning on `RESET`'s slot).
- **Separate Safety Gate (`OWN_JIT` vs `RESET` only)**:
  - Finite-sample valid, potentially conservative mixture e-value bounded-cluster test (`exact_finite_sample_evalue_safety_bound`) on `D_k = (OWN_broken_rate_k - RESET_broken_rate_k) in [-1, +1]` (positive = worse for `OWN_JIT`), published deterministic `(gamma, weight)` pairs `[(0.10, 0.10), (0.25, 0.15), (0.50, 0.20), (0.75, 0.20), (0.90, 0.15), (1.00, 0.20)]`, margin `m0 = +0.03`, `alpha = 0.05`. Safety clears iff `E_mix(0.03) >= 20.0`; unacceptable harm iff `E_harm(-0.03) >= 20.0`; otherwise `SAFETY_UNRESOLVED`.

## 3. Pre-Lock Design Sensitivity (`K = 24, M2 = 5`, Exact `343,000`-Assignment Conditional Test)

Simulated in `outputs/agent_evo_v7/v7_gate2_conditional_design_sensitivity.json` (`500` draws/cell, discrete `{-1, 0, +1}` task differences with Gaussian-copula intra-fork correlation `rho`):

| Paired Discordance `p_disc` | True Lift `Δ` | `rho = 0.00` | `rho = 0.15` | `rho = 0.30` |
|---:|---:|---:|---:|---:|
| `0.20` | `+6 pp` | `0.250` | `0.196` | `0.138` |
| `0.20` | `+8 pp` | `0.412` | `0.312` | `0.254` |
| `0.20` | `+10 pp` | `0.572` | `0.498` | `0.358` |
| `0.20` | `+12 pp` | `0.754` | `0.658` | `0.536` |
| `0.20` | `+15 pp` | `0.952` | `0.866` | `0.780` |
| `0.30` | `+10 pp` | `0.398` | `0.282` | `0.226` |
| `0.30` | `+12 pp` | `0.564` | `0.460` | `0.366` |
| `0.30` | `+15 pp` | `0.746` | `0.642` | `0.530` |

## 4. Verbatim Predeclared Gate 2 Confirmatory Decision Table (Priority Order)

| Priority | Condition | Verdict |
|---:|---|---|
| 1 | Prespecified integrity requirements fail (seal, `100%` N/N audit, `0` replay discrepancies, `0` crashes/overruns/isolation violations) | **`INCONCLUSIVE`** — invalid study; no adoption |
| 2 | Valid evidence of unacceptable harm vs `RESET` (`E_harm >= 20`), OR significant adverse `OWN − RESET` (`< 0`, `p <= 0.05`), OR significant adverse `OWN − STATIC` reached in hierarchy (`< 0`, `p <= 0.05`) | **`DO_NOT_ADOPT`** |
| 3 | `OWN − RESET` positive with two-sided `p <= 0.05`, **and** `OWN − STATIC` positive with conditional two-sided `p <= 0.05`, **and** safety gate clears vs `RESET` (`E_mix(0.03) >= 20`) | **`ADOPT_OWN_OVER_STATIC`** |
| 4 | Otherwise (including positive efficacy with `SAFETY_UNRESOLVED`) | **`INCONCLUSIVE`** — no adoption |
