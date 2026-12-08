"""
Tools.py — BodySlide Maintenance Tools (one CLI, four subcommands)
==================================================================
  py -3 Tools.py clean-groups [mod folder ...] [--dry-run]
      Prunes deleted SliderSets from a mod's SliderGroups\\*.xml (dead <Member> tags, empty <Group>
      blocks, empty .xml files). Assumes the referenced SliderSets live in the same mod; do not run it on a
      standalone SliderGroups patch mod that points to another mod's outfits.
  py -3 Tools.py reconvert [converted or original mod folder ...] [--resume] [--no-stress] [--only-osp TEXT] [--profile]
      Re-converts ONLY the outfits still listed in SliderGroups, fresh from the original mod.
  py -3 Tools.py deploy-followers [follower mod folder ...] [--source DIR] [--scan-all] [--dry-run] [--no-backup]
      Copies your built Devourment/3BA body and .tri morph files into standalone follower mods.
  py -3 Tools.py slidersets <.osp file ...>
      Lists the SliderSet names inside .osp files in a paste-ready form for .dv_bench/test_pack.json.

(was CleanSliderGroups.py, ReconvertKept.py, DeployFollowerBody.py and getslidersetnames.bat; Converter is
only imported when 'reconvert' runs, so the other commands stay light.)
"""

import argparse
import os
import shutil
import sys
import traceback
import xml.etree.ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import Config
from Config import (
    MODS_DIR,
    INPUT_MOD_PATH,
    OUTPUT_MOD_PATH,
    OUTPUT_PREFIX,
    PRESET_COMPAT_GROUPS,
    PAUSE_ON_FINISH,
)
from Common import clean_path_arg, parse_xml_safe, save_last_run


def _converter():
    """Converter pulls in numpy/pynifly; import it only for the subcommand that needs it."""
    import Converter
    return Converter


# =========================================================================
# 1. clean-groups (was CleanSliderGroups.py)
# =========================================================================
# =========================================================================
# CONFIGURATION
# =========================================================================
CHECK_SHAPEDATA = True   # True = also treat SliderSets with missing local ShapeData NIFs as deleted
                         #        (automatically skipped if the mod has no ShapeData folder)
DRY_RUN         = False  # True = preview what would be removed without modifying any files


# =========================================================================
# HELPERS
# =========================================================================
def resolve_bodyslide_dir(folder):
    bs = os.path.join(folder, "CalienteTools", "BodySlide")
    if os.path.isdir(bs):
        return bs
    if os.path.isdir(os.path.join(folder, "SliderSets")) or os.path.isdir(os.path.join(folder, "SliderGroups")):
        return folder
    return None


def collect_live_slidersets(bs_dir, check_shapedata=True, parse_errors=None):
    sets_dir = os.path.join(bs_dir, "SliderSets")
    shapedata_dir = os.path.join(bs_dir, "ShapeData")
    has_local_shapedata = check_shapedata and os.path.isdir(shapedata_dir)

    live_ssets = set()
    missing_shapedata = []
    osp_count = 0

    for dirpath, _, filenames in os.walk(sets_dir):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".osp"):
                continue
            osp_count += 1
            osp_path = os.path.join(dirpath, fn)
            osp_rel = os.path.relpath(osp_path, sets_dir)
            try:
                root = parse_xml_safe(osp_path).getroot()
            except Exception as e:
                print(f"  [!] Could not parse '{osp_rel}': {e}")
                if parse_errors is not None:
                    parse_errors.append(osp_rel)
                continue

            for sset in root.findall("SliderSet"):
                name = sset.get("name")
                if not name:
                    continue
                if has_local_shapedata:
                    df = (sset.findtext("DataFolder") or "").strip().replace("/", os.sep).replace("\\", os.sep)
                    sf = (sset.findtext("SourceFile") or "").strip().replace("/", os.sep).replace("\\", os.sep)
                    if df and sf:
                        nif_path = os.path.join(shapedata_dir, df, sf)
                        if not os.path.isfile(nif_path):
                            missing_shapedata.append((osp_rel, name, os.path.join(df, sf)))
                            continue
                live_ssets.add(name)

    return osp_count, live_ssets, missing_shapedata


