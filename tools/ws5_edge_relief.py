"""P32 cached trial. Shorten the peak edge from its less-displaced endpoint."""
import numpy as np

import ws5_feasibility as feasibility
import ws5_native_context as context
import ws5_slider_fit as fit
import ws5_spike_relax as relax
from ws5_upstream import GEOMETRY


def stretch_bounds(rest, posed, edges, metrics, locked, coupled_lock):
    """Necessary movement from H9b using the reverse triangle inequality."""
    u, v = edges
    rest, posed = rest.astype(float), posed.astype(float)
    original = np.linalg.norm(rest[u] - rest[v], axis=1)
    length = np.linalg.norm(posed[u] - posed[v], axis=1)
    # A long edge can also leave the judge's bad-edge set by meeting its ratio limit.
    allowed = np.maximum(original + 4., metrics.SPIKE_MIN_LEN)
    allowed = np.maximum(allowed, metrics.SPIKE_MIN_RATIO * np.maximum(original, metrics.SPIKE_REST_FLOOR))
    gap = np.maximum(0., length - allowed)
    budget = feasibility.MAX_MOVE + fit.ROUNDTRIP_TOL

    def blocked(mask):
        available = (~mask[u]).astype(int) + (~mask[v]).astype(int)
        return int(np.count_nonzero(gap > available * budget + 1e-6))

    return dict(over_limit=int(np.count_nonzero(gap)),
                beyond_two_free=int(np.count_nonzero(gap > 2 * budget + 1e-6)),
                beyond_uncoupled_locks=blocked(locked), beyond_coupled_locks=blocked(coupled_lock),
                minimum_peak_motion=float(gap.max(initial=0.) / 2))


def peak_edge(rest, posed, edges, metrics):
    """Return the endpoints in order of increasing displacement and the judge growth."""
    u, v = edges
    rest = rest.astype(float)
    posed = posed.astype(float)
    original = np.linalg.norm(rest[u] - rest[v], axis=1)
    length = np.linalg.norm(posed[u] - posed[v], axis=1)
    threshold = np.maximum(metrics.SPIKE_MIN_LEN,
                           metrics.SPIKE_MIN_RATIO * np.maximum(original, metrics.SPIKE_REST_FLOOR))
    growth = np.where(length > threshold, length - original, 0.)
    if growth.max(initial=0.) <= 0:
        return None
    index = np.argmax(growth)
    start, end = sorted((int(u[index]), int(v[index])), key=lambda i: np.linalg.norm(posed[i] - rest[i]))
    return start, end, float(growth[index])


def run(state, probe, directory):
    c, cloth = state["capture"], state["cloth"]
    morph, metrics = probe.MorphEngine, probe.Metrics
    stack = morph.stack_weighted_deltas
    guards = c["guards"]
    keys = [g["pose_key"] for g in guards]
    focus = max(keys, key=lambda k: state["scores"][k]["h9b_disk"]["worst_edge_stretch"])
    result = dict(selected="h9b", accepted=False, focus=focus, attempts={}, backtrack=[])
    if state["scores"][focus]["h9b_disk"]["worst_edge_stretch"] <= 4.:
        return dict(result, reason="within_stretch_limit")
    sg, _, _, _, _, edges, locked, freeze, coupled_lock, *_ = feasibility.pose_context(state, probe)
    verts, fields = sg.verts, cloth["fields"]
    result["movement_bounds"] = {
        guard["pose_key"]: stretch_bounds(verts, verts + stack(fields, guard["weights"], verts),
                                          edges, metrics, locked, coupled_lock)
        for guard in guards
    }
    weights = guards[keys.index(focus)]["weights"]
    posed = verts + stack(fields, weights, verts)
    edge = peak_edge(verts, posed, edges, metrics)
    if edge is None or abs(edge[2] - state["scores"][focus]["h9b_disk"]["worst_edge_stretch"]) > 1e-6:
        raise ValueError("Peak edge disagrees with the verified control")
    start, end, peak = edge
    pre = c["sg"].verts + stack(state["completed_pre"], weights, c["sg"].verts)
    original = np.linalg.norm(verts[start].astype(float) - verts[end])
    result.update(edge=[start, end], peak=peak, rest_length=float(original),
                  pre_stress_growth=float(np.linalg.norm(pre[start].astype(float) - pre[end]) - original))
    if locked[start]:
        return dict(result, reason="protected_endpoint")
    displacement = posed.astype(float) - verts
    axis = displacement[end] - displacement[start]
    if freeze[start]:
        axis[0] = 0.
    if np.linalg.norm(axis) < 1e-8:
        return dict(result, reason="no_editable_direction")
    axis /= np.linalg.norm(axis)
    allowed = set(c["editable"]) - context.tier3_sliders(c["stress"])
    names = sorted(n for n in allowed & fields.keys() & state["block_map"].keys()
                   if fields[n][start].any() and np.any(c["legacy"][n][start] != state["completed_pre"][n][start]))
    pins = [i for i, k in enumerate(keys) if k.startswith("Plus") or k in ("BustierXL@0", "Tier3:BVore")]
    if not names or keys.index(focus) in pins:
        return dict(result, reason="no_unpinned_support")
    matrix = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    try:
        coefficients = fit.witness_direction(matrix, pins, keys.index(focus))
    except fit.NoSliderDirection:
        return dict(result, reason="no_independent_direction")
    active = np.arange(len(verts)) == start
    direction = np.zeros((len(names), len(verts), 3))
    direction[:, start] = coefficients[:, None] * axis
    schedule = guards + relax.midpoints(guards)
    checks = relax.sample_context_for(state, probe, schedule, active)
    baseline = []
    for guard in schedule:
        p = verts + stack(fields, guard["weights"], verts)
        baseline.append((p, metrics.compute_distortion(verts, p, sg.tris, *edges)))

    # Screen each decoded step. Keep the smallest failed step for full diagnostics
    # if no step passes the fast screens.
    for step in (.5, .25, .125, .0625, .03125, .015625):
        artifact = directory / f"p32_{step:g}.osd"
        decoded = fit.serialize(fields, step * direction, names, state["block_map"], cloth["xf"], morph, artifact)
        if any(not np.array_equal(decoded[n][~active], fields[n][~active])
               or (freeze[start] and decoded[n][start, 0] != fields[n][start, 0]) for n in names):
            raise ValueError("Round trip changed a protected coordinate")
        regressions = {}
        pinned_drift = 0.
        for i, (guard, (old, before)) in enumerate(zip(schedule, baseline)):
            key = guard["pose_key"]
            current = verts + stack(decoded, guard["weights"], verts)
            if i in pins or key.startswith("Plus"):
                pinned_drift = max(pinned_drift, float(np.max(np.abs(current - old))))
            after = metrics.compute_distortion(verts, current, sg.tris, *edges)
            worse = [k for k in GEOMETRY if after[k] > before[k] + 1e-6]
            if worse:
                regressions[key] = worse
            if key == focus:
                new_peak = after["worst_edge_stretch"]
        issues = relax.sample_regressions(decoded, verts, probe, checks)
        result["backtrack"].append(dict(step=step, peak=new_peak, geometry=regressions,
                                        sample_regressions=issues, pinned_drift=pinned_drift))
        if not issues and not regressions and pinned_drift <= fit.ROUNDTRIP_TOL and new_peak < peak - 1e-6:
            break
    if pinned_drift > fit.ROUNDTRIP_TOL:
        return dict(result, reason="pinned_pose_drift")
    result["step"] = step
    relax.score_schedules(state, probe, sg, edges, active, decoded, names, artifact, result, "p32")
    return dict(result, reason="screened_peak_edge")
