"""Screen shared-slider clearance recovery and shape correction on cached garments."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import block_diag, csr_matrix, hstack, vstack
from scipy.sparse.linalg import lsqr

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_native_endpoint import dense_grid
from ws5_retarget_audit import audit, preserve_group_offsets, supported_pre_stress
from ws5_retarget_contact_feasibility import PoseWitnesses, projected_rows
from ws5_retarget_energy import DegenerateGeometry, GarmentEnergy
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


STEPS = 5
BOX = 1.6
STEP_BOX = .6
EDGE_MARGIN = .0001


def judge_edge_cap(metrics, rest_length):
    return np.maximum(rest_length + 4., np.maximum(
        metrics.SPIKE_MIN_LEN, metrics.SPIKE_MIN_RATIO * np.maximum(rest_length, metrics.SPIKE_REST_FLOOR)))


def stretch_envelope(length, cap, initial=None):
    permitted = np.maximum(length, cap)
    return permitted if initial is None else np.minimum(permitted, initial)


def patch_mask(u, v, failed_edges, locked, groups):
    patch = np.zeros_like(locked)
    patch[np.r_[u[failed_edges], v[failed_edges]]] = True
    for _ in range(3):
        connected = patch[u] | patch[v]
        patch[np.r_[u[connected], v[connected]]] = True
    for group in groups:
        if patch[group].any():
            patch[group] = True
    return patch & ~locked


def peak_and_rms(motion):
    lengths = np.linalg.norm(motion, axis=-1)
    return float(lengths.max()), float(np.sqrt(np.mean(lengths**2, axis=-1)).max())


def direction(basis, contact, contact_gap, edges, edge_gap, x, strict_contacts, step_box=STEP_BOX):
    """Minimize edge slack under contact tangent rows and pose travel bounds."""
    c = contact @ basis
    e = edges @ basis
    occupied = np.diff(basis.indptr) > 0
    local_basis = basis[occupied]
    rows = vstack((c, e, local_basis, -local_basis), format="csr")
    current = local_basis @ x
    c_slack = csr_matrix((np.full(len(contact_gap), -1.),
                         (np.arange(len(contact_gap)), np.zeros(len(contact_gap)))),
                        shape=(rows.shape[0], 1))
    idx = np.arange(len(edge_gap)) + len(contact_gap)
    e_slack = csr_matrix((np.full(len(idx), -1.), (idx, np.zeros(len(idx)))),
                        shape=(rows.shape[0], 1))
    upper = np.minimum(BOX, current + step_box)
    lower = np.maximum(-BOX, current - step_box)
    rhs = np.r_[c @ x - contact_gap, e @ x - edge_gap, upper, -lower]
    # The secondary coefficient penalty keeps nonessential slider changes at zero.
    variables = basis.shape[1]
    result = linprog(
        np.r_[np.full(2 * variables, 1e-6), 1., 5.],
        A_ub=hstack((rows, -rows, e_slack, c_slack), format="csr"), b_ub=rhs,
        bounds=[(0., 2.)] * (2 * variables) + [(0., None), (0., 0. if strict_contacts else None)],
        method="highs", options={"time_limit": 25.})
    return result


def expand_local_step(posed, displacement, u, v, permitted, roots, column_roots,
                      direction, gradient, factor, step_box, clearance=None):
    """Increase each coupled group's step as far as its incident edges permit."""
    # Every coefficient in a coupled group receives the same scale in every pose.
    scale = np.full(len(roots), factor)
    current = posed + factor * displacement
    peak = np.linalg.norm(displacement, axis=2).max(axis=0)
    group_peak = np.zeros(len(roots))
    np.maximum.at(group_peak, roots, peak)
    benefit = np.bincount(column_roots, -direction * gradient, minlength=len(roots))
    ceiling = np.minimum(1., step_box / np.maximum(group_peak, 1e-12))
    if clearance is not None:
        rows, rhs = clearance
        grouped = csr_matrix((direction, (np.arange(len(direction)), column_roots)),
                             shape=(len(direction), len(roots)))
        slopes = (rows @ grouped).tocsc()
        remaining = rhs - rows @ (direction * factor)
    order = np.argsort(-benefit, kind="stable")
    edge_roots_u, edge_roots_v = roots[u], roots[v]
    for _ in range(2):
        for root in order:
            if benefit[root] <= 0. or ceiling[root] - scale[root] <= 1e-9:
                continue
            on_u, on_v = edge_roots_u == root, edge_roots_v == root
            incident = on_u ^ on_v
            a, b = u[incident], v[incident]
            delta = ceiling[root] - scale[root]
            if len(a):
                length_vector = current[:, a] - current[:, b]
                slope = np.where(on_u[incident][None, :, None], displacement[:, a], -displacement[:, b])
                aa = np.sum(slope**2, axis=-1)
                bb = np.sum(length_vector * slope, axis=-1)
                cc = np.sum(length_vector**2, axis=-1) - permitted[:, incident]**2
                moves = aa > 1e-20
                if moves.any():
                    # The current point is feasible. The positive quadratic root
                    # is the far edge of the feasible interval for this group.
                    discriminant = np.maximum(bb[moves]**2 - aa[moves] * cc[moves], 0.)
                    reach = (-bb[moves] + np.sqrt(discriminant)) / aa[moves]
                    delta = min(delta, max(0., float(reach.min())))
            if clearance is not None:
                segment = slice(slopes.indptr[root], slopes.indptr[root + 1])
                idx, rates = slopes.indices[segment], slopes.data[segment]
                positive = rates > 1e-12
                if positive.any():
                    delta = min(delta, max(0., float((remaining[idx[positive]] / rates[positive]).min())))
                remaining[idx] -= delta * rates
            if delta > 0.:
                members = roots == root
                current[:, members] += delta * displacement[:, members]
                scale[root] += delta
    return scale[column_roots]


