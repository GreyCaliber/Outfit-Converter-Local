"""Opt-in Stage 5 multi-preset active-set clearance solver (`a_clr_sl`).

Clean-room, standalone module with zero dependency on `bench/` or `tools/`.
Applies bounded multi-preset linear-programming clearance edits directly on
editable non-Tier-3 BodySlide slider fields after the reactive stress pass,
using:
  - Strict no-harm verification (never newly bury, deepen, or lose measurement)
  - Hard vertex protections (cannot_push, knots, ribbons, bridges, charms, rims,
    inactive verts, rest-inside verts, and front_chest X-freeze)
  - Coupled group consistency (seams, active charms, tube couples)
  - Linearized incident-edge ceiling rows + bounded already-over-limit
    micro-slack (`edge_slack=0.05`, strictly clamped never to create new spikes)
  - Per-shape fail-safe fallback (original fields preserved on any error)
"""
from types import SimpleNamespace
import time

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import cKDTree

INSIDE_EPS = -0.05
TARGET_CLEAR = 0.03
CLEAR_MARGIN_BUF = 0.015
WORSE_DEPTH = 0.02
STEP_BOUND_DEFAULT = 0.50
POSE_STEP_CAP_DEFAULT = 1.50
OUTWARD_LIMIT_DEFAULT = 0.10
MIN_GAIN = 0.01
ALPHAS = (1.0, 0.5, 0.25, 0.125, 0.0625)

SPIKE_MIN_LEN = 2.0
SPIKE_MIN_RATIO = 4.0
SPIKE_REST_FLOOR = 0.25
CORE_PRESET_NAMES = frozenset(("BustierXL", "WinterOnBustier", "PlusOnBaphomet"))
DEFAULT_TIER3_SLIDERS = frozenset((
    "BVoreL", "BVoreR", "Giant belly (coldsteelj)", "SSBBW WGBelly", "Vore prey belly",
))
DEFAULT_EDGE_SLACK = 0.05
DEFAULT_MAX_ROUNDS = 2
DEFAULT_RAMP_STEPS = (0.0, 0.25, 0.5, 0.7, 0.85, 1.0)
TRI_MIN_AREA = 0.02
TRI_VALID_AREA_POSED = 1e-4
CRUSH_MIN_SCALE = 0.20
CRUSH_WORSE_EPS = 0.01
FOLD_FLIP_DOT = -0.1736
SMOOTH_REST_DOT = 0.35


def _normalize_rows(arr):
    a = np.asarray(arr, dtype=np.float64)
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return np.divide(a, n, out=np.zeros_like(a), where=n > 1e-12)


def _compute_face_normals(verts, tris):
    v = np.asarray(verts, dtype=np.float64)
    t = np.asarray(tris, dtype=np.int32)
    if len(t) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    return _normalize_rows(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]))


def _compute_vertex_normals(verts, tris):
    v = np.asarray(verts, dtype=np.float64)
    t = np.asarray(tris, dtype=np.int32)
    n = len(v)
    if n == 0 or len(t) == 0:
        return np.zeros((n, 3), dtype=np.float64)
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    acc = np.zeros((n, 3), dtype=np.float64)
    for c in range(3):
        for ax in range(3):
            acc[:, ax] += np.bincount(t[:, c], weights=fn[:, ax], minlength=n)
    return _normalize_rows(acc)


def unique_edges(tris):
    t = np.asarray(tris, dtype=np.int32)
    if len(t) == 0:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e = np.vstack((t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]))
    e = e[e[:, 0] != e[:, 1]]
    if len(e) == 0:
        empty = np.zeros(0, dtype=np.int32)
        return empty, empty
    e = np.sort(e, axis=1)
    u = np.unique(e, axis=0)
    return u[:, 0].astype(np.int32), u[:, 1].astype(np.int32)


def _closest_points_on_triangles(pts, v0, v1, v2):
    """Exact point-to-triangle projection: pts (P, 3), v0/v1/v2 (P, K, 3)."""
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
        d43 = d4[m] - d3[m]
        d56 = d5[m] - d6[m]
        den = d43 + d56
        t = np.divide(d43, den, out=np.zeros_like(den), where=den > 1e-15)
        v[m] = 1.0 - t
        w[m] = t
    done |= m

    m = ~done
    if np.any(m):
        den = va[m] + vb[m] + vc[m]
        v[m] = np.divide(vb[m], den, out=np.zeros_like(den), where=den > 1e-15)
        w[m] = np.divide(vc[m], den, out=np.zeros_like(den), where=den > 1e-15)
        u[m] = 1.0 - v[m] - w[m]

    closest = u[:, :, None] * v0 + v[:, :, None] * v1 + w[:, :, None] * v2
    return closest, u, v, w


def prepare_surface(verts, tris, normals=None):
    v = np.asarray(verts, dtype=np.float64)
    t = np.asarray(tris, dtype=np.int32)
    fn = _compute_face_normals(v, t)
    vn = _compute_vertex_normals(v, t) if normals is None else _normalize_rows(normals)
    centers = (v[t[:, 0]] + v[t[:, 1]] + v[t[:, 2]]) / 3.0 if len(t) else np.zeros((0, 3), dtype=np.float64)
    return SimpleNamespace(
        verts=v,
        tris=t,
        face_normals=fn,
        vert_normals=vn,
        tri_centers=centers,
        tri_tree=(cKDTree(centers, balanced_tree=False) if len(centers) else None),
        vert_tree=(cKDTree(v, balanced_tree=False) if len(v) else None),
    )


def _incident_faces(n_verts, tris):
    """Retain the first ten faces per vertex in mesh order, as in Judge 1.4."""
    flat = tris.ravel()
    order = np.argsort(flat, kind="stable")
    counts = np.bincount(flat, minlength=n_verts)
    starts = np.cumsum(counts) - counts
    slots = np.arange(len(flat)) - starts[flat[order]]
    keep = slots < 10
    faces = np.full((n_verts, 10), -1, dtype=np.int32)
    faces[flat[order[keep]], slots[keep]] = order[keep] // 3
    return faces


