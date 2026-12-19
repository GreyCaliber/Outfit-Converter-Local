# DV Outfit Converter: Agent Execution Plan

Audience: AI coding agent. Owner: human maintainer. Current checkpoint: [AGENT_HANDOFF.md](AGENT_HANDOFF.md).
Prerequisites: Read `Readme.md` completely first (`R1`–`R7`, preset stacking model, solver invariants, and current state live there and win on any conflict).

## 0. Code Edit & Execution Protocol

CODE EDIT FORMAT RULE:
Prefer direct GitHub commits on the experimental branch; the owner uses GitHub Desktop and runs native asset tests locally. Do not merge into main or alter accepted baselines without approval. When manual code changes are requested, give exact `Replace:` / `With:` blocks anchored by verbatim start and end lines from the file (never partial descriptions like "at the call site" or "inside function X"). Every `With:` block must be complete, copy-paste ready for the exact span of the `Replace:` block—including all closing parentheses, brackets, and trailing boundary lines—with no omitted code (`...`) inside the replacement span.

- Execute workstreams (`WS0`–`WS7`) in order; do not start the next WS until the current acceptance criteria are met and reported unless the owner says otherwise.
- **Branch:** Active WS5 branch is `solver` *(older links cite `ws5/solver-v2-prototype`)*. Retain H9b on `main`.
- **Experiment log:** Append native/milestone runs to `.dv_bench\experiments.jsonl` via `Report.append_experiment` (run id, WS/step id, 1-sentence hypothesis, files changed, commands, fingerprint summary, key deltas including `body_poke`, per-shape regressions, verdict). Fast `ws5_cached_*` screens are tracked in `docs/WS5_EXPERIMENT_HISTORY.md`. Never delete experiment history.
- **Runtime, output & artifact rule:** Write verbose logs/details to files (`probe.json`, `screening.json`, `conversion.log`); keep console output to a **compact table or small summary block** (no scrolling dumps). Routine runs/sweeps/ablations must not export OBJs or large artifacts (`--export-obj` is opt-in per named shape only). Report runtime of every new command/mode and flag anything adding `>10%` to a run.
- **Canaries:** `Blades` (`B1`, `G1`, `Tas1`, `T4`), `Steel Pauldron / Breastplate (Bouncy)`, `Wench dress 4` (`WenchChest`, `WenchSkirtTrans`), `Imperial Light` (`T1-strap`, `Skirt`, `Gorget`, `Cloak-main`), `Nordic Carved`, `Queen Marika's Dress` (clean control).

---

## 1. Goals & Owner Decisions

1. **Trustworthy judge:** Judge numbers and `Compare v2` gates must match human visual observation in BodySlide (including coarse-face `body_poke` and collar-stretch tears).
2. **Continuous WW sweep:** Test `base + t * WW` for `t = 0.0..1.0` in `0.1` steps on both stacked bases (`BustierXL` Tier 1, `PlusOnBaphomet` Tier 2).
3. **Finish Phase 4 (`WS4`) & evaluate `SolverV2` (`WS5`):** Measure whether a flag-gated constrained solve outperforms the pass cascade.

**Owner Decisions (Locked):**
1. **WW Gate:** `0%`–`100%` (`0.1` steps) on both stacked bases is a hard pass/fail gate. Slider values `> 1.0` (e.g. `Breasts ~4.5` at `100%`) are real in-game and never clamped/excused. Where clean at `100%` conflicts with tight fit at `~70%`, clean at `100%` wins `~90%` of the time; owner decides edge cases from reported numbers (`float_n`, depth) and requests OBJs only if needed. `WWOnly` is diagnostic only (flagged, not failed).
2. **Baseline:** Owner re-accepts baseline after `WS1` (judge `1.3` rescore of current converted output); legacy baseline stays as comparator. Until re-acceptance, no-worse-than uses the better of accepted baseline and the `WS0` earlier-build reference.
3. **Acceptable Clipping:** Shapes labeled `fixable` by `WS3` must be clean in Tiers 1–2 (`fixable` is default). `mesh-limited` shapes are listed separately and held to no-worse-than-reference. Only the owner edits the Hard List (`G3`).
4. **Solver Budget:** `WS5` runtime `<= 2x` current solver and memory soft target `~1.5 GB` per worker (owner permits higher when justified; report peak RSS).
5. **BVore (`WS7`):** Handled in two stages, edits strictly limited to `BVoreL` / `BVoreR`, caps kept at depth `5.0` and `13%` of contact vertices.

