"""Stage 3 M3 unit, information-flow invariance, and end-to-end replay tests.

Covers `src.evaluation.contract_router` and `scripts.run_stage3_policy_replay`.
Compatible with both `pytest` and `python3 -m unittest`.
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import tempfile
import unittest

from src.evaluation.contract_router import (
    ContractEvidenceRouter,
    ContractFeaturizer,
    LaplaceLogisticModel,
    VisibleProxyCalibrator,
    build_heuristic_decision,
)
import scripts.run_stage3_policy_replay as replay_mod


def _make_synthetic_dataset(n_tasks: int = 36, seed: int = 42) -> tuple[list[dict], list[dict]]:
    """Build a realistic heterogeneous Dev dataset with clear complementarity across D1 & D2."""
    rng = random.Random(seed)
    repos = ("sympy", "sqlfluff", "requests", "astropy")
    snaps: list[dict] = []
    rows: list[dict] = []

    for i in range(n_tasks):
        repo = repos[i % len(repos)]
        sid = f"snap_{i:03d}"
        tid = f"{repo}__{repo}-{1000 + i}"
        regime = (i // len(repos)) % 4  # Every repo has all 4 regimes evenly!

        if regime == 0:
            snap = {
                "snapshot_id": sid,
                "task_id": tid,
                "repo": repo,
                "att0_failed": True,
                "att0_stage": "repro_fail",
                "att0_patch": "+++ b/pkg/mod.py\n+    return x\n",
                "feedback_ctx": "AttributeError: 'Obj' object has no attribute 'to_dense'",
                "repro_out_on_buggy": "AttributeError: 'Obj' object has no attribute 'to_dense'",
                "repro_valid": True,
                "regression_degenerate": False,
                "n_regression_files": 1,
                "att0_out_tokens": 700,
                "att0_usd": 0.0007,
            }
            ev_meta = {"unresolved_counts": {"callers_outside": 0, "overrides_outside": 0, "attr_consumers_outside": 0, "traceback_frames_outside": 0, "min_ast_hops_tb_to_edit": 0}}
            win_probs = {
                "A_STOP_keep_att0": 0.95,
                "A0_cheap_stack_T0": 0.30,
                "A0_cheap_stack": 0.30,
                "A1_cheap_nostack": 0.25,
                "A2_cheap_lexical": 0.30,
                "A3_cheap_struct": 0.30,
                "A4_strong_stack": 0.22,
                "A5_strong_struct": 0.25,
                "A6_oracle_ctx_diag": 0.35,
            }
        elif regime == 1:
            snap = {
                "snapshot_id": sid,
                "task_id": tid,
                "repo": repo,
                "att0_failed": True,
                "att0_stage": "repro_fail",
                "att0_patch": "+++ b/pkg/mod.py\n-    a = 1\n+    a = 2\n",
                "feedback_ctx": "AssertionError: wrong semantic output",
                "repro_out_on_buggy": "ValueError: different buggy error",
                "repro_valid": True,
                "regression_degenerate": False,
                "n_regression_files": 1,
                "att0_out_tokens": 900,
                "att0_usd": 0.0008,
            }
            ev_meta = {"unresolved_counts": {"callers_outside": 4, "overrides_outside": 2, "attr_consumers_outside": 3, "config_links_outside": 2, "traceback_frames_outside": 2, "min_ast_hops_tb_to_edit": 1}}
            win_probs = {
                "A_STOP_keep_att0": 0.0,
                "A0_cheap_stack_T0": 0.15,
                "A0_cheap_stack": 0.15,
                "A1_cheap_nostack": 0.05,
                "A2_cheap_lexical": 0.25,
                "A3_cheap_struct": 0.92,
                "A4_strong_stack": 0.14,
                "A5_strong_struct": 0.90,
                "A6_oracle_ctx_diag": 0.95,
            }
        elif regime == 2:
            snap = {
                "snapshot_id": sid,
                "task_id": tid,
                "repo": repo,
                "att0_failed": True,
                "att0_stage": "patch_apply",
                "att0_patch": "",
                "feedback_ctx": "patch_apply:not_applied:block_failed",
                "repro_out_on_buggy": "",
                "repro_valid": False,
                "regression_degenerate": False,
                "n_regression_files": 1,
                "att0_out_tokens": 500,
                "att0_usd": 0.0006,
            }
            ev_meta = {"unresolved_counts": {"callers_outside": 0, "overrides_outside": 0, "attr_consumers_outside": 0, "traceback_frames_outside": 0, "min_ast_hops_tb_to_edit": -1}}
            win_probs = {
                "A_STOP_keep_att0": 0.0,
                "A0_cheap_stack_T0": 0.85,
                "A0_cheap_stack": 0.85,
                "A1_cheap_nostack": 0.20,
                "A2_cheap_lexical": 0.70,
                "A3_cheap_struct": 0.75,
                "A4_strong_stack": 0.72,
                "A5_strong_struct": 0.70,
                "A6_oracle_ctx_diag": 0.85,
            }
        else:
            is_deg = ((i % len(repos)) % 2 == 0)
            snap = {
                "snapshot_id": sid,
                "task_id": tid,
                "repo": repo,
                "att0_failed": False,
                "att0_stage": "internal_pass",
                "att0_patch": "+++ b/pkg/mod.py\n+    pass\n",
                "feedback_ctx": "",
                "repro_out_on_buggy": "",
                "repro_valid": not is_deg,
                "regression_degenerate": is_deg,
                "n_regression_files": 0 if is_deg else 1,
                "att0_out_tokens": 600,
                "att0_usd": 0.0006,
            }
            ev_meta = {}
            win_probs = {
                "V0_accept": 0.10 if is_deg else 0.95,
                "V1_verify_more": 0.90 if is_deg else 0.95,
            }

        snaps.append(snap)
        dp = "D1" if snap["att0_failed"] else "D2"
        arm_costs = {
            "A_STOP_keep_att0": 0.0,
            "A0_cheap_stack_T0": 0.0004,
            "A0_cheap_stack": 0.0004,
            "A1_cheap_nostack": 0.0004,
            "A2_cheap_lexical": 0.0005,
            "A3_cheap_struct": 0.0005,
            "A4_strong_stack": 0.0040,
            "A5_strong_struct": 0.0045,
            "A6_oracle_ctx_diag": 0.0005,
            "V0_accept": 0.0,
            "V1_verify_more": 0.0005,
        }
        for act, prob in win_probs.items():
            k = 1 if act in {"A_STOP_keep_att0", "A0_cheap_stack_T0", "V0_accept"} else 3
            for sidx in range(k):
                hid = rng.random() < prob
                vis = hid if rng.random() < 0.85 else (not hid)
                if act == "A_STOP_keep_att0":
                    vis = False
                elif act == "V0_accept":
                    vis = True
                rows.append(
                    {
                        "snapshot_id": sid,
                        "task_id": tid,
                        "repo": repo,
                        "decision_point": dp,
                        "action": act,
                        "sample_idx": sidx,
                        "temperature": 0.0 if k == 1 else 0.7,
                        "patch_sha": f"sha_{sid}_{act}_{sidx}",
                        "visible_pass": vis,
                        "hidden_resolved": hid,
                        "usd": arm_costs[act],
                        "tokens_by_model": {},
                        "wall_s": 1.0 + 0.5 * sidx,
                        "att0_usd": snap["att0_usd"],
                        "extra_meta": {
                            "att0_stage": snap["att0_stage"],
                            "repro_valid": snap["repro_valid"],
                            "orig_repro_valid": snap["repro_valid"],
                            "regression_degenerate": snap["regression_degenerate"],
                            "caught_false_pass": bool(act == "V1_verify_more" and regime == 3 and snap["regression_degenerate"]),
                            "evidence_pack_meta": ev_meta if "struct" in act else None,
                        },
                    }
                )
    return snaps, rows


class TestContractRouter(unittest.TestCase):
    def test_featurizer_information_flow_invariance(self) -> None:
        fz = ContractFeaturizer(include_repo_id=False)
        snap_a = {
            "task_id": "sympy__sympy-111",
            "repo": "sympy",
            "att0_stage": "repro_fail",
            "att0_patch": "+++ b/sympy/a.py\n-x=1\n+x=2\n",
            "feedback_ctx": "AttributeError: 'M' object has no attribute 'to_dense'",
            "repro_out_on_buggy": "AttributeError: 'M' object has no attribute 'to_dense'",
            "repro_valid": True,
            "regression_degenerate": False,
            "n_regression_files": 1,
            "att0_out_tokens": 800,
        }
        # Mutate task_id, repo, file path, and add hidden_resolved/gold_patch -> feature vector MUST be identical!
        snap_b = dict(snap_a)
        snap_b["task_id"] = "sqlfluff__sqlfluff-99999"
        snap_b["repo"] = "sqlfluff"
        snap_b["att0_patch"] = "+++ b/completely/different/path.py\n-y=1\n+y=2\n"
        snap_b["hidden_resolved"] = True
        snap_b["gold_patch"] = "secret gold patch"

        xa = fz.featurize(snap_a)
        xb = fz.featurize(snap_b)
        self.assertEqual(len(xa), fz.dim)
        self.assertEqual(xa, xb)
        # Verify unchanged repro error & script API bug flags fired
        idx_unchanged = fz.feature_names.index("repro_err_unchanged")
        idx_api = fz.feature_names.index("repro_err_script_api")
        self.assertEqual(xa[idx_unchanged], 1.0)
        self.assertEqual(xa[idx_api], 1.0)

    def test_laplace_logistic_fit_uncertainty_clone_and_online_update(self) -> None:
        xs = [[1.0, 2.0, 0.0]] * 10 + [[1.0, -2.0, 0.0]] * 10
        ys = [1.0] * 10 + [0.0] * 10
        m = LaplaceLogisticModel(dim=3, l2_reg=1.0).fit(xs, ys)
        p_pos, u_in = m.predict_proba_and_uncertainty([1.0, 2.0, 0.0])
        p_neg, _ = m.predict_proba_and_uncertainty([1.0, -2.0, 0.0])
        _, u_ood = m.predict_proba_and_uncertainty([1.0, 0.0, 5.0])
        self.assertGreater(p_pos, 0.85)
        self.assertLess(p_neg, 0.15)
        self.assertGreater(u_ood, u_in)

        # Identical clone invariant (P3_init == P2)
        m2 = m.clone()
        self.assertEqual(m.weights, m2.weights)
        self.assertEqual(m.predict_proba_and_uncertainty([1.0, 1.0, 1.0]), m2.predict_proba_and_uncertainty([1.0, 1.0, 1.0]))

        # Online update moves prediction toward observed proxy
        p_before, _ = m2.predict_proba_and_uncertainty([1.0, 0.0, 2.0])
        for _ in range(5):
            m2.online_update([1.0, 0.0, 2.0], 1.0)
        p_after, _ = m2.predict_proba_and_uncertainty([1.0, 0.0, 2.0])
        self.assertGreater(p_after, p_before)
        # Original frozen model untouched!
        self.assertEqual(m.n_obs, 20)
        self.assertEqual(m2.n_obs, 25)

    def test_calibrator_decoupling_freeze_guard(self) -> None:
        # Decoupled noisy visible signal -> must freeze online value updates
        decoupled_rows = [
            {"decision_point": "D1", "visible_pass": (i % 2 == 0), "hidden_resolved": (i % 3 == 0), "extra_meta": {}}
            for i in range(30)
        ]
        cal = VisibleProxyCalibrator(min_corr=0.25).fit(decoupled_rows)
        self.assertTrue(cal.proxy_decoupled)

        # Strongly aligned visible signal -> allows online updates
        aligned_rows = [
            {"decision_point": "D1", "visible_pass": (i % 2 == 0), "hidden_resolved": (i % 2 == 0), "extra_meta": {}}
            for i in range(30)
        ]
        cal2 = VisibleProxyCalibrator(min_corr=0.25).fit(aligned_rows)
        self.assertFalse(cal2.proxy_decoupled)
        self.assertGreater(cal2.dev_pearson_r, 0.9)

    def test_router_learns_complementarity_budget_guard_and_history_leak_check(self) -> None:
        snaps, rows = _make_synthetic_dataset(n_tasks=40, seed=7)
        snap_map = {s["snapshot_id"]: s for s in snaps}
        _, ev_map = replay_mod.build_branch_index(rows)

        router = ContractEvidenceRouter(
            featurizer=ContractFeaturizer(include_repo_id=False),
            cost_lambda=5.0,
            uncertainty_kappa=0.2,
        ).fit_from_branch_table(rows, snap_map, ev_map)

        # Regime 0 (spurious repro FN) -> router should prefer A_STOP_keep_att0
        s_reg0 = next(s for s in snaps if s["att0_stage"] == "repro_fail" and "to_dense" in s["feedback_ctx"])
        d0 = router.select_action(s_reg0, decision_point="D1", evidence_meta=ev_map.get(s_reg0["snapshot_id"]))
        self.assertEqual(d0.action, "A_STOP_keep_att0")

        # Regime 1 (out-of-window contract) -> router should prefer A3_cheap_struct (cheaper than A5 with same accuracy!)
        s_reg1 = next(s for s in snaps if s["att0_stage"] == "repro_fail" and "AssertionError" in s["feedback_ctx"])
        d1 = router.select_action(s_reg1, decision_point="D1", evidence_meta=ev_map.get(s_reg1["snapshot_id"]))
        self.assertEqual(d1.action, "A3_cheap_struct")

        # Zero remaining budget -> MUST choose zero-cost STOP/V0
        d_zero = router.select_action(s_reg1, decision_point="D1", remaining_budget_usd=0.0)
        self.assertEqual(d_zero.action, "A_STOP_keep_att0")

        # Online feedback keeps history strictly leak-free
        r_online = router.clone()
        r_online.observe_online_feedback(
            step_idx=0,
            snap=snaps[0],
            decision=d0,
            visible_pass=False,
            observed_usd=0.0,
        )
        r_online.assert_history_leak_free()

        # Heuristic sanity check on D2 degenerate vs D1 spurious repro
        deg_d2 = next(s for s in snaps if (not s["att0_failed"]) and s["regression_degenerate"])
        h_d2 = build_heuristic_decision(deg_d2, decision_point="D2", allowed_actions=["V0_accept", "V1_verify_more"])
        self.assertEqual(h_d2.action, "V1_verify_more")
        reg0 = next(s for s in snaps if s["att0_stage"] == "repro_fail" and "to_dense" in s["feedback_ctx"])
        h_d1 = build_heuristic_decision(reg0, decision_point="D1", allowed_actions=["A_STOP_keep_att0", "A0_cheap_stack"])
        self.assertEqual(h_d1.action, "A_STOP_keep_att0")

    def test_end_to_end_step2_and_step3_replay_pipeline(self) -> None:
        snaps, rows = _make_synthetic_dataset(n_tasks=48, seed=123)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "reports"
            diag = replay_mod.analyze_step2_diagnostics(rows, snaps)
            self.assertEqual(diag["n_active_snapshots"], 48)
            self.assertIn("PASS", diag["gates"]["G1_routing_headroom"]["status"])
            self.assertIn("KEEP_STRUCT", diag["gates"]["G3_structural_index"]["status"])
            self.assertIn("PRUNE_STRONG", diag["gates"]["G4_model_escalation"]["status"])

            replay = replay_mod.run_step3_policy_replay(
                dev_branch_rows=rows,
                dev_snapshots=snaps,
                cost_lambda=5.0,
                uncertainty_kappa=0.2,
                n_streams=4,
            )
            pols = replay["policies_per_task_regime"]
            # Cross-fitted P2 VAR router must clearly beat P0 BestFixed and R0 Anchor on heterogeneous tasks!
            self.assertGreater(
                pols["P2_VAR_Frozen_CrossRepo"]["e2e_resolve_rate"],
                pols["P0_BestFixed"]["e2e_resolve_rate"] + 0.10,
            )
            self.assertGreater(
                pols["P1_VerifierHeuristic"]["e2e_resolve_rate"],
                pols["R0_Anchor"]["e2e_resolve_rate"] + 0.15,
            )

            # Render all reports & SVGs cleanly
            out_dir.mkdir(parents=True, exist_ok=True)
            replay_mod.render_task_arm_heatmap_svg(out_dir / "step2_task_arm_heatmap.svg", diag)
            (out_dir / "step2_diagnostic_report.md").write_text(replay_mod.build_step2_markdown(diag), encoding="utf-8")
            replay_mod.render_pareto_svg(out_dir / "step3_pareto_frontier.svg", replay)
            (out_dir / "step3_policy_replay_report.md").write_text(replay_mod.build_step3_markdown(replay), encoding="utf-8")

            for fn in (
                "step2_task_arm_heatmap.svg",
                "step2_diagnostic_report.md",
                "step3_pareto_frontier.svg",
                "step3_policy_replay_report.md",
            ):
                fp = out_dir / fn
                self.assertTrue(fp.exists() and fp.stat().st_size > 200, f"Missing/empty output {fn}")


if __name__ == "__main__":
    unittest.main()
