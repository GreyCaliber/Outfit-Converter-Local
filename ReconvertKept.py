"""
Re-Convert Kept Outfits From Original Mod
=========================================
1. Accepts either a converted '<OUTPUT_PREFIX>...' folder OR an original mod folder.
2. Reads the remaining kept SliderSets from SliderGroups (intersected with live SliderSets).
3. Re-converts ONLY those kept outfits fresh from the original unconverted mod.
"""

import argparse
import os
import sys
import traceback

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from Config import (
    MODS_DIR,
    INPUT_MOD_PATH,
    OUTPUT_MOD_PATH,
    OUTPUT_PREFIX,
    PRESET_COMPAT_GROUPS,
    PAUSE_ON_FINISH,
)
from Common import clean_path_arg, parse_xml_safe, save_last_run
from CleanSliderGroups import collect_live_slidersets
import Converter
from Converter import bs_dir, has_bodyslide


def resolve_mod_pair(folder, single_run=False):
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


def main(folders=None, resume=False, no_stress=False, only_osp=None, profile=False):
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


def parse_cli(argv):
    parser = argparse.ArgumentParser(description="Re-Convert Kept Outfits From Original Mod")
    parser.add_argument("folders", nargs="*", help="Converted or original mod folder(s)")
    parser.add_argument("--resume", action="store_true", help="Resume existing _WorkOSPs instead of cloning fresh")
    parser.add_argument("--no-stress", action="store_true", help="Skip stacked stress-pose calibration")
    parser.add_argument("--only-osp", action="append", default=[], help="Only process OSPs matching substring (repeatable)")
    parser.add_argument("--profile", action="store_true", help="Convert only the first queued OSP, serially, and print a cProfile report")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_cli(sys.argv[1:])
    if not args.profile:
        save_last_run("ReconvertKept.py", sys.argv[1:])
    exit_code = 0
    try:
        if main(
            folders=args.folders or None,
            resume=args.resume,
            no_stress=args.no_stress,
            only_osp=args.only_osp or None,
            profile=args.profile,
        ):
            exit_code = 1
    except Exception:
        exit_code = 1
        print("\n[!] ERROR ENCOUNTERED:")
        traceback.print_exc()
    finally:
        if PAUSE_ON_FINISH and not sys.argv[1:] and not os.environ.get("DV_NO_PY_PAUSE"):
            input("\nPress ENTER to close this window...")
    sys.exit(exit_code)
