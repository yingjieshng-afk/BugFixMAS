# Agent Evolution v6.1 (Design 2B) — Gate 1 Mechanics & Consistent-Use Pilot Protocol Lock

- **Locked UTC**: `2026-12-07` (pre-execution, zero live LLM runs completed)
- **External Review Basis**: Astra v6 Gate 1 Adjudication (`handoff/inbox/ASTRA_REVIEW_20261207_V6_GATE1.md`), which closed v6 (`PILOT_STOP_LOW_PERSISTENT_UPTAKE`) and authorized **one fresh, preregistered Design 2B pilot** as a **new question**:
  > *"Does an explicitly requested, self-authored procedural debugging rulebook persist across sequential zero-hint bug fixes and produce behavior consistent with its use?"*
  *(Explicitly NOT a retry of v6 spontaneous executable-tool authoring; no mid-pilot repairs, alternative uptake metrics for promotion, or second revision after a miss. Passing permits confirmatory design review only; failing closes this branch.)*

## 1. Frozen Disjoint Gate 0 Pilot Panel Provenance

- **Manifest**: `outputs/agent_evo_v61/gate0_v6_pilot_manifest.json`
- **Manifest SHA-256**: `dc1e16a7c7439c58e497cfd0c8dc5c11db32c5541250b23308bc8446761cf6e2`
- **Panel Geometry**: `K = 4` paired trajectories × (`M1 = 3` Block-1 warmup episodes + `M2 = 3` Block-2 frozen evaluation episodes) = **`24` strictly unique tasks** (`48` debugging episodes + `24` paid Block-1 consolidation turns).
- **Disjointness**: `0` commit/PR/task_id overlap with `428` prior commits (`404` Dev-99/Confirm-196/v5/v5.1 + `24` v6 Pilot) AND `0` gold-file overlap with the `27` v6 Pilot production files (`24` fresh unique `sympy` files across `16` subpackages).
- **Balanced Slot Assignment**: `2` `RETAIN_FIRST` (`pilot_traj_02`, `pilot_traj_04`) + `2` `RESET_FIRST` (`pilot_traj_01`, `pilot_traj_03`).
- **Frozen Harness Fingerprints**:
  - `src/interfaces/schema.py` SHA-256: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`
  - `src/agent_evo_v61/playbook.py` SHA-256: `377ba8e17b3e1a07fed7d6890317f6bfdfc97edaf7ccd965a5ebc76881ca3afd`
  - `src/agent_evo_v61/session.py` SHA-256: `51a8e56b6954ec86bdd15ddc301c39de1c14e58b3f7e468cd84cb6bdd6eaa788`
  - `src/agent_evo_v61/stats.py` SHA-256: `ebfadace327ecc65dd18d58f619652baedfa3fee8f1cebd0631b5d2a96481f9c`
  - `src/agent_evo_v61/pipeline.py` SHA-256: `a0980a3c73ee654f9a043580cf63f8a1e395fedda64e3aa0a158cbcc65569b9f`

## 2. One Randomized Difference: CARRY (`Arm RETAIN`) vs DISCARD (`Arm RESET`)

| Control | `Arm RETAIN` | `Arm RESET` |
|---|---|---|
| **Model / Decoding** | DashScope `deepseek-v4.1-flash` (`Qwen3-8B`), `temperature = 0.2`, `max_tokens = 1200` (episode) / `900` (consolidation) | Identical |
| **Parser** | `parse_v61_tool_call_audited` (rejects malformed hybrid DSML empty-arg calls symmetrically as `ok=False`) | Identical |
| **Frozen Base Checklist & Layout** | Identical 3-point generic checklist + identical 8 base primitives + identical `## Retained Personal Procedural Rules` reserved prompt section | Identical |
| **Paid Block-1 Consolidation Opportunity** | `1` bounded ungraded consolidation turn after EACH Block-1 episode (`t = 1..3`), fed ONLY its own path-redacted ungraded trace (zero grader outcome, zero gold paths, zero cross-arm traces) | **Identical** (`1` paid consolidation turn after EACH Block-1 episode `t = 1..3`, same schema, same validator) |
| **Budget & Opportunity Matching** | Debugging: `max_steps=20`, `max_sandbox_execs=12`, `max_wall_s=120s`, hard pre-dispatch USD cap `$0.035/episode`. Consolidation: `1` turn, hard pre-dispatch USD cap `$0.010/turn` (NO borrowing unused consolidation budget into debugging). | **Identical** |
| **THE SINGLE RANDOMIZED FACTOR** | **CARRIES** validated candidate playbook across Block-1 episodes and **FREEZES** post-Block-1 playbook identically across all Block-2 episodes (`t = 4..6`, `0` Block-2 consolidations) | **DISCARDS** candidate playbook after every consolidation turn (`EMPTY_PLAYBOOK_SHA256` delivered on all `6` episodes, `0` Block-2 consolidations) |

## 3. Frozen Trigger–Action Schema & Predeclared Falsifiable Gate 1 Criteria

- **Playbook Schema & Anti-Diary Policy** (`src/agent_evo_v61/playbook.py`): `<= 5` rules, serialized JSON `<= 1,500` UTF-8 bytes, rationale `12..140` bytes; rejects `.py` paths, directory paths, repo names (`sympy`), `test_*` names, task/issue IDs, and diary phrases. Every rule picks a non-trivial, non-entailed `(trigger, action)` pair from the frozen 10-trigger × 8-action catalog (`COMPATIBLE_TRIGGER_ACTIONS`).
- **Cryptographic Pre-Grading Seal**: Production diffs AND frozen post-Block-1 playbooks are SHA-256 sealed BEFORE offline F2P/regression grading and BEFORE inspecting Block-2 traces.
- **Paired Masked Trace Compliance Scoring**: For every trajectory pair, `Arm RETAIN`'s frozen Block-1 rulebook is deterministically scored against MASKED Block-2 traces of **BOTH `Arm RETAIN` AND `Arm RESET`** (reporting exact trigger opportunities and post-trigger action matches on both arms so ordinary checklist-following is visible).
- **Predeclared Falsifiable Mechanics & Consistent-Use Gate**:
  1. **Mechanics Cleanliness (Required)**: `100%` (`48/48` episodes + `24/24` consolidations) complete, `100%` N/N emission re-parse audit clean (`0` discrepancies), `0` crashes, `0` grader infra errors, `0` USD overruns (episode or consolidation), `0` delivery/reset/Block-2-freeze SHA-256 violations, `0` artifact policy violations.
  2. **Consistent-Use Uptake Gate (Required)**: At least **`2 / 4` `Arm RETAIN` trajectories** must BOTH (a) produce at least `1` schema-compliant, anti-diary-clean frozen Block-1 rule (adjudicated before inspecting Block 2) AND (b) encounter at least `1` qualifying Block-2 trigger for that rule and exhibit its predicted action (`total_matches >= 1`). No trigger in Block 2 means no demonstrated uptake (not a discretionary exclusion).
  3. **Safety Bound Upgraded (Astra Point 3)**: Uses `exact_finite_sample_evalue_safety_bound` (exact distribution-free finite-sample mixture e-value over independent trajectories in `[-1, +1]`, zero `rho` assumptions; verified against Astra's adversarial `D ~ 1*Bern(0.03)` counterexample).
