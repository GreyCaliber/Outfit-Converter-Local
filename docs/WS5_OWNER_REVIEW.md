# WS5 owner review and Path B proposal

**Decision requested:** Should L7 advance to an opt-in 49-shape evaluation? Keep H9b in production, C4b as the experimental control, L5 frozen and L8 as the clearance comparison. No implementation or promotion has been approved by this review.

## Owner observations

[View all 12 labeled comparisons](images/ws5-owner-review/README.md) or select a stage number below. Each image pairs a body view with an isolated garment view, rendered from the cached meshes. The original review did not record the owner's camera angles.

The owner compared H9b, pre-ASC, C4b, L7 and L8 on matched cached geometry. The table preserves the selections separately from the comments. Nine selections were “No preference”, one was L7, one was H9b and one remained unreviewed. A neutral selection does not imply that every variant passed.

| Stage | Garment | Pose | Selection | Owner comment, summarized |
|---:|---|---|---|---|
| [01](images/ws5-owner-review/01-imperial-light-b1-crotch-bustierxl-080-comparison.png) | Imperial Light B1-crotch | BustierXL 0.80 | No preference | Pre, L7 and L8 look fine. Possible very minor spike or fold on C4b. |
| [02](images/ws5-owner-review/02-imperial-light-b1-crotch-winter-exact-comparison.png) | Imperial Light B1-crotch | Winter exact | No preference | Listed Pre, L7 and L8. |
| [03](images/ws5-owner-review/03-imperial-light-b1-crotch-plus-exact-comparison.png) | Imperial Light B1-crotch | Plus exact | L7 | All clip. L7 looks cleanest. |
| [04](images/ws5-owner-review/04-queen-marika-bustierxl-070-comparison.png) | Queen Marika | BustierXL 0.70 | No preference | No visible issue. |
| [05](images/ws5-owner-review/05-queen-marika-winter-exact-comparison.png) | Queen Marika | Winter exact | Unreviewed | No visible issue reported. |
| [06](images/ws5-owner-review/06-queen-marika-plus-070-comparison.png) | Queen Marika | Plus 0.70 | H9b | Slight left-side spike on alternatives. |
| [07](images/ws5-owner-review/07-queen-marika-devourmentbelly-comparison.png) | Queen Marika | DevourmentBelly | No preference | Severe clipping makes differences difficult to judge. |
| [08](images/ws5-owner-review/08-queen-marika-bustierxl-fast-comparison.png) | Queen Marika | Fast BustierXL | No preference | No comment. |
| [09](images/ws5-owner-review/09-blades-b1-winter-exact-comparison.png) | Blades B1 | Winter exact | No preference | L7 looks cleanest. Other defects appear minor. |
| [10](images/ws5-owner-review/10-blades-b1-plus-exact-comparison.png) | Blades B1 | Plus exact | No preference | All alternatives look better than H9b. |
| [11](images/ws5-owner-review/11-blades-b1-bustierxl-fast-comparison.png) | Blades B1 | Fast BustierXL | No preference | L7 and L8 look best. Sides twist inward on every version. |
| [12](images/ws5-owner-review/12-steel-breastplate-winter-exact-comparison.png) | Steel Breastplate | Winter exact | No preference | H9b looks best. Alternatives stand away from the chest, with gaps and sharp protrusions along the lower piece. |

## Evidence for the decision

