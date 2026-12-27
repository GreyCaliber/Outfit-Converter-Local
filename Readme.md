# Devourment / 3BAv2 BodySlide Outfit Auto-Converter — Reference

**New session?** Start at [AGENT_HANDOFF.md](AGENT_HANDOFF.md). **H9b** is in production (`main`); WS5 runs on `ws5/solver-v2-prototype` (**L7** working experimental baseline, `C4b` comparator; Experiments A and B closed). See [owner review & Path B results](docs/WS5_OWNER_REVIEW.md#experimental-baseline-decision) and [WS5 history](docs/WS5_EXPERIMENT_HISTORY.md).

## 1. Environment & Commands
- **Stack:** Windows, MO2, Python 3.10+ (`numpy`, `scipy`), `io_scene_nifly` (native DLLs in `io_scene_nifly/pyn`). Guide: [User Doc/Usage.txt](User%20Doc/Usage.txt).
- **Tests / golden:** `py -3 -m unittest discover -s tests -v` · `py -3 bench\Bench.py golden check`
- **Bench:** `run --mode fast --zaps active [--preview]` · `sweep [--bases BustierXL,PlusOnBaphomet,WG1.2Only,PlusXLOnly] [--steps 0.1] [--target DIR] [--convert]` · `compare [run_a] [run_b]` · `scan --target "D:\Modlists\JOJ\mods\[NoDelete] DV Bench Preview"`
- **Tools:** `tools\ws4_canary.py --tag <tag> --hypothesis "<text>"` · `tools\update_docs.py` · `Converter.py <mod_or_osp> --only-sliderset <name> --no-mo2 --no-last-run --out <dir>` · `tools\Debug.py shapes <mod_dir> --pose BustierXL --top 10`
- **WS5 cache (~30–55s):** `py -3 tools\ws5_cached.py <probe_run_id> --verify-zaps --trials control` *(or `P18-pipeline`)*
- **Output norm:** Verbose logs to files (`probe.json`, `screening.json`, `conversion.log`); compact console summary only.

## 2. Repository Map

| Area | Source |
| --- | --- |
| Conversion & staging | `Converter.py`, `Config.py`, `DV Tools.bat` |
| Geometry & binding | `MorphEngine.py`, `io_scene_nifly/` |
| Judge & bench | `bench/Metrics.py`, `bench/Bench.py`, `bench/Report.py` |
| Bench data | `.dv_bench/test_pack.json`, visual labels, baselines, goldens, `experiments.jsonl` |
| Maintenance / WS5 | `tools/Tools.py`, `tools/Debug.py`, `tools/ceiling.py`, `tools/ws4_canary.py`, `SolverV2.py`, `tools/ws5_*.py` |

Use `--help` for flags. Config values, thresholds, and tests live in source.

## 3. In-Game Preset Model & Tiers (DO NOT "FIX" STACKING)

WinterWeight (`WW`) **adds** `scale * WG` on top of the active OBody base (`stack_preset_xml` + `stack_scale`). `Converter.resolve_stress_poses` merges `base + stack_scale * WW`:
- **`WinterOnBustier`** (`BustierXL + t*WGXXL1.2`, cal. `t=0.70`): `Breasts` `1.53→3.357` (`t=1: 4.14`), `BreastsSmall` `-1.20→-3.44` (`-4.40`), `BreastsNewSH` `1.30→2.805` (`3.45`), `BreastCenter` `1.00→1.728` (`2.04`).
- **`PlusOnBaphomet`** (`Baphomet Body Plus + t*WGXXL PLUS XL`, cal. `t=0.75`): `Breasts` `1.50→2.3625` (`2.65`), `BreastsSmall` `-0.50→-1.625` (`-2.00`), `BreastsNewSH` `0.50→1.25` (`1.50`), `BreastCenter` `0.00→0.75` (`1.00`).
- **Preserve full signed weights including `>1.0`.** PlusXL injects WG/SSBBW sliders from `REF_BODY_OSP_PATH` (`DevourmentSE - 3BAv2`). Note: `Bench.py validate --preset-xml ...` previews standalone XML, while `--preset WinterOnBustier` previews the stacked pose.

| Tier | Scenario | Rule |
| --- | --- | --- |
| **Tier 1** | `BustierXL + WGXXL1.2` | Clean, no spikes/kinks; gated `0%–100%` WW (`WS2`). |
| **Tier 2** | `Baphomet Body Plus + WGXXL PLUS XL` | Clean/fine; gated `0%–100%` WW (`WS2`). |
| **Tier 3** | `DevourmentBelly`, `BVore` | Passable; edits isolated to `target_sliders`, no Tier 1–2 regressions. |

## 4. Hard Ground Rules & Agent Discipline (`R1`–`R7`)

1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` must pass `Bench.py golden check` byte-for-byte unless explicitly changing solver behavior (`G6`).
2. **R2 (Single Engine Writer):** Edit `MorphEngine.py`/`Converter.py` only in workstreams targeting solver behavior (`WS4`, `WS5`).
3. **R3 (Judge Isolation):** `Metrics.py` imports only `numpy`, `scipy`, and stdlib.
4. **R4 (Referee Principle):** "Improved" requires Compare v2 with zero regressions on passing controls.
5. **R5 (Human Exclusivity):** Only owner runs `accept --human-confirm`, `golden record --human-confirm`, edits Hard List, or flips behavior flags.
6. **R6 (Read-Only Originals):** Never modify original mod folders; write strictly under `.dv_bench\runs\<run_id>\`.
7. **R7 (Critical Invariants):** Preserve Section 5 invariants.
8. **Discipline:** One hypothesis/run; log to `.dv_bench\experiments.jsonl`; never mix judge and solver edits; canary first (`Blades` + `Steel Pauldron`); no coordinate/box special cases without attribution; no default OBJ dumps.

**Human Gates:** `G1` Budget caps | `G2` Accept baseline | `G3` Hard List | `G4` WP10 default | `G5` Per-outfit overrides | `G6` Golden-hash changes | `G7` `ENABLE_COARSE_STRETCH_FIX` default | `G8` Preview refresh | `G9` Visibility floor sign-off.

## 5. Solver Data Flow & Critical Geometry Invariants

1. `prepare_bodyslide_workspace()` clones BodySlide into `[NoDelete] DV <Mod>` from pristine `ShapeData`.
2. `ReferenceSliderLibrary` loads reference mesh, welded extremity rims, and `.osd` deltas.
3. `process_bodyslide_mod()` per `SliderSet`: single-slider pass (4-NN/barycentric binding + rim blend, `single_clearance = min(raw_single, base_cap)`, `disp_thresh = 0.10`, harmonic cleavage bridge, midline X-clamp, rigid charm protection, `STRETCH_LIMIT_RATIO`), then 2-round stress calibration against `STRESS_PRESETS` (`w >= min_weight`, `pose_ver`/`pose_seen` cache, `limit_pose_stretch` + re-cal, `FinalCheck`).

**Critical Invariants (`R7`):**
- **Pass A normal-inversion guard:** Rest-normal fallback if skin folds invert morphed normals (`-Y`).
- **Cleavage `req_clear <= 0.08` (`|x|<2.2`) & Pass D bilateral pinch:** Only push forward when both breasts enclose the point.
- **Harmonic cleavage strap & bow-knot system** (`_get_cleav_knot_mask`, `_get_cleav_bridge_components`, `apply_cleavage_corridor_bridge`, `solve_cleavage_bridge`): bridges horizontal straps, moves center bows/strings (`<=125v`, `|x|<=1.8`) rigidly (`KNOT_MAX_FORWARD`), bridges lower-cup seams, preserves pushout (`preserve_push=True` incl. `cup_bridge`/`cord_m`).
- **Midline X-clamp & inward exemption** (`_classify_ref_slider`): prevents `|x|<4.5` crossing `X=0` outward; exempts `BreastsSmall*`, `BreastsTogether`, bridges, knots, ribbons, crossing wraps.
- **Tucked Undergarment Principle (`Blades/B1`):** Never bridge/push tucked glute/crease undergarments out across the cleft.
- **Cross-region overhang:** Bounded by `base_off_cap` (`_query_surface_penetration`) and separated into `pen_overhang` (`overhang_dz=8.0` in `Metrics.py`).
- **Extremity flood-fill & rigid charms:** Propagates welded rim zones (`d0>1.2`); translates small/closed islands rigidly without shear.

## 6. Status

H9b (`ac79f3`) stays in production on `main` and **Judge `1.4`** stays frozen. On `ws5/solver-v2-prototype`, **L7** (opt-in Path B1 `ws5_path_b_20261227_063506_235_p32856`, `49/49` verified disk/block parity, `0` fallbacks, `0` new confirmed clips) is the working experimental baseline with **C4b** kept as comparator. Production adoption remains blocked on the strict `1.5 GB` peak RSS gate (`1,637.5 MB` observed), determinism/runtime checks, in-game smoke tests, and owner approval. See [AGENT_HANDOFF.md](AGENT_HANDOFF.md) and [docs/WS5_OWNER_REVIEW.md](docs/WS5_OWNER_REVIEW.md).
