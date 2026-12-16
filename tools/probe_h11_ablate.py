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
    ("Bikini Rep-Nordic Carved(3BA).osp", {"Tas 1 back", "Tas 2"}),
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


def _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, eval_poses, mode_fn):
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


def _make_trace_smoother(trace_rows, guard_kind):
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
        if guard_kind != "h9b" and armor_verts is not None and binding is not None and len(armor_verts) == len(delta):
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
            if sd_ctx is not None:
                base_off, bound_norms, sd_init, rsd, max_v_e, sd_floor, guard = sd_ctx
                m_idx = np.where(mask)[0]
                g = guard[m_idx]
                if np.any(g):
                    gi = m_idx[g]
                    bn = bound_norms[gi]
                    sd_cur = np.einsum("ij,ij->i", base_off[gi] + out[gi], bn)
                    sd_nb = np.einsum("ij,ij->i", base_off[gi] + nb_mean[gi], bn)
                    step = 0.5 * (nb_mean[gi] - out[gi])
                    step_n = np.einsum("ij,ij->i", step, bn)
                    step_t = step - step_n[:, None] * bn
                    step_t_mag = np.linalg.norm(step_t, axis=1)
                    if guard_kind == "c3m_06_norm":
                        min_sn = np.minimum(0.0, sd_floor[gi] - sd_cur)
                        clamped = step_n < min_sn
                        for k in np.where(clamped)[0]:
                            v = int(gi[k])
                            trace_rows.append((
                                it, v, float(avg_e[v]), float(max_v_e[v]), float(rsd[v]),
                                float(sd_init[v]), float(sd_cur[k]), float(sd_nb[k]),
                                float(step_n[k]), float(step_t_mag[k]), float(dev[v]),
                                float(np.linalg.norm(out[v])), float(np.linalg.norm(nb_mean[v])),
                            ))
                        step_n = np.where(clamped, min_sn, step_n)
                        out[gi] += step_t + step_n[:, None] * bn
                    if np.any(~g):
                        ng = m_idx[~g]
                        out[ng] = 0.5 * out[ng] + 0.5 * nb_mean[ng]
                else:
                    out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
            else:
                # Also record h9b inversions!
                if armor_verts is not None and binding is not None and len(armor_verts) == len(delta):
                    base_off, bound_norms, sd_init, rsd, max_v_e = _compute_sd_ctx(
                        self, delta, topo, armor_verts, binding, body_surf
                    )
                    m_idx = np.where(mask)[0]
                    sd_after = np.einsum("ij,ij->i", base_off[m_idx] + 0.5 * (out[m_idx] + nb_mean[m_idx]), bound_norms[m_idx])
                    inv = (rsd[m_idx] > 0.06) & (sd_init[m_idx] > 0.06) & (sd_after < 0.0)
                    for k in np.where(inv)[0]:
                        v = int(m_idx[k])
                        step = 0.5 * (nb_mean[v] - out[v])
                        sn = float(np.dot(step, bound_norms[v]))
                        st = float(np.linalg.norm(step - sn * bound_norms[v]))
                        sd_nb = float(np.dot(base_off[v] + nb_mean[v], bound_norms[v]))
                        trace_rows.append((
                            it, v, float(avg_e[v]), float(max_v_e[v]), float(rsd[v]),
                            float(sd_init[v]), float(sd_after[k]), sd_nb,
                            sn, st, float(dev[v]),
                            float(np.linalg.norm(out[v])), float(np.linalg.norm(nb_mean[v])),
                        ))
                out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
        return out

    return _smooth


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

    for label, sg, init_deltas, to_synth, to_upgrade in loaded_shapes:
        print(f"\n==================== {label} (v={len(sg.verts)}, ae_med={np.median(sg.topo['avg_edge_len']):.2f}) ====================")
        rows_h9b = []
        d_h9b = _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, eval_poses, _make_trace_smoother(rows_h9b, "h9b"))
        rows_c3m = []
        d_c3m = _run_shape(eng, sg, init_deltas, to_synth, to_upgrade, stress_poses, eval_poses, _make_trace_smoother(rows_c3m, "c3m_06_norm"))

        print(f"  [h9b inversions (rsd>0.06 & sd_init>0.06 -> sd_after<0)]: total={len(rows_h9b)}")
        # Sort by most negative sd_after
        for r in sorted(rows_h9b, key=lambda x: x[6])[:10]:
            it, v, ae, mve, rsd, sdi, sda, sdnb, sn, st, dev, om, nm = r
            print(f"    it={it} v={v:<4} ae={ae:.2f} mve={mve:.2f} rsd={rsd:+.2f} sdi={sdi:+.2f}->sda={sda:+.2f} (sdnb={sdnb:+.2f}) sn={sn:+.2f} st={st:.2f} dev={dev:.2f} |out|={om:.2f} |nb|={nm:.2f}")

        # Show what sliders differ between d_h9b and d_c3m and which vertices changed!
        for pk in ("PlusOnBaphomet", "SSBBW3"):
            pw = eval_poses[pk]
            p_h9b = sg.verts + ME.stack_weighted_deltas(d_h9b, pw, sg.verts)
            p_c3m = sg.verts + ME.stack_weighted_deltas(d_c3m, pw, sg.verts)
            sc_h9b, _ = Metrics.score_shape_across_poses(sg.verts, sg.tris, {pk: p_h9b}, rest_surf, {pk: body_surfs[pk]}, eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True)
            sc_c3m, _ = Metrics.score_shape_across_poses(sg.verts, sg.tris, {pk: p_c3m}, rest_surf, {pk: body_surfs[pk]}, eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True)
            sp_h9b = Metrics.compute_spikes(sg.verts, p_h9b, tris=sg.tris, eu=sg.topo["edges_u"], ev=sg.topo["edges_v"])
            sp_c3m = Metrics.compute_spikes(sg.verts, p_c3m, tris=sg.tris, eu=sg.topo["edges_u"], ev=sg.topo["edges_v"])
            new_spk = np.where(sp_c3m["spike_mask"] & (~sp_h9b["spike_mask"]))[0]
            gone_spk = np.where(sp_h9b["spike_mask"] & (~sp_c3m["spike_mask"]))[0]
            print(f"  [{pk}] h9b={sc_h9b[0].pen_confirmed}/{sc_h9b[0].body_poke}/{sc_h9b[0].spike_verts}/{sc_h9b[0].crush}/{sc_h9b[0].fold_tris} vs c3m={sc_c3m[0].pen_confirmed}/{sc_c3m[0].body_poke}/{sc_c3m[0].spike_verts}/{sc_c3m[0].crush}/{sc_c3m[0].fold_tris}")
            if len(new_spk) > 0:
                print(f"    NEW spikes ({len(new_spk)}): {new_spk[:15].tolist()}")
                for v in new_spk[:5]:
                    contribs = []
                    for s, w in pw.items():
                        diff = np.linalg.norm(d_c3m.get(s, np.zeros_like(sg.verts))[v] - d_h9b.get(s, np.zeros_like(sg.verts))[v]) * abs(w)
                        if diff > 0.05:
                            contribs.append((s, w, diff))
                    contribs.sort(key=lambda x: -x[2])
                    print(f"      v={v} dev_h9b={sp_h9b['vert_dev'][v]:.2f}->c3m={sp_c3m['vert_dev'][v]:.2f} contribs={[(s, round(w,2), round(df,2)) for s,w,df in contribs[:5]]}")
            if len(gone_spk) > 0:
                print(f"    GONE spikes ({len(gone_spk)}): {gone_spk[:15].tolist()}")


if __name__ == "__main__":
    main()
