import ast
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "bench"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import Metrics


def make_uv_sphere(radius=10.0, n_lat=16, n_lon=32):
    verts = [[0.0, 0.0, radius]]
    for i in range(1, n_lat):
        phi = np.pi * i / n_lat
        z = radius * np.cos(phi)
        r_xy = radius * np.sin(phi)
        for j in range(n_lon):
            th = 2.0 * np.pi * j / n_lon
            verts.append([r_xy * np.cos(th), r_xy * np.sin(th), z])
    verts.append([0.0, 0.0, -radius])
    verts = np.array(verts, dtype=np.float64)

    tris = []
    for j in range(n_lon):
        jn = (j + 1) % n_lon
        tris.append([0, 1 + j, 1 + jn])
    for i in range(n_lat - 2):
        r0 = 1 + i * n_lon
        r1 = 1 + (i + 1) * n_lon
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            tris.append([r0 + j, r1 + j, r1 + jn])
            tris.append([r0 + j, r1 + jn, r0 + jn])
    bot = len(verts) - 1
    rb = 1 + (n_lat - 2) * n_lon
    for j in range(n_lon):
        jn = (j + 1) % n_lon
        tris.append([bot, rb + jn, rb + j])
    return verts, np.array(tris, dtype=np.int32)


def make_front_cap(radius=10.5, z_frac=0.5, ang_span=0.5, n_u=6, n_v=6):
    """Curved cloth shell covering the +Y front of a sphere."""
    verts = []
    for iv in range(n_v):
        z_ang = np.pi / 2.0 + (iv / (n_v - 1) - 0.5) * z_frac
        for iu in range(n_u):
            th = np.pi / 2.0 + (iu / (n_u - 1) - 0.5) * ang_span
            verts.append([
                radius * np.sin(z_ang) * np.cos(th),
                radius * np.sin(z_ang) * np.sin(th),
                radius * np.cos(z_ang),
            ])
    verts = np.array(verts, dtype=np.float64)
    tris = []
    for iv in range(n_v - 1):
        for iu in range(n_u - 1):
            a = iv * n_u + iu
            b = a + 1
            c = a + n_u
            d = c + 1
            tris.append([a, b, d])
            tris.append([a, d, c])
    return verts, np.array(tris, dtype=np.int32)


def make_concave_v_notch():
    """Two walls y = |x| extruded along Z in [-2, 2], outward normals pointing +Y."""
    xs = [-2.0, -1.0, 0.0, 1.0, 2.0]
    zs = [-2.0, 0.0, 2.0]
    verts = []
    for z in zs:
        for x in xs:
            verts.append([x, abs(x), z])
    verts = np.array(verts, dtype=np.float64)
    tris = []
    nx = len(xs)
    for iz in range(len(zs) - 1):
        for ix in range(nx - 1):
            a = iz * nx + ix
            b = a + 1
            c = a + nx
            d = c + 1
            tris.append([a, d, b])
            tris.append([a, c, d])
    return verts, np.array(tris, dtype=np.int32)


