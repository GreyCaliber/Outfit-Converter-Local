"""
Configuration & Presets for BodySlide Outfit Auto-Converter
===========================================================
Edit your file paths, MO2 behavior, and geometric tolerances here.
NOTE: Margin, extent, and threshold values directly control 3D geometry behavior.
"""

import os
import re

# =========================================================================
# 1. PRIMARY PATHS (Frequently Edited)
# =========================================================================

# Reference body .osp containing the base mesh and target morph sliders
REF_BODY_OSP_PATH = r"D:\Modlists\JOJ\mods\[NoDelete] Devourment Refactor\CalienteTools\BodySlide\SliderSets\DevourmentSE - Female.osp"

# Name of the <SliderSet> inside the reference OSP to treat as the body
REF_SLIDERSET_NAME = "DevourmentSE - 3BAv2"

# Where converted output mods are saved.
# Empty string ("") -> places output mod beside INPUT_MOD_PATH.
MODS_DIR = r"D:\Modlists\JOJ\mods"

# Fallback mod to convert if you double-click Converter.py without dragging a folder
INPUT_MOD_PATH = r"D:\Modlists\JOJ\mods\TEWOBA Replacer (3BA)"

# Prefix used when auto-generating output folder names: "<OUTPUT_PREFIX><Input Mod Name>"
OUTPUT_PREFIX = "[NoDelete] DV "

# Explicit output folder name (used only when converting a single mod).
# Empty string ("") -> auto-generates: "<OUTPUT_PREFIX><Input Mod Name>"
OUTPUT_MOD_PATH = ""

# Suffix of the throwaway no-stress copy made by "--test-copy" (DV Tools mode 6) for A/B comparisons:
# "<OUTPUT_PREFIX><Mod Name><TEST_COPY_SUFFIX>". It is never added to MO2.
TEST_COPY_SUFFIX = " NoStress"

# Path to ModOrganizer.exe (needed for auto-registering the converted mod in your profile)
MO2_EXE_PATH = r"D:\Modlists\JOJ\ModOrganizer.exe"

# Recorded in .dv_converted marker alongside a hash of geometry tolerances
ENGINE_VERSION = "1.0"


# =========================================================================
# 2. CONVERSION WORKFLOW SETTINGS (Frequently Edited)
# =========================================================================

# True  = Always creates a fresh copy from INPUT_MOD_PATH.
# False = Resumes unfinished files remaining in '_WorkOSPs' (useful if a batch run failed midway).
CONVERT_FROM_ORIGINAL_MOD = True

# True  = Also patches and refines sliders already built into the outfit that match UPGRADE_EXISTING_KEYWORDS.
# False = Only creates new sliders missing from the outfit.
PATCH_EXISTING_SLIDERS = True

# True  = Runs multi-pass stacked collision testing against extreme presets (recommended).
# False = Fast single-slider pass only (may leave minor clipping on extreme body types).
ENABLE_STRESS_POSE_CALIBRATION = True

# True  = Deletes the temporary '_WorkOSPs' queue folder after a 100% successful conversion.
CLEAN_WORKSPACE_ON_SUCCESS = True

# True  = Generates 'dv_metrics.csv' logging per-shape vertices still clipping.
WRITE_METRICS_CSV = False

# True  = Prompts 'Press ENTER to close' so terminal output remains visible.
PAUSE_ON_FINISH = True

# Parallel conversion across OSP files (each worker loads its own copy of the reference body).
#   0 = auto (min(PARALLEL_MAX_AUTO_WORKERS, CPU cores // 2))   1 = off (serial)   N = N worker processes
PARALLEL_WORKERS = 0
PARALLEL_MAX_AUTO_WORKERS = 6   # each worker uses roughly 1 GB of RAM

# True  = Every run becomes a profile run: converts only the first queued OSP (serially) into a throwaway
#         folder next to the scripts, skips MO2, prints a cProfile report and saves 'profile_report.txt'.
#         (Or use mode 3 of 'DV Tools.bat' / the --profile flag instead of editing this.)
PROFILE_FIRST_OSP = False

# Threads used by large KD-tree queries when running serially (PARALLEL_WORKERS = 1 or profile mode).
#   -1 = all cores (default; measured ~35% faster KD-tree time than 1 on a real 3BA outfit)   1 = single-threaded
# Parallel worker processes always use 1. Results are identical either way; only speed differs.
KDTREE_THREADS = -1

