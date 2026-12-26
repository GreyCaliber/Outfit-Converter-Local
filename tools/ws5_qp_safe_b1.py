"""B1-only constrained variant. Same objective, two passes and exact gates as ws5_qp_b1."""
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
import sys

import numpy as np
from scipy.linalg import solve_triangular
from scipy.optimize import minimize

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools import ws5_qp_b1 as qp
else:
    from . import ws5_qp_b1 as qp

asc = qp.asc


def project(mat, rhs, a, b, counts):
    """Minimize ||mat x-rhs||² with a x <= b. Zero must remain feasible."""
    qp.require(np.isfinite(a).all() and np.isfinite(b).all() and b.min() >= -1e-7,
               "Invalid linearized constraints")
    b = np.maximum(b, 0.)
    size = np.linalg.norm(a, axis=1)
    keep = size > 1e-10
    a, b = a[keep]/size[keep, None], b[keep]/size[keep]
    # QR changes the quadratic to Euclidean projection. Add violated rows until
    # the minimizer of the restricted problem satisfies the entire patch.
    q, r = np.linalg.qr(mat, mode="reduced")
    center = q.T @ rhs
    inv = solve_triangular(r, np.eye(len(r)))
    y = center.copy()
    selected = np.zeros(len(b), bool)
    for _ in range(40):
        x = inv @ y
        bad = (a @ x - b) > 1e-8
        if not bad.any():
            counts["active_rows"] += int(selected.sum())
            return x
        if not (bad & ~selected).any():
            break
        selected |= bad
        c, d = a[selected] @ inv, b[selected]
        result = minimize(lambda z: .5*np.sum((z-center)**2), np.zeros_like(y),
                          jac=lambda z: z-center, method="SLSQP",
                          constraints=dict(type="ineq", fun=lambda z: d-c@z, jac=lambda z: -c),
                          options=dict(ftol=1e-10, maxiter=100))
        if not result.success or not np.isfinite(result.x).all():
            break
        y = result.x
    counts["solver_failed"] += 1
    return np.zeros(mat.shape[1])


def triangle_margins(fc, group, n, *, restore_crease=False):
    """Local finite differences for minimum scale, live area and normal dot products."""
    topo = fc["remapped_topo"]
    pts = np.stack([p["base_u"] for p in fc["poses"]]).astype(float)
    members = group[fc["mem_grp"]]
    ia, ib = topo["pair_a"], topo["pair_b"]
    t = fc["chk_t_local"]
    floor = np.stack([np.where(p["crush_always"], asc.CRUSH_MIN_SCALE,
                               p["ref_min"]-asc.CRUSH_WORSE_EPS) for p in fc["poses"]])
    area = np.stack([p["area_alive"] for p in fc["poses"]]) * asc.TRI_VALID_AREA_POSED

    def values(x):
        def cross(tris):
            a, b, c = (x[:, col] for col in tris.T)
            return np.cross(b-a, c-a)

        a, b, c = (x[:, col] for col in t.T)
        u = (b-a)/fc["a0"][:, None]
        v = (c-a-u*fc["b0"][:, None])/fc["c0"][:, None]
        aa, bb, ab = (np.sum(z, axis=-1) for z in (u*u, v*v, u*v))
        scale = np.sqrt(np.maximum(0., .5*(aa+bb-np.hypot(aa-bb, 2*ab))))
        normal = cross(topo["tris"])
        normal /= np.maximum(np.linalg.norm(normal, axis=-1, keepdims=True), 1e-12)
        flip = np.sum(normal*topo["rest_fn"], axis=-1)
        dot = np.sum(normal[:, ia]*normal[:, ib], axis=-1)
        return scale, .5*np.linalg.norm(cross(t), axis=-1), flip, dot

    scale, area_now, flip, dot = values(pts)
    # Protect triangles that are currently on the safe side of a fold boundary.
    valid = topo["valid_rest"]
    kink = (flip[:, ia] < asc.FOLD_FLIP_DOT) | (flip[:, ib] < asc.FOLD_FLIP_DOT)
    crease_floor = np.where(topo["pair_smooth"], asc.FOLD_FLIP_DOT, -2.0)
    limit = np.where(kink & (dot >= 0.0), 0.0, crease_floor) if restore_crease else np.where(kink, 0., crease_floor)
    keep_pair = (dot >= limit) & (limit > -2.) & valid[ia] & valid[ib]
    keep_flip = valid & (flip >= asc.FOLD_FLIP_DOT)
    keep = np.hstack((np.ones_like(scale, bool), area > 0, keep_flip, keep_pair))
    slack = np.hstack((scale-floor, area_now-area, flip-asc.FOLD_FLIP_DOT, dot-limit))
    jac = np.zeros((*slack.shape, n, 3))
    h = 1e-6
    for g in range(n):
        loc = fc["mem_loc"][members == g]
        for axis in range(3):
            step = np.zeros_like(pts)
            step[:, loc, axis] = h
            jac[:, :, g, axis] = (np.hstack(values(pts+step))-np.hstack(values(pts-step)))/(2*h)
    return jac, slack, keep


