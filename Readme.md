# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Technical Reference

**Starting a new AI session?** Read [AGENT_HANDOFF.md](AGENT_HANDOFF.md) first. WS4 is closed with deferred issues; WS5 is experimental on `ws5/solver-v2-prototype`. See the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) and [WS5 history](docs/WS5_EXPERIMENT_HISTORY.md).

## 1. Environment & Commands
- **Stack:** Windows, MO2, Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`).
- **Base Dir:** `D:\Modlists\Tools\Outfit Converter`
- **Unit tests:** `py -3 -m unittest discover -s tests -v`
- **Golden byte-identity check:** `py -3 bench\Bench.py golden check`
- **Bench run (fast):** `py -3 bench\Bench.py run --mode fast --zaps active` *(add `--preview` to refresh `[NoDelete] DV Bench Preview`)*
- **Bench weight sweep:** `py -3 bench\Bench.py sweep [--bases BustierXL,PlusOnBaphomet,WG1.2Only,PlusXLOnly] [--steps 0.1] [--target DIR] [--convert]`
- **Bench compare:** `py -3 bench\Bench.py compare [run_a] [run_b]` *(accepted baseline: `latest` or `baselines/fast.json`; legacy comparator: `baselines/fast_v12_legacy.json`)*
- **WS4 canary sweep:** `py -3 tools\ws4_canary.py --tag <tag> --hypothesis "<text>"`
- **Refresh rolling status:** `py -3 tools\update_docs.py`
- **Bench read-only scan:** `py -3 bench\Bench.py scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`
- **Canary convert:** `py -3 Converter.py <mod_or_osp> --only-sliderset <name> --no-mo2 --no-last-run --out <dir>`
- **Distortion probe:** `py -3 tools\Debug.py shapes <mod_dir> --pose BustierXL --top 10`

---

## 2. Repo Map & Script Summaries

### Core Solver & Config
- **`Config.py`** — Paths (`REF_BODY_OSP_PATH`, `MODS_DIR`, `MO2_EXE_PATH`), keyword filters (`IGNORE_SLIDER_KEYWORDS`, `UPGRADE_EXISTING_KEYWORDS`, `BODY_SHAPE_KEYWORDS`), tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=False`, `ENABLE_CLOSED_CHARM_FIX=True`, `KNOT_MAX_FORWARD=4.0`, `DEBUG_SPIKE_DIAG=True`, `SPLIT_UNBACKED_OSD_CHAINS=True`), and `STRESS_PRESETS`.
- **`Converter.py`** — Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel per-`SliderSet` op-replay, 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update.
  - CLI: `py -3 Converter.py [mods_or_osps...] [--no-stress] [--out DIR] [--only-osp SUBSTR] [--test-copy] [--profile] [--rerun] [--no-mo2] [--no-last-run] [--only-sliderset NAME]`
- **`MorphEngine.py`** — NIF/OSD I/O, `ReferenceSliderLibrary` (welded extremity rims, chest forward dir), `MorphConformEngine` (4-NN + barycentric surface-frame binding, single-slider conform with `base_signed` clearance cap, Pass A/B/C/D pushout, tubular coupling, harmonic cleavage strap bridge, midline X-clamp, rigid charms, stretch & spike limiters).

- **`SolverV2.py`** — Isolated joint per-slider/per-vertex constrained projection prototype. Not an adopted production solver.

