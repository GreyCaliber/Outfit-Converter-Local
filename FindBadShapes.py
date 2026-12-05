"""
Find Bad Shapes (report only, changes nothing)
==============================================
Poses every outfit shape of a converted mod (give it the mod folder, or drop a single .osp) with one preset (default: the 'HyperBody' pose from Config.STRESS_PRESETS,
i.e. your winter-weight 1.2 preset at 100%) and ranks the shapes by how badly the cloth is distorted:

  * smeared triangles   (stretched far more in one direction than the other -> streaky textures, over-stretched ribbons;
                         plain uniform growth with the body is NOT counted)
  * crushed triangles   (squeezed to a fraction of their size in one direction -> bunched-up, folded cloth)
  * stretched edges     (an edge many times longer than at rest = a vertex flung away from its neighbours)

For the worst vertex of each shape it prints the position and the sliders that fling it away from its neighbours.
The shape names are the ones you see in Outfit Studio's shape list.
Use --obj <folder> to also export the posed shapes as .obj files (open in Blender / Outfit Studio) for a visual check.
"""

import argparse
import csv
import os
import sys
import traceback

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from Common import clean_path_arg, parse_xml_safe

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


def main(argv):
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


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception:
        traceback.print_exc()
    if not sys.argv[1:] and not os.environ.get("DV_NO_PY_PAUSE"):
        input("\nPress ENTER to close this window...")