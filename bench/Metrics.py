"""
Metrics.py — Independent Geometry-Only Clipping & Distortion Judge
==================================================================
Pure numpy/scipy scoring module. Never imports MorphEngine, Converter,
Config, or pynifly. All coordinates and deltas passed in must already be
in the same world/reference space.
"""

from dataclasses import dataclass, field
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

JUDGE_VERSION = "1.4"

# Numerical & scoring defaults (calibrated against WP20 visual validation)
EPS = 1e-3
DEFAULT_VISIBILITY_EPS = 0.06
DEFAULT_OVERHANG_DZ = 8.0
DEFAULT_EPS_REST = 0.05
DEFAULT_CONTACT_R = 4.0
DEFAULT_FLOAT_MARGIN = 1.5
DEFAULT_POKE_MAX_DIST = 2.5
DEFAULT_QUERY_CHUNK_SIZE = 4096

# Shared distortion constants (matching Debug.py shapes)
SMEAR_ANISO = 4.0
CRUSH_MIN_SCALE = 0.2
SPIKE_MIN_LEN = 4.0
SPIKE_MIN_RATIO = 3.0
SPIKE_REST_FLOOR = 0.25
SPIKE_DEV_THRESHOLD = 3.0
SPIKE_MIN_BAD_EDGES = 2
TRI_MIN_AREA = 0.02


# =========================================================================
# 1. BASIC MESH & TRIANGLE GEOMETRY
# =========================================================================
def normalize_rows(vecs):
    arr = np.asarray(vecs, dtype=np.float64)
    lens = np.linalg.norm(arr, axis=-1, keepdims=True)
    return np.divide(arr, lens, out=np.zeros_like(arr), where=lens > 1e-12)


def unique_edges(tris):
    """Returns deduplicated undirected edge index arrays (eu, ev) from (M, 3) tris."""
    tris = np.asarray(tris, dtype=np.int32)
    if len(tris) == 0:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e = np.vstack((tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]))
    e = e[e[:, 0] != e[:, 1]]
    if len(e) == 0:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e.sort(axis=1)
    u = np.unique(e, axis=0)
    return u[:, 0].astype(np.int32), u[:, 1].astype(np.int32)


def tri_areas(verts, tris):
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if len(tris) == 0 or len(verts) == 0:
        return np.zeros(0, dtype=np.float64)
    e1 = verts[tris[:, 1]] - verts[tris[:, 0]]
    e2 = verts[tris[:, 2]] - verts[tris[:, 0]]
    return 0.5 * np.linalg.norm(np.cross(e1, e2), axis=1)


def vertex_areas(verts, tris):
    n = len(verts)
    if n == 0 or len(tris) == 0:
        return np.zeros(n, dtype=np.float64)
    a3 = tri_areas(verts, tris) / 3.0
    out = np.zeros(n, dtype=np.float64)
    for c in range(3):
        np.add.at(out, tris[:, c], a3)
    return out


def compute_face_normals(verts, tris):
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if len(tris) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    return normalize_rows(np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]]))


