import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
import ws5_rim_unlock as rim


def _make_fixture():
    # 8 vertices:
    # 0: sole z_extremity (unlockable by z_extremity only)
    # 1: z_extremity + rim (must stay locked under both)
    # 2: sole normal_alignment (unlockable by normal_alignment only)
    # 3: normal_alignment + z_extremity (must stay locked under either single clause)
    # 4: coupled seam pair with 5; 4 has sole normal_alignment, 5 is clean -> pair unlocks under normal_alignment
    # 6: coupled seam pair with 7; 6 has sole z_extremity, 7 has tucked -> pair stays locked
    v = np.zeros((8, 3), dtype=float)
    v[7, 0] = 10.0  # Place vertex 7 inside the fake body (x > 9.5) so tucked=True geometrically.
    t = np.array([[0, 1, 2], [2, 3, 4], [4, 5, 6], [6, 7, 0]], dtype=np.int32)
    z_ext = np.array([True, True, False, True, False, False, True, False])
    norm_al = np.array([False, False, True, True, True, False, False, False])
    ext_cl = np.zeros(8, dtype=bool)
    too_far = np.zeros(8, dtype=bool)
    rest_sg = np.zeros(8, dtype=bool)
    can_push = ~(z_ext | norm_al | ext_cl | too_far | rest_sg)

    reasons = dict(
        normal_alignment=norm_al,
        z_extremity=z_ext,
        extremity_clamp=ext_cl,
        too_far=too_far,
        rest_signed=rest_sg,
    )
    rim_mask = np.zeros(8, dtype=bool)
    rim_mask[1] = True
    seam_idx = np.array([4, 5, 6, 7])
    seam_gid = np.array([0, 0, 1, 1])
    seam_mask = np.zeros(8, dtype=bool)
    seam_mask[seam_idx] = True
    front_chest = np.zeros(8, dtype=bool)
    front_chest[5] = True

    ref = SimpleNamespace(base_verts=v, base_tri_arr=t, base_normals=np.zeros_like(v))
    body = SimpleNamespace(base_verts=v, base_tri_arr=t, base_normals=np.zeros_like(v), body_eval_deltas={})
    source = SimpleNamespace(
        verts=v,
        normals=np.zeros_like(v),
        topo=dict(seam_flat_idx=seam_idx, seam_group_id=seam_gid),
        binding=dict(can_push=can_push.copy()),
    )
    engine = SimpleNamespace(_get_tube_couples=lambda *_: None)
    state = dict(
        capture=dict(ref=ref, pre_sg=source, engine=engine, guards=[]),
        cloth=dict(v=v, t_active=t, zap=np.zeros(8, dtype=bool), fields={}),
        body=body,
        scoring={},
    )

    class FakeMetrics:
        DEFAULT_EPS_REST = 0.05

        @staticmethod
        def unique_edges(tris):
            return np.array([0, 1, 2, 3, 4, 5, 6, 7]), np.array([1, 2, 0, 4, 5, 6, 7, 0])

        @staticmethod
        def prepare_body_surface(verts, tris, normals=None):
            return SimpleNamespace(verts=verts, tris=tris)

        @staticmethod
        def build_rest_oracle(verts, tris, rest, eps_rest=0.05):
            return {}

        @staticmethod
        def query_signed_distance(points, surf):
            # Mark any point strictly near vertex 7 (x > 9.99) as tucked (< -0.05).
            # Non-vertex barycentric samples stay at x <= 5.0 so vertex 6 and 0 are unaffected.
            sd = np.where(points[:, 0] > 9.99, -0.2, 1.0)
            return dict(signed_dist=sd)

    def fake_lock_masks(_engine, _sg):
        return dict(
            cannot_push=~can_push.copy(),
            front_chest=front_chest.copy(),
            rim=rim_mask.copy(),
            seam=seam_mask.copy(),
        )

    probe = SimpleNamespace(
        Metrics=FakeMetrics,
        lock_masks=fake_lock_masks,
        cannot_push_reasons=lambda _e, _s: {k: a.copy() for k, a in reasons.items()},
    )
    return state, probe, can_push