# True  = Prints a diagnostic line when a stress pose leaves >50 clipping verts (worst >= 3.0).
DEBUG_CLIP_DIAG = False

# True  = After each SliderSet, collects stretch-spike diagnostics (a vertex flung away from its neighbours) in any
#         stress pose. With VERBOSE_CONSOLE_LOG = False, prints a 1-line summary per SliderSet and saves full
#         per-shape '[spike]' lines to <out_mod_dir>/conversion.log. Only logs.
DEBUG_SPIKE_DIAG = True

# True  = Print full per-shape diagnostic lists (shape verts, cleavage, stretch limiter, stress time,
#         active-set clear, pose stretch, and every '[spike]' line) and full banners to the console.
# False = Compact console summaries; full details are written to <out_mod_dir>/conversion.log.
#         (Override for one run with Converter.py --verbose.)
VERBOSE_CONSOLE_LOG = False

# Stretch limiter (0 = off). Before AND after stress calibration, any slider delta is relaxed wherever it would
# stretch a mesh edge by more than this many times its rest length per unit of slider weight (a vertex flung
# away from its neighbours: spikes, over-stretched ribbons/strings). Only the offending vertices are smoothed.
# Lower = stronger smoothing (1.4), higher = gentler (2.2).
STRETCH_LIMIT_RATIO = 1.8

# True  = Tighter pose stretch limiter with a coarse-edge cap and no target_sliders restriction
#         (fixes coarse strap stretches like Imperial Light T1-strap and hem spikes on Blades / Nordic Carved).
# False = Legacy pose stretch behavior (pose_stretch_ratio = max(4.5, 2.5 * STRETCH_LIMIT_RATIO), targets-only).
ENABLE_COARSE_STRETCH_FIX = True

# True  = SliderSets that share an .osd with NO pristine backup in the original mod still run concurrently,
#         as long as no two of them share an .osd block (same .osd + target name, or same explicit <Data> block).
#         False = always serial in file order for unbacked shared .osd files.
SPLIT_UNBACKED_OSD_CHAINS = True

# Max shapes each process keeps cached (NIF handles + bindings/topology); oldest are dropped first.
# Lower it if workers use too much RAM; 0 = unlimited. Results are identical either way.
WORKER_CACHE_MAX_SHAPES = 48


# =========================================================================
# 3. MO2 & BODYSLIDE INTEGRATION (Frequently Edited)
# =========================================================================

# Automatically add and check the converted mod in your current MO2 profile's modlist.txt
AUTO_ENABLE_IN_MO2 = True

# Where to place the new mod in your MO2 left panel modlist:
#   "BOTTOM"       -> Placed at the very bottom of the modlist (highest priority overwrite).
#   "BELOW_SOURCE" -> Placed immediately below the source mod you converted.
#   "KEEP"         -> Maintains existing position if already in modlist; otherwise bottom.
MO2_PLACEMENT = "BOTTOM"

# Prefix added to BodySlide SliderGroups so you can easily filter for converted outfits.
# Example: "DV " turns group "Nord Armor" into "DV Nord Armor"
GROUP_PREFIX = "DV "

# Groups preserved without prefix so global presets (like 3BA or CBBE) can still see the outfits
PRESET_COMPAT_GROUPS = ("3BA", "3BBB", "CBBE", "3BA Bodies", "CBBE Bodies")


# =========================================================================
# 4. CLEAVAGE & RIGID CHARM TOLERANCES (Tune for Specific Outfits)
# =========================================================================

# Hardware & Ornament Protection (buckles, medallions, rings, buttons):
# Islands with <= this vertex count are treated as rigid ornaments and will not warp or shear.
RIGID_CHARM_MAX_VERTS = 250

# Maximum bounding-box diameter (in Skyrim units) for a rigid charm. (0.0 = disable charm detection)
RIGID_CHARM_MAX_EXTENT = 3.8

# True  = Also treat watertight closed hardware/chain links (0 boundary edges, <= 2.8 units)
#         as rigid charms without rejecting them for 3D normal curvature (fixes ChainHarness & closed clasps).
# False = Legacy rigid charm detection (ext <= 1.9 and flat normals >= 0.70 only).
ENABLE_CLOSED_CHARM_FIX = True

# Collision clearance margins (Skyrim units between cloth and skin)
PENETRATION_MARGIN   = 0.46   # Multi-slider stacked pose clearance
SINGLE_SLIDER_MARGIN = 0.06   # Single-slider pass clearance

