"""
Debug probes for one outfit. Replaces InspectT3, InspectShape, TraceStress, FinderCentershape,
TestCrossoverfix, TraceClamping, InspectTriVertices, Inspect Stack Sliders, CheckMidlineSeam, Compare Visual.
Usage: py -3 Debug.py <command> [sliderset_or_filter]

Also hosts the report-only distortion ranking that used to be FindBadShapes.py:
       py -3 Debug.py shapes <mod folder or .osp> [--compare ...] [--pose ...] [--obj <folder>] (see --help)
It poses every shape of a converted mod with one preset and ranks the shapes by smeared triangles,
crushed triangles and stretched edges (changes nothing).
"""
import argparse
import csv
import os
import sys
import traceback
from functools import cached_property
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import Config
import Converter
from Common import clean_path_arg, parse_xml_safe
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


# =========================================================================
# SHAPE DISTORTION REPORT (was FindBadShapes.py): Debug.py shapes ...
# =========================================================================
SMEAR_ANISO = 4.0           # a triangle stretched this many times more in one direction than the other (streaky texture)
CRUSH_MIN_SCALE = 0.2       # a triangle squeezed below this fraction of its size in one direction (bunched / folded cloth)
SPIKE_MIN_LEN = 4.0         # an edge longer than this many units AND ...
SPIKE_MIN_RATIO = 3.0       # ... more than this many times its rest length counts as stretched
BODY_NAME_PREFIXES = ("3bbb", "3ba", "cbbe", "body")


def unique_edges_from_tris(tris):
    e = np.concatenate((tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]))
    e.sort(axis=1)
    return np.unique(e, axis=0)


def tri_areas(p, tris):
    return 0.5 * np.linalg.norm(np.cross(p[tris[:, 1]] - p[tris[:, 0]], p[tris[:, 2]] - p[tris[:, 0]]), axis=1)


def tri_frames(p, tris):
    """Per-triangle 2D frame (3 vectors a,b,c): the triangle's edge e1 along x, e2 = (b, c) in that plane."""
    e1, e2 = p[tris[:, 1]] - p[tris[:, 0]], p[tris[:, 2]] - p[tris[:, 0]]
    l1 = np.maximum(np.linalg.norm(e1, axis=1), 1e-9)
    u = e1 / l1[:, None]
    b = np.einsum("ij,ij->i", e2, u)
    c = np.linalg.norm(e2 - b[:, None] * u, axis=1)
    return l1, b, c


def deformation_scales(verts, posed, tris):
    """
    Principal stretch factors (s_max, s_min) of every triangle from rest to posed. Uniform inflation (cloth
    simply getting bigger with the body) gives s_max == s_min; smearing gives s_max >> s_min.
    """
    a0, b0, c0 = tri_frames(verts, tris)
    a1, b1, c1 = tri_frames(posed, tris)
    c0 = np.maximum(c0, 1e-9)
    # F = Q1 * inverse(Q0) with Q = [[a, b], [0, c]]
    f00 = a1 / a0
    f01 = (b1 - f00 * b0) / c0
    f11 = c1 / c0
    s1 = f00 ** 2 + f01 ** 2 + f11 ** 2
    s2 = np.sqrt((f00 ** 2 + f01 ** 2 - f11 ** 2) ** 2 + 4 * (f01 * f11) ** 2)
    return np.sqrt((s1 + s2) / 2), np.sqrt(np.maximum((s1 - s2) / 2, 0.0))


