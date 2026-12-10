Devourment / 3BAv2 BodySlide Auto-Converter — Technical Reference

Environment & Tests

  - Python 3.10+ (numpy, scipy), io_scene_nifly (+ native DLLs in
    io_scene_nifly/pyn), Windows + MO2.
  - Tests: py -3 -m unittest discover -s tests -v
  - Golden check: py -3 Bench.py golden check

Repo Map

| File                         | Role                                                                                                                                                                                                                     |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `Config.py`                  | Paths, MO2 config, keyword filters, tolerances (`PENETRATION_MARGIN=0.46`, `SINGLE_SLIDER_MARGIN=0.06`, `STRETCH_LIMIT_RATIO=1.8`, `ENABLE_COARSE_STRETCH_FIX=False`, `ENABLE_CLOSED_CHARM_FIX=True`), `STRESS_PRESETS`. |
| `Converter.py`               | Workspace staging (`_WorkOSPs`/`_done`, `.dv_old` rollback), parallel `SliderSet` scheduling, 2-round stress calibration + `FinalCheck`, `SliderGroups` rebuild, MO2 `modlist.txt` update.                               |
| `MorphEngine.py`             | NIF/OSD I/O, `ReferenceSliderLibrary`, `MorphConformEngine` (4-NN/barycentric binding, pushout passes, harmonic cleavage strap bridge, midline X-clamp, rigid charms, stretch limiters).                                 |
| `Metrics.py`                 | **Independent geometry judge** (`JUDGE_VERSION="1.1"`). Pure `numpy`/`scipy` only. Chunked (`4096`) signed-distance queries, rest-state oracle, confirmed vs suspect, spikes, distortion, body poke.                     |
| `Report.py`                  | Pure stdlib + `Config`. SHA-256 fingerprints (`engine`, `config`\+`STRESS_PRESETS`, `inputs`, `judge`), stable finding IDs, \<=60-line summaries & Compare v2 gates, `experiments.jsonl`.                                |
| `Bench.py`                   | Isolated test-pack runner (`run`, `scan`, `compare`, `accept`, `add`, `prune`, `validate`, `golden`). Working state in `.dv_bench/`.                                                                                     |
| `Tools.py`                   | Maintenance CLI (`clean-groups`, `reconvert`, `deploy-followers`, `slidersets`). Imports `Converter` lazily only for `reconvert`.                                                                                        |
| `Debug.py`                   | `shapes` distortion ranking & per-outfit probes (`list`, `t3`, `shape`, `trace`, `visual`, `clamp`).                                                                                                                     |
| `Common.py`                  | Lightweight stdlib helpers (`parse_xml_safe`, `clean_path_arg`, `save_last_run`/`load_last_run`).                                                                                                                        |
| `DV Tools.bat` / `pasta.bat` | Interactive Windows launcher / parallel command runner (max 4 workers).                                                                                                                                                  |

Hard Ground Rules

1.  R1 (No Silent Drift): Changes to MorphEngine.py, Converter.py, or
    result-affecting Config.py values must pass py -3 Bench.py golden check
    byte-for-byte unless explicitly changing solver behavior (Gate G6).
2.  R2 (Single Engine Writer): Edit MorphEngine.py/Converter.py only when a task
    explicitly targets solver behavior.
3.  R3 (Judge Isolation): Metrics.py must never import MorphEngine, Converter,
    Config, or pynifly.
4.  R4 (Referee Principle): "Improved" claims require a Compare v2 table showing
    no regressions on passing controls.
5.  R5 (Human Exclusivity): Only the owner accepts baselines (Bench.py accept
    --human-confirm), edits the Hard List, or flips behavior flags.
6.  R6 (Read-Only Originals): Never modify original mod folders; bench runs
    write strictly under .dv_bench/runs/<run_id>/.
7.  R7 (Critical Invariants): Preserve all geometry invariants listed below.

Solver Data Flow & Scheduling

1.  prepare_bodyslide_workspace() clones BodySlide into [NoDelete] DV <Mod>
    (reading pristine baselines from original ShapeData).
2.  ReferenceSliderLibrary loads reference base mesh, welded extremity rims
    (wrists, ankles, neck), and .osd morph deltas.
3.  process_bodyslide_mod() runs per-SliderSet:
      - Single-slider pass: 4-NN/barycentric binding with rim blending, cleavage
        bridge, midline X-clamp, rigid charm protection, STRETCH_LIMIT_RATIO
        relaxation.
      - Stress calibration: 2-round stacked collision against STRESS_PRESETS,
        distributing residual pushout across active sliders (w >= min_weight),
        skipping poses whose sliders did not change (pose_ver/pose_seen), then
        FinalCheck.
4.  Parallelism: Scheduled per SliderSet. Sets sharing an .osd run concurrently
    via logged op-replay when backed by original .osd, or when unbacked with
    SPLIT_UNBACKED_OSD_CHAINS=True and disjoint blocks; otherwise chained
    serially. Reference body loads lazily in parent; per-worker caches cap at
    WORKER_CACHE_MAX_SHAPES.