### Judge, Benchmarks & Reporting (`bench/`)
- **`bench/Metrics.py`** (`JUDGE_VERSION="1.4"`) — **Independent geometry judge** (pure `numpy`/`scipy`; never imports `MorphEngine`, `Converter`, `Config`, or `pynifly`). Computes chunked (`4096`) signed-distance queries, rest-state oracle (`DEFAULT_EPS_REST=0.05` + `outer_cloth_verts` inward-lining exclusion when `>= 75%` inward-facing and `< 1.0u` from outer cloth), confirmed/suspect penetration, `DEFAULT_VISIBILITY_EPS=0.06`, cross-region overhang (`DEFAULT_OVERHANG_DZ=8.0` -> `pen_overhang`), adaptive barycentric face sampling (`<= 1.5u`), folds (`compute_folds`, `min_dev=0.75`), spikes (`compute_spikes`: `dev >= 3.0` + `>= 2` edges `> 4.0u & > 3.0x`, or corner `dev >= 2.5` + `>= 2.5u & >= 6.0x`), `smear` (`aniso > 4.0`), `crush` (`s_min < 0.2`), `body_poke` (`_body_poke_mask`: `interior > 0.02`, `bn_dot > 0.25`, `sd > eps`, `dists < 2.5`), and `landmark_label` (`0.68` chest/waist cutoff).
- **`bench/Bench.py`** — Isolated test-pack runner (`.dv_bench\test_pack.json`), zap-aware scorer (`BuildSelection.xml` + `.osp` defaults), continuous WW `sweep` (`t = 0.0..1.0`), preview builder, `validate`, and `golden` hash harness.
  - `MODE_FACTORS`: `fast=(1.0,)`, `full=(0.25, 0.50, 0.75, 1.0)` — scales the entire combined `pose["weights"]` dict (base + WW together).
  - `validate`: evaluates `visual_labels.json` at `(1.0, 0.75, 0.50, 0.25)` using `eps = Metrics.DEFAULT_VISIBILITY_EPS` (`0.06`), `_judge_clip_label` (`clean` / `minor <= 1.5% or maxD <= 0.35` / `clipping`), and `_judge_distort_label` (`spiky` if `spike_verts > 0 or wEdge >= 8.0 or smear% >= 30`, `minor` if `crush >= 15 or smear% >= 12 or wEdge >= 4.0`, else `clean`).
  - `run [--mode fast|full] [--zaps active|all|zapped] [--preview] [--enable-mo2] [--keep-converted]`
  - `scan [--target MOD_DIR] [--mode fast|full] [--zaps active|all|zapped]`
  - `compare [run_a] [run_b] [--json OUT]` | `accept [run_ref=latest] --human-confirm` | `add <osp_path...>` | `prune [--keep-runs N]`
  - `validate [--labels PATH] [--target MOD_DIR] [--zaps active|all|zapped] [--pick] [--count N] [--preset NAME] [--preset-xml XML] [--init-template] [--force] [--export-obj DIR]`
  - `golden <record|check|verify-determinism> [--osp PATH] [--sliderset NAME...] [--name default] [--human-confirm] [--allow-coarse-stretch]`
- **`bench/Report.py`** — Pure stdlib + `Config` (no `numpy`/`scipy`). SHA-256 fingerprints (`engine_hash`, `config_hash` covering `RESULT_CONFIG_KEYS` + resolved preset weights, `inputs_hash`, `judge_hash`), finding IDs (`mod/osp/sset/shape/pose/cluster`), identical-mesh grouping (`(mesh_hash, delta_hash)`), `<=60`-line summary & Compare v2 gates (permanent sig deltas `>= 5%/3v`, `maxD >= 0.25`, `crush >= 10%/2t`, `spike_verts`; temp caps `BVore=(5.0,13%)`, `DevourmentBelly=(20.0,29%)`), `experiments.jsonl` logger.

