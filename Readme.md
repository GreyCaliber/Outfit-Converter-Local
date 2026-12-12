# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Technical Reference

## Environment & Tests
- **Stack:** Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`), Windows + MO2.
- **Unit tests:** `py -3 -m unittest discover -s tests -v`
- **Golden byte-identity check:** `py -3 bench\Bench.py golden check`
- **Bench read-only scan (active build):** `py -3 bench\Bench.py scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`

---

## Repo Map & Script Summaries (No Need to Paste Helper Scripts Unless Editing Them)

### Core Solver & Config
- **`Config.py`** — Paths (`REF_BODY_OSP_PATH`, `MODS_DIR`, `MO2_EXE_PATH`), keyword filters (`IGNORE_SLIDER_KEYWORDS`, `UPGRADE_EXISTING_KEYWORDS`, `BODY_SHAPE_KEYWORDS`), tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=False`, `ENABLE_CLOSED_CHARM_FIX=True`, `KNOT_MAX_FORWARD=4.0`), and `STRESS_PRESETS`.
- **`Converter.py`** — Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel per-`SliderSet` scheduling (concurrent op-replay when `.osd` is backed or unbacked with disjoint blocks via `SPLIT_UNBACKED_OSD_CHAINS=True`), 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update.
  - CLI: `py -3 Converter.py [mods_or_osps...] [--no-stress] [--out DIR] [--only-osp SUBSTR] [--test-copy] [--profile] [--rerun] [--no-mo2] [--no-last-run] [--only-sliderset NAME]`
- **`MorphEngine.py`** — NIF/OSD I/O, `ReferenceSliderLibrary` (welded extremity rims, chest forward dir), `MorphConformEngine` (4-NN + barycentric surface-frame binding, single-slider conform with `base_signed` clearance cap, Pass A/B/C/D pushout, tubular coupling, harmonic cleavage strap bridge, midline X-clamp, rigid charms, stretch/spike limiters).

### Judge, Benchmarks & Reporting
- **`Metrics.py`** (`JUDGE_VERSION="1.2"`) — **Independent geometry judge** (pure `numpy`/`scipy` only; never imports `MorphEngine`, `Converter`, `Config`, or `pynifly`).
  - Core metrics: chunked (`4096`) signed-distance queries, rest-state oracle (`DEFAULT_EPS_REST=0.05`), confirmed vs suspect penetration, `DEFAULT_VISIBILITY_EPS=0.06` (used by `Bench.py`; `EPS=1e-3` preserved for unit tests), cross-region overhang separation (`DEFAULT_OVERHANG_DZ=8.0` -> `pen_overhang`), corner/rim + multi-edge spikes (`compute_spikes`), `smear`/`crush`, `body_poke`, `landmark_label` (`0.68` chest/waist cutoff).
- **`Bench.py`** — Isolated test-pack runner, zap-aware scorer (`BuildSelection.xml` + `.osp` defaults), preview builder, triage tool, and golden hash harness. Working state in `.dv_bench/`.
  - `run [--mode fast|full] [--zaps active|all|zapped] [--preview] [--enable-mo2] [--keep-converted]`
  - `scan [--target MOD_DIR] [--mode fast|full] [--zaps active|all|zapped]`
  - `compare [run_a] [run_b] [--json OUT]`
  - `accept [run_ref=latest] --human-confirm`
  - `add <osp_path...>` / `prune [--keep-runs N]`
  - `validate [--labels PATH] [--target MOD_DIR] [--zaps active|all|zapped] [--pick] [--count N] [--preset NAME] [--preset-xml XML] [--init-template] [--force] [--export-obj DIR]`
  - `golden <record|check|verify-determinism> [--osp PATH] [--sliderset NAME...] [--name default] [--human-confirm] [--allow-coarse-stretch]`
- **`Report.py`** — Pure stdlib + `Config`. SHA-256 fingerprints (`engine`, `config`+`STRESS_PRESETS`, `inputs`, `judge`), stable finding IDs, identical-mesh grouping, `<=60`-line summary & Compare v2 gates, `experiments.jsonl` logger.

### Standalone Maintenance, Diagnostics & Launchers (CLI Summary Only)
- **`Tools.py`** — Maintenance CLI (imports `Converter` lazily only for `reconvert`):
  - `clean-groups [folders...] [--dry-run]` — prunes deleted `SliderSet`s from `SliderGroups/*.xml`.
  - `reconvert [folders...] [--resume] [--no-stress] [--only-osp SUBSTR] [--profile]` — reconverts only kept `SliderSet`s fresh from original mod.
  - `deploy-followers [mods...] [--source DIR] [--scan-all] [--dry-run] [--no-backup]` — syncs built 3BA body/morph `.nif`/`.tri` into standalone follower mods.
  - `slidersets <.osp...>` — prints paste-ready `SliderSet` names for `.dv_bench/test_pack.json`.
