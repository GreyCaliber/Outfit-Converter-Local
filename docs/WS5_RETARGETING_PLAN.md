# Replacing the garment fitting stage

## Current decision and next experiments

Keep H9b in production. Use the native `gorget_seedless_trim` as the seedless benchmark. Owner screenshots show a residual pointed Winter tip despite zero measured spikes. See [Experiment A and the approved travel reference](#active-clearance-control-and-approved-travel-reference) for the latest decision. *(Token tip: jump to that heading/tail rather than reading this full file.)*

### Earlier checkpoints

| Cached checkpoint | Clearance and stretch on 87 decoded poses | What blocks advancement |
| --- | --- | --- |
| Gorget, eight recovery updates plus local Plus repair | Zero confirmed penetration, penetrating triangles and body poke, 3.999902u peak | Four new spike and 2,852 new fold occurrences versus H9b. Use this fit as the clearance control. |
| Gorget, half-strength geometry repair | Same clearance result, 3.999931u peak | Three new spikes, 2,313 folds, 4,993 smears and 236 crushes versus H9b. Despite lower totals, 915 smear occurrences appear at new locations versus the clearance control, and an additional individual slider regresses. Peak travel from H9b is 7.978u. |
| Cloak-main, 12 recovery updates | 4.001243u peak, 61 body pokes and 351 confirmed penetrations | The remaining clearance error spans multiple poses. A single endpoint correction has only been demonstrated on Gorget. |

1. **Locate the first avoidable Gorget geometry loss.** Replay the eight-update path in its own directory. Score decoded supported pre-stress, recovery checkpoints, the shape step and the local Plus correction against H9b and their immediate predecessor. Track defect identities by pose and triangle or vertex across the 87 poses and 42 individual sliders. Include nonlinear contact, stretch, protected drift and support. First reproduce the clearance control. Identify whether a material share of the final defects was already present at the start or first appeared in a repeatable update.
2. **Test one change at the identified stage.** If recovery introduces the defects, test a geometry guard on that update using the same support, starting fit and iteration budget. If the defects predate recovery, target the starting fit instead. Advance only a decoded candidate that retains the control's clearance and 4u ceiling, reduces H9b-relative defect counts, introduces no new defect identities or individual-slider regressions versus the control, and preserves all locks and fixed fields. Record travel from both references. A failed trial closes that intervention. Further blend fractions on the same patch have low priority.
3. **Cloak-main transfer screen complete.** The dedicated replay matched the archived OSD. Fully locked neck geometry accounts for most residual contact, so the Gorget intervention does not transfer to the main blocker. Prioritize a read-only comparison of the entrenched neck witnesses with the archived native preview to decide whether a source fit or a targeted review of the extremity protection is warranted. See [Cloak-main residual localization](#cloak-main-residual-contact-localization).
4. **Decide on validation and fallback.** The H9b and supported pre-stress reference positions are 9.056u apart on Gorget and 8.851u on Cloak-main at specific vertices. Two simultaneous 3u peak allowances cannot overlap there. The owner has approved separate references. Numerical replacement limits still need calibration. A candidate passing cached geometry proceeds to deterministic export checks, owner-run native validation and matched Outfit Studio views, then P20 controls and the pack sweep. Retain H9b plus Outfit Studio triage for shapes that fail. Armor stays on its separate authored-source investigation.

### What the Gorget replay must distinguish

Use the eight-update clearance control as the main path. Save and decode supported pre-stress, each recovery update from 1 through 8, the shape LP output, and the local Plus repair. Fork once from the same update-eight state to score recovery update nine in isolation. The recorded 108 → 3,986 jump counts working contact witnesses. Score both decoded endpoints with Judge 1.4 to determine whether confirmed penetration, penetrating triangles or reverse poke also jump. The automatic shape LP has a 0.6u per-coordinate step box and a small coefficient penalty, with no face-distortion or bending term.

For each final defect, report its presence at the start, first appearance, and any disappearance or recurrence. For each transition report introduced, cleared and retained identities alongside net change. For new smear or crush IDs, record the metric value on either side of the Judge threshold and the worst affected pose. Keep individual-slider results separate, especially `BreastsTogether`. Threshold margins help prioritize a follow-up while the existing acceptance gate stays in force.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trial = "$root/ws5_retarget_auto/stage_trace"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --trace-checkpoints --output "$trial/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture "$trial/auto_diagnostic.osd" --repair-pose PlusOnBaphomet@1 --output "$trial/plus/gorget.json"
python -X utf8 tools/ws5_retarget_trace.py $capture $trial --output "$trial/defect_trace.json"
```

If the recurring-patch repair is revisited, test one hypothesis. Its shape rows cover existing H9b-relative defects inside the patch, leaving clean neighboring faces without explicit distortion preservation. Map the 915 new smear occurrences to the edited faces and their neighbors first. If they concentrate there, add preservation rows for clean at-risk neighbors and compare with the same unguarded patch at matched settings. Count collateral defects after OSD decoding. Before automating cross-run blends, verify capture and eligible slider identity. For a residual-contact patch, distinguish the initial overhang-unfiltered patch selection from the filtered solve witnesses when reporting patch size.

#### Decoded Gorget stage attribution

The shape-step OSD and local Plus repair each reproduced their archived bytes. The repaired control again has zero confirmed penetration, penetrating triangles and body poke across 87 poses at 3.999902u. The trace covers those poses and 42 individual sliders. Every decoded checkpoint retained fixed fields and sparse support, with zero locked drift. The supported pre-stress round trip had less than 0.00000005u frozen-X drift, within the existing tolerance.

Of the final 2,852 H9b-relative fold occurrences, 141 first appeared in supported pre-stress and 2,711 first appeared during recovery. Updates six and seven account for 1,880 folds and 2,669 of the final 5,767 smear occurrences. The shape LP first introduced three surviving smears and no surviving H9b-relative folds. Four final spike occurrences first appear in update eight. On individual sliders, 14 of 24 surviving new smear occurrences and the only surviving new crush were already present at the start.

Update seven is the first geometry intervention to test. It reduced body poke from 260 to zero and peak stretch from 4.285557u to 4.000005u. It simultaneously introduced 1,493 fold and 2,282 smear occurrences relative to update six, including severe deformation on triangle 82 at `BustierXL@0.375`. Test a preservation term on the clean, at-risk faces touched during that update, with all other stage settings held fixed. Replay the remaining stages and compare against the decoded clearance control. Keep the separate individual-slider attribution for any follow-up on the starting fit.

The update-nine fork lowered stretch from 4.000003u to 3.970987u while increasing decoded confirmed penetrations from 71 to 1,015, penetrating triangles from 368 to 4,235, and body pokes from three to 184. The edge envelope alone misses this regression. The fork was excluded from the clearance control. Per-pose results are under `.dv_bench/runs/ws5_retarget_auto/stage_trace/`.

#### Preserve clean faces during recovery update seven

Generate the ordinary seventh-step proposal and use Judge geometry masks to select pose-face occurrences that were clean before the step and developed a fold, smear or crush. Re-solve that update with per-axis relative motion bounds on the three edge vectors of each selected face. Each bound is 10% of the shortest edge length before the update. Uniform face translation is allowed. Local expansion is retained only if it also satisfies the new bounds. Reuse the remaining recovery, shape and Plus repair settings.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trial = "$root/ws5_retarget_auto/preserve_update_07"
$control = "$root/ws5_retarget_auto/stage_trace/plus/contact_repair.osd"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --preserve-faces-at 7 --output "$trial/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture "$trial/auto_diagnostic.osd" --repair-pose PlusOnBaphomet@1 --output "$trial/plus/gorget.json"
python -X utf8 tools/ws5_retarget_audit.py $capture $control "$trial/auto_diagnostic.osd" "$trial/plus/contact_repair.osd" --seed-label clearance_control --output "$trial/compare.json"
```

**Cached verdict: no-go.** The bound covered 2,950 pose-face occurrences. The guarded update left 1,270 working contact witnesses, versus 190 in the control. The remaining steps and local Plus repair decoded at 3.994356u with zero body poke. Plus@1 cleared, but `BustierXL@1` retained one confirmed vertex and six penetrating triangles, and Plus@0.775 and Plus@0.8 retained two penetrating triangles each.

| New occurrences versus H9b | Clearance control | Guarded and Plus-repaired |
| --- | ---: | ---: |
| Spikes | 4 | 0 |
| Folds | 2,852 | 2,238 |
| Smears | 5,767 | 6,050 |
| Crushes | 348 | 329 |

Against the immediate clearance control, the guarded fit introduced 1,157 folds, 3,652 smears and 246 crushes at new pose-face locations. Four individual sliders regressed. Fixed fields, locks and sparse support were preserved. H9b travel reached 7.836u peak and 1.055u RMS. Close this single-update hard edge-vector guard. Reproduce Cloak-main's separate baseline and localize its residual clearance before choosing another solver intervention. Keep H9b for production.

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

## Original feasibility sequence and results

The Gorget feasibility audit and armor source audit used existing captures to answer separate design questions.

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

#### Buffered Gorget preview and movement references

The owner's preview run `ws5_probe_20261220_173507_694_p20008` recorded the SHA-256 of the archived buffered `diagnostic_2.osd` and reported zero confirmed contact, spikes and over-limit guards across 27 poses. The three owner screenshots show the same preview. In Plus (`IEZGRoLZza`), the central triangular opening visible in H9b is covered. In Winter (`cQHaCbFndN`), the lower center panel looks shorter relative to the collar and the left tip still hangs lower. Framing differs from archived shots. Smaller 1 at 100% (`Bo5lEOCWVC`) looks clean at full-body scale. This scale leaves localized triangle defects unresolved. The WinterOnBustier guard measured 3.798912u, and the maximum 3.998820u occurred at BustierXL@1.

Across 87 cached poses the preview reached 6.665934u peak and 0.944783u maximum shape RMS from completed pre-stress. The Step 1 supported reference gave 6.658997u and 0.942145u. Both exceeded the current budget in 66 poses. At BustierXL@1 the pre-stress peak is vertex 1803, identical in P18j and the preview. The H9b-relative peak is at vertex 1249. H9b itself reaches 9.058310u from completed pre-stress. Keep the existing production gate.

```powershell
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_audit.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_cached_20261218_183248_375_p26004/smear_0.25.osd" "$root/ws5_retarget_geometry_repair/buffered/diagnostic_2.osd" --output "$root/ws5_retarget_audit/preview_travel.json"
```

#### Automated clearance-first cache trial

Omit the seed OSD to reconstruct the supported pre-stress fields directly from the replay cache. The trial retains disk support, fixed fields, locks and coupling of edited vertices. It refreshes signed-distance and reverse poke witnesses across 87 poses and runs up to eight shared least-squares recovery updates. Each update is capped at 0.6u per vertex and coupled group. A separate local LP tries to reduce stretch from the recovered geometry while preserving contact. Both decoded artifacts are diagnostic.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$root/ws5_retarget_auto/local/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004318_654_p10968" --output "$root/ws5_retarget_auto/local/cloak_main.json"
```

The revised recovery took 318 seconds for Gorget and 358 seconds for Cloak-main. The final contact-first selection in both cases was update eight. The shape proposal reduced pre-codec peak stretch from 7.557u to 6.152u on Gorget and from 9.244u to 7.863u on Cloak-main. Both proposals increased contact witnesses and were rejected before export.

| Shape | Body poke | Confirmed penetration | Peak stretch | Recovery peak / RMS from supported pre-stress | Peak travel from H9b |
|---|---:|---:|---:|---:|---:|
| Gorget | 1,819 to 303 | 5,705 to 2,058 | 5.463u to 7.557u | 4.795u / 0.619u | 12.723u |
| Cloak-main | 3,188 to 576 | 3,667 to 465 | 6.922u to 9.244u | 4.796u / 0.542u | 11.297u |

Both decoded recoveries preserved fixed fields and added zero support rows. Both increased spike counts and failed clearance, stretch and H9b travel. The initial whole-garment step cap reduced body pokes less, to 1,490 and 2,642. Its shape LP used the original coordinate box and returned infeasible. The revised shape step is centered on the recovered fit and both LPs solved with slack.

#### Preserve stretch limits during automatic recovery

The follow-up uses the same seedless pre-stress reference. Four constrained recovery updates use material and reverse-poke witnesses to choose a shared slider direction. The objective also penalizes existing stretch excess. Each edge may reach the larger of its current length and its Judge ceiling. This keeps compliant edges within the gate and prevents growth on already over-limit edges, within a 0.000002u numerical allowance per update. Exact posed lengths are checked after each trial. If a tangent prediction misses the limit, add supporting planes from the trial and solve again before reducing the step. The separate shape attempt and decoded Judge checks then run as before.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --output "$root/ws5_retarget_auto/stretch_limited/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004318_654_p10968" --limit-recovery-stretch --output "$root/ws5_retarget_auto/stretch_limited/cloak_retry/cloak_main.json"
```

Gorget accepted all four exact-checked recovery updates. The decoded recovery reduced body poke from 1,819 to 620 and confirmed penetration from 5,705 to 2,184. Peak stretch fell from 5.463u to 4.603u with 1.572u peak movement from the supported starting reference. The shape proposal dropped the in-memory peak to 4.129u but increased contact witnesses from 10,878 to 11,467, so the recovery was selected for decoding. H9b-relative peak travel was 8.422u. The production gates failed.

Cloak-main's first direction failed the exact envelope. A further solve with a 0.00015u inward margin on the blocking tangent planes allowed all four updates. Their step scale was about 0.0096. Recovery reached 6.694u and 3,029 body pokes, from 6.922u and 3,188. The local shape step then lowered decoded stretch to 5.378u and body pokes to 2,829, with 9.377u peak travel from H9b. The production gates failed. Runtime was 224 seconds for Gorget and 273 seconds for the Cloak-main retry. Both decoded outputs retained exact fixed fields and added zero slider rows.

#### Local step sizes under the stretch limits

The follow-up starts from the same globally feasible recovery direction. It visits independent vertices and coupled groups in order of their predicted contribution to the recovery objective. Each group may extend its own step within the 0.6u limit. The permissible extension is computed from the exact incident edge lengths over all 87 poses. One scale applies to every edited slider row in the group. The reconstructed shared-slider trial receives the same full edge check as the original recovery. The independent Judge still scores contact, geometry and stretch after decoding.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004318_654_p10968" --limit-recovery-stretch --local-recovery-step --output "$root/ws5_retarget_auto/local_envelope/cloak_main.json"
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --local-recovery-step --output "$root/ws5_retarget_auto/local_envelope/gorget.json"
```

The exact-checked group steps improved both cached results over the common-step comparator. The decoded Gorget recovery had 267 body pokes and 4.341u peak stretch, versus 620 and 4.603u in the previous screen. Its shape proposal increased contact witnesses from 5,388 to 5,430 and was rejected. Cloak-main's decoded shape proposal had 1,017 body pokes and 4.110u peak stretch, versus 2,829 and 5.378u in the previous screen. It removed fewer contacts than its in-memory witness count suggests. The Cloak-main shape step added nine body-poke occurrences while reducing confirmed garment penetration from 1,355 to 1,342 relative to its recovery fit.

Both decoded outputs kept fixed fields exact, added zero support rows, and had zero locked or frozen-X drift. Both failed clearance, stretch and H9b travel. There were six over-limit poses on Gorget and three on Cloak-main. Peak H9b travel was 8.163u and 9.059u respectively. Cached runtimes were 220 and 265 seconds.

#### Extended local recovery with dense endpoint sampling

This screen allows up to 12 recovery updates, uses the negative captured Judge tolerance as the forward signed-distance target and adds a 0.4u interior sampling grid at `BustierXL@1` and `PlusOnBaphomet@1`. Both captures use 0.001u for their recorded Judge tolerance. The reverse body-poke check, edge-length envelope, editable support and production travel checks use the same settings as the preceding trial.

The two simultaneous 3u peak checks cannot both pass for these captured references. At `BustierXL@1`, H9b is 9.056u from supported pre-stress at Gorget vertex 1500 and 8.851u away at Cloak-main vertex 925. By the triangle inequality, a point within 3u of both positions would require their separation to be at most 6u. This applies independently of clearance, stretch and slider encoding. A replacement budget would require a separate reference and validation decision. The screen retains the current gate.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --local-recovery-step --recovery-steps 12 --judge-contact-target --dense-endpoints --output "$root/ws5_retarget_auto/extended_recovery/gorget/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004318_654_p10968" --limit-recovery-stretch --local-recovery-step --recovery-steps 12 --judge-contact-target --dense-endpoints --output "$root/ws5_retarget_auto/extended_recovery/cloak_main/cloak_main.json"
```

The 12-update Gorget result selected the shape proposal and decoded at 4.025454u, with 167 body pokes, 710 confirmed penetrations and zero spikes across 87 poses. The 12-update Cloak-main result decoded at 4.001243u with 61 body pokes, 351 confirmed penetrations and zero spikes. Each result exceeded 4u in one pose. Peak H9b travel was 7.968u and 8.205u respectively. Runtimes were 362 and 471 seconds.

Gorget's working contact count rose from 108 to 3,986 between recovery updates eight and nine while the edge envelope held. A controlled rerun stopped recovery at eight and retained the same shape step, tolerance and dense samples. It decoded at 3.9999u with zero body poke in all 87 poses. `PlusOnBaphomet@1` was the only pose with confirmed contact, with seven penetrating vertices and 41 penetrating triangles. Its maximum confirmed depth was 0.002532u. The result still introduced four spike occurrences and 2,851 new fold occurrences relative to H9b. Peak travel was 7.974u from H9b and 4.202u from supported pre-stress. This run took 289 seconds. All three decoded results kept fixed fields exact with no new sparse rows or protected drift.

```powershell
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --output "$root/ws5_retarget_auto/extended_recovery/early_stop/gorget.json"
```

#### Local Plus contact correction on the eight-update Gorget fit

The cached trial finds confirmed material samples in a named pose and expands their support to nearby vertices and coupled groups. It restricts shared-slider edits to that patch and checks the 87-pose panel after decoding. The PlusOnBaphomet@1 run used 260 editable vertices, a 0.025u per-axis trial bound and dense triangle samples in the target pose. One update sufficed. It moved at most 0.007022u from the seed and reduced the seven confirmed vertices and 41 penetrating triangles to zero. Every decoded pose had zero body poke and peak stretch was 3.999902u.

The trial added one fold and three smear occurrences relative to the seed, with no individual-slider geometry regressions against that seed. Compared with H9b, there are still 2,852 new fold occurrences and peak travel is 7.974u. The clearance and stretch checks passed, and the production gates failed. This is a seedless-path geometry benchmark for Gorget. Runtime was 84 seconds.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$runRoot = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$runRoot/ws5_probe_20261220_004511_939_p34188" "$runRoot/ws5_retarget_auto/extended_recovery/early_stop/auto_diagnostic.osd" --repair-pose PlusOnBaphomet@1 --output "$runRoot/ws5_retarget_auto/plus_contact/gorget.json"
```

#### Repair recurring geometry defects on the generated Gorget fit

Use the decoded local Plus repair as the control and H9b as the geometry reference. Pick the 24 triangles with the most new folds and smears, weighting folds twice, and include their one-ring and shared coupling. The resulting patch has 150 editable vertices. The shared repair considers 87 poses and 42 individual sliders.

Of the two decoded finalists, update two had zero contact and 4.000220u peak stretch. Update three had 3.999992u peak stretch, one confirmed vertex and six penetrating triangles. The same LP with a 0.001u edge margin returned infeasible. Scaling the decoded update-two correction to 50% preserved zero contact and 3.999931u peak stretch. New occurrences versus H9b changed from 2,852 to 2,313 folds, 5,767 to 4,993 smears, 348 to 236 crushes, and four to three spikes. The blend adds a `BreastsTogether` geometry regression and 915 new smear locations against its immediate control. H9b peak travel remains 7.978u. The result is diagnostic and the production gate remains failed.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$runRoot = '.dv_bench/runs'
$capture = "$runRoot/ws5_probe_20261220_004511_939_p34188"
$control = "$runRoot/ws5_retarget_auto/plus_contact"
$trial = "$runRoot/ws5_retarget_auto/geometry_patch"
python -X utf8 tools/ws5_retarget_geometry_repair.py $capture "$control/contact_repair.osd" "$control/gorget.json" --recurring-patch --edge-margin 0.00005 --output "$trial/gorget.json"
python -X utf8 tools/ws5_retarget_geometry_repair.py $capture "$control/contact_repair.osd" "$control/gorget.json" --recurring-patch --blend-from "$trial/diagnostic_2.osd" --output "$trial/half/gorget.json"
```

#### Cloak-main residual contact localization

Reproduce the 12-update path in a dedicated directory. Localize confirmed vertices, edge midpoints, triangle centroids, adaptive face samples and reverse pokes on the decoded mesh. A penetrating triangle is counted as floor-only when its entire hit comes from a locked `rest_tri_bleed` vertex. Report remaining triangle IDs even when their vertices are locked or outside the recovery patch. Require matching raw witness counts per pose before interpreting the locations.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004318_654_p10968"
$trial = "$root/ws5_retarget_auto/cloak_residual"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture --limit-recovery-stretch --local-recovery-step --recovery-steps 12 --judge-contact-target --dense-endpoints --output "$trial/cloak_main.json"
python -X utf8 tools/ws5_retarget_residual.py $capture "$trial/cloak_main.json" --output "$trial/residual.json"
```

The dedicated OSD matched the archived OSD byte for byte. The localizer matched Judge counts on all 87 poses. The fit still has 4.001243u peak stretch and 61 reverse pokes. Fixed fields, locks and sparse support were preserved.

| Decoded contact occurrences | 27 guards | All 87 poses |
| --- | ---: | ---: |
| Confirmed vertices attributable to the locked rest-bleed floor | 38 | 124 |
| Other confirmed vertices | 75 | 227 |
| Of the other confirmed vertices, fully locked | 60 | 191 |
| Penetrating triangles attributable only to floor vertices | 78 | 258 |
| Other penetrating triangles | 341 | 1,026 |
| Of the other penetrating triangles, fully locked | 260 | 825 |
| Reverse body pokes | 20 | 61 |

The 825 fully locked triangle occurrences span 17 faces outside the recovery patch. Most witness regions fall at the neck. Vertex 1060 appears in 87 poses and 1518 in 86, with the `z_extremity` blocked-push reason on both. The earlier P16b6 pose targets already identified both IDs at Full Plus and Full Winter. Every observed reverse poke maps to one of three fully locked faces, 1202, 373 and 2548. Those associations stay distinct from the existing rest-bleed floor. The 201 other triangle occurrences with at least one unlocked vertex need separate feasibility checks.

The stretch miss is localized to `PlusOnBaphomet@1`. Edges 588–1270 and 633–1096 exceed the 4u envelope by approximately 0.000051u and 0.001243u. Both edges are editable in the recovery patch. Shortening those edges would leave the persistent neck contact in place. Keep the existing locks and H9b fallback. Review the exact neck witnesses against the archived Cloak-main native preview and source poses before deciding whether a source fit or an owner-approved protection review is warranted.

#### Trace the recurring Cloak-main neck witnesses

Use the same 27 guard weights for the current capture and P21f archive. Verify matching cloth coordinates and topology, posed body geometry, H9b pose coordinates and the archived P21f OSD hash before comparing IDs. Trace vertices 833, 1060 and 1518 and faces 373, 1202 and 2548 through the unchanged source mesh under posed body load, authored plus fixed fields, conform output, completed pre-stress, each saved stress stage, H9b, the seedless replay and P21f. The authored-plus-fixed snapshot isolates the fields captured at conform input. The archived screenshots establish visible context but do not map to individual triangle IDs.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_neck_trace.py $root --output "$root/ws5_retarget_auto/cloak_residual/neck_trace_verified.json"
```

The two captures matched on cloth topology and positions, posed body geometry, guard weights and H9b pose coordinates. On the 27 guards, vertex 1060 was confirmed in all 27 authored-plus-fixed poses and 1518 in 26. Those counts held through conform, completed pre-stress, stress, H9b and the seedless replay. The unchanged source mesh against the posed body already showed contact at vertex 1060 in 25 guards and at 1518 in 26. Authored input changed depth and pose coverage. Conform reduced hits at vertex 833 from 13 to six. This points to source collar fit as the first place to intervene.

| Focused witness occurrences across 27 guards | Authored plus fixed | Completed pre-stress | H9b and seedless | P21f |
| --- | ---: | ---: | ---: | ---: |
| Confirmed vertex 1060 | 27 | 27 | 27 | 1 |
| Confirmed vertex 1518 | 26 | 26 | 26 | 1 |
| Confirmed vertex 833 | 13 | 6 | 6 | 0 |
| Reverse-poke pairs on faces 373, 1202 and 2548 | 49 | 28 | 20 | 0 |

Both remaining P21f vertex hits were on pinned `BustierXL@0`. Face 373 still flagged on nine guards. The archived Plus image shows the large chest arch cleared and a small opening at the collar. The Winter image still shows a thin neckline rim. The screenshots cannot assign those features to a face ID. P21f is evidence that the targeted contact can be moved, and its archived fit remains over 4u in 19 guards.

#### Cloak-main authored collar refit

Project the P21f pose motion onto existing authored slider rows within the traced neck patch and two tapered rings. Keep the P21f pin at `BustierXL@0`, preserve coupled source motion and X constraints, and cap each fitted slider displacement at 0.25u per vertex. Use the Z-extremity eligibility split only to select authored coordinates that carry no other hard lock. Reconform with the original binding, then replay the original stress and pose-limit passes. Score the decoded diagnostic OSD against H9b on all 87 poses and the individual sliders.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004318_654_p10968"
$preview = "$root/ws5_cached_20261219_215059_442_p25684/P21f-zext/p21f_witness_4.osd"
python -X utf8 tools/ws5_source_collar.py $capture $preview --output "$root/ws5_retarget_auto/cloak_source_collar/screen.json"
```

**Cached result.** The refit changed 25 authored fields at 68 vertices and added no source or output support rows. The control matched the captured stress output before the edited replay. Across 87 decoded poses, the three traced vertices fell from 190 to five confirmed occurrences, the three traced faces fell from 118 to 34 penetrating occurrences, and all 61 tracked reverse pokes cleared. The traced vertices cleared at Full Bustier, Full Winter and Full Plus. The five remaining occurrences are at the pinned guard, Tier 3 BVore guard and two low-Bustier samples.

Total confirmed vertices fell from 1,102 to 916, penetrating triangles from 3,514 to 2,908 and body poke from 721 to 660. None of those three counts increased in any pose. No new spike, fold, crush or smear IDs or individual-slider regressions appeared. The penetration-depth 99th percentile rose in 22 poses by at most 0.000786u. Peak H9b travel was 0.494394u. Peak stretch remained 12.365590u. This supports the source correction as a collar-specific input to the next cached screen. To test the joint target, run the stretch-constrained clearance recovery with the modified pre-stress fields and the corresponding source-derived lock anchors, then compare against the dedicated Cloak-main control. Keep H9b selected pending the full gate and native review.

#### Stretch recovery with the Cloak-main source refit

Start recovery from the captured completed pre-stress fields plus the measured authored reconform differences. Use the decoded source-refit OSD for fully locked and frozen-X coordinates, with the same protection masks and original sparse support. Run the same 12 updates, dense endpoints and shape step as the dedicated Cloak-main control. Keep H9b as the independent comparison and verify the locked coordinates against the source-refit anchors when localizing contact.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004318_654_p10968"
$preview = "$root/ws5_cached_20261219_215059_442_p25684/P21f-zext/p21f_witness_4.osd"
$trial = "$root/ws5_retarget_auto/cloak_source_recovery"
python -X utf8 tools/ws5_source_collar.py $capture $preview --output "$trial/source_anchor.json" --recovery-output "$trial/cloak_main.json"
python -X utf8 tools/ws5_retarget_residual.py $capture "$trial/cloak_main.json" --anchors "$trial/source_anchor.osd" --output "$trial/residual.json"
```

**Paired cached result.** The rebuilt anchor OSD matched the earlier source canary byte for byte. Judge counts and localized witness counts matched across all 87 decoded poses.

| Measure | Original recovery | Source refit with recovery |
| --- | ---: | ---: |
| Confirmed vertex occurrences | 351 | 165 |
| Penetrating triangle occurrences | 1,284 | 678 |
| Reverse body poke | 61 | 0 |
| Confirmed occurrences on the three traced neck vertices | 190 | 5 |
| Triangle occurrences beyond the locked vertex floor | 1,026 | 333 |
| Peak stretch | 4.001243u | 4.001243u |

No readout for contact counts, maximum penetration, stretch or the tracked geometry counts worsened in any pose relative to the original recovery. The same geometry IDs remain flagged, including 4,511 new folds, 3,726 new smears and 780 new crushes versus H9b. The same four individual sliders regress versus H9b. The two editable edges at `PlusOnBaphomet@1` still exceed the ceiling by 0.000051u and 0.001243u. Locked and frozen coordinates stayed exact against the refitted anchors, and no support rows were added.

The source correction survives recovery. The combined candidate fails the full contact, stretch, geometry and travel gates. Keep the source-refitted anchor for the next cached comparison. The recovery geometry remains the larger blocker. An edge-only correction can verify the stretch limit independently. Keep H9b in production.

#### Attribute the Cloak-main recovery defects

Replay the same source-refitted control and export the starting fit, each recovery update and the final shape step before scoring. Require byte equality of the final OSD with the existing combined replay. Compare each decoded checkpoint with H9b and its immediate predecessor across 87 poses and the individual sliders. Keep the source-refitted anchor as the protection reference.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004318_654_p10968"
$preview = "$root/ws5_cached_20261219_215059_442_p25684/P21f-zext/p21f_witness_4.osd"
$trial = "$root/ws5_retarget_auto/cloak_source_trace"
python -X utf8 tools/ws5_source_collar.py $capture $preview --output "$trial/source_anchor.json" --recovery-output "$trial/cloak_main.json" --trace-recovery
python -X utf8 tools/ws5_retarget_trace.py $capture $trial --report-name cloak_main.json --anchors "$trial/source_anchor.osd" --output "$trial/defect_trace.json"
```

The final OSD reproduced the paired source-refit recovery byte for byte. All checkpoints kept fixed fields, sparse support and fully locked coordinates exact. Maximum frozen-X round-trip drift was 0.000007643u, within the existing 0.00002u tolerance.

Of the final 4,511 H9b-relative new fold occurrences, 114 first appeared in the starting fit, 4,395 during recovery and two in the shape step. The shape step removed 25 folds relative to its immediate predecessor while adding those two. Updates 1–5 account for 2,175 first appearances. Updates 3 and 4 are the strongest early contributors with 507 and 521. The distribution rules out assigning the bulk of the damage to a single update.

**Test update eight first.** It has the most final fold occurrences that appeared or reappeared at that update and remained through the final fit (598). It also first introduced 947 of the final 3,726 new smears and 254 of the final 780 new crushes. Screen one soft geometry-preservation term there with matched support and settings. Require preserved clearance and no new fold, smear, crush, spike or individual-slider regression versus the combined control. Compare the complete decoded run before considering similar changes on the earlier updates. Seven of the 11 final new individual-slider smear occurrences were present in the starting fit and need their own attribution.

#### Soft geometry preservation at Cloak-main update eight

At update eight, identify initially clean face occurrences that develop a fold, crush or smear in the ordinary proposal. Assign one slack per face to cover the largest component of relative edge motion beyond 10% of its shortest starting edge, with a 0.0025u minimum allowance. Price the slack so the ordinary proposal's measured overage costs one quarter of its linear objective gain. Keep the exact stretch envelope and shared support. Apply the same recovery and final shape step after the guarded update and compare decoded defect identities against the source-refitted control.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004318_654_p10968"
$preview = "$root/ws5_cached_20261219_215059_442_p25684/P21f-zext/p21f_witness_4.osd"
$trial = "$root/ws5_retarget_auto/cloak_soft_update_08"
python -X utf8 tools/ws5_source_collar.py $capture $preview --output "$trial/source_anchor.json" --recovery-output "$trial/cloak_main.json" --soft-geometry-at 8
python -X utf8 tools/ws5_retarget_audit.py $capture "$root/ws5_retarget_auto/cloak_source_recovery/auto_diagnostic.osd" "$trial/auto_diagnostic.osd" --seed-label recovery_control --output "$trial/compare.json"
python -X utf8 tools/ws5_retarget_residual.py $capture "$trial/cloak_main.json" --anchors "$trial/source_anchor.osd" --output "$trial/residual.json"
```

**Cached verdict: no-go.** The penalty applied to 2,319 pose-face occurrences. The decoded fit reached 3.999902u, compared with 4.001243u in the source-refitted recovery control. Confirmed contact rose from 165 to 403, penetrating triangles from 678 to 2,116 and body poke from zero to 82 across the same 87 poses. The locked non-floor vertex and triangle counts were unchanged. The five confirmed occurrences on the three traced collar vertices were also unchanged, so the contact regression came from the movable portion of the fit.

New folds versus H9b rose from 4,511 to 4,694, new smears from 3,726 to 4,707 and crushes from 780 to 882. Against the direct recovery control the trial introduced 1,779 fold, 2,947 smear and 531 crush occurrences at new locations and regressed three individual sliders. Fixed fields and protected coordinates remained exact, with no new support. H9b peak travel reached 8.368u. Reject this penalty and retain the source-refitted recovery control. A small repair of its two over-limit Plus edges would test the 4u ceiling without changing the recovery trajectory. Broader geometry work needs direct nonlinear contact checks alongside the geometry objective.

#### Decide whether to expand the recovery solver

On the source-refitted Cloak-main control, 132 of the 333 non-floor-only penetrating triangle occurrences are fully locked. These occurrences span ten faces. Face 54 alone accounts for 87, one in every pose. It has two rest-bleed-locked corners and an independent sample hit at all four checked endpoints, including Full Plus where none of its corners is confirmed. It cannot be credited entirely to the existing vertex floor.

The other 201 triangle occurrences have at least one vertex inside the recovery patch and occur in 11 poses. The decoded shared-slider map has active support for at least one corner in 189 of them, leaving 12 additional occurrences with no pose-active degree of freedom. Active support establishes room to move, while joint clearance still needs a feasibility check. Zero non-floor contact is unreachable with this fixed anchor and support. A larger recovery patch or more iterations cannot clear face 54.

Prioritize an owner-run visual review of the seedless Gorget clearance control before investing in a broader geometry solver. Compare matched views against H9b and P18j at Full Winter and Full Plus. Check individual `BreastsSmall@1` and an intermediate Winter view for panel proportion, rivets, tips and any visible fold or smear. This export runs fresh native capture, so the owner runs it from a compatible workspace.

The original seedless OSD inherited 0.623700u of unequal movement from supported pre-stress on the `DoubleMelon` group containing vertices 532, 719 and 1315. The native exporter correctly rejected it. Supported pre-stress now projects coupled increments onto shared translations before recovery. The preview validates the decoded file before starting native capture and repeats the check at export.

For a bounded repair of the old diagnostic, project its existing group increments and run the local `BustierXL@1` contact repair. Projection alone introduced contact in four Winter poses. The repaired variant decodes with zero contact on 87 poses, 3.999902u stretch, 0.000000238u group drift, zero locked and frozen-X drift, and original sparse support. It has 16 new spike occurrences versus H9b and remains a visual diagnostic.

```powershell
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trial = "$root/ws5_retarget_auto/gorget_coupled/projected_repair"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture "$root/ws5_retarget_auto/plus_contact/contact_repair.osd" --project-seed-groups --repair-pose BustierXL@1 --output "$trial/gorget.json"
```

The fresh coupled replay is the preferred preview. Run the eight-update path with the corrected seed, then repeat the Plus repair. The resulting decoded OSD has zero contact across 87 poses, 3.999902u peak stretch, 0.000000238u group drift, zero new support and exact fixed fields. It has nine new spikes, 2,173 new folds and 5,505 new smears versus H9b. H9b peak travel is 8.011u.

The native preview reported three spike occurrences on 27 guards. Decoding the same OSD on the cached mesh reproduced the counts and identified vertex 532 at `BustierXL@0.9` and vertices 532 and 1931 at `BustierXL@1`. Vertex 532 is the lowest active garment vertex at both poses. Its edge to 1317 lengthens from 0.299u at rest to 3.741u at Full Winter. For the same pose the edge is 0.896u in H9b and 1.413u in P18j and the buffered preview, where 532 is not a spike. This is the strongest match for the lower-left needle reported in the Winter screenshot. Vertex 1931 forms a separate nearby witness. The screenshot cannot uniquely identify either vertex by itself.

At Full Winter the 532–1317 edge already measures 3.745u in the corrected supported pre-stress seed. The older uncoupled clearance fit has a 0.636u edge there. The prior update-eight attribution applies to a different artifact and does not explain the new 532 witness. Keep the seam group 532/719/1315 coupled. A bounded follow-up should target the coupled seed or first recovery state with local-rotation shape and hinge terms, testing both witness groups, adjacent trim, and neighbor defects. Keep the existing endpoint and intermediate clearance and 4u stretch checks. Inspect outer trim silhouette separately from texture banding.

```powershell
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trial = "$root/ws5_retarget_auto/gorget_coupled"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --output "$trial/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture "$trial/auto_diagnostic.osd" --repair-pose PlusOnBaphomet@1 --output "$trial/plus/gorget.json"
python -X utf8 tools/ws5_retarget_preview.py $capture "$trial/plus/contact_repair.osd" --label gorget_seedless_coupled --verify-zaps
```

If the visible defects warrant a solver change, replace the edge-vector preservation box with local-rotation ARAP and rest-relative hinge bending from the verified energy helpers. Use the shared slider parameterization throughout recovery. Keep the exact stretch envelope and require nonlinear forward and reverse witness checks before accepting a step, including clear samples near the moving patch. Use the seedless clearance control as the Gorget comparison and keep Cloak-main's locked residual separate from the movable contact target. The two small Plus stretch overruns are an optional sanity check.

The source-refit replay currently adds the reconform difference to completed pre-stress. The per-field rerun applies the single-slider limiter, while the merged completed pre-stress field is not re-limited. Recheck that handoff before widening the source edit. The paired audit's original pre-stress travel field still uses the captured reference. Measure travel from the refitted start separately when evaluating recovery drift.

#### Gorget rotation-invariant trim screens

Use the coupled seedless clearance fit as the reference. Fit the 532–1317 and 1931–871 neighborhoods separately and together in existing shared slider coordinates. Include neighbors across the patch edges in the ARAP and rest-dihedral terms. Compare an energy proposal and a tangent-constrained proposal, then screen each decoded step on all 87 poses and individual sliders. Reject candidates with forward or reverse contact, stretch above 4u, new geometry identities, or individual-slider regressions.

Both full-strength shape proposals and contact/stretch tangent proposals failed the decoded gates. A 1/8 step on the 532 neighborhood cleared all nine cached spike occurrences (including the three native guard occurrences) with zero contact and 3.999902u stretch, but added two folds and seven smears. The 1931 neighborhood alone cleared only one spike and added more geometry defects. Solving both tips at once likewise added more defects.

The feedback from the decoded checks localized most new smear to face 3825 at low Winter and Plus. Control-relative shape terms at the affected intermediate poses removed those smears. The remaining fold pair was 1674/3825 at `BustierXL@0.525`. The hinge was already 153.36 degrees in the control. A shape-and-bend step reduced it to 153.16 degrees while vertex 1897's displacement deviation crossed from 0.749287u to 0.751233u, above the Judge's 0.75u fold-localization threshold. Pinning the intermediate pose produced a strict cached pass at 1/16, but cleared 532 only at `BustierXL@0.825` and shortened the Full Winter edge by just 0.041u.

Restoring the 532 group to its H9b fields in the starting fit enlarged the Full Winter edge to 7.267u and raised new spikes from nine to 19 after recovery. The neighboring fields need to move together. Close this single-group rollback.

Adding a local deviation guard at vertex 1897 and increasing the two intermediate face preservation weights to 36 produced two strict decoded passes. The quarter step shortened the Full Winter 532–1317 edge from 3.741u to 2.815u and cleared all nine cached spikes, 34 folds and 40 smears relative to the coupled clearance control. Both 1/4 and 1/8 retained 3.999902u and zero contact on all 87 poses with zero new geometry IDs or individual-slider regressions. The quarter OSD has zero locked/X drift and 0.000000238u group drift in the preview preflight. Peak H9b travel remains 8.011u. Use this as a visual shadow candidate and keep H9b selected for production.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$control = "$root/ws5_retarget_auto/gorget_coupled/plus/contact_repair.osd"
$trial = "$root/ws5_retarget_auto/gorget_trim_stiffer"
python -X utf8 tools/ws5_gorget_trim.py $capture $control --case tip_532 --protect-face 3825 --protect-face 1674 --protect-pose BustierXL@0.125 --protect-pose PlusOnBaphomet@0.125 --protect-pose BustierXL@0.525 --deviation-guard BustierXL@0.525 1897 --protection-stiffness 36 --fractions .25 .125 --output "$trial/screen.json"
```

Five of 50 decoded trials met the paired gate. The 5/16 step is the preferred visual candidate and reproduced byte for byte. It shortened the Full Winter edge to 2.585u, cleared all nine spike occurrences and removed 34 folds and 49 smears relative to the coupled control. It kept zero contact, 3.999902u peak stretch, exact protected axes, shared group offsets within 0.000000238u and no new support. There are still 2,139 new folds and 5,503 new smears versus H9b, and peak travel remains 8.011u. At 3/8 one new fold appears on face 3272 at `PlusOnBaphomet@0.85`. The half step also introduces a spike at group member 1315. Stop at the strongest passing step tested and verify the affected trim in an owner-run native shadow.

```powershell
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trial = "$root/ws5_retarget_auto/gorget_trim_extent"
python -X utf8 tools/ws5_retarget_preview.py $capture "$trial/tip_532_0.3125.osd" --label gorget_seedless_trim --verify-zaps
```

#### Rotation-invariant recovery and travel policy

Keep the native `gorget_seedless_trim` export and H9b as visual and production references. Native scoring of the trim recorded zero spikes and contact in 27 guards with 3.999902u stretch. The Full Winter screenshot still shows a pointed lower-left tip and some rippling. Avoid sizing the broader solver around the spike count alone.

The first integrated Gorget screen adds local-rotation ARAP and rest-dihedral gradients to each shared recovery update. The shape gradient has one quarter of the normalized linear recovery objective's scale, with hinge weight 0.20 relative to ARAP. Trial step sizes are checked against the nonlinear edge envelope and actual Judge forward and reverse contact on the full 87-pose panel. A trial keeps previously clear poses clear, cannot grow any panel-wide contact count or maximum depth, and is rejected if it grows an edge outside the envelope. The final shape step uses the same acceptance checks. The decoded output is evaluated independently. Replay on the source-refitted Cloak-main after the Gorget comparison supports extending the method.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --rotation-recovery --output "$root/ws5_retarget_auto/gorget_rotation_recovery/gorget.json"
python -X utf8 tools/ws5_retarget_clearance_start.py "$root/ws5_probe_20261220_004511_939_p34188" --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --recovery-contact-check --output "$root/ws5_retarget_auto/gorget_nonlinear_control/gorget.json"
```

Both arms completed eight recovery updates and the shape step. Each trial used the same starting fields, support, contact tolerance and backtracking ladder. The ARAP arm accepted seven half-strength recovery updates after its quarter-strength first update. The acceptance-only control accepted five steps at quarter strength or below. Its recurring blockers on larger trials were low-Plus poses around 0.075–0.175 that started clear.

| Decoded measure across 87 poses | Nonlinear acceptance only | ARAP and bending with nonlinear acceptance | Native trim benchmark OSD, cached score |
| --- | ---: | ---: | ---: |
| Confirmed vertex occurrences | 1,875 | 801 | 0 |
| Penetrating triangle occurrences | 4,837 | 2,034 | 0 |
| Reverse body-poke occurrences | 465 | 194 | 0 |
| Peak stretch | 4.458145u | 4.302742u | 3.999902u |
| New folds / smears / crushes versus H9b | 442 / 1,710 / 227 | 1,018 / 7,750 / 883 | 2,139 / 5,503 / 310 |

The energy arm moved farther toward clearance and incurred substantially more distortion than the acceptance-only arm. Neither reached the benchmark. Keep the trim benchmark and defer transfer to Cloak-main. The next bounded solver test should include clearance tangent constraints for the currently clear poses in the step solve, refresh the constraints when a trial finds new contact, and retain exact nonlinear rejection. Compare geometry at matched clearance and stretch.

**Approved reference split.** Retain 3u peak and 0.75u RMS relative to H9b for downstream patchers. For replacement recovery, designate the exact supported pre-stress start, including approved source-refit anchors, as the movement reference. Keep H9b peak/RMS available for comparison. Set replacement limits on a paired canary sweep with existing lock, clearance, 4u, geometry and visual gates. The old limits are not inherited automatically. For perspective, the trim moves 4.317u peak and 0.929u RMS from supported pre-stress, versus 8.011u peak and 1.049u RMS from H9b. The combined Cloak-main recovery moves 5.397u and 0.964u from its source-refitted start. These are candidate measurements and do not authorize replacement thresholds or promotion.

Recomputing against the current coupled supported start gives maximum H9b reference separations of 9.058309u at Gorget vertex 1500 and 8.851097u at Cloak-main vertex 925, both at `BustierXL@1`. Two equal peak limits would need at least 4.529155u and 4.425549u respectively before a pose could lie in both envelopes. These are geometry-only lower bounds and do not imply either cap would yield clearance and stretch feasibility.

#### Active clearance control and approved travel reference

Experiment A uses the exact Gorget capture and eight-update schedule above. Run the control without rotation energy. Each update constrains previously clear poses with forward and reverse contact tangents within 0.10u. The linear bound reserves 0.0001u where available and permits zero motion. Coupled group expansion consumes the same remaining clearance. If the full move contaminates a clear pose, rebuild the affected planes at that trial, translate them to the current coefficient origin and re-solve once. Keep nonlinear acceptance and global backtracking for any remaining violations. Already-penetrating poses retain aggregate count and maximum depth guards. A change in which dirty pose carries a contact is possible. Adaptive Judge samples remain authoritative.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$auto = "$root/ws5_retarget_auto"
python -X utf8 tools/ws5_retarget_clearance_start.py $capture --limit-recovery-stretch --local-recovery-step --recovery-steps 8 --judge-contact-target --dense-endpoints --active-clearance --output "$auto/gorget_active_clearance_repeat/gorget.json"
```

For downstream H9b corrections retain 3u peak and 0.75u RMS against disk. Automatic replacement reports use the actual coupled supported pre-stress start including any approved source anchors. The H9b comparison remains visible. A null `travel_policy.passed` means limits await paired canary calibration. Joint acceptance stays closed. The standalone audit's `--replacement` reconstructs the original capture's supported start only. For source refits use the in-run report. The other reference's historical 3u and 0.75u exceedances are diagnostics.

**Control verdict, 2026-12-21.** Stop Experiment A. Read `.dv_bench/runs/ws5_retarget_auto/gorget_active_clearance/gorget.json` and the sibling `auto_diagnostic.osd`. The eight updates took full steps after six plane refreshes. Accepted body pokes went from 1,826 to 1,124, 582, 320, 173, 67, 14, 4 and 0. The final shape step also took full scale. Its nonlinear check still had two penetrating triangles at Plus before serialization, down to 0.001475u maximum penetration. Its zero LP slack did not certify clearance. Total runtime was 757s.

| 87 decoded poses | Active clearance | Seedless trim |
| --- | ---: | ---: |
| Confirmed vertices / penetrating triangles / reverse pokes | 0 / 2 / 0 | 0 / 0 / 0 |
| Worst stretch | 4.000038971u | 3.999902u |
| New spikes / folds / smears / crushes vs H9b | 10 / 1,738 / 4,425 / 291 | 0 / 2,139 / 5,503 / 310 |
| Peak / RMS travel from supported start | 4.800 / 0.905u | 4.317 / 0.929u |
| Peak / RMS travel from H9b | 7.603 / 1.024u | 8.011 / 1.049u |

Only `PlusOnBaphomet@1` exceeded 4u and had contact. Five individual sliders regressed relative to H9b. Fixed fields, locked rows and X pins stayed exact, group drift was 2.38e-7u and support did not grow. Do not round the peak down or proceed to the ARAP recovery arm. *(Implementation notes: `checked_step`'s `growth <= 2e-6` per-step allowance against `np.maximum(length, cap)` can accumulate across steps; `ws5_retarget_clearance_start.py` now passes `replacement_start=fields if automatic else None` to `audit(...)` so future automatic runs emit `pending_canary_calibration` / `passed: None` as specified above.)*

#### Post-B review and decision

**Experiment B closed.** The [recorded run](WS5_EXPERIMENT_HISTORY.md#experiment-b-gorget-surface-restoration) reproduced the trim control. The decoded proposal moved 1.986487u peak from trim at `BustierXL@1`. Its measured objective increased 32.5×. Preserve the [archived specification](archive/WS5_EXPERIMENT_B.md) and rejected evidence.

**Design finding.** In `ws5_gorget_restoration.py`, `evaluate_energy` starts with zero coefficient and slider displacement, and clean faces begin at their own reference. Those penalties have zero first derivative there, up to numerical error. The single call to `solve_step` uses only the gradient at that point. The ±0.03 bound applies per coefficient, and stacked pose motion can be much larger. The exact decoded checks caught the overshoot. This result rejects the single full linear step. The feasibility of a curvature-aware solve remains open.

**Recommendation.** Keep H9b for release with per-shape triage. The six front views support keeping seedless trim as the visual target. Its 7,952 H9b-relative defect occurrences and pending replacement travel limits still block promotion. The owner authorized a nonlinear rewrite with synthetic review first.

**Approved Sol assignment.** Start with one synthetic two-triangle hinge and shared signed slider weights above unity in magnitude. Test whether retaining curvature from clean-face and displacement terms limits stacked motion while reducing actual energy. Reuse `GarmentEnergy` and `movement_map` in an isolated test fixture. Compare the same starting geometry and constraints with B's first-order step. Record predicted and actual energy changes, peak posed movement, clean-face strain, and constraint residuals. Include a rigid rotation, a locked group, and a case where every proposed step must be rejected. Require deterministic replay, exact protections and zero accepted energy increases. Return the fixture, test results and failure examples to Astra for review before asset integration. Keep Judge 1.4 and the B evidence frozen.

**Astra review completed.** The [synthetic comparison](WS5_EXPERIMENT_HISTORY.md#nonlinear-rewrite--synthetic-hinge-review) passed. The [first cached integration](WS5_EXPERIMENT_HISTORY.md#first-nonlinear-gorget-screen) lowered the energy and retained clearance, but failed on new defect IDs and floating vertices. The solver's internal acceptance checks cover energy and stretch. The decoded judge checks every gate independently after that choice.

**Direction replay reviewed.** [The 1/256 fraction](WS5_EXPERIMENT_HISTORY.md#gorget-direction-replay) passed the cached gates. At 1/128 and 1/64 the only new defect was a smear at BustierXL@0.85. Peak movement at 1/256 was 0.000584u. Neither endpoint of edge 532–1317 belongs to the ranked face patch, so changing the fraction alone cannot shorten the visible point.

**Edge ranking reviewed.** [The edge-ranked patch](WS5_EXPERIMENT_HISTORY.md#gorget-edge-ranked-patch) included both tip edges automatically. The endpoints moved almost together. All 87 poses retained clearance, but 143 new defect occurrences and three float regressions blocked export. Before changing the solver, measure the directional energy derivative and feasible shortening of the ranked edges under the same shared basis and witness constraints. Keep any follow-up diagnostic independent of manual tip selection.

**Basis for the hypothesis.** In the active capture the observed tip edge ranks 3rd of 5,892 at both BustierXL@1 and WinterOnBustierExact@1, and 4th at PlusOnBaphomet@1 under this measure. Both endpoints allow Y/Z movement with frozen X. Verify that shared support and coupling permit the relevant motion before interpreting the trial.

**Edge energy review.** [Tangent measurements](WS5_EXPERIMENT_HISTORY.md#gorget-edge-shortening-diagnostic) showed zero energy gradient at three of the top four edges, including the tip. [Adding the omitted small faces](WS5_EXPERIMENT_HISTORY.md#gorget-small-face-restoration-energy) gave a positive energy derivative for direct tip shortening. The decoded trial translated the endpoints together, increased neighboring edge stretch and failed the identity gate. Keep seedless trim as control.

**Synthetic review and transfer.** [Guarded curvature](WS5_EXPERIMENT_HISTORY.md#synthetic-edge-shortening-and-curvature-review) shortened the synthetic edge while retaining 92.44% of the Winter triangle area. The [cached Gorget trial](WS5_EXPERIMENT_HISTORY.md#guarded-gorget-edge-penalty) shortened both tip edges, but adjacent edge growth, new defects and a slider regression prevent visual review.

**Four-shape trial closed.** [The consolidated transfer trial](WS5_EXPERIMENT_HISTORY.md#consolidated-transfer-trial) passed the Nordic control and rejected all three replacement proposals. Close this solver direction under the approved stop-loss. Retain H9b and continue source-level triage.

### 6. Verify the exported result

Check decoded OSD on 27 guards, 20 midpoints, 40 quarter-points and individual changed sliders. Test determinism twice, protected fields, peak and RMS travel, 4u stretch and the full existing relative gates. Reject failed shapes independently. Runtime target is at most 2× H9b, with a 1.5 GB soft target per worker.

### 7. Validate native output and visual quality

**First visual milestone.** On Gorget, preserve P18j's owner-confirmed Plus clearance and demonstrate materially improved Winter center-panel proportions, rivets and lower tips at the same camera and load. Record H9b, P18j and candidate measurements. If the shared formulation cannot achieve that with the current protections, stop expanding the rewrite. On success continue to Cloak-main and the two armor canaries through the source decisions above. Use the P20 controls, Compare v2, pack sweep and owner visual approval before adoption.

## Consolidated transfer trial

Test whether shape-agnostic coupled clearance recovery transfers from Gorget to Cloak-main. Use Nordic S2 as the unchanged control and Blades T4 as the authored-stretch control. Start with the 27 guards, add interpolated poses that fail geometric checks in one bounded retry, then independently score the decoded OSD on all 87 poses. Recovery uses the existing ARAP and bending gradient and exact backtracking with the area-retention and smooth-rest crease checks. This trial measures clearance and safety before any standalone Frank–Wolfe restoration.

Use H9b for individual-slider and localized severity comparisons. Reject new per-pose contact or spikes, protected-field drift, new area or orientation failures, anisotropy increases over 1.0, and float-excess increases over 0.10u. Report regular and small faces separately. Apply the experimental authored-aware edge ceiling per edge and pose. Report full Judge counts alongside locked, floor, unsupported and pose-active contact counts. Pose-active support is evidence of permitted motion. It does not establish that all active contacts can be solved.

The solve worker has a 600-second wall-clock cap. Record audit time separately. Use only proposals that pass the cached gates for owner review. Proceed toward canary calibration only if both target shapes improve and the clean control retains its original fields. Keep Judge 1.4, H9b and the production release gates frozen.

## Shadow stress-pass findings (2026-12-22)

The owner already uses Dynamic Clipping Fix SKSE (Nexus `202893`) for minor skin-vs-garment clipping, making baked spikes and H9b's own reactive overcorrections the priority. Also note that `ws5_retarget_pipeline.py:118–122` implemented the written trial spec above (ARAP on, no `local_recovery_step`, `recovery_steps=4`, hard `AreaGuard`/`CreaseGuard` from iteration 0, `ANISO_LIMIT=1.0`, `FLOAT_LIMIT=0.10`), causing all three active shapes to stop at iteration 0; `checked_step`'s old cumulative `2e-6` drift is fixed via `stretch_envelope`.

Three completed read-only 27-guard shadow screens isolate the actual H9b spike driver:

- **[Preset-scale / pre-stress vs H9b](WS5_EXPERIMENT_HISTORY.md#preset-scale-and-pre-stress-vs-h9b-screen)** (`preset_scale_20261222_032340_758`): H9b's reactive stress pass turns Gorget `1→37` spikes (`5.466→9.801u`), Cloak-main `2→35` spikes (`6.930→12.366u`), Blades T4 `+249` spikes / `+2,851` folds, and Cloak-upper `60→164` folds with zero contact gain. At `75%` uniform weight scale, `pre` drops to `0` spikes on Gorget (`4.065u`), Cloak-main, Cloak-upper (`0` fold), and Nordic S2, and cuts Blades T4 `pre` spikes `1,600→339`.
- **[Pass A shadow screen](WS5_EXPERIMENT_HISTORY.md#pass-a-shadow-screen)** (`pass_a_20261222_043333_937`): ruled out Pass A (`cap_step` `12→4u` changed `0` sliders on all six shapes; `off` did not reduce Gorget/Cloak-main spikes and broke Nordic S2 `PenT 4→236`). Keep Pass A on.
- **[Pushout smoothing shadow screen](WS5_EXPERIMENT_HISTORY.md#pushout-smoothing-shadow-screen)** (`push_smooth_20261222_045257_749`): confirmed root cause. Disabling the `pinned` revert (`MorphEngine.py:2531`) and including `adjusted_mask` in the final feather pass (`MorphEngine.py:2568`) — arm `both` — cut Gorget spikes `37→12` (`-68%`, peak `9.801→7.933u`, calls `49→23`), Cloak-main spikes `35→4` (`-89%`, peak `12.366→9.044u`, calls `44→24`), Cloak-upper folds `164→87` (`0` contact loss), Nordic S2 folds `120→114` (`0` contact loss), Blades T4 folds `8,678→7,748`, and Steel spikes `2,553→2,063` / folds `3,027→2,204`, with modest extra raw skin contact (`Gorget PenT +183`, `Cloak-main +131`).

- **[Pushout smoothing at 80% / 75% scale](WS5_EXPERIMENT_HISTORY.md#pushout-smoothing-at-80--75-scale)** (`push_smooth_scale_20261222_151656_213`): **decisive win.** `both` + `75%` hits **`0` spikes** on Gorget (`37→0`, fold `308→41`, peak `9.801→5.904u`), Cloak-main (`35→0`, float `3→0`, fold `563→195`, peak `12.366→6.728u`), Cloak-upper (`0` spk/fold/crush, `220` PenT), and Nordic S2 (`0` spk/poke, `4` PenT); Blades T4 drops `1,849→400` spk (`8,678→5,723` fold); Steel drops `2,553→844` spk and beats `75%` H9b on poke (`-30`), fold (`-610`), crush (`-21`), and peak (`-1.065u`). At `80%`, Cloak-main hits `0` spikes and Gorget hits `1`.
- **[High-scale smoothing and coarse stretch screen (100% / 90%)](WS5_EXPERIMENT_HISTORY.md#high-scale-smoothing-and-coarse-stretch-screen-100--90)** (`high_scale_20261222_154848_840`): **`ssmt` (`strong_smooth`) hit `0` spikes at 90%** on Gorget (`100%`: `3` spk, `6.254u`; `90%`: `0` spk, `5.612u`) and Cloak-main (`100%`: `2` spk, `180` fold, `7.443u`; `90%`: `0` spk, `142` fold, `6.675u`), and swept Cloak-upper/Nordic S2 — **tradeoff:** `Float` rose on Gorget (`0→13`/`1→15`) and Cloak-main (`2→85`/`1→47`), and **`Poke` exploded on Steel (`2,863→5,618`, `+2,755` at 100%; `2,383→4,613`, `+2,230` at 90%)**. **`crse` (`ENABLE_COARSE_STRETCH_FIX=True`)** was a no-op (`lps0`) on Gorget/Cloak-main/Cloak-upper/S2, but **strongly improved armor:** Blades T4 `Spk 1,843→1,766` (`lps10`) and **Steel `Spk 2,063→1,513` (`-550`), `Poke 2,863→2,498` (`-365`), `Float -50`, `Peak 24.700→21.395u` (`-3.305u`, `lps51`)**.
- **[Spike-guard screen (100% / 90%)](WS5_EXPERIMENT_HISTORY.md#spike-guard-screen-100--90)** (`spike_guard_20261222_162254_432`): **ruled out all three non-smoothing guards on top of `b+cr`.** `lwcap` = `+0` on all 6 shapes; `outl` = `+0` on 5 shapes (`-2/-6` spk on Steel); `spkpl` = `+0` on 4 non-armor shapes and regressed Blades T4 (`+46` fold) & Steel (`Poke +1,607`, `Peak +3.779u`). Remaining spikes under `both` are multi-vertex pushout ridges, so next isolate interior vs feather smoothing.
- **[Interior vs feather smoothing split (100% / 90%)](WS5_EXPERIMENT_HISTORY.md#interior-vs-feather-smoothing-split-screen-100--90)** (`smooth_split_20261222_170719_310`): **new best candidate `int_s`** (`both` + `ENABLE_COARSE_STRETCH_FIX=True` + interior `4/6/0.45`, default feather `2/2`). Hits **`0` spikes at 90%** on Gorget (`4`/`0`, peak `6.440/5.780u`) and Cloak-main (`2`/`0`, fold `227/183`, peak `7.608/6.826u`), sweeps Cloak-upper & Nordic S2, and **beats `ssmt` everywhere on armor:** Steel `Spk 2,553→1,162` (`100%`) / `2,101→719` (`90%`), cutting Steel `Poke` **`5,618→3,312`** vs `ssmt` and Cloak `Float` **`85→65` / `47→31`**. Proves post-loop feather `(2,2)` is essential (`fth_0` regressed folds/Steel everywhere), while widening feather (`fth_s`) caused most of the `Poke` blowup.
- **Native `dir_m` canaries & Canary #3 closure (2026-12-23):** Added opt-in `ENABLE_STRESS_DIR_M_SMOOTH` (`MorphEngine.py` + `Converter.py`/`bench/Report.py` hash). Canary #1 (`20261223_043632_946_p36104`, `dir_m` only) cut vs H9b (`20261223_041828_910_p33932`): `Spk 536→410`, `Fold 3,011→1,939`, `Poke 4,874→4,659`, `0 Worse`. Canary #2 (`20261223_060614_951_p34220`, `+ crse=True`) cut further to `Spk 335 (-37.5% vs H9b)`, `Fold 1,943`, `1 Worse` (`Nordic B2 front`). **Canary #3** (`20261223_174713_117_p7292`, `3/3/0.35`, `dir_m+crse`) beat Canary #2 on `Conf` (`1,962→1,913`, `-49`) and `Crush` (`398→363`), but lost on `Spk` (`335→414`), `Fold` (`1,943→2,206`), `Poke` (`4,677→4,806`), and `11 Worse / 30 Mixed / 41 Reg` — visual review (`Fix Clipping` off) showed no major `Steel` change on `Winter`, persistent `Steel Plus` twin ovals + specks, and `Imp Light T1-strap` still floating on `Winter`. **Closed Canary #3 and restored Canary #2 (`4/6/0.45`, `dir_m+crse`) as experimental baseline** (H9b stays production default).
- **Stage 0b, UBE B/C shadow screen, & Technique F (`EnvMap`/`EnvMask`) (2026-12-23):** Captured 6 fresh matched Canary #2 caches (`eng=110807`, `p34732`/`p10380`/`p36652`/`p34960`/`p34348`/`p36428`). `ws5_matched_pose_20261223_222306` attributed `Steel` disk fields at `WinterExact@1` (`float=173 grow=1.323`) and `Plus@1` (`float=115 grow=1.885`). `ws5_ube_bc_20261223_223144` **rejected all 3 arms**: `b_guard` (`REJ 5/6`; `Steel NewBur=156 Deep=270 Rev=10,687 Spk +113`; `Cloak-upper 22/0` still diverged via halved groups / ref-body coupling finalize), `c_incr` (`REJ 6/6`; slashed `Float` but exploded `Spk`/`Fold`/`Crush` everywhere), and `bc_both` (`REJ 6/6`). **Technique F (`ws5_env_metal_20261224_003751`):** `EnvMap`/`EnvMask` classified 6/6 cleanly — **`Breastplate (Bouncy)`** and **`S2`** `METAL=YES`, excluding `Gorget`, `Cloak-main`, `Cloak-upper`, and `T4`. Post-stress `metal_rigid2/4` exploded `Steel` `Poke` (`3,390→28,012`), whereas **pre-stress `pre_rigid4`** (UBE order) cut `Steel` `Spk 1,125→825 (-27%)`, `Fold 1,898→893 (-53%)`, `PenT 3,222→2,592 (-630)`, `Peak 20.48→18.90` (`Poke +14.7%`, `Winter grow 1.105→1.390`, `Plus conf 25→33`, `NewBur=301`) and `S2` `Fold 59→2`, `Crush 114→8` (`NewBur=4`), while auto-excluding `T4`.
- **Priorities 1–3: Materialized Disk Parity, 4-Endpoint Stage 0, & Option 1 `pre_rigid` 1/2/4 Sweep (2026-12-24):** Fixed `ws5_ube_bc_screen.py`, `ws5_env_metal_diag.py`, and `ws5_matched_pose_diag.py` per Astra audit (`27/27` unit tests pass). `ws5_matched_pose_20261224_014333` recorded all 4 C2 cache endpoints (`Steel`: `Winter70% 173/1.323/50`, `Winter100% 178/1.537/161`, `Plus75% 106/1.749/155`, `Plus100% 115/1.885/187`) alongside H9b/C2/C3 calibrated scorecards (`T1-strap` `Plus75%` `Poke 44→1,167→9`, `Winter70%` `Grow 2.840/2.838/3.316`). Re-scoring `ws5_ube_bc_screen.py @caps --verify-zaps` under exact materialized serialized disk parity confirmed all rejection verdicts (`b_guard`, `c_incr`, `bc_both` `REJ 5/6`; only `S2` `PASS 0/0/0/0`; `Steel control` `3,080` poke / `2,844` penT / `4,061` smear). Under the same serialized disk parity, **`Nordic S2` (`METAL=YES`) PASSED `0/0/0` (`UniqH=0`)** at **`pre_rigid1`, `pre_rigid2`, AND `pre_rigid4`** (`Fold 56→2 [-96%]`, `Smear 260→23 [-91%]`, `Crsh 116→8 [-93%]`), clearing the earlier 4 `Plus@0%` hits as unmaterialized-field artifacts. All 4 non-metal shapes (`Gorget`, `Cloak-main`, `Cloak-upper`, `T4`) were `REJ` across `1/2/4`. **`Breastplate (Bouncy)`** at `pre_rigid1` held `Fold -39%`, `Crsh -34%`, `Spk -9%`, `PenT -5%`, `Float -1.2%` with **`+0.3%` `Smear`** (`4,061→4,074`) and `110` unique resolved verts, but remained `REJ` (`UniqH=146`, `NewB=299`, `Deep=257`) anchored on **`vid 441/479`** (`+3.867→-3.863`, same `feather_incl` bifurcation pair) and `148/182`.
- **Bifurcation closure on `Steel` & Stage 4 active-set `A` (`2026-12-24`):** `ws5_env_metal_20261224_024158` confirmed **`pushout_bifurcation` 4/4** on both `pre_rigid1` (`vid 441/479, 105, 533`) and `pre_rigid1_dir` (`REJ UniqH=164`, `vid 148/182, 441/479`), closing `pre_rigid*` on `Steel`. Stage 4 active-set `A` (`ws5_stage4_a_20261224_043343`, `tools/ws5_ube_a_screen.py`) **`PASSED 6/6` (`27/27` guards, `NewB=0 Deep=0 Lost=0`)**: **`a_clr_sl`** (`+0.05u` micro-slack only on already-over-limit edges, never creating new spikes) **eliminated `nl_edge` across all 6 shapes (`0` remaining)** — `Cloak-main` strict win on every metric (`Slv=47 Poke 233→195 PenT 1,129→1,017 Fold 281→219 Smear 2,305→2,160 Crsh 178→165 Resv=48`), `Gorget` (`Slv=47 nl_rej=0 Spk 9→5 Poke 135→120 PenT 1,019→867 Fold 421→483 Peak 8.87→8.37 Resv=79`), `Breastplate` (`Slv=87 nl_edge=0 Spk 1,211→1,190 PenT 2,844→2,797 Float 3,229→3,205 Resv=87`, tradeoff `Poke 3,080→3,269 Fold +60 Smear +132`), and `T4` (`Slv=73 nl_edge=0 PenT 3,978→3,900 Resv=119`). `a_clr_lp` (`slack=0`) still stalled on `1e-5` curvature (`Steel nl_edge=39`). **Technique G CLOSED (`ws5_bone_bind_20261224_053655`):** ruled out bone-mismatch binding across 7/7 shapes (`NB->Br=0, Br->NB=0, KnnMx=0` on `T1-strap`, `Breastplate`, `Cloak-main`, `Cloak-upper`, `T4`; `S2` `SB_dMed=+1.439`). **`Breastplate` `Poke +189` attributed (`tools/ws5_poke_diff_diag.py`, `parity=OK`):** `still_has_buried_corner=614/675 (91%)`, `shifted_into_tri_interior=404`, `normal_aligned=117`, `entered_max_dist=114`, `crossed_cloth_plane=30 (4.4%)` with `486` resolved — partial-pullout transition artifact, not a geometry regression.
- **Stage 5 Canary #4 REJECTED as wired (`2026-12-24`):** `ENABLE_ACTIVE_SET_CLEAR=True` (`20261224_063649_949_p27740`, `fp=facb87f16e9e`, `full:active`; sweep `sweep_20261224_065340_387_p3788`, `544.2s`, `2/49` clean across all `t`). Headline `Bench.py compare` vs C2 (`20261223_060614_951_p34220`) mixed `fast:active` (`@1`) with `full:active` (`@0.25/0.5/0.75/1`), masking the real tradeoff (`Spk 335→148` was a pose-ranking artifact). **Apples-to-apples `@1` vs C2:** `worst(@1)` `Conf 1,962→1,842 (-6.1%)`, `Poke 4,677→4,909 (+5.0%)`, `Spk 338→341 (+0.9%)`, **`Fold 1,953→2,360 (+20.8%)`**, `Crsh 401→410 (+2.2%)`; `sum(@1)` **`Conf 3,445→2,834 (-17.7%)`**, `Poke 10,431→10,660 (+2.2%)`, `Spk 656→652 (-0.6%)`, **`Fold 4,033→6,553 (+62.5%)`**, **`Crsh 855→1,166 (+36.4%)`**. Restored `ENABLE_ACTIVE_SET_CLEAR=False`; H9b stays production default and Canary #2 stays experimental baseline. Added non-result `Config.VERBOSE_CONSOLE_LOG=False` / `Converter.py --verbose` (compact console output; full details in `<out_mod_dir>/conversion.log`; Judge `1.4` frozen).
- **Stage 5 Canary #4b (fold/crush guard) — ENABLED as experimental baseline (`2026-12-24`):** Added clean-room patch-sized local fold/crush no-harm guard (`fold_crush_guard=True`) to `ActiveSetClear.py` + `tests/test_active_set_clear.py` (passed on Windows). Native `fast:active` `20261224_170658_575_p9156` (`cfg=383964`, `eng=1.0(d3c9e4)`): vs C2 `Conf 1,962→1,851 (-5.7%)`, `Poke 4,677→4,765`, `Spk 335→338`, `Fold 1,943→1,982 (+2.0%)`, `Crsh 398→383 (-3.8%)` (`9 Better | 3 Worse`); vs H9b `Worse: 0` (`Spk -36.9%`, `Fold -34.2%`). On unified `sum@1` (`endswith("@1")`), **C4b beats both C2 and H9b across all 5 metrics:** `(9371, 20906, 3011, 7504, 1142)` vs C2 `(9992, 20958, 3019, 7729, 1159)` and H9b `(10137, 21221, 3754, 12194, 1420)` (unguarded C4: `(8909, 21424, 3009, 11082, 1513)`). Continuous sweep `sweep_20261224_194156_275_p27724` (`601.8s`, `2/49` clean) beat C4 sweep across all 5 metrics with **`0 Worse`**: `Conf 2,818→2,696 (-4.3%)`, `Poke 5,007→4,914 (-1.9%)`, `Spk 293→274 (-6.5%)`, `Fold 2,740→1,911 (-30.3%)`, `Crsh 403→378 (-6.2%)`. Visual review (`Fix Clipping` off): `Marika`/`Tas 2` clean; `Blades B1`/`Imp Light B1-crotch` zero rest corruption (extreme intersecting crease); `DX Cassandra` (`Robe`) float confirmed pre-existing in H9b/C2 (`Plus flt=29→33`, `Winter flt=74→68`). **Owner approved `ENABLE_ACTIVE_SET_CLEAR=True` on `ws5/solver-v2-prototype`** (H9b on `main`, Judge `1.4` frozen, goldens untouched).

## Alternative paths and research basis

The lower-cost release path is H9b with [Outfit Studio triage](../tools/ws5_fallback_triage.py) and source-level fixes for persistent visible defects. If the shared-weight test isolates a representation conflict, a separate runtime corrective driven by the actual stacked load could express a nonlinear path. That changes compatibility and deployment, and requires an owner decision. Increasing a cap alone cannot move an invariant edge.

The design draws on [Brouet et al., Design Preserving Garment Transfer](https://www.inrialpes.fr/sed/people/boissieux/GARMENT_TRANSFER/abstract.html) for fit and proportion, [Sorkine and Alexa, As-Rigid-As-Possible Surface Modeling](https://igl.ethz.ch/projects/ARAP/) for local detail, and [Huang et al., Intersection-Free Garment Retargeting](https://huangzizhou.github.io/research/cloth.html) for progressive fitting, contact and boundary shape. These are design references. The signed, sparse BodySlide representation and intentional tucked contacts require their own feasibility and validation tests.
