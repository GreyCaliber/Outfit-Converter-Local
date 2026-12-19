"""WS5 read-only feasibility probe. Only H9b writes to the temporary output."""
import argparse
from contextlib import contextmanager, redirect_stdout, redirect_stderr, nullcontext
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
import Bench
import Converter
import Metrics
import MorphEngine
import Report
import SolverV2
import ws5_preview
import ws5_native
import ws5_visual_audit
import ws5_stress_trace
import ws5_upstream
import ws5_surface_audit
import ws5_native_audit
import ws5_native_context
import ws5_native_endpoint
import ws5_pre_stress_trace
import ws5_native_correction


def samples(verts, tris, spacing=1.5):
    """Vertex rows plus a posed barycentric grid including edges and centroids."""
    tri = np.asarray(tris, dtype=np.int32)
    pts = verts[tri]
    lengths = np.linalg.norm(pts - np.roll(pts, 1, axis=1), axis=2).max(axis=1)
    counts = np.maximum(2, np.ceil(lengths / spacing)).astype(int)
    if counts.max(initial=0) > 64 or np.sum((counts+1)*(counts+2)//2) > 150000:
        raise ValueError("posed grid exceeds probe budget")
    ids = [np.repeat(np.arange(len(verts), dtype=np.int32)[:, None], 3, axis=1)]
    bary = [np.tile([1., 0., 0.], (len(verts), 1))]
    for k in np.unique(counts):
        faces = tri[counts == k]
        grid = [(i/k, j/k, (k-i-j)/k) for i in range(k+1) for j in range(k-i+1)
                if max(i, j, k-i-j) < k]
        if k % 3:
            grid.append((1/3,)*3)
        ids.append(np.repeat(faces, len(grid), axis=0))
        bary.append(np.tile(grid, (len(faces), 1)))
    return np.concatenate(ids), np.concatenate(bary)


def measure(points, surface, *, return_tri=False):
    q = Metrics.query_signed_distance(points, surface)
    tri = surface.tris[q["nearest_tri"]]
    a, b, c = (surface.verts[tri[:, i], None, :] for i in range(3))
    _, u, v, w = Metrics.closest_points_on_triangles(points, a, b, c)
    normals = Metrics.normalize_rows(np.einsum("ij,ijk->ik", np.hstack((u,v,w)), surface.vert_normals[tri]))
    bad = np.linalg.norm(normals, axis=1) < 0.5
    normals[bad] = surface.face_normals[q["nearest_tri"][bad]]
    result = (q["signed_dist"], normals, q["confirmed"])
    return (*result, q["nearest_tri"]) if return_tri else result


def lock_masks(engine, sg):
    v, t, b = sg.verts, sg.topo, sg.binding
    masks = {"cannot_push": ~b["can_push"].copy()}
    def mark(name, idx):
        if idx is not None:
            masks.setdefault(name, np.zeros(len(v), dtype=bool))[idx] = True
    mark("knot", engine._get_cleav_knot_mask(v,t))
    mark("ribbon", engine._get_cleav_ribbon_mask(v,t))
    mark("bridge", engine._get_cleav_bridge_components(v,t)[0])
    mark("front_chest", engine._front_chest_mask(v))
    for idx in b["active_charms"] if b["active_charms"] is not None else t["rigid_charms"]:
        mark("charm", idx)
    for idx, _, _ in b["extremity_zones"]:
        mark("rim", idx)
    mark("seam", t["seam_flat_idx"])
    for idx in engine._get_tube_couples(v,t,b,sg.normals) or ():
        mark("tube", idx)
    return masks


def cannot_push_reasons(engine, sg):
    """Audit the engine predicate exactly; never release a protection."""
    b = sg.binding
    z = sg.verts[:,2]
    ext = np.zeros(len(z),dtype=bool)
    for idx,alpha,_ in b["extremity_zones"]:
        ext[idx[alpha>.15]] = True
    dot,signed,dist = b["max_dot"],b["base_signed"],b["base_dist"]
    reasons = dict(normal_alignment=~np.where(signed>=-.05,dot>-.45,dot>-.15),
        z_extremity=(z>engine.ref.z_max-5.) | (z<engine.ref.z_min+5.),
        extremity_clamp=ext, too_far=~(dist<10.),
        rest_signed=~(signed>np.where(dot>.15,-.55,-.25)))
    if not np.array_equal(np.logical_or.reduce(list(reasons.values())),~b["can_push"]):
        raise ValueError("cannot_push reason audit differs from engine")
    return reasons


def audit_bounds(masks, ids, bary, edge_cap, weight_sum, gap, sd, rest_sd, confirmed):
    """Count independent upper bounds only. Never release a protection."""
    counts = np.sum(list(masks.values()), axis=0)
    raw = edge_cap[ids] * bary * weight_sum
    available = (raw * (counts[ids] == 0)).sum(axis=1)
    blocked = gap > available + 1e-5
    locked = blocked & (available == 0)
    result = {}
    for name, mask in masks.items():
        # Estimate rows no longer ruled out if this single restriction
        # were replaced by unconstrained motion. Other locks still apply.
        extra = (raw * ((counts == 1) & mask)[ids]).sum(axis=1)
        result[name] = int(np.sum(blocked & (gap <= available + extra + 1e-5)))
    return dict(single_rule_upper_bounds=result,
                locked_tucked=int(np.sum(locked & (rest_sd < -0.05))),
                locked_inside=int(np.sum(locked & (sd < 0))),
                locked_confirmed=int(np.sum(locked & confirmed)),
                locked_exterior_confirmed=int(np.sum(locked & confirmed & (rest_sd >= -0.05))),
                locked_outside_margin_shortfall=int(np.sum(locked & (sd >= 0))),
                beyond_even_without_locks=int(np.sum(gap > raw.sum(axis=1) + 1e-5)))


def movement_groups(engine, sg, masks):
    """Shared correction vectors preserve seam and tube offsets transitively."""
    n = len(sg.verts)
    parent = np.arange(n)
    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a,b)] = min(a,b)
    t = sg.topo
    if t["seam_flat_idx"] is not None:
        first = {}
        for i, key in zip(t["seam_flat_idx"], t["seam_group_id"]):
            join(i, first.setdefault(key, i))
    pair = engine._get_tube_couples(sg.verts, t, sg.binding, sg.normals)
    if pair is not None:
        for i, j in zip(*pair):
            join(i,j)
    group = np.array([root(i) for i in range(n)])
    fixed = np.logical_or.reduce([v for k,v in masks.items()
                                  if k not in ("front_chest", "seam", "tube")])
    cap = np.where(fixed, 0., np.minimum(2., .5*t["avg_edge_len"]))
    np.minimum.at(cap, group, cap.copy())
    yz = masks["front_chest"].copy()
    np.logical_or.at(yz, group, yz.copy())
    return group, cap[group], yz[group]


def movement_screen(ids, bary, normals, gap, weight_sum, edge, masks, model, confirmed, rest_sd):
    group, cap, yz = model
    # Support of a vector ball restricted to Y/Z. No additional X displacement
    # is possible, including for any seam/tube partner of a chest vertex.
    factor = np.linalg.norm(normals[:, 1:], axis=1)[:, None]
    def blocked(limits, restrict):
        support = np.where(restrict[ids], factor, 1.)
        available = (bary * limits[ids] * support).sum(axis=1) * weight_sum
        return gap > available + 1e-5
    other = np.logical_or.reduce([v for k,v in masks.items() if k != "front_chest"])
    chest = blocked(np.where(other, 0., edge), masks["front_chest"])
    combined = blocked(cap, yz)
    fixed = combined & ((bary * cap[ids]).sum(axis=1) == 0)
    worst = np.flatnonzero(combined)
    worst = worst[np.argsort(-gap[worst], kind="stable")[:3]]
    return dict(chest_yz_blocked=int(chest.sum()), coupled_blocked=int(combined.sum()),
                coupled_fixed=int(fixed.sum()),
                coupled_exterior_confirmed=int((combined & confirmed & (rest_sd >= -.05)).sum()),
                coupled_worst=[dict(ids=ids[i].tolist(), groups=group[ids[i]].tolist(),
                    bary=bary[i].tolist(), gap=float(gap[i]), caps=cap[ids[i]].tolist(),
                    yz=yz[ids[i]].tolist()) for i in worst])


def select_sliders(fields, editable, stress, schedule):
    excluded = {"BVoreL", "BVoreR", "Giant belly (coldsteelj)", "SSBBW WGBelly", "Vore prey belly"}
    for pose in stress:
        if pose["name"] not in {"BustierXL", "WinterOnBustier", "PlusOnBaphomet"}:
            excluded.update(pose["targets"])
    scores = {}
    for name in sorted(set(fields).intersection(editable) - excluded):
        peak = max(abs(p["weights"].get(name, 0.)) for p in schedule)
        if peak >= 0.05:
            scores[name] = peak * float(np.linalg.norm(fields[name], axis=1).max())
    return sorted((s for s in scores if scores[s] > 0), key=lambda s: (-scores[s], s))[:15]


def eligible_rows(ids, bary, rest_sd, oracle, hit_z, *, exclude_overhang=True,
                  overhang_dz=Metrics.DEFAULT_OVERHANG_DZ):
    """Select training rows only; keep every tucked row for R7 preservation.

    Match the oracle's vertex/edge/face eligibility by the positive
    barycentric support. The overhang rule uses body triangle rest Z, as in
    the judge. Exterior rows excluded here remain in the raw recheck.
    """
    support_ok = np.all(oracle["vert_ok"][ids] | (bary <= 0.), axis=1)
    start_z = (bary * oracle["rest_body_z"][ids]).sum(axis=1)
    region_ok = (np.abs(hit_z-start_z) <= overhang_dz
                 if exclude_overhang else np.ones(len(ids), dtype=bool))
    tucked = rest_sd < -.05
    keep = tucked | (support_ok & region_ok)
    return keep, support_ok, region_ok, tucked


def midline_intervals(rest_x, front, group, baseline_x):
    """Intersect one-sided no-new/no-worse crossing limits across group members.

    Zero correction is feasible even if H9b already crosses the cushion.
    This conservatively retains the rule for all front chest members (no
    wrap or inward-slider exemptions in this shadow experiment).
    """
    left = front & (rest_x < -.05)
    right = front & (rest_x > .05)
    lo = np.full(baseline_x.shape, -np.inf)
    hi = np.full(baseline_x.shape, np.inf)
    for i, bx in enumerate(baseline_x):
        np.minimum.at(hi[i], group[left], np.maximum(0., .05-bx[left]))
        np.maximum.at(lo[i], group[right], np.minimum(0., -.05-bx[right]))
    return lo, hi


def build_midline_model(sg, front, group, legacy, names, schedule):
    rest_x = sg.verts[:,0].astype(np.float64)
    slider_x = rest_x + np.stack([legacy[s][:,0] for s in names]).astype(np.float64)
    pose_x = np.stack([(sg.verts + MorphEngine.stack_weighted_deltas(
        legacy, p["weights"], sg.verts))[:,0] for p in schedule]).astype(np.float64)
    if not np.isfinite(slider_x).all() or not np.isfinite(pose_x).all():
        raise ValueError("nonfinite midline anchor")
    return dict(slider=midline_intervals(rest_x, front, group, slider_x),
                pose=midline_intervals(rest_x, front, group, pose_x),
                front=front, slider_x=slider_x, pose_x=pose_x)


def project_midline(x, weights, cap, midline):
    """Cyclic halfspace projection followed by a feasible group-X contraction.

    All inequalities contain zero. Contract X toward zero after the vector
    cap, which can otherwise disrupt signed-weight cancellation. This is a
    conservative feasible projection, not an exact Euclidean projector.
    """
    dx = x[:,:,0]
    slo, shi = midline["slider"]
    plo, phi = midline["pose"]
    for _ in range(2):
        np.clip(dx, slo, shi, out=dx)
        for w, lo, hi in zip(weights, plo, phi):
            denom = float(w @ w)
            if denom <= 1e-12:
                continue
            value = w @ dx
            fix = np.clip(value, lo, hi) - value
            dx += w[:,None] * (fix/denom)[None,:]
    np.clip(dx, slo, shi, out=dx)
    x *= np.minimum(1., cap[None,:]/np.maximum(np.linalg.norm(x,axis=2), 1e-12))[:,:,None]
    alpha = np.ones(dx.shape[1])
    for w, lo, hi in zip(weights, plo, phi):
        value = w @ dx
        over = value > hi
        under = value < lo
        alpha[over] = np.minimum(alpha[over], hi[over]/value[over])
        alpha[under] = np.minimum(alpha[under], lo[under]/value[under])
    dx *= np.clip(alpha, 0., 1.)[None,:]
    # Fail closed if any numerical issue defeated a bound.
    posed = weights @ dx
    if (np.any(dx < slo-1e-9) or np.any(dx > shi+1e-9) or
            np.any(posed < plo-1e-9) or np.any(posed > phi+1e-9)):
        raise ValueError("midline projection violates interval")


def midline_audit(rest_x, front, before, after):
    """Independent vertex-level crossing audit (supports slider/pose stacks)."""
    direction = np.where(rest_x < -.05, 1., np.where(rest_x > .05, -1., 0.))
    active = front & (direction != 0.)
    prior = np.maximum(0., before[...,active]*direction[active]-.05)
    candidate = np.maximum(0., after[...,active]*direction[active]-.05)
    return dict(crossed_before=int((prior > 1e-6).sum()),
                crossed_after=int((candidate > 1e-6).sum()),
                new_crossings=int(((prior <= 1e-6) & (candidate > 1e-6)).sum()),
                worsened=int((candidate > prior+1e-6).sum()),
                max_worsening=float(np.maximum(candidate-prior,0.).max(initial=0.)))


def edge_model(verts, tris, group):
    """Weighted topology on correction groups, preserving fixed neighbors.

    Inverse squared rest edge length emphasizes short edges. Normalize all
    retained edge weights to sum one; repeated group-pairs retain the original
    mesh edge multiplicity. Coupled vertices already share the same correction.
    """
    eu, ev = Metrics.unique_edges(tris)
    u, v = group[eu], group[ev]
    keep = u != v
    u, v = u[keep], v[keep]
    length = np.linalg.norm(verts[eu[keep]]-verts[ev[keep]],axis=1)
    q = 1./np.maximum(length,.25)**2
    if len(q):
        q = q/q.sum()
    degree = (np.bincount(u,weights=q,minlength=len(group)) +
              np.bincount(v,weights=q,minlength=len(group)))
    return u,v,q,degree


def edge_gradient(move, edge):
    """Negative gradient of 1/2 sum(weight * ||move[u]-move[v]||^2)."""
    u,v,q,_ = edge
    d = (move[u]-move[v])*q[:,None]
    n = len(move)
    return np.stack([np.bincount(v,weights=a,minlength=n)-
                     np.bincount(u,weights=a,minlength=n) for a in d.T],axis=1)


def build_edge_limits(verts, tris, group, cap, weights, fraction):
    """Hard bound on change of each edge VECTOR, relative to rest length.

    Intersect duplicate group pairs at the shortest original edge. Include
    individual slider fields as well as every chosen runtime combination.
    """
    eu,ev = Metrics.unique_edges(tris)
    lengths = np.maximum(np.linalg.norm(verts[eu]-verts[ev],axis=1),.25)
    bounds = {}
    for a,b,length in zip(group[eu],group[ev],lengths):
        if a == b:
            continue
        key = (min(a,b),max(a,b))
        bounds[key] = min(bounds.get(key,np.inf), float(fraction*length))
    pairs = np.asarray(sorted(bounds),dtype=np.int32).reshape(-1,2)
    limits = np.array([bounds[tuple(pair)] for pair in pairs])
    # Greedy conflict-free edge coloring for deterministic local updates.
    used = [set() for _ in group]
    colors = []
    for i,(a,b) in enumerate(pairs):
        c = 0
        while c in used[a] or c in used[b]:
            c += 1
        if c == len(colors):
            colors.append([])
        colors[c].append(i)
        used[a].add(c)
        used[b].add(c)
    blocks = []
    for ids in colors:
        u,v = pairs[ids].T
        fu,fv = (cap[u]>0).astype(float),(cap[v]>0).astype(float)
        denom = np.maximum(fu+fv,1.)
        blocks.append((u,v,limits[ids],fu/denom,fv/denom))
    return dict(pairs=pairs,limits=limits,blocks=blocks,
                weights=np.vstack((weights,np.eye(weights.shape[1]))),fraction=fraction)


def edge_projection(x, hard):
    """One cyclic sweep of local ball projections (fixed endpoints stay fixed)."""
    for w in hard["weights"]:
        wsq = float(w @ w)
        if wsq < 1e-12:
            continue
        for u,v,limits,fu,fv in hard["blocks"]:
            diff = np.einsum("s,sec->ec",w,x[:,u,:]-x[:,v,:])
            norm = np.linalg.norm(diff,axis=1)
            bad = norm > limits
            if not np.any(bad):
                continue
            fix = diff[bad]*(limits[bad]/norm[bad]-1.)[:,None]
            update = w[:,None,None]*(fix/wsq)[None,:,:]
            x[:,u[bad],:] += update*fu[None,bad,None]
            x[:,v[bad],:] -= update*fv[None,bad,None]


