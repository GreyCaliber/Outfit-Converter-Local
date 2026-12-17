# DV Outfit Converter — agent handoff

**Checkpoint 2026-12-17.** Start here, then read [R1–R7 and geometry invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) and the [execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). Find prior commands, run IDs, and rejected approaches in the [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md).

## Current checkpoint

H9b remains production. On Imperial Light **Cloak-main** at full Plus and 28°, P10b reduced buried cloth from 74.80 to 45.32u² and avoided new strain threshold crossings across all 27 poses. Worst-edge stretch and folds still regressed, so P10b failed the strict gate. Winter still shows a pointed central fold and Gorget also clips or folds. The native atlas previews untextured serialized geometry with bench zap selection and explicit pose weights.

The [geometry audit](docs/WS5_EXPERIMENT_HISTORY.md#reproducing-the-cloak-main-runs) traced all 19 worst-edge regressions to three edges that were already strained under H9b. None shared a vertex with a newly folded face in the same pose. The next candidate would cap growth of already-strained edges at their H9b lengths within the existing coupled solve, then measure remaining burial and fold changes separately.

## Working rules

- Use [`ws5/solver-v2-prototype`](https://github.com/GreyCaliber/Outfit-Converter-Local/tree/ws5/solver-v2-prototype). H9b on main is engine `ac79f3`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`, fingerprint `5f532ce1a946`. The shadow harness uses observer-aware engine `5bd0c127821a`. Verify replay parity, judge, config, and inputs before comparing.
- Astra plans and reviews. Separate agents implement and validate. The owner authorized local asset tests for this session. Push via Git commands or leave the local commit for the owner to push with GitHub Desktop.
- Run one hypothesis at a time. Preserve `.dv_bench/experiments.jsonl`, original assets, and per-shape fallback. Use the run ID, `probe_summary.json`, and requested atlas. Use `probe.json` or `conversion.log` for diagnosis. Treat conversion or target-match errors as harness failures.
- Favor fit at full WW while preserving garment appearance and intentional contact. Large holes and severe folding or stretch matter more than small skirt clipping. Edit existing per-slider XYZ deltas and evaluate existing fixed fields without editing them. Preserve weights, topology, tucked and inward-lining protections, charms, rims, knots, weld/seam/tube coupling, one-sided midline rules, and Tier 3 isolation, especially BVoreL/R.
- Sweep base + t × WW at t=0…1 in .1 steps for BustierXL and PlusOnBaphomet. Add configured WinterOnBustier (.70), configured PlusOnBaphomet (.75), PlusXLOnly, and two Tier 3 poses for 27 native guards. Use raw weights, including values above 1.
- Keep judge 1.4 independent. Report divergence from native visual judgment and use the existing hard gates.

## Adoption gates

Owner approval requires zero passing-control or Tier 1 regressions, equal or later first failure on at least 90% of shapes, at least 30% fewer shapes with confirmed penetration or spikes across the sweep, runtime within 2×, and two deterministic runs. Report peak RSS against the soft 1.5 GB per worker target. The owner controls production adoption, golden recording, and acceptance.

## Code map

`tools/ws5_probe.py` runs shadow diagnostics. `tools/ws5_native_patch.py` implements P10/P10b, `tools/ws5_patch_geometry.py` attributes geometry changes, and `tools/ws5_native_endpoint.py` houses P9b. `tools/ws5_native_audit.py` reconstructs the native atlas and `bench/Metrics.py` supplies the judge. See the execution plan for production and maintenance workstreams.
