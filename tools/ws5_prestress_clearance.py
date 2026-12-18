"""Select a local repair on the captured pre-stress mesh and guard its clearance."""

from types import SimpleNamespace

import numpy as np
from scipy.optimize import minimize

import ws5_authored_spike as authored
import ws5_native_context as context
from ws5_native_endpoint import dense_grid, outcome
import ws5_upstream


LABEL = "pre_stress_clearance_repair"
LOCAL_LABEL = "pre_stress_local_repair"
PROJECTED_LABEL = "pre_stress_projected_repair"
REFERENCE_PATCH_LABEL = "pre_stress_reference_patch"
REFERENCE_SEARCH_LABEL = "pre_stress_reference_search"
REFERENCE_BATCH_LABEL = "pre_stress_reference_batch"
SCALES = (1.0, 0.5, 0.25)
CLEARANCE_MEASURES = ("pen_confirmed", "pen_tris", "body_poke", "pen_max", "pen_p99")
STRAIN_MEASURES = ("fold_tris", "stretch_edges", "worst_edge_stretch", "mid_cross")


def new_contact_or_depth(before, after, eps):
    """Keep clear samples outside the guard band and retain existing clearance within tolerance."""
    return after < np.minimum(before, eps) - 1e-5


def spike_delta(before, after):
    return dict(removed=np.flatnonzero(before & ~after).tolist(),
                introduced=np.flatnonzero(after & ~before).tolist())


def patch_weights(edges, eligible, spikes, deviation, *, center=None):
    """Select a connected two-ring interior with a fixed third-ring boundary."""
    neighbors = [[] for _ in eligible]
    for a, b in zip(*edges):
        neighbors[a].append(b)
        neighbors[b].append(a)

    def rings(seed):
        layers = [{seed}] if eligible[seed] else [set()]
        visited = layers[0].copy()
        for _ in range(2):
            layer = {n for vertex in layers[-1] for n in neighbors[vertex] if eligible[n]} - visited
            layers.append(layer)
            visited.update(layer)
        return layers

    if center is None:
        seeds = np.flatnonzero(eligible & spikes)
        if not len(seeds):
            return None, np.zeros(len(eligible))
        center = int(max(seeds, key=lambda seed: (
            sum(int(spikes[i]) for i in set.union(*rings(seed))), deviation[seed], -seed,
        )))
    weights = np.zeros(len(eligible))
    for layer, weight in zip(rings(center), (1., 2. / 3., 1. / 3.)):
        weights[list(layer)] = weight
    return center, weights


def reference_correction(engine, binding, slider, field, weights, freeze_x):
    """Apply the engine's offset-preserving reference transport inside the patch."""
    ref = engine.ref
    normals = engine._get_morph_body(slider)[1]
    transported = engine._transport_binding_delta(binding, ref.slider_deltas[slider], normals)
    delta = (weights[:, None] * (transported - field)).astype(field.dtype)
    delta[freeze_x, 0] = 0.
    return delta


def screen_reference_patches(edges, eligible, spikes, deviation, raw_delta, score_spikes):
    """Rank all eligible centers before building the finalist's clearance grid."""
    attempts = []
    best = None
    for center in np.flatnonzero(eligible & spikes).tolist():
        _, weights = patch_weights(edges, eligible, spikes, deviation, center=center)
        delta = (weights[:, None] * raw_delta).astype(raw_delta.dtype)
        moving = int(np.count_nonzero(np.any(delta != 0, axis=1)))
        changes = spike_delta(spikes, score_spikes(delta))
        magnitude = float(np.linalg.norm(delta))
        passing = moving >= 2 and bool(changes["removed"]) and not changes["introduced"]
        attempts.append(dict(center=center, changed_vertices=moving, edit_norm=magnitude,
                             clean_gain=passing, **changes))
        rank = (len(changes["removed"]), -magnitude, -center)
        if passing and (best is None or rank > best[0]):
            best = rank, center, weights
    return (None, None, attempts) if best is None else (best[1], best[2], attempts)