def clean_slider_groups(bs_dir, live_ssets, dry_run=False):
    groups_dir = os.path.join(bs_dir, "SliderGroups")
    if not os.path.isdir(groups_dir):
        return 0, [], [], []

    xml_count = 0
    removed_members = []
    removed_groups = []
    deleted_files = []

    for dirpath, _, filenames in os.walk(groups_dir):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".xml"):
                continue
            xml_count += 1
            xml_path = os.path.join(dirpath, fn)
            xml_rel = os.path.relpath(xml_path, groups_dir)
            try:
                tree = parse_xml_safe(xml_path)
            except Exception as e:
                print(f"  [!] Could not parse group XML '{xml_rel}': {e}")
                continue

            root = tree.getroot()
            file_changed = False
            kept_groups = 0

            for grp in list(root.findall("Group")):
                grp_name = grp.get("name", "<unnamed>")
                for mem in list(grp.findall("Member")):
                    m_name = mem.get("name")
                    if not m_name or m_name not in live_ssets:
                        grp.remove(mem)
                        file_changed = True
                        removed_members.append((xml_rel, grp_name, m_name or "<unnamed>"))

                if not grp.findall("Member"):
                    root.remove(grp)
                    file_changed = True
                    removed_groups.append((xml_rel, grp_name))
                else:
                    kept_groups += 1

            if file_changed:
                if not dry_run:
                    if kept_groups > 0:
                        ET.indent(tree, space="    ")
                        tree.write(xml_path, encoding="utf-8", xml_declaration=True)
                    else:
                        os.remove(xml_path)
                if kept_groups == 0:
                    deleted_files.append(xml_rel)

    return xml_count, removed_members, removed_groups, deleted_files


def process_folder(folder, dry_run=DRY_RUN):
    folder = clean_path_arg(folder)
    label = os.path.basename(folder) or folder
    print(f"\n=== {label} ===")

    if not os.path.isdir(folder):
        print(f"  [!] Folder not found: {folder}")
        return

    bs_dir = resolve_bodyslide_dir(folder)
    if not bs_dir:
        print("  [!] No BodySlide folder (CalienteTools\\BodySlide) found; skipped.")
        return

    sets_dir = os.path.join(bs_dir, "SliderSets")
    if not os.path.isdir(sets_dir):
        print("  [!] No SliderSets folder found; skipped to avoid clearing a standalone SliderGroups mod.")
        return

    parse_errors = []
    osp_count, live_ssets, missing_sd = collect_live_slidersets(
        bs_dir, check_shapedata=CHECK_SHAPEDATA, parse_errors=parse_errors
    )
    print(f"  [+] SliderSets found: {len(live_ssets)} valid across {osp_count} .osp file(s)")
    if missing_sd:
        print(f"  [-] Excluded (missing ShapeData NIF): {len(missing_sd)}")
        for osp_rel, sname, nif_rel in missing_sd:
            print(f"        - {sname} ({osp_rel} -> missing {nif_rel})")

    if parse_errors:
        print(f"  [!] {len(parse_errors)} .osp file(s) could not be parsed; SliderGroups left untouched "
              f"to avoid deleting valid members.")
        return

    xml_count, rem_mems, rem_grps, del_files = clean_slider_groups(bs_dir, live_ssets, dry_run=dry_run)
    if xml_count == 0:
        print("  [-] No SliderGroups XML files found.")
        return

    tag = "WOULD REMOVE" if dry_run else "Removed"
    if not rem_mems and not rem_grps and not del_files:
        print(f"  [✓] SliderGroups already clean ({xml_count} XML file(s) checked).")
        return

    print(f"  [✓] {tag} {len(rem_mems)} member(s), {len(rem_grps)} empty group(s), {len(del_files)} empty XML file(s):")
    for xml_rel, grp_name, m_name in rem_mems:
        print(f"        - [{xml_rel} | {grp_name}] {m_name}")
    for xml_rel, grp_name in rem_grps:
        print(f"        * Empty group removed: [{xml_rel}] {grp_name}")
    for xml_rel in del_files:
        print(f"        * Empty file deleted : {xml_rel}")

