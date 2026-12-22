"""Experiment B: one cached Gorget surface restoration from the verified trim."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import vstack

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_retarget_audit as audit
import ws5_slider_fit as fit
from ws5_retarget_contact_feasibility import PoseWitnesses
from ws5_retarget_energy import GarmentEnergy
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


CAPTURE = "ws5_probe_20261220_004511_939_p34188"
TRIM_SHA = "da6736bea730052cf45012fab95056be21356fcf68eb5634130b21bfe2559eef"
DEFECTS = ("spike", "fold", "smear", "crush")
CONTACT = ("pen_confirmed", "pen_tris", "body_poke")
EXPECTED = dict(contact=dict.fromkeys(CONTACT, 0), spikes=0, peak=3.999902,
                introduced=dict(zip(DEFECTS, (0, 2139, 5503, 310))))


def read_capture(folder, probe, verify_zaps):
    zap_check = {}

    def verify_inputs(identity):
        fingerprint = identity["fingerprint"]
        if (identity["run"] != CAPTURE or identity["target"]["shape"] != "Gorget"
                or fingerprint["hash"] != "e90cfdd86898"
                or fingerprint["engine_hash"] != "f77997c4f6dc" or fingerprint["judge_version"] != "1.4"):
            raise ValueError("Unexpected Gorget capture identity")
        current = cache.dependencies(probe, identity["target"])
        if verify_zaps:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                actual = current["assets"].get(path)
                if prior and actual and actual != prior:
                    zap_check.update(path=path, expected=actual)
                    current["assets"][path] = prior
        ws5_cached.check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, raw = cache.read_bundle(folder / "replay_cache", verify_inputs)
    if zap_check:
        ws5_cached.verify_zaps(probe, identity["target"], raw, **zap_check)
    state = cache.restore(raw, probe)
    return identity, state


def changes(reference, scores):
    return {pose: {key: np.flatnonzero(after["masks"][key] & ~reference[pose]["masks"][key]).tolist()
                   for key in DEFECTS}
            for pose, after in scores.items()}


def summarize(scores, introduced):
    worst = max(scores, key=lambda pose: scores[pose]["peak"])
    return dict(contact={key: sum(row["judge"][key] for row in scores.values()) for key in CONTACT},
                spikes=sum(row["judge"]["spike_verts"] for row in scores.values()),
                peak=scores[worst]["peak"], worst_pose=worst, worst_edge=scores[worst]["edge"],
                introduced={key: sum(len(row[key]) for row in introduced.values()) for key in DEFECTS})


def control_matches(actual):
    return {key: round(actual[key], 6) if key == "peak" else actual[key]
            for key in EXPECTED} == EXPECTED and actual["peak"] <= 4.


def decide(before, after, new_ids, sliders, protections):
    reasons = []
    if any(after["contact"].values()) or after["spikes"]:
        reasons.append("contact or spikes")
    if not np.isfinite(after["peak"]) or after["peak"] > 4.:
        reasons.append("stretch above 4u or invalid")
    old, new = before["introduced"], after["introduced"]
    if (sum(new[k] for k in DEFECTS[1:]) >= sum(old[k] for k in DEFECTS[1:])
            or any(new[k] > old[k] for k in DEFECTS)):
        reasons.append("H9b-relative defects did not improve")
    if any(ids for row in new_ids.values() for ids in row.values()):
        reasons.append("new defect identities versus trim")
    if sliders:
        reasons.append("individual slider regressions")
    reasons.extend(protections)
    return reasons


def rank_patch(tris, edges, groups, vertex_count, introduced):
    counts = np.zeros(len(tris), dtype=int)
    for masks in introduced.values():
        counts[masks["fold"]] += 2
        counts[masks["smear"]] += 1
    ranked = np.argsort(-counts, kind="stable")[:24]
    ranked = ranked[counts[ranked] > 0]
    patch = np.zeros(vertex_count, dtype=bool)
    patch[tris[ranked]] = True
    expand_patch(patch, edges, groups)
    return patch, {int(face): int(counts[face]) for face in ranked}


def expand_patch(patch, edges, groups):
    """Grow one topological ring from the seeds, then include coupled groups."""
    u, v = edges
    incident = patch[u] | patch[v]
    patch[np.r_[u[incident], v[incident]]] = True
    for group in groups:
        if patch[group].any():
            patch[group] = True


def shared_basis(schedule, names, disk, trim, locked, freeze, groups, patch):
    blocked = locked | ~patch
    frozen = freeze.copy()
    for group in groups:
        blocked[group] = blocked[group].any()
        frozen[group] = frozen[group].any()
    supported = {name: np.where(np.any(disk[name] != 0, axis=1)[:, None], trim[name], 0.)
                 for name in names}
    return movement_map(schedule, names, supported, blocked, frozen, groups, True)


def clean_faces(masks, tris):
    return ~(masks["fold"] | masks["smear"] | masks["crush"] | masks["spike"][tris].any(axis=1))


def energy_terms(energy, verts):
    shape, ds = energy.shape(verts)
    bending, db = energy.bending(verts)
    return shape + .20 * bending, ds + .20 * db


def solve_step(gradient, rows, limits, *, primal_feasibility_tolerance=None):
    options = dict(time_limit=30.)
    if primal_feasibility_tolerance is not None:
        options["primal_feasibility_tolerance"] = primal_feasibility_tolerance
    return linprog(gradient, A_ub=vstack(rows, format="csr") if rows else None,
                   b_ub=np.concatenate(limits) if rows else None, bounds=(-.03, .03),
                   method="highs", options=options)


def check_fields(disk, trim, decoded, names, locked, freeze, groups, patch):
    fixed = set(decoded) == set(disk) and all(
        np.array_equal(decoded[k], disk[k]) for k in disk if k not in names)
    drift = dict(lock=0., frozen_x=0., group=0., outside_patch=0.)
    reasons = [] if fixed else ["fixed fields changed"]
    if set(decoded) != set(disk) or any(not np.isfinite(field).all() for field in decoded.values()):
        return reasons + ["invalid decoded fields"], drift, fixed
    for name in names:
        delta = decoded[name].astype(float) - disk[name]
        drift["lock"] = max(drift["lock"], float(np.abs(delta[locked]).max(initial=0.)))
        drift["frozen_x"] = max(drift["frozen_x"], float(np.abs(delta[freeze, 0]).max(initial=0.)))
        drift["outside_patch"] = max(drift["outside_patch"], float(
            np.abs(decoded[name].astype(float) - trim[name])[~patch].max(initial=0.)))
        for group in groups:
            drift["group"] = max(drift["group"], float(np.abs(delta[group] - delta[group[0]]).max()))
        support = np.any(disk[name] != 0, axis=1) & np.any(trim[name] != 0, axis=1)
        if np.any(decoded[name][~support]):
            reasons.append(f"new support in {name}")
    for key, value in drift.items():
        if value > (fit.ROUNDTRIP_TOL if key == "group" else 0.):
            reasons.append(f"protected coordinate drift: {key}")
    return reasons, drift, fixed


class PanelScorer:
    def __init__(self, state, probe, context, panel):
        self.probe, self.panel = probe, panel
        self.sg, _, _, self.rest_surface, self.oracle, self.edges = context[:6]
        self.scoring = state["scoring"]
        self.rest, self.tris = self.sg.verts.astype(float), self.sg.tris
        m, body = probe.Metrics, state["body"]
        self.valid = m.tri_areas(self.rest, self.tris) > m.TRI_MIN_AREA
        stack = probe.MorphEngine.stack_weighted_deltas
        self.surfaces = [m.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, p["weights"], body.base_verts),
            body.base_tri_arr) for p in panel]

    def poses(self, fields):
        stack = self.probe.MorphEngine.stack_weighted_deltas
        return [self.sg.verts + stack(fields, p["weights"], self.sg.verts) for p in self.panel]

    def masks(self, verts):
        return geometry(self.probe.Metrics, self.rest, verts.astype(float), self.tris, *self.edges, self.valid)

    def score(self, poses):
        m = self.probe.Metrics
        u, v = self.edges
        l0 = np.linalg.norm(self.rest[u] - self.rest[v], axis=1)
        scores = {}
        for spec, posed, surface in zip(self.panel, poses, self.surfaces, strict=True):
            if not np.isfinite(posed).all():
                raise ValueError("Nonfinite posed geometry")
            key = spec["pose_key"]
            row = self.probe.judge_snapshot(self.sg, posed, surface, self.rest_surface,
                                            self.oracle, self.scoring, key)
            verts = posed.astype(float)
            l1 = np.linalg.norm(verts[u] - verts[v], axis=1)
            bad = np.flatnonzero((l1 > m.SPIKE_MIN_LEN) &
                                 (l1 > m.SPIKE_MIN_RATIO * np.maximum(l0, m.SPIKE_REST_FLOOR)))
            edge = None
            if len(bad):
                index = bad[np.argmax((l1 - l0)[bad])]
                edge = [int(u[index]), int(v[index])]
            scores[key] = dict(judge=row, peak=row["worst_edge_stretch"], edge=edge, masks=self.masks(posed))
        return scores

    def sliders(self, fields, names):
        m = self.probe.Metrics
        return {name: dict(masks=self.masks(self.sg.verts + fields[name]),
                           peak=m.count_bad_edges(self.rest, self.sg.verts + fields[name], *self.edges)[1])
                for name in names}


def witness_constraints(scorer, context, starts, basis, patch):
    samples, oracle = context[2], context[4]
    u, v = scorer.edges
    sample_ok = (samples @ patch.astype(float) > 0.) & np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    z = oracle["rest_body_z"]
    local_z = np.r_[z, (z[u] + z[v]) * .5, z[scorer.tris].mean(axis=1)][sample_ok]
    length = np.linalg.norm(scorer.rest[u] - scorer.rest[v], axis=1)
    cap = np.maximum(length + 4., np.maximum(4., 3. * np.maximum(length, .25)))
    ids = np.arange(scorer.rest.size).reshape(scorer.rest.shape)
    rows, limits = [], []
    for i, (pose, surface) in enumerate(zip(starts, scorer.surfaces)):
        witness = PoseWitnesses(scorer.probe.Metrics, surface, scorer.rest_surface, scorer.rest,
                                scorer.tris, samples[sample_ok], local_z, oracle, scorer.scoring,
                                pose, u, v, cap)
        blocks, gaps, _, _ = witness.build(pose, ids, pose)
        pose_basis = basis[i * pose.size:(i + 1) * pose.size]
        for block, gap in zip(blocks, gaps):
            projected = block @ pose_basis
            live = np.diff(projected.indptr) > 0
            rows.append(projected[live])
            limits.append(np.maximum(0., -gap[live]))
    return rows, limits


def evaluate_energy(local, preserved, poses, slider_displacement, coefficient):
    value = .5 * float(coefficient @ coefficient) + float(np.sum(slider_displacement**2))
    gradient = np.zeros((len(poses) + len(slider_displacement), *poses[0].shape))
    for i, (pose, clean) in enumerate(zip(poses, preserved)):
        current, derivative = energy_terms(local, pose)
        keep, keep_derivative = energy_terms(clean, pose)
        value += current + keep
        gradient[i] = derivative + keep_derivative
    gradient[len(poses):] = 2. * slider_displacement
    return value, gradient


def slider_regressions(before, after):
    new_ids = changes(before, after)
    return {name: dict(new_ids=ids, before=before[name]["peak"], after=after[name]["peak"])
            for name, ids in new_ids.items()
            if any(ids.values()) or after[name]["peak"] > before[name]["peak"] + 1e-6}


def energy_models(scorer, starts, baseline, patch, report, local_face_selector=None):
    incident = patch[scorer.tris].any(axis=1)
    original = scorer.valid & incident
    local_faces = (original if local_face_selector is None
                   else local_face_selector(report, scorer, starts, incident, original))
    local = GarmentEnergy(scorer.rest, scorer.tris[local_faces])
    preserved = [GarmentEnergy(pose, scorer.tris[original & clean_faces(row["masks"], scorer.tris)], stiffness=12.)
                 for pose, row in zip(starts, baseline.values())]
    return local, preserved


def screen(capture, control, output, probe, verify_zaps, report, *, solver=None, patch_experiment=None,
           diagnostic=None, local_face_selector=None, objective_solver=None):
    report["control_sha256"] = cache.digest(control)
    if report["control_sha256"] != TRIM_SHA:
        raise ValueError("Wrong trim SHA-256")
    identity, state = read_capture(capture, probe, verify_zaps)
    report.update(capture=identity["run"], fingerprint=identity["fingerprint"], scoring=state["scoring"])
    cache.verify(state, probe)
    context = feasibility.pose_context(state, probe)
    sg, locked, freeze, groups = context[0], *context[8:11]
    guards = state["capture"]["guards"]
    halves, quarters = midpoints(guards), midpoints(guards, (.25, .75))
    panel = [*guards, *halves, *quarters]
    if (len(guards), len(halves), len(quarters), len({p["pose_key"] for p in panel})) != (27, 20, 40, 87):
        raise ValueError("Unexpected scoring panel")
    cloth, morph = state["cloth"], probe.MorphEngine
    disk = cloth["fields"]
    names = sorted(morph.read_osd(str(control))[1])
    eligible = fit.eligible_fields(state, guards)
    if not names or not set(names) <= set(eligible):
        raise ValueError("Trim sliders must be a nonempty eligible subset")
    trim = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, control)
    scorer = PanelScorer(state, probe, context, panel)
    starts = scorer.poses(trim)
    h9b_poses = scorer.poses(disk)
    h9b, baseline = scorer.score(h9b_poses), scorer.score(starts)
    introduced = changes(h9b, baseline)
    before = summarize(baseline, introduced)
    report.update(expected_control=EXPECTED, control=before, control_ids_vs_h9b=introduced,
                  control_scores={pose: row["judge"] for pose, row in baseline.items()},
                  h9b=summarize(h9b, changes(h9b, h9b)))
    if not control_matches(before):
        raise ValueError("Decoded trim did not reproduce the documented control")
    slider_before = scorer.sliders(trim, names)
    report["control_sliders"] = {
        name: dict(peak=row["peak"], masks={k: np.flatnonzero(v).tolist() for k, v in row["masks"].items()})
        for name, row in slider_before.items()}
    control_issues, drift, _ = check_fields(disk, trim, trim, names, locked, freeze, groups,
                                            np.ones(len(sg.verts), dtype=bool))
    report["control_protected_drift"] = drift
    if control_issues:
        raise ValueError("Trim protection check: " + ", ".join(control_issues))

    report["status"] = "inconclusive"
    if patch_experiment is None:
        patch, ranked = rank_patch(scorer.tris, scorer.edges, groups, len(sg.verts), introduced)
        report["ranked_faces"] = ranked
    else:
        patch = patch_experiment.select(report, scorer, h9b_poses, starts, groups)
    patch &= ~locked
    report["patch"] = np.flatnonzero(patch).tolist()
    slider_specs = [dict(weights={name: 1.}) for name in names]
    basis, columns = shared_basis([*panel, *slider_specs], names, disk, trim, locked, freeze, groups, patch)
    if patch_experiment is not None:
        patch_experiment.record_support(report, scorer, starts, basis, patch)
    if not columns:
        raise ValueError("No supported restoration coefficients")
    local, preserved = energy_models(scorer, starts, baseline, patch, report, local_face_selector)
    rows, limits = witness_constraints(scorer, context, starts, basis, patch)
    if diagnostic is not None:
        diagnostic(local, preserved, starts, basis, rows, limits, scorer, report)
        report["status"] = "measured"
        return
    assess_decoded_objective = None
    if objective_solver is not None:
        coefficients, diagnostics, assess_decoded_objective = objective_solver(
            report, local, preserved, h9b_poses, starts, basis, rows, limits, scorer)
    elif solver is None:
        zero = np.zeros(len(columns))
        objective_before, gradient = evaluate_energy(
            local, preserved, starts, np.zeros((len(names), *sg.verts.shape)), zero)
        result = solve_step(basis.T @ gradient.ravel(), rows, limits)
        coefficients = result.x if result.success else None
        diagnostics = dict(status=int(result.status), message=result.message, objective_before=objective_before)
    else:
        coefficients, diagnostics = solver(local, preserved, starts, basis, rows, limits, scorer)
    report["solver"] = dict(**diagnostics, variables=len(columns),
                            constraint_rows=sum(row.shape[0] for row in rows))
    nonlinear = solver is not None or objective_solver is not None
    if nonlinear and diagnostics["status"] == "no_accepted_trial":
        report.update(status="rejected", reasons=[diagnostics["message"]])
        return
    if (coefficients is None or coefficients.shape != (len(columns),)
            or not np.isfinite(coefficients).all() or not np.any(coefficients)):
        message = diagnostics.get("message") if nonlinear else None
        raise ValueError(message or "Optimizer produced no valid nonzero proposal")

    correction = np.zeros((len(names), *sg.verts.shape))
    for value, (vertices, axis, slider) in zip(coefficients, columns):
        correction[slider, vertices, axis] = value
    proposal = output / "proposal.osd"
    decoded = fit.serialize(trim, correction, names, state["block_map"], cloth["xf"], morph, proposal)
    report["proposal_sha256"] = cache.digest(proposal)
    issues, drift, fixed = check_fields(disk, trim, decoded, names, locked, freeze, groups, patch)
    report.update(protected_drift=drift, fixed_fields_exact=fixed)
    if any(not np.isfinite(field).all() for field in decoded.values()):
        report.update(status="rejected", reasons=issues)
        return
    poses = scorer.poses(decoded)
    slider_motion = np.array([decoded[n].astype(float) - trim[n] for n in names])
    if not np.any(slider_motion):
        raise ValueError("Proposal rounded to unchanged trim")
    decoded_coefficients = np.array([slider_motion[slider, vertices, axis].mean()
                                     for vertices, axis, slider in columns])
    objective_after = evaluate_energy(local, preserved, poses, slider_motion, decoded_coefficients)[0]
    if nonlinear and (not np.isfinite(objective_after) or objective_after >= diagnostics["objective_before"]):
        issues.append("Decoded objective did not decrease")
    report["solver"]["objective_after"] = (
        objective_after if not nonlinear or np.isfinite(objective_after) else None)
    scored = scorer.score(poses)
    if assess_decoded_objective is not None:
        issues.extend(assess_decoded_objective(poses, objective_after, report["solver"]))
    if patch_experiment is not None:
        patch_experiment.record_decoded(report, scorer, starts, poses)
    candidate_ids = changes(h9b, scored)
    after = summarize(scored, candidate_ids)
    new_ids, cleared_ids = changes(baseline, scored), changes(scored, baseline)
    regressions = slider_regressions(slider_before, scorer.sliders(decoded, names))
    issues.extend(f"{key} regression at {pose}" for pose, row in scored.items() for key in ("float_n", "mid_cross")
                  if row["judge"][key] > baseline[pose]["judge"][key])
    reasons = decide(before, after, new_ids, regressions, issues)
    supported, _ = audit.supported_pre_stress(state, morph, context, eligible)
    comparison = audit.audit(probe, state, sg, panel, names, trim, decoded, seed_label="clearance_control",
                             replacement_start=supported)
    report.update(candidate=after, candidate_ids_vs_h9b=candidate_ids, new_ids_vs_trim=new_ids,
                  cleared_ids_vs_trim=cleared_ids, slider_regressions=regressions,
                  scores={p: row["judge"] for p, row in scored.items()},
                  audit=comparison, travel_reference="captured coupled supported pre-stress",
                  status="rejected" if reasons else "passed", reasons=reasons)


def main(*, solver=None, label="Experiment B", description=__doc__, patch_experiment=None, diagnostic=None,
         local_face_selector=None, objective_solver=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("capture", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("--verify-zaps", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True, help="Fresh run directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    probe = ws5_cached.load_probe()
    report = dict(status="blocked", reasons=[])
    try:
        options = {} if solver is None else {"solver": solver}
        if patch_experiment is not None:
            options["patch_experiment"] = patch_experiment
        if diagnostic is not None:
            options["diagnostic"] = diagnostic
        if local_face_selector is not None:
            options["local_face_selector"] = local_face_selector
        if objective_solver is not None:
            options["objective_solver"] = objective_solver
        screen(args.capture, args.control, args.output, probe, args.verify_zaps, report, **options)
    except (ValueError, OSError, RuntimeError, KeyError, np.linalg.LinAlgError) as exc:
        report["reasons"].append(str(exc))
    report.update(seconds=perf_counter() - started, peak_rss_bytes=probe.peak_working_set_bytes())
    (args.output / "screening.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    if report["status"] == "passed":
        (args.output / "proposal.osd").rename(args.output / "candidate.osd")
    print(f"{label} {report['status']}. See {args.output / 'screening.json'}", flush=True)
    expected_status = "measured" if diagnostic is not None else "passed"
    return 0 if report["status"] == expected_status else 1


if __name__ == "__main__":
    raise SystemExit(main())
