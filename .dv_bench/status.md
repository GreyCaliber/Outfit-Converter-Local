# DV Outfit Converter — Rolling Status
_Auto-generated: 2026-12-13 18:42:17 UTC_

## Config Flags
- `ENGINE_VERSION=1.0` | `PENETRATION_MARGIN=0.46` | `SINGLE_SLIDER_MARGIN=0.06` | `STRETCH_LIMIT_RATIO=1.8` | `ENABLE_COARSE_STRETCH_FIX=False` | `ENABLE_CLOSED_CHARM_FIX=True` | `DEBUG_SPIKE_DIAG=True`
- **Golden (`default`):** DIFF (eng=False, cfg=True) | recorded=2026-12-12T16:37:24Z | fp=9ac3b92e5dec eng=1.0(7934fc) cfg=682d96 in=ea12c2 judge=golden[l2](2aa42d)

## Baselines & Latest Bench Run
- **Baseline (`fast`) (`20261212_111856_201_p20924`):** 3/48 clean | Conf=2155 (maxD 4.18) | Poke=5863 | Spk=524 | Fld=0 | Crsh=442 | wEdg=26.2 | `fp=acd65159ea67 eng=1.0(7934fc) cfg=4b2789 in=c1150c judge=1.2[fast:active](b7e746)`
- **Baseline (`sweep`):** _(missing)_
- **Latest Run (`latest`) (`sweep_20261212_214958_812_p24760`):** 0/48 clean | Conf=3609 (maxD 6.36) | Poke=4659 | Spk=751 | Fld=2825 | Crsh=279 | wEdg=19.4 | `fp=bfe5bcaff704 eng=1.0(7934fc) cfg=575260 in=c1150c judge=1.3[sweep:0.1:active](d620b2)`

## WS3 Feasibility Ceiling (`ceiling_latest.json`)
- **Counts (Judge 1.4):** fixable=4 | mesh-limited=10 | needs-geometry=33 (runtime=742.3s, sweep=sweep_20261212_214958_812_p24760, `fp=ac728dbc1a25`)
- **Proposed `mesh-limited`:** `Imperial Light Armor (3BA) / Cloak-main` (wEdg=8.2), `Imperial Light Armor (3BA) / T1-nips` (wEdg=5.6), `Imperial Medium Armor (3BA) / Cloak-main` (wEdg=12.0), `Imperial Medium Armor (3BA) / Gorget` (wEdg=9.7), `Imperial Medium Armor (3BA) / T1-nips` (wEdg=5.6), `Wench dress 4 (CT77) / WenchChestTrans` (wEdg=9.3)

## Recent Experiments (`experiments.jsonl`, total=11)
| Timestamp | Task | ID | Verdict | Summary |
|---|---|---|---|---|
| 2026-12-13T04:44:34Z | WS3 | `ws3_ceiling_20261212_234434` | observed | `{"fixable": 2, "grouped_shapes": 48, "mesh_limited": 5, "needs_geometry": 41}` |
| 2026-12-13T15:08:42Z | WS3 | `ws3_ceiling_20261213_100842` | observed | `{"fixable": 4, "grouped_shapes": 48, "mesh_limited": 3, "needs_geometry": 41}` |
| 2026-12-13T16:26:19Z | WS3 | `ws3_ceiling_20261213_112619` | observed | `{"fixable": 2, "grouped_shapes": 48, "mesh_limited": 6, "needs_geometry": 40}` |
| 2026-12-13T16:56:50Z | WS4:h1_spike_gate | `ws4_h1_spike_gate_20261213_114325_397_p14216` | investigate | `{"better": 1, "conv_s": 560.71, "regressions": 34, "totals": {"spikes_b": 455}}` |
| 2026-12-13T17:19:09Z | WS4:h0_dup_passc | `ws4_h0_dup_passc_20261213_120645_878_p13440` | investigate | `{"better": 0, "conv_s": 498.27, "regressions": 35}` |
| 2026-12-13T17:44:58Z | WS4:base_7934fc | `ws4_base_7934fc_20261213_123233_695_p5716` | investigate | `{"better": 0, "conv_s": 499.88, "regressions": 35}` |
| 2026-12-13T18:04:32Z | WS4:h4_passc2 | `ws4_h4_passc2_20261213_125101_121_p10572` | investigate | `{"better": 5, "conv_s": 564.83, "regressions": 12}` |
| 2026-12-13T18:22:45Z | WS4:h3_step_clamp | `ws4_h3_step_clamp_20261213_131021_018_p5344` | investigate | `{"better": 1, "conv_s": 494.91, "regressions": 1}` |
| 2026-12-13T18:40:58Z | WS4:h5_collar_bocap | `ws4_h5_collar_bocap_20261213_132827_411_p28352` | investigate | `{"better": 1, "conv_s": 504.02, "regressions": 8}` |
| 2026-12-15T13:26:21Z | WS4:h9b_cord_z_guard | `ws4_h9b_cord_z_guard_20261215_132621_777_p13416` | keep | `{"better": 0, "conv_s": 489.4, "regressions": 0, "score_s": 235.0, "fp": "5f532ce1a946"}` |
| 2026-12-15T15:09:23Z | WS4:h10_single_tube_smooth | `ws4_h10_single_tube_smooth_20261215_150923_204_p10152` | reverted | `{"better": 4, "conv_s": 584.76, "regressions": 26, "score_s": 304.18}` |
| 2026-12-16T05:50:01Z | WS4:h12b_lps_retry | `ws4_h12b_lps_retry_20261216_055001_610_p32460` | reverted | `{"better": 0, "conv_s": 554.7, "regressions": 10, "score_s": 248.0}` |
| 2026-12-16T06:40:00Z | WS4:h12c_guarded_lps | `ws4_h12c_guarded_lps_20261216_064000` | reverted | `{"better": 0, "conv_s": 530.0, "regressions": 23}` |
| 2026-12-16T07:55:18Z | WS4:h11_outlier_inward_guard | `ws4_h11_outlier_inward_guard_20261216_075518_538_p30336` | investigate | `{"better": 3, "conv_s": 505.7, "regressions": 24, "score_s": 223.4, "totals": {"conf_b": 2103, "poke_b": 3197, "spikes_b": 419}}` |

