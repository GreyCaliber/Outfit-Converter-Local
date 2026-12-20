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


def audit(probe, state, sg, panel, names, seed, decoded):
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
    for label, reference in (("h9b", disk), ("p18j", seed)):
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
    report["reference_checks_pass"] = bool(fixed and all(
        not report[label + "_travel"]["failed_poses"]
        and not any(report[label + "_geometry"]["new_occurrences"].values())
        and not report[label + "_geometry"]["slider_regressions"] for label in ("h9b", "p18j")))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("seed", type=Path)
    parser.add_argument("artifacts", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    started = perf_counter()
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(args.capture / "replay_cache")
    state = cache.restore(raw, probe)
    sg = feasibility.pose_context(state, probe)[0]
    guards = state["capture"]["guards"]
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    names = list(probe.MorphEngine.read_osd(str(args.seed))[1])
    def decode(path):
        return fit.decode_fields(state["cloth"]["fields"], names, state["block_map"],
                                 state["cloth"]["xf"], probe.MorphEngine, path)
    seed = decode(args.seed)
    reports = {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for artifact in args.artifacts:
        result = audit(probe, state, sg, panel, names, seed, decode(artifact))
        reports[str(artifact)] = result
        travel = result["h9b_travel"]
        print(f"{artifact.name}  H9b peak {travel['peak']:.5f}u  RMS {travel['rms']:.5f}u  "
              f"over budget {len(travel['failed_poses'])}", flush=True)
    args.output.write_text(json.dumps(dict(capture=identity["run"], artifacts=reports,
                                           seconds=perf_counter()-started), indent=2, allow_nan=False),
                           encoding="utf-8")
