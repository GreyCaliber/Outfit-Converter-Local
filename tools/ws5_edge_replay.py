"""Cached first Winter residual experiments on the peak edge."""
import inspect
import json
import sys
from unittest.mock import patch

import numpy as np

import ws5_edge_relief as relief
import ws5_feasibility as feasibility
import ws5_native_context as context
import ws5_replay_cache as cache
import ws5_slider_fit as fit
import ws5_spike_relax as relax
import ws5_upstream as upstream
from ws5_stress_trace import StressTrace


def trace_push_steps(pushout, snapshots, args, options, *, split_smoothing=False, contain=None):
    """Observe live push arrays at the second Winter residual's phase boundaries."""
    if sys.gettrace() is not None:
        raise ValueError("Push tracing requires the current thread's Python trace hook")
    lines, start = inspect.getsourcelines(pushout)
    statements = {
        "iter_push = np.zeros_like(armor_verts)": ("iteration_entry", True, "total_push"),
        "if np.max(np.abs(iter_push)) < 1e-4:": ("after_contacts", True, "total_push"),
        "curr_armor = morphed_armor + total_push": ("after_smoothing_and_restores", True, "total_push"),
        "if smooth_outliers and topo is not None and topo.get(\"adj_norm\") is not None and np.any(adjusted_mask):":
            ("before_final_outlier_pass", False, "total_push"),
        "feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)":
            ("before_feather", False, "total_push"),
        "total_push = sync_seam_push(rigidify_push(total_push, topo, binding=binding), topo)":
            ("before_final_coupling", False, "total_push"),
    }
    if split_smoothing:
        statements.update({
            "p_dirs = normalize_rows(pinned)": ("after_smoothing", True, "smoothed"),
            "total_push = sync_seam_push(rigidify_push(smoothed, topo, binding=binding), topo)":
                ("after_contact_restores", True, "smoothed"),
        })
    events = {start + i: statements[line.strip()] for i, line in enumerate(lines) if line.strip() in statements}
    if len(events) != len(statements):
        raise ValueError("Push phase boundaries differ from the audited source")

    def observe(frame, event, value):
        if event == "line" and frame.f_lineno in events:
            label, per_iteration, array = events[frame.f_lineno]
            if per_iteration:
                label = f"{frame.f_locals['it'] + 1}/{label}"
            values = frame.f_locals[array]
            if contain is not None and label.endswith("/after_smoothing"):
                iteration = label.split("/", 1)[0]
                contain(iteration, frame.f_locals["total_push"], values)
            snapshots[label] = values.copy()
        return observe

    def dispatch(frame, event, value):
        return observe if frame.f_code is pushout.__func__.__code__ else None

    sys.settrace(dispatch)
    try:
        result = pushout(*args, **options)
    finally:
        sys.settrace(None)
    snapshots["returned_push"] = result[0].copy()
    return result


def keep_control_smoothing(iteration, incoming, smoothed, control, outside):
    """Apply the H9b smoothing increment outside the intervention neighborhood."""
    before = control[f"{iteration}/after_contacts"][outside].astype(float)
    after = control[f"{iteration}/after_smoothing"][outside].astype(float)
    smoothed[outside] = incoming[outside].astype(float) + (after - before)


def attenuate(push, posed, start, end, freeze_x):
    """Halve only the opening component of the relative push, at the moving end."""
    axis = posed[end].astype(float) - posed[start]
    if freeze_x:
        axis[0] = 0.
    length = np.linalg.norm(axis)
    if length < 1e-8:
        return push
    axis /= length
    opening = (push[end].astype(float) - push[start]) @ axis
    if opening <= 0:
        return push
    adjusted = push.copy()
    adjusted[end] -= .5 * opening * axis
    return adjusted


def share_opening(push, correction, start, end, neighbors, freeze):
    """Spread P33's total change in proportion to each vertex's opening motion."""
    magnitude = np.linalg.norm(correction)
    if magnitude < 1e-8:
        return push, {}
    axis = -correction.astype(float) / magnitude
    ids = np.unique(np.append(neighbors, end))
    if axis[0] != 0:
        ids = ids[~freeze[ids]]
    opening = np.maximum(0., (push[ids].astype(float) - push[start]) @ axis)
    if opening.sum() == 0:
        return push, {}
    shares = opening / opening.sum()
    adjusted = push.copy()
    adjusted[ids] += shares[:, None] * correction
    return adjusted, {int(i): float(w) for i, w in zip(ids, shares) if w > 0}


