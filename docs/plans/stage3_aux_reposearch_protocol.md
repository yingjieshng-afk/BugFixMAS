# Stage 3 Section 4.2.4 Pre-Execution Frozen Protocol: 30-Task Zero-Prior (`repo_search`) Auxiliary Slice

> **Status**: **FROZEN BEFORE EXECUTION** (pre-registered secondary item from [stage3_prereg.md](stage3_prereg.md) §4.2.4; refined per external methodological audit [ASTRA_REVIEW_20261205_CONFIRM_VERDICT.md](../../handoff/inbox/ASTRA_REVIEW_20261205_CONFIRM_VERDICT.md))  
> **Role**: **Strictly exploratory / protocol completeness**. Does **NOT** reopen, overrule, or give a "second vote" on the sealed G1 primary verdict (`PRACTICAL_SUPERIORITY_RULED_OUT`).

---

## 1. Locked Sampling Rule (Blind to `oracle_window` Outcomes)
- **Source Pool**: Sealed Confirm-196 (`outputs/stage3_mined_confirm/mined_candidates.jsonl`, `N = 196`).
- **Selection Rule**: Deterministic stratified random sample by `repo_name` using `random.Random(20261205)` over sorted `task_id` lists only (strictly zero access to `oracle_window` outcomes):
  - `requests`: `1 / 1`
  - `astropy`: `4 / 8`
  - `sqlfluff`: `8 / 22`
  - `sympy`: `17 / 165`
  - **Total**: **`30` tasks** (exact locked list below):
    - `astropy`: `astropy__astropy-c106b194c`, `astropy__astropy-c83ac6576`, `astropy__astropy-c987d44ff`, `astropy__astropy-cb3753236`
    - `requests`: `requests__requests-c60389df6`
    - `sqlfluff`: `sqlfluff__sqlfluff-6430`, `sqlfluff__sqlfluff-8380`, `sqlfluff__sqlfluff-8411`, `sqlfluff__sqlfluff-8464`, `sqlfluff__sqlfluff-8682`, `sqlfluff__sqlfluff-8753`, `sqlfluff__sqlfluff-8849`, `sqlfluff__sqlfluff-9037`
    - `sympy`: `sympy__sympy-30534`, `sympy__sympy-30591`, `sympy__sympy-30807`, `sympy__sympy-30955`, `sympy__sympy-31032`, `sympy__sympy-31165`, `sympy__sympy-c094da855`, `sympy__sympy-c1f6f0575`, `sympy__sympy-c3a236f84`, `sympy__sympy-c430cb25d`, `sympy__sympy-c45f1e8c1`, `sympy__sympy-c66eccd54`, `sympy__sympy-c695279b8`, `sympy__sympy-c6c27595d`, `sympy__sympy-c7d16ea06`, `sympy__sympy-cd9c4af96`, `sympy__sympy-cf35ab5b0`

---

## 2. Locked Paired Execution & Accounting Rules
1. **Shared Frozen `repo_search` Localization Output**:
   - Harvest `att0` **once** per task under frozen workflow `wf_minimal_2stage__g0021` with `localization_mode="repo_search"`, `enable_repro_test=True`, `strip_synthetic_path_prefix=True`, `stop_after_att0=True`, cheap `deepseek-v4.1-flash` (`OPENAI_API_KEY` DashScope only).
   - Replay all paired D1 retry arms (`A_STOP_keep_att0`, `A0_cheap_stack`, `A2_cheap_lexical`, `A3v3_scope_complete_stack`; `k = 3`, `T = 0.7`, `token_cap = 1200`, `retry_feedback_mode = "full"`) and D2 (`V0_accept`) from the **byte-identical frozen `Att0Snapshot`** (`search_candidate_files`, `loc_report`, `inspected_spans`, `search_observations`, `search_seed_ctx`), isolating context-slice construction from localization randomness.
2. **Unconditional Denominator (No Conditioning on Successful Localization)**:
   - Localization failures (`target_relpath` missing from `search_candidate_files`, or empty candidate list) are **retained in all primary denominators** and reported explicitly alongside a descriptive localization-hit/miss breakdown.
3. **Full Cost & Token Accounting (Including Search)**:
   - Report `att0` tokens & USD (which include all `repo_search` tool/LLM turns), retry tokens & USD, slice `est_tokens`, and total E2E 1× deployment cost (`att0 + retry_1x`).
4. **Interpretation Discipline**:
   - With `N = 30`, report paired point differences + exact sign-flip `p` + BCa 95% CIs strictly descriptively. Any ordering reversal is treated as a lead, not a rescue; a null difference is not evidence of transfer equivalence.
