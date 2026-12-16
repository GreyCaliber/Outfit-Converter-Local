import json
import os
import sys
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (REPO_ROOT, os.path.join(REPO_ROOT, "bench")):
    if p not in sys.path:
        sys.path.insert(0, p)

import Bench
import Common
import Config
import Converter
import Metrics
import MorphEngine as ME


TARGET_SPECS = [
    ("Bikini Rep-Steel P Armor(3BA).osp", {"Tas 1 back"}),
    ("Bikini Rep-Nordic Carved(3BA).osp", {"Tas 1 back (zappable)", "Tas 2"}),
    ("Bikini Rep-Imp Light(3BA).osp", {"T1-strap"}),
]


def _compute_sd_ctx(eng, delta, topo, armor_verts, binding, body_surf):
    if body_surf is not None:
        morphed_body, morphed_norms = body_surf[0], body_surf[1]
        bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body[binding["tri_vert_idx"]])
        bound_norms = ME.normalize_rows(
            np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_norms[binding["tri_vert_idx"]])
        )
        rest_bn = binding["bound_rest_norm"]
        norm_inv = np.einsum("ij,ij->i", bound_norms, rest_bn) < 0.20
        fwd = getattr(getattr(eng, "ref", None), "fwd_dir", None)
        if fwd is not None:
            norm_inv |= ((rest_bn @ fwd) > 0.20) & ((bound_norms @ fwd) < -0.20)
        if np.any(norm_inv):
            bound_norms[norm_inv] = ME.normalize_rows(rest_bn[norm_inv])
    else:
        bound_pts = binding["bound_base_pt"]
        bound_norms = ME.normalize_rows(binding["bound_rest_norm"])
    base_off = armor_verts - bound_pts
    sd_init = np.einsum("ij,ij->i", base_off + delta, bound_norms)
    rsd = binding["base_signed"]
    eu, ev = topo["edges_u"], topo["edges_v"]
    max_v_e = np.zeros(len(delta), dtype=np.float32)
    if len(eu) > 0:
        elen = np.linalg.norm(armor_verts[eu] - armor_verts[ev], axis=1)
        np.maximum.at(max_v_e, eu, elen)
    return base_off, bound_norms, sd_init, rsd, max_v_e


def _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, mode_fn):
    orig_fn = ME.MorphConformEngine._smooth_delta_outliers
    ME.MorphConformEngine._smooth_delta_outliers = mode_fn
    try:
        deltas = {k: v.copy() for k, v in init_deltas.items()}
        edit = set()
        for sname in to_synth:
            cd = eng.conform_single_slider_delta(sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, sname, is_body=False)
            if np.max(np.abs(cd)) > 1e-5:
                deltas[sname] = cd
                edit.add(sname)
        for sname, ex_d in to_upgrade:
            deltas[sname] = eng.conform_single_slider_delta(
                sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, sname, existing_delta=ex_d, is_body=False
            )
            edit.add(sname)
        if Config.STRETCH_LIMIT_RATIO > 0:
            for sname in sorted(edit):
                nd, ch = ME.limit_delta_stretch(sg.verts, sg.topo, deltas[sname], Config.STRETCH_LIMIT_RATIO, binding=sg.binding)
                if ch:
                    deltas[sname] = nd
        ver, seen = {}, {}
        Converter.run_stress_rounds(eng, sg, deltas, edit, stress_poses, ver, seen)
        pr = max(4.5, 2.5 * Config.STRETCH_LIMIT_RATIO) if Config.STRETCH_LIMIT_RATIO > 0 else 0.0
        if pr > 0:
            touched = False
            for pose in stress_poses:
                mods = ME.limit_pose_stretch(
                    sg.verts, sg.topo, deltas, edit, pose["weights"], pr, binding=sg.binding, target_sliders=pose["targets"]
                )
                for s in mods:
                    ver[s] = ver.get(s, 0) + 1
                    touched = True
            if touched:
                Converter.run_stress_rounds(eng, sg, deltas, edit, stress_poses, ver, seen)
        return deltas
    finally:
        ME.MorphConformEngine._smooth_delta_outliers = orig_fn


