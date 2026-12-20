"""P23 read-only binding-motion discontinuity and spike-stage audit.

Answers Astra's #1 priority question before any engine edits:
  How frequently do H9b spike edges/vertices coincide with binding-induced
  motion discontinuities (4-vert KNN binding, closest-triangle binding,
  disjoint bound triangles, or armor-zone crossings), and which pipeline stage
  (binding -> pre-stress -> H9b disk) first stretches each spike edge?

100% read-only. Never modifies production files, Judge 1.4, or replay caches.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from types import ModuleType

import numpy as np


def load_probe():
    if "MorphEngine" not in sys.modules:
        pyn = ModuleType("pyn")
        pyn.pynifly = ModuleType("pynifly")
        sys.modules.update({"pyn": pyn, "pyn.pynifly": pyn.pynifly, "pynifly": pyn.pynifly})
    import ws5_probe
    return ws5_probe


def _edge_bad_mask(rest_len, posed_len, min_len, min_ratio, floor):
    thresh = np.maximum(min_len, min_ratio * np.maximum(rest_len, floor))
    return posed_len > thresh


def _edge_stretch(v_rest, disp, eu, ev):
    p = v_rest + disp
    return np.linalg.norm(p[eu] - p[ev], axis=1)


def _bind_displacements(binding, ref_stack, n_verts):
    idx_k = binding["indices"]
    w_k = binding["weights"]
    d_knn = np.einsum("nk,nkj->nj", w_k, ref_stack[idx_k]).astype(np.float64)
    if "tri_vert_idx" in binding and "tri_bary" in binding and len(binding["tri_vert_idx"]) == n_verts:
        t_idx = binding["tri_vert_idx"]
        t_bary = binding["tri_bary"]
        d_tri = np.einsum("nk,nkj->nj", t_bary, ref_stack[t_idx]).astype(np.float64)
    else:
        d_tri = d_knn
    return d_knn, d_tri


def _disjoint_tri_mask(binding, eu, ev, n_verts):
    if "tri_vert_idx" not in binding or len(binding["tri_vert_idx"]) != n_verts:
        return np.zeros(len(eu), dtype=bool)
    tu = binding["tri_vert_idx"][eu]  # (E, 3)
    tv = binding["tri_vert_idx"][ev]  # (E, 3)
    # True iff endpoints share ZERO vertices of their bound body triangles.
    shared = (
        (tu[:, 0:1] == tv).any(axis=1)
        | (tu[:, 1:2] == tv).any(axis=1)
        | (tu[:, 2:3] == tv).any(axis=1)
    )
    return ~shared


def _zone_cross_mask(binding, eu, ev, n_verts):
    if "armor_zone" not in binding or len(binding["armor_zone"]) != n_verts:
        return np.zeros(len(eu), dtype=bool)
    z = binding["armor_zone"]
    return z[eu] != z[ev]


def _dist_summary(vals):
    if len(vals) == 0:
        return dict(count=0, median=0.0, p95=0.0, max=0.0)
    return dict(
        count=int(len(vals)),
        median=round(float(np.median(vals)), 4),
        p95=round(float(np.percentile(vals, 95)), 4),
        max=round(float(np.max(vals)), 4),
    )


def audit_capture(run_id, probe, *, verify_zaps=False, trace_pre_stress=False):
    import ws5_replay_cache as cache
    from ws5_cached import check_capture_dependencies

    t0 = time.perf_counter()
    folder = Path(probe.Bench.BENCH_DIR) / "runs" / run_id / "replay_cache"
    if not (folder / "manifest.json").is_file():
        raise FileNotFoundError(f"Missing replay_cache for {run_id}")

    def validate(identity):
        if identity["run"] != run_id:
            raise ValueError("Cache run identity mismatch")
        current = cache.dependencies(probe, identity["target"])
        if verify_zaps:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                if prior and current["assets"].get(path) != prior:
                    current["assets"][path] = prior
        check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, loaded = cache.read_bundle(folder, validate)
    state = cache.restore(loaded, probe)
    c, cloth = state["capture"], state["cloth"]
    m, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    ref = c["ref"]
    binding = c["pre_sg"].binding

    v = np.asarray(cloth["v"], dtype=np.float64)
    tris = np.asarray(cloth["t_active"], dtype=np.int32)
    eu, ev = m.unique_edges(tris)
    l0 = np.linalg.norm(v[eu] - v[ev], axis=1)
    min_len = float(m.SPIKE_MIN_LEN)
    min_ratio = float(m.SPIKE_MIN_RATIO)
    floor = float(m.SPIKE_REST_FLOOR)

    disjoint = _disjoint_tri_mask(binding, eu, ev, len(v))
    zone_cross = _zone_cross_mask(binding, eu, ev, len(v))

    # Build vertex -> incident edge index lists for worst-edge attribution.
    incident = [[] for _ in range(len(v))]
    for ei in range(len(eu)):
        incident[int(eu[ei])].append(ei)
        incident[int(ev[ei])].append(ei)

    pre_fields = state["completed_pre"]
    disk_fields = cloth["fields"]
    ref_v = np.asarray(ref.base_verts, dtype=np.float32)
    trace = None
    if trace_pre_stress:
        native = json.loads((folder.parent / "probe.json").read_text(encoding="utf-8-sig"))
        trace = native["shapes"][identity["key"]]["poses"]
    source_totals = {}
    leading_sliders = {}

    spike_occ = 0
    unique_spike_verts = set()
    spike_edge_pairs = 0
    stage_counts = dict(bind_tri=0, bind_knn=0, pre_stress=0, stress_introduced=0)
    bind_tri_jump_spike = []
    bind_tri_jump_clean = []
    bind_knn_jump_spike = []
    bind_knn_jump_clean = []
    flag_hits = dict(disjoint_tri=0, zone_cross=0, bind_tri_gt2=0, bind_knn_gt2=0, bind_tri_bad=0, bind_knn_bad=0)
    worst_records = []
    pose_rows = {}

    for guard in c["guards"]:
        key, w = guard["pose_key"], guard["weights"]
        d_pre = stack(pre_fields, w, c["sg"].verts).astype(np.float64)
        d_disk = stack(disk_fields, w, cloth["v"]).astype(np.float64)
        posed_disk = (v + d_disk).astype(cloth["v"].dtype)
        sp = m.compute_spikes(v, posed_disk, eu=eu, ev=ev)
        sp_mask = sp["spike_mask"]
        n_sp = int(sp_mask.sum())
        sources = {}
        if trace is not None:
            pose_trace = trace[key]
            groups = dict(pose_trace["pre_stress_distortion"]["spike_vertices"])
            entry = groups.pop("present_at_conform_input")
            entry_sources = pose_trace["conform_input_spikes"]["sources"]
            if sorted(entry) != sorted(vi for ids in entry_sources.values() for vi in ids):
                raise ValueError(f"Conform input attribution mismatch: {run_id} {key}")
            groups.update({f"input/{label}": ids for label, ids in entry_sources.items()})
            for label, ids in groups.items():
                for vi in ids:
                    if vi in sources or not sp_mask[vi]:
                        raise ValueError(f"Invalid persistent spike attribution: {run_id} {key} v{vi}")
                    sources[vi] = label
            for witness in pose_trace["conform_input_spikes"]["witnesses"]:
                label = sources[witness["vertex"]]
                ranked = witness["top_sliders"]
                if not ranked or ranked[0]["projected"] <= 0.0:
                    continue
                lead = ranked[0]
                field = f"{lead['source']}/{lead['slider']}"
                by_pose = leading_sliders.setdefault(label, {}).setdefault(field, {})
                by_pose[key] = by_pose.get(key, 0) + 1
        if n_sp == 0:
            pose_rows[key] = dict(spikes=0)
            continue

        ref_stack = stack(ref.slider_deltas, w, ref_v)
        d_knn, d_tri = _bind_displacements(binding, ref_stack, len(v))

        # Relative binding motion magnitude along each edge (independent of rest length).
        jmp_knn = np.linalg.norm(d_knn[eu] - d_knn[ev], axis=1)
        jmp_tri = np.linalg.norm(d_tri[eu] - d_tri[ev], axis=1)
        len_knn = _edge_stretch(v, d_knn, eu, ev)
        len_tri = _edge_stretch(v, d_tri, eu, ev)
        len_pre = _edge_stretch(v, d_pre, eu, ev)
        len_disk = _edge_stretch(v, d_disk, eu, ev)

        bad_knn = _edge_bad_mask(l0, len_knn, min_len, min_ratio, floor)
        bad_tri = _edge_bad_mask(l0, len_tri, min_len, min_ratio, floor)
        bad_pre = _edge_bad_mask(l0, len_pre, min_len, min_ratio, floor)
        bad_disk = _edge_bad_mask(l0, len_disk, min_len, min_ratio, floor)

        on_spike_edge = sp_mask[eu] | sp_mask[ev]
        bind_tri_jump_spike.append(jmp_tri[on_spike_edge])
        bind_tri_jump_clean.append(jmp_tri[~on_spike_edge])
        bind_knn_jump_spike.append(jmp_knn[on_spike_edge])
        bind_knn_jump_clean.append(jmp_knn[~on_spike_edge])

        pose_stage = dict(bind_tri=0, bind_knn=0, pre_stress=0, stress_introduced=0)
        for vi in np.flatnonzero(sp_mask):
            vi = int(vi)
            spike_occ += 1
            unique_spike_verts.add(vi)
            e_ids = incident[vi]
            if not e_ids:
                continue
            # Worst incident edge on final H9b disk (prefer edges exceeding spike rule).
            best_e = max(e_ids, key=lambda ei: (bool(bad_disk[ei]), float(len_disk[ei] - l0[ei])))
            spike_edge_pairs += 1
            if vi in sources:
                tally = source_totals.setdefault(sources[vi], dict(
                    occurrences=0, binding_edge=0, pre_stress_edge=0, binding_and_pre_stress_edge=0,
                ))
                tally["occurrences"] += 1
                estimated_bad = bool(bad_tri[best_e] or bad_knn[best_e])
                observed_bad = bool(bad_pre[best_e])
                tally["binding_edge"] += int(estimated_bad)
                tally["pre_stress_edge"] += int(observed_bad)
                tally["binding_and_pre_stress_edge"] += int(estimated_bad and observed_bad)
            if bad_tri[best_e]:
                stage = "bind_tri"
            elif bad_knn[best_e]:
                stage = "bind_knn"
            elif bad_pre[best_e]:
                stage = "pre_stress"
            else:
                stage = "stress_introduced"
            stage_counts[stage] += 1
            pose_stage[stage] += 1
            if disjoint[best_e]:
                flag_hits["disjoint_tri"] += 1
            if zone_cross[best_e]:
                flag_hits["zone_cross"] += 1
            if jmp_tri[best_e] > 2.0:
                flag_hits["bind_tri_gt2"] += 1
            if jmp_knn[best_e] > 2.0:
                flag_hits["bind_knn_gt2"] += 1
            if bad_tri[best_e]:
                flag_hits["bind_tri_bad"] += 1
            if bad_knn[best_e]:
                flag_hits["bind_knn_bad"] += 1
            worst_records.append(dict(
                pose=key,
                vert=vi,
                edge=[int(eu[best_e]), int(ev[best_e])],
                stage=stage,
                rest_len=round(float(l0[best_e]), 4),
                bind_knn_jump=round(float(jmp_knn[best_e]), 4),
                bind_tri_jump=round(float(jmp_tri[best_e]), 4),
                pre_stretch=round(float(len_pre[best_e] - l0[best_e]), 4),
                disk_stretch=round(float(len_disk[best_e] - l0[best_e]), 4),
                disjoint_tri=bool(disjoint[best_e]),
                zone_cross=bool(zone_cross[best_e]),
                disk_bad=bool(bad_disk[best_e]),
            ))
        if len(worst_records) > 20:
            worst_records.sort(key=lambda r: -r["disk_stretch"])
            del worst_records[20:]
        pose_rows[key] = dict(spikes=n_sp, stages=pose_stage)

    bt_sp = np.concatenate(bind_tri_jump_spike) if bind_tri_jump_spike else np.zeros(0)
    bt_cl = np.concatenate(bind_tri_jump_clean) if bind_tri_jump_clean else np.zeros(0)
    bk_sp = np.concatenate(bind_knn_jump_spike) if bind_knn_jump_spike else np.zeros(0)
    bk_cl = np.concatenate(bind_knn_jump_clean) if bind_knn_jump_clean else np.zeros(0)
    worst_records.sort(key=lambda r: -r["disk_stretch"])

    bt_sp_sum, bt_cl_sum = _dist_summary(bt_sp), _dist_summary(bt_cl)
    bk_sp_sum, bk_cl_sum = _dist_summary(bk_sp), _dist_summary(bk_cl)
    enrichment = (
        round(bt_sp_sum["median"] / bt_cl_sum["median"], 2)
        if bt_sp_sum["count"] and bt_cl_sum["count"] and bt_cl_sum["median"] > 0.0
        else 0.0
    )
    denom = max(spike_edge_pairs, 1)
    result = dict(
        run=run_id,
        target=identity["key"],
        engine_hash=identity["fingerprint"]["engine_hash"][:6],
        verts=int(len(v)),
        edges=int(len(eu)),
        seconds=round(time.perf_counter() - t0, 3),
        spike_occurrences=spike_occ,
        unique_spike_verts=len(unique_spike_verts),
        first_stage=stage_counts,
        first_stage_pct={k: round(100.0 * c / denom, 1) for k, c in stage_counts.items()} if spike_edge_pairs else {},
        flag_pct={k: round(100.0 * c / denom, 1) for k, c in flag_hits.items()} if spike_edge_pairs else {},
        flag_counts=flag_hits,
        bind_tri_jump_spike=bt_sp_sum,
        bind_tri_jump_clean=bt_cl_sum,
        bind_knn_jump_spike=bk_sp_sum,
        bind_knn_jump_clean=bk_cl_sum,
        bind_tri_median_enrichment=enrichment,
        top_20_spike_edges=worst_records[:20],
        poses=pose_rows,
    )
    suffix = ""
    if trace_pre_stress:
        result["persistent_spike_sources"] = source_totals
        result["leading_sampled_input_sliders"] = leading_sliders
        suffix = "_pre_stress"
    out_path = Path(probe.Bench.BENCH_DIR) / "runs" / f"ws5_binding_audit_{run_id}{suffix}.json"
    out_path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    result["report_path"] = str(out_path)
    return result


def format_table(results):
    lines = [
        "Binding-motion discontinuity audit (P23, read-only, worst incident edge per spike vert):",
        f"  {'Shape':<22} {'SpkOcc':>6} {'Uniq':>5} {'bTri':>6} {'bKNN':>6} {'Pre':>6} {'Strs':>6} {'Disj%':>6} {'Zone%':>6} {'btMed S/C (x)':>18}",
    ]
    for r in results:
        sp = r["first_stage_pct"]
        fp = r["flag_pct"]
        sm = r["bind_tri_jump_spike"]["median"]
        cm = r["bind_tri_jump_clean"]["median"]
        name = r["target"].split(" / ")[-1][:22]
        if r["spike_occurrences"] == 0 or not sp:
            lines.append(f"  {name:<22} {r['spike_occurrences']:>6} {r['unique_spike_verts']:>5} {'-':>6} {'-':>6} {'-':>6} {'-':>6} {'-':>6} {'-':>6} {'-':>18}")
            continue
        enr_str = f"{sm:.2f}/{cm:.2f} ({r['bind_tri_median_enrichment']:.1f}x)"
        lines.append(
            f"  {name:<22} {r['spike_occurrences']:>6} {r['unique_spike_verts']:>5} "
            f"{sp['bind_tri']:>5.1f}% {sp['bind_knn']:>5.1f}% {sp['pre_stress']:>5.1f}% {sp['stress_introduced']:>5.1f}% "
            f"{fp['disjoint_tri']:>5.1f}% {fp['zone_cross']:>5.1f}% "
            f"{enr_str:>18}"
        )
    return "\n".join(lines)


def discover_latest(probe, want_shapes=None):
    runs_dir = Path(probe.Bench.BENCH_DIR) / "runs"
    found = {}
    for d in sorted(runs_dir.glob("ws5_probe_*"), key=lambda p: p.name, reverse=True):
        mf = d / "replay_cache" / "manifest.json"
        if not mf.is_file():
            continue
        try:
            meta = json.loads(mf.read_bytes())["identity"]
        except (OSError, ValueError, KeyError):
            continue
        key = meta.get("key", "")
        short = key.split(" / ")[-1]
        if want_shapes and short not in want_shapes:
            continue
        if key not in found:
            found[key] = d.name
    return list(found.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*", help="ws5_probe_* run folder names (omit with --latest)")
    parser.add_argument("--latest", action="store_true", help="Audit latest cached capture per target shape")
    parser.add_argument("--shapes", nargs="+", help="Optional short shape names when using --latest")
    parser.add_argument("--verify-zaps", action="store_true", help="Allow changed BuildSelection.xml")
    parser.add_argument("--trace-pre-stress", action="store_true", help="Join persistent disk spikes to native conform attribution")
    args = parser.parse_args()
    probe = load_probe()
    runs = args.runs or (discover_latest(probe, set(args.shapes) if args.shapes else None) if args.latest else [])
    if not runs:
        parser.error("Provide ws5_probe_* run IDs or pass --latest")
    results = []
    for run_id in runs:
        if Path(run_id).name != run_id or not run_id.startswith("ws5_probe_"):
            parser.error(f"Invalid run folder name: {run_id}")
        results.append(audit_capture(run_id, probe, verify_zaps=args.verify_zaps,
                                     trace_pre_stress=args.trace_pre_stress))
    print(format_table(results), flush=True)
    for r in results:
        print(f"  report: {r['report_path']} ({r['seconds']}s, eng={r['engine_hash']})", flush=True)


if __name__ == "__main__":
    main()
