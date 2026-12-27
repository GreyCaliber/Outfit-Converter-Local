import unittest
from types import SimpleNamespace

import numpy as np

from bench import Metrics
from tools.ws5_attachment import anchors, contributions, mode, pierce, residual_floor, short_edges, tip_locks
from tools.ws5_conform_screen import protect_short
from tools.ws5_join_stress import (
    PairedFields,
    apply_change,
    bound_pairs,
    local_guard,
    rms_terms,
    route_step,
    veto_mask,
    winter_harm,
)
from tools.ws5_spike_floor import floor


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.band = np.array([[0, 0, 0], [2, 0, 0], [0, 2, 0], [2, 2, 0]], float)
        self.faces = np.array([[0, 1, 2], [1, 3, 2]])
        self.fitting = np.array([[1, 0.8, -1], [1, 0.8, 1], [1, 2, -1]], float)
        self.tri = np.array([[0, 1, 2]])

    def test_pair_backtracks_until_both_fittings_pass(self):
        base = self.band + 1
        fields = PairedFields({"a": base}, {"a"}, [np.arange(4)], np.zeros(4, bool))
        fields["a"] = base + [1, 0, 0]
        targets = np.stack([base + [1, 0, 0], base + [0.3, 0, 0]])
        log = []
        bound_pairs(
            fields,
            lambda data: np.stack([data["a"]] * 2),
            self.band,
            self.faces,
            np.eye(4),
            targets,
            Metrics,
            log,
        )
        np.testing.assert_allclose(fields["a"], base + [0.5, 0, 0])
        self.assertEqual(log[0]["reasons"], ["peak"])
        np.testing.assert_array_equal(fields.start["a"], self.band + 1)

    def test_incident_triangle_turn_is_rejected_without_anchors(self):
        after = self.band.copy()
        after[0] = [3, 3, 0]
        self.assertEqual(
            local_guard(
                Metrics,
                self.band,
                self.faces,
                np.empty((0, 4)),
                np.empty((1, 0, 3)),
                self.band[None],
                after[None],
            ),
            "turn",
        )

    def test_short_conform_follows_locked_endpoint_without_changing_it(self):
        rest = self.band.copy()
        rest[1, 0] = 0.4
        before = np.ones_like(rest)
        after = before.copy()
        after[0, 0] -= 3
        after[1, 0] += 2
        edges = Metrics.unique_edges(self.faces)
        protected = np.array([False, True, False, False])
        groups = {i: [i] for i in range(4)}
        undo = protect_short(rest, edges, before, after, protected, groups)
        np.testing.assert_array_equal(undo[0], before[0])
        follow = protect_short(rest, edges, before, after, protected, groups, follow=True)
        np.testing.assert_array_equal(follow[0], after[1])
        np.testing.assert_array_equal(follow[1:], after[1:])
        shared = protect_short(rest, edges, before, after, np.zeros(4, bool), groups, shared=True)
        np.testing.assert_allclose(shared[:2], before[:2] + [-0.5, 0, 0])
        np.testing.assert_array_equal(shared[2:], after[2:])
        coupled = protect_short(
            rest, edges, before, after, protected, {0: [0, 2], 1: [1], 3: [3]}, follow=True
        )
        np.testing.assert_array_equal(coupled, after)

    def test_route_preserves_signed_held_poses_even_at_cap(self):
        weights = np.array([[4.0, -1.0], [1.0, 2.0], [-2.0, -4.0]])
        step = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 0.0]])
        correction = route_step(weights, step)
        self.assertAlmostEqual(abs(correction).max(), 0.15)
        np.testing.assert_allclose(weights[1:] @ correction, 0.0, atol=1e-9)
        self.assertLess(np.linalg.norm(weights[0] @ (step + correction)), 4.0)
        np.testing.assert_array_equal(route_step(weights[:, :1], step[:1]), 0)

    def test_winter_harm_distinguishes_growth_from_existing_stretch(self):
        rest = self.band.copy()
        rest[1, 0] = 0.4
        poses = np.stack([rest, rest, rest])
        poses[2, 0, 2] = 8
        moved = poses.copy()
        moved[1, 0, 2] = 8
        moved[2, 0, 2] = 7
        reasons = winter_harm(Metrics, rest, self.faces, poses, moved)
        self.assertIn((1, "short"), reasons)
        self.assertIn((1, "spike_mask"), reasons)
        self.assertNotIn((2, "short"), reasons)
        self.assertFalse(winter_harm(Metrics, rest, self.faces, poses, poses))

    def test_rms_terms_account_for_shared_samples_and_cancellation(self):
        anchors = np.array([[0.5, 0.5, 0.0, 0.0]])
        target = anchors @ self.band
        moved = self.band.copy()
        moved[0, 0] += 4
        moved[1, 0] -= 2
        np.testing.assert_allclose(rms_terms(anchors, self.band, moved, target), [2, -1, 0, 0])
        np.testing.assert_allclose(rms_terms(anchors, self.band, self.band, target), 0)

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
        result = contributions(
            x, x, {"a": offset, "b": offset}, {"c": offset}, {"a": 4.0, "b": -1.0, "c": 2.0}
        )
        self.assertEqual(result["rms"], 1.0)
        self.assertEqual(result["projected"], {"a": 4.0, "b": -1.0, "c": -2.0})

    def test_motion_floor_accounts_for_locked_fraction(self):
        x = np.array([[1.0, 0.0], [0.25, 0.75], [0.0, 1.0]])
        np.testing.assert_allclose(
            residual_floor(np.array([2.0, 2.0, 2.0]), x, [True, False]), [0.0, 1.25, 2.0]
        )

    def test_spike_floor_bounds_perturbed_meshes(self):
        posed = self.band.copy()
        posed[0, 2] = 15
        travel = np.array([1.0, 0.0, 1.0, 1.0])
        bound = floor(Metrics, self.band, posed, self.faces, travel)
        self.assertIn(0, bound["vertices"])
        rng = np.random.default_rng(13)
        for _ in range(20):
            shift = rng.normal(size=posed.shape)
            shift *= (travel / np.linalg.norm(shift, axis=1))[:, None]
            stats = Metrics.compute_spikes(self.band, posed + shift, tris=self.faces)
            self.assertTrue(stats["spike_mask"][bound["vertices"]].all())
            dist = Metrics.compute_distortion(self.band, posed + shift, self.faces)
            self.assertGreaterEqual(dist["stretch_edges"], bound["edges"])
            self.assertGreaterEqual(dist["worst_edge_stretch"], bound["worst"])

    def test_calibration_invalidates_only_touched_fields(self):
        local = SimpleNamespace(last_modified_sliders=frozenset({"a"}), last_final_check=(1, 2.0))
        raw = {"b": self.band, "c": self.band}
        self.assertEqual(apply_change(local, raw, raw, ["b"]), [])
        self.assertEqual(local.last_final_check, (1, 2.0))
        proposal = {"b": self.band + 1, "c": self.band + 2}
        self.assertEqual(apply_change(local, raw, proposal, ["b"]), ["b"])
        self.assertEqual(local.last_modified_sliders, {"a", "b"})
        self.assertIsNone(local.last_final_check)
        np.testing.assert_array_equal(raw["c"], self.band)

    def test_pair_projection_before_clearance_and_retry(self):
        base = self.band + 1
        fields = PairedFields(
            {"a": base}, {"a"}, [np.array([0, 1]), np.array([2, 3])], np.array([False, False, True, False])
        )
        proposal = base.copy()
        proposal[[0, 3], 2] += 6
        fields["a"] = proposal
        saved = fields["a"].copy()
        np.testing.assert_array_equal((saved - base)[:, 2], [3, 3, 0, 0])
        fields["a"] = proposal + 1
        fields["a"] = saved
        np.testing.assert_array_equal(fields["a"], saved)
        np.testing.assert_array_equal(fields.start["a"], self.band + 1)

    def test_pair_does_not_add_missing_rows(self):
        fields = PairedFields({"a": self.band}, {"a"}, [np.array([0, 1])], np.zeros(4, bool))
        fields["a"] = self.band + 1
        np.testing.assert_array_equal(fields["a"][:2], self.band[:2])
        np.testing.assert_array_equal(fields["a"][2:], self.band[2:] + 1)

    def test_limiter_veto_preserves_groups_and_only_rejects_growth(self):
        rest = self.band.copy()
        rest[1, 0] = 0.4
        after = rest.copy()
        after[0, 2] = 7.0
        groups = {0: [0, 2], 1: [1], 3: [3]}
        edges = Metrics.unique_edges(self.faces)
        lock = np.zeros(4, bool)
        np.testing.assert_array_equal(
            veto_mask(rest, rest, after, edges, lock, groups), [True, True, True, False]
        )
        lock[2] = True
        np.testing.assert_array_equal(
            veto_mask(rest, rest, after, edges, lock, groups), [False, True, False, False]
        )
        self.assertFalse(veto_mask(rest, after, after, edges, lock, groups).any())

    def test_short_edge_repair_uses_ramp_base_and_protects_neighbor(self):
        rest = self.band.copy()
        rest[1, 0] = 0.4
        base = rest.copy()
        base[0, 2] = 1.0
        full = base.copy()
        full[0, 2] = 11.0
        part = SimpleNamespace(
            v=rest,
            tri=self.faces,
            control=np.stack([full, base]),
            report={"panel": [{"pose_key": "BustierXL@1"}, {"pose_key": "BustierXL@0"}]},
        )
        matrix, relative = short_edges(part, Metrics)
        self.assertEqual(matrix.shape, (1, 4))
        np.testing.assert_allclose(relative[0], [[0.0, 0.0, -10.0]])
        np.testing.assert_allclose(relative[1], 0.0)
        lock = np.array([False, False, True, False])
        np.testing.assert_array_equal(tip_locks(part, Metrics, matrix, lock), [False, True, True, False])


if __name__ == "__main__":
    unittest.main()
