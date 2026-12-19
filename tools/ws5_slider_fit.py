"""Fit shared slider corrections to independent posed targets."""
import json
from collections import Counter

import numpy as np
from scipy.linalg import null_space
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from scipy.spatial import cKDTree

import ws5_feasibility as feasibility
import ws5_native_context as context
import ws5_replay_cache as cache
from ws5_native_endpoint import dense_grid

PRESERVE = ("BustierXL@0", "BustierXL@0.1")
ROUNDTRIP_TOL = 2e-5
RANK_TOL = 1e-8


class NoSliderDirection(ValueError):
    """The focus pose cannot move independently of the pinned poses."""


def fit(weights, targets, pinned):
    """Minimum-norm least squares in the null space of the pinned pose rows."""
    basis = null_space(weights[pinned], rcond=RANK_TOL)
    projected = weights @ basis
    rhs = targets.reshape(len(weights), -1)
    if basis.shape[1]:
        coefficients, _, rank, _ = np.linalg.lstsq(projected, rhs, rcond=RANK_TOL)
        corrections = (basis @ coefficients).reshape((weights.shape[1], *targets.shape[1:]))
    else:
        corrections = np.zeros((weights.shape[1], *targets.shape[1:]))
        rank = 0
    return corrections, int(rank)


def bound_modes(modes, pose_basis, locked, freeze, groups):
    """Project mode coefficients onto cloth protections and the peak pose limit."""
    modes[:, locked] = 0.
    modes[:, freeze, 0] = 0.
    for group in groups:
        modes[:, group] = modes[:, group].mean(axis=1, keepdims=True)
    displacement = (pose_basis @ modes.reshape(len(modes), -1)).reshape(-1, *modes.shape[1:])
    peak = np.linalg.norm(displacement, axis=2).max(axis=0)
    # Reserve room for OSD and pose-accumulation roundoff.
    scale = np.minimum(1., (feasibility.MAX_MOVE - 1e-4) / np.maximum(peak, 1e-12))
    modes *= scale[None, :, None]
    return modes


def fit_clearance(weights, wanted, pinned, baseline, targets, samples, surfaces, oracle,
                  metrics, locked, freeze, groups):
    """Fit in the shared pose space using refreshed, one-sided contact planes."""
    field_basis = null_space(weights[pinned], rcond=RANK_TOL)
    left, singular, right = np.linalg.svd(weights @ field_basis, full_matrices=False)
    keep = singular > singular.max(initial=0.) * RANK_TOL
    if not keep.any():
        raise ValueError("No shared correction modes survive pose pins")
    pose_basis = left[:, keep]
    to_fields = (field_basis @ right[keep].T) / singular[keep]
    modes = (pose_basis.T @ wanted.reshape(len(weights), -1)).reshape(-1, *wanted.shape[1:])
    bound_modes(modes, pose_basis, locked, freeze, groups)
    eligible = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    # Use the passing targets as the clearance reference at vertex, edge and face samples.
    samples = samples[eligible]
    goals = [np.minimum(.06, metrics.query_signed_distance(samples @ target, surface)["signed_dist"] + .015)
             for target, surface in zip(targets, surfaces)]
    degree = np.maximum(1., np.asarray(samples.sum(axis=0)).ravel())
    baseline_samples = [samples @ pose for pose in baseline]
    diagnostics = []
    for _ in range(4):
        initial = (pose_basis @ modes.reshape(len(modes), -1)).reshape(wanted.shape)
        planes = []
        for b, offset, surface in zip(baseline_samples, initial, surfaces):
            origin = b + samples @ offset
            query = metrics.query_signed_distance(origin, surface)
            normals = surface.face_normals[query["nearest_tri"]]
            planes.append((origin, query["signed_dist"], normals))
        diagnostics.append(float(sum(np.maximum(0., goal - p[1]).sum() for goal, p in zip(goals, planes))))
        for _ in range(6):
            posed_delta = (pose_basis @ modes.reshape(len(modes), -1)).reshape(wanted.shape)
            update = .12 * (wanted - posed_delta)
            for i, (origin, depth, normals) in enumerate(planes):
                travel = baseline_samples[i] + samples @ posed_delta[i] - origin
                gap = depth + np.einsum("ij,ij->i", travel, normals)
                need = np.clip(goals[i] - gap, 0., .5)
                update[i] += .65 * (samples.T @ (need[:, None] * normals)) / degree[:, None]
            modes += (pose_basis.T @ update.reshape(len(weights), -1)).reshape(modes.shape)
            bound_modes(modes, pose_basis, locked, freeze, groups)
    fields = (to_fields @ modes.reshape(len(modes), -1)).reshape(weights.shape[1], *wanted.shape[1:])
    return fields, int(keep.sum()), diagnostics


def witness_direction(weights, pinned, focus):
    """Find the smallest field direction that moves the focus without moving pinned rows."""
    basis = null_space(weights[pinned], rcond=RANK_TOL)
    row = weights[focus] @ basis
    if row @ row <= RANK_TOL ** 2:
        raise NoSliderDirection("Focus has no slider direction independent of the pinned poses")
    return (basis @ row) / (row @ row)


def witness_shift(posed, surface, rest, samples, oracle, tris, metrics, scoring):
    """Project currently confirmed vertex, edge and centroid witnesses outward."""
    points = samples @ posed
    query = metrics.query_signed_distance(points, surface, eps=float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS)))
    eligible = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    active = query["confirmed"] & eligible
    if scoring.get("exclude_overhang", True):
        z = oracle["rest_body_z"]
        origin = np.r_[z, (z[oracle["eu"]] + z[oracle["ev"]]) * .5, z[tris].mean(axis=1)]
        nearest = rest.tri_centers[query["nearest_tri"], 2]
        active &= np.abs(nearest - origin) <= float(scoring.get("overhang_dz", metrics.DEFAULT_OVERHANG_DZ))
    selected = samples[active]
    depth = np.clip(.06 - query["signed_dist"][active], 0., .6)
    normals = surface.face_normals[query["nearest_tri"][active]]
    shift = selected.T @ (depth[:, None] * normals)
    return shift / np.maximum(1., np.asarray(selected.sum(axis=0)).ravel())[:, None], int(active.sum())