def edge_limit_ratio(x, hard):
    u,v = hard["pairs"].T
    movement = np.einsum("ps,svc->pvc",hard["weights"],x)
    ratio = np.linalg.norm(movement[:,u]-movement[:,v],axis=2) / hard["limits"][None,:]
    return float(ratio.max(initial=0.))


def finalize_edge_limits(x, hard):
    """Return to the exact convex feasible set by contraction toward H9b."""
    ratio = edge_limit_ratio(x,hard)
    scale = min(1.,1./max(ratio,1e-12))
    x *= scale
    after = edge_limit_ratio(x,hard)
    if not np.isfinite(after) or after > 1.+1e-8:
        raise ValueError("edge bound audit failed")
    return dict(max_ratio_before_contraction=ratio, contraction=scale,
                max_ratio_after=after)


def local_edge_finish(x, hard, group, max_sweeps=32):
    """Shrink violating endpoints together, then recheck every adjacent edge.

    One scalar per group across all sliders preserves signed pose cancellations,
    caps and one-sided midline intervals containing zero. A final global
    contraction is recorded separately if local sweeps leave any violation.
    """
    u,v = hard["pairs"].T
    roots = np.unique(group)
    active = roots[np.any(x[:,roots,:] != 0.,axis=(0,2))]
    scales = np.ones(x.shape[1])
    history = []
    before = edge_limit_ratio(x,hard)
    for _ in range(max_sweeps):
        move = np.einsum("ps,svc->pvc",hard["weights"],x)
        ratios = np.linalg.norm(move[:,u]-move[:,v],axis=2).max(axis=0)/hard["limits"]
        if not np.isfinite(ratios).all():
            raise ValueError("nonfinite edge ratio")
        bad = ratios > 1.+1e-10
        if not bad.any():
            break
        history.append(int(bad.sum()))
        step = np.ones_like(scales)
        factor = 1./ratios[bad]
        np.minimum.at(step,u[bad],factor)
        np.minimum.at(step,v[bad],factor)
        x *= step[None,:,None]
        scales *= step
    audit = finalize_edge_limits(x,hard)
    return dict(initial_max_ratio=before, violating_pairs_by_sweep=history,
                active_groups=len(active), locally_reduced=int((scales[active]<1.).sum()),
                local_median_scale=float(np.median(scales[active])) if len(active) else 1.,
                global_cleanup_scale=audit["contraction"], final_ratio=audit["max_ratio_after"])


def joint_trial(rows, weights, model, iterations=24, *, snapshots=None, row_masks=None,
                midline=None, initial=None, edge=None, strength=0., hard_edges=None, edge_audit=None, local_result=None):
    """Diagnostic projected least squares. No residual is waived for acceptance."""
    group, cap, yz = model
    n = len(group)
    x = np.zeros((weights.shape[1], n, 3))
    if hard_edges is not None and snapshots is not None:
        raise ValueError("hard edge trial only returns a final feasible candidate")
    if initial is not None:
        if initial.shape != x.shape or not np.isfinite(initial).all():
            raise ValueError("invalid warm start")
        roots = np.unique(group)
        x[:,roots,:] = initial[:,roots,:]
    # Diagonal majorizer from Cauchy-Schwarz, using sum(bary) = 1
    # and unit normals. Same step scale on all axes of each vector.
    denom = np.zeros(x.shape[:2])
    if row_masks is None:
        row_masks = [None] * len(rows)
    if len(row_masks) != len(rows):
        raise ValueError("row mask count mismatch")
    if strength < 0 or (strength and edge is None):
        raise ValueError("invalid edge regularization")
    # Normalize the relative objective per pose: 1/2 sum(row hinge^2)
    # plus 1/2 lambda*N_kept*weighted mean squared correction-edge changes.
    # The diagonal majorizer includes 2*degree for the edge term.
    scales = [strength*(len(row[0]) if mask is None else int(mask.sum()))
              for row, mask in zip(rows,row_masks)]
    for w, (idx, b, normal, gap), mask, scale in zip(weights, rows, row_masks, scales):
        mass_b = b if mask is None else b * mask[:,None]
        mass = np.bincount(group[idx].ravel(), weights=mass_b.ravel(), minlength=n)
        if scale:
            mass += 2.*scale*edge[3]
        denom += np.outer(np.abs(w)*np.abs(w).sum(), mass)
    for step in range(1, iterations+1):
        grad = np.zeros_like(x)
        for w, (idx, b, normal, gap), mask, scale in zip(weights, rows, row_masks, scales):
            u = group[idx]
            move = np.einsum("s,svc->vc", w, x)
            predicted = np.einsum("ij,ijc,ic->i", b, move[u], normal)
            residual = np.maximum(gap-predicted, 0.)
            if mask is not None:
                residual *= mask
            pooled = np.stack([np.bincount(u.ravel(), weights=(b*(residual*axis)[:,None]).ravel(),
                                            minlength=n) for axis in normal.T], axis=1)
            if scale:
                pooled += scale*edge_gradient(move,edge)
            grad += w[:,None,None]*pooled
        x += grad / np.maximum(denom[:,:,None], 1e-12)
        if hard_edges is not None:
            edge_projection(x,hard_edges)
        if midline is None:
            x[:,yz,0] = 0.
            x *= np.minimum(1., cap[None,:]/np.maximum(np.linalg.norm(x,axis=2), 1e-12))[:,:,None]
        else:
            project_midline(x, weights, cap, midline)
        if snapshots is not None and step in snapshots:
            if not np.isfinite(x).all():
                raise ValueError("invalid joint trial checkpoint")
            snapshots[step] = x[:,group,:].copy()
    if not np.isfinite(x).all():
        raise ValueError("invalid joint trial")
    if hard_edges is not None:
        if local_result is not None:
            local = x.copy()
            local_result["audit"] = local_edge_finish(local,hard_edges,group)
            local_result["fields"] = local[:,group,:].copy()
        audit = finalize_edge_limits(x,hard_edges)
        if edge_audit is not None:
            edge_audit.update(audit)
    return x[:,group,:]


def residual_summary(gap):
    """Report positive hinge residuals in mesh units, including zero rows."""
    residual = np.maximum(gap, 0.)
    if not np.isfinite(residual).all():
        raise ValueError("invalid residual")
    positive = residual[residual > 1e-5]
    return dict(rows=len(residual), deficits=len(positive),
                mean=float(residual.mean()) if len(residual) else 0.,
                rms=float(np.sqrt(np.mean(residual**2))) if len(residual) else 0.,
                max=float(residual.max(initial=0.)),
                p50_p95_p99=np.percentile(residual, [50, 95, 99]).tolist()
                    if len(residual) else [0., 0., 0.],
                positive_p50_p95_p99=np.percentile(positive, [50, 95, 99]).tolist()
                    if len(positive) else [0., 0., 0.])


def judge_snapshot(sg, posed, surface, rest, oracle, scoring, pose_key):
    """Independent judge on this shape's own topology (no outfit zap context)."""
    score = Metrics.score_shape_pose(sg.verts, posed, sg.tris, surface, oracle,
        rest_body_surf=rest, pose_key=pose_key,
        eps=float(scoring.get("eps", Metrics.DEFAULT_VISIBILITY_EPS)),
        contact_r=float(scoring.get("contact_r", Metrics.DEFAULT_CONTACT_R)),
        float_margin=float(scoring.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN)),
        exclude_overhang=bool(scoring.get("exclude_overhang", True)),
        overhang_dz=float(scoring.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ)))
    return {k: getattr(score, k) for k in ("pen_confirmed", "pen_tris", "body_poke",
            "pen_max", "pen_p99", "spike_verts", "fold_tris", "crush", "smear",
            "stretch_edges", "worst_edge_stretch", "mid_cross", "float_n")}


def relinearize_rows(rows, targets, weights, current, engine, sg, schedule, legacy):
    """Build a new tangent model in TOTAL correction coordinates from H9b.

    At current x0, the new hinge is target-sd(x0). Adding J_new*x0 to
    the intercept permits a warm start at x0 without resetting its cap.
    Reuse ids/bary and keep eligibility masks fixed for this experiment.
    """
    ref = engine.ref
    updated = []
    for pose, w, row, target in zip(schedule, weights, rows, targets):
        idx, b, _, _ = row
        runtime = pose["weights"]
        body = ref.base_verts + MorphEngine.stack_weighted_deltas(ref.body_eval_deltas, runtime, ref.base_verts)
        surface = Metrics.prepare_body_surface(body, ref.base_tri_arr)
        posed = sg.verts + MorphEngine.stack_weighted_deltas(legacy, runtime, sg.verts)
        displacement = np.einsum("s,svc->vc", w, current)
        moved = np.einsum("ij,ijc->ic", b, displacement[idx])
        pts = np.einsum("ij,ijk->ik", b, posed[idx]) + moved
        sd, normal, _ = measure(pts, surface)
        intercept = target - sd + np.einsum("ij,ij->i", normal, moved)
        if not np.isfinite(intercept).all() or not np.isfinite(normal).all():
            raise ValueError("invalid relinearized rows")
        updated.append((idx, b, normal, intercept))
    return updated


def outer_decision(poses, candidates):
    """Conservative diagnostic rollback against first trial, never adoption."""
    raw_keys = ("confirmed_after", "new_confirmed", "new_tucked_deficits",
                "tucked_worsened")
    judge_keys = ("pen_confirmed", "pen_tris", "body_poke", "spike_verts",
                  "fold_tris", "crush", "smear", "stretch_edges", "mid_cross",
                  "worst_edge_stretch", "pen_max")
    result = {}
    for key in candidates:
        regressions = {}
        raw_total = 0
        judge_total = 0
        for pose in poses:
            cand = pose[key]
            raw_total += cand["trial"]["confirmed_after"]
            judge_total += cand["shape_judge"]["pen_confirmed"]
            for prefix, before, after, keys in (
                    ("raw.", pose["trial"], cand["trial"], raw_keys),
                    ("judge.", pose["shape_judge"]["trial"], cand["shape_judge"], judge_keys)):
                for field in keys:
                    if after[field] > before[field]+1e-6:
                        regressions.setdefault(prefix+field, []).append(pose["pose"])
        baseline = sum(p["shape_judge"]["trial"]["pen_confirmed"] for p in poses)
        improved = judge_total < baseline
        result[key] = dict(regressions=regressions, confirmed_rows=raw_total,
                           judge_confirmed=judge_total, accepted=not regressions and improved)
    eligible = [k for k,v in result.items() if v["accepted"] and k != "fixed_48_control"]
    chosen = min(eligible, key=lambda k: (result[k]["judge_confirmed"],result[k]["confirmed_rows"],k)) if eligible else "first_24_rollback"
    return dict(candidates=result, selected=chosen, scope="diagnostic_only_output_H9b")


def regularization_summary(poses, keys):
    """Report H9b regression counts; no shadow result is production-accepted."""
    measures = ("pen_confirmed","pen_tris","body_poke","spike_verts","fold_tris",
                "crush","smear","stretch_edges","worst_edge_stretch","mid_cross",
                "pen_max")
    result = {}
    for key in keys:
        judges = [p["shape_judge"]["trial"] if key == "first_24" else p[key]["shape_judge"] for p in poses]
        trials = [p["trial"] if key == "first_24" else p[key]["trial"] for p in poses]
        regressions = {k:[p["pose"] for p,j in zip(poses,judges)
                       if j[k] > p["shape_judge"]["h9b"][k]+1e-6] for k in measures}
        result[key] = dict(judge_totals={k:sum(j[k] for j in judges) for k in measures},
            raw_totals={k:sum(t[k] for t in trials) for k in
                ("confirmed_after","new_confirmed","new_tucked_deficits","tucked_worsened")},
            h9b_regressions=regressions, no_judge_regression=not any(regressions.values()))
    return dict(candidates=result, scope="shape_only_diagnostic_no_production_acceptance")


def freeze_tucked_groups(rows, tucked_masks, model):
    """Sufficient hard protection: every positive barycentric support is fixed.

    Union supports across all sampled poses, including every transitive
    seam/tube partner. Zero additive displacement preserves the H9b point
    exactly; it cannot repair an existing H9b deficit on that point.
    """
    group,cap,yz = model
    if tucked_masks is None or len(tucked_masks) != len(rows):
        raise ValueError("tucked mask missing")
    roots = np.zeros(len(group),dtype=bool)
    count = 0
    for (idx,b,_,_),tucked in zip(rows,tucked_masks):
        if len(tucked) != len(idx):
            raise ValueError("tucked mask shape mismatch")
        support = idx[tucked][b[tucked] > 0.]
        roots[group[support]] = True
        count += int(tucked.sum())
    fixed = roots[group]
    protected = np.where(fixed,0.,cap)
    return (group,protected,yz),fixed,dict(
        tucked_rows=count, support_groups=int(roots.sum()),
        support_vertices=int(fixed.sum()),
        newly_fixed_vertices=int((fixed & (cap > 0.)).sum()),
        previously_movable_vertices=int((cap > 0.).sum()),
        remaining_movable_vertices=int((protected > 0.).sum()))