# Cleavage bow knot / centre string: the most (in Skyrim units) the knot may sit in front of the points its two straps
# attach to, counted separately for the conforming step and for the stress push (so up to about twice this in total).
# Higher = the string follows huge breasts further out but gets longer and thinner; lower = shorter string that can sit
# deeper between the breasts. Only affects shapes with a detected bow knot (see "cleavage straps/bow knots detected").
KNOT_MAX_FORWARD = 4.0

# Stress-pose push smoothing. When the calibration pushes buried cloth out of the skin, the push is blended into the
# surrounding cloth so it doesn't leave a bump. H9b production defaults are 3 / 3 / 0.35 (with both flags below False).
# Canary #3 (3 / 3 / 0.35 with dir_m + crse) regressed spikes/folds/poke vs Canary #2 (4 / 6 / 0.45) without fixing
# Steel Breastplate or Imperial Light T1-strap on WinterOnBustier. Restored Canary #2 as the experimental baseline.
STRESS_SMOOTH_HOPS = 4
STRESS_SMOOTH_ITERS = 6
STRESS_SMOOTH_FACTOR = 0.45
STRESS_FEATHER_HOPS = 2       # rings of final feathering around the pushed area
STRESS_FEATHER_ITERS = 2      # final feathering iterations

# Opt-in dir_m stress smoothing (H9b default: False).
# True  = Keep smoothed direction while restoring non-outlier magnitude on pushout,
#         and include adjusted_mask vertices in the post-loop feather ring.
# Restored Canary #2 experimental baseline: ENABLE_COARSE_STRETCH_FIX=True, ENABLE_STRESS_DIR_M_SMOOTH=True, 4/6/0.45.
ENABLE_STRESS_DIR_M_SMOOTH = True

# Closed (20261225_041802_932_p28260 vs 20261225_024616_083_p23948): Conf 1848->1840, Poke 4737->4719, Fold 1979->1977,
# Crsh 384->380, but Spk 339->348 (+9; Steel Breastplate Spk 50->58, Conf 29->35). Keep False.
ENABLE_DIR_M_MAG_CAP = False

# Closed (20261225_045949_917_p3516 vs 20261225_024616_083_p23948): Conf 1848->1841, Steel Breastplate Conf 29->27/Fld 87->77/wE 16.7->16.2,
# but Poke 4737->4891 (+154; Steel Plus 170->274, Dev 1384->2151), Spk 339->346, Fold 1979->1998, Crsh 384->387. Keep False.
ENABLE_COARSE_PASS_C_NORMAL_PROJ = False

# Opt-in Stage 5 bounded multi-preset active-set clearance pass (a_clr_sl; enabled 2026-12-24 as Canary #4b experimental baseline).
# Canary #4 (unguarded, 20261224_063649_949_p27740) was rejected due to Fold/Crsh blowup (sum@1 Fold 7729->11082, Crsh 1159->1513).
# Canary #4b (fold/crush guard, 20261224_170658_575_p9156, matched fast:active):
#   sum@1 beats C2 on all 5 metrics: Conf 9992->9371 (-6.2%), Poke 20958->20906 (-0.2%), Spk 3019->3011 (-0.3%), Fold 7729->7504 (-2.9%), Crsh 1159->1142 (-1.5%).
#   sum@1 beats H9b on all 5 metrics: Conf 10137->9371 (-7.6%), Poke 21221->20906 (-1.5%), Spk 3754->3011 (-19.8%), Fold 12194->7504 (-38.5%), Crsh 1420->1142 (-19.6%).
#   Sweep sweep_20261224_194156_275_p27724 vs C4 sweep: 0 Worse, Conf -4.3%, Poke -1.9%, Spk -6.5%, Fold -30.3%, Crsh -6.2%.
ENABLE_ACTIVE_SET_CLEAR = True
# Closed (20261225_140248_734_p16408 vs 20261225_024616_083_p23948): 4 rounds slightly regressed all 5 totals
# (Conf 1848->1850, Poke 4737->4757, Spk 339->341, Fold 1979->1988, Crsh 384->388; sweep 1/49 clean). Keep 2.
ACTIVE_SET_CLEAR_MAX_ROUNDS = 2
# Process-local WS5 trials. C4d adds the distance-query change on top of C4c.
ACTIVE_SET_TRIAL = os.getenv("DV_ASC_TRIAL", "C4b").strip()
if ACTIVE_SET_TRIAL not in ("C4b", "C4c", "C4d"):
    raise ValueError("DV_ASC_TRIAL must be C4b, C4c or C4d")

