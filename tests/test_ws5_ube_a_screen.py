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
    def test_protected_weight_does_not_reclassify_plus_as_tier3(self):
        rest = np.array([[0., .2, 0.], [1., .2, 0.], [1., .2, 1.]])
        fields = {"Primary": np.tile([0., -.1, 0.], (3, 1)),
                  "SSBBW WGBelly": np.tile([0., -4., 0.], (3, 1))}
        guards = [{"pose_key": "PlusOnBaphomet@1", "weights": {"Primary": 1., "SSBBW WGBelly": .08}}]
        def stack(d, w, _):
            return sum(w[k] * v for k, v in d.items())
        edited, stats = ube_a.run_stage4_active_set(
            _PlanarMetrics(), rest, np.array([[0, 1, 2]]), fields, set(fields), {"SSBBW WGBelly"},
            np.zeros(3, dtype=bool), np.zeros(3, dtype=bool), guards,
            {"PlusOnBaphomet@1": _flat_surface(0.)}, stack)
        self.assertGreater(stats["solved_group_commits"], 0)
        np.testing.assert_array_equal(edited["SSBBW WGBelly"], fields["SSBBW WGBelly"])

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

    def test_tier3_pose_excluded_from_gain_sum_while_strictly_guarded(self):
        # Directly verify _commit_group_nonlinear excludes Tier3 poses from buried-deficit gain
        # even when Tier3 drops by -0.015 (within worse_depth=0.02) and non-Tier3 gains only +0.010.
        rest = np.array([[0.0, 0.2, 0.0]], dtype=np.float64)
        members = np.array([0], dtype=np.int32)
        base_fields = {"S_Plus": np.array([[0.0, -0.45, 0.0]], dtype=np.float32)}
        guards = [
            {"pose_key": "Plus@1", "weights": {"S_Plus": 1.0}},
            {"pose_key": "Tier3:BVoreL@1", "weights": {"S_Plus": -1.5}},
        ]
        w_mat = np.array([[1.0], [-1.5]], dtype=np.float64)
        surfs = {"Plus@1": _flat_surface(0.0), "Tier3:BVoreL@1": _flat_surface(0.0)}
        base_posed = [np.array([[0.0, -0.25, 0.0]]), np.array([[0.0, -0.50, 0.0]])]
        ctrl_posed = [p.copy() for p in base_posed]
        base_sd = [np.array([-0.25]), np.array([-0.50])]
        ctrl_sd = [s.copy() for s in base_sd]
        base_norm = [np.array([[0.0, 1.0, 0.0]]), np.array([[0.0, 1.0, 0.0]])]
        delta = np.array([[0.0, 0.01, 0.0]], dtype=np.float64)  # Plus +0.010, Tier3 -0.015 (net -0.005 if T3 counted!)
        diag = {}
        alpha = ube_a._commit_group_nonlinear(
            _PlanarMetrics(), rest, members, [], ["S_Plus"], delta,
            base_fields, base_sd, base_norm, base_posed, ctrl_sd, ctrl_posed,
            guards, surfs, w_mat,
            tier3_mask=np.array([False, True]),
            alphas=(1.0,),
            diag_out=diag,
        )
        self.assertEqual(alpha, 1.0)
        self.assertAlmostEqual(float(base_sd[0][0]), -0.24, places=5)
        self.assertAlmostEqual(float(base_sd[1][0]), -0.515, places=5)

    def test_nl_reject_attribution_records_reason_and_examples(self):
        # Any upward move past y=-0.145 (smaller than smallest alpha=0.0625 * 0.18 = +0.01125 -> y=-0.13875)
        # flips onto an opposing wall (-0.50), guaranteeing nl_nh_ctrl rejection.
        class _CliffMetrics(_PlanarMetrics):
            @staticmethod
            def query_signed_distance(pts, surface, eps=0.05):
                y = pts[:, 1]
                sd = np.where((y > -0.145) & (y < 0.15), -0.50, y)
                return {
                    "signed_dist": sd.astype(np.float64),
                    "min_dist": np.abs(sd).astype(np.float64),
                    "is_viol": (sd < 0.0),
                    "confirmed": (sd < -eps),
                    "suspect": np.zeros(len(pts), dtype=bool),
                    "nearest_tri": np.zeros(len(pts), dtype=np.int32),
                }

        rest = np.array([[0.0, 0.2, 0.0], [1.0, 0.2, 0.0], [0.0, 0.2, 1.0]], dtype=np.float64)
        tris = np.array([[0, 1, 2]], dtype=np.int32)
        fields = {"S_Plus": np.array([[0.0, -0.35, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32)}
        guards = [{"pose_key": "Plus@1", "weights": {"S_Plus": 1.0}}]
        surfs = {"Plus@1": _flat_surface(0.0)}
        stack = lambda f, w, r: float(w.get("S_Plus", 0.0)) * f["S_Plus"]

        _edited, stats = ube_a.run_stage4_active_set(
            _CliffMetrics(), rest, tris, fields, {"S_Plus"}, set(),
            np.zeros(3, dtype=bool), np.zeros(3, dtype=bool),
            guards, surfs, stack,
        )
        self.assertEqual(stats["solved_group_commits"], 0)
        self.assertEqual(stats["infeasibility_counts"]["nonlinear_rejected"], 1)
        self.assertEqual(stats["nl_reject_reasons"].get("nl_nh_ctrl"), 1)
        self.assertEqual(stats["nl_reject_examples"][0]["reason"], "nl_nh_ctrl")
        self.assertEqual(stats["nl_reject_examples"][0]["vid"], 0)

    def test_subquarter_backtrack_succeeds_when_quarter_step_overshoots(self):
        # Accept only if dy displacement in Pose@1 is <= 0.05 (so alpha=1.0, 0.5, 0.25 fail, 0.125 succeeds!)
        class _TightWallMetrics(_PlanarMetrics):
            @staticmethod
            def query_signed_distance(pts, surface, eps=0.05):
                y = pts[:, 1]
                # Normal clearance if y <= -0.11, cliff beyond -0.11
                sd = np.where(y > -0.11, -0.60, y)
                return {
                    "signed_dist": sd.astype(np.float64),
                    "min_dist": np.abs(sd).astype(np.float64),
                    "is_viol": (sd < 0.0),
                    "confirmed": (sd < -eps),
                    "suspect": np.zeros(len(pts), dtype=bool),
                    "nearest_tri": np.zeros(len(pts), dtype=np.int32),
                }

        rest = np.array([[0.0, 0.2, 0.0], [1.0, 0.2, 0.0], [0.0, 0.2, 1.0]], dtype=np.float64)
        tris = np.array([[0, 1, 2]], dtype=np.int32)
        # Start at y = 0.2 - 0.35 = -0.15; LP asks for dy = +0.18 (to +0.03):
        # alpha=1.0 (+0.18 -> +0.03) cliff! 0.5 (+0.09 -> -0.06) cliff! 0.25 (+0.045 -> -0.105) cliff!
        # alpha=0.125 (+0.0225 -> -0.1275 <= -0.11) succeeds!
        fields = {"S_Plus": np.array([[0.0, -0.35, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32)}
        guards = [{"pose_key": "Plus@1", "weights": {"S_Plus": 1.0}}]
        surfs = {"Plus@1": _flat_surface(0.0)}
        stack = lambda f, w, r: float(w.get("S_Plus", 0.0)) * f["S_Plus"]

        _edited, stats = ube_a.run_stage4_active_set(
            _TightWallMetrics(), rest, tris, fields, {"S_Plus"}, set(),
            np.zeros(3, dtype=bool), np.zeros(3, dtype=bool),
            guards, surfs, stack, max_rounds=1,
        )
        self.assertEqual(stats["solved_group_commits"], 1)
        self.assertEqual(stats["subquarter_commits"], 1)

    def test_edge_ceiling_len_never_creates_new_spike_edge(self):
        # rest_len=2.0, min_ratio=4.0 -> spike_lim=8.0, base_lim=min(8.0, max(6.0, 4.0))=6.0
        ceil, spk = ube_a._edge_ceiling_len(
            2.0, 5.0, min_len=2.0, min_ratio=4.0, floor=0.25, max_stretch=4.0, edge_slack=0.05,
        )
        self.assertAlmostEqual(spk, 8.0)
        self.assertAlmostEqual(ceil, 6.0)

        # Already over base_lim but <= spike_lim: strict mode holds ctrl_len; slack clamps at spike_lim
        ceil_strict, _ = ube_a._edge_ceiling_len(
            2.0, 7.98, min_len=2.0, min_ratio=4.0, floor=0.25, max_stretch=4.0, edge_slack=0.0,
        )
        self.assertAlmostEqual(ceil_strict, 7.98)
        ceil_clamped, _ = ube_a._edge_ceiling_len(
            2.0, 7.98, min_len=2.0, min_ratio=4.0, floor=0.25, max_stretch=4.0, edge_slack=0.05,
        )
        self.assertAlmostEqual(ceil_clamped, 8.0)

        # Already above spike_lim: bounded micro-slack allows +0.05u only
        ceil_over, _ = ube_a._edge_ceiling_len(
            2.0, 8.20, min_len=2.0, min_ratio=4.0, floor=0.25, max_stretch=4.0, edge_slack=0.05,
        )
        self.assertAlmostEqual(ceil_over, 8.25)

    def test_build_group_edge_constraints_skips_internal_and_orients_boundary(self):
        rest = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 2.0, 0.0],
            [5.0, 0.0, 0.0],
        ], dtype=np.float64)
        # Edge (0, 1) is internal (both in members) -> skipped.
        # Edge (0, 2) has u_in=True, v_in=False and ctrl_len=8.2 > spike_lim=8.0 -> dir (0, -1, 0).
        # Edge (3, 1) has u_in=False, v_in=True and ctrl_len=8.5 > ceil -> dir (0, +1, 0) from 1 - 3.
        # Edge (0, 3) is far below ceiling -> skipped.
        posed = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 8.2, 0.0],
            [1.0, -8.5, 0.0],
        ], dtype=np.float64)
        members = np.array([0, 1], dtype=np.int32)
        rows = ube_a._build_group_edge_constraints(
            rest, [posed], [posed], members,
            incident_edges=[(0, 1), (0, 2), (3, 1), (0, 3)],
            min_len=2.0, min_ratio=4.0, floor=0.25, max_stretch=4.0, edge_slack=0.0, lookahead=0.15,
        )
        self.assertEqual(len(rows), 2)
        pi0, dir0, bud0 = rows[0]
        pi1, dir1, bud1 = rows[1]
        self.assertEqual(pi0, 0)
        np.testing.assert_allclose(dir0, [0.0, -1.0, 0.0], atol=1e-6)
        self.assertAlmostEqual(bud0, 0.0, places=6)
        self.assertEqual(pi1, 0)
        np.testing.assert_allclose(dir1, [0.0, 1.0, 0.0], atol=1e-6)
        self.assertAlmostEqual(bud1, 0.0, places=6)

    def test_solve_group_clear_lp_reports_blocked_by_edge_lp_guard(self):
        # Vertex buried at -0.25 needs +Y move, but edge constraint forbids +Y growth (budget=0.0).
        sd_g = np.array([[-0.25]], dtype=np.float64)
        norm_g = np.array([[[0.0, 1.0, 0.0]]], dtype=np.float64)
        w_mat = np.array([[1.0]], dtype=np.float64)
        edge_constraints = [(0, np.array([0.0, 1.0, 0.0], dtype=np.float64), 0.0)]
        res = ube_a.solve_group_clear_lp(
            sd_g, norm_g, ["Plus@1"], w_mat, freeze_x=False,
            edge_constraints=edge_constraints,
        )
        self.assertFalse(res["feasible"])
        self.assertEqual(res["reason"], "blocked_by_edge_lp_guard")
        self.assertGreaterEqual(res["unconstrained_gain"], 0.1)


if __name__ == "__main__":
    unittest.main()
