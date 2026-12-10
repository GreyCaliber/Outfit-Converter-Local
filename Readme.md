# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Technical Reference

## Environment & Tests
- **Stack:** Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`), Windows + MO2.
- **Unit tests:** `py -3 -m unittest discover -s tests -v`
- **Golden byte-identity check:** `py -3 Bench.py golden check`
- **Bench read-only scan (active build):** `py -3 Bench.py scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`

---

## Repo Map & Script Summaries (No Need to Paste Helper Scripts Unless Editing Them)

### Core Solver & Config
- **`Config.py`** — Paths (`REF_BODY_OSP_PATH`, `MODS_DIR`, `MO2_EXE_PATH`), keyword filters (`IGNORE_SLIDER_KEYWORDS`, `UPGRADE_EXISTING_KEYWORDS`, `BODY_SHAPE_KEYWORDS`), tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=False`, `ENABLE_CLOSED_CHARM_FIX=True`, `KNOT_MAX_FORWARD=4.0`), and `STRESS_PRESETS`.
- **`Converter.py`** — Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel per-`SliderSet` scheduling (concurrent op-replay when `.osd` is backed or unbacked with disjoint blocks via `SPLIT_UNBACKED_OSD_CHAINS=True`), 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update.
  - CLI: `py -3 Converter.py [mods_or_osps...] [--no-stress] [--out DIR] [--only-osp SUBSTR] [--test-copy] [--profile] [--rerun] [--no-mo2] [--no-last-run] [--only-sliderset NAME]`
- **`MorphEngine.py`** — NIF/OSD I/O, `ReferenceSliderLibrary` (welded extremity rims, chest forward dir), `MorphConformEngine` (4-NN + barycentric surface-frame binding, single-slider conform, Pass A/B/C/D pushout, tubular coupling, harmonic cleavage strap bridge, midline X-clamp, rigid charms, stretch/spike limiters).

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
  - Probes: `py -3 Debug.py <list|t3|shape|trace|visual|clamp> [sliderset_or_filter]`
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

