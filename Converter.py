"""
Devourment / 3BAv2 BodySlide Outfit Auto-Converter
==================================================
Workspace setup, SliderGroup management, batch .osp/mod processing loop,
single/multi-.osp drag-and-drop support, MO2 registration, and CLI entrypoint.
"""

import argparse
import contextlib
import cProfile
import hashlib
import io
import json
import multiprocessing
import os
import pstats
import queue
import re
import shutil
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from typing import Any

import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import Config
from Common import clean_path_arg, parse_xml_safe, save_last_run, load_last_run, get_mo2_modlist
from Config import (
    REF_BODY_OSP_PATH,
    REF_SLIDERSET_NAME,
    MODS_DIR,
    INPUT_MOD_PATH,
    OUTPUT_MOD_PATH,
    OUTPUT_PREFIX,
    ENGINE_VERSION,
    MO2_EXE_PATH,
    CONVERT_FROM_ORIGINAL_MOD,
    PATCH_EXISTING_SLIDERS,
    ENABLE_STRESS_POSE_CALIBRATION,
    CLEAN_WORKSPACE_ON_SUCCESS,
    WRITE_METRICS_CSV,
    PAUSE_ON_FINISH,
    PARALLEL_WORKERS,
    PARALLEL_MAX_AUTO_WORKERS,
    PROFILE_FIRST_OSP,
    KDTREE_THREADS,
    SPLIT_UNBACKED_OSD_CHAINS,
    DEBUG_SPIKE_DIAG,
    TEST_COPY_SUFFIX,
    STRETCH_LIMIT_RATIO,
    ENABLE_COARSE_STRETCH_FIX,
    WORKER_CACHE_MAX_SHAPES,
    AUTO_ENABLE_IN_MO2,
    MO2_PLACEMENT,
    GROUP_PREFIX,
    PRESET_COMPAT_GROUPS,
    PENETRATION_MARGIN,
    SINGLE_SLIDER_MARGIN,
    NORMAL_ALIGNMENT_THRESHOLD,
    STRESS_TARGET_MIN_WEIGHT,
    STRESS_PRESETS,
    should_ignore_slider,
    should_upgrade_existing_slider,
    is_body_part_name,
)

from MorphEngine import (
    pynifly,
    read_osd,
    write_osd,
    dense_delta_from_osd_block,
    sparse_osd_from_dense,
    stack_weighted_deltas,
    extract_shape_data,
    apply_xf_deltas,
    build_mesh_topology,
    limit_delta_stretch,
    limit_pose_stretch,
    is_reference_body_shape,
    ReferenceSliderLibrary,
    MorphConformEngine,
)


# =========================================================================
# 1. DATA STRUCTURES, MARKERS & WORKSPACE HELPERS
# =========================================================================
MARKER_FILE = ".dv_converted"
DONE_DIR_NAME = "_done"
BACKUP_SUFFIX = ".dv_old"


def _is_verbose_log():
    return bool(getattr(Config, "VERBOSE_CONSOLE_LOG", False)) or os.environ.get("DV_VERBOSE") == "1"


def _write_detail_lines(log_path, lines):
    if not log_path or not lines:
        return
    try:
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            for ln in lines:
                fh.write(ln.rstrip("\n") + "\n")
    except OSError:
        pass


@dataclass
class ShapeGeom:
    verts: np.ndarray
    normals: np.ndarray
    tris: np.ndarray
    topo: Any
    binding: Any
    is_body: bool
    applied_xf: Any


def norm_path_key(p):
    return os.path.normcase(os.path.abspath(clean_path_arg(p)))


def norm_rel_key(p):
    return os.path.normcase(os.path.normpath(p))


def bs_dir(mod_dir, *sub):
    """<mod>/CalienteTools/BodySlide[/sub...]"""
    return os.path.join(mod_dir, "CalienteTools", "BodySlide", *sub)


def has_bodyslide(mod_dir):
    return os.path.isdir(bs_dir(mod_dir))