def check_trial(rows, weights, model, stats, engine, sg, schedule, legacy, *,
                convergence=False, row_masks=None, tucked_masks=None, rest=None, oracle=None, scoring=None, midline=None, targets=None, regularize=False, reg_convergence=False, hard_limits=False, hard_tucked=False, local_finish=False):
    start = time.perf_counter()
    # Run exactly the same trajectory for the first 24 steps. The optional
    # longer checkpoint tests iteration count alone, not a new objective.
    snapshots = {24: None, 192: None} if convergence else {24: None}
    joint_trial(rows, weights, model, iterations=max(snapshots), snapshots=snapshots, row_masks=row_masks, midline=midline)
    stats["projection_seconds"] = round(time.perf_counter()-start, 3)
    if regularize:
        if midline is None or row_masks is None or convergence or oracle is None or (targets is not None) != reg_convergence:
            raise ValueError("regularization requires filtered midline 24-step objective")
        reg_start = time.perf_counter()
        edge = edge_model(sg.verts,sg.tris,model[0])
        if not len(edge[0]):
            raise ValueError("regularization requires mesh edges between groups")
        if hard_tucked:
            if hard_limits or reg_convergence:
                raise ValueError("isolate hard tucked experiment")
            protected,fixed,tucked_audit = freeze_tucked_groups(rows,tucked_masks,model)
            stats["hard_tucked"] = tucked_audit
            snapshots["reg_025_96"] = joint_trial(rows,weights,model,iterations=96,
                row_masks=row_masks,midline=midline,edge=edge,strength=.25)
            snapshots["tucked_fixed"] = joint_trial(rows,weights,protected,iterations=96,
                row_masks=row_masks,midline=midline,edge=edge,strength=.25)
            hard = build_edge_limits(sg.verts,sg.tris,protected[0],protected[1],weights,.5)
            audit = dict(fraction=.5,edge_groups=len(hard["pairs"]),
                         colors=len(hard["blocks"]),constraints=len(hard["weights"]))
            paired = {} if local_finish else None
            snapshots["tucked_fixed_edge05"] = joint_trial(rows,weights,protected,iterations=96,
                row_masks=row_masks,midline=midline,edge=edge,strength=.25,
                hard_edges=hard,edge_audit=audit,local_result=paired)
            if paired is not None:
                candidate = paired["fields"]
                snapshots["tucked_local_edge05"] = candidate
                audit_local = paired["audit"]
                audit_local["returned_max_ratio"] = edge_limit_ratio(candidate,hard)
                if (audit_local["returned_max_ratio"] > 1.+1e-8 or
                        not np.isfinite(candidate).all() or np.any(candidate[:,fixed,:] != 0.) or
                        not np.array_equal(candidate,candidate[:,model[0],:]) or
                        np.any(np.linalg.norm(candidate,axis=2)>protected[1][None,:]+1e-8)):
                    raise ValueError("local correction audit failed")
                stats["hard_tucked"]["local_edge05_audit"] = audit_local
            audit["returned_max_ratio"] = edge_limit_ratio(snapshots["tucked_fixed_edge05"],hard)
            if audit["returned_max_ratio"] > 1.+1e-8:
                raise ValueError("returned edge limit violated")
            stats["hard_tucked"]["edge05_audit"] = audit
            for key in ("tucked_fixed","tucked_fixed_edge05"):
                if np.any(snapshots[key][:,fixed,:] != 0.):
                    raise ValueError("tucked support moved")
            strengths = {k:.25 for k in snapshots if k != 24}
            reg_scope = "96_fixed_steps_tucked_support_frozen_with_and_without_edge05"
        elif hard_limits:
            if reg_convergence:
                raise ValueError("isolate hard limits from convergence experiment")
            snapshots["reg_025_96"] = joint_trial(rows,weights,model,iterations=96,
                row_masks=row_masks,midline=midline,edge=edge,strength=.25)
            stats["hard_edge_limits"] = {}
            for key,fraction in (("edge_cap_025",.25),("edge_cap_05",.5)):
                hard = build_edge_limits(sg.verts,sg.tris,model[0],model[1],weights,fraction)
                audit = dict(fraction=fraction,edge_groups=len(hard["pairs"]),
                             colors=len(hard["blocks"]),constraints=len(hard["weights"]))
                t0 = time.perf_counter()
                snapshots[key] = joint_trial(rows,weights,model,iterations=96,
                    row_masks=row_masks,midline=midline,edge=edge,strength=.25,
                    hard_edges=hard,edge_audit=audit)
                audit["seconds"] = round(time.perf_counter()-t0,3)
                # The returned expanded vectors have identical corrections on partners.
                audit["control_max_ratio"] = edge_limit_ratio(snapshots["reg_025_96"],hard)
                audit["returned_max_ratio"] = edge_limit_ratio(snapshots[key],hard)
                if audit["returned_max_ratio"] > 1.+1e-8:
                    raise ValueError("returned edge limit violated")
                stats["hard_edge_limits"][key] = audit
            strengths = {k:.25 for k in snapshots if k != 24}
            reg_scope = "96_fixed_steps_same_lambda_with_hard_edge_vector_limits"
        elif reg_convergence:
            # Same 0.25 objective, same iterate path for both controls.
            # Refresh only at step 96; compare equal total step budgets.
            checkpoints = {24:None,96:None,192:None}
            joint_trial(rows,weights,model,iterations=192,snapshots=checkpoints,
                row_masks=row_masks,midline=midline,edge=edge,strength=.25)
            snapshots["reg_025"] = checkpoints[24]
            snapshots["reg_025_96"] = checkpoints[96]
            snapshots["reg_025_192"] = checkpoints[192]
            updated = relinearize_rows(rows,targets,weights,checkpoints[96],
                                           engine,sg,schedule,legacy)
            snapshots["reg_025_refresh_192"] = joint_trial(updated,weights,model,
                iterations=96,row_masks=row_masks,midline=midline,edge=edge,
                strength=.25,initial=checkpoints[96])
            for w,row,metrics in zip(weights,updated,stats["poses"]):
                idx,b,normal,intercept = row
                metrics["refreshed_reg_linear_model"] = {}
                for k in ("reg_025_96","reg_025_192","reg_025_refresh_192"):
                    move = np.einsum("s,svc->vc",w,snapshots[k])
                    residual = intercept-np.einsum("ij,ijc,ic->i",b,move[idx],normal)
                    metrics["refreshed_reg_linear_model"][k] = residual_summary(residual)
            del updated
            strengths = {k:.25 for k in snapshots if k != 24}
            reg_scope = "fixed_24_96_192_vs_96_plus_96_refreshed_same_lambda"
        else:
            strengths = {"reg_025":.25,"reg_1":1.,"reg_4":4.}
            for key,strength in strengths.items():
                snapshots[key] = joint_trial(rows,weights,model,iterations=24,
                    row_masks=row_masks,midline=midline,edge=edge,strength=strength)
            snapshots["damped_24_half"] = .5*snapshots[24]
            reg_scope = "same_tangent_and_24_iterations_all_candidates"
        stats["regularization"] = dict(strengths=strengths,seconds=round(time.perf_counter()-reg_start,3),
            edge_count=len(edge[0]), edge_floor=.25,
            objective="pose_weighted_correction_edge_difference_inverse_rest_length_squared",
            scope=reg_scope,
            max_added_delta={str(k):float(np.linalg.norm(x,axis=2).max()) for k,x in snapshots.items()},
            individual_slider_audits={str(k):midline_audit(sg.verts[:,0],midline["front"],
                midline["slider_x"],midline["slider_x"]+x[:,:,0]) for k,x in snapshots.items()})
        if any(v["worsened"] for v in stats["regularization"]["individual_slider_audits"].values()):
            raise ValueError("regularization midline slider audit failed")
        # Quantify actual correction roughness independently of penetration.
        stats["regularization"]["edge_energy"] = {}
        u,v,q,_ = edge
        for key,x in snapshots.items():
            energy = 0.
            for w in weights:
                move = np.einsum("s,svc->vc",w,x)
                energy += float(q @ np.sum((move[u]-move[v])**2,axis=1))
            stats["regularization"]["edge_energy"][str(key)] = energy/len(weights)
    elif targets is not None:
        if midline is None or row_masks is None or convergence or oracle is None:
            raise ValueError("outer trial requires fixed filtered midline objective")
        outer_start = time.perf_counter()
        initial = snapshots[24]
        snapshots["fixed_48_control"] = joint_trial(rows, weights, model, iterations=24,
            row_masks=row_masks, midline=midline, initial=initial)
        updated = relinearize_rows(rows, targets, weights, initial, engine, sg, schedule, legacy)
        updated_full = joint_trial(updated, weights, model, iterations=24,
            row_masks=row_masks, midline=midline, initial=initial)
        snapshots["outer_full"] = updated_full
        snapshots["outer_half"] = initial + .5*(updated_full-initial)
        for w, row, metrics in zip(weights, updated, stats["poses"]):
            idx, b, normal, intercept = row
            metrics["refreshed_linear_model"] = {}
            for k in (24, "outer_full", "outer_half"):
                move = np.einsum("s,svc->vc", w, snapshots[k])
                residual = intercept - np.einsum("ij,ijc,ic->i", b, move[idx], normal)
                metrics["refreshed_linear_model"][str(k)] = residual_summary(residual)
        del updated
        stats["outer"] = dict(seconds=round(time.perf_counter()-outer_start,3),
            iterations=[24,24], same_total_H9b_cap=True, fixed_training_masks=True,
            max_added_delta={k:float(np.linalg.norm(x,axis=2).max()) for k,x in snapshots.items()
                             if k != 24})
        stats["outer"]["individual_slider_audits"] = {
            k: midline_audit(sg.verts[:,0], midline["front"], midline["slider_x"],
                             midline["slider_x"]+x[:,:,0])
            for k,x in snapshots.items() if k != 24}
        if any(v["worsened"] for v in stats["outer"]["individual_slider_audits"].values()):
            raise ValueError("outer midline slider audit failed")
    elif row_masks is not None:
        control_start = time.perf_counter()
        control = joint_trial(rows, weights, model, iterations=24,
                              row_masks=row_masks if midline is not None else None)
        control_key = "x_freeze_control" if midline is not None else "unfiltered_control"
        stats[control_key+"_seconds"] = round(time.perf_counter()-control_start, 3)
        stats[control_key+"_max_added_delta"] = float(np.linalg.norm(control,axis=2).max())
        snapshots[control_key] = control
    if midline is not None:
        stats["midline"]["individual_sliders"] = midline_audit(sg.verts[:,0], midline["front"],
            midline["slider_x"], midline["slider_x"]+snapshots[24][:,:,0])
        if stats["midline"]["individual_sliders"]["worsened"]:
            raise ValueError("midline individual-slider audit failed")
        stats["midline"]["max_added_chest_dx"] = float(np.abs(snapshots[24][:,midline["front"],0]).max(initial=0.))
    stats["max_added_delta"] = float(np.linalg.norm(snapshots[24],axis=2).max())
    if convergence:
        stats["convergence"] = dict(checkpoints=list(snapshots),
            max_added_delta={str(k): float(np.linalg.norm(x,axis=2).max())
                             for k,x in snapshots.items()},
            scope="same_linearization_and_objective")
    ref = engine.ref
    def distortion(mesh):
        values = Metrics.compute_distortion(sg.verts, mesh, sg.tris)
        return {k: float(values[k]) for k in ("spike_verts", "fold_tris", "crush",
                "smear", "worst_edge_stretch", "stretch_edges")}
    for i, (pose, w, row, metrics) in enumerate(zip(schedule, weights, rows, stats["poses"])):
        idx, b, normal, gap = row
        runtime = pose["weights"]
        body = ref.base_verts + MorphEngine.stack_weighted_deltas(ref.body_eval_deltas, runtime, ref.base_verts)
        surface = Metrics.prepare_body_surface(body, ref.base_tri_arr)
        posed = sg.verts + MorphEngine.stack_weighted_deltas(legacy, runtime, sg.verts)
        pts = np.einsum("ij,ijk->ik", b, posed[idx])
        before = Metrics.query_signed_distance(pts, surface)
        base_geometry = distortion(posed)
        if oracle is not None:
            metrics["shape_judge"] = {"h9b": judge_snapshot(sg, posed, surface,
                rest, oracle, scoring, pose["pose_key"]), "scope": "shape_only_no_zap_context"}
        if convergence:
            metrics["convergence"] = {"baseline": residual_summary(gap), "checkpoints": {}}
        first_confirmed = first_gap = None
        for step, x in snapshots.items():
            displacement = np.einsum("s,svc->vc", w, x)
            moved = np.einsum("ij,ijc->ic", b, displacement[idx])
            linear = gap - np.einsum("ij,ij->i", normal, moved)
            after = Metrics.query_signed_distance(pts+moved, surface)
            actual = gap + before["signed_dist"] - after["signed_dist"]
            if not np.isfinite(actual).all():
                raise ValueError("invalid trial clearance")
            comparison = dict(
                h9b_confirmed=int(before["confirmed"].sum()),
                h9b_deficits=int((gap > 1e-5).sum()),
                h9b_worst_gap=float(gap.max(initial=0)),
                introduced=int((after["confirmed"] & ~before["confirmed"]).sum()),
                resolved=int((~after["confirmed"] & before["confirmed"]).sum()),
                new_clearance_deficits=int(((gap <= 1e-5) & (actual > 1e-5)).sum()),
                h9b_geometry=base_geometry, trial_geometry=distortion(posed+displacement))
            trial = dict(linear_deficits=int((linear>1e-5).sum()),
                measured_deficits=int((actual>1e-5).sum()),
                newly_below_target=int(((gap<=1e-5)&(actual>1e-5)).sum()),
                confirmed_before=int(before["confirmed"].sum()), confirmed_after=int(after["confirmed"].sum()),
                new_confirmed=int((~before["confirmed"] & after["confirmed"]).sum()),
                worst_gap_after=float(actual.max(initial=0)))
            if tucked_masks is not None:
                tucked = tucked_masks[i]
                trial.update(tucked_deficits_before=int((tucked & (gap > 1e-5)).sum()),
                    tucked_deficits_after=int((tucked & (actual > 1e-5)).sum()),
                    new_tucked_deficits=int((tucked & (gap <= 1e-5) & (actual > 1e-5)).sum()),
                    tucked_worsened=int((tucked & (actual > gap + 1e-5)).sum()))
                if hard_tucked and step in ("tucked_fixed","tucked_fixed_edge05","tucked_local_edge05"):
                    trial["tucked_max_point_displacement"] = float(np.linalg.norm(moved[tucked],axis=1).max(initial=0.))
                    trial["tucked_max_sd_change"] = float(np.abs(after["signed_dist"][tucked]-before["signed_dist"][tucked]).max(initial=0.))
                    if (trial["tucked_max_point_displacement"] > 1e-9 or
                            trial["tucked_max_sd_change"] > 1e-5 or trial["new_tucked_deficits"] or trial["tucked_worsened"]):
                        raise ValueError("hard tucked audit failed")
            if targets is not None and not regularize:
                if step == 24:
                    first_confirmed, first_gap = after["confirmed"], actual
                else:
                    trial["new_confirmed_vs_first"] = int((after["confirmed"] & ~first_confirmed).sum())
                    trial["resolved_confirmed_vs_first"] = int((~after["confirmed"] & first_confirmed).sum())
                    trial["new_tucked_vs_first"] = int((tucked_masks[i] & (first_gap <= 1e-5) & (actual > 1e-5)).sum())
                    trial["first_anchor_linear_deficits"] = trial["linear_deficits"]
                    # The old tangent's prediction is not the updated model.
            if midline is not None:
                trial["midline_audit"] = midline_audit(sg.verts[:,0], midline["front"],
                    posed[:,0], posed[:,0]+displacement[:,0])
                if (step == 24 or targets is not None or regularize) and trial["midline_audit"]["worsened"]:
                    raise ValueError("midline posed audit failed")
            if step == 24:
                metrics["vs_h9b"] = comparison
                metrics["trial"] = trial
                if oracle is not None:
                    metrics["shape_judge"]["trial"] = judge_snapshot(sg, posed+displacement,
                        surface, rest, oracle, scoring, pose["pose_key"])
            elif step in ("unfiltered_control", "x_freeze_control", "fixed_48_control", "outer_full", "outer_half",
                           "reg_025", "reg_1", "reg_4", "damped_24_half",
                           "reg_025_96", "reg_025_192", "reg_025_refresh_192", "edge_cap_025", "edge_cap_05", "tucked_fixed", "tucked_fixed_edge05", "tucked_local_edge05"):
                metrics[step] = dict(trial=trial, vs_h9b=comparison,
                    shape_judge=judge_snapshot(sg, posed+displacement, surface,
                        rest, oracle, scoring, pose["pose_key"]))
            if convergence:
                metrics["convergence"]["checkpoints"][str(step)] = dict(
                    linear=residual_summary(linear), measured=residual_summary(actual),
                    trial=trial, vs_h9b=comparison)
    if regularize:
        keys = (("first_24","reg_025_96","tucked_fixed","tucked_fixed_edge05") if hard_tucked
                else ("first_24","reg_025_96","edge_cap_025","edge_cap_05") if hard_limits
                else ("first_24","reg_025","reg_025_96","reg_025_192","reg_025_refresh_192")
                if reg_convergence else ("first_24","reg_025","reg_1","reg_4","damped_24_half"))
        if local_finish:
            keys += ("tucked_local_edge05",)
        stats["regularization"]["summary"] = regularization_summary(stats["poses"],keys)
    if targets is not None and not regularize:
        stats["outer"]["decision"] = outer_decision(stats["poses"],
            ("fixed_48_control", "outer_full", "outer_half"))
    stats["trial_seconds"] = round(time.perf_counter()-start, 3)