## Active WS4 Diagnostics: Pass T Underside Coupling & Pre-Stress Spikes
- **Current Baseline:** `ws4_h9b_cord_z_guard` (`fp=5f532ce1a946`, zero regressions vs H8, cleanly fixes `Abs 3 Upper` `v239` `7.62u` tear).
- **H11 Revert & H11b Refinement Analysis:**
  - H11 set `sd_floor = min(sd_orig, max(base_signed, 0.0))`. This dropped canary totals (`Conf 2132->2103`, `Poke 3335->3197`, `Spikes 466->419`), but because `base_signed` is `0.8..3.5u` on loose plates, clamping at `base_signed` blocked outlier relaxation on 15+ shapes (`Reg: 24`).
  - H11b refines the floor to `skin_clear = min(base_signed, single_clearance)` for exterior vertices (and `base_signed` for tucked). This prevents coarse vertices from collapsing into skin while letting hovering armor plates relax spikes normally.
- **H12b/H12c Revert Analysis:**
  - Mutating shared sliders (`Breasts`, `BreastsNewSH`, `BreastGravity2`, `BigTorso`) inside one stress pose inevitably regressed other intermediate `t` steps and orthogonal poses (`WinterOnBustier`, `BustierXL@0.8`, `Wench dress`, `B2 back`). Reverted cleanly to H9b.
- **Pass T Underside Coupling Finding:**
  - `Pass T` hardcodes `0.03u` clearance on every single slider (`not full_edge_sampling`).
  - Because `disp_thresh = 0.10` fires even on minor displacements, 40–80 sliders constructively stack `1.0–2.5u` of artificial push onto inner walls (`T1-strap`: 43 hits, `S1L`: 49 hits, `B4`: 56 hits, `B2`: 79 hits).
  - Probes confirm `PT_OFF` or `NET_ONLY` cleans `S1L` (`3->0`), drops `B4` max depth `1.73 -> 0.55` and spikes `3 -> 0`, and slashes `B2` spikes `61 -> 34–43`, but uncovers latent pokes on sparse overhanging straps (`T1-strap` `poke 0 -> 11`) that previously relied on accidental 43-slider stacking.

## Next Goal & Rationale (WS4)
- **Immediate Next Goal (Target 1 - H11b):** Evaluate `h11b_skin_floor` canary run against `ws4_h9b_cord_z_guard`.
  - **Rationale:** Verifies whether bounding inward smoothing to `single_clearance` instead of `base_signed` preserves H11's global gains (`-138 Poke / -47 Spikes`) without freezing hovering plate outliers.
- **Subsequent Target (Target 2):** `Steel Pauldron / Breastplate (Bouncy)` Pass C `v437` (`+4.1u`) spike on `PlusOnBaphomet` and central cleavage canyon tie spike (`0_PreStress` has 151 spikes before calibration).
- **Pending Geometric Targets (Targets 3 & 4):** `Imperial Medium / Gorget` & `Blades / G1` collar tears (`z > z_max - 5.0` neck rim boundary), and `Imperial Light / Skirt` butt-cheek pokes (`112/150` back pokes on dense `1.73u` tris).

