# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Technical Reference

## 1. Environment & Commands
- **Stack:** Windows, MO2, Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`).
- **Base Dir:** `D:\Modlists\Tools\Outfit Converter`
- **Unit tests:** `py -3 -m unittest discover -s tests -v`
- **Golden byte-identity check:** `py -3 bench\Bench.py golden check`
- **Bench run (fast):** `py -3 bench\Bench.py run --mode fast --zaps active` *(add `--preview` to refresh `[NoDelete] DV Bench Preview`)*
- **Bench compare:** `py -3 bench\Bench.py compare [run_a] [run_b]` *(pre-session clean reference: `20261211_161015_313_p22288`)*
- **Bench read-only scan:** `py -3 bench\Bench.py scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`
- **Canary convert:** `py -3 Converter.py <mod_or_osp> --only-sliderset <name> --no-mo2 --no-last-run --out <dir>`
- **Distortion probe:** `py -3 tools\Debug.py shapes <mod_dir> --pose BustierXL --top 10`

---

## 2. Repo Map & Script Summaries

### Core Solver & Config
- **`Config.py`** — Paths (`REF_BODY_OSP_PATH`, `MODS_DIR`, `MO2_EXE_PATH`), keyword filters (`IGNORE_SLIDER_KEYWORDS`, `UPGRADE_EXISTING_KEYWORDS`, `BODY_SHAPE_KEYWORDS`), tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=True`, `ENABLE_CLOSED_CHARM_FIX=True`, `KNOT_MAX_FORWARD=4.0`, `DEBUG_SPIKE_DIAG=True`, `SPLIT_UNBACKED_OSD_CHAINS=True`), and `STRESS_PRESETS`.
- **`Converter.py`** — Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel per-`SliderSet` op-replay, 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update.
  - CLI: `py -3 Converter.py [mods_or_osps...] [--no-stress] [--out DIR] [--only-osp SUBSTR] [--test-copy] [--profile] [--rerun] [--no-mo2] [--no-last-run] [--only-sliderset NAME]`
- **`MorphEngine.py`** — NIF/OSD I/O, `ReferenceSliderLibrary` (welded extremity rims, chest forward dir), `MorphConformEngine` (4-NN + barycentric surface-frame binding, single-slider conform with `base_signed` clearance cap, Pass A/B/C/D pushout, tubular coupling, harmonic cleavage strap bridge, midline X-clamp, rigid charms, stretch & spike limiters).

### Judge, Benchmarks & Reporting (`bench/`)
- **`bench/Metrics.py`** (`JUDGE_VERSION="1.2"`) — **Independent geometry judge** (pure `numpy`/`scipy`; never imports `MorphEngine`, `Converter`, `Config`, or `pynifly`). Computes chunked (`4096`) signed-distance queries, rest-state oracle (`DEFAULT_EPS_REST=0.05`), confirmed/suspect penetration, `DEFAULT_VISIBILITY_EPS=0.06`, cross-region overhang (`DEFAULT_OVERHANG_DZ=8.0` -> `pen_overhang`), spikes (`compute_spikes`: `dev >= 3.0` + `>= 2` edges `> 4.0u & > 3.0x`, or corner `dev >= 2.5` + `>= 2.5u & >= 6.0x`), `smear` (`aniso > 4.0`), `crush` (`s_min < 0.2`), `body_poke` (`_body_poke_mask`: `interior > 0.02`, `bn_dot > 0.25`, `sd > eps`, `dists < 2.5`), and `landmark_label` (`0.68` chest/waist cutoff).
- **`bench/Bench.py`** — Isolated test-pack runner (`.dv_bench\test_pack.json`), zap-aware scorer (`BuildSelection.xml` + `.osp` defaults), preview builder, `validate`, and `golden` hash harness. *(Currently excluded from `Report.py` `judge_hash` until `WS1`.)*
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
- **`tests/test_metrics.py`** — AST check banning `pynifly`/`MorphEngine`/`Converter`/`Config`/`pyn` imports in `Metrics.py`; tests `unique_edges`, sphere shell growth, centroid+`body_poke` on coarse tris, inner-lining oracle exclusion, tube strap, concave V-notch `suspect` vs `confirmed`, distortion/float/grow/`mid_cross`, chunked bit-identity, and **hardcodes `Metrics.JUDGE_VERSION == "1.2"`** (update when bumping version).
- **`tests/test_reporting.py`** — AST check banning `numpy`/`scipy`/`pynifly`/`MorphEngine`/`Converter` in `Report.py`; tests `STRESS_PRESETS` fingerprinting, finding IDs, 60-line summary cap/determinism, Compare v2 regressions, and `experiments.jsonl` roundtrip.
- **`tests/test_bench.py`** — Tests `accept` TTY + `--human-confirm` + `ACCEPT` guards, `compare` exit code `1` on regression, batch merging, `add`, and `coll_*`/`VirtualGround` ignore patterns.
- **`tests/test_bench_golden.py`** — Tests `hash_output_tree` (`.osp`/`.osd` only, skips `_WorkOSPs`), `compare_file_hashes`, and `golden` safety guards.
- **`tests/test_tools.py`** — Tests `slidersets`, `clean-groups` (dry-run, parse-error safety, missing NIF), `deploy-followers`, and `reconvert`.
- **`.dv_bench/test_pack.json`** — 9 OSPs (`Nordic Carved`, `Nord Plate`, `Blades Armor`, `Queen Marika's Dress` [filtered], `Imperial Light`, `Steel Pauldron` [filtered], `Imperial Medium`, `DX Cassandra Frost Witch`, `Wench dress 4`), `default_mode="fast"`, `scoring: {contact_r: 4.0, eps: 0.001, eps_rest: 0.05, float_margin: 1.5}`. *(Note: `run`/`scan` use `eps=0.001` from `test_pack.json`, whereas `validate` uses `Metrics.DEFAULT_VISIBILITY_EPS=0.06` -> Gate `G9`.)*
- **`.dv_bench/visual_labels.json`** — 12 labeled shapes (`WGXXL1.2.xml` standalone): clean controls (`WenchChest`, `QueenMarika_Dress_ClothInside`, `QueenMarika_Dress_Neck`, `Tas 1 main`), minor/clean (`Cloak-main`, `Imp Med Cloak-upper`, `T4`), spiky/clean (`Imp Light Cloak-upper`, `T1-strap`, `B1`, `Tas1`), bad (`Breastplate (Bouncy)`).
- **`.dv_bench/` layout:** `baselines/fast.json`, `golden/default.json` (TEWOBA `Imp Light`, requires `ENABLE_COARSE_STRETCH_FIX=False` unless `--allow-coarse-stretch`), `runs/<run_id>/`, `ablate_latest.txt`, `experiments.jsonl`, `notes/`.

