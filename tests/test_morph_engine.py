import os
import sys
import types
import unittest

try:
    import numpy as np
    from scipy.spatial import cKDTree
    HAS_NUMPY = True
except Exception:
    HAS_NUMPY = False

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if HAS_NUMPY:
    import MorphEngine


def _make_grid_patch(nx=5, ny=5, spacing_x=1.5, spacing_y=1.5, z_val=10.0, y_shift=0.0):
    xs = np.linspace(-(nx - 1) * spacing_x * 0.5, (nx - 1) * spacing_x * 0.5, nx, dtype=np.float32)
    ys = np.linspace(-(ny - 1) * spacing_y * 0.5, (ny - 1) * spacing_y * 0.5, ny, dtype=np.float32) + y_shift
    verts = []
    for y in ys:
        for x in xs:
            verts.append([x, y, z_val])
    verts = np.array(verts, dtype=np.float32)
    tris = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b = a + 1
            c = a + nx
            d = c + 1
            tris.append([a, b, d])
            tris.append([a, d, c])
    tris = np.array(tris, dtype=np.int32)
    norms = MorphEngine.compute_mesh_normals(verts, tris)
    return verts, norms, tris


def _make_synthetic_engine(body_base, body_morphed, body_tris):
    body_norms = MorphEngine.compute_mesh_normals(body_morphed, body_tris)
    base_tri_centers = (
        (body_base[body_tris[:, 0]] + body_base[body_tris[:, 1]] + body_base[body_tris[:, 2]]) / 3.0
    ).astype(np.float32)
    ref = types.SimpleNamespace(
        base_verts=body_base.astype(np.float32),
        base_normals=MorphEngine.compute_mesh_normals(body_base, body_tris),
        base_tri_arr=body_tris.astype(np.int32),
        base_tri_centers=base_tri_centers,
        fwd_dir=np.array([0.0, 0.0, 1.0], dtype=np.float32),
        chest_z_min=-100.0,
        chest_z_max=-90.0,
        chest_fwd_min=-100.0,
        tri_zones=np.zeros(len(body_tris), dtype=np.int32),
        extremity_zone_list=[],
        z_min=-200.0,
        z_max=200.0,
    )
    tri_v0 = body_morphed[body_tris[:, 0]]
    tri_v1 = body_morphed[body_tris[:, 1]]
    tri_v2 = body_morphed[body_tris[:, 2]]
    tri_centers = ((tri_v0 + tri_v1 + tri_v2) / 3.0).astype(np.float32)
    tri_face_norms = MorphEngine.normalize_rows(np.cross(tri_v1 - tri_v0, tri_v2 - tri_v0)).astype(np.float32)
    local_disp = np.linalg.norm(body_morphed - body_base, axis=1).astype(np.float32)
    tri_disp = np.max(local_disp[body_tris], axis=1).astype(np.float32)
    tri_tree = cKDTree(tri_centers, balanced_tree=False)
    swell_mask = tri_disp > 2.0
    swell_tree = cKDTree(tri_centers[swell_mask], balanced_tree=False) if np.any(swell_mask) else None

    eng = MorphEngine.MorphConformEngine.__new__(MorphEngine.MorphConformEngine)
    eng.ref = ref
    eng.margin = 0.46
    eng.single_margin = 0.06
    eng.normal_threshold = 0.25
    eng._morph_cache = {}
    eng._pose_cache = {}
    eng.last_pass_counts = (0, 0, 0, 0, 0)
    eng.last_modified_sliders = frozenset()
    eng.last_final_check = None
    body_surf = (
        body_morphed.astype(np.float32),
        body_norms.astype(np.float32),
        local_disp,
        tri_v0.astype(np.float32),
        tri_v1.astype(np.float32),
        tri_v2.astype(np.float32),
        tri_centers,
        tri_face_norms,
        tri_disp,
        tri_tree,
        swell_tree,
        None,
    )
    return eng, body_surf


def _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris):
    n = len(armor_verts)
    bt = cKDTree(body_base)
    dists, idx = bt.query(armor_verts, k=3)
    inv = 1.0 / np.maximum(dists, 1e-4)
    w = (inv / inv.sum(axis=1, keepdims=True)).astype(np.float32)
    b_centers = (body_base[body_tris[:, 0]] + body_base[body_tris[:, 1]] + body_base[body_tris[:, 2]]) / 3.0
    _, tri_idx = cKDTree(b_centers).query(armor_verts, k=1)
    bary = np.full((n, 3), 1.0 / 3.0, dtype=np.float32)
    base_norms = np.broadcast_to(np.array([0.0, 0.0, 1.0], dtype=np.float32), (n, 3)).copy()
    return {
        "indices": idx.astype(np.int32),
        "weights": w,
        "tri_vert_idx": body_tris[tri_idx].astype(np.int32),
        "tri_bary": bary,
        "bound_base_pt": armor_verts.copy(),
        "bound_rest_norm": base_norms,
        "rot_alpha": np.zeros(n, dtype=np.float32),
        "h_pos": np.zeros((n, 3), dtype=np.float32),
        "armor_zone": np.zeros(n, dtype=np.int32),
        "can_push": np.ones(n, dtype=bool),
        "max_dot": np.ones(n, dtype=np.float32),
        "base_dist": np.full(n, 0.5, dtype=np.float32),
        "base_signed": np.full(n, 0.5, dtype=np.float32),
        "median_dist": 0.5,
        "target_clearance": np.full(n, 0.46, dtype=np.float32),
        "single_clearance": np.full(n, 0.06, dtype=np.float32),
        "valid_tris": armor_tris.astype(np.int32),
        "is_floating": np.zeros(n, dtype=bool),
        "extremity_zones": [],
        "active_charms": [],
    }