# =========================================================================
# 2. reconvert (was ReconvertKept.py)
# =========================================================================
def resolve_mod_pair(folder, single_run=False):
    Converter = _converter()
    has_bodyslide = Converter.has_bodyslide
    folder = clean_path_arg(folder)
    is_converted = (
        os.path.exists(os.path.join(folder, Converter.MARKER_FILE))
        or (bool(OUTPUT_PREFIX) and os.path.basename(folder).startswith(OUTPUT_PREFIX))
    )

    if is_converted:
        conv_dir = folder
        marker_info = Converter.read_marker_info(conv_dir)
        src = marker_info.get("source", "")
        orig_dir = src if (src and os.path.isdir(src)) else None
        if not orig_dir:
            base = os.path.basename(conv_dir)
            orig_name = base[len(OUTPUT_PREFIX):] if base.startswith(OUTPUT_PREFIX) else base
            cand = os.path.join(MODS_DIR or os.path.dirname(conv_dir), orig_name)
            if os.path.isdir(cand):
                orig_dir = cand
        if not orig_dir or not has_bodyslide(orig_dir):
            raise FileNotFoundError(f"Could not locate original mod for '{conv_dir}'.")

        # Older converted mods may lack a marker; write one so workspace safety accepts it
        if not os.path.exists(os.path.join(conv_dir, Converter.MARKER_FILE)):
            Converter.write_marker_file(conv_dir, orig_dir)
        else:
            old_hash = marker_info.get("config_hash")
            cur_hash = Converter.compute_config_hash()
            if old_hash and old_hash != cur_hash:
                print(f"[*] '{os.path.basename(conv_dir)}' used older Config tolerances ({old_hash}); updating to {cur_hash}.")
        return orig_dir, conv_dir

    orig_dir = folder
    conv_dir = (OUTPUT_MOD_PATH.strip() if single_run else "") or Converter.default_output_dir(orig_dir)
    if os.path.normcase(os.path.abspath(conv_dir)) == os.path.normcase(os.path.abspath(orig_dir)):
        raise ValueError(f"Converted folder equals the original folder; refusing to reconvert '{orig_dir}' onto itself.")
    if not has_bodyslide(conv_dir):
        raise FileNotFoundError(f"Converted mod not found for '{orig_dir}':\n  {conv_dir}")
    return orig_dir, conv_dir


def collect_kept_slidersets(conv_dir):
    bs_dir = _converter().bs_dir
    _, live_ssets, _ = collect_live_slidersets(bs_dir(conv_dir), check_shapedata=False)
    if not live_ssets:
        return set()

    groups_dir = bs_dir(conv_dir, "SliderGroups")
    if not os.path.isdir(groups_dir):
        return live_ssets

    compat_low = {g.lower() for g in PRESET_COMPAT_GROUPS}
    non_compat_members, all_members = set(), set()
    saw_non_compat_group = False

    for dirpath, _, filenames in os.walk(groups_dir):
        for fn in sorted(filenames):
            if not fn.lower().endswith(".xml"):
                continue
            try:
                root = parse_xml_safe(os.path.join(dirpath, fn)).getroot()
            except Exception:
                continue
            for grp in root.findall("Group"):
                gname = (grp.get("name") or "").lower()
                members = {m.get("name") for m in grp.findall("Member") if m.get("name")}
                all_members.update(members)
                if gname not in compat_low:
                    saw_non_compat_group = True
                    non_compat_members.update(members)

    if saw_non_compat_group:
        return non_compat_members & live_ssets
    return (all_members & live_ssets) if all_members else live_ssets


def reconvert_main(folders=None, resume=False, no_stress=False, only_osp=None, profile=False):
    Converter = _converter()
    if not folders:
        folders = [OUTPUT_MOD_PATH.strip() or Converter.default_output_dir(INPUT_MOD_PATH)]
    folders = [f for f in folders if f and f.strip()]
    single_run = len(folders) == 1

    orig_mods = []
    keep_by_mod = {}
    out_overrides = {}
    prep_errors = []

    for raw in folders:
        try:
            orig_dir, conv_dir = resolve_mod_pair(raw, single_run=single_run)
            kept = collect_kept_slidersets(conv_dir)
            if not kept:
                print(f"[!] No kept SliderSets found in '{os.path.basename(conv_dir)}'; skipping.")
                continue
            print(f"[+] {os.path.basename(orig_dir)} -> {len(kept)} kept outfit(s) from '{os.path.basename(conv_dir)}'")
            orig_mods.append(orig_dir)
            keep_by_mod[orig_dir] = kept
            out_overrides[orig_dir] = conv_dir
        except Exception as e:
            print(f"[!] Skipping '{raw}': {e}")
            prep_errors.append((raw, repr(e)))

    if not orig_mods:
        print("\n[!] Nothing to reconvert.")
        return bool(prep_errors)

    had_errors = Converter.main(
        orig_mods,
        keep_slidersets_by_mod=keep_by_mod,
        out_dir_overrides=out_overrides,
        mo2_placement_override="KEEP",
        force_fresh=(not resume),
        no_stress=no_stress,
        only_osp=only_osp,
        profile=profile,
    )
    return bool(had_errors or prep_errors)

