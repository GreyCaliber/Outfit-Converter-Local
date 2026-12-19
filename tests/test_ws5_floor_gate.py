import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
import ws5_floor_gate as floor_gate


def _make_state(hit_mask, tri_centroid_hit=False):
    # 4 verts: v0 in bleed_lock, v1..v3 free.
    # Triangle [1, 2, 3] is non-floor; [0, 1, 2] touches bleed_lock.
    v = np.array([
        [0., 0., 0.],
        [2., 0., 0.],
        [2., 2., 0.],
        [4., 0., 0.],
    ], dtype=float)
    tris = np.array([[0, 1, 2], [1, 2, 3]], dtype=np.int32)
    oracle = dict(
        vert_ok=np.ones(4, dtype=bool),
        tri_ok=np.ones(2, dtype=bool),
        rest_body_z=np.zeros(4, dtype=float),
    )
    bleed_lock = np.array([True, False, False, False])

    class FakeMetrics:
        DEFAULT_VISIBILITY_EPS = 0.05
        DEFAULT_OVERHANG_DZ = 10.0

        @staticmethod
        def prepare_body_surface(verts, t):
            return SimpleNamespace(verts=verts, tris=t)

        @staticmethod
        def query_signed_distance(pts, _surf, eps=0.05):
            if len(pts) == 4:
                return dict(confirmed=hit_mask.copy(), signed_dist=np.where(hit_mask, -0.04, 0.5),
                            nearest_tri=np.zeros(4, dtype=int))
            return dict(confirmed=np.array([tri_centroid_hit]),
                        signed_dist=np.array([-0.04 if tri_centroid_hit else 0.5]),
                        nearest_tri=np.zeros(len(pts), dtype=int))

    probe = SimpleNamespace(
        Metrics=FakeMetrics,
        MorphEngine=SimpleNamespace(stack_weighted_deltas=lambda _f, _w, base: np.zeros_like(base)),
    )
    state = dict(
        cloth=dict(v=v, fields={}),
        body=SimpleNamespace(base_verts=v, base_tri_arr=tris, body_eval_deltas={}),
        capture=dict(guards=[dict(pose_key="P1", weights={})]),
        scoring=dict(exclude_overhang=False),
    )
    rest = SimpleNamespace(tri_centers=np.zeros((2, 3), dtype=float))
    return bleed_lock, state, probe, rest, oracle, tris, v


class FloorGateTests(unittest.TestCase):
    def test_trials_registered(self):
        self.assertIn("P21b-locked", ws5_cached.TRIALS)
        self.assertIn("P21b-zext", ws5_cached.TRIALS)
        self.assertIn("P21c-zext", ws5_cached.TRIALS)

    def test_floor_only_hit_passes_and_counts_floor(self):
        bleed_lock, state, probe, rest, oracle, tris, v = _make_state(np.array([True, False, False, False]))
        check, stats = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, tris)
        base = dict(pen_confirmed=1, pen_tris=2, body_poke=0, spike_verts=0, fold_tris=1)
        score = dict(pen_confirmed=1, pen_tris=2, body_poke=0, spike_verts=0, fold_tris=1)
        self.assertEqual(check("P1", v, score, base, 0.0), [])
        self.assertEqual(stats["P1"]["floor_hits"], 1)
        self.assertEqual(stats["P1"]["non_floor_hits"], 0)

    def test_non_floor_vertex_hit_rejected(self):
        bleed_lock, state, probe, rest, oracle, tris, v = _make_state(np.array([True, True, False, False]))
        check, stats = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, tris)
        base = dict(pen_confirmed=2, pen_tris=2, body_poke=0, spike_verts=0, fold_tris=1)
        score = dict(pen_confirmed=2, pen_tris=2, body_poke=0, spike_verts=0, fold_tris=1)
        self.assertIn("pen_confirmed_nonfloor", check("P1", v, score, base, 0.0))
        self.assertEqual(stats["P1"]["non_floor_hits"], 1)

    def test_non_floor_triangle_hit_rejected(self):
        bleed_lock, state, probe, rest, oracle, tris, v = _make_state(
            np.array([True, False, False, False]), tri_centroid_hit=True)
        check, _ = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, tris)
        base = dict(pen_confirmed=1, pen_tris=3, body_poke=0, spike_verts=0, fold_tris=1)
        score = dict(pen_confirmed=1, pen_tris=3, body_poke=0, spike_verts=0, fold_tris=1)
        self.assertIn("pen_tris_nonfloor", check("P1", v, score, base, 0.0))

    def test_pen_tris_without_floor_hit_rejected(self):
        bleed_lock, state, probe, rest, oracle, tris, v = _make_state(np.array([False, False, False, False]))
        check, _ = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, tris)
        base = dict(pen_confirmed=0, pen_tris=1, body_poke=0, spike_verts=0, fold_tris=1)
        score = dict(pen_confirmed=0, pen_tris=1, body_poke=0, spike_verts=0, fold_tris=1)
        self.assertIn("pen_tris", check("P1", v, score, base, 0.0))

    def test_moved_floor_vertex_raises(self):
        bleed_lock, state, probe, rest, oracle, tris, v = _make_state(np.array([True, False, False, False]))
        check, _ = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, tris)
        moved = v.copy()
        moved[0, 2] += 0.01
        base = dict(pen_confirmed=1, pen_tris=2, body_poke=0, spike_verts=0, fold_tris=1)
        with self.assertRaisesRegex(ValueError, "Floor vertex moved"):
            check("P1", moved, base, base, 0.0)

    def test_compact_table_concise(self):
        sample = dict(
            clause="z_extremity",
            reason="targets_found",
            passed_poses=27,
            scored_poses=27,
            exact_h9b_kept=5,
            bleed_lock_vertices=3,
            floor_hits_total=12,
            non_floor_hits_total=0,
            non_floor_tri_hits_total=0,
            peak_worst_edge_stretch=7.3487,
            stretch_over_cap={"Winter@1": 7.3487},
            failing_poses=[],
            totals_base=dict(pen_confirmed=152, pen_tris=480, body_poke=115, spike_verts=12, fold_tris=195),
            totals_trial=dict(pen_confirmed=12, pen_tris=44, body_poke=0, spike_verts=0, fold_tris=22),
        )
        block = floor_gate.format_compact_table("P21b-zext", sample)
        self.assertLessEqual(len(block.splitlines()), 14)
        self.assertIn("rest_tri_bleed=12", block)


if __name__ == "__main__":
    unittest.main()
