# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-20 · **Branch:** `ws5/solver-v2-prototype` *(also called `solver` in prior notes)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Read next: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Full WS5 History](docs/WS5_EXPERIMENT_HISTORY.md) *(all P0–P21f details archived there)*.

## 1. TL;DR

**Gorget local geometry repair held clearance and stretch.** A 50% blend cut H9b-relative new folds from 2,852 to 2,313 and smear from 5,767 to 4,993. Decoded contact stayed at zero and peak stretch was 3.999931u. Geometry and travel still fail. See [the experiment](docs/WS5_RETARGETING_PLAN.md#repair-recurring-geometry-defects-on-the-generated-gorget-fit).

**The eight-update Gorget path now passes cached clearance and stretch without P18j.** A local Plus contact correction cleared the seven vertices and 41 triangles with 0.007u additional peak motion. The decoded fit is clear across 87 poses at 3.999902u peak stretch. Geometry and H9b travel still fail. See [the result and command](docs/WS5_RETARGETING_PLAN.md#local-plus-contact-correction-on-the-eight-update-gorget-fit).

**Extended recovery improved both fits.** The 12-update trial reached 4.025u and 167 body pokes on Gorget and 4.001u and 61 body pokes on Cloak-main. Stopping Gorget recovery after eight and running the same shape step yielded 3.9999u and zero body poke across 87 poses, with shallow confirmed penetration in one pose and geometry regressions. Both 3u peak references cannot hold simultaneously. See [the extended recovery tests](docs/WS5_RETARGETING_PLAN.md#extended-local-recovery-with-dense-endpoint-sampling).

**Local recovery steps improved both cached fits.** Gorget decoded at 4.341u and 267 body pokes. Cloak-main decoded at 4.110u and 1,017 body pokes. Both still fail clearance, stretch and H9b travel. See [results and commands](docs/WS5_RETARGETING_PLAN.md#local-step-sizes-under-the-stretch-limits).

**Stretch-constrained clearance recovery tested.** The decoded Gorget fit reduced peak stretch from 5.463u to 4.603u and body pokes from 1,819 to 620. Cloak-main finished at 5.378u and 2,829 body pokes after a tangency retry and shape step. Both still failed clearance, stretch and H9b travel. Keep H9b. See [the follow-up results](docs/WS5_RETARGETING_PLAN.md#preserve-stretch-limits-during-automatic-recovery).

**Automated clearance recovery tested without P18j.** Recovery reduced body pokes from 1,819 to 303 on Gorget and 3,188 to 576 on Cloak-main, but increased peak stretch to 7.557u and 9.244u. Both shape proposals traded clearance for stretch. Keep H9b. See [commands and cached results](docs/WS5_RETARGETING_PLAN.md#automated-clearance-first-cache-trial).

**Buffered Gorget preview reviewed.** The owner supplied Plus, Winter and Smaller 1 views of the same preview. Plus covers the H9b skin wedge and Winter shows a shorter panel. Switching to completed pre-stress still fails the 3u/0.75u budget in 66/87 poses. The peak at vertex 1803 is inherited from P18j. See [measurements and command](docs/WS5_RETARGETING_PLAN.md#buffered-gorget-preview-and-movement-references).

**The H9b travel audit rejects the buffered Gorget repair.** Its 4.730509u peak at `BustierXL@1` vertex 1249 exceeds the 3u limit. Travel failed on 22 poses. The original clearance and stretch result remains valid for those two metrics. Slider geometry regressed on six sliders versus P18j and nine versus H9b. Keep H9b. See [audit and reproduction](docs/WS5_RETARGETING_PLAN.md#h9b-and-p18j-reference-audit).

**The local Gorget shape repair preserved clearance and stretch.** The buffered decoded result had zero contact and spikes, 3.998820u peak stretch, and 446 new pose-level geometry occurrences versus 724 in the joint control, measured against P18j. Individual-slider defect occurrences grew from six to ten, so the geometry gate still failed. Keep H9b. See [results and command](docs/WS5_RETARGETING_PLAN.md#local-shape-repair-with-clearance-and-stretch-held).

**P18j-based Gorget passed the cached joint clearance and stretch check.** The decoded refinement had zero confirmed penetration, penetrating triangles and body poke across all 87 poses. Peak stretch was 3.999909u. The geometry gate failed on new fold, spike and individual-slider defects. Keep H9b. See [results and reproduction](docs/WS5_RETARGETING_PLAN.md#clearance-first-gorget-fit-from-p18j).

**The Gorget follow-up ruled out a clean local adjustment in the tested tangent model.** Shared and independent pose edits both needed 1.15328u initial contact slack inside the 0.25u per-axis box. The bound comes from one reverse-poke witness on `PlusOnBaphomet@1`, even with independent Cartesian motion. Independent edits recovered the stretch ceiling on the three tested poses while retaining 104 body pokes against H9b's 35. Keep H9b. See [the focused results](docs/WS5_RETARGETING_PLAN.md#focused-contact-and-stretch-feasibility).

**Retargeting Step 5 was a no-go on cached Gorget.** Five shared slider updates recovered part of the Step 1 fit's contact penalty. Decoded peak stretch was 4.0347u and body poke rose from 457 to 1,553 across 87 poses versus H9b. Contact witness regressions affected 72 poses. Keep H9b. See [results and command](docs/WS5_RETARGETING_PLAN.md#reproduce-the-bounded-gorget-screen).

**Retargeting Step 4 passed its energy checks.** Synthetic shape and bending terms responded to shear and a hinge bend, with negligible cost under rigid motion. Gorget's decoded stretch witness had 618 active contact samples at BustierXL 1.0. All 617 predicted-outward samples with stable nearest triangles improved in a small diagnostic step. Step 5 can reuse these energy terms with refreshed witnesses in shared slider coordinates. See [results and command](docs/WS5_RETARGETING_PLAN.md#4-check-the-deformation-energy-on-a-single-pose).

**Retargeting Step 3 rejected the tested transport and authored treatments.** All six cached pre-stress controls reproduced. RBF removed eight net spike occurrences and created 48 at new pose-vertex pairs. Authored reconstruction removed 1,002 net but added 17,096 body-poke occurrences. All treatments regressed five shapes. Keep H9b. See [Step 3 results and commands](docs/WS5_RETARGETING_PLAN.md#3-test-smooth-transport-and-authored-reconstruction-separately).

**Retargeting Steps 1 and 2.** Both Gorget disk-anchored arms are blocked at 4u. The earlier shared-slider arm passed stretch after OSD decoding across 27 guards, 20 midpoints and 40 quarter-points, with individual-slider smear regressions. The armor trace joined all 305 target edges. Captured authored inputs alone recreate 875 Blades and 861 Steel over-limit edge occurrences. See [the feasibility and source results](docs/WS5_RETARGETING_PLAN.md) before choosing the smooth-transport and authored-reconstruction controls.

**Rewrite planning.** The [retargeting plan](docs/WS5_RETARGETING_PLAN.md) proposes testing shared-slider stretch feasibility on Gorget first. The archived geometry audit found fixed over-limit edges in 22/27 Blades guards and 27/27 Steel guards. Trace these back to the pristine source before investing in another armor correction. See [movement limits](docs/WS5_EXPERIMENT_HISTORY.md#retargeting-movement-limits).

**Local stress redistribution rejected.** Six verified captures reduced retained stress additions from 1,004 to 886 spikes and 6,424 to 6,122 folds. Only Steel improved these counts, with 114 lost spike repairs and body poke regressions in 12 poses. Keep H9b. The read-only Outfit Studio triage JSON is under `.dv_bench/runs/ws5_fallback_triage_f77997/`. See [results and commands](docs/WS5_EXPERIMENT_HISTORY.md#six-shape-local-stress-redistribution-screen).

**Joint spike prototype rejected.** One connected five-target patch per armor cleared four targets at full strength. Blades introduced 99 spike occurrences and Steel introduced 32. Every decoded step through 1/64 introduced spikes and failed nonlinear sampled clearance. Close this joint least-squares direction with scalar backtracking. Keep H9b. See [joint results](docs/WS5_EXPERIMENT_HISTORY.md#joint-armor-spike-screen).

**Six-shape spike assessment.** The 3u bound excludes 642/4474 disk occurrences under the assessed locks. Independent shared-slider fits cleared 332/472 target vertices across all guards, covering 2435 occurrences. The 54.4% measures independent target coverage. New eligible slider rows gave no additional target coverage. See [conditions and counts](docs/WS5_EXPERIMENT_HISTORY.md#six-shape-spike-movement-assessment).

**BustierXL edge screen rejected.** Blades shortened all six targeted edges at 0.7 and 0.9 with zero sampled clearance failures and zero spikes removed. Steel had no common shortening under the clearance planes. Neither advanced to stress replay. See [the cached screen](docs/WS5_EXPERIMENT_HISTORY.md#bustierxl-connected-pre-stress-edge-screen).

**Current checkpoint.** The seedless Gorget fit passes cached clearance and stretch. Geometry regressions and travel block promotion. Cloak-main still has residual contact. The [current decision and next experiments](docs/WS5_RETARGETING_PLAN.md#current-decision-and-next-experiments) give the active controls and rejection criteria.

**End goal.** Demonstrate a constrained solver that lowers clipping and spikes across the pack while preserving the existing geometric protections. Advance a candidate through fresh native validation, Outfit Studio review and P20 cross-outfit and pack testing. The owner then decides whether to adopt globally, adopt by shape class with H9b fallback, or retain H9b. See [adoption gates](#8-adoption-gates-owner-decides).

- **P46 Gorget refit passed 87 cached pose comparisons and all individual slider checks.** P43 removed individual smear while preserving the quarter step but regressed at BustierXL 0.925. P44–P45 shortened and refit the pose target. P46 restored the small edit at vertex 130 to clear the remaining Plus stretch regressions. The final OSD removed one spike at BustierXL 0.775 and lowered the standard-panel peak from 9.80057 to 9.77464u. The absolute cap still fails in 21 poses. H9b remains selected. See [P46 results](docs/WS5_EXPERIMENT_HISTORY.md#p46-restore-the-baseline-at-the-regressed-plus-edge).

- **P42 refit the Gorget quarter step.** Keeping BreastPerkiness and DoubleMelon at H9b preserved the one spike removal and the 9.74294u peak, without stacked pose or clearance regressions. Individual smear transferred to six other sliders. Fixing all eight fails exact target feasibility on current edit support at five vertices. H9b remained selected. See [P42 results](docs/WS5_EXPERIMENT_HISTORY.md#p42-refit-the-gorget-quarter-step-without-the-two-smearing-sliders).

- **P41 backtracking found a small relative Gorget pass.** The 1/64 step lowered peak stretch from 9.80057u to 9.79697u. A quarter step improved spikes and stretch with clean stacked poses, but smeared BreastPerkiness and DoubleMelon individually. Cloak-main still gained a fold at BustierXL 0.95 even at 1/64. H9b remained selected. See [P41 results](docs/WS5_EXPERIMENT_HISTORY.md#p41-backtrack-the-plus-pinned-edits).

- **P40 isolated clearance from the remaining geometry regressions.** Pinning Plus during the P39 repair restored Cloak-main's full Plus body-poke count to H9b and eliminated raw vertex and dense sample regressions on both shapes. Cloak-main kept six spike removals and the 12.366 → 11.341u peak reduction. Fold and stretch regressions still reject it. Gorget kept new spikes and worse peak stretch. H9b remained selected. See [P40 results](docs/WS5_EXPERIMENT_HISTORY.md#p40-pin-plus-during-the-upstream-repair).

- **P39 smoothing containment rejected.** Matching the H9b smoothing increment outside the ring reduced the second Winter push's outside support from 45 to 15 vertices on Cloak-main and 22 to seven on Gorget. The original pose panel kept the same spike identities as P34 and retained clearance and geometry regressions. H9b remained selected. See [P39 results](docs/WS5_EXPERIMENT_HISTORY.md#p39-contain-the-changed-smoothing-increment).

- **P38 isolated smoothing as the first source of spread.** Within the second Winter push, smoothing carried the change beyond the ring to 16 Cloak-main and nine Gorget vertices. Contact restores reduced that to 14 and seven. Rigid and seam coupling contributed zero paired displacement above threshold in all three inter-iteration cycles. P38 matched P37 bytes and scores over 47 poses. See [P38 results](docs/WS5_EXPERIMENT_HISTORY.md#p38-separate-smoothing-contact-restores-and-coupling).

- **P37 located the first spread within the second Winter push.** The first contact update affected five vertices per garment, all inside the edited ring. After smoothing, restores and coupling the counts grew to 29 on Cloak-main and 20 on Gorget. Later contact updates changed magnitude while leaving the affected count unchanged. Candidate bytes and scores matched P36 across 47 cached poses. See [P37 results](docs/WS5_EXPERIMENT_HISTORY.md#p37-trace-contact-and-smoothing-within-the-second-winter-push).

- **P36 traced the spread to the second Winter push calculation.** Before slider assignment the push difference reached 60 Cloak-main and 35 Gorget vertices, with 45 and 22 outside the seeded ring. After redistribution the counts reached 62 and 38. Midline contributed zero paired movement at full BustierXL. Contact sampling and smoothing inside the push remain combined in this trace. P36 matched P35 bytes and scores over 47 poses. See [P36 results](docs/WS5_EXPERIMENT_HISTORY.md#p36-separate-winter-residual-computation-redistribution-and-midline).

- **P35 located the first spread of the P34 correction.** The first Winter redistribution changed six vertices on each shape at BustierXL 1.0. By the first bridge call the change reached 62 on Cloak-main and 38 on Gorget. The interval covers the second Winter residual, its redistribution and the midline step. The first spike limiter had no measurable effect on the spread. Later stage amplification differs by shape. P35 reproduced P34 bytes and all 47 scores. See [P35 trace](docs/WS5_EXPERIMENT_HISTORY.md#p35-trace-where-the-p34-correction-spreads).

- **P34 shared first Winter correction rejected.** Cloak-main spikes fell `35 → 27` with zero new spikes, but folds and stretched edges each rose by ten occurrences. Full Plus gained one body poke. Gorget spikes rose `37 → 42` and peak stretch rose to 10.628u. All six smaller serialized steps per shape also regressed geometry. Retain H9b. See [P34 results and commands](docs/WS5_EXPERIMENT_HISTORY.md#p34-share-the-first-winter-adjustment-with-adjacent-vertices).

- **P33 first Winter push rejected.** Halving the opening component at Cloak-main 925 reduced growth on edge 1451–925 from 12.366 to 10.019u. The new peak was 11.341u on 41–693. Spike occurrences fell 35 → 28, but three new ones appeared at 924 and Plus 0.6 gained a confirmed hit at 588. Gorget also shifted spikes to a neighbor. Later calibration amplified the local reduction on both garments. See [P33 trace and commands](docs/WS5_EXPERIMENT_HISTORY.md#p33-first-winter-residual-on-the-peak-edge).

- **P32 peak stretch** passed 27 relative guards and 20 midpoints twice on both garments. Gorget peak growth fell `9.8006 → 9.6758u`, Cloak-main `12.3656 → 12.3500u` in separate edits from H9b. Six Cloak-main guards cannot reach the 4u cap even with two free endpoints each moving the full 3u permitted from H9b. Gorget's corresponding bound depends on allowing eligible seam/tube groups to move together. See [P32 results and commands](docs/WS5_EXPERIMENT_HISTORY.md#p32-shorten-the-worst-edge-from-the-less-displaced-endpoint).

- **P29–P31 cached screening.** P29 isolated step sizes failed. P30 pinned Plus poses and yielded one relative pass each on Gorget and Cloak-main. Gorget regressed on two advisory midpoints. Combining Cloak-main edits at vertices 924 and 1542 in P31 brought spike occurrences `35 → 33` with clean relative comparisons over 27 guards and 20 advisory midpoints. Clipping counts held steady. The 4u stretch cap still failed on 25 guards, so H9b remains selected. See [P31 results and commands](docs/WS5_EXPERIMENT_HISTORY.md#p31-combined-cloak-main-candidate).

- **P18j proved clearance works:** Fresh native shadow validation on **Imperial Light Gorget** passed 27/27 poses with zero clipping/spikes, and the owner confirmed **PlusOn clipping is visually fixed**.
- **P19 confirmed `a_mat` routing drives stress distortion (4/4 shapes):** Replacing H9b’s per-vertex `a_mat` routing with `uniform_w` (`P19a`) cut `fold_tris` `-844`, `pen_tris` `-637`, and `stretch_edges` `-215` across all 4 shapes; `smooth_a8` (`P19b`) barely moved anything. `global_a_w` (`P19d`) improved peak `worst_edge_stretch` on Gorget (`-0.100`), Steel (`-1.338`), and Cloak (`-0.328`), and `uniform_w_global_pos` (`P19e`) cleared Cloak-main with zero clearance/spike regressions (`worst_edge -0.593`).
- **P19f–P19i completed — P19 closed as upstream attribution:** Local `P19h` (pinned Tier 3, `global_a_w`) eliminated all Tier 3 restores (`0` on 4/4 shapes) while keeping H9b due to per-pose regressions. **`P19i`** (`region_w` + pinned Tier 3) cut Blades `mid_cross` **`2,092 → 510`** (below pre-stress `640`!) and `tucked_worse` `1,337 → 376`, proving cross-region leakage causes both—but H9b’s hardcoded 3-group list emptied `BreastCenterBig` on Gorget and regressed Blades `pen_conf +690` and Steel `worst_edge +2.673`. All single-pass redistribution rules trade one failure mode for another; retain H9b and move on from P19.
- **Steel P17i follow-up:** The two 260-row rejections reproduced at `0.001087u`. Each had one fewer penetrating triangle and spike, with `pen_p99` up `0.0032–0.0035u`. The two saved body pieces share all vertex positions, with only 3 common active triangle triples. The sample gate still rejects the repair.
- **P18 pipeline verified:** Gorget matched the archived pose scores and OSD bytes at all eight fit stages, with 27/27 relative passes. Fourteen poses exceeded the `4.0u` absolute stretch cap, peaking at `6.230u` (full Winter). Blades, Steel and Cloak-main reproduced their earlier target-stage fallbacks.
- **P20 entry controls:** Queen Marika ClothInside and Imperial Medium Cloak-upper verified byte and score parity on all 27 guards and kept H9b after `0/8` targets passed on each. Queen Marika's standalone scoring lacks the outer-layer context used by Bench. Cloak-upper's remaining confirmed endpoint vertices are all Z-extremity locked, with zero movable two-ring support.
- **Nordic Carved S2:** Clean for penetration, poke and spikes on 26/27 H9b guards, including all stacked poses. The pipeline now reuses passing H9b targets exactly. Tier 3 BVore alone failed on two seam-coupled locked vertices (`0.045429u`), so shared fitting did not run.
- **H13 (`P21a`) + `ws5_tucked_audit.py` closed (3/3 shapes, 54/54 hits explained):** Relaxing `z_extremity` or `normal_alignment` alone left 100% of remaining hits locked by `tucked` (`Cloak-main` `12/12`, `Cloak-upper` `40/40`, `S2` `2/2`). Decomposition proved **`rest_vert=0`, `ref_vert=0`, `rest_tri_bleed=54/54`, `ref_tri_bleed=54/54`** — every remaining witness sits at `restV -0.0029..-0.0498u` (just shy of Judge's `-0.0500u` corner threshold; `S2` is `-0.0480u`, `Cloak-upper` `-0.0498u`) while an adjacent triangle interior dips `-0.074..-0.750u` inside the rest body. Permanent **solver-lock vs Judge-oracle contradiction** (not a `ref`-vs-`rest` mismatch).
- **P21b–P21d (`rest_tri_bleed` floor gate, Judge `1.4` frozen):** **`Cloak-upper` (`P21b-locked`) and `Nordic Carved S2` (`P21b-locked`) both passed `27/27` byte-identical to H9b** (`non_floor_v=0`, `non_floor_tri=0`, `0.0000u` stretch). **`Cloak-main` (`P21d-zext`, `ws5_cached_20261219_204759_168_p29728`, `42.026s`) hit `26/27`** (`float_repaired=7/7`, incl. `PlusOnBaphomet@1`, `WinterOnBustierExact@1`, `Tier3:DevourmentBelly`) with **`non_floor_v=0`, `non_floor_tri=0`, `body_poke 244→0`, `spike_verts 35→0`, `fold_tris 563→58`** (`pen_confirmed 365→38`, all `rest_tri_bleed`; `peak_worst_edge=7.3487u`, `over_4.0=16`). Only `Tier3:BVore` remains (`pen_p99 +0.00062u`).
- **Cloak-main `P21e-zext` shared-slider fit (`ws5_cached_20261219_210636_255_p33688`, `46.309s`):** First round-tripped `.osd` (`p21e_clearance.osd`, `sha=f7f2a6d824fc`, `fields=44`, `rank=5`, `bleed_lock=25`) passed `13/27` poses; cut all-pose `pen_confirmed 365→89` (`-276`, `rest_tri_bleed=38`, `non_floor_v=51`), `pen_tris 1163→335` (`-828`), `body_poke 244→42` (`-202`), **`spike_verts 35→0`**, **`fold_tris 563→144` (`-74.4%`)**. `WinterOnBustierExact@1` hit floor (`conf 4→2`, `poke 2→0`, `spk 4→0`, `fold 37→11`, `ws=6.35u`); `PlusOnBaphomet@1` dropped `conf 44→35`, `poke 51→26`, `fold 24→7` (`ws=5.92u`).
- **Cloak-main `P21f-zext` witness push (`ws5_cached_20261219_215059_442_p25684`, `106.601s`, `step_4`, `p21f_witness_4.osd`, `sha=ffa0cc907071`):** **`passed=16/27`**; **`PlusOnBaphomet@1` dropped `conf 44→1`, `poke 51→4`, `fold 24→7`, `ws=5.89u`** (`body_poke` only); `WinterOnBustierExact@1` held floor (`conf 4→2`, `poke 2→0`, `spk 4→0`, `fold 37→11`, `ws=6.35u`, `float_n 0→2` only). Across **all 26 unpinned poses**: **`non_floor_v=0`, `non_floor_tri=0`** (`2` `non_floor_v` hits are on pinned `BustierXL@0` `rms=0.000` H9b disk); `body_poke 244→4`, `spike_verts 35→0`, `fold_tris 563→144` (`-74.4%`), `stretch_over_4.0=19`. **Owner visual check (`Cloak-main_P21f_PREVIEW_SHADOW`):** **giant PlusOn arch eliminated** (`BodySlide_Dcoub50Qhb_301ce0ea.png`, tiny lower-petal specks matching `body_poke=4` + small upper-collar slit); Winter chest clean (`BodySlide_Tm5ZVDW2xD_6b28e29c.png`, inherited stretch + thin neck rim). Visual proof only (NOT production).

## 2. Shape Status

| Shape | Metrics / Native Status | Visual Status | Next Action |
| --- | --- | --- | --- |
| **Imperial Light Gorget** | **P18j passed 27/27** fresh native shadow (`0` conf, `0` pen tris, `0` poke, `0` spikes). Full Plus smear `75` vs H9b `92` and peak correction `2.9999u`. | **PlusOn clipping fixed** (H9b ref: `BodySlide_i7EfmYEeJJ_98f6b931.png` big center wedge). Winter stretch matches H9b 1:1 (`BodySlide_PoXrd8INkr_8040bb84.png`). | Positive clearance control. Winter vertical stretch confirmed inherited from H9b. |
| **Blades T4** | `P19h`: `folds -466`, Winter `+17` conf / `+0.358u` (`ws5_cached_20261219_031227_502_p23000`). `P19i` (`region_w`): **`mid_cross -1,582` (`2,092→510`)**, **`folds -657`**, `tucked_worse 376`, but `pen_conf +690` (`ws5_cached_20261219_131605_411_p22632`). | No P19 preview candidate. | Keep H9b fallback. P19 attribution closed. |
| **Steel Breastplate (Bouncy)** | P17i clears spike `536` but still fails its fixed-sample gate. `P19h`: `folds -589`, `pen_conf +31`, `poke +101`. `P19i` (`region_w`): `folds -322`, `spikes -267`, but `pen_conf +100`, `worst_edge +2.673` (`ws5_cached_20261219_131810_622_p12052`). | — | Keep H9b fallback. Avoid patching breast spikes into unrelated belly/pregnancy sliders. |
| **Imperial Light Cloak-main** | `P21f-zext` (`step_4`, `ws5_cached_20261219_215059_442_p25684`): `16/27` (`0` non-floor hits on 26 unpinned poses), PlusOn `conf 44→1` / `poke 51→4`, Winter `conf 4→2` (floor) / `poke 2→0` / `spk 4→0`, folds `563→144`, `stretch_over_4.0=19`. | **P21f preview confirmed:** PlusOn giant arch **fixed** (`BodySlide_Dcoub50Qhb_301ce0ea.png`, 4 tiny lower-petal specks + small collar slit; H9b ref `BodySlide_kQTrtbVHKH_b7107bdc.png`); Winter lobes clean (`BodySlide_Tm5ZVDW2xD_6b28e29c.png`, inherited stretch + neck rim; H9b ref `BodySlide_gihhOlcu0h_cb26db75.png`). | Visual proof only (not production). Next choice: clear last 4 `body_poke` specks (`P18i`-style `P21g-zext`) or pivot to cache-locked backlog / upstream stretch. |

## 3. Why P19 Comes Before More Downstream Tuning

| Shape | Evidence of stress-stage distortion |
| --- | --- |
| **Gorget** | P7a: Winter@1 worst edge grew `4.68u → 9.68u`; **76%** came from the first Winter & Plus calls. P18j screenshot confirms inherited vertical stretch. |
| **Cloak-main** | P7a: Winter@1 worst edge grew `6.56u → 12.16u`; **85%** came from the first Winter & Plus calls. |
| **Blades T4** | P11c: 1,783/1,986 first-BustierXL fold occurrences trace to the first redistribution pass. Control check confirms `mid_cross 640 → 2,092` and `pen_max` regressions during stress. |

## 4. Verified Replay Caches

All six reproduce H9b bytes and all 27 guard scores (pass `--verify-zaps` for caches captured before the Gorget zap selection change).

| Shape | Native Capture Run ID | Notes |
| --- | --- | --- |
| **Imperial Light Gorget** | `ws5_probe_20261218_051431_810_p6160` | Targets: `ws5_cached_20261218_163740_635_p22848/assembled_targets.npz` · P18j OSD: `ws5_cached_20261218_183248_375_p26004/smear_0.25.osd` |
| **Blades T4** | `ws5_probe_20261218_045409_016_p26192` | Use `--verify-zaps`. Re-verified in `ws5_cached_20261218_211735_410_p19692` (`54.6s`, `527 MB`). |
| **Steel Breastplate** | `ws5_probe_20261218_044147_721_p38608` | Use `--verify-zaps`. P17d: `ws5_cached_20261218_195707_529_p23608` · P17i: `ws5_cached_20261218_204335_722_p37436` |
| **Imperial Light Cloak-main** | `ws5_probe_20261218_050603_690_p21948` | Use `--verify-zaps`. `P21d`: `ws5_cached_20261219_204759_168_p29728` · `P21f`: `ws5_cached_20261219_215059_442_p25684` (`p21f_witness_4.osd`, visual proof only) |
| **Imperial Medium Cloak-upper** | `ws5_probe_20261219_035744_699_p27312` | Use `--verify-zaps`. `P21b-locked`: `ws5_cached_20261219_152805_509_p31468` (`27/27` H9b control, `0.0000u` stretch). |
| **Nordic Carved S2** | `ws5_probe_20261219_042704_533_p34156` | Use `--verify-zaps`. `P21b-locked`: `ws5_cached_20261219_152820_269_p27224` (`27/27` H9b control, `0.0000u` stretch). |

## 5. Working Rules & Owner Preferences

- **Output style:** Write full diagnostics to files (`probe.json`, `screening.json`, `conversion.log`). Console output should be a **compact table or short summary block**—no scrolling dumps.
- **Safety & gates:** Keep judge `1.4` independent (`Metrics.py`). Never merge, adopt into production, or re-record goldens without owner approval. Respect per-shape H9b fallback, raw stacked OBody + WinterWeight weights (including `> 1.0`), tucked/rim/midline/seam/tube locks, and Tier 3 isolation (`BVoreL/R`).
- **One hypothesis per run:** Run on fast replay caches first; require fresh native confirmation + **owner visual inspection in Outfit Studio** before claiming a shape passes.
- **Engines:** Production H9b on `main` is `ac79f3` (`fp=5f532ce1a946`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`). Prior WS5 shadow caches used `5bd0c127821a`; post-Foundation-Batch Windows `engine_hash` is **`f77997`** (CRLF checkout; `219/220` tests passed before fixing stale mock signature in `tests/test_ws5_stress_redistribution.py:207`).
- **Ledger note (`.dv_bench/experiments.jsonl`):** P18j native shadow `ws5_probe_20261218_185955_895_p22280` is logged under the `P11b` wrapper tag. See [WS5 experiment history](docs/WS5_EXPERIMENT_HISTORY.md) for cached screens and reproduction commands.

## 6. Quick Commands

```powershell
# Re-verify a cached shape (~30-55s, ~500 MB)
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_045409_016_p26192 --verify-zaps --trials control

# Run unit tests (quiet summary)
python -X utf8 -m unittest discover -s tests

# Copy Gorget P18j shadow to MO2 for Outfit Studio comparison
Copy-Item "D:\Modlists\Tools\Outfit Converter\.dv_bench\runs\ws5_probe_20261218_185955_895_p22280\Gorget_P18j_NATIVE_SHADOW" "D:\Modlists\JOJ\mods\[NoDelete] DV Gorget P18j Shadow" -Recurse -Force
```

## 7. Next queue

1. **Gorget stage trace complete.** Both control exports reproduced byte for byte. Recovery updates six and seven first introduced 1,880 of the final 2,852 H9b-relative fold occurrences. The update-nine fork reproduced a decoded contact regression. See the [stage attribution](docs/WS5_RETARGETING_PLAN.md#decoded-gorget-stage-attribution).
2. **Gorget update-seven preservation rejected.** It removed the four new spikes and cut new folds versus H9b, but measurable contact returned and geometry moved to new locations. See [the paired result](docs/WS5_RETARGETING_PLAN.md#preserve-clean-faces-during-recovery-update-seven).
3. **Cloak-main neck trace complete.** Vertices 1060 and 1518 already penetrate at conform input. P21f clears the tracked vertices on the unpinned guards and removes the tracked reverse-poke pairs. Prefer a source-level collar canary if further work is warranted. See [the matched trace](docs/WS5_RETARGETING_PLAN.md#trace-the-recurring-cloak-main-neck-witnesses).
4. **Cloak-main source refit with recovery tested.** The source correction retains zero body poke and reduces confirmed contact to 165 over 87 poses. The 4.001243u miss and geometry regressions reproduce the recovery control. Keep the source-refitted anchor for the next cached comparison. See [the combined result](docs/WS5_RETARGETING_PLAN.md#stretch-recovery-with-the-cloak-main-source-refit).
5. **Cloak-main stage trace complete.** Recovery first introduced 4,395 of 4,511 final new folds. Update eight contributes the most lasting fold introductions and the most surviving smear and crush additions. Use it for the next bounded geometry-preservation test. See [stage attribution](docs/WS5_RETARGETING_PLAN.md#attribute-the-cloak-main-recovery-defects).
6. **Cloak-main update-eight soft penalty rejected.** It reached 3.999902u but added 82 body pokes and more geometry defects. The source-refitted recovery control remains the cached benchmark. See [the paired result](docs/WS5_RETARGETING_PLAN.md#soft-geometry-preservation-at-cloak-main-update-eight).

### Closed experiments and prior decisions

1. **`P23` complete on six `f77997` captures.** The worst disk edge met the spike rule under at least one binding estimate in 4,140/4,402 Blades and Steel spike occurrences. The independent vertex trace found that stress introduced 935 disk-retained armor spikes and 69/72 collar spikes. Prioritize pre-stress binding and conform attribution for the armor spike burden. Use the stress-added spike and fold counts to scope any stress redesign. Keep P46 as a regression benchmark. See [P23 results](docs/WS5_EXPERIMENT_HISTORY.md#p23-read-only-binding-motion-discontinuity-audit-astra-1-priority).
   **Pre-stress follow-up.** The same worst edge crossed both the binding-estimate and pre-stress thresholds in 3,398/3,467 persistent armor spike occurrences. At conform input, authored plus fixed fields reproduced 2,476 occurrences and another 797 required both authored and generated fields. Inspect the captured authored slider contributions and prior P13–P17 trials before choosing a correction. See [persistent spike attribution](docs/WS5_EXPERIMENT_HISTORY.md#p23-follow-up-on-persistent-pre-stress-spikes).
2. **`P24` rejected and `P25` completed in cached screening.** The P24 relaxation cut Gorget spikes `37→28` and Cloak-main `35→6` with regressions. P25's material-sample constraints blocked all five tested Gorget directions and six of seven Cloak-main directions. A quarter step at Cloak-main vertex 1542 removed one spike occurrence (`35→34`) with no regression across 27 relative guards. Stretch remained over `4u` in 25 poses. S2 had no targets. H9b remained selected. The history records both trials and their reproduction commands.
3. **`P26` rejected in cached screening.** Per-coordinate attenuation found movement at all five eligible Gorget vertices. The full step cut spikes `37→28` and `35→17` on Gorget and Cloak-main, respectively. Both full and quarter steps regressed individual poses. The material samples and reverse body-poke checks found problems beyond the linearized face planes. H9b remained selected.
4. **`P27` found no additional passing repair.** Screened five Gorget and seven Cloak-main single-vertex candidates from the P26 quarter step. Only Cloak-main vertex 1542 passed the relative screen, reproducing the P25 decoded fields exactly. The isolated failures reproduced neighboring spikes, deeper contacts, or geometry regressions with a single edited vertex.
5. **`P28` rejected in cached screening.** One-ring relaxation around Gorget 1249 and Cloak-main 925 reduced spikes to `34/37` and `29/35` at the full step. Cloak-main removed its targeted Winter spike without new spikes, but local sample clearance and several pose scores regressed. Gorget moved a spike to neighboring vertex 1248 outside the editable patch. The quarter steps also failed. H9b remained selected.
6. **Closed milestones:** `P19a–P19i` (upstream `a_mat` attribution; H9b retained). `P21a–P21f` (`rest_tri_bleed` floor gate verified `27/27` on `Cloak-upper` & `S2`; `Cloak-main` PlusOn giant chest arch visually cleared in Outfit Studio — preview only). `P22a` (blind post-stress `max_edge_add=4.0` rejected 4/4; Steel `body_poke +17,001`). `P22b` & `P22c` (no-ops, `changed=0` on 4/4; bundled in Foundation batch on `f77997`).

## 8. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal or later first failure on `>= 90%` of shapes · `>= 30%` fewer shapes with confirmed pen or spikes across the sweep · runtime `<= 2×` · deterministic across two runs · report peak RSS (soft target `1.5 GB`/worker) · owner visual sign-off.

## 9. Code Map

| Area | Files |
| --- | --- |
| Production solver & judge | `Converter.py`, `MorphEngine.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py` |
| Replay cache & fast screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py`, `tools/ws5_slider_pipeline.py`, `tools/ws5_show_failures.py` |
| Binding, spike attribution and movement bounds | `tools/ws5_binding_audit.py`, `tools/ws5_native_distortion.py`, `tools/ws5_spike_bounds.py` |
| Retargeting feasibility, transport and shared solve | `tools/ws5_retarget_feasibility.py`, `tools/ws5_armor_edge_origins.py`, `tools/ws5_transport_screen.py`, `tools/ws5_retarget_energy.py`, `tools/ws5_retarget_shared.py`, `tools/ws5_retarget_contact_feasibility.py`, `tools/ws5_retarget_clearance_start.py`, `tools/ws5_retarget_geometry_repair.py`, `tools/ws5_retarget_audit.py` |
| H9b Outfit Studio triage | `tools/ws5_fallback_triage.py` |
| Connected armor screens | `tools/ws5_bustier_edge_screen.py`, `tools/ws5_joint_prestress.py`, `tools/ws5_joint_spike.py` |
| Spike and stretch experiments | `tools/ws5_spike_relax.py`, `tools/ws5_edge_relief.py`, `tools/ws5_edge_replay.py`, `tools/ws5_smear_refit.py`, `tools/ws5_stress_trace.py` |
| Native probe & shadow export | `tools/ws5_probe.py`, `tools/ws5_native_correction.py`, `tools/ws5_native_slider_shadow.py`, `tools/ws5_preview_shadow.py`, `tools/ws5_native_context.py` |
| WS5 geometry, floor & stretch prototypes | `SolverV2.py`, `tools/ws5_feasibility.py`, `tools/ws5_slider_fit.py`, `tools/ws5_rim_unlock.py`, `tools/ws5_tucked_audit.py`, `tools/ws5_floor_gate.py`, `tools/ws5_floor_fit.py`, `tools/ws5_stress_redistribution.py`, `tools/ws5_stretch_cap.py` |
| History & archived runs | [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md), `.dv_bench/experiments.jsonl` |