Critical Geometry Invariants

  - Pass A normal-inversion guard: Falls back to rest normals if skin folds
    invert morphed normals (-Y).
  - Cleavage req_clear <= 0.08 (|x| < 2.2) & Pass D bilateral pinch: Stops
    narrow V-cleavage ties from being pushed +Z; only pushes forward when left &
    right breasts enclose the point.
  - Harmonic cleavage strap & bow-knot system (_get_cleav_knot_mask,
    _get_cleav_bridge_components, apply_cleavage_corridor_bridge,
    solve_cleavage_bridge, knot/front-cleavage rescue): Harmonically bridges
    narrow horizontal chest straps across breasts, carries center bows/strings
    (<=125v, |x|<=1.8) forward (KNOT_MAX_FORWARD) attached to straps/anchors
    instead of pinning them to the chest wall, and bridges lower-cup seams on
    cuirasses.
  - Midline X-clamp & Inward Slider Exemption: Prevents front-chest strap verts
    (|x| < 4.5) from crossing X=0 during outward expansion, while exempting
    inward/shrink sliders (BreastsSmall*, BreastsTogether), bridges, knots,
    ribbons, and crossing wraps from one-sided clamping.
  - Extremity flood-fill: Propagates welded rim zones outward (d0 > 1.2) so
    extremities don't bind to torso/thighs.
  - Rigid charm protection: Translates small islands
    (RIGID_CHARM_MAX_VERTS/EXTENT; closed watertight islands via
    ENABLE_CLOSED_CHARM_FIX) rigidly without shear.

Judge (Metrics.py) & Compare v2 (Report.py)

  - Rest-state oracle: Verts with signed_dist >= -0.05 at rest must remain
    outside; inner linings/embedded bases are excluded.
  - Confirmed vs Suspect: Penetration (signed_dist < -0.001) is confirmed if
    nearby candidate triangles agree on sign, suspect if competing normals
    disagree (armpits, notches, cleavage). Gates evaluate confirmed.
  - Spikes: Vertex i is a spike iff neighbor displacement deviation \ge 3.0 AND
    \ge 2 incident edges have posed length > 4.0 and
    > 3.0 \times \max(\text{rest}, 0.25).
  - Helper shapes: Patterns in ignore_shape_patterns (coll_*, VirtualGround) are
    excluded from scoring and preview builds.
  - Compare v2 gates:
      - Permanent presets: Regresses if \Delta\text{conf} \ge \max(3, 5\%),
        \Delta\text{tris} \ge \max(3, 5\%), \Delta\text{pen\_max} \ge 0.25,
        \Delta\text{crush} \ge \max(2, 10\%), any new spike, or missing baseline
        shape (MISS). Smaller shifts = DRIFT.
      - Temporary presets (DevourmentBelly, BVore): Caps (BVore: 5.0 / 13%,
        DevourmentBelly: 20.0 / 29%) + ratchet (> max(3, 10%) or > 0.5 depth);
        zero new spikes (legacy edge_proxy <= 20.0 if spike_verts absent).

