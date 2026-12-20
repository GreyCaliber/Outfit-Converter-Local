"""Cached independent versus shared stretch feasibility, using outer linear cuts."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix, csr_matrix, hstack, vstack

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit


def movement_map(guards, names, fields, locked, freeze, groups, shared):
    count = len(locked)
    label = np.arange(count)
    for group in groups:
        label[group] = group[0]
    weights = np.array([[g["weights"].get(s, 0.) for s in names] for g in guards])
    support = np.stack([np.any(fields[s] != 0, axis=1) for s in names], axis=1)
    rows, cols, values = [], [], []
    index = []
    for root in np.unique(label[~locked]):
        members = np.flatnonzero(label == root)
        for axis in range(1 if freeze[root] else 0, 3):
            if shared:
                variables = [(s, weights[:, s]) for s in np.flatnonzero(support[members].all(axis=0))]
            else:
                variables = enumerate(np.eye(len(guards)))
            for s, column in variables:
                poses = np.flatnonzero(column)
                rows.extend(((poses[:, None] * count + members) * 3 + axis).ravel())
                values.extend(np.repeat(column[poses], len(members)))
                cols.extend([len(index)] * (len(poses) * len(members)))
                index.append((members, axis, s))
    shape = (len(guards) * count * 3, len(index))
    return coo_matrix((values, (rows, cols)), shape=shape).tocsr(), index


def dot_rows(indices, direction, mapping):
    rows = np.repeat(np.arange(len(indices)), direction.shape[1])
    picker = csr_matrix((direction.ravel(), (rows, indices.ravel())),
                        shape=(len(indices), mapping.shape[0]))
    return picker @ mapping


def solve(anchor, basis, u, v, ceiling, bound, iterations=18):
    npose, nvert, _ = anchor.shape
    ids = np.arange(anchor.size).reshape(anchor.shape)
    edge_indices = np.concatenate((ids[:, u], ids[:, v]), axis=2).reshape(-1, 6)
    vertex_indices = ids.reshape(-1, 3)
    peak, rms = feasibility.MAX_MOVE, feasibility.MAX_RMS
    n = basis.shape[1]
    # Split signed variables to choose small movement on the t=0 face.
    objective = np.r_[np.zeros(2*n), 1.]
    small = np.r_[np.ones(2*n) / max(1, n), 0.]
    rows, rhs = [], []
    motion = np.zeros_like(anchor)
    best = (float(np.maximum(0., np.linalg.norm(anchor[:, u] - anchor[:, v], axis=2) - ceiling).max()),
            motion.copy())
    coefficients = np.zeros(n)
    lower = 0.
    slack = 0.
    feasible_lp = False
    for _ in range(iterations):
        posed = anchor + motion
        edges = posed[:, u] - posed[:, v]
        length = np.linalg.norm(edges, axis=-1)
        peak_norm = np.linalg.norm(motion, axis=-1)
        rms_norm = np.linalg.norm(motion.reshape(npose, -1), axis=1)
        excess = float(np.maximum(0., length - ceiling).max())
        if peak_norm.max() <= peak + 1e-7 and rms_norm.max() <= rms * np.sqrt(nvert) + 1e-7:
            if excess <= 1e-7 or (feasible_lp and excess <= lower + 1e-6):
                break

        bad = np.flatnonzero((length - ceiling > slack + 1e-8).ravel())
        if len(bad):
            unit = edges.reshape(-1, 3)[bad] / length.ravel()[bad, None]
            matrix = dot_rows(edge_indices[bad], np.c_[unit, -unit], basis)
            constant = ((anchor[:, u] - anchor[:, v]).reshape(-1, 3)[bad] * unit).sum(axis=1)
            rows.append(hstack((matrix, -matrix, -np.ones((len(bad), 1))), format="csr"))
            rhs.append(np.tile(ceiling, npose)[bad] - constant)
        bad = np.flatnonzero(peak_norm.ravel() > peak + 1e-8)
        if len(bad):
            unit = motion.reshape(-1, 3)[bad] / peak_norm.ravel()[bad, None]
            matrix = dot_rows(vertex_indices[bad], unit, basis)
            rows.append(hstack((matrix, -matrix, csr_matrix((len(bad), 1))), format="csr"))
            rhs.append(np.full(len(bad), peak))
        bad = np.flatnonzero(rms_norm > rms * np.sqrt(nvert) + 1e-8)
        if len(bad):
            unit = motion[bad].reshape(len(bad), -1) / rms_norm[bad, None]
            matrix = dot_rows(ids[bad].reshape(len(bad), -1), unit, basis)
            rows.append(hstack((matrix, -matrix, csr_matrix((len(bad), 1))), format="csr"))
            rhs.append(np.full(len(bad), rms * np.sqrt(nvert)))
        a, b = vstack(rows, format="csr"), np.concatenate(rhs)
        limits = [(0., bound)] * (2*n)
        lp = linprog(objective, A_ub=a, b_ub=b, bounds=[*limits, (0, None)], method="highs")
        if not lp.success:
            break
        # The dual is a lower bound. Include any residual after clipping dual row signs.
        dual = np.minimum(lp.ineqlin.marginals, 0.)
        residual = objective - a.T @ dual
        # The slack variable has no finite upper bound, so its dual residual must be nonnegative.
        if residual[-1] < 0:
            dual /= max(1., 1. - residual[-1]) * (1. + 1e-12)
            residual = objective - a.T @ dual
        if residual[-1] >= 0:
            lower = max(lower, float(dual @ b + np.minimum(residual[:-1], 0.).sum() * bound))
        feasible_lp = True
        slack = lp.fun
        stable = linprog(small, A_ub=a, b_ub=b, bounds=[*limits, (0., slack + 1e-8)], method="highs")
        x = stable.x if stable.success else lp.x
        motion = (basis @ (x[:n] - x[n:2*n])).reshape(anchor.shape)
        candidate = x[:n] - x[n:2*n]
        norms = np.linalg.norm(motion, axis=2)
        scale = min(1., peak / max(norms.max(), 1e-12),
                    rms / max(np.max(np.sqrt(np.mean(norms**2, axis=1))), 1e-12))
        feasible_motion = motion * scale
        posed = anchor + feasible_motion
        excess = float(np.maximum(0., np.linalg.norm(posed[:, u] - posed[:, v], axis=2) - ceiling).max())
        if excess < best[0]:
            best = (excess, feasible_motion)
            coefficients = candidate * scale
    upper, movement = best
    norms = np.linalg.norm(movement, axis=2)
    return dict(lower=max(0., lower), upper=upper, cut_rows=sum(r.shape[0] for r in rows),
                peak=float(norms.max()), rms=float(np.max(np.sqrt(np.mean(norms**2, axis=1))))), (
                    coefficients if movement.any() else np.zeros(n))


def run(probe, folder, output):
    from SolverV2 import MAX_SLIDER_DELTA

    _, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    sg, _, _, _, _, (u, v), _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    capture, cloth = state["capture"], state["cloth"]
    guards, verts = capture["guards"], sg.verts
    names = fit.eligible_fields(state, guards)
    length = np.linalg.norm(verts[u].astype(float) - verts[v].astype(float), axis=1)
    ceiling = np.maximum(length + 4., np.maximum(4., 3. * np.maximum(length, .25)))
    stack = probe.MorphEngine.stack_weighted_deltas
    disk = cloth["fields"]
    def has_payload(field):
        local = probe.MorphEngine.apply_xf_deltas(field, cloth["xf"], invert=True)
        return len(probe.MorphEngine.sparse_osd_from_dense(local)[0]) > 0

    excluded_empty = [name for name in names if not has_payload(disk[name])]
    names = [name for name in names if name not in excluded_empty]
    results = {}
    for anchor_name, initial in (("disk", disk), ("pre_stress", state["completed_pre"])):
        fields = dict(disk)
        retained_nonempty = []
        for name in names:
            field = initial[name].copy()
            field[locked] = disk[name][locked]
            field[freeze, 0] = disk[name][freeze, 0]
            # Preserve existing sparse support for both arms of this anchored comparison.
            field[~np.any(disk[name] != 0, axis=1)] = 0.
            if not has_payload(field):
                field = disk[name]
                retained_nonempty.append(name)
            fields[name] = field
        anchor = np.array([verts.astype(float) + stack(fields, g["weights"], verts.astype(float))
                           for g in guards])
        for shared in (False, True):
            label = anchor_name + ("_shared" if shared else "_independent")
            matrix, index = movement_map(guards, names, disk, locked, freeze, groups, shared)
            result, coefficients = solve(anchor, matrix, u, v, ceiling - .0001,
                                         MAX_SLIDER_DELTA if shared else feasibility.MAX_MOVE)
            result["codec_margin"] = .0001
            result["retained_nonempty_disk_fields"] = retained_nonempty
            result["excluded_empty_disk_fields"] = excluded_empty
            result["certified_excess_at_4u"] = max(0., result["lower"] - .0001)
            results[label] = result
            if shared and result["upper"] <= .00005:
                delta = np.zeros((len(names), len(verts), 3))
                for value, (members, axis, s) in zip(coefficients, index):
                    delta[s, members, axis] = value
                result["peak_slider_row_norm"] = float(np.linalg.norm(delta, axis=2).max())
                output.write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
                decoded = fit.serialize(fields, delta, names, state["block_map"], cloth["xf"],
                                        probe.MorphEngine, output.parent / (label + ".osd"))
                errors = [np.abs(decoded[name] - disk[name]) for name in names]
                result["decoded_protections"] = dict(
                    locked_field_max_drift=max(float(e[locked].max(initial=0.)) for e in errors),
                    frozen_x_max_drift=max(float(e[freeze, 0].max(initial=0.)) for e in errors),
                    fixed_fields_exact=all(np.array_equal(decoded[name], disk[name])
                                           for name in disk if name not in names),
                )
                result["decoded"] = {}
                import ws5_spike_relax
                for panel, schedule in (("guards", guards), ("midpoints", ws5_spike_relax.midpoints(guards)),
                                        ("quarterpoints", ws5_spike_relax.midpoints(guards, (.25, .75)))):
                    peaks = [probe.Metrics.count_bad_edges(verts, verts + stack(decoded, g["weights"], verts), u, v)[1]
                             for g in schedule]
                    result["decoded"][panel] = dict(peak=max(peaks), over_4=sum(p > 4. for p in peaks))
                result["individual_slider_regressions"] = {}
                for name in names:
                    old = probe.Metrics.compute_distortion(verts, verts + disk[name], sg.tris)
                    new = probe.Metrics.compute_distortion(verts, verts + decoded[name], sg.tris)
                    keys = ("spike_verts", "fold_tris", "smear", "crush", "worst_edge_stretch")
                    changes = {key: float(new[key] - old[key]) for key in keys if new[key] > old[key] + 1e-6}
                    if changes:
                        result["individual_slider_regressions"][name] = changes
            results[label] = result
            output.write_text(json.dumps(results, indent=2, allow_nan=False), encoding="utf-8")
            print(label, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(ws5_cached.load_probe(), args.capture, args.output)
