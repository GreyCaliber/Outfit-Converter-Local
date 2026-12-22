"""Replay shrinking fractions of the saved rejected Gorget direction."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

import ws5_gorget_restoration as restoration
from ws5_retarget_energy import DegenerateGeometry, GarmentEnergy


PROPOSAL_SHA = "903f5f612255ff451b0c13eac193a917cf389ee1e00c4dafdddd13ffb9d5733b"
DENOMINATORS = (2, 4, 8, 16, 32, 64, 128, 256)


def geometry_rows(scorer, poses):
    return {spec["pose_key"]: dict(masks=scorer.masks(pose))
            for spec, pose in zip(scorer.panel, poses, strict=True)}


def float_ids(scorer, poses):
    metrics, scoring, oracle = scorer.probe.Metrics, scorer.scoring, scorer.oracle
    eps = float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    contact_r = float(scoring.get("contact_r", metrics.DEFAULT_CONTACT_R))
    margin = float(scoring.get("float_margin", metrics.DEFAULT_FLOAT_MARGIN))
    near = np.flatnonzero(oracle["vert_ok"] & (oracle["rest_dist"] <= contact_r))
    rest_signed = oracle["rest_signed"][near]
    result = {}
    # The frozen Judge's float mask depends only on signed distances for these
    # eligible rest-near rows. Its signed-distance query processes rows independently.
    for spec, pose, surface in zip(scorer.panel, poses, scorer.surfaces, strict=True):
        signed = metrics.query_signed_distance(pose[near], surface, eps=eps)["signed_dist"]
        result[spec["pose_key"]] = near[(signed - rest_signed) > margin].tolist()
    return result


def assert_float_parity(floats, scored):
    if any(len(ids) != scored[pose]["judge"]["float_n"] for pose, ids in floats.items()):
        raise ValueError("Vertex-only float counts disagreed with the full Judge")


def float_changes(reference, candidate):
    return {pose: dict(before=len(reference[pose]), after=len(ids),
                       added=sorted(set(ids) - set(reference[pose])),
                       cleared=sorted(set(reference[pose]) - set(ids)))
            for pose, ids in candidate.items() if ids != reference[pose]}


def geometry_diagnostics(h9b, baseline, candidate):
    introduced = restoration.changes(h9b, candidate)
    totals = {key: sum(len(row[key]) for row in introduced.values()) for key in restoration.DEFECTS}
    return dict(introduced_vs_h9b=totals, new_ids_vs_trim=restoration.changes(baseline, candidate),
                cleared_ids_vs_trim=restoration.changes(candidate, baseline))


def screen(capture, control, proposal, output, probe, verify_zaps, report):
    report["control_sha256"] = restoration.cache.digest(control)
    report["direction_sha256"] = restoration.cache.digest(proposal)
    if report["control_sha256"] != restoration.TRIM_SHA or report["direction_sha256"] != PROPOSAL_SHA:
        raise ValueError("Wrong saved trim or rejected proposal SHA-256")
    identity, state = restoration.read_capture(capture, probe, verify_zaps)
    report.update(capture=identity["run"], fingerprint=identity["fingerprint"], scoring=state["scoring"])
    restoration.cache.verify(state, probe)
    context = restoration.feasibility.pose_context(state, probe)
    sg, locked, freeze, groups = context[0], *context[8:11]
    guards = state["capture"]["guards"]
    halves, quarters = restoration.midpoints(guards), restoration.midpoints(guards, (.25, .75))
    panel = [*guards, *halves, *quarters]
    if (len(guards), len(halves), len(quarters), len({spec["pose_key"] for spec in panel})) != (27, 20, 40, 87):
        raise ValueError("Unexpected scoring panel")
    cloth, morph, mapping = state["cloth"], probe.MorphEngine, state["block_map"]
    disk = cloth["fields"]
    names = sorted(morph.read_osd(str(control))[1])
    eligible = restoration.fit.eligible_fields(state, guards)
    if not names or not set(names) <= set(eligible):
        raise ValueError("Trim sliders must be a nonempty eligible subset")
    trim = restoration.fit.decode_fields(disk, names, mapping, cloth["xf"], morph, control)
    rejected = restoration.fit.decode_fields(disk, names, mapping, cloth["xf"], morph, proposal)
    direction = np.array([rejected[name].astype(float) - trim[name] for name in names])
    if not np.isfinite(direction).all() or not np.any(direction):
        raise ValueError("Saved direction must be finite and nonzero")

    scorer = restoration.PanelScorer(state, probe, context, panel)
    starts = scorer.poses(trim)
    h9b, baseline = geometry_rows(scorer, scorer.poses(disk)), scorer.score(starts)
    introduced = restoration.changes(h9b, baseline)
    before = restoration.summarize(baseline, introduced)
    report["control"] = before
    if not restoration.control_matches(before):
        raise ValueError("Decoded trim did not reproduce the documented control")
    baseline_float = float_ids(scorer, starts)
    assert_float_parity(baseline_float, baseline)
    slider_before = scorer.sliders(trim, names)

    patch, _ = restoration.rank_patch(scorer.tris, scorer.edges, groups, len(sg.verts), introduced)
    patch &= ~locked
    for name, fields, region in (("trim", trim, np.ones(len(sg.verts), dtype=bool)),
                                 ("saved proposal", rejected, patch)):
        issues, _, _ = restoration.check_fields(disk, trim, fields, names, locked, freeze, groups, region)
        if issues:
            raise ValueError(f"Decoded {name} protection check: {', '.join(issues)}")
    slider_specs = [dict(weights={name: 1.}) for name in names]
    _, columns = restoration.shared_basis([*panel, *slider_specs], names, disk, trim, locked, freeze, groups, patch)
    if not columns:
        raise ValueError("No supported restoration coefficients")
    incident = scorer.valid & patch[scorer.tris].any(axis=1)
    local = GarmentEnergy(scorer.rest, scorer.tris[incident])
    preserved = [GarmentEnergy(pose, scorer.tris[incident & restoration.clean_faces(row["masks"], scorer.tris)],
                               stiffness=12.) for pose, row in zip(starts, baseline.values(), strict=True)]
    energy_before, _ = restoration.evaluate_energy(local, preserved, starts, np.zeros_like(direction),
                                                   np.zeros(len(columns)))
    if not np.isfinite(energy_before):
        raise ValueError("Nonfinite trim objective")
    report.update(objective_before=energy_before, float_pose_count=len(baseline_float), trials=[],
                  status="inconclusive")
    supported = None
    best = None
    for divisor in DENOMINATORS:
        path = output / f"trial_1_{divisor}.osd"
        row = dict(divisor=divisor, scale=1. / divisor, artifact=path.name, status="rejected", reasons=[])
        report["trials"].append(row)
        try:
            decoded = restoration.fit.serialize(trim, direction / divisor, names, mapping, cloth["xf"], morph, path)
        except ValueError as exc:
            row["reasons"] = [str(exc)]
            continue
        row["sha256"] = restoration.cache.digest(path)
        issues, drift, fixed = restoration.check_fields(disk, trim, decoded, names, locked, freeze, groups, patch)
        row.update(protected_drift=drift, fixed_fields_exact=fixed)
        if any(not np.isfinite(field).all() for field in decoded.values()):
            row["reasons"] = issues
            continue
        poses = scorer.poses(decoded)
        if not np.isfinite(poses).all():
            row["reasons"] = [*issues, "Nonfinite decoded poses"]
            continue
        motion = np.array([decoded[name].astype(float) - trim[name] for name in names])
        if not np.any(motion):
            issues.append("Proposal rounded to unchanged trim")
        coefficients = np.array([motion[slider, vertices, axis].mean() for vertices, axis, slider in columns])
        try:
            energy, _ = restoration.evaluate_energy(local, preserved, poses, motion, coefficients)
        except DegenerateGeometry:
            energy = None
        if energy is None or not np.isfinite(energy):
            energy = None
        if energy is None or energy >= energy_before:
            issues.append("Decoded objective did not decrease")

        candidate = geometry_rows(scorer, poses)
        diagnostics = geometry_diagnostics(h9b, baseline, candidate)
        floats = float_ids(scorer, poses)
        changes = float_changes(baseline_float, floats)
        float_regressions = [pose for pose, change in changes.items() if change["after"] > change["before"]]
        issues.extend(f"float_n regression at {pose}" for pose in float_regressions)
        metrics = scorer.probe.Metrics
        peaks = {spec["pose_key"]: metrics.count_bad_edges(scorer.rest, pose.astype(float), *scorer.edges)[1]
                 for spec, pose in zip(panel, poses, strict=True)}
        worst = max(peaks, key=peaks.get)
        peak = float(peaks[worst])
        quick = dict(contact={}, spikes=sum(int(np.count_nonzero(r["masks"]["spike"])) for r in candidate.values()),
                     peak=peak, introduced=diagnostics["introduced_vs_h9b"])
        reasons = restoration.decide(before, quick, diagnostics["new_ids_vs_trim"], {}, issues)
        row.update(**diagnostics, objective_after=energy,
                   objective_reduction=None if energy is None else energy_before - energy,
                   peak_stretch=peak if np.isfinite(peak) else None, worst_stretch_pose=worst,
                   float_changes=changes, float_regressions=float_regressions,
                   full_judge=False, reasons=reasons)
        if reasons:
            continue

        scored = scorer.score(poses)
        assert_float_parity(floats, scored)
        after = restoration.summarize(scored, restoration.changes(h9b, scored))
        regressions = restoration.slider_regressions(slider_before, scorer.sliders(decoded, names))
        issues.extend(f"mid_cross regression at {pose}" for pose, item in scored.items()
                      if item["judge"]["mid_cross"] > baseline[pose]["judge"]["mid_cross"])
        reasons = restoration.decide(before, after, diagnostics["new_ids_vs_trim"], regressions, issues)
        if supported is None:
            supported, _ = restoration.audit.supported_pre_stress(state, morph, context, eligible)
        comparison = restoration.audit.audit(probe, state, sg, panel, names, trim, decoded,
                                             seed_label="clearance_control", replacement_start=supported)
        row.update(full_judge=True, candidate=after, slider_regressions=regressions, audit=comparison,
                   scores={pose: item["judge"] for pose, item in scored.items()},
                   status="rejected" if reasons else "passed", reasons=reasons)
        if not reasons and best is None:
            best = row
    report["status"] = "rejected" if best is None else "passed"
    if best is not None:
        report.update(selected_divisor=best["divisor"], candidate_sha256=best["sha256"])
        (output / best["artifact"]).rename(output / "candidate.osd")
        best["artifact"] = "candidate.osd"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("proposal", type=Path)
    parser.add_argument("--verify-zaps", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True, help="Fresh run directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    probe = restoration.ws5_cached.load_probe()
    started = perf_counter()
    report = dict(status="blocked", reasons=[])
    try:
        screen(args.capture, args.control, args.proposal, args.output, probe, args.verify_zaps, report)
    except (ValueError, OSError, RuntimeError, KeyError, np.linalg.LinAlgError) as exc:
        report["reasons"].append(str(exc))
    report.update(seconds=perf_counter() - started, peak_rss_bytes=probe.peak_working_set_bytes())
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Gorget direction {report['status']}. See {path}", flush=True)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
