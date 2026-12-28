# WS5 owner review · 12 cached comparisons and 4 native rechecks

Images 01–12 show **H9b, pre-ASC, C4b, L7 and L8** from left to right. The top row shows fit on the reference body. The lower row isolates garment geometry from an oblique angle. Cameras match across variants within each row. The counts and maximum penetration cover the entire garment in that pose, including areas outside the crop.

These are fresh renders from cached review geometry (`ws5_visual_20261226_194153_167560`). The owner's interactive camera positions were not recorded. See [owner selections and review notes](../../WS5_OWNER_REVIEW.md).

## Labeling future images

Use `NN-garment-pose-view.png`, for example `06-queen-marika-plus-070-comparison.png`. Use `070` for the 0.70 ramp point. Keep `fast` and `exact` explicit. For a single variant include its name before the view, such as `12-steel-breastplate-winter-exact-l7-side.png`. Put the garment, pose, variant and camera view on the image and in the Markdown description. State whether the source is cached, native or in-game. Keep the owner's observations separate from measured results.

### 01 · Imperial Light B1-crotch · BustierXL 0.80

![01 · Imperial Light B1-crotch · BustierXL 0.80. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](01-imperial-light-b1-crotch-bustierxl-080-comparison.png)

**Owner selection — No preference.** Pre, L7 and L8 look fine. Possible very minor spike or fold on C4b.

### 02 · Imperial Light B1-crotch · Winter exact

![02 · Imperial Light B1-crotch · Winter exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](02-imperial-light-b1-crotch-winter-exact-comparison.png)

**Owner selection — No preference.** Listed Pre, L7 and L8.

### 03 · Imperial Light B1-crotch · Plus exact

![03 · Imperial Light B1-crotch · Plus exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](03-imperial-light-b1-crotch-plus-exact-comparison.png)

**Owner selection — L7.** All clip. L7 looks cleanest.

### 04 · Queen Marika · BustierXL 0.70

![04 · Queen Marika · BustierXL 0.70. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](04-queen-marika-bustierxl-070-comparison.png)

**Owner selection — No preference.** No visible issue.

### 05 · Queen Marika · Winter exact

![05 · Queen Marika · Winter exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](05-queen-marika-winter-exact-comparison.png)

**Owner selection — Unreviewed.** No visible issue reported.

### 06 · Queen Marika · Plus 0.70

![06 · Queen Marika · Plus 0.70. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](06-queen-marika-plus-070-comparison.png)

**Owner selection — H9b.** Slight left-side spike on alternatives.

### 07 · Queen Marika · DevourmentBelly

![07 · Queen Marika · DevourmentBelly. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](07-queen-marika-devourmentbelly-comparison.png)

**Owner selection — No preference.** Severe clipping makes differences difficult to judge.

### 08 · Queen Marika · Fast BustierXL

![08 · Queen Marika · Fast BustierXL. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](08-queen-marika-bustierxl-fast-comparison.png)

**Owner selection — No preference.** No comment.

### 09 · Blades B1 · Winter exact

![09 · Blades B1 · Winter exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](09-blades-b1-winter-exact-comparison.png)

**Owner selection — No preference.** L7 looks cleanest. Other defects appear minor.

### 10 · Blades B1 · Plus exact

![10 · Blades B1 · Plus exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](10-blades-b1-plus-exact-comparison.png)

**Owner selection — No preference.** All alternatives look better than H9b.

### 11 · Blades B1 · Fast BustierXL

![11 · Blades B1 · Fast BustierXL. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](11-blades-b1-bustierxl-fast-comparison.png)

**Owner selection — No preference.** L7 and L8 look best. Sides twist inward on every version.

### 12 · Steel Breastplate · Winter exact

![12 · Steel Breastplate · Winter exact. Cached fit and oblique garment comparison of H9b, pre-ASC, C4b, L7 and L8.](12-steel-breastplate-winter-exact-comparison.png)

**Owner selection — No preference.** H9b looks best. Alternatives stand away from the chest, with gaps and sharp protrusions along the lower piece.

## Native geometry rechecks

Images 13–15 use the native arrays from `ws5_path_b_20261227_031906_598_p26420`. The four columns show H9b, pre-ASC, C4b and L7. The bottom row colors each face by the mean change in signed distance at its corners versus H9b. Orange indicates greater separation and blue indicates less. These orthographic views omit game materials, neighboring garments and physics. Owner assessment remains open.

### 13 · Steel breastplate · Winter exact

![Steel Winter exact, native front, side and gap comparison across H9b, pre-ASC, C4b and L7](13-steel-breastplate-winter-exact-native-comparison.png)

The upper gap and sharp lower side silhouette are already visible at pre-ASC. The 95th percentile signed-gap increase is 2.371u from H9b to pre-ASC and 0.024u from pre-ASC to L7.

### 14 · Queen Marika dress · Plus 0.70

![Queen Plus 0.70, native front, side and gap comparison across H9b, pre-ASC, C4b and L7](14-queen-marika-plus-070-native-comparison.png)

The projected labels mark vertices 131, 1630 and 1767. All three have the same positions and spike flags in pre-ASC, C4b and L7. Vertex 131 projects onto the viewer's left edge. A projected marker alone cannot identify the visible spike.

### 15 · Blades B1 · Winter exact

![Blades Winter exact, native front, oblique garment and gap comparison across H9b, pre-ASC, C4b and L7](15-blades-b1-winter-exact-native-comparison.png)

The garment-only oblique row exposes the side straps obscured by the reference body. The maximum inward X movement is 2.424u upstream and 0.734u from pre-ASC to L7. These values measure translation, not twist angles.

### 16 · Nordic Carved T3 · BustierXL 0.60

![Nordic Carved T3 at BustierXL 0.60, native front, side and signed gap across H9b, pre-ASC, C4b and L7](16-nordic-carved-t3-bustierxl-060-native-comparison.png)

Native run `ws5_path_b_20261227_063506_235_p32856`. The gap map shows separation across both lower panels already at pre-ASC. B3 measured a 0.645u mean increase over H9b on the most affected 5% of vertices. Owner assessment remains open.

## Imperial Light strap at matched DV weights

Each row shows the same installed DV preset and BodySlide preview weight with Fix Clipping off. The original’s full Winter strap clips into the body. Both converted straps extend across and beyond the fittings. At full Plus, the fittings remain visible from the front even where the strap cuts into their faces.

![Original, L7 and A16 at low and full Winter and Plus weights](imperial-strap-BodySlide-comparison.png)

The front views combine archived Original and L7 previews with fresh A16 screenshots. The close-ups isolate both fittings in the twelve new BodySlide builds. Orange marks the strap and blue marks the fitting. Each view is scaled to the fitting. [Winter close-ups](imperial-strap-Winter.png) · [Plus close-ups](imperial-strap-Plus.png) · [Unscaled corner lengths](../../WS5_EXPERIMENT_HISTORY.md#imperial-light-native-endpoint-comparison)
