"""Screen a local authored-slider refit through the unchanged cached converter."""
import argparse
import copy
import json
from pathlib import Path

import numpy as np
from scipy.linalg import null_space

import ws5_cached
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_retarget_audit import audit
from ws5_retarget_residual import forward_ids
from ws5_retarget_shared import reverse_witnesses
from ws5_rim_unlock import relax_pose_context
from ws5_spike_relax import midpoints
from ws5_transport_screen import rerun_field


def project(raw, target, weights, core, edges, context):
    """Project the reference pose motion into the existing authored rows."""
    locked, freeze, groups = context[8:11]
    u, v = edges
    taper = np.zeros(len(locked))
    taper[core] = 1.
    for scale in (.67, .33):
        adjacent = np.r_[u[taper[v] > 0.], v[taper[u] > 0.]]
        taper[adjacent] = np.maximum(taper[adjacent], scale)
    taper[locked] = 0.
    support = np.any(raw != 0., axis=2)
    independent = taper > 0.
    for group in groups:
        independent[group] = False
    patches = [np.array([i]) for i in np.flatnonzero(independent)]
    patches.extend(g for g in groups if np.all(taper[g] > 0.))
    corrections = np.zeros_like(raw)
    for patch in patches:
        active = np.flatnonzero(support[:, patch].all(axis=1))
        if not len(active):
            continue
        design = weights[:, active]
        basis = null_space(design[:1])
        if not basis.shape[1]:
            continue
        axes = slice(1, None) if freeze[patch].any() else slice(None)
        desired = target[:, patch, axes].mean(axis=1) * taper[patch].min()
        matrix = design @ basis
        regularized = np.vstack((matrix, .15 * np.eye(basis.shape[1])))
        coeff = basis @ np.linalg.lstsq(
            regularized, np.vstack((desired, np.zeros((basis.shape[1], desired.shape[1])))), rcond=None)[0]
        # Scale the whole vertex/coupled-group fit to keep the pin exact.
        peak = np.linalg.norm(coeff, axis=1).max(initial=0.)
        corrections[active[:, None], patch, axes] = coeff[:, None, :] * min(1., .25 / max(peak, 1e-12))
    return corrections