def local_peak_scale(current, proposed, groups, limit=feasibility.MAX_MOVE - 1e-4):
    """Limit each incremental group translation while keeping the control intact."""
    squared = np.sum(proposed ** 2, axis=2)
    dot = np.sum(current * proposed, axis=2)
    slack = np.maximum(0., limit ** 2 - np.sum(current ** 2, axis=2))
    bound = np.divide(-dot + np.sqrt(dot ** 2 + squared * slack), squared,
                      out=np.full_like(dot, np.inf), where=squared > 1e-24)
    scale = np.clip(bound.min(axis=0), 0., 1.)
    for group in groups:
        scale[group] = scale[group].min()
    return scale

def eligible_fields(state, guards):
    cloth, capture, mapping = state["cloth"], state["capture"], state["block_map"]
    def block(item):
        return item["rel_osd"].casefold(), item["block_name"]
    count = Counter(block(item) for item in mapping.values())
    blocked = context.tier3_sliders(capture["stress"]) | state["retained_authored"].keys()
    return sorted(name for name in capture["editable"] & cloth["fields"].keys() & mapping.keys()
                  if name not in blocked and not mapping[name]["zap"] and count[block(mapping[name])] == 1
                  and any(g["weights"].get(name, 0) for g in guards))


def serialize(fields, corrections, names, mapping, xf, morph, path):
    blocks = {}
    for name, delta in zip(names, corrections):
        sign = -1 if mapping[name]["invert"] else 1
        local = morph.apply_xf_deltas(sign * (fields[name] + delta).astype(np.float32), xf, invert=True)
        indices, values = morph.sparse_osd_from_dense(local)
        if not len(indices):
            raise ValueError(f"Fit emptied existing field {name}")
        blocks[name] = indices, values
    morph.write_osd(str(path), blocks)
    return decode_fields(fields, names, mapping, xf, morph, path)


def decode_fields(fields, names, mapping, xf, morph, path):
    _, decoded = morph.read_osd(str(path))
    if set(decoded) != set(names):
        raise ValueError("OSD block set disagrees with eligible fields")
    result = dict(fields)
    for name in names:
        sign = -1 if mapping[name]["invert"] else 1
        dense = morph.dense_delta_from_osd_block(len(fields[name]), *decoded[name])
        result[name] = sign * morph.apply_xf_deltas(dense, xf)
    return result


def strain_shift(rest, control, posed, tris, edges, metrics):
    """Restore control edge vectors where the witness edit crossed strain limits."""
    cmax, cmin = metrics.deformation_scales(rest, control, tris)
    pmax, pmin = metrics.deformation_scales(rest, posed, tris)
    new_smear = ((pmax > metrics.SMEAR_ANISO * np.maximum(pmin, 1e-6))
                 & (cmax <= metrics.SMEAR_ANISO * np.maximum(cmin, 1e-6)))
    new_crush = (pmin < metrics.CRUSH_MIN_SCALE) & (cmin >= metrics.CRUSH_MIN_SCALE)
    faces = tris[(new_smear | new_crush) & (metrics.tri_areas(rest, tris) > metrics.TRI_MIN_AREA)]
    shift = np.zeros_like(posed, dtype=float)
    difference = (control - posed)[faces]
    np.add.at(shift, faces.ravel(), (difference - difference.mean(axis=1, keepdims=True)).reshape(-1, 3))
    degree = np.bincount(faces.ravel(), minlength=len(shift))
    u, v = edges
    original = np.linalg.norm(rest[u] - rest[v], axis=1)
    vectors = posed[u] - posed[v]
    length = np.linalg.norm(vectors, axis=1)
    _, worst = metrics.count_bad_edges(rest, control, u, v)
    bad = ((length > metrics.SPIKE_MIN_LEN)
           & (length > metrics.SPIKE_MIN_RATIO * np.maximum(original, metrics.SPIKE_REST_FLOOR)))
    over = bad & (length - original > worst + 1e-6)
    edge_shift = (.5 * (length[over] - original[over] - worst) / length[over])[:, None] * vectors[over]
    np.add.at(shift, u[over], -edge_shift)
    np.add.at(shift, v[over], edge_shift)
    degree += np.bincount(np.r_[u[over], v[over]], minlength=len(shift))
    return shift / np.maximum(1, degree)[:, None], [int(new_smear.sum()), int(new_crush.sum()), int(over.sum())]


def interior_samples(rest, posed, tris, oracle, samples):
    """Add a fixed barycentric grid over the judge-eligible faces."""
    eligible = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    ids, bary = dense_grid(rest, tris[oracle["tri_ok"]], [posed], spacing=1.)
    ids, bary = ids[len(rest):], bary[len(rest):]
    face_rows = csr_matrix((bary.ravel(), ids.ravel(), np.arange(0, 3 * len(ids) + 1, 3)),
                           shape=(len(ids), len(rest)))
    from scipy.sparse import vstack
    return vstack([samples[eligible], face_rows], format="csr")