# =========================================================================
# 3. deploy-followers (was DeployFollowerBody.py)
# =========================================================================
BODY_FILENAMES = ("femalebody_0.nif", "femalebody_1.nif", "femalebody.tri")
HANDS_FILENAMES = ("femalehands_0.nif", "femalehands_1.nif", "femalehands.tri")
FEET_FILENAMES = ("femalefeet_0.nif", "femalefeet_1.nif", "femalefeet.tri")


def _get_active_mo2_mods():
    """Reads the active MO2 profile's modlist.txt and returns active mods from highest priority to lowest."""
    if not Config.MO2_EXE_PATH or not os.path.isfile(Config.MO2_EXE_PATH):
        return []
    mo2_dir = os.path.dirname(Config.MO2_EXE_PATH)
    ini_path = os.path.join(mo2_dir, "ModOrganizer.ini")
    if not os.path.isfile(ini_path):
        return []

    profile_name = "Default"
    in_general = False
    with open(ini_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if s.startswith("["):
                in_general = s.lower() == "[general]"
            elif in_general and s.lower().startswith("selected_profile="):
                raw = s.split("=", 1)[1].strip()
                profile_name = raw[len("@ByteArray("):-1] if raw.startswith("@ByteArray(") and raw.endswith(")") else raw
                break

    modlist_path = os.path.join(mo2_dir, "profiles", profile_name, "modlist.txt")
    if not os.path.isfile(modlist_path):
        return []

    mods_root = Config.MODS_DIR or os.path.join(mo2_dir, "mods")
    active_mods_highest_first = []
    with open(modlist_path, "r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line.startswith("+"):
                mod_name = line[1:].strip()
                mod_path = os.path.join(mods_root, mod_name)
                if os.path.isdir(mod_path):
                    active_mods_highest_first.append(mod_path)
    return active_mods_highest_first


def find_source_body_dir(custom_source=""):
    """Locates the source directory containing built 3BA/Devourment body meshes."""
    if custom_source:
        p = clean_path_arg(custom_source)
        if os.path.isdir(p) and os.path.isfile(os.path.join(p, "femalebody_0.nif")):
            return p
        sub = os.path.join(p, "meshes", "actors", "character", "character assets")
        if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, "femalebody_0.nif")):
            return sub
        raise FileNotFoundError(f"Source folder does not contain femalebody_0.nif: {custom_source}")

    # 1. Check active MO2 mods from highest priority to lowest
    for mod_path in _get_active_mo2_mods():
        cand = os.path.join(mod_path, "meshes", "actors", "character", "character assets")
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "femalebody_0.nif")):
            return cand

    # 2. Check MO2 overwrite
    if Config.MO2_EXE_PATH:
        cand = os.path.join(os.path.dirname(Config.MO2_EXE_PATH), "overwrite", "meshes", "actors", "character", "character assets")
        if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "femalebody_0.nif")):
            return cand

    # 3. Fallback scan of MODS_DIR
    mods_root = Config.MODS_DIR or (os.path.dirname(Config.INPUT_MOD_PATH.rstrip(r"\/")) if Config.INPUT_MOD_PATH else "")
    if mods_root and os.path.isdir(mods_root):
        for entry in os.scandir(mods_root):
            if not entry.is_dir():
                continue
            name_l = entry.name.lower()
            if any(k in name_l for k in ("devourment", "3ba", "cbbe")):
                cand = os.path.join(entry.path, "meshes", "actors", "character", "character assets")
                if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, "femalebody_0.nif")):
                    return cand

    return None


def locate_follower_body_dirs(target_mod_dir):
    found = []
    meshes_root = os.path.join(target_mod_dir, "meshes")
    if not os.path.isdir(meshes_root):
        return found

    for dirpath, _, filenames in os.walk(meshes_root):
        fn_lower = {fn.lower() for fn in filenames}
        if "femalebody_0.nif" in fn_lower or "femalebody_1.nif" in fn_lower:
            norm_path = os.path.normpath(dirpath).replace("\\", "/")
            if "character assets" in norm_path.lower():
                continue
            found.append(dirpath)
    return sorted(found)