@unittest.skipUnless(HAS_NUMPY, "numpy/scipy required for MorphEngine unit tests")
class TestMorphEngine(unittest.TestCase):
    def test_limit_pose_spikes_multi_retry_guard_isolates_regression(self):
        # Two separated spikes on a flat patch: v5 stays safely above body, while v14 is mocked to regress >w_lim unless excluded
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 5.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=6, ny=5, spacing_x=1.0, spacing_y=1.0, z_val=1.0)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        d = np.zeros_like(armor_verts)
        d[:, 2] = 5.0
        v_safe = 7    # interior vertex (row 1, col 1)
        v_bad = 22    # distant interior vertex (row 3, col 4)
        d[v_safe, 2] = 11.0
        d[v_bad, 2] = 11.0
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        orig_push = eng._compute_pushout_vector

        def scripted_push(av, an, at, tp, bd, bs, morphed_armor, **kw):
            pu = np.zeros_like(av)
            # First call (baseline) -> zero clips; if v_bad moved at all -> regress v_bad by +1.2u;
            # on v_safe -> clean 0 regression
            if abs(float(morphed_armor[v_bad, 2]) - 12.0) > 1e-3:
                pu[v_bad, 2] = 1.2
                return pu, 1
            return orig_push(av, an, at, tp, bd, bs, morphed_armor, **kw)

        eng._compute_pushout_vector = scripted_push
        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        self.assertLess(shape_deltas["S1"][v_safe, 2], 8.0, "Non-regressing spike should still be pulled down")
        self.assertAlmostEqual(float(shape_deltas["S1"][v_bad, 2]), 11.0, places=3, msg="Regressing spike should be excluded by retry guard")

    def test_limit_pose_spikes_targets_bad_corner_spike(self):
        # Craft a tiny rest edge (0.3u) beside larger edges so only 1 edge exceeds 6x / 2.5u (bad_corner)
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 5.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=2.0, spacing_y=2.0, z_val=1.0)
        # Move interior v=12 close to neighbor v=11 so rest edge (11,12) is 0.4u (< 4u when stretched 3.0u)
        armor_verts[12, 0] = armor_verts[11, 0] + 0.4
        armor_norms = MorphEngine.compute_mesh_normals(armor_verts, armor_tris)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        d = np.zeros_like(armor_verts)
        d[:, 2] = 5.0
        # Stretch edge (11,12) from 0.4u -> ~2.93u (ratio ~7.3 >= 6.0, l1 >= 2.5) with vert_dev ~2.9 >= 2.5
        # Only edge (11,12) exceeds 3x rest length (all other edges of v=12 have rest >= 2.0u -> bad_cnt <= 1)
        d[12, 2] = 7.9
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        self.assertLess(shape_deltas["S1"][12, 2], 6.5, "bad_corner spike should be pulled down toward neighbors")

    def test_limit_pose_spikes_isolates_crush_and_keeps_safe_fix(self):
        # Distant safe spike + a second spike whose pull flattens triangle (11,12,v_crush) to zero height (s_min=0)
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.5, spacing_y=2.5, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = -10.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, _, armor_tris = _make_grid_patch(nx=7, ny=5, spacing_x=1.0, spacing_y=1.0, z_val=1.0)
        v_safe = 8     # row 1, col 1
        v_crush = 19   # row 2, col 5: aligned with row 1 in Y so height comes purely from Z
        armor_verts[v_crush, 1] = armor_verts[11, 1]
        armor_verts[v_crush, 2] = 2.0
        armor_norms = MorphEngine.compute_mesh_normals(armor_verts, armor_tris)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        d = np.zeros_like(armor_verts)
        d[v_safe, 2] = 8.0
        d[v_crush, 2] = -5.0  # pulling 0.8 toward nb_avg=0 lands at d=-1.0 -> cur_z=1.0 == row 1 cur_z (crush!)
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        self.assertLess(shape_deltas["S1"][v_safe, 2], 4.0, "Non-crushing safe spike should be fixed")
        self.assertAlmostEqual(float(shape_deltas["S1"][v_crush, 2]), -5.0, places=3, msg="Crushing spike should be isolated by distortion guard")

    def test_limit_pose_spikes_isolates_new_spike_creation(self):
        # Craft a cluster where pulling v_spike down drops nb_mean[v_border] so v_border crosses into a brand-new spike,
        # while a distant v_safe spike gets fixed cleanly once v_spike is isolated.
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.5, spacing_y=2.5, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = -5.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=7, ny=5, spacing_x=1.0, spacing_y=1.0, z_val=1.0)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        v_safe = 8     # row 1, col 1
        v_border = 19  # row 2, col 5 (corner neighbor of v_spike=18 or direct neighbor v=18)
        v_spike = 18   # row 2, col 4
        d = np.zeros_like(armor_verts)
        d[v_safe, 2] = 8.0
        # v_border starts below spike dev threshold (nb_mean=(10.2)/6=1.7 -> dev=4.2-1.7=2.5 < 3.0),
        # while pulling v_spike (10.2 -> 2.6) drops nb_mean[v_border] to 0.43 so dev rises to 3.77 >= 3.0 with 5 bad edges.
        d[v_border, 2] = 4.2
        d[v_spike, 2] = 10.2
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        self.assertLess(shape_deltas["S1"][v_safe, 2], 4.0, "Distant safe spike should be fixed")
        self.assertAlmostEqual(float(shape_deltas["S1"][v_spike, 2]), 10.2, places=3, msg="Spike whose fix induces a new neighbor spike should be isolated")


if __name__ == "__main__":
    unittest.main()
