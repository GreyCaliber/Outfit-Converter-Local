# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Technical Reference

**Starting a new AI session?** Read [AGENT_HANDOFF.md](AGENT_HANDOFF.md) first. H9b remains in production (`main`). WS4 is closed with deferred issues, and WS5 continues on `solver` *(prior notes also cite `ws5/solver-v2-prototype`)*. **P18j** proved Gorget clears 27/27 native shadow poses (PlusOn visually fixed); **P19a–P19g** confirmed H9b’s per-vertex `a_mat` routing drives stress folds/stretch across all 4 cached shapes, and **`P19h` (`region_w`)** is queued next. See [remaining stages](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md#remaining-ws5-stages) and [WS5 history](docs/WS5_EXPERIMENT_HISTORY.md).

## 1. Environment & Commands
- **Stack:** Windows, MO2, Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`).
- Run commands from the repository root. See the [user command guide](User%20Doc/Usage.txt).
- **Unit tests:** `py -3 -m unittest discover -s tests -v`
- **Golden byte-identity check:** `py -3 bench\Bench.py golden check`
- **Bench run (fast):** `py -3 bench\Bench.py run --mode fast --zaps active` *(add `--preview` to refresh `[NoDelete] DV Bench Preview`)*
- **Bench weight sweep:** `py -3 bench\Bench.py sweep [--bases BustierXL,PlusOnBaphomet,WG1.2Only,PlusXLOnly] [--steps 0.1] [--target DIR] [--convert]`
- **Bench compare:** `py -3 bench\Bench.py compare [run_a] [run_b]` *(accepted baseline: `latest` or `baselines/fast.json`; legacy comparator: `baselines/fast_v12_legacy.json`)*
- **WS4 canary sweep:** `py -3 tools\ws4_canary.py --tag <tag> --hypothesis "<text>"`
- **Generate local rolling status:** `py -3 tools\update_docs.py`
- **Bench read-only scan:** `py -3 bench\Bench.py scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`
- **Canary convert:** `py -3 Converter.py <mod_or_osp> --only-sliderset <name> --no-mo2 --no-last-run --out <dir>`
- **Distortion probe:** `py -3 tools\Debug.py shapes <mod_dir> --pose BustierXL --top 10`
- **WS5 cached check (fast, ~30–55s):** `py -3 tools\ws5_cached.py <probe_run_id> --verify-zaps --trials control`
- **Console output norm:** Write verbose diagnostics to files (`probe.json`, `screening.json`, `conversion.log`); keep console output to a compact table or short summary block.

---

## 2. Repository map

| Area | Source |
| ---| ---|
| Conversion and MO2 staging | `Converter.py`, `Config.py`, `DV Tools.bat` |
| NIF/OSD geometry, binding, and deformation | `MorphEngine.py`, `io_scene_nifly/` |
| Independent judge and bench commands | `bench/Metrics.py`, `bench/Bench.py`, `bench/Report.py` |
| Bench inputs and evidence | `.dv_bench/test_pack.json`, visual labels, baselines, golden hashes, and experiment ledger |
| Maintenance and diagnostics | `tools/Tools.py`, `tools/Debug.py`, `tools/ceiling.py`, `tools/ws4_canary.py` |
| WS5 shadow experiments | `SolverV2.py`, `tools/ws5_probe.py`, and the [WS5 history](docs/WS5_EXPERIMENT_HISTORY.md) |

The test pack defines scoring for bench runs and scans. Visual validation uses the visibility tolerance in `bench/Metrics.py`. See G9 before comparing these results. Bench `fast` and `full` scaling applies to the combined pose. The `sweep` command uses the additive model below.

Use a script's `--help` for its flags. Current config values, judge thresholds, and test coverage live in their source files.

---

## 3. In-Game Preset Model & Priority Tiers (DO NOT "FIX" STACKING)

- **Normal OBody Base Presets** (`(Hxr) Wenchbody Bustier XL`, `Baphomet Body Plus`): Baseline presets applied by OBody (`BustierXL` is already very large).
- **WinterWeight (`WG`) Additive Presets** (`(HXR) WBB ASTM WGXXL1.2.xml`, `(HXR) WBB ASTM WGXXL PLUS XL.xml`): In-game, WW **adds** `scale * WG` **on top of** the active OBody base (`stack_preset_xml` + `stack_scale`). `Converter.resolve_stress_poses` merges `base + stack_scale * WW` into a single dict:
  - `WinterOnBustier` (`BustierXL + t * WGXXL1.2`, calibrated at **`t = 0.70`**): `Breasts` `1.53 -> 3.357` (`t=1.0: 4.14`), `BreastsSmall` `-1.20 -> -3.44` (`t=1.0: -4.40`), `BreastsNewSH` `1.30 -> 2.805` (`t=1.0: 3.45`), `BreastCenter` `1.00 -> 1.728` (`t=1.0: 2.04`).
  - `PlusOnBaphomet` (`Baphomet Body Plus + t * WGXXL PLUS XL`, calibrated at **`t = 0.75`**): `Breasts` `1.50 -> 2.3625` (`t=1.0: 2.65`), `BreastsSmall` `-0.50 -> -1.625` (`t=1.0: -2.00`), `BreastsNewSH` `0.50 -> 1.25` (`t=1.0: 1.50`), `BreastCenter` `0.00 -> 0.75` (`t=1.0: 1.00`).
- **Preserve `stack_preset_xml` and the full signed slider weights, including values above 1.0.** These combined weights reproduce real in-game behavior. WS5 is investigating extra displacement from converter corrections under those loads. For other gameplay setups, see the [preset compatibility note](User%20Doc/Usage.txt).
- **PlusXL Injected Sliders:** PlusXL uses WG/SSBBW sliders from `REF_BODY_OSP_PATH` (`DevourmentSE - 3BAv2`) missing from stock 3BA outfits; the converter must inject and conform them cleanly.
- **Validation Preview Note (`Bench.py validate`):** `--preset-xml "(HXR) WBB ASTM WGXXL1.2.xml"` previews that XML standalone (`100%`), whereas `--preset WinterOnBustier` evaluates the stacked `BustierXL + 0.70 * WGXXL1.2` pose.

| Tier | In-Game Scenario | Calibration / Gate Rule |
|---|---|---|
| **Tier 1 (Primary)** | `BustierXL` + `WGXXL1.2` (`WinterOnBustier`) | Must look clean, no spikes/kinks; gated across `0%`–`100%` WW sweep (`WS2`). |
| **Tier 2 (Secondary)** | `Baphomet Body Plus` + `WGXXL PLUS XL` (`PlusOnBaphomet`) | Must look fine; gated across `0%`–`100%` WW sweep (`WS2`). |
| **Tier 3 (Temporary)** | `DevourmentBelly`, `BVore` | Passable; edits strictly isolated to each pose's `target_sliders`, never regress Tiers 1–2. |

---

## 4. Hard Ground Rules & Agent Discipline (`R1`–`R7`)

1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` values must pass `py -3 bench\Bench.py golden check` byte-for-byte unless explicitly changing solver behavior (Gate G6).
2. **R2 (Single Engine Writer):** Edit `MorphEngine.py` / `Converter.py` only when a workstream explicitly targets solver behavior (`WS4`, `WS5`).
3. **R3 (Judge Isolation):** `Metrics.py` imports only `numpy`, `scipy`, and stdlib—never `MorphEngine`, `Converter`, `Config`, or `pynifly`.
4. **R4 (Referee Principle):** "Improved" claims require a Compare v2 table showing no regressions on passing controls.
5. **R5 (Human Exclusivity):** Only the owner runs `Bench.py accept --human-confirm`, `Bench.py golden record --human-confirm`, edits the Hard List, or flips behavior flags.
6. **R6 (Read-Only Originals):** Never modify original mod folders; bench runs write strictly under `.dv_bench\runs\<run_id>\`.
7. **R7 (Critical Invariants):** Preserve all geometry invariants in Section 5.
8. **Iteration Discipline:** One hypothesis per run; log every run to `.dv_bench\experiments.jsonl` (`Report.append_experiment`); never mix judge (`Metrics.py`) and solver (`MorphEngine.py`) edits in the same step; canary first (`Blades` + `Steel Pauldron` via `--only-sliderset`); no coordinate/box special cases without attribution data; routine commands must not dump OBJs by default.

**Human Gates:** `G1` Budget caps | `G2` Accept baseline | `G3` Hard List | `G4` WP10 default | `G5` Per-outfit overrides | `G6` Golden-hash changes | `G7` `ENABLE_COARSE_STRETCH_FIX` default | `G8` Preview refresh | `G9` Visibility floor sign-off.

---

## 5. Solver Data Flow & Critical Geometry Invariants

1. `prepare_bodyslide_workspace()` clones BodySlide into `[NoDelete] DV <Mod>` (reading pristine baselines from original `ShapeData`).
2. `ReferenceSliderLibrary` loads reference base mesh, welded extremity rims (wrists, ankles, neck), and `.osd` morph deltas.
3. `process_bodyslide_mod()` runs per-`SliderSet`:
   - **Single-slider pass:** 4-NN/barycentric binding with rim blending, `base_signed` clearance cap (`single_clearance = min(raw_single, base_cap)`), micro-noise gating (`disp_thresh = 0.10`), harmonic cleavage bridge, midline X-clamp, rigid charm protection, `STRETCH_LIMIT_RATIO` relaxation.
   - **Stress calibration:** 2-round stacked collision against `STRESS_PRESETS`, distributing residual pushout across active `target_sliders` (`w >= min_weight`), caching unchanged poses (`pose_ver`/`pose_seen`), running `limit_pose_stretch` (with re-calibration if modified), then `FinalCheck`.

**Critical Invariants (`R7`):**
- **Pass A normal-inversion guard:** Falls back to rest normals if skin folds invert morphed normals (`-Y`).
- **Cleavage `req_clear <= 0.08` (`|x| < 2.2`) & Pass D bilateral pinch:** Stops narrow V-cleavage ties from being pushed `+Z`; only pushes forward when left & right breasts enclose the point.
- **Harmonic cleavage strap & bow-knot system (`_get_cleav_knot_mask`, `_get_cleav_bridge_components`, `apply_cleavage_corridor_bridge`, `solve_cleavage_bridge`):** Harmonically bridges narrow horizontal chest straps, translates center bows/strings (`<=125v`, `|x|<=1.8`) rigidly (`KNOT_MAX_FORWARD`), bridges lower-cup seams on cuirasses, and preserves forward stress pushout (`preserve_push=True` across all cases including `cup_bridge` & `cord_m`).
- **Midline X-clamp & Inward Slider Exemption (`_classify_ref_slider`):** Prevents front-chest verts (`|x| < 4.5`) from crossing `X=0` during outward expansion, while exempting inward/shrink sliders (`BreastsSmall*`, `BreastsTogether`), bridges, knots, ribbons, and crossing wraps.
- **Tucked Undergarment Principle (`Blades / B1`):** Undergarments tucked inside glute/crease valleys under outerwear skirts/tassets (`Tas1`) must **not** be forcefully bridged or pushed outward across the cleft.
- **Cross-Region Overhang Separation:** Droop collisions (breasts over waist/skirts) are bounded by `base_off_cap` in `_query_surface_penetration` (solver) and separated into `pen_overhang` via `overhang_dz=8.0` in `Metrics.py` (judge).
- **Extremity flood-fill & Rigid charms:** Propagates welded rim zones outward (`d0 > 1.2`) so extremities don't bind to torso/thighs; translates small/closed islands rigidly without shear.

---

## 6. Solver status

**H9b remains in production.** WS5 runs in shadow mode on branch `solver` with verified replay caches (`tools/ws5_replay_cache.py`, `tools/ws5_cached.py`) for Gorget, Blades T4, Steel Breastplate, and Cloak-main. **P18j** proved a shared linear slider solution exists on Gorget (27/27 fresh native shadow pass, PlusOn clipping visually fixed), while Winter still showed inherited stress-stage vertical stretch. **P19a–P19g** (`tools/ws5_stress_redistribution.py`) proved H9b’s per-vertex `a_mat` routing drives stress distortion across all 4 shapes (`uniform_w` cut `fold_tris` `-844` to `-1,109`, `pen_tris` `-634` to `-637`, and `stretch_edges` `-215` to `-556`; `P19b` `smooth_a8` barely moved anything). Next is **`P19h` (`region_w`)** to keep `uniform_w` within H9b’s anatomical slider groups (addressing Steel’s `Tier3:BVore` `pen_max` and Gorget’s `PlusOnBaphomet@1` stretch leak), followed by Outfit Studio visual preview, Steel/Cloak checks, pipeline consolidation, and cross-outfit validation. See [AGENT_HANDOFF.md](AGENT_HANDOFF.md), the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md), and [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md).
