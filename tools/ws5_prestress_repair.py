"""Test the P13a edits at the input to the existing H9b stress solver."""

import hashlib
import json
from types import SimpleNamespace

import numpy as np

import ws5_authored_spike as authored
import ws5_native_context as context
from ws5_native_endpoint import outcome
import ws5_upstream


LABEL = "pre_stress_authored_repair"
# Count signature from the recorded Steel P13a run, ordered by pose key.
CONTROL = "862ced5175e0fc01363b2729c692ba54372d4507a2ad87c0eb88542fdb56b79d"
COUNTS = ("spike_verts", "fold_tris", "pen_confirmed", "pen_tris", "body_poke", "stretch_edges")


def control_signature(report):
    rows = [
        [pose, [[int(scores[label][key]) for key in COUNTS] for label in ("h9b", authored.LABEL)]]
        for pose, scores in sorted(report.get("poses", {}).items())
    ]
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def inject(fields, disk_field, control):
    original = fields[authored.SLIDER]
    repair = control["field"] - disk_field
    if repair.shape != original.shape or not np.isfinite(repair).all():
        raise ValueError("Invalid P13a edit field")
    if repair[control["protected"]].any() or repair[control["freeze_x"], 0].any():
        raise ValueError("P13a edit moves protected support")
    active = np.any(repair != 0, axis=1)
    edited = original.copy()
    edited[active] += repair[active]
    return {**fields, authored.SLIDER: edited}, active


def spike_changes(before, edited, replayed, disk, final):
    return dict(
        pre_removed=np.flatnonzero(before & ~edited).tolist(),
        pre_introduced=np.flatnonzero(edited & ~before).tolist(),
        disk_removed=np.flatnonzero(disk & ~final).tolist(),
        disk_introduced=np.flatnonzero(final & ~disk).tolist(),
        restored_after_replay=np.flatnonzero(before & ~edited & replayed).tolist(),
        restored_on_disk=np.flatnonzero(before & ~edited & final).tolist(),
    )


def run(converter, capture, cloth, body, completed_pre, post_report, control, retained_authored,
        morph, metrics, scoring, judge, measures):
    result = dict(selected="h9b", accepted=False, strict_shadow_pass=False)
    signature = control_signature(post_report)
    result["post_stress_control"] = dict(
        matched=post_report.get("changed_vertices") == 69 and signature == CONTROL,
        signature=signature, changed_vertices=post_report.get("changed_vertices"),
        candidate_totals=post_report.get("candidate_totals"),
    )
    if not result["post_stress_control"]["matched"] or "field" not in control:
        return dict(result, reason="p13a_control_mismatch")

    disk, pre = cloth["fields"], capture["fields"]
    slider = authored.SLIDER
    editable, stress, guards = set(capture["editable"]), capture["stress"], capture["guards"]
    if slider not in editable or slider not in pre or slider not in completed_pre or slider not in disk:
        return dict(result, reason="missing_editable_pre_stress_field")
    try:
        injected, active = inject(pre, disk[slider], control)
        trial = ws5_upstream.replay(
            converter, capture["engine"], capture["pre_sg"], injected, editable, stress,
        )
        final, changes = context.materialize(
            trial, pre, capture["legacy"], disk, editable, context.tier3_sliders(stress),
            cloth["xf"], morph, retained_authored=retained_authored,
        )
    except ValueError as exc:
        return dict(result, reason=str(exc))

    sg = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
    stack = morph.stack_weighted_deltas
    score = ws5_upstream.evaluate(
        SimpleNamespace(ref=body), sg, disk, final, guards, scoring, metrics, stack, judge,
        candidate_label=LABEL, measures_to_score=measures,
    )
    locked, freeze_x = control["protected"], control["freeze_x"]
    protected_drift = [
        name for name in changes["changed_sliders"]
        if not np.array_equal(final[name][locked], disk[name][locked])
        or not np.array_equal(final[name][freeze_x, 0], disk[name][freeze_x, 0])
    ]
    result.update(changes, **outcome(score), changed_vertices=int(active.sum()),
                  protected_drift=protected_drift, poses=score["poses"],
                  regression_poses=score["judge_regressions"])
    winter = score["poses"][authored.POSE]
    result["strict_shadow_pass"] &= (
        not protected_drift and not changes["tier3_changes_suppressed"]
        and winter[LABEL]["spike_verts"] < winter["h9b"]["spike_verts"]
        and score["candidate_totals"]["spike_verts"] < score["h9b_totals"]["spike_verts"]
    )

    eu, ev = metrics.unique_edges(sg.tris)
    incident = SimpleNamespace(verts=sg.verts, tris=sg.tris[active[sg.tris].any(axis=1)])
    rest = metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    eps_rest = float(scoring.get("eps_rest", metrics.DEFAULT_EPS_REST))
    oracle = metrics.build_rest_oracle(sg.verts, sg.tris, rest, eps_rest=eps_rest)
    incident_oracle = metrics.build_rest_oracle(sg.verts, incident.tris, rest, eps_rest=eps_rest)
    injected_context = {**completed_pre, slider: injected[slider]}
    replay_context = {**completed_pre, **{name: trial[name] for name in editable}}
    transitions = {}
    for guard in guards:
        key, weights = guard["pose_key"], guard["weights"]
        surface = metrics.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr,
        )
        snapshots = [sg.verts + stack(fields, weights, sg.verts)
                     for fields in (completed_pre, injected_context, replay_context, disk, final)]
        masks = [metrics.compute_spikes(sg.verts, points, eu=eu, ev=ev)["spike_mask"]
                 for points in snapshots]
        ids = spike_changes(*masks)
        transitions[key] = ids
        entry = score["poses"][key]
        entry[authored.LABEL] = post_report["poses"][key][authored.LABEL]
        for label, points in zip(("pre_stress", "pre_stress_edited"), snapshots[:2]):
            whole = judge(sg, points, surface, rest, oracle, scoring, key)
            local = judge(incident, points, surface, rest, incident_oracle, scoring, key)
            entry[label] = {**{k: whole[k] for k in COUNTS}, "incident_pen_tris": local["pen_tris"]}
    result["spike_transitions"] = transitions
    result["spike_transition_totals"] = {
        key: sum(len(ids[key]) for ids in transitions.values()) for key in next(iter(transitions.values()))
    }
    return dict(result, reason="scored_shadow_candidate")
