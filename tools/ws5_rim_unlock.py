"""H13 (P21a) single-clause cannot_push relaxation shadow trial.

Tests whether relaxing exactly ONE clause inside `cannot_push` (either
`z_extremity` or `normal_alignment`) — when no other cannot_push clause,
protection mask (`rim`, `knot`, `ribbon`, `bridge`, `charm`, `zap`, `inactive`,
`tucked`), or coupled partner lock fires — allows the P16b6 target recipe to
clear otherwise-blocked shapes without distorting unlocked edges.

Screening only. Never modifies production files or authored sliders.
"""
from collections import Counter
from contextlib import redirect_stdout
from types import SimpleNamespace

import numpy as np

import ws5_feasibility as feasibility
import ws5_replay_cache as cache
from ws5_native_endpoint import dense_grid

MAX_EDGE_STRETCH = 4.0  # Matches ws5_slider_pipeline.MAX_EDGE_STRETCH.
TRIAL_CLAUSES = {
    "P21a-zext": "z_extremity",
    "P21a-norm": "normal_alignment",
}


def _collect_lock_layers(state, probe, sg, samples, rest):
    """Return every independent lock layer without mutating engine state."""
    c, cloth = state["capture"], state["cloth"]
    m = probe.Metrics
    ref, source = c["ref"], c["pre_sg"]
    v, t = cloth["v"], cloth["t_active"]
    n = len(v)

    masks = probe.lock_masks(c["engine"], source)
    freeze = masks.pop("front_chest")
    cannot_push = masks.pop("cannot_push")
    coupling_masks = [masks.pop(name) for name in ("seam", "tube") if name in masks]
    reasons = probe.cannot_push_reasons(c["engine"], source)

    other_masks = dict(masks)
    other_masks["zap"] = np.asarray(cloth["zap"], dtype=bool).copy()
    inactive = np.zeros(n, dtype=bool)
    inactive[np.setdiff1d(np.arange(n), t)] = True
    other_masks["inactive"] = inactive

    tucked = np.zeros(n, dtype=bool)
    ids, bary = dense_grid(v, t, [v])
    points = np.einsum("ij,ijc->ic", bary, v[ids])
    ref_surf = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    for surf in (rest, ref_surf):
        inside = m.query_signed_distance(points, surf)["signed_dist"] < -.05
        tucked[ids[inside][bary[inside] > 0]] = True
        mid_inside = m.query_signed_distance(samples @ v, surf)["signed_dist"] < -.05
        tucked[samples[mid_inside].indices] = True
    other_masks["tucked"] = tucked
    return freeze, cannot_push, reasons, other_masks, coupling_masks


def _build_hard_lock(n, cannot_push, reasons, other_masks, unlock_clause=None):
    """Build per-vertex hard lock, optionally relaxing exactly one clause."""
    if unlock_clause is not None and unlock_clause not in reasons:
        raise ValueError(f"Unknown cannot_push clause: {unlock_clause}")
    active_cp = np.zeros(n, dtype=bool)
    if unlock_clause is None:
        active_cp |= cannot_push
    else:
        for name, mask in reasons.items():
            if name != unlock_clause:
                active_cp |= mask
    hard_lock = active_cp.copy()
    for mask in other_masks.values():
        hard_lock |= mask
    return hard_lock


def _assemble_context(sg, mean, samples, rest, oracle, edges, freeze, hard_lock, coupling_masks, source, engine):
    locked = hard_lock.copy()
    for mask in coupling_masks:
        locked |= mask
    groups, blocked = feasibility.coupled_groups(source, engine, hard_lock)
    coupled_lock, coupled_freeze = locked.copy(), freeze.copy()
    for group in groups:
        coupled_lock[group] = False
        coupled_freeze[group] = freeze[group].any()
    return (sg, mean, samples, rest, oracle, edges, locked, freeze, coupled_lock, coupled_freeze, groups, blocked)


