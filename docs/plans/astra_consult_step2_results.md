# Abstract Methodological & Statistical Consultation: Pre-Registered Dev Counterfactual Diagnostic Results

We followed your recommended pre-registered "invest-before-building" shared-snapshot counterfactual diagnostic protocol on our Dev benchmark (55 native historical Python tasks across 4 open-source repositories; 979 paired branches replayed from identical frozen attempt-0 snapshots, `k = 3` samples per stochastic arm, `T = 0.7`, identical token cap = 1200 for all context arms).

Below are the exact empirical results and pre-registered gate verdicts (no source code, internal prompts, or proprietary details included). We would value your strict top-venue reviewer judgment on (1) what conclusions are now causally established vs not yet identified, (2) our Dev-only iteration plan before unsealing a freshly mined confirmation set (`n = 100–150` independent tasks), and (3) how to frame the final confirmatory hypotheses and paper thesis.

---

## 1. Bidirectional Verifier Distortion on Frozen Attempt-0 Snapshots (`n = 55`)

Split by internal verifier outcome after attempt 0 (using existing non-hidden regression tests + an LLM-synthesized reproduction script validated to fail on the unpatched base commit):
- **Internal Pass (`n = 14`)**: Hidden ground-truth resolve rate = `11/14 (78.6%)` -> **False Positive rate = `3/14 (21.4%)`** (on one repository with new-file hidden tests, FP was `2/2 = 100%`; in our prior 648-trial study on that repo, FP was `29/33 = 87.9%`, of which `17/29 = 58.6%` occurred even when existing regression tests were non-empty).
- **Internal Fail (`n = 41`)**: Hidden ground-truth resolve rate of the already-generated attempt-0 patch (`STOP / keep attempt-0`) = **`16/41 (39.0%)`** -> **False Negative rate = `39.0%`!**
  - Breakdown of the 16 False Negatives: `10/25 (40.0%)` of synthesized-repro failures had buggy/overstrict repro scripts (failing on both buggy and correctly patched code), and `6/12 (50.0%)` of existing-regression failures came from missing test fixtures, pre-existing environment failures, or old-behavior assertions updated by the hidden test patch.

---

## 2. Shared-Snapshot Counterfactual Arms (`n = 40–41` Failed Snapshots + `n = 14` Passed Snapshots)

All D1 arms replay from the exact same frozen attempt-0 snapshot (full attempt-0 cost included in end-to-end USD):

| Decision Point & Arm | Tasks | Task Mean Hidden Resolve | `oracle@3` | `selected@1` (visible-first) | Visible Pass Rate | Mean E2E USD | `$/fix` |
|---|---:|---:|---:|---:|---:|---:|---:|
| D1 `STOP (keep att0)` | 41 | `39.0%` | `39.0%` | `39.0%` | `0.0%` | `$0.00076` | `$0.00195` |
| D1 `Cheap + Stack (T=0, k=1)` | 40 | `45.0%` | `45.0%` | `45.0%` | `2.5%` | `$0.00098` | `$0.00218` |
| D1 `Cheap + Stack (T=0.7, k=3)` | 40 | `42.5%` | `45.0%` | `40.0%` | `0.0%` | `$0.00099` | `$0.00234` |
| D1 `Cheap + NoStack (equal-round control)` | 40 | **`45.8%`** | `47.5%` | `45.0%` | `3.3%` | `$0.00098` | `$0.00213` |
| D1 `Cheap + Stack + Lexical (1200 tok)` | 40 | `40.8%` | `47.5%` | `47.5%` | `2.5%` | `$0.00118` | `$0.00289` |
| D1 `Cheap + Stack + StructSlice v1 (1200 tok)` | 40 | `42.5%` | `47.5%` | `45.0%` | `3.3%` | `$0.00115` | `$0.00271` |
| D1 `StrongModel + Stack (13x retry cost)` | 40 | `36.7%` | `42.5%` | `37.5%` | `1.7%` | `$0.00374` | `$0.01020` |
| D1 `StrongModel + StructSlice v1 (21x retry cost)` | 41 | `35.0%` | `36.6%` | `36.6%` | `3.3%` | `$0.00561` | `$0.01578` |
| D1 `Cheap + OracleBuggyEnclosingFuncs (diag-only)` | 41 | **`50.4%`** | **`53.7%`** | `48.8%` | `9.9%` | `$0.00110` | `$0.00222` |
| D2 `Accept att0` | 14 | `78.6%` | `78.6%` | `78.6%` | `100.0%` | `$0.00077` | `$0.00098` |
| D2 `Extra Discriminating Repro + Conditional Retry` | 14 | **`81.0%`** | **`85.7%`** | `78.6%` | `59.5%` | `$0.00159` | `$0.00196` |

