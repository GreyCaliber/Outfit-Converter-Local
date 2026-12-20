"""P22a shadow trial: final post-stress pose-stretch cap (max_edge_add=4.0).

Hypothesis: Converter.py:1045-1085 runs limit_pose_stretch with max_edge_add=6.0
and then re-runs run_stress_rounds with no final pose-stretch cap, allowing
Cloak-main (6.35-7.35u) and Gorget (6.23u) to exceed the 4.0u stretch cap.

Replays H9b identically (verified bitwise against capture["legacy"]), then runs
one final limit_pose_stretch pass with max_edge_add=4.0 and Tier 3 sliders
excluded from edits. Never modifies production files, Judge 1.4, or caches.
"""
import copy
import io
from contextlib import redirect_stdout
from types import SimpleNamespace

import numpy as np

import ws5_native_context as context
import ws5_stress_redistribution as p19
import ws5_upstream

MAX_EDGE_ADD = 4.0
TRIAL_MODES = {
    "P22a": dict(
        max_edge_add=MAX_EDGE_ADD,
        hypothesis=(
            "Keep H9b stress rounds identical, then apply one final "
            "limit_pose_stretch(max_edge_add=4.0) pass with Tier 3 pinned."
        ),
    ),
}


def run(state, probe, trial_name="P22a"):
    if trial_name not in TRIAL_MODES:
        raise ValueError(f"Unknown P22 trial: {trial_name}")
    cfg = TRIAL_MODES[trial_name]
    capture, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    converter, morph, metrics = probe.Converter, probe.MorphEngine, probe.Metrics
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}

    with redirect_stdout(io.StringIO()):
        control = ws5_upstream.replay(
            converter, capture["engine"], pre_sg, pre_fields, editable, capture["stress"]
        )
    ws5_upstream.require_parity(control, capture["legacy"])

    out = {s: d.copy() for s, d in control.items()}
    sg = copy.deepcopy(pre_sg)
    ratio = converter.STRETCH_LIMIT_RATIO
    pose_ratio = min(2.6, max(2.0, 1.5 * ratio)) if ratio > 0 else 0.0
    capped_sliders = set()
    pose_calls_touched = 0
    if pose_ratio > 0 and sg.topo is not None:
        allow = editable - blocked
        for pose in capture["stress"]:
            mods = converter.limit_pose_stretch(
                sg.verts, sg.topo, out, allow,
                pose["weights"], pose_ratio, binding=sg.binding,
                target_sliders=None, iters=16, min_len=4.5, min_dev=2.5,
                max_edge_add=cfg["max_edge_add"],
            )
            if mods:
                pose_calls_touched += 1
                capped_sliders.update(mods)

    if any(not np.array_equal(out[s], control[s]) for s in blocked if s in control):
        raise ValueError("Final pose stretch cap modified a Tier 3 slider")

    final, changes = context.materialize(
        out, capture["fields"], capture["legacy"], cloth["fields"], editable, blocked,
        cloth["xf"], morph, retained_authored=state["retained_authored"],
    )
    sg_disk = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
    label = trial_name.lower()
    score = ws5_upstream.evaluate(
        SimpleNamespace(ref=body), sg_disk, cloth["fields"], final,
        capture["guards"], scoring, metrics, morph.stack_weighted_deltas, probe.judge_snapshot,
        candidate_label=label, measures_to_score=p19.MEASURES,
    )
    h9b_summary, cand_summary = p19.summarize_scores(score["poses"], label)
    over_h9b = sum(row["h9b"]["worst_edge_stretch"] > MAX_EDGE_ADD for row in score["poses"].values())
    over_cand = sum(row[label]["worst_edge_stretch"] > MAX_EDGE_ADD for row in score["poses"].values())
    tag = p19.classify(
        h9b_summary, cand_summary, score["raw_vertex_audit"],
        score["individual_slider_geometry_regressions"], changes["tier3_changes_suppressed"],
    )
    endpoints = {
        key: {"h9b": score["poses"][key]["h9b"], label: score["poses"][key][label]}
        for key in ("BustierXL@1", "PlusOnBaphomet@1", "WinterOnBustierExact@1", "PlusOnBaphometExact@1")
        if key in score["poses"]
    }
    return dict(
        selected="h9b",
        reason="scored_shadow_candidate",
        hypothesis=cfg["hypothesis"],
        max_edge_add=cfg["max_edge_add"],
        pose_stretch_ratio=round(pose_ratio, 4),
        pose_calls_touched=pose_calls_touched,
        capped_sliders=sorted(capped_sliders),
        wrapper_parity=True,
        outcome_tag=tag,
        over_4_h9b=over_h9b,
        over_4_trial=over_cand,
        h9b_summary=h9b_summary,
        candidate_summary=cand_summary,
        endpoint_focus=endpoints,
        changed_sliders=changes["changed_sliders"],
        tier3_changes_suppressed=changes["tier3_changes_suppressed"],
        judge_regressions=score["judge_regressions"],
        raw_vertex_audit=score["raw_vertex_audit"],
        individual_slider_geometry_regressions=score["individual_slider_geometry_regressions"],
        poses=score["poses"],
    )


def format_compact_table(trial_name, result):
    """Format a compact console summary block (<= 14 lines)."""
    h9b, cand = result["h9b_summary"], result["candidate_summary"]
    reg = result["judge_regressions"]
    lines = [
        f"  [{trial_name}] max_add={result['max_edge_add']:.1f} ratio={result['pose_stretch_ratio']:.2f} "
        f"touched={len(result['capped_sliders'])}sl/{result['pose_calls_touched']}calls "
        f"changed={len(result['changed_sliders'])} verdict={result['outcome_tag']}",
        f"  {'Metric':<18} {'H9b':>10} {'Trial':>10} {'Delta':>10}  {'RegPoses':>8}",
    ]
    for key in ("pen_confirmed", "pen_tris", "body_poke", "pen_max",
                "spike_verts", "fold_tris", "mid_cross", "stretch_edges",
                "worst_edge_stretch"):
        a, b = h9b[key], cand[key]
        if isinstance(a, float) or isinstance(b, float):
            lines.append(f"  {key:<18} {a:>10.3f} {b:>10.3f} {b - a:>+10.3f}  {len(reg.get(key, [])):>8d}")
        else:
            lines.append(f"  {key:<18} {a:>10d} {b:>10d} {b - a:>+10d}  {len(reg.get(key, [])):>8d}")
    audit = result["raw_vertex_audit"]
    lines.append(
        f"  over_4.0: {result['over_4_h9b']}->{result['over_4_trial']} | "
        f"new_raw={audit['new_raw_vertex_confirmed']} "
        f"tucked_worse={audit['tucked_vertex_depth_worsened']} "
        f"slider_geom_reg={len(result['individual_slider_geometry_regressions'])} "
        f"t3_supp={len(result['tier3_changes_suppressed'])}"
    )
    return "\n".join(lines)