class TestMetrics(unittest.TestCase):
    def test_no_forbidden_imports(self):
        path = os.path.join(ROOT, "bench", "Metrics.py")
        if not os.path.isfile(path):
            path = os.path.join(ROOT, "Metrics.py")
        with open(path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=path)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        for bad in ("pynifly", "MorphEngine", "Converter", "Config", "pyn"):
            self.assertNotIn(bad, imported)

    def test_unique_edges_deduplicates(self):
        tris = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int32)
        eu, ev = Metrics.unique_edges(tris)
        self.assertEqual(len(eu), 5)

    def test_sphere_clean_shell_and_growth(self):
        b_rest, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf_rest = Metrics.prepare_body_surface(b_rest, b_tris)
        b_grown, _ = make_uv_sphere(12.0, 18, 36)
        b_surf_grown = Metrics.prepare_body_surface(b_grown, b_tris)

        c_rest, c_tris = make_front_cap(10.5)
        c_grown, _ = make_front_cap(12.5)

        scores, worst = Metrics.score_shape_across_poses(
            c_rest, c_tris,
            {"grow@1.0": c_grown},
            b_surf_rest,
            {"grow@1.0": b_surf_grown},
        )
        self.assertEqual(worst.pen_confirmed, 0)
        self.assertEqual(worst.pen_suspect, 0)
        self.assertEqual(worst.pen_tris, 0)
        self.assertEqual(worst.body_poke, 0)
        self.assertEqual(worst.crush, 0)
        self.assertEqual(worst.stretch_edges, 0)
        self.assertEqual(worst.n_contact, len(c_rest))

    def test_known_penetrating_vertex_and_cluster(self):
        b_verts, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)
        c_rest, c_tris = make_front_cap(10.4)
        c_posed = c_rest.copy()
        mid_v = 14
        c_posed[mid_v] *= 0.90

        oracle = Metrics.build_rest_oracle(c_rest, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest, c_posed, c_tris, b_surf, oracle)
        self.assertGreaterEqual(sc.pen_confirmed, 1)
        self.assertGreater(sc.pen_max, 0.3)
        self.assertGreaterEqual(len(sc.clusters), 1)

    def test_coarse_triangle_centroid_and_body_poke(self):
        """Triangle vertices stay outside sphere, but coarse triangle dips inside -> caught by centroid + body_poke."""
        b_verts, b_tris = make_uv_sphere(10.0, 20, 40)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        a = np.deg2rad(35.0)
        c_rest = np.array([
            [0.0, 10.1 * np.cos(a), 10.1 * np.sin(a)],
            [-10.1 * np.sin(a), 10.1 * np.cos(a), -2.0],
            [10.1 * np.sin(a), 10.1 * np.cos(a), -2.0],
        ], dtype=np.float64)
        c_rest_safe = c_rest * (12.5 / 10.1)
        c_tris = np.array([[0, 2, 1]], dtype=np.int32)

        oracle = Metrics.build_rest_oracle(c_rest_safe, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest_safe, c_rest, c_tris, b_surf, oracle)
        self.assertEqual(sc.pen_confirmed, 0)
        self.assertEqual(sc.pen_tris_legacy, 1)
        self.assertEqual(sc.pen_tris, 1)
        self.assertGreater(sc.pen_max, 0.1)
        self.assertGreater(sc.body_poke, 0)

    def test_adaptive_coarse_triangle_catches_poke_between_centroid_and_edges(self):
        """A flat ~6u coarse triangle clears a small sphere at corners, midpoints, and centroid,
        but adaptive interior sampling catches the poke inside a sub-quadrant."""
        b_verts, b_tris = make_uv_sphere(0.9, 12, 24)
        c_rest = np.array([
            [-3.0, 0.5, 0.0],
            [3.0, 0.5, 0.0],
            [0.0, 0.5, 5.2],
        ], dtype=np.float64)
        bary_target = np.array([0.25, 0.25, 0.50]) @ c_rest
        b_verts_shifted = b_verts + (bary_target + np.array([0.0, -0.55, 0.0]))
        b_surf = Metrics.prepare_body_surface(b_verts_shifted, b_tris)

        c_tris = np.array([[0, 2, 1]], dtype=np.int32)
        c_rest_far = c_rest + np.array([0.0, 2.0, 0.0])
        oracle = Metrics.build_rest_oracle(c_rest_far, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest_far, c_rest, c_tris, b_surf, oracle)

        self.assertEqual(sc.pen_confirmed, 0)
        self.assertEqual(sc.pen_tris_legacy, 0)
        self.assertEqual(sc.pen_tris, 1)
        self.assertGreaterEqual(sc.pen_face_samples, 1)
        self.assertGreater(sc.pen_max, 0.10)
        self.assertEqual(len(sc.clusters), 1)
        self.assertGreater(sc.clusters[0]["max_depth"], 0.10)

    def test_body_poke_respects_overhang_dz(self):
        b_rest, b_tris = make_uv_sphere(2.0, 12, 24)
        b_rest = b_rest + np.array([0.0, 0.0, 15.0])
        b_surf_rest = Metrics.prepare_body_surface(b_rest, b_tris)
        b_posed = b_rest + np.array([0.0, 0.6, -15.0])
        b_surf_posed = Metrics.prepare_body_surface(b_posed, b_tris)

        c_rest = np.array([[-3.0, 2.1, 0.0], [3.0, 2.1, 0.0], [0.0, 2.1, 2.0]], dtype=np.float64)
        c_tris = np.array([[0, 1, 2]], dtype=np.int32)
        oracle = Metrics.build_rest_oracle(c_rest, c_tris, b_surf_rest)

        sc_raw = Metrics.score_shape_pose(c_rest, c_rest, c_tris, b_surf_posed, oracle, rest_body_surf=b_surf_rest, exclude_overhang=False)
        sc_filt = Metrics.score_shape_pose(c_rest, c_rest, c_tris, b_surf_posed, oracle, rest_body_surf=b_surf_rest, exclude_overhang=True, overhang_dz=8.0)
        self.assertGreater(sc_raw.body_poke, 0)
        self.assertEqual(sc_filt.body_poke, 0)

    def test_inner_lining_excluded_by_rest_oracle(self):
        b_verts, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        inner_v, inner_t = make_front_cap(9.7, n_u=4, n_v=4)
        outer_v, outer_t = make_front_cap(10.4, n_u=4, n_v=4)
        verts = np.vstack((inner_v, outer_v))
        tris = np.vstack((inner_t, outer_t + len(inner_v)))

        oracle = Metrics.build_rest_oracle(verts, tris, b_surf)
        self.assertTrue(np.all(~oracle["vert_ok"][:len(inner_v)]))
        self.assertTrue(np.all(oracle["vert_ok"][len(inner_v):]))

        sc_clean = Metrics.score_shape_pose(verts, verts, tris, b_surf, oracle)
        self.assertEqual(sc_clean.pen_confirmed, 0)

        posed = verts.copy()
        posed[len(inner_v) + 5] *= 0.88
        sc_bad = Metrics.score_shape_pose(verts, posed, tris, b_surf, oracle)
        self.assertEqual(sc_bad.pen_confirmed, 1)

    def test_inward_facing_lining_excluded_by_rest_oracle(self):
        b_verts, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        verts, tris = make_front_cap(10.2, n_u=4, n_v=4)
        outer_verts, _ = make_front_cap(10.45, n_u=4, n_v=4)
        q = Metrics.query_signed_distance(verts, b_surf)
        vn = Metrics.compute_vertex_normals(verts, tris)
        if float(np.mean(np.einsum("ij,ij->i", vn, b_surf.face_normals[q["nearest_tri"]]))) > 0:
            tris = tris[:, [0, 2, 1]]

        oracle_solo = Metrics.build_rest_oracle(verts, tris, b_surf)
        self.assertTrue(np.all(oracle_solo["vert_ok"]))

        oracle = Metrics.build_rest_oracle(verts, tris, b_surf, outer_cloth_verts=outer_verts)
        self.assertFalse(np.any(oracle["vert_ok"]))

        posed = verts * 0.85
        sc = Metrics.score_shape_pose(verts, posed, tris, b_surf, oracle)
        self.assertEqual(sc.pen_confirmed, 0)
        self.assertEqual(sc.body_poke, 0)
        self.assertEqual(sc.spike_verts, 0)
        self.assertEqual(sc.fold_tris, 0)

    def test_tube_strap_on_sphere(self):
        """Hollow 4-sided strap wrapping +Y equator: clean follow passes, pinched outer top fails."""
        b_verts, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        ths = np.linspace(-0.3, 0.3, 7) + np.pi / 2.0
        ring = np.array([[0.0, -0.15], [0.15, 0.0], [0.0, 0.15], [-0.15, 0.0]])
        verts = []
        for th in ths:
            ux, uy = np.cos(th), np.sin(th)
            for dr, dz in ring:
                r = 10.22 + dr
                verts.append([r * ux, r * uy, dz])
        verts = np.array(verts, dtype=np.float64)
        tris = []
        for i in range(len(ths) - 1):
            for k in range(4):
                kn = (k + 1) % 4
                a, b = i * 4 + k, i * 4 + kn
                c, d = (i + 1) * 4 + k, (i + 1) * 4 + kn
                tris.append([a, c, b])
                tris.append([b, c, d])
        tris = np.array(tris, dtype=np.int32)

        oracle = Metrics.build_rest_oracle(verts, tris, b_surf)
        sc_ok = Metrics.score_shape_pose(verts, verts, tris, b_surf, oracle)
        self.assertEqual(sc_ok.pen_confirmed, 0)

        buried = verts.copy()
        buried[12:16, :2] *= 0.94
        sc_bad = Metrics.score_shape_pose(verts, buried, tris, b_surf, oracle)
        self.assertGreaterEqual(sc_bad.pen_confirmed, 4)

    def test_concave_notch_suspect_vs_confirmed(self):
        v_verts, v_tris = make_concave_v_notch()
        v_surf = Metrics.prepare_body_surface(v_verts, v_tris)

        pts = np.array([
            [0.0, 0.5, 0.0],
            [0.12, 0.08, 0.0],
            [0.05, -0.02, 0.0],
            [1.5, 0.5, 0.0],
        ], dtype=np.float64)
        q = Metrics.query_signed_distance(pts, v_surf)
        self.assertFalse(q["is_viol"][0])
        self.assertTrue(q["suspect"][1])
        self.assertFalse(q["confirmed"][1])
        self.assertTrue(q["suspect"][2])
        self.assertFalse(q["confirmed"][2])
        self.assertTrue(q["confirmed"][3])
        self.assertFalse(q["suspect"][3])

    def test_distortion_grow_float_and_mid_cross(self):
        b_verts, b_tris = make_uv_sphere(10.0, 14, 28)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        c_rest = np.array([
            [-1.0, 10.2, 4.0],
            [1.0, 10.2, 4.0],
            [0.0, 10.2, 5.5],
        ], dtype=np.float64)
        c_tris = np.array([[0, 1, 2]], dtype=np.int32)
        c_orig = c_rest.copy()
        c_posed = c_rest.copy()
        c_posed[0, 0] = 0.5
        c_posed[2, 1] += 8.0

        oracle = Metrics.build_rest_oracle(c_rest, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest, c_posed, c_tris, b_surf, oracle, orig_posed_verts=c_orig)
        self.assertGreaterEqual(sc.mid_cross, 1)
        self.assertGreaterEqual(sc.stretch_edges, 2)
        self.assertGreaterEqual(sc.smear, 1)
        self.assertGreaterEqual(sc.float_n, 1)
        self.assertGreater(sc.grow, 1.0)


