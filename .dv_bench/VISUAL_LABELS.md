
# Visual Labels Guide (`Bench.py validate` / WP20)

`.dv_bench/visual_labels.json` records what **you** actually see in BodySlide so we can check whether `Metrics.py` (the geometry judge) agrees with your eyes before tuning thresholds or marking outfits as hard cases.

---

## Quick Start

1. **Create the starter file** (only needed once):
   ```bat
   py -3 Bench.py validate --init-template

(Pass --force if you ever want to overwrite an existing file with a fresh
template.)

2.  Inspect the outfits in BodySlide:

      - Run py -3 Bench.py run --preview first if [NoDelete] DV Bench Preview
        isn't up to date.
      - In BodySlide, filter by group DV Bench Preview and pick the preset you
        want to check.

3.  Fill in .dv_bench/visual_labels.json:

      - Set "label" to "clean", "minor", or "clipping" for each shape you
        checked.
      - Leave "label": "" on any shape you want validate to skip.

4.  Run validation:

    py -3 Bench.py validate

    To also export posed cloth + body .obj files for visual side-by-side
    inspection in Outfit Studio / Blender:

    py -3 Bench.py validate --export-obj .dv_bench\val_objs

JSON Fields

Top-level

| Key                | Default       | Meaning                                                                     |
| ------------------ | ------------- | --------------------------------------------------------------------------- |
| `"default_preset"` | `"HyperBody"` | Preset used when an item omits `"preset"`, `"preset_xml"`, and `"weights"`. |
| `"default_scale"`  | `1.0`         | Multiplier used when an item omits `"scale"` (`1.0` = 100%).                |
| `"items"`          | `[...]`       | List of shape observations.                                                 |

Per-item in "items"

| Key                 | Required | Meaning                                                                                                                   |
| ------------------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
| `"sliderset"`       | Yes      | BodySlide SliderSet name (substring fallback supported if exact match isn't found).                                       |
| `"shape"`           | No       | Shape name from Outfit Studio / `<Shape>` tag.                                                                            |
| `"label"`           | Yes\*    | Your visual verdict: `"clean"`, `"minor"`, or `"clipping"` (*blank `""` = skip item*).                                    |
| `"preset"`          | No       | Name from `Config.STRESS_PRESETS` (see list below).                                                                       |
| `"preset_xml"`      | No       | Any BodySlide preset `.xml` filename or full path (overrides `"preset"`).                                                 |
| `"preset_xml_name"` | No       | Specific `<Preset name="...">` inside `"preset_xml"` (defaults to first preset in XML).                                   |
| `"size"`            | No       | `"big"` (default) or `"small"` when reading `"preset_xml"`.                                                               |
| `"weights"`         | No       | Manual `{ "SliderName": weight }` overrides (`1.0` = 100%). Applied on top of `"preset"` / `"preset_xml"`, or standalone. |
| `"scale"`           | No       | Multiplier for all weights on this item (e.g. `0.75` = 75%).                                                              |

Built-in Config.STRESS_PRESETS names

  - "HyperBody" — (HXR) WBB ASTM WGXXL1.2.xml
  - "WGPlusXL" — (HXR) WBB ASTM WGXXL PLUS XL.xml
  - "HyperPlus" — HyperBody + extra SSBBW UltKir / SSBBW2 / SSBBW3
  - "PlusSize" — SSBBW UltKir / SSBBW2 / SSBBW3 / SSBBW_Muscled
  - "WinterOnBustierXL" — HyperBody + (HXR) Wenchbody Bustier XL.xml
  - "LowerBelly", "DevourmentBelly", "BVore", "HyperBVore"

Example Entries

1. Same shape checked on two different presets (looks good in ASTM WGXXL, clips
in HyperPlus):

{"sliderset": "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA", "shape": "QueenMarika_Dress", "label": "clean",    "preset": "HyperBody"},
{"sliderset": "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA", "shape": "QueenMarika_Dress", "label": "clipping", "preset": "HyperPlus"}

2. Using any BodySlide preset XML directly (at 75% weight):

{"sliderset": "BWY 3BA - clothes merchantclothes torsof", "shape": "merchantdress_0", "label": "clipping", "preset_xml": "(HXR) Wenchbody Bustier XL.xml", "scale": 0.75}

3. Manual slider overrides:

{"sliderset": "Bikini Replacer - Blades Armor (3BA)", "shape": "B2 Front", "label": "minor", "preset": "HyperBody", "weights": {"Breasts": 1.2}}

Reading the Output

Bench.py validate compares your "label" against the judge's provisional verdict
at the exact viewing weights (clean = 0 clips, minor = <= 1% contact or maxD
<= 0.25, else clipping), and prints:

  - RestIn: Vertices already inside the body at rest (excluded by the rest
    oracle).
  - (a)75%=.../50%=...: Clips remaining when your viewing preset is scaled
    to 75% / 50% (checks if the disagreement is a weight/preset strength
    difference).
  - (b)xf=True/False: Whether a NIF shape transform was applied (use
    --export-obj to compare exported .obj meshes against BodySlide at the same
    weights).
  - (c)<=0.25:X/Y: How many confirmed clips are shallow (<= 0.25 units deep,
    e.g. skin-tight collars or invisible contact).
  - cl=...: Top violation clusters and their max depths.
  - latest=...: Worst permanent preset score from .dv_bench/runs/latest.json for
    comparison.

Full per-factor scores and depth histograms are saved to
.dv_bench/runs/validate_<run_id>/validation.json.

Optional Target Override

By default, validate loads outfits from [NoDelete] DV Bench Preview (if present)
or from converted mod folders matching test_pack.json. To inspect a specific
converted mod folder instead:

py -3 Bench.py validate --target "D:\Modlists\JOJ\mods\[NoDelete] DV TAWOBA Replacer (3BA)"

