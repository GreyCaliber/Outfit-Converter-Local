r"""
Diagnostic probe for WS4 H12: Steel Pauldron / Breastplate (Bouncy) Pass C v437 & central tie spikes.
Run: py -3 tools\probe_h12.py
"""
import os
import sys
import tempfile
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (REPO_ROOT, os.path.join(REPO_ROOT, "bench"), SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import Bench
import Config
import Converter
import Metrics
import MorphEngine
from MorphEngine import (
    MorphConformEngine,
    compute_mesh_normals,
    kdtree_query,
    normalize_rows,
    stack_weighted_deltas,
)


def fmt_vec(v):
    return f"({v[0]:+.2f},{v[1]:+.2f},{v[2]:+.2f})"


def trace_pushout_detailed(
    engine, armor_verts, armor_normals, armor_tris, topo,
    binding, body_surf, morphed_armor, watch_verts,
    max_push=12.0, max_step=4.0, num_iters=4, full_edge_sampling=True,
    allow_cleav_rescue=True, smooth_outliers=False,
):
    """Exact mirror of MorphConformEngine._compute_pushout_vector logging Pass A/B/T/C/D on watch_verts."""
    (
        morphed_body, morphed_body_normals, body_local_disp,
        _, _, _, _, _, _, _, swell_tree, wall_entry,
    ) = body_surf
    _, _, _, tri_v0, tri_v1, tri_v2, tri_centers, tri_face_norms, tri_disp, tri_tree, _, _ = body_surf

    engine._ensure_active_charms(topo, binding)
    total_push = np.zeros_like(armor_verts)
    can_push = binding["can_push"]
    if not np.any(can_push):
        return total_push, 0

    bound_base_pt, valid_tris = binding["bound_base_pt"], binding["valid_tris"]
    armor_zones = binding["armor_zone"]
    req_clear = (binding["target_clearance"] if full_edge_sampling else binding["single_clearance"]).copy()
    if full_edge_sampling:
        in_cleavage = (np.abs(bound_base_pt[:, 0]) < 2.2) & (bound_base_pt[:, 2] >= engine.ref.chest_z_min - 2.0) & (bound_base_pt[:, 2] <= engine.ref.chest_z_max)
        req_clear[in_cleavage] = np.minimum(req_clear[in_cleavage], 0.08)

    bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body[binding["tri_vert_idx"]])
    bound_norms = normalize_rows(np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body_normals[binding["tri_vert_idx"]]))
    rest_bound_norms = binding["bound_rest_norm"]
    norm_inverted = (
        (np.einsum("ij,ij->i", bound_norms, rest_bound_norms) < 0.20)
        | (((rest_bound_norms @ engine.ref.fwd_dir) > 0.20) & ((bound_norms @ engine.ref.fwd_dir) < -0.20))
    )
    if np.any(norm_inverted):
        bound_norms[norm_inverted] = rest_bound_norms[norm_inverted]

    bound_disp = np.linalg.norm(bound_pts - bound_base_pt, axis=1)
    local_disp = np.maximum(bound_disp, np.einsum("nk,nk->n", binding["weights"], body_local_disp[binding["indices"]]))
    swelling_large = local_disp >= 2.2
    disp_thresh = 0.02 if full_edge_sampling else 0.10
    active_region = (local_disp > disp_thresh) | (np.linalg.norm(morphed_armor - armor_verts, axis=1) > disp_thresh)
    if full_edge_sampling:
        v_can_push = can_push.copy()
        near_swollen = np.zeros(len(armor_verts), dtype=bool)
        cand_static = can_push & (~active_region)
        if swell_tree is not None and np.any(cand_static):
            cs_idx = np.where(cand_static)[0]
            sd, _ = kdtree_query(swell_tree, morphed_armor[cs_idx], k=1)
            near_swollen[cs_idx[sd < 6.0]] = True
        v_can_push &= (active_region | near_swollen)
    else:
        non_swell_ok = (binding["max_dot"] > 0.15) & (binding["base_dist"] < 2.5)
        swell_reach_ok = (binding["base_dist"] < 3.5) | (local_disp > binding["base_dist"] - 0.25)
        v_can_push = can_push & ((swelling_large & swell_reach_ok) | non_swell_ok) & active_region

    knot_mask = engine._get_cleav_knot_mask(armor_verts, topo)
    if knot_mask is not None and np.any(knot_mask):
        v_can_push &= (~knot_mask)
        if full_edge_sampling:
            req_clear[knot_mask] = np.maximum(req_clear[knot_mask], 0.45)
    ribbon_mask = engine._get_cleav_ribbon_mask(armor_verts, topo)
    if ribbon_mask is not None and np.any(ribbon_mask):
        v_can_push &= (~ribbon_mask)

    p_idx = np.where(v_can_push)[0]
    v_max_euclid = np.where(swelling_large, np.minimum(18.0, local_disp + 2.5), 2.5).astype(np.float32)
    v_inward_cos = np.where(swelling_large, 0.45, 0.65).astype(np.float32)
    on_back = armor_verts[:, 1] < 0.0
    v_min_bdot = np.where(swelling_large, np.where(on_back, 0.05, -0.05), 0.20).astype(np.float32) if full_edge_sampling else np.full(len(armor_verts), 0.20, dtype=np.float32)
    if not full_edge_sampling:
        v_max_euclid = np.minimum(v_max_euclid, 3.2)

    min_dot = 0.30 if full_edge_sampling else 0.35
    swell_tris = np.zeros((0, 3), dtype=np.int32)
    swell_tri_orig_idx = np.zeros(0, dtype=np.int32)
    swell_max_e = np.zeros(0, dtype=np.float32)
    swell_min_bn_dot = np.zeros(0, dtype=np.float32)
    coarse_swell_mask = np.zeros(0, dtype=bool)
    if full_edge_sampling and len(valid_tris) > 0:
        valid_mask_all = np.all(v_can_push[valid_tris], axis=1)
        active_tris = valid_tris[valid_mask_all]
        if len(active_tris) > 0:
            e01 = np.linalg.norm(armor_verts[active_tris[:, 1]] - armor_verts[active_tris[:, 0]], axis=1)
            e12 = np.linalg.norm(armor_verts[active_tris[:, 2]] - armor_verts[active_tris[:, 1]], axis=1)
            e20 = np.linalg.norm(armor_verts[active_tris[:, 0]] - armor_verts[active_tris[:, 2]], axis=1)
            max_e = np.maximum(e01, np.maximum(e12, e20))
            bn0 = bound_norms[active_tris[:, 0]]
            bn1 = bound_norms[active_tris[:, 1]]
            bn2 = bound_norms[active_tris[:, 2]]
            t_bn = normalize_rows(bn0 + bn1 + bn2)
            min_bn_dot = np.minimum(
                np.einsum("ij,ij->i", bn0, t_bn),
                np.minimum(np.einsum("ij,ij->i", bn1, t_bn), np.einsum("ij,ij->i", bn2, t_bn)),
            )
            non_chord = (max_e <= 3.0) | ((max_e <= 7.0) & (min_bn_dot >= 0.45)) | ((max_e <= 8.5) & (min_bn_dot >= 0.55))
            sel = non_chord & np.any(swelling_large[active_tris], axis=1)
            swell_tris = active_tris[sel]
            swell_max_e = max_e[sel]
            swell_min_bn_dot = min_bn_dot[sel]
            coarse_swell_mask = max_e[sel] > 3.0

    in_cleav_box = (
        (np.abs(bound_base_pt[:, 0]) < 3.5)
        & (bound_base_pt[:, 2] >= engine.ref.chest_z_min - 2.0)
        & (bound_base_pt[:, 2] <= engine.ref.chest_z_max + 2.0)
        & (bound_base_pt[:, 1] >= 1.5)
    )
    follow_couples = engine._get_tube_couples(armor_verts, topo, binding, armor_normals=armor_normals)
    tube_couples = None
    if follow_couples is not None:
        keep_f = active_region[follow_couples[0]] | active_region[follow_couples[1]]
        if knot_mask is not None:
            keep_f &= (~knot_mask[follow_couples[0]]) & (~knot_mask[follow_couples[1]])
        follow_couples = (follow_couples[0][keep_f], follow_couples[1][keep_f]) if np.any(keep_f) else None
        if follow_couples is not None:
            keep_t = ~in_cleav_box[follow_couples[0]]
            tube_couples = (follow_couples[0][keep_t], follow_couples[1][keep_t]) if np.any(keep_t) else None

    watch_set = set(int(v) for v in watch_verts)
    for wv in sorted(watch_set):
        az = int(armor_zones[wv])
        is_k = bool(knot_mask[wv]) if knot_mask is not None else False
        is_r = bool(ribbon_mask[wv]) if ribbon_mask is not None else False
        print(
            f"  [watch v{wv}] rest={fmt_vec(armor_verts[wv])} morph0={fmt_vec(morphed_armor[wv])} "
            f"can_push={bool(v_can_push[wv])} zone={az} bdist={binding['base_dist'][wv]:.2f} "
            f"bsgn={binding['base_signed'][wv]:.2f} mdot={binding['max_dot'][wv]:.2f} "
            f"ldisp={local_disp[wv]:.2f} sw={bool(swelling_large[wv])} req={req_clear[wv]:.2f} "
            f"knot={is_k} rib={is_r} bnorm={fmt_vec(bound_norms[wv])}"
        )

    adjusted_mask = np.zeros(len(armor_verts), dtype=bool)
    curr_armor = morphed_armor.copy()
    for it in range(num_iters):
        iter_push = np.zeros_like(armor_verts)
        pa_v = np.zeros_like(armor_verts)
        pb_v = np.zeros_like(armor_verts)
        pt_v = np.zeros_like(armor_verts)
        pc_v = np.zeros_like(armor_verts)
        pd_v = np.zeros_like(armor_verts)

        is_final = (it == num_iters - 1) and (num_iters > 1)
        step_cap = 0.35 if is_final else max_step
        iter_min_dot = 0.38 if is_final else min_dot
        iter_icos = np.maximum(v_inward_cos, 0.62) if is_final else v_inward_cos

        # Pass A
        bound_signed = np.einsum("ij,ij->i", curr_armor - bound_pts, bound_norms)
        fwd_signed = np.einsum("ij,j->i", curr_armor - bound_pts, engine.ref.fwd_dir)
        no_cleav_cross = ~(
            in_cleav_box
            & (
                ((bound_base_pt[:, 0] > 0.3) & (bound_norms[:, 0] < -0.35))
                | ((bound_base_pt[:, 0] < -0.3) & (bound_norms[:, 0] > 0.35))
            )
        )
        cleav_guard = ((~in_cleav_box) | (fwd_signed <= 0.05)) & no_cleav_cross
        buried = v_can_push & (local_disp > 0.05) & (bound_signed < req_clear) & cleav_guard
        if np.any(buried):
            idx = np.where(buried)[0]
            step = np.clip(req_clear[idx] - bound_signed[idx], 0.0, step_cap if is_final else max_push)[:, None] * bound_norms[idx]
            pa_v[idx] = step
            iter_push[idx] += step
            curr_armor[idx] += step
            adjusted_mask[idx] = True

        # Pass B
        if len(p_idx) > 0:
            curr_norms = compute_mesh_normals(curr_armor, armor_tris) if len(armor_tris) > 0 else armor_normals
            pen_mask, pen_depth, hit_norms = engine._query_surface_penetration(
                curr_armor[p_idx], curr_norms[p_idx], bound_base_pt[p_idx], bound_norms[p_idx],
                req_clear[p_idx], v_max_euclid[p_idx], iter_icos[p_idx], body_surf,
                query_zones=armor_zones[p_idx], min_dot=iter_min_dot, min_bound_dot=v_min_bdot[p_idx], k_col=(12 if full_edge_sampling else 6),
            )
            if np.any(pen_mask):
                adj_idx = p_idx[pen_mask]
                step = np.clip(pen_depth[pen_mask], 0.0, step_cap)[:, None] * hit_norms[pen_mask]
                pb_v[adj_idx] = step
                iter_push[adj_idx] += step
                curr_armor[adj_idx] += step
                adjusted_mask[adj_idx] = True

        # Knot
        if knot_mask is not None and np.any(knot_mask):
            k_idx = np.where(knot_mask)[0]
            k_fwd = np.broadcast_to(engine.ref.fwd_dir, (len(k_idx), 3)).astype(np.float32)
            k_req = np.full(len(k_idx), 0.40 if full_edge_sampling else 0.16, dtype=np.float32)
            k_euclid = np.maximum(v_max_euclid[k_idx], 4.5)
            k_fwd_done = float(np.mean((total_push[k_idx] + iter_push[k_idx]) @ engine.ref.fwd_dir))
            k_room = max(0.0, MorphEngine.KNOT_MAX_FORWARD - k_fwd_done)
            k_pen, k_depth, _ = engine._query_surface_penetration(
                curr_armor[k_idx], k_fwd, bound_base_pt[k_idx], k_fwd,
                k_req, k_euclid, iter_icos[k_idx], body_surf,
                query_zones=armor_zones[k_idx], min_dot=0.02, min_bound_dot=-0.15, k_col=8, allow_cleav_pinch=True,
            )
            if np.any(k_pen):
                k_step = min(step_cap, k_room, float(np.max(k_depth[k_pen])))
                if k_step > 1e-4:
                    step_v = k_step * engine.ref.fwd_dir
                    pb_v[k_idx] += step_v[None, :]
                    iter_push[k_idx] += step_v[None, :]
                    curr_armor[k_idx] += step_v[None, :]
                    adjusted_mask[k_idx] = True

        # Pass T
        if tube_couples is not None:
            c_in, c_out = tube_couples
            in_pen, in_depth, in_hnorms = engine._query_surface_penetration(
                curr_armor[c_in], bound_norms[c_in], bound_base_pt[c_in], bound_norms[c_in],
                np.full(len(c_in), 0.03, dtype=np.float32),
                v_max_euclid[c_in], iter_icos[c_in], body_surf,
                query_zones=armor_zones[c_in], min_dot=0.10, min_bound_dot=-0.10, k_col=4,
            )
            if np.any(in_pen):
                hit_in = c_in[in_pen]
                hit_out = c_out[in_pen]
                need_step = np.clip(in_depth[in_pen], 0.0, step_cap)[:, None] * in_hnorms[in_pen]
                pt_v[hit_in] += need_step
                iter_push[hit_in] += need_step
                curr_armor[hit_in] += need_step
                adjusted_mask[hit_in] = True
                out_cur_proj = np.einsum("ij,ij->i", iter_push[hit_out], in_hnorms[in_pen])
                add_out = np.maximum(0.0, np.clip(in_depth[in_pen], 0.0, step_cap) - out_cur_proj)[:, None] * in_hnorms[in_pen]
                if np.any(add_out):
                    pt_v[hit_out] += add_out
                    iter_push[hit_out] += add_out
                    curr_armor[hit_out] += add_out
                    adjusted_mask[hit_out] = True

        # Pass C
        pass_c_details = {}
        if full_edge_sampling and len(swell_tris) > 0:
            v0, v1, v2 = curr_armor[swell_tris[:, 0]], curr_armor[swell_tris[:, 1]], curr_armor[swell_tris[:, 2]]
            b0, b1, b2 = bound_base_pt[swell_tris[:, 0]], bound_base_pt[swell_tris[:, 1]], bound_base_pt[swell_tris[:, 2]]
            face_norms = normalize_rows(np.cross(v1 - v0, v2 - v0))
            tri_bn = normalize_rows(bound_norms[swell_tris[:, 0]] + bound_norms[swell_tris[:, 1]] + bound_norms[swell_tris[:, 2]])
            T = len(swell_tris)
            c_v, c_b = (v0 + v1 + v2) / 3.0, (b0 + b1 + b2) / 3.0
            sample_pts = np.vstack([c_v, 0.5 * (v0 + v1), 0.5 * (v1 + v2), 0.5 * (v2 + v0), 0.5 * (v0 + c_v), 0.5 * (v1 + c_v), 0.5 * (v2 + c_v)])
            sample_base = np.vstack([c_b, 0.5 * (b0 + b1), 0.5 * (b1 + b2), 0.5 * (b2 + b0), 0.5 * (b0 + c_b), 0.5 * (b1 + c_b), 0.5 * (b2 + c_b)])
            tri_req_clear = np.minimum(np.min(req_clear[swell_tris], axis=1), 0.44).astype(np.float32)
            tri_euclid = np.max(v_max_euclid[swell_tris], axis=1)
            tri_icos = np.max(iter_icos[swell_tris], axis=1)
            tri_zones = armor_zones[swell_tris[:, 0]]
            tri_bdot = np.min(v_min_bdot[swell_tris], axis=1)
            pass_min_dot = max(iter_min_dot, 0.35)

            s_pen, s_depth, s_hit_norms = engine._query_surface_penetration(
                sample_pts, np.tile(face_norms, (7, 1)), sample_base, np.tile(tri_bn, (7, 1)),
                np.tile(tri_req_clear, 7), np.tile(tri_euclid, 7),
                np.tile(tri_icos, 7), body_surf,
                query_zones=np.tile(tri_zones, 7),
                min_dot=pass_min_dot,
                min_bound_dot=np.tile(tri_bdot, 7), k_col=4,
            )

            c_pen = np.zeros(0, dtype=bool)
            c_tris = np.zeros((0, 3), dtype=np.int32)
            c_pts = np.zeros((0, 3), dtype=np.float32)
            c_depth = np.zeros(0, dtype=np.float32)
            c_hit_norms = np.zeros((0, 3), dtype=np.float32)
            if np.any(coarse_swell_mask):
                c_tris = swell_tris[coarse_swell_mask]
                C = len(c_tris)
                cv0, cv1, cv2 = v0[coarse_swell_mask], v1[coarse_swell_mask], v2[coarse_swell_mask]
                cb0, cb1, cb2 = b0[coarse_swell_mask], b1[coarse_swell_mask], b2[coarse_swell_mask]
                c_pts = np.vstack([
                    0.75 * cv0 + 0.25 * cv1, 0.25 * cv0 + 0.75 * cv1,
                    0.75 * cv1 + 0.25 * cv2, 0.25 * cv1 + 0.75 * cv2,
                    0.75 * cv2 + 0.25 * cv0, 0.25 * cv2 + 0.75 * cv0,
                    0.50 * cv0 + 0.25 * cv1 + 0.25 * cv2,
                    0.25 * cv0 + 0.50 * cv1 + 0.25 * cv2,
                    0.25 * cv0 + 0.25 * cv1 + 0.50 * cv2,
                ])
                c_base = np.vstack([
                    0.75 * cb0 + 0.25 * cb1, 0.25 * cb0 + 0.75 * cb1,
                    0.75 * cb1 + 0.25 * cb2, 0.25 * cb1 + 0.75 * cb2,
                    0.75 * cb2 + 0.25 * cb0, 0.25 * cb2 + 0.75 * cb0,
                    0.50 * cb0 + 0.25 * cb1 + 0.25 * cb2,
                    0.25 * cb0 + 0.50 * cb1 + 0.25 * cb2,
                    0.25 * cb0 + 0.25 * cb1 + 0.50 * cb2,
                ])
                c_pen, c_depth, c_hit_norms = engine._query_surface_penetration(
                    c_pts, np.tile(face_norms[coarse_swell_mask], (9, 1)),
                    c_base, np.tile(tri_bn[coarse_swell_mask], (9, 1)),
                    np.tile(tri_req_clear[coarse_swell_mask], 9),
                    np.tile(tri_euclid[coarse_swell_mask], 9),
                    np.tile(tri_icos[coarse_swell_mask], 9), body_surf,
                    query_zones=np.tile(tri_zones[coarse_swell_mask], 9),
                    min_dot=pass_min_dot,
                    min_bound_dot=np.tile(tri_bdot[coarse_swell_mask], 9), k_col=4,
                )

            if np.any(s_pen) or np.any(c_pen):
                n_v = len(armor_verts)
                push_sum = np.zeros((n_v, 3), dtype=np.float64)
                push_cnt = np.zeros(n_v, dtype=np.float64)
                s_blk_cols = ((0, (0, 1, 2)), (1, (0, 1)), (2, (1, 2)), (3, (2, 0)), (4, (0, 1, 2)), (5, (0, 1, 2)), (6, (0, 1, 2)))
                if np.any(s_pen):
                    s_vecs = (np.clip(s_depth, 0.0, min(2.5, step_cap))[:, None] * s_hit_norms).astype(np.float64)
                    for blk, cols in s_blk_cols:
                        sl = slice(blk * T, (blk + 1) * T)
                        m_blk = s_pen[sl]
                        if np.any(m_blk):
                            tris_hit = swell_tris[m_blk]
                            tri_indices_hit = np.where(m_blk)[0]
                            vecs_hit = s_vecs[sl][m_blk]
                            pts_hit = sample_pts[sl][m_blk]
                            dep_hit = s_depth[sl][m_blk]
                            hn_hit = s_hit_norms[sl][m_blk]
                            is_coarse_blk = coarse_swell_mask[m_blk]
                            for c in cols:
                                idx_c = tris_hit[:, c]
                                hdot = np.einsum("ij,ij->i", hn_hit, bound_norms[idx_c])
                                ok_c = (~is_coarse_blk) | (hdot > 0.20)
                                for row_i in np.where(ok_c & np.isin(idx_c, list(watch_set)))[0]:
                                    ti = int(tri_indices_hit[row_i])
                                    v_hit = int(idx_c[row_i])
                                    pt = pts_hit[row_i]
                                    _, body_ti = kdtree_query(tri_tree, pt[None, :], k=1)
                                    bt = int(body_ti[0])
                                    btz = int(engine.ref.tri_zones[bt]) if len(engine.ref.tri_zones) else -1
                                    pass_c_details.setdefault(v_hit, []).append((
                                        "s", blk, ti, tuple(int(x) for x in swell_tris[ti]),
                                        float(swell_max_e[ti]), float(swell_min_bn_dot[ti]),
                                        [int(armor_zones[x]) for x in swell_tris[ti]], btz,
                                        float(tri_disp[bt]), float(dep_hit[row_i]), float(hdot[row_i]),
                                        hn_hit[row_i].copy(), face_norms[ti].copy(), pt.copy(),
                                    ))
                                if np.any(ok_c):
                                    idx_ok = idx_c[ok_c]
                                    vh_ok = vecs_hit[ok_c]
                                    push_cnt += np.bincount(idx_ok, minlength=n_v)
                                    for ax in range(3):
                                        push_sum[:, ax] += np.bincount(idx_ok, weights=vh_ok[:, ax], minlength=n_v)
                if np.any(c_pen):
                    c_vecs = (np.clip(c_depth, 0.0, min(2.5, step_cap))[:, None] * c_hit_norms).astype(np.float64)
                    c_map = (
                        ((0, 0.75), (1, 0.25)), ((0, 0.25), (1, 0.75)),
                        ((1, 0.75), (2, 0.25)), ((1, 0.25), (2, 0.75)),
                        ((2, 0.75), (0, 0.25)), ((2, 0.25), (0, 0.75)),
                        ((0, 0.50), (1, 0.25), (2, 0.25)),
                        ((0, 0.25), (1, 0.50), (2, 0.25)),
                        ((0, 0.25), (1, 0.25), (2, 0.50)),
                    )
                    coarse_to_swell = np.where(coarse_swell_mask)[0]
                    for blk, cw in enumerate(c_map):
                        sl = slice(blk * C, (blk + 1) * C)
                        m_blk = c_pen[sl]
                        if np.any(m_blk):
                            tris_hit = c_tris[m_blk]
                            ti_swell = coarse_to_swell[m_blk]
                            vecs_hit = c_vecs[sl][m_blk]
                            pts_hit = c_pts[sl][m_blk]
                            dep_hit = c_depth[sl][m_blk]
                            hn_hit = c_hit_norms[sl][m_blk]
                            for c, wt in cw:
                                idx_c = tris_hit[:, c]
                                hdot = np.einsum("ij,ij->i", hn_hit, bound_norms[idx_c])
                                ok_c = hdot > 0.20
                                for row_i in np.where(ok_c & np.isin(idx_c, list(watch_set)))[0]:
                                    ti = int(ti_swell[row_i])
                                    v_hit = int(idx_c[row_i])
                                    pt = pts_hit[row_i]
                                    _, body_ti = kdtree_query(tri_tree, pt[None, :], k=1)
                                    bt = int(body_ti[0])
                                    btz = int(engine.ref.tri_zones[bt]) if len(engine.ref.tri_zones) else -1
                                    pass_c_details.setdefault(v_hit, []).append((
                                        f"c*{wt:.2f}", blk, ti, tuple(int(x) for x in swell_tris[ti]),
                                        float(swell_max_e[ti]), float(swell_min_bn_dot[ti]),
                                        [int(armor_zones[x]) for x in swell_tris[ti]], btz,
                                        float(tri_disp[bt]), float(dep_hit[row_i]), float(hdot[row_i]),
                                        hn_hit[row_i].copy(), face_norms[ti].copy(), pt.copy(),
                                    ))
                                if np.any(ok_c):
                                    idx_ok = idx_c[ok_c]
                                    vh_ok = vecs_hit[ok_c]
                                    push_cnt += wt * np.bincount(idx_ok, minlength=n_v)
                                    for ax in range(3):
                                        push_sum[:, ax] += wt * np.bincount(idx_ok, weights=vh_ok[:, ax], minlength=n_v)
                touched = np.where(push_cnt > 0)[0]
                if len(touched) > 0:
                    avg_sag = (push_sum[touched] / push_cnt[touched, None]).astype(np.float32)
                    pc_v[touched] = avg_sag
                    iter_push[touched] += avg_sag
                    curr_armor[touched] += avg_sag
                    adjusted_mask[touched] = True

        # Pass D + fc
        if wall_entry is not None and not is_final and allow_cleav_rescue:
            wall_pts, wall_tree = wall_entry
            mid_cand = (
                v_can_push & (bound_base_pt[:, 1] >= 1.5) & (curr_armor[:, 1] >= 1.5)
                & ((rest_bound_norms @ engine.ref.fwd_dir) > -0.10)
                & (np.abs(curr_armor[:, 0]) < 1.8)
                & (curr_armor[:, 2] >= engine.ref.chest_z_min) & (curr_armor[:, 2] <= engine.ref.chest_z_max)
            )
            if np.any(mid_cand):
                mid_idx = np.where(mid_cand)[0]
                kw = min(16, len(wall_pts))
                wd, wi = wall_tree.query(curr_armor[mid_idx][:, [0, 2]], k=kw, workers=1)
                if kw == 1:
                    wd, wi = wd[:, None], wi[:, None]
                p_x = curr_armor[mid_idx, 0:1]
                p_fwd = (curr_armor[mid_idx] @ engine.ref.fwd_dir)[:, None]
                w_x = wall_pts[wi, 0]
                w_fwd = wall_pts[wi] @ engine.ref.fwd_dir
                in_r = wd < 0.65
                l_in = in_r & (w_x < p_x - 0.05) & (w_fwd > p_fwd + 0.10)
                r_in = in_r & (w_x > p_x + 0.05) & (w_fwd > p_fwd + 0.10)
                pinched = np.any(l_in, axis=1) & np.any(r_in, axis=1)
                if np.any(pinched):
                    max_l = np.max(np.where(l_in, w_fwd, -1e9), axis=1)
                    max_r = np.max(np.where(r_in, w_fwd, -1e9), axis=1)
                    pinch_fwd = np.minimum(max_l, max_r)
                    p_depth = (pinch_fwd + req_clear[mid_idx]) - p_fwd[:, 0]
                    need_p = pinched & (p_depth > 0.05)
                    if np.any(need_p):
                        p_o = mid_idx[need_p]
                        p_step = np.clip(p_depth[need_p], 0.0, step_cap)[:, None] * engine.ref.fwd_dir[None, :]
                        pd_v[p_o] += p_step
                        iter_push[p_o] += p_step
                        curr_armor[p_o] += p_step
                        adjusted_mask[p_o] = True

        if not is_final and allow_cleav_rescue:
            fc_base = (v_can_push | ribbon_mask) if ribbon_mask is not None else v_can_push
            fc_cand = (
                fc_base & (bound_base_pt[:, 1] >= 1.5) & (curr_armor[:, 1] >= 1.5)
                & ((rest_bound_norms @ engine.ref.fwd_dir) > -0.15)
                & ((np.abs(bound_base_pt[:, 0]) < 3.2) | (ribbon_mask if ribbon_mask is not None else False))
                & (curr_armor[:, 2] >= engine.ref.chest_z_min - 3.0) & (curr_armor[:, 2] <= engine.ref.chest_z_max + 1.5)
            )
            if np.any(fc_cand):
                fc_idx = np.where(fc_cand)[0]
                fc_fwd = np.broadcast_to(engine.ref.fwd_dir, (len(fc_idx), 3)).astype(np.float32)
                fc_pen, fc_depth, _ = engine._query_surface_penetration(
                    curr_armor[fc_idx], fc_fwd, bound_base_pt[fc_idx], fc_fwd,
                    np.full(len(fc_idx), 0.12, dtype=np.float32),
                    v_max_euclid[fc_idx], iter_icos[fc_idx], body_surf,
                    query_zones=armor_zones[fc_idx], min_dot=0.02, min_bound_dot=-0.15, k_col=8, allow_cleav_pinch=True,
                )
                if np.any(fc_pen):
                    fc_hit = fc_idx[fc_pen]
                    fc_step = np.clip(fc_depth[fc_pen], 0.0, step_cap)[:, None] * engine.ref.fwd_dir[None, :]
                    pd_v[fc_hit] += fc_step
                    iter_push[fc_hit] += fc_step
                    curr_armor[fc_hit] += fc_step
                    adjusted_mask[fc_hit] = True

        ax_c = np.abs(armor_verts[:, 0])
        az_c = armor_verts[:, 2]
        in_cleav_corridor = (ax_c < 2.8) & (armor_verts[:, 1] >= 4.0) & (az_c >= 91.0) & (az_c <= engine.ref.chest_z_max + 1.5)
        if np.any(in_cleav_corridor):
            wx = np.clip((ax_c[in_cleav_corridor] - 2.0) / 0.8, 0.0, 1.0)
            wz_lo = np.clip((az_c[in_cleav_corridor] - 91.0) / 1.5, 0.0, 1.0)
            wz_hi = np.clip((engine.ref.chest_z_max + 1.5 - az_c[in_cleav_corridor]) / 1.5, 0.0, 1.0)
            x_keep = 1.0 - (1.0 - wx) * wz_lo * wz_hi
            iter_push[in_cleav_corridor, 0] *= x_keep

        total_push += iter_push
        for wv in sorted(watch_set):
            if np.linalg.norm(iter_push[wv]) > 1e-4 or wv in pass_c_details:
                print(
                    f"    [it={it}] v{wv}: A={np.linalg.norm(pa_v[wv]):.2f} B={np.linalg.norm(pb_v[wv]):.2f} "
                    f"T={np.linalg.norm(pt_v[wv]):.2f} C={np.linalg.norm(pc_v[wv]):.2f}{fmt_vec(pc_v[wv])} "
                    f"D={np.linalg.norm(pd_v[wv]):.2f} | tot={np.linalg.norm(total_push[wv]):.2f}{fmt_vec(total_push[wv])}"
                )
                hits_sorted = sorted(pass_c_details.get(wv, []), key=lambda r: -r[9])
                for rec in hits_sorted[:3]:
                    kind, blk, ti, tri_tup, me, mbd, azs, btz, bdisp, dep, hdot, hn, fn, pt = rec
                    print(
                        f"      PassC({kind},b={blk}) t#{ti}{tri_tup} me={me:.2f} mbd={mbd:.2f} "
                        f"az={azs}->btz={btz}(d={bdisp:.1f}) dep={dep:.2f} hn·bn={hdot:+.2f} hn={fmt_vec(hn)} fn={fmt_vec(fn)}"
                    )

        if np.max(np.abs(iter_push)) < 1e-4:
            break

        if not is_final and num_iters > 1 and topo is not None and np.any(adjusted_mask):
            smooth_adj = adjusted_mask & (~knot_mask) if knot_mask is not None else adjusted_mask
            if np.any(smooth_adj):
                pinned = total_push[smooth_adj].copy()
                ring = MorphEngine.adjusted_ring(smooth_adj, topo, hops=MorphEngine.STRESS_SMOOTH_HOPS, verts=armor_verts, max_edge_len=3.0)
                if knot_mask is not None:
                    ring &= (~knot_mask)
                smoothed = MorphEngine.smooth_deltas_cohesive(total_push, topo, mask=ring, iterations=MorphEngine.STRESS_SMOOTH_ITERS, factor=MorphEngine.STRESS_SMOOTH_FACTOR)
                p_dirs = normalize_rows(pinned)
                old_mag = np.linalg.norm(pinned, axis=1)
                new_proj = np.einsum("ij,ij->i", smoothed[smooth_adj], p_dirs)
                restore = new_proj < old_mag
                if topo.get("adj_norm") is not None:
                    has_nbr = topo["deg"][smooth_adj] > 0
                    nb_mean = (topo["adj_norm"] @ total_push)[smooth_adj]
                    dev = np.linalg.norm(pinned - nb_mean, axis=1)
                    nb_mag = np.linalg.norm(nb_mean, axis=1)
                    avg_e = topo["avg_edge_len"][smooth_adj]
                    outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))
                    dir_thresh = np.maximum(3.00, 2.00 * avg_e)
                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))
                    restore &= (~is_outlier)
                if np.any(restore):
                    a_idx = np.where(smooth_adj)[0][restore]
                    smoothed[a_idx] = pinned[restore]
                for wv in sorted(watch_set):
                    if smooth_adj[wv]:
                        pos = int(np.where(np.where(smooth_adj)[0] == wv)[0][0])
                        nbm = (topo["adj_norm"] @ total_push)[wv]
                        print(
                            f"      smooth[it={it}] v{wv}: in_ring={bool(ring[wv])} old={old_mag[pos]:.2f} "
                            f"nb={np.linalg.norm(nbm):.2f} dev={np.linalg.norm(total_push[wv]-nbm):.2f} "
                            f"is_out={bool(is_outlier[pos])} restore={bool(restore[pos])} after={np.linalg.norm(smoothed[wv]):.2f}"
                        )
                total_push = MorphEngine.sync_seam_push(MorphEngine.rigidify_push(smoothed, topo, binding=binding), topo)
                curr_armor = morphed_armor + total_push

    if smooth_outliers and topo is not None and topo.get("adj_norm") is not None and np.any(adjusted_mask):
        smooth_adj = adjusted_mask & (~knot_mask) if knot_mask is not None else adjusted_mask
        if np.any(smooth_adj):
            for s_it in range(2):
                cur_adj = total_push[smooth_adj]
                has_nbr = topo["deg"][smooth_adj] > 0
                nb_mean = (topo["adj_norm"] @ total_push)[smooth_adj]
                dev = np.linalg.norm(cur_adj - nb_mean, axis=1)
                old_mag = np.linalg.norm(cur_adj, axis=1)
                nb_mag = np.linalg.norm(nb_mean, axis=1)
                avg_e = topo["avg_edge_len"][smooth_adj]
                outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))
                dir_thresh = np.maximum(3.00, 2.00 * avg_e)
                is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))
                if not np.any(is_outlier):
                    break
                out_idx = np.where(smooth_adj)[0][is_outlier]
                total_push[out_idx] = 0.5 * total_push[out_idx] + 0.5 * nb_mean[is_outlier]

    for wv in sorted(watch_set):
        print(f"    [end] v{wv}: push={np.linalg.norm(total_push[wv]):.2f}{fmt_vec(total_push[wv])}")
    return total_push, int(np.sum(adjusted_mask))


