# DV Clipping Tooling: Multi-Agent Build Spec

Status: design only. No code in this spec is final. Thresholds marked **TBD** are calibrated from data (WP3) and confirmed by the human before use.

## 0. How to use this document

- Every agent reads sections 1, 2, 5 and 8, plus the work package (WP) they are assigned in section 6 and their role in section 9.
- One agent claims one WP at a time on the board (section 8). Do not start an unclaimed WP.
- Anything marked **[HUMAN]** is decided only by the project owner. Agents propose, never accept.

## 1. Mission and success criteria

The converter (`Converter.py`, `MorphEngine.py`) makes outfit sliders follow the body without clipping. Today clipping is found by running `Debug.py`, pasting numbers to an AI and hand-tweaking. The goal is a **referee tool** that scores output independently of the solver, ranks what is wrong, and lets any agent (or the human) change a setting or function and see objectively whether it helped or hurt.

Success means:

1. **Independent judge.** A scorecard computed from geometry alone, never reusing the solver's own filters.
2. **Budget, not perfection.** Target: about 99% of contact-relevant vertices per outfit are free of any surface penetration (tolerance: any contact counts). Outfits over budget form a ranked work queue.
3. **No silent regressions.** A baseline plus ratchet means a change cannot make a passing outfit worse without the report saying so.
4. **Agent-agnostic.** Reports are short, self-contained and readable cold by any agent. Fingerprints show whether two runs are comparable.
5. **Results stay stable.** Tooling and refactors must not change conversion output unless a WP explicitly allows it and a human gate approves.

Out of scope for now: clipping between outfit layers (shape against shape), a full constrained global solve, automatic waiver of whole body zones. Which areas are compromised is **outfit dependent**, so there are no global zone waivers.

## 2. Ground rules (hard)

| # | Rule |
|---|------|
| R1 | **No result drift.** Changes to `MorphEngine.py`, `Converter.py` or result-affecting `Config.py` values must give byte-identical `.osd`/`.osp` output on the golden set (L2 in section 10), unless the WP is marked "behavior change" and gate G6 is passed. |
| R2 | **Single writer** for `MorphEngine.py` and `Converter.py`: only the Engine Integrator edits them. Others submit a described patch or diff in their handoff note. |
| R3 | **No pynifly outside the loader layer.** Judge and runner logic uses numpy and scipy only, so any agent can unit-test it without game assets. |
| R4 | **Referee principle.** The tool's compare table decides arguments. No claim of "improved" without one attached. |
| R5 | **[HUMAN] only** may accept baselines, budgets, known-hard entries and behavior-changing merges. |
| R6 | **Originals are read-only.** Never write inside `INPUT_MOD_PATH` or any original mod. Every run writes only to its own run folder (section 4). |
| R7 | **Preserve encodings and line endings** of existing files; Windows paths and CRLF may be present. |
| R8 | **Keep the Readme's Critical Invariants** intact (normal-inversion guard, cleavage `req_clear <= 0.08`, midline X-clamp, extremity flood-fill, rigid charm protection, and the cleavage knot/ribbon/bridge system). |
| R9 | **Token economy.** Default report is 60 lines or fewer, with detail on demand. Never print raw per-vertex dumps by default. |
| R10 | **Log every experiment** (section 4.5), including failed ones. |

## 3. System map (existing code, as of the last patch round)

| File | Role | Key points |
|---|---|---|
| `Config.py` | All tunables, `STRESS_PRESETS` | `PENETRATION_MARGIN` 0.46 (stacked pose), `SINGLE_SLIDER_MARGIN` 0.06, `STRESS_SMOOTH_*`, `STRESS_FEATHER_*`, `STRETCH_LIMIT_RATIO`, `KNOT_MAX_FORWARD`, `NORMAL_ALIGNMENT_THRESHOLD`, `STRESS_TARGET_MIN_WEIGHT` 0.50. `CLEFT_X_LIMIT` is now unused. |
| `Converter.py` | Orchestration | Workspace prep, per-SliderSet processing (`process_sliderset`), parallel scheduling, stress rounds (`run_stress_rounds`, `measure_pose_cached`), `find_stretch_spikes`, MO2 handling. CLI: `--no-stress --out --only-osp --profile --test-copy --rerun`. |
| `MorphEngine.py` | Geometry engine | `ReferenceSliderLibrary` (body + slider deltas), `MorphConformEngine`: `compute_armor_binding`, `conform_single_slider_delta`, `_compute_pushout_vector` (the clipping solver), `calibrate_stacked_stress_pose`, `measure_pose_clipping`, cleavage bridge (`apply_cleavage_corridor_bridge`, knot and ribbon masks). |
| `FindBadShapes.py` | Report only | `analyze_shape` computes smear, crush, stretched edges from geometry alone (reusable). `--compare`, `--obj` export. |
| `Debug.py` | Diagnostics CLI | `Ctx` loads original and converted sets plus poses. `raw_inside_body` is an unfiltered signed-distance probe (seed for the judge). |
| `TestBridge.py` | Report only | Calls the engine's real cleavage bridge. |
| `ReconvertKept.py`, `CleanSliderGroups.py`, `Common.py`, bats | Utilities | Not part of this project except as launchers. |