def trace_replay(state, probe, focus, start, end, freeze_x, *, intervene,
                 patch_support=None, phases=None, vectors=None, push_steps=None, split_smoothing=False,
                 smoothing_control=None, edges=None):
    c = state["capture"]
    converter = probe.Converter
    stack = probe.MorphEngine.stack_weighted_deltas
    editable = set(c["editable"])
    edge = [start, end]
    pushes = []
    observed = False
    calls = {}

    def complete_stack(fields, weights, verts):
        completed = dict(state["completed_pre"])
        completed.update({name: fields[name] for name in editable})
        return stack(completed, weights, verts)

    def rounds(engine, *args):
        original = engine.calibrate_stacked_stress_pose

        def calibrate(*pose_args, **kwargs):
            nonlocal observed
            if observed or pose_args[6] != "WinterOnBustier":
                return original(*pose_args, **kwargs)
            observed = True
            pushout = engine._compute_pushout_vector

            def residual(*push_args, **options):
                vector, count = pushout(*push_args, **options)
                if options.get("num_iters") != 4 or not options.get("smooth_outliers"):
                    return vector, count
                before = vector[edge].tolist()
                details = {}
                if intervene and not pushes:
                    posed = push_args[6]
                    adjusted = attenuate(vector, posed, start, end, freeze_x)
                    if patch_support is not None:
                        change = adjusted[end] - vector[end]
                        adjusted, shares = share_opening(vector, change, start, end, *patch_support)
                        ids = list(shares)
                        surface = probe.Metrics.prepare_body_surface(push_args[5][0], c["ref"].base_tri_arr)
                        clearance = []
                        for step in (vector, adjusted):
                            points = posed[ids] + step[ids]
                            distance = probe.Metrics.query_signed_distance(points, surface)["signed_dist"]
                            clearance.append(distance.tolist())
                        details.update(shares=shares, vertices=ids, control_clearance=clearance[0],
                                       trial_clearance=clearance[1])
                    vector = adjusted
                pushes.append(dict(before=before, after=vector[edge].tolist(), **details))
                return vector, count

            with patch.object(engine, "_compute_pushout_vector", residual):
                return original(*pose_args, **kwargs)

        def trace_calibration(*pose_args, **kwargs):
            name, fields = pose_args[6], pose_args[5]
            calls[name] = calls.get(name, 0) + 1
            prefix = f"{name}/{calls[name]}"
            pushout = engine._compute_pushout_vector
            bridge = engine.solve_cleavage_bridge
            limit = engine._limit_pose_spikes
            front = engine._front_chest_mask
            residual_count = 0
            in_push = False
            split_first_winter = vectors is not None and prefix == "WinterOnBustier/1"

            def snapshot(stage):
                verts = pose_args[0]
                phases[f"{prefix}/{stage}"] = verts + complete_stack(fields, focus["weights"], verts)

            def trace_push(*args, **options):
                nonlocal residual_count, in_push
                residual = options.get("num_iters") == 4 and options.get("smooth_outliers")
                if residual:
                    residual_count += 1
                    snapshot(f"residual_{residual_count}_input")
                in_push = True
                try:
                    if push_steps is not None and split_first_winter and residual and residual_count == 2:
                        contain = None
                        if smoothing_control is not None:
                            ring = seed_ring(len(pose_args[0]), edges, pushes[0]["vertices"])

                            def contain(iteration, incoming, smoothed):
                                keep_control_smoothing(iteration, incoming, smoothed, smoothing_control, ~ring)

                        result = trace_push_steps(pushout, push_steps, args, options,
                                                  split_smoothing=split_smoothing, contain=contain)
                    else:
                        result = pushout(*args, **options)
                finally:
                    in_push = False
                if split_first_winter and residual and residual_count == 2:
                    vectors["second_residual"] = result[0].copy()
                return result

            def trace_midline(*args, **options):
                if (split_first_winter and residual_count and not in_push
                        and f"{prefix}/before_midline" not in phases):
                    snapshot("before_midline")
                return front(*args, **options)

            def trace_bridge(*args, **options):
                if f"{prefix}/before_bridge" not in phases:
                    snapshot("before_bridge")
                return bridge(*args, **options)

            def trace_spikes(*args, **options):
                snapshot("before_spike_limit")
                result = limit(*args, **options)
                snapshot("after_spike_limit")
                return result

            snapshot("entry")
            with patch.object(engine, "_compute_pushout_vector", trace_push), \
                 patch.object(engine, "_front_chest_mask", trace_midline), \
                 patch.object(engine, "solve_cleavage_bridge", trace_bridge), \
                 patch.object(engine, "_limit_pose_spikes", trace_spikes):
                result = calibrate(*pose_args, **kwargs)
            snapshot("exit")
            return result

        observer = calibrate if phases is None else trace_calibration
        with patch.object(engine, "calibrate_stacked_stress_pose", observer):
            return converter.run_stress_rounds(engine, *args)

    trace = StressTrace(converter, complete_stack, lambda _: [focus])
    with trace.installed():
        out = upstream.replay(converter, c["engine"], c["pre_sg"], c["fields"],
                              editable, c["stress"], rounds=rounds)
    if not pushes:
        raise ValueError("Missing first Winter residual")
    stages = trace.consume(c["pre_sg"], c["fields"], out)
    if phases is not None:
        for label, positions in stages:
            if label.startswith("pose_stretch/") or label == "pre_stress":
                phases[label] = positions[focus["pose_key"]]
    rest = c["pre_sg"].verts[edge].astype(float)
    original_length = np.linalg.norm(rest[1] - rest[0])
    history = []
    for label, positions in stages:
        points = positions[focus["pose_key"]][edge].astype(float)
        growth = np.linalg.norm(points[1] - points[0]) - original_length
        history.append(dict(stage=label, growth=float(growth)))
    return out, dict(stages=history, winter_pushes=pushes)


