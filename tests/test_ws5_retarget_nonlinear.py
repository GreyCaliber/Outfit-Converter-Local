from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from ws5_gorget_restoration import evaluate_energy
from ws5_retarget_nonlinear import backtrack_proposal, curvature_step
from ws5_retarget_nonlinear_synthetic import BOUND, Hinge, ROTATION, run


class NonlinearHingeTests(unittest.TestCase):
    def setUp(self):
        self.hinge = Hinge()
        self.size = len(self.hinge.columns)
        self.axes = np.eye(self.size)

    def test_full_projected_gradient_off_origin(self):
        coefficients = np.linspace(-.011, .014, self.size)
        step = 1e-6
        objective = self.hinge.objective
        numerical = [(objective(coefficients + step * axis)[0]
                      - objective(coefficients - step * axis)[0]) / (2. * step)
                     for axis in self.axes]
        np.testing.assert_allclose(objective(coefficients)[1], numerical, rtol=1e-7, atol=1e-9)

    def test_exact_clean_face_and_displacement_curvature(self):
        hinge = self.hinge

        def penalty_derivative(coefficients):
            posed, individual = hinge.split_motion(coefficients)
            # Reuse the objective with zero local face and hinge stiffness to
            # differentiate only the terms modeled by the QP.
            _, derivative = evaluate_energy(
                local, hinge.clean, hinge.starts + posed, individual, coefficients)
            return hinge.basis.T @ derivative.ravel() + coefficients

        local = type(hinge.local)(hinge.rest, hinge.tris, stiffness=0.)
        step = 1e-6
        numerical = np.column_stack([(penalty_derivative(step * axis)
                                      - penalty_derivative(-step * axis)) / (2. * step)
                                     for axis in self.axes])
        curvature = hinge.curvature()
        np.testing.assert_allclose(curvature, numerical, atol=1e-7, rtol=1e-7)
        np.testing.assert_allclose(curvature, curvature.T, atol=1e-12)
        self.assertGreater(np.linalg.eigvalsh(curvature)[0], 0.)

    def test_repeatable_backtracking_and_equal_scale_control(self):
        first = run(self.hinge)
        self.assertEqual(first, run(Hinge()))
        self.assertLess(first["linear"]["actual_reduction"], 0.)
        self.assertGreater(first["linear"]["predicted_reduction"], 0.)
        accepted = first["quadratic"]
        self.assertEqual([trial["reason"] for trial in accepted["trials"]],
                         ["energy", "energy", "accepted"])
        self.assertEqual(first["equal_scale"]["scale"], accepted["trials"][-1]["scale"])
        control = first["equal_scale"]["linear"]
        self.assertGreater(accepted["actual_reduction"], control["actual_reduction"])
        self.assertLess(accepted["peak_posed_motion"], control["peak_posed_motion"])
        self.assertLess(accepted["peak_clean_strain"], control["peak_clean_strain"])
        for name in ("quadratic", "linear_backtracked"):
            with self.subTest(name=name):
                trial = first[name]
                self.assertEqual(trial["status"], "accepted")
                self.assertGreater(trial["actual_reduction"], 0.)
                self.assertGreaterEqual(trial["actual_reduction"], .1 * trial["predicted_reduction"])
                self.assertLessEqual(trial["linear_violation"], 1e-9)
                self.assertEqual(trial["exact_violation"], 0.)

    def test_rigid_rotation_and_protected_fields(self):
        base = run(self.hinge)["quadratic"]
        rotated = Hinge(ROTATION)
        result = run(rotated)["quadratic"]
        for key in ("energy", "predicted_reduction", "actual_reduction", "peak_posed_motion",
                    "peak_clean_strain", "max_edge_residual"):
            with self.subTest(key=key):
                self.assertAlmostEqual(base[key], result[key], places=10)
        for fixture, trial in ((self.hinge, base), (rotated, result)):
            posed, individual = fixture.split_motion(trial["coefficients"])
            np.testing.assert_array_equal(individual[:, [0, 1, 5]], 0.)
            np.testing.assert_array_equal(individual[:, 2, 0], 0.)
            np.testing.assert_array_equal(individual[:, 3], individual[:, 4])
            np.testing.assert_array_equal(individual[1, :3], 0.)
            self.assertTrue(np.any(individual[:, 3]))
            protected = trial["protections"]
            self.assertEqual(protected["issues"], [])
            self.assertTrue(protected["fixed_fields_exact"])
            self.assertTrue(all(drift == 0. for drift in protected["drift"].values()))
            self.assertLess(protected["peak_pose_reconstruction_error"], 1e-12)
            if fixture is self.hinge:
                unrotated = posed
            else:
                np.testing.assert_allclose(posed, unrotated @ ROTATION, atol=1e-10)

    def test_binding_edge_vetoes_energy_decreasing_step(self):
        base = run(self.hinge)["quadratic"]
        tight = run(Hinge(edge_slack=.001))["quadratic"]
        veto = tight["trials"][2]
        self.assertEqual(veto["scale"], base["trials"][-1]["scale"])
        self.assertAlmostEqual(veto["actual_reduction"], base["actual_reduction"])
        self.assertGreater(veto["actual_reduction"], .1 * veto["predicted_reduction"])
        self.assertLessEqual(veto["linear_violation"], 1e-9)
        self.assertGreater(veto["exact_violation"], 1e-9)
        self.assertEqual(veto["reason"], "constraint")
        self.assertEqual(tight["status"], "accepted")
        self.assertLess(tight["trials"][-1]["scale"], veto["scale"])
        self.assertLessEqual(tight["max_edge_residual"], 0.)

    def test_every_trial_rejected_returns_exact_zero(self):
        result = run(self.hinge, force_reject=True)
        for name in ("quadratic", "linear_backtracked"):
            trial = result[name]
            self.assertEqual(trial["status"], "no_accepted_trial")
            self.assertEqual(trial["actual_reduction"], 0.)
            np.testing.assert_array_equal(trial["coefficients"], np.zeros(self.size))
            self.assertEqual(len(trial["trials"]), 8)
            self.assertTrue(all(row["reason"] == "constraint" for row in trial["trials"]))
            self.assertTrue(any(row["actual_reduction"] > 0. for row in trial["trials"]))

    def test_nonfinite_constraints_fail_closed_at_start_and_at_trial(self):
        hinge = self.hinge
        for invalid in (np.nan, np.inf, -np.inf):
            with self.subTest(invalid=invalid):
                matrix = hinge.matrix.copy()
                matrix[0, 0] = invalid
                with np.errstate(invalid="ignore"):
                    start = curvature_step(hinge.objective, hinge.curvature(), matrix,
                                           hinge.limits, BOUND, hinge.exact_violation)
                self.assertEqual(start.status, "invalid_start")
                np.testing.assert_array_equal(start.coefficients, 0.)

                def exact(step):
                    return invalid if step.any() else 0.

                result = curvature_step(hinge.objective, hinge.curvature(), hinge.matrix,
                                        hinge.limits, BOUND, exact)
                self.assertEqual(result.status, "no_accepted_trial")
                np.testing.assert_array_equal(result.coefficients, 0.)
                self.assertTrue(all(row.reason == "constraint" and row.exact_violation is None
                                    for row in result.trials))

                result = backtrack_proposal(
                    lambda x: (1. - x[0], np.array([-1.])), 1., np.array([.01]),
                    lambda x: x[0], np.array([[1.]]), np.array([invalid]), BOUND,
                    lambda _: 0., attempts=1)
                self.assertEqual(result.status, "no_accepted_trial")
                self.assertEqual(result.trials[0].reason, "constraint")
                self.assertIsNone(result.trials[0].linear_violation)


if __name__ == "__main__":
    unittest.main()