def _make_smoother(kind, capture=None):
    def _smooth(self, delta, topo, knot_mask=None, iters=2, armor_verts=None, binding=None, body_surf=None):
        if topo is None or topo.get("adj_norm") is None or len(delta) == 0:
            return delta
        A = topo["adj_norm"]
        has_nbr = topo["deg"] > 0
        if not np.any(has_nbr):
            return delta
        avg_e = topo["avg_edge_len"]
        thresh = np.maximum(0.60, np.minimum(1.80, 0.80 * avg_e))

        sd_ctx = None
        if armor_verts is not None and binding is not None and len(armor_verts) == len(delta):
            base_off, bound_norms, sd_init, rsd, max_v_e = _compute_sd_ctx(
                self, delta, topo, armor_verts, binding, body_surf
            )
            base_ok = (sd_init > 0.06) & (rsd > 0.06)
            guard = (max_v_e >= 3.0) & base_ok
            sd_floor = np.minimum(sd_init, np.minimum(rsd, 0.06))
            sd_ctx = (base_off, bound_norms, sd_init, rsd, max_v_e, sd_floor, guard)

        out = delta.copy()
        for it in range(iters):
            nb_mean = A @ out
            dev = np.linalg.norm(out - nb_mean, axis=1)
            mask = has_nbr & (dev > thresh)
            if knot_mask is not None:
                mask &= (~knot_mask)
            if not np.any(mask):
                break
            if kind == "h9b":
                if capture is not None and sd_ctx is not None:
                    base_off, bound_norms, sd_init, rsd, max_v_e, sd_floor, guard = sd_ctx
                    capture.append((it, mask.copy(), out.copy(), nb_mean.copy(), sd_init, rsd, max_v_e, base_off, bound_norms))
                out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
            elif kind == "c3m_06_norm" and sd_ctx is not None:
                base_off, bound_norms, sd_init, rsd, max_v_e, sd_floor, guard = sd_ctx
                m_idx = np.where(mask)[0]
                g = guard[m_idx]
                if np.any(g):
                    gi = m_idx[g]
                    bn = bound_norms[gi]
                    sd_cur = np.einsum("ij,ij->i", base_off[gi] + out[gi], bn)
                    step = 0.5 * (nb_mean[gi] - out[gi])
                    step_n = np.einsum("ij,ij->i", step, bn)
                    step_t = step - step_n[:, None] * bn
                    min_sn = np.minimum(0.0, sd_floor[gi] - sd_cur)
                    step_n = np.where(step_n < min_sn, min_sn, step_n)
                    out[gi] += step_t + step_n[:, None] * bn
                if np.any(~g):
                    ng = m_idx[~g]
                    out[ng] = 0.5 * out[ng] + 0.5 * nb_mean[ng]
            else:
                out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
        return out

    return _smooth


def _inspect_vertex_neighbors(eng, sg, slider_name, v_list, body_surf):
    ref_delta = eng.ref.slider_deltas.get(slider_name)
    if ref_delta is None:
        return
    morphed_body_norms = body_surf[1] if body_surf is not None else eng.ref.base_normals
    base_delta = eng._transport_binding_delta(sg.binding, ref_delta, morphed_body_norms)
    for z_idx, alpha, seed_mask in sg.binding["extremity_zones"]:
        rim_mean = np.mean(ref_delta[seed_mask], axis=0)
        base_delta[z_idx] = (1.0 - alpha[:, None]) * base_delta[z_idx] + alpha[:, None] * rim_mean
    if sg.topo is not None and np.any(sg.binding["is_floating"]):
        fm = sg.binding["is_floating"] & (np.linalg.norm(base_delta, axis=1) >= 1e-4)
        if np.any(fm):
            base_delta = ME.smooth_deltas_cohesive(base_delta, sg.topo, mask=fm, iterations=2, factor=0.45)

    base_off, bound_norms, sd_init, rsd, max_v_e = _compute_sd_ctx(eng, base_delta, sg.topo, sg.verts, sg.binding, body_surf)
    A = sg.topo["adj_norm"]
    avg_e = sg.topo["avg_edge_len"]
    thresh = np.maximum(0.60, np.minimum(1.80, 0.80 * avg_e))
    eu, ev = sg.topo["edges_u"], sg.topo["edges_v"]

    out_h9b = base_delta.copy()
    for it in range(2):
        nb = A @ out_h9b
        dev = np.linalg.norm(out_h9b - nb, axis=1)
        mask = (sg.topo["deg"] > 0) & (dev > thresh)
        km = eng._get_cleav_knot_mask(sg.verts, sg.topo)
        if km is not None:
            mask &= (~km)
        print(f"  [Pre-push '{slider_name}' it={it}]")
        for v in v_list:
            nbrs = sorted(set(ev[eu == v].tolist() + eu[ev == v].tolist()))
            sd_v = float(np.dot(base_off[v] + out_h9b[v], bound_norms[v]))
            sd_nb_v = float(np.dot(base_off[v] + nb[v], bound_norms[v]))
            nbr_info = [(j, round(float(sd_init[j]), 2), round(float(rsd[j]), 2), round(float(max_v_e[j]), 2), round(float(np.linalg.norm(out_h9b[j])), 1)) for j in nbrs]
            print(f"    v={v} trig={bool(mask[v])} dev={dev[v]:.2f} thr={thresh[v]:.2f} rsd={rsd[v]:+.2f} sdv={sd_v:+.2f} sd_nb={sd_nb_v:+.2f} |out|={np.linalg.norm(out_h9b[v]):.1f} |nb|={np.linalg.norm(nb[v]):.1f}")
            print(f"      nbrs(id, sdi, rsd, mve, |d|): {nbr_info}")
        if not np.any(mask):
            break
        out_h9b[mask] = 0.5 * out_h9b[mask] + 0.5 * nb[mask]


