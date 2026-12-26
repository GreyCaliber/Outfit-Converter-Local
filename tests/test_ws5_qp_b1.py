"""Small synthetic checks for the cached B1 joint solver."""
import unittest
from collections import Counter

import numpy as np

from tools import ws5_qp_b1 as qp
from tools import ws5_qp_safe_b1 as safe


class TestPatchQP(unittest.TestCase):
    def test_l5_recovers_only_feasible_smooth_crease_floor(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., -1., 0.]])
        tri = np.array([[0, 1, 2], [1, 0, 3]])
        topo = qp.asc._precompute_fold_crush_topo(rest, tri)
        poses = []
        for angle in (21, 0, 60):
            pts = rest.copy()
            a, b = np.deg2rad([120, angle])
            pts[2, 1:] = [np.cos(a), np.sin(a)]
            pts[3, 1:] = [-np.cos(b), -np.sin(b)]
            poses.append(pts)
        fc = qp.asc._prepare_fold_crush_patch(topo, poses, poses, np.array([2]), [0])
        def margins(restore):
            return safe.triangle_margins(fc, np.array([0]), 1, restore_crease=restore)
        jac, slack, keep = margins(False)
        jac5, slack5, keep5 = margins(True)
        np.testing.assert_array_equal(keep[:, -1], [False, False, True])
        np.testing.assert_array_equal(keep5[:, -1], [True, False, True])
        self.assertAlmostEqual(slack5[0, -1], np.cos(np.deg2rad(99))-qp.asc.FOLD_FLIP_DOT)
        self.assertAlmostEqual(slack5[2, -1], .5)
        np.testing.assert_array_equal(jac, jac5)
        np.testing.assert_array_equal(keep[:, :-1], keep5[:, :-1])
        np.testing.assert_array_equal(slack[:, :-1], slack5[:, :-1])
        fc["remapped_topo"]["pair_smooth"][:] = False
        np.testing.assert_array_equal(margins(True)[2][:, -1], [False, False, True])

    def test_distance_tie_gradient_on_both_branches(self):
        a = np.array([[0., 0., -.2], [0., .8, 0.]])
        b = np.array([[.4, 0., 0.], [0., 0., 1.]])
        slack, grad = safe.tie_margin(a, b)
        np.testing.assert_allclose(slack, [.05, .15])
        for axis in np.eye(3):
            h = 1e-6 * axis
            numerical = (safe.tie_margin(a+h, b+h)[0]-safe.tie_margin(a-h, b-h)[0])/2e-6
            np.testing.assert_allclose(grad @ axis, numerical, atol=1e-8)

    def test_suspect_tie_selects_closest_positive_and_limits_motion(self):
        from bench import Metrics
        # Three parallel layers. The nearest has a negative sign, the other two positive.
        tri = np.array([[-2., -2., 0.], [2., -2., 0.], [0., 2., 0.]])
        vertices = np.vstack([tri + [0., 0., z] for z in [.2, -.43, -.4]])
        faces = np.tile(np.arange(9).reshape(3, 3), (6, 1))
        surf = Metrics.prepare_body_surface(vertices, faces)
        xyz = np.zeros((1, 3))
        self.assertTrue(Metrics.query_signed_distance(xyz, surf, eps=.001)["suspect"][0])
        slack, grad = safe.suspect_ties(Metrics, surf, xyz)
        np.testing.assert_allclose(slack, [.05])
        np.testing.assert_allclose(grad, [[0., 0., -2.25]])
        labels, sd = np.array([["suspect"]]), np.array([[-.2]])
        solver = safe.constraints(np.eye(1), np.eye(1), np.array([0]), np.array([[[0., 0., 1.]]]),
                                  labels, sd, labels, sd, np.zeros((1, 1, 3)), xyz, xyz[None],
                                  xyz[None], np.array([0]), [], None, Counter(), tie_context=(Metrics, [surf]))
        delta = solver(np.eye(3), np.array([.01, .02, .12]), np.ones((1, 1, 3), bool))
        np.testing.assert_allclose(delta, [.01, .02, .05/2.25], atol=1e-8)

    def test_suspect_mask_includes_coupled_members_and_both_flip_types(self):
        group = np.array([0, 0, 1, 2])
        old = np.array(["confirmed", "suspect", "suspect", "clear"])
        mask, witnesses = qp.suspect_groups(group, np.arange(4), old, np.full(4, -.1),
            np.array(["clear", "confirmed", "confirmed", "clear"]), np.array([0., -.11, -.09, 0.]), old)
        np.testing.assert_array_equal(mask, [True, True, True, False])
        self.assertEqual([(w["relation"], w["kind"]) for w in witnesses],
                         [("same_group", "sd_worsened"), ("cross_group", "pos_near_flipped")])

    def test_retry_checks_reduced_patch_and_resets_next_alpha(self):
        for veto in ("bound", "edge", "fold", "crush", "running_clear_to_confirmed", "gain"):
            calls, events, counts = [], [], Counter()
            delta = np.ones((1, 3, 3))

            def attempt(step):
                calls.append(step[0, :, 0].tolist())
                if len(calls) == 1:
                    return "pre_suspect_to_confirmed", (np.array([True, True, False]), [], "p")
                if len(calls) == 2:
                    return veto, None
                return None, "ok"

            self.assertEqual(qp.backtrack(delta, np.array([0, 0, 1]), attempt, counts, events), "ok")
            self.assertEqual(calls, [[1., 1., 1.], [0., 0., 1.], [.5, .5, .5]])
            self.assertEqual(counts["retry_"+veto], 1)
            self.assertEqual(counts["later_full"], 1)
            self.assertTrue(np.all(delta == 1))

    def test_repeated_isolation_and_counterfactual(self):
        for smaller in (True, False):
            counts = Counter()

            def attempt(step):
                a, b, c = step[0, :, 0]
                if c < 1:
                    return (None, "smaller") if smaller else ("edge", None)
                if a or b:
                    return "running_suspect_to_confirmed", (np.array([bool(a), not a, False]), [], "p")
                return None, "reduced"

            result = qp.backtrack(np.ones((1, 3, 3)), np.arange(3), attempt, counts, [])
            self.assertEqual(result, "reduced")
            self.assertEqual(counts["rescued"], int(not smaller))
            self.assertEqual(counts["smaller_also_passes"], int(smaller))
            self.assertEqual(counts["retry_checks"], 2)

    def test_empty_mask_no_commit(self):
        counts = Counter()
        def attempt(step):
            return "pre_suspect_to_confirmed", (np.array([True]), [], "p")
        self.assertIsNone(qp.backtrack(np.ones((1, 1, 3)), np.array([0]), attempt, counts, []))
        self.assertEqual(counts["still_rejected"], 1)
        self.assertEqual(counts["empty_mask"], 4)

    def test_constrained_projection_redirects_motion(self):
        counts = Counter()
        # x+y <= 1 initially binds. Re-solving reveals the y >= 0 floor.
        x = safe.project(np.eye(2), np.array([2., .2]),
                         np.array([[1., 1.], [0., -1.]]), np.array([1., 0.]), counts)
        np.testing.assert_allclose(x, [1., 0.], atol=1e-8)
        self.assertEqual(counts["active_rows"], 2)
        self.assertFalse(counts["solver_failed"])

    def test_inside_qp_limits_only_affected_group(self):
        normals = np.array([[[0., 0., 1.], [0., 0., 1.]]])
        labels = np.array([["confirmed", "confirmed"]])
        sd = np.array([[-.2, -.2]])
        offset = np.zeros((1, 2, 3))
        offset[0, 0, 2] = .14
        u, group = np.eye(1), np.array([0, 1])
        solver = safe.constraints(u, u, group, normals, labels, sd, labels, sd, offset,
                                  None, None, None, group, [], None, Counter())
        delta = qp.proposal(u, u, group, np.zeros(2, bool), [(0, 1)], normals, -sd, solver)
        np.testing.assert_allclose(delta[0, :, 2], [.01, .15], atol=1e-7)

    def test_l4_cumulative_box_intersects_both_coupled_members(self):
        group = np.array([0, 0])
        labels = np.array([["confirmed", "confirmed"]])
        sd = np.full((1, 2), -.2)
        normals = np.array([[[0., 0., 1.], [0., 0., 1.]]])
        offset = np.array([[[.23, -.01, 0.], [.01, -.31, 0.]]])
        solver = safe.constraints(np.eye(1), np.eye(1), group, normals, labels, sd, labels, sd,
                                  offset, None, None, None, group, [], None, Counter(), slider_cap=.50)
        step = solver(np.eye(3), np.array([1., -1., 1.]), np.ones((1, 1, 3), bool))
        np.testing.assert_allclose(step, [.27, -.19, .50], atol=1e-7)

    def test_running_suspect_and_edge_rows(self):
        u = np.eye(1)
        group = np.array([0])
        normals = np.array([[[0., 0., 1.]]])
        rest = np.array([[0., 0., 0.], [1., 0., 0.]])
        pos = np.array([[[0., 0., 0.], [-10., 0., 0.]]])
        solver = safe.constraints(u, u, group, normals, np.array([["suspect"]]),
                                  np.array([[-.01]]), np.array([["confirmed"]]),
                                  np.array([[-.2]]), np.zeros((1, 1, 3)), rest, pos, pos,
                                  group, [(0, 1)], None, Counter())
        delta = solver(np.eye(3), np.array([.1, .02, -.1]), np.ones((1, 1, 3), bool))
        np.testing.assert_allclose(delta, [qp.asc.DEFAULT_EDGE_SLACK, .02, 0.], atol=1e-7)

    def test_triangle_scale_derivative(self):
        v = np.eye(3)
        v[0] = 0.
        tri = np.array([[0, 1, 2]])
        posed = v.copy()
        posed[1] *= .4
        topo = qp.asc._precompute_fold_crush_topo(v, tri)
        fc = qp.asc._prepare_fold_crush_patch(topo, [posed], [posed], np.array([1]), [0])
        jac, slack, keep = safe.triangle_margins(fc, np.array([0]), 1)
        self.assertTrue(keep[0, 0])
        self.assertAlmostEqual(slack[0, 0], .2)
        self.assertAlmostEqual(jac[0, 0, 0, 1], 1.)

    def test_repaired_vertex_cannot_revert(self):
        def state(label, distance):
            return np.array([label]), np.array([distance])

        buried = state("confirmed", -.1)
        recovered = state("clear", .01)
        suspect = state("suspect", -.003)
        shallow = state("confirmed", -.002)
        self.assertEqual(qp.dual(buried, recovered, shallow), "running_clear_to_confirmed")
        self.assertEqual(qp.dual(suspect, buried, shallow), "pre_suspect_to_confirmed")
        self.assertEqual(qp.dual(buried, shallow, buried), "running_deepened")
        self.assertIsNone(qp.dual(buried, shallow, recovered))

    def test_signed_pose_basis_and_authored_prior(self):
        weights = np.array([[1., 1., -2.], [0., 0., 1.], [2., 2., -4.]])
        u, lift = qp.basis(weights, [True, False, False])
        self.assertEqual(u.shape, (3, 2))
        np.testing.assert_allclose(weights @ lift, u, atol=1e-12)
        np.testing.assert_allclose(lift[0]*16, lift[1], atol=1e-12)

    def test_joint_motion_and_coupling(self):
        n = np.array([[[0., 0., 1.], [0., 0., 1.], [1., 0., 0.]]])
        delta = qp.proposal(np.eye(1), np.eye(1), np.array([0, 0, 1]),
                            np.array([False, True]), [(0, 1)], n, np.array([[.1, .1, .1]]))
        np.testing.assert_array_equal(delta[:, 0], delta[:, 1])
        self.assertEqual(delta[0, 2, 0], 0.)
        self.assertGreater(delta[0, 2, 2], 0.)
        self.assertGreater(delta[0, 0, 2], delta[0, 2, 2])

    def test_locked_coupled_member_and_patch_limit(self):
        groups = {0: np.array([0, 1]), **{i: np.array([i]) for i in range(2, 17)}}
        neighbors = {i: set(groups) for i in groups}
        locked = np.zeros(17, bool)
        locked[1] = True
        patches = list(qp.patches(groups, neighbors, locked, np.ones(17, bool)))
        self.assertTrue(all(len(p) <= qp.PATCH for p in patches))
        self.assertEqual(sum(patches, []), list(range(2, 17)))

    def test_sparse_boundary(self):
        x = np.array([[1e-5, 0., 0.], [1.1e-5, 0., 0.]])
        self.assertEqual(qp.sparse(x).dtype, np.float32)
        self.assertFalse(qp.sparse(x)[0].any())
        self.assertTrue(qp.sparse(x)[1].any())