def query_signed_distance(pts, surf, eps=0.05, k_tri=16, k_vert=4):
    p = np.asarray(pts, dtype=np.float64)
    p_cnt = len(p)
    if p_cnt == 0 or surf.tri_tree is None or len(surf.tris) == 0:
        return {
            "signed_dist": np.full(p_cnt, np.nan, dtype=np.float64),
            "nearest_tri": np.zeros(p_cnt, dtype=np.int32),
        }
    kt = min(k_tri, len(surf.tris))
    _, c_tri = surf.tri_tree.query(p, k=kt)
    if kt == 1:
        c_tri = c_tri[:, None]
    if k_vert > 0:
        if not hasattr(surf, "incident_faces"):
            surf.incident_faces = _incident_faces(len(surf.verts), surf.tris)
        _, near = surf.vert_tree.query(p, k=min(k_vert, len(surf.verts)))
        extra = surf.incident_faces[near].reshape(p_cnt, -1)
        c_tri = np.hstack((c_tri, extra))
    safe = np.maximum(c_tri, 0).astype(np.int32)
    tv = surf.verts[surf.tris[safe]]
    cp, bu, bv, bw = _closest_points_on_triangles(p, tv[:, :, 0], tv[:, :, 1], tv[:, :, 2])
    diff = p[:, None, :] - cp
    dists = np.linalg.norm(diff, axis=2)
    if k_vert > 0:
        dists[c_tri < 0] = np.inf
    best = np.argmin(dists, axis=1)
    rows = np.arange(p_cnt)
    t_idx = safe[rows, best]
    t_verts = surf.tris[t_idx]
    bary = np.column_stack((bu[rows, best], bv[rows, best], bw[rows, best]))
    vn_interp = np.einsum("ij,ijk->ik", bary, surf.vert_normals[t_verts])
    vn_norm = np.linalg.norm(vn_interp, axis=1, keepdims=True)
    fn_sel = surf.face_normals[t_idx]
    out_n = np.where(vn_norm > 1e-8, vn_interp / np.maximum(vn_norm, 1e-12), fn_sel)
    sd = np.einsum("ij,ij->i", diff[rows, best], out_n)
    return {"signed_dist": sd, "nearest_tri": t_idx}


def _surface_outward_normals(pts, surf, tri_indices):
    p = np.asarray(pts, dtype=np.float64)
    ti = np.asarray(tri_indices, dtype=np.int32)
    if len(p) == 0 or len(surf.tris) == 0:
        return np.zeros((len(p), 3), dtype=np.float64)
    idx = surf.tris[ti]
    corners = surf.verts[idx]
    _, a, b, c = _closest_points_on_triangles(
        p, corners[:, 0, None], corners[:, 1, None], corners[:, 2, None]
    )
    bary = np.column_stack((a.ravel(), b.ravel(), c.ravel()))
    normals = np.einsum("ij,ijk->ik", bary, surf.vert_normals[idx])
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    fn = surf.face_normals[ti]
    return np.where(norms > 1e-8, normals / np.maximum(norms, 1e-12), fn)


def tier3_sliders(stress_poses):
    out = set(DEFAULT_TIER3_SLIDERS)
    for p in stress_poses or ():
        if p.get("name") not in CORE_PRESET_NAMES:
            out.update(p.get("targets") or ())
    return out


def build_guard_schedule(stress_poses, ramp_steps=DEFAULT_RAMP_STEPS):
    """Build compact multi-preset guard schedule from resolved Converter stress_poses."""
    by_name = {p["name"]: p for p in (stress_poses or ())}
    guards = []
    seen = set()

    def add(key, weights, is_tier3=False):
        if key in seen:
            return
        seen.add(key)
        guards.append({"pose_key": key, "weights": dict(weights), "is_tier3": bool(is_tier3)})

    bust = by_name.get("BustierXL")
    wint = by_name.get("WinterOnBustier")
    plus = by_name.get("PlusOnBaphomet")

    if bust and wint:
        bw = bust["weights"]
        ww = wint["weights"]
        keys = sorted(set(bw) | set(ww))
        for t in ramp_steps:
            mix = {}
            for k in keys:
                val = (1.0 - t) * float(bw.get(k, 0.0)) + t * float(ww.get(k, 0.0))
                if abs(val) > 1e-7:
                    mix[k] = val
            add(f"WinterRamp@{t:g}", mix, is_tier3=False)
    elif bust:
        add("BustierXL@1", bust["weights"], is_tier3=False)
    elif wint:
        add("WinterOnBustier@1", wint["weights"], is_tier3=False)

    if plus:
        pw = plus["weights"]
        add("PlusOnBaphomet@1", pw, is_tier3=False)
        for s in (0.5, 0.75):
            add(f"PlusScale@{s:g}", {k: s * float(v) for k, v in pw.items() if abs(v) > 1e-7}, is_tier3=False)

    for p in stress_poses or ():
        name = p.get("name", "")
        if name not in CORE_PRESET_NAMES:
            add(f"Tier3:{name}@1", p["weights"], is_tier3=True)
    return guards