def extended_contact(posed, surface, rest, samples, oracle, tris, metrics, scoring, rest_verts):
    """Gather forward material probes and reverse body-poke triangle witnesses."""
    eps = float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    overhang = float(scoring.get("overhang_dz", metrics.DEFAULT_OVERHANG_DZ))
    exclude = scoring.get("exclude_overhang", True)
    q = metrics.query_signed_distance(samples @ posed, surface, eps=eps)
    active = q["confirmed"].copy()
    if exclude:
        active &= np.abs(rest.tri_centers[q["nearest_tri"], 2] - samples @ oracle["rest_body_z"]) <= overhang
    selected = samples[active]
    depth = np.clip(.04 - q["signed_dist"][active], 0., .6)
    push = selected.T @ (depth[:, None] * surface.face_normals[q["nearest_tri"][active]])
    degree = np.asarray(selected.sum(axis=0)).ravel()

    active_tris = tris[oracle["tri_ok"]]
    kwargs = (dict(rest_body_verts=rest.verts, rest_cloth_verts=rest_verts, overhang_dz=overhang)
              if exclude else {})
    pokes = metrics._body_poke_mask(surface, posed, active_tris, eps=eps, **kwargs) & ~oracle["rest_body_poke"]
    if pokes.any():
        coords = posed[active_tris]
        normals = metrics.compute_face_normals(posed, active_tris)
        ids = np.flatnonzero(pokes)
        points = surface.verts[ids]
        _, nearest = cKDTree(coords.mean(axis=1), balanced_tree=False).query(
            points, k=list(range(1, min(8, len(coords)) + 1)))
        faces = active_tris[nearest]
        cp, bu, bv, bw = metrics.closest_points_on_triangles(
            points, posed[faces[:, :, 0]], posed[faces[:, :, 1]], posed[faces[:, :, 2]])
        bary = np.stack([bu, bv, bw], axis=-1)
        offset = points[:, None, :] - cp
        n = normals[nearest]
        signed = np.einsum("ijk,ijk->ij", offset, n)
        valid = ((bary > .02).all(axis=2) & (signed > eps)
                 & (np.einsum("ij,ikj->ik", surface.vert_normals[ids], n) > .25)
                 & (np.linalg.norm(offset, axis=2) < metrics.DEFAULT_POKE_MAX_DIST))
        if exclude:
            hit_z = np.sum(rest_verts[faces, 2] * bary, axis=2)
            valid &= np.abs(rest.verts[ids, 2, None] - hit_z) <= overhang
        b = bary[valid]
        f = faces[valid]
        vectors = n[valid] * np.minimum(.6, signed[valid] + .04)[:, None]
        np.add.at(push, f.ravel(), (b[:, :, None] * vectors[:, None, :]).reshape(-1, 3))
        np.add.at(degree, f.ravel(), b.ravel())
    return push / np.maximum(1., degree)[:, None], {
        "forward_samples": int(active.sum()), "body_vertices": np.flatnonzero(pokes).tolist()}


def edge_shift(rest, control, posed, edges, metrics, margin):
    """Shorten newly bad edges and edges exceeding the control's worst stretch."""
    u, v = edges
    original = np.linalg.norm(rest[u] - rest[v], axis=1)
    reference = np.linalg.norm(control[u] - control[v], axis=1)
    vector = posed[u] - posed[v]
    length = np.linalg.norm(vector, axis=1)
    threshold = np.maximum(metrics.SPIKE_MIN_LEN,
                           metrics.SPIKE_MIN_RATIO * np.maximum(original, metrics.SPIKE_REST_FLOOR))
    _, worst = metrics.count_bad_edges(rest, control, u, v)
    keep_limit = np.where(reference > threshold, original + worst, threshold)
    active = (length > threshold) & (length > keep_limit - margin)
    shift = np.zeros_like(posed, dtype=float)
    excess = length[active] - keep_limit[active] + margin
    step = (.5 * excess / length[active])[:, None] * vector[active]
    np.add.at(shift, u[active], -step)
    np.add.at(shift, v[active], step)
    degree = np.bincount(np.r_[u[active], v[active]], minlength=len(shift))
    return shift / np.maximum(1, degree)[:, None], np.column_stack((u[active], v[active])).tolist()


def shared_spike_candidates(weights, posed, rest, edges, metrics, corrections, locked, freeze, groups, pinned):
    """Fit local spike repairs together in the editable slider span."""
    u, v = edges
    masks = [metrics.compute_spikes(rest, pose, eu=u, ev=v)["spike_mask"] for pose in posed]
    focus = np.array([mask.any() for mask in masks])
    if not focus.any():
        raise ValueError("Starting artifact has no spike to refine")
    if any(mask.sum() != 1 for mask in np.asarray(masks)[focus]):
        raise ValueError("This trial expects one spike per affected pose")
    importance = np.where(focus, 1., .25)
    current = (weights @ corrections.reshape(len(corrections), -1)).reshape(posed.shape)
    candidates = []
    for inward in (0., .2, .4):
        goal = np.zeros_like(current)
        for i in np.flatnonzero(focus):
            spike = masks[i]
            neighbors = np.unique(np.r_[u[spike[v]], v[spike[u]]])
            core = spike.copy()
            for group in groups:
                if spike[group].any():
                    core[group] = True
            neighbors = neighbors[~core[neighbors]]
            if not len(neighbors):
                continue
            displacement = posed[i].astype(float) - rest
            gap = displacement[spike][0] - displacement[neighbors]
            goal[i, neighbors] = (1. - inward) * gap
            goal[i, core] = -inward * gap.mean(axis=0)
        delta, _ = fit(weights * importance[:, None], goal * importance[:, None, None], pinned)
        delta[:, locked] = 0.
        delta[:, freeze, 0] = 0.
        for group in groups:
            delta[:, group] = delta[:, group].mean(axis=1, keepdims=True)
        proposed = (weights @ delta.reshape(len(delta), -1)).reshape(posed.shape)
        for fraction in (.3, .45, .6, .8, 1.):
            scale = fraction * local_peak_scale(current, proposed * fraction, groups)
            move = proposed * scale[None, :, None]
            trial = [metrics.compute_spikes(rest, pose + change, eu=u, ev=v)["spike_mask"]
                     for pose, change in zip(posed, move)]
            if any((new & ~old).any() for new, old in zip(trial, masks)):
                continue
            remaining = sum(int(mask.sum()) for mask in trial)
            if remaining < int(focus.sum()):
                candidates.append((remaining, float(np.linalg.norm(move)), inward, fraction,
                                   corrections + delta * scale[None, :, None]))
    return masks, sorted(candidates, key=lambda item: item[:4])


