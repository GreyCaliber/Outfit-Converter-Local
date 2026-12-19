import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
import ws5_slider_fit as trial


class SliderFitTests(unittest.TestCase):
    def test_crush_fit_restores_minimum_stretch_with_pinned_pose(self):
        metrics = ws5_cached.load_probe().Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        faces = np.array([[0, 1, 2]])
        baseline = np.stack([rest, rest])
        posed = baseline.copy()
        posed[1, 2, 1] = .19
        weights = np.array([[0.], [1.]])
        mask = np.zeros(len(rest), dtype=bool)
        found, candidates = trial.crush_candidates(
            weights, posed, baseline, rest, faces, metrics, np.zeros((1, 3, 3)), mask, mask, [], [0], [1])
        np.testing.assert_array_equal(found[1], [0])
        self.assertEqual(len(candidates), 2)
        for margin, correction, result in candidates:
            self.assertTrue(result["success"])
            delta = (weights @ correction.reshape(1, -1)).reshape(posed.shape)
            np.testing.assert_array_equal(delta[0], 0.)
            minimum = metrics.deformation_scales(rest, posed[1] + delta[1], faces)[1][0]
            self.assertGreaterEqual(minimum, metrics.CRUSH_MIN_SCALE + margin - 1e-8)

    def test_edge_shift_shrinks_only_new_or_worsened_edges(self):
        metrics = ws5_cached.load_probe().Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.],
                         [0., 2., 0.], [1., 2., 0.]])
        control = rest.copy()
        control[3, 0] = 6.
        control[5, 0] = 5.
        posed = control.copy()
        posed[[1, 3], 0] = [4.05, 6.1]
        edges = np.array([0, 2, 4]), np.array([1, 3, 5])
        shift, repaired = trial.edge_shift(rest, control, posed, edges, metrics, .01)
        self.assertEqual(repaired, [[0, 1], [2, 3]])
        np.testing.assert_allclose((posed + shift)[[1, 3], 0] - (posed + shift)[[0, 2], 0], [3.99, 5.99])
        np.testing.assert_array_equal(shift[4:], 0.)

    def test_interior_grid_excludes_ineligible_faces(self):
        rest = np.array([[0., 0., 0.], [4., 0., 0.], [0., 4., 0.], [4., 4., 0.]])
        faces = np.array([[0, 1, 2], [1, 3, 2]])
        u = np.array([0, 0, 1, 1, 2])
        v = np.array([1, 2, 2, 3, 3])
        _, samples = trial.feasibility.operators(len(rest), faces, u, v)
        oracle = dict(vert_ok=np.array([True, True, True, False]),
                      edge_ok=np.array([True, True, True, False, False]), tri_ok=np.array([True, False]))
        result = trial.interior_samples(rest, rest, faces, oracle, samples)
        self.assertGreater(result.shape[0], 7)
        self.assertFalse(result[:, 3].toarray().any())
        np.testing.assert_allclose(result @ np.ones(4), 1.)

    def test_strain_shift_restores_newly_crushed_face_without_translating_it(self):
        metrics = ws5_cached.load_probe().Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        posed = rest * [1., .1, 1.] + [2., 3., 4.]
        tris = np.array([[0, 1, 2]])
        shift, affected = trial.strain_shift(rest, rest, posed, tris, metrics.unique_edges(tris), metrics)
        self.assertEqual(affected, [1, 1, 0])
        np.testing.assert_allclose((posed + shift).mean(axis=0), posed.mean(axis=0))
        np.testing.assert_allclose(metrics.deformation_scales(rest, posed + shift, tris)[1], [1.])

    def test_witness_direction_leaves_affine_sweep_unchanged(self):
        weights = np.array([[1., 0., 0.], [1., .1, 0.], [1., 1., 0.], [3., -2., .5]])
        direction = trial.witness_direction(weights, [0, 1], 3)
        np.testing.assert_allclose(weights @ direction, [0., 0., 0., 1.], atol=1e-12)
        with self.assertRaisesRegex(ValueError, "no slider direction"):
            trial.witness_direction(weights, [0, 1], 2)

    def test_incremental_peak_cap_is_shared_by_group(self):
        current = np.array([[[2., 0., 0.], [1., 0., 0.], [0., 0., 0.]],
                            [[0., 0., 0.], [0., 0., 0.], [0., 0., 0.]]])
        proposed = np.array([[[2., 0., 0.], [2., 0., 0.], [0., 0., 0.]],
                             [[1., 0., 0.], [1., 0., 0.], [0., 0., 0.]]])
        scale = trial.local_peak_scale(current, proposed, [np.array([0, 1])], limit=3.)
        np.testing.assert_allclose(scale, [.5, .5, 1.])
        self.assertLessEqual(np.linalg.norm(current + proposed * scale[None, :, None], axis=2).max(), 3.)

    def test_coefficients_respect_peak_locks_and_coupling(self):
        modes = np.array([[[1., 1., 1.], [6., 8., 0.], [0., 0., 2.], [8., 2., 6.]]])
        basis = np.array([[0.], [1.], [-2.]])
        group = np.array([1, 3])
        trial.bound_modes(modes, basis, np.array([True, False, False, False]),
                          np.array([False, True, False, True]), [group])
        np.testing.assert_array_equal(modes[:, 0], 0.)
        np.testing.assert_array_equal(modes[:, group, 0], 0.)
        np.testing.assert_array_equal(modes[:, 1], modes[:, 3])
        posed = (basis @ modes.reshape(1, -1)).reshape(3, 4, 3)
        np.testing.assert_array_equal(posed[0], 0.)
        self.assertLessEqual(np.linalg.norm(posed, axis=2).max(), trial.feasibility.MAX_MOVE)

    def test_signed_fit_preserves_pinned_combination(self):
        weights = np.array([[1., 1.], [2., -2.], [-3., 3.]])
        positions = np.array([0., 4., -6.]).reshape(3, 1, 1)
        corrections, rank = trial.fit(weights, positions, [0])
        self.assertEqual(rank, 1)
        np.testing.assert_allclose(corrections.ravel(), [1., -1.])
        np.testing.assert_allclose(weights @ corrections.reshape(2, 1), positions.reshape(3, 1), atol=1e-12)

    def test_osd_roundtrip_respects_invert_and_leaves_fixed_field(self):
        morph = ws5_cached.load_probe().MorphEngine
        disk = np.array([[1., 2., 3.], [4., 5., 6.]], np.float32)
        update = np.array([[0., 0., 0.], [.5, 0., 0.]])
        fields = dict(edit=disk, fixed=disk.copy())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.osd"
            out = trial.serialize(fields, [update], ["edit"], {"edit": {"invert": True}}, None, morph, path)
            _, encoded = morph.read_osd(str(path))
            self.assertTrue(np.all(encoded["edit"][1] < 0))
            np.testing.assert_array_equal(out["edit"], disk + update)
            self.assertIs(out["fixed"], fields["fixed"])
