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


def _make_grid_patch(nx=5, ny=5, spacing=1.5, z_val=10.0, y_shift=0.0):
    xs = np.linspace(-(nx - 1) * spacing * 0.5, (nx - 1) * spacing * 0.5, nx, dtype=np.float32)
    ys = np.linspace(-(ny - 1) * spacing * 0.5, (ny - 1) * spacing * 0.5, ny, dtype=np.float32) + y_shift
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
    ref = types.SimpleNamespace(
        base_verts=body_base.astype(np.float32),
        base_normals=MorphEngine.compute_mesh_normals(body_base, body_tris),
        base_tri_arr=body_tris.astype(np.int32),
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
    tri_idx = np.zeros(n, dtype=np.int32)
    # Match each armor vertex to closest body triangle center for simple planar/spherical binding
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
    def test_pass_c_skips_extreme_morphed_chord_and_keeps_valid_sag(self):
        # Convex spherical cap body morphed +4.0 in +Z at center, falling toward corners
        body_base, _, body_tris = _make_grid_patch(nx=7, ny=7, spacing=3.0, z_val=0.0)
        r2 = body_base[:, 0] ** 2 + body_base[:, 1] ** 2
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 10.0 + np.maximum(0.0, 5.0 - 0.08 * r2)
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        # Armor: single fine rest tri (edges ~2.0) over swollen patch, vertices at z=15.6 (all outside body)
        armor_verts = np.array([[0.0, 0.0, 1.0], [2.0, 0.0, 1.0], [0.0, 2.0, 1.0]], dtype=np.float32)
        armor_tris = np.array([[0, 1, 2]], dtype=np.int32)
        armor_norms = MorphEngine.compute_mesh_normals(armor_verts, armor_tris)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)
        binding["tri_vert_idx"] = np.tile(np.array([24, 24, 24], dtype=np.int32), (3, 1))  # center body vertex (high disp)

        # Case 1: Extreme stretched chord across curved cap (cur_edge ~ 16u -> 8x rest) with vertices well outside
        morphed_chord = np.array([[-8.0, 0.0, 12.5], [8.0, 0.0, 12.5], [0.0, 2.0, 15.8]], dtype=np.float32)
        binding["bound_base_pt"] = morphed_chord - np.array([0.0, 0.0, 10.0], dtype=np.float32)
        _, _ = eng._compute_pushout_vector(
            armor_verts, armor_norms, armor_tris, topo, binding,
            body_surf, morphed_chord, max_push=12.0, max_step=4.0, num_iters=2, full_edge_sampling=True,
        )
        self.assertEqual(eng.last_pass_counts[3], 0, "Pass C should ignore extreme stretched chord")

        # Case 2: Moderate-size valid triangle (edges ~6u) whose midpoint sags into the swollen bump
        # Put vertices just outside (z=15.05 while bump center peaks at z=15.0, corners slightly lower)
        body_morphed2 = body_base.copy()
        body_morphed2[:, 2] = 14.9 - 0.01 * r2
        body_morphed2[24, 2] = 15.2  # center peak at (0,0,15.2)
        eng2, body_surf2 = _make_synthetic_engine(body_base, body_morphed2, body_tris)
        armor_v2 = np.array([[-3.0, -1.5, 1.0], [3.0, -1.5, 1.0], [0.0, 3.0, 1.0]], dtype=np.float32)
        armor_n2 = MorphEngine.compute_mesh_normals(armor_v2, armor_tris)
        topo2 = MorphEngine.build_mesh_topology(armor_v2, armor_n2, armor_tris, detect_charms=False)
        binding2 = _make_binding(armor_v2, armor_n2, armor_tris, body_base, body_tris)
        morphed_sag = np.array([[-3.0, -1.5, 15.5], [3.0, -1.5, 15.5], [0.0, 3.0, 15.5]], dtype=np.float32)
        binding2["bound_base_pt"] = np.array([[0.0, 0.0, 1.0]], dtype=np.float32).repeat(3, axis=0)
        # Edge lengths ~6.0u (> 3.0 rest max_e = 6.7), all 3 verts above req_clear (15.5 > 14.9 + 0.46), center at (0,0,15.5) vs body center 15.2+0.44
        push2, _ = eng2._compute_pushout_vector(
            armor_v2, armor_n2, armor_tris, topo2, binding2,
            body_surf2, morphed_sag, max_push=12.0, max_step=4.0, num_iters=2, full_edge_sampling=True,
        )
        self.assertGreater(eng2.last_pass_counts[3], 0, "Pass C should still rescue normal sagging coarse tri")
        self.assertGreater(np.max(push2[:, 2]), 0.05)

    def test_limit_pose_spikes_fixes_corner_spike_and_retries_clip_guard(self):
        # Flat body + flat morphed body at z=5.0
        body_base, _, body_tris = _make_grid_patch(nx=6, ny=6, spacing=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 5.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        # Armor 4x4 grid (rest edge=1.0 along corner, morphed uniformly to z=6.0 EXCEPT corner vertex v0 spiked +8.0 along +Z,+X)
        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=4, ny=4, spacing=0.45, z_val=1.0)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        # Corner vertex v0 only has 2 edges (or set v0 spiked via single extreme stretched edge by keeping neighbors close):
        # Put delta on S1: uniform z+5.0 everywhere, PLUS v0 spiked (+7.5 in +Z -> l1/l0 > 15x, bad_cnt=2, OR corner spike test)
        d = np.zeros_like(armor_verts)
        d[:, 2] = 5.0
        # Stretch edge (0, 1) cleanly > 6x while v0 connects to 1 and 4; move 4 partly up so only 1 edge reaches >6x if needed:
        d[0] += np.array([-3.0, -3.0, 5.0], dtype=np.float32)
        d[4] += np.array([-2.2, -2.2, 4.0], dtype=np.float32)  # makes edge(0,4) < l_lim so only edge(0,1) is >=6x corner!
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        new_disp = shape_deltas["S1"]
        # Spike corner v0 must be pulled down significantly closer to neighbor mean while staying well outside body (z >= 5.55)
        self.assertLess(np.linalg.norm(new_disp[0] - d[1]), np.linalg.norm(d[0] - d[1]) - 1.0)
        self.assertGreaterEqual(armor_verts[0, 2] + new_disp[0, 2], 5.55)


if __name__ == "__main__":
    unittest.main()
