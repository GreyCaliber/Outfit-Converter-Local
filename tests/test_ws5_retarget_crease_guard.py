from pathlib import Path
import sys
import unittest

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
from ws5_retarget_crease_guard import CreaseGuard


class CreaseGuardTests(unittest.TestCase):
    def test_shared_small_regular_hinge_derivative_and_new_crease(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., .2, 0.], [0., -.02, 0.]])
        triangles = np.array([[0, 1, 2], [1, 0, 3]])
        np.testing.assert_allclose(Metrics.tri_areas(rest, triangles), [.1, .01])
        # Turn the smaller triangle by 75 degrees, then apply 105 degrees in the trial.
        def at_angle(angle):
            vertices = rest.copy()
            vertices[3, 1:] = -.02 * np.array([np.cos(angle), np.sin(angle)])
            return vertices

        start = at_angle(np.deg2rad(75))
        sharp = at_angle(np.deg2rad(105))
        guard = CreaseGuard(Metrics, rest, np.stack([start, sharp]), triangles, [True, False])
        movement = np.arange(24, dtype=float).reshape(2, 4, 3) * .001
        matrix, _, hinge = guard.linear_rows(csr_matrix(movement.reshape(-1, 1)))
        eps = 1e-6
        derivative = (guard.cosines(start + eps * movement[0])
                      - guard.cosines(start - eps * movement[0])) / (2 * eps)
        np.testing.assert_array_equal(hinge, [0])
        np.testing.assert_allclose(matrix.toarray().ravel(), -derivative, atol=1e-9)
        self.assertEqual(guard.check([start, sharp], ["start", "inherited"])["violations"], [])
        rows = guard.check([sharp, sharp], ["start", "inherited"])["violations"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["pose"], "start")
        self.assertAlmostEqual(rows[0]["angle"], 105.)
        self.assertEqual(guard.check([np.zeros_like(start), sharp], ["start", "inherited"])["invalid_pose"], "start")
