from pathlib import Path
import sys
import unittest

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_restoration as restoration
from ws5_gorget_area_guard import separated_oracle
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE
from ws5_retarget_area_guard import AreaGuard, box_prune
from ws5_retarget_nonlinear import frank_wolfe_step
from ws5_tip_protrusion_synthetic import ROTATION


class AreaGuardTests(unittest.TestCase):
    def setUp(self):
        self.rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., .2, 0.],
                              [3., 0., 0.], [3.2, 0., 0.], [3., .06, 0.]])
        self.tris = np.array([[0, 1, 2], [3, 4, 5]])
        self.starts = np.stack((self.rest, self.rest + [.5, .3, .2]))
        self.guard = AreaGuard(self.rest, self.starts, self.tris, np.ones(2, bool))
        self.motion = np.zeros_like(self.starts)
        self.motion[:, 2, 1] = [-4.14, 2.]
        self.motion[:, 5, 1] = [-2., 1.]
        self.basis = csr_matrix(self.motion.reshape(-1, 1))

    def test_separated_oracle_matches_full_problem_across_gradients(self):
        # Multiple poses of one face can bind at the same optimum.
        rows = [csr_matrix([[-1., 1.]])]
        limits = [np.array([.015])]
        cuts = csr_matrix([[20., 0.], [0., 15.], [-11., 0.], [0., -14.]])
        upper = np.full(4, .2)
        log = []
        oracle = separated_oracle(rows, limits, cuts, upper, np.array([7, 7, 8, 8]), log)
        for gradient in ([-1., -2.], [1., 1.], [2., -1.], [-1., -2.]):
            actual = oracle(np.array(gradient))
            expected = restoration.solve_step(gradient, [*rows, cuts], [*limits, upper])
            self.assertTrue(actual.success and expected.success)
            self.assertAlmostEqual(actual.fun, expected.fun, places=10)
            self.assertLessEqual(max(cuts @ actual.x - upper), LINEAR_TOLERANCE)
        self.assertGreaterEqual(log[0]["passes"], 3)

    def test_two_area_tiers_and_sparse_derivative(self):
        np.testing.assert_array_equal(self.guard.regular, [True, False])
        matrix, upper = self.guard.linear_rows(self.basis)
        np.testing.assert_allclose(upper, .2)
        h = 1e-7
        before = self.guard.base_double_area

        def normalized_area(poses):
            corners = poses[:, self.tris]
            return np.linalg.norm(np.cross(corners[:, :, 1] - corners[:, :, 0],
                                           corners[:, :, 2] - corners[:, :, 0]), axis=-1) / before

        numerical = (normalized_area(self.starts + h * self.motion)
                     - normalized_area(self.starts - h * self.motion)) / (2. * h)
        np.testing.assert_allclose(-matrix.toarray().ravel(), numerical.ravel(), atol=1e-8)
        rows, _, kept = box_prune(matrix, upper, BOUND)
        np.testing.assert_array_equal(kept, [0, 1, 2, 3])
        np.testing.assert_array_equal(rows.toarray(), matrix.toarray())
        dormant = csr_matrix([[0., 0.], [1., 2.], [7., 0.]])
        _, _, keep = box_prune(dormant, np.full(3, .2), BOUND)
        np.testing.assert_array_equal(keep, [2])

    def test_exact_check_passes_in_plane_rigid_motion_and_rejects_collapse_and_flip(self):
        in_plane = self.starts @ np.diag([-1., -1., 1.]) + [1., 2., 3.]
        self.assertEqual(self.guard.check(in_plane).violation, 0.)
        local = self.starts.copy()
        local[0, 2] = local[0, 0]
        local[1, 5, 1] = 2. * local[1, 3, 1] - local[1, 5, 1]
        check = self.guard.check(local)
        self.assertIn((0, 0), check.failed_rows)
        self.assertEqual(check.nonpositive_orientation_rows, ((0, 0), (1, 1)))
        transformed = AreaGuard(self.rest @ ROTATION, self.starts @ ROTATION, self.tris, np.ones(2, bool))
        rotated_check = transformed.check(local @ ROTATION)
        self.assertEqual(check.failed_rows, rotated_check.failed_rows)
        self.assertEqual(check.nonpositive_orientation_rows, rotated_check.nonpositive_orientation_rows)

    def test_collapsed_baseline_or_nonfinite_geometry_fails_closed(self):
        collapsed = self.starts.copy()
        collapsed[0, 5] = collapsed[0, 3]
        with self.assertRaisesRegex(ValueError, "pose 0, face 1"):
            AreaGuard(self.rest, collapsed, self.tris, np.ones(2, bool))
        excluded = AreaGuard(self.rest, collapsed, self.tris, np.array([True, False]))
        self.assertEqual(excluded.check(collapsed).violation, 0.)
        invalid = self.starts.copy()
        invalid[0, 2, 0] = np.nan
        self.assertEqual(self.guard.check(invalid).violation, np.inf)
        with self.assertRaisesRegex(ValueError, "Nonfinite"):
            AreaGuard(self.rest, invalid, self.tris, np.ones(2, bool))

    def test_same_multi_pose_solver_with_guard_preserves_both_faces(self):
        matrix, limits = self.guard.linear_rows(self.basis)
        zero_rows = csr_matrix((0, 1))
        for use_guard in (False, True):
            rows = matrix if use_guard else zero_rows
            upper = limits if use_guard else np.empty(0)

            def oracle(gradient):
                return restoration.solve_step(gradient, [rows], [upper],
                                              primal_feasibility_tolerance=LINEAR_TOLERANCE)

            def exact(coeff):
                return self.guard.check(self.starts + coeff[0] * self.motion).violation if use_guard else 0.

            result = frank_wolfe_step(lambda x: (-float(x[0]), np.array([-1.])), lambda x: x,
                                      rows, upper, BOUND, exact, oracle)
            self.assertEqual(result.status, "accepted")
            observed = self.guard.check(self.starts + result.coefficients[0] * self.motion)
            if use_guard:
                self.assertAlmostEqual(result.coefficients[0], .006)
                self.assertAlmostEqual(observed.min_retention, .8)
                self.assertEqual(observed.violation, 0.)
            else:
                self.assertAlmostEqual(result.coefficients[0], .03)
                self.assertEqual(observed.min_retention, 0.)
                self.assertEqual(observed.failed_rows, ((0, 0), (0, 1)))


if __name__ == "__main__":
    unittest.main()
