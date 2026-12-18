"""Shadow test of one-ring relaxation on an implicated authored OSD field."""

from types import SimpleNamespace
import time

import numpy as np

import ws5_native_context as context
from ws5_native_endpoint import outcome, protect_support
from ws5_native_patch import violations
import ws5_upstream


SLIDER = "BreastsNewSH"
POSE = "BustierXL@1"
LABEL = "authored_spike_relaxation"


def local_relaxation(field, edges, active, caps, freeze_x):
    """One Jacobi step, with additive XYZ change capped by local mesh scale."""
    a, b = edges
    neighbors = np.zeros_like(field)
    np.add.at(neighbors, a, field[b])
    np.add.at(neighbors, b, field[a])
    degree = np.bincount(a, minlength=len(field)) + np.bincount(b, minlength=len(field))
    correction = np.zeros_like(field)
    active = active & (degree > 0)
    correction[active] = 0.5 * (neighbors[active] / degree[active, None] - field[active])
    correction[freeze_x, 0] = 0.0
    length = np.linalg.norm(correction, axis=1)
    correction *= np.minimum(1.0, caps / np.maximum(length, 1e-12))[:, None]
    return correction


def run(capture, cloth, body, poses, morph, metrics, scoring, judge, lock_masks, measures, *, control=None):
    start = time.perf_counter()
    disk = cloth["fields"]
    guards, sg = capture["guards"], capture["pre_sg"]
    result = dict(selected="h9b", accepted=False, strict_shadow_pass=False, slider=SLIDER)

    def finish(reason):
        return dict(result, reason=reason, seconds=round(time.perf_counter() - start, 3))

    if SLIDER not in capture["editable"] or SLIDER not in disk or SLIDER in context.tier3_sliders(capture["stress"]):
        return finish("slider_not_eligible")
    path = capture["trace"]["sliders"][SLIDER]["path"]
    if path != "authored_upgrade" or POSE not in poses:
        return finish("missing_authored_spike_context")
    ids = poses[POSE]["conform_input_spikes"]["sources"]["reproduced_with_authored"]
    v, tris = cloth["v"], cloth["t_active"]
    edges = metrics.unique_edges(tris)
    masks = lock_masks(capture["engine"], sg)
    locked = np.logical_or.reduce([mask for key, mask in masks.items() if key != "front_chest"])
    active = np.zeros(len(v), dtype=bool)
    active[ids] = True
    active &= ~locked
    field = disk[SLIDER]
    caps = np.minimum(1.0, 0.5 * sg.topo["avg_edge_len"])
    correction = local_relaxation(field, edges, active, caps, masks["front_chest"])
    active &= np.any(correction != 0, axis=1)
    result.update(source_pose=POSE, source_spikes=len(ids), unlocked_vertices=int(active.sum()))
    if not active.any():
        return finish("no_unlocked_spike_support")

    stack = morph.stack_weighted_deltas
    incident = tris[active[tris].any(axis=1)]
    changed = {**disk, SLIDER: field + correction}
    positions = (v + stack(fields, p["weights"], v) for p in guards for fields in (disk, changed))
    vertex_groups = np.arange(len(v))
    tucked, support = protect_support(v, incident, positions, vertex_groups, capture["ref"], body, metrics, 650000)
    result["tucked_support"] = support
    active &= ~tucked
    rest = metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    oracle = metrics.build_rest_oracle(v, tris, rest, eps_rest=float(scoring.get("eps_rest", metrics.DEFAULT_EPS_REST)))
    eps = float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    kept = None
    for _ in range(4):
        if not active.any():
            break
        candidate_delta = field.copy()
        candidate_delta[active] += correction[active]
        try:
            candidate, change = context.materialize(
                {SLIDER: candidate_delta}, disk, disk, disk, {SLIDER}, set(), cloth["xf"], morph,
            )
        except ValueError as exc:
            return finish(str(exc))
        if not change["changed_sliders"]:
            break
        if not np.array_equal(candidate[SLIDER][~active], field[~active]):
            return finish("protected_serialized_drift")
        affected, audit = violations(
            v, edges, body, guards, disk, candidate, metrics, stack, eps,
            oracle["rest_signed"] < -0.05, vertex_groups,
        )
        if not audit["groups"]:
            kept = candidate
            break
        active &= ~affected
    if kept is None:
        return finish("no_serialized_change_cleared_vertex_and_strain_guards")

    if control is not None:
        control.update(field=kept[SLIDER], protected=locked | tucked, freeze_x=masks["front_chest"])

    score = ws5_upstream.evaluate(
        SimpleNamespace(ref=body), SimpleNamespace(verts=v, tris=tris), disk, kept, guards, scoring,
        metrics, stack, judge, candidate_label=LABEL, measures_to_score=measures,
    )
    result.update(change, **outcome(score), regression_poses=score["judge_regressions"],
                  poses=score["poses"], changed_vertices=int(active.sum()), final_guard=audit)
    if score["candidate_totals"]["spike_verts"] >= score["h9b_totals"]["spike_verts"]:
        result["strict_shadow_pass"] = False
    return finish("scored_shadow_candidate")
