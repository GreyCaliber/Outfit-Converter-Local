from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from ws5_retarget_edge_curvature_synthetic import compare, edge_hessian_vector, solve_curvature
from ws5_retarget_edge_energy_synthetic import EdgeHinge, ROTATION


class EdgeCurvatureTests(unittest.TestCase):
    def setUp(self):
        self.fixture = EdgeHinge()

    def test_exact_edge_hessian_matches_finite_differences_and_is_psd(self):
        fixture = self.fixture
        axes = np.eye(len(fixture.columns))
        weights = np.array([[spec["weights"][name] for name in fixture.names] for spec in fixture.panel])
        move = np.linalg.solve(weights, [.24, .08]) * .5
        mixed = fixture.zero.copy()
        for index, (members, axis, slider) in enumerate(fixture.columns):
            if axis == 2:
                mixed[index] = move[slider] if 4 in members else -move[slider]
        vectors = fixture.start_vectors + (fixture.edge_basis @ mixed).reshape(fixture.start_vectors.shape)
        np.testing.assert_array_equal(np.linalg.norm(vectors, axis=-1) > fixture.target_lengths,
                                      [[False], [True]])

        for coefficients in (fixture.zero, mixed):
            product = edge_hessian_vector(fixture, coefficients)
            exact = np.column_stack([product(axis) for axis in axes])
            h = 1e-6
            numerical = np.column_stack([(fixture.penalty(coefficients + h * axis)[1]
                                          - fixture.penalty(coefficients - h * axis)[1]) / (2. * h) for axis in axes])
            np.testing.assert_allclose(exact, numerical, atol=1e-7, rtol=1e-7)
            np.testing.assert_allclose(exact, exact.T, atol=1e-12)
            self.assertGreaterEqual(np.linalg.eigvalsh(exact).min(), -1e-12)

        first_order = fixture.solve(use_penalty=True)
        self.assertEqual(fixture.penalty(first_order.coefficients)[0], 0.)
        inactive_product = edge_hessian_vector(fixture, first_order.coefficients)
        for axis in axes:
            np.testing.assert_array_equal(inactive_product(axis), 0.)

    def test_base_guard_uses_the_same_proposal_and_vetoes_full_and_half_steps(self):
        report = compare(self.fixture)
        unguarded = report["edge_curvature"]
        guarded = report["edge_curvature_base_guard"]
        self.assertEqual(unguarded["status"], "accepted")
        self.assertEqual(guarded["status"], "accepted")
        self.assertGreater(unguarded["base_energy_change"], 0.)
        self.assertLess(guarded["base_energy_change"], 0.)
        self.assertLess(guarded["actual_energy_change"], 0.)
        trials = guarded["trials"]
        self.assertEqual([row["scale"] for row in trials], [1., .5, .25])
        self.assertEqual([row["base_veto"] for row in trials], [True, True, False])
        self.assertEqual([row["reason"] for row in trials], ["constraint", "constraint", "accepted"])
        self.assertTrue(all(row["edge_cap_violation"] == 0. and row["actual_reduction"] > 0. for row in trials))
        np.testing.assert_array_equal(guarded["coefficients"], .25 * np.array(unguarded["coefficients"]))
        self.assertLess(guarded["peak_adjacent_growth"], unguarded["peak_adjacent_growth"])
        self.assertLess(guarded["peak_clean_strain"], unguarded["peak_clean_strain"])
        for pose in ("winter", "plus"):
            self.assertGreater(guarded["poses"][pose]["ranked_edge_signed_projection"][0], 0.)
            self.assertLess(guarded["poses"][pose]["ranked_edge_delta"][0], 0.)
            self.assertGreater(guarded["poses"][pose]["tip_triangle_area_retention"],
                               unguarded["poses"][pose]["tip_triangle_area_retention"])
        self.assertLess(report["edge_first_order"]["poses"]["winter"]["ranked_edge_signed_projection"][0], 0.)
        self.assertLess(report["edge_first_order"]["poses"]["winter"]["tip_triangle_area_retention"], .01)
        self.assertEqual(guarded["protections"]["issues"], [])

    def test_rotation_and_exact_forced_rejection(self):
        rotated = EdgeHinge(ROTATION)
        for guard in (False, True):
            base = solve_curvature(self.fixture, guard_base=guard)
            turned = solve_curvature(rotated, guard_base=guard)
            for key in ("base_energy_change", "actual_energy_change", "peak_adjacent_growth", "peak_clean_strain"):
                self.assertAlmostEqual(base[key], turned[key], places=10)
            rejected = solve_curvature(self.fixture, guard_base=guard, force_reject=True)
            self.assertEqual(rejected["status"], "no_accepted_trial")
            np.testing.assert_array_equal(rejected["coefficients"], 0.)
            self.assertEqual(len(rejected["trials"]), 8)
            self.assertTrue(all(row["reason"] == "constraint" and row["forced_travel"] > 0.
                                for row in rejected["trials"]))


if __name__ == "__main__":
    unittest.main()
