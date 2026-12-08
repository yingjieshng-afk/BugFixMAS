# Agent Evolution v6 — Gate 1 Mechanics Pilot Closure Report (`PILOT_STOP_LOW_PERSISTENT_UPTAKE`)

- **Closed UTC**: `2026-12-07`
- **Disposition**: **`PILOT_STOP_LOW_PERSISTENT_UPTAKE`** — **Gate 2 Confirmatory NOT Opened** (external review sign-off: `handoff/inbox/ASTRA_REVIEW_20261207_V6_GATE1.md`)
- **Protocol Lock**: [agent_evo_v6_pilot_protocol.md](../../plans/agent_evo_v6_pilot_protocol.md)
- **Raw Audited Summary**: `outputs/agent_evo_v6/v6_pilot_final_summary.json`

## 1. Executive Summary

Agent Evolution v6 tested a strictly budget-matched single-factor longitudinal hypothesis on zero-hint `sympy` bug fixes using DashScope `deepseek-v4.1-flash` (`Qwen3-8B`): when both arms share identical 8 base debugging primitives + 4 pure-stdlib read-only personal tool-lifecycle primitives (`author_tool`, `update_tool`, `delete_tool`, `invoke_tool`), neutral Prompt P1 (`tool_lifetime = current_trajectory` vs `current_task`), and zero free reflection slot, does persisting agent-authored read-only tools across tasks (`Arm RETAIN`) improve held-out Block-2 repair performance over wiping personal tools between tasks (`Arm RESET`)?

Per our preregistered gated design, **Gate 1 Pilot (`K = 4` paired trajectories × `[3 Block-1 + 3 Block-2]` = `24` unique tasks, `48` runs, `$0.6132` total spend)** served strictly as a **mechanics & uptake feasibility gate** (requiring `>= 2 / 4` `Arm RETAIN` trajectories to invoke an unchanged Block-1-authored tool version in Block 2, with zero selection on pilot repair advantage).

- **Decisive Observation**: **`0 / 4` `Arm RETAIN` trajectories** (and `0 / 4` `Arm RESET` trajectories) authored or invoked any personal tool (`0` tool-lifecycle emissions across `766` audited emissions in `48` runs).
- **Predeclared Stop Rule Triggered**: **`PILOT_STOP_LOW_PERSISTENT_UPTAKE`**. Gate 2 Confirmatory (`~$7–$13`) was halted immediately without spending confirmatory budget.
- **Defensible Claim Boundary (per Astra Sign-Off)**:
  - *No spontaneous within-episode authoring of pure-stdlib read-only tools was observed under this neutral P1 protocol (`0 / 4` `RETAIN` trajectories; exact one-sided 95% upper uptake limit `~53%` under independent trajectory sampling — a sound stopping decision, not a population-level impossibility theorem).*
  - *Because `0` tools were authored live, live pilot execution did not exercise the author–store–reload–invoke path end-to-end (unit-verified offline in `tests/test_agent_evo_v6.py`).*
  - *All `43 / 43` non-malformed runs achieved correct gold-file read access using standard `search_text` + `read_file` despite zero supplied localization hints.*
  - *All 5 malformed-call runs are retained permanently in the audited record without exclusion or imputation; the pilot solve-rate difference (`RETAIN 3/12` vs `RESET 4/12`, exact balanced Fisher `p = 1.0000`) MUST NOT be interpreted as a persistence effect.*

## 2. Gate 1 Mechanics, Audit & Cost Summary

