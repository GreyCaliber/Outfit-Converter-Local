"""Track native spike vertices and fold triangles through stress and OSD writes."""

import numpy as np


def distortion_masks(sg, edges, points, metrics):
    spikes = metrics.compute_spikes(sg.verts, points, eu=edges[:, 0], ev=edges[:, 1])
    folds = metrics.compute_folds(sg.verts, points, sg.tris, vert_dev=spikes["vert_dev"])
    return {"spike_vertices": spikes["spike_mask"], "fold_triangles": folds["fold_mask"]}, spikes["vert_dev"]


def pre_stress_distortion(sg, edges, triangle_ids, entry, authored_only, generated_only,
                          conformed, pre_stress, disk, metrics):
    """Attribute defects present both before stress and on disk to measured snapshots."""
    snapshots = [distortion_masks(sg, edges, points, metrics)[0]
                 for points in (entry, authored_only, generated_only, conformed, pre_stress, disk)]
    report = {}
    for kind in snapshots[0]:
        base, authored, generated, conform, pre, final = (snapshot[kind] for snapshot in snapshots)
        ids = triangle_ids if kind == "fold_triangles" else np.arange(len(sg.verts))
        persistent = pre & final
        new_conform = persistent & ~base & conform
        categories = {
            "present_at_conform_input": persistent & base,
            "reproduced_by_authored_only": new_conform & authored & ~generated,
            "reproduced_by_generated_only": new_conform & generated & ~authored,
            "reproduced_by_either_path": new_conform & authored & generated,
            "requires_both_paths": new_conform & ~authored & ~generated,
            "introduced_by_limiter": persistent & ~base & ~conform,
        }
        report[kind] = {key: ids[mask].tolist() for key, mask in categories.items()}
    return report


def conform_input_spikes(sg, edges, entry, fixed, authored, generated, persistent_ids,
                         source_fields, weights, metrics):
    """Attribute spikes present at conform input using matched displacement sums."""
    ids = np.asarray(persistent_ids, dtype=int)
    eu, ev = edges.T
    dtype = sg.verts.dtype
    fixed_pose = sg.verts.astype(float) + fixed
    masks = [
        metrics.compute_spikes(sg.verts, points.astype(dtype), eu=eu, ev=ev)["spike_mask"][ids]
        for points in (fixed_pose, fixed_pose + authored, fixed_pose + generated)
    ]
    baseline, auth, gen = masks
    report = {
        "present_with_fixed_fields_alone": ids[baseline].tolist(),
        "reproduced_with_authored": ids[~baseline & auth & ~gen].tolist(),
        "reproduced_with_generated": ids[~baseline & gen & ~auth].tolist(),
        "reproduced_with_either": ids[~baseline & auth & gen].tolist(),
        "requires_authored_and_generated": ids[~baseline & ~auth & ~gen].tolist(),
    }

    if not len(ids):
        return report, []
    dev = metrics.compute_spikes(sg.verts, entry, eu=eu, ev=ev)["vert_dev"]
    displacement = entry.astype(float) - sg.verts
    witnesses = []
    for i in sorted(ids, key=lambda i: (-dev[i], i))[:5]:
        neighbors = np.concatenate((ev[eu == i], eu[ev == i]))
        local = displacement[i] - displacement[neighbors].mean(axis=0)
        axis = local / np.linalg.norm(local)
        contributions = []
        for source, fields in source_fields.items():
            for slider, field in fields.items():
                weight = float(weights.get(slider, 0.0))
                if weight == 0.0:
                    continue
                relative = field[i].astype(float) - field[neighbors].astype(float).mean(axis=0)
                projected = float(np.dot(weight * relative, axis))
                contributions.append(dict(source=source, slider=slider, weight=weight,
                                          projected=round(projected, 6)))
        contributions.sort(key=lambda row: (-abs(row["projected"]), row["slider"], row["source"]))
        witnesses.append(dict(vertex=int(i), local_deviation=round(float(dev[i]), 6),
                              top_sliders=contributions[:8]))
    return report, witnesses


def compare_bustier_pushes(sg, edges, pushes, realized, metrics):
    """Compare each raw physical push with its realized training-pose displacement."""
    report = []
    for (start, push), end in zip(pushes, [p[0] for p in pushes[1:]] + [realized]):
        row = {}
        for label, points in (("before", start), ("raw_push", start + push), ("redistributed", end)):
            spikes = metrics.compute_spikes(sg.verts, points, eu=edges[:, 0], ev=edges[:, 1])
            folds = metrics.compute_folds(sg.verts, points, sg.tris, vert_dev=spikes["vert_dev"])
            row[label] = dict(spikes=spikes["spike_verts"], folds=folds["fold_tris"])
        row["max_realization_error"] = float(np.linalg.norm(end - start - push, axis=1).max(initial=0.0))
        report.append(row)
    return report