def seed_ring(count, edges, seeds):
    """Mark intervention vertices and their immediate neighbors."""
    u, v = edges
    ring = np.zeros(count, dtype=bool)
    ring[seeds] = True
    ring[np.r_[v[ring[u]], u[ring[v]]]] = True
    return ring


def compare_phases(control, trial, edges, seeds):
    """Measure paired focus-pose displacement and the change since call entry."""
    example = next(iter(control.values()), next(iter(trial.values()), ()))
    if not len(example):
        return dict(phases={}, control_only=[], trial_only=[], movement_threshold=1e-4)
    ring = seed_ring(len(example), edges, seeds)
    rows = {}
    for name, before in control.items():
        if name not in trial:
            continue
        delta = trial[name].astype(float) - before
        distance = np.linalg.norm(delta, axis=1)
        moved = distance > 1e-4
        row = dict(vertices=int(moved.sum()), outside_seed_ring=int((moved & ~ring).sum()),
                   peak=float(distance.max()), norm=float(np.linalg.norm(distance)))
        entry = name.rsplit("/", 1)[0] + "/entry"
        if entry in trial and entry in control:
            increment = delta - (trial[entry].astype(float) - control[entry])
            row["incremental_vertices"] = int(np.count_nonzero(np.linalg.norm(increment, axis=1) > 1e-4))
            row["incremental_norm"] = float(np.linalg.norm(increment))
        rows[name] = row
    return dict(phases=rows, control_only=sorted(control.keys() - trial.keys()),
                trial_only=sorted(trial.keys() - control.keys()), movement_threshold=1e-4)


def first_winter_changes(control, trial, control_vectors, trial_vectors, edges, seeds):
    prefix = "WinterOnBustier/1/"
    first = prefix + "residual_2_input"
    middle = prefix + "before_midline"
    bridge = prefix + "before_bridge"
    for snapshots in (control, trial):
        if any(stage not in snapshots for stage in (first, middle, bridge)):
            raise ValueError("First Winter trace reached different redistribution boundaries")
    before = {name: np.zeros_like(control[first]) for name in ("redistribution", "midline")}
    after = {
        "redistribution": (trial[middle].astype(float) - trial[first]) - (control[middle].astype(float) - control[first]),
        "midline": (trial[bridge].astype(float) - trial[middle]) - (control[bridge].astype(float) - control[middle]),
    }
    for name in control_vectors.keys() & trial_vectors.keys():
        before[name] = control_vectors[name]
        after[name] = trial_vectors[name]
    return compare_phases(before, after, edges, seeds)["phases"]


