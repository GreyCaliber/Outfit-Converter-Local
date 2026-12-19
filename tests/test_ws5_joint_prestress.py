import sys
import unittest
from unittest.mock import patch
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_joint_prestress as trial
from bench import Metrics


class JointPrestressTests(unittest.TestCase):
    def test_supported_fit_stays_off_empty_rows_and_holds_pinned_pose(self):
        names = ["a", "b", "empty"]
        fields = {"a": np.array([[1., 0., 0.]]), "b": np.array([[2., 0., 0.]]),
                  "empty": np.zeros((1, 3))}
        state = dict(cloth=dict(fields=fields), completed_pre=fields,
                     capture=dict(fields=fields, trace=dict(sliders={
                         name: dict(path="authored_upgrade") for name in names})))
        guards = [dict(weights=dict(a=1., b=-1., empty=0.)), dict(weights=dict(a=1., b=1., empty=10.))]
        with patch.object(trial, "eligible_fields", return_value=names):
            fitted, weights, changes, details = trial.redistribute_supported(
                state, guards, np.array([0]), np.array([[1., .5, 0.]]), 1, [0])
        self.assertEqual(fitted, names)
        np.testing.assert_array_equal(changes[2], 0.)
        np.testing.assert_allclose((weights @ changes.reshape(3, -1))[0], 0., atol=1e-12)
        self.assertAlmostEqual(details[0]["maximum_field_fraction"], .25)

    def test_competing_plane_tracks_distance_gap_with_signed_weights(self):
        lower = np.array([[0., 0., 0.], [5., 0., 0.], [0., 5., 0.]])
        surface = Metrics.prepare_body_surface(np.vstack((lower, lower + [0., 0., 4.])),
                                               np.array([[0, 1, 2], [3, 4, 5]]))
        posed = np.array([[1., 1., 1.99]])
        witnesses = [dict(cloth_vertices=[0, 0, 0], barycentric=[1., 0., 0.], triangles=[0, 1])]
        rows, gap = trial.competing_witness_planes(
            Metrics, surface, posed, witnesses, np.array([0]), np.array([1., -2.]), np.array([False]))
        np.testing.assert_allclose(gap, [.02])
        np.testing.assert_allclose(rows, [[0., 0., -2., 0., 0., 4.]])
        np.testing.assert_allclose(gap + rows @ [0., 0., .01, 0., 0., 0.], [0.], atol=1e-12)

    def test_witness_audit_separates_sign_switch_from_unsigned_distance(self):
        metrics = Metrics
        lower = np.array([[0., 0., 0.], [5., 0., 0.], [0., 5., 0.]])
        surface = metrics.prepare_body_surface(np.vstack((lower, lower + [0., 0., 4.])),
                                               np.array([[0, 1, 2], [3, 4, 5]]))
        start, end = np.array([[1., 1., 1.99]]), np.array([[1., 1., 2.01]])
        report = trial.clearance_witnesses(metrics, surface, start, end, np.array([[0, 1, 2]]),
                                            np.array([[1., 0., 0.]]), .003, np.array([True]))
        self.assertEqual(report["switched_sign_flips"], 1)
        self.assertAlmostEqual(report["max_unsigned_delta"], 0.)
        witness = report["worst"][0]
        self.assertEqual(witness["triangles"], [0, 1])
        self.assertGreater(witness["old_triangle_signed_at_end"], 0.)
        self.assertLess(witness["new_triangle_signed_at_start"], 0.)

    def test_projection_caps_each_vertex_of_multi_vertex_patch(self):
        weights = np.array([[1., -2.], [-2., 1.]])
        desired = np.array([[[0., 3., 0.], [0., .01, 0.]],
                            [[0., -4., 0.], [0., .02, 0.]]])
        out = trial.project(desired, np.zeros((1, desired.size)), np.zeros(1), weights)
        moves = (weights @ out.reshape(2, -1)).reshape(2, 2, 3)
        self.assertEqual(out.shape, desired.shape)
        self.assertAlmostEqual(np.linalg.norm(moves, axis=2).max(), trial.CAP)
        self.assertGreater(np.linalg.norm(moves[:, 1]), 0.)

    def test_projection_preserves_signed_weight_clearance_and_limits_motion(self):
        weights = np.array([[1., -2.], [-2., 1.]])
        normals = np.zeros((2, 2, 3))
        normals[:, :, 0] = weights
        delta = trial.project(np.array([[.5, 3., 0.], [.7, -4., 0.]]),
                              normals.reshape(2, 6), np.zeros(2), weights)
        moves = weights @ delta
        self.assertGreaterEqual(moves[:, 0].min(), -1e-5)
        self.assertLessEqual(np.linalg.norm(moves, axis=1).max(), trial.CAP + 1e-12)
        np.testing.assert_array_equal(delta[:, 2], 0.)