def retained_distortion_calls(sg, edges, triangle_ids, stages, poses, metrics):
    """Count where witnesses that survive to disk first crossed a judge threshold."""
    report = {}
    for key, pose in poses.items():
        retained = pose["stress_distortion"]
        spike_ids = np.array(retained["spike_vertices"]["stress_introduced_retained"], dtype=int)
        fold_rows = np.searchsorted(triangle_ids, retained["fold_triangles"]["stress_introduced_retained"])
        if not len(spike_ids) and not len(fold_rows):
            continue
        first = {}
        for label, points in stages:
            spikes = metrics.compute_spikes(sg.verts, points[key], eu=edges[:, 0], ev=edges[:, 1])
            folds = metrics.compute_folds(sg.verts, points[key], sg.tris, vert_dev=spikes["vert_dev"])
            hit_spikes = spikes["spike_mask"][spike_ids]
            hit_folds = folds["fold_mask"][fold_rows]
            if np.any(hit_spikes) or np.any(hit_folds):
                first[label] = dict(spike_vertices=spike_ids[hit_spikes].tolist(),
                                    fold_triangles=triangle_ids[fold_rows[hit_folds]].tolist())
                spike_ids = spike_ids[~hit_spikes]
                fold_rows = fold_rows[~hit_folds]
        if len(spike_ids) or len(fold_rows) or "pre_stress" in first:
            raise ValueError(f"Retained distortion masks differ from stress replay at {key}")
        report[key] = first
    return report


def _edge_witness(vertices, edges, old, new, fields, weights):
    incident = np.any(np.isin(edges, vertices), axis=1)
    local = edges[incident]
    if not len(local):
        return None
    a, b = local.T
    vectors = new[b] - new[a]
    lengths = np.linalg.norm(vectors, axis=1)
    growth = lengths - np.linalg.norm(old[b] - old[a], axis=1)
    i = int(np.argmax(growth))
    if growth[i] <= 0.0:
        return None
    u, v = int(a[i]), int(b[i])
    direction = vectors[i] / lengths[i]
    contributions = []
    for slider, delta in fields.items():
        weight = float(weights.get(slider, 0.0))
        projected = float(np.dot(weight * (delta[v] - delta[u]), direction))
        if abs(projected) > 1e-7:
            contributions.append(dict(slider=slider, weight=weight, projected=round(projected, 6)))
    contributions.sort(key=lambda row: (-abs(row["projected"]), row["slider"]))
    return dict(edge=[u, v], length_growth=round(float(growth[i]), 6),
                projection_axis=direction.round(6).tolist(), top_sliders=contributions[:5])


def stress_distortion(sg, edges, triangle_ids, before, after, disk, stress_fields, weights, metrics):
    """Compare the same original NIF IDs at the three endpoints."""
    masks = {"spike_vertices": [], "fold_triangles": []}
    for i, points in enumerate((before, after, disk)):
        snapshot, dev = distortion_masks(sg, edges, points, metrics)
        for kind, mask in snapshot.items():
            masks[kind].append(mask)
        if i == 1:
            after_dev = dev

    report = {}
    for kind, (pre_mask, stress_mask, disk_mask) in masks.items():
        ids = triangle_ids if kind == "fold_triangles" else np.arange(len(sg.verts))
        introduced = stress_mask & ~pre_mask
        retained = introduced & disk_mask
        vertices = sg.tris if kind == "fold_triangles" else ids[:, None]
        priority = np.max(after_dev[vertices], axis=1)
        ranked = sorted(np.flatnonzero(retained), key=lambda i: (-priority[i], i))
        witnesses = []
        for i in ranked[:3]:
            witnesses.append(dict(
                id=int(ids[i]), vertices=vertices[i].tolist(),
                edge_change=_edge_witness(vertices[i], edges, before, after, stress_fields, weights),
            ))
        report[kind] = dict(
            pre_stress=int(pre_mask.sum()), post_stress=int(stress_mask.sum()), disk=int(disk_mask.sum()),
            stress_introduced=ids[introduced].tolist(),
            stress_resolved=ids[pre_mask & ~stress_mask].tolist(),
            stress_introduced_retained=ids[retained].tolist(),
            serialization_introduced=ids[disk_mask & ~stress_mask].tolist(),
            serialization_resolved=ids[stress_mask & ~disk_mask].tolist(),
            retained_witnesses=witnesses,
        )
    return report
