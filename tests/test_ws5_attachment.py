import unittest

import numpy as np

from tools.ws5_attachment import anchors, contributions, mode, pierce, residual_floor


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.band = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0], [2, 2, 0]], float)
        self.faces = np.array([[0, 1, 2], [1, 3, 2]])
        self.fitting = np.array([[1, 0.8, -1], [1, 0.8, 1], [1, 2, -1]], float)
        self.tri = np.array([[0, 1, 2]])

    def test_shared_edge_once_and_material_coordinates(self):
        p, q = pierce(self.band, self.faces, self.fitting, self.tri)
        self.assertEqual(len(p), 1)
        np.testing.assert_allclose(p @ self.band, [[1, 1, 0]])
        np.testing.assert_allclose(p @ self.band, q @ self.fitting)
        np.testing.assert_allclose(p @ (self.band + 2), q @ (self.fitting + 2))
        np.testing.assert_allclose(p @ (self.band + 2) - q @ self.fitting, 2)

    def test_reverse_crossing_and_separation(self):
        p, q = anchors(self.fitting, self.tri, self.band, self.faces)
        self.assertGreater(len(p), 0)
        np.testing.assert_allclose(p @ self.fitting, q @ self.band)
        p, q = anchors(self.fitting + 5, self.tri, self.band, self.faces)
        self.assertEqual((p.shape, q.shape), ((0, 3), (0, 4)))

    def test_coplanar_faces_are_not_proper_crossings(self):
        x, _ = anchors(self.band, self.faces, self.band, self.faces)
        self.assertEqual(len(x), 0)

    def test_projection_keeps_held_signed_poses(self):
        weights = np.array([[2.0, -1.0], [1.0, 2.0], [-2.0, -4.0]])
        response = mode(weights, 0, [1, 2])
        np.testing.assert_allclose(weights @ response, [0.375, 0.0, 0.0], atol=1e-10)
        self.assertLessEqual(abs(response).max(), 0.15)

    def test_signed_projection_accounts_for_cancellation_and_missing_fields(self):
        x = np.eye(2)
        offset = np.array([[1, 0, 0], [0, 1, 0]])
        result = contributions(x, x, {"a": offset, "b": offset}, {"c": offset}, {"a": 4.0, "b": -1.0, "c": 2.0})
        self.assertEqual(result["rms"], 1.0)
        self.assertEqual(result["projected"], {"a": 4.0, "b": -1.0, "c": -2.0})

    def test_motion_floor_accounts_for_locked_fraction(self):
        x = np.array([[1.0, 0.0], [0.25, 0.75], [0.0, 1.0]])
        np.testing.assert_allclose(residual_floor(np.array([2.0, 2.0, 2.0]), x, [True, False]), [0.0, 1.25, 2.0])


if __name__ == "__main__":
    unittest.main()
