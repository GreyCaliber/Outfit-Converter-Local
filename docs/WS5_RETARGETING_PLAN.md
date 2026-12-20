# Replacing the garment fitting stage

**Recommendation.** Test a replacement for the part of the converter that decides how a garment deforms. Retain the BodySlide workspace, pristine source loading, pose resolver, mesh topology, protection rules, independent Judge, OSD writer and H9b fallback. Start with an inexpensive feasibility test that can rule out a costly implementation.

## What sets the limit

I checked all 27 guards in each of the six archived `f77997c4f6dc` captures at `fc83f87`. The calculation reproduced the saved worst-edge scores before stress and on disk within 0.00001u. The pre-stress column is the maximum over the entire panel. Earlier Winter-only and single-edge traces answer a different question.

| Shape | Pre-stress peak | Disk peak | Minimum peak travel needed from disk, even with free endpoints | Guards blocked by 3u alone | Guards blocked by fixed geometry alone |
|---|---:|---:|---:|---:|---:|
| Blades T4 | 11.197u | 12.376u | ≥4.188u | 7 | 22 |
| Steel Breastplate | 26.988u | 25.530u | ≥10.352u | 21 | 27 |
| Gorget | 5.466u | 9.801u | ≥2.900u | 0 | 0 |
| Cloak-main | 6.930u | 12.366u | ≥4.183u | 6 | 0 |
| Cloak-upper | 0 | 0 | 0 | 0 | 0 |
| S2 | 0 | 0 | 0 | 0 | 0 |

