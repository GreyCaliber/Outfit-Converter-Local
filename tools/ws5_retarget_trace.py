"""Attribute decoded garment defects to stages of a cached clearance replay."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_retarget_shared import geometry
from ws5_spike_relax import midpoints


def compare(stages, samples, metrics, rest, tris, edges, valid):
    labels = list(stages)
    recovery_index = max(i for i, label in enumerate(labels) if label.startswith("update_"))
    final_index = max(i for i, label in enumerate(labels) if label != "extra_recovery")
    transitions = {label: {} for label in stages if label != "h9b"}
    origins = {}
    for sample, posed in samples:
        frames = [geometry(metrics, rest, verts, tris, *edges, valid) for verts in posed]
        margins = []
        for verts in posed:
            high, low = metrics.deformation_scales(rest, verts, tris)
            margins.append(dict(smear=high / np.maximum(low, 1e-6) - metrics.SMEAR_ANISO,
                                crush=metrics.CRUSH_MIN_SCALE - low))
        baseline = frames[0]
        previous_index = 0
        for i, (label, frame) in enumerate(zip(stages, frames)):
            if label == "h9b":
                continue
            parent = recovery_index if label == "extra_recovery" else previous_index
            previous = frames[parent]
            record = {}
            for kind, mask in frame.items():
                introduced = np.flatnonzero(mask & ~previous[kind])
                record[kind] = dict(
                    introduced=introduced.tolist(),
                    cleared=np.flatnonzero(previous[kind] & ~mask).tolist(),
                    retained=np.flatnonzero(mask & previous[kind]).tolist(),
                    new_vs_h9b=int((mask & ~baseline[kind]).sum()))
                if kind in margins[i]:
                    record[kind]["introduced_margins"] = [
                        [float(margins[parent][kind][idx]), float(margins[i][kind][idx])]
                        for idx in introduced]
            transitions[label][sample] = record
            if label != "extra_recovery":
                previous_index = i
        origins[sample] = {}
        for kind, mask in frames[final_index].items():
            histories = {}
            for idx in np.flatnonzero(mask & ~baseline[kind]):
                histories[int(idx)] = [
                    label for label, frame in zip(stages, frames)
                    if label != "extra_recovery" and frame[kind][idx]]
            origins[sample][kind] = histories
    return dict(transitions=transitions, final_histories=origins)


def run(capture, trace, output, *, report_name="gorget.json", anchors=None):
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(capture / "replay_cache")
    state = cache.restore(raw, probe)
    sg, _, _, _, _, edges, _, _, locked, freeze, _, _ = feasibility.pose_context(state, probe)
    m, morph = probe.Metrics, probe.MorphEngine
    rest, tris = sg.verts.astype(float), sg.tris
    valid = m.tri_areas(rest, tris) > m.TRI_MIN_AREA
    disk = state["cloth"]["fields"]
    guards = state["capture"]["guards"]
    control = json.loads((trace / report_name).read_bytes())
    if control["capture"] != identity["run"]:
        raise ValueError("Checkpoint reports use a different capture")
    paths = sorted((trace / "checkpoints").glob("update_*.osd"))
    paths += sorted((trace / "checkpoints").glob("shape_*.osd"))
    selected = trace / control["artifact"]
    if not paths or paths[-1].read_bytes() != selected.read_bytes():
        raise ValueError("Selected OSD differs from the last main-path checkpoint")
    extra = trace / "checkpoints/extra_recovery.osd"
    if extra.is_file():
        paths.append(extra)
    repair_path = trace / "plus" / report_name
    if repair_path.is_file():
        repair_report = json.loads(repair_path.read_bytes())
        if (repair_report["capture"] != identity["run"]
                or Path(repair_report["seed"]).resolve() != selected.resolve()):
            raise ValueError("The Plus repair must start from the last main-path checkpoint")
        paths.append(repair_path.with_name(repair_report["artifact"]))
    names = list(morph.read_osd(str(paths[0]))[1])
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Ineligible checkpoint fields")
    fields = {"h9b": disk}
    for path in paths:
        fields[path.stem] = fit.decode_fields(disk, names, state["block_map"],
                                              state["cloth"]["xf"], morph, path)
    protection_base = disk
    if anchors is not None:
        anchor_names = list(morph.read_osd(str(anchors))[1])
        if not set(anchor_names) <= set(fit.eligible_fields(state, guards)):
            raise ValueError("Ineligible anchor fields")
        protection_base = fit.decode_fields(disk, anchor_names, state["block_map"],
                                            state["cloth"]["xf"], morph, anchors)

    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    poses = ((p["pose_key"], [(sg.verts + morph.stack_weighted_deltas(
        f, p["weights"], sg.verts)).astype(float) for f in fields.values()]) for p in panel)
    sliders = ((name, [sg.verts + f[name] for f in fields.values()]) for name in names)
    report = dict(capture=identity["run"], protection_reference=str(anchors) if anchors else "h9b",
                  poses=compare(fields, poses, m, rest, tris, edges, valid),
                  sliders=compare(fields, sliders, m, rest, tris, edges, valid))
    report["protection"] = {
        label: dict(
            fixed_fields_exact=all(np.array_equal(f[n], disk[n]) for n in disk if n not in names),
            locked_drift=max(float(np.abs(f[n][locked] - protection_base[n][locked]).max(initial=0.))
                             for n in names),
            frozen_x_drift=max(float(np.abs(f[n][freeze, 0] - protection_base[n][freeze, 0]).max(initial=0.))
                               for n in names),
            new_support_rows=sum(int((np.any(f[n] != 0, axis=1)
                                      & ~np.any(disk[n] != 0, axis=1)).sum()) for n in names))
        for label, f in fields.items()}
    for scope in ("poses", "sliders"):
        totals = {}
        for defects in report[scope]["final_histories"].values():
            for kind, histories in defects.items():
                totals.setdefault(kind, Counter()).update(h[0] for h in histories.values())
        report[scope]["first_appearance_of_final_defects"] = totals
    output.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")
    for scope in ("poses", "sliders"):
        print(scope, json.dumps(report[scope]["first_appearance_of_final_defects"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--report-name", default="gorget.json")
    parser.add_argument("--anchors", type=Path)
    args = parser.parse_args()
    run(args.capture, args.trace, args.output, report_name=args.report_name, anchors=args.anchors)
