"""
Bench.py — Test Pack Runner, Independent Scorer, Preview Builder & Compare Gate
===============================================================================
Commands:
  py -3 Bench.py run [--mode fast|full] [--preview] [--enable-mo2] [--keep-converted]
  py -3 Bench.py scan [--target <mod_or_preview_dir>] [--mode fast|full]
  py -3 Bench.py compare [run_a] [run_b] [--json <out_path>]
  py -3 Bench.py accept <run_id_or_latest> --human-confirm
  py -3 Bench.py add <path_to_osp> [<path_to_osp> ...]
  py -3 Bench.py prune [--keep-runs N]
"""

import argparse
from dataclasses import asdict
from datetime import datetime
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import Config
from Common import clean_path_arg, parse_xml_safe
import Converter
import Fingerprint
import Metrics
import MorphEngine
import Report

BENCH_DIR = os.path.join(SCRIPT_DIR, ".dv_bench")
TEST_PACK_PATH = os.path.join(BENCH_DIR, "test_pack.json")
RUNS_DIR = os.path.join(BENCH_DIR, "runs")
BASELINES_DIR = os.path.join(BENCH_DIR, "baselines")
PREVIEW_MARKER = ".dv_bench_preview"

MODE_FACTORS = {
    "fast": (1.0,),
    "full": (0.25, 0.50, 0.75, 1.0),
}
DEFAULT_TEMP_PRESETS = {"DevourmentBelly", "BVore", "HyperBVore"}
DEFAULT_IGNORE_SHAPE_PATTERNS = ("coll_*", "VirtualGround")


# =========================================================================
# 1. TEST PACK CONFIG & RESOLUTION
# =========================================================================
def load_test_pack(path=TEST_PACK_PATH):
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Test pack config not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("osps"), list):
        raise ValueError(f"Invalid test pack format in {path}: expected JSON object with 'osps' list.")
    return data


def _pack_temp_settings(pack):
    if not pack:
        return set(DEFAULT_TEMP_PRESETS), None
    t_names = set(pack.get("temporary_presets", DEFAULT_TEMP_PRESETS))
    raw_caps = pack.get("temp_caps")
    t_caps = None
    if isinstance(raw_caps, dict):
        t_caps = {
            str(k): (float(v[0]), float(v[1]))
            for k, v in raw_caps.items()
            if isinstance(v, (list, tuple)) and len(v) == 2
        }
    return t_names, t_caps


def is_ignored_helper_shape(shape_name, target_name="", patterns=DEFAULT_IGNORE_SHAPE_PATTERNS):
    pats = [str(p).strip().lower() for p in (patterns or ()) if str(p).strip()]
    if not pats:
        return False
    for raw in (shape_name, target_name):
        name = str(raw or "").strip().lower()
        if not name:
            continue
        if any(fnmatch.fnmatchcase(name, pat) for pat in pats):
            return True
    return False


def normalize_test_entries(pack):
    """
    Merges and resolves entries in test_pack['osps'] into a deterministic list:
      [{"orig_mod", "mod_name", "rel_osp", "orig_osp", "slidersets": set|None}, ...]
    """
    merged = {}
    for raw in pack.get("osps", []):
        if isinstance(raw, str):
            p = raw
            ssets = None
        elif isinstance(raw, dict):
            p = raw.get("path", "")
            ssets = raw.get("slidersets")
        else:
            continue
        p = clean_path_arg(p)
        if not p:
            continue
        if not os.path.isfile(p):
            raise FileNotFoundError(f"Test pack .osp not found: {p}")

        orig_mod, rel_osp, _ = Converter.resolve_osp_input(p)
        key = (Converter.norm_path_key(orig_mod), Converter.norm_rel_key(rel_osp))
        req_set = {s.strip() for s in ssets if s and s.strip()} if ssets else None

        if key not in merged:
            merged[key] = {
                "orig_mod": orig_mod,
                "mod_name": os.path.basename(orig_mod),
                "rel_osp": rel_osp,
                "orig_osp": Converter.bs_dir(orig_mod, "SliderSets", rel_osp),
                "slidersets": set(req_set) if req_set is not None else None,
            }
        else:
            if merged[key]["slidersets"] is None or req_set is None:
                merged[key]["slidersets"] = None
            else:
                merged[key]["slidersets"].update(req_set)

    out = list(merged.values())
    out.sort(key=lambda e: (e["mod_name"].lower(), e["rel_osp"].lower()))
    return out


def group_converter_batches(entries):
    """
    Groups entries by (orig_mod, has_sliderset_filter) so Converter.py can run
    each batch with --out <isolated_dir> --no-mo2 --no-last-run.
    """
    batches = {}
    for e in entries:
        filtered = e["slidersets"] is not None
        key = (Converter.norm_path_key(e["orig_mod"]), filtered)
        if key not in batches:
            batches[key] = {
                "orig_mod": e["orig_mod"],
                "mod_name": e["mod_name"],
                "osps": [],
                "slidersets": set() if filtered else None,
            }
        batches[key]["osps"].append(e["orig_osp"])
        if filtered:
            batches[key]["slidersets"].update(e["slidersets"])
    return list(batches.values())


