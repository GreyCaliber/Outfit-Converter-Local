"""Cached shadow trials for stress correction at newly spiking vertices."""
import json
from types import SimpleNamespace

import numpy as np
from scipy.optimize import linprog

import ws5_feasibility as feasibility
import ws5_native_context as context
import ws5_replay_cache as cache
import ws5_slider_fit as slider_fit
import ws5_upstream as upstream


def sample_context_for(state, probe, guards, active):
    """Build matching barycentric contact samples on the affected triangles."""
    cloth, body = state["cloth"], state["body"]
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    verts, fields = cloth["v"], cloth["fields"]
    tris = cloth["t_active"]
    tris = tris[active[tris].any(axis=1)]
    eps = float(state["scoring"].get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    poses = [verts + stack(fields, g["weights"], verts) for g in guards]
    ids, bary = feasibility.dense_grid(verts, tris, poses)
    affected = np.any(active[ids] & (bary > 0), axis=1)
    ids, bary = ids[affected], bary[affected]
    checks = []
    for guard, posed in zip(guards, poses):
        weights = guard["weights"]
        surface = metrics.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr,
        )
        points = np.einsum("ij,ijc->ic", bary, posed[ids])
        base = metrics.query_signed_distance(points, surface, eps=eps)
        checks.append((guard["pose_key"], weights, surface, base))
    return ids, bary, eps, checks


def clearance_steps(state, probe, names, direction, *, componentwise=False):
    """Choose shared attenuation per vertex or coordinate across all sliders."""
    verts = state["cloth"]["v"]
    stack = probe.MorphEngine.stack_weighted_deltas
    active = np.any(direction != 0, axis=(0, 2))
    targets = np.flatnonzero(active)
    if componentwise:
        energy = np.sum(direction[:, targets, :] ** 2, axis=0)
        priority = (energy / energy.sum(axis=1, keepdims=True)).ravel()
    else:
        priority = np.ones(len(targets))
    ids, bary, eps, checks = sample_context_for(state, probe, state["capture"]["guards"], active)
    columns = ids[:, :, None] == targets
    contributions = dict(zip(names, direction))
    planes, slack = [], []
    for _, weights, surface, base in checks:
        normals = surface.face_normals[base["nearest_tri"]]
        move = stack(contributions, weights, verts.astype(float))
        if componentwise:
            normal_move = move[ids] * normals[:, None, :] * bary[:, :, None]
            rows = np.einsum("ijc,ijk->ikc", normal_move, columns).reshape(len(ids), -1)
        else:
            normal_move = np.einsum("ijc,ic->ij", move[ids], normals) * bary
            rows = np.einsum("ij,ijk->ik", normal_move, columns)
        # Keep existing depth at already close contacts and allow positive clearance as slack.
        margin = np.maximum(base["signed_dist"] - eps, 0.)
        relevant = np.minimum(rows, 0.).sum(axis=1) + margin < -1e-8
        planes.append(-rows[relevant])
        slack.append(margin[relevant])
    matrix, rhs = np.concatenate(planes), np.concatenate(slack)
    if len(rhs):
        bounds = [(0., 1.) if weight > 0 else (0., 0.) for weight in priority]
        fit = linprog(-priority, A_ub=matrix, b_ub=rhs, bounds=bounds, method="highs")
        if not fit.success or not np.isfinite(fit.x).all() or np.any(matrix @ fit.x > rhs + 1e-7):
            raise ValueError(f"Local clearance step solve failed: {fit.message}")
        factors = np.clip(fit.x, 0., 1.)
    else:
        factors = (priority > 0).astype(float)
    steps = np.zeros((len(verts), 3 if componentwise else 1))
    factors = factors.reshape(len(targets), -1)
    steps[targets] = factors
    report = dict(sample_rows_per_pose=len(ids), constraint_rows=len(rhs),
                  factors={int(v): row.tolist() if componentwise else float(row[0])
                           for v, row in zip(targets, factors)})
    return direction * steps[None, :, :], (ids, bary, eps, checks), report


def sample_regressions(decoded, verts, probe, sample_context):
    ids, bary, eps, checks = sample_context
    rows = {}
    for key, weights, surface, base in checks:
        posed = verts + probe.MorphEngine.stack_weighted_deltas(decoded, weights, verts)
        points = np.einsum("ij,ijc->ic", bary, posed[ids])
        after = probe.Metrics.query_signed_distance(points, surface, eps=eps)
        new_hits = int(np.count_nonzero(after["confirmed"] & ~base["confirmed"]))
        deeper = int(np.count_nonzero((after["signed_dist"] < -eps)
                                     & (after["signed_dist"] < base["signed_dist"] - 1e-5)))
        if new_hits or deeper:
            rows[key] = dict(new_confirmed=new_hits, deeper_samples=deeper)
    return rows


