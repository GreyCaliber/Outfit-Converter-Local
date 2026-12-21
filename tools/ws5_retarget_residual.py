"""Localize residual cached Judge contact without changing the Judge."""
import argparse
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_floor_gate import _confirmed_hits
from ws5_retarget_shared import reverse_witnesses
from ws5_spike_relax import midpoints
from ws5_tucked_audit import _submasks


@lru_cache(maxsize=None)
def adaptive_bary(subdivisions):
    """Reconstruct the Judge's interior grid, excluding earlier sample locations."""
    n = subdivisions
    points = []
    for i in range(n + 1):
        for j in range(n + 1 - i):
            xyz = (i, j, n - i - j)
            if n in xyz or (n % 2 == 0 and xyz.count(n // 2) == 2) or len(set(xyz)) == 1:
                continue
            points.append(xyz)
    return np.asarray(points, dtype=float) / n


def forward_ids(m, posed, tris, surface, rest_surface, oracle, scoring):
    u, v = oracle["eu"], oracle["ev"]
    z = oracle["rest_body_z"]
    vertices, depth = _confirmed_hits(posed, surface, rest_surface, oracle["vert_ok"], z, scoring, m)
    edges, _ = _confirmed_hits((posed[u] + posed[v]) * .5, surface, rest_surface,
                                oracle["edge_ok"], (z[u] + z[v]) * .5, scoring, m)
    face_ids = np.flatnonzero(oracle["tri_ok"])
    corners = tris[face_ids]
    faces, _ = _confirmed_hits(posed[tris].mean(axis=1), surface, rest_surface,
                                oracle["tri_ok"], z[tris].mean(axis=1), scoring, m)
    # An independent edge, centroid or adaptive hit cannot be explained by a floor vertex.
    if edges.any():
        face_edges = np.sort(np.stack((tris, np.roll(tris, 1, axis=1)), axis=-1), axis=-1)
        edge_keys = u * len(posed) + v
        edge_order = edge_keys.argsort()
        face_keys = face_edges @ np.array([len(posed), 1])
        real = face_edges[..., 0] != face_edges[..., 1]
        edge_ids = edge_order[np.searchsorted(edge_keys[edge_order], np.where(real, face_keys, edge_keys[0]))]
        faces |= oracle["tri_ok"] & (real & edges[edge_ids]).any(axis=1)

    p = posed[corners]
    longest = np.linalg.norm(p - np.roll(p, 1, axis=1), axis=2).max(axis=1)
    subdivisions = np.where(longest > 2.5, np.clip(np.ceil(longest / 1.5), 4, 8), 0)
    for n in np.unique(subdivisions[subdivisions > 0]).astype(int):
        selected = subdivisions == n
        bary = adaptive_bary(n)
        xyz = np.einsum("sc,mcj->msj", bary, p[selected]).reshape(-1, 3)
        ref_z = np.einsum("sc,mc->ms", bary, z[corners[selected]]).ravel()
        hit, _ = _confirmed_hits(xyz, surface, rest_surface, np.ones(len(xyz), bool), ref_z, scoring, m)
        faces[face_ids[selected]] |= hit.reshape(-1, len(bary)).any(axis=1)
    return vertices, depth, edges, faces


def regions(rest, edges, active, rest_surface, metrics):
    u, v = edges
    seam = metrics._coincident_seam_pairs(rest)
    if len(seam):
        u, v = np.r_[u, seam[:, 0]], np.r_[v, seam[:, 1]]
    keep = active[u] & active[v]
    links = csr_matrix((np.ones(keep.sum()), (u[keep], v[keep])), shape=(len(rest), len(rest)))
    _, labels = connected_components(links, directed=False)
    result = []
    for label in np.unique(labels[active]):
        ids = np.flatnonzero(active & (labels == label))
        center = rest[ids].mean(axis=0)
        result.append(dict(region=metrics.landmark_label(center, rest_surface),
                           vertices=ids.tolist(), rest_center=center.tolist()))
    return sorted(result, key=lambda region: -len(region["vertices"]))


def run(capture, replay, output, *, anchors=None):
    probe = ws5_cached.load_probe()
    identity, raw = cache.read_bundle(capture / "replay_cache")
    replay_data = json.loads(replay.read_bytes())
    if identity["run"] != replay_data["capture"]:
        raise ValueError("Replay report capture mismatch")
    state = cache.restore(raw, probe)
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    sg, _, samples, rest_surface, oracle, edges, _, _, locked, _, _, _ = feasibility.pose_context(state, probe)
    rest, tris = sg.verts.astype(float), sg.tris
    m, morph = probe.Metrics, probe.MorphEngine
    ref = state["capture"]["ref"]
    ref_surface = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    submasks, _ = _submasks(sg.verts, tris, rest_surface, ref_surface, samples, m)
    floor = locked & submasks["rest_tri_bleed"] & ~submasks["rest_vert"]
    artifact = replay.with_name(replay_data["artifact"])
    names = list(morph.read_osd(str(artifact))[1])
    guards = state["capture"]["guards"]
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Ineligible artifact fields")
    disk = cloth["fields"]
    fields = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, artifact)
    reference = disk
    if anchors is not None:
        anchor_names = list(morph.read_osd(str(anchors))[1])
        if not set(anchor_names) <= set(fit.eligible_fields(state, guards)):
            raise ValueError("Ineligible anchor fields")
        reference = fit.decode_fields(disk, anchor_names, state["block_map"], cloth["xf"], morph, anchors)
    if any(np.any(fields[n][locked] != reference[n][locked]) for n in names):
        raise ValueError("Decoded artifact changed locked fields")
    patch = np.zeros(len(rest), dtype=bool)
    patch[replay_data["patch_vertices"]] = True
    face_ids = np.flatnonzero(oracle["tri_ok"])
    u, v = edges
    rest_length = np.linalg.norm(rest[u] - rest[v], axis=1)
    cap = np.maximum(rest_length + 4., np.maximum(4., 3. * np.maximum(rest_length, .25)))
    panel = [*guards, *midpoints(guards), *midpoints(guards, (.25, .75))]
    report = {}
    parity = []
    for p in panel:
        key, weights = p["pose_key"], p["weights"]
        posed = (sg.verts + morph.stack_weighted_deltas(fields, weights, sg.verts)).astype(float)
        surface = m.prepare_body_surface(body.base_verts + morph.stack_weighted_deltas(
            body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr)
        vertices, depth, edge_hit, independent = forward_ids(m, posed, tris, surface, rest_surface, oracle, scoring)
        floor_vertices = vertices & floor
        other_vertices = vertices & ~floor
        nonfloor_faces = independent | (oracle["tri_ok"] & other_vertices[tris].any(axis=1))
        floor_faces = oracle["tri_ok"] & floor_vertices[tris].any(axis=1) & ~nonfloor_faces
        rows, near, _, _, _, _, hit = reverse_witnesses(
            m, surface, posed, tris[face_ids], rest, body.base_verts, oracle,
            {**scoring, "poke_max_dist": m.DEFAULT_POKE_MAX_DIST})
        reverse_faces = np.unique(face_ids[near[hit]])
        reverse_body = rows[hit.any(axis=1)]
        actual = [int(vertices.sum()), int((floor_faces | nonfloor_faces).sum()), len(reverse_body)]
        score = replay_data["poses"][key]["score"]
        expected = [score[k] for k in ("pen_confirmed", "pen_tris", "body_poke")]
        if actual != expected:
            parity.append(dict(pose=key, localized=actual, reported=expected))
        active = other_vertices.copy()
        active[tris[nonfloor_faces].ravel()] = True
        active[tris[reverse_faces].ravel()] = True
        active[np.r_[u[edge_hit], v[edge_hit]]] = True
        excess = np.linalg.norm(posed[u] - posed[v], axis=1) - cap
        report[key] = dict(
            score=score, floor_vertices=np.flatnonzero(floor_vertices).tolist(),
            other_vertices=np.flatnonzero(other_vertices).tolist(),
            locked_other_vertices=np.flatnonzero(other_vertices & locked).tolist(),
            vertex_depths={int(i): float(-depth[i]) for i in np.flatnonzero(vertices)},
            floor_only_triangles=np.flatnonzero(floor_faces).tolist(),
            other_triangles=np.flatnonzero(nonfloor_faces).tolist(),
            locked_other_triangles=np.flatnonzero(nonfloor_faces & locked[tris].all(axis=1)).tolist(),
            triangles_outside_recovery_patch=np.flatnonzero(nonfloor_faces & ~patch[tris].any(axis=1)).tolist(),
            edges=np.flatnonzero(edge_hit).tolist(),
            reverse_body_vertices=reverse_body.tolist(), reverse_triangles=reverse_faces.tolist(),
            regions=regions(rest, edges, active, rest_surface, m),
            over_limit_edges=[dict(vertices=[int(u[i]), int(v[i])], excess=float(excess[i]))
                              for i in np.flatnonzero(excess > 0.)])
    source_shape = state["capture"]["pre_sg"]
    engine = state["capture"]["engine"]
    lock_masks = probe.lock_masks(engine, source_shape)
    lock_masks.pop("front_chest", None)  # This is an X constraint, not a full lock.
    reasons = probe.cannot_push_reasons(engine, source_shape)
    sources = {name: np.flatnonzero(mask & locked).tolist()
               for name, mask in {**lock_masks, **reasons, **submasks}.items()}
    output.write_text(json.dumps(dict(capture=identity["run"], artifact=str(artifact),
                                      anchors=str(anchors) if anchors else "h9b",
                                      locked_vertices=np.flatnonzero(locked).tolist(), lock_sources=sources,
                                      triangles=tris.tolist(), parity_mismatches=parity, poses=report),
                                 allow_nan=False), encoding="utf-8")
    print(f"{len(report)} poses, {len(parity)} witness-count mismatches. Report: {output}")
    if parity:
        raise ValueError("Localized witness counts disagree with the cached Judge report")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, help="Source-refit OSD supplying locked coordinates")
    args = parser.parse_args()
    run(args.capture, args.replay, args.output, anchors=args.anchors)
