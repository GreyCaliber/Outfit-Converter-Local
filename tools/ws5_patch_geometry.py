"""Attribute serialized P10b distortion to garment edges and faces."""

import numpy as np


def audit(rest, tris, edges, threshold, baseline, candidate, poses, witnesses, metrics):
    """Use the judge's fold mask and bad-edge rule on matched garment poses."""
    a, b = edges
    rest = np.asarray(rest, dtype=float)
    rest_length = np.linalg.norm(rest[a] - rest[b], axis=1)
    first, second = metrics._shared_tri_edge_pairs(tris)
    support = np.zeros(len(rest), dtype=bool)
    support[witnesses.ids[witnesses.bary > 0]] = True
    ring = support.copy()
    ring[a[support[b]]] = True
    ring[b[support[a]]] = True
    source_faces = np.unique(witnesses.face_ids)
    sample_limit = 8
    global_already_bad = set()
    global_new_folds = set()
    by_pose = {}
    for key, old, new in zip(poses, baseline, candidate):
        old = np.asarray(old, dtype=float)
        new = np.asarray(new, dtype=float)
        old_l, new_l = (np.linalg.norm(points[a] - points[b], axis=1)
                        for points in (old, new))
        old_bad, new_bad = old_l > threshold, new_l > threshold
        worst = [(length - rest_length)[bad].max(initial=0.)
                 for length, bad in ((old_l, old_bad), (new_l, new_bad))]
        worst_ids = np.flatnonzero(new_bad & ((new_l - rest_length) == worst[1]))
        drivers = worst_ids[(new_l - rest_length)[worst_ids] > worst[0] + 1e-6]
        old_fold, new_fold = (metrics.compute_folds(rest, points, tris)["fold_mask"]
                              for points in (old, new))
        added = new_fold & ~old_fold
        if not len(drivers) and not added.any() and not (old_fold & ~new_fold).any():
            continue
        faces = np.flatnonzero(added)
        global_already_bad.update(drivers[old_bad[drivers]].tolist())
        global_new_folds.update(faces.tolist())
        # Adjacent pairs provide location context. The judge supplies the
        # folded face identities but does not return which pair triggered each.
        neighbor_pairs = np.column_stack((first, second))[added[first] | added[second]]
        fold_vertices = np.unique(tris[faces])
        fold_face_edges = np.vstack([tris[faces][:, ij] for ij in ([0, 1], [1, 2], [0, 2])])
        fold_face_edges.sort(axis=1)
        fold_edge_set = set(map(tuple, fold_face_edges.tolist()))
        move = new - old
        by_pose[key] = dict(
            worst_stretch=worst,
            worst_increase=float(worst[1] - worst[0]),
            worst_driver_count=int(len(drivers)),
            worst_drivers_already_bad=int(old_bad[drivers].sum()),
            worst_drivers_touching_new_fold_vertex=int((
                np.isin(a[drivers], fold_vertices) | np.isin(b[drivers], fold_vertices)).sum()),
            worst_drivers_on_new_fold_edges=sum(
                (int(a[i]), int(b[i])) in fold_edge_set for i in drivers),
            worst_drivers_touching_raster_support=int((support[a[drivers]] | support[b[drivers]]).sum()),
            worst_drivers_touching_raster_one_ring=int((ring[a[drivers]] | ring[b[drivers]]).sum()),
            worst_drivers=[dict(vertices=[int(a[i]), int(b[i])], already_bad=bool(old_bad[i]),
                                rest_length=float(rest_length[i]),
                                h9b_length=float(old_l[i]), candidate_length=float(new_l[i]),
                                h9b_midpoint=((old[a[i]] + old[b[i]]) * .5).tolist(),
                                correction=move[[a[i], b[i]]].tolist()) for i in drivers[:sample_limit]],
            added_folds=int(len(faces)), removed_folds=int((old_fold & ~new_fold).sum()),
            added_folds_on_raster_faces=int(np.isin(faces, source_faces).sum()),
            added_folds_touching_raster_support=int(support[tris[faces]].any(axis=1).sum()),
            added_folds_touching_raster_one_ring=int(ring[tris[faces]].any(axis=1).sum()),
            added_fold_samples=[
                dict(face=int(i), vertices=tris[i].tolist(), h9b_center=old[tris[i]].mean(axis=0).tolist(),
                     correction=move[tris[i]].tolist()) for i in faces[:sample_limit]],
            neighboring_pair_count=int(len(neighbor_pairs)),
            neighboring_pair_samples=neighbor_pairs[:sample_limit].tolist(),
        )
    return dict(
        status="scored", poses=by_pose, sample_limit_per_pose=sample_limit,
        distinct_previously_bad_worst_edges=len(global_already_bad),
        distinct_added_fold_faces=len(global_new_folds),
        raster_face_count=int(len(source_faces)), raster_support_vertices=int(support.sum()),
        raster_one_ring_vertices=int(ring.sum()),
        scope=("Source IDs use unchanged mesh order. Raster support is the positive-barycentric support of "
               "buried H9b cloth at full Plus, 28 degrees, before signed-distance and lock filters. "
               "Overlap describes location. Neighboring pairs are incident to newly folded faces."),
    )
