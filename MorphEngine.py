"""
Devourment / 3BAv2 Morph Engine
===============================
Handles NIF/OSD I/O, mesh topology & rigid-charm protection,
barycentric surface-frame binding, exact point-to-triangle collision,
tubular string coupling, bilateral cleavage corridor bridging,
crossover wrap preservation, seam-safe pushout, and direction-aligned
stress calibration.
"""

import os
import sys
import struct
from unittest.mock import MagicMock

import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from Common import parse_xml_safe
from Config import (
    KNOT_MAX_FORWARD,
    STRESS_SMOOTH_HOPS,
    STRESS_SMOOTH_ITERS,
    STRESS_SMOOTH_FACTOR,
    STRESS_FEATHER_HOPS,
    STRESS_FEATHER_ITERS,
    RIGID_CHARM_MAX_VERTS,
    RIGID_CHARM_MAX_EXTENT,
    ENABLE_CLOSED_CHARM_FIX,
    PENETRATION_MARGIN,
    SINGLE_SLIDER_MARGIN,
    NORMAL_ALIGNMENT_THRESHOLD,
    FWD_DIR_HORIZONTAL_ONLY,
    CONSISTENT_REST_NORMALS,
    STRESS_TARGET_MIN_WEIGHT,
    STRETCH_LIMIT_RATIO,
    DEBUG_CLIP_DIAG,
    should_ignore_slider,
)

# =========================================================================
# 1. PYNIFLY BOOTSTRAP
# =========================================================================
for p in (os.path.join(SCRIPT_DIR, "io_scene_nifly"), os.path.join(SCRIPT_DIR, "io_scene_nifly", "pyn")):
    if os.path.exists(p):
        sys.path.insert(0, p)
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(p)
            except OSError:
                pass

for dummy in ("bpy", "bpy.props", "bmesh", "mathutils"):
    sys.modules.setdefault(dummy, MagicMock())

try:
    from pyn import pynifly
except ImportError:
    import pynifly


# =========================================================================
# 2. BINARY .OSD PARSERS
# =========================================================================
OSD_DTYPE = np.dtype([("idx", "<u2"), ("dx", "<f4"), ("dy", "<f4"), ("dz", "<f4")])

ZONE_TORSO = 0
ZONE_L_ARM = 1
ZONE_R_ARM = 2
ZONE_L_LEG = 3
ZONE_R_LEG = 4


def read_osd(filepath):
    blocks = {}
    if not os.path.exists(filepath):
        return 1, blocks
    with open(filepath, "rb") as f:
        magic = f.read(4)
        if magic != b"\x00DSO":
            raise ValueError(f"Unsupported .osd header in {filepath}: {magic}")
        version, num_blocks = struct.unpack("<II", f.read(8))
        for _ in range(num_blocks):
            name_len = struct.unpack("<B", f.read(1))[0]
            name = f.read(name_len).decode("utf-8", errors="replace")
            num_diffs = struct.unpack("<H", f.read(2))[0]
            arr = np.frombuffer(f.read(num_diffs * 14), dtype=OSD_DTYPE)
            blocks[name] = (arr["idx"].copy(), np.column_stack((arr["dx"], arr["dy"], arr["dz"])).astype(np.float32))
    return version, blocks


def write_osd(filepath, blocks, version=1):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    tmp_path = filepath + ".tmp"
    try:
        with open(tmp_path, "wb") as f:
            f.write(b"\x00DSO")
            f.write(struct.pack("<II", version, len(blocks)))
            for name, (indices, deltas) in blocks.items():
                name_bytes = name.encode("utf-8")[:255]
                f.write(struct.pack("<B", len(name_bytes)))
                f.write(name_bytes)
                count = min(len(indices), 65535)
                f.write(struct.pack("<H", count))
                if count > 0:
                    arr = np.empty(count, dtype=OSD_DTYPE)
                    arr["idx"] = indices[:count].astype(np.uint16)
                    arr["dx"] = deltas[:count, 0].astype(np.float32)
                    arr["dy"] = deltas[:count, 1].astype(np.float32)
                    arr["dz"] = deltas[:count, 2].astype(np.float32)
                    f.write(arr.tobytes())
        os.replace(tmp_path, filepath)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        raise


def dense_delta_from_osd_block(num_verts, indices, deltas):
    dense = np.zeros((num_verts, 3), dtype=np.float32)
    if len(indices) > 0:
        valid = indices < num_verts
        dense[indices[valid]] = deltas[valid]
    return dense


def sparse_osd_from_dense(dense_deltas, threshold=1e-5):
    mags = np.linalg.norm(dense_deltas, axis=1)
    indices = np.where((mags > threshold) & (np.arange(len(dense_deltas)) < 65535))[0]
    return indices.astype(np.uint16), dense_deltas[indices].astype(np.float32)


# =========================================================================
# 3. GEOMETRY HELPERS & EXACT POINT-TO-TRIANGLE PROJECTION
# =========================================================================
KDTREE_WORKERS = 1


def kdtree_query(tree, pts, k):
    return tree.query(pts, k=k, workers=(KDTREE_WORKERS if len(pts) >= 4000 else 1))


def normalize_rows(vecs):
    lens = np.linalg.norm(vecs, axis=1, keepdims=True)
    return np.divide(vecs, lens, out=np.zeros_like(vecs), where=lens > 1e-8)