def one_ring_patch(counts, locked, edges):
    """Pick the most recurrent editable seed and taper its unlocked one-ring."""
    seeds = np.flatnonzero((counts > 0) & ~locked)
    weights = np.zeros(len(counts))
    if not len(seeds):
        return None, weights
    center = int(seeds[np.argmax(counts[seeds])])
    u, v = edges
    neighbors = np.concatenate((v[u == center], u[v == center]))
    weights[neighbors[~locked[neighbors]]] = 0.5
    weights[center] = 1.0
    return center, weights


def deviation_step(offset, shift, radius):
    """First step in [0, 1] bringing a displacement into the target ball."""
    excess = offset @ offset - radius ** 2
    if excess <= 0:
        return 0.
    approach = -offset @ shift
    discriminant = approach ** 2 - (shift @ shift) * excess
    if approach <= 0 or discriminant < 0:
        return None
    step = excess / (approach + np.sqrt(discriminant))
    return float(step) if step <= 1. else None


def targeted_steps(verts, fields, guards, baseline, before, mean, names, corrections, stack):
    """Find the smallest isolated P26 edit reaching a stress-added spike's target."""
    # Aim 0.01u inside the 2.5u corner deviation limit. Neighbor positions
    # remain fixed for an isolated edit, so each pose gives a quadratic in step.
    radius = 2.49
    active = np.any(corrections != 0, axis=(0, 2))
    direction = dict(zip(names, corrections))
    choices = {}
    for guard, disk_mask, pre_mask in zip(guards, baseline, before):
        ids = np.flatnonzero(active & disk_mask & ~pre_mask)
        if not len(ids):
            continue
        weights = guard["weights"]
        posed = verts + stack(fields, weights, verts)
        displacement = posed.astype(float) - verts
        residual = displacement[ids] - mean[ids] @ displacement
        shifts = stack(direction, weights, verts.astype(float))
        for vertex, offset in zip(ids, residual):
            step = deviation_step(offset, shifts[vertex], radius)
            if step is None or step <= 0:
                continue
            if vertex not in choices or step < choices[vertex]["strength"]:
                choices[int(vertex)] = dict(strength=step, pose=guard["pose_key"],
                                            deviation=float(np.linalg.norm(offset)), target=radius)
    return choices


def pinned_edit(guards, names, focus, pinned, local_edit):
    """Preserve the focus XYZ shift using the least-norm supported slider edit."""
    weights = np.array([[g["weights"].get(name, 0.) for name in names] for g in guards], dtype=float)
    focus_index = next(i for i, g in enumerate(guards) if g["pose_key"] == focus)
    pins = [i for i, g in enumerate(guards) if g["pose_key"] in pinned]
    direction = slider_fit.witness_direction(weights, pins, focus_index)
    target = weights[focus_index] @ local_edit
    return direction[:, None] * target