class TestSpikes(unittest.TestCase):
    def test_judge_version_1_1(self):
        self.assertEqual(Metrics.JUDGE_VERSION, "1.4")

    def test_single_flung_vertex(self):
        xs = np.arange(5, dtype=np.float64)
        ys = np.arange(5, dtype=np.float64)
        rest = np.array([[x, y, 0.0] for y in ys for x in xs])
        tris = []
        for j in range(4):
            for i in range(4):
                a = j * 5 + i
                tris.append([a, a + 1, a + 6])
                tris.append([a, a + 6, a + 5])
        tris = np.array(tris, dtype=np.int32)
        posed = rest.copy()
        posed[12, 2] += 10.0
        sp = Metrics.compute_spikes(rest, posed, tris=tris)
        self.assertEqual(sp["spike_verts"], 1)
        self.assertTrue(sp["spike_mask"][12])
        self.assertAlmostEqual(sp["spike_max_dev"], 10.0, places=5)

    def test_fold_metric_catches_short_normal_flip_and_ignores_prefolded_lining(self):
        xs = np.arange(5, dtype=np.float64)
        ys = np.arange(5, dtype=np.float64)
        rest = np.array([[x, y, 0.0] for y in ys for x in xs])
        tris = []
        for j in range(4):
            for i in range(4):
                a = j * 5 + i
                tris.append([a, a + 1, a + 6])
                tris.append([a, a + 6, a + 5])
        tris = np.array(tris, dtype=np.int32)

        folded = rest.copy()
        folded[12] = np.array([2.0, 3.6, 0.2])
        sp = Metrics.compute_spikes(rest, folded, tris=tris)
        fl = Metrics.compute_folds(rest, folded, tris, vert_dev=sp["vert_dev"])
        self.assertEqual(sp["spike_verts"], 0)
        self.assertGreaterEqual(fl["fold_tris"], 2)
        self.assertGreater(fl["normal_spread"], 100.0)

        lining_rest = np.array([
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [0.0, 2.0, 0.0],
            [2.0, 2.0, 0.0],
            [0.0, 0.1, 0.05],
            [2.0, 0.1, 0.05],
        ], dtype=np.float64)
        lining_tris = np.array([[0, 1, 3], [0, 3, 2], [0, 5, 1], [0, 4, 5]], dtype=np.int32)
        lining_posed = lining_rest + np.array([0.0, 1.5, 0.0])
        fl_lining = Metrics.compute_folds(lining_rest, lining_posed, lining_tris)
        self.assertEqual(fl_lining["fold_tris"], 0)


