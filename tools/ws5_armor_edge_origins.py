"""Trace protected over-limit armor edges through the archived conversion."""
from collections import Counter
import json
from pathlib import Path

import numpy as np

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
from ws5_rim_unlock import _collect_lock_layers


def trace(probe, folder):
    identity, data = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(data, probe)
    capture, cloth = state["capture"], state["cloth"]
    sg, _, samples, surface, _, (u, v), _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    _, _, reasons, other, _ = _collect_lock_layers(state, probe, sg, samples, surface)
    labels = np.arange(len(sg.verts))
    for group in groups:
        labels[group] = group[0]
    stationary = (locked[u] & locked[v]) | (labels[u] == labels[v])
    frozen_x = (locked[u] | freeze[u]) & (locked[v] | freeze[v])
    rest = sg.verts.astype(float)
    base = rest[u] - rest[v]
    length = np.linalg.norm(base, axis=-1)
    limit = np.maximum(length + 4., np.maximum(4., 3. * np.maximum(length, .25)))
    records = capture["trace"]["sliders"]
    fixed = state["fixed_context"]
    authored = {s: r["authored_input"] for s, r in records.items() if r["authored_input"] is not None}
    sources = {**fixed, **authored}
    entry = dict(sources)
    missing = []
    for s, record in records.items():
        if record["path"] != "generated":
            continue
        delta = record["push_entry_delta"]
        if delta is None:
            missing.append(s)
            delta = record["conform_delta"]
        if delta is not None:
            entry[s] = delta
    conformed = {**fixed, **{s: records[s]["conform_delta"] for s in capture["editable"]
                            if records[s]["conform_delta"] is not None}}
    counts, unique, representative = Counter(), {}, set()
    rows = {}
    stack = probe.MorphEngine.stack_weighted_deltas
    for guard in capture["guards"]:
        key, weights = guard["pose_key"], guard["weights"]
        stages = [
            ("authored_and_fixed", rest + stack(sources, weights, sg.verts)),
            ("generated_entry_proxy", rest + stack(entry, weights, sg.verts)),
            ("conformed", rest + stack(conformed, weights, sg.verts)),
            ("pre_stress", rest + stack(state["completed_pre"], weights, sg.verts)),
            *((name, values[key]) for name, values in state["stress_stages"] if name != "pre_stress"),
            ("disk", (rest + stack(cloth["fields"], weights, sg.verts)).astype(sg.verts.dtype)),
        ]
        vectors = [p[u].astype(float) - p[v].astype(float) for _, p in stages]
        authored_pose = rest + stack(authored, weights, sg.verts)
        authored_lengths = np.linalg.norm(authored_pose[u] - authored_pose[v], axis=1)
        lengths = np.linalg.norm(vectors, axis=-1)
        disk = (stationary & (lengths[-1] > limit + 1e-4)) | (
            frozen_x & (np.abs(vectors[-1][:, 0]) > limit + 1e-4))
        items = []
        for edge in np.flatnonzero(disk):
            pair = (int(u[edge]), int(v[edge]))
            first = stages[np.flatnonzero(lengths[:, edge] > limit[edge] + 1e-4)[0]][0]
            counts[first] += 1
            unique.setdefault(first, set()).add(pair)
            representative.add(pair)
            direction = vectors[0][edge] / max(lengths[0, edge], 1e-10)
            contributions = {s: float(weights[s] * np.dot(d[pair[0]] - d[pair[1]], direction))
                             for s, d in sources.items() if weights.get(s, 0.)}
            items.append(dict(edge=pair, first_observed=first, ceiling=float(limit[edge]),
                              authored_only_length=float(authored_lengths[edge]),
                              lengths=dict(zip((s for s, _ in stages), lengths[:, edge].tolist())),
                              lock_reasons=[[k for k, mask in {**reasons, **other}.items() if mask[i]]
                                            for i in pair],
                              leading_source_sliders=sorted(contributions.items(), key=lambda x: -abs(x[1]))[:5]))
        rows[key] = items
    return dict(target=identity["key"], run=identity["run"], unique_protected_edges=len(representative),
                first_observed_occurrences=dict(counts), unique_by_observation={k: len(v) for k, v in unique.items()},
                generated_entry_using_conform_proxy=missing, poses=rows)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    probe = ws5_cached.load_probe()
    results = [trace(probe, folder) for folder in args.captures]
    args.output.write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
    for row in results:
        print(row["target"], row["unique_protected_edges"], row["first_observed_occurrences"])
