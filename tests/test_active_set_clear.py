from types import SimpleNamespace
import unittest
from types import SimpleNamespace

import numpy as np

import ActiveSetClear as asc
from bench import Metrics


class TestClearanceTrials(unittest.TestCase):
    def test_plus_can_drive_repairs_with_protected_contributions(self):
        tris = np.array([[0, 1, 2]])
        body = np.array([[-4., -4., 0.], [4., -4., 0.], [0., 5., 0.]])
        verts = np.array([[0., 0., .15], [1., 0., .15], [0., 1., .15]])
        sg = SimpleNamespace(verts=verts, tris=tris, normals=None, binding={}, is_body=False,
                             topo={"rigid_charms": []})
        engine = SimpleNamespace(
            ref=SimpleNamespace(base_verts=body, base_tri_arr=tris, body_eval_deltas={}),
            _get_cleav_knot_mask=lambda *_: None, _get_cleav_ribbon_mask=lambda *_: None,
            _get_cleav_bridge_components=lambda *_: (None, []), _get_tube_couples=lambda *_: None)
        fields = {"Primary": np.tile([0., 0., -.04], (3, 1)),
                  "SSBBW WGBelly": np.tile([0., 0., -2.75], (3, 1))}
        weights = {"Primary": 2., "SSBBW WGBelly": .08}
        def stack(d, w, v):
            return sum((w.get(k, 0) * x for k, x in d.items()), np.zeros_like(v))
        for trial, name, repaired in (("C4b", "PlusOnBaphomet", False),
                                      ("C4c", "PlusOnBaphomet", True),
                                      ("C4d", "PlusOnBaphomet", True),
                                      ("C4c", "DevourmentBelly", False)):
            with self.subTest(trial=trial, pose=name):
                out, stats = asc.apply_active_set_clear(
                    engine, sg, fields, set(fields), [{"name": name, "weights": weights}],
                    stack, trial=trial)
                self.assertEqual(stats["changed"], int(repaired))
                np.testing.assert_array_equal(out["SSBBW WGBelly"], fields["SSBBW WGBelly"])
                posed = verts + stack(out, weights, verts)
                np.testing.assert_allclose(posed[:, 2], asc.TARGET_CLEAR if repaired else -.15, atol=1e-6)

    def test_plus_cap_can_limit_an_otherwise_feasible_step(self):
        counters = dict(buried=0, float_watch=0, caps=0, tight=0, limiting=0)
        delta = asc._solve_group_lp(
            np.array([[-.4], [1.]]), np.array([[[0., 0., 1.]]] * 2),
            np.ones((2, 1)), False, [False, False], plus_poses={0, 1}, plus_lp=counters)
        self.assertAlmostEqual(delta[0, 2], .10)
        self.assertEqual(counters, dict(buried=1, float_watch=1, caps=1, tight=1, limiting=1))

    def test_incident_faces_recover_long_triangle_missed_by_centroids(self):
        verts = [[0, 0, 0], [15, 0, 0], [0, 1, 0]]
        for x in np.linspace(-.5, -1.7, 16):
            verts.extend([[x, 0, .3], [x + .05, 0, .3], [x, .1, .3]])
        tris = np.arange(len(verts)).reshape(-1, 3)
        surface = asc.prepare_surface(verts, tris)
        pts = np.array([[.02, .02, .1], [.02, .02, -.1]])
        old = asc.query_signed_distance(pts, surface, k_vert=0)
        self.assertLess(old["signed_dist"][0], 0)
        for k in (1, 4):
            got = asc.query_signed_distance(pts, surface, k_vert=k)
            ref = Metrics.query_signed_distance(pts, Metrics.prepare_body_surface(verts, tris), k_vert=k)
            np.testing.assert_array_equal(got["nearest_tri"], ref["nearest_tri"])
            np.testing.assert_allclose(got["signed_dist"], ref["signed_dist"])

    def test_incident_face_order_padding_and_high_valence(self):
        tris = np.array([[0, i, i + 1] for i in range(1, 13)])
        faces = asc._incident_faces(15, tris)
        np.testing.assert_array_equal(faces[0], np.arange(10))
        np.testing.assert_array_equal(faces[14], -np.ones(10))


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

    def test_build_tier3_mask_separates_plus_pose_from_protected_sliders(self):
        stress_poses = [
            {"name": "BustierXL", "weights": {"Editable": 0.5}, "targets": {"Editable"}},
            {"name": "WinterOnBustier", "weights": {"Editable": 1.0}, "targets": {"Editable"}},
            {
                "name": "PlusOnBaphomet",
                "weights": {"Editable": 1.0, "Giant belly (coldsteelj)": 0.08, "SSBBW WGBelly": 0.08},
                "targets": {"Editable"},
            },
            {
                "name": "DevourmentBelly",
                "weights": {"Giant belly (coldsteelj)": 1.03, "SSBBW WGBelly": 0.80},
                "targets": {"Giant belly (coldsteelj)", "SSBBW WGBelly"},
            },
        ]
        guards = asc.build_guard_schedule(stress_poses)
        excluded = asc.tier3_sliders(stress_poses)
        by_key_old = {g["pose_key"]: bool(m) for g, m in zip(guards, asc._build_tier3_mask(guards, excluded, pose_level_tier3=False))}
        by_key_new = {g["pose_key"]: bool(m) for g, m in zip(guards, asc._build_tier3_mask(guards, excluded, pose_level_tier3=True))}

        for pk in ("PlusOnBaphomet@1", "PlusScale@0.5", "PlusScale@0.75"):
            self.assertTrue(by_key_old[pk])
            self.assertFalse(by_key_new[pk])
        self.assertTrue(by_key_new["Tier3:DevourmentBelly@1"])

    def test_plus_pose_with_protected_slider_clears_without_editing_tier3(self):
        body_verts = np.array([
            [-5.0, -5.0, 0.0],
            [5.0, -5.0, 0.0],
            [-5.0, 5.0, 0.0],
            [5.0, 5.0, 0.0],
        ], dtype=np.float64)
        body_tris = np.array([[0, 1, 2], [1, 3, 2]], dtype=np.int32)
        body_norms = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (4, 1))
        ref = SimpleNamespace(
            base_verts=body_verts,
            base_tri_arr=body_tris,
            base_normals=body_norms,
            body_eval_deltas={},
        )
        engine = SimpleNamespace(
            ref=ref,
            _get_tube_couples=lambda *a, **k: None,
            _get_cleav_knot_mask=lambda *a, **k: None,
            _get_cleav_ribbon_mask=lambda *a, **k: None,
            _get_cleav_bridge_components=lambda *a, **k: (None, []),
            _front_chest_mask=lambda v: np.zeros(len(v), dtype=bool),
        )
        cloth_verts = np.array([
            [0.0, 0.0, 0.05],
            [1.0, 0.0, 0.05],
            [0.0, 1.0, 0.05],
        ], dtype=np.float64)
        cloth_tris = np.array([[0, 1, 2]], dtype=np.int32)
        cloth_norms = np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float64), (3, 1))
        sg = SimpleNamespace(
            is_body=False,
            verts=cloth_verts,
            tris=cloth_tris,
            normals=cloth_norms,
            topo={},
            binding={},
        )
        protected_delta = np.tile(np.array([[0.0, 0.0, -2.5]], dtype=np.float32), (3, 1))
        zero_delta = np.zeros((3, 3), dtype=np.float32)
        shape_deltas = {
            "Editable": zero_delta.copy(),
            "SSBBW WGBelly": protected_delta.copy(),
            "Giant belly (coldsteelj)": zero_delta.copy(),
        }
        stress_poses = [
            {
                "name": "PlusOnBaphomet",
                "weights": {"Editable": 1.0, "Giant belly (coldsteelj)": 0.08, "SSBBW WGBelly": 0.08},
                "targets": {"Editable"},
            },
            {
                "name": "DevourmentBelly",
                "weights": {"Giant belly (coldsteelj)": 1.03, "SSBBW WGBelly": 0.80},
                "targets": {"Giant belly (coldsteelj)", "SSBBW WGBelly"},
            },
        ]

        def stack_weighted(fields, weights, verts):
            out = np.zeros((len(verts), 3), dtype=np.float32)
            for k in sorted(weights):
                if k in fields:
                    out += np.float32(weights[k]) * fields[k]
            return out

        out_off, stats_off = asc.apply_active_set_clear(
            engine, sg, shape_deltas, {"Editable"}, stress_poses, stack_weighted, pose_level_tier3=False,
        )
        self.assertEqual(stats_off["solved"], 0)
        self.assertEqual(stats_off["changed"], 0)
        np.testing.assert_array_equal(out_off["Editable"], zero_delta)

        out_on, stats_on = asc.apply_active_set_clear(
            engine, sg, shape_deltas, {"Editable"}, stress_poses, stack_weighted, pose_level_tier3=True,
        )
        self.assertGreater(stats_on["solved"], 0)
        self.assertGreater(stats_on["changed"], 0)
        # Protected Tier 3 sliders stay byte-identical while their -0.20 displacement drove the edit.
        np.testing.assert_array_equal(out_on["SSBBW WGBelly"], protected_delta)
        np.testing.assert_array_equal(out_on["Giant belly (coldsteelj)"], zero_delta)
        posed_plus = cloth_verts + stack_weighted(out_on, stress_poses[0]["weights"], cloth_verts)
        self.assertTrue(np.all(posed_plus[:, 2] >= asc.TARGET_CLEAR - 1e-3))

    def test_clean_room_imports_only(self):
        with open("ActiveSetClear.py", encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("import bench", src)
        self.assertNotIn("from bench", src)
        self.assertNotIn("import tools", src)
        self.assertNotIn("from tools", src)


if __name__ == "__main__":
    unittest.main()