# =========================================================================
# 2. SCORING (READ-ONLY LOADER + PURE METRICS)
# =========================================================================
def _read_osp_shape_deltas(sset, shapedata_root, data_folder, t_name, n_verts, applied_xf, needed_sliders, osd_cache):
    out = {}
    for sl in sset.findall("Slider"):
        s_name = sl.get("name")
        if not s_name or (needed_sliders is not None and s_name not in needed_sliders):
            continue
        inverted = sl.get("invert", "false").lower() == "true"
        for d in sl.findall("Data"):
            if d.get("target") != t_name or not d.text:
                continue
            txt = d.text.strip().replace("/", "\\")
            if "\\" not in txt:
                continue
            osd_file, block = txt.rsplit("\\", 1)
            full_osd = os.path.join(shapedata_root, data_folder, osd_file)
            if full_osd not in osd_cache:
                osd_cache[full_osd] = MorphEngine.read_osd(full_osd)[1] if os.path.exists(full_osd) else {}
            if block in osd_cache[full_osd]:
                idx, dlt = osd_cache[full_osd][block]
                dense = MorphEngine.apply_xf_deltas(
                    MorphEngine.dense_delta_from_osd_block(n_verts, idx, dlt),
                    applied_xf,
                )
                out[s_name] = -dense if inverted else dense
    return out


def _hash_deltas(deltas_dict):
    h = hashlib.sha256()
    for name in sorted(deltas_dict):
        h.update(name.encode("utf-8"))
        h.update(b"\x00")
        h.update(np.ascontiguousarray(deltas_dict[name], dtype=np.float32).tobytes())
    return h.hexdigest()[:12]


def _score_to_dict(sc, base_key, mod_name, osp_rel, sset_name, shape_name, mesh_hash="", delta_hash=""):
    d = asdict(sc)
    d.pop("contact_mask", None)
    d["key"] = base_key
    d["mod"] = mod_name
    d["osp"] = osp_rel.replace("\\", "/")
    d["sliderset"] = sset_name
    d["shape"] = shape_name
    if mesh_hash:
        d["mesh_hash"] = mesh_hash
    if delta_hash:
        d["delta_hash"] = delta_hash
    for c in d.get("clusters", []):
        c["finding_id"] = Report.make_finding_id(mod_name, osp_rel, sset_name, shape_name, sc.pose_key, c.get("label", ""))
    return d


def _build_pose_surfaces(ref_lib, stress_poses, factors):
    rest_surf = Metrics.prepare_body_surface(ref_lib.base_verts, ref_lib.base_tri_arr, ref_lib.base_normals)
    pose_weights_map = {}
    pose_surfs_map = {}
    for pose in stress_poses:
        base_w = pose["weights"]
        for fac in factors:
            pkey = f"{pose['name']}@{fac:g}"
            w_scaled = {k: float(v) * float(fac) for k, v in base_w.items()}
            body_delta = MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, w_scaled, ref_lib.base_verts)
            posed_body = ref_lib.base_verts + body_delta
            pose_weights_map[pkey] = w_scaled
            pose_surfs_map[pkey] = Metrics.prepare_body_surface(posed_body, ref_lib.base_tri_arr)
    return rest_surf, pose_weights_map, pose_surfs_map


