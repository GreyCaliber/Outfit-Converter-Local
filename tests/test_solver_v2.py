import unittest

import numpy as np

from SolverV2 import clearance_targets, solve_linearized_clearance


def solve(weights, distances, targets, *, vertices=None, bary=None, normals=None,
          poses=None, editable=None, limits=None, **kwargs):
    weights = np.asarray(weights, dtype=float)
    m = len(distances)
    vertices = np.zeros((m, 3), dtype=int) if vertices is None else np.asarray(vertices, dtype=int)
    bary = np.tile([1., 0., 0.], (m, 1)) if bary is None else np.asarray(bary, dtype=float)
    normals = np.tile([0., 0., 1.], (m, 1)) if normals is None else np.asarray(normals, dtype=float)
    poses = np.arange(m, dtype=int) if poses is None else np.asarray(poses, dtype=int)
    shape = (weights.shape[1], int(vertices.max(initial=0)) + 1)
    editable = np.ones(shape, dtype=bool) if editable is None else np.asarray(editable, dtype=bool)
    limits = np.full(shape, 2.) if limits is None else np.asarray(limits, dtype=float)
    return solve_linearized_clearance(weights, poses, vertices, bary, normals,
                                      distances, targets, editable, limits, **kwargs)


class TestSolverV2(unittest.TestCase):
    def test_tucked_target_boundary(self):
        np.testing.assert_allclose(clearance_targets([-0.051, -0.05, 0.5], [0.46]*3),
                                   [-0.051, 0.46, 0.46])

    def test_signed_weights_and_joint_poses(self):
        weights = [[2., 1.], [-1., 2.]]
        result = solve(weights, [0., 0.], [1., 1.])
        self.assertIsNotNone(result.corrections)
        self.assertTrue(np.all(np.array(weights) @ result.corrections[:, 0, 2] >= 1 - 1e-5))

    def test_face_sample_shares_correction_and_can_lock_vertex(self):
        result = solve([[1.]], [0.], [0.6], vertices=[[0, 1, 2]],
                       bary=[[1/3]*3], editable=[[False, True, True]])
        self.assertIsNotNone(result.corrections)
        self.assertTrue(np.all(result.corrections[:, 0] == 0))
        self.assertAlmostEqual(result.corrections[0, :, 2].mean(), 0.6, places=5)

    def test_vector_not_scalar_across_vertices(self):
        result = solve([[1.]], [0., 0.], [1., 0.5], poses=[0, 0],
                       vertices=[[0, 0, 0], [1, 1, 1]], normals=[[1,0,0], [0,0,1]])
        np.testing.assert_allclose(result.corrections, [[[1,0,0], [0,0,0.5]]])

    def test_already_satisfied_pose_must_remain_feasible(self):
        result = solve([[1.], [-1.]], [0., 0.2], [1., 0.])
        self.assertIsNone(result.corrections)
        self.assertEqual(result.reason, "projection_budget_exhausted")

    def test_cap_is_vector_norm_and_rejects_unreachable(self):
        result = solve([[1.]], [0.], [2.1])
        self.assertIsNone(result.corrections)
        self.assertEqual(result.reason, "row_exceeds_delta_bounds")
        result = solve([[1.]], [0., 0.], [1.6, 1.6], poses=[0,0],
                       normals=[[1,0,0],[0,0,1]])
        self.assertIsNone(result.corrections)

    def test_protected_sample_returns_no_candidate(self):
        self.assertIsNone(solve([[1.]], [0.], [0.5], editable=[[False]]).corrections)

    def test_deterministic_and_noop(self):
        args = ([[1., -2.], [2., 1.]], [0., 0.], [0.5, 0.2])
        a = solve(*args)
        b = solve(*args)
        self.assertIsNotNone(a.corrections)
        np.testing.assert_array_equal(a.corrections, b.corrections)
        noop = solve([[1.]], [1.], [0.5])
        np.testing.assert_array_equal(noop.corrections, np.zeros((1, 1, 3)))

    def test_joint_sweep_uses_full_signed_weights(self):
        # Two synthetic bases, 11 weight steps each. The same two slider
        # corrections must satisfy every pose, including negative and >1 weights.
        weights = np.array([(1 + 2*t, -0.5*t) for t in np.linspace(0, 1, 11)]
                           + [(-0.5*t, 1 + 2*t) for t in np.linspace(0, 1, 11)])
        result = solve(weights, np.zeros(22), np.full(22, 0.5))
        self.assertIsNotNone(result.corrections)
        self.assertTrue(np.all(weights @ result.corrections[:, 0, 2] >= 0.5 - 1e-5))

    def test_saturated_slider_shares_remaining_correction(self):
        result = solve([[1., 1.]], [0.], [1.], limits=[[0.2], [1.0]])
        self.assertIsNotNone(result.corrections)
        self.assertLessEqual(np.linalg.norm(result.corrections[0, 0]), 0.2 + 1e-8)
        self.assertGreaterEqual(result.corrections[:, 0, 2].sum(), 1.0 - 1e-5)

    def test_rejects_invalid_cap_and_sample(self):
        with self.assertRaises(ValueError):
            solve([[1.]], [0.], [1.], limits=[[2.1]])
        with self.assertRaises(ValueError):
            solve([[1.]], [0.], [1.], bary=[[0.5, 0.5, 0.]])
        with self.assertRaises(ValueError):
            solve([[1.]], [0.], [1.], max_sweeps=True)
        with self.assertRaises(ValueError):
            solve([[1.]], [0.], [1.], max_sweeps=False)