# Surface normal alignment threshold (0.0 to 1.0):
# Prevents front-facing clothing from binding to back-facing body skin through thin geometry.
NORMAL_ALIGNMENT_THRESHOLD = 0.25

# Experimental Direction Flags (Keep False unless troubleshooting specific non-standard rigs)
FWD_DIR_HORIZONTAL_ONLY = False  # True = zero out Z in reference chest forward vector
CONSISTENT_REST_NORMALS = False  # True = calculate rest normals from triangles rather than NIF data


# =========================================================================
# 5. KEYWORD FILTERS (Names to Ignore or Upgrade)
# =========================================================================

# Sliders that should NEVER be transferred or conformed onto armor/clothing
IGNORE_SLIDER_KEYWORDS = (
    "zap", "nipple", "nipbgone", "extranip", "areola", "labia", "clit", "innieoutie", "anal",
    "vagina", "pussy", "pubic", "crotch", "cameltoe", "navel", "cutepuffy", "seam", "anklesize",
    "wristsize", "neckfix", "oldbaseshape", "vanillasse", "cbpc",
)

# Mesh shapes that represent the underlying body rather than clothing (exempt from cloth bridging)
BODY_SHAPE_KEYWORDS = (
    "anus", "vagina", "labia", "clit", "pussy", "genital", "hands", "femalehand", "hand_",
    "_hand", "1stperson", "fingers", "feet", "femalefoot", "foot_", "_foot", "nails",
    "toes", "tongue", "baseshape", "schlong", "penis", "futa",
)

# Existing outfit sliders eligible for re-conforming if PATCH_EXISTING_SLIDERS = True
UPGRADE_EXISTING_KEYWORDS = (
    "belly", "vore", "bvore", "prey", "struggle", "dv", "ssbbw", "plus", "giant", "pregnant",
    "pregnancy", "breast", "boob", "squeeze", "squish", "push", "cleavage", "gravity",
    "doublemelon", "torso", "chest", "muscle", "butt", "thigh", "calf", "waist", "hip",
    "chubby", "arm", "back", "rib", "ribcage", "leg", "knee", "tummy", "applecheeks", "roundass",
    "clavicle", "sternum", "groin", "shoulder", "7b", "unp",
)

# Keywords where token-prefix matching is safe (e.g. "butt" -> "Buttocks", "pregnan" -> "Pregnancy")
# Short ambiguous words like "rib" ("Ribbon"), "arm" ("Armor"), "back" ("Backpack"), "hip" ("Whip"),
# and "anal" ("Canal") are intentionally excluded so they match whole tokens only.
SAFE_PREFIX_KEYWORDS = (
    "belly", "vore", "bvore", "prey", "pregnan", "breast", "boob", "cleav",
    "gravity", "doublemelon", "torso", "chest", "muscle", "butt", "thigh",
    "calf", "waist", "chubby", "tummy", "clavicle", "sternum", "groin",
    "shoulder", "giant", "ssbbw", "struggle", "roundass", "applecheeks",
)

# Compound anatomical prefixes + short base roots (e.g. "ForearmSize", "Underboob")
ANATOMICAL_PREFIXES = ("fore", "upper", "lower", "under", "side", "mid", "inner", "outer")
ANATOMICAL_BASE_ROOTS = ("arm", "boob", "back", "leg", "hand", "foot", "thigh")


# =========================================================================
# 6. STRESS-TEST CALIBRATION PRESETS (Tiered Orthogonal Stack)
# =========================================================================
# Bare filenames (e.g. "(HXR) Wenchbody Bustier XL.xml") resolve via find_preset_xml.
# How presets work in-game (do NOT remove additive stacking):
#   1. OBody applies a normal base preset (e.g. BustierXL [already very large] or Baphomet Body Plus).
#   2. WinterWeight (WG) dynamically ADDS a WG preset ON TOP of that base preset as weight increases
#      (modeled via stack_preset_xml + stack_scale; large combined weights like Breasts ~3.36 are real).
#   3. PlusXL (WGXXL PLUS XL) uses dedicated WG/SSBBW sliders not present in stock 3BA outfits;
#      this pipeline injects and conforms them from REF_BODY_OSP_PATH (DevourmentSE - 3BAv2).

