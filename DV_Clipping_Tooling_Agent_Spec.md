# DV Clipping Tooling: Spec Addendum 1

Applies to `DV_Clipping_Tooling_Agent_Spec.md`. Where the two conflict, this addendum wins. It records the review of the first agent round, decisions made since, and new work packages. Items marked **[HUMAN]** are decided by the project owner; **TBD** values are calibrated from baseline data before use.

## A. State after round 1

Verified: WP0 (drift cleanup), WP1 (`Metrics.py`), WP2 (`Fingerprint.py`, `Report.py`) are done and their tests pass (9 metrics, 6 reporting, 3 bench; the bench tests need `pynifly` stubbed). `Bench.py` provides run, scan, compare, accept, add and prune. Keep all of it.

### Deviations from the spec found in review

| # | Finding | Recommendation | Decision |
|---|---|---|---|
| D1 | `ENABLE_COARSE_STRETCH_FIX = True` shipped on by default. It tightens the pose stretch limiter (a behavior change, rule R1). The compare data shows it reduces stretching but slightly increases confirmed clipping. | Default **off** until the regressions in WP18 are understood. Later, allow it as a per-outfit override. | **[HUMAN]** (G7) |
| D2 | `Bench.py run` rebuilds a "[NoDelete] DV Bench Preview" mod and can edit MO2's `modlist.txt` (rule R6). The overwrite guard also accepts a real converter output folder. | Keep the feature, but opt-in per run, no MO2 edits unless explicitly requested, and only delete a folder that is missing or carries the preview marker. | **[HUMAN]** (G8) |
| D3 | Temporary presets (Devourment, BVore, HyperBVore) are reported but never compared. | Gate them loosely (section B2). | Decided |

## B. New definitions

### B1. Spike (judge version 1.1)

A **spike** is a vertex that has been flung away from its neighbours. Per vertex *i*, let *d_i* be its posed displacement and *dev_i* the length of (*d_i* minus the mean displacement of its neighbours). Vertex *i* is a spike when:

1. *dev_i* is at least `T_dev` (**TBD**, start at 3.0 units), and
2. at least 2 of its incident edges satisfy the existing stretched-edge rule (posed length above 4.0 units and above 3x the rest length, with the rest length floored at 0.25).

New scorecard fields: `spike_verts` (count) and `spike_max_dev` (largest *dev_i* among spikes). `Converter.find_stretch_spikes` already uses the same two signals as a diagnostic; the judge needs its own independent implementation.

Keep `stretch_edges` and `worst_edge_stretch` as **informational only**. They count every edge stretched past 3x, including legitimate stretch over large morphs (the logs show thousands per shape), so they must not drive a gate.

### B2. Gates by pose class

**Permanent presets** (everything not listed in `temporary_presets`):
- Confirmed penetration within the outfit budget (gate G1, set from the library scan).
- No new spikes versus the baseline; target zero.
- Crush within the significance rule in B3.

**Temporary presets** ("good enough": no spikes, no heavy clipping):
- **Spikes:** none new versus the baseline, and none above `S_cap`. Target is zero. Until the spike metric exists (WP13), use `worst_edge_stretch` as a proxy with `S_cap` = 20 units (the current 90th percentile over temporary-pose shapes).
- **Clipping:** starting caps per pose, set at about the 90th percentile of the 2026-12-05 baseline so only the worst tenth fail today: BVore depth 5.0 and confirmed 13% of contact vertices; HyperBVore depth 5.0 and 14%; DevourmentBelly depth 20 and 29%. Plus a ratchet: no worse than the baseline by more than max(3 vertices, 10%) or 0.5 depth. Tighten the caps as results improve. Clipping under these caps is not a regression.
- Crush, smear and poke are report-only for temporary presets.

### B3. Compare v2 (replaces `classify_change`)

Group the metrics, apply significance thresholds, and keep drift separate from regression.

| Group | Counts as a change only if | Gated |
|---|---|---|
| Clipping (confirmed, triangles) | change is at least max(3, 5% of baseline) | permanent poses |
| Depth (`pen_max`) | change is at least 0.25 | permanent poses; temporary poses only against `D_temp` |
| Spikes | any new spike | all poses |
| Crush | change is at least max(2, 10% of baseline) | permanent poses |
| Stretch edges, smear, poke, grow | never | report-only |

Rules:
- **Regression** = a gated group worsens significantly, or a hard cap in B2 is breached.
- **Drift** = a change below the significance threshold; shown, never counted as a regression.
- **Per-pose ratchet.** Compare every pose in `per_pose`, not only each shape's single worst pose. Temporary poses use the temporary-pose gate.
- **Missing shapes.** A shape in the baseline but absent from the new run is a regression. A shape only in the new run is reported as new. Both counts appear in the report header.
- Aggregates are printed: total confirmed, spike and crush counts before and after, and the median per-shape change.
- The report lists top regressions **and** top improvements, within the 60-line cap, with the full table in JSON.
- Identical meshes (same mesh hash and same delta hash under different names, for example Imperial Light and Medium T1-strap) are grouped into one row and one work item.
- Add a "% of contact vertices" column so the 1% budget can be read directly.