## Latest WS4 Trace (`ws4_trace_latest.txt`)
```text
[*] Loading Reference OSP: DevourmentSE - Female.osp
[+] Using Reference SliderSet: 'DevourmentSE - 3BAv2'
[âœ“] Ref '3BA' (22906 verts) | Sliders: 133 outfit / 178 eval

[+] Stress Pose 'BustierXL' <- (HXR) Wenchbody Bustier XL.xml ((Hxr) Wenchbody Bustier XL, big): 76 sliders (25 targets)
    (skip_negative_small excluded 1 from 'WinterOnBustier': BreastHeight)
[+] Stress Pose 'WinterOnBustier' <- inline + 0.7x (HXR) WBB ASTM WGXXL1.2.xml ((HXR) WBB ASTM WGXXL1.2) stacked: 100 sliders (35 targets)
[+] Stress Pose 'PlusOnBaphomet' <- Baphomet Body Plus.xml (Baphomet Body Plus, big) + 0.75x (HXR) WBB ASTM WGXXL PLUS XL.xml ((HXR) WBB ASTM WG PLUS XL) stacked: 125 sliders (58 targets)
[+] Stress Pose 'DevourmentBelly' <- inline: 109 sliders (3 targets)
[+] Stress Pose 'BVore' <- inline: 4 sliders (2 targets)
[+] Stress Pose 'BustierBase' <- (HXR) Wenchbody Bustier XL.xml ((Hxr) Wenchbody Bustier XL, big): 76 sliders (25 targets)
[+] Stress Pose 'WG12' <- (HXR) WBB ASTM WGXXL1.2.xml ((HXR) WBB ASTM WGXXL1.2, big): 82 sliders (35 targets)
[+] Stress Pose 'BaphometBase' <- Baphomet Body Plus.xml (Baphomet Body Plus, big): 66 sliders (26 targets)
[+] Stress Pose 'PlusXL' <- (HXR) WBB ASTM WGXXL PLUS XL.xml ((HXR) WBB ASTM WG PLUS XL, big): 110 sliders (42 targets)
=== 1. Breastplate & Imperial Light / Skirt (PlusOnBaphomet & 1.0x PlusXL) ===

Shape: Breastplate (verts=576, tris=944)
  [PlusOnBaphomet(0.75)] Conf=45 Tris=117 Poke=191 MaxD=3.11 wEdg=17.0 Fld=81 | rest_tris(>3u=381, >7u=0) posed_tris(>3u=798, >7u=405)
    Poke coords: front=32 back=159 | hit_cloth_tri rest_max_e: med=5.26 max=6.26 | posed_max_e: med=11.59 max=14.46
  [PlusOnBaphomet@1] Conf=29 Tris=109 Poke=234 MaxD=3.99 wEdg=21.0 Fld=93 | rest_tris(>3u=381, >7u=0) posed_tris(>3u=806, >7u=450)
    Poke coords: front=61 back=173 | hit_cloth_tri rest_max_e: med=4.81 max=6.26 | posed_max_e: med=11.07 max=17.86
  [PlusXLOnly@1] Conf=32 Tris=99 Poke=97 MaxD=3.51 wEdg=14.1 Fld=63 | rest_tris(>3u=381, >7u=0) posed_tris(>3u=758, >7u=338)
    Poke coords: front=57 back=40 | hit_cloth_tri rest_max_e: med=3.39 max=6.26 | posed_max_e: med=11.01 max=13.70

Shape: ImpLight_Skirt (verts=827, tris=1474)
  [PlusOnBaphomet(0.75)] Conf=20 Tris=150 Poke=150 MaxD=1.24 wEdg=17.6 Fld=30 | rest_tris(>3u=208, >7u=70) posed_tris(>3u=1067, >7u=151)
    Poke coords: front=38 back=112 | hit_cloth_tri rest_max_e: med=1.73 max=7.54 | posed_max_e: med=3.96 max=25.07
  [PlusOnBaphomet@1] Conf=17 Tris=125 Poke=167 MaxD=1.67 wEdg=20.9 Fld=32 | rest_tris(>3u=208, >7u=70) posed_tris(>3u=1217, >7u=173)
    Poke coords: front=32 back=135 | hit_cloth_tri rest_max_e: med=1.73 max=7.71 | posed_max_e: med=4.88 max=28.43
  [PlusXLOnly@1] Conf=0 Tris=5 Poke=11 MaxD=0.17 wEdg=12.6 Fld=21 | rest_tris(>3u=208, >7u=70) posed_tris(>3u=660, >7u=145)
    Poke coords: front=0 back=11 | hit_cloth_tri rest_max_e: med=7.38 max=7.54 | posed_max_e: med=20.00 max=20.84

=== 2. _limit_pose_spikes Gate Trace (Breastplate v535, Blades G1 v311, T1-strap v62) ===
  [Breastplate v535 @ WinterOnBustier(0.7)] bad_edges=2/6 inc_l0=[4.329999923706055, 3.180000066757202, 3.390000104904175, 0.4000000059604645, 1.2300000190734863, 4.329999923706055] inc_l1=[5.610000133514404, 11.510000228881836, 10.399999618530273, 2.1600000858306885, 2.0, 5.610000133514404] inc_lim=[12.989999771118164, 9.539999961853027, 10.170000076293945, 4.0, 4.0, 12.989999771118164]
    dev=3.97 (mesh worst=v520@7.46) | knot=False | sd_p=0.23 sd_nb=-0.36 (out=False, in=False, tan=False)
    elig_ssum=2.35 [('BreastsNewSH', 2.8, 1.71), ('MuscleAbs', 1.18, 0.64), ('BreastGravity2', 1.85, 0.19), ('Breasts', 3.36, 0.18)] | all_ssum=3.76 [('BreastsNewSH', 2.8, 1.71), ('BreastsSmall', -3.44, 0.72), ('BreastsSmall2', -3.18, 0.69), ('MuscleAbs', 1.18, 0.64), ('BreastGravity2', 1.85, 0.19)]
  [Breastplate v535 @ PlusOnBaphomet(0.75)] bad_edges=2/6 inc_l0=[4.329999923706055, 3.180000066757202, 3.390000104904175, 0.4000000059604645, 1.2300000190734863, 4.329999923706055] inc_l1=[6.670000076293945, 12.380000114440918, 11.229999542236328, 0.8100000023841858, 0.7900000214576721, 6.670000076293945] inc_lim=[12.989999771118164, 9.539999961853027, 10.170000076293945, 4.0, 4.0, 12.989999771118164]
    dev=3.03 (mesh worst=v23@6.37) | knot=False | sd_p=1.03 sd_nb=-1.39 (out=True, in=False, tan=False)
    elig_ssum=1.07 [('BreastsNewSH', 1.25, 0.76), ('BreastGravity2', 2.44, 0.31), ('Breasts', 2.36, 0.14), ('BreastUnderDepth', 0.75, 0.05)] | all_ssum=2.52 [('BreastsNewSH', 1.25, 0.76), ('SSBBW2 body', 0.26, 0.41), ('SSBBW3 body', 0.39, 0.41), ('BreastsSmall', -1.62, 0.35), ('BreastGravity2', 2.44, 0.31)]
  [Blades_G1 v311 @ WinterOnBustier(0.7)] bad_edges=2/4 inc_l0=[0.17000000178813934, 3.390000104904175, 3.509999990463257, 1.7200000286102295] inc_l1=[0.2199999988079071, 10.369999885559082, 10.569999694824219, 2.2699999809265137] inc_lim=[4.0, 10.180000305175781, 10.520000457763672, 5.150000095367432]
    dev=4.36 (mesh worst=v219@5.23) | knot=False | sd_p=1.31 sd_nb=2.48 (out=False, in=False, tan=True)
    elig_ssum=3.37 [('DoubleMelon', 2.51, 1.47), ('BreastsNewSH', 2.8, 1.05), ('Breasts', 3.36, 0.58), ('ChestDepth', 0.81, 0.27)] | all_ssum=4.28 [('DoubleMelon', 2.51, 1.47), ('BreastsNewSH', 2.8, 1.05), ('Breasts', 3.36, 0.58), ('BreastsSmall', -3.44, 0.51), ('BreastsSmall2', -3.18, 0.39)]
  [Blades_G1 v311 @ BustierXL@1] bad_edges=2/4 inc_l0=[0.17000000178813934, 3.390000104904175, 3.509999990463257, 1.7200000286102295] inc_l1=[0.30000001192092896, 12.5600004196167, 12.8100004196167, 2.390000104904175] inc_lim=[4.0, 10.180000305175781, 10.520000457763672, 5.150000095367432]
    dev=5.50 (mesh worst=v220@6.61) | knot=False | sd_p=1.19 sd_nb=2.43 (out=False, in=False, tan=True)
    elig_ssum=4.09 [('DoubleMelon', 3.01, 1.76), ('BreastsNewSH', 3.45, 1.29), ('Breasts', 4.14, 0.72), ('ChestDepth', 0.95, 0.32)] | all_ssum=5.70 [('DoubleMelon', 3.01, 1.76), ('BreastsNewSH', 3.45, 1.29), ('Breasts', 4.14, 0.72), ('BreastsSmall', -4.4, 0.65), ('BreastsSmall2', -4.16, 0.51)]
  [ImpLight_T1Strap v62 @ WinterOnBustier(0.7)] bad_edges=6/10 inc_l0=[7.429999828338623, 7.619999885559082, 1.059999942779541, 7.380000114440918, 0.44999998807907104, 7.639999866485596, 7.409999847412109, 1.059999942779541, 7.369999885559082, 0.44999998807907104] inc_l1=[28.3799991607666, 28.559999465942383, 3.5799999237060547, 28.09000015258789, 1.4199999570846558, 28.010000228881836, 28.270000457763672, 3.5799999237060547, 28.030000686645508, 1.4199999570846558] inc_lim=[22.299999237060547, 22.860000610351562, 4.0, 22.149999618530273, 4.0, 22.90999984741211, 22.239999771118164, 4.0, 22.100000381469727, 4.0]
    dev=2.67 (mesh worst=v69@13.07) | knot=False | sd_p=8.06 sd_nb=7.53 (out=True, in=False, tan=False)
    elig_ssum=3.01 [('BreastsNewSH', 2.8, 1.92), ('BreastGravity2', 1.85, 0.71), ('Breasts', 3.36, 0.38), ('BreastPerkiness', 1.26, 0.02)] | all_ssum=3.01 [('BreastsNewSH', 2.8, 1.92), ('BreastGravity2', 1.85, 0.71), ('Breasts', 3.36, 0.38), ('7B Upper', -0.28, 0.11), ('BreastPerkiness', 1.26, 0.02)]
  [ImpLight_T1Strap v62 @ BustierXL@1] bad_edges=8/10 inc_l0=[7.429999828338623, 7.619999885559082, 1.059999942779541, 7.380000114440918, 0.44999998807907104, 7.639999866485596, 7.409999847412109, 1.059999942779541, 7.369999885559082, 0.44999998807907104] inc_l1=[34.02000045776367, 34.119998931884766, 4.269999980926514, 33.63999938964844, 1.6699999570846558, 33.41999816894531, 33.86000061035156, 4.269999980926514, 33.560001373291016, 1.6699999570846558] inc_lim=[22.299999237060547, 22.860000610351562, 4.0, 22.149999618530273, 4.0, 22.90999984741211, 22.239999771118164, 4.0, 22.100000381469727, 4.0]
    dev=3.18 (mesh worst=v69@16.55) | knot=False | sd_p=9.55 sd_nb=8.81 (out=True, in=False, tan=False)
    elig_ssum=3.74 [('BreastsNewSH', 3.45, 2.37), ('BreastGravity2', 2.35, 0.91), ('Breasts', 4.14, 0.46), ('BreastPerkiness', 1.76, 0.03)] | all_ssum=3.74 [('BreastsNewSH', 3.45, 2.37), ('BreastGravity2', 2.35, 0.91), ('Breasts', 4.14, 0.46), ('7B Upper', -0.4, 0.16), ('BreastPerkiness', 1.76, 0.03)]

=== 3. Collar Z-cutoff & Breastplate tri 731 Arm-Zone Audit ===
  ImpMed_Gorget: z=[101.1, 114.5], z_cut=109.0 | verts_above=72/155, can_push_above=0, can_push_below=51
  Blades_G1: z=[97.7, 116.4], z_cut=109.0 | verts_above=318/697, can_push_above=0, can_push_below=344
  Breastplate tri 731 [WinterOnBustier(0.7)]: armor_zone=[0, 0, 0], rest_xyz=[ 9.7 -1.9 95.5], posed_xyz=[17.8 -4.7 93.8] | nearest_body_tz=[0, 0, 0, 0], tri_disp=[19.899999618530273, 19.899999618530273, 19.899999618530273, 19.899999618530273]
  Breastplate tri 731 [PlusOnBaphomet(0.75)]: armor_zone=[0, 0, 0], rest_xyz=[ 9.7 -1.9 95.5], posed_xyz=[22.3 -6.6 91.4] | nearest_body_tz=[2, 2, 2, 2], tri_disp=[3.4000000953674316, 3.299999952316284, 3.4000000953674316, 3.4000000953674316]

[stderr]
D:\Modlists\Tools\Outfit Converter\tools\ws4_trace.py:3: SyntaxWarning: invalid escape sequence '\w'
  Run: py -3 tools\ws4_trace.py
```