### Maintenance, Diagnostics & Launchers
- **`tools/Tools.py`** — `clean-groups`, `reconvert`, `deploy-followers`, `slidersets`.
- **`tools/Debug.py`** — `shapes` distortion ranker + probes (`list|t3|shape|trace|visual|clamp`).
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

### Maintenance, Diagnostics & Launchers
- **`Tools.py`** (`tools\Tools.py`) — `clean-groups`, `reconvert`, `deploy-followers`, `slidersets`.
- **`Debug.py`** (`tools\Debug.py`) — `shapes` distortion ranker + probes (`list|t3|shape|trace|visual|clamp`).
- **`Common.py`** — Shared stdlib helpers (`clean_path_arg`, `parse_xml_safe`, `write_obj`, `save_last_run`/`load_last_run`, `get_mo2_modlist`).
- **`DV Tools.bat` / `AblatePack.bat`** — Interactive menu (`1`–`9`, `A`–`E`) and 4-mode ablation runner writing `.dv_bench\ablate_latest.txt`.
- **`.dv_last_run.json`** — Last `Converter.py` / `reconvert` argv for `--rerun`.

---

## 3. In-Game Preset Model & Priority Tiers (DO NOT "FIX" STACKING)

- **Normal OBody Base Presets** (`(Hxr) Wenchbody Bustier XL`, `Baphomet Body Plus`): Baseline presets applied by OBody (`BustierXL` is already very large).
- **WinterWeight (`WG`) Additive Presets** (`(HXR) WBB ASTM WGXXL1.2.xml`, `(HXR) WBB ASTM WGXXL PLUS XL.xml`): In-game, WW **adds** `scale * WG` **on top of** the active OBody base (`stack_preset_xml` + `stack_scale`). Combined weights such as `Breasts ~3.36`–`4.5` and `BreastsSmall ~-3.44` are real in-game behavior—**do not remove `stack_preset_xml` or clamp slider values**.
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

