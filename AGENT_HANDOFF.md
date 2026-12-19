# DV Outfit Converter — agent handoff

**Checkpoint 2026-12-18.** Start here, then read [R1–R7 and geometry invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) and the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). Find prior commands, run IDs, and rejected approaches in the [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md).

## Current checkpoint

**Production remains H9b.** WS5 is active on `ws5/solver-v2-prototype`. The owner runs fresh native asset tests and authorizes any production adoption.

| Shape | Verified status | Next decision or experiment |
| --- | --- | --- |
| Imperial Light Gorget | P18j passed all 27 poses in a fresh native shadow. All 44 remapped sliders reproduced cached scores exactly. Zero confirmed penetrations, penetrating triangles, body pokes and spikes across the panel. | Keep as a positive control. Use `ws5_probe_20261218_185955_895_p22280/Gorget_P18j_NATIVE_SHADOW` for isolated inspection. [Native result](docs/WS5_EXPERIMENT_HISTORY.md#p18j-fresh-native-shadow-validation) |
| Steel Breastplate | P17i cleared spike 536 with five pinned poses preserved within float32 rounding. Its best spike-clearing candidate still missed 260 full-Winter samples by up to 0.001087u. No candidate reached stress replay. | Test a different clearance-preserving target over the affected area before another slider fit. [P17i](docs/WS5_EXPERIMENT_HISTORY.md#p17i-steel-redistribution-over-existing-local-slider-support) |
| Blades T4 | Cached transfer passed 0/8 anchors. `Breasts` and `BreastsNewSH` ranked first in the pre-stress omission assay. Native tracing also attributed a major share of added folds to the first BustierXL calibration. | Use T4 for the separate P19 stress redistribution test. [Transfer and attribution](docs/WS5_EXPERIMENT_HISTORY.md#p16b6-cross-outfit-transfer) |
| Imperial Light Cloak-main | Cached transfer passed 0/8 anchors. Full Plus improved from 44 to 4 confirmed vertices and 51 to 1 body pokes. The remaining endpoint penetrations are at extremity-locked vertices, with no movable two-ring support. | Audit an alternative baseline or review an extremity-specific hypothesis separately. [Lock diagnosis](docs/WS5_EXPERIMENT_HISTORY.md#p16b7-cloak-main-locked-contact) |

**Verified replay caches.** Steel `ws5_probe_20261218_044147_721_p38608`, Blades T4 `ws5_probe_20261218_045409_016_p26192`, Cloak-main `ws5_probe_20261218_050603_690_p21948` and Gorget `ws5_probe_20261218_051431_810_p6160` all reproduce H9b bytes and all 27 guard scores. Use `--verify-zaps` for the three captures preceding the Gorget selection change. The Gorget source targets are in `ws5_cached_20261218_163740_635_p22848/assembled_targets.npz`, with the passing codec candidate in `ws5_cached_20261218_183248_375_p26004/smear_0.25.osd`. [Cache procedure](docs/WS5_EXPERIMENT_HISTORY.md#p16a-native-replay-cache)

**Remaining stages.** P17 geometry feasibility, P18 shared-slider reconstruction beyond Gorget, P19 stress redistribution, and P20 cross-outfit and pack validation. P16c panel-wide matched-sample reporting is advisory. The execution plan documents the work and the owner-controlled production decision. [Remaining stages](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md#remaining-ws5-stages)

P15c finished on Steel Breastplate with byte and H9b replay parity. All 29 preliminary spike-reducing patches were checked. Five fell below the minimum editable patch support after tucked protection. The other 24 still removed spikes but failed sampled clearance at full Winter. No candidate reached stress replay. Keep H9b and close the full-strength two-ring reference transport trial. See the [P15c result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p15c-reference-patch-batch).

P15b finished on Steel Breastplate with byte and H9b replay parity. Of 162 centers, 29 produced a clean preliminary spike reduction. The finalist at vertex 517 still removed spikes 528 and 536 after tucked protection, but failed sampled full-Winter clearance at 6,222 of 14,588 points. Keep H9b. The remaining 28 candidates were screened for spike changes only. A follow-up can test their clearance before ranking finalists for replay. See the [P15b result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p15b-reference-patch-search).

P15a finished on Steel Breastplate with byte and H9b control replay parity. The reference-transport patch centered at vertex 385 had a 19-vertex interior after protections. It removed no full-Winter spike and introduced one at vertex 384, increasing the pre-stress count from 188 to 189. The candidate stopped before clearance checks or stress replay. Keep H9b. See the [P15a result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p15a-reference-patch-trial).

P14d finished on Steel Breastplate with byte and H9b control replay parity. Four of 129 projected edits removed a full-Winter spike without adding one. All four failed clearance at full Winter, so no candidate reached stress replay. Three increased 99th-percentile penetration depth by 0.0010 to 0.0040u. The fourth fell 1.053u short of its sampled clearance threshold. Keep H9b. Close this projected one-ring direction trial and investigate local reconstruction from the reference deformation. See the [P14d result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p14d-clearance-projection-trial).

P14c finished on Steel Breastplate with byte and control replay parity. Of 129 independent full-strength edits, 15 removed a spike without introducing one. All 15 failed pre-stress clearance: 11 on sampled clearance and four on 99th-percentile penetration depth. No candidate reached stress replay. Keep H9b. The result covers one direction and strength per vertex. See the [P14c result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p14c-individual-pre-stress-edits).

P14b finished on Steel Breastplate with byte and control replay parity. All three scales of the shared one-ring edit failed the clean full-Winter spike screen before candidate clearance checks or replay. Keep H9b. See the [P14b result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p14b-pre-stress-clearance-trial).

P14a failed on Steel Breastplate after matching the recorded P13a control. Serialized spikes fell 2,553 → 2,095 and folds fell 3,027 → 2,536. Confirmed penetration rose 738 → 816 and body poke rose 2,668 → 2,905. The injected edit already raised incident penetrating triangles before stress, and replay changed protected rows in all 38 changed output fields. Keep H9b and close replay of this P13a edit. A future pre-stress trial should select edits from the pre-stress mesh with surface-clearance constraints. See the [P14a native result](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p14a-pre-stress-timing-trial).

### P14a timing trial

Test whether applying the same repair **before** stress lets normal calibration recover clearance while retaining a spike reduction. Start with Steel Breastplate (Bouncy). Use the mutually exclusive `--native-pre-stress-authored-repair` trial flag. Keep the original training weights, limits and judge.

- In `tools/ws5_native_correction.py`, require byte parity and bitwise unmodified `ws5_upstream.replay` first. Reproduce P13a in memory. Extract its exact accepted vertex edits after local rollback (the overall candidate failed). Use the same OSD-decoded XYZ difference and support for the timing comparison. Verify the control matches the recorded 69 changed vertices and pose counts under the same inputs before interpreting differences.
- Add that difference to a copy of the post-limiter, pre-stress `BreastsNewSH` field. Keep fixed context evaluation-only. Measure the stacked poses before and after injection, including spike IDs, incident triangle penetration and body poke. This is a timing diagnostic using final-output information. A deployable version would need to select edits from pre-stress data alone.
- Replay unchanged stress, pose stretch and recalibration. Materialize using the existing P12 replay path. Compare serialized output to H9b and the post-stress control across all 27 guards. Track spikes removed, newly introduced and restored by stress. Report changed fields, guard regressions, runtime and peak memory. Require fewer full-Winter and aggregate spikes, intact protections and all strict gates for a shadow pass. Keep H9b on failure.
- Test zero-edit equivalence, immutable capture, protected rows, missing context, and a case where vertex checks pass but body poke regresses. Include CLI exclusivity and compact report coverage. Only consider Blades after reviewing Steel.

## Earlier checkpoints

P10d tested local body-normal corrections on Imperial Light **Cloak-main** and failed the strict gate. At full Plus and 28°, buried cloth was 74.80u² for H9b, 45.32u² for P10b, 64.72u² for P10c and 63.88u² for P10d. In P10d, the strain projection removed most of the unguarded clearance gain, folds regressed in six poses, and 11 already-strained edges exceeded the serialized growth tolerance. The direction trial is closed. Winter still shows a pointed central fold, and Gorget still clips or folds. See the [run history and commands](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-cloak-main-runs).

## Stress and authored morph experiments

**P11b passed on native Blades T4. P11c starts with stress-stage distortion attribution.** Blades T4 matched traced/untraced bytes on 83 editable blocks and reconstructed all 27 guard poses. At full Winter weight, confirmed penetration fell from 554 to 37 between pre-stress and disk, while spike vertices rose from 214 to 243 and folds from 270 to 443. Fold counts rose in all 27 poses. See the [run history and command](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p11b-blades-t4-check).

The working hypothesis is that some converter-generated corrections accumulate or conflict across shared sliders. The actual OBody + WinterWeight stack, including signed weights and values above 1, is required. Choose any rewrite scope after a harmful stage is isolated and reproduced.

P11c on Blades T4 traced 1,783 of the first BustierXL call's 1,986 persistent fold occurrences to its first redistribution pass. In the training pose, the raw first push raised folded triangles from 68 to 151 and redistribution raised the count to 153. P12a tests a half-strength first residual in shadow replay, with the original training poses, later calls, protections and editable fields. Native scoring compares the OSD-round-tripped candidate with H9b across all 27 guards and keeps production H9b as the fallback. See the [P12a command and report](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p12a-blades-t4-trial).

P12a completed and failed the strict gate on native Blades T4. Halving the first residual cut total fold occurrences by 22 and spikes by 10, with worse folds in 8 poses, worse worst-edge stretch in 26, and 673 tucked vertex-pose occurrences with increased depth. Full Winter folds fell 443 → 436 while body poke rose 6 → 11. Retain H9b and close uniform half-strength attenuation on this evidence. See the [native verdict](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p12a-blades-t4-trial).

P12b returned the original residual on Blades T4. The first raw push introduced 90 fold triangles, with seven vertices eligible for attenuation. The local trial could not remove a fold without adding distortion, and no serialized sliders changed. Keep H9b and move to cross-shape attribution on Steel Pauldron / Breastplate (Bouncy). First determine how much distortion is already present before stress and whether the first BustierXL residual is implicated there too. See the [Steel Pauldron command](docs/WS5_EXPERIMENT_HISTORY.md#steel-pauldron-cross-shape-attribution).

The Steel trace passed native parity on 90 editable blocks and all 27 poses. Of 2,553 final spike occurrences, 1,991 were already present before stress, including 1,917 at conform input. With the same fixed fields, authored inputs alone reproduced 1,550 of those 1,917. `BreastsNewSH` was the largest signed contribution at the strongest full-Winter witnesses. P13a tests a capped one-ring adjustment to that one existing field on the serialized H9b anchor. Keep protected mesh groups and sampled tucked supports fixed, and check all 27 native guards. See the [P13a command](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p13a-authored-spike-trial).

## Working rules

- Use [`ws5/solver-v2-prototype`](https://github.com/GreyCaliber/Outfit-Converter-Local/tree/ws5/solver-v2-prototype). H9b on main is engine `ac79f3`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`, fingerprint `5f532ce1a946`. The shadow harness uses observer-aware engine `5bd0c127821a`. Verify replay parity, judge, config, and inputs before comparing.
- Request Codex review only when likely to add worthwhile insights, rather than as a mandatory gate on every step. Gemini implements the scoped diagnostics and runs synthetic tests. The owner runs native tests and pushes commits.
- Run one hypothesis at a time. Preserve `.dv_bench/experiments.jsonl`, original assets, and per-shape fallback. Default probe output lists the run, result, and compact report or atlas. Use `--verbose` for console detail, or open `probe.json` and `conversion.log` for diagnosis. Treat conversion or target-match errors as harness failures.
- Favor fit at full WW while preserving garment appearance and intentional contact. Large holes and severe folding or stretch matter more than small skirt clipping. Edit existing per-slider XYZ deltas and evaluate existing fixed fields without editing them. Preserve weights, topology, tucked and inward-lining protections, charms, rims, knots, weld/seam/tube coupling, one-sided midline rules, and Tier 3 isolation, especially BVoreL/R.
- Sweep base + t × WW at t=0…1 in .1 steps for BustierXL and PlusOnBaphomet. Add configured WinterOnBustier (.70), configured PlusOnBaphomet (.75), PlusXLOnly, and two Tier 3 poses for 27 native guards. Use raw weights, including values above 1.
- Keep judge 1.4 independent. Report divergence from native visual judgment and use the existing hard gates.

## Adoption gates

Owner approval requires zero passing-control or Tier 1 regressions, equal or later first failure on at least 90% of shapes, at least 30% fewer shapes with confirmed penetration or spikes across the sweep, runtime within 2×, and two deterministic runs. Report peak RSS against the soft 1.5 GB per worker target. The owner controls production adoption, golden recording, and acceptance.

## Code map

`tools/ws5_probe.py` runs shadow diagnostics. `tools/ws5_stress_trace.py` traces the stress stage. `tools/ws5_native_context.py` reconciles fixed fields for native replay, `tools/ws5_native_audit.py` reconstructs the native atlas, and `bench/Metrics.py` supplies the judge. See the execution plan for the other workstreams.