| Metric | Value | Status |
|---|---|---|
| Panel provenance | `K = 4` pairs, `N = 24` unique `sympy` tasks (`12 chal / 12 nc`, `12` from 2025 / `12` from 2026), `0` overlap with `404` prior commits | Manifest SHA `5029fe48a03c1a46...` |
| Run completion & cryptographic seal | `48 / 48` (`100%`), pre-grading seal `027d5d030a978390...` verified | PASS |
| `100%` N/N raw emission re-parse audit | `766 / 766` emissions audited, `0` re-parse discrepancies | PASS (reproducible) |
| Harness crashes / grading infra errors | `0` crashes, `0` grader infra errors (`1` transient read timeout retried cleanly) | PASS |
| Hard pre-dispatch USD ceiling (`$0.035/task`) | `0` overruns; max realized `$0.031502` (`RETAIN`) / `$0.027588` (`RESET`); total `$0.6132` | PASS |
| Step / sandbox / tool quota overruns | `0` overruns | PASS |
| Artifact policy / anti-diary violations | `0` (`0` archived tool versions) | PASS |
| **Predeclared Uptake Gate (`>= 2 / 4` RETAIN trajs)** | **`0 / 4` trajectories** (`0` authoring calls) | **STOP (`PILOT_STOP_LOW_PERSISTENT_UPTAKE`)** |

## 3. Descriptive Trajectory & Failure-Mode Record (All 48 Runs Retained)

| Trajectory | Slot Order | B1 Solved (RET / RST) | B2 Solved (RET / RST) | B2 Regressions (RET / RST) | B2 Gold-File Read (RET / RST) | Personal Tools Authored |
|---|---|---:|---:|---:|---:|---:|
| `pilot_traj_01` | `RESET_FIRST` | `3/3` / `1/3` | `1/3` / `1/3` | `0` / `0` | `3/3` / `3/3` | `0` / `0` |
| `pilot_traj_02` | `RESET_FIRST` | `0/3` / `0/3` | `0/3` / `1/3` | `0` / `1` | `2/3` / `3/3` | `0` / `0` |
| `pilot_traj_03` | `RETAIN_FIRST` | `0/3` / `2/3` | `2/3` / `2/3` | `0` / `0` | `3/3` / `3/3` | `0` / `0` |
| `pilot_traj_04` | `RETAIN_FIRST` | `0/3` / `0/3` | `0/3` / `0/3` | `0` / `0` | `2/3` / `3/3` | `0` / `0` |
| **Total** | **2 / 2 balanced** | **`3/12` / `3/12`** | **`3/12` / `4/12`** | **`0/12` / `1/12`** | **`10/12` / `12/12`** | **`0` / `0`** |

### Failure-Mode Breakdown Across All 48 Zero-Hint Runs
- `SOLVED`: `13 / 48` (`27.1%`)
- `READ_GOLD_BUT_ZERO_EDITS`: `15 / 48` (`31.2%`) — accessed the exact gold production file, then exhausted steps probing via `run_python` or paging through large files without applying any edit.
- `EDITED_GOLD_HIT_MAX_STEPS`: `9 / 48` (`18.8%`) — edited the gold file, then exhausted the 20-step budget iterating.
- `MALFORMED_DSML_LOOP`: `5 / 48` (`10.4%`, all in `RETAIN`) — parser edge case where malformed hybrid native-XML/JSON (`<｜DSML｜ invoke name="read_file", "path": ...>`) was accepted as `ok=True, dispatch_args={}` rather than rejected as a parse error, shortening exposure in those 5 runs (fixed in `v6.1` without altering legacy v5/v5.1/v6 audit parsers).
- `EDITED_GOLD_PREMATURE_WRONG_FINISH`: `3 / 48` (`6.2%`)
- `EDITED_GOLD_OTHER` (wall timeout / post-edit repeat): `3 / 48` (`6.2%`)
- `LOCALIZATION_MISS_READ` (excluding malformed-DSML loops): **`0 / 43` (`0.0%`)**; `EDITED_WRONG_FILE`: **`0 / 48` (`0.0%`)**.

## 4. Scientific Transition to v6.1 (Separate Preregistered Question)

With Astra's sign-off closing v6 (spontaneous pure-stdlib tool authoring), we opened a **separate, newly preregistered pilot (`Agent Evolution v6.1`, Design 2B)** asking a distinct question targeting the observed post-localization bottleneck: *under symmetric paid post-episode consolidation opportunities, identical frozen base checklists, and strict Block-2 freeze, does carrying a self-authored, schema-grounded procedural debugging playbook (`Arm RETAIN`) persist and produce consistent triggered behavioral use compared to discarding it (`Arm RESET`)?*
