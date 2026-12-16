# DV Outfit Converter: Agent Execution Plan

Audience: AI coding agent. Owner: human maintainer.
Prerequisites: Read `Readme.md` completely first (`R1`–`R7`, preset stacking model, solver invariants, and current state live there and win on any conflict).

## 0. Code Edit & Execution Protocol

CODE EDIT FORMAT RULE:
When providing code changes, always give exact `Replace:` / `With:` blocks anchored by verbatim start and end lines from the file (never partial descriptions like "at the call site" or "inside function X"). Every `With:` block must be complete, copy-paste ready for the exact span of the `Replace:` block—including all closing parentheses, brackets, and trailing boundary lines—with no omitted code (`...`) inside the replacement span.

- Execute workstreams (`WS0`–`WS7`) in order; do not start the next WS until the current acceptance criteria are met and reported unless the owner says otherwise.
- **Experiment log:** Append every run to `.dv_bench\experiments.jsonl` via `Report.append_experiment` (run id, WS/step id, 1-sentence hypothesis, files changed, commands, fingerprint summary, key deltas including `body_poke`, per-shape regressions, verdict). Never delete experiment history.
- **Runtime & artifact rule:** Routine runs/sweeps/ablations must not export OBJs or large artifacts (`--export-obj` is opt-in per named shape only). Report runtime of every new command/mode and flag anything adding `>10%` to a run.
- **Canaries:** `Blades` (`B1`, `G1`, `Tas1`), `Steel Pauldron / Breastplate (Bouncy)`, `Wench dress 4` (`WenchChest`, `WenchSkirtTrans`), `Imperial Light` (`T1-strap`, `Skirt`, `Gorget`), `Nordic Carved`, `Queen Marika's Dress` (clean control).

---

## 1. Goals & Owner Decisions

1. **Trustworthy judge:** Judge numbers and `Compare v2` gates must match human visual observation in BodySlide (including coarse-face `body_poke` and collar-stretch tears).
2. **Continuous WW sweep:** Test `base + t * WW` for `t = 0.0..1.0` in `0.1` steps on both stacked bases (`BustierXL` Tier 1, `PlusOnBaphomet` Tier 2).
3. **Finish Phase 4 (`WS4`) & evaluate `SolverV2` (`WS5`):** Measure whether a flag-gated constrained solve outperforms the pass cascade.

**Owner Decisions (Locked):**
1. **WW Gate:** `0%`–`100%` (`0.1` steps) on both stacked bases is a hard pass/fail gate. Slider values `> 1.0` (e.g. `Breasts ~4.5` at `100%`) are real in-game and never clamped/excused. Where clean at `100%` conflicts with tight fit at `~70%`, clean at `100%` wins `~90%` of the time; owner decides edge cases from reported numbers (`float_n`, depth) and requests OBJs only if needed. `WWOnly` is diagnostic only (flagged, not failed).
2. **Baseline:** Owner re-accepts baseline after `WS1` (judge `1.3` rescore of current converted output); legacy baseline stays as comparator. Until re-acceptance, no-worse-than uses the better of accepted baseline and the `WS0` earlier-build reference.
3. **Acceptable Clipping:** Shapes labeled `fixable` by `WS3` must be clean in Tiers 1–2 (`fixable` is default). `mesh-limited` shapes are listed separately and held to no-worse-than-reference. Only the owner edits the Hard List (`G3`).
4. **Solver Budget:** `WS5` runtime `<= 2x` current solver and memory `<= ~1.5 GB` per worker.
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
- **Acceptance:** Lives strictly outside `MorphEngine.py`; owner reviews and confirms labels on `>= 5` spot-checked shapes (`ws3_ceiling_20261213_194756`: `fixable=4 | mesh-limited=10 | needs-geometry=33`).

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
- **Current Active Hypothesis & Targeted Steps:**
  1. **H11b:** closed, rejected. H9b remains the working baseline. Owner approved deferring remaining H12/H13 targets to WS5 on 2026-12-16.
  2. **H12 (Cleavage Canyon Bridge & Breastplate Pass C Mitigation — DEFERRED):** Address Case 3 cleavage bridge height limit (`cm_z.max() <= 98.0`) and Pass C `v437` (`+4.1u`) corner spike on `PlusOnBaphomet`.
  3. **H13 (Collar Rim Smoothing — DEFERRED):** Smooth the hard `can_push=False` cutoff at `z > z_max - 5.0` / `NECK` rim for `Imperial Medium / Gorget` & `Blades / G1`.