def check_regional(rows, weights, model, stats, sg, schedule, legacy, *, names,
                   row_masks, tucked_masks, baseline, rest, oracle, scoring, midline, fold_guard=False, repair_search=False, include_original=False, adaptive=False, masks=None, reverse_witnesses=False, push_reasons=None, preview_dir=None, native_capture=None, spike_guard=False, edge_repair=False, edge_backtrack=False):
    """P5a: one hard-guarded patch, full nonlinear verification; never write."""
    import ws5_regional
    start = time.perf_counter()
    protected, _, tucked_audit = freeze_tucked_groups(rows, tucked_masks, model)
    importance = np.array([2. if p["pose_key"].endswith("@1") else 1. for p in schedule])
    report = stats["regional"] = dict(tucked=tucked_audit,
        scope="alternative_patches_independent_h9b_shadow" if repair_search else
        "single_patch_all_guard_poses_shadow", scales={}, selected="h9b",
        fold_guard=bool(fold_guard),repair_search=bool(repair_search),
        individual_slider_clearance="not_tested")
    anchors = None
    if adaptive:
        anchors = ws5_visual_audit.guard_anchors(schedule)
        report["anchor_poses"] = [p["pose_key"] for p,a in zip(schedule,anchors) if a]
        group,old_cap,_ = model
        n = len(group)
        audit = {}
        for p,base,keep,tuck in zip(schedule,baseline,row_masks,tucked_masks):
            eligible = keep[:n] & ~tuck[:n] & base["confirmed"][:n]
            fixed = eligible & (old_cap<=0.)
            frozen = eligible & (old_cap>0.) & (protected[1]<=0.)
            direct = {k:int(np.sum(fixed & v)) for k,v in masks.items()
                      if k not in ("front_chest","tube","seam")}
            audit[p["pose_key"]] = dict(eligible=int(eligible.sum()),
                fixed_before_tuck=int(fixed.sum()),tuck_support_only=int(frozen.sum()),
                movable=int(np.sum(eligible & (protected[1]>0.))),
                overlapping_direct_masks=direct,
                fixed_vertex_ids=np.flatnonzero(fixed | frozen).tolist())
            if push_reasons is not None:
                audit[p["pose_key"]]["cannot_push_reasons"] = {
                    key:int(np.sum(eligible & val)) for key,val in push_reasons.items()}
                audit[p["pose_key"]]["cannot_push_reason_ids"] = {
                    key:np.flatnonzero(eligible & val).tolist() for key,val in push_reasons.items()}
        report["vertex_access"] = audit
    for i, (p, base, entry) in enumerate(zip(schedule,baseline,stats["poses"])):
        entry["shape_judge"] = dict(h9b=judge_snapshot(sg,base["posed"],base["surface"],
            rest,oracle,scoring,p["pose_key"]),scope="shape_only_no_zap_context")
        if reverse_witnesses:
            witness = ws5_regional.collect_body_poke_witnesses(base["surface"],base["posed"],
                sg.tris,rest,sg.verts,oracle,scoring)
            count = len(np.unique(witness[4]))
            if count != entry["shape_judge"]["h9b"]["body_poke"]:
                raise ValueError("reverse witness parity mismatch: "+p["pose_key"])
            entry["reverse_witnesses"] = dict(pairs=len(witness[4]),unique_body_vertices=count)
            base["reverse_witnesses"] = witness
        entry["h9b_confirmed"] = int(base["confirmed"].sum())
        base["fold_mask"] = Metrics.compute_folds(sg.verts,base["posed"],sg.tris)["fold_mask"]
    judge_fields = ("pen_confirmed","pen_tris","body_poke","spike_verts","fold_tris",
                   "crush","smear","stretch_edges","worst_edge_stretch","mid_cross","pen_max")
    report["h9b_totals"] = {k:sum(p["shape_judge"]["h9b"][k] for p in stats["poses"])
                            for k in judge_fields}
    report["h9b_raw_confirmed"] = sum(p["h9b_confirmed"] for p in stats["poses"])
    preview_fields = {}
    if edge_repair:
        edges = ws5_regional.mesh_edges(sg.tris)
        rest_lengths = np.linalg.norm(sg.verts[edges[:,1]]-sg.verts[edges[:,0]],axis=1)
        for base in baseline:
            base["edge_stress_extra"] = ws5_regional.edge_excess(edges,base)
            base["edge_growth"] = np.linalg.norm(base["posed"][edges[:,1]]-base["posed"][edges[:,0]],axis=1)-rest_lengths
    def evaluate(x,prefix):
        for scale in ((1.,.5,.25) if edge_backtrack else (1.,.5)):
            key = prefix + {1.:"_full",.5:"_half",.25:"_quarter"}[scale]
            field = scale*x
            individual = midline_audit(sg.verts[:,0],midline["front"],midline["slider_x"],
                                        midline["slider_x"]+field[:,:,0])
            slider_regressions = {}
            geometry_fields = ("spike_verts","fold_tris","crush","smear","stretch_edges","worst_edge_stretch")
            for s, name in enumerate(names):
                mesh = sg.verts+legacy[name]
                before = Metrics.compute_distortion(sg.verts,mesh,sg.tris)
                after = Metrics.compute_distortion(sg.verts,mesh+field[s],sg.tris)
                bad = [k for k in geometry_fields if after[k] > before[k]+1e-6]
                if bad:
                    slider_regressions[name] = bad
            for p,w,row,base,keep,tuck,entry in zip(schedule,weights,rows,baseline,row_masks,tucked_masks,stats["poses"]):
                idx,b,norm,gap = row
                move = np.einsum("s,svc->vc",w,field)
                shift = np.einsum("ij,ijc->ic",b,move[idx])
                changed = np.any(shift != 0.,axis=1)
                measured = base["sd"].copy()
                confirmed = base["confirmed"].copy()
                if np.any(changed):
                    pts = np.einsum("ij,ijk->ik",b[changed],base["posed"][idx[changed]])
                    q = Metrics.query_signed_distance(pts+shift[changed],base["surface"])
                    measured[changed] = q["signed_dist"]
                    confirmed[changed] = q["confirmed"]
                actual = gap+base["sd"]-measured
                introduced = confirmed & ~base["confirmed"]
                audit = midline_audit(sg.verts[:,0],midline["front"],base["posed"][:,0],
                                      base["posed"][:,0]+move[:,0])
                tuck_move = float(np.linalg.norm(shift[tuck],axis=1).max(initial=0.))
                if tuck_move > 1e-10 or audit["worsened"] or individual["worsened"]:
                    raise ValueError("regional hard protection audit failed")
                current_fold = Metrics.compute_folds(sg.verts,base["posed"]+move,sg.tris)["fold_mask"]
                prior_inside = base["sd"] < -Metrics.EPS
                if edge_repair:
                    mesh = base["posed"]+move
                    growth = np.linalg.norm(mesh[edges[:,1]]-mesh[edges[:,0]],axis=1)-rest_lengths
                    old = base["edge_growth"]
                    extra = base["edge_stress_extra"]
                    target = extra > .25
                    worst = int(np.argmax(old))
                    entry.setdefault("edge_trials",{})[key] = dict(
                        max_before=float(old.max(initial=0.)),max_after=float(growth.max(initial=0.)),
                        worst_edge=edges[worst].tolist(),worst_edge_after=float(growth[worst]),
                        target_growth_reduction=float(np.sum((old-growth)[target])),
                        max_target_before=float(old[target].max(initial=0.)),
                        max_target_after=float(growth[target].max(initial=0.)))
                entry[key] = dict(shape_judge=judge_snapshot(sg,base["posed"]+move,base["surface"],
                    rest,oracle,scoring,p["pose_key"]),trial=dict(
                    confirmed_after=int(confirmed.sum()),new_confirmed=int(introduced.sum()),
                    new_eligible_confirmed=int((introduced & keep & ~tuck).sum()),
                    new_confirmed_from_prior_suspect=int((introduced & prior_inside).sum()),
                    new_confirmed_from_prior_nonsuspect=int((introduced & ~prior_inside).sum()),
                    new_fold_tris=int((current_fold & ~base["fold_mask"]).sum()),
                    resolved_fold_tris=int((~current_fold & base["fold_mask"]).sum()),
                    resolved_confirmed=int((base["confirmed"] & ~confirmed).sum()),
                    new_tucked_deficits=int((tuck & (gap<=1e-5) & (actual>1e-5)).sum()),
                    tucked_worsened=int((tuck & (actual>gap+1e-5)).sum()),
                    tucked_max_point_displacement=tuck_move,
                    tucked_max_sd_change=float(np.abs(measured[tuck]-base["sd"][tuck]).max(initial=0.)),
                    eligible_deficit_worsened=int((keep & ~tuck & (actual>np.maximum(gap,0.)+1e-5)).sum()),
                    changed_rows=int(changed.sum()),midline_audit=audit))
            summary = regularization_summary(stats["poses"],(key,))["candidates"][key]
            totals = summary["judge_totals"]
            summary["transition_audit"] = {k:sum(p[key]["trial"][k] for p in stats["poses"])
                for k in ("new_confirmed_from_prior_suspect","new_confirmed_from_prior_nonsuspect",
                          "new_fold_tris","resolved_fold_tris","eligible_deficit_worsened")}
            improved = any(totals[k] < report["h9b_totals"][k] for k in
                           ("pen_confirmed","pen_tris","body_poke"))
            edge_improved = False
            edge_safe = True
            if edge_repair:
                measurements = {p["pose"]:p["edge_trials"][key] for p in stats["poses"]}
                edge_summary = ws5_preview.edge_selection_summary(measurements,totals,
                    report["h9b_totals"],regional=edge_backtrack)
                summary["edge_repair"] = edge_summary
                edge_safe = edge_summary["no_max_growth_regression"]
                edge_improved = edge_summary["improved"]
            summary.update(individual_midline=individual,individual_slider_geometry_regressions=slider_regressions,
                clearance_improved=improved,accepted=bool((edge_improved if edge_repair else improved) and edge_safe and summary["no_judge_regression"]
                    and not slider_regressions and not any(summary["raw_totals"][k] for k in
                    ("new_confirmed","new_tucked_deficits","tucked_worsened"))))
            summary["endpoint_totals"] = {k:sum(p[key]["shape_judge"][k] for p in stats["poses"]
                if p["pose"].endswith("@1")) for k in ("pen_confirmed","pen_tris","body_poke")}
            report["scales"][key] = summary
            if preview_dir is not None or native_capture is not None:
                preview_fields[key] = field.copy()
            if summary["accepted"]:
                return key
        return None

    if repair_search:
        if edge_repair:
            seeds, selection = ws5_regional.distortion_seeds(sg.tris,rows,row_masks,tucked_masks,
                baseline,protected,importance,count=3)
        else:
            seeds, selection = ws5_regional.repair_seeds(sg.tris,rows,row_masks,tucked_masks,
                baseline,protected,importance,count=3,include_original=include_original)
        report["seed_selection"] = selection
        report["solvers"] = {}
    else:
        seeds = [None]
    accepted = []
    for seed in seeds:
        prefix = "local" if seed is None else "seed_"+str(seed)
        print("WS5 regional solve",prefix,flush=True)
        x, solver = ws5_regional.local_trial(sg.verts,sg.tris,rows,weights,
            protected,row_masks,tucked_masks,baseline,midline,pose_weights=importance,
            fold_guard=fold_guard,seed_group=seed,vertex_objective=repair_search,anchors=anchors,reverse_witnesses=reverse_witnesses,spike_guard=spike_guard,edge_repair=edge_repair)
        if repair_search:
            report["solvers"][prefix] = solver
        else:
            report["solver"] = solver
        if solver["status"] == "candidate":
            key = evaluate(x,prefix)
            if key is not None:
                accepted.append(key)
    if accepted:
        # Each candidate is independently anchored to H9b. Do not combine
        # patches without a new full-shape verification.
        def rank(key):
            info = report["scales"][key]
            if edge_repair:
                return ws5_preview.preview_rank(key,info)
            measures = ("pen_confirmed","pen_tris","body_poke")
            return tuple(info["endpoint_totals"][m] for m in measures)+tuple(
                info["judge_totals"][m] for m in measures)+(key,)
        report["selected"] = min(accepted,key=rank)
    if any(p.get("visual_guard") for p in schedule):
        report["visual_pose_results"] = {
            p["pose_key"]:dict(h9b=e["shape_judge"]["h9b"],
                trials={k:e[k]["shape_judge"] for k in report["scales"] if k in e})
            for p,e in zip(schedule,stats["poses"]) if p.get("visual_guard")}
    if native_capture is not None and preview_fields:
        key = min(preview_fields,key=lambda k:ws5_preview.preview_rank(k,report["scales"][k]))
        old = [legacy[name].copy() for name in names]
        native_capture.update(key=key,accepted=report["scales"][key]["accepted"],names=names,
            legacy=old,candidate=[v+delta if np.any(delta) else v.copy() for v,delta in zip(old,preview_fields[key])],xf=sg.applied_xf)
    if preview_dir is not None:
        report["preview"] = ws5_preview.export_preview(preview_dir,sg,schedule,baseline,weights,
            report,preview_fields,stats["poses"])
    report["seconds"] = round(time.perf_counter()-start,3)


def upstream_base_projection(engine,sg,fields,editable,stress,guarded,legacy,alternative,row_budget):
    """Transfer full-weight improvements into the existing protected slider space."""
    names=select_sliders(fields,editable,stress,guarded)
    lookup={p["pose_key"]:p for p in guarded}
    fit_keys=("BustierXL@0","PlusOnBaphomet@0","BustierXL@1","PlusOnBaphomet@1")
    fit=[lookup[k] for k in fit_keys]
    W=np.array([[p["weights"].get(s,0.) for s in names] for p in fit])
    rank=int(np.linalg.matrix_rank(W)) if names else 0
    if rank<4:
        return legacy,dict(status="rank_deficient",rank=rank,active=names)
    masks=lock_masks(engine,sg)
    group,cap,_=movement_groups(engine,sg,masks)
    # Freeze every support of a rest-tucked material point on the same
    # pre-stress grids as earlier WS5 experiments, across all guard poses.
    ref=engine.ref
    rest=Metrics.prepare_body_surface(ref.base_verts,ref.base_tri_arr,ref.base_normals)
    roots=np.zeros(len(group),dtype=bool)
    total,tucked_count=0,0
    for p in guarded:
        posed=sg.verts+MorphEngine.stack_weighted_deltas(fields,p["weights"],sg.verts)
        ids,bary=samples(posed,sg.tris)
        total+=len(ids)
        if total>row_budget:
            raise ValueError("Base-preserving protection grid exceeds row budget")
        original=np.einsum("ij,ijc->ic",bary,sg.verts[ids])
        tucked=Metrics.query_signed_distance(original,rest)["signed_dist"]<-.05
        support=ids[tucked][bary[tucked]>0.]
        roots[group[support]]=True
        tucked_count+=int(tucked.sum())
    protect=roots[group]
    cap=np.where(protect,0.,cap)
    midline=build_midline_model(sg,masks["front_chest"],group,legacy,names,guarded)
    all_w=np.array([[p["weights"].get(s,0.) for s in names] for p in guarded])
    desired=np.zeros((4,len(sg.verts),3))
    for i,p in enumerate(fit[2:],2):
        w=p["weights"]
        desired[i]=MorphEngine.stack_weighted_deltas(alternative,w,sg.verts).astype(float)-MorphEngine.stack_weighted_deltas(legacy,w,sg.verts).astype(float)
    correction,audit=ws5_upstream.endpoint_projection(W,desired,group,cap,all_w,midline)
    audit.update(active=names,protection_rows=total,tucked_rows=tucked_count,
        tucked_support_vertices=int(protect.sum()),movable_vertices=int((cap>0.).sum()),
        fit_poses=list(fit_keys))
    if correction is None:
        return legacy,audit
    candidate={s:d.copy() for s,d in legacy.items()}
    for s,x in zip(names,correction):
        candidate[s]=(legacy[s].astype(float)+x).astype(legacy[s].dtype)
    audit["actual_base_max_displacement"]={}
    for p in fit[:2]:
        w=p["weights"]
        d=MorphEngine.stack_weighted_deltas(candidate,w,sg.verts)-MorphEngine.stack_weighted_deltas(legacy,w,sg.verts)
        audit["actual_base_max_displacement"][p["pose_key"]]=float(np.linalg.norm(d,axis=1).max(initial=0.))
    return candidate,audit


