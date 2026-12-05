import ast
import os
import sys
import unittest
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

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
            # Winding chosen so cross(b-a, d-a) points in +Y (upward into the V open side)
            tris.append([a, d, b])
            tris.append([a, c, d])
    return verts, np.array(tris, dtype=np.int32)


class TestMetrics(unittest.TestCase):
    def test_no_forbidden_imports(self):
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
        # Push center vertex 0.9 units inward -> ~0.5 inside sphere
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

        # Three vertices on sphere r=10.1 spaced wide (~50 deg apart) around +Y -> chord midpoint dips below r=10.0
        a = np.deg2rad(35.0)
        c_rest = np.array([
            [0.0, 10.1 * np.cos(a), 10.1 * np.sin(a)],
            [-10.1 * np.sin(a), 10.1 * np.cos(a), -2.0],
            [10.1 * np.sin(a), 10.1 * np.cos(a), -2.0],
        ], dtype=np.float64)
        ## Keep rest completely outside sphere (y > 10.2), then pose to r=10.1 with outward (+Y) winding
        c_rest_safe = c_rest * (12.5 / 10.1)
        c_tris = np.array([[0, 2, 1]], dtype=np.int32)

        oracle = Metrics.build_rest_oracle(c_rest_safe, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest_safe, c_rest, c_tris, b_surf, oracle)
        self.assertEqual(sc.pen_confirmed, 0)       # vertices themselves are outside (r=10.1)
        self.assertEqual(sc.pen_tris, 1)            # yet triangle pokes through!
        self.assertGreater(sc.pen_max, 0.1)
        self.assertGreater(sc.body_poke, 0)         # reverse check also sees body outside cloth face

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
        posed[len(inner_v) + 5] *= 0.88   # bury one outer vertex
        sc_bad = Metrics.score_shape_pose(verts, posed, tris, b_surf, oracle)
        self.assertEqual(sc_bad.pen_confirmed, 1)

    def test_tube_strap_on_sphere(self):
        """Hollow 4-sided strap wrapping +Y equator: clean follow passes, pinched outer top fails."""
        b_verts, b_tris = make_uv_sphere(10.0, 18, 36)
        b_surf = Metrics.prepare_body_surface(b_verts, b_tris)

        # Build a small square-section tube along theta in [-0.3, 0.3] at z=0
        ths = np.linspace(-0.3, 0.3, 7) + np.pi / 2.0
        ring = np.array([[0.0, -0.15], [0.15, 0.0], [0.0, 0.15], [-0.15, 0.0]])  # (dr, dz)
        verts = []
        for th in ths:
            ux, uy = np.cos(th), np.sin(th)
            for dr, dz in ring:
                r = 10.22 + dr  # inner edge at 10.07 (outside sphere), outer at 10.37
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
        buried[12:16, :2] *= 0.94  # pull middle ring inward inside sphere
        sc_bad = Metrics.score_shape_pose(verts, buried, tris, b_surf, oracle)
        self.assertGreaterEqual(sc_bad.pen_confirmed, 4)

    def test_concave_notch_suspect_vs_confirmed(self):
        v_verts, v_tris = make_concave_v_notch()
        v_surf = Metrics.prepare_body_surface(v_verts, v_tris)

        pts = np.array([
            [0.0, 0.5, 0.0],     # outside in open V
            [0.12, 0.08, 0.0],   # shallow inside right wall near notch -> walls disagree -> suspect
            [0.05, -0.02, 0.0],  # just under V apex -> suspect
            [1.5, 0.5, 0.0],     # deep inside right wall away from left wall -> confirmed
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

        # Triangle near front chest (z > 0.55*span)
        c_rest = np.array([
            [-1.0, 10.2, 4.0],
            [1.0, 10.2, 4.0],
            [0.0, 10.2, 5.5],
        ], dtype=np.float64)
        c_tris = np.array([[0, 1, 2]], dtype=np.int32)
        c_orig = c_rest.copy()
        c_posed = c_rest.copy()
        c_posed[0, 0] = 0.5       # crossed X=0 from -1.0 -> +0.5
        c_posed[2, 1] += 8.0      # flung far outward -> spike, smear, float_n, grow

        oracle = Metrics.build_rest_oracle(c_rest, c_tris, b_surf)
        sc = Metrics.score_shape_pose(c_rest, c_posed, c_tris, b_surf, oracle, orig_posed_verts=c_orig)
        self.assertGreaterEqual(sc.mid_cross, 1)
        self.assertGreaterEqual(sc.stretch_edges, 2)
        self.assertGreaterEqual(sc.smear, 1)
        self.assertGreaterEqual(sc.float_n, 1)
        self.assertGreater(sc.grow, 1.0)


if __name__ == "__main__":
    unittest.main()