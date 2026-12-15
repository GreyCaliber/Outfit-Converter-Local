"""
diag_ceiling.py — 5-second test of posed hit_fn gradient push on Steel Pauldron
Run: py -3 tools\diag_ceiling.py
"""
import os
import sys
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (REPO_ROOT, os.path.join(REPO_ROOT, "bench"), SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from Common import parse_xml_safe
import Bench
import Config
import Converter
import Metrics
import MorphEngine
import ceiling as C


def _collect_vec_deficits(curr_verts, tris, posed_surf, rest_surf, oracle, v_margin, overhang_dz=8.0, eps=0.001):
    n = len(curr_verts)
    sum_vec = np.zeros((n, 3), dtype=np.float64)
    max_mag = np.zeros(n, dtype=np.float64)
    vert_ok, edge_ok, tri_ok = oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]
    eu, ev = oracle["eu"], oracle["ev"]
    rest_bz = oracle.get("rest_body_z")
    has_topo = len(rest_surf.tri_centers) == len(posed_surf.tri_centers)
    below = 0

    def _oh(q, sz):
        if not (has_topo and rest_bz is not None):
            return np.ones(len(q["signed_dist"]), dtype=bool)
        return np.abs(rest_surf.tri_centers[q["nearest_tri"], 2] - sz) <= overhang_dz

    def _add(v_arr, mag_arr, dir_arr):
        vec = mag_arr[:, None] * dir_arr
        for ax in range(3):
            np.add.at(sum_vec[:, ax], v_arr, vec[:, ax])
        np.maximum.at(max_mag, v_arr, mag_arr)

    v_idx = np.where(vert_ok)[0]
    if len(v_idx):
        vq = Metrics.query_signed_distance(curr_verts[v_idx], posed_surf, eps=eps)
        need = (vq["signed_dist"] < v_margin[v_idx] - 1e-3) & (~vq["suspect"]) & _oh(vq, rest_bz[v_idx])
        if np.any(need):
            below += int(np.count_nonzero(need))
            d = np.clip(v_margin[v_idx[need]] - vq["signed_dist"][need], 0.0, 2.5)
            _add(v_idx[need], d, posed_surf.face_normals[vq["nearest_tri"][need]])

    if len(eu) and np.any(edge_ok):
        e_idx = np.where(edge_ok)[0]
        eq = Metrics.query_signed_distance(0.5 * (curr_verts[eu[e_idx]] + curr_verts[ev[e_idx]]), posed_surf, eps=eps)
        em = 0.5 * (v_margin[eu[e_idx]] + v_margin[ev[e_idx]])
        need = (eq["signed_dist"] < em - 1e-3) & (~eq["suspect"]) & _oh(eq, 0.5 * (rest_bz[eu[e_idx]] + rest_bz[ev[e_idx]]))
        if np.any(need):
            below += int(np.count_nonzero(need))
            d = np.clip(em[need] - eq["signed_dist"][need], 0.0, 2.5)
            fn = posed_surf.face_normals[eq["nearest_tri"][need]]
            he = e_idx[need]
            _add(eu[he], d, fn)
            _add(ev[he], d, fn)

    if len(tris) and np.any(tri_ok):
        t_idx = np.where(tri_ok)[0]
        tv0, tv1, tv2 = curr_verts[tris[t_idx, 0]], curr_verts[tris[t_idx, 1]], curr_verts[tris[t_idx, 2]]
        cq = Metrics.query_signed_distance((tv0 + tv1 + tv2) / 3.0, posed_surf, eps=eps)
        tm = (v_margin[tris[t_idx, 0]] + v_margin[tris[t_idx, 1]] + v_margin[tris[t_idx, 2]]) / 3.0
        cz = (rest_bz[tris[t_idx, 0]] + rest_bz[tris[t_idx, 1]] + rest_bz[tris[t_idx, 2]]) / 3.0
        need = (cq["signed_dist"] < tm - 1e-3) & (~cq["suspect"]) & _oh(cq, cz)
        if np.any(need):
            below += int(np.count_nonzero(need))
            d = np.clip(tm[need] - cq["signed_dist"][need], 0.0, 2.5)
            fn = posed_surf.face_normals[cq["nearest_tri"][need]]
            ht = tris[t_idx[need]]
            for c in range(3):
                _add(ht[:, c], d, fn)

        p_max_e = np.maximum(np.linalg.norm(tv1 - tv0, axis=1), np.maximum(np.linalg.norm(tv2 - tv1, axis=1), np.linalg.norm(tv0 - tv2, axis=1)))
        cpos = np.where(p_max_e > 2.5)[0]
        if len(cpos):
            nsubs = np.clip(np.ceil(p_max_e[cpos] / 1.5).astype(np.int32), 4, 8)
            for ns in np.unique(nsubs):
                bary = C._adaptive_bary_grid(int(ns))
                if bary is None:
                    continue
                st = t_idx[cpos[nsubs == ns]]
                f_pts = np.einsum("sc,mcj->msj", bary, curr_verts[tris[st]]).reshape(-1, 3)
                fq = Metrics.query_signed_distance(f_pts, posed_surf, eps=eps)
                fz = np.einsum("sc,mc->ms", bary, rest_bz[tris[st]]).reshape(-1)
                fm = np.maximum(0.12, np.einsum("sc,mc->ms", bary, v_margin[tris[st]]).reshape(-1))
                need_f = (fq["signed_dist"] < fm - 1e-3) & (~fq["suspect"]) & _oh(fq, fz)
                if np.any(need_f):
                    below += int(np.count_nonzero(need_f))
                    fd = np.where(need_f, np.clip(fm - fq["signed_dist"], 0.0, 2.5), 0.0).reshape(len(st), len(bary))
                    ffn = posed_surf.face_normals[fq["nearest_tri"]].reshape(len(st), len(bary), 3)
                    for b_i in range(len(bary)):
                        hit_m = fd[:, b_i] > 0.0
                        if np.any(hit_m):
                            for col in range(3):
                                if bary[b_i, col] > 0.02:
                                    _add(tris[st[hit_m], col], fd[hit_m, b_i], ffn[hit_m, b_i])

    slen = np.linalg.norm(sum_vec, axis=1)
    req_vec = np.zeros_like(sum_vec)
    ok = slen > 1e-6
    req_vec[ok] = (np.minimum(max_mag[ok], 2.5) / slen[ok])[:, None] * sum_vec[ok]
    return below, req_vec


