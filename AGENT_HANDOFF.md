# DV Outfit Converter — agent handoff

**Checkpoint 2026-12-17.** Start here, then read [R1–R7 and geometry invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) and the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). Find prior commands, run IDs, and rejected approaches in the [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md).

## Current checkpoint

H9b remains production. P10d is the latest completed native experiment. It tested local body-normal corrections on Imperial Light **Cloak-main** and failed the strict gate. At full Plus and 28°, buried cloth was 74.80u² for H9b, 45.32u² for P10b, 64.72u² for P10c and 63.88u² for P10d. In P10d, the strain projection removed most of the unguarded clearance gain, folds regressed in six poses, and 11 already-strained edges exceeded the serialized growth tolerance. The direction trial is closed. Winter still shows a pointed central fold, and Gorget still clips or folds. See the [run history and commands](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-cloak-main-runs).

## Next experiment

**P11a is complete and synced (`tools/ws5_pre_stress_trace.py`, synthetic-tested); P11b (`--native-correction-trace` in `tools/ws5_probe.py`, `tools/ws5_native_correction.py`) is wired and ready for native canary verification.** WS5 now focuses on attributing defects in the original morph engine. The existing observer captures fields after single-slider conforming and stretch limiting. P11a captures those earlier stages; P11b verifies traced/untraced OSD byte parity and runs signed per-pose stage decomposition across all 27 native guards with complete fixed-field context. P11c uses those captures to identify where defects first appear. Start with the [Gemini handoff](docs/GEMINI_WS5.md).

The working hypothesis is that some converter-generated corrections accumulate or conflict across shared sliders. The actual OBody + WinterWeight stack, including signed weights and values above 1, is required. Choose any rewrite scope after a harmful stage is isolated and reproduced.

The first P11b Blades T4 run passed the traced/untraced block comparison, then stopped on observer-to-disk mismatches for `Belly`, `BigBelly`, and `RibsMore_v2`. The owner can rerun Blades T4 with the added diagnostics. The failure summary now compares the expected and actual OSD payloads before temporary outputs are removed. See the [run history and command](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-p11b-blades-t4-check).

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
