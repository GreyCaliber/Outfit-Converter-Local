"""
Debug probes for one outfit. Replaces InspectT3, InspectShape, TraceStress, FinderCentershape,
TestCrossoverfix, TraceClamping, InspectTriVertices, Inspect Stack Sliders, CheckMidlineSeam, Compare Visual.
Usage: py -3 Debug.py <command> [sliderset_or_filter]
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
    is_reference_body_shape, ReferenceSliderLibrary, MorphConformEngine,
)

MODS = r"D:\Modlists\JOJ\mods"
ORIG = rf"{MODS}\TAWOBA Replacer (3BA)"
NS = rf"{MODS}\[NoDelete] DV TAWOBA Replacer (3BA) NoStress"
CONV = rf"{MODS}\[NoDelete] DV TAWOBA Replacer (3BA)"
SSET = "Bikini Replacer - Blades Armor (3BA)"
TRACE_WATCH = {"T3 Base": 524}
VERTS = [532, 534, 537, 1495, 1496, 1500]
SHAPE_TRACK = (("T2", 61), ("T3 Base", 524), ("Abs 1", 191), ("Abs 1 main", 189))
r2 = lambda v, n=2: tuple(round(float(x), n) for x in v)


# ---------------------------------------------------------------- shared helpers
def find_sset(mod):
    root = os.path.join(mod, "CalienteTools", "BodySlide")
    for dp, _, fns in os.walk(os.path.join(root, "SliderSets")):
        for fn in fns:
            if fn.lower().endswith(".osp"):
                for ss in parse_xml_safe(os.path.join(dp, fn)).getroot().findall("SliderSet"):
                    if ss.get("name") == SSET:
                        return ss, os.path.join(root, "ShapeData")
    return None


def list_ssets(mod, query=""):
    sets_dir = os.path.join(mod, "CalienteTools", "BodySlide", "SliderSets")
    q = query.strip().lower()
    hits = []
    for dp, _, fns in os.walk(sets_dir):
        for fn in sorted(fns):
            if not fn.lower().endswith(".osp"):
                continue
            full = os.path.join(dp, fn)
            rel = os.path.relpath(full, sets_dir)
            for ss in parse_xml_safe(full).getroot().findall("SliderSet"):
                name = ss.get("name", "")
                if not q or q in name.lower() or q in rel.lower():
                    hits.append((rel, name))
    return hits


def osd_deltas(sset, sd, t_name, n, xf, only=None, cache=None):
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
        t = next(s.get("target") for s in self.sets["C"][0].findall("Shape") if s.text == s_name)
        return (*extract_shape_data(self.smap[s_name], ref_tree=self.ref.base_tree), t)

    def metrics(self, key, verts, tris, t, xf):
        s = self.sets[key]
        return analyze_shape(verts, tris, osd_deltas(s[0], s[1], t, len(verts), xf, self.w), self.w) if s else None


def strap_mask(engine, verts, topo):
    m = np.zeros(len(verts), dtype=bool)
    km = engine._get_cleav_knot_mask(verts, topo)
    rm = engine._get_cleav_ribbon_mask(verts, topo)
    if km is not None:
        m |= km
    if rm is not None:
        m |= rm
    return m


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


# ---------------------------------------------------------------- t3
def cmd_t3(c):
    verts, norms, tris, xf, t = c.shape("T3 Base")
    topo = build_mesh_topology(verts, norms, tris)
    in_strap = strap_mask(c.engine, verts, topo)
    mo, mn, mc = (c.metrics(k, verts, tris, t, xf) for k in "ONC")
    mid = (np.abs(verts[:, 0]) < 4.0) & (verts[:, 1] > 1.5)
    zr = lambda m, im: f"[{m['posed'][im,2].min():.1f},{m['posed'][im,2].max():.1f}]" if m else "N/A"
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
                    deltas[name] = ex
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


# ---------------------------------------------------------------- visual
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


# ---------------------------------------------------------------- clamp verification
def cmd_clamp(c):
    """Verify if midline X-clamping is actively altering/pinching vertices on this outfit."""
    if not c.sets["C"]:
        print(f"[!] SliderSet {SSET!r} not found in CONV ({CONV})")
        return
    osd_cache = {}
    ss_c, sd_c = c.sets["C"]
    ss_o, sd_o = c.sets["O"] if c.sets["O"] else (None, None)
    orig_targets = {sh.text: sh.get("target") for sh in ss_o.findall("Shape")} if ss_o is not None else {}

    print(f"\n=== Midline X-Clamp Verification (100w HyperBody): {SSET} ===")
    for sh in ss_c.findall("Shape"):
        t, s = sh.get("target"), sh.text
        if s not in c.smap:
            continue
        verts, norms, tris, xf = extract_shape_data(c.smap[s], ref_tree=c.ref.base_tree)
        if len(verts) == 0 or Config.is_body_part_name(t, s) or is_reference_body_shape(verts, c.ref.base_tree):
            continue

        mid = (
            (np.abs(verts[:, 0]) < 2.0)
            & (verts[:, 1] > 1.5)
            & (verts[:, 2] >= c.ref.chest_z_min - 4.0)
            & (verts[:, 2] <= c.ref.chest_z_max + 2.0)
        )
        if not mid.any():
            continue

        topo = build_mesh_topology(verts, norms, tris)
        knot_exempt = c.engine._get_cleav_knot_mask(verts, topo)
        in_strap = strap_mask(c.engine, verts, topo)
        d_c = osd_deltas(ss_c, sd_c, t, len(verts), xf, only=c.w, cache=osd_cache)
        wrap_exempt = c.engine._get_wrap_mask(verts, d_c)

        # Pose in Converted
        stack_c = stack_weighted_deltas(d_c, c.w, verts)
        pos_c = verts + stack_c

        # Pose in Original
        t_o = orig_targets.get(s, t)
        if ss_o is not None:
            d_o = osd_deltas(ss_o, sd_o, t_o, len(verts), xf, only=c.w, cache=osd_cache)
            stack_o = stack_weighted_deltas(d_o, c.w, verts)
            pos_o = verts + stack_o
        else:
            pos_o = None

        # Check clamp conditions
        front = c.engine._front_chest_mask(verts, x_limit=4.5)
        raw_front = front.copy()
        if knot_exempt is not None:
            front &= (~knot_exempt)
        if wrap_exempt is not None:
            front &= (~wrap_exempt)

        x_stack = pos_c[:, 0]
        left_x = front & (verts[:, 0] < -0.02) & (x_stack > 0.15 * verts[:, 0])
        right_x = front & (verts[:, 0] > 0.02) & (x_stack < 0.15 * verts[:, 0])
        clamped = left_x | right_x

        # What clamp would do if exemptions weren't there
        unexempt_left = raw_front & (verts[:, 0] < -0.02) & (x_stack > 0.15 * verts[:, 0])
        unexempt_right = raw_front & (verts[:, 0] > 0.02) & (x_stack < 0.15 * verts[:, 0])
        would_clamp = unexempt_left | unexempt_right

        m_idx = np.where(mid)[0]
        clamped_mid = [v for v in m_idx if clamped[v]]
        would_clamp_mid = [v for v in m_idx if would_clamp[v]]

        # Also find vertices where ConvX shifted significantly towards X=0 vs OrigX
        pinched_vs_orig = []
        if pos_o is not None:
            for v in m_idx:
                rx, ox, cx = verts[v, 0], pos_o[v, 0], pos_c[v, 0]
                # Shifted inwards towards 0 compared to original pose
                if abs(rx) > 0.05 and abs(cx) < abs(ox) - 0.10:
                    pinched_vs_orig.append(v)

        if not clamped_mid and not would_clamp_mid and not pinched_vs_orig:
            continue

        print(f"\n[{s}] total_verts={len(verts)} mid_verts={int(mid.sum())} "
              f"clamped_active={len(clamped_mid)} unexempt_would_clamp={len(would_clamp_mid)} "
              f"inward_pinched_vs_orig={len(pinched_vs_orig)} | "
              f"knot_ex={int(knot_exempt[mid].sum()) if knot_exempt is not None else 0} "
              f"wrap_ex={int(wrap_exempt[mid].sum())} strap_v={int(in_strap[mid].sum())}")

        candidates = list(dict.fromkeys(clamped_mid + would_clamp_mid[:4] + pinched_vs_orig[:4]))
        for v in candidates[:8]:
            rx = verts[v, 0]
            cx = pos_c[v, 0]
            ox_s = f"OrigX={pos_o[v, 0]:+.2f} " if pos_o is not None else ""
            limit = 0.15 * rx
            status = "CLAMPED_ACTIVE" if clamped[v] else ("BLOCKED_BY_EXEMPTION" if would_clamp[v] else "PINCHED_IN_MORPH")
            print(f"  v{v:<4} restX={rx:+.2f} restZ={verts[v,2]:.1f} | {ox_s}ConvX={cx:+.2f} "
                  f"clamp_limit={limit:+.2f} -> {status} (strap={bool(in_strap[v])}, knot={bool(knot_exempt[v]) if knot_exempt is not None else False})")


def cmd_list(_c=None, query=""):
    hits = list_ssets(ORIG, query)
    if not hits:
        print(f"No SliderSets matching {query!r} in {ORIG}")
        return
    for rel, name in hits:
        print(f"  {rel}: {name}")


CMDS = {
    "list": cmd_list, "t3": cmd_t3, "shape": cmd_shape, "trace": cmd_trace, "visual": cmd_visual, "clamp": cmd_clamp,
}


if __name__ == "__main__":
    cmd_name = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    arg2 = sys.argv[2] if len(sys.argv) > 2 else ""
    cmd = CMDS.get(cmd_name)
    try:
        if cmd_name == "list":
            cmd_list(query=arg2)
        elif cmd:
            if arg2:
                hits = list_ssets(ORIG, arg2)
                exact = [n for _, n in hits if n.lower() == arg2.lower()]
                if exact:
                    SSET = exact[0]
                elif hits:
                    SSET = hits[0][1]
                    if len(hits) > 1:
                        print(f"[i] Matched {len(hits)} SliderSets for {arg2!r}; using {SSET!r}")
                else:
                    raise ValueError(f"No SliderSet matching {arg2!r} in {ORIG}")
            cmd(Ctx())
        else:
            print(f"Usage: py -3 Debug.py <{' | '.join(CMDS)}> [sliderset_or_filter]")
    except Exception:
        import traceback
        traceback.print_exc()
    if not os.environ.get("DV_NO_PY_PAUSE"):
        input("\nPress ENTER to close...")