The [cached panel](WS5_EXPERIMENT_HISTORY.md#cached-qp-generalization-2026-12-26) includes archived Blades B1 and 12 additional trials. Counts below sum five shapes across 27 guards, relative to C4b. Negative counts mean fewer occurrences. Nordic S2 was unchanged. Every active trial received a **Mixed** Fast verdict with a regression flag.

| Candidate | Confirmed | Body poke | Fold | Crush | Stretched edges | Smear | Float | Spikes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L5 | −456 | +117 | −139 | −227 | +24 | −538 | +5 | +4 |
| L7 | −610 | +148 | −324 | −239 | −1 | −501 | +3 | +5 |
| L8 | −667 | +36 | −265 | −224 | +17 | −506 | +5 | +10 |

**Why test L7 first?** L7 reduced folds and crush most, preserved edge counts and looked cleanest to the owner on Imperial Plus and Blades Winter. L8 had 57 fewer confirmed occurrences and 112 fewer pokes than L7. Keep it available if L7's poke deficit proves visibly costly. The owner did not select a universal winner.

**Cross-pose conflicts.** L7 missed 501 C4b BustierXL poke repairs on Imperial and 263 on Queen. For 275 and 226 respectively, C4b's realized Plus geometry introduced or deepened a confirmed corner, or introduced a poke at the same body vertex versus pre-ASC. Including predicted distance-tie violations raises Imperial to 320. These overlaps do not prove that every alternative repair is infeasible. Only 61/575 and 53/282 corresponding triangle hits had all three corners clear. Preserve exact pre-ASC and running-state safety checks.

**Steel is the fit warning.** At Winter, H9b → pre-ASC → L7 measured 151 → 63 → 63 pokes and 142 → 63 → 59 folds. The owner preferred H9b's closer fit. Maximum garment vertex displacement was 11.40u between H9b and pre-ASC and 0.29u between pre-ASC and L7. This points upstream, but whole-shape maxima cannot identify the cause of the local gap. Inspect the lower chestplate and clearance before Stage 5.

**Queen needs a separate visual check.** The +12 spike difference vs C4b comprised 27 missed fixes offset by 15 C4b-only spikes. L7 and L8 had identical spike sets. The owner's Plus 0.70 left-side observation has not been localized to a particular edge. Edge 3372 was identified at DevourmentBelly, a different pose.

### Fast maximum penetration in game units

Judge 1.4 includes vertex, midpoint, centroid and adaptive samples. V, E and F identify a vertex, edge midpoint and adaptive face sample respectively. Fast BustierXL uses the base of the Winter ramp.

| Pose | Pre-ASC | C4b | L7 | L8 |
|---|---|---|---|---|
| Blades BustierXL | 1.24592 F4031 | 0.90323 E5125 | 1.22359 F4031 | 1.22751 F4031 |
| Steel Winter | 3.80923 F731 | 3.25923 F284 | 3.80923 F731 | 3.80923 F731 |
| Imperial Winter | 1.30917 F1052 | 0.88267 V499 | 1.19980 V499 | 1.29201 F1052 |
| Queen BustierXL | 1.17874 F2746 | 0.92184 V1744 | 1.17874 F2746 | 1.17874 F2746 |

Neither candidate exceeded pre-ASC's maximum in these four cases. Both left Steel and Queen's winning samples unmoved. C4b repaired more of the original depth. The Fast regressions against C4b remain valid.

## Proposed next step, pending approval

1. **Path B** would add non-identity transform support to the [cached runner](../tools/ws5_qp_panel.py) and integrate L7 as an opt-in Stage 5 replacement. Preserve L7's 0.50u target, float32 ±0.15 slider cap, two rounds, guard schedule, immutable fields and exact serialized parity. Preserve per-shape fallback and report every activation.
2. Owner runs the 49-shape native benchmark and sweep against H9b and C4b with Judge 1.4 frozen. Require peak RSS below 1.5 GB, zero fallbacks, zero solver failures and zero new confirmed clips vs pre-ASC. Report per-shape regressions and recheck Steel fit, Queen Plus and Blades twisting. Passing these checks alone does not authorize promotion.
3. Defer Path C (Stages 1–4 fixed-field visibility) and Path E1 (per-body-family OSD profiles) until the 49-shape results. E1 could separate Plus from BustierXL but cannot resolve conflicts within the BustierXL ramp. Keep B1 clearance tuning closed and smear work separate.

## Local evidence

Reviewed against branch snapshot `e4bd0c4`. The owner supplied `WS5-owner-review.json`. Local run IDs under `.dv_bench/runs/` are `ws5_panel_summary_20261226_173652`, `ws5_poke_20261226_190227_704707` and `ws5_visual_20261226_194153_167560`. The review used cached diagnostic meshes without in-game materials, physics or neighboring garments. No 49-shape native L7 result exists yet.