def probe(engine, sg, fields, editable, stress, schedule, *, trial=False, legacy=None,
          convergence=False, filter_rows=False, scoring=None, midline_inequality=False, outer=False, regularize=False, reg_convergence=False, hard_limits=False, hard_tucked=False, local_finish=False, regional=False, fold_guard=False, repair_search=False, include_original=False, row_budget=650000, adaptive=False, reverse_witnesses=False, preview_dir=None, native_capture=None, spike_guard=False, edge_repair=False, edge_backtrack=False):
    names = select_sliders(fields, editable, stress, schedule)
    stats = dict(active=names, poses=[], output="H9b", mode="shadow", spacing=1.5)
    if not names:
        return dict(stats, reason="no_active_sliders")
    masks = lock_masks(engine, sg)
    model = movement_groups(engine, sg, masks)
    stats["movement_groups"] = int(len(np.unique(model[0])))
    midline = None
    if midline_inequality:
        if not trial or not filter_rows or legacy is None or convergence:
            raise ValueError("midline experiment requires filtered 24-step residual")
        midline = build_midline_model(sg, masks["front_chest"], model[0], legacy, names, schedule)
        stats["midline"] = dict(rule="one_sided_no_new_or_worsened_crossing",
            cushion=.05, scope=f"selected_individual_sliders_and_{len(schedule)}_poses",
            exemptions="none_conservative", screen_model="original_x_freeze_for_comparability")
    locked = np.logical_or.reduce(list(masks.values()))
    stats["lock_counts_overlapping"] = {k: int(v.sum()) for k,v in masks.items()}
    stats["lock_combinations"] = {}
    for j in np.flatnonzero(locked):
        key = "+".join(k for k,v in masks.items() if v[j])
        stats["lock_combinations"][key] = stats["lock_combinations"].get(key, 0) + 1
    stats["locked_vertices"] = int(locked.sum())
    weights = np.array([[p["weights"].get(s, 0.) for s in names] for p in schedule])
    singular = np.linalg.svd(weights, compute_uv=False)
    stats["weight_matrix"] = dict(shape=list(weights.shape), rank=int(np.linalg.matrix_rank(weights)),
        singular_values=singular.tolist())
    ref = engine.ref
    rest = Metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    scoring = scoring or {}
    oracle = None
    row_masks = None
    tucked_masks = None
    if filter_rows:
        if not trial:
            raise ValueError("row filtering requires shadow trial")
        oracle = Metrics.build_rest_oracle(sg.verts, sg.tris, rest,
            eps_rest=float(scoring.get("eps_rest", Metrics.DEFAULT_EPS_REST)))
        row_masks = []
        tucked_masks = []
        stats["objective_rows"] = "rest_oracle_and_overhang_with_tucked_preserved"
        stats["judge_settings"] = dict(
            eps_rest=float(scoring.get("eps_rest", Metrics.DEFAULT_EPS_REST)),
            eps=float(scoring.get("eps", Metrics.DEFAULT_VISIBILITY_EPS)),
            exclude_overhang=bool(scoring.get("exclude_overhang", True)),
            overhang_dz=float(scoring.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ)))
    # Conservative local cap for the feasibility screen. Each slider is
    # limited to half a local average edge and at most two units.
    cap = np.where(locked, 0., np.minimum(2., 0.5*sg.topo["avg_edge_len"]))
    rows = []
    baseline = [] if regional else None
    targets = [] if outer or reg_convergence else None
    total = 0
    blocked = 0
    for i, pose in enumerate(schedule):
        w = pose["weights"]
        body = ref.base_verts + MorphEngine.stack_weighted_deltas(ref.body_eval_deltas, w, ref.base_verts)
        surf = Metrics.prepare_body_surface(body, ref.base_tri_arr)
        posed = sg.verts + MorphEngine.stack_weighted_deltas(fields, w, sg.verts)
        pre_stress = posed if edge_repair else None
        # Preserve the original conformed grid for a paired comparison with
        # the standalone trial, but linearize at the completed H9b position.
        ids, bary = samples(posed, sg.tris)
        if trial:
            if legacy is None:
                raise ValueError("residual trial requires post-stress H9b fields")
            posed = sg.verts + MorphEngine.stack_weighted_deltas(legacy, w, sg.verts)
            stats["anchor"] = "post_stress_h9b"
            stats["grid"] = "pre_stress_conformed"
            stats["cap_reference"] = "additional_delta_from_h9b"
        pts = np.einsum("ij,ijk->ik", bary, posed[ids])
        original = np.einsum("ij,ijk->ik", bary, sg.verts[ids])
        rest_sd = Metrics.query_signed_distance(original, rest)["signed_dist"]
        sd, normals, confirmed, nearest = measure(pts, surf, return_tri=True)
        target = SolverV2.clearance_targets(rest_sd, (bary*sg.binding["target_clearance"][ids]).sum(axis=1))
        gap = target - sd
        if not np.isfinite(gap).all():
            raise ValueError("nonfinite clearance")
        capacity = (bary*cap[ids]).sum(axis=1)*np.abs(weights[i]).sum()
        bad = gap > 1e-5
        impossible = gap > capacity + 1e-5
        blocked += int(impossible.sum())
        nv = len(sg.verts)
        stats["poses"].append(dict(pose=pose["pose_key"], vertices=nv, face_rows=len(ids)-nv,
            vertex_deficits=int(bad[:nv].sum()), face_deficits=int(bad[nv:].sum()),
            locked_deficits=int((bad & (capacity == 0)).sum()), beyond_bounds=int(impossible.sum()),
            worst_gap=round(float(gap.max(initial=0)), 5),
            **movement_screen(ids, bary, normals, gap, np.abs(weights[i]).sum(),
                              np.minimum(2., .5*sg.topo["avg_edge_len"]), masks, model, confirmed, rest_sd),
            **audit_bounds(masks, ids, bary, np.minimum(2., 0.5*sg.topo["avg_edge_len"]),
                           np.abs(weights[i]).sum(), gap, sd, rest_sd, confirmed)))
        if filter_rows:
            if len(rest.tri_centers) != len(surf.tri_centers):
                raise ValueError("overhang filter requires matching body topology")
            mask, support_ok, region_ok, tucked = eligible_rows(ids, bary, rest_sd,
                oracle, rest.tri_centers[nearest, 2],
                exclude_overhang=stats["judge_settings"]["exclude_overhang"],
                overhang_dz=stats["judge_settings"]["overhang_dz"])
            row_masks.append(mask)
            tucked_masks.append(tucked)
            stats["poses"][-1]["objective_rows"] = dict(
                kept=int(mask.sum()), excluded=int((~mask).sum()),
                excluded_deficits=int((~mask & bad).sum()),
                excluded_confirmed=int((~mask & confirmed).sum()),
                oracle_rejected_exterior=int((~support_ok & ~tucked).sum()),
                overhang_exterior=int((~region_ok & ~tucked).sum()),
                tucked_preserved=int(tucked.sum()))
        if regional:
            baseline.append(dict(sd=sd, confirmed=confirmed, posed=posed, surface=surf, pre_stress=pre_stress))
        total += len(ids)
        if total > row_budget:
            return dict(stats, reason="trial_memory_guard", rows=total, row_budget=row_budget)
        rows.append((ids.astype(np.int32), bary, normals, gap))
        if targets is not None:
            targets.append(target)
    stats.update(rows=total, beyond_bounds=blocked)
    if regional:
        check_regional(rows,weights,model,stats,sg,schedule,legacy,names=names,
            row_masks=row_masks,tucked_masks=tucked_masks,baseline=baseline,
            rest=rest,oracle=oracle,scoring=scoring,midline=midline,fold_guard=fold_guard,repair_search=repair_search,include_original=include_original,adaptive=adaptive,masks=masks,reverse_witnesses=reverse_witnesses,
            push_reasons=cannot_push_reasons(engine,sg) if reverse_witnesses else None,preview_dir=preview_dir,native_capture=native_capture,spike_guard=spike_guard,edge_repair=edge_repair,edge_backtrack=edge_backtrack)
        return dict(stats,reason="regional_shadow_only")
    if trial:
        check_trial(rows, weights, model, stats, engine, sg, schedule, legacy,
                    convergence=convergence, row_masks=row_masks, tucked_masks=tucked_masks,
                    rest=rest, oracle=oracle, scoring=scoring, midline=midline, targets=targets, regularize=regularize, reg_convergence=reg_convergence, hard_limits=hard_limits, hard_tucked=hard_tucked, local_finish=local_finish)
        return dict(stats, reason="shadow_trial_only", iterations=24)
    # The original feasibility-only mode retains its independent rejection gates.
    if blocked:
        return dict(stats, reason="row_exceeds_delta_bounds")
    if total > 300000:
        return dict(stats, reason="projection_row_budget")
    arrays = [np.concatenate(col) for col in zip(*[
        (np.full(len(g), j), idx, b, norm, -g, np.zeros_like(g))
        for j, (idx,b,norm,g) in enumerate(rows)])]
    bounds = np.broadcast_to(cap, (len(names), len(cap)))
    result = SolverV2.solve_linearized_clearance(weights, *arrays, bounds > 0, bounds, max_sweeps=3)
    return dict(stats, reason=result.reason, sweeps=result.sweeps,
                before=result.max_violation_before, after=result.max_violation_after)


def probe_name_key(value):
    return "".join(c for c in str(value).casefold() if c.isalnum())


def select_probe_entry(entries, query, sliderset=None):
    """Resolve a unique configured OSP, not an arbitrary external input."""
    token = probe_name_key(query)
    if not token:
        raise ValueError("Empty probe OSP selector")
    matches = [e for e in entries if any(token in probe_name_key(e[k])
        for k in ("orig_osp","mod_name","rel_osp"))]
    if len(matches)!=1:
        choices = matches or entries
        raise ValueError("Probe OSP selector must resolve exactly one entry; choices: " +
                         "; ".join(e["orig_osp"] for e in choices))
    entry = dict(matches[0])
    if sliderset:
        names = entry["slidersets"]
        actual = [n for n in names if n.casefold()==sliderset.casefold()] if names else [sliderset]
        if len(actual)!=1:
            raise ValueError("Requested SliderSet is not uniquely configured for this OSP")
        entry["slidersets"] = {actual[0]}
    return entry


def select_fixable_probe(entries, ceiling):
    """Choose a WS3-proposed fixable record with evidence of a nonzero push.

    The prior ceiling label is a diagnostic, not evidence of H9b residual
    clipping or production feasibility. Report that provenance explicitly.
    """
    candidates = []
    for rec in ceiling.get("shapes",[]):
        if rec.get("label")!="fixable":
            continue
        # Match the full WS3 identity, including its configured SliderSet.
        for e in entries:
            if (str(e["mod_name"]).casefold()!=str(rec.get("mod","")).casefold()
                or str(e["rel_osp"]).replace("\\","/").casefold()!=str(rec.get("osp","")).replace("\\","/").casefold()):
                continue
            name,shape = rec.get("sliderset"),rec.get("shape")
            if not name or not shape or Bench.is_ignored_helper_shape(shape):
                continue
            if e["slidersets"] is not None and name not in e["slidersets"]:
                continue
            poses = rec.get("per_pose",[])
            pushed = sum(int(p.get("pushed_verts",0)) for p in poses)
            # Prefer a genuinely exercised ceiling record, then a smaller
            # required push, stable key last. H9b may already have fixed it.
            peak = max((float(p.get("max_push",0.)) for p in poses),default=0.)
            candidates.append(((pushed<=0,peak,-pushed,str(rec.get("key",""))),
                               e,rec,pushed,peak))
    if not candidates:
        raise ValueError("No configured WS3 fixable record matched ceiling_latest.json")
    _,e,rec,pushed,peak = min(candidates,key=lambda item:item[0])
    entry = dict(e,slidersets={rec["sliderset"]})
    info = dict(key=rec.get("key"),mod=rec["mod"],osp=rec["osp"],
        sliderset=rec["sliderset"],shape=rec["shape"],label=rec["label"],
        pushed_vertex_pose_count=pushed,peak_ceiling_push=peak,
        ceiling_fingerprint=ceiling.get("fingerprint",{}).get("summary"))
    return entry,info


@contextmanager
def conversion_output(path,verbose,mode):
    if verbose:
        yield
    else:
        with path.open(mode,encoding="utf-8") as log, redirect_stdout(log), redirect_stderr(log):
            yield


def patch_fingerprint(osp, capture, *, check_mode="P10:native"):
    """Fingerprint the matched P10/P11b input independently of the engine preflight."""
    sg = capture["sg"]
    osp_hash = Report.hash_file(osp)
    mesh_hash = Report.hash_mesh_bytes(sg.verts.astype(np.float32).tobytes(),
                                       sg.tris.astype(np.int32).tobytes())
    # Report hashes OSP paths only. Bind the file content to the shape key
    # while keeping the mesh digest identical to Bench's geometry convention.
    identity = json.dumps([osp_hash,capture["target"],capture["shape"]])
    guards = [dict(name=p["pose_key"],weights=p["weights"]) for p in capture["guards"]]
    fp = Report.build_fingerprint(input_osps=[osp], shape_hashes={identity:mesh_hash},
                                  judge_version=Metrics.JUDGE_VERSION, check_mode=check_mode,
                                  resolved_presets=[*capture["stress"],*guards])
    fp.update(osp_hash=osp_hash, target=capture["target"], shape=capture["shape"],
              mesh_hash=mesh_hash, guard_count=len(guards),
              scope="Original OSP, observed garment rest vertices and triangles, resolved stress and guard weights. "
                    "Excludes native body and morph file contents, scoring settings and diagnostic source.")
    return fp


