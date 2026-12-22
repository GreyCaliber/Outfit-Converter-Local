"""Attribute distortion while replaying the saved guarded Gorget correction."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

import ws5_gorget_restoration as restoration
from ws5_gorget_direction import assert_float_parity, float_changes, float_ids, geometry_diagnostics, geometry_rows
from ws5_gorget_edge import EdgePatchExperiment, TIP_POSES, edge_lengths
from ws5_gorget_edge_small import MIN_AREA, TIP_EDGES, include_small_faces
from ws5_retarget_edge_energy import RelativeEdgePenalty
from ws5_retarget_energy import DegenerateGeometry


PROPOSAL_SHA = "2cf7f63824618f1ecec302110f4f9a551af7c0e084f39978e47626ff35c45867"
VERTICAL_TRIM_SHA = "a1463c3e354f573a189a36a37498649b4a9f1b561f57c495d4fa2c9ea41e6c33"
RANKS_SHA = "78208f4f2865b3a4350d52a0c3f101bd25bf477f8702113cc491ec795a3486b8"
PATCH_SHA = "98fc69ca11450611fe660c12354e618f5cbe629f01766528a30c1f760b4a2889"
DENOMINATORS = tuple(2**i for i in range(1, 11))
TIP_GROUPS = {532: (532, 719, 1315), 1317: (1316, 1317, 1803)}
TIP_VERTICES = tuple(vertex for members in TIP_GROUPS.values() for vertex in members)
FOCUS_EDGE = (531, 1803)
FOCUS_FACE = 1492
FOCUS_FACE_VERTICES = (531, 532, 1803)
FOCUS_POSES = (*TIP_POSES, "PlusOnBaphometExact@1")


def id_digest(values):
    return hashlib.sha256(np.asarray(values, dtype="<i4").tobytes()).hexdigest()


def nonempty_ids(rows):
    return {pose: {kind: ids for kind, ids in masks.items() if ids}
            for pose, masks in rows.items() if any(masks.values())}


def tip_group_mask(groups, vertex_count, endpoint=None):
    if endpoint is not None and endpoint not in TIP_GROUPS:
        raise ValueError("Unknown tip group")
    targets = TIP_GROUPS if endpoint is None else {endpoint: TIP_GROUPS[endpoint]}
    region = np.zeros(vertex_count, dtype=bool)
    for vertex, expected in targets.items():
        matches = [group for group in groups if vertex in group]
        if expected[-1] >= vertex_count or len(matches) != 1 or tuple(sorted(matches[0])) != expected:
            raise ValueError(f"Tip group {vertex} differs from its three verified vertices")
        region[list(expected)] = True
    return region


def focus_measurements(tris, starts, poses, keys):
    if len(tris) <= FOCUS_FACE or tuple(sorted(tris[FOCUS_FACE])) != FOCUS_FACE_VERTICES:
        return dict(available=False, reason="Expected face 1492 topology differs")
    a, b = FOCUS_EDGE
    i, j, k = tris[FOCUS_FACE]
    rows = {}
    for p, key in enumerate(keys):
        if key not in FOCUS_POSES:
            continue
        old, new = starts[p], poses[p]
        lengths = [float(np.linalg.norm(vertices[a] - vertices[b])) for vertices in (old, new)]
        areas = [.5 * float(np.linalg.norm(np.cross(vertices[j] - vertices[i], vertices[k] - vertices[i])))
                 for vertices in (old, new)]
        rows[key] = dict(edge_trim_length=lengths[0], edge_decoded_length=lengths[1],
                         edge_length_delta=lengths[1] - lengths[0], face_trim_area=areas[0],
                         face_decoded_area=areas[1], face_area_ratio=areas[1] / areas[0] if areas[0] else None)
    return dict(available=True, edge=list(FOCUS_EDGE), face=FOCUS_FACE, face_vertices=tris[FOCUS_FACE].tolist(),
                poses=rows)


def moved_vertices(direction):
    return np.any(direction != 0., axis=(0, 2))


def restrict_direction(direction, tip_region, *, vertical_only=False):
    direction[:, ~tip_region] = 0.
    if vertical_only:
        direction[:, :, :2] = 0.


def check_motion_support(motion, tip_region, row, *, vertical_only=False):
    moved = moved_vertices(motion)
    row["moved_vertices"] = np.flatnonzero(moved).tolist()
    issues = []
    if tip_region is not None:
        outside = np.flatnonzero(moved & ~tip_region).tolist()
        row["outside_tip_drift_vertices"] = outside
        if outside:
            issues.append("Decoded motion outside the verified tip groups")
    if vertical_only:
        xy_drift = np.flatnonzero(np.any(motion[:, :, :2] != 0., axis=(0, 2))).tolist()
        row["xy_drift_vertices"] = xy_drift
        if xy_drift:
            issues.append("Decoded X/Y motion in the vertical-only replay")
    if not moved.any():
        issues.append("Proposal rounded to unchanged trim")
    return issues


class Neighborhood:
    """Classify ranked edges, their one-ring neighbors and coupled extensions."""
    def __init__(self, scorer, selected, groups, locked, freeze, report):
        self.u, self.v = scorer.edges
        self.tris = scorer.tris
        ranked_vertices = np.unique(np.r_[self.u[selected], self.v[selected]])
        incident = np.isin(self.u, ranked_vertices) | np.isin(self.v, ranked_vertices)
        direct_vertices = np.unique(np.r_[self.u[incident], self.v[incident]])
        peers = [group for group in groups if np.isin(group, direct_vertices).any()]
        coupled = np.setdiff1d(np.concatenate(peers), direct_vertices) if peers else np.empty(0, dtype=int)

        self.vertex_zone = np.full(len(scorer.rest), "outside", dtype="<U8")
        self.vertex_zone[coupled] = "coupled"
        self.vertex_zone[direct_vertices] = "adjacent"
        self.vertex_zone[ranked_vertices] = "ranked"
        self.edge_zone = np.full(len(self.u), "outside", dtype="<U8")
        self.edge_zone[np.isin(self.u, coupled) | np.isin(self.v, coupled)] = "coupled"
        self.edge_zone[incident] = "adjacent"
        self.edge_zone[selected] = "ranked"
        keys = {tuple(sorted((int(a), int(b)))): i for i, (a, b) in enumerate(zip(self.u, self.v, strict=True))}
        self.face_edges = np.array([[keys.get(tuple(sorted((int(a), int(b)))), -1)
                                     for a, b in zip(face, np.roll(face, -1), strict=True)]
                                    for face in self.tris], dtype=int)
        zones = self.vertex_zone[self.tris]
        self.face_zone = np.full(len(self.tris), "outside", dtype="<U8")
        self.face_zone[(zones == "coupled").any(axis=1)] = "coupled"
        self.face_zone[np.isin(zones, ("adjacent", "ranked")).any(axis=1)] = "adjacent"
        ranked_faces = (self.face_edges >= 0) & (self.edge_zone[np.maximum(self.face_edges, 0)] == "ranked")
        self.face_zone[ranked_faces.any(axis=1)] = "ranked"
        self.group_ids = np.full(len(scorer.rest), -1, dtype=int)
        report["neighborhood"] = dict(
            definitions=dict(ranked="Selected edges and faces containing one",
                             adjacent="Unranked edges touching ranked endpoints; other faces touching that one-ring",
                             coupled="Edges and faces touching additional coupled peers outside the one-ring",
                             precedence=["ranked", "adjacent", "coupled", "outside"]),
            ranked_vertices=ranked_vertices.tolist(), adjacent_vertices=np.setdiff1d(
                direct_vertices, ranked_vertices).tolist(), coupled_only_vertices=coupled.tolist(),
            groups={}, endpoints={}, faces={})
        self.catalog = report["neighborhood"]
        self.groups = groups
        self.locked, self.freeze = locked, freeze
        for index, group in enumerate(groups):
            self.group_ids[group] = index
        for vertex in ranked_vertices:
            self.endpoint(int(vertex))

    def endpoint(self, vertex):
        gid = int(self.group_ids[vertex])
        if gid >= 0:
            self.catalog["groups"].setdefault(gid, self.groups[gid].tolist())
        self.catalog["endpoints"].setdefault(vertex, dict(group=gid if gid >= 0 else None,
                                                        locked=bool(self.locked[vertex]),
                                                        frozen_x=bool(self.freeze[vertex]),
                                                        neighborhood=str(self.vertex_zone[vertex])))

    def edge(self, index):
        endpoints = [int(self.u[index]), int(self.v[index])]
        for vertex in endpoints:
            self.endpoint(vertex)
        return dict(edge_id=int(index), endpoints=endpoints, neighborhood=str(self.edge_zone[index]))

    def attribute(self, kind, index):
        if kind == "spike":
            self.endpoint(index)
            return str(self.vertex_zone[index])
        if index not in self.catalog["faces"]:
            vertices = self.tris[index].tolist()
            for vertex in vertices:
                self.endpoint(vertex)
            edges = self.face_edges[index]
            edges = edges[edges >= 0]
            self.catalog["faces"][index] = dict(
                vertices=vertices, neighborhood=str(self.face_zone[index]),
                ranked_edge_ids=edges[self.edge_zone[edges] == "ranked"].tolist(),
                adjacent_edge_ids=edges[self.edge_zone[edges] == "adjacent"].tolist(),
                coupled_edge_ids=edges[self.edge_zone[edges] == "coupled"].tolist())
        return str(self.face_zone[index])

    def count_ids(self, rows):
        totals = {kind: dict.fromkeys(("ranked", "adjacent", "coupled", "outside"), 0)
                  for kind in restoration.DEFECTS}
        for masks in rows:
            for kind, ids in masks.items():
                for index in ids:
                    totals[kind][self.attribute(kind, index)] += 1
        return totals

    def changes(self, starts, poses, keys):
        before = edge_lengths(starts, (self.u, self.v))
        after = edge_lengths(poses, (self.u, self.v))
        delta = after - before
        edge_changes = {}
        for zone in ("ranked", "adjacent", "coupled"):
            ids = np.flatnonzero(self.edge_zone == zone)
            selected = delta[:, ids]
            order = np.argsort(-selected.max(axis=0), kind="stable")[:5]
            growth = []
            for j in order:
                i = int(selected[:, j].argmax())
                if selected[i, j] > 0.:
                    edge = ids[j]
                    growth.append(dict(**self.edge(edge), pose=keys[i], growth=float(delta[i, edge]),
                                       trim_length=float(before[i, edge]), decoded_length=float(after[i, edge])))
            edge_changes[zone] = dict(edge_count=len(ids), growth_occurrences=int(np.count_nonzero(selected > 0.)),
                                      peak_growth=float(selected.max(initial=0.)),
                                      peak_shortening=float(-selected.min(initial=0.)), top_growth=growth)
            if zone == "ranked":
                minima, maxima = selected.argmin(axis=0), selected.argmax(axis=0)
                edge_changes[zone]["extrema"] = [
                    dict(edge_id=int(edge), min_delta=float(selected[lo, j]), min_pose=keys[lo],
                         max_delta=float(selected[hi, j]), max_pose=keys[hi])
                    for j, (edge, lo, hi) in enumerate(zip(ids, minima, maxima, strict=True))]
        tips = []
        for a, b in TIP_EDGES:
            found = np.flatnonzero(((self.u == a) & (self.v == b)) | ((self.u == b) & (self.v == a)))
            if len(found):
                j = found[0]
                tip_poses = {key: dict(trim_length=float(before[i, j]), decoded_length=float(after[i, j]),
                                       delta=float(delta[i, j]))
                             for i, key in enumerate(keys) if key in TIP_POSES}
                tips.append(dict(**self.edge(j), poses=tip_poses))
        return edge_changes, tips

    def area_losses(self, starts, poses, keys):
        focus = np.flatnonzero(self.face_zone != "outside")
        tris = self.tris[focus]

        def normals(panel):
            a, b, c = tris.T
            return np.cross(panel[:, b] - panel[:, a], panel[:, c] - panel[:, a])

        old, new = normals(starts), normals(poses)
        before, after = .5 * np.linalg.norm(old, axis=-1), .5 * np.linalg.norm(new, axis=-1)
        eligible = before > MIN_AREA
        ratio = np.divide(after, before, out=np.ones_like(before), where=eligible)
        inverted = eligible & (np.sum(old * new, axis=-1) < 0.)
        entries = []
        order = np.argsort(ratio, axis=None, kind="stable")[:10]
        for position in order:
            i, j = np.unravel_index(position, ratio.shape)
            if ratio[i, j] >= 1.:
                break
            face = int(focus[j])
            entries.append(dict(face=face, neighborhood=self.attribute("fold", face), pose=keys[i],
                                trim_area=float(before[i, j]), decoded_area=float(after[i, j]),
                                retention=float(ratio[i, j])))
        return dict(trim_area_floor_exclusive=MIN_AREA, samples=int(np.count_nonzero(eligible)),
                    opposite_normal_occurrences=int(np.count_nonzero(inverted)),
                    opposite_normal_face_ids=focus[inverted.any(axis=0)].tolist(), worst_losses=entries)


def replay_scales(output, report, decode_fraction, score, *, include_full=False):
    with TemporaryDirectory(dir=output) as scratch:
        path = Path(scratch) / "trial.osd"
        for divisor in ((1, *DENOMINATORS) if include_full else DENOMINATORS):
            row = dict(scale=1. / divisor, divisor=divisor, status="rejected", full_judge=False, reasons=[])
            report["trials"].append(row)
            try:
                decoded = decode_fraction(divisor, path)
            except ValueError as exc:
                row["reasons"] = [str(exc)]
                continue
            row["sha256"] = restoration.cache.digest(path)
            score(decoded, row)
            if row["status"] == "passed":
                path.rename(output / "candidate.osd")
                report.update(status="passed", selected_divisor=divisor, candidate_sha256=row["sha256"])
                return
    report["status"] = "rejected"


def lift_motion(record, names, disk, trim):
    """Rebuild only the supported, coupled strict-descent direction on the tip."""
    if record["status"] != "optimal" or not (record["minimum_focus_lift"] > 0
            and record["base_directional_derivative"] < 0 and record["combined_directional_derivative"] < 0):
        raise ValueError("No positive lift with strict descent")
    members = list(TIP_GROUPS[532])
    motion = np.zeros((len(names), *trim[names[0]].shape))
    seen = set()
    for item in record["coefficients"]:
        slider, axis = item["slider"], item["axis"]
        if (item["vertices"] != members or slider not in names or type(axis) is not int or axis not in (1, 2)
                or (slider, axis) in seen or not np.isfinite(item["value"])):
            raise ValueError("Invalid lift coefficient")
        if not all(np.any(fields[slider][members] != 0, axis=1).all() for fields in (disk, trim)):
            raise ValueError("Unsupported lift coefficient")
        seen.add((slider, axis))
        motion[names.index(slider), members, axis] = item["value"]
    return motion


def screen(capture, control, proposal, output, probe, verify_zaps, report, *, tip_only=False, tip_group=None,
           vertical_trim=False, lift_sha=None):
    lifting = lift_sha is not None
    if sum((tip_only, tip_group is not None, vertical_trim, lifting)) > 1:
        raise ValueError("Choose only one restricted replay mode")
    tip_restricted = tip_only or tip_group is not None or vertical_trim or lifting
    mode = "full_direction"
    if lifting:
        mode = "yz_float_strict_descent"
    elif vertical_trim:
        mode = "vertical_trim"
    elif tip_only:
        mode = "tip_only"
    elif tip_group is not None:
        mode = "tip_group"
    report.update(mode=mode,
                  control_sha256=restoration.cache.digest(control), direction_sha256=restoration.cache.digest(proposal))
    if tip_group is not None:
        report["tip_group"] = tip_group
    expected_proposal = VERTICAL_TRIM_SHA if vertical_trim else PROPOSAL_SHA
    if lifting:
        expected_proposal = lift_sha
    if report["control_sha256"] != restoration.TRIM_SHA or report["direction_sha256"] != expected_proposal:
        raise ValueError("Saved trim or replay source SHA-256 differs")
    identity, state = restoration.read_capture(capture, probe, verify_zaps)
    report.update(capture=identity["run"], fingerprint=identity["fingerprint"], scoring=state["scoring"])
    restoration.cache.verify(state, probe)
    context = restoration.feasibility.pose_context(state, probe)
    sg, locked, freeze, groups = context[0], *context[8:11]
    guards = state["capture"]["guards"]
    halves, quarters = restoration.midpoints(guards), restoration.midpoints(guards, (.25, .75))
    panel = [*guards, *halves, *quarters]
    keys = [row["pose_key"] for row in panel]
    if (len(guards), len(halves), len(quarters), len(set(keys))) != (27, 20, 40, 87):
        raise ValueError("Unexpected scoring panel")
    cloth, morph, mapping = state["cloth"], probe.MorphEngine, state["block_map"]
    disk = cloth["fields"]
    names = sorted(morph.read_osd(str(control))[1])
    eligible = restoration.fit.eligible_fields(state, guards)
    if len(names) != 42 or not set(names) <= set(eligible):
        raise ValueError("Expected the same 42 eligible trim sliders")
    trim = restoration.fit.decode_fields(disk, names, mapping, cloth["xf"], morph, control)
    if lifting:
        source = json.loads(proposal.read_text(encoding="utf-8"))
        if source["status"] != "measured" or any(source[k] != report[k] for k in
                                                  ("control_sha256", "capture", "fingerprint", "scoring")):
            raise ValueError("Lift report and replay context differ")
        direction = lift_motion(source["lift_feasibility"]["directions"][mode], names, disk, trim)
    else:
        rejected = restoration.fit.decode_fields(disk, names, mapping, cloth["xf"], morph, proposal)
        direction = np.array([rejected[name].astype(float) - trim[name] for name in names])
    if not np.isfinite(direction).all() or not np.any(direction):
        raise ValueError("Saved direction must be finite and nonzero")
    tip_region = None
    if tip_restricted:
        tip_region = tip_group_mask(groups, len(sg.verts), 532 if vertical_trim or lifting else tip_group)
        restrict_direction(direction, tip_region, vertical_only=vertical_trim)
        if not np.any(direction):
            raise ValueError("Saved direction has no motion on the tip groups")
        report["allowed_tip_vertices"] = np.flatnonzero(tip_region).tolist()
    report["saved_direction_moved_vertices"] = np.flatnonzero(moved_vertices(direction)).tolist()

    scorer = restoration.PanelScorer(state, probe, context, panel)
    starts = np.asarray(scorer.poses(trim), dtype=float)
    reference = scorer.poses(disk)
    h9b, baseline = geometry_rows(scorer, reference), scorer.score(starts)
    before = restoration.summarize(baseline, restoration.changes(h9b, baseline))
    report["control"] = before
    if not restoration.control_matches(before):
        raise ValueError("Decoded trim did not reproduce the documented control")
    initial_float = float_ids(scorer, starts)
    assert_float_parity(initial_float, baseline)
    slider_before = scorer.sliders(trim, names)
    patch = EdgePatchExperiment().select(report, scorer, reference, starts, groups)
    patch &= ~locked
    selected = [row["edge_id"] for row in report["ranked_edges"]]
    vertices = np.flatnonzero(patch).tolist()
    if id_digest(selected) != RANKS_SHA or id_digest(vertices) != PATCH_SHA:
        raise ValueError("Ranked edges or editable patch differ from the saved run")
    if tip_region is not None and np.any(tip_region & ~patch):
        raise ValueError("Tip groups are not wholly inside the verified editable patch")
    report.update(patch=vertices, slider_count=len(names))
    issues, _, _ = restoration.check_fields(disk, trim, trim, names, locked, freeze, groups,
                                            np.ones(len(sg.verts), dtype=bool))
    if issues:
        raise ValueError("Trim protection check: " + ", ".join(issues))
    slider_specs = [dict(weights={name: 1.}) for name in names]
    basis, columns = restoration.shared_basis([*panel, *slider_specs], names, disk, trim, locked, freeze, groups, patch)
    local, clean = restoration.energy_models(scorer, starts, baseline, patch, report, include_small_faces)
    if len(columns) != 5925 or len(local.tris) != 322:
        raise ValueError("Shared basis or small-face objective differs from the saved run")
    penalty = RelativeEdgePenalty(scorer.rest, reference, starts, basis, tuple(edge[selected] for edge in scorer.edges))
    base_before, _ = restoration.evaluate_energy(local, clean, starts, np.zeros_like(direction), np.zeros(len(columns)))
    edge_before = penalty.value(edge_lengths(starts, penalty.edges))
    combined_before = base_before + edge_before
    if not np.isfinite(combined_before):
        raise ValueError("Nonfinite trim objective")
    neighborhood = Neighborhood(scorer, selected, groups, locked, freeze, report)
    report.update(status="inconclusive", trials=[],
                  control_energy=dict(base=base_before, edge=edge_before, combined=combined_before))
    supported = None

    def score(decoded, row, *, saved_endpoint=False):
        nonlocal supported
        issues, drift, fixed = restoration.check_fields(disk, trim, decoded, names, locked, freeze, groups, patch)
        row.update(protected_drift=drift, fixed_fields_exact=fixed)
        if any(not np.isfinite(field).all() for field in decoded.values()):
            row["reasons"] = issues
            return
        poses = np.asarray(scorer.poses(decoded), dtype=float)
        if not np.isfinite(poses).all():
            row["reasons"] = [*issues, "Nonfinite decoded poses"]
            return
        motion = np.array([decoded[name].astype(float) - trim[name] for name in names])
        issues.extend(check_motion_support(motion, tip_region, row, vertical_only=vertical_trim))
        if vertical_trim or lifting:
            row["tip_z"] = {key: dict(trim=float(starts[i, 532, 2]), decoded=float(poses[i, 532, 2]),
                                      delta=float(poses[i, 532, 2] - starts[i, 532, 2]))
                            for i, key in enumerate(keys) if key in FOCUS_POSES}
        if lifting:
            dz = poses[:, 532, 2] - starts[:, 532, 2]
            row["min_panel_lift"] = float(dz.min())
            if dz.min() < 0 or any(row["tip_z"][key]["delta"] <= 0 for key in
                                   ("WinterOnBustierExact@1", "PlusOnBaphometExact@1", "BustierXL@1")):
                issues.append("Decoded motion violates lift targets")
        coefficients = np.array([motion[slider, ids, axis].mean() for ids, axis, slider in columns])
        try:
            base, _ = restoration.evaluate_energy(local, clean, poses, motion, coefficients)
        except (DegenerateGeometry, np.linalg.LinAlgError):
            base = np.nan
        edge = penalty.value(edge_lengths(poses, penalty.edges))
        combined = base + edge
        if not np.isfinite(base) or base >= base_before:
            issues.append("Decoded base objective did not decrease")
        if not np.isfinite(combined) or combined >= combined_before:
            issues.append("Decoded combined objective did not decrease")
        row["energy"] = {name: value if np.isfinite(value) else None
                         for name, value in (("base", base), ("edge", edge), ("combined", combined))}

        diagnostics = geometry_diagnostics(h9b, baseline, geometry_rows(scorer, poses))
        new_ids = nonempty_ids(diagnostics["new_ids_vs_trim"])
        row.update(introduced_vs_h9b=diagnostics["introduced_vs_h9b"], new_ids_vs_trim=new_ids,
                   cleared_ids_vs_trim=nonempty_ids(diagnostics["cleared_ids_vs_trim"]),
                   new_id_attribution=neighborhood.count_ids(new_ids.values()))
        floats = float_ids(scorer, poses)
        changes = float_changes(initial_float, floats)
        for change in changes.values():
            for vertex in change["added"]:
                neighborhood.endpoint(vertex)
        issues.extend(f"float_n regression at {key}" for key, change in changes.items()
                      if change["after"] > change["before"])
        regressions = restoration.slider_regressions(slider_before, scorer.sliders(decoded, names))
        for data in regressions.values():
            data["attribution"] = neighborhood.count_ids([data["new_ids"]])
        metrics = scorer.probe.Metrics
        peaks = [metrics.count_bad_edges(scorer.rest, pose, *scorer.edges)[1] for pose in poses]
        worst = int(np.argmax(peaks))
        peak = float(peaks[worst])
        quick = dict(contact={}, spikes=sum(len(masks.get("spike", ())) for masks in new_ids.values()),
                     peak=peak, introduced=diagnostics["introduced_vs_h9b"])
        reasons = restoration.decide(before, quick, new_ids, regressions, issues)
        growth, tips = neighborhood.changes(starts, poses, keys)
        row.update(float_changes=changes, slider_regressions=regressions, sliders_scored=len(names),
                   peak_stretch=peak if np.isfinite(peak) else None, worst_stretch_pose=keys[worst],
                   edge_changes=growth, tip_edges=tips, area_loss=neighborhood.area_losses(starts, poses, keys),
                   focus_measurements=focus_measurements(scorer.tris, starts, poses, keys),
                   reasons=reasons)
        if reasons and not saved_endpoint:
            return
        scored = scorer.score(poses)
        assert_float_parity(floats, scored)
        after = restoration.summarize(scored, restoration.changes(h9b, scored))
        issues.extend(f"mid_cross regression at {key}" for key, item in scored.items()
                      if item["judge"]["mid_cross"] > baseline[key]["judge"]["mid_cross"])
        reasons = restoration.decide(before, after, new_ids, regressions, issues)
        row.update(full_judge=True, candidate=after, reasons=reasons)
        if not saved_endpoint and not reasons:
            if supported is None:
                supported, _ = restoration.audit.supported_pre_stress(state, morph, context, eligible)
            row["audit"] = restoration.audit.audit(probe, state, sg, panel, names, trim, decoded,
                                                  seed_label="clearance_control", replacement_start=supported)
            row["status"] = "passed"

    if not tip_restricted:
        endpoint = dict(scale=1., divisor=1, status="diagnostic", full_judge=False, reasons=[])
        report["saved_endpoint"] = endpoint
        score(rejected, endpoint, saved_endpoint=True)

    def decode_fraction(divisor, path):
        return restoration.fit.serialize(trim, direction / divisor, names, mapping, cloth["xf"], morph, path)

    replay_scales(output, report, decode_fraction, score, include_full=tip_restricted)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("proposal", type=Path)
    parser.add_argument("--verify-zaps", action="store_true", required=True)
    tip_mode = parser.add_mutually_exclusive_group()
    tip_mode.add_argument("--tip-only", action="store_true", help="Replay only the saved motion on the two tip groups")
    tip_mode.add_argument("--tip-group", type=int, choices=TIP_GROUPS,
                          help="Replay only the saved motion on the named tip group")
    tip_mode.add_argument("--vertical-trim", action="store_true",
                          help="Replay only the saved Z motion on the 532 group from the deeper trim")
    tip_mode.add_argument("--lift-sha", help="Replay strict YZ descent from a reviewed feasibility JSON with this SHA-256")
    parser.add_argument("--output", type=Path, required=True, help="Fresh run directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    started = perf_counter()
    probe = restoration.ws5_cached.load_probe()
    report = dict(status="blocked", reasons=[])
    try:
        screen(args.capture, args.control, args.proposal, args.output, probe, args.verify_zaps, report,
               tip_only=args.tip_only, tip_group=args.tip_group, vertical_trim=args.vertical_trim, lift_sha=args.lift_sha)
    except (ValueError, OSError, RuntimeError, KeyError, np.linalg.LinAlgError) as exc:
        report["reasons"].append(str(exc))
    report.update(seconds=perf_counter() - started, peak_rss_bytes=probe.peak_working_set_bytes())
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(f"Gorget edge-direction replay {report['status']}. See {path}", flush=True)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
