"""Dual-reference geometry and travel checks for decoded Gorget diagnostics."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


def preserve_group_offsets(delta, support, locked, freeze, groups):
    """Project a field's displacement onto supported coupled translations."""
    for group in groups:
        if locked[group].any() or not support[group].all():
            delta[group] = 0.
            continue
        shift = delta[group].mean(axis=0)
        if freeze[group].any():
            shift[0] = 0.
        delta[group] = shift


def supported_pre_stress(state, morph, context, names, *, pre_fields=None, anchors=None):
    """Reconstruct the Step 1 reference and identify encodable disk fields."""
    locked, freeze, groups = context[8:11]
    cloth = state["cloth"]
    disk = cloth["fields"]
    pre = state["completed_pre"] if pre_fields is None else pre_fields
    anchors = disk if anchors is None else anchors
    supported = dict(anchors)

    def has_payload(field):
        local = morph.apply_xf_deltas(field, cloth["xf"], invert=True)
        return bool(len(morph.sparse_osd_from_dense(local)[0]))

    encodable = []
    for name in names:
        if not has_payload(disk[name]):
            continue
        encodable.append(name)
        field = pre[name].copy()
        field[locked] = anchors[name][locked]
        field[freeze, 0] = anchors[name][freeze, 0]
        support = np.any(disk[name] != 0, axis=1)
        field[~support] = 0.
        delta = field - anchors[name]
        preserve_group_offsets(delta, support, locked, freeze, groups)
        for group in groups:
            field[group] = anchors[name][group] + delta[group]
        if has_payload(field):
            supported[name] = field

    return supported, encodable


def pre_stress_travel(state, probe, context, panel, names, solutions):
    """Compare the complete capture and the Step 1 supported reference without changing gates."""
    sg, morph = context[0], probe.MorphEngine
    supported, _ = supported_pre_stress(state, morph, context, names)
    pre = state["completed_pre"]

    def posed(fields):
        return np.array([sg.verts + morph.stack_weighted_deltas(fields, g["weights"], sg.verts)
                         for g in panel], dtype=float)

    report = {}
    for label, reference in (("completed_pre", pre), ("step_1_supported", supported)):
        origin = posed(reference)
        results = {}
        for name, fields in solutions.items():
            distances = np.linalg.norm(posed(fields) - origin, axis=2)
            peaks = distances.max(axis=1)
            rms = np.sqrt(np.mean(distances**2, axis=1))
            worst = peaks.argmax()
            failed = (peaks > feasibility.MAX_MOVE) | (rms > feasibility.MAX_RMS)
            results[name] = dict(
                peak=float(peaks[worst]), rms=float(rms.max()), peak_pose=panel[worst]["pose_key"],
                peak_vertex=int(distances[worst].argmax()), over_peak=int((peaks > feasibility.MAX_MOVE).sum()),
                over_rms=int((rms > feasibility.MAX_RMS).sum()), failed=int(failed.sum()),
                poses={g["pose_key"]: dict(peak=float(peaks[i]), rms=float(rms[i]),
                                           vertex=int(distances[i].argmax()))
                       for i, g in enumerate(panel)})
        report[label] = results
    return report


def travel_policy(report, replacement):
    """Pending replacement limits must never authorize a promotion."""
    if replacement:
        return dict(reference="supported_pre_stress", limits=None, passed=None,
                    status="pending_canary_calibration")
    return dict(reference="h9b", limits=dict(peak=feasibility.MAX_MOVE, rms=feasibility.MAX_RMS),
                passed=report["h9b_travel_pass"], status="enforced")


