"""Repair local Gorget distortion in shared sliders while screening joint feasibility."""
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
from ws5_retarget_clearance_start import peak_and_rms
from ws5_retarget_contact_feasibility import PoseWitnesses, projected_rows
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


STEPS = 3
STEP = .05
BOX = .12
CONTACT_KEYS = ("pen_confirmed", "pen_tris", "body_poke")


def normals(points):
    a, b, c = points.reshape(-1, 3, 3).transpose(1, 0, 2)
    n = np.cross(b - a, c - a)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-10)


def difference_rows(ids, points, func, width):
    gradient = np.zeros_like(points)
    eps = 1e-5
    for axis in range(points.shape[1]):
        step = np.zeros(points.shape[1])
        step[axis] = eps
        gradient[:, axis] = (func(points + step) - func(points - step)) / (2. * eps)
    scale = np.maximum(np.linalg.norm(gradient, axis=1), .1)
    return projected_rows(ids, gradient / scale[:, None], width), func(points) / scale


def geometry_rows(m, rest, posed, seed, tris, ids, new, pair_a, pair_b, rest_normals, neighbors):
    """Linearize observed distortion witnesses in material coordinates."""
    rows, gaps = [], []
    local_triangles = np.arange(0, 3 * len(tris), 3)[:, None] + np.arange(3)
    for kind in ("smear", "crush"):
        selected = np.flatnonzero(new[kind])
        if not len(selected):
            continue
        corners = tris[selected]
        local = local_triangles[:len(corners)]
        r = rest[corners].reshape(-1, 3)
        def distortion(points):
            high, low = m.deformation_scales(r, points.reshape(-1, 3), local)
            if kind == "smear":
                return high - 3.98 * np.maximum(low, 1e-6)
            return .202 - low
        matrix, slack = difference_rows(ids[corners].reshape(-1, 9), posed[corners].reshape(-1, 9),
                                        distortion, posed.size)
        rows.append(matrix)
        gaps.append(slack)
    fold_ids = np.flatnonzero(new["fold"])
    if len(fold_ids):
        seed_normals, pose_normals = normals(seed[tris]), normals(posed[tris])
        valid = ((m.tri_areas(rest, tris) > m.TRI_MIN_AREA)
                 & (m.tri_areas(posed, tris) > 1e-4))
        valid_pairs = valid[pair_a] & valid[pair_b]
        pair_a, pair_b = pair_a[valid_pairs], pair_b[valid_pairs]
        before = np.sum(seed_normals[pair_a] * seed_normals[pair_b], axis=1)
        after = np.sum(pose_normals[pair_a] * pose_normals[pair_b], axis=1)
        affected = new["fold"][pair_a] | new["fold"][pair_b]
        smooth = np.sum(rest_normals[pair_a] * rest_normals[pair_b], axis=1) > .35
        selected = affected & (after < 0.) & (before > after) & (smooth | (before >= 0.))
        corners = np.c_[tris[pair_a[selected]], tris[pair_b[selected]]]
        if len(corners):
            goal = np.where(before[selected] >= 0., .005, -.16)
            def dihedral(points):
                return goal - np.sum(normals(points[:, :9]) * normals(points[:, 9:]), axis=1)
            matrix, slack = difference_rows(ids[corners].reshape(-1, 18),
                                            posed[corners].reshape(-1, 18), dihedral, posed.size)
            rows.append(matrix)
            gaps.append(slack)
        # A local flip against rest can also be triggered by a neighboring kink.
        flip = fold_ids[(np.sum(pose_normals[fold_ids] * rest_normals[fold_ids], axis=1) < -.1736)
                        & (np.sum(seed_normals[fold_ids] * rest_normals[fold_ids], axis=1) >= -.1736)]
        if len(flip):
            corners = tris[flip]
            def flip_gap(points):
                return -.16 - np.sum(normals(points) * rest_normals[flip], axis=1)
            matrix, slack = difference_rows(ids[corners].reshape(-1, 9), posed[corners].reshape(-1, 9),
                                            flip_gap, posed.size)
            rows.append(matrix)
            gaps.append(slack)
    displacement = posed - rest
    for vertex in np.flatnonzero(new["spike"]):
        nbr = neighbors.indices[neighbors.indptr[vertex]:neighbors.indptr[vertex+1]]
        if len(nbr):
            offset = displacement[vertex] - displacement[nbr].mean(axis=0)
            norm = np.linalg.norm(offset)
            n = offset / max(norm, 1e-10)
            weight = np.r_[1., np.full(len(nbr), -1. / len(nbr))]
            vertices = np.r_[vertex, nbr]
            rows.append(projected_rows(ids[vertices].reshape(1, -1),
                                       (weight[:, None] * n).reshape(1, -1), posed.size))
            gaps.append(np.array([norm - 2.48]))
    return (vstack(rows, format="csr"), np.concatenate(gaps)) if rows else (
        csr_matrix((0, posed.size)), np.zeros(0))


