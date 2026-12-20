"""Synthetic tests for P19 paired stress-redistribution shadow trials."""
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix

ROOT = Path(__file__).resolve().parents[1]
TOOLS = str(ROOT / "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

if "MorphEngine" not in sys.modules:
    pyn = ModuleType("pyn")
    pyn.pynifly = ModuleType("pyn.pynifly")
    sys.modules.update({"pyn": pyn, "pyn.pynifly": pyn.pynifly, "pynifly": pyn.pynifly})

import MorphEngine  # noqa: E402
import ws5_stress_redistribution as p19  # noqa: E402


def _make_synthetic_case():
    verts = np.array([
        [-1.0, 2.0, 10.0],
        [0.0, 2.5, 10.0],
        [1.0, 2.0, 10.0],
        [-0.5, 2.0, 11.0],
        [0.5, 2.0, 11.0],
    ], dtype=np.float32)
    normals = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(verts), 1))
    tris = np.array([[0, 1, 3], [1, 2, 4], [1, 4, 3]], dtype=np.int32)
    adj = np.array([
        [0, 1, 0, 1, 0],
        [1, 0, 1, 1, 1],
        [0, 1, 0, 0, 1],
        [1, 1, 0, 0, 1],
        [0, 1, 1, 1, 0],
    ], dtype=np.float32)
    deg = adj.sum(axis=1)
    adj_norm = csr_matrix(adj / deg[:, None])
    topo = dict(
        adj_norm=adj_norm, deg=deg,
        edges_u=np.array([0, 1, 0, 1, 1, 2, 3], dtype=np.int32),
        edges_v=np.array([1, 2, 3, 3, 4, 4, 4], dtype=np.int32),
        seam_flat_idx=None,
        seam_group_id=None,
        seam_counts=None,
    )
    binding = dict(
        base_signed=np.zeros(len(verts), dtype=np.float32),
        base_dist=np.full(len(verts), 0.2, dtype=np.float32),
        max_dot=np.ones(len(verts), dtype=np.float32),
        target_clearance=np.full(len(verts), 0.1, dtype=np.float32),
        active_charms=[],
        _svec_cache={
            "S1": np.array([[0, 1, 0], [0, 1, 0], [0, 0, 0], [0, 1, 0], [0, 0, 0]], dtype=np.float32),
            "S2": np.array([[0, 0, 0], [0, 0.2, 0], [0, 1, 0], [0, 0, 0], [0, 1, 0]], dtype=np.float32),
        },
    )
    ref = SimpleNamespace(
        chest_z_min=8.0,
        slider_deltas={
            "S1": np.zeros((len(verts), 3), dtype=np.float32),
            "S2": np.zeros((len(verts), 3), dtype=np.float32),
        },
    )
    return verts, normals, tris, topo, binding, ref


class _FakeEngine:
    def __init__(self, ref, margin=0.46, single_margin=0.30, normal_threshold=0.0):
        self.ref = ref
        self.margin = margin
        self.single_margin = single_margin
        self.normal_threshold = normal_threshold
        self.last_modified_sliders = frozenset()
        self.last_final_check = None
        self._push_calls = 0

    def _get_cleav_knot_mask(self, v, topo):
        return np.zeros(len(v), dtype=bool)

    def _get_cleav_bridge_components(self, v, topo):
        return np.zeros(len(v), dtype=bool), []

    def _get_wrap_mask(self, v, deltas):
        return np.zeros(len(v), dtype=bool)

    def _get_stress_pose_body(self, pose_key, pose_weights):
        return None

    def _get_tube_couples(self, v, topo, binding, armor_normals=None):
        return None

    def _compute_pushout_vector(self, v, n, t, topo, binding, body, cur, **kwargs):
        self._push_calls += 1
        if kwargs.get("num_iters") == 1 or self._push_calls > 1:
            return np.zeros_like(v), 0
        push = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(v), 1))
        return push, len(v)

    def _front_chest_mask(self, v, x_limit=4.5):
        return np.abs(v[:, 0]) < x_limit

    def solve_cleavage_bridge(self, v, d, topo, **kwargs):
        return d

    def _limit_pose_spikes(self, *args, **kwargs):
        return set()