def _build_coupled_groups(n_verts, topo=None, binding=None, follow_couples=None):
    parent = np.arange(n_verts, dtype=np.int32)

    def find(x):
        x = int(x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    if topo is not None and topo.get("seam_flat_idx") is not None and topo.get("seam_group_id") is not None:
        first = {}
        for vi, gid in zip(
            np.asarray(topo["seam_flat_idx"], dtype=np.int32).tolist(),
            np.asarray(topo["seam_group_id"], dtype=np.int32).tolist(),
        ):
            if gid in first:
                union(first[gid], vi)
            else:
                first[gid] = vi

    charms = binding.get("active_charms") if binding is not None else None
    if charms is None and topo is not None:
        charms = topo.get("rigid_charms")
    for idx in charms or ():
        arr = np.asarray(idx, dtype=np.int32)
        if len(arr) > 1:
            anchor = int(arr[0])
            for vi in arr[1:].tolist():
                union(anchor, vi)

    if follow_couples is not None:
        c_in, c_out = follow_couples
        for a, b in zip(np.asarray(c_in, dtype=np.int32).tolist(), np.asarray(c_out, dtype=np.int32).tolist()):
            union(a, b)

    roots = np.array([find(i) for i in range(n_verts)], dtype=np.int32)
    groups = {}
    for vi, r in enumerate(roots.tolist()):
        groups.setdefault(r, []).append(vi)
    return {r: np.asarray(vs, dtype=np.int32) for r, vs in groups.items()}, roots


def _vertex_no_harm_ok(before_sd, after_sd, inside_eps=INSIDE_EPS, worse_depth=WORSE_DEPTH):
    b = np.asarray(before_sd, dtype=np.float64)
    a = np.asarray(after_sd, dtype=np.float64)
    b_fin = np.isfinite(b)
    a_fin = np.isfinite(a)
    lost = b_fin & (~a_fin)
    b_val = np.where(b_fin, b, 9.0)
    a_val = np.where(a_fin, a, 9.0)
    newly_bur = (b_val >= inside_eps) & (a_val < inside_eps)
    deepened = (b_val < inside_eps) & (a_val < b_val - worse_depth)
    return ~(lost | newly_bur | deepened)


def _edge_ceiling_len(rest_len, ctrl_len, *, max_stretch=4.0, edge_slack=DEFAULT_EDGE_SLACK):
    """Never allow a <=spike_lim edge to cross spike_lim; allow micro-slack only on already-over-limit edges."""
    spike_lim = max(SPIKE_MIN_LEN, SPIKE_MIN_RATIO * max(float(rest_len), SPIKE_REST_FLOOR))
    base_lim = min(spike_lim, max(float(rest_len) + float(max_stretch), float(max_stretch)))
    if ctrl_len <= base_lim:
        return base_lim, spike_lim
    if edge_slack <= 0.0:
        return ctrl_len, spike_lim
    slack_lim = ctrl_len + float(edge_slack)
    if ctrl_len <= spike_lim:
        return min(slack_lim, spike_lim), spike_lim
    return slack_lim, spike_lim


def _build_group_edge_constraints(rest_verts, base_posed, ctrl_posed, members, inc_edges, *, edge_slack=DEFAULT_EDGE_SLACK, lookahead=0.15):
    if not inc_edges:
        return []
    m_set = set(int(m) for m in members.tolist())
    out = []
    for u, v in inc_edges:
        u_in = u in m_set
        v_in = v in m_set
        if u_in == v_in:
            continue
        rest_len = float(np.linalg.norm(rest_verts[u] - rest_verts[v]))
        sign = 1.0 if u_in else -1.0
        for pi in range(len(base_posed)):
            ctrl_len = float(np.linalg.norm(ctrl_posed[pi][u] - ctrl_posed[pi][v]))
            ceil_lim, _ = _edge_ceiling_len(rest_len, ctrl_len, edge_slack=edge_slack)
            vec = sign * (base_posed[pi][u] - base_posed[pi][v])
            cur_len = float(np.linalg.norm(vec))
            if cur_len < max(1e-6, ceil_lim - float(lookahead)):
                continue
            out.append((pi, vec / cur_len, max(0.0, ceil_lim - cur_len)))
    return out


def _edge_safety_ok(rest_verts, cand_grp_posed, base_posed, ctrl_posed, members, inc_edges, *, edge_slack=DEFAULT_EDGE_SLACK):
    if not inc_edges:
        return True
    m_set = set(int(m) for m in members.tolist())
    m_pos = {int(m): idx for idx, m in enumerate(members.tolist())}
    for pi, grp_pts in enumerate(cand_grp_posed):
        bp = base_posed[pi]
        cp = ctrl_posed[pi]
        for u, v in inc_edges:
            pu = grp_pts[m_pos[u]] if u in m_set else bp[u]
            pv = grp_pts[m_pos[v]] if v in m_set else bp[v]
            cand_len = float(np.linalg.norm(pu - pv))
            ctrl_len = float(np.linalg.norm(cp[u] - cp[v]))
            if cand_len <= ctrl_len + 1e-6:
                continue
            rest_len = float(np.linalg.norm(rest_verts[u] - rest_verts[v]))
            ceil_lim, _ = _edge_ceiling_len(rest_len, ctrl_len, edge_slack=edge_slack)
            if cand_len > ceil_lim + 1e-5:
                return False
    return True


def _tri_areas_and_normals(verts, tris):
    if len(tris) == 0:
        return np.zeros(0, dtype=np.float64), np.zeros((0, 3), dtype=np.float64)
    cr = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    dbl = np.linalg.norm(cr, axis=1)
    fn = np.divide(cr, dbl[:, None], out=np.zeros_like(cr), where=dbl[:, None] > 1e-12)
    return 0.5 * dbl, fn


def _tri_frames(verts, tris):
    e1 = verts[tris[:, 1]] - verts[tris[:, 0]]
    e2 = verts[tris[:, 2]] - verts[tris[:, 0]]
    l1 = np.maximum(np.linalg.norm(e1, axis=1), 1e-9)
    u = e1 / l1[:, None]
    b = np.einsum("ij,ij->i", e2, u)
    c = np.linalg.norm(e2 - b[:, None] * u, axis=1)
    return l1, b, c


def _tri_min_scales_batch(posed_verts, tris, a0, b0, c0):
    a1, b1, c1 = _tri_frames(posed_verts, tris)
    f00 = a1 / a0
    f01 = (b1 - f00 * b0) / c0
    f11 = c1 / c0
    s1 = f00 * f00 + f01 * f01 + f11 * f11
    s2 = np.sqrt((f00 * f00 + f01 * f01 - f11 * f11) ** 2 + 4.0 * (f01 * f11) ** 2)
    return np.sqrt(np.maximum((s1 - s2) * 0.5, 0.0))


def _precompute_fold_crush_topo(rest_verts, tris):
    t = np.asarray(tris, dtype=np.int32)
    n_verts = len(rest_verts)
    m = len(t)
    if m == 0:
        return {
            "tris": t,
            "valid_rest": np.zeros(0, dtype=bool),
            "rest_fn": np.zeros((0, 3), dtype=np.float64),
            "a0": np.zeros(0, dtype=np.float64),
            "b0": np.zeros(0, dtype=np.float64),
            "c0": np.zeros(0, dtype=np.float64),
            "inc_tris": [() for _ in range(n_verts)],
            "pair_a": np.zeros(0, dtype=np.int32),
            "pair_b": np.zeros(0, dtype=np.int32),
            "pair_smooth": np.zeros(0, dtype=bool),
            "tri_pairs": [() for _ in range(m)],
        }

    area0, rest_fn = _tri_areas_and_normals(rest_verts, t)
    valid_rest = area0 > TRI_MIN_AREA
    a0, b0, c0_raw = _tri_frames(rest_verts, t)
    c0 = np.maximum(c0_raw, 1e-9)

    inc_lists = [[] for _ in range(n_verts)]
    for ti, (v0, v1, v2) in enumerate(t.tolist()):
        inc_lists[v0].append(ti)
        inc_lists[v1].append(ti)
        inc_lists[v2].append(ti)

    e = np.vstack((t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]))
    t_ids = np.tile(np.arange(m, dtype=np.int32), 3)
    keep = e[:, 0] != e[:, 1]
    e, t_ids = e[keep], t_ids[keep]
    tri_pair_lists = [[] for _ in range(m)]
    if len(e) >= 2:
        e.sort(axis=1)
        order = np.lexsort((t_ids, e[:, 1], e[:, 0]))
        es = e[order]
        ts = t_ids[order]
        same = (es[:-1, 0] == es[1:, 0]) & (es[:-1, 1] == es[1:, 1]) & (ts[:-1] != ts[1:])
        pair_a = ts[:-1][same].astype(np.int32)
        pair_b = ts[1:][same].astype(np.int32)
        d0 = np.einsum("ij,ij->i", rest_fn[pair_a], rest_fn[pair_b])
        pair_smooth = d0 > SMOOTH_REST_DOT
        for pi_idx, (ta, tb) in enumerate(zip(pair_a.tolist(), pair_b.tolist())):
            tri_pair_lists[ta].append(pi_idx)
            tri_pair_lists[tb].append(pi_idx)
    else:
        pair_a = np.zeros(0, dtype=np.int32)
        pair_b = np.zeros(0, dtype=np.int32)
        pair_smooth = np.zeros(0, dtype=bool)

    return {
        "tris": t,
        "valid_rest": valid_rest,
        "rest_fn": rest_fn,
        "a0": a0,
        "b0": b0,
        "c0": c0,
        "inc_tris": [tuple(x) for x in inc_lists],
        "pair_a": pair_a,
        "pair_b": pair_b,
        "pair_smooth": pair_smooth,
        "tri_pairs": [tuple(x) for x in tri_pair_lists],
    }