def compute_mesh_normals(verts, tri_arr):
    normals = np.zeros_like(verts)
    if len(tri_arr) == 0 or len(verts) == 0:
        return normals
    v0, v1, v2 = verts[tri_arr[:, 0]], verts[tri_arr[:, 1]], verts[tri_arr[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0).astype(np.float64)
    n = len(verts)
    acc = np.empty((n, 3), dtype=np.float64)
    for k in range(3):
        acc[:, k] = sum(np.bincount(tri_arr[:, c], weights=fn[:, k], minlength=n) for c in range(3))
    return normalize_rows(acc.astype(normals.dtype))


def closest_points_on_triangles(pts, v0, v1, v2):
    ab = v1 - v0
    ac = v2 - v0
    ap = pts[:, None, :] - v0
    d1 = np.einsum("nkj,nkj->nk", ab, ap)
    d2 = np.einsum("nkj,nkj->nk", ac, ap)

    bp = pts[:, None, :] - v1
    d3 = np.einsum("nkj,nkj->nk", ab, bp)
    d4 = np.einsum("nkj,nkj->nk", ac, bp)

    cp = pts[:, None, :] - v2
    d5 = np.einsum("nkj,nkj->nk", ab, cp)
    d6 = np.einsum("nkj,nkj->nk", ac, cp)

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
    if m.any():
        den = d1[m] - d3[m]
        t = np.divide(d1[m], den, out=np.zeros_like(den), where=den > 1e-12)
        u[m] = 1.0 - t
        v[m] = t
    done |= m

    m = (~done) & (d6 >= 0.0) & (d5 <= d6)
    w[m] = 1.0
    done |= m

    m = (~done) & (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    if m.any():
        den = d2[m] - d6[m]
        t = np.divide(d2[m], den, out=np.zeros_like(den), where=den > 1e-12)
        u[m] = 1.0 - t
        w[m] = t
    done |= m

    m = (~done) & (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    if m.any():
        num = d4[m] - d3[m]
        den = num + (d5[m] - d6[m])
        t = np.divide(num, den, out=np.zeros_like(den), where=den > 1e-12)
        v[m] = 1.0 - t
        w[m] = t
    done |= m

    m = ~done
    if np.any(m):
        tot = va + vb + vc
        inv = np.divide(1.0, tot, out=np.zeros_like(d1), where=tot > 1e-12)
        v_in = vb * inv
        w_in = vc * inv
        u_in = 1.0 - v_in - w_in
        deg = tot <= 1e-12
        np.copyto(u, np.where(deg, 1.0, u_in), where=m)
        np.copyto(v, np.where(deg, 0.0, v_in), where=m)
        np.copyto(w, np.where(deg, 0.0, w_in), where=m)

    closest = u[..., None] * v0 + v[..., None] * v1 + w[..., None] * v2
    return closest, u.astype(np.float32), v.astype(np.float32), w.astype(np.float32)


def graph_components(n, u, v):
    if n == 0 or len(u) == 0:
        return np.arange(n, dtype=np.int32), np.ones(n, dtype=np.int32)
    adj = csr_matrix((np.ones(len(u), dtype=np.int8), (u, v)), shape=(n, n))
    _, labels = connected_components(adj, directed=False, return_labels=True)
    counts = np.bincount(labels)
    return labels.astype(np.int32), counts[labels].astype(np.int32)


def weld_coincident_verts(verts, normals, tree=None):
    n = len(verts)
    if n == 0:
        return np.zeros(0, dtype=np.int32), np.zeros(0, dtype=np.int32)
    pa = (tree or cKDTree(verts)).query_pairs(r=1e-4, output_type="ndarray")
    if len(pa) == 0:
        return np.arange(n, dtype=np.int32), np.ones(n, dtype=np.int32)
    keep = np.einsum("ij,ij->i", normals[pa[:, 0]], normals[pa[:, 1]]) > -0.2
    if not np.any(keep):
        return np.arange(n, dtype=np.int32), np.ones(n, dtype=np.int32)
    return graph_components(n, pa[keep, 0], pa[keep, 1])


def interp_bound(binding, per_vertex_values):
    return np.einsum("nk,nkj->nj", binding["weights"], per_vertex_values[binding["indices"]])


def stack_weighted_deltas(deltas_by_slider, weights_by_slider, like):
    stack = np.zeros_like(like)
    for s_name, w in weights_by_slider.items():
        if s_name in deltas_by_slider:
            stack += float(w) * deltas_by_slider[s_name]
    return stack


def extract_shape_data(shape, ref_tree=None):
    raw_verts = getattr(shape, "verts", None)
    if raw_verts is None:
        verts = np.zeros((0, 3), dtype=np.float32)
    elif len(raw_verts) > 0 and hasattr(raw_verts[0], "x"):
        verts = np.array([[v.x, v.y, v.z] for v in raw_verts], dtype=np.float32)
    else:
        verts = np.asarray(raw_verts, dtype=np.float32)

    raw_tris = getattr(shape, "tris", None)
    if raw_tris is None or len(raw_tris) == 0:
        tri_arr = np.zeros((0, 3), dtype=np.int32)
    elif hasattr(raw_tris[0], "p1"):
        tri_arr = np.array([[t.p1, t.p2, t.p3] for t in raw_tris], dtype=np.int32)
    else:
        tri_arr = np.asarray(raw_tris, dtype=np.int32)
    tri_arr = tri_arr[np.all((tri_arr >= 0) & (tri_arr < len(verts)), axis=1)] if (len(tri_arr) and len(verts)) else np.zeros((0, 3), dtype=np.int32)

    raw_norms = getattr(shape, "normals", None)
    normals = None
    if raw_norms is not None and len(raw_norms) == len(verts) and len(verts) > 0:
        cand = np.array([[n.x, n.y, n.z] for n in raw_norms], dtype=np.float32) if hasattr(raw_norms[0], "x") else np.asarray(raw_norms, dtype=np.float32)
        norms = np.linalg.norm(cand, axis=1, keepdims=True)
        if np.median(norms) > 0.1:
            normals = np.divide(cand, norms, out=np.zeros_like(cand), where=norms > 1e-4)
            zero_mask = norms[:, 0] <= 1e-4
            if np.any(zero_mask) and len(tri_arr) > 0:
                normals[zero_mask] = compute_mesh_normals(verts, tri_arr)[zero_mask]
    if normals is None:
        normals = compute_mesh_normals(verts, tri_arr)

    applied_xf = None
    if ref_tree is not None and len(verts) > 0 and (xf := getattr(shape, "transform", None)) is not None:
        try:
            scale = float(getattr(xf, "scale", 1.0))
            rot, trans = getattr(xf, "rotation", None), getattr(xf, "translation", None)
            R = np.asarray(rot, dtype=np.float32).reshape(3, 3) if rot is not None else np.eye(3, dtype=np.float32)
            t = np.asarray(trans, dtype=np.float32).reshape(3) if trans is not None else np.zeros(3, dtype=np.float32)
            if (abs(scale - 1.0) > 1e-4) or (np.max(np.abs(t)) > 1e-3) or (np.max(np.abs(R - np.eye(3))) > 1e-4):
                d_raw, _ = kdtree_query(ref_tree, verts, k=1)
                verts_xf = (verts * scale) @ R.T + t
                d_xf, _ = kdtree_query(ref_tree, verts_xf, k=1)
                if np.median(d_xf) + 0.05 < np.median(d_raw):
                    verts, normals = verts_xf, normalize_rows(normals @ R.T)
                    applied_xf = (scale, R)
        except Exception:
            pass
    return verts, normals, tri_arr, applied_xf


def apply_xf_deltas(deltas, applied_xf, invert=False):
    if applied_xf is None:
        return deltas
    scale, R = applied_xf
    if invert:
        out = deltas @ R
        return (out / scale) if (scale != 0.0 and scale != 1.0) else out
    return (deltas * scale) @ R.T


def unique_edges(edges, n):
    if len(edges) == 0:
        return np.zeros((0, 2), dtype=np.int32)
    key = np.unique(edges[:, 0].astype(np.int64) * n + edges[:, 1].astype(np.int64))
    return np.column_stack((key // n, key % n)).astype(np.int32)


def find_rigid_charms(
    verts,
    island_id,
    island_size,
    max_verts=RIGID_CHARM_MAX_VERTS,
    max_extent=RIGID_CHARM_MAX_EXTENT,
    tri_arr=None,
    closed_out=None,
):
    if max_extent <= 0.0 or len(verts) == 0:
        return []
    legacy_ext = min(float(max_extent), 1.9)
    closed_ext = min(float(max_extent), 2.8) if ENABLE_CLOSED_CHARM_FIX else legacy_ext
    cand_mask = (island_size >= 3) & (island_size <= max_verts)
    if not np.any(cand_mask):
        return []

    cand_v = np.where(cand_mask)[0].astype(np.int32)
    c_iids = island_id[cand_v]
    order = np.argsort(c_iids, kind="mergesort")
    sorted_v = cand_v[order]
    sorted_iids = c_iids[order]
    _, split_starts = np.unique(sorted_iids, return_index=True)
    groups = np.split(sorted_v, split_starts[1:])

    pos_weld = None
    tri_iids = None
    if ENABLE_CLOSED_CHARM_FIX and tri_arr is not None and len(tri_arr) > 0:
        pa = cKDTree(verts).query_pairs(r=1e-4, output_type="ndarray")
        if len(pa) > 0:
            pos_weld, _ = graph_components(len(verts), pa[:, 0], pa[:, 1])
        else:
            pos_weld = np.arange(len(verts), dtype=np.int32)
        tri_iids = island_id[tri_arr[:, 0]]

    charms = []
    for idx in groups:
        pts = verts[idx]
        ext = float(np.max(pts.max(axis=0) - pts.min(axis=0)))
        if ext > closed_ext:
            continue
        is_closed = False
        if pos_weld is not None and tri_iids is not None:
            tm = tri_arr[tri_iids == int(island_id[idx[0]])]
            if len(tm) >= 4:
                wt = pos_weld[tm]
                we = np.vstack((wt[:, [0, 1]], wt[:, [1, 2]], wt[:, [2, 0]]))
                we = we[we[:, 0] != we[:, 1]]
                if len(we) > 0:
                    _, cnts = np.unique(np.sort(we, axis=1), axis=0, return_counts=True)
                    is_closed = not np.any(cnts == 1)
        if ext <= legacy_ext or (ENABLE_CLOSED_CHARM_FIX and is_closed and ext <= closed_ext):
            charms.append(idx.astype(np.int32))
            if is_closed and closed_out is not None:
                closed_out.add(int(island_id[idx[0]]))
    return charms


def rigidify_deltas(deltas, topo, binding=None):
    charms = (binding.get("active_charms") if binding is not None else None)
    if charms is None:
        charms = topo.get("rigid_charms") if topo else None
    if not charms:
        return deltas
    out = deltas.copy()
    for idx in charms:
        d = out[idx]
        if np.max(np.abs(d)) < 1e-5:
            continue
        out[idx] = d.mean(axis=0)
    return out


def rigidify_push(push, topo, binding=None):
    charms = (binding.get("active_charms") if binding is not None else None)
    if charms is None:
        charms = topo.get("rigid_charms") if topo else None
    if not charms:
        return push
    out = push.copy()
    for idx in charms:
        p = out[idx]
        active = np.linalg.norm(p, axis=1) > 1e-4
        if not np.any(active):
            continue
        mean_dir = p[active].mean(axis=0)
        dlen = float(np.linalg.norm(mean_dir))
        if dlen > 1e-5:
            u = mean_dir / dlen
            out[idx] = (float(np.max(p[active] @ u)) * u).astype(np.float32)
        else:
            out[idx] = p.mean(axis=0)
    return out


def build_mesh_topology(verts, normals, tri_arr, detect_charms=True):
    num_verts = len(verts)
    if len(tri_arr) > 0:
        e01, e12, e20 = tri_arr[:, [0, 1]], tri_arr[:, [1, 2]], tri_arr[:, [2, 0]]
        raw_e = np.vstack([e01, e01[:, [1, 0]], e12, e12[:, [1, 0]], e20, e20[:, [1, 0]]])
        edges = unique_edges(raw_e[raw_e[:, 0] != raw_e[:, 1]], num_verts)
    else:
        edges = np.zeros((0, 2), dtype=np.int32)

    seam_labels, seam_sizes = weld_coincident_verts(verts, normals)
    seam_flat_idx = np.where(seam_sizes > 1)[0].astype(np.int32)
    if len(seam_flat_idx) > 0:
        _, seam_group_id, counts = np.unique(seam_labels[seam_flat_idx], return_inverse=True, return_counts=True)
        seam_group_id = seam_group_id.astype(np.int32)
        seam_counts = counts.astype(np.float32)[:, None]

        if len(edges) > 0:
            adj_raw = csr_matrix(
                (np.ones(len(edges), dtype=np.int8), (edges[:, 0], edges[:, 1])),
                shape=(num_verts, num_verts),
            )
            _, w_ids = np.unique(seam_labels, return_inverse=True)
            W = csr_matrix(
                (np.ones(num_verts, dtype=np.int8), (np.arange(num_verts), w_ids)),
                shape=(num_verts, int(w_ids.max()) + 1),
            )
            seam_row = (W @ (W.T @ adj_raw))[seam_flat_idx]
            sr_r, sr_c = seam_row.nonzero()
            if len(sr_r) > 0:
                eu_s = seam_flat_idx[sr_r]
                ev_s = sr_c.astype(np.int32)
                keep = eu_s != ev_s
                if np.any(keep):
                    extra_s = np.column_stack((eu_s[keep], ev_s[keep]))
                    edges = unique_edges(np.vstack([edges, extra_s, extra_s[:, [1, 0]]]), num_verts)
    else:
        seam_flat_idx = seam_group_id = seam_counts = None

    edges_u = edges[:, 0].astype(np.int32) if len(edges) > 0 else np.zeros(0, dtype=np.int32)
    edges_v = edges[:, 1].astype(np.int32) if len(edges) > 0 else np.zeros(0, dtype=np.int32)
    deg = np.bincount(edges_u, minlength=num_verts).astype(np.float32)
    island_id, island_size = graph_components(num_verts, edges_u, edges_v)

    avg_edge_len = np.zeros(num_verts, dtype=np.float32)
    adj_norm = None
    if len(edges_u) > 0:
        elen = np.linalg.norm(verts[edges_u] - verts[edges_v], axis=1).astype(np.float64)
        esum = np.bincount(edges_u, weights=elen, minlength=num_verts)
        avg_edge_len = np.divide(esum, deg, out=np.zeros(num_verts, dtype=np.float64), where=deg > 0).astype(np.float32)
        adj = csr_matrix((np.ones(len(edges_u), dtype=np.float32), (edges_u, edges_v)), shape=(num_verts, num_verts))
        inv_deg = np.divide(1.0, deg, out=np.zeros_like(deg), where=deg > 0).astype(np.float32)
        adj_norm = csr_matrix(adj.multiply(inv_deg[:, None]))

    closed_charm_iids = set()
    rigid_charms = (
        find_rigid_charms(verts, island_id, island_size, tri_arr=tri_arr, closed_out=closed_charm_iids)
        if detect_charms else []
    )

    return {
        "edges_u": edges_u, "edges_v": edges_v, "deg": deg, "adj_norm": adj_norm,
        "avg_edge_len": avg_edge_len,
        "seam_flat_idx": seam_flat_idx, "seam_group_id": seam_group_id, "seam_counts": seam_counts,
        "island_id": island_id, "island_size": island_size,
        "rigid_charms": rigid_charms,
        "closed_charm_iids": closed_charm_iids,
    }


def smooth_deltas_cohesive(deltas, topo, mask=None, iterations=3, factor=0.30):
    if topo is None or len(topo["edges_u"]) == 0 or topo.get("adj_norm") is None:
        return deltas
    has_nbr = topo["deg"] > 0
    update_mask = (mask & has_nbr) if mask is not None else has_nbr
    if not np.any(update_mask):
        return deltas
    A = topo["adj_norm"]
    out = deltas.copy()
    for _ in range(iterations):
        avg = A @ out
        out[update_mask] = (1.0 - factor) * out[update_mask] + factor * avg[update_mask]
    return out


def sync_seam_deltas(deltas, topo):
    if topo is None or topo["seam_flat_idx"] is None:
        return deltas
    out = deltas.copy()
    flat_idx, grp_id, counts = topo["seam_flat_idx"], topo["seam_group_id"], topo["seam_counts"]
    sums = np.zeros((len(counts), 3), dtype=np.float32)
    np.add.at(sums, grp_id, out[flat_idx])
    out[flat_idx] = (sums / counts)[grp_id]
    return out


def limit_delta_stretch(verts, topo, delta, max_ratio, iters=24, floor=0.25, binding=None, min_delta=2.5):
    if topo is None or max_ratio <= 0 or len(topo["edges_u"]) == 0:
        return delta, 0
    eu_all, ev_all = topo["edges_u"], topo["edges_v"]
    undir = eu_all < ev_all
    eu, ev = eu_all[undir], ev_all[undir]
    if len(eu) == 0:
        return delta, 0
    n = len(verts)
    eff_ratio = max(3.5, 2.0 * float(max_ratio))
    l_lim = np.maximum(min_delta, eff_ratio * np.maximum(np.linalg.norm(verts[eu] - verts[ev], axis=1), floor))
    deg = np.maximum(np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n), 1)[:, None]
    d = delta.copy()
    touched = np.zeros(n, dtype=bool)
    knot = topo.get("_cleav_knot_mask")
    for _ in range(iters):
        over = np.linalg.norm(d[eu] - d[ev], axis=1) > l_lim
        if not over.any():
            break
        flag = np.zeros(n, dtype=bool)
        flag[eu[over]] = True
        flag[ev[over]] = True
        if knot is not None:
            flag &= (~knot)
            if not flag.any():
                break
        nb_sum = np.zeros_like(d)
        np.add.at(nb_sum, eu, d[ev])
        np.add.at(nb_sum, ev, d[eu])
        d[flag] += 0.5 * (nb_sum / deg - d)[flag]
        touched |= flag
    if touched.any():
        d = sync_seam_deltas(rigidify_deltas(d, topo, binding=binding), topo)
    return d, int(touched.sum())


def limit_pose_stretch(
    verts, topo, shape_deltas, editable_sliders, pose_weights, max_ratio,
    iters=8, floor=0.25, binding=None, min_len=7.5, min_dev=3.0,
    target_sliders=None, max_edge_add=None,
):
    if topo is None or max_ratio <= 0 or len(verts) < 150 or len(topo["edges_u"]) == 0:
        return []
    active = [
        s for s in sorted(editable_sliders)
        if (target_sliders is None or s in target_sliders)
        and s in shape_deltas
        and abs(float(pose_weights.get(s, 0.0))) >= 0.30
    ]
    if not active:
        return []

    eu_all, ev_all = topo["edges_u"], topo["edges_v"]
    undir = eu_all < ev_all
    eu, ev = eu_all[undir], ev_all[undir]
    if len(eu) == 0:
        return []
    n = len(verts)
    l0 = np.linalg.norm(verts[eu] - verts[ev], axis=1)
    l_lim = np.maximum(min_len, max_ratio * np.maximum(l0, floor))
    if max_edge_add is not None and max_edge_add > 0:
        l_lim = np.maximum(min_len, np.minimum(l_lim, l0 + float(max_edge_add)))
    deg = np.maximum(np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n), 1).astype(np.float32)
    inv_deg = 1.0 / deg[:, None]

    posed = stack_weighted_deltas(shape_deltas, pose_weights, verts)
    cur0 = verts + posed
    if not np.any(np.linalg.norm(cur0[eu] - cur0[ev], axis=1) > l_lim):
        return []

    knot_mask = topo.get("_cleav_knot_mask")
    target = posed.copy()
    touched = np.zeros(n, dtype=bool)
    for _ in range(iters):
        cur = verts + target
        over = np.linalg.norm(cur[eu] - cur[ev], axis=1) > l_lim
        if not over.any():
            break
        bad_cnt = np.bincount(eu[over], minlength=n) + np.bincount(ev[over], minlength=n)
        nb_sum = np.zeros_like(target)
        np.add.at(nb_sum, eu, target[ev])
        np.add.at(nb_sum, ev, target[eu])
        nb_avg = nb_sum * inv_deg
        dev_mag = np.linalg.norm(target - nb_avg, axis=1)
        outward_peak = np.linalg.norm(target, axis=1) > np.linalg.norm(nb_avg, axis=1) + 0.50
        flag = (bad_cnt >= 2) & (dev_mag > min_dev) & outward_peak
        if knot_mask is not None:
            flag &= (~knot_mask)
        if not flag.any():
            break
        target[flag] += 0.5 * (nb_avg - target)[flag]
        touched |= flag

    if not touched.any():
        return []

    need = target - posed
    fix_mask = np.linalg.norm(need, axis=1) > 1e-4
    if not fix_mask.any():
        return []

    fix_dir = normalize_rows(-need)
    fix_mag = np.linalg.norm(need, axis=1)
    scores = []
    for s in active:
        w = float(pose_weights[s])
        wd = w * shape_deltas[s]
        nb = np.zeros_like(wd)
        np.add.at(nb, eu, wd[ev])
        np.add.at(nb, ev, wd[eu])
        proj = np.einsum("ij,ij->i", wd - nb * inv_deg, fix_dir)
        scores.append(np.where(proj > 0.25, proj, 0.0).astype(np.float32))

    score_mat = np.column_stack(scores)
    score_sum = score_mat.sum(axis=1)
    has_sc = fix_mask & (score_sum > 1e-4)
    if not has_sc.any():
        return []

    denom = np.maximum(score_sum[has_sc], fix_mag[has_sc])
    modified = []
    for k, s in enumerate(active):
        w = float(pose_weights[s])
        add = np.zeros_like(posed)
        share = (score_mat[has_sc, k] / denom) / w
        add[has_sc] = need[has_sc] * share[:, None]
        if np.max(np.abs(add)) > 1e-5:
            d_new = shape_deltas[s] + add
            shape_deltas[s] = sync_seam_deltas(rigidify_deltas(d_new, topo, binding=binding), topo)
            modified.append(s)

    return modified


def sync_seam_push(push, topo):
    if topo is None or topo["seam_flat_idx"] is None:
        return push
    out = push.copy()
    flat_idx, grp_id = topo["seam_flat_idx"], topo["seam_group_id"]
    active = np.linalg.norm(out[flat_idx], axis=1) > 1e-5
    if not np.any(active):
        return out
    n_grps = len(topo["seam_counts"])
    sums = np.zeros((n_grps, 3), dtype=np.float32)
    cnts = np.zeros(n_grps, dtype=np.float32)
    np.add.at(sums, grp_id[active], out[flat_idx[active]])
    np.add.at(cnts, grp_id[active], 1.0)
    valid_g = cnts > 0
    avg = np.zeros((n_grps, 3), dtype=np.float32)
    avg[valid_g] = sums[valid_g] / cnts[valid_g, None]
    has_act = cnts[grp_id] > 0
    out[flat_idx[has_act]] = avg[grp_id[has_act]]
    return out


def adjusted_ring(adjusted_mask, topo, hops=3, verts=None, max_edge_len=None):
    ring = adjusted_mask.copy()
    if topo is None or len(topo["edges_u"]) == 0:
        return ring
    eu, ev = topo["edges_u"], topo["edges_v"]
    if verts is not None and max_edge_len is not None:
        keep = np.linalg.norm(verts[eu] - verts[ev], axis=1) <= max_edge_len
        eu, ev = eu[keep], ev[keep]
        if len(eu) == 0:
            return ring
    for _ in range(hops):
        nxt = ring.copy()
        nxt[eu[ring[ev]]] = True
        ring = nxt
    return ring


def is_reference_body_shape(verts, base_tree):
    if len(verts) < 1000:
        return False
    dists, _ = kdtree_query(base_tree, verts, k=1)
    return np.median(dists) < 0.02 and np.percentile(dists, 90) < 0.05


# =========================================================================
# 4. REFERENCE BODY LIBRARY
# =========================================================================
class ReferenceSliderLibrary:
    def __init__(self, ref_osp_path, target_sset_name):
        if not os.path.exists(ref_osp_path) and os.path.exists(ref_osp_path + ".osp"):
            ref_osp_path += ".osp"

        print(f"\n[*] Loading Reference OSP: {os.path.basename(ref_osp_path)}")
        bs_root = os.path.dirname(os.path.dirname(ref_osp_path))
        all_ssets = parse_xml_safe(ref_osp_path).getroot().findall("SliderSet")
        sset = next((s for s in all_ssets if s.get("name") == target_sset_name), None)
        if sset is None:
            if not all_ssets:
                raise ValueError(f"No SliderSet found in reference OSP: {ref_osp_path}")
            sset = all_ssets[0]
            print(f"  [!] Reference SliderSet '{target_sset_name}' not found; falling back to '{sset.get('name')}'.")
        print(f"[+] Using Reference SliderSet: '{sset.get('name')}'")

        shape_data_dir = os.path.join(bs_root, "ShapeData", sset.findtext("DataFolder"))
        target_to_shape = {sh.get("target"): sh.text for sh in sset.findall("Shape")}
        ref_nif = pynifly.NifFile(os.path.join(shape_data_dir, sset.findtext("SourceFile")))
        main_shape = max(ref_nif.shapes, key=lambda s: len(s.verts))
        self.base_verts, self.base_normals, self.base_tri_arr, _ = extract_shape_data(main_shape)
        self.base_tree = cKDTree(self.base_verts)
        self.base_normals_calc = compute_mesh_normals(self.base_verts, self.base_tri_arr) if len(self.base_tri_arr) > 0 else self.base_normals

        self.z_min = float(np.min(self.base_verts[:, 2]))
        self.z_max = float(np.max(self.base_verts[:, 2]))
        self.x_abs_max = float(np.max(np.abs(self.base_verts[:, 0])))
        z_span = max(1.0, self.z_max - self.z_min)

        if len(self.base_tri_arr) > 0:
            self.base_tri_v0 = self.base_verts[self.base_tri_arr[:, 0]]
            self.base_tri_v1 = self.base_verts[self.base_tri_arr[:, 1]]
            self.base_tri_v2 = self.base_verts[self.base_tri_arr[:, 2]]
            self.base_tri_centers = ((self.base_tri_v0 + self.base_tri_v1 + self.base_tri_v2) / 3.0).astype(np.float32)
            self.base_tri_tree = cKDTree(self.base_tri_centers, balanced_tree=False)
            body_topo = build_mesh_topology(self.base_verts, self.base_normals, self.base_tri_arr, detect_charms=False)
            self.body_eu, self.body_ev = body_topo["edges_u"], body_topo["edges_v"]
        else:
            self.base_tri_v0 = self.base_tri_v1 = self.base_tri_v2 = np.zeros((0, 3), dtype=np.float32)
            self.base_tri_centers = np.zeros((0, 3), dtype=np.float32)
            self.base_tri_tree = None
            self.body_eu = self.body_ev = np.zeros(0, dtype=np.int32)

        self.vert_zones = np.full(len(self.base_verts), ZONE_TORSO, dtype=np.int8)
        leg_z = self.z_min + 0.52 * z_span
        arm_z = self.z_min + 0.62 * z_span
        arm_x = max(13.5, 0.25 * self.x_abs_max)
        self.vert_zones[(self.base_verts[:, 2] < leg_z) & (self.base_verts[:, 0] < -0.8)] = ZONE_L_LEG
        self.vert_zones[(self.base_verts[:, 2] < leg_z) & (self.base_verts[:, 0] >  0.8)] = ZONE_R_LEG
        self.vert_zones[(self.base_verts[:, 2] > arm_z) & (self.base_verts[:, 0] < -arm_x)] = ZONE_L_ARM
        self.vert_zones[(self.base_verts[:, 2] > arm_z) & (self.base_verts[:, 0] >  arm_x)] = ZONE_R_ARM
        self.tri_zones = self.vert_zones[self.base_tri_arr[:, 0]] if len(self.base_tri_arr) > 0 else np.zeros(0, dtype=np.int8)

        self.extremity_zone_of_base_vert = np.full(len(self.base_verts), -1, dtype=np.int32)
        self.extremity_zone_list = []
        if len(self.base_tri_arr) > 0:
            weld_map, _ = weld_coincident_verts(self.base_verts, self.base_normals, self.base_tree)
            wt = weld_map[self.base_tri_arr]
            we = np.vstack([wt[:, [0, 1]], wt[:, [1, 2]], wt[:, [2, 0]]])
            we = we[we[:, 0] != we[:, 1]]
            uniq_e, e_counts = np.unique(np.sort(we, axis=1), axis=0, return_counts=True)
            boundary_mask = np.isin(weld_map, np.unique(uniq_e[e_counts == 1]))

            rim_defs = [
                ("L_WRIST", boundary_mask & (self.base_verts[:, 0] < -0.45 * self.x_abs_max) & (self.base_verts[:, 2] < self.z_max - 8.0) & (self.base_verts[:, 2] > self.z_min + 8.0)),
                ("R_WRIST", boundary_mask & (self.base_verts[:, 0] >  0.45 * self.x_abs_max) & (self.base_verts[:, 2] < self.z_max - 8.0) & (self.base_verts[:, 2] > self.z_min + 8.0)),
                ("L_ANKLE", boundary_mask & (self.base_verts[:, 2] < self.z_min + 6.0) & (self.base_verts[:, 0] <= 0.0)),
                ("R_ANKLE", boundary_mask & (self.base_verts[:, 2] < self.z_min + 6.0) & (self.base_verts[:, 0] >  0.0)),
                ("NECK",    boundary_mask & (self.base_verts[:, 2] > self.z_max - 6.0)),
            ]
            for zname, seed in rim_defs:
                if np.any(seed):
                    exp = seed.copy()
                    for _ in range(2):
                        if len(self.body_eu) > 0:
                            nxt = exp.copy()
                            nxt[self.body_eu[exp[self.body_ev]]] = True
                            exp = nxt
                    self.extremity_zone_of_base_vert[exp] = len(self.extremity_zone_list)
                    self.extremity_zone_list.append((zname, seed))

        self.slider_deltas, self.body_eval_deltas, loaded_osds = {}, {}, {}
        for slider in sset.findall("Slider"):
            s_name = slider.get("name")
            if not s_name or slider.get("zap", "false").lower() == "true":
                continue
            invert = slider.get("invert", "false").lower() == "true"
            for data in slider.findall("Data"):
                if target_to_shape.get(data.get("target")) != main_shape.name:
                    continue
                parts = (data.text or "").replace("/", "\\").rsplit("\\", 1)
                if len(parts) != 2:
                    continue
                full_osd = os.path.join(shape_data_dir, parts[0])
                if full_osd not in loaded_osds:
                    if not os.path.exists(full_osd):
                        print(f"  [!] Reference OSD missing for slider '{s_name}': {full_osd}")
                    _, loaded_osds[full_osd] = read_osd(full_osd)
                if parts[1] in loaded_osds[full_osd]:
                    idx, dlt = loaded_osds[full_osd][parts[1]]
                    dense = dense_delta_from_osd_block(len(self.base_verts), idx, dlt)
                    if invert:
                        dense = -dense
                    if np.max(np.abs(dense)) > 1e-4:
                        self.body_eval_deltas[s_name] = dense
                        if not should_ignore_slider(s_name) and slider.get("hidden", "false").lower() != "true":
                            self.slider_deltas[s_name] = dense
                    break

        breast_d = self.body_eval_deltas.get("Breasts")
        if breast_d is None:
            breast_d = next((v for k, v in self.body_eval_deltas.items() if "breast" in k.lower()), None)

        self.fwd_dir = np.array([0.0, 1.0, 0.0], dtype=np.float32)
        self.chest_z_min = float(self.z_min + 0.55 * z_span)
        self.chest_z_max = float(self.z_max - 8.0)

        if breast_d is not None and np.any(bm := np.linalg.norm(breast_d, axis=1) > 0.3):
            avg_dir = np.mean(breast_d[bm], axis=0)
            avg_dir[0] = 0.0
            if FWD_DIR_HORIZONTAL_ONLY:
                avg_dir[2] = 0.0
            n_len = float(np.linalg.norm(avg_dir))
            if n_len > 1e-4:
                self.fwd_dir = (avg_dir / n_len).astype(np.float32)
            self.chest_z_min = float(np.min(self.base_verts[bm, 2])) - 2.0
            self.chest_z_max = float(np.max(self.base_verts[bm, 2])) + 2.0

        chest_band = (self.base_verts[:, 2] >= self.chest_z_min) & (self.base_verts[:, 2] <= self.chest_z_max)
        chest_pts = self.base_verts[chest_band] if np.any(chest_band) else self.base_verts
        self.chest_fwd_min = float(np.percentile(chest_pts @ self.fwd_dir, 40))

        print(f"[✓] Ref '{main_shape.name}' ({len(self.base_verts)} verts) | Sliders: {len(self.slider_deltas)} outfit / {len(self.body_eval_deltas)} eval\n")


# =========================================================================
# 5. MORPH CONFORM & COLLISION ENGINE
# =========================================================================
class MorphConformEngine:
    def __init__(self, ref_lib, margin=PENETRATION_MARGIN, single_margin=SINGLE_SLIDER_MARGIN, normal_threshold=NORMAL_ALIGNMENT_THRESHOLD):
        self.ref = ref_lib
        self.margin = margin
        self.single_margin = single_margin
        self.normal_threshold = normal_threshold
        self._morph_cache = {}
        self._pose_cache = {}
        self.last_pass_counts = (0, 0, 0, 0, 0)
        self.last_modified_sliders = frozenset()
        self.last_final_check = None
        eu, ev = self.ref.body_eu, self.ref.body_ev
        if len(eu) > 0:
            order = np.argsort(eu, kind="stable")
            self._nbr_v = ev[order]
            self._nbr_u, self._nbr_starts = np.unique(eu[order], return_index=True)
        else:
            self._nbr_v = self._nbr_u = self._nbr_starts = None

    def _build_morphed_surface(self, morphed_body, include_tri_tree=True):
        morphed_norms = compute_mesh_normals(morphed_body, self.ref.base_tri_arr) if len(self.ref.base_tri_arr) > 0 else self.ref.base_normals
        local_disp = np.linalg.norm(morphed_body - self.ref.base_verts, axis=1).astype(np.float32)

        if include_tri_tree and self._nbr_u is not None:
            for _ in range(6):
                nxt = local_disp.copy()
                nxt[self._nbr_u] = np.maximum(
                    nxt[self._nbr_u], np.maximum.reduceat(local_disp[self._nbr_v], self._nbr_starts)
                )
                local_disp = nxt

        tri_arr = self.ref.base_tri_arr
        if include_tri_tree and len(tri_arr) > 0:
            tri_v0 = morphed_body[tri_arr[:, 0]]
            tri_v1 = morphed_body[tri_arr[:, 1]]
            tri_v2 = morphed_body[tri_arr[:, 2]]
            tri_centers = ((tri_v0 + tri_v1 + tri_v2) / 3.0).astype(np.float32)
            tri_face_norms = normalize_rows(np.cross(tri_v1 - tri_v0, tri_v2 - tri_v0)).astype(np.float32)
            tri_disp = np.max(local_disp[tri_arr], axis=1).astype(np.float32)
            tri_tree = cKDTree(tri_centers, balanced_tree=False)
            swollen_mask = tri_disp > 2.0
            swell_tree = cKDTree(tri_centers[swollen_mask], balanced_tree=False) if np.any(swollen_mask) else None
        else:
            tri_v0 = tri_v1 = tri_v2 = tri_centers = tri_face_norms = np.zeros((0, 3), dtype=np.float32)
            tri_disp = np.zeros(0, dtype=np.float32)
            tri_tree = swell_tree = None

        wall_entry = None
        if include_tri_tree:
            surf_pts, surf_norms = morphed_body, morphed_norms
            if len(tri_arr) > 0:
                big = np.maximum(np.linalg.norm(tri_v1 - tri_v0, axis=1), np.maximum(np.linalg.norm(tri_v2 - tri_v1, axis=1), np.linalg.norm(tri_v0 - tri_v2, axis=1))) > 0.45
                if np.any(big):
                    surf_pts = np.vstack([morphed_body, tri_centers[big]]).astype(np.float32)
                    surf_norms = np.vstack([morphed_norms, tri_face_norms[big]]).astype(np.float32)

            in_chest_band = (surf_pts[:, 2] >= self.ref.chest_z_min) & (surf_pts[:, 2] <= self.ref.chest_z_max)
            in_wall = (
                in_chest_band
                & (np.abs(surf_pts[:, 0]) < 6.0)
                & ((surf_pts @ self.ref.fwd_dir) > self.ref.chest_fwd_min)
                & ((surf_norms @ self.ref.fwd_dir) > -0.10)
            )
            if np.any(in_wall):
                wall_pts = surf_pts[in_wall]
                wall_entry = (wall_pts, cKDTree(wall_pts[:, [0, 2]], balanced_tree=False))

        return (
            morphed_body, morphed_norms, local_disp,
            tri_v0, tri_v1, tri_v2, tri_centers, tri_face_norms, tri_disp, tri_tree, swell_tree,
            wall_entry,
        )

    def _get_morph_body(self, slider_name, include_tri_tree=False):
        cached = self._morph_cache.get(slider_name)
        if cached is None or (include_tri_tree and cached[9] is None):
            self._morph_cache[slider_name] = self._build_morphed_surface(
                self.ref.base_verts + self.ref.body_eval_deltas[slider_name],
                include_tri_tree=include_tri_tree,
            )
        return self._morph_cache[slider_name]

    def _get_stress_pose_body(self, pose_key, pose_weights):
        if pose_key not in self._pose_cache:
            body_delta = stack_weighted_deltas(self.ref.body_eval_deltas, pose_weights, self.ref.base_verts)
            self._pose_cache[pose_key] = self._build_morphed_surface(self.ref.base_verts + body_delta, include_tri_tree=True)
        return self._pose_cache[pose_key]

    def _front_chest_mask(self, verts, x_limit=4.5):
        return (
            (np.abs(verts[:, 0]) < x_limit)
            & (verts[:, 2] >= self.ref.chest_z_min - 4.0)
            & (verts[:, 2] <= self.ref.chest_z_max + 4.0)
            & (verts[:, 1] >= 1.5)
        )

    def _clamp_chest_midline_crossing(self, verts, delta, exempt_mask=None, wrap_mask=None):
        front = self._front_chest_mask(verts, x_limit=4.5)
        if exempt_mask is not None:
            front &= (~exempt_mask)
        if wrap_mask is not None:
            front &= (~wrap_mask)

        center_cushion = 0.05
        left = front & (verts[:, 0] < -0.05)
        right = front & (verts[:, 0] > 0.05)
        if not np.any(left) and not np.any(right):
            return delta
        out = delta.copy()
        if np.any(left):
            max_dx = center_cushion - verts[left, 0]
            out[left, 0] = np.minimum(out[left, 0], max_dx)
        if np.any(right):
            min_dx = -center_cushion - verts[right, 0]
            out[right, 0] = np.maximum(out[right, 0], min_dx)
        return out

    def _get_charm_anchors(self, armor_verts, topo, binding):
        if binding is not None and "_charm_anchors" in binding:
            return binding["_charm_anchors"]
        charms = (binding.get("active_charms") if binding is not None else None)
        if charms is None:
            charms = topo.get("rigid_charms") if topo else None
        if not charms or len(armor_verts) == 0:
            if binding is not None:
                binding["_charm_anchors"] = []
            return []

        is_charm = np.zeros(len(armor_verts), dtype=bool)
        for c_idx in charms:
            is_charm[c_idx] = True
        flex_idx = np.where(~is_charm)[0]
        if len(flex_idx) == 0:
            if binding is not None:
                binding["_charm_anchors"] = []
            return []

        flex_tree = cKDTree(armor_verts[flex_idx], balanced_tree=False)
        anchors = []
        for c_idx in charms:
            c_pts = armor_verts[c_idx]
            dists, nn = kdtree_query(flex_tree, c_pts, k=1)
            near = dists < 0.55
            if np.any(near):
                anchor_verts = np.unique(flex_idx[nn[near]]).astype(np.int32)
                anchors.append((c_idx, anchor_verts))
        if binding is not None:
            binding["_charm_anchors"] = anchors
        return anchors

    def _apply_charm_anchors(self, armor_verts, deltas, topo, binding):
        anchors = self._get_charm_anchors(armor_verts, topo, binding)
        if not anchors:
            return deltas
        out = deltas.copy()
        for c_idx, anchor_verts in anchors:
            a_d = out[anchor_verts]
            if np.max(np.abs(a_d)) > 1e-5:
                out[c_idx] = a_d.mean(axis=0)[None, :]
        return out

    def _get_tube_couples(self, armor_verts, topo, binding, armor_normals=None):
        if topo is None or binding is None or len(armor_verts) == 0:
            return None
        if "_tube_couples" in binding:
            return binding["_tube_couples"]

        island_id = topo["island_id"]
        is_inner = (binding["max_dot"] <= 0.20) & (binding["base_dist"] < 4.5)
        is_outer = binding["max_dot"] > 0.25
        inner_idx = np.where(is_inner)[0].astype(np.int32)
        outer_idx = np.where(is_outer)[0].astype(np.int32)

        if len(inner_idx) == 0 or len(outer_idx) == 0:
            binding["_tube_couples"] = None
            return None

        outer_tree = cKDTree(armor_verts[outer_idx], balanced_tree=False)
        k_nn = min(8, len(outer_idx))
        dists, nn = kdtree_query(outer_tree, armor_verts[inner_idx], k=k_nn)
        if k_nn == 1:
            dists, nn = dists[:, None], nn[:, None]

        cand_outer = outer_idx[nn]
        same_island = (island_id[cand_outer] == island_id[inner_idx][:, None]) & (dists < 0.55)
        if armor_normals is not None:
            opp_norm = np.einsum("nkj,nj->nk", armor_normals[cand_outer], armor_normals[inner_idx]) < -0.35
            same_island = same_island | (opp_norm & (dists < 0.25))
        has_pair = np.any(same_island, axis=1)
        if not np.any(has_pair):
            binding["_tube_couples"] = None
            return None

        best_k = np.argmax(same_island[has_pair], axis=1)
        coupled_in = inner_idx[has_pair]
        coupled_out = cand_outer[has_pair, best_k].astype(np.int32)
        res = (coupled_in, coupled_out)
        binding["_tube_couples"] = res
        return res

    def _get_wrap_mask(self, armor_verts, deltas):
        """Identifies vertices that cross or wrap inward toward the opposite side, or belong to crossing laces."""
        wrap_m = np.zeros(len(armor_verts), dtype=bool)
        if len(armor_verts) == 0:
            return wrap_m

        in_lace_zone = (
            (np.abs(armor_verts[:, 0]) < 1.25)
            & (armor_verts[:, 1] >= 1.5)
            & (armor_verts[:, 2] >= self.ref.chest_z_min - 4.0)
            & (armor_verts[:, 2] <= self.ref.chest_z_max + 3.0)
        )
        if np.any(in_lace_zone) and deltas is not None:
            for d in (deltas.values() if isinstance(deltas, dict) else [deltas]):
                if d is None or len(d) != len(armor_verts):
                    continue
                inward = in_lace_zone & (d[:, 0] * armor_verts[:, 0] < -0.05)
                wrap_m |= inward

        if deltas is not None:
            for d in (deltas.values() if isinstance(deltas, dict) else [deltas]):
                if d is None or len(d) != len(armor_verts):
                    continue
                inward = (
                    (np.abs(armor_verts[:, 0]) > 0.20)
                    & (np.abs(armor_verts[:, 0]) < 1.25)
                    & (armor_verts[:, 2] >= self.ref.chest_z_min - 3.0)
                    & (armor_verts[:, 2] <= self.ref.chest_z_max + 3.0)
                    & (d[:, 0] * armor_verts[:, 0] < -0.15)
                )
                wrap_m |= inward
        return wrap_m

    def _get_ref_lr(self, slider_name):
        if not slider_name or slider_name not in self.ref.slider_deltas:
            return None, None
        cache = getattr(self, "_ref_lr_cache", None)
        if cache is None:
            cache = self._ref_lr_cache = {}
        if slider_name not in cache:
            bv = self.ref.base_verts
            bz = (bv[:, 2] >= self.ref.chest_z_min) & (bv[:, 2] <= self.ref.chest_z_max) & (bv[:, 1] >= 1.5)
            l_m = bz & (bv[:, 0] <= -2.5) & (bv[:, 0] >= -4.5)
            r_m = bz & (bv[:, 0] >= 2.5) & (bv[:, 0] <= 4.5)
            if np.any(l_m) and np.any(r_m):
                d = self.ref.slider_deltas[slider_name]
                cache[slider_name] = (d[l_m].mean(0).astype(np.float32), d[r_m].mean(0).astype(np.float32))
            else:
                cache[slider_name] = (None, None)
        return cache[slider_name]

    def _classify_ref_slider(self, ref_delta):
        """Returns (is_inward, is_midline_pull) from reference body delta geometry."""
        if ref_delta is None:
            return False, False
        nz = np.linalg.norm(ref_delta, axis=1) > 0.05
        if not np.any(nz):
            return False, False
        mean_norm_dot = float(np.mean(np.einsum("ij,ij->i", ref_delta[nz], self.ref.base_normals[nz])))
        is_inward = mean_norm_dot < -0.05
        bv = self.ref.base_verts
        chest_lr = (
            nz
            & (bv[:, 2] >= self.ref.chest_z_min)
            & (bv[:, 2] <= self.ref.chest_z_max)
            & (bv[:, 1] >= 1.5)
            & (np.abs(bv[:, 0]) >= 0.8)
        )
        is_midline_pull = False
        if np.any(chest_lr):
            inward_x = -ref_delta[chest_lr, 0] * np.sign(bv[chest_lr, 0])
            is_midline_pull = float(np.mean(inward_x)) > 0.20 and mean_norm_dot < 0.25
        return is_inward, is_midline_pull

    def _smooth_delta_outliers(self, delta, topo, knot_mask=None, iters=2):
        """Relaxes isolated 1-ring single-vertex jumps in transported base deltas without altering valid edge curves."""
        if topo is None or topo.get("adj_norm") is None or len(delta) == 0:
            return delta
        A = topo["adj_norm"]
        has_nbr = topo["deg"] > 0
        if not np.any(has_nbr):
            return delta
        avg_e = topo["avg_edge_len"]
        thresh = np.maximum(0.60, np.minimum(1.80, 0.80 * avg_e))
        out = delta.copy()
        for _ in range(iters):
            nb_mean = A @ out
            dev = np.linalg.norm(out - nb_mean, axis=1)
            mask = has_nbr & (dev > thresh)
            if knot_mask is not None:
                mask &= (~knot_mask)
            if not np.any(mask):
                break
            out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
        return out

    def _get_cleav_knot_mask(self, armor_verts, topo):
        if topo is None or len(armor_verts) == 0:
            return None
        if "_cleav_knot_mask" not in topo:
            ch = (armor_verts[:, 2] >= 92.0) & (armor_verts[:, 2] <= self.ref.chest_z_max + 1.0) & (armor_verts[:, 1] >= 2.0)
            c_mask = ch & (np.abs(armor_verts[:, 0]) <= 1.8)
            km = np.zeros(len(armor_verts), dtype=bool)
            if np.any(c_mask):
                for isl in np.unique(topo["island_id"][c_mask]):
                    isl_v = topo["island_id"] == isl
                    if int(isl_v.sum()) <= 125 and float(np.max(np.abs(armor_verts[isl_v, 0]))) <= 1.8:
                        km |= isl_v
            topo["_cleav_knot_mask"] = km
        return topo["_cleav_knot_mask"]

    def _get_cleav_ribbon_mask(self, armor_verts, topo):
        if topo is None or len(armor_verts) == 0:
            return None
        if "_cleav_ribbon_mask" not in topo:
            ch = (armor_verts[:, 2] >= 91.0) & (armor_verts[:, 2] <= 100.0) & (armor_verts[:, 1] >= 2.0)
            c_mask = ch & (np.abs(armor_verts[:, 0]) <= 3.0)
            rm = np.zeros(len(armor_verts), dtype=bool)
            if np.any(c_mask):
                knot = self._get_cleav_knot_mask(armor_verts, topo)
                for isl in np.unique(topo["island_id"][c_mask]):
                    isl_v = topo["island_id"] == isl
                    if knot is not None and np.any(knot[isl_v]):
                        continue
                    rx = armor_verts[isl_v, 0]
                    rz = armor_verts[isl_v, 2]
                    if (
                        float(rz.min()) >= 91.0
                        and float(rz.max()) <= 100.0
                        and float(rz.max() - rz.min()) <= 6.0
                        and float(np.max(np.abs(rx))) <= 4.2
                    ):
                        rm |= isl_v
            topo["_cleav_ribbon_mask"] = rm
        return topo["_cleav_ribbon_mask"]

    def _get_cleav_bridge_components(self, armor_verts, topo):
        """
        Narrow isolated chest-spanning strap classifier: finds thin horizontal strap
        components (Z-span including 1-ring <= 4.5u, z >= 91.0, len <= 160) spanning
        continuously across |x| < 2.6 from left (x <= -2.4) to right (x >= +2.4).
        Leaves larger cup plates and full cuirasses untouched.
        """
        if topo is None or len(armor_verts) == 0:
            return None, []
        if "_cleav_bridge_cache" in topo:
            return topo["_cleav_bridge_cache"]

        n = len(armor_verts)
        ch = (
            (armor_verts[:, 2] >= 91.0)
            & (armor_verts[:, 2] <= self.ref.chest_z_max + 4.0)
            & (armor_verts[:, 1] >= 1.5)
        )
        knot_m = self._get_cleav_knot_mask(armor_verts, topo)
        mid_zone = ch & (np.abs(armor_verts[:, 0]) < 2.6)
        if knot_m is not None:
            mid_zone &= (~knot_m)

        bm = np.zeros(n, dtype=bool)
        comps = []
        eu, ev = topo["edges_u"], topo["edges_v"]
        if np.any(mid_zone) and len(eu) > 0:
            e_in = mid_zone[eu] & mid_zone[ev]
            sub_labels, _ = graph_components(n, eu[e_in], ev[e_in])
            mid_idx = np.where(mid_zone)[0]
            for cid in np.unique(sub_labels[mid_idx]):
                comp = mid_idx[sub_labels[mid_idx] == cid]
                if len(comp) < 2 or len(comp) > 160:
                    continue
                comp_mask = np.zeros(n, dtype=bool)
                comp_mask[comp] = True
                ring1_all = comp_mask.copy()
                ring1_all[eu[comp_mask[ev]]] = True
                ring1_ch = ring1_all & ch
                rx_r = armor_verts[ring1_ch, 0]
                rz_all = armor_verts[ring1_all, 2]
                spans_lr = (float(rx_r.min()) <= -2.4) and (float(rx_r.max()) >= 2.4)
                narrow_strap = (float(rz_all.max() - rz_all.min()) <= 4.5) and (float(rz_all.min()) >= 91.0)
                if spans_lr and narrow_strap:
                    bm[comp] = True
                    comps.append((comp.astype(np.int32), int(topo["island_id"][comp[0]])))

        res = (bm, comps)
        topo["_cleav_bridge_cache"] = res
        return res

    def apply_cleavage_corridor_bridge(
        self, armor_verts, deltas, topo, binding=None, slider_name=None,
        preserve_push=False, clamp_midline=True,
    ):
        """
        Bilateral Cleavage Corridor Bridge:
        - Harmonically bridges narrow chest-spanning straps (|x| < 2.6, Z-span <= 4.5u) between left & right anchors.
        - Translates central knots and dangling tails (<= 125v, |x| <= 1.8) rigidly over the whole island.
        - Smoothly ramps vertical abdomen-to-bra straps (z_min < 86, 90 <= z_max <= 94.5) in (X, Z).
        - Bridges narrow lower-cup seams on cuirasses/bodices (> 160v) and clamps non-bridging chest halves at X=0.
        - Bridges connector cords/ribbons across Z in [91.5, 100.0] between left and right breast cup anchors.
        """
        ref_L, ref_R = self._get_ref_lr(slider_name)
        has_ref_lr = ref_L is not None and (float(np.max(np.abs(ref_L))) > 1e-5 or float(np.max(np.abs(ref_R))) > 1e-5)
        if topo is None or len(armor_verts) == 0 or (np.max(np.abs(deltas)) < 1e-5 and not has_ref_lr):
            return deltas

        ch = (armor_verts[:, 2] >= self.ref.chest_z_min - 2.0) & (armor_verts[:, 2] <= self.ref.chest_z_max + 4.0) & (armor_verts[:, 1] >= 2.0)
        c_mask = ch & (np.abs(armor_verts[:, 0]) <= 3.0)
        if not np.any(c_mask):
            return deltas

        out = deltas.copy()
        knot_m = self._get_cleav_knot_mask(armor_verts, topo)
        rib_m = self._get_cleav_ribbon_mask(armor_verts, topo)
        bridge_m, bridge_comps = self._get_cleav_bridge_components(armor_verts, topo)
        excl_m = np.zeros(len(armor_verts), dtype=bool)
        if knot_m is not None:
            excl_m |= knot_m
        if rib_m is not None:
            excl_m |= rib_m
        if bridge_m is not None:
            excl_m |= bridge_m

        l_c_raw = ch & (armor_verts[:, 0] <= -2.2) & (armor_verts[:, 0] >= -5.5) & (armor_verts[:, 2] >= 92.0)
        r_c_raw = ch & (armor_verts[:, 0] >= 2.2) & (armor_verts[:, 0] <= 5.5) & (armor_verts[:, 2] >= 92.0)
        l_c_clean = l_c_raw & (~excl_m)
        r_c_clean = r_c_raw & (~excl_m)
        l_c = l_c_clean if np.any(l_c_clean) else l_c_raw
        r_c = r_c_clean if np.any(r_c_clean) else r_c_raw

        has_local_anchors = np.any(l_c) and np.any(r_c)
        if has_local_anchors:
            dL_all = out[l_c].mean(0)
            dR_all = out[r_c].mean(0)
        elif ref_L is not None:
            dL_all, dR_all = ref_L, ref_R
        else:
            dL_all = out.mean(0)
            dR_all = out.mean(0)
        dMid_all = 0.5 * (dL_all + dR_all)

        # Narrow isolated chest-spanning straps via harmonic Laplacian interpolation
        A = topo.get("adj_norm")
        for comp, isl in bridge_comps:
            isl_full = topo["island_id"] == isl
            rz_c = armor_verts[comp, 2]
            z_lo, z_hi = float(rz_c.min()) - 1.5, float(rz_c.max()) + 1.5
            isl_l = isl_full & ch & (armor_verts[:, 0] <= -2.4) & (armor_verts[:, 0] >= -5.5)
            isl_r = isl_full & ch & (armor_verts[:, 0] >= 2.4) & (armor_verts[:, 0] <= 5.5)
            isl_l_z = isl_l & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
            isl_r_z = isl_r & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
            if np.any(isl_l_z) and np.any(isl_r_z):
                dL = out[isl_l_z].mean(0)
                dR = out[isl_r_z].mean(0)
            elif np.any(isl_l) and np.any(isl_r):
                dL = out[isl_l].mean(0)
                dR = out[isl_r].mean(0)
            else:
                l_z = l_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                r_z = r_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                if np.any(l_z) and np.any(r_z):
                    dL = out[l_z].mean(0)
                    dR = out[r_z].mean(0)
                else:
                    dL, dR = dL_all, dR_all

            h_out = out.copy()
            u = np.clip((armor_verts[comp, 0] - (-2.6)) / 5.2, 0.0, 1.0)[:, None]
            h_out[comp] = (1.0 - u) * dL[None, :] + u * dR[None, :]
            if A is not None:
                comp_upd = comp[topo["deg"][comp] > 0]
                if len(comp_upd) > 0:
                    A_sub = A[comp_upd]
                    for _ in range(40):
                        h_out[comp_upd] = A_sub @ h_out

            if preserve_push:
                cur_f = out[comp] @ self.ref.fwd_dir
                h_f = h_out[comp] @ self.ref.fwd_dir
                behind = cur_f < h_f
                if np.any(behind):
                    out[comp[behind]] = h_out[comp[behind]]
            else:
                out[comp] = h_out[comp]

        br_idx = np.where(bridge_m)[0] if (bridge_m is not None and np.any(bridge_m)) else None

        isls = np.unique(topo["island_id"][c_mask])
        for isl in isls:
            isl_full = topo["island_id"] == isl
            im = isl_full & ch
            if not np.any(im):
                continue

            isl_size = int(isl_full.sum())
            rx_full = armor_verts[isl_full, 0]
            rz_full = armor_verts[isl_full, 2]

            # 1. Central knot, tails, or small charms (<= 125v, |x| <= 1.8) -> rigid translation
            if knot_m is not None and np.any(knot_m[isl_full]):
                mid_use = None
                if br_idx is not None:
                    knot_center = armor_verts[isl_full].mean(axis=0)
                    d_br = np.linalg.norm(armor_verts[br_idx] - knot_center[None, :], axis=1)
                    near_br = d_br < 1.5
                    if np.any(near_br):
                        w_br = (1.0 / (d_br[near_br] + 0.05))[:, None]
                        mid_use = np.sum(out[br_idx[near_br]] * w_br, axis=0) / np.sum(w_br)
                if mid_use is None:
                    z_lo, z_hi = float(rz_full.min()) - 1.5, float(rz_full.max()) + 1.5
                    l_z = l_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                    r_z = r_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                    if np.any(l_z) and np.any(r_z):
                        mid_use = 0.5 * (out[l_z].mean(0) + out[r_z].mean(0))
                    else:
                        mid_use = dMid_all
                        if preserve_push and not has_local_anchors:
                            cur_mid = out[isl_full].mean(0)
                            if float(cur_mid @ self.ref.fwd_dir) > float(dMid_all @ self.ref.fwd_dir):
                                mid_use = cur_mid
                out[isl_full] = mid_use[None, :]
                continue

            # 2. Vertical abdomen-to-bra straps: start below chest (z_min < 86) and meet bra (90 <= z_max <= 94.5)
            if float(rz_full.min()) < 86.0 and 90.0 <= float(rz_full.max()) <= 94.5:
                ramp_m = isl_full & (armor_verts[:, 1] >= 1.5) & (armor_verts[:, 2] >= 84.0) & (armor_verts[:, 2] <= 94.5) & (np.abs(armor_verts[:, 0]) <= 4.2)
                if np.any(ramp_m):
                    z_top = max(88.0, float(rz_full.max()))
                    dL_use, dR_use = dL_all, dR_all
                    if preserve_push and not has_local_anchors:
                        tip_m = ramp_m & (armor_verts[:, 2] >= z_top - 1.5) & (np.abs(armor_verts[:, 0]) <= 2.5)
                        if np.any(tip_m):
                            tip_d = out[tip_m].mean(0)
                            if float(tip_d @ self.ref.fwd_dir) > float(dMid_all @ self.ref.fwd_dir):
                                extra = tip_d - dMid_all
                                dL_use = dL_all + extra
                                dR_use = dR_all + extra
                    w_z = np.clip((armor_verts[ramp_m, 2] - 84.0) / (z_top - 84.0), 0.0, 1.0)
                    ax = np.abs(armor_verts[ramp_m, 0])
                    w_x = np.where(ax <= 2.0, 1.0, np.clip(0.5 * (1.0 + np.cos(np.pi * np.clip((ax - 2.0) / 2.2, 0.0, 1.0))), 0.0, 1.0))
                    w = (w_z * w_x)[:, None]
                    u = np.clip((armor_verts[ramp_m, 0] - (-2.5)) / 5.0, 0.0, 1.0)[:, None]
                    br = (1.0 - u) * dL_use[None, :] + u * dR_use[None, :]
                    out[ramp_m] = (1.0 - w) * out[ramp_m] + w * br
                continue

            is_rib = bool(rib_m is not None and np.any(rib_m[isl_full]))
            # 3. Full-torso continuous cuirasses / large cup plates (> 160v, non-ribbon):
            #    Bridge narrow lower-cup seams (<= 4.5u tall, Z <= 98) so inner corners stay aligned with cups,
            #    then clamp non-bridged left/right halves against X=0 crossing (when clamp_midline=True).
            if not is_rib and isl_size > 160 and float(rz_full.max()) > 94.0:
                cup_mid = im & (np.abs(armor_verts[:, 0]) < 3.0) & (armor_verts[:, 2] >= 91.5)
                if bridge_m is not None:
                    cup_mid &= (~bridge_m)
                if np.any(cup_mid):
                    cm_z = armor_verts[cup_mid, 2]
                    if float(cm_z.max() - cm_z.min()) <= 4.5 and float(cm_z.max()) <= 98.0:
                        cup_bridge = im & (np.abs(armor_verts[:, 0]) < 4.0) & (armor_verts[:, 2] >= 91.5)
                        if bridge_m is not None:
                            cup_bridge &= (~bridge_m)
                        z_lo, z_hi = float(cm_z.min()) - 1.5, float(cm_z.max()) + 1.5
                        l_z_all = l_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                        r_z_all = r_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                        l_z_out = l_z_all & (armor_verts[:, 0] <= -3.2)
                        r_z_out = r_z_all & (armor_verts[:, 0] >= 3.2)
                        l_z = l_z_out if np.any(l_z_out) else l_z_all
                        r_z = r_z_out if np.any(r_z_out) else r_z_all
                        if np.any(l_z) and np.any(r_z):
                            dL = out[l_z].mean(0)
                            dR = out[r_z].mean(0)
                        else:
                            dL, dR = dL_all, dR_all
                        rx_c = armor_verts[cup_bridge, 0]
                        u = np.clip((rx_c - (-2.2)) / 4.4, 0.0, 1.0)[:, None]
                        br = (1.0 - u) * dL[None, :] + u * dR[None, :]
                        w_b = np.where(np.abs(rx_c) <= 2.2, 1.0, np.clip(0.5 * (1.0 + np.cos(np.pi * np.clip((np.abs(rx_c) - 2.2) / 1.8, 0.0, 1.0))), 0.0, 1.0))[:, None]
                        blended = w_b * br + (1.0 - w_b) * out[cup_bridge]
                        if preserve_push:
                            cur_f = out[cup_bridge] @ self.ref.fwd_dir
                            bl_f = blended @ self.ref.fwd_dir
                            behind = cur_f < bl_f
                            if np.any(behind):
                                cb_idx = np.where(cup_bridge)[0]
                                out[cb_idx[behind]] = blended[behind]
                        else:
                            out[cup_bridge] = blended
                if clamp_midline:
                    left_side = im & (armor_verts[:, 0] < -0.05) & (armor_verts[:, 2] >= 92.0)
                    right_side = im & (armor_verts[:, 0] > 0.05) & (armor_verts[:, 2] >= 92.0)
                    if bridge_m is not None:
                        left_side &= (~bridge_m)
                        right_side &= (~bridge_m)
                    if np.any(left_side):
                        out[left_side, 0] = np.minimum(out[left_side, 0], 0.05 - armor_verts[left_side, 0])
                    if np.any(right_side):
                        out[right_side, 0] = np.maximum(out[right_side, 0], -0.05 - armor_verts[right_side, 0])
                continue

            # 4. Cleavage connectors (ribbons or <= 160v) across Z in [91.5, 100.0] (skip collar/shoulder straps)
            cord_m = im & (armor_verts[:, 2] >= 91.5) & (armor_verts[:, 2] <= 100.0)
            if bridge_m is not None:
                cord_m &= (~bridge_m)
            if (
                (is_rib or (isl_size <= 160 and float(rz_full.max()) >= 92.5))
                and np.any(cord_m)
                and float(rz_full.min()) <= 100.0
                and not (float(rz_full.min()) >= 96.5 and float(rz_full.max()) > 102.0)
            ):
                rz_c = armor_verts[cord_m, 2]
                z_lo, z_hi = float(rz_c.min()) - 1.5, float(rz_c.max()) + 1.5
                l_z = l_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                r_z = r_c & (armor_verts[:, 2] >= z_lo) & (armor_verts[:, 2] <= z_hi)
                if np.any(l_z) and np.any(r_z):
                    dL = out[l_z].mean(0)
                    dR = out[r_z].mean(0)
                else:
                    dL, dR = dL_all, dR_all
                rx_c = armor_verts[cord_m, 0]
                u = np.clip((rx_c - (-2.0)) / 4.0, 0.0, 1.0)[:, None]
                br = (1.0 - u) * dL[None, :] + u * dR[None, :]
                fade_w = 1.8 if is_rib else 1.0
                w_b = np.where(np.abs(rx_c) <= 2.0, 1.0, np.clip(0.5 * (1.0 + np.cos(np.pi * np.clip((np.abs(rx_c) - 2.0) / fade_w, 0.0, 1.0))), 0.0, 1.0))[:, None]
                blended = w_b * br + (1.0 - w_b) * out[cord_m]
                if preserve_push:
                    cur_f = out[cord_m] @ self.ref.fwd_dir
                    bl_f = blended @ self.ref.fwd_dir
                    behind = cur_f < bl_f
                    if np.any(behind):
                        cm_idx = np.where(cord_m)[0]
                        out[cm_idx[behind]] = blended[behind]
                else:
                    out[cord_m] = blended

        return out

    def solve_cleavage_bridge(
        self, armor_verts, deltas, topo, binding=None, apply_anchors=True,
        slider_name=None, preserve_push=False, clamp_midline=True, bridge_cleavage=True,
    ):
        if bridge_cleavage:
            out = self.apply_cleavage_corridor_bridge(
                armor_verts, deltas, topo, binding=binding, slider_name=slider_name,
                preserve_push=preserve_push, clamp_midline=clamp_midline,
            )
        else:
            out = deltas.copy()
        knot_exempt = self._get_cleav_knot_mask(armor_verts, topo)
        rib_exempt = self._get_cleav_ribbon_mask(armor_verts, topo)
        bridge_exempt, _ = self._get_cleav_bridge_components(armor_verts, topo)
        if clamp_midline:
            wrap_exempt = self._get_wrap_mask(armor_verts, deltas)
            exempt = np.zeros(len(armor_verts), dtype=bool)
            for m in (knot_exempt, rib_exempt, bridge_exempt):
                if m is not None:
                    exempt |= m
            out = self._clamp_chest_midline_crossing(armor_verts, out, exempt_mask=exempt, wrap_mask=wrap_exempt)
        if apply_anchors:
            anchored = self._apply_charm_anchors(armor_verts, out, topo, binding)
            if knot_exempt is not None and np.any(knot_exempt):
                anchored[knot_exempt] = out[knot_exempt]
            out = anchored
        out = rigidify_deltas(out, topo, binding=binding)
        return out

    def _binding_normal_penalty(self, dists, dots):
        """Enforce normal compatibility; near contact (<0.35) only reject genuinely opposing faces (dot < -0.30)."""
        base_pen = np.minimum(4.5, 3.0 * np.maximum(0.0, self.normal_threshold - dots))
        opposing = dots < -0.30
        near_contact = (dists < 0.35) & (~opposing)
        return np.where(near_contact, 0.0, np.where(opposing, np.maximum(1.5, base_pen), base_pen))

    def compute_armor_binding(self, armor_verts, armor_normals, armor_tris, topo=None):
        n_armor = len(armor_verts)
        if n_armor == 0:
            return {
                "indices": np.zeros((0, 4), dtype=np.int32),
                "weights": np.zeros((0, 4), dtype=np.float32),
                "tri_vert_idx": np.zeros((0, 3), dtype=np.int32),
                "tri_bary": np.zeros((0, 3), dtype=np.float32),
                "bound_base_pt": np.zeros((0, 3), dtype=np.float32),
                "bound_rest_norm": np.zeros((0, 3), dtype=np.float32),
                "rot_alpha": np.zeros(0, dtype=np.float32),
                "h_pos": np.zeros(0, dtype=np.float32),
                "armor_zone": np.zeros(0, dtype=np.int8),
                "can_push": np.zeros(0, dtype=bool),
                "max_dot": np.zeros(0, dtype=np.float32),
                "base_dist": np.zeros(0, dtype=np.float32),
                "base_signed": np.zeros(0, dtype=np.float32),
                "median_dist": 0.0,
                "target_clearance": np.zeros(0, dtype=np.float32),
                "single_clearance": np.zeros(0, dtype=np.float32),
                "valid_tris": np.zeros((0, 3), dtype=np.int32),
                "is_floating": np.zeros(0, dtype=bool),
                "extremity_zones": [],
                "active_charms": None,
            }

        k_cand = min(24, len(self.ref.base_verts))
        dists, indices = kdtree_query(self.ref.base_tree, armor_verts, k=k_cand)
        if k_cand == 1:
            dists, indices = dists[:, None], indices[:, None]

        dots = np.einsum("nkj,nj->nk", self.ref.base_normals[indices], armor_normals)
        norm_pen = self._binding_normal_penalty(dists, dots)
        penalized_dists = dists + norm_pen

        order = np.argsort(penalized_dists, axis=1)[:, :4]
        rows = np.arange(n_armor)[:, None]
        bound_indices = indices[rows, order].astype(np.int32)
        bound_weights = 1.0 / (dists[rows, order] + 1e-6)
        bound_weights = (bound_weights / np.sum(bound_weights, axis=1, keepdims=True)).astype(np.float32)

        rest_norms = self.ref.base_normals_calc if CONSISTENT_REST_NORMALS else self.ref.base_normals
        if self.ref.base_tri_tree is not None and len(self.ref.base_tri_arr) > 0:
            k_tri = min(16, len(self.ref.base_tri_arr))
            _, tri_cands = kdtree_query(self.ref.base_tri_tree, armor_verts, k=k_tri)
            if k_tri == 1:
                tri_cands = tri_cands[:, None]

            cand_t_idx = self.ref.base_tri_arr[tri_cands]
            tv0 = self.ref.base_verts[cand_t_idx[:, :, 0]]
            tv1 = self.ref.base_verts[cand_t_idx[:, :, 1]]
            tv2 = self.ref.base_verts[cand_t_idx[:, :, 2]]
            c_pts, bu, bv, bw = closest_points_on_triangles(armor_verts, tv0, tv1, tv2)

            tn0 = rest_norms[cand_t_idx[:, :, 0]]
            tn1 = rest_norms[cand_t_idx[:, :, 1]]
            tn2 = rest_norms[cand_t_idx[:, :, 2]]
            c_norms = tn0 * bu[..., None] + tn1 * bv[..., None] + tn2 * bw[..., None]
            cn_len = np.linalg.norm(c_norms, axis=2, keepdims=True)
            c_norms = np.divide(c_norms, cn_len, out=np.zeros_like(c_norms), where=cn_len > 1e-8)

            c_dists = np.linalg.norm(armor_verts[:, None, :] - c_pts, axis=2)
            c_dots = np.einsum("nkj,nj->nk", c_norms, armor_normals)
            c_pen = self._binding_normal_penalty(c_dists, c_dots)
            best_t = np.argmin(c_dists + c_pen, axis=1)
            r_idx = np.arange(n_armor)

            tri_vert_idx = cand_t_idx[r_idx, best_t].astype(np.int32)
            tri_bary = np.column_stack((bu[r_idx, best_t], bv[r_idx, best_t], bw[r_idx, best_t])).astype(np.float32)
            bound_base_pt = c_pts[r_idx, best_t].astype(np.float32)
            bound_rest_norm = c_norms[r_idx, best_t].astype(np.float32)
            base_dist = c_dists[r_idx, best_t].astype(np.float32)
            base_signed = np.einsum("ij,ij->i", armor_verts - bound_base_pt, bound_rest_norm).astype(np.float32)
            best_tri_id = tri_cands[r_idx, best_t]
            armor_zone = self.ref.tri_zones[best_tri_id].astype(np.int8)
        else:
            tri_vert_idx = bound_indices[:, :3]
            tri_bary = bound_weights[:, :3] / np.maximum(np.sum(bound_weights[:, :3], axis=1, keepdims=True), 1e-6)
            bound_base_pt = np.einsum("nk,nkj->nj", bound_weights, self.ref.base_verts[bound_indices]).astype(np.float32)
            bound_rest_norm = normalize_rows(np.einsum("nk,nkj->nj", bound_weights, rest_norms[bound_indices])).astype(np.float32)
            base_dist = dists[:, 0].astype(np.float32)
            base_signed = np.einsum("ij,ij->i", armor_verts - bound_base_pt, bound_rest_norm).astype(np.float32)
            armor_zone = self.ref.vert_zones[bound_indices[:, 0]].astype(np.int8)

        k_chk = min(16, k_cand)
        max_dot = np.max(dots[:, :k_chk], axis=1).astype(np.float32)

        in_cleav_band = (
            (armor_verts[:, 2] >= self.ref.chest_z_min - 2.0)
            & (armor_verts[:, 2] <= self.ref.chest_z_max + 2.0)
            & (armor_verts[:, 1] >= 1.5)
        )
        cleav_x_fade = np.where(in_cleav_band, np.clip((np.abs(armor_verts[:, 0]) - 1.6) / 1.6, 0.0, 1.0), 1.0)
        rot_alpha = (cleav_x_fade * np.clip(1.0 - (base_dist - 0.5) / 1.5, 0.0, 1.0)).astype(np.float32)
        h_pos = np.maximum(0.0, base_signed).astype(np.float32)

        extremity_zones, in_ext_clamp = [], np.zeros(n_armor, dtype=bool)
        if self.ref.extremity_zone_list:
            zmap = {zn: zid for zid, (zn, _) in enumerate(self.ref.extremity_zone_list)}
            ankle_zones = [zmap[k] for k in ("L_ANKLE", "R_ANKLE") if k in zmap]
            v_zone = self.ref.extremity_zone_of_base_vert[indices[:, 0]].copy()
            d0 = min_dists = dists[:, 0]
            if len(armor_tris) > 0 and np.any(d0 > 1.2) and np.any(v_zone >= 0):
                far_mask = d0 > 1.2
                e01, e12, e20 = armor_tris[:, [0, 1]], armor_tris[:, [1, 2]], armor_tris[:, [2, 0]]
                ae = np.vstack([e01, e01[:, [1, 0]], e12, e12[:, [1, 0]], e20, e20[:, [1, 0]]])
                ae_u, ae_v = ae[:, 0], ae[:, 1]
                for _ in range(128):
                    cand_e = far_mask[ae_u] & (v_zone[ae_u] < 0) & (v_zone[ae_v] >= 0)
                    if ankle_zones:
                        cand_e &= ~(np.isin(v_zone[ae_v], ankle_zones) & (armor_verts[ae_u, 2] > self.ref.z_min + 16.0))
                    if not np.any(cand_e):
                        break
                    v_zone[ae_u[cand_e]] = v_zone[ae_v[cand_e]]

            ass_mask = (v_zone >= 0) & (d0 > 1.3)
            unass_far = np.where((v_zone < 0) & (d0 > 2.5))[0]
            if np.any(ass_mask) and len(unass_far) > 0:
                ass_idx = np.where(ass_mask)[0]
                ad, ai = kdtree_query(cKDTree(armor_verts[ass_idx], balanced_tree=False), armor_verts[unass_far], k=1)
                near_ass = ad < 2.0
                if ankle_zones:
                    near_ass &= ~(np.isin(v_zone[ass_idx[ai]], ankle_zones) & (armor_verts[unass_far, 2] > self.ref.z_min + 16.0))
                if np.any(near_ass):
                    v_zone[unass_far[near_ass]] = v_zone[ass_idx[ai[near_ass]]]

            still_unass = (v_zone < 0) & (d0 > 3.0)
            if np.any(still_unass):
                if "L_WRIST" in zmap:
                    v_zone[still_unass & (armor_verts[:, 0] < -0.65 * self.ref.x_abs_max) & (armor_verts[:, 2] < self.ref.chest_z_min)] = zmap["L_WRIST"]
                if "R_WRIST" in zmap:
                    v_zone[still_unass & (armor_verts[:, 0] >  0.65 * self.ref.x_abs_max) & (armor_verts[:, 2] < self.ref.chest_z_min)] = zmap["R_WRIST"]
                if "L_ANKLE" in zmap:
                    v_zone[still_unass & (armor_verts[:, 2] < self.ref.z_min - 1.0) & (armor_verts[:, 0] <= 0.0)] = zmap["L_ANKLE"]
                if "R_ANKLE" in zmap:
                    v_zone[still_unass & (armor_verts[:, 2] < self.ref.z_min - 1.0) & (armor_verts[:, 0] >  0.0)] = zmap["R_ANKLE"]

            for zid, (_, seed_mask) in enumerate(self.ref.extremity_zone_list):
                z_idx = np.where((v_zone == zid) & (d0 > 0.6))[0]
                if len(z_idx) > 0:
                    alpha = np.clip((d0[z_idx] - 0.6) / 1.4, 0.0, 1.0).astype(np.float32)
                    extremity_zones.append((z_idx, alpha, seed_mask))
                    in_ext_clamp[z_idx[alpha > 0.15]] = True
        else:
            min_dists = dists[:, 0]

        near_extremity = (
            (armor_verts[:, 2] > self.ref.z_max - 5.0)
            | (armor_verts[:, 2] < self.ref.z_min + 5.0)
            | in_ext_clamp
        )
        rest_outside = base_signed >= -0.05
        dot_ok = np.where(rest_outside, max_dot > -0.45, max_dot > -0.15)
        can_push = dot_ok & (~near_extremity) & (base_dist < 10.0) & (base_signed > np.where(max_dot > 0.15, -0.55, -0.25))
        valid_tris = armor_tris[np.all(can_push[armor_tris], axis=1)] if len(armor_tris) > 0 else np.zeros((0, 3), dtype=np.int32)

        if len(armor_tris) > 0:
            e01 = np.linalg.norm(armor_verts[armor_tris[:, 1]] - armor_verts[armor_tris[:, 0]], axis=1)
            e12 = np.linalg.norm(armor_verts[armor_tris[:, 2]] - armor_verts[armor_tris[:, 1]], axis=1)
            e20 = np.linalg.norm(armor_verts[armor_tris[:, 0]] - armor_verts[armor_tris[:, 2]], axis=1)
            max_e = np.maximum(e01, np.maximum(e12, e20)).astype(np.float64)
            v_edge = np.zeros(n_armor, dtype=np.float64)
            for c in range(3):
                np.maximum.at(v_edge, armor_tris[:, c], max_e)
            v_edge = v_edge.astype(np.float32)
        else:
            v_edge = np.zeros(n_armor, dtype=np.float32)

        rest_clear = np.clip(base_signed, 0.04, 0.26).astype(np.float32)
        sag_pad = np.clip(0.085 * v_edge, 0.0, max(0.0, self.margin - 0.12)).astype(np.float32)
        target_clearance = np.minimum(self.margin, rest_clear + sag_pad).astype(np.float32)
        raw_single = np.minimum(
            max(self.single_margin, 0.16),
            np.clip(base_signed, 0.03, self.single_margin) + 0.4 * sag_pad,
        )
        base_cap = np.where(base_signed >= 0.0, np.maximum(base_signed, self.single_margin), base_signed)
        single_clearance = np.minimum(raw_single, base_cap).astype(np.float32)

        return {
            "indices": bound_indices,
            "weights": bound_weights,
            "tri_vert_idx": tri_vert_idx,
            "tri_bary": tri_bary,
            "bound_base_pt": bound_base_pt,
            "bound_rest_norm": bound_rest_norm,
            "rot_alpha": rot_alpha,
            "h_pos": h_pos,
            "armor_zone": armor_zone,
            "can_push": can_push,
            "max_dot": max_dot,
            "base_dist": base_dist,
            "base_signed": base_signed,
            "median_dist": float(np.median(min_dists)),
            "target_clearance": target_clearance,
            "single_clearance": single_clearance,
            "valid_tris": valid_tris,
            "is_floating": (min_dists >= 1.2),
            "extremity_zones": extremity_zones,
            "active_charms": None,
        }

    def _ensure_active_charms(self, topo, binding):
        if topo is None or binding is None or binding["active_charms"] is not None:
            return
        raw_charms = topo.get("rigid_charms") or []
        if not raw_charms:
            binding["active_charms"] = []
            return
        bn = binding["bound_rest_norm"]
        closed_iids = topo.get("closed_charm_iids") or ()
        kept = []
        for idx in raw_charms:
            if ENABLE_CLOSED_CHARM_FIX and int(topo["island_id"][idx[0]]) in closed_iids:
                kept.append(idx)
                continue
            mean_n = bn[idx].mean(axis=0)
            ml = float(np.linalg.norm(mean_n))
            if ml < 1e-5:
                continue
            mean_n = mean_n / ml
            if float(np.min(bn[idx] @ mean_n)) >= 0.70:
                kept.append(idx)
        binding["active_charms"] = kept

    def _transport_binding_delta(self, binding, ref_delta, morphed_body_normals):
        tri_d = np.einsum("nk,nkj->nj", binding["tri_bary"], ref_delta[binding["tri_vert_idx"]])
        idw_d = interp_bound(binding, ref_delta)
        near_w = binding["rot_alpha"]
        base_d = near_w[:, None] * tri_d + (1.0 - near_w[:, None]) * idw_d

        morph_n = normalize_rows(np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body_normals[binding["tri_vert_idx"]]))
        rest_n = binding["bound_rest_norm"]
        inv_n = (
            (np.einsum("ij,ij->i", morph_n, rest_n) < 0.20)
            | (((rest_n @ self.ref.fwd_dir) > 0.20) & ((morph_n @ self.ref.fwd_dir) < -0.20))
        )
        if np.any(inv_n):
            morph_n[inv_n] = rest_n[inv_n]
        n_diff = morph_n - rest_n
        rot_corr = (near_w * binding["h_pos"])[:, None] * n_diff
        return (base_d + rot_corr).astype(np.float32)

    def _query_surface_penetration(
        self, query_pts, query_norms, query_bound_base_pts, query_bound_norms,
        req_clear, max_euclid_per_pt, min_inward_cos_per_pt, body_surf,
        query_zones=None, min_dot=0.35, min_bound_dot=0.20, k_col=6, allow_cleav_pinch=False,
    ):
        if len(query_pts) == 0:
            return np.zeros(0, dtype=bool), np.zeros(0, dtype=np.float32), np.zeros((0, 3), dtype=np.float32)

        (
            _, morphed_norms, _,
            tri_v0, tri_v1, tri_v2, tri_centers, tri_face_norms, tri_disp, tri_tree, _, _,
        ) = body_surf

        if tri_tree is None or len(tri_centers) == 0:
            return np.zeros(len(query_pts), dtype=bool), np.zeros(len(query_pts), dtype=np.float32), np.zeros((len(query_pts), 3), dtype=np.float32)

        k_q = min(k_col, len(tri_centers))
        _, cand_t = kdtree_query(tri_tree, query_pts, k=k_q)
        if k_q == 1:
            cand_t = cand_t[:, None]

        c_pts, bu, bv, bw = closest_points_on_triangles(query_pts, tri_v0[cand_t], tri_v1[cand_t], tri_v2[cand_t])
        diff = query_pts[:, None, :] - c_pts
        dists = np.linalg.norm(diff, axis=2)

        tri_vert_idx = self.ref.base_tri_arr[cand_t]
        cand_norms = (
            morphed_norms[tri_vert_idx[:, :, 0]] * bu[..., None]
            + morphed_norms[tri_vert_idx[:, :, 1]] * bv[..., None]
            + morphed_norms[tri_vert_idx[:, :, 2]] * bw[..., None]
        )
        cn_len = np.linalg.norm(cand_norms, axis=2, keepdims=True)
        degenerate = ~(cn_len[..., 0] > 1e-8)
        np.divide(cand_norms, cn_len, out=cand_norms, where=cn_len > 1e-8)
        if degenerate.any():
            cand_norms[degenerate] = tri_face_norms[cand_t[degenerate]]

        dots_armor = np.einsum("mkj,mj->mk", cand_norms, query_norms)
        dots_bound = np.einsum("mkj,mj->mk", cand_norms, query_bound_norms)

        td = tri_disp[cand_t]
        base_offsets = np.linalg.norm(self.ref.base_tri_centers[cand_t] - query_bound_base_pts[:, None, :], axis=2)
        base_off_cap = np.where(td > 1.8, np.minimum(16.0, td + 3.0), 3.2)
        euclid_cap = np.maximum(max_euclid_per_pt[:, None], np.where(td > 2.0, np.minimum(5.0, 0.35 * td + 1.5), 0.0))

        zone_ok = np.ones_like(dists, dtype=bool)
        if query_zones is not None and len(self.ref.tri_zones) > 0:
            tz = self.ref.tri_zones[cand_t]
            qz = query_zones[:, None]
            bx = query_bound_base_pts[:, 0:1]
            zone_ok &= ~(((qz == ZONE_L_LEG) & (tz == ZONE_R_LEG)) | ((qz == ZONE_R_LEG) & (tz == ZONE_L_LEG)))
            zone_ok &= ~((bx < -0.25) & (tz == ZONE_R_LEG))
            zone_ok &= ~((bx >  0.25) & (tz == ZONE_L_LEG))
            in_crotch_x = np.abs(bx) < 2.2
            in_pelvis_down = (np.abs(bx) < 4.5) & (query_bound_base_pts[:, 2:3] < self.ref.chest_z_min - 12.0)
            zone_ok &= ~(in_crotch_x & (tz == ZONE_L_LEG) & (cand_norms[:, :, 0] > 0.35))
            zone_ok &= ~(in_crotch_x & (tz == ZONE_R_LEG) & (cand_norms[:, :, 0] < -0.35))
            zone_ok &= ~(in_pelvis_down & ((tz == ZONE_L_LEG) | (tz == ZONE_R_LEG)) & (cand_norms[:, :, 2] < -0.35))
            zone_ok &= ~(((qz == ZONE_L_ARM) & (tz == ZONE_R_ARM)) | ((qz == ZONE_R_ARM) & (tz == ZONE_L_ARM)))
            zone_ok &= ~(((qz == ZONE_L_ARM) | (qz == ZONE_R_ARM)) & (tz == ZONE_TORSO) & (td < 2.2))

        bdot_arr = np.asarray(min_bound_dot, dtype=np.float32)
        bdot_thresh = bdot_arr[:, None] if bdot_arr.ndim == 1 else bdot_arr

        if not allow_cleav_pinch:
            in_cleav_cleft = (
                (np.abs(query_bound_base_pts[:, 0:1]) < 2.2)
                & (query_bound_base_pts[:, 1:2] >= 1.5)
                & (query_bound_base_pts[:, 2:3] >= self.ref.chest_z_min - 2.0)
                & (query_bound_base_pts[:, 2:3] <= self.ref.chest_z_max)
            )
            in_cleav_x = (
                (np.abs(query_bound_base_pts[:, 0:1]) < 3.5)
                & (query_bound_base_pts[:, 1:2] >= 1.5)
                & (query_bound_base_pts[:, 2:3] >= self.ref.chest_z_min - 2.0)
                & (query_bound_base_pts[:, 2:3] <= self.ref.chest_z_max)
            )
            no_cleav_pinch = ~(
                (in_cleav_cleft & (np.abs(cand_norms[:, :, 2]) > 0.45))
                | (
                    in_cleav_x
                    & (
                        ((query_bound_base_pts[:, 0:1] < 0.5) & (cand_norms[:, :, 0] > 0.35))
                        | ((query_bound_base_pts[:, 0:1] > -0.5) & (cand_norms[:, :, 0] < -0.35))
                    )
                )
            )
            no_crush_down = ~((query_bound_norms[:, 2:3] > -0.25) & (cand_norms[:, :, 2] < -0.45))
        else:
            no_cleav_pinch = True
            no_crush_down = True
        no_collar_lift = ~((query_bound_base_pts[:, 2:3] > self.ref.chest_z_max + 2.0) & (self.ref.base_tri_centers[cand_t][:, :, 2] < self.ref.chest_z_max))
        valid_cand = (
            zone_ok
            & no_cleav_pinch
            & no_crush_down
            & no_collar_lift
            & (dots_armor > min_dot)
            & (dots_bound > bdot_thresh)
            & (base_offsets < base_off_cap)
            & (dists < euclid_cap)
        )
        has_hit = np.any(valid_cand, axis=1)

        masked_dists = np.where(valid_cand, dists, 1e9)
        best_k = np.argmin(masked_dists, axis=1)
        r_idx = np.arange(len(query_pts))

        best_diff = diff[r_idx, best_k]
        diff_len = dists[r_idx, best_k]
        closest_norm = cand_norms[r_idx, best_k]
        signed_dist = np.einsum("mj,mj->m", best_diff, closest_norm)
        inward_cos = np.divide(-signed_dist, diff_len, out=np.ones_like(signed_dist), where=diff_len > 1e-5)

        pen_mask = has_hit & ((diff_len <= 0.45) | (signed_dist >= 0.0) | (inward_cos > min_inward_cos_per_pt)) & (signed_dist < req_clear)
        return pen_mask, np.where(pen_mask, req_clear - signed_dist, 0.0).astype(np.float32), closest_norm

    def _query_body_signed_dist_pts(self, pts, body_surf):
        if len(pts) == 0 or body_surf[9] is None or len(body_surf[6]) == 0:
            return np.ones(len(pts), dtype=np.float32)
        _, morphed_norms, _, tri_v0, tri_v1, tri_v2, tri_centers, tri_face_norms, _, tri_tree, _, _ = body_surf
        k_q = min(12, len(tri_centers))
        _, cand_t = kdtree_query(tri_tree, pts, k=k_q)
        if k_q == 1:
            cand_t = cand_t[:, None]
        c_pts, bu, bv, bw = closest_points_on_triangles(pts, tri_v0[cand_t], tri_v1[cand_t], tri_v2[cand_t])
        diff = pts[:, None, :] - c_pts
        dists = np.linalg.norm(diff, axis=2)
        tri_vert_idx = self.ref.base_tri_arr[cand_t]
        cand_norms = (
            morphed_norms[tri_vert_idx[:, :, 0]] * bu[..., None]
            + morphed_norms[tri_vert_idx[:, :, 1]] * bv[..., None]
            + morphed_norms[tri_vert_idx[:, :, 2]] * bw[..., None]
        )
        cn_len = np.linalg.norm(cand_norms, axis=2, keepdims=True)
        deg = ~(cn_len[..., 0] > 1e-8)
        np.divide(cand_norms, cn_len, out=cand_norms, where=cn_len > 1e-8)
        if deg.any():
            cand_norms[deg] = tri_face_norms[cand_t[deg]]
        best_k = np.argmin(dists, axis=1)
        r_idx = np.arange(len(pts))
        return np.einsum("ij,ij->i", diff[r_idx, best_k], cand_norms[r_idx, best_k]).astype(np.float32)

    def _limit_pose_spikes(
        self, armor_verts, topo, binding, shape_deltas_dict,
        eligible, pose_weights, body_surf, min_clear=0.55, iters=3,
        armor_normals=None, armor_tris=None,
    ):
        if topo is None or len(topo["edges_u"]) == 0 or not eligible:
            return set()
        eu_all, ev_all = topo["edges_u"], topo["edges_v"]
        undir = eu_all < ev_all
        eu, ev = eu_all[undir], ev_all[undir]
        if len(eu) == 0:
            return set()
        n = len(armor_verts)
        rest64 = np.asarray(armor_verts, dtype=np.float64)
        l0 = np.linalg.norm(rest64[eu] - rest64[ev], axis=1)
        den_topo = np.maximum(l0, 0.25)
        deg = np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n)
        has_nbr = deg > 0
        inv_deg = (1.0 / np.maximum(deg, 1).astype(np.float64))[:, None]
        knot_mask = self._get_cleav_knot_mask(armor_verts, topo)
        excluded = np.zeros(n, dtype=bool)
        modified = set()
        clip_state = None
        can_clip_guard = (armor_normals is not None) and (armor_tris is not None)

        has_tris = False
        tris_arr = None
        if armor_tris is not None and len(armor_tris) > 0:
            tris_arr = np.asarray(armor_tris, dtype=np.int32)
            e_raw = np.vstack((tris_arr[:, [0, 1]], tris_arr[:, [1, 2]], tris_arr[:, [2, 0]]))
            e_raw = e_raw[e_raw[:, 0] != e_raw[:, 1]]
            if len(e_raw) > 0:
                e_raw.sort(axis=1)
                tri_u = np.unique(e_raw, axis=0)
                tri_eu, tri_ev = tri_u[:, 0].astype(np.int32), tri_u[:, 1].astype(np.int32)
                l0_tri = np.linalg.norm(rest64[tri_eu] - rest64[tri_ev], axis=1)
                den_tri = np.maximum(l0_tri, 0.25)
                deg_tri = np.bincount(tri_eu, minlength=n) + np.bincount(tri_ev, minlength=n)
                has_nbr_tri = deg_tri > 0
                inv_deg_tri = (1.0 / np.maximum(deg_tri, 1).astype(np.float64))[:, None]

                e1_0 = rest64[tris_arr[:, 1]] - rest64[tris_arr[:, 0]]
                e2_0 = rest64[tris_arr[:, 2]] - rest64[tris_arr[:, 0]]
                cross0 = np.cross(e1_0, e2_0)
                norm0 = np.linalg.norm(cross0, axis=1)
                ok_tri = (0.5 * norm0) > 0.02
                a0 = np.maximum(np.linalg.norm(e1_0, axis=1), 1e-9)
                u0 = e1_0 / a0[:, None]
                b0 = np.einsum("ij,ij->i", e2_0, u0)
                c0 = np.maximum(np.linalg.norm(e2_0 - b0[:, None] * u0, axis=1), 1e-9)
                fn0 = np.divide(cross0, norm0[:, None], out=np.zeros_like(cross0), where=norm0[:, None] > 1e-12)

                m_tris = len(tris_arr)
                ta = tb = np.zeros(0, dtype=np.int32)
                smooth_pair = np.zeros(0, dtype=bool)
                if m_tris >= 2:
                    pe = np.vstack((tris_arr[:, [0, 1]], tris_arr[:, [1, 2]], tris_arr[:, [2, 0]]))
                    pt = np.tile(np.arange(m_tris, dtype=np.int32), 3)
                    pkeep = pe[:, 0] != pe[:, 1]
                    pe, pt = pe[pkeep], pt[pkeep]
                    if len(pe) >= 2:
                        pe.sort(axis=1)
                        pord = np.lexsort((pt, pe[:, 1], pe[:, 0]))
                        pes, pts = pe[pord], pt[pord]
                        psame = (pes[:-1, 0] == pes[1:, 0]) & (pes[:-1, 1] == pes[1:, 1]) & (pts[:-1] != pts[1:])
                        ta, tb = pts[:-1][psame], pts[1:][psame]
                        d0_pair = np.clip(np.einsum("ij,ij->i", fn0[ta], fn0[tb]), -1.0, 1.0)
                        smooth_pair = ok_tri[ta] & ok_tri[tb] & (d0_pair > 0.35)
                has_tris = True

        def _mark_seam_groups(mask):
            flat_idx = topo.get("seam_flat_idx")
            if flat_idx is None or not np.any(mask[flat_idx]):
                return mask
            grp_id = topo["seam_group_id"]
            bad_grps = np.zeros(len(topo["seam_counts"]), dtype=bool)
            bad_grps[grp_id[mask[flat_idx]]] = True
            mask[flat_idx[bad_grps[grp_id]]] = True
            return mask

        def _measure_edge_spikes(disp64, cur64, e_u, e_v, l0_e, den_e, h_nbr_e, i_deg_e):
            l1 = np.linalg.norm(cur64[e_u] - cur64[e_v], axis=1)
            bad = (l1 > 4.0) & (l1 > 3.0 * den_e)
            bad_cnt = (
                np.bincount(e_u[bad], minlength=n) + np.bincount(e_v[bad], minlength=n)
                if np.any(bad) else np.zeros(n, dtype=np.int32)
            )
            ratios = l1 / den_e
            bad_corner = (l1 >= 2.5) & (ratios >= 6.0)
            max_r = np.zeros(n, dtype=np.float64)
            max_l1 = np.zeros(n, dtype=np.float64)
            if np.any(bad_corner):
                np.maximum.at(max_r, e_u[bad_corner], ratios[bad_corner])
                np.maximum.at(max_r, e_v[bad_corner], ratios[bad_corner])
                np.maximum.at(max_l1, e_u[bad_corner], l1[bad_corner])
                np.maximum.at(max_l1, e_v[bad_corner], l1[bad_corner])
            nb_sum = np.zeros((n, 3), dtype=np.float64)
            np.add.at(nb_sum, e_u, disp64[e_v])
            np.add.at(nb_sum, e_v, disp64[e_u])
            nb_avg = nb_sum * i_deg_e
            vert_dev = np.where(h_nbr_e, np.linalg.norm(disp64 - nb_avg, axis=1), 0.0)
            sp_m = h_nbr_e & (
                ((vert_dev >= 3.0) & (bad_cnt >= 2))
                | ((vert_dev >= 2.5) & (max_r >= 6.0) & (max_l1 >= 2.5))
            )
            edge_ext = np.where(bad, l1 - l0_e, 0.0)
            worst_e = float(edge_ext.max()) if np.any(bad) else 0.0
            return sp_m, vert_dev, nb_avg.astype(np.float32), edge_ext, worst_e

        def _measure_distortion(posed_arr):
            disp64 = np.asarray(posed_arr, dtype=np.float64)
            cur64 = rest64 + disp64
            sp_topo_m, vdev_topo, nb_topo, ext_topo, worst_e_topo = _measure_edge_spikes(
                disp64, cur64, eu, ev, l0, den_topo, has_nbr, inv_deg,
            )
            if not has_tris:
                return {
                    "sp_topo_m": sp_topo_m,
                    "sp_tri_m": sp_topo_m,
                    "sp_topo_cnt": int(np.count_nonzero(sp_topo_m)),
                    "sp_tri_cnt": int(np.count_nonzero(sp_topo_m)),
                    "crush_m": np.zeros(0, dtype=bool),
                    "crush_cnt": 0,
                    "fold_m": np.zeros(0, dtype=bool),
                    "fold_cnt": 0,
                    "edge_ext": ext_topo,
                    "worst_edge": worst_e_topo,
                    "max_sp_dev": float(vdev_topo[sp_topo_m].max()) if np.any(sp_topo_m) else 0.0,
                    "vert_dev": vdev_topo.astype(np.float32),
                    "nb_avg": nb_topo,
                }

            sp_tri_m, vdev_tri, nb_tri, ext_tri, worst_e_tri = _measure_edge_spikes(
                disp64, cur64, tri_eu, tri_ev, l0_tri, den_tri, has_nbr_tri, inv_deg_tri,
            )
            e1_1 = cur64[tris_arr[:, 1]] - cur64[tris_arr[:, 0]]
            e2_1 = cur64[tris_arr[:, 2]] - cur64[tris_arr[:, 0]]
            a1 = np.maximum(np.linalg.norm(e1_1, axis=1), 1e-9)
            u1 = e1_1 / a1[:, None]
            b1 = np.einsum("ij,ij->i", e2_1, u1)
            c1 = np.linalg.norm(e2_1 - b1[:, None] * u1, axis=1)
            f00 = a1 / a0
            f01 = (b1 - f00 * b0) / c0
            f11 = c1 / c0
            s1 = f00 * f00 + f01 * f01 + f11 * f11
            s2 = np.sqrt((f00 * f00 + f01 * f01 - f11 * f11) ** 2 + 4.0 * (f01 * f11) ** 2)
            s_min = np.sqrt(np.maximum((s1 - s2) * 0.5, 0.0))
            crush_m = ok_tri & (s_min < 0.2)

            cross1 = np.cross(e1_1, e2_1)
            norm1 = np.linalg.norm(cross1, axis=1)
            valid_t = ok_tri & ((0.5 * norm1) > 1e-4)
            fn1 = np.divide(cross1, norm1[:, None], out=np.zeros_like(cross1), where=norm1[:, None] > 1e-12)
            tri_dev = np.max(vdev_tri[tris_arr], axis=1)
            m_tris = len(tris_arr)
            fold_m = np.zeros(m_tris, dtype=bool)
            has_kink = np.zeros(m_tris, dtype=bool)
            if len(ta) > 0:
                valid_e = valid_t[ta] & valid_t[tb]
                if np.any(valid_e):
                    ta_v, tb_v = ta[valid_e], tb[valid_e]
                    d1 = np.clip(np.einsum("ij,ij->i", fn1[ta_v], fn1[tb_v]), -1.0, 1.0)
                    edge_dev = np.maximum(tri_dev[ta_v], tri_dev[tb_v])
                    new_crease = smooth_pair[valid_e] & (edge_dev >= 0.75) & (d1 < -0.1736)
                    if np.any(new_crease):
                        fold_m[ta_v[new_crease]] = True
                        fold_m[tb_v[new_crease]] = True
                    kink = d1 < 0.0
                    if np.any(kink):
                        has_kink[ta_v[kink]] = True
                        has_kink[tb_v[kink]] = True
            flip_rest = np.einsum("ij,ij->i", fn0, fn1) < -0.1736
            fold_m |= (valid_t & (tri_dev >= 0.75) & flip_rest & has_kink)

            use_tri_nb = sp_tri_m & has_nbr_tri
            nb_use = np.where(use_tri_nb[:, None], nb_tri, nb_topo)
            vdev_use = np.where(use_tri_nb, vdev_tri, vdev_topo).astype(np.float32)
            comb_m = sp_topo_m | sp_tri_m
            vdev_comb = np.maximum(vdev_tri, vdev_topo)
            return {
                "sp_topo_m": sp_topo_m,
                "sp_tri_m": sp_tri_m,
                "sp_topo_cnt": int(np.count_nonzero(sp_topo_m)),
                "sp_tri_cnt": int(np.count_nonzero(sp_tri_m)),
                "crush_m": crush_m,
                "crush_cnt": int(np.count_nonzero(crush_m)),
                "fold_m": fold_m,
                "fold_cnt": int(np.count_nonzero(fold_m)),
                "edge_ext": ext_tri,
                "worst_edge": worst_e_tri,
                "max_sp_dev": float(vdev_comb[comb_m].max()) if np.any(comb_m) else 0.0,
                "vert_dev": vdev_use,
                "nb_avg": nb_use,
            }

        def _measure_clip():
            st = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            pu, cnt = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding,
                body_surf, armor_verts + st, max_push=12.0, max_step=4.0,
                num_iters=1, full_edge_sampling=True,
            )
            return pu, int(cnt)

        base_worst_edge = None
        base_c_lim = 2
        base_w_lim = 0.20

        for _ in range(iters):
            posed = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            cur = armor_verts + posed
            dist_prev = _measure_distortion(posed)
            if base_worst_edge is None:
                base_worst_edge = dist_prev["worst_edge"]

            spike_mask = (dist_prev["sp_topo_m"] | dist_prev["sp_tri_m"]) & (~excluded)
            if knot_mask is not None:
                spike_mask &= (~knot_mask)
            if not np.any(spike_mask):
                break

            nb_avg = dist_prev["nb_avg"]
            vert_dev = dist_prev["vert_dev"]
            sp_idx = np.where(spike_mask)[0]
            sd_p = self._query_body_signed_dist_pts(cur[sp_idx], body_surf)
            sd_nb = self._query_body_signed_dist_pts(armor_verts[sp_idx] + nb_avg[sp_idx], body_surf)
            out_pull = (sd_p > min_clear) & (sd_p > sd_nb + 0.50)
            in_pull = (sd_p < min_clear) & (sd_nb > sd_p + 0.50)
            tan_pull = (vert_dev[sp_idx] >= 2.5) & (sd_nb >= min_clear)
            frac = np.where(
                in_pull | tan_pull, 1.0,
                np.where(
                    ~out_pull, 0.0,
                    np.where(sd_nb >= min_clear, 1.0, np.clip((sd_p - min_clear) / np.maximum(sd_p - sd_nb, 1e-4), 0.0, 1.0)),
                ),
            )
            if not np.any(frac > 1e-4):
                break

            spike_vec = posed - nb_avg
            spike_dir = normalize_rows(spike_vec)
            need = np.zeros_like(posed)
            need[sp_idx] = 0.8 * frac[:, None] * (nb_avg[sp_idx] - posed[sp_idx])

            scores = []
            for s in eligible:
                w = float(pose_weights[s])
                if abs(w) < 1e-5:
                    scores.append(np.zeros(n, dtype=np.float32))
                    continue
                wd = w * shape_deltas_dict[s]
                nb_k = np.zeros_like(wd)
                np.add.at(nb_k, eu, wd[ev])
                np.add.at(nb_k, ev, wd[eu])
                proj_k = np.einsum("ij,ij->i", wd - nb_k * inv_deg.astype(np.float32), spike_dir)
                scores.append(np.where(proj_k > 0.25, proj_k, 0.0).astype(np.float32))

            smat = np.column_stack(scores)
            ssum = smat.sum(axis=1)
            keep_sp = (np.linalg.norm(need[sp_idx], axis=1) > 1e-4) & (ssum[sp_idx] > 1e-4)
            if not np.any(keep_sp):
                break

            hs = sp_idx[keep_sp]
            sd_p_hs = sd_p[keep_sp]
            denom_hs = np.maximum(ssum[hs], vert_dev[hs])
            actual_move = need[hs] * (ssum[hs] / denom_hs)[:, None]

            for step_try in range(3):
                sd_after = self._query_body_signed_dist_pts(cur[hs] + actual_move, body_surf)
                bad_move = np.where(sd_p_hs >= min_clear, sd_after < min_clear, sd_after <= sd_p_hs + 0.02)
                if not np.any(bad_move):
                    break
                need[hs[bad_move]] *= (0.5 if step_try < 2 else 0.0)
                actual_move = need[hs] * (ssum[hs] / denom_hs)[:, None]

            hs_ok = hs[np.linalg.norm(need[hs], axis=1) > 1e-4]
            if len(hs_ok) == 0:
                break

            def _apply_hs(target_hs):
                mods = set()
                denom_t = np.maximum(ssum[target_hs], vert_dev[target_hs])
                for k, s in enumerate(eligible):
                    w = float(pose_weights[s])
                    if abs(w) < 1e-5:
                        continue
                    add = np.zeros_like(posed)
                    add[target_hs] = (need[target_hs] * (smat[target_hs, k] / denom_t / w)[:, None]).astype(np.float32)
                    if np.max(np.abs(add)) > 1e-5:
                        d_new = shape_deltas_dict[s] + add
                        shape_deltas_dict[s] = sync_seam_deltas(rigidify_deltas(d_new, topo, binding=binding), topo)
                        mods.add(s)
                return mods

            if can_clip_guard:
                if clip_state is None:
                    clip_state = _measure_clip()
                    base_pu, base_c = clip_state
                    base_w = float(np.linalg.norm(base_pu, axis=1).max()) if len(base_pu) else 0.0
                    base_c_lim = base_c + 2
                    base_w_lim = base_w + 0.20
                pu_prev, c_prev = clip_state
                mag_prev = np.linalg.norm(pu_prev, axis=1)
                w_prev = float(mag_prev.max()) if len(mag_prev) else 0.0
                c_lim = min(c_prev + 2, base_c_lim)
                w_lim = min(w_prev + 0.20, base_w_lim)

            saved = {s: shape_deltas_dict[s].copy() for s in eligible}
            hs_cur = hs_ok
            step_ok = False
            step_mods = set()
            pu_new = c_new = None
            edge_cap = max(dist_prev["worst_edge"], base_worst_edge) + 0.25

            for _guard_try in range(4):
                step_mods = _apply_hs(hs_cur)
                if not step_mods:
                    break
                posed_new = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
                dist_new = _measure_distortion(posed_new)

                new_sp_tri = dist_new["sp_tri_m"] & (~dist_prev["sp_tri_m"])
                new_sp_topo = dist_new["sp_topo_m"] & (~dist_prev["sp_topo_m"])
                sp_tri_reg = (dist_new["sp_tri_cnt"] > dist_prev["sp_tri_cnt"]) or np.any(new_sp_tri)
                sp_topo_reg = (dist_new["sp_topo_cnt"] > dist_prev["sp_topo_cnt"]) or np.any(new_sp_topo)

                new_crush = (
                    (dist_new["crush_m"] & (~dist_prev["crush_m"]))
                    if len(dist_new["crush_m"]) else np.zeros(0, dtype=bool)
                )
                crush_reg = (dist_new["crush_cnt"] > dist_prev["crush_cnt"]) or np.any(new_crush)

                new_fold = (
                    (dist_new["fold_m"] & (~dist_prev["fold_m"]))
                    if len(dist_new["fold_m"]) else np.zeros(0, dtype=bool)
                )
                fold_reg = (dist_new["fold_cnt"] > dist_prev["fold_cnt"]) or np.any(new_fold)

                edge_reg = (dist_new["worst_edge"] >= 5.5) and (dist_new["worst_edge"] > edge_cap)
                made_progress = (
                    (dist_new["sp_tri_cnt"] < dist_prev["sp_tri_cnt"])
                    or (dist_new["sp_topo_cnt"] < dist_prev["sp_topo_cnt"])
                    or (float(dist_new["vert_dev"][hs_cur].sum()) < float(dist_prev["vert_dev"][hs_cur].sum()) - 0.05)
                    or (dist_new["worst_edge"] < dist_prev["worst_edge"] - 0.05)
                )

                dist_ok = (not (sp_tri_reg or sp_topo_reg or crush_reg or fold_reg or edge_reg)) and made_progress
                clip_ok = True
                if dist_ok and can_clip_guard:
                    pu_new, c_new = _measure_clip()
                    mag_new = np.linalg.norm(pu_new, axis=1)
                    w_new = float(mag_new.max()) if len(mag_new) else 0.0
                    clip_ok = (c_new <= c_lim) and (w_new <= w_lim)

                if dist_ok and clip_ok:
                    step_ok = True
                    break

                if _guard_try >= 3:
                    break

                exclude_add = np.zeros(n, dtype=bool)
                if sp_tri_reg or sp_topo_reg:
                    new_sp = new_sp_tri | new_sp_topo
                    if np.any(new_sp):
                        exclude_add |= adjusted_ring(new_sp, topo, hops=1)
                if crush_reg and has_tris and np.any(new_crush):
                    exclude_add[tris_arr[new_crush].ravel()] = True
                if fold_reg and has_tris and np.any(new_fold):
                    exclude_add[tris_arr[new_fold].ravel()] = True
                if edge_reg:
                    e_u, e_v = (tri_eu, tri_ev) if has_tris else (eu, ev)
                    bad_ext = dist_new["edge_ext"] > edge_cap
                    if np.any(bad_ext):
                        bad_ev_m = np.zeros(n, dtype=bool)
                        bad_ev_m[e_u[bad_ext]] = True
                        bad_ev_m[e_v[bad_ext]] = True
                        exclude_add |= adjusted_ring(bad_ev_m, topo, hops=1)
                if dist_ok and (not clip_ok):
                    regressed_v = (
                        (mag_new > np.maximum(mag_prev + 0.18, 0.35))
                        | ((mag_prev <= 1e-4) & (mag_new > 0.20))
                    )
                    if not np.any(regressed_v):
                        regressed_v = mag_new > mag_prev + 0.05
                    if not np.any(regressed_v):
                        regressed_v = mag_new > mag_prev + 1e-4
                    if np.any(regressed_v):
                        exclude_add |= adjusted_ring(regressed_v, topo, hops=1)
                    else:
                        exclude_add[:] = True

                _mark_seam_groups(exclude_add)
                excluded |= exclude_add
                hs_next = hs_ok[~excluded[hs_ok]]
                for s, prev_d in saved.items():
                    shape_deltas_dict[s] = prev_d.copy()
                if len(hs_next) == 0 or (len(hs_next) == len(hs_cur) and np.array_equal(hs_next, hs_cur)):
                    step_mods = set()
                    break
                hs_cur = hs_next

            if not step_ok:
                for s, prev_d in saved.items():
                    shape_deltas_dict[s] = prev_d
                break

            if can_clip_guard:
                clip_state = (pu_new, c_new)
            modified |= step_mods

        return modified

    def _compute_pushout_vector(
        self, armor_verts, armor_normals, armor_tris, topo,
        binding, body_surf, morphed_armor, max_push=12.0,
        max_step=4.0, num_iters=4, full_edge_sampling=True,
        allow_cleav_rescue=True, smooth_outliers=False,
    ):
        (
            morphed_body, morphed_body_normals, body_local_disp,
            _, _, _, _, _, _, _, swell_tree, wall_entry,
        ) = body_surf

        self._ensure_active_charms(topo, binding)
        total_push = np.zeros_like(armor_verts)
        self.last_pass_counts = (0, 0, 0, 0, 0)
        can_push = binding["can_push"]
        if not np.any(can_push):
            return total_push, 0

        bound_base_pt, valid_tris = binding["bound_base_pt"], binding["valid_tris"]
        armor_zones = binding["armor_zone"]
        req_clear = (binding["target_clearance"] if full_edge_sampling else binding["single_clearance"]).copy()
        if full_edge_sampling:
            in_cleavage = (np.abs(bound_base_pt[:, 0]) < 2.2) & (bound_base_pt[:, 2] >= self.ref.chest_z_min - 2.0) & (bound_base_pt[:, 2] <= self.ref.chest_z_max)
            req_clear[in_cleavage] = np.minimum(req_clear[in_cleavage], 0.08)

        bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body[binding["tri_vert_idx"]])
        bound_norms = normalize_rows(np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body_normals[binding["tri_vert_idx"]]))
        rest_bound_norms = binding["bound_rest_norm"]
        norm_inverted = (
            (np.einsum("ij,ij->i", bound_norms, rest_bound_norms) < 0.20)
            | (((rest_bound_norms @ self.ref.fwd_dir) > 0.20) & ((bound_norms @ self.ref.fwd_dir) < -0.20))
        )
        if np.any(norm_inverted):
            bound_norms[norm_inverted] = rest_bound_norms[norm_inverted]

        bound_disp = np.linalg.norm(bound_pts - bound_base_pt, axis=1)
        local_disp = np.maximum(bound_disp, np.einsum("nk,nk->n", binding["weights"], body_local_disp[binding["indices"]]))
        swelling_large = local_disp >= 2.2
        disp_thresh = 0.02 if full_edge_sampling else 0.10
        active_region = (local_disp > disp_thresh) | (np.linalg.norm(morphed_armor - armor_verts, axis=1) > disp_thresh)
        if full_edge_sampling:
            v_can_push = can_push.copy()
            near_swollen = np.zeros(len(armor_verts), dtype=bool)
            cand_static = can_push & (~active_region)
            if swell_tree is not None and np.any(cand_static):
                cs_idx = np.where(cand_static)[0]
                sd, _ = kdtree_query(swell_tree, morphed_armor[cs_idx], k=1)
                near_swollen[cs_idx[sd < 6.0]] = True
            v_can_push &= (active_region | near_swollen)
        else:
            non_swell_ok = (binding["max_dot"] > 0.15) & (binding["base_dist"] < 2.5)
            swell_reach_ok = (binding["base_dist"] < 3.5) | (local_disp > binding["base_dist"] - 0.25)
            v_can_push = can_push & ((swelling_large & swell_reach_ok) | non_swell_ok) & active_region

        knot_mask = self._get_cleav_knot_mask(armor_verts, topo)
        if knot_mask is not None and np.any(knot_mask):
            v_can_push &= (~knot_mask)
            if full_edge_sampling:
                req_clear[knot_mask] = np.maximum(req_clear[knot_mask], 0.45)
        ribbon_mask = self._get_cleav_ribbon_mask(armor_verts, topo)
        if ribbon_mask is not None and np.any(ribbon_mask):
            v_can_push &= (~ribbon_mask)

        if not np.any(v_can_push) and (knot_mask is None or not np.any(knot_mask)) and (ribbon_mask is None or not np.any(ribbon_mask)):
            return total_push, 0
        p_idx = np.where(v_can_push)[0]

        v_max_euclid = np.where(swelling_large, np.minimum(18.0, local_disp + 2.5), 2.5).astype(np.float32)
        v_inward_cos = np.where(swelling_large, 0.45, 0.65).astype(np.float32)
        on_back = armor_verts[:, 1] < 0.0
        v_min_bdot = np.where(swelling_large, np.where(on_back, 0.05, -0.05), 0.20).astype(np.float32) if full_edge_sampling else np.full(len(armor_verts), 0.20, dtype=np.float32)
        if not full_edge_sampling:
            v_max_euclid = np.minimum(v_max_euclid, 3.2)

        min_dot = 0.30 if full_edge_sampling else 0.35
        swell_tris = np.zeros((0, 3), dtype=np.int32)
        coarse_swell_mask = np.zeros(0, dtype=bool)
        if full_edge_sampling and len(valid_tris) > 0:
            active_tris = valid_tris[np.all(v_can_push[valid_tris], axis=1)]
            if len(active_tris) > 0:
                e01 = np.linalg.norm(armor_verts[active_tris[:, 1]] - armor_verts[active_tris[:, 0]], axis=1)
                e12 = np.linalg.norm(armor_verts[active_tris[:, 2]] - armor_verts[active_tris[:, 1]], axis=1)
                e20 = np.linalg.norm(armor_verts[active_tris[:, 0]] - armor_verts[active_tris[:, 2]], axis=1)
                max_e = np.maximum(e01, np.maximum(e12, e20))
                bn0 = bound_norms[active_tris[:, 0]]
                bn1 = bound_norms[active_tris[:, 1]]
                bn2 = bound_norms[active_tris[:, 2]]
                t_bn = normalize_rows(bn0 + bn1 + bn2)
                min_bn_dot = np.minimum(
                    np.einsum("ij,ij->i", bn0, t_bn),
                    np.minimum(np.einsum("ij,ij->i", bn1, t_bn), np.einsum("ij,ij->i", bn2, t_bn)),
                )
                non_chord = (max_e <= 3.0) | ((max_e <= 7.0) & (min_bn_dot >= 0.45)) | ((max_e <= 8.5) & (min_bn_dot >= 0.55))
                sel = non_chord & np.any(swelling_large[active_tris], axis=1)
                swell_tris = active_tris[sel]
                coarse_swell_mask = max_e[sel] > 3.0
                
        in_cleav_box = (
            (np.abs(bound_base_pt[:, 0]) < 3.5)
            & (bound_base_pt[:, 2] >= self.ref.chest_z_min - 2.0)
            & (bound_base_pt[:, 2] <= self.ref.chest_z_max + 2.0)
            & (bound_base_pt[:, 1] >= 1.5)
        )

        follow_couples = self._get_tube_couples(armor_verts, topo, binding, armor_normals=armor_normals)
        tube_couples = None
        if follow_couples is not None:
            keep_f = active_region[follow_couples[0]] | active_region[follow_couples[1]]
            if knot_mask is not None:
                keep_f &= (~knot_mask[follow_couples[0]]) & (~knot_mask[follow_couples[1]])
            follow_couples = (follow_couples[0][keep_f], follow_couples[1][keep_f]) if np.any(keep_f) else None
            if follow_couples is not None:
                keep_t = ~in_cleav_box[follow_couples[0]]
                tube_couples = (follow_couples[0][keep_t], follow_couples[1][keep_t]) if np.any(keep_t) else None

        adjusted_mask = np.zeros(len(armor_verts), dtype=bool)
        curr_armor = morphed_armor.copy()
        cnt_a = cnt_b = cnt_t = cnt_c = cnt_d = 0

        for it in range(num_iters):
            iter_push = np.zeros_like(armor_verts)
            is_final = (it == num_iters - 1) and (num_iters > 1)
            step_cap = 0.35 if is_final else max_step
            iter_min_dot = 0.38 if is_final else min_dot
            iter_icos = np.maximum(v_inward_cos, 0.62) if is_final else v_inward_cos

            # Pass A: Morphed bound-normal displacement
            bound_signed = np.einsum("ij,ij->i", curr_armor - bound_pts, bound_norms)
            fwd_signed = np.einsum("ij,j->i", curr_armor - bound_pts, self.ref.fwd_dir)
            no_cleav_cross = ~(
                in_cleav_box
                & (
                    ((bound_base_pt[:, 0] > 0.3) & (bound_norms[:, 0] < -0.35))
                    | ((bound_base_pt[:, 0] < -0.3) & (bound_norms[:, 0] > 0.35))
                )
            )
            cleav_guard = ((~in_cleav_box) | (fwd_signed <= 0.05)) & no_cleav_cross
            buried = v_can_push & (local_disp > 0.05) & (bound_signed < req_clear) & cleav_guard
            if np.any(buried):
                idx = np.where(buried)[0]
                cnt_a += len(idx)
                step = np.clip(req_clear[idx] - bound_signed[idx], 0.0, step_cap if is_final else max_push)[:, None] * bound_norms[idx]
                iter_push[idx] += step
                curr_armor[idx] += step
                adjusted_mask[idx] = True

            # Pass B: Exact 3D point-to-triangle surface penetration
            if len(p_idx) > 0:
                curr_norms = compute_mesh_normals(curr_armor, armor_tris) if len(armor_tris) > 0 else armor_normals
                pen_mask, pen_depth, hit_norms = self._query_surface_penetration(
                    curr_armor[p_idx], curr_norms[p_idx], bound_base_pt[p_idx], bound_norms[p_idx],
                    req_clear[p_idx], v_max_euclid[p_idx], iter_icos[p_idx], body_surf,
                    query_zones=armor_zones[p_idx], min_dot=iter_min_dot, min_bound_dot=v_min_bdot[p_idx], k_col=(12 if full_edge_sampling else 6),
                )
                if np.any(pen_mask):
                    adj_idx = p_idx[pen_mask]
                    cnt_b += len(adj_idx)
                    step = np.clip(pen_depth[pen_mask], 0.0, step_cap)[:, None] * hit_norms[pen_mask]
                    iter_push[adj_idx] += step
                    curr_armor[adj_idx] += step
                    adjusted_mask[adj_idx] = True

            # Cohesive bow-knot forward clearance against exact morphed breast triangles
            if knot_mask is not None and np.any(knot_mask):
                k_idx = np.where(knot_mask)[0]
                k_fwd = np.broadcast_to(self.ref.fwd_dir, (len(k_idx), 3)).astype(np.float32)
                k_req = np.full(len(k_idx), 0.40 if full_edge_sampling else 0.16, dtype=np.float32)
                k_euclid = np.maximum(v_max_euclid[k_idx], 4.5)
                k_fwd_done = float(np.mean((total_push[k_idx] + iter_push[k_idx]) @ self.ref.fwd_dir))
                k_room = max(0.0, KNOT_MAX_FORWARD - k_fwd_done)
                k_pen, k_depth, _ = self._query_surface_penetration(
                    curr_armor[k_idx], k_fwd, bound_base_pt[k_idx], k_fwd,
                    k_req, k_euclid, iter_icos[k_idx], body_surf,
                    query_zones=armor_zones[k_idx], min_dot=0.02, min_bound_dot=-0.15, k_col=8, allow_cleav_pinch=True,
                )
                if np.any(k_pen):
                    k_step = min(step_cap, k_room, float(np.max(k_depth[k_pen])))
                    if k_step > 1e-4:
                        cnt_b += len(k_idx)
                        step_v = k_step * self.ref.fwd_dir
                        iter_push[k_idx] += step_v[None, :]
                        curr_armor[k_idx] += step_v[None, :]
                        adjusted_mask[k_idx] = True

            # Tubular underside guard
            if tube_couples is not None:
                c_in, c_out = tube_couples
                in_pen, in_depth, in_hnorms = self._query_surface_penetration(
                    curr_armor[c_in], bound_norms[c_in], bound_base_pt[c_in], bound_norms[c_in],
                    np.full(len(c_in), 0.03, dtype=np.float32),
                    v_max_euclid[c_in], iter_icos[c_in], body_surf,
                    query_zones=armor_zones[c_in], min_dot=0.10, min_bound_dot=-0.10, k_col=4,
                )
                if np.any(in_pen):
                    hit_in = c_in[in_pen]
                    hit_out = c_out[in_pen]
                    cnt_t += len(hit_in)
                    need_step = np.clip(in_depth[in_pen], 0.0, step_cap)[:, None] * in_hnorms[in_pen]
                    iter_push[hit_in] += need_step
                    curr_armor[hit_in] += need_step
                    adjusted_mask[hit_in] = True
                    out_cur_proj = np.einsum("ij,ij->i", iter_push[hit_out], in_hnorms[in_pen])
                    add_out = np.maximum(0.0, np.clip(in_depth[in_pen], 0.0, step_cap) - out_cur_proj)[:, None] * in_hnorms[in_pen]
                    if np.any(add_out):
                        iter_push[hit_out] += add_out
                        curr_armor[hit_out] += add_out
                        adjusted_mask[hit_out] = True

            # Pass C: Sub-triangle face sag sampling (adaptive refinement for 3.0 < max_edge <= 7.0)
            if full_edge_sampling and len(swell_tris) > 0:
                v0, v1, v2 = curr_armor[swell_tris[:, 0]], curr_armor[swell_tris[:, 1]], curr_armor[swell_tris[:, 2]]
                b0, b1, b2 = bound_base_pt[swell_tris[:, 0]], bound_base_pt[swell_tris[:, 1]], bound_base_pt[swell_tris[:, 2]]
                face_norms = normalize_rows(np.cross(v1 - v0, v2 - v0))
                tri_bn = normalize_rows(bound_norms[swell_tris[:, 0]] + bound_norms[swell_tris[:, 1]] + bound_norms[swell_tris[:, 2]])
                T = len(swell_tris)
                c_v, c_b = (v0 + v1 + v2) / 3.0, (b0 + b1 + b2) / 3.0
                sample_pts = np.vstack([c_v, 0.5 * (v0 + v1), 0.5 * (v1 + v2), 0.5 * (v2 + v0), 0.5 * (v0 + c_v), 0.5 * (v1 + c_v), 0.5 * (v2 + c_v)])
                sample_base = np.vstack([c_b, 0.5 * (b0 + b1), 0.5 * (b1 + b2), 0.5 * (b2 + b0), 0.5 * (b0 + c_b), 0.5 * (b1 + c_b), 0.5 * (b2 + c_b)])
                tri_req_clear = np.minimum(np.min(req_clear[swell_tris], axis=1), 0.44).astype(np.float32)
                tri_euclid = np.max(v_max_euclid[swell_tris], axis=1)
                tri_icos = np.max(iter_icos[swell_tris], axis=1)
                tri_zones = armor_zones[swell_tris[:, 0]]
                tri_bdot = np.min(v_min_bdot[swell_tris], axis=1)
                pass_min_dot = max(iter_min_dot, 0.35)

                s_pen, s_depth, s_hit_norms = self._query_surface_penetration(
                    sample_pts, np.tile(face_norms, (7, 1)), sample_base, np.tile(tri_bn, (7, 1)),
                    np.tile(tri_req_clear, 7), np.tile(tri_euclid, 7),
                    np.tile(tri_icos, 7), body_surf,
                    query_zones=np.tile(tri_zones, 7),
                    min_dot=pass_min_dot,
                    min_bound_dot=np.tile(tri_bdot, 7), k_col=4,
                )

                c_pen = np.zeros(0, dtype=bool)
                c_tris = np.zeros((0, 3), dtype=np.int32)
                if np.any(coarse_swell_mask):
                    c_tris = swell_tris[coarse_swell_mask]
                    C = len(c_tris)
                    cv0, cv1, cv2 = v0[coarse_swell_mask], v1[coarse_swell_mask], v2[coarse_swell_mask]
                    cb0, cb1, cb2 = b0[coarse_swell_mask], b1[coarse_swell_mask], b2[coarse_swell_mask]
                    c_pts = np.vstack([
                        0.75 * cv0 + 0.25 * cv1, 0.25 * cv0 + 0.75 * cv1,
                        0.75 * cv1 + 0.25 * cv2, 0.25 * cv1 + 0.75 * cv2,
                        0.75 * cv2 + 0.25 * cv0, 0.25 * cv2 + 0.75 * cv0,
                        0.50 * cv0 + 0.25 * cv1 + 0.25 * cv2,
                        0.25 * cv0 + 0.50 * cv1 + 0.25 * cv2,
                        0.25 * cv0 + 0.25 * cv1 + 0.50 * cv2,
                    ])
                    c_base = np.vstack([
                        0.75 * cb0 + 0.25 * cb1, 0.25 * cb0 + 0.75 * cb1,
                        0.75 * cb1 + 0.25 * cb2, 0.25 * cb1 + 0.75 * cb2,
                        0.75 * cb2 + 0.25 * cb0, 0.25 * cb2 + 0.75 * cb0,
                        0.50 * cb0 + 0.25 * cb1 + 0.25 * cb2,
                        0.25 * cb0 + 0.50 * cb1 + 0.25 * cb2,
                        0.25 * cb0 + 0.25 * cb1 + 0.50 * cb2,
                    ])
                    c_pen, c_depth, c_hit_norms = self._query_surface_penetration(
                        c_pts, np.tile(face_norms[coarse_swell_mask], (9, 1)),
                        c_base, np.tile(tri_bn[coarse_swell_mask], (9, 1)),
                        np.tile(tri_req_clear[coarse_swell_mask], 9),
                        np.tile(tri_euclid[coarse_swell_mask], 9),
                        np.tile(tri_icos[coarse_swell_mask], 9), body_surf,
                        query_zones=np.tile(tri_zones[coarse_swell_mask], 9),
                        min_dot=pass_min_dot,
                        min_bound_dot=np.tile(tri_bdot[coarse_swell_mask], 9), k_col=4,
                    )

                if np.any(s_pen) or np.any(c_pen):
                    n_v = len(armor_verts)
                    push_sum = np.zeros((n_v, 3), dtype=np.float64)
                    push_cnt = np.zeros(n_v, dtype=np.float64)
                    if np.any(s_pen):
                        s_vecs = (np.clip(s_depth, 0.0, min(2.5, step_cap))[:, None] * s_hit_norms).astype(np.float64)
                        for blk, cols in ((0, (0, 1, 2)), (1, (0, 1)), (2, (1, 2)), (3, (2, 0)), (4, (0, 1, 2)), (5, (0, 1, 2)), (6, (0, 1, 2))):
                            sl = slice(blk * T, (blk + 1) * T)
                            m_blk = s_pen[sl]
                            if np.any(m_blk):
                                tris_hit = swell_tris[m_blk]
                                vecs_hit = s_vecs[sl][m_blk]
                                hn_hit = s_hit_norms[sl][m_blk]
                                is_coarse_blk = coarse_swell_mask[m_blk]
                                for c in cols:
                                    idx_c = tris_hit[:, c]
                                    ok_c = (~is_coarse_blk) | (np.einsum("ij,ij->i", hn_hit, bound_norms[idx_c]) > 0.20)
                                    if np.any(ok_c):
                                        idx_ok = idx_c[ok_c]
                                        vh_ok = vecs_hit[ok_c]
                                        push_cnt += np.bincount(idx_ok, minlength=n_v)
                                        for ax in range(3):
                                            push_sum[:, ax] += np.bincount(idx_ok, weights=vh_ok[:, ax], minlength=n_v)
                    if np.any(c_pen):
                        c_vecs = (np.clip(c_depth, 0.0, min(2.5, step_cap))[:, None] * c_hit_norms).astype(np.float64)
                        c_map = (
                            ((0, 0.75), (1, 0.25)), ((0, 0.25), (1, 0.75)),
                            ((1, 0.75), (2, 0.25)), ((1, 0.25), (2, 0.75)),
                            ((2, 0.75), (0, 0.25)), ((2, 0.25), (0, 0.75)),
                            ((0, 0.50), (1, 0.25), (2, 0.25)),
                            ((0, 0.25), (1, 0.50), (2, 0.25)),
                            ((0, 0.25), (1, 0.25), (2, 0.50)),
                        )
                        for blk, cw in enumerate(c_map):
                            sl = slice(blk * C, (blk + 1) * C)
                            m_blk = c_pen[sl]
                            if np.any(m_blk):
                                tris_hit = c_tris[m_blk]
                                vecs_hit = c_vecs[sl][m_blk]
                                hn_hit = c_hit_norms[sl][m_blk]
                                for c, wt in cw:
                                    idx_c = tris_hit[:, c]
                                    ok_c = np.einsum("ij,ij->i", hn_hit, bound_norms[idx_c]) > 0.20
                                    if np.any(ok_c):
                                        idx_ok = idx_c[ok_c]
                                        vh_ok = vecs_hit[ok_c]
                                        push_cnt += wt * np.bincount(idx_ok, minlength=n_v)
                                        for ax in range(3):
                                            push_sum[:, ax] += wt * np.bincount(idx_ok, weights=vh_ok[:, ax], minlength=n_v)
                    touched = np.where(push_cnt > 0)[0]
                    if len(touched) > 0:
                        cnt_c += len(touched)
                        avg_sag = (push_sum[touched] / push_cnt[touched, None]).astype(np.float32)
                        iter_push[touched] += avg_sag
                        curr_armor[touched] += avg_sag
                        adjusted_mask[touched] = True

            # Pass D: STRICT Bilateral canyon pinch only
            if wall_entry is not None and not is_final and allow_cleav_rescue:
                wall_pts, wall_tree = wall_entry
                mid_cand = (
                    v_can_push
                    & (bound_base_pt[:, 1] >= 1.5)
                    & (curr_armor[:, 1] >= 1.5)
                    & ((rest_bound_norms @ self.ref.fwd_dir) > -0.10)
                    & (np.abs(curr_armor[:, 0]) < 1.8)
                    & (curr_armor[:, 2] >= self.ref.chest_z_min)
                    & (curr_armor[:, 2] <= self.ref.chest_z_max)
                )
                if np.any(mid_cand):
                    mid_idx = np.where(mid_cand)[0]
                    kw = min(16, len(wall_pts))
                    wd, wi = wall_tree.query(curr_armor[mid_idx][:, [0, 2]], k=kw, workers=1)
                    if kw == 1:
                        wd, wi = wd[:, None], wi[:, None]
                    p_x = curr_armor[mid_idx, 0:1]
                    p_fwd = (curr_armor[mid_idx] @ self.ref.fwd_dir)[:, None]
                    w_x = wall_pts[wi, 0]
                    w_fwd = wall_pts[wi] @ self.ref.fwd_dir
                    in_r = wd < 0.65
                    l_in = in_r & (w_x < p_x - 0.05) & (w_fwd > p_fwd + 0.10)
                    r_in = in_r & (w_x > p_x + 0.05) & (w_fwd > p_fwd + 0.10)
                    pinched = np.any(l_in, axis=1) & np.any(r_in, axis=1)
                    if np.any(pinched):
                        max_l = np.max(np.where(l_in, w_fwd, -1e9), axis=1)
                        max_r = np.max(np.where(r_in, w_fwd, -1e9), axis=1)
                        pinch_fwd = np.minimum(max_l, max_r)
                        p_depth = (pinch_fwd + req_clear[mid_idx]) - p_fwd[:, 0]
                        need_p = pinched & (p_depth > 0.05)
                        if np.any(need_p):
                            p_o = mid_idx[need_p]
                            cnt_d += len(p_o)
                            p_step = np.clip(p_depth[need_p], 0.0, step_cap)[:, None] * self.ref.fwd_dir[None, :]
                            iter_push[p_o] += p_step
                            curr_armor[p_o] += p_step
                            adjusted_mask[p_o] = True

            # Forward-only rescue for front-cleavage / underboob clothing buried in breast tissue
            if not is_final and allow_cleav_rescue:
                fc_base = (v_can_push | ribbon_mask) if ribbon_mask is not None else v_can_push
                fc_cand = (
                    fc_base
                    & (bound_base_pt[:, 1] >= 1.5)
                    & (curr_armor[:, 1] >= 1.5)
                    & ((rest_bound_norms @ self.ref.fwd_dir) > -0.15)
                    & ((np.abs(bound_base_pt[:, 0]) < 3.2) | (ribbon_mask if ribbon_mask is not None else False))
                    & (curr_armor[:, 2] >= self.ref.chest_z_min - 3.0)
                    & (curr_armor[:, 2] <= self.ref.chest_z_max + 1.5)
                )
                if np.any(fc_cand):
                    fc_idx = np.where(fc_cand)[0]
                    fc_fwd = np.broadcast_to(self.ref.fwd_dir, (len(fc_idx), 3)).astype(np.float32)
                    fc_pen, fc_depth, _ = self._query_surface_penetration(
                        curr_armor[fc_idx], fc_fwd, bound_base_pt[fc_idx], fc_fwd,
                        np.full(len(fc_idx), 0.12, dtype=np.float32),
                        v_max_euclid[fc_idx], iter_icos[fc_idx], body_surf,
                        query_zones=armor_zones[fc_idx], min_dot=0.02, min_bound_dot=-0.15, k_col=8, allow_cleav_pinch=True,
                    )
                    if np.any(fc_pen):
                        fc_hit = fc_idx[fc_pen]
                        cnt_d += len(fc_hit)
                        fc_step = np.clip(fc_depth[fc_pen], 0.0, step_cap)[:, None] * self.ref.fwd_dir[None, :]
                        iter_push[fc_hit] += fc_step
                        curr_armor[fc_hit] += fc_step
                        adjusted_mask[fc_hit] = True

            # Cleavage crevice guard: smoothly taper lateral X push inside the cleavage corridor
            ax_c = np.abs(armor_verts[:, 0])
            az_c = armor_verts[:, 2]
            in_cleav_corridor = (
                (ax_c < 2.8)
                & (armor_verts[:, 1] >= 4.0)
                & (az_c >= 91.0)
                & (az_c <= self.ref.chest_z_max + 1.5)
            )
            if np.any(in_cleav_corridor):
                wx = np.clip((ax_c[in_cleav_corridor] - 2.0) / 0.8, 0.0, 1.0)
                wz_lo = np.clip((az_c[in_cleav_corridor] - 91.0) / 1.5, 0.0, 1.0)
                wz_hi = np.clip((self.ref.chest_z_max + 1.5 - az_c[in_cleav_corridor]) / 1.5, 0.0, 1.0)
                x_keep = 1.0 - (1.0 - wx) * wz_lo * wz_hi
                iter_push[in_cleav_corridor, 0] *= x_keep

            total_push += iter_push
            if np.max(np.abs(iter_push)) < 1e-4:
                break

            if not is_final and num_iters > 1 and topo is not None and np.any(adjusted_mask):
                smooth_adj = adjusted_mask & (~knot_mask) if knot_mask is not None else adjusted_mask
                if np.any(smooth_adj):
                    pinned = total_push[smooth_adj].copy()
                    ring = adjusted_ring(smooth_adj, topo, hops=STRESS_SMOOTH_HOPS, verts=armor_verts, max_edge_len=3.0)
                    if knot_mask is not None:
                        ring &= (~knot_mask)
                    smoothed = smooth_deltas_cohesive(total_push, topo, mask=ring, iterations=STRESS_SMOOTH_ITERS, factor=STRESS_SMOOTH_FACTOR)
                    p_dirs = normalize_rows(pinned)
                    old_mag = np.linalg.norm(pinned, axis=1)
                    new_proj = np.einsum("ij,ij->i", smoothed[smooth_adj], p_dirs)
                    restore = new_proj < old_mag
                    if topo.get("adj_norm") is not None:
                        has_nbr = topo["deg"][smooth_adj] > 0
                        nb_mean = (topo["adj_norm"] @ total_push)[smooth_adj]
                        dev = np.linalg.norm(pinned - nb_mean, axis=1)
                        nb_mag = np.linalg.norm(nb_mean, axis=1)
                        avg_e = topo["avg_edge_len"][smooth_adj]
                        outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))
                        dir_thresh = np.maximum(3.00, 2.00 * avg_e)
                        is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))
                        restore &= (~is_outlier)
                    if np.any(restore):
                        a_idx = np.where(smooth_adj)[0][restore]
                        smoothed[a_idx] = pinned[restore]
                    total_push = sync_seam_push(rigidify_push(smoothed, topo, binding=binding), topo)
                    curr_armor = morphed_armor + total_push

        if smooth_outliers and topo is not None and topo.get("adj_norm") is not None and np.any(adjusted_mask):
            smooth_adj = adjusted_mask & (~knot_mask) if knot_mask is not None else adjusted_mask
            if np.any(smooth_adj):
                for _ in range(2):
                    cur_adj = total_push[smooth_adj]
                    has_nbr = topo["deg"][smooth_adj] > 0
                    nb_mean = (topo["adj_norm"] @ total_push)[smooth_adj]
                    dev = np.linalg.norm(cur_adj - nb_mean, axis=1)
                    old_mag = np.linalg.norm(cur_adj, axis=1)
                    nb_mag = np.linalg.norm(nb_mean, axis=1)
                    avg_e = topo["avg_edge_len"][smooth_adj]
                    outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))
                    dir_thresh = np.maximum(3.00, 2.00 * avg_e)
                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))
                    if not np.any(is_outlier):
                        break
                    out_idx = np.where(smooth_adj)[0][is_outlier]
                    total_push[out_idx] = 0.5 * total_push[out_idx] + 0.5 * nb_mean[is_outlier]

        if topo is not None and np.any(adjusted_mask):
            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)
            if knot_mask is not None:
                feather_ring &= (~knot_mask)
            if np.any(feather_ring):
                total_push = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)

        total_push = sync_seam_push(rigidify_push(total_push, topo, binding=binding), topo)
        if follow_couples is not None:
            c_in, c_out = follow_couples
            out_bigger = np.linalg.norm(total_push[c_out], axis=1) > np.linalg.norm(total_push[c_in], axis=1)
            if np.any(out_bigger):
                total_push[c_in[out_bigger]] = total_push[c_out[out_bigger]]
                total_push = sync_seam_push(total_push, topo)
        p_mags = np.linalg.norm(total_push, axis=1, keepdims=True)
        over = p_mags[:, 0] > max_push
        if np.any(over):
            total_push[over] *= (max_push / p_mags[over])
        self.last_pass_counts = (cnt_a, cnt_b, cnt_t, cnt_c, cnt_d)
        return total_push, int(np.sum(adjusted_mask))

    def conform_single_slider_delta(
        self, armor_verts, armor_normals, armor_tris, topo,
        binding, slider_name, existing_delta=None, is_body=False,
    ):
        ref_delta = self.ref.slider_deltas.get(slider_name)
        has_eval = slider_name in self.ref.body_eval_deltas
        body_surf = self._get_morph_body(slider_name, include_tri_tree=False) if has_eval else None
        is_inward, is_midline_pull = self._classify_ref_slider(ref_delta)
        clamp_mid = not (is_inward or is_midline_pull)

        if existing_delta is None:
            if binding is None:
                return ref_delta.copy() if ref_delta is not None else np.zeros_like(armor_verts)
            self._ensure_active_charms(topo, binding)
            morphed_body_norms = body_surf[1] if body_surf is not None else self.ref.base_normals
            base_delta = self._transport_binding_delta(binding, ref_delta, morphed_body_norms)
            for z_idx, alpha, seed_mask in binding["extremity_zones"]:
                rim_mean = np.mean(ref_delta[seed_mask], axis=0)
                base_delta[z_idx] = (1.0 - alpha[:, None]) * base_delta[z_idx] + alpha[:, None] * rim_mean
            if topo is not None and np.any(binding["is_floating"]):
                floating_moved = binding["is_floating"] & (np.linalg.norm(base_delta, axis=1) >= 1e-4)
                if np.any(floating_moved):
                    base_delta = smooth_deltas_cohesive(base_delta, topo, mask=floating_moved, iterations=2, factor=0.45)
            if not is_body and topo is not None:
                knot_m = self._get_cleav_knot_mask(armor_verts, topo)
                base_delta = self._smooth_delta_outliers(base_delta, topo, knot_mask=knot_m)
            max_push, max_step = 2.5, 1.5
        else:
            self._ensure_active_charms(topo, binding)
            if is_body or body_surf is None:
                return existing_delta
            if is_inward:
                out = self.solve_cleavage_bridge(
                    armor_verts, existing_delta, topo, binding=binding, apply_anchors=False,
                    slider_name=slider_name, clamp_midline=False, bridge_cleavage=False,
                )
                return sync_seam_deltas(out, topo)
            body_surf = self._get_morph_body(slider_name, include_tri_tree=True)
            push, _ = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding,
                body_surf, armor_verts + existing_delta,
                max_push=1.5, max_step=1.0, num_iters=1, full_edge_sampling=False,
                allow_cleav_rescue=not is_midline_pull,
            )
            out = existing_delta + rigidify_push(push, topo, binding=binding) if np.max(np.abs(push)) > 1e-4 else existing_delta
            out = self.solve_cleavage_bridge(
                armor_verts, out, topo, binding=binding, apply_anchors=False,
                slider_name=slider_name, clamp_midline=clamp_mid,
                bridge_cleavage=not (is_inward or is_midline_pull),
            )
            return sync_seam_deltas(out, topo)

        if is_body or np.max(np.abs(base_delta)) < 1e-5:
            if is_body:
                return base_delta
            out = base_delta
            if clamp_mid:
                wrap_m = self._get_wrap_mask(armor_verts, base_delta)
                bridge_m, _ = self._get_cleav_bridge_components(armor_verts, topo)
                exempt = np.zeros(len(armor_verts), dtype=bool)
                if bridge_m is not None:
                    exempt |= bridge_m
                out = self._clamp_chest_midline_crossing(armor_verts, base_delta, exempt_mask=exempt, wrap_mask=wrap_m)
            out = self._apply_charm_anchors(armor_verts, out, topo, binding)
            out = rigidify_deltas(out, topo, binding=binding)
            return sync_seam_deltas(out, topo)

        base_delta = self.solve_cleavage_bridge(
            armor_verts, base_delta, topo, binding=binding, apply_anchors=True,
            slider_name=slider_name, clamp_midline=clamp_mid,
            bridge_cleavage=not (is_inward or is_midline_pull),
        )

        if body_surf is not None and not is_inward:
            big_single = float(np.max(body_surf[2])) > 2.2
            body_surf = self._get_morph_body(slider_name, include_tri_tree=True)
            push, _ = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding,
                body_surf, armor_verts + base_delta,
                max_push=max_push, max_step=max_step,
                num_iters=(2 if big_single else 1), full_edge_sampling=big_single,
                allow_cleav_rescue=not is_midline_pull, smooth_outliers=big_single,
            )
            out = base_delta + push
            out = self.solve_cleavage_bridge(
                armor_verts, out, topo, binding=binding, apply_anchors=True,
                slider_name=slider_name, clamp_midline=clamp_mid,
                bridge_cleavage=not (is_inward or is_midline_pull),
            )
        else:
            out = base_delta

        return sync_seam_deltas(out, topo)

    def calibrate_stacked_stress_pose(
        self, armor_verts, armor_normals, armor_tris, topo, binding,
        shape_deltas_dict, pose_key, pose_weights, target_slider_names,
        min_weight=STRESS_TARGET_MIN_WEIGHT,
    ):
        self.last_modified_sliders = frozenset()
        self.last_final_check = None
        eligible = [
            s for s in target_slider_names
            if s in shape_deltas_dict and s in pose_weights and float(pose_weights[s]) >= min_weight and s in self.ref.slider_deltas
        ]
        if not eligible:
            return 0, 0

        knot_exempt = self._get_cleav_knot_mask(armor_verts, topo)
        bridge_exempt, _ = self._get_cleav_bridge_components(armor_verts, topo)
        wrap_exempt = self._get_wrap_mask(armor_verts, shape_deltas_dict)
        body_surf = self._get_stress_pose_body(pose_key, pose_weights)
        sv_cache = binding.setdefault("_svec_cache", {})
        s_vecs = []
        for s in eligible:
            if s not in sv_cache:
                d_v = interp_bound(binding, self.ref.slider_deltas[s]).astype(np.float32)
                d_v = smooth_deltas_cohesive(d_v, topo, iterations=6, factor=0.45)
                if ENABLE_CLOSED_CHARM_FIX:
                    d_v = rigidify_deltas(d_v, topo, binding=binding)
                sv_cache[s] = d_v
            s_vecs.append(sv_cache[s])

        w_arr = np.array([float(pose_weights[s]) for s in eligible], dtype=np.float32)
        breast_fb = [s for s in ("Breasts", "BreastsNewSH", "DoubleMelon", "BreastCenter", "BVoreL", "BVoreR") if s in eligible]
        belly_fb = [s for s in ("BigBelly", "Giant belly (coldsteelj)", "Vore prey belly") if s in eligible]
        back_fb = [s for s in ("BigTorso", "Back", "Hips", "ChubbyButt", "AppleCheeks") if s in eligible]
        br_w_sq = sum(float(pose_weights[s]) ** 2 for s in breast_fb)
        be_w_sq = sum(float(pose_weights[s]) ** 2 for s in belly_fb)
        bk_w_sq = sum(float(pose_weights[s]) ** 2 for s in back_fb)
        on_front_chest = (armor_verts[:, 1] >= -0.5) & (armor_verts[:, 2] >= self.ref.chest_z_min - 4.0)
        on_front_belly = (armor_verts[:, 1] >= -0.5) & (~on_front_chest)
        on_back = armor_verts[:, 1] < -0.5

        tube_couples = self._get_tube_couples(armor_verts, topo, binding, armor_normals=armor_normals)
        if tube_couples is not None and knot_exempt is not None:
            keep_tc = (~knot_exempt[tube_couples[0]]) & (~knot_exempt[tube_couples[1]])
            tube_couples = (tube_couples[0][keep_tc], tube_couples[1][keep_tc]) if np.any(keep_tc) else None

        total_moved, modified_sliders = 0, set()
        first_pass_push = None
        for _pass in range(2):
            armor_stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            residual_push, moved_count = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding,
                body_surf, armor_verts + armor_stack, max_push=12.0, max_step=4.0, num_iters=4, full_edge_sampling=True,
                smooth_outliers=True,
            )
            if _pass == 0:
                total_moved = moved_count
                first_pass_push = residual_push.copy()
            if np.max(np.abs(residual_push)) < 1e-3:
                break

            r_hat = normalize_rows(residual_push)
            align_cols = [np.maximum(0.0, np.einsum("ij,ij->i", s_vecs[k], r_hat)).astype(np.float32) for k in range(len(eligible))]
            a_mat = np.column_stack(align_cols)

            if topo is not None and topo.get("adj_norm") is not None:
                A = topo["adj_norm"]
                has_nbr = topo["deg"] > 0
                for _ in range(2):
                    a_mat[has_nbr] = 0.6 * a_mat[has_nbr] + 0.4 * (A @ a_mat)[has_nbr]

            denom = a_mat @ (w_arr * w_arr)
            active_mask = denom > 1e-4

            needs_fb = (~active_mask) & (np.linalg.norm(residual_push, axis=1) > 1e-4)
            has_needs_fb = np.any(needs_fb)
            for k, s_name in enumerate(eligible):
                w = float(w_arr[k])
                scale = np.zeros(len(armor_verts), dtype=np.float32)
                scale[active_mask] = (w * a_mat[active_mask, k]) / denom[active_mask]
                if has_needs_fb:
                    if s_name in breast_fb and br_w_sq > 1e-4:
                        m_fb = needs_fb & on_front_chest
                        scale[m_fb] = w / br_w_sq
                    if s_name in belly_fb and be_w_sq > 1e-4:
                        m_fb = needs_fb & on_front_belly
                        scale[m_fb] = w / be_w_sq
                    if s_name in back_fb and bk_w_sq > 1e-4:
                        m_fb = needs_fb & on_back
                        scale[m_fb] = w / bk_w_sq
                delta_add = residual_push * scale[:, None]
                if w < 0.50:
                    lim = max(2.5, 2.0 / max(w, 0.20))
                    delta_add = np.clip(delta_add, -lim, lim)
                if np.max(np.abs(delta_add)) > 1e-6:
                    if tube_couples is not None:
                        c_in, c_out = tube_couples
                        out_bigger = np.linalg.norm(delta_add[c_out], axis=1) > np.linalg.norm(delta_add[c_in], axis=1)
                        if np.any(out_bigger):
                            delta_add[c_in[out_bigger]] = delta_add[c_out[out_bigger]]
                    shape_deltas_dict[s_name] += delta_add
                    modified_sliders.add(s_name)

        front_chest = self._front_chest_mask(armor_verts, x_limit=4.5)
        if knot_exempt is not None:
            front_chest &= (~knot_exempt)
        if bridge_exempt is not None:
            front_chest &= (~bridge_exempt)
        if wrap_exempt is not None:
            front_chest &= (~wrap_exempt)

        if np.any(front_chest):
            armor_stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            x_stack = armor_verts[:, 0] + armor_stack[:, 0]
            center_cushion = 0.05
            left_x = front_chest & (armor_verts[:, 0] < -0.05) & (x_stack > center_cushion)
            right_x = front_chest & (armor_verts[:, 0] > 0.05) & (x_stack < -center_cushion)
            crossed = left_x | right_x
            if np.any(crossed):
                dx_fix = np.zeros(len(armor_verts), dtype=np.float32)
                dx_fix[left_x] = center_cushion - x_stack[left_x]
                dx_fix[right_x] = -center_cushion - x_stack[right_x]
                inward_sign = np.where(armor_verts[:, 0] < 0.0, 1.0, -1.0).astype(np.float32)
                contribs = [np.maximum(0.0, inward_sign * shape_deltas_dict[s][:, 0]) for s in eligible]
                denom_x = np.zeros(len(armor_verts), dtype=np.float32)
                for w, c in zip(w_arr, contribs):
                    denom_x += float(w) * c
                has_c = crossed & (denom_x > 1e-4)
                no_c = crossed & (denom_x <= 1e-4)
                w_sq_sum = float(np.sum(w_arr * w_arr))
                for k, s_name in enumerate(eligible):
                    w = float(w_arr[k])
                    add_x = np.zeros(len(armor_verts), dtype=np.float32)
                    add_x[has_c] = dx_fix[has_c] * (contribs[k][has_c] / denom_x[has_c])
                    if w_sq_sum > 1e-4:
                        add_x[no_c] = dx_fix[no_c] * (w / w_sq_sum)
                    if np.max(np.abs(add_x)) > 1e-6:
                        shape_deltas_dict[s_name][:, 0] += add_x
                        modified_sliders.add(s_name)

        for s_name in sorted(modified_sliders):
            d = self.solve_cleavage_bridge(
                armor_verts, shape_deltas_dict[s_name], topo,
                binding=binding, apply_anchors=True,
                slider_name=s_name, preserve_push=True,
            )
            if STRETCH_LIMIT_RATIO > 0 and topo is not None:
                d, _ = limit_delta_stretch(armor_verts, topo, d, STRETCH_LIMIT_RATIO, binding=binding)
            shape_deltas_dict[s_name] = sync_seam_deltas(d, topo)

        spike_mods = self._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas_dict,
            eligible, pose_weights, body_surf, min_clear=0.55, iters=5,
            armor_normals=armor_normals, armor_tris=armor_tris,
        )
        if spike_mods:
            modified_sliders |= spike_mods

        new_stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
        rem_push, remaining_clips = self._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding,
            body_surf, armor_verts + new_stack, max_push=12.0, max_step=4.0, num_iters=1, full_edge_sampling=True,
        )
        _rm = np.linalg.norm(rem_push, axis=1)
        self.last_modified_sliders = frozenset(modified_sliders)
        self.last_final_check = (int(remaining_clips), float(_rm.max()) if len(_rm) else 0.0)
        if DEBUG_CLIP_DIAG and remaining_clips > 50:
            rem_mags = np.linalg.norm(rem_push, axis=1)
            v_w = int(np.argmax(rem_mags))
            worst_rem = float(rem_mags[v_w])
            if worst_rem >= 3.0:
                ca, cb, ct, cc, cd = self.last_pass_counts
                p0_mag = float(np.linalg.norm(first_pass_push[v_w])) if first_pass_push is not None else 0.0
                is_ch = any(v_w in c for c in (binding.get("active_charms") or []))
                is_sm = bool(topo and topo["seam_flat_idx"] is not None and v_w in topo["seam_flat_idx"])
                print(
                    f"    [dbg] {pose_key}: verts={len(armor_verts)} elig={len(eligible)}/{len(target_slider_names)} "
                    f"moved={total_moved} rem={remaining_clips} worst={worst_rem:.2f} "
                    f"pass(A={ca},B={cb},T={ct},C={cc},D={cd}) knot={int(np.sum(knot_exempt)) if knot_exempt is not None else 0} | "
                    f"vw={v_w} p0={p0_mag:.2f} charm={is_ch} seam={is_sm} bdist={binding['base_dist'][v_w]:.2f} dot={binding['max_dot'][v_w]:.2f}"
                )
        return total_moved, remaining_clips

    def measure_pose_clipping(self, armor_verts, armor_normals, armor_tris, topo, binding, shape_deltas_dict, pose_key, pose_weights):
        body_surf = self._get_stress_pose_body(pose_key, pose_weights)
        stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
        push, count = self._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding,
            body_surf, armor_verts + stack, max_push=12.0, max_step=4.0, num_iters=1, full_edge_sampling=True,
        )
        mags = np.linalg.norm(push, axis=1)
        return int(count), (float(mags.max()) if len(mags) else 0.0)