def face_preservation_rows(metrics, rest, current, proposed, tris, u, v, valid, basis):
    """Limit relative edge-vector motion on faces damaged by the unguarded proposal."""
    pose_ids, face_ids = [], []
    for i, (before, after) in enumerate(zip(current, proposed)):
        old, new = [geometry(metrics, rest, pose, tris, u, v, valid)
                    for pose in (before, after)]
        kinds = ("fold", "smear", "crush")
        clean = ~np.logical_or.reduce([old[k] for k in kinds])
        damaged = np.logical_or.reduce([new[k] for k in kinds])
        faces = np.flatnonzero(valid & clean & damaged)
        pose_ids.extend([i] * len(faces))
        face_ids.extend(faces.tolist())
    corners = tris[face_ids]
    points = current[np.asarray(pose_ids, dtype=int)[:, None], corners]
    lengths = np.linalg.norm(points - np.roll(points, 1, axis=1), axis=2)
    bounds = .10 * lengths.min(axis=1)
    ids = np.arange(current.size).reshape(current.shape)[np.asarray(pose_ids, dtype=int)[:, None], corners]
    rows = basis[ids.reshape(-1)] - basis[np.roll(ids, 1, axis=1).reshape(-1)]
    return rows, np.repeat(bounds, 9), len(face_ids)


def stretch_limited_step(basis, posed, u, v, cap, contact, gaps, step_box, *,
                         local_roots=None, preservation=None, soft_reference=None, shape_gradient=None, clearance=None,
                         initial_envelope=None):
    """Recover clearance inside the initial per-edge length envelope."""
    active = gaps > 0.
    gradient = (contact[active] @ basis).T @ gaps[active]
    ids = np.arange(posed.size).reshape(posed.shape)
    edge_ids = np.concatenate((ids[:, u], ids[:, v]), axis=-1)
    vectors = posed[:, u] - posed[:, v]
    lengths = np.linalg.norm(vectors, axis=-1)
    permitted = stretch_envelope(lengths, cap, initial_envelope)
    touched = (np.diff(basis.indptr) > 0).reshape(posed.shape).any(axis=-1)
    relevant = touched[:, u] | touched[:, v]

    def planes(sample, mask):
        vec = sample[:, u] - sample[:, v]
        length = np.linalg.norm(vec, axis=-1)
        normals = vec[mask] / np.maximum(length[mask, None], 1e-12)
        matrix = projected_rows(edge_ids[mask], np.c_[normals, -normals], posed.size) @ basis
        source = np.sum(vectors[mask] * normals, axis=1)
        return matrix, permitted[mask] - source

    # Penalize existing overlong edges while holding a hard cap on further growth.
    excess = np.maximum(lengths - cap, 0.)
    bad = relevant & (excess > 0.)
    if bad.any():
        stretch, _ = planes(posed, bad)
        gradient += 5. * (stretch.T @ excess[bad])
    gradient /= max(1., np.abs(gradient).max(initial=0.))
    if shape_gradient is not None:
        gradient += .25 * shape_gradient / max(1e-12, np.abs(shape_gradient).max(initial=0.))
    initial = relevant & (permitted - lengths < .10)
    matrix, rhs = planes(posed, initial)
    if clearance is not None:
        matrix = vstack((matrix, clearance[0]), format="csr")
        rhs = np.r_[rhs, clearance[1]]
    objective, bounds = gradient, (-.06, .06)
    soft = soft_reference is not None
    if soft:
        rows, limits = preservation
        limits = np.maximum(limits, .0025)
        rows = rows.multiply(1. / limits[:, None]).tocsr()
        count = len(limits) // 9

        def excess_motion(step):
            return float(np.maximum(np.abs(rows @ step).reshape(-1, 9).max(axis=1) - 1., 0.).sum())

        reference_excess = excess_motion(soft_reference)
        weight = .25 * max(0., -float(gradient @ soft_reference)) / max(1., reference_excess)
        slack = csr_matrix((-np.ones(len(limits)),
                            (np.arange(len(limits)), np.repeat(np.arange(count), 9))),
                           shape=(len(limits), count))
        shape_rows = vstack((hstack((rows, slack)), hstack((-rows, slack))), format="csr")
        objective = np.r_[gradient, np.full(count, weight)]
        bounds = [(-.06, .06)] * len(gradient) + [(0., None)] * count
    elif preservation is not None:
        rows, limits = preservation
        matrix = vstack((matrix, rows, -rows), format="csr")
        rhs = np.r_[rhs, limits, limits]
    for attempt in range(3):
        if soft:
            lp_rows = vstack((hstack((matrix, csr_matrix((matrix.shape[0], count)))), shape_rows),
                             format="csr")
            lp_rhs = np.r_[rhs, np.ones(2 * len(limits))]
        else:
            lp_rows, lp_rhs = matrix, rhs
        result = linprog(objective, A_ub=lp_rows, b_ub=lp_rhs, bounds=bounds,
                         method="highs", options={"time_limit": 40. if soft else 22.})
        if not result.success:
            return None, dict(lp_status=int(result.status), lp_message=result.message)
        coefficients = result.x[:len(gradient)]
        displacement = (basis @ coefficients).reshape(posed.shape)
        peak, _ = peak_and_rms(displacement)
        factor = min(1., step_box / max(peak, 1e-12))
        for _ in range(6):
            trial = posed + factor * displacement
            trial_lengths = np.linalg.norm(trial[:, u] - trial[:, v], axis=-1)
            bad = ~(trial_lengths <= permitted)
            if not bad.any():
                if local_roots is not None:
                    roots, column_roots = local_roots
                    scales = expand_local_step(posed, displacement, u, v, permitted, roots,
                                               column_roots, coefficients, gradient, factor, step_box, clearance)
                    local_step = coefficients * scales
                    local_pose = posed + (basis @ local_step).reshape(posed.shape)
                    local_lengths = np.linalg.norm(local_pose[:, u] - local_pose[:, v], axis=-1)
                    growth = float((local_lengths - permitted).max())
                    if soft:
                        base_step = coefficients * factor
                        preserves_faces = (gradient @ (local_step - base_step)
                                           + weight * (excess_motion(local_step) - excess_motion(base_step))
                                           <= 1e-7)
                    else:
                        preserves_faces = (preservation is None
                                           or np.all(np.abs(rows @ local_step) <= limits + 1e-7))
                    if (growth <= 0. and preserves_faces and (clearance is None or
                            np.all(clearance[0] @ local_step <= clearance[1] + 2e-7))):
                        return local_step, dict(lp_status=0, scale=factor,
                                                groups_extended=int(len(np.unique(column_roots[scales > factor + 1e-9]))),
                                                peak_local_scale=float(scales.max(initial=factor)),
                                                peak_edge_growth=growth)
                return coefficients * factor, dict(lp_status=0, scale=factor,
                                                peak_edge_growth=float((trial_lengths - permitted).max()))
            if attempt == 0:
                extra, intervals = planes(trial, bad)
                matrix = vstack((matrix, extra), format="csr")
                rhs = np.r_[rhs, intervals]
                break
            factor *= .5
        if attempt == 1:
            # Tangency can give a zero-width step on a curved length constraint.
            # Require a small interior margin on the faces still blocking it.
            extra, intervals = planes(trial, bad)
            matrix = vstack((matrix, extra), format="csr")
            rhs = np.r_[rhs, intervals - .00015]
    return None, dict(lp_status=0, exact_envelope_rejected=True)