class TestP19StressRedistribution(unittest.TestCase):
    def test_h9b_shadow_matches_morph_engine_bitwise(self):
        verts, normals, tris, topo, binding_a, ref = _make_synthetic_case()
        binding_b = dict(binding_a, _svec_cache={k: v.copy() for k, v in binding_a["_svec_cache"].items()})
        deltas_a = {"S1": np.zeros_like(verts), "S2": np.zeros_like(verts)}
        deltas_b = {"S1": np.zeros_like(verts), "S2": np.zeros_like(verts)}
        weights = {"S1": 1.2, "S2": 0.4}

        eng_a = _FakeEngine(ref)
        eng_b = _FakeEngine(ref)
        shadow = p19.make_shadow_calibrate(MorphEngine, "h9b")

        res_a = MorphEngine.MorphConformEngine.calibrate_stacked_stress_pose(
            eng_a, verts, normals, tris, topo, binding_a, deltas_a, "BustierXL", weights, ["S1", "S2"],
        )
        res_b = shadow(
            eng_b, verts, normals, tris, topo, binding_b, deltas_b, "BustierXL", weights, ["S1", "S2"],
        )
        self.assertEqual(res_a, res_b)
        for s in ("S1", "S2"):
            self.assertEqual(deltas_a[s].tobytes(), deltas_b[s].tobytes())

    def test_uniform_w_eliminates_per_vertex_switching_and_preserves_push(self):
        verts, normals, tris, topo, binding, _ = _make_synthetic_case()
        a_mat = np.array([
            [1.0, 0.0],
            [1.0, 0.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [0.0, 1.0],
        ], dtype=np.float32)
        w_arr = np.array([1.2, 0.4], dtype=np.float32)
        push = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(verts), 1))
        mask = np.zeros(len(verts), dtype=bool)
        scales = p19.redistribution_scales(
            a_mat, w_arr, push, ["S1", "S2"], topo, "uniform_w",
            [], [], [], 0.0, 0.0, 0.0, mask, mask, mask,
        )
        # All vertices get identical w/sum(w^2) weights and reconstruct push exactly.
        expected = w_arr / float(np.sum(w_arr ** 2))
        np.testing.assert_allclose(scales, np.tile(expected, (len(verts), 1)), rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(scales @ w_arr, np.ones(len(verts)), rtol=1e-6, atol=1e-6)

    def test_smooth_a8_damps_neighbor_jumps_and_preserves_push(self):
        verts, normals, tris, topo, _, _ = _make_synthetic_case()
        a_mat = np.array([
            [1.0, 0.0],
            [1.0, 0.0],
            [0.0, 1.0],
            [1.0, 0.0],
            [0.0, 1.0],
        ], dtype=np.float32)
        w_arr = np.array([1.2, 0.4], dtype=np.float32)
        push = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(verts), 1))
        mask = np.zeros(len(verts), dtype=bool)
        s_h9b = p19.redistribution_scales(
            a_mat, w_arr, push, ["S1", "S2"], topo, "h9b",
            [], [], [], 0.0, 0.0, 0.0, mask, mask, mask,
        )
        s_a8 = p19.redistribution_scales(
            a_mat, w_arr, push, ["S1", "S2"], topo, "smooth_a8",
            [], [], [], 0.0, 0.0, 0.0, mask, mask, mask,
        )
        # Total variance across connected edges is strictly smaller under 8-pass smoothing.
        u, v = topo["edges_u"], topo["edges_v"]
        var_h9b = float(np.sum((s_h9b[u] - s_h9b[v]) ** 2))
        var_a8 = float(np.sum((s_a8[u] - s_a8[v]) ** 2))
        self.assertLess(var_a8, var_h9b)
        np.testing.assert_allclose(s_a8 @ w_arr, np.ones(len(verts)), rtol=1e-5, atol=1e-5)

    def test_first_only_dispatches_only_first_calibration(self):
        calls = []

        class _Converter:
            ENABLE_COARSE_STRETCH_FIX = False
            STRETCH_LIMIT_RATIO = 0.0
            STRESS_TARGET_MIN_WEIGHT = 0.1
            MorphConformEngine = _FakeEngine

            @staticmethod
            def run_stress_rounds(local, sg, out, editable, stress, ver, seen):
                for idx in range(3):
                    local.calibrate_stacked_stress_pose(
                        sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, out,
                        f"P{idx}", {"S1": 1.0}, ["S1"],
                    )
                return 0, 0

        verts, normals, tris, topo, binding, ref = _make_synthetic_case()
        sg = SimpleNamespace(verts=verts, normals=normals, tris=tris, topo=topo, binding=binding)
        eng = _FakeEngine(ref)

        def fake_shadow_factory(morph, mode, blocked=None, isotropic_clip=False, tube_exempt_fix=False):
            def inner(self, *args, **kwargs):
                calls.append(("shadow", args[6]))
                return 0, 0
            return inner

        def fake_orig(self, *args, **kwargs):
            calls.append(("orig", args[6]))
            return 0, 0

        with patch.object(p19, "make_shadow_calibrate", side_effect=fake_shadow_factory), \
             patch.object(_FakeEngine, "calibrate_stacked_stress_pose", new=fake_orig, create=True):
            _, count = p19.replay_with_mode(
                _Converter, MorphEngine, eng, sg, {"S1": np.zeros_like(verts)}, {"S1"}, [],
                mode="uniform_w", first_only=True,
            )
        self.assertEqual(count, 3)
        self.assertEqual(calls, [("shadow", "P0"), ("orig", "P1"), ("orig", "P2")])

    def test_compact_table_is_short(self):
        summary = {m: 10 for m in p19.SUM_MEASURES}
        summary.update(pen_max=0.5, pen_p99=0.4, worst_edge_stretch=4.2)
        result = dict(
            mode="uniform_w", first_only=False, calibration_calls=4,
            changed_sliders=["S1"], outcome_tag="shadow_pass",
            h9b_summary=summary, candidate_summary=summary,
            judge_regressions={},
            raw_vertex_audit=dict(new_raw_vertex_confirmed=0, tucked_vertex_depth_worsened=0),
            individual_slider_geometry_regressions={},
            tier3_changes_suppressed=[],
        )
        block = p19.format_compact_table("P19a", result)
        self.assertLessEqual(len(block.splitlines()), 14)

    def test_global_a_w_and_global_pos_eliminate_switching_and_preserve_push(self):
        verts, normals, tris, topo, _, _ = _make_synthetic_case()
        a_mat = np.array([
            [1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
        ], dtype=np.float32)
        w_arr = np.array([1.2, 0.4, 0.8], dtype=np.float32)
        push = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(verts), 1))
        mask = np.zeros(len(verts), dtype=bool)
        s_g = p19.redistribution_scales(
            a_mat, w_arr, push, ["S1", "S2", "S3"], topo, "global_a_w",
            [], [], [], 0.0, 0.0, 0.0, mask, mask, mask,
        )
        s_pos = p19.redistribution_scales(
            a_mat, w_arr, push, ["S1", "S2", "S3"], topo, "uniform_w_global_pos",
            [], [], [], 0.0, 0.0, 0.0, mask, mask, mask,
        )
        for scales in (s_g, s_pos):
            # Identical row across all pushed vertices (zero per-vertex switching).
            np.testing.assert_allclose(scales, np.tile(scales[0], (len(verts), 1)), rtol=1e-6, atol=1e-6)
            # Zero share given to unaligned slider S3.
            self.assertEqual(float(np.abs(scales[:, 2]).max()), 0.0)
            # Exact training-pose push reconstruction.
            np.testing.assert_allclose(scales @ w_arr, np.ones(len(verts)), rtol=1e-6, atol=1e-6)
        # global_a_w favors higher-mean-alignment S1 more strongly than binary uniform_w_global_pos.
        self.assertGreater(s_g[0, 0] / s_g[0, 1], s_pos[0, 0] / s_pos[0, 1])

    def test_exclude_tier3_omits_blocked_sliders_from_calibration(self):
        verts, normals, tris, topo, binding, ref = _make_synthetic_case()
        binding["_svec_cache"]["BVoreL"] = np.zeros_like(verts)
        ref.slider_deltas["BVoreL"] = np.zeros_like(verts)
        deltas = {
            "S1": np.zeros_like(verts),
            "S2": np.zeros_like(verts),
            "BVoreL": np.zeros_like(verts),
        }
        weights = {"S1": 1.2, "S2": 0.4, "BVoreL": 1.0}
        eng = _FakeEngine(ref)
        shadow = p19.make_shadow_calibrate(MorphEngine, "uniform_w", blocked={"BVoreL"})
        shadow(eng, verts, normals, tris, topo, binding, deltas, "BustierXL", weights, ["S1", "S2", "BVoreL"])
        self.assertEqual(float(np.abs(deltas["BVoreL"]).max()), 0.0)
        self.assertNotIn("BVoreL", eng.last_modified_sliders)
        # Remaining editable sliders reconstruct the exact synthetic [0, 0.5, 0] push.
        stacked = weights["S1"] * deltas["S1"] + weights["S2"] * deltas["S2"]
        expected = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(verts), 1))
        np.testing.assert_allclose(stacked, expected, rtol=1e-5, atol=1e-5)

    def test_region_w_routes_by_anatomical_group_and_preserves_push(self):
        verts, normals, tris, topo, _, _ = _make_synthetic_case()
        eligible = ["Breasts", "BigBelly", "BigTorso"]
        w_arr = np.array([1.2, 0.8, 0.5], dtype=np.float32)
        a_mat = np.zeros((len(verts), 3), dtype=np.float32)
        push = np.tile(np.array([[0.0, 0.5, 0.0]], dtype=np.float32), (len(verts), 1))
        on_chest = np.array([True, True, False, False, False])
        on_belly = np.array([False, False, True, True, False])
        on_back = np.array([False, False, False, False, True])
        # Disconnected graph: pure unblended per-region ownership check.
        scales_disc = p19.redistribution_scales(
            a_mat, w_arr, push, eligible, None, "region_w",
            ["Breasts"], ["BigBelly"], ["BigTorso"],
            float(w_arr[0] ** 2), float(w_arr[1] ** 2), float(w_arr[2] ** 2),
            on_chest, on_belly, on_back,
        )
        np.testing.assert_allclose(scales_disc @ w_arr, np.ones(len(verts)), rtol=1e-6, atol=1e-6)
        self.assertGreater(scales_disc[0, 0], 0.0)
        self.assertEqual(scales_disc[0, 1], 0.0)
        self.assertGreater(scales_disc[2, 1], 0.0)
        self.assertEqual(scales_disc[2, 0], 0.0)
        self.assertGreater(scales_disc[4, 2], 0.0)
        self.assertEqual(scales_disc[4, 0], 0.0)
        # Connected graph: exact push reconstruction preserved after 8-pass region smoothing.
        scales_smooth = p19.redistribution_scales(
            a_mat, w_arr, push, eligible, topo, "region_w",
            ["Breasts"], ["BigBelly"], ["BigTorso"],
            float(w_arr[0] ** 2), float(w_arr[1] ** 2), float(w_arr[2] ** 2),
            on_chest, on_belly, on_back,
        )
        np.testing.assert_allclose(scales_smooth @ w_arr, np.ones(len(verts)), rtol=1e-6, atol=1e-6)
        # Empty group falls back to uniform_w across all eligible sliders.
        scales_fb = p19.redistribution_scales(
            a_mat, w_arr, push, eligible, None, "region_w",
            [], ["BigBelly"], ["BigTorso"],
            0.0, float(w_arr[1] ** 2), float(w_arr[2] ** 2),
            on_chest, on_belly, on_back,
        )
        expected_u = w_arr / float(np.sum(w_arr ** 2))
        np.testing.assert_allclose(scales_fb[0], expected_u, rtol=1e-6, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