---

## 2. Workstreams

### WS0. Audit and Reconcile (COMPLETED)
- Verified baseline state, preset weights, and solver invariants. `ENABLE_COARSE_STRETCH_FIX = False` kept in `Config.py`. Golden check passed.

### WS1. Judge Calibration (COMPLETED — updated to 1.4)
- `JUDGE_VERSION = "1.4"` (started at `1.3`). Adaptive barycentric triangle sampling (`<= 1.5u`), `compute_folds` (`min_dev = 0.75`), `_body_poke_mask` `overhang_dz = 8.0`, `outer_cloth_verts` inward-lining exclusion, and Compare v2 gates for `Poke`, `OvHg`, `Fold`, and `worst_edge_stretch`.
- 18 human-rated shapes in `visual_labels.json`: **`ClipAgree: 11/18 | DistortAgree: 11/18`** (pre-`1.4` baseline).
- Unit tests pass. Fast run `20261212_205018_645_p1296` (`fp=b568098ab2df`) recorded.

### WS2. Continuous Weight Sweep (COMPLETED)
- `Bench.py sweep` implemented and verified across `t = 0.0..1.0` (`0.1` steps) on `BustierXL`, `PlusOnBaphomet`, `WG1.2Only`, and `PlusXLOnly`.
- Determinism verified on consecutive runs. Gated run `sweep_20261212_214958_812_p24760` (582.2s, `fp=bfe5bcaff704`) established baseline sweep scorecard.

### WS3. Feasibility Ceiling (COMPLETED)
**Goal:** Separate fixable failures from true mesh-limited geometry without altering solver behavior.
- **Command / Script:** `py -3 tools\ceiling.py [--sweep-run <id>] [--target <mod>] [--threshold <stretch_ratio>]`
- **Specification:**
  1. For each shape and sweep pose (or each worst-case pose from WS2), solve an unconstrained per-vertex outward push along `bound_rest_norm` (capped at `12.0u`) driven until **both vertices and adaptive triangle face samples** clear `PENETRATION_MARGIN` (`0.46u`).
  2. Score the unconstrained result with `Metrics.py`.
  3. Classify each shape-pose:
     - `fixable`: Clears `margin` with acceptable edge stretch (`worst_edge_stretch <= 4.0`) and no mesh self-inversion.
     - `mesh-limited`: Clearing `margin` forces edge stretch `> 4.0` or causes severe distortion/tearing due to coarse mesh resolution or low vertex density.
     - `needs-geometry`: Cannot clear skin without extreme distortion (>12u push or normal inversion).
  4. Write `.dv_bench\ceiling_latest.txt`/`.json` and surface the proposed label in Bench summary (`fixable` is default; owner confirms Hard List `G3`).
- The ceiling probe lives outside `MorphEngine.py`. The owner reviews at least five spot-checked shapes before confirming labels. Run `ws3_ceiling_20261213_194756` took 742.3 s across 47 grouped shapes (fingerprint `ac728dbc1a25`), with 4 fixable, 10 mesh-limited, and 33 needing geometry changes.

### WS4. Phase 4 Completion (`MorphEngine.py`, Gate G6 — one hypothesis per run) (CLOSED WITH OPEN ISSUES — OWNER APPROVED DEFERRAL)
**Goal:** Close remaining solver gaps (including `t = 1.0` sweep alignment and BodySlide-confirmed coarse/collar bugs).
- **Landed & Verified (0 regressions):**
  - Removed duplicate unfiltered Pass C loop in `_compute_pushout_vector` (`ws4_h0`).
  - Added inverted-normal guard (`inv_n`) in `_transport_binding_delta`.
  - Restricted Case 2 vertical strap `ramp_m` in `apply_cleavage_corridor_bridge` to front torso (`armor_verts[:, 1] >= 1.5`) (`ws4_h8_ramp_front`).
  - Guarded Case 4 `cord_m` with `(is_rib or (isl_size <= 160 and float(rz_full.max()) >= 92.5))` (`ws4_h9b_cord_z_guard`, `fp=5f532ce1a946`, fixes `Abs 3 Upper` `v239` tear cleanly).
