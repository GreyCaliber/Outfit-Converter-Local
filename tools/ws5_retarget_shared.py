"""Bounded cached Gorget experiment in shared OSD slider coordinates."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

import ws5_cached
import ws5_feasibility as feasibility
import ws5_floor_gate as floor
import ws5_replay_cache as cache
import ws5_slider_fit as fit
import ws5_tucked_audit as tucked
from ws5_retarget_energy import DegenerateGeometry, GarmentEnergy, contact, unit
from ws5_retarget_feasibility import movement_map
from ws5_spike_relax import midpoints


EDGE_WEIGHT = 20.
BEND_WEIGHT = .002
SHAPE_WEIGHT = .001
CODEC_MARGIN = .0001


def geometry(m, rest, posed, tris, u, v, valid):
    spike = m.compute_spikes(rest, posed, eu=u, ev=v)
    high, low = m.deformation_scales(rest, posed, tris)
    return dict(spike=spike["spike_mask"], fold=m.compute_folds(
        rest, posed, tris, vert_dev=spike["vert_dev"])["fold_mask"],
        smear=valid & (high > m.SMEAR_ANISO * np.maximum(low, 1e-6)),
        crush=valid & (low < m.CRUSH_MIN_SCALE))


def reverse_witnesses(m, surface, posed, tris, rest, body_rest, oracle, scoring, *, near_margin=0.):
    """Refresh reverse pokes using the Judge's nearby-face and interior tests."""
    radius = float(scoring.get("poke_max_dist", m.DEFAULT_POKE_MAX_DIST))
    eps = float(scoring.get("eps", m.DEFAULT_VISIBILITY_EPS))
    corners = posed[tris]
    lo, hi = corners.min(axis=(0, 1)) - radius, corners.max(axis=(0, 1)) + radius
    rows = np.flatnonzero(((surface.verts >= lo) & (surface.verts <= hi)).all(axis=1)
                          & ~oracle["rest_body_poke"])
    points = surface.verts[rows]
    _, near = cKDTree(corners.mean(axis=1), balanced_tree=False).query(
        points, k=list(range(1, min(8, len(tris)) + 1)))
    ids = tris[near]
    cp, a, b, c = m.closest_points_on_triangles(
        points, posed[ids[:, :, 0]], posed[ids[:, :, 1]], posed[ids[:, :, 2]])
    bary = np.stack((a, b, c), axis=-1)
    normals = m.compute_face_normals(posed, tris)[near]
    gap = points[:, None] - cp
    signed = np.sum(gap * normals, axis=-1)
    hit = ((bary > .02).all(axis=-1)
           & (np.sum(surface.vert_normals[rows, None] * normals, axis=-1) > .25)
           & (signed > eps - near_margin) & (np.linalg.norm(gap, axis=-1) < radius))
    if scoring.get("exclude_overhang", True):
        z = np.sum(rest[ids, 2] * bary, axis=-1)
        hit &= np.abs(body_rest[rows, 2, None] - z) <= float(
            scoring.get("overhang_dz", m.DEFAULT_OVERHANG_DZ))
    return rows, near, ids, bary, normals, signed, hit