def run(state, probe, directory, *, trial_name="P24"):
    """Screen progressively stronger steps toward the one-ring mean correction."""
    capture, cloth, body = (state[key] for key in ("capture", "cloth", "body"))
    morph, metrics = probe.MorphEngine, probe.Metrics
    fields, pre = cloth["fields"], state["completed_pre"]
    verts = cloth["v"]
    sg = SimpleNamespace(verts=verts, tris=cloth["t_active"])
    guards = capture["guards"]
    edges = metrics.unique_edges(sg.tris)
    stack = morph.stack_weighted_deltas

    def spike_mask(fields, weights, rest):
        posed = (rest.astype(float) + stack(fields, weights, rest)).astype(verts.dtype)
        return metrics.compute_spikes(verts, posed, eu=edges[0], ev=edges[1])["spike_mask"]

    baseline = [spike_mask(fields, g["weights"], verts) for g in guards]
    before = [spike_mask(pre, g["weights"], capture["sg"].verts) for g in guards]
    seed_counts = np.sum([after & ~old for after, old in zip(baseline, before)], axis=0)
    seeds = seed_counts > 0
    result = dict(selected="h9b", accepted=False, seeds=np.flatnonzero(seeds).tolist(), attempts={})
    if not seeds.any():
        return dict(result, reason="no_stress_spike_targets")

    _, mean, _, _, _, _, locked, freeze, *_ = feasibility.pose_context(state, probe)
    eligible = seeds & ~locked
    result["eligible_seeds"] = np.flatnonzero(eligible).tolist()
    patch_weights = None
    if trial_name == "P28":
        center, patch_weights = one_ring_patch(seed_counts, locked, edges)
        if center is None:
            return dict(result, reason="no_editable_spike_seed")
        eligible = patch_weights > 0
        result["patch_center"] = center
        result["patch_center_occurrences"] = int(seed_counts[center])
        result["patch_vertices"] = np.flatnonzero(eligible).tolist()
    blocked = context.tier3_sliders(capture["stress"])
    mapping = state["block_map"]
    names = []
    corrections = []
    writable = {}
    names_with_support = set(capture["editable"]) & fields.keys() & pre.keys() & mapping.keys()
    for name in sorted(names_with_support - blocked):
        stress = capture["legacy"][name].astype(float) - pre[name]
        # Restrict edits to existing written rows with a stress contribution.
        rows = eligible & np.any(fields[name] != 0, axis=1) & np.any(stress != 0, axis=1)
        shift = mean @ stress - stress
        shift[~rows] = 0
        shift[freeze, 0] = 0
        if patch_weights is not None:
            shift *= patch_weights[:, None]
        if shift.any():
            names.append(name)
            corrections.append(shift)
            writable[name] = rows
    if not names:
        return dict(result, reason="no_editable_stress_support")

    corrections = np.stack(corrections)
    sample_context = None
    clearance_limited = trial_name != "P24"
    if clearance_limited:
        corrections, sample_context, result["clearance_solve"] = clearance_steps(
            state, probe, names, 0.5 * corrections, componentwise=trial_name != "P25",
        )
        if not np.any(np.abs(corrections) > 1e-8):
            return dict(result, reason="no_feasible_step")
    strengths = (1.0, 0.25) if clearance_limited else (0.25, 0.5, 1.0)
    pinned = set()
    if trial_name == "P30":
        pinned = {g["pose_key"] for g in guards if g["pose_key"].startswith("Plus")
                  or g["pose_key"] in ("BustierXL@0", "Tier3:BVore")}
        result["pinned_poses"] = sorted(pinned)
    if trial_name in ("P29", "P30"):
        choices = targeted_steps(verts, fields, guards, baseline, before, mean, names, corrections, stack)
        result["targets"] = choices
        if not choices:
            return dict(result, reason="no_reachable_deviation_target")
        variants = [(f"{trial_name.lower()}_vertex_{v}", info["strength"], v) for v, info in sorted(choices.items())]
    elif trial_name == "P27":
        targets = np.flatnonzero(np.any(corrections != 0, axis=(0, 2)))
        variants = [(f"p27_vertex_{v}", 0.25, int(v)) for v in targets]
    else:
        variants = [(f"{trial_name.lower()}_{strength:g}", strength, None) for strength in strengths]
    for label, strength, vertex in variants:
        path = directory / f"{label}.osd"
        edit = strength * corrections
        write_rows = writable
        active_names = names
        if vertex is not None:
            others = np.arange(len(verts)) != vertex
            edit[:, others] = 0
            write_rows = {name: rows & ~others for name, rows in writable.items()}
            active_fields = np.any(edit != 0, axis=(1, 2))
            active_names = [name for name, active in zip(names, active_fields) if active]
            edit = edit[active_fields]
            if pinned:
                focus = choices[vertex]["pose"]
                try:
                    edit[:, vertex] = pinned_edit(guards, active_names, focus, pinned, edit[:, vertex])
                except slider_fit.NoSliderDirection:
                    result["attempts"][label] = dict(reason="pinned_target_infeasible", strict_shadow_pass=False)
                    continue
        decoded = slider_fit.serialize(fields, edit, active_names, mapping, cloth["xf"], morph, path)
        error = max(max(np.abs(decoded[n][~write_rows[n]] - fields[n][~write_rows[n]]).max(initial=0),
                        np.abs(decoded[n][freeze, 0] - fields[n][freeze, 0]).max(initial=0))
                    for n in active_names)
        if error > slider_fit.ROUNDTRIP_TOL:
            result["attempts"][label] = dict(reason="protected_roundtrip_drift", error=float(error))
            continue
        new_spikes = {}
        removed_spikes = {}
        max_move = 0.
        pinned_drift = 0.
        for guard, mask in zip(guards, baseline):
            weights = guard["weights"]
            candidate = spike_mask(decoded, weights, verts)
            added = np.flatnonzero(candidate & ~mask)
            removed = np.flatnonzero(mask & ~candidate)
            if len(added):
                new_spikes[guard["pose_key"]] = added.tolist()
            if len(removed):
                removed_spikes[guard["pose_key"]] = removed.tolist()
            move = stack(decoded, weights, verts) - stack(fields, weights, verts)
            max_move = max(max_move, float(np.linalg.norm(move, axis=1).max(initial=0)))
            if guard["pose_key"] in pinned:
                pinned_drift = max(pinned_drift, float(np.max(np.abs(move))))
        details = dict(artifact=path.name, fields=active_names, protected_drift=float(error),
                       peak_pose_move=max_move, new_spikes=new_spikes, removed_spikes=removed_spikes)
        if pinned:
            details["pinned_drift"] = pinned_drift
            if pinned_drift > slider_fit.ROUNDTRIP_TOL or vertex not in removed_spikes.get(focus, []):
                result["attempts"][label] = dict(details, reason="pinned_fit_failed", strict_shadow_pass=False)
                continue
        if vertex is not None and (not removed_spikes or new_spikes):
            result["attempts"][label] = dict(details, reason="spike_screen_failed", strict_shadow_pass=False)
            continue
        sample_issues = sample_regressions(decoded, verts, probe, sample_context) if sample_context else {}
        if clearance_limited:
            details["local_sample_regressions"] = sample_issues
        if vertex is not None and sample_issues:
            result["attempts"][label] = dict(details, reason="local_sample_regression", strict_shadow_pass=False)
            continue
        score = upstream.evaluate(
            SimpleNamespace(ref=body), sg, fields, decoded, guards, state["scoring"],
            metrics, stack, probe.judge_snapshot, candidate_label=label,
            measures_to_score=probe.ws5_native_correction.JUDGE_MEASURES,
        )
        passes = (
            score["candidate_totals"]["spike_verts"] < score["h9b_totals"]["spike_verts"]
            and max_move <= feasibility.MAX_MOVE + slider_fit.ROUNDTRIP_TOL
            and not new_spikes and not any(score["judge_regressions"].values())
            and not any(score["raw_vertex_audit"].values())
            and not score["individual_slider_geometry_regressions"]
            and not sample_issues
        )
        result["attempts"][label] = dict(score, **details, strict_shadow_pass=passes)
    return dict(result, reason="screened_stress_relaxation", fields=names)