def project_displacement(desired, normals, margin, freeze_x):
    """Project onto clearance half-spaces in the editable coordinates."""
    axes = slice(1, None) if freeze_x else slice(None)
    target = desired[axes].astype(float)
    normals = normals[:, axes]
    point = target.copy()
    active = []
    for _ in range(32):
        residual = normals @ point + margin
        if residual.min(initial=0.) >= -1e-8:
            result = np.zeros(3)
            # Radial scaling preserves feasibility because zero satisfies every plane.
            cap = np.linalg.norm(target)
            result[axes] = point * min(1., cap / max(np.linalg.norm(point), 1e-12))
            return result
        index = int(np.argmin(residual))
        if index in active:
            break
        active.append(index)
        planes, slack = normals[active], margin[active]
        solution = minimize(
            lambda x: .5 * np.sum((x - target)**2), point, jac=lambda x: x - target,
            constraints={"type": "ineq", "fun": lambda x: planes @ x + slack, "jac": lambda x: planes},
            method="SLSQP", options={"ftol": 1e-11},
        )
        if not solution.success or not np.isfinite(solution.x).all():
            break
        point = solution.x
    return np.zeros(3)


def run(converter, capture, cloth, body, completed_pre, retained_authored, morph, metrics,
        scoring, judge, measures, lock_masks, *, individual=False, projected=False, reference_patch=False,
        reference_search=False, reference_center=None, preflight_only=False):
    reference_patch = reference_patch or reference_search
    individual = individual or projected
    label = PROJECTED_LABEL if projected else LOCAL_LABEL if individual else LABEL
    if reference_patch:
        label = REFERENCE_SEARCH_LABEL if reference_search else REFERENCE_PATCH_LABEL
    if reference_center is not None:
        label = REFERENCE_BATCH_LABEL
    result = dict(selected="h9b", accepted=False, strict_shadow_pass=False)
    pre, disk = capture["fields"], cloth["fields"]
    editable, stress, guards = set(capture["editable"]), capture["stress"], capture["guards"]
    blocked = context.tier3_sliders(stress)
    slider = authored.SLIDER
    winter = next((p for p in guards if p["pose_key"] == authored.POSE), None)
    if (slider not in editable or slider in blocked or slider not in pre
            or slider not in completed_pre or slider not in disk or winter is None):
        return dict(result, reason="missing_eligible_pre_stress_context")

    # Work in captured garment coordinates. The native body and fixed sliders provide pose context.
    source = capture["pre_sg"]
    v, tris = source.verts, cloth["t_active"]
    sg = SimpleNamespace(verts=v, tris=tris)
    stack = morph.stack_weighted_deltas
    eu, ev = metrics.unique_edges(tris)
    posed = v + stack(completed_pre, winter["weights"], v)
    distortion = metrics.compute_spikes(v, posed, eu=eu, ev=ev)
    spikes = distortion["spike_mask"]
    result.update(source_pose=authored.POSE, slider=slider, source_spikes=int(spikes.sum()))
    masks = lock_masks(capture["engine"], source)
    locked = np.logical_or.reduce([mask for name, mask in masks.items() if name != "front_chest"])
    freeze_x = masks["front_chest"]
    if reference_patch:
        engine = capture["engine"]
        if (source.binding is None or slider not in engine.ref.slider_deltas
                or slider not in engine.ref.body_eval_deltas):
            return dict(result, reason="missing_reference_binding_or_slider")
        if reference_search:
            raw_delta = reference_correction(
                engine, source.binding, slider, pre[slider], np.ones(len(v)), freeze_x,
            )
            if not np.isfinite(raw_delta).all():
                return dict(result, reason="nonfinite_reference_transport")

            def score_spikes(delta):
                fields = {**completed_pre, slider: pre[slider] + delta}
                candidate = v + stack(fields, winter["weights"], v)
                return metrics.compute_spikes(v, candidate, eu=eu, ev=ev)["spike_mask"]

            center, weights, attempts = screen_reference_patches(
                (eu, ev), ~locked, spikes, distortion["vert_dev"], raw_delta, score_spikes,
            )
            result.update(patch_screen=attempts, patch_centers_tested=len(attempts),
                          patch_centers_with_gain=sum(row["clean_gain"] for row in attempts))
            if center is None:
                return dict(result, reason="no_reference_patch_with_clean_spike_gain")
            if preflight_only:
                return dict(result, reason="reference_center_screen_complete")
        else:
            center, weights = patch_weights(
                (eu, ev), ~locked, spikes, distortion["vert_dev"], center=reference_center,
            )
        if center is None:
            return dict(result, reason="no_unlocked_patch_seed")
        delta = reference_correction(engine, source.binding, slider, pre[slider], weights, freeze_x)
        if not np.isfinite(delta).all():
            return dict(result, reason="nonfinite_reference_transport")
        result["patch_center"] = center
        # Include the intended interior so tucked support can also cut paths through unchanged rows.
        moving = weights > 0.
    else:
        delta = authored.local_relaxation(
            pre[slider], (eu, ev), spikes & ~locked, np.minimum(1.0, 0.5 * source.topo["avg_edge_len"]), freeze_x,
        )
        moving = np.any(delta != 0, axis=1)
    result.update(unlocked_vertices=int(moving.sum()), clearance_attempts=[])
    if not moving.any():
        return dict(result, reason="no_unlocked_spike_support")

    def edit(scale, vertex=None):
        field = pre[slider].copy()
        rows = moving if vertex is None else vertex
        field[rows] += scale * delta[rows]
        return {**completed_pre, slider: field}

    incident = tris[moving[tris].any(axis=1)]
    snapshots = (completed_pre,) if (individual or reference_patch) else (completed_pre, edit(1.0))
    positions = (v + stack(fields, p["weights"], v) for p in guards for fields in snapshots)
    # Moving one endpoint grows an edge by at most the largest weighted single edit.
    edge_growth = 0.
    if individual or reference_patch:
        peak_weight = max(abs(p["weights"].get(slider, 0.)) for p in guards)
        movement = np.linalg.norm(delta, axis=1)
        if reference_patch:
            # A protected cut only decreases taper weights. Account for movement at both endpoints.
            face_movement = movement[incident]
            edge_growth = peak_weight * (face_movement + np.roll(face_movement, 1, axis=1)).max(axis=1)
        else:
            edge_growth = peak_weight * float(movement.max())
    try:
        ids, bary = dense_grid(v, incident, positions, edge_growth=edge_growth)
    except ValueError as exc:
        return dict(result, reason=str(exc))
    # Sample edge midpoints as well as the vertices and triangle interiors from dense_grid.
    incident_eu, incident_ev = metrics.unique_edges(incident)
    edge_ids = np.column_stack((incident_eu, incident_ev, incident_ev))
    ids = np.concatenate((ids, edge_ids))
    bary = np.concatenate((bary, np.tile([0.5, 0.5, 0.0], (len(edge_ids), 1))))
    rest = metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    ref = capture["ref"]
    ref_rest = metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)

    def samples(points):
        return np.einsum("ij,ijc->ic", bary, points[ids])

    support = bary > 0
    rest_points = samples(v)
    tucked = np.zeros(len(v), dtype=bool)
    for surface in (rest, ref_rest):
        inside = metrics.query_signed_distance(rest_points, surface)["signed_dist"] < -.05
        tucked[ids[inside][support[inside]]] = True
    moving &= ~tucked
    locked |= tucked
    if reference_patch:
        _, weights = patch_weights((eu, ev), ~locked, spikes, distortion["vert_dev"], center=center)
        delta = reference_correction(engine, source.binding, slider, pre[slider], weights, freeze_x)
        moving = np.any(delta != 0, axis=1)
        result.update(patch_vertices=np.flatnonzero(weights).tolist(),
                      patch_max_edit=float(np.linalg.norm(delta, axis=1).max()),
                      patch_edit_norm=float(np.linalg.norm(delta)))
        if moving.sum() < 2:
            return dict(result, reason="insufficient_unlocked_patch_support")
    if not moving.any():
        return dict(result, reason="no_support_outside_tucked_surface")
    active_samples = (moving[ids] & support).any(axis=1)
    ids, bary = ids[active_samples], bary[active_samples]
    result["clearance_samples"] = len(ids)
    oracle = metrics.build_rest_oracle(v, tris, rest, eps_rest=float(scoring.get("eps_rest", metrics.DEFAULT_EPS_REST)))
    eps = float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS))

    def pose_geometry(guard):
        weights = guard["weights"]
        surface = metrics.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr,
        )
        before = v + stack(completed_pre, weights, v)
        baseline = metrics.query_signed_distance(samples(before), surface, eps=eps)
        return surface, before, baseline

    proposals = [(None, scale) for scale in ((1.,) if reference_patch else SCALES)]
    if individual:
        proposals = [(int(vertex), 1.0) for vertex in np.flatnonzero(moving)]
    attempts = {(vertex, scale): dict(scale=scale) for vertex, scale in proposals}
    survivors = set()
    winter_key, winter_weights = winter["pose_key"], winter["weights"]
    sample_rows = {vertex: np.flatnonzero(((ids == vertex) & (bary > 0)).any(axis=1))
                   for vertex, _ in proposals if vertex is not None}
    if projected:
        # Each vertex contributes its barycentric coefficient times the signed slider weight.
        planes = {vertex: [] for vertex in sample_rows}
        coefficients = {vertex: np.sum((ids[rows] == vertex) * bary[rows], axis=1)
                        for vertex, rows in sample_rows.items()}
        for guard in guards:
            weight = guard["weights"].get(slider, 0.)
            if weight == 0.:
                continue
            surface, _, baseline = pose_geometry(guard)
            margins = np.maximum(baseline["signed_dist"] - eps, 0.)
            normals = surface.face_normals[baseline["nearest_tri"]]
            for vertex, rows in sample_rows.items():
                matrix = normals[rows] * (weight * coefficients[vertex])[:, None]
                slack = margins[rows]
                binding = slack < np.linalg.norm(matrix, axis=1) * np.linalg.norm(delta[vertex])
                if binding.any():
                    planes[vertex].append(np.column_stack((matrix[binding], slack[binding])))
        for proposal in proposals:
            vertex, _ = proposal
            constraints = np.concatenate(planes[vertex]) if planes[vertex] else np.empty((0, 4))
            desired = delta[vertex].copy()
            delta[vertex] = project_displacement(desired, constraints[:, :3], constraints[:, 3], freeze_x[vertex])
            attempts[proposal].update(
                projection_planes=len(constraints), desired_xyz=desired.tolist(),
                projected_xyz=delta[vertex].tolist(),
            )
        del planes
    for proposal in proposals:
        vertex, scale = proposal
        attempt = attempts[proposal]
        if vertex is not None:
            attempt["vertex"] = vertex
        if projected and not np.any(delta[vertex]):
            attempt.update(full_winter_spikes=int(spikes.sum()), removed=[], introduced=[],
                           reason="no_projected_displacement", pose=winter_key)
            continue
        after = v + stack(edit(scale, vertex), winter_weights, v)
        after_spikes = metrics.compute_spikes(v, after, eu=eu, ev=ev)["spike_mask"]
        changes = spike_delta(spikes, after_spikes)
        attempt.update(full_winter_spikes=int(after_spikes.sum()), **changes)
        if changes["removed"] and not changes["introduced"]:
            survivors.add(proposal)
        else:
            attempt.update(reason="no_clean_full_winter_spike_gain", pose=winter_key)
    result["geometry_pass_count"] = len(survivors)
    result["clearance_attempts"] = list(attempts.values())
    # Full Winter first so a failed endpoint can skip the remaining pose computations.
    for guard in [winter] + [p for p in guards if p is not winter]:
        if not survivors:
            break
        weights, key = guard["weights"], guard["pose_key"]
        surface, before, baseline = pose_geometry(guard)
        signed_before = baseline["signed_dist"]
        before_score = None
        for proposal in proposals:
            if proposal not in survivors:
                continue
            vertex, scale = proposal
            after = v + stack(edit(scale, vertex), weights, v)
            rows = sample_rows[vertex] if vertex is not None else slice(None)
            points = np.einsum("ij,ijc->ic", bary[rows], after[ids[rows]])
            signed_after = metrics.query_signed_distance(points, surface, eps=eps)["signed_dist"]
            bad = new_contact_or_depth(signed_before[rows], signed_after, eps)
            if bad.any():
                drop = signed_before[rows][bad] - signed_after[bad]
                shortfall = np.minimum(signed_before[rows][bad], eps) - signed_after[bad]
                attempts[proposal].update(
                    reason="sampled_clearance_regression", pose=key, samples=int(bad.sum()),
                    max_clearance_drop=float(drop.max()), max_clearance_shortfall=float(shortfall.max()),
                )
                survivors.remove(proposal)
                continue
            if before_score is None:
                before_score = judge(sg, before, surface, rest, oracle, scoring, key)
            after_score = judge(sg, after, surface, rest, oracle, scoring, key)
            checks = CLEARANCE_MEASURES + STRAIN_MEASURES if (projected or reference_patch) else CLEARANCE_MEASURES
            regressions = [k for k in checks if after_score[k] > before_score[k] + 1e-6]
            if reference_patch:
                attempts[proposal].setdefault("pose_metrics", {})[key] = {
                    k: [before_score[k], after_score[k]] for k in ("spike_verts", *checks)
                }
            if regressions:
                attempts[proposal].update(
                    reason="surface_judge_regression", pose=key, measures=regressions,
                    regression_values={k: [before_score[k], after_score[k]] for k in regressions},
                )
                survivors.remove(proposal)
    if not survivors:
        return dict(result, reason="no_pre_stress_candidate_passed")
    vertex, scale = max(
        survivors,
        key=lambda p: (len(attempts[p]["removed"]), p[1], -p[0] if p[0] is not None else 0),
    ) if individual else max(survivors, key=lambda p: p[1])
    for passed in survivors:
        attempts[passed]["reason"] = "all_guards_passed"
    injected = {**pre, slider: edit(scale, vertex)[slider]}
    result.update(chosen_scale=scale, changed_vertices=1 if individual else int(moving.sum()))
    if individual:
        result["chosen_vertex"] = vertex
    if preflight_only:
        return dict(result, reason="all_pre_stress_guards_passed")
    try:
        replayed = ws5_upstream.replay(converter, capture["engine"], source, injected, editable, stress)
        final, changes = context.materialize(
            replayed, pre, capture["legacy"], disk, editable, blocked, cloth["xf"], morph,
            retained_authored=retained_authored,
        )
    except ValueError as exc:
        return dict(result, reason=str(exc))
    sg_disk = SimpleNamespace(verts=cloth["v"], tris=tris)
    score = ws5_upstream.evaluate(
        SimpleNamespace(ref=body), sg_disk, disk, final, guards, scoring, metrics, stack, judge,
        candidate_label=label, measures_to_score=measures,
    )
    drift = [name for name in changes["changed_sliders"]
             if not np.array_equal(final[name][locked], disk[name][locked])
             or not np.array_equal(final[name][freeze_x, 0], disk[name][freeze_x, 0])]
    result.update(changes, **outcome(score), protected_drift=drift, poses=score["poses"])
    winter_scores = score["poses"][authored.POSE]
    result["strict_shadow_pass"] &= (
        not drift and not changes["tier3_changes_suppressed"]
        and winter_scores[label]["spike_verts"] < winter_scores["h9b"]["spike_verts"]
        and score["candidate_totals"]["spike_verts"] < score["h9b_totals"]["spike_verts"]
    )
    return dict(result, reason="scored_shadow_candidate")


