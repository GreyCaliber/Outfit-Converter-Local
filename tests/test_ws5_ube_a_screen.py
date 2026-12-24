"""Unit tests for Stage 4 bounded multi-preset active-set screen (Technique A)."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_ube_a_screen as ube_a


class _PlanarMetrics:
    SPIKE_MIN_LEN = 2.0
    SPIKE_MIN_RATIO = 4.0
    SPIKE_REST_FLOOR = 0.25

    @staticmethod
    def unique_edges(tris):
        edges = set()
        for a, b, c in tris:
            edges.add((min(a, b), max(a, b)))
            edges.add((min(b, c), max(b, c)))
            edges.add((min(a, c), max(a, c)))
        arr = sorted(edges)
        return np.array([e[0] for e in arr], dtype=np.int32), np.array([e[1] for e in arr], dtype=np.int32)

    @staticmethod
    def closest_points_on_triangles(pts, v0, v1, v2):
        # Project onto flat Y=0 plane
        cl = pts[:, None, :].copy()
        cl[:, 0, 1] = 0.0
        z = np.zeros((len(pts), 1), dtype=np.float64)
        return cl, np.ones_like(z), z, z

    @staticmethod
    def query_signed_distance(pts, surface, eps=0.05):
        # Signed distance above Y = surface.verts[0, 1]
        y_plane = float(surface.verts[0, 1])
        sd = pts[:, 1] - y_plane
        return {
            "signed_dist": sd.astype(np.float64),
            "min_dist": np.abs(sd).astype(np.float64),
            "is_viol": (sd < 0.0),
            "confirmed": (sd < -eps),
            "suspect": np.zeros(len(pts), dtype=bool),
            "nearest_tri": np.zeros(len(pts), dtype=np.int32),
        }


def _flat_surface(y_val):
    return SimpleNamespace(
        verts=np.array([[-10.0, y_val, -10.0], [10.0, y_val, -10.0], [0.0, y_val, 10.0]], dtype=np.float64),
        tris=np.array([[0, 1, 2]], dtype=np.int32),
        vert_normals=np.array([[0.0, 1.0, 0.0]] * 3, dtype=np.float64),
        face_normals=np.array([[0.0, 1.0, 0.0]], dtype=np.float64),
    )


class TestWS5UbeAScreen(unittest.TestCase):
    def test_feasible_multi_preset_burial_resolves_with_zero_harm(self):
        rest = np.array([
            [0.0, 0.2, 0.0],
            [1.0, 0.2, 0.0],
            [1.0, 0.2, 1.0],
            [0.0, 0.2, 1.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        # Slider S_B is active only in Pose B, where vert 0 is buried at y=-0.20 against plane y=0.
        # Pose A keeps plane y=0 where vert 0 sits safely at y=+0.20.
        fields = {
            "S_A": np.zeros((4, 3), dtype=np.float32),
            "S_B": np.array([[0.0, -0.40, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
        }
        guards = [
            {"pose_key": "Winter@1", "weights": {"S_A": 1.0, "S_B": 0.0}},
            {"pose_key": "Plus@1", "weights": {"S_A": 0.0, "S_B": 1.0}},
        ]
        surfs = {"Winter@1": _flat_surface(0.0), "Plus@1": _flat_surface(0.0)}
        stack = lambda f, w, r: sum(float(w.get(k, 0.0)) * f[k] for k in f)

        edited, stats = ube_a.run_stage4_active_set(
            _PlanarMetrics(), rest, tris, fields, {"S_A", "S_B"}, set(),
            np.zeros(4, dtype=bool), np.zeros(4, dtype=bool),
            guards, surfs, stack,
        )
        self.assertGreaterEqual(stats["solved_group_commits"], 1)
        new_plus_y = rest[0, 1] + stack(edited, guards[1]["weights"], rest)[0, 1]
        self.assertGreaterEqual(new_plus_y, -0.05)

    def test_opposing_same_slider_presets_reports_explicit_infeasibility(self):
        # Same vertex buried in Plus@1 (-0.25) AND sitting right near limit in Winter@-1?
        # Even simpler: Pose P1 has w=+1 and buried at -0.25 (needs dy >= +0.25),
        # while Pose P2 has w=-1 on the exact same slider and barely clear at -0.04 (cannot move dy > +0.01 -> needs dy <= +0.01).
        sd_g = np.array([[-0.25], [-0.04]], dtype=np.float64)
        norm_g = np.array([[[0.0, 1.0, 0.0]], [[0.0, 1.0, 0.0]]], dtype=np.float64)
        w_mat = np.array([[1.0], [-1.0]], dtype=np.float64)
        res = ube_a.solve_group_clear_lp(sd_g, norm_g, ["P1@1", "P2_inv@1"], w_mat, freeze_x=False)
        self.assertFalse(res["feasible"])
        self.assertEqual(res["reason"], "blocked_by_other_preset_clearance")
        self.assertIn("P2_inv@1", res["blocking_poses"])

    def test_respects_locked_freeze_x_and_seam_coupling(self):
        rest = np.array([
            [0.0, 0.2, 0.0],
            [0.0, 0.2, 0.0],  # seam duplicate of vert 0
            [1.0, 0.2, 0.0],
            [0.0, 0.2, 1.0],
        ], dtype=np.float64)
        tris = np.array([[0, 2, 3], [1, 2, 3]], dtype=np.int32)
        topo = {"seam_flat_idx": np.array([0, 1], dtype=np.int32), "seam_group_id": np.array([0, 0], dtype=np.int32)}
        fields = {
            "S_Plus": np.array([[0.0, -0.45, 0.0], [0.0, -0.45, 0.0], [0.0, -0.45, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
        }
        guards = [{"pose_key": "Plus@1", "weights": {"S_Plus": 1.0}}]
        surfs = {"Plus@1": _flat_surface(0.0)}
        stack = lambda f, w, r: float(w.get("S_Plus", 0.0)) * f["S_Plus"]

        locked = np.array([False, False, True, False])  # vert 2 locked
        freeze_x = np.array([True, True, False, False])  # seam group x frozen
        edited, _ = ube_a.run_stage4_active_set(
            _PlanarMetrics(), rest, tris, fields, {"S_Plus"}, set(),
            locked, freeze_x, guards, surfs, stack, topo=topo,
        )
        # Vert 2 unchanged (locked), verts 0 & 1 identical (seam coupled) and x=0 preserved
        np.testing.assert_array_equal(edited["S_Plus"][2], fields["S_Plus"][2])
        np.testing.assert_array_equal(edited["S_Plus"][0], edited["S_Plus"][1])
        self.assertEqual(float(edited["S_Plus"][0, 0]), 0.0)
        self.assertGreater(float(edited["S_Plus"][0, 1]), -0.45)

    def test_float_relaxation_shrinks_ballooning_safely(self):
        rest = np.array([[0.0, 0.5, 0.0], [1.0, 0.5, 0.0], [0.0, 0.5, 1.0]], dtype=np.float64)
        tris = np.array([[0, 1, 2]], dtype=np.int32)
        # Vert 0 floats at +2.5u (> float_margin=1.5) in Winter@1
        fields = {
            "S_W": np.array([[0.0, 2.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
        }
        guards = [{"pose_key": "Winter@1", "weights": {"S_W": 1.0}}]
        surfs = {"Winter@1": _flat_surface(0.0)}
        stack = lambda f, w, r: float(w.get("S_W", 0.0)) * f["S_W"]

        edited, stats = ube_a.run_stage4_active_set(
            _PlanarMetrics(), rest, tris, fields, {"S_W"}, set(),
            np.zeros(3, dtype=bool), np.zeros(3, dtype=bool),
            guards, surfs, stack, relax_float=True, float_margin=1.5,
        )
        self.assertGreaterEqual(stats["float_relaxed_groups"], 1)
        new_y = rest[0, 1] + float(edited["S_W"][0, 1])
        self.assertLess(new_y, 2.5)
        self.assertGreaterEqual(new_y, 0.30)

    def test_print_report_displays_infeasibility_section(self):
        totals = {"spike_verts": 1, "body_poke": 2, "pen_tris": 3, "fold_tris": 4, "smear": 5, "crush": 0, "float_n": 6}
        res = [{
            "shape": "Breastplate",
            "arms": {
                "control": {
                    "summary": {"totals": totals, "peak_stretch": 1.2},
                    "matched_poses": {},
                    "no_harm_vs_control": {"newly_buried_verts": 0, "deepened_verts": 0, "lost_meas_verts": 0, "resolved_buried_occ": 0, "unique_resolved_buried_verts": 0},
                    "shape_guard_passed": True,
                    "solver_stats": {"changed_sliders": 0},
                },
                "a_clear": {
                    "summary": {"totals": totals, "peak_stretch": 1.2},
                    "matched_poses": {},
                    "no_harm_vs_control": {"newly_buried_verts": 0, "deepened_verts": 0, "lost_meas_verts": 0, "resolved_buried_occ": 2, "unique_resolved_buried_verts": 1},
                    "shape_guard_passed": True,
                    "solver_stats": {
                        "changed_sliders": 2, "solved_group_commits": 1, "float_relaxed_groups": 0,
                        "buried_groups_total": 3,
                        "infeasibility_counts": {"locked_or_zapped": 1, "blocked_by_other_preset_clearance": 1},
                        "infeasibility_examples": [{"vid": 441, "worst_sd": -0.35, "reason": "blocked_by_other_preset_clearance", "blocking_poses": ["Winter@1"]}],
                    },
                },
            },
        }]
        buf = io.StringIO()
        with redirect_stdout(buf):
            ube_a.print_report(res, ("control", "a_clear"))
        out = buf.getvalue()
        self.assertIn("Explicit Multi-Preset Infeasibility Breakdown", out)
        self.assertIn("blocked_by_other_preset_clearance", out)


if __name__ == "__main__":
    unittest.main()