def smoothing_increments(control, trial, edges, seeds):
    """Remove the paired difference inherited from the preceding phase."""
    steps = ("after_contacts", "after_smoothing", "after_contact_restores", "after_smoothing_and_restores")
    increments = [{}, {}]
    for source, target in zip((control, trial), increments):
        for i in range(1, 5):
            for previous, current in zip(steps, steps[1:]):
                before, after = f"{i}/{previous}", f"{i}/{current}"
                if before in source and after in source:
                    target[after] = source[after].astype(float) - source[before]
    return compare_phases(*increments, edges, seeds)


def pin_replayed_edits(edits, names, guards, focus):
    """Find the closest edits on existing nonzero support under the pose pins."""
    pins = [g for g in guards if g["pose_key"].startswith("Plus")
            or g["pose_key"] in ("BustierXL@0", "Tier3:BVore")]
    if any(g["pose_key"] == focus["pose_key"] for g in pins):
        raise ValueError("Peak pose is pinned")
    weights = np.array([[g["weights"].get(name, 0.) for name in names] for g in [focus, *pins]])
    projected = np.zeros_like(edits)
    dropped = []
    for vertex in np.flatnonzero(np.any(edits != 0, axis=(0, 2))):
        rows = np.any(edits[:, vertex] != 0, axis=1)
        matrix, original = weights[:, rows], edits[rows, vertex]
        wanted = np.zeros((len(weights), 3))
        wanted[0] = matrix[0] @ original
        increment = np.linalg.lstsq(matrix, wanted - matrix @ original, rcond=fit.RANK_TOL)[0]
        adjusted = original + increment
        if np.max(np.abs(matrix @ adjusted - wanted)) > 1e-7:
            dropped.append(int(vertex))
        else:
            projected[rows, vertex] = adjusted
    return projected, pins, dropped


def backtrack_pinned(state, probe, directory, report, path):
    """Find a smaller serialized step along the P40 correction."""
    source = json.loads(path.read_bytes())
    if any(source[k] != report[k] for k in ("source_run", "manifest_sha256", "parity")):
        raise ValueError("P40 source disagrees with the verified capture")
    trial = source["trials"]["P40"]
    result = dict(selected="h9b", accepted=False, attempts={}, source=source["run"], focus=trial["focus"])
    if "p40" not in trial["attempts"]:
        return dict(result, reason="no_source_candidate")
    c, cloth = state["capture"], state["cloth"]
    morph, metrics = probe.MorphEngine, probe.Metrics
    attempt = trial["attempts"]["p40"]
    names = attempt["fields"]
    artifact = path.parent / attempt["artifact"]
    result["source_osd_sha256"] = cache.digest(artifact)
    fields, verts = cloth["fields"], cloth["v"]
    allowed = set(c["editable"]) - context.tier3_sliders(c["stress"])
    if not set(names) <= allowed:
        raise ValueError("Fixed or Tier 3 field in source")
    decoded = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, artifact)
    edits = np.stack([decoded[n].astype(float) - fields[n] for n in names])
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    if np.any(edits[:, locked]) or np.any(edits[:, freeze, 0]):
        raise ValueError("Protected geometry in P40 edit")
    for name, delta in zip(names, edits):
        support = np.any(fields[name] != 0, axis=1)
        if np.any(delta[~support]):
            raise ValueError("P40 edit created a new sparse row")
    active = np.any(edits != 0, axis=(0, 2))
    schedule = c["guards"] + relax.midpoints(c["guards"])
    pinned = set(trial["pinned_poses"])
    stack = morph.stack_weighted_deltas

    def measure(posed):
        score = metrics.compute_distortion(verts, posed, sg.tris, *edges)
        spikes = metrics.compute_spikes(verts, posed, eu=edges[0], ev=edges[1])["spike_mask"]
        return score, spikes

    base = [(verts + stack(fields, g["weights"], verts)) for g in schedule]
    baseline = [measure(posed) for posed in base]
    result.update(backtrack={}, eligible_strengths=[])
    focus_index = next(i for i, g in enumerate(schedule) if g["pose_key"] == result["focus"])
    focus_baseline = baseline[focus_index][0]["worst_edge_stretch"]
    shortlist = []
    for step in (.75, .5, .25, .125, .0625, .03125, .015625):
        file = directory / f"p41_{step:g}.osd"
        candidate = fit.serialize(fields, step * edits, names, state["block_map"], cloth["xf"], morph, file)
        for name, delta in zip(names, edits):
            if np.any(candidate[name][delta == 0.] != fields[name][delta == 0.]):
                raise ValueError("Round trip altered a coordinate outside the P40 correction")
        regressions, removed, new = {}, {}, {}
        focus_peak = None
        pin_drift = 0.
        for i, (guard, (old, old_spikes)) in enumerate(zip(schedule, baseline)):
            key, weights = guard["pose_key"], guard["weights"]
            posed = verts + stack(candidate, weights, verts)
            score, mask = measure(posed)
            if key in pinned or key.startswith("Plus"):
                drift = stack(candidate, weights, verts) - stack(fields, weights, verts)
                pin_drift = max(pin_drift, float(np.max(np.abs(drift))))
            if i == focus_index:
                focus_peak = score["worst_edge_stretch"]
            worse = {m: score[m] - old[m] for m in upstream.GEOMETRY if score[m] > old[m] + 1e-6}
            if worse:
                regressions[key] = worse
            if np.any(mask & ~old_spikes):
                new[key] = np.flatnonzero(mask & ~old_spikes).tolist()
            if np.any(old_spikes & ~mask):
                removed[key] = np.flatnonzero(old_spikes & ~mask).tolist()
        improves = focus_peak < focus_baseline - 1e-6 or any(g["pose_key"] in removed for g in c["guards"])
        result["backtrack"][str(step)] = dict(artifact=file.name, pinned_drift=pin_drift,
                                              focus_peak=focus_peak, geometry=regressions,
                                              new_spikes=new, removed_spikes=removed)
        if improves and not regressions and not new and pin_drift <= fit.ROUNDTRIP_TOL:
            result["eligible_strengths"].append(step)
            shortlist.append((step, file, candidate))
    for step, file, candidate in shortlist:
        scores = dict(focus=result["focus"], attempts={})
        relax.score_schedules(state, probe, sg, edges, active, candidate, names, file, scores, "p41")
        result["attempts"][str(step)] = scores["attempts"]
        if all(a["strict_shadow_pass"] for a in scores["attempts"].values()):
            result.update(relative_pass=True, tested_strength=step)
            break
    return dict(result, reason="screened_pinned_backtrack")


