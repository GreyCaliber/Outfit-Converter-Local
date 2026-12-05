"""
Debug probes for one outfit. Replaces InspectT3, InspectShape, TraceStress, FinderCentershape,
TestCrossoverfix, TraceClamping, InspectTriVertices, Inspect Stack Sliders, CheckMidlineSeam, Compare Visual.
Usage: py -3 Debug.py <command>   (commands listed on bad/no argument; edit the constants below)
"""
import os
import sys
from functools import cached_property
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import Config
import Converter
from Common import parse_xml_safe
from FindBadShapes import analyze_shape, deformation_scales, tri_areas
from MorphEngine import (
    pynifly, read_osd, dense_delta_from_osd_block, extract_shape_data, apply_xf_deltas,
    build_mesh_topology, stack_weighted_deltas, closest_points_on_triangles,
    ReferenceSliderLibrary, MorphConformEngine,
)

MODS = r"D:\Modlists\JOJ\mods"
ORIG = rf"{MODS}\TAWOBA Replacer (3BA)"
NS = rf"{MODS}\[NoDelete] DV TAWOBA Replacer (3BA) NoStress"
CONV = rf"{MODS}\[NoDelete] DV TAWOBA Replacer (3BA)"
SSET = "Bikini Replacer - Blades Armor (3BA)"
TRACE_WATCH = {"T3 Base": 524}   # shape name -> vertex; trace uses {"T3 Tie": 30, "Tas2-Backless": 1859, "G2": 426, "B2 String": 376}
VERTS = [532, 534, 537, 1495, 1496, 1500]   # for `verts`
SHAPE_TRACK = (("T2", 61), ("T3 Base", 524))
r2 = lambda v, n=2: tuple(round(float(x), n) for x in v)


# ---------------------------------------------------------------- shared helpers
def find_sset(mod):
    """(SliderSet element, ShapeData dir) or None if mod/set is missing."""
    root = os.path.join(mod, "CalienteTools", "BodySlide")
    for dp, _, fns in os.walk(os.path.join(root, "SliderSets")):
        for fn in fns:
            if fn.lower().endswith(".osp"):
                for ss in parse_xml_safe(os.path.join(dp, fn)).getroot().findall("SliderSet"):
                    if ss.get("name") == SSET:
                        return ss, os.path.join(root, "ShapeData")
    return None


def osd_deltas(sset, sd, t_name, n, xf, only=None, cache=None):
    """{slider: dense delta (xf applied, invert applied)} for one target. `only` limits sliders."""
    cache = {} if cache is None else cache
    df, out = sset.findtext("DataFolder"), {}
    for sl in sset.findall("Slider"):
        name = sl.get("name")
        if only is not None and name not in only:
            continue
        for d in sl.findall("Data"):
            txt = (d.text or "").strip().replace("/", "\\")
            if d.get("target") != t_name or "\\" not in txt:
                continue
            f, blk = txt.rsplit("\\", 1)
            full = os.path.join(sd, df, f)
            if full not in cache:
                cache[full] = read_osd(full)[1] if os.path.exists(full) else {}
            if blk in cache[full]:
                idx, dlt = cache[full][blk]
                dense = apply_xf_deltas(dense_delta_from_osd_block(n, idx, dlt), xf)
                out[name] = -dense if sl.get("invert", "false").lower() == "true" else dense
    return out


class Ctx:
    """Everything is lazy, so light commands (center, stack) don't load the reference body."""
    @cached_property
    def poses(self):
        return Converter.resolve_stress_poses(Config.STRESS_PRESETS, input_mod_path=ORIG)

    def weights(self, name="HyperBody"):
        return next(p["weights"] for p in self.poses if p["name"] == name)

    @cached_property
    def w(self):
        return self.weights()

    @cached_property
    def ref(self):
        return ReferenceSliderLibrary(Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME)

    @cached_property
    def engine(self):
        return MorphConformEngine(self.ref)

    @cached_property
    def sets(self):
        return {k: find_sset(m) for k, m in (("O", ORIG), ("N", NS), ("C", CONV))}

    @cached_property
    def smap(self):
        ss, sd = self.sets["O"]
        return {s.name: s for s in pynifly.NifFile(os.path.join(sd, ss.findtext("DataFolder"), ss.findtext("SourceFile"))).shapes}

    def shape(self, s_name):
        """verts, norms, tris, xf, target name (target taken from the converted set)."""
        t = next(s.get("target") for s in self.sets["C"][0].findall("Shape") if s.text == s_name)
        return (*extract_shape_data(self.smap[s_name], ref_tree=self.ref.base_tree), t)

    def metrics(self, key, verts, tris, t, xf):
        s = self.sets[key]
        return analyze_shape(verts, tris, osd_deltas(s[0], s[1], t, len(verts), xf, self.w), self.w) if s else None