- **Acceptance:** Each accepted H improves targets without regressing passing controls or lowering any sweep first-failure `t` against H9b baseline (`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`).

### WS5. Constrained-Solve Prototype (`SolverV2.py`, planned `SOLVER_V2 = False`) (IN PROGRESS)
- **Stage A1 (implemented, isolated):** `SolverV2.py` projects existing per-slider, per-vertex XYZ corrections jointly across linearized vertex and barycentric sample constraints. Signed pose weights remain unchanged; explicit editable masks, local vector-norm caps ≤2u, tucked target rule and per-row feasibility checks; deterministic bounded iterations return no adjustment on failure. 11 synthetic tests pass; total suite 56 passes with native NIF import stub. Synthetic 22-pose / 12-slider / 256-vertex run: 5,632 rows, 1 sweep, 0.190s, linearized residual ≈2.22e-16. This is not measured asset runtime or geometry acceptance.
- **Stage A2 (shadow probe, in progress):** Converter observer captures pre- and post-stress fields; candidate corrections are diagnostic only and never reach OSD output. H9b remains the production path. Breastplate (Bouncy), 22 poses, identical 488,954-row diagnostic grid. Standalone pre-stress trial lost to H9b (37,306 → 54,723 confirmed sample rows).
- **P0/P1 result (2026-12-16, `ws5_probe_20261216_133802_303_p732`, engine `5bd0c1`):** Anchoring after H9b improved every pose. At 24 steps confirmed rows 37,306 → 24,738, spikes 1,985 → 2,057, folds 2,473 → 2,929, new hits 8,267. At 192 steps confirmed rows 18,780, spikes 2,266, folds 3,684, new hits 9,631. Longer solve worsens geometry; neither candidate passes. Rank of selected 22×15 weight matrix is 4; enforce original slider-space bounds/invariants before any reduced-rank implementation. Runtime 283.19s (projection 10.808s); peak process working set 1,260,920,832 bytes. These are sample/pose aggregates, not Compare v2 adoption metrics.
- **P2 row-filter result (2026-12-16, `ws5_probe_20261216_135404_661_p20996`):** 57,995 of 488,954 training rows excluded; 24,547 tucked rows retained. Shape-only independent judge (all 22 poses): H9b / unfiltered / filtered confirmed vertices 480/307/313, triangles 2,435/1,784/1,759, body poke 2,992/2,173/2,095, spikes 1,985/2,057/2,040, folds 2,473/2,929/2,850. Raw confirmed sample rows 37,306/24,738/29,673; new hits 0/8,267/7,980. New tucked deficits 211 vs 229. Mixed, not accepted. Filtering retained as diagnostic comparator for next isolated trial, not adopted. Runtime 289.92s; peak working set 1,267,449,856 bytes.
- **P2 midline result (2026-12-16, `ws5_probe_20261216_142639_401_p2948`):** Shape-only judge H9b / filtered X-freeze / filtered inequality: confirmed verts 480/313/312, tris 2,435/1,759/1,753, body poke 2,992/2,095/2,094, spikes 1,985/2,040/2,038, folds 2,473/2,850/2,848, mid-cross 113/113/77. Independent protected region audit: zero new or worsened crossings in selected sliders and all 22 poses; max additional chest DX 0.0845u. Raw confirmed rows 29,635 vs 29,673, new hits 7,955 vs 7,980. Tucked regressions unchanged. Useful conservative midline model for next shadow experiment, not production adoption. Runtime 297.43s, peak 1,271,644,160 bytes.
- **P3 relinearization result (2026-12-16, `ws5_probe_20261216_145453_925_p24008`):** Judge H9b / first 24 / fixed 48 / refreshed full / refreshed half: confirmed vertices 480/312/259/207/259; triangles 2,435/1,753/1,567/1,469/1,599; poke 2,992/2,094/1,618/1,664/1,816; spike 1,985/2,038/2,112/2,125/2,071; folds 2,473/2,848/2,993/2,859/2,854. Refreshed full improves clearance in all poses vs H9b but introduces 9,197 raw confirmed hits vs 7,955 first 24. All extensions rejected by diagnostic rollback; return first 24 for subsequent experiment, no adoption. Runtime 349.8s, peak 1,277,657,088 bytes.
- **P4 regularization result (2026-12-16, `ws5_probe_20261216_151504_481_p592`):** Shape-only judge H9b / unregularized / lambda 0.25 / 1 / 4 / half unregularized: confirmed vertices 480/312/332/375/437/385; triangles 2,435/1,753/1,956/2,105/2,282/2,066; poke 2,992/2,094/2,553/2,775/2,999/2,790; spikes 1,985/2,038/1,992/1,990/1,988/2,009; folds 2,473/2,848/2,528/2,527/2,490/2,592. Correction edge energies 0.17072/0.01746/0.00678/0.00180/0.04268, excluding H9b. Lambda 0.25 cuts excess folds from 375 to 55 and confirms 31% fewer vertices vs H9b, better clearance/folds than simple half-step; raw new hits 6,952, tucked worsened 6,368, still fails. Stronger regularization suppresses clipping improvement. Runtime 382.18s, peak 1,270,247,424 bytes. No adoption.
- **P4b convergence result (2026-12-16, `ws5_probe_20261216_153850_911_p4388`):** Lambda .25 fixed 24/96/192/refreshed 192: confirmed vertices 332/300/279/237, tris 1,956/1,733/1,618/1,524, poke 2,553/2,096/1,758/1,665, spikes 1,992/2,012/2,021/2,039, folds 2,528/2,580/2,575/2,636, crush 141/156/164/185. H9b 480/2,435/2,992/1,985/2,473/140. Refreshed 192 reduces confirmed vertices 51% but remains above H9b distortion and has 10,082 new raw hits / 216 new tucked deficits / 7,295 tucked-worsened rows; no adoption. Runtime 402.72s, peak 1,278,480,384 bytes. Stop tuning convergence alone.
- **P4c hard edges result (2026-12-16, `ws5_probe_20261216_155315_309_p33980`):** H9b / lambda .25 96-step / edge .25 / edge .5: confirmed vertices 480/300/441/398, tris 2,435/1,733/2,259/2,083, poke 2,992/2,096/2,939/2,827, spikes 1,985/2,012/1,992/2,001, folds 2,473/2,580/2,467/2,468, crush 140/156/136/142. Both hard edge bounds verified, but final global contraction factors .309/.558 suppress clearance. New tucked deficits 70/148, tucked-worsened rows 8,538/8,620 respectively. Mixed: no adoption. Runtime 360.44s, peak 1,270,206,464 bytes.
- **P4c replication, 2026-12-16.** Run `ws5_probe_20261216_160449_611_p24496` reproduced all previous P4c per-pose data exactly. It contains no hard-tucked candidates. At BustierXL@1, the 0.5 edge limit raises confirmed vertices from 21 to 31 even as its across-pose total falls from 480 to 398. The global contraction kept 55.8% of the proposed correction (30.9% at 0.25).
- **P4d paired feasibility test.** Use `--tucked-local-comparison` to run the original frozen-tucked controls plus a local alternative. Freeze positive support of every sampled tucked point across all poses and group partners. Compare the same 96-step regularized, 0.5 edge-limited correction before final scaling, using global contraction or repeated local endpoint scaling. One multiplier per group covers all sliders, preserving the midline bounds. Recheck every edge after each sweep, record any remaining global cleanup and audit returned fields. Tucked samples retain existing H9b deficits. Evaluate independent judge regressions pose by pose, especially both endpoints, and report retained movement. If clearance remains limited, investigate local repair by connected regions with smooth boundaries and independent whole-shape validation. H9b remains production output. The full pack, Tier 3, runtime and visual acceptance remain pending.
- **P4d result (2026-12-16, `ws5_probe_20261216_161642_207_p7100`):** H9b / regularized 96 / tucked frozen / frozen global edge .5 / frozen local edge .5: confirmed vertices 480/300/325/413/430, triangles 2,435/1,733/1,790/2,145/2,144, poke 2,992/2,096/2,216/2,867/2,980, spikes 1,985/2,012/1,995/1,979/1,995, folds 2,473/2,580/2,518/2,457/2,518, crush 140/156/141/131/121. Exactly preserved all 24,547 tucked sample positions and distances by immobilizing 71 additional vertices. Local finishing retained a .99977 global cleanup factor vs .51272 global-only yet had worse clearance and fold/spike totals than global-only; all candidates rejected. Tucked-only confirmed verts at Bustier@1 21→13 and Plus@1 28→19. Runtime 370.95s, peak 1,269,264,384 bytes. Stop whole-mesh penalty/edge-vector tuning.
- **P5a regional hard-LP experiment (shadow only):** A single bounded connected residual repair patch (largest severity seed from eligible confirmed rows, endpoint-weighted; residual-neighbor core, two rings, one half-cap collar; transitive seam/tube groups) anchored on H9b. Retain P4d exact tucked freeze for this first comparison. Solve a sparse linear program in the exact pose-span basis with bounded clearance gains, hard tangent clearance floors, one-sided midline (every selected slider and sweep pose), conservative component boxes implying the original per-slider vector caps, posed trust box, Laplacian component limits, linearized edge-length and signed-area guards. All 22 poses included and surfaces retained for exact nonlinear recheck. Only provably redundant far-clear rows omitted from constraints; target at most 32 deepest confirmed core rows per pose. Independent whole-shape Metrics, all raw sampled rows (unmoved points unchanged), selected individual-slider distortion and midline audits; full then half step, reject on any measured judge regression, newly confirmed raw row, tucked change or slider geometry regression. Individual-slider clearance, visual review, other shapes and Tier 3 are still pending. This is a conservative first local feasibility test, not the full ADMM/outer-relinearized design; failure is not proof of mesh limitation. If patch progress is limited, inspect the hard constraint active set/locked support and consider two-sided tucked allowances with true R7 validation, refreshed tangent models or alternative local patches without relaxing existing acceptance gates. Run `python tools\ws5_probe.py --expect-engine 5bd0c1 --expect-anchor post_stress_h9b --regional-hard-lp`.
- **Owner update (2026-12-16):** 1.5 GB RSS per worker is a soft target, not a hard rejection criterion. Track peak RSS and worker scalability; runtime/quality/adoption gates unchanged.
**Goal:** Test whether a joint multi-pose constrained optimization outperforms the sequential pass cascade.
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
8. Sync `Readme.md` after `WS4` lands.