def solve_vec_push(init_v, rest_v, tris, topo, bind, oracle, rest_surf, posed_surf, seam, couples, pk):
    v_margin = np.clip(np.maximum(0.06, oracle["rest_signed"] + 0.12), 0.06, 0.46)
    disp = np.zeros((len(rest_v), 3), dtype=np.float64)
    active_tris = tris[oracle["tri_ok"]]
    charms = bind.get("active_charms") or []
    vert_ok = oracle["vert_ok"]

    for it in range(12):
        curr = init_v + disp
        blw, req_vec = _collect_vec_deficits(curr, tris, posed_surf, rest_surf, oracle, v_margin)
        if it == 0 or blw == 0:
            pk_n, pk_req = C._body_poke_tri_deficits(posed_surf, curr, active_tris, oracle, rest_surf.verts, rest_v, 8.0)
            if pk_n > 0:
                # Push poked cloth triangle corners along outward vertex normal (or closest body normal)
                pk_idx = np.where(pk_req > 1e-4)[0]
                if len(pk_idx):
                    pq = Metrics.query_signed_distance(curr[pk_idx], posed_surf, eps=0.001)
                    pdir = posed_surf.face_normals[pq["nearest_tri"]]
                    rlen = np.linalg.norm(req_vec[pk_idx], axis=1)
                    need_pk = pk_req[pk_idx] > rlen
                    req_vec[pk_idx[need_pk]] = pk_req[pk_idx[need_pk], None] * pdir[need_pk]
        else:
            pk_n = 0
        if blw == 0 and pk_n == 0:
            break
        if couples is not None:
            ci, co = couples
            ci_mag = np.linalg.norm(req_vec[ci], axis=1)
            co_mag = np.linalg.norm(req_vec[co], axis=1)
            up = ci_mag > co_mag + 1e-4
            if np.any(up):
                req_vec[co[up]] = req_vec[ci[up]]
        req_vec = MorphEngine.sync_seam_push(req_vec.astype(np.float32), topo).astype(np.float64)
        for c_idx in charms:
            if np.all(vert_ok[c_idx]) and np.max(np.abs(req_vec[c_idx])) > 1e-4:
                req_vec[c_idx] = req_vec[c_idx].mean(axis=0)
        new_disp = disp + req_vec
        d_len = np.linalg.norm(new_disp, axis=1)
        over = d_len > 12.0
        if np.any(over):
            new_disp[over] *= (12.0 / d_len[over])[:, None]
        if np.max(np.linalg.norm(new_disp - disp, axis=1)) < 1e-4:
            disp = new_disp
            break
        disp = new_disp

    final_v = init_v + disp
    rem_blw, _ = _collect_vec_deficits(final_v, tris, posed_surf, rest_surf, oracle, v_margin)
    rem_pk, _ = C._body_poke_tri_deficits(posed_surf, final_v, active_tris, oracle, rest_surf.verts, rest_v, 8.0)
    sc = Metrics.score_shape_pose(
        rest_v, final_v, tris, posed_surf, oracle, rest_body_surf=rest_surf,
        pose_key=pk, eps=0.001, seam_pairs=seam, exclude_overhang=True, overhang_dz=8.0,
    )
    return sc, float(np.linalg.norm(disp, axis=1).max()), rem_blw, rem_pk