def strap_mask(engine, verts, topo):
    m = np.zeros(len(verts), bool)
    for st in engine._build_cleav_straps(verts, topo):
        m[st[0]] = True
    return m


# ---------------------------------------------------------------- t3
def cmd_t3(c):
    verts, norms, tris, xf, t = c.shape("T3 Base")
    topo = build_mesh_topology(verts, norms, tris)
    in_strap = strap_mask(c.engine, verts, topo)
    mo, mn, mc = (c.metrics(k, verts, tris, t, xf) for k in "ONC")
    mid = (np.abs(verts[:, 0]) < 4.0) & (verts[:, 1] > 1.5)
    zr = lambda m, im: f"[{m['posed'][im,2].min():.1f},{m['posed'][im,2].max():.1f}]"
    print("\nT3 Base front center islands (|x|<4, y>1.5):")
    for isl in np.unique(topo["island_id"][mid]):
        full = topo["island_id"] == isl
        im, p = full & mid, verts[full]
        print(f"  isl={isl:<3} full={int(full.sum()):>4}v mid={int(im.sum()):>3}v strap={int(in_strap[full].sum()):>3} | "
              f"restX=[{p[:,0].min():.1f},{p[:,0].max():.1f}] Y=[{p[:,1].min():.1f},{p[:,1].max():.1f}] Z=[{p[:,2].min():.1f},{p[:,2].max():.1f}] | "
              f"O_Z={zr(mo, im)} NS_Z={zr(mn, im)} C_Z={zr(mc, im)} "
              f"C_Y=[{mc['posed'][im,1].min():.1f},{mc['posed'][im,1].max():.1f}]")
    aniso = lambda m: (lambda a, b: a / np.maximum(b, 1e-6))(*deformation_scales(verts, m["posed"], tris))
    ao, ac = aniso(mo), aniso(mc)
    mt = np.any(mid[tris], axis=1) & (tri_areas(verts, tris) > 0.02)
    print("\nWorst smeared center tris in T3 Base:")
    for ti in np.where(mt)[0][np.argsort(-ac[mt])[:6]]:
        vs = tris[ti]
        print(f"  tri={ti} verts={tuple(int(x) for x in vs)} isl={tuple(int(topo['island_id'][x]) for x in vs)} "
              f"anisoO={ao[ti]:.1f} -> anisoC={ac[ti]:.1f} | restX={[round(float(verts[x,0]),1) for x in vs]} "
              f"restZ={[round(float(verts[x,2]),1) for x in vs]} | C_Y={[round(float(mc['posed'][x,1]),1) for x in vs]} "
              f"C_Z={[round(float(mc['posed'][x,2]),1) for x in vs]}")


# ---------------------------------------------------------------- shape
def raw_inside_body(engine, posed, body_surf):
    _, mnorms, _, tv0, tv1, tv2, _, tfn, _, tree, *_ = body_surf
    _, ct = tree.query(posed, k=4)
    cp, bu, bv, bw = closest_points_on_triangles(posed, tv0[ct], tv1[ct], tv2[ct])
    diff = posed[:, None, :] - cp
    dist = np.linalg.norm(diff, axis=2)
    ti = engine.ref.base_tri_arr[ct]
    cn = mnorms[ti[:, :, 0]] * bu[..., None] + mnorms[ti[:, :, 1]] * bv[..., None] + mnorms[ti[:, :, 2]] * bw[..., None]
    nl = np.linalg.norm(cn, axis=2, keepdims=True)
    cn = np.divide(cn, nl, out=tfn[ct].copy(), where=nl > 1e-8)
    b, r = np.argmin(dist, axis=1), np.arange(len(posed))
    return np.einsum("ij,ij->i", diff[r, b], cn[r, b]), dist[r, b]


