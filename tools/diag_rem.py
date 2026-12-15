"""
diag_rem.py — Inspects remaining Conf / Blw vertices after vector push on S1L, B4, Breastplate
Run: py -3 tools\diag_rem.py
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
import diag_ceiling as DC

WANT = {"S1L", "B4", "Breastplate (Bouncy)"}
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
pose_surfs = {
    pk: Metrics.prepare_body_surface(
        ref_lib.base_verts + MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, e["weights"], ref_lib.base_verts),
        ref_lib.base_tri_arr,
    )
    for pk, e in sched.items()
}

for item in osp_items:
    sd_dir = item["conv_shapedata"]
    for sset in parse_xml_safe(item["conv_osp"]).getroot().findall("SliderSet"):
        sname = sset.get("name", "?")
        if item["slidersets"] is not None and sname not in item["slidersets"]:
            continue
        df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
        nif = {s.name: s for s in MorphEngine.pynifly.NifFile(os.path.join(sd_dir, df, sf)).shapes}
        osd_cache = {}
        for sh in sset.findall("Shape"):
            tn, sn = sh.get("target"), sh.text
            if sn not in WANT or sn not in nif:
                continue
            v, n, t, xf = MorphEngine.extract_shape_data(nif[sn], ref_tree=ref_lib.base_tree)
            cd = Bench._read_osp_shape_deltas(sset, sd_dir, df, tn, len(v), xf, all_sliders, osd_cache)
            oracle = Metrics.build_rest_oracle(v, t, rest_surf, eps_rest=0.05)
            topo = MorphEngine.build_mesh_topology(v, n, t)
            bind = engine.compute_armor_binding(v, n, t, topo=topo)
            engine._ensure_active_charms(topo, bind)
            couples = engine._get_tube_couples(v, topo, bind, armor_normals=n)
            v_margin = np.clip(np.maximum(0.06, oracle["rest_signed"] + 0.12), 0.06, 0.46)

            for pk, ent in sched.items():
                p_conv = v + MorphEngine.stack_weighted_deltas(cd, ent["weights"], v)
                disp = np.zeros((len(v), 3), dtype=np.float64)
                for it in range(20):
                    blw, req_vec = DC._collect_vec_deficits(p_conv + disp, t, pose_surfs[pk], rest_surf, oracle, v_margin)
                    if blw == 0:
                        break
                    if couples is not None:
                        ci, co = couples
                        up = np.linalg.norm(req_vec[ci], axis=1) > np.linalg.norm(req_vec[co], axis=1) + 1e-4
                        req_vec[co[up]] = req_vec[ci[up]]
                    req_vec = MorphEngine.sync_seam_push(req_vec.astype(np.float32), topo).astype(np.float64)
                    new_disp = disp + req_vec
                    dl = np.linalg.norm(new_disp, axis=1)
                    over = dl > 12.0
                    if np.any(over):
                        new_disp[over] *= (12.0 / dl[over])[:, None]
                    step_max = float(np.max(np.linalg.norm(new_disp - disp, axis=1)))
                    disp = new_disp
                    if step_max < 1e-4:
                        break
                fin = p_conv + disp
                vq = Metrics.query_signed_distance(fin, pose_surfs[pk], eps=0.001)
                bad = oracle["vert_ok"] & (vq["signed_dist"] < v_margin - 1e-3) & (~vq["suspect"])
                bi = np.where(bad)[0]
                print(f"{sn} [{pk}] it={it+1} blw={blw} bad_v={len(bi)} max_disp={np.linalg.norm(disp,axis=1).max():.2f}")
                for idx in bi[:4]:
                    fn_hit = pose_surfs[pk].face_normals[vq["nearest_tri"][idx]]
                    _, rv = DC._collect_vec_deficits(fin, t, pose_surfs[pk], rest_surf, oracle, v_margin)
                    print(f"  v{idx}: rest={np.round(v[idx],1)} fin={np.round(fin[idx],1)} disp={np.linalg.norm(disp[idx]):.2f} sd={vq['signed_dist'][idx]:.2f} vm={v_margin[idx]:.2f} hit_fn={np.round(fn_hit,2)} next_req={np.round(rv[idx],2)} bz_rest={oracle['rest_body_z'][idx]:.1f} bz_hit={rest_surf.tri_centers[vq['nearest_tri'][idx],2]:.1f}")
                    break
                if len(bi) > 1:
                    for idx in bi[1:4]:
                        fn_hit = pose_surfs[pk].face_normals[vq["nearest_tri"][idx]]
                        print(f"  v{idx}: rest={np.round(v[idx],1)} fin={np.round(fin[idx],1)} disp={np.linalg.norm(disp[idx]):.2f} sd={vq['signed_dist'][idx]:.2f} hit_fn={np.round(fn_hit,2)} bz_rest={oracle['rest_body_z'][idx]:.1f} bz_hit={rest_surf.tri_centers[vq['nearest_tri'][idx],2]:.1f}")