### WS7. `BVore` on a Base Preset (2 Stages, Low Priority)
1. **Stage 1 (Report only, golden-safe):** Add `BVoreOnWinter` (`BVore` on `WinterOnBustier`) to Bench/sweep scoring at `0.0`, `0.35`, `0.7` WW; report depth and `%` contact against `5.0` / `13%` caps.
2. **Stage 2 (Only if Stage 1 shows real clipping & owner approves):** Calibrate `BVoreOnWinter` restricted strictly to `BVoreL` & `BVoreR` via `target_sliders`; verify bit-identical deltas on every other slider and zero Tier 1–2 regressions.

---

## 3. Decision Gate (`WS4` vs. `WS5`)
After both `WS4` and `WS5` finish, write `.dv_bench\notes\decision.md` comparing `WS4` vs. `SolverV2` on sweep-clean shapes, `Conf`, `body_poke`, `Spk`, `Crsh`, `MaxD`, runtime, memory, and `WS3` `mesh-limited` share. Recommend: keep current solver, adopt `SolverV2` globally, or adopt `SolverV2` for specific shape classes. Owner decides. (If `WS1` judge agreement is still poor, mark decision blocked on judge quality.)

**Stop and ask the owner if:** acceptance criteria conflict, an edit touches `MorphEngine.py`/`Converter.py` outside `WS4`/`WS5`, golden output changes unapproved, visual labels are needed, a result contradicts `R7` or BodySlide visuals, or a fix needs a coordinate/shape-name special case.