def relax_pose_context(state, probe, clause):
    """Build baseline and single-clause-relaxed pose contexts plus full audit."""
    if clause not in ("z_extremity", "normal_alignment"):
        raise ValueError(f"Unsupported H13 relaxation clause: {clause}")
    c, cloth, body = state["capture"], state["cloth"], state["body"]
    m = probe.Metrics
    source = c["pre_sg"]
    v, t = cloth["v"], cloth["t_active"]
    n = len(v)
    sg = SimpleNamespace(verts=v, tris=t)
    u, w = m.unique_edges(t)
    mean, samples = feasibility.operators(n, t, u, w)
    rest = m.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    scoring = state["scoring"]
    oracle = m.build_rest_oracle(v, t, rest, eps_rest=float(scoring.get("eps_rest", m.DEFAULT_EPS_REST)))

    freeze, cannot_push, reasons, other_masks, coupling_masks = _collect_lock_layers(state, probe, sg, samples, rest)
    base_hard = _build_hard_lock(n, cannot_push, reasons, other_masks, unlock_clause=None)
    relax_hard = _build_hard_lock(n, cannot_push, reasons, other_masks, unlock_clause=clause)

    base_ctx = _assemble_context(sg, mean, samples, rest, oracle, (u, w), freeze, base_hard, coupling_masks, source, c["engine"])
    relax_ctx = _assemble_context(sg, mean, samples, rest, oracle, (u, w), freeze, relax_hard, coupling_masks, source, c["engine"])

    base_coupled_lock = base_ctx[8]
    relax_coupled_lock = relax_ctx[8]
    other_cp = np.zeros(n, dtype=bool)
    for name, mask in reasons.items():
        if name != clause:
            other_cp |= mask
    other_hard = np.zeros(n, dtype=bool)
    for mask in other_masks.values():
        other_hard |= mask

    sole_clause = reasons[clause] & ~other_cp & ~other_hard
    newly_unlocked = base_coupled_lock & ~relax_coupled_lock
    # Verify invariant: relaxation may never lock a previously movable vertex.
    if np.any(relax_coupled_lock & ~base_coupled_lock):
        raise ValueError("Single-clause relaxation unexpectedly locked a movable vertex")
    # Verify invariant: every newly unlocked vertex is either sole-clause or in an eligible coupled group.
    group_members = np.zeros(n, dtype=bool)
    for g in relax_ctx[10]:
        group_members[g] = True
    bad = newly_unlocked & ~(sole_clause | group_members)
    if np.any(bad):
        raise ValueError("Relaxation unlocked a vertex carrying another lock")
    # Verify invariant: no vertex with a non-relaxed hard lock may ever be unlocked.
    if np.any(~relax_coupled_lock & (other_cp | other_hard)):
        raise ValueError("Relaxation bypassed a protected lock layer")

    layers = {**reasons, **other_masks}
    audit = dict(
        clause=clause,
        vertices=n,
        cannot_push_total=int(cannot_push.sum()),
        clause_total=int(reasons[clause].sum()),
        sole_clause_unblocked=int(sole_clause.sum()),
        baseline_hard_locked=int(base_hard.sum()),
        relaxed_hard_locked=int(relax_hard.sum()),
        baseline_coupled_locked=int(base_coupled_lock.sum()),
        relaxed_coupled_locked=int(relax_coupled_lock.sum()),
        newly_unlocked_count=int(newly_unlocked.sum()),
        newly_unlocked_vertices=np.flatnonzero(newly_unlocked).tolist(),
        unlocked_coupled_groups=[g.tolist() for g in relax_ctx[10] if base_coupled_lock[g].any()],
        blocked_groups_remaining=len(relax_ctx[11]),
    )
    return base_ctx, relax_ctx, layers, newly_unlocked, audit


def _confirmed_hits(positions, surface, rest, oracle, scoring, metrics):
    q = metrics.query_signed_distance(positions.astype(float), surface,
                                      eps=float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS)))
    hit = q["confirmed"] & oracle["vert_ok"]
    if scoring.get("exclude_overhang", True):
        hit &= np.abs(rest.tri_centers[q["nearest_tri"], 2] - oracle["rest_body_z"]) <= float(
            scoring.get("overhang_dz", metrics.DEFAULT_OVERHANG_DZ))
    return hit, q["signed_dist"]