Key paired cluster contrasts (exact sign-flip + BCa 95% CI, SESOI = `+5.0 pp`):
1. **Causal effect of traceback (`Cheap+Stack - Cheap+NoStack`)**: **`-3.33 pp`**, 95% CI `[-13.3, +1.7]` (`p = 0.531`) -> **Practical benefit (+5 pp) ruled out**! Withholding the traceback actually outperformed providing it because spurious repro/regression tracebacks mislead retries.
2. **Compute escalation (`Strong+Stack - Cheap+Stack` / `Strong+Struct - Cheap+Struct`)**: **`-5.83 pp` `[-18.3, +0.0]`** and **`-6.67 pp` `[-18.3, -1.7]`** -> **Strictly non-positive**! Root cause: the strong model had 8–11 compile/edit-format failures vs 0–1 for the cheap model.
3. **Retrieval/Scope ceiling (`OracleBuggyEnclosingFuncs - StructSlice v1`)**: **`+9.17 pp`**, 95% CI **`[+1.7, +19.2]`**, `p = 0.078` (on only `n = 40` tasks)! Meanwhile `StructSlice v1 - Lexical` was only `+1.67 pp` `[-2.5, +5.8]`.
   - Forensic diagnosis of why `OracleBuggyEnclosingFuncs` won `+9.17 pp` while `StructSlice v1` did not: (a) in `20%` of tasks, the necessary edits span `> 71` lines (exceeding the fixed local window), especially nested helper functions inside long outer functions (missing outer function header/local imports) or sibling classes/methods in the same file; (b) `StructSlice v1` prioritized generic cross-file attribute links, which saturated the 1200-token budget on `34/40` tasks with high-frequency ubiquitous attributes instead of enclosing scope & same-file contract relations.
4. **D2 stratified by degenerate regression test (`n_existing_test_files == 0`)**:
   - On `degenerate=True, repro_valid=False` (`n=1`): `0.0% -> 66.7%` (`+66.7 pp`).
   - On `degenerate=False, repro_valid=True` (`n=9`): `88.9% -> 85.2%` (`-3.7 pp`) due to `12/27` false-alarm retries on already-correct patches!
5. **Cross-fitted Router & Online Learning Diagnostics (`n = 55`)**:
   - Denoised end-to-end action-library oracle over best fixed: `+4.85 pp` 95% CI `[+1.82, +8.48]`, but **cross-fitted learnable gain using pre-decision features was `-1.85 pp`** (`H1: Frozen Router vs Best Fixed = -2.42 pp`, 95% CI `[-9.7, -1.2]` -> practical routing gain ruled out on Dev!).
   - **Visible-proxy decoupling**: Across retry branches, `visible_pass` vs `hidden_resolved` correlation was **`Pearson r = 0.125`** (because failed snapshots re-ran the same broken attempt-0 repro/regression check, yielding `0–3%` visible pass rate even when `42–50%` of patches passed hidden ground-truth tests!). Our pre-registered freeze guard automatically froze online value updates (`P3_Online == P2_Frozen`, `H2 = -0.12 pp`, TOST equivalent).

---

## 3. Specific Strategic & Methodological Questions for You

1. **Obeying Gate G3 (`FIX_INDEX_FIRST`) before touching the sealed Confirmation Set**:
   - We have designed a general, zero-leakage v2 static slicer (adding nested-function outer-scope recovery, NameError top-level import recovery, same-file symbol/call priority before cross-file edges, and IDF filtering to drop ubiquitous high-frequency attributes) and plan to run a cheap Dev verification (`2` arms × `41` snapshots × `k=3`, `~$0.12`): `StructSlice_v2 + Stack` and `StructSlice_v2 + NoStack` (forming a clean `2 × 2` of `{Default Window, StructSlice_v2} × {Stack, NoStack}`).
   - Is this Dev-only verification clean methodologically (no peeking at Confirm), and what Dev gain threshold should `StructSlice_v2` pass vs `Lexical` and `Default` to justify graduating to the sealed Confirmation Set (`n = 100–150`)?
2. **Strategic Pivot Decision — What Should the Confirmatory Primary Hypotheses Be on the Sealed Confirmation Set (`n = 100–150`)?**
   - Given that Dev already formally ruled out: (a) cross-task prompt memory (Stage 2 TOST upper `< +5 pp`), (b) strong-model escalation (`-5.8` to `-6.7 pp`), (c) raw traceback benefit (`-3.3 pp`), (d) pre-decision cross-fitted routing (`-2.4 pp`), and (e) online continual value updating (`r = 0.125` visible-proxy decoupling),
   - Should our sealed Confirm-Set (`n = 100–150`) confirmatory family:
     - **(Option A)** Drop learned cross-task routing & strong-model escalation from confirmatory claims entirely, and pre-register a razor-sharp 2-hypothesis confirmatory study on **same-task scope-complete structural slicing (`StructSlice_v2`) + verifier denoising (withholding/gating unreliable tracebacks & degenerate-only D2 verification)** vs `Default Stack` and equal-budget `Lexical`, while presenting the Stage 2 + Dev Step 2 failures of continual prompt memory / learned routing / visible-proxy online learning as a **rigorous information-boundary empirical thesis**?
     - **(Option B)** Still include a lightweight 2-action verifier-gated policy (`STOP` vs `StructSlice_v2_NoStack`) alongside Option A?
3. **Resolving the `visible_pass` (`0–3%`) vs `hidden_resolved` (`42–50%`) Paradox**:
   - In our shared-snapshot retry loop, reusing the exact `att0` synthesized repro script caused `visible_pass_rate = 0–3%` on retries even when `45–50%` of patches fixed the true bug. Is this a genuine general lesson about LLM-synthesized test verifiers ("freezing a noisy synthetic verifier creates a systematic false-negative lock-in that decouples online learning from true correctness, `r = 0.125`"), or is there a clean, zero-leakage way to distinguish valid vs broken synthetic repros before deciding to retry?
4. **Top-Venue Paper Positioning**:
   - If `StructSlice_v2` closes a meaningful fraction of the `+9.2 pp` gap on Confirm (`n = 100–150`) while all cross-task continual learning / escalation / raw-traceback mechanisms remain bounded below `+5 pp`, what is the strongest, most reviewer-proof title/thesis structure for a top ML/SE venue?