def analyze_shape(verts, tris, deltas, weights):
    """
    verts (n,3), tris (m,3), deltas {slider: (n,3)}, weights {slider: weight}.
    Returns a dict of distortion metrics for the shape posed with those weights, or None if it has no triangles.
    """
    if len(tris) == 0 or len(verts) == 0:
        return None
    n = len(verts)
    stack = np.zeros_like(verts, dtype=np.float64)
    for s, w in weights.items():
        if s in deltas:
            stack += float(w) * deltas[s]
    posed = verts + stack

    ok = tri_areas(verts, tris) > 0.02
    s_max, s_min = deformation_scales(verts, posed, tris)
    aniso = np.where(ok, s_max / np.maximum(s_min, 1e-6), 1.0)
    smear = ok & (aniso > SMEAR_ANISO)
    crush = ok & (s_min < CRUSH_MIN_SCALE)
    stretched_tris = int(np.count_nonzero(smear))
    collapsed_tris = int(np.count_nonzero(crush))
    ratio = aniso

    eu, ev = unique_edges_from_tris(tris).T
    l0 = np.linalg.norm(verts[eu] - verts[ev], axis=1)
    l1 = np.linalg.norm(posed[eu] - posed[ev], axis=1)
    bad = (l1 > SPIKE_MIN_LEN) & (l1 > SPIKE_MIN_RATIO * np.maximum(l0, 0.25))
    out = {
        "verts": n, "tris": len(tris),
        "stretched_tris": stretched_tris, "collapsed_tris": collapsed_tris,
        "worst_tri_ratio": float(ratio.max()), "median_scale": float(np.median(s_max[ok])) if ok.any() else 1.0,
        "stretched_edges": int(np.count_nonzero(bad)),
        "worst_edge_stretch": float((l1 - l0)[bad].max()) if bad.any() else 0.0,
        "max_move": float(np.linalg.norm(stack, axis=1).max()),
        "posed": posed, "worst_vertex": None, "movers": [],
    }
    if bad.any() or stretched_tris or collapsed_tris:
        deg = np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n)
        nb_sum = np.zeros((n, 3))
        np.add.at(nb_sum, eu, stack[ev])
        np.add.at(nb_sum, ev, stack[eu])
        dev = np.linalg.norm(stack - nb_sum / np.maximum(deg, 1)[:, None], axis=1)
        touched = np.zeros(n, dtype=bool)
        if bad.any():
            touched[eu[bad]] = touched[ev[bad]] = True
        else:
            touched[tris[smear | crush].ravel()] = True
        v = int(np.argmax(np.where(touched, dev, -1.0)))
        nbrs = np.concatenate((ev[eu == v], eu[ev == v]))
        movers = []
        for s, w in weights.items():
            if s in deltas and len(nbrs):
                movers.append((float(np.linalg.norm(float(w) * (deltas[s][v] - deltas[s][nbrs].mean(axis=0)))), s, float(w)))
        movers.sort(reverse=True)
        out["worst_vertex"] = (v, tuple(float(x) for x in verts[v]))
        out["movers"] = movers[:3]
    return out


def looks_like_body(t_name, s_name, n_verts):
    from Config import is_body_part_name
    low = (s_name or t_name or "").lower()
    return is_body_part_name(t_name, s_name) or low.startswith(BODY_NAME_PREFIXES) or n_verts > 12000


def scan_mod(mod_dir, weights, only_osp=None, include_body=False):
    from MorphEngine import pynifly, extract_shape_data, read_osd, dense_delta_from_osd_block

    bs = os.path.join(mod_dir, "CalienteTools", "BodySlide")
    sets_dir, shapedata = os.path.join(bs, "SliderSets"), os.path.join(bs, "ShapeData")
    if not os.path.isdir(sets_dir):
        raise FileNotFoundError(f"No CalienteTools\\BodySlide\\SliderSets in '{mod_dir}'.")
    rows, objs = [], []
    for dirpath, _, filenames in os.walk(sets_dir):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".osp"):
                continue
            osp_path = os.path.join(dirpath, fn)
            if only_osp and not any(f.lower() in osp_path.lower() for f in only_osp):
                continue
            try:
                ssets = parse_xml_safe(osp_path).getroot().findall("SliderSet")
            except Exception as e:
                print(f"  [!] Could not parse {fn}: {e}")
                continue
            for sset in ssets:
                sname = sset.get("name", "?")
                df, sf = sset.findtext("DataFolder"), sset.findtext("SourceFile")
                if not df or not sf:
                    continue
                nif_path = os.path.join(shapedata, df, sf)
                if not os.path.exists(nif_path):
                    print(f"  [!] {sname}: missing NIF {nif_path}")
                    continue
                try:
                    shape_map = {s.name: s for s in pynifly.NifFile(nif_path).shapes}
                except Exception as e:
                    print(f"  [!] {sname}: could not read {sf}: {e}")
                    continue
                osd_cache = {}
                for sh in sset.findall("Shape"):
                    t_name, s_name = sh.get("target"), sh.text
                    shape = shape_map.get(s_name)
                    if shape is None:
                        continue
                    verts, _, tris, _ = extract_shape_data(shape)
                    if len(verts) == 0 or (not include_body and looks_like_body(t_name, s_name, len(verts))):
                        continue
                    deltas = {}
                    for sl in sset.findall("Slider"):
                        s_slider = sl.get("name")
                        if s_slider not in weights:
                            continue
                        inverted = sl.get("invert", "false").lower() == "true"
                        for d in sl.findall("Data"):
                            if d.get("target") != t_name or not d.text or "\\" not in d.text.strip().replace("/", "\\"):
                                continue
                            osd_file, block = d.text.strip().replace("/", "\\").rsplit("\\", 1)
                            path = os.path.join(shapedata, df, osd_file)
                            if path not in osd_cache:
                                osd_cache[path] = read_osd(path)[1] if os.path.exists(path) else {}
                            if block in osd_cache[path]:
                                idx, dlt = osd_cache[path][block]
                                dense = dense_delta_from_osd_block(len(verts), idx, dlt)
                                deltas[s_slider] = -dense if inverted else dense
                    m = analyze_shape(verts, tris, deltas, weights)
                    if m is None:
                        continue
                    m.update({"osp": os.path.relpath(osp_path, sets_dir), "sset": sname, "target": t_name, "shape": s_name})
                    rows.append(m)
                    objs.append((m, verts, tris))
    return rows, objs


