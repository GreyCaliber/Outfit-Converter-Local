"""Selectively reduce the first residual where it creates folds without using clearance."""

import numpy as np

from ws5_native_endpoint import dense_grid


def guard_first_residual(rest, tris, posed, residual, binding, locked, signed_distance, metrics):
    """Keep the original residual at protected vertices and clearance witnesses."""
    full = posed + residual
    edges = metrics.unique_edges(tris)

    def distortion(points):
        spikes = metrics.compute_spikes(rest, points, eu=edges[0], ev=edges[1])
        folds = metrics.compute_folds(rest, points, tris, vert_dev=spikes["vert_dev"])
        return folds["fold_mask"], spikes["spike_mask"]

    old_folds, _ = distortion(posed)
    full_folds, full_spikes = distortion(full)
    induced = full_folds & ~old_folds
    selected = np.zeros(len(rest), dtype=bool)
    selected[tris[induced].ravel()] = True
    selected &= ~locked & (binding["base_signed"] >= -0.05) & np.any(residual != 0, axis=1)
    report = dict(raw_new_folds=int(induced.sum()), eligible_vertices=int(selected.sum()),
                  changed_vertices=0, raw_folds=int(full_folds.sum()))
    if not selected.any():
        return residual, dict(report, reason="no_eligible_fold_vertices")

    # Sample all faces incident to the proposed edits, at the same material coordinates.
    incident = tris[selected[tris].any(axis=1)]
    ids, bary = dense_grid(rest, incident, (posed, full))
    support = bary > 0
    touched = (selected[ids] & support).any(axis=1)
    ids, bary, support = ids[touched], bary[touched], support[touched]
    tucked = np.sum(binding["base_signed"][ids] * bary, axis=1) < -0.05
    selected[ids[tucked][support[tucked]]] = False

    def samples(points):
        return np.einsum("ij,ijc->ic", bary, points[ids]).astype(posed.dtype)

    full_distance = signed_distance(samples(full))
    required = np.sum(binding["target_clearance"][ids] * bary, axis=1)
    floor = np.minimum(full_distance, required)
    for _ in range(4):
        if not selected.any():
            break
        adjusted = residual.copy()
        adjusted[selected] *= 0.5
        final = posed + adjusted
        distance = signed_distance(samples(final))
        failed = ~np.isfinite(distance) | ~np.isfinite(floor) | (distance < floor - 1e-5)
        failed &= (selected[ids] & support).any(axis=1)
        if not failed.any():
            folds, spikes = distortion(final)
            if np.any(folds & ~full_folds) or np.any(spikes & ~full_spikes) or folds.sum() >= full_folds.sum():
                return residual, dict(report, reason="no_fold_gain_without_new_distortion")
            return adjusted, dict(report, reason="attenuated", changed_vertices=int(selected.sum()),
                                  adjusted_folds=int(folds.sum()), sampled_rows=len(ids))
        selected[ids[failed][support[failed]]] = False
    return residual, dict(report, reason="clearance_guard", sampled_rows=len(ids))
