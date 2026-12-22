"""Measure local tip protrusion and the lower outline on the saved Gorget panel."""
import argparse
from collections import deque
import json
from pathlib import Path

import numpy as np

import ws5_gorget_restoration as restoration
from ws5_gorget_edge_direction import TIP_GROUPS, tip_group_mask
from ws5_tip_protrusion_synthetic import DegenerateFrame, MIN_AREA_RETENTION, local_frame


PREVIEW_SHA = "d26cdf4751d6d1395ccb8bbfd8367ea3cb85581a58f4ed17cbefc56bb2ddf43f"
RIM = (531, 533)
TIP, UPPER = 532, 1317
ANCHORS = (1804, 717, 1503)
OUTLINE_POSES = ("WinterOnBustierExact@1", "PlusOnBaphometExact@1", "PlusOnBaphomet@1", "BustierXL@1")
EPS = 1e-9


def anchor_topology(edges, vertex_count):
    graph = [set() for _ in range(vertex_count)]
    for a, b in zip(*edges, strict=True):
        graph[a].add(b)
        graph[b].add(a)
    distance = {TIP: 0}
    queue = deque([TIP])
    while queue:
        vertex = queue.popleft()
        for adjacent in graph[vertex]:
            if adjacent not in distance:
                distance[adjacent] = distance[vertex] + 1
                queue.append(adjacent)
    landmarks = (*RIM, *ANCHORS, TIP, UPPER)
    if len(set(landmarks)) != len(landmarks) or any(vertex not in distance for vertex in landmarks):
        raise ValueError("Expected distinct landmarks connected to the tip in active topology")
    return {vertex: dict(hops_from_tip=distance[vertex], neighbors=sorted(map(int, graph[vertex])))
            for vertex in landmarks}


def reconstruct(trim, candidate, names, groups, locked, freeze, disk):
    count = next(iter(trim.values())).shape[0]
    region = tip_group_mask(groups, count)
    changed = np.any([np.any(candidate[name] != trim[name], axis=1) for name in names], axis=0)
    if not np.array_equal(changed, region):
        raise ValueError("Preview must move exactly the two verified tip groups")
    for fields, patch in ((trim, np.ones(count, bool)), (candidate, region)):
        issues, _, _ = restoration.check_fields(disk, trim, fields, names, locked, freeze, groups, patch)
        if issues:
            raise ValueError("Decoded protection check: " + ", ".join(issues))
    variants = dict(trim=trim, both=candidate)
    for vertex, group in TIP_GROUPS.items():
        isolated = dict(trim)
        for name in names:
            isolated[name] = trim[name].copy()
            isolated[name][list(group)] = candidate[name][list(group)]
        variants[f"group_{vertex}"] = isolated
    return variants


def lower_outline(vertices, edges, samples):
    """Minimum Z at each X across intersecting edges of the active mesh."""
    a, b = (vertices[index] for index in edges)
    low, high = np.minimum(a[:, 0], b[:, 0]), np.maximum(a[:, 0], b[:, 0])
    rows = []
    for x in samples:
        valid = (low <= x) & (x <= high)
        left, right = a[valid], b[valid]
        if not len(left):
            rows.append(None)
            continue
        width = right[:, 0] - left[:, 0]
        fraction = np.divide(x - left[:, 0], width, out=np.zeros_like(width), where=width != 0.)
        z = np.where(width == 0., np.minimum(left[:, 2], right[:, 2]),
                     left[:, 2] + fraction * (right[:, 2] - left[:, 2]))
        rows.append(float(z.min()))
    return rows


def frame_metrics(vertices, anchor):
    left, right = vertices[list(RIM)]
    origin, tangent, outward, normal = local_frame(left, right, vertices[anchor])
    offset = vertices[TIP] - origin
    span = np.linalg.norm(right - left)
    support = vertices[anchor] - origin
    depth = -float(support @ outward)
    lateral = float(offset @ tangent)
    signed = float(offset @ outward)
    normal_offset = float(offset @ normal)
    return dict(signed_protrusion=signed, normal_offset=normal_offset,
                rim_line_distance=float(np.linalg.norm(offset - lateral * tangent)),
                rim_span=float(span), anchor_depth=depth,
                conditioning=float(min(span, depth) / max(span, np.linalg.norm(support)))), outward


