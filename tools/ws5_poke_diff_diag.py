"""Read-only attribution diagnostic for Stage 4 a_clr_sl body_poke deltas.

Uses the exact Judge 1.4 `_body_poke_mask` criteria (`bench/Metrics.py`) and
materialized serialized disk parity to compare `control` vs `a_clr_sl` on one
or more Canary #2 capture folders, attributing every newly poked body vertex.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_ube_a_screen as ube_a
import ws5_ube_bc_screen as ube_bc


def _poke_hits_with_tris(
    metrics_mod,
    body_surf,
    cloth_verts,
    active_tris,
    *,
    max_dist,
    eps,
    rest_body_verts=None,
    rest_cloth_verts=None,
    overhang_dz=None,
    k_c=8,
):
    """Mirror bench/Metrics._body_poke_mask and also return the closest hitting cloth tri per body vert."""
    n_b = len(body_surf.verts)
    hit_mask = np.zeros(n_b, dtype=bool)
    hit_tri = np.full(n_b, -1, dtype=np.int32)
    hit_dist = np.full(n_b, np.inf, dtype=np.float64)
    hit_sd = np.full(n_b, np.nan, dtype=np.float64)
    hit_bdot = np.full(n_b, np.nan, dtype=np.float64)
    if len(active_tris) == 0 or len(cloth_verts) == 0:
        return hit_mask, hit_tri, hit_dist, hit_sd, hit_bdot

    cv = np.asarray(cloth_verts, dtype=np.float64)
    ct_all = np.asarray(active_tris, dtype=np.int32)
    used_verts = cv[np.unique(ct_all)]
    bmin = used_verts.min(axis=0) - max_dist
    bmax = used_verts.max(axis=0) + max_dist
    in_box = np.all((body_surf.verts >= bmin) & (body_surf.verts <= bmax), axis=1)
    if not np.any(in_box):
        return hit_mask, hit_tri, hit_dist, hit_sd, hit_bdot

    b_idx = np.where(in_box)[0]
    b_pts = body_surf.verts[b_idx]
    b_norms = body_surf.vert_normals[b_idx]
    c_centers = (cv[ct_all[:, 0]] + cv[ct_all[:, 1]] + cv[ct_all[:, 2]]) / 3.0
    c_norms = metrics_mod.compute_face_normals(cv, ct_all)
    c_tree = cKDTree(c_centers, balanced_tree=False)
    kc = min(k_c, len(ct_all))

    chunk = int(getattr(metrics_mod, "DEFAULT_QUERY_CHUNK_SIZE", 4096))
    for start in range(0, len(b_idx), chunk):
        end = min(start + chunk, len(b_idx))
        pts_c = b_pts[start:end]
        norms_c = b_norms[start:end]
        _, cand = c_tree.query(pts_c, k=kc)
        if kc == 1:
            cand = cand[:, None]
        ct = ct_all[cand]
        cp, bu, bv, bw = metrics_mod.closest_points_on_triangles(
            pts_c, cv[ct[:, :, 0]], cv[ct[:, :, 1]], cv[ct[:, :, 2]]
        )
        diff = pts_c[:, None, :] - cp
        dists = np.linalg.norm(diff, axis=2)
        cn = c_norms[cand]
        sd = np.einsum("bkj,bkj->bk", diff, cn)
        bn_dot = np.einsum("bj,bkj->bk", norms_c, cn)
        interior = (bu > 0.02) & (bv > 0.02) & (bw > 0.02)
        poke = interior & (bn_dot > 0.25) & (sd > eps) & (dists < max_dist)
        if rest_body_verts is not None and rest_cloth_verts is not None and overhang_dz is not None:
            b_rest_z = rest_body_verts[b_idx[start:end], 2][:, None]
            tri_rest_z = (
                rest_cloth_verts[ct[:, :, 0], 2] * bu
                + rest_cloth_verts[ct[:, :, 1], 2] * bv
                + rest_cloth_verts[ct[:, :, 2], 2] * bw
            )
            poke &= (np.abs(b_rest_z - tri_rest_z) <= overhang_dz)

        any_poke = np.any(poke, axis=1)
        if not np.any(any_poke):
            continue
        masked_d = np.where(poke, dists, np.inf)
        best_k = np.argmin(masked_d, axis=1)
        loc_rows = np.where(any_poke)[0]
        dst = b_idx[start + loc_rows]
        bk = best_k[loc_rows]
        hit_mask[dst] = True
        hit_tri[dst] = cand[loc_rows, bk]
        hit_dist[dst] = dists[loc_rows, bk]
        hit_sd[dst] = sd[loc_rows, bk]
        hit_bdot[dst] = bn_dot[loc_rows, bk]
    return hit_mask, hit_tri, hit_dist, hit_sd, hit_bdot


def _tri_ctrl_reason(metrics_mod, ctrl_verts, body_surf, tri_vids, b_pt, b_norm, eps, max_dist):
    """Classify why control did NOT count this body vertex on the same triangle."""
    t_v = ctrl_verts[tri_vids]
    cp, bu, bv, bw = metrics_mod.closest_points_on_triangles(
        b_pt[None, :], t_v[0][None, None, :], t_v[1][None, None, :], t_v[2][None, None, :]
    )
    diff = b_pt - cp[0, 0]
    dist = float(np.linalg.norm(diff))
    cn = metrics_mod.compute_face_normals(t_v, np.array([[0, 1, 2]], dtype=np.int32))[0]
    sd = float(np.dot(diff, cn))
    bdot = float(np.dot(b_norm, cn))
    interior = (float(bu[0, 0]) > 0.02) and (float(bv[0, 0]) > 0.02) and (float(bw[0, 0]) > 0.02)
    if dist >= max_dist:
        return "entered_max_dist", dist, sd, bdot
    if sd <= eps:
        return "crossed_cloth_plane", dist, sd, bdot
    if bdot <= 0.25:
        return "normal_aligned_past_0.25", dist, sd, bdot
    if not interior:
        return "shifted_into_tri_interior", dist, sd, bdot
    return "entered_knn_window", dist, sd, bdot


def run_capture(folder, verify_zaps, archived_selection, *, edge_slack=0.05, allow_non_c2=False):
    import ws5_native_context
    import ws5_quality_review as quality
    import ws5_upstream

    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    converter, morph, metrics_mod = probe.Converter, probe.MorphEngine, probe.Metrics
    ube_bc.check_canary2_config(converter, morph, allow_non_c2=allow_non_c2)
    identity, state, parity, _zaps = quality.load_capture(folder, probe, verify_zaps, archived_selection)
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} failed replay parity")

    sname = identity["target"]["shape"]
    cloth = state["cloth"]
    body = state["body"]
    scoring = state["scoring"]
    capture = state["capture"]
    guards = capture["guards"]
    rest_verts = cloth["v"].astype(np.float64)
    tris = cloth["t_active"]
    editable = set(capture["editable"])
    excluded = set(ws5_native_context.tier3_sliders(capture["stress"]))

    ctrl_replayed, _ = ube_bc.replay_arm(converter, morph, metrics_mod, state, arm="control")
    ws5_upstream.require_parity(ctrl_replayed, capture["legacy"])
    ctrl_fields, _ = ube_bc.materialize_candidate_fields(ws5_native_context, state, morph, ctrl_replayed)
    ube_bc.require_disk_parity(ctrl_fields, cloth["fields"], label=f"{sname}:control")

    locked_mask, freeze_x_mask = ube_a._compute_lock_and_freeze(probe, converter, morph, state)
    pre_sg = capture["pre_sg"]
    follow_couples = capture["engine"]._get_tube_couples(
        pre_sg.verts, pre_sg.topo, pre_sg.binding, pre_sg.normals
    )
    eps_val = float(scoring.get("eps", metrics_mod.DEFAULT_VISIBILITY_EPS))
    eps_rest_val = float(scoring.get("eps_rest", metrics_mod.DEFAULT_EPS_REST))
    float_margin_val = float(scoring.get("float_margin", metrics_mod.DEFAULT_FLOAT_MARGIN))
    poke_max_dist = float(getattr(metrics_mod, "DEFAULT_POKE_MAX_DIST", 2.5))
    exclude_overhang_val = bool(scoring.get("exclude_overhang", True))
    overhang_dz_val = float(scoring.get("overhang_dz", metrics_mod.DEFAULT_OVERHANG_DZ))

    pose_surfs = {
        spec["pose_key"]: metrics_mod.prepare_body_surface(
            body.base_verts + morph.stack_weighted_deltas(body.body_eval_deltas, spec["weights"], body.base_verts),
            body.base_tri_arr,
        )
        for spec in guards
    }
    edited_disk, solver_stats = ube_a.run_stage4_active_set(
        metrics_mod, rest_verts, tris, ctrl_fields, editable, excluded,
        locked_mask, freeze_x_mask, guards,
        pose_surfs,
        morph.stack_weighted_deltas,
        topo=pre_sg.topo,
        binding=pre_sg.binding,
        follow_couples=follow_couples,
        eps=eps_val,
        float_margin=float_margin_val,
        relax_float=False,
        edge_lp_guard=True,
        edge_slack=edge_slack,
    )
    synth = dict(ctrl_replayed)
    for k, arr in edited_disk.items():
        if k in editable and k not in excluded and not np.array_equal(arr, ctrl_fields[k]):
            synth[k] = arr
    arm_fields, _ = ube_bc.materialize_candidate_fields(ws5_native_context, state, morph, synth)

    rest_surf = metrics_mod.prepare_body_surface(body.base_verts, body.base_tri_arr)
    oracle = metrics_mod.build_rest_oracle(
        rest_verts, tris, rest_surf, eps_rest=eps_rest_val, poke_max_dist=poke_max_dist,
    )
    active_tris = tris[oracle["tri_ok"]] if len(tris) > 0 else tris
    rest_poke = oracle["rest_body_poke"]
    has_topo = len(rest_surf.tri_centers) == len(body.base_tri_arr)

    causes = Counter()
    tri_states = Counter()
    tri_hits = Counter()
    pose_rows = []
    tot_ctrl = 0
    tot_arm = 0
    tot_new = 0
    tot_resv = 0
    parity_ok = True
    examples = []

    for spec in guards:
        pk = spec["pose_key"]
        surf = pose_surfs[pk]
        ctrl_p = rest_verts + morph.stack_weighted_deltas(ctrl_fields, spec["weights"], rest_verts)
        arm_p = rest_verts + morph.stack_weighted_deltas(arm_fields, spec["weights"], rest_verts)
        c_sd = metrics_mod.query_signed_distance(ctrl_p, surf, eps=eps_val)["signed_dist"]
        a_sd = metrics_mod.query_signed_distance(arm_p, surf, eps=eps_val)["signed_dist"]

        kw = dict(
            max_dist=poke_max_dist,
            eps=eps_val,
            rest_body_verts=(rest_surf.verts if (exclude_overhang_val and has_topo) else None),
            rest_cloth_verts=(rest_verts if (exclude_overhang_val and has_topo) else None),
            overhang_dz=(overhang_dz_val if (exclude_overhang_val and has_topo) else None),
        )
        c_mask, _, _, _, _ = _poke_hits_with_tris(metrics_mod, surf, ctrl_p, active_tris, **kw)
        a_mask, a_tri, a_dist, a_ps, a_bdot = _poke_hits_with_tris(metrics_mod, surf, arm_p, active_tris, **kw)
        c_new = c_mask & (~rest_poke)
        a_new = a_mask & (~rest_poke)

        # Verify parity with Metrics._body_poke_mask
        c_ref = metrics_mod._body_poke_mask(surf, ctrl_p, active_tris, **kw) & (~rest_poke)
        a_ref = metrics_mod._body_poke_mask(surf, arm_p, active_tris, **kw) & (~rest_poke)
        if not (np.array_equal(c_new, c_ref) and np.array_equal(a_new, a_ref)):
            parity_ok = False

        added = np.where(a_new & (~c_new))[0]
        removed = np.where(c_new & (~a_new))[0]
        c_cnt = int(np.count_nonzero(c_new))
        a_cnt = int(np.count_nonzero(a_new))
        tot_ctrl += c_cnt
        tot_arm += a_cnt
        tot_new += len(added)
        tot_resv += len(removed)
        if added.size or removed.size:
            pose_rows.append({
                "pose": pk,
                "ctrl": c_cnt,
                "arm": a_cnt,
                "delta": a_cnt - c_cnt,
                "added": int(len(added)),
                "removed": int(len(removed)),
            })

        for bv in added.tolist():
            ti = int(a_tri[bv])
            tv = active_tris[ti]
            reason, c_d, c_ps, c_bd = _tri_ctrl_reason(
                metrics_mod, ctrl_p, surf, tv, surf.verts[bv], surf.vert_normals[bv], eps_val, poke_max_dist
            )
            causes[reason] += 1
            a_corner_bur = bool(np.any(a_sd[tv] < -eps_val))
            c_corner_bur = bool(np.any(c_sd[tv] < -eps_val))
            if a_corner_bur:
                tstate = "still_has_buried_corner"
            elif c_corner_bur:
                tstate = "corners_cleared_chord_sag"
            else:
                tstate = "all_corners_clear"
            tri_states[tstate] += 1
            tri_key = f"{int(tv[0])},{int(tv[1])},{int(tv[2])}"
            tri_hits[tri_key] += 1
            if len(examples) < 12:
                examples.append({
                    "pose": pk,
                    "body_vid": int(bv),
                    "tri": [int(x) for x in tv.tolist()],
                    "reason": reason,
                    "tri_state": tstate,
                    "ctrl_dist": round(c_d, 4),
                    "arm_dist": round(float(a_dist[bv]), 4),
                    "ctrl_plane_sd": round(c_ps, 4),
                    "arm_plane_sd": round(float(a_ps[bv]), 4),
                    "ctrl_bdot": round(c_bd, 4),
                    "arm_bdot": round(float(a_bdot[bv]), 4),
                    "ctrl_min_corner_sd": round(float(np.min(c_sd[tv])), 4),
                    "arm_min_corner_sd": round(float(np.min(a_sd[tv])), 4),
                    "max_corner_move": round(float(np.max(np.linalg.norm(arm_p[tv] - ctrl_p[tv], axis=1))), 4),
                })

    pose_rows.sort(key=lambda r: -r["delta"])
    return {
        "capture": folder.name,
        "shape": sname,
        "edge_slack": edge_slack,
        "parity_ok": parity_ok,
        "poke_max_dist": poke_max_dist,
        "ctrl_poke": tot_ctrl,
        "arm_poke": tot_arm,
        "net_delta": tot_arm - tot_ctrl,
        "added_occ": tot_new,
        "removed_occ": tot_resv,
        "causes": dict(causes),
        "tri_states": dict(tri_states),
        "top_tris": [{"tri": k, "added": v} for k, v in tri_hits.most_common(8)],
        "top_poses": pose_rows[:8],
        "examples": examples,
        "solved_group_commits": solver_stats.get("solved_group_commits", 0),
        "seconds": round(perf_counter() - started, 3),
    }


def print_report(results):
    print("=== Stage 4 a_clr_sl body_poke Attribution (Judge 1.4 exact parity) ===")
    for r in results:
        print(
            f"\n{r['shape']} | ctrl={r['ctrl_poke']} arm={r['arm_poke']} net={r['net_delta']:+d} "
            f"(+{r['added_occ']} / -{r['removed_occ']}) | slv={r['solved_group_commits']} | "
            f"parity={'OK' if r['parity_ok'] else 'FAIL'} | max_dist={r['poke_max_dist']}"
        )
        c_str = " ".join(f"{k}={v}" for k, v in sorted(r["causes"].items(), key=lambda kv: -kv[1]))
        t_str = " ".join(f"{k}={v}" for k, v in sorted(r["tri_states"].items(), key=lambda kv: -kv[1]))
        print(f"  causes:     {c_str or 'none'}")
        print(f"  tri_states: {t_str or 'none'}")
        for pr in r["top_poses"][:6]:
            print(
                f"  pose {pr['pose']:26s} {pr['ctrl']:4d}->{pr['arm']:4d} "
                f"(net={pr['delta']:+4d}, +{pr['added']}/-{pr['removed']})"
            )
        if r["top_tris"]:
            tt = " ".join(f"[{x['tri']}]:{x['added']}" for x in r["top_tris"][:6])
            print(f"  top_tris:   {tt}")
        for ex in r["examples"][:4]:
            print(
                f"  ex {ex['pose']} bv={ex['body_vid']} tri={ex['tri']} {ex['reason']} / {ex['tri_state']} "
                f"d={ex['ctrl_dist']}->{ex['arm_dist']} psd={ex['ctrl_plane_sd']}->{ex['arm_plane_sd']} "
                f"bd={ex['ctrl_bdot']}->{ex['arm_bdot']} csd={ex['ctrl_min_corner_sd']}->{ex['arm_min_corner_sd']} mv={ex['max_corner_move']}"
            )


def main(argv=None):
    p = argparse.ArgumentParser(description="Attribute Stage 4 a_clr_sl body_poke changes vs control")
    p.add_argument("captures", nargs="+", help="Capture run directory path(s)")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--edge-slack", type=float, default=0.05)
    p.add_argument("--allow-non-c2-config", action="store_true")
    p.add_argument("--out", default="")
    args = p.parse_args(argv)

    results = [
        run_capture(
            Path(cap),
            args.verify_zaps,
            args.archived_selection,
            edge_slack=args.edge_slack,
            allow_non_c2=args.allow_non_c2_config,
        )
        for cap in args.captures
    ]
    print_report(results)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_poke_diff_{ts}" / "poke_diff.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"schema": 1, "results": results}, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved body_poke attribution -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