def audit(probe, state, sg, panel, names, seed, decoded, *, seed_label="p18j", replacement_start=None):
    disk = state["cloth"]["fields"]
    if not set(names) <= set(fit.eligible_fields(state, state["capture"]["guards"])):
        raise ValueError("Ineligible editable fields")
    fixed = set(decoded) == set(disk) and all(
        np.array_equal(decoded[k], disk[k]) for k in disk if k not in names)
    m = probe.Metrics
    stack = probe.MorphEngine.stack_weighted_deltas
    rest, tris = sg.verts.astype(float), sg.tris
    u, v = m.unique_edges(tris)
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    report = dict(fixed_fields_exact=fixed)
    references = {"h9b": disk, seed_label: seed}
    if replacement_start is not None:
        references["pre_stress"] = replacement_start
    for label, reference in references.items():
        poses, sliders = {}, {}
        totals = dict(spike=0, fold=0, smear=0, crush=0)
        for p in panel:
            before, after = [(sg.verts + stack(f, p["weights"], sg.verts)).astype(float)
                             for f in (reference, decoded)]
            distance = np.linalg.norm(after - before, axis=1)
            masks = [geometry(m, rest, x, tris, u, v, valid) for x in (before, after)]
            new = {k: np.flatnonzero(mask & ~masks[0][k]).tolist() for k, mask in masks[1].items()}
            for k, ids in new.items():
                totals[k] += len(ids)
            poses[p["pose_key"]] = dict(peak=float(distance.max()), vertex=int(distance.argmax()),
                                        rms=float(np.sqrt(np.mean(distance**2))), new_geometry=new)
        for name in names:
            before, after = [sg.verts + f[name] for f in (reference, decoded)]
            masks = [geometry(m, rest, x, tris, u, v, valid) for x in (before, after)]
            new = {k: np.flatnonzero(mask & ~masks[0][k]).tolist() for k, mask in masks[1].items()}
            old_peak, peak = [m.count_bad_edges(rest, x.astype(float), u, v)[1] for x in (before, after)]
            if any(new.values()) or peak > old_peak + 1e-6:
                sliders[name] = dict(new_geometry=new, before=old_peak, after=peak,
                                     stretch_regression=bool(peak > old_peak + 1e-6))
        worst = max(poses, key=lambda k: poses[k]["peak"])
        travel = dict(peak=poses[worst]["peak"], peak_pose=worst, vertex=poses[worst]["vertex"],
                      rms=max(p["rms"] for p in poses.values()),
                      failed_poses=[k for k, p in poses.items()
                                    if p["peak"] > feasibility.MAX_MOVE or p["rms"] > feasibility.MAX_RMS])
        report[label + "_travel"] = travel
        report[label + "_geometry"] = dict(poses=poses, new_occurrences=totals, slider_regressions=sliders)
    report["h9b_travel_pass"] = not report["h9b_travel"]["failed_poses"]
    report["travel_policy"] = travel_policy(report, "pre_stress" in references)
    if "pre_stress" in references:
        travel = report["pre_stress_travel"]
        travel["legacy_limit_exceedances"] = travel.pop("failed_poses")
    report["reference_checks_pass"] = bool(fixed and report["travel_policy"]["passed"] and all(
        not any(report[label + "_geometry"]["new_occurrences"].values())
        and not report[label + "_geometry"]["slider_regressions"] for label in references))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("artifacts", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replacement", action="store_true",
                        help="Also audit replacement travel from the captured supported pre-stress start")
    parser.add_argument("--seed-label", default="p18j",
                        choices=("p18j", "clearance_control", "recovery_control"))
    args = parser.parse_args()
    started = perf_counter()
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(args.capture / "replay_cache")
    state = cache.restore(raw, probe)
    context = feasibility.pose_context(state, probe)
    sg = context[0]
    guards = state["capture"]["guards"]
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    names = list(probe.MorphEngine.read_osd(str(args.seed))[1])
    def decode(path):
        return fit.decode_fields(state["cloth"]["fields"], names, state["block_map"],
                                 state["cloth"]["xf"], probe.MorphEngine, path)
    seed = decode(args.seed)
    if args.replacement:
        supported, _ = supported_pre_stress(state, probe.MorphEngine, context, fit.eligible_fields(state, guards))
    reports = {}
    solutions = {"h9b": state["cloth"]["fields"], args.seed_label: seed}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for artifact in args.artifacts:
        solutions[str(artifact)] = decode(artifact)
        result = audit(probe, state, sg, panel, names, seed, solutions[str(artifact)],
                       seed_label=args.seed_label, replacement_start=supported if args.replacement else None)
        reports[str(artifact)] = result
        travel = result["h9b_travel"]
        print(f"{artifact.name}  H9b peak {travel['peak']:.5f}u  RMS {travel['rms']:.5f}u  "
              f"over budget {len(travel['failed_poses'])}", flush=True)
    travel = pre_stress_travel(state, probe, context, panel, names, solutions)
    args.output.write_text(json.dumps(dict(capture=identity["run"], artifacts=reports, pre_stress_travel=travel,
                                           seconds=perf_counter()-started), indent=2, allow_nan=False),
                           encoding="utf-8")
