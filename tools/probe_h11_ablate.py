import json
import os
import sys
import time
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
    ("Bikini Rep-Nordic Carved(3BA).osp", {"Tas 2"}),
    ("Bikini Rep-Imp Light(3BA).osp", {"T1-strap"}),
    ("Bikini Rep-Blades Armor(3BA).osp", {"G1"}),
]


def _make_smoother(mode):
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
        if mode != "h9b_unguarded" and armor_verts is not None and binding is not None and len(armor_verts) == len(delta):
            if body_surf is not None:
                morphed_body, morphed_norms = body_surf[0], body_surf[1]
                bound_pts = np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_body[binding["tri_vert_idx"]])
                bound_norms = ME.normalize_rows(
                    np.einsum("nk,nkj->nj", binding["tri_bary"], morphed_norms[binding["tri_vert_idx"]])
                )
                rest_bn = binding["bound_rest_norm"]
                norm_inv = np.einsum("ij,ij->i", bound_norms, rest_bn) < 0.20
                fwd = getattr(getattr(self, "ref", None), "fwd_dir", None)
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

            if mode == "coarse2_v1":
                guard = avg_e >= 2.0
                sd_floor = np.minimum(sd_init, rsd)
            elif mode == "coarse2_06":
                guard = (avg_e >= 2.0) & (sd_init > 0.06) & (rsd > 0.06)
                sd_floor = np.minimum(sd_init, np.minimum(rsd, 0.06))
            elif mode == "coarse2_targ":
                guard = (avg_e >= 2.0) & (sd_init > 0.06) & (rsd > 0.06)
                sd_floor = np.minimum(sd_init, np.minimum(rsd, binding["target_clearance"]))
            elif mode == "coarse3max_06":
                guard = (max_v_e >= 3.0) & (sd_init > 0.06) & (rsd > 0.06)
                sd_floor = np.minimum(sd_init, np.minimum(rsd, 0.06))
            elif mode == "coarse3max_targ":
                guard = (max_v_e >= 3.0) & (sd_init > 0.06) & (rsd > 0.06)
                sd_floor = np.minimum(sd_init, np.minimum(rsd, binding["target_clearance"]))
            elif mode == "coarse3max_v1":
                guard = max_v_e >= 3.0
                sd_floor = np.minimum(sd_init, rsd)
            else:
                raise ValueError(mode)
            sd_ctx = (base_off, bound_norms, sd_floor, guard)

        out = delta.copy()
        for _ in range(iters):
            nb_mean = A @ out
            dev = np.linalg.norm(out - nb_mean, axis=1)
            mask = has_nbr & (dev > thresh)
            if knot_mask is not None:
                mask &= (~knot_mask)
            if not np.any(mask):
                break
            if sd_ctx is not None:
                base_off, bound_norms, sd_floor, guard = sd_ctx
                m_idx = np.where(mask)[0]
                alpha = np.full(len(m_idx), 0.5, dtype=out.dtype)
                g = guard[m_idx]
                if np.any(g):
                    gi = m_idx[g]
                    sd_cur = np.einsum("ij,ij->i", base_off[gi] + out[gi], bound_norms[gi])
                    sd_nb = np.einsum("ij,ij->i", base_off[gi] + nb_mean[gi], bound_norms[gi])
                    drop = (sd_nb < sd_cur) & (0.5 * (sd_cur + sd_nb) < sd_floor[gi])
                    if np.any(drop):
                        a_g = alpha[g]
                        a_g[drop] = np.clip(
                            (sd_cur[drop] - sd_floor[gi][drop]) / np.maximum(sd_cur[drop] - sd_nb[drop], 1e-6),
                            0.0,
                            0.5,
                        )
                        alpha[g] = a_g
                keep = alpha > 1e-4
                if not np.any(keep):
                    break
                k_idx = m_idx[keep]
                a_k = alpha[keep][:, None]
                out[k_idx] = (1.0 - a_k) * out[k_idx] + a_k * nb_mean[k_idx]
            else:
                out[mask] = 0.5 * out[mask] + 0.5 * nb_mean[mask]
        return out

    return _smooth


def _fmt(sc):
    return f"{sc.pen_confirmed}/{sc.body_poke}/{sc.spike_verts}/{sc.crush}/{sc.fold_tris}/{sc.pen_max:.2f}"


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

    modes = ("h9b_unguarded", "coarse2_06", "coarse3max_06", "coarse3max_targ", "coarse3max_v1", "coarse2_v1")
    orig_fn = ME.MorphConformEngine._smooth_delta_outliers
    eu_map = {}
    for label, sg, *_ in loaded_shapes:
        eu_map[label] = Metrics.unique_edges(sg.tris)

    try:
        for label, sg, init_deltas, to_synth, to_upgrade in loaded_shapes:
            print(f"\n=== {label} (v={len(sg.verts)}, ae_med={np.median(sg.topo['avg_edge_len']):.2f}) ===")
            eu, ev = eu_map[label]
            for mode in modes:
                ME.MorphConformEngine._smooth_delta_outliers = _make_smoother(mode)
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

                posed_map = {pk: sg.verts + ME.stack_weighted_deltas(deltas, pw, sg.verts) for pk, pw in eval_poses.items()}
                scores, _ = Metrics.score_shape_across_poses(
                    sg.verts, sg.tris, posed_map, rest_surf, body_surfs, eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True
                )
                by_pk = {sc.pose_key: sc for sc in scores}
                print(
                    f"  {mode:<16} BXL={_fmt(by_pk['BustierXL']):<22} "
                    f"POB={_fmt(by_pk['PlusOnBaphomet']):<22} SSBBW3={_fmt(by_pk['SSBBW3'])}"
                )
                if "Tas 2" in label and mode in ("h9b_unguarded", "coarse2_v1", "coarse3max_targ"):
                    for pk in ("SSBBW3", "PlusOnBaphomet"):
                        sp = Metrics.compute_spikes(sg.verts, posed_map[pk], eu=eu, ev=ev)
                        s_idx = np.where(sp["spike_mask"])[0]
                        if len(s_idx):
                            top_v = s_idx[np.argsort(-sp["vert_dev"][s_idx])[:5]]
                            det = []
                            for vi in top_v:
                                ae_v = float(sg.topo["avg_edge_len"][vi])
                                nbrs = np.concatenate((ev[eu == vi], eu[ev == vi]))
                                movers = sorted(
                                    (
                                        (float(np.linalg.norm(float(w) * (deltas[sn][vi] - deltas[sn][nbrs].mean(axis=0)))), sn, float(w))
                                        for sn, w in eval_poses[pk].items()
                                        if sn in deltas and len(nbrs)
                                    ),
                                    reverse=True,
                                )[:2]
                                mstr = ",".join(f"{sn}:{m:.1f}" for m, sn, _ in movers)
                                det.append(f"v{vi}(ae={ae_v:.2f},dev={sp['vert_dev'][vi]:.1f},[{mstr}])")
                            print(f"    -> {pk} spikes ({len(s_idx)}): " + " ".join(det))
    finally:
        ME.MorphConformEngine._smooth_delta_outliers = orig_fn


if __name__ == "__main__":
    main()