- **Evaluated & Reverted:**
  - H1–H5, H7, H9, and `ws4_h10_single_tube_smooth` (gating couples + un-restored push smoothing; 4 better, 26 regressions).
  - H11 (`ws4_h11_outlier_inward_guard_20261216_075518_538_p30336`): clamped smoothing floor at `base_signed` (`0.8..3.5u`), cutting global totals (`Conf -29`, `Poke -138`, `Spikes -47`, `Crush -2`), but regressed `Spk` on 15+ shapes (`Reg: 24`) because loose armor plates were blocked from relaxing transport outliers toward neighbors.
  - **H11b (rejected):** isolated skin-clearance guard on exact H9b spike limiter, `ws4_h11b_isolated_verified_20261216_110321_779_p3572` (`fp=8c48db2c3ecb`, engine `536d96`), 23/35 regressed (21 mixed, 2 worse), 0 better; Conf 2132→2119, Poke 3335→3303, Spikes 466→377, Fold 2355→2362, Crush 247→244; 1/35 sweep-clean; conversion 499.9s, scoring 239.3s. Earlier `fc28b464f74a` runs changed the spike limiter too and are not isolated. Archive branch `ws4/isolate-h11b-skin-floor` retains the implementation and dedicated tests. Restored exact H9b engine (`ac79f3`) on main; do not repeat H11b variants.
  - H12/H12b/H12c (`ws4_h12b_lps_retry`, `ws4_h12c_guarded_lps`): post-stress `_limit_pose_spikes` retries in `calibrate_stacked_stress_pose`; mutating shared sliders inside one pose inevitably regressed other intermediate `t` steps and orthogonal poses (`Reg: 10..23`). Reverted cleanly to H9b.
- **Active Diagnostic Insights:**
  - `Pass T` underside coupling investigation: `Pass T` hardcodes `0.03u` clearance on every single slider; 40–80 sliders constructively stack `1.0–2.5u` of artificial push onto inner walls (`B2` 61 spikes, `Abs 3 Upper` 36 spikes, `B4` 1.73u max depth). Gating Pass T off (`PT_OFF`) or using net penetration (`NET_ONLY`) cleans `S1L` (`3->0`) and slashes `B2`/`B4` distortion, but reveals latent `needs-geometry` pokes on sparse overhanging straps (`T1-strap`).
  - Pre-stress Cleavage Canyon Spikes: `Breastplate (Bouncy)` already has 151 spikes (`max=15.2u` at `v391`/`v389`) in `0_PreStress` before stress calibration even runs, because `Breasts`/`BreastsNewSH`/`BreastGravity2` pull the center sternum `-Y` into the cleavage canyon while the cups expand `+Y`.
  - Coarse-mesh oversmoothing on `Tas 1 back` v148 at `SSBBW3` pulled the corner from +1.19u clearance to −1.11u. Sparse long edges blocked feathering.
  - Imperial Light Skirt had 112 of 150 back-poke witnesses on dense 1.73u triangles at PlusOnBaphomet. This remains deferred.
  - [Original H12 probe logs](public/assets/aistudio/) capture the archived Steel Pauldron diagnostics.
- **Closed and deferred targets:**
  1. **H11b:** closed, rejected. H9b remains the working baseline. Owner approved deferring remaining H12/H13 targets to WS5 on 2026-12-16.
  2. **H12 (Cleavage Canyon Bridge & Breastplate Pass C Mitigation — DEFERRED):** Address Case 3 cleavage bridge height limit (`cm_z.max() <= 98.0`) and Pass C `v437` (`+4.1u`) corner spike on `PlusOnBaphomet`.
  3. **H13 (Collar Rim Smoothing — DEFERRED):** Smooth the hard `can_push=False` cutoff at `z > z_max - 5.0` / `NECK` rim for `Imperial Medium / Gorget` & `Blades / G1`.
- **Acceptance:** Each accepted H improves targets without regressing passing controls or lowering any sweep first-failure `t` against H9b baseline (`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`).