class TestChunkedQueries(unittest.TestCase):
    def test_chunked_signed_distance_bit_identical(self):
        radius = 10.0
        n_lat, n_lon = 10, 16
        verts = [[0.0, 0.0, radius]]
        for i in range(1, n_lat):
            phi = np.pi * i / n_lat
            for j in range(n_lon):
                th = 2.0 * np.pi * j / n_lon
                verts.append([radius * np.sin(phi) * np.cos(th), radius * np.sin(phi) * np.sin(th), radius * np.cos(phi)])
        verts.append([0.0, 0.0, -radius])
        verts = np.array(verts, dtype=np.float64)
        south = len(verts) - 1
        tris = []
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            tris.append([0, 1 + j, 1 + jn])
        for i in range(n_lat - 2):
            r0 = 1 + i * n_lon
            r1 = r0 + n_lon
            for j in range(n_lon):
                jn = (j + 1) % n_lon
                tris.append([r0 + j, r1 + j, r1 + jn])
                tris.append([r0 + j, r1 + jn, r0 + jn])
        last_r = 1 + (n_lat - 2) * n_lon
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            tris.append([last_r + j, south, last_r + jn])
        tris = np.array(tris, dtype=np.int32)

        bsurf = Metrics.prepare_body_surface(verts, tris)
        pts = np.array([[0.0, 0.0, 15.0], [0.0, 12.0, 0.0], [5.0, 5.0, 5.0], [-12.0, 0.0, 0.0]])
        full = Metrics.query_signed_distance(pts, bsurf, chunk_size=1000)
        chunked = Metrics.query_signed_distance(pts, bsurf, chunk_size=2)
        for k in ("signed_dist", "min_dist", "is_viol", "confirmed", "suspect", "nearest_tri"):
            self.assertTrue(np.array_equal(full[k], chunked[k]))


if __name__ == "__main__":
    unittest.main()