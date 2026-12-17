# DV Outfit Converter — agent handoff

**Checkpoint 2026-12-17.** Start here, then read [R1–R7 and geometry invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) and the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). Find prior commands, run IDs, and rejected approaches in the [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md).

## Current checkpoint

H9b remains production. P10c capped already-strained edges during the coupled solve on Imperial Light **Cloak-main**. At full Plus and 28°, buried cloth was 74.80u² for H9b, 45.32u² for P10b, and 64.72u² for P10c. Across 27 poses, P10c reduced worst-edge regressions from 19 to five and fold regressions from 10 to three compared with P10b. It failed the strict gate. See the [run history and commands](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-cloak-main-runs).

The continuous solve met P10c's caps, while 109 already-strained edges grew by more than the audit tolerance after serialization. The burial and fold trade-off remains unresolved even if serialization is corrected. An owner preview is unnecessary for this rejected candidate. Winter still shows a pointed central fold and Gorget also clips or folds.

P10d changed the requested direction to the local native body normal. The owner rerun completed after the numerical fix and failed the strict gate. Full Plus burial was 63.88u², close to P10c's 64.72u², and fold regressions rose from three to six poses. Worst-edge stretch did not regress, although 11 already-strained edges exceeded the serialized growth tolerance. The strain projection removed most of the unguarded gain. Keep H9b and close the direction trial. See the [native comparison and run history](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-cloak-main-runs).

## Working rules

- Use [`ws5/solver-v2-prototype`](https://github.com/GreyCaliber/Outfit-Converter-Local/tree/ws5/solver-v2-prototype). H9b on main is engine `ac79f3`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`, fingerprint `5f532ce1a946`. The shadow harness uses observer-aware engine `5bd0c127821a`. Verify replay parity, judge, config, and inputs before comparing.
- Astra plans and reviews. Separate agents implement and validate. The owner runs native tests and pushes commits.
- Run one hypothesis at a time. Preserve `.dv_bench/experiments.jsonl`, original assets, and per-shape fallback. Default probe output lists the run, result, and compact report or atlas. Use `--verbose` for console detail, or open `probe.json` and `conversion.log` for diagnosis. Treat conversion or target-match errors as harness failures.
- Favor fit at full WW while preserving garment appearance and intentional contact. Large holes and severe folding or stretch matter more than small skirt clipping. Edit existing per-slider XYZ deltas and evaluate existing fixed fields without editing them. Preserve weights, topology, tucked and inward-lining protections, charms, rims, knots, weld/seam/tube coupling, one-sided midline rules, and Tier 3 isolation, especially BVoreL/R.
- Sweep base + t × WW at t=0…1 in .1 steps for BustierXL and PlusOnBaphomet. Add configured WinterOnBustier (.70), configured PlusOnBaphomet (.75), PlusXLOnly, and two Tier 3 poses for 27 native guards. Use raw weights, including values above 1.
- Keep judge 1.4 independent. Report divergence from native visual judgment and use the existing hard gates.

## Adoption gates

Owner approval requires zero passing-control or Tier 1 regressions, equal or later first failure on at least 90% of shapes, at least 30% fewer shapes with confirmed penetration or spikes across the sweep, runtime within 2×, and two deterministic runs. Report peak RSS against the soft 1.5 GB per worker target. The owner controls production adoption, golden recording, and acceptance.

## Code map

`tools/ws5_probe.py` runs shadow diagnostics. `tools/ws5_native_patch.py` implements P10–P10c, `tools/ws5_patch_geometry.py` attributes geometry changes, and `tools/ws5_native_endpoint.py` houses P9b. `tools/ws5_native_audit.py` reconstructs the native atlas and `bench/Metrics.py` supplies the judge. See the execution plan for production and maintenance workstreams.