STRESS_TARGET_MIN_WEIGHT = 0.50
STRESS_PRESETS = [
    {
        "name": "BustierXL",
        "preset_xml": "(HXR) Wenchbody Bustier XL.xml",
        "preset_name": "(Hxr) Wenchbody Bustier XL",
        "size": "big",
        "target_min_weight": STRESS_TARGET_MIN_WEIGHT,
        "skip_negative_small": True,
    },
    {
        "name": "WinterOnBustier",
        "base_preset": "BustierXL",
        "stack_preset_xml": r"D:\Modlists\JOJ\mods\[NoDelete] zRacemenuPresetsSettings\CalienteTools\BodySlide\SliderPresets\(HXR) WBB ASTM WGXXL1.2.xml",
        "stack_preset_name": "",
        "stack_scale": 0.70,
        "size": "big",
        "weights": {"NipBGone": 0.0},
        "target_min_weight": STRESS_TARGET_MIN_WEIGHT,
        "skip_smaller_than": "BustierXL",
        "skip_negative_small": True,
    },
    {
        "name": "PlusOnBaphomet",
        "preset_xml": "Baphomet Body Plus.xml",
        "preset_name": "Baphomet Body Plus",
        "stack_preset_xml": "(HXR) WBB ASTM WGXXL PLUS XL.xml",
        "stack_preset_name": "(HXR) WBB ASTM WG PLUS XL",
        "stack_scale": 0.75,
        "size": "big",
        "target_min_weight": 0.25,
        "skip_negative_small": False,
    },
    {
        "name": "DevourmentBelly",
        "base_preset": "WinterOnBustier",
        "weights": {
            "Belly": 1.10, "BigBelly": 1.05, "FatBelly": 0.90, "PregnancyBelly": 0.85,
            "Giant belly (coldsteelj)": 1.03, "SSBBW WGBelly": 0.80,
            "BellyFrontUpFat_v2": 0.80, "BellyFrontDownFat_v2": 0.60,
            "BellySideUpFat_v2": 1.80, "BellySideDownFat_v2": 1.20, "BellyUnder_v2": 1.50,
            "Vore prey belly": 1.00,
        },
        "target_sliders": {"Giant belly (coldsteelj)", "SSBBW WGBelly", "Vore prey belly"},
    },
    {
        "name": "BVore",
        "weights": {"BVoreL": 1.0, "BVoreR": 1.0, "Breasts": 1.5, "BreastGravity2": 1.5},
        "target_sliders": {"BVoreL", "BVoreR"},
    },
]


# =========================================================================
# 7. KEYWORD MATCHING HELPERS (logic for the keyword tuples above; no need to edit)
# =========================================================================
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|\d|$)|[A-Z]?[a-z]+|\d+")
_SPLIT_RE = re.compile(r"[^a-z0-9]+")


def _keyword_matches(name, keywords):
    if not name:
        return False
    lower = name.lower()
    raw_tokens = {t for t in _SPLIT_RE.split(lower) if t}
    camel_tokens = {t.lower() for t in _CAMEL_RE.findall(name) if t}
    tokens = raw_tokens | camel_tokens

    for kw in keywords:
        if "_" in kw or len(kw) >= 6 or kw in ("7b", "unp", "cbpc", "bvore", "ssbbw"):
            if kw in lower:
                return True
            continue
        if kw in tokens or (kw + "s") in tokens or (kw + "es") in tokens:
            return True
        if any(kw.startswith(p) or p.startswith(kw) for p in SAFE_PREFIX_KEYWORDS):
            if any(t.startswith(kw) for t in tokens):
                return True
        if kw in ANATOMICAL_BASE_ROOTS:
            for pref in ANATOMICAL_PREFIXES:
                if (pref + kw) in tokens or (pref + kw + "s") in tokens:
                    return True
    return False


def should_ignore_slider(name):
    return _keyword_matches(name, IGNORE_SLIDER_KEYWORDS)


def should_upgrade_existing_slider(name):
    return _keyword_matches(name, UPGRADE_EXISTING_KEYWORDS) and not should_ignore_slider(name)


def is_body_part_name(target_name, shape_name):
    return _keyword_matches(target_name or "", BODY_SHAPE_KEYWORDS) or _keyword_matches(shape_name or "", BODY_SHAPE_KEYWORDS)