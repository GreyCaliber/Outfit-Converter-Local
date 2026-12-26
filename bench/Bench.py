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
  py -3 Bench.py validate [--labels <file>] [--target <mod>] [--init-template] [--export-obj <folder>]
  py -3 Bench.py golden record [--osp <path>] [--sliderset <name> ...] [--name default] --human-confirm
  py -3 Bench.py golden check [--name default]
  py -3 Bench.py golden verify-determinism [--osp <path>] [--sliderset <name> ...]
"""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import fnmatch
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (REPO_ROOT, SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import Config
from scipy.spatial import cKDTree

import Common
from Common import clean_path_arg, parse_xml_safe, write_obj
import Converter
import Metrics
import MorphEngine
import Report

BENCH_DIR = os.path.join(REPO_ROOT, ".dv_bench")
TEST_PACK_PATH = os.path.join(BENCH_DIR, "test_pack.json")
RUNS_DIR = os.path.join(BENCH_DIR, "runs")
BASELINES_DIR = os.path.join(BENCH_DIR, "baselines")
PREVIEW_MARKER = ".dv_bench_preview"
VISUAL_LABELS_PATH = os.path.join(BENCH_DIR, "visual_labels.json")
CEILING_JSON_PATH = os.path.join(BENCH_DIR, "ceiling_latest.json")


def load_ceiling_labels(path=CEILING_JSON_PATH):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw = data.get("labels_by_key")
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}

MODE_FACTORS = {
    "fast": (1.0,),
    "full": (0.25, 0.50, 0.75, 1.0),
}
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
        return set(Report.DEFAULT_TEMP_PRESETS), None
    t_names = set(pack.get("temporary_presets", Report.DEFAULT_TEMP_PRESETS))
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


def _sset_cloth_verts_map(sset, shape_map, ref_lib, ignore_patterns):
    out = {}
    for sh in sset.findall("Shape"):
        t_name, s_name = sh.get("target"), sh.text
        if not s_name or is_ignored_helper_shape(s_name, t_name, ignore_patterns):
            continue
        shape = shape_map.get(s_name)
        if shape is None:
            continue
        v, _, tris, _ = MorphEngine.extract_shape_data(shape, ref_tree=ref_lib.base_tree)
        if len(v) == 0 or len(tris) == 0:
            continue
        if Config.is_body_part_name(t_name, s_name) or MorphEngine.is_reference_body_shape(v, ref_lib.base_tree):
            continue
        if len(v) == len(ref_lib.base_verts) and float(np.max(np.linalg.norm(v - ref_lib.base_verts, axis=1))) < 0.1:
            continue
        out[s_name] = v
    return out


def _other_cloth_verts(cloth_map, self_shape):
    others = [v for k, v in cloth_map.items() if k != self_shape]
    return np.vstack(others) if others else None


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


def find_build_selection_xml():
    cands = []
    if Config.MO2_EXE_PATH:
        _, modlist_path = Common.get_mo2_modlist(Config.MO2_EXE_PATH)
        mo2_dir = os.path.dirname(Config.MO2_EXE_PATH)
        mods_root = Config.MODS_DIR or os.path.join(mo2_dir, "mods")
        cands.append(os.path.join(mo2_dir, "overwrite"))
        if modlist_path and os.path.isfile(modlist_path):
            with open(modlist_path, "r", encoding="utf-8-sig") as f:
                for line in reversed(f.read().splitlines()):
                    if line.startswith("+"):
                        cands.append(os.path.join(mods_root, line[1:].strip()))
    mods_dir = Config.MODS_DIR or ""
    if mods_dir and os.path.isdir(mods_dir):
        cands.append(os.path.join(mods_dir, "[NoDelete] zRacemenuPresetsSettings"))
    for root in cands:
        p = os.path.join(root, "CalienteTools", "BodySlide", "BuildSelection.xml")
        if os.path.isfile(p):
            return p
    return ""


def load_zap_choices(xml_path=""):
    path = xml_path or find_build_selection_xml()
    if not path or not os.path.isfile(path):
        return {}
    choices = {}
    for el in parse_xml_safe(path).getroot().findall("ZapChoice"):
        proj, zname = el.get("project"), el.get("zap")
        if proj and zname:
            choices[(proj, zname)] = (el.get("choice", "").strip().lower() == "true")
    return choices


def _resolve_sset_zaps(sset, shapedata_root, zap_choices, ref_lib, nif_cache, osd_cache):
    df = Converter._slash(sset.findtext("DataFolder"))
    sf = Converter._slash(sset.findtext("SourceFile"))
    if not df or not sf:
        return None, {}
    nif_path = os.path.join(shapedata_root, df, sf)
    if not os.path.isfile(nif_path):
        return None, {}
    nif_key = Converter.norm_path_key(nif_path)
    if nif_key not in nif_cache:
        nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
    shape_map = nif_cache[nif_key]

    target_info = {}
    for sh in sset.findall("Shape"):
        t_name, s_name = sh.get("target"), sh.text
        shape = shape_map.get(s_name)
        if shape is None:
            continue
        verts, _, tris, _ = MorphEngine.extract_shape_data(shape, ref_tree=ref_lib.base_tree)
        if len(verts) == 0:
            continue
        is_body = (
            Config.is_body_part_name(t_name, s_name)
            or MorphEngine.is_reference_body_shape(verts, ref_lib.base_tree)
            or (len(verts) == len(ref_lib.base_verts) and float(np.max(np.linalg.norm(verts - ref_lib.base_verts, axis=1))) < 0.1)
        )
        target_info[t_name] = (verts, is_body, np.zeros(len(verts), dtype=bool))

    sset_name = sset.get("name", "")
    for sl in sset.findall("Slider"):
        if sl.get("zap", "false").lower() != "true":
            continue
        z_name = sl.get("name", "")
        if (sset_name, z_name) in zap_choices:
            is_on = zap_choices[(sset_name, z_name)]
        else:
            try:
                is_on = (float(sl.get("big", "0") or 0) >= 50.0) or (float(sl.get("small", "0") or 0) >= 50.0)
            except ValueError:
                is_on = False
        if not is_on:
            continue
        for d in sl.findall("Data"):
            t_name = d.get("target")
            if t_name not in target_info or not d.text:
                continue
            txt = d.text.strip().replace("/", "\\")
            if "\\" not in txt:
                continue
            osd_file, block = txt.rsplit("\\", 1)
            full_osd = os.path.join(shapedata_root, df, osd_file)
            if full_osd not in osd_cache:
                osd_cache[full_osd] = MorphEngine.read_osd(full_osd)[1] if os.path.exists(full_osd) else {}
            if block in osd_cache[full_osd]:
                idx, dlt = osd_cache[full_osd][block]
                verts, _, z_mask = target_info[t_name]
                if len(idx) > 0:
                    mags = np.linalg.norm(dlt, axis=1)
                    sel = idx[mags > 1e-6] if np.any(mags > 1e-6) else idx
                    valid_i = sel[sel < len(verts)]
                    if len(valid_i) > 0:
                        z_mask[valid_i] = True

    surviving_body_pts, zapped_body_pts = [], []
    cloth_zaps = {}
    for t_name, (verts, is_body, z_mask) in target_info.items():
        if is_body:
            z_frac = float(np.count_nonzero(z_mask)) / max(len(verts), 1)
            if z_frac < 0.95:
                surviving_body_pts.append(verts[~z_mask])
            if np.any(z_mask):
                zapped_body_pts.append(verts[z_mask])
        elif np.any(z_mask):
            cloth_zaps[t_name] = z_mask

    zapped_ref = None
    if surviving_body_pts and zapped_body_pts:
        surv_arr = np.vstack(surviving_body_pts)
        zap_arr = np.vstack(zapped_body_pts)
        d_surv, _ = cKDTree(surv_arr).query(ref_lib.base_verts, k=1)
        d_zap, _ = cKDTree(zap_arr).query(ref_lib.base_verts, k=1)
        cand_ref = (d_zap < 0.08) & (d_surv > 0.08)
        if np.any(cand_ref) and np.count_nonzero(cand_ref) <= 0.30 * len(ref_lib.base_verts):
            zapped_ref = cand_ref
    return zapped_ref, cloth_zaps


def _build_pose_surfaces(ref_lib, stress_poses, factors, body_tris=None, posed_body_verts_map=None):
    tris_use = ref_lib.base_tri_arr if body_tris is None else body_tris
    rest_surf = Metrics.prepare_body_surface(ref_lib.base_verts, tris_use, ref_lib.base_normals)
    pose_weights_map = {}
    pose_surfs_map = {}
    for pose in stress_poses:
        base_w = pose["weights"]
        for fac in factors:
            pkey = f"{pose['name']}@{fac:g}"
            w_scaled = {k: float(v) * float(fac) for k, v in base_w.items()}
            if posed_body_verts_map is not None and pkey in posed_body_verts_map:
                posed_body = posed_body_verts_map[pkey]
            else:
                body_delta = MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, w_scaled, ref_lib.base_verts)
                posed_body = ref_lib.base_verts + body_delta
                if posed_body_verts_map is not None:
                    posed_body_verts_map[pkey] = posed_body
            pose_weights_map[pkey] = w_scaled
            pose_surfs_map[pkey] = Metrics.prepare_body_surface(posed_body, tris_use)
    return rest_surf, pose_weights_map, pose_surfs_map


def score_osp_list(osp_items, pack, mode="fast", ref_lib=None, stress_poses=None, ignored_out=None, zaps_mode="active", zap_choices=None):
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
    eps = float(scoring_cfg.get("eps", Metrics.DEFAULT_VISIBILITY_EPS))
    eps_rest = float(scoring_cfg.get("eps_rest", Metrics.DEFAULT_EPS_REST))
    float_margin = float(scoring_cfg.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN))
    exclude_overhang = bool(scoring_cfg.get("exclude_overhang", True))
    overhang_dz = float(scoring_cfg.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ))
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)

    if zap_choices is None:
        zap_choices = load_zap_choices()
    posed_body_cache = {}
    base_rest_surf, pose_weights_map, base_pose_surfs_map = _build_pose_surfaces(
        ref_lib, stress_poses, factors, posed_body_verts_map=posed_body_cache
    )
    zapped_body_surf_cache = {(): (base_rest_surf, base_pose_surfs_map)}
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

            zapped_ref, cloth_zaps = _resolve_sset_zaps(sset, conv_sd, zap_choices, ref_lib, nif_cache, osd_cache)
            if zapped_ref is not None and zaps_mode != "all":
                z_key = tuple(np.where(zapped_ref)[0].tolist())
                if z_key not in zapped_body_surf_cache:
                    active_btris = ref_lib.base_tri_arr[~np.any(zapped_ref[ref_lib.base_tri_arr], axis=1)]
                    if len(active_btris) > 0:
                        z_rest, _, z_poses = _build_pose_surfaces(
                            ref_lib, stress_poses, factors, body_tris=active_btris, posed_body_verts_map=posed_body_cache
                        )
                        zapped_body_surf_cache[z_key] = (z_rest, z_poses)
                    else:
                        zapped_body_surf_cache[z_key] = (base_rest_surf, base_pose_surfs_map)
                active_rest_surf, active_pose_surfs_map = zapped_body_surf_cache[z_key]
            else:
                active_rest_surf, active_pose_surfs_map = base_rest_surf, base_pose_surfs_map

            sset_cloth_map = _sset_cloth_verts_map(sset, shape_map, ref_lib, ignore_patterns)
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

                z_mask = cloth_zaps.get(t_name)
                z_frac = (float(np.count_nonzero(z_mask)) / max(len(verts), 1)) if z_mask is not None else 0.0
                zap_state = "zapped" if z_frac >= 0.98 else ("partial" if z_mask is not None else "active")
                if zaps_mode == "active" and zap_state == "zapped":
                    continue
                if zaps_mode == "zapped" and zap_state != "zapped":
                    continue

                base_key = Report.make_finding_id(mod_name, rel_osp, sset_name, s_name)
                mesh_hash = Report.hash_mesh_bytes(verts.astype(np.float32).tobytes(), tris.astype(np.int32).tobytes())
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

                eval_verts, eval_tris = verts, tris
                if zaps_mode == "active" and zap_state == "partial":
                    surv_tris = tris[~np.any(z_mask[tris], axis=1)]
                    if len(surv_tris) == 0:
                        continue
                    keep_v = ~z_mask
                    remap = np.full(len(verts), -1, dtype=np.int32)
                    remap[keep_v] = np.arange(int(np.count_nonzero(keep_v)), dtype=np.int32)
                    eval_verts = verts[keep_v]
                    eval_tris = remap[surv_tris]
                    posed_by_pose = {k: v[keep_v] for k, v in posed_by_pose.items()}
                    if orig_posed_by_pose is not None:
                        orig_posed_by_pose = {k: v[keep_v] for k, v in orig_posed_by_pose.items()}

                temp_names = set(pack.get("temporary_presets", Report.DEFAULT_TEMP_PRESETS))
                per_pose, _ = Metrics.score_shape_across_poses(
                    eval_verts, eval_tris, posed_by_pose, active_rest_surf, active_pose_surfs_map,
                    orig_posed_by_pose=orig_posed_by_pose,
                    eps=eps, eps_rest=eps_rest, contact_r=contact_r, float_margin=float_margin,
                    exclude_overhang=exclude_overhang, overhang_dz=overhang_dz,
                    outer_cloth_verts=_other_cloth_verts(sset_cloth_map, s_name),
                )
                if not per_pose:
                    continue

                def _pose_rank(s):
                    return (s.pen_confirmed, s.pen_tris, s.body_poke, s.pen_max, s.spike_verts, s.fold_tris, s.crush, s.worst_edge_stretch)

                perm_poses = [s for s in per_pose if s.pose_key.split("@", 1)[0] not in temp_names]
                temp_poses = [s for s in per_pose if s.pose_key.split("@", 1)[0] in temp_names]
                worst_perm = max(perm_poses or per_pose, key=_pose_rank)
                worst_temp = max(temp_poses, key=_pose_rank) if temp_poses else None

                rec = _score_to_dict(
                    worst_perm, base_key, mod_name, rel_osp, sset_name, s_name,
                    mesh_hash=mesh_hash, delta_hash=delta_hash,
                )
                rec["zap_state"] = zap_state
                if worst_temp is not None:
                    rec["temp_worst"] = {
                        "pose_key": worst_temp.pose_key,
                        "n_contact": worst_temp.n_contact,
                        "pen_confirmed": worst_temp.pen_confirmed,
                        "pen_max": round(worst_temp.pen_max, 4),
                        "body_poke": worst_temp.body_poke,
                        "spike_verts": worst_temp.spike_verts,
                        "spike_max_dev": round(worst_temp.spike_max_dev, 3),
                        "fold_tris": worst_temp.fold_tris,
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
                        "pen_tris_legacy": s.pen_tris_legacy,
                        "pen_face_samples": s.pen_face_samples,
                        "pen_overhang": s.pen_overhang,
                        "pen_max": round(s.pen_max, 4),
                        "body_poke": s.body_poke,
                        "float_n": s.float_n,
                        "grow": s.grow if orig_posed_by_pose is not None else None,
                        "smear": s.smear,
                        "crush": s.crush,
                        "stretch_edges": s.stretch_edges,
                        "worst_edge_stretch": round(s.worst_edge_stretch, 2),
                        "spike_verts": s.spike_verts,
                        "spike_max_dev": round(s.spike_max_dev, 3),
                        "fold_tris": s.fold_tris,
                        "normal_spread": round(s.normal_spread, 1),
                    }
                    for s in per_pose
                ]
                records.append(rec)

    if ignored_out is not None:
        ignored_out.extend(sorted(ignored_shapes))

    fp = Report.build_fingerprint(
        input_osps=input_osps,
        shape_hashes=shape_hashes,
        judge_version=Metrics.JUDGE_VERSION,
        check_mode=(mode if zaps_mode == "all" else f"{mode}:{zaps_mode}"),
        resolved_presets=stress_poses,
    )
    return records, fp


SWEEP_DEFAULT_BASES = ("BustierXL", "PlusOnBaphomet", "WG1.2Only", "PlusXLOnly")


def _resolve_sweep_bases(bases_spec=None):
    if not bases_spec:
        want = list(SWEEP_DEFAULT_BASES)
    elif isinstance(bases_spec, str):
        want = [b.strip() for b in bases_spec.split(",") if b.strip()]
    else:
        want = [str(b).strip() for b in bases_spec if str(b).strip()]

    presets_by_name = {p["name"]: p for p in Config.STRESS_PRESETS}
    bust_cfg = presets_by_name["BustierXL"]
    wint_cfg = presets_by_name["WinterOnBustier"]
    plus_cfg = presets_by_name["PlusOnBaphomet"]

    raw_defs = [
        {"name": "BustierBase", "preset_xml": bust_cfg["preset_xml"], "preset_name": bust_cfg.get("preset_name", ""), "size": bust_cfg.get("size", "big")},
        {"name": "WG12", "preset_xml": wint_cfg["stack_preset_xml"], "preset_name": wint_cfg.get("stack_preset_name", ""), "size": wint_cfg.get("size", "big")},
        {"name": "BaphometBase", "preset_xml": plus_cfg["preset_xml"], "preset_name": plus_cfg.get("preset_name", ""), "size": plus_cfg.get("size", "big")},
        {"name": "PlusXL", "preset_xml": plus_cfg["stack_preset_xml"], "preset_name": plus_cfg.get("stack_preset_name", ""), "size": plus_cfg.get("size", "big")},
    ]
    resolved = {p["name"]: p["weights"] for p in Converter.resolve_stress_poses(raw_defs)}
    bust_w = dict(resolved["BustierBase"])
    for k, v in (wint_cfg.get("weights") or {}).items():
        if float(v) == 0.0:
            bust_w.pop(k, None)
        else:
            bust_w[k] = float(v)

    catalog = {
        "BustierXL": {"name": "BustierXL", "base_weights": bust_w, "ww_weights": resolved["WG12"], "diagnostic": False},
        "PlusOnBaphomet": {"name": "PlusOnBaphomet", "base_weights": resolved["BaphometBase"], "ww_weights": resolved["PlusXL"], "diagnostic": False},
        "WG1.2Only": {"name": "WG1.2Only", "base_weights": {}, "ww_weights": resolved["WG12"], "diagnostic": True},
        "PlusXLOnly": {"name": "PlusXLOnly", "base_weights": {}, "ww_weights": resolved["PlusXL"], "diagnostic": True},
    }
    out = []
    for name in want:
        if name not in catalog:
            raise ValueError(f"Unknown sweep base '{name}'. Expected one of: {', '.join(SWEEP_DEFAULT_BASES)}")
        out.append(catalog[name])
    return out


def build_sweep_schedule(base_defs, step=0.1):
    step = float(step)
    if step <= 0.0 or step > 1.0:
        raise ValueError(f"Sweep --steps must be in (0, 1], got {step}")
    n_steps = int(round(1.0 / step))
    t_vals = [round(i * step, 4) for i in range(n_steps + 1)]
    if abs(t_vals[-1] - 1.0) > 1e-4:
        t_vals.append(1.0)
    else:
        t_vals[-1] = 1.0

    schedule = []
    for b in base_defs:
        bw, ww = b["base_weights"], b["ww_weights"]
        for t in t_vals:
            w = dict(bw)
            if t > 0.0:
                for k, v in ww.items():
                    nv = w.get(k, 0.0) + float(t) * float(v)
                    if abs(nv) > 1e-6:
                        w[k] = nv
                    elif k in w:
                        del w[k]
            pkey = f"{b['name']}@{t:g}"
            schedule.append({"base": b["name"], "t": float(t), "pose_key": pkey, "weights": w, "diagnostic": bool(b["diagnostic"])})
    return t_vals, schedule


def _collect_scan_osp_items(pack, target="", only_ssets=None):
    osp_items = []
    if target:
        target = clean_path_arg(target)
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
                "mod_name": mod_name, "rel_osp": rel, "conv_osp": osp_path,
                "conv_shapedata": sd_dir, "orig_osp": orig_osp, "orig_shapedata": orig_sd,
                "slidersets": None,
            })
    else:
        for e in normalize_test_entries(pack):
            conv_mod = Converter.default_output_dir(e["orig_mod"])
            conv_osp = Converter.bs_dir(conv_mod, "SliderSets", e["rel_osp"])
            if not os.path.isfile(conv_osp):
                print(f"  [!] Skipping (no converted mod found at {conv_mod}): {e['rel_osp']}")
                continue
            osp_items.append({
                "mod_name": e["mod_name"], "rel_osp": e["rel_osp"], "conv_osp": conv_osp,
                "conv_shapedata": Converter.bs_dir(conv_mod, "ShapeData"),
                "orig_osp": e["orig_osp"], "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
                "slidersets": e["slidersets"],
            })
    if only_ssets:
        needles = [s.strip().lower() for s in only_ssets if s and s.strip()]
        filtered = []
        for item in osp_items:
            if not os.path.isfile(item["conv_osp"]):
                continue
            names = [ss.get("name", "") for ss in parse_xml_safe(item["conv_osp"]).getroot().findall("SliderSet")]
            want = item["slidersets"]
            matched = {n for n in names if (want is None or n in want) and any(nd in n.lower() for nd in needles)}
            if matched:
                cp = dict(item)
                cp["slidersets"] = matched
                filtered.append(cp)
        return filtered
    return osp_items


def score_sweep_list(
    osp_items, pack, base_defs, step=0.1, ref_lib=None, ignored_out=None,
    zaps_mode="active", zap_choices=None, only_shapes=None, export_obj_dir="", export_ts=(0.7, 1.0),
):
    if ref_lib is None:
        ref_lib = MorphEngine.ReferenceSliderLibrary(
            Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH),
            Config.REF_SLIDERSET_NAME,
        )
    if zap_choices is None:
        zap_choices = load_zap_choices()

    t_vals, schedule = build_sweep_schedule(base_defs, step=step)
    scoring_cfg = pack.get("scoring", {})
    contact_r = float(scoring_cfg.get("contact_r", Metrics.DEFAULT_CONTACT_R))
    eps = float(scoring_cfg.get("eps", Metrics.DEFAULT_VISIBILITY_EPS))
    eps_rest = float(scoring_cfg.get("eps_rest", Metrics.DEFAULT_EPS_REST))
    float_margin = float(scoring_cfg.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN))
    exclude_overhang = bool(scoring_cfg.get("exclude_overhang", True))
    overhang_dz = float(scoring_cfg.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ))
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)
    shape_needles = [s.strip().lower() for s in (only_shapes or ()) if s and s.strip()]

    # Cache posed body vertices by canonical weight key so identical (e.g. t=0.0) bodies share BodySurface
    posed_body_verts_by_wkey = {}
    wkey_of_pose = {}
    all_needed_sliders = set()
    for ent in schedule:
        w = ent["weights"]
        all_needed_sliders.update(w)
        wk = tuple((k, round(float(v), 6)) for k, v in sorted(w.items()))
        wkey_of_pose[ent["pose_key"]] = wk
        if wk not in posed_body_verts_by_wkey:
            posed_body_verts_by_wkey[wk] = (
                ref_lib.base_verts + MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, w, ref_lib.base_verts)
                if w else ref_lib.base_verts
            )

    body_surf_cache = {}

    def _get_surfs_for_tris(b_tris, z_key):
        rk = ("rest", z_key)
        if rk not in body_surf_cache:
            body_surf_cache[rk] = Metrics.prepare_body_surface(ref_lib.base_verts, b_tris, ref_lib.base_normals)
        pk_map = {}
        for ent in schedule:
            wk = wkey_of_pose[ent["pose_key"]]
            sk = ("surf", wk, z_key)
            if sk not in body_surf_cache:
                body_surf_cache[sk] = Metrics.prepare_body_surface(posed_body_verts_by_wkey[wk], b_tris)
            pk_map[ent["pose_key"]] = body_surf_cache[sk]
        return body_surf_cache[rk], pk_map

    base_rest_surf, base_pose_surfs = _get_surfs_for_tris(ref_lib.base_tri_arr, ())
    zapped_cache = {(): (base_rest_surf, base_pose_surfs, ref_lib.base_tri_arr)}
    pose_weights_map = {ent["pose_key"]: ent["weights"] for ent in schedule}
    meta_by_pkey = {ent["pose_key"]: ent for ent in schedule}

    records, shape_hashes, ignored_shapes, input_osps = [], {}, set(), []
    nif_cache, osd_cache = {}, {}
    exported_bodies = set()

    for item in osp_items:
        conv_osp = item["conv_osp"]
        if not os.path.isfile(conv_osp):
            continue
        mod_name, rel_osp = item["mod_name"], item["rel_osp"]
        input_osps.append(f"{mod_name}/{rel_osp}")
        conv_sd = item["conv_shapedata"]
        orig_osp, orig_sd = item.get("orig_osp"), item.get("orig_shapedata")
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
            df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
            if not df or not sf:
                continue
            nif_path = os.path.join(conv_sd, df, sf)
            if not os.path.isfile(nif_path):
                continue
            nif_key = Converter.norm_path_key(nif_path)
            if nif_key not in nif_cache:
                nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
            shape_map = nif_cache[nif_key]

            orig_sset = orig_sset_map.get(sset_name)
            orig_targets = {sh.text: sh.get("target") for sh in orig_sset.findall("Shape")} if orig_sset is not None else {}
            orig_df = Converter._slash(orig_sset.findtext("DataFolder")) if orig_sset is not None else df

            zapped_ref, cloth_zaps = _resolve_sset_zaps(sset, conv_sd, zap_choices, ref_lib, nif_cache, osd_cache)
            if zapped_ref is not None and zaps_mode != "all":
                z_key = tuple(np.where(zapped_ref)[0].tolist())
                if z_key not in zapped_cache:
                    act_bt = ref_lib.base_tri_arr[~np.any(zapped_ref[ref_lib.base_tri_arr], axis=1)]
                    if len(act_bt) > 0:
                        zr, zp = _get_surfs_for_tris(act_bt, z_key)
                        zapped_cache[z_key] = (zr, zp, act_bt)
                    else:
                        zapped_cache[z_key] = (base_rest_surf, base_pose_surfs, ref_lib.base_tri_arr)
                active_rest_surf, active_pose_surfs, active_btris = zapped_cache[z_key]
            else:
                z_key = ()
                active_rest_surf, active_pose_surfs, active_btris = base_rest_surf, base_pose_surfs, ref_lib.base_tri_arr

            sset_cloth_map = _sset_cloth_verts_map(sset, shape_map, ref_lib, ignore_patterns)
            for sh in sset.findall("Shape"):
                t_name, s_name = sh.get("target"), sh.text
                if is_ignored_helper_shape(s_name, t_name, ignore_patterns):
                    ignored_shapes.add(str(s_name or t_name))
                    continue
                if shape_needles and not any(nd in (s_name or "").lower() for nd in shape_needles):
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

                z_mask = cloth_zaps.get(t_name)
                z_frac = (float(np.count_nonzero(z_mask)) / max(len(verts), 1)) if z_mask is not None else 0.0
                zap_state = "zapped" if z_frac >= 0.98 else ("partial" if z_mask is not None else "active")
                if zaps_mode == "active" and zap_state == "zapped":
                    continue
                if zaps_mode == "zapped" and zap_state != "zapped":
                    continue

                base_key = Report.make_finding_id(mod_name, rel_osp, sset_name, s_name)
                mesh_hash = Report.hash_mesh_bytes(verts.astype(np.float32).tobytes(), tris.astype(np.int32).tobytes())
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

                eval_verts, eval_tris = verts, tris
                if zaps_mode == "active" and zap_state == "partial":
                    surv_tris = tris[~np.any(z_mask[tris], axis=1)]
                    if len(surv_tris) == 0:
                        continue
                    keep_v = ~z_mask
                    remap = np.full(len(verts), -1, dtype=np.int32)
                    remap[keep_v] = np.arange(int(np.count_nonzero(keep_v)), dtype=np.int32)
                    eval_verts = verts[keep_v]
                    eval_tris = remap[surv_tris]
                    posed_by_pose = {k: v[keep_v] for k, v in posed_by_pose.items()}
                    if orig_posed_by_pose is not None:
                        orig_posed_by_pose = {k: v[keep_v] for k, v in orig_posed_by_pose.items()}

                if export_obj_dir:
                    for ent in schedule:
                        if any(abs(ent["t"] - tx) <= 1e-4 for tx in export_ts):
                            pk = ent["pose_key"]
                            safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"{sset_name}__{s_name}__{pk}")
                            write_obj(os.path.join(export_obj_dir, safe + ".obj"), posed_by_pose[pk], eval_tris)
                            bk = (wkey_of_pose[pk], z_key)
                            if bk not in exported_bodies:
                                safe_b = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"_body__{pk}")
                                write_obj(os.path.join(export_obj_dir, safe_b + ".obj"), posed_body_verts_by_wkey[wkey_of_pose[pk]], active_btris)
                                exported_bodies.add(bk)

                per_pose, _ = Metrics.score_shape_across_poses(
                    eval_verts, eval_tris, posed_by_pose, active_rest_surf, active_pose_surfs,
                    orig_posed_by_pose=orig_posed_by_pose,
                    eps=eps, eps_rest=eps_rest, contact_r=contact_r, float_margin=float_margin,
                    exclude_overhang=exclude_overhang, overhang_dz=overhang_dz,
                    outer_cloth_verts=_other_cloth_verts(sset_cloth_map, s_name),
                )
                if not per_pose:
                    continue

                def _pose_rank(s):
                    return (s.pen_confirmed, s.pen_tris, s.body_poke, s.pen_max, s.spike_verts, s.fold_tris, s.crush, s.worst_edge_stretch)

                gated_scores = [s for s in per_pose if not meta_by_pkey[s.pose_key]["diagnostic"]]
                worst_rep = max(gated_scores or per_pose, key=_pose_rank)
                rec = _score_to_dict(
                    worst_rep, base_key, mod_name, rel_osp, sset_name, s_name,
                    mesh_hash=mesh_hash, delta_hash=delta_hash,
                )
                rec["zap_state"] = zap_state

                sweep_by_base = {}
                for bdef in base_defs:
                    bn = bdef["name"]
                    b_scores = [s for s in per_pose if meta_by_pkey[s.pose_key]["base"] == bn]
                    b_scores.sort(key=lambda s: meta_by_pkey[s.pose_key]["t"])
                    if not b_scores:
                        continue
                    fail_checks = {
                        "Conf": lambda sc: (sc.pen_confirmed > 0 or sc.pen_tris > 0),
                        "body_poke": lambda sc: (sc.body_poke > 0),
                        "Spk": lambda sc: (sc.spike_verts > 0 or sc.fold_tris > 0),
                        "Crsh": lambda sc: (sc.crush > 0),
                        "stretch": lambda sc: (sc.stretch_edges > 0 or sc.worst_edge_stretch >= 6.0),
                    }
                    first_fail_t = {}
                    for cname, pred in fail_checks.items():
                        hit = next((meta_by_pkey[sc.pose_key]["t"] for sc in b_scores if pred(sc)), None)
                        first_fail_t[cname] = round(hit, 4) if hit is not None else None
                    non_none = [v for v in first_fail_t.values() if v is not None]
                    first_fail_t["any"] = min(non_none) if non_none else None

                    w_overall = max(b_scores, key=_pose_rank)
                    w_conf = max(b_scores, key=lambda s: (s.pen_confirmed, s.pen_tris, s.pen_max))
                    w_poke = max(b_scores, key=lambda s: s.body_poke)
                    w_spk = max(b_scores, key=lambda s: (s.spike_verts, s.fold_tris, s.normal_spread))
                    w_crsh = max(b_scores, key=lambda s: s.crush)
                    w_str = max(b_scores, key=lambda s: (s.stretch_edges, s.worst_edge_stretch))

                    sweep_by_base[bn] = {
                        "diagnostic": bool(bdef["diagnostic"]),
                        "t_values": [meta_by_pkey[sc.pose_key]["t"] for sc in b_scores],
                        "float_n_by_t": {f"{meta_by_pkey[sc.pose_key]['t']:g}": int(sc.float_n) for sc in b_scores},
                        "worst": {
                            "pen_confirmed": int(max(s.pen_confirmed for s in b_scores)),
                            "pen_tris": int(max(s.pen_tris for s in b_scores)),
                            "pen_max": round(float(max(s.pen_max for s in b_scores)), 4),
                            "body_poke": int(max(s.body_poke for s in b_scores)),
                            "spike_verts": int(max(s.spike_verts for s in b_scores)),
                            "fold_tris": int(max(s.fold_tris for s in b_scores)),
                            "crush": int(max(s.crush for s in b_scores)),
                            "stretch_edges": int(max(s.stretch_edges for s in b_scores)),
                            "worst_edge_stretch": round(float(max(s.worst_edge_stretch for s in b_scores)), 2),
                            "float_n": int(max(s.float_n for s in b_scores)),
                        },
                        "worst_t": {
                            "overall": meta_by_pkey[w_overall.pose_key]["t"],
                            "Conf": meta_by_pkey[w_conf.pose_key]["t"] if (w_conf.pen_confirmed > 0 or w_conf.pen_tris > 0) else None,
                            "body_poke": meta_by_pkey[w_poke.pose_key]["t"] if w_poke.body_poke > 0 else None,
                            "Spk": meta_by_pkey[w_spk.pose_key]["t"] if (w_spk.spike_verts > 0 or w_spk.fold_tris > 0) else None,
                            "Crsh": meta_by_pkey[w_crsh.pose_key]["t"] if w_crsh.crush > 0 else None,
                            "stretch": meta_by_pkey[w_str.pose_key]["t"] if (w_str.stretch_edges > 0 or w_str.worst_edge_stretch >= 6.0) else None,
                        },
                        "first_fail_t": first_fail_t,
                    }

                rec["sweep"] = sweep_by_base
                rec["per_pose"] = [
                    {
                        "pose_key": s.pose_key,
                        "base": meta_by_pkey[s.pose_key]["base"],
                        "t": meta_by_pkey[s.pose_key]["t"],
                        "n_contact": s.n_contact,
                        "area_contact": round(s.area_contact, 4),
                        "pen_confirmed": s.pen_confirmed,
                        "pen_suspect": s.pen_suspect,
                        "pen_area_confirmed": round(s.pen_area_confirmed, 4),
                        "pen_tris": s.pen_tris,
                        "pen_tris_legacy": s.pen_tris_legacy,
                        "pen_face_samples": s.pen_face_samples,
                        "pen_overhang": s.pen_overhang,
                        "pen_max": round(s.pen_max, 4),
                        "body_poke": s.body_poke,
                        "smear": s.smear,
                        "crush": s.crush,
                        "stretch_edges": s.stretch_edges,
                        "worst_edge_stretch": round(s.worst_edge_stretch, 2),
                        "spike_verts": s.spike_verts,
                        "spike_max_dev": round(s.spike_max_dev, 3),
                        "fold_tris": s.fold_tris,
                        "normal_spread": round(s.normal_spread, 1),
                        "float_n": s.float_n,
                    }
                    for s in per_pose
                ]
                records.append(rec)

    if ignored_out is not None:
        ignored_out.extend(sorted(ignored_shapes))

    fp = Report.build_fingerprint(
        input_osps=input_osps,
        shape_hashes=shape_hashes,
        judge_version=Metrics.JUDGE_VERSION,
        check_mode=f"sweep:{step:g}:{zaps_mode}",
        resolved_presets=[{"name": ent["pose_key"], "weights": ent["weights"], "targets": [], "min_weight": 0.0} for ent in schedule],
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
            sys.executable, os.path.join(REPO_ROOT, "Converter.py"),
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

    zaps_mode = getattr(args, "zaps", "active") or "active"
    print(f"\n[+] Scoring converted shapes ({mode} mode, zaps={zaps_mode})...")
    ignored_shapes = []
    records, fp = score_osp_list(osp_items, pack, mode=mode, ignored_out=ignored_shapes, zaps_mode=zaps_mode)
    temp_sum = summarize_temp_presets(records)
    report_txt = Report.format_summary_report(
        records, fp, title=f"DV Bench Run {run_id} ({mode})",
        temp_summary=temp_sum, ignored_shapes=ignored_shapes,
        ceiling_labels=(load_ceiling_labels() or None),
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

    if args.preview:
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

    zaps_mode = getattr(args, "zaps", "active") or "active"
    print(f"[+] Read-only scan '{run_id}' ({mode} mode, zaps={zaps_mode}) on {len(osp_items)} .osp(s)...")
    ignored_shapes = []
    records, fp = score_osp_list(osp_items, pack, mode=mode, ignored_out=ignored_shapes, zaps_mode=zaps_mode)
    temp_sum = summarize_temp_presets(records)
    report_txt = Report.format_summary_report(
        records, fp, title=f"DV Scan ({mode})", temp_summary=temp_sum, ignored_shapes=ignored_shapes,
        ceiling_labels=(load_ceiling_labels() or None),
    )
    extra = {"run_id": run_id, "mode": mode, "ignored_shapes": ignored_shapes}
    Report.save_run_json(os.path.join(run_dir, "scorecard.json"), records, fp, extra=extra)
    Report.save_run_json(os.path.join(RUNS_DIR, "latest.json"), records, fp, extra=extra)
    print("\n" + report_txt)
    print(f"\n[✓] Scan saved to: {run_dir}")
    return 0


def cmd_sweep(args):
    if args.export_obj and not args.only_shape:
        raise ValueError("--export-obj requires --only-shape (to avoid exporting OBJs for the whole test pack).")

    pack = load_test_pack(args.pack)
    base_defs = _resolve_sweep_bases(args.bases)
    zaps_mode = getattr(args, "zaps", "active") or "active"
    run_id, run_dir = _create_unique_run_dir(prefix="sweep_")
    work_root = os.path.join(run_dir, "converted")

    if args.convert:
        entries = normalize_test_entries(pack)
        if args.only_sliderset:
            needles = [s.strip().lower() for s in args.only_sliderset if s and s.strip()]
            entries = [e for e in entries if e["slidersets"] is None or any(any(nd in sn.lower() for nd in needles) for sn in e["slidersets"])]
        batches = group_converter_batches(entries)
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["DV_NO_PY_PAUSE"] = "1"
        batch_out_dirs = {}
        for idx, b in enumerate(batches, 1):
            out_sub = os.path.join(work_root, f"{idx:02d}_{b['mod_name']}")
            cmd = [sys.executable, os.path.join(REPO_ROOT, "Converter.py"), *b["osps"], "--out", out_sub, "--no-mo2", "--no-last-run"]
            if b["slidersets"] is not None:
                for sname in sorted(b["slidersets"]):
                    cmd.extend(["--only-sliderset", sname])
            proc = subprocess.run(cmd, cwd=SCRIPT_DIR, env=env, check=False)
            if proc.returncode != 0:
                raise RuntimeError(f"Converter.py failed on batch '{b['mod_name']}' with exit code {proc.returncode}")
            batch_out_dirs[(Converter.norm_path_key(b["orig_mod"]), b["slidersets"] is not None)] = out_sub
        osp_items = [
            {
                "mod_name": e["mod_name"], "rel_osp": e["rel_osp"],
                "conv_osp": Converter.bs_dir(batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)], "SliderSets", e["rel_osp"]),
                "conv_shapedata": Converter.bs_dir(batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)], "ShapeData"),
                "orig_osp": e["orig_osp"], "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
                "slidersets": e["slidersets"],
            }
            for e in entries
        ]
    else:
        osp_items = _collect_scan_osp_items(pack, target=args.target, only_ssets=args.only_sliderset)

    if not osp_items:
        raise ValueError("No matching converted .osp files found to sweep.")

    export_ts = tuple(float(x.strip()) for x in str(args.export_t).split(",") if x.strip())
    t0 = time.perf_counter()
    print(f"[+] Weight sweep '{run_id}' (bases={[b['name'] for b in base_defs]}, step={args.steps:g}, zaps={zaps_mode}) on {len(osp_items)} .osp(s)...")
    ignored_shapes = []
    records, fp = score_sweep_list(
        osp_items, pack, base_defs, step=args.steps, ignored_out=ignored_shapes, zaps_mode=zaps_mode,
        only_shapes=args.only_shape, export_obj_dir=clean_path_arg(args.export_obj) if args.export_obj else "",
        export_ts=export_ts,
    )
    dt = time.perf_counter() - t0
    report_txt = Report.format_sweep_report(
        records, fp, title=f"DV Weight Sweep {run_id}", runtime_s=dt, ignored_shapes=ignored_shapes,
        ceiling_labels=(load_ceiling_labels() or None),
    )

    extra = {"run_id": run_id, "mode": "sweep", "bases": [b["name"] for b in base_defs], "steps": float(args.steps), "runtime_s": round(dt, 2), "ignored_shapes": ignored_shapes}
    Report.save_run_json(os.path.join(run_dir, "scorecard.json"), records, fp, extra=extra)
    with open(os.path.join(run_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(report_txt + "\n")
    Report.save_run_json(os.path.join(RUNS_DIR, "latest.json"), records, fp, extra=extra)
    print("\n" + report_txt)

    bpath = _baseline_path("sweep")
    if os.path.isfile(bpath):
        base_data = Report.load_run_json(bpath)
        temp_names, temp_caps = _pack_temp_settings(pack)
        cmp_txt, cmp_sum = Report.format_compare_report(
            base_data["records"], records, base_data["fingerprint"], fp,
            label_a="Baseline(sweep)", label_b=run_id, temp_names=temp_names, temp_caps=temp_caps,
        )
        with open(os.path.join(run_dir, "compare.json"), "w", encoding="utf-8") as f:
            json.dump(cmp_sum, f, indent=2, sort_keys=True)
        print("\n" + cmp_txt)

    if args.convert and (not args.keep_converted) and os.path.isdir(work_root):
        shutil.rmtree(work_root, ignore_errors=True)
    print(f"\n[✓] Sweep finished in {dt:.1f}s -> {run_dir}")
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


def _init_visual_labels_template(path, force=False):
    if os.path.isfile(path) and not force:
        print(f"[!] Labels file already exists: {path} (use --force to overwrite)")
        return False
    template = {
        "default_preset": "WinterOnBustier",
        "default_scale": 1.0,
        "notes": "Fill 'label' with: clean, minor, or clipping. Leave 'shape' blank or omit it to check the whole outfit (SliderSet).",
        "items": [
            {"sliderset": "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA", "shape": "QueenMarika_Dress", "label": "", "preset": "WinterOnBustier"},
            {"sliderset": "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA", "shape": "QueenMarika_Dress_ClothInside", "label": "", "preset": "WinterOnBustier"},
            {"sliderset": "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA", "shape": "QueenMarika_Dress_Neck", "label": "", "preset": "WinterOnBustier"},
            {"sliderset": "Bikini Replacer - Steel Pauldron Armor (3BA)", "label": "", "preset": "PlusOnBaphomet"},
            {"sliderset": "Bikini Replacer - Blades Armor (3BA)", "label": "", "preset": "WinterOnBustier"},
            {"sliderset": "BWY 3BA - clothes farmclothes01 torsof", "label": "", "preset": "PlusOnBaphomet"},
            {"sliderset": "BWY 3BA - clothes merchantclothes torsof", "label": "", "preset": "PlusOnBaphomet"},
            {"sliderset": "Bikini Replacer - Nord Plate Armor (3BA)", "shape": "T1 buckles", "label": "", "preset": "WinterOnBustier"},
            {"sliderset": "Bikini Replacer - Nord Plate Armor (3BA)", "shape": "T3 plate left", "label": "", "preset": "WinterOnBustier"},
        ],
    }
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(template, f, indent=2)
        f.write("\n")
    print(f"[✓] Wrote visual labels template -> {path}")
    return True


def _preset_search_roots():
    mo2_dir = os.path.dirname(Config.MO2_EXE_PATH) if Config.MO2_EXE_PATH else ""
    mods_dir = Config.MODS_DIR or os.path.dirname(Config.INPUT_MOD_PATH.rstrip(r"\/"))
    roots = [
        os.path.join(os.path.dirname(os.path.dirname(Config.REF_BODY_OSP_PATH)), "SliderPresets"),
        Converter.bs_dir(os.path.join(mo2_dir, "overwrite"), "SliderPresets") if mo2_dir else "",
    ]
    if mods_dir and os.path.isdir(mods_dir):
        roots.extend(
            Converter.bs_dir(e.path, "SliderPresets")
            for e in os.scandir(mods_dir)
            if e.is_dir() and os.path.isdir(Converter.bs_dir(e.path, "SliderPresets"))
        )
    return roots


def _resolve_item_weights(item, labels_cfg, pose_map, search_roots):
    preset_name = str(item.get("preset") or "").strip()
    preset_xml = str(item.get("preset_xml") or "").strip()
    raw_weights = item.get("weights") or {}
    if not preset_name and not preset_xml and not raw_weights:
        preset_name = str(labels_cfg.get("default_preset") or "WinterOnBustier").strip()

    weights = {}
    view_tag = preset_name or "custom"
    if preset_xml:
        xml_path = Converter.find_preset_xml(preset_xml, search_roots, str(item.get("preset_xml_name") or ""))
        if not xml_path:
            raise FileNotFoundError(f"Preset XML not found: {preset_xml}")
        p_lbl, xml_w = Converter.load_bodyslide_preset_weights(
            xml_path, str(item.get("preset_xml_name") or ""), str(item.get("size") or "big")
        )
        weights.update(xml_w)
        view_tag = p_lbl
    elif preset_name:
        key_l = preset_name.lower()
        match = next((v for k, v in pose_map.items() if k.lower() == key_l), None)
        if match is None:
            raise KeyError(f"Preset '{preset_name}' not found in Config.STRESS_PRESETS")
        weights.update(match["weights"])
        view_tag = match["name"]

    for k, v in raw_weights.items():
        weights[str(k)] = float(v)
    scale = float(item.get("scale", labels_cfg.get("default_scale", 1.0)))
    scaled = {k: float(v) * scale for k, v in weights.items() if abs(float(v) * scale) > 1e-6}
    if abs(scale - 1.0) > 1e-4:
        view_tag = f"{view_tag}x{scale:g}"
    return view_tag, scaled


def _index_converted_shapes(pack, target_override=""):
    sources = []
    if target_override:
        sources.append((clean_path_arg(target_override), None))
    else:
        preview_name = pack.get("preview_mod_name", "[NoDelete] DV Bench Preview").strip()
        mods_root = Config.MODS_DIR or os.path.dirname(Config.INPUT_MOD_PATH.rstrip(r"\/"))
        preview_dir = os.path.join(mods_root, preview_name)
        if os.path.isfile(os.path.join(preview_dir, PREVIEW_MARKER)):
            sources.append((preview_dir, None))
        else:
            for e in normalize_test_entries(pack):
                conv_mod = Converter.default_output_dir(e["orig_mod"])
                if os.path.isdir(Converter.bs_dir(conv_mod, "SliderSets")):
                    sources.append((conv_mod, e["rel_osp"]))

    index = {}
    for mod_dir, only_rel in sources:
        sets_dir = Converter.bs_dir(mod_dir, "SliderSets")
        sd_dir = Converter.bs_dir(mod_dir, "ShapeData")
        osps = [os.path.join(sets_dir, only_rel)] if only_rel else Converter.list_osps(sets_dir)
        for osp_path in osps:
            if not os.path.isfile(osp_path):
                continue
            for sset in parse_xml_safe(osp_path).getroot().findall("SliderSet"):
                sname = sset.get("name", "")
                for sh in sset.findall("Shape"):
                    sh_name = sh.text or ""
                    key = (sname.lower(), sh_name.lower())
                    if key not in index:
                        index[key] = (sset, sd_dir, sname, sh_name, sh.get("target"))
    return index


def _find_matching_shapes(shape_index, want_ss, want_sh):
    ss_low = want_ss.lower()
    sh_low = want_sh.lower()
    if sh_low:
        exact = shape_index.get((ss_low, sh_low))
        if exact is not None:
            return [exact]
        if ss_low:
            sub = next((v for (sk, hk), v in shape_index.items() if ss_low in sk and hk == sh_low), None)
            if sub is not None:
                return [sub]
        return []

    exact_list = [v for (sk, _), v in shape_index.items() if sk == ss_low]
    if exact_list:
        return exact_list
    if ss_low:
        matched_ss = next((v[2] for (sk, _), v in shape_index.items() if ss_low in sk), None)
        if matched_ss is not None:
            m_low = matched_ss.lower()
            return [v for (sk, _), v in shape_index.items() if sk == m_low]
    return []


def _judge_clip_label(s1):
    pct = (100.0 * s1.pen_confirmed / s1.n_contact) if s1.n_contact > 0 else 0.0
    if s1.pen_confirmed <= 2 and s1.pen_tris <= 2 and s1.body_poke < 10 and s1.pen_max <= 0.10:
        return "clean"
    if s1.body_poke >= 40:
        return "clipping"
    if (s1.pen_confirmed == 0 and s1.pen_tris == 0 and s1.body_poke >= 10) or pct <= 1.5 or s1.pen_max <= 0.35:
        return "minor"
    return "clipping"


def _judge_distort_label(s1):
    smear_pct = (100.0 * s1.smear / s1.tris_count) if s1.tris_count > 0 else 0.0
    fold_pct = (100.0 * s1.fold_tris / s1.tris_count) if s1.tris_count > 0 else 0.0
    if s1.spike_verts > 0 or fold_pct >= 5.0 or (s1.worst_edge_stretch >= 8.0 and s1.stretch_edges > 0) or smear_pct >= 30.0:
        return "spiky"
    if fold_pct >= 1.5 or s1.crush >= 15 or smear_pct >= 12.0 or s1.stretch_edges >= 2:
        return "minor"
    return "clean"


def _evaluate_shape_entry(sset, sd_dir, sset_name, sh_name, t_name, view_tag, view_w, ref_lib, zapped_ref, z_mask, nif_cache, osd_cache, body_cache, zaps_mode="active", ignore_patterns=DEFAULT_IGNORE_SHAPE_PATTERNS):
    df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
    nif_path = os.path.join(sd_dir, df, sf)
    if not os.path.isfile(nif_path):
        return None
    nif_key = Converter.norm_path_key(nif_path)
    if nif_key not in nif_cache:
        nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
    shape_map = nif_cache[nif_key]
    shape_obj = shape_map.get(sh_name)
    if shape_obj is None:
        return None
    verts, _, tris, applied_xf = MorphEngine.extract_shape_data(shape_obj, ref_tree=ref_lib.base_tree)
    other_v = _other_cloth_verts(_sset_cloth_verts_map(sset, shape_map, ref_lib, ignore_patterns), sh_name)
    if len(verts) == 0 or len(tris) == 0:
        return None

    z_frac = (float(np.count_nonzero(z_mask)) / max(len(verts), 1)) if z_mask is not None else 0.0
    zap_state = "zapped" if z_frac >= 0.98 else ("partial" if z_mask is not None else "active")
    if zaps_mode == "active" and zap_state == "zapped":
        return None
    if zaps_mode == "zapped" and zap_state != "zapped":
        return None

    conv_deltas = _read_osp_shape_deltas(sset, sd_dir, df, t_name, len(verts), applied_xf, set(view_w), osd_cache)
    posed_by_fac = {}
    for fac in (1.0, 0.75, 0.50, 0.25):
        pkey = f"{view_tag}@{fac:g}"
        w_f = {k: v * fac for k, v in view_w.items()}
        posed_by_fac[pkey] = verts + MorphEngine.stack_weighted_deltas(conv_deltas, w_f, verts)

    eval_verts, eval_tris = verts, tris
    if zaps_mode == "active" and zap_state == "partial":
        surv_tris = tris[~np.any(z_mask[tris], axis=1)]
        if len(surv_tris) == 0:
            return None
        keep_v = ~z_mask
        remap = np.full(len(verts), -1, dtype=np.int32)
        remap[keep_v] = np.arange(int(np.count_nonzero(keep_v)), dtype=np.int32)
        eval_verts = verts[keep_v]
        eval_tris = remap[surv_tris]
        posed_by_fac = {k: v[keep_v] for k, v in posed_by_fac.items()}

    active_btris = ref_lib.base_tri_arr
    z_key = ()
    if zapped_ref is not None and zaps_mode != "all":
        cand_bt = ref_lib.base_tri_arr[~np.any(zapped_ref[ref_lib.base_tri_arr], axis=1)]
        if len(cand_bt) > 0:
            active_btris = cand_bt
            z_key = tuple(np.where(zapped_ref)[0].tolist())

    rest_key = ("rest", z_key)
    if rest_key not in body_cache:
        body_cache[rest_key] = Metrics.prepare_body_surface(ref_lib.base_verts, active_btris, ref_lib.base_normals)
    rest_surf = body_cache[rest_key]

    surfs_by_fac = {}
    for fac in (1.0, 0.75, 0.50, 0.25):
        pkey = f"{view_tag}@{fac:g}"
        w_f = {k: v * fac for k, v in view_w.items()}
        if ("verts", pkey) not in body_cache:
            body_cache[("verts", pkey)] = ref_lib.base_verts + MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, w_f, ref_lib.base_verts)
        b_posed = body_cache[("verts", pkey)]
        if ("surf", pkey, z_key) not in body_cache:
            body_cache[("surf", pkey, z_key)] = Metrics.prepare_body_surface(b_posed, active_btris)
        surfs_by_fac[pkey] = body_cache[("surf", pkey, z_key)]

    per_fac, _ = Metrics.score_shape_across_poses(
        eval_verts, eval_tris, posed_by_fac, rest_surf, surfs_by_fac,
        eps=Metrics.DEFAULT_VISIBILITY_EPS, exclude_overhang=True, overhang_dz=Metrics.DEFAULT_OVERHANG_DZ,
        outer_cloth_verts=other_v,
    )
    s1 = per_fac[0]
    oracle = Metrics.build_rest_oracle(eval_verts, eval_tris, rest_surf, outer_cloth_verts=other_v)
    q1 = Metrics.query_signed_distance(posed_by_fac[f"{view_tag}@1"], surfs_by_fac[f"{view_tag}@1"], eps=Metrics.DEFAULT_VISIBILITY_EPS)
    depths = np.maximum(0.0, -q1["signed_dist"][oracle["vert_ok"] & q1["confirmed"]])
    d_hist = {
        "le_0.1": int(np.count_nonzero(depths <= 0.10)),
        "0.1_0.25": int(np.count_nonzero((depths > 0.10) & (depths <= 0.25))),
        "0.25_0.5": int(np.count_nonzero((depths > 0.25) & (depths <= 0.50))),
        "0.5_1.0": int(np.count_nonzero((depths > 0.50) & (depths <= 1.00))),
        "gt_1.0": int(np.count_nonzero(depths > 1.00)),
    }
    pct = (100.0 * s1.pen_confirmed / s1.n_contact) if s1.n_contact > 0 else 0.0
    smear_pct = (100.0 * s1.smear / s1.tris_count) if s1.tris_count > 0 else 0.0
    return {
        "sset": sset_name, "shape": sh_name, "zap_state": zap_state,
        "clip_judge": _judge_clip_label(s1), "distort_judge": _judge_distort_label(s1),
        "s1": s1, "per_fac": per_fac, "pct": pct, "smear_pct": smear_pct,
        "rest_in": int(np.count_nonzero(~oracle["vert_ok"])), "d_hist": d_hist, "n_depths": len(depths),
        "applied_xf": bool(applied_xf is not None),
        "posed1": posed_by_fac[f"{view_tag}@1"], "eval_tris": eval_tris, "active_btris": active_btris,
        "mesh_hash": Report.hash_mesh_bytes(verts.astype(np.float32).tobytes(), tris.astype(np.int32).tobytes()),
        "delta_hash": _hash_deltas(conv_deltas),
    }


def _run_interactive_pick(args, pack, shape_index, ref_lib, pose_map, search_roots, zap_choices, nif_cache, osd_cache, body_cache):
    zaps_mode = getattr(args, "zaps", "active") or "active"
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)
    labels_cfg = {}
    if os.path.isfile(clean_path_arg(args.labels)):
        with open(clean_path_arg(args.labels), "r", encoding="utf-8") as f:
            labels_cfg = json.load(f)
    item_stub = {}
    if getattr(args, "preset_xml", ""):
        item_stub["preset_xml"] = args.preset_xml
    elif getattr(args, "preset", ""):
        item_stub["preset"] = args.preset
    elif labels_cfg.get("default_preset"):
        p_def = str(labels_cfg["default_preset"])
        if p_def.lower().endswith(".xml"):
            item_stub["preset_xml"] = p_def
        else:
            item_stub["preset"] = p_def
    view_tag, view_w = _resolve_item_weights(item_stub, labels_cfg, pose_map, search_roots)
    print(f"[+] Scanning shapes for interactive triage ({view_tag}, zaps={zaps_mode})...")

    sset_zap_cache, evals = {}, []
    for (sset, sd_dir, sset_name, sh_name, t_name) in sorted(shape_index.values(), key=lambda x: (x[2].lower(), x[3].lower())):
        if is_ignored_helper_shape(sh_name, t_name, ignore_patterns) or Config.is_body_part_name(t_name, sh_name):
            continue
        df, sf = Converter._slash(sset.findtext("DataFolder")), Converter._slash(sset.findtext("SourceFile"))
        nif_path = os.path.join(sd_dir, df, sf)
        if not os.path.isfile(nif_path):
            continue
        nif_key = Converter.norm_path_key(nif_path)
        if nif_key not in nif_cache:
            nif_cache[nif_key] = {s.name: s for s in MorphEngine.pynifly.NifFile(nif_path).shapes}
        sobj = nif_cache[nif_key].get(sh_name)
        if sobj is None:
            continue
        v_chk, _, _, _ = MorphEngine.extract_shape_data(sobj, ref_tree=ref_lib.base_tree)
        if len(v_chk) == 0 or MorphEngine.is_reference_body_shape(v_chk, ref_lib.base_tree):
            continue
        if len(v_chk) == len(ref_lib.base_verts) and float(np.max(np.linalg.norm(v_chk - ref_lib.base_verts, axis=1))) < 0.1:
            continue
        if sset_name not in sset_zap_cache:
            sset_zap_cache[sset_name] = _resolve_sset_zaps(sset, sd_dir, zap_choices, ref_lib, nif_cache, osd_cache)
        z_ref, cloth_z = sset_zap_cache[sset_name]
        ev = _evaluate_shape_entry(
            sset, sd_dir, sset_name, sh_name, t_name, view_tag, view_w, ref_lib, z_ref, cloth_z.get(t_name),
            nif_cache, osd_cache, body_cache, zaps_mode=zaps_mode,
        )
        if ev is not None:
            evals.append(ev)

    if not evals:
        raise RuntimeError("No matching shapes found to triage.")

    dedup = {}
    for ev in evals:
        gk = (ev["mesh_hash"], ev["delta_hash"])
        if gk not in dedup:
            dedup[gk] = ev
    pool = list(dedup.values())

    want = max(1, int(getattr(args, "count", 12) or 12))
    n_each = max(1, math.ceil(want / 3))
    picked, seen_k = [], set()
    by_clip = sorted(pool, key=lambda e: (-e["s1"].pen_confirmed, -e["s1"].body_poke, -e["s1"].pen_max, e["sset"], e["shape"]))
    by_dist = sorted(pool, key=lambda e: (-e["s1"].spike_verts, -e["s1"].fold_tris, -e["s1"].crush, -e["s1"].worst_edge_stretch, -e["smear_pct"]))
    by_border = sorted(
        pool,
        key=lambda e: (
            0 if (e["clip_judge"] in ("clean", "minor") and e["distort_judge"] in ("clean", "minor")) else 1,
            abs(e["s1"].pen_max - 0.12), e["s1"].spike_verts,
        ),
    )
    for bucket, quota in ((by_clip, n_each), (by_dist, n_each), (by_border, want)):
        added = 0
        for ev in bucket:
            if len(picked) >= want or added >= quota:
                break
            k = (ev["sset"], ev["shape"])
            if k not in seen_k:
                seen_k.add(k)
                picked.append(ev)
                added += 1

    picked.sort(key=lambda e: (e['sset'].lower(), e['shape'].lower()))

    c_map = {"c": "clean", "clean": "clean", "m": "minor", "minor": "minor", "x": "clipping", "clip": "clipping", "clipping": "clipping"}
    d_map = {"c": "clean", "clean": "clean", "m": "minor", "minor": "minor", "s": "spiky", "spiky": "spiky", "d": "spiky", "distorted": "spiky"}
    items = []
    print(f"\n[+] Interactive Outfit Studio Triage: {len(picked)} shapes selected (unique from {len(evals)} {zaps_mode} shapes).")
    print("    In Outfit Studio: open the SliderSet, solo/toggle the Shape name below, apply the preset, and rate Clip + Distort.")
    for idx, ev in enumerate(picked, 1):
        s1 = ev["s1"]
        cl_str = ",".join(f"{c['label']}@{c['max_depth']:.2f}" for c in (s1.clusters or [])[:3]) or "none"
        print(f"\n[{idx}/{len(picked)}] {ev['sset']}  ::  {ev['shape']}  [{ev['zap_state']}]")
        print(f"    Preset: {view_tag} | Regions: {cl_str}")
        print(f"    Judge : Clip={ev['clip_judge']} ({s1.pen_confirmed}v/{ev['pct']:.1f}%, poke={s1.body_poke}, maxD={s1.pen_max:.2f}) | Distort={ev['distort_judge']} (spk={s1.spike_verts}, fld={s1.fold_tris}, crsh={s1.crush}, smr={ev['smear_pct']:.1f}%, wEdge={s1.worst_edge_stretch:.1f})")
        while True:
            ans_c = input("    Your CLIP rating    [c=clean, m=minor, x=clipping, k=skip, q=save&quit]: ").strip().lower()
            if ans_c in ("k", "skip"):
                ans_c = None
                break
            if ans_c in ("q", "quit"):
                ans_c = "QUIT"
                break
            if ans_c in c_map:
                ans_c = c_map[ans_c]
                break
        if ans_c == "QUIT":
            break
        if ans_c is None:
            continue
        while True:
            ans_d = input("    Your DISTORT rating [c=clean, m=minor, s=spiky]: ").strip().lower()
            if ans_d in d_map:
                ans_d = d_map[ans_d]
                break
        entry = {"sliderset": ev["sset"], "shape": ev["shape"], "clip_label": ans_c, "distort_label": ans_d}
        if item_stub.get("preset_xml"):
            entry["preset_xml"] = item_stub["preset_xml"]
        else:
            entry["preset"] = view_tag
        items.append(entry)

    if items:
        labels_path = clean_path_arg(args.labels)
        if getattr(args, "append", False) and os.path.isfile(labels_path):
            with open(labels_path, "r", encoding="utf-8") as f:
                out_cfg = json.load(f)
            existing = list(out_cfg.get("items", []))
            seen_items = {(i.get("sliderset", ""), i.get("shape", ""), i.get("preset", ""), i.get("preset_xml", "")) for i in existing}
            existing.extend(i for i in items if (i.get("sliderset", ""), i.get("shape", ""), i.get("preset", ""), i.get("preset_xml", "")) not in seen_items)
            out_cfg["items"] = existing
        else:
            out_cfg = {"default_preset": (item_stub.get("preset") or "WinterOnBustier"), "default_scale": 1.0, "items": items}
        os.makedirs(os.path.dirname(os.path.abspath(labels_path)), exist_ok=True)
        with open(labels_path, "w", encoding="utf-8") as f:
            json.dump(out_cfg, f, indent=2)
            f.write("\n")
        print(f"\n[✓] Saved {len(out_cfg['items'])} triage label(s) -> {labels_path}")


def cmd_validate(args):
    labels_path = clean_path_arg(args.labels)
    zaps_mode = getattr(args, "zaps", "active") or "active"
    pack = load_test_pack(args.pack) if os.path.isfile(args.pack) else {}
    ignore_patterns = pack.get("ignore_shape_patterns", DEFAULT_IGNORE_SHAPE_PATTERNS)

    if args.init_template or (not args.pick and not os.path.isfile(labels_path)):
        _init_visual_labels_template(labels_path, force=bool(args.force))
        if not os.path.isfile(labels_path) or args.init_template:
            return 0
        print(f"[i] Fill in labels in {labels_path} (or run 'Bench.py validate --pick') and re-run.")
        return 0

    shape_index = _index_converted_shapes(pack, target_override=args.target)
    if not shape_index:
        raise FileNotFoundError("No converted outfits found to validate (run 'Bench.py run --preview' or pass --target).")

    ref_lib = MorphEngine.ReferenceSliderLibrary(
        Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME,
    )
    stress_poses = Converter.resolve_stress_poses(Config.STRESS_PRESETS)
    pose_map = {p["name"]: p for p in stress_poses}
    search_roots = _preset_search_roots()
    zap_choices = load_zap_choices()
    nif_cache, osd_cache, body_cache = {}, {}, {}

    if args.pick:
        _run_interactive_pick(args, pack, shape_index, ref_lib, pose_map, search_roots, zap_choices, nif_cache, osd_cache, body_cache)

    with open(labels_path, "r", encoding="utf-8") as f:
        labels_cfg = json.load(f)
    labelled = [
        it for it in labels_cfg.get("items", [])
        if str(it.get("clip_label") or it.get("label") or "").strip() or str(it.get("distort_label") or "").strip()
    ]
    if not labelled:
        print(f"[!] No labelled items in {labels_path}. Run 'Bench.py validate --pick' first.")
        return 1

    run_id, run_dir = _create_unique_run_dir(prefix="validate_")
    results, lines = [], [
        f"# Judge Validation ({run_id}, zaps={zaps_mode})",
        f"{'Outfit / Shape':<30} {'View':<10} {'Clip (O/J)':<15} {'Dist (O/J)':<15} {'MaxD':>5} {'Poke':>4} {'Spk':>4} {'Fld':>4} {'wEdg':>5}  Notes",
        "-" * 116,
    ]
    clip_ok = clip_tot = dist_ok = dist_tot = 0
    exported_bodies = set()
    clip_rank = {"clean": 0, "minor": 1, "clipping": 2}
    dist_rank = {"clean": 0, "minor": 1, "spiky": 2}
    sset_zap_cache = {}

    for it in labelled:
        want_ss = str(it.get("sliderset") or "").strip()
        want_sh = str(it.get("shape") or "").strip()
        owner_clip = str(it.get("clip_label") or it.get("label") or "").strip().lower()
        owner_dist = str(it.get("distort_label") or "").strip().lower()
        candidates = _find_matching_shapes(shape_index, want_ss, want_sh)
        if not candidates:
            disp = want_sh or want_ss or "?"
            lines.append(f"{disp[:30]:<30} {'?':<10} {owner_clip or '-'}/MISS        {owner_dist or '-'}/MISS        {'?':>5} {'?':>4} {'?':>4} {'?':>4} {'?':>5}  not found")
            continue

        view_tag, view_w = _resolve_item_weights(it, labels_cfg, pose_map, search_roots)
        per_shape_eval = []

        for sset, sd_dir, sset_name, sh_name, t_name in candidates:
            if not want_sh and (is_ignored_helper_shape(sh_name, t_name, ignore_patterns) or Config.is_body_part_name(t_name, sh_name)):
                continue
            if sset_name not in sset_zap_cache:
                sset_zap_cache[sset_name] = _resolve_sset_zaps(sset, sd_dir, zap_choices, ref_lib, nif_cache, osd_cache)
            z_ref, cloth_z = sset_zap_cache[sset_name]
            ev = _evaluate_shape_entry(
                sset, sd_dir, sset_name, sh_name, t_name, view_tag, view_w, ref_lib, z_ref, cloth_z.get(t_name),
                nif_cache, osd_cache, body_cache, zaps_mode=zaps_mode,
            )
            if ev is None:
                continue
            if not want_sh:
                if MorphEngine.is_reference_body_shape(ev["posed1"], ref_lib.base_tree):
                    continue
            if args.export_obj:
                safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"{sset_name}__{sh_name}__{view_tag}")
                write_obj(os.path.join(args.export_obj, safe + ".obj"), ev["posed1"], ev["eval_tris"])
                b_key = (view_tag, id(ev["active_btris"]))
                if b_key not in exported_bodies:
                    safe_b = "".join(c if c.isalnum() or c in "-_." else "_" for c in f"_body__{sset_name}__{view_tag}")
                    write_obj(os.path.join(args.export_obj, safe_b + ".obj"), body_cache[("verts", f"{view_tag}@1")], ev["active_btris"])
                    exported_bodies.add(b_key)
            per_shape_eval.append(ev)

        if not per_shape_eval:
            disp = want_sh or want_ss or "?"
            lines.append(f"{disp[:30]:<30} {view_tag[:10]:<10} {owner_clip or '-'}/MISS        {owner_dist or '-'}/MISS        {'?':>5} {'?':>4} {'?':>4} {'?':>4} {'?':>5}  no active cloth shapes")
            continue

        worst_c = max(per_shape_eval, key=lambda e: (clip_rank[e["clip_judge"]], e["s1"].pen_confirmed, e["s1"].body_poke, e["s1"].pen_max))
        worst_d = max(per_shape_eval, key=lambda e: (dist_rank[e["distort_judge"]], e["s1"].spike_verts, e["s1"].fold_tris, e["s1"].crush, e["s1"].worst_edge_stretch))
        j_clip = worst_c["clip_judge"]
        j_dist = worst_d["distort_judge"]

        c_str = f"{owner_clip or '-'}/{j_clip}"
        d_str = f"{owner_dist or '-'}/{j_dist}"
        if owner_clip:
            clip_tot += 1
            if owner_clip == j_clip:
                clip_ok += 1
            else:
                c_str += "*"
        if owner_dist:
            dist_tot += 1
            if owner_dist == j_dist:
                dist_ok += 1
            else:
                d_str += "*"

        ws1 = worst_c["s1"]
        ds1 = worst_d["s1"]
        notes = []
        if owner_clip and owner_clip != j_clip and ws1.clusters:
            notes.append("cl=" + ",".join(f"{c['label']}@{c['max_depth']:.2f}" for c in ws1.clusters[:2]))
        if owner_dist and owner_dist != j_dist:
            notes.append(f"crsh={ds1.crush},smr={worst_d['smear_pct']:.0f}%,fld={ds1.fold_tris}")

        disp_name = worst_c["shape"] if want_sh else f"{worst_c['sset']} ({len(per_shape_eval)}s)"
        lines.append(
            f"{disp_name[:30]:<30} {view_tag[:10]:<10} {c_str:<15} {d_str:<15} "
            f"{ws1.pen_max:>5.2f} {ws1.body_poke:>4} {ds1.spike_verts:>4} {ds1.fold_tris:>4} {ds1.worst_edge_stretch:>5.1f}  {' '.join(notes)}"
        )
        results.append({
            "sliderset": worst_c["sset"], "shape": (worst_c["shape"] if want_sh else "*"), "view": view_tag,
            "owner_clip": owner_clip, "judge_clip": j_clip, "clip_agree": (owner_clip == j_clip) if owner_clip else None,
            "owner_distort": owner_dist, "judge_distort": j_dist, "distort_agree": (owner_dist == j_dist) if owner_dist else None,
        })

    lines.insert(1, f"ClipAgree: {clip_ok}/{clip_tot} | DistortAgree: {dist_ok}/{dist_tot} (* = mismatch)")
    out_txt = "\n".join(lines[:Report.DEFAULT_MAX_LINES])
    val_json = os.path.join(run_dir, "validation.json")
    with open(val_json, "w", encoding="utf-8") as f:
        json.dump({"run_id": run_id, "zaps_mode": zaps_mode, "clip_agree": f"{clip_ok}/{clip_tot}", "distort_agree": f"{dist_ok}/{dist_tot}", "results": results}, f, indent=2)
    print("\n" + out_txt)
    print(f"\n[✓] Saved validation details -> {val_json}")
    return 0


# =========================================================================
# GOLDEN HASH HARNESS: is conversion output byte-identical?
# =========================================================================
GOLDEN_DIR = os.path.join(BENCH_DIR, "golden")
DEFAULT_GOLDEN_OSP = (
    r"D:\Modlists\JOJ\mods\TEWOBA Replacer (3BA)\CalienteTools\BodySlide\SliderSets\Bikini Rep-Imp Light(3BA).osp"
)


def _golden_path(name):
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(name or "default")).strip("._") or "default"
    return os.path.join(GOLDEN_DIR, f"{safe}.json")


def hash_output_tree(out_dir):
    """Hashes every output .osp and .osd under <out_dir>/CalienteTools/BodySlide."""
    bs_root = os.path.join(out_dir, "CalienteTools", "BodySlide")
    if not os.path.isdir(bs_root):
        raise FileNotFoundError(f"Expected BodySlide output folder missing: {bs_root}")

    files = {}
    for dirpath, dirnames, filenames in os.walk(bs_root):
        dirnames[:] = sorted(d for d in dirnames if d != "_WorkOSPs")
        for fn in sorted(filenames):
            low = fn.lower()
            if not (low.endswith(".osp") or low.endswith(".osd")):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, bs_root).replace("\\", "/")
            h = hashlib.sha256()
            size = 0
            with open(full, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
                    size += len(chunk)
            files[rel] = {"sha256": h.hexdigest(), "size": size}

    if not files:
        raise RuntimeError(f"No .osp or .osd output files found in {bs_root}")
    return dict(sorted(files.items()))


def compare_file_hashes(expected_files, actual_files):
    """Compares two {rel_path: {sha256, size}} maps."""
    exp_keys = set(expected_files)
    act_keys = set(actual_files)
    missing = sorted(exp_keys - act_keys)
    extra = sorted(act_keys - exp_keys)
    changed = []
    matched = 0

    for k in sorted(exp_keys & act_keys):
        e = expected_files[k]
        a = actual_files[k]
        if e.get("sha256") != a.get("sha256") or e.get("size") != a.get("size"):
            changed.append({
                "file": k,
                "expected_sha256": e.get("sha256", ""),
                "actual_sha256": a.get("sha256", ""),
                "expected_size": e.get("size", 0),
                "actual_size": a.get("size", 0),
            })
        else:
            matched += 1

    return {
        "match": (not missing and not extra and not changed),
        "matched": matched,
        "missing": missing,
        "extra": extra,
        "changed": changed,
    }


def format_diff_report(diff, label_a="Golden", label_b="Current"):
    lines = [
        f"Golden compare ({label_a} vs {label_b}): "
        f"match={diff['match']} | matched={diff['matched']} | "
        f"changed={len(diff['changed'])} | missing={len(diff['missing'])} | extra={len(diff['extra'])}"
    ]
    for k in diff["missing"][:10]:
        lines.append(f"  MISSING: {k}")
    for k in diff["extra"][:10]:
        lines.append(f"  EXTRA  : {k}")
    for c in diff["changed"][:15]:
        lines.append(
            f"  CHANGED: {c['file']} ({c['expected_sha256'][:12]}[{c['expected_size']}] -> "
            f"{c['actual_sha256'][:12]}[{c['actual_size']}])"
        )
    return "\n".join(lines)


def run_isolated_convert(osp_path, out_dir, slidersets=None):
    osp_abs = os.path.abspath(clean_path_arg(osp_path))
    if not os.path.isfile(osp_abs):
        raise FileNotFoundError(f"Golden OSP not found: {osp_abs}")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["DV_NO_PY_PAUSE"] = "1"

    cmd = [
        sys.executable,
        os.path.join(REPO_ROOT, "Converter.py"),
        osp_abs,
        "--out", out_dir,
        "--no-mo2",
        "--no-last-run",
    ]
    for s in sorted(s.strip() for s in (slidersets or ()) if s and s.strip()):
        cmd.extend(["--only-sliderset", s])

    proc = subprocess.run(cmd, cwd=SCRIPT_DIR, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Converter.py failed with exit code {proc.returncode}")
    return hash_output_tree(out_dir)


def _current_code_fingerprint(osp_path):
    return Report.build_fingerprint(
        input_osps=[osp_path],
        shape_hashes={},
        judge_version="golden",
        check_mode="l2",
    )


def cmd_golden_record(args):
    if not args.human_confirm:
        print("[!] Refused: recording a golden set requires '--human-confirm' and interactive TTY confirmation.")
        return 2
    if not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
        print("[!] Refused: 'record' must be run interactively on a real terminal (TTY).")
        return 2
    if getattr(Config, "ENABLE_COARSE_STRETCH_FIX", False) and not args.allow_coarse_stretch:
        print("[!] Refused: Config.ENABLE_COARSE_STRETCH_FIX is True (requires False for golden, or pass --allow-coarse-stretch).")
        return 2

    osp_path = clean_path_arg(args.osp or DEFAULT_GOLDEN_OSP)
    slidersets = [s.strip() for s in (args.sliderset or []) if s and s.strip()]
    gpath = _golden_path(args.name)

    print(f"[*] Running isolated conversion for golden '{args.name}': {osp_path}")
    with tempfile.TemporaryDirectory(prefix="dv_golden_rec_") as tmpdir:
        out_dir = os.path.join(tmpdir, "out")
        files = run_isolated_convert(osp_path, out_dir, slidersets=slidersets)

    fp = _current_code_fingerprint(osp_path)
    print(f"[?] About to save golden '{args.name}' -> {gpath}")
    print(f"    Files: {len(files)} (.osp/.osd) | {fp['summary']}")
    try:
        reply = input("Type ACCEPT to confirm: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\n[!] Cancelled: golden not updated.")
        return 2
    if reply != "ACCEPT":
        print("[!] Refused: exact confirmation 'ACCEPT' not entered. Golden not updated.")
        return 2

    os.makedirs(os.path.dirname(gpath), exist_ok=True)
    payload = {
        "name": args.name,
        "recorded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "osp": os.path.abspath(osp_path).replace("\\", "/"),
        "slidersets": slidersets,
        "fingerprint": fp,
        "files": files,
    }
    tmp = gpath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    os.replace(tmp, gpath)
    print(f"[✓] Recorded golden '{args.name}' ({len(files)} file(s)) -> {gpath}")
    return 0


def cmd_golden_check(args):
    gpath = _golden_path(args.name)
    if not os.path.isfile(gpath):
        raise FileNotFoundError(f"Golden file not found: {gpath}. Record one first with 'Bench.py golden record --human-confirm'.")

    with open(gpath, "r", encoding="utf-8") as f:
        golden = json.load(f)

    osp_path = golden["osp"]
    slidersets = golden.get("slidersets") or []
    print(f"[*] Checking golden '{args.name}' against isolated conversion of: {osp_path}")

    with tempfile.TemporaryDirectory(prefix="dv_golden_chk_") as tmpdir:
        out_dir = os.path.join(tmpdir, "out")
        actual_files = run_isolated_convert(osp_path, out_dir, slidersets=slidersets)

    diff = compare_file_hashes(golden["files"], actual_files)
    print("\n" + format_diff_report(diff, label_a=f"golden({args.name})", label_b="current"))

    if not diff["match"]:
        cur_fp = _current_code_fingerprint(osp_path)
        fp_diffs = Report.compare_fingerprints(golden.get("fingerprint"), cur_fp)
        if fp_diffs:
            print("    Fingerprint diffs: " + "; ".join(fp_diffs))
        return 1

    print(f"[✓] Golden '{args.name}' matched 100% byte-for-byte ({diff['matched']} file(s)).")
    return 0


def cmd_golden_determinism(args):
    osp_path = clean_path_arg(args.osp or DEFAULT_GOLDEN_OSP)
    slidersets = [s.strip() for s in (args.sliderset or []) if s and s.strip()]
    print(f"[*] Verifying determinism (2 isolated runs): {osp_path}")

    with tempfile.TemporaryDirectory(prefix="dv_golden_det_") as tmpdir:
        files_a = run_isolated_convert(osp_path, os.path.join(tmpdir, "run_a"), slidersets=slidersets)
        files_b = run_isolated_convert(osp_path, os.path.join(tmpdir, "run_b"), slidersets=slidersets)

    diff = compare_file_hashes(files_a, files_b)
    print("\n" + format_diff_report(diff, label_a="Run A", label_b="Run B"))
    if not diff["match"]:
        return 1
    print(f"[✓] Determinism verified: {diff['matched']} file(s) identical across two runs.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="BodySlide Outfit Bench & Clipping Scorer")
    p.add_argument("--pack", default=TEST_PACK_PATH, help="Path to test_pack.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Reconvert test pack into isolated run folder and score")
    p_run.add_argument("--mode", choices=("fast", "full"), default=None)
    p_run.add_argument("--preview", action="store_true", help="Update the BodySlide preview mod (opt-in)")
    p_run.add_argument("--enable-mo2", action="store_true", help="Also enable preview mod in MO2 modlist.txt (requires --preview)")
    p_run.add_argument("--keep-converted", action="store_true", help="Keep converted/ mesh copies inside the run folder")
    p_run.add_argument("--zaps", choices=("active", "all", "zapped"), default="active", help="Which outfit zap variants to score (default: active)")

    p_scan = sub.add_parser("scan", help="Read-only score of already-converted outfits")
    p_scan.add_argument("--target", default="", help="Converted mod folder to scan (defaults to converted copies of test_pack)")
    p_scan.add_argument("--mode", choices=("fast", "full"), default=None)
    p_scan.add_argument("--zaps", choices=("active", "all", "zapped"), default="active", help="Which outfit zap variants to score (default: active)")

    p_swp = sub.add_parser("sweep", help="Continuous WW weight sweep base + t * WW (t = 0.0..1.0)")
    p_swp.add_argument("--bases", default="BustierXL,PlusOnBaphomet,WG1.2Only,PlusXLOnly", help="Comma-separated bases (default: all 4)")
    p_swp.add_argument("--steps", type=float, default=0.1, help="WW step size in (0, 1] (default: 0.1)")
    p_swp.add_argument("--zaps", choices=("active", "all", "zapped"), default="active", help="Which outfit zap variants to score (default: active)")
    p_swp.add_argument("--target", default="", help="Converted mod folder to sweep (defaults to converted copies of test_pack)")
    p_swp.add_argument("--convert", action="store_true", help="Reconvert test pack into isolated folder before sweeping")
    p_swp.add_argument("--keep-converted", action="store_true", help="Keep converted/ folder when --convert is used")
    p_swp.add_argument("--only-sliderset", action="append", default=[], help="Filter SliderSet substring (repeatable)")
    p_swp.add_argument("--only-shape", action="append", default=[], help="Filter Shape substring (repeatable)")
    p_swp.add_argument("--export-obj", default="", help="Export posed cloth & body OBJs into DIR (requires --only-shape)")
    p_swp.add_argument("--export-t", default="0.7,1.0", help="Comma-separated t values to export when --export-obj is passed")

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

    p_val = sub.add_parser("validate", help="Compare judge scores against visual_labels.json")
    p_val.add_argument("--labels", default=VISUAL_LABELS_PATH, help="Path to visual_labels.json")
    p_val.add_argument("--target", default="", help="Converted mod folder to inspect (defaults to preview mod or test_pack)")
    p_val.add_argument("--init-template", action="store_true", help="Create starter visual_labels.json template")
    p_val.add_argument("--force", action="store_true", help="Overwrite existing visual_labels.json with --init-template")
    p_val.add_argument("--export-obj", default="", help="Export posed cloth & body .obj files into this folder")
    p_val.add_argument("--zaps", choices=("active", "all", "zapped"), default="active", help="Which outfit zap variants to pick/score (default: active)")
    p_val.add_argument("--pick", action="store_true", help="Auto-pick representative active shapes and prompt for Clip + Distort labels")
    p_val.add_argument("--append", action="store_true", help="Append --pick labels into existing --labels file instead of overwriting")
    p_val.add_argument("--count", type=int, default=12, help="Number of shapes to pick during --pick (default: 12)")
    p_val.add_argument("--preset", default="", help="STRESS_PRESETS name for --pick (default: WinterOnBustier)")
    p_val.add_argument("--preset-xml", default="", help="BodySlide preset .xml for --pick")

    p_gold = sub.add_parser("golden", help="Byte-identity golden hash harness")
    gsub = p_gold.add_subparsers(dest="golden_cmd", required=True)
    g_rec = gsub.add_parser("record", help="Convert target OSP into temp folder and save SHA-256 golden set")
    g_rec.add_argument("--osp", default="", help="Path to small .osp (defaults to TEWOBA Imp Light)")
    g_rec.add_argument("--sliderset", action="append", default=[], help="Optional SliderSet filter (repeatable)")
    g_rec.add_argument("--name", default="default", help="Golden profile name")
    g_rec.add_argument("--human-confirm", action="store_true")
    g_rec.add_argument("--allow-coarse-stretch", action="store_true", help="Allow recording with ENABLE_COARSE_STRETCH_FIX=True")
    g_chk = gsub.add_parser("check", help="Reconvert golden OSP and assert byte-identical .osp/.osd hashes")
    g_chk.add_argument("--name", default="default", help="Golden profile name")
    g_det = gsub.add_parser("verify-determinism", help="Run conversion twice and verify byte-identical outputs")
    g_det.add_argument("--osp", default="", help="Path to small .osp")
    g_det.add_argument("--sliderset", action="append", default=[], help="Optional SliderSet filter (repeatable)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "scan":
        return cmd_scan(args)
    if args.cmd == "sweep":
        return cmd_sweep(args)
    if args.cmd == "compare":
        return cmd_compare(args)
    if args.cmd == "accept":
        return cmd_accept(args)
    if args.cmd == "add":
        return cmd_add(args)
    if args.cmd == "prune":
        return cmd_prune(args)
    if args.cmd == "validate":
        return cmd_validate(args)
    if args.cmd == "golden":
        return {"record": cmd_golden_record, "check": cmd_golden_check,
                "verify-determinism": cmd_golden_determinism}[args.golden_cmd](args)
    return 1


if __name__ == "__main__":
    sys.exit(main())