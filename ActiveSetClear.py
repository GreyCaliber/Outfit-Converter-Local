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
    safe = c_tri.astype(np.int32)
    tv = surf.verts[surf.tris[safe]]
    cp, bu, bv, bw = _closest_points_on_triangles(p, tv[:, :, 0], tv[:, :, 1], tv[:, :, 2])
    diff = p[:, None, :] - cp
    dists = np.linalg.norm(diff, axis=2)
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
        keys = set(bw) | set(ww)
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


def _solve_group_lp(sd_g, norm_g, w_mat, freeze_x, tier3_mask, edge_constraints=None, float_margin=1.5):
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
    x = res.x
    delta = (x[:n_delta] - x[n_delta:2 * n_delta]).reshape(k_cnt, 3)
    gain = float(np.sum(x[2 * n_delta:2 * n_delta + t_cnt]))
    if gain < MIN_GAIN or float(np.max(np.abs(delta))) <= 1e-6:
        return None
    return delta


def compute_lock_and_freeze(engine, sg, rest_surf):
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

    inside = query_signed_distance(v, rest_surf)["signed_dist"] < INSIDE_EPS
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
):
    """Run opt-in Stage 5 `a_clr_sl` clearance pass in-place-safe fashion on one shape.

    Returns `(updated_deltas, stats)`. Never modifies `shape_deltas` directly;
    caller swaps it in only on success.
    """
    t0 = time.perf_counter()
    if sg.is_body or sg.topo is None or sg.binding is None or not stress_poses or not editable_sliders:
        return shape_deltas, {"solved": 0, "changed": 0, "seconds": 0.0}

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
    locked_mask, freeze_x_mask = compute_lock_and_freeze(engine, sg, rest_surf)
    follow_couples = engine._get_tube_couples(sg.verts, sg.topo, sg.binding, sg.normals)
    groups, roots = _build_coupled_groups(n_verts, topo=sg.topo, binding=sg.binding, follow_couples=follow_couples)

    adj_edges = [[] for _ in range(n_verts)]
    if len(tris):
        eu, ev = unique_edges(tris)
        for u, v in zip(eu.tolist(), ev.tolist()):
            adj_edges[u].append((u, v))
            adj_edges[v].append((u, v))

    tier3_mask = np.array(
        [
            g["is_tier3"] or any(abs(float(g["weights"].get(s, 0.0))) > 1e-6 for s in excluded)
            for g in guards
        ],
        dtype=bool,
    )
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
        q = query_signed_distance(ctrl_posed[pi], surf, eps=eps)
        ctrl_sd.append(q["signed_dist"])
        ctrl_norm.append(_surface_outward_normals(ctrl_posed[pi], surf, q["nearest_tri"]))

    work_fields = {k: v.copy() for k, v in shape_deltas.items()}
    work_posed = [p.copy() for p in ctrl_posed]
    work_sd = [s.copy() for s in ctrl_sd]
    work_norm = [n.copy() for n in ctrl_norm]

    solved = 0
    for _rnd in range(int(max_rounds)):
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
            delta = _solve_group_lp(sd_g, norm_g, w_mat, freeze_g, tier3_mask, edge_constraints=e_cons, float_margin=float_margin)
            if delta is None:
                continue

            for alpha in ALPHAS:
                scaled = alpha * delta
                empties = False
                for si, sname in enumerate(active_sliders):
                    dv = scaled[si]
                    if float(np.max(np.abs(dv))) <= 1e-12:
                        continue
                    cur_f = work_fields[sname]
                    if np.any(cur_f != 0):
                        trial_f = cur_f.astype(np.float64).copy()
                        trial_f[members] += dv[None, :]
                        if float(np.max(np.abs(trial_f))) <= 2e-3:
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
                    cand_pts = work_posed[pi][members] + d_pose[None, :]
                    cand_grp_posed.append(cand_pts)
                    q = query_signed_distance(cand_pts, pose_surfs[g["pose_key"]], eps=eps)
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

                for si, sname in enumerate(active_sliders):
                    dv = scaled[si]
                    if float(np.max(np.abs(dv))) > 1e-12:
                        work_fields[sname][members] = (
                            work_fields[sname][members].astype(np.float64) + dv[None, :]
                        ).astype(work_fields[sname].dtype)
                for pi, g in enumerate(guards):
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
        "seconds": round(time.perf_counter() - t0, 3),
    }
