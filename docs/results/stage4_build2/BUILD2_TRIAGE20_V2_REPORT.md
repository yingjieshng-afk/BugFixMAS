# Stage 4 Build 2 Crossed Mechanism Triage (`N = 20` Previously All-Zero Confirm Tasks)

> **Baseline on These Exact 20 Tasks**: **`0/20` (`0.0%`)** across ALL 10 Confirm-196 static single-turn attempts (`STOP` + `A0/A2/A3v3 × 3`).
> **Setup**: Bounded interactive loop (`max_steps = 20`, `T = 0.2`, DashScope-only) with `search_code`, `read_file`, transactional `edit_file` (+ auto syntax rollback), `run_python`, and `run_pytest` on base repo. `errors = 0`.

## 1. Crossed Results (Static 0% vs Build 2 Interactive × Model)

| Arm | Model | **All-20 Solved** | Non-Challenge (`10`) | Challenge (`10`) | Mean Steps | Read Base Test | Ran Pytest | Ran Python | Edits Applied (`>=1`) | Multi-File Edits | Syntax Reverts | Mean USD/Task (`$/fix`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Static_Confirm_All10` | `deepseek-v4.1-flash` | **`0/20` (`0.0%`)** | `0/10` | `0/10` | `1` | `0%` | `0%` | `0%` | `—` | `0` | `—` | `$0.00113` (`—`) |
| **`B2_Flash`** | `deepseek-v4.1-flash` | **`6/20` (`30.0%`)** | `3/10` | `3/10` | `18.4` | `45%` | `55%` | `100%` | `16/20` | `1` | `0` | `$0.01916` (`$0.06387`) |

## 2. Per-Task Ledger (`20` Previously All-Zero Confirm Tasks)

| Task ID | Stratum | `B2_Flash` | `B2_Plus` |
| :--- | :---: | :--- | :--- |
| `sympy__sympy-30514` | `Non-Chal` | fail (max_steps, ed=1) [20st, $0.0205] |
| `sympy__sympy-30575` | `Non-Chal` | fail (max_steps, ed=0) [20st, $0.0165] |
| `sympy__sympy-30950` | `Non-Chal` | **SOLVED** [20st, $0.0158] |
| `sympy__sympy-c58b1641f` | `Non-Chal` | fail (no_progress_repeat, ed=0) [15st, $0.0142] |
| `sympy__sympy-c694151f9` | `Non-Chal` | **SOLVED** [20st, $0.0171] |
| `sympy__sympy-c6bc5cbb1` | `Non-Chal` | fail (max_steps, ed=1) [20st, $0.0179] |
| `sympy__sympy-cee5150f9` | `Non-Chal` | fail (agent_finish, ed=2) [19st, $0.0213] |
| `sympy__sympy-cf28b6da3` | `Non-Chal` | **SOLVED** [19st, $0.0227] |
| `sympy__sympy-30711` | `Non-Chal` | fail (max_steps, ed=0) [20st, $0.0211] |
| `sympy__sympy-30776` | `Non-Chal` | fail (max_steps, ed=2) [20st, $0.0329] |
| `astropy__astropy-ce6180fef` | `Challenge` | fail (agent_finish, ed=1) [18st, $0.0092] |
| `sqlfluff__sqlfluff-8615` | `Challenge` | fail (max_steps, ed=1) [20st, $0.0256] |
| `sqlfluff__sqlfluff-8796` | `Challenge` | fail (no_progress_repeat, ed=0) [14st, $0.0156] |
| `sympy__sympy-30590` | `Challenge` | **SOLVED** [20st, $0.0260] |
| `sympy__sympy-30680` | `Challenge` | fail (agent_finish, ed=5) [20st, $0.0264] |
| `sympy__sympy-31044` | `Challenge` | fail (agent_finish, ed=1) [20st, $0.0212] |
| `sympy__sympy-c2056b30d` | `Challenge` | fail (agent_finish, ed=1) [8st, $0.0050] |
| `sympy__sympy-c7d16ea06` | `Challenge` | **SOLVED** [15st, $0.0127] |
| `sympy__sympy-cbb515afe` | `Challenge` | fail (max_steps, ed=2) [20st, $0.0254] |
| `sympy__sympy-cfbb63340` | `Challenge` | **SOLVED** [20st, $0.0163] |
