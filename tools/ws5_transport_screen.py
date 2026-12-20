"""Matched pre-stress comparison of local reference transport and authored smoothing."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy.sparse import coo_matrix, diags, eye
from scipy.sparse.linalg import spsolve

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
import ws5_upstream as upstream

AUTHORED = {"Breasts", "BreastsNewSH"}


def local_weights(engine, source):
    """Compact Wendland kernels with normal agreement and a soft side gate."""
    ref = engine.ref
    points = source.verts
    k = min(96, len(ref.base_verts))
    dist, neighbors = ref.base_tree.query(points, k=k)
    normal = source.binding["bound_rest_norm"]
    dots = np.einsum("ij,ikj->ik", normal, ref.base_normals[neighbors])
    side = points[:, :1] * ref.base_verts[neighbors, 0] >= 0
    bilateral = np.minimum(np.abs(points[:, :1]), np.abs(ref.base_verts[neighbors, 0]))
    side_weight = np.where(side, 1., np.maximum(0., 1. - bilateral / .5) ** 2)
    # Keep the same hemisphere, avoid opposing sheets, and fall back outside local support.
    t = np.minimum(dist / 3., 1.)
    kernel = (1. - t) ** 4 * (4. * t + 1.)
    weights = kernel * np.maximum(0., dots - .35) ** 2 * side_weight
    mass = weights.sum(axis=1)
    valid = (mass > 1e-6) & ((weights > 1e-7).sum(axis=1) >= 4)
    weights /= np.maximum(mass[:, None], 1e-12)
    return neighbors, weights, valid


def authored_prior(delta, source, edges, locked, freeze):
    """Smooth authored differences on connected garment edges with fidelity to the original."""
    u, v = edges
    normal = source.normals
    same_surface = np.einsum("ij,ij->i", normal[u], normal[v]) >= .35
    same_side = (source.verts[u, 0] * source.verts[v, 0] >= 0)
    u, v = u[same_surface & same_side], v[same_surface & same_side]
    n = len(delta)
    a = coo_matrix((np.ones(2 * len(u)), (np.r_[u, v], np.r_[v, u])), shape=(n, n)).tocsr()
    degree = np.asarray(a.sum(axis=1)).ravel()
    matrix = eye(n, format="csr") + .65 * (diags(degree) - a)
    out = delta.copy()
    for axis in range(3):
        free = ~locked & np.any(delta != 0, axis=1)
        if axis == 0:
            free &= ~freeze
        if free.any():
            rhs = delta[free, axis] - matrix[free][:, ~free] @ delta[~free, axis]
            out[free, axis] = spsolve(matrix[free][:, free].tocsc(), rhs)
    return out


def rerun_field(probe, engine, source, name, authored):
    delta = engine.conform_single_slider_delta(
        source.verts, source.normals, source.tris, source.topo, source.binding,
        name, existing_delta=authored, is_body=False)
    ratio = probe.Converter.STRETCH_LIMIT_RATIO
    if ratio > 0:
        delta, _ = probe.Converter.limit_delta_stretch(
            source.verts, source.topo, delta, ratio, binding=source.binding)
    return delta


def run(probe, folder, output):
    identity, data = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(data, probe)
    capture, cloth = state["capture"], state["cloth"]
    records = capture["trace"]["sliders"]
    pre = state["completed_pre"]
    engine = capture["engine"]
    source = capture["pre_sg"]
    sg, _, _, _, _, edges, _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    names = fit.eligible_fields(state, capture["guards"])
    eligible = [s for s in names if s in records and s in pre and
                (records[s]["path"] == "generated" or
                 (s in AUTHORED and records[s]["authored_input"] is not None))]
    neighbors, weights, valid = local_weights(engine, source)
    original_transport = engine._transport_binding_delta

    def smooth_transport(binding, delta, normals):
        out = original_transport(binding, delta, normals)
        tri = np.einsum("nk,nkj->nj", binding["tri_bary"], delta[binding["tri_vert_idx"]])
        alpha = binding["rot_alpha"][:, None]
        linear = alpha * tri + (1. - alpha) * probe.MorphEngine.interp_bound(binding, delta)
        smooth = np.einsum("nk,nkj->nj", weights, delta[neighbors])
        out[valid] += (smooth - linear)[valid]
        return out

    generated, authored, skipped, control_errors = {}, {}, {}, {}
    for name in eligible:
        record = records[name]
        raw = record["authored_input"]
        observed = rerun_field(probe, engine, copy.deepcopy(source), name, raw)
        error = float(np.max(np.abs(pre[name] - observed)))
        control_errors[name] = error
        if error > 2e-5:
            skipped[name] = error
            continue
        if raw is None:
            with patch.object(engine, "_transport_binding_delta", smooth_transport):
                trial = rerun_field(probe, engine, copy.deepcopy(source), name, None)
            destination = generated
        else:
            prior = authored_prior(raw, source, edges, locked, freeze)
            trial = rerun_field(probe, engine, copy.deepcopy(source), name, prior)
            destination = authored
        diff = trial - observed
        support = np.any(cloth["fields"][name] != 0, axis=1)
        diff[~support] = 0.
        diff = feasibility.constrain(diff, locked, freeze, groups)
        for group in groups:
            if not support[group].all():
                diff[group] = 0.
        diff[freeze, 0] = 0.
        destination[name] = pre[name] + diff
    result = dict(capture=identity["run"], target=identity["key"],
                  capture_manifest_sha256=hashlib.sha256((folder / "replay_cache" / "manifest.json").read_bytes()).hexdigest(),
                  rbf_supported=int(valid.sum()), generated=sorted(generated), authored=sorted(authored),
                  control_field_max_errors=control_errors, unmatched_fields=skipped, arms={})
    base = SimpleNamespace(ref=state["body"])
    morph, metrics = probe.MorphEngine, probe.Metrics
    stack = morph.stack_weighted_deltas
    measures = probe.ws5_native_correction.JUDGE_MEASURES
    guards = capture["guards"]
    masks = [metrics.compute_spikes(sg.verts, sg.verts + stack(pre, g["weights"], sg.verts),
                                    eu=edges[0], ev=edges[1])["spike_mask"] for g in guards]
    for label, overrides in (("current", {}), ("rbf", generated), ("authored", authored),
                             ("combined", {**generated, **authored})):
        fields = {**pre, **overrides}
        scores = upstream.evaluate(base, sg, pre, fields, guards, state["scoring"], metrics, stack,
                                   probe.judge_snapshot, candidate_label=label, measures_to_score=measures)
        new_spikes = 0
        maximum_motion = 0.
        anchor_motion = 0.
        for g, old in zip(guards, masks):
            p = sg.verts + stack(fields, g["weights"], sg.verts)
            now = metrics.compute_spikes(sg.verts, p, eu=edges[0], ev=edges[1])["spike_mask"]
            new_spikes += int((now & ~old).sum())
            move = np.linalg.norm(p - (sg.verts + stack(pre, g["weights"], sg.verts)), axis=1)
            maximum_motion = max(maximum_motion, float(move.max()))
            anchor_motion = max(anchor_motion, float(move[locked].max(initial=0.)))
        peaks = [row[label]["worst_edge_stretch"] for row in scores["poses"].values()]
        result["arms"][label] = dict(scores, new_spikes=new_spikes, peak=max(peaks),
                                     over_4=sum(p > 4. for p in peaks), peak_motion=maximum_motion,
                                     locked_motion=anchor_motion)
        if label == "current":
            for key, row in scores["poses"].items():
                for metric in measures:
                    expected = state["scores"][key]["pre_stress"][metric]
                    if abs(row[label][metric] - expected) > 2e-5:
                        raise ValueError(f"Unmatched baseline at {key} {metric}")
        output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(identity["key"], {label: (a["candidate_totals"]["spike_verts"], a["new_spikes"],
                                    a["candidate_totals"]["body_poke"], round(a["peak"], 3))
                            for label, a in result["arms"].items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(ws5_cached.load_probe(), args.capture, args.output)
