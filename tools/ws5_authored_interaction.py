"""Read-only P17a assay of joint authored-field effects on pre-stress spikes."""
from itertools import combinations

import numpy as np


POSES = ("BustierXL@1", "WinterOnBustierExact@1", "PlusOnBaphomet@1", "PlusOnBaphometExact@1")


def measure_pair(baseline, single_a, single_b, pair):
    removed = baseline & ~pair
    return dict(removed=int(removed.sum()), introduced=int((pair & ~baseline).sum()),
                joint_only=int((removed & single_a & single_b).sum()),
                retained_despite_singles=int((baseline & pair & (~single_a | ~single_b)).sum()))


def run(state, probe):
    capture, cloth = state["capture"], state["cloth"]
    authored = {name for name, record in capture["trace"]["sliders"].items()
                if record.get("authored_input") is not None}
    fields = state["completed_pre"]
    rest, output_rest, tris = capture["sg"].verts, cloth["v"], cloth["t_active"]
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    edges = metrics.unique_edges(tris)
    locked = ~capture["pre_sg"].binding["can_push"]
    results = {}
    unique_spikes = set()

    def spike_mask(posed):
        return metrics.compute_spikes(output_rest, posed, eu=edges[0], ev=edges[1])["spike_mask"]

    for guard in capture["guards"]:
        key = guard["pose_key"]
        if key not in POSES:
            continue
        weights = guard["weights"]
        displacement = stack(fields, weights, rest).astype(float)
        base = rest.astype(float) + displacement
        spikes = spike_mask(base.astype(output_rest.dtype))
        if spikes.sum() != state["scores"][key]["pre_stress"]["spike_verts"]:
            raise ValueError(f"Pre-stress spike parity failed at {key}")
        unique_spikes.update(np.flatnonzero(spikes).tolist())
        names = sorted(authored & fields.keys() & capture["editable"])
        contributions = {name: (float(weights[name]) * fields[name]).astype(float) for name in names
                         if weights.get(name, 0.) != 0. and np.any(fields[name])}
        singles = {name: spike_mask((base - value).astype(output_rest.dtype))
                   for name, value in contributions.items()}
        single_rows = {name: dict(weight=float(weights[name]),
                                  removed=int((spikes & ~mask).sum()), introduced=int((mask & ~spikes).sum()))
                       for name, mask in singles.items()}
        pairs = []
        for a, b in combinations(contributions, 2):
            result = spike_mask((base - contributions[a] - contributions[b]).astype(output_rest.dtype))
            pairs.append(dict(sliders=[a, b], **measure_pair(spikes, singles[a], singles[b], result)))
        pairs.sort(key=lambda row: (row["introduced"] - row["removed"], -row["joint_only"], row["sliders"]))
        results[key] = dict(spikes=int(spikes.sum()), spike_ids=np.flatnonzero(spikes).tolist(),
                            cannot_push_spikes=int((spikes & locked).sum()), singles=single_rows, pairs=pairs)
    if set(results) != set(POSES):
        raise ValueError("Expected four full-weight authored-field anchors")
    return dict(selected="h9b", reason="authored_interaction_diagnostic", poses=results,
                distinct_spike_vertices=len(unique_spikes))