def compute_vertex_normals(verts, tris):
    verts = np.asarray(verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    n = len(verts)
    if n == 0 or len(tris) == 0:
        return np.zeros((n, 3), dtype=np.float64)
    fn = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    acc = np.zeros((n, 3), dtype=np.float64)
    for c in range(3):
        for ax in range(3):
            acc[:, ax] += np.bincount(tris[:, c], weights=fn[:, ax], minlength=n)
    return normalize_rows(acc)


def closest_points_on_triangles(pts, v0, v1, v2):
    """
    Exact point-to-triangle projection for pts (P, 3) and candidate triangles
    v0, v1, v2 of shape (P, K, 3). Returns (closest, u, v, w) in float64.
    """
    pts = np.asarray(pts, dtype=np.float64)
    v0 = np.asarray(v0, dtype=np.float64)
    v1 = np.asarray(v1, dtype=np.float64)
    v2 = np.asarray(v2, dtype=np.float64)

    ab = v1 - v0
    ac = v2 - v0
    ap = pts[:, None, :] - v0
    d1 = np.einsum("pkj,pkj->pk", ab, ap)
    d2 = np.einsum("pkj,pkj->pk", ac, ap)

    bp = pts[:, None, :] - v1
    d3 = np.einsum("pkj,pkj->pk", ab, bp)
    d4 = np.einsum("pkj,pkj->pk", ac, bp)

    cp = pts[:, None, :] - v2
    d5 = np.einsum("pkj,pkj->pk", ab, cp)
    d6 = np.einsum("pkj,pkj->pk", ac, cp)

    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4

    u = np.zeros_like(d1)
    v = np.zeros_like(d1)
    w = np.zeros_like(d1)
    done = np.zeros(d1.shape, dtype=bool)

    m = (d1 <= 0.0) & (d2 <= 0.0)
    u[m] = 1.0
    done |= m

    m = (~done) & (d3 >= 0.0) & (d4 <= d3)
    v[m] = 1.0
    done |= m

    m = (~done) & (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    if np.any(m):
        den = d1[m] - d3[m]
        t = np.divide(d1[m], den, out=np.zeros_like(den), where=den > 1e-15)
        u[m] = 1.0 - t
        v[m] = t
    done |= m

    m = (~done) & (d6 >= 0.0) & (d5 <= d6)
    w[m] = 1.0
    done |= m

    m = (~done) & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    if np.any(m):
        den = d2[m] - d6[m]
        t = np.divide(d2[m], den, out=np.zeros_like(den), where=den > 1e-15)
        u[m] = 1.0 - t
        w[m] = t
    done |= m

    m = (~done) & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    if np.any(m):
        num = d4[m] - d3[m]
        den = num + (d5[m] - d6[m])
        t = np.divide(num, den, out=np.zeros_like(den), where=den > 1e-15)
        v[m] = 1.0 - t
        w[m] = t
    done |= m

    m = ~done
    if np.any(m):
        tot = va + vb + vc
        inv = np.divide(1.0, tot, out=np.zeros_like(d1), where=tot > 1e-15)
        v_in = vb * inv
        w_in = vc * inv
        u_in = 1.0 - v_in - w_in
        deg = tot <= 1e-15
        np.copyto(u, np.where(deg, 1.0, u_in), where=m)
        np.copyto(v, np.where(deg, 0.0, v_in), where=m)
        np.copyto(w, np.where(deg, 0.0, w_in), where=m)

    closest = u[..., None] * v0 + v[..., None] * v1 + w[..., None] * v2
    return closest, u, v, w


# =========================================================================
# 2. DISTORTION & SPIKE METRICS (SHARED DEFINITION)
# =========================================================================
def _tri_frames(p, tris):
    e1 = p[tris[:, 1]] - p[tris[:, 0]]
    e2 = p[tris[:, 2]] - p[tris[:, 0]]
    l1 = np.maximum(np.linalg.norm(e1, axis=1), 1e-9)
    u = e1 / l1[:, None]
    b = np.einsum("ij,ij->i", e2, u)
    c = np.linalg.norm(e2 - b[:, None] * u, axis=1)
    return l1, b, c


def deformation_scales(rest_verts, posed_verts, tris):
    """Principal stretch factors (s_max, s_min) per triangle from rest to posed."""
    a0, b0, c0 = _tri_frames(rest_verts, tris)
    a1, b1, c1 = _tri_frames(posed_verts, tris)
    c0 = np.maximum(c0, 1e-9)
    f00 = a1 / a0
    f01 = (b1 - f00 * b0) / c0
    f11 = c1 / c0
    s1 = f00 ** 2 + f01 ** 2 + f11 ** 2
    s2 = np.sqrt((f00 ** 2 + f01 ** 2 - f11 ** 2) ** 2 + 4.0 * (f01 * f11) ** 2)
    return np.sqrt((s1 + s2) / 2.0), np.sqrt(np.maximum((s1 - s2) / 2.0, 0.0))


def count_bad_edges(rest_verts, posed_verts, eu, ev, min_len=SPIKE_MIN_LEN, min_ratio=SPIKE_MIN_RATIO, floor=SPIKE_REST_FLOOR):
    """Shared bad-edge rule on deduplicated undirected edges."""
    if len(eu) == 0:
        return 0, 0.0
    l0 = np.linalg.norm(rest_verts[eu] - rest_verts[ev], axis=1)
    l1 = np.linalg.norm(posed_verts[eu] - posed_verts[ev], axis=1)
    bad = (l1 > min_len) & (l1 > min_ratio * np.maximum(l0, floor))
    worst = float((l1 - l0)[bad].max()) if np.any(bad) else 0.0
    return int(np.count_nonzero(bad)), worst


def compute_spikes(
    rest_verts,
    posed_verts,
    tris=None,
    eu=None,
    ev=None,
    t_dev=SPIKE_DEV_THRESHOLD,
    min_bad_edges=SPIKE_MIN_BAD_EDGES,
    min_len=SPIKE_MIN_LEN,
    min_ratio=SPIKE_MIN_RATIO,
    floor=SPIKE_REST_FLOOR,
    corner_dev=2.5,
    corner_ratio=6.0,
    corner_min_len=2.5,
):
    """
    Spec B1 spike metric: a vertex i is a spike when:
      1. dev_i = ||d_i - mean_{j in N(i)} d_j|| >= t_dev, and
      2. at least min_bad_edges incident undirected edges satisfy the stretched-edge rule.
    """
    rest = np.asarray(rest_verts, dtype=np.float64)
    posed = np.asarray(posed_verts, dtype=np.float64)
    n = len(rest)
    if n == 0:
        return {
            "spike_verts": 0,
            "spike_max_dev": 0.0,
            "spike_mask": np.zeros(0, dtype=bool),
            "vert_dev": np.zeros(0, dtype=np.float64),
        }
    if eu is None or ev is None:
        if tris is None or len(tris) == 0:
            return {
                "spike_verts": 0,
                "spike_max_dev": 0.0,
                "spike_mask": np.zeros(n, dtype=bool),
                "vert_dev": np.zeros(n, dtype=np.float64),
            }
        eu, ev = unique_edges(tris)
    if len(eu) == 0:
        return {
            "spike_verts": 0,
            "spike_max_dev": 0.0,
            "spike_mask": np.zeros(n, dtype=bool),
            "vert_dev": np.zeros(n, dtype=np.float64),
        }

    disp = posed - rest
    l0 = np.linalg.norm(rest[eu] - rest[ev], axis=1)
    l1 = np.linalg.norm(posed[eu] - posed[ev], axis=1)
    den = np.maximum(l0, floor)
    bad = (l1 > min_len) & (l1 > min_ratio * den)
    if np.any(bad):
        bad_edge_counts = np.bincount(eu[bad], minlength=n) + np.bincount(ev[bad], minlength=n)
    else:
        bad_edge_counts = np.zeros(n, dtype=np.int32)

    ratios = l1 / den
    bad_corner = (l1 >= corner_min_len) & (ratios >= corner_ratio)
    max_v_ratio = np.zeros(n, dtype=np.float64)
    max_v_l1 = np.zeros(n, dtype=np.float64)
    if np.any(bad_corner):
        np.maximum.at(max_v_ratio, eu[bad_corner], ratios[bad_corner])
        np.maximum.at(max_v_ratio, ev[bad_corner], ratios[bad_corner])
        np.maximum.at(max_v_l1, eu[bad_corner], l1[bad_corner])
        np.maximum.at(max_v_l1, ev[bad_corner], l1[bad_corner])

    deg = np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n)
    nb_sum = np.zeros((n, 3), dtype=np.float64)
    np.add.at(nb_sum, eu, disp[ev])
    np.add.at(nb_sum, ev, disp[eu])
    has_nbr = deg > 0
    nb_mean = np.zeros((n, 3), dtype=np.float64)
    nb_mean[has_nbr] = nb_sum[has_nbr] / deg[has_nbr, None]
    vert_dev = np.where(has_nbr, np.linalg.norm(disp - nb_mean, axis=1), 0.0)

    spike_mask = (
        ((vert_dev >= t_dev) & (bad_edge_counts >= min_bad_edges))
        | ((vert_dev >= corner_dev) & (max_v_ratio >= corner_ratio) & (max_v_l1 >= corner_min_len))
    )
    spike_verts = int(np.count_nonzero(spike_mask))
    spike_max_dev = float(vert_dev[spike_mask].max()) if spike_verts > 0 else 0.0
    return {
        "spike_verts": spike_verts,
        "spike_max_dev": spike_max_dev,
        "spike_mask": spike_mask,
        "vert_dev": vert_dev,
    }


def _shared_tri_edge_pairs(tris):
    """Returns (edge_tri_a, edge_tri_b) for interior edges shared by consecutive triangles."""
    m = len(tris)
    if m < 2:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e = np.vstack((tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]))
    t_ids = np.tile(np.arange(m, dtype=np.int32), 3)
    keep = e[:, 0] != e[:, 1]
    e, t_ids = e[keep], t_ids[keep]
    if len(e) < 2:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e.sort(axis=1)
    order = np.lexsort((t_ids, e[:, 1], e[:, 0]))
    es = e[order]
    ts = t_ids[order]
    same = (es[:-1, 0] == es[1:, 0]) & (es[:-1, 1] == es[1:, 1]) & (ts[:-1] != ts[1:])
    return ts[:-1][same], ts[1:][same]