class RimUnlockTests(unittest.TestCase):
    def test_trials_registered(self):
        self.assertIn("P21a-zext", ws5_cached.TRIALS)
        self.assertIn("P21a-norm", ws5_cached.TRIALS)

    def test_relax_z_extremity_keeps_all_other_locks_and_blocked_seams(self):
        state, probe, orig_can_push = _make_fixture()
        base_ctx, relax_ctx, _, newly_unlocked, audit = rim.relax_pose_context(state, probe, "z_extremity")
        # Only vertex 0 is newly unlocked: 1 has rim, 3 has normal_alignment, 6 is seam-coupled to tucked 7.
        np.testing.assert_array_equal(np.flatnonzero(newly_unlocked), [0])
        self.assertEqual(audit["newly_unlocked_count"], 1)
        self.assertEqual(audit["sole_clause_unblocked"], 2)  # 0 and 6 before seam partner check
        self.assertTrue(relax_ctx[8][1])  # rim still locked
        self.assertTrue(relax_ctx[8][2])  # normal_alignment still locked
        self.assertTrue(relax_ctx[8][3])  # dual clause still locked
        self.assertTrue(relax_ctx[8][6] and relax_ctx[8][7])  # tucked partner blocks whole seam pair
        # Baseline context remains unchanged and input binding is never mutated.
        self.assertTrue(base_ctx[8][0])
        np.testing.assert_array_equal(state["capture"]["pre_sg"].binding["can_push"], orig_can_push)

    def test_relax_normal_alignment_unlocks_sole_and_clean_coupled_pair(self):
        state, probe, orig_can_push = _make_fixture()
        _, relax_ctx, _, newly_unlocked, audit = rim.relax_pose_context(state, probe, "normal_alignment")
        # Vertex 2 (sole) and coupled seam pair {4, 5} unlock together; 5 inherits front_chest freeze onto 4.
        np.testing.assert_array_equal(np.flatnonzero(newly_unlocked), [2, 4, 5])
        self.assertTrue(relax_ctx[9][4] and relax_ctx[9][5])  # coupled freeze propagated
        self.assertTrue(relax_ctx[8][0])  # z_extremity stays locked
        self.assertTrue(relax_ctx[8][3])  # dual clause stays locked
        self.assertEqual(audit["unlocked_coupled_groups"], [[4, 5]])
        np.testing.assert_array_equal(state["capture"]["pre_sg"].binding["can_push"], orig_can_push)

    def test_unsupported_clause_rejected(self):
        state, probe, _ = _make_fixture()
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            rim.relax_pose_context(state, probe, "extremity_clamp")

    def test_compact_table_concise(self):
        sample = dict(
            clause="z_extremity",
            reason="targets_found",
            passed_poses=27,
            scored_poses=27,
            lock_audit=dict(newly_unlocked_count=12, clause_total=40, sole_clause_unblocked=12),
            totals_base=dict(pen_confirmed=9, pen_tris=20, body_poke=3, spike_verts=0, fold_tris=10),
            totals_trial=dict(pen_confirmed=0, pen_tris=0, body_poke=0, spike_verts=0, fold_tris=8),
            motion_unlocked=dict(moved_vertices=5, peak_move=0.081, peak_z_move=0.02, peak_xy_move=0.078, rms_move=0.01),
            peak_worst_edge_stretch=3.4,
            stretch_over_cap={},
            failing_poses=[],
            blocking_reasons_after={},
        )
        block = rim.format_compact_table("P21a-zext", sample)
        self.assertLessEqual(len(block.splitlines()), 14)
        self.assertIn("P21a-zext", block)
        self.assertIn("12/40", block)


if __name__ == "__main__":
    unittest.main()