def diagnose_lps_step(engine, armor_verts, topo, binding, shape_deltas_dict,
                      eligible, pose_weights, body_surf, watch_set, min_clear=0.55,
                      armor_normals=None, armor_tris=None):
    """Mirrors iteration 0 of _limit_pose_spikes to report exactly why spikes are skipped or rolled back."""
    eu_all, ev_all = topo["edges_u"], topo["edges_v"]
    undir = eu_all < ev_all
    eu, ev = eu_all[undir], ev_all[undir]
    n = len(armor_verts)
    l0 = np.linalg.norm(armor_verts[eu] - armor_verts[ev], axis=1)
    l_lim = np.maximum(4.0, 3.0 * np.maximum(l0, 0.25))
    deg = np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n)
    has_nbr = deg > 0
    inv_deg = (1.0 / np.maximum(deg, 1).astype(np.float32))[:, None]
    knot_mask = engine._get_cleav_knot_mask(armor_verts, topo)

    posed = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
    cur = armor_verts + posed
    l1 = np.linalg.norm(cur[eu] - cur[ev], axis=1)
    bad = l1 > l_lim
    bad_cnt = np.bincount(eu[bad], minlength=n) + np.bincount(ev[bad], minlength=n)
    nb_sum = np.zeros_like(posed)
    np.add.at(nb_sum, eu, posed[ev])
    np.add.at(nb_sum, ev, posed[eu])
    nb_avg = nb_sum * inv_deg
    vert_dev = np.where(has_nbr, np.linalg.norm(posed - nb_avg, axis=1), 0.0)
    spike_mask = (bad_cnt >= 2) & (vert_dev >= 3.0) & has_nbr
    if knot_mask is not None:
        spike_mask &= (~knot_mask)
    sp_idx = np.where(spike_mask)[0]
    if len(sp_idx) == 0:
        print("    [lps-diag] sp_idx=0")
        return

    sd_p = engine._query_body_signed_dist_pts(cur[sp_idx], body_surf)
    sd_nb = engine._query_body_signed_dist_pts(armor_verts[sp_idx] + nb_avg[sp_idx], body_surf)
    out_pull = (sd_p > min_clear) & (sd_p > sd_nb + 0.50)
    in_pull = (sd_p < min_clear) & (sd_nb > sd_p + 0.50)
    tan_pull = (vert_dev[sp_idx] >= 3.5) & (sd_nb >= min_clear)
    frac = np.where(
        in_pull | tan_pull, 1.0,
        np.where(
            ~out_pull, 0.0,
            np.where(sd_nb >= min_clear, 1.0, np.clip((sd_p - min_clear) / np.maximum(sd_p - sd_nb, 1e-4), 0.0, 1.0)),
        ),
    )

    spike_vec = posed - nb_avg
    spike_dir = normalize_rows(spike_vec)
    need = np.zeros_like(posed)
    need[sp_idx] = 0.8 * frac[:, None] * (nb_avg[sp_idx] - posed[sp_idx])

    scores = []
    pos_proj_all = []
    for s in eligible:
        w = float(pose_weights[s])
        if abs(w) < 1e-5:
            scores.append(np.zeros(n, dtype=np.float32))
            pos_proj_all.append(np.zeros(n, dtype=np.float32))
            continue
        wd = w * shape_deltas_dict[s]
        nb_k = np.zeros_like(wd)
        np.add.at(nb_k, eu, wd[ev])
        np.add.at(nb_k, ev, wd[eu])
        proj_k = np.einsum("ij,ij->i", wd - nb_k * inv_deg, spike_dir)
        scores.append(np.where(proj_k > 0.25, proj_k, 0.0).astype(np.float32))
        pos_proj_all.append(np.maximum(proj_k, 0.0).astype(np.float32))

    smat = np.column_stack(scores)
    ssum = smat.sum(axis=1)
    ssum_all = np.column_stack(pos_proj_all).sum(axis=1)

    keep_sp = (np.linalg.norm(need[sp_idx], axis=1) > 1e-4) & (ssum[sp_idx] > 1e-4)
    n_frac0 = int(np.sum(frac <= 1e-4))
    n_ssum0 = int(np.sum((frac > 1e-4) & (ssum[sp_idx] <= 1e-4)))

    hs = sp_idx[keep_sp]
    n_bad_zero = 0
    hs_ok = np.zeros(0, dtype=np.int32)
    need_copy = need.copy()
    sd_after_init = np.zeros(0, dtype=np.float32)
    if len(hs) > 0:
        sd_p_hs = sd_p[keep_sp]
        denom_hs = np.maximum(ssum[hs], vert_dev[hs])
        actual_move = need_copy[hs] * (ssum[hs] / denom_hs)[:, None]
        sd_after_init = engine._query_body_signed_dist_pts(cur[hs] + actual_move, body_surf)
        for step_try in range(3):
            sd_after = engine._query_body_signed_dist_pts(cur[hs] + actual_move, body_surf)
            bad_move = np.where(sd_p_hs >= min_clear, sd_after < min_clear, sd_after <= sd_p_hs + 0.02)
            if not np.any(bad_move):
                break
            need_copy[hs[bad_move]] *= (0.5 if step_try < 2 else 0.0)
            actual_move = need_copy[hs] * (ssum[hs] / denom_hs)[:, None]
        alive = np.linalg.norm(need_copy[hs], axis=1) > 1e-4
        n_bad_zero = int(np.sum(~alive))
        hs_ok = hs[alive]

    guard_msg = "not_run"
    reg_watch = {}
    if len(hs_ok) > 0 and armor_normals is not None and armor_tris is not None:
        pu_prev, c_prev = engine._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding,
            body_surf, cur, max_push=12.0, max_step=4.0, num_iters=1, full_edge_sampling=True,
        )
        mag_prev = np.linalg.norm(pu_prev, axis=1)
        w_prev = float(mag_prev.max()) if len(mag_prev) else 0.0
        tmp = {s: shape_deltas_dict[s].copy() for s in eligible}
        denom_t = np.maximum(ssum[hs_ok], vert_dev[hs_ok])
        for k, s in enumerate(eligible):
            w = float(pose_weights[s])
            if abs(w) < 1e-5:
                continue
            add = np.zeros_like(posed)
            add[hs_ok] = (need_copy[hs_ok] * (smat[hs_ok, k] / denom_t / w)[:, None]).astype(np.float32)
            if np.max(np.abs(add)) > 1e-5:
                tmp[s] = MorphEngine.sync_seam_deltas(MorphEngine.rigidify_deltas(tmp[s] + add, topo, binding=binding), topo)
        st_new = stack_weighted_deltas(tmp, pose_weights, armor_verts)
        pu_new, c_new = engine._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding,
            body_surf, armor_verts + st_new, max_push=12.0, max_step=4.0, num_iters=1, full_edge_sampling=True,
        )
        mag_new = np.linalg.norm(pu_new, axis=1)
        w_new = float(mag_new.max()) if len(mag_new) else 0.0
        c_lim = max(c_prev + 12, int(1.15 * c_prev))
        w_lim = max(w_prev + 0.75, 0.90)
        reg = (mag_new > np.maximum(mag_prev + 0.50, 0.75)) | ((mag_prev <= 1e-4) & (mag_new > 0.45))
        reg_idx = np.where(reg)[0].tolist()
        guard_msg = f"c:{c_prev}->{c_new}(lim={c_lim}) w:{w_prev:.2f}->{w_new:.2f}(lim={w_lim:.2f}) trip={c_new > c_lim or w_new > w_lim} reg_v={reg_idx[:10]}"
        for v in range(n):
            if v in watch_set and (mag_prev[v] > 0.1 or mag_new[v] > 0.1):
                reg_watch[v] = (float(mag_prev[v]), float(mag_new[v]))

    print(
        f"    [lps-diag] sp={len(sp_idx)} frac0={n_frac0} ssum0={n_ssum0} keep={len(hs)} "
        f"bad_zero={n_bad_zero} hs_ok={len(hs_ok)} | guard: {guard_msg}"
    )

    sp_pos = {int(v): i for i, v in enumerate(sp_idx)}
    hs_pos = {int(v): i for i, v in enumerate(hs)}
    for v in sorted(watch_set):
        in_sp = v in sp_pos
        extra = ""
        if in_sp:
            i = sp_pos[v]
            aft = f" after_sd={sd_after_init[hs_pos[v]]:.2f}" if v in hs_pos else ""
            rg = f" pu={reg_watch[v][0]:.2f}->{reg_watch[v][1]:.2f}" if v in reg_watch else ""
            extra = (
                f" sd_p={sd_p[i]:.2f} sd_nb={sd_nb[i]:.2f} flags=({int(out_pull[i])},{int(in_pull[i])},{int(tan_pull[i])})"
                f" frac={frac[i]:.2f} ssum={ssum[i]:.2f}/{ssum_all[i]:.2f}{aft} in_ok={v in set(hs_ok.tolist())}{rg}"
            )
        else:
            sd_v = float(engine._query_body_signed_dist_pts(cur[v:v + 1], body_surf)[0])
            extra = f" sd_p={sd_v:.2f} bad={int(bad_cnt[v])}/{int(deg[v])}"
        print(f"      v{v:<3} dev={vert_dev[v]:.2f} lps_sp={in_sp}{extra}")