- **`Debug.py`** — Read-only shape distortion ranker & single-outfit probes:
  - `shapes [mod_or_osp...] [--compare MOD] [--compare-nostress] [--raw] [--pose NAME] [--preset-xml XML] [--preset-name NAME] [--scale F] [--only-osp SUBSTR] [--top N] [--include-body] [--csv PATH] [--obj DIR]`
  - Probes: `py -3 tools\Debug.py <list|t3|shape|trace|visual|clamp> [sliderset_or_filter]`
- **`Common.py`** — Shared stdlib helpers (`clean_path_arg`, `parse_xml_safe`, `write_obj`, `save_last_run`/`load_last_run`, `get_mo2_modlist`).
- **`DV Tools.bat`** — Interactive Windows menu (`1`–`9`, `A`–`E`) wrapping `Converter.py`, `Tools.py`, `Debug.py`, `Bench.py`.
- **`AblatePack.bat`** — Runs `Normal`, `No-Stress`, `HyperBody-Only`, `No-Cleavage-Bridge` (or all 4) on `test_pack.json`, writing `.dv_bench/ablate_latest.txt`.
- **`.dv_last_run.json`** — Stores last `Converter.py` / `Tools.py reconvert` argv for `--rerun`.

---

## In-Game Preset Model (OBody + WinterWeight + PlusXL) — DO NOT "FIX" STACKING

- **Normal OBody Base Presets** (e.g., `(HXR) Wenchbody Bustier XL`, `Baphomet Body Plus`):
  Baseline body presets applied by OBody (`BustierXL` is already a very large preset).
- **WinterWeight (`WG`) Additive Presets** (e.g., `(HXR) WBB ASTM WGXXL1.2.xml`, `(HXR) WBB ASTM WGXXL PLUS XL.xml`):
  In-game, WinterWeight dynamically **adds** the WG preset **on top of** the active OBody base preset, scaling with weight gain (`stack_preset_xml` + `stack_scale` in `Config.py`).
  - Additive stacking (`base + scale * WG`) is real in-game behavior (`Breasts ~3.36`, `BreastsSmall ~-3.44` on `WinterOnBustier`, `Breasts ~2.36` on `PlusOnBaphomet`). **Do not remove `stack_preset_xml` or treat it as a double-stack bug.**
- **PlusXL (`WGXXL PLUS XL`) & Injected Sliders:**
  PlusXL uses separate WG/SSBBW sliders (from `REF_BODY_OSP_PATH` / `DevourmentSE - 3BAv2`) that do **not** exist in normal 3BA outfits out of the box. The pipeline must inject and conform them onto outfits so PlusXL scales cleanly.
- **Validation Preview Note (`Bench.py validate`):**
  `--preset-xml "(HXR) WBB ASTM WGXXL1.2.xml"` evaluates that XML standalone (`100%`), whereas `--preset WinterOnBustier` evaluates the stacked `BustierXL + 0.70 * WGXXL1.2` pose.

---

## Hard Ground Rules & Agent Protocol