Poke mostly repeats depth (body vertices end up outside a deeply buried cloth), so it is a secondary column and never a standalone regression trigger.

## C. New and changed work packages

Each follows the section 6 format of the main spec. Verification levels are as defined there (section 10).

### WP13: Spike metric and schema bump
- **Goal.** Implement B1; bump `JUDGE_VERSION` to 1.1; extend the scorecard and per-pose records.
- **Touches.** `Metrics.py`, `Bench.py` (record fields). **Depends on.** none.
- **Done when.** Tests show: one flung vertex gives `spike_verts` = 1; uniformly stretched cloth gives 0 spikes with a high `stretch_edges`; a strap stretched along its length gives 0; a hem with small noise gives 0.
- **Verify.** L0, L1.

### WP14: Compare v2
- **Goal.** Implement B2 and B3.
- **Touches.** `Report.py`, `Bench.py`. **Depends on.** WP13.
- **Done when.** Tests cover: confirmed +9 on 500 is drift, not a regression; a new spike is a regression; a spike in a temporary pose is a regression; a temporary pose with heavy clipping under the caps passes; a missing shape is a regression; a per-pose regression that is not the worst pose is caught; identical meshes are grouped; the report stays at or under 60 lines.
- **Verify.** L1, L3.

### WP15: Chunked distance queries
- **Goal.** Cap memory in `query_signed_distance` and the body-poke check (a 28.5k-vertex outfit currently peaks at about 2 GB and takes about 6 s per pose).
- **Touches.** `Metrics.py`. **Depends on.** none.
- **Done when.** Chunked results are bit-identical to the unchunked results on the existing test meshes, and peak memory for a 30k-vertex shape stays well below the current 2 GB.
- **Verify.** L1.

### WP16: Safety fixes
- **Goal.** Resolve D2 and the smaller guards.
- **Deliverables.** Preview mod opt-in, with no MO2 edits unless explicitly requested and the stricter overwrite guard. `accept` requires a typed confirmation on a real terminal (the `--human-confirm` flag alone is not enough). Run IDs unique to the millisecond plus process ID. The fingerprint also hashes `Metrics.py` and `Report.py`.
- **Touches.** `Bench.py`, `Fingerprint.py`. **Depends on.** none; do this first.
- **Verify.** L0, L1.

### WP17: Golden hash harness (spec level L2)
- **Goal.** Make "no result drift" checkable.
- **Deliverables.** `Golden.py`: converts a small `.osp` into an isolated folder, hashes every output `.osd` and `.osp`, and compares against a stored golden set. Golden is stored only after D1 is decided.
- **Touches.** `Golden.py` (new). **Depends on.** G7.
- **Verify.** L2 (two runs identical).

### WP18: Investigations (analysis only, no engine edits)
1. **Coarse-stretch regressions.** Run the bench with the flag off and on. Explain Blades Breastplate base and main (depth 4.16 to 9.10, edges 0 to 136), Steel Pauldron T7 (edges 400 to 922, crush 12 to 21), Steel Pauldron Breastplate (depth 3.62 to 4.89) and Nord Plate Tas 2 (depth 1.77 to 3.21, crush 9 to 18), using spike counts once WP13 lands.
2. **The ~14-unit `chest_back` clusters** on Imperial Light Abs and Steel Pauldron Abs 7, 5 and 3 at HyperPlus. Decide between a real clip, a deliberate solver exclusion and a judge artifact: export OBJs, and use the WP6 reason codes when available.
3. **Library scan** after WP13 and WP14, to calibrate the TBD values.

### WP19: Exclude helper shapes
- **Goal.** Do not score physics collision proxies as cloth. The 2026-12-05 data scores three on Marika's Dress (`VirtualGround`, `coll_body_accurate`, `coll_skirt`; the skirt proxy alone shows 8.9% confirmed vertices and 80 crushed triangles), which are not visible geometry.
- **Deliverables.** A `ignore_shape_patterns` list in `test_pack.json` (default `coll_*`, `VirtualGround`), applied in scoring and in the preview mod; ignored shapes are listed once in the report header, not scored.
- **Touches.** `Bench.py`. **Depends on.** none.
- **Verify.** L1.

### WP20: Judge validation against visual inspection
- **Goal.** Establish that the judge agrees with what the owner sees, before any threshold is tuned or any outfit is called hard.
- **Deliverables.**
  1. A label file (`.dv_bench/visual_labels.json`) filled in by the owner for about 8 to 10 shapes: label `clean`, `minor` or `clipping`, plus the preset and slider values used for viewing. Include Queen Marika's Dress, a few fully clean controls and a few clearly clipping armor shapes.
  2. A report of agreement: the judge's rank and numbers per labelled shape at the viewing weights, and every disagreement.
  3. Tests of three explanations for each disagreement: (a) viewing weights below the judge's presets (use `full` mode factors 0.25, 0.5, 0.75); (b) judge versus BodySlide mismatch (export the posed outfit with `FindBadShapes.py --obj` and compare in a viewer at identical weights); (c) visibility (depth, hidden inner layers, skin-tight collars).
  4. Proposed threshold changes (for example a minimum visible depth, handling of skin-tight lining), as a proposal only.
