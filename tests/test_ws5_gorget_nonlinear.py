from contextlib import ExitStack
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
import ws5_gorget_nonlinear as nonlinear
import ws5_gorget_restoration as restoration
from ws5_retarget_nonlinear_synthetic import Hinge


class CachedNonlinearTests(unittest.TestCase):
    def test_sparse_hvp_matches_dense_fixture_model(self):
        hinge = Hinge()
        apply = nonlinear.projected_curvature(hinge.clean, hinge.starts, hinge.basis)
        dense = hinge.curvature()
        for direction in np.eye(dense.shape[0]):
            np.testing.assert_allclose(apply(direction), dense @ direction, rtol=1e-12, atol=1e-12)
        coefficients = np.linspace(-.011, .014, dense.shape[0])
        objective = nonlinear.projected_objective(hinge.local, hinge.clean, hinge.starts, hinge.basis)
        self.assertAlmostEqual(objective(coefficients)[0], hinge.objective(coefficients)[0])
        np.testing.assert_array_equal(objective(coefficients)[1], hinge.objective(coefficients)[1])

    def test_sparse_solver_accepts_and_rejects_deterministically(self):
        def solve_fixture(slack):
            hinge = Hinge(edge_slack=slack)

            def exact(_, starts, pose_basis, coefficients):
                np.testing.assert_array_equal(starts, hinge.starts)
                np.testing.assert_array_equal((pose_basis @ coefficients).reshape(starts.shape),
                                              hinge.split_motion(coefficients)[0])
                return hinge.exact_violation(coefficients)

            # Replace the cached judge's 4u threshold with the synthetic hinge's edge cap.
            with patch.object(nonlinear, "stretch_violation", side_effect=exact), patch.object(
                    restoration, "solve_step", wraps=restoration.solve_step) as oracle:
                result = nonlinear.solve(hinge.local, hinge.clean, hinge.starts, hinge.basis,
                                         [csr_matrix(hinge.matrix)], [hinge.limits], None)
            self.assertEqual(oracle.call_count, 16)
            self.assertEqual(oracle.call_args.kwargs["primal_feasibility_tolerance"], 1e-9)
            return result

        coefficients, report = solve_fixture(.40)
        again, repeated_report = solve_fixture(.40)
        np.testing.assert_array_equal(coefficients, again)
        self.assertEqual(report, repeated_report)
        self.assertEqual([row["reason"] for row in report["trials"]], ["energy", "energy", "accepted"])
        self.assertGreater(report["trials"][-1]["actual_reduction"], 0.)

        rejected, rejection = solve_fixture(0.)
        self.assertIsNone(rejected)
        self.assertEqual(rejection["status"], "no_accepted_trial")
        self.assertEqual(len(rejection["trials"]), 8)
        self.assertTrue(all(row["reason"] == "constraint" for row in rejection["trials"]))
        self.assertGreater(rejection["trials"][2]["actual_reduction"], 0.)

    def test_lp_failure_reaches_solver_diagnostics(self):
        hinge = Hinge()
        with patch.object(nonlinear, "stretch_violation", return_value=0.), patch.object(
                restoration, "solve_step", return_value=SimpleNamespace(success=False, message="time limit")):
            coefficients, report = nonlinear.solve(
                hinge.local, hinge.clean, hinge.starts, hinge.basis, [csr_matrix(hinge.matrix)],
                [hinge.limits], None)
        self.assertIsNone(coefficients)
        self.assertEqual(report["status"], "model_failed")
        self.assertIn("LP oracle failed: time limit", report["message"])

    def test_exact_gate_uses_frozen_judge_rule_without_rounding(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [20., 0., 0.]])
        starts = np.array([[[0., 0., 0.], [5., 0., 0.], [40., 0., 0.]]])
        scorer = SimpleNamespace(probe=SimpleNamespace(Metrics=Metrics), rest=rest,
                                 edges=(np.array([0, 0]), np.array([1, 2])))
        column = np.zeros((starts.size, 1))
        column[3, 0] = 1.
        self.assertEqual(nonlinear.stretch_violation(scorer, starts, csr_matrix(column), np.array([0.])), 0.)
        self.assertGreater(nonlinear.stretch_violation(
            scorer, starts, csr_matrix(column), np.array([1e-10])), 0.)

    def test_cli_vetoes_decoded_energy_increase_and_exports_once(self):
        hinge = Hinge()
        guards, halves, quarters = ([{"pose_key": str(i)} for i in range(lo, hi)]
                                     for lo, hi in ((0, 27), (27, 47), (47, 87)))
        state = dict(scoring={}, capture=dict(guards=guards), cloth=dict(fields=hinge.fields, xf=None),
                     block_map={})
        sg = SimpleNamespace(verts=hinge.rest)
        context = (sg, *[None] * 7, hinge.locked, hinge.frozen_x, hinge.groups)
        identity = dict(run=restoration.CAPTURE, fingerprint={})
        probe = SimpleNamespace(MorphEngine=SimpleNamespace(read_osd=lambda _: (1, {"Breasts": ()})),
                                peak_working_set_bytes=lambda: 1)
        masks = dict(spike=np.zeros(6, bool), fold=np.zeros(2, bool),
                     smear=np.zeros(2, bool), crush=np.zeros(2, bool))
        judge = dict(float_n=0, mid_cross=0)
        scored = {p["pose_key"]: dict(judge=judge, masks=masks) for p in [*guards, *halves, *quarters]}
        scorer = SimpleNamespace(tris=hinge.tris, rest=hinge.rest, valid=np.ones(2, bool), edges=None,
                                 poses=lambda _: [hinge.rest] * 87, score=lambda _: scored,
                                 sliders=lambda *_: {"Breasts": dict(masks=masks, peak=0.)})
        columns = [(np.array([3, 4]), 1, 0)]
        decoded = dict(hinge.fields)
        decoded["Breasts"] = decoded["Breasts"].copy()
        decoded["Breasts"][[3, 4], 1] += .00390625
        after = dict(restoration.EXPECTED, introduced=dict(restoration.EXPECTED["introduced"], fold=2138))

        def serialize(_, corrections, names, mapping, xf, morph, path):
            del names, mapping, xf, morph
            np.testing.assert_array_equal(corrections[0, :, 1], [0., 0., 0., .004, .004, 0.])
            path.write_bytes(b"synthetic")
            return decoded

        cases = ((.9, "passed"), (1., "rejected"), (1.1, "rejected"), (np.nan, "rejected"), (None, "rejected"))
        for decoded_energy, status in cases:
            with self.subTest(decoded_energy=decoded_energy), TemporaryDirectory() as folder:
                output = Path(folder) / "screen"
                if decoded_energy is None:
                    solver = Mock(return_value=(None, dict(status="no_accepted_trial", message="No feasible trial")))
                else:
                    solver = Mock(return_value=(np.array([.004]), dict(status="accepted", objective_before=1.)))
                argv = ["ws5_gorget_nonlinear.py", "capture", "trim", "--verify-zaps", "--output", str(output)]
                patches = (patch.object(sys, "argv", argv),
                      patch.object(restoration.ws5_cached, "load_probe", return_value=probe),
                      patch.object(restoration.cache, "digest", return_value=restoration.TRIM_SHA),
                      patch.object(restoration, "read_capture", return_value=(identity, state)),
                      patch.object(restoration.cache, "verify"),
                      patch.object(restoration.feasibility, "pose_context", return_value=context),
                      patch.object(restoration, "midpoints", side_effect=[halves, quarters]),
                      patch.object(restoration.fit, "eligible_fields", return_value=["Breasts"]),
                      patch.object(restoration.fit, "decode_fields", return_value=hinge.fields),
                      patch.object(restoration, "PanelScorer", return_value=scorer),
                      patch.object(restoration, "summarize", side_effect=[restoration.EXPECTED, {}, after]),
                      patch.object(restoration, "rank_patch", return_value=(hinge.patch.copy(), {})),
                      patch.object(restoration, "shared_basis", return_value=(None, columns)),
                      patch.object(restoration, "witness_constraints", return_value=([], [])),
                      patch.object(restoration, "evaluate_energy", return_value=(decoded_energy, None)),
                      patch.object(restoration.audit, "supported_pre_stress", return_value=(hinge.fields, None)),
                      patch("builtins.print"))
                with ExitStack() as stack:
                    for patcher in patches:
                        stack.enter_context(patcher)
                    write = stack.enter_context(patch.object(restoration.fit, "serialize", side_effect=serialize))
                    audit = stack.enter_context(patch.object(restoration.audit, "audit", return_value={}))
                    self.assertEqual(restoration.main(solver=solver), int(status != "passed"))
                solver.assert_called_once()
                report = json.loads((output / "screening.json").read_text())
                self.assertEqual(report["status"], status)
                self.assertEqual((output / "candidate.osd").exists(), status == "passed")
                if decoded_energy is None:
                    write.assert_not_called()
                    audit.assert_not_called()
                    self.assertFalse((output / "proposal.osd").exists())
                    self.assertEqual(report["reasons"], ["No feasible trial"])
                else:
                    write.assert_called_once()
                    audit.assert_called_once()
                    self.assertEqual(report["solver"]["objective_after"],
                                     decoded_energy if np.isfinite(decoded_energy) else None)
                    self.assertEqual((output / "proposal.osd").exists(), status == "rejected")
                    expected_reasons = [] if status == "passed" else ["Decoded objective did not decrease"]
                    self.assertEqual(report["reasons"], expected_reasons)


if __name__ == "__main__":
    unittest.main()