def measure_pose(variants, edges, tris, areas, outline=False):
    trim = variants["trim"]
    rows = {}
    trim_areas = areas(trim, tris)
    samples = trim[TIP, 0] + np.linspace(-.5, .5, 201)
    reference_frames = {}
    for anchor in ANCHORS:
        try:
            reference_frames[anchor] = frame_metrics(trim, anchor)
        except DegenerateFrame as exc:
            reference_frames[anchor] = str(exc)
    baseline_outline = lower_outline(trim, edges, samples) if outline else None
    for name, vertices in variants.items():
        if not np.isfinite(vertices).all():
            raise ValueError(f"Nonfinite posed vertices in {name}")
        drift = float(np.linalg.norm(vertices[list((*RIM, *ANCHORS))] - trim[list((*RIM, *ANCHORS))], axis=1).max())
        if drift:
            raise ValueError(f"Fixed landmark drift in {name}")
        row = rows[name] = dict(edge_length=float(np.linalg.norm(vertices[TIP] - vertices[UPPER])),
                                tip_delta_xyz=(vertices[TIP] - trim[TIP]).tolist(), anchor_drift=drift, frames={})
        signs = set()
        for anchor, baseline in reference_frames.items():
            if isinstance(baseline, str):
                row["frames"][anchor] = dict(status="degenerate", reason=baseline)
                continue
            metric, outward = frame_metrics(vertices, anchor)
            old, old_outward = baseline
            metric["outward_axis_change"] = float(np.linalg.norm(outward - old_outward))
            for key in ("signed_protrusion", "normal_offset", "rim_line_distance"):
                metric[f"{key}_delta"] = metric[key] - old[key]
            change = metric["signed_protrusion_delta"]
            signs.add(0 if abs(change) <= EPS else int(np.sign(change)))
            row["frames"][anchor] = metric
        row["anchor_conflict"] = len(signs) > 1
        retention = [float(new / old) if old > 0. else None
                     for new, old in zip(areas(vertices, tris), trim_areas, strict=True)]
        row["face_area_retention"] = retention
        row["compressed_face_positions"] = [i for i, value in enumerate(retention)
                                            if value is not None and value < MIN_AREA_RETENTION]
        if outline:
            profile = baseline_outline if name == "trim" else lower_outline(vertices, edges, samples)
            delta = [None if after is None or before is None else after - before
                     for after, before in zip(profile, baseline_outline, strict=True)]
            observed = [value for value in delta if value is not None]
            row["outline"] = dict(x_start=float(samples[0]), x_step=.005, z=profile, delta_z=delta,
                                  comparable_samples=len(observed), min_delta=min(observed, default=None),
                                  max_delta=max(observed, default=None))
            outline_signs = {int(np.sign(value)) for value in observed if abs(value) > EPS}
            row["outline_conflict"] = bool(signs & outline_signs)
    return rows


def screen(capture, trim_path, preview, probe, report):
    report.update(trim_sha256=restoration.cache.digest(trim_path), preview_sha256=restoration.cache.digest(preview))
    if (report["trim_sha256"], report["preview_sha256"]) != (restoration.TRIM_SHA, PREVIEW_SHA):
        raise ValueError("Expected verified trim and six-vertex preview SHA-256")
    identity, state = restoration.read_capture(capture, probe, True)
    restoration.cache.verify(state, probe)
    context = restoration.feasibility.pose_context(state, probe)
    sg, edges = context[0], context[5]
    locked, freeze, groups = context[8:11]
    guards = state["capture"]["guards"]
    halves, quarters = restoration.midpoints(guards), restoration.midpoints(guards, (.25, .75))
    panel = [*guards, *halves, *quarters]
    keys = [item["pose_key"] for item in panel]
    if (len(guards), len(halves), len(quarters), len(set(keys))) != (27, 20, 40, 87) or not set(OUTLINE_POSES) <= set(keys):
        raise ValueError("Unexpected panel or missing outline poses")
    morph = probe.MorphEngine
    names = sorted(morph.read_osd(str(trim_path))[1])
    if len(names) != 42 or not set(names) <= set(restoration.fit.eligible_fields(state, guards)):
        raise ValueError("Unexpected trim slider support")
    cloth = state["cloth"]
    disk = cloth["fields"]
    inputs = disk, names, state["block_map"], cloth["xf"], morph
    trim = restoration.fit.decode_fields(*inputs, trim_path)
    decoded = restoration.fit.decode_fields(*inputs, preview)
    variants = reconstruct(trim, decoded, names, groups, locked, freeze, disk)
    topology = anchor_topology(edges, len(sg.verts))
    incident = np.flatnonzero(np.isin(sg.tris, np.flatnonzero(tip_group_mask(groups, len(sg.verts)))).any(axis=1))
    stack = morph.stack_weighted_deltas
    report.update(capture=identity["run"], fingerprint=identity["fingerprint"], anchor_topology=topology,
                  rim=list(RIM), tip=TIP, upper=UPPER, anchors=list(ANCHORS), moved_groups=TIP_GROUPS,
                  face_ids=incident.tolist(), faces=sg.tris[incident].tolist(), compression_threshold=MIN_AREA_RETENTION,
                  interpretation="Positive protrusion points away from the interior. Positive outline delta is upward in asset Z. "
                                 "Conflict flags compare the direction of nonzero changes in the same pose.",
                  poses={})
    for spec in panel:
        posed = {name: (sg.verts + stack(fields, spec["weights"], sg.verts)).astype(float)
                 for name, fields in variants.items()}
        key = spec["pose_key"]
        report["poses"][key] = measure_pose(posed, edges, sg.tris[incident], probe.Metrics.tri_areas,
                                           outline=key in OUTLINE_POSES)
    report["status"] = "measured"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "trim", "preview"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--verify-zaps", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(status="blocked")
    try:
        screen(args.capture, args.trim, args.preview, restoration.ws5_cached.load_probe(), report)
    except (KeyError, ValueError, OSError, RuntimeError) as exc:
        report["reason"] = str(exc)
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(f"Gorget protrusion {report['status']}. See {path}")
    return int(report["status"] != "measured")


if __name__ == "__main__":
    raise SystemExit(main())