def tie_margin(nearest, witness):
    """Slack and spatial gradient of Judge's distance tie for fixed triangle IDs."""
    d = np.linalg.norm(nearest, axis=1)
    w = np.linalg.norm(witness, axis=1)
    slope = np.where(d < .6, 1.25, 1.)
    grad = nearest * (slope / d)[:, None] - witness / w[:, None]
    return d + np.minimum(.35, .20 + .25*d) - w, grad


def suspect_ties(metrics, surf, points):
    """Keep one positive candidate per running suspect, choosing the largest tie slack."""
    pts = np.asarray(points, dtype=float)
    near_faces = surf.tri_tree.query(pts, k=16)[1]
    near_verts = surf.vert_tree.query(pts, k=4)[1]
    candidates = np.hstack((near_faces, surf.v_tri_map[near_verts].reshape(len(pts), -1)))
    faces = np.maximum(candidates, 0)
    corners = surf.tris[faces]
    cp, a, b, c = metrics.closest_points_on_triangles(
        pts, *(surf.verts[corners[:, :, j]] for j in range(3)))
    diff = pts[:, None, :] - cp
    dist = np.where(candidates >= 0, np.linalg.norm(diff, axis=2), np.inf)
    fn = surf.face_normals[faces]
    vn = sum(surf.vert_normals[corners[:, :, j]] * weight[..., None]
             for j, weight in enumerate((a, b, c)))
    length = np.linalg.norm(vn, axis=2, keepdims=True)
    vn = np.where(length > 1e-8, vn/np.maximum(length, 1e-8), fn)
    positive = ((np.einsum("pcj,pcj->pc", diff, vn) > .002) |
                (np.einsum("pcj,pcj->pc", diff, fn) > .002))
    pos_dist = np.where(positive, dist, np.inf)
    qp.require(np.isfinite(pos_dist.min(axis=1)).all(), "Missing positive suspect witness")
    rows = np.arange(len(pts))
    slack, grad = tie_margin(diff[rows, dist.argmin(axis=1)], diff[rows, pos_dist.argmin(axis=1)])
    qp.require(np.all(slack >= -1e-10), "Suspect witness outside distance tie")
    return slack, grad