def score_osp_list(osp_items, pack, mode="fast", ref_lib=None, stress_poses=None, ignored_out=None):
    """
    osp_items: list of dicts {
      "mod_name", "rel_osp", "conv_osp", "conv_shapedata",
      "orig_osp" (optional), "orig_shapedata" (optional), "slidersets" (set|None)
    }
    Returns (records, fingerprint).
    """
    if ref_lib is None:
        ref_lib = MorphEngine.ReferenceSliderLibrary(
            Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH),
            Config.REF_SLIDERSET_NAME,
        )
    if stress_poses is None:
        stress_poses = Converter.resolve_stress_poses(Config.STRESS_PRESETS)

    factors = MODE_FACTORS[mode]
    scoring_cfg = pack.get("scoring", {})
    contact_r = float(scoring_cfg.get("contact_r", Metrics.DEFAULT_CONTACT_R))
    eps = float(scoring_cfg.get("eps", Metrics.EPS))
    eps_rest = float(scoring_cfg.get("eps_rest", Metrics.DEFAULT_EPS_REST))
    float_margin = float(scoring_cfg.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN))
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)

    rest_surf, pose_weights_map, pose_surfs_map = _build_pose_surfaces(ref_lib, stress_poses, factors)
    all_needed_sliders = {k for w in pose_weights_map.values() for k in w}

    records = []
    shape_hashes = {}
    ignored_shapes = set()
    input_osps = []
    nif_cache = {}
    osd_cache = {}

    for item in osp_items:
        conv_osp = item["conv_osp"]
        if not os.path.isfile(conv_osp):
            continue
        mod_name = item["mod_name"]
        rel_osp = item["rel_osp"]
        input_osps.append(f"{mod_name}/{rel_osp}")
        conv_sd = item["conv_shapedata"]
        orig_osp = item.get("orig_osp")
        orig_sd = item.get("orig_shapedata")
        want_ssets = item.get("slidersets")

        orig_sset_map = {}
        if orig_osp and os.path.isfile(orig_osp):
            for oss in parse_xml_safe(orig_osp).getroot().findall("SliderSet"):
                if oss.get("name"):
                    orig_sset_map[oss.get("name")] = oss

        for sset in parse_xml_safe(conv_osp).getroot().findall("SliderSet"):
            sset_name = sset.get("name", "?")
            if want_ssets is not None and sset_name not in want_ssets:
                continue
            df = Converter._slash(sset.findtext("DataFolder"))
            sf = Converter._slash(sset.findtext("SourceFile"))
            if not df or not sf:
                continue
            nif_path = os.path.join(conv_sd, df, sf)
            if not os.path.isfile(nif_path):
                print(f"  [!] Missing converted NIF for '{sset_name}': {nif_path}")
                continue
            nif_key = Converter.norm_path_key(nif_path)
            if nif_key not in nif_cache:
                nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
            shape_map = nif_cache[nif_key]

            orig_sset = orig_sset_map.get(sset_name)
            orig_targets = {sh.text: sh.get("target") for sh in orig_sset.findall("Shape")} if orig_sset is not None else {}
            orig_df = Converter._slash(orig_sset.findtext("DataFolder")) if orig_sset is not None else df

            for sh in sset.findall("Shape"):
                t_name, s_name = sh.get("target"), sh.text
                if is_ignored_helper_shape(s_name, t_name, ignore_patterns):
                    ignored_shapes.add(str(s_name or t_name))
                    continue
                shape = shape_map.get(s_name)
                if shape is None:
                    continue
                verts, _, tris, applied_xf = MorphEngine.extract_shape_data(shape, ref_tree=ref_lib.base_tree)
                if len(verts) == 0 or len(tris) == 0:
                    continue
                if Config.is_body_part_name(t_name, s_name) or MorphEngine.is_reference_body_shape(verts, ref_lib.base_tree):
                    continue
                if len(verts) == len(ref_lib.base_verts) and np.max(np.linalg.norm(verts - ref_lib.base_verts, axis=1)) < 0.1:
                    continue

                base_key = Report.make_finding_id(mod_name, rel_osp, sset_name, s_name)
                mesh_hash = Fingerprint.hash_mesh_bytes(verts.astype(np.float32).tobytes(), tris.astype(np.int32).tobytes())
                shape_hashes[base_key] = mesh_hash

                conv_deltas = _read_osp_shape_deltas(
                    sset, conv_sd, df, t_name, len(verts), applied_xf, all_needed_sliders, osd_cache
                )
                delta_hash = _hash_deltas(conv_deltas)
                posed_by_pose = {
                    pkey: verts + MorphEngine.stack_weighted_deltas(conv_deltas, pweights, verts)
                    for pkey, pweights in pose_weights_map.items()
                }

                orig_posed_by_pose = None
                if orig_sset is not None and orig_sd and s_name in orig_targets:
                    orig_deltas = _read_osp_shape_deltas(
                        orig_sset, orig_sd, orig_df, orig_targets[s_name], len(verts), applied_xf, all_needed_sliders, osd_cache
                    )
                    orig_posed_by_pose = {
                        pkey: verts + MorphEngine.stack_weighted_deltas(orig_deltas, pweights, verts)
                        for pkey, pweights in pose_weights_map.items()
                    }

                temp_names = set(pack.get("temporary_presets", DEFAULT_TEMP_PRESETS))
                per_pose, _ = Metrics.score_shape_across_poses(
                    verts, tris, posed_by_pose, rest_surf, pose_surfs_map,
                    orig_posed_by_pose=orig_posed_by_pose,
                    eps=eps, eps_rest=eps_rest, contact_r=contact_r, float_margin=float_margin,
                )
                if not per_pose:
                    continue

                def _pose_rank(s):
                    return (s.pen_confirmed, s.pen_tris, s.pen_max, s.spike_verts, s.crush, s.worst_edge_stretch, s.body_poke)

                perm_poses = [s for s in per_pose if s.pose_key.split("@", 1)[0] not in temp_names]
                temp_poses = [s for s in per_pose if s.pose_key.split("@", 1)[0] in temp_names]
                worst_perm = max(perm_poses or per_pose, key=_pose_rank)
                worst_temp = max(temp_poses, key=_pose_rank) if temp_poses else None

                rec = _score_to_dict(
                    worst_perm, base_key, mod_name, rel_osp, sset_name, s_name,
                    mesh_hash=mesh_hash, delta_hash=delta_hash,
                )
                if worst_temp is not None:
                    rec["temp_worst"] = {
                        "pose_key": worst_temp.pose_key,
                        "n_contact": worst_temp.n_contact,
                        "pen_confirmed": worst_temp.pen_confirmed,
                        "pen_max": round(worst_temp.pen_max, 4),
                        "spike_verts": worst_temp.spike_verts,
                        "spike_max_dev": round(worst_temp.spike_max_dev, 3),
                        "worst_edge_stretch": round(worst_temp.worst_edge_stretch, 2),
                    }
                rec["per_pose"] = [
                    {
                        "pose_key": s.pose_key,
                        "n_contact": s.n_contact,
                        "area_contact": round(s.area_contact, 4),
                        "pen_confirmed": s.pen_confirmed,
                        "pen_suspect": s.pen_suspect,
                        "pen_area_confirmed": round(s.pen_area_confirmed, 4),
                        "pen_tris": s.pen_tris,
                        "pen_max": round(s.pen_max, 4),
                        "body_poke": s.body_poke,
                        "smear": s.smear,
                        "crush": s.crush,
                        "stretch_edges": s.stretch_edges,
                        "worst_edge_stretch": round(s.worst_edge_stretch, 2),
                        "spike_verts": s.spike_verts,
                        "spike_max_dev": round(s.spike_max_dev, 3),
                    }
                    for s in per_pose
                ]
                records.append(rec)

    if ignored_out is not None:
        ignored_out.extend(sorted(ignored_shapes))

    fp = Fingerprint.build_fingerprint(
        input_osps=input_osps,
        shape_hashes=shape_hashes,
        judge_version=Metrics.JUDGE_VERSION,
        check_mode=mode,
        resolved_presets=stress_poses,
    )
    return records, fp


