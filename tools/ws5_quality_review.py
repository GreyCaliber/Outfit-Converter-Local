"""Review safety, integrity and localized quality of saved WS5 fields on a verified cache."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

import ws5_cached
import ws5_replay_cache as cache
import ws5_gorget_restoration as restoration
from ws5_spike_relax import midpoints


SMALL_AREA = 1e-4
STRETCH_CEILING = 4.
CONTACT_AND_SPIKES = (*restoration.CONTACT, "spike_verts")


def load_capture(folder, probe, verify_zaps, archived_selection):
    selection = {}

    def verify_inputs(identity):
        if identity["run"] != folder.name:
            raise ValueError("Capture name differs from its manifest")
        current = cache.dependencies(probe, identity["target"])
        path = probe.Bench.find_build_selection_xml() if verify_zaps or archived_selection else None
        if path:
            path = str(Path(path).resolve())
            original = identity["inputs"]["assets"].get(path)
            actual = current["assets"].get(path)
            if original and actual and actual != original:
                selection.update(path=path, expected=actual, archived_sha256=original)
                current["assets"][path] = original
        ws5_cached.check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, raw = cache.read_bundle(folder / "replay_cache", verify_inputs)
    zaps = None
    if archived_selection:
        zaps = dict(mode="archived", historical_only=True, live_selection_verified=False,
                    selection_file_differs=bool(selection),
                    current_sha256=selection.get("expected"), archived_sha256=selection.get("archived_sha256"))
    elif selection:
        zaps = ws5_cached.verify_zaps(probe, identity["target"], raw,
                                     path=selection["path"], expected=selection["expected"])
    state = cache.restore(raw, probe)
    return identity, state, cache.verify(state, probe), zaps


def load_fields(path, disk, state, scorer, eligible, context):
    morph = scorer.probe.MorphEngine
    _, blocks = morph.read_osd(str(path))
    names = sorted(blocks)
    if not names or not set(names) <= set(disk) & set(state["block_map"]):
        raise ValueError(f"{path.name} contains empty or unknown OSD blocks")
    for name, (indices, values) in blocks.items():
        if (len(indices) != len(values) or len(np.unique(indices)) != len(indices)
                or np.any(indices < 0) or np.any(indices >= len(scorer.rest)) or not np.isfinite(values).all()):
            raise ValueError(f"Invalid OSD block indices or values for {name}")
    fields = restoration.fit.decode_fields(disk, names, state["block_map"], state["cloth"]["xf"], morph, path)
    disk_findings, drift, fixed = restoration.check_fields(
        disk, disk, fields, names, *context[8:11], np.ones(len(scorer.rest), bool))
    if not all(np.isfinite(field).all() for field in fields.values()):
        raise ValueError("Nonfinite decoded fields")
    ineligible = sorted(set(names) - set(eligible))
    actual_names = [name for name in names if not np.array_equal(fields[name], disk[name])]
    integrity = dict(fixed_fields_exact=fixed, supplied_blocks=names, changed_sliders=actual_names,
                     ineligible_blocks=ineligible, h9b_protection_drift=drift, h9b_protection_findings=disk_findings,
                     issues=(["OSD contains sliders outside the cached eligible set"] if ineligible else [])
                     + ([] if fixed else ["Fixed fields changed"]),
                     scope="Cached OSD overlay on captured fields. Protection drift is relative to H9b. "
                           "Source-refit anchor locks and standalone native OSP/NIF export parity unverified.")
    return fields, integrity


def deformation(scorer, posed, rest_area, fold):
    metrics = scorer.probe.Metrics
    posed = np.asarray(posed, dtype=float)
    high, low = metrics.deformation_scales(scorer.rest, posed, scorer.tris)
    aniso = high / np.maximum(low, 1e-6)
    area = metrics.tri_areas(posed, scorer.tris)
    return dict(anisotropy=aniso, area=area,
                masks=dict(fold=fold, smear=aniso > metrics.SMEAR_ANISO, crush=low < metrics.CRUSH_MIN_SCALE))


def top_changes(values, before, after, ids, k, pose, id_key, kind, direction=1):
    live = np.flatnonzero(direction * values > 0.)
    order = live[np.argsort(-direction * values[live], kind="stable")[:k]]
    return [dict(kind=kind, pose=pose, **{id_key: ids[int(i)]}, delta=float(values[i]),
                 before=float(before[i]), after=float(after[i])) for i in order]


def keep_worst(existing, addition, k, direction=1):
    existing.extend(addition)
    existing.sort(key=lambda record: -direction * record["delta"])
    del existing[k:]


def face_delta(report, pose, before, after, rest_area, tris, tiers, worst):
    for tier, selected in tiers.items():
        row = report.setdefault(tier, dict(quality_masks={}, worst_anisotropy_jumps=[], largest_area_losses=[]))
        areas = rest_area[selected]
        ids = np.flatnonzero(selected)
        for key, base in before["masks"].items():
            if key == "fold" and tier == "small":
                continue
            orig, final = base[selected], after["masks"][key][selected]
            added, cleared = final & ~orig, orig & ~final
            counts = row["quality_masks"].setdefault(
                key, dict(before=0, after=0, net=0, introduced=0, cleared=0, before_rest_area=0.,
                          after_rest_area=0., net_rest_area=0., introduced_rest_area=0., cleared_rest_area=0.))
            counts["before"] += int(orig.sum())
            counts["after"] += int(final.sum())
            counts["net"] += int(final.sum()) - int(orig.sum())
            counts["introduced"] += int(added.sum())
            counts["cleared"] += int(cleared.sum())
            counts["before_rest_area"] += float(areas[orig].sum())
            counts["after_rest_area"] += float(areas[final].sum())
            counts["net_rest_area"] += float(areas[added].sum() - areas[cleared].sum())
            counts["introduced_rest_area"] += float(areas[added].sum())
            counts["cleared_rest_area"] += float(areas[cleared].sum())
        first, second = (values["anisotropy"][selected] for values in (before, after))
        jumps = top_changes(second - first, first, second, ids.tolist(), worst, pose, "face", "anisotropy")
        first, second = (values["area"][selected] for values in (before, after))
        retention = np.divide(second, first, out=np.ones_like(second), where=first > 0.)
        losses = top_changes(retention - 1., np.ones_like(retention), retention, ids.tolist(),
                             worst, pose, "face", "candidate_over_baseline_area", -1)
        for record in (*jumps, *losses):
            face = record["face"]
            a0, a1 = float(before["area"][face]), float(after["area"][face])
            record.update(vertices=tris[face].tolist(), rest_area=float(rest_area[face]),
                          baseline_area=a0, candidate_area=a1, area_retention=a1 / a0 if a0 > 0 else None)
        keep_worst(row["worst_anisotropy_jumps"], jumps, worst)
        keep_worst(row["largest_area_losses"], losses, worst, -1)


def float_excess(scorer, positions, surface):
    metrics, cfg, oracle = scorer.probe.Metrics, scorer.scoring, scorer.oracle
    eps = float(cfg.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    contact = float(cfg.get("contact_r", metrics.DEFAULT_CONTACT_R))
    margin = float(cfg.get("float_margin", metrics.DEFAULT_FLOAT_MARGIN))
    eligible = oracle["vert_ok"] & (oracle["rest_dist"] <= contact)
    pts = positions[np.flatnonzero(eligible)]
    signed = metrics.query_signed_distance(pts, surface, eps=eps)["signed_dist"]
    extra = np.zeros(len(positions))
    extra[eligible] = np.maximum(0., signed - oracle["rest_signed"][eligible] - margin)
    return extra


def safety_summary(scored):
    totals = {key: sum(row["judge"][key] for row in scored.values()) for key in CONTACT_AND_SPIKES}
    failures = {}
    for key, row in scored.items():
        fail = {item: row["judge"][item] for item in CONTACT_AND_SPIKES if row["judge"][item]}
        if row["peak"] > STRETCH_CEILING:
            fail.update(worst_edge_stretch=row["peak"], worst_edge=row["edge"])
        if fail:
            failures[key] = fail
    key, row = max(scored.items(), key=lambda entry: entry[1]["peak"])
    return dict(passed=not failures, scope="Contact, spikes and stretch only.",
                totals=totals, peak_stretch=row["peak"], peak_stretch_pose=key,
                peak_stretch_edge=row["edge"], per_pose_failures=failures)


def compare_quality(scorer, baseline, candidate, baseline_decoded, candidate_decoded, rest_area, tiers, worst):
    faces, edges, floats = {}, [], []
    float_totals = dict(before=0, after=0, introduced=0, cleared=0)
    u, v = scorer.edges
    for spec, a, b, old, new in zip(scorer.panel, baseline, candidate, baseline_decoded, candidate_decoded, strict=True):
        pose = spec["pose_key"]
        face_delta(faces, pose, old["deformation"], new["deformation"], rest_area, scorer.tris, tiers, worst)
        lengths = [np.linalg.norm(vertices[u] - vertices[v], axis=1) for vertices in (a, b)]
        change = lengths[1] - lengths[0]
        live = np.flatnonzero(change > 0.)
        order = live[np.argsort(-change[live], kind="stable")[:worst]]
        keep_worst(edges, [dict(pose=pose, edge_id=int(i), vertices=[int(u[i]), int(v[i])],
                                delta=float(change[i]), before=float(lengths[0][i]), after=float(lengths[1][i]))
                           for i in order], worst)
        first, second = old["float"], new["float"]
        original, current = first > 0., second > 0.
        introduced = current & ~original
        float_totals["before"] += int(original.sum())
        float_totals["after"] += int(current.sum())
        float_totals["introduced"] += int(introduced.sum())
        float_totals["cleared"] += int((original & ~current).sum())
        above = np.flatnonzero(current & (second > first))
        keep_worst(floats, top_changes((second - first)[above], first[above], second[above], above.tolist(),
                                      worst, pose, "vertex", "float_excess"), worst)
    float_totals["net"] = float_totals["after"] - float_totals["before"]
    return dict(face_tiers=faces, largest_edge_growth=edges,
                eligible_float_excess=dict(
                    margin=float(scorer.scoring.get("float_margin", scorer.probe.Metrics.DEFAULT_FLOAT_MARGIN)),
                    definition="max(0, posed signed distance - rest signed distance - Judge float margin)",
                    totals=float_totals, worst_increases=floats))


def screen(args, probe, report):
    identity, state, parity, zaps = load_capture(args.capture, probe, args.verify_zaps, args.archived_selection)
    guards = state["capture"]["guards"]
    halves = midpoints(guards) if args.panel != "guards" else []
    quarters = midpoints(guards, (.25, .75)) if args.panel == "quarters" else []
    panel = [*guards, *halves, *quarters]
    if len({spec["pose_key"] for spec in panel}) != len(panel):
        raise ValueError("Scoring panel contains duplicate pose keys")
    context = restoration.feasibility.pose_context(state, probe)
    scorer = restoration.PanelScorer(state, probe, context, panel)
    metrics = probe.Metrics
    area = metrics.tri_areas(scorer.rest, scorer.tris)
    tiers = dict(regular=area > metrics.TRI_MIN_AREA,
                 small=(area > SMALL_AREA) & (area <= metrics.TRI_MIN_AREA))
    report.update(source_run=identity["run"], target=identity["target"], fingerprint=identity["fingerprint"],
                  manifest_sha256=cache.digest(args.capture / "replay_cache" / "manifest.json"),
                  cache_parity=parity, zap_verification=zaps, scoring=state["scoring"], panel=args.panel,
                  pose_counts=dict(guards=len(guards), midpoints=len(halves), quarters=len(quarters)),
                  pose_keys=[spec["pose_key"] for spec in panel], stretch_ceiling=STRETCH_CEILING,
                  face_tiers={key: dict(face_count=int(mask.sum()), rest_area=float(area[mask].sum()))
                              for key, mask in tiers.items()},
                  excluded_rest_area_at_most=SMALL_AREA,
                  quality_scope="Rest-area sums count face occurrences over poses. Small-face smear and crush "
                                "use raw scales and the usual thresholds. Small-face fold gate is unavailable.",
                  slider_scope="Cached individual changed slider geometry and stretch. Individual slider contact "
                               "and native output integrity unverified.", variants={})
    eligible = restoration.fit.eligible_fields(state, guards)
    disk = state["cloth"]["fields"]
    paths = [("reference", args.reference)] if args.reference else []
    paths.extend((label, Path(path)) for label, path in args.candidate)
    cached_variants = {}
    reference_fields = None
    reference_names = []
    for label, path in [("h9b", None), *paths]:
        fields, integrity = (disk, dict(fixed_fields_exact=True, issues=[], changed_sliders=[]))
        if path is not None:
            fields, integrity = load_fields(path, disk, state, scorer, eligible, context)
        positions = [np.asarray(row, dtype=float) for row in scorer.poses(fields)]
        scored = scorer.score(positions)
        row = report["variants"][label] = dict(path=str(path) if path else None,
                                               sha256=cache.digest(path) if path else None,
                                               integrity=integrity, safety=safety_summary(scored), comparisons={})
        names = integrity["changed_sliders"]
        regressions = restoration.slider_regressions(scorer.sliders(disk, names), scorer.sliders(fields, names))
        row["slider_review"] = dict(checked=len(names), regressions=regressions,
                                     against="h9b",
                                     unverified=["individual_slider_contact", "native_export_parity"])
        if label == "reference":
            reference_fields, reference_names = fields, names
        elif reference_fields is not None:
            compared_names = sorted(set(names) | set(reference_names))
            row["slider_review"]["against_reference"] = dict(
                checked=len(compared_names), regressions=restoration.slider_regressions(
                    scorer.sliders(reference_fields, compared_names), scorer.sliders(fields, compared_names)))
        measures = [dict(deformation=deformation(scorer, verts, area, scored[spec["pose_key"]]["masks"]["fold"]),
                         float=float_excess(scorer, verts, surf))
                    for spec, verts, surf in zip(panel, positions, scorer.surfaces, strict=True)]
        for spec, measured in zip(panel, measures, strict=True):
            key = spec["pose_key"]
            if int(np.count_nonzero(measured["float"])) != scored[key]["judge"]["float_n"]:
                raise ValueError(f"Eligible float excess disagrees with the frozen Judge at {key}")
        if label in ("h9b", "reference"):
            cached_variants[label] = positions, measures
        for ref, (baseline, original) in cached_variants.items():
            if ref != label or label == "h9b":
                row["comparisons"][ref] = compare_quality(
                    scorer, baseline, positions, original, measures, area, tiers, args.worst)
    report["status"] = "reviewed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--candidate", nargs=2, action="append", default=[], metavar=("LABEL", "OSD"))
    parser.add_argument("--panel", choices=("guards", "midpoints", "quarters"), default="midpoints")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--verify-zaps", action="store_true")
    selection.add_argument("--archived-selection", action="store_true",
                           help="Use the archived selection for historical review without claiming live compatibility")
    parser.add_argument("--worst", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True, help="Fresh report directory")
    args = parser.parse_args()
    labels = [label for label, _ in args.candidate]
    if not 1 <= args.worst <= 100:
        parser.error("--worst must be between 1 and 100")
    if len(labels) != len(set(labels)) or {"h9b", "reference"} & set(labels):
        parser.error("Candidate labels must be distinct and cannot be h9b or reference")
    args.output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    report = dict(status="blocked", evidence_only=True)
    try:
        screen(args, ws5_cached.load_probe(), report)
    except (KeyError, ValueError, OSError, RuntimeError, np.linalg.LinAlgError) as exc:
        report["reason"] = str(exc)
    report["seconds"] = perf_counter() - started
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(f"WS5 quality review {report['status']}. See {path}")
    return int(report["status"] != "reviewed")


if __name__ == "__main__":
    raise SystemExit(main())
