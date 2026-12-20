"""Per-vertex movement lower bounds and shared-slider geometry screens on H9b disk poses."""
from collections import Counter

import numpy as np

import ws5_feasibility as feasibility
from ws5_slider_fit import eligible_fields, ROUNDTRIP_TOL, RANK_TOL


def travel_floor(vector, threshold, coefficients, movable, freeze):
    """Necessary peak group travel from the projection onto the original direction."""
    length = np.linalg.norm(vector, axis=-1)
    unit = vector / np.maximum(length[..., None], 1e-12)
    yz = np.linalg.norm(unit[..., 1:], axis=-1)
    speed = np.sum(np.abs(coefficients) * movable * np.where(freeze, yz[..., None], 1.), axis=-1)
    gap = np.maximum(length - threshold, 0.)
    return np.divide(gap, speed, out=np.where(gap > 0, np.inf, 0.), where=speed > 0)


def required_motion(dev, edge, rest, incidence, deviation, movable, freeze, metrics):
    """Both Judge branches must clear. Edge and deviation requirements are alternatives."""
    den = np.maximum(rest, metrics.SPIKE_REST_FLOOR)
    normal = np.maximum(metrics.SPIKE_MIN_LEN, metrics.SPIKE_MIN_RATIO * den)
    corner = np.maximum(2.5, 6. * den)
    dev_floor = travel_floor(dev, metrics.SPIKE_DEV_THRESHOLD, deviation, movable, freeze)
    corner_dev = travel_floor(dev, 2.5, deviation, movable, freeze)
    regular_edges = travel_floor(edge, normal, incidence, movable[:, None, :], freeze)
    corner_edges = travel_floor(edge, corner, incidence, movable[:, None, :], freeze)
    k = metrics.SPIKE_MIN_BAD_EDGES
    regular = np.sort(regular_edges, axis=1)[:, -k] if len(rest) >= k else np.zeros(len(dev))
    return np.maximum(np.minimum(dev_floor, regular), np.minimum(corner_dev, corner_edges.max(axis=1)))


def shared_trial(weights, support, deviation, dev, freeze, sizes, nverts):
    """Fit all affected poses together, keeping the movement budget over all guards."""
    shift = np.zeros((len(weights), len(support), 3))
    for axis in range(3):
        coeff = deviation * (~freeze if axis == 0 else 1.)
        denominator = np.sum(coeff ** 2 * support.any(axis=1))
        if denominator < 1e-12:
            continue
        for j in np.flatnonzero(coeff):
            w = weights[:, support[j]]
            if w.shape[1]:
                desired = -dev[:, axis] * coeff[j] / denominator
                delta = np.linalg.lstsq(w, desired, rcond=RANK_TOL)[0]
                shift[:, j, axis] = w @ delta
    squared = np.sum(shift ** 2, axis=2)
    peak = np.sqrt(squared.max())
    rms = np.sqrt((squared @ sizes).max() / nverts)
    scale = min(1., feasibility.MAX_MOVE / max(peak, 1e-12),
                feasibility.MAX_RMS / max(rms, 1e-12))
    return shift * scale


def run(state, probe):
    cloth, capture = state["cloth"], state["capture"]
    guards, fields = capture["guards"], cloth["fields"]
    metrics = probe.Metrics
    keys = [g["pose_key"] for g in guards]
    rest = cloth["v"]
    poses = np.array([(rest.astype(float) + probe.MorphEngine.stack_weighted_deltas(
        fields, g["weights"], rest)).astype(rest.dtype) for g in guards])
    u, v = metrics.unique_edges(cloth["t_active"])
    flags = np.array([metrics.compute_spikes(rest, p, eu=u, ev=v)["spike_mask"] for p in poses])
    for key, mask in zip(keys, flags):
        if mask.sum() != state["scores"][key]["h9b_disk"]["spike_verts"]:
            raise ValueError(f"Spike count mismatch at {key}")
    result = dict(selected="h9b", reason="geometry assessment", occurrences=int(flags.sum()),
                  peak_cap=feasibility.MAX_MOVE, unique=int(flags.any(axis=0).sum()), vertices=[])
    if not flags.any():
        return result
    _, _, _, _, _, _, _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    names = eligible_fields(state, guards)
    weights = np.array([[g["weights"].get(name, 0.) for name in names] for g in guards])
    support = np.column_stack([np.any(fields[name] != 0, axis=1) for name in names])
    labels = np.arange(len(rest))
    for group in groups:
        labels[group] = group[0]
        support[group] = support[group].all(axis=0)
    sizes = np.bincount(labels, minlength=len(rest))
    result.update(eligible_sliders=names, weight_rank=int(np.linalg.matrix_rank(weights)))
    totals = Counter()
    for i in np.flatnonzero(flags.any(axis=0)):
        nbr = np.r_[v[u == i], u[v == i]]
        local = np.r_[i, nbr]
        roots, inverse = np.unique(labels[local], return_inverse=True)
        member = np.eye(len(roots))[inverse]
        incidence = member[1:] - member[0]
        deviation = -incidence.mean(axis=0)
        edges = poses[:, nbr].astype(float) - poses[:, i:i+1].astype(float)
        original = rest[nbr].astype(float) - rest[i].astype(float)
        dev = (original - edges).mean(axis=1)
        hit = flags[:, i]
        row = dict(vertex=int(i), center_locked=bool(locked[i]),
                   unlocked_neighbors=int((~locked[nbr]).sum()), poses=np.array(keys)[hit].tolist())
        for mode, allowed in (("existing", support[roots]), ("expanded", np.ones_like(support[roots]))):
            allowed = allowed & ~locked[roots, None]
            movable = (np.abs(weights) @ allowed.T) > 0
            floors = required_motion(dev, edges, np.linalg.norm(original, axis=1), incidence,
                                     deviation, movable, freeze[roots], metrics)
            blocked = floors > feasibility.MAX_MOVE + ROUNDTRIP_TOL
            shift = shared_trial(weights, allowed, deviation, dev * hit[:, None],
                                 freeze[roots], sizes[roots], len(rest))
            posed = poses[:, local].astype(float) + shift[:, inverse]
            moved_edges = posed[:, 1:] - posed[:, :1]
            lengths = np.linalg.norm(moved_edges, axis=2)
            den = np.maximum(np.linalg.norm(original, axis=1), metrics.SPIKE_REST_FLOOR)
            bad = (lengths > metrics.SPIKE_MIN_LEN) & (lengths > metrics.SPIKE_MIN_RATIO * den)
            corner = (lengths >= 2.5) & (lengths >= 6. * den)
            norm = np.linalg.norm((original - moved_edges).mean(axis=1), axis=1)
            after = ((norm >= metrics.SPIKE_DEV_THRESHOLD) & (bad.sum(axis=1) >= metrics.SPIKE_MIN_BAD_EDGES)
                     | (norm >= 2.5) & corner.any(axis=1))
            if np.any(hit & blocked & ~after):
                raise ValueError(f"Bound contradicted at vertex {i}")
            row[mode] = dict(lower_bounds=[float(x) if np.isfinite(x) else None for x in floors[hit]],
                             blocked=np.array(keys)[hit & blocked].tolist(),
                             cleared=np.array(keys)[hit & ~after].tolist(),
                             new_at_target=np.array(keys)[~hit & after].tolist())
            totals[mode + "_blocked"] += int((hit & blocked).sum())
            totals[mode + "_cleared"] += int((hit & ~after).sum())
            if not after.any():
                totals[mode + "_all_guards"] += 1
        result["vertices"].append(row)
    result["totals"] = dict(totals)
    return result
