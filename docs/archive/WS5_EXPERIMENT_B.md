# WS5 Experiment B — Gorget implementation checklist for Sol

**Closed. Cached proposal rejected.** See the [recorded run](../WS5_EXPERIMENT_HISTORY.md#experiment-b-gorget-surface-restoration). The checklist below documents the implemented trial. Follow the root AGENTS.md reading order, then the
[active decision](../WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference).
Work on `ws5/solver-v2-prototype`. Deliver code, synthetic tests and an owner command.
Stop before asset execution. The owner runs the Windows/MO2 screen and preview.

**Hypothesis.** One constrained restoration of recurring face defects can reduce
distortion while retaining the seedless trim's clearance. The visible Winter tip
and flap rippling still need human review even if every numeric check passes.

## 1. Build an isolated cached tool

- [ ] Add `tools/ws5_gorget_restoration.py` and `tests/test_ws5_gorget_restoration.py`.
  Implement the proposed CLI below with a testable scorer and decision function.
  Leave production H9b, Judge 1.4, config, goldens, captures and earlier tools intact.
  Insert the experiment after decoding the trim and before native preview.
- [ ] Follow `ws5_retarget_preview.py` for dependency and zap verification and
  `ws5_gorget_trim.run` for replay restoration, pose context and OSD decoding.
  Check capture identity below, Gorget, engine `f77997`, scoring context and SHA-256
  before solving. Require a nonempty eligible slider subset. Reconstruct full fields
  over captured H9b, including fixed contributions. Never use trim's `screen.json`
  as a clearance-start report or start from Experiment A or P18j.
- [ ] Score H9b and decoded trim on identical 27 guards + 20 midpoints + 40
  quarter-points. Keep raw signed stacked weights including values above one.
  Use `probe.judge_snapshot` for contact and stretch and `ws5_retarget_shared.geometry`
  for masks. Save individual trim slider masks and peak stretch separately.
- [ ] Require zero confirmed penetrations, penetrating triangles, body pokes and
  spikes across the 87 poses. Peak stretch must round to 3.999902u at six decimals.
  Count trim-only masks against H9b per pose, then sum occurrences across poses.
  Expect 0 spikes, 2,139 folds, 5,503 smears and 310 crushes. **Mismatch means
  blocked.** Write expected vs actual, exit nonzero before optimization and leave B open.

## 2. Make one proposal

These implementation defaults follow the existing prototypes. Freeze them before
the run. Do not sweep weights, manually select tips or retry with another patch.

- [ ] Extract the recurring ranking logic locally from `ws5_retarget_geometry_repair.run`.
  Across the 87 poses score each face by twice its new folds plus its new smears
  relative to H9b. Stable descending sort, first 24 positive faces, then one vertex
  ring and group closure. Record selected IDs and scores. No shape-specific IDs.
- [ ] Use `movement_map(..., shared=True)` from `ws5_retarget_feasibility.py` for
  one XYZ coefficient vector shared across poses and slider checks. Restrict to
  existing support in both disk and trim. Block a whole coupled group if any member
  is locked or unsupported for that slider. Freeze X across the group if required
  by any member. Preserve seams, tubes, tucked regions, rigid parts, midline rules
  and Tier 3 isolation. Never change topology or slider definitions.
- [ ] Follow the constrained branch of `ws5_gorget_trim.run`. On the local valid
  incident faces use `GarmentEnergy.shape` against rest plus 0.20 times hinge
  bending. For each pose add preservation energy referenced to that pose's trim
  on clean adjacent faces (no fold, smear or crush and no spiking corner).
  Use stiffness 12 and the same bending ratio. Keep the coefficient and slider
  displacement penalties. Omit the tip edge shortening term. Map gradients back
  with the transpose of the shared basis.
- [ ] Project `PoseWitnesses` contact and edge constraints for all 87 poses into
  the same column order. Solve one bounded HiGHS LP using the gradient at zero
  and ±0.03 bounds as in trim. Evaluate one full step. Log actual energy before
  and after. Empty patch or zero motion cannot pass. Report solver errors, timeouts
  or invalid geometry as inconclusive. Never treat missing checks as success.

## 3. Decide from the exported bytes

- [ ] Use `fit.serialize` in a fresh run folder. Read back the OSD, verify the
  slider set matches trim and evaluate decoded fields. Check exact fixed fields,
  locks, frozen X and support against disk, unchanged rows outside the patch
  against trim, and coupled offsets per `ws5_retarget_preview.check_candidate`.
  Reject nonfinite data. Recompute actual nonlinear scores on every pose.
- [ ] Require zero contact and spikes as above, **unrounded peak ≤4u** with no
  accumulated tolerance, and all protections intact. Compare masks by
  (pose, defect type, vertex or face ID). Require zero candidate-only IDs versus
  trim, even if totals fall. Require fewer total H9b-relative fold, smear and
  crush occurrences than trim (7,952), with no category increasing. Check each
  slider against trim for new IDs or stretch regression using the audit's 1e-6
  slider tolerance. Keep individual sliders out of the 87-pose totals.
- [ ] Call `ws5_retarget_audit.audit` with trim as `clearance_control`.
  Report peak/RMS against H9b and supported pre-stress. Use approved refit
  anchors where applicable and identify the reference used. Standalone
  `--replacement` reconstructs captured pre-stress only. Keep
  `travel_policy.passed=None` pending paired calibration. Report the B screen
  separately from `reference_checks_pass`, which stays closed. No adoption.
- [ ] Write `screening.json` with status, hashes, counts, mask differences,
  worst pose/edge, slider regressions, drift, travel, solver result, runtime,
  peak RSS and rejection reasons. Keep console output short. Expose
  `candidate.osd` only on screen pass. Keep rejected evidence separately.
  Exit nonzero on blocked, inconclusive or rejected runs.

## 4. Test and hand back

- [ ] Synthetic tests must cover bad control stopping before solve, ranking ties,
  group locks/support, frozen X, signed weights above unity in magnitude, rigid
  rotation invariance, clean-neighbor penalty and deterministic repeatability.
  Test same-count ID swaps, unchanged totals, slider-only regression, triangle
  or poke despite clean vertices, decoded stretch 4.000001u, fixed-field drift,
  and a screen pass with travel pending. Include a serialization round trip.
- [ ] Run from the repository root and report actual results and any gaps.

```powershell
git status --short --branch
python -X utf8 tools/ws5_gorget_restoration.py --help
python -X utf8 -m unittest discover -s tests -p 'test_ws5_gorget_restoration.py'
python -X utf8 -m unittest discover -s tests
git diff --check
```

## 5. Owner only, after implementation

Archived commands for the completed run. The tool verifies replay parity and the
decoded trim control and writes `screening.json` in the fresh run folder.

```powershell
$root = '.dv_bench/runs'
$capture = "$root/ws5_probe_20261220_004511_939_p34188"
$trim = "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd"
$out = "$root/gorget_restoration_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
$candidate = "$out/candidate.osd"
& {
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $trim -ErrorAction Stop).Hash -ne 'da6736bea730052cf45012fab95056be21356fcf68eb5634130b21bfe2559eef') { throw 'Wrong trim' }
    python -X utf8 tools/ws5_gorget_restoration.py $capture $trim --verify-zaps --output $out
    if ($LASTEXITCODE -ne 0) { throw "Stop and inspect $out/screening.json" }
    if (-not (Test-Path -LiteralPath $candidate -PathType Leaf)) { throw 'No passing candidate OSD' }
    python -X utf8 tools/ws5_retarget_audit.py $capture $trim $candidate --replacement --seed-label clearance_control --output "$out/audit.json"
    if ($LASTEXITCODE -ne 0) { throw 'Audit failed' }
}
```

**Only after reviewing both reports and confirming the B gates**, in the same session:

```powershell
python -X utf8 tools/ws5_retarget_preview.py $capture $candidate --label gorget_restoration --verify-zaps
```

Verify all 27 native guards. Compare matched Winter and Plus views in Outfit Studio
against trim, H9b and P18j. Record collar clearance, panel proportions, rivets,
lower tip shape and flap rippling. Append cached findings to WS5 experiment history
and log milestone/native runs via `Report.append_experiment`. Update the handoff
only with observed evidence. On rejection stop for the owner's rewrite versus
H9b fallback decision. On success stop for owner review. Defer calibration,
Cloak-main, armor work and production changes.
