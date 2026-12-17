# Gemini handoff for WS5

## Start here

Work on `ws5/solver-v2-prototype` from checkpoint `3b38081` or its descendants. Follow AGENTS.md and its required reading. Preserve unrelated work. If the checkpoint has moved, reconcile with AGENT_HANDOFF.md before implementing. Run one numbered task per request. Stop at its exit condition and use the short report below. The owner runs Windows/MO2 asset tests and decides adoption. Only request Codex review when likely to provide worthwhile insights (not as a mandatory gate on every step).

**P11a is complete and synced; current task is P11b.** Can we verify untraced vs traced H9b native outputs byte-for-byte and measure signed pre-stress and stress stage corrections across all 27 guards without changing any output? Overcorrection is a hypothesis. A large displacement, a reversal, or an edge getting longer alone does not establish damage.

Keep the actual gameplay loads. Both additive WW sweeps, negative weights, values above 1, configured poses and Tier 3 are required. No preset tuning, profiles, global flag changes, new morphs, edits to fixed fields or replacement engine in this task. Preserve every R7 protection, target whitelist and per-shape H9b fallback. Keep judge 1.4 independent. No changes to originals, main, goldens, acceptance or Hard List.

## Findings that narrow the work

- `Converter.py` around 960–1035 generates missing blocks, selectively upgrades authored blocks and limits editable deltas. Inverted, untouched and fixed fields take different paths. Check `Config.py` function `should_upgrade_existing_slider`. Do not classify every existing slider as patched.
- The observer copies fields around line 1062, **after** that limiter. `tools/ws5_stress_trace.py` starts at stress. Neither shows what the earlier stages contributed.
- `MorphEngine.py` function `conform_single_slider_delta` has distinct generated and authored paths. Generated fields already include rim blending, smoothing and bridge handling before pushout. An authored input is the transformed original block. These starting points mean different things.
- P7a traced most of the measured worst Winter edge growth on Cloak-main and Gorget to two stress calls. P9a found nine missing weighted fixed fields on Cloak-main. P10d starts from serialized H9b and failed. See those entries in WS5_EXPERIMENT_HISTORY.md. No need to repeat the direction trial.

## P11a — Capture earlier corrections (Completed)

Implement an opt-in serial diagnostic in a dedicated `tools/ws5_*.py` module with focused tests. Reuse the scoped interception pattern in `tools/ws5_stress_trace.py`. Keep production files unchanged. This task ends with a tested capture component. Defer CLI wiring and asset runs to P11b.

1. Trace calls to `conform_single_slider_delta` and only its nested `_compute_pushout_vector` calls. Separately trace the single-slider `Converter.limit_delta_stretch` call. Exclude stress calls and body shapes. Use stable shape identity and slider name, handle skipped zero outputs and multiple shapes, and discard unselected state. Never match by vertex count alone.
2. For each selected slider distinguish authored upgrade, generated and unchanged paths. Copy inputs before possible mutation. Capture authored input if present, actual garment at pushout entry relative to rest, returned push vector, final conform delta, and pre/post stretch deltas. Mark unavailable stages explicitly. Do not impute a zero transport baseline for generated fields. Avoid retaining full histories for every shape.
3. Return original results untouched. Verify the captured terminal fields against the pre-stress observer on the same editable keys. Report missing or mismatched fields as harness errors. Keep the raw push separate from the net conform change. They overlap and must never be added as independent corrections.
4. Test generated and upgraded paths, no-push branches, skipped fields, identical-size shapes, in-place mutation, stress exclusion, mismatch detection, cleanup on exceptions and equality with tracing off. Use synthetic fixtures. Include exact test command, counts and runtime. Do not claim native parity.

**Exit** with the tested module, tests and a short explanation of shape matching. If the existing calls cannot identify the selected shape reliably, report the smallest observer extension needed before touching production files.

## P11b — Integrate and verify on native inputs

After P11a completion (requesting Codex review only if likely to add worthwhile insights). Add a mutually exclusive `--native-correction-trace` mode to `tools/ws5_probe.py`, including experiment ID, fingerprints, ledger logging through `Report.append_experiment`, quiet summary, detailed JSON and tests.

- Reuse P9a reconciliation in `tools/ws5_native_context.py` and native loading in `tools/ws5_native_audit.py`. Evaluate fixed fields consistently in all snapshots. Respect OSP defaults, inversion, transforms and zaps. Do not inject fixed context into the live control solve. Abort comparisons on target, conversion, editable parity, engine, input, judge or reconstruction failure.
- Use the existing 27 native guards. Sum signed weighted XYZ changes at each vertex **before** taking norms. Report separately the authored input to conform change, generated push-entry to conform change where observed, single-slider limiter change and stress change. Include counts for unobserved paths. Keep serialization drift separate. Test cancellation with negative weights and weights above one.
- Match traced and untraced H9b outputs byte for byte on comparable generated OSD blocks and verify reconstructed poses using existing tolerances. Write only under the run directory. Report elapsed time, overhead above 10% and peak RSS. No default OBJ exports.
- Supply the owner exact tested CLI syntax for Blades and Steel Pauldron canaries first, then Imperial Light Cloak-main and Gorget. Verify selectors from the repository. Use engine prefix `5bd0c1` only if it still matches the observer control. Stop for owner results.

## P11c — Identify the first damaging stage

Use matched snapshots, fixed vertex/edge/face IDs and the same native poses. Report where a defect first appears, worsens, persists or clears. Include penetration, body poke, folds, strain, spikes, tucked contact and fit. Track defects introduced and resolved separately. For each affected region show the largest signed slider contributions and any later reversal. Do not rank causes using whole-shape displacement alone.

| Evidence | Next single experiment |
| --- | --- |
| Defect already present at generated push entry | Trace transport, rim blending, smoothing and first bridge separately before changing any of them. |
| Defect first appears during authored upgrade or generated correction | Isolate the implicated operation in shadow replay on that path only. Keep structural protections and editable membership identical. |
| Defect first appears during stress | Split residual computation from slider redistribution for the implicated call. |
| Defect appears only after writing | Investigate OSD ownership, transforms, inversion and serialization before solver changes. |
| Parity fails or evidence is ambiguous | Fix the trace or narrow the measurement. Defer behavior experiments. |

## P12 and later — Decide rewrite scope

Run one paired intervention at a time against unchanged H9b. Hold all other inputs, masks, solver budget and 27 guards fixed. Re-evaluate serialized geometry, full WW fit and clean controls. Require Compare v2 for improvement claims. A reversal that removes clipping may be necessary. An intervention that shifts damage elsewhere fails. Preserve the experiment ledger and summarize native findings in the history and handoff.

Consider replacing only a stage whose harmful effect reproduces across shapes. If several stages interact, compare protected transport, pre-stress and final H9b starting points with the same downstream solver, one comparison per run. Retain production H9b and all adoption gates in AGENT_HANDOFF.md.

## Return only this summary (under 200 words)

```text
Task / branch / commit or changed files
Tests / elapsed / native status
Parity / run ID / fingerprint / peak RSS if measured
Strongest finding and any regression, with shape, pose and IDs
Blocker or next single hypothesis
Exact owner command if applicable / compact report path
```

Keep raw logs, arrays and full diffs local. Report the first actionable error and relevant lines if blocked.