def sync_files_to_dir(src_dir, dst_dir, file_group, dry_run=False, backup=True):
    synced = []
    for fn in file_group:
        src_file = os.path.join(src_dir, fn)
        if not os.path.isfile(src_file):
            continue
        dst_file = os.path.join(dst_dir, fn)

        if not dry_run:
            if backup and os.path.isfile(dst_file) and not os.path.isfile(dst_file + ".dv_bak"):
                shutil.copy2(dst_file, dst_file + ".dv_bak")
            shutil.copy2(src_file, dst_file)
        synced.append(fn)
    return synced


def deploy_to_mod(mod_dir, src_body_dir, dry_run=False, backup=True):
    mod_dir = clean_path_arg(mod_dir)
    mod_name = os.path.basename(mod_dir) or mod_dir
    target_dirs = locate_follower_body_dirs(mod_dir)
    if not target_dirs:
        return 0

    print(f"\n=== {mod_name} ===")
    print(f"  [+] Found {len(target_dirs)} custom follower body folder(s):")

    total_synced = 0
    tag = "[DRY-RUN] Would copy" if dry_run else "[✓] Copied"

    for dst_dir in target_dirs:
        rel = os.path.relpath(dst_dir, mod_dir)
        print(f"    -> {rel}")

        copied_body = sync_files_to_dir(src_body_dir, dst_dir, BODY_FILENAMES, dry_run=dry_run, backup=backup)
        total_synced += len(copied_body)
        print(f"       {tag} body files: {', '.join(copied_body)}")

        dst_files_lower = {f.lower() for f in os.listdir(dst_dir)}
        if "femalehands_0.nif" in dst_files_lower or "femalehands_1.nif" in dst_files_lower:
            copied_hands = sync_files_to_dir(src_body_dir, dst_dir, HANDS_FILENAMES, dry_run=dry_run, backup=backup)
            total_synced += len(copied_hands)
            print(f"       {tag} hand files: {', '.join(copied_hands)}")

        if "femalefeet_0.nif" in dst_files_lower or "femalefeet_1.nif" in dst_files_lower:
            copied_feet = sync_files_to_dir(src_body_dir, dst_dir, FEET_FILENAMES, dry_run=dry_run, backup=backup)
            total_synced += len(copied_feet)
            print(f"       {tag} foot files: {', '.join(copied_feet)}")

    return total_synced


def deploy_main(args):

    src_dir = find_source_body_dir(args.source)
    if not src_dir:
        print("[!] ERROR: Could not locate built 3BA body files (femalebody_0.nif).")
        print("    Build 'DevourmentSE - 3BAv2' in BodySlide with 'Build Morphs' checked, or pass --source <dir>.")
        return 1

    print(f"[*] Winning source body: {src_dir}")
    has_tri = os.path.isfile(os.path.join(src_dir, "femalebody.tri"))
    if not has_tri:
        print("  [!] WARNING: 'femalebody.tri' is missing from the source folder!")
        print("      Followers will have the 3BA body, but won't morph in-game (belly growth/vore).")
        print("      Re-build the body in BodySlide with 'Build Morphs' checked to fix this.")

    target_mods = []
    if args.scan_all:
        mods_root = Config.MODS_DIR or (os.path.dirname(Config.INPUT_MOD_PATH.rstrip(r"\/")) if Config.INPUT_MOD_PATH else "")
        if not mods_root or not os.path.isdir(mods_root):
            print("[!] ERROR: Config.MODS_DIR is not set or not a valid folder.")
            return 1
        for entry in sorted(os.scandir(mods_root), key=lambda e: e.name.lower()):
            if entry.is_dir() and not entry.name.startswith("[NoDelete] DV"):
                target_mods.append(entry.path)
    else:
        raw_mods = args.mods or ([input("Drop follower mod folder: ")] if not args.mods else [])
        target_mods = [clean_path_arg(m) for m in raw_mods if m and m.strip()]

    if not target_mods:
        print("[!] No target follower mod folders specified.")
        return 1

    total_mods_patched = 0
    total_files_copied = 0

    for m in target_mods:
        if not os.path.isdir(m):
            continue
        copied = deploy_to_mod(m, src_dir, dry_run=args.dry_run, backup=not args.no_backup)
        if copied > 0:
            total_mods_patched += 1
            total_files_copied += copied

    print("\n==================== SUMMARY ====================")
    print(f"  Target mods scanned : {len(target_mods)}")
    print(f"  Follower mods found : {total_mods_patched}")
    print(f"  Files deployed      : {total_files_copied}")
    if args.dry_run:
        print("  * DRY RUN: No files were actually modified.")
    print("=================================================")
    return 0


