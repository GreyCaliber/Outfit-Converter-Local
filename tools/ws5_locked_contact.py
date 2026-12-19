"""Probe whether movable neighbors can reduce contact around locked vertices."""
import json

import numpy as np

import ws5_feasibility as feasibility
import ws5_replay_cache as cache
from ws5_slider_fit import extended_contact, interior_samples


def run(state, probe, target_report, source_run, manifest):
    evidence = json.loads(target_report.read_bytes())
    if evidence["source_run"] != source_run or evidence["manifest_sha256"] != manifest:
        raise ValueError("Target report is from a different capture")
    trial = evidence["trials"]["P16b6"]
    capture, cloth, body, scoring = (state[key] for key in ("capture", "cloth", "body", "scoring"))
    sg, mean, samples, rest, oracle, (u, v), _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    vertices, triangles = sg.verts, sg.tris
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    reasons = probe.cannot_push_reasons(capture["engine"], capture["pre_sg"])
    binding = capture["pre_sg"].binding
    guards = {g["pose_key"]: g["weights"] for g in capture["guards"]}
    results = {}
    target_file = target_report.parent / trial["target_file"]
    endpoints = ("BustierXL@1", feasibility.FULL_PLUS)
    with np.load(target_file, allow_pickle=False) as targets:
        for key in endpoints:
            weights = guards[key]
            start = targets[key]
            disk = vertices + stack(cloth["fields"], weights, vertices)
            surface = metrics.prepare_body_surface(
                body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr)
            def confirmed(x):
                q = metrics.query_signed_distance(x.astype(float), surface,
                    eps=float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS)))
                hit = q["confirmed"] & oracle["vert_ok"]
                if scoring.get("exclude_overhang", True):
                    hit &= np.abs(rest.tri_centers[q["nearest_tri"], 2] - oracle["rest_body_z"]) <= float(
                        scoring.get("overhang_dz", metrics.DEFAULT_OVERHANG_DZ))
                return hit, q["signed_dist"]

            def judge(x):
                return probe.judge_snapshot(sg, x, surface, rest, oracle, scoring, key)

            source = trial["poses"][key]["modes"]["coupled"]
            base = state["scores"][key]["h9b_disk"]
            prior = judge(start)
            if prior != source["attempts"][source["best"]]["score"] or np.any(start[locked] != disk[locked]):
                raise ValueError("Starting target failed score or lock verification")
            hit, distance = confirmed(start)
            if int(hit.sum()) != prior["pen_confirmed"]:
                raise ValueError("Confirmed vertex audit disagrees with judge")
            witnesses = [dict(vertex=int(i), depth=float(-distance[i]),
                              reasons=[name for name, mask in reasons.items() if mask[i]],
                              rest_signed=float(binding["base_signed"][i]),
                              rest_distance=float(binding["base_dist"][i]),
                              alignment=float(binding["max_dot"][i]))
                         for i in np.flatnonzero(hit & locked)]
            region = hit & locked
            for _ in range(2):
                expand = region.copy()
                expand[u[region[v]]] = True
                expand[v[region[u]]] = True
                region = expand
                for group in groups:
                    if region[group].any():
                        region[group] = True
            movable = region & ~locked
            grids = interior_samples(vertices, start, triangles, oracle, samples)
            attempts = {}
            for gain in (.25, .5, 1.):
                posed = start.copy()
                for _ in range(8):
                    shift, _ = extended_contact(
                        posed, surface, rest, grids, oracle, triangles, metrics, scoring, vertices)
                    shift = gain * (shift + .25 * (mean @ shift))
                    shift[~movable] = 0.
                    delta = feasibility.constrain(posed.astype(float) - disk + shift, locked, freeze, groups)
                    posed = (disk + delta).astype(disk.dtype)
                if np.any(posed[locked] != start[locked]) or np.any(posed[freeze, 0] != start[freeze, 0]):
                    raise ValueError("A protected coordinate moved")
                move = posed.astype(float) - disk
                if any(np.abs(move[group] - move[group[0]]).max() > 2e-5 for group in groups):
                    raise ValueError("A coupled group changed its relative offsets")
                hit_after, _ = confirmed(posed)
                if not np.array_equal(hit_after[locked], hit[locked]):
                    raise ValueError("Locked vertex classification changed")
                score = judge(posed)
                rms = float(np.sqrt(np.mean(np.sum((posed - disk) ** 2, axis=1))))
                attempts[f"{gain:.2f}"] = dict(score=score, rms=rms, failures=feasibility.failures(score, base, rms),
                                               local_rms=float(np.sqrt(np.mean(np.sum((posed - start) ** 2, axis=1)))))
            results[key] = dict(baseline=base, start=prior, locked_witnesses=witnesses,
                                movable_support=np.flatnonzero(movable).tolist(), attempts=attempts)
    return dict(selected="h9b", reason="locked_contact_floor", source_target_run=evidence["run"],
                target_sha256=cache.digest(target_file), poses=results)
