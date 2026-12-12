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

### WS0. Audit and Reconcile (Read-Only)
**Goal:** Establish exact ground truth on the current tree before touching judge or solver code.
- **Steps:**
  1. Run `py -3 -m unittest discover -s tests -v`, `py -3 bench\Bench.py golden check`, and `py -3 bench\Bench.py run --mode fast --zaps active`. Compare against accepted baseline and `20261211_161015_313_p22288` (`Report.compare_fingerprints`).
  2. Write `.dv_bench\notes\ws0_audit.md` verifying:
     - Current state vs. `Readme.md` (note `MorphEngine.py` & `Config.py` already include `Pass C <= 7.0`, `_limit_pose_spikes` deadband/clip-guard, and `ENABLE_COARSE_STRETCH_FIX = True`).
     - Why `Bench` `full` mode scales base + WW together rather than sweeping WW alone.
     - Whether `Bench.py` (zap logic, factors, defaults) is excluded from `Report` judge hash.
     - Exact WW stacking math in `Converter.resolve_stress_poses` and resulting `Breasts` / `BreastsSmall` weights at `t = 1.0` on both bases (note the mismatch between `0.70`/`0.75` calibration `stack_scale` and the `t = 1.0` hard gate).
  3. Locate the last-known-good build (check git history first; if git doesn't hold older snapshots, use `.dv_bench\baselines` / `.dv_bench\runs` such as `20261211_161015_313_p22288`). If an earlier git commit exists, check it out into a separate worktree outside the repo (`R6`), bench it, and record per-shape comparison and first regressing commit.
- **Acceptance:** `.dv_bench\notes\ws0_audit.md` exists; zero source/config edits; owner has reviewed.

### WS1. Judge Calibration (`Metrics.py`, `Bench.py` scoring glue, `Report.py` fingerprint)
**Goal:** Judge metrics and `Compare v2` gates agree with human BodySlide inspection (`R3`: `Metrics.py` stays isolated).
- **Steps:**
  1. Build calibration set from `.dv_bench\visual_labels.json` (`Bench.py validate --init-template`), aiming for `>= 15` labeled items (clean, mild, bad, spikes, `Nordic Carved` ~31% WW back spikes on WWOnly, `Steel Pauldron` & `Imperial Light` on `PlusXL`). Ask owner only for missing labels; never invent labels.
  2. Record baseline judge precision/recall against labels in `.dv_bench\notes\ws1_agreement_before.md`.
  3. Add adaptive barycentric sampling (`<= 1.5u` spacing on triangles `> 2.5u`) in `score_shape_pose` for both penetration and face-only clusters (keep old counts alongside new fields).
  4. Add an independent spike/fold metric (e.g. posed vs. rest triangle normal flips `> 100°` and neighbor-normal spread, validated against folded linings like `Queen Marika's Dress`) beside `spike_verts`.
  5. **Expose `body_poke`, `pen_overhang`, and collar-stretch/tear (`worst_edge_stretch` / normal-spread) as visible gates in `Report` / `Compare v2`**, so `Breastplate` holes and `Gorget` splits never look clean when visually broken.
  6. Include `Bench.py` in `Report.build_fingerprint`'s judge hash; bump `JUDGE_VERSION` to `"1.3"`; add synthetic unit tests (coarse flat triangle crossing a sphere between samples).
  7. Re-score existing converted output (no reconversion) and log after-agreement; leave run ready for owner `Bench.py accept --human-confirm` (keep old baseline as legacy comparator).
- **Acceptance:** Label agreement improves on coarse shapes without regressing any metric; all unit tests, `Metrics.py` isolation check, and `golden check` pass. No edits to `MorphEngine.py` or `Converter.py`

### WS2. Weight Sweep in Bench (`Bench.py`, `Report.py`, no solver changes)
**Goal:** Measure continuous WW scaling `t = 0.0..1.0` at fixed base.
- **Steps:**
  1. Add `Bench.py sweep [--bases BustierXL,PlusOnBaphomet,WG1.2Only,PlusXLOnly] [--steps 0.1] [--zaps active] [--only-sliderset ...] [--only-shape ...] [--export-obj DIR]`.
  2. Compute `pose(t) = base + t * WW` (`WG1.2Only` and `PlusXLOnly` evaluate WW standalone as diagnostic views), reusing `Converter.resolve_stress_poses` and `_build_pose_surfaces` with posed-body caching across `t`.
  3. Record worst value over `t`, `float_n` per `t`, worst `t`, and first-failure `t` per failure class (`Conf`, `body_poke`, `Spk`, `Crsh`, stretch). Add sweep-aware gates to `Compare v2` (earlier first-failure `t` = regression).
  4. `--export-obj` is off by default; when explicitly passed with `--only-shape`, export posed cloth & body OBJs (default `t = 0.7, 1.0`).
  5. Output `<= 60`-line summary table + JSON; verify determinism across two runs and document measured runtime; reproduce/explain `Nordic Carved` ~31% WW spike observation.
- **Acceptance:** Existing `fast` and `full` modes unchanged; sweep deterministic; `golden check` passes.

### WS3. Feasibility Ceiling (`tools\ceiling.py`)
**Goal:** Separate fixable failures from true mesh-limited geometry without altering solver behavior.
- **Steps:**
  1. For each shape and sweep pose, solve an unconstrained per-vertex outward push along `bound_rest_norm` (capped at `12u`) driven until **both vertices and adaptive triangle face samples** clear `margin` (so coarse domes like `Breastplate` and `Skirt` aren't misclassified `mesh-limited` when corners clear `+0.46u` while middles poke `-2.5u`). Score with `Metrics.py`.
  2. Classify each shape-pose (`fixable`, `mesh-limited`, `needs-geometry`), write `.dv_bench\ceiling_latest.txt`, and surface the proposed label in Bench summary (`fixable` is default; owner confirms Hard List).
- **Acceptance:** Lives outside `MorphEngine.py`; owner agrees with labels on `>= 5` spot-checked shapes.

### WS4. Phase 4 Completion (`MorphEngine.py`, Gate G6 — one hypothesis per run)
**Goal:** Close remaining solver gaps (including `t = 1.0` sweep alignment and BodySlide-confirmed coarse/collar bugs).
- **Steps (canary first, then full pack + `WS2` sweep):**
  1. **Trace before editing:** Run `diag_vis.py` (with `ct = np.atleast_2d(ct)`) on `Breastplate` front breast holes & `Imperial Light / Skirt` butt patch (`PlusOnBaphomet` & `1.0x PlusXL`), and log which `_limit_pose_spikes` gate excludes `Breastplate v535`, `Blades G1 v311`, and `T1-strap v62`.
  2. **H1 (Coarse spike gate):** Test `(l1 > l_lim) | (vert_dev >= 3.5)` in `_limit_pose_spikes` (profile runtime impact on curved domes).
  3. **H2 (Cross-pose-guarded attribution):** Extend attribution beyond `eligible` (`|w| >= 0.25 * max_w`), running a single end-of-pass cross-pose check across `BustierXL` and other bases (reverting on any regression). Never run during Tier 3.
  4. **H3 (Delta step clamp):** In `_apply_hs`, skip `|w| < 0.05` and cap per-slider added delta magnitude at `2.0u`.
  5. **H4 (Coarse `body_poke` & `>7.0u` audit):** Count `max_e > 7.0u` tris per shape (`T1-strap`, `Breastplate`, `Skirt`). Test a **rest-coarse-only (`rest_max_e > 3.0`) `Pass C2`** reverse poke pass enforcing **`base_off_cap`** (so dense `<= 3.0u` meshes are untouched and overhanging straps never react to unrelated breasts).
  6. **H5 (Collar split & arm `bo_cap`):** Smooth the hard `can_push=False` cutoff at `z > z_max - 5.0` / `NECK` rim for `Imperial Light / Gorget` & `Blades / G1`, and check `Breastplate tri 731` arm-zone `bo_cap` blocking (`tz = 2`).
  7. *(Calibration alignment)* If `WS2` shows `t = 1.0` clipping solely from `0.70`/`0.75` `STRESS_PRESETS` calibration scale, evaluate adding `t = 1.0` calibration poses with owner approval.
- **Acceptance:** Each accepted H improves targets without regressing passing controls or lowering any sweep first-failure `t`.

### WS5. Constrained-Solve Prototype (`SolverV2.py`, `SOLVER_V2 = False`)
**Goal:** Test whether a joint multi-pose constrained optimization outperforms the sequential pass cascade.
- **Design & Safeguards:**
  - Flag-gated in `Converter.py` (`Config.SOLVER_V2 = False` default; zero impact when off). Reuses `MorphEngine` binding, transport, topology, charms, knots, and seam sync; writes through existing `osd_ops` path; falls back per-shape on failure/regression.
  - **Scalability (`<= 1.5 GB`/worker, `<= 2x` runtime):** Restrict solve to active sweep sliders (`~10–15`) + vertices near constraint violations (with 2-ring neighborhood), or decouple per-vertex multi-pose QP from global Laplacian/strain smoothing via 2–3 ADMM / alternating-projection outer iterations.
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