def _audit_pose_hits(state, probe, ctx, relax_lock, base_lock, layers, keys, targets=None):
    """Report which locks remain on confirmed hit vertices for selected poses."""
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    rest, oracle = ctx[3], ctx[4]
    guards = {g["pose_key"]: g["weights"] for g in state["capture"]["guards"]}
    v = cloth["v"]
    out = {}
    for key in keys:
        if key not in guards:
            continue
        if targets is not None and key not in targets:
            continue
        weights = guards[key]
        x = targets[key] if targets is not None else v + stack(cloth["fields"], weights, v)
        surf = m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts),
                                      body.base_tri_arr)
        hit, dist = _confirmed_hits(x, surf, rest, oracle, scoring, m)
        witnesses = []
        for idx in np.flatnonzero(hit):
            active = [name for name, mask in layers.items() if mask[idx]]
            if relax_lock[idx] and not active:
                active.append("coupled_partner")
            witnesses.append(dict(
                vertex=int(idx),
                depth=round(float(-dist[idx]), 6),
                was_locked=bool(base_lock[idx]),
                now_locked=bool(relax_lock[idx]),
                reasons=active,
            ))
        out[key] = dict(confirmed=int(hit.sum()), locked_after=int((hit & relax_lock).sum()),
                        unlocked_hits=int((hit & base_lock & ~relax_lock).sum()),
                        witnesses=witnesses)
    return out


def _motion_stats(state, probe, targets, newly_unlocked):
    """Measure exact displacement of newly unlocked vertices vs H9b disk."""
    cloth = state["cloth"]
    stack = probe.MorphEngine.stack_weighted_deltas
    v = cloth["v"]
    guards = {g["pose_key"]: g["weights"] for g in state["capture"]["guards"]}
    if not np.any(newly_unlocked) or not targets:
        return dict(moved_vertices=0, peak_move=0., rms_move=0., peak_z_move=0., peak_xy_move=0., peak_pose=None)
    moved = set()
    peak = 0.
    peak_z = 0.
    peak_xy = 0.
    peak_pose = None
    sq_sum = 0.
    count = 0
    for key, x in targets.items():
        if key not in guards:
            continue
        disk = v + stack(cloth["fields"], guards[key], v)
        delta = (x.astype(float) - disk)[newly_unlocked]
        mag = np.linalg.norm(delta, axis=1)
        nz = np.flatnonzero(mag > 1e-6)
        if len(nz):
            idx_local = np.flatnonzero(newly_unlocked)
            moved.update(int(idx_local[i]) for i in nz)
        if len(mag):
            p = float(mag.max())
            if p > peak:
                peak = p
                peak_pose = key
            peak_z = max(peak_z, float(np.abs(delta[:, 2]).max()))
            peak_xy = max(peak_xy, float(np.linalg.norm(delta[:, :2], axis=1).max()))
            sq_sum += float(np.sum(delta ** 2))
            count += len(delta)
    rms = float(np.sqrt(sq_sum / count)) if count else 0.
    return dict(
        moved_vertices=len(moved),
        peak_move=round(peak, 6),
        rms_move=round(rms, 6),
        peak_z_move=round(peak_z, 6),
        peak_xy_move=round(peak_xy, 6),
        peak_pose=peak_pose,
    )