def redistribute_excluded(edits, weights, excluded):
    """Recover the pose motion with the least added change on remaining rows."""
    output = edits.copy()
    output[excluded] = 0.
    for vertex in np.flatnonzero(np.any(edits[excluded] != 0., axis=(0, 2))):
        supported = ~excluded & np.any(edits[:, vertex] != 0., axis=1)
        matrix = weights[:, supported]
        missing = weights[:, excluded] @ edits[excluded, vertex]
        increment = np.linalg.lstsq(matrix, missing, rcond=fit.RANK_TOL)[0]
        if np.max(np.abs(matrix @ increment - missing)) > 1e-6:
            raise fit.NoSliderDirection(f"Pose motion cannot be preserved at vertex {vertex}")
        output[supported, vertex] += increment
    return output


def refit_slider_regressions(state, probe, directory, report, path):
    """Refit the P41 quarter step with individually regressing sliders fixed."""
    source = json.loads(path.read_bytes())
    if any(source[k] != report[k] for k in ("source_run", "manifest_sha256", "parity")):
        raise ValueError("P41 source disagrees with the verified capture")
    trial = source["trials"]["P41"]
    result = dict(selected="h9b", accepted=False, source=source["run"], focus=trial["focus"], attempts={})
    attempt = trial["attempts"].get("0.25", {}).get("p41")
    if not attempt or not attempt["individual_slider_geometry_regressions"]:
        return dict(result, reason="no_slider_regression_source")
    c, cloth = state["capture"], state["cloth"]
    morph, fields, verts = probe.MorphEngine, cloth["fields"], cloth["v"]
    names = attempt["fields"]
    if not set(names) <= set(c["editable"]) - context.tier3_sliders(c["stress"]):
        raise ValueError("Fixed or Tier 3 field in source")
    artifact = path.parent / attempt["artifact"]
    result["source_osd_sha256"] = cache.digest(artifact)
    previous = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, artifact)
    edits = np.stack([previous[n].astype(float) - fields[n] for n in names])
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    if np.any(edits[:, locked]) or np.any(edits[:, freeze, 0]):
        raise ValueError("Protected geometry in source")
    for name, delta in zip(names, edits):
        if np.any(delta[~np.any(fields[name] != 0, axis=1)]):
            raise ValueError("Source created a sparse row")
    excluded = np.array([n in attempt["individual_slider_geometry_regressions"] for n in names])
    result["excluded_fields"] = [n for n, fixed in zip(names, excluded) if fixed]
    guards = c["guards"]
    weights = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    try:
        projected = redistribute_excluded(edits, weights, excluded)
    except fit.NoSliderDirection as error:
        return dict(result, reason="refit_infeasible", detail=str(error))
    kept = [n for n, fixed in zip(names, excluded) if not fixed]
    file = directory / "p42.osd"
    candidate = fit.serialize(fields, projected[~excluded], kept, state["block_map"], cloth["xf"], morph, file)
    for name, delta in zip(kept, projected[~excluded]):
        if np.any(candidate[name][delta == 0.] != fields[name][delta == 0.]):
            raise ValueError("Round trip altered an unedited coordinate")
    stack = morph.stack_weighted_deltas
    drift = {}
    for g in guards + relax.midpoints(guards):
        w = g["weights"]
        drift[g["pose_key"]] = float(np.max(np.abs(stack(candidate, w, verts) - stack(previous, w, verts))))
    result["source_pose_drift"] = drift
    if max(drift.values()) > fit.ROUNDTRIP_TOL:
        return dict(result, reason="source_pose_drift")
    active = np.any(projected != 0, axis=(0, 2))
    relax.score_schedules(state, probe, sg, edges, active, candidate, kept, file, result, "p42")
    return dict(result, reason="screened_slider_refit")


