# DV Outfit Converter — AI agent handoff

**Checkpoint:** 2026-12-17. Read this first, then [the technical reference](Readme.md) (especially R1–R7) and [the execution plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md). The owner authorized local asset testing for this session. No WS5 candidate has been adopted.

## 1. Repository and working agreement

- GitHub: [GreyCaliber/Outfit-Converter-Local](https://github.com/GreyCaliber/Outfit-Converter-Local). Work on **`ws5/solver-v2-prototype`**, not `main`. P9b was introduced at `9663259265a181fe03652ba795dd387debe005f9`; subsequent handoff/diagnostic housekeeping commits are expected.
- Production comparator is exact H9b, engine `ac79f3`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`, fp `5f532ce1a946`. Experimental branch has observer-aware engine `5bd0c1` (fp `5bd0c127821a` for previous matched inputs); it is not a different production solver. Validate fingerprint, config, inputs and judge before comparison.
- The owner prefers direct GitHub commits to the experimental branch and uses GitHub Desktop for fetching/switching. Do **not** send routine Git pull instructions, merge to main, overwrite local experiments or change golden baselines unapproved.
- Local Windows root: `D:\Modlists\Tools\Outfit Converter`. Python 3.10.11 with NumPy 2.2.6, SciPy 1.15.3 was used; newer Python is installed but unnecessary. Reference outfits, presets, NIF DLLs, MO2 and native BodySlide previews reside locally. The agent normally cannot run asset-dependent gates; the owner can. Supply one exact PowerShell command and the small required artifacts, not repeatedly the same full logs.
- Keep one hypothesis per run; preserve `.dv_bench/experiments.jsonl` and run provenance. Prefer compact `probe_summary.json`, exact run ID and requested atlas; inspect full `probe.json`/conversion.log only when needed. No routine OBJ dumps. Never treat synthetic tests or a shadow-accepted region as production acceptance.

## 2. Goal and non-negotiable constraints

Convert Skyrim outfits to the Devourment/3BA reference body and fit the full in-game preset range. Hybrid priority: retain garment appearance and intentional contact, but favor clean fit at 100% WW over optimal fit around 70%. The owner considers small skirt clipping relatively unimportant; large visible holes and severe folding/stretch matter. A fitted strap may sink slightly into skin rather than float out as a giant ring; this observation is not a blanket license to penetrate or relax gates.

Edit **existing per-slider per-vertex XYZ deltas**, not preset weights or one scalar per slider; no invented corrective morphs, no topology changes in this solver project. Normal legacy transfer of genuine reference sliders is separate. Keep existing fixed fields unchanged, rest-tucked protections, inward linings, charms, rims, knots, weld/seam/tube transitive coupling, one-sided midline crossing rule and Tier 3 isolation. Keep original assets read-only, rollback per shape and respect R1–R7. Midline protection is not X=0 for all chest corrections.

Preset model: base + t × WW, not a uniform scale of the base. Sweep both BustierXL (Wenchbody Bustier + WG1.2) and PlusOnBaphomet (Baphomet Plus + PlusXL) at t=0..1 by .1. Configured WinterOnBustier uses .70 and configured PlusOnBaphomet .75; do not confuse those with full endpoints. Include configured stacks and PlusXLOnly in 25 guards, and configured Tier 3 poses in the 27-pose native guard set. Raw weights above 1 are real and cannot be clamped. Preserve Tier 3-specific fields, particularly BVoreL/R.

Judge 1.4 is independent, and the older agreement audit was only 11/18 for clipping and distortion; true native visual results take precedence when metrics disagree. Keep hard gates and report disagreement rather than changing thresholds to pass an experiment.

## 3. How we reached this checkpoint

The complete chronological record, including failed trials, commands, run IDs and numbers, is [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md); WS0–4 are in the execution plan.

| Stage | Outcome |
| --- | --- |
| WS0–WS3 | Audit/golden, judge 1.4, continuous sweep and feasibility ceiling completed. Ceiling labels are proposals until owner confirms. |
| WS4 | H9b retained. H11b reduced spikes but regressed 23/35 canaries, 0 better. Owner deferred cleavage/breastplate and collar work, authorized WS5. |
| WS5 A1/P0–P5 | Isolated SolverV2 linear projection and regional optimization. Rank 4 across the original two sweeps; long iterations worsened geometry, strict edge/dihedral/floor constraints left little useful slack on coarse Breastplate, large LPs timed out. Feasible individual rows do not establish joint feasibility. Do not repeat purely numerical tuning of that same pocket. |
| P6 | Cross-outfit Skirt, Gorget and Cloak-main regional/guard experiments. Some regions shadow-accepted, but owner saw no significant improvement in native previews. |
| P7 | Stress trace implicated the first Winter/Plus calls in much of added worst-edge stretch; full-endpoint and base-preserving replays improved some counts but not the actual visible defect. Rejected. |
| P8 | Reference-only visibility audit missed the owner's large holes. Native on-disk reconstruction reproduced them. Observer vs actual OSD cloth positions differed .779–.955u max, .315–.381u RMS; localized body depth mismatch also existed. |
| P9a | Missing fixed weighted garment fields were identified as the dominant discrepancy for Cloak-main. Adding them to shadow context significantly improved native visibility at configured Plus, but geometry and tucked gates failed. Rejected. |
| P9b | Raw replay reduced central burial but failed safety checks. Both protected candidates exceeded the serialized base drift limit and fell back to H9b before scoring. |
| P9b1 | Group rollback cleared serialization. Both protected candidates failed the native guards. |
| P10 | Direct native patch repair failed geometry guards. |
| P10b | Joint strain constraints prevented new threshold crossings. Worst-edge stretch and other geometry guards still failed. Keep H9b. |

`SolverV2.py` exists as a standalone prototype; the planned production `SOLVER_V2` flag/integration is not an adopted path. Observer and probe are diagnostics only; actual converted output is H9b. No production behavior change has been authorized.

### Visual observations (owner corrected earlier shape identification)

Imperial Light **Cloak-main** is the larger problem; **Gorget** also clips/folds. PlusOnBaphomet at full weight has large central clipping; full WinterOnBustier stretches the front panels into a pointed central fold. Repeated baseline vs shadow/rejected Outfit Studio/BodySlide comparisons looked essentially identical to the owner. The early ring-like screenshot was not reliable shape identification. The native diagnostic atlas subsequently reproduced the central clipping much better than the original reference-body audit. It is geometry-only, untextured, does not render other garments, uses Bench zap selection and treats unspecified non-zap weights as zero. It is not an exact MO2/BodySlide screenshot substitute.

### P9a: key evidence and remaining problem

Run `ws5_probe_20261216_232831_072_p30536`, 73.9s, ~1.04 GB peak. All editable-field parity checks passed. Nine native-only fixed fields mattered: VanillaSSEHi/Lo (weighted max 1.149/.873u, RMS .443/.363u), NippleUp (.513u max), NippleDistance/Down/Size, LabiaTightUp, CBPC, CrotchGap. These were present in actual disk morph data but absent from the solver pose context. Existing ignored fields must be **evaluated, not made editable**.

Configured Plus at 28° elevation, central buried cloth area (u²):

| Garment / body | Area |
| --- | ---: |
| Observer / reference | 0 |
| Observer / native | 0.72 |
| Disk / reference | 39.08 |
| Disk / native (H9b) | 42.56 |
| Fixed-context replay / native | 6.96 |

This separates garment context from native-reference body difference: corrected context helps at configured Plus by 83.6%, but full Plus only 74.80 → 63.16 (15.6%). Across guards, confirmed 365→196, body poke 244→95, crush 437→238; spikes 35→68, folds 563→604; 17 new raw confirmed, 1,907 worsened tucked vertex-pose occurrences, 5 individual-slider geometry regressions. Twenty-three existing fields changed; BVoreL/R suppressed. **Not acceptable**, despite proof of the context hypothesis. Do not promote P9a.

## 4. P9b and P9b1 results

Local run `ws5_probe_20261217_121538_542_p32112` matched H9b replay. At 28° the raw candidate reduced buried front cloth from 74.80 to 22.36u² at full Plus and 42.56 to 0u² at configured Plus. All 27 poses had more stretched edges and 1,898 tucked vertex-pose occurrences worsened. Keep H9b.

**The protected atlas columns show H9b fallback.** Full and half serialized base drift peaked at 3.1772e-5 and 2.7535e-5u against the 2e-5u limit. Neither received a native judge score. P9b1 tests whether reverting only coupled groups that violate base drift lets the protected variants reach scoring under unchanged gates.

**P9b1 rejected.** Run `ws5_probe_20261217_121831_558_p32560` reverted 4 full and 8 half groups. Both passed serialization and reached all 27 poses with zero worsened tucked occurrences. At full Plus 28°, protected full and half still buried 63.40 and 68.96u². They added 5 and 1 raw confirmed vertex-pose occurrences and regressed geometry on 3 and 4 individual sliders respectively. Keep H9b.

Reproduce P9b1 from the converter root (omit the last flag for P9b):

```powershell
python tools\ws5_probe.py --expect-engine 5bd0c1 --probe-osp "Bikini Rep-Imp Light" --probe-shape "Cloak-main" --native-endpoint-replay --native-endpoint-serialization-repair
```

If fingerprint mismatches, stop and check selected branch, not the fingerprint guard. Request the generated `probe_summary.json` and `native_endpoint_atlas.png` from `.dv_bench\runs\ws5_probe_<id>\`. Full `probe.json` is optional for diagnosis. A conversion failure/no matched shape is not a solver outcome; inspect conversion.log. Earlier `_LazyEngine(...margin=...)` crash was a replay harness issue since fixed.

P9b shares exact H9b control and native fixed-context reconciliation, trains Winter/Plus at 1.0, then compares raw replay to protected full/half variants. It preserves raw replay null-space via least-change projection onto zero-base and endpoint displacement targets, permits existing active editable non-Tier3 sliders, freezes native **or** reference rest-tucked sample supports on a worst-pose .75u grid and locks/seam/tube groups, uses two .30 group smoothing steps and common cap/midline attenuation, checks actual quantized OSD. The full raw replay is only an upper-bound diagnostic, not a safe export.

Read atlas columns in documented order (verify JSON metadata): `h9b_native`, `full_native`, `protected_native`, `protected_half_native`, `full_reference`, `protected_reference`. Compare matching preset and 0°/28° views at the same scale. Compare central buried area/largest patch, coverage, full visible shape, configured and full endpoints, and all native guard metrics. Inspect projection errors/base drift, frozen groups, caps, individual geometry and native judge regressions. An attractive endpoint alone is insufficient. Reproduce in real BodySlide before adoption.

### P10 rejected — keep H9b

Run `ws5_probe_20261217_122949_401_p29132` targeted the connected buried patch at full Plus 28°. Buried area went from 74.80 to 60.56u². Eight distinct edges crossed the strain threshold after rollback. The validation agent still saw a large gap and jagged edges in `native_patch_atlas.png` (H9b left, patch right). No owner preview warranted. The first fingerprint inherited an empty input list and default judge label 1.0 despite running Metrics 1.4.

Use repeat `ws5_probe_20261217_123230_177_p32044` for P10 comparisons. The corrected fingerprint `141dffe30ff0` records engine `5bd0c127821a`, judge 1.4, one OSP, one mesh and 27 guards. It excludes native body and morph contents, scoring settings and diagnostic source. The Cloak-main JSON matched except for atlas path and the PNG was byte-identical. Separately, 124 tests passed.

Reproduce P10 with the following command.

```powershell
python tools\ws5_probe.py --expect-engine 5bd0c1 --probe-osp "Bikini Rep-Imp Light" --probe-shape "Cloak-main" --native-patch-repair
```

### P10b rejected — keep H9b

Run `ws5_probe_20261217_123951_407_p22116` matched P10 fingerprint `141dffe30ff0` and H9b replay parity. One factor per coupled group scaled its corrections jointly across sliders. Both passes constrained edges that passed at H9b across all 27 poses. At full Plus 28°, buried area was 45.32u² versus 60.56u² in P10 and 74.80u² in H9b. P10b recorded zero new strain threshold crossings, raw confirmed penetrations or worsened tucked vertices after serialization. Worst-edge stretch still regressed in 19 poses, folds in 10, smear in seven, crush in five and spikes in one. Two individual sliders also regressed. The strict shadow gate failed.

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --probe-osp "Bikini Rep-Imp Light" --probe-shape "Cloak-main" --native-patch-repair --native-patch-strain-guard
```

If WS5 resumes here, use the P10b artifacts to distinguish worsening on edges already above the H9b strain threshold from fold regressions. Compare the affected locations and poses before selecting another hypothesis. Astra plans and reviews, with separate agents for implementation and validation.

Repeat `ws5_probe_20261217_124109_567_p34728` matched the fingerprint, shape JSON apart from atlas path, and atlas bytes. Separately, 126 unit tests passed.

### Historical P9b decision tree

1. **Raw improves and protected improves safely:** test native context parity and protected approach on other shapes (Gorget; Breastplate (Bouncy); Skirt/T1-strap; Blades T4; WenchChest/Nordic T3). Assess user-visible impact, then full canary and pack gates. Do not overfit one cloak.
2. **Raw improves but protected loses the gain:** quantify locked/tucked supports, attenuation, residual endpoint error, and geometry conflicts. Rather than another endpoint-proxy tuning loop, try a direct joint native visibility objective (area-weighted coherent buried patches, not raw row counts), anchor poses with adaptive violated-row guards, smooth regional displacement, relinearize and validate all poses with native geometry, tuck/midline/strain constraints. Keep per-shape fallback and existing slider fields only.
3. **Raw does not materially improve full Plus:** stop replay tuning. Investigate upstream collision/binding/transport on actual outfit body and complete fixed pose context; cannot blindly substitute native body vertex ids for reference bindings. If dense actual geometry/strain ceiling still prevents safe visible repair, report mesh-limited evidence for owner classification; topology replacement is out of current scope.
4. In any case, generalize fixed-context loading separately: load/evaluate existing non-zap OSD fields used in pose weights even when excluded by transfer keyword filters, respect OSP defaults/inversion and zaps, preserve editable whitelist, never invent ignored sliders or replace their values. Confirm serialized pose parity and cross-outfit behavior. Keep production off/flagged until gates pass.

Acceptance remains owner-controlled: zero passing-control/Tier 1 regressions; equal/later first-failure t on >=90% of shapes; >=30% fewer shapes with any confirmed penetration or spike across sweep; <=2x runtime; deterministic two runs. Memory ~1.5 GB per worker is **soft** (owner permits higher if needed); report peak RSS and concurrency implications. No golden record/accept without approval.

## 5. Code map and maintenance

- `MorphEngine.py`: H9b binding/transport/pushout/calibration; `Converter.py`: conversion, staging, OSD serialization, WS5 observer. Do not change casually.
- `SolverV2.py`: isolated constrained projection; `tools/ws5_probe.py`: shadow harness and CLI; `tools/ws5_upstream.py`: control replay and stress trace; `tools/ws5_native.py`: native asset reconstruction.
- `tools/ws5_surface_audit.py`: projected visibility; `tools/ws5_native_audit.py`: actual body/cloth atlas; `tools/ws5_native_context.py`: fixed-field parity and P9a; `tools/ws5_native_endpoint.py`: P9b.
- `bench/Metrics.py` (independent judge), `bench/Bench.py` (sweeps/golden/zaps), `bench/Report.py` (comparison/logging), `Config.py` (real paths and presets).
- `docs/WS5_EXPERIMENT_HISTORY.md`: full archived WS5 timeline. `DV_Outfit_Converter_Architecture_Analysis.md`: original design, not current runtime implementation.

Local owner checks, when relevant:

```powershell
python -m unittest discover -s tests -v
python bench\Bench.py golden check
python tools\update_docs.py
```

Avoid broad production housekeeping before golden validation (WS6 list remains in the plan). Handoff cleanup caches diagnostic body raster/colour buffers per pose/camera across atlas columns; tests verify cached vs uncached results and no mutation. No asset-based timing/golden claim for this cleanup; production solver is unchanged.