pack = Bench.load_test_pack()
base_defs = Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
_, schedule = Bench.build_sweep_schedule(base_defs, step=1.0)
sched = {e["pose_key"]: e for e in schedule if e["t"] == 1.0}
osp_items = Bench._collect_scan_osp_items(pack, only_ssets=["Steel Pauldron"])
ref_lib = MorphEngine.ReferenceSliderLibrary(Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME)
engine = MorphEngine.MorphConformEngine(ref_lib, margin=0.46, single_margin=0.06, normal_threshold=0.25)
zap_choices = Bench.load_zap_choices()
all_sliders = {k for e in sched.values() for k in e["weights"]}
rest_surf = Metrics.prepare_body_surface(ref_lib.base_verts, ref_lib.base_tri_arr, ref_lib.base_normals)
pose_surfs, b_deltas, b_norms = {}, {}, {}
for pk, e in sched.items():
    bd = MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, e["weights"], ref_lib.base_verts)
    pb = ref_lib.base_verts + bd
    b_deltas[pk], b_norms[pk] = bd, MorphEngine.compute_mesh_normals(pb, ref_lib.base_tri_arr)
    pose_surfs[pk] = Metrics.prepare_body_surface(pb, ref_lib.base_tri_arr)

for item in osp_items:
    sd_dir = item["conv_shapedata"]
    for sset in parse_xml_safe(item["conv_osp"]).getroot().findall("SliderSet"):
        sname = sset.get("name", "?")
        if item["slidersets"] is not None and sname not in item["slidersets"]:
            continue
        df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
        nif = {s.name: s for s in MorphEngine.pynifly.NifFile(os.path.join(sd_dir, df, sf)).shapes}
        _, cloth_zaps = Bench._resolve_sset_zaps(sset, sd_dir, zap_choices, ref_lib, {}, {})
        osd_cache = {}
        for sh in sset.findall("Shape"):
            tn, sn = sh.get("target"), sh.text
            if sn not in nif or Config.is_body_part_name(tn, sn):
                continue
            v, n, t, xf = MorphEngine.extract_shape_data(nif[sn], ref_tree=ref_lib.base_tree)
            if len(v) == 0 or len(t) == 0 or MorphEngine.is_reference_body_shape(v, ref_lib.base_tree):
                continue
            if cloth_zaps.get(tn) is not None and np.count_nonzero(cloth_zaps[tn]) >= 0.98 * len(v):
                continue
            cd = Bench._read_osp_shape_deltas(sset, sd_dir, df, tn, len(v), xf, all_sliders, osd_cache)
            oracle = Metrics.build_rest_oracle(v, t, rest_surf, eps_rest=0.05)
            seam = Metrics._coincident_seam_pairs(v)
            topo = MorphEngine.build_mesh_topology(v, n, t)
            bind = engine.compute_armor_binding(v, n, t, topo=topo)
            engine._ensure_active_charms(topo, bind)
            couples = engine._get_tube_couples(v, topo, bind, armor_normals=n)
            for pk, ent in sched.items():
                p_conv = v + MorphEngine.stack_weighted_deltas(cd, ent["weights"], v)
                sc_c, mp_c, blw_c, pk_c = solve_vec_push(p_conv, v, t, topo, bind, oracle, rest_surf, pose_surfs[pk], seam, couples, pk)
                td = engine._transport_binding_delta(bind, b_deltas[pk], b_norms[pk])
                if couples is not None:
                    ci, co = couples
                    ib = bind["max_dot"][ci] <= 0.10
                    if np.any(ib):
                        td[ci[ib]] = td[co[ib]]
                for zi, al, sm in bind["extremity_zones"]:
                    td[zi] = (1.0 - al[:, None]) * td[zi] + al[:, None] * np.mean(b_deltas[pk][sm], axis=0)
                td = MorphEngine.sync_seam_deltas(engine.solve_cleavage_bridge(v, td, topo, binding=bind, apply_anchors=True, slider_name=None, clamp_midline=True, bridge_cleavage=True), topo)
                sc_t, mp_t, blw_t, pk_t = solve_vec_push(v + td, v, t, topo, bind, oracle, rest_surf, pose_surfs[pk], seam, couples, pk)
                print(f"{sn:<20} [{pk:<16}] conv: Push={mp_c:5.2f} Conf={sc_c.pen_confirmed:2d} Tris={sc_c.pen_tris:3d} Poke={sc_c.body_poke:3d} Blw={blw_c:3d}+{pk_c:2d} wEdg={sc_c.worst_edge_stretch:4.1f} Fld={sc_c.fold_tris:3d} | trans: Push={mp_t:5.2f} Conf={sc_t.pen_confirmed:2d} Tris={sc_t.pen_tris:3d} Poke={sc_t.body_poke:3d} Blw={blw_t:3d}+{pk_t:2d} wEdg={sc_t.worst_edge_stretch:4.1f} Fld={sc_t.fold_tris:3d}")