def run(state, probe, trial_name, directory):
    """Execute one H13 single-clause relaxation target-generation trial."""
    if trial_name not in TRIAL_CLAUSES:
        raise ValueError(f"Unknown H13 trial: {trial_name}")
    clause = TRIAL_CLAUSES[trial_name]
    base_ctx, relax_ctx, layers, newly_unlocked, lock_audit = relax_pose_context(state, probe, clause)

    out_dir = directory / trial_name
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "feasibility.log"
    with log_path.open("w", encoding="utf-8") as log, redirect_stdout(log):
        feas = feasibility.run(
            state, probe, out_dir,
            coupled=True, refine=True, transfer_check=True,
            assemble=True, finish_winter=True,
            keep_baseline_within_stretch=MAX_EDGE_STRETCH,
            context=relax_ctx,
        )

    target_file = out_dir / feas["target_file"]
    targets = {}
    if target_file.exists():
        with np.load(target_file, allow_pickle=False) as loaded:
            targets = {k: loaded[k] for k in loaded.files}

    poses = feas["poses"]
    passed_poses = sum(1 for row in poses.values() if row["modes"]["coupled"]["passed"])
    scored_count = len(poses)

    # Summarize worst_edge_stretch and deltas vs H9b across all scored poses.
    peak_stretch = 0.
    stretch_over_cap = {}
    totals_base = Counter()
    totals_trial = Counter()
    fail_keys = []
    for key, row in poses.items():
        base = row["baseline"]
        mode = row["modes"]["coupled"]
        score = mode["attempts"][mode["best"]]["score"]
        for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
            totals_base[metric] += int(base[metric])
            totals_trial[metric] += int(score[metric])
        ws = float(score["worst_edge_stretch"])
        peak_stretch = max(peak_stretch, ws)
        if ws > MAX_EDGE_STRETCH:
            stretch_over_cap[key] = round(ws, 4)
        if not mode["passed"]:
            fail_keys.append(key)

    audit_keys = list(dict.fromkeys([
        *(k for k in ("BustierXL@1", feasibility.FULL_PLUS, "Tier3:BVore") if k in state["scores"]),
        *fail_keys,
    ]))
    base_hits = _audit_pose_hits(state, probe, relax_ctx, relax_ctx[8], base_ctx[8], layers, audit_keys)
    post_hits = _audit_pose_hits(state, probe, relax_ctx, relax_ctx[8], base_ctx[8], layers, audit_keys, targets)
    motion = _motion_stats(state, probe, targets, newly_unlocked)

    # Compact histogram of reasons still blocking hits after relaxation.
    blocking_reasons = Counter()
    for info in post_hits.values():
        for w in info["witnesses"]:
            if w["now_locked"]:
                blocking_reasons.update(w["reasons"])

    return dict(
        selected="h9b",
        reason=feas["reason"],
        trial=trial_name,
        clause=clause,
        lock_audit=lock_audit,
        passed_poses=passed_poses,
        scored_poses=scored_count,
        failing_poses=fail_keys,
        peak_worst_edge_stretch=round(peak_stretch, 4),
        stretch_over_cap=stretch_over_cap,
        motion_unlocked=motion,
        totals_base=dict(totals_base),
        totals_trial=dict(totals_trial),
        blocking_reasons_after=dict(blocking_reasons.most_common()),
        baseline_hit_audit=base_hits,
        post_hit_audit=post_hits,
        target_file=target_file.relative_to(directory).as_posix() if target_file.exists() else None,
        target_sha256=cache.digest(target_file) if target_file.exists() else None,
        feasibility_log=log_path.relative_to(directory).as_posix(),
        poses=poses,
    )


def format_compact_table(trial_name, result):
    """Compact <=15-line summary block suitable for Windows console output."""
    la = result["lock_audit"]
    mo = result["motion_unlocked"]
    tb, tt = result["totals_base"], result["totals_trial"]
    lines = [
        f"  [{trial_name}] clause={result['clause']} reason={result['reason']} "
        f"passed={result['passed_poses']}/{result['scored_poses']} "
        f"unlocked={la['newly_unlocked_count']}/{la['clause_total']} (sole={la['sole_clause_unblocked']})",
        f"  {'Metric':<18} {'H9b':>8} {'Target':>8} {'Delta':>8}",
    ]
    for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
        b, t = tb.get(metric, 0), tt.get(metric, 0)
        lines.append(f"  {metric:<18} {b:>8} {t:>8} {t - b:>+8}")
    lines.append(
        f"  motion: moved={mo['moved_vertices']} peak={mo['peak_move']:.4f}u "
        f"(z={mo['peak_z_move']:.4f} xy={mo['peak_xy_move']:.4f}) rms={mo['rms_move']:.4f}u"
    )
    lines.append(
        f"  stretch: peak_worst_edge={result['peak_worst_edge_stretch']:.4f}u "
        f"over_4.0={len(result['stretch_over_cap'])}"
    )
    if result["failing_poses"]:
        shown = ", ".join(result["failing_poses"][:4])
        extra = f" (+{len(result['failing_poses']) - 4} more)" if len(result["failing_poses"]) > 4 else ""
        lines.append(f"  failing: {shown}{extra}")
    if result["blocking_reasons_after"]:
        reasons = ", ".join(f"{k}:{v}" for k, v in list(result["blocking_reasons_after"].items())[:6])
        lines.append(f"  still_locked_by: {reasons}")
    return "\n".join(lines)
