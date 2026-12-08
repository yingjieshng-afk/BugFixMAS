# Agent Evolution v7 (Option A: Soft JIT vs Silent RESET) — Gate 1 Screening Pilot Protocol Lock

- **Locked UTC**: `2026-12-07` (pre-execution, zero live LLM runs completed)
- **External Review Basis**: Astra v7 Design Adjudication (`handoff/inbox/ASTRA_REVIEW_20261207_V7_DESIGN.md`), which selected **Option A (Soft JIT vs Silent RESET)** with `K = 6, M1 = M2 = 3`, common acquisition + post-sealing deployment fork, canonical zero-rationale JIT notices, strict `+1` first-attempt scoring, and an exact predeclared Gate 1 screening decision frozen strictly before unmasking solve scores.
- **Core Scientific Question (v7 Gate 1)**: When self-authored Block-1 procedural rules are delivered via a deterministic **Just-in-Time (JIT) trigger-time reminder** at the decision point (`Arm JIT`) versus no carried policy (`Arm RESET` silent control), does making the self-authored rule salient at the decision point produce a substantial **voluntary behavioral shift** (`D >= +0.20` AND `>= 4/6` strictly positive pair contrasts)?
  *(Exact estimand: deployment value / on-trajectory behavioral contrast of the acquired active carried policy vs no carried policy. Passing Gate 1 permits confirmatory design review with a static comparator; failing does NOT escalate automatically to hard enforcement.)*

## 1. Frozen Disjoint Gate 0 Pilot Panel & Comparator Provenance

- **Manifest**: `outputs/agent_evo_v7/gate0_v6_pilot_manifest.json`
- **Manifest SHA-256**: `4cbca786079a43dbda03281325b3a41d734b7b01d57dc364a2c32b32278354e9`
- **Panel Geometry**: `K = 6` forks × (`M1 = 3` common Block-1 acquisition episodes + `M2 = 3` forked held-out Block-2 episodes) = **`36` strictly unique tasks** (`43` unique production files across `21` subpackages), **`54` debugging runs** (`18` acquisition + `36` deployment) + **`18` paid Block-1 consolidations**.
- **Balanced Slot Assignment**: `3` `JIT_FIRST` + `3` `RESET_FIRST` across the 6 forked deployment pairs.
- **Disjointness**: `0` commit/PR/task_id overlap with `452` prior commits (`404` prior + `24` v6 Pilot + `24` v6.1 Pilot) AND `0` gold-file overlap with all v6 and v6.1 pilot production files.
- **Pre-Locked Static Comparator for Future Gate 2 (Locked BEFORE Seeing v7 Data)**:
  - Canonical modal v6.1 5-rule playbook (`V7_CANONICAL_STATIC_MODAL_V61_PLAYBOOK` in `src/agent_evo_v7/policy.py`), SHA-256: `5f1e769abbdf750fcb5a8bef2a278c901a677babbac3cab29229a83b8dbb2e1b`.
