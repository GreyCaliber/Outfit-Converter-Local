"""Bounded two-pose feasibility screen on one connected pre-stress patch."""
import numpy as np
from scipy.optimize import linprog

from ws5_native_endpoint import dense_grid
from ws5_prestress_clearance import new_contact_or_depth, patch_weights, spike_delta
from ws5_slider_fit import eligible_fields

SLIDER = "BreastsNewSH"
POSES = ("BustierXL@0.7", "BustierXL@0.9")
CAP = 0.1  # Per component, in slider units.


def patch_samples(verts, incident, positions, metrics):
    ids, bary = dense_grid(verts, incident, positions, edge_growth=2 * np.sqrt(3) * CAP)
    u, v = metrics.unique_edges(incident)
    return (np.concatenate((ids, np.column_stack((u, v, v)))),
            np.concatenate((bary, np.tile((.5, .5, 0.), (len(u), 1)))))


def run(state, probe, native_poses, *, direct=False, corner=False):
    capture, body = state["capture"], state["body"]
    source, fields = capture["pre_sg"], state["completed_pre"]
    verts, tris = source.verts, state["cloth"]["t_active"]
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    guards = {g["pose_key"]: g for g in capture["guards"]}
    selected = [guards[key] for key in POSES]
    result = dict(selected="h9b", slider=SLIDER, poses=POSES)
    if SLIDER not in eligible_fields(state, selected) or SLIDER not in fields:
        return dict(result, reason="slider ineligible")

    def pose(fields, guard):
        return (verts.astype(float) + stack(fields, guard["weights"], verts)).astype(verts.dtype)

    edges = metrics.unique_edges(tris)
    u, v = edges
    rest_lengths = np.linalg.norm(verts[u] - verts[v], axis=1)
    positions = [pose(fields, guard) for guard in selected]
    spikes = [metrics.compute_spikes(verts, p, eu=u, ev=v) for p in positions]
    recurring = np.logical_and.reduce([s["spike_mask"] for s in spikes])
    for key in POSES:
        ids = native_poses[key]["conform_input_spikes"]["sources"]["reproduced_with_authored"]
        recurring &= np.isin(np.arange(len(verts)), ids)
    masks = probe.lock_masks(capture["engine"], source)
    locked = np.logical_or.reduce([m for name, m in masks.items() if name != "front_chest"])
    # A flagged vertex can be locked while the other endpoint can shorten its edge.
    threshold = np.maximum(metrics.SPIKE_MIN_LEN,
                           metrics.SPIKE_MIN_RATIO * np.maximum(rest_lengths, metrics.SPIKE_REST_FLOOR))
    targets = recurring[u] | recurring[v]
    for points in positions:
        targets &= np.linalg.norm(points[v] - points[u], axis=1) > threshold
    seeds = np.zeros(len(verts), dtype=bool)
    seeds[u[targets]] = seeds[v[targets]] = True
    result.update(recurring_vertices=int(recurring.sum()), shared_edges=int(targets.sum()),
                  unlocked_endpoints=int((seeds & ~locked).sum()))
    center, taper = patch_weights(edges, ~locked, seeds, spikes[-1]["vert_dev"])
    if not taper.any():
        return dict(result, reason="no editable recurring patch")
    incident = tris[np.any(taper[tris] > 0, axis=1)]
    ids, bary = patch_samples(verts, incident, positions, metrics)

    def samples(points):
        return np.einsum("ij,ijc->ic", bary, points[ids])

    for reference in (body, capture["ref"]):
        rest = metrics.prepare_body_surface(reference.base_verts, reference.base_tri_arr)
        inside = metrics.query_signed_distance(samples(verts), rest)["signed_dist"] < -.05
        locked[ids[inside][bary[inside] > 0]] = True
    _, taper = patch_weights(edges, ~locked & (taper > 0), seeds,
                            spikes[-1]["vert_dev"], center=center)
    support = np.flatnonzero(taper)
    if not len(support):
        return dict(result, reason="no patch after tucked protection")
    incident = tris[np.any(taper[tris] > 0, axis=1)]
    ids, bary = patch_samples(verts, incident, positions, metrics)
    affected = np.any((taper[ids] > 0) & (bary > 0), axis=1)
    ids, bary = ids[affected], bary[affected]
    columns = np.einsum("ij,ijk->ik", bary, ids[:, :, None] == support)
    eps = float(state["scoring"].get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    touches = (taper[u] > 0) | (taper[v] > 0)
    targets &= touches
    if not targets.any():
        return dict(result, reason="no shared over-threshold edge in patch", center=center)

    rows, limits, checks = [], [], []
    for guard, points in zip(selected, positions):
        weights = guard["weights"]
        weight = float(weights[SLIDER])
        surface = metrics.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr)
        base = metrics.query_signed_distance(samples(points), surface, eps=eps)
        normals = surface.face_normals[base["nearest_tri"]]
        clearance = (-weight * columns[:, :, None] * normals[:, None, :]).reshape(len(ids), -1)
        margin = np.maximum(base["signed_dist"] - eps, 0.)
        near = margin < abs(weight) * np.sqrt(3) * CAP
        rows.append(np.column_stack((clearance[near], np.zeros(near.sum()))))
        limits.append(margin[near])
        checks.append((surface, base["signed_dist"]))
        if direct:
            continue
        direction = metrics.normalize_rows(points[v[targets]] - points[u[targets]])
        incidence = (v[targets, None] == support).astype(float) - (u[targets, None] == support)
        gradient = (weight * incidence[:, :, None] * direction[:, None, :]).reshape(targets.sum(), -1)
        rows.append(np.column_stack((gradient, np.ones(len(gradient)))))
        limits.append(np.zeros(len(gradient)))

    bounds = [(0., 0.) if coord == 0 and masks["front_chest"][vertex]
              else (-CAP * taper[vertex], CAP * taper[vertex])
              for vertex in support for coord in range(3)]
    if direct:
        return direct_screen(result, probe, verts, fields, selected, positions, spikes, edges,
                             recurring, support, center, bounds, rows, limits, checks, samples, eps, pose,
                             corner=corner)
    objective = np.r_[np.zeros(len(bounds)), -1.]
    fit = linprog(objective, A_ub=np.concatenate(rows), b_ub=np.concatenate(limits),
                  bounds=[*bounds, (0., None)], method="highs")
    if not fit.success:
        raise ValueError(f"Bustier patch LP failed: {fit.message}")
    result.update(center=center, support=support.tolist(), target_edges=int(targets.sum()),
                  linear_shortening=float(fit.x[-1]), samples_per_pose=len(ids))
    if fit.x[-1] <= 1e-6:
        geometry_only = linprog(objective, A_ub=np.concatenate(rows[1::2]),
                                b_ub=np.concatenate(limits[1::2]),
                                bounds=[*bounds, (0., None)], method="highs")
        if not geometry_only.success:
            raise ValueError(f"Bustier patch geometry control failed: {geometry_only.message}")
        result["geometry_only_shortening"] = float(geometry_only.x[-1])
        return dict(result, reason="no common shortening in linear screen")

    field = fields[SLIDER].copy()
    field[support] += fit.x[:-1].reshape(-1, 3)
    trial = {**fields, SLIDER: field}
    result["checks"] = {}
    for guard, before, spike, (surface, base) in zip(selected, positions, spikes, checks):
        after = pose(trial, guard)
        signed = metrics.query_signed_distance(samples(after), surface, eps=eps)["signed_dist"]
        mask = metrics.compute_spikes(verts, after, eu=u, ev=v)["spike_mask"]
        shortening = (np.linalg.norm(before[v[targets]] - before[u[targets]], axis=1)
                      - np.linalg.norm(after[v[targets]] - after[u[targets]], axis=1))
        result["checks"][guard["pose_key"]] = dict(
            minimum_shortening=float(shortening.min()),
            clearance_failures=int(new_contact_or_depth(base, signed, eps).sum()),
            **spike_delta(spike["spike_mask"], mask),
        )
    passed = all(r["minimum_shortening"] > 0 and not r["clearance_failures"]
                 and r["removed"] and not r["introduced"] for r in result["checks"].values())
    return dict(result, reason="passes two-pose screen" if passed else "rejected at two-pose screen")