def report_stage_spikes(label, armor_verts, eu, ev, deltas, poses_map, watch_verts):
    parts = []
    for pname in ("WinterOnBustier", "PlusOnBaphomet"):
        pw = poses_map[pname]
        cur = armor_verts + stack_weighted_deltas(deltas, pw, armor_verts)
        sp = Metrics.compute_spikes(armor_verts, cur, eu=eu, ev=ev)
        vinfo = " ".join(f"v{v}:{sp['vert_dev'][v]:.1f}{'*' if sp['spike_mask'][v] else ''}" for v in watch_verts)
        parts.append(f"{pname}[spk={sp['spike_verts']} max={sp['spike_max_dev']:.1f} {vinfo}]")
    print(f"  [stage] {label:<22} -> " + " | ".join(parts))


def main():
    Converter.PARALLEL_WORKERS = 1
    osp_path = r"D:\Modlists\JOJ\mods\TAWOBA Replacer (3BA)\CalienteTools\BodySlide\SliderSets\Bikini Rep-Steel P Armor(3BA).osp"
    sset_name = "Bikini Replacer - Steel Pauldron Armor (3BA)"

    captured = []
    cal_seq = [0]
    first_shape_only = [True]
    orig_cal = MorphConformEngine.calibrate_stacked_stress_pose
    orig_lps = MorphConformEngine._limit_pose_spikes
    orig_lps_stretch = MorphEngine.limit_pose_stretch
    watch_trace = {87, 389, 391, 435, 436, 437, 534, 535}

    def wrapped_cal(self, armor_verts, armor_normals, armor_tris, topo, binding,
                    shape_deltas_dict, pose_key, pose_weights, target_slider_names,
                    min_weight=Config.STRESS_TARGET_MIN_WEIGHT):
        is_target_shape = (len(armor_verts) == 576) and first_shape_only[0]
        cur_idx = cal_seq[0] if (len(armor_verts) == 576) else -1
        if len(armor_verts) == 576:
            if cur_idx >= 20:
                first_shape_only[0] = False
                is_target_shape = False
            cal_seq[0] += 1
        snap = None
        if is_target_shape:
            snap = {
                "idx": cur_idx,
                "pose_key": pose_key,
                "armor_verts": armor_verts,
                "armor_normals": armor_normals,
                "armor_tris": armor_tris,
                "topo": topo,
                "binding": binding,
                "pose_weights": dict(pose_weights),
                "target_slider_names": list(target_slider_names),
                "pre_deltas": {k: v.copy() for k, v in shape_deltas_dict.items()},
            }
        res = orig_cal(
            self, armor_verts, armor_normals, armor_tris, topo, binding,
            shape_deltas_dict, pose_key, pose_weights, target_slider_names, min_weight=min_weight,
        )
        if is_target_shape and snap is not None:
            snap["moved"], snap["rem"] = res
            snap["post_deltas"] = {k: v.copy() for k, v in shape_deltas_dict.items()}
            snap["modified_sliders"] = sorted(self.last_modified_sliders)
            captured.append(snap)
        return res

    def wrapped_lps(self, armor_verts, topo, binding, shape_deltas_dict,
                    eligible, pose_weights, body_surf, min_clear=0.55, iters=3,
                    armor_normals=None, armor_tris=None):
        is_target = (len(armor_verts) == 576) and first_shape_only[0]
        cur_idx = cal_seq[0] - 1
        if is_target and cur_idx in (0, 1, 2, 3, 12):
            pre_stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            sp_pre = Metrics.compute_spikes(armor_verts, armor_verts + pre_stack, tris=armor_tris)
            print(f"  [Call #{cur_idx} _limit_pose_spikes] pre_sp={sp_pre['spike_verts']} max={sp_pre['spike_max_dev']:.2f}")
            diagnose_lps_step(
                self, armor_verts, topo, binding, shape_deltas_dict,
                eligible, pose_weights, body_surf, watch_trace, min_clear=min_clear,
                armor_normals=armor_normals, armor_tris=armor_tris,
            )
        mods = orig_lps(
            self, armor_verts, topo, binding, shape_deltas_dict,
            eligible, pose_weights, body_surf, min_clear=min_clear, iters=iters,
            armor_normals=armor_normals, armor_tris=armor_tris,
        )
        if is_target and cur_idx in (0, 1, 2, 3, 12):
            post_stack = stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            sp_post = Metrics.compute_spikes(armor_verts, armor_verts + post_stack, tris=armor_tris)
            print(f"    -> after _lps: mods={len(mods)}({sorted(mods)}) post_sp={sp_post['spike_verts']} max={sp_post['spike_max_dev']:.2f}")
        return mods

    MorphConformEngine.calibrate_stacked_stress_pose = wrapped_cal
    MorphConformEngine._limit_pose_spikes = wrapped_lps

    import contextlib, io
    pack = Bench.load_test_pack()
    with tempfile.TemporaryDirectory(prefix="dv_h12_") as tmp_root:
        tmp_out = os.path.join(tmp_root, "out")
        print("[+] Running isolated Converter on Steel Pauldron...", flush=True)
        conv_buf = io.StringIO()
        with contextlib.redirect_stdout(conv_buf):
            had_err = Converter.main(
                mods=[osp_path],
                explicit_out_arg=tmp_out,
                force_fresh=True,
                no_mo2=True,
                only_sliderset=[sset_name],
            )
        for ln in conv_buf.getvalue().splitlines():
            if any(k in ln for k in ("[Call #", "[lps-diag]", "-> after _lps", "v437", "v391", "v389", "v87", "v535", "v534", "pose stretch limiter")):
                print(ln)
        if had_err:
            raise RuntimeError("Converter.main reported errors!")

        all_entries = Bench.normalize_test_entries(pack)
        ent = [e for e in all_entries if "Bikini Rep-Steel P Armor(3BA).osp".lower() in e["rel_osp"].lower()][0]
        osp_item = [{
            "mod_name": ent["mod_name"],
            "rel_osp": ent["rel_osp"],
            "conv_osp": Converter.bs_dir(tmp_out, "SliderSets", ent["rel_osp"]),
            "conv_shapedata": Converter.bs_dir(tmp_out, "ShapeData"),
            "orig_osp": ent["orig_osp"],
            "orig_shapedata": Converter.bs_dir(ent["orig_mod"], "ShapeData"),
            "slidersets": {sset_name},
        }]
        base_defs = Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
        with contextlib.redirect_stdout(io.StringIO()):
            records, _ = Bench.score_sweep_list(osp_item, pack, base_defs, step=0.25)

        print("\n=== SWEEP SUMMARY (Breastplate shapes) ===")
        for r in records:
            sh = r.get("shape", "?")
            if "breastplate" in sh.lower():
                print(f"  {sh:<22} worst={r.get('pose_key'):<22} Conf={r.get('pen_confirmed'):>3} Poke={r.get('body_poke'):>3} Spk={r.get('spike_verts'):>3} Crsh={r.get('crush'):>3} Fld={r.get('fold_tris'):>3} MaxD={r.get('pen_max'):.2f} wEdg={r.get('worst_edge_stretch'):.2f}")

        ref_lib = MorphEngine.ReferenceSliderLibrary(
            Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME,
        )
        engine = MorphConformEngine(
            ref_lib,
            margin=Config.PENETRATION_MARGIN,
            single_margin=Config.SINGLE_SLIDER_MARGIN,
            normal_threshold=Config.NORMAL_ALIGNMENT_THRESHOLD,
        )
        stress_poses = {p["name"]: p["weights"] for p in Converter.resolve_stress_poses(Config.STRESS_PRESETS, input_mod_path=ent["orig_mod"])}

        c0 = captured[0]
        av, eu, ev = c0["armor_verts"], c0["topo"]["edges_u"], c0["topo"]["edges_v"]
        undir = eu < ev
        eu_u, ev_u = eu[undir], ev[undir]
        watch_list = [437, 391, 389, 87, 535, 534]

        print("\n=== STAGE-BY-STAGE SPIKE TIMELINE (First 576v Shape) ===")
        report_stage_spikes("0_PreStress(Single)", av, eu_u, ev_u, c0["pre_deltas"], stress_poses, watch_list)
        for ci, lbl in [(0, "1_After_Call0(Bust)"), (1, "2_After_Call1(Wint)"), (2, "3_After_Call2(Plus)"), (4, "4_After_R1(BVore)"), (9, "5_After_R2(BVore)"), (12, "6_After_LPS+Plus"), (19, "7_Final")]:
            if ci < len(captured):
                report_stage_spikes(lbl, av, eu_u, ev_u, captured[ci]["post_deltas"], stress_poses, watch_list)

        print("\n=== PRE-STRESS TOP SLIDER CONTRIBUTORS ON WATCH VERTS ===")
        pre_d = c0["pre_deltas"]
        for v in [437, 391, 389, 87, 535]:
            nbrs = [int(ev_u[e] if eu_u[e] == v else eu_u[e]) for e in np.where((eu_u == v) | (ev_u == v))[0]]
            diffs = []
            for sn, d in pre_d.items():
                if len(nbrs):
                    dv = d[v] - d[nbrs].mean(axis=0)
                    w_pb = float(stress_poses["PlusOnBaphomet"].get(sn, 0.0))
                    diffs.append((float(np.linalg.norm(w_pb * dv)), float(np.linalg.norm(dv)), sn, w_pb, dv))
            diffs.sort(reverse=True)
            top_s = ", ".join(f"{sn}(w={w:+.2f},raw={raw:.2f},w*dv={m:.2f}{fmt_vec(dv)})" for m, raw, sn, w, dv in diffs[:4])
            print(f"  v{v:<3} rest={fmt_vec(av[v])} nbrs={nbrs} | {top_s}")

        print("\n=== T#467(435,436,437) GEOMETRY AT CALL #1 (Winter) & CALL #2 (Plus) ===")
        for ci in (1, 2):
            snap = captured[ci]
            st = stack_weighted_deltas(snap["pre_deltas"], snap["pose_weights"], av)
            cur = av + st
            print(f"  -- Call #{ci} ({snap['pose_key']}) --")
            for v in (435, 436, 437):
                nbrs = [int(ev_u[e] if eu_u[e] == v else eu_u[e]) for e in np.where((eu_u == v) | (ev_u == v))[0]]
                nb_avg = st[nbrs].mean(axis=0)
                print(
                    f"    v{v}: rest={fmt_vec(av[v])} cur={fmt_vec(cur[v])} disp={np.linalg.norm(st[v]):.2f} "
                    f"dev={np.linalg.norm(st[v]-nb_avg):.2f} bpt={fmt_vec(snap['binding']['bound_base_pt'][v])} "
                    f"bdist={snap['binding']['base_dist'][v]:.2f}"
                )
            for a, b in ((435, 436), (436, 437), (437, 435)):
                print(f"    edge({a}-{b}): rest_len={np.linalg.norm(av[a]-av[b]):.2f} -> cur_len={np.linalg.norm(cur[a]-cur[b]):.2f}")

        for ci in (1, 2):
            snap = captured[ci]
            print(f"\n=== PUSHOUT TRACE Call #{ci} ({snap['pose_key']}) on [435,436,437,391,389,87] ===")
            body_surf = engine._get_stress_pose_body(snap["pose_key"], snap["pose_weights"])
            pre_stack = stack_weighted_deltas(snap["pre_deltas"], snap["pose_weights"], av)
            trace_pushout_detailed(
                engine, av, snap["armor_normals"], snap["armor_tris"],
                snap["topo"], snap["binding"], body_surf,
                av + pre_stack, [435, 436, 437, 391, 389, 87],
                max_push=12.0, max_step=4.0, num_iters=4, full_edge_sampling=True,
                smooth_outliers=True,
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