def cmd_shape(c):
    surf = c.engine._get_stress_pose_body("HyperBody", c.w)
    print("\n=== Shapes with center-chest verts (|x|<4, y>1.5, z in [88,102]) ===")
    for sh in c.sets["C"][0].findall("Shape"):
        t, s = sh.get("target"), sh.text
        if s not in c.smap:
            continue
        verts, _, tris, xf = extract_shape_data(c.smap[s], ref_tree=c.ref.base_tree)
        if len(verts) > 12000 or Config.is_body_part_name(t, s):
            continue
        mid = (np.abs(verts[:, 0]) < 4.0) & (verts[:, 1] > 1.5) & (verts[:, 2] >= 88.0) & (verts[:, 2] <= 102.0)
        if not mid.any():
            continue
        mo, mc = c.metrics("O", verts, tris, t, xf), c.metrics("C", verts, tris, t, xf)
        pc = mc["posed"][mid]
        sdist, d = raw_inside_body(c.engine, pc, surf)
        print(f"  {s:<24} midV={int(mid.sum()):>4} bur={int(np.sum((sdist < -0.05) & (d < 5.0))):>3} "
              f"midY=[{pc[:,1].min():.1f},{pc[:,1].max():.1f}] midZ=[{pc[:,2].min():.1f},{pc[:,2].max():.1f}] "
              f"maxDiff={np.linalg.norm(pc - mo['posed'][mid], axis=1).max():.1f} badEdgO/C={mo['stretched_edges']}/{mc['stretched_edges']}")
    for s, v in SHAPE_TRACK:
        verts, _, tris, xf, t = c.shape(s)
        D = {k: osd_deltas(c.sets[k][0], c.sets[k][1], t, len(verts), xf, c.w) if c.sets[k] else {} for k in "ONC"}
        print(f"\n=== {s} v{v} rest={r2(verts[v])} ===")
        for k, lbl in (("O", "Orig    "), ("N", "NoStress"), ("C", "Conv    ")):
            if D[k]:
                print(f"  {lbl} posed={r2(analyze_shape(verts, tris, D[k], c.w)['posed'][v])}")
        z, rows = np.zeros(3), []
        for sl, w in c.w.items():
            vo, vn, vc = (D[k][sl][v] if sl in D[k] else z for k in "ONC")
            rows.append((float(np.linalg.norm(float(w) * (vc - vo))), "ORIG" if sl in D["O"] else "INJ", sl, float(w), vo, vn, vc))
        for mag, tag, sl, w, vo, vn, vc in sorted(rows, key=lambda r: -r[0])[:8]:
            if mag < 0.2:
                break
            f = lambda a: f"({a[0]:+.2f},{a[1]:+.2f},{a[2]:+.2f})"
            print(f"  [{tag:<4}] {sl:<22} w={w:>5.2f} | O={f(vo)} NS={f(vn)} C={f(vc)}")