def run(state, probe, directory, *, trial_name="P33"):
    c, cloth = state["capture"], state["cloth"]
    morph, metrics = probe.MorphEngine, probe.Metrics
    fields, verts = cloth["fields"], cloth["v"]
    focus = max(c["guards"], key=lambda g: state["scores"][g["pose_key"]]["h9b_disk"]["worst_edge_stretch"])
    key = focus["pose_key"]
    result = dict(selected="h9b", accepted=False, focus=key, attempts={})
    peak = state["scores"][key]["h9b_disk"]["worst_edge_stretch"]
    if peak <= 4.:
        return dict(result, reason="within_stretch_limit")
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    posed = verts + morph.stack_weighted_deltas(fields, focus["weights"], verts)
    edge = relief.peak_edge(verts, posed, edges, metrics)
    if edge is None or abs(edge[2] - peak) > 1e-6:
        raise ValueError("Peak edge disagrees with control")
    start, end, _ = edge
    result.update(edge=[start, end], peak=peak)
    args = (state, probe, focus, start, end, freeze[end])
    tracing = trial_name in ("P35", "P36", "P37", "P38", "P39", "P40")
    control_phases, trial_phases = ({}, {}) if tracing else (None, None)
    control_vectors, trial_vectors = ({}, {}) if trial_name in ("P36", "P37", "P38", "P39", "P40") else (None, None)
    control_steps, trial_steps = ({}, {}) if trial_name in ("P37", "P38", "P39", "P40") else (None, None)
    split_smoothing = trial_name in ("P38", "P39", "P40")
    control, result["control"] = trace_replay(*args, intervene=False, phases=control_phases,
                                              vectors=control_vectors, push_steps=control_steps,
                                              split_smoothing=split_smoothing)
    upstream.require_parity(control, c["legacy"])
    if any(control[n].tobytes() != c["legacy"][n].tobytes() for n in control):
        raise ValueError("Traced control byte mismatch")
    if locked[end]:
        return dict(result, reason="protected_endpoint")
    patch_support = None
    if trial_name != "P33":
        u, v = edges
        neighbors = np.concatenate((v[u == end], u[v == end]))
        patch_support = (neighbors[~locked[neighbors]], freeze)
    trial, result["trial"] = trace_replay(*args, intervene=True, patch_support=patch_support,
                                         phases=trial_phases, vectors=trial_vectors, push_steps=trial_steps,
                                         split_smoothing=split_smoothing, edges=edges,
                                         smoothing_control=control_steps if trial_name in ("P39", "P40") else None)
    if patch_support is not None:
        push = result["trial"]["winter_pushes"][0]
        if tracing:
            result["propagation"] = compare_phases(control_phases, trial_phases, edges, push["vertices"])
        if control_vectors is not None:
            result["first_winter"] = first_winter_changes(
                control_phases, trial_phases, control_vectors, trial_vectors, edges, push["vertices"],
            )
        if control_steps is not None:
            result["second_push_steps"] = compare_phases(control_steps, trial_steps, edges, push["vertices"])
        if split_smoothing:
            result["smoothing_increments"] = smoothing_increments(control_steps, trial_steps, edges, push["vertices"])
        if len(push["shares"]) < 2:
            return dict(result, reason="no_shared_opening")
        eps = float(state["scoring"].get("eps", metrics.DEFAULT_VISIBILITY_EPS))
        if np.any(np.asarray(push["trial_clearance"]) < np.minimum(push["control_clearance"], eps) - 1e-5):
            return dict(result, reason="worse_first_push_clearance")
    blocked = context.tier3_sliders(c["stress"])
    candidate, changes = context.materialize(
        trial, c["fields"], c["legacy"], fields, set(c["editable"]), blocked, cloth["xf"], morph,
        retained_authored=state["retained_authored"],
    )
    result.update(changes)
    names = changes["changed_sliders"]
    if not names:
        return dict(result, reason="no_serialized_change")
    edits = np.stack([candidate[n].astype(float) - fields[n] for n in names])
    active = np.any(edits != 0, axis=(0, 2))
    result["affected_vertices"] = int(active.sum())
    result["locked_changes"] = np.flatnonzero(active & locked).tolist()
    result["frozen_x_changes"] = np.flatnonzero(np.any(edits[:, :, 0] != 0, axis=0) & freeze).tolist()
    # The replay can propagate the intervention through subsequent engine calls.
    # Keep protected rows, frozen X and sparse support exactly as written by H9b.
    edits[:, locked] = 0.
    edits[:, freeze, 0] = 0.
    for i, name in enumerate(names):
        edits[i, ~np.any(fields[name] != 0, axis=1)] = 0.
    pins = []
    if trial_name == "P40":
        edits, pins, dropped = pin_replayed_edits(edits, names, c["guards"], focus)
        result.update(pinned_poses=[g["pose_key"] for g in pins], dropped_vertices=dropped)
    active = np.any(edits != 0, axis=(0, 2))
    result["editable_vertices"] = int(active.sum())
    if not active.any():
        return dict(result, reason="no_editable_effect")
    label = trial_name.lower()
    artifact = directory / f"{label}.osd"
    decoded = fit.serialize(fields, edits, names, state["block_map"], cloth["xf"], morph, artifact)
    if pins:
        errors = {}
        for name, delta in zip(names, edits):
            if np.any(decoded[name][delta == 0.] != fields[name][delta == 0.]):
                raise ValueError("Round trip altered a coordinate outside the fitted correction")
            error = decoded[name].astype(float) - (fields[name] + delta)
            errors[name] = float(np.max(np.abs(error)))
        result["roundtrip_error"] = max(errors.values())
        if result["roundtrip_error"] > fit.ROUNDTRIP_TOL:
            return dict(result, reason="roundtrip_error")
    elif any(not np.array_equal(decoded[n], fields[n] + delta) for n, delta in zip(names, edits)):
        raise ValueError("Round trip altered replay edits")
    if pins:
        stack = morph.stack_weighted_deltas
        drift = {}
        for g in pins + [g for g in relax.midpoints(c["guards"]) if g["pose_key"].startswith("Plus")]:
            w = g["weights"]
            drift[g["pose_key"]] = float(np.max(np.abs(stack(decoded, w, verts) - stack(fields, w, verts))))
        result["pinned_drift"] = drift
        if max(drift.values()) > fit.ROUNDTRIP_TOL:
            return dict(result, reason="pinned_pose_drift")
    evaluated = verts + morph.stack_weighted_deltas(decoded, focus["weights"], verts)
    result["serialized_growth"] = float(np.linalg.norm(evaluated[end].astype(float) - evaluated[start])
                                        - np.linalg.norm(verts[end].astype(float) - verts[start]))
    relax.score_schedules(state, probe, sg, edges, active, decoded, names, artifact, result, label)
    return dict(result, reason="screened_first_winter_push")