def copy_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def write_xml(tree, path):
    ET.indent(tree, space="    ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _slash(text):
    """Trimmed path text with both slash styles converted to the OS separator."""
    return (text or "").strip().replace("/", os.sep).replace("\\", os.sep)


def sset_osd_paths(sset):
    """
    Returns (data_folder, source_file, osd_paths) for a <SliderSet>: its normalized DataFolder / SourceFile and
    every .osd path (relative to ShapeData) it may read or write: the default <SourceFile>.osd plus each <Data> reference.
    """
    df, sf = _slash(sset.findtext("DataFolder")), _slash(sset.findtext("SourceFile"))
    osds = set()
    if sf:
        osds.add(os.path.normpath(os.path.join(df, os.path.splitext(sf)[0] + ".osd")))
    for data in sset.iter("Data"):
        text = (data.text or "").strip().replace("/", "\\")
        if "\\" in text:
            rel = _slash(text.rsplit("\\", 1)[0])
            if rel:
                osds.add(os.path.normpath(os.path.join(df, rel)))
    return df, sf, osds


def compute_config_hash():
    payload = {
        "engine_version": ENGINE_VERSION,
        "patch_existing": PATCH_EXISTING_SLIDERS,
        "enable_stress": ENABLE_STRESS_POSE_CALIBRATION,
        "stretch_limit_ratio": STRETCH_LIMIT_RATIO,
        "enable_coarse_stretch_fix": ENABLE_COARSE_STRETCH_FIX,
        "enable_closed_charm_fix": Config.ENABLE_CLOSED_CHARM_FIX,
        "split_unbacked_osd_chains": SPLIT_UNBACKED_OSD_CHAINS,
        "knot_max_forward": Config.KNOT_MAX_FORWARD,
        "stress_smooth": [Config.STRESS_SMOOTH_HOPS, Config.STRESS_SMOOTH_ITERS, Config.STRESS_SMOOTH_FACTOR, Config.STRESS_FEATHER_HOPS, Config.STRESS_FEATHER_ITERS],
        "charm_max_verts": Config.RIGID_CHARM_MAX_VERTS,
        "charm_max_extent": Config.RIGID_CHARM_MAX_EXTENT,
        "penetration_margin": PENETRATION_MARGIN,
        "single_slider_margin": SINGLE_SLIDER_MARGIN,
        "normal_threshold": NORMAL_ALIGNMENT_THRESHOLD,
        "fwd_horiz": Config.FWD_DIR_HORIZONTAL_ONLY,
        "consistent_normals": Config.CONSISTENT_REST_NORMALS,
    }
    if Config.ENABLE_STRESS_DIR_M_SMOOTH:
        payload["enable_stress_dir_m_smooth"] = True
    if getattr(Config, "ENABLE_DIR_M_MAG_CAP", False):
        payload["enable_dir_m_mag_cap"] = True
    if getattr(Config, "ENABLE_COARSE_PASS_C_NORMAL_PROJ", False):
        payload["enable_coarse_pass_c_normal_proj"] = True
    if getattr(Config, "ENABLE_ACTIVE_SET_CLEAR", False):
        payload["enable_active_set_clear"] = True
        if Config.ACTIVE_SET_TRIAL != "C4b":
            payload["active_set_trial"] = Config.ACTIVE_SET_TRIAL
        asc_mr = int(getattr(Config, "ACTIVE_SET_CLEAR_MAX_ROUNDS", 2))
        if asc_mr != 2:
            payload["active_set_clear_max_rounds"] = asc_mr
        if getattr(Config, "ENABLE_ASC_POSE_LEVEL_TIER3", False):
            payload["enable_asc_pose_level_tier3"] = True
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def write_marker_file(out_mod_dir, input_mod_dir):
    marker_path = os.path.join(out_mod_dir, MARKER_FILE)
    with open(marker_path, "w", encoding="utf-8") as mf:
        mf.write(f"source={os.path.abspath(input_mod_dir)}\n")
        mf.write(f"engine_version={ENGINE_VERSION}\n")
        mf.write(f"config_hash={compute_config_hash()}\n")
        mf.write(f"timestamp={time.strftime('%Y-%m-%d %H:%M:%S')}\n")


def read_marker_info(mod_dir):
    info = {}
    marker_path = os.path.join(mod_dir, MARKER_FILE)
    if os.path.isfile(marker_path):
        with open(marker_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if "=" in line:
                    k, v = line.strip().split("=", 1)
                    info[k.strip()] = v.strip()
    return info


# =========================================================================
# PATH & STRESS-POSE HELPERS
# =========================================================================
def _norm_fname(name):
    """Lower-cases and collapses every run of non-alphanumerics, so '(HXR) A B.xml' == '_HXR__A_B.xml'."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def find_preset_xml(preset_spec, search_roots, preset_name=""):
    """
    Locates a BodySlide preset file: full path, exact file name, then a file name that only differs in
    punctuation/spacing, and finally (if preset_name is given) any .xml in the roots that contains that preset.
    """
    if os.path.exists(preset_spec):
        return preset_spec
    target_lower = os.path.basename(preset_spec).lower()
    target_norm = _norm_fname(os.path.basename(preset_spec))
    roots = [r for r in search_roots if r and os.path.exists(r)]
    loose = None
    for root_dir in roots:
        direct = os.path.join(root_dir, preset_spec)
        if os.path.exists(direct):
            return direct
        for dirpath, _, filenames in os.walk(root_dir):
            for fn in filenames:
                if fn.lower() == target_lower:
                    return os.path.join(dirpath, fn)
                if loose is None and fn.lower().endswith(".xml") and _norm_fname(fn) == target_norm:
                    loose = os.path.join(dirpath, fn)
    if loose:
        return loose
    if preset_name:
        needle = f'name="{preset_name}"'.lower().encode("utf-8")
        for root_dir in roots:
            for dirpath, _, filenames in os.walk(root_dir):
                for fn in filenames:
                    if not fn.lower().endswith(".xml"):
                        continue
                    path = os.path.join(dirpath, fn)
                    try:
                        with open(path, "rb") as fh:
                            if needle in fh.read().lower():
                                return path
                    except OSError:
                        continue
    return None


def load_bodyslide_preset_weights(xml_path, preset_name="", size="big"):
    presets = parse_xml_safe(xml_path).getroot().findall("Preset")
    if not presets:
        raise ValueError(f"No <Preset> found in {xml_path}")
    chosen = next((p for p in presets if preset_name and p.get("name", "") == preset_name), None)
    if chosen is None:
        chosen = presets[0]
        if preset_name:
            print(
                f"    [!] Warning: preset '{preset_name}' not found in {os.path.basename(xml_path)}; "
                f"falling back to '{chosen.get('name', '')}'",
                flush=True,
            )
    size = size.strip().lower()
    weights = {}
    for sl in chosen.findall("SetSlider"):
        s_name = sl.get("name")
        if not s_name or sl.get("size", size).strip().lower() != size:
            continue
        try:
            val = float(sl.get("value", "0")) / 100.0
            if abs(val) > 1e-5:
                weights[s_name] = val
        except ValueError:
            pass
    return chosen.get("name", os.path.basename(xml_path)), weights


def resolve_stress_poses(preset_configs, input_mod_path=INPUT_MOD_PATH):
    mo2_dir = os.path.dirname(MO2_EXE_PATH) if MO2_EXE_PATH else ""
    mods_dir = MODS_DIR or os.path.dirname(input_mod_path.rstrip(r"\/"))
    search_roots = [
        os.path.join(os.path.dirname(os.path.dirname(REF_BODY_OSP_PATH)), "SliderPresets"),
        bs_dir(os.path.join(mo2_dir, "overwrite"), "SliderPresets") if mo2_dir else "",
    ]
    if os.path.exists(mods_dir):
        search_roots.extend(
            bs_dir(e.path, "SliderPresets")
            for e in os.scandir(mods_dir)
            if e.is_dir() and os.path.exists(bs_dir(e.path, "SliderPresets"))
        )

    resolved, by_name = [], {}
    for cfg in preset_configs:
        pose_name = cfg["name"]
        if "base_preset" in cfg:
            base_name = cfg["base_preset"]
            if base_name not in by_name:
                raise ValueError(f"Stress preset '{pose_name}' references base_preset '{base_name}' before it is defined.")
            weights = dict(by_name[base_name]["weights"])
            small_weights = dict(by_name[base_name].get("small_weights", {}))
        else:
            weights = {}
            small_weights = {}

        source_desc = "inline"
        if cfg.get("preset_xml"):
            xml_path = find_preset_xml(cfg["preset_xml"], search_roots, cfg.get("preset_name", ""))
            if not xml_path:
                raise FileNotFoundError(f"Stress preset XML '{cfg['preset_xml']}' not found.")
            p_label, xml_weights = load_bodyslide_preset_weights(xml_path, cfg.get("preset_name", ""), cfg.get("size", "big"))
            _, xml_small = load_bodyslide_preset_weights(xml_path, cfg.get("preset_name", ""), "small")
            weights.update(xml_weights)
            small_weights.update(xml_small)
            source_desc = f"{os.path.basename(xml_path)} ({p_label}, {cfg.get('size', 'big')})"

        if cfg.get("stack_preset_xml"):
            # Adds a scaled overlay preset (e.g. Winterweight) onto the base preset.
            stack_name = cfg.get("stack_preset_name", "")
            stack_path = find_preset_xml(cfg["stack_preset_xml"], search_roots, stack_name)
            if not stack_path:
                raise FileNotFoundError(f"Stress preset XML '{cfg['stack_preset_xml']}' (stack_preset_xml of '{pose_name}') not found.")
            stack_scale = float(cfg.get("stack_scale", 1.0))
            s_label, stack_weights = load_bodyslide_preset_weights(stack_path, stack_name, cfg.get("size", "big"))
            _, stack_small = load_bodyslide_preset_weights(stack_path, stack_name, "small")
            for k, v in stack_weights.items():
                weights[k] = weights.get(k, 0.0) + stack_scale * v
            for k, v in stack_small.items():
                small_weights[k] = small_weights.get(k, 0.0) + stack_scale * v
            scale_tag = f"{stack_scale:g}x " if stack_scale != 1.0 else ""
            source_desc += f" + {scale_tag}{os.path.basename(stack_path)} ({s_label}) stacked"

        scale_pos = float(cfg.get("scale_positive", 1.0))
        if scale_pos != 1.0:
            for k, v in list(weights.items()):
                if v > 0.0 and not should_ignore_slider(k):
                    weights[k] = v * scale_pos

        override_weights = cfg.get("weights", {})
        weights.update(override_weights)
        add_weights = cfg.get("add_weights", {})
        for k, v in add_weights.items():
            weights[k] = weights.get(k, 0.0) + float(v)

        min_w = float(cfg.get("target_min_weight", STRESS_TARGET_MIN_WEIGHT))
        if "target_sliders" in cfg:
            targets = {s for s in cfg["target_sliders"] if not should_ignore_slider(s)}
        elif cfg.get("target_only_overrides"):
            targets = {s for s in (set(override_weights) | set(add_weights)) if not should_ignore_slider(s)}
        else:
            targets = {k for k, v in weights.items() if v >= min_w and not should_ignore_slider(k)}
        if cfg.get("skip_smaller_than"):
            base_w = by_name[cfg["skip_smaller_than"]]["weights"]
            targets = {s for s in targets if weights.get(s, 0.0) > base_w.get(s, 0.0) + 0.05}
        if cfg.get("skip_negative_small") and small_weights:
            safe_targets = {s for s in targets if small_weights.get(s, 0.0) >= -0.05}
            if safe_targets:
                skipped = sorted(targets - safe_targets)
                targets = safe_targets
                if skipped and _is_verbose_log():
                    print(f"    (skip_negative_small excluded {len(skipped)} from '{pose_name}': {', '.join(skipped)})")
            elif targets:
                print(
                    f"    [!] Warning: skip_negative_small would exclude all {len(targets)} target(s) "
                    f"from '{pose_name}'; keeping original targets",
                    flush=True,
                )

        entry = {"name": pose_name, "weights": weights, "small_weights": small_weights, "targets": targets, "min_weight": min_w}
        resolved.append(entry)
        by_name[pose_name] = entry
        if _is_verbose_log():
            print(f"[+] Stress Pose '{pose_name}' <- {source_desc}: {len(weights)} sliders ({len(targets)} targets)")
    if resolved and not _is_verbose_log():
        print(f"[+] Stress poses ({len(resolved)}): " + ", ".join(p["name"] for p in resolved))
    return resolved


def list_osps(root):
    found = []
    if not os.path.isdir(root):
        return found
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != DONE_DIR_NAME]
        found.extend(os.path.join(dirpath, f) for f in filenames if f.lower().endswith(".osp"))
    return sorted(found)


def mark_osp_done(work_osp_path, work_osp_dir):
    rel = os.path.relpath(work_osp_path, work_osp_dir)
    dst = os.path.join(work_osp_dir, DONE_DIR_NAME, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.replace(work_osp_path, dst)


def is_tool_output_dir(path):
    return os.path.exists(os.path.join(path, MARKER_FILE)) or os.path.isdir(os.path.join(path, "_WorkOSPs"))


def validate_output_paths(out_mod_dir, input_mod_dir):
    out_abs = os.path.abspath(out_mod_dir)
    in_abs = os.path.abspath(input_mod_dir)
    out_norm = os.path.normcase(out_abs)
    in_norm = os.path.normcase(in_abs)
    if out_norm == in_norm or in_norm.startswith(out_norm + os.sep) or out_norm.startswith(in_norm + os.sep):
        raise ValueError(f"Refusing: output and input folders overlap.\n  input : {in_abs}\n  output: {out_abs}")
    if os.path.exists(out_abs) and not is_tool_output_dir(out_abs):
        raise ValueError(
            f"Refusing to overwrite '{out_abs}': it was not created by this tool "
            f"(no {MARKER_FILE} marker / _WorkOSPs folder)."
        )
    return out_abs


def resolve_osp_input(osp_path):
    """
    Given a dragged/CLI .osp path, locate (orig_mod_dir, rel_osp_under_SliderSets, out_dir_override_or_None).
    Works whether the .osp came from the original mod or an already-converted mod.
    """
    abs_osp = os.path.abspath(osp_path)
    cur = os.path.dirname(abs_osp)
    sets_dir = None
    while True:
        parent = os.path.dirname(cur)
        grand = os.path.dirname(parent)
        if (
            os.path.basename(cur).lower() == "slidersets"
            and os.path.basename(parent).lower() == "bodyslide"
            and os.path.basename(grand).lower() == "calientetools"
        ):
            sets_dir = cur
            mod_root = os.path.dirname(grand)
            break
        if parent == cur:
            break
        cur = parent

    if not sets_dir:
        raise ValueError(f"OSP is not inside a CalienteTools\\BodySlide\\SliderSets folder: {abs_osp}")

    rel_osp = os.path.relpath(abs_osp, sets_dir)
    marker = read_marker_info(mod_root)
    base_name = os.path.basename(mod_root)
    has_prefix = bool(OUTPUT_PREFIX) and base_name.startswith(OUTPUT_PREFIX)
    if marker or has_prefix:
        src = marker.get("source", "")
        orig_dir = src if (src and os.path.isdir(src)) else None
        if not orig_dir and has_prefix:
            cand = os.path.join(MODS_DIR or os.path.dirname(mod_root), base_name[len(OUTPUT_PREFIX):])
            if os.path.isdir(cand):
                orig_dir = cand
        if not orig_dir or not has_bodyslide(orig_dir):
            raise FileNotFoundError(f"Could not locate original unconverted mod for converted OSP: {abs_osp}")
        if not os.path.isfile(bs_dir(orig_dir, "SliderSets", rel_osp)):
            raise FileNotFoundError(f"Original OSP not found at: {os.path.join(orig_dir, 'CalienteTools', 'BodySlide', 'SliderSets', rel_osp)}")
        return orig_dir, rel_osp, mod_root

    return mod_root, rel_osp, None


def collect_osp_referenced_files(osp_path):
    """Return (nif_rel_paths_under_ShapeData, osd_rel_paths_under_ShapeData) referenced by an OSP."""
    nifs, osds = set(), set()
    try:
        root = parse_xml_safe(osp_path).getroot()
    except Exception:
        return nifs, osds

    for sset in root.findall("SliderSet"):
        df, sf, sset_osds = sset_osd_paths(sset)
        if not df or not sf:
            continue
        nifs.add(os.path.normpath(os.path.join(df, sf)))
        osds.update(sset_osds)
    return nifs, osds


def prune_unused_shapedata(shapedata_root, used_df_abs):
    if not os.path.isdir(shapedata_root):
        return
    for dirpath, dirnames, _ in os.walk(shapedata_root, topdown=True):
        kept_dirs = []
        for d in dirnames:
            full = os.path.normcase(os.path.abspath(os.path.join(dirpath, d)))
            if any(full == u or full.startswith(u + os.sep) or u.startswith(full + os.sep) for u in used_df_abs):
                kept_dirs.append(d)
            else:
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
        dirnames[:] = kept_dirs


def filter_bodyslide_workspace(dst_bs, work_osp_dir, keep_slidersets=None, keep_osp_rels=None):
    sets_dir = os.path.join(dst_bs, "SliderSets")
    shapedata_root = os.path.join(dst_bs, "ShapeData")
    keep_osp_norm = {norm_rel_key(r) for r in keep_osp_rels} if keep_osp_rels is not None else None
    used_df_abs = set()
    kept_count = 0
    parse_failed = False

    for osp_path in list_osps(sets_dir):
        rel = os.path.relpath(osp_path, sets_dir)
        work_osp = os.path.join(work_osp_dir, rel)

        if keep_osp_norm is not None and norm_rel_key(rel) not in keep_osp_norm:
            os.remove(osp_path)
            if os.path.exists(work_osp):
                os.remove(work_osp)
            continue

        try:
            tree = parse_xml_safe(osp_path)
            root = tree.getroot()
        except Exception as e:
            parse_failed = True
            print(f"  [!] Could not parse '{rel}' ({e}); left as is.")
            continue

        kept_in_file = 0
        for sset in list(root.findall("SliderSet")):
            sname = sset.get("name")
            if keep_slidersets is None or sname in keep_slidersets:
                kept_in_file += 1
                kept_count += 1
                df = _slash(sset.findtext("DataFolder"))
                if df:
                    used_df_abs.add(os.path.normcase(os.path.abspath(os.path.join(shapedata_root, df))))
            else:
                root.remove(sset)

        if kept_in_file > 0:
            write_xml(tree, osp_path)
            copy_file(osp_path, work_osp)
        else:
            os.remove(osp_path)
            if os.path.exists(work_osp):
                os.remove(work_osp)

    if parse_failed:
        print("  [!] ShapeData pruning skipped because an .osp could not be parsed (its folders would have been deleted).")
    else:
        prune_unused_shapedata(shapedata_root, used_df_abs)
    print(f"[+] Filtered workspace to {kept_count} kept SliderSet(s).")


def stage_osps_into_existing_workspace(input_mod_dir, out_mod_dir, target_osp_rels):
    """
    Surgically refreshes ONLY the dragged .osp file(s) and their pristine ShapeData
    inside an existing converted mod, without wiping other converted outfits.
    """
    src_bs = bs_dir(input_mod_dir)
    dst_bs = bs_dir(out_mod_dir)
    work_osp_dir = os.path.join(out_mod_dir, "_WorkOSPs")
    src_sets = os.path.join(src_bs, "SliderSets")
    dst_sets = os.path.join(dst_bs, "SliderSets")
    src_sd = os.path.join(src_bs, "ShapeData")
    dst_sd = os.path.join(dst_bs, "ShapeData")

    validate_output_paths(out_mod_dir, input_mod_dir)
    os.makedirs(dst_sets, exist_ok=True)
    os.makedirs(dst_sd, exist_ok=True)
    os.makedirs(work_osp_dir, exist_ok=True)

    target_norm = {norm_rel_key(r) for r in target_osp_rels}
    other_osds = set()
    for existing_osp in list_osps(dst_sets):
        rel = os.path.relpath(existing_osp, dst_sets)
        if norm_rel_key(rel) not in target_norm:
            _, osds = collect_osp_referenced_files(existing_osp)
            other_osds.update(norm_rel_key(o) for o in osds)

    for rel_osp in target_osp_rels:
        src_osp = os.path.join(src_sets, rel_osp)
        if not os.path.isfile(src_osp):
            raise FileNotFoundError(f"Original OSP not found: {src_osp}")

        dst_osp = os.path.join(dst_sets, rel_osp)
        work_osp = os.path.join(work_osp_dir, rel_osp)
        done_osp = os.path.join(work_osp_dir, DONE_DIR_NAME, rel_osp)
        copy_file(src_osp, dst_osp)
        copy_file(src_osp, work_osp)
        if os.path.exists(done_osp):
            os.remove(done_osp)

        nifs, osds = collect_osp_referenced_files(src_osp)
        for nif_rel in nifs:
            s_nif = os.path.join(src_sd, nif_rel)
            d_nif = os.path.join(dst_sd, nif_rel)
            if os.path.isfile(s_nif):
                copy_file(s_nif, d_nif)

        for osd_rel in osds:
            if norm_rel_key(osd_rel) in other_osds:
                # Shared OSD with another already-converted OSP: preserve other OSP blocks;
                # process_sliderset overwrites this OSP's blocks from orig_osd_dir.
                continue
            s_osd = os.path.join(src_sd, osd_rel)
            d_osd = os.path.join(dst_sd, osd_rel)
            if os.path.isfile(s_osd):
                copy_file(s_osd, d_osd)
            elif os.path.isfile(d_osd):
                os.remove(d_osd)

    write_marker_file(out_mod_dir, input_mod_dir)
    print(f"[*] Refreshed {len(target_osp_rels)} .osp file(s) inside existing workspace: {out_mod_dir}")
    return work_osp_dir


def prepare_bodyslide_workspace(input_mod_dir, out_mod_dir, sync_from_original=True, keep_slidersets=None, target_osp_rels=None):
    dst_bs = bs_dir(out_mod_dir)
    work_osp_dir = os.path.join(out_mod_dir, "_WorkOSPs")

    if target_osp_rels and os.path.exists(dst_bs) and is_tool_output_dir(out_mod_dir):
        return stage_osps_into_existing_workspace(input_mod_dir, out_mod_dir, target_osp_rels)

    if sync_from_original or not os.path.exists(dst_bs) or not os.path.exists(work_osp_dir):
        src_bs = bs_dir(input_mod_dir)
        if not os.path.exists(src_bs):
            raise FileNotFoundError(f"No CalienteTools\\BodySlide folder found in {input_mod_dir}")
        out_abs = validate_output_paths(out_mod_dir, input_mod_dir)
        bak_abs = out_abs + BACKUP_SUFFIX

        if os.path.exists(bak_abs):
            if is_tool_output_dir(bak_abs):
                shutil.rmtree(bak_abs)
            else:
                raise ValueError(f"Stale non-tool backup folder exists: {bak_abs}")

        moved_aside = False
        if os.path.exists(out_abs):
            print(f"[*] Staging replacement workspace from original mod: {out_abs}...")
            os.replace(out_abs, bak_abs)
            moved_aside = True

        try:
            print(f"[*] Cloning BodySlide workspace to: {out_abs}...")
            os.makedirs(os.path.dirname(dst_bs), exist_ok=True)
            shutil.copytree(src_bs, dst_bs)
            write_marker_file(out_abs, input_mod_dir)

            os.makedirs(work_osp_dir, exist_ok=True)
            if keep_slidersets is not None or target_osp_rels is not None:
                filter_bodyslide_workspace(dst_bs, work_osp_dir, keep_slidersets=keep_slidersets, keep_osp_rels=target_osp_rels)
            else:
                src_sets = os.path.join(dst_bs, "SliderSets")
                if os.path.exists(src_sets):
                    for dirpath, _, filenames in os.walk(src_sets):
                        for fn in filenames:
                            if fn.lower().endswith(".osp"):
                                full = os.path.join(dirpath, fn)
                                copy_file(full, os.path.join(work_osp_dir, os.path.relpath(full, src_sets)))
        except Exception:
            if os.path.exists(out_abs):
                shutil.rmtree(out_abs, ignore_errors=True)
            if moved_aside and os.path.exists(bak_abs):
                os.replace(bak_abs, out_abs)
            raise

        if moved_aside and os.path.exists(bak_abs):
            shutil.rmtree(bak_abs, ignore_errors=True)
    else:
        print(f"[*] Using existing workspace (INPUT_MOD_PATH untouched): {out_mod_dir}")

    return work_osp_dir


def update_bodyslide_groups(out_mod_dir, orig_groups_dir, fallback_mod_name, group_prefix="DV ", compat_groups=()):
    sets_dir = bs_dir(out_mod_dir, "SliderSets")
    groups_dir = bs_dir(out_mod_dir, "SliderGroups")
    live_ssets = set()
    for osp_path in list_osps(sets_dir):
        try:
            live_ssets.update(ss.get("name") for ss in parse_xml_safe(osp_path).getroot().findall("SliderSet") if ss.get("name"))
        except Exception as e:
            print(f"  [!] Could not parse '{os.path.basename(osp_path)}' ({e}); its SliderSets are left out of the groups.")
    if not live_ssets:
        return []

    os.makedirs(groups_dir, exist_ok=True)
    orig_xmls = sorted(f for f in os.listdir(orig_groups_dir) if f.lower().endswith(".xml")) if os.path.exists(orig_groups_dir) else []
    compat_lookup = {g.lower(): g for g in compat_groups}
    prefixed_groups, covered_prefixed = [], set()
    compat_members = {g.lower(): set() for g in compat_groups}

    for fn in orig_xmls:
        out_xml = os.path.join(groups_dir, fn)
        try:
            tree = parse_xml_safe(os.path.join(orig_groups_dir, fn))
        except Exception as e:
            print(f"  [!] Could not parse group file '{fn}' ({e}); skipping it.")
            continue
        root, kept_any = tree.getroot(), False

        for grp in list(root.findall("Group")):
            orig_name = grp.get("name", "")
            for mem in list(grp.findall("Member")):
                if mem.get("name") not in live_ssets:
                    grp.remove(mem)
            members = [m.get("name") for m in grp.findall("Member") if m.get("name")]
            if not members:
                root.remove(grp)
                continue

            low = orig_name.lower()
            if low in compat_lookup:
                for sname in sorted(live_ssets - set(members)):
                    ET.SubElement(grp, "Member", {"name": sname})
                compat_members[low].update(live_ssets)
            else:
                new_name = orig_name if (not group_prefix or orig_name.startswith(group_prefix)) else f"{group_prefix}{orig_name}"
                grp.set("name", new_name)
                if new_name not in prefixed_groups:
                    prefixed_groups.append(new_name)
                covered_prefixed.update(members)
            kept_any = True

        if kept_any:
            write_xml(tree, out_xml)
        elif os.path.exists(out_xml):
            os.remove(out_xml)

    uncovered = sorted(live_ssets - covered_prefixed)
    missing_compat = [g for g in compat_groups if not compat_members[g.lower()]]
    safe_mod = "".join(c if c not in r'\/:*?"<>|' else "_" for c in fallback_mod_name).strip() or "Mod"
    compat_xml_name = f"_DV_Compat_{safe_mod}.xml"
    while compat_xml_name in orig_xmls:
        compat_xml_name = f"_{compat_xml_name}"
    compat_xml_path = os.path.join(groups_dir, compat_xml_name)

    if uncovered or missing_compat:
        root = ET.Element("SliderGroups")
        if uncovered:
            fb_name = f"{group_prefix}{fallback_mod_name}" if group_prefix else fallback_mod_name
            grp = ET.SubElement(root, "Group", {"name": fb_name})
            for sname in uncovered:
                ET.SubElement(grp, "Member", {"name": sname})
            if fb_name not in prefixed_groups:
                prefixed_groups.append(fb_name)
        for cg in missing_compat:
            grp = ET.SubElement(root, "Group", {"name": cg})
            for sname in sorted(live_ssets):
                ET.SubElement(grp, "Member", {"name": sname})
        tree = ET.ElementTree(root)
        write_xml(tree, compat_xml_path)
    elif os.path.exists(compat_xml_path):
        os.remove(compat_xml_path)

    print(f"[+] BodySlide Group Filter(s): {', '.join(prefixed_groups)} (+ Compat: {', '.join(compat_groups) or 'none'})")
    return prefixed_groups


# =========================================================================
# 2. SLIDERSET & MOD PROCESSOR
# =========================================================================
# Stress calibration skips redundant work (output-identical to the plain loops).
# ver[slider]  : edit counter, bumped whenever calibration modifies that slider.
# seen[pose]   : result of the pose's last calibration + the slider-version key it ended on.
# A pose whose last calibration modified nothing, on sliders that are still unchanged, would
# reproduce the exact same result -> skip it.  A pose's last final-check measurement is reused
# by FinalCheck while its slider-version key is unchanged.
def _pose_key(ver, s_dict, pose):
    return tuple(ver.get(s, 0) for s in sorted(pose["weights"]) if s in s_dict)


# Optional serial WS5 diagnostic. Production conversions leave this unset.
WS5_OBSERVER = None


def run_stress_rounds(engine, sg, s_dict, edit_set, stress_poses, ver, seen):
    """Two-round stacked calibration for one shape. Returns (first_round_moved, last_round_remaining)."""
    first_moved, round_rem = 0, 0
    for _round in range(2):
        round_moved = 0
        round_rem = 0
        for pose in stress_poses:
            name = pose["name"]
            st = seen.get(name)
            if st is not None and not st["modified"] and st["key"] == _pose_key(ver, s_dict, pose):
                m, r = st["moved"], st["rem"]
            else:
                m, r = engine.calibrate_stacked_stress_pose(
                    sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, s_dict,
                    name, pose["weights"], sorted(pose["targets"] & edit_set),
                    min_weight=pose.get("min_weight", STRESS_TARGET_MIN_WEIGHT),
                )
                touched = engine.last_modified_sliders
                for s in touched:
                    ver[s] = ver.get(s, 0) + 1
                seen[name] = {
                    "key": _pose_key(ver, s_dict, pose), "modified": bool(touched),
                    "moved": m, "rem": r, "final": engine.last_final_check,
                }
            round_moved += m
            round_rem += r
        if _round == 0:
            first_moved = round_moved
        if round_rem == 0 or round_moved == 0:
            break
    return first_moved, round_rem


def find_stretch_spikes(sg, deltas, pose, min_len=4.0, min_ratio=3.0):
    """
    Diagnostic: finds edges that a pose stretches to >= min_len units AND >= min_ratio x their rest length
    (the signature of a vertex flung away from its neighbours = a 'spike').
    Returns None, or (spiky_vertex_count, worst_stretch, worst_vertex, [(weighted_move, slider, weight)...]).
    """
    topo = sg.topo
    if topo is None or len(topo["edges_u"]) == 0:
        return None
    eu, ev = topo["edges_u"], topo["edges_v"]
    cur = sg.verts + stack_weighted_deltas(deltas, pose["weights"], sg.verts)
    l0 = np.linalg.norm(sg.verts[eu] - sg.verts[ev], axis=1)
    l1 = np.linalg.norm(cur[eu] - cur[ev], axis=1)
    bad = (l1 > min_len) & (l1 > min_ratio * np.maximum(l0, 0.25))
    if not bad.any():
        return None
    n = len(sg.verts)
    per_v = np.zeros(n)
    stretch = np.where(bad, l1 - l0, 0.0)
    np.maximum.at(per_v, eu, stretch)
    np.maximum.at(per_v, ev, stretch)
    stack = cur - sg.verts
    deg = np.bincount(eu, minlength=n) + np.bincount(ev, minlength=n)
    nb_sum = np.zeros((n, 3))
    np.add.at(nb_sum, eu, stack[ev])
    np.add.at(nb_sum, ev, stack[eu])
    dev = np.linalg.norm(stack - nb_sum / np.maximum(deg, 1)[:, None], axis=1)
    worst = int(np.argmax(np.where(per_v > 0, dev, -1.0)))   # the vertex that sits furthest from where its neighbours went
    nbrs = np.concatenate((ev[eu == worst], eu[ev == worst]))
    contrib = []
    for s_name, w in pose["weights"].items():
        d = deltas.get(s_name)
        if d is not None and len(nbrs):
            contrib.append((float(np.linalg.norm(float(w) * (d[worst] - d[nbrs].mean(axis=0)))), s_name, float(w)))
    contrib.sort(reverse=True)
    return int(np.count_nonzero(per_v)), float(per_v[worst]), worst, contrib[:3]


def measure_pose_cached(engine, sg, s_dict, pose, ver, seen):
    st = seen.get(pose["name"])
    if st is not None and st["final"] is not None and st["key"] == _pose_key(ver, s_dict, pose):
        return st["final"]
    return engine.measure_pose_clipping(
        sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, s_dict, pose["name"], pose["weights"],
    )


def process_sliderset(
    sset,
    osp_name,
    shapedata_root,
    orig_osd_dir,
    engine,
    stress_poses,
    all_needed_sliders,
    nif_shapes_cache,
    geom_cache,
    orig_osd_disk_cache,
    enable_stress,
    metrics,
    osd_ops=None,
    detail_log=None,
):
    # osd_ops (dict): when given, .osd writes are NOT performed here; every change to a live block
    # dict is logged as ("add", name, value) [only if absent] or ("set", name, value) so the parent
    # can replay them in order (see _replay_osd_ops).
    verbose = _is_verbose_log()
    sset_name = sset.get("name", "Unknown")
    if detail_log is not None:
        detail_log.append(f"=== SliderSet '{sset_name}' ({osp_name}) ===")
    data_folder, source_file = sset.findtext("DataFolder"), sset.findtext("SourceFile")
    if not data_folder or not source_file:
        return False, None

    shape_dir = os.path.join(shapedata_root, data_folder)
    nif_path = os.path.join(shape_dir, source_file)
    if not os.path.exists(nif_path):
        print(f"  [!] Missing SourceFile NIF for '{sset_name}': {nif_path}")
        return False, None

    nif_key = os.path.normcase(os.path.abspath(nif_path))
    if nif_key not in nif_shapes_cache:
        try:
            nif_shapes_cache[nif_key] = {s.name: s for s in pynifly.NifFile(nif_path).shapes}
        except Exception as e:
            print(f"  [X] Could not read {source_file}: {e}")
            return False, f"{sset_name}: could not read {source_file} ({e})"

    shape_map = nif_shapes_cache[nif_key]
    target_to_shape = {sh.get("target"): sh.text for sh in sset.findall("Shape")}

    bindings = {}
    for t_name, s_name in target_to_shape.items():
        if s_name not in shape_map:
            continue
        g_key = (nif_key, s_name, t_name)
        if g_key not in geom_cache:
            verts, normals, tri_arr, applied_xf = extract_shape_data(shape_map[s_name], ref_tree=engine.ref.base_tree)
            if len(verts) == 0:
                geom_cache[g_key] = None
            elif len(verts) == len(engine.ref.base_verts) and np.max(np.linalg.norm(verts - engine.ref.base_verts, axis=1)) < 0.1:
                geom_cache[g_key] = ShapeGeom(verts, normals, tri_arr, None, None, True, applied_xf)
            else:
                is_body = is_reference_body_shape(verts, engine.ref.base_tree) or is_body_part_name(t_name, s_name)
                topo = None if is_body else build_mesh_topology(verts, normals, tri_arr)
                binding = engine.compute_armor_binding(verts, normals, tri_arr)
                geom_cache[g_key] = ShapeGeom(verts, normals, tri_arr, topo, binding, is_body, applied_xf)
        if geom_cache[g_key] is not None:
            sg = geom_cache[g_key]
            bindings[t_name] = sg
            if len(sg.verts) >= 65535:
                print(f"  [!] {sset_name} ({t_name}): {len(sg.verts)} verts >= 65535 (.osd uint16 limit); upper vertices cannot be morphed.")

    if not bindings:
        print(f"  [-] {sset_name} -> Skipped (no matching shapes in NIF)", flush=True)
        return False, None

    osp_modified = False
    shapes_full = f"  [i] {sset_name}: " + ", ".join(f"{t}={len(sg.verts)}v{' (body)' if sg.is_body else ''}" for t, sg in bindings.items())
    if detail_log is not None:
        detail_log.append(shapes_full)
    if verbose:
        print(shapes_full, flush=True)
    else:
        n_body = sum(1 for sg in bindings.values() if sg.is_body)
        n_armor = len(bindings) - n_body
        tot_armor_v = sum(len(sg.verts) for sg in bindings.values() if not sg.is_body)
        print(f"  [i] {sset_name}: {len(bindings)} shapes ({n_body} body, {n_armor} armor, {tot_armor_v}v)", flush=True)
    default_osd_name = os.path.splitext(source_file)[0] + ".osd"
    osd_cache, sset_orig_cache, dirty_osds = {}, {}, set()
    existing_sliders = {sl.get("name"): sl for sl in sset.findall("Slider")}
    shape_deltas = {t: {} for t in bindings}
    shape_block_targets = {t: {} for t in bindings}
    editable_sliders = {t: set() for t in bindings}
    new_blocks_to_write = {t: set() for t in bindings}
    injected_count = 0

    for slider_name in all_needed_sliders:
        sl_elem = existing_sliders.get(slider_name)
        in_ref = slider_name in engine.ref.slider_deltas
        is_new_slider = sl_elem is None
        if is_new_slider:
            if not in_ref:
                continue
            sl_elem = ET.Element("Slider", {"name": slider_name, "invert": "false", "small": "0", "big": "0"})
            is_inverted = False
        else:
            is_inverted = sl_elem.get("invert", "false").lower() == "true"

        existing_data = {d.get("target"): d for d in sl_elem.findall("Data")}
        added_to_new_slider = False

        for t_name, sg in bindings.items():
            data_elem = existing_data.get(t_name)
            xf = sg.applied_xf
            if data_elem is not None and data_elem.text:
                norm_text = data_elem.text.strip().replace("/", "\\")
                if "\\" not in norm_text:
                    print(f"  [!] {sset_name}: malformed <Data> text '{data_elem.text}' on slider '{slider_name}'; skipping.")
                    continue
                osd_file, block_name = norm_text.rsplit("\\", 1)
            elif in_ref and not is_inverted:
                osd_file, block_name, data_elem = default_osd_name, f"{t_name}{slider_name}", None
            else:
                continue

            full_osd_path = os.path.join(shape_dir, osd_file)
            if full_osd_path not in osd_cache:
                if data_elem is not None and not os.path.exists(full_osd_path):
                    print(f"  [!] {sset_name}: OSD referenced by '{slider_name}' missing ({osd_file}); recreating.")
                osd_cache[full_osd_path] = read_osd(full_osd_path)
                bak_osd = os.path.join(orig_osd_dir, os.path.relpath(full_osd_path, shapedata_root))
                bak_key = os.path.normcase(os.path.abspath(bak_osd))
                if os.path.exists(bak_osd):
                    if bak_key not in orig_osd_disk_cache:
                        orig_osd_disk_cache[bak_key] = read_osd(bak_osd)[1]
                    sset_orig_cache[full_osd_path] = orig_osd_disk_cache[bak_key]
                else:
                    sset_orig_cache[full_osd_path] = osd_cache[full_osd_path][1]

            _, live_blocks = osd_cache[full_osd_path]
            orig_blocks = sset_orig_cache[full_osd_path]

            if is_new_slider or (block_name not in orig_blocks):
                if not in_ref:
                    continue
                clean_delta = engine.conform_single_slider_delta(
                    sg.verts, sg.normals, sg.tris, sg.topo, sg.binding, slider_name, is_body=sg.is_body
                )
                if np.max(np.abs(clean_delta)) <= 1e-5:
                    continue
                if data_elem is None:
                    data_elem = ET.SubElement(sl_elem, "Data", {"name": block_name, "target": t_name, "local": "true"})
                    data_elem.text = f"{osd_file}\\{block_name}"
                    if not is_new_slider:
                        osp_modified = True
                added_to_new_slider = True
                shape_deltas[t_name][slider_name] = clean_delta
                shape_block_targets[t_name][slider_name] = (full_osd_path, block_name)
                if not is_inverted:
                    new_blocks_to_write[t_name].add(slider_name)
                    if not sg.is_body:
                        editable_sliders[t_name].add(slider_name)
            else:
                idx_arr, dlt_arr = orig_blocks[block_name]
                existing_dense = apply_xf_deltas(dense_delta_from_osd_block(len(sg.verts), idx_arr, dlt_arr), xf)
                if is_inverted:
                    shape_deltas[t_name][slider_name] = -existing_dense
                    continue
                if PATCH_EXISTING_SLIDERS and in_ref and not sg.is_body and should_upgrade_existing_slider(slider_name):
                    clean_delta = engine.conform_single_slider_delta(
                        sg.verts, sg.normals, sg.tris, sg.topo, sg.binding,
                        slider_name, existing_delta=existing_dense, is_body=sg.is_body,
                    )
                    editable_sliders[t_name].add(slider_name)
                else:
                    clean_delta = existing_dense

                shape_deltas[t_name][slider_name] = clean_delta
                shape_block_targets[t_name][slider_name] = (full_osd_path, block_name)
                if block_name not in live_blocks:
                    live_blocks[block_name] = (idx_arr, dlt_arr)
                    dirty_osds.add(full_osd_path)
                    if osd_ops is not None:
                        osd_ops.setdefault(full_osd_path, []).append(("add", block_name, (idx_arr, dlt_arr)))

        if is_new_slider and added_to_new_slider:
            sset.append(sl_elem)
            injected_count += 1
            osp_modified = True

    bow_report = []
    bow_straps_tot = bow_knots_tot = 0
    for t_name, sg in bindings.items():
        if sg.is_body or sg.topo is None:
            continue
        km = engine._get_cleav_knot_mask(sg.verts, sg.topo)
        _, bridge_comps = engine._get_cleav_bridge_components(sg.verts, sg.topo)
        n_straps = len(bridge_comps)
        n_knots = int(km.sum()) if km is not None else 0
        if n_straps or n_knots:
            bow_report.append(f"{t_name}={n_straps} strap(s)/{n_knots} knot v")
            bow_straps_tot += n_straps
            bow_knots_tot += n_knots
    if bow_report:
        bow_full = f"  [i] {sset_name} cleavage straps/bow knots detected: " + ", ".join(bow_report)
        if detail_log is not None:
            detail_log.append(bow_full)
        if verbose:
            print(bow_full, flush=True)
        else:
            print(f"  [i] {sset_name} cleavage: {len(bow_report)} shape(s) ({bow_straps_tot} strap(s), {bow_knots_tot} knot v)", flush=True)

    if STRETCH_LIMIT_RATIO > 0:
        limited = []
        limited_verts_tot = 0
        for t_name, sg in bindings.items():
            if sg.is_body or sg.topo is None:
                continue
            n_verts = n_sliders = 0
            for slider_name in sorted(editable_sliders[t_name]):
                d = shape_deltas[t_name].get(slider_name)
                if d is None:
                    continue
                new_d, n_changed = limit_delta_stretch(sg.verts, sg.topo, d, STRETCH_LIMIT_RATIO, binding=sg.binding)
                if n_changed:
                    shape_deltas[t_name][slider_name] = new_d
                    n_verts += n_changed
                    n_sliders += 1
            if n_verts:
                limited.append(f"{t_name}={n_verts}v/{n_sliders}sl")
                limited_verts_tot += n_verts
        if limited:
            lim_full = f"  [i] {sset_name} stretch limiter (ratio {STRETCH_LIMIT_RATIO}): " + ", ".join(limited)
            if detail_log is not None:
                detail_log.append(lim_full)
            if verbose:
                print(lim_full, flush=True)
            else:
                print(f"  [i] {sset_name} stretch limiter (ratio {STRETCH_LIMIT_RATIO}): {len(limited)} shape(s), {limited_verts_tot}v", flush=True)

    pose_ver = {t: {} for t in bindings}
    pose_seen = {t: {} for t in bindings}
    shape_stress_s = {}
    pose_limited = []
    if ENABLE_COARSE_STRETCH_FIX and STRETCH_LIMIT_RATIO > 0:
        pose_stretch_ratio = min(2.6, max(2.0, 1.5 * STRETCH_LIMIT_RATIO))
        pose_stretch_kwargs = {
            "iters": 16,
            "min_len": 4.5,
            "min_dev": 2.5,
            "max_edge_add": 6.0,
        }
    else:
        pose_stretch_ratio = max(4.5, 2.5 * STRETCH_LIMIT_RATIO) if STRETCH_LIMIT_RATIO > 0 else 0.0
        pose_stretch_kwargs = {}

    stress_moved_total = remaining_total = 0
    if enable_stress:
        asc_enabled = bool(getattr(Config, "ENABLE_ACTIVE_SET_CLEAR", False))
        asc_surf_cache = {} if asc_enabled else None
        asc_summary = []
        asc_rows = []
        for t_name, sg in bindings.items():
            if sg.is_body:
                continue
            if WS5_OBSERVER is not None:
                ws5_start = {s: d.copy() for s, d in shape_deltas[t_name].items()}
            t_stress = time.perf_counter()
            moved, rem = run_stress_rounds(
                engine, sg, shape_deltas[t_name], editable_sliders[t_name], stress_poses,
                pose_ver[t_name], pose_seen[t_name],
            )
            if pose_stretch_ratio > 0 and sg.topo is not None:
                touched_sliders = set()
                for pose in stress_poses:
                    mods = limit_pose_stretch(
                        sg.verts, sg.topo, shape_deltas[t_name], editable_sliders[t_name],
                        pose["weights"], pose_stretch_ratio, binding=sg.binding,
                        target_sliders=(None if ENABLE_COARSE_STRETCH_FIX else pose["targets"]),
                        **pose_stretch_kwargs,
                    )
                    for s in mods:
                        pose_ver[t_name][s] = pose_ver[t_name].get(s, 0) + 1
                        touched_sliders.add(s)
                if touched_sliders:
                    pose_limited.append(f"{t_name}={len(touched_sliders)}sl")
                    moved2, rem = run_stress_rounds(
                        engine, sg, shape_deltas[t_name], editable_sliders[t_name], stress_poses,
                        pose_ver[t_name], pose_seen[t_name],
                    )
                    moved += moved2
            if asc_enabled:
                try:
                    import ActiveSetClear
                    prev_deltas = shape_deltas[t_name]
                    new_deltas, asc_stats = ActiveSetClear.apply_active_set_clear(
                        engine, sg, prev_deltas, editable_sliders[t_name], stress_poses,
                        stack_weighted_deltas, surf_cache=asc_surf_cache,
                        trial=Config.ACTIVE_SET_TRIAL,
                        max_rounds=int(getattr(Config, "ACTIVE_SET_CLEAR_MAX_ROUNDS", ActiveSetClear.DEFAULT_MAX_ROUNDS)),
                        pose_level_tier3=bool(getattr(Config, "ENABLE_ASC_POSE_LEVEL_TIER3", False)),
                    )
                    if asc_stats["changed"] > 0:
                        for s_k in editable_sliders[t_name]:
                            if s_k in new_deltas and s_k in prev_deltas and not np.array_equal(new_deltas[s_k], prev_deltas[s_k]):
                                pose_ver[t_name][s_k] = pose_ver[t_name].get(s_k, 0) + 1
                        shape_deltas[t_name] = new_deltas
                    rf = asc_stats.get("rej_fold", 0)
                    rc = asc_stats.get("rej_crush", 0)
                    rr = asc_stats.get("rounds_run", 0)
                    if detail_log is not None and "plus_lp" in asc_stats:
                        detail_log.append(f"  [ASC {Config.ACTIVE_SET_TRIAL}] {t_name} Plus LP rows "
                                          + json.dumps(asc_stats["plus_lp"], sort_keys=True))
                    asc_summary.append(f"{t_name}={asc_stats['solved']}/{asc_stats['changed']}(r{rr},rf{rf},rc{rc},{asc_stats['seconds']:.1f}s)")
                    asc_rows.append((asc_stats["changed"], asc_stats["solved"], asc_stats["seconds"], t_name))
                except Exception as exc:
                    print(f"  [!] {sset_name} ({t_name}) active-set clear fallback: {exc}", flush=True)
            shape_stress_s[t_name] = time.perf_counter() - t_stress
            if WS5_OBSERVER is not None:
                import copy
                WS5_OBSERVER(engine, copy.deepcopy(sg), ws5_start, set(editable_sliders[t_name]),
                             stress_poses, t_name, target_to_shape[t_name],
                             {s: d.copy() for s, d in shape_deltas[t_name].items()})
                del ws5_start
            stress_moved_total += moved
            remaining_total += rem
        if shape_stress_s:
            st_full = f"  [i] {sset_name} stress time: " + ", ".join(f"{t}={s:.1f}s" for t, s in shape_stress_s.items())
            if detail_log is not None:
                detail_log.append(st_full)
            if verbose:
                print(st_full, flush=True)
            else:
                tot_s = sum(shape_stress_s.values())
                top_s = sorted(shape_stress_s.items(), key=lambda kv: -kv[1])[:3]
                print(f"  [i] {sset_name} stress: {tot_s:.1f}s (top: " + ", ".join(f"{t}={s:.1f}s" for t, s in top_s) + ")", flush=True)
        if asc_summary:
            asc_full = f"  [i] {sset_name} active-set clear: " + ", ".join(asc_summary)
            if detail_log is not None:
                detail_log.append(asc_full)
            if verbose:
                print(asc_full, flush=True)
            else:
                n_chg_sh = sum(1 for chg, _, _, _ in asc_rows if chg > 0)
                tot_slv = sum(slv for _, slv, _, _ in asc_rows)
                tot_chg = sum(chg for chg, _, _, _ in asc_rows)
                tot_asc_s = sum(sec for _, _, sec, _ in asc_rows)
                top_a = sorted((r for r in asc_rows if r[0] > 0), key=lambda r: (-r[0], -r[2]))[:3]
                top_a_str = ", ".join(f"{t}={slv}/{chg}({sec:.1f}s)" for chg, slv, sec, t in top_a)
                tail = f" (top: {top_a_str})" if top_a_str else ""
                print(f"  [i] {sset_name} active-set clear: {n_chg_sh}/{len(asc_rows)} shapes, {tot_slv}/{tot_chg} edits, {tot_asc_s:.1f}s{tail}", flush=True)
        if pose_limited:
            pl_full = f"  [i] {sset_name} pose stretch limiter (ratio {pose_stretch_ratio:.2f}): " + ", ".join(pose_limited)
            if detail_log is not None:
                detail_log.append(pl_full)
            if verbose:
                print(pl_full, flush=True)
            else:
                print(f"  [i] {sset_name} pose stretch limiter (ratio {pose_stretch_ratio:.2f}): {len(pose_limited)} shape(s)", flush=True)

    final_str = ""
    if enable_stress:
        final_total, final_worst = 0, 0.0
        pose_fails = []
        shape_worst_map = {}
        for pose in stress_poses:
            pose_n, pose_worst = 0, 0.0
            for t_name, sg in bindings.items():
                if sg.is_body:
                    continue
                n_left, worst = measure_pose_cached(
                    engine, sg, shape_deltas[t_name], pose, pose_ver[t_name], pose_seen[t_name],
                )
                pose_n += n_left
                pose_worst = max(pose_worst, worst)
                if n_left > 0:
                    prev_n, prev_w = shape_worst_map.get(t_name, (0, 0.0))
                    shape_worst_map[t_name] = (prev_n + n_left, max(prev_w, worst))
                if WRITE_METRICS_CSV:
                    metrics.append((osp_name, sset_name, t_name, pose["name"], n_left, round(worst, 3)))
            final_total += pose_n
            final_worst = max(final_worst, pose_worst)
            if pose_n > 0:
                pose_fails.append(f"{pose['name']}:{pose_n}@{pose_worst:.2f}")
        if final_total > 0:
            detail = f" [{' '.join(pose_fails)}]" if pose_fails else ""
            top_shapes = sorted(shape_worst_map.items(), key=lambda kv: (-kv[1][1], -kv[1][0]))[:4]
            sh_detail = " Shapes:[" + " ".join(f"{t}:{v[0]}@{v[1]:.2f}" for t, v in top_shapes) + "]"
            final_str = f" | FinalCheck: {final_total} (worst {final_worst:.2f}){detail}{sh_detail}"
        else:
            final_str = " | FinalCheck: 0"

    if DEBUG_SPIKE_DIAG and stress_poses:
        spike_rows = []
        n_armor_shapes = 0
        for t_name, sg in bindings.items():
            if sg.is_body:
                continue
            n_armor_shapes += 1
            best = None
            for pose in stress_poses:
                r = find_stretch_spikes(sg, shape_deltas[t_name], pose)
                if r and (best is None or r[1] > best[1][1]):
                    best = (pose["name"], r)
            if best:
                pose_name, (n_sp, worst_st, vtx, contrib) = best
                px, py, pz = sg.verts[vtx]
                top = ", ".join(f"{s} x{w:.2f} = {m:.1f}" for m, s, w in contrib)
                sp_line = (
                    f"  [spike] {sset_name} / {t_name} (shape '{target_to_shape.get(t_name)}'): {n_sp} vert(s) with stretched edges, "
                    f"worst +{worst_st:.1f} at v{vtx} ({px:.1f},{py:.1f},{pz:.1f}) in pose {pose_name}; biggest movers (vs its neighbours): {top}"
                )
                if detail_log is not None:
                    detail_log.append(sp_line)
                if verbose:
                    print(sp_line, flush=True)
                spike_rows.append((worst_st, n_sp, t_name, pose_name))
        if spike_rows and not verbose:
            top_sp = sorted(spike_rows, key=lambda r: (-r[0], -r[1]))[:3]
            top_sp_str = ", ".join(f"+{w:.1f} {t}@{p}" for w, _, t, p in top_sp)
            print(f"  [spike] {sset_name}: {len(spike_rows)}/{n_armor_shapes} shape(s) (worst: {top_sp_str})", flush=True)

    for t_name, block_map in shape_block_targets.items():
        xf = bindings[t_name].applied_xf
        for slider_name, (full_osd_path, block_name) in block_map.items():
            if slider_name in editable_sliders[t_name] or slider_name in new_blocks_to_write[t_name]:
                sparse_idx, sparse_dlt = sparse_osd_from_dense(apply_xf_deltas(shape_deltas[t_name][slider_name], xf, invert=True))
                if len(sparse_idx) > 0:
                    osd_cache[full_osd_path][1][block_name] = (sparse_idx, sparse_dlt)
                    dirty_osds.add(full_osd_path)
                    if osd_ops is not None:
                        osd_ops.setdefault(full_osd_path, []).append(("set", block_name, (sparse_idx, sparse_dlt)))

    if osd_ops is None:
        for full_osd_path in sorted(dirty_osds):
            ver, live_blocks = osd_cache[full_osd_path]
            write_osd(full_osd_path, live_blocks, version=ver)

    push_verts = sum(int(np.sum(sg.binding["can_push"])) for sg in bindings.values() if not sg.is_body and sg.binding is not None)
    tot_verts = sum(len(sg.verts) for sg in bindings.values() if not sg.is_body)
    armor_dists = [f"{t}:{sg.binding['median_dist']:.2f}" for t, sg in bindings.items() if not sg.is_body and sg.binding is not None]
    print(
        f"  [✓] {sset_name} -> Injected: {injected_count} | Rescued: {stress_moved_total} | "
        f"PostCheck: {remaining_total}{final_str} | Push: {push_verts}/{tot_verts} | "
        f"AvgDist: [{', '.join(armor_dists[:3]) or 'body only'}]",
        flush=True,
    )
    return osp_modified, None


def compute_needed_sliders(engine, stress_poses, enable_stress):
    needed = list(engine.ref.slider_deltas.keys())
    if enable_stress:
        seen = set(needed)
        extra = {s for p in stress_poses for s in (p["targets"] | set(p["weights"])) if s not in seen and not should_ignore_slider(s)}
        needed.extend(sorted(extra))
    return needed


def commit_osp(tree, modified, errors, work_osp_path, work_osp_dir, out_osp_path):
    """Writes the converted OSP (if anything changed), raises if any SliderSet reported errors, then marks it done."""
    if modified:
        os.makedirs(os.path.dirname(out_osp_path), exist_ok=True)
        write_xml(tree, out_osp_path)
    if errors:
        raise RuntimeError("; ".join(errors))
    mark_osp_done(work_osp_path, work_osp_dir)


def process_one_osp(
    work_osp_path, label, work_osp_dir, sets_dir, shapedata_root, orig_osd_dir, engine, stress_poses,
    all_needed_sliders, caches, enable_stress, metrics, log_path=None,
):
    """Converts one queued .osp. Returns None on success, or (osp_name, error_repr) on failure."""
    nif_shapes_cache, geom_cache, orig_osd_disk_cache = caches
    osp_name = os.path.relpath(work_osp_path, work_osp_dir)
    out_osp_path = os.path.join(sets_dir, osp_name)
    print(f"\n{label} Processing OSP: {osp_name}", flush=True)
    t_osp = time.perf_counter()
    try:
        tree = parse_xml_safe(work_osp_path)
        osp_modified = False
        osp_errors = []

        for sset in tree.getroot().findall("SliderSet"):
            _trim_cache(geom_cache, WORKER_CACHE_MAX_SHAPES)
            _trim_cache(nif_shapes_cache, WORKER_CACHE_MAX_SHAPES)
            t_ss = time.perf_counter()
            detail_log = [] if log_path else None
            ss_mod, ss_err = process_sliderset(
                sset, osp_name, shapedata_root, orig_osd_dir, engine, stress_poses,
                all_needed_sliders, nif_shapes_cache, geom_cache, orig_osd_disk_cache,
                enable_stress, metrics, detail_log=detail_log,
            )
            if detail_log:
                _write_detail_lines(log_path, detail_log)
            print(f"  [i] SliderSet '{sset.get('name')}' took {time.perf_counter() - t_ss:.1f}s", flush=True)
            osp_modified = osp_modified or ss_mod
            if ss_err:
                osp_errors.append(ss_err)

        commit_osp(tree, osp_modified, osp_errors, work_osp_path, work_osp_dir, out_osp_path)
        print(f"  [✓] {osp_name} finished in {time.perf_counter() - t_osp:.1f}s", flush=True)
        return None
    except Exception as e:
        print(f"\n  [X] FAILED on {osp_name}: {e!r}")
        traceback.print_exc()
        return (osp_name, repr(e))


# =========================================================================
# PARALLEL OSP PROCESSING
# =========================================================================
# OSPs that can touch the same .osd file are kept together in one task and run in order
# (same read-modify-write behaviour as the serial path); all other OSPs run concurrently.
_WORKER = {}
_POOL = None
PROFILE_MODE = False


def _sset_osd_keys(sset):
    """Case-insensitive keys of every .osd file this <SliderSet> may read or write."""
    return {p.lower() for p in sset_osd_paths(sset)[2]}


def _sset_conflict_keys(sset, osd_keys):
    """
    Names of the .osd blocks one <SliderSet> may create or read back: (osd, target) covers the default
    '<target><slider>' blocks, (osd, block) covers blocks named explicitly in <Data>. Two sets sharing no such
    key can never see each other's writes, so with no pristine backup they can still run concurrently.
    """
    targets = {(sh.get("target") or "").lower() for sh in sset.findall("Shape")}
    keys = {(k, "t:" + t) for k in osd_keys for t in targets}
    df = _slash(sset.findtext("DataFolder"))
    for data in sset.iter("Data"):
        text = (data.text or "").strip().replace("/", "\\")
        if "\\" in text:
            rel, block = text.rsplit("\\", 1)
            keys.add((os.path.normpath(os.path.join(df, _slash(rel))).lower(), "b:" + block.lower()))
    return keys


def plan_sset_groups(osp_files, orig_osd_dir=None):
    """
    Splits every OSP into its <SliderSet>s and groups the ones that can touch the same .osd file.
      * Chains whose every shared .osd has a pristine backup in orig_osd_dir are "merge groups": the sets run
        concurrently (each only reads that backup as its baseline) and the parent replays their .osd changes
        in file order, which reproduces the serial result exactly.
      * Chains with no backup are merge groups too when SPLIT_UNBACKED_OSD_CHAINS is on and no two sets share a
        block (osd + target / explicit block name): every set then reads the same untouched file the serial run
        would have shown it, because writes are only replayed after the whole group has finished.
      * Any other chain runs in file order inside a single task.
    Returns (groups, ssets_per_osp, parse_errors, merge_groups):
      groups       list of tasks, each a list of (osp_path, sset_index)
      merge_groups {gid: [units in file order]} for the merge-group units
    """
    units, keys_of, conflicts_of, weight_of, counts, parse_errors = [], {}, {}, {}, {}, []
    for path in osp_files:
        try:
            ssets = parse_xml_safe(path).getroot().findall("SliderSet")
        except Exception as e:
            parse_errors.append((path, repr(e)))
            continue
        counts[path] = len(ssets)
        for idx, s in enumerate(ssets):
            unit = (path, idx)
            units.append(unit)
            keys_of[unit] = _sset_osd_keys(s)
            conflicts_of[unit] = _sset_conflict_keys(s, keys_of[unit])
            weight_of[unit] = 1 + len(s.findall("Shape"))

    parent = {u: u for u in units}

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    owner = {}
    for u in units:
        for k in sorted(keys_of[u]):
            if k in owner:
                parent[find(u)] = find(owner[k])
            else:
                owner[k] = u
    buckets = {}
    for u in units:
        buckets.setdefault(find(u), []).append(u)

    groups, merge_groups = [], {}
    for comp in buckets.values():
        key_counts = {}
        for u in comp:
            for k in keys_of[u]:
                key_counts[k] = key_counts.get(k, 0) + 1
        shared_keys = [k for k, c in key_counts.items() if c > 1]
        mergeable = (
            len(comp) > 1 and orig_osd_dir is not None
            and bool(shared_keys)
            and all(keys_of[u] for u in comp)
        )
        if mergeable:
            backed = all(os.path.exists(os.path.join(orig_osd_dir, k)) for k in shared_keys)
            if not backed:
                seen_block, clash = set(), False
                for u in comp:
                    if seen_block & conflicts_of[u]:
                        clash = True
                        break
                    seen_block |= conflicts_of[u]
                mergeable = SPLIT_UNBACKED_OSD_CHAINS and not clash
        if mergeable:
            gid = len(merge_groups)
            merge_groups[gid] = list(comp)
            groups.extend([u] for u in comp)
        else:
            groups.append(comp)
    group_weight = lambda g: -sum(weight_of[u] for u in g)
    groups.sort(key=group_weight)   # biggest first balances the pool
    return groups, counts, parse_errors, merge_groups


def _replay_osd_ops(ops_in_order):
    """
    Applies logged .osd changes (one dict {path: [ops]} per SliderSet, in file order) exactly the way the
    serial path would have: each file is read once, ops applied in order, written if anything changed.
    """
    paths = []
    for ops in ops_in_order:
        for p in ops:
            if p not in paths:
                paths.append(p)
    for p in paths:
        ver, live = read_osd(p)
        dirty = False
        for ops in ops_in_order:
            for kind, name, value in ops.get(p, ()):
                if kind == "add":
                    if name not in live:
                        live[name] = value
                        dirty = True
                else:
                    live[name] = value
                    dirty = True
        if dirty:
            write_osd(p, live, version=ver)


def resolve_worker_count(n_groups):
    want = PARALLEL_WORKERS
    if want <= 0:
        want = min(PARALLEL_MAX_AUTO_WORKERS, max(1, (os.cpu_count() or 2) // 2))
    return max(1, min(want, n_groups))


class _LazyEngine:
    """Builds the reference body + engine on first use, so a fully parallel run never loads it in the parent."""

    def __init__(self, factory):
        self._factory = factory
        self._engine = None

    def __getattr__(self, name):
        if self._engine is None:
            self._engine = self._factory()
        return getattr(self._engine, name)


def _trim_cache(cache, max_entries):
    """Drops the oldest entries (dicts keep insertion order) so long runs don't grow without bound.
    Caches only hold recomputable data, so trimming never changes results, it just may recompute a shape."""
    if max_entries and max_entries > 0:
        for key in list(cache)[:max(0, len(cache) - max_entries)]:
            del cache[key]


def _worker_init(ref_path, set_name, stress_poses):
    import MorphEngine
    MorphEngine.KDTREE_WORKERS = 1
    with contextlib.redirect_stdout(io.StringIO()):
        ref_lib = ReferenceSliderLibrary(ref_path, set_name)
    _WORKER["engine"] = MorphConformEngine(
        ref_lib, margin=PENETRATION_MARGIN, single_margin=SINGLE_SLIDER_MARGIN,
        normal_threshold=NORMAL_ALIGNMENT_THRESHOLD,
    )
    _WORKER["stress_poses"] = stress_poses
    _WORKER["run_id"] = None
    _WORKER["caches"] = ({}, {}, {})


def _worker_run_ssets(task):
    """Runs a group of (osp_path, sset_index) units inside a worker; returns (results, metrics, log)."""
    engine, stress_poses = _WORKER["engine"], _WORKER["stress_poses"]
    if _WORKER["run_id"] != task["run_id"]:          # new process_bodyslide_mod call -> fresh caches
        _WORKER["run_id"] = task["run_id"]
        _WORKER["caches"] = ({}, {}, {})
    nif_cache, geom_cache, osd_cache = _WORKER["caches"]
    needed = compute_needed_sliders(engine, stress_poses, task["enable_stress"])
    progress_q = task.get("progress_q")
    stream_units = progress_q is not None and len(task["units"]) > 1
    buf, metrics, results, parsed = io.StringIO(), [], [], {}
    for osp_path, idx in task["units"]:
        _trim_cache(geom_cache, WORKER_CACHE_MAX_SHAPES)
        _trim_cache(nif_cache, WORKER_CACHE_MAX_SHAPES)
        osp_name = os.path.relpath(osp_path, task["work_osp_dir"])
        res = {"osp": osp_path, "idx": idx, "mod": False, "err": None, "exc": None, "xml": None, "name": "?", "dt": 0.0, "ops": None, "streamed": False, "pid": os.getpid()}
        ops = {} if (osp_path, idx) in task["merge_units"] else None
        unit_buf = io.StringIO() if stream_units else buf
        t0 = time.perf_counter()
        with contextlib.redirect_stdout(unit_buf), contextlib.redirect_stderr(unit_buf):
            try:
                if osp_path not in parsed:
                    parsed[osp_path] = parse_xml_safe(osp_path).getroot().findall("SliderSet")
                sset = parsed[osp_path][idx]
                res["name"] = sset.get("name", "Unknown")
                detail_log = [] if task.get("log_path") else None
                print(f"\n[worker] Processing SliderSet '{res['name']}' from {osp_name}", flush=True)
                ss_mod, ss_err = process_sliderset(
                    sset, osp_name, task["shapedata_root"], task["orig_osd_dir"], engine, stress_poses,
                    needed, nif_cache, geom_cache, osd_cache, task["enable_stress"], metrics, ops,
                    detail_log=detail_log,
                )
                res["mod"], res["err"], res["ops"] = bool(ss_mod), ss_err, ops
                if detail_log:
                    res["detail"] = detail_log
                if ss_mod:
                    res["xml"] = ET.tostring(sset, encoding="unicode")
                print(f"  [i] SliderSet '{res['name']}' took {time.perf_counter() - t0:.1f}s", flush=True)
            except Exception as e:
                print(f"\n  [X] Exception in SliderSet '{res['name']}' ({osp_name}):")
                traceback.print_exc()
                res["exc"] = repr(e)
        res["dt"] = time.perf_counter() - t0
        if stream_units:
            try:
                progress_q.put(unit_buf.getvalue())
                res["streamed"] = True
            except Exception:
                buf.write(unit_buf.getvalue())
        results.append(res)
    return results, metrics, buf.getvalue()


def _ensure_pool(workers, stress_poses):
    global _POOL
    if _POOL is None:
        for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            os.environ.setdefault(var, "1")          # inherited by workers before numpy loads
        _POOL = ProcessPoolExecutor(
            max_workers=workers, initializer=_worker_init,
            initargs=(resolve_existing_osp(REF_BODY_OSP_PATH), REF_SLIDERSET_NAME, stress_poses),
        )
    return _POOL


def _shutdown_pool(cancel=False):
    global _POOL
    if _POOL is not None:
        _POOL.shutdown(wait=not cancel, cancel_futures=True)
        _POOL = None


def _finalize_osp(osp_path, state, work_osp_dir, sets_dir):
    """Merges the SliderSets processed by workers back into their OSP, writes it, and marks it done."""
    osp_name = os.path.relpath(osp_path, work_osp_dir)
    out_osp_path = os.path.join(sets_dir, osp_name)
    if state["exc"]:   # already reported with a traceback in that task's log
        print(f"\n  [X] FAILED on {osp_name}: {state['exc']}", flush=True)
        return (osp_name, state["exc"])
    try:
        tree = parse_xml_safe(osp_path)
        root = tree.getroot()
        ssets, children = root.findall("SliderSet"), list(root)
        for idx, xml in state["xml"].items():
            root[children.index(ssets[idx])] = ET.fromstring(xml)
        commit_osp(tree, bool(state["xml"]), state["errs"], osp_path, work_osp_dir, out_osp_path)
        print(f"  [✓] {osp_name} finished ({state['dt']:.1f}s of SliderSet work)", flush=True)
        return None
    except Exception as e:
        print(f"\n  [X] FAILED on {osp_name}: {e!r}", flush=True)
        return (osp_name, repr(e))


def _format_group_label(g, max_items=4):
    head = " + ".join(f"{os.path.basename(p)}#{i}" for p, i in g[:max_items])
    if len(g) > max_items:
        return f"{head} + ... ({len(g)} sets)"
    return head


def _run_parallel(osp_files, workers, base_task, stress_poses, plan=None):
    groups, counts, parse_errors, merge_groups = plan or plan_sset_groups(osp_files, base_task["orig_osd_dir"])
    work_osp_dir, sets_dir = base_task["work_osp_dir"], base_task["sets_dir"]
    merge_of = {u: gid for gid, us in merge_groups.items() for u in us}
    merge_state = {gid: {"ops": {}, "left": len(us)} for gid, us in merge_groups.items()}
    failed, metrics = [], []
    for path, why in parse_errors:
        rel = os.path.relpath(path, work_osp_dir)
        print(f"\n  [X] FAILED on {rel}: {why}")
        failed.append((rel, why))

    n_units = sum(len(g) for g in groups)
    print(f"[+] Parallel mode: {n_units} SliderSet(s) from {len(counts)} OSP(s) in {len(groups)} task group(s) "
          f"on {workers} worker process(es) (PARALLEL_WORKERS=1 disables)", flush=True)
    chained = [g for g in groups if len(g) > 1][:3]
    if chained:
        print("    Kept in order (shared .osd, no pristine backup): " + " | ".join(_format_group_label(g) for g in chained), flush=True)
    if merge_groups:
        print("    Run concurrently, .osd changes merged in file order: " + " | ".join(
            _format_group_label(us) for us in list(merge_groups.values())[:3]), flush=True)
    state = {p: {"left": n, "xml": {}, "errs": [], "exc": None, "dt": 0.0} for p, n in counts.items()}
    for p, n in counts.items():          # an OSP without SliderSets needs no work
        if n == 0:
            err = _finalize_osp(p, state[p], work_osp_dir, sets_dir)
            if err:
                failed.append(err)

    pool = _ensure_pool(workers, stress_poses)
    run_id = time.time_ns()
    merge_units = set(merge_of)
    has_chained = any(len(g) > 1 for g in groups)
    all_times, done = [], 0
    busy_by_pid = {}
    t_run = time.perf_counter()

    def settle(osp_path):
        st = state[osp_path]
        st["left"] -= 1
        if st["left"] == 0:
            err = _finalize_osp(osp_path, st, work_osp_dir, sets_dir)
            if err:
                failed.append(err)

    def finish_unit(unit, ops):
        """Accounts for one finished SliderSet; a merge group's .osd replay runs when its last member reports."""
        gid = merge_of.get(unit)
        if gid is None:
            settle(unit[0])
            return
        ms = merge_state[gid]
        ms["ops"][unit] = ops
        ms["left"] -= 1
        if ms["left"]:
            return
        try:
            _replay_osd_ops([ms["ops"][u] for u in merge_groups[gid]])
        except Exception as e:
            print(f"\n  [X] Merging .osd changes failed ({_format_group_label(merge_groups[gid])}): {e!r}", flush=True)
            traceback.print_exc()
            for u in merge_groups[gid]:
                state[u[0]]["exc"] = state[u[0]]["exc"] or f"osd merge failed: {e!r}"
        for u in merge_groups[gid]:
            settle(u[0])

    def drain_progress(prog_q):
        nonlocal done
        while True:
            try:
                unit_log = prog_q.get_nowait()
            except queue.Empty:
                break
            print(unit_log, end="", flush=True)
            done += 1
            print(f"  [{done}/{n_units}] SliderSet(s) finished", flush=True)

    mgr_ctx = multiprocessing.Manager() if has_chained else contextlib.nullcontext()
    with mgr_ctx as mgr:
        prog_q = mgr.Queue() if mgr is not None else None
        futures = {
            pool.submit(
                _worker_run_ssets,
                dict(base_task, units=g, run_id=run_id, merge_units=merge_units, progress_q=(prog_q if len(g) > 1 else None)),
            ): g
            for g in groups
        }
        try:
            pending = set(futures)
            while pending:
                done_futs, pending = wait(pending, timeout=(0.5 if prog_q is not None else None), return_when=FIRST_COMPLETED)
                if prog_q is not None:
                    drain_progress(prog_q)
                for fut in done_futs:
                    g = futures[fut]
                    try:
                        results, m, log = fut.result()
                    except Exception as e:   # worker crash / BrokenProcessPool
                        if isinstance(e, BrokenProcessPool):
                            _shutdown_pool(cancel=True)   # next mod gets a fresh pool
                        for osp_path, idx in g:
                            state[osp_path]["exc"] = state[osp_path]["exc"] or repr(e)
                            print(f"\n  [X] worker error on {os.path.relpath(osp_path, work_osp_dir)}: {e!r}  "
                                  f"(set PARALLEL_WORKERS = 1 to see the underlying error)", flush=True)
                            finish_unit((osp_path, idx), {})
                        continue
                    if log:
                        print(log, end="", flush=True)
                    unstreamed = sum(1 for r in results if not r.get("streamed"))
                    if unstreamed:
                        done += unstreamed
                        print(f"  [{done}/{n_units}] SliderSet(s) finished", flush=True)
                    metrics.extend(m)
                    for r in results:
                        st = state[r["osp"]]
                        st["dt"] += r["dt"]
                        if r["xml"] is not None:
                            st["xml"][r["idx"]] = r["xml"]
                        if r["err"]:
                            st["errs"].append(r["err"])
                        if r["exc"] and not st["exc"]:
                            st["exc"] = r["exc"]
                        if r.get("detail"):
                            _write_detail_lines(base_task.get("log_path"), r["detail"])
                        busy_by_pid[r.get("pid")] = busy_by_pid.get(r.get("pid"), 0.0) + r["dt"]
                        all_times.append((f"{os.path.relpath(r['osp'], work_osp_dir)} :: {r['name']}", r["dt"]))
                        finish_unit((r["osp"], r["idx"]), {} if r["exc"] else r["ops"])
        except KeyboardInterrupt:
            _shutdown_pool(cancel=True)
            raise

    if all_times:
        wall = time.perf_counter() - t_run
        busy = sum(t for _, t in all_times)
        slow = sorted(all_times, key=lambda x: -x[1])[:5]
        print(f"\n[+] Parallel summary: wall {wall:.0f}s | summed SliderSet time {busy:.0f}s | worker utilization {busy / (wall * workers):.0%}"
              f" | ideal wall ~{max(slow[0][1], busy / workers):.0f}s", flush=True)
        print("    Slowest SliderSets: " + "; ".join(f"{n} {t:.0f}s" for n, t in slow), flush=True)
        per_worker = sorted(busy_by_pid.values(), reverse=True)
        print(f"    Per-worker busy time: " + " ".join(f"{t:.0f}s" for t in per_worker)
              + (f"  (only {len(per_worker)}/{workers} workers ever got work)" if len(per_worker) < workers else ""), flush=True)
    return failed, metrics


def process_bodyslide_mod(out_mod_dir, work_osp_dir, orig_osd_dir, engine, stress_poses, enable_stress=True, only_osp=None, exact_rel_osps=None):
    sets_dir = bs_dir(out_mod_dir, "SliderSets")
    shapedata_root = bs_dir(out_mod_dir, "ShapeData")

    osp_files = list_osps(work_osp_dir)
    if exact_rel_osps:
        exact_norm = {norm_rel_key(r) for r in exact_rel_osps}
        osp_files = [p for p in osp_files if norm_rel_key(os.path.relpath(p, work_osp_dir)) in exact_norm]
    if only_osp:
        needles = [s.lower() for s in only_osp if s.strip()]
        osp_files = [p for p in osp_files if any(n in os.path.relpath(p, work_osp_dir).lower() for n in needles)]

    failed, metrics = [], []
    if not osp_files:
        print("\n[✓] No matching .osp files left in _WorkOSPs; skipping conversion.")
        return failed, metrics

    if PROFILE_MODE:
        osp_files = osp_files[:1]
        print(f"[PROFILE] Converting only the first queued OSP serially: {os.path.relpath(osp_files[0], work_osp_dir)}")
    print(f"[+] Processing {len(osp_files)} .osp file(s) from _WorkOSPs...")
    t_start = time.perf_counter()
    serial_only = PARALLEL_WORKERS == 1 or PROFILE_MODE
    plan = None if serial_only else plan_sset_groups(osp_files, orig_osd_dir)   # planned once, reused by _run_parallel
    n_groups = 1 if serial_only else len(plan[0])
    workers = 1 if serial_only else resolve_worker_count(n_groups)

    log_path = os.path.join(out_mod_dir, "conversion.log")
    if workers > 1 and n_groups > 1:
        base_task = {
            "work_osp_dir": work_osp_dir, "sets_dir": sets_dir, "shapedata_root": shapedata_root,
            "orig_osd_dir": orig_osd_dir, "enable_stress": enable_stress, "log_path": log_path,
        }
        failed, metrics = _run_parallel(osp_files, workers, base_task, stress_poses, plan)
    else:
        caches = ({}, {}, {})
        needed = compute_needed_sliders(engine, stress_poses, enable_stress)
        profiler = cProfile.Profile() if PROFILE_MODE else None   # reference body is already loaded above
        if profiler:
            profiler.enable()
        for osp_idx, work_osp_path in enumerate(osp_files, 1):
            err = process_one_osp(
                work_osp_path, f"[{osp_idx}/{len(osp_files)}]", work_osp_dir, sets_dir, shapedata_root,
                orig_osd_dir, engine, stress_poses, needed, caches, enable_stress, metrics, log_path=log_path,
            )
            if err:
                failed.append(err)
        if profiler:
            profiler.disable()
            rep = io.StringIO()
            rep.write(f"PROFILE REPORT: {os.path.relpath(osp_files[0], work_osp_dir)}  ({time.perf_counter() - t_start:.1f}s wall, serial)\n\n")
            rep.write("Top functions by cumulative time:\n")
            pstats.Stats(profiler, stream=rep).strip_dirs().sort_stats("cumulative").print_stats(30)
            rep.write("\nTop functions by self time:\n")
            pstats.Stats(profiler, stream=rep).strip_dirs().sort_stats("tottime").print_stats(20)
            print("\n" + rep.getvalue())
            report_path = os.path.join(SCRIPT_DIR, "profile_report.txt")
            with open(report_path, "w", encoding="utf-8") as fh:
                fh.write(rep.getvalue())
            print(f"[PROFILE] Report saved to: {report_path}")

    print(f"[+] Conversion time: {time.perf_counter() - t_start:.1f}s for {len(osp_files)} OSP(s)")
    if not _is_verbose_log() and os.path.isfile(log_path):
        print(f"[i] Full per-shape log saved to: {log_path}")

    if failed:
        print(f"\n[!] {len(failed)} OSP file(s) failed and remain in _WorkOSPs (set CONVERT_FROM_ORIGINAL_MOD=False to retry only these):")
        for n, why in failed:
            print(f"      - {n}: {why}")
    return failed, metrics


# =========================================================================
# 3. MO2 REGISTRATION & SUMMARY HELPERS
# =========================================================================
def is_mo2_running():
    try:
        return "ModOrganizer.exe" in subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq ModOrganizer.exe"],
            capture_output=True, text=True, check=False,
        ).stdout
    except Exception:
        return False


def auto_enable_mod_in_mo2(mo2_exe_path, input_mod_name, output_mod_name, placement="BOTTOM"):
    if is_mo2_running():
        print(f"\n[!] ModOrganizer.exe is open; please press F5 in MO2 and ensure '{output_mod_name}' is checked ({placement}).")
        return False

    profile_name, modlist_path = get_mo2_modlist(mo2_exe_path)
    if not modlist_path:
        return False

    with open(modlist_path, "r", encoding="utf-8-sig") as f:
        lines = f.read().splitlines()

    strip_prefix = lambda ln: ln[1:] if ln[:1] in ("+", "-", "*") else ln
    placement, new_entry = placement.strip().upper(), f"+{output_mod_name}"

    if placement == "KEEP":
        for idx, ln in enumerate(lines):
            if strip_prefix(ln) == output_mod_name:
                lines[idx] = new_entry
                break
        else:
            lines.insert(1 if (lines and lines[0].startswith("#")) else 0, new_entry)
        filtered = lines
    else:
        filtered = [ln for ln in lines if strip_prefix(ln) != output_mod_name]
        insert_at = 1 if (filtered and filtered[0].startswith("#")) else 0
        if placement == "BELOW_SOURCE":
            for idx, ln in enumerate(filtered):
                if strip_prefix(ln) == input_mod_name:
                    insert_at = idx
                    break
        filtered.insert(insert_at, new_entry)

    if not os.path.exists(modlist_path + ".dv_bak"):
        shutil.copy2(modlist_path, modlist_path + ".dv_bak")

    tmp_path = modlist_path + ".dv_tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write("\n".join(filtered) + "\n")
    os.replace(tmp_path, modlist_path)

    print(f"\n[✓] Auto-enabled '{output_mod_name}' in MO2 profile '{profile_name}' ({placement}).")
    return True


def print_completion_summary(groups, out_names, all_enabled):
    out_list = ", ".join(f"'{n}'" for n in out_names) if out_names else "Converted Mod"
    if not _is_verbose_log():
        parts = [f"Done: {out_list}"]
        if groups:
            parts.append(f"Group(s): {', '.join(groups)}")
        if not all_enabled:
            parts.append("MO2: refresh (F5)")
        print("[✓] " + " | ".join(parts))
        return
    print("\n=======================================================")
    print("              CONVERSION COMPLETE")
    print("=======================================================")
    if not all_enabled:
        print(f"[+] MO2 Notice   : Refresh MO2 (F5) and ensure {out_list} is enabled.")
    if groups:
        print(f"[+] Group Filter : {', '.join(groups)}")
    print("[+] In BodySlide : Check 'Build Morphs' before clicking Batch Build.")
    print("=======================================================")


# =========================================================================
# 4. MAIN PIPELINE
# =========================================================================
def default_output_dir(mod_path):
    name = os.path.basename(mod_path)
    return os.path.join(MODS_DIR or os.path.dirname(mod_path), f"{OUTPUT_PREFIX}{name}")


def resolve_existing_osp(path):
    if os.path.exists(path):
        return path
    if os.path.exists(path + ".osp"):
        return path + ".osp"
    raise FileNotFoundError(f"Reference Devourment OSP not found:\n{path}")


def write_metrics_csv(out_dir, metrics):
    import csv
    with open(os.path.join(out_dir, "dv_metrics.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["osp", "sliderset", "shape", "pose", "verts_still_clipping", "worst_pushout"])
        w.writerows(metrics)


def convert_mod(
    mod_path,
    out_dir,
    engine,
    stress_poses,
    keep_slidersets=None,
    sync_from_original=CONVERT_FROM_ORIGINAL_MOD,
    enable_stress=True,
    only_osp=None,
    target_osp_rels=None,
):
    mod_name = os.path.basename(mod_path)
    work_osp_dir = prepare_bodyslide_workspace(
        mod_path,
        out_dir,
        sync_from_original=sync_from_original,
        keep_slidersets=keep_slidersets,
        target_osp_rels=target_osp_rels,
    )
    bs_orig = bs_dir(mod_path)
    failed, metrics = process_bodyslide_mod(
        out_dir, work_osp_dir, os.path.join(bs_orig, "ShapeData"), engine, stress_poses,
        enable_stress=enable_stress, only_osp=only_osp, exact_rel_osps=target_osp_rels,
    )
    groups = update_bodyslide_groups(
        out_dir, os.path.join(bs_orig, "SliderGroups"), mod_name,
        group_prefix=GROUP_PREFIX, compat_groups=PRESET_COMPAT_GROUPS,
    )
    if WRITE_METRICS_CSV and metrics:
        write_metrics_csv(out_dir, metrics)
    if not failed and CLEAN_WORKSPACE_ON_SUCCESS and not list_osps(work_osp_dir):
        shutil.rmtree(work_osp_dir, ignore_errors=True)
    return failed, groups


def _main(
    mods=None,
    keep_slidersets_by_mod=None,
    out_dir_overrides=None,
    mo2_placement_override=None,
    force_fresh=None,
    no_stress=False,
    explicit_out_arg=None,
    only_osp=None,
    test_copy=False,
    no_mo2=False,
    only_sliderset=None,
):
    if test_copy:   # A/B test copy: no stress, always fresh, own folder, never registered in MO2
        no_stress, force_fresh = True, True
    explicit_out = (explicit_out_arg or "").strip()
    if mods is None:
        mods = [INPUT_MOD_PATH]
        if not explicit_out:
            explicit_out = OUTPUT_MOD_PATH.strip()
    raw_items = [clean_path_arg(m) for m in mods if m and m.strip()]

    keep_norm = {norm_path_key(k): v for k, v in (keep_slidersets_by_mod or {}).items()}
    out_norm = {norm_path_key(k): clean_path_arg(v) for k, v in (out_dir_overrides or {}).items()}
    sync_from_orig = True if PROFILE_MODE else (CONVERT_FROM_ORIGINAL_MOD if force_fresh is None else bool(force_fresh))
    enable_stress = ENABLE_STRESS_POSE_CALIBRATION and (not no_stress)

    ref_path = resolve_existing_osp(REF_BODY_OSP_PATH)

    results, valid_tasks = [], []
    osp_groups = {}
    had_errors = False

    for item in raw_items:
        if os.path.isfile(item) and item.lower().endswith(".osp"):
            try:
                orig_mod, rel_osp, conv_override = resolve_osp_input(item)
            except Exception as e:
                had_errors = True
                results.append((os.path.basename(item), f"SKIPPED: {e}"))
                continue
            m_key = norm_path_key(orig_mod)
            if m_key not in osp_groups:
                osp_groups[m_key] = {"mod": orig_mod, "rels": [], "out": conv_override}
            if norm_rel_key(rel_osp) not in {norm_rel_key(r) for r in osp_groups[m_key]["rels"]}:
                osp_groups[m_key]["rels"].append(rel_osp)
            if conv_override and not osp_groups[m_key]["out"]:
                osp_groups[m_key]["out"] = conv_override
        elif os.path.isfile(item):
            ext = os.path.splitext(item)[1] or "no extension"
            results.append((os.path.basename(item), f"SKIPPED: not a mod folder or .osp file ({ext}); drop the mod folder or its .osp from SliderSets"))
        elif not has_bodyslide(item):
            results.append((os.path.basename(item) or item, "SKIPPED: no CalienteTools\\BodySlide folder"))
        elif keep_slidersets_by_mod is None and os.path.exists(os.path.join(item, MARKER_FILE)):
            results.append((os.path.basename(item) or item, "SKIPPED: already converted (drop original mod, or use tools\\Tools.py reconvert)"))
        else:
            valid_tasks.append({"mod": item, "rels": None, "out": None})

    for grp in osp_groups.values():
        valid_tasks.append(grp)

    if not valid_tasks:
        print("\n[!] Nothing to convert.")
        for n, r in results:
            print(f"      {n}: {r}")
        return had_errors

    stress_poses = resolve_stress_poses(STRESS_PRESETS, input_mod_path=valid_tasks[0]["mod"]) if enable_stress else []
    engine = _LazyEngine(lambda: MorphConformEngine(
        ReferenceSliderLibrary(ref_path, REF_SLIDERSET_NAME),
        margin=PENETRATION_MARGIN,
        single_margin=SINGLE_SLIDER_MARGIN,
        normal_threshold=NORMAL_ALIGNMENT_THRESHOLD,
    ))

    all_groups, out_names, enabled_flags = [], [], []
    only_sset_names = {s.strip() for s in (only_sliderset or []) if s and s.strip()}
    for i, task in enumerate(valid_tasks, 1):
        mod = task["mod"]
        target_rels = task["rels"]
        name = os.path.basename(mod)
        m_key = norm_path_key(mod)

        if test_copy:
            out_dir = default_output_dir(mod) + TEST_COPY_SUFFIX
        elif m_key in out_norm:
            out_dir = out_norm[m_key]
        elif task["out"]:
            out_dir = task["out"]
        else:
            out_dir = explicit_out if (explicit_out and len(valid_tasks) == 1) else default_output_dir(mod)

        if PROFILE_MODE:   # never touch the real converted mod or MO2 during a profile run
            out_dir = os.path.join(SCRIPT_DIR, "_profile_out", name)
        keep_sets = keep_norm.get(m_key) if keep_slidersets_by_mod is not None else (only_sset_names or None)
        existed_before = os.path.exists(bs_dir(out_dir)) and is_tool_output_dir(out_dir)
        placement = mo2_placement_override or ("KEEP" if (target_rels and existed_before) else MO2_PLACEMENT)

        label = f"{name} ({len(target_rels)} OSP)" if target_rels else name
        print(f"\n################ [{i}/{len(valid_tasks)}] {label} ################")
        try:
            failed, groups = convert_mod(
                mod, out_dir, engine, stress_poses,
                keep_slidersets=keep_sets,
                sync_from_original=sync_from_orig,
                enable_stress=enable_stress,
                only_osp=only_osp,
                target_osp_rels=target_rels,
            )
            if PROFILE_MODE:
                shutil.rmtree(out_dir, ignore_errors=True)
            for g in groups:
                if g not in all_groups:
                    all_groups.append(g)
            enabled = (
                auto_enable_mod_in_mo2(MO2_EXE_PATH, name, os.path.basename(out_dir), placement=placement)
                if (AUTO_ENABLE_IN_MO2 and not PROFILE_MODE and not test_copy and not no_mo2) else False
            )
            enabled_flags.append(enabled)
            out_names.append(os.path.basename(out_dir))
            if failed:
                had_errors = True
                results.append((label, f"DONE with {len(failed)} failed OSP(s) (retry with CONVERT_FROM_ORIGINAL_MOD=False)"))
            else:
                results.append((label, "OK"))
        except Exception as e:
            had_errors = True
            traceback.print_exc()
            results.append((label, f"FAILED: {e!r}"))

    if _is_verbose_log() or had_errors or len(results) != 1:
        print("\n==================== SUMMARY ====================")
        for n, r in results:
            print(f"  {n}: {r}")
        print("=================================================")

    if out_names:
        print_completion_summary(all_groups, out_names, bool(enabled_flags) and all(enabled_flags))
    if _is_verbose_log():
        print("\n[✓] All tasks finished!")
    return had_errors


def main(*args, profile=False, **kwargs):
    global PROFILE_MODE
    import MorphEngine
    MorphEngine.KDTREE_WORKERS = KDTREE_THREADS
    PROFILE_MODE = bool(profile) or bool(PROFILE_FIRST_OSP)
    try:
        return _main(*args, **kwargs)
    finally:
        _shutdown_pool()


def parse_cli(argv):
    parser = argparse.ArgumentParser(description="BodySlide Outfit Auto-Converter")
    parser.add_argument("mods", nargs="*", help="Mod folder(s) or .osp file(s) to convert (defaults to Config.INPUT_MOD_PATH)")
    parser.add_argument("--no-stress", action="store_true", help="Skip stacked stress-pose calibration")
    parser.add_argument("--out", default="", help="Explicit output folder (single-mod only)")
    parser.add_argument("--only-osp", action="append", default=[], help="Only process OSPs matching substring (repeatable)")
    parser.add_argument("--test-copy", action="store_true", help="Make a throwaway no-stress copy in '<converted name> NoStress' for A/B tests (never added to MO2)")
    parser.add_argument("--profile", action="store_true", help="Convert only the first queued OSP, serially, and print a cProfile report")
    parser.add_argument("--rerun", action="store_true", help="Repeat the last saved Convert / Re-convert / Test-copy run")
    parser.add_argument("--no-mo2", action="store_true", help="Do not add or modify entries in MO2 modlist.txt")
    parser.add_argument("--no-last-run", action="store_true", help="Do not update .dv_last_run.json (keeps Mode 8 --rerun history untouched)")
    parser.add_argument("--only-sliderset", action="append", default=[], help="Only convert SliderSet(s) with this exact name (repeatable)")
    parser.add_argument("--verbose", action="store_true", help="Print full per-shape diagnostic lists and banners to console")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_cli(sys.argv[1:])
    if args.verbose:
        os.environ["DV_VERBOSE"] = "1"
    exit_code = 0
    try:
        if args.rerun:
            last = load_last_run()
            if not last:
                print("[!] No previous run saved yet.")
                exit_code = 1
            else:
                raw_script = last.get("script")
                saved_argv = last.get("argv", [])
                root_real = os.path.realpath(SCRIPT_DIR)
                script_path = None
                if isinstance(raw_script, str) and raw_script.strip():
                    candidates = [os.path.join(SCRIPT_DIR, raw_script)]
                    if os.path.basename(raw_script) == raw_script:
                        candidates.extend(os.path.join(SCRIPT_DIR, sub, raw_script) for sub in ("tools", "bench"))
                    for cand in candidates:
                        cand_real = os.path.realpath(cand)
                        try:
                            inside = os.path.commonpath([root_real, cand_real]) == root_real
                        except ValueError:
                            inside = False
                        if inside and cand_real.lower().endswith(".py") and os.path.isfile(cand_real):
                            script_path = cand_real
                            break
                if script_path is None or not isinstance(saved_argv, list) or not all(isinstance(a, str) for a in saved_argv):
                    print(f"[!] Refusing invalid saved rerun entry: {raw_script!r}")
                    exit_code = 1
                else:
                    rel_script = os.path.relpath(script_path, root_real)
                    print(f"[+] Rerunning: {rel_script} " + " ".join(f'"{a}"' if " " in a else a for a in saved_argv))
                    exit_code = subprocess.run([sys.executable, script_path, *saved_argv], check=False).returncode
        else:
            if not args.profile and not args.no_last_run:
                save_last_run("Converter.py", sys.argv[1:])
            had_errors = main(
                mods=args.mods or None,
                no_stress=args.no_stress,
                explicit_out_arg=args.out,
                only_osp=args.only_osp or None,
                profile=args.profile,
                test_copy=args.test_copy,
                no_mo2=args.no_mo2,
                only_sliderset=args.only_sliderset or None,
            )
            if had_errors:
                exit_code = 1
    except Exception:
        exit_code = 1
        print("\n[!] ERROR ENCOUNTERED:")
        traceback.print_exc()
    finally:
        if PAUSE_ON_FINISH and not sys.argv[1:] and not os.environ.get("DV_NO_PY_PAUSE"):
            input("\nPress ENTER to close this window...")
    sys.exit(exit_code)