1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` values must pass `py -3 bench\Bench.py golden check` byte-for-byte unless explicitly changing solver behavior (Gate G6).
2. **R2 (Single Engine Writer):** Edit `MorphEngine.py` / `Converter.py` only when a task explicitly targets solver behavior.
3. **R3 (Judge Isolation):** `Metrics.py` must never import `MorphEngine`, `Converter`, `Config`, or `pynifly`.
4. **R4 (Referee Principle):** "Improved" claims require a Compare v2 table showing no regressions on passing controls.
5. **R5 (Human Exclusivity):** Only the owner accepts baselines (`Bench.py accept --human-confirm`), edits the Hard List, or flips behavior flags.
6. **R6 (Read-Only Originals):** Never modify original mod folders; bench runs write strictly under `.dv_bench/runs/<run_id>/`.
7. **R7 (Critical Invariants):** Preserve all geometry invariants below.
8. **Agent Iteration Discipline:**
   - **Canary first:** Test solver ideas on targeted canary outfits (`Blades` + `Steel Pauldron` via `--only-sliderset`) before running the full test pack.
   - **One hypothesis per run:** Log hypothesis + result in `.dv_bench/experiments.jsonl`. Never mix judge (`Metrics.py`) and solver (`MorphEngine.py`) edits in the same step.
   - **No unverified masks:** Do not add coordinate/box special cases without attribution data showing the general mechanism is missing.

---

## Solver Data Flow & Critical Geometry Invariants

1. `prepare_bodyslide_workspace()` clones BodySlide into `[NoDelete] DV <Mod>` (reading pristine baselines from original `ShapeData`).
2. `ReferenceSliderLibrary` loads reference base mesh, welded extremity rims (wrists, ankles, neck), and `.osd` morph deltas.
3. `process_bodyslide_mod()` runs per-`SliderSet`:
   - **Single-slider pass:** 4-NN/barycentric binding with rim blending, `base_signed` clearance cap (`single_clearance = min(raw_single, base_cap)`), micro-noise gating (`disp_thresh = 0.10`), harmonic cleavage bridge, midline X-clamp, rigid charm protection, `STRETCH_LIMIT_RATIO` relaxation.
   - **Stress calibration:** 2-round stacked collision against `STRESS_PRESETS`, distributing residual pushout across active sliders (`w >= min_weight`), caching unchanged poses (`pose_ver`/`pose_seen`), then `FinalCheck`.

**Critical Invariants:**
- **Pass A normal-inversion guard:** Falls back to rest normals if skin folds invert morphed normals (`-Y`).
- **Cleavage `req_clear <= 0.08` (`|x| < 2.2`) & Pass D bilateral pinch:** Stops narrow V-cleavage ties from being pushed `+Z`; only pushes forward when left & right breasts enclose the point.
- **Harmonic cleavage strap & bow-knot system (`_get_cleav_knot_mask`, `_get_cleav_bridge_components`, `apply_cleavage_corridor_bridge`, `solve_cleavage_bridge`):** Harmonically bridges narrow horizontal chest straps across breasts, carries center bows/strings (`<=125v`, `|x|<=1.8`) forward (`KNOT_MAX_FORWARD`) attached to straps/anchors, and bridges lower-cup seams on cuirasses.
- **Midline X-clamp & Inward Slider Exemption (`_classify_ref_slider`):** Prevents front-chest strap verts (`|x| < 4.5`) from crossing `X=0` during outward expansion, while exempting inward/shrink sliders (`BreastsSmall*`, `BreastsTogether`), bridges, knots, ribbons, and crossing wraps from one-sided clamping.
- **Tucked Undergarment Principle (e.g. `Blades / B1`):** Undergarments designed to sit tucked inside glute/crease valleys under outerwear skirts/tassets (`Tas1`) must **not** be forcefully bridged or clamped outward to satisfy surface-clipping metrics; preserving their original tucked shape takes precedence over cosmetic cleft scores.
- **Cross-Region Overhang Handling:** Large-scale droop collisions (e.g., breasts drooping onto waist/skirts) are governed by `base_off_cap` in `MorphEngine._query_surface_penetration` (solver) and separated into `pen_overhang` via `overhang_dz=8.0` in `Metrics.py` (judge), preserving cloth separation without warping distant parts.
- **Extremity flood-fill & Rigid charm protection:** Propagates welded rim zones outward (`d0 > 1.2`) so extremities don't bind to torso/thighs; translates small/closed islands rigidly without shear.

---

## Active Test-Pack Status & Key Benchmark Numbers

- **Active Test Pack:** 50 active shapes (with zap-aware variant filtering enabled).
- **Current Permanent Preset Totals (`Normal` / `ablate_latest.txt`):**
  - **Shapes:** 50 (3 clean, 45 clipping, 2 distortion-only)
  - **Confirmed Penetration (`Conf`):** `2,344` (max depth `4.85`)
  - **Suspect Penetration (`Susp`):** `1,308`
  - **Spikes:** `443`
  - **Crush:** `499`
  - **MaxEdge Stretch:** `23.5`
- **Visual Validation Note (Human-Confirmed):**
  - `Queen Marika's Dress`: visually clean in-game; judge counts internal lining (`ClothInside`) and body-zap regions.
  - `Blades / B1`: left-hip needle spike eliminated by `base_signed` cap; tucked thong shape preserved.
- **Recent Solver Fix (1x Clearance Cap):**
  - Capped `single_clearance` by `base_signed` and raised 1x micro-noise gating to `0.10` in `MorphEngine.py`.
  - Result: completely collapsed the `Tas1` top-back rim fin (`v2146 dev: 3.67 -> 0.92`, `spk: 2 -> 0`) and `B1` front-strap crumple (`v1423 dev: 3.36 -> 1.16`).

---

## Known Solver Root Causes & Checkpoint for Next Agents

When resuming solver work, these are the verified physical causes behind remaining artifacts (do not guess or add broad directional fallbacks):

