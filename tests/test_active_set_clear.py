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

    def test_clean_room_imports_only(self):
        src = open("ActiveSetClear.py", encoding="utf-8").read()
        self.assertNotIn("import bench", src)
        self.assertNotIn("from bench", src)
        self.assertNotIn("import tools", src)
        self.assertNotIn("from tools", src)


if __name__ == "__main__":
    unittest.main()
