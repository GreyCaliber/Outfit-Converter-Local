"""Stage 4 clean-room UBE Technique A shadow screen on matched Canary #2 captures.

Solves bounded multi-preset active-set corrective updates directly in editable
non-Tier-3 BodySlide slider coordinates on top of the serialized Canary #2
disk baseline, with:

  - Strict 27-guard no-harm constraints (NewBuried == 0, Deepened == 0, Lost == 0)
  - Hard vertex protections (locked / cannot_push / zapped / rest-inside / freeze_x)
  - Coupled group consistency (seams, active charms, tube couples)
  - Explicit multi-preset infeasibility diagnosis & attribution
  - Outward float-growth guard + optional outward relaxation arm (`a_full`)
  - Exact sparse OSD materialization (`ws5_native_context.materialize`) and
    4-endpoint attribution (`ws5_matched_pose_diag`)

Clean-room implementation; never modifies MorphEngine.py, Converter.py, Config.py,
Metrics.py, or any original mod folder. Preserves ws5_replay_cache strictly.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np
from scipy.optimize import linprog

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_matched_pose_diag as matched_diag
import ws5_ube_bc_screen as ube_bc


INSIDE_EPS = -0.05
TARGET_CLEAR = 0.03
CLEAR_MARGIN_BUF = 0.015
WORSE_DEPTH = 0.02
STEP_BOUND_DEFAULT = 0.50
POSE_STEP_CAP_DEFAULT = 1.50
OUTWARD_LIMIT_DEFAULT = 0.10
FLOAT_RELAX_TARGET = 0.35
MIN_GAIN = 0.01
ALPHAS = (1.0, 0.5, 0.25, 0.125, 0.0625)


def surface_outward_normals(metrics_mod, pts, surface, tri_indices):
    """Return interpolated outward body unit normals at nearest surface triangles."""
    pts_arr = np.asarray(pts, dtype=np.float64)
    tris = np.asarray(tri_indices, dtype=np.int32)
    if len(pts_arr) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    indices = surface.tris[tris]
    corners = surface.verts[indices]
    _, a, b, c = metrics_mod.closest_points_on_triangles(
        pts_arr,
        corners[:, 0, None],
        corners[:, 1, None],
        corners[:, 2, None],
    )
    bary = np.column_stack((a.ravel(), b.ravel(), c.ravel()))
    normals = np.einsum("ij,ijk->ik", bary, surface.vert_normals[indices])
    norms = np.linalg.norm(normals, axis=1, keepdims=True)
    bad = norms[:, 0] < 1e-8
    out = np.empty_like(normals)
    good = ~bad
    if np.any(good):
        out[good] = normals[good] / norms[good]
    if np.any(bad):
        f = surface.face_normals[tris[bad]]
        fn = np.linalg.norm(f, axis=1, keepdims=True)
        out[bad] = np.where(fn > 1e-8, f / np.maximum(fn, 1e-12), np.array([[0.0, 1.0, 0.0]]))
    return out


def _build_pose_normal_row(w_row, norm_vec, freeze_x):
    """Build length-3*K linear coefficient row for n^T (W[p] @ delta)."""
    k = len(w_row)
    row = np.zeros(3 * k, dtype=np.float64)
    for si in range(k):
        w = float(w_row[si])
        if abs(w) <= 1e-12:
            continue
        if not freeze_x:
            row[3 * si + 0] = w * float(norm_vec[0])
        row[3 * si + 1] = w * float(norm_vec[1])
        row[3 * si + 2] = w * float(norm_vec[2])
    return row


def _solve_clear_lp_subset(
    ctrl_sd_g,
    ctrl_norm_g,
    w_mat,
    freeze_x,
    *,
    constrain_clear=True,
    constrain_tier3=True,
    tier3_mask=None,
    target_sd=TARGET_CLEAR,
    inside_eps=INSIDE_EPS,
    margin_buf=CLEAR_MARGIN_BUF,
    worse_depth=WORSE_DEPTH,
    float_margin=1.5,
    step_bound=STEP_BOUND_DEFAULT,
    pose_step_cap=POSE_STEP_CAP_DEFAULT,
    outward_limit=OUTWARD_LIMIT_DEFAULT,
    edge_constraints=None,
):
    """Solve multi-preset LP maximizing buried clearance gain without regressing guard poses."""
    p_cnt, m_cnt = ctrl_sd_g.shape
    k_cnt = w_mat.shape[1]
    t3 = np.zeros(p_cnt, dtype=bool) if tier3_mask is None else np.asarray(tier3_mask, dtype=bool)

    buried_targets = []
    clear_rows = []
    for pi in range(p_cnt):
        if np.max(np.abs(w_mat[pi])) <= 1e-12:
            continue
        for mi in range(m_cnt):
            sd = float(ctrl_sd_g[pi, mi])
            if not np.isfinite(sd):
                continue
            if sd < inside_eps and not t3[pi]:
                buried_targets.append((pi, mi, sd))
            else:
                clear_rows.append((pi, mi, sd, bool(t3[pi])))

    if not buried_targets or k_cnt == 0:
        return None, 0.0, False

    t_cnt = len(buried_targets)
    # Variables: d+ (3K), d- (3K), t_j (T), o+_f (F_clear outward float excess)
    float_watch = [
        (pi, mi, sd) for (pi, mi, sd, is_t3) in clear_rows
        if (not is_t3) and sd > 0.5 * float_margin
    ]
    f_cnt = len(float_watch)
    n_delta = 3 * k_cnt
    n_vars = 2 * n_delta + t_cnt + f_cnt

    c = np.zeros(n_vars, dtype=np.float64)
    c[:2 * n_delta] = 1e-3  # light L1 preference for minimal slider edit
    c[2 * n_delta:2 * n_delta + t_cnt] = -1.0  # maximize clearance gain sum(t_j)
    c[2 * n_delta + t_cnt:] = 0.05  # outward penalty on already-floating poses

    bounds = [(0.0, float(step_bound))] * (2 * n_delta)
    if freeze_x:
        for si in range(k_cnt):
            bounds[3 * si] = (0.0, 0.0)
            bounds[n_delta + 3 * si] = (0.0, 0.0)
    for _, _, sd in buried_targets:
        bounds.append((0.0, max(0.0, float(target_sd) - sd)))
    for _ in range(f_cnt):
        bounds.append((0.0, None))

    a_rows = []
    b_rhs = []

    # 1. Buried targets: t_j - row @ (d+ - d-) <= 0  and  -row @ (d+ - d-) <= 0
    for j, (pi, mi, _sd) in enumerate(buried_targets):
        rvec = _build_pose_normal_row(w_mat[pi], ctrl_norm_g[pi, mi], freeze_x)
        row_t = np.zeros(n_vars, dtype=np.float64)
        row_t[:n_delta] = -rvec
        row_t[n_delta:2 * n_delta] = rvec
        row_t[2 * n_delta + j] = 1.0
        a_rows.append(row_t)
        b_rhs.append(0.0)

        row_nd = np.zeros(n_vars, dtype=np.float64)
        row_nd[:n_delta] = -rvec
        row_nd[n_delta:2 * n_delta] = rvec
        a_rows.append(row_nd)
        b_rhs.append(0.0)

    # 2. Clear & Tier-3 no-harm half-spaces
    for pi, mi, sd, is_t3 in clear_rows:
        if is_t3 and not constrain_tier3:
            continue
        if (not is_t3) and (not constrain_clear):
            continue
        rvec = _build_pose_normal_row(w_mat[pi], ctrl_norm_g[pi, mi], freeze_x)
        row_nh = np.zeros(n_vars, dtype=np.float64)
        row_nh[:n_delta] = -rvec
        row_nh[n_delta:2 * n_delta] = rvec
        if sd >= inside_eps:
            # Keep sd + r @ delta >= inside_eps + margin_buf
            a_rows.append(row_nh)
            b_rhs.append(max(0.0, sd - (inside_eps + margin_buf)))
        else:
            # Tier-3 already buried: never deepen beyond tolerance
            a_rows.append(row_nh)
            b_rhs.append(max(0.0, float(worse_depth) - 0.005))

        if (not is_t3) and sd > 0.15:
            # Bound additional outward ballooning on already-clear poses
            row_out = np.zeros(n_vars, dtype=np.float64)
            row_out[:n_delta] = rvec
            row_out[n_delta:2 * n_delta] = -rvec
            a_rows.append(row_out)
            b_rhs.append(float(outward_limit))

    # 3. Track outward float penalty variable o+_f >= rvec @ delta
    for fi, (pi, mi, _sd) in enumerate(float_watch):
        rvec = _build_pose_normal_row(w_mat[pi], ctrl_norm_g[pi, mi], freeze_x)
        row_f = np.zeros(n_vars, dtype=np.float64)
        row_f[:n_delta] = rvec
        row_f[n_delta:2 * n_delta] = -rvec
        row_f[2 * n_delta + t_cnt + fi] = -1.0
        a_rows.append(row_f)
        b_rhs.append(0.0)

    # 4. Per-pose displacement cap on each axis
    for pi in range(p_cnt):
        w_row = w_mat[pi]
        if np.max(np.abs(w_row)) <= 1e-12:
            continue
        start_ax = 1 if freeze_x else 0
        for ax in range(start_ax, 3):
            pvec = np.zeros(n_delta, dtype=np.float64)
            for si in range(k_cnt):
                pvec[3 * si + ax] = float(w_row[si])
            for sign in (1.0, -1.0):
                row_cap = np.zeros(n_vars, dtype=np.float64)
                row_cap[:n_delta] = sign * pvec
                row_cap[n_delta:2 * n_delta] = -sign * pvec
                a_rows.append(row_cap)
                b_rhs.append(float(pose_step_cap))

    # 5. Optional linearized incident-edge ceiling constraints: e_hat^T (W[p] @ delta) <= budget
    if edge_constraints:
        for pi, e_dir, budget in edge_constraints:
            if np.max(np.abs(w_mat[pi])) <= 1e-12:
                continue
            rvec = _build_pose_normal_row(w_mat[pi], e_dir, freeze_x)
            if float(np.max(np.abs(rvec))) <= 1e-12:
                continue
            row_e = np.zeros(n_vars, dtype=np.float64)
            row_e[:n_delta] = rvec
            row_e[n_delta:2 * n_delta] = -rvec
            a_rows.append(row_e)
            b_rhs.append(float(budget))

    res = linprog(c, A_ub=np.asarray(a_rows, dtype=np.float64), b_ub=np.asarray(b_rhs, dtype=np.float64), bounds=bounds, method="highs")
    if not res.success or not np.isfinite(res.x).all():
        return None, 0.0, False
    x = res.x
    delta = (x[:n_delta] - x[n_delta:2 * n_delta]).reshape(k_cnt, 3)
    gain_sum = float(np.sum(x[2 * n_delta:2 * n_delta + t_cnt]))
    return delta, gain_sum, True


def solve_group_clear_lp(
    ctrl_sd_g,
    ctrl_norm_g,
    pose_keys,
    w_mat,
    freeze_x,
    *,
    tier3_mask=None,
    target_sd=TARGET_CLEAR,
    inside_eps=INSIDE_EPS,
    margin_buf=CLEAR_MARGIN_BUF,
    worse_depth=WORSE_DEPTH,
    float_margin=1.5,
    step_bound=STEP_BOUND_DEFAULT,
    pose_step_cap=POSE_STEP_CAP_DEFAULT,
    outward_limit=OUTWARD_LIMIT_DEFAULT,
    min_gain=MIN_GAIN,
    edge_constraints=None,
):
    """Solve multi-preset LP for one coupled group; diagnose exact infeasibility cause if gain < min_gain."""
    delta, gain_sum, ok = _solve_clear_lp_subset(
        ctrl_sd_g, ctrl_norm_g, w_mat, freeze_x,
        constrain_clear=True, constrain_tier3=True, tier3_mask=tier3_mask,
        target_sd=target_sd, inside_eps=inside_eps, margin_buf=margin_buf,
        worse_depth=worse_depth, float_margin=float_margin,
        step_bound=step_bound, pose_step_cap=pose_step_cap, outward_limit=outward_limit,
        edge_constraints=edge_constraints,
    )
    if ok and gain_sum >= min_gain and delta is not None and float(np.max(np.abs(delta))) > 1e-6:
        return {
            "feasible": True,
            "delta": delta,
            "gain_sum": gain_sum,
            "reason": "solved",
            "blocking_poses": [],
        }

    # Explicit infeasibility classification
    _, g_no_edge, ok_no_edge = (
        _solve_clear_lp_subset(
            ctrl_sd_g, ctrl_norm_g, w_mat, freeze_x,
            constrain_clear=True, constrain_tier3=True, tier3_mask=tier3_mask,
            target_sd=target_sd, inside_eps=inside_eps, margin_buf=margin_buf,
            worse_depth=worse_depth, float_margin=float_margin,
            step_bound=step_bound, pose_step_cap=pose_step_cap, outward_limit=outward_limit,
            edge_constraints=None,
        )
        if edge_constraints
        else (None, 0.0, False)
    )
    if edge_constraints and ok_no_edge and g_no_edge >= min_gain:
        return {
            "feasible": False,
            "delta": None,
            "gain_sum": gain_sum,
            "unconstrained_gain": g_no_edge,
            "reason": "blocked_by_edge_lp_guard",
            "blocking_poses": [],
        }

    _, g_no_t3, ok_no_t3 = _solve_clear_lp_subset(
        ctrl_sd_g, ctrl_norm_g, w_mat, freeze_x,
        constrain_clear=True, constrain_tier3=False, tier3_mask=tier3_mask,
        target_sd=target_sd, inside_eps=inside_eps, margin_buf=margin_buf,
        worse_depth=worse_depth, float_margin=float_margin,
        step_bound=step_bound, pose_step_cap=pose_step_cap, outward_limit=outward_limit,
    )
    if ok_no_t3 and g_no_t3 >= min_gain:
        return {
            "feasible": False,
            "delta": None,
            "gain_sum": gain_sum,
            "unconstrained_gain": g_no_t3,
            "reason": "blocked_by_tier3_guard",
            "blocking_poses": [pose_keys[i] for i in range(len(pose_keys)) if tier3_mask is not None and tier3_mask[i]],
        }

    delta_un, g_un, ok_un = _solve_clear_lp_subset(
        ctrl_sd_g, ctrl_norm_g, w_mat, freeze_x,
        constrain_clear=False, constrain_tier3=False, tier3_mask=tier3_mask,
        target_sd=target_sd, inside_eps=inside_eps, margin_buf=margin_buf,
        worse_depth=worse_depth, float_margin=float_margin,
        step_bound=step_bound, pose_step_cap=pose_step_cap, outward_limit=outward_limit,
    )
    if ok_un and g_un >= min_gain and delta_un is not None:
        # Find exact clear poses violated by delta_un
        t3 = np.zeros(len(pose_keys), dtype=bool) if tier3_mask is None else np.asarray(tier3_mask, dtype=bool)
        blockers = []
        for pi, pk in enumerate(pose_keys):
            if np.max(np.abs(w_mat[pi])) <= 1e-12:
                continue
            d_pose = w_mat[pi] @ delta_un
            for mi in range(ctrl_sd_g.shape[1]):
                sd = float(ctrl_sd_g[pi, mi])
                if sd >= inside_eps and not t3[pi]:
                    proj = float(np.dot(ctrl_norm_g[pi, mi], d_pose))
                    if sd + proj < inside_eps + margin_buf - 1e-6:
                        blockers.append(pk)
                        break
                    if sd > 0.15 and proj > outward_limit + 1e-6:
                        blockers.append(pk)
                        break
        return {
            "feasible": False,
            "delta": None,
            "gain_sum": gain_sum,
            "unconstrained_gain": g_un,
            "reason": "blocked_by_other_preset_clearance",
            "blocking_poses": blockers[:6],
        }

    return {
        "feasible": False,
        "delta": None,
        "gain_sum": gain_sum,
        "unconstrained_gain": g_un if ok_un else 0.0,
        "reason": "opposing_buried_pose_weights",
        "blocking_poses": [],
    }


def solve_group_float_relax_lp(
    ctrl_sd_g,
    ctrl_norm_g,
    w_mat,
    freeze_x,
    *,
    tier3_mask=None,
    inside_eps=INSIDE_EPS,
    margin_buf=CLEAR_MARGIN_BUF,
    worse_depth=WORSE_DEPTH,
    float_margin=1.5,
    float_target=FLOAT_RELAX_TARGET,
    step_bound=STEP_BOUND_DEFAULT,
    pose_step_cap=POSE_STEP_CAP_DEFAULT,
    outward_limit=0.05,
    min_gain=MIN_GAIN,
):
    """Maximize inward pull-back of excessive floating vertices inside strict no-harm guards."""
    p_cnt, m_cnt = ctrl_sd_g.shape
    k_cnt = w_mat.shape[1]
    t3 = np.zeros(p_cnt, dtype=bool) if tier3_mask is None else np.asarray(tier3_mask, dtype=bool)

    float_targets = []
    guard_rows = []
    for pi in range(p_cnt):
        if np.max(np.abs(w_mat[pi])) <= 1e-12:
            continue
        for mi in range(m_cnt):
            sd = float(ctrl_sd_g[pi, mi])
            if not np.isfinite(sd):
                continue
            guard_rows.append((pi, mi, sd, bool(t3[pi])))
            if (not t3[pi]) and sd > float_margin:
                float_targets.append((pi, mi, sd))

    if not float_targets or k_cnt == 0:
        return None, 0.0

    r_cnt = len(float_targets)
    n_delta = 3 * k_cnt
    n_vars = 2 * n_delta + r_cnt

    c = np.zeros(n_vars, dtype=np.float64)
    c[:2 * n_delta] = 1e-3
    c[2 * n_delta:] = -1.0  # maximize inward float reduction

    bounds = [(0.0, float(step_bound))] * (2 * n_delta)
    if freeze_x:
        for si in range(k_cnt):
            bounds[3 * si] = (0.0, 0.0)
            bounds[n_delta + 3 * si] = (0.0, 0.0)
    for _, _, sd in float_targets:
        bounds.append((0.0, max(0.0, sd - float(float_target))))

    a_rows = []
    b_rhs = []

    # 1. Inward float pull-back: r_k <= -(row @ delta)  =>  row @ delta + r_k <= 0
    for rk, (pi, mi, _sd) in enumerate(float_targets):
        rvec = _build_pose_normal_row(w_mat[pi], ctrl_norm_g[pi, mi], freeze_x)
        row_r = np.zeros(n_vars, dtype=np.float64)
        row_r[:n_delta] = rvec
        row_r[n_delta:2 * n_delta] = -rvec
        row_r[2 * n_delta + rk] = 1.0
        a_rows.append(row_r)
        b_rhs.append(0.0)

    # 2. All-guard strict no-harm constraints
    for pi, mi, sd, is_t3 in guard_rows:
        rvec = _build_pose_normal_row(w_mat[pi], ctrl_norm_g[pi, mi], freeze_x)
        row_nh = np.zeros(n_vars, dtype=np.float64)
        row_nh[:n_delta] = -rvec
        row_nh[n_delta:2 * n_delta] = rvec
        if sd >= inside_eps:
            keep_floor = max(
                inside_eps + margin_buf,
                0.10 if (not is_t3 and sd > 0.10) else inside_eps + margin_buf,
            )
            a_rows.append(row_nh)
            b_rhs.append(max(0.0, sd - keep_floor))
        else:
            # Do not deepen any already-buried pose
            a_rows.append(row_nh)
            b_rhs.append(0.0 if not is_t3 else max(0.0, float(worse_depth) - 0.005))

        if (not is_t3) and sd > 0.15:
            row_out = np.zeros(n_vars, dtype=np.float64)
            row_out[:n_delta] = rvec
            row_out[n_delta:2 * n_delta] = -rvec
            a_rows.append(row_out)
            b_rhs.append(float(outward_limit))

    # 3. Pose cap
    for pi in range(p_cnt):
        w_row = w_mat[pi]
        if np.max(np.abs(w_row)) <= 1e-12:
            continue
        start_ax = 1 if freeze_x else 0
        for ax in range(start_ax, 3):
            pvec = np.zeros(n_delta, dtype=np.float64)
            for si in range(k_cnt):
                pvec[3 * si + ax] = float(w_row[si])
            for sign in (1.0, -1.0):
                row_cap = np.zeros(n_vars, dtype=np.float64)
                row_cap[:n_delta] = sign * pvec
                row_cap[n_delta:2 * n_delta] = -sign * pvec
                a_rows.append(row_cap)
                b_rhs.append(float(pose_step_cap))

    res = linprog(c, A_ub=np.asarray(a_rows, dtype=np.float64), b_ub=np.asarray(b_rhs, dtype=np.float64), bounds=bounds, method="highs")
    if not res.success or not np.isfinite(res.x).all():
        return None, 0.0
    x = res.x
    delta = (x[:n_delta] - x[n_delta:2 * n_delta]).reshape(k_cnt, 3)
    relax_sum = float(np.sum(x[2 * n_delta:]))
    if relax_sum < min_gain or float(np.max(np.abs(delta))) <= 1e-6:
        return None, 0.0
    return delta, relax_sum


def _edge_ceiling_len(rest_len, ctrl_len, *, min_len, min_ratio, floor, max_stretch=4.0, edge_slack=0.0):
    """Return allowed posed edge ceiling: never creates a new spike edge; optional slack only on already-over-limit edges."""
    spike_lim = max(float(min_len), float(min_ratio) * max(rest_len, float(floor)))
    base_lim = min(spike_lim, max(rest_len + float(max_stretch), float(max_stretch)))
    if ctrl_len <= base_lim:
        return base_lim, spike_lim
    if edge_slack <= 0.0:
        return ctrl_len, spike_lim
    slack_lim = ctrl_len + float(edge_slack)
    if ctrl_len <= spike_lim:
        return min(slack_lim, spike_lim), spike_lim
    return slack_lim, spike_lim


def _build_group_edge_constraints(
    rest_verts,
    base_posed_by_pose,
    ctrl_posed_by_pose,
    members,
    incident_edges,
    *,
    min_len,
    min_ratio,
    floor,
    max_stretch=4.0,
    edge_slack=0.0,
    lookahead=0.15,
):
    """Build linearized non-growth half-space rows for incident edges near or above their ceiling."""
    if not incident_edges:
        return []
    member_set = set(int(m) for m in members.tolist())
    constraints = []
    for u, v in incident_edges:
        u_in = u in member_set
        v_in = v in member_set
        if u_in == v_in:
            continue
        rest_len = float(np.linalg.norm(rest_verts[u] - rest_verts[v]))
        sign = 1.0 if u_in else -1.0
        for pi in range(len(base_posed_by_pose)):
            bp = base_posed_by_pose[pi]
            cp = ctrl_posed_by_pose[pi]
            ctrl_len = float(np.linalg.norm(cp[u] - cp[v]))
            ceil_lim, _ = _edge_ceiling_len(
                rest_len, ctrl_len,
                min_len=min_len, min_ratio=min_ratio, floor=floor,
                max_stretch=max_stretch, edge_slack=edge_slack,
            )
            vec = sign * (bp[u] - bp[v])
            cur_len = float(np.linalg.norm(vec))
            if cur_len < max(1e-6, ceil_lim - float(lookahead)):
                continue
            budget = max(0.0, ceil_lim - cur_len)
            constraints.append((pi, vec / cur_len, budget))
    return constraints


def _find_edge_safety_violation(
    rest_verts,
    cand_group_posed_by_pose,
    base_posed_by_pose,
    ctrl_posed_by_pose,
    members,
    incident_edges,
    *,
    min_len,
    min_ratio,
    floor,
    max_stretch=4.0,
    edge_slack=0.0,
):
    """Return None if safe, else dict describing the first edge violating spike/stretch ceilings."""
    if not incident_edges:
        return None
    member_set = set(int(m) for m in members.tolist())
    m_pos = {int(m): idx for idx, m in enumerate(members.tolist())}
    for pi, grp_pts in enumerate(cand_group_posed_by_pose):
        base_p = base_posed_by_pose[pi]
        ctrl_p = ctrl_posed_by_pose[pi]
        for u, v in incident_edges:
            pu = grp_pts[m_pos[u]] if u in member_set else base_p[u]
            pv = grp_pts[m_pos[v]] if v in member_set else base_p[v]
            cand_len = float(np.linalg.norm(pu - pv))
            ctrl_len = float(np.linalg.norm(ctrl_p[u] - ctrl_p[v]))
            if cand_len <= ctrl_len + 1e-6:
                continue
            rest_len = float(np.linalg.norm(rest_verts[u] - rest_verts[v]))
            ceil_lim, spike_lim = _edge_ceiling_len(
                rest_len, ctrl_len,
                min_len=min_len, min_ratio=min_ratio, floor=floor,
                max_stretch=max_stretch, edge_slack=edge_slack,
            )
            if cand_len > ceil_lim + 1e-5:
                return {
                    "pose_idx": pi,
                    "edge": [int(u), int(v)],
                    "rest_len": round(rest_len, 4),
                    "ctrl_len": round(ctrl_len, 4),
                    "cand_len": round(cand_len, 4),
                    "ceil_lim": round(ceil_lim, 4),
                    "spike_lim": round(spike_lim, 4),
                }
    return None


def _edge_safety_ok(
    rest_verts,
    cand_group_posed_by_pose,
    base_posed_by_pose,
    ctrl_posed_by_pose,
    members,
    incident_edges,
    *,
    min_len,
    min_ratio,
    floor,
    max_stretch=4.0,
    edge_slack=0.0,
):
    """Ensure local group edits do not introduce new spike-threshold or >4u stretch edges."""
    return (
        _find_edge_safety_violation(
            rest_verts,
            cand_group_posed_by_pose,
            base_posed_by_pose,
            ctrl_posed_by_pose,
            members,
            incident_edges,
            min_len=min_len,
            min_ratio=min_ratio,
            floor=floor,
            max_stretch=max_stretch,
            edge_slack=edge_slack,
        )
        is None
    )


def _worst_nh_witness(members, before_sd, cand_sd, inside_eps=INSIDE_EPS, worse_depth=WORSE_DEPTH):
    ok = ube_bc.vertex_no_harm_ok(before_sd, cand_sd, inside_eps=inside_eps, worse_depth=worse_depth)
    bad_pos = np.flatnonzero(~ok)
    if len(bad_pos) == 0:
        return None
    drop = before_sd[bad_pos] - cand_sd[bad_pos]
    pick = int(bad_pos[int(np.argmax(drop))])
    return {
        "vid": int(members[pick]),
        "before_sd": round(float(before_sd[pick]), 4),
        "after_sd": round(float(cand_sd[pick]), 4),
    }


def _commit_group_nonlinear(
    metrics_mod,
    rest_verts,
    members,
    incident_edges,
    sliders,
    slider_delta,
    base_fields,
    base_sd_by_pose,
    base_norm_by_pose,
    base_posed_by_pose,
    ctrl_sd_by_pose,
    ctrl_posed_by_pose,
    guards,
    pose_surfs,
    w_mat,
    *,
    tier3_mask=None,
    eps=0.05,
    inside_eps=INSIDE_EPS,
    worse_depth=WORSE_DEPTH,
    check_buried_gain=True,
    check_float_gain=False,
    float_margin=1.5,
    alphas=ALPHAS,
    edge_slack=0.0,
    diag_out=None,
):
    """Verify exact nonlinear signed-distance + edge stretch across all guards before committing."""
    member_arr = np.asarray(members, dtype=np.int32)
    p_cnt = len(guards)
    t3 = np.zeros(p_cnt, dtype=bool) if tier3_mask is None else np.asarray(tier3_mask, dtype=bool)
    last_reject = {"reason": "nl_unknown", "vid": int(member_arr[0])}

    for alpha in alphas:
        scaled = alpha * slider_delta
        # Never zero out an entire existing non-empty slider field block (breaks sparse OSD encode)
        empties_existing = False
        empty_slider = None
        for si, sname in enumerate(sliders):
            dv = scaled[si]
            if float(np.max(np.abs(dv))) <= 1e-12:
                continue
            cur_f = base_fields[sname]
            if np.any(cur_f != 0):
                trial_f = cur_f.astype(np.float64).copy()
                trial_f[member_arr] += dv[None, :]
                if float(np.max(np.abs(trial_f))) <= 2e-3:
                    empties_existing = True
                    empty_slider = sname
                    break
        if empties_existing:
            last_reject = {"reason": "nl_empty", "alpha": float(alpha), "vid": int(member_arr[0]), "slider": empty_slider}
            continue

        ok_all = True
        new_sds = []
        new_tris = []
        cand_posed_g = []
        cur_buried_def = 0.0
        new_buried_def = 0.0
        cur_float_sum = 0.0
        new_float_sum = 0.0

        for pi in range(p_cnt):
            d_pose = w_mat[pi] @ scaled
            cand_pts = base_posed_by_pose[pi][member_arr] + d_pose[None, :]
            cand_posed_g.append(cand_pts)
            q = metrics_mod.query_signed_distance(cand_pts, pose_surfs[guards[pi]["pose_key"]], eps=eps)
            cand_sd = np.asarray(q["signed_dist"], dtype=np.float64)
            base_sd = base_sd_by_pose[pi][member_arr]
            ctrl_sd = ctrl_sd_by_pose[pi][member_arr]

            # Must pass strict no-harm vs BOTH control and current progressive base
            nh_ctrl = ube_bc.evaluate_pose_no_harm(ctrl_sd, cand_sd, inside_eps=inside_eps, worse_depth=worse_depth)
            if not nh_ctrl["passed"]:
                ok_all = False
                w_info = _worst_nh_witness(member_arr, ctrl_sd, cand_sd, inside_eps=inside_eps, worse_depth=worse_depth) or {}
                last_reject = {
                    "reason": "nl_nh_ctrl",
                    "alpha": float(alpha),
                    "pose": guards[pi]["pose_key"],
                    "is_tier3": bool(t3[pi]),
                    "vid": w_info.get("vid", int(member_arr[0])),
                    "before_sd": w_info.get("before_sd"),
                    "after_sd": w_info.get("after_sd"),
                }
                break
            nh_base = ube_bc.evaluate_pose_no_harm(base_sd, cand_sd, inside_eps=inside_eps, worse_depth=worse_depth)
            if not nh_base["passed"]:
                ok_all = False
                w_info = _worst_nh_witness(member_arr, base_sd, cand_sd, inside_eps=inside_eps, worse_depth=worse_depth) or {}
                last_reject = {
                    "reason": "nl_nh_base",
                    "alpha": float(alpha),
                    "pose": guards[pi]["pose_key"],
                    "is_tier3": bool(t3[pi]),
                    "vid": w_info.get("vid", int(member_arr[0])),
                    "before_sd": w_info.get("before_sd"),
                    "after_sd": w_info.get("after_sd"),
                }
                break

            if not t3[pi]:
                b_m = base_sd < inside_eps
                if np.any(b_m):
                    cur_buried_def += float(np.sum(np.maximum(0.0, TARGET_CLEAR - base_sd[b_m])))
                    new_buried_def += float(np.sum(np.maximum(0.0, TARGET_CLEAR - cand_sd[b_m])))
                f_m = base_sd > float_margin
                if np.any(f_m):
                    cur_float_sum += float(np.sum(base_sd[f_m] - FLOAT_RELAX_TARGET))
                    new_float_sum += float(np.sum(np.maximum(0.0, cand_sd[f_m] - FLOAT_RELAX_TARGET)))
            new_sds.append(cand_sd)
            new_tris.append(np.asarray(q["nearest_tri"], dtype=np.int32))

        if not ok_all:
            continue

        if check_buried_gain and new_buried_def >= cur_buried_def - 1e-4:
            last_reject = {
                "reason": "nl_no_gain",
                "alpha": float(alpha),
                "vid": int(member_arr[0]),
                "cur_def": round(cur_buried_def, 5),
                "new_def": round(new_buried_def, 5),
            }
            continue
        if check_float_gain and new_float_sum >= cur_float_sum - 1e-4:
            last_reject = {
                "reason": "nl_no_float_gain",
                "alpha": float(alpha),
                "vid": int(member_arr[0]),
                "cur_float": round(cur_float_sum, 5),
                "new_float": round(new_float_sum, 5),
            }
            continue

        edge_bad = _find_edge_safety_violation(
            rest_verts,
            cand_posed_g,
            base_posed_by_pose,
            ctrl_posed_by_pose,
            member_arr,
            incident_edges,
            min_len=metrics_mod.SPIKE_MIN_LEN,
            min_ratio=metrics_mod.SPIKE_MIN_RATIO,
            floor=metrics_mod.SPIKE_REST_FLOOR,
            edge_slack=edge_slack,
        )
        if edge_bad is not None:
            e_pi = int(edge_bad.pop("pose_idx"))
            last_reject = {
                "reason": "nl_edge",
                "alpha": float(alpha),
                "vid": int(member_arr[0]),
                "pose": guards[e_pi]["pose_key"],
                **edge_bad,
            }
            continue

        # Commit alpha * scaled into base_fields, base_sd_by_pose, base_norm_by_pose, base_posed_by_pose
        for si, sname in enumerate(sliders):
            dv = scaled[si]
            if float(np.max(np.abs(dv))) > 1e-12:
                base_fields[sname][member_arr] = (
                    base_fields[sname][member_arr].astype(np.float64) + dv[None, :]
                ).astype(base_fields[sname].dtype)
        for pi in range(p_cnt):
            base_sd_by_pose[pi][member_arr] = new_sds[pi]
            base_posed_by_pose[pi][member_arr] = cand_posed_g[pi]
            base_norm_by_pose[pi][member_arr] = surface_outward_normals(
                metrics_mod, cand_posed_g[pi], pose_surfs[guards[pi]["pose_key"]], new_tris[pi]
            )
        if diag_out is not None:
            diag_out.clear()
            diag_out["accepted_alpha"] = float(alpha)
        return alpha

    if diag_out is not None:
        diag_out.clear()
        diag_out.update(last_reject)
    return 0.0


def run_stage4_active_set(
    metrics_mod,
    rest_verts,
    tris,
    disk_fields,
    editable_sliders,
    excluded_sliders,
    locked_mask,
    freeze_x_mask,
    guards,
    pose_surfs,
    stack_fn,
    *,
    topo=None,
    binding=None,
    follow_couples=None,
    eps=0.05,
    float_margin=1.5,
    relax_float=False,
    max_rounds=2,
    edge_lp_guard=False,
    edge_slack=0.0,
):
    """Run bounded multi-preset Stage 4 Technique A solver on serialized disk fields."""
    n_verts = len(rest_verts)
    pose_keys = [g["pose_key"] for g in guards]
    p_cnt = len(guards)

    active_sliders = sorted(
        s for s in editable_sliders
        if s in disk_fields and s not in excluded_sliders
        and any(abs(float(g["weights"].get(s, 0.0))) > 1e-6 for g in guards)
    )
    tier3_mask = np.array(
        [
            pk.startswith("Tier3:") or any(abs(float(guards[pi]["weights"].get(s, 0.0))) > 1e-6 for s in excluded_sliders)
            for pi, pk in enumerate(pose_keys)
        ],
        dtype=bool,
    )
    w_mat = np.array(
        [[float(g["weights"].get(s, 0.0)) for s in active_sliders] for g in guards],
        dtype=np.float64,
    )

    groups, roots = ube_bc.build_coupled_groups(n_verts, topo=topo, binding=binding, follow_couples=follow_couples)

    # Precompute incident edges per vertex for fast local stretch checks
    adj_edges = [[] for _ in range(n_verts)]
    if len(tris):
        eu, ev = metrics_mod.unique_edges(tris)
        for u, v in zip(eu.tolist(), ev.tolist()):
            adj_edges[u].append((u, v))
            adj_edges[v].append((u, v))

    # Baseline posed coordinates and signed distances
    ctrl_posed = [
        rest_verts + np.asarray(stack_fn(disk_fields, g["weights"], rest_verts), dtype=np.float64)
        for g in guards
    ]
    ctrl_sd = []
    ctrl_norm = []
    for pi, pk in enumerate(pose_keys):
        surf = pose_surfs[pk]
        q = metrics_mod.query_signed_distance(ctrl_posed[pi], surf, eps=eps)
        ctrl_sd.append(np.asarray(q["signed_dist"], dtype=np.float64))
        ctrl_norm.append(surface_outward_normals(metrics_mod, ctrl_posed[pi], surf, q["nearest_tri"]))

    work_fields = {k: v.copy() for k, v in disk_fields.items()}
    work_posed = [p.copy() for p in ctrl_posed]
    work_sd = [s.copy() for s in ctrl_sd]
    work_norm = [n.copy() for n in ctrl_norm]

    infeas_counts = {
        "locked_or_zapped": 0,
        "tier3_only_burial": 0,
        "zero_active_slider_weight": 0,
        "blocked_by_tier3_guard": 0,
        "blocked_by_other_preset_clearance": 0,
        "blocked_by_edge_lp_guard": 0,
        "opposing_buried_pose_weights": 0,
        "nonlinear_rejected": 0,
    }
    infeas_examples = []
    nl_reject_reasons = {}
    nl_reject_examples = []
    solved_groups = 0
    subquarter_commits = 0
    buried_groups_total = 0

    for rnd in range(int(max_rounds)):
        work_sd_arr = np.stack(work_sd, axis=0)
        any_buried = np.any(work_sd_arr < INSIDE_EPS, axis=0)
        buried_roots = sorted({int(roots[vi]) for vi in np.flatnonzero(any_buried)})
        if rnd == 0:
            buried_groups_total = len(buried_roots)
        round_commits = 0

        for r in buried_roots:
            members = groups[r]
            sd_g = np.stack([s[members] for s in work_sd], axis=0)
            has_non_t3_burial = bool(np.any(sd_g[~tier3_mask] < INSIDE_EPS))
            if rnd == 0:
                if bool(np.any(locked_mask[members])):
                    infeas_counts["locked_or_zapped"] += 1
                    if len(infeas_examples) < 10:
                        infeas_examples.append({"vid": int(members[0]), "reason": "locked_or_zapped", "worst_sd": round(float(sd_g.min()), 4)})
                    continue
                if not has_non_t3_burial:
                    infeas_counts["tier3_only_burial"] += 1
                    continue
            else:
                if bool(np.any(locked_mask[members])) or not has_non_t3_burial:
                    continue

            # Check slider support in buried non-tier3 poses
            buried_poses = np.any(sd_g < INSIDE_EPS, axis=1) & (~tier3_mask)
            if len(active_sliders) == 0 or float(np.max(np.abs(w_mat[buried_poses]))) <= 1e-6:
                if rnd == 0:
                    infeas_counts["zero_active_slider_weight"] += 1
                continue

            inc_edges = sorted({e for m in members.tolist() for e in adj_edges[m]})
            e_cons = (
                _build_group_edge_constraints(
                    rest_verts, work_posed, ctrl_posed, members, inc_edges,
                    min_len=metrics_mod.SPIKE_MIN_LEN,
                    min_ratio=metrics_mod.SPIKE_MIN_RATIO,
                    floor=metrics_mod.SPIKE_REST_FLOOR,
                    edge_slack=edge_slack,
                )
                if edge_lp_guard
                else None
            )
            norm_g = np.stack([n[members] for n in work_norm], axis=0)
            freeze_g = bool(np.any(freeze_x_mask[members]))
            lp_res = solve_group_clear_lp(
                sd_g, norm_g, pose_keys, w_mat, freeze_g,
                tier3_mask=tier3_mask, float_margin=float_margin,
                edge_constraints=e_cons,
            )
            if not lp_res["feasible"]:
                if rnd == 0:
                    reason = lp_res["reason"]
                    infeas_counts[reason] = infeas_counts.get(reason, 0) + 1
                    if len(infeas_examples) < 12:
                        infeas_examples.append({
                            "vid": int(members[0]),
                            "reason": reason,
                            "worst_sd": round(float(sd_g.min()), 4),
                            "blocking_poses": lp_res.get("blocking_poses", []),
                        })
                continue

            nl_diag = {}
            alpha = _commit_group_nonlinear(
                metrics_mod, rest_verts, members, inc_edges, active_sliders, lp_res["delta"],
                work_fields, work_sd, work_norm, work_posed, ctrl_sd, ctrl_posed, guards, pose_surfs, w_mat,
                tier3_mask=tier3_mask, eps=eps, check_buried_gain=True, check_float_gain=False,
                float_margin=float_margin, edge_slack=edge_slack, diag_out=nl_diag,
            )
            if alpha > 0.0:
                solved_groups += 1
                round_commits += 1
                if alpha < 0.25 - 1e-9:
                    subquarter_commits += 1
            elif rnd == 0:
                infeas_counts["nonlinear_rejected"] += 1
                r_key = str(nl_diag.get("reason", "nl_unknown"))
                nl_reject_reasons[r_key] = nl_reject_reasons.get(r_key, 0) + 1
                if len(nl_reject_examples) < 10:
                    nl_reject_examples.append({
                        "group_vid": int(members[0]),
                        "group_size": int(len(members)),
                        "worst_sd": round(float(sd_g[~tier3_mask].min()), 4),
                        "lp_gain": round(float(lp_res.get("gain_sum", 0.0)), 4),
                        **nl_diag,
                    })

        if round_commits == 0:
            break

    float_relaxed_groups = 0
    if relax_float and len(active_sliders) > 0:
        work_sd_arr = np.stack(work_sd, axis=0)
        any_float = np.any(work_sd_arr[~tier3_mask] > float_margin, axis=0)
        float_roots = sorted({int(roots[vi]) for vi in np.flatnonzero(any_float)})
        for r in float_roots:
            members = groups[r]
            if bool(np.any(locked_mask[members])):
                continue
            sd_g = np.stack([s[members] for s in work_sd], axis=0)
            norm_g = np.stack([n[members] for n in work_norm], axis=0)
            freeze_g = bool(np.any(freeze_x_mask[members]))
            delta_f, _ = solve_group_float_relax_lp(
                sd_g, norm_g, w_mat, freeze_g,
                tier3_mask=tier3_mask, float_margin=float_margin,
            )
            if delta_f is None:
                continue
            inc_edges = sorted({e for m in members.tolist() for e in adj_edges[m]})
            alpha = _commit_group_nonlinear(
                metrics_mod, rest_verts, members, inc_edges, active_sliders, delta_f,
                work_fields, work_sd, work_norm, work_posed, ctrl_sd, ctrl_posed, guards, pose_surfs, w_mat,
                tier3_mask=tier3_mask, eps=eps, check_buried_gain=False, check_float_gain=True,
                float_margin=float_margin,
            )
            if alpha > 0.0:
                float_relaxed_groups += 1

    changed_sliders = sum(1 for s in active_sliders if not np.array_equal(work_fields[s], disk_fields[s]))
    return work_fields, {
        "active_sliders": len(active_sliders),
        "changed_sliders": int(changed_sliders),
        "buried_groups_total": int(buried_groups_total),
        "solved_group_commits": int(solved_groups),
        "subquarter_commits": int(subquarter_commits),
        "float_relaxed_groups": int(float_relaxed_groups),
        "infeasibility_counts": infeas_counts,
        "infeasibility_examples": infeas_examples,
        "nl_reject_reasons": nl_reject_reasons,
        "nl_reject_examples": nl_reject_examples,
    }


def _compute_lock_and_freeze(probe, converter, morph, state):
    """Build strict vertex locks (including zaps, inactive, rest-inside, and MorphEngine locks)."""
    capture = state["capture"]
    cloth = state["cloth"]
    body = state["body"]
    rest_verts = cloth["v"]
    tris = cloth["t_active"]
    n = len(rest_verts)

    masks = probe.lock_masks(capture["engine"], capture["pre_sg"])
    freeze_x = masks.pop("front_chest", np.zeros(n, dtype=bool))
    for k in ("seam", "tube"):
        masks.pop(k, None)
    locked = np.logical_or.reduce(list(masks.values())) if masks else np.zeros(n, dtype=bool)
    locked = locked.copy() | np.asarray(cloth["zap"], dtype=bool)
    active_idx = np.unique(tris.ravel()) if len(tris) else np.zeros(0, dtype=np.int32)
    inactive = np.ones(n, dtype=bool)
    inactive[active_idx] = False
    locked |= inactive

    rest_surf = probe.Metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    ref = capture["ref"]
    ref_surf = probe.Metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    for surf in (rest_surf, ref_surf):
        inside = probe.Metrics.query_signed_distance(rest_verts, surf)["signed_dist"] < INSIDE_EPS
        locked |= inside
    return locked, freeze_x


def run_capture(folder, verify_zaps, archived_selection, *, allow_non_c2=False, include_float_arm=True):
    import ws5_native_context
    import ws5_quality_review as quality
    import ws5_upstream

    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    converter, morph, metrics_mod = probe.Converter, probe.MorphEngine, probe.Metrics
    actual_cfg = ube_bc.check_canary2_config(converter, morph, allow_non_c2=allow_non_c2)

    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} failed replay parity")

    target = identity["target"]
    sname = target["shape"]
    sset = target["slidersets"][0] if target.get("slidersets") else ""
    cloth = state["cloth"]
    body = state["body"]
    scoring = state["scoring"]
    capture = state["capture"]
    guards = capture["guards"]
    rest_verts = cloth["v"].astype(np.float64)
    tris = cloth["t_active"]
    editable = set(capture["editable"])
    excluded = set(ws5_native_context.tier3_sliders(capture["stress"]))

    ctrl_replayed, ctrl_stats = ube_bc.replay_arm(converter, morph, metrics_mod, state, arm="control")
    ws5_upstream.require_parity(ctrl_replayed, capture["legacy"])
    ctrl_fields, ctrl_mat = ube_bc.materialize_candidate_fields(
        ws5_native_context, state, morph, ctrl_replayed
    )
    ube_bc.require_disk_parity(ctrl_fields, cloth["fields"], label=f"{sname}:control")

    all_sliders = set(ctrl_fields)
    for spec in guards:
        all_sliders.update(spec["weights"])
    orig_fields = matched_diag._load_orig_fields_for_target(
        converter, probe.Bench, target["osp"], sset, sname,
        len(rest_verts), cloth["xf"], sorted(all_sliders),
    )

    rest_surf = metrics_mod.prepare_body_surface(body.base_verts, body.base_tri_arr)
    pose_surfs = {
        spec["pose_key"]: metrics_mod.prepare_body_surface(
            body.base_verts + morph.stack_weighted_deltas(body.body_eval_deltas, spec["weights"], body.base_verts),
            body.base_tri_arr,
        )
        for spec in guards
    }
    eps_val = float(scoring.get("eps", metrics_mod.DEFAULT_VISIBILITY_EPS))
    eps_rest_val = float(scoring.get("eps_rest", metrics_mod.DEFAULT_EPS_REST))
    contact_r_val = float(scoring.get("contact_r", metrics_mod.DEFAULT_CONTACT_R))
    float_margin_val = float(scoring.get("float_margin", metrics_mod.DEFAULT_FLOAT_MARGIN))
    exclude_overhang_val = bool(scoring.get("exclude_overhang", True))
    overhang_dz_val = float(scoring.get("overhang_dz", metrics_mod.DEFAULT_OVERHANG_DZ))

    def score_fields(fields):
        return matched_diag.score_matched_poses(
            metrics_mod, rest_verts, tris,
            fields, orig_fields, rest_surf, guards, pose_surfs,
            morph.stack_weighted_deltas,
            eps=eps_val, eps_rest=eps_rest_val,
            contact_r=contact_r_val, float_margin=float_margin_val,
            exclude_overhang=exclude_overhang_val, overhang_dz=overhang_dz_val,
        )

    guard_keys = [spec["pose_key"] for spec in guards]
    focus_specs = matched_diag._match_pose_specs(guards, matched_diag.FOUR_ENDPOINTS)
    focus_poses = [spec["pose_key"] for spec in focus_specs]

    ctrl_scores = score_fields(ctrl_fields)
    ctrl_sd = {
        spec["pose_key"]: metrics_mod.query_signed_distance(
            rest_verts + morph.stack_weighted_deltas(ctrl_fields, spec["weights"], rest_verts),
            pose_surfs[spec["pose_key"]],
            eps=eps_val,
        )["signed_dist"]
        for spec in guards
    }
    ctrl_sum = ube_bc._summarize_guard_panel(ctrl_scores)

    arm_reports = {
        "control": {
            "seconds": round(perf_counter() - started, 3),
            "disk_parity_verified": True,
            "materialization": ctrl_mat,
            "summary": ctrl_sum,
            "matched_poses": {pk: ctrl_scores[pk] for pk in focus_poses if pk in ctrl_scores},
            "no_harm_vs_control": {
                "passed": True,
                "newly_buried_verts": 0,
                "deepened_verts": 0,
                "lost_meas_verts": 0,
                "resolved_buried_occ": 0,
                "unique_harmed_verts": 0,
                "unique_resolved_buried_verts": 0,
            },
            "shape_guard_passed": True,
            "solver_stats": {"changed_sliders": 0},
        }
    }

    locked_mask, freeze_x_mask = _compute_lock_and_freeze(probe, converter, morph, state)
    pre_sg = capture["pre_sg"]
    follow_couples = capture["engine"]._get_tube_couples(
        pre_sg.verts, pre_sg.topo, pre_sg.binding, pre_sg.normals
    )

    def materialize_edited_disk(edited_disk):
        # Pass edited fields via capture["legacy"] override only on changed sliders
        synth_replayed = dict(ctrl_replayed)
        for sname_k, arr in edited_disk.items():
            if sname_k in editable and sname_k not in excluded and not np.array_equal(arr, ctrl_fields[sname_k]):
                synth_replayed[sname_k] = arr
        return ube_bc.materialize_candidate_fields(ws5_native_context, state, morph, synth_replayed)

    def run_arm(name, *, relax_float, edge_lp_guard=False, edge_slack=0.0):
        t0 = perf_counter()
        edited_disk, solver_stats = run_stage4_active_set(
            metrics_mod,
            rest_verts,
            tris,
            ctrl_fields,
            editable,
            excluded,
            locked_mask,
            freeze_x_mask,
            guards,
            pose_surfs,
            morph.stack_weighted_deltas,
            topo=pre_sg.topo,
            binding=pre_sg.binding,
            follow_couples=follow_couples,
            eps=eps_val,
            float_margin=float_margin_val,
            relax_float=relax_float,
            edge_lp_guard=edge_lp_guard,
            edge_slack=edge_slack,
        )
        mat_fields, mat_info = materialize_edited_disk(edited_disk)
        arm_scores = score_fields(mat_fields)
        arm_sd = {
            spec["pose_key"]: metrics_mod.query_signed_distance(
                rest_verts + morph.stack_weighted_deltas(mat_fields, spec["weights"], rest_verts),
                pose_surfs[spec["pose_key"]],
                eps=eps_val,
            )["signed_dist"]
            for spec in guards
        }
        no_harm = ube_bc.evaluate_shape_no_harm_detailed(
            ctrl_sd, arm_sd, ctrl_scores, arm_scores, guard_keys
        )
        arm_sum = ube_bc._summarize_guard_panel(arm_scores)
        arm_reports[name] = {
            "seconds": round(perf_counter() - t0, 3),
            "disk_parity_verified": True,
            "materialization": mat_info,
            "summary": arm_sum,
            "delta_vs_control": {k: arm_sum["totals"][k] - ctrl_sum["totals"][k] for k in ube_bc.SUM_KEYS},
            "matched_poses": {pk: arm_scores[pk] for pk in focus_poses if pk in arm_scores},
            "no_harm_vs_control": no_harm,
            "shape_guard_passed": no_harm["passed"],
            "solver_stats": solver_stats,
        }

    run_arm("a_clear", relax_float=False, edge_lp_guard=False, edge_slack=0.0)
    run_arm("a_clr_lp", relax_float=False, edge_lp_guard=True, edge_slack=0.0)
    run_arm("a_clr_sl", relax_float=False, edge_lp_guard=True, edge_slack=0.05)
    if include_float_arm:
        run_arm("a_full", relax_float=True, edge_lp_guard=True, edge_slack=0.05)

    return {
        "capture": folder.name,
        "shape": sname,
        "sliderset": sset,
        "config": actual_cfg,
        "scoring_mode": "serialized_materialized_disk",
        "guard_count": len(guards),
        "zaps": zaps,
        "seconds": round(perf_counter() - started, 3),
        "peak_rss_bytes": ube_bc.peak_rss_bytes(),
        "arms": arm_reports,
    }


def print_report(results, arm_order):
    print("=== Stage 4 Multi-Preset Active-Set Screen (Serialized Materialized Disk Parity) ===")
    hdr = (
        f"{'Shape':18} {'Arm':8} | {'Chg':>3} {'Slv':>4} {'FlR':>4} | "
        f"{'Spk':>5} {'Poke':>5} {'PenT':>5} {'Fold':>5} {'Smear':>5} {'Crsh':>4} {'Float':>5} | "
        f"{'Peak':>5} {'NewB':>4} {'Deep':>4} {'Lost':>4} {'Resv':>4} {'UniqR':>5} {'Guard':>5}"
    )
    print(hdr)
    print("-" * len(hdr))
    infeas_lines = []
    for item in results:
        for arm in arm_order:
            if arm not in item["arms"]:
                continue
            r = item["arms"][arm]
            t = r["summary"]["totals"]
            nh = r["no_harm_vs_control"]
            st = r.get("solver_stats", {})
            g_str = "PASS" if r["shape_guard_passed"] else "REJ"
            print(
                f"{item['shape'][:18]:18} {arm:8} | "
                f"{st.get('changed_sliders', 0):3d} {st.get('solved_group_commits', 0):4d} {st.get('float_relaxed_groups', 0):4d} | "
                f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:5d} {t['fold_tris']:5d} "
                f"{t['smear']:5d} {t['crush']:4d} {t['float_n']:5d} | "
                f"{r['summary']['peak_stretch']:5.2f} {nh['newly_buried_verts']:4d} {nh['deepened_verts']:4d} "
                f"{nh.get('lost_meas_verts', 0):4d} {nh.get('resolved_buried_occ', 0):4d} "
                f"{nh.get('unique_resolved_buried_verts', 0):5d} {g_str:>5}"
            )
            for pk, mp in r["matched_poses"].items():
                gr_str = f"{mp['grow']:6.3f}" if mp.get("grow") is not None else "   n/a"
                endpt = matched_diag.endpoint_label_for_pose(pk, source="cache")
                print(
                    f"  -> {endpt:9s} {pk:22s} float={mp['float_n']:4d} grow={gr_str} "
                    f"conf={mp['pen_confirmed']:4d} poke={mp['body_poke']:4d} spk={mp['spike_verts']:3d} "
                    f"fold={mp['fold_tris']:4d} smear={mp['smear']:4d}"
                )
            if arm in ("a_clear", "a_clr_lp", "a_clr_sl") and st.get("buried_groups_total", 0) > 0:
                infeas_lines.append((item["shape"], arm, st))

    if infeas_lines:
        print("\n=== Explicit Multi-Preset Infeasibility Breakdown ===")
        for sname, arm, st in infeas_lines:
            ic = st.get("infeasibility_counts", {})
            print(
                f"{sname[:16]:16} {arm:8} buried={st.get('buried_groups_total', 0):4d} slv={st.get('solved_group_commits', 0):4d} "
                f"(subq={st.get('subquarter_commits', 0)}) | "
                f"lock={ic.get('locked_or_zapped', 0)} t3={ic.get('tier3_only_burial', 0)} "
                f"blk_t3={ic.get('blocked_by_tier3_guard', 0)} blk_p={ic.get('blocked_by_other_preset_clearance', 0)} "
                f"blk_e={ic.get('blocked_by_edge_lp_guard', 0)} opp={ic.get('opposing_buried_pose_weights', 0)} "
                f"nl_rej={ic.get('nonlinear_rejected', 0)}"
            )
            nl_reasons = st.get("nl_reject_reasons") or {}
            if nl_reasons:
                r_str = " ".join(f"{k}={v}" for k, v in sorted(nl_reasons.items()))
                print(f"  nl_reasons: {r_str}")
            for nex in (st.get("nl_reject_examples") or [])[:4]:
                pose_s = f" pose={nex['pose']}" if nex.get("pose") else ""
                sd_s = (
                    f" sd={nex['before_sd']}->{nex['after_sd']}"
                    if nex.get("before_sd") is not None
                    else (
                        f" def={nex['cur_def']}->{nex['new_def']}"
                        if nex.get("cur_def") is not None
                        else (
                            f" edge={nex['ctrl_len']}->{nex['cand_len']}>{nex['ceil_lim']} (spk={nex.get('spike_lim')}, r={nex.get('rest_len')})"
                            if nex.get("cand_len") is not None
                            else ""
                        )
                    )
                )
                t3_s = " [T3]" if nex.get("is_tier3") else ""
                print(f"  nl_ex grp_vid={nex['group_vid']:5d} sz={nex['group_size']} vid={nex.get('vid', nex['group_vid']):5d} {nex['reason']}{t3_s}{pose_s}{sd_s}")
            if arm == "a_clear":
                for ex in (st.get("infeasibility_examples") or [])[:4]:
                    blk = ",".join(ex.get("blocking_poses") or [])
                    print(f"  ex vid={ex['vid']:5d} sd={ex['worst_sd']:+6.3f} {ex['reason']} {f'block={blk}' if blk else ''}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Stage 4 bounded multi-preset active-set screen (Technique A)")
    p.add_argument("captures", nargs="+", help="Capture run directory path(s)")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--clear-only", action="store_true", help="Only run control + a_clear / a_clr_lp / a_clr_sl (skip a_full float arm)")
    p.add_argument("--allow-non-c2-config", action="store_true")
    p.add_argument("--out", default="", help="Optional stage4_a.json output path")
    args = p.parse_args(argv)

    arm_order = ("control", "a_clear", "a_clr_lp", "a_clr_sl") if args.clear_only else ("control", "a_clear", "a_clr_lp", "a_clr_sl", "a_full")
    results = [
        run_capture(
            Path(cap),
            args.verify_zaps,
            args.archived_selection,
            allow_non_c2=args.allow_non_c2_config,
            include_float_arm=not args.clear_only,
        )
        for cap in args.captures
    ]
    print_report(results, arm_order)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_stage4_a_{ts}" / "stage4_a.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": 1,
        "peak_rss_bytes": ube_bc.peak_rss_bytes(),
        "results": results,
    }
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved Stage 4 active-set diagnostic -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
