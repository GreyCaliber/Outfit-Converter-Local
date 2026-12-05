"""
TestBridge.py
Tests the engine's real bilateral cleavage bridge (MorphEngine.apply_cleavage_corridor_bridge)
on the summed original deltas: Blades bow & cords, Nordic Carved Abs 1/2/3 straps.
Report only; it calls the engine directly, so it cannot drift from what the converter does.
"""
import os
import sys
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import Debug
import MorphEngine as ME


def count_bad_edges(p, v, eu, ev):
    if len(eu) == 0:
        return 0
    l0 = np.linalg.norm(v[eu] - v[ev], axis=1)
    l1 = np.linalg.norm(p[eu] - p[ev], axis=1)
    return int(np.count_nonzero((l1 > 4.0) & (l1 > 3.0 * np.maximum(l0, 0.25))))


def run():
    target_sets = [
        ("Bikini Replacer - Nordic Carved Armor (3BA)", ("Abs 1 main", "Abs 2 main", "Abs 3 main", "T2 main", "T3")),
        ("Bikini Replacer - Blades Armor (3BA)", ("T2", "T3 Base")),
    ]

    for sset_name, shapes in target_sets:
        Debug.SSET = sset_name
        c = Debug.Ctx()
        ref = c.engine.ref
        ss_o, sd_o = c.sets["O"]
        ss_c, sd_c = c.sets["C"]
        ot = {sh.text: sh.get("target") for sh in ss_o.findall("Shape")}
        ct = {sh.text: sh.get("target") for sh in ss_c.findall("Shape")}

        print("\n=======================================================")
        print(f" {sset_name}")
        print("=======================================================")

        for s in shapes:
            if s not in c.smap or s not in ot or s not in ct:
                missing = [n for n, ok in (("shape", s in c.smap), ("orig set", s in ot), ("conv set", s in ct)) if not ok]
                print(f"[{s}] skipped: not found in {', '.join(missing)}")
                continue
            v, n, tr, xf = ME.extract_shape_data(c.smap[s], ref_tree=ref.base_tree)
            tp = ME.build_mesh_topology(v, n, tr)
            eu, ev = tp["edges_u"], tp["edges_v"]

            do = Debug.osd_deltas(ss_o, sd_o, ot[s], len(v), xf, c.w)
            dc = Debug.osd_deltas(ss_c, sd_c, ct[s], len(v), xf, c.w)

            st_o = ME.stack_weighted_deltas(do, c.w, v)
            st_c = ME.stack_weighted_deltas(dc, c.w, v)
            st_b = c.engine.apply_cleavage_corridor_bridge(v, st_o, tp)
            moved = int(np.count_nonzero(np.any(st_b != st_o, axis=1)))

            po = v + st_o
            pc = v + st_c
            pb = v + st_b

            mid = (np.abs(v[:, 0]) < 2.5) & (v[:, 1] > 2.0) & (v[:, 2] >= 75.0) & (v[:, 2] <= ref.chest_z_max)
            if not np.any(mid):
                print(f"[{s}] skipped: no mid-chest vertices")
                continue

            be_o = count_bad_edges(po, v, eu, ev)
            be_c = count_bad_edges(pc, v, eu, ev)
            be_b = count_bad_edges(pb, v, eu, ev)

            junc_m = mid & (v[:, 2] >= 88.0) & (v[:, 2] <= 93.0)
            yj_o = f"[{po[junc_m, 1].min():.1f}, {po[junc_m, 1].max():.1f}]" if np.any(junc_m) else "N/A"
            yj_c = f"[{pc[junc_m, 1].min():.1f}, {pc[junc_m, 1].max():.1f}]" if np.any(junc_m) else "N/A"
            yj_b = f"[{pb[junc_m, 1].min():.1f}, {pb[junc_m, 1].max():.1f}]" if np.any(junc_m) else "N/A"

            print(f"[{s}] (mid_verts={int(mid.sum())})  bridge_moved={moved}v")
            print(f"  Orig     : badEdges={be_o:<4} juncY={yj_o}")
            print(f"  Conv(Now): badEdges={be_c:<4} juncY={yj_c}")
            print(f"  Bridge   : badEdges={be_b:<4} juncY={yj_b}")


if __name__ == "__main__":
    run()