def _fold_flags_local(verts, fc_topo, sub_tris, sub_pairs):
    """Exact Judge 1.4 fold/flip/crease logic (minus vert_dev gate) on a local triangle patch."""
    n_sub = len(sub_tris)
    if n_sub == 0:
        return np.zeros(0, dtype=bool)
    t_all = fc_topo["tris"]
    valid_rest = fc_topo["valid_rest"]
    rest_fn = fc_topo["rest_fn"]

    if len(sub_pairs) > 0:
        pa = fc_topo["pair_a"][sub_pairs]
        pb = fc_topo["pair_b"][sub_pairs]
        ps = fc_topo["pair_smooth"][sub_pairs]
        ext_tris = np.unique(np.concatenate((sub_tris, pa, pb)))
    else:
        pa = pb = ps = None
        ext_tris = sub_tris

    area1, fn1 = _tri_areas_and_normals(verts, t_all[ext_tris])
    valid1 = valid_rest[ext_tris] & (area1 > TRI_VALID_AREA_POSED)
    pos_of = {int(t): i for i, t in enumerate(ext_tris.tolist())}
    sub_pos = np.fromiter((pos_of[int(t)] for t in sub_tris), dtype=np.int32, count=n_sub)

    fold_ext = np.zeros(len(ext_tris), dtype=bool)
    has_kink = np.zeros(len(ext_tris), dtype=bool)
    if pa is not None and len(pa) > 0:
        ia = np.fromiter((pos_of[int(t)] for t in pa), dtype=np.int32, count=len(pa))
        ib = np.fromiter((pos_of[int(t)] for t in pb), dtype=np.int32, count=len(pb))
        valid_e = valid1[ia] & valid1[ib]
        if np.any(valid_e):
            ia_v, ib_v, ps_v = ia[valid_e], ib[valid_e], ps[valid_e]
            d1 = np.einsum("ij,ij->i", fn1[ia_v], fn1[ib_v])
            new_crease = ps_v & (d1 < FOLD_FLIP_DOT)
            if np.any(new_crease):
                fold_ext[ia_v[new_crease]] = True
                fold_ext[ib_v[new_crease]] = True
            kink = d1 < 0.0
            if np.any(kink):
                has_kink[ia_v[kink]] = True
                has_kink[ib_v[kink]] = True

    flip_vs_rest = np.einsum("ij,ij->i", rest_fn[ext_tris], fn1) < FOLD_FLIP_DOT
    fold_ext |= (valid1 & flip_vs_rest & has_kink)
    return fold_ext[sub_pos]


