"""Read-only origin trace for recurring Cloak-main neck contacts."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_floor_gate import _confirmed_hits
from ws5_retarget_residual import forward_ids
from ws5_retarget_shared import reverse_witnesses


def run(root, output):
    probe = ws5_cached.load_probe()
    m, morph = probe.Metrics, probe.MorphEngine
    stack = morph.stack_weighted_deltas
    current = root / "ws5_retarget_auto/cloak_residual"
    preview = root / "ws5_cached_20261219_215059_442_p25684"
    replay = json.loads((current / "cloak_main.json").read_bytes())
    screen = json.loads((preview / "screening.json").read_bytes())
    trial = screen["trials"]["P21f-zext"]

    def load(run_id):
        identity, raw = cache.read_bundle(root / run_id / "replay_cache")
        if identity["run"] != run_id:
            raise ValueError("Capture identity mismatch")
        return cache.restore(raw, probe)

    state, older = load(replay["capture"]), load(screen["source_run"])
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    for key in ("v", "t_active", "xf"):
        np.testing.assert_array_equal(cloth[key], older["cloth"][key])
    for key in ("base_verts", "base_tri_arr"):
        np.testing.assert_array_equal(getattr(body, key), getattr(older["body"], key))
    disk, old_disk = cloth["fields"], older["cloth"]["fields"]
    guards = state["capture"]["guards"]
    old_guards = {p["pose_key"]: p["weights"] for p in older["capture"]["guards"]}
    if any(p["weights"] != old_guards[p["pose_key"]] for p in guards):
        raise ValueError("Archived preview uses different guard weights")

    def decode(path, fields, source):
        names = list(morph.read_osd(str(path))[1])
        return fit.decode_fields(fields, names, source["block_map"], source["cloth"]["xf"], morph, path)

    archived_path = preview / "P21f-zext/p21f_witness_4.osd"
    if hashlib.sha256(archived_path.read_bytes()).hexdigest() != trial["artifact_sha256"]:
        raise ValueError("P21f OSD hash differs from the archived report")
    p21f = decode(archived_path, old_disk, older)
    generated = decode(current / replay["artifact"], disk, state)
    sg, _, _, rest_surface, oracle, _, _, _, locked, _, _, _ = feasibility.pose_context(state, probe)
    rest, tris = sg.verts.astype(float), sg.tris
    vertices = np.array([833, 1060, 1518])
    faces = np.array([373, 1202, 2548])
    active_faces = np.flatnonzero(oracle["tri_ok"])
    if not np.all(locked[np.r_[vertices, tris[faces].ravel()]]):
        raise ValueError("Expected witness coordinates to be locked")
    source_records = state["capture"]["trace"]["sliders"]
    fixed = state["fixed_context"]
    authored = {**fixed, **{name: row["authored_input"] for name, row in source_records.items()
                           if row["authored_input"] is not None}}
    conformed = {**fixed, **{name: source_records[name]["conform_delta"]
                             for name in state["capture"]["editable"]
                             if source_records[name]["conform_delta"] is not None}}
    reports = {}
    for p in guards:
        key, weights = p["pose_key"], p["weights"]
        body_posed = body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts)
        old_body_posed = older["body"].base_verts + stack(
            older["body"].body_eval_deltas, weights, older["body"].base_verts)
        np.testing.assert_array_equal(body_posed, old_body_posed)
        surface = m.prepare_body_surface(body_posed, body.base_tri_arr)

        def pose(fields):
            return (sg.verts + stack(fields, weights, sg.verts)).astype(float)

        np.testing.assert_array_equal(pose(disk), pose(old_disk))
        snapshots = dict(rest_cloth=rest, authored_and_fixed=pose(authored), conformed=pose(conformed),
                         completed_pre_stress=pose(state["completed_pre"]))
        snapshots.update((f"stress:{name}", poses[key].astype(float))
                         for name, poses in state["stress_stages"] if name != "pre_stress")
        snapshots.update(h9b=pose(disk), seedless=pose(generated), p21f=pose(p21f))
        rows = {}
        for label, posed in snapshots.items():
            confirmed, signed = _confirmed_hits(
                posed[vertices], surface, rest_surface, oracle["vert_ok"][vertices],
                oracle["rest_body_z"][vertices], scoring, m)
            vertex_hits, _, _, independent = forward_ids(m, posed, tris, surface, rest_surface, oracle, scoring)
            face_hits = independent | (oracle["tri_ok"] & vertex_hits[tris].any(axis=1))
            body_ids, near, _, _, _, gaps, hits = reverse_witnesses(
                m, surface, posed, tris[active_faces], rest, body.base_verts, oracle,
                {**scoring, "poke_max_dist": m.DEFAULT_POKE_MAX_DIST})
            if label in ("p21f", "seedless"):
                expected = (trial if label == "p21f" else replay)["poses"][key]["score"]
                observed = (vertex_hits.sum(), face_hits.sum(), hits.any(axis=1).sum())
                if observed != tuple(expected[k] for k in ("pen_confirmed", "pen_tris", "body_poke")):
                    raise ValueError(f"{label} contact counts differ at {key}: {observed}")
            body_rows, face_cols = np.nonzero(hits & np.isin(active_faces[near], faces))
            rows[label] = dict(
                vertices={int(i): dict(confirmed=bool(hit), signed_distance=float(sd))
                          for i, hit, sd in zip(vertices, confirmed, signed)},
                penetrating_faces=faces[face_hits[faces]].tolist(),
                reverse=[dict(body=int(body_ids[b]), face=int(active_faces[near[b, f]]),
                              depth=float(gaps[b, f])) for b, f in zip(body_rows, face_cols)])
        reports[key] = rows
    output.write_text(json.dumps(dict(capture=replay["capture"], preview_capture=screen["source_run"],
                                      preview_artifact=str(archived_path), poses=reports),
                                 allow_nan=False), encoding="utf-8")
    print(f"{len(reports)} matched guards. Trace: {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.runs, args.output)
