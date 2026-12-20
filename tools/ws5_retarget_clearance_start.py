"""Try clearance-first shared Gorget fitting from the archived P18j slider fields."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import block_diag, csr_matrix, hstack, vstack

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_native_endpoint import dense_grid
from ws5_retarget_audit import audit
from ws5_retarget_contact_feasibility import PoseWitnesses, projected_rows
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


STEPS = 5
BOX = 1.6
STEP_BOX = .6
EDGE_MARGIN = .0001


def patch_mask(u, v, failed_edges, locked, groups):
    patch = np.zeros_like(locked)
    patch[np.r_[u[failed_edges], v[failed_edges]]] = True
    for _ in range(3):
        connected = patch[u] | patch[v]
        patch[np.r_[u[connected], v[connected]]] = True
    for group in groups:
        if patch[group].any():
            patch[group] = True
    return patch & ~locked


def peak_and_rms(motion):
    lengths = np.linalg.norm(motion, axis=-1)
    return float(lengths.max()), float(np.sqrt(np.mean(lengths**2, axis=-1)).max())


def direction(basis, contact, contact_gap, edges, edge_gap, x, strict_contacts, step_box=STEP_BOX):
    """Minimize edge slack under contact tangent rows and pose travel bounds."""
    c = contact @ basis
    e = edges @ basis
    occupied = np.diff(basis.indptr) > 0
    local_basis = basis[occupied]
    rows = vstack((c, e, local_basis, -local_basis), format="csr")
    current = local_basis @ x
    c_slack = csr_matrix((np.full(len(contact_gap), -1.),
                         (np.arange(len(contact_gap)), np.zeros(len(contact_gap)))),
                        shape=(rows.shape[0], 1))
    idx = np.arange(len(edge_gap)) + len(contact_gap)
    e_slack = csr_matrix((np.full(len(idx), -1.), (idx, np.zeros(len(idx)))),
                        shape=(rows.shape[0], 1))
    upper = np.minimum(BOX, current + step_box)
    lower = np.maximum(-BOX, current - step_box)
    rhs = np.r_[c @ x - contact_gap, e @ x - edge_gap, upper, -lower]
    # The secondary coefficient penalty keeps nonessential slider changes at zero.
    variables = basis.shape[1]
    result = linprog(
        np.r_[np.full(2 * variables, 1e-6), 1., 5.],
        A_ub=hstack((rows, -rows, e_slack, c_slack), format="csr"), b_ub=rhs,
        bounds=[(0., 2.)] * (2 * variables) + [(0., None), (0., 0. if strict_contacts else None)],
        method="highs", options={"time_limit": 25.})
    return result


def run(probe, folder, seed, output, refine_from=None):
    started = perf_counter()
    steps, step_box, edge_margin = (3, .15, .003) if refine_from else (STEPS, STEP_BOX, EDGE_MARGIN)
    identity, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, morph, stack = probe.Metrics, probe.MorphEngine, probe.MorphEngine.stack_weighted_deltas
    sg, _, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        feasibility.pose_context(state, probe))
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    guards = state["capture"]["guards"]
    panels = dict(guards=guards, midpoints=midpoints(guards), quarterpoints=midpoints(guards, (.25, .75)))
    schedule = sum(panels.values(), [])
    names = list(morph.read_osd(str(seed))[1])
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Ineligible seed field")
    fields = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, seed)
    if any(np.any(fields[n][locked] != disk[n][locked])
           or np.any(fields[n][freeze, 0] != disk[n][freeze, 0]) for n in names):
        raise ValueError("P18j seed changes protected coordinates")
    def poses(solution):
        return np.asarray([sg.verts + stack(solution, p["weights"], sg.verts)
                           for p in schedule], dtype=float)

    start = poses(fields)
    rest_length = np.linalg.norm(rest[u] - rest[v], axis=1)
    cap = np.maximum(rest_length + 4., np.maximum(4., 3. * np.maximum(rest_length, .25)))
    edge_gap = np.linalg.norm(start[:, u] - start[:, v], axis=-1) - cap
    failed_edges = (edge_gap > 0.).any(axis=0)
    patch = patch_mask(u, v, failed_edges, locked, groups)
    basis, index = movement_map(schedule, names, fields, locked | ~patch, freeze, groups, True)
    nonzero = np.flatnonzero(np.diff(basis.indptr))
    pose_ids = np.arange(start[0].size).reshape(start[0].shape)
    available = basis[nonzero]
    sample_ok = (samples @ patch.astype(float)) > 0.
    sample_ok &= np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    z = oracle["rest_body_z"]
    sample_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][sample_ok]
    touched = patch[u] | patch[v]
    touched_edges = np.flatnonzero(touched)
    x = np.zeros(len(index))
    if refine_from:
        warm = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, refine_from)
        x = np.array([(warm[names[s]][vertices, axis] - fields[names[s]][vertices, axis]).mean()
                      for vertices, axis, s in index])
        error = np.abs(start + (basis @ x).reshape(start.shape) - poses(warm)).max()
        if error > 2e-5:
            raise ValueError(f"Warm fit differs from shared basis by {error:.6f}u")
    current = start + (basis @ x).reshape(start.shape)
    contexts = []
    material = samples[sample_ok]
    for p, posed, warm_pose in zip(schedule, start, current):
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, p["weights"], body.base_verts), body.base_tri_arr)
        dense = bool(refine_from and p["pose_key"] in ("BustierXL@1", "PlusOnBaphomet@1"))
        pose_samples, pose_z = material, sample_z
        if dense:
            faces = tris[oracle["tri_ok"] & patch[tris].any(axis=1)]
            ids, bary = dense_grid(rest, faces, [posed, warm_pose], spacing=.4)
            ids, bary = ids[len(rest):], bary[len(rest):]
            extra = csr_matrix((bary.ravel(), (np.repeat(np.arange(len(ids)), 3), ids.ravel())),
                               shape=(len(ids), len(rest)))
            pose_samples = vstack((material, extra), format="csr")
            pose_z = np.r_[sample_z, extra @ z]
        ctx = PoseWitnesses(m, surface, rest_surface, rest, tris, pose_samples, pose_z,
                            oracle, scoring, posed, u, v, cap)
        # Preserve the seed floor. Give the two diagnosed contacts a small buffer.
        q, _ = ctx.forward(posed)
        ctx.target = np.minimum(q["signed_dist"], .003 if dense else -ctx.eps)
        if dense:
            ctx.reverse_margin = .006
            ctx.reverse_limit[ctx.reverse_limit <= ctx.eps] = -.003
        contexts.append(ctx)
    def judge(panel):
        return [probe.judge_snapshot(sg, posed.astype(sg.verts.dtype), ctx.surface, rest_surface,
                                     oracle, scoring, p["pose_key"])
                for posed, ctx, p in zip(panel, contexts, schedule)]

    ref_scores = judge(start)
    for i, score in enumerate(ref_scores[:len(guards)]):
        if any(score[k] for k in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts")):
            raise ValueError(f"P18j clearance failed to reproduce at {schedule[i]['pose_key']}")
    print(f"P18j clearance reproduced on {len(guards)} guards. Patch: {patch.sum()} vertices.", flush=True)
    report = dict(capture=identity["run"], seed=str(seed), patch_vertices=np.flatnonzero(patch).tolist(),
                  seed_over_limit_edges=np.flatnonzero(failed_edges).tolist(), variables=len(index),
                  seed_support_expansion=sum(int((np.any(fields[n] != 0, axis=1)
                                                  & ~np.any(disk[n] != 0, axis=1)).sum()) for n in names),
                  warm_start=str(refine_from) if refine_from else None,
                  settings=dict(iterations=steps, coordinate_box=BOX, step_box=step_box,
                                edge_margin=edge_margin), trials=[])
    # Global pose coordinate indices keep every constraint tied to the same fields.
    options = []
    edge_cuts, edge_rhs = [], []
    for i in range(steps + 1):
        contact_blocks, contact_gaps, edge_blocks, edge_gaps, violations = [], [], [], [], []
        for ctx, posed in zip(contexts, current):
            rows, gaps, _, info = ctx.build(posed, pose_ids, posed)
            contact_blocks.append(vstack(rows[:2], format="csr"))
            contact_gaps.extend(gaps[:2])
            violations.append(info)
            # Every edge reachable by the patch is included near the ceiling.
            vec = posed[u[touched_edges]] - posed[v[touched_edges]]
            length = np.linalg.norm(vec, axis=1)
            use = (length > cap[touched_edges] - 2. * np.sqrt(3.) * step_box)
            e = touched_edges[use]
            normals = vec[use] / np.maximum(length[use, None], 1e-12)
            edge_blocks.append(projected_rows(np.c_[pose_ids[u[e]], pose_ids[v[e]]],
                                              np.c_[normals, -normals], posed.size))
            edge_gaps.extend(length[use] - cap[e] + edge_margin)
        max_edge = max(x["max_edge"] for x in violations)
        contact_hits = sum(x["forward_count"] + x["reverse_count"] for x in violations)
        travel = peak_and_rms(current - start)
        row = dict(iteration=i, max_edge_excess=max_edge, contact_witnesses=contact_hits,
                   peak=travel[0], rms=travel[1],
                   poses=dict(zip((p["pose_key"] for p in schedule), violations)))
        report["trials"].append(row)
        if i:
            options.append((x.copy(), row))
        if i == steps or (max_edge <= 0 and contact_hits == 0):
            break
        edge_cuts.append(block_diag(edge_blocks, format="csr"))
        edge_rhs.append(np.asarray(edge_gaps) - edge_cuts[-1] @ (basis @ x))
        edge = vstack(edge_cuts, format="csr")
        gap = np.concatenate(edge_rhs) + edge @ (basis @ x)
        contact = block_diag(contact_blocks, format="csr")
        result = direction(basis, contact, np.concatenate(contact_gaps), edge, gap, x, True, step_box)
        if result.status == 2:
            result = direction(basis, contact, np.concatenate(contact_gaps), edge, gap, x, False, step_box)
        row.update(lp_status=int(result.status), lp_message=result.message)
        if not result.success:
            break
        n = len(index)
        x = result.x[:n] - result.x[n:2*n]
        displacement = np.zeros(start.size)
        displacement[nonzero] = available @ x
        current = start + displacement.reshape(start.shape)
        row.update(lp_edge_slack=float(result.x[-2]), lp_contact_slack=float(result.x[-1]))
        print(f"Update {i + 1}/{steps}  edge slack {result.x[-2]:.4f}u  contact slack {result.x[-1]:.4f}u",
              flush=True)
        output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")

    # Prefer joint feasibility, then the lowest contact count near the stretch gate.
    passing_budget = [(x, row) for x, row in options
                      if row["peak"] <= feasibility.MAX_MOVE and row["rms"] <= feasibility.MAX_RMS]
    selected = sorted(passing_budget, key=lambda item: (
        item[1]["max_edge_excess"] > .005,
        item[1]["contact_witnesses"] if item[1]["max_edge_excess"] <= .005 else item[1]["max_edge_excess"]))
    report.update(panels={}, poses={}, individual_sliders={})
    report["seed_scores"] = dict(zip((p["pose_key"] for p in schedule), ref_scores))
    if selected:
        x, chosen = selected[0]
        delta = np.zeros((len(names), len(rest), 3))
        for value, (vertices, axis, slider) in zip(x, index):
            delta[slider, vertices, axis] = value
        artifact = output.with_name("p18j_diagnostic.osd")
        decoded = fit.serialize(fields, delta, names, state["block_map"], cloth["xf"], morph, artifact)
        posed = poses(decoded)
        scores = judge(posed)
        report.update(artifact=artifact.name, selected_iteration=chosen["iteration"],
                      travel=dict(zip(("peak", "rms"), peak_and_rms(posed - start))),
                      locked_drift=max(float(np.abs(decoded[n][locked] - fields[n][locked]).max(initial=0.))
                                       for n in names),
                      frozen_x_drift=max(float(np.abs(decoded[n][freeze, 0] - fields[n][freeze, 0]).max(initial=0.))
                                         for n in names),
                      new_support_rows=sum(int((np.any(decoded[n] != 0, axis=1)
                                                & ~np.any(fields[n] != 0, axis=1)).sum()) for n in names))
        contact_keys = ("pen_confirmed", "pen_tris", "body_poke")
        geometry_keys = ("spike_verts", "fold_tris", "crush", "smear", "float_n", "mid_cross")
        for p, seed_score, score, before, after in zip(schedule, ref_scores, scores, start, posed):
            new = geometry(m, rest, after, tris, u, v, valid)
            old = geometry(m, rest, before, tris, u, v, valid)
            ids = {k: np.flatnonzero(new[k] & ~old[k]).tolist() for k in new}
            report["poses"][p["pose_key"]] = dict(score=score, new_geometry=ids,
                                                 new_contact=[k for k in contact_keys if score[k] > seed_score[k]],
                                                 geometry_regressions=[k for k in geometry_keys if score[k] > seed_score[k]])
        for label, panel in panels.items():
            rows = [report["poses"][p["pose_key"]] for p in panel]
            score = [r["score"] for r in rows]
            report["panels"][label] = dict(
                peak=max(x["worst_edge_stretch"] for x in score),
                over_4=sum(x["worst_edge_stretch"] > 4. for x in score),
                contact_poses=sum(any(x[k] for k in contact_keys) for x in score),
                body_poke=sum(x["body_poke"] for x in score),
                regressed_contact_poses=sum(bool(r["new_contact"]) for r in rows))
        for name in names:
            masks = [geometry(m, rest, sg.verts + f[name], tris, u, v, valid) for f in (fields, decoded)]
            report["individual_sliders"][name] = {
                k: np.flatnonzero(mask & ~masks[0][k]).tolist() for k, mask in masks[1].items()}
        report.update(audit(probe, state, sg, schedule, names, fields, decoded))
    report["clearance_stretch_pass"] = bool(report["panels"]) and all(
        not (p["over_4"] or p["contact_poses"]) for p in report["panels"].values())
    report["joint_pass"] = (report["clearance_stretch_pass"] and report["fixed_fields_exact"]
                            and report["h9b_travel_pass"]
                            and report["locked_drift"] == 0.
                            and report["frozen_x_drift"] <= 2e-5 and report["new_support_rows"] == 0
                            and report["travel"]["peak"] <= feasibility.MAX_MOVE
                            and report["travel"]["rms"] <= feasibility.MAX_RMS)
    report["geometry_pass"] = (bool(report["poses"])
                               and not any(record["geometry_regressions"] or any(record["new_geometry"].values())
                                           for record in report["poses"].values())
                               and not report["p18j_geometry"]["slider_regressions"]
                               and not report["h9b_geometry"]["slider_regressions"]
                               and not any(report["h9b_geometry"]["new_occurrences"].values()))
    report["seconds"] = perf_counter() - started
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for name, row in report["panels"].items():
        print(f"{name:14} peak {row['peak']:.4f}u  over 4u {row['over_4']:2}  contact poses {row['contact_poses']:2}")
    if selected:
        print(f"H9b travel {report['h9b_travel']['peak']:.4f}u  RMS {report['h9b_travel']['rms']:.4f}u")
    print(f"Joint gate {'PASS' if report['joint_pass'] else 'NO-GO'}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--refine-from", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(ws5_cached.load_probe(), args.capture, args.seed, args.output, args.refine_from)