- **Frozen Harness Fingerprints**:
  - `src/interfaces/schema.py` SHA-256: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`
  - `src/agent_evo_v7/policy.py` SHA-256: `a91ccea501995f47382e4ded46820e2285a539a307bf19b91c42386fd0795c1e`
  - `src/agent_evo_v7/session.py` SHA-256: `5b45c1a0ee3b4f46284b687bb1437abd6e53dfb2f49f6602ff846737d26b1ba8`
  - `src/agent_evo_v7/stats.py` SHA-256: `24a2eab305e04624d800c152264c22a408c02720098a26dda0fa4fe3efc362fe`
  - `src/agent_evo_v7/pipeline.py` SHA-256: `4b0c8e84eae3b6ba9a75349d2e46eed29987649e3db981c9be459194d45f9386`

## 2. Common Acquisition + Post-Sealing Fork & Canonical Runtime Rules

- **Common Acquisition (Block 1)**: For each trajectory `i = 1..6`, runs 3 Block-1 episodes (`1..3`, interim rules active on episodes `2..3`) + 3 paid ungraded consolidation turns (`max_tokens=900`, hard pre-dispatch cap `$0.010/turn`, path-redacted own trace only, zero grader feedback) over the 10-trigger parameterized threshold grid (`<= 5` rules, `<= 1,600 B`, at most 1 rule per trigger type, strict anti-diary/anti-path policy), then **seals `P_i` BEFORE forking**.
- **Post-Sealing Deployment Fork (Block 2)**: Both branches receive the exact same 3 held-out Block-2 tasks, identical Base Checklist, 8 base primitives, `parse_v61_tool_call_audited`, `max_steps=20`, `max_sandbox_execs=12`, `max_wall_s=120s`, hard pre-dispatch USD ceiling `$0.035/episode` (`$2.07` worst-case total ceiling across `54` runs + `18` consolidations).
  - **`Arm JIT`**: Receives canonical Turn-0 schema listing of `P_i` (zero free-form rationale) + canonical `[ACTIVE_RULE_NOTICE]` appended to observation `t` whenever `V7RuleEvaluator` fires (zero free-form rationale, NEVER emitted at structurally terminal steps).
  - **`Arm RESET`**: Receives `V7_EMPTY_PLAYBOOK_SHA256` and `0` JIT notices, while running the identical `V7RuleEvaluator` silently on `P_i` (`virtual_notices`).
- **Frozen Priority & Rearming**: Priority order (`AFTER_REPEATED_TOOL_ACTION > AFTER_EDIT_FAILURE > AFTER_PYTEST_FAILURE > ON_STEP_K_WITH_ZERO_EDITS > AFTER_K_PYTHON_CALLS_NO_EDIT > AFTER_EDIT_APPLIED > AFTER_PYTHON_PASS_POST_EDIT > AFTER_K_CONSECUTIVE_READS_NO_EXEC > AFTER_LARGE_FILE_READ > AFTER_FIRST_SEARCH_HIT`), canonical tie-break `(rule_id, action)`, one-shot milestone triggers fire at most once per episode, event triggers have 1-step cooldown.
- **Strict `+1` First-Attempt Scoring**: Scores ONLY the first attempted action at `t + 1` against the positive predicate; malformed attempt, nonmatching `finish`, or budget-expiry with no `t + 1` response counts strictly as a miss (with budget-expired misses reported separately).

## 3. Exact Predeclared Gate 1 Screening Rule (Frozen BEFORE Solve Unmasking)

1. **Mechanics & Replay Integrity (`STOP_MECHANICS` if failed)**: `100%` completion (`54/54` runs + `18/18` consolidations), cryptographic seal verified, `0` crashes, `0` USD/quota overruns, `0` emission re-parse discrepancies, **`0` live-to-replay notice/score discrepancies**, `0` isolation/RESET-leak/anti-diary violations.
2. **Minimum Coverage Floor (`STOP_INSUFFICIENT_EXPOSURE` if failed)**: **`>= 3` eligible decisions spanning `>= 2` Block-2 episodes in EACH branch of EVERY pair** (`6/6` pairs). No pair drops, imputation, or replacement.
3. **Voluntary Behavioral Shift (`GO_CONFIRMATORY_DESIGN_REVIEW` vs `STOP_LOW_PAIRED_UPTAKE`)**:
   - Compute `d_i = H_{i,J}/O_{i,J} - H_{i,R}/O_{i,R}` and `D = (1/6) * sum(d_i)`.
   - **`GO_CONFIRMATORY_DESIGN_REVIEW`** iff mechanics clean AND coverage floor passed AND **`D >= +0.20`** AND **at least `4 / 6` trajectories have strictly positive `d_i > 0`**. Otherwise **`STOP_LOW_PAIRED_UPTAKE`**.
   - Decision is written to `v7_pilot_gate1_screening_frozen.json` strictly BEFORE unmasking Block-2 solve scores. Edit-initiation triggers, per-episode `(O, H)`, trigger mix, budget-expired misses, and functional diversity across the 6 books on the common sealed Block-2 `RESET` trace panel are reported transparently alongside descriptive Block-2 solves and finite-sample valid conservative mixture e-value safety bounds.