def direct_screen(result, probe, verts, fields, guards, positions, spikes, edges,
                  recurring, support, center, bounds, rows, limits, checks, samples, eps, pose, *, corner):
    """Minimize a recurring spike vertex's worst deviation excess across both poses."""
    metrics = probe.Metrics
    u, v = edges
    matrix, rhs = np.concatenate(rows), np.concatenate(limits)
    objective = np.r_[np.zeros(len(bounds)), 1.]
    result.update(center=center, support=support.tolist(), attempts=[])
    targets = np.flatnonzero(recurring)
    for vertex in targets:
        if corner and vertex != 990:
            continue
        neighbors = np.r_[v[u == vertex], u[v == vertex]]
        coefficient = (vertex == support).astype(float) - (
            neighbors[:, None] == support).mean(axis=0)
        if not coefficient.any():
            continue
        slopes, thresholds, details = [], [], {}
        rest_lengths = np.linalg.norm(verts[neighbors] - verts[vertex], axis=1)
        for guard, points in zip(guards, positions):
            weight = float(guard["weights"][SLIDER])
            displacement = points.astype(float) - verts
            offset = displacement[vertex] - displacement[neighbors].mean(axis=0)
            norm = np.linalg.norm(offset)
            # Use the corner threshold if any incident edge could satisfy the corner rule.
            corner_limits = np.maximum(2.5, 6. * np.maximum(rest_lengths, metrics.SPIKE_REST_FLOOR))
            offsets = points[neighbors].astype(float) - points[vertex]
            length = np.linalg.norm(offsets, axis=1)
            incidence = (neighbors[:, None] == support).astype(float) - (vertex == support)
            caps = np.asarray([max(abs(lo), abs(hi)) for lo, hi in bounds]).reshape(-1, 3)
            travel = abs(weight) * np.linalg.norm(np.abs(incidence) @ caps, axis=1)
            can_corner = length + (travel if corner else 2. * np.sqrt(3.) * CAP * abs(weight)) >= corner_limits
            threshold = 2.5 if not corner and np.any(can_corner) else metrics.SPIKE_DEV_THRESHOLD
            slope = weight * coefficient[:, None] * offset[None, :] / norm
            slopes.append(np.r_[slope.ravel(), -1.])
            thresholds.append(threshold - norm - 1e-5)
            if corner:
                key = guard["pose_key"]
                details[key] = []
                for i in np.flatnonzero(can_corner):
                    gradient = weight * incidence[i, :, None] * offsets[i, None, :] / length[i]
                    slopes.append(np.r_[gradient.ravel(), -1.])
                    thresholds.append(corner_limits[i] - length[i] - 1e-5)
                    details[key].append(dict(neighbor=int(neighbors[i]), before=float(length[i]),
                                             limit=float(corner_limits[i]), travel_bound=float(travel[i])))
        fit = linprog(objective, A_ub=np.vstack((matrix, slopes)), b_ub=np.r_[rhs, thresholds],
                      bounds=[*bounds, (None, None)], method="highs")
        if not fit.success:
            raise ValueError(f"Direct spike LP failed: {fit.message}")
        field = fields[SLIDER].copy()
        field[support] += fit.x[:-1].reshape(-1, 3)
        trial = {**fields, SLIDER: field}
        attempt = dict(vertex=int(vertex), linear_excess=float(fit.x[-1]), poses={})
        if corner:
            attempt["corner_edges"] = details
        for guard, old, (surface, base) in zip(guards, spikes, checks):
            after = pose(trial, guard)
            signed = metrics.query_signed_distance(samples(after), surface, eps=eps)["signed_dist"]
            spike = metrics.compute_spikes(verts, after, eu=u, ev=v)
            attempt["poses"][guard["pose_key"]] = dict(
                deviation=[float(old["vert_dev"][vertex]), float(spike["vert_dev"][vertex])],
                clearance_failures=int(new_contact_or_depth(base, signed, eps).sum()),
                **spike_delta(old["spike_mask"], spike["spike_mask"]),
            )
            if corner:
                for edge in details[guard["pose_key"]]:
                    edge["after"] = float(np.linalg.norm(after[edge["neighbor"]] - after[vertex]))
        result["attempts"].append(attempt)
        if all(vertex in p["removed"] and not p["introduced"] and not p["clearance_failures"]
               for p in attempt["poses"].values()):
            return dict(result, reason="passes two-pose direct spike screen", passing_vertex=int(vertex))
    return dict(result, reason="no direct spike candidate passed both poses")
