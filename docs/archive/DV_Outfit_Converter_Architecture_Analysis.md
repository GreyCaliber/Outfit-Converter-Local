# DV Outfit Converter --- SolverV2 Technical Specification

**Status:** Historical WS5 design specification (archived). H9b remains in production. The current investigation starts with the original morph engine's single-slider corrections. See the [Gemini brief](../GEMINI_WS5.md).\
**Scope:** Additive, flag-gated prototype\
**Primary implementation target:** `SolverV2.py`\
**Integration point:** `Converter.py`\
**Planned default:** `Config.SOLVER_V2 = False` (production flag/integration not adopted)

For the current implementation and results, see
[AGENT_HANDOFF.md](../../AGENT_HANDOFF.md), the [execution plan](../../DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) and the [WS5 experiment history](../WS5_EXPERIMENT_HISTORY.md). This document records the original design target.

------------------------------------------------------------------------

## 1. Purpose

WS5 will test whether a joint, multi-pose constrained solve can
outperform the current sequential pass cascade without compromising
existing BodySlide behavior, geometry protections, or regression
safeguards.

SolverV2 is an alternative solver path, not a replacement architecture
for the converter. It must reuse the existing binding, morph-transfer,
topology, protection, and OSD-writing infrastructure wherever possible.
It must remain disabled by default and have zero behavioral impact when
disabled.

The goal is to improve clearance on physically fixable shapes while
preserving the outfit's intended construction and appearance. The solver
must not conceal mesh-limited or needs-geometry cases by introducing
severe distortion.

This document consolidates the existing WS5 requirements with the design
clarifications raised during the architecture reviews. Where a
clarification refines the execution plan, that distinction is called out
explicitly.

## 2. Non-negotiable scope

### 2.1 Existing sliders only

SolverV2 may modify only the per-vertex morph delta data belonging to
existing BodySlide sliders already present in the converter's OSD
workflow.

It must not:

-   Create new BodySlide slider definitions.
-   Create new corrective morph definitions.
-   Change BodySlide, OBody, or WinterWeight preset weights.
-   Change the runtime preset stacking model.
-   Treat arbitrary vertex displacement as the final output
    representation.

Preset weights are controlled by BodySlide/OBody/WinterWeight at
runtime. SolverV2 changes the stored morph deltas that those existing
sliders contribute.

### 2.2 Correct optimization variable

For slider (s), let its existing OSD morph delta field be:

\[ d_s `\in `{=tex}`\mathbb{R}`{=tex}\^{N `\times 3`{=tex}} \]

where (N) is the number of outfit vertices. SolverV2 computes a bounded
adjustment:

\[ `\Delta `{=tex}d_s `\in `{=tex}`\mathbb{R}`{=tex}\^{N
`\times 3`{=tex}} \]

and writes the adjusted existing-slider field:

\[ d'\_s = d_s + `\Delta `{=tex}d_s \]

The adjustment is per vertex and per slider. It is not one scalar
coefficient per slider, and it is not a change to the slider's in-game
weight.

The final output must continue through the existing OSD operation/write
path.

### 2.3 Preserve the existing pipeline

-   Implement SolverV2 in a separate `SolverV2.py`.
-   Gate integration through `Config.SOLVER_V2`, defaulting to `False`.
-   Reuse existing `MorphEngine` binding, transport, topology, and
    geometry-protection behavior.
-   Reuse existing `osd_ops` writing behavior.
-   Reuse `bench/Report.py` and `bench/Bench.py` for comparison and
    reporting. Do not create a parallel `bench/Compare.py`.
-   Do not reorganize modules or perform broad refactoring as part of
    WS5.
-   Keep the current solver as the per-shape fallback.

## 3. Execution order and dependencies

The execution plan's workstream order remains authoritative:

1.  **WS3 --- Feasibility Ceiling:** Complete `tools/ceiling.py` outside
    `MorphEngine.py`; score vertices and adaptive triangle samples;
    classify shape-pose cases; obtain owner review on at least five
    spot-checked shapes.
2.  **WS4 --- Phase 4 Completion:** Complete the planned H1--H5
    investigations and any owner-approved conditional calibration
    alignment. Use one hypothesis per run and preserve passing controls.
3.  **Judge validation:** Review the limitations of the current judge
    before relying on automated comparisons. WS1 currently reports
    `ClipAgree: 11/18` and `DistortAgree: 11/18`.
4.  **WS5 --- SolverV2 prototype:** Implement the isolated, flag-gated
    solver and test it first on Breastplate (Bouncy).
5.  **WS5 --- Canary and full-pack testing:** Run the full canary list,
    then the full pack using `tools/ablate.py`.
6.  **Decision gate:** Compare WS4 and SolverV2. The owner decides
    whether to retain the current solver, adopt SolverV2 globally, or
    adopt it selectively.

Do not begin WS5 implementation before WS3 and WS4 acceptance unless the
owner explicitly changes the workstream order.

## 4. Inputs and baseline state

For each shape, SolverV2 should consume the data already produced or
made available by the existing converter:

-   Existing outfit mesh, topology, and shape identity.
-   Existing slider definitions and OSD morph deltas.
-   Existing reference-body binding and transported/conformed morph
    data.
-   Existing single-slider conformance results.
-   Existing base/preset slider weights and the required sweep poses.
-   Existing geometry protections and masks.
-   Existing metrics and accepted comparison baselines.
-   WS3 feasibility classification, where available and owner-reviewed.

The initial state for each slider must be based on
`conform_single_slider_delta` (or the exact existing output of that
operation), not zero deltas and not raw binding deltas.

This initialization is necessary to preserve individual-slider behavior.
A solve initialized from zero could improve combined presets while
damaging the behavior users get when they manipulate individual
BodySlide sliders outside the named stacked presets.

## 5. Pose and slider coverage

### 5.1 Tier 1 and Tier 2 combined sweep

The joint Tier 1--2 solve must evaluate the continuous WinterWeight
sweep:

\[ t = 0.0, 0.1, 0.2, `\ldots`{=tex}, 1.0 \]

on both stacked bases:

-   `BustierXL` (Tier 1)
-   `PlusOnBaphomet` (Tier 2)

The real slider values at 100% must be used. Values above 1.0 are valid
in-game values and must not be clamped or excused.

Both vertices and adaptive triangle-face samples must be checked.
Vertex-only clearance is insufficient for coarse meshes whose triangle
interiors can still intersect the body.

### 5.2 Individual-slider behavior

In addition to the combined preset sweep, validate individual-slider
behavior using the existing single-slider conformed deltas.

At minimum:

-   Preserve the conformed single-slider starting behavior.
-   Check clearance for the active sliders/configurations affected by
    the solve.
-   Detect regressions in individual-slider results even when
    combined-preset scores improve.

The exact set of individual-slider validation poses should be derived
from the existing slider library and benchmark infrastructure. Do not
invent new slider definitions or alter preset weights to construct these
tests.

### 5.3 Shared sliders and cross-base coupling

Many important sliders are shared by `BustierXL` and `PlusOnBaphomet`,
but their weights can differ in magnitude and sign. Examples include
`Breasts`, `BreastsSmall`, `BreastsNewSH`, `BreastCenter`, `BigBelly`,
and `AppleCheeks`.

A shared slider's adjusted OSD delta must remain one coherent slider
definition. The solver must evaluate that same adjusted delta under both
bases' actual weights and across all required sweep poses.

Do not independently optimize a shared slider for each base and then
combine the results. That would create incompatible versions of the same
in-game slider and could invalidate the other base.

## 6. Active slider selection and attribution

Keep the initial active set narrow, targeting approximately 10--15
materially relevant existing sliders, as described in the WS5 execution
plan.

Use the existing attribution logic and thresholds as guardrails:

-   Skip contributions with (\|w_s\| \< 0.05), consistent with WS4 H3.
-   Where applicable, retain the cross-pose attribution eligibility
    threshold (\|w_s\| `\geq 0.25`{=tex}
    `\cdot `{=tex}w\_{`\max`{=tex}}), consistent with WS4 H2.
-   Do not run Tier 3 attribution as part of the Tier 1--2 joint solve.
-   Preserve the initial global cap of `2.0u` on the added per-slider
    delta magnitude, consistent with WS4 H3.

The `2.0u` cap is the initial safety bound, not a claim that every
slider or vertex should use the full allowance. Any proposal to change
it should be supported by measured WS5 results and owner approval.

Corrections should also be bounded in relation to the local residual
penetration and existing rest-edge scale. Avoid allowing a small local
violation to trigger an unnecessarily large morph edit. The precise
scaling rule should be made explicit in the implementation and logged
for review; it must not silently replace the initial `2.0u` global cap.

## 7. Constraint model

### 7.1 Collision is a hard constraint

Collision clearance must not be represented only as a weighted objective
penalty. A weighted penalty can trade residual penetration against
smoothness or silhouette preservation, which is not acceptable for a
shape classified as fixable.

For each required pose, enforce the applicable clearance condition at:

-   Outfit vertices.
-   Adaptive samples across triangle faces, including coarse-face
    interiors.

Use the existing WS5 tucked-region rule:

-   When `rest_sd < -0.05`, use `rest_sd` to preserve the tucked state
    and the R7 behavior.
-   Otherwise, use `binding["target_clearance"]`.
-   Do not replace this rule with `min(rest_sd, PENETRATION_MARGIN)`.

The hard-constraint formulation must preserve the existing meaning of
the clearance targets. If the numerical method uses local linearization
or sequential projections, it must re-evaluate the true geometric
constraints after each update and reject candidates that remain invalid.

### 7.2 Soft objectives

Soft terms may be used to choose among solutions that satisfy the hard
constraints. They must not be allowed to buy collision clearance by
violating a hard protection.

The initial soft objectives should cover:

-   **Deviation:** Stay close to the single-slider conformed deltas and
    preserve existing morph behavior.
-   **Strain:** Limit undesirable edge-length changes and local
    deformation.
-   **Smoothness:** Avoid abrupt vertex-to-vertex changes and visible
    spikes.
-   **Shape preservation:** Preserve local form and outfit silhouette
    where compatible with required clearance.
-   **Regularization:** Prefer the smallest stable set of changes rather
    than unnecessary edits across many sliders.

The solver should regularize toward `conform_single_slider_delta`, not
toward zero.

### 7.3 Folds, inversions, and invalid candidates

Folds, self-inversions, and severe local distortions should be handled
as candidate-rejection conditions or line-search safeguards, not merely
as soft penalties.

A candidate that clears the body but creates a self-inversion, severe
tearing, or an unacceptable spike must be rejected.

### 7.4 Existing hard protections

SolverV2 must preserve or explicitly reproduce the existing protections
and invariants, including:

-   Charm and rigid-island handling.
-   Extremity rims and rim propagation.
-   Seam synchronization.
-   Knots and attachment behavior.
-   Midline X-clamp, including its inward/shrink-slider exemption.
-   `apply_cleavage_corridor_bridge`.
-   `_get_tube_couples` and tubular coupling.
-   Harmonic cleavage bridge and lower-cup seam behavior.
-   Tucked undergarment behavior and R7.
-   Existing cross-region overhang separation and `base_off_cap`
    behavior.
-   Normal-inversion safeguards.

These are not optional optimization preferences. SolverV2 must not
bypass them to reduce a collision score.

## 8. Geometry adaptation without a discrete classifier

Do not add `GeometryClassifier.py` as part of the initial WS5 prototype.

The proposed classifier from the earlier architecture analysis is
deferred. In particular, do not introduce a simple `Rigid` class that
applies strong edge-length or shape-change penalties solely because a
component appears to be armor or has a small connected-component size.
Large armor plates may need substantial coherent expansion to fit
extreme body sizes; over-penalizing them can cause body poke-through or
floating.

For the initial prototype, use continuous mesh-derived
stiffness/regularization signals within SolverV2, such as:

-   Local edge-length statistics.
-   Local curvature.
-   Connected-component size.
-   Local topology and neighborhood structure.

These signals should adjust soft regularization strength, not create
absolute collision exemptions or force a region into a discrete behavior
class.

Do not use material names or shape names as the authority for solver
behavior. If later canary evidence demonstrates that continuous
mesh-derived weights are insufficient for a repeatable geometry family,
propose a separate, evidence-backed design review before adding discrete
classes.

Hard exemptions and mesh-limited/needs-geometry classifications remain
human-confirmed. Automatic geometry analysis may inform soft
regularization; it must not silently edit the owner's Hard List or
override R5.

## 9. Tier 3 isolation

Tier 3 must remain outside the Tier 1--2 joint solve.

This is a deliberate refinement to the broad wording in the original WS5
pose-constraint bullet. Tier 3 should not be allowed to influence the
shared Tier 1--2 optimization.

If Tier 3 processing is later performed:

1.  Complete and freeze the Tier 1--2 deltas first.
2.  Run Tier 3 as a separate post-pass.
3.  Restrict edits strictly to that Tier 3 preset's declared
    `target_sliders`.
4.  Do not modify frozen Tier 1--2 slider deltas.
5.  Verify bit-level or equivalent exact preservation of all non-target
    slider deltas where required by the existing workflow.
6.  Verify zero Tier 1--2 regressions after the Tier 3 operation.

`BVoreL` and `BVoreR` remain governed by WS7's separate report-first,
owner-approval process. Other Tier 3 sliders (including Giant belly,
SSBBW WGBelly, and Vore prey belly) must not enter the Tier 1--2 joint
solve.

## 10. Solver strategy and computational budget

The existing WS5 plan sets these limits:

-   Runtime: no more than `2x` the current solver.
-   Memory: approximately `1.5 GB` or less per worker.
-   Active slider set: approximately 10--15 sliders.
-   Spatial scope: violating vertices plus a two-ring neighborhood,
    where practical.
-   Iteration strategy: approximately 2--3 ADMM or
    alternating-projection outer iterations, or another measured
    approach with equivalent safeguards.

A practical prototype may alternate between:

1.  Local per-vertex multi-pose constrained solves.
2.  Global edge/face/strain smoothing or projection.
3.  Re-evaluation of all hard constraints and rejection of invalid
    candidates.

The local per-vertex solve may use a reduced basis (for example,
push-normal plus tangent directions) if that preserves the needed
degrees of freedom. The reduction must be validated against the full
vector formulation on representative canaries; do not assume it is
equivalent without testing.

The solver should avoid allocating dense global matrices when
sparse/local operations suffice. Record peak memory and wall-clock
runtime for each benchmark run.

## 11. Fallback and output safety

Fallback granularity is per shape, as specified by the execution plan.

If SolverV2 fails, exceeds a safety bound, produces invalid geometry,
violates a hard constraint, or regresses a protected pose for a shape:

-   Discard the SolverV2 candidate for that shape.
-   Retain the current solver's result for that shape.
-   Record the reason and relevant metrics.
-   Continue processing other shapes when safe.

Do not fall back an entire SliderSet merely because one separate buckle,
strap, or other shape fails. Per-shape fallback preserves valid
improvements on unaffected shapes.

The solver must be deterministic: stable ordering, deterministic seeds
where applicable, and repeatable output across consecutive runs.

All final writes must use the existing OSD operation path. When
`SOLVER_V2=False`, the legacy output must remain unchanged.

## 12. Implementation and test sequence

### Stage A --- Design and isolated implementation

-   Confirm the exact input/output structures from the current converter
    and `conform_single_slider_delta`.
-   Implement `SolverV2.py` without broad module restructuring.
-   Add the `SOLVER_V2=False` configuration gate and converter
    integration.
-   Ensure the disabled path is behaviorally and golden-output
    identical.
-   Add focused unit tests for constraint assembly, delta bounds,
    deterministic ordering, tucked-region target selection, and
    fallback.

### Stage B --- First canary

Start with `Breastplate (Bouncy)` as specified by WS5.

-   Compare the current solver and SolverV2 on the same inputs.
-   Inspect hard-constraint clearance at vertices and adaptive triangle
    samples.
-   Check all required Tier 1--2 sweep poses and relevant single-slider
    behavior.
-   Inspect stretch, folds, inversions, spikes, and silhouette changes.
-   Measure runtime and memory.
-   Do not expand to the full pack until the first canary's behavior is
    understood and accepted.

### Stage C --- Full canary list

Run the execution-plan canaries:

-   `Blades`: `B1`, `G1`, `Tas1`.
-   `Steel Pauldron / Breastplate (Bouncy)`.
-   `Wench dress 4`: `WenchChest`, `WenchSkirtTrans`.
-   `Imperial Light`: `T1-strap`, `Skirt`, `Gorget`.
-   `Nordic Carved`.
-   `Queen Marika's Dress` as a clean control.

Run the full required sweep and compare SolverV2 with the current
solver. Preserve the clean control and all passing shapes.

### Stage D --- Full pack

Only after canary acceptance, run the full pack through
`tools/ablate.py` using the existing `ablate_v2_` run convention.

Record all required metrics, per-shape fallback decisions, runtime,
memory, and regression details.

## 13. Experiment logging and reporting

Every experiment must be appended to `.dv_bench\\experiments.jsonl`
through `Report.append_experiment`. Never delete or rewrite experiment
history.

Each record must include the execution-plan fields:

-   Run ID.
-   WS/step ID.
-   One-sentence hypothesis.
-   Files changed.
-   Commands executed.
-   Fingerprint summary.
-   Key metric deltas, including `body_poke`.
-   Per-shape regressions.
-   Verdict.

Also report:

-   SolverV2 enabled/disabled state.
-   Active slider set and attribution thresholds.
-   Delta bounds used.
-   Number of constrained vertices and adaptive face samples.
-   Number of local neighborhoods/iterations.
-   Hard-constraint violations before and after solving.
-   Rejected candidates and rejection reasons.
-   Per-shape fallback decisions.
-   Runtime and peak memory.
-   Individual-slider validation outcomes.
-   Tier 1--2 sweep first-failure `t` for each shape.
-   Any judge/human disagreement.

Routine runs and sweeps must not export OBJs or large artifacts. OBJ
export remains opt-in for explicitly named shapes. Report the runtime of
every new command or mode and flag overhead greater than 10%.

Use the existing `bench/Report.py` and `bench/Bench.py`
comparison/reporting facilities. Do not add a duplicate comparison
module.

## 14. Acceptance criteria

The execution plan's WS5 adoption criteria remain authoritative:

  -----------------------------------------------------------------------
  Measure                             Required result
  ----------------------------------- -----------------------------------
  Passing controls / Tier 1           Zero regressions

  Sweep first-failure                 Equal or later first-failure `t` on
                                      at least 90% of shapes

  Confirmed penetration/spike         At least 30% fewer shapes with any
                                      confirmed penetration or spike
                                      across the sweep

  Runtime                             No more than `2x` current solver

  Memory                              Approximately `1.5 GB` or less per
                                      worker

  Determinism                         Same result across two consecutive
                                      runs
  -----------------------------------------------------------------------

Additional design safeguards in this specification:

-   Individual-slider behavior must not regress.
-   Both vertices and adaptive face samples must satisfy the applicable
    hard-clearance constraints on shapes treated as fixable.
-   Tucked-region behavior and R7 must be preserved.
-   Existing hard protections must remain effective.
-   Tier 3 must not influence the Tier 1--2 joint solve.
-   Per-shape fallback must retain the current solver's output whenever
    SolverV2 is invalid or regressive.
-   The disabled SolverV2 path must leave legacy output unchanged.

The owner retains final adoption authority. A judge score alone is not
sufficient where visual evidence or the judge's known limitations
conflict with the automated result.

## 15. Judge reliability and decision gate

WS1 reports current human agreement of:

-   `ClipAgree: 11/18`
-   `DistortAgree: 11/18`

This agreement level is a material limitation on automated decisions.
Before using the WS4-versus-WS5 comparison as a decisive ranking, review
judge reliability and gather additional representative human labels
where needed.

Pairwise visual comparisons (for example, asking which of two outputs
looks better) may be evaluated as a supplementary labeling method. They
do not replace the existing judge or owner review without validation.

After WS4 and WS5 are complete, write `.dv_bench\\notes\\decision.md`
comparing the two approaches on:

-   Sweep-clean shapes.
-   `Conf`.
-   `body_poke`.
-   `Spk`.
-   `Crsh`.
-   `MaxD`.
-   Runtime and memory.
-   WS3 `mesh-limited` share.
-   Individual-slider regressions.
-   Per-shape fallback frequency.
-   Human visual review and judge disagreement.

The decision must consider three outcomes:

1.  Keep the current solver.
2.  Adopt SolverV2 globally.
3.  Adopt SolverV2 only for evidence-supported subsets of shapes.

The owner decides. If judge agreement remains insufficient, mark the
decision as blocked on judge quality rather than presenting an
unreliable automated verdict.

## 16. Explicit non-goals

The initial WS5 prototype must not:

-   Implement a general-purpose outfit classifier.
-   Add a `GeometryClassifier.py` module.
-   Reorganize the repository or split existing benchmark modules.
-   Modify preset weights or the in-game stacking model.
-   Create new sliders or corrective morph definitions.
-   Include Tier 3 in the Tier 1--2 joint solve.
-   Automatically edit the Hard List.
-   Add shape-name or coordinate-specific special cases without owner
    approval.
-   Change WS3 or WS4 acceptance criteria.
-   Bypass existing geometry protections to improve a headline collision
    metric.

Any of these changes requires a separate proposal and owner approval.

## 17. Source basis and proposal boundaries

This specification is based on:

-   `DV Outfit Converter - Agent Execution Plan.md`, especially the
    code-edit protocol, locked owner decisions, WS3, WS4, WS5, canary
    list, decision gate, and experiment logging requirements.
-   `docs/archive/DV_Outfit_Converter_Architecture_Analysis.md`, especially the
    existing-slider strategy, multi-pose evaluation, preservation
    objectives, and stated distinction between implemented functionality
    and proposals.
-   The architecture-review feedback supplied by the owner from Claude
    and Google.

**Execution-plan requirements retained:** workstream order; WS3 and WS4
prerequisites; `SOLVER_V2=False`; existing MorphEngine infrastructure;
active-slider and neighborhood limits; `rest_sd` / `target_clearance`
rule; existing hard protections; per-shape fallback; deterministic
behavior; canary/full-pack sequence; runtime/memory budget; adoption
criteria; and owner decision gate.

**Design refinements incorporated:** per-vertex OSD delta adjustments
rather than scalar slider coefficients; initialization and
regularization against `conform_single_slider_delta`; individual-slider
validation; hard collision constraints rather than a collision-only soft
penalty; folds/inversions as rejection conditions; continuous
mesh-derived soft stiffness instead of an initial discrete geometry
classifier; reuse of `bench/Report.py` and `bench/Bench.py`; joint
treatment of shared slider deltas across both bases; and Tier 3
isolation as a separate target-slider-restricted post-pass.

These refinements specify the proposed WS5 design. They do not claim
SolverV2 exists or that its numerical method has already been proven to
meet the performance budget. The original execution plan remains
authoritative where it defines workstream order, acceptance gates, or
owner-controlled decisions.