For rest edge length `r`, Judge 1.4 permits a posed length up to `L = max(r + 4, 4, 3 × max(r, 0.25))` under the 4u stretch gate. This follows from the length and ratio tests in [Metrics](../bench/Metrics.py#L218). The reverse triangle inequality requires at least one endpoint to travel at least `max(0, length − L) / 2`. A fixed endpoint puts the entire requirement on its neighbor. Two fixed endpoints or endpoints sharing a translation have invariant relative position. When both X coordinates are fixed, the projected X length alone can rule out compliance. Counts overlap. Passing these necessary checks leaves clearance, conflicting edges and slider compatibility open.

Using [the coupled protection masks](../tools/ws5_feasibility.py#L159), 220 distinct Blades edges and 85 Steel edges violate the ceiling with fixed relative geometry on disk. Before stress the corresponding counts are 218 and 80. This is a limit on corrections anchored to those protected coordinates. A fresh source fit has to establish which protected positions are inherited from the source and which were created during conversion. Simply moving a solve earlier or raising its travel budget cannot guarantee a solution.

The evidence is from cached geometry. Local reproduction from the converter root uses the archived run helper and writes per-pose edge IDs to `limits.json` alongside it.

```powershell
python -X utf8 .dv_bench/runs/ws5_retarget_plan_fc83f87/inspect_limits.py
```

## Make the next decision before building a new solver

### 1. Test whether the output format can represent a compliant Gorget

Gorget has 44 eligible slider fields, yet the matrix of signed weights across the 27 guards has rank six. All six shapes have this rank in the captured panel. Per-row eligibility and pose pins can reduce it further. A different vertex fit at each pose can easily demand motions outside the shared slider space. P16b6 and P18a demonstrated the loss when independently passing Gorget poses were fitted back to sliders. See the [shared fit results](WS5_EXPERIMENT_HISTORY.md#p18a-shared-gorget-slider-fit).

**One paired diagnostic.** Use the same protected Gorget geometry and 27 guards in both arms. First allow independent per-pose motion. Then require every displacement to come from one set of eligible, existing slider rows at the true signed weights. Keep the 3u peak, 0.75u shape RMS, per-slider bounds where applicable, X protections, seam and tube equality, fixed fields and Tier 3 isolation. Use the current H9b disk output as the movement reference in both arms.

Minimize the maximum nonnegative excess over the allowed edge lengths. The edge, peak and RMS limits are convex norm constraints. This is a small, falsifiable question before adding nonconvex contact or rotation terms. Use sparse supporting-plane cuts with the existing HiGHS path or a second-order cone solver. Begin with violated edges, include their full connected support, then check every active edge and add omitted violations. For sparse rows, build the signed basis per support pattern. Keep original coefficient bounds in the model. A limited patch can yield a candidate but cannot certify whole-shape impossibility.

Report the best feasible upper bound, a validated lower bound, limiting edge IDs, movement and residuals. A failed optimizer, timeout or unverified certificate is inconclusive. A positive lower bound beyond numerical tolerance on a valid relaxation rules out the formulation. A candidate with zero excess must reproduce on decoded OSD before advancing. Check intermediate poses for overshoot and individual sliders for distortion. Use Blades, Steel and Cloak-main as known failure controls and the two zero-stretch shapes as identity controls.

| Result | Decision |
|---|---|
| Independent poses fail with a certificate | Investigate protected source geometry and movement budget first. |
| Independent passes, shared fit fails with a certificate | Locate the conflicting pose weights and eligible rows. Treat changing the runtime representation as a separate owner decision. |
| Both pass | Use the shared solution as a starting point for the contact-aware fit below. |
| Numerical uncertainty | Report the gap and identify the unresolved constraint. Avoid claiming infeasibility. |

### 2. Trace the armor failures to their earliest source

For every invariant over-limit edge, join original vertex IDs to the pristine authored block, generated transport, conform output, stretch limiter, stress calls and final OSD. Record the first failing stage, signed slider contributions, lock reason on each endpoint, and whether the face is exposed in the actual outfit stack. Reuse the existing [native trace](../tools/ws5_native_correction.py) and [tucked masks](../tools/ws5_tucked_audit.py). If the cache lacks a pre-push field, identify the exact missing quantity for one owner-run instrumented capture. Test the specific failing poses in Outfit Studio before treating a diagnostic as visible damage.

* If conversion creates the bad relative position, replace that stage on a shadow branch and propagate its result through every guard.
* If the pristine authored stack already exceeds the gate on immutable vertices, preserve the source and flag those edges for an authoring pass on a working copy. Include the shape, vertex pair, slider and weights. Recheck the edited source through the full stack. A source correction or an explicitly approved change in representation is required where the geometry is fixed.
* If an apparent failure is hidden lining or an intentional overlap, keep the Judge result and attach the visual evidence for owner review. Visibility exceptions belong to the existing human gate.

### 3. Replace sequential corrections with garment retargeting

**Architecture.** Branch after pristine block decoding and reference binding, before the authored upgrade at [Converter.py](../Converter.py#L976). Keep the original conversion as a complete per-shape fallback and comparison. The candidate produces one final set of editable deltas through the current sparse OSD path. Running the old stress redistribution again on a successful candidate would invalidate the fitted geometry.

* **Garment shape.** Use the source mesh and reliable low-load fits to define local frames and detail. Let a connected panel translate, rotate and expand smoothly around the body. Penalize local shear, bending and abrupt scale changes. Give trim and rivets higher shape-preservation weight from mesh evidence. Preserve rigid charms, knots, seams, tubes, rims and tucked regions under R7. Test one common material model first.
* **Shared output.** For each pose evaluate `rest + fixed contribution + Σ signed_weight × editable_delta`. Use low-rank pose coordinates for speed while enforcing constraints in the original slider fields. Fit the two stacked sweeps simultaneously, with the exact endpoints, standalone Plus and independent Tier 3 checks. Preserve the authored fields as design references. Editing is limited to eligible rows.
* **Contact.** Start at low load and gradually introduce the full signed stack. Existing penetrations require a recovery step with explicit slack. Constrain both garment-to-body contacts and body-to-garment poke witnesses, including triangle interiors and near-switching body faces. Refresh witnesses after every trial. A rejected direction adds its new contact, spike or strain constraints to the next solve. Recompute the direction inside a smaller trust region. Scalar backtracking alone failed in the [joint armor test](WS5_EXPERIMENT_HISTORY.md#joint-armor-spike-screen).
* **Acceptance.** Check actual signed distances, reverse poke, new spike and fold IDs, corner spikes, smear, compression and silhouette on each iteration. Check the decoded candidate on 27 guards, 20 midpoints, 40 quarter-points and individual changed sliders. Test determinism twice, protected fields, peak and RMS travel, 4u stretch and the full existing relative gates. Reject failed shapes independently. Runtime target is at most 2× H9b, with a 1.5 GB soft target per worker.

**First visual milestone.** On Gorget, preserve P18j's owner-confirmed Plus clearance and demonstrate materially improved Winter center-panel proportions, rivets and lower tips at the same camera and load. Record H9b, P18j and candidate measurements. If the shared formulation cannot achieve that with the current protections, stop expanding the rewrite. On success continue to Cloak-main and the two armor canaries through the source decisions above. Use the P20 controls, Compare v2, pack sweep and owner visual approval before adoption.

## Alternative paths and research basis

The lower-cost release path is H9b with [Outfit Studio triage](../tools/ws5_fallback_triage.py) and source-level fixes for persistent visible defects. If the shared-weight test isolates a representation conflict, a separate runtime corrective driven by the actual stacked load could express a nonlinear path. That changes compatibility and deployment, and requires an owner decision. Increasing a cap alone cannot move an invariant edge.

The design draws on [Brouet et al., Design Preserving Garment Transfer](https://www.inrialpes.fr/sed/people/boissieux/GARMENT_TRANSFER/abstract.html) for fit and proportion, [Sorkine and Alexa, As-Rigid-As-Possible Surface Modeling](https://igl.ethz.ch/projects/ARAP/) for local detail, and [Huang et al., Intersection-Free Garment Retargeting](https://huangzizhou.github.io/research/cloth.html) for progressive fitting, contact and boundary shape. These are design references. The signed, sparse BodySlide representation and intentional tucked contacts require their own feasibility and validation tests.