Canaries, Roadmap & Human Gates

  - Hard List: Empty (Queen Marika's Dress is currently the WP20
    judge-validation canary).
  - Canaries:
      - Deep clip: Steel Pauldron / Abs 7 (~14.8d, ~27%)
      - Broad shallow clip: Blades / B2 Front (~48%, <1.0d)
      - Spike: Blades / T1 Right
      - Crush: farmclothes01 / torso_0 (~94 tris)
      - Smear: wench 00CT77 / WenchSkirtTrim (~45%)
      - Coarse strap: Imperial Light / T1-strap
      - Rigid plate: Nord Plate / Abs 1
      - Passing controls: Nord Plate / T1 buckles, T2 buttons, T3 plate left
  - Done WPs: WP0–WP5, WP12–WP17, WP19. Phases 1–3 of solver redesign complete.
  - Active / Remaining WPs:
      - WP20 (Active): Judge validation via Bench.py validate (resolve eye-clean
        vs judge-flagged cases like Queen Marika's Dress).
      - WP18: Investigate ENABLE_COARSE_STRETCH_FIX curve regressions & low-poly
        strap shelves (Imperial Light / T1-strap).
      - Phase 4 (Next): Baseline acceptance (Bench.py accept --human-confirm) &
        golden hash refresh (Bench.py golden record --human-confirm).
      - WP6: Read-only per-vertex exclusion reason hook in MorphConformEngine.
      - WP7: Forced-fix trial & queue.md budget prioritization.
      - WP8: Sweep.py one-at-a-time sensitivity sweeps.
      - WP9: Per-outfit config overrides.
      - WP10: Optional convergence / last-resort cleanup loop (default off; Gate
        G4).
      - WP11: Synthetic sphere/shell ReferenceSliderLibrary test harness.
  - Human Gates: G1 Final budget caps | G2 Accept baseline | G3 Hard List edits
    | G4 WP10 default | G5 Per-outfit overrides | G6 Golden-hash-changing code |
    G7 ENABLE_COARSE_STRETCH_FIX default (False) | G8 Preview refresh behavior
    (opt-in --preview) | G9 Post-WP20 visibility floor & threshold sign-off.

Ablation Findings & Root-Cause Summary (Dec 9 2026)

Summary

Test-pack ablations (AblatePack.bat, 220 grouped shapes, fast mode) plus visual
inspection demonstrated that most spikes and cleavage/rim artifacts originally
stemmed from single-slider 1x binding/clamping discontinuities and
coordinate-box cleavage cutoffs, which were subsequently amplified by extreme
preset multipliers (200%–440%, down to -440%).

Phases 1–3 resolved preset cross-baking, isolated shrink/midline sliders,
smoothed 1x outliers, eliminated artificial fallback pushouts on low-weight
whole-body sliders (SSBBW*), and replaced hard coordinate box clamping with
topology-aware harmonic strap bridging.

Progress Numbers (Permanent Presets)

| Mode / Milestone                                      | Shapes (Clean / Clip) | Conf (`maxD`)    | Spikes | Crush | MaxEdge |
| ----------------------------------------------------- | --------------------: | ---------------: | -----: | ----: | ------: |
| **Baseline (Pre-Redesign)**                           | 220 (4 / 203)         | 18,516 (`14.98`) | 3,810  | 1,886 | 42.5    |
| **Phase 1 (Preset Clean & FB Isolation)**             | 220 (7 / 197)         | 16,395 (`11.63`) | 3,096  | 1,954 | 31.8    |
| **Phase 2 & 3 (Binding, Harmonic Bridge, Alignment)** | 220 (8 / 198)         | 16,641 (`11.18`) | 2,759  | 1,995 | 28.9    |

  - Spikes: Reduced from 3,810 -> 2,759 (-1,051 spikes, -27.6% reduction vs
    baseline).
  - MaxEdge Stretch: Cut from 42.5 -> 28.9 (-13.6 units, -32.0% reduction).
  - Confirmed Depth (maxD): Cut from 14.98 -> 11.18.
  - Cleavage Straps & Beads: Nord Plate / T5 strings clipping dropped from
    44@1.45 to 0@0.03 (0.0% conf), eliminating the downward \/ M-kink and 90°
    stair-steps across the chest.
  - Plus XL Coverage: Wench dress 4 and Steel Pauldron breast/hip clipping on
    extreme Plus XL resolved by aligning primary drivers (Breasts,
    BreastGravity2, Hips, ChubbyLegs, Back, BigTorso) to PlusOnBaphomet.

Confirmed Structural Fixes Applied

1.  Preset Architecture & Cross-Baking (Config.py, Converter.py):
      - Replaced 9 overlapping presets with 5 clean orthogonal tiers (BustierXL,
        WinterOnBustier, PlusOnBaphomet, DevourmentBelly, BVore).
      - Removed or eligible fallback on chest_fb, preventing unaligned chest
        collisions from corrupting leg and abs sliders.
      - Configured PlusOnBaphomet with primary drivers (Breasts, BreastGravity2,
        Hips, ChubbyLegs, Back, BigTorso) alongside SSBBW* to prevent
        under-calibration on plus-size bodies.
2.  Directional Alignment & Low-Weight Protection (MorphEngine.py):
      - Removed artificial a_mat = max(a_mat, 0.12 * m_use) fallback in
        calibrate_stacked_stress_pose.
      - Bound pushouts strictly to sliders demonstrating directional alignment
        along r_hat, preventing unaligned back/torso collisions from dumping
        into low-weight sliders (SSBBW* at w \approx 0.26\text{--}0.39) where
        1/w division previously created 3x–4x needle spikes.
      - Added low-weight delta-add clamping (|\Delta| \le 2.5) for w < 0.50.
3.  Harmonic Strap Bridging & Inward-Slider Isolation (MorphEngine.py):
      - Replaced hard spatial box clamping in apply_cleavage_corridor_bridge
        with mesh-connectivity harmonic Laplacian bridging
        (_get_cleav_bridge_components) across narrow horizontal chest straps
        (|x| < 2.6, Z\text{-span} \le 4.5\text{u}).
      - Anchored center bow knots (knot_m) directly to adjacent bridging straps
        when within 1.5 units, preventing bead misalignments.
      - Added _classify_ref_slider to detect inward/shrink sliders
        (BreastsSmall*, BreastsTogether), exempting them from one-sided X=0
        clamps that previously inverted into outward spikes under negative
        preset multipliers.
      - Preserved cup_bridge lower-cup seam bridging for cuirasses (Blades / T4,
        Nordic Carved / T3).
4.  1x Single-Slider Outlier Smoothing (MorphEngine.py):
      - Added _smooth_delta_outliers on newly transported base deltas to prevent
        sub-3.5u 1x binding jumps from scaling into 10u+ spikes when multiplied
        by extreme presets.