def midpoints(guards, fractions=(.5,)):
    """Interleave the two eleven-point linear sweeps for advisory scoring."""
    result = []
    for group in ("BustierXL", "PlusOnBaphomet"):
        sweep = sorted((float(g["pose_key"].split("@")[1]), g["weights"])
                       for g in guards if g["pose_key"].startswith(group + "@"))
        if [t for t, _ in sweep] != [i / 10 for i in range(11)]:
            raise ValueError(f"Unexpected guard schedule for {group}")
        for (t, a), (u, b) in zip(sweep, sweep[1:]):
            for fraction in fractions:
                weights = {k: (1 - fraction) * a.get(k, 0.) + fraction * b.get(k, 0.)
                           for k in dict.fromkeys([*a, *b])}
                result.append(dict(pose_key=f"{group}@{t + fraction * (u - t):g}", weights=weights))
    return result


def combine(state, probe, directory, report, paths):
    """Recheck a disjoint pair of passing P25 and P30 edits, including midpoints."""
    capture, cloth = state["capture"], state["cloth"]
    morph = probe.MorphEngine
    fields, verts = cloth["fields"], cloth["v"]
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    allowed = set(capture["editable"]) - context.tier3_sliders(capture["stress"])
    occupied = np.zeros(len(verts), dtype=bool)
    changes = {}
    sources = []
    result = dict(selected="h9b", accepted=False, attempts={}, sources=sources)
    for trial, path in zip(("P25", "P30"), paths):
        source = json.loads(path.read_bytes())
        if any(source[key] != report[key] for key in ("source_run", "manifest_sha256", "parity")):
            raise ValueError("Repair source disagrees with the verified capture")
        passed = [(key, row) for key, row in source["trials"][trial]["attempts"].items()
                  if row.get("strict_shadow_pass")]
        if len(passed) != 1:
            return dict(result, reason="expected_one_passing_candidate_per_source")
        label, attempt = passed[0]
        artifact = path.parent / attempt["artifact"]
        names = list(morph.read_osd(str(artifact))[1])
        if not set(names) <= allowed:
            raise ValueError("Fixed or Tier 3 field in source")
        decoded = slider_fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, artifact)
        touched = np.zeros(len(verts), dtype=bool)
        for name in names:
            delta = decoded[name].astype(float) - fields[name]
            rows = np.any(delta != 0, axis=1)
            supported = (np.any(fields[name] != 0, axis=1)
                         & np.any(capture["legacy"][name] != state["completed_pre"][name], axis=1))
            if np.any(rows & (locked | ~supported)) or np.any(delta[freeze, 0]):
                raise ValueError("Ineligible source edit")
            if rows.any():
                touched |= rows
                changes.setdefault(name, np.zeros_like(delta))[rows] = delta[rows]
        if not touched.any() or (occupied & touched).any():
            return dict(result, reason="expected_disjoint_edits")
        occupied |= touched
        sources.append(dict(run=source["run"], attempt=label, vertices=np.flatnonzero(touched).tolist(),
                            sha256=cache.digest(artifact)))

    names = sorted(changes)
    edits = np.stack([changes[n] for n in names])
    artifact = directory / "p31.osd"
    decoded = slider_fit.serialize(fields, edits, names, state["block_map"], cloth["xf"], morph, artifact)
    if any(not np.array_equal(decoded[n], fields[n] + changes[n]) for n in names):
        raise ValueError("Combined OSD altered source corrections")
    score_schedules(state, probe, sg, edges, occupied, decoded, names, artifact, result, "p31")
    return dict(result, reason="screened_disjoint_repairs")