def summarize_temp_presets(records):
    temps = [r["temp_worst"] for r in records if "temp_worst" in r]
    if not temps:
        return None
    return {
        "clip_shapes": sum(1 for t in temps if t.get("pen_confirmed", 0) > 0),
        "tot_conf": sum(int(t.get("pen_confirmed", 0)) for t in temps),
        "max_depth": max((float(t.get("pen_max", 0.0)) for t in temps), default=0.0),
        "tot_spikes": sum(int(t.get("spike_verts", 0)) for t in temps),
        "max_spike_dev": max((float(t.get("spike_max_dev", 0.0)) for t in temps), default=0.0),
        "max_edge": max((float(t.get("worst_edge_stretch", 0.0)) for t in temps), default=0.0),
    }


# =========================================================================
# 3. PREVIEW MOD REFRESH ([NoDelete] DV Bench Preview, OPT-IN)
# =========================================================================
def _copy_if_exists(src, dst):
    if os.path.isfile(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def _strip_ignored_shapes_from_sset(sset, ignore_patterns):
    removed_targets = set()
    for sh in list(sset.findall("Shape")):
        if is_ignored_helper_shape(sh.text, sh.get("target"), ignore_patterns):
            if sh.get("target"):
                removed_targets.add(sh.get("target"))
            sset.remove(sh)
    if not removed_targets:
        return
    for sl in list(sset.findall("Slider")):
        for d in list(sl.findall("Data")):
            if d.get("target") in removed_targets:
                sl.remove(d)
        if not sl.findall("Data"):
            sset.remove(sl)


def refresh_preview_mod(pack, converted_osps, enable_mo2=False):
    """
    Combines all converted test-pack outfits into one BodySlide preview mod
    (e.g. D:\\Modlists\\JOJ\\mods\\[NoDelete] DV Bench Preview) for easy 3D inspection.
    Refuses to modify or delete any existing folder unless it carries PREVIEW_MARKER.
    Never edits MO2 modlist.txt unless enable_mo2=True is explicitly requested.
    """
    preview_name = pack.get("preview_mod_name", "[NoDelete] DV Bench Preview").strip()
    if not preview_name or preview_name in (".", "..") or any(sep in preview_name for sep in ("/", "\\", ":")):
        raise ValueError(f"Invalid preview_mod_name: {preview_name!r}")
    preview_group = pack.get("preview_group", "DV Bench Preview").strip()
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)
    mods_root = Config.MODS_DIR or os.path.dirname(Config.INPUT_MOD_PATH.rstrip(r"\/"))
    preview_dir = os.path.join(mods_root, preview_name)
    if os.path.dirname(os.path.abspath(preview_dir)) != os.path.abspath(mods_root):
        raise ValueError(f"Refusing preview path outside mods root: {preview_dir}")

    marker_path = os.path.join(preview_dir, PREVIEW_MARKER)
    if os.path.exists(preview_dir):
        if not os.path.isdir(preview_dir) or not os.path.isfile(marker_path):
            raise ValueError(
                f"Refusing to overwrite '{preview_dir}' because it does not carry a {PREVIEW_MARKER} marker."
            )

    bs_root = Converter.bs_dir(preview_dir)
    if os.path.exists(bs_root):
        shutil.rmtree(bs_root)
    sets_dst = os.path.join(bs_root, "SliderSets")
    sd_dst = os.path.join(bs_root, "ShapeData")
    groups_dst = os.path.join(bs_root, "SliderGroups")
    os.makedirs(sets_dst, exist_ok=True)
    os.makedirs(sd_dst, exist_ok=True)
    os.makedirs(groups_dst, exist_ok=True)

    all_sset_names = []
    copied_nifs = set()
    copied_osds = set()

    for idx, item in enumerate(converted_osps, 1):
        conv_osp = item["conv_osp"]
        if not os.path.isfile(conv_osp):
            continue
        conv_sd = item["conv_shapedata"]
        want_ssets = item.get("slidersets")
        tree = parse_xml_safe(conv_osp)
        root = tree.getroot()

        kept = 0
        for sset in list(root.findall("SliderSet")):
            sname = sset.get("name")
            if want_ssets is not None and sname not in want_ssets:
                root.remove(sset)
                continue
            _strip_ignored_shapes_from_sset(sset, ignore_patterns)
            if not sset.findall("Shape"):
                root.remove(sset)
                continue
            kept += 1
            if sname and sname not in all_sset_names:
                all_sset_names.append(sname)
            df, sf, osds = Converter.sset_osd_paths(sset)
            if df and sf:
                nif_rel = os.path.normpath(os.path.join(df, sf))
                if nif_rel not in copied_nifs:
                    _copy_if_exists(os.path.join(conv_sd, nif_rel), os.path.join(sd_dst, nif_rel))
                    copied_nifs.add(nif_rel)
            for osd_rel in osds:
                if osd_rel not in copied_osds:
                    _copy_if_exists(os.path.join(conv_sd, osd_rel), os.path.join(sd_dst, osd_rel))
                    copied_osds.add(osd_rel)

        if kept > 0:
            safe_mod = "".join(c if c.isalnum() or c in "-_ ()" else "_" for c in item["mod_name"])
            out_name = f"{idx:02d}_{safe_mod}_{os.path.basename(conv_osp)}"
            Converter.write_xml(tree, os.path.join(sets_dst, out_name))

    if all_sset_names:
        grp_root = ET.Element("SliderGroups")
        for gname in [preview_group] + [g for g in Config.PRESET_COMPAT_GROUPS if g.lower() != preview_group.lower()]:
            grp = ET.SubElement(grp_root, "Group", {"name": gname})
            for sname in sorted(all_sset_names):
                ET.SubElement(grp, "Member", {"name": sname})
        Converter.write_xml(ET.ElementTree(grp_root), os.path.join(groups_dst, "_DV_Bench_Preview.xml"))

    with open(marker_path, "w", encoding="utf-8") as f:
        f.write(f"updated={datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    if enable_mo2:
        Converter.auto_enable_mod_in_mo2(Config.MO2_EXE_PATH, "", preview_name, placement="BOTTOM")
    print(f"[+] BodySlide preview updated: {preview_dir} ({len(all_sset_names)} outfit(s), group '{preview_group}')")


# =========================================================================
# 4. RUN / SCAN / COMPARE / ACCEPT / ADD / PRUNE COMMANDS
# =========================================================================
def _make_run_id(prefix=""):
    now = datetime.now()
    return f"{prefix}{now.strftime('%Y%m%d_%H%M%S')}_{now.microsecond // 1000:03d}_p{os.getpid()}"


def _create_unique_run_dir(prefix=""):
    os.makedirs(RUNS_DIR, exist_ok=True)
    for attempt in range(100):
        run_id = _make_run_id(prefix=prefix)
        if attempt > 0:
            run_id = f"{run_id}_{attempt}"
        run_dir = os.path.join(RUNS_DIR, run_id)
        try:
            os.makedirs(run_dir, exist_ok=False)
            return run_id, run_dir
        except FileExistsError:
            continue
    raise RuntimeError("Could not allocate a unique run directory.")


def _dir_size_bytes(path):
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for fn in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total


def _fmt_bytes(n_bytes):
    val = float(n_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            return f"{val:.2f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0


def _resolve_run_file(ref):
    if ref in ("baseline", "base"):
        raise ValueError("Specify mode or path when resolving baseline directly.")
    if ref == "latest":
        p = os.path.join(RUNS_DIR, "latest.json")
        if os.path.isfile(p):
            return p
    cand = os.path.join(RUNS_DIR, ref, "scorecard.json")
    if os.path.isfile(cand):
        return cand
    if os.path.isfile(ref):
        return ref
    raise FileNotFoundError(f"Scorecard not found: {ref}")


def _baseline_path(mode):
    return os.path.join(BASELINES_DIR, f"{mode}.json")


def cmd_run(args):
    pack = load_test_pack(args.pack)
    mode = args.mode or pack.get("default_mode", "fast")
    entries = normalize_test_entries(pack)
    if not entries:
        raise ValueError(f"No .osp entries listed in {args.pack}")

    run_id, run_dir = _create_unique_run_dir()
    work_root = os.path.join(run_dir, "converted")
    os.makedirs(work_root, exist_ok=True)

    batches = group_converter_batches(entries)
    print(f"[+] Bench run '{run_id}' ({mode} mode): {len(entries)} .osp(s) in {len(batches)} Converter batch(es)")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["DV_NO_PY_PAUSE"] = "1"

    batch_out_dirs = {}
    for idx, b in enumerate(batches, 1):
        out_sub = os.path.join(work_root, f"{idx:02d}_{b['mod_name']}")
        cmd = [
            sys.executable, os.path.join(SCRIPT_DIR, "Converter.py"),
            *b["osps"],
            "--out", out_sub,
            "--no-mo2",
            "--no-last-run",
        ]
        if b["slidersets"] is not None:
            for sname in sorted(b["slidersets"]):
                cmd.extend(["--only-sliderset", sname])
        print(f"\n[*] Batch {idx}/{len(batches)}: {b['mod_name']} ({len(b['osps'])} .osp)")
        proc = subprocess.run(cmd, cwd=SCRIPT_DIR, env=env, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Converter.py failed on batch '{b['mod_name']}' with exit code {proc.returncode}")
        batch_out_dirs[(Converter.norm_path_key(b["orig_mod"]), b["slidersets"] is not None)] = out_sub

    osp_items = []
    for e in entries:
        out_sub = batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)]
        osp_items.append({
            "mod_name": e["mod_name"],
            "rel_osp": e["rel_osp"],
            "conv_osp": Converter.bs_dir(out_sub, "SliderSets", e["rel_osp"]),
            "conv_shapedata": Converter.bs_dir(out_sub, "ShapeData"),
            "orig_osp": e["orig_osp"],
            "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
            "slidersets": e["slidersets"],
        })

    print(f"\n[+] Scoring converted shapes ({mode} mode)...")
    ignored_shapes = []
    records, fp = score_osp_list(osp_items, pack, mode=mode, ignored_out=ignored_shapes)
    temp_sum = summarize_temp_presets(records)
    report_txt = Report.format_summary_report(
        records, fp, title=f"DV Bench Run {run_id} ({mode})",
        temp_summary=temp_sum, ignored_shapes=ignored_shapes,
    )

    extra = {"run_id": run_id, "mode": mode, "ignored_shapes": ignored_shapes}
    scorecard_path = os.path.join(run_dir, "scorecard.json")
    Report.save_run_json(scorecard_path, records, fp, extra=extra)
    with open(os.path.join(run_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(report_txt + "\n")
    Report.save_run_json(os.path.join(RUNS_DIR, "latest.json"), records, fp, extra=extra)

    print("\n" + report_txt)

    bpath = _baseline_path(mode)
    if os.path.isfile(bpath):
        base_data = Report.load_run_json(bpath)
        temp_names, temp_caps = _pack_temp_settings(pack)
        cmp_txt, cmp_sum = Report.format_compare_report(
            base_data["records"], records, base_data["fingerprint"], fp,
            label_a="Baseline", label_b=run_id,
            temp_names=temp_names, temp_caps=temp_caps,
        )
        with open(os.path.join(run_dir, "compare.json"), "w", encoding="utf-8") as f:
            json.dump(cmp_sum, f, indent=2, sort_keys=True)
        print("\n" + cmp_txt)
        if cmp_sum["regressions"] > 0:
            print(f"\n[!] WARNING: {cmp_sum['regressions']} regression(s) vs {mode} baseline!")

    do_preview = bool(args.preview) and not bool(args.no_preview)
    if do_preview:
        refresh_preview_mod(pack, osp_items, enable_mo2=bool(args.enable_mo2))
    elif args.enable_mo2:
        print("[!] Note: --enable-mo2 ignored because --preview was not specified.")

    if not args.keep_converted and os.path.isdir(work_root):
        shutil.rmtree(work_root, ignore_errors=True)
    elif args.keep_converted:
        print(f"[i] Kept converted workspace: {work_root}")

    print(f"\n[✓] Saved run to: {run_dir}")
    return 0


def cmd_scan(args):
    pack = load_test_pack(args.pack)
    mode = args.mode or pack.get("default_mode", "fast")
    run_id, run_dir = _create_unique_run_dir(prefix="scan_")

    osp_items = []
    if args.target:
        target = clean_path_arg(args.target)
        sets_dir = Converter.bs_dir(target, "SliderSets")
        sd_dir = Converter.bs_dir(target, "ShapeData")
        if not os.path.isdir(sets_dir):
            raise FileNotFoundError(f"No CalienteTools\\BodySlide\\SliderSets in {target}")
        marker = Converter.read_marker_info(target)
        orig_src = marker.get("source", "") if marker else ""
        orig_sd = Converter.bs_dir(orig_src, "ShapeData") if (orig_src and os.path.isdir(orig_src)) else None
        mod_name = os.path.basename(target)
        for osp_path in Converter.list_osps(sets_dir):
            rel = os.path.relpath(osp_path, sets_dir)
            orig_osp = Converter.bs_dir(orig_src, "SliderSets", rel) if orig_src else None
            osp_items.append({
                "mod_name": mod_name,
                "rel_osp": rel,
                "conv_osp": osp_path,
                "conv_shapedata": sd_dir,
                "orig_osp": orig_osp,
                "orig_shapedata": orig_sd,
                "slidersets": None,
            })
    else:
        entries = normalize_test_entries(pack)
        for e in entries:
            conv_mod = Converter.default_output_dir(e["orig_mod"])
            conv_osp = Converter.bs_dir(conv_mod, "SliderSets", e["rel_osp"])
            if not os.path.isfile(conv_osp):
                print(f"  [!] Skipping (no converted mod found at {conv_mod}): {e['rel_osp']}")
                continue
            osp_items.append({
                "mod_name": e["mod_name"],
                "rel_osp": e["rel_osp"],
                "conv_osp": conv_osp,
                "conv_shapedata": Converter.bs_dir(conv_mod, "ShapeData"),
                "orig_osp": e["orig_osp"],
                "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
                "slidersets": e["slidersets"],
            })

    if not osp_items:
        raise ValueError("No converted .osp files found to scan.")

    print(f"[+] Read-only scan '{run_id}' ({mode} mode) on {len(osp_items)} .osp(s)...")
    ignored_shapes = []
    records, fp = score_osp_list(osp_items, pack, mode=mode, ignored_out=ignored_shapes)
    temp_sum = summarize_temp_presets(records)
    report_txt = Report.format_summary_report(
        records, fp, title=f"DV Scan ({mode})", temp_summary=temp_sum, ignored_shapes=ignored_shapes,
    )
    extra = {"run_id": run_id, "mode": mode, "ignored_shapes": ignored_shapes}
    Report.save_run_json(os.path.join(run_dir, "scorecard.json"), records, fp, extra=extra)
    Report.save_run_json(os.path.join(RUNS_DIR, "latest.json"), records, fp, extra=extra)
    print("\n" + report_txt)
    print(f"\n[✓] Scan saved to: {run_dir}")
    return 0


def cmd_compare(args):
    latest = Report.load_run_json(_resolve_run_file("latest"))
    mode = latest.get("extra", {}).get("mode", "fast")
    if args.run_a and args.run_b:
        data_a = Report.load_run_json(_resolve_run_file(args.run_a))
        data_b = Report.load_run_json(_resolve_run_file(args.run_b))
        lbl_a, lbl_b = args.run_a, args.run_b
    elif args.run_a:
        data_a = Report.load_run_json(_resolve_run_file(args.run_a))
        data_b = latest
        lbl_a, lbl_b = args.run_a, "latest"
    else:
        bpath = _baseline_path(mode)
        if not os.path.isfile(bpath):
            raise FileNotFoundError(
                f"No accepted baseline for mode '{mode}' ({bpath}). "
                f"Accept one with 'Bench.py accept latest --human-confirm'."
            )
        data_a = Report.load_run_json(bpath)
        data_b = latest
        lbl_a, lbl_b = f"baseline({mode})", "latest"

    pack = load_test_pack(args.pack) if os.path.isfile(args.pack) else None
    temp_names, temp_caps = _pack_temp_settings(pack)
    txt, summary = Report.format_compare_report(
        data_a["records"], data_b["records"], data_a["fingerprint"], data_b["fingerprint"],
        label_a=lbl_a, label_b=lbl_b, temp_names=temp_names, temp_caps=temp_caps,
    )
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, sort_keys=True)
    print("\n" + txt)
    return 1 if summary["regressions"] > 0 else 0


def cmd_accept(args):
    if not args.human_confirm:
        print("[!] Refused: accepting a baseline requires '--human-confirm' and interactive terminal confirmation.")
        return 2
    if not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
        print("[!] Refused: 'accept' must be run interactively on a real terminal (TTY).")
        return 2

    data = Report.load_run_json(_resolve_run_file(args.run_ref))
    mode = data.get("extra", {}).get("mode", "fast")
    bpath = _baseline_path(mode)
    print(f"[?] About to save baseline for '{mode}' mode -> {bpath}")
    print(f"    Shapes: {len(data['records'])} | {data['fingerprint'].get('summary')}")
    try:
        reply = input("Type ACCEPT to confirm: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\n[!] Cancelled: baseline not updated.")
        return 2
    if reply != "ACCEPT":
        print("[!] Refused: exact confirmation 'ACCEPT' not entered. Baseline not updated.")
        return 2

    Report.save_run_json(bpath, data["records"], data["fingerprint"], extra=data.get("extra"))
    print(f"[✓] Accepted baseline for '{mode}' mode -> {bpath} ({len(data['records'])} shape(s), {data['fingerprint'].get('summary')})")
    return 0


def cmd_add(args):
    pack = load_test_pack(args.pack)
    existing = {}
    for idx, raw in enumerate(pack.get("osps", [])):
        p = raw if isinstance(raw, str) else raw.get("path", "")
        if p:
            existing[Converter.norm_path_key(p)] = idx

    added = 0
    for raw_p in args.paths:
        p = clean_path_arg(raw_p)
        if not os.path.isfile(p) or not p.lower().endswith(".osp"):
            print(f"  [!] Skipping non-.osp path: {raw_p}")
            continue
        k = Converter.norm_path_key(p)
        norm_str = os.path.abspath(p).replace("\\", "/")
        if k in existing:
            print(f"  [=] Already in test_pack.json: {norm_str}")
            continue
        pack["osps"].append({"path": norm_str})
        existing[k] = len(pack["osps"]) - 1
        added += 1
        print(f"  [+] Added: {norm_str}")

    if added:
        with open(args.pack, "w", encoding="utf-8") as f:
            json.dump(pack, f, indent=2)
            f.write("\n")
        print(f"[✓] Updated {args.pack} (+{added} .osp)")
    return 0


def cmd_prune(args):
    if not os.path.isdir(RUNS_DIR):
        print(f"[i] No runs folder found at {RUNS_DIR}")
        return 0

    freed_bytes = 0
    removed_conv = 0
    removed_runs = 0
    run_dirs = []

    for entry in os.scandir(RUNS_DIR):
        if not entry.is_dir():
            continue
        run_dirs.append(entry.path)
        conv_dir = os.path.join(entry.path, "converted")
        if os.path.isdir(conv_dir):
            sz = _dir_size_bytes(conv_dir)
            shutil.rmtree(conv_dir, ignore_errors=True)
            freed_bytes += sz
            removed_conv += 1

    if args.keep_runs is not None and args.keep_runs >= 0:
        run_dirs.sort(key=lambda p: (os.path.getmtime(p), os.path.basename(p)))
        to_remove = run_dirs[:max(0, len(run_dirs) - args.keep_runs)]
        for rdir in to_remove:
            if os.path.isdir(rdir):
                freed_bytes += _dir_size_bytes(rdir)
                shutil.rmtree(rdir, ignore_errors=True)
                removed_runs += 1

    print(f"[✓] Pruned {removed_conv} converted/ workspace(s) and {removed_runs} old run folder(s) ({_fmt_bytes(freed_bytes)} freed).")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="BodySlide Outfit Bench & Clipping Scorer")
    p.add_argument("--pack", default=TEST_PACK_PATH, help="Path to test_pack.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Reconvert test pack into isolated run folder and score")
    p_run.add_argument("--mode", choices=("fast", "full"), default=None)
    p_run.add_argument("--preview", action="store_true", help="Update the BodySlide preview mod (opt-in)")
    p_run.add_argument("--enable-mo2", action="store_true", help="Also enable preview mod in MO2 modlist.txt (requires --preview)")
    p_run.add_argument("--no-preview", action="store_true", help=argparse.SUPPRESS)
    p_run.add_argument("--keep-converted", action="store_true", help="Keep converted/ mesh copies inside the run folder")

    p_scan = sub.add_parser("scan", help="Read-only score of already-converted outfits")
    p_scan.add_argument("--target", default="", help="Converted mod folder to scan (defaults to converted copies of test_pack)")
    p_scan.add_argument("--mode", choices=("fast", "full"), default=None)

    p_cmp = sub.add_parser("compare", help="Compare two runs (defaults to baseline vs latest; exits 1 on regression)")
    p_cmp.add_argument("run_a", nargs="?", default="")
    p_cmp.add_argument("run_b", nargs="?", default="")
    p_cmp.add_argument("--json", default="", help="Write full compare JSON summary to file")

    p_acc = sub.add_parser("accept", help="Save a run as baseline (requires --human-confirm and typed ACCEPT on a TTY)")
    p_acc.add_argument("run_ref", nargs="?", default="latest")
    p_acc.add_argument("--human-confirm", action="store_true")

    p_add = sub.add_parser("add", help="Add .osp file path(s) to test_pack.json")
    p_add.add_argument("paths", nargs="+")

    p_prune = sub.add_parser("prune", help="Remove converted/ workspaces (and optionally old run folders) from .dv_bench/runs")
    p_prune.add_argument("--keep-runs", type=int, default=None, help="Also delete oldest run folders beyond the newest N")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "scan":
        return cmd_scan(args)
    if args.cmd == "compare":
        return cmd_compare(args)
    if args.cmd == "accept":
        return cmd_accept(args)
    if args.cmd == "add":
        return cmd_add(args)
    if args.cmd == "prune":
        return cmd_prune(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())