def constraints(u, lift, group, normals, labels, sd, initial, depth, offset,
                rest, posed, ctrl, ids, inc, fc, counts, *, tie_context=None, slider_cap=.15,
                restore_crease=False):
    """Generate rows in group × pose mode × XYZ order. No C4b output enters here."""
    n, rank = int(group.max())+1, u.shape[1]
    dim = n*rank*3
    rows, limits = [], []

    def lower(jac, slack, keep):
        p, j = np.nonzero(keep)
        row = -np.einsum("igc,ir->igrc", jac[p, j], u[p]).reshape(len(p), dim)
        rows.append(row)
        limits.append(np.maximum(0., slack[p, j]))

    # Suspect and overhang transitions are discrete. Limit inward movement at
    # these vertices and leave final classification to the two exact checks.
    jac = np.zeros((*sd.shape, n, 3))
    jac[:, np.arange(len(ids)), group] = normals
    floor = np.maximum(np.where(initial == "confirmed", depth-1e-6, -.001),
                       np.where(labels == "confirmed", sd-1e-6, -.001))
    lower(jac, sd-floor, labels != "excluded")

    if tie_context is not None:
        metrics, surfs = tie_context
        suspect = labels == "suspect"
        tie_jac, slack = np.zeros_like(jac), np.zeros_like(sd)
        for i in np.flatnonzero(suspect.any(axis=1)):
            j = np.flatnonzero(suspect[i])
            slack[i, j], tie_jac[i, j, group[j]] = suspect_ties(metrics, surfs[i], posed[i, ids[j]])
        if suspect.any():
            lower(tie_jac, slack, suspect)
        counts["tie_rows"] += int(suspect.sum())

    if inc:
        a, b = np.array(inc).T
        vec = posed[:, a].astype(float)-posed[:, b]
        length = np.linalg.norm(vec, axis=-1)
        orig = np.linalg.norm(ctrl[:, a].astype(float)-ctrl[:, b], axis=-1)
        rest_len = np.linalg.norm(rest[a]-rest[b], axis=-1)
        ceiling = np.array([[min(asc._edge_ceiling_len(r, x)[0], asc._edge_ceiling_len(r, y)[0])
                             for r, x, y in zip(rest_len, now, old)]
                            for now, old in zip(length, orig)])
        lookup = np.full(len(rest), n, int)
        lookup[ids] = group
        eye = np.eye(n+1)[:, :n]
        diff = eye[lookup[b]] - eye[lookup[a]]
        unit = vec/np.maximum(length[:, :, None], 1e-12)
        lower(np.einsum("pec,eg->pegc", unit, diff), ceiling-length, length > 1e-9)
    if fc is not None:
        lower(*triangle_margins(fc, group, n, restore_crease=restore_crease))

    # Each group's slider step is shared. Intersect the residual boxes of all
    # coupled members, including any displacement already made in round one.
    slider = np.kron(np.eye(n), np.kron(lift, np.eye(3)))
    for sign in (1., -1.):
        rows.append(sign * slider)
        limits.append(np.stack([(slider_cap-sign*offset[:, group == g]).min(axis=1)
                                for g in range(n)]).ravel())
    a, b = np.vstack(rows), np.concatenate(limits)
    counts["rows"] += len(b)

    def optimize(mat, rhs, free):
        return project(mat, rhs, a[:, free.ravel()], b, counts)
    return optimize


def l5_constraints(*args, **kwargs):
    """L3 plus the independent smooth-pair crease floor."""
    return constraints(*args, **kwargs, restore_crease=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--l2", action="store_true", help="Isolate suspect groups during backtracking")
    mode.add_argument("--l3", action="store_true", help="L2 plus linearized suspect distance ties")
    mode.add_argument("--l4", action="store_true", help="L3 with a cumulative 0.50 slider cap")
    mode.add_argument("--l5", action="store_true", help="L3 with restored smooth-pair crease floor")
    mode.add_argument("--l6", action="store_true", help="L5 with a cumulative 0.50 slider cap")
    mode.add_argument("--l7", action="store_true", help="L5 with a per-pass 0.50 clearance target cap")
    mode.add_argument("--l8", action="store_true", help="L7 with a cumulative 0.50 slider cap")
    args = parser.parse_args()
    restore_crease = args.l5 or args.l6 or args.l7 or args.l8
    tie_guard = args.l3 or args.l4 or restore_crease
    isolate = args.l2 or tie_guard
    level = next((name for name in ("l2", "l3", "l4", "l5", "l6", "l7", "l8") if getattr(args, name)), "safe")
    # L5's archived driver evaluated the box in the float32 field dtype.
    cap = np.float32(.15) if args.l5 or args.l7 else .50 if args.l4 or args.l6 or args.l8 else .15
    prefix = f"ws5_qp_{level}_b1_"
    folder = qp.ROOT / ".dv_bench" / "runs" / datetime.now().strftime(prefix+"%Y%m%d_%H%M%S_%f")
    folder.mkdir()
    print(folder, flush=True)
    with (folder/"conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        status = qp.run(folder, l5_constraints if restore_crease else constraints,
                        isolate=isolate, tie_guard=tie_guard, slider_cap=cap,
                        target_cap=.50 if args.l7 or args.l8 else .25)
    print("B1", status)