def compute_folds(rest_verts, posed_verts, tris, vert_dev=None, flip_dot=-0.1736, smooth_rest_dot=0.35, min_dev=0.75):
    """
    Independent fold/crease/flip metric (R3):
      - Detects triangles whose face normal flips > 100 deg vs rest AND kinks > 90 deg
        against a neighbor (or experiences a > 100 deg new dihedral fold from a smooth rest edge),
        localized by vert_dev >= min_dev so rigid/whole-lining shifts do not false-trigger.
      - Reports normal_spread = max dihedral angle increase (deg) across smooth-at-rest edges.
    """
    rest = np.asarray(rest_verts, dtype=np.float64)
    posed = np.asarray(posed_verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    m = len(tris)
    if len(rest) == 0 or m == 0:
        return {"fold_tris": 0, "normal_spread": 0.0, "fold_mask": np.zeros(m, dtype=bool)}

    if vert_dev is None:
        eu, ev = unique_edges(tris)
        vert_dev = compute_spikes(rest, posed, eu=eu, ev=ev)["vert_dev"]

    area0 = tri_areas(rest, tris)
    area1 = tri_areas(posed, tris)
    valid_t = (area0 > TRI_MIN_AREA) & (area1 > 1e-4)
    if not np.any(valid_t):
        return {"fold_tris": 0, "normal_spread": 0.0, "fold_mask": np.zeros(m, dtype=bool)}

    fn0 = compute_face_normals(rest, tris)
    fn1 = compute_face_normals(posed, tris)
    tri_dev = np.max(vert_dev[tris], axis=1)
    local_t = valid_t & (tri_dev >= min_dev)

    ta, tb = _shared_tri_edge_pairs(tris)
    fold_mask = np.zeros(m, dtype=bool)
    normal_spread = 0.0
    has_kink_nbr = np.zeros(m, dtype=bool)

    if len(ta) > 0:
        valid_e = valid_t[ta] & valid_t[tb]
        if np.any(valid_e):
            ta_v, tb_v = ta[valid_e], tb[valid_e]
            d0 = np.clip(np.einsum("ij,ij->i", fn0[ta_v], fn0[tb_v]), -1.0, 1.0)
            d1 = np.clip(np.einsum("ij,ij->i", fn1[ta_v], fn1[tb_v]), -1.0, 1.0)
            ang0 = np.degrees(np.arccos(d0))
            ang1 = np.degrees(np.arccos(d1))
            edge_dev = np.maximum(tri_dev[ta_v], tri_dev[tb_v])
            smooth_local = (d0 > smooth_rest_dot) & (edge_dev >= min_dev)

            if np.any(smooth_local):
                inc = np.maximum(0.0, ang1[smooth_local] - ang0[smooth_local])
                normal_spread = float(inc.max()) if len(inc) else 0.0

            new_crease = smooth_local & (d1 < flip_dot)
            if np.any(new_crease):
                fold_mask[ta_v[new_crease]] = True
                fold_mask[tb_v[new_crease]] = True

            kink = d1 < 0.0
            if np.any(kink):
                has_kink_nbr[ta_v[kink]] = True
                has_kink_nbr[tb_v[kink]] = True

    flip_vs_rest = np.einsum("ij,ij->i", fn0, fn1) < flip_dot
    fold_mask |= (local_t & flip_vs_rest & has_kink_nbr)
    return {
        "fold_tris": int(np.count_nonzero(fold_mask)),
        "normal_spread": float(normal_spread),
        "fold_mask": fold_mask,
    }


def compute_distortion(rest_verts, posed_verts, tris, eu=None, ev=None):
    rest = np.asarray(rest_verts, dtype=np.float64)
    posed = np.asarray(posed_verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    if len(rest) == 0 or len(tris) == 0:
        return {
            "smear": 0,
            "crush": 0,
            "stretch_edges": 0,
            "worst_edge_stretch": 0.0,
            "spike_verts": 0,
            "spike_max_dev": 0.0,
            "fold_tris": 0,
            "normal_spread": 0.0,
            "median_scale": 1.0,
            "max_move": 0.0,
        }

    if eu is None or ev is None:
        eu, ev = unique_edges(tris)

    ok = tri_areas(rest, tris) > TRI_MIN_AREA
    s_max, s_min = deformation_scales(rest, posed, tris)
    aniso = np.where(ok, s_max / np.maximum(s_min, 1e-6), 1.0)
    smear = int(np.count_nonzero(ok & (aniso > SMEAR_ANISO)))
    crush = int(np.count_nonzero(ok & (s_min < CRUSH_MIN_SCALE)))
    bad_edges, worst_stretch = count_bad_edges(rest, posed, eu, ev)
    spikes = compute_spikes(rest, posed, eu=eu, ev=ev)
    folds = compute_folds(rest, posed, tris, vert_dev=spikes["vert_dev"])
    return {
        "smear": smear,
        "crush": crush,
        "stretch_edges": bad_edges,
        "worst_edge_stretch": worst_stretch,
        "spike_verts": spikes["spike_verts"],
        "spike_max_dev": spikes["spike_max_dev"],
        "fold_tris": folds["fold_tris"],
        "normal_spread": folds["normal_spread"],
        "median_scale": float(np.median(s_max[ok])) if np.any(ok) else 1.0,
        "max_move": float(np.linalg.norm(posed - rest, axis=1).max()),
    }


# =========================================================================
# 3. BODY SURFACE & SIGNED-DISTANCE ORACLE
# =========================================================================
@dataclass
class BodySurface:
    verts: np.ndarray
    tris: np.ndarray
    vert_normals: np.ndarray
    face_normals: np.ndarray
    tri_centers: np.ndarray
    tri_tree: cKDTree
    vert_tree: cKDTree
    v_tri_map: np.ndarray
    z_min: float
    z_max: float
    x_abs_max: float
    y_mid: float


def _build_vertex_tri_map(num_verts, tris, max_inc=10):
    v_map = np.full((num_verts, max_inc), -1, dtype=np.int32)
    counts = np.zeros(num_verts, dtype=np.int32)
    for ti in range(len(tris)):
        for c in range(3):
            v = int(tris[ti, c])
            slot = int(counts[v])
            if slot < max_inc:
                v_map[v, slot] = ti
                counts[v] = slot + 1
    return v_map


def prepare_body_surface(body_verts, body_tris, body_normals=None):
    verts = np.asarray(body_verts, dtype=np.float64)
    tris = np.asarray(body_tris, dtype=np.int32)
    if len(verts) == 0 or len(tris) == 0:
        raise ValueError("BodySurface requires non-empty vertices and triangles.")

    face_normals = compute_face_normals(verts, tris)
    if body_normals is not None and len(body_normals) == len(verts):
        vert_normals = normalize_rows(body_normals)
        zero = np.linalg.norm(vert_normals, axis=1) <= 1e-8
        if np.any(zero):
            vert_normals[zero] = compute_vertex_normals(verts, tris)[zero]
    else:
        vert_normals = compute_vertex_normals(verts, tris)

    tri_centers = (verts[tris[:, 0]] + verts[tris[:, 1]] + verts[tris[:, 2]]) / 3.0
    return BodySurface(
        verts=verts,
        tris=tris,
        vert_normals=vert_normals,
        face_normals=face_normals,
        tri_centers=tri_centers,
        tri_tree=cKDTree(tri_centers, balanced_tree=False),
        vert_tree=cKDTree(verts, balanced_tree=False),
        v_tri_map=_build_vertex_tri_map(len(verts), tris),
        z_min=float(verts[:, 2].min()),
        z_max=float(verts[:, 2].max()),
        x_abs_max=float(np.abs(verts[:, 0]).max()),
        y_mid=float(np.median(verts[:, 1])),
    )


def _query_signed_distance_chunk(pts, body_surf, eps=EPS, k_tri=16, k_vert=4):
    p_count = len(pts)
    kt = min(k_tri, len(body_surf.tri_centers))
    _, cand_t = body_surf.tri_tree.query(pts, k=kt)
    if kt == 1:
        cand_t = cand_t[:, None]

    kv = min(k_vert, len(body_surf.verts))
    _, cand_v = body_surf.vert_tree.query(pts, k=kv)
    if kv == 1:
        cand_v = cand_v[:, None]
    v_tris = body_surf.v_tri_map[cand_v].reshape(p_count, -1)

    all_cands = np.hstack((cand_t.astype(np.int32), v_tris))
    valid = all_cands >= 0
    safe_cands = np.where(valid, all_cands, 0)

    t_idx = body_surf.tris[safe_cands]
    v0 = body_surf.verts[t_idx[:, :, 0]]
    v1 = body_surf.verts[t_idx[:, :, 1]]
    v2 = body_surf.verts[t_idx[:, :, 2]]

    cp, bu, bv, bw = closest_points_on_triangles(pts, v0, v1, v2)
    diff = pts[:, None, :] - cp
    dists = np.linalg.norm(diff, axis=2)

    fn = body_surf.face_normals[safe_cands]
    vn = (
        body_surf.vert_normals[t_idx[:, :, 0]] * bu[..., None]
        + body_surf.vert_normals[t_idx[:, :, 1]] * bv[..., None]
        + body_surf.vert_normals[t_idx[:, :, 2]] * bw[..., None]
    )
    vn_len = np.linalg.norm(vn, axis=2, keepdims=True)
    deg_vn = ~(vn_len[..., 0] > 1e-8)
    np.divide(vn, vn_len, out=vn, where=vn_len > 1e-8)
    if np.any(deg_vn):
        vn[deg_vn] = fn[deg_vn]

    sd_vn = np.einsum("pcj,pcj->pc", diff, vn)
    sd_fn = np.einsum("pcj,pcj->pc", diff, fn)

    dists_masked = np.where(valid, dists, np.inf)
    best_c = np.argmin(dists_masked, axis=1)
    rows = np.arange(p_count)

    d_min = dists_masked[rows, best_c]
    signed_dist = sd_vn[rows, best_c]
    nearest_tri = safe_cands[rows, best_c]

    tie_lim = d_min + np.minimum(0.35, 0.20 + 0.25 * d_min)
    near = valid & (dists <= tie_lim[:, None])
    pos_tol = max(2.0 * eps, 0.002)
    any_pos_near = np.any(near & ((sd_vn > pos_tol) | (sd_fn > pos_tol)), axis=1)

    is_viol = signed_dist < -eps
    confirmed = is_viol & (~any_pos_near)
    suspect = is_viol & any_pos_near

    return signed_dist, d_min, is_viol, confirmed, suspect, nearest_tri


def query_signed_distance(pts, body_surf, eps=EPS, k_tri=16, k_vert=4, chunk_size=DEFAULT_QUERY_CHUNK_SIZE):
    """
    Evaluates signed distance (positive = outside body surface) at query points pts (P, 3).
    Uses row-wise chunking to cap peak memory while remaining bit-identical to unchunked evaluation.
    Returns dict with signed_dist, min_dist, is_viol, confirmed, suspect, nearest_tri.
    """
    pts = np.asarray(pts, dtype=np.float64)
    p_count = len(pts)
    if p_count == 0:
        empty_f = np.zeros(0, dtype=np.float64)
        empty_b = np.zeros(0, dtype=bool)
        empty_i = np.zeros(0, dtype=np.int32)
        return {
            "signed_dist": empty_f, "min_dist": empty_f,
            "is_viol": empty_b, "confirmed": empty_b, "suspect": empty_b,
            "nearest_tri": empty_i,
        }

    if chunk_size is None or chunk_size <= 0 or p_count <= chunk_size:
        sd, dm, iv, cf, sp, nt = _query_signed_distance_chunk(pts, body_surf, eps=eps, k_tri=k_tri, k_vert=k_vert)
        return {
            "signed_dist": sd, "min_dist": dm,
            "is_viol": iv, "confirmed": cf, "suspect": sp,
            "nearest_tri": nt,
        }

    signed_dist = np.empty(p_count, dtype=np.float64)
    min_dist = np.empty(p_count, dtype=np.float64)
    is_viol = np.empty(p_count, dtype=bool)
    confirmed = np.empty(p_count, dtype=bool)
    suspect = np.empty(p_count, dtype=bool)
    nearest_tri = np.empty(p_count, dtype=np.int32)

    for start in range(0, p_count, int(chunk_size)):
        end = min(start + int(chunk_size), p_count)
        sd, dm, iv, cf, sp, nt = _query_signed_distance_chunk(pts[start:end], body_surf, eps=eps, k_tri=k_tri, k_vert=k_vert)
        signed_dist[start:end] = sd
        min_dist[start:end] = dm
        is_viol[start:end] = iv
        confirmed[start:end] = cf
        suspect[start:end] = sp
        nearest_tri[start:end] = nt

    return {
        "signed_dist": signed_dist,
        "min_dist": min_dist,
        "is_viol": is_viol,
        "confirmed": confirmed,
        "suspect": suspect,
        "nearest_tri": nearest_tri,
    }


def _body_poke_mask(
    body_surf,
    cloth_verts,
    cloth_tris,
    max_dist=DEFAULT_POKE_MAX_DIST,
    eps=EPS,
    k_c=8,
    chunk_size=DEFAULT_QUERY_CHUNK_SIZE,
    rest_body_verts=None,
    rest_cloth_verts=None,
    overhang_dz=None,
):
    """Body vertices sitting on the outer side of a nearby cloth triangle's interior."""
    out = np.zeros(len(body_surf.verts), dtype=bool)
    if len(cloth_tris) == 0 or len(cloth_verts) == 0:
        return out
    cloth_verts = np.asarray(cloth_verts, dtype=np.float64)
    cloth_tris = np.asarray(cloth_tris, dtype=np.int32)

    used_verts = cloth_verts[np.unique(cloth_tris)]
    bmin = used_verts.min(axis=0) - max_dist
    bmax = used_verts.max(axis=0) + max_dist
    in_box = np.all((body_surf.verts >= bmin) & (body_surf.verts <= bmax), axis=1)
    if not np.any(in_box):
        return out
    b_idx = np.where(in_box)[0]
    b_pts = body_surf.verts[b_idx]
    b_norms = body_surf.vert_normals[b_idx]

    c_centers = (cloth_verts[cloth_tris[:, 0]] + cloth_verts[cloth_tris[:, 1]] + cloth_verts[cloth_tris[:, 2]]) / 3.0
    c_norms = compute_face_normals(cloth_verts, cloth_tris)
    c_tree = cKDTree(c_centers, balanced_tree=False)
    kc = min(k_c, len(cloth_tris))

    step = len(b_idx) if (chunk_size is None or chunk_size <= 0) else int(chunk_size)
    for start in range(0, len(b_idx), step):
        end = min(start + step, len(b_idx))
        pts_c = b_pts[start:end]
        norms_c = b_norms[start:end]

        _, cand = c_tree.query(pts_c, k=kc)
        if kc == 1:
            cand = cand[:, None]

        ct = cloth_tris[cand]
        cp, bu, bv, bw = closest_points_on_triangles(
            pts_c, cloth_verts[ct[:, :, 0]], cloth_verts[ct[:, :, 1]], cloth_verts[ct[:, :, 2]]
        )
        diff = pts_c[:, None, :] - cp
        dists = np.linalg.norm(diff, axis=2)
        cn = c_norms[cand]
        sd = np.einsum("bkj,bkj->bk", diff, cn)
        bn_dot = np.einsum("bj,bkj->bk", norms_c, cn)
        interior = (bu > 0.02) & (bv > 0.02) & (bw > 0.02)
        poke = interior & (bn_dot > 0.25) & (sd > eps) & (dists < max_dist)
        if rest_body_verts is not None and rest_cloth_verts is not None and overhang_dz is not None:
            b_rest_z = rest_body_verts[b_idx[start:end], 2][:, None]
            tri_rest_z = (
                rest_cloth_verts[ct[:, :, 0], 2] * bu
                + rest_cloth_verts[ct[:, :, 1], 2] * bv
                + rest_cloth_verts[ct[:, :, 2], 2] * bw
            )
            poke &= (np.abs(b_rest_z - tri_rest_z) <= overhang_dz)
        out[b_idx[start:end]] = np.any(poke, axis=1)
    return out


def build_rest_oracle(
    rest_verts,
    rest_tris,
    rest_body_surf,
    eps_rest=DEFAULT_EPS_REST,
    poke_max_dist=DEFAULT_POKE_MAX_DIST,
    outer_cloth_verts=None,
):
    """
    Vertices outside/on the body at rest (signed_dist >= -eps_rest) must remain outside.
    Vertices already inside at rest (and >=75% inward-facing linings covered by an outer layer) are excluded.
    """
    rest_verts = np.asarray(rest_verts, dtype=np.float64)
    rest_tris = np.asarray(rest_tris, dtype=np.int32)
    eu, ev = unique_edges(rest_tris)
    q = query_signed_distance(rest_verts, rest_body_surf, eps=EPS)
    vert_ok = q["signed_dist"] >= -eps_rest
    if outer_cloth_verts is not None and len(outer_cloth_verts) > 0 and len(rest_verts) > 0 and len(rest_tris) > 0 and np.any(vert_ok):
        vnorms = compute_vertex_normals(rest_verts, rest_tris)
        bn = rest_body_surf.face_normals[q["nearest_tri"]]
        inward_frac = float(np.mean(np.einsum("ij,ij->i", vnorms, bn) < -0.15))
        if inward_frac >= 0.75:
            od, _ = cKDTree(np.asarray(outer_cloth_verts, dtype=np.float64)).query(rest_verts, k=1)
            if float(np.mean(od < 1.0)) >= 0.75:
                vert_ok = np.zeros(len(rest_verts), dtype=bool)
    edge_ok = (vert_ok[eu] & vert_ok[ev]) if len(eu) > 0 else np.zeros(0, dtype=bool)
    tri_ok = np.all(vert_ok[rest_tris], axis=1) if len(rest_tris) > 0 else np.zeros(0, dtype=bool)
    active_tris = rest_tris[tri_ok]
    rest_poke = _body_poke_mask(rest_body_surf, rest_verts, active_tris, max_dist=poke_max_dist, eps=EPS)
    return {
        "vert_ok": vert_ok,
        "edge_ok": edge_ok,
        "tri_ok": tri_ok,
        "eu": eu,
        "ev": ev,
        "v_areas": vertex_areas(rest_verts, rest_tris),
        "rest_signed": q["signed_dist"],
        "rest_dist": q["min_dist"],
        "rest_body_z": rest_body_surf.tri_centers[q["nearest_tri"], 2] if len(rest_verts) > 0 else np.zeros(0, dtype=np.float64),
        "rest_body_poke": rest_poke,
    }


# =========================================================================
# 4. CLUSTERING & LANDMARK LABELS
# =========================================================================
def landmark_label(pt, body_surf):
    """Deterministic anatomical region label from rest coordinates relative to body bbox."""
    x, y, z = float(pt[0]), float(pt[1]), float(pt[2])
    span = max(1.0, body_surf.z_max - body_surf.z_min)
    z_rel = (z - body_surf.z_min) / span
    side = "_L" if x < -0.8 else ("_R" if x > 0.8 else "")
    front = y >= body_surf.y_mid - 1.0

    if z_rel > 0.90:
        return "head_neck"
    if z_rel > 0.62 and abs(x) > max(12.0, 0.28 * body_surf.x_abs_max):
        return "arm" + (side or ("_L" if x < 0 else "_R"))
    if 0.68 <= z_rel <= 0.86:
        if front and abs(x) < 2.8:
            return "cleavage"
        if front:
            return "breast" + side
        return "chest_back"
    if 0.50 <= z_rel < 0.68:
        return "belly" if front else "waist_back"
    if 0.36 <= z_rel < 0.50:
        if front and abs(x) < 2.5:
            return "crotch"
        return ("hip" if front else "glute") + side
    if 0.18 <= z_rel < 0.36:
        return "thigh" + (side or ("_L" if x < 0 else "_R"))
    if 0.05 <= z_rel < 0.18:
        return "calf" + (side or ("_L" if x < 0 else "_R"))
    return "foot" + (side or ("_L" if x < 0 else "_R"))


def _cluster_violations(rest_verts, posed_verts, tris, eu, ev, viol_vert_mask, vert_depth, rest_body_surf, seam_pairs=None):
    v_idx = np.where(viol_vert_mask)[0]
    if len(v_idx) == 0:
        return []

    n = len(rest_verts)
    edge_on = viol_vert_mask[eu] & viol_vert_mask[ev] if len(eu) > 0 else np.zeros(0, dtype=bool)
    cu = eu[edge_on]
    cv = ev[edge_on]
    if seam_pairs is not None and len(seam_pairs) > 0:
        sp_on = viol_vert_mask[seam_pairs[:, 0]] & viol_vert_mask[seam_pairs[:, 1]]
        if np.any(sp_on):
            cu = np.concatenate((cu, seam_pairs[sp_on, 0]))
            cv = np.concatenate((cv, seam_pairs[sp_on, 1]))

    if len(cu) > 0:
        adj = csr_matrix((np.ones(len(cu), dtype=np.int8), (cu, cv)), shape=(n, n))
        _, labels = connected_components(adj, directed=False, return_labels=True)
    else:
        labels = np.arange(n, dtype=np.int32)

    raw_clusters = []
    for cid in np.unique(labels[v_idx]):
        mem = np.where(viol_vert_mask & (labels == cid))[0]
        pts_r = rest_verts[mem]
        pts_p = posed_verts[mem]
        depths = vert_depth[mem]
        center_r = pts_r.mean(axis=0)
        raw_clusters.append({
            "size": int(len(mem)),
            "max_depth": float(depths.max()) if len(depths) else 0.0,
            "p99_depth": float(np.percentile(depths, 99)) if len(depths) else 0.0,
            "bbox": (pts_p.min(axis=0).tolist(), pts_p.max(axis=0).tolist()),
            "rest_center": center_r.tolist(),
            "base_label": landmark_label(center_r, rest_body_surf),
        })

    raw_clusters.sort(key=lambda c: (-c["size"], -c["max_depth"], tuple(c["rest_center"])))
    label_counts = {}
    for c in raw_clusters:
        base = c["base_label"]
        cnt = label_counts.get(base, 0) + 1
        label_counts[base] = cnt
        c["label"] = base if cnt == 1 else f"{base}_{cnt}"
    return raw_clusters


def _coincident_seam_pairs(verts):
    if len(verts) < 2:
        return None
    pa = cKDTree(verts).query_pairs(r=1e-4, output_type="ndarray")
    return pa.astype(np.int32) if len(pa) > 0 else None


# =========================================================================
# 5. SHAPE SCORECARD (PER POSE & MULTI-POSE)
# =========================================================================
@dataclass
class PoseScore:
    pose_key: str
    n_contact: int
    tris_count: int
    area_contact: float
    pen_confirmed: int
    pen_suspect: int
    pen_area_confirmed: float
    pen_tris: int
    pen_max: float
    pen_p99: float
    body_poke: int
    smear: int
    crush: int
    stretch_edges: int
    worst_edge_stretch: float
    spike_verts: int
    spike_max_dev: float
    float_n: int
    grow: float
    mid_cross: int
    pen_overhang: int = 0
    pen_tris_legacy: int = 0
    pen_face_samples: int = 0
    fold_tris: int = 0
    normal_spread: float = 0.0
    clusters: list = field(default_factory=list)
    contact_mask: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=bool))