def write_obj(path, posed, tris):
    with open(path, "w", encoding="utf-8") as f:
        for p in posed:
            f.write(f"v {p[0]:.5f} {p[1]:.5f} {p[2]:.5f}\n")
        for t in tris:
            f.write(f"f {t[0] + 1} {t[1] + 1} {t[2] + 1}\n")


def resolve_target(path, raw=False):
    """
    Accepts a mod folder OR a single .osp file (dropped from anywhere inside a mod).
    Returns (mod_dir, only_osp_filters). If the mod is an original (unprefixed) mod and its converted copy
    '<OUTPUT_PREFIX><name>' exists, the converted copy is analysed instead (unless raw=True).
    """
    from Config import MODS_DIR, OUTPUT_PREFIX
    path = clean_path_arg(path)
    osp_rel = None
    if os.path.isfile(path):
        if not path.lower().endswith(".osp"):
            raise ValueError(f"'{os.path.basename(path)}' is not a mod folder or .osp file.")
        probe = os.path.dirname(path)
        while probe and not os.path.isdir(os.path.join(probe, "CalienteTools", "BodySlide", "SliderSets")):
            parent = os.path.dirname(probe)
            if parent == probe:
                raise FileNotFoundError(f"Could not find the mod folder (CalienteTools\\BodySlide\\SliderSets) above '{path}'.")
            probe = parent
        mod_dir = probe
        osp_rel = os.path.relpath(path, os.path.join(mod_dir, "CalienteTools", "BodySlide", "SliderSets"))
    else:
        mod_dir = path
    name = os.path.basename(mod_dir)
    if not raw and not name.startswith(OUTPUT_PREFIX):
        converted = os.path.join(MODS_DIR or os.path.dirname(mod_dir), f"{OUTPUT_PREFIX}{name}")
        if os.path.isdir(os.path.join(converted, "CalienteTools", "BodySlide", "SliderSets")):
            print(f"[i] '{name}' is an original mod; analysing its converted copy '{os.path.basename(converted)}' instead.")
            mod_dir = converted
        else:
            print(f"[i] '{name}' has no converted copy '{OUTPUT_PREFIX}{name}'; analysing it as it is (original sliders only).")
    return mod_dir, ([osp_rel] if osp_rel else [])


def resolve_weights(args, mod_dir):
    import Converter
    from Config import STRESS_PRESETS
    if args.preset_xml:
        cfgs = [{"name": "custom", "preset_xml": args.preset_xml, "preset_name": args.preset_name, "size": "big"}]
        pose_name = "custom"
    else:
        cfgs, pose_name = STRESS_PRESETS, args.pose
    poses = {p["name"]: p for p in Converter.resolve_stress_poses(cfgs, input_mod_path=mod_dir)}
    if pose_name not in poses:
        raise KeyError(f"Pose '{pose_name}' not in STRESS_PRESETS ({', '.join(poses)}).")
    return pose_name, {k: v * args.scale for k, v in poses[pose_name]["weights"].items()}