def run(capture, preview, output, *, recovery_output=None, trace_recovery=False,
        soft_geometry_at=None):
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(capture / "replay_cache")
    state = cache.restore(raw, probe)
    c, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    m, morph = probe.Metrics, probe.MorphEngine
    stack = morph.stack_weighted_deltas
    # Use the single-clause mask only to define source edit eligibility.
    # Both converter replays below use the original binding and locks.
    baseline, source_mask, _, _, _ = relax_pose_context(state, probe, "z_extremity")
    sg, _, _, rest_surface, oracle, edges = baseline[:6]
    disk = cloth["fields"]
    preview_names = list(morph.read_osd(str(preview))[1])
    target_fields = fit.decode_fields(disk, preview_names, state["block_map"], cloth["xf"], morph, preview)
    guards = c["guards"]
    if guards[0]["pose_key"] != "BustierXL@0":
        raise ValueError("Expected the P21f pinned guard first")
    records = c["trace"]["sliders"]
    names = [n for n in fit.eligible_fields(state, guards)
             if n in records and records[n]["authored_input"] is not None]
    authored = np.stack([records[n]["authored_input"] for n in names])
    weights = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    aim = np.array([stack(target_fields, g["weights"], sg.verts) - stack(disk, g["weights"], sg.verts)
                    for g in guards])
    vertices = np.array([833, 1060, 1518])
    faces = np.array([373, 1202, 2548])
    core = np.unique(np.r_[vertices, sg.tris[faces].ravel()])
    correction = project(authored, aim, weights, core, edges, source_mask)
    pre = dict(c["fields"])
    edited = []
    for name, source, delta in zip(names, authored, correction):
        if not np.any(delta):
            continue
        shape = c["pre_sg"]
        control = rerun_field(probe, c["engine"], copy.deepcopy(shape), name, source)
        if not np.allclose(control, pre[name], atol=2e-5, rtol=0.):
            raise ValueError(f"Original authored field failed conform replay: {name}")
        candidate = rerun_field(probe, c["engine"], copy.deepcopy(shape), name, source + delta)
        pre[name] = pre[name] + (candidate - control)
        edited.append(name)
    if not edited:
        raise ValueError("No existing authored rows can express a correction")
    print(f"Projected {len(edited)} authored fields. Replaying unchanged converter passes.", flush=True)
    converter = probe.ws5_upstream
    normal = converter.replay(probe.Converter, c["engine"], c["pre_sg"], c["fields"], c["editable"], c["stress"])
    converter.require_parity(normal, c["legacy"])
    changed = converter.replay(probe.Converter, c["engine"], c["pre_sg"], pre, c["editable"], c["stress"])
    encoded_names = [n for n in fit.eligible_fields(state, guards) if np.any(disk[n])]
    deltas = np.stack([changed[n] - normal[n] for n in encoded_names])
    artifact = output.with_suffix(".osd")
    decoded = fit.serialize(disk, deltas, encoded_names, state["block_map"], cloth["xf"], morph, artifact)
    if recovery_output is not None:
        # Use the same fixed/generated sources as the regular automatic seed.
        # Carry only the reconform differences into the completed pre-stress fields.
        from ws5_retarget_clearance_start import run as recover
        pre_for_recovery = dict(state["completed_pre"])
        for name in edited:
            pre_for_recovery[name] = pre_for_recovery[name] + (pre[name] - c["fields"][name])
        recovery_output.parent.mkdir(parents=True, exist_ok=True)
        recover(probe, capture, None, recovery_output, limit_recovery_stretch=True,
                local_recovery_step=True, recovery_steps=12, judge_contact_target=True,
                dense_endpoints=True, source_start=(pre_for_recovery, decoded),
                save_checkpoints=trace_recovery, soft_geometry_at=soft_geometry_at)
        return
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    rows = {}
    active_faces = np.flatnonzero(oracle["tri_ok"])
    tris, rest = sg.tris, sg.verts.astype(float)
    for p in panel:
        key, w = p["pose_key"], p["weights"]
        surface = m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, w, body.base_verts),
                                         body.base_tri_arr)
        rows[key] = {}
        for label, fields in (("h9b", disk), ("source_refit", decoded)):
            posed = sg.verts + stack(fields, w, sg.verts)
            hit, depth, _, independent = forward_ids(m, posed.astype(float), tris, surface, rest_surface,
                                                       oracle, scoring)
            tri_hit = independent | (oracle["tri_ok"] & hit[tris].any(axis=1))
            _, near, _, _, _, _, reverse = reverse_witnesses(
                m, surface, posed.astype(float), tris[active_faces], rest, body.base_verts, oracle,
                {**scoring, "poke_max_dist": m.DEFAULT_POKE_MAX_DIST})
            rows[key][label] = dict(
                score=probe.judge_snapshot(sg, posed, surface, rest_surface, oracle, scoring, key),
                vertices=vertices[hit[vertices]].tolist(), signed_distances=depth[vertices].tolist(),
                faces=faces[tri_hit[faces]].tolist(), reverse=int((reverse & np.isin(
                    active_faces[near], faces)).any(axis=1).sum()))
    geometry = audit(probe, state, sg, panel, encoded_names, disk, decoded, seed_label="control")
    report = dict(capture=identity["run"], edited=edited,
                  source_vertices=np.flatnonzero(np.any(correction != 0., axis=(0, 2))).tolist(),
                  source_added_rows=int((np.any(correction != 0., axis=2) & ~np.any(authored != 0., axis=2)).sum()),
                  output_added_rows=sum(int((np.any(decoded[n] != 0., axis=1) &
                                             ~np.any(disk[n] != 0., axis=1)).sum()) for n in encoded_names),
                  poses=rows, geometry=geometry, artifact=artifact.name)
    output.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")
    print(f"{len(rows)} decoded poses. Report: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("preview", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--recovery-output", type=Path,
                        help="Export the source anchors and run the matched cached clearance recovery")
    parser.add_argument("--trace-recovery", action="store_true",
                        help="Export each recovery checkpoint for decoded geometry attribution")
    parser.add_argument("--soft-geometry-at", type=int,
                        help="Penalize relative face motion at one recovery update")
    args = parser.parse_args()
    if args.trace_recovery and not args.recovery_output:
        parser.error("--trace-recovery requires --recovery-output")
    if args.soft_geometry_at is not None and (
            not args.recovery_output or not 1 <= args.soft_geometry_at <= 12):
        parser.error("--soft-geometry-at requires a recovery update from 1 to 12")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(args.capture, args.preview, args.output, recovery_output=args.recovery_output,
        trace_recovery=args.trace_recovery, soft_geometry_at=args.soft_geometry_at)
