"""Screen bounded rotation-invariant trim repairs on the coupled Gorget fit."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg import null_space
from scipy.optimize import linprog, minimize
from scipy.sparse import vstack

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_retarget_energy import DegenerateGeometry, GarmentEnergy
from ws5_retarget_contact_feasibility import PoseWitnesses
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


def run(capture, control, output, *, constrained=False, case=None, fractions=(1., .5, .25, .125),
        protected_faces=(), protected_poses=(), protected_bending=0., pin_pose=None,
        deviation_guard=None, protection_stiffness=12., smear_guard=None):
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(capture / "replay_cache")
    state = cache.restore(raw, probe)
    if state["capture"]["shape"] != "Gorget":
        raise ValueError("The tracked trim IDs are specific to Gorget")
    m, morph = probe.Metrics, probe.MorphEngine
    body, cloth, scoring = (state[k] for k in ("body", "cloth", "scoring"))
    sg, _, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        feasibility.pose_context(state, probe))
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    guards = state["capture"]["guards"]
    names = list(morph.read_osd(str(control))[1])
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Ineligible control fields")
    fields = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, control)
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    sliders = [dict(pose_key=name, weights={name: 1.}) for name in names]
    stack = morph.stack_weighted_deltas
    starts = [sg.verts + stack(fields, p["weights"], sg.verts) for p in panel]
    surfaces = [m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, p["weights"], body.base_verts),
                                       body.base_tri_arr) for p in panel]
    base_geometry = [geometry(m, rest, posed.astype(float), tris, u, v, valid) for posed in starts]
    slider_geometry = [geometry(m, rest, sg.verts + fields[n], tris, u, v, valid) for n in names]
    slider_stretch = [m.count_bad_edges(rest, sg.verts + fields[n], u, v)[1] for n in names]
    baseline_scores = [probe.judge_snapshot(sg, posed, surf, rest_surface, oracle, scoring, p["pose_key"])
                       for p, posed, surf in zip(panel, starts, surfaces)]
    contact_keys = ("pen_confirmed", "pen_tris", "body_poke")
    if any(any(q[k] for k in contact_keys) or q["worst_edge_stretch"] > 4 for q in baseline_scores):
        raise ValueError("Expected a clearance and stretch control")
    report = dict(capture=identity["run"], control=str(control), constrained=constrained,
                  protected_faces=protected_faces,
                  protected_poses=protected_poses,
                  protected_bending=protected_bending,
                  protection_stiffness=protection_stiffness,
                  pin_pose=pin_pose,
                  deviation_guard=deviation_guard,
                  smear_guard=smear_guard,
                  control_sha256=cache.digest(control), cases={})
    pose_ids = [i for i, p in enumerate(panel) if p["pose_key"].startswith("BustierXL@")
                and float(p["pose_key"].split("@")[1]) >= .8]
    protected_ids = [i for i, p in enumerate(panel) if p["pose_key"] in protected_poses]
    if len(protected_ids) != len(set(protected_poses)):
        raise ValueError("Unknown protected pose")
    pin = next((p["weights"] for p in panel if p["pose_key"] == pin_pose), None)
    if pin_pose is not None and pin is None:
        raise ValueError("Unknown pinned pose")
    if deviation_guard:
        guard_pose, vertex = deviation_guard
        guard_index = next(i for i, p in enumerate(panel) if p["pose_key"] == guard_pose)
        neighbors = np.r_[v[u == vertex], u[v == vertex]]
        if not len(neighbors):
            raise ValueError("Expected neighbors for the deviation guard")
    if smear_guard:
        smear_pose, face = smear_guard
        smear_index = next(i for i, p in enumerate(panel) if p["pose_key"] == smear_pose)
        corners = tris[face]
        local_face = np.array([[0, 1, 2]])

        def smear_margin(points):
            high, low = m.deformation_scales(rest[corners], points, local_face)
            return float((high - (m.SMEAR_ANISO - .02) * np.maximum(low, 1e-6))[0])
    cases = {"tip_532": ((532, 1317),), "tip_1931": ((1931, 871),),
             "both_tips": ((532, 1317), (1931, 871))}
    for label, pairs in cases.items():
        if case is not None and label != case:
            continue
        patch = np.zeros(len(rest), dtype=bool)
        patch[np.asarray(pairs).ravel()] = True
        adjacent = patch[u] | patch[v]
        patch[np.r_[u[adjacent], v[adjacent]]] = True
        for group in groups:
            if patch[group].any():
                patch[group] = True
        patch &= ~locked
        face_mask = valid & patch[tris].any(axis=1)
        # Include neighboring triangles so the hinge objective covers the patch boundary.
        a, b = m._shared_tri_edge_pairs(tris)
        adjacent_faces = face_mask[a] | face_mask[b]
        face_mask[np.r_[a[adjacent_faces], b[adjacent_faces]]] = True
        nondegenerate = np.logical_and.reduce([
            m.tri_areas(starts[i], tris) > 1e-4 for i in pose_ids])
        local_tris = tris[face_mask & valid & nondegenerate]
        energy = GarmentEnergy(rest, local_tris)
        training_ids = list(dict.fromkeys([*pose_ids, *protected_ids,
                                           *([guard_index] if deviation_guard else []),
                                           *([smear_index] if smear_guard else [])]))
        protected = {training_ids.index(i): GarmentEnergy(
            starts[i], tris[np.asarray(protected_faces, dtype=int)], stiffness=protection_stiffness)
            for i in (protected_ids or pose_ids)} if protected_faces else {}
        training = [panel[i] for i in training_ids] + sliders
        original = np.asarray([starts[i] for i in training_ids] + [sg.verts + fields[n] for n in names])
        matrix, index = movement_map(training, names, fields, locked | ~patch, freeze, groups, True)
        pinned_blocks = []
        if pin is not None:
            columns = {}
            for j, (vertices, axis, _) in enumerate(index):
                columns.setdefault((int(vertices[0]), axis), []).append(j)
            for ids in columns.values():
                weights = [pin.get(names[index[j][2]], 0.) for j in ids]
                if any(weights):
                    pinned_blocks.append((ids, null_space(np.asarray(weights)[None, :])))

        def project(x):
            if not pinned_blocks:
                return x
            value = x.copy()
            for ids, space in pinned_blocks:
                value[ids] = space @ (space.T @ x[ids])
            return value
        edge_i, edge_j = np.asarray(pairs).T
        result = report["cases"][label] = dict(vertices=np.flatnonzero(patch).tolist(),
                                              targeted_edges=pairs, trials=[])

        def objective(x):
            x = project(x)
            posed = original + (matrix @ x).reshape(original.shape)
            value = .5 * float(x @ x)
            derivative = np.zeros_like(posed)
            try:
                for i, pose in enumerate(posed[:len(pose_ids)]):
                    shape, ds = energy.shape(pose)
                    bend, db = energy.bending(pose)
                    vector = pose[edge_i] - pose[edge_j]
                    value += shape + .20 * bend + 4. * np.sum(vector**2)
                    derivative[i] = ds + .20 * db
                    np.add.at(derivative[i], edge_i, 8. * vector)
                    np.add.at(derivative[i], edge_j, -8. * vector)
                for i, preservation in protected.items():
                    keep, dk = preservation.shape(posed[i])
                    value += keep
                    derivative[i] += dk
                    if protected_bending:
                        bend, db = preservation.bending(posed[i])
                        value += protected_bending * bend
                        derivative[i] += protected_bending * db
            except DegenerateGeometry:
                return np.inf, np.zeros_like(x)
            if deviation_guard:
                i = training_ids.index(guard_index)
                motion = posed[i] - rest
                offset = motion[vertex] - motion[neighbors].mean(axis=0)
                length = np.linalg.norm(offset)
                excess = max(0., length - .7485)
                value += 5000. * excess**2
                gradient = (10000. * excess / max(1e-12, length)) * offset
                derivative[i, vertex] += gradient
                derivative[i, neighbors] -= gradient / len(neighbors)
            if smear_guard:
                i = training_ids.index(smear_index)
                points = posed[i, corners]
                excess = max(0., smear_margin(points))
                if excess:
                    value += 20000. * excess**2
                    for j, step in enumerate(np.eye(9).reshape(9, 3, 3) * 1e-5):
                        slope = (smear_margin(points + step) - smear_margin(points - step)) / 2e-5
                        derivative[i, corners[j // 3], j % 3] += 40000. * excess * slope
            # Penalize individual-slider displacement separately from the posed energy.
            change = posed[len(training_ids):] - original[len(training_ids):]
            value += float(np.sum(change**2))
            derivative[len(training_ids):] = 2. * change
            return value, project(matrix.T @ derivative.ravel() + x)

        zero = np.zeros(len(index))
        if constrained:
            panel_basis, panel_index = movement_map(panel, names, fields, locked | ~patch, freeze, groups, True)
            if [(g.tolist(), axis, n) for g, axis, n in panel_index] != [
                    (g.tolist(), axis, n) for g, axis, n in index]:
                raise ValueError("Panel and energy coordinates differ")
            sample_ok = (samples @ patch.astype(float) > 0.) & np.r_[
                oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
            z = oracle["rest_body_z"]
            local_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][sample_ok]
            length = np.linalg.norm(rest[u] - rest[v], axis=1)
            cap = np.maximum(length + 4., np.maximum(4., 3. * np.maximum(length, .25)))
            ids = np.arange(rest.size).reshape(rest.shape)
            matrices, limits = [], []
            for i, (pose, surf) in enumerate(zip(starts, surfaces)):
                witness = PoseWitnesses(m, surf, rest_surface, rest, tris, samples[sample_ok],
                                        local_z, oracle, scoring, pose, u, v, cap)
                rows, gaps, _, _ = witness.build(pose, ids, pose)
                pose_basis = panel_basis[i * rest.size:(i + 1) * rest.size]
                for block, gap in zip(rows, gaps):
                    projected = block @ pose_basis
                    live = np.diff(projected.indptr) > 0
                    matrices.append(projected[live])
                    limits.append(np.maximum(0., -gap[live]))
            opt = linprog(objective(zero)[1], A_ub=vstack(matrices, format="csr"), b_ub=np.concatenate(limits),
                          bounds=(-.03, .03), method="highs", options=dict(time_limit=30.))
            if not opt.success:
                result["optimizer"] = str(opt.message)
                output.write_text(json.dumps(report), encoding="utf-8")
                print(f"{label}: {opt.message}", flush=True)
                continue
        else:
            opt = minimize(objective, zero, jac=True, method="L-BFGS-B",
                           bounds=[(-.06, .06)] * len(index), options=dict(maxiter=65))
        step = project(opt.x)
        step *= min(1., .06 / max(1e-12, np.abs(step).max(initial=0.)))
        result.update(variables=len(index), objective_before=objective(zero)[0],
                      objective_after=objective(opt.x)[0], optimizer=str(opt.message))
        for fraction in fractions:
            delta = np.zeros((len(names), len(rest), 3))
            for value, (vertices, axis, slider) in zip(step * fraction, index):
                delta[slider, vertices, axis] = value
            artifact = output.parent / f"{label}_{fraction:g}.osd"
            decoded = fit.serialize(fields, delta, names, state["block_map"], cloth["xf"], morph, artifact)
            if any(np.any(decoded[n][locked] != disk[n][locked])
                   or np.any(decoded[n][freeze, 0] != disk[n][freeze, 0])
                   or np.any(np.any(decoded[n] != 0, axis=1) & ~np.any(disk[n] != 0, axis=1))
                   or any(np.abs((decoded[n][g] - disk[n][g])
                                 - (decoded[n][g[0]] - disk[n][g[0]])).max() > fit.ROUNDTRIP_TOL
                          for g in groups) for n in names):
                raise ValueError(f"Candidate changes a protected coordinate or support: {artifact}")
            trial = dict(fraction=fraction, artifact=artifact.name, poses={}, sliders={})
            result["trials"].append(trial)
            for p, surf, old, start_pose in zip(panel, surfaces, base_geometry, starts):
                pose = sg.verts + stack(decoded, p["weights"], sg.verts)
                score = probe.judge_snapshot(sg, pose, surf, rest_surface, oracle, scoring, p["pose_key"])
                masks = geometry(m, rest, pose.astype(float), tris, u, v, valid)
                trial["poses"][p["pose_key"]] = dict(
                    score=score, introduced={k: np.flatnonzero(mask & ~old[k]).tolist() for k, mask in masks.items()},
                    cleared={k: np.flatnonzero(old[k] & ~mask).tolist() for k, mask in masks.items()},
                    peak_travel=float(np.linalg.norm(pose - start_pose, axis=1).max()),
                    target_lengths=np.linalg.norm(pose[edge_i] - pose[edge_j], axis=1).tolist())
            for j, n in enumerate(names):
                pose = sg.verts + decoded[n]
                masks = geometry(m, rest, pose, tris, u, v, valid)
                trial["sliders"][n] = dict(
                    introduced={k: np.flatnonzero(mask & ~slider_geometry[j][k]).tolist() for k, mask in masks.items()},
                    stretch_regression=bool(m.count_bad_edges(rest, pose, u, v)[1] > slider_stretch[j] + 1e-6))
            checks = list(trial["poses"].values())
            trial["peak_stretch"] = max(x["score"]["worst_edge_stretch"] for x in checks)
            trial["contact"] = {k: sum(x["score"][k] for x in checks) for k in contact_keys}
            trial["introduced"] = {k: sum(len(x["introduced"][k]) for x in checks) for k in base_geometry[0]}
            trial["cleared"] = {k: sum(len(x["cleared"][k]) for x in checks) for k in base_geometry[0]}
            trial["regressed_sliders"] = [n for n, x in trial["sliders"].items()
                                          if x["stretch_regression"] or any(x["introduced"].values())]
            trial["other_pose_regressions"] = [
                p["pose_key"] for p, prior, after in zip(panel, baseline_scores, checks)
                if any(after["score"][k] > prior[k] for k in ("float_n", "mid_cross"))]
            trial["pass"] = (trial["peak_stretch"] <= 4. and not any(trial["contact"].values())
                             and not any(trial["introduced"].values()) and not trial["regressed_sliders"]
                             and not trial["other_pose_regressions"] and trial["cleared"]["spike"] > 0
                             and (pin_pose is None
                                  or trial["poses"][pin_pose]["peak_travel"] <= fit.ROUNDTRIP_TOL))
            output.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")
            print(f"{label} {fraction:g}: {trial['peak_stretch']:.6f}u, "
                  f"contact {sum(trial['contact'].values())}, spikes cleared {trial['cleared']['spike']}, "
                  f"new geometry {sum(trial['introduced'].values())}, "
                  f"slider regressions {len(trial['regressed_sliders'])}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--constrained", action="store_true",
                        help="Include contact and stretch tangent rows before exact decoded acceptance")
    parser.add_argument("--case", choices=("tip_532", "tip_1931", "both_tips"))
    parser.add_argument("--fractions", type=float, nargs="+", default=(1., .5, .25, .125))
    parser.add_argument("--protect-face", type=int, action="append", default=[],
                        help="Add a rotation-invariant term relative to control geometry on a tracked face")
    parser.add_argument("--protect-pose", action="append", default=[],
                        help="Apply tracked face preservation at an explicit panel pose")
    parser.add_argument("--protected-bending", type=float, default=0.,
                        help="Weight for preserving dihedrals between the tracked faces")
    parser.add_argument("--pin-pose", help="Preserve the complete decoded geometry of one panel pose")
    parser.add_argument("--deviation-guard", nargs=2, metavar=("POSE", "VERTEX"),
                        help="Penalize crossing the fold-localization threshold on a tracked vertex")
    parser.add_argument("--protection-stiffness", type=float, default=12.)
    parser.add_argument("--smear-guard", nargs=2, metavar=("POSE", "FACE"),
                        help="Penalize crossing the anisotropy threshold on a tracked face")
    args = parser.parse_args()
    if any(not 0. < value <= 1. for value in args.fractions):
        parser.error("--fractions must lie in (0, 1]")
    if not np.isfinite(args.protected_bending) or args.protected_bending < 0.:
        parser.error("--protected-bending must be finite and nonnegative")
    if not np.isfinite(args.protection_stiffness) or args.protection_stiffness <= 0.:
        parser.error("--protection-stiffness must be finite and positive")
    if args.pin_pose and args.constrained:
        parser.error("--pin-pose is supported on the rotation-invariant optimizer")
    deviation_guard = (args.deviation_guard[0], int(args.deviation_guard[1])) if args.deviation_guard else None
    smear_guard = (args.smear_guard[0], int(args.smear_guard[1])) if args.smear_guard else None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(args.capture, args.control, args.output, constrained=args.constrained,
        case=args.case, fractions=args.fractions, protected_faces=args.protect_face,
        protected_poses=args.protect_pose, protected_bending=args.protected_bending,
        pin_pose=args.pin_pose, deviation_guard=deviation_guard,
        protection_stiffness=args.protection_stiffness, smear_guard=smear_guard)
