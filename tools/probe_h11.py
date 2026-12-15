import json
import os
import sys
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

import Common
import Config
import MorphEngine as ME


def main():
    ref = ME.ReferenceSliderLibrary(Config.REF_BODY_OSP_PATH, Config.REF_SLIDERSET_NAME)
    eng = ME.MorphConformEngine(ref)
    with open(os.path.join(REPO_ROOT, ".dv_bench", "test_pack.json"), "r", encoding="utf-8") as f:
        pack = json.load(f)

    targets = ("Tas 1", "Tas1", "T3", "Tas 2", "G1", "T4")
    for e in pack["osps"]:
        p = e["path"]
        if not any(k in p for k in ("Steel P", "Nordic Carved", "Blades Armor", "Wench dress 4")):
            continue
        mod_root = p.replace("\\", "/").split("/CalienteTools/")[0]
        sd = os.path.join(mod_root, "CalienteTools", "BodySlide", "ShapeData")
        for ss in Common.parse_xml_safe(p).getroot().findall("SliderSet"):
            if e.get("slidersets") and ss.get("name") not in e["slidersets"]:
                continue
            df, sf = ss.findtext("DataFolder"), ss.findtext("SourceFile")
            nif = os.path.join(sd, df, sf)
            if not os.path.exists(nif):
                continue
            smap = {s.name: s for s in ME.pynifly.NifFile(nif).shapes}
            ex = {
                sh.get("target"): {
                    sl.get("name")
                    for sl in ss.findall("Slider")
                    if any(d.get("target") == sh.get("target") for d in sl.findall("Data"))
                }
                for sh in ss.findall("Shape")
            }
            for sh in ss.findall("Shape"):
                tn, sn = sh.get("target"), sh.text
                if sn not in smap:
                    continue
                if "Wench dress 4" not in p and not any(k in (tn or "") or k in (sn or "") for k in targets):
                    continue
                v, n, tr, _ = ME.extract_shape_data(smap[sn], ref_tree=ref.base_tree)
                if len(v) == 0 or ME.is_reference_body_shape(v, ref.base_tree) or Config.is_body_part_name(tn, sn):
                    continue
                topo = ME.build_mesh_topology(v, n, tr)
                b = eng.compute_armor_binding(v, n, tr)
                km = eng._get_cleav_knot_mask(v, topo)
                A = topo["adj_norm"]
                ae = topo["avg_edge_len"]
                th = np.maximum(0.60, np.minimum(1.80, 0.80 * ae))
                drops, blk = [], []
                blk_safe_sd = 0
                blk_tan_dom = 0
                for s, rd in ref.slider_deltas.items():
                    if Config.should_ignore_slider(s) or s in ex.get(tn, set()):
                        continue
                    bs = eng._get_morph_body(s, include_tri_tree=False) if s in ref.body_eval_deltas else None
                    bd = eng._transport_binding_delta(b, rd, bs[1] if bs is not None else ref.base_normals)
                    for zi, al, sm in b["extremity_zones"]:
                        bd[zi] = (1.0 - al[:, None]) * bd[zi] + al[:, None] * np.mean(rd[sm], axis=0)
                    if np.any(b["is_floating"]):
                        fm = b["is_floating"] & (np.linalg.norm(bd, axis=1) >= 1e-4)
                        if np.any(fm):
                            bd = ME.smooth_deltas_cohesive(bd, topo, mask=fm, iterations=2, factor=0.45)
                    nb = A @ bd
                    dev = np.linalg.norm(bd - nb, axis=1)
                    m = (topo["deg"] > 0) & (dev > th)
                    if km is not None:
                        m &= (~km)
                    if not np.any(m):
                        continue
                    bp = (
                        np.einsum("nk,nkj->nj", b["tri_bary"], bs[0][b["tri_vert_idx"]])
                        if bs is not None
                        else b["bound_base_pt"]
                    )
                    bn = (
                        ME.normalize_rows(np.einsum("nk,nkj->nj", b["tri_bary"], bs[1][b["tri_vert_idx"]]))
                        if bs is not None
                        else b["bound_rest_norm"]
                    )
                    bo = v - bp
                    mi = np.where(m)[0]
                    sc = np.einsum("ij,ij->i", bo[mi] + bd[mi], bn[mi])
                    sn_ = np.einsum("ij,ij->i", bo[mi] + nb[mi], bn[mi])
                    fl = np.minimum(sc, b["base_signed"][mi])
                    sm_ = 0.5 * (sc + sn_)
                    al = np.where(
                        (sn_ < sc) & (sm_ < fl),
                        np.clip((sc - fl) / np.maximum(sc - sn_, 1e-6), 0.0, 0.5),
                        0.5,
                    )
                    st = 0.5 * (nb[mi] - bd[mi])
                    nst = np.einsum("ij,ij->i", st, bn[mi])
                    tst = np.linalg.norm(st - nst[:, None] * bn[mi], axis=1)
                    for j, vi in enumerate(mi):
                        row = (
                            float(sc[j] - sn_[j]),
                            float(dev[vi]),
                            int(vi),
                            s,
                            float(ae[vi]),
                            float(b["base_signed"][vi]),
                            float(sc[j]),
                            float(sn_[j]),
                            float(sm_[j]),
                            float(nst[j]),
                            float(tst[j]),
                            float(al[j]),
                        )
                        if sc[j] > 0.05 and sm_[j] < 0.0:
                            drops.append(row)
                        if al[j] < 0.10:
                            blk.append((float(dev[vi]),) + row)
                            if sm_[j] >= 0.06:
                                blk_safe_sd += 1
                            if abs(float(tst[j])) > abs(float(nst[j])):
                                blk_tan_dom += 1
                drops.sort(reverse=True)
                blk.sort(reverse=True)
                print(
                    f"\n[{os.path.basename(p)} / {tn}] v={len(v)} ae_med={np.median(ae):.2f} "
                    f"neg_drops={len(drops)} blocked={len(blk)} (safe_sd={blk_safe_sd}, tan_dom={blk_tan_dom})"
                )
                for tag, arr in (("TO_NEG", drops[:3]), ("BLK", [x[1:] for x in blk[:4]])):
                    for r in arr:
                        print(
                            f"  {tag} v{r[2]}({r[3]}): ae={r[4]:.2f} rsd={r[5]:+.2f} "
                            f"sc={r[6]:+.2f} snb={r[7]:+.2f} mid={r[8]:+.2f} "
                            f"dev={r[1]:.2f} nst={r[9]:+.2f} tst={r[10]:.2f} al={r[11]:.2f}"
                        )


if __name__ == "__main__":
    main()
