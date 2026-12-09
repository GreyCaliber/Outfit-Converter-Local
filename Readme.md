# Devourment / 3BAv2 BodySlide Auto-Converter — Technical Reference

## Environment & Tests
- Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (+ native DLLs in `io_scene_nifly/pyn`), Windows + MO2.
- Tests: `py -3 -m unittest discover -s tests -v`
- Golden check: `py -3 Bench.py golden check`

## Repo Map
| File | Role |
|---|---|
| `Config.py` | Paths, MO2 config, keyword filters, tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=False`, `ENABLE_CLOSED_CHARM_FIX=True`), `STRESS_PRESETS`. |
| `Converter.py` | Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel `SliderSet` scheduling, 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update. |
| `MorphEngine.py` | NIF/OSD I/O, `ReferenceSliderLibrary`, `MorphConformEngine` (4-NN/barycentric binding, pushout passes, cleavage bridge, midline X-clamp, rigid charms, stretch limiters). |
| `Metrics.py` | **Independent geometry judge** (`JUDGE_VERSION="1.1"`). Pure `numpy`/`scipy` only. Chunked (`4096`) signed-distance queries, rest-state oracle, confirmed vs suspect, spikes, distortion, body poke. |
| `Report.py` | Pure stdlib + `Config`. SHA-256 fingerprints (`engine`, `config`+`STRESS_PRESETS`, `inputs`, `judge`), stable finding IDs, <=60-line summaries & Compare v2 gates, `experiments.jsonl`. |
| `Bench.py` | Isolated test-pack runner (`run`, `scan`, `compare`, `accept`, `add`, `prune`, `validate`, `golden`). Working state in `.dv_bench/`. |
| `Tools.py` | Maintenance CLI (`clean-groups`, `reconvert`, `deploy-followers`, `slidersets`). Imports `Converter` lazily only for `reconvert`. |
| `Debug.py` | `shapes` distortion ranking & per-outfit probes (`list`, `t3`, `shape`, `trace`, `visual`, `clamp`). |
| `Common.py` | Lightweight stdlib helpers (`parse_xml_safe`, `clean_path_arg`, `save_last_run`/`load_last_run`). |
| `DV Tools.bat` / `pasta.bat` | Interactive Windows launcher / parallel command runner (max 4 workers). |

## Hard Ground Rules
1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` values must pass `py -3 Bench.py golden check` byte-for-byte unless explicitly changing solver behavior (Gate G6).
2. **R2 (Single Engine Writer):** Edit `MorphEngine.py`/`Converter.py` only when a task explicitly targets solver behavior.
3. **R3 (Judge Isolation):** `Metrics.py` must never import `MorphEngine`, `Converter`, `Config`, or `pynifly`.
4. **R4 (Referee Principle):** "Improved" claims require a Compare v2 table showing no regressions on passing controls.
5. **R5 (Human Exclusivity):** Only the owner accepts baselines (`Bench.py accept --human-confirm`), edits the Hard List, or flips behavior flags.
6. **R6 (Read-Only Originals):** Never modify original mod folders; bench runs write strictly under `.dv_bench/runs/<run_id>/`.
7. **R7 (Critical Invariants):** Preserve all geometry invariants listed below.

## Solver Data Flow & Scheduling
1. `prepare_bodyslide_workspace()` clones `BodySlide` into `[NoDelete] DV <Mod>` (reading pristine baselines from original `ShapeData`).
2. `ReferenceSliderLibrary` loads reference base mesh, welded extremity rims (wrists, ankles, neck), and `.osd` morph deltas.
3. `process_bodyslide_mod()` runs per-`SliderSet`:
   - **Single-slider pass:** 4-NN/barycentric binding with rim blending, cleavage bridge, midline X-clamp, rigid charm protection, `STRETCH_LIMIT_RATIO` relaxation.
   - **Stress calibration:** 2-round stacked collision against `STRESS_PRESETS`, distributing residual pushout across active sliders (`w >= min_weight`), skipping poses whose sliders did not change (`pose_ver`/`pose_seen`), then `FinalCheck`.
4. **Parallelism:** Scheduled per `SliderSet`. Sets sharing an `.osd` run concurrently via logged op-replay when backed by original `.osd`, or when unbacked with `SPLIT_UNBACKED_OSD_CHAINS=True` and disjoint blocks; otherwise chained serially. Reference body loads lazily in parent; per-worker caches cap at `WORKER_CACHE_MAX_SHAPES`.

