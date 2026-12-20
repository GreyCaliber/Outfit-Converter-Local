import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix, eye

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
from ws5_retarget_audit import audit
from ws5_retarget_clearance_start import expand_local_step, stretch_limited_step
from ws5_retarget_geometry_repair import geometry_rows, normals


class RetargetAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probe = ws5_cached.load_probe()

    def test_small_seed_step_can_break_disk_travel_and_slider_stretch(self):
        verts = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        sg = SimpleNamespace(verts=verts, tris=np.array([[0, 1, 2]]))
        panel = [dict(weights={"test": 1.}, pose_key="guard")]
        disk = {"test": np.zeros_like(verts), "fixed": np.zeros_like(verts)}
        state = dict(cloth=dict(fields=disk), capture=dict(guards=panel))
        seed = {k: v.copy() for k, v in disk.items()}
        seed["test"][1, 0] = 2.9
        candidate = {k: v.copy() for k, v in seed.items()}
        candidate["test"][1, 0] = 3.2
        candidate["fixed"][0, 1] = .01
        with patch("ws5_retarget_audit.fit.eligible_fields", return_value=["test"]):
            result = audit(self.probe, state, sg, panel, ["test"], seed, candidate)
        self.assertFalse(result["fixed_fields_exact"])
        self.assertFalse(result["h9b_travel_pass"])
        self.assertAlmostEqual(result["p18j_travel"]["peak"], .3, places=5)
        self.assertEqual(result["h9b_travel"]["failed_poses"], ["guard"])
        self.assertTrue(result["h9b_geometry"]["slider_regressions"]["test"]["stretch_regression"])

    def test_contact_step_respects_existing_and_new_stretch_limits(self):
        contact = csr_matrix([[0., 0., 0., -1., 0., 0.]])
        for length in (3.98, 4.2):
            with self.subTest(length=length):
                pose = np.array([[[0., 0., 0.], [length, 0., 0.]]])
                step, info = stretch_limited_step(
                    eye(6, format="csr"), pose, np.array([0]), np.array([1]),
                    np.array([4.]), contact, np.array([1.]), .6)
                self.assertIsNotNone(step, info)
                trial = pose + step.reshape(pose.shape)
                self.assertLessEqual(np.linalg.norm(trial[:, 1] - trial[:, 0]), max(4., length) + 2e-6)

    def test_local_step_extends_free_coupled_group_past_blocked_edge(self):
        pose = np.array([[[0., 0., 0.], [4., 0., 0.], [0., 2., 0.], [1., 2., 0.]]])
        displacement = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 0., 1.], [0., 0., 1.]]])
        roots = np.array([0, 1, 2, 2])
        scale = expand_local_step(
            pose, displacement, np.array([0, 2]), np.array([1, 3]), np.array([[4., 4.]]),
            roots, np.array([1, 2]), np.ones(2), -np.ones(2), 0., .6)
        self.assertLessEqual(scale[0], 2e-6)
        self.assertAlmostEqual(scale[1], .6)

    def test_fold_next_to_posed_sliver_has_no_dihedral_row(self):
        m = self.probe.Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., -1., 0.]])
        tris = np.array([[0, 1, 2], [1, 0, 3]])
        pose = rest.copy()
        pose[3, 1] = 1e-5
        new = dict(fold=np.array([True, False]), smear=np.zeros(2, bool),
                   crush=np.zeros(2, bool), spike=np.zeros(4, bool))
        rows, _ = geometry_rows(m, rest, pose, rest, tris, np.arange(12).reshape(4, 3),
                                new, np.array([0]), np.array([1]), normals(rest[tris]), None)
        self.assertEqual(rows.shape[0], 0)