### Unit Tests (`tests/`) & Bench Artifacts (`.dv_bench/`)
*(Summary kept here so routine edits don't require re-uploading `tests/` or `.dv_bench/` JSONs.)*
- **`tests/test_metrics.py`** — AST check banning `pynifly`/`MorphEngine`/`Converter`/`Config`/`pyn` imports in `Metrics.py`; tests `unique_edges`, sphere shell growth, centroid+`body_poke` on coarse tris, inner-lining oracle exclusion (`outer_cloth_verts`), tube strap, concave V-notch `suspect` vs `confirmed`, distortion/float/grow/`mid_cross`, chunked bit-identity, and **hardcodes `Metrics.JUDGE_VERSION == "1.4"`** (update when bumping version).
- **`tests/test_reporting.py`** — AST check banning `numpy`/`scipy`/`pynifly`/`MorphEngine`/`Converter` in `Report.py`; tests `STRESS_PRESETS` fingerprinting, finding IDs, 60-line summary cap/determinism, Compare v2 regressions, and `experiments.jsonl` roundtrip.
- **`tests/test_bench.py`** — Tests `accept` TTY + `--human-confirm` + `ACCEPT` guards, `compare` exit code `1` on regression, batch merging, `add`, and `coll_*`/`VirtualGround` ignore patterns.
- **`tests/test_bench_golden.py`** — Tests `hash_output_tree` (`.osp`/`.osd` only, skips `_WorkOSPs`), `compare_file_hashes`, and `golden` safety guards.
- **`tests/test_tools.py`** — Tests `slidersets`, `clean-groups` (dry-run, parse-error safety, missing NIF), `deploy-followers`, and `reconvert`.
- **`.dv_bench/test_pack.json`** — 9 OSPs (`Nordic Carved`, `Nord Plate`, `Blades Armor`, `Queen Marika's Dress` [filtered], `Imperial Light`, `Steel Pauldron` [filtered], `Imperial Medium`, `DX Cassandra Frost Witch`, `Wench dress 4`), `default_mode="fast"`, `scoring: {contact_r: 4.0, eps: 0.001, eps_rest: 0.05, float_margin: 1.5}`. *(Note: `run`/`scan` use `eps=0.001` from `test_pack.json`, whereas `validate` uses `Metrics.DEFAULT_VISIBILITY_EPS=0.06` -> Gate `G9`.)*
- **`.dv_bench/visual_labels.json` & `visual_labels_extra.json`** — Visual ground-truth sets (`WGXXL1.2.xml` standalone & stacked controls): clean controls (`WenchChest`, `QueenMarika_Dress_ClothInside`, `QueenMarika_Dress_Neck`, `Tas 1 main`), minor/clean (`Cloak-main`, `Imp Med Cloak-upper`, `T4`), spiky/clean (`Imp Light Cloak-upper`, `T1-strap`, `B1`, `Tas1`), bad (`Breastplate (Bouncy)`).
- **`.dv_bench/` layout:** `baselines/fast.json`, `golden/default.json` (TEWOBA `Imp Light`, requires `ENABLE_COARSE_STRETCH_FIX=False` unless `--allow-coarse-stretch`), `runs/<run_id>/`, `ceiling_latest.json`/`.txt`, `status.md`, `experiments.jsonl`.

### Maintenance, Diagnostics & Launchers
- **`tools/ws5_probe.py`** — Shadow-only solver and upstream replay harness. See the handoff for replay commands.
- **`tools/ws5_upstream.py`**, **`tools/ws5_native.py`** — H9b replay, stress tracing and native disk geometry reconstruction.
- **`tools/ws5_surface_audit.py`**, **`tools/ws5_native_audit.py`**, **`tools/ws5_native_context.py`**, **`tools/ws5_native_endpoint.py`** — Reference/native visibility, fixed-field parity and P9a/P9b diagnostic replays. Matching synthetic tests live in `tests/`.
- **`tools/Tools.py`** — `clean-groups`, `reconvert`, `deploy-followers`, `slidersets`.
- **`tools/Debug.py`** — `shapes` distortion ranker + probes (`list|t3|shape|trace|visual|clamp`).
- **`tools/ceiling.py`** — WS3 feasibility ceiling probe (`posed hit_fn` outward push + tube coupling), writing `.dv_bench/ceiling_latest.json`/`.txt`.
- **`tools/ws4_canary.py`** — Isolated WS4 canary converter + continuous sweep scorer + Compare v2 against baseline sweep, appending runs to `.dv_bench/experiments.jsonl`.
- **`tools/update_docs.py`** — Regenerates `.dv_bench/status.md` from config flags, baselines, golden status, ceiling counts, and `experiments.jsonl`.
- **`Common.py`** — Shared stdlib helpers (`clean_path_arg`, `parse_xml_safe`, `write_obj`, `save_last_run`/`load_last_run`, `get_mo2_modlist`).
- **`DV Tools.bat` / `AblatePack.bat`** — Interactive menu (`1`–`9`, `A`–`E`) and 4-mode ablation runner writing `.dv_bench\ablate_latest.txt`.
- **`.dv_last_run.json`** — Last `Converter.py` / `reconvert` argv for `--rerun`.

---

## 3. In-Game Preset Model & Priority Tiers (DO NOT "FIX" STACKING)

- **Normal OBody Base Presets** (`(Hxr) Wenchbody Bustier XL`, `Baphomet Body Plus`): Baseline presets applied by OBody (`BustierXL` is already very large).
- **WinterWeight (`WG`) Additive Presets** (`(HXR) WBB ASTM WGXXL1.2.xml`, `(HXR) WBB ASTM WGXXL PLUS XL.xml`): In-game, WW **adds** `scale * WG` **on top of** the active OBody base (`stack_preset_xml` + `stack_scale`). `Converter.resolve_stress_poses` merges `base + stack_scale * WW` into a single dict:
  - `WinterOnBustier` (`BustierXL + t * WGXXL1.2`, calibrated at **`t = 0.70`**): `Breasts` `1.53 -> 3.357` (`t=1.0: 4.14`), `BreastsSmall` `-1.20 -> -3.44` (`t=1.0: -4.40`), `BreastsNewSH` `1.30 -> 2.805` (`t=1.0: 3.45`), `BreastCenter` `1.00 -> 1.728` (`t=1.0: 2.04`).
  - `PlusOnBaphomet` (`Baphomet Body Plus + t * WGXXL PLUS XL`, calibrated at **`t = 0.75`**): `Breasts` `1.50 -> 2.3625` (`t=1.0: 2.65`), `BreastsSmall` `-0.50 -> -1.625` (`t=1.0: -2.00`), `BreastsNewSH` `0.50 -> 1.25` (`t=1.0: 1.50`), `BreastCenter` `0.00 -> 0.75` (`t=1.0: 1.00`).
  - **Do not remove `stack_preset_xml` or clamp slider values `> 1.0`**—these combined weights are real in-game behavior.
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

## 6. Current Solver State & Diagnostic Findings

### Completed & Current Workstreams
- **WS0 (Audit & Reconciliation):** Cleanly reconciled. Golden check passes (`match=True`). `ENABLE_COARSE_STRETCH_FIX = False` kept in `Config.py`.
- **WS1 (Judge 1.3 -> 1.4 Calibration):** Calibrated adaptive barycentric triangle face sampling (`<= 1.5u` on `> 2.5u` tris), `compute_folds` (`min_dev = 0.75`), and `_body_poke_mask` `overhang_dz = 8.0` in `1.3`; bumped to **`JUDGE_VERSION = "1.4"`** with `outer_cloth_verts` inward-lining exclusion (`inward_frac >= 0.75` and `>= 75%` within `1.0u` of outer cloth) so hidden linings (`QueenMarika_Dress_ClothInside`) are not falsely flagged.
- **WS2 (Continuous Weight Sweep):** `Bench.py sweep` runs continuous `base + t * WW` sweeps (`t = 0.0..1.0` in `0.1` steps) on `BustierXL` and `PlusOnBaphomet` (with `WG1.2Only` and `PlusXLOnly` diagnostic views). Baseline sweep `sweep_20261212_214958_812_p24760` (582.2s, `fp=bfe5bcaff704`).
- **WS3 (Feasibility Ceiling):** `tools/ceiling.py` implemented and verified (`ws3_ceiling_20261213_194756`, `742.3s`, `fp=ac728dbc1a25`): **`fixable=4 | mesh-limited=10 | needs-geometry=33`** across 47 grouped shapes (`1.4` judge). Confirmed coarse domes/arm-zones and `mesh-limited` candidates (`Gorget`, `Cloak-main`, `T1-nips`, `G1`, `Tas 1 main/cloth`, `WenchChestTrans`).
- **WS4 (Phase 4 Completion):** Closed with owner-approved deferral; evaluated via `tools/ws4_canary.py` (35 grouped canary shapes across `Blades`, `Steel Pauldron`, `Wench dress 4`, `Imperial Light`, `Nordic Carved`, `Queen Marika's Dress`).
  - **Landed in `MorphEngine.py` (canary-verified, 0 regressions):**
    - Removed duplicate unfiltered Pass C loop in `_compute_pushout_vector` (`ws4_h0`).
    - Added inverted-normal guard (`inv_n`) in `_transport_binding_delta` (`MorphEngine.py`).
    - Feathered `in_cleav_corridor` X-taper in `_compute_pushout_vector`.
    - Restricted Case 2 vertical strap `ramp_m` in `apply_cleavage_corridor_bridge` to front torso (`armor_verts[:, 1] >= 1.5`) (`ws4_h8_ramp_front`, `fp=e1793fb0d927`).
    - Guarded Case 4 `cord_m` in `apply_cleavage_corridor_bridge` with `(is_rib or (isl_size <= 160 and float(rz_full.max()) >= 92.5))` (`ws4_h9b_cord_z_guard`, `fp=5f532ce1a946` vs `ws4_h8_ramp_front`: `35/35 Same, 0 Reg`; fixes `Blades / Abs 3 Upper` `v239` `7.62u` tear cleanly).
  - **Evaluated & reverted (do not repeat):** H1–H5, H7, H9, `ws4_h10_single_tube_smooth` (gating couples + un-restored push smoothing; 4 better, 26 regressions), H11 (`ws4_h11_outlier_inward_guard`: `base_signed` floor froze hovering-plate outliers, 15+ shape regressions), and H12/H12b/H12c (`_limit_pose_spikes` retry in stress calibration; cross-pose shared slider mutations caused `Reg: 10..23`). All reverted cleanly to H9b (`ws4_h9b_cord_z_guard`, `fp=5f532ce1a946`).
  - **Active systemic root causes & diagnostic findings:**
    - `Pass T` underside coupling investigation (`B2` `40->86` badEdges, `Abs 3 Upper` `158->172`, `B4` 1.73u max depth): `Pass T` hardcodes `0.03u` clearance with `min_dot = 0.10, min_bound_dot = -0.10`. Because `disp_thresh = 0.10` fires even when local displacement is tiny (`0.11u`), any inner-wall vertex near or touching skin at rest triggers `Pass T` across 40–80 upgradeable sliders (`T1-strap`: 43 hits, `S1L`: 49 hits, `B4`: 56 hits, `B2`: 79 hits). Constructive stacking accumulates `1.0–2.5u` of artificial outward push on inner walls. Diagnostic probes confirmed that gating `Pass T` off on single sliders (`PT_OFF`) or using net penetration (`NET_ONLY`) makes `S1L` 100% clean (`Conf 3->0, Poke 2->0, Fold 23->7`), drops `B4` max depth `1.73 -> 0.55` and spikes `3 -> 0`, and slashes `B2` spikes `61 -> 34–43`, but exposes latent body pokes on sparse overhanging straps (`T1-strap` `poke 0 -> 11` at `BustierXL@0.5`) that previously relied on accidental 43-slider stacking.
    - Pre-stress Cleavage Canyon Spikes: `Breastplate (Bouncy)` already has 151 spikes (`max=15.2u` at `v391`/`v389`) in `0_PreStress` before stress calibration runs, because `Breasts`/`BreastsNewSH`/`BreastGravity2` pull the center sternum `-Y` into the cleavage canyon while cups expand `+Y`.
    - Coarse-mesh inward over-smoothing (`Tas 1 back v148` at `SSBBW3`): `_smooth_delta_outliers` pulls curved coarse vertices from `+1.19` outside into `-1.11` skin, triggering large pushback while `max_edge_len=3.0` blocks feathering.

### Deferred WS4 targets
- **H11b (rejected):** Isolated guard `8c48db2c3ecb` (engine `536d96`) reduced total spikes 466→377 but regressed 23/35 shapes (0 better). H9b restored on main with exact engine `ac79f3`. Isolated implementation and dedicated guard tests remain on `ws4/isolate-h11b-skin-floor`. Owner approved closing WS4 with H12/H13 unresolved and beginning WS5 on 2026-12-16. H9b remains the comparison baseline.
- **Subsequent Target (Target 2):** `Steel Pauldron / Breastplate (Bouncy)` Pass C `v437` (`+4.1u`) spike on `PlusOnBaphomet` and central tie spike.
- **Pending Geometric Targets (Targets 3 & 4):** `Imperial Medium / Gorget` & `Blades / G1` collar tears (`z > z_max - 5.0` neck rim boundary), and `Imperial Light / Skirt` butt-cheek pokes (`112/150` back pokes on dense `1.73u` tris).

### Current goal (WS5, experimental branch)
- H9b remains production. Joint/regional optimization and stress replay candidates are shadow only; previous visual candidates were rejected or indistinguishable from H9b.
- Native visibility reconstruction found that fixed OSD slider fields absent from the solver pose sum dominate the Imperial Light Cloak-main configured Plus clipping discrepancy. P9a improved visible buried area from 42.56 to 6.96u², but worsened geometry and tucked protections; not adopted.
- P9b and P9b1 failed safety checks. P10 directly targeted connected buried cloth patches and left eight newly strained edges after rollback. P10b avoided new strain threshold crossings across all 27 poses. Worst-edge stretch and other geometry regressions still failed the strict gate. Keep H9b.
- Preserve existing fields, R1–R7, Tier 3, full sweep and owner approval. Do not treat the native atlas as a complete textured BodySlide preview.