def crush_candidates(weights, posed, baseline, rest, tris, metrics, corrections, locked, freeze, groups, pinned,
                     failing_poses):
    """Fit minimum-motion local corrections that restore triangle compression limits."""
    cutoff = metrics.CRUSH_MIN_SCALE
    valid = metrics.tri_areas(rest, tris) > metrics.TRI_MIN_AREA
    new_crush = {}
    for i in failing_poses:
        _, before = metrics.deformation_scales(rest.astype(float), baseline[i].astype(float), tris)
        _, after = metrics.deformation_scales(rest.astype(float), posed[i].astype(float), tris)
        new_crush[i] = np.flatnonzero(valid & (before >= cutoff) & (after < cutoff))
    affected = np.unique(np.concatenate(list(new_crush.values()))) if new_crush else np.array([], dtype=int)
    if not len(affected):
        raise ValueError("No newly crushed faces in the starting artifact")

    coupling = {int(vertex): group for group in groups for vertex in group}
    support_groups = {}
    for vertex in np.unique(tris[affected]):
        if not locked[vertex]:
            members = coupling.get(int(vertex), np.array([vertex]))
            support_groups[tuple(members)] = members
    if not support_groups:
        return new_crush, []
    vertices = np.unique(np.concatenate(list(support_groups.values())))
    local_faces = np.flatnonzero(valid & np.isin(tris, vertices).any(axis=1))
    faces = tris[local_faces]
    local_vertices, inverse = np.unique(np.r_[faces.ravel(), vertices], return_inverse=True)
    local_tris = inverse[:faces.size].reshape(faces.shape)
    local_index = {int(vertex): i for i, vertex in enumerate(local_vertices)}
    dofs = [(members, axis) for members in support_groups.values()
            for axis in range(3) if axis != 0 or not freeze[members].any()]
    expansion = np.zeros((len(dofs), len(local_vertices), 3))
    for i, (members, axis) in enumerate(dofs):
        expansion[i, [local_index[int(vertex)] for vertex in members], axis] = 1. / np.sqrt(len(members))
    if not dofs:
        return new_crush, []

    field_basis = null_space(weights[pinned], rcond=RANK_TOL)
    left, singular, right = np.linalg.svd(weights @ field_basis, full_matrices=False)
    use = singular > singular.max(initial=0.) * RANK_TOL
    basis = left[:, use]
    to_fields = (field_basis @ right[use].T) / singular[use]
    local_rest = rest[local_vertices].astype(float)
    start = posed[:, local_vertices].astype(float)
    original = baseline[:, local_vertices].astype(float)
    local_moved = np.isin(local_vertices, vertices)
    repeated = (local_tris[None, :, :] + len(local_vertices) *
                np.arange(len(posed))[:, None, None]).reshape(-1, 3)
    tiled_rest = np.tile(local_rest, (len(posed), 1))

    def compressed(coordinates):
        return metrics.deformation_scales(tiled_rest, coordinates.reshape(-1, 3), repeated)[1].reshape(
            len(posed), len(local_faces))

    already_safe = compressed(start) >= cutoff
    must_fix = np.zeros_like(already_safe)
    for i, indices in new_crush.items():
        must_fix[i] = np.isin(local_faces, indices)
    candidates = []
    for margin in (.001, .005):
        def constraints(vector):
            motion = basis @ vector.reshape(basis.shape[1], -1)
            coordinates = start + np.einsum("pi,ivc->pvc", motion, expansion)
            compression = compressed(coordinates)
            peak = np.linalg.norm((coordinates - original)[:, local_moved], axis=2)
            return np.r_[compression[already_safe] - cutoff, compression[must_fix] - cutoff - margin,
                         (feasibility.MAX_MOVE - 1e-5 - peak).ravel()]

        result = minimize(lambda x: .5 * (x @ x), np.zeros(basis.shape[1] * len(dofs)),
                          jac=lambda x: x, constraints={"type": "ineq", "fun": constraints},
                          method="SLSQP", options={"maxiter": 80, "ftol": 1e-10})
        if np.isfinite(result.x).all() and np.any(result.x):
            coefficients = to_fields @ result.x.reshape(basis.shape[1], -1)
            candidate = corrections.copy()
            candidate[:, local_vertices] += np.einsum("si,ivc->svc", coefficients, expansion)
            candidates.append((margin, candidate, dict(success=bool(result.success), iterations=int(result.nit),
                               minimum_constraint=float(constraints(result.x).min()))))
    return new_crush, candidates


def endpoint_contact_candidates(weights, corrections, posed, rest_verts, surfaces, rest, samples, oracle,
                                tris, metrics, scoring, locked, freeze, groups, endpoints, pins):
    """Independently steer full-Winter and full-Plus contact in shared slider space."""
    directions = np.stack([witness_direction(weights, [*pins, other], focus)
                           for focus, other in (endpoints, endpoints[::-1])], axis=1)
    response = weights @ directions
    grids = {i: interior_samples(rest_verts, posed[i], tris, oracle, samples) for i in endpoints}
    current = (weights @ corrections.reshape(len(corrections), -1)).reshape(posed.shape)
    for gain in (.35, .7, 1.):
        movement = current.copy()
        added = np.zeros((len(endpoints), *posed.shape[1:]))
        contact_counts = []
        for _ in range(6):
            shifts = []
            counts = []
            for i in endpoints:
                shift, report = extended_contact(
                    posed[i] + movement[i] - current[i], surfaces[i], rest, grids[i], oracle,
                    tris, metrics, scoring, rest_verts)
                shift[locked] = 0.
                shift[freeze, 0] = 0.
                for group in groups:
                    shift[group] = shift[group].mean(axis=0)
                shifts.append(shift)
                counts.append(report)
            contact_counts.append(counts)
            shifts = gain * np.stack(shifts)
            proposed = np.einsum("pf,fvc->pvc", response, shifts)
            scale = local_peak_scale(movement, proposed, groups)[None, :, None]
            movement += proposed * scale
            added += shifts * scale
        candidate = corrections + np.einsum("sf,fvc->svc", directions, added)
        yield gain, candidate, contact_counts


