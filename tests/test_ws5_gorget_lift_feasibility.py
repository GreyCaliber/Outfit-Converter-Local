from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_lift_feasibility as lift


class LiftFeasibilityTests(unittest.TestCase):
    def test_compensating_y_enables_simultaneous_lift_under_float_and_energy_bounds(self):
        z = np.array([[0., 1.], [0., .9], [0., 1.1], [0., .2]])
        float_bound = np.array([1., 1.])  # Outward signed-distance increase.
        gradient = np.array([1., .5])
        rows = [(float_bound, 0., dict(kind="float")), (gradient, 0., dict(kind="base_energy"))]
        rows.extend((-row, 0., dict(kind="no_lowering")) for row in z)
        focus = [0, 1, 2]
        _, vertical = lift.optimize(z[:, 1:], focus, [(row[1:], cap, label) for row, cap, label in rows],
                                    gradient[1:], gradient[1:])
        self.assertEqual(vertical["status"], "no_positive_lift")
        step, combined = lift.optimize(z, focus, rows, gradient, gradient)
        np.testing.assert_allclose(step, [-.03, .03], atol=1e-12)
        self.assertAlmostEqual(combined["minimum_focus_lift"], .027)
        self.assertGreater(combined["min_panel_lift"], 0.)
        self.assertIn("float", {row["kind"] for row in combined["binding"]})
        self.assertLess(combined["base_directional_derivative"], 0.)

    def test_secondary_rejects_zero_gradient_and_maximizes_balanced_margin(self):
        posed = np.array([[0., 1.], [0., 2.]])
        base, combined = np.array([2., 1.]), np.array([3., 2.])
        rows = [(base, 0., dict(kind="base")), (combined, 0., dict(kind="combined"))]
        _, result = lift.optimize(posed, [0, 1], rows, base, combined, floor=.015)
        self.assertEqual(result["status"], "optimal")
        self.assertGreaterEqual(result["minimum_focus_lift"], .015 - 1e-12)
        self.assertLess(result["base_directional_derivative"], 0.)
        self.assertLess(result["combined_directional_derivative"], 0.)
        _, flat = lift.optimize(posed, [0, 1], [], np.zeros(2), combined, floor=.015)
        self.assertEqual(flat["status"], "no_strict_descent")
        self.assertEqual(flat["balanced_descent_margin"], 0.)

    def test_float_linearization_excludes_prior_float_and_ineligible_peer(self):
        class Metrics:
            DEFAULT_VISIBILITY_EPS = .05
            DEFAULT_CONTACT_R = 1.
            DEFAULT_FLOAT_MARGIN = .20

            @staticmethod
            def query_signed_distance(points, surface, eps):
                return dict(signed_dist=points[:, 1] + 2. * points[:, 2],
                            nearest_tri=np.zeros(len(points), dtype=int))

        group = np.array([532, 719, 1315])
        rest_ok = np.ones(1400, bool)
        rest_ok[719] = False
        scorer = SimpleNamespace(probe=SimpleNamespace(Metrics=Metrics), surfaces=[None], scoring={},
                                 oracle=dict(vert_ok=rest_ok, rest_dist=np.zeros(1400),
                                             rest_signed=np.zeros(1400)))
        starts = np.array([[[0., .1, 0.], [0., .15, 0.], [0., .3, 0.]]])
        group_basis = np.zeros((1, 3, 3, 2))
        group_basis[:, :, 1:, :] = np.eye(2)
        rows, details = lift.float_rows(scorer, starts, group_basis, group, ["pose"])
        self.assertEqual([row["vertex"] for row in details], [532, 1315])
        self.assertTrue(details[-1]["exempt_already_floating"])
        (gradient, cap, label), = rows
        np.testing.assert_allclose(gradient, [1., 2.], atol=1e-11)
        self.assertAlmostEqual(cap, .1)
        self.assertEqual(label["vertex"], 532)

    def test_column_identity_uses_existing_slider_rows_and_rejects_wrong_group(self):
        group = np.array([532, 719, 1315])
        starts = np.zeros((1, 1400, 3))
        dense = np.zeros((starts.size * 2, 2))
        dense[starts.size + group * 3 + 1, 0] = 1.
        dense[starts.size + group * 3 + 2, 1] = 1.
        columns = lift.restricted_columns(csr_matrix(dense), starts, ["edit"], group)
        self.assertEqual(columns, [dict(column=i, slider="edit", axis=i + 1, vertices=group.tolist())
                                   for i in range(2)])
        dense[starts.size + 7, 0] = 1.
        with self.assertRaisesRegex(ValueError, "intended group"):
            lift.restricted_columns(csr_matrix(dense), starts, ["edit"], group)

    def test_gradient_check_rejects_wrong_projected_derivative(self):
        gradient = np.array([-2., 3.])

        def objective(x):
            return float(10. + x @ gradient + x @ x), gradient + 2. * x

        check = lift.verify_gradient(objective, np.zeros(2), gradient)
        self.assertLess(check["max_absolute_error"], 1e-8)
        with self.assertRaisesRegex(ValueError, "failed finite differences"):
            lift.verify_gradient(objective, np.zeros(2), np.array([2., 3.]))


if __name__ == "__main__":
    unittest.main()