def compare_report(rows_a, args, weights, osp_filter_a):
    """Side-by-side smear/crush counts of mod A (already scanned) against mod B, same pose, same OSPs."""
    folder_b, osp_filter_b = resolve_target(args.compare, raw=args.raw)
    print(f"\n[+] Comparing against '{os.path.basename(folder_b)}'")
    rows_b, _ = scan_mod(folder_b, weights, (args.only_osp + (osp_filter_a or osp_filter_b)) or None, args.include_body)
    b_by_key = {(r["sset"], r["target"]): r for r in rows_b}
    pairs = [(a, b_by_key[(a["sset"], a["target"])]) for a in rows_a if (a["sset"], a["target"]) in b_by_key]
    if not pairs:
        print("[!] No matching shapes between the two mods.")
        return
    ta = sum(a["stretched_tris"] + a["collapsed_tris"] for a, _ in pairs)
    tb = sum(b["stretched_tris"] + b["collapsed_tris"] for _, b in pairs)
    tt = sum(a["tris"] for a, _ in pairs)
    print(f"Total smeared+crushed triangles over {len(pairs)} shapes ({tt} tris): A = {ta} ({100 * ta / tt:.1f}%), B = {tb} ({100 * tb / tt:.1f}%)")
    pairs.sort(key=lambda ab: -((ab[0]["stretched_tris"] + ab[0]["collapsed_tris"]) - (ab[1]["stretched_tris"] + ab[1]["collapsed_tris"])))
    print(f"\nShapes where A is worse than B (A - B), top {min(args.top, len(pairs))}:")
    print(f"{'shape':<36}{'smearA':>8}{'smearB':>8}{'crushA':>8}{'crushB':>8}{'edgesA':>8}{'edgesB':>8}{'scaleA':>8}{'scaleB':>8}")
    for a, b in pairs[:args.top]:
        print(f"{(a['shape'] or a['target'])[:35]:<36}{a['stretched_tris']:>8}{b['stretched_tris']:>8}{a['collapsed_tris']:>8}{b['collapsed_tris']:>8}"
              f"{a['stretched_edges']:>8}{b['stretched_edges']:>8}{a['median_scale']:>8.2f}{b['median_scale']:>8.2f}")