def optimize(basis, hard, gaps, shape, shape_gaps, current):
    hard = hard @ basis
    shape = shape @ basis
    move = basis[np.diff(basis.indptr) > 0]
    offset = move @ current
    rows = vstack((hard, shape, move, -move), format="csr")
    k = len(shape_gaps)
    idx = np.arange(k)
    slack = csr_matrix((-np.ones(k), (idx + len(gaps), idx)), shape=(rows.shape[0], k))
    rhs = np.r_[hard @ current - gaps, shape @ current - shape_gaps,
                np.minimum(BOX, offset + STEP), np.minimum(BOX, -offset + STEP)]
    n = basis.shape[1]
    objective = np.r_[np.full(2*n, .0001), np.ones(k)]
    return linprog(objective, A_ub=hstack((rows, -rows, slack), format="csr"),
                   b_ub=rhs, bounds=[(0., .25)] * (2*n) + [(0., None)] * k,
                   method="highs", options={"time_limit": 24.})


def run(probe, folder, p18j, control, control_report, output, *, edge_margin, recurring_patch=False, blend_from=None, fraction=.5):
    begun = perf_counter()
    identity, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    report_control = json.loads(control_report.read_text(encoding="utf-8"))
    if not report_control.get("clearance_stretch_pass", report_control["joint_pass"]) or identity["run"] != report_control["capture"]:
        raise ValueError("Expected the passing decoded control report for this capture")
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, morph, stack = probe.Metrics, probe.MorphEngine, probe.MorphEngine.stack_weighted_deltas
    sg, mean, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        feasibility.pose_context(state, probe))
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    names = list(morph.read_osd(str(control))[1])
    if not set(names) <= set(fit.eligible_fields(state, state["capture"]["guards"])):
        raise ValueError("Ineligible repair slider")
    reference = (disk if recurring_patch else
                 fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, p18j))
    fields = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, control)
    guards = state["capture"]["guards"]
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    schedule = [*panel, *(dict(pose_key="slider/" + n, weights={n: 1.}) for n in names)]
    def poses(solution):
        return np.asarray([sg.verts + stack(solution, p["weights"], sg.verts) for p in schedule], dtype=float)
    seed, start = poses(reference), poses(fields)
    base_geometry = [geometry(m, rest, posed, tris, u, v, valid) for posed in seed]
    pair_a, pair_b = m._shared_tri_edge_pairs(tris)
    rest_normals = normals(rest[tris])
    patch = np.zeros(len(rest), dtype=bool)
    targeted_faces = []
    if recurring_patch:
        counts = np.zeros(len(tris), dtype=int)
        for before, after in zip(base_geometry, start):
            after_masks = geometry(m, rest, after, tris, u, v, valid)
            counts += 2 * (after_masks["fold"] & ~before["fold"])
            counts += after_masks["smear"] & ~before["smear"]
        targeted_faces = [int(i) for i in np.argsort(-counts, kind="stable")[:24] if counts[i]]
        patch[tris[targeted_faces]] = True
        incident = patch[u] | patch[v]
        patch[np.r_[u[incident], v[incident]]] = True
        for group in groups:
            if patch[group].any():
                patch[group] = True
        patch &= ~locked
    else:
        patch[report_control["patch_vertices"]] = True
    editable_faces = patch[tris].any(axis=1)
    basis, index = movement_map(schedule, names, fields, locked | ~patch, freeze, groups, True)
    pose_ids = np.arange(start[0].size).reshape(start[0].shape)
    sample_ok = ((samples @ patch.astype(float)) > 0.) & np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    z = oracle["rest_body_z"]
    material = samples[sample_ok]
    sample_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][sample_ok]
    rest_length = np.linalg.norm(rest[u] - rest[v], axis=1)
    cap = np.maximum(rest_length + 4., np.maximum(4., 3. * np.maximum(rest_length, .25)))
    contexts = []
    for p, posed in zip(panel, start):
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, p["weights"], body.base_verts), body.base_tri_arr)
        dense = p["pose_key"] in ("BustierXL@1", "PlusOnBaphomet@1")
        pose_samples, pose_z = material, sample_z
        if dense:
            faces = tris[oracle["tri_ok"] & patch[tris].any(axis=1)]
            ids, bary = dense_grid(rest, faces, [posed], spacing=.4)
            ids, bary = ids[len(rest):], bary[len(rest):]
            extra = csr_matrix((bary.ravel(), (np.repeat(np.arange(len(ids)), 3), ids.ravel())),
                               shape=(len(ids), len(rest)))
            pose_samples, pose_z = vstack((material, extra), format="csr"), np.r_[sample_z, extra @ z]
        ctx = PoseWitnesses(m, surface, rest_surface, rest, tris, pose_samples, pose_z,
                            oracle, scoring, posed, u, v, cap)
        query, _ = ctx.forward(posed)
        ctx.target = np.minimum(query["signed_dist"], .003 if dense else -ctx.eps)
        if dense:
            ctx.reverse_margin = .005
            rows, _, _, _, _, depth, hits = ctx.reverse(posed)
            ctx.reverse_limit[:] = -.002
            ctx.reverse_limit[rows] = np.maximum(-.002, np.where(hits, depth, -.002).max(axis=1))
        contexts.append(ctx)

    report = dict(capture=identity["run"], variables=len(index), edge_margin=edge_margin,
                  targeted_faces=targeted_faces, patch_vertices=np.flatnonzero(patch).tolist(),
                  trials=[], candidates=[])
    current = np.zeros(len(index))
    candidates = []
    print(f"Screening {len(panel)} stacked poses and {len(names)} individual sliders.", flush=True)
    for n in range(STEPS + 1 if blend_from is None else 0):
        posed = start + (basis @ current).reshape(start.shape)
        hard, hard_gaps, shapes, shape_gaps, stats = [], [], [], [], []
        for i, pose in enumerate(posed):
            masks = geometry(m, rest, pose, tris, u, v, valid)
            new = {k: mask & ~base_geometry[i][k] for k, mask in masks.items()}
            local = (dict(spike=new["spike"] & patch, **{k: new[k] & editable_faces
                          for k in ("fold", "crush", "smear")}) if recurring_patch else new)
            row, gap = geometry_rows(m, rest, pose, seed[i], tris, pose_ids, local,
                                     pair_a, pair_b, rest_normals, mean)
            shapes.append(row)
            shape_gaps.append(gap)
            info = dict(defects={k: int(v.sum()) for k, v in new.items()})
            if i < len(panel):
                rows, residuals, _, measure = contexts[i].build(pose, pose_ids, pose)
                hard.append(vstack(rows, format="csr"))
                hard_gaps.extend([residuals[0], residuals[1], residuals[2] + edge_margin])
                info.update(measure)
            else:
                hard.append(csr_matrix((0, pose.size)))
            stats.append(info)
        exact_contact = sum(x.get("forward_count", 0) + x.get("reverse_count", 0) for x in stats)
        edge_gap = max(x.get("max_edge", 0.) for x in stats)
        defects = sum(sum(x["defects"].values()) for x in stats)
        report["trials"].append(dict(iteration=n, exact_contact_witnesses=exact_contact,
                                     edge_gap=edge_gap, defects=defects))
        if n:
            candidates.append((current.copy(), n, edge_gap, exact_contact, defects))
        if n == STEPS or (defects == 0 and edge_gap == 0. and not exact_contact):
            break
        result = optimize(basis, block_diag(hard, format="csr"), np.concatenate(hard_gaps),
                          block_diag(shapes, format="csr"), np.concatenate(shape_gaps), current)
        report["trials"][-1].update(lp_status=int(result.status), lp_message=result.message)
        if not result.success:
            print(f"Update {n + 1}: linearized constraints did not yield a direction.", flush=True)
            break
        size = len(index)
        current = result.x[:size] - result.x[size:2*size]
        report["trials"][-1]["linear_slack"] = float(result.x[2*size:].sum())
        print(f"Update {n + 1}/{STEPS}: {defects} new geometry occurrences before update.", flush=True)

    ranked = sorted(candidates, key=lambda x: (x[2] > 5e-5, x[3] > 0, x[4], x[2], x[3]))
    # The two best sampled results get independent decoded Judge scores.
    finalists = [(x, iteration) for x, iteration, _, _, _ in ranked[:2]]
    if blend_from:
        endpoint = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, blend_from)
        report.update(blend_from=str(blend_from), blend_fraction=fraction)
        finalists = [(None, "blend")]
    for x, iteration in finalists:
        if x is None:
            delta = np.array([fraction * (endpoint[name] - fields[name]) for name in names])
        else:
            delta = np.zeros((len(names), len(rest), 3))
            for value, (vertices, axis, slider) in zip(x, index):
                delta[slider, vertices, axis] = value
        artifact = output.with_name(f"diagnostic_{iteration}.osd")
        decoded = fit.serialize(fields, delta, names, state["block_map"], cloth["xf"], morph, artifact)
        after = poses(decoded)
        out = dict(iteration=iteration, artifact=artifact.name, poses={}, individual_sliders={})
        for i, (p, pose) in enumerate(zip(schedule, after)):
            g = geometry(m, rest, pose, tris, u, v, valid)
            new = {k: np.flatnonzero(v & ~base_geometry[i][k]).tolist() for k,v in g.items()}
            key = p["pose_key"]
            if i < len(panel):
                score = probe.judge_snapshot(sg, pose.astype(sg.verts.dtype), contexts[i].surface,
                                             rest_surface, oracle, scoring, key)
                out["poses"][key] = dict(score=score, new_geometry=new)
            else:
                out["individual_sliders"][key] = new
        poses_report = list(out["poses"].values())
        out["peak_stretch"] = max(row["score"]["worst_edge_stretch"] for row in poses_report)
        out["contacts"] = sum(sum(row["score"][k] for k in CONTACT_KEYS) for row in poses_report)
        out["pose_geometry"] = {k: sum(len(row["new_geometry"][k]) for row in poses_report)
                                for k in base_geometry[0]}
        out["slider_geometry"] = {k: sum(len(row[k]) for row in out["individual_sliders"].values())
                                  for k in base_geometry[0]}
        out["seed_travel"] = peak_and_rms(after[:len(panel)] - seed[:len(panel)])
        errors = [decoded[name] - fields[name] for name in names]
        out["locked_drift"] = max(float(np.abs(e[locked]).max(initial=0.)) for e in errors)
        out["frozen_x_drift"] = max(float(np.abs(e[freeze, 0]).max(initial=0.)) for e in errors)
        out["group_drift"] = max((float(np.abs(e[group] - e[group[0]]).max())
                                  for e in errors for group in groups), default=0.)
        out["new_support"] = sum(int((np.any(decoded[n] != 0, axis=1)
                                       & ~np.any(fields[n] != 0, axis=1)).sum()) for n in names)
        audit_label = "repair_seed" if recurring_patch else "p18j"
        out.update(audit(probe, state, sg, panel, names, fields if recurring_patch else reference,
                         decoded, seed_label=audit_label))
        out["clearance_stretch_pass"] = out["peak_stretch"] <= 4. and out["contacts"] == 0
        out["joint_pass"] = (out["clearance_stretch_pass"] and out["fixed_fields_exact"]
                             and out["h9b_travel_pass"]
                             and out["locked_drift"] == 0. and out["frozen_x_drift"] <= 2e-5
                             and out["group_drift"] <= 2e-5 and not out["new_support"]
                             and out["seed_travel"][0] <= feasibility.MAX_MOVE
                             and out["seed_travel"][1] <= feasibility.MAX_RMS)
        out["geometry_pass"] = all(
            not any(out[k]["new_occurrences"].values()) and not out[k]["slider_regressions"]
            for k in (audit_label + "_geometry", "h9b_geometry"))
        report["candidates"].append(out)
        print(f"Decoded {iteration}  stretch {out['peak_stretch']:.5f}u  contacts {out['contacts']}  "
              f"H9b travel {out['h9b_travel']['peak']:.4f}u  joint gate {out['joint_pass']}",
              flush=True)
    report["seconds"] = perf_counter() - begun
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("p18j", type=Path, nargs="?")
    parser.add_argument("control", type=Path)
    parser.add_argument("control_report", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--edge-margin", type=float, default=.0025)
    parser.add_argument("--recurring-patch", action="store_true",
                        help="Use H9b as the geometry reference and target recurrent defects")
    parser.add_argument("--blend-from", type=Path, help="Score a blend from the control to this decoded OSD")
    parser.add_argument("--fraction", type=float, default=.5)
    args = parser.parse_args()
    if not 0. < args.fraction <= 1.:
        parser.error("--fraction must be in (0, 1]")
    if args.recurring_patch == (args.p18j is not None):
        parser.error("Specify either a P18j reference OSD or --recurring-patch")
    if args.edge_margin < 0.:
        parser.error("--edge-margin must be nonnegative")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(ws5_cached.load_probe(), args.capture, args.p18j, args.control, args.control_report, args.output,
        edge_margin=args.edge_margin, recurring_patch=args.recurring_patch,
        blend_from=args.blend_from, fraction=args.fraction)
