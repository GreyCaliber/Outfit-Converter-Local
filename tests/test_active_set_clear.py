import unittest

import numpy as np

import ActiveSetClear as asc
from bench import Metrics


class TestActiveSetClearFoldCrushGuard(unittest.TestCase):
    def _two_tri_strip(self):
        verts = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [1.0, 1.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([
            [0, 1, 2],
            [1, 3, 2],
        ], dtype=np.int32)
        return verts, tris

    def test_min_scales_matches_judge(self):
        rest, tris = self._two_tri_strip()
        posed = rest.copy()
        posed[3] = [0.25, 0.35, 0.1]
        topo = asc._precompute_fold_crush_topo(rest, tris)
        got = asc._tri_min_scales_batch(posed, tris, topo["a0"], topo["b0"], topo["c0"])
        _, exp = Metrics.deformation_scales(rest, posed, tris)
        np.testing.assert_allclose(got, exp, atol=1e-12)

    def test_rejects_new_fold_allows_gentle_shift(self):
        rest, tris = self._two_tri_strip()
        topo = asc._precompute_fold_crush_topo(rest, tris)
        members = np.array([3], dtype=np.int32)
        inc_tris = sorted({ti for m in members.tolist() for ti in topo["inc_tris"][m]})

        gentle = [rest[members] + np.array([[0.0, 0.0, 0.2]])]
        ok, reason = asc._fold_crush_ok(topo, gentle, [rest], [rest], members, inc_tris)
        self.assertTrue(ok)
        self.assertIsNone(reason)

        # Fold vertex 3 straight over diagonal (1, 2) onto (-0.5, -0.5, -0.1) so dihedral creases > 100 deg.
        folded = [np.array([[-0.5, -0.5, -0.1]], dtype=np.float64)]
        ok, reason = asc._fold_crush_ok(topo, folded, [rest], [rest], members, inc_tris)
        self.assertFalse(ok)
        self.assertEqual(reason, "fold")

        posed_fold = rest.copy()
        posed_fold[3] = folded[0][0]
        self.assertGreater(Metrics.compute_folds(rest, posed_fold, tris, min_dev=0.0)["fold_tris"], 0)

    def test_rejects_new_crush(self):
        rest, tris = self._two_tri_strip()
        topo = asc._precompute_fold_crush_topo(rest, tris)
        members = np.array([3], dtype=np.int32)
        inc_tris = sorted({ti for m in members.tolist() for ti in topo["inc_tris"][m]})

        # Push vertex 3 almost onto diagonal (1, 2) so triangle 1 collapses (s_min < 0.2).
        crushed = [np.array([[0.55, 0.55, 0.0]], dtype=np.float64)]
        ok, reason = asc._fold_crush_ok(topo, crushed, [rest], [rest], members, inc_tris)
        self.assertFalse(ok)
        self.assertEqual(reason, "crush")

    def test_rejects_area_collapse(self):
        rest, tris = self._two_tri_strip()
        topo = asc._precompute_fold_crush_topo(rest, tris)
        members = np.array([3], dtype=np.int32)
        inc_tris = sorted({ti for m in members.tolist() for ti in topo["inc_tris"][m]})

        # Collinear with edge (1, 2).
        collapsed = [np.array([[0.5, 0.5, 0.0]], dtype=np.float64)]
        ok, reason = asc._fold_crush_ok(topo, collapsed, [rest], [rest], members, inc_tris)
        self.assertFalse(ok)
        self.assertEqual(reason, "crush")

    def test_prepared_patch_matches_fold_crush_ok_and_caches_ref_folds(self):
        rest, tris = self._two_tri_strip()
        topo = asc._precompute_fold_crush_topo(rest, tris)
        members = np.array([3], dtype=np.int32)
        inc_tris = sorted({ti for m in members.tolist() for ti in topo["inc_tris"][m]})
        patch = asc._prepare_fold_crush_patch(topo, [rest], [rest], members, inc_tris)
        self.assertIsNone(patch["poses"][0]["f_ref_both"])

        cases = [
            [rest[members] + np.array([[0.0, 0.0, 0.2]])],
            [np.array([[-0.5, -0.5, -0.1]], dtype=np.float64)],
            [np.array([[0.55, 0.55, 0.0]], dtype=np.float64)],
            [np.array([[0.5, 0.5, 0.0]], dtype=np.float64)],
        ]
        for cand in cases:
            self.assertEqual(
                asc._fold_crush_ok_prepared(patch, cand),
                asc._fold_crush_ok(topo, cand, [rest], [rest], members, inc_tris),
            )
        self.assertIsNotNone(patch["poses"][0]["f_ref_both"])

    def test_group_edit_empties_slider_matches_full_copy(self):
        members = np.array([1], dtype=np.int32)
        outside = np.array([True, False, True], dtype=bool)
        cases = [
            (np.zeros((3, 3), dtype=np.float32), np.array([0.001, 0.0, 0.0])),
            (np.array([[0.0, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), np.array([-0.009, 0.0, 0.0])),
            (np.array([[0.001, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), np.array([-0.009, 0.0, 0.0])),
            (np.array([[0.05, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), np.array([-0.009, 0.0, 0.0])),
            (np.array([[np.nan, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), np.array([-0.009, 0.0, 0.0])),
            (np.array([[0.0, 0.0, 0.0], [0.01, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), np.array([0.0, 0.0, 0.0])),
        ]
        for cur_f, dv in cases:
            exp = False
            if np.any(cur_f != 0):
                trial = cur_f.astype(np.float64).copy()
                trial[members] += dv[None, :]
                exp = float(np.max(np.abs(trial))) <= 2e-3
            got1, cache = asc._group_edit_empties_slider(cur_f, members, dv, outside, cached_out=None)
            got2, _ = asc._group_edit_empties_slider(cur_f, members, dv, outside, cached_out=cache)
            self.assertEqual(got1, exp)
            self.assertEqual(got2, exp)

    def test_build_guard_schedule_deterministic_key_order(self):
        poses_a = [
            {"name": "BustierXL", "weights": {"ZSlider": 1.0, "ASlider": 0.5}},
            {"name": "WinterOnBustier", "weights": {"MSlider": 0.8, "ASlider": 1.0}},
        ]
        poses_b = [
            {"name": "BustierXL", "weights": {"ASlider": 0.5, "ZSlider": 1.0}},
            {"name": "WinterOnBustier", "weights": {"ASlider": 1.0, "MSlider": 0.8}},
        ]
        ga = asc.build_guard_schedule(poses_a)
        gb = asc.build_guard_schedule(poses_b)
        ramps_a = [list(g["weights"].keys()) for g in ga if g["pose_key"].startswith("WinterRamp@")]
        ramps_b = [list(g["weights"].keys()) for g in gb if g["pose_key"].startswith("WinterRamp@")]
        self.assertEqual(ramps_a, ramps_b)
        for keys in ramps_a:
            self.assertEqual(keys, sorted(keys))

    def test_clean_room_imports_only(self):
        src = open("ActiveSetClear.py", encoding="utf-8").read()
        self.assertNotIn("import bench", src)
        self.assertNotIn("from bench", src)
        self.assertNotIn("import tools", src)
        self.assertNotIn("from tools", src)


if __name__ == "__main__":
    unittest.main()
