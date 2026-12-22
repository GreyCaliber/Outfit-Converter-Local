import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix, eye

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
from ws5_retarget_audit import audit, supported_pre_stress, travel_policy
from ws5_retarget_clearance_start import (
    clearance_planes, recovery_shape_gradient, expand_local_step, face_preservation_rows, judge_edge_cap,
    recovery_contact_ok, stretch_envelope, stretch_limited_step,
)
from ws5_retarget_geometry_repair import geometry_rows, normals
from ws5_retarget_trace import compare


class RetargetTraceTests(unittest.TestCase):
    def test_extra_recovery_does_not_become_contact_repair_parent(self):
        metrics = SimpleNamespace(SMEAR_ANISO=3., CRUSH_MIN_SCALE=.25,
                                  deformation_scales=lambda *_: (np.ones(2), np.ones(2)))
        labels = ["h9b", "update_00", "update_08", "shape_09", "extra_recovery", "contact_repair"]
        frames = [[0, 0], [1, 0], [0, 0], [1, 0], [0, 1], [1, 0]]
        with patch("ws5_retarget_trace.geometry",
                   side_effect=lambda _, __, verts, *args: {"smear": np.array(verts, dtype=bool)}):
            report = compare(labels, [("pose", frames)], metrics, None, None, (), None)
        rows = report["transitions"]
        self.assertEqual(rows["extra_recovery"]["pose"]["smear"]["introduced"], [1])
        self.assertEqual(rows["extra_recovery"]["pose"]["smear"]["cleared"], [])
        self.assertEqual(rows["contact_repair"]["pose"]["smear"]["retained"], [0])
        self.assertEqual(report["final_histories"]["pose"]["smear"][0],
                         ["update_00", "shape_09", "contact_repair"])

    def test_trace_without_contact_repair_uses_main_path_final(self):
        metrics = SimpleNamespace(SMEAR_ANISO=3., CRUSH_MIN_SCALE=.25,
                                  deformation_scales=lambda *_: (np.ones(2), np.ones(2)))
        labels = ["h9b", "update_00", "shape_01", "extra_recovery"]
        frames = [[0, 0], [0, 0], [1, 0], [0, 1]]
        with patch("ws5_retarget_trace.geometry",
                   side_effect=lambda _, __, verts, *args: {"smear": np.array(verts, dtype=bool)}):
            report = compare(labels, [("pose", frames)], metrics, None, None, (), None)
        self.assertEqual(report["final_histories"]["pose"]["smear"], {0: ["shape_01"]})


class RetargetAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probe = ws5_cached.load_probe()

    def test_travel_reference_is_explicit_and_uncalibrated_fails_closed(self):
        for passed in (True, False):
            report = dict(h9b_travel_pass=passed)
            self.assertEqual(travel_policy(report, False)["passed"], passed)
            policy = travel_policy(report, True)
            self.assertEqual(policy["reference"], "supported_pre_stress")
            self.assertIsNone(policy["passed"])
            self.assertIsNone(policy["limits"])

    def test_clearance_planes_rebase_and_ignore_dirty_poses(self):
        clean = dict(pen_confirmed=0, pen_tris=0, body_poke=0)
        block = csr_matrix([[1., 0., 0.]])
        ctx = SimpleNamespace(build=lambda *a, **kw: (
            (block, -block), (np.array([.01]), np.array([-.04])), None, None))
        rows, rhs = clearance_planes([ctx, ctx], np.zeros((2, 1, 3)), eye(6, format="csr"),
                                     [dict(clean, body_poke=1), clean], None,
                                     offset=np.array([0., 0., 0., .03, 0., 0.]))
        np.testing.assert_allclose(rhs, [.0199, .0099])
        np.testing.assert_array_equal(rows.toarray()[:, 3], [1., -1.])

    def test_local_expansion_respects_shared_contact_plane(self):
        posed = np.zeros((1, 2, 3))
        step = np.zeros_like(posed)
        step[:, :, 0] = 1.
        scales = expand_local_step(posed, step, np.array([0]), np.array([1]),
                                   np.array([[4.]]), np.arange(2), np.arange(2),
                                   np.ones(2), -np.ones(2), .1, .6,
                                   (csr_matrix([[1., 1.]]), np.array([.55])))
        np.testing.assert_allclose(scales, [.45, .1])

    def test_recovery_energy_excludes_collapsed_posed_face(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.]])
        posed = rest.copy()
        posed[3] = posed[0]
        faces = np.array([[0, 1, 2], [0, 1, 3]])
        gradient = recovery_shape_gradient(self.probe.Metrics, rest, faces,
                                           posed[None], eye(12, format="csr"))
        np.testing.assert_allclose(gradient, 0., atol=1e-10)

    def test_recovery_contact_acceptance_preserves_clean_poses_and_checks_each_measure(self):
        clean = dict(pen_confirmed=0, pen_tris=0, body_poke=0, pen_max=0.)
        before = [dict(pen_confirmed=3, pen_tris=8, body_poke=2, pen_max=.03), clean]
        better = dict(pen_confirmed=1, pen_tris=3, body_poke=1, pen_max=.02)
        self.assertTrue(recovery_contact_ok(before, [better, clean]))
        self.assertFalse(recovery_contact_ok(before, [clean, better]))
        self.assertFalse(recovery_contact_ok(before, [{**better, "body_poke": 3}, clean]))
        self.assertFalse(recovery_contact_ok(before, [{**better, "pen_max": .04}, clean]))

    def test_source_start_uses_refitted_anchors_and_original_sparse_support(self):
        disk = np.array([[1., 1., 1.], [2., 2., 2.], [0., 0., 0.]])
        pre = np.full_like(disk, 3.)
        anchors = np.array([[4., 4., 4.], [5., 5., 5.], [0., 0., 0.]])
        state = dict(cloth=dict(fields={"test": disk}, xf=None), completed_pre={"test": disk})
        context = [None] * 8 + [np.array([True, False, False]), np.array([False, True, False]), []]
        morph = SimpleNamespace(apply_xf_deltas=lambda field, *_args, **_kwargs: field,
                                sparse_osd_from_dense=lambda field: (np.flatnonzero(field.any(axis=1)),))
        fields, names = supported_pre_stress(state, morph, context, ["test"],
                                             pre_fields={"test": pre}, anchors={"test": anchors})
        self.assertEqual(names, ["test"])
        np.testing.assert_array_equal(fields["test"], [[4., 4., 4.], [5., 3., 3.], [0., 0., 0.]])

    def test_supported_pre_stress_preserves_group_offsets_and_support(self):
        disk = np.array([[1., 0., 0.], [2., 0., 0.], [3., 0., 0.], [0., 0., 0.]])
        pre = disk + [[2., 2., 0.], [4., 4., 0.], [1., 1., 0.], [1., 1., 0.]]
        state = dict(cloth=dict(fields={"test": disk}, xf=None), completed_pre={"test": pre})
        context = [None] * 8 + [np.zeros(4, bool), np.array([True, False, False, False]),
                                [np.array([0, 1]), np.array([2, 3])]]
        morph = SimpleNamespace(apply_xf_deltas=lambda field, *_args, **_kwargs: field,
                                sparse_osd_from_dense=lambda field: (np.flatnonzero(field.any(axis=1)),))
        fields, _ = supported_pre_stress(state, morph, context, ["test"])
        np.testing.assert_array_equal(fields["test"] - disk, [[0., 3., 0.], [0., 3., 0.],
                                                             [0., 0., 0.], [0., 0., 0.]])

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

    def test_replacement_audit_fails_closed_with_legacy_exceedances(self):
        verts = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        sg = SimpleNamespace(verts=verts, tris=np.array([[0, 1, 2]]))
        panel = [dict(weights={"test": 1.}, pose_key="guard")]
        disk = {"test": np.zeros_like(verts)}
        state = dict(cloth=dict(fields=disk), capture=dict(guards=panel))
        seed = {"test": np.zeros_like(verts)}
        candidate = {"test": np.zeros_like(verts)}
        candidate["test"][1, 0] = 3.2
        with patch("ws5_retarget_audit.fit.eligible_fields", return_value=["test"]):
            result = audit(self.probe, state, sg, panel, ["test"], seed, candidate,
                           seed_label="pre_stress", replacement_start=seed)
        self.assertEqual(result["travel_policy"]["reference"], "supported_pre_stress")
        self.assertEqual(result["travel_policy"]["status"], "pending_canary_calibration")
        self.assertIsNone(result["travel_policy"]["passed"])
        self.assertFalse(result["reference_checks_pass"])
        self.assertNotIn("failed_poses", result["pre_stress_travel"])
        self.assertEqual(result["pre_stress_travel"]["legacy_limit_exceedances"], ["guard"])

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
                self.assertLessEqual(np.linalg.norm(trial[:, 1] - trial[:, 0]), max(4., length))

    def test_fixed_envelope_rejects_sub_tolerance_growth_and_keeps_ratio_exemption(self):
        metrics = self.probe.Metrics
        rest = np.array([.2, 3.])
        cap = judge_edge_cap(metrics, rest)
        np.testing.assert_allclose(cap, [4.2, 9.])
        initial = stretch_envelope(np.array([[4.2, 9.2]]), cap)
        np.testing.assert_allclose(stretch_envelope(np.array([[4.200001, 9.1]]), cap, initial), [[4.2, 9.1]])
        u, v = np.array([0]), np.array([1])
        pose = np.array([[[0., 0., 0.], [4.2, 0., 0.]]])
        basis = csr_matrix([[0.], [0.], [0.], [1.], [0.], [0.]])
        contact = csr_matrix([[0., 0., 0., -1., 0., 0.]])
        # HiGHS may accept a small positive residual. Exact acceptance must veto it.
        trial = SimpleNamespace(success=True, x=np.array([1e-6]))
        with patch("ws5_retarget_clearance_start.linprog", return_value=trial):
            step, info = stretch_limited_step(
                basis, pose, u, v, cap[:1], contact, np.array([1.]), .6, initial_envelope=initial[:, :1])
        self.assertIsNone(step)
        self.assertTrue(info["exact_envelope_rejected"])

    def test_local_step_extends_free_coupled_group_past_blocked_edge(self):
        pose = np.array([[[0., 0., 0.], [4., 0., 0.], [0., 2., 0.], [1., 2., 0.]]])
        displacement = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 0., 1.], [0., 0., 1.]]])
        roots = np.array([0, 1, 2, 2])
        scale = expand_local_step(
            pose, displacement, np.array([0, 2]), np.array([1, 3]), np.array([[4., 4.]]),
            roots, np.array([1, 2]), np.ones(2), -np.ones(2), 0., .6)
        self.assertLessEqual(scale[0], 2e-6)
        self.assertAlmostEqual(scale[1], .6)

    def test_face_preservation_allows_translation_and_bounds_differential_motion(self):
        metrics = self.probe.Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        tris = np.array([[0, 1, 2]])
        u, v = metrics.unique_edges(tris)
        proposed = rest.copy()
        proposed[2, 1] = .05
        basis = eye(rest.size, format="csr")
        rows, limits, count = face_preservation_rows(
            metrics, rest, rest[None], proposed[None], tris, u, v, np.array([True]), basis)
        self.assertEqual(count, 1)
        np.testing.assert_array_equal(rows @ np.tile([1., 2., 3.], 3), 0.)
        self.assertTrue(np.any(np.abs(rows @ (proposed - rest).ravel()) > limits))
        # A tight cap exercises the preservation constraint inside the recovery solve.
        contact = csr_matrix(([-1.], ([0], [7])), shape=(1, 9))
        step, info = stretch_limited_step(
            basis, rest[None], u, v, np.full(len(u), 4.), contact, np.array([1.]), .6,
            preservation=(rows, limits / 20.))
        self.assertIsNotNone(step, info)
        self.assertTrue(np.all(np.abs(rows @ step) <= limits / 20. + 1e-7))

    def test_soft_face_penalty_trades_differential_motion_for_clearance(self):
        pose = np.array([[[0., 0., 0.], [1., 0., 0.]]])
        basis = eye(6, format="csr")
        # The strong contact asks for Y translation. The weaker contact
        # stretches the edge along X and competes with face preservation.
        contact = csr_matrix(([-1., -1.], ([0, 1], [1, 3])), shape=(2, 6))
        rows = csr_matrix(([-1., 1.], ([0, 0], [0, 3])), shape=(9, 6))
        limits = np.full(9, .003)
        reference = np.array([0., .06, 0., .01, 0., 0.])
        step, info = stretch_limited_step(
            basis, pose, np.array([0]), np.array([1]), np.array([4.]), contact,
            np.array([100., 1.]), .6, preservation=(rows, limits), soft_reference=reference)
        self.assertIsNotNone(step, info)
        self.assertAlmostEqual(step[1], .06)
        self.assertLessEqual(np.abs(rows @ step).max(), .003 + 1e-7)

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
