# Devourment / 3BAv2 BodySlide Outfit Auto-Converter

## Setup & Requirements
- Python 3.10+ with `numpy` and `scipy` (`pip install numpy scipy`).
- `io_scene_nifly` (plus its native DLLs in `io_scene_nifly/pyn`) placed alongside these scripts.
- Windows + Mod Organizer 2 (optional, for `AUTO_ENABLE_IN_MO2`; close MO2 before running if auto-enabling in `modlist.txt`).

## Files
- `Config.py` — Paths, MO2 integration, keyword filters, geometric tolerances, and `STRESS_PRESETS`.
- `Converter.py` — Full mod conversion (`--no-stress`, `--out`, `--only-osp`, `--only-sliderset`, `--profile`, `--test-copy`, `--no-mo2`, `--no-last-run`, `--rerun`).
- `MorphEngine.py` — NIF/OSD/Preset I/O, mesh topology, single-slider conforming, and stacked stress-pose calibration.
- `Common.py` — Tiny shared helpers (`parse_xml_safe`, `clean_path_arg`, `save_last_run` / `load_last_run`) with no numpy/pynifly dependency.
- `Tools.py` — Maintenance subcommands: `clean-groups` (prune deleted SliderSets from a mod's `SliderGroups/*.xml`), `reconvert` (re-convert only the outfits still kept in `SliderGroups`, fresh from the original mod; `--resume`, `--no-stress`, `--only-osp`, `--profile`), `deploy-followers` (copy your built body and `.tri` morphs into standalone follower mods; `--source`, `--scan-all`, `--dry-run`, `--no-backup`) and `slidersets` (paste-ready SliderSet names of an `.osp`).
- `Debug.py` — Per-outfit probes (`list`, `t3`, `shape`, `trace`, `visual`, `clamp`) and `shapes`, the report-only distortion ranking: it poses every shape of a converted mod with a preset (default `HyperBody` = winter-weight 1.2 at 100%) and ranks shapes by smeared triangles (stretched much more in one direction), crushed triangles and stretched edges, naming the worst vertex and the sliders pulling it apart. `shapes` options: `--compare <second mod>` or `--compare-nostress` (A/B), `--pose`, `--preset-xml`, `--scale`, `--only-osp`, `--top`, `--csv`, `--obj <folder>` (exports posed shapes).
- `Metrics.py` — The independent judge (numpy/scipy only): penetration against the posed body using a rest-state oracle (confirmed vs suspect), body poke-through, spikes, smear/crush, growth.
- `Report.py` — Run fingerprints (engine, result-affecting Config, inputs, judge), stable finding IDs, short (60 lines or fewer) reports, compare v2 gates and the experiment log.
- `Bench.py` — Test-pack runner and compare gate around the judge: `run`, `scan`, `compare`, `accept` (human only), `add`, `prune`, `validate` (judge versus your visual labels) and `golden record|check|verify-determinism` (byte-identity check of conversion output). Working files live in `.dv_bench/`.
- `tests/` — Unit tests: `py -3 -m unittest discover -s tests`.
- `DV Tools.bat` — One launcher with a menu: **1** Convert, **2** Re-convert kept outfits, **3** Profile one outfit, **4** Resume re-convert, **5** Find distorted shapes, **6** Make a no-stress test copy, **7** Compare normal vs no-stress copy, **8** Rerun the last conversion (same mod/.osps and options, remembered in `.dv_last_run.json`), **9** Clean SliderGroups, **A** Deploy follower bodies, **B** List SliderSet names, **C** Bench run, **D** Bench compare, **E** Golden check. Drop a folder/.osp on it (or paste a path), then pick the mode; each mode prints what it does; modes 2 to 7 also ask for an optional `--only-osp` filter (mode 3 always runs `--no-stress`, switchable at the top of the bat). Extra options can be added by starting the bat from a command prompt.
- `pasta.bat` — Runs the commands pasted under `:: PASTE_BELOW` in parallel (at most 4 at a time), trimming noisy `Debug.py` output.

## Data Flow
1. `prepare_bodyslide_workspace()`: Clones `INPUT_MOD_PATH/CalienteTools/BodySlide` into the output mod (with `.dv_old` rollback on failure) and queues `.osp` files into `_WorkOSPs` (completed files move to `_done`). Baselines are read pristine from `INPUT_MOD_PATH`.
2. `ReferenceSliderLibrary`: Loads base mesh, welded extremity boundary rims (wrists, ankles, neck), and `.osd` morph deltas from `REF_BODY_OSP_PATH`.
3. `process_bodyslide_mod()`:
   - **Single-slider pass:** 4-NN normal-compatible binding with rim blending (`alpha`), midline X-crossing guard, rigid translation/mean-push protection for small charms, and cleavage strap relaxation.
   - **Stress-pose calibration:** Multi-pass surface collision against stacked `STRESS_PRESETS`, distributing residual pushout across active sliders (`w >= min_weight`), followed by a final `FinalCheck` sweep across all poses.
4. `update_bodyslide_groups()`: Rebuilds `SliderGroups/*.xml` with `GROUP_PREFIX` while keeping `PRESET_COMPAT_GROUPS` unprefixed so presets remain visible in BodySlide.
5. `auto_enable_mod_in_mo2()`: Atomically updates the active MO2 profile's `modlist.txt` (`BOTTOM`, `BELOW_SOURCE`, or `KEEP`).

## Performance
- `PARALLEL_WORKERS` (Config): 0 = auto, 1 = serial, N = N processes. Work is scheduled per `<SliderSet>`. Sets that share an `.osd` file also run concurrently when every shared `.osd` has a pristine backup in the original mod (their results only depend on that backup): workers log their `.osd` changes and the parent replays them in file order, giving byte-identical files to a serial run. Shared-`.osd` sets without a backup also run concurrently when `SPLIT_UNBACKED_OSD_CHAINS = True` and no two of them share a block (same `.osd` + target name, or same explicit `<Data>` block); the files they read are untouched until the whole group has finished, so each set sees what the serial run would have shown it. Sets that do share a block (or all of them with the flag off) run together in file order in one worker. The end-of-run summary prints per-worker busy time so a serial chain is easy to spot. The parent merges results back into each `.osp` and marks it done once all its sets finish. Each worker loads its own reference body, so RAM scales with worker count.
- Stress calibration skips poses whose sliders are unchanged since their last no-edit calibration, and `FinalCheck` reuses each pose's last measurement while its sliders are unchanged (`run_stress_rounds` / `measure_pose_cached` in `Converter.py`). Results are identical to the plain loops.
- Profiling: pick mode 3 in `DV Tools.bat` (or use `--profile`, or set `PROFILE_FIRST_OSP = True` in Config). It converts one OSP serially into a throwaway `_profile_out` folder (your real converted mod and MO2 are untouched, and the folder is deleted afterwards) and saves `profile_report.txt`. Use `--only-osp` or the filter prompt in mode 3 to pick the OSP.
- `KDTREE_THREADS` (Config) controls KD-tree threading when running serially (-1 = all cores, default; 1 = off); worker processes always use 1. Output is identical either way, so A/B it with the profile mode.
- The reference body loads lazily in the parent, so a fully parallel run doesn't load it twice.
- `WORKER_CACHE_MAX_SHAPES` (Config) caps the per-process shape/NIF caches (oldest dropped first) so RAM stops growing over long runs; results are identical.
- The `.osd`-sharing plan is computed once per run and reused by the scheduler.
- `DEBUG_SPIKE_DIAG` (Config) prints a `[spike]` line per shape whose edges are stretched to a point in a stress pose, naming the worst vertex and the sliders moving it most.
- `STRETCH_LIMIT_RATIO` (Config, 0 = off) relaxes generated slider deltas that would stretch an edge by more than N x its rest length per unit weight (spikes, over-stretched ribbons), before stress calibration. Only offending vertices are smoothed; check the FinalCheck clipping counts when changing it.
- `STRESS_SMOOTH_*` / `STRESS_FEATHER_*` (Config) control how widely the stress-pose push is blended into surrounding cloth (defaults = old hard-coded values). Wider = smoother, less smeared cloth but more growth.
- Worker logs are captured per task and printed when the task finishes, so output appears per group rather than live.

## Critical Invariants (Do NOT remove without regression testing)
- **Pass A normal-inversion guard:** Skin folds can invert morphed normals (`-Y`); rest-normal fallback prevents chest ties from pulling inward.
- **Cleavage `req_clear <= 0.08` (`|x| < 2.2`) & Pass D bilateral pinch:** Prevents ties inside narrow V-cleavages from being forced upward along `+Z`, only pushing forward when morphed breasts enclose both left and right sides.
- **Cleavage strap / bow-knot system** (`_get_cleav_knot_mask`, `_get_cleav_ribbon_mask`, `apply_cleavage_corridor_bridge`, knot/cord/strap handling in `solve_cleavage_bridge`, and knot forward clearance + front-cleavage rescue in `_compute_pushout_vector`): carries the centre bow/string out with the breasts. If it is removed, the bow stays on the chest wall while the cups grow. The conversion log prints `cleavage straps/bow knots detected: ...` per outfit so you can see which shapes it found.
- **Midline X-clamp:** Stops front-chest strap vertices (`|x| < 4.5`) from crossing `X=0` into twisted `><` loops.
- **Extremity flood-fill:** Spreads welded rim zones outward through `d0 > 1.2` so fingers/toes don't bind to thighs or torso.
- **Rigid charm protection:** Keeps small solid ornaments translating intact instead of shearing or warping.