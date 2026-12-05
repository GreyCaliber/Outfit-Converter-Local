"""
Configuration & Presets for BodySlide Outfit Auto-Converter
===========================================================
Edit your file paths, MO2 behavior, and geometric tolerances here.
NOTE: Margin, extent, and threshold values directly control 3D geometry behavior.
"""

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

# Path to ModOrganizer.exe (needed for auto-registering the converted mod in your profile)
MO2_EXE_PATH = r"D:\Modlists\JOJ\ModOrganizer.exe"

# Recorded in .dv_converted marker alongside a hash of geometry tolerances
ENGINE_VERSION = "1.0"


# =========================================================================
# 2. CONVERSION WORKFLOW SETTINGS (Frequently Edited)
# =========================================================================

# True  = Always creates a fresh copy from INPUT_MOD_PATH.
# False = Resumes unfinished files remaining in '_WorkOSPs' (useful if a batch run failed midway).
CONVERT_FROM_ORIGINAL_MOD = False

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
PARALLEL_MAX_AUTO_WORKERS = 8   # each worker uses roughly 1 GB of RAM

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

# True  = SliderSets that share an .osd with NO pristine backup in the original mod still run concurrently,
#         as long as no two of them share an .osd block (same .osd + target name, or same explicit <Data> block).
#         Before this, any such group ran one set after another in a single worker while the others sat idle.
#         False = old behaviour (always serial in file order for unbacked shared .osd files).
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

# Half-width (|x|) of the cleavage zone. _build_cleav_straps seeds its search at min(this, 1.65) and
# expands outward to max(5.2, this + 0.4), so values below ~4.8 mostly change the expansion, not the seed.
CLEFT_X_LIMIT = 4.8

# Hardware & Ornament Protection (buckles, medallions, rings, buttons):
# Islands with <= this vertex count are treated as rigid ornaments and will not warp or shear.
RIGID_CHARM_MAX_VERTS = 250

# Maximum bounding-box diameter (in Skyrim units) for a rigid charm. (0.0 = disable charm detection)
RIGID_CHARM_MAX_EXTENT = 3.8

# Collision clearance margins (Skyrim units between cloth and skin)
PENETRATION_MARGIN   = 0.46   # Multi-slider stacked pose clearance
SINGLE_SLIDER_MARGIN = 0.06   # Single-slider pass clearance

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
# 6. STRESS-TEST CALIBRATION PRESETS (Worst-Case Combination Testing)
# =========================================================================
# Bare filenames (e.g. "(HXR) WBB ASTM WGXXL1.2.xml") also work via find_preset_xml.

STRESS_TARGET_MIN_WEIGHT = 0.50
STRESS_PRESETS = [
    {
        "name": "HyperBody",
        "preset_xml": r"D:\Modlists\JOJ\mods\[NoDelete] zRacemenuPresetsSettings\CalienteTools\BodySlide\SliderPresets\(HXR) WBB ASTM WGXXL1.2.xml",
        "preset_name": "",
        "size": "big",
        "weights": {"NipBGone": 0.0},
        "target_min_weight": STRESS_TARGET_MIN_WEIGHT,
    },
    {
        "name": "WinterWeightStack",
        "base_preset": "HyperBody",
        "scale_positive": 1.35,
        "target_min_weight": 0.65,
    },
    {
        "name": "DevourmentBelly",
        "base_preset": "HyperBody",
        "weights": {
            "Belly": 1.10, "BigBelly": 1.05, "FatBelly": 0.90, "PregnancyBelly": 0.85,
            "Giant belly (coldsteelj)": 1.03, "SSBBW WGBelly": 0.80,
            "BellyFrontUpFat_v2": 0.80, "BellyFrontDownFat_v2": 0.60,
            "BellySideUpFat_v2": 1.80, "BellySideDownFat_v2": 1.20, "BellyUnder_v2": 1.50,
            "Vore prey belly": 1.00,
        },
        "target_only_overrides": True,
    },
    {
        "name": "PlusSize",
        "weights": {
            "SSBBW UltKir body": 0.65,
            "SSBBW2 body": 0.65,
            "SSBBW3 body": 0.75,
            "SSBBW_Muscled": 0.50,
        },
        "target_min_weight": 0.30,
    },
    {
        "name": "HyperPlus",
        "base_preset": "HyperBody",
        "add_weights": {
            "SSBBW UltKir body": 0.40, "SSBBW2 body": 0.41, "SSBBW3 body": 0.78, "SSBBW_Muscled": 0.35,
            "Arms": 0.30, "BreastGravity2": 0.50, "Breasts": 0.30, "BubbleButt": -0.30,
            "CalfFBThicc_v2": 0.40, "ChubbyArms": 0.35, "ChubbyLegs": 0.50, "ForearmSize": 0.40, "Thighs": -0.30,
        },
        "target_sliders": {"SSBBW UltKir body", "SSBBW2 body", "SSBBW3 body", "SSBBW_Muscled"},
        "target_min_weight": 0.30,
    },
    {
        "name": "LowerBelly",
        "weights": {
            "BellyFrontDownFat_v2": 0.70, "BellySideDownFat_v2": 0.70, "HipForward": 0.70,
            "TummyTuck": 0.75, "ChubbyWaist": 0.60, "PregnancyBelly": 0.40, "Vore prey belly": 0.10,
            "Giant belly (coldsteelj)": 0.10, "SSBBW3 body": 0.20, "SSBBW2 body": 0.15,
            "ChubbyLegs": 1.00, "Hips": 0.75, "BigBelly": -0.35, "CrotchBack": -0.80,
        },
        "target_sliders": {"BellyFrontDownFat_v2", "BellySideDownFat_v2", "HipForward", "TummyTuck", "ChubbyWaist"},
    },
    {
        "name": "BVore",
        "weights": {"BVoreL": 1.0, "BVoreR": 1.0, "Breasts": 1.5, "BreastGravity2": 1.5},
        "target_sliders": {"BVoreL", "BVoreR"},
    },
    {
        "name": "HyperBVore",
        "base_preset": "HyperBody",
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