1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` values must pass `py -3 Bench.py golden check` byte-for-byte unless explicitly changing solver behavior (Gate G6).
2. **R2 (Single Engine Writer):** Edit `MorphEngine.py` / `Converter.py` only when a task explicitly targets solver behavior.
3. **R3 (Judge Isolation):** `Metrics.py` must never import `MorphEngine`, `Converter`, `Config`, or `pynifly`.
4. **R4 (Referee Principle):** "Improved" claims require a Compare v2 table showing no regressions on passing controls.
5. **R5 (Human Exclusivity):** Only the owner accepts baselines (`Bench.py accept --human-confirm`), edits the Hard List, or flips behavior flags.
6. **R6 (Read-Only Originals):** Never modify original mod folders; bench runs write strictly under `.dv_bench/runs/<run_id>/`.
7. **R7 (Critical Invariants):** Preserve all geometry invariants below.
8. **Agent Iteration Discipline:**
   - **Canary first:** Test solver ideas on 1–2 targeted `--only-sliderset` cases before running the full test pack.
   - **One hypothesis per run:** Log hypothesis + result in `.dv_bench/experiments.jsonl`. Never mix judge (`Metrics.py`) and solver (`MorphEngine.py`) edits in the same step.
   - **No unverified masks:** Do not add new topological/box special cases in `MorphEngine.py` without attribution data showing the general mechanism is missing.

---

## Solver Data Flow & Critical Geometry Invariants

1. `prepare_bodyslide_workspace()` clones BodySlide into `[NoDelete] DV <Mod>` (reading pristine baselines from original `ShapeData`).
2. `ReferenceSliderLibrary` loads reference base mesh, welded extremity rims (wrists, ankles, neck), and `.osd` morph deltas.
3. `process_bodyslide_mod()` runs per-`SliderSet`:
   - **Single-slider pass:** 4-NN/barycentric binding with rim blending, harmonic cleavage bridge, midline X-clamp, rigid charm protection, `STRETCH_LIMIT_RATIO` relaxation.
   - **Stress calibration:** 2-round stacked collision against `STRESS_PRESETS`, distributing residual pushout across active sliders (`w >= min_weight`), caching unchanged poses (`pose_ver`/`pose_seen`), then `FinalCheck`.

**Critical Invariants:**
- **Pass A normal-inversion guard:** Falls back to rest normals if skin folds invert morphed normals (`-Y`).
- **Cleavage `req_clear <= 0.08` (`|x| < 2.2`) & Pass D bilateral pinch:** Stops narrow V-cleavage ties from being pushed `+Z`; only pushes forward when left & right breasts enclose the point.
- **Harmonic cleavage strap & bow-knot system (`_get_cleav_knot_mask`, `_get_cleav_bridge_components`, `apply_cleavage_corridor_bridge`, `solve_cleavage_bridge`):** Harmonically bridges narrow horizontal chest straps across breasts, carries center bows/strings (`<=125v`, `|x|<=1.8`) forward (`KNOT_MAX_FORWARD`) attached to straps/anchors, and bridges lower-cup seams on cuirasses.
- **Midline X-clamp & Inward Slider Exemption (`_classify_ref_slider`):** Prevents front-chest strap verts (`|x| < 4.5`) from crossing `X=0` during outward expansion, while exempting inward/shrink sliders (`BreastsSmall*`, `BreastsTogether`), bridges, knots, ribbons, and crossing wraps from one-sided clamping.
- **Extremity flood-fill & Rigid charm protection:** Propagates welded rim zones outward (`d0 > 1.2`) so extremities don't bind to torso/thighs; translates small/closed islands rigidly without shear.

---

## Judge (`Metrics.py` v1.2), Zap Awareness (`Bench.py`) & Compare v2

- **Zap-Aware Scoring (`--zaps active|all|zapped`, default `active`):**
  - Reads winning MO2 `CalienteTools\BodySlide\BuildSelection.xml` (`[NoDelete] zRacemenuPresetsSettings`), falling back to `.osp` zap defaults (`small/big >= 50`).
  - **Body zaps** (e.g. hidden `Nipple Clipping` on `3BA` in Queen Marika's Dress): computes surviving body coverage across active body shapes in the NIF and excludes triangles with deleted body vertices from `body_surf`.
  - **Outfit zaps:** under `active`, skips fully zapped-off TAWOBA variants (`>= 98%` verts zapped, reducing `220` test-pack shapes to `50` active shapes) and compacts partially zapped shapes (`Bottom - Zap Crotch`, `Tasset 1 - Zap Back`) to surviving vertices/triangles.
  - Fingerprint encodes zap mode (`fast:active` vs `fast`) so Compare v2 never silently mixes modes.
- **Visibility Floor & Rest Oracle:**
  - `Bench.py` scores with `DEFAULT_VISIBILITY_EPS = 0.06` (`~0.8 mm`) and `DEFAULT_EPS_REST = 0.05` (keeping `EPS = 1e-3` in `Metrics.py` for unit tests).
  - **Confirmed vs Suspect:** Confirmed if nearby candidate body triangles agree on sign; suspect if competing normals disagree (armpits, notches, cleavage).
- **Cross-Region Overhang Separation (`exclude_overhang=True`, `overhang_dz=8.0`):**
  - Compares rest-pose Z of the hit body triangle vs the cloth vertex's rest body Z. Large cross-part overlaps (e.g. `WGXXL1.2` breasts drooping onto waist tassets `Tas1` / `Tas 1 main`) are tracked in `pen_overhang` rather than inflating `pen_confirmed`/`pen_tris`.
- **Spikes (`compute_spikes`):**
  - Vertex `i` is a spike iff neighbor displacement deviation `>= 3.0` with `>= 2` edges (`l1 > 4.0` and `ratio > 3.0`), **OR** corner/rim spike (`vert_dev >= 2.5`, `ratio >= 6.0`, `l1 >= 2.5`, catching single-corner back-rim spikes on `Tas1` / `B1`).
- **Triage (`Bench.py validate --pick`):**
  - Groups picked shapes alphabetically by `(SliderSet, Shape)` for Outfit Studio, rates `Clip` (`clean`/`minor`/`clipping`) and `Distort` (`clean`/`minor`/`spiky`) separately, and reports `ClipAgree` / `DistortAgree`.
- **Compare v2 Gates (`Report.py`):**
  - Permanent presets regress if `Δconf >= max(3, 5%)`, `Δtris >= max(3, 5%)`, `Δpen_max >= 0.25`, `Δcrush >= max(2, 10%)`, any new spike, or missing baseline shape (`MISS`). Smaller shifts = `DRIFT`.
  - Temporary presets (`DevourmentBelly`, `BVore`) use caps (`BVore: 5.0 / 13%`, `DevourmentBelly: 20.0 / 29%`) + ratchet (`> max(3, 10%)` or `> 0.5` depth) and zero new spikes.

---

## Current Project Status, Canaries & Next Solver Targets

- **Completed:** `WP0`–`WP5`, `WP12`–`WP17`, `WP19`, Solver Redesign Phases 1–3, and **`WP20` Judge Calibration** (`ClipAgree: 8/12`, `DistortAgree: 7/12` on `50` active test-pack shapes; remaining mismatches are understood edge cases like `ClothInside` inner lining and `B1` back thong crease).
- **Known Solver Root Causes (Paused Here — Ready When Resuming Solver Work):**
  1. **`a_mat` cancellation / `1/w` spike bug (`MorphEngine.calibrate_stacked_stress_pose`):** When only one slider has tiny non-zero `a_mat > 0` at a vertex (`denom > 1e-4`), `a` cancels out of `(w * a) / (a * w^2) = 1 / w`, dumping 100% of `residual_push / w` into one slider while its neighbor hits another slider or `needs_fb` -> creates cross-pose rim spikes (`T4`, `Tas1`, `B1`, `T1-strap`, `Breastplate (Bouncy)`). Needs ridge regularization / cosine alignment threshold + joint/non-clobbering multi-pose solve.
  2. **Dominant remaining clip cluster (`waist_back` / `chest_back` on `PlusOnBaphomet` & `WinterOnBustier`):** Appears across almost all top active offenders (`B1`, `T4`, `Cassandra`, `Imperial Skirts`, `Nordic Carved Tas 2/B2`, `Nord Plate T11/B1`, `Wench dress 4`). Needs `WP6` attribution check (why `MorphEngine` blocked or skipped those back vertices, e.g., `v_min_bdot` / `dots_armor` / `skip_negative_small` / shared-slider clobbering).
  3. **Spike limiter vs judge threshold mismatch:** With `ENABLE_COARSE_STRETCH_FIX=False`, `limit_pose_stretch` only triggers at `7.5u / 4.5x`, and `_limit_pose_spikes` only pulls back outside `[-0.50, +0.55]`.
- **Canaries:**
  - Deep clip / spike: `Steel Pauldron / Breastplate (Bouncy)` (`3.00d`, `48` spk), `Wench dress 4 / WenchChest`
  - Broad back/thong clip + spike: `Blades / B1` (`waist_back` `2.45d`, `10` spk), `Blades / T4` (`89` spk)
  - Coarse strap: `Imperial Light / T1-strap` (`4.49d`, `26` spk, `22.5` wEdge)
  - Overhang-cleared controls: `Blades / Tas1` (overhang cleared, `10` back-rim spk), `Nord Plate / Tas 1 main` (clean)
- **Remaining WPs:**
  - **Phase 4 (after solver back/spike fixes):** Refresh `[NoDelete] DV Bench Preview`, `Bench.py accept --human-confirm`, `Bench.py golden record --human-confirm`.
  - **`WP18`:** Investigate `ENABLE_COARSE_STRETCH_FIX` curve regressions & low-poly strap shelves.
  - **`WP6`:** Read-only per-vertex exclusion attribution hook in `MorphConformEngine`.
  - **`WP7`–`WP11`:** Forced-fix trial, `Sweep.py`, per-outfit overrides, optional convergence loop (`G4`), synthetic sphere/shell test harness.
- **Human Gates:** `G1` Budget caps | `G2` Accept baseline | `G3` Hard List | `G4` WP10 default | `G5` Per-outfit overrides | `G6` Golden-hash-changing code | `G7` `ENABLE_COARSE_STRETCH_FIX` default (`False`) | `G8` Preview refresh behavior (`--preview`) | `G9` Post-WP20 visibility floor sign-off (`0.06` / `overhang_dz=8.0`).