"""WS5 read-only feasibility probe. Only H9b writes to the temporary output."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "bench")]
import Bench
import Converter
import Metrics
import MorphEngine
import Report
import SolverV2


def samples(verts, tris, spacing=1.5):
    """Vertex rows plus a posed barycentric grid including edges and centroids."""
    tri = np.asarray(tris, dtype=np.int32)
    pts = verts[tri]
    lengths = np.linalg.norm(pts - np.roll(pts, 1, axis=1), axis=2).max(axis=1)
    counts = np.maximum(2, np.ceil(lengths / spacing)).astype(int)
    if counts.max(initial=0) > 64 or np.sum((counts+1)*(counts+2)//2) > 150000:
        raise ValueError("posed grid exceeds probe budget")
    ids = [np.repeat(np.arange(len(verts), dtype=np.int32)[:, None], 3, axis=1)]
    bary = [np.tile([1., 0., 0.], (len(verts), 1))]
    for k in np.unique(counts):
        faces = tri[counts == k]
        grid = [(i/k, j/k, (k-i-j)/k) for i in range(k+1) for j in range(k-i+1)
                if max(i, j, k-i-j) < k]
        if k % 3:
            grid.append((1/3,)*3)
        ids.append(np.repeat(faces, len(grid), axis=0))
        bary.append(np.tile(grid, (len(faces), 1)))
    return np.concatenate(ids), np.concatenate(bary)


def measure(points, surface):
    q = Metrics.query_signed_distance(points, surface)
    tri = surface.tris[q["nearest_tri"]]
    a, b, c = (surface.verts[tri[:, i], None, :] for i in range(3))
    _, u, v, w = Metrics.closest_points_on_triangles(points, a, b, c)
    normals = Metrics.normalize_rows(np.einsum("ij,ijk->ik", np.hstack((u,v,w)), surface.vert_normals[tri]))
    bad = np.linalg.norm(normals, axis=1) < 0.5
    normals[bad] = surface.face_normals[q["nearest_tri"][bad]]
    return q["signed_dist"], normals, q["confirmed"]


def lock_masks(engine, sg):
    v, t, b = sg.verts, sg.topo, sg.binding
    masks = {"cannot_push": ~b["can_push"].copy()}
    def mark(name, idx):
        if idx is not None:
            masks.setdefault(name, np.zeros(len(v), dtype=bool))[idx] = True
    mark("knot", engine._get_cleav_knot_mask(v,t))
    mark("ribbon", engine._get_cleav_ribbon_mask(v,t))
    mark("bridge", engine._get_cleav_bridge_components(v,t)[0])
    mark("front_chest", engine._front_chest_mask(v))
    for idx in b["active_charms"] if b["active_charms"] is not None else t["rigid_charms"]:
        mark("charm", idx)
    for idx, _, _ in b["extremity_zones"]:
        mark("rim", idx)
    mark("seam", t["seam_flat_idx"])
    for idx in engine._get_tube_couples(v,t,b,sg.normals) or ():
        mark("tube", idx)
    return masks


def audit_bounds(masks, ids, bary, edge_cap, weight_sum, gap, sd, rest_sd, confirmed):
    """Count independent upper bounds only. Never release a protection."""
    counts = np.sum(list(masks.values()), axis=0)
    raw = edge_cap[ids] * bary * weight_sum
    available = (raw * (counts[ids] == 0)).sum(axis=1)
    blocked = gap > available + 1e-5
    locked = blocked & (available == 0)
    result = {}
    for name, mask in masks.items():
        # Estimate rows no longer ruled out if this single restriction
        # were replaced by unconstrained motion. Other locks still apply.
        extra = (raw * ((counts == 1) & mask)[ids]).sum(axis=1)
        result[name] = int(np.sum(blocked & (gap <= available + extra + 1e-5)))
    return dict(single_rule_upper_bounds=result,
                locked_tucked=int(np.sum(locked & (rest_sd < -0.05))),
                locked_inside=int(np.sum(locked & (sd < 0))),
                locked_confirmed=int(np.sum(locked & confirmed)),
                locked_exterior_confirmed=int(np.sum(locked & confirmed & (rest_sd >= -0.05))),
                locked_outside_margin_shortfall=int(np.sum(locked & (sd >= 0))),
                beyond_even_without_locks=int(np.sum(gap > raw.sum(axis=1) + 1e-5)))


def movement_groups(engine, sg, masks):
    """Shared correction vectors preserve seam and tube offsets transitively."""
    n = len(sg.verts)
    parent = np.arange(n)
    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    def join(a, b):
        a, b = root(a), root(b)
        parent[max(a,b)] = min(a,b)
    t = sg.topo
    if t["seam_flat_idx"] is not None:
        first = {}
        for i, key in zip(t["seam_flat_idx"], t["seam_group_id"]):
            join(i, first.setdefault(key, i))
    pair = engine._get_tube_couples(sg.verts, t, sg.binding, sg.normals)
    if pair is not None:
        for i, j in zip(*pair):
            join(i,j)
    group = np.array([root(i) for i in range(n)])
    fixed = np.logical_or.reduce([v for k,v in masks.items()
                                  if k not in ("front_chest", "seam", "tube")])
    cap = np.where(fixed, 0., np.minimum(2., .5*t["avg_edge_len"]))
    np.minimum.at(cap, group, cap.copy())
    yz = masks["front_chest"].copy()
    np.logical_or.at(yz, group, yz.copy())
    return group, cap[group], yz[group]


def movement_screen(ids, bary, normals, gap, weight_sum, edge, masks, model, confirmed, rest_sd):
    group, cap, yz = model
    # Support of a vector ball restricted to Y/Z. No additional X displacement
    # is possible, including for any seam/tube partner of a chest vertex.
    factor = np.linalg.norm(normals[:, 1:], axis=1)[:, None]
    def blocked(limits, restrict):
        support = np.where(restrict[ids], factor, 1.)
        available = (bary * limits[ids] * support).sum(axis=1) * weight_sum
        return gap > available + 1e-5
    other = np.logical_or.reduce([v for k,v in masks.items() if k != "front_chest"])
    chest = blocked(np.where(other, 0., edge), masks["front_chest"])
    combined = blocked(cap, yz)
    fixed = combined & ((bary * cap[ids]).sum(axis=1) == 0)
    worst = np.flatnonzero(combined)
    worst = worst[np.argsort(-gap[worst], kind="stable")[:3]]
    return dict(chest_yz_blocked=int(chest.sum()), coupled_blocked=int(combined.sum()),
                coupled_fixed=int(fixed.sum()),
                coupled_exterior_confirmed=int((combined & confirmed & (rest_sd >= -.05)).sum()),
                coupled_worst=[dict(ids=ids[i].tolist(), groups=group[ids[i]].tolist(),
                    bary=bary[i].tolist(), gap=float(gap[i]), caps=cap[ids[i]].tolist(),
                    yz=yz[ids[i]].tolist()) for i in worst])


def select_sliders(fields, editable, stress, schedule):
    excluded = {"BVoreL", "BVoreR", "Giant belly (coldsteelj)", "SSBBW WGBelly", "Vore prey belly"}
    for pose in stress:
        if pose["name"] not in {"BustierXL", "WinterOnBustier", "PlusOnBaphomet"}:
            excluded.update(pose["targets"])
    scores = {}
    for name in sorted(set(fields).intersection(editable) - excluded):
        peak = max(abs(p["weights"].get(name, 0.)) for p in schedule)
        if peak >= 0.05:
            scores[name] = peak * float(np.linalg.norm(fields[name], axis=1).max())
    return sorted((s for s in scores if scores[s] > 0), key=lambda s: (-scores[s], s))[:15]


def joint_trial(rows, weights, model, iterations=24, *, snapshots=None):
    """Diagnostic projected least squares. No residual is waived for acceptance."""
    group, cap, yz = model
    n = len(group)
    x = np.zeros((weights.shape[1], n, 3))
    # Diagonal majorizer from Cauchy-Schwarz, using sum(bary) = 1
    # and unit normals. Same step scale on all axes of each vector.
    denom = np.zeros(x.shape[:2])
    for w, (idx, b, normal, gap) in zip(weights, rows):
        mass = np.bincount(group[idx].ravel(), weights=b.ravel(), minlength=n)
        denom += np.outer(np.abs(w)*np.abs(w).sum(), mass)
    for step in range(1, iterations+1):
        grad = np.zeros_like(x)
        for w, (idx, b, normal, gap) in zip(weights, rows):
            u = group[idx]
            move = np.einsum("s,svc->vc", w, x)
            predicted = np.einsum("ij,ijc,ic->i", b, move[u], normal)
            residual = np.maximum(gap-predicted, 0.)
            pooled = np.stack([np.bincount(u.ravel(), weights=(b*(residual*axis)[:,None]).ravel(),
                                            minlength=n) for axis in normal.T], axis=1)
            grad += w[:,None,None]*pooled
        x += grad / np.maximum(denom[:,:,None], 1e-12)
        x[:,yz,0] = 0.
        x *= np.minimum(1., cap[None,:]/np.maximum(np.linalg.norm(x,axis=2), 1e-12))[:,:,None]
        if snapshots is not None and step in snapshots:
            if not np.isfinite(x).all():
                raise ValueError("invalid joint trial checkpoint")
            snapshots[step] = x[:,group,:].copy()
    if not np.isfinite(x).all():
        raise ValueError("invalid joint trial")
    return x[:,group,:]


def residual_summary(gap):
    """Report positive hinge residuals in mesh units, including zero rows."""
    residual = np.maximum(gap, 0.)
    if not np.isfinite(residual).all():
        raise ValueError("invalid residual")
    positive = residual[residual > 1e-5]
    return dict(rows=len(residual), deficits=len(positive),
                mean=float(residual.mean()) if len(residual) else 0.,
                rms=float(np.sqrt(np.mean(residual**2))) if len(residual) else 0.,
                max=float(residual.max(initial=0.)),
                p50_p95_p99=np.percentile(residual, [50, 95, 99]).tolist()
                    if len(residual) else [0., 0., 0.],
                positive_p50_p95_p99=np.percentile(positive, [50, 95, 99]).tolist()
                    if len(positive) else [0., 0., 0.])


def check_trial(rows, weights, model, stats, engine, sg, schedule, legacy, *, convergence=False):
    start = time.perf_counter()
    # Run exactly the same trajectory for the first 24 steps. The optional
    # longer checkpoint tests iteration count alone, not a new objective.
    snapshots = {24: None, 192: None} if convergence else {24: None}
    joint_trial(rows, weights, model, iterations=max(snapshots), snapshots=snapshots)
    stats["projection_seconds"] = round(time.perf_counter()-start, 3)
    stats["max_added_delta"] = float(np.linalg.norm(snapshots[24],axis=2).max())
    if convergence:
        stats["convergence"] = dict(checkpoints=list(snapshots),
            max_added_delta={str(k): float(np.linalg.norm(x,axis=2).max())
                             for k,x in snapshots.items()},
            scope="same_linearization_and_objective")
    ref = engine.ref
    def distortion(mesh):
        values = Metrics.compute_distortion(sg.verts, mesh, sg.tris)
        return {k: float(values[k]) for k in ("spike_verts", "fold_tris", "crush",
                "smear", "worst_edge_stretch", "stretch_edges")}
    for pose, w, row, metrics in zip(schedule, weights, rows, stats["poses"]):
        idx, b, normal, gap = row
        runtime = pose["weights"]
        body = ref.base_verts + MorphEngine.stack_weighted_deltas(ref.body_eval_deltas, runtime, ref.base_verts)
        surface = Metrics.prepare_body_surface(body, ref.base_tri_arr)
        posed = sg.verts + MorphEngine.stack_weighted_deltas(legacy, runtime, sg.verts)
        pts = np.einsum("ij,ijk->ik", b, posed[idx])
        before = Metrics.query_signed_distance(pts, surface)
        base_geometry = distortion(posed)
        if convergence:
            metrics["convergence"] = {"baseline": residual_summary(gap), "checkpoints": {}}
        for step, x in snapshots.items():
            displacement = np.einsum("s,svc->vc", w, x)
            moved = np.einsum("ij,ijc->ic", b, displacement[idx])
            linear = gap - np.einsum("ij,ij->i", normal, moved)
            after = Metrics.query_signed_distance(pts+moved, surface)
            actual = gap + before["signed_dist"] - after["signed_dist"]
            if not np.isfinite(actual).all():
                raise ValueError("invalid trial clearance")
            comparison = dict(
                h9b_confirmed=int(before["confirmed"].sum()),
                h9b_deficits=int((gap > 1e-5).sum()),
                h9b_worst_gap=float(gap.max(initial=0)),
                introduced=int((after["confirmed"] & ~before["confirmed"]).sum()),
                resolved=int((~after["confirmed"] & before["confirmed"]).sum()),
                new_clearance_deficits=int(((gap <= 1e-5) & (actual > 1e-5)).sum()),
                h9b_geometry=base_geometry, trial_geometry=distortion(posed+displacement))
            trial = dict(linear_deficits=int((linear>1e-5).sum()),
                measured_deficits=int((actual>1e-5).sum()),
                newly_below_target=int(((gap<=1e-5)&(actual>1e-5)).sum()),
                confirmed_before=int(before["confirmed"].sum()), confirmed_after=int(after["confirmed"].sum()),
                new_confirmed=int((~before["confirmed"] & after["confirmed"]).sum()),
                worst_gap_after=float(actual.max(initial=0)))
            if step == 24:
                metrics["vs_h9b"] = comparison
                metrics["trial"] = trial
            if convergence:
                metrics["convergence"]["checkpoints"][str(step)] = dict(
                    linear=residual_summary(linear), measured=residual_summary(actual),
                    trial=trial, vs_h9b=comparison)
    stats["trial_seconds"] = round(time.perf_counter()-start, 3)

def probe(engine, sg, fields, editable, stress, schedule, *, trial=False, legacy=None, convergence=False):
    names = select_sliders(fields, editable, stress, schedule)
    stats = dict(active=names, poses=[], output="H9b", mode="shadow", spacing=1.5)
    if not names:
        return dict(stats, reason="no_active_sliders")
    masks = lock_masks(engine, sg)
    model = movement_groups(engine, sg, masks)
    stats["movement_groups"] = int(len(np.unique(model[0])))
    locked = np.logical_or.reduce(list(masks.values()))
    stats["lock_counts_overlapping"] = {k: int(v.sum()) for k,v in masks.items()}
    stats["lock_combinations"] = {}
    for j in np.flatnonzero(locked):
        key = "+".join(k for k,v in masks.items() if v[j])
        stats["lock_combinations"][key] = stats["lock_combinations"].get(key, 0) + 1
    stats["locked_vertices"] = int(locked.sum())
    weights = np.array([[p["weights"].get(s, 0.) for s in names] for p in schedule])
    singular = np.linalg.svd(weights, compute_uv=False)
    stats["weight_matrix"] = dict(shape=list(weights.shape), rank=int(np.linalg.matrix_rank(weights)),
        singular_values=singular.tolist())
    ref = engine.ref
    rest = Metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    # Conservative local cap for the feasibility screen. Each slider is
    # limited to half a local average edge and at most two units.
    cap = np.where(locked, 0., np.minimum(2., 0.5*sg.topo["avg_edge_len"]))
    rows = []
    total = 0
    blocked = 0
    for i, pose in enumerate(schedule):
        w = pose["weights"]
        body = ref.base_verts + MorphEngine.stack_weighted_deltas(ref.body_eval_deltas, w, ref.base_verts)
        surf = Metrics.prepare_body_surface(body, ref.base_tri_arr)
        posed = sg.verts + MorphEngine.stack_weighted_deltas(fields, w, sg.verts)
        # Preserve the original conformed grid for a paired comparison with
        # the standalone trial, but linearize at the completed H9b position.
        ids, bary = samples(posed, sg.tris)
        if trial:
            if legacy is None:
                raise ValueError("residual trial requires post-stress H9b fields")
            posed = sg.verts + MorphEngine.stack_weighted_deltas(legacy, w, sg.verts)
            stats["anchor"] = "post_stress_h9b"
            stats["grid"] = "pre_stress_conformed"
            stats["cap_reference"] = "additional_delta_from_h9b"
        pts = np.einsum("ij,ijk->ik", bary, posed[ids])
        original = np.einsum("ij,ijk->ik", bary, sg.verts[ids])
        rest_sd = Metrics.query_signed_distance(original, rest)["signed_dist"]
        sd, normals, confirmed = measure(pts, surf)
        target = SolverV2.clearance_targets(rest_sd, (bary*sg.binding["target_clearance"][ids]).sum(axis=1))
        gap = target - sd
        if not np.isfinite(gap).all():
            raise ValueError("nonfinite clearance")
        capacity = (bary*cap[ids]).sum(axis=1)*np.abs(weights[i]).sum()
        bad = gap > 1e-5
        impossible = gap > capacity + 1e-5
        blocked += int(impossible.sum())
        nv = len(sg.verts)
        stats["poses"].append(dict(pose=pose["pose_key"], vertices=nv, face_rows=len(ids)-nv,
            vertex_deficits=int(bad[:nv].sum()), face_deficits=int(bad[nv:].sum()),
            locked_deficits=int((bad & (capacity == 0)).sum()), beyond_bounds=int(impossible.sum()),
            worst_gap=round(float(gap.max(initial=0)), 5),
            **movement_screen(ids, bary, normals, gap, np.abs(weights[i]).sum(),
                              np.minimum(2., .5*sg.topo["avg_edge_len"]), masks, model, confirmed, rest_sd),
            **audit_bounds(masks, ids, bary, np.minimum(2., 0.5*sg.topo["avg_edge_len"]),
                           np.abs(weights[i]).sum(), gap, sd, rest_sd, confirmed)))
        total += len(ids)
        if total > 650000:
            return dict(stats, reason="trial_memory_guard", rows=total)
        rows.append((ids.astype(np.int32), bary, normals, gap))
    stats.update(rows=total, beyond_bounds=blocked)
    if trial:
        check_trial(rows, weights, model, stats, engine, sg, schedule, legacy, convergence=convergence)
        return dict(stats, reason="shadow_trial_only", iterations=24)
    # The original feasibility-only mode retains its independent rejection gates.
    if blocked:
        return dict(stats, reason="row_exceeds_delta_bounds")
    if total > 300000:
        return dict(stats, reason="projection_row_budget")
    arrays = [np.concatenate(col) for col in zip(*[
        (np.full(len(g), j), idx, b, norm, -g, np.zeros_like(g))
        for j, (idx,b,norm,g) in enumerate(rows)])]
    bounds = np.broadcast_to(cap, (len(names), len(cap)))
    result = SolverV2.solve_linearized_clearance(weights, *arrays, bounds > 0, bounds, max_sweeps=3)
    return dict(stats, reason=result.reason, sweeps=result.sweeps,
                before=result.max_violation_before, after=result.max_violation_after)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-anchor", choices=["post_stress_h9b"])
    parser.add_argument("--expect-engine", required=True)
    parser.add_argument("--convergence-check", action="store_true",
                        help="Remeasure the same bounded trial at 24 and 192 iterations")
    args = parser.parse_args()
    fp = Report.build_fingerprint()
    if fp["engine_hash"][:6] != args.expect_engine:
        raise SystemExit("Engine mismatch: " + fp["engine_hash"])
    if Converter.PROFILE_FIRST_OSP:
        raise SystemExit("Disable profiling for isolated diagnostics")
    pack = Bench.load_test_pack()
    subset = dict(pack, osps=[e for e in pack["osps"] if "steel p armor" in
                  (e if isinstance(e,str) else e["path"]).lower()])
    entry, = Bench.normalize_test_entries(subset)
    if Converter.resolve_osp_input(entry["orig_osp"])[2]:
        raise SystemExit("Expected original OSP")
    run, directory = Bench._create_unique_run_dir(prefix="ws5_probe_")
    start = time.perf_counter()
    results = {}
    summary = dict(run=run, shapes=results, source=Report.hash_file(__file__),
                   solver=Report.hash_file(SolverV2.__file__), engine=fp["engine_hash"])
    verdict = "error"
    previous_workers = Converter.PARALLEL_WORKERS
    try:
        bases = Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
        _, schedule = Bench.build_sweep_schedule(bases, step=0.1)
        def observe(engine, sg, fields, editable, stress, target, shape, legacy=None):
            if "breastplate (bouncy)" not in (target + " " + shape).lower():
                return
            key = target + " / " + shape
            print("WS5 sampling", key, flush=True)
            results[key] = probe(engine, sg, fields, editable, stress, schedule, trial=True, legacy=legacy, convergence=args.convergence_check)
        Converter.PARALLEL_WORKERS = 1
        Converter.WS5_OBSERVER = observe
        with tempfile.TemporaryDirectory(dir=directory) as out:
            failed = Converter.main(mods=[entry["orig_osp"]], force_fresh=True, no_mo2=True,
                out_dir_overrides={entry["orig_mod"]: os.path.join(out,"converted")},
                only_sliderset=sorted(entry["slidersets"] or ()))
        if failed or not results:
            raise RuntimeError("Conversion failed or no Breastplate matched")
        verdict = "observed"
    finally:
        Converter.WS5_OBSERVER = None
        Converter.PARALLEL_WORKERS = previous_workers
        if sys.platform == 'win32':
            import subprocess
            try:
                summary['peak_working_set_bytes'] = int(subprocess.check_output(
                    ['powershell.exe', '-NoProfile', '-Command',
                     f'(Get-Process -Id {os.getpid()}).PeakWorkingSet64'], text=True, timeout=10))
            except (OSError, ValueError, subprocess.SubprocessError):
                summary['peak_working_set_bytes'] = None
        summary["seconds"] = round(time.perf_counter()-start, 2)
        report = Path(directory)/"probe.json"
        report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        Report.append_experiment(os.path.join(Bench.BENCH_DIR, "experiments.jsonl"), run,
            ("Compare 24 and 192 iterations of the same bounded residual after H9b"
             if args.convergence_check else
             "Test a bounded joint residual after H9b on the unchanged pre-stress grid"),
            "tools/ws5_probe.py, SolverV2.py, Converter.py", fp, fp, summary,
            verdict, author="agent", task="WS5:A2-residual-P1" if args.convergence_check else "WS5:A2-residual", notes=" ".join(sys.argv))
        print("WS5 report", report)
        for key, data in results.items():
            print(key, data["reason"], "beyond bounds", data.get("beyond_bounds"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