def run(probe, folder, witness, output, steps, *, score_only=False):
    identity, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, morph = probe.Metrics, probe.MorphEngine
    sg, _, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        feasibility.pose_context(state, probe))
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    guards = state["capture"]["guards"]
    panels = dict(guards=guards, midpoints=midpoints(guards), quarters=midpoints(guards, (.25, .75)))
    schedule = sum(panels.values(), [])
    names = list(morph.read_osd(str(witness))[1])
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Witness includes ineligible sliders")
    reference = dict(disk)
    previous = json.loads((witness.parent / "gorget.json").read_text(encoding="utf-8"))
    retained = previous["pre_stress_shared"]["retained_nonempty_disk_fields"]
    for name in names:
        if name in retained:
            continue
        field = state["completed_pre"][name].copy()
        field[locked] = disk[name][locked]
        field[freeze, 0] = disk[name][freeze, 0]
        field[~np.any(disk[name] != 0, axis=1)] = 0.
        reference[name] = field
    initial = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, witness)
    matrix, index = movement_map(schedule, names, disk, locked, freeze, groups, True)
    x = np.array([(initial[names[s]][ids, axis] - reference[names[s]][ids, axis]).mean()
                  for ids, axis, s in index])
    diagonal = np.maximum(np.asarray(matrix.power(2).sum(axis=0)).ravel(), 1.)
    stack = morph.stack_weighted_deltas
    def poses(fields):
        return np.array([sg.verts + stack(fields, p["weights"], sg.verts) for p in schedule])

    anchor, baseline, witness_poses = map(poses, (reference, disk, initial))
    projected = anchor + (matrix @ x).reshape(anchor.shape)
    projection_error = float(np.abs(projected - witness_poses).max())
    if projection_error > 2e-5:
        raise ValueError(f"Witness cannot be reconstructed in shared coordinates: {projection_error}")
    rest_len = np.linalg.norm(rest[u] - rest[v], axis=1)
    ceiling = np.maximum(rest_len + 4., np.maximum(4., 3. * np.maximum(rest_len, .25))) - CODEC_MARGIN
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    energy = GarmentEnergy(rest, tris[valid])
    ref = state["capture"]["ref"]
    ref_surface = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    sub, _ = tucked._submasks(sg.verts, tris, rest_surface, ref_surface, samples, m, eps=.05)
    bleed_lock = locked & sub["rest_tri_bleed"] & ~sub["rest_vert"]
    allowed = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    eligible = allowed & ((samples @ (~locked).astype(float)) > 0)
    sample_rows = np.flatnonzero(eligible)
    samples = samples[eligible]
    z = oracle["rest_body_z"]
    sample_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][eligible]
    eps = float(scoring.get("eps", m.DEFAULT_VISIBILITY_EPS))
    overhang = float(scoring.get("overhang_dz", m.DEFAULT_OVERHANG_DZ))
    active_tris = tris[oracle["tri_ok"]]
    def forward(posed, surface):
        q = m.query_signed_distance(samples @ posed, surface, eps=eps)
        eligible = np.ones(len(sample_rows), dtype=bool)
        if scoring.get("exclude_overhang", True):
            eligible &= np.abs(rest_surface.tri_centers[q["nearest_tri"], 2] - sample_z) <= overhang
        return q, eligible

    def reverse(posed, surface):
        return reverse_witnesses(m, surface, posed, active_tris, rest, rest_surface.verts, oracle, scoring)

    controls = []
    for i, p in enumerate(schedule):
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, p["weights"], body.base_verts), body.base_tri_arr)
        q, _ = forward(baseline[i], surface)
        rows, _, _, _, _, depth, hit = reverse(baseline[i], surface)
        reverse_base = np.zeros(len(surface.verts))
        reverse_base[rows] = np.max(np.where(hit, depth, 0.), axis=1)
        score = probe.judge_snapshot(sg, baseline[i], surface, rest_surface, oracle, scoring, p["pose_key"])
        archived = state["scores"].get(p["pose_key"], {}).get("h9b_disk")
        if i < len(guards) and (archived is None or any(
                abs(value - archived[key]) > 1e-5 for key, value in score.items())):
            raise ValueError(f"H9b score replay mismatch on {p['pose_key']}")
        controls.append((surface, np.minimum(q["signed_dist"], 0.), reverse_base, score,
                         geometry(m, rest, baseline[i], tris, u, v, valid)))
    print(f"Controls reproduced across {len(guards)} guards. Scoring {len(schedule)} shared poses.", flush=True)

    def measure(posed, derivative):
        gradient = np.zeros_like(posed)
        records = []
        for i, current in enumerate(posed):
            surface, target, reverse_base, _, base_geometry = controls[i]
            q, eligible = forward(current, surface)
            signed = q["signed_dist"]
            deficit = np.where(eligible, np.maximum(target - signed, 0.), 0.)
            forward_cost = .5 * (deficit @ deficit)
            rows, _, ids, bary, normals, depth, hit = reverse(current, surface)
            reverse_gap = np.where(hit, np.maximum(depth - reverse_base[rows, None], 0.), 0.)
            reverse_cost = .5 * np.sum(reverse_gap**2)
            edge = current[u] - current[v]
            direction, length = unit(edge)
            excess = np.maximum(length.ravel() - ceiling, 0.)
            problems = geometry(m, rest, current, tris, u, v, valid)
            new = {key: np.flatnonzero(mask & ~base_geometry[key]) for key, mask in problems.items()}
            arap, arap_grad = energy.shape(current)
            bend, bend_grad = energy.bending(current)
            loss = (forward_cost + reverse_cost + .5 * EDGE_WEIGHT * (excess @ excess)
                    + SHAPE_WEIGHT * arap + BEND_WEIGHT * bend)
            # Use H9b local edge vectors as recovery references for new geometry defects.
            spike_edges = np.isin(u, new["spike"]) | np.isin(v, new["spike"])
            faces = tris[np.unique(np.concatenate([new[k] for k in ("fold", "smear", "crush")]))]
            left = np.r_[u[spike_edges], faces.ravel()]
            right = np.r_[v[spike_edges], faces[:, [1, 2, 0]].ravel()]
            geometry_error = current[left] - current[right] - (baseline[i, left] - baseline[i, right])
            loss += .05 * np.sum(geometry_error**2)
            records.append(dict(pose=schedule[i]["pose_key"], loss=float(loss),
                                forward_cost=float(forward_cost), reverse_cost=float(reverse_cost),
                                excess=float(excess.max()), geometry={k: len(z) for k, z in new.items()}))
            if derivative:
                g = gradient[i]
                active = deficit > 0.
                if active.any():
                    points = (samples @ current)[active]
                    near = q["nearest_tri"][active]
                    face = surface.tris[near]
                    corners = surface.verts[face]
                    _, a, b, c = m.closest_points_on_triangles(
                        points, corners[:, None, 0], corners[:, None, 1], corners[:, None, 2])
                    normal = np.einsum("pi,pij->pj", np.column_stack(
                        (a.ravel(), b.ravel(), c.ravel())), surface.vert_normals[face])
                    bad = np.linalg.norm(normal, axis=1) < 1e-8
                    normal[bad] = surface.face_normals[near[bad]]
                    normal, _ = unit(normal)
                    _, forward_gradient = contact(
                        current, samples[active], points, normal, signed[active], target[active])
                    g += forward_gradient
                reverse_active = reverse_gap > 0.
                reverse_gradient = -reverse_gap[reverse_active, None] * normals[reverse_active]
                np.add.at(g, ids[reverse_active].ravel(),
                          (bary[reverse_active, :, None] * reverse_gradient[:, None]).reshape(-1, 3))
                edge_grad = EDGE_WEIGHT * excess[:, None] * direction
                np.add.at(g, u, edge_grad)
                np.add.at(g, v, -edge_grad)
                np.add.at(g, left, .1 * geometry_error)
                np.add.at(g, right, -.1 * geometry_error)
                g += SHAPE_WEIGHT * arap_grad + BEND_WEIGHT * bend_grad
        return sum(row["loss"] for row in records), gradient, records

    def travel(posed, origin):
        distance = np.linalg.norm(posed - origin, axis=-1)
        return dict(peak=float(distance.max()), rms=float(np.sqrt(np.mean(distance**2, axis=-1)).max()))

    artifact = output.with_name("diagnostic.osd")
    if score_only:
        report = json.loads(output.read_text(encoding="utf-8"))
        if report["capture"] != identity["run"] or report.get("passed"):
            raise ValueError("Expected an unfinished report from this capture")
        decoded = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, artifact)
    else:
        report = dict(capture=identity["run"], projection_error=projection_error, trials=[],
                      settings=dict(accepted_step_budget=steps, retries=3, radius=.08,
                                    edge_weight=EDGE_WEIGHT, shape_weight=SHAPE_WEIGHT,
                                    bend_weight=BEND_WEIGHT), floor_vertices=np.flatnonzero(bleed_lock).tolist())
        current = projected
        radius = .08
        for iteration in range(steps):
            loss, gradient, records = measure(current, True)
            if iteration == 0:
                report["initial"] = dict(loss=loss, poses=records)
            accepted = False
            direction = -(matrix.T @ gradient.ravel()) / diagonal
            for _ in range(3):
                step = (matrix @ direction).reshape(anchor.shape)
                alpha = radius / max(np.linalg.norm(step, axis=-1).max(), 1e-12)
                trial_x = x + alpha * direction
                trial = anchor + (matrix @ trial_x).reshape(anchor.shape)
                move = travel(trial, anchor)
                if move["peak"] > feasibility.MAX_MOVE - CODEC_MARGIN or move["rms"] > feasibility.MAX_RMS - CODEC_MARGIN:
                    report["trials"].append(dict(radius=radius, accepted=False, budget=move))
                    radius *= .5
                    continue
                try:
                    trial_loss, _, trial_rows = measure(trial, False)
                except DegenerateGeometry:
                    report["trials"].append(dict(radius=radius, accepted=False, degenerate=True))
                    radius *= .5
                    continue
                predicted = -float(np.sum(gradient * (trial - current)))
                accepted = trial_loss < loss and predicted > 0. and (loss - trial_loss) >= .05 * predicted
                report["trials"].append(dict(radius=radius, accepted=bool(accepted), loss=trial_loss,
                                             predicted=predicted, poses=trial_rows))
                if accepted:
                    x, current = trial_x, trial
                    radius = min(.16, radius * 1.25)
                    break
                radius *= .5
            output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
            print(f"Iteration {iteration + 1}/{steps}  merit {loss:.2f}  accepted {accepted}", flush=True)
            if not accepted:
                break

        delta = np.zeros((len(names), len(rest), 3))
        for value, (members, axis, s) in zip(x, index):
            delta[s, members, axis] = value
        # Keep the diagnostic export clearly marked unless every gate passes.
        decoded = fit.serialize(reference, delta, names, state["block_map"], cloth["xf"], morph, artifact)
    candidate = poses(decoded)
    support_changes = sum(int(np.any((decoded[n] != 0) & ~np.any(disk[n] != 0, axis=1)[:, None], axis=1).sum())
                          for n in names)
    decoded_delta = np.array([decoded[n] - reference[n] for n in names])
    group_error = max((float(np.abs(decoded_delta[:, group] - decoded_delta[:, group[:1]]).max())
                       for group in groups), default=0.)
    protection = dict(support_changes=support_changes, group_error=group_error,
                      fixed_fields_exact=all(np.array_equal(f, disk[n]) for n, f in decoded.items()
                                             if n not in names),
                      locked_drift=float(np.abs(candidate[:, locked] - baseline[:, locked]).max(initial=0.)),
                      locked_field_drift=max(float(np.abs(decoded[n][locked] - disk[n][locked]).max(initial=0.))
                                             for n in names),
                      frozen_x_drift=max(float(np.abs(decoded[n][freeze, 0] - disk[n][freeze, 0]).max(initial=0.))
                                         for n in names))
    report.update(protections=protection, anchor_travel=travel(candidate, anchor),
                  h9b_travel=travel(candidate, baseline), poses={}, individual_sliders={})
    floor_state = dict(state, capture=dict(state["capture"], guards=schedule))
    check_floor, floor_stats = floor.make_floor_checker(bleed_lock, floor_state, probe, rest_surface, oracle, tris)
    panel_by_key = {r["pose_key"]: name for name, items in panels.items() for r in items}
    for i, p in enumerate(schedule):
        key = p["pose_key"]
        surface, _, reverse_base, base, base_geometry = controls[i]
        score = probe.judge_snapshot(sg, candidate[i], surface, rest_surface, oracle, scoring, key)
        masks = geometry(m, rest, candidate[i], tris, u, v, valid)
        new_geometry = {k: np.flatnonzero(mask & ~base_geometry[k]).tolist() for k, mask in masks.items()}
        old, old_ok = forward(baseline[i], surface)
        new, new_ok = forward(candidate[i], surface)
        worsened = new["confirmed"] & new_ok & (~(old["confirmed"] & old_ok)
                                               | (new["signed_dist"] < old["signed_dist"] - 1e-5))
        body_ids, _, _, _, _, depth, hit = reverse(candidate[i], surface)
        reverse_new = body_ids[np.any(hit & (depth > reverse_base[body_ids, None] + 1e-5), axis=1)]
        over = np.flatnonzero(np.linalg.norm(candidate[i, u] - candidate[i, v], axis=1) > ceiling + CODEC_MARGIN)
        issues = check_floor(key, candidate[i], score, base, travel(candidate[i], anchor[i])["rms"])
        failures = list(issues)
        # Judge exposes aggregate adaptive triangle counts only. Fail closed when
        # an unresolved hit could have moved between triangles.
        if score["pen_tris"]:
            failures.append("unverified_triangle_identity")
        if score["worst_edge_stretch"] > 4.:
            failures.append("stretch_ceiling")
        if worsened.any() or len(reverse_new):
            failures.append("contact_witnesses")
        if any(new_geometry.values()):
            failures.append("geometry_ids")
        report["poses"][key] = dict(panel=panel_by_key[key], baseline=base, decoded=score,
                                    issues=sorted(set(failures)), floor=floor_stats[key],
                                    over_limit_edge_ids=over.tolist(), new_geometry=new_geometry,
                                    new_or_worsened_material_samples=sample_rows[worsened].tolist(),
                                    new_or_worsened_body_vertices=reverse_new.tolist())
    for name in names:
        old = sg.verts + disk[name]
        new = sg.verts + decoded[name]
        before = m.compute_distortion(rest, old, tris)
        after = m.compute_distortion(rest, new, tris)
        old_masks = geometry(m, rest, old, tris, u, v, valid)
        new_masks = geometry(m, rest, new, tris, u, v, valid)
        issues = [k for k in ("smear", "crush", "fold_tris", "spike_verts", "worst_edge_stretch")
                  if after[k] > before[k] + 1e-6]
        ids = {k: np.flatnonzero(mask & ~old_masks[k]).tolist() for k, mask in new_masks.items()}
        report["individual_sliders"][name] = dict(issues=issues, new_geometry=ids)
    report["passed"] = (not any(row["issues"] for row in report["poses"].values())
                        and not any(row["issues"] or any(row["new_geometry"].values())
                                    for row in report["individual_sliders"].values())
                        and protection["fixed_fields_exact"] and not protection["support_changes"]
                        and protection["locked_drift"] == 0. and protection["locked_field_drift"] == 0.
                        and protection["frozen_x_drift"] <= 2e-5
                        and protection["group_error"] <= 2e-5
                        and report["anchor_travel"]["peak"] <= feasibility.MAX_MOVE
                        and report["anchor_travel"]["rms"] <= feasibility.MAX_RMS
                        and report["h9b_travel"]["peak"] <= feasibility.MAX_MOVE
                        and report["h9b_travel"]["rms"] <= feasibility.MAX_RMS)
    if report["passed"]:
        artifact = artifact.replace(output.with_name("gorget_shadow.osd"))
    report["artifact"] = artifact.name
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for name in panels:
        rows = [r for r in report["poses"].values() if r["panel"] == name]
        print(f"{name:12} failed {sum(bool(r['issues']) for r in rows):2}/{len(rows):2}  "
              f"peak {max(r['decoded']['worst_edge_stretch'] for r in rows):.4f}u")
    print(f"Gorget {'PASS' if report['passed'] else 'NO-GO'}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("witness", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--steps", type=int, default=5)
    parser.add_argument("--score-only", action="store_true", help="Resume scoring an existing diagnostic OSD")
    args = parser.parse_args()
    if args.steps < 1:
        parser.error("--steps must be positive")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(ws5_cached.load_probe(), args.capture, args.witness, args.output, args.steps,
        score_only=args.score_only)