## Critical Geometry Invariants
- **Pass A normal-inversion guard:** Falls back to rest normals if skin folds invert morphed normals (`-Y`).
- **Cleavage `req_clear <= 0.08` (`|x| < 2.2`) & Pass D bilateral pinch:** Stops narrow V-cleavage ties from being pushed `+Z`; only pushes forward when left & right breasts enclose the point.
- **Cleavage strap / bow-knot system** (`_get_cleav_knot_mask`, `_get_cleav_ribbon_mask`, `apply_cleavage_corridor_bridge`, `solve_cleavage_bridge`, knot/front-cleavage rescue): Carries center bows/strings (`<=125v`, `|x|<=1.8`) forward (`KNOT_MAX_FORWARD`) instead of pinning them to the chest wall.
- **Midline X-clamp:** Prevents front-chest strap verts (`|x| < 4.5`) from crossing `X=0` (exempting knots, ribbons, crossing wraps).
- **Extremity flood-fill:** Propagates welded rim zones outward (`d0 > 1.2`) so extremities don't bind to torso/thighs.
- **Rigid charm protection:** Translates small islands (`RIGID_CHARM_MAX_VERTS`/`EXTENT`; closed watertight islands via `ENABLE_CLOSED_CHARM_FIX`) rigidly.

## Judge (`Metrics.py`) & Compare v2 (`Report.py`)
- **Rest-state oracle:** Verts with `signed_dist >= -0.05` at rest must remain outside; inner linings/embedded bases are excluded.
- **Confirmed vs Suspect:** Penetration (`signed_dist < -0.001`) is *confirmed* if nearby candidate triangles agree on sign, *suspect* if competing normals disagree (armpits, notches, cleavage). Gates evaluate confirmed.
- **Spikes:** Vertex $i$ is a spike iff neighbor displacement deviation $\ge 3.0$ AND $\ge 2$ incident edges have posed length $> 4.0$ and $> 3.0 \times \max(\text{rest}, 0.25)$.
- **Helper shapes:** Patterns in `ignore_shape_patterns` (`coll_*`, `VirtualGround`) are excluded from scoring and preview builds.
- **Compare v2 gates:**
  - *Permanent presets:* Regresses if $\Delta\text{conf} \ge \max(3, 5\%)$, $\Delta\text{tris} \ge \max(3, 5\%)$, $\Delta\text{pen\_max} \ge 0.25$, $\Delta\text{crush} \ge \max(2, 10\%)$, any new spike, or missing baseline shape (`MISS`). Smaller shifts = `DRIFT`.
  - *Temporary presets (`DevourmentBelly`, `BVore`, `HyperBVore`):* Caps (`BVore`: 5.0 / 13%, `HyperBVore`: 5.0 / 14%, `DevourmentBelly`: 20.0 / 29%) + ratchet (`> max(3, 10%)` or `> 0.5` depth); zero new spikes (legacy `edge_proxy <= 20.0` if `spike_verts` absent).