Line numbers change between versions; locate functions by name.

## 4. Target design and data contracts

All new artifacts live under one root: `.dv_bench/` next to the scripts (name configurable).

### 4.1 Modules (new)

| Module | Purpose | Allowed deps |
|---|---|---|
| `Metrics.py` | The **judge** (section 5) | numpy, scipy |
| `Fingerprint.py` | Run fingerprint (4.4) | stdlib, Config |
| `Report.py` | Markdown and JSON report writers, finding IDs | stdlib |
| `Bench.py` | CLI: `scan`, `bench`, `compare`, `queue`, `accept` (human only) | the above, Converter via subprocess |
| `Sweep.py` | Sensitivity sweeps and tuner (later) | Bench |

### 4.2 Scorecard (one per outfit, shape, pose, sweep factor)

| Field | Meaning |
|---|---|
| `key` | Finding ID, see 4.3 |
| `n_contact` | Contact-relevant vertices (denominator) |
| `pen_confirmed`, `pen_suspect` | Vertex counts, by tier (section 5) |
| `pen_tris` | Triangles with any confirmed violation |
| `pen_max`, `pen_p99` | Depth stats on confirmed violations |
| `body_poke` | Reverse check: body vertices on the outer side of a cloth triangle |
| `smear`, `crush`, `stretch_edges` | Distortion counts (reuse `analyze_shape` logic) |
| `float_n` | Vertices with clearance far above rest clearance (over-push) |
| `grow` | Extra outward displacement versus the author's pre-calibration deltas |
| `mid_cross` | Chest-zone vertices that crossed X = 0 |
| `clusters` | List of violation clusters: size, depth, bbox, landmark label |

### 4.3 Finding ID

`<mod>/<osp>/<sliderset>/<shape>/<pose>@<factor>/<cluster-label>` (for example `Blades/T3 Base/HyperBody@1.0/cleavage`). IDs must be stable across runs so reports diff cleanly.

### 4.4 Fingerprint

A short hash plus readable fields: engine version string (bumped by the Integrator on any behavior change), result-affecting Config values **including `STRESS_PRESETS` and `STRESS_TARGET_MIN_WEIGHT`**, input identity (mod folder, `.osp` list, rest-mesh hash per shape), judge version. Every report and baseline starts with it. The legacy `compute_config_hash` is **not changed** (it would alter notices for existing converted mods); the fingerprint is separate.

### 4.5 Experiment log (`experiments.jsonl`, append-only)

One record per attempt: id, timestamp, agent name, WP id, hypothesis, change (settings diff or function names), fingerprint before and after, compare-table summary (counts of better, same, worse and gate failures), verdict (`keep`, `revert`, `inconclusive`), notes. A second agent must be able to see what was already tried and failed.

### 4.6 Other files

- `baseline/<set>.json`: accepted scorecards. Written only by `accept` run by the human.
- `known_hard.json`: outfits with an accepted baseline that are excluded from the work queue but still ratcheted.
- `queue.md`: current ranked work queue (generated).
- `AGENTS_BOARD.md`: the claim board (section 8).
- `runs/<run-id>/`: isolated per-run work folder (converted copy, scorecards, report).

## 5. Definitions (normative)

**Signed distance.** Positive outside the posed body surface, along the body surface normal.