### WS5. Constrained-Solve Prototype (`SolverV2.py`, planned `SOLVER_V2 = False`) (IN PROGRESS)
- **Stage A1 (implemented, isolated):** `SolverV2.py` projects existing per-slider, per-vertex XYZ corrections jointly across linearized vertex and barycentric sample constraints. Signed pose weights remain unchanged; explicit editable masks, local vector-norm caps ≤2u, tucked target rule and per-row feasibility checks; deterministic bounded iterations return no adjustment on failure. 11 synthetic tests pass; total suite 56 passes with native NIF import stub. Synthetic 22-pose / 12-slider / 256-vertex run: 5,632 rows, 1 sweep, 0.190s, linearized residual ≈2.22e-16. This is not measured asset runtime or geometry acceptance.
- **Stage A2 (shadow experiments, in progress).** P16a verified replay caches for four shapes (Gorget, Blades T4, Steel, Cloak-main) with byte and 27-guard parity. **P18j** produced a single shared 44-slider solution for Gorget that passed fresh native shadow validation (27/27, zero clipping/spikes, peak `2.9999u`).
- **Owner visual verdict (2026-12-18).** In Outfit Studio, `Gorget_P18j_NATIVE_SHADOW` **visually fixed PlusOn clipping**, confirming downstream clearance works. However, **Winter remained heavily stretched vertically** (smeared center panel, elongated rivets, asymmetric bottom tips)—tolerable, not great—because P18j gated distortion only as `<= H9b` and inherited H9b’s stress-stage elongation (76% of Winter@1 worst-edge growth added by the first Winter and Plus calls).
- **Current checkpoint & priority.** Blades T4, Gorget, Steel, and Cloak-main replay caches all verified. **P19a–P19g** (`tools/ws5_stress_redistribution.py`) confirmed H9b’s per-vertex `a_mat` routing drives stress-stage folds/stretch on 4/4 shapes (`P19a`/`P19f` cut `fold_tris` `-844` to `-1,109`, `pen_tris` `-634` to `-637`, `stretch_edges` `-215` to `-556`; `P19b` `smooth_a8` barely helped). Remaining gap is cross-group leak (`Tier3:BVore` `pen_max` on Steel, `PlusOnBaphomet@1` stretch on Gorget). **`P19h` (`region_w`)** is implemented (`py_compile`-checked) and ready to run on Windows. See [AGENT_HANDOFF.md](AGENT_HANDOFF.md) and [WS5 history](docs/WS5_EXPERIMENT_HISTORY.md).
- **Rewrite decision.** Use a paired shadow experiment to verify an implicated stage before deciding what to replace. Keep full signed OBody + WinterWeight stacking as the test load and preserve all R7 protections.
- **Owner update (2026-12-16):** 1.5 GB RSS per worker is a soft target, not a hard rejection criterion. Track peak RSS and worker scalability; runtime/quality/adoption gates unchanged.

#### Remaining WS5 stages

| Stage | Status and next deliverable |
| --- | --- |
| **P19 stress redistribution (TOP PRIORITY)** | **In progress (`P19a–P19g` done; `P19h` ready).** Run `P19h` (`region_w`, smooth anatomical-group `uniform_w`) across all 4 caches + `ws5_p19_inspect.py` on Steel `P19f` `pen_max`, then visually preview the best P19 rule on Gorget/Blades in Outfit Studio. |
| **P17 upstream geometry feasibility** | Secondary. Run a quick Steel diagnostic (`3BBB` vs `3BBB-NoBoobPhysics` overlap; whether P17i’s 260 `0.001087u` shortfall rows affect any Judge 1.4 score). Spot-check whether Cloak-main’s `0.009–0.081u` Z-extremity hits matter visually. |
| **P18 pipeline consolidation** | Gorget P18j is complete as a feasibility/positive control (PlusOn visually fixed). Before P20, collapse the 10-stage chained flags in `ws5_cached.py`/`ws5_slider_fit.py` and Gorget-only hardcoding in `ws5_native_slider_shadow.py` into one shape-agnostic pipeline, and add an absolute stretch check alongside `<= H9b`. |
| **P16c matched-sample diagnostics** | Optional / advisory. Reusable report for matched sample depths across a pose panel alongside Judge 1.4. |
| **P20 cross-outfit and pack validation** | Open. Test Steel, Blades, Gorget, Cloak-main, Queen Marika (clean control), and a WS3 `fixable` shape before pack validation. Report Compare v2 results, determinism, peak RSS, runtime, and owner visual sign-off. |
| **Production decision** | Pending pack evidence and owner approval. Evaluate global adoption, per-shape fallback, or retaining H9b. |