# ---------------------------------------------------------------- trace
def cmd_trace(c):
    eng, ref, hb = c.engine, c.ref, c.w
    needed = Converter.compute_needed_sliders(eng, c.poses, True)
    ss, sd = c.sets["O"]
    existing = {sl.get("name"): sl for sl in ss.findall("Slider")}
    cache = {}
    for sh in ss.findall("Shape"):
        t, s = sh.get("target"), sh.text
        if s not in TRACE_WATCH or s not in c.smap:
            continue
        vi = TRACE_WATCH[s]
        verts, norms, tris, xf = extract_shape_data(c.smap[s], ref_tree=ref.base_tree)
        topo = build_mesh_topology(verts, norms, tris)
        binding = eng.compute_armor_binding(verts, norms, tris)
        deltas, editable = {}, set()
        ex_all = osd_deltas(ss, sd, t, len(verts), xf, only=set(needed), cache=cache)
        for name in needed:
            in_ref = name in ref.slider_deltas
            if name not in existing:
                if in_ref:
                    d = eng.conform_single_slider_delta(verts, norms, tris, topo, binding, name)
                    if np.max(np.abs(d)) > 1e-5:
                        deltas[name] = d
                        editable.add(name)
            elif name in ex_all:
                ex = ex_all[name]
                if existing[name].get("invert", "false").lower() == "true":
                    deltas[name] = ex          # already negated by osd_deltas
                elif Config.PATCH_EXISTING_SLIDERS and in_ref and Config.should_upgrade_existing_slider(name):
                    deltas[name] = eng.conform_single_slider_delta(verts, norms, tris, topo, binding, name, existing_delta=ex)
                    editable.add(name)
                else:
                    deltas[name] = ex
        at = lambda w: verts[vi] + stack_weighted_deltas(deltas, w, verts)[vi]
        print(f"\n=== {s} v{vi} rest={r2(verts[vi])} ===\n  after NoStress: HyperBody_v={r2(at(hb))}")
        for rnd in range(2):
            for p in c.poses:
                prev, before = at(hb), at(p["weights"])
                eng.calibrate_stacked_stress_pose(verts, norms, tris, topo, binding, deltas, p["name"], p["weights"],
                                                  sorted(p["targets"] & editable),
                                                  min_weight=p.get("min_weight", Config.STRESS_TARGET_MIN_WEIGHT))
                after, ahb = at(p["weights"]), at(hb)
                if np.linalg.norm(ahb - prev) > 0.05 or np.linalg.norm(after - before) > 0.05:
                    mb = eng._get_stress_pose_body(p["name"], p["weights"])[0]
                    cl = mb[(np.abs(mb[:, 0]) < 2.5) & (mb[:, 2] >= 75.0) & (mb[:, 2] <= 100.0)]
                    print(f"  r{rnd} {p['name']:<18} pass={eng.last_pass_counts} poseV={r2(before,1)}->{r2(after,1)} "
                          f"(cleavYmax={float(cl[:,1].max()) if len(cl) else 0.0:.1f}) | HB_v={r2(ahb)}")


# ---------------------------------------------------------------- small probes
def cmd_center(c):
    print("\nShapes with verts at the center tie (rest |x|<2, y>2, z in [70,85]):\n")
    for sh in c.sets["O"][0].findall("Shape"):
        if sh.text not in c.smap:
            continue
        verts = extract_shape_data(c.smap[sh.text])[0]
        if len(verts) == 0:
            continue
        m = (np.abs(verts[:, 0]) < 2.0) & (verts[:, 1] > 2.0) & (verts[:, 2] >= 70.0) & (verts[:, 2] <= 85.0)
        if m.any():
            p = verts[m]
            print(f"  {sh.text:<28} : {int(m.sum()):>4} verts | X=[{p[:,0].min():.2f},{p[:,0].max():.2f}] "
                  f"Y=[{p[:,1].min():.2f},{p[:,1].max():.2f}] Z=[{p[:,2].min():.2f},{p[:,2].max():.2f}]")


def cmd_stack(c):
    hb, wob = c.weights(), c.weights("WinterOnBustierXL")
    rows = []
    for s, w2 in wob.items():
        w1 = hb.get(s, 0.0)
        if abs(w2) > 0.15:
            rows.append((w2 - w1, (w2 / w1) if abs(w1) > 0.05 else 99.0, s, w1, w2))
    print(f"\n{'Slider':<32} {'HyperBody':>10} {'WinterBustier':>14} {'Ratio (W/HB)':>14}\n" + "-" * 74)
    for _, ratio, s, w1, w2 in sorted(rows, key=lambda r: -r[0])[:30]:
        print(f"{s:<32} {w1:>10.2f} {w2:>14.2f} {(f'{ratio:.2f}x' if ratio < 90 else 'NEW'):>14}")