**Rest-state oracle.** A vertex that is outside or on the body at rest (signed distance greater than or equal to minus epsilon-rest) must stay outside when posed. Vertices already inside at rest (inner linings, tube straps, intentionally tight pieces) are excluded. This removes false alarms without consulting the solver.

**Violation.** A sample point with signed distance below minus eps, where eps = 0.001 (numerical noise only). Sample points: vertices, edge midpoints, face centroids, so a triangle can poke through while its vertices are outside.

**Confirmed vs suspect.** Confirmed: the nearest candidate triangles agree on the sign and the depth is above eps. Suspect: candidates disagree (concave spots such as cleavage, armpits, crotch, where nearest-triangle sign is unreliable). Gates use confirmed. Suspect is reported separately for review.

**Reverse check.** Body vertices that sit on the outer side of a nearby cloth triangle (body poking through a tight, coarse garment).

**Contact-relevant vertices (denominator).** Vertices within distance R of the body in at least one evaluated pose, computed by the judge. R is **TBD** (start by trying 4.0 and compare with an area-weighted version).

**Pose set.** Every resolved pose in `STRESS_PRESETS` (at least HyperBody, DevourmentBelly, PlusSize, HyperPlus, LowerBelly, BVore) at weight factors 0.25, 0.5, 0.75 and 1.0. The outfit's result is its worst pose.

**Budget (defaults, TBD, calibrated in WP3, confirmed at G1).**
- Outfit: confirmed violating vertices at most about 1% of contact-relevant vertices, and an area-weighted version also within budget.
- Per shape: at most about 5%.
- Depth cap on leftover violations: TBD.
- Cluster cap: TBD.
- No crushed triangles.

**Tiers.** A: zero confirmed violations. B: within budget (tolerated automatically, ratcheted). C: over budget, so it enters the work queue.

**Ratchet.** For each outfit and pose in tier A or B, confirmed count, max depth and the set of clusters may not get worse than the baseline beyond a noise band (**TBD**; the engine is deterministic, so the default is exact counts and a depth band of about 0.001).

**Queue rank.** Excess over budget, times a visibility proxy (outward-facing and unshielded versus hidden), with fixability (WP7) as tiebreaker.

## 6. Work packages

Format: goal, touches, depends on, done when, verify. "Verify" levels are defined in section 10.

### WP0: Drift cleanup (result-neutral)
- **Goal.** Remove known stale references so tooling doesn't crash on them.
- **Deliverables.** `Debug.strap_mask` calls `engine._build_cleav_straps`, which no longer exists: repoint to the knot/ribbon masks or remove it and its callers. Audit every `Debug.py` command against the current engine API. Update the Readme's Critical Invariants to name the current functions (`apply_cleavage_corridor_bridge`, `_get_cleav_knot_mask`, `_get_cleav_ribbon_mask`).
- **Touches.** `Debug.py`, `Readme.md`. **Depends on.** none.
- **Done when.** Every `Debug.py` subcommand runs or fails with a clear message; Readme names no missing function.
- **Verify.** L0, plus L2 unaffected (no engine edits).

### WP1: Metrics module (the judge)
- **Goal.** Implement section 5 as a numpy/scipy-only module.
- **Deliverables.** `Metrics.py` with: rest oracle builder; signed distance with confirmed and suspect tiers; triangle sampling (vertices, edge midpoints, centroids); reverse check; contact-relevant mask; violation clustering with landmark labels; distortion metrics (one shared definition replacing the three bad-edge copies in `Converter.find_stretch_spikes`, `TestBridge.count_bad_edges`, `FindBadShapes.analyze_shape`); growth, float and midline-cross metrics. Edges in `build_mesh_topology` are stored in both directions, so de-duplicate before counting.
- **Touches.** `Metrics.py` (new) only. Existing files untouched. **Depends on.** none.
- **Done when.** Passes unit tests on synthetic arrays (sphere body, cloth shell, known-penetrating triangle, inner-lining case, tube strap, concave notch for the suspect tier). Runs on one real shape without exceptions.
- **Verify.** L0, L1.

### WP2: Fingerprint, report, log formats
- **Goal.** Implement 4.2 to 4.5.
- **Touches.** `Fingerprint.py`, `Report.py` (new). **Depends on.** none (parallel with WP1).
- **Done when.** A sample report is 60 lines or fewer, includes the fingerprint and stable IDs, and a diff of two reports shows only real changes. Fingerprint changes when `STRESS_PRESETS` changes.
- **Verify.** L0, L1.