def shapes_main(argv):
    ap = argparse.ArgumentParser(description="Rank outfit shapes by cloth distortion under a preset (report only)")
    ap.add_argument("folder", nargs="*", help="Mod folder or .osp file (the converted copy is used if you give the original). A second one = --compare")
    ap.add_argument("--compare-nostress", action="store_true", help="Compare against the '<converted name> NoStress' copy made by Converter.py --test-copy")
    ap.add_argument("--compare", default="", help="Second converted mod to compare against (A/B), e.g. a --no-stress conversion")
    ap.add_argument("--raw", action="store_true", help="Analyse the exact mod/OSP given without redirecting to its converted copy")
    ap.add_argument("--pose", default="HyperBody", help="Pose name from Config.STRESS_PRESETS (default HyperBody = winter-weight 1.2)")
    ap.add_argument("--preset-xml", default="", help="Use this preset file instead of a pose (name or path)")
    ap.add_argument("--preset-name", default="", help="Preset name inside --preset-xml")
    ap.add_argument("--scale", type=float, default=1.0, help="Multiply every weight (1.0 = 100%%)")
    ap.add_argument("--only-osp", action="append", default=[], help="Only OSPs whose path contains this (repeatable)")
    ap.add_argument("--top", type=int, default=15, help="How many shapes to list")
    ap.add_argument("--include-body", action="store_true", help="Also analyse body-like shapes")
    ap.add_argument("--csv", default="", help="Write every shape's metrics to this CSV")
    ap.add_argument("--obj", default="", help="Export the posed worst shapes as .obj files into this folder")
    args = ap.parse_args(argv)

    if len(args.folder) > 1 and not args.compare:
        args.compare = args.folder[1]
    raw = clean_path_arg(args.folder[0] if args.folder else input("Drop or paste a mod folder or .osp file: "))
    if not raw:
        return
    folder, osp_filter = resolve_target(raw, raw=args.raw)
    if args.compare_nostress:
        from Config import TEST_COPY_SUFFIX
        args.compare = folder + TEST_COPY_SUFFIX
        if not os.path.isdir(args.compare):
            raise FileNotFoundError(f"No test copy '{os.path.basename(args.compare)}' yet. Make it first (DV Tools mode 6 on the same .osp).")
    label, weights = resolve_weights(args, folder)
    print(f"\n[+] Posing '{os.path.basename(folder)}' with {label} x{args.scale:g} ({len(weights)} sliders)")
    rows, objs = scan_mod(folder, weights, (args.only_osp + osp_filter) or None, args.include_body)
    if not rows:
        print("[!] No shapes analysed.")
        return
    for r in rows:
        r["bad_tris"] = r["stretched_tris"] + r["collapsed_tris"]
        r["bad_frac"] = r["bad_tris"] / max(r["tris"], 1)
    rows.sort(key=lambda r: (-r["bad_frac"], -r["worst_edge_stretch"]))

    print(f"\nWorst {min(args.top, len(rows))} of {len(rows)} shapes. smearT = triangles stretched {SMEAR_ANISO:g}x+ more in one direction than the other "
          f"(streaky texture; plain inflation does NOT count), crushT = triangles squeezed under {CRUSH_MIN_SCALE:g}x in one direction (bunched cloth), "
          f"badEdges = edges {SPIKE_MIN_RATIO:g}x+ and {SPIKE_MIN_LEN:g}+ units longer than at rest, scale = typical size growth of the shape:")
    print(f"{'shape (Outfit Studio name)':<36}{'verts':>6}{'smearT':>8}{'crushT':>8}{'badEdges':>9}{'worstEdge':>10}{'maxMove':>8}{'scale':>7}")
    for r in rows[:args.top]:
        print(f"{(r['shape'] or r['target'])[:35]:<36}{r['verts']:>6}{r['stretched_tris']:>8}{r['collapsed_tris']:>8}"
              f"{r['stretched_edges']:>9}{r['worst_edge_stretch']:>10.1f}{r['max_move']:>8.1f}{r['median_scale']:>7.2f}")
        if r["worst_vertex"] and r["movers"]:
            v, (x, y, z) = r["worst_vertex"]
            print(f"    worst vertex v{v} at rest ({x:.1f},{y:.1f},{z:.1f}) in {r['sset']}; pulled apart from its neighbours by: "
                  + ", ".join(f"{s} x{w:.2f} = {m:.1f}" for m, s, w in r["movers"]))

    if args.compare:
        compare_report(rows, args, weights, osp_filter)

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["osp", "sliderset", "target", "shape", "verts", "tris", "smeared_tris", "crushed_tris", "stretched_edges", "worst_edge_stretch", "max_move"])
            for r in rows:
                wr.writerow([r["osp"], r["sset"], r["target"], r["shape"], r["verts"], r["tris"], r["stretched_tris"], r["collapsed_tris"],
                             r["stretched_edges"], round(r["worst_edge_stretch"], 2), round(r["max_move"], 2)])
        print(f"\n[+] CSV written: {args.csv}")
    if args.obj:
        os.makedirs(args.obj, exist_ok=True)
        keep = {id(r) for r in rows[:args.top]}
        for m, verts, tris in objs:
            if id(m) in keep:
                safe = "".join(c if c.isalnum() or c in " -_()" else "_" for c in f"{m['sset']} - {m['shape']}")
                write_obj(os.path.join(args.obj, safe + ".obj"), m["posed"], tris)
        print(f"[+] Posed .obj files written to: {args.obj}")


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
    if len(sys.argv) > 1 and sys.argv[1].lower() == "shapes":
        try:
            shapes_main(sys.argv[2:])
        except Exception:
            traceback.print_exc()
        if len(sys.argv) <= 2 and not os.environ.get("DV_NO_PY_PAUSE"):
            input("\nPress ENTER to close this window...")
        sys.exit(0)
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
            print(f"Usage: py -3 Debug.py <{' | '.join(CMDS)}> [sliderset_or_filter]\n       py -3 Debug.py shapes <mod folder or .osp> [options]  (--help for options)")
    except Exception:
        import traceback
        traceback.print_exc()
    if not os.environ.get("DV_NO_PY_PAUSE"):
        input("\nPress ENTER to close...")