def _prepare_fold_crush_patch(fc_topo, base_posed, ctrl_posed, members, inc_tris):
    """Precompute alpha-invariant fold/crush patch data once per candidate group."""
    if len(inc_tris) == 0:
        return None
    t_all = fc_topo["tris"]
    valid_rest = fc_topo["valid_rest"]
    chk_tris = np.asarray([ti for ti in inc_tris if valid_rest[ti]], dtype=np.int32)
    if len(chk_tris) == 0:
        return None

    pair_set = set()
    for ti in chk_tris.tolist():
        pair_set.update(fc_topo["tri_pairs"][ti])
    sub_pairs = np.asarray(sorted(pair_set), dtype=np.int32) if pair_set else np.zeros(0, dtype=np.int32)
    if len(sub_pairs) > 0:
        fold_tris = np.unique(np.concatenate((chk_tris, fc_topo["pair_a"][sub_pairs], fc_topo["pair_b"][sub_pairs])))
    else:
        fold_tris = chk_tris

    a0 = fc_topo["a0"][chk_tris]
    b0 = fc_topo["b0"][chk_tris]
    c0 = fc_topo["c0"][chk_tris]
    local_t = t_all[chk_tris]

    # Collect unique vertex ids touching fold_tris so we remap only a tiny vertex slice.
    uniq_v, inv_v = np.unique(t_all[fold_tris], return_inverse=True)
    chk_t_local = np.searchsorted(uniq_v, local_t).astype(np.int32)
    fold_t_local = inv_v.reshape(len(fold_tris), 3).astype(np.int32)
    m_pos = {int(m): idx for idx, m in enumerate(members.tolist())}
    mem_pairs = [(i, m_pos[int(v)]) for i, v in enumerate(uniq_v.tolist()) if int(v) in m_pos]
    mem_loc = np.asarray([p[0] for p in mem_pairs], dtype=np.int32)
    mem_grp = np.asarray([p[1] for p in mem_pairs], dtype=np.int32)

    # Remap strictly onto patch size (O(|patch|), never O(|mesh|)).
    remapped_sub_tris = np.arange(len(fold_tris), dtype=np.int32)
    remapped_sub_pairs = np.arange(len(sub_pairs), dtype=np.int32)
    if len(sub_pairs) > 0:
        r_pa = np.searchsorted(fold_tris, fc_topo["pair_a"][sub_pairs]).astype(np.int32)
        r_pb = np.searchsorted(fold_tris, fc_topo["pair_b"][sub_pairs]).astype(np.int32)
        r_ps = fc_topo["pair_smooth"][sub_pairs]
    else:
        r_pa = np.zeros(0, dtype=np.int32)
        r_pb = np.zeros(0, dtype=np.int32)
        r_ps = np.zeros(0, dtype=bool)
    remapped_topo = {
        "tris": fold_t_local,
        "valid_rest": valid_rest[fold_tris],
        "rest_fn": fc_topo["rest_fn"][fold_tris],
        "pair_a": r_pa,
        "pair_b": r_pb,
        "pair_smooth": r_ps,
    }

    poses = []
    for bp, cp in zip(base_posed, ctrl_posed):
        base_u = bp[uniq_v]
        ctrl_u = cp[uniq_v]
        s_base = _tri_min_scales_batch(base_u, chk_t_local, a0, b0, c0)
        s_ctrl = _tri_min_scales_batch(ctrl_u, chk_t_local, a0, b0, c0)
        area_base, _ = _tri_areas_and_normals(base_u, chk_t_local)
        area_ctrl, _ = _tri_areas_and_normals(ctrl_u, chk_t_local)
        poses.append({
            "base_u": base_u,
            "ctrl_u": ctrl_u,
            "ref_min": np.minimum(s_base, s_ctrl),
            "crush_always": (s_base >= CRUSH_MIN_SCALE) | (s_ctrl >= CRUSH_MIN_SCALE),
            "area_alive": (area_base > TRI_VALID_AREA_POSED) | (area_ctrl > TRI_VALID_AREA_POSED),
            "f_ref_both": None,
        })

    return {
        "a0": a0,
        "b0": b0,
        "c0": c0,
        "chk_t_local": chk_t_local,
        "mem_loc": mem_loc,
        "mem_grp": mem_grp,
        "remapped_topo": remapped_topo,
        "remapped_sub_tris": remapped_sub_tris,
        "remapped_sub_pairs": remapped_sub_pairs,
        "poses": poses,
    }


def _fold_crush_ok_prepared(patch, cand_grp_posed):
    """Evaluate fold/crush no-harm using a precomputed patch from `_prepare_fold_crush_patch`."""
    if patch is None:
        return True, None
    a0 = patch["a0"]
    b0 = patch["b0"]
    c0 = patch["c0"]
    chk_t_local = patch["chk_t_local"]
    mem_loc = patch["mem_loc"]
    mem_grp = patch["mem_grp"]
    remapped_topo = patch["remapped_topo"]
    remapped_sub_tris = patch["remapped_sub_tris"]
    remapped_sub_pairs = patch["remapped_sub_pairs"]

    for pose, grp_pts in zip(patch["poses"], cand_grp_posed):
        base_u = pose["base_u"]
        cand_u = base_u.copy()
        if len(mem_loc) > 0:
            cand_u[mem_loc] = grp_pts[mem_grp]

        s_cand = _tri_min_scales_batch(cand_u, chk_t_local, a0, b0, c0)
        cr_cand = s_cand < CRUSH_MIN_SCALE
        if np.any(cr_cand):
            bad_cr = cr_cand & (pose["crush_always"] | (s_cand < pose["ref_min"] - CRUSH_WORSE_EPS))
            if np.any(bad_cr):
                return False, "crush"

        area_cand, _ = _tri_areas_and_normals(cand_u, chk_t_local)
        if np.any((area_cand <= TRI_VALID_AREA_POSED) & pose["area_alive"]):
            return False, "crush"

        f_cand = _fold_flags_local(cand_u, remapped_topo, remapped_sub_tris, remapped_sub_pairs)
        if np.any(f_cand):
            f_ref_both = pose["f_ref_both"]
            if f_ref_both is None:
                f_base = _fold_flags_local(base_u, remapped_topo, remapped_sub_tris, remapped_sub_pairs)
                f_ctrl = _fold_flags_local(pose["ctrl_u"], remapped_topo, remapped_sub_tris, remapped_sub_pairs)
                f_ref_both = f_base & f_ctrl
                pose["f_ref_both"] = f_ref_both
            if np.any(f_cand & (~f_ref_both)):
                return False, "fold"
    return True, None


def _fold_crush_ok(fc_topo, cand_grp_posed, base_posed, ctrl_posed, members, inc_tris):
    """Reject any candidate move that creates a new fold/crease, creates crush, or deepens crush/collapse."""
    patch = _prepare_fold_crush_patch(fc_topo, base_posed, ctrl_posed, members, inc_tris)
    return _fold_crush_ok_prepared(patch, cand_grp_posed)


def _group_edit_empties_slider(cur_f, members, dv, outside_mask, cached_out=None, eps=2e-3):
    """Return `(empties, updated_cached_out)` without copying the full `(n_verts, 3)` array."""
    cur_m = cur_f[members]
    mem_max = float(np.max(np.abs(cur_m.astype(np.float64) + dv[None, :])))
    if not (mem_max <= eps):
        return False, cached_out
    if cached_out is None:
        out_f = cur_f[outside_mask]
        if len(out_f):
            out_max = float(np.max(np.abs(out_f.astype(np.float64))))
            cached_out = (out_max > 0.0, out_max <= eps)
        else:
            cached_out = (False, True)
    out_nz, out_le_eps = cached_out
    return bool(out_le_eps and (out_nz or bool(np.any(cur_m != 0)))), cached_out



def _pose_normal_row(w_row, nvec, freeze_x):
    row = np.zeros(3 * len(w_row), dtype=np.float64)
    for si in range(len(w_row)):
        w = float(w_row[si])
        if abs(w) <= 1e-12:
            continue
        if not freeze_x:
            row[3 * si + 0] = w * float(nvec[0])
        row[3 * si + 1] = w * float(nvec[1])
        row[3 * si + 2] = w * float(nvec[2])
    return row