RECOVERY_CONTACT_KEYS = ("pen_confirmed", "pen_tris", "body_poke")


def recovery_contact_ok(before, after):
    """Keep clean poses clean and prevent each panel-wide contact metric from growing."""
    return (not any(not any(a[k] for k in RECOVERY_CONTACT_KEYS)
                    and any(b[k] for k in RECOVERY_CONTACT_KEYS) for a, b in zip(before, after))
            and all(sum(b[k] for b in after) <= sum(a[k] for a in before)
                    for k in RECOVERY_CONTACT_KEYS)
            and max(b["pen_max"] for b in after) <= max(a["pen_max"] for a in before) + 1e-5)


def clearance_planes(contexts, panel, basis, scores, ids, *, offset=None, only=None):
    """Rebase near-contact planes at the LP origin and retain a feasible zero step."""
    blocks, limits = [], []
    for i, (ctx, posed, score) in enumerate(zip(contexts, panel, scores)):
        if any(score[k] for k in RECOVERY_CONTACT_KEYS) or (only is not None and i not in only):
            continue
        rows, gaps, _, _ = ctx.build(posed, ids, posed, guard_margin=.10)
        block = vstack(rows[:2], format="csr") @ basis[i*posed.size:(i+1)*posed.size]
        block.eliminate_zeros()
        use = np.diff(block.indptr) > 0
        block = block[use]
        rhs = -np.concatenate(gaps[:2])[use]
        if offset is not None:
            rhs += block @ offset
        blocks.append(block)
        limits.append(np.maximum(0., rhs - .0001))
    if not blocks:
        return csr_matrix((0, basis.shape[1])), np.empty(0)
    return vstack(blocks, format="csr"), np.concatenate(limits)


def recovery_shape_gradient(m, rest, faces, posed, basis):
    # Use one consistent hinge graph across this update's poses.
    valid = np.logical_and.reduce([m.tri_areas(p, faces) > 1e-4 for p in posed])
    if not valid.any():
        raise DegenerateGeometry("No usable faces for recovery")
    energy = GarmentEnergy(rest, faces[valid])
    gradient = np.empty_like(posed)
    for i, pose in enumerate(posed):
        _, shape = energy.shape(pose)
        _, bend = energy.bending(pose)
        gradient[i] = shape + .20 * bend
    return basis.T @ gradient.ravel()


