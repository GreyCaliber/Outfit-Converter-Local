from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from ws5_retarget_edge_energy_synthetic import EdgeHinge, ROTATION, run


class EdgeEnergyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = EdgeHinge()

    def test_penalty_and_full_projected_gradient_off_origin(self):
        fixture = self.fixture
        coefficients = np.linspace(-.004, .005, len(fixture.columns))
        axes = np.eye(len(coefficients))
        h = 1e-6
        for objective in (fixture.penalty, lambda c: fixture.objective(c, use_penalty=True)):
            numerical = [(objective(coefficients + h * direction)[0]
                          - objective(coefficients - h * direction)[0]) / (2. * h)
                         for direction in axes]
            np.testing.assert_allclose(objective(coefficients)[1], numerical, atol=1e-8, rtol=1e-7)

    def test_common_translation_preserves_penalty_and_relative_shortening_reduces_it(self):
        fixture = self.fixture
        self.assertEqual([row["edge"] for row in fixture.ranked], [[4, 5]])
        np.testing.assert_array_equal(fixture.adjacent, [6, 7])
        common = fixture.zero.copy()
        shortening = fixture.zero.copy()
        for index, (members, axis, slider) in enumerate(fixture.columns):
            if axis == 2 and slider == 0:
                common[index] = .01
                shortening[index] = .01 if 4 in members else -.01
        translated, _ = fixture.split_motion(common)
        self.assertTrue(np.any(translated[:, 4]))
        np.testing.assert_array_equal(translated[:, 4], translated[:, 5])
        initial, gradient = fixture.penalty(fixture.zero)
        self.assertEqual(initial, fixture.penalty(common)[0])
        self.assertAlmostEqual(float(gradient @ common), 0.)
        self.assertLess(float(gradient @ shortening), 0.)
        self.assertLess(fixture.penalty(shortening)[0], initial)

    def test_same_solver_distinguishes_shortening_and_reports_tradeoffs(self):
        fixture = self.fixture
        original = run(fixture)
        self.assertEqual(original, run(EdgeHinge()))
        control, treatment = original["base_only"], original["edge_penalty"]
        self.assertLess(control["base_energy_change"], 0.)
        self.assertGreater(treatment["base_energy_change"], 0.)
        self.assertLess(treatment["actual_energy_change"], 0.)
        self.assertGreater(treatment["peak_adjacent_growth"], control["peak_adjacent_growth"])
        self.assertGreater(treatment["peak_clean_strain"], control["peak_clean_strain"])
        for pose in ("winter", "plus"):
            self.assertGreater(control["poses"][pose]["ranked_edge_delta"][0], 0.)
            self.assertLess(treatment["poses"][pose]["ranked_edge_delta"][0], 0.)
        self.assertLess(treatment["poses"]["winter"]["ranked_edge_signed_projection"][0], 0.)
        for result in (control, treatment):
            self.assertEqual(result["status"], "accepted")
            self.assertLessEqual(result["max_abs_coefficient"], .03)
            self.assertLessEqual(result["max_exact_edge_residual"], 0.)
            self.assertGreater(result["trials"][-1]["actual_reduction"], 0.)
            self.assertEqual(result["protections"],
                             dict(issues=[], drift=dict(lock=0., frozen_x=0., group=0., outside_patch=0.),
                                  fixed_fields_exact=True))
            _, individual = fixture.split_motion(result["coefficients"])
            np.testing.assert_array_equal(individual[:, [0, 1, 6]], 0.)
            np.testing.assert_array_equal(individual[:, :, 0], 0.)
            np.testing.assert_array_equal(individual[:, 2], individual[:, 4])
            np.testing.assert_array_equal(individual[:, 3], individual[:, 5])
        value, gradient = fixture.penalty(treatment["coefficients"])
        self.assertEqual(value, 0.)
        np.testing.assert_array_equal(gradient, 0.)

    def test_rotation_preserves_energies_strain_and_relative_motion(self):
        control, rotated = run(self.fixture), run(EdgeHinge(ROTATION))
        for name in ("base_only", "edge_penalty"):
            initial, turned = control[name], rotated[name]
            self.assertEqual(initial["status"], turned["status"])
            for key in ("base_energy_change", "edge_penalty_change", "actual_energy_change", "peak_clean_strain",
                        "peak_posed_motion", "peak_adjacent_growth"):
                self.assertAlmostEqual(initial[key], turned[key], places=10)
            for pose in ("winter", "plus"):
                primary, secondary = initial["poses"][pose], turned["poses"][pose]
                for key in ("ranked_edge_common_motion", "ranked_edge_relative_motion"):
                    np.testing.assert_allclose(np.asarray(primary[key]) @ ROTATION, secondary[key], atol=1e-10)
                np.testing.assert_allclose(primary["ranked_edge_signed_projection"],
                                           secondary["ranked_edge_signed_projection"], atol=1e-10)

    def test_exact_veto_rejects_all_trials_in_both_arms(self):
        result = run(self.fixture, force_reject=True)
        for arm in ("base_only", "edge_penalty"):
            rejected = result[arm]
            self.assertEqual(rejected["status"], "no_accepted_trial")
            np.testing.assert_array_equal(rejected["coefficients"], 0.)
            self.assertEqual(rejected["actual_energy_change"], 0.)
            self.assertEqual(len(rejected["trials"]), 8)
            self.assertTrue(all(row["reason"] == "constraint" for row in rejected["trials"]))
            self.assertTrue(any(row["actual_reduction"] > 0. for row in rejected["trials"]))


if __name__ == "__main__":
    unittest.main()