def _solve_group_lp(sd_g, norm_g, w_mat, freeze_x, tier3_mask, edge_constraints=None, float_margin=1.5,
                    *, plus_poses=(), plus_lp=None):
    p_cnt, m_cnt = sd_g.shape
    k_cnt = w_mat.shape[1]
    buried = []
    clear = []
    for pi in range(p_cnt):
        if np.max(np.abs(w_mat[pi])) <= 1e-12:
            continue
        for mi in range(m_cnt):
            sd = float(sd_g[pi, mi])
            if not np.isfinite(sd):
                continue
            if sd < INSIDE_EPS and not tier3_mask[pi]:
                buried.append((pi, mi, sd))
            else:
                clear.append((pi, mi, sd, bool(tier3_mask[pi])))
    if not buried or k_cnt == 0:
        return None

    t_cnt = len(buried)
    f_watch = [(pi, mi, sd) for (pi, mi, sd, is_t3) in clear if (not is_t3) and sd > 0.5 * float_margin]
    f_cnt = len(f_watch)
    n_delta = 3 * k_cnt
    n_vars = 2 * n_delta + t_cnt + f_cnt

    c = np.zeros(n_vars, dtype=np.float64)
    c[:2 * n_delta] = 1e-3
    c[2 * n_delta:2 * n_delta + t_cnt] = -1.0
    c[2 * n_delta + t_cnt:] = 0.05

    bounds = [(0.0, STEP_BOUND_DEFAULT)] * (2 * n_delta)
    if freeze_x:
        for si in range(k_cnt):
            bounds[3 * si] = (0.0, 0.0)
            bounds[n_delta + 3 * si] = (0.0, 0.0)
    for _, _, sd in buried:
        bounds.append((0.0, max(0.0, TARGET_CLEAR - sd)))
    for _ in range(f_cnt):
        bounds.append((0.0, None))

    a_rows = []
    b_rhs = []
    plus_cap_rows = []

    for j, (pi, mi, _sd) in enumerate(buried):
        rv = _pose_normal_row(w_mat[pi], norm_g[pi, mi], freeze_x)
        r1 = np.zeros(n_vars, dtype=np.float64)
        r1[:n_delta] = -rv
        r1[n_delta:2 * n_delta] = rv
        r1[2 * n_delta + j] = 1.0
        a_rows.append(r1)
        b_rhs.append(0.0)
        r2 = np.zeros(n_vars, dtype=np.float64)
        r2[:n_delta] = -rv
        r2[n_delta:2 * n_delta] = rv
        a_rows.append(r2)
        b_rhs.append(0.0)

    for pi, mi, sd, is_t3 in clear:
        rv = _pose_normal_row(w_mat[pi], norm_g[pi, mi], freeze_x)
        rnh = np.zeros(n_vars, dtype=np.float64)
        rnh[:n_delta] = -rv
        rnh[n_delta:2 * n_delta] = rv
        a_rows.append(rnh)
        b_rhs.append(max(0.0, sd - (INSIDE_EPS + CLEAR_MARGIN_BUF)) if sd >= INSIDE_EPS else max(0.0, WORSE_DEPTH - 0.005))
        if (not is_t3) and sd > 0.15:
            ro = np.zeros(n_vars, dtype=np.float64)
            ro[:n_delta] = rv
            ro[n_delta:2 * n_delta] = -rv
            if pi in plus_poses:
                plus_cap_rows.append(len(a_rows))
            a_rows.append(ro)
            b_rhs.append(OUTWARD_LIMIT_DEFAULT)

    for fi, (pi, mi, _sd) in enumerate(f_watch):
        rv = _pose_normal_row(w_mat[pi], norm_g[pi, mi], freeze_x)
        rf = np.zeros(n_vars, dtype=np.float64)
        rf[:n_delta] = rv
        rf[n_delta:2 * n_delta] = -rv
        rf[2 * n_delta + t_cnt + fi] = -1.0
        a_rows.append(rf)
        b_rhs.append(0.0)

    for pi in range(p_cnt):
        w_row = w_mat[pi]
        if np.max(np.abs(w_row)) <= 1e-12:
            continue
        for ax in range(1 if freeze_x else 0, 3):
            pv = np.zeros(n_delta, dtype=np.float64)
            for si in range(k_cnt):
                pv[3 * si + ax] = float(w_row[si])
            for sgn in (1.0, -1.0):
                rc = np.zeros(n_vars, dtype=np.float64)
                rc[:n_delta] = sgn * pv
                rc[n_delta:2 * n_delta] = -sgn * pv
                a_rows.append(rc)
                b_rhs.append(POSE_STEP_CAP_DEFAULT)

    if edge_constraints:
        for pi, e_dir, budget in edge_constraints:
            if np.max(np.abs(w_mat[pi])) <= 1e-12:
                continue
            rv = _pose_normal_row(w_mat[pi], e_dir, freeze_x)
            if float(np.max(np.abs(rv))) <= 1e-12:
                continue
            re = np.zeros(n_vars, dtype=np.float64)
            re[:n_delta] = rv
            re[n_delta:2 * n_delta] = -rv
            a_rows.append(re)
            b_rhs.append(float(budget))

    res = linprog(c, A_ub=np.asarray(a_rows, dtype=np.float64), b_ub=np.asarray(b_rhs, dtype=np.float64), bounds=bounds, method="highs")
    if not res.success or not np.isfinite(res.x).all():
        return None
    if plus_lp is not None:
        # Count LP rows before backtracking. A tight cap can have zero marginal cost.
        plus_lp["buried"] += sum(pi in plus_poses for pi, _, _ in buried)
        plus_lp["float_watch"] += sum(pi in plus_poses for pi, _, _ in f_watch)
        plus_lp["caps"] += len(plus_cap_rows)
        if plus_cap_rows:
            plus_lp["tight"] += int(np.count_nonzero(res.ineqlin.residual[plus_cap_rows] <= 1e-7))
            plus_lp["limiting"] += int(np.count_nonzero(res.ineqlin.marginals[plus_cap_rows] < -1e-7))
    x = res.x
    delta = (x[:n_delta] - x[n_delta:2 * n_delta]).reshape(k_cnt, 3)
    gain = float(np.sum(x[2 * n_delta:2 * n_delta + t_cnt]))
    if gain < MIN_GAIN or float(np.max(np.abs(delta))) <= 1e-6:
        return None
    return delta


