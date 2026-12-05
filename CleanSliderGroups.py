"""
BodySlide SliderGroups Cleaner
==============================
Scans a mod's CalienteTools\\BodySlide\\SliderSets and ShapeData to find which
SliderSets still exist, then prunes deleted entries from SliderGroups\\*.xml
(removing dead <Member> tags, empty <Group> blocks, and empty .xml files).

NOTE: Standalone cleanup assumes the referenced SliderSets live in the same mod;
do not run it on a standalone SliderGroups patch mod that points to another mod's outfits.
"""

import argparse
import os
import sys
import xml.etree.ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from Common import clean_path_arg, parse_xml_safe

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


def parse_cli(argv):
    parser = argparse.ArgumentParser(description="BodySlide SliderGroups Cleaner")
    parser.add_argument("folders", nargs="*", help="Mod folder(s) to clean")
    parser.add_argument("--dry-run", action="store_true", help="Preview removals without modifying files")
    return parser.parse_args(argv)


def main():
    args = parse_cli(sys.argv[1:])
    folders = [a for a in args.folders if a.strip()]
    standalone = not folders
    if standalone:
        p = clean_path_arg(input("Drop or paste mod folder: "))
        if not p:
            return
        folders = [p]

    dry_run = DRY_RUN or args.dry_run
    if dry_run:
        print("[*] DRY_RUN = True (no files will be modified)")

    for folder in folders:
        process_folder(folder, dry_run=dry_run)

    print("\n[✓] Done!")
    if standalone and not os.environ.get("DV_NO_PY_PAUSE"):
        input("\nPress ENTER to close this window...")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        if not sys.argv[1:] and not os.environ.get("DV_NO_PY_PAUSE"):
            input("\nPress ENTER to close this window...")