"""P21b shadow target gate: keep Judge 1.4 frozen and rest_tri_bleed locked.

Evaluates P16b6 target generation under a strict `rest_tri_bleed` floor gate:
- Judge 1.4 (`bench/Metrics.py`) is completely untouched and still reports raw hits.
- Every `rest_tri_bleed` vertex stays strictly locked to H9b disk coordinates.
- A pose passes the floor gate ONLY if:
  1. Zero confirmed vertex hits occur outside `bleed_lock` (`locked & rest_tri_bleed & ~rest_vert`).
  2. Zero `body_poke` and zero `spike_verts`.
  3. Zero confirmed penetrating non-floor triangle centroids (`~any(bleed_lock[tri]) & tri_ok`),
     `pen_tris <= base["pen_tris"]`, and `pen_tris == 0` whenever no floor vertex hits.
  4. Zero regressions vs H9b on every other Judge metric, and `rms <= MAX_RMS`.
  5. Locked floor vertices never move (`max |x - disk| == 0`).

Screening only. Never modifies production files, Judge 1.4, or authored sliders.
"""
from collections import Counter
from contextlib import redirect_stdout
from types import SimpleNamespace

import numpy as np

import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_rim_unlock as rim
import ws5_tucked_audit as tucked_audit

MAX_EDGE_STRETCH = 4.0  # Matches ws5_slider_pipeline.MAX_EDGE_STRETCH.
TRIALS = {
    "P21b-locked": None,
    "P21b-zext": "z_extremity",
}


def _build_context(state, probe, clause):
    if clause is None:
        base_ctx = feasibility.pose_context(state, probe)
        return base_ctx, base_ctx, dict(clause=None, newly_unlocked_count=0, clause_total=0, sole_clause_unblocked=0)
    base_ctx, relax_ctx, _, _, lock_audit = rim.relax_pose_context(state, probe, clause)
    return base_ctx, relax_ctx, lock_audit


def _confirmed_hits(points, surface, rest, point_ok, ref_z, scoring, metrics):
    q = metrics.query_signed_distance(
        points.astype(float), surface,
        eps=float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS)),
    )
    hit = q["confirmed"] & point_ok
    if scoring.get("exclude_overhang", True):
        hit &= np.abs(rest.tri_centers[q["nearest_tri"], 2] - ref_z) <= float(
            scoring.get("overhang_dz", metrics.DEFAULT_OVERHANG_DZ)
        )
    return hit, q["signed_dist"]


def make_floor_checker(bleed_lock, state, probe, rest, oracle, tris):
    """Return a strict per-pose failure checker honoring only locked rest_tri_bleed vertices."""
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    v = cloth["v"]
    guards = {g["pose_key"]: g["weights"] for g in state["capture"]["guards"]}

    non_floor_tris = tris[(~np.any(bleed_lock[tris], axis=1)) & oracle["tri_ok"]]
    if len(non_floor_tris):
        tri_ref_z = oracle["rest_body_z"][non_floor_tris].mean(axis=1)
    else:
        tri_ref_z = np.zeros(0, dtype=float)
    tri_ok_all = np.ones(len(non_floor_tris), dtype=bool)
    surface_cache = {}
    stats = {}

    def _surface_and_disk(key):
        if key not in surface_cache:
            weights = guards[key]
            disk = v + stack(cloth["fields"], weights, v)
            surf = m.prepare_body_surface(
                body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts),
                body.base_tri_arr,
            )
            surface_cache[key] = (disk, surf)
        return surface_cache[key]

    def check(key, posed, score, base, rms):
        disk, surf = _surface_and_disk(key)
        if np.any(posed[bleed_lock] != disk[bleed_lock]):
            raise ValueError(f"Floor vertex moved on {key}")
        hit, _ = _confirmed_hits(posed, surf, rest, oracle["vert_ok"], oracle["rest_body_z"], scoring, m)
        floor_hits = int(np.count_nonzero(hit & bleed_lock))
        non_floor_hits = int(np.count_nonzero(hit & ~bleed_lock))
        non_floor_tri_hits = 0
        if len(non_floor_tris) and score["pen_tris"] > 0:
            centroids = posed[non_floor_tris].astype(float).mean(axis=1)
            c_hit, _ = _confirmed_hits(centroids, surf, rest, tri_ok_all, tri_ref_z, scoring, m)
            non_floor_tri_hits = int(np.count_nonzero(c_hit))

        issues = []
        if non_floor_hits > 0:
            issues.append("pen_confirmed_nonfloor")
        if score["pen_tris"] > 0:
            if floor_hits == 0 or score["pen_tris"] > base["pen_tris"]:
                issues.append("pen_tris")
            elif non_floor_tri_hits > 0:
                issues.append("pen_tris_nonfloor")
        if score["body_poke"] > 0:
            issues.append("body_poke")
        if score["spike_verts"] > 0:
            issues.append("spike_verts")
        issues.extend(
            k for k in base
            if k not in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts")
            and score[k] > base[k] + 1e-6
        )
        if rms > feasibility.MAX_RMS:
            issues.append("fit")

        stats[key] = dict(
            floor_hits=floor_hits,
            non_floor_hits=non_floor_hits,
            non_floor_tri_hits=non_floor_tri_hits,
            raw_pen_confirmed=int(score["pen_confirmed"]),
            raw_pen_tris=int(score["pen_tris"]),
            issues=list(issues),
        )
        return issues

    return check, stats