def run(state, probe, directory, target_report, source_run, source_manifest, *, pin=PRESERVE,
        clearance=False, witness=False, strain_report=None, local_report=None, edge_only=False,
        spike_report=None, crush_report=None, contact_report=None, smear_report=None):
    evidence = json.loads(target_report.read_bytes())
    trial = evidence["trials"]["P16b6"]
    if (evidence["source_run"] != source_run or evidence["manifest_sha256"] != source_manifest
            or trial["reason"] != "targets_found"):
        raise ValueError("P16b6 targets must match the verified native capture")
    c, cloth, body, scoring = (state[key] for key in ("capture", "cloth", "body", "scoring"))
    guards = c["guards"]
    keys = [g["pose_key"] for g in guards]
    if set(trial["poses"]) != set(keys) or any(
            not record["modes"]["coupled"]["passed"] for record in trial["poses"].values()):
        raise ValueError("Expected 27 passing P16b6 targets")
    path = target_report.parent / trial["target_file"]
    with np.load(path, allow_pickle=False) as stored:
        if set(stored.files) != set(keys):
            raise ValueError("Missing or unexpected posed target")
        targets = np.stack([stored[key] for key in keys]).astype(float)
    morph, m = probe.MorphEngine, probe.Metrics
    v, fields = cloth["v"], cloth["fields"]
    if targets.shape != (len(guards), *v.shape) or not np.isfinite(targets).all():
        raise ValueError("Malformed posed target coordinates")
    names = eligible_fields(state, guards)
    if not names:
        raise ValueError("Fit has no eligible slider fields")
    weights = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    (sg, _, samples, rest, oracle, edges, _, _, locked, freeze, groups, _) = feasibility.pose_context(state, probe)
    stack = morph.stack_weighted_deltas
    baseline = np.stack([v + stack(fields, g["weights"], v) for g in guards])
    wanted = targets - baseline
    pinned = [keys.index(key) for key in pin]
    surfaces = [m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, g["weights"], body.base_verts),
                                       body.base_tri_arr) for g in guards]
    diagnostics = None
    if spike_report or crush_report or contact_report or smear_report:
        prior_report = smear_report or contact_report or crush_report or spike_report
        recorded = json.loads(prior_report.read_bytes())
        source = recorded["trials"]["P18i" if smear_report else "P18h" if contact_report else "P18g" if crush_report else "P18f"]
        if (recorded["source_run"] != source_run or recorded["manifest_sha256"] != source_manifest
                or source["fields"] != names or source["targets_sha256"] != cache.digest(path)
                or source["selected_attempt"] == "control"):
            raise ValueError("Prior slider artifact does not match the verified inputs")
        artifact = "contact" if smear_report else "crush" if contact_report else "spike" if crush_report else "edge"
        witness_fields = decode_fields(fields, names, state["block_map"], cloth["xf"], morph,
                                       prior_report.parent / f"{artifact}_{source['selected_attempt']}.osd")
        corrections = np.stack([witness_fields[n].astype(float) - fields[n] for n in names])
        rank = source["constrained_rank"]
    elif strain_report:
        recorded = json.loads(strain_report.read_bytes())
        source = recorded["trials"]["P18c"]
        if (recorded["source_run"] != source_run or recorded["manifest_sha256"] != source_manifest
                or source["fields"] != names or source["targets_sha256"] != cache.digest(path)):
            raise ValueError("P18c witness artifact does not match the verified inputs")
        def decode(filename):
            return decode_fields(fields, names, state["block_map"], cloth["xf"], morph, strain_report.parent / filename)
        reference_fields = decode("clearance_candidate.osd")
        witness_fields = decode("witness_4.osd")
        if local_report:
            local_evidence = json.loads(local_report.read_bytes())
            local_source = local_evidence["trials"]["P18e" if edge_only else "P18d"]
            if (local_evidence["manifest_sha256"] != source_manifest or local_source["fields"] != names
                    or local_source["targets_sha256"] != source["targets_sha256"]):
                raise ValueError("Local strain artifact does not match the verified inputs")
            strength = "0.25" if edge_only else "0.50"
            witness_fields = decode_fields(fields, names, state["block_map"], cloth["xf"], morph,
                                           local_report.parent / f"strain_{strength}.osd")
        corrections = np.stack([witness_fields[n].astype(float) - fields[n] for n in names])
        rank = source["constrained_rank"]
    elif clearance:
        corrections, rank, diagnostics = fit_clearance(
            weights, wanted, pinned, baseline, targets, samples, surfaces, oracle, m, locked, freeze, groups)
    else:
        corrections, rank = fit(weights, wanted, pinned)
        corrections[:, locked] = 0
        corrections[:, freeze, 0] = 0
        for group in groups:
            corrections[:, group] = corrections[:, group].mean(axis=1, keepdims=True)
    target_scores = {}
    for i, key in enumerate(keys):
        target_scores[key] = probe.judge_snapshot(
            sg, targets[i].astype(v.dtype), surfaces[i], rest, oracle, scoring, key)
        source_pose = trial["poses"][key]["modes"]["coupled"]
        if target_scores[key] != source_pose["attempts"][source_pose["best"]]["score"]:
            raise ValueError(f"Target score disagrees with source report at {key}")

    def evaluate(encoded):
        effective = np.stack([encoded[name].astype(float) - fields[name] for name in names])
        lock_error = max(np.abs(effective[:, locked]).max(initial=0.),
                         np.abs(effective[:, freeze, 0]).max(initial=0.))
        coupling_error = max((np.abs(effective[:, group] - effective[:, group[:1]]).max()
                              for group in groups), default=0.)
        if max(lock_error, coupling_error) > ROUNDTRIP_TOL:
            raise ValueError("Sparse OSD round trip changed protected rows or group offsets")
        rows = {}
        for i, g in enumerate(guards):
            key, w = keys[i], g["weights"]
            posed = v + stack(encoded, w, v)
            if key in pin and np.abs(posed - baseline[i]).max() > ROUNDTRIP_TOL:
                raise ValueError(f"Fit moved the pinned pose {key}")
            base = state["scores"][key]["h9b_disk"]
            score = probe.judge_snapshot(sg, posed, surfaces[i], rest, oracle, scoring, key)
            move = np.linalg.norm(posed - baseline[i], axis=1)
            rms = float(np.sqrt(np.mean(move ** 2)))
            peak = float(move.max())
            failures = feasibility.failures(score, base, rms)
            if peak > feasibility.MAX_MOVE + ROUNDTRIP_TOL:
                failures.append("peak_move")
            rows[key] = dict(baseline=base, target=target_scores[key], score=score, rms=rms, peak=peak,
                             target_error_rms=float(np.sqrt(np.mean(np.sum((posed - targets[i]) ** 2, axis=1)))),
                             failures=failures)
        return rows, float(lock_error), float(coupling_error)

    def roundtrip(candidate, artifact):
        return evaluate(serialize(fields, candidate, names, state["block_map"], cloth["xf"], morph, directory / artifact))

    witness_trials = {}
    strain_trials = {}
    spike_trials = {}
    spike_ids = {}
    crush_trials = {}
    crush_ids = {}
    contact_trials = {}
    smear_trials = {}
    selected_attempt = "control"
    if smear_report:
        start_rows, lock_error, coupling_error = evaluate(witness_fields)
        if start_rows != source["poses"]:
            raise ValueError("P18i OSD artifact failed pose score verification")
        rows = start_rows
        focus_key = feasibility.FULL_PLUS
        focus = keys.index(focus_key)
        direction = witness_direction(weights, [*pinned, keys.index("BustierXL@1"), keys.index("PlusOnBaphomet@0")],
                                      focus)
        response = weights @ direction
        current = (weights @ corrections.reshape(len(names), -1)).reshape(wanted.shape)
        start = (v + stack(witness_fields, guards[focus]["weights"], v)).astype(float)
        tris = cloth["t_active"]
        rest_vertices = v.astype(float)
        hi, lo = m.deformation_scales(rest_vertices, baseline[focus].astype(float), tris)
        eligible = (m.tri_areas(rest_vertices, tris) > m.TRI_MIN_AREA) & (hi <= m.SMEAR_ANISO * np.maximum(lo, 1e-6))
        # Leave recently repaired contact support and its coupled partners fixed.
        near_samples = interior_samples(v, start, tris, oracle, samples)
        distance = m.query_signed_distance(near_samples @ start, surfaces[focus])["signed_dist"]
        contact_lock = locked.copy()
        contact_lock[near_samples[(distance >= -.07) & (distance < .12)].indices] = True
        for group in groups:
            if contact_lock[group].any():
                contact_lock[group] = True
        best = start_rows[focus_key]["score"]["smear"]
        for gain in (.1, .25, .5):
            movement = current.copy()
            repaired_faces = set()
            for _ in range(4):
                posed = start + movement[focus] - current[focus]
                hi, lo = m.deformation_scales(rest_vertices, posed, tris)
                active = eligible & (hi > m.SMEAR_ANISO * np.maximum(lo, 1e-6))
                repaired_faces.update(np.flatnonzero(active).tolist())
                shift = gain * feasibility.smear_correction(rest_vertices, posed, tris[active], m)
                shift[contact_lock] = 0.
                shift[freeze, 0] = 0.
                for group in groups:
                    shift[group] = shift[group].mean(axis=0)
                proposed = response[:, None, None] * shift
                movement += proposed * local_peak_scale(movement, proposed, groups)[None, :, None]
            label = f"{gain:.2f}"
            candidate = corrections + direction[:, None, None] * (movement[focus] - current[focus])
            scores, lock, coupling = roundtrip(candidate, f"smear_{label}.osd")
            regressions = {key: sorted(set(row["failures"]) - set(start_rows[key]["failures"]))
                           for key, row in scores.items() if set(row["failures"]) - set(start_rows[key]["failures"])}
            clearance_loss = [key for key, row in scores.items() if any(
                row["score"][metric] > start_rows[key]["score"][metric]
                for metric in ("pen_confirmed", "pen_tris", "body_poke"))]
            smear = scores[focus_key]["score"]["smear"]
            smear_trials[label] = dict(affected_face_ids=sorted(repaired_faces), new_failures=regressions,
                                       clearance_regressions=clearance_loss, poses=scores)
            print(f"Full Plus smear {label}: {smear} faces, {len(regressions)} new failed poses", flush=True)
            if smear < best and not (regressions or clearance_loss):
                best = smear
                selected_attempt = label
                rows, lock_error, coupling_error, selected_corrections = scores, lock, coupling, candidate
        if selected_attempt != "control":
            corrections = selected_corrections
    elif contact_report:
        start_rows, lock_error, coupling_error = evaluate(witness_fields)
        if start_rows != source["poses"]:
            raise ValueError("P18h OSD artifact failed pose score verification")
        rows = start_rows
        posed = np.stack([v + stack(witness_fields, g["weights"], v) for g in guards])
        focus = ("BustierXL@1", feasibility.FULL_PLUS)
        endpoint_ids = tuple(keys.index(key) for key in focus)
        contact_keys = ("pen_confirmed", "pen_tris", "body_poke")
        best = sum(start_rows[key]["score"][m] for key in focus for m in contact_keys)
        for gain, candidate, witnesses in endpoint_contact_candidates(
                weights, corrections, posed, v, surfaces, rest, samples, oracle, cloth["t_active"],
                m, scoring, locked, freeze, groups, endpoint_ids, [*pinned, keys.index("PlusOnBaphomet@0")]):
            label = f"{gain:.2f}"
            scores, lock, coupling = roundtrip(candidate, f"contact_{label}.osd")
            regressions = {key: sorted(set(row["failures"]) - set(start_rows[key]["failures"]))
                           for key, row in scores.items() if set(row["failures"]) - set(start_rows[key]["failures"])}
            clearance_loss = [key for key, row in scores.items() if any(
                row["score"][metric] > start_rows[key]["score"][metric] for metric in contact_keys)]
            total = sum(scores[key]["score"][metric] for key in focus for metric in contact_keys)
            contact_trials[label] = dict(witnesses=witnesses, focus=list(focus), new_failures=regressions,
                                         clearance_regressions=clearance_loss, poses=scores)
            print(f"Endpoint contact {label}: {total} remaining contact counts, "
                  f"{len(regressions)} poses with new failures", flush=True)
            if total < best and not (regressions or clearance_loss):
                best = total
                selected_attempt = label
                rows, lock_error, coupling_error = scores, lock, coupling
                selected_corrections = candidate
        if selected_attempt != "control":
            corrections = selected_corrections
    elif crush_report:
        start_rows, lock_error, coupling_error = evaluate(witness_fields)
        if start_rows != source["poses"]:
            raise ValueError("P18g OSD artifact failed pose score verification")
        rows = start_rows
        posed = np.stack([v + stack(witness_fields, g["weights"], v) for g in guards])
        failing = [i for i, key in enumerate(keys) if "crush" in rows[key]["failures"]]
        new_crush, candidates = crush_candidates(
            weights, posed, baseline, v, cloth["t_active"], m, corrections, locked, freeze, groups, pinned, failing)
        crush_ids = {keys[i]: ids.tolist() for i, ids in new_crush.items()}
        best = len(failing)
        for margin, candidate, solver in candidates:
            label = f"{margin:.3f}"
            scores, lock, coupling = roundtrip(candidate, f"crush_{label}.osd")
            regressions = {key: sorted(set(row["failures"]) - set(start_rows[key]["failures"]))
                           for key, row in scores.items() if set(row["failures"]) - set(start_rows[key]["failures"])}
            clearance_loss = [key for key, row in scores.items() if any(
                row["score"][k] > start_rows[key]["score"][k] for k in ("pen_confirmed", "pen_tris", "body_poke"))]
            crush_fails = sum("crush" in row["failures"] for row in scores.values())
            crush_trials[label] = dict(solver=solver, new_failures=regressions,
                                       clearance_regressions=clearance_loss, poses=scores)
            print(f"Shared crush margin {label}: {crush_fails} failing crush guards, "
                  f"{len(regressions)} poses with new failures", flush=True)
            if crush_fails < best and not (regressions or clearance_loss):
                best = crush_fails
                selected_attempt = label
                rows, lock_error, coupling_error = scores, lock, coupling
                selected_corrections = candidate
        if selected_attempt != "control":
            corrections = selected_corrections
    elif spike_report:
        start_rows, lock_error, coupling_error = evaluate(witness_fields)
        if start_rows != source["poses"]:
            raise ValueError("P18f OSD artifact failed pose score verification")
        rows = start_rows
        posed = np.stack([v + stack(witness_fields, g["weights"], v) for g in guards])
        masks, candidates = shared_spike_candidates(
            weights, posed, v, edges, m, corrections, locked, freeze, groups, pinned)
        spike_ids = {key: np.flatnonzero(mask).tolist() for key, mask in zip(keys, masks) if mask.any()}
        clearance_keys = ("pen_confirmed", "pen_tris", "body_poke")
        best = sum(len(ids) for ids in spike_ids.values())
        for index, (_, _, inward, fraction, candidate) in enumerate(candidates[:5], start=1):
            label = str(index)
            scores, lock, coupling = roundtrip(candidate, f"spike_{label}.osd")
            lost = [key for key, row in start_rows.items() if not row["failures"] and scores[key]["failures"]]
            regressions = {key: sorted(set(row["failures"]) - set(start_rows[key]["failures"]))
                           for key, row in scores.items() if set(row["failures"]) - set(start_rows[key]["failures"])}
            clearance_loss = [key for key, row in scores.items()
                              if any(row["score"][k] > start_rows[key]["score"][k] for k in clearance_keys)]
            pose_spikes = sum(row["score"]["spike_verts"] for row in scores.values())
            spike_trials[label] = dict(inward_share=inward, fraction=fraction, spike_occurrences=pose_spikes,
                                       lost_passing_poses=lost, new_failures=regressions,
                                       clearance_regressions=clearance_loss, poses=scores)
            print(f"Shared spike candidate {label}: {pose_spikes} spikes, "
                  f"{len(lost)} prior passes lost, {len(clearance_loss)} clearance regressions", flush=True)
            if pose_spikes < best and not (lost or regressions or clearance_loss):
                best = pose_spikes
                selected_attempt = label
                rows, lock_error, coupling_error = scores, lock, coupling
                selected_corrections = candidate
        if selected_attempt != "control":
            corrections = selected_corrections
    elif strain_report:
        reference_rows, reference_lock, reference_coupling = evaluate(reference_fields)
        start_rows, lock_error, coupling_error = evaluate(witness_fields)
        expected = (local_source["strain_trials"][strength] if local_report else source["witness_trials"]["4"])
        if reference_rows != source["poses"] or start_rows != expected["poses"]:
            raise ValueError("Prior OSD artifacts failed pose score verification")
        rows = start_rows
        focus_key = feasibility.FULL_PLUS
        focus = keys.index(focus_key)
        direction = witness_direction(weights, [keys.index(k) for k in PRESERVE], focus)
        response = weights @ direction
        current = (weights @ corrections.reshape(len(names), -1)).reshape(wanted.shape)
        start = v + stack(witness_fields, guards[focus]["weights"], v)
        reference = v + stack(reference_fields, guards[focus]["weights"], v)
        if local_report and not edge_only:
            dense_samples = interior_samples(v, start, cloth["t_active"], oracle, samples)
        protected = {key for key, row in start_rows.items() if not row["failures"]}
        clearance_keys = ("pen_confirmed", "pen_tris", "body_poke")
        distortion = ("spike_verts", "fold_tris", "crush", "smear", "stretch_edges", "worst_edge_stretch",
                      "mid_cross", "float_n")
        for strength in ((.0002, .002, .01) if edge_only else (.25, .5, 1.)):
            trial_move = current.copy()
            posed = start.astype(float)
            repaired_edges = set()
            for _ in range(12 if edge_only else 3):
                if edge_only:
                    shift, active_edges = edge_shift(v, reference, posed, edges, m, strength)
                    repaired_edges.update(map(tuple, active_edges))
                else:
                    shift, affected = strain_shift(v, reference, posed, cloth["t_active"], edges, m)
                    query = m.query_signed_distance(posed, surfaces[focus])
                    normals = surfaces[focus].face_normals[query["nearest_tri"]]
                    inward = np.minimum(0., np.einsum("ij,ij->i", shift, normals))
                    near = query["signed_dist"] < .12
                    shift[near] -= inward[near, None] * normals[near]
                    if local_report:
                        contact, contact_report = extended_contact(
                            posed, surfaces[focus], rest, dense_samples, oracle, cloth["t_active"], m, scoring, v)
                        shift = strength * shift + .45 * contact
                    else:
                        contact, _ = witness_shift(posed, surfaces[focus], rest, samples, oracle, cloth["t_active"], m, scoring)
                        shift = strength * shift + .25 * contact
                shift[locked] = 0.
                shift[freeze, 0] = 0.
                for group in groups:
                    shift[group] = shift[group].mean(axis=0)
                proposed = response[:, None, None] * shift
                step = proposed * local_peak_scale(trial_move, proposed, groups)[None, :, None]
                trial_move += step
                posed += step[focus]
            label = f"{strength:.4f}" if edge_only else f"{strength:.2f}"
            candidate = corrections + direction[:, None, None] * (trial_move[focus] - current[focus])
            artifact = f"{'edge' if edge_only else 'strain'}_{label}.osd"
            scores, lock, coupling = roundtrip(candidate, artifact)
            lost = sorted(key for key in protected if scores[key]["failures"])
            focused = scores[focus_key]["score"]
            against = reference_rows[focus_key]["score"]
            clearance_loss = [k for k in clearance_keys if focused[k] > start_rows[focus_key]["score"][k]]
            regressions = [k for k in distortion if focused[k] > against[k] + 1e-6]
            strain_trials[label] = dict(lost_passing_poses=lost,
                                        clearance_regressions=clearance_loss, focus_regressions=regressions, poses=scores)
            if edge_only:
                strain_trials[label]["repaired_edges"] = sorted(repaired_edges)
            else:
                strain_trials[label]["affected_faces_and_edges"] = affected
            if local_report and not edge_only:
                strain_trials[label]["last_contact_witnesses"] = contact_report
            print(f"Full Plus {'edge margin' if edge_only else 'strain'} {label}: {focused['pen_confirmed']} confirmed, "
                  f"{focused['smear']} smear, {len(lost)} prior passes lost", flush=True)
            if not (lost or clearance_loss or regressions or "peak_move" in scores[focus_key]["failures"]):
                if selected_attempt == "control" or sum(focused[k] for k in clearance_keys) < sum(
                        rows[focus_key]["score"][k] for k in clearance_keys):
                    selected_attempt = label
                    rows, lock_error, coupling_error, selected_corrections = scores, lock, coupling, candidate
        if selected_attempt != "control":
            corrections = selected_corrections
        else:
            rows, lock_error, coupling_error = reference_rows, reference_lock, reference_coupling
            corrections = np.stack([reference_fields[n].astype(float) - fields[n] for n in names])
    else:
        rows, lock_error, coupling_error = roundtrip(
            corrections, "clearance_candidate.osd" if clearance else "fit_candidate.osd")
    if witness:
        focus_key = feasibility.FULL_PLUS
        focus = keys.index(focus_key)
        direction = witness_direction(weights, [keys.index(k) for k in PRESERVE], focus)
        response = weights @ direction
        protected = {key for key, row in rows.items() if not row["failures"]}
        control = rows[focus_key]["score"]
        current = (weights @ corrections.reshape(len(names), -1)).reshape(wanted.shape)
        trial_move = current.copy()
        for step in range(1, 5):
            shift, hits = witness_shift(baseline[focus] + trial_move[focus], surfaces[focus], rest,
                                        samples, oracle, cloth["t_active"], m, scoring)
            shift[locked] = 0.
            shift[freeze, 0] = 0.
            for group in groups:
                shift[group] = shift[group].mean(axis=0)
            proposed = response[:, None, None] * shift
            trial_move += proposed * local_peak_scale(trial_move, proposed, groups)[None, :, None]
            if step not in (1, 2, 4):
                continue
            candidate = corrections + direction[:, None, None] * (trial_move[focus] - current[focus])
            scores, lock, coupling = roundtrip(candidate, f"witness_{step}.osd")
            lost = sorted(key for key in protected if scores[key]["failures"])
            focused = scores[focus_key]["score"]
            clearance_keys = ("pen_confirmed", "pen_tris", "body_poke")
            improved = (all(focused[k] <= control[k] for k in clearance_keys)
                        and any(focused[k] < control[k] for k in clearance_keys))
            distortion = ("spike_verts", "fold_tris", "crush", "smear", "stretch_edges", "worst_edge_stretch",
                          "mid_cross", "float_n")
            worsened = [k for k in distortion if focused[k] > control[k] + 1e-6]
            witness_trials[str(step)] = dict(active_before=hits, lost_passing_poses=lost, focus_regressions=worsened,
                                             poses=scores)
            print(f"Full Plus witness step {step}: {focused['pen_confirmed']} confirmed, "
                  f"{len(lost)} prior passes lost", flush=True)
            if improved and not lost and not worsened and "peak_move" not in scores[focus_key]["failures"]:
                best = rows[focus_key]["score"]
                if sum(focused[k] for k in clearance_keys) < sum(best[k] for k in clearance_keys):
                    selected_attempt = str(step)
                    rows, lock_error, coupling_error = scores, lock, coupling
                    selected_corrections = candidate
        if selected_attempt != "control":
            corrections = selected_corrections
    projection = (weights @ corrections.reshape(len(names), -1)).reshape(wanted.shape)
    total_pass = sum(not row["failures"] for row in rows.values())
    return dict(selected="h9b", reason="shared_fit_pass" if total_pass == len(keys) else "shared_fit_failed",
                target_run=evidence["run"], targets_sha256=cache.digest(path), fields=names,
                pinned_poses=pin,
                witness_trials=witness_trials, selected_attempt=selected_attempt,
                strain_trials=strain_trials,
                spike_trials=spike_trials, starting_spike_ids=spike_ids,
                crush_trials=crush_trials, starting_crush_faces=crush_ids,
                contact_trials=contact_trials,
                smear_trials=smear_trials,
                clearance_deficit_by_refresh=diagnostics,
                constrained_rank=rank,
                preserialization_rms=float(np.sqrt(np.mean(np.sum((projection - wanted) ** 2, axis=2)))),
                lock_error=float(lock_error), coupling_error=float(coupling_error), passed_poses=total_pass, poses=rows)