def main():
    ref = ME.ReferenceSliderLibrary(Config.REF_BODY_OSP_PATH, Config.REF_SLIDERSET_NAME)
    eng = ME.MorphConformEngine(ref)
    stress_poses = Converter.resolve_stress_poses(Config.STRESS_PRESETS)
    base_defs = Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
    eval_poses = {}
    for b in base_defs:
        w = dict(b["base_weights"])
        for k, v in b["ww_weights"].items():
            nv = w.get(k, 0.0) + float(v)
            if abs(nv) > 1e-6:
                w[k] = nv
            elif k in w:
                del w[k]
        eval_poses[b["name"]] = w
    eval_poses["SSBBW3"] = {"SSBBW3 body": 1.0}

    rest_surf = Metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    body_surfs = {}
    for pk, pw in eval_poses.items():
        bp = ref.base_verts + ME.stack_weighted_deltas(ref.body_eval_deltas, pw, ref.base_verts)
        body_surfs[pk] = Metrics.prepare_body_surface(bp, ref.base_tri_arr)

    needed = {s for s in ref.slider_deltas if not Config.should_ignore_slider(s)}
    for p in stress_poses:
        needed.update(s for s in p["weights"] if not Config.should_ignore_slider(s))
    for pw in eval_poses.values():
        needed.update(s for s in pw if not Config.should_ignore_slider(s))

    with open(os.path.join(REPO_ROOT, ".dv_bench", "test_pack.json"), "r", encoding="utf-8") as f:
        pack = json.load(f)
    osp_by_base = {os.path.basename(e["path"]): e for e in pack["osps"]}

    loaded_shapes = []
    for osp_name, want_shapes in TARGET_SPECS:
        e = osp_by_base[osp_name]
        p = e["path"]
        sd = os.path.join(p.replace("\\", "/").split("/CalienteTools/")[0], "CalienteTools", "BodySlide", "ShapeData")
        for ss in Common.parse_xml_safe(p).getroot().findall("SliderSet"):
            if e.get("slidersets") and ss.get("name") not in e["slidersets"]:
                continue
            df, sf = ss.findtext("DataFolder"), ss.findtext("SourceFile")
            nif = os.path.join(sd, df, sf)
            smap = {s.name: s for s in ME.pynifly.NifFile(nif).shapes}
            existing_sliders = {sl.get("name"): sl for sl in ss.findall("Slider")}
            osd_cache = {}
            for sh in ss.findall("Shape"):
                tn, sn = sh.get("target"), sh.text
                if tn not in want_shapes and sn not in want_shapes:
                    continue
                if sn not in smap:
                    continue
                v, n, tr, xf = ME.extract_shape_data(smap[sn], ref_tree=ref.base_tree)
                if len(v) == 0 or ME.is_reference_body_shape(v, ref.base_tree):
                    continue
                topo = ME.build_mesh_topology(v, n, tr)
                binding = eng.compute_armor_binding(v, n, tr)
                sg = Converter.ShapeGeom(v, n, tr, topo, binding, False, xf)
                init_deltas, to_synth, to_upgrade = {}, [], []
                for sname in sorted(needed | set(existing_sliders)):
                    if Config.should_ignore_slider(sname):
                        continue
                    sl_el = existing_sliders.get(sname)
                    in_ref = sname in ref.slider_deltas
                    if sl_el is None:
                        if in_ref:
                            to_synth.append(sname)
                        continue
                    inv = sl_el.get("invert", "false").lower() == "true"
                    d_el = next((d for d in sl_el.findall("Data") if d.get("target") == tn and d.text), None)
                    if d_el is None:
                        if in_ref and not inv:
                            to_synth.append(sname)
                        continue
                    osd_file, blk = d_el.text.strip().replace("/", "\\").rsplit("\\", 1)
                    osd_p = os.path.join(sd, df, osd_file)
                    if osd_p not in osd_cache:
                        osd_cache[osd_p] = ME.read_osd(osd_p)[1] if os.path.exists(osd_p) else {}
                    if blk not in osd_cache[osd_p]:
                        if in_ref and not inv:
                            to_synth.append(sname)
                        continue
                    idx, dlt = osd_cache[osd_p][blk]
                    dense = ME.apply_xf_deltas(ME.dense_delta_from_osd_block(len(v), idx, dlt), xf)
                    if inv:
                        init_deltas[sname] = -dense
                    elif Config.PATCH_EXISTING_SLIDERS and in_ref and Converter.should_upgrade_existing_slider(sname):
                        to_upgrade.append((sname, dense))
                    else:
                        init_deltas[sname] = dense
                loaded_shapes.append((f"{osp_name.split('.')[0]}/{tn}", sg, init_deltas, to_synth, to_upgrade))

    ssbbw3_surf = eng._get_morph_body("SSBBW3 body", include_tri_tree=False)
    for label, sg, init_deltas, to_synth, to_upgrade in loaded_shapes:
        print(f"\n=== {label} (v={len(sg.verts)}, ae_med={np.median(sg.topo['avg_edge_len']):.2f}) ===")
        d_h9b = _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, _make_smoother("h9b"))
        d_c3m = _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, _make_smoother("c3m_06_norm"))
        for pk in ("BustierXL", "PlusOnBaphomet", "SSBBW3"):
            pw = eval_poses[pk]
            p_h9b = sg.verts + ME.stack_weighted_deltas(d_h9b, pw, sg.verts)
            p_c3m = sg.verts + ME.stack_weighted_deltas(d_c3m, pw, sg.verts)
            s_h9b, _ = Metrics.score_shape_across_poses(sg.verts, sg.tris, {pk: p_h9b}, rest_surf, {pk: body_surfs[pk]}, eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True)
            s_c3m, _ = Metrics.score_shape_across_poses(sg.verts, sg.tris, {pk: p_c3m}, rest_surf, {pk: body_surfs[pk]}, eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True)
            print(f"  {pk:<15} h9b={s_h9b[0].pen_confirmed}/{s_h9b[0].body_poke}/{s_h9b[0].spike_verts}/{s_h9b[0].crush}/{s_h9b[0].fold_tris}/{s_h9b[0].pen_max:.2f}  c3m={s_c3m[0].pen_confirmed}/{s_c3m[0].body_poke}/{s_c3m[0].spike_verts}/{s_c3m[0].crush}/{s_c3m[0].fold_tris}/{s_c3m[0].pen_max:.2f}")

        if "Tas 1 back" in label:
            v_check = [18, 19, 148] if len(sg.verts) > 150 else [18, 19]
            _inspect_vertex_neighbors(eng, sg, "SSBBW3 body", v_check, ssbbw3_surf)
        elif "Tas 2" in label:
            _inspect_vertex_neighbors(eng, sg, "SSBBW3 body", [490, 487, 485], ssbbw3_surf)
        elif "T1-strap" in label:
            _inspect_vertex_neighbors(eng, sg, "SSBBW3 body", [21, 60, 13], ssbbw3_surf)


if __name__ == "__main__":
    main()