### Implemented (Through Current Session)
- **Phases 1–3 (Completed):** Orthogonal 5-preset hierarchy, `chest_fb` fallback cleanup, `base_signed` single-slider clearance cap + `0.10` micro-noise gate (eliminated `Tas1` rim fin & `B1` front-strap crumple), harmonic cleavage bridge, and closed-charm protection.
- **Cleanup & Core Fixes (Completed):** Fixed broken `_cleav_straps` log hook -> `_get_cleav_bridge_components` (`Converter.py`); added `ENABLE_COARSE_STRETCH_FIX`, `ENABLE_CLOSED_CHARM_FIX`, and `SPLIT_UNBACKED_OSD_CHAINS` to `compute_config_hash()`; removed dead `s_mags`/`m_mat`; enforced `preserve_push=True` in cleavage Cases 3 & 4; fixed directional spike attribution (`proj > 0.25`, `denom = max(ssum, vert_dev)`) in `_limit_pose_spikes` & `limit_pose_stretch`; deduplicated undirected edges in `limit_delta_stretch`.
- **Phase 4 Partial Progress (Completed in Code):**
  - **Pass C coarse-triangle sampling & ring guard:** Raised Pass C edge cap `3.0 -> 7.0u` gated by `min_bn_dot >= 0.45`, added 9 barycentric sub-samples on `3.0 < max_e <= 7.0` with per-vertex `ok_c > 0.20` (dense `<= 3.0u` unfiltered), and added `max_edge_len=3.0` to `adjusted_ring`. *(Known Pass C bug queued for `WS4`: duplicate `if np.any(c_pen):` loop in `MorphEngine._compute_pushout_vector` re-accumulates `c_pen` without `ok_c > 0.20`.)*
  - **`_limit_pose_spikes` deadband & selective clip guard:** Relaxed `in_pull` up to `min_clear` + added `tan_pull` (`vert_dev >= 3.5 & sd_nb >= min_clear`) + 3-step `sd_after` check + selective Pass A+B+C clip guard (`c_lim = max(c_prev + 12, int(1.15 * c_prev))`, `w_lim = max(w_prev + 0.75, 0.90)`) with 1-ring `bad_ring` retry/exclusion.
  - **`ENABLE_COARSE_STRETCH_FIX = False` (`Config.py`, Gate G7):** Restored to `False` (matches `golden/default.json` and accepted `Baseline acd65159ea67`).

### Latest Baseline & Validation Status (`WS0` Completed 2026-12-12)
- **Accepted Baseline (`baselines/fast.json`):** `fp=acd65159ea67 eng=1.0(7934fc) cfg=4b2789 in=c1150c judge=1.2[fast:active](b7e746)` (`Conf=2155`, `Spikes=524`, `Crush=442`, 48 grouped shapes).
- **Previous Coarse-Stretch Test Run (`20261212_163506_526_p28156`, `ENABLE_COARSE_STRETCH_FIX=True`):** `Conf=2153`, `Spikes=476`, `Crush=503` — `0 WORSE` vs `20261211_161015_313_p22288`, but `17 Reg` (`16 MIXED`, `1 WORSE` on `Nordic Carved / B2 front [DevourmentBelly]`) vs `Baseline acd65159ea67`.
- **Judge Validation (`validate_20261212_171120_783_p32784`, 12 items, `JUDGE_VERSION=1.2`):** `ClipAgree: 8/12 | DistortAgree: 5/12`.
  - Clipping false positives vs owner `clean`: `WenchChest` (`minor`, `2.07`), `QueenMarika_Dress_ClothInside` (`clipping`, `2.35`), `T1-strap` (`clipping`, `1.50`), `B1` (`clipping`, `2.34`).
  - Distortion mismatches: `WenchChest` (`clean/spiky`), `ClothInside` (`clean/spiky`), `Cloak-main` (`clean/minor`), `Imp Light Cloak-upper` (`spiky/clean`), `B1` (`spiky/minor`), `T4` (`minor/spiky`), `Tas1` (`spiky/minor`).

### Verified Remaining Gaps & Failed Experiments
1. **Judge-vs-BodySlide disconnect:** `Bench.py compare` ranks on `Conf` and omits **`body_poke`** (skin poking through coarse triangle interiors) and **collar tears** (`Gorget`, `Conf=0`). Also `PlusOnBaphomet` / `WinterOnBustier` calibrate at `0.75x` / `0.70x` WG stacks (`1.0x` previews extend 33–43% further).
2. **BodySlide-confirmed remaining visual issues (`PlusXL` / `1.2`):**
   - `Imperial Light / T1-strap` improved, **but `Imperial Light / Skirt` still shows butt-cheek poke-through** (`body_poke = 447..1152`).
   - `Steel Pauldron / Breastplate (Bouncy)` shows **two circular upper-breast skin patches + jagged lower-inner cup flaps + small central tie spike** (`body_poke = 607..955`).
   - `Imperial Light / Gorget` (`tri 178, 94, 3244`) & `Blades / G1`: `can_push=False` cuts off sharply at `z > z_max - 5.0` (`107.5`) right above the swelling breast flange (`105.8`), tearing the collar.
   - `Breastplate tri 731`: outer cup expands `13.4u` into `ZONE_R_ARM` (`tz=2`) and gets blocked by `bo_cap = td + 3.0 = 6.4`.
3. **Reverted experiment (do not repeat unguarded):** A general `Pass C2` reverse `body_poke` pass on `cur_max_e > 3.5` without `base_off_cap` caught dense `1.5u` meshes stretched `2.5x` and blasted straps/skirts via unrelated drooping breasts (`Blades / T4 1.17->4.01`, `S1R 1.30->4.90`, `Harness 0.41->2.26`). Any future reverse `body_poke` pass must be restricted to **rest-coarse (`rest_max_e > 3.0`)** triangles and enforce **`base_off_cap`**.
4. **Root temp scripts:** `inspect_diff.py`, `trace_bp.py`, `diag_poke.py`, `diag_gate.py`, `diag_vis.py` (add `ct = np.atleast_2d(ct)` on line 101 if re-run).