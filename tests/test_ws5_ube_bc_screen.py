import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import Metrics
import MorphEngine
import ws5_matched_pose_diag as matched_diag
import ws5_ube_bc_screen as ube_bc


class TestWS5UbeBCScreen(unittest.TestCase):
    def test_all_arm_source_patches_match_and_compile(self):
        for arm in ube_bc.ALL_ARMS:
            stats = {"calls": 0}
            fn = ube_bc.build_arm_pushout(MorphEngine, Metrics, arm, stats)
            self.assertTrue(callable(fn))

    def test_coupled_groups_transitive_union(self):
        topo = {
            "seam_flat_idx": np.array([0, 1], dtype=np.int32),
            "seam_group_id": np.array([0, 0], dtype=np.int32),
            "rigid_charms": [np.array([1, 2], dtype=np.int32)],
        }
        follow_couples = (np.array([2], dtype=np.int32), np.array([3], dtype=np.int32))
        groups, roots = ube_bc.build_coupled_groups(
            5, topo=topo, binding={}, follow_couples=follow_couples
        )
        self.assertEqual(roots[0], roots[1])
        self.assertEqual(roots[1], roots[2])
        self.assertEqual(roots[2], roots[3])
        self.assertNotEqual(roots[3], roots[4])
        self.assertEqual(sorted(groups[int(roots[0])].tolist()), [0, 1, 2, 3])

    def test_vertex_no_harm_rules(self):
        before = np.array([0.20, -0.02, -0.20, -0.20, 0.50])
        after = np.array([-0.10, -0.04, -0.25, -0.21, np.nan])
        ok = ube_bc.vertex_no_harm_ok(before, after)
        # 0: newly buried (+0.20 -> -0.10) => False
        # 1: stays >= -0.05 => True
        # 2: deepened -0.20 -> -0.25 (> 0.02) => False
        # 3: deepened -0.20 -> -0.21 (<= 0.02) => True
        # 4: finite -> nan => False
        self.assertEqual(ok.tolist(), [False, True, False, True, False])

    def test_coupled_no_harm_feather_halves_step(self):
        base_pts = np.zeros((2, 3), dtype=np.float64)
        pre_push = np.array([[0.20, 0.0, 0.0], [0.50, 0.0, 0.0]], dtype=np.float64)
        # Move v0 by -0.40 -> full step lands at -0.20 (harm), half step at 0.00 (safe)
        cand_push = np.array([[-0.20, 0.0, 0.0], [0.50, 0.0, 0.0]], dtype=np.float64)
        out, stats = ube_bc.apply_coupled_no_harm_feather(
            base_pts,
            pre_push,
            cand_push,
            active_mask=np.array([True, False]),
            sd_fn=lambda pts: pts[:, 0],
        )
        np.testing.assert_allclose(out[0, 0], 0.0, atol=1e-6)
        self.assertEqual(stats["feather_groups_halved"], 1)
        self.assertEqual(stats["feather_groups_reverted"], 0)

    def test_coupled_no_harm_feather_reverts_entire_seam_group(self):
        base_pts = np.zeros((3, 3), dtype=np.float64)
        pre_push = np.array([[0.10, 0.0, 0.0], [0.00, 0.0, 0.0], [0.40, 0.0, 0.0]], dtype=np.float64)
        # v0 and v1 share a seam; v1 pushes safely outward, v0 plunges to -1.5 (even 0.125x is -0.10 < -0.05)
        cand_push = np.array([[-1.50, 0.0, 0.0], [0.60, 0.0, 0.0], [0.50, 0.0, 0.0]], dtype=np.float64)
        topo = {
            "seam_flat_idx": np.array([0, 1], dtype=np.int32),
            "seam_group_id": np.array([0, 0], dtype=np.int32),
        }
        out, stats = ube_bc.apply_coupled_no_harm_feather(
            base_pts,
            pre_push,
            cand_push,
            active_mask=np.array([True, True, True]),
            sd_fn=lambda pts: pts[:, 0],
            topo=topo,
        )
        np.testing.assert_allclose(out[0], pre_push[0], atol=1e-6)
        np.testing.assert_allclose(out[1], pre_push[1], atol=1e-6)
        np.testing.assert_allclose(out[2], cand_push[2], atol=1e-6)
        self.assertEqual(stats["feather_groups_reverted"], 1)
        self.assertEqual(stats["feather_verts_blocked"], 2)

    def test_coupled_no_harm_feather_rechecks_after_coupling(self):
        base_pts = np.zeros((2, 3), dtype=np.float64)
        pre_push = np.array([[0.10, 0.0, 0.0], [0.10, 0.0, 0.0]], dtype=np.float64)
        cand_push = np.array([[0.20, 0.0, 0.0], [0.20, 0.0, 0.0]], dtype=np.float64)

        def bad_sync(push, _topo):
            # Simulate a post-merge coupling transform that pushes v0 inward.
            out = push.copy()
            if np.any(out[:, 0] > 0.15):
                out[0, 0] = -0.30
            return out

        out, stats = ube_bc.apply_coupled_no_harm_feather(
            base_pts,
            pre_push,
            cand_push,
            active_mask=np.array([True, True]),
            sd_fn=lambda pts: pts[:, 0],
            sync_fn=bad_sync,
        )
        np.testing.assert_allclose(out, pre_push, atol=1e-6)
        self.assertGreaterEqual(stats["feather_groups_reverted"], 1)

    def test_evaluate_pose_no_harm(self):
        res = ube_bc.evaluate_pose_no_harm(
            control_sd=np.array([0.5, -0.1, 1.0]),
            arm_sd=np.array([-0.2, -0.3, 0.9]),
        )
        self.assertFalse(res["passed"])
        self.assertEqual(res["newly_buried_verts"], 1)
        self.assertEqual(res["deepened_verts"], 1)
        self.assertAlmostEqual(res["max_sd_regression"], 0.7, places=5)

    def test_check_canary2_config_rejects_stale_defaults(self):
        conv = SimpleNamespace(ENABLE_COARSE_STRETCH_FIX=True)
        morph_ok = SimpleNamespace(
            ENABLE_STRESS_DIR_M_SMOOTH=True,
            STRESS_SMOOTH_HOPS=4,
            STRESS_SMOOTH_ITERS=6,
            STRESS_SMOOTH_FACTOR=0.45,
        )
        morph_c3 = SimpleNamespace(
            ENABLE_STRESS_DIR_M_SMOOTH=True,
            STRESS_SMOOTH_HOPS=3,
            STRESS_SMOOTH_ITERS=3,
            STRESS_SMOOTH_FACTOR=0.35,
        )
        ube_bc.check_canary2_config(conv, morph_ok)
        with self.assertRaises(ValueError):
            ube_bc.check_canary2_config(conv, morph_c3)

    def test_matched_pose_score_and_scorecard_warning(self):
        # Simple synthetic plane body facing +Y, cloth patch in front at y=0.5
        body_v = np.array([
            [-2.0, 0.0, -2.0],
            [2.0, 0.0, -2.0],
            [2.0, 0.0, 2.0],
            [-2.0, 0.0, 2.0],
        ], dtype=np.float64)
        body_t = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        cloth_v = body_v.copy()
        cloth_v[:, 1] = 0.5
        cloth_t = body_t.copy()

        rest_surf = Metrics.prepare_body_surface(body_v, body_t)
        pose_specs = [
            {"pose_key": "WinterOnBustier@1", "weights": {"S": 1.0}},
            {"pose_key": "PlusOnBaphomet@1", "weights": {"S": 0.5}},
        ]
        pose_surfs = {p["pose_key"]: rest_surf for p in pose_specs}
        orig_fields = {"S": np.zeros_like(cloth_v)}
        conv_fields = {"S": np.tile(np.array([0.0, 2.0, 0.0]), (len(cloth_v), 1))}

        res = matched_diag.score_matched_poses(
            Metrics, cloth_v, cloth_t, conv_fields, orig_fields,
            rest_surf, pose_specs, pose_surfs, MorphEngine.stack_weighted_deltas,
        )
        self.assertEqual(res["WinterOnBustier@1"]["float_n"], 4)
        self.assertAlmostEqual(res["WinterOnBustier@1"]["grow"], 2.0, places=3)
        self.assertEqual(res["PlusOnBaphomet@1"]["float_n"], 0)
        self.assertAlmostEqual(res["PlusOnBaphomet@1"]["grow"], 1.0, places=3)

        with tempfile.TemporaryDirectory() as td:
            sc = Path(td) / "scorecard.json"
            sc.write_text(json.dumps({
                "fingerprint": {"config_hash": "abc"},
                "records": [{
                    "sliderset": "Steel",
                    "shape": "Breastplate (Bouncy)",
                    "pose_key": "PlusOnBaphomet@1",
                    "float_n": 109,
                    "grow": 1.772,
                    "per_pose": [
                        {"pose_key": "WinterOnBustier@1", "pen_confirmed": 24, "pen_tris": 5, "body_poke": 63, "spike_verts": 88, "fold_tris": 63, "crush": 3, "smear": 10, "pen_max": 3.81, "worst_edge_stretch": 2.0},
                        {"pose_key": "PlusOnBaphomet@1", "pen_confirmed": 29, "pen_tris": 6, "body_poke": 167, "spike_verts": 50, "fold_tris": 89, "crush": 9, "smear": 11, "pen_max": 3.24, "worst_edge_stretch": 2.1},
                    ],
                }],
            }), encoding="utf-8")
            fake_bench = SimpleNamespace(_resolve_run_file=lambda _ref: str(sc))
            rows, warns = matched_diag.inspect_scorecards(
                [("C2", str(sc))], fake_bench, ("WinterOnBustier@1", "PlusOnBaphomet@1"), ("Breastplate",)
            )
            by_pose = {r["pose_key"]: r for r in rows}
            self.assertIsNone(by_pose["WinterOnBustier@1"]["float_n"])
            self.assertIsNone(by_pose["WinterOnBustier@1"]["grow"])
            self.assertFalse(by_pose["WinterOnBustier@1"]["has_exact_float_grow"])
            self.assertEqual(by_pose["PlusOnBaphomet@1"]["float_n"], 109)
            self.assertTrue(by_pose["PlusOnBaphomet@1"]["has_exact_float_grow"])
            self.assertEqual(len(warns), 1)


if __name__ == "__main__":
    unittest.main()