def run_reference_batch(converter, capture, cloth, body, completed_pre, retained_authored,
                        morph, metrics, scoring, judge, measures, lock_masks):
    """Evaluate every geometry-screened reference patch before ranking for replay."""
    args = (converter, capture, cloth, body, completed_pre, retained_authored,
            morph, metrics, scoring, judge, measures, lock_masks)
    screen = run(*args, reference_search=True, preflight_only=True)
    if screen["reason"] != "reference_center_screen_complete":
        return screen
    checks = []
    survivors = []
    for proposal in screen["patch_screen"]:
        if not proposal["clean_gain"]:
            continue
        center = proposal["center"]
        check = run(*args, reference_patch=True, reference_center=center, preflight_only=True)
        checks.append(dict(check, center=center))
        if check["reason"] == "all_pre_stress_guards_passed":
            survivors.append(check)
    outcomes = {}
    for check in checks:
        attempts = check.get("clearance_attempts", [])
        reason = attempts[0]["reason"] if attempts else check["reason"]
        outcomes[reason] = outcomes.get(reason, 0) + 1
    screen.update(patch_guard_checks=checks, patch_guard_outcomes=outcomes,
                  patch_centers_guarded=len(checks), patch_centers_passing=len(survivors))
    if not survivors:
        return dict(screen, reason="no_reference_patch_passed_all_guards")
    winner = min(survivors, key=lambda check: (
        -len(check["clearance_attempts"][0]["removed"]), check["patch_edit_norm"], check["patch_center"],
    ))
    center = winner["patch_center"]
    evaluated = run(*args, reference_patch=True, reference_center=center)
    return {**screen, **evaluated, "patch_center": center}