def compute_lock_and_freeze(engine, sg, rest_surf, *, k_vert=4):
    """Mirror MorphEngine lock protections plus inactive and rest-inside locks."""
    v, t, b = sg.verts, sg.topo, sg.binding
    n = len(v)
    masks = []
    if b is not None and b.get("can_push") is not None:
        masks.append(~np.asarray(b["can_push"], dtype=bool))
    if t is not None:
        for fn in (engine._get_cleav_knot_mask, engine._get_cleav_ribbon_mask):
            m = fn(v, t)
            if m is not None:
                arr = np.zeros(n, dtype=bool)
                arr[m] = True
                masks.append(arr)
        br = engine._get_cleav_bridge_components(v, t)[0]
        if br is not None:
            arr = np.zeros(n, dtype=bool)
            arr[br] = True
            masks.append(arr)
    charms = (b["active_charms"] if (b is not None and b.get("active_charms") is not None) else (t["rigid_charms"] if t is not None else ()))
    for idx in charms or ():
        arr = np.zeros(n, dtype=bool)
        arr[idx] = True
        masks.append(arr)
    for idx, _, _ in (b.get("extremity_zones") or () if b is not None else ()):
        arr = np.zeros(n, dtype=bool)
        arr[idx] = True
        masks.append(arr)
    locked = np.logical_or.reduce(masks) if masks else np.zeros(n, dtype=bool)
    locked = locked.copy()

    tris = np.asarray(sg.tris, dtype=np.int32)
    active_idx = np.unique(tris.ravel()) if len(tris) else np.zeros(0, dtype=np.int32)
    inactive = np.ones(n, dtype=bool)
    inactive[active_idx] = False
    locked |= inactive

    inside = query_signed_distance(v, rest_surf, k_vert=k_vert)["signed_dist"] < INSIDE_EPS
    locked |= inside

    freeze_x = np.asarray(engine._front_chest_mask(v), dtype=bool) if hasattr(engine, "_front_chest_mask") else np.zeros(n, dtype=bool)
    return locked, freeze_x