# =========================================================================
# 4. slidersets (was getslidersetnames.bat)
# =========================================================================
def slidersets_main(args):
    paths = [clean_path_arg(a) for a in args.paths if a.strip()]
    if not paths:
        p = clean_path_arg(input("Drop or paste .osp file: "))
        paths = [p] if p else []
    for p in paths:
        if not os.path.isfile(p):
            print(f"  [!] Not a file: {p}")
            continue
        print(f"\n=== {os.path.basename(p)} ===\nJSON path: \"{p.replace(chr(92), '/')}\"")
        for s in parse_xml_safe(p).getroot().findall("SliderSet"):
            print(f'  "{s.get("name") or ""}",')
    return 0


def clean_groups_main(args):
    folders = [a for a in args.folders if a.strip()]
    if not folders:
        p = clean_path_arg(input("Drop or paste mod folder: "))
        if not p:
            return 0
        folders = [p]
    dry_run = DRY_RUN or args.dry_run
    if dry_run:
        print("[*] DRY_RUN = True (no files will be modified)")
    for folder in folders:
        process_folder(folder, dry_run=dry_run)
    print("\n[✓] Done!")
    return 0


# =========================================================================
# CLI
# =========================================================================
def build_parser():
    p = argparse.ArgumentParser(description="DV BodySlide maintenance tools")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("clean-groups", help="Prune deleted SliderSets from a mod's SliderGroups")
    c.add_argument("folders", nargs="*", help="Mod folder(s) to clean")
    c.add_argument("--dry-run", action="store_true", help="Preview removals without modifying files")

    r = sub.add_parser("reconvert", help="Re-convert kept outfits fresh from the original mod")
    r.add_argument("folders", nargs="*", help="Converted or original mod folder(s)")
    r.add_argument("--resume", action="store_true", help="Resume existing _WorkOSPs instead of cloning fresh")
    r.add_argument("--no-stress", action="store_true", help="Skip stacked stress-pose calibration")
    r.add_argument("--only-osp", action="append", default=[], help="Only process OSPs matching substring (repeatable)")
    r.add_argument("--profile", action="store_true", help="Convert only the first queued OSP, serially, and print a cProfile report")

    d = sub.add_parser("deploy-followers", help="Sync 3BA/Devourment body files to standalone followers")
    d.add_argument("mods", nargs="*", help="Follower mod folder(s) to patch")
    d.add_argument("--source", default="", help="Path to source folder containing femalebody_0.nif/.tri")
    d.add_argument("--scan-all", action="store_true", help="Scan every mod folder in Config.MODS_DIR")
    d.add_argument("--dry-run", action="store_true", help="Preview without overwriting files")
    d.add_argument("--no-backup", action="store_true", help="Do not create .dv_bak backups of original files")

    s = sub.add_parser("slidersets", help="List SliderSet names inside .osp files (paste-ready)")
    s.add_argument("paths", nargs="*", help=".osp file(s)")
    return p


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv)
    interactive = len(argv) <= 1  # nothing after the subcommand = started by hand / double-click
    no_pause = bool(os.environ.get("DV_NO_PY_PAUSE"))
    code = 0
    try:
        if args.cmd == "clean-groups":
            code = clean_groups_main(args) or 0
        elif args.cmd == "reconvert":
            if not args.profile:
                save_last_run("Tools.py", argv)
            code = 1 if reconvert_main(
                folders=args.folders or None, resume=args.resume, no_stress=args.no_stress,
                only_osp=args.only_osp or None, profile=args.profile,
            ) else 0
        elif args.cmd == "deploy-followers":
            code = deploy_main(args) or 0
        elif args.cmd == "slidersets":
            code = slidersets_main(args) or 0
    except Exception:
        code = 1
        print("\n[!] ERROR ENCOUNTERED:")
        traceback.print_exc()
    finally:
        if args.cmd == "reconvert":
            pause = PAUSE_ON_FINISH and interactive and not no_pause
        elif args.cmd in ("clean-groups", "deploy-followers"):
            pause = interactive and not no_pause
        else:
            pause = False
        if pause:
            input("\nPress ENTER to close this window...")
    return code


if __name__ == "__main__":
    sys.exit(main())