## Canaries, Roadmap & Human Gates
- **Hard List:** Empty (*Queen Marika's Dress* is currently the WP20 judge-validation canary).
- **Canaries:**
  - Deep clip: *Steel Pauldron* / `Abs 7` (~14.8d, ~27%)
  - Broad shallow clip: *Blades* / `B2 Front` (~48%, <1.0d)
  - Spike: *Blades* / `T1 Right`
  - Crush: *farmclothes01* / `torso_0` (~94 tris)
  - Smear: *wench 00CT77* / `WenchSkirtTrim` (~45%)
  - Coarse strap: *Imperial Light* / `T1-strap`
  - Rigid plate: *Nord Plate* / `Abs 1`
  - Passing controls: *Nord Plate* / `T1 buckles`, `T2 buttons`, `T3 plate left`
- **Done WPs:** WP0–WP5, WP13–WP17, WP19. (This doc merge completes WP12.)
- **Active / Remaining WPs:**
  - **WP20 (Active):** Judge validation via `Bench.py validate` (resolve eye-clean vs judge-flagged cases like *Queen Marika's Dress*).
  - **WP18:** Investigate `ENABLE_COARSE_STRETCH_FIX` curve regressions & ~14u `chest_back` clips in `HyperPlus`.
  - **WP6:** Read-only per-vertex exclusion reason hook in `MorphConformEngine`.
  - **WP7:** Forced-fix trial & `queue.md` budget prioritization.
  - **WP8:** `Sweep.py` one-at-a-time sensitivity sweeps.
  - **WP9:** Per-outfit config overrides.
  - **WP10:** Optional convergence / last-resort cleanup loop (default off; Gate G4).
  - **WP11:** Synthetic sphere/shell `ReferenceSliderLibrary` test harness.
- **Human Gates:** **G1** Final budget caps | **G2** Accept baseline | **G3** Hard List edits | **G4** WP10 default | **G5** Per-outfit overrides | **G6** Golden-hash-changing code | **G7** `ENABLE_COARSE_STRETCH_FIX` default (`False`) | **G8** Preview refresh behavior (opt-in `--preview`) | **G9** Post-WP20 visibility floor & threshold sign-off.

## Ablation Findings & Root-Cause Summary (Dec 9 2026)

### Summary
Test-pack ablations (`AblatePack.bat`, 220 grouped shapes, `fast` mode) plus visual inspection show that most spikes and rim/cleavage artifacts **originate in the single-slider pass (`No-Stress`)**, not stress calibration. Extreme preset multipliers (200%–440%, down to -440%) amplify small 1x binding/clamp discontinuities, while hard spatial cleavage boxes and stacked preset fallbacks add localized distortions.

### Ablation Numbers (Permanent Presets)
| Mode | Shapes (Clean / Clip) | Conf (`maxD`) | Spikes | Crush | MaxEdge |
|---|---:|---:|---:|---:|---:|
| **Normal** | 220 (4 / 203) | 18,516 (`14.98`) | 3,810 | 1,886 | 42.5 |
| **HyperBody-Only** | 220 (4 / 206) | 22,880 (`15.31`) | 4,579 | 1,575 | 41.8 |
| **No-Stress** | 220 (3 / 210) | 26,785 (`15.34`) | 5,023 | 1,405 | 39.9 |

- **No-Cleavage-Bridge (`apply_cleavage_corridor_bridge` bypassed):**
  - Fixed the bottom 90° stair-step on *Nord Plate* and cut *Imperial Light / Abs* clipping (`FinalCheck 744@12.00 -> 164@3.98`, spikes `671 -> 215`).
  - Broke disconnected cleavage ties/bows (*Blades* `T3`/`T4`, *Nordic Carved* `FinalCheck 2498 -> 3410`), leaving them pinned to the sternum.
  - Left *Nord Plate*'s top M-kink and *Imperial Light / T1-strap*'s `X=0` pinch intact.

### Confirmed Root Causes
1. **Single-slider spikes & inverted negative clamps (`No-Stress` = 5,023 spikes):**
   - `compute_armor_binding` disables normal checks (`norm_pen = 0.0`) when `dists < 0.35`, and `can_push` / `near_extremity` create sharp per-vertex cutoffs on rims.
   - `PATCH_EXISTING_SLIDERS = True` calls `_compute_pushout_vector(..., num_iters=1)` (which skips inter-pass smoothing) and `solve_cleavage_bridge` (one-sided `X=0` clamp) on existing sliders at `+1.0`.
   - `(HXR) WBB ASTM WGXXL1.2.xml` applies `Breasts=261%`, `BreastsNewSH=215%`, `DoubleMelon=165%`, `BreastsSmall=-320%`, `BreastsSmall2=-326%`, `BreastsTogether=-241%`. Any 1x clamp baked into `BreastsSmall*`/`BreastsTogether` gets multiplied by `-2.4x` to `-3.3x` (inverting backwards), and `limit_delta_stretch` (`eff_ratio=3.6`, `min_delta=3.5` at 1x) is too loose to prevent multi-slider edge blowups.
2. **Cleavage box & `X=0` discontinuities:**
   - `apply_cleavage_corridor_bridge` uses hard spatial boxes (`Z in [91.5, 100.0]`, `|x| <= 3.0`, `|x| <= 1.8`, `<= 125v`), producing 90° steps across cutoff boundaries and hitting torso pieces like *Imperial Light / Abs*.
   - Remaining `X=0` kinks/pinches come from `_clamp_chest_midline_crossing`, `cleav_x_fade` (`|x| < 1.6`), `in_cleav_corridor` (zeroing X push), and `no_cleav_pinch` (plus original mesh behavior under `-320% BreastsSmall`).
3. **Stress-preset stacking & `chest_fb` fallback:**
   - `skip_negative_small` excludes `Breasts` and `BreastsNewSH` (`small=-30`) from `HyperBody`'s `target_sliders`, forcing breast pushouts onto secondary sliders (`DoubleMelon`, `BreastGravity2`, `BreastHeight`).
   - `WinterOnBustierXL` double-stacks `HyperBody` + `Wenchbody Bustier XL` (`Breasts=414%`, `BreastsSmall=-440%`, `BreastsNewSH=345%`)—driving 11 of the top 25 permanent offenders in `Normal`—and lacks chest sliders in `target_sliders`, causing `chest_fb = [...] or eligible` to bake chest pushouts into leg/abs sliders (`MuscleAbs`, `ShoulderSmooth`, etc.).
   - One-way push smoothing ratchet (`restore = new_proj < old_mag`) plus `ENABLE_COARSE_STRETCH_FIX = False` (`min_len = 7.5`) locks in rim spikes and low-poly strap shelves (*Imperial Light / T1-strap*).

### Next Structural Fixes (Not Yet Applied)
- Fix `chest_fb` fallback in `calibrate_stacked_stress_pose` (never dump chest pushouts into unrelated leg/abs sliders) and trim/rebalance over-stacked presets (`WinterOnBustierXL`).
- Avoid baking one-sided `+1.0` clamps into negative-weight shrink sliders (`BreastsSmall*`, `BreastsTogether`) and ensure `num_iters=1` single-slider pushouts smooth outliers instead of locking spikes.
- Replace hard coordinate boxes in `apply_cleavage_corridor_bridge` and `cleav_x_fade`/`_clamp_chest_midline_crossing` with continuous topology-aware bridging, and allow outlier spike relaxation past the `restore` ratchet.