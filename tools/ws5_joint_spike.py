"""One connected disk-space spike patch per shape, with exact backtracking checks."""
import numpy as np

import ws5_feasibility as feasibility
import ws5_slider_fit as fit
import ws5_spike_bounds as bounds
import ws5_spike_relax as relax
from ws5_prestress_clearance import new_contact_or_depth


def cluster(mean, eligible, counts, limit=5):
    """Choose the densest recurring neighborhood, growing only through targets."""
    if not eligible:
        return []
    def neighbors(i):
        return set(mean.indices[mean.indptr[i]:mean.indptr[i+1]]) & eligible

    seed = max(eligible, key=lambda i: (len(neighbors(i)), counts[i], -i))
    patch = [seed]
    while len(patch) < limit:
        frontier = set.union(*(neighbors(i) for i in patch)) - set(patch)
        if not frontier:
            break
        patch.append(max(frontier, key=lambda i: (counts[i], -i)))
    return patch


def connected_clearance(mean, targets, remaining):
    cleared = {i for i in targets if not remaining[:, i].any()}
    return any(len(set(mean.getrow(i).indices) & cleared) >= 2 for i in cleared)


def joint_fit(mean, targets, weights, fields, names, locked, freeze, groups, poses, rest, flags):
    # The linear map takes one shared slider correction to each target's deviation.
    operator = -mean[targets].toarray()
    operator[np.arange(len(targets)), targets] += 1.
    labels = np.arange(len(rest))
    for group in groups:
        labels[group] = group[0]
    roots = np.unique(labels[np.any(operator != 0, axis=0) & ~locked])
    members = [np.flatnonzero(labels == root) for root in roots]
    if not members:
        return None
    design = np.column_stack([operator[:, group].sum(axis=1) for group in members])
    available = np.array([[np.any(fields[name][group] != 0, axis=1).all()
                           for name in names] for group in members])
    dev = operator @ (poses.astype(float) - rest)
    desired = -dev * flags[:, targets, None]
    edit = np.zeros((len(names), len(rest), 3))
    for axis in range(3):
        writable = available.copy()
        if axis == 0:
            writable[freeze[roots]] = False
        j, k = np.where(writable)
        if not len(j):
            continue
        a = weights[:, None, k] * design[None, :, j]
        delta = np.linalg.lstsq(a.reshape(-1, len(j)), desired[:, :, axis].ravel(),
                                rcond=fit.RANK_TOL)[0]
        for group, slider, value in zip(j, k, delta):
            edit[slider, members[group], axis] = value
    motion = (weights @ edit.reshape(len(names), -1)).reshape(poses.shape)
    travel = np.linalg.norm(motion, axis=2)
    scale = min(1., feasibility.MAX_MOVE / max(1e-12, travel.max()),
                feasibility.MAX_RMS / max(1e-12, np.sqrt(np.mean(travel ** 2, axis=1)).max()))
    return edit * scale


def run(state, probe, directory):
    guards, cloth = state["capture"]["guards"], state["cloth"]
    fields, verts = cloth["fields"], cloth["v"]
    metrics, morph = probe.Metrics, probe.MorphEngine
    assessment = bounds.run(state, probe)
    result = dict(selected="h9b", backtrack=[], attempts={}, strict_shadow_pass=False)
    eligible = {x["vertex"] for x in assessment["vertices"] if len(x["poses"]) > 1
                and x["existing"]["cleared"] == x["poses"] and not x["existing"]["new_at_target"]}
    if len(eligible) < 3:
        return dict(result, reason="insufficient recurring targets")
    sg, mean, _, _, _, edges, _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    names = assessment["eligible_sliders"]
    weights = np.array([[g["weights"].get(name, 0.) for name in names] for g in guards])

    def geometry(data, schedule):
        poses = np.array([verts + morph.stack_weighted_deltas(data, g["weights"], verts) for g in schedule])
        scores = [metrics.compute_spikes(verts, p, eu=edges[0], ev=edges[1]) for p in poses]
        return poses, np.array([s["spike_mask"] for s in scores])

    before, baseline = geometry(fields, guards)
    targets = cluster(mean, eligible, baseline.sum(axis=0))
    result["targets"] = [int(i) for i in targets]
    if len(targets) < 3:
        return dict(result, reason="no connected cluster")
    edit = joint_fit(mean, targets, weights, fields, names, locked, freeze, groups, before, verts, baseline)
    if edit is None or not edit.any():
        return dict(result, reason="no writable direction")
    active = np.any(edit != 0, axis=(0, 2))
    used = np.any(edit != 0, axis=(1, 2))
    names = [name for name, keep in zip(names, used) if keep]
    edit = edit[used]
    result.update(support=np.flatnonzero(active).tolist(), fields=names)
    order = sorted(range(len(guards)), key=lambda i: -int(baseline[i, targets].sum()))
    # Stop the exact contact check at the first failure for each decoded step.
    samples = {}
    for step in range(7):
        fraction = 2. ** -step
        path = directory / f"joint_{step}.osd"
        decoded = fit.serialize(fields, edit * fraction, names, state["block_map"], cloth["xf"], morph, path)
        error = max(float(np.abs(decoded[n] - (fields[n] + fraction * d)).max())
                    for n, d in zip(names, edit))
        row = dict(fraction=fraction, roundtrip_error=error)
        result["backtrack"].append(row)
        if error > fit.ROUNDTRIP_TOL:
            row["reject"] = "codec drift"
            continue
        after, current = geometry(decoded, guards)
        travel = np.linalg.norm(after - before, axis=2)
        row.update(peak=float(travel.max()), rms=float(np.sqrt(np.mean(travel ** 2, axis=1)).max()),
                   new=int((current & ~baseline).sum()), removed=int((baseline & ~current).sum()),
                   cleared=[int(i) for i in targets if not current[:, i].any()])
        for i in order:
            guard = guards[i]
            if i not in samples:
                samples[i] = relax.sample_context_for(state, probe, [guard], active)
            ids, bary, eps, checks = samples[i]
            key, _, surface, old = checks[0]
            points = np.einsum("ij,ijc->ic", bary, after[i, ids])
            query = metrics.query_signed_distance(points, surface, eps=eps)
            bad = new_contact_or_depth(old["signed_dist"], query["signed_dist"], eps)
            bad |= query["confirmed"] & ~old["confirmed"]
            if bad.any():
                row.update(contact_pose=key, failed_samples=int(bad.sum()))
                break
        growth = []
        for p in after:
            length = np.linalg.norm(p[edges[0]].astype(float) - p[edges[1]], axis=1)
            rest = np.linalg.norm(verts[edges[0]].astype(float) - verts[edges[1]], axis=1)
            bad = length > np.maximum(metrics.SPIKE_MIN_LEN, metrics.SPIKE_MIN_RATIO *
                                      np.maximum(rest, metrics.SPIKE_REST_FLOOR))
            growth.append(float((length - rest)[bad].max(initial=0.)))
        row.update(worst_edge_stretch=max(growth), over_4=sum(g > 4 for g in growth))
        if ("contact_pose" in row or row["new"] or row["peak"] > feasibility.MAX_MOVE
                or row["rms"] > feasibility.MAX_RMS or not connected_clearance(mean, targets, current)):
            continue
        relax.score_schedules(state, probe, sg, edges, active, decoded, names, path, result,
                              "joint_spike")
        if all(a["strict_shadow_pass"] for a in result["attempts"].values()):
            return dict(result, reason="joint cluster passed", strict_shadow_pass=True)
    return dict(result, reason="joint cluster rejected")
