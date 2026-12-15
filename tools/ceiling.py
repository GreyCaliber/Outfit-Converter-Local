"""
ceiling.py — WS3 Feasibility Ceiling Probe (posed hit_fn gradient push)
=======================================================================
Usage:
  py -3 tools\ceiling.py [--sweep-run <id>] [--target <mod>] [--threshold <stretch_ratio>]
"""

import argparse
from datetime import datetime
import json
import os
import sys
import time

import numpy as np
from scipy.spatial import cKDTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
BENCH_PY_DIR = os.path.join(REPO_ROOT, "bench")
for p in (REPO_ROOT, BENCH_PY_DIR, SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from Common import parse_xml_safe
import Bench
import Config
import Converter
import Metrics
import MorphEngine
import Report

CEILING_TXT_PATH = os.path.join(Bench.BENCH_DIR, "ceiling_latest.txt")
CEILING_JSON_PATH = os.path.join(Bench.BENCH_DIR, "ceiling_latest.json")
EXPERIMENTS_LOG_PATH = os.path.join(Bench.BENCH_DIR, "experiments.jsonl")

DEFAULT_BASES = ("BustierXL", "PlusOnBaphomet")
LABEL_RANK = {"fixable": 0, "mesh-limited": 1, "needs-geometry": 2}


def _adaptive_bary_grid(n_sub):
    b_list = []
    for bi in range(n_sub + 1):
        for bj in range(n_sub + 1 - bi):
            bk = n_sub - bi - bj
            if (bi == n_sub) or (bj == n_sub) or (bk == n_sub):
                continue
            if (n_sub % 2 == 0) and (
                (bi == n_sub // 2 and bj == n_sub // 2)
                or (bj == n_sub // 2 and bk == n_sub // 2)
                or (bk == n_sub // 2 and bi == n_sub // 2)
            ):
                continue
            if (n_sub % 3 == 0) and (bi == n_sub // 3 and bj == n_sub // 3):
                continue
            b_list.append((bi / n_sub, bj / n_sub, bk / n_sub))
    return np.array(b_list, dtype=np.float64) if b_list else None


def _body_poke_tri_deficits(
    posed_body_surf, curr_verts, active_tris, oracle,
    rest_body_verts, rest_cloth_verts, overhang_dz,
    poke_max_dist=Metrics.DEFAULT_POKE_MAX_DIST, eps=Metrics.EPS, k_c=8,
):
    n_verts = len(curr_verts)
    req = np.zeros(n_verts, dtype=np.float64)
    if len(active_tris) == 0 or len(curr_verts) == 0:
        return 0, req

    used_verts = curr_verts[np.unique(active_tris)]
    bmin = used_verts.min(axis=0) - poke_max_dist
    bmax = used_verts.max(axis=0) + poke_max_dist
    in_box = np.all((posed_body_surf.verts >= bmin) & (posed_body_surf.verts <= bmax), axis=1)
    if oracle.get("rest_body_poke") is not None and len(oracle["rest_body_poke"]) == len(posed_body_surf.verts):
        in_box &= (~oracle["rest_body_poke"])
    if not np.any(in_box):
        return 0, req

    b_idx = np.where(in_box)[0]
    b_pts = posed_body_surf.verts[b_idx]
    b_norms = posed_body_surf.vert_normals[b_idx]
    c_centers = (curr_verts[active_tris[:, 0]] + curr_verts[active_tris[:, 1]] + curr_verts[active_tris[:, 2]]) / 3.0
    c_norms = Metrics.compute_face_normals(curr_verts, active_tris)
    c_tree = cKDTree(c_centers, balanced_tree=False)
    kc = min(k_c, len(active_tris))
    has_overhang = (rest_body_verts is not None) and (rest_cloth_verts is not None) and (overhang_dz is not None)

    poke_hits = 0
    step = Metrics.DEFAULT_QUERY_CHUNK_SIZE
    for start in range(0, len(b_idx), step):
        end = min(start + step, len(b_idx))
        pts_c, norms_c = b_pts[start:end], b_norms[start:end]
        _, cand = c_tree.query(pts_c, k=kc)
        if kc == 1:
            cand = cand[:, None]
        cand = np.atleast_2d(cand)
        ct = active_tris[cand]
        cp, bu, bv, bw = Metrics.closest_points_on_triangles(
            pts_c, curr_verts[ct[:, :, 0]], curr_verts[ct[:, :, 1]], curr_verts[ct[:, :, 2]]
        )
        diff = pts_c[:, None, :] - cp
        dists = np.linalg.norm(diff, axis=2)
        cn = c_norms[cand]
        sd = np.einsum("bkj,bkj->bk", diff, cn)
        bn_dot = np.einsum("bj,bkj->bk", norms_c, cn)
        interior = (bu > 0.02) & (bv > 0.02) & (bw > 0.02)
        poke = interior & (bn_dot > 0.25) & (sd > eps) & (dists < poke_max_dist)
        if has_overhang:
            b_rest_z = rest_body_verts[b_idx[start:end], 2][:, None]
            tri_rest_z = (
                rest_cloth_verts[ct[:, :, 0], 2] * bu
                + rest_cloth_verts[ct[:, :, 1], 2] * bv
                + rest_cloth_verts[ct[:, :, 2], 2] * bw
            )
            poke &= (np.abs(b_rest_z - tri_rest_z) <= overhang_dz)
        if not np.any(poke):
            continue
        poke_hits += int(np.count_nonzero(np.any(poke, axis=1)))
        need = np.where(poke, np.clip(sd + 0.10, 0.0, 1.5), 0.0)
        br_arr, bk_arr = np.where(poke)
        bary_mat = (bu[br_arr, bk_arr], bv[br_arr, bk_arr], bw[br_arr, bk_arr])
        tri_hits = ct[br_arr, bk_arr]
        vals = need[br_arr, bk_arr]
        for col in range(3):
            keep = bary_mat[col] > 0.02
            if np.any(keep):
                np.maximum.at(req, tri_hits[keep, col], vals[keep])

    return poke_hits, req


def _collect_vec_deficits(
    curr_verts, rest_tris, posed_body_surf, rest_body_surf, oracle, v_margin,
    exclude_overhang=True, overhang_dz=8.0, eps=0.001,
    active_v_mask=None, active_e_mask=None, active_t_mask=None,
):
    n = len(curr_verts)
    sum_vec = np.zeros((n, 3), dtype=np.float64)
    max_mag = np.zeros(n, dtype=np.float64)
    vert_ok = oracle["vert_ok"] if active_v_mask is None else active_v_mask
    edge_ok = oracle["edge_ok"] if active_e_mask is None else active_e_mask
    tri_ok = oracle["tri_ok"] if active_t_mask is None else active_t_mask
    eu, ev = oracle["eu"], oracle["ev"]
    rest_bz = oracle.get("rest_body_z")
    has_topo = len(rest_body_surf.tri_centers) == len(posed_body_surf.tri_centers)
    below = 0

    bad_v = np.zeros(n, dtype=bool)
    bad_e = np.zeros(len(eu), dtype=bool)
    bad_t = np.zeros(len(rest_tris), dtype=bool)

    def _oh(q_res, sz):
        if not (exclude_overhang and has_topo and rest_bz is not None and sz is not None):
            return np.ones(len(q_res["signed_dist"]), dtype=bool)
        return np.abs(rest_body_surf.tri_centers[q_res["nearest_tri"], 2] - sz) <= overhang_dz

    def _add(v_arr, mag_arr, dir_arr):
        vec = mag_arr[:, None] * dir_arr
        for ax in range(3):
            np.add.at(sum_vec[:, ax], v_arr, vec[:, ax])
        np.maximum.at(max_mag, v_arr, mag_arr)

    v_idx = np.where(vert_ok)[0]
    if len(v_idx):
        vq = Metrics.query_signed_distance(curr_verts[v_idx], posed_body_surf, eps=eps)
        need = (vq["signed_dist"] < v_margin[v_idx] - 1e-3) & (~vq["suspect"]) & _oh(vq, rest_bz[v_idx] if rest_bz is not None else None)
        if np.any(need):
            below += int(np.count_nonzero(need))
            bad_v[v_idx[need]] = True
            d = np.clip(v_margin[v_idx[need]] - vq["signed_dist"][need], 0.0, 2.5)
            _add(v_idx[need], d, posed_body_surf.face_normals[vq["nearest_tri"][need]])

    if len(eu) and np.any(edge_ok):
        e_idx = np.where(edge_ok)[0]
        eq = Metrics.query_signed_distance(0.5 * (curr_verts[eu[e_idx]] + curr_verts[ev[e_idx]]), posed_body_surf, eps=eps)
        em = 0.5 * (v_margin[eu[e_idx]] + v_margin[ev[e_idx]])
        ez = 0.5 * (rest_bz[eu[e_idx]] + rest_bz[ev[e_idx]]) if rest_bz is not None else None
        need = (eq["signed_dist"] < em - 1e-3) & (~eq["suspect"]) & _oh(eq, ez)
        if np.any(need):
            below += int(np.count_nonzero(need))
            he = e_idx[need]
            bad_e[he] = True
            d = np.clip(em[need] - eq["signed_dist"][need], 0.0, 2.5)
            fn = posed_body_surf.face_normals[eq["nearest_tri"][need]]
            _add(eu[he], d, fn)
            _add(ev[he], d, fn)

    if len(rest_tris) and np.any(tri_ok):
        t_idx = np.where(tri_ok)[0]
        tv0, tv1, tv2 = curr_verts[rest_tris[t_idx, 0]], curr_verts[rest_tris[t_idx, 1]], curr_verts[rest_tris[t_idx, 2]]
        cq = Metrics.query_signed_distance((tv0 + tv1 + tv2) / 3.0, posed_body_surf, eps=eps)
        tm = (v_margin[rest_tris[t_idx, 0]] + v_margin[rest_tris[t_idx, 1]] + v_margin[rest_tris[t_idx, 2]]) / 3.0
        cz = (rest_bz[rest_tris[t_idx, 0]] + rest_bz[rest_tris[t_idx, 1]] + rest_bz[rest_tris[t_idx, 2]]) / 3.0 if rest_bz is not None else None
        need = (cq["signed_dist"] < tm - 1e-3) & (~cq["suspect"]) & _oh(cq, cz)
        if np.any(need):
            below += int(np.count_nonzero(need))
            hti = t_idx[need]
            bad_t[hti] = True
            d = np.clip(tm[need] - cq["signed_dist"][need], 0.0, 2.5)
            fn = posed_body_surf.face_normals[cq["nearest_tri"][need]]
            ht = rest_tris[hti]
            for c in range(3):
                _add(ht[:, c], d, fn)

        p_max_e = np.maximum(np.linalg.norm(tv1 - tv0, axis=1), np.maximum(np.linalg.norm(tv2 - tv1, axis=1), np.linalg.norm(tv0 - tv2, axis=1)))
        cpos = np.where(p_max_e > 2.5)[0]
        if len(cpos):
            nsubs = np.clip(np.ceil(p_max_e[cpos] / 1.5).astype(np.int32), 4, 8)
            for ns in np.unique(nsubs):
                bary = _adaptive_bary_grid(int(ns))
                if bary is None:
                    continue
                st = t_idx[cpos[nsubs == ns]]
                f_pts = np.einsum("sc,mcj->msj", bary, curr_verts[rest_tris[st]]).reshape(-1, 3)
                fq = Metrics.query_signed_distance(f_pts, posed_body_surf, eps=eps)
                fz = np.einsum("sc,mc->ms", bary, rest_bz[rest_tris[st]]).reshape(-1) if rest_bz is not None else None
                fm = np.maximum(0.12, np.einsum("sc,mc->ms", bary, v_margin[rest_tris[st]]).reshape(-1))
                need_f = (fq["signed_dist"] < fm - 1e-3) & (~fq["suspect"]) & _oh(fq, fz)
                if np.any(need_f):
                    below += int(np.count_nonzero(need_f))
                    fd = np.where(need_f, np.clip(fm - fq["signed_dist"], 0.0, 2.5), 0.0).reshape(len(st), len(bary))
                    bad_t[st[np.any(fd > 0.0, axis=1)]] = True
                    ffn = posed_body_surf.face_normals[fq["nearest_tri"]].reshape(len(st), len(bary), 3)
                    for b_i in range(len(bary)):
                        hm = fd[:, b_i] > 0.0
                        if np.any(hm):
                            for col in range(3):
                                if bary[b_i, col] > 0.02:
                                    _add(rest_tris[st[hm], col], fd[hm, b_i], ffn[hm, b_i])

    slen = np.linalg.norm(sum_vec, axis=1)
    req_vec = np.zeros_like(sum_vec)
    ok = slen > 1e-6
    req_vec[ok] = (np.minimum(max_mag[ok], 2.5) / slen[ok])[:, None] * sum_vec[ok]
    return below, req_vec, bad_v, bad_e, bad_t


def _solve_unconstrained_push(
    init_posed_verts, rest_verts, rest_tris, topo, binding, oracle,
    rest_body_surf, posed_body_surf, seam_pairs, couples=None,
    margin=0.46, max_push=12.0, eps=Metrics.EPS,
    contact_r=Metrics.DEFAULT_CONTACT_R, float_margin=Metrics.DEFAULT_FLOAT_MARGIN,
    poke_max_dist=Metrics.DEFAULT_POKE_MAX_DIST, exclude_overhang=True,
    overhang_dz=Metrics.DEFAULT_OVERHANG_DZ, pose_key="pose@1", max_iters=10,
):
    base_sd = np.asarray(oracle["rest_signed"], dtype=np.float64)
    v_margin = np.clip(np.maximum(0.06, base_sd + 0.12), 0.06, float(margin))
    disp = np.zeros((len(rest_verts), 3), dtype=np.float64)
    active_tris = rest_tris[oracle["tri_ok"]] if len(rest_tris) > 0 else rest_tris
    has_topo = len(rest_body_surf.tri_centers) == len(posed_body_surf.tri_centers)
    rest_bv = rest_body_surf.verts if (exclude_overhang and has_topo) else None
    rest_cv = rest_verts if (exclude_overhang and has_topo) else None
    oh_dz = overhang_dz if (exclude_overhang and has_topo) else None
    charms = binding.get("active_charms") or []
    vert_ok, edge_ok, tri_ok = oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]
    eu, ev = oracle["eu"], oracle["ev"]

    init_dist = Metrics.compute_distortion(rest_verts, init_posed_verts, rest_tris, eu=eu, ev=ev)
    init_crush = int(init_dist["crush"])
    init_folds = int(init_dist["fold_tris"])
    cand_v, cand_e, cand_t = vert_ok.copy(), edge_ok.copy(), tri_ok.copy()
    prev_poke = 0

    for it in range(max(max_iters, 15)):
        curr = init_posed_verts + disp
        blw, req_vec, bad_v, bad_e, bad_t = _collect_vec_deficits(
            curr, rest_tris, posed_body_surf, rest_body_surf, oracle, v_margin,
            exclude_overhang=exclude_overhang, overhang_dz=overhang_dz, eps=eps,
            active_v_mask=cand_v, active_e_mask=cand_e, active_t_mask=cand_t,
        )
        run_poke = (it == 0) or (blw == 0) or (prev_poke > 0)
        if run_poke:
            pk_n, pk_req = _body_poke_tri_deficits(
                posed_body_surf, curr, active_tris, oracle, rest_bv, rest_cv, oh_dz,
                poke_max_dist=poke_max_dist, eps=eps,
            )
            prev_poke = pk_n
            if pk_n > 0:
                pk_idx = np.where(pk_req > 1e-4)[0]
                if len(pk_idx):
                    pq = Metrics.query_signed_distance(curr[pk_idx], posed_body_surf, eps=eps)
                    pdir = posed_body_surf.face_normals[pq["nearest_tri"]]
                    rlen = np.linalg.norm(req_vec[pk_idx], axis=1)
                    need_pk = pk_req[pk_idx] > rlen
                    req_vec[pk_idx[need_pk]] = pk_req[pk_idx[need_pk], None] * pdir[need_pk]
        else:
            pk_n = 0

        if blw == 0 and pk_n == 0:
            break

        if couples is not None:
            ci, co = couples
            up = np.linalg.norm(req_vec[ci], axis=1) > np.linalg.norm(req_vec[co], axis=1) + 1e-4
            if np.any(up):
                req_vec[co[up]] = req_vec[ci[up]]

        req_vec = MorphEngine.sync_seam_push(req_vec.astype(np.float32), topo).astype(np.float64)
        for c_idx in charms:
            if np.all(vert_ok[c_idx]) and np.max(np.abs(req_vec[c_idx])) > 1e-4:
                req_vec[c_idx] = req_vec[c_idx].mean(axis=0)

        new_disp = disp + req_vec
        d_len = np.linalg.norm(new_disp, axis=1)
        over = d_len > max_push
        if np.any(over):
            new_disp[over] *= (max_push / d_len[over])[:, None]
        moved_v = np.linalg.norm(new_disp - disp, axis=1) >= 1e-4
        disp = new_disp
        if not np.any(moved_v):
            break

        cand_v = bad_v | (vert_ok & moved_v)
        cand_e = bad_e | (edge_ok & (moved_v[eu] | moved_v[ev])) if len(eu) > 0 else bad_e
        cand_t = bad_t | (tri_ok & np.any(moved_v[rest_tris], axis=1)) if len(rest_tris) > 0 else bad_t

    final_posed = init_posed_verts + disp
    rem_below, _, _, _, _ = _collect_vec_deficits(
        final_posed, rest_tris, posed_body_surf, rest_body_surf, oracle, v_margin,
        exclude_overhang=exclude_overhang, overhang_dz=overhang_dz, eps=eps,
    )
    rem_poke, _ = _body_poke_tri_deficits(
        posed_body_surf, final_posed, active_tris, oracle, rest_bv, rest_cv, oh_dz,
        poke_max_dist=poke_max_dist, eps=eps,
    )
    sc = Metrics.score_shape_pose(
        rest_verts, final_posed, rest_tris, posed_body_surf, oracle,
        rest_body_surf=rest_body_surf, orig_posed_verts=None, pose_key=pose_key,
        eps=eps, contact_r=contact_r, float_margin=float_margin,
        poke_max_dist=poke_max_dist, seam_pairs=seam_pairs,
        exclude_overhang=exclude_overhang, overhang_dz=overhang_dz,
    )
    mags = np.linalg.norm(disp, axis=1)
    return {
        "score": sc,
        "init_crush": init_crush,
        "init_folds": init_folds,
        "max_push": float(mags.max()) if len(mags) else 0.0,
        "mean_push": float(mags[mags > 1e-4].mean()) if np.any(mags > 1e-4) else 0.0,
        "pushed_verts": int(np.count_nonzero(mags > 1e-4)),
        "rem_below_margin": int(rem_below),
        "rem_poke_margin": int(rem_poke),
    }


def _classify_outcome(res, threshold=4.0):
    sc = res["score"]
    smear_pct = (100.0 * sc.smear / sc.tris_count) if sc.tris_count > 0 else 0.0
    extra_crush = max(0, int(sc.crush) - int(res.get("init_crush", 0)))
    extra_folds = max(0, int(sc.fold_tris) - int(res.get("init_folds", 0)))
    clears_skin = (
        sc.pen_confirmed == 0
        and sc.pen_tris == 0
        and sc.body_poke == 0
    )
    if not clears_skin:
        return "needs-geometry", smear_pct
    if (
        sc.worst_edge_stretch > threshold
        or sc.spike_verts > 0
        or extra_folds > 0
        or extra_crush >= 15
        or smear_pct >= 30.0
    ):
        return "mesh-limited", smear_pct
    return "fixable", smear_pct


def _pick_poses_from_sweep_rec(rec, base_names, all_poses=False):
    if all_poses:
        return None
    sw = rec.get("sweep") or {}
    if not sw:
        return None
    picked = set()
    for bn in base_names:
        info = sw.get(bn)
        if not info:
            continue
        t_vals = info.get("t_values") or []
        if t_vals:
            picked.add(f"{bn}@{float(max(t_vals)):g}")
        ov = (info.get("worst_t") or {}).get("overall")
        if ov is not None:
            picked.add(f"{bn}@{float(ov):g}")
    return picked or None


def run_ceiling(args):
    t_start = time.perf_counter()
    pack = Bench.load_test_pack(args.pack)
    base_defs = Bench._resolve_sweep_bases(args.bases)
    base_names = [b["name"] for b in base_defs]
    _, schedule = Bench.build_sweep_schedule(base_defs, step=args.steps)
    sched_by_pkey = {ent["pose_key"]: ent for ent in schedule}

    sweep_by_key = {}
    sweep_fp = None
    if args.sweep_run:
        sw_data = Report.load_run_json(Bench._resolve_run_file(args.sweep_run))
        sweep_fp = sw_data.get("fingerprint")
        for r in sw_data.get("records", []):
            if "key" in r:
                sweep_by_key[r["key"]] = r

    osp_items = Bench._collect_scan_osp_items(pack, target=args.target, only_ssets=args.only_sliderset)
    if not osp_items:
        raise ValueError("No matching converted .osp files found to probe.")

    print("[*] Loading reference body & engine...", flush=True)
    ref_lib = MorphEngine.ReferenceSliderLibrary(
        Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME,
    )
    engine = MorphEngine.MorphConformEngine(
        ref_lib, margin=args.margin, single_margin=Config.SINGLE_SLIDER_MARGIN,
        normal_threshold=Config.NORMAL_ALIGNMENT_THRESHOLD,
    )
    zap_choices = Bench.load_zap_choices()
    zaps_mode = getattr(args, "zaps", "active") or "active"
    scoring_cfg = pack.get("scoring", {})
    contact_r = float(scoring_cfg.get("contact_r", Metrics.DEFAULT_CONTACT_R))
    eps = float(scoring_cfg.get("eps", Metrics.DEFAULT_VISIBILITY_EPS))
    eps_rest = float(scoring_cfg.get("eps_rest", Metrics.DEFAULT_EPS_REST))
    float_margin = float(scoring_cfg.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN))
    exclude_overhang = bool(scoring_cfg.get("exclude_overhang", True))
    overhang_dz = float(scoring_cfg.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ))
    ignore_patterns = pack.get("ignore_shape_patterns", Bench.DEFAULT_IGNORE_SHAPE_PATTERNS)
    shape_needles = [s.strip().lower() for s in (args.only_shape or ()) if s and s.strip()]

    all_needed_sliders = set()
    wkey_of_pose, posed_body_verts_by_wkey, posed_body_norms_by_wkey = {}, {}, {}
    for ent in schedule:
        w = ent["weights"]
        all_needed_sliders.update(w)
        wk = tuple((k, round(float(v), 6)) for k, v in sorted(w.items()))
        wkey_of_pose[ent["pose_key"]] = wk
        if wk not in posed_body_verts_by_wkey:
            pb = (
                ref_lib.base_verts + MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, w, ref_lib.base_verts)
                if w else ref_lib.base_verts
            )
            posed_body_verts_by_wkey[wk] = pb
            posed_body_norms_by_wkey[wk] = (
                MorphEngine.compute_mesh_normals(pb, ref_lib.base_tri_arr) if w else ref_lib.base_normals
            )

    body_surf_cache = {}

    def _get_body_surfs(b_tris, z_key, pkeys):
        rk = ("rest", z_key)
        if rk not in body_surf_cache:
            body_surf_cache[rk] = Metrics.prepare_body_surface(ref_lib.base_verts, b_tris, ref_lib.base_normals)
        pmap = {}
        for pk in pkeys:
            wk = wkey_of_pose[pk]
            sk = ("surf", wk, z_key)
            if sk not in body_surf_cache:
                body_surf_cache[sk] = Metrics.prepare_body_surface(posed_body_verts_by_wkey[wk], b_tris)
            pmap[pk] = body_surf_cache[sk]
        return body_surf_cache[rk], pmap

    nif_cache, osd_cache, group_cache = {}, {}, {}
    shape_entries, shape_hashes, input_osps = [], {}, []

    print(
        f"[+] Probing feasibility ceiling (bases={base_names}, threshold={args.threshold:g}, "
        f"margin={args.margin:g}, max_push={args.max_push:g})...",
        flush=True,
    )

    for item in osp_items:
        conv_osp = item["conv_osp"]
        if not os.path.isfile(conv_osp):
            continue
        mod_name, rel_osp = item["mod_name"], item["rel_osp"]
        input_osps.append(f"{mod_name}/{rel_osp}")
        conv_sd = item["conv_shapedata"]
        want_ssets = item["slidersets"]

        for sset in parse_xml_safe(conv_osp).getroot().findall("SliderSet"):
            sset_name = sset.get("name", "?")
            if want_ssets is not None and sset_name not in want_ssets:
                continue
            df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
            if not df or not sf:
                continue
            nif_path = os.path.join(conv_sd, df, sf)
            if not os.path.isfile(nif_path):
                continue
            nif_key = Converter.norm_path_key(nif_path)
            if nif_key not in nif_cache:
                nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
            shape_map = nif_cache[nif_key]

            zapped_ref, cloth_zaps = Bench._resolve_sset_zaps(sset, conv_sd, zap_choices, ref_lib, nif_cache, osd_cache)
            if zapped_ref is not None and zaps_mode != "all":
                cand_bt = ref_lib.base_tri_arr[~np.any(zapped_ref[ref_lib.base_tri_arr], axis=1)]
                if len(cand_bt) > 0:
                    active_btris, z_key = cand_bt, tuple(np.where(zapped_ref)[0].tolist())
                else:
                    active_btris, z_key = ref_lib.base_tri_arr, ()
            else:
                active_btris, z_key = ref_lib.base_tri_arr, ()

            sset_cloth_map = Bench._sset_cloth_verts_map(sset, shape_map, ref_lib, ignore_patterns)
            for sh in sset.findall("Shape"):
                t_name, s_name = sh.get("target"), sh.text
                if Bench.is_ignored_helper_shape(s_name, t_name, ignore_patterns):
                    continue
                if shape_needles and not any(nd in (s_name or "").lower() for nd in shape_needles):
                    continue
                shape = shape_map.get(s_name)
                if shape is None:
                    continue
                verts, normals, tris, applied_xf = MorphEngine.extract_shape_data(shape, ref_tree=ref_lib.base_tree)
                if len(verts) == 0 or len(tris) == 0:
                    continue
                if Config.is_body_part_name(t_name, s_name) or MorphEngine.is_reference_body_shape(verts, ref_lib.base_tree):
                    continue
                if len(verts) == len(ref_lib.base_verts) and np.max(np.linalg.norm(verts - ref_lib.base_verts, axis=1)) < 0.1:
                    continue

                z_mask = cloth_zaps.get(t_name)
                z_frac = (float(np.count_nonzero(z_mask)) / max(len(verts), 1)) if z_mask is not None else 0.0
                zap_state = "zapped" if z_frac >= 0.98 else ("partial" if z_mask is not None else "active")
                if zaps_mode == "active" and zap_state == "zapped":
                    continue
                if zaps_mode == "zapped" and zap_state != "zapped":
                    continue

                base_key = Report.make_finding_id(mod_name, rel_osp, sset_name, s_name)
                mesh_hash = Report.hash_mesh_bytes(verts.astype(np.float32).tobytes(), tris.astype(np.int32).tobytes())
                shape_hashes[base_key] = mesh_hash

                conv_deltas = Bench._read_osp_shape_deltas(
                    sset, conv_sd, df, t_name, len(verts), applied_xf, all_needed_sliders, osd_cache
                )
                delta_hash = Bench._hash_deltas(conv_deltas)

                want_pkeys = None
                if base_key in sweep_by_key:
                    want_pkeys = _pick_poses_from_sweep_rec(sweep_by_key[base_key], base_names, all_poses=args.all_poses)
                pose_list = [ent["pose_key"] for ent in schedule if (want_pkeys is None or ent["pose_key"] in want_pkeys)]
                if not pose_list:
                    pose_list = [ent["pose_key"] for ent in schedule]

                g_key = (mesh_hash, delta_hash, z_key, zap_state, tuple(pose_list))
                if g_key not in group_cache:
                    t_grp = time.perf_counter()
                    eval_verts, eval_normals, eval_tris = verts, normals, tris
                    if zaps_mode == "active" and zap_state == "partial":
                        surv_tris = tris[~np.any(z_mask[tris], axis=1)]
                        if len(surv_tris) == 0:
                            continue
                        keep_v = ~z_mask
                        remap = np.full(len(verts), -1, dtype=np.int32)
                        remap[keep_v] = np.arange(int(np.count_nonzero(keep_v)), dtype=np.int32)
                        eval_verts, eval_normals, eval_tris = verts[keep_v], normals[keep_v], remap[surv_tris]
                        conv_deltas_eval = {k: v[keep_v] for k, v in conv_deltas.items()}
                    else:
                        conv_deltas_eval = conv_deltas

                    rest_surf, p_surfs = _get_body_surfs(active_btris, z_key, pose_list)
                    other_v = Bench._other_cloth_verts(sset_cloth_map, s_name)
                    oracle = Metrics.build_rest_oracle(eval_verts, eval_tris, rest_surf, eps_rest=eps_rest, outer_cloth_verts=other_v)
                    if not np.any(oracle["vert_ok"]):
                        continue
                    seam_pairs = Metrics._coincident_seam_pairs(eval_verts)
                    topo = MorphEngine.build_mesh_topology(eval_verts, eval_normals, eval_tris)
                    binding = engine.compute_armor_binding(eval_verts, eval_normals, eval_tris, topo=topo)
                    engine._ensure_active_charms(topo, binding)
                    couples = engine._get_tube_couples(eval_verts, topo, binding, armor_normals=eval_normals)

                    pose_results = []
                    for pk in pose_list:
                        ent = sched_by_pkey[pk]
                        pw = ent["weights"]
                        p_conv = eval_verts + MorphEngine.stack_weighted_deltas(conv_deltas_eval, pw, eval_verts)
                        res_c = _solve_unconstrained_push(
                            p_conv, eval_verts, eval_tris, topo, binding, oracle,
                            rest_surf, p_surfs[pk], seam_pairs, couples=couples,
                            margin=args.margin, max_push=args.max_push, eps=eps,
                            contact_r=contact_r, float_margin=float_margin,
                            exclude_overhang=exclude_overhang, overhang_dz=overhang_dz, pose_key=pk,
                        )
                        lbl_c, smr_c = _classify_outcome(res_c, threshold=args.threshold)
                        chosen, chosen_lbl, chosen_smr, via = res_c, lbl_c, smr_c, "conv"

                        if lbl_c != "fixable":
                            wk = wkey_of_pose[pk]
                            b_delta = posed_body_verts_by_wkey[wk] - ref_lib.base_verts
                            b_norms = posed_body_norms_by_wkey[wk]
                            t_delta = engine._transport_binding_delta(binding, b_delta, b_norms)
                            if couples is not None:
                                c_in, c_out = couples
                                inner_bad = binding["max_dot"][c_in] <= 0.10
                                if np.any(inner_bad):
                                    t_delta[c_in[inner_bad]] = t_delta[c_out[inner_bad]]
                            for z_idx, alpha, seed_mask in binding["extremity_zones"]:
                                rim_mean = np.mean(b_delta[seed_mask], axis=0)
                                t_delta[z_idx] = (1.0 - alpha[:, None]) * t_delta[z_idx] + alpha[:, None] * rim_mean
                            t_delta = engine.solve_cleavage_bridge(
                                eval_verts, t_delta, topo, binding=binding, apply_anchors=True,
                                slider_name=None, clamp_midline=True, bridge_cleavage=True,
                            )
                            t_delta = MorphEngine.sync_seam_deltas(t_delta, topo)
                            res_t = _solve_unconstrained_push(
                                eval_verts + t_delta, eval_verts, eval_tris, topo, binding, oracle,
                                rest_surf, p_surfs[pk], seam_pairs, couples=couples,
                                margin=args.margin, max_push=args.max_push, eps=eps,
                                contact_r=contact_r, float_margin=float_margin,
                                exclude_overhang=exclude_overhang, overhang_dz=overhang_dz, pose_key=pk,
                            )
                            lbl_t, smr_t = _classify_outcome(res_t, threshold=args.threshold)
                            sc_c, sc_t = res_c["score"], res_t["score"]
                            key_c = (LABEL_RANK[lbl_c], res_c["rem_below_margin"] + res_c["rem_poke_margin"], sc_c.fold_tris, sc_c.worst_edge_stretch, sc_c.crush)
                            key_t = (LABEL_RANK[lbl_t], res_t["rem_below_margin"] + res_t["rem_poke_margin"], sc_t.fold_tris, sc_t.worst_edge_stretch, sc_t.crush)
                            if key_t < key_c:
                                chosen, chosen_lbl, chosen_smr, via = res_t, lbl_t, smr_t, "transport"

                        sc = chosen["score"]
                        pose_results.append({
                            "pose_key": pk, "base": ent["base"], "t": ent["t"],
                            "label": chosen_lbl, "conv_label": lbl_c, "via": via,
                            "max_push": round(chosen["max_push"], 3), "mean_push": round(chosen["mean_push"], 3),
                            "pushed_verts": chosen["pushed_verts"],
                            "rem_below_margin": chosen["rem_below_margin"], "rem_poke_margin": chosen["rem_poke_margin"],
                            "pen_confirmed": int(sc.pen_confirmed), "pen_tris": int(sc.pen_tris),
                            "pen_max": round(float(sc.pen_max), 4), "body_poke": int(sc.body_poke),
                            "spike_verts": int(sc.spike_verts), "fold_tris": int(sc.fold_tris),
                            "crush": int(sc.crush), "smear_pct": round(float(chosen_smr), 2),
                            "worst_edge_stretch": round(float(sc.worst_edge_stretch), 2), "float_n": int(sc.float_n),
                        })

                    worst_pr = max(
                        pose_results,
                        key=lambda x: (
                            LABEL_RANK[x["label"]],
                            x["rem_below_margin"] + x["rem_poke_margin"],
                            x["pen_confirmed"] + x["pen_tris"] + x["body_poke"],
                            x["fold_tris"], x["worst_edge_stretch"], x["max_push"],
                        ),
                    )
                    group_cache[g_key] = {"label": worst_pr["label"], "worst": worst_pr, "per_pose": pose_results}
                    print(
                        f"  [{len(group_cache)}] {sset_name} / {s_name}: {worst_pr['label']} "
                        f"({len(pose_list)}p, via={worst_pr['via']}, push={worst_pr['max_push']:.2f}, "
                        f"wEdg={worst_pr['worst_edge_stretch']:.1f}, fld={worst_pr['fold_tris']}, "
                        f"blw={worst_pr['rem_below_margin'] + worst_pr['rem_poke_margin']}) "
                        f"[{time.perf_counter() - t_grp:.1f}s]",
                        flush=True,
                    )

                grp_res = group_cache[g_key]
                shape_entries.append({
                    "key": base_key, "mod": mod_name, "osp": rel_osp.replace("\\", "/"),
                    "sliderset": sset_name, "shape": s_name, "mesh_hash": mesh_hash,
                    "delta_hash": delta_hash, "zap_state": zap_state,
                    "label": grp_res["label"], "worst": grp_res["worst"], "per_pose": grp_res["per_pose"],
                })

    if not shape_entries:
        raise RuntimeError("No active armor shapes evaluated.")

    dt = time.perf_counter() - t_start
    fp = Report.build_fingerprint(
        input_osps=input_osps, shape_hashes=shape_hashes, judge_version=Metrics.JUDGE_VERSION,
        check_mode=f"ceiling:{args.threshold:g}:{args.margin:g}:{zaps_mode}",
        resolved_presets=[{"name": ent["pose_key"], "weights": ent["weights"], "targets": [], "min_weight": 0.0} for ent in schedule],
    )

    grouped = Report.group_identical_records(shape_entries)
    counts = {"fixable": 0, "mesh-limited": 0, "needs-geometry": 0}
    for rep, _ in grouped:
        counts[rep["label"]] += 1

    via_transport = sum(1 for rep, _ in grouped if rep["worst"]["via"] == "transport" and rep["label"] == "fixable")
    lines = [
        f"# WS3 Feasibility Ceiling (threshold={args.threshold:g}, margin={args.margin:g}, max_push={args.max_push:g}) | Runtime: {dt:.1f}s",
        f"Fingerprint: {fp['summary']}",
        f"Sweep ref: {args.sweep_run or 'none (full schedule)'} | Bases: {', '.join(base_names)}",
        f"Grouped shapes: {len(grouped)} (raw {len(shape_entries)}) -> fixable: {counts['fixable']} (via_transport: {via_transport}) | mesh-limited: {counts['mesh-limited']} | needs-geometry: {counts['needs-geometry']}",
        "",
        f"{'Outfit / Shape [WorstPose]':<42} {'Label':<14} {'Via':<9} {'Push':>5} {'wEdg':>5} {'Fld':>4} {'Crsh':>4} {'Conf':>5} {'Poke':>5} {'BlwM':>5}",
        "-" * 107,
    ]

    ordered = sorted(
        grouped,
        key=lambda item: (
            -LABEL_RANK[item[0]["label"]],
            -item[0]["worst"]["rem_below_margin"] - item[0]["worst"]["rem_poke_margin"],
            -item[0]["worst"]["worst_edge_stretch"],
            -item[0]["worst"]["fold_tris"],
            -item[0]["worst"]["max_push"],
            item[0]["key"],
        ),
    )

    non_fix = [(r, al) for r, al in ordered if r["label"] != "fixable"]
    fix_list = [(r, al) for r, al in ordered if r["label"] == "fixable"]
    to_print = non_fix + fix_list[:max(0, 15 - len(non_fix))]
    if not to_print:
        to_print = ordered[:15]

    for rep, aliases in to_print:
        w = rep["worst"]
        lbl = Report._short_label(dict(rep, pose_key=w["pose_key"]), extra_count=len(aliases) - 1)
        if len(lbl) > 41:
            lbl = lbl[:38] + "..."
        lines.append(
            f"{lbl:<42} {rep['label']:<14} {w['via']:<9} {w['max_push']:>5.2f} {w['worst_edge_stretch']:>5.1f} "
            f"{w['fold_tris']:>4} {w['crush']:>4} {w['pen_confirmed']:>5} {w['body_poke']:>5} "
            f"{w['rem_below_margin'] + w['rem_poke_margin']:>5}"
        )

    if len(fix_list) > max(0, 15 - len(non_fix)):
        lines.append(f"... +{len(fix_list) - max(0, 15 - len(non_fix))} more fixable shape(s) in ceiling_latest.json")

    report_txt = "\n".join(lines)
    os.makedirs(Bench.BENCH_DIR, exist_ok=True)
    with open(CEILING_TXT_PATH, "w", encoding="utf-8") as f:
        f.write(report_txt + "\n")

    payload = {
        "fingerprint": fp,
        "params": {
            "sweep_run": args.sweep_run, "bases": base_names, "steps": float(args.steps),
            "threshold": float(args.threshold), "margin": float(args.margin),
            "max_push": float(args.max_push), "zaps": zaps_mode, "runtime_s": round(dt, 2),
        },
        "counts": counts,
        "labels_by_key": {e["key"]: e["label"] for e in shape_entries},
        "shapes": sorted(shape_entries, key=lambda e: e["key"]),
    }
    tmp_json = CEILING_JSON_PATH + ".tmp"
    with open(tmp_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    os.replace(tmp_json, CEILING_JSON_PATH)

    if not args.no_log and not args.only_sliderset and not args.only_shape:
        exp_id = f"ws3_ceiling_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        Report.append_experiment(
            EXPERIMENTS_LOG_PATH,
            exp_id=exp_id,
            hypothesis="Posed hit_fn vector push + tube coupling + <=4 poses/shape completes WS3 ceiling in ~1-2 min without inward-normal artifacts.",
            change="tools/ceiling.py",
            fp_before=sweep_fp or fp,
            fp_after=fp,
            compare_summary={
                "grouped_shapes": len(grouped), "fixable": counts["fixable"],
                "via_transport": via_transport, "mesh_limited": counts["mesh-limited"],
                "needs_geometry": counts["needs-geometry"], "runtime_s": round(dt, 2),
            },
            verdict="observed", author="agent", task="WS3",
            notes=f"sweep_run={args.sweep_run or 'none'}, threshold={args.threshold:g}, margin={args.margin:g}",
        )

    print("\n" + report_txt, flush=True)
    print(f"\n[✓] Saved ceiling report -> {CEILING_TXT_PATH}")
    print(f"[✓] Saved ceiling JSON   -> {CEILING_JSON_PATH}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="WS3 Feasibility Ceiling Probe")
    p.add_argument("--sweep-run", default="", help="WS2 sweep run ID, 'latest', or scorecard.json path")
    p.add_argument("--target", default="", help="Converted mod folder to probe")
    p.add_argument("--pack", default=Bench.TEST_PACK_PATH, help="Path to test_pack.json")
    p.add_argument("--threshold", type=float, default=4.0)
    p.add_argument("--margin", type=float, default=float(Config.PENETRATION_MARGIN))
    p.add_argument("--max-push", type=float, default=12.0)
    p.add_argument("--bases", default=",".join(DEFAULT_BASES))
    p.add_argument("--steps", type=float, default=0.1)
    p.add_argument("--all-poses", action="store_true")
    p.add_argument("--zaps", choices=("active", "all", "zapped"), default="active")
    p.add_argument("--only-sliderset", action="append", default=[])
    p.add_argument("--only-shape", action="append", default=[])
    p.add_argument("--no-log", action="store_true")
    return p


def main(argv=None):
    return run_ceiling(build_parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