**Goal.** Test whether a joint multi-pose constrained optimization outperforms the sequential pass cascade.
- **Design & Safeguards:**
  - Flag-gated in `Converter.py` (`Config.SOLVER_V2 = False` default; zero impact when off). Reuses `MorphEngine` binding, transport, topology, charms, knots, and seam sync; writes through existing `osd_ops` path; falls back per-shape on failure/regression.
  - **Scalability (soft target `<= 1.5 GB`/worker, `<= 2x` runtime):** Restrict solve to active sweep sliders (`~10–15`) + vertices near constraint violations (with 2-ring neighborhood), or decouple per-vertex multi-pose QP from global Laplacian/strain smoothing via 2–3 ADMM / alternating-projection outer iterations.
  - **Constraints:** Across sweep poses (`t = 0.0..1.0` on each base + Tier 3), constrain vertices and adaptive coarse-face samples using `rest_sd` when tucked (`rest_sd < -0.05`, preserving `R7`) and `binding["target_clearance"]` when `rest_sd >= -0.05` (not `min(rest_sd, margin)`). Preserve hard equalities (charms, rims, seams, knots), midline X-clamp with inward exemption, `apply_cleavage_corridor_bridge`, and `_get_tube_couples`. Deterministic ordering/seeds.
- **Steps:** Canary on `Breastplate (Bouncy)` -> full canary list -> full pack via `tools\ablate.py` (`ablate_v2_`), reporting runtime & memory vs. current solver.
- **Acceptance for adoption (owner decides):** Zero passing-control or Tier 1 regressions; equal/later first-failure `t` on `>= 90%` of shapes; `>= 30%` fewer shapes with any confirmed pen or spike across sweep; within budget; deterministic across two runs.

### WS6. Housekeeping (Separate Low-Risk PRs, Golden-Identical)
1. Move Python embedded in `AblatePack.bat` into `tools\ablate.py` (fix stale labels: `HyperBody-Only` = first preset only; `No-Cleavage-Bridge` = bypass `apply_cleavage_corridor_bridge` only).
2. Add a single rolling `.dv_bench\status.md` (auto-updated by `Bench.py`/`Report.py` on `run`/`scan`/`compare`/`validate`/`sweep`/`ablate`) so all latest metrics, golden status, and recent `experiments.jsonl` live in one file.
3. Fix `Common.clean_path_arg` so drive roots like `D:\` aren't stripped to `D:`.
4. Add gitignored `Config_local.py` for machine paths; remove absolute paths from committed `Config.py`.
5. Set `DEBUG_SPIKE_DIAG = False` by default.
6. Verify `.gitignore` includes `.dv_bench/ablate_latest.txt` and narrows `*.obj` if needed.
7. Consider profiling with stress ON in `DV Tools.bat` mode 3.
8. Sync `Readme.md` after WS4 lands (documentation checkpoint completed 2026-12-16; production changes still require golden verification).

### WS7. `BVore` on a Base Preset (2 Stages, Low Priority)
1. **Stage 1 (Report only, golden-safe):** Add `BVoreOnWinter` (`BVore` on `WinterOnBustier`) to Bench/sweep scoring at `0.0`, `0.35`, `0.7` WW; report depth and `%` contact against `5.0` / `13%` caps.
2. **Stage 2 (Only if Stage 1 shows real clipping & owner approves):** Calibrate `BVoreOnWinter` restricted strictly to `BVoreL` & `BVoreR` via `target_sliders`; verify bit-identical deltas on every other slider and zero Tier 1–2 regressions.

---

## 3. Decision Gate (`WS4` vs. `WS5`)
After both `WS4` and `WS5` finish, write `.dv_bench\notes\decision.md` comparing `WS4` vs. `SolverV2` on sweep-clean shapes, `Conf`, `body_poke`, `Spk`, `Crsh`, `MaxD`, runtime, memory, and `WS3` `mesh-limited` share. Recommend: keep current solver, adopt `SolverV2` globally, or adopt `SolverV2` for specific shape classes. Owner decides. (If `WS1` judge agreement is still poor, mark decision blocked on judge quality.)

**Stop and ask the owner if:** acceptance criteria conflict, an edit touches `MorphEngine.py`/`Converter.py` outside `WS4`/`WS5`, golden output changes unapproved, visual labels are needed, a result contradicts `R7` or BodySlide visuals, or a fix needs a coordinate/shape-name special case.