def score_shape_pose(
    rest_verts,
    posed_verts,
    tris,
    posed_body_surf,
    oracle,
    rest_body_surf=None,
    orig_posed_verts=None,
    pose_key="pose@1.0",
    eps=EPS,
    contact_r=DEFAULT_CONTACT_R,
    float_margin=DEFAULT_FLOAT_MARGIN,
    poke_max_dist=DEFAULT_POKE_MAX_DIST,
    seam_pairs=None,
    exclude_overhang=False,
    overhang_dz=DEFAULT_OVERHANG_DZ,
):
    rest = np.asarray(rest_verts, dtype=np.float64)
    posed = np.asarray(posed_verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    n = len(rest)
    if rest_body_surf is None:
        rest_body_surf = posed_body_surf

    vert_ok = oracle["vert_ok"]
    edge_ok = oracle["edge_ok"]
    tri_ok = oracle["tri_ok"]
    eu, ev = oracle["eu"], oracle["ev"]
    v_areas = oracle["v_areas"]

    has_topo_match = len(rest_body_surf.tri_centers) == len(posed_body_surf.tri_centers)
    rest_bz = oracle.get("rest_body_z")

    # 1. Vertices
    v_q = query_signed_distance(posed, posed_body_surf, eps=eps)
    v_conf = vert_ok & v_q["confirmed"]
    v_susp = vert_ok & v_q["suspect"]
    contact_mask = vert_ok & (v_q["min_dist"] <= contact_r)

    pen_overhang = 0
    if has_topo_match and rest_bz is not None and len(v_conf) > 0:
        hit_bz = rest_body_surf.tri_centers[v_q["nearest_tri"], 2]
        overhang_v = v_conf & (np.abs(hit_bz - rest_bz) > overhang_dz)
        pen_overhang = int(np.count_nonzero(overhang_v))
        if exclude_overhang and pen_overhang > 0:
            v_conf = v_conf & (~overhang_v)

    # 2. Edge midpoints
    if len(eu) > 0 and np.any(edge_ok):
        e_idx = np.where(edge_ok)[0]
        e_pts = 0.5 * (posed[eu[e_idx]] + posed[ev[e_idx]])
        e_q = query_signed_distance(e_pts, posed_body_surf, eps=eps)
        e_conf_sub = e_q["confirmed"]
        if exclude_overhang and has_topo_match and rest_bz is not None and np.any(e_conf_sub):
            e_start_z = 0.5 * (rest_bz[eu[e_idx]] + rest_bz[ev[e_idx]])
            e_hit_z = rest_body_surf.tri_centers[e_q["nearest_tri"], 2]
            e_conf_sub = e_conf_sub & (np.abs(e_hit_z - e_start_z) <= overhang_dz)
        e_conf_full = np.zeros(len(eu), dtype=bool)
        e_conf_full[e_idx] = e_conf_sub
        e_depths = np.maximum(0.0, -e_q["signed_dist"][e_conf_sub])
    else:
        e_conf_full = np.zeros(len(eu), dtype=bool)
        e_depths = np.zeros(0, dtype=np.float64)

    # 3. Triangle centroids, adaptive coarse sampling & triangle-level violations
    if len(tris) > 0 and np.any(tri_ok):
        t_idx = np.where(tri_ok)[0]
        c_pts = (posed[tris[t_idx, 0]] + posed[tris[t_idx, 1]] + posed[tris[t_idx, 2]]) / 3.0
        c_q = query_signed_distance(c_pts, posed_body_surf, eps=eps)
        c_conf_sub = c_q["confirmed"]
        if exclude_overhang and has_topo_match and rest_bz is not None and np.any(c_conf_sub):
            c_start_z = (rest_bz[tris[t_idx, 0]] + rest_bz[tris[t_idx, 1]] + rest_bz[tris[t_idx, 2]]) / 3.0
            c_hit_z = rest_body_surf.tri_centers[c_q["nearest_tri"], 2]
            c_conf_sub = c_conf_sub & (np.abs(c_hit_z - c_start_z) <= overhang_dz)
        c_conf_full = np.zeros(len(tris), dtype=bool)
        c_conf_full[t_idx] = c_conf_sub
        c_depths = np.maximum(0.0, -c_q["signed_dist"][c_conf_sub])

        tri_vert_conf = np.any(v_conf[tris], axis=1)
        tri_conf_legacy = tri_ok & (tri_vert_conf | c_conf_full)
        if np.any(e_conf_full):
            bad_e_set = set(zip(eu[e_conf_full].tolist(), ev[e_conf_full].tolist()))
            for ti in t_idx:
                if tri_conf_legacy[ti]:
                    continue
                a, b, c = int(tris[ti, 0]), int(tris[ti, 1]), int(tris[ti, 2])
                if (min(a, b), max(a, b)) in bad_e_set or (min(b, c), max(b, c)) in bad_e_set or (min(c, a), max(c, a)) in bad_e_set:
                    tri_conf_legacy[ti] = True
        pen_tris_legacy = int(np.count_nonzero(tri_conf_legacy))

        tri_conf = tri_conf_legacy.copy()
        tri_face_depth = np.zeros(len(tris), dtype=np.float64)
        tri_face_depth[t_idx] = np.where(c_conf_sub, np.maximum(0.0, -c_q["signed_dist"]), 0.0)

        # Adaptive barycentric sampling (<= 1.5u spacing) on coarse triangles (> 2.5u)
        tv0, tv1, tv2 = posed[tris[t_idx, 0]], posed[tris[t_idx, 1]], posed[tris[t_idx, 2]]
        p_max_e = np.maximum(
            np.linalg.norm(tv1 - tv0, axis=1),
            np.maximum(np.linalg.norm(tv2 - tv1, axis=1), np.linalg.norm(tv0 - tv2, axis=1)),
        )
        f_depth_chunks = []
        pen_face_samples = 0
        coarse_pos = np.where(p_max_e > 2.5)[0]
        if len(coarse_pos) > 0:
            n_subs = np.clip(np.ceil(p_max_e[coarse_pos] / 1.5).astype(np.int32), 4, 8)
            for n_sub in np.unique(n_subs):
                sub_t = t_idx[coarse_pos[n_subs == n_sub]]
                b_list = []
                for bi in range(n_sub + 1):
                    for bj in range(n_sub + 1 - bi):
                        bk = n_sub - bi - bj
                        if (bi == n_sub) or (bj == n_sub) or (bk == n_sub):
                            continue
                        if (n_sub % 2 == 0) and (
                            (bi == n_sub // 2 and bj == n_sub // 2)
                            or (bj == n_sub // 2 and bk == n_sub // 2)
                            or (bk == n_sub // 2 and bi == n_sub // 2)
                        ):
                            continue
                        if (n_sub % 3 == 0) and (bi == n_sub // 3 and bj == n_sub // 3):
                            continue
                        b_list.append((bi / n_sub, bj / n_sub, bk / n_sub))
                if not b_list:
                    continue
                bary = np.array(b_list, dtype=np.float64)
                s_cnt = len(bary)
                t_verts = posed[tris[sub_t]]
                f_pts = np.einsum("sc,mcj->msj", bary, t_verts).reshape(-1, 3)
                f_q = query_signed_distance(f_pts, posed_body_surf, eps=eps)
                f_conf_sub = f_q["confirmed"]
                if exclude_overhang and has_topo_match and rest_bz is not None and np.any(f_conf_sub):
                    f_start_z = np.einsum("sc,mc->ms", bary, rest_bz[tris[sub_t]]).reshape(-1)
                    f_hit_z = rest_body_surf.tri_centers[f_q["nearest_tri"], 2]
                    f_conf_sub = f_conf_sub & (np.abs(f_hit_z - f_start_z) <= overhang_dz)
                if np.any(f_conf_sub):
                    pen_face_samples += int(np.count_nonzero(f_conf_sub))
                    f_d = np.where(f_conf_sub, np.maximum(0.0, -f_q["signed_dist"]), 0.0)
                    f_depth_chunks.append(f_d[f_conf_sub])
                    f_mat = f_d.reshape(len(sub_t), s_cnt)
                    c_mat = f_conf_sub.reshape(len(sub_t), s_cnt)
                    tri_hit = np.any(c_mat, axis=1)
                    tri_conf[sub_t[tri_hit]] = True
                    tri_face_depth[sub_t] = np.maximum(tri_face_depth[sub_t], f_mat.max(axis=1))
        f_depths = np.concatenate(f_depth_chunks) if f_depth_chunks else np.zeros(0, dtype=np.float64)
    else:
        tri_conf = np.zeros(len(tris), dtype=bool)
        tri_face_depth = np.zeros(len(tris), dtype=np.float64)
        c_depths = np.zeros(0, dtype=np.float64)
        f_depths = np.zeros(0, dtype=np.float64)
        pen_tris_legacy = 0
        pen_face_samples = 0

    # Depth stats across all confirmed sample points (verts, edge midpoints, centroids, adaptive face grid)
    v_depths = np.maximum(0.0, -v_q["signed_dist"][v_conf])
    all_depths = np.concatenate((v_depths, e_depths, c_depths, f_depths))
    pen_max = float(all_depths.max()) if len(all_depths) else 0.0
    pen_p99 = float(np.percentile(all_depths, 99)) if len(all_depths) else 0.0

    # Cluster violating vertices (include endpoints of face-only pokes so triangle-only pokes form clusters)
    cluster_mask = v_conf.copy()
    cluster_depth = np.where(v_conf, np.maximum(0.0, -v_q["signed_dist"]), 0.0)
    if np.any(tri_conf):
        face_only_tris = np.where(tri_conf & (~np.any(v_conf[tris], axis=1)))[0]
        if len(face_only_tris) > 0:
            fo_t_verts = tris[face_only_tris]
            fo_t_depths = np.maximum(tri_face_depth[face_only_tris], eps)
            for col in range(3):
                vc = fo_t_verts[:, col]
                cluster_mask[vc] = True
                np.maximum.at(cluster_depth, vc, fo_t_depths)

    if seam_pairs is None:
        seam_pairs = _coincident_seam_pairs(rest)
    clusters = _cluster_violations(rest, posed, tris, eu, ev, cluster_mask, cluster_depth, rest_body_surf, seam_pairs=seam_pairs)

    # Reverse check: body vertices poking out of active cloth triangles
    active_tris = tris[tri_ok] if len(tris) > 0 else tris
    poke_mask = _body_poke_mask(
        posed_body_surf, posed, active_tris, max_dist=poke_max_dist, eps=eps,
        rest_body_verts=(rest_body_surf.verts if (exclude_overhang and has_topo_match) else None),
        rest_cloth_verts=(rest if (exclude_overhang and has_topo_match) else None),
        overhang_dz=(overhang_dz if (exclude_overhang and has_topo_match) else None),
    )
    new_poke = poke_mask & (~oracle["rest_body_poke"])
    body_poke = int(np.count_nonzero(new_poke))

    # Distortion, spikes & folds
    if not np.any(vert_ok):
        dist_m = {
            "smear": 0, "crush": 0, "stretch_edges": 0, "worst_edge_stretch": 0.0,
            "spike_verts": 0, "spike_max_dev": 0.0, "fold_tris": 0, "normal_spread": 0.0,
        }
    else:
        dist_m = compute_distortion(rest, posed, tris, eu=eu, ev=ev)

    # Float (over-push): near body at rest & pushed much further out than rest clearance
    near_rest = vert_ok & (oracle["rest_dist"] <= contact_r)
    extra_clear = v_q["signed_dist"] - oracle["rest_signed"]
    float_mask = near_rest & (extra_clear > float_margin)
    float_n = int(np.count_nonzero(float_mask))

    # Grow (extra outward displacement vs author's pre-calibration posed deltas)
    grow = 0.0
    if orig_posed_verts is not None and len(orig_posed_verts) == n:
        orig_q = query_signed_distance(np.asarray(orig_posed_verts, dtype=np.float64), posed_body_surf, eps=eps)
        grow_mask = near_rest | contact_mask | (vert_ok & (orig_q["min_dist"] <= contact_r))
        if np.any(grow_mask):
            extra_out = np.maximum(0.0, v_q["signed_dist"][grow_mask] - orig_q["signed_dist"][grow_mask])
            grow = float(extra_out.mean())

    # Midline X crossing in chest zone (derived purely from body bbox)
    span = max(1.0, rest_body_surf.z_max - rest_body_surf.z_min)
    chest_z_lo = rest_body_surf.z_min + 0.55 * span
    chest_z_hi = rest_body_surf.z_max - 6.0
    in_chest_front = vert_ok & (rest[:, 2] >= chest_z_lo) & (rest[:, 2] <= chest_z_hi) & (rest[:, 1] > rest_body_surf.y_mid)
    mid_cross = int(np.count_nonzero(
        in_chest_front & (
            ((rest[:, 0] < -0.05) & (posed[:, 0] > 0.05))
            | ((rest[:, 0] > 0.05) & (posed[:, 0] < -0.05))
        )
    ))

    return PoseScore(
        pose_key=pose_key,
        n_contact=int(np.count_nonzero(contact_mask)),
        tris_count=len(tris),
        area_contact=float(v_areas[contact_mask].sum()),
        pen_confirmed=int(np.count_nonzero(v_conf)),
        pen_suspect=int(np.count_nonzero(v_susp)),
        pen_area_confirmed=float(v_areas[v_conf].sum()),
        pen_tris=int(np.count_nonzero(tri_conf)),
        pen_max=pen_max,
        pen_p99=pen_p99,
        body_poke=body_poke,
        smear=dist_m["smear"],
        crush=dist_m["crush"],
        stretch_edges=dist_m["stretch_edges"],
        worst_edge_stretch=dist_m["worst_edge_stretch"],
        spike_verts=dist_m["spike_verts"],
        spike_max_dev=dist_m["spike_max_dev"],
        float_n=float_n,
        grow=grow,
        mid_cross=mid_cross,
        pen_overhang=pen_overhang,
        pen_tris_legacy=pen_tris_legacy,
        pen_face_samples=pen_face_samples,
        fold_tris=dist_m["fold_tris"],
        normal_spread=dist_m["normal_spread"],
        clusters=clusters,
        contact_mask=contact_mask,
    )


def score_shape_across_poses(
    rest_verts,
    tris,
    posed_by_pose,
    rest_body_surf,
    body_surfs_by_pose,
    orig_posed_by_pose=None,
    eps=EPS,
    eps_rest=DEFAULT_EPS_REST,
    contact_r=DEFAULT_CONTACT_R,
    float_margin=DEFAULT_FLOAT_MARGIN,
    poke_max_dist=DEFAULT_POKE_MAX_DIST,
    exclude_overhang=False,
    overhang_dz=DEFAULT_OVERHANG_DZ,
    outer_cloth_verts=None,
):
    """
    Scores one shape across all (pose_key -> posed_verts) entries, sets the
    shape-wide union contact denominator across all evaluated poses, and returns
    (per_pose_scores, worst_pose_score).
    """
    rest = np.asarray(rest_verts, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)
    oracle = build_rest_oracle(
        rest, tris, rest_body_surf, eps_rest=eps_rest, poke_max_dist=poke_max_dist,
        outer_cloth_verts=outer_cloth_verts,
    )
    seam_pairs = _coincident_seam_pairs(rest)

    scores = []
    union_contact = np.zeros(len(rest), dtype=bool)
    for pkey, posed in posed_by_pose.items():
        orig_p = orig_posed_by_pose.get(pkey) if orig_posed_by_pose else None
        sc = score_shape_pose(
            rest, posed, tris, body_surfs_by_pose[pkey], oracle,
            rest_body_surf=rest_body_surf, orig_posed_verts=orig_p, pose_key=pkey,
            eps=eps, contact_r=contact_r, float_margin=float_margin,
            poke_max_dist=poke_max_dist, seam_pairs=seam_pairs,
            exclude_overhang=exclude_overhang, overhang_dz=overhang_dz,
        )
        union_contact |= sc.contact_mask
        scores.append(sc)

    if scores:
        n_union = int(np.count_nonzero(union_contact))
        area_union = float(oracle["v_areas"][union_contact].sum())
        for sc in scores:
            sc.n_contact = n_union
            sc.area_contact = area_union

    worst = max(
        scores,
        key=lambda s: (s.pen_confirmed, s.pen_tris, s.body_poke, s.pen_max, s.spike_verts, s.fold_tris, s.crush, s.stretch_edges),
    ) if scores else None
    return scores, worst