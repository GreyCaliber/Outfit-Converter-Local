import sys
import unittest
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_feasibility as trial
import ws5_cached
import ws5_spike_bounds as bounds
import ws5_joint_spike as joint
from bench import Metrics


class GeometryTests(unittest.TestCase):
    def test_joint_target_requires_connected_triple_clear_in_every_pose(self):
        u, v = np.arange(4), np.arange(1, 5)
        mean, _ = trial.operators(5, np.array([[0, 1, 2]]), u, v)
        flags = np.zeros((2, 5), dtype=bool)
        flags[1, 2] = True
        self.assertFalse(joint.connected_clearance(mean, list(range(5)), flags))
        flags[1, 2] = False
        self.assertTrue(joint.connected_clearance(mean, list(range(5)), flags))

    def test_joint_fit_preserves_locks_x_and_sparse_support(self):
        u, v = np.arange(4), np.arange(1, 5)
        mean, _ = trial.operators(5, np.array([[0, 1, 2]]), u, v)
        fields = {"test": np.ones((5, 3))}
        fields["test"][3] = 0
        locked = np.array([True, False, False, False, False])
        freeze = np.array([False, True, False, False, False])
        poses = np.zeros((2, 5, 3))
        poses[:, 1] = 8.
        delta = joint.joint_fit(mean, [1, 2, 3], np.ones((2, 1)), fields, ["test"],
                                locked, freeze, [], poses, np.zeros((5, 3)), np.ones((2, 5), bool))
        np.testing.assert_array_equal(delta[0, [0, 3]], 0)
        self.assertEqual(delta[0, 1, 0], 0.)
        self.assertGreater(np.linalg.norm(delta), 0.)
        self.assertLessEqual(np.sqrt(np.mean(np.sum(delta[0] ** 2, axis=1))), trial.MAX_RMS + 1e-10)

    def test_corner_only_spike_with_one_movable_endpoint(self):
        edge = np.array([[[5., 0., 0.]]])
        dev = np.array([[-4.5, 0., 0.]])
        motion = bounds.required_motion(
            dev, edge, np.array([.5]), np.array([[-1., 1.]]), np.array([1., -1.]),
            np.array([[False, True]]), np.array([False, False]), Metrics)
        np.testing.assert_allclose(motion, [2.])

    def test_freeze_blocks_axial_travel_and_shared_group_cancels(self):
        for incidence, freeze in (([1., -1.], [True, True]), ([0., 0.], [False, False])):
            floor = bounds.travel_floor(np.array([[5., 0., 0.]]), 3., np.array(incidence),
                                        np.array([[True, True]]), np.array(freeze))
            self.assertTrue(np.isinf(floor[0]))

    def test_one_shared_slider_cannot_fit_opposite_offsets_at_identical_weights(self):
        shift = bounds.shared_trial(np.ones((2, 1)), np.array([[True]]), np.ones(1),
                                    np.array([[0., 4., 0.], [0., -4., 0.]]),
                                    np.array([False]), np.ones(1), 10)
        np.testing.assert_allclose(shift, 0., atol=1e-12)

    def test_smear_projection_reduces_anisotropy_without_moving_centroid(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        faces = np.array([[0, 1, 2]])
        posed = rest * [5., .3, 1.] + [2., 3., 4.]
        shift = trial.smear_correction(rest, posed, faces, Metrics)
        np.testing.assert_allclose(shift.sum(axis=0), 0., atol=1e-12)
        maximum, minimum = Metrics.deformation_scales(rest, posed + shift, faces)
        np.testing.assert_allclose(maximum / minimum, 1.)
        np.testing.assert_array_equal(trial.smear_correction(rest, rest, faces, Metrics), 0.)
    def test_overlapping_seams_and_tubes_share_translation_and_locks(self):
        source = SimpleNamespace(topo=dict(seam_flat_idx=np.array([0, 1, 3, 4]),
                                          seam_group_id=np.array([0, 0, 1, 1])),
                                 verts=None, normals=None, binding=None)
        engine = SimpleNamespace(_get_tube_couples=lambda *_: (np.array([1, 4]), np.array([2, 5])))
        hard_lock = np.array([False, False, True, False, False, False, False])
        eligible, blocked = trial.coupled_groups(source, engine, hard_lock)
        np.testing.assert_array_equal(eligible, [[3, 4, 5]])
        np.testing.assert_array_equal(blocked, [[0, 1, 2]])
        delta = np.arange(21, dtype=float).reshape(7, 3) / 10
        out = trial.constrain(delta, np.arange(7) < 3, np.isin(np.arange(7), eligible), eligible)
        np.testing.assert_array_equal(out[:3], 0.)
        np.testing.assert_allclose(out[3:6], np.tile([0., 1.3, 1.4], (3, 1)))
    def test_selection_changes_must_be_unrelated(self):
        tree = ET.ElementTree(ET.fromstring(
            '<Root><SliderSet name="A"><Slider name="hide" zap="true">'
            '<Data target="other"/></Slider></SliderSet></Root>'))
        probe = SimpleNamespace(Bench=SimpleNamespace(load_zap_choices=lambda _: {("A", "hide"): True}),
                                Converter=SimpleNamespace(parse_xml_safe=lambda _: tree))
        state = dict(info=dict(sliderset="A", active_zaps=[]), cloth=dict(target="cloth"),
                     parts=[dict(target="body")])
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "selection.xml"
            path.write_text("test")
            args = probe, dict(osp="test"), state, path, ws5_cached.cache.digest(path)
            self.assertEqual(ws5_cached.verify_zaps(*args)["unrelated_zaps"], ["hide"])
            for target in ("cloth", "body"):
                tree.find(".//Data").set("target", target)
                with self.assertRaisesRegex(ValueError, "affected zap"):
                    ws5_cached.verify_zaps(*args)
            path.write_text("changed")
            with self.assertRaisesRegex(ValueError, "during validation"):
                ws5_cached.verify_zaps(*args)

    def test_bounds_and_locks(self):
        locked = np.array([True, False, False])
        frozen = np.array([False, True, False])
        source = np.full((3, 3), 10.)
        result = trial.constrain(source, locked, frozen)
        self.assertTrue(np.all(source == 10.))
        np.testing.assert_array_equal(result[0], 0.)
        self.assertEqual(result[1, 0], 0.)
        np.testing.assert_allclose(np.linalg.norm(result[1:], axis=1), trial.MAX_MOVE)

    def test_contact_and_fit_are_independent(self):
        base = dict(pen_confirmed=1, pen_tris=2, body_poke=1, spike_verts=2, fold_tris=1)
        clean = dict.fromkeys(base, 0)
        self.assertFalse(trial.failures(clean, base, 0.))
        for key in base:
            self.assertEqual(trial.failures(dict(clean, **{key: 3}), base, 0.), [key])
        self.assertEqual(trial.failures(clean, base, .76), ["fit"])

    def test_flat_contact_projection(self):
        v = np.array([[0., 0., -.3], [1., 0., -.3], [0., 1., -.3]])
        mean, samples = trial.operators(3, np.array([[0, 1, 2]]),
                                        np.array([0, 0, 1]), np.array([1, 2, 2]))
        np.testing.assert_allclose((samples @ v)[-1], v.mean(axis=0))
        np.testing.assert_allclose(samples @ np.ones(3), 1.)
        class Plane:
            @staticmethod
            def query_signed_distance(x, surface):
                return dict(signed_dist=x[:, 2], nearest_tri=np.zeros(len(x), int))
        normal = np.array([[0., 0., 1.]])
        surface = SimpleNamespace(face_normals=normal)
        p = samples @ v
        planes = p, p[:, 2], np.repeat(normal, len(p), axis=0)
        frozen = np.zeros(3, bool)
        x = trial.solve(v, v, v, mean, samples, surface, Plane, frozen, frozen, planes)
        self.assertTrue((x[:, 2] >= 0.).all())
        np.testing.assert_allclose(v[:, 2], -.3)