1. **Pass C coarse-triangle cutoff skips 40% of low-poly meshes (`_compute_pushout_vector` Pass C):**
   - **Code:** `non_chord = np.maximum(e01, np.maximum(e12, e20)) <= 3.0`
   - **Impact:** Sub-triangle face sag sampling explicitly drops all triangles with rest edge length `> 3.0u`.
   - **Affected Shapes:**
     - `Steel Pauldron / Breastplate (Bouncy)`: **381 of 944 triangles (40%)** have edges `> 3.0u` (up to `6.5u`), leaving bottom cup flaps unpushed and jagged/flipped (`dev = 6.96`, `77` spikes).
     - `Wench dress 4 / WenchChest`: **256 triangles** `> 3.0u` (up to `4.9u`), allowing breast flesh to balloon through coarse bodice polygons (`48` spikes, `91` conf).
     - `Wench dress 4 / WenchSkirtTrans`: **106 of 142 triangles (75%)** `> 3.0u` (up to `5.3u`), causing back/hip skin poke-through.
   - **Target Fix:** Raise or scale the coarse-triangle threshold (e.g., `<= 7.0u`) in Pass C with adaptive sub-sampling so low-poly armor/dresses are properly sampled.

2. **`_limit_pose_spikes` signed-distance deadband misses real spikes (`_limit_pose_spikes` deadband):**
   - **Code:** `out_pull = (sd_p > min_clear) & (sd_p > sd_nb + 0.50)` and `in_pull = (sd_p < -0.50) & (sd_nb > sd_p + 0.50)`
   - **Impact:** Any vertex whose signed distance to skin sits in `[-0.50, +0.55]` (or moves tangentially along the surface) computes `frac = 0.0`.
   - **Examples:**
     - `Breastplate (Bouncy) v535` sits buried at `sd_p = -0.42` (`sd_nb = +1.60`, `dev = 6.96`); because `-0.42 > -0.50`, it is inside the deadband and never pulled out.
     - `Blades / G1 v311` sits at `sd_p = 1.24` (`sd_nb = 2.46`, `dev = 4.24`); because `sd_p < sd_nb`, it is never pulled toward its neighbors.
   - **Target Fix:** Allow smoothing to pull vertices toward neighbor positions whenever `vert_dev` is high, relaxing the deadband restriction when `vert_dev >= 3.5`.

3. **Neck Gorget Lower Edge Split (`Blades / G1`):**
   - The collar ring is anchored to the stationary `NECK` extremity zone, while its lower chest flange binds to the chest. Under extreme breast expansion (`DoubleMelon x2.51`, `BreastsNewSH x2.80`), the lower edge pulls forward while the neck ring stays put, tearing open a large gap between collar and chest.
   - **Target Fix:** Apply harmonic bridge / anchor blending across the gorget collar so the neck-to-chest transition scales cohesively.

4. **Coarse strap stretching & inherited slider spikes (`Imperial Light / T1-strap`):**
   - `T1-strap v62` (`dev = 9.52`, `l1 = 29.4`, `wEdge = 23.5`): coarse strap vertices pulled outward by `BreastsNewSH` + `BreastsTogether`.
   - Linked to `ENABLE_COARSE_STRETCH_FIX = False` in `Config.py`, which restricts `limit_pose_stretch` to `4.5x / 7.5u` and targets only.

---

## Project Road Map & Milestones

- **Completed:**
  - `WP0`–`WP5`: Redesign Phases 1–3 (preset hierarchy, orthogonal calibration, harmonic strap bridge, rigid charm fixes).
  - `WP12`–`WP17`, `WP19`: Automation infrastructure, golden harness, batch conversion stability.
  - `WP20`: Judge Calibration (`Metrics.py` v1.2, zap-aware scoring, overhang separation).
  - `WP21`: Single-slider `base_signed` clearance cap and 1x micro-noise gating (eliminating `Tas1` top-back rim fin and `B1` front-strap crumple).
- **In Progress / Next Up:**
  - **Pass C Coarse Triangle Sampling:** Adapt `<= 3.0u` limit up to `7.0u` for low-poly meshes (`Breastplate (Bouncy)`, `WenchChest`, `WenchSkirtTrans`).
  - **Spike Limiter Deadband & Inherited Slider Smoothing:** Enable `_limit_pose_spikes` to resolve tangential spikes and deadband vertices on `Breastplate` and `T1-strap`.
  - **`WP6` Attribution:** Read-only per-vertex exclusion hook for persistent `waist_back` / `chest_back` clusters on `Cassandra`.
  - **Phase 4 Baseline Acceptance:** Run `Bench.py accept latest --human-confirm` and `Bench.py golden record --human-confirm` once coarse-triangle and spike-limiter fixes land.
- **Human Gates:**
  - `G1` Budget caps | `G2` Accept baseline | `G3` Hard List | `G4` WP10 default | `G5` Per-outfit overrides | `G6` Golden-hash changes | `G7` `ENABLE_COARSE_STRETCH_FIX` default | `G8` Preview refresh behavior | `G9` Visibility floor sign-off.