def run(state, probe, trial_name, directory):
    if trial_name not in TRIALS:
        raise ValueError(f"Unknown P21b trial: {trial_name}")
    clause = TRIALS[trial_name]
    _, relax_ctx, lock_audit = _build_context(state, probe, clause)
    c, cloth = state["capture"], state["cloth"]
    m = probe.Metrics
    ref, v, t = c["ref"], cloth["v"], cloth["t_active"]
    samples, rest, oracle = relax_ctx[2], relax_ctx[3], relax_ctx[4]
    relax_lock = relax_ctx[8]

    ref_surf = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    sub, _ = tucked_audit._submasks(v, t, rest, ref_surf, samples, m, eps=0.05)
    bleed_lock = relax_lock & sub["rest_tri_bleed"] & ~sub["rest_vert"]
    # Verify invariant: every vertex in bleed_lock must actually be locked.
    if np.any(~relax_lock[bleed_lock]):
        raise ValueError("Floor lock contains an unlocked vertex")

    floor_fn, floor_stats = make_floor_checker(bleed_lock, state, probe, rest, oracle, t)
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
            floor_fn=floor_fn,
        )

    target_file = out_dir / feas["target_file"]
    winners = {}
    if target_file.exists():
        with np.load(target_file, allow_pickle=False) as saved_targets:
            winners = {k: saved_targets[k] for k in saved_targets.files}

    poses = feas["poses"]
    passed_poses = sum(1 for row in poses.values() if row["modes"]["coupled"]["passed"])
    scored_count = len(poses)

    totals_base = Counter()
    totals_trial = Counter()
    floor_hits_total = 0
    non_floor_hits_total = 0
    non_floor_tri_hits_total = 0
    peak_stretch = 0.
    stretch_over_cap = {}
    failing_poses = []
    exact_h9b_kept = 0
    winner_floor_stats = {}
    for key, row in poses.items():
        base = row["baseline"]
        mode = row["modes"]["coupled"]
        best_name = mode["best"]
        best_entry = mode["attempts"][best_name]
        score = best_entry["score"]
        if best_name == "h9b":
            exact_h9b_kept += 1
        for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
            totals_base[metric] += int(base[metric])
            totals_trial[metric] += int(score[metric])
        ws = float(score["worst_edge_stretch"])
        peak_stretch = max(peak_stretch, ws)
        if ws > MAX_EDGE_STRETCH:
            stretch_over_cap[key] = round(ws, 4)
        if key in winners:
            floor_fn(key, winners[key], score, base, best_entry["rms"])
            st = floor_stats[key]
            winner_floor_stats[key] = st
            floor_hits_total += st["floor_hits"]
            non_floor_hits_total += st["non_floor_hits"]
            non_floor_tri_hits_total += st["non_floor_tri_hits"]
        if not mode["passed"]:
            failing_poses.append(key)
    floor_stats = winner_floor_stats
    return dict(
        selected="h9b",
        reason=feas["reason"],
        trial=trial_name,
        clause=clause,
        lock_audit=lock_audit,
        bleed_lock_vertices=int(bleed_lock.sum()),
        passed_poses=passed_poses,
        scored_poses=scored_count,
        exact_h9b_kept=exact_h9b_kept,
        failing_poses=failing_poses,
        floor_hits_total=floor_hits_total,
        non_floor_hits_total=non_floor_hits_total,
        non_floor_tri_hits_total=non_floor_tri_hits_total,
        peak_worst_edge_stretch=round(peak_stretch, 4),
        stretch_over_cap=stretch_over_cap,
        totals_base=dict(totals_base),
        totals_trial=dict(totals_trial),
        floor_stats=floor_stats,
        target_file=target_file.relative_to(directory).as_posix() if target_file.exists() else None,
        target_sha256=cache.digest(target_file) if target_file.exists() else None,
        feasibility_log=log_path.relative_to(directory).as_posix(),
        poses=poses,
    )


def format_compact_table(trial_name, result):
    """Compact <=14-line console summary matching owner preference."""
    tb, tt = result["totals_base"], result["totals_trial"]
    lines = [
        f"  [{trial_name}] clause={result['clause'] or 'none'} reason={result['reason']} "
        f"passed={result['passed_poses']}/{result['scored_poses']} (h9b_kept={result['exact_h9b_kept']}) "
        f"bleed_lock={result['bleed_lock_vertices']}",
        f"  {'Metric':<18} {'H9b':>8} {'Target':>8} {'Delta':>8}",
    ]
    for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
        b, t = tb.get(metric, 0), tt.get(metric, 0)
        lines.append(f"  {metric:<18} {b:>8} {t:>8} {t - b:>+8}")
    lines.append(
        f"  floor: rest_tri_bleed={result['floor_hits_total']} "
        f"non_floor_v={result['non_floor_hits_total']} non_floor_tri={result['non_floor_tri_hits_total']}"
    )
    lines.append(
        f"  stretch: peak_worst_edge={result['peak_worst_edge_stretch']:.4f}u "
        f"over_4.0={len(result['stretch_over_cap'])}"
    )
    if result["failing_poses"]:
        shown = ", ".join(result["failing_poses"][:4])
        extra = f" (+{len(result['failing_poses']) - 4} more)" if len(result["failing_poses"]) > 4 else ""
        lines.append(f"  failing: {shown}{extra}")
    return "\n".join(lines)