def apply_active_set_clear(
    engine,
    sg,
    shape_deltas,
    editable_sliders,
    stress_poses,
    stack_weighted_deltas,
    *,
    surf_cache=None,
    edge_slack=DEFAULT_EDGE_SLACK,
    max_rounds=DEFAULT_MAX_ROUNDS,
    eps=0.05,
    float_margin=1.5,
    fold_crush_guard=True,
    trial="C4b",
):
    """Run opt-in Stage 5 `a_clr_sl` clearance pass in-place-safe fashion on one shape.

    Returns `(updated_deltas, stats)`. Never modifies `shape_deltas` directly;
    caller swaps it in only on success.
    """
    t0 = time.perf_counter()
    if sg.is_body or sg.topo is None or sg.binding is None or not stress_poses or not editable_sliders:
        return shape_deltas, {"solved": 0, "changed": 0, "rej_fold": 0, "rej_crush": 0, "seconds": 0.0}

    guards = build_guard_schedule(stress_poses)
    if not guards:
        return shape_deltas, {"solved": 0, "changed": 0, "seconds": 0.0}

    excluded = tier3_sliders(stress_poses)
    active_sliders = sorted(
        s for s in editable_sliders
        if s in shape_deltas and s not in excluded
        and any(abs(float(g["weights"].get(s, 0.0))) > 1e-6 for g in guards)
    )
    if not active_sliders:
        return shape_deltas, {"solved": 0, "changed": 0, "seconds": 0.0}

    ref = engine.ref
    cache = surf_cache if surf_cache is not None else {}
    if "_rest" not in cache:
        cache["_rest"] = prepare_surface(ref.base_verts, ref.base_tri_arr, getattr(ref, "base_normals", None))
    rest_surf = cache["_rest"]

    pose_surfs = {}
    for g in guards:
        pk = g["pose_key"]
        if pk not in cache:
            pverts = ref.base_verts + stack_weighted_deltas(ref.body_eval_deltas, g["weights"], ref.base_verts)
            cache[pk] = prepare_surface(pverts, ref.base_tri_arr)
        pose_surfs[pk] = cache[pk]

    rest_verts = np.asarray(sg.verts, dtype=np.float64)
    tris = np.asarray(sg.tris, dtype=np.int32)
    n_verts = len(rest_verts)
    k_vert = 4 if trial == "C4d" else 0
    locked_mask, freeze_x_mask = compute_lock_and_freeze(engine, sg, rest_surf, k_vert=k_vert)
    follow_couples = engine._get_tube_couples(sg.verts, sg.topo, sg.binding, sg.normals)
    groups, roots = _build_coupled_groups(n_verts, topo=sg.topo, binding=sg.binding, follow_couples=follow_couples)

    adj_edges = [[] for _ in range(n_verts)]
    if len(tris):
        eu, ev = unique_edges(tris)
        for u, v in zip(eu.tolist(), ev.tolist()):
            adj_edges[u].append((u, v))
            adj_edges[v].append((u, v))
    fc_topo = _precompute_fold_crush_topo(rest_verts, tris) if fold_crush_guard and len(tris) else None

    # C4c keeps protected sliders in the stack but out of the LP variables.
    tier3_mask = np.array([g["is_tier3"] for g in guards], dtype=bool)
    if trial == "C4b":
        tier3_mask |= [any(abs(g["weights"].get(s, 0.0)) > 1e-6 for s in excluded) for g in guards]
    plus_poses = {i for i, g in enumerate(guards) if g["pose_key"].startswith(("PlusOnBaphomet@", "PlusScale@"))}
    plus_lp = dict(buried=0, float_watch=0, caps=0, tight=0, limiting=0) if trial != "C4b" else None
    w_mat = np.array(
        [[float(g["weights"].get(s, 0.0)) for s in active_sliders] for g in guards],
        dtype=np.float64,
    )

    ctrl_posed = [
        rest_verts + np.asarray(stack_weighted_deltas(shape_deltas, g["weights"], rest_verts), dtype=np.float64)
        for g in guards
    ]
    ctrl_sd = []
    ctrl_norm = []
    for pi, g in enumerate(guards):
        surf = pose_surfs[g["pose_key"]]
        q = query_signed_distance(ctrl_posed[pi], surf, eps=eps, k_vert=k_vert)
        ctrl_sd.append(q["signed_dist"])
        ctrl_norm.append(_surface_outward_normals(ctrl_posed[pi], surf, q["nearest_tri"]))

    work_fields = {k: v.copy() for k, v in shape_deltas.items()}
    work_posed = [p.copy() for p in ctrl_posed]
    work_sd = [s.copy() for s in ctrl_sd]
    work_norm = [n.copy() for n in ctrl_norm]

    solved = 0
    rej_fold = 0
    rej_crush = 0
    rounds_run = 0
    for _rnd in range(int(max_rounds)):
        rounds_run += 1
        sd_arr = np.stack(work_sd, axis=0)
        buried_roots = sorted({int(roots[vi]) for vi in np.flatnonzero(np.any(sd_arr < INSIDE_EPS, axis=0))})
        rnd_commits = 0
        for r in buried_roots:
            members = groups[r]
            if bool(np.any(locked_mask[members])):
                continue
            sd_g = np.stack([s[members] for s in work_sd], axis=0)
            if not bool(np.any(sd_g[~tier3_mask] < INSIDE_EPS)):
                continue
            buried_poses = np.any(sd_g < INSIDE_EPS, axis=1) & (~tier3_mask)
            if float(np.max(np.abs(w_mat[buried_poses]))) <= 1e-6:
                continue

            inc_edges = sorted({e for m in members.tolist() for e in adj_edges[m]})
            e_cons = _build_group_edge_constraints(rest_verts, work_posed, ctrl_posed, members, inc_edges, edge_slack=edge_slack)
            norm_g = np.stack([n[members] for n in work_norm], axis=0)
            freeze_g = bool(np.any(freeze_x_mask[members]))
            delta = _solve_group_lp(sd_g, norm_g, w_mat, freeze_g, tier3_mask, edge_constraints=e_cons,
                                    float_margin=float_margin, plus_poses=plus_poses, plus_lp=plus_lp)
            if delta is None:
                continue

            outside_mask = None
            outside_cache = {}
            fc_patch = None
            fc_built = False
            for alpha in ALPHAS:
                scaled = alpha * delta
                empties = False
                for si, sname in enumerate(active_sliders):
                    dv = scaled[si]
                    if float(np.max(np.abs(dv))) <= 1e-12:
                        continue
                    cur_f = work_fields[sname]
                    cached_out = outside_cache.get(si)
                    if cached_out is None and outside_mask is None:
                        outside_mask = np.ones(n_verts, dtype=bool)
                        outside_mask[members] = False
                    empties_si, new_cached_out = _group_edit_empties_slider(
                        cur_f, members, dv, outside_mask, cached_out=cached_out,
                    )
                    if new_cached_out is not None and cached_out is None:
                        outside_cache[si] = new_cached_out
                    if empties_si:
                        empties = True
                        break
                if empties:
                    continue

                ok_all = True
                new_sds = []
                new_tris = []
                cand_grp_posed = []
                cur_def = 0.0
                new_def = 0.0
                for pi, g in enumerate(guards):
                    d_pose = w_mat[pi] @ scaled
                    if not np.any(d_pose):
                        cand_grp_posed.append(work_posed[pi][members])
                        new_sds.append(work_sd[pi][members])
                        new_tris.append(None)
                        continue
                    cand_pts = work_posed[pi][members] + d_pose[None, :]
                    cand_grp_posed.append(cand_pts)
                    q = query_signed_distance(cand_pts, pose_surfs[g["pose_key"]], eps=eps, k_vert=k_vert)
                    c_sd = q["signed_dist"]
                    if not (
                        np.all(_vertex_no_harm_ok(ctrl_sd[pi][members], c_sd))
                        and np.all(_vertex_no_harm_ok(work_sd[pi][members], c_sd))
                    ):
                        ok_all = False
                        break
                    if not tier3_mask[pi]:
                        bm = work_sd[pi][members] < INSIDE_EPS
                        if np.any(bm):
                            cur_def += float(np.sum(np.maximum(0.0, TARGET_CLEAR - work_sd[pi][members][bm])))
                            new_def += float(np.sum(np.maximum(0.0, TARGET_CLEAR - c_sd[bm])))
                    new_sds.append(c_sd)
                    new_tris.append(q["nearest_tri"])

                if not ok_all or new_def >= cur_def - 1e-4:
                    continue
                if not _edge_safety_ok(rest_verts, cand_grp_posed, work_posed, ctrl_posed, members, inc_edges, edge_slack=edge_slack):
                    continue
                if fc_topo is not None:
                    if not fc_built:
                        inc_tris = sorted({ti for m in members.tolist() for ti in fc_topo["inc_tris"][m]})
                        fc_patch = _prepare_fold_crush_patch(fc_topo, work_posed, ctrl_posed, members, inc_tris)
                        fc_built = True
                    fc_ok, fc_reason = _fold_crush_ok_prepared(fc_patch, cand_grp_posed)
                    if not fc_ok:
                        if fc_reason == "crush":
                            rej_crush += 1
                        else:
                            rej_fold += 1
                        continue

                for si, sname in enumerate(active_sliders):
                    dv = scaled[si]
                    if float(np.max(np.abs(dv))) > 1e-12:
                        work_fields[sname][members] = (
                            work_fields[sname][members].astype(np.float64) + dv[None, :]
                        ).astype(work_fields[sname].dtype)
                for pi, g in enumerate(guards):
                    if new_tris[pi] is None:
                        continue
                    work_sd[pi][members] = new_sds[pi]
                    work_posed[pi][members] = cand_grp_posed[pi]
                    work_norm[pi][members] = _surface_outward_normals(cand_grp_posed[pi], pose_surfs[g["pose_key"]], new_tris[pi])
                solved += 1
                rnd_commits += 1
                break
        if rnd_commits == 0:
            break

    changed = sum(1 for s in active_sliders if not np.array_equal(work_fields[s], shape_deltas[s]))
    return work_fields, {
        "solved": int(solved),
        "changed": int(changed),
        "rej_fold": int(rej_fold),
        "rej_crush": int(rej_crush),
        "rounds_run": int(rounds_run),
        **({"plus_lp": plus_lp} if plus_lp is not None else {}),
        "seconds": round(time.perf_counter() - t0, 3),
    }