def cmd_verts(c):
    """Rest -> posed (orig/converted) plus strap/knot/seam/front-mask flags for VERTS on T3 Base."""
    verts, norms, tris, xf, t = c.shape("T3 Base")
    topo = build_mesh_topology(verts, norms, tris)
    strap, knot = strap_mask(c.engine, verts, topo), c.engine._get_cleav_knot_mask(verts, topo)
    front, seam = c.engine._front_chest_mask(verts, x_limit=4.5), topo["seam_flat_idx"]
    P = {k: verts + stack_weighted_deltas(osd_deltas(c.sets[k][0], c.sets[k][1], t, len(verts), xf, c.w), c.w, verts) for k in "OC"}
    print(f"\nVertices {VERTS} on T3 Base:\n")
    for v in VERTS:
        print(f"  v{v:<4} rest={r2(verts[v])} pOrig={r2(P['O'][v])} pConv={r2(P['C'][v])} | strap={strap[v]} "
              f"knot={bool(knot[v]) if knot is not None else False} front={front[v]} seam={seam is not None and v in seam}")


def cmd_crossover(c):
    verts, _, tris, xf, t = c.shape("T3 Base")
    d = osd_deltas(c.sets["O"][0], c.sets["O"][1], t, len(verts), xf, c.w)
    print(f"\nT3 Base has_wrap={any(((verts[:, 0] > 0.3) & (x[:, 0] < -0.5)).any() for x in d.values())}")
    smax, smin = deformation_scales(verts, verts + stack_weighted_deltas(d, c.w, verts), tris)
    an = smax / np.maximum(smin, 1e-6)
    for ti in (781, 2190):
        print(f"  tri {ti} aniso in Orig: {an[ti]:.2f}")


def cmd_seam(c):
    verts, norms, tris, _, _ = c.shape("T3 Base")
    topo = build_mesh_topology(verts, norms, tris)
    vm = np.where(np.abs(verts[:, 0]) < 0.05)[0]
    print(f"T3 Base: {len(verts)} verts, {len(vm)} near X=0")
    seam = topo["seam_flat_idx"]
    for i in vm:
        d = np.linalg.norm(verts[vm] - verts[i], axis=1)
        for j, dj in zip(vm[d < 1e-3], d[d < 1e-3]):
            if j > i:
                print(f"  Pair (v{i}[isl {topo['island_id'][i]}], v{j}[isl {topo['island_id'][j]}]): dist={dj:.5f}, "
                      f"dotNorm={float(norms[i] @ norms[j]):.3f}, in_seam_weld={seam is not None and i in seam and j in seam}")


def cmd_visual(c):
    for s in ("T3 Base", "T2", "Breastplate base"):
        verts, _, tris, xf, t = c.shape(s)
        pos = {k: verts + stack_weighted_deltas(osd_deltas(c.sets[k][0], c.sets[k][1], t, len(verts), xf, c.w), c.w, verts) for k in "OC"}
        m = (np.abs(verts[:, 0]) < 1.5) & (verts[:, 1] > 5.0) & (verts[:, 2] >= 90.0) & (verts[:, 2] <= 98.0)
        if not m.any():
            continue
        print(f"\n=== Shape: {s} ({int(m.sum())} center-knot verts) ===")
        for k, lbl in (("O", "ORIGINAL "), ("C", "CONVERTED")):
            p = pos[k][m]
            print(f"  {lbl} posed: Y=[{p[:,1].min():.1f}, {p[:,1].max():.1f}]  Z=[{p[:,2].min():.1f}, {p[:,2].max():.1f}]")
        dy, dz = pos["C"][m, 1] - pos["O"][m, 1], pos["C"][m, 2] - pos["O"][m, 2]
        print(f"  DIFFERENCE (Conv - Orig): Y overshoot = {dy.max():+.1f}, Z shift = {dz.min():+.1f} to {dz.max():+.1f}")


CMDS = {"t3": cmd_t3, "shape": cmd_shape, "trace": cmd_trace, "center": cmd_center, "stack": cmd_stack,
        "verts": cmd_verts, "crossover": cmd_crossover, "seam": cmd_seam, "visual": cmd_visual}


if __name__ == "__main__":
    cmd = CMDS.get(sys.argv[1].lower()) if len(sys.argv) > 1 else None
    try:
        if cmd:
            cmd(Ctx())
        else:
            print(f"Usage: py -3 Debug.py {' | '.join(CMDS)}")
    except Exception:
        import traceback
        traceback.print_exc()
    if not os.environ.get("DV_NO_PY_PAUSE"):
        input("\nPress ENTER to close...")