### WP3: Library scan (read-only) and budget calibration
- **Goal.** Measure the current state of the whole converted library.
- **Deliverables.** `Bench.py scan` (read-only, parallel per shape). A summary: tier counts, distribution of penetration percentage, typical leftover depth, top offenders, contact-relevant radius comparison, area-weighted versus vertex count. A **proposed** budget table.
- **Touches.** `Bench.py` (new). **Depends on.** WP1, WP2.
- **Done when.** One scan run produces the summary and the proposal. **Gate G1 [HUMAN]** confirms the budget values before WP4 uses them.
- **Verify.** L1, L3 (scan twice, results identical).

### WP4: Tiers, queue, known-hard, ratchet, accept
- **Deliverables.** Tier assignment, difficulty scoring, `queue.md` generator, `known_hard.json` handling, the ratchet comparison, and `accept` (refuses to run unless invoked by a human with an explicit flag).
- **Touches.** `Bench.py`, `Report.py`. **Depends on.** WP1, WP2; budgets from G1.
- **Done when.** `compare` reports better, same, worse per shape; a deliberately worsened input exits non-zero; `accept` cannot be triggered by `bench`.
- **Verify.** L1, L3.

### WP5: Benchmark runner
- **Goal.** Reproducible runs against the benchmark set.
- **Deliverables.** Two tiers. **Fast:** score an already-converted mod (seconds). **Full:** reconvert via the existing CLI (`Converter.py --out <run folder> --only-osp ...`) as a subprocess, then score. Run folders are unique per run (the current profile throwaway folder name is shared and can collide). Must never touch MO2: if the CLI lacks a flag to skip MO2 handling, request a minimal `--no-mo2` flag from the Integrator. The benchmark set is drawn from the WP3 scan: worst N, a random sample of passing controls, designated hard canaries (for example Marika's Dress). Stage caching: cache single-slider pass output keyed by single-slider-stage settings so stress-only changes skip it.
- **Touches.** `Bench.py`, config file for the set. **Depends on.** WP1, WP2.
- **Done when.** Two identical runs give identical scorecards; two agents running at once do not collide; original mod folders unchanged (hash check).
- **Verify.** L1, L2, L3.

### WP6: Solver diagnosis hook (engine; single writer)
- **Goal.** Explain why a flagged vertex was not fixed.
- **Deliverables.** A read-only method on `MorphConformEngine` returning per-vertex exclusion reason codes: `can_push` false, `near_extremity`, not `active_region`, knot mask, ribbon mask, wrap mask, zone_ok, cleavage-pinch guard, charm rigid, fixed-then-undone by smoothing or stretch limiter. Judge output joins these into a per-cluster reason histogram in the report.
- **Touches.** `MorphEngine.py` (additive, no logic changes). **Depends on.** WP1.
- **Done when.** Golden set output byte-identical before and after (R1); reason histogram appears in the report.
- **Verify.** L0, L2, L3.

### WP7: Forced-fix trial and leave-the-cheapest selection
- **Goal.** Split "solver failure" from "genuine compromise", and choose which small remainder to leave.
- **Deliverables.** For each residual cluster, trial a fix with distortion caps lifted for that cluster only, measure the cost (stretch, smear, crush, growth), and report "fixable cheaply" or "compromise candidate". A selection rule that fixes clusters by visibility over cost until the outfit is inside budget, leaving the rest.
- **Touches.** analysis code in `Bench.py`/`Metrics.py`; engine access through WP6 hook. **Depends on.** WP1, WP4, WP6.
- **Done when.** Queue shows a fixability label for each tier C item.
- **Verify.** L1, L3.

### WP8: Sensitivity sweeps, then tuner
- **Goal.** Find which settings matter and tune them without overfitting.
- **Deliverables.** One-at-a-time sweeps over `PENETRATION_MARGIN`, `SINGLE_SLIDER_MARGIN`, `STRESS_SMOOTH_*`, `STRESS_FEATHER_*`, `STRETCH_LIMIT_RATIO`, `NORMAL_ALIGNMENT_THRESHOLD`, `KNOT_MAX_FORWARD`, `STRESS_TARGET_MIN_WEIGHT`; a sensitivity table. Then a search over the few settings that matter. Objective is robust (trimmed mean or median, per-outfit contribution capped), tier C outfits excluded from the objective, tune on about 70% of the benchmark and validate on 30%. Output is a trade-off table (clipping against growth and smear), never one auto-chosen answer.
- **Touches.** `Sweep.py` (new). **Depends on.** WP5.
- **Done when.** Reports show the table; any proposed setting change is logged with its compare table; **the human** picks the point on the curve.
- **Verify.** L3.

### WP9: Per-outfit overrides (on demand)
- Created only for outfits that earn one from the queue. A small override file per outfit, recorded in the experiment log, covered by the fingerprint. **Depends on.** WP8. **[HUMAN]** approves each.

### WP10: Convergence loop and last-resort pass (behavior change)
- **Goal.** Repeat calibration until clips stop falling, then a final judge-driven pass for remaining confirmed violations, using the rest oracle, push-distance caps, smoothing and the stretch limiter; revert if the score worsens.
- **Touches.** `MorphEngine.py`/`Converter.py` (Integrator). Config switch **default off**. **Depends on.** WP1, WP5, WP6, WP7.
- **Done when.** With the switch off, golden set is byte-identical. With it on, the compare table shows improvement and no tier A or B outfit regresses. **Gate G4 [HUMAN]** before default-on.
- **Verify.** L2, L3, L4.

### WP11: Synthetic test and library constructor
- **Goal.** Test generic collision logic without game assets.
- **Deliverables.** A constructor so `ReferenceSliderLibrary` can be built from arrays instead of a NIF (no change in behavior). A sphere body, cloth shell and growth slider; assert no clipping after calibration, no change when there is no growth, and monotonic behavior across the sweep factors. Chest-specific heuristics will not trigger on a sphere at arbitrary heights; document that this tests generic collision only.
- **Touches.** `MorphEngine.py` (additive), test files. **Depends on.** WP1.
- **Verify.** L1, L2.

### WP12: Docs and context pack
- **Deliverables.** A short pipeline map (stage and function, one line each), a table of each Config knob with its stage and effect, a how-to for agents (commands, board, log, referee rule), and Readme updates for modes 8, `Debug.py`, `Bench.py`. Keep it under about 200 lines.
- **Touches.** `Readme.md`, `CONTEXT.md` (new). **Depends on.** each WP as it lands.

## 7. Lanes, ownership, ordering

| Lane | WPs | Owns (write access) |
|---|---|---|
| A. Judge | WP1, WP3 analysis, WP4 logic | `Metrics.py` |
| B. Infrastructure | WP2, WP4 plumbing, WP5, WP12 | `Fingerprint.py`, `Report.py`, `Bench.py`, docs |
| C. Engine (single writer) | WP0 engine bits, WP6, WP10, WP11 | `MorphEngine.py`, `Converter.py` |
| D. Analysis | WP7, WP8, WP9 | `Sweep.py`, analysis code, override files |

Order: **WP0, WP1, WP2 in parallel** first. Then WP3, then G1. Then WP4 and WP5 in parallel with WP6. Then WP7. Then WP8. WP9 on demand. WP10 and WP11 last, WP11 can run any time after WP1.

Critical path: WP1, WP3, G1, WP4, WP5, WP7, WP8.

## 8. Coordination protocol

1. **Board.** `AGENTS_BOARD.md` is a table: WP id, task, owner (agent name), status (`todo`, `claimed`, `review`, `done`, `blocked`), base version (fingerprint or file hashes), notes. Claim by editing your row before starting. One WP per agent.
2. **Work in copies.** If there is no version control, work in `work/<WP>-<agent>/` and never edit the shared tree directly. The Integrator merges.
3. **Handoff note** (required for `review`): what changed, files touched, how verified (levels run, outputs), open issues, anything the next agent must know.
4. **Review.** A Verifier agent (different from the author) runs the levels required in section 10 before `done`.
5. **Conflicts on `MorphEngine.py`/`Converter.py`.** Queue patches to the Integrator; never edit in parallel.
6. **Disputes.** The compare table settles claims. If the metric and a human's eyes disagree, export OBJs (`FindBadShapes --obj`) and escalate to the human.
7. **Version bumps.** The Integrator bumps the engine version string on any behavior change; the fingerprint changes accordingly.
8. **No agent writes the baseline.** Only the human runs `accept`.

## 9. Agent profiles

### Universal preamble (paste at the top of every agent task)

> You are one of several agents building a clipping-measurement and fixing toolchain for a BodySlide outfit auto-converter (Python, numpy, scipy; Windows). Read the spec sections 1, 2, 5 and 8 and your WP first. Hard rules: do not change conversion output unless your WP says so (output must stay byte-identical on the golden set); never write inside original mod folders; only the Engine Integrator edits MorphEngine.py and Converter.py; never accept baselines or budgets; log every experiment; keep reports short. Claim your WP on the board before starting, work in your own copy, and finish with a handoff note listing changes, verification levels run and open issues. If a metric and the geometry disagree, say so instead of tuning the metric to match.

### 1. Geometry/Metrics Agent
- **Skills.** Computational geometry (point-to-triangle distance, sign robustness, clustering), numpy vectorization.
- **WPs.** WP1; support WP3 interpretation.
- **Owns.** `Metrics.py`.
- **Must not.** Import pynifly, touch the engine, loosen thresholds to make tests pass.
- **Done when.** WP1 criteria met and its test set committed.
- **Brief.** "Implement the independent judge in Metrics.py per spec section 5 and WP1. Use numpy/scipy only. Treat the solver as untrusted: nothing in the judge may reuse its masks or thresholds. Include the rest-state oracle, confirmed versus suspect tiers, triangle sampling, the reverse check and one shared distortion definition. Prove each behavior with synthetic-array tests."

### 2. Tooling/Infrastructure Agent
- **Skills.** Python CLI design, file formats, subprocess orchestration, reproducible runs.
- **WPs.** WP2, WP4 plumbing, WP5, WP3 runner.
- **Owns.** `Fingerprint.py`, `Report.py`, `Bench.py`.
- **Must not.** Edit the engine or converter, write baselines, touch MO2 or original mods.
- **Done when.** Runs are reproducible, isolated and collision-free; reports are 60 lines or fewer.
- **Brief.** "Build the report, fingerprint and benchmark runner per WP2, WP4, WP5. Isolated run folders, deterministic output, read-only on originals, no MO2 changes. The accept command must be impossible to trigger from bench."

### 3. Engine Integrator (single writer)
- **Skills.** The existing engine, regression discipline, careful refactoring.
- **WPs.** WP0 engine parts, WP6, WP10, WP11.
- **Owns.** `MorphEngine.py`, `Converter.py`.
- **Must not.** Change output without the WP stating a behavior change and G6 or G4 passing; merge unreviewed.
- **Done when.** Golden set byte-identical for neutral WPs; behavior-changing WPs have a compare table and human gate.
- **Brief.** "You are the only agent allowed to edit MorphEngine.py and Converter.py. Apply requested patches in order, keep output byte-identical unless the WP says otherwise, bump the engine version on any behavior change, and keep the Critical Invariants intact. Verify with the golden-set hash check before handing back."

### 4. Analyst/Tuner Agent
- **Skills.** Experiment design, sensitivity analysis, robust statistics, trade-off presentation.
- **WPs.** WP7, WP8, WP9 proposals.
- **Owns.** `Sweep.py`, analysis outputs.
- **Must not.** Pick the final trade-off point, tune on the hold-out set, include tier C outfits in the objective, or edit the engine.
- **Done when.** Tables and proposals are logged with compare tables; the human decides.
- **Brief.** "Run sensitivity sweeps first and report which settings matter. Tune only those, with a robust objective, tier C outfits excluded, and a hold-out set. Present a trade-off table; do not select the operating point. Log every attempt, including failures."

### 5. Verifier/Reviewer Agent
- **Skills.** Testing, diffing, skepticism.
- **WPs.** Reviews all.
- **Owns.** Nothing; read-only.
- **Must not.** Review its own work.
- **Done when.** Each reviewed WP has the section 10 levels run and results recorded on the board.
- **Brief.** "Independently verify a submitted WP. Run the verification levels section 10 requires, confirm byte-identity where R1 applies, check that no original mod folder changed, and reject if the handoff note is incomplete. Report findings, not fixes."

### 6. Docs/Context Agent
- **WPs.** WP12.
- **Owns.** `Readme.md`, `CONTEXT.md`.
- **Must not.** Describe features that are not merged. Documentation follows merged code only.
- **Brief.** "Keep CONTEXT.md under about 200 lines: pipeline map, Config knob table, agent how-to. Update the Readme only for merged work."

## 10. Verification ladder

| Level | Check |
|---|---|
| L0 | Compiles, imports, no stale references |
| L1 | Unit tests on synthetic arrays (no game assets, no pynifly) |
| L2 | Golden: convert a small `.osp` before and after the change; hash all output `.osd` and `.osp`; must be byte-identical (neutral WPs) |
| L3 | Benchmark compare against baseline: no tier A or B regression, gates pass |
| L4 | Visual: export OBJs for the top few changed shapes and have the human look |

| WP | Required |
|---|---|
| WP0 | L0 |
| WP1, WP2 | L0, L1 |
| WP3 | L1, L3 (scan twice, identical) |
| WP4 | L1, L3 |
| WP5 | L1, L2, L3 |
| WP6 | L0, L2, L3 |
| WP7, WP8 | L3 |
| WP10 | L2 (switch off), L3, L4 |
| WP11 | L1, L2 |

## 11. Human gates

| Gate | Decision |
|---|---|
| G1 | Confirm budget values (vertex percent, per-shape cap, depth cap, cluster cap, contact radius) after the WP3 scan |
| G2 | Accept a baseline |
| G3 | Add or remove known-hard entries |
| G4 | Turn the last-resort pass on by default |
| G5 | Approve a per-outfit override |
| G6 | Approve any merge that changes conversion output |

## Appendix A: verified facts from the code review

These were read directly from the code, not run.

- The solver grades itself: `_compute_pushout_vector` skips vertices by `can_push`, `v_can_push` (active region or near swollen), knot and ribbon masks, `zone_ok`, cleavage-pinch guards. Its "remaining clips" count therefore cannot show its own blind spots.
- `Debug.raw_inside_body` is an unfiltered signed-distance probe using the 4 nearest triangle centers; sign can be ambiguous in concave areas.
- `FindBadShapes.analyze_shape` is geometry-only; its thresholds (smear, crush, spike) are module constants.
- The bad-edge rule (length above 4.0 and above 3.0 times max(rest length, 0.25)) is duplicated in `Converter.find_stretch_spikes` and `TestBridge.count_bad_edges`.
- Mesh edges are stored in both directions, so edge-based counts are doubled unless de-duplicated.
- `MorphConformEngine._build_morphed_surface` returns a positional 14-item tuple (index 9 is the triangle tree); two slots (`fwd_pts`, `fwd_xz_tree`) are always `None`. Changing the tuple shape breaks callers.
- Hard-coded body-specific numbers (Z about 84 to 100, X about 1.8 to 4.2) are in the cleavage code.
- `compute_config_hash` omits `STRESS_PRESETS` and `STRESS_TARGET_MIN_WEIGHT`.
- Stress calibration uses sliders with weight at or above `STRESS_TARGET_MIN_WEIGHT` (positive only) in `calibrate_stacked_stress_pose`.
- Parallel runs are documented as byte-identical to serial runs (Readme), which makes golden hashing valid.
- `CLEFT_X_LIMIT` is unused (documented as such in `Config.py`).
- `write_osd` now writes atomically (temp file then replace).
- Files patched in the last round and the baseline for this project: `Common.py`, `CleanSliderGroups.py`, `ReconvertKept.py`, `Converter.py`, `MorphEngine.py`, `Config.py`, `Debug.py`, `TestBridge.py`, `DV Tools.bat`, `Slidersetnames.bat`, `pasta.bat`, `Cleav.bat`, `Readme.md`.

## Appendix B: open items

- Is there version control, and where do agents work? (Affects section 8 step 2.)
- Which Python version and packages do the other agents have? (Judge must stay numpy/scipy only.)
- Runtime budget per full benchmark run, to size the benchmark set.
- Whether `Converter.py` needs a `--no-mo2` flag (WP5).
- Exact constants in `FindBadShapes.py` (`SMEAR_ANISO`, `CRUSH_MIN_SCALE`, `SPIKE_*`) were not read; WP1 should record their values.
- Library path layout and which mods form the scan set (**[HUMAN]**).