def run(probe, folder, seed, output, refine_from=None, *, limit_recovery_stretch=False,
        local_recovery_step=False, recovery_steps=None, judge_contact_target=False,
        dense_endpoints=False, repair_pose=None, trace_checkpoints=False,
        preserve_faces_at=None, source_start=None, save_checkpoints=False,
        soft_geometry_at=None, project_seed_groups=False, rotation_recovery=False,
        recovery_contact_check=False, active_clearance=False, verified_state=None,
        trial_panel=None, trial_cap=None, trial_check=None, include_initial=False):
    started = perf_counter()
    local_refinement = bool(refine_from or repair_pose)
    steps, step_box, edge_margin = (3, .15, .003) if local_refinement else (STEPS, STEP_BOX, EDGE_MARGIN)
    if repair_pose:
        step_box = .025
        edge_margin = .00005
    trial_mode = (verified_state is not None or trial_panel is not None or trial_cap is not None
                  or trial_check is not None or include_initial)
    if verified_state is None:
        identity, raw = cache.read_bundle(folder / "replay_cache")
        state = cache.restore(raw, probe)
    else:
        identity, state = verified_state
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, morph, stack = probe.Metrics, probe.MorphEngine, probe.MorphEngine.stack_weighted_deltas
    context = feasibility.pose_context(state, probe)
    sg, _, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        context)
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    guards = state["capture"]["guards"]
    panels = dict(guards=guards, midpoints=midpoints(guards), quarterpoints=midpoints(guards, (.25, .75)))
    schedule = sum(panels.values(), [])
    if trial_panel is not None:
        schedule = list(trial_panel)
        if schedule[:len(guards)] != list(guards) or len({p["pose_key"] for p in schedule}) != len(schedule):
            raise ValueError("Trial panel must start with the original guards and contain distinct pose keys")
        labels = {p["pose_key"]: label for label, panel in panels.items() for p in panel}
        panels = {}
        for pose in schedule:
            panels.setdefault(labels.get(pose["pose_key"], "trial_extra"), []).append(pose)
    automatic = seed is None
    if recovery_steps is None:
        recovery_steps = (4 if limit_recovery_stretch else 8) if automatic else 0
    steps = recovery_steps + 1 if automatic else steps
    eligible = fit.eligible_fields(state, guards)
    anchors = disk
    if automatic:
        if source_start is None:
            fields, names = supported_pre_stress(state, morph, context, eligible)
        else:
            pre_fields, anchors = source_start
            if set(anchors) != set(disk) or any(
                    np.any(np.any(anchors[n] != 0., axis=1) & ~np.any(disk[n] != 0., axis=1))
                    or (n not in eligible and not np.array_equal(anchors[n], disk[n])) for n in disk):
                raise ValueError("Source anchors must preserve fixed fields and existing support")
            fields, names = supported_pre_stress(state, morph, context, eligible,
                                                pre_fields=pre_fields, anchors=anchors)
    else:
        names = list(morph.read_osd(str(seed))[1])
        if not set(names) <= set(eligible):
            raise ValueError("Ineligible seed field")
        fields = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, seed)
    if any(np.any(fields[n][locked] != anchors[n][locked])
           or np.any(fields[n][freeze, 0] != anchors[n][freeze, 0]) for n in names):
        raise ValueError("Seed changes protected coordinates")
    if project_seed_groups:
        delta = np.stack([fields[n] - disk[n] for n in names])
        for n, move in zip(names, delta):
            support = np.any(disk[n] != 0., axis=1)
            if np.any(move[~support]):
                raise ValueError(f"Seed changes sparse support in {n}")
            preserve_group_offsets(move, support, locked, freeze, groups)
        projected = output.with_name("projected_seed.osd")
        fields = fit.serialize(disk, delta, names, state["block_map"], cloth["xf"], morph, projected)
        seed = projected
    def group_drift(solution):
        return max((float(np.abs((solution[n][g] - anchors[n][g])
                                 - (solution[n][g[0]] - anchors[n][g[0]])).max())
                    for n in names for g in groups), default=0.)

    if group_drift(fields) > fit.ROUNDTRIP_TOL:
        raise ValueError("Seed changes protected group offsets")
    def poses(solution):
        return np.asarray([sg.verts + stack(solution, p["weights"], sg.verts)
                           for p in schedule], dtype=float)

    start = poses(fields)
    rest_length = np.linalg.norm(rest[u] - rest[v], axis=1)
    cap = judge_edge_cap(m, rest_length)
    start_length = np.linalg.norm(start[:, u] - start[:, v], axis=-1)
    if trial_cap is not None:
        cap = np.asarray(trial_cap, dtype=float)
        if cap.shape != start_length.shape or not np.isfinite(cap).all() or np.any(cap < 0.):
            raise ValueError("Trial cap must give a finite nonnegative limit for each pose and edge")
    cap_by_pose = np.broadcast_to(cap, start_length.shape)
    initial_envelope = stretch_envelope(start_length, cap)
    edge_gap = start_length - cap
    failed_edges = (edge_gap > 0.).any(axis=0)
    patch = patch_mask(u, v, failed_edges, locked, groups)
    if repair_pose:
        match = next(((i, p["weights"]) for i, p in enumerate(schedule)
                      if p["pose_key"] == repair_pose), None)
        if match is None:
            raise ValueError(f"Unknown contact repair pose: {repair_pose}")
        i, weights = match
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr)
        eps = float(scoring.get("eps", m.DEFAULT_VISIBILITY_EPS))
        hit = m.query_signed_distance(samples @ start[i], surface, eps=eps)["confirmed"]
        hit &= np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
        implicated = np.zeros(len(rest), dtype=bool)
        implicated[samples[hit].indices] = True
        patch = patch_mask(u, v, implicated[u] | implicated[v], locked, groups)
        if not patch.any():
            raise ValueError(f"No editable confirmed contact near {repair_pose}")
    if automatic:
        # The recovery step may need to move material outside the stretch patch.
        patch = ~locked
    basis, index = movement_map(schedule, names, fields, locked | ~patch, freeze, groups, True)
    nonzero = np.flatnonzero(np.diff(basis.indptr))
    pose_ids = np.arange(start[0].size).reshape(start[0].shape)
    available = basis[nonzero]
    sample_ok = (samples @ patch.astype(float)) > 0.
    sample_ok &= np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    z = oracle["rest_body_z"]
    sample_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][sample_ok]
    touched = patch[u] | patch[v]
    touched_edges = np.flatnonzero(touched)
    x = np.zeros(len(index))
    if refine_from:
        warm = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, refine_from)
        x = np.array([(warm[names[s]][vertices, axis] - fields[names[s]][vertices, axis]).mean()
                      for vertices, axis, s in index])
        error = np.abs(start + (basis @ x).reshape(start.shape) - poses(warm)).max()
        if error > 2e-5:
            raise ValueError(f"Warm fit differs from shared basis by {error:.6f}u")
    current = start + (basis @ x).reshape(start.shape)
    contexts = []
    material = samples[sample_ok]
    for p, posed, warm_pose, pose_cap in zip(schedule, start, current, cap_by_pose):
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, p["weights"], body.base_verts), body.base_tri_arr)
        endpoint = p["pose_key"] in ("BustierXL@1", "PlusOnBaphomet@1")
        dense = (endpoint and (bool(refine_from) or dense_endpoints)) or p["pose_key"] == repair_pose
        pose_samples, pose_z = material, sample_z
        if dense:
            faces = tris[oracle["tri_ok"] & patch[tris].any(axis=1)]
            ids, bary = dense_grid(rest, faces, [posed, warm_pose], spacing=.4)
            ids, bary = ids[len(rest):], bary[len(rest):]
            extra = csr_matrix((bary.ravel(), (np.repeat(np.arange(len(ids)), 3), ids.ravel())),
                               shape=(len(ids), len(rest)))
            pose_samples = vstack((material, extra), format="csr")
            pose_z = np.r_[sample_z, extra @ z]
        ctx = PoseWitnesses(m, surface, rest_surface, rest, tris, pose_samples, pose_z,
                            oracle, scoring, posed, u, v, pose_cap)
        # Preserve the seed floor. Give the two diagnosed contacts a small buffer.
        q, _ = ctx.forward(posed)
        ctx.target = np.minimum(q["signed_dist"], .003 if dense else -ctx.eps)
        if automatic:
            ctx.target.fill(-ctx.eps if judge_contact_target else .001)
            ctx.reverse_limit.fill(ctx.eps)
        if refine_from and dense:
            ctx.reverse_margin = .006
            ctx.reverse_limit[ctx.reverse_limit <= ctx.eps] = -.003
        if repair_pose:
            # Keep existing exclusions and give the local patch clearance headroom.
            # Reverse targets retain the original Judge tolerance at every pose.
            if p["pose_key"] == repair_pose:
                ctx.target.fill(.003)
            else:
                ctx.target = np.minimum(q["signed_dist"], -.5 * ctx.eps)
        if active_clearance:
            ctx.reverse_margin = .10
        contexts.append(ctx)
    def judge(panel):
        return [probe.judge_snapshot(sg, posed.astype(sg.verts.dtype), ctx.surface, rest_surface,
                                     oracle, scoring, p["pose_key"])
                for posed, ctx, p in zip(panel, contexts, schedule)]

    ref_scores = judge(start)
    recovery_faces = tris[valid & patch[tris].any(axis=1)]
    nonlinear_recovery = rotation_recovery or recovery_contact_check or active_clearance or trial_check is not None
    accepted_scores = ref_scores

    def checked_step(step, before, records, factors=(1., .5, .25, .125, .0625)):
        # The length envelope permits an existing excess but forbids making it worse.
        length = np.linalg.norm(before[:, u] - before[:, v], axis=2)
        envelope = stretch_envelope(length, cap, initial_envelope)
        delta = (basis @ step).reshape(start.shape)
        for factor in factors:
            posed = before + factor * delta
            growth = float((np.linalg.norm(posed[:, u] - posed[:, v], axis=2) - envelope).max())
            record = dict(factor=factor, envelope_growth=growth if np.isfinite(growth) else None)
            records.append(record)
            if not growth <= 0.:
                continue
            if trial_check is not None:
                record["trial_check_pass"] = bool(trial_check(posed))
                if not record["trial_check_pass"]:
                    continue
            scores = judge(posed)
            record["contact"] = {k: sum(b[k] for b in scores) for k in RECOVERY_CONTACT_KEYS}
            record["max_penetration"] = max(b["pen_max"] for b in scores)
            record["new_contact_poses"] = [
                pose["pose_key"] for pose, before_score, after_score in zip(schedule, accepted_scores, scores)
                if not any(before_score[k] for k in RECOVERY_CONTACT_KEYS)
                and any(after_score[k] for k in RECOVERY_CONTACT_KEYS)]
            record["contact_ok"] = recovery_contact_ok(accepted_scores, scores)
            if record["contact_ok"]:
                return factor * step, scores
        return None, accepted_scores
    for i, score in enumerate(ref_scores[:len(guards)]):
        if not (automatic or repair_pose) and any(score[k] for k in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts")):
            raise ValueError(f"P18j clearance failed to reproduce at {schedule[i]['pose_key']}")
    seed_pokes = sum(score["body_poke"] for score in ref_scores)
    print(f"Seed body pokes {seed_pokes} across {len(schedule)} poses. Editable vertices {patch.sum()}.", flush=True)
    report = dict(capture=identity["run"], seed="supported_pre_stress" if automatic else str(seed), patch_vertices=np.flatnonzero(patch).tolist(),
                  seed_over_limit_edges=np.flatnonzero(failed_edges).tolist(), variables=len(index),
                  seed_support_expansion=sum(int((np.any(fields[n] != 0, axis=1)
                                                  & ~np.any(disk[n] != 0, axis=1)).sum()) for n in names),
                  repair_pose=repair_pose, warm_start=str(refine_from) if refine_from else None,
                  settings=dict(iterations=steps, recovery_steps=recovery_steps, coordinate_box=BOX, step_box=step_box,
                                edge_margin=edge_margin, limit_recovery_stretch=limit_recovery_stretch,
                                local_recovery_step=local_recovery_step, judge_contact_target=judge_contact_target,
                                dense_endpoints=dense_endpoints,
                                contact_eps=contexts[0].eps), trials=[])
    if trial_mode:
        report["trial_only"] = True
    if source_start is not None:
        report["seed"] = "source_refit_supported_pre_stress"
    if nonlinear_recovery:
        report["settings"].update(nonlinear_recovery=True, rotation_recovery=rotation_recovery, active_clearance=active_clearance)

    def serialize(coefficients, artifact):
        delta = np.zeros((len(names), len(rest), 3))
        for value, (vertices, axis, slider) in zip(coefficients, index):
            delta[slider, vertices, axis] = value
        return fit.serialize(fields, delta, names, state["block_map"], cloth["xf"], morph, artifact)

    def checkpoint(label, coefficients):
        folder = output.parent / "checkpoints"
        folder.mkdir(exist_ok=True)
        decoded = serialize(coefficients, folder / f"{label}.osd")
        if trace_checkpoints:
            scores = dict(zip((p["pose_key"] for p in schedule), judge(poses(decoded))))
            (folder / f"{label}.json").write_text(json.dumps(scores, allow_nan=False), encoding="utf-8")

    # Global pose coordinate indices keep every constraint tied to the same fields.
    options = []
    recovery = None
    group_roots = np.array([vertices[0] for vertices, _, _ in index], dtype=int)
    vertex_roots = np.arange(len(rest))
    for vertices, _, _ in index:
        vertex_roots[vertices] = vertices[0]
    local_roots = (vertex_roots, group_roots) if local_recovery_step else None
    edge_cuts, edge_rhs = [], []
    for i in range(steps + 1):
        contact_blocks, contact_gaps, edge_blocks, edge_gaps, violations = [], [], [], [], []
        for ctx, posed, pose_cap in zip(contexts, current, cap_by_pose):
            rows, gaps, _, info = ctx.build(posed, pose_ids, posed)
            contact_blocks.append(vstack(rows[:2], format="csr"))
            contact_gaps.extend(gaps[:2])
            violations.append(info)
            # Every edge reachable by the patch is included near the ceiling.
            vec = posed[u[touched_edges]] - posed[v[touched_edges]]
            length = np.linalg.norm(vec, axis=1)
            use = (length > pose_cap[touched_edges] - 2. * np.sqrt(3.) * step_box)
            e = touched_edges[use]
            normals = vec[use] / np.maximum(length[use, None], 1e-12)
            edge_blocks.append(projected_rows(np.c_[pose_ids[u[e]], pose_ids[v[e]]],
                                              np.c_[normals, -normals], posed.size))
            edge_gaps.extend(length[use] - pose_cap[e] + edge_margin)
        max_edge = max(x["max_edge"] for x in violations)
        contact_hits = sum(x["forward_count"] + x["reverse_count"] for x in violations)
        travel = peak_and_rms(current - start)
        row = dict(iteration=i, max_edge_excess=max_edge, contact_witnesses=contact_hits,
                   peak=travel[0], rms=travel[1],
                   poses=dict(zip((p["pose_key"] for p in schedule), violations)))
        report["trials"].append(row)
        if trace_checkpoints or save_checkpoints:
            checkpoint(f"update_{i:02d}" if i <= recovery_steps else f"shape_{i:02d}", x)
        if (i and (not automatic or i >= recovery_steps)) or (not i and include_initial):
            if trial_check is not None:
                row["trial_check_pass"] = bool(trial_check(current))
            if row.get("trial_check_pass", True):
                options.append((x.copy(), row))
        if i >= steps or (max_edge <= 0 and contact_hits == 0):
            break
        if i < recovery_steps:
            contact = block_diag(contact_blocks, format="csr")
            gaps = np.concatenate(contact_gaps)
            active = gaps > 0.
            if limit_recovery_stretch:
                planes = None
                if active_clearance:
                    planes = clearance_planes(contexts, current, basis, accepted_scores, pose_ids)
                    row["clearance_rows"] = len(planes[1])
                shape_gradient = None
                if rotation_recovery:
                    try:
                        shape_gradient = recovery_shape_gradient(m, rest, recovery_faces, current, basis)
                    except DegenerateGeometry as exc:
                        row["rejected_energy"] = str(exc)
                        break

                def propose():
                    return stretch_limited_step(
                        basis, current, u, v, cap, contact, gaps, step_box, local_roots=local_roots,
                        shape_gradient=shape_gradient, clearance=planes, initial_envelope=initial_envelope)

                trial, info = propose()
                if trial is not None and i + 1 in (preserve_faces_at, soft_geometry_at):
                    proposed = current + (basis @ trial).reshape(current.shape)
                    face_rows, face_limits, face_count = face_preservation_rows(
                        m, rest, current, proposed, tris, u, v, valid, basis)
                    row["unguarded_stretch_step"] = info
                    row["preserved_pose_faces"] = face_count
                    if face_count:
                        trial, info = stretch_limited_step(
                            basis, current, u, v, cap, contact, gaps, step_box,
                            local_roots=local_roots, preservation=(face_rows, face_limits),
                            soft_reference=trial if i + 1 == soft_geometry_at else None,
                            initial_envelope=initial_envelope)
                row["stretch_step"] = info
                if nonlinear_recovery and trial is not None:
                    row["nonlinear_checks"] = []
                    checks = row["nonlinear_checks"]
                    factors = (1., .5, .25, .125, .0625)
                    if active_clearance:
                        full, scores = checked_step(trial, current, checks, factors[:1])
                        factors = factors[1:]
                        rejected = checks[-1].get("new_contact_poses", [])
                        if rejected:
                            hit = {j for j, pose in enumerate(schedule) if pose["pose_key"] in rejected}
                            sample = current + (basis @ trial).reshape(current.shape)
                            extra, rhs = clearance_planes(contexts, sample, basis, accepted_scores,
                                                          pose_ids, offset=trial, only=hit)
                            row["refreshed_rows"] = len(rhs)
                            if len(rhs):
                                planes = (vstack((planes[0], extra), format="csr"), np.r_[planes[1], rhs])
                                revised, row["refreshed_step"] = propose()
                                if revised is not None:
                                    trial = revised
                                    factors = (1.,) + factors
                        if full is not None:
                            accepted_scores = scores
                            factors = ()
                    if factors:
                        trial, accepted_scores = checked_step(trial, current, checks, factors)
                if trial is None:
                    recovery_steps = i
                    steps = i + 1
                    report["settings"]["completed_recovery_steps"] = i
                    if i:
                        options.append((x.copy(), row))
                else:
                    x += trial
                    current = start + (basis @ x).reshape(start.shape)
                    print(f"Stretch-constrained recovery {i + 1}/{recovery_steps}  contact witnesses {contact_hits}",
                          flush=True)
                    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
                    continue
            elif active.any():
                trial = lsqr(contact[active] @ basis, -gaps[active], damp=.35, iter_lim=60)[0]
                displacement = (basis @ trial).reshape(start.shape)
                vertex_peak = np.linalg.norm(displacement, axis=2).max(axis=0)
                for group in groups:
                    vertex_peak[group] = vertex_peak[group].max()
                factor = np.minimum(1., .6 / np.maximum(vertex_peak[group_roots], 1e-12))
                x += trial * factor
                current = start + (basis @ x).reshape(start.shape)
            if not limit_recovery_stretch:
                print(f"Recovery {i + 1}/{recovery_steps}  contact witnesses {contact_hits}", flush=True)
                output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
                continue
        if automatic and recovery is None:
            recovery = current.copy()
            recovery_scores = judge(recovery)
            report["recovery"] = dict(travel=dict(zip(("peak", "rms"), peak_and_rms(recovery - start))),
                                      scores=dict(zip((p["pose_key"] for p in schedule), recovery_scores)))
            if trace_checkpoints and limit_recovery_stretch:
                contact = block_diag(contact_blocks, format="csr")
                extra, info = stretch_limited_step(
                    basis, current, u, v, cap, contact, np.concatenate(contact_gaps),
                    step_box, local_roots=local_roots, initial_envelope=initial_envelope)
                report["extra_recovery_branch"] = info
                if extra is not None:
                    checkpoint("extra_recovery", x + extra)
        edge_cuts.append(block_diag(edge_blocks, format="csr"))
        edge_rhs.append(np.asarray(edge_gaps) - edge_cuts[-1] @ (basis @ x))
        edge = vstack(edge_cuts, format="csr")
        gap = np.concatenate(edge_rhs) + edge @ (basis @ x)
        contact = block_diag(contact_blocks, format="csr")
        # The automated shape step has its own trust region around the recovered fit.
        origin = np.zeros_like(x) if automatic else x
        result = direction(basis, contact, np.concatenate(contact_gaps), edge, gap, origin, True, step_box)
        if result.status == 2:
            result = direction(basis, contact, np.concatenate(contact_gaps), edge, gap, origin, False, step_box)
        row.update(lp_status=int(result.status), lp_message=result.message)
        if not result.success:
            break
        n = len(index)
        update = result.x[:n] - result.x[n:2*n]
        if nonlinear_recovery:
            row["nonlinear_shape_checks"] = []
            update, accepted_scores = checked_step(update, current, row["nonlinear_shape_checks"])
            if update is None:
                break
        x = x + update if automatic else update
        displacement = np.zeros(start.size)
        displacement[nonzero] = available @ x
        current = start + displacement.reshape(start.shape)
        row.update(lp_edge_slack=float(result.x[-2]), lp_contact_slack=float(result.x[-1]))
        print(f"Update {i + 1}/{steps}  edge slack {result.x[-2]:.4f}u  contact slack {result.x[-1]:.4f}u",
              flush=True)
        output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")

    # Prefer joint feasibility, then the lowest contact count near the stretch gate.
    passing_budget = [(x, row) for x, row in options if automatic
                      or (row["peak"] <= feasibility.MAX_MOVE and row["rms"] <= feasibility.MAX_RMS)]
    selected = sorted(passing_budget, key=lambda item: (
        item[1]["contact_witnesses"] if automatic else item[1]["max_edge_excess"] > .005,
        item[1]["contact_witnesses"] if item[1]["max_edge_excess"] <= .005 else item[1]["max_edge_excess"]))
    report.update(panels={}, poses={}, individual_sliders={})
    report["seed_scores"] = dict(zip((p["pose_key"] for p in schedule), ref_scores))
    if selected:
        x, chosen = selected[0]
        report["selected_phase"] = (
            "shape" if not automatic or chosen["iteration"] > recovery_steps else "clearance_recovery")
        artifact = output.with_name("contact_repair.osd" if repair_pose else
                                    "auto_diagnostic.osd" if automatic else "p18j_diagnostic.osd")
        decoded = serialize(x, artifact)
        coupling_error = group_drift(decoded)
        if coupling_error > fit.ROUNDTRIP_TOL:
            raise ValueError(f"Decoded fit changes protected group offsets ({coupling_error:.6g}u)")
        posed = poses(decoded)
        scores = judge(posed)
        report.update(artifact=artifact.name, selected_iteration=chosen["iteration"],
                      group_drift=coupling_error,
                      travel=dict(zip(("peak", "rms"), peak_and_rms(posed - start))),
                      locked_drift=max(float(np.abs(decoded[n][locked] - fields[n][locked]).max(initial=0.))
                                       for n in names),
                      frozen_x_drift=max(float(np.abs(decoded[n][freeze, 0] - fields[n][freeze, 0]).max(initial=0.))
                                         for n in names),
                      new_support_rows=sum(int((np.any(decoded[n] != 0, axis=1)
                                                & ~np.any(fields[n] != 0, axis=1)).sum()) for n in names))
        if trial_mode:
            lengths = np.linalg.norm(posed[:, u] - posed[:, v], axis=-1)
            report["fixed_fields_exact"] = (set(decoded) == set(fields) and all(
                np.array_equal(decoded[name], fields[name]) for name in fields if name not in names))
            report["decoded_trial_check_pass"] = trial_check is None or bool(trial_check(posed))
            report["decoded_trial_envelope_pass"] = bool(np.all(lengths <= initial_envelope))
            report["decoded_scores"] = dict(zip((p["pose_key"] for p in schedule), scores))
            report["seconds"] = perf_counter() - started
            output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
            return report
        contact_keys = ("pen_confirmed", "pen_tris", "body_poke")
        geometry_keys = ("spike_verts", "fold_tris", "crush", "smear", "float_n", "mid_cross")
        for p, seed_score, score, before, after in zip(schedule, ref_scores, scores, start, posed):
            new = geometry(m, rest, after, tris, u, v, valid)
            old = geometry(m, rest, before, tris, u, v, valid)
            ids = {k: np.flatnonzero(new[k] & ~old[k]).tolist() for k in new}
            report["poses"][p["pose_key"]] = dict(score=score, new_geometry=ids,
                                                 new_contact=[k for k in contact_keys if score[k] > seed_score[k]],
                                                 geometry_regressions=[k for k in geometry_keys if score[k] > seed_score[k]])
        for label, panel in panels.items():
            rows = [report["poses"][p["pose_key"]] for p in panel]
            score = [r["score"] for r in rows]
            report["panels"][label] = dict(
                peak=max(x["worst_edge_stretch"] for x in score),
                over_4=sum(x["worst_edge_stretch"] > 4. for x in score),
                contact_poses=sum(any(x[k] for k in contact_keys) for x in score),
                body_poke=sum(x["body_poke"] for x in score),
                regressed_contact_poses=sum(bool(r["new_contact"]) for r in rows))
        for name in names:
            masks = [geometry(m, rest, sg.verts + f[name], tris, u, v, valid) for f in (fields, decoded)]
            report["individual_sliders"][name] = {
                k: np.flatnonzero(mask & ~masks[0][k]).tolist() for k, mask in masks[1].items()}
        report.update(audit(probe, state, sg, schedule, names, fields, decoded,
                            seed_label="pre_stress" if automatic else "repair_seed" if repair_pose else "p18j",
                            replacement_start=fields if automatic else None))
        if automatic and recovery is not None:
            report["shape_travel_from_recovery"] = dict(zip(("peak", "rms"), peak_and_rms(posed - recovery)))
    if trial_mode:
        report["seconds"] = perf_counter() - started
        output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        return report
    report["clearance_stretch_pass"] = bool(report["panels"]) and all(
        not (p["over_4"] or p["contact_poses"]) for p in report["panels"].values())
    report["joint_pass"] = (report["clearance_stretch_pass"] and report["fixed_fields_exact"]
                            and report["travel_policy"]["passed"] is True
                            and report["locked_drift"] == 0.
                            and report["frozen_x_drift"] <= 2e-5 and report["new_support_rows"] == 0)
    report["geometry_pass"] = (bool(report["poses"])
                               and not any(record["geometry_regressions"] or any(record["new_geometry"].values())
                                           for record in report["poses"].values())
                               and not report["pre_stress_geometry" if automatic else "repair_seed_geometry" if repair_pose else "p18j_geometry"]["slider_regressions"]
                               and not report["h9b_geometry"]["slider_regressions"]
                               and not any(report["h9b_geometry"]["new_occurrences"].values()))
    report["seconds"] = perf_counter() - started
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for name, row in report["panels"].items():
        print(f"{name:14} peak {row['peak']:.4f}u  over 4u {row['over_4']:2}  contact poses {row['contact_poses']:2}")
    if selected:
        print(f"H9b travel {report['h9b_travel']['peak']:.4f}u  RMS {report['h9b_travel']['rms']:.4f}u")
    print(f"Joint gate {'PASS' if report['joint_pass'] else 'NO-GO'}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("seed", type=Path, nargs="?", help="Archived seed OSD. Omit for automatic recovery.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refine-from", type=Path)
    parser.add_argument("--limit-recovery-stretch", action="store_true")
    parser.add_argument("--local-recovery-step", action="store_true")
    parser.add_argument("--recovery-steps", type=int)
    parser.add_argument("--judge-contact-target", action="store_true",
                        help="Recover to the capture's negative signed-distance tolerance")
    parser.add_argument("--dense-endpoints", action="store_true",
                        help="Sample interior triangles at the BustierXL and PlusOnBaphomet endpoints")
    parser.add_argument("--repair-pose", help="Repair confirmed contact near one pose on a decoded seed OSD")
    parser.add_argument("--trace-checkpoints", action="store_true",
                        help="Export and score each OSD checkpoint and fork one extra constrained recovery update")
    parser.add_argument("--project-seed-groups", action="store_true",
                        help="Project an archived contact-repair seed onto supported group translations")
    parser.add_argument("--active-clearance", action="store_true",
                        help="Protect clear poses in recovery LPs and refresh planes on contact")
    parser.add_argument("--rotation-recovery", action="store_true",
                        help="Add rotation-invariant energy and nonlinear acceptance throughout recovery")
    parser.add_argument("--recovery-contact-check", action="store_true",
                        help="Use the same nonlinear acceptance without the rotation-invariant energy")
    parser.add_argument("--preserve-faces-at", type=int,
                        help="Limit edge-vector changes on newly damaged faces at one recovery update")
    args = parser.parse_args()
    if args.repair_pose and (args.seed is None or args.refine_from):
        parser.error("--repair-pose requires a seed OSD and cannot be combined with --refine-from")
    if args.project_seed_groups and not args.repair_pose:
        parser.error("--project-seed-groups requires --repair-pose")
    if (args.rotation_recovery or args.recovery_contact_check or args.active_clearance) and (
            not args.limit_recovery_stretch or args.preserve_faces_at is not None):
        parser.error("Nonlinear acceptance requires stretch-constrained recovery without a face-box trial")
    if args.seed is None and args.refine_from:
        parser.error("--refine-from requires an explicit seed OSD")
    if args.limit_recovery_stretch and args.seed is not None:
        parser.error("--limit-recovery-stretch requires automatic recovery")
    if args.local_recovery_step and not args.limit_recovery_stretch:
        parser.error("--local-recovery-step requires --limit-recovery-stretch")
    if args.recovery_steps is not None and args.recovery_steps < 1:
        parser.error("--recovery-steps must be positive")
    if args.preserve_faces_at is not None and (
            not args.limit_recovery_stretch or not 1 <= args.preserve_faces_at <= (args.recovery_steps or 4)):
        parser.error("--preserve-faces-at requires a stretch-constrained recovery update")
    if args.seed is not None and (args.recovery_steps is not None or args.judge_contact_target or args.dense_endpoints):
        parser.error("Recovery controls require automatic seed selection")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(ws5_cached.load_probe(), args.capture, args.seed, args.output, args.refine_from,
        limit_recovery_stretch=args.limit_recovery_stretch, local_recovery_step=args.local_recovery_step,
        recovery_steps=args.recovery_steps, judge_contact_target=args.judge_contact_target,
        dense_endpoints=args.dense_endpoints, repair_pose=args.repair_pose,
        trace_checkpoints=args.trace_checkpoints, preserve_faces_at=args.preserve_faces_at,
        project_seed_groups=args.project_seed_groups, rotation_recovery=args.rotation_recovery,
        recovery_contact_check=args.recovery_contact_check, active_clearance=args.active_clearance)
