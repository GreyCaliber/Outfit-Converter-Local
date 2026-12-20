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

Run the Gorget feasibility audit and the armor source audit in parallel. Each can resolve a separate design decision using existing captures. Keep one hypothesis per run and report missing source observations explicitly.

The armor audit tracked 220 Blades edges and 85 Steel edges that are protected and over-limit on disk. Across all guards, authored input alone crossed the limit in 875 of 2,067 Blades edge occurrences and 861 of 1,358 Steel occurrences. The authored-plus-fixed snapshot crossed first in 903 and 867 occurrences respectively. `BreastsNewSH` was the largest absolute projected source contribution in 834 and 713 of those occurrences. These results motivate the authored-field arm of Step 3. The generated-entry snapshot uses the conform output as a proxy for the unobserved entry of `BreastsNewSHSymmetry` on both shapes and `Giant belly up` on Steel. Use those rows to guide a follow-up capture. Outfit Studio exposure still needs visual review.

### 1. Separate movement limits from shared-slider feasibility on Gorget

Gorget has 44 eligible slider fields, yet the matrix of signed weights across the 27 guards has rank six. All six shapes have this rank in the captured panel. Per-row eligibility and pose pins can reduce it further. A different vertex fit at each pose can easily demand motions outside the shared slider space. P16b6 and P18a demonstrated the loss when independently passing Gorget poses were fitted back to sliders. See the [shared fit results](WS5_EXPERIMENT_HISTORY.md#p18a-shared-gorget-slider-fit).

**Two paired diagnostics.** Use the same 27 signed guards, topology, locked coordinates, X protections, seam and tube equalities, fixed fields and Tier 3 isolation. Compare an independent XYZ relaxation against one set of eligible shared deltas within each row. Record absolute protected values and any baseline conflicts before solving.

| Movement reference for editable rows | Independent XYZ per guard | Shared slider fields |
|---|---|---|
| A. Decoded H9b disk | Can geometry reach 4u under the existing repair budget? | Can the current repair path express that geometry? |
| B. Completed pre-stress fields | Does the earlier reference admit an edge-feasible shape? | Can the earlier reference support an edge-feasible shared fit? |

Use the same 3u peak and 0.75u shape RMS on editable motion relative to each row's own reference. In B, measure distance to H9b separately and retain the existing production gates for any adoption decision. Use the completed pre-stress fields with the correct fixed context. A bare rest mesh omits the signed garment motion and would give a misleadingly easy stretch test. The pre-stress snapshot already includes conform and limiting, so success or failure there describes that snapshot. Compare the actual source branch separately once its fields are available.

If only the shared arm fails, rerun its relaxation with slider coefficient bounds removed, then with an unrestricted eligible support pattern, changing one restriction at a time. Keep protected coordinates, the same pose-space movement limits and the true signed weights. Report the effective rank for each support pattern, including any pins. If needed, remove the reference-relative travel limits in **both** corresponding diagnostic arms to isolate the effect of that budget. An unrestricted travel result is evidence about representability only. Verify any apparently trivial solution still meets the prescribed fixed motion and boundary conditions.

Minimize the maximum nonnegative excess over the allowed edge lengths. The edge, peak and RMS limits are convex norm constraints. This is a small, falsifiable question before adding nonconvex contact or rotation terms. Use sparse supporting-plane cuts with the existing HiGHS path or a second-order cone solver. Begin with violated edges, include their full connected support, then check every active edge and add omitted violations. For sparse rows, build the signed basis per support pattern. Keep original coefficient bounds in the model. A limited patch can yield a candidate but cannot certify whole-shape impossibility.

Report the best feasible upper bound, a validated lower bound, limiting edge IDs, movement and residuals. A failed optimizer, timeout or unverified certificate is inconclusive. A positive lower bound beyond numerical tolerance on a valid relaxation rules out that specific formulation. Verify a passing shared fit on decoded OSD before advancing. Record floating-point feasibility and codec losses separately. Check intermediate poses for overshoot and individual sliders for distortion. Use Blades, Steel and Cloak-main as known failure controls for A and the two zero-stretch shapes as identity controls.

| Result | Decision |
|---|---|
| Independent poses fail with a certificate | Investigate protected source geometry and movement budget first. |
| A fails, B passes under the same parameterization | The movement reference affects feasibility. Follow the earlier source path and report distance from H9b. |
| Independent passes, shared fit fails with a certificate | Isolate coefficient limits, sparse support and the shared column space with the relaxations above. The rank count alone cannot identify the cause. |
| Both pass in one row | Use that shared solution to initialize a contact-aware trial. Stretch feasibility alone establishes no clearance or design-quality result. |
| Numerical uncertainty | Report the gap and identify the unresolved constraint. Avoid claiming infeasibility. |

### Gorget feasibility result

Both disk-anchored arms have a lower bound of 0.64551u excess over the 4u edge gate, after subtracting the 0.0001u encoding margin. Both earlier-anchor arms reach the stretch gate. The earlier reference uses completed pre-stress values on editable, supported coordinates and H9b values otherwise. Retain the H9b `BreastCenterBig` block when the earlier payload is empty. Exclude `7B Lower` and `SternumHeight` because their captured disk blocks have no encodable rows.

The earlier shared arm used 1.056u peak and 0.083u shape RMS from that reference, with a maximum per-slider row norm of 0.302u. After OSD decoding, peak stretch was 3.999905u over 27 guards, 3.878323u over 20 midpoints and 3.939105u over 40 quarter-points. It added two individual-slider smear triangles for `BreastsSmall` and five for `SSBBW UltKir body`. Locked field rows were exact and frozen X drift was below 0.00000005u. This is a stretch feasibility witness and a starting point for a future shape fit. Adoption requires clearance, individual-slider geometry and visual validation.

### 2. Trace the armor failures to their earliest source

For every invariant over-limit edge, join original vertex IDs to the pristine authored block, generated transport, conform output, stretch limiter, stress calls and final OSD. Record the first failing stage, signed slider contributions, lock reason on each endpoint, and whether the face is exposed in the actual outfit stack. Reuse the existing [native trace](../tools/ws5_native_correction.py) and [tucked masks](../tools/ws5_tucked_audit.py). If the cache lacks a pre-push field, identify the exact missing quantity for one owner-run instrumented capture. Test the specific failing poses in Outfit Studio before treating a diagnostic as visible damage.

* If conversion creates the bad relative position, replace that stage on a shadow branch and propagate its result through every guard.
* If the pristine authored stack already exceeds the gate on immutable vertices, preserve the source and flag those edges for an authoring pass on a working copy. Include the shape, vertex pair, slider and weights. Recheck the edited source through the full stack. A source correction or an explicitly approved change in representation is required where the geometry is fixed.
* If an apparent failure is hidden lining or an intentional overlap, keep the Judge result and attach the visual evidence for owner review. Visibility exceptions belong to the existing human gate.

### 3. Test smooth transport and authored reconstruction separately

Use the armor attribution to select eligible authored fields in advance. Compare local radial basis function (RBF) transport with current reference transport on the six captures wherever the input data permit matched comparisons. Use rest normals and surface connectivity to avoid blending opposing surfaces across a crease. Use side restrictions where anatomy supports them, with continuity checks at the midline, existing bridge exemptions and a deterministic fallback for poorly supported neighborhoods. Preserve all R7 protections.

| Transport | Current authored handling | Reconstruct eligible authored fields using original deltas as a soft prior |
|---|---|---|
| Current | Replay control | Isolate authored reconstruction |
| Local RBF | Isolate generated transport | Test the combined treatment |

Run paired comparisons along one axis at a time. Preserve the same posed body, eligibility, collision handling and limiter settings. Verify the current control before interpreting effects. Missing original blocks or pre-push transport must be captured where needed. Compare pre-stress spikes, folds and stretch at the same stage and guard. Include body coverage, contact, reverse poke, and displacement from intended anchors so a garment that barely follows the body cannot win. Advance a treatment only when target gains survive these checks and controls stay clean.

The first cached screen uses a 3u compact Wendland kernel for generated reference transport, rest-normal alignment, side weighting and fallback to the original binding where local support is sparse. It retains the original rotation-offset term. The authored arm regularizes the pristine eligible `Breasts` and `BreastsNewSH` deltas on connected same-side garment edges with a fidelity term. Both arms rerun the captured conform and stretch limiter and apply the existing protected and sparse support masks. Each of the six shapes uses the same 27 signed guards across four variants. The combined arm uses both independent field changes in the same pose. Judge 1.4 floating-vertex counts serve as a coverage proxy. Silhouette remains a visual check.

| Variant | Pre-stress spikes | New spike occurrences | Folds | Body-poke occurrences |
|---|---:|---:|---:|---:|
| Current | 4,360 | 0 | 8,822 | 27,035 |
| Generated RBF | 4,352 | 48 | 8,835 | 26,188 |
| Authored reconstruction | 3,358 | 246 | 8,299 | 44,131 |
| Combined | 3,360 | 245 | 8,426 | 44,978 |

All archived current scores reproduced, all compared field controls matched exactly, and locked vertices had zero movement. Every treatment triggered per-guard regressions on five shapes, including smear on S2. The authored arm lowered peak stretch on Gorget and Cloak-main, and cut Steel spikes from 2,757 to 1,893. On Steel it also increased body-poke occurrences from 23,931 to 35,797. Combining the treatments moved Steel poke further to 36,332. These are measured tradeoffs at the pre-stress stage. Reject all three treatments and retain H9b. None qualified for stress replay or visual validation. A later fit would need to include contact and shape together to preserve the geometry gains.

```powershell
$cases = [ordered]@{
    blades = '051916_767_p34260'
    steel = '052814_726_p29940'
    gorget = '004511_939_p34188'
    cloak_main = '004318_654_p10968'
    cloak_upper = '053753_634_p36420'
    s2 = '004701_929_p13688'
}
New-Item -ItemType Directory -Force .dv_bench/runs/ws5_retarget_step_3 | Out-Null
foreach ($shape in $cases.Keys) {
    python -X utf8 tools/ws5_transport_screen.py ".dv_bench/runs/ws5_probe_20261220_$($cases[$shape])" --output ".dv_bench/runs/ws5_retarget_step_3/$shape.json"
}
```

### 4. Check the deformation energy on a single pose

Use a small synthetic panel and one Gorget pose to verify that rigid motion has negligible shape cost, shear and bending have the intended penalties, and contact gradients point outward. Reuse the same energy and derivative routines in the shared solve. End this check once the terms behave correctly. A per-pose optimizer is unnecessary here.

The synthetic panel passed. Rigid movement was below `2e-31` in both energies. Planar shear had a shape cost of 0.05125 with zero bending cost. A hinge bend had a bending cost of 0.17466 with negligible shape cost. The largest directional derivative error, scaled by the larger of one and the derivative magnitudes, was `1.21e-6` across the synthetic and cached checks.

At Gorget `BustierXL@1`, the decoded stretch witness lowered ARAP energy from 795.27 to 397.02 and reached the 4u edge limit. On 5,746 eligible vertex, edge and face samples, its one-sided contact energy was 347.35280 against H9b's 0.00168. A small outward diagnostic step with the hard and X locks applied lowered it to 346.97932. All 617 predicted-outward active samples with stable nearest triangles improved. One changed its nearest triangle. The contact derivative is for a fixed witness model. Refresh the body queries after each trial direction and recheck both contact directions and all protection constraints in the shared solve. The measured contact cost is a diagnostic on one pose. It is separate from Judge 1.4 body poke and a full acceptance check.

```powershell
New-Item -ItemType Directory -Force .dv_bench/runs/ws5_retarget_step_4 | Out-Null
python -X utf8 tools/ws5_retarget_energy_check.py .dv_bench/runs/ws5_probe_20261220_004511_939_p34188 .dv_bench/runs/ws5_retarget_steps_1_2/pre_stress_shared.osd --output .dv_bench/runs/ws5_retarget_step_4/energy.json
```

### 5. Optimize directly in shared slider coordinates

**Architecture.** Branch after pristine block decoding and reference binding, before the authored upgrade at [Converter.py](../Converter.py#L976). Keep the original conversion as a complete per-shape fallback and comparison. The candidate produces one final set of editable deltas through the current sparse OSD path. Running the old stress redistribution again on a successful candidate would invalidate the fitted geometry.

* **Garment shape.** Use the source mesh and reliable low-load fits to define local frames and detail. Let a connected panel translate, rotate and expand smoothly around the body. Penalize local shear, bending and abrupt scale changes. Expose per-component stiffness from the start, with a single default for the first Gorget trial. Test variation by component separately using mesh evidence, including plates, trim and fabric. Preserve rigid charms, knots, seams, tubes, rims and tucked regions under R7.
* **Shared output.** For each pose evaluate `rest + fixed contribution + Σ signed_weight × editable_delta`. Use low-rank pose coordinates for speed while enforcing constraints in the original slider fields. Fit the two stacked sweeps simultaneously, with the exact endpoints, standalone Plus and independent Tier 3 checks. Preserve the authored fields as design references. Editing is limited to eligible rows.
* **Contact.** Start at low load and gradually introduce the full signed stack. Existing penetrations require a recovery step with explicit slack. Constrain both garment-to-body contacts and body-to-garment poke witnesses, including triangle interiors and near-switching body faces. Refresh witnesses after every trial. A rejected direction adds its new contact, spike or strain constraints to the next solve. Recompute the direction inside a smaller trust region. Scalar backtracking alone failed in the [joint armor test](WS5_EXPERIMENT_HISTORY.md#joint-armor-spike-screen).
* **Early checks.** Include the midpoint and quarter-point schedules from the first shared iteration. Seed BustierXL 0.925 as a regression case. Check actual signed distances, reverse poke, new spike and fold IDs, corner spikes, smear, compression and silhouette. Feed failing pose and triangle IDs back into the next constrained direction.
* **Locked contact floor.** Keep raw Judge 1.4 counts. Recompute the [P21 floor mask](../tools/ws5_floor_gate.py#L57) for the exact geometry and reference. Extend its guard lookup to each interpolated schedule with its own H9b baseline before using it there. Report floor and non-floor hits separately. Require exact locked coordinates, zero new or worsened contact, no new implicated triangle IDs, and the existing body-poke and geometry checks. The historical 54 witnesses describe those tested endpoints only. Any change to production acceptance still requires owner approval.

#### Reproduce the bounded Gorget screen

The cached screen uses the completed pre-stress reference and the decoded Step 1 fit, with the same supported slider rows and coupled movement basis. Squared one-sided residuals act as recovery slack for contact and stretch. Each trial refreshes vertex, edge-midpoint and centroid queries and reverse poke witnesses. The exact Judge scores the decoded fields after the bounded solve, including adaptive samples in its raw triangle counts. The material sample IDs in the report cover the fixed sample schedule.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
python -X utf8 tools/ws5_retarget_shared.py .dv_bench/runs/ws5_probe_20261220_004511_939_p34188 .dv_bench/runs/ws5_retarget_steps_1_2/pre_stress_shared.osd --output .dv_bench/runs/ws5_retarget_step_5/shared.json
```

**Result (cached Gorget).** Five accepted steps reduced the forward contact penalty from 5,141.91 to 2,272.97 and the reverse penalty from 320.56 to 191.57. These are optimization penalties measured against the Step 1 starting fit. On the decoded result, Judge 1.4 measured 4.034687u peak guard stretch, with over-limit edges at `BustierXL@1` and `PlusOnBaphomet@1`. Peak midpoint and quarter-point stretch were 3.8891u and 3.9619u.

Across all 87 poses, spike occurrences went from 120 in H9b to 4 and fold occurrences from 960 to 893. Body-poke occurrences rose from 457 to 1,553 and penetrating triangle occurrences from 3,151 to 10,986. Contact witness regressions affected 72 poses. At `BustierXL@0.925`, stretch was 3.8113u and body poke rose from zero to 36. Four individual sliders introduced geometry IDs. Locked fields and posed locked vertices stayed exact. There were no new sparse rows and travel was 1.071u peak and 0.113u RMS from the earlier reference.

**Decision.** Keep H9b. The decoded result failed 26/27 guards, 20/20 midpoints and 39/40 quarter-points, with failures spread across poses and defect types. The trial used five trust-region updates with penalized contact and stretch slack. It did not establish joint infeasibility. Details are in `.dv_bench/runs/ws5_retarget_step_5/shared.json`. The stored OSD is a failing diagnostic. The solve and initial export took roughly four minutes. The decoded scoring was resumed after a pose-level RMS calculation fix and took roughly three more minutes including control preparation.

#### Focused contact and stretch feasibility

The local follow-up used `BustierXL@1`, `PlusOnBaphomet@1` and `BustierXL@0.925` from the Step 5 diagnostic. The coordinate box allows up to 0.25u in each axis from that diagnostic. The independent control preserves the same per-pose coordinate support and garment coupling while removing shared slider weights. Each LP enforces stretch tangent planes as hard constraints and minimizes the largest contact slack. The screen refreshes the actual contact queries and stretch after each direction.

The identical starting linearizations required 1.15328u contact slack with shared sliders and with independent pose edits. The bound is explained by body vertex 3553 at `PlusOnBaphomet@1` and garment triangle vertices 483, 1251 and 1771. Its frozen witness has a 1.31352u deficit. X is protected on all three garment vertices. With independent Y/Z edits, the box permits at most 0.16023u relief at that witness. After three directions, independent poses cleared the measured stretch ceiling across the three checks, but had 104 Judge body-poke occurrences versus 35 in H9b. The shared arm had 118 body-poke occurrences and three edges remained over the limit in exact queries.

Keep H9b and stop local repair around this exported fit. The matching initial bounds isolate the local recovery problem without establishing infeasibility for another starting geometry, a larger move or a different contact witness. The cached screen takes about 15 seconds and emits only a JSON report.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
python -X utf8 tools/ws5_retarget_contact_feasibility.py .dv_bench/runs/ws5_probe_20261220_004511_939_p34188 .dv_bench/runs/ws5_retarget_step_5/diagnostic.osd --output .dv_bench/runs/ws5_retarget_contact_feasibility/hard_edges.json
```

#### Clearance-first Gorget fit from P18j

The archived P18j fit reproduced zero confirmed penetration, penetrating triangles, reverse body poke and spikes on the 27 guards in the current cache. Its 45 over-limit edges across the 87-pose schedule seeded a 190-vertex repair patch. The solver changes one set of shared slider fields. It takes bounded steps that shorten edges under contact constraints and refreshes the queries on every update. P18j supplies 21,524 existing slider-vertex rows absent in H9b. The trial added zero rows to P18j and preserved exact locked, X, fixed and coupled coordinates on decoded output.

The first five updates reduced the decoded guard peak from 6.2296u to 4.0024u. Only two guards had contact defects, and all 60 interpolated poses passed both checks. A single focused refinement used denser material samples and a reverse contact margin at those endpoints. It reached **zero confirmed penetration, penetrating triangles and body poke across all 87 decoded poses**. Peak stretch was **3.999909u on guards, 3.960757u on midpoints and 3.978891u on quarter-points**. Peak movement from P18j was 1.7252u and RMS was 0.1340u.

The geometry gate still failed. Across the pose panel, fold occurrences rose from 249 to 276, one spike appeared, and 34 poses had more smear despite the lower total. Individual checks found new smear on `Breasts` and new smear and crush on `BreastsSmall`. The exported OSD is diagnostic. The results establish cached clearance and stretch feasibility from P18j's support, with native and visual confirmation still outstanding.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$gorgetCapture = '.dv_bench/runs/ws5_probe_20261220_004511_939_p34188'
$p18jSeed = '.dv_bench/runs/ws5_cached_20261218_183248_375_p26004/smear_0.25.osd'
$gorgetReport = '.dv_bench/runs/ws5_retarget_clearance_start'
python -X utf8 tools/ws5_retarget_clearance_start.py $gorgetCapture $p18jSeed --output "$gorgetReport/p18j.json"
python -X utf8 tools/ws5_retarget_clearance_start.py $gorgetCapture $p18jSeed --refine-from "$gorgetReport/p18j_diagnostic.osd" --output "$gorgetReport/refined/p18j.json"
```

The initial fit took 122 seconds and the refinement took 94 seconds in the cached tool. Neither timing measures production conversion.

#### Local shape repair with clearance and stretch held

Starting from the decoded P18j-based fit that passed both physical checks, this screen targets newly flagged fold, smear, crush and spike witnesses in the same shared slider fields. It includes all 87 stacked poses and 44 individual sliders. It bounds local adjustments to 0.12u per coordinate and scores two decoded finalists. The first two finalists cleared contact but exceeded 4u by about 0.0013u. A repeat with 0.0025u reserved under the edge ceiling passed both physical checks.

The best buffered candidate had zero confirmed penetration, penetrating triangles, body poke and spikes. Its peak stretch was 3.998820u. Against P18j, new pose-level geometry occurrences fell from 724 in the previous control to 446, including folds from 196 to 78 and smear from 527 to 368. Total folds across all poses fell from 276 to 124. Individual-slider defects increased from six occurrences across two sliders to ten across six. Protected coordinates and coupled motion decoded exactly with zero new support rows. The strict geometry gate still failed, and H9b remains the production fallback. The buffered cached screen took 94 seconds.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$refined = '.dv_bench/runs/ws5_retarget_clearance_start/refined'
python -X utf8 tools/ws5_retarget_geometry_repair.py .dv_bench/runs/ws5_probe_20261220_004511_939_p34188 .dv_bench/runs/ws5_cached_20261218_183248_375_p26004/smear_0.25.osd "$refined/p18j_diagnostic.osd" "$refined/p18j.json" --output .dv_bench/runs/ws5_retarget_geometry_repair/buffered/geometry.json
```

#### H9b and P18j reference audit

The archived buffered repair met the physical contact and edge thresholds but exceeded the H9b movement limit. At `BustierXL@1`, vertex 1249 reached 4.730509u from H9b. Peak shape RMS was 0.518588u. Peak travel exceeded 3u in 22 of 87 poses. The preceding clearance fit already reached 4.68691u. Earlier movement figures used P18j as their reference.

On the archived buffered result, P18j-relative new pose occurrences were 78 folds and 368 smears. H9b-relative new occurrences were 94 folds, 1,264 smears and 25 crushes. The six sliders with new defects against P18j were `BreastCenterBig`, `BreastHeight`, `Breasts`, `BreastsFantasy`, `BreastsNewSH` and `BreastsSmall`. The last contributed four smears and one crush, including both at triangle 721. Against H9b the list drops `BreastsNewSH` and adds `ChestDepth`, `DoubleMelon`, `PregnancyBelly` and `SSBBW2 body`. No individual worst-edge regression occurred against either reference.

Both screens now report `clearance_stretch_pass` separately from `joint_pass`, which requires H9b travel and fixed-field parity. Geometry also checks both references. The rerun with area-filtered neighbors and stricter contact rows took 99 seconds and rejected both candidates. Its second update had zero contact and 3.998813u stretch but 23 travel failures and three spike occurrences against P18j. Retain H9b. The earlier 0.64551u lower bound applies to the audited disk-relative formulation. Avoid further local tuning without addressing that movement constraint.

Recheck existing artifacts with the following command (about 10 seconds). Historical solver commands above describe the original runs. Use fresh output directories for new solver runs to preserve those artifacts.

```powershell
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_audit.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_cached_20261218_183248_375_p26004/smear_0.25.osd" "$root/ws5_retarget_clearance_start/refined/p18j_diagnostic.osd" "$root/ws5_retarget_geometry_repair/buffered/diagnostic_2.osd" "$root/ws5_retarget_geometry_repair/buffered/diagnostic_1.osd" --output "$root/ws5_retarget_audit/references.json"
```

### 6. Verify the exported result

Check decoded OSD on 27 guards, 20 midpoints, 40 quarter-points and individual changed sliders. Test determinism twice, protected fields, peak and RMS travel, 4u stretch and the full existing relative gates. Reject failed shapes independently. Runtime target is at most 2× H9b, with a 1.5 GB soft target per worker.

### 7. Validate native output and visual quality

**First visual milestone.** On Gorget, preserve P18j's owner-confirmed Plus clearance and demonstrate materially improved Winter center-panel proportions, rivets and lower tips at the same camera and load. Record H9b, P18j and candidate measurements. If the shared formulation cannot achieve that with the current protections, stop expanding the rewrite. On success continue to Cloak-main and the two armor canaries through the source decisions above. Use the P20 controls, Compare v2, pack sweep and owner visual approval before adoption.

## Alternative paths and research basis

The lower-cost release path is H9b with [Outfit Studio triage](../tools/ws5_fallback_triage.py) and source-level fixes for persistent visible defects. If the shared-weight test isolates a representation conflict, a separate runtime corrective driven by the actual stacked load could express a nonlinear path. That changes compatibility and deployment, and requires an owner decision. Increasing a cap alone cannot move an invariant edge.

The design draws on [Brouet et al., Design Preserving Garment Transfer](https://www.inrialpes.fr/sed/people/boissieux/GARMENT_TRANSFER/abstract.html) for fit and proportion, [Sorkine and Alexa, As-Rigid-As-Possible Surface Modeling](https://igl.ethz.ch/projects/ARAP/) for local detail, and [Huang et al., Intersection-Free Garment Retargeting](https://huangzizhou.github.io/research/cloth.html) for progressive fitting, contact and boundary shape. These are design references. The signed, sparse BodySlide representation and intentional tucked contacts require their own feasibility and validation tests.