def peak_working_set_bytes():
    if sys.platform == "win32":
        import subprocess
        try:
            return int(subprocess.check_output(
                ["powershell.exe", "-NoProfile", "-Command",
                 f"(Get-Process -Id {os.getpid()}).PeakWorkingSet64"], text=True, timeout=10))
        except (OSError, ValueError, subprocess.SubprocessError):
            return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-anchor", choices=["post_stress_h9b"])
    parser.add_argument("--expect-engine", required=True)
    parser.add_argument("--convergence-check", action="store_true",
                        help="Remeasure the same bounded trial at 24 and 192 iterations")
    parser.add_argument("--eligible-rows", action="store_true",
                        help="Filter objective rows using rest oracle and overhang; retain R7 tucked constraints")
    parser.add_argument("--midline-inequality", action="store_true",
                        help="Replace chest X-freeze with no-new/no-worse crossing inequality")
    parser.add_argument("--outer-relinearize", action="store_true",
                        help="Compare fixed vs refreshed tangent model, 24+24 iterations")
    parser.add_argument("--spatial-regularization", action="store_true",
                        help="Compare three edge regularization weights and damped control")
    parser.add_argument("--regularized-convergence", action="store_true",
                        help="At lambda=.25 compare 24/96/192 fixed vs 96+96 refreshed")
    parser.add_argument("--hard-edge-limits", action="store_true",
                        help="Limit correction-edge vector change to .25 or .5 times rest edge")
    parser.add_argument("--hard-tucked", action="store_true",
                        help="Freeze every group contributing to initially tucked sample rows")
    parser.add_argument("--tucked-local-comparison", action="store_true",
                        help="Run tucked protection with matched global and local edge contraction")
    parser.add_argument("--regional-hard-lp", action="store_true",
                        help="P5a: one connected patch with hard tangent bounds and full nonlinear rollback")
    parser.add_argument("--regional-fold-guard", action="store_true",
                        help="P5b: P5a patch with judge-aligned fold trigger constraints")
    parser.add_argument("--regional-repair-search", action="store_true",
                        help="P5c: up to three alternative vertex-focused patches, same hard guards")
    parser.add_argument("--probe-osp", help="Unique OSP or mod substring in the configured test pack")
    parser.add_argument("--probe-shape", help="Shape/target substring in that OSP")
    parser.add_argument("--probe-shape-exact", action="store_true",
                        help="Require --probe-shape to match the entire shape or target name")
    parser.add_argument("--probe-sliderset", help="Optional exact SliderSet to narrow a manual probe")
    parser.add_argument("--ws3-fixable", action="store_true",
                        help="Pick a configured fixable shape from ceiling_latest.json")
    parser.add_argument("--probe-row-budget",type=int,default=650000,
                        help="Maximum retained sample rows across poses; does not change spacing")
    parser.add_argument("--adaptive-guards",action="store_true",
                        help="P6a: eight initial guard poses, full sweep constraint generation and lock audit")
    parser.add_argument("--reverse-witnesses",action="store_true",
                        help="P6b: add judge-matched reverse body-poke objective; audit cannot_push")
    parser.add_argument("--preview",action="store_true",help="Export H9b and best measured regional trial to OBJ (even rejected; never game assets)")
    parser.add_argument("--bodyslide-preview",action="store_true",help="Keep separate H9b and diagnostic candidate BodySlide mod folders for manual MO2 testing")
    parser.add_argument("--edge-backtrack",action="store_true",help="P6h: region-aware selection and bounded quarter-step retry under unchanged safety gates")
    parser.add_argument("--edge-repair",action="store_true",help="P6g: contract stress-amplified edges with unchanged hard guards")
    parser.add_argument("--spike-guards",action="store_true",help="P6e: add corner edge and local-deviation tangent guards to exact visual-pose regional trial")
    parser.add_argument("--visual-pose-guards",action="store_true",help="P6d: retain full 22-pose sweep and add exact WinterOnBustier, PlusOnBaphomet and PlusXLOnly@1 guards")
    parser.add_argument("--native-patch-repair",action="store_true",
                        help="P10: target connected buried cloth patches on the native full Plus body (shadow only)")
    parser.add_argument("--native-patch-strain-guard",action="store_true",
                        help="P10b: constrain coupled patch movement against native strain guards")
    parser.add_argument("--native-patch-existing-strain-guard",action="store_true",
                        help="P10c: also cap already strained edges at their H9b lengths")
    parser.add_argument("--native-patch-surface-direction",action="store_true",
                        help="P10d: use native body normals for buried patch displacement")
    parser.add_argument("--native-patch-geometry-audit",action="store_true",
                        help="Attribute P10b edge and fold regressions on serialized garment geometry")
    parser.add_argument("--native-endpoint-replay",action="store_true",help="P9b: full endpoint native-context training and protected base-preserving transfer")
    parser.add_argument("--native-endpoint-serialization-repair",action="store_true",
                        help="P9b1: revert coupled groups with serialized base drift and recheck all guards")
    parser.add_argument("--native-context-replay",action="store_true",help="P9a: attribute serialization mismatch and replay stress with fixed native-only slider fields")
    parser.add_argument("--native-visibility-audit",action="store_true",help="P8b: audit serialized body/cloth and render a fixed-camera comparison atlas")
    parser.add_argument("--surface-visibility-audit",action="store_true",help="P8a: compare projected clipping area before stress, after first calibration, H9b and P7b")
    parser.add_argument("--stress-base-preserving",action="store_true",help="P7c: preserve both base presets while transferring P7b endpoint corrections into protected sliders")
    parser.add_argument("--stress-full-weight",action="store_true",help="P7b: shadow replay of stress with both shared-stack training poses at full sweep weight")
    parser.add_argument("--stress-trace",nargs="+",metavar="SHAPE",help="P7a: trace actual stress calibration and limiter stages for named shapes")
    parser.add_argument("--panel-audit",nargs="+",metavar="SHAPE",help="Compare pre-stress and H9b at configured stacks and 1.0x endpoints for exact shape names")
    parser.add_argument("--visual-audit",action="store_true",help="Read-only H9b audit on exact configured WinterOnBustier, PlusOnBaphomet and standalone PlusXL; use --probe-shape * for all non-helper shapes")
    parser.add_argument("--native-correction-trace",action="store_true",
                        help="P11b: trace untraced/traced OSD byte parity and signed pre-stress+stress stage corrections")
    first_bustier_trial = parser.add_mutually_exclusive_group()
    first_bustier_trial.add_argument("--capture-replay-cache", action="store_true",
                                    help="P16a: save and verify a data-only native replay cache")
    first_bustier_trial.add_argument("--native-half-first-bustier", action="store_true",
                                    help="P12a: test half the first BustierXL residual in shadow replay")
    first_bustier_trial.add_argument("--native-fold-guarded-first-bustier", action="store_true",
                                    help="P12b: reduce the first BustierXL residual on new folds where clearance allows")
    first_bustier_trial.add_argument("--native-authored-spike-relaxation", action="store_true",
                                    help="P13a: shadow test local BreastsNewSH relaxation at persistent authored spikes")
    first_bustier_trial.add_argument("--native-pre-stress-authored-repair", action="store_true",
                                    help="P14a: apply the P13a edit before unmodified H9b stress replay")
    first_bustier_trial.add_argument("--native-pre-stress-clearance-repair", action="store_true",
                                    help="P14b: guard edits selected on the pre-stress mesh before replay")
    first_bustier_trial.add_argument("--native-pre-stress-local-repair", action="store_true",
                                    help="P14c: screen individual pre-stress vertex edits before checking clearance")
    first_bustier_trial.add_argument("--native-pre-stress-projected-repair", action="store_true",
                                    help="P14d: project local spike edits against clearance across guard poses")
    first_bustier_trial.add_argument("--native-pre-stress-reference-patch", action="store_true",
                                    help="P15a: reconstruct a pre-stress patch using reference body deformation")
    first_bustier_trial.add_argument("--native-pre-stress-reference-search", action="store_true",
                                    help="P15b: screen eligible reference patch centers before surface checks")
    first_bustier_trial.add_argument("--native-pre-stress-reference-batch", action="store_true",
                                    help="P15c: check clearance of every reference patch with a clean spike gain")
    parser.add_argument("--verbose",action="store_true",help="Show full conversion output instead of writing it to conversion.log")
    args = parser.parse_args()
    if args.capture_replay_cache and not args.native_correction_trace:
        parser.error("--capture-replay-cache requires --native-correction-trace")
    if args.native_half_first_bustier and not args.native_correction_trace:
        parser.error("--native-half-first-bustier requires --native-correction-trace")
    if args.native_fold_guarded_first_bustier and not args.native_correction_trace:
        parser.error("--native-fold-guarded-first-bustier requires --native-correction-trace")
    if args.native_pre_stress_reference_batch and not args.native_correction_trace:
        parser.error("--native-pre-stress-reference-batch requires --native-correction-trace")
    if args.native_pre_stress_reference_search and not args.native_correction_trace:
        parser.error("--native-pre-stress-reference-search requires --native-correction-trace")
    if args.native_pre_stress_reference_patch and not args.native_correction_trace:
        parser.error("--native-pre-stress-reference-patch requires --native-correction-trace")
    if args.native_pre_stress_projected_repair and not args.native_correction_trace:
        parser.error("--native-pre-stress-projected-repair requires --native-correction-trace")
    if args.native_pre_stress_local_repair and not args.native_correction_trace:
        parser.error("--native-pre-stress-local-repair requires --native-correction-trace")
    if args.native_pre_stress_clearance_repair and not args.native_correction_trace:
        parser.error("--native-pre-stress-clearance-repair requires --native-correction-trace")
    if args.native_pre_stress_authored_repair and not args.native_correction_trace:
        parser.error("--native-pre-stress-authored-repair requires --native-correction-trace")
    if args.native_authored_spike_relaxation and not args.native_correction_trace:
        parser.error("--native-authored-spike-relaxation requires --native-correction-trace")
    if args.native_correction_trace:
        if not (args.probe_osp and args.probe_shape) or args.probe_shape=="*":
            parser.error("--native-correction-trace requires a unique --probe-osp and --probe-shape")
        if any((args.expect_anchor, args.ws3_fixable, args.preview, args.bodyslide_preview,
                args.native_patch_repair, args.native_patch_strain_guard,
                args.native_patch_existing_strain_guard, args.native_patch_surface_direction,
                args.native_patch_geometry_audit, args.native_endpoint_replay,
                args.native_endpoint_serialization_repair, args.native_context_replay,
                args.native_visibility_audit, args.surface_visibility_audit,
                args.stress_base_preserving, args.stress_full_weight, args.stress_trace,
                args.panel_audit, args.visual_audit, args.edge_backtrack, args.edge_repair,
                args.spike_guards, args.visual_pose_guards, args.reverse_witnesses,
                args.adaptive_guards, args.regional_repair_search, args.regional_fold_guard,
                args.regional_hard_lp, args.tucked_local_comparison, args.hard_tucked,
                args.hard_edge_limits, args.regularized_convergence, args.spatial_regularization,
                args.outer_relinearize, args.midline_inequality, args.eligible_rows,
                args.convergence_check)):
            parser.error("--native-correction-trace must be run standalone")
    if args.native_patch_surface_direction and not args.native_patch_existing_strain_guard:
        parser.error("--native-patch-surface-direction requires --native-patch-existing-strain-guard")
    if args.native_patch_existing_strain_guard and not (args.native_patch_repair and args.native_patch_strain_guard):
        parser.error("--native-patch-existing-strain-guard requires --native-patch-repair and --native-patch-strain-guard")
    if args.native_patch_geometry_audit and not (args.native_patch_repair and args.native_patch_strain_guard):
        parser.error("--native-patch-geometry-audit requires --native-patch-repair and --native-patch-strain-guard")
    if args.native_patch_strain_guard and not args.native_patch_repair:
        parser.error("--native-patch-strain-guard requires --native-patch-repair")
    if args.native_patch_repair:
        if any((args.native_endpoint_replay,args.native_endpoint_serialization_repair,
                args.native_context_replay,args.native_visibility_audit,args.surface_visibility_audit,
                args.stress_full_weight,args.stress_base_preserving)):
            parser.error("Run --native-patch-repair separately from replay and visibility audits")
        # Reuse P9's H9b parity and guard capture only. No endpoint retraining.
        args.native_context_replay = True
    if args.native_endpoint_serialization_repair and not args.native_endpoint_replay:
        parser.error("--native-endpoint-serialization-repair requires --native-endpoint-replay")
    if args.native_endpoint_replay:
        args.native_context_replay = True
    if args.native_context_replay:
        args.native_visibility_audit = True
    if args.native_visibility_audit:
        args.surface_visibility_audit = True
    if args.surface_visibility_audit and (args.stress_base_preserving or args.bodyslide_preview):
        parser.error("Isolate read-only visibility audit from projection and preview export")
    if args.stress_base_preserving or args.surface_visibility_audit:
        args.stress_full_weight = True
    if args.stress_full_weight:
        if not (args.probe_osp and args.probe_shape) or args.probe_shape=="*":
            parser.error("Full-weight stress test requires a unique OSP and shape")
        if any((args.stress_trace,args.panel_audit,args.visual_audit,args.preview,
                args.edge_backtrack,args.edge_repair,args.spike_guards,args.visual_pose_guards,
                args.reverse_witnesses,args.adaptive_guards,args.regional_hard_lp,
                args.regional_fold_guard,args.regional_repair_search,args.convergence_check,
                args.eligible_rows,args.midline_inequality,args.outer_relinearize,
                args.spatial_regularization,args.regularized_convergence,args.hard_edge_limits,
                args.hard_tucked,args.tucked_local_comparison,args.ws3_fixable)):
            parser.error("Isolate full-weight stress replay from downstream experiments")
    if args.stress_trace:
        if args.panel_audit:
            parser.error("Use one read-only mode at a time")
        args.panel_audit = args.stress_trace
    if args.edge_backtrack:
        args.edge_repair = True
    if args.panel_audit:
        if args.probe_shape or args.visual_audit or not args.probe_osp:
            parser.error("Use --panel-audit with --probe-osp and no other shape selector")
        args.visual_audit = True
        args.probe_shape = "*"
    if args.visual_audit and any((args.edge_repair,args.spike_guards,args.visual_pose_guards,args.reverse_witnesses,args.adaptive_guards,args.regional_hard_lp,
            args.regional_fold_guard,args.regional_repair_search,args.preview,args.bodyslide_preview,
            args.convergence_check,args.eligible_rows,args.midline_inequality,args.outer_relinearize,
            args.spatial_regularization,args.regularized_convergence,args.hard_edge_limits,
            args.hard_tucked,args.tucked_local_comparison,args.ws3_fixable)):
        parser.error("Visual audit is a separate read-only mode")
    if args.edge_repair:
        if args.spike_guards:
            parser.error("Isolate edge repair from spike-guard experiment")
        args.visual_pose_guards = True
    if args.spike_guards:
        args.visual_pose_guards = True
    if args.visual_pose_guards:
        args.reverse_witnesses = True
    if args.reverse_witnesses:
        args.adaptive_guards = True
    if (args.preview or args.bodyslide_preview) and not args.stress_full_weight:
        args.adaptive_guards = True
    if args.adaptive_guards:
        args.regional_repair_search = True
    if args.probe_row_budget<=0:
        parser.error("Probe row budget must be positive")
    explicit_target = bool(args.probe_osp or args.probe_shape or args.probe_sliderset or args.ws3_fixable)
    if args.visual_pose_guards and not (args.probe_osp and args.probe_shape):
        parser.error("Visual pose guards require an explicit OSP and shape")
    if args.bodyslide_preview and not explicit_target:
        parser.error("BodySlide preview requires a unique explicit target or --ws3-fixable")
    if args.ws3_fixable and any((args.probe_osp,args.probe_shape,args.probe_sliderset)):
        parser.error("Choose automatic WS3 selection OR manual OSP and shape")
    if explicit_target and not args.ws3_fixable and not (args.probe_osp and args.probe_shape):
        parser.error("Manual probe requires --probe-osp and --probe-shape")
    if args.probe_shape and not probe_name_key(args.probe_shape) and not (args.visual_audit and args.probe_shape=="*"):
        parser.error("Empty probe shape selector")
    if args.probe_shape_exact and (not args.probe_shape or args.probe_shape == "*"):
        parser.error("--probe-shape-exact requires a named --probe-shape")
    if args.visual_audit and not (args.probe_osp and args.probe_shape):
        parser.error("Visual audit requires an OSP and shape (or quoted *)")
    if explicit_target and not (args.regional_repair_search or args.visual_audit or args.stress_full_weight or args.native_correction_trace):
        parser.error("Alternate shape testing uses --regional-repair-search")
    if args.regional_repair_search:
        args.regional_fold_guard = True
    if args.regional_fold_guard:
        args.regional_hard_lp = True
    if args.regional_hard_lp:
        if any((args.convergence_check,args.outer_relinearize,args.spatial_regularization,
                args.regularized_convergence,args.hard_edge_limits,args.hard_tucked,
                args.tucked_local_comparison)):
            parser.error("isolate regional hard LP from prior experiments")
        args.eligible_rows = args.midline_inequality = True
    if args.tucked_local_comparison:
        args.eligible_rows = args.midline_inequality = True
        args.spatial_regularization = args.hard_tucked = True
    if args.hard_tucked and (not args.spatial_regularization or args.hard_edge_limits or args.regularized_convergence):
        parser.error("hard tucked requires --spatial-regularization without other P4 variants")
    if args.hard_edge_limits and (not args.spatial_regularization or args.regularized_convergence):
        parser.error("hard edges require --spatial-regularization without --regularized-convergence")
    if args.regularized_convergence and not args.spatial_regularization:
        parser.error("regularized convergence requires --spatial-regularization")
    if args.spatial_regularization and (not args.midline_inequality or args.outer_relinearize):
        parser.error("regularization requires --midline-inequality without --outer-relinearize")
    if args.outer_relinearize and not args.midline_inequality:
        parser.error("outer experiment requires --midline-inequality and --eligible-rows")
    if args.midline_inequality and not args.eligible_rows:
        parser.error("midline experiment requires --eligible-rows")
    if args.eligible_rows and args.convergence_check:
        parser.error("isolate row filtering from iteration-count experiment")
    fp = Report.build_fingerprint()
    if fp["engine_hash"][:6] != args.expect_engine:
        raise SystemExit("Engine mismatch: " + fp["engine_hash"])
    if Converter.PROFILE_FIRST_OSP:
        raise SystemExit("Disable profiling for isolated diagnostics")
    pack = Bench.load_test_pack()
    selection = None
    if args.ws3_fixable:
        ceiling_path = Path(Bench.BENCH_DIR)/"ceiling_latest.json"
        if not ceiling_path.is_file():
            raise SystemExit("WS3 ceiling_latest.json missing; run a manual probe instead")
        entry,selection = select_fixable_probe(Bench.normalize_test_entries(pack),
            json.loads(ceiling_path.read_text(encoding="utf-8")))
        shape_query = selection["shape"]
    elif explicit_target:
        entry = select_probe_entry(Bench.normalize_test_entries(pack),args.probe_osp,args.probe_sliderset)
        shape_query = args.probe_shape
    else:
        subset = dict(pack, osps=[e for e in pack["osps"] if "steel p armor" in
                      (e if isinstance(e,str) else e["path"]).lower()])
        entry, = Bench.normalize_test_entries(subset)
        shape_query = "breastplate (bouncy)"
    if args.verbose:
        print("WS5 target",entry["orig_osp"],"shape",shape_query,
              "SliderSets",sorted(entry["slidersets"] or ()),flush=True)
    if Converter.resolve_osp_input(entry["orig_osp"])[2]:
        raise SystemExit("Expected original OSP")
    run, directory = Bench._create_unique_run_dir(prefix="ws5_probe_")
    log_path=Path(directory)/"conversion.log"
    atlas=None
    start = time.perf_counter()
    results = {}
    native_capture = {} if args.bodyslide_preview else None
    native_audit_capture = {}
    if args.native_patch_repair:
        patch_sources = "tools/ws5_probe.py, tools/ws5_native_patch.py"
        if args.native_patch_geometry_audit:
            patch_sources += ", tools/ws5_patch_geometry.py"
        if args.native_patch_surface_direction:
            patch_experiment = "P10d_native_patch_surface_direction"
            patch_task = "WS5:A2-P10d-native-patch-surface-direction"
            patch_hypothesis = "Align buried patch displacement with native body surface normals"
        elif args.native_patch_existing_strain_guard:
            patch_experiment = "P10c_native_patch_existing_strain_guard"
            patch_task = "WS5:A2-P10c-native-patch-existing-strain-guard"
            patch_hypothesis = "Cap growth on already strained H9b edge poses in the coupled native patch solve"
        elif args.native_patch_geometry_audit:
            patch_experiment = "P10b_geometry_attribution"
            patch_task = "WS5:A2-P10b-geometry-attribution"
            patch_hypothesis = "Attribute final P10b worst-edge and fold changes on serialized garment geometry"
        elif args.native_patch_strain_guard:
            patch_experiment = "P10b_native_patch_strain_guard"
            patch_task = "WS5:A2-P10b-native-patch-strain-guard"
            patch_hypothesis = "Constrain coupled native patch corrections against all initially passing edge poses"
        else:
            patch_experiment = "P10_native_patch_repair"
            patch_task = "WS5:A2-P10-native-patch-repair"
            patch_hypothesis = "Directly target connected buried front cloth area at full Plus on the native body"
    experiment = ("P16a_native_replay_cache" if args.capture_replay_cache else
                  "P15c_pre_stress_reference_batch" if args.native_pre_stress_reference_batch else
                  "P15b_pre_stress_reference_search" if args.native_pre_stress_reference_search else
                  "P15a_pre_stress_reference_patch" if args.native_pre_stress_reference_patch else
                  "P14d_pre_stress_projected_repair" if args.native_pre_stress_projected_repair else
                  "P14c_pre_stress_local_repair" if args.native_pre_stress_local_repair else
                  "P14b_pre_stress_clearance_repair" if args.native_pre_stress_clearance_repair else
                  "P14a_pre_stress_authored_repair" if args.native_pre_stress_authored_repair else
                  "P13a_authored_spike_relaxation" if args.native_authored_spike_relaxation else
                  "P12b_fold_guarded_first_bustier" if args.native_fold_guarded_first_bustier else
                  "P12a_half_first_bustier" if args.native_half_first_bustier else
                  "P11b_native_correction_trace" if args.native_correction_trace else
                  patch_experiment if args.native_patch_repair else
                  "P9b1_native_endpoint_serialization_repair" if args.native_endpoint_serialization_repair else "P9b_native_endpoint" if args.native_endpoint_replay else "P9a_native_context" if args.native_context_replay else "P8b_native_visibility" if args.native_visibility_audit else "P8a_surface_visibility" if args.surface_visibility_audit else "P7c_base_preserving" if args.stress_base_preserving else "P7b_full_weight_training" if args.stress_full_weight else "P7a_stress_trace" if args.stress_trace else "P6h_edge_backtrack" if args.edge_backtrack else "P6g_edge_repair" if args.edge_repair else "P6f_panel_audit" if args.panel_audit else "P6e_spike_guards" if args.spike_guards else "P6d_visual_pose_guards" if args.visual_pose_guards else "P6c_visual_mismatch_audit" if args.visual_audit else "P6b_reverse_witnesses" if args.reverse_witnesses else "P6a_adaptive_guards" if args.adaptive_guards else "P5d_cross_outfit" if explicit_target else "P5c_regional_repair_search" if args.regional_repair_search else "P5b_regional_fold_guard" if args.regional_fold_guard else "P5a_regional_hard_lp" if args.regional_hard_lp else "P4d_tucked_local" if args.tucked_local_comparison else (
        "P4d_tucked" if args.hard_tucked else "P4c_edges" if args.hard_edge_limits else "other"))
    print("WS5",run,experiment,flush=True)
    summary = dict(run=run, shapes=results, experiment=experiment, options=vars(args),
                   source=Report.hash_file(__file__),
                   solver=Report.hash_file(SolverV2.__file__), engine=fp["engine_hash"])
    summary["probe_target"] = dict(osp=entry["orig_osp"],shape=shape_query,
                                   slidersets=sorted(entry["slidersets"] or ()),ws3=selection)
    if args.native_correction_trace:
        summary["trace_source"] = Report.hash_file(ws5_pre_stress_trace.__file__)
        summary["correction_source"] = Report.hash_file(ws5_native_correction.__file__)
    if args.regional_hard_lp:
        import ws5_regional
        summary["regional_source"] = Report.hash_file(ws5_regional.__file__)
    verdict = "error"
    previous_workers = Converter.PARALLEL_WORKERS
    console = sys.stdout
    try:
        cache_context = None
        if args.capture_replay_cache:
            import ws5_replay_cache
            cache_context = {}
            cache_inputs = ws5_replay_cache.dependencies(sys.modules[__name__], summary["probe_target"])
        if args.native_patch_repair:
            import ws5_native_patch
            summary["patch_source"] = Report.hash_file(ws5_native_patch.__file__)
            if args.native_patch_geometry_audit:
                import ws5_patch_geometry

                summary["geometry_audit_source"] = Report.hash_file(ws5_patch_geometry.__file__)
        with conversion_output(log_path,args.verbose,"w"):
            bases = Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
            _, schedule = Bench.build_sweep_schedule(bases, step=0.1)
            if (args.visual_audit and not args.panel_audit) or args.visual_pose_guards or args.stress_full_weight or args.native_correction_trace:
                _, plus_schedule = Bench.build_sweep_schedule(Bench._resolve_sweep_bases("PlusXLOnly"),step=1.)
                plus_only = plus_schedule[-1]
        audit_surfaces = {}
        audit_schedule = []
        audit_rest = None
        stage_trace = ws5_stress_trace.StressTrace(Converter,MorphEngine.stack_weighted_deltas,
            lambda stress:ws5_visual_audit.panel_schedule(schedule,stress)) if args.stress_trace else None
        pre_capture = ws5_upstream.PreStressCapture(Converter) if (args.stress_full_weight or args.native_correction_trace) else None
        pre_trace = ws5_pre_stress_trace.PreStressTrace(Converter, MorphEngine.MorphConformEngine) if args.native_correction_trace else None
        def observe(engine, sg, fields, editable, stress, target, shape, legacy=None):
            nonlocal audit_rest
            snapshots = stage_trace.consume(sg,fields,legacy) if stage_trace is not None else None
            pre_sg, source_verts = (None, None)
            if pre_capture is not None:
                pre_sg, source_verts = pre_capture.consume(sg, include_source=True)
            if explicit_target and Bench.is_ignored_helper_shape(shape,target):
                if pre_trace is not None:
                    pre_trace.discard(sg, fields, editable, source_verts=source_verts)
                return
            if args.ws3_fixable or args.probe_shape_exact:
                matched = any(probe_name_key(name)==probe_name_key(shape_query) for name in (target,shape))
            elif args.panel_audit:
                matched = any(q.casefold() in (target.casefold(),shape.casefold()) for q in args.panel_audit)
            elif args.visual_audit and shape_query=="*":
                matched = True
            elif explicit_target:
                matched = any(probe_name_key(shape_query) in probe_name_key(name) for name in (target,shape))
            else:
                matched = "breastplate (bouncy)" in (target + " " + shape).lower()
            if not matched:
                if pre_trace is not None:
                    pre_trace.discard(sg, fields, editable, source_verts=source_verts)
                return
            key = target + " / " + shape
            if explicit_target and results and not (args.visual_audit and shape_query=="*"):
                raise RuntimeError("Ambiguous shape target; narrow --probe-shape/--probe-sliderset: "+
                                   ", ".join([*results,key]))
            if args.verbose:
                print("WS5 sampling", key, flush=True,file=console)
            if args.native_correction_trace:
                trace_report = pre_trace.consume(sg, fields, editable, source_verts=source_verts)
                guards = ws5_visual_audit.extend_guard_schedule(schedule, stress, plus_only)
                guards.extend(
                    dict(pose_key="Tier3:" + p["name"], weights=p["weights"])
                    for p in stress
                    if p["name"] not in {"BustierXL", "WinterOnBustier", "PlusOnBaphomet"}
                )
                native_audit_capture.update(
                    key=key,
                    ref=engine.ref,
                    engine=engine,
                    sg=sg,
                    fields={k: np.array(v, copy=True) for k, v in fields.items()},
                    legacy={k: np.array(v, copy=True) for k, v in legacy.items()},
                    editable=set(editable),
                    stress=stress,
                    guards=guards,
                    target=target,
                    shape=shape,
                    trace=trace_report,
                    pre_sg=pre_sg,
                )
                results[key] = dict(reason="pending_native_correction_trace")
                return
            if args.stress_full_weight:
                control = ws5_upstream.replay(Converter,engine,pre_sg,fields,editable,stress,rounds=pre_capture.rounds)
                ws5_upstream.require_parity(control,legacy)
                if args.native_context_replay:
                    guards=ws5_visual_audit.extend_guard_schedule(schedule,stress,plus_only)
                    guards.extend(dict(pose_key="Tier3:"+p["name"],weights=p["weights"])
                                  for p in stress if p["name"] not in {"BustierXL","WinterOnBustier","PlusOnBaphomet"})
                    native_audit_capture.update(key=key,ref=engine.ref,engine=engine,sg=sg,pre_sg=pre_sg,
                        fields=fields,legacy=legacy,editable=editable,stress=stress,guards=guards,
                        rounds=pre_capture.rounds,schedule=ws5_visual_audit.panel_schedule(schedule,stress),
                        target=target,shape=shape)
                    results[key]=dict(reason="pending_native_patch_repair" if args.native_patch_repair
                                      else "pending_native_context_replay")
                    return
                alternative,training_audit = ws5_upstream.full_training(stress,schedule)
                candidate = ws5_upstream.replay(Converter,engine,pre_sg,fields,editable,alternative,rounds=pre_capture.rounds)
                if candidate.keys()!=legacy.keys() or any(not np.isfinite(v).all() for v in candidate.values()):
                    raise ValueError("Invalid upstream candidate fields")
                if args.surface_visibility_audit:
                    first_name,first = ws5_upstream.first_calibration(Converter,engine,pre_sg,fields,editable,stress)
                    guards = ws5_visual_audit.extend_guard_schedule(schedule,stress,plus_only)
                    projected,projection = upstream_base_projection(engine,sg,fields,editable,
                        stress,guards,legacy,candidate,args.probe_row_budget)
                    if projection.get("status")!="projected":
                        raise ValueError("P7c reconstruction failed: "+str(projection.get("status")))
                    stages = {"pre_stress":fields,"after_first_calibration":first,"h9b":legacy,
                              "p7b":candidate,"p7c":projected}
                    if args.native_visibility_audit:
                        native_audit_capture.update(key=key,ref=engine.ref,sg=sg,stages=stages,
                            schedule=ws5_visual_audit.panel_schedule(schedule,stress),target=target,shape=shape)
                        results[key] = dict(reason="pending_native_visibility_audit",replay_parity=True)
                        return
                    results[key] = ws5_surface_audit.audit(engine,sg,stages,
                        ws5_visual_audit.panel_schedule(schedule,stress),MorphEngine.stack_weighted_deltas)
                    results[key].update(first_calibration=first_name,replay_parity=True,
                        projection_status=projection.get("status"))
                    return
                guards = ws5_visual_audit.extend_guard_schedule(schedule,stress,plus_only)
                label="full_training"
                projection=None
                if args.stress_base_preserving:
                    candidate,projection=upstream_base_projection(engine,sg,fields,editable,
                        stress,guards,legacy,candidate,args.probe_row_budget)
                    label="base_preserving"
                changed = [s for s in legacy if not np.array_equal(candidate[s],legacy[s])]
                if any(s not in editable for s in changed):
                    raise ValueError("Upstream candidate modified a noneditable slider")
                results[key] = ws5_upstream.evaluate(engine,sg,legacy,candidate,guards,
                    pack.get("scoring",{}),Metrics,MorphEngine.stack_weighted_deltas,judge_snapshot,
                    candidate_label=label)
                results[key].update(training=training_audit,changed_sliders=len(changed))
                if projection is not None:
                    results[key]["projection"]=projection
                    if projection.get("status")=="projected":
                        results[key]["dense_sample_protections"]="tucked support fixed on pre-stress material grid; exterior dense recheck pending"
                if native_capture is not None and changed:
                    native_capture.update(key="base_preserving" if args.stress_base_preserving else "full_weight_training",accepted=False,names=changed,
                        legacy=[legacy[s] for s in changed],candidate=[candidate[s] for s in changed],
                        target=target,shape=shape,xf=sg.applied_xf)
                return
            if args.visual_audit:
                if key in results:
                    raise RuntimeError("Ambiguous repeated audit shape: "+key)
                if not audit_surfaces:
                    chosen={p["name"]:p for p in stress}
                    audit_schedule.extend(dict(pose_key=n,weights=chosen[n]["weights"])
                        for n in ("WinterOnBustier","PlusOnBaphomet"))
                    if args.panel_audit:
                        audit_schedule[:] = ws5_visual_audit.panel_schedule(schedule,stress)
                    else:
                        audit_schedule.append(plus_only)
                    ref=engine.ref
                    audit_rest=Metrics.prepare_body_surface(ref.base_verts,ref.base_tri_arr,ref.base_normals)
                    for pose in audit_schedule:
                        body=ref.base_verts+MorphEngine.stack_weighted_deltas(ref.body_eval_deltas,pose["weights"],ref.base_verts)
                        audit_surfaces[pose["pose_key"]]=Metrics.prepare_body_surface(body,ref.base_tri_arr)
                if args.stress_trace:
                    results[key]=ws5_stress_trace.trace_summary(sg,snapshots,audit_schedule,audit_rest,
                        audit_surfaces,pack.get("scoring",{}),Metrics)
                    return
                if args.panel_audit:
                    results[key]=ws5_visual_audit.panel_audit(sg,fields,legacy,audit_schedule,audit_rest,
                        audit_surfaces,pack.get("scoring",{}),Metrics,MorphEngine.stack_weighted_deltas)
                    return
                results[key]=ws5_visual_audit.shape_audit(sg,legacy,audit_schedule,audit_rest,
                    audit_surfaces,pack.get("scoring",{}),Metrics,MorphEngine.stack_weighted_deltas,judge_snapshot)
                return
            guarded_schedule = ws5_visual_audit.extend_guard_schedule(schedule,stress,plus_only) if args.visual_pose_guards else schedule
            results[key] = probe(engine, sg, fields, editable, stress, guarded_schedule, trial=True, legacy=legacy, convergence=args.convergence_check,
                filter_rows=args.eligible_rows, scoring=pack.get("scoring", {}), midline_inequality=args.midline_inequality, outer=args.outer_relinearize, regularize=args.spatial_regularization, reg_convergence=args.regularized_convergence, hard_limits=args.hard_edge_limits, hard_tucked=args.hard_tucked, local_finish=args.tucked_local_comparison, regional=args.regional_hard_lp, fold_guard=args.regional_fold_guard, repair_search=args.regional_repair_search, include_original=explicit_target, row_budget=args.probe_row_budget, adaptive=args.adaptive_guards, reverse_witnesses=args.reverse_witnesses,
                preview_dir=Path(directory)/("preview_"+str(len(results)+1)) if args.preview else None,
                native_capture=native_capture,spike_guard=args.spike_guards,edge_repair=args.edge_repair,edge_backtrack=args.edge_backtrack)
            if native_capture:
                native_capture.update(target=target,shape=shape)
        Converter.PARALLEL_WORKERS = 1
        def observed(*args,**kwargs):
            try:
                return observe(*args,**kwargs)
            except Exception as exc:
                import traceback
                summary["observer_error"] = dict(type=type(exc).__name__,message=str(exc),
                    traceback=traceback.format_exc())
                raise
        with tempfile.TemporaryDirectory(dir=directory) as out:
            if args.native_correction_trace:
                untraced_dir = os.path.join(out, "untraced")
                traced_dir = os.path.join(out, "traced")
                Converter.WS5_OBSERVER = None
                t0 = time.perf_counter()
                with conversion_output(log_path, args.verbose, "a"):
                    failed_untraced = Converter.main(
                        mods=[entry["orig_osp"]],
                        force_fresh=True,
                        no_mo2=True,
                        out_dir_overrides={entry["orig_mod"]: untraced_dir},
                        only_sliderset=sorted(entry["slidersets"] or ()),
                    )
                untraced_seconds = time.perf_counter() - t0
                if failed_untraced:
                    raise RuntimeError("Untraced conversion failed: " + shape_query)

                Converter.WS5_OBSERVER = observed
                t1 = time.perf_counter()
                with pre_capture.installed(), pre_trace.installed(), conversion_output(log_path, args.verbose, "a"):
                    failed = Converter.main(
                        mods=[entry["orig_osp"]],
                        force_fresh=True,
                        no_mo2=True,
                        out_dir_overrides={entry["orig_mod"]: traced_dir},
                        only_sliderset=sorted(entry["slidersets"] or ()),
                    )
                traced_seconds = time.perf_counter() - t1
                pre_trace.clear()
                if not failed and native_audit_capture:
                    overhead_seconds = traced_seconds - untraced_seconds
                    overhead_pct = (
                        round(100.0 * overhead_seconds / untraced_seconds, 2)
                        if untraced_seconds > 0.0
                        else 0.0
                    )
                    timing = {
                        "untraced_seconds": round(untraced_seconds, 3),
                        "traced_seconds": round(traced_seconds, 3),
                        "overhead_seconds": round(overhead_seconds, 3),
                        "overhead_pct": overhead_pct,
                        "overhead_above_10pct": bool(overhead_pct > 10.0),
                    }
                    summary["timing"] = timing
                    try:
                        fp_trace = patch_fingerprint(
                            entry["orig_osp"], native_audit_capture, check_mode="P11b:native"
                        )
                        summary["fingerprint"] = fp_trace
                        if fp_trace["engine_hash"] != summary["engine"]:
                            raise RuntimeError("Engine changed during native correction trace capture")
                        report = ws5_native_correction.run(
                            untraced_dir,
                            traced_dir,
                            native_audit_capture,
                            Bench,
                            Converter,
                            MorphEngine,
                            Metrics,
                            judge_snapshot,
                            pack.get("scoring", {}),
                            timing=timing,
                            half_first_bustier=args.native_half_first_bustier,
                            fold_guard_locks=lock_masks if args.native_fold_guarded_first_bustier else None,
                            authored_spike_locks=lock_masks if (args.native_authored_spike_relaxation
                                                                 or args.native_pre_stress_authored_repair) else None,
                            pre_stress_repair=args.native_pre_stress_authored_repair,
                            pre_stress_clearance_locks=lock_masks if (
                                args.native_pre_stress_clearance_repair or args.native_pre_stress_local_repair
                                or args.native_pre_stress_projected_repair or args.native_pre_stress_reference_patch
                                or args.native_pre_stress_reference_search or args.native_pre_stress_reference_batch
                            ) else None,
                            pre_stress_local=args.native_pre_stress_local_repair,
                            pre_stress_projected=args.native_pre_stress_projected_repair,
                            pre_stress_reference_patch=args.native_pre_stress_reference_patch,
                            pre_stress_reference_search=args.native_pre_stress_reference_search,
                            pre_stress_reference_batch=args.native_pre_stress_reference_batch,
                            cache_context=cache_context,
                        )
                        results[native_audit_capture["key"]] = report
                        if args.capture_replay_cache:
                            summary["replay_cache"] = ws5_replay_cache.publish(
                                sys.modules[__name__], directory, summary, native_audit_capture,
                                cache_context, report, pack.get("scoring", {}), cache_inputs,
                            )
                    except Exception as exc:
                        import traceback
                        summary["native_audit_error"] = dict(
                            type=type(exc).__name__,
                            message=str(exc),
                            traceback=traceback.format_exc(),
                        )
                        if isinstance(exc, ws5_native_correction.EditableSerializationParityError):
                            summary["native_audit_error"]["diagnostics"] = exc.diagnostics
                        raise
            else:
                Converter.WS5_OBSERVER = observed
                with (stage_trace.installed() if stage_trace else pre_capture.installed() if pre_capture else nullcontext()):
                    with conversion_output(log_path,args.verbose,"a"):
                        failed = Converter.main(mods=[entry["orig_osp"]], force_fresh=True, no_mo2=True,
                            out_dir_overrides={entry["orig_mod"]: os.path.join(out,"converted")},
                            only_sliderset=sorted(entry["slidersets"] or ()))
                    if args.native_visibility_audit and not failed and native_audit_capture:
                        try:
                            if args.native_patch_repair:
                                fp = patch_fingerprint(entry["orig_osp"],native_audit_capture)
                                summary["fingerprint"] = fp
                                if fp["engine_hash"] != summary["engine"]:
                                    raise RuntimeError("Engine changed during native patch capture")
                                report = ws5_native_patch.run(Path(out)/"converted",native_audit_capture,
                                    Bench,Converter,MorphEngine,directory,Metrics,judge_snapshot,pack.get("scoring",{}),
                                    lock_masks,movement_groups,build_midline_model,args.probe_row_budget,
                                    strain_guard=args.native_patch_strain_guard,
                                    geometry_audit=args.native_patch_geometry_audit,
                                    existing_strain_guard=args.native_patch_existing_strain_guard,
                                    surface_direction=args.native_patch_surface_direction)
                                atlas = report["visual_comparison"]["atlas"]
                            elif args.native_endpoint_replay:
                                report = ws5_native_endpoint.run(Path(out)/"converted",native_audit_capture,
                                    Bench,Converter,MorphEngine,directory,Metrics,judge_snapshot,pack.get("scoring",{}),
                                    lock_masks,movement_groups,build_midline_model,args.probe_row_budget,
                                    serialization_repair=args.native_endpoint_serialization_repair)
                                atlas = report["visual_comparison"]["atlas"]
                            elif args.native_context_replay:
                                report = ws5_native_context.run(Path(out)/"converted",native_audit_capture,
                                    Bench,Converter,MorphEngine,directory,Metrics,judge_snapshot,pack.get("scoring",{}))
                                atlas = report["visual_comparison"]["atlas"]
                            else:
                                report = ws5_native_audit.run(Path(out)/"converted",native_audit_capture,
                                    Bench,Converter,MorphEngine,directory)
                                atlas = report["atlas"]
                            results[native_audit_capture["key"]].update(report)
                        except Exception as exc:
                            import traceback
                            summary["native_audit_error"] = dict(type=type(exc).__name__,message=str(exc),
                                traceback=traceback.format_exc())
                            raise
                    if args.bodyslide_preview and not failed and len(results)==1 and (args.stress_full_weight or "regional" in next(iter(results.values()))):
                        try:
                            summary["bodyslide_preview"] = ws5_native.export_native(Path(out)/"converted",
                                Path(directory)/"bodyslide_preview",native_capture,Converter)
                        except (ValueError,OSError) as exc:
                            summary["bodyslide_preview_error"] = str(exc)
                            print("BodySlide preview refused:",exc,file=console,flush=True)

        if args.panel_audit:
            found={part.casefold() for k in results for part in k.split(" / ")}
            summary["missing_panels"]=[q for q in args.panel_audit if q.casefold() not in found]
            if summary["missing_panels"]:
                print("Missing panels",summary["missing_panels"])
        if failed or not results:
            observer_error = summary.get("observer_error",{})
            detail = (": "+observer_error["type"]+": "+observer_error["message"]) if observer_error else ""
            raise RuntimeError("Conversion failed or no requested shape matched: "+shape_query+detail)
        if args.tucked_local_comparison and any(
                "local_edge05_audit" not in data.get("hard_tucked",{}) for data in results.values()):
            raise RuntimeError("Incomplete tucked/local experiment")
        if args.regional_hard_lp and any("regional" not in data for data in results.values()):
            raise RuntimeError("Incomplete regional experiment")
        if args.regional_fold_guard and any(not data["regional"]["fold_guard"] for data in results.values()):
            raise RuntimeError("Incomplete fold-guard experiment")
        if args.regional_repair_search and any("seed_selection" not in data["regional"]
                for data in results.values()):
            raise RuntimeError("Incomplete regional search")
        if args.stress_trace and (summary.get("missing_panels") or any("trace_overview" not in d for d in results.values())):
            raise RuntimeError("Incomplete stress trace")
        verdict = "observed"
    finally:
        Converter.WS5_OBSERVER = None
        Converter.PARALLEL_WORKERS = previous_workers
        if sys.platform == 'win32':
            summary['peak_working_set_bytes'] = peak_working_set_bytes()
        summary["seconds"] = round(time.perf_counter()-start, 2)
        report = Path(directory)/"probe.json"
        report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        compact = ws5_preview.compact_report(summary)
        compact_path = Path(directory)/"probe_summary.json"
        compact_path.write_text(json.dumps(compact,indent=2),encoding="utf-8")
        # The detailed report already holds every pose and candidate. Keep
        # the ledger to run identity, aggregate results and a report pointer.
        ledger = {k:compact[k] for k in ("run","seconds","experiment","engine","probe_target") if k in compact}
        ledger["detail_file"] = str(report)
        if "replay_cache" in summary:
            ledger["replay_cache"] = summary["replay_cache"]
        ledger["shapes"] = {name:dict(reason=data.get("reason"),selected=data.get("selected"),
            h9b_totals=data.get("h9b_totals"),candidate_totals=data.get("candidate_totals"),candidates={key:dict(accepted=v["accepted"],
                judge_totals=v["judge_totals"]) for key,v in data.get("scales",{}).items()})
            for name,data in compact["shapes"].items()}

        if args.native_correction_trace:
            ledger["trace_source"] = summary.get("trace_source")
            ledger["correction_source"] = summary.get("correction_source")
            if "timing" in summary:
                ledger["timing"] = summary["timing"]
            if "peak_working_set_bytes" in summary:
                ledger["peak_working_set_bytes"] = summary["peak_working_set_bytes"]
            for name, data in compact["shapes"].items():
                ledger["shapes"][name].update({
                    k: data[k] for k in (
                        "byte_parity",
                        "guard_count",
                        "counts",
                        "reconstruction",
                        "stage_totals",
                        "pre_stress_distortion_totals",
                        "conform_input_spike_totals",
                        "serialization_drift_totals",
                        "native_judge",
                        "half_first_bustier",
                        "fold_guarded_first_bustier",
                        "authored_spike_relaxation",
                        "pre_stress_authored_repair",
                        "pre_stress_clearance_repair",
                        "pre_stress_local_repair",
                        "pre_stress_projected_repair",
                        "pre_stress_reference_patch",
                        "pre_stress_reference_search",
                        "pre_stress_reference_batch",
                    ) if k in data
                })
        elif args.native_patch_repair:
            ledger["patch_source"] = summary.get("patch_source")
            if args.native_patch_geometry_audit:
                ledger["geometry_audit_source"] = summary.get("geometry_audit_source")
            for name,data in compact["shapes"].items():
                patch = data.get("native_judge",{}).get("patch",{})
                ledger["shapes"][name].update({k:patch[k] for k in
                    ("h9b_totals","candidate_totals","strict_shadow_pass") if k in patch})
        fp_ledger = summary.get("fingerprint", fp) if args.native_correction_trace else fp
        Report.append_experiment(os.path.join(Bench.BENCH_DIR, "experiments.jsonl"), run,
            ("Verify a data-only replay cache against native H9b bytes and all guard scores" if args.capture_replay_cache else
             "Test all clean reference patches for clearance before choosing a stress replay candidate" if args.native_pre_stress_reference_batch else
             "Screen all eligible reference patch centers and guard the best clean gain" if args.native_pre_stress_reference_search else
             "Reconstruct one local authored morph patch from bound reference deformation" if args.native_pre_stress_reference_patch else
             "Project each local edit against pose clearance before spike and surface checks" if args.native_pre_stress_projected_repair else
             "Screen each local edit for removed and introduced spikes before clearance" if args.native_pre_stress_local_repair else
             "Select pre-stress spike edits and require surface clearance before H9b replay" if args.native_pre_stress_clearance_repair else
             "Test the same decoded P13a edits before unchanged H9b stress replay" if args.native_pre_stress_authored_repair else
             "Test one-ring relaxation of the authored BreastsNewSH field at persistent spikes with protected support frozen" if args.native_authored_spike_relaxation else
             "Test attenuation at first BustierXL fold vertices only where sampled clearance allows it" if args.native_fold_guarded_first_bustier else
             "Test whether halving the first BustierXL residual reduces retained folds without losing clearance" if args.native_half_first_bustier else
             "Verify traced/untraced native OSD byte parity and decompose signed per-pose stage corrections with complete fixed context" if args.native_correction_trace else
             patch_hypothesis if args.native_patch_repair else
             "Revert coupled groups with serialized base drift and recheck unchanged P9b guards" if args.native_endpoint_serialization_repair else
             "Full-endpoint native-context replay and group-protected base-preserving transfer" if args.native_endpoint_replay else
             "Attribute on-disk morph mismatch and replay unchanged stress with complete fixed native slider context" if args.native_context_replay else
             "Compare serialized outfit body/cloth with reference geometry and visualize central openings" if args.native_visibility_audit else
             "Compare actual front-view projected clipping area at identical camera coordinates before/after stress and P7b" if args.surface_visibility_audit else
             "Jointly project full-weight endpoint corrections with zero base-pose increments and protected slider caps" if args.stress_base_preserving else
             "Train both stacked stress poses at full sweep weights with exact H9b replay control" if args.stress_full_weight else
             "Trace actual stress-stage contributions to final worst edges" if args.stress_trace else
             "Evaluate region-aware edge progress and quarter-step backtracking with unchanged safety gates" if args.edge_backtrack else
             "Target stress-amplified edges with unchanged regional hard floors" if args.edge_repair else
             "Compare midline collision depth and edge growth before and after stress" if args.panel_audit else
             "Add judge-aligned corner edge and local-deviation tangent spike guards" if args.spike_guards else
             "Add exact visual presets to unchanged full-sweep regional guard set" if args.visual_pose_guards else
             "Read-only comparison of exact visual presets and collision eligibility" if args.visual_audit else
             "Test judge-matched reverse body-poke gains using unchanged regional guards" if args.reverse_witnesses else
             "Test anchor constraint generation with full LP audit and HiGHS IPM" if args.adaptive_guards else
             "Compare the guarded regional solver on another configured outfit/shape"
             if explicit_target else
             "Test shallow vertex-focused alternative regional repairs under the same hard guards"
             if args.regional_repair_search else
             "Test judge-aligned fold trigger constraints on the same localized hard LP"
             if args.regional_fold_guard else
             "Test a single localized hard tangent LP with full-shape rollback"
             if args.regional_hard_lp else
             "Compare local and global edge contraction on identical frozen tucked supports"
             if args.tucked_local_comparison else
             "Compare frozen tucked support with and without edge .5 bound against lambda .25 96-step control"
             if args.hard_tucked else
             "Compare hard edge-vector bounds .25/.5 against lambda .25 96-step control"
             if args.hard_edge_limits else
             "Compare lambda .25 fixed 24/96/192 and 96+96 refreshed with same total cap"
             if args.regularized_convergence else
             "Compare topology edge regularization strengths against no regularization and half-step"
             if args.spatial_regularization else
             "Compare fixed 48 steps vs 24+24 refreshed tangent and half-step after H9b"
             if args.outer_relinearize else
             "Test one-sided midline inequality versus X-freeze at fixed filtered objective"
             if args.midline_inequality else
             "Test oracle and overhang training-row filtering after H9b at 24 iterations"
             if args.eligible_rows else
             "Compare 24 and 192 iterations of the same bounded residual after H9b"
             if args.convergence_check else
             "Test a bounded joint residual after H9b on the unchanged pre-stress grid"),
            "tools/ws5_replay_cache.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if args.capture_replay_cache else
            "tools/ws5_prestress_clearance.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if (args.native_pre_stress_clearance_repair or args.native_pre_stress_local_repair
                or args.native_pre_stress_projected_repair or args.native_pre_stress_reference_patch
                or args.native_pre_stress_reference_search or args.native_pre_stress_reference_batch) else
            "tools/ws5_prestress_repair.py, tools/ws5_authored_spike.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if args.native_pre_stress_authored_repair else
            "tools/ws5_authored_spike.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if args.native_authored_spike_relaxation else
            "tools/ws5_bustier_residual.py, tools/ws5_upstream.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if args.native_fold_guarded_first_bustier else
            "tools/ws5_upstream.py, tools/ws5_native_correction.py, tools/ws5_probe.py" if args.native_half_first_bustier else
            "tools/ws5_probe.py, tools/ws5_pre_stress_trace.py, tools/ws5_native_correction.py" if args.native_correction_trace else
            patch_sources if args.native_patch_repair else
            "tools/ws5_probe.py, tools/ws5_native_endpoint.py" if args.native_endpoint_replay else
            "tools/ws5_probe.py, tools/ws5_native_context.py" if args.native_context_replay else
            "tools/ws5_probe.py, tools/ws5_native_audit.py" if args.native_visibility_audit else
            "tools/ws5_probe.py, tools/ws5_surface_audit.py, tools/ws5_upstream.py" if args.surface_visibility_audit else
            "tools/ws5_probe.py, tools/ws5_upstream.py" if args.stress_full_weight else
            "tools/ws5_probe.py, tools/ws5_stress_trace.py" if args.stress_trace else
            "tools/ws5_probe.py, tools/ws5_regional.py" if args.regional_hard_lp else
            "tools/ws5_probe.py, SolverV2.py, Converter.py", fp_ledger, fp_ledger, ledger,
            verdict, author="agent", task=("WS5:A2-P16a-native-replay-cache" if args.capture_replay_cache else
                "WS5:A2-P15c-pre-stress-reference-batch" if args.native_pre_stress_reference_batch else
                "WS5:A2-P15b-pre-stress-reference-search" if args.native_pre_stress_reference_search else
                "WS5:A2-P15a-pre-stress-reference-patch" if args.native_pre_stress_reference_patch else
                "WS5:A2-P14d-pre-stress-projected-repair" if args.native_pre_stress_projected_repair else
                "WS5:A2-P14c-pre-stress-local-repair" if args.native_pre_stress_local_repair else
                "WS5:A2-P14b-pre-stress-clearance-repair" if args.native_pre_stress_clearance_repair else
                "WS5:A2-P14a-pre-stress-authored-repair" if args.native_pre_stress_authored_repair else
                "WS5:A2-P13a-authored-spike-relaxation" if args.native_authored_spike_relaxation else
                "WS5:A2-P12b-fold-guarded-first-bustier" if args.native_fold_guarded_first_bustier else
                "WS5:A2-P12a-half-first-bustier" if args.native_half_first_bustier else
                "WS5:A2-P11b-native-correction-trace" if args.native_correction_trace else
                patch_task if args.native_patch_repair else
                "WS5:A2-P9b1-native-endpoint-serialization-repair" if args.native_endpoint_serialization_repair else "WS5:A2-P9b-native-endpoint" if args.native_endpoint_replay else "WS5:A2-P9a-native-context" if args.native_context_replay else "WS5:A2-P8b-native-visibility" if args.native_visibility_audit else "WS5:A2-P8a-surface-visibility" if args.surface_visibility_audit else "WS5:A2-P7c-base-preserving" if args.stress_base_preserving else "WS5:A2-P7b-full-weight-training" if args.stress_full_weight else "WS5:A2-P7a-stress-trace" if args.stress_trace else "WS5:A2-P6h-edge-backtrack" if args.edge_backtrack else "WS5:A2-P6g-edge-repair" if args.edge_repair else "WS5:A2-P6f-panel-audit" if args.panel_audit else "WS5:A2-P6e-spike-guards" if args.spike_guards else "WS5:A2-P6d-visual-pose-guards" if args.visual_pose_guards else "WS5:A2-P6c-visual-audit" if args.visual_audit else "WS5:A2-P6b-reverse-witnesses" if args.reverse_witnesses else "WS5:A2-P6a-adaptive" if args.adaptive_guards else "WS5:A2-residual-P5d-cross-outfit" if explicit_target else "WS5:A2-residual-P5c-repair-search" if args.regional_repair_search else "WS5:A2-residual-P5b-fold-guard" if args.regional_fold_guard else "WS5:A2-residual-P5a-local-hard-lp" if args.regional_hard_lp else "WS5:A2-residual-P4d-local" if args.tucked_local_comparison else
                "WS5:A2-residual-P4d-hard-tucked" if args.hard_tucked else
                "WS5:A2-residual-P4c-hard-edges" if args.hard_edge_limits else
                "WS5:A2-residual-P4b-reg-convergence" if args.regularized_convergence else
                "WS5:A2-residual-P4-regularize" if args.spatial_regularization else
                "WS5:A2-residual-P3-relinearize" if args.outer_relinearize else
                "WS5:A2-residual-P2-midline" if args.midline_inequality else
                "WS5:A2-residual-P2-rows" if args.eligible_rows else
                "WS5:A2-residual-P1" if args.convergence_check else "WS5:A2-residual"), notes=" ".join(sys.argv))
        status=verdict
        if verdict=="observed" and args.native_patch_repair:
            outcomes=[data.get("native_judge",{}).get("patch",{}) for data in results.values()]
            status="shadow pass" if all(o.get("strict_shadow_pass") for o in outcomes) else "shadow rejected"
            if not any(outcomes):
                status=", ".join(sorted({data["reason"] for data in results.values()}))
        suffix=f" | Atlas {Path(atlas).name}" if atlas else ""
        if args.native_correction_trace and verdict=="observed" and "timing" in summary:
            suffix+=f" | Overhead {summary['timing']['overhead_pct']:.1f}%"
            if summary.get("peak_working_set_bytes"):
                suffix+=f" | RSS {summary['peak_working_set_bytes'] / (1024 ** 2):.0f} MiB"
        if verdict=="error" and log_path.exists():
            suffix+=f" | Log {log_path.name}"
        print(f"WS5 {status} | Summary {compact_path}{suffix}",flush=True)
        if args.verbose:
            print("WS5 details", report)
        if "bodyslide_preview" in summary:
            print("BodySlide preview", Path(directory)/"bodyslide_preview")
        for key, data in results.items():
            reg = data.get("regional",{})
            if args.verbose:
                print(key, data["reason"],"selected",reg.get("selected","H9b"))
            if "preview" in reg:
                print("Preview",Path(directory)/"preview_1" if len(results)==1 else directory,
                      "candidate",reg["preview"]["candidate"],"accepted",reg["preview"]["accepted"])

    return 0


if __name__ == "__main__":
    sys.exit(main())