def score_schedules(state, probe, sg, edges, occupied, decoded, names, artifact, result, trial,
                    *, quarterpoints=False):
    """Compare a decoded candidate with H9b on the standard and midpoint panels."""
    guards, body = state["capture"]["guards"], state["body"]
    verts, fields = sg.verts, state["cloth"]["fields"]
    morph, metrics = probe.MorphEngine, probe.Metrics
    stack = morph.stack_weighted_deltas
    schedules = [(trial, guards), ("midpoints", midpoints(guards))]
    if quarterpoints:
        schedules.append(("quarterpoints", midpoints(guards, (.25, .75))))
    for label, schedule in schedules:
        score = upstream.evaluate(
            SimpleNamespace(ref=body), sg, fields, decoded, schedule, state["scoring"],
            metrics, stack, probe.judge_snapshot, candidate_label=label,
            measures_to_score=probe.ws5_native_correction.JUDGE_MEASURES,
        )
        new, removed = {}, {}
        peak = 0.
        for guard in schedule:
            poses = [verts + stack(f, guard["weights"], verts) for f in (fields, decoded)]
            old, current = [metrics.compute_spikes(verts, x, eu=edges[0], ev=edges[1])["spike_mask"]
                            for x in poses]
            peak = max(peak, float(np.linalg.norm(poses[1] - poses[0], axis=1).max()))
            for ids, records in ((current & ~old, new), (old & ~current, removed)):
                if ids.any():
                    records[guard["pose_key"]] = np.flatnonzero(ids).tolist()
        # Query fresh nonlinear samples for the union of both supports.
        checks = sample_context_for(state, probe, schedule, occupied)
        issues = sample_regressions(decoded, verts, probe, checks)
        clean = (not any(score["judge_regressions"].values()) and not new and not issues
                 and not any(score["raw_vertex_audit"].values()) and peak <= feasibility.MAX_MOVE
                 and not score["individual_slider_geometry_regressions"])
        if label != trial:
            goal = True
        elif trial in ("p31", "joint_spike"):
            goal = bool(removed)
        else:
            focus = score["poses"][result["focus"]]
            goal = focus[label]["worst_edge_stretch"] < focus["h9b"]["worst_edge_stretch"] - 1e-6
            if trial in ("p41", "p43"):
                goal = goal or bool(removed)
        result["attempts"][label] = dict(score, artifact=artifact.name, fields=names, new_spikes=new,
                                         removed_spikes=removed, peak_pose_move=peak, advisory=label != trial,
                                         local_sample_regressions=issues,
                                         strict_shadow_pass=clean and goal)