- **Touches.** `Bench.py` (read labels, agreement report), analysis. **Depends on.** none; start at once.
- **Done when.** The agreement report exists and the owner has reviewed every disagreement (gate G9).
- **Verify.** L4.

## D. Order of work

1. WP16 first (safety), and WP20 in parallel (it needs the owner's labels and gates the threshold work).
2. WP13 and WP15 in parallel.
3. WP14 after WP13.
4. WP17 after G7.
5. WP18 after WP13 and WP14; WP6 onward from the main spec resumes after that.

## E. Gates added

| Gate | Decision |
|---|---|
| G7 | Coarse-stretch flag default (recommended off) |
| G8 | Preview mod behavior and MO2 edits |
| G9 | Sign off the compare v2 thresholds (B3) and the temporary-pose caps after calibration, and only after WP20 shows the judge agrees with visual inspection |

## F. Data the human supplies for calibration

- Received: the two scorecards of 2026-12-05 (runs 171528 = baseline, 173309 = coarse-stretch run); the values in B2 and section G come from them.
- Still needed: confirm the hard-case list and canary set in section G (gate G3).

## G. Canaries and hard cases

### Definitions

- **Canary.** A shape included in every benchmark run to catch regressions, chosen to cover one failure class. A canary may well be fixable.
- **Hard case (known-hard).** A shape or outfit the human accepts as not worth fixing beyond its current state, because meeting the budget is infeasible within the distortion caps (measured by the WP7 forced-fix trial). Hard cases leave the work queue and the tuner objective but stay in the benchmark with a ratchet (no worse than the accepted baseline). Only the human adds one (gate G3).
- **Helper shape.** A physics collision proxy (`coll_*`, `VirtualGround`). Not visible, so never scored, never a canary, never a hard case (WP19).
- **Candidate.** A provisional, data-only flag: over budget in two runs and moved less than 2 points of confirmed percentage and 0.5 depth between them. Badness alone cannot define "hard": in the 2026-12-05 data 110 of 234 shapes are bad in both runs by a loose test (confirmed 10% or more, depth 5 or more, crush 30 or more, or edge stretch 20 or more). Cost-to-fix (WP7) is the real test.

### Current position (baseline of 2026-12-05, fast mode, worst permanent pose)

- 234 shapes in 10 outfits; four armor families (Blades 50, Nord Plate 60, Steel Pauldron 56, Nordic Carved 28) are 194 of them.
- At zero tolerance: 24 shapes fully clean, 40 within 1% of contact vertices, 103 above 10%, 30 above 20%. The 99% target is a long-term goal, not a current gate.
- Clipping is mostly real, not noise: max depth is at most 0.25 for 13% of shapes, 1.0 for 28%, 2.0 for 55%, 5.0 for 89%.
- The coarse-stretch run changes the medians very little (confirmed 3.62% to 3.57%; permanent edge-stretch 90th percentile 14.4 to 13.0), but under compare v2 it gives 44 improved, 52 regressed, 36 mixed and 102 drift or same shapes.

### Starting hard list [HUMAN]

**Empty.** Queen Marika's Dress was proposed as hard (thin, physics-heavy), but the owner reports it looks the cleanest outfit in BodySlide, while the judge scores it as clipping in every pose (outer dress 2.9% confirmed at HyperBody with depth 1.8, up to 8.4% at HyperPlus; inner lining 8% to 20%; neck 6% but only 0.1 deep). Until the judge is validated against visual inspection (WP20), nothing is declared hard, and the dress is a **judge-validation canary**, not a hard case.

### Proposed starting canaries [HUMAN]

| Class | Shape |
|---|---|
| Deep clip | Steel Pauldron Armor / Abs 7 (depth 14.8, confirmed 28%) |
| Broad shallow clip | Blades Armor / B2 Front (confirmed 47.6%, depth 0.7) |
| Spike proxy | Blades Armor / T1 Right (edge stretch 30) |
| Crush | farmclothes01 / torso_0 (94 crushed triangles) |
| Smear | wench / WenchSkirtTrim (45% smeared) |
| Strap | Imperial Light Armor / T1-strap (identical mesh in Medium; one entry) |
| Rigid plate | Nord Plate Armor / Abs 1 |
| Judge validation | QueenMarika_Dress (judge says clipping, owner sees clean) |
| Coarse-stretch regressors | Blades Armor / Breastplate base; Steel Pauldron Armor / T7 |
| Controls (fully clean) | Nord Plate Armor / T1 buckles, T2 buttons, T3 plate left, T9 plates |
