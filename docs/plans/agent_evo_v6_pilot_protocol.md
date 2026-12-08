# Agent Evolution v6 — Gate 0 & Gate 1 Mechanics-Only Pilot Protocol Lock

- **Locked UTC**: `2026-12-07` (pre-execution, zero live LLM runs completed)
- **External Review Basis**: Astra v6 Protocol Design Audit (`handoff/inbox/ASTRA_REVIEW_20261207_V6_DESIGN.md`), which approved Gate 0 and a mechanics-only Gate 1 Pilot (`Prompt P1`, Option B trajectory direction) and directed deferring Gate 2 lock until Gate 1 mechanics and clustered safety/power operating characteristics are audited.
- **Core Scientific Question (v6)**: Under **strictly matched per-task and per-trajectory budgets**, **identical tool-lifecycle primitives**, and **zero supplied localization hints**, does persisting agent-authored, validated read-only Python tools across sequential `sympy` bug-fix tasks (`Arm RETAIN`) improve held-out repair performance compared to wiping the personal toolbelt before every task (`Arm RESET`)?

## 1. Frozen Gate 0 Pilot Panel Provenance

- **Manifest**: `outputs/agent_evo_v6/gate0_v6_pilot_manifest.json`
- **Manifest SHA-256**: `5029fe48a03c1a468fec2bb5a447873c155df4fade6b0e46b5f44d6955c707c3`
- **Panel Geometry**: `K = 4` paired trajectories × (`M1 = 3` Block-1 warmup tasks + `M2 = 3` Block-2 evaluation tasks) = **`24` strictly unique tasks** (`48` paired runs).
- **Balanced Slot Assignment**: `2` `RETAIN_FIRST` trajectories + `2` `RESET_FIRST` trajectories (paired across identical task sequences).
- **Stratification**: `12 chal / 12 nc`, `12` from 2025 / `12` from 2026, `27` unique gold-touched production files across `17` subpackages (`0` task/commit/PR overlap with `404` prior Dev-99, Confirm-196, v5, and v5.1 commits; `100%` unique gold production files within v6).
- **Frozen Harness Fingerprints**:
  - `src/interfaces/schema.py` SHA-256: `bb56f29575e5f4dd245d93e5a6c4207ec4ab536488a64783935790f95705b8d2`
  - `src/agent_evo_v6/tool_runtime.py` SHA-256: `1af5252b55d9aee22d38bcd3a862a3d0f88ba4c7af2d03c9ce668383dbca66ae`
  - `src/agent_evo_v6/session.py` SHA-256: `7065f49e287c8f3006296be1c87dcd83ef025cc4f1e0b33961d2db6073db3e86`
  - `src/agent_evo_v6/spec_audit.py` SHA-256: `c4518b2351936a8e4e4d1986cb593c6f054068ff0b7da7bf6085b563838ac7ea`

## 2. Strictly Budget-Matched Single-Factor Contrast (`RETAIN` vs `RESET`)

| Dimension | `Arm RETAIN` | `Arm RESET` |
|---|---|---|
| **Model / Channel** | DashScope `deepseek-v4.1-flash` (`Qwen3-8B`), `temperature = 0.2`, `max_tokens = 1200` | Identical |
| **Turn-0 Hints** | **Zero localization hints** (no `target_relpath`, `anchor_hint`, `adj_tests`, or `preloaded`) | Identical |
| **Base Primitives (8)** | `list_dir`, `search_text`, `read_file`, `edit_file`, `run_python`, `run_pytest`, `get_diff`, `finish` | Identical |
| **Personal Tool Primitives (4)** | `author_tool`, `update_tool`, `delete_tool`, `invoke_tool` (max 5 slots, read-only Python) | Identical |
| **System Prompt (P1)** | Single template with `tool_lifetime = current_trajectory` | Single template with `tool_lifetime = current_task` |
| **Conversation & Worktree** | Fresh conversation + clean git checkout at every task start | Identical |
| **Personal Toolbelt Between Tasks** | **Persists validated read-only tools across tasks `1..6`** | **Wiped clean before every task `1..6`** |
| **Zero Free Reflection Slot** | All authoring/updating occurs strictly inside each task's own budget | Identical |
| **Per-Task Caps** | `max_steps = 20`, `max_sandbox_execs = 12`, `max_tool_execs = 12`, `max_wall_s = 120s`, **hard pre-dispatch USD reserve ceiling = `$0.035/task`** (`$0.21/trajectory`) | Identical |
| **Read-Only Isolation** | OS-level read-only snapshot (`chmod -R a-w`), stripped env, `RLIMIT_CPU`/`RLIMIT_FSIZE`, static AST whitelist, strict byte caps (`name<=48B`, `desc<=240B`, `params<=240B`, `code<=4096B/120L`, `out<=3500B`), anti-diary/anti-leakage guard, current-edit visibility | Identical |

## 3. Predeclared Mechanics-Only Gate 1 GO / STOP Rules

Per Astra v6 Design Review Point 2, **Gate 1 Pilot is strictly a mechanics & uptake feasibility gate**. Continuation to Gate 2 Confirmatory is **NEVER** conditioned on pilot repair advantage (preventing winner's-curse / optional-stopping bias).

1. **Mechanics Cleanliness (Required)**:
   - `100%` (`48/48`) run completion and `100%` raw-emission re-parse audit clean (`0` discrepancies).
   - `0` harness crashes, `0` grader infra errors, `0` hard USD overruns (`max_usd <= $0.035`), `0` quota overruns, `0` artifact policy violations, cryptographic pre-grading seal verified.
2. **Minimum Persistent Tool Uptake Threshold (Required)**:
   - At least **`2 / 4`** `Arm RETAIN` trajectories must successfully invoke at least one **unchanged Block-1-authored tool version** on a Block-2 task (`retain_trajs_invoking_unchanged_b1_in_b2 >= 2`).
   - If `< 2 / 4` `Arm RETAIN` trajectories exhibit unchanged Block-1 -> Block-2 reuse, **STOP before Gate 2** (`PILOT_STOP_LOW_PERSISTENT_UPTAKE`) and submit a feasibility diagnosis to Astra rather than spending confirmatory budget on an inert treatment.
3. **Gate 2 Lock Prerequisite (Offline Verified)**:
   - Calibrated trajectory-clustered safety bound (`discrete_null_variance_floor_t975_cluster_bound` in `src/agent_evo_v6/stats.py`) verified via `outputs/agent_evo_v6/v6_gate2_power_and_safety_oc.json` to keep Type I error strictly `<= 0.045` at `excess = +0.03` across `rho = 0..0.50` for `K = 24` and `K = 30`.
   - Gate 2 Confirmatory protocol (`K`, `M1`, `M2`) will be locked ONLY after submitting the Gate 1 Pilot audit packet to Astra and obtaining explicit Gate 2 approval.
