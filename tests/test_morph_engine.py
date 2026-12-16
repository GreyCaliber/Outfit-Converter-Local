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
    def test_smooth_delta_outliers_blocks_curved_coarse_inward_collapse(self):
        # Convex curved body patch + coarse armor patch sitting +1.0u outside skin along +Z.
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 1.0 - 0.1 * (body_morphed[:, 0] ** 2)
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=2.5, spacing_y=2.5, z_val=1.0)
        v_crest = 12  # interior center vertex (x=0, y=0)
        armor_verts[v_crest, 2] = 3.0  # curved outward crest relative to z=1.0 ring
        armor_norms = MorphEngine.compute_mesh_normals(armor_verts, armor_tris)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)
        binding["base_signed"][:] = 0.8
        binding["base_signed"][v_crest] = 1.0
        binding["single_clearance"][v_crest] = 0.16

        # Neighbors pulled inward by -3.2 (into z=-2.2) while crest stays at sd > 1.0.
        # Without H11b guard, chord smoothing drags v_crest negative inside skin; H11b stops at single_clearance (0.16).
        delta = np.zeros_like(armor_verts)
        delta[:, 2] = -3.2
        delta[v_crest, 2] = 0.2

        out = eng._smooth_delta_outliers(
            delta, topo, iters=3, armor_verts=armor_verts, binding=binding, body_surf=body_surf,
        )
        bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[0][binding["tri_vert_idx"]])
        bound_norms = MorphEngine.normalize_rows(
            np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[1][binding["tri_vert_idx"]])
        )
        sd_after = float(np.dot(armor_verts[v_crest] + out[v_crest] - bound_pts[v_crest], bound_norms[v_crest]))
        self.assertGreaterEqual(
            sd_after, float(binding["single_clearance"][v_crest]) - 1e-4,
            "Curved coarse crest must not be pulled inward below single_clearance skin floor",
        )

    def test_smooth_delta_outliers_relaxes_hovering_plate_spike_below_base_signed(self):
        # Hovering plate has 2.0u rest clearance; a single smoothing step
        # must relax the spike below that clearance without crossing skin.
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 1.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=2.0, spacing_y=2.0, z_val=2.0)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)
        binding["base_signed"][:] = 2.0
        binding["single_clearance"][:] = 0.12

        v_spike = 12
        delta = np.zeros_like(armor_verts)
        delta[:, 2] = -0.2  # neighbors sit at z=1.8 (sd = +0.8u)
        delta[v_spike, 2] = 1.8  # spike sd = +2.8u, deviation = 2.0u > threshold 1.8u
        # One 50% smoothing step reaches sd = 1.8u (< base_signed - 0.1).
        # The remaining deviation is 1.0u, so a second step is unnecessary.

        out = eng._smooth_delta_outliers(
            delta, topo, iters=2, armor_verts=armor_verts, binding=binding, body_surf=body_surf,
        )
        bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[0][binding["tri_vert_idx"]])
        bound_norms = MorphEngine.normalize_rows(
            np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[1][binding["tri_vert_idx"]])
        )
        sd_after = float(np.dot(armor_verts[v_spike] + out[v_spike] - bound_pts[v_spike], bound_norms[v_spike]))
        self.assertLess(
            sd_after, float(binding["base_signed"][v_spike]) - 0.1,
            "Hovering plate outlier must relax below base_signed when safely above skin",
        )
        self.assertGreaterEqual(
            sd_after, float(binding["single_clearance"][v_spike]) - 1e-4,
            "Hovering plate outlier must retain skin clearance",
        )

    def test_smooth_delta_outliers_allows_outward_spike_relaxation(self):
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 1.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=2.0, spacing_y=2.0, z_val=1.5)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)
        binding["base_signed"][:] = 0.5

        v_spike = 12
        delta = np.zeros_like(armor_verts)
        delta[:, 2] = 1.0
        delta[v_spike, 2] = 7.0  # genuine outward transport spike (+7u vs +1u neighbors)

        out = eng._smooth_delta_outliers(
            delta, topo, iters=2, armor_verts=armor_verts, binding=binding, body_surf=body_surf,
        )
        self.assertLess(float(out[v_spike, 2]), 4.5, "Genuine outward transport spike should relax inward")
        self.assertGreaterEqual(float(out[v_spike, 2]), 1.0, "Spike should stay outside neighbors/surface")

    def test_smooth_delta_outliers_prevents_deeper_burial_of_tucked_vertex(self):
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 1.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=2.0, spacing_y=2.0, z_val=0.8)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        v_tuck = 12
        binding["base_signed"][:] = 0.5
        binding["base_signed"][v_tuck] = -0.2  # tucked in at rest

        delta = np.zeros_like(armor_verts)
        delta[:, 2] = -2.5  # neighbors pushed deep
        delta[v_tuck, 2] = 0.1  # v_tuck sits at sd = -0.1 (> rest base_signed = -0.2)

        bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[0][binding["tri_vert_idx"]])
        bound_norms = MorphEngine.normalize_rows(
            np.einsum("nk,nkj->nj", binding["tri_bary"], body_surf[1][binding["tri_vert_idx"]])
        )

        out = eng._smooth_delta_outliers(
            delta, topo, iters=2, armor_verts=armor_verts, binding=binding, body_surf=body_surf,
        )
        sd_after = float(np.dot(armor_verts[v_tuck] + out[v_tuck] - bound_pts[v_tuck], bound_norms[v_tuck]))
        self.assertGreaterEqual(
            sd_after, float(binding["base_signed"][v_tuck]) - 1e-4,
            "Tucked vertex must not be pulled deeper inward than rest base_signed",
        )

    def test_limit_pose_spikes_pulls_down_safe_outward_spike(self):
        body_base, _, body_tris = _make_grid_patch(nx=8, ny=8, spacing_x=2.0, spacing_y=2.0, z_val=0.0)
        body_morphed = body_base.copy()
        body_morphed[:, 2] = 5.0
        eng, body_surf = _make_synthetic_engine(body_base, body_morphed, body_tris)

        armor_verts, armor_norms, armor_tris = _make_grid_patch(nx=5, ny=5, spacing_x=1.0, spacing_y=1.0, z_val=1.0)
        topo = MorphEngine.build_mesh_topology(armor_verts, armor_norms, armor_tris, detect_charms=False)
        binding = _make_binding(armor_verts, armor_norms, armor_tris, body_base, body_tris)

        d = np.zeros_like(armor_verts)
        d[:, 2] = 5.0
        v_spike = 12
        d[v_spike, 2] = 11.0
        shape_deltas = {"S1": d.copy()}
        pose_weights = {"S1": 1.0}

        mods = eng._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas,
            ["S1"], pose_weights, body_surf, min_clear=0.55, iters=3,
            armor_normals=armor_norms, armor_tris=armor_tris,
        )
        self.assertIn("S1", mods)
        self.assertLess(shape_deltas["S1"][v_spike, 2], 8.0, "Safe outward spike should be pulled down toward neighbors")



if __name__ == "__main__":
    unittest.main()
