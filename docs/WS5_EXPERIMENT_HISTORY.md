# WS5 experiment history

Archived from the execution plan on 2026-12-16, when P9b was implemented but had yet to run. Subsequent findings follow the original entries. See [AGENT_HANDOFF.md](../AGENT_HANDOFF.md) for the current checkpoint.

- **P0/P1 result (2026-12-16, `ws5_probe_20261216_133802_303_p732`, engine `5bd0c1`):** Anchoring after H9b improved every pose. At 24 steps confirmed rows 37,306 → 24,738, spikes 1,985 → 2,057, folds 2,473 → 2,929, new hits 8,267. At 192 steps confirmed rows 18,780, spikes 2,266, folds 3,684, new hits 9,631. Longer solve worsens geometry; neither candidate passes. Rank of selected 22×15 weight matrix is 4; enforce original slider-space bounds/invariants before any reduced-rank implementation. Runtime 283.19s (projection 10.808s); peak process working set 1,260,920,832 bytes. These are sample/pose aggregates, not Compare v2 adoption metrics.
- **P2 row-filter result (2026-12-16, `ws5_probe_20261216_135404_661_p20996`):** 57,995 of 488,954 training rows excluded; 24,547 tucked rows retained. Shape-only independent judge (all 22 poses): H9b / unfiltered / filtered confirmed vertices 480/307/313, triangles 2,435/1,784/1,759, body poke 2,992/2,173/2,095, spikes 1,985/2,057/2,040, folds 2,473/2,929/2,850. Raw confirmed sample rows 37,306/24,738/29,673; new hits 0/8,267/7,980. New tucked deficits 211 vs 229. Mixed, not accepted. Filtering retained as diagnostic comparator for next isolated trial, not adopted. Runtime 289.92s; peak working set 1,267,449,856 bytes.
- **P2 midline result (2026-12-16, `ws5_probe_20261216_142639_401_p2948`):** Shape-only judge H9b / filtered X-freeze / filtered inequality: confirmed verts 480/313/312, tris 2,435/1,759/1,753, body poke 2,992/2,095/2,094, spikes 1,985/2,040/2,038, folds 2,473/2,850/2,848, mid-cross 113/113/77. Independent protected region audit: zero new or worsened crossings in selected sliders and all 22 poses; max additional chest DX 0.0845u. Raw confirmed rows 29,635 vs 29,673, new hits 7,955 vs 7,980. Tucked regressions unchanged. Useful conservative midline model for next shadow experiment, not production adoption. Runtime 297.43s, peak 1,271,644,160 bytes.
- **P3 relinearization result (2026-12-16, `ws5_probe_20261216_145453_925_p24008`):** Judge H9b / first 24 / fixed 48 / refreshed full / refreshed half: confirmed vertices 480/312/259/207/259; triangles 2,435/1,753/1,567/1,469/1,599; poke 2,992/2,094/1,618/1,664/1,816; spike 1,985/2,038/2,112/2,125/2,071; folds 2,473/2,848/2,993/2,859/2,854. Refreshed full improves clearance in all poses vs H9b but introduces 9,197 raw confirmed hits vs 7,955 first 24. All extensions rejected by diagnostic rollback; return first 24 for subsequent experiment, no adoption. Runtime 349.8s, peak 1,277,657,088 bytes.
- **P4 regularization result (2026-12-16, `ws5_probe_20261216_151504_481_p592`):** Shape-only judge H9b / unregularized / lambda 0.25 / 1 / 4 / half unregularized: confirmed vertices 480/312/332/375/437/385; triangles 2,435/1,753/1,956/2,105/2,282/2,066; poke 2,992/2,094/2,553/2,775/2,999/2,790; spikes 1,985/2,038/1,992/1,990/1,988/2,009; folds 2,473/2,848/2,528/2,527/2,490/2,592. Correction edge energies 0.17072/0.01746/0.00678/0.00180/0.04268, excluding H9b. Lambda 0.25 cuts excess folds from 375 to 55 and confirms 31% fewer vertices vs H9b, better clearance/folds than simple half-step; raw new hits 6,952, tucked worsened 6,368, still fails. Stronger regularization suppresses clipping improvement. Runtime 382.18s, peak 1,270,247,424 bytes. No adoption.
- **P4b convergence result (2026-12-16, `ws5_probe_20261216_153850_911_p4388`):** Lambda .25 fixed 24/96/192/refreshed 192: confirmed vertices 332/300/279/237, tris 1,956/1,733/1,618/1,524, poke 2,553/2,096/1,758/1,665, spikes 1,992/2,012/2,021/2,039, folds 2,528/2,580/2,575/2,636, crush 141/156/164/185. H9b 480/2,435/2,992/1,985/2,473/140. Refreshed 192 reduces confirmed vertices 51% but remains above H9b distortion and has 10,082 new raw hits / 216 new tucked deficits / 7,295 tucked-worsened rows; no adoption. Runtime 402.72s, peak 1,278,480,384 bytes. Stop tuning convergence alone.
- **P4c hard edges result (2026-12-16, `ws5_probe_20261216_155315_309_p33980`):** H9b / lambda .25 96-step / edge .25 / edge .5: confirmed vertices 480/300/441/398, tris 2,435/1,733/2,259/2,083, poke 2,992/2,096/2,939/2,827, spikes 1,985/2,012/1,992/2,001, folds 2,473/2,580/2,467/2,468, crush 140/156/136/142. Both hard edge bounds verified, but final global contraction factors .309/.558 suppress clearance. New tucked deficits 70/148, tucked-worsened rows 8,538/8,620 respectively. Mixed: no adoption. Runtime 360.44s, peak 1,270,206,464 bytes.
- **P4c replication, 2026-12-16.** Run `ws5_probe_20261216_160449_611_p24496` reproduced all previous P4c per-pose data exactly. It contains no hard-tucked candidates. At BustierXL@1, the 0.5 edge limit raises confirmed vertices from 21 to 31 even as its across-pose total falls from 480 to 398. The global contraction kept 55.8% of the proposed correction (30.9% at 0.25).
- **P4d paired feasibility test.** Use `--tucked-local-comparison` to run the original frozen-tucked controls plus a local alternative. Freeze positive support of every sampled tucked point across all poses and group partners. Compare the same 96-step regularized, 0.5 edge-limited correction before final scaling, using global contraction or repeated local endpoint scaling. One multiplier per group covers all sliders, preserving the midline bounds. Recheck every edge after each sweep, record any remaining global cleanup and audit returned fields. Tucked samples retain existing H9b deficits. Evaluate independent judge regressions pose by pose, especially both endpoints, and report retained movement. If clearance remains limited, investigate local repair by connected regions with smooth boundaries and independent whole-shape validation. H9b remains production output. The full pack, Tier 3, runtime and visual acceptance remain pending.
- **P4d result (2026-12-16, `ws5_probe_20261216_161642_207_p7100`):** H9b / regularized 96 / tucked frozen / frozen global edge .5 / frozen local edge .5: confirmed vertices 480/300/325/413/430, triangles 2,435/1,733/1,790/2,145/2,144, poke 2,992/2,096/2,216/2,867/2,980, spikes 1,985/2,012/1,995/1,979/1,995, folds 2,473/2,580/2,518/2,457/2,518, crush 140/156/141/131/121. Exactly preserved all 24,547 tucked sample positions and distances by immobilizing 71 additional vertices. Local finishing retained a .99977 global cleanup factor vs .51272 global-only yet had worse clearance and fold/spike totals than global-only; all candidates rejected. Tucked-only confirmed verts at Bustier@1 21→13 and Plus@1 28→19. Runtime 370.95s, peak 1,269,264,384 bytes. Stop whole-mesh penalty/edge-vector tuning.
- **P5a regional hard-LP experiment (shadow only):** A single bounded connected residual repair patch (largest severity seed from eligible confirmed rows, endpoint-weighted; residual-neighbor core, two rings, one half-cap collar; transitive seam/tube groups) anchored on H9b. Retain P4d exact tucked freeze for this first comparison. Solve a sparse linear program in the exact pose-span basis with bounded clearance gains, hard tangent clearance floors, one-sided midline (every selected slider and sweep pose), conservative component boxes implying the original per-slider vector caps, posed trust box, Laplacian component limits, linearized edge-length and signed-area guards. All 22 poses included and surfaces retained for exact nonlinear recheck. Only provably redundant far-clear rows omitted from constraints; target at most 32 deepest confirmed core rows per pose. Independent whole-shape Metrics, all raw sampled rows (unmoved points unchanged), selected individual-slider distortion and midline audits; full then half step, reject on any measured judge regression, newly confirmed raw row, tucked change or slider geometry regression. Individual-slider clearance, visual review, other shapes and Tier 3 are still pending. This is a conservative first local feasibility test, not the full ADMM/outer-relinearized design; failure is not proof of mesh limitation. If patch progress is limited, inspect the hard constraint active set/locked support and consider two-sided tucked allowances with true R7 validation, refreshed tangent models or alternative local patches without relaxing existing acceptance gates. Run `python tools\ws5_probe.py --expect-engine 5bd0c1 --expect-anchor post_stress_h9b --regional-hard-lp`.
- **P5a result (2026-12-16, `ws5_probe_20261216_164026_922_p35672`):** Seed group 534, 44 vertices/36 groups, rank 4, 432 reduced correction variables, 48,469 inequalities, 929,720 nonzeros; optimal in 16.82s, max linear violation 2.33e-8 and zero cap violation. H9b / full / half: confirmed verts 480/476/478, pen tris 2,435/2,431/2,435, poke 2,992/2,986/2,984, spike 1,985/1,984/1,984, folds 2,473/2,491/2,480, crush 140/140/140. New confirmed raw rows 55/24; zero new tucked deficits, zero tucked worsening, zero individual-slider geometry or midline regressions. Neither endpoint improved in confirmed verts; Plus@1 new 22 raw hits (full). No candidate passed; rollback H9b. Runtime 282.75s, peak 1,502,982,144 bytes. Feasible linear problem but tiny measured gains and new folds; not a nonlinear infeasibility certificate.
- **P5b fold-guard experiment:** Keep same seed selection, hard clearance model, caps, frozen R7 supports and rank-4 basis. Add tangent constraints on unit face normal vs rest, shared-edge dihedral dot (smooth rest edges or already near rest-normal flip), and the .75 local deviation trigger when a pre-existing hazardous angle was not yet counted as a fold. Existing bad angles retain no-worse bounds, clean angles preserve a small cushion where possible. This is more conservative than Metrics and does not guarantee exact non-regression. Report per-category active constraints and LP marginal diagnostics (non-unique and different units), new/resolved fold masks, and newly confirmed raw rows split by whether they were already suspect or not. Compare to P5a with identical full/half nonlinear rollback. If folds improve but raw collisions remain, consider nonlinear clearance witness refresh; if useful gain vanishes, investigate alternate residual patches/constraints rather than further arbitrary threshold tuning. Run `python tools\ws5_probe.py --expect-engine 5bd0c1 --expect-anchor post_stress_h9b --regional-fold-guard`.
- **P5b result (2026-12-16, `ws5_probe_20261216_165347_316_p37456`):** Same seed 534; optimal in 21.62s, 52,961 inequalities, 1,071,692 nonzeros, max linear violation 1.56e-8, zero cap violation. Linear weighted progress .20539→.02156 (10.5% retained; weighted gain cap 68.94674). Max additional delta .2151→.0595u. H9b / full / half: confirmed verts 480/480/480, pen tris 2,435/2,435/2,435, poke 2,992/2,993/2,990, spikes 1,985/1,985/1,985, folds 2,473/2,473/2,473, crush 140/140/140. Zero new/resolved folds and zero tucked/midline or individual geometry regressions; 5/3 new raw confirmed ALL formerly suspect, 51 worsened eligible deficits each. Half passes per-pose judge non-regression but fails strict raw new-confirmed check; no adoption. Active nonzero duals: clearance floor 101, edge length 84, rest-normal 33, dihedral 36; cap and pose trust 0. Multipliers nonunique and different units, not direct relative cost. Runtime 288.81s, peak 1,543,741,440 bytes. Fold guard valuable, deepest patch has almost no usable movement.
- **P5c alternative patch search (shadow):** Test up to three deterministic alternatives to the deepest-sample seed, ranked by unlocked, eligible confirmed actual-vertex occurrences (shallow depth favored, endpoints extra weight). Prefer geographically distinct seed groups, permit collar overlap only when needed, reject >.75 patch Jaccard overlap; same core/two-ring/half-cap collar and transitive groups. Paired target change: normalized fractional progress for shallow actual vertex samples (80% per-pose weight) and shallow face/edge samples (20%), rather than reward deepest raw rows. All P5b hard constraints unchanged. Independently solve each from H9b, same full/half exact recheck across all 22 poses with cached surfaces. Report seed selection, LP status and binding constraints, endpoint totals and full per-pose regressions. If more than one candidate passes, select best endpoint then sweep clearance; do not combine patches or write candidates without new verification. A joint seed/objective strategy test, not an isolation of either factor. Run `python tools\ws5_probe.py --expect-engine 5bd0c1 --expect-anchor post_stress_h9b --regional-repair-search`. If none improves usefully, stop tuning LP patches and consider nonlinear witness refresh or diagnosing whether exact frozen support/linear no-worse floors are too conservative, with no gate relaxation.
- **P5c result (2026-12-16, `ws5_probe_20261216_170912_185_p37640`):** Seeds 30/208/318 were disjoint from the original deepest patch and each other. 30/318 reached the 45s LP time limit (not an infeasibility result). Seed 208 solved in 17.10s (46 vertices, normalized progress .7185 of weighted cap 20.5937, max additional delta .1185u). H9b / full / half: confirmed verts 480/480/480, pen tris 2,435/2,433/2,435, poke 2,992/2,990/2,991, spikes 1,985/1,985/1,985, folds 2,473/2,469/2,469, crush 140/139/140, smear 2,835/2,842/2,836. 10/5 new raw confirmed all previously suspect; exact tucked/midline protection, no individual geometry regression; both rejected. Total 376.57s, peak 1,623,781,376 bytes. No evidence of meaningful Breastplate improvement; stop tuning this shape alone.
- **P5d cross-outfit diagnostic (owner requested broadening):** Reuse P5c LP, vertex-focused objective, guards and nonlinear rollback on other configured OSPs; include original deepest seed among at most three independent trials because a new shape may have only one repair region. No engine changes. Manual `--probe-osp` unique configured path substring, `--probe-shape` and optional exact `--probe-sliderset`; reject ambiguity, ignore helper shapes. `--ws3-fixable` can choose a configured fixable record from the tracked/local ceiling JSON (label diagnostic only). Explicit row budget can be raised while retaining the same 1.5u grid; actual RAM/runtimes reported. First compare Imperial Light Armor / Skirt (`Bikini Rep-Imp Light(3BA).osp`, WS3 needs-geometry) and Imperial Medium Armor / Cloak-upper (`Bikini Rep-Imp Med Armor(3BA).osp`, WS3 fixable, 241 vertex-pose pushes, max .353u); the latter gives a less extreme test. Other WS3 fixable records: Nord Plate S1 straps, Nordic Carved S2, QueenMarika_Dress_Neck (tracked `.dv_bench/ceiling_latest.json`). No claims about H9b residuals until measured. If target is already clean, retain H9b, treat as a control. Keep Breastplate P5a–c unchanged for repeatability. No production integration until all acceptance gates pass.
- **P5d (2026-12-16).** Skirt run ws5_probe_20261216_173503_367_p34740 took 192.31s, 1.459 GB peak. H9b 132 confirmed vertex occurrences, 1,077 triangles, 1,513 poke. Seeds 76/632/359 all timed out at 45s (106120/72393/68240 inequalities). No geometry verdict possible. Cloak-upper run ws5_probe_20261216_173632_448_p16568 took 27.89s, 1.043 GB peak. H9b 177 confirmed vertex occurrences, 310 triangles, 4 poke. No eligible region. Of 192 vertices only 20 movable before tucked support freeze, 13 afterward. Retain H9b for both.
- **P6a.** Run the same two OSP/shape selections with --adaptive-guards. Keep full 22-pose objective and stored matrices. Initially include 0/.5/.7/1 angular, edge, area and Laplacian guards per base and near-active clearance floors on those poses (slack <= .25). Keep all slider, trust, midline and gain constraints. HiGHS IPM, <=8 rounds sharing 45 seconds per patch, add every omitted row violated by >1e-7. Require full matrix and measured validation before selection. Record per-pose eligible vertex access before and after tucked freeze. This is a joint algorithm and working-set experiment. No protections released, no production writes.
- **P6a result (2026-12-16):** Skirt all three LPs solved with full matrix residual below 4e-13; initial rows 45,336/34,281/32,443, final 45,467/34,681/32,914; 36.43/20.11/23.09s. Total 185.07s, peak 1.257 GB. Seed 76 full reduced poke 1,513→1,156, confirmed verts 132→120, tris 1,077→987, folds 443→440, spikes unchanged 157, crush 119→125. It introduced 121 raw confirmed rows previously nonsuspect and worsened Plus endpoint confirmed. Seed 632 half reduced confirmed 132→123 and tris 1,077→1,037, with no individual geometry regression but rejected for intermediate confirmed, endpoint poke, and newly confirmed raw rows (64, all previously suspect). All candidates rejected; no production change. Cloak 26.05s, peak 1.044 GB; all 177 eligible confirmed actual-vertex occurrences fixed before tucked support freeze, zero movable hits; endpoint directly marked cannot_push. No protection release or nonlinear infeasibility claim.
- **P6b (shadow):** Isolate adding a reverse body-poke objective to P6a. Recover judge 1.4 interior body-to-cloth witnesses (same active triangles, nearest centers, alignment, interior, distance, epsilon, overhang and rest-poke exclusions); assert unique body count exactly matches Metrics on every baseline pose. At most 32 body vertices per patch/pose (deepest eligible witness per body vertex, shallowest of these first); bounded fractional gain weighted .5 relative to existing forward objective, endpoints still doubled. Full forward/geometry guards, both candidate scales and all true rejection gates remain unchanged. This is a tangent objective, not a nonlinear collision guarantee. Independently audit exact engine cannot_push predicate reasons (overlapping normal alignment, rest signed depth, distance, z extremity and extremity clamp); assert predicate parity; never lift caps. Run same Skirt and Cloak probes with `--reverse-witnesses` in place of `--adaptive-guards`. If Skirt gains remain rejected, prioritize a different WS3-fixable shape and investigate quadratic regularization / nonlinear witness refresh without weakening production gates.
- **Visual inspection and logging (owner request):** Optional `--preview` creates paired H9b/trial OBJ files and materials for t=.7 and 1 on both bases, in the unique probe run folder. Select accepted shadow trial first, otherwise best measured endpoint/sweep clearance trial, explicitly labeled REJECTED. No candidate means baseline only. Meshes are diagnostic posed geometry, not NIF/OSD assets, and omit unrelated outfit shapes. No production engine edits or gate changes. Console defaults to high-level progress; full conversion diagnostics go to conversion.log (use --verbose to print). probe_summary.json is the routine upload; probe.json preserves full detailed report; experiments.jsonl receives only aggregate results and report pointer for future runs.
- **Native MO2/BodySlide preview (owner prefers Outfit Studio):** `--bodyslide-preview` keeps an isolated H9b BodySlide workspace and a separately copied diagnostic candidate, if available. Uses same candidate ranking as OBJ preview. Explicit target only; no changes to Converter/MorphEngine and no automatic registration or build. Resolve exact unique SliderSet, editable non-inverted slider Data target and OSD block; refuse shared/missing blocks and any baseline sparse delta mismatch. Use original inverse transform, existing serialization and round-trip validation of every modified OSD; publish only completed candidate copy. Copies share the original project names and paths; enable only one in MO2 at a time with adequate priority, inspect without building live output. Rejected candidates labeled REJECTED; no candidate means baseline only. Report export refusals independently of the solver experiment.
- **Owner visual feedback (2026-12-16):** Imperial Light Skirt preview indistinguishable from H9b; minor skirt clipping acceptable, floating ring straps severe (slight intentional skin indentation desired), central gorget clipping/downward drag severe. Only Skirt changed in that preview; other defects inherited from H9b. Imperial Medium Gorget run ws5_probe_20261216_191936_561_p35896: 29.90s, H9b confirmed 0, pen tris 3, poke 0, folds 117, spikes 10, no eligible vertex seeds and no candidate. 98 vertices covered by rim mask. The visual target/project and exact preset must be verified before changing gate or rim behavior. 
- **P6c visual mismatch audit:** Opt-in read-only `--visual-audit` on a unique OSP/shape or quoted `--probe-shape "*"` for every non-helper garment shape. Score exact resolved WinterOnBustier, PlusOnBaphomet configured stack and standalone PlusXLOnly@1 (not equivalent to the two-base 22-pose sweep). Cache body surfaces, compare unchanged judge with diagnostic overhang-disabled and rest-oracle-disabled counts, split raw confirmed vertices by rest eligibility and cross-region overhang, report signed depth and upper/lower Z displacement. Never use diagnostic unfiltered scores as adoption gates; rest exclusions may be legitimate. No solver, engine or judge changes. Run first on Imperial Light (all shapes from visual test), then Imperial Medium Gorget if needed.
- **P6c result:** Imperial Light nine shapes, 52.18s, 1.001 GB. Gorget (2,054 vertices): WinterOnBustier 0 judged vertices/tris/poke, 36 raw confirmed all rest-excluded (max raw depth 3.207u); PlusOnBaphomet 0/0/0, 38 raw all rest-excluded (3.284u); PlusXLOnly@1 52/119/12, 97 raw (45 rest-excluded, max depth 3.428u). Overhang ablation no effect. Upper/lower median Z shifts near zero, local downward extrema -3.5 to -4.81u, so not whole collar displacement. Strap (91 vertices): WinterOnBustier 33 spike vertices, 11 folds; PlusXLOnly 1,062 body poke and 13 spikes. Skirt on PlusXLOnly 0 judged vertices/4 tris/6 poke, 23 raw all overhang-excluded; owner judged minor clipping acceptable. No global gate relaxation.
- **P6d exact visual-pose guards:** `--visual-pose-guards` implies P6b reverse witnesses + adaptive guards. Retain original 22 sweep poses, append resolved configured WinterOnBustier and PlusOnBaphomet (exact weights) and standalone PlusXLOnly@1. All three new poses receive endpoint weight and initial anchor status (25 total, 11 initial anchors); full matrix, caps, locks, true shape rollback and individual slider checks unchanged. Run on Imperial Light Gorget first; test whether actual PlusXL residual is accessible and repairable. No attempt yet to release rest-tucked or rim locks. If no movable seed, audit rest-penetration worsening at the same material points, distinguish intentional lining from deep newly worsened collision, then consider a local neck-anchored fit treatment independent of global judge relaxation.
- **P6d result (2026-12-16):** Imperial Light Gorget, 25 poses, 443609 samples, 167.2s, 1.222 GB. 150/155 eligible confirmed vertex-pose occurrences movable; five fixed by z extremity, none newly fixed by tuck. Three seeds 1000/1316/1058 solved full-matrix in 8.14/10.81/9.75s; all attained the selected weighted gain caps, max corrections .099/.093/.086u. All six scales introduced zero new confirmed raw rows, zero tucked worsening and zero individual slider geometry regressions. Best native preview seed1316 full H9b→trial across 25 poses: confirmed 155→109, tris 406→315, poke 44→30, spikes 34→35, folds 282→280, crush unchanged 55, smear 2230→2190. PlusXLOnly@1 52→37 confirmed, 119→91 tris, 12→7 poke, zero spike/fold increases. Rejected on BustierXL@.8 spike and smear at PlusOnBaphomet@.7/exact. Seed1000 full rejected solely on smear at seven poses (sweep folds 282→247), seed1058 full rejected solely on spike at BustierXL@.9. No production adoption. Native preview succeeded; request owner visual assessment.
- **P6e spike-trigger guards:** `--spike-guards` implies P6d, preserving 25-pose schedule, seeds, cap, reverse gains and all acceptance criteria. Add tangent upper edge length guards for judge corner-spike branch (2.5u and 6x rest length floor .25), plus local displacement-deviation guard at 2.5u for affected vertices that could reach it under existing .15/component Laplacian correction bound. Preserve no-worse upper limits when already hazardous; use .01 cushion only if available. These first-order rows are conservative and not exact nonlinear guarantees; full matrix and full independent judge remain mandatory. Hypothesis: eliminate sole spike rejection in seed1058 without losing useful clearance. Smear gate unchanged; if only smear remains, investigate separate principal-strain guard or smoothness objective. Reuse exact Imperial Light Gorget test, compare P6d.
- **Visual correction and P6f diagnostic.** Owner identified the initial close-up spike and folded central seam as Cloak. The later Gorget pictures show clipping on PlusOnBaphomet and elongated panels on WinterOnBustier. P6e results pending. Read-only --panel-audit compares the two configured stacks with their 1.0x sweep endpoints, for any named shapes. Report pre-stress and H9b raw vertex hits, extra penetration beyond rest, downward displacement drivers and edge growth in a 4.5u half-width reference-space band. This band may include back-facing geometry and misses off-center issues. Use worst IDs and rest coordinates to check location before proposing a repair. Does not change gates or write test mods.
- **P6f measured:** Cloak-main Winter@1 center raw hits 149→1, worst edge growth 6.743→12.163u; Plus@1 53→34, worst growth 5.821→8.762u. Gorget Winter@1 153→37 and 5.344→9.680u; Plus@1 116→81 and 4.855→7.152u. Cloak-upper little added growth. The stress stage trades clearance for severe localized stretching; not simply a missing outward push.
- **P6g edge contraction:** optional `--edge-repair` uses P6d guard schedule and all hard floors, but ranks accessible edge endpoints by stress-added length (over .25u) rather than collision residual. Up to three nonoverlapping seed locations; top 16 core edges per pose receive contraction gains capped by the stress excess and existing 20% edge-length limit. No collision-gain objective in this experiment; nonlinear per-pose judge, raw new hits, tucked, midline and individual geometry checks remain. Shadow acceptance requires measured target growth reduction and no worst-growth increase at any pose, rather than requiring additional clearance. Report endpoint edge statistics and rank previews by edge reduction. Test Cloak-main first; no production changes. P6e remains independent.
- **P6g result (Cloak-main):** all 3 LPs solved, 205.77s whole probe, 1.23 GB peak. Seed925 full shortened worst Winter edge 12.163→11.368u and same Plus edge 8.762→7.784u, but crush/smear and one mid-cross rejected. Seed694 half reduced confirmed 381→368, body poke 191→182, folds 518→477, spikes 28→26, with no judge regression at any of 25 poses, no new raw confirmed/tucked hits, no individual slider geometry regression; 54 existing eligible sample deficits did worsen slightly (magnitude not measured). It reduced target edge growth by 189.40 summed u but did not affect the global worst edge; P6g rejected and preview incorrectly preferred regressing seed694 full. Seed46 rejected. Do not promote based on aggregate counts.
- **P6h regional selection/backtracking:** optional `--edge-backtrack` implies P6g with unchanged LP. A regional correction may demonstrate positive measured net stress-edge contraction plus either global worst-target improvement or an independent strict judge improvement; still require no worst-growth increase on any pose, no new raw/tucked hits, no individual-slider geometry regressions, and no regression in every judge measure at all 25 poses. Try a quarter step only after full and half fail. Prefer accepted trials, then no-judge-regression diagnostics, then endpoint worst-growth reduction and aggregate edge gain. No relaxation of collision or distortion safety gates. Shadow only; prioritize visual confirmation on Cloak-main, then run on Gorget and independent outfits.
- **P6h Cloak-main outcome:** 194.8s, 1.23 GB peak, seed694 half shadow-accepted, identical metrics to P6g. Quarter steps for seeds925/46 still rejected. Exact configured Winter pose confirmed 7→7, body poke 3→3, folds 36→31, worst stretch 9.898→9.898; exact configured Plus confirmed 12→12, poke 8→8, folds 25→21, worst stretch 7.244→7.244. Owner comparison in BodySlide confirms no meaningful visible improvement: central clipping and elongated folded shape remain. **Visual gate not passed; no production adoption.** Proceed with unchanged P6h on Gorget as a distinct cross-shape test. If similarly visually ineffective, investigate localized deep/connected defect and upstream stress contribution rather than optimizing more aggregate edge gains.
- **P6h Gorget outcome:** 169.12s, 1.24 GB, seed1249 half shadow-accepted. Confirmed 155→136, poke 44→34, folds 282→224, spikes 34→31; configured Winter and Plus confirmed/poke unchanged (zero), worst edge growth 7.887→7.887 and 5.885→5.788 respectively. Owner observed no significant visual difference. Visual gate failed on both Cloak-main and Gorget. Suspend downstream local residue tuning, retaining prototype as diagnostic/fallback.
- **P7a upstream stress trace:** read-only `--stress-trace` on Cloak-main and Gorget. Probe temporarily wraps actual Converter stress-round and pose stretch calls without modifying production engine or its fingerprint, records stacked positions after every real calibration and changed limiter call, including post-limiter recalibration. Verifies exact pre/post trace endpoints against normal observer, compares the final worst midline edge at each stage and evolving worst edge; raw center hits and added depth provide clearance context. Compact report lists three largest expansion/contraction steps per configured and full-endpoint pose, detailed trace stays in probe.json. No asset previews or adoption. Use largest causative stress stages to design a controlled upstream experiment; distinguish the clearance/strain tradeoff from limiter/recalibration interaction.
- **P7a result:** 36.48s, 0.95 GB peak, both shapes found, 22 snapshots each. On the fixed worst Winter@1 edge, Cloak-main 6.5613→12.1627u growth (first Winter and Plus calibration calls add 2.854 and 1.9206u, 85% of net increase); Gorget 4.6805→9.6804u (+2.459 and +1.3204u, 76%). Initial BustierXL calibration resolves 79 Cloak-main center raw hits while changing the tracked edge by −.0022u. Plus@1 Gorget first Winter/Plus add 1.3645/1.5357u, later pose limiter contracts by 1.3439u. Evidence identifies the two shared-stack training calls as major sources; does not resolve internal push-vector vs redistribution causation.
- **P7b full-endpoint stress training:** optional `--stress-full-weight` shadow-only test of the extrapolation hypothesis. Capture actual pre-stress binding during serial conversion. Replay exact H9b from pre-stress fields using independent engine and binding, reject if any slider differs bitwise. Re-run same stress order, passes, targets, thresholds, pose limiter and recalibration, substituting only full sweep weight dictionaries for WinterOnBustier and PlusOnBaphomet; separate engine cache prevents reusing wrong body surface. Compare whole shape on all 25 original guard poses (including old configured weights); report actual center raw hits/depth/max edge growth, full judge regressions, raw vertex transitions and individual slider geometry. Dense-sample/tucked-support and individual slider clearance protections not established; native preview is diagnostic-only and marked REJECTED even if judge improves. No changes to production engine or installed assets, no new sliders. First test Cloak-main, then Gorget if useful. If full-weight training fails, isolate within-call correction redistribution and investigate joint upstream deformation from pre-stress geometry.
- **P7b harness fix:** initial Cloak-main run stopped at replay construction because the serial observer receives Converter's _LazyEngine, not MorphConformEngine. Instantiate Converter.MorphConformEngine explicitly using the bound reference/margins, keep parity check unchanged, and exercise lazy proxy in synthetic test. Record observer exception type/message/traceback in probe_summary.json to avoid needing a separate conversion-log upload for this failure class. No quality findings from failed run.
- **P7b Cloak-main result:** exact replay parity, 57.84s, 1.00 GB peak, 24 changed sliders. Full Plus endpoint confirmed 39→10, poke 27→9, central raw hits 34→5, max depth .4953→.0737; worst stretch 8.762→9.314u. Full Winter endpoint worst stretch 12.163→10.717u, central raw hits 1→0. Aggregate confirmed 381→344, poke 191→148, spikes 28→16, folds 518→463, smear 2855→3044 and stretch edges 2430→2560. Plus low/intermediate weight clearance regresses, 40 new raw vertex occurrences, 50 worsened tucked vertex occurrences, 5 individual slider geometry regressions, BVore sliders changed by legacy recalibration. Rejected for production; endpoint clearance improvement motivates native visual comparison and P7c.
- **P7c joint base-preserving projection:** `--stress-base-preserving` reuses the P7b exact replay and its two full endpoint displacement differences as desired corrections, with zero displacement targets at both t=0 bases. Least norm solve in the existing ≤15 permitted slider fields, report singular values and refuse rank<4. Average seam/tube groups, freeze engine locks plus every positive support of rest-tucked pre-stress sample points across 25 guard poses. Apply one scalar attenuation per group across all sliders/components to obey original vector caps and pose/slider one-sided midline intervals without breaking base cancellation. Report actual recast base drift and residual endpoint fit; no new sliders, exclude Tier3 (including BVore). Full shape judge and raw vertex audit, individual geometry, diagnostic preview only; dense exterior and individual clearance checks still pending. Hypothesis: retain useful upper-end improvements with less low-weight regression. If substantial improvements are lost to caps/protections or interpolation, stop refining the residual proxy and test an upstream joint spatial correction with explicit multi-pose objectives.
- **P7c Cloak-main result and owner visual verdict:** exact replay parity, 66.91s and ~998 MB peak, 15 permitted existing sliders. Base drift ~1.2–1.5e-6u; residual desired endpoint displacement error ~54–55%, no worsened tucked vertex occurrences vs P7b's 50. Confirmed 381→341, poke 191→150, spikes 28→15, folds 518→465, crush 376→338; smear 2855→2883, stretch edges 2430→2489, nine new raw vertex occurrences. Full Plus central raw hits 34→22. Owner compared native rejected and baseline previews and saw no meaningful difference; central clipping and pointed fold remain. P7c not adopted. Stop tuning count-based residual corrections for this defect.
- **P8a geometric visibility audit (read-only):** `--surface-visibility-audit` reconstructs exact H9b (parity required), P7b and P7c from the pre-stress capture plus replay of first normal calibration. Rasterize actual triangles on a shared 0.2u orthographic front (+Y) grid at both configured stacks and full endpoints. Measure area of source-front cloth hidden behind actual body surface (0.06u depth threshold), largest edge-connected hidden region, peak occlusion depth, and baseline-covered area newly hidden or lost; report full front and center |x|<=4.5 separately. This targets visible coherent holes rather than vertex/triangle count proxies. No judge, engine, config, asset or adoption changes. Geometry-only view omits perspective, texture, material culling and other outfit pieces; it is diagnostic, not a replacement for owner visual judgment. If the hole exists pre-stress, investigate upstream binding/transport; if stressed stages create it, investigate the responsible calibration and develop a joint spatial objective targeting the continuous visible defect rather than another residual tweak.
- **P8a result (Cloak-main):** 49.09s, 999 MB peak, replay parity. H9b center projected hidden area is 0 at both configured stacks; full Winter 0.12u² and full Plus 15.08u² (largest patch 7.60u²). Full Plus P7b 0.04u², P7c 8.24u². Pre-stress full Plus 33.56u² and full Winter 50.00u². Numbers do not explain owner's persistent visibly large opening, so neither projected occlusion nor count improvements alone establish visually acceptable repair. Do not adopt P7b/c.
- **P8b native geometry/coverage audit:** `--native-visibility-audit` reconstructs H9b/P7b/P7c but inspects the actual converted OSP/NIF/OSD before temporary cleanup. Resolve exact target, reread native serialized target and body-part fields, compare observed and serialized H9b pose error, apply Bench zap choices and compare actual vs reference body depth in the center. Render shared-camera untextured RGB atlas at 0 and 28 degree upper elevation for rest, pre-stress, H9b reference body, H9b native body, native-body P7b and P7c. Measure central skin exposure between opposed projected front panels, separating buried front cloth vs missing front cloth; report rest slit as context, not an acceptance gate. Pose weights are explicit (unspecified non-zap zero); materials, texture, other clothing pieces and user-specific MO2 zap/slider state are not simulated. Missing body pieces explicitly trigger reference fallback. Use this to decide whether to correct native body/solver parity, material coverage or deformation in the next prototype. No production changes.
- **P8b result (Cloak-main):** 67.83s, 999 MB peak. Native body resolved 3BBB plus two body parts; no actual body/target zapped vertices. The atlas reproduces the owner's central opening and folded/spiked center. Crucially, observed vs serialized H9b cloth position discrepancy is .779–.955u max, .315–.381u RMS across four poses. Native/reference body center depth median differs by <.016u but localized positive differences reach 2.235u (front view); both discrepancies must be separated. At configured Plus elevation 28°, H9b reference/observer central buried area 0, native/disk 42.56u², P7b 18.84u², P7c 29.92u². At full Plus elevation 28°, H9b native 74.80u², P7b 61.72u², P7c 63.64u²; missing-front-material area is similar to rest and existing design in most rows, so actual buried cloth dominates the Plus defect. P7b/c do not fully resolve actual visible clipping. Neither adopted.
- **P9a fixed-context stress replay:** `--native-context-replay` attributes each weighted serialized-vs-observed morph field discrepancy (disk-only/observer-only/shared, fixed vs editable, max and RMS weighted errors). Reuse exact H9b control replay; if any editable output differs from native by >1e-4u refuse altered replay and report the suspect sliders. Otherwise fill only discrepant fixed fields in the captured pre-stress stack using native disk values (including existing ignored fields; never add editable sliders or transfer them). Replay unchanged H9b training with original targets and limits. Quantize existing changed editable fields only and suppress Tier3-specific deltas relative to disk H9b. Compare observer/reference, observer/native, disk/reference, disk/native, trial/native, trial/reference on the same exact pose/elevation atlas; this factorial separates body vs garment mismatch. Independently score native baseline/trial on original 25 guard poses and configured Tier3 stress poses; record fixed/individual/pose violations and no adoption. Use no production edits. Zap sliders are excluded from displacement fields, with existing Bench zap topology selection preserved. If the remaining native body mismatch dominates, next prototype must bind/measure against actual outfit body rather than merely fitting reference-body proxy.
- **P9a outcome (Cloak-main):** 73.9s, 1.04 GB peak, no editable parity failures. Nine native-only fixed weighted fields identified: major VanillaSSEHi/Lo (weighted max 1.149/.873u, RMS .443/.363u), NippleUp (.513u max), smaller NippleDistance/Down/Size, LabiaTightUp, CBPC and CrotchGap. Crucial distinction: fixed existing fields must participate in pose sums even if never transferred/edited. Factorial atlas at configured Plus 28°: observer/reference 0, observer/native .72, disk/reference 39.08, disk/native 42.56u² buried area. Thus missing garment context is dominant, not reference body mismatch. Fixed-context replay reduces configured Plus native buried area to 6.96u² (83.6% improvement); full Plus 74.8→63.16u² only (15.6%). Native judge confirmed 365→196, poke 244→95, crush 437→238, but spikes 35→68, folds 563→604, new raw confirmed 17, worsened tucked vertex-pose 1907; 5 individual slider geometry regressions. 23 changed existing fields, BVoreL/R suppressed. Rejected for adoption; configured endpoint gain validates context hypothesis. General loading fix must later be tested on other outfits.
- **P9b native-context full endpoint paired trial:** `--native-endpoint-replay` shares P9a exact H9b control and on-disk reconciliation, then changes only Winter/Plus training weights to full endpoints (P7b hypothesis with corrected fixed fields). Keep raw full-weight replay as diagnostic upper bound; suppress Tier3-specific modifications. Protected candidate differs from P7c: preserve replay slider null-space via least-change projection onto both zero-base and raw full-endpoint displacement targets, allow all active existing editable non-Tier3 fields, not just 15. Material grid at .75u spacing sized by worst triangle edge across every native guard pose of H9b/raw, freeze positive supports of all native OR reference rest-tucked samples plus transitive seam/tube partners and original engine locks. Two .30 group-graph smoothing steps, common per-group cap/midline attenuation preserve exact zero base changes, shared offsets and fixed vertices; verify even after actual OSD quantization. Full and half protected candidates, all 27 native guard poses and individual geometry, strict no-regression diagnostic, no adoption. Atlas directly shows native H9b/raw/full/half and reference counterparts. If raw closes hole but protected does not, use active-row native visibility objective with safe spatial correction rather than further endpoint-proxy tuning; if neither closes, change upstream collision/transport strategy or classify mesh-limited. Production unmodified.
- **P9b result (2026-12-17).** Local Imperial Light Cloak-main run `ws5_probe_20261217_121538_542_p32112`, engine `5bd0c127821a`, 80.72s, 1.049 GB peak. H9b replay matched, editable parity passed and BVoreL/R changes were suppressed. At full Plus the native atlas showed central buried area of 39.40→11.60u² at 0° and 74.80→22.36u² at 28° for H9b→raw. At 28° the largest exposed patch shrank from 105.32 to 25.60u², missing front cloth from 56.32 to 39.00u², and visible cloth grew from 759.64 to 833.68u². Configured Plus burial at 28° was 42.56→0u². Across 27 guards confirmed 365→108, poke 244→40, spikes 35→14 and folds 563→501. **Raw failed** with 3 new raw confirmed, 1,898 worsened tucked vertex-pose occurrences, four individual slider geometry regressions and more stretched edges on every pose (2,628→2,937). Full Winter confirmed 5→6 and spikes 7→8.
- **P9b protected fallback.** Rank 4, 38,957 samples, 567 tucked rows per body, 103 frozen vertices and 1,282 moved. Relative endpoint residuals were 78.24% and 78.37%. Pre-serialization base error was below 1e-15u. After OSD round-trip, full base drift was (3.1772, 1.5407) × 1e-5u and half was (2.7535, 2.1186) × 1e-5u. Both exceeded the 2e-5u limit despite passing fixed, group, cap and midline checks. Both reverted to H9b before rendering and scoring. Only raw has native judge results. Protected visibility remains unknown.
- **P9b1 hypothesis.** Add `--native-endpoint-serialization-repair` to P9b. Revert coupled groups containing a serialized base drift violation, reserialize and check every original gate. Keep per-shape H9b fallback.
- **P9b1 rejected (2026-12-17).** Cloak-main `ws5_probe_20261217_121831_558_p32560`, engine `5bd0c127821a`, 124.09s, 1.050 GB peak. Full/half reverted 4/8 singleton groups and passed serialization at peak base drift 1.886e-5/1.919e-5u. Full Plus 28° burial was 63.40/68.96u² and largest exposed patch 88.96/96.96u². Configured Plus 28° burial was 32.64/37.52u². Across 27 guards confirmed totals were 315/338 with zero worsened tucked occurrences, but 5/1 new raw confirmed occurrences and 3/4 individual slider geometry regressions. Both regressed stretch counts on five poses and crush on two. Keep H9b. Separately, `python -X utf8 -m unittest discover -s tests` passed 119 tests.
- **P10 proposed.** Stop endpoint tuning. Target connected buried cloth area directly in native geometry under all existing constraints.
- **P10 rejected (2026-12-17).** Cloak-main `ws5_probe_20261217_122949_401_p29132`, `--native-patch-repair`, 84.43s, 1.069 GB peak. Initial fingerprint inherited empty inputs and default judge label 1.0, though the actual judge was Metrics 1.4. At full Plus 28° the single buried component covered 74.80u², including 69.92u² penetrating and zero wholly immovable area. Pass 1 reached 52.32 before rollback and 59.08 after. Pass 2 reached 54.08 then 60.56. Each pass detected 17 distinct newly strained edges before rollback. Eight remained at final audit, including a Tier 3 BVore violation. Largest exposed patch 105.32→91.08u², missing area unchanged at 56.32u². The validation agent saw a large gap and jagged edges remaining. No owner preview warranted.
- **P10 repeat with corrected metadata.** `ws5_probe_20261217_123230_177_p32044`, 93.36s, 1,135,517,696 bytes peak. Fingerprint `141dffe30ff0` covers engine `5bd0c127821a`, judge 1.4, one OSP `d23ed8697ea7`, one mesh `6c03964e42d1` and 27 guards. It excludes native body and morph contents, scoring settings and diagnostic source. Patch source separately matched `64245b8a315c`. All Cloak-main JSON matched after excluding the atlas path. The PNG matched byte for byte. The rejection stands. Separately, 124 tests passed.
- **P10 guards.** Across 27 poses confirmed 365→315, poke 244→204, zero new raw confirmed, worsened tucked or individual slider geometry regressions. Folds regressed on four poses, crush on one, smear on three and stretched edges on four. Keep H9b.
- **P10b proposed.** Constrain neighboring movement groups jointly during the solve using a shared scalar per group across sliders and existing strain limits on all initially passing edges in all 27 poses. Recheck after freezes and serialization. Compare per-pass area and distinct new bad edges before and after repair with P10. Preserve all guards and fallback.
- **P10b rejected (2026-12-17).** Cloak-main `ws5_probe_20261217_123951_407_p22116`, `--native-patch-repair --native-patch-strain-guard`, matched fingerprint `141dffe30ff0` and replay parity. Runtime 74.76s, peak 1,076,011,008 bytes. Pass 1 full Plus 28° buried area was 52.32u² before strain constraints, 53.44 after constraints and serialization, and 54.28 after rollback and reprojection. Pass 2 was 42.32, 45.32 and 45.32u² respectively. The projection eliminated all 17 and 27 distinct newly strained edges in the two passes, and all 23 introduced during first-pass rollback. Final 28° burial was 45.32u² versus 60.56 in P10 and 74.80 in H9b. Largest exposed patch was 75.84u² versus 105.32 in H9b. Missing area stayed at 56.32u². Final serialized checks logged zero new strain threshold crossings, raw confirmed penetrations or worsened tucked vertices. Across 27 poses confirmed totals were 365→222, pokes 244→108, folds 563→612 and spikes 35→37. Worst-edge stretch regressed in 19 poses, folds in 10, smear in seven, crush in five and spikes in one. DoubleMelon and SSBBW2 body had individual-slider geometry regressions. Keep H9b.
- **P10b repeat.** `ws5_probe_20261217_124109_567_p34728`, 76.19s, 1,079,435,264 bytes peak. The fingerprint, shape JSON apart from atlas path, and PNG bytes matched. Separately, 126 unit tests passed.
- **P10b geometry attribution.** `ws5_probe_20261217_125023_257_p34556`, 73.26s, 1,082,646,528 bytes peak. The P10b fingerprint, numerical results, and atlas matched. All 19 worst-edge regressions came from three edges strained under H9b, identified by vertex pairs (232, 924) in 10 poses, (925, 1451) in eight, and (588, 1270) in one. Each touches the raster support of the original buried patch. None shares a vertex with a newly folded face in the same pose. Across all poses 13 distinct faces newly folded. At full Plus 10 were added and one cleared. Eight of those 10 were directly rasterized source faces, and all 10 touch the patch support.
- **P10b attribution after cleanup.** `ws5_probe_20261217_125239_005_p4244`, 78.25s, 1,077,919,744 bytes peak. The fingerprint, atlas bytes, and full shape report matched apart from the atlas path. The summary shrank from 124,950 to 49,018 bytes and retains pose counts. Source IDs and displacement samples are in `probe.json`. Separately, 126 unit tests passed.
- **P10c rejected.** Cloak-main `ws5_probe_20261217_130450_030_p22564`, 73.74s, 1,080,578,048 bytes peak. Matched fingerprint `141dffe30ff0`, H9b replay parity and all 27 guards. Capped length growth on already-strained edges during the coupled solve. At 28°, full Plus burial was 74.80 / 45.32 / 64.72u² for H9b / P10b / P10c. Configured Plus was 42.56 / 11.76 / 35.68u². Winter metrics were unchanged. P10b to P10c regression counts fell from 19 to five poses for worst-edge stretch, 10 to three for folds, seven to two for smear, five to one for crush, and one to zero for spikes. Distinct newly folded faces fell from 13 to two.
- **P10c residuals.** The five worst-edge regressions were on the same BustierXL edge and grew by at most `5.59e-6`u. At full Plus, worst-edge stretch was 8.93784 / 9.51291 / 8.87535u and folds were 24 / 33 / 23 for H9b / P10b / P10c. No individual slider regressed. The atlas showed a modest Plus change and no visible Winter change.
- **P10c serialization and decision.** The continuous solve met the old-edge caps within `1e-9`u. After serialization, 109 edges grew by more than `1e-6`u across 416 edge-pose occurrences, with maximum growth of `9.03325e-5`u. No new confirmed penetration, tucked regression, or strain threshold crossing. Correcting serialized growth alone would leave fold regressions and the loss of most of P10b's burial reduction. Keep H9b. An owner preview is unnecessary for this rejected candidate.
- **P10c repeat.** `ws5_probe_20261217_130613_168_p16752`, 71.90s, 1,081,692,160 bytes peak. The fingerprint, atlas bytes, and full shape report matched apart from the atlas path.
- **P10d hypothesis.** Preserve P10c's witness selection, requested magnitudes, solve, and all 27 guards. Use the interpolated outward normal of the nearest native body triangle as each sample's correction direction. Compare serialized burial, folds, existing-edge growth and the full strict gate with P10c.
- **P10d first run.** Owner run `ws5_probe_20261217_132700_017_p25176` matched fingerprint `141dffe30ff0` and H9b replay parity (43.18 s, 1,047,224,320 bytes peak). The first pass reduced full Plus burial from 74.80 to 21.56u² before strain projection and to 66.32u² after projection and serialization. The guard found five newly confirmed vertices. After freezing those groups, the reprojection returned HiGHS status 2. Zero retention is feasible in exact arithmetic, so the status alone cannot establish infeasibility. The atlas shows H9b fallback and there is no final candidate score.
- **P10d numerical retry.** Preserve zero feasibility when rounding makes a cut bound slightly negative. If HiGHS reports infeasibility on verified zero-feasible rows, retry the same LP without presolve within the original time budget. Keep exact geometry checks, the displacement hypothesis, and the command.
- **P10d rejected.** Owner rerun `ws5_probe_20261217_133653_558_p31456` matched fingerprint `141dffe30ff0` and H9b replay parity (69.34 s, 1,079,046,144 bytes peak). Pass-one reprojection succeeded after two presolve retries. Full Plus 28° burial was 66.00u² after pass one and 63.88u² after pass two, compared with 64.72u² for P10c and 74.80u² for H9b. The unprojected second pass reached 20.20u². Configured Plus burial was 37.36u² versus 35.68u² for P10c. Across 27 poses, folds regressed in six poses and body poke in two. No new strain threshold crossings, raw confirmed penetrations, tucked regressions, or worst-edge regressions. Eleven edges already strained under H9b exceeded the serialized growth tolerance in 18 edge-pose occurrences (maximum 6.49e-6u). The full gate failed. The direction change recovered little visible area after projection, so keep H9b and close this trial.
- **Probe output cleanup.** Quiet replay `ws5_probe_20261217_130836_718_p18588` took 69.57s and peaked at 1,079,283,712 bytes. The fingerprint, atlas bytes, and full shape report matched the earlier runs apart from the atlas path. Default console output took two lines and the compact summary fell from 56,261 to 22,386 bytes (60%). Use `--verbose` for progress detail and the full report or conversion log for diagnosis. Separately, 130 unit tests passed.

- **P11b Blades T4 blocked.** Run `ws5_probe_20261217_171513_959_p23140` (fingerprint `17884cfffaa5`) passed the traced/untraced OSD block comparison, then failed observer-to-disk editable serialization parity for `Belly`, `BigBelly`, and `RibsMore_v2`. Both conversions completed. The traced conversion took 225.689 s versus 199.575 s untraced (13.08% overhead), with 1,633,538,048 bytes peak working set for the run. No signed stage results were produced. The source OSP points to distinct T4 blocks for these sliders. Compare the expected serialized blocks from the observer fields with the actual blocks to distinguish transforms, sparse encoding, and later writes before another canary.
- **P11b Blades T4 retry.** Run `ws5_probe_20261217_174141_138_p27904` matched fingerprint `17884cfffaa5` and reached stage reconstruction after both parity checks. The traced conversion took 224.492 s versus 198.119 s untraced (13.31% overhead), with 1,524,703,232 bytes peak working set. Stage reconstruction stopped at `BackValley_v2` because the capture labeled a no-op authored conform call as `unchanged`, even though the converter marked the slider editable. Capture now treats an authored conform call as an upgrade path with a measured zero change when it returns its input. Synthetic coverage exercises this path with subsequent stretch and stress changes. The 27 native stage scores are still pending.
- **P11b Blades T4 passed.** Run `ws5_probe_20261217_180728_310_p7656` matched fingerprint `17884cfffaa5`, verified 83 editable OSD blocks (21 generated), and reconstructed all 27 guards within 0.000029u of disk. It verified retained authored blocks for `Belly`, `BigBelly`, and `RibsMore_v2`. Total run time was 476.51 s with 1,529,974,784 bytes peak working set. The traced conversion took 222.587 s versus 200.979 s untraced (10.75% overhead).
- **P11c first question.** Between pre-stress and disk, T4 had more folds in 27 of 27 poses and more spikes in 18. Confirmed penetration improved in 22 poses and regressed in 5, while body poke improved in 26 and tied in one. At full Winter weight, confirmed penetration was 554 → 37, body poke 88 → 6, spikes 214 → 243, and folds 270 → 443. The endpoints support testing whether stress introduces the new distortion. The trace now records pre-stress, post-stress, and disk spike/fold IDs and selected local edge contributions under `poses.<pose>.stress_distortion` in `probe.json`. Synthetic coverage verifies active-face IDs, signed weights and defects resolved during serialization. Native witness attribution is pending.
- **P11c native Blades T4 call attribution.** Run `ws5_probe_20261217_183015_217_p25568` matched fingerprint `17884cfffaa5`. The 22-stage stress replay matched H9b in 15.56 s. The full run took 489.52 s, peaked at 1,531,535,360 bytes and had 12.68% traced conversion overhead. The first BustierXL calibration first flagged 1,986 of 3,775 new fold triangle-pose occurrences that persisted on disk, including 130 at full Winter weight. Triangle 3929 first folded there, and edge 1311–1312 grew by 1.744u across stress, with `BreastsNewSH` and `Breasts` the largest positive edge projections over the full stress sequence. The first PlusOnBaphomet calibration first flagged 148 of 373 new spike vertex-pose occurrences, including 17 at full Winter weight. The first BustierXL calibration first flagged 124. Serialization introduced zero spike or fold occurrences.
- **P11c native first BustierXL phase split.** Run `ws5_probe_20261217_185653_785_p25772` matched H9b after 22 stages in 16.15 s. Total runtime was 480.41 s with 1,531,609,088 bytes peak working set and 12.19% traced conversion overhead. In the training pose, pass-one folds were 68 before the push, 151 with the raw push and 153 after redistribution. The maximum push realization error was 0.1942u. Pass two gave 152 folds with raw or redistributed push. Across 27 guards, the first redistribution pass introduced 1,783 of the 1,986 persistent fold occurrences first observed during that BustierXL call and all 124 of its persistent spike occurrences. The combined midline/bridge/stretch/seam phase introduced 188 additional folds within the call and the second redistribution pass introduced 15. At full Winter weight, the first redistribution pass accounted for 111 of the call's 130 folds.

## Reproducing the P11b Blades T4 check

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --probe-osp "Bikini Rep-Blades" --probe-shape "T4"
```

The source OSD has 54, 17, and 50 entries for `Belly`, `BigBelly`, and `RibsMore_v2`, respectively. Each block has a single OSP reference. The P11b retry passed the check for authored blocks retained after the corresponding post-stress fields encoded to empty blocks. The probe accepts this path only when traced and untraced agree, the transforms match, and the decoded output exactly matches the captured authored input. Stage totals still use the observer fields, and the retained displacement appears in serialization drift. The compact report lists verified cases under `attribution.retained_authored_writes`.

On failure, `probe_summary.json` includes the traced/untraced parity result and the expected-versus-actual serialization evidence under `native_audit_error.diagnostics`. Unexplained parity failures still stop stage scoring.

The P11c diagnostic also reports `stress_calls.first_appearance` in the full `probe.json`. It replays the selected shape only and verifies identical post-stress fields before attributing new spikes and folds that persist on disk to the first solver call that crosses the judge threshold. A defect can clear and reappear in later calls. Treat first appearance as a lead for a paired intervention.

`stress_calls.first_bustier` compares raw push and realized redistribution in the training pose, and follows the associated disk witnesses through both redistribution passes, the midline/bridge/stretch/seam phase and the final spike limiter.

## Reproducing the P12a Blades T4 trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-half-first-bustier --probe-osp "Bikini Rep-Blades" --probe-shape "T4"
```

P12a tests whether halving the first residual from the first BustierXL call leaves enough room for later H9b passes to recover clearance with fewer folds. The probe first verifies H9b parity, replays the change in isolation and sparse-encodes candidate changes to existing editable fields in memory. The independent native judge evaluates all 27 guards for penetration, body poke, spikes, folds, strain, midline and fit, plus raw confirmed penetration and tucked depth regressions. Fixed and Tier 3 fields stay at H9b. The compact result is under `half_first_bustier`. A single-shape trial cannot establish adoption.

- **P12a native attempt.** Run `ws5_probe_20261217_191611_988_p28588` passed the control and completed the candidate replay, then the harness rejected an empty sparse write for `Belly` before scoring. H9b had already verified that this block retains its original authored contents when no candidate deltas encode. Candidate materialization now mirrors that behavior for verified retained authored blocks and still rejects unexplained empty writes. Run time was 494.33 s including 10.94 s for the candidate path, with 1,528,647,680 bytes peak working set and 11.65% traced conversion overhead. The candidate geometry verdict is pending a rerun of the same hypothesis.
- **P12a rejected on Blades T4.** Run `ws5_probe_20261217_200148_606_p34968` matched fingerprint `17884cfffaa5`, passed control parity on 83 editable blocks, and scored all 27 poses. Candidate scoring took 62.33 s, total runtime was 541.66 s, peak working set was 1,530,675,200 bytes, and trace overhead was 11.09%. Fold occurrences fell 8,678 → 8,656, spikes 1,849 → 1,839, confirmed penetration 1,249 → 1,245 and body poke 283 → 272. Folds regressed in 8 poses, worst-edge stretch in 26, and 673 tucked vertex-pose occurrences deepened. The two new confirmed vertices were in `BustierXL@0.9` and `PlusOnBaphomet@0`. At full Winter, folds fell 443 → 436 while body poke rose 6 → 11, confirmed penetration stayed at 37, and spikes stayed at 243. The strict gate failed, so retain H9b. The report's compact totals for `float_n` and `pen_p99` were incorrectly zero. Summing the stored per-pose values gives `float_n` 2,278 → 2,198 and `pen_p99` 25.222766 → 25.185431. The aggregate code now sums the requested measures. The corrected sums leave the verdict unchanged.

## Reproducing the P12b Blades T4 trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-fold-guarded-first-bustier --probe-osp "Bikini Rep-Blades" --probe-shape "T4"
```

P12b tests whether the first residual can retain the clipping benefit while omitting half the displacement on selected fold vertices. It selects only vertices on faces newly folded by the raw push. It leaves locked geometry and rest-tucked support in place, then checks affected vertices and incident face samples against the lesser of the full push's achieved clearance and the existing clearance target. It falls back to the full residual if the trial loses sampled clearance or cannot remove a raw fold without adding another fold or spike. Scope stays on the same first BustierXL residual and the original 27 guard poses. Results are under `fold_guarded_first_bustier`, including `first_residual.reason` when the local guard retains the original push.

- **P12b returned H9b on Blades T4.** Run `ws5_probe_20261217_203040_518_p17624` matched fingerprint `17884cfffaa5`. The raw first push introduced 90 fold triangles and seven vertices were eligible for attenuation. The local trial returned `no_fold_gain_without_new_distortion` and changed zero serialized fields. The candidate replay took 11.83 s, total runtime was 530.00 s, traced overhead was 13.23%, and peak working set was 1,530,949,632 bytes. No need to score an identical candidate. This result closes the tested attenuation route on T4. It does not establish a mesh limitation or rule out another push direction or transport change.

## Steel Pauldron cross-shape attribution

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

Run the read-only 27-guard trace before another behavior trial. The Steel breastplate has documented spikes before stress. Compare how much distortion exists at the pre-stress endpoint, how much persists to disk, and which calibration first introduces each new retained witness. Compare the first BustierXL raw push and realized redistribution with the Blades T4 attribution. The exact SliderSet is required because this OSP contains two sets with a shape named Breastplate (Bouncy).

- **Steel trace blocked in the harness.** Run `ws5_probe_20261217_204408_397_p17752` reached the selected Bouncy Breastplate observer after the untraced conversion, then failed with `Missing pre-stress trace for selected shape`. The same SliderSet has separate Breastplate and Breastplate (Bouncy) records. The observer discards unselected records first, and the previous matcher could discard both when mesh and terminal editable fields matched. The trace now uses the source vertex buffer from the live stress call to distinguish them, then verifies the copied geometry and editable fields. The CLI test conforms identical siblings before observing either one. Run time was 358.83 s with 1,537,019,904 bytes peak working set. No native stage scores were produced.
- **Steel trace passed.** Run `ws5_probe_20261217_210658_509_p19576` matched 90 editable OSD blocks and reconstructed all 27 guard poses within 0.000058u of disk. Fingerprint `5b3c785bd3f0`, 482.08 s total, 1,535,905,792 bytes peak working set, and 13.48% traced overhead. Exact stress replay took 7.33 s. Of 2,553 final spike vertex-pose occurrences, 1,991 were already present pre-stress and 562 first appeared during stress. Of 3,027 final fold triangle-pose occurrences, 1,121 were already present and 1,906 first appeared during stress. The first PlusOnBaphomet call led new retained spikes and folds with 212 and 628, respectively. Serialization introduced neither defect. The raw first BustierXL push reduced training-pose folds from 109 to 86, and redistribution left that count at 86. Blades had 1,476 of 1,849 final spikes already present before stress, so prioritize source attribution before another stress repair.
- **Pre-stress attribution.** The same Steel command now reports the original IDs of defects present in both pre-stress and disk geometry. For each defect it checks the conform-input snapshot, authored correction alone, generated correction alone, both corrections together, and the post-limiter pose. The conform-input snapshot includes unobserved generated transport and the final conform fields for generated paths without push entry. The report therefore identifies defects already present at the earliest captured snapshot without claiming which earlier transport operation caused them. Aggregate counts are in `pre_stress_distortion_totals` and IDs are in `poses.<pose>.pre_stress_distortion`. Native validation of the new buckets is pending.
- **Steel pre-stress attribution passed.** Run `ws5_probe_20261217_212352_862_p38196` matched fingerprint `5b3c785bd3f0`, with 503.17 s elapsed, 1,531,056,128 bytes peak working set, and 8.54% traced conversion overhead. Of 1,991 persistent pre-stress spikes, 1,917 were already present at conform input, 44 were reproduced by authored correction alone, 15 by generated correction alone, four by either path, and 11 first appeared after limiting. Vertices 389, 391 and 437 were present at conform input at full Winter and full Plus. Of 1,121 persistent folds, 1,032 were present at conform input.
- **Conform-input follow-up passed.** Run `ws5_probe_20261217_220033_280_p1288` took 487.25 s, with 1,533,280,256 bytes peak working set and 10.28% traced conversion overhead. Of 1,917 input spike occurrences that survived through pre-stress and disk, 1,550 reproduced with authored inputs plus fixed fields, two with generated plus fixed fields, and 365 with both paths combined. Fixed fields alone reproduced none. At full Winter, the authored snapshot reproduced all 163 input spikes. Vertex 391 had 17.091u of neighbor-relative displacement, with positive signed projections of 6.217u from `BreastsNewSH`, 4.405u from `Breasts`, 3.018u from `DoubleMelon` and 2.682u from `BreastsSmall`. These are contributions to the input displacement, and other poses have different contributors.

## Reproducing the P13a authored spike trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-authored-spike-relaxation --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P13a tests one capped relaxation step toward the neighbor average in the existing editable `BreastsNewSH` field at full-Winter persistent authored spike IDs. The candidate starts from the serialized H9b field so stress cannot reintroduce the correction during replay. All existing protected vertices and sampled native/reference tucked supports stay fixed, and front chest X is preserved. The probe OSD-round-trips the field in memory, rolls back conflicting vertices under the existing native vertex and strain guards, and independently scores all 27 poses. Candidate details are under `authored_spike_relaxation`. H9b remains the fallback.

**P13a rejected.** Steel run ws5_probe_20261217_222659_935_p22696 (fingerprint 5b3c785bd3f0) took 510.8 s including 38.309 s for the trial, 11.8% tracing overhead, peak working set 1,533,218,816 bytes. Of 163 source vertices, 142 were unlocked and 69 changed. Across 27 poses, spikes fell from 2,553 to 2,485, folds from 3,027 to 2,978 and confirmed penetration from 738 to 729. The raw vertex audit was clean, yet body poke rose from 2,668 to 2,895 (worse in 20 poses) and penetrating triangles from 3,122 to 3,131. Full Winter spikes rose from 188 to 191, full Plus body poke from 154 to 176. Close this post-stress smoothing trial. A pre-stress repair must check surface clearance and survive subsequent stress replay.

## Reproducing the Cloak-main runs

Append the trial flags below to the shared command in PowerShell.

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --probe-osp "Bikini Rep-Imp Light" --probe-shape "Cloak-main"
```

| Trial | Add to command | Atlas |
| --- | --- | --- |
| P9a | `--native-context-replay` | `native_context_atlas.png` |
| P9b | `--native-endpoint-replay` | `native_endpoint_atlas.png` |
| P9b1 | `--native-endpoint-replay --native-endpoint-serialization-repair` | `native_endpoint_atlas.png` |
| P10 | `--native-patch-repair` | `native_patch_atlas.png` |
| P10b | `--native-patch-repair --native-patch-strain-guard` | `native_patch_atlas.png` |
| P10b geometry attribution | `--native-patch-repair --native-patch-strain-guard --native-patch-geometry-audit` | `native_patch_atlas.png` |
| P10c geometry attribution | `--native-patch-repair --native-patch-strain-guard --native-patch-existing-strain-guard --native-patch-geometry-audit` | `native_patch_atlas.png` |
| P10d | `--native-patch-repair --native-patch-strain-guard --native-patch-existing-strain-guard --native-patch-geometry-audit --native-patch-surface-direction` | `native_patch_atlas.png` |

Results are under `.dv_bench/runs/<run_id>/`. For P9b, verify the atlas column names against JSON metadata. The expected order is `h9b_native`, `full_native`, `protected_native`, `protected_half_native`, `full_reference`, `protected_reference`. Compare matching poses and elevations (0° and 28°) at the same scale. On the P9b attempt both protected columns show H9b fallback.

The Windows runs used Python 3.10.11, NumPy 2.2.6, and SciPy 1.15.3 from the converter root. Check the branch on a fingerprint mismatch. Inspect `conversion.log` on conversion failure or no matched shape. The older `_LazyEngine(...margin=...)` failure was in the replay harness. Diagnostic body raster and color buffers were later cached per pose and view, with tests for equal output and no mutation.

## Historical visual and decision notes

The owner reported that several Outfit Studio and BodySlide comparisons looked essentially identical to H9b. The early ring-like screenshot gave an unreliable shape identification. The owner considered slight contact with the skin preferable to a fitted strap floating outward as a large ring, with regular penetration gates still in force. The native diagnostic atlas reproduced the central clipping more clearly than the reference-body audit. It omits texture, other clothing pieces, and user-specific MO2 state. Judge 1.4's older agreement audit was 11/18 for clipping and distortion.

The pre-P10 decision tree treated raw replay as an upper bound. A protected replay that safely retained the gain would merit cross-shape testing on Gorget, Breastplate (Bouncy), Skirt/T1-strap, Blades T4, and WenchChest/Nordic T3 before canary and pack gates. A protected replay that lost the gain would instead motivate the direct native objective tested in P10. Failure even in raw replay would motivate investigating native collision, binding, and transport, or documenting a mesh-limited case for owner review. Generalizing fixed-context loading is separate work. Evaluate existing non-zap OSD fields according to OSP defaults and inversion, preserve zap selection and the editable whitelist, and confirm serialized pose parity across outfits.

## Reproducing the P14a pre-stress timing trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-authored-repair --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P14a reproduces the P13a control in memory. It requires the recorded 69 changed vertices and matching baseline and control counts for spikes, folds, confirmed penetration, penetrating triangles, body poke and stretch in each of the 27 poses. It injects the decoded difference after the per-slider limiter, then replays the original H9b stress passes and round-trips the result through OSD. Check `pre_stress_authored_repair` for the verdict and occurrence totals. The detail report includes per-pose spike vertex IDs, incident penetrating triangle counts before stress and the P13a control scores. The final protection check compares protected rows and front chest X across all changed fields against serialized H9b. P14a uses the post-stress control to choose its edits, which limits the result to a timing comparison.

**P14a rejected.** Native run `ws5_probe_20261217_230956_024_p20440` matched byte parity, replay parity and the P13a control across all 27 guards (fingerprint `5b3c785bd3f0`). Runtime was 583.95 s including 70.472 s for P14a replay and scoring, with peak working set 1,535,021,056 bytes. The injection removed 101 pre-stress spike occurrences and added 14. Of the removed occurrences, 25 returned during replay and 24 were present on disk. Before stress, incident penetrating triangles rose from 3,933 to 4,162 and body poke from 23,931 to 26,074. On disk, compared with H9b, 704 spikes disappeared and 246 were new (2,553 to 2,095 total). Folds fell from 3,027 to 2,536, confirmed penetration rose from 738 to 816 (worse in 21 poses), and body poke rose from 2,668 to 2,905 (worse in 17 poses). At full Winter, spikes fell from 188 to 184, folds from 144 to 115 and body poke from 159 to 150, while confirmed penetration rose from 29 to 30. Replay produced protected-row drift in all 38 changed serialized fields. Five Tier 3 changes were suppressed. Retain H9b. Close early injection of the P13a edit. Use pre-stress surface-clearance constraints when selecting edits for any follow-up timing trial.

## Reproducing the P14b pre-stress clearance trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-clearance-repair --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P14b selects full-Winter spikes in the post-limiter, pre-stress mesh. It tests three scales of the same capped one-ring correction on the existing BreastsNewSH field and preserves locked and tucked support. Each scale must remove full-Winter spikes without introducing new spike IDs there, preserve sampled clearance on affected faces and pass the independent clearance scores across all 27 guards. The largest passing scale proceeds to unchanged H9b replay and serialized scoring. The report records the first failed pose and check for each rejected scale, or the selected scale and final verdict. No passing scale means H9b fallback with no candidate replay. This is a Steel-specific experiment using one editable field.

**P14b kept H9b.** Native run `ws5_probe_20261217_234050_969_p7248` matched untraced/traced bytes and the unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 478.45 s, with 8.672 s in P14b and a peak working set of 1,534,656,512 bytes. Full Winter had 188 pre-stress spikes, with 162 unlocked vertices carrying a nonzero proposed correction before tucked protection. The trial prepared 110,933 clearance samples. Scales 1.0, 0.5 and 0.25 all failed the full-Winter geometry screen before candidate clearance checks or candidate replay. That screen requires both a net spike reduction and no newly flagged spike IDs. The saved result does not distinguish which condition failed at each scale. Close the shared-scale trial on this evidence.

## Reproducing the P14c individual pre-stress edits

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-local-repair --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P14c tests each eligible BreastsNewSH vertex independently at the full P14b capped step. The pre-stress full-Winter screen records every edit's removed and introduced vertex IDs in the full report under pre_stress_local_repair.clearance_attempts. A clean reduction qualifies for sampled and independently judged clearance across the 27 guards. Of the passing edits, replay the one that removes the most spikes, using the lowest vertex ID to break a tie. The serialized result must still pass the H9b comparison and protection gates. The compact report gives counts by outcome and the chosen vertex, if any.

**P14c kept H9b.** Native run `ws5_probe_20261218_001439_336_p26040` matched traced/untraced bytes and the unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 648.35 s including 113.311 s in the local trial, with peak working set 1,535,295,488 bytes. Of 129 single-vertex edits after protection, 107 left full-Winter spike IDs unchanged, seven introduced a spike without removing one, and 15 removed one spike each without adding any. Of those 15 proposals, 11 failed sampled clearance and four worsened 99th-percentile penetration depth. Twelve failed at full Winter. The other three failed at base Bustier or partway through the Plus sweep. Vertices 273 and 522 each removed the same nearby spike at vertex 536, showing that the edited vertex and the removed spike can differ. No candidate reached stress replay. The evidence applies to the tested capped one-ring direction and full strength.

## Reproducing the P14d clearance projection trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-projected-repair --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P14d projects the capped single-vertex BreastsNewSH edit toward the closest displacement that respects sampled clearance planes across the 27 guard poses. Each plane uses the nearest native body triangle normal, the sample's barycentric coefficient and the pose's signed slider weight. The linear model approximates local clearance. The nonlinear signed-distance checks and independent surface and geometry scores decide whether any candidate is eligible for replay. Check pre_stress_projected_repair.clearance_attempts in probe.json for desired and projected XYZ, removed and introduced spike IDs, clearance loss and the before and after values of any regressing judge metrics. Replay at most one candidate and compare the serialized result against H9b across the full guard set.

**P14d kept H9b.** Native run `ws5_probe_20261218_014911_938_p37792` matched the traced/untraced bytes and unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 576.05 s including 105.121 s for P14d, with peak working set 1,530,413,056 bytes. Across 129 proposals, 122 left the full-Winter spike IDs unchanged, three added one, and four removed one without adding any. Of the four, edit 76 failed sampled clearance at 33 points, with a max drop of 2.092u and a max shortfall of 1.053u. Edits 273, 419 and 522 failed 99th-percentile penetration depth at full Winter, rising from 3.763425u to 3.765270u, 3.764431u and 3.767451u respectively. Edits 273 and 522 targeted the same removed spike at vertex 536, and the projection left edit 522 unchanged from P14c. No candidate reached stress replay. The projected vector was less than one ten-millionth of its proposed length for 76 edits. The results close this single-vertex projection of the one-ring direction. They leave local reconstruction from the reference deformation available as a separate hypothesis.

## Reproducing the P15a reference patch trial

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-reference-patch --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P15a selects a full-Winter spike whose unlocked two-ring neighborhood contains the most spikes. Local deviation breaks ties, then the lowest vertex ID. It uses the engine's reference delta transport, including bound rest offset rotation, to reconstruct BreastsNewSH. It blends the reference displacement into the captured pre-stress delta at weights 1, 2/3, and 1/3 for the center and first two rings. It keeps the outside boundary, locked vertices, tucked supports and protected chest X components fixed. It retapers on the connected neighborhood after excluding tucked vertices. The probe evaluates one patch at the defined strength. It checks full-Winter spike IDs and all 27 pre-stress clearance and strain guards before candidate replay, followed by the existing serialized H9b comparison. The report records the patch center, vertex IDs, peak displacement, spike changes and the first failed guard if any.

**P15a kept H9b.** Native run `ws5_probe_20261218_021021_006_p32244` matched traced/untraced bytes and the unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 474.73 s with 1.804 s in P15a and a peak working set of 1,532,866,560 bytes. The patch centered on vertex 385, with 23 initially unlocked vertices and a 19-vertex interior after protection. Peak edit length was 1.120u. At full Winter, the candidate removed zero spikes and introduced one at vertex 384 (188 to 189). The probe stopped at the geometry screen. Candidate clearance, folds, strain and serialized behavior remain unmeasured. The evidence covers the selected patch and full-strength reference transport taper.

## Reproducing the P15b reference patch search

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-reference-search --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P15b keeps P15a's reference transport and two-ring taper and screens every unlocked full-Winter spike as a patch center. The preliminary screen preserves the binding locks. It records removed and introduced vertex IDs at each center. Patches must change at least two vertices, remove a spike and introduce none. The winner removes the most spikes, with ties resolved by the smallest combined XYZ edit norm and the lowest vertex ID. Only that winner proceeds to tucked protection, the repeated full-Winter spike screen and the usual clearance and strain checks before any stress replay. The compact report gives search counts and the full report records each center under patch_screen.

**P15b kept H9b.** Native run `ws5_probe_20261218_023639_737_p9648` matched traced/untraced bytes and the unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 475.22 s including 2.037 s in P15b, with peak working set 1,536,950,272 bytes. The preliminary screen found 25 of 162 centers removed one spike cleanly and four removed two. The selected patch at vertex 517 retained a 17-vertex interior after tucked protection, with a maximum edit of 0.5963u. It removed spikes 528 and 536 with no additions (188 to 186) but failed sampled full-Winter clearance at 6,222 of 14,588 points. Maximum clearance drop was 1.4683u and maximum shortfall was 1.1575u. No candidate reached stress replay. The other 28 clean preliminary candidates did not receive candidate clearance checks, so their viability remains open.

## Reproducing the P15c reference patch batch

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --native-pre-stress-reference-batch --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

P15c repeats the P15b preliminary screen. Every patch with a clean spike reduction receives its own tucked protection, repeated full-Winter spike screen and the same clearance and strain checks. Only patches that pass all 27 pre-stress poses are ranked. The winner removes the most full-Winter spikes after protection, with ties resolved by total edit norm and then vertex ID. The probe rechecks that winner and replays stress once. Review the counts and first-failure categories in the compact report, and patch_guard_checks in probe.json for each center and its first failed guard.

**P15c kept H9b.** Native run `ws5_probe_20261218_032432_775_p11808` matched traced/untraced bytes and the unmodified H9b replay (fingerprint `5b3c785bd3f0`). It took 629.86 s with 56.537 s in P15c, peaking at 1,537,138,688 bytes. The screen reproduced 29 clean preliminary gains from 162 centers. Five patches had insufficient unlocked support after tucked protection. The remaining 24 still removed one or two full-Winter spikes without adding any, then all failed sampled clearance in that same pose. Their worst threshold shortfalls ranged from 0.411u to 2.484u. No candidate reached stress replay. Close the tested full-strength two-ring transport taper. The result does not measure other blend strengths or boundary-anchored reconstructions.

## P16a native replay cache

Test whether repeated trials can skip both conversions while preserving H9b replay and the independent judge. Capture once from the project root.

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp "Bikini Rep-Steel P Armor" --probe-sliderset "Bikini Replacer - Steel Pauldron Armor (3BA)" --probe-shape "Breastplate (Bouncy)"
```

The probe compares untraced and traced OSD bytes, verifies reconstruction and saves the selected shape under the run's `replay_cache` directory. The JSON manifest and NPZ preserve reference bindings, topology, native cloth and body parts, block mappings, zap masks, fixed and retained fields, pre-stress trace, stress snapshots and signed schedules. Only publish after reloading, matching H9b fields byte for byte and reproducing pre-stress and disk judge measures exactly for all 27 guards.

Use the native run folder name for local screening.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_044147_721_p38608 --trials control P15b
```

Each batch verifies checksums, runtime versions, schema, source and reference assets, preset XMLs, configuration and code. Changes confined to the three isolated stress function bodies require the same full parity check. A mismatch stops the run. The runner loads shared numerical code with NIF access disabled and writes timings and results to a separate `.dv_bench/runs/ws5_cached_*/screening.json`. It can also screen P14c, P14d, P15a and P15c. Check for 162 centers, 29 preliminary gains, finalist 517 and the same full-Winter clearance rejection as P15b. Record time and memory before scaling up. Cached results never promote candidates or replace fresh native confirmation.

**Steel P16a passed.** Native capture `ws5_probe_20261218_044147_721_p38608` (fingerprint `5b3c785bd3f0`) took 504.29 s and peaked at 1,544,179,712 bytes. The 168,737,496-byte cache passed byte replay and exact pre-stress and disk scores on all 27 guards. Cached run `ws5_cached_20261218_045128_583_p31976` matched the prior native P15b scores and every shared trial field except time. The current code additionally reports patch edit norm. Center 517 again removed spikes 528 and 536 but failed 6,222 clearance samples. Total 32.952 s including 31.092 s loading and verifying, peak 461,213,696 bytes, 14.4× faster than native P15b excluding one-time capture.

Cached P15c `ws5_cached_20261218_045219_623_p20008` matched every native trial field except elapsed time. Five patches lacked support and 24 failed clearance. Total 72.077 s, peak 461,619,200 bytes, 8.7× faster than native P15c. Keep H9b.

Expand coverage to Blades T4, Imperial Light Cloak-main and Gorget, a clean Queen Marika control and a WS3 fixable case. P16b tests posed XYZ feasibility with fit and clearance constraints. P16c adds advisory matched-sample diagnostics. P17 examines authored residuals and deformation transfer, P18 reconstructs joint slider corrections, P19 addresses stress folds and P20 validates across outfits. Keep all guards and Judge 1.4 unchanged.

```powershell
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp "Bikini Rep-Blades" --probe-shape "T4"
```

**Blades T4 P16a passed.** Native capture `ws5_probe_20261218_045409_016_p26192` (fingerprint `17884cfffaa5`) took 520.47 s and peaked at 1,538,703,360 bytes. It passed parity on 83 editable blocks and 22 stress stages. Cached control `ws5_cached_20261218_050425_843_p2868` took 50.848 s and peaked at 527,273,984 bytes. H9b replay was byte-identical. All 27 pre-stress and disk score pairs matched the capture and native P11c and P12b controls. At full Winter, confirmed penetration fell 554 → 37 and body poke 88 → 6 while spikes rose 214 → 243 and folds 270 → 443. No candidate was tested. Keep both clearance and distortion in P16b.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_045409_016_p26192 --trials control
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp "Bikini Rep-Imp Light" --probe-shape "Cloak-main"
```

**Imperial Light Cloak-main P16a passed.** Native capture `ws5_probe_20261218_050603_690_p21948` (fingerprint `5024d6f48d36`, 62 editable blocks, 22 stress stages) took 111.14 s and peaked at 1,206,845,440 bytes. Cached control `ws5_cached_20261218_050905_530_p14792` took 23.663 s and peaked at 405,377,024 bytes. Replay matched H9b bytes and all 27 pre-stress and disk score pairs.

Stress introduced 33 of 35 final spike occurrences and 436 of 563 final fold occurrences across poses. Serialization introduced neither. At full Winter, confirmed penetration fell 90 → 5 while folds rose 9 → 40. At full Plus (`PlusOnBaphomet@1`), 44 confirmed penetrations and 51 body pokes remained with zero spikes. Configured Plus (`PlusOnBaphometExact@1`) had 44 and 31 respectively. Track clearance separately from spike reduction. No repair was tested.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_050603_690_p21948 --trials control
python -X utf8 tools\ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp "Bikini Rep-Imp Light" --probe-shape "Gorget"
```

**Imperial Light Gorget P16a passed.** Native capture `ws5_probe_20261218_051431_810_p6160` (fingerprint `6dae111cb42a`, 60 editable blocks, 22 stress stages) took 108.13 s and peaked at 1,212,608,512 bytes. Cached control `ws5_cached_20261218_051719_672_p37560` took 21.369 s and peaked at 407,588,864 bytes. H9b replay matched byte for byte and all 27 pre-stress and disk score pairs matched.

Stress introduced 36 of 37 final spike occurrences and 188 of 308 final fold occurrences across poses. Serialization introduced neither. At full Winter, confirmed penetration fell 110 → 1 and body poke fell 43 → 0 while spikes rose 1 → 9. Full Plus retained 83 confirmed penetrations, 35 body pokes and one spike. Configured Plus retained 64, 19 and one respectively. Use both Imperial Light shapes to test clearance independently of spike counts in P16b. No repair was tested.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials control
```

## P16b independent posed geometry

Can bounded XYZ edits resolve visible contact and spikes while retaining fit and distortion scores? This is an optimistic per-pose screen. It does not require a shared linear slider solution. It edits no OSD fields. Use the four P16a run names from the handoff, one at a time.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b
```

The default cache policy still rejects a changed BuildSelection.xml. For the three earlier captures use `--verify-zaps` to compare effective project choices against captured active zaps with unchanged OSP and assets. Reject changed zaps affecting the cloth or any body part. Record the new hash and unrelated changes. Only Zap Gorget differed for Cloak-main. It targets Gorget alone. Steel and Blades had unchanged selections.

Start independently from H9b disk, pre-stress, stacked reference transport and a ten-step integration of transported edge differences anchored at protected H9b rows. Relax displacement differences with a tether to H9b and one-sided outward projections at vertices, edge midpoints and face centers. Refresh contact planes twice. Keep locked, tucked, seam, tube and inactive rows fixed and freeze front-chest X. These conservative locks can rule out feasible coupled edits.

Experimental criteria set before screening: cap displacement at 3u and RMS over all vertices at 0.75u. Require zero confirmed vertices, penetrating triangles, body pokes and spikes. Other Judge 1.4 measures including folds must be no worse than disk within 1e-6. Test both full and half sweeps, configured Winter and Plus, standalone PlusXL and BustierXL@0. Only if all eight pass, continue through the remaining 19 guards. Rank passing attempts first, then confirmed vertices plus body pokes, penetrating triangles, spikes, folds and RMS. The best failed attempt is diagnostic only. Each screening.json records all four attempts per pose and posed_targets.npz stores the selected coordinates. Failure cannot establish a topology limit.

**P16b retained H9b.** Only Gorget at BustierXL@0 passed among 32 shape-pose pairs (128 attempts). No shape advanced to 27 poses. These are independent posed targets, with no native candidate or visual confirmation.

| Cached run | Shape | Seconds | Peak bytes | Selected attempt versus disk |
| --- | --- | ---: | ---: | --- |
| ws5_cached_20261218_052053_335_p8252 | Gorget | 50.949 | 419282944 | Full Plus confirmed 83 → 26, poke 35 → 9, spikes 1 → 4, folds 19 → 23 |
| ws5_cached_20261218_052242_963_p23780 | Cloak-main | 51.368 | 411484160 | Full Plus confirmed 44 → 4, poke 51 → 1, spikes 0 → 0, folds 24 → 15, float count regressed |
| ws5_cached_20261218_052344_040_p18916 | Steel | 52.267 | 465661952 | Full Winter spikes 188 → 147, folds 144 → 97, RMS 1.507u. Full Plus poke 154 → 226 |
| ws5_cached_20261218_052500_246_p24644 | T4 | 110.890 | 527974400 | Full Winter spikes 243 → 242, folds 443 → 476, poke 6 → 40 |

Post-check of saved XYZ targets using the judge vertex eligibility, signed distance and overhang filters reproduced confirmed counts. Locked vertices accounted for 26/26 Gorget full Plus hits (12 seam, 14 tube), 4/4 Cloak-main full Plus hits (cannot push), 25/28 Steel full Winter hits and 29/31 T4 full Winter hits. T4 froze 2,518/3,100 vertices. Test coordinated translation of coupled groups first on Gorget, preserving relative offsets and excluding any group with other protected members. Do not infer that denser topology is required from a solve that freezes these groups.

## P16b2 coupled seam and tube translations

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b2
```

Test Gorget at `PlusOnBaphomet@1` with the four P16b starts and the same solver, fit bounds and judge. Compare frozen groups and coupled translations within the same run. Seam groups and tube pairs form connected components. Any other lock holds the entire component fixed, and a front-chest X restriction applies to the whole group. Each eligible component receives the mean of its proposed displacements, with the original 3u cap. This preserves the H9b relative offsets within the group. The report includes all attempts, and `coupled_targets.npz` contains the best frozen and coupled targets.

Run `ws5_cached_20261218_055425_720_p32596` passed the cache checks across 27 guards. The pose experiment took 8.673 s, with 30.048 s total and peak working set 416,272,384 bytes. There were 62 eligible groups covering 180 vertices and 37 held groups covering 74 vertices. The H9b disk start ranked first in both modes, and the frozen control reproduced P16b.

| Measure | H9b disk | Frozen P16b | Coupled P16b2 |
| --- | ---: | ---: | ---: |
| Confirmed vertices | 83 | 26 | 1 |
| Penetrating triangles | 181 | 63 | 7 |
| Body poke | 35 | 9 | 0 |
| Spikes | 1 | 4 | 0 |
| Folds | 19 | 23 | 2 |
| Smear | 92 | 116 | 123 |
| Fit RMS | 0 | 0.354u | 0.392u |

The remaining confirmed vertex was 532, in eligible component [532, 719, 1315]. The best candidate kept exact group offsets at the recorded precision. Keep H9b because penetration and smear failed the unchanged P16b criteria. This was a one-pose cached geometry experiment.

## P16b3 contact and strain refinement

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b3
```

Reproduce the disk-start P16b2 target on Gorget at full Plus and continue for 16 passes with the same contact projections and group locks. Compare contact alone against two strengths of local strain correction. For each face above the judge's smear threshold, fit a rotated and uniformly scaled copy of its rest triangle to the posed triangle. Average the corrections at shared vertices before projecting onto the existing locks and group translations. Score 25%, 50% and 75% blends from the contact-only result toward the moderate strain result. Keep the P16b pose criteria and fit limits. The saved targets include all attempts.

**P16b3 passed Gorget at full Plus.** Verified native cache run `ws5_cached_20261218_055703_413_p28268` took 28.468 s and peaked at 415,379,456 bytes. The four primary outcomes and three blends were:

| Attempt | Confirmed vertices | Penetrating triangles | Body poke | Folds | Smear |
| --- | ---: | ---: | ---: | ---: | ---: |
| H9b disk | 83 | 181 | 35 | 19 | 92 |
| P16b2 | 1 | 7 | 0 | 2 | 123 |
| Contact only | 0 | 0 | 0 | 2 | 124 |
| Strain 0.25 | 1 | 8 | 0 | 22 | 19 |
| Strain 0.60 | 1 | 6 | 0 | 32 | 7 |
| Blend 25% | 0 | 0 | 0 | 14 | 106 |
| Blend 50% | 0 | 0 | 0 | 17 | 78 |
| Blend 75% | 1 | 6 | 0 | 21 | 49 |

The 50% blend also had zero spikes and 0.407u RMS movement. It passed every full-Plus criterion and was the only tested blend that passed. The pose was evaluated in cached XYZ coordinates. Keep H9b as the selected output pending coverage on the other anchors, a shared slider solution and fresh native confirmation.

## P16b4 Gorget anchor transfer

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b4
```

Freeze the blend at 50% and use the H9b disk start in every pose. Independently reproduce the P16b3 contact and moderate strain continuations at each pose. Score both controls and their blend, and save one blend target per pose. Check the eight P16b anchor poses first. Only advance to the remaining guards if every fixed blend passes. This checks transfer of the procedure before fitting shared slider deltas.

**P16b4 passed four of eight anchors.** Run `ws5_cached_20261218_055836_117_p8468` took 50.652 s, including 28.674 s in the experiment, and peaked at 421,400,576 bytes. It verified cached H9b across 27 guards. The full-Plus target matched P16b3 byte for byte. At all eight anchors, the blend had zero confirmed penetrations, penetrating triangles and body pokes. The greatest RMS movement was 0.409u.

| Pose | Result for the fixed blend |
| --- | --- |
| Full Plus | Pass |
| Configured Plus | Pass |
| Half Plus | Pass |
| Half Winter | Pass |
| Full Winter | One spike remained, down from nine |
| Configured Winter | Folds rose from 22 to 23 |
| Standalone PlusXL | Crush rose from zero to one |
| BustierXL@0 | Float count rose from zero to one |

The contact-only control passed configured Winter. The moderate strain control passed standalone PlusXL. No tested correction passed full Winter or BustierXL@0. H9b itself already passes at BustierXL@0, so it provides a control target for any later shared fit. The fixed blend missed four anchors, so it did not advance to the remaining 19 poses.

## P16b5 Gorget full-Winter spike repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b5
```

Assemble an independent target per pose from the P16b4 attempts. Preserve the clean H9b target at zero Winter. At full Winter, derive the spike mask from the 50% blend and try two local edits. Either bring the immediate neighbors toward the spike displacement while holding its group in place, or relax displacement across a one- to three-ring neighborhood. Apply the same coupled translations, X restrictions and displacement cap. Only spike-free local proposals get scored against every existing pose criterion. If all eight anchors pass, score the remaining 19 guards with the same P16b4 attempts. Save selected targets and all scored attempts for review.

**P16b5 passed all eight anchors and 25 of 27 poses.** Run `ws5_cached_20261218_163027_902_p31484` took 124.141 s, with 100.461 s in the experiment, and peaked at 422,031,360 bytes. It verified H9b across all 27 cached guards before testing. At full Winter, move the immediate neighbors of spike vertex 1930 by 35% of the displacement difference, with the existing locks and coupling applied. The candidate cleared all three clipping measures and reduced H9b spikes from nine to zero, folds from 33 to 21 and smear from 148 to 103. RMS movement was 0.401u and the largest within-group translation difference was 0.00000763u after rounding to the stored coordinate precision.

Only two other poses failed. Winter 0.1 introduced one floating vertex, and the H9b pose already satisfies the gate. Winter 0.9 retained one spike, down from six, with zero clipping and no other regression. The local search ran at full Winter only. Extend it to Winter 0.9 and include the clean H9b target at Winter 0.1 before fitting any shared slider corrections. Keep H9b selected.

## P16b6 Gorget Winter sweep completion

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P16b6
```

Repeat P16b5 with two targeted additions. Include the verified H9b disk target at Winter 0.1. At Winter 0.9, use the same constrained neighbor and ring search as full Winter, starting from the contact-only target and the 50% blend. All proposals face the original pose gates. Keep the original candidate set at the other 25 poses.

**P16b6 passed all 27 Gorget poses.** Run `ws5_cached_20261218_163740_635_p22848` verified H9b byte replay and guard scores, ran for 125.408 s, and peaked at 422,772,736 bytes. The selected Winter 0.1 target was H9b with zero floating vertices. At Winter 0.9, moving the contact-only target's immediate neighbors halfway toward the spike displacement yielded zero spikes, confirmed penetration, penetrating triangles, body poke and folds. RMS displacement was 0.356u in that pose and at most 0.407u across the panel. The other 25 saved target arrays matched P16b5 exactly. All 27 saved arrays were finite and corresponded to passing reports.

Use `assembled_targets.npz` in that run to evaluate whether the independent posed corrections can be expressed as shared, eligible slider deltas under the same protections. The result is cached geometry feasibility. Shared-field fitting and fresh native verification are pending.

## P18a shared Gorget slider fit

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18a --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json
```

Fit the XYZ corrections to the 27 passing P16b6 posed targets with equal pose and vertex weights. The 44 eligible existing fields exclude Tier 3, retained authored writes, zaps and shared block mappings within the capture. Solve in the null space of the pinned Winter rows, preserve the P16b group translations and masks, and round-trip the result through a separate sparse OSD file before scoring. Verify each independent target against its stored judge record. Score the resulting shared fit on all 27 poses against the same geometry gates and fit bounds. The OSD artifact is a codec test using slider names as keys.

Compare two pin choices with the same fit and judge. The default pins Winter 0 and 0.1 to H9b. Add `--fit-pin-zero-only` to pin only Winter 0 and judge Winter 0.1 normally. Each Winter sweep weight row is affine in the sweep coordinate. Pinning two distinct rows makes the correction zero along the entire sweep, up to numerical roundoff.

| Pins | Cached run | Rank | Target RMS error | Passing poses | Total time | Peak bytes |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Winter 0 and 0.1 | ws5_cached_20261218_164654_745_p21760 | 4 | 0.189u | 13/27 | 42.179 s | 420970496 |
| Winter 0 | ws5_cached_20261218_164802_428_p32676 | 5 | 0.053u | 15/27 | 42.058 s | 421101568 |

**P18a kept H9b.** Both OSD round trips had zero locked-row error and at most 0.00000024u group error. Pinning only zero removed all Winter spikes, including 9 → 0 at full Winter, but full Winter introduced two body pokes and exceeded the peak movement cap. Winter 0.1 through 0.3 each increased crush from one to two. Full Plus had 83 → 62 confirmed penetrations and 35 → 21 body pokes in both fits. Standalone PlusXL passed in both. Shape proximity alone is a weak objective for clearance near a threshold, as Plus 0.7 regained two penetration vertices despite 0.009u target RMS error. Try enforcing clearance and displacement bounds directly in the shared pose-weight subspace before fitting output fields.

## P18b clearance-aware shared fit

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18b --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json
```

Use the P18a field set, the same 27 targets and the single Winter-zero pin. Solve in the orthonormal basis of the reachable pose corrections. Add a one-sided clearance penalty with signed-distance planes refreshed four times at oracle-eligible vertices, edge midpoints and face centers. Use passing target signed distances capped at 0.06u as the clearance reference, with a 0.015u margin before the cap. Apply locks, coupling and a 3u peak displacement limit in the shared representation after each step. The solver uses sample clearance as a penalty. It does not enforce the judge's adaptive face samples, body poke or strain within the iterations. Score every pose after the sparse OSD round trip.

**P18b kept H9b.** Run `ws5_cached_20261218_170702_385_p31176` passed 16/27 poses versus 15/27 for the P18a single-pin control. It took 94.911 s and peaked at 564,879,360 bytes. The sampled clearance deficit fell from 167.97u to 71.48u across plane refreshes. Target RMS error increased from 0.053u to 0.059u. Peak movement was 2.999903u, with no locked-row error and group error below 0.00000048u.

Plus 0.7 cleared and passed, and Plus 0.8 dropped from 28 to four confirmed penetrations versus P18a. Full Plus still had 58 confirmed penetrations, 140 penetrating triangles, 14 body pokes and one spike. Full Winter still had two body pokes and regained one spike. Winter 0.1 to 0.3 still added one crushed triangle each, and standalone PlusXL added two folds. All 27 scores used decoded OSD fields. The remaining failures motivate a solver that targets failing witness samples and incorporates strain while protecting guards that already pass.

## P18c Full Plus witness refinement

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18c --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json
```

Reproduce the P18b fit and derive outward shifts from confirmed vertex, edge midpoint and triangle centroid witnesses at full Plus. Keep the fitted Winter sweep fixed for this increment by finding a slider direction orthogonal to two distinct Winter weight rows. Keep the other locks, coupled translations and the 3u peak movement cap. Refresh witnesses after each step. Independently score decoded OSD candidates after steps one, two and four. A candidate must preserve every P18b passing guard and may only replace the cached control if it improves full-Plus clearance without worsening any of its distortion counts, worst-edge stretch or float count. Body poke and adaptive triangle samples remain judge checks. Low-Winter strain is outside this trial.

**P18c rejected the witness candidates.** Run `ws5_cached_20261218_171106_055_p33444` reproduced all P18b control rows, took 133.414 s and peaked at 566,681,600 bytes. The local solver reduced active sample witnesses from 308 before step one to five before step four.

| Attempt | Full Plus confirmed | Penetrating triangles | Body poke | Smear | Crush | Passing poses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P18b control | 58 | 140 | 14 | 97 | 0 | 16/27 |
| Step 1 | 25 | 89 | 9 | 100 | 0 | 18/27 |
| Step 2 | 7 | 38 | 7 | 100 | 0 | 18/27 |
| Step 4 | 2 | 15 | 3 | 100 | 1 | 18/27 |

Every attempt preserved all 16 P18b passing guards and added passes at Plus 0.8 and configured Plus. Full Plus kept one spike and ten folds. Its worst-edge stretch rose from 4.8273u to 4.8353u at step four. No candidate met the full-Plus distortion guard, so the P18b cached control retained selection and H9b stayed the production fallback. The Winter sweep retained all its counts, with less than 0.000009u variation in continuous metrics after sparse OSD decoding. All protected-row and peak-movement checks passed. Use the step-four geometry to investigate local strain with contact protection. Native validation is pending.

## P18d Local strain after witness refinement

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18d --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --witness-report .dv_bench/runs/ws5_cached_20261218_171106_055_p33444/screening.json
```

Decode and rescore the P18c control and step-four OSD artifacts before refinement. At full Plus, restore edge vectors toward the control on faces that newly cross the smear or crush threshold. Shorten any bad edge exceeding the control's worst stretch. Remove inward components near the body and add a small outward correction at confirmed samples. Distribute corrections through the existing Winter-preserving slider direction with group locks and peak caps. Score three strengths after three iterations each. Require no loss of the 18 step-four passing guards, no clearance-count regression from step four and no full-Plus distortion regression from P18b. Low-Winter strain stays outside this trial.

**P18d rejected all three corrections.** Run `ws5_cached_20261218_172615_599_p25888` took 101.520 s, including 71.113 s for the experiment, and peaked at 564,350,976 bytes. The decoded P18c artifacts matched every stored pose result. Each strength preserved the 18 passing step-four guards and added passes at Plus 0.9 and standalone PlusXL.

| Attempt | Full Plus confirmed | Penetrating triangles | Body poke | Smear | Crush | Stretch edges | Worst stretch |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P18b control | 58 | 140 | 14 | 97 | 0 | 52 | 4.82728u |
| P18c step four | 2 | 15 | 3 | 100 | 1 | 52 | 4.83533u |
| Strain 0.25 | 1 | 8 | 3 | 98 | 0 | 53 | 4.83196u |
| Strain 0.50 | 1 | 8 | 3 | 98 | 0 | 53 | 4.82938u |
| Strain 1.00 | 2 | 14 | 3 | 99 | 0 | 53 | 4.82835u |

The 0.50 artifact removes the new crushed triangle and preserves the contact gains, but smear, bad-edge count and worst-edge stretch still exceed P18b. Its full-Plus spike and fold counts remain one and ten. Keep H9b. Use `strain_0.50.osd` only as a cached starting point for diagnosing the remaining clearance and strain witnesses.

## P18e Expanded contact witnesses

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18e --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --witness-report .dv_bench/runs/ws5_cached_20261218_171106_055_p33444/screening.json --strain-report .dv_bench/runs/ws5_cached_20261218_172615_599_p25888/screening.json
```

Decode and rescore the P18b control and P18d 0.50 starting artifact before making edits. Add a fixed 1u barycentric grid on judge-eligible faces and reverse body-poke witnesses to the P18d local strain correction. The same Winter-preserving direction, grouped translations, locks and movement cap apply. This grid is an experimental contact approximation. The unchanged judge runs after decoding each candidate.

The starting artifact had confirmed Gorget vertex 532, reverse body witnesses 3534, 3560 and 3562, and new smeared faces 722, 1441, 2575 and 3123. Three formerly smeared faces cleared, for a net increase of one. Worst edge 478–1249 and vertex 532 were eligible to move.

**P18e retained the cached control.** Run `ws5_cached_20261218_174203_591_p24300` took 97.119 s, with 69.850 s in the trial, and peaked at 565,059,584 bytes. All three strengths preserved the same 20 passes, cleared three full-Plus body pokes, kept one confirmed vertex and reduced penetrating triangles from eight to six. At strength 0.25, full-Plus smear fell 98 → 96 and crush stayed zero. One newly bad edge, 491–1258, raised the stretch count 52 → 53 versus P18b. Edge 478–1249 remained the worst at 4.82895u, just above P18b's 4.82728u. Both edge gates therefore failed. Use `strain_0.25.osd` from this run for an edge-specific test. Keep H9b for production.

## P18f Local stretch-edge repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18f --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --witness-report .dv_bench/runs/ws5_cached_20261218_171106_055_p33444/screening.json --strain-report .dv_bench/runs/ws5_cached_20261218_174203_591_p24300/screening.json
```

Decode and rescore P18e's 0.25 artifact and the P18b control. Shorten any newly bad edge below the judge's bad-edge threshold and any already bad edge above the control's worst-stretch limit. Split each requested shortening evenly between its endpoints before enforcing the group and vertex locks. Use the same Winter-preserving slider direction and all-pose displacement cap. Test margins of 0.0002u, 0.002u and 0.01u. Require all 20 existing passing guards, no full-Plus clearance loss relative to P18e and no full-Plus distortion regression relative to P18b.

**P18f passed the local edge screen and 20 of 27 pose gates.** Run `ws5_cached_20261218_174833_096_p33920` took 83.770 s, with 58.158 s in the experiment, and peaked at 565,260,288 bytes. Every margin repaired the same two edges and preserved all 20 P18e passing poses. The smallest margin was selected after the three attempts tied on clearance counts. It lowered full-Plus bad edges from 53 to 52 and worst stretch from 4.82895u to 4.82708u, below P18b's 4.82728u. Locked-row error was zero and group error was below 0.000001u after decoding.

Full Plus still has one confirmed penetration, six penetrating triangles, one spike and 96 smear faces against the H9b smear limit of 92. It retains zero body pokes and zero crush. The six other failing guards are low-Winter crush at 0.1–0.3, the Winter 0.9 spike, full-Winter contact and spike, and Plus 0.4 crush. This is a cached candidate with H9b still selected for production.

## P18g Shared spike repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18g --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --edge-report .dv_bench/runs/ws5_cached_20261218_174833_096_p33920/screening.json
```

Decode the selected P18f artifact and reproduce its stored 27 pose results. Identify the remaining spikes from the decoded geometry. Fit a single set of slider corrections to local displacement changes in the affected poses, including neighbor-only proposals and proposals that allocate 20% or 40% of the change to the spike group. Give other poses one-quarter weight in the fit, pin Winter zero, preserve locked rows and group offsets, and cap peak displacement at 3u. Screen for new spikes across all poses. Round-trip up to five proposals ranked by spike count and motion, then require no loss of passing guards, no new failed checks and no increase in any clipping count.

**P18g cleared all three spikes and reached 21/27 passes.** Run `ws5_cached_20261218_181131_744_p25472` took 84.178 s and peaked at 573,247,488 bytes. The verified starting spikes all involved vertex 1930 at Winter 0.9, full Winter and full Plus. Five decoded candidates cleared all three and retained all 20 prior passes. Four added a full-Winter smear failure. Candidate one used a 0.30 step with 40% of the proposed correction assigned to the spike group and qualified under the trial gates. Winter 0.9 passed. Full-Winter worst stretch rose from 6.1083u to 6.2296u and stayed below H9b. Full Plus smear rose from 96 to 97, where it already failed the H9b limit of 92. Clipping counts held across all 27 poses. Maximum displacement was 2.999902u, locked-row error was zero and group error was below 0.000001u after decoding.

Use `spike_1.osd` as the next cached starting point. Six guards still fail. Low Winter 0.1–0.3 and Plus 0.4 fail crush. Full Winter fails on two penetrating triangles and two body pokes. Full Plus fails on one confirmed penetration, six penetrating triangles and smear. H9b remains the production fallback.

## P18h Shared crush repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18h --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --spike-report .dv_bench/runs/ws5_cached_20261218_181131_744_p25472/screening.json
```

Verify the selected P18g OSD against all 27 stored pose scores. Identify faces newly below the judge's minimum principal stretch threshold in the four failing poses. Solve for minimum-motion slider corrections at their vertices and coupled members. Pin Winter zero, omit locked coordinates and constrain the 3u pose displacement cap. Preserve the crush threshold for all initially safe incident faces across the sweep. Test target margins of 0.001 and 0.005 above the crush threshold. Score decoded candidates across all 27 guards and require no new failed checks or increased clipping counts.

**P18h cleared all four crush failures and passed 25 of 27 guards.** Run `ws5_cached_20261218_181742_164_p28524` took 55.976 s, including 34.298 s for the trial, and peaked at 556,924,928 bytes. The two margins both converged in six iterations and preserved all 21 previous passes without increasing clipping counts. The smaller margin was selected. It corrected face 1257 at Winter 0.1 through 0.3 and face 765 at Plus 0.4. Locked-row error was zero, coupled translation error was below 0.000001u and peak displacement was 2.999902u. All spikes stayed cleared.

Only full Winter and full Plus still fail. Full Winter has two penetrating triangles and body vertices 3689 and 3692 poking through. The forward and reverse probes identified six movable cloth vertices (257, 488, 989, 1253, 1642 and 1774). Full Plus has one confirmed penetration at vertex 532, six penetrating triangles and 96 smear faces versus H9b's 92. The full-Plus sampled contact support, including vertex 532's coupled partners, is disjoint from the 31 newly smeared faces. Twenty-seven other smeared faces cleared. Use `crush_0.001.osd` for the next cached contact experiment. H9b remains the production fallback.

## P18i Shared endpoint contact repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18i --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --crush-report .dv_bench/runs/ws5_cached_20261218_181742_164_p28524/screening.json
```

Verify the selected P18h OSD against its stored pose scores. Build one slider direction for each failing endpoint, with zero response at the other endpoint and at both zero-sweep poses. Apply forward and reverse contact corrections through those directions, keeping grouped translations, the existing locks and the 3u cap. Run six contact updates at each of three strengths. Decode every candidate and score all 27 poses. Require fewer endpoint contact counts, no increased clipping in any pose and no new failed check. The full-Plus smear count is scored independently.

**P18i cleared all clipping and passed 26 of 27 guards.** Run `ws5_cached_20261218_183005_017_p35432` selected strength 0.70 after the 0.70 and 1.00 candidates tied on contact. All 25 previous passes held, full Winter passed and full Plus had zero confirmed vertices, penetrating triangles and body pokes. Full Plus alone failed with 96 smeared faces versus the H9b limit of 92. The run took 97.050 s and peaked at 565,317,632 bytes. Locked-row error was zero.

## P18j Local full-Plus smear repair

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P18j --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json --contact-report .dv_bench/runs/ws5_cached_20261218_183005_017_p35432/screening.json
```

Start with the verified P18i contact candidate. Give an incremental slider direction zero response at Winter zero, full Winter and Plus zero. For newly smeared full-Plus faces, fit a rotated, uniformly scaled rest triangle to reduce anisotropy. Keep nearby contact samples protected by locking their supporting vertices and coupled partners. Test four iterations at each of three strengths. Require fewer full-Plus smeared faces, no increased clipping and no new failed check in any guard. Use the independent judge on decoded OSD fields.

**P18j passed all 27 cached guards.** Run `ws5_cached_20261218_183248_375_p26004` took 67.442 s, with 43.804 s in the trial, and peaked at 564,748,288 bytes. Strengths 0.10 and 0.25 passed at all poses with full-Plus smear counts of 82 and 75. Strength 0.50 reduced smear further to 71 but regressed crush and folds on standalone PlusXL. Select 0.25. It preserved all 26 previous passes and cleared the H9b smear limit of 92 at full Plus. Across all 27 decoded poses there were zero confirmed penetrations, penetrating triangles, body pokes and spikes. Peak movement was 2.999902u, lock error was zero and group error was below 0.000001u.

The candidate file `smear_0.25.osd` uses slider names as codec keys. Fresh native confirmation requires a shadow materialization step that verifies the actual OSP mappings and updates only eligible existing blocks before native scoring. H9b remains the fallback pending that check.

## P18j fresh native shadow validation

The owner runs this from the Outfit Converter root.

```powershell
python -X utf8 tools/ws5_native_slider_shadow.py .dv_bench/runs/ws5_cached_20261218_183248_375_p26004/screening.json
```

The runner uses the original native correction trace for the fresh H9b conversions and replay. It checks the P16a cache inputs, fresh cloth and body fields, zap choices and all 27 H9b judge scores. It verifies the converted OSP mapping and unique block ownership across all SliderSets before writing an isolated BodySlide copy. After writing, it reloads the OSP/NIF/OSD, checks the protected rows and preserved fields, and requires every score to match the passing cache result exactly. Inspect `native_slider_shadow.json` in the new run. A pass publishes the separate `Gorget_P18j_NATIVE_SHADOW` folder in that run for inspection. H9b remains the production fallback.

Preflight passed for 44 eligible sliders. The synthetic remapping test confirmed the existing block name, version, unrelated data and duplicate-owner rejection. Both Python environments passed 189 tests. Fresh native execution is pending.

**P18j passed fresh native shadow validation.** Run `ws5_probe_20261218_185955_895_p22280` matched H9b byte and replay parity, remapped 44 sliders into their verified native BodySlide blocks and reproduced all 27 cached candidate scores exactly on reload. Confirmed penetrations, penetrating triangles, body pokes and spikes were all zero across the panel. Full-Plus smear was 75 versus the H9b limit of 92. Peak movement was 2.999902u. Runtime was 99.72 s and peak working set was 1,299,595,264 bytes. The run published `Gorget_P18j_NATIVE_SHADOW` and `native_slider_shadow.json`. This certifies the isolated Gorget shadow. Retain H9b for production and keep cross-outfit validation separate.

## P16b6 cross-outfit transfer

Run the Gorget target-generation procedure on the three verified P16a caches. It uses each shape's own cloth, body, slider poses and protection masks. Leave the existing settings and pose gates in place. Use `--verify-zaps` to account for the already documented BuildSelection change. All three caches passed byte replay and native metric parity. Earlier cached passes allow the independent pose stage to run without another MO2 conversion.

| Shape | Cached run | Anchor passes | Full Winter | Full Plus |
| --- | --- | ---: | --- | --- |
| Cloak-main | ws5_cached_20261218_192324_976_p20136 | 0/8 | Spikes 7 → 0, folds 40 → 9, confirmed 5 → 5 | Confirmed 44 → 4, penetrating triangles 141 → 13, body poke 51 → 1, folds 24 → 7 |
| Steel Breastplate | ws5_cached_20261218_192347_019_p7912 | 0/8 | Spikes 188 → 153, confirmed 29 → 19, RMS 1.760u | Confirmed 32 → 20, body poke 154 → 218, RMS 1.697u |
| Blades T4 | ws5_cached_20261218_192407_628_p24008 | 0/8 | Spikes 243 → 219, body poke 6 → 15, folds 443 → 445 | Confirmed 49 → 45, body poke 4 → 19, folds 398 → 433 |

No shape qualified for the remaining pose screen or a shared slider fit. The Steel selections exceeded the 0.75u RMS fit limit on all eight anchors. At full Plus, 41 of 45 remaining Blades penetrations were at locked vertices. On Cloak-main, the four full-Plus confirmed vertices (165, 833, 1060 and 1518) all carried the cannot-push lock and one also met the tucked rule. All five full-Winter confirmed vertices (162, 164, 165, 1060 and 1518) carried the cannot-push lock and three were tucked. The next Cloak-main investigation should trace the origin of those locks and evaluate neighboring support while preserving the existing protections. These are independent posed geometry results. The verified native Gorget result remains specific to Gorget.

## P16b7 Cloak-main locked contact

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_050603_690_p21948 --verify-zaps --trials P16b7 --target-report .dv_bench/runs/ws5_cached_20261218_192324_976_p20136/screening.json
```

Verify the selected P16b6 geometries and replay cache for Cloak-main. At full Winter and full Plus, separate the confirmed vertices held by the engine from their movable neighbors. Trace each lock through the existing binding predicate. Apply forward and body-poke witness corrections to movable two-ring support at three strengths with eight iterations each. Keep locked coordinates, coupled groups and the displacement limit. Check both endpoint meshes with the unchanged judge. With the cloth vertices fixed and body unchanged, confirmed vertex penetration at those exact coordinates has a fixed lower bound.

**P16b7 localized the clipping floor.** Run `ws5_cached_20261218_193420_497_p20152` took 70.817 s and peaked at 413,827,072 bytes. Every remaining confirmed vertex at both endpoints failed the engine's Z extremity check, which protects vertices within 5u of the reference body's vertical limits. None failed the other clauses of the binding predicate. The measured penetration depths were 0.018–0.081u at full Winter and 0.009–0.066u at full Plus. There were no movable vertices within two rings after the pose locks and coupling were applied. Each strength reproduced the input endpoint scores. Full Winter retained five confirmed vertices, 17 penetrating triangles and three body pokes. Full Plus retained four confirmed vertices, 13 penetrating triangles and one body poke.

Moving distant neighbors could change triangle contact. It cannot change the confirmed vertex counts while these vertices and the body remain fixed. Keep the locks and H9b fallback. Treat an extremity-policy change or a distinct garment baseline as a separate hypothesis. Both Python suites passed 189 tests.

## P17a authored slider interaction

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17a
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_045409_016_p26192 --verify-zaps --trials P17a
```

Verify the original 27 guard scores, then reproduce the pre-stress spike count at the full Winter and Plus sweep poses and the two configured poses. Omit each active, editable, authored-derived field and each pair only in the posed cloth evaluation. Use the signed pose weights, retain the fixed fields and leave the posed body intact. Count spikes cleared by joint omission that survive both single omissions. This is threshold attribution and includes the effects of conform and stretch already embedded in the pre-stress fields.

| Shape | Cached run | Full Winter | Configured Winter | Full Plus | Configured Plus |
| --- | --- | ---: | ---: | ---: | ---: |
| Steel | ws5_cached_20261218_193650_707_p23800 | 188 → 68 (49 joint-only) | 158 → 37 (49) | 155 → 67 (38) | 123 → 23 (51) |
| Blades T4 | ws5_cached_20261218_193710_327_p38164 | 214 → 3 (24 joint-only) | 114 → 0 (9) | 163 → 10 (49) | 66 → 6 (9) |

Breasts and BreastsNewSH ranked first at all eight anchors without introducing any spike in the omission assay. Full Winter had 7 cannot-push spikes on Steel and 38 on Blades T4 before omission. The selected-pair clearance post-check reproduced the spike counts under Judge 1.4. Whole-field omission increased confirmed vertices at all eight anchors, including Steel full Winter 37 → 129 and Blades T4 full Plus 299 → 1938. Full-Winter 99th-percentile penetration depth rose 3.76u → 12.67u on Steel and 0.85u → 11.79u on Blades. Body poke counts fell, so the measures disagree when cloth is moved into the body. Do not use the omitted fields as an output. Test a bounded joint correction that preserves the fit and clearance provided by both fields. No new native conversion or output morph edit. The full test suite passed 189 tests.

## P17b joint pre-stress single-vertex screen

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17b
```

From the verified Steel cache, find full-Winter spikes that disappear only when both P17a fields are omitted. Select unlocked vertices and freeze X where required. Fit both slider corrections to displacement relaxation targets at four anchors, project the six coordinates against fixed material clearance samples at all 27 guards, and limit the largest posed movement to 0.6u. Try three strengths per vertex. Only a full-Winter spike gain without new spikes proceeds to sampled clearance and independent scoring. Replay and materialize only a candidate that passes those checks. The projection uses local distance planes, so it is a proposal step.

Run `ws5_cached_20261218_194405_172_p38592` took 75.142 s and peaked at 696,872,960 bytes. Of 49 joint-only full-Winter spikes, 38 were unlocked. None of the 114 proposals removed or introduced a full-Winter spike. Seventy-nine reached the 0.6u movement cap. Starting displacement deviations at those vertices ranged from 3.11u to 17.08u, with a median of 6.38u. No candidate reached the exact clearance checks or stress replay. This closes the tested single-vertex edit at this cap. It does not rule out moving several vertices on a stretched edge together. Both Python suites passed 190 tests. Keep H9b.

## P17c Joint pre-stress edge patches

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17c
```

Use the same joint-only full-Winter centers and eligible slider pair as P17b. Split the displacement gap between each center and its immediate movable neighbors. Fit four anchor poses, project all patch vertex edits jointly against material clearance planes from all 27 guards, and keep the 0.6u maximum posed movement per vertex. The existing masks keep seam, tube, tucked and other locked rows fixed. For the patch variant, sample the baseline using the same coordinate precision as the candidate. Require clean spike reduction, fixed-sample clearance and the independent pre-stress judge before replay.

**P17c removed a spike in the initial screen, but every edit failed clearance.** Run `ws5_cached_20261218_195326_652_p21816` took 113.879 s and peaked at 916,025,344 bytes. It tested three strengths at 38 unlocked centers. All 114 proposals reached the 0.6u peak movement cap. Three proposals, all on the eight-vertex patch centered at 273, removed spike 536 without adding a spike. The other 111 did not pass the spike screen. The three clean proposals failed the fixed full-Winter material samples, with 243, 243 and 4 failing rows and maximum signed clearance shortfalls of 4.514u, 4.514u and 4.553u. The signed shortfall is a change in the clearance query. It is not vertex travel or proof of physical penetration at that depth. Trace how the nearest body witnesses and signs change at those samples. No candidate reached independent pose scoring or stress replay. Both Python suites passed 191 tests.

## P17d Steel clearance witness audit

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17d --witness-report .dv_bench/runs/ws5_cached_20261218_195326_652_p21816/screening.json
```

Reproduce exactly the three P17c clearance failures and independently score their full-Winter pre-stress meshes. Record material coordinates, body triangle IDs, signed and unsigned distance, confirmed status, the sign on each original triangle at the opposite sample and an expanded nearest-triangle search. The diagnostic does not change scoring or allow a failed edit to replay.

Run `ws5_cached_20261218_195707_529_p23608` took 41.492 s and peaked at 724,754,432 bytes. It reproduced all sample counts and shortfalls. The largest jump switched from triangle 14475 on 3BBB to triangle 18095 on 3BBB-NoBoobPhysics and remained suspect. In the strongest edit, unsigned distance changed 4.624u → 4.560u on 0.149u of sample travel while the signed result went +4.612u → −4.552u. The original triangle still gave +4.651u at the moved point. The newly selected triangle already gave −4.650u at the original point. Expanding the search to 64 triangle centers and 12 mesh vertices reproduced every failing row.

The 0.25 and 0.50 attempts switched 34 of 243 failing witnesses and each produced two newly confirmed fixed samples. The 1.00 attempt switched all four failing witnesses, with zero newly confirmed fixed samples. Its unchanged Judge 1.4 counts improved from 188 → 187 spikes, 284 → 282 penetrating triangles and 796 → 794 body pokes. Confirmed vertices remained at 37. Penetration p99 increased 3.76342u → 3.76879u and independently failed the existing gate. Keep H9b. All 192 tests passed on both Python versions.

## P17e Steel edge-patch step sweep

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17e --witness-report .dv_bench/runs/ws5_cached_20261218_195326_652_p21816/screening.json
```

Use the prior joint patch direction with the fewest failing full-Winter samples. Reproduce P17c at the full step and test 40 fractions from 0.025 to 1.000. Record spike and full-Winter sample outcomes even when a fraction fails the spike screen. Any clean removal must pass the original exact sample and independent pose gates before stress replay.

**P17e found no passing step along the chosen direction.** Run `ws5_cached_20261218_200244_002_p26952` took 49.402 s, with 17.832 s in the trial, and peaked at 718,794,752 bytes. The full step reproduced spike 536 removal and four sample failures. Fractions through 0.125 preserved all full-Winter material samples. The first tested sample failure appeared at 0.150, corresponding to 0.090u peak posed movement. The first clean spike removal appeared at 0.600, corresponding to 0.360u peak movement. All 17 spike-clearing steps failed the same count of four full-Winter samples, and none advanced to the independent judge or stress replay. Close the tested scalar backtracking direction. Any next correction should change the direction or support, with clearance from competing body witnesses considered during proposal construction. Both Python suites passed 192 tests. Keep H9b.

## P17f Competing body witness constraints

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17f --witness-report .dv_bench/runs/ws5_cached_20261218_195707_529_p23608/screening.json
```

Reuse the eight-vertex Steel patch and the four P17d witness pairs from the strongest edit. Add linearized constraints on the unsigned distance gap from each previously selected triangle to its competing triangle, so the latter stays farther away. Combine those constraints with the existing signed plane projections, locks and 0.6u cap. Test 40%, 60%, 80% and 100% of the revised direction with the original fixed-sample gate.

Run `ws5_cached_20261218_200734_241_p21512` took 39.330 s and peaked at 722,382,848 bytes. The 80% and full steps both cleared spike 536 without introducing another spike. The linearized gaps stayed positive at all four tracked witnesses. At 80%, the exact full-Winter maximum shortfall fell to 0.001086u versus 4.553u for the original direction, but 261 sample rows still failed. The full step failed 260 rows and had a maximum shortfall of 0.001358u. Both weaker steps failed to remove a spike. No candidate reached independent pose scoring or stress replay. The next experiment should refine against actual small distance residuals while retaining the competing witness constraints. Both Python suites passed 193 tests. Keep H9b.

## P17g Refreshed Steel clearance residuals

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17g --witness-report .dv_bench/runs/ws5_cached_20261218_195707_529_p23608/screening.json
```

Start with the 80% and full P17f joint edits. At each refresh, evaluate the actual float32 posed coordinates and recompute signed distances to the body in all 27 poses. Rebuild projection rows at current witnesses, including samples near the clearance limit, and constrain the four competing witness pairs. Project the incremental correction and enforce the 0.6u total posed movement cap. Allow five refreshes. Score any retained full-Winter spike gain against the existing fixed-sample and independent judge gates before stress replay.

**P17g rejected both refinements.** Run `ws5_cached_20261218_201130_270_p21776` verified all 27 H9b guards and took 89.842 s, with 58.324 s in the trial and 729,534,464 bytes peak working set. It reproduced the original refinement run with per-pose sample counts added. The P17f 80% start had 3,308 failing material samples across 26 poses. Full Winter had 261 failures with at most 0.001086u shortfall. Tier 3 DevourmentBelly reached 3.775u and full Plus reached 3.708u. By the fifth measured state, failing samples rose to 6,199 for the 80% start and 6,243 for the full start. Both final corrections lost the spike removal and crossed three of the four tracked linearized witness gaps. No independent judge or stress replay ran. Close this simultaneous projection method. Before proposing a different direction, diagnose the cross-pose witness switches and whether a correction can be isolated from Tier 3 under the two eligible slider directions. All 193 tests passed on both Python versions. Keep H9b.

## P17h Steel Tier 3 pose isolation

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17h
```

Audit the exact signed guard weights after verifying native cache parity. Demand a unit response at full Winter and zero response at both Tier 3 guards. Compare the original two fields, a three-field extension, a five-field breast set and all eligible fields. Also test isolation from both Plus sweep endpoints and from Winter zero. At those strict pins, search explicitly listed authored breast-field subsets that retain the original pair, up to four added fields. All results describe the shared linear field space before serialization or stress calibration. The assay does not change any morph.

**P17h closed the two-field Tier 3 strategy.** Run `ws5_cached_20261218_203616_655_p9580` verified byte and score parity on all 27 guards. It took 31.390 s, with 0.026 s in the audit, and peaked at 463,466,496 bytes. The two Tier 3 weight rows have rank two on Breasts and BreastsNewSH. Their null space is empty, so no nonzero correction on that pair can keep both Tier 3 poses fixed. The five-field extension can hold Tier 3 and both Plus endpoints, but its Winter-zero response is −2.333 for unit full Winter.

None of 385 breast-field subsets met the five strict pins. Even the full 12-field breast set cannot meet them, because configured Winter equals Tier 3 DevourmentBelly in that span. Both sit at Winter sweep 0.7 in that span, so also fixing Winter zero leaves no Winter slope. The full 67 eligible fields do admit unit full-Winter movement with all five pins. Its minimum-norm power is concentrated in FatBelly, BellyFrontUpFat_v2 and PregnancyBelly. The configured Winter response is 0.7 and standalone PlusXL is effectively zero. This is a numerical direction before stress and OSD, with no clearance or strain claim. It does not by itself justify patching breast geometry through unrelated fields. No geometry edited. Keep H9b.

## P17i Steel redistribution over existing local slider support

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17i --witness-report .dv_bench/runs/ws5_cached_20261218_195707_529_p23608/screening.json
```

Reconstruct the two strongest P17f patch goals and treat their full-Winter XYZ shifts as targets. At each patch vertex, consider only eligible authored-derived fields with at least 0.05u of existing motion in both pre-stress and disk fields. Weight the minimum-norm fit by that local motion, preserve both Tier 3 poses, both Plus endpoints and Winter zero, and scale each vertex to meet the per-field edit cap and the 0.6u posed cap. Test edit caps at 25%, 50% and 100% of each field's existing local motion. Check float32 pin parity before screening spikes and requiring the original exact sample and judge gates.

**P17i separated cross-pose isolation from the unresolved full-Winter contact.** Run `ws5_cached_20261218_204335_722_p37436` took 40.362 s, including 8.502 s for the experiment, and peaked at 724,164,608 bytes. The eight vertices had 19–21 eligible local fields each. The strongest per-vertex coefficients were on PregnancyBelly, 7B Upper and BreastsTogether, which already had local support. The five pinned poses moved by at most 0.00001145u after float32 accumulation.

Both 25% per-field candidates peaked at 0.1822u and left the spike set unchanged. Both 50% and both 100% candidates cleared spike 536 and introduced no spikes, but failed full-Winter sampled clearance. The two 80% direction candidates each failed 260 rows with 0.001087u maximum shortfall. The two full direction candidates each failed 261 rows with 0.001358u maximum shortfall. These residuals match the scale of P17f. Improved isolation did not resolve the local contact direction. No candidate reached the independent judge or stress replay. All 194 tests passed in both Python environments. Keep H9b.

## 2026-12-18 visual review and Blades T4 cache re-check

- **Gorget P18j owner visual verdict (`ws5_probe_20261218_185955_895_p22280/Gorget_P18j_NATIVE_SHADOW`).** In Outfit Studio, **PlusOn clipping was visually fixed**, matching the zero-penetration native shadow score. **Winter remained heavily stretched vertically** (smeared center panel, elongated vertical lower rivets, asymmetric left/right bottom points)—tolerable, not great. Cause: P18j only gated distortion as `<= H9b`, inheriting H9b’s stress-stage elongation (P7a showed 76% of Gorget’s Winter@1 `4.68u → 9.68u` worst-edge growth came from the first Winter and Plus calls). Visual review screenshot: `BodySlide_9aGi5R2ezo_b6a29104.png`. Keep H9b in production; prioritize upstream **P19** stress redistribution over downstream relative-to-H9b patches.
- **Blades T4 cache re-verified (`ws5_cached_20261218_211735_410_p19692`, source `ws5_probe_20261218_045409_016_p26192`).** `replay_bytes`, `native_metrics`, and all 27 guards passed with zero unrelated zap changes (`54.573s`, `527,585,280` bytes peak RSS). Control totals across 27 poses (`pre_stress → h9b_disk`):

| Measure | Pre-stress | H9b disk | Delta |
| --- | ---: | ---: | ---: |
| `pen_confirmed` | 5,525 | 1,249 | -4,276 |
| `pen_tris` | 14,320 | 4,064 | -10,256 |
| `body_poke` | 1,297 | 283 | -1,014 |
| `spike_verts` | 1,600 | 1,849 | +249 |
| `fold_tris` | 5,827 | 8,678 | +2,851 |
| `crush` | 508 | 411 | -97 |
| `smear` | 8,549 | 8,591 | +42 |
| `stretch_edges` | 16,600 | 17,525 | +925 |
| `mid_cross` | 640 | 2,092 | +1,452 |
| `float_n` | 2,017 | 2,278 | +261 |

  Worst `pen_max` regressions during stress included `Tier3:DevourmentBelly` (`0.458 → 1.838u`), `BustierXL@0.5` (`0.316 → 1.420u`), `BustierXL@0.4` (`0.253 → 1.055u`), `BustierXL@0.6` (`0.405 → 1.106u`), `BustierXL@0.9` (`0.730 → 1.364u`), and `BustierXL@1` (`0.891 → 1.483u`).
- **Ledger & workflow notes.** Branch confirmed as `solver`. `.dv_bench/experiments.jsonl` holds 27 native `ws5_probe_*` entries (entry 27, `ws5_probe_20261218_185955_895_p22280`, is the P18j native shadow pass logged under `WS5:A2-P11b-native-correction-trace` because the shadow script wraps `ws5_probe`; `ws5_cached_*` screens remain documented here). Owner requested **logs/JSON on disk and compact tables/summaries on console** for all future tests.

## P19a–P19c stress redistribution (4 shapes, cached)

`tools/ws5_stress_redistribution.py` verifies bitwise H9b wrapper parity before testing single-factor redistribution variants on the verified P16a replay caches (no production edits).

- **`P19a` (`uniform_w`, all calls):** pure `w / sum(w^2)` sharing (zero per-vertex `a_mat` switching).
- **`P19b` (`smooth_a8`, all calls):** H9b `a_mat` smoothed 8 passes (`0.5/0.5`) instead of 2 (`0.6/0.4`).
- **`P19c` (`uniform_w`, first `BustierXL` call only):** matches P12’s scope.

| Shape | `P19a` run / time | `pen_conf` | `pen_tris` | `body_poke` | `pen_max` | `spikes` | `folds` | `stretch_e` | `worst_edge` | `new_raw` / `tuck_w` / `t3_sup` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Blades T4 | `60.0s` (`calls 20→10`) | `-126` | `-285` | `+18` | `-0.059` | `-31` | `-510` | `-9` | `-0.465` (`0` reg) | `72 / 1337 / 4` |
| Gorget | `ws5_cached_20261218_234459_273_p32428`, `29.6s` | `-99` | `-193` | `-32` | `+0.009` | `+11` | `-10` | `-32` | `+0.465` (`22` reg) | `7 / 0 / 2` |
| Steel Breastplate | `ws5_cached_20261219_001521_192_p4616`, `39.2s` | `+29` | `-25` | `-329` | `+1.852` | `-26` | `-251` | `-145` | `-0.515` | `190 / 767 / 5` |
| Cloak-main | `ws5_cached_20261219_001914_673_p7592`, `31.4s` | `-43` (`0` reg) | `-134` (`0` reg) | `-71` (`0` reg) | `-0.009` (`0` reg) | `-1` | `-73` | `-29` | `-0.101` | `0 / 721 / 2` |

**Takeaway:** `P19a` improved `fold_tris` (**−844 total**), `pen_tris` (**−637**), and `stretch_edges` (**−215**) on **4/4 shapes**, while `P19b` barely moved either Blades (`folds -21`, `calls=20`) or Gorget (`folds -3`, `calls=20`). `P19c` on Blades got `-308` folds and `-119` `mid_cross` (`0` reg) but regressed `worst_edge_stretch` on all 27 poses (`+0.139`), confirming mixed `uniform_w`/`a_mat` across calls fights itself. Next: test `P19d` (`global_a_w`) and `P19e` (`uniform_w_global_pos`) to keep zero per-vertex switching while filtering out globally unaligned sliders that may cause Gorget’s `+0.465` stretch and Steel’s `+1.852` `pen_max`.

## P19a inspection and P19d–P19e stress redistribution (4 shapes, cached)

`tools/ws5_p19_inspect.py` localized the top `P19a` regressions:

- **Gorget (`worst_edge_stretch`):** `PlusOnBaphomet@0.1` crossed the `count_bad_edges` reporting floor (`0.000 → 3.403u`, `conf=0→0`, `spk=0→0`, `fold=0→0`); `PlusOnBaphomet@1` grew `7.253 → 8.224u`. `tier3_suppressed`: `['BVoreL', 'BVoreR']`. `slider_geom_reg`: `Breasts` (`smear`), `SSBBW UltKir body` (`smear`).
- **Steel (`pen_max`):** `Tier3:BVore` jumped **`6.605 → 8.457u`** (`conf 99 → 119`). `tier3_suppressed`: `['BVoreL', 'BVoreR', 'Giant belly (coldsteelj)', 'SSBBW WGBelly', 'Vore prey belly']`.
- **Cloak-main (`fold_tris`):** worst pose delta was only `+4` (`PlusOnBaphomet@0.3` `4→8`, `@0.5` `13→17`); `tier3_suppressed`: `['BVoreL', 'BVoreR']`.

Paired zero-switching runs (`P19d`: `global_a_w`; `P19e`: `uniform_w_global_pos`):

| Shape | Trial / run | `pen_conf` | `pen_tris` | `body_poke` | `pen_max` | `spikes` | `folds` | `mid_cross` | `stretch_e` | `worst_edge` | `new_raw` / `tuck_w` / `s_reg` / `t3_sup` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Blades T4 | `P19d` (`ws5_cached_20261219_011458_960_p38352`) | `-21` | `-11` | `-17` | `-0.004` | `-5` | `-476` | `-7` | `+46` | `+0.305` | `69 / 1324 / 2 / 4` |
| Blades T4 | `P19e` (`ws5_cached_20261219_011458_960_p38352`) | `-126` | `-281` | `+7` | `+0.024` | `-17` | `-105` | `-107` (`0` reg) | `-9` | `+0.015` | `21 / 1294 / 3 / 4` |
| Gorget | `P19d` (`ws5_cached_20261219_011737_283_p35416`) | `-11` | `-22` | `-6` | `+0.003` | `-2` | `-6` | `0` | `-7` | `-0.100` | `5 / 0 / 1 / 2` |
| Gorget | `P19e` (`ws5_cached_20261219_011737_283_p35416`) | `-93` | `-192` | `-36` | `+0.005` | `+22` | `+6` | `0` | `-8` | `+0.959` | `5 / 0 / 2 / 2` |
| Steel | `P19d` (`ws5_cached_20261219_011903_241_p29168`) | `+43` | `-12` | `-17` | `+0.044` | `-1` | `-58` | `0` | `+70` | `-1.338` | `214 / 555 / 9 / 5` |
| Steel | `P19e` (`ws5_cached_20261219_011903_241_p29168`) | `-11` | `-69` | `-136` | `+1.732` | `-261` | `-405` | `-19` | `-308` | `+0.551` | `154 / 703 / 8 / 5` |
| Cloak-main | `P19d` (`ws5_cached_20261219_012043_497_p31560`) | `-9` | `-36` | `-27` | `+0.009` | `-12` | `-52` | `0` | `0` | `-0.328` | `3 / 909 / 3 / 2` |
| Cloak-main | `P19e` (`ws5_cached_20261219_012043_497_p31560`) | `-33` (`0` reg) | `-108` (`0` reg) | `-61` (`0` reg) | `-0.005` (`0` reg) | `-19` (`0` reg) | `-30` | `0` | `-4` | `-0.593` | `0 / 851 / 2 / 2` |

**Takeaway:** `P19d` (`global_a_w`) kept peak stretch down on Gorget (`-0.100`), Steel (`-1.338`, `pen_max +0.044`), and Cloak (`-0.328`), with fewer spikes on all 4 shapes. `P19e` (`uniform_w_global_pos`) gave zero clearance/spike regressions on Cloak-main (`worst_edge -0.593`), massive distortion drops on Steel (`folds -405`, `spikes -261`, `stretch_e -308`), and `-107` `mid_cross` (`0` reg) on Blades, but still leaked `pen_max +1.732` on Steel and `+0.959` `worst_edge` on Gorget. Every trial still hit `tier3_suppressed` (`2–5` sliders) because `calibrate_stacked_stress_pose` allocates `residual_push` to `BVoreL`/`BVoreR`/belly Tier-3 sliders that `materialize()` discards. Next: `P19f` (`uniform_w`, `exclude_tier3=True`) and `P19g` (`global_a_w`, `exclude_tier3=True`).

## P19f–P19h Tier 3 context in stress redistribution

P19f and P19g excluded Tier 3 fields from calibration. `limit_pose_stretch` still received the original editable set, and both trials started their Tier 3 fields at pre-stress values. `materialize()` compares against the observed post-stress H9b values, so the suppression count alone cannot establish that calibration wrote a field. P19h repeats P19g with final H9b Tier 3 fields in the stack from the beginning and removes them from the writable set passed to both stages. Replay asserts that those fields survive through the end of recalibration.

| Shape | P19f/P19g cached run | Paired score differences vs P19a/P19d | P19h cached run | P19h wall time / peak RSS |
| --- | --- | --- | --- | --- |
| Blades T4 | `ws5_cached_20261219_015233_672_p20224` | Both changed scores on all 27 poses | `ws5_cached_20261219_031227_502_p23000` | 114.831s / 513.4 MiB |
| Gorget | `ws5_cached_20261219_015448_636_p38364` | Both matched all 27 poses | `ws5_cached_20261219_031154_718_p5964` | 51.455s / 395.4 MiB |
| Steel Breastplate | `ws5_cached_20261219_015608_572_p8432` | Both changed scores on all 27 poses | `ws5_cached_20261219_031205_510_p38712` | 71.377s / 445.8 MiB |
| Cloak-main | `ws5_cached_20261219_015738_971_p12296` | Both matched all 27 poses | `ws5_cached_20261219_031157_518_p36912` | 57.413s / 392.0 MiB |

All paired screens used the same manifest per shape and verified H9b bytes, wrapper parity and 27 cached Judge 1.4 scores. Steel `Tier3:BVore` depth grew from H9b `6.605u` and P19a `8.457u` to `8.761u` under P19f. P19f/P19g still suppressed three fields on Blades, five on Steel, and two each on Gorget and Cloak. P19h reduced that count to zero on every shape. All 27 P19h score rows matched P19g on Gorget and Cloak. On Blades, three continuous measures changed by at most `0.00000641u` and all integer scores matched. Steel changed across all 27 poses.

| Shape | P19h confirmed pen Δ | Body poke Δ | Spikes Δ | Folds Δ | Peak worst edge Δ | Per-pose blocker vs H9b |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Blades T4 | −20 | −12 | +5 | −466 | +0.358u | Full Winter `+17` confirmed pen, `+4` pokes, `+0.358u` worst edge |
| Gorget | −11 | −6 | −2 | −6 | −0.100u | Full Plus `+1` spike and `+0.216u` worst edge |
| Steel Breastplate | +31 | +101 | −261 | −589 | −1.564u | 16 confirmed-penetration and 18 body-poke regression poses, BVore depth `6.605 → 6.868u` |
| Cloak-main | −9 | −27 | −12 | −52 | −0.328u | One confirmed-penetration regression pose, five max-depth regression poses |

Counts are sums across poses and the edge column compares maxima across poses. P19h retained H9b on all four shapes. Pinning removed the Tier 3 field mismatch without resolving per-pose regressions, so no candidate advanced to native or visual review. Wall times include cache verification and the runs overlapped.

```powershell
$p19Sources = @(
    'ws5_probe_20261218_045409_016_p26192',
    'ws5_probe_20261218_051431_810_p6160',
    'ws5_probe_20261218_044147_721_p38608',
    'ws5_probe_20261218_050603_690_p21948'
)
foreach ($p19Source in $p19Sources) {
    python -X utf8 tools/ws5_cached.py $p19Source --verify-zaps --trials P19h
}
```

## P19i `region_w` anatomical-group redistribution (with pinned Tier 3)

`P19i` (`tools/ws5_stress_redistribution.py`, registered in `tools/ws5_cached.py`, unit test in `tests/test_ws5_stress_redistribution.py`) smoothly blends `uniform_w` (8 passes, `0.5/0.5`) strictly inside H9b’s existing `breast_fb`/`belly_fb`/`back_fb` groups with Tier 3 pinned at final H9b values (`exclude_tier3=True`, `pin_tier3=True`), avoiding any ID collision with local `P19h`.

| Shape | Run / time | `pen_conf` | `pen_tris` | `body_poke` | `pen_max` | `spikes` | `folds` | `mid_cross` | `stretch_e` | `worst_edge` | `new_raw` / `tuck_w` / `s_reg` / `t3_sup` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Blades T4 | `ws5_cached_20261219_131605_411_p22632`, `63.403s` | `+690` (`18`) | `+1109` (`17`) | `-4` (`11`) | `-0.030` (`18`) | `+49` (`13`) | `-657` (`2`) | `-1582` (`1`) | `-28` (`13`) | `-0.193` (`1`) | `1013 / 376 / 4 / 0` |
| Gorget | `ws5_cached_20261219_131731_598_p31860` | — | — | — | — | — | — | — | — | — | `ValueError: Replay would empty an existing disk block: BreastCenterBig` |
| Steel Breastplate | `ws5_cached_20261219_131810_622_p12052`, `37.39s` | `+100` (`22`) | `+51` (`13`) | `+26` (`15`) | `+0.275` (`16`) | `-267` (`5`) | `-322` (`3`) | `-21` (`3`) | `+67` (`19`) | `+2.673` (`19`) | `335 / 502 / 11 / 0` |

*(Cloak-main was not run in this batch; H9b stayed selected everywhere.)*

**P19 series conclusion (complete attribution, H9b retained):**
- `P19i` cut Blades T4 `mid_cross` from **`2,092 → 510`** (below pre-stress `640`) and `tucked_worse` from **`1,337 → 376`** (`3.6×` lower; Steel `797 → 502`), proving H9b’s `mid_cross` explosion and `uniform_w`’s tucked regressions both stem from cross-region slider leakage.
- However, H9b’s hardcoded 3-group slider list (`breast_fb`/`belly_fb`/`back_fb`) is too narrow: it dropped `BreastCenterBig` to empty on Gorget, pushed Blades T4 `pen_conf +690`, and regressed Steel `pen_conf +100` / `worst_edge +2.673`.
- Across all nine trials (`P19a–P19i`), every single-pass redistribution rule trades one failure mode for another. Close P19 as complete upstream attribution; retain H9b in production and focus next on Option 2 (locked-rim / H13 shadow ceiling) or Option 3 (P20 clean control & WS5 decision prep).

## 2026-12-19 H9b visual reference screenshots (`Gorget` and `Cloak-main`)

- **`Imperial Light Gorget` (H9b baseline):** `BodySlide_PoXrd8INkr_8040bb84.png` (**WinterOnBustier**) matches the earlier `P18j` Winter shot (`BodySlide_9aGi5R2ezo_b6a29104.png`) nearly 1:1 (smeared lower center panel, stretched rivets, asymmetric bottom tips), visually confirming the stretch is inherited from H9b. `BodySlide_i7EfmYEeJJ_98f6b931.png` (**PlusOnBaphomet**) shows the large lower-center triangular skin clip that `P18j` fixed.
- **`Imperial Light Cloak-main` (H9b baseline):** `BodySlide_kQTrtbVHKH_b7107bdc.png` (**PlusOnBaphomet**) shows a large lower-center arch skin clip (`44` confirmed / `141` pen tris / `51` poke in H9b, which `P16b6` dropped to `4` / `13` / `1`), plus a small pinhole on the front collar band and slight inner-neck rim/collar-tip kinks. `BodySlide_gihhOlcu0h_cb26db75.png` (**WinterOnBustier**) covers the lower center panel with heavy vertical stretching/pleating (elongated rivets) and a thin inner-neck rim seam. The `0.009–0.081u` Z-extremity hits from P16b7 are minor visually compared with the PlusOn chest arch, but still block `P18-pipeline`’s strict zero-hit target gate.

## P17i follow-up on the rejected Steel full-Winter candidates

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_044147_721_p38608 --verify-zaps --trials P17i --witness-report .dv_bench/runs/ws5_cached_20261218_195707_529_p23608/screening.json
```

Run `ws5_cached_20261219_031354_573_p33904` reproduced all six original attempts, with observation-only Judge 1.4 scoring added for the full-Winter failures. It verified 27 guard scores and H9b bytes, took 41.580s and peaked at 727,937,024 bytes. For the two 260-row failures (`0.001087u` peak shortfall), the full-Winter candidate changed penetrating triangles `284 → 283`, spike vertices `188 → 187`, and `pen_p99` `3.763425 → 3.766612–3.766948u`. The two 261-row attempts had the same spike and triangle changes and up to `+0.004027u` in `pen_p99`. The reported deltas cover the entire candidate pose. The exact sample gate rejected all four candidates before stress replay.

The cached Steel `3BBB` and `3BBB-NoBoobPhysics` pieces have 13,651 identical index-aligned vertex positions at rest and full Winter. After the saved zaps, they share 211 of the 8,750 and 5,106 active vertex indices, and only 3 of their 16,501 and 9,914 active triangle triples (`body_part_overlap.json`).

## P18 shadow pipeline consolidation

`P18-pipeline` verifies one capture, retains a clean H9b control early, generates P16b6 targets if needed, and runs the P18c–P18j recipe. P18c includes the P18b clearance fit. The existing stage seed choices and decoded pose checks are retained. Each stage retains its report, OSD artifacts and verbose log under `P18-pipeline/<stage>` in the cache run. A missing complete target set, unsupported slider direction or failed stage returns an H9b fallback. A candidate must pass all 27 relative guards and the WS3-derived `4.0u` absolute `worst_edge_stretch` limit. The native validator reads the shape from the capture, verifies the candidate OSD digest for pipeline reports and reapplies the absolute limit after reload. The archived P18j format remains readable for reproducing its original validation.

```powershell
# Generate targets and screen the shared fit in one cached run.
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_050603_690_p21948 --verify-zaps --trials P18-pipeline

# Reuse the archived positive control targets to compare the fit stages.
python -X utf8 tools/ws5_cached.py ws5_probe_20261218_051431_810_p6160 --verify-zaps --trials P18-pipeline --target-report .dv_bench/runs/ws5_cached_20261218_163740_635_p22848/screening.json
```

Automatic target generation on the other three verified caches preserved H9b. The generated target arrays and every P16b6 pose report matched the archived screens exactly. Each stopped at `no_complete_target_set` before shared fitting.

| Shape | Pipeline cache run | Wall time | Peak working set |
| --- | --- | ---: | ---: |
| Cloak-main | `ws5_cached_20261219_034508_850_p20088` | 58.180s | 392.2 MiB |
| Steel Breastplate | `ws5_cached_20261219_034701_981_p20168` | 65.440s | 440.1 MiB |
| Blades T4 | `ws5_cached_20261219_034727_373_p23064` | 120.291s | 504.8 MiB |

**Gorget** (`ws5_cached_20261219_034506_360_p31552`) reproduced all eight stage selections, per-pose reports and OSD bytes against archived P18c–P18j. The final fit matched the historical 27/27 relative pass and selected smear strength `0.25`. Fourteen guards exceeded the new absolute stretch limit, with a maximum of `6.229607u` at full Winter and `4.827079u` at full Plus. The pipeline selected H9b and published no native candidate. The run took 496.416s including cache verification and peaked at 588,206,080 bytes. The archived P18j report passed the generalized validator's read-only preflight.

The four available replay caches do not include the Queen Marika visual control or a WS3 `fixable` case. The owner can capture both before P20. The visual label supports choosing the Queen garment for the control. Cache scoring determines whether it is clean across all 27 poses.

```powershell
python -X utf8 tools/ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp 'Queen Marika CBBE 3BA' --probe-sliderset "[Odd] Queen Marika's Dress (UniBoob) CBBE 3BA" --probe-shape 'QueenMarika_Dress_ClothInside'
python -X utf8 tools/ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp 'Bikini Rep-Imp Med Armor(3BA).osp' --probe-sliderset 'Bikini Replacer (TEWOBA) - Imperial Medium Armor (3BA)' --probe-shape 'Cloak-upper'
```

## P20 entry controls on Queen Marika and Imperial Medium Cloak-upper

Both owner captures replayed H9b bytes and reproduced all 27 native-body Judge 1.4 scores. The P18 pipeline found zero of eight passing targets on each shape and retained H9b at `no_complete_target_set`.

| Shape | Owner capture | Cached pipeline | Wall time / peak working set |
| --- | --- | --- | --- |
| Queen Marika ClothInside | `ws5_probe_20261219_035432_243_p18572` | `ws5_cached_20261219_040059_467_p23852` | 112.138s / 477.7 MiB |
| Imperial Medium Cloak-upper | `ws5_probe_20261219_035744_699_p27312` | `ws5_cached_20261219_040011_904_p8792` | 8.518s / 332.0 MiB |

**Queen Marika ClothInside.** The standalone WS5 judge reports confirmed penetration and body poke at all 27 H9b poses. Full Winter had 439 confirmed vertices and 116 body pokes. Full Plus had 385 and 134. Peak worst-edge stretch was `25.267u` at `Tier3:DevourmentBelly`. The mesh and swept-delta hashes and all 22 shared weight rows match the older H9b canary (`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`), which reported clean Tier 1 and Tier 2 sweeps. Switching only the body context to the Bench-style zapped reference on the cached poses still recorded penetration and pokes on all 27. The cached reference normal test classifies 97.3% of the cloth vertices as inward-facing. Bench supplies neighboring cloth coordinates to the rest oracle and can exclude covered inward-facing linings. The WS5 capture scores one cloth shape and lacks the neighboring cloth coordinates, so this check could not verify the outer-layer coverage threshold. Keep the visual label and use a different shape for the standalone clean control. See `body_context_comparison.json` in the Queen Marika cached run.

**Imperial Medium Cloak-upper.** The WS3 `fixable` result allowed an unconstrained outward push of `0.210u` at Full Winter and `0.353u` at Full Plus. The protected P16b6 targets still had five confirmed vertices and eight penetrating triangles at Full Winter and four confirmed vertices and seven triangles at Full Plus, with zero body pokes and spikes. P16b7 (`ws5_cached_20261219_040056_904_p23608`, 7.905s) found every confirmed endpoint vertex locked by the Z-extremity rule, one also by normal alignment, with zero movable two-ring support. Depths were `0.015–0.097u` at Full Winter and `0.027–0.073u` at Full Plus. All three neighbor attempts reproduced the same scores and made zero local movement. This records the limit of the current locked solve on the two endpoints. Keep the WS3 classification and H9b fallback.

**Next clean-control candidate.** Nordic Carved `S2` had zero confirmed penetrations, penetrating triangles, body pokes and spikes over all 22 stacked poses in the historical H9b Judge 1.4 canary. Capture it to verify the current 27-pose WS5 panel.

The first `S2` capture (`ws5_probe_20261219_041419_189_p22032`) stopped at shape selection. The normalized substring `s2` matches `Abs 2 main`, `Abs 2 strap`, `Tas 2`, and `S2`. The opt-in `--probe-shape-exact` requires a full normalized shape or target name match. The replay readers accept the explicitly identified selector-only source change for earlier captures and still check replay bytes and all 27 guard scores. Cloak-upper cached control `ws5_cached_20261219_042553_206_p34804` and archived Gorget native preflight both passed after the change.

```powershell
python -X utf8 tools/ws5_probe.py --expect-engine 5bd0c1 --native-correction-trace --capture-replay-cache --probe-osp 'Bikini Rep-Nordic Carved(3BA).osp' --probe-sliderset 'Bikini Replacer - Nordic Carved Armor (3BA)' --probe-shape 'S2' --probe-shape-exact
```

## Nordic Carved S2 control and passing-target retention

Owner capture `ws5_probe_20261219_042704_533_p34156` reproduced H9b bytes and all 27 guard scores. Every guard except `Tier3:BVore` had zero confirmed penetration, penetrating triangles, body poke and spikes. Peak reported worst-edge stretch was `0.0u`. Initial pipeline run `ws5_cached_20261219_043500_852_p28392` passed only four of eight independent targets because target generation added folds, crush or smear to four contact-clean anchors. Full Winter changed from 7 to 15 folds, 1 to 4 crushed faces and 12 to 23 smeared faces.

Hypothesis: an H9b pose that already passes the relative pose checks and the pipeline's `4.0u` stretch limit should serve as its own independent target. The consolidated pipeline now reuses those posed coordinates directly. The separately invoked P16b6 experiment keeps its historical candidate recipe. Run `ws5_cached_20261219_043606_597_p22032` verified the same capture, retained 26 exact H9b pose arrays and reached all 27 guards, with target generation taking 2.167s. `Tier3:BVore` alone still failed with two confirmed vertices and four penetrating triangles. Both witnesses had `0.045429u` depth. Vertex 43 was locked by the normal-alignment guard and vertex 199 was its seam partner. The coupled target preserved both coordinates and the pipeline kept H9b before shared fitting. See `bvore_contact_audit.json` in the second cached run.

The repeat Cloak-upper run `ws5_cached_20261219_043737_270_p34832` matched all eight previous target arrays and pose reports. Use S2 as the stacked-pose control with a recorded Tier 3 defect. The full 27-pose clean-control gate remains pending.

## H13 (`P21a`) single-clause `cannot_push` relaxation shadow test

`tools/ws5_rim_unlock.py` (with `context=None` hook on `tools/ws5_feasibility.py:run`, registered in `tools/ws5_cached.py`, unit tests in `tests/test_ws5_rim_unlock.py`, `5/5 OK` in `0.009s`) tests relaxing **only one** `cannot_push` clause (`P21a-zext` for `z_extremity`; `P21a-norm` for `normal_alignment`) while keeping all other `cannot_push` clauses, `rim`, `knot`, `ribbon`, `bridge`, `charm`, `zap`, `inactive`, `tucked`, seam/tube coupling, and `MAX_MOVE`/`MAX_RMS` intact. All three runs passed `--verify-zaps` and retained H9b (`no_complete_target_set`).

| Shape | Run / trial / time | Unlocked | `passed` | `pen_conf` (H9b→Trial) | `pen_tris` | `poke` / `spk` / `fold` | Motion (`moved` / `peak` / `rms`) | `peak_worst_edge` (`over_4.0`) | `still_locked_by` |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- | --- |
| Cloak-main | `ws5_cached_20261219_140056_758_p19648`, `P21a-zext`, `30.88s` | `384/399` (`sole=384`) | `0/8` | `152→12` (`-140`) | `480→44` (`-436`) | `115→0` / `12→0` / `195→22` | `384` / `0.4131u` / `0.0683u` | `7.3487u` (`5`) | `z_extremity:12, tucked:12` |
| Cloak-upper | `ws5_cached_20261219_140602_129_p29644`, `P21a-zext`, `3.906s` | `39/147` (`sole=39`) | `0/8` | `40→40` (`+0`) | `65→65` | `0→0` / `0→0` / `65→65` | `39` / `0.7328u` / `0.2892u` | `0.0000u` (`0`) | `z_extremity:40, tucked:40, normal_alignment:7` |
| Nordic Carved S2 | `ws5_cached_20261219_142728_291_p29536`, `P21a-norm`, `2.437s` | `299/238` (`sole=150`) | `26/27` | `2→2` (`+0`) | `4→4` | `0→0` / `0→0` / `120→120` | `259` / `1.6020u` / `0.0539u` | `0.0000u` (`0`) | `tucked:2, normal_alignment:1` |

**Finding (H13 disproved on 3/3 shapes; `tucked` mismatch exposed):**
- **100% of remaining hits on all three shapes are locked by `tucked`** (`12/12` on Cloak-main, `40/40` on Cloak-upper, `2/2` on S2 `Tier3:BVore`). Neither `z_extremity` nor `normal_alignment` was the sole blocker.
- **Root-cause mismatch identified in code:** `Metrics.build_rest_oracle` (`bench/Metrics.py:712–713`) sets `vert_ok` using native `rest` at the **vertex only** (`>= -0.05u`, `DEFAULT_EPS_REST = 0.05`), whereas `ws5_feasibility.pose_context` (`tools/ws5_feasibility.py:178–182`) locks a vertex as `tucked` if `< -0.05u` on **`rest` OR `ref`** across **vertex, dense triangle grid (`spacing=0.75`), edge midpoints, or centroids**.
- Next diagnostic: `tools/ws5_tucked_audit.py` (read-only) decomposes those `12`, `40`, and `2` tucked witnesses into `rest_vert`, `rest_tri_bleed`, `ref_vert`, and `ref_tri_bleed`.

### `ws5_tucked_audit.py` decomposition (54/54 hits = `rest_tri_bleed` + `ref_tri_bleed`)

| Shape | `tucked_hits` (`unique_verts`) | `rest_vert` | `ref_vert` | `rest_tri_bleed` | `ref_tri_bleed` | Witness range (`restV` / `restTri`) |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Cloak-main (`ws5_cached_20261219_140056_758_p19648`) | `12` (`3`: v162, v164, v165) | `0` | `0` | `12` | `12` | `-0.0043..-0.0307u` / `-0.0737..-0.0815u` |
| Cloak-upper (`ws5_cached_20261219_140602_129_p29644`) | `40` (`6`: v35, v37, v102, v108, v114, v186) | `0` | `0` | `40` | `40` | `-0.0029..-0.0498u` / `-0.1459..-0.7504u` |
| Nordic Carved S2 (`ws5_cached_20261219_142728_291_p29536`) | `2` (`2`: v43, v199) | `0` | `0` | `2` | `2` | `-0.0480u` / `-0.0965..-0.1116u` |

**Conclusion:**
- **`rest` and `ref` agree on 100% of witnesses** (`0` `rest_vert`, `0` `ref_vert`). It is **not** a `ref`-vs-`rest` body mismatch.
- Every single blocked witness sits just outside the Judge's `-0.0500u` corner threshold (`restV` down to **`-0.0498u`** on Cloak-upper and **`-0.0480u`** on S2—just `0.002u` shy!) while sharing a triangle whose interior/midpoint dips **`-0.0737u` to `-0.7504u`** inside the body at rest.
- Because `ws5_feasibility.pose_context` locks **all corners** of tucked triangles while Judge `1.4` (`build_rest_oracle`) exempts **only vertex corners** `< -0.05u`, those `3` / `6` / `2` vertices are **permanently unmovable by the solver and permanently penalized by the Judge**.
- **Design decision pending owner approval:** (a) keep Judge `1.4` frozen and exclude/tolerate `rest_tri_bleed`-locked corners as a documented unfixable floor in the WS5 target gate (allowing `P18-pipeline` to fix the giant PlusOn arch on `Cloak-main` and `S2` to act as a `27/27` control), (b) test a **versioned Judge `1.5`** with triangle-consistent `vert_ok`, or (c) relax only **non-`rest_vert`** `rest_tri_bleed` corners (shadow test; risky on Cloak-upper's `-0.75u` seams).

### Cache-safe Bucket 1 audit fixes (2026-12-19)

- **`bench/Report.py:693–694`** (`tests/test_reporting.py` **`8/8 OK`**): fixed `classify_change_detailed` so `any_reg=True` + `sweep_reg=False` + `sweep_imp=True` returns `("mixed", True)` instead of `("worse", True)`.
- **`SolverV2.py:106`** (`tests/test_solver_v2.py`, `py_compile` passed; run on Windows for `numpy`): rejected `bool` values for `max_sweeps`.
- Intentionally **held back** to preserve all 6 replay caches (`tools/ws5_replay_cache.py:80`) and `engine_hash` `5bd0c1`: `MorphEngine.py` (`read_osd`/`write_osd`), `Converter.py` (`--rerun` containment / preset fallbacks), `Common.py` (`clean_path_arg`).

## P21b strict `rest_tri_bleed` floor gate (Judge `1.4` frozen)

`tools/ws5_floor_gate.py` (unit tests `tests/test_ws5_floor_gate.py`, passed on Windows; `floor_fn=None` hook on `tools/ws5_feasibility.py:run`, registered in `tools/ws5_cached.py`) keeps Judge `1.4` untouched and `rest_tri_bleed` vertices strictly locked to H9b disk. A pose passes only with zero non-floor confirmed vertices, zero non-floor penetrating triangle centroids, zero `body_poke`, zero `spike_verts`, `pen_tris <= base` (`0` if no floor hit), zero regressions on other Judge metrics, and `rms <= 0.75`.

| Shape | Run / trial / time | `bleed_lock` | `passed` (`h9b_kept`) | `pen_conf` (H9b→Target) | `pen_tris` | `poke` / `spk` / `fold` | Floor (`bleed` / `nf_v` / `nf_tri`) | `peak_worst_edge` (`over_4.0`) |
| --- | --- | ---: | ---: | --- | --- | --- | --- | --- |
| Cloak-upper | `ws5_cached_20261219_152805_509_p31468`, `P21b-locked`, `2.351s` | `46` | **`27/27`** (`27`) | `135→135` | `218→218` | `0→0` / `0→0` / `164→164` | `135 / 0 / 0` | `0.0000u` (`0`) |
| Nordic Carved S2 | `ws5_cached_20261219_152820_269_p27224`, `P21b-locked`, `4.377s` | `18` | **`27/27`** (`27`) | `2→2` | `4→4` | `0→0` / `0→0` / `120→120` | `2 / 0 / 0` | `0.0000u` (`0`) |
| Cloak-main | `ws5_cached_20261219_153133_602_p14004`, `P21b-zext`, `38.68s` | `25` | `4/8` (`0`) | `152→12` (`-140`) | `480→44` (`-436`) | `115→0` / `12→0` / `195→22` | `12 / 0 / 0` | `7.3487u` (`5`) |

- **Two verified `27/27` floor-clean controls established:** `Cloak-upper` and `Nordic Carved S2` both pass **27/27 byte-identical to H9b** under baseline locks with zero non-floor vertex/triangle hits and `0.0000u` stretch.
- **Cloak-main (`P21b-zext`) jumped `0/8 → 4/8`** with **`non_floor_v=0`, `non_floor_tri=0`, `body_poke=0`, `spike_verts=0`**, and `-173` folds across all 8 anchors. `tools/ws5_show_failures.py` revealed **all 4 remaining anchors failed only on `1–4` extra `float_n` vertices**: `PlusOnBaphomet@1` (`float_n 0→1`), `WinterOnBustierExact@1` (`0→2`), `BustierXL@0.5` (`0→2`), `BustierXL@0` (`1→5`).

### `P21c-zext` targeted `float_n` pullback (`Cloak-main`, all 27 poses)

Run `ws5_cached_20261219_184702_422_p34160` (`186.095s`, `stop_on_anchor_fail=False`, bounded `float_n` tether/1-ring pullback toward H9b disk in `tools/ws5_floor_gate.py`):
- **`passed=19/27`** (up from `0/8` → `4/8`), `float_repaired=5` including **`PlusOnBaphomet@1`** (`BodySlide_kQTrtbVHKH_b7107bdc.png` giant arch pose), `BustierXL@0`, `BustierXL@0.1`, `BustierXL@0.2`.
- Across **all 27 poses**: `pen_confirmed 365→38` (`-327`, **100% locked `rest_tri_bleed`**, **`non_floor_v=0`**), `pen_tris 1163→141` (`-1022`, **`non_floor_tri=0`**), **`body_poke 244→0`**, **`spike_verts 35→0`**, **`fold_tris 563→58` (`-505`, `-89.7%`)**.
- Stretch remains inherited from H9b (`peak_worst_edge=7.3487u`, `over_4.0=16`).
- Remaining 8 failing poses: `WinterOnBustierExact@1`, `BustierXL@0.5`, `BustierXL@0.4`, `BustierXL@0.6`, `BustierXL@0.7`, `BustierXL@0.8`, `Tier3:DevourmentBelly` (all **`float_n 0→2`**), and `Tier3:BVore` (`pen_p99 0.04701→0.04763`, `+0.00062u`).

### `P21d-zext` exact inward-normal `float_n` pullback (`Cloak-main`, all 27 poses)

Reused `P21c-zext` (`ws5_cached_20261219_184702_422_p34160`) targets (`ws5_cached_20261219_204759_168_p29728`, `42.026s`):
- **`passed=26/27`** — **`float_repaired=7/7`** (every single `float_n(0→2)` pose cleared strictly!).
- Across **all 27 poses**: `pen_confirmed 365→38` (`-327`, **100% locked `rest_tri_bleed`**, **`non_floor_v=0`**), `pen_tris 1163→141` (`-1022`, **`non_floor_tri=0`**), **`body_poke 244→0`**, **`spike_verts 35→0`**, **`fold_tris 563→58` (`-505`, `-89.7%`)**.
- Stretch remains inherited from H9b (`peak_worst_edge=7.3487u`, `over_4.0=16`).
- **Sole remaining pose out of 27:** `Tier3:BVore` (`pen_p99 0.04701→0.04763`, `+0.00062u`).

### `P21e-zext` shared-slider clearance fit (`Cloak-main`, `ws5_cached_20261219_210636_255_p33688`, `46.309s`)

Fit `44` eligible authored sliders (`rank=5`, `pin=("BustierXL@0",)`) to all 27 `P21d-zext` targets under `z_extremity`-relaxed context and strict `rest_tri_bleed` floor gate (`p21e_clearance.osd`, `sha=f7f2a6d824fc`):
- **`passed=13/27`** on the first `fit_clearance` pass alone (no witness/strain/contact/smear stages yet).
- Across **all 27 poses**: `pen_confirmed 365→89` (`-276`, `rest_tri_bleed=38`, `non_floor_v=51`), `pen_tris 1163→335` (`-828`, `non_floor_tri=105`), `body_poke 244→42` (`-202`), **`spike_verts 35→0`**, **`fold_tris 563→144` (`-419`, `-74.4%`)**.
- **`WinterOnBustierExact@1`**: `conf 4→2` (floor only), `poke 2→0`, `spk 4→0`, `fold 37→11`, `ws=6.35u`.
- **`PlusOnBaphomet@1`**: `conf 44→35`, `poke 51→26`, `spk 0→0`, `fold 24→7`, `ws=5.92u`.
- Stretch remains inherited (`stretch_over_4.0=19`). Next: **`P21f-zext`** (`P18c`-style witness push on `PlusOnBaphomet@1`).

### `P21f-zext` witness push on `PlusOnBaphomet@1` (`Cloak-main`, `ws5_cached_20261219_215059_442_p25684`, `106.601s`)

Applied `P18c`-style `witness_direction`/`witness_shift` on `PlusOnBaphomet@1` (`steps 1, 2, 4, 8`) on top of `P21e-zext` (`p21f_witness_4.osd`, `sha=ffa0cc907071`, `selected=step_4`, `fields=44`, `rank=5`, `bleed_lock=25`). `tests/test_solver_v2.py` also confirmed passing on Windows (`test fine`).
- **`passed=16/27`** (up from `13/27`). Step plateau: `s1:p=15,pl=14/11,nf=15,spk=0 | s2:p=16,pl=3/7,nf=4,spk=0 | s4:p=16,pl=1/4,nf=2,spk=0 | s8:p=16,pl=1/4,nf=2,spk=0`.
- **`PlusOnBaphomet@1`** (`BodySlide_kQTrtbVHKH_b7107bdc.png` giant chest-arch pose): **`conf 44→1`**, **`poke 51→4`**, `spk 0→0`, `fold 24→7`, `ws=5.89u`.
- **`WinterOnBustierExact@1`**: **`conf 4→2`** (floor only), **`poke 2→0`**, **`spk 4→0`**, `fold 37→11`, `ws=6.35u`.
- Across **all 27 poses**: `pen_confirmed 365→40` (`-325`; `rest_tri_bleed=38`, **`non_floor_v=2`**), `pen_tris 1163→156` (`-1007`, **`non_floor_tri=0`**), **`body_poke 244→4` (`-240`)**, **`spike_verts 35→0`**, **`fold_tris 563→144` (`-419`, `-74.4%`)**, `stretch_over_4.0=19`.
- **Exact 11 remaining failures (`ws5_show_failures.py`):**
  - `BustierXL@0` (`rms=0.000`): `pen_confirmed_nonfloor` — pinned to H9b disk, so **both `non_floor_v=2` hits come from unmoved H9b `BustierXL@0` (0 non-floor hits across all 26 unpinned poses)**.
  - `PlusOnBaphomet@1` (`rms=0.497`): `body_poke(51→4)` only (`0` non-floor hits, `0` spikes).
  - `BustierXL@0.2–0.8` + `WinterOnBustierExact@1` (8 poses): `float_n(0→1)` or `float_n(0→2)` only.
  - `Tier3:BVore` (`rms=0.293`): `pen_p99(0.04701→0.04763)` (`+0.00062u`, same as `P21c`/`P21d`).
- **Owner Outfit Studio preview (`Cloak-main_P21f_PREVIEW_SHADOW`, visual clearance proof only — NOT production):**
  - **Winter (`BodySlide_Tm5ZVDW2xD_6b28e29c.png`, `WinterOnBustierExact@1`):** Entire chest fan is clean with zero visible skin poke on the lobes; thin inner-neck rim line and vertical lobe stretch remain (inherited from H9b).
  - **PlusOn (`BodySlide_Dcoub50Qhb_301ce0ea.png`, `PlusOnBaphomet@1`):** **Giant lower-center inverted-U chest arch (`BodySlide_kQTrtbVHKH_b7107bdc.png`) is completely eliminated.** Only **tiny pinpoint skin specks/slivers** remain near the lower-center petals between the rivets (matching `body_poke=4`), plus a small dark crease/slit on the right upper collar band and the thin inner-neck rim line.
- **Closure decision:** Both Gorget (`P18j`) and Cloak-main (`P21f-zext`) visually confirm authored-slider clearance works. No further `Cloak-main` polish planned (chasing 8 tiny `float_n` poses in `rank=5` risks overfitting a preview-only shape with inherited `>4.0u` stretch).

## P22 upstream stress-stretch audit (cache-safe shadow plan)

Read-only inspection of the three `calibrate_stacked_stress_pose` spots in `MorphEngine.py` plus `Converter.py:1045–1085` (zero edits to production/cache-hashed files):
1. **`MorphEngine.py:2695–2697`:** `tube_couples` filters by `knot_exempt` only (misses `bridge_exempt` and `wrap_exempt`), and lines `2748–2752` apply a one-pass overwrite when `c_out` norm exceeds `c_in`.
2. **`MorphEngine.py:2744–2746`:** `np.clip(delta_add, -lim, lim)` clamps per XYZ axis (shearing diagonal pushes) with a step cliff at `w = 0.50` (`0.499` caps at `4.0u`/axis; `0.500` uncapped).
3. **`MorphEngine.py:2783–2801` + `Converter.py:1045–1085`:** `has_c` (`2786`) sums correctly to `dx_fix`; `no_c` (`2787–2788`) applies unsmoothed `dx_fix * w / w_sq_sum`. `limit_delta_stretch` (`2799–2800`) caps one slider at a time (`eff_ratio = 3.6×`, `min_delta = 2.5u`). In `Converter.py:1045–1085`, `limit_pose_stretch` runs after stress with **`max_edge_add=6.0`, `min_len=4.5`**, then re-runs `run_stress_rounds` with **no final pose-stretch cap**.

**Hypothesis `P22a` (single factor, shadow-only via `tools/ws5_stretch_cap.py`):** Replay H9b calibration identically (verified bitwise against `capture["legacy"]`), then apply one final `limit_pose_stretch(..., max_edge_add=4.0)` pass (same `pose_stretch_ratio`, `iters=16`, `min_len=4.5`, `min_dev=2.5`, Tier 3 pinned) to measure whether capping stacked edges at `4.0u` eliminates `stretch_over_4.0` without regressing clearance (`pen_confirmed`, `body_poke`, `spike_verts`, `fold_tris`). Follow-up candidate `P22b`: isotropic norm cap at `MorphEngine.py:2744–2746`.

### `P22a` results — REJECTED (4/4 shapes `less_distortion_more_clip`, retain H9b)

| Shape | Cached Run (`time`) | Touched | `pen_conf` (Δ) | `body_poke` (Δ) | `pen_max` (Δ) | `spike_verts` (Δ) | `fold_tris` (Δ) | `worst_edge` (Δ) | `over_4.0` | `new_raw` / `tucked_worse` |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Cloak-main | `ws5_cached_20261219_225541_019_p38036` (`25.938s`) | `5sl/1c` | `365→365` (`+0`) | `244→247` (`+3`) | `1.077→1.097` (`+0.020`) | `35→11` (`-24`) | `563→513` (`-50`) | `12.366→10.849` (`-1.517`) | `25→24` | `1` / `0` |
| Gorget | `ws5_cached_20261219_225630_244_p21260` (`22.712s`) | `5sl/1c` | `465→467` (`+2`) | `152→152` (`+0`) | `1.083→1.115` (`+0.032`) | `37→24` (`-13`) | `308→307` (`-1`) | `9.801→9.801` (`+0.000`) | `21→21` | `2` / `0` |
| Blades T4 | `ws5_cached_20261219_225747_259_p26876` (`54.398s`) | `5sl/1c` | `1249→1251` (`+2`) | `283→283` (`+0`) | `2.258→2.258` (`+0.000`) | `1849→1761` (`-88`) | `8678→8457` (`-221`) | `12.376→11.568` (`-0.808`) | `26→25` | `2` / `0` |
| Steel | `ws5_cached_20261219_225915_098_p27172` (`30.491s`) | `19sl/5c` | `738→2216` (`+1478`) | `2668→19669` (`+17001`) | `6.605→10.089` (`+3.483`) | `2553→836` (`-1717`) | `3027→2563` (`-464`) | `25.530→20.009` (`-5.521`) | `27→27` | `1684` / `492` |

- **Finding:** Blindly tightening `limit_pose_stretch(max_edge_add=4.0)` after stress cuts spikes/folds on all 4 shapes, **but collapses Steel (`body_poke +17,001`, 27/27 poses regressed, `tucked_worse=492`)** because it shrinks edges inward without body-clearance checks — and leaves `over_4.0` at `24/27`, `21/27`, `25/27`, `27/27` (with Gorget `worst_edge` unchanged at `9.801u`, and `Cloak-main` adding `+37` `stretch_edges`). **Reject `P22a`; retain H9b.**
- **Next hypothesis (`P22b`):** Replace axis-wise `np.clip(delta_add, -lim, lim)` at `MorphEngine.py:2744–2746` with isotropic Euclidean norm capping (`min(1.0, lim / ||delta_add||)`, same `lim`, zero vector shear) inside `tools/ws5_stress_redistribution.py` (`mode="h9b"`, bitwise H9b parity checked first).

### `P22b` results — NO-OP (`changed=0` on 4/4 shapes, retain H9b)

| Shape | Cached Run (`time`) | `calls` | `changed` | `Delta` (all 9 metrics) |
| --- | --- | ---: | ---: | --- |
| Cloak-main | `ws5_cached_20261219_230551_629_p20976` (`29.826s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Gorget | `ws5_cached_20261219_230643_646_p13488` (`26.336s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Blades T4 | `ws5_cached_20261219_230809_234_p38204` (`70.134s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Steel | `ws5_cached_20261219_230951_933_p9256` (`37.965s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |

- **Finding:** `MorphEngine.py:2744–2746` axis-wise clipping never triggered any difference on any of the 4 shapes (`changed=0`, bitwise identical to H9b). It is **not** a contributor to inherited stretch, folds, or clipping on these shapes. *(Keep the isotropic norm cap as a clean low-priority hardening item if `MorphEngine.py` is ever touched.)*
- **Next hypothesis (`P22c`):** Filter `tube_couples` by `bridge_exempt` and `wrap_exempt` in addition to `knot_exempt` (`MorphEngine.py:2695–2697`) inside `tools/ws5_stress_redistribution.py` (`mode="h9b"`).

### `P22c` results — NO-OP (`changed=0` on 4/4 shapes, retain H9b)

| Shape | Cached Run (`time`) | `calls` | `changed` | `Delta` (all 9 metrics) |
| --- | --- | ---: | ---: | --- |
| Cloak-main | `ws5_cached_20261219_233314_093_p32452` (`28.772s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Gorget | `ws5_cached_20261219_233404_976_p17836` (`25.653s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Blades T4 | `ws5_cached_20261219_233522_516_p37680` (`63.180s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |
| Steel | `ws5_cached_20261219_233657_607_p24904` (`36.893s`) | `20` | `0` | `+0` / `+0.000` (`new_raw=0`, `tucked_worse=0`) |

- **P22 audit takeaway:** Neither the `w < 0.50` axis-wise clip (`P22b`) nor missing `bridge_exempt`/`wrap_exempt` filtering on `tube_couples` (`P22c`) altered any output on the 4 test shapes (`changed=0`, bitwise identical to H9b). Blindly capping stacked pose stretch at `max_edge_add=4.0` (`P22a`) collapsed Steel (`body_poke +17,001`). **Retain H9b** and treat those three `MorphEngine.py` items as low-priority hygiene fixes to bundle only when a cache re-capture is already scheduled.

## Foundation Batch — Bucket 1 safety fixes + `P22b`/`P22c` hygiene (Judge `1.4` frozen)

Applied all deferred cache-locked Bucket 1 safety fixes and the two proven no-op `MorphEngine.py` hygiene fixes while keeping **`bench/Metrics.py` Judge `1.4` completely untouched** for historical comparability:
- **`Common.py:31–41` (`clean_path_arg`):** Preserves Windows drive roots (`D:\`, `C:/`), POSIX root (`/`), and bare `D:` instead of stripping to `D:` or `""`. Covered by `tests/test_common.py`.
- **`MorphEngine.py:80–139` (`read_osd` / `write_osd`):** Rejects truncated headers/names/counts/payloads on read; handles bare filenames (`parent` guard), rejects `>255`-byte UTF-8 names, malformed `(indices, deltas)` shapes, `>65535` counts, and out-of-range uint16 indices on write.
- **`MorphEngine.py` hygiene (`P22b` + `P22c`):** Replaced axis-wise `np.clip` at `w < 0.50` with isotropic Euclidean norm cap (same `lim`, zero shear) and filtered `tube_couples` by `bridge_exempt` and `wrap_exempt` alongside `knot_exempt`. Both were verified `changed=0` on 4/4 shapes in `P22b`/`P22c`.
- **`Converter.py:260–268, 360–365, 2037–2060`:** Explicit warnings when requested `preset_name` falls back to `presets[0]` or `skip_negative_small` would empty all targets; `--rerun` now resolves and enforces strict `SCRIPT_DIR` containment (with `commonpath` cross-drive guard, `.py` + `isfile` check, `argv` string-list check, and bare-name-only `tools/`/`bench/` fallback).
- **Note:** Editing `Common.py`, `MorphEngine.py`, and `Converter.py` intentionally invalidates the 6 prior replay caches (`tools/ws5_replay_cache.py:80`). Windows `engine_hash` is now **`f77997`** (prior `5bd0c127821a`). Full Windows suite ran `219/220` OK (`1.950s`); sole error was stale `fake_shadow_factory` signature in `tests/test_ws5_stress_redistribution.py:207`, now fixed (`py_compile` passed; re-run pending). Owner confirmed all replay caches have been refreshed on `f77997` (Astra also verified `220/220` unit tests passing).

## P23 read-only binding-motion discontinuity audit (Astra #1 priority)

Per Astra's review after `e5db56c` (recommending damage-prevention diagnostics before further downstream solver tuning), `tools/ws5_binding_audit.py` inspects the refreshed `f77997` replay caches read-only (zero engine edits, zero cache invalidation) to measure:
- What % of H9b spike vertices coincide with binding-induced motion discontinuities (`bind_tri` / `bind_knn` edge jump, disjoint bound triangles, or `armor_zone` crossings).
- First pipeline stage crossing `SPIKE_MIN_LEN`/`SPIKE_MIN_RATIO` on each spike vertex's worst incident edge (`bind_tri` → `bind_knn` → `pre_stress` → `stress_introduced`).
- Enrichment ratio of median `bind_tri` edge jump on spike vs clean edges.

**Six-shape results on `f77997`.** Counts sum occurrences over 27 signed guards per shape. The binding columns check the worst disk edge at each disk spike vertex against two binding estimates. The last two columns use the native capture masks to count IDs absent before stress, present after stress, and still present on disk. An incident edge can meet the edge rule before the vertex meets the full Judge spike rule.

| Shape | Capture (`ws5_probe_` suffix) | Disk spikes | Triangle estimate | KNN estimate only | Stress-introduced disk spikes | Stress-introduced disk folds |
|---|---|---:|---:|---:|---:|---:|
| Blades T4 | `20261220_051916_767_p34260` | 1,849 | 1,766 | 52 | 373 | 3,775 |
| Steel Breastplate | `20261220_052814_726_p29940` | 2,553 | 2,304 | 18 | 562 | 1,906 |
| Cloak-upper | `20261220_053753_634_p36420` | 0 | 0 | 0 | 0 | 110 |
| Gorget | `20261220_004511_939_p34188` | 37 | 0 | 0 | 36 | 188 |
| Cloak-main | `20261220_004318_654_p10968` | 35 | 0 | 0 | 33 | 436 |
| S2 | `20261220_004701_929_p13688` | 0 | 0 | 0 | 0 | 9 |

The armor binding signal covers 4,140/4,402 disk spike occurrences (94.0%). Disjoint bound triangles occur on 1,834 Blades and 2,537 Steel witnesses. No selected edge crosses the captured armor zone labels. These estimates support a binding and conform follow-up to establish which discontinuities reach the actual pre-stress fields. The vertex trace already finds 1,600 pre-stress spikes for Blades and 2,757 for Steel. A stress redesign still has room to reduce newly introduced folds and spikes. Measure clearance and preserve any existing stress repairs, especially on Steel, where total spikes fall from 2,757 before stress to 2,553 on disk. Keep P46 as the Gorget benchmark.

```powershell
python -X utf8 tools/ws5_binding_audit.py ws5_probe_20261220_051916_767_p34260 ws5_probe_20261220_052814_726_p29940 ws5_probe_20261220_053753_634_p36420 ws5_probe_20261220_004511_939_p34188 ws5_probe_20261220_004318_654_p10968 ws5_probe_20261220_004701_929_p13688 --verify-zaps
```

Reports are under `.dv_bench/runs/ws5_binding_audit_<capture>.json`. The same-ID vertex and fold counts come from `stress_distortion` in each capture's `probe.json`.

### P23 follow-up on persistent pre-stress spikes

Hypothesis. The worst disk edges of persistent armor spikes also cross the edge threshold in the realized pre-stress geometry. Rerun the six-shape command above with `--trace-pre-stress`. The audit joins the same pose and vertex IDs to the native conform trace and writes separate `*_pre_stress.json` reports.

| Armor | Spike occurrences before stress and on disk | Same worst edge crosses at binding and pre-stress | Authored plus fixed fields reproduce spike at conform input | Requires authored and generated fields at conform input |
|---|---:|---:|---:|---:|
| Blades T4 | 1,476 | 1,466 | 926 | 432 |
| Steel Breastplate | 1,991 | 1,932 | 1,550 | 365 |

The same edge crosses both thresholds at 3,398/3,467 persistent armor spike occurrences. At conform input, authored plus fixed fields reproduce 2,476 occurrences without generated fields, and 797 require both field families with fixed context. The binding estimate identifies the edge without isolating the source of the realized displacement. The three persistent collar spikes reproduce with authored plus fixed fields and have no binding-estimate crossing. Cloak-upper and S2 have zero persistent spikes.

Prioritize the authored displacement on these armor edges. Use the captured source and slider witnesses to choose a targeted hypothesis before changing generated binding or stress. Check the earlier P13–P17 authored trials before choosing a correction. This was a read-only comparison of saved captures.

The same command also reports the leading positive projected slider contribution for the captured conform-input witnesses, under `leading_sampled_input_sliders`. The native trace retains at most five high-deviation witnesses per guard across all source groups, so the counts below describe that sample.

| Shape and conform-input group | Leading contributions by sampled occurrences |
|---|---|
| Blades, authored plus fixed | `BreastsNewSH` 51/57, `Breasts` 6/57 |
| Steel, authored plus fixed | `BreastsNewSH` 87/99, `Breasts` 12/99 |
| Blades, requires authored and generated | Authored `Breasts` 26/42, generated `SSBBW UltKir body` 16/42 |
| Steel, requires authored and generated | Authored `BreastsNewSH` 9/16, authored `Breasts` 4/16, generated `BVoreL` or `BVoreR` 3/16 |

The authored-plus-fixed BustierXL sweep repeats the affected IDs across poses. All 101 Blades and 115 Steel occurrences at 0.7 persist at 0.9, which has 171 and 148 respectively. Use that recurring region on Blades as the primary target and Steel as the cross-shape check. P13–P17 already covered Steel full-Winter one-ring relaxation, projected clearance, and reference transport patches. For a distinct test, first ask whether a connected edit of the existing `BreastsNewSH` field has any direction that shortens the measured pre-stress edges at both BustierXL values while preserving sampled clearance on the same material points. Proceed to stress replay only if the actual pre-stress spike and clearance checks pass. Keep the mixed Plus group as a separate hypothesis.

### BustierXL connected pre-stress edge screen

Test one two-ring patch per armor on the existing `BreastsNewSH` field. Allow movable endpoints of edges incident to recurring spike vertices, preserve the binding, seam, tube, rim and tucked protections, and freeze front-chest X. Maximize the minimum common shortening across the shared over-threshold edges at BustierXL 0.7 and 0.9. The LP uses fixed material samples and a tapered 0.1u per-component slider cap. A positive result must shorten every target edge in both realized poses, remove at least one spike in each, introduce none, and pass nonlinear sampled clearance.

| Shape | Cached run | Patch | Result |
|---|---|---|---|
| Blades T4 | `ws5_cached_20261220_143532_440_p37496` | Vertex 831, 6 moving rows, 6 target edges | Minimum measured shortening 0.265u / 0.306u, zero sample clearance failures and zero spike IDs removed or introduced at either pose |
| Steel Breastplate | `ws5_cached_20261220_143533_588_p33624` | Vertex 386, 27 moving rows, 52 target edges | Geometry-only LP permits 0.00237u common shortening. Adding clearance planes reduces it to zero |

Both inputs passed replay byte and Judge 1.4 parity on 27 guards. Neither candidate passed the two-pose pre-stress screen, so neither advanced to stress replay. This closes the selected common-edge objective under the tested support and cap. Blades shows why edge shortening alone is insufficient as a spike objective. Steel shows that even the small geometry-only common step conflicts with the linearized clearance constraints.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_051916_767_p34260 --verify-zaps --trials bustier-edge-screen
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_052814_726_p29940 --verify-zaps --trials bustier-edge-screen
```

### BustierXL direct spike screen

Keep the previous patches, locks, slider, component cap, and two poses. For each recurring spike whose local displacement deviation can change through the patch, minimize its worst linearized deviation excess across the two poses. Use the lower corner threshold when an incident edge could meet the Judge's corner rule. Enforce the same clearance planes, then check complete spike IDs and signed clearance at the same material samples.

| Shape | Cached run | Attempts | No sampled clearance loss | Target cleared at both poses |
|---|---|---:|---:|---:|
| Blades T4 | `ws5_cached_20261220_143929_602_p8228` | 4 | 4 | 0 |
| Steel Breastplate | `ws5_cached_20261220_143901_096_p2372` | 17 | 0 | 0 |

On Blades, vertex 990 improved from 2.732u to 2.562u at 0.7 and from 3.182u to 2.986u at 0.9. It remained flagged at both poses. On Steel, five attempts removed at least one spike in one of the two poses, and every attempt failed the nonlinear clearance check despite satisfying the linear planes. Neither shape advanced to stress replay. Retain H9b. This tests the local-deviation objective at the existing cap and support. A separate follow-up could test disabling the corner edge predicate for the individual Blades vertex while preserving its sampled clearance.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_051916_767_p34260 --verify-zaps --trials bustier-spike-screen
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_052814_726_p29940 --verify-zaps --trials bustier-spike-screen
```

### Blades vertex 990 corner-edge screen

Run `python -X utf8 tools/ws5_cached.py ws5_probe_20261220_051916_767_p34260 --verify-zaps --trials bustier-corner-screen`. Cached run `ws5_cached_20261220_144227_983_p33624` passed the 27-guard baseline checks. The LP targeted the potentially qualifying corner edges and the regular 3u deviation threshold together. The edit preserved the sampled clearance at both poses and left vertex 990 flagged.

The edge from 990 to 831 explains the limit of this route. At BustierXL 0.9, its baseline length is 7.901u and the corner threshold is 6.256u. The allowed relative endpoint motion is at most 0.560u, so even an optimally directed move leaves the edge at least 7.340u long. The corresponding lower bound at 0.7 is 6.428u, also above the threshold. These bounds follow from the component limits and the reverse triangle inequality, independent of the clearance planes. Close the corner-edge route on this patch and cap. No stress replay ran.

### Six-shape spike movement assessment

Hypothesis. Existing eligible slider rows allow enough local movement to clear a majority of the H9b disk spike occurrences when each target vertex is considered independently. All six f77997 captures passed baseline replay byte and Judge 1.4 parity over 27 guards each.

| Shape | Cached suffix | Disk occurrences | Blocked | Vertices clean across all guards in individual fits | Occurrences on those vertices |
|---|---|---:|---:|---:|---:|
| Blades T4 | 20261220_144752_315_p37252 | 1849 | 203 | 216/258 | 1417 |
| Steel | 20261220_144728_047_p37840 | 2553 | 439 | 100/198 | 946 |
| Gorget | 20261220_144713_729_p36368 | 37 | 0 | 9/9 | 37 |
| Cloak-main | 20261220_144717_483_p36236 | 35 | 0 | 7/7 | 35 |
| Cloak-upper | 20261220_144647_776_p9008 | 0 | 0 | 0/0 | 0 |
| S2 | 20261220_144656_008_p17768 | 0 | 0 | 0/0 | 0 |

The lower bound projects each edge and neighborhood deviation onto its initial direction. Divide the excess by the largest projected change per unit peak group motion, combining repeated seam and tube groups before taking absolute values and respecting X freezes. For the regular branch use the smaller of the deviation bound and second-largest edge bound. For the corner branch use the smaller of the corner deviation bound and largest corner edge bound. Both branches must clear. Null bounds in JSON mean zero available projected motion with positive excess. At a 3u peak allowance plus codec tolerance, 382 occurrences have infinite bounds and another 260 exceed the allowance. This applies to direct edits of the disk geometry under the recorded locks.

The separate constructive screen fits each target neighborhood to its negative deviation on spiking guards and zero elsewhere through the signed eligible slider matrix. It scales to 3u peak and 0.75u whole-shape RMS. Each target has its own fit across 27 guards. Of 420 recurring vertices, 282 cleared all guards individually. Including singletons, 332/472 cleared all guards at the target, covering 2435/4474 occurrences (54.4%). Another 1397 occurrences remain unresolved by this classification. Allowing new rows in eligible fields changed no blocked or cleared target IDs. This comparison concerns slider rows. A larger spatial neighborhood could still help distribute contact or strain.

These fits measure target geometry in floating point. They can conflict at shared vertices and leave collateral spikes, contact, folds, OSD precision, and interpolation untested. Test existing-row joint feasibility with nonlinear clearance on Blades and Steel before committing to a full solver. H9b stays selected.

```powershell
foreach ($capture in @('051916_767_p34260','052814_726_p29940','004511_939_p34188','004318_654_p10968','053753_634_p36420','004701_929_p13688')) {
    python -X utf8 tools/ws5_cached.py "ws5_probe_20261220_$capture" --verify-zaps --trials spike-bounds
}
```

### Joint armor spike screen

Test whether one shared correction can clear a connected cluster from the independent disk fits. Select one five-vertex connected patch per shape using recurring targets that cleared all guards individually. Fit the target deviations jointly over all 27 signed poses on existing eligible rows with seam and tube coupling and X protection. Scale the entire solution to 3u peak and 0.75u whole-shape RMS. Decode seven OSD steps from full to 1/64 and recheck all spike IDs and exact signed distances at matched material samples, stopping contact checks at the first failed guard per step.

Require at least three connected target IDs clear across the panel, zero new spike IDs, preserved sample clearance, movement within budget and codec drift within tolerance. Only survivors proceed to the full body-poke, clearance, fold, smear, stretch, midpoint and individual-slider gates.

| Shape | Run | Targets | Full step removed / added occurrences | Peak stretch | Guards over 4u | First failed sample check |
|---|---|---|---:|---:|---:|---|
| Blades T4 | `ws5_cached_20261220_145555_178_p30592` | 2108, 2110, 2111, 2119, 2120 | 106 / 99 | 12.376 → 12.501u | 26 → 26 | PlusOnBaphomet 0.7, 3 samples |
| Steel | `ws5_cached_20261220_145531_333_p13832` | 94, 100, 95, 101, 112 | 63 / 32 | 25.530 → 25.530u | 27 → 27 | PlusOnBaphomet 0.8, 146 samples |

Each full step cleared four target IDs. Peak decoded travel exceeded 3u by less than 0.000002u on both, with RMS 0.181u and 0.244u respectively. Maximum absolute OSD drift stayed below 0.000001u. Every step failed contact and introduced spikes. At 1/64 Blades added two and Steel added one, with two sample failures on each first failing pose. Neither reached the full candidate gates. Both baselines passed 27-guard byte and score replay. Retain H9b and close this direction. Backtracking only changes the magnitude of the joint least-squares edit. A different direction would need to address contact and collateral spike changes together.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_051916_767_p34260 --verify-zaps --trials joint-spike
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_052814_726_p29940 --verify-zaps --trials joint-spike
```

### Six-shape local stress redistribution screen

Hypothesis. Bring a routed vertex's normalized slider push shares toward the mean of its routed neighbors when the sum of absolute share differences exceeds 0.25. Blending preserves the signed stacked push before the existing clips and coupling. The shadow replay preserves H9b alignment smoothing, inter-iteration smoothing, and fallback routing. The decoded candidate retains exact fixed and Tier 3 disk fields through the existing materializer.

| Shape | Cached run suffix | Stress-introduced spikes retained on disk | Stress-introduced folds retained on disk |
|---|---|---:|---:|
| Blades T4 | 20261220_150628_238_p15652 | 373 → 373 | 3775 → 3775 |
| Steel | 20261220_150600_884_p36792 | 562 → 444 | 1906 → 1604 |
| Gorget | 20261220_150547_486_p13832 | 36 → 36 | 188 → 188 |
| Cloak-main | 20261220_150550_513_p18664 | 33 → 33 | 436 → 436 |
| Cloak-upper | 20261220_150521_547_p26148 | 0 → 0 | 110 → 110 |
| S2 | 20261220_150529_969_p28684 | 0 → 0 | 9 → 9 |

All six verified 27-guard baseline replay and wrapper byte parity. The aggregate reductions were 11.8% for spikes and 4.7% for folds, below the 20% goal for each. Steel lost 114 existing spike repairs and 89 fold repairs. Confirmed penetration regressed in 10 Steel poses, body poke in 12, and nine individual slider geometry checks regressed. Five Tier 3 changes were suppressed in Steel materialization. Peak stretch changed from 25.530u to 25.030u on Steel and stayed at baseline on the other shapes. Since the intervention runs after pre-stress, the change from H9b disk stretch at each guard also gives the change in stress-added stretch. Reject the candidate and retain H9b. The other five shapes had zero spike and fold benefit, and the Steel improvement came with broad regressions. The evidence does not justify a scalar threshold sweep.

The read-only H9b triage tool ranks three starting poses per defect and records pre-stress persistence, stress additions, Tier 3 guards and sampled slider contributors in JSON. Floor attribution requires matching locked rest-floor evidence. It can be used independently of the solver.

```powershell
$captures = @('051916_767_p34260','052814_726_p29940','004511_939_p34188','004318_654_p10968','053753_634_p36420','004701_929_p13688')
foreach ($capture in $captures) {
    python -X utf8 tools/ws5_cached.py "ws5_probe_20261220_$capture" --verify-zaps --trials stress-local-routing
}
$reports = $captures | ForEach-Object { ".dv_bench/runs/ws5_probe_20261220_$_/probe.json" }
python -X utf8 tools/ws5_fallback_triage.py @reports --output .dv_bench/runs/outfit-studio-triage.json
```

### Retargeting movement limits

Read-only planning audit at `fc83f87`, using the same six P23 archives. The [design note](WS5_RETARGETING_PLAN.md) derives the edge limits. Across the 27 signed guards per shape, fixed relative geometry blocks the 4u gate on 22 Blades guards and all 27 Steel guards on disk. Before stress the counts are 21 and 27. The 3u peak bound alone excludes six Cloak-main disk guards. Gorget has a 2.9003u necessary movement bound and passes these screening conditions. No fit was attempted. The archived pre-stress and H9b peak scores were reproduced within 0.00001u. This uses the existing coupled protection masks and archived inputs. Native and visual outcomes require separate checks.

Local evidence folder `.dv_bench/runs/ws5_retarget_plan_fc83f87/` contains the reproducibility script and `limits.json` with per-guard edge pairs. Run `python -X utf8 .dv_bench/runs/ws5_retarget_plan_fc83f87/inspect_limits.py` from the workspace root.

## P24 local relaxation of stress correction

Hypothesis. At an eligible vertex that first satisfies the complete spike rule after stress calibration, moving its stress-added displacement toward the mean of its mesh neighbors can reduce spikes while preserving clearance. Use the difference between the captured stress result and pre-stress fields as the correction. Apply strengths `0.25`, `0.5`, and `1.0` to the existing disk fields. Preserve seams and tube pairs by locking their endpoints. Retain tucked, zap, rim and midline protections, fixed fields, and Tier 3. Score the reloaded OSD over all 27 signed guards and retain H9b as the per-shape fallback.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P24
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P24
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P24
```

| Shape | Screening run | Best spike counts (strength) | Changes at that strength | Decision |
| --- | --- | --- | --- | --- |
| Gorget | `ws5_cached_20261220_013222_828_p31556` | 37 → 28 (0.25) | +2 confirmed, +7 penetrating triangles, net 0 body pokes, 16 regressed poses | Reject |
| Cloak-main | `ws5_cached_20261220_013225_479_p24508` | 35 → 6 (0.5) | +4 confirmed, +14 penetrating triangles, +12 body pokes, 19 regressed poses | Reject |
| S2 | `ws5_cached_20261220_013209_675_p16656` | 0 (no targets) | No candidate | Control |

All three verified replay bytes and cached Judge 1.4 scores on 27 poses. Protected rows had zero round-trip drift in all six attempts. The two most recurrent Gorget vertices (869 and 1803) were outside the editable mask. The net-zero Gorget body-poke change concealed increases in two poses. Trial artifacts were scored from cache. Native and visual validation remain outstanding for any future passing candidate.

## P25 clearance-limited stress relaxation

Hypothesis. One shared attenuation factor per editable vertex can retain enough of the P24 half-strength shift to reduce spikes without worsening body contact. Maximize the sum of the factors over the existing P24 directions. Bound each factor to `[0, 1]` and constrain the change along the nearest body face normal at affected material samples over all 27 signed guards. Use each sample's clearance above the visibility margin as slack. After OSD reload, independently query the same material samples for new confirmed or deeper contact and apply the full P24 Judge 1.4 checks, including reverse body poke. The face planes approximate the nonlinear clearance query. Score the returned step and a quarter-step backtrack. The backtrack was selected after an advisory interpolation kept the one-spike reduction while eliminating the smear regressions.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P25
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P25
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P25
```

- Gorget (`ws5_cached_20261220_013611_346_p27812`). All five eligible vertices returned a zero step under 8,110 active sample constraints. This bounds the tested P24 directions under the face-plane model.
- Cloak-main (`ws5_cached_20261220_013739_445_p20108`). Only vertex 1542 retained a nonzero step. Both decoded attempts removed one spike occurrence in `Tier3:DevourmentBelly` (`5→4`) through shared non-Tier-3 fields. The full step worsened smear or float count on four guards. The quarter step passed all 27 relative guards and had zero protected drift, new spikes, raw-contact regressions, or local sample regressions. Peak motion was `0.053u`. The historical absolute stretch limit still failed on 25 guards with a maximum of `12.366u`. H9b remained selected.
- S2 (`ws5_cached_20261220_013558_648_p34836`). No stress-introduced spike targets.

## P26 coordinate-wise attenuation of stress relaxation

Hypothesis. Allowing independent X, Y and Z attenuation can preserve more of the local spike correction under the same P25 clearance constraints. Each coordinate takes a factor between zero and one, shared by every slider at that vertex. The linear objective weights each coordinate by its share of the squared correction magnitude at that vertex. The trial keeps the P25 source direction, eligible rows, contact model, peak pose movement cap, and full and quarter step screens. A coordinate with zero correction stays zero, including X at midline-protected vertices.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P26
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P26
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P26
```

| Shape | Screening run | Full step | Quarter step |
| --- | --- | --- | --- |
| Gorget | `ws5_cached_20261220_014111_306_p31724` | 37 → 28 spikes, 10 regressed poses, one new spike | 37 → 34 spikes, four regressed poses, one deeper material sample, zero new spikes |
| Cloak-main | `ws5_cached_20261220_014113_766_p22460` | 35 → 17 spikes, 21 regressed poses, 60 newly confirmed material sample occurrences | 35 → 26 spikes, 14 regressed poses, 15 newly confirmed material sample occurrences |
| S2 | `ws5_cached_20261220_014058_403_p33632` | No targets | No targets |

All three verified control byte and score parity for 27 guards. P26 found a nonzero direction at each of the five eligible Gorget vertices, and the quarter step removed three spikes across BustierXL 0.8 and 1.0 without replacements. Depth p99 and smear still regressed on individual poses. Cloak-main's quarter step removed Winter and BustierXL spikes but added two body pokes across two poses. The face-plane solve admitted directions that failed the independent nonlinear material or reverse body-poke checks. Both shapes retained H9b.

## P27 isolated spike-vertex screening

Hypothesis. Some vertices in the P26 quarter step retain their spike reduction when screened individually, without the regressions introduced by edits at other vertices. Recompute the P26 quarter step from the verified cache and export one candidate per nonzero vertex. After OSD reload, screen exact spike membership and nonlinear material samples across all 27 poses. Candidates with a spike removal, no new spikes, and no material sample regression advance to the full independent judge and individual slider geometry checks. H9b remains the per-shape fallback.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P27
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P27
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P27
```

| Shape | Screening run | Outcome |
| --- | --- | --- |
| Gorget | `ws5_cached_20261220_014408_842_p30888` | Five isolated edits. Two reached the full judge and each removed one spike occurrence, with depth p99 or smear regressions. Two replaced a removed spike with a new spike elsewhere. One removed no spikes. |
| Cloak-main | `ws5_cached_20261220_014411_495_p24136` | Seven isolated edits. Three reached the full judge. Vertex 234 removed three spike occurrences, including one at full Winter, with regressions on seven poses. Vertex 924 removed one spike and added one body poke. Vertex 1542 repeated the P25 pass. |
| S2 | `ws5_cached_20261220_014356_028_p13060` | No stress-introduced spike targets. |

Control replay bytes and Judge 1.4 scores matched across all 27 poses for all three shapes. The decoded P27 vertex-1542 candidate was exactly equal to the decoded P25 quarter step across every field, with the same 14 fields changed from H9b. It still exceeded the `4u` limit in 25 poses. P27 found no additional passing candidate. The remaining isolated failures include new spikes at neighboring vertices, deeper sample contact, and a reverse body poke, all of which occur with a single edited vertex.

## P28 connected one-ring stress relaxation

Hypothesis. Allowing nearby editable vertices to participate can reduce the strain transferred to neighbors by a single-vertex spike correction. Select the most recurrent unlocked stress-introduced spike seed, breaking ties by vertex ID. Give that seed its existing P26 relaxation direction and each unlocked one-ring neighbor half of its own relaxation direction. Keep the same existing field support, protection masks, per-coordinate contact constraints, and full and quarter step screens. Score reloaded output across all 27 guards.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P28
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P28
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P28
```

| Shape | Screening run | Seed and eligible patch | Full step | Quarter step |
| --- | --- | --- | --- | --- |
| Gorget | `ws5_cached_20261220_015332_629_p27952` | 1249, five vertices | 37 → 34 spikes, five regressed poses, one new neighboring spike | 37 → 36 spikes, four regressed poses, three deeper material samples |
| Cloak-main | `ws5_cached_20261220_015335_323_p11932` | 925, seven vertices | 35 → 29 spikes, 15 regressed poses, four newly confirmed material samples | 35 → 33 spikes, eight regressed poses, two newly confirmed material samples |
| S2 | `ws5_cached_20261220_015319_342_p24636` | No target | No candidate | No candidate |

All three matched control replay bytes and cached scores on 27 poses. The full Cloak-main step removed a spike at vertex 925 in full Winter and four BustierXL poses, and a neighboring spike at vertex 924. It introduced no spikes. Body poke, depth, fold or stretch scores still worsened in individual poses. On Gorget, adjacent vertex 1248 remained outside the editable patch and gained a spike at BustierXL 0.9. Both shapes retained H9b. These results cover one deterministically selected patch per shape under the frozen locks.

## P29 minimum step for isolated spike deviation

Hypothesis. The fixed P27 quarter step can overshoot the movement needed to repair a spike. Keep the P26 field directions and P27 isolated support. For each editable vertex, solve for the earliest point along its bounded correction where displacement relative to the fixed neighbor mean reaches 2.49u. The target leaves 0.01u below Judge 1.4's corner deviation limit. Choose the smallest reachable step across stress-introduced spike occurrences. This targets displacement deviation alone. Recheck complete spike membership and nonlinear material samples after sparse OSD reload. Reject edits that introduce spikes, fail to remove any, or regress material samples before running the remaining whole-shape checks.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P29
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P29
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P29
```

| Shape | Screening run | Outcome |
| --- | --- | --- |
| Gorget | `ws5_cached_20261220_015654_012_p22332` | Five isolated edits. Vertices 1249 and 1500 each shifted a spike to another vertex. The remaining three regressed depth p99 or smear. Even the 0.0291u peak motion at vertex 259 worsened p99 in two guards. |
| Cloak-main | `ws5_cached_20261220_015656_548_p24896` | Six reachable targets. Edits at 924, 925, 1096 and 1624 failed the local samples exclusively in Plus poses. The two edits at 234 and 693 each removed two occurrences including full Winter, with regressions on six and seven guards respectively. Vertex 1542 had no reachable deviation target. |
| S2 | `ws5_cached_20261220_015640_651_p31628` | No stress-introduced spikes. |

All three controls matched replay bytes and scores across all 27 guards. No P29 candidate passed. The P25 result at Cloak-main vertex 1542 came from changing an edge condition. P29's deviation-only objective cannot recover it along the tested path.

## P30 preserve Plus poses during local spike correction

Hypothesis. Preventing the P29 correction from leaking into Plus poses will retain spike removal while avoiding the Plus-only sample failures. Keep each isolated P29 target XYZ vector and its existing slider support. Use the P18 minimum-norm fit to cancel motion on all Plus guards, BustierXL at zero, and Tier3 BVore. Keep Tier 3 fields fixed. The other Tier 3 pose shares non-Tier-3 slider motion with Winter and remains subject to the full checks. Verify pinned motion within the existing 0.00002u OSD round-trip tolerance and require removal at the chosen vertex and pose. Apply the same rejection checks as P29.

```powershell
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P30
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P30
python -X utf8 tools\ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P30
```

| Shape | Run | Relative guard result | Advisory midpoint result |
| --- | --- | --- | --- |
| Gorget | `ws5_cached_20261220_015920_104_p25204` | Vertex 480 at BustierXL 1.0 removed one spike occurrence, 37 → 36, peak motion 0.1641u. All 27 relative guards passed. | 28 → 27 spikes. Smear rose 110 → 111 at BustierXL 0.45 and worst stretch rose 0.00000172u at PlusOnBaphomet 0.65. |
| Cloak-main | `ws5_cached_20261220_015922_872_p34748` | Vertex 924 at BustierXL 0.8 removed one spike occurrence, 35 → 34, peak motion 0.0261u. All 27 relative guards passed. | 21 → 21 spikes, no relative Judge regressions. |
| S2 | `ws5_cached_20261220_015905_899_p27572` | No stress-introduced spikes. | No candidate. |

Both passing edits had zero new spikes or local sample violations on the original guards. Maximum pinned motion per component was 0.00000382u across all 11 isolated edits. A separate readback compared the focus of every edit to its P29 counterpart within the same tolerance. The 20 advisory guards interpolate neighboring signed weights over the two eleven-point sweeps. Stored in `p30_vertex_480_midpoints.json` and `p30_vertex_924_midpoints.json` alongside the reports. The absolute 4u stretch limit still failed on 21 Gorget and 25 Cloak-main guards. H9b remained selected.

## P31 combined Cloak-main candidate

Hypothesis. Combining the two disjoint relative passes from P25 and P30 preserves both spike removals. Require matched verified source manifests, a single passing attempt per source, existing unlocked slider support, disjoint vertices, and exact reproduction of the combined fields after OSD reload. Check material samples, spike identities and Judge 1.4 metrics on the 27 original poses and 20 advisory midpoints.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P31 --repair-reports .dv_bench/runs/ws5_cached_20261220_013739_445_p20108/screening.json .dv_bench/runs/ws5_cached_20261220_015922_872_p34748/screening.json
```

Runs `ws5_cached_20261220_020318_765_p26828` and `ws5_cached_20261220_020440_699_p24896` matched all 27 control scores and replay bytes. After factoring out sample preparation, the repeat produced identical P31 trial records excluding timing and identical OSD bytes (SHA-256 prefix `859d43dc524b`). The trial took 42.398s and 41.933s, with peak working sets of 542,560,256 and 544,075,776 bytes.

- Standard guards. Spike occurrences fell from 35 to 33 at BustierXL 0.8 (vertex 924) and Tier3 DevourmentBelly (vertex 1542). Peak movement was 0.052965u. Smear fell by one occurrence and clipping counts held steady. No new spikes, adverse contact sample changes, individual slider geometry regressions, or per-pose score regressions.
- Advisory midpoints. Spike occurrences held at 21 and smear fell by one. No regressions across 20 interpolated poses.
- Decision. Keep H9b. The absolute stretch cap failed on 25 of 27 guards with a 12.366u peak. These results are cached relative comparisons. Production adoption and native visual review remain separate.

## P32 shorten the worst edge from the less-displaced endpoint

Hypothesis. At the pose and edge with greatest Judge 1.4 growth, moving the less-displaced endpoint toward the other endpoint's displacement can reduce peak stretch without losing clearance. Start from H9b, preserve the P30 pins, restrict edits to supported stress fields and honor frozen X. Test steps from 0.5u to 0.015625u by halving. Score the largest step that clears the geometry, pinned movement and local sample screens, or score the smallest step for diagnostics if none qualifies. Evaluate reloaded OSDs on 27 guards and 20 midpoints.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P32
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P32
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P32
```

The movement audit computes the minimum shortening required for each edge to clear the absolute stretch test. For rest length L, the maximum allowed posed length is the larger of L + 4u and the judge's bad-edge length threshold. Shortening by D requires at least D/2 peak endpoint movement by the triangle inequality. The audit separately counts edges where even two freely moving endpoints cannot suffice, and edges blocked when the existing fixed or coupled masks apply. These are necessary bounds on this stage measured from H9b. They allow optimistic independent motion in the coupled case and ignore collision constraints.

| Shape | Run with bounds | Peak edge | Pre-stress growth | H9b → P32 growth | Step |
| --- | --- | --- | ---: | ---: | ---: |
| Gorget | `ws5_cached_20261220_021006_300_p38540` | 711–1500 | 4.796u | 9.8006 → 9.6758u | 0.125u |
| Cloak-main | `ws5_cached_20261220_021008_847_p36244` | 1451–925 | 6.758u | 12.3656 → 12.3500u | 0.015625u |
| S2 | `ws5_cached_20261220_020953_281_p20216` | Already within 4u | — | Control | — |

The two candidates passed relative comparisons across 27 guards and 20 midpoints. Peak growth occurred at BustierXL 1.0. Configured Winter growth fell from 7.9842 to 7.8969u and 10.0591 to 10.0482u respectively. Full Plus growth and clipping and spike counts held steady. P32 starts from H9b independently of P31. After adding the movement audit, every OSD and common trial result except timing matched the first runs (`ws5_cached_20261220_020836_110_p11960`, `ws5_cached_20261220_020839_250_p30980`). The P31 regression check (`ws5_cached_20261220_020852_380_p17688`) also matched its previous bytes and scores.

**Limit on local edits.** Nine Cloak-main edges at BustierXL 1.0 exceed the maximum shortening available from two 3u endpoint moves. The worst requires at least 4.183u at one endpoint. Six guards have at least one such edge (BustierXL 0.7–1.0, configured Winter and Tier3 DevourmentBelly). Gorget has 20 blocked guards when all seam and tube endpoints are frozen. Allowing eligible groups to move together clears this necessary bound, though shared motion and clearance may still block a solution. H9b remains selected. Further Cloak-main work on this cap needs to address the geometry entering this repair stage.

## P33 first Winter residual on the peak edge

Hypothesis. Halving the opening component of the first Winter push on the more displaced endpoint of the H9b peak edge can reduce final stretch after later calibration and limiting. Select the edge from the worst disk guard. Reproduce H9b bytes under tracing, then replay the same schedule with one intervention. Project the relative push onto the current Winter edge in editable coordinates, preserving frozen X and leaving closing motion intact. Record the growth of that original edge at the focus weights after every calibration and changed pose limiter, including any effect of subsequent recalibration. Retain the fixed fields when measuring growth.

The trial records unfiltered replay effects before restoring fixed, Tier 3, protected, frozen X and unsupported rows to the disk control for scoring. Evaluate serialized output on the 27 guards and 20 advisory midpoints, including local contact samples. A pass requires reduced worst-edge growth in the original focus pose and no regression across either panel.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P33
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P33
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P33
```

All three caches verified byte parity and 27 guard scores on engine `f77997`. Both active shapes reproduced all H9b field bytes under tracing. The table follows the original peak edge at fixed BustierXL 1.0 weights. Each pair gives H9b and P33 growth in units.

| Shape and edge | Before stress | After first Winter | After first Plus | Final original edge | Final worst edge anywhere |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cloak-main 1451–925 | 6.758 | 9.614 / 8.719 | 11.536 / 9.708 | 12.366 / 10.019 | 12.366 / 11.341 |
| Gorget 711–1500 | 4.796 | 7.259 / 6.330 | 8.580 / 7.337 | 9.801 / 8.480 | 9.801 / 9.594 |

- **Cloak-main** (`ws5_cached_20261220_021640_446_p38460`). The initial Winter reduction of 0.895u grew to 2.346u after recalibration. Edge 41–693 became the peak. The serialized candidate changed 157 vertices. It removed all nine spike occurrences at 925 and one at 1542, with three new occurrences at neighboring 924 including configured Winter. Total spikes fell 35 → 28. Full Plus stretch rose 8.938 → 9.006u, and vertex 588 became a new confirmed hit at PlusOnBaphomet 0.6. Penetrating triangles increased by four across the panel. Nineteen guards and 15 midpoints regressed.
- **Gorget** (`ws5_cached_20261220_021637_862_p29992`). Edge 1260–1776 became the peak. The serialized candidate changed 104 vertices. Three spike occurrences disappeared at 1500 and four appeared at neighboring 1260. Thirteen guards and nine midpoints regressed.
- **S2** (`ws5_cached_20261220_021624_076_p28156`). Already within the stretch limit, no intervention.

The live replay also propagated changes to protected rows and both BVore fields. The serialized candidates restored those protections before scoring. **Reject both candidates and retain H9b.** Later calibration amplified the original edge reduction on both shapes. The next limiting geometry was a different edge, and the introduced spikes appeared immediately adjacent to the modified vertex.

## P34 share the first Winter adjustment with adjacent vertices

Hypothesis. Sharing the P33 adjustment over the moving endpoint and its unlocked one-ring neighbors can reduce spike transfer while retaining clearance. The less-displaced endpoint anchors the motion. Each participant receives a fraction of the same total vector proportional to the positive projection of its push relative to that anchor onto the editable edge axis. Exclude closing motion and frozen X conflicts. Check each participant's signed distance to the training surface immediately after the first push against the original distance capped at the visibility margin. Trace and score the replay using the P33 output protections and both pose panels.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P34
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P34
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P34
```

| Shape | Run | Peak growth at BustierXL 1.0 | Spike occurrences | Regressed guards / midpoints |
| --- | --- | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_022825_948_p24636` | 12.366 → 11.341u | 35 → 27 | 21/27 · 13/20 |
| Gorget | `ws5_cached_20261220_022823_233_p25144` | 9.801 → 10.628u | 37 → 42 | 25/27 · 19/20 |
| S2 | `ws5_cached_20261220_022810_344_p35072` | Within 4u | Control | No trial |

All three controls verified bytes and scores on 27 guards. The first push increased signed distance at each of six participants per garment. On Cloak-main the serialized edit removed five occurrences at 925, including configured Winter, and three at 924 without introducing a new spike. It also added ten fold occurrences and ten stretched-edge occurrences. Full Plus body pokes rose from 51 to 52. Gorget vertex 716 received 23% of the first adjustment and subsequently gained eight spike occurrences. A ninth appeared at 1898. Edge 715–716 became the new peak. These outcomes reject the distribution on both shapes.

Advisory backtracking screened the final decoded P34 field difference scaled by 1/2 through 1/64, halving each time. The OSD round trip preserved unedited coordinates. All six steps on each shape failed at least one geometry check over 47 poses, so none advanced to additional contact scoring. At 1/16, Cloak-main still removed one spike occurrence at 924 but added a stretched edge at PlusOnBaphomet 0.9, increased peak stretch at Tier3 BVore, and added a fold at BustierXL 0.95. Reports and OSDs are in `ws5_cached_20261220_023030_484_p11904` (Cloak-main) and `ws5_cached_20261220_023028_185_p11904` (Gorget). Retain H9b.

## P35 trace where the P34 correction spreads

Hypothesis. Later residual computation widens P34's effect beyond its original support. Replay P34 with a paired H9b trace at calibration entry, before each redistributable residual, before the first bridge call when present, before and after the spike limiter, at calibration exit, and after each pose stretch call that changes fields. Count vertices with more than 0.0001u paired displacement at the focus weights and track those outside the intervention vertices and their one-ring. Compare matching calibration labels and list stages that exist on only one side. Require byte parity on H9b and compare the traced candidate's serialized OSD to the original P34 artifact.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P35
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P35
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P35
```

| Shape | Run | After first Winter redistribution | Before the first Winter bridge | After first Plus | End of replay |
| --- | --- | ---: | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_023653_712_p36880` | 6 | 62 (47 outside the ring) | 71 | 77 |
| Gorget | `ws5_cached_20261220_023651_065_p28616` | 6 | 38 (25 outside the ring) | 49 | 63 |
| S2 | `ws5_cached_20261220_023637_675_p30976` | No intervention | — | — | — |

Counts measure the posed change at BustierXL 1.0 relative to the same phase in H9b. The interval that first spreads the change covers the second residual computation and redistribution plus the midline step. The trace does not split these three operations. The first Winter bridge, per-slider stretch and seam work, and spike limit left the count and displacement norm unchanged to the precision reported here. On Cloak-main, the combined displacement norm rose from 0.731u to 1.614u during the first Plus call. On Gorget, the changed pose stretch call raised it from 0.555u to 1.905u with the same 49 affected vertices. A later Winter spike limit raised it again from 1.855u to 2.789u. These comparisons describe aggregate displacement at the focus weights.

Control replay matched H9b bytes and all 27 scores. The two instrumented candidate OSDs matched P34 byte for byte. Judge scores and sample regressions also matched over 27 guards and 20 midpoints. H9b remains selected. For the next intervention, separate the second Winter residual computation and redistribution from the midline step before deciding which motion to limit.

## P36 separate Winter residual computation, redistribution and midline

Hypothesis. The second Winter push already spreads beyond the edited vertices before its slider redistribution. Capture that raw vector in the paired P34 and H9b replays. Record the focus-pose displacement just before midline handling, using the existing chest mask call outside push computation. Subtract inherited motion when measuring the incremental effect of redistribution and the midline step. Count changes above 0.0001u. Raw residual magnitudes are measured at the Winter training pose. Redistribution and midline magnitudes are evaluated at the full BustierXL guard.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P36
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P36
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P36
```

| Shape | Run | Second residual total / outside ring | Redistribution total / outside ring | Midline |
| --- | --- | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_024434_223_p26816` | 60 / 45 | 62 / 47 | 0 |
| Gorget | `ws5_cached_20261220_024431_411_p22344` | 35 / 22 | 38 / 25 | 0 |
| S2 | `ws5_cached_20261220_024418_031_p30148` | No target | No intervention | — |

Most of the spread was visible in the second push before slider assignment. Midline contributed exactly zero paired displacement at the observed guard on both shapes. The trace captures the result of the full push calculation, including contact sampling and smoothing. It leaves their individual contributions unresolved.

All three controls verified replay bytes and the 27 cached scores. The traced OSDs matched P35 byte for byte, and all 47 scores and local sample regressions matched. H9b remained selected.

## P37 trace contact and smoothing within the second Winter push

Hypothesis. The affected area first expands either during the raw contact updates or during smoothing within the second Winter push. Observe the existing push code at iteration entry, after the contact update and crease taper, after smoothing and its restore and coupling operations, and around final outlier correction, feathering and coupling. Compare the accumulated push vectors to H9b at the Winter training weights. The threshold is 0.0001u per vertex. This is observational instrumentation of P34, with the same candidate scoring as P35 and P36.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P37
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P37
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P37
```

| Shape | Run | After first contact update | After first smoothing and restores | After third smoothing and restores | Returned push |
| --- | --- | ---: | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_025322_742_p33564` | 5 (0 outside ring) | 29 (14 outside) | 55 (40 outside) | 60 (45 outside) |
| Gorget | `ws5_cached_20261220_025320_122_p36208` | 5 (0 outside ring) | 20 (7 outside) | 34 (21 outside) | 35 (22 outside) |
| S2 | `ws5_cached_20261220_025307_365_p37340` | No target | — | — | — |

The paired displacement first reached outside the ring during inter-iteration smoothing, restoration of contact corrections and seam or rigid coupling. On both garments the following contact updates left the number of affected vertices unchanged, though they changed the magnitude. On Cloak-main, the first smoothing interval lowered the peak difference from 0.199u to 0.153u while spreading the change. Final feathering added five affected vertices there. On Gorget, the final coupling and cap interval added one. The inter-iteration observation still groups smoothing with its restores and coupling.

All three controls matched replay bytes and 27 cached scores. Both traced candidate OSDs matched P36 byte for byte, with identical scores and local sample regressions across 47 poses. H9b remained selected.

## P38 separate smoothing, contact restores and coupling

Hypothesis. Smoothing itself accounts for the first spread seen in P37. In the second Winter push, snapshot the smoothed array before restoring contact corrections, snapshot it again before rigid and seam coupling, then compare with the coupled output. For each stage measure both accumulated differences and the change introduced by that stage after subtracting its input difference. Keep the 0.0001u threshold and the original P34 intervention.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P38
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P38
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P38
```

| Shape | Run | First contact update | After smoothing | After contact restores | After coupling |
| --- | --- | ---: | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_025702_046_p36092` | 5 (0 outside) | 34 (16 outside) | 29 (14 outside) | 29 (14 outside) |
| Gorget | `ws5_cached_20261220_025659_546_p31564` | 5 (0 outside) | 25 (9 outside) | 20 (7 outside) | 20 (7 outside) |
| S2 | `ws5_cached_20261220_025647_065_p38424` | No intervention | — | — | — |

Counts compare the accumulated push with H9b at the first iteration of the second Winter residual. Smoothing was the first stage to carry the change outside the ring. Subtracting inherited displacement yielded zero contribution above 0.0001u from rigid and seam coupling in all three inter-iteration smoothing cycles, on both garments. Smoothing also damped the initial difference. On Cloak-main its norm fell from 0.209u to 0.071u, then rose to 0.161u after restoring contact corrections. This trace covers the second Winter residual with the P34 intervention.

The controls reproduced bytes and scores on all 27 standard poses. Both traced OSDs and all 47 candidate pose scores and sample checks matched P37. H9b remained selected.

## P39 contain the changed smoothing increment

Hypothesis. Containing changes in smoothing to the P34 participants and their immediate neighbors will reduce the downstream regressions. Run the same P34 first-push intervention. During inter-iteration smoothing of the second Winter push, use the matched H9b smoothing increment outside that neighborhood. Preserve the trial's incoming contact difference at those vertices. Keep the candidate's own smoothing inside the neighborhood, and let contact restores, coupling, feathering and later calibration run as usual. This paired experiment depends on the H9b control. It measures the effect of containment before choosing a solver rule.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P39
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P39
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P39
```

| Shape | Run | Returned second-push differences outside the ring, P34 → P39 | Serialized edited vertices, P34 → P39 | Final geometry vs H9b |
| --- | --- | ---: | ---: | --- |
| Cloak-main | `ws5_cached_20261220_030003_977_p7440` | 45 → 15 | 158 → 129 | Spikes 35 → 27, peak 12.366 → 11.341u, 19 standard guards and 13 midpoints regressed |
| Gorget | `ws5_cached_20261220_030001_475_p22808` | 22 → 7 | 107 → 93 | Spikes 37 → 42, peak 9.801 → 10.628u, 25 standard guards and 19 midpoints regressed |
| S2 | `ws5_cached_20261220_025948_965_p35944` | — | — | Within stretch limit before intervention |

The first smoothing pass had zero changed vertices outside the ring on both shapes. The final push still differed outside the ring after the remaining iterations and final processing. The serialized changes reached fewer vertices, while the spike identities on the original guards matched P34. Cloak-main kept the eight spike removals, yet still added a full Plus body poke and one raw confirmed contact elsewhere in the guard panel. Gorget kept the nine new spike occurrences and four removals. The paired control confirmed that suppressing this source of spread alone is insufficient to pass the pose panel. All three runs verified H9b replay bytes and all 27 cached scores. Retain H9b.

## P40 pin Plus during the upstream repair

Hypothesis. Refit the P39 serialized correction so it moves each edited vertex by the same amount at the peak-stretch pose while holding all Plus guards, BustierXL zero and Tier3 BVore at H9b. Minimize the change to the P39 slider coefficients over each vertex's existing nonzero edit support. Drop a vertex's correction if it cannot meet those equalities. Require exact round trip outside edited coordinates. Check quantization inside editable coordinates, pinned guards and Plus midpoints against the established round-trip tolerance. Run the same independent relative judge and local clearance checks.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P40
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P40
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P40
```

| Shape | Run | Standard spikes | Worst-edge growth at full BustierXL | Regressed guards / midpoints |
| --- | --- | ---: | ---: | ---: |
| Cloak-main | `ws5_cached_20261220_030812_474_p34396` | 35 → 29 | 12.366 → 11.341u | 11/27 · 8/20 |
| Gorget | `ws5_cached_20261220_030809_967_p38164` | 37 → 40 | 9.801 → 10.628u | 11/27 · 8/20 |
| S2 | `ws5_cached_20261220_030756_486_p36208` | No intervention | Within cap | — |

Cloak-main full Plus pokes returned from P39's 52 to the H9b count of 51. Neither candidate had a raw vertex or local sample regression on either panel. Cloak-main still had fold regressions in seven standard poses, increased stretched-edge counts in two and increased peak stretch in three. Compared with P39, two spike removals were lost. Four Gorget rows lacked sufficient slider support to satisfy the fit and were dropped. The maximum serialized coordinate error and pinned drift on either garment were both below 0.000006u. The controls reproduced bytes and all 27 guard scores. Reject P40 and retain H9b.

## P41 backtrack the Plus-pinned edits

Hypothesis. A smaller step along the P40 correction retains a spike or stretch improvement without introducing folds elsewhere. Verify the source report against the replay manifest and apply scalar strengths from 0.75 to 1/64 to the decoded P40 difference. First screen the serialized edits for geometry and spike regressions across 27 guards and 20 midpoints, and recheck pinned drift. Advance strengths with an improvement on the original guards to full independent scoring and dense local contact checks.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P41 --p40-report .dv_bench/runs/ws5_cached_20261220_030809_967_p38164/screening.json
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004318_654_p10968 --verify-zaps --trials P41 --p40-report .dv_bench/runs/ws5_cached_20261220_030812_474_p34396/screening.json
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004701_929_p13688 --verify-zaps --trials P41 --p40-report .dv_bench/runs/ws5_cached_20261220_030756_486_p36208/screening.json
```

- **Gorget** (`ws5_cached_20261220_031432_395_p32116`). The quarter step removed one spike at BustierXL 0.8 and lowered peak growth from 9.80057u to 9.74294u. It passed the 47 pose comparisons and local contact checks, but failed individual-slider geometry because smear increased in BreastPerkiness and DoubleMelon. The 1/64 step passed both pose panels and individual slider checks, lowered peak growth to 9.79697u, and left spike counts unchanged. The absolute 4u ceiling still failed in 21 standard poses.
- **Cloak-main** (`ws5_cached_20261220_031434_878_p11868`). No eligible step. At 1/16 the edit removed vertex 924's spike at BustierXL 0.8, but introduced a fold at 0.95 on active triangle index 3270 (vertices 1270, 1694 and 1280). The fold also appeared at 1/64. Small stretch increases in Plus weighed against the same steps.
- **S2** (`ws5_cached_20261220_031420_191_p30196`). No P40 correction to test.

All three runs verified the H9b replay bytes and 27 cached scores. Retain H9b. The quarter-step Gorget result identifies a separate individual-slider geometry constraint even where the stacked pose panel and contact samples pass.

## P42 refit the Gorget quarter step without the two smearing sliders

Hypothesis. Redistributing the quarter step's motion from `BreastPerkiness` and `DoubleMelon` onto remaining editable rows can keep its pose improvements while clearing the individual slider checks. Solve for the least added correction on remaining P41 support at each vertex. Require the original 27 pose motion targets and hold both source sliders at H9b. Check serialized drift against P41 at all 47 poses. Score the reloaded candidate independently against H9b, including individual sliders.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P42 --p41-report .dv_bench/runs/ws5_cached_20261220_031432_395_p32116/screening.json
```

Run `ws5_cached_20261220_032442_597_p30568` matched the H9b control bytes and all 27 guard scores. The excluded sliders remained at H9b. The remaining supported rows reproduced the quarter-step target at all 66 affected vertices, with maximum serialized pose drift of 0.00000573u across 47 poses. Gorget kept its one spike removal (37 → 36) and the 9.74294u peak, down from 9.80057u. Pose metrics, raw contacts and dense local samples showed no regressions on either panel.

Individual smear increased on six remaining sliders (`BigTorso`, `BreastCenterBig`, `ChestDepth`, `Clavicle_v2`, `LegSpread_v2`, and `PushUp`). Reject P42 and retain H9b. An advisory linear feasibility check found that fixing all eight implicated sliders at once would miss the 0.000001u target tolerance at five vertices, with the worst residual 0.0000733u at vertex 1496. That check used the same exact pose targets and existing edit support. No combined-exclusion candidate was serialized.

## P43 constrain individual smear while preserving the stacked poses

Hypothesis. The P42 correction can be redistributed so the affected triangles stay below the individual-slider smear limit while the 27 guard displacements remain the same. Start from the P42 coefficients and keep the two excluded fields fixed. At vertices on new smear triangles, form a basis of coefficient changes that cancel across all guard weights. Use only existing P42 rows and editable axes. Linearize the anisotropy test for each newly smeared triangle, solve for the smallest coefficient change in that basis, and recheck exact triangle distortion after each step. The combined pose check includes 20 midpoints after sparse OSD reload.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P43 --p42-report .dv_bench/runs/ws5_cached_20261220_032442_597_p30568/screening.json
```

The initial 0.05 coefficient bound was infeasible on the first linearization. Allowing the solver to try successively larger coefficient bounds yielded seven updates with smear counts `13 → 15 → 13 → 24 → 24 → 15 → 2 → 0`. The accepted coefficient bounds ranged from 0.05 to 0.25. The early increases came from triangles outside the current constraint set. Those triangles were added before the next step. The final OSD stayed within 0.00000382u of the source P42 pose motion over all 47 guards and midpoints.

Runs `ws5_cached_20261220_045157_973_p2844` and `ws5_cached_20261220_045312_886_p37836` produced identical OSD bytes and trial records excluding runtime. Both removed the spike at vertex 1500 at BustierXL 0.8, reduced peak growth to 9.74294u, and passed all 47 comparisons and individual slider checks. Forty advisory quarter points exposed one additional smear at BustierXL 0.925, on active triangle 3822 (vertices 1500, 2008 and 1502). The same triangle smeared there in P41 and P42. At the P43 step, its anisotropy was 4.03420 versus 3.96805 for H9b. That result motivated a shorter step.

## P44 shorten the refit to clear the intermediate pose

Hypothesis. Scaling the serialized P43 change to 45% can avoid the quarter-point smear while retaining measurable relief. The strength was chosen from an advisory geometry scan at 75%, 62.5%, 50%, 45%, and 40%. Starting at 45%, reload the OSD and check the 27 original guards, 20 midpoints and 40 quarter points, including local contacts and individual slider geometry. The comparison remains against H9b.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P44 --p43-report .dv_bench/runs/ws5_cached_20261220_045157_973_p2844/screening.json
```

Run `ws5_cached_20261220_045541_188_p34996` kept one spike removal at BustierXL 0.775 and reduced peak growth from 9.80057u to 9.77464u on the standard guards. The smear at 0.925 cleared and there were no contact regressions over 87 poses. Scaling reintroduced four individual smear triangles across BigTorso, BreastsNewSH and SSBBW UltKir body. Peak stretch also rose by 0.00000173u at two Plus poses. Reject P44.

## P45 refit the shorter step

Hypothesis. Applying the P43 individual smear constraints at P44's shorter target motion can clear the reintroduced individual smear while keeping the quarter-point benefit. Keep the P44 existing field support and pose weights. Check source pose drift, all 87 reloaded poses, local samples and the individual slider geometry.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P45 --p44-report .dv_bench/runs/ws5_cached_20261220_045541_188_p34996/screening.json
```

Run `ws5_cached_20261220_045741_346_p29160` reduced the four source smears to two and then zero. The reloaded OSD had no individual slider or clearance regressions and retained the spike removal at BustierXL 0.775. Maximum pose drift vs P44 was 0.00000072u. The two Plus violations remained at the same 0.00000173u stretch increase. Both measured edge 130–869.

## P46 restore the baseline at the regressed Plus edge

Hypothesis. Removing the P45 edit at the endpoints of the unchanged worst edge in the affected Plus poses will clear the serialized stretch regression while retaining the BustierXL improvements. Derive the endpoint mask from the paired edge witnesses in the saved P45 report. Restore H9b at affected endpoints only and reload before scoring all 87 poses and individual slider geometry.

```powershell
python -X utf8 tools/ws5_cached.py ws5_probe_20261220_004511_939_p34188 --verify-zaps --trials P46 --p45-report .dv_bench/runs/ws5_cached_20261220_045741_346_p29160/screening.json
```

Run `ws5_cached_20261220_045944_926_p21280` verified control replay bytes and all 27 guard scores. Only vertex 130 had a correction to restore on edge 130–869. The reloaded OSD passed all 27 standard poses, 20 midpoints, 40 quarter points and the individual slider checks. No raw or local-sample clearance regressions. It removed the spike at vertex 1500 in BustierXL 0.775 with no new spikes. Standard-panel peak stretch fell from 9.80057u to 9.77464u. Maximum correction was 0.26662u. P46 took 93.556s and peaked at 697,200,640 bytes. H9b remains selected because the candidate still exceeds the 4u limit in 21 standard poses. These are cached comparisons.

### Gorget shared slider fit

The Step 5 cached screen used the Gorget capture `ws5_probe_20261220_004511_939_p34188` and the Step 1 shared OSD. The hypothesis was that joint recovery in existing shared slider rows could preserve near-4u stretch and recover H9b clearance. All 27 archived H9b guard scores reproduced. The decoded result retained 4 spike occurrences against 120 in H9b across 87 poses, but reached 4.0347u peak stretch with 1,553 reverse pokes against 457 in H9b. The screen rejected the result across the guard and interpolation panels. See the [retargeting plan](WS5_RETARGETING_PLAN.md#reproduce-the-bounded-gorget-screen) for the command and report location.

### Gorget local contact and stretch follow-up

On the three failing Step 5 poses, the hard stretch tangent model left the same 1.15328u initial contact slack with shared sliders or independent pose edits under a 0.25u per-axis box. The `PlusOnBaphomet@1` reverse-poke witness at body vertex 3553 accounts for the initial bound. Exact rechecks after three updates still rejected clearance. See [the focused screen](WS5_RETARGETING_PLAN.md#focused-contact-and-stretch-feasibility) for the result limits, command and JSON path.

### Gorget clearance-first fit from P18j

A shared slider fit seeded from P18j, followed by one dense-contact refinement, passed the 4u stretch limit and had zero confirmed penetration, penetrating triangles and reverse body poke across all 87 decoded poses. Peak stretch was 3.999909u. The shape gate failed on pose and individual-slider defects. The solve retained P18j's existing support with zero new slider rows and exact protected coordinates. See [the test and commands](WS5_RETARGETING_PLAN.md#clearance-first-gorget-fit-from-p18j).

### Local Gorget geometry recovery

A local repair of the decoded joint fit used shared slider rows with clearance and stretch tangent constraints. Reserving 0.0025u below the edge ceiling yielded 3.998820u peak decoded stretch and zero contact or spikes. New pose-level geometry fell from 724 to 446 occurrences relative to P18j, and individual-slider defects rose from six to ten. The strict geometry gate rejected both tested finalists. See [results and command](WS5_RETARGETING_PLAN.md#local-shape-repair-with-clearance-and-stretch-held).

### Gorget H9b travel and geometry audit

The archived buffered fit passed contact and stretch but failed H9b travel at 22 poses and introduced geometry defects against both H9b and P18j. The stricter repair rerun also failed. See [the reference audit](WS5_RETARGETING_PLAN.md#h9b-and-p18j-reference-audit) and `.dv_bench/runs/ws5_retarget_audit/`. The archived Step 5 trace accepted all five steps and never exercised its rejected-gradient heuristic. The historical gradient driver now halves the trial radius on rejection, rejects collapsed trial geometry and conservatively fails unresolved adaptive triangle hits.

### Buffered Gorget preview and movement references

The owner preview matches the buffered OSD digest. The three supplied views support continued investigation. A cached audit (~6 seconds) compared completed pre-stress and Step 1 supported motion across 87 poses. Both references reject the preview in 66 poses under existing thresholds. See [measurements and command](WS5_RETARGETING_PLAN.md#buffered-gorget-preview-and-movement-references).

### Automated clearance recovery from supported pre-stress

The seedless path used the archived Gorget and Cloak-main caches and no P18j fields. Per-vertex capped recovery lowered body-poke counts by roughly 83% and 82% across 87 poses, with higher stretch and new spikes. A separate LP reduced stretch at the cost of new contact witnesses. See [results and commands](WS5_RETARGETING_PLAN.md#automated-clearance-first-cache-trial).

### Stretch-constrained automatic clearance recovery

Holding an exact length envelope during four recovery updates reversed Gorget's prior stretch increase and lowered its body-poke count. Cloak-main accepted small updates after tightening the blocking tangent planes. Its later shape step reduced stretch and contact further. Both decoded outputs failed production gates. See [measurements and commands](WS5_RETARGETING_PLAN.md#preserve-stretch-limits-during-automatic-recovery).

### Local steps for stretch-constrained clearance recovery

Independent vertices and coupled groups extended their feasible directions within exact incident edge bounds. This improved both decoded candidates relative to the common step but neither passed production checks. See [cached results and commands](WS5_RETARGETING_PLAN.md#local-step-sizes-under-the-stretch-limits).

### Extended local recovery and early checkpoint

Twelve local updates with dense endpoint samples and the cached Judge tolerance lowered decoded body poke on both shapes. An eight-update Gorget recovery followed by the same shape step gave the strongest measured result for clearance and stretch, with zero reverse poke, sub-4u stretch and confirmed penetration confined to PlusOnBaphomet at full load. Geometry and travel still failed. See [the extended recovery tests](WS5_RETARGETING_PLAN.md#extended-local-recovery-with-dense-endpoint-sampling).

### Local Plus contact correction on the eight-update Gorget fit

A shared fit on the remaining Plus contact patch cleared all confirmed penetration with 3.999902u decoded peak stretch over 87 poses. The run used the generated eight-update seed without P18j. Geometry and travel still failed. See [the cached trial and command](WS5_RETARGETING_PLAN.md#local-plus-contact-correction-on-the-eight-update-gorget-fit).

### Geometry repair on the generated Gorget fit

The bounded recurring-triangle repair without P18j reduced geometry defects in a 50% decoded blend while keeping clearance and stretch. Individual-slider geometry and H9b travel remained outside the gates. See [the experiment and commands](WS5_RETARGETING_PLAN.md#repair-recurring-geometry-defects-on-the-generated-gorget-fit).

### Gorget stage trace and update-seven face guard (rejected)

Decoded attribution placed `2,711/2,852` H9b-relative new folds in recovery (`1,880` from updates 6–7) and all `4` spikes in update 8. Adding non-rotation-invariant per-axis face preservation at update 7 removed the 4 spikes and cut new folds to `2,238`, but returned penetrating triangles in 3 poses and introduced `3,652` new smear occurrences vs the clearance control. Rejected. See [stage attribution](WS5_RETARGETING_PLAN.md#decoded-gorget-stage-attribution) and [update-seven results](WS5_RETARGETING_PLAN.md#preserve-clean-faces-during-recovery-update-seven).

### Cloak-main residual localization, source collar refit, and update-eight penalty (rejected)

Dedicated 12-update replay reproduced `351` conf / `1,284` pen tris / `61` poke / `4.001243u` and traced recurring neck hits (`1060`, `1518`) to the authored collar. Applying `ws5_source_collar.py` (`25` authored fields, `68` verts, `0` new support rows) with 12-update recovery reached `165` conf / `678` pen tris / `0` poke / `4.001243u` (`132` fully locked + `12` unsupported non-floor pen tris remain). Adding a non-rotation-invariant soft penalty at update 8 reached `3.999902u` but regressed body poke (`0 → 82`), pen tris (`678 → 2,116`), folds, smears, and crushes. Rejected. See [Cloak-main residual and collar sections](WS5_RETARGETING_PLAN.md#cloak-main-residual-contact-localization).

### Coupled seedless Gorget and rotation-invariant trim benchmark

Native export rejected the uncoupled seedless Gorget due to `0.623700u` `DoubleMelon` group drift. `preserve_group_offsets` fixed drift to `2.38e-7u` (`gorget_seedless_coupled`, preview `ws5_probe_20261221_011053_925_p23980`, `3` native / `9` cached spikes). A bounded `5/16` rotation-invariant ARAP + bending trim (`ws5_gorget_trim.py`, `tip_532_0.3125.osd`, preview `ws5_probe_20261221_021549_434_p14032`) cleared all spikes and contact at `3.999902u` (`2,139/5,503/310` new folds/smears/crushes vs H9b). Owner screenshots confirm no collar clipping, with a remaining visible Winter lower-left tip (`2.585u`) and outer-flap rippling. Current seedless benchmark. See [trim screens](WS5_RETARGETING_PLAN.md#gorget-rotation-invariant-trim-screens).

### Nonlinear acceptance, ARAP recovery, and Experiment A active-clearance control (closed)

Across 87 cached Gorget poses, nonlinear acceptance alone stalled at `1,875` conf / `4,837` pen tris / `465` poke / `4.458145u`; adding ARAP + bending recovery reached `801 / 2,034 / 194` / `4.302742u` with `7,750` new smears. Experiment A (`gorget_active_clearance`, no ARAP) took 8 full updates (`body_poke 1,826 → 0`, `757s`) and ended at `0` conf / `2` pen tris (`0.001475u`) / `0` poke / `4.000038971u` at `PlusOnBaphomet@1` with `10` new spikes vs H9b and `5` slider regressions. Experiment A is closed; Experiment B (one constrained surface restoration from `gorget_seedless_trim`) is next. See [Experiment A and travel policy](WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference).

### Experiment B Gorget surface restoration

Owner run `gorget_restoration_20261221_145819_915` reproduced the verified trim control on all 87 cached poses. The single decoded proposal was rejected. Confirmed vertices, penetrating triangles and body poke occurrences went from `0/0/0` to `958/4,406/496`. Spikes went from `0` to `4`. Peak stretch rose from `3.999902u` to `5.273732u` on edge `481–1645` at `BustierXL@1`.

New folds, smears and crushes versus H9b rose from `2,139/5,503/310` to `9,174/10,128/372`. Eleven individual sliders regressed. The linear solve reported optimal, while the decoded nonlinear objective rose from `8,724.44` to `283,622.56`. Fixed fields stayed exact. Wall time was `125.85s`, peak RSS `894,877,696` bytes. The rejected bytes remain as `proposal.osd`. No candidate was published or previewed. Stop recovery iterations pending the owner's full nonlinear rewrite versus H9b fallback decision.

### Gorget front views after Experiment B

Owner-supplied screenshots of Imperial Light Gorget. Filenames below omit the `BodySlide_` prefix and `.png` extension. Winter and Plus refer to WinterOnBustier and PlusOnBaphomet. The complementary pose in each pair follows the two-pose review request.

| Source | Winter | Plus | Front-view observations |
| --- | --- | --- | --- |
| P18j native shadow | `pCB7eZds39` | `7Rq5Au3aub` | Long asymmetric Winter tip and elongated center. Plus appears covered. |
| Seedless trim preview shadow | `yLeujc1muq` | `MFOly30s7w` | Shorter Winter silhouette with rippled flaps. Plus appears covered with a narrow lower-left point. |
| Installed DV Bench Preview | `cSPr9oOftX` | `SZCahpAjGf` | Two elongated Winter points and a large lower-center skin breakthrough in Plus. |

The installed preview's production provenance is unverified. Framing differs across images. These qualitative comparisons concern the existing previews and carry no Experiment B visual verdict or adoption approval.

### Nonlinear rewrite — synthetic hinge review

The owner authorized the rewrite. Sol built the shared-weight hinge, and Astra independently reran the seven focused tests and the synthetic CLI twice. Reports in `.dv_bench/runs/ws5_nonlinear_review_20261221_180744_851` matched byte for byte. Initial energy was 0.009386234. Positive reduction means lower energy.

| Synthetic model | Fraction | Predicted reduction | Actual reduction | Peak posed movement | Peak clean strain |
| --- | ---: | ---: | ---: | ---: | ---: |
| B linear | 1 | 0.056611 | −0.160961 | 0.373332u | 13.104% |
| Linear at equal fraction | 1/4 | 0.014153 | 0.001181 | 0.093333u | 3.152% |
| Linear with backtracking | 1/8 | 0.007076 | 0.003849 | 0.046667u | 1.564% |
| Quadratic with backtracking | 1/4 | 0.012377 | 0.006310 | 0.090648u | 0.133% |

The quadratic model includes clean-face ARAP curvature at the reference and both displacement penalties. Bending and local restoration enter through first derivatives and exact energy evaluation. Both larger quadratic trials increased the energy. With 0.001u edge slack the accepted scale fell to 1/8. Astra's additional zero-slack check rejected all eight scales with exact fallback. An independent directional derivative check of the modeled penalty Hessian had relative error 2.4e-10.

**Review decision.** Proceed to one isolated Gorget integration. The dense fixture has eight variables and one clean face. Use a matrix-free product and a bounded sparse solver at garment scale. Compare against the dense fixture before using the captured panel. Retain all B export gates and require a strict energy drop from decoded bytes.

```powershell
python -X utf8 -m unittest discover -s tests -p 'test_ws5_retarget_nonlinear.py'
$out = ".dv_bench/runs/ws5_nonlinear_review_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_retarget_nonlinear_synthetic.py --output "$out/synthetic.json"
```

### First nonlinear Gorget screen

Run `gorget_nonlinear_20261221_181111_318` used the same capture, trim SHA, 87 poses, 42 sliders, 6,104 variables and 752 linear constraints as B. A matrix-free ARAP and displacement Hessian replaced the dense fixture model. The sparse product matched the dense reference column by column. On the hinge the 16-iteration Frank–Wolfe approximation accepted 1/4, reducing energy by 0.006154 with 0.051% peak clean strain. All 281 tests passed.

**Cached result — rejected.** The full and half steps raised energy by 4,065.92 and 644.43. The quarter step predicted a 694.57 reduction. Decoding showed 8,724.44 → 8,580.93. Peak movement from trim was 0.149702u. Both control and proposal had zero confirmed penetration, penetrating triangles, poke and spikes. Both peaked at 3.999902u on edge 868–873 at BustierXL@1. All 42 individual sliders passed. Fixed fields stayed exact and group drift was 2.38e-7u.

| Metric | Trim versus H9b | Proposal versus H9b | Newly introduced versus trim | Cleared versus trim |
| --- | ---: | ---: | ---: | ---: |
| Fold | 2,139 | 1,910 | 20 on 9 faces | 265 |
| Smear | 5,503 | 5,202 | 73 on 30 faces | 502 |
| Crush | 310 | 244 | 35 on 4 faces | 97 |

Each cell counts pose occurrences. The comparison references differ. The 128 new occurrences violate the identity gate. BustierXL float counts rose by two each at 0.65, 0.95 and 0.975. Replacement travel was 4.317285u peak and 0.926667u RMS, pending calibration. Runtime 128.16s, peak working set 890,249,216 bytes. Rejected `proposal.osd` SHA-256 `903f5f612255ff451b0c13eac193a917cf389ee1e00c4dafdddd13ffb9d5733b`. No native preview.

Archived reproduction command for the completed run

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_nonlinear_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_nonlinear.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Gorget direction replay

Run `gorget_direction_20261221_183839_823` tested whether a smaller fraction of the saved nonlinear proposal preserves all gates. Both endpoint hashes were pinned. Each trial interpolated the decoded slider fields from trim, then serialized and decoded the result. Every fraction received 87-pose geometry, float and stretch checks. Only 1/256 advanced to full contact, slider and audit checks. Runtime 128.01s, peak working set 878,399,488 bytes. All 284 tests passed.

| Fraction of saved proposal | New occurrences vs trim | Cleared vs trim | Poses with increased float count |
| --- | ---: | ---: | ---: |
| 1/2 | 72 | 389 | 2 |
| 1/4 | 39 | 177 | 1 |
| 1/8 | 24 | 94 | 1 |
| 1/16 | 14 | 44 | 0 |
| 1/32 | 6 | 23 | 0 |
| 1/64 | 1 | 18 | 0 |
| 1/128 | 1 | 7 | 0 |
| 1/256 | 0 | 4 | 0 |

**Astra review.** The sole new defect at 1/128 and 1/64 was smear on face 2581 at `BustierXL@0.85`. An independent bisection on its continuous posed coordinates estimated a crossing near 0.00695 of the saved movement, consistent with the serialized samples. All three corners were editable. Threshold crossings elsewhere can differ because of OSD rounding.

The 1/256 candidate (`f15d348efd8fb8bc1406df96446861e11cf4b4413f9afe9d85944700e782e6be`) cleared BustierXL smear occurrences at 0.375 (3122), 0.825 (3221), 0.975 (2584) and a fold at 0.925 (1437). All four are intermediate samples. H9b-relative folds/smears/crushes were 2,138/5,500/310. No contact or spikes, peak stretch 3.999902u, 42 slider checks clean. Peak posed change from trim was 0.000584u. The 110-vertex patch excludes both ends of the visible tip edge 532–1317. Even the full saved proposal left that edge at 2.585115u at `BustierXL@1`. Keep trim as the visible reference.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_direction_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/gorget_nonlinear_20261221_181111_318/proposal.osd" --verify-zaps --output $out
```

**Native preview.** Initial attempt `ws5_probe_20261221_184108_756_p21064` stopped at selection parity. The zap verifier identified only `Zap Cloak` as unrelated to the Gorget and body. Preview validation now permits exactly the freshly verified unrelated toggles and still compares all reloaded selections exactly. The owner re-enabled the cloak. The successful retry `ws5_probe_20261221_184356_654_p37996` recorded an empty unrelated list. The changed-toggle case has synthetic coverage. All 287 tests passed.

All 27 native scores matched the cached candidate scores exactly, with zero contact or spikes and 3.999902u maximum stretch. Compared with the native trim, only per-pose peak stretch changed at PlusOnBaphomet@0.7 (+0.0000264u), Tier3:DevourmentBelly (−0.0001365u), and Tier3:BVore (−0.0000012u). The four cleared occurrences were between guards. This is a preview-only result. Owner visual sign-off remains open.

```powershell
python -X utf8 tools/ws5_retarget_preview.py .dv_bench/runs/ws5_probe_20261220_004511_939_p34188 .dv_bench/runs/gorget_direction_20261221_183839_823/candidate.osd --label gorget_direction_1_256 --verify-zaps
```

### Gorget edge-ranked patch

**Rejected.** Cached run `gorget_edge_20261221_190245_152` changed only patch selection from the face-ranked control `gorget_nonlinear_20261221_181111_318`. The same trim reproduced exactly. Rank each edge by peak (trim length − H9b length) / max(rest length, 0.25) over 87 poses. Select 24 positive edges in stable order, expand one ring and close coupled groups. Astra independently reproduced all 24 IDs and the 126 editable vertices, 42 shared with the old patch. The diagnostic edge 532–1317 ranked fourth and 532–1804 ranked third. Both were selected automatically.

| Decoded metric | Trim | Face-ranked | Edge-ranked |
| --- | ---: | ---: | ---: |
| Confirmed / triangle / poke / spike occurrences | 0/0/0/0 | 0/0/0/0 | 0/0/0/0 |
| Peak stretch | 3.999902u | 3.999902u | 3.999902u |
| Folds / smears / crushes vs H9b | 2,139/5,503/310 | 1,910/5,202/244 | 2,042/5,342/319 |
| Newly introduced vs trim | — | 128 | 143 |
| Peak movement from trim | — | 0.149702u | 0.128884u |

The edge patch had 5,925 variables and 1,036 constraints. Full and half steps raised energy. The quarter step reduced its own patch energy from 10,917.20 to 10,616.52. Across the panel it introduced 23 folds on 13 faces, 89 smears on 25 faces and 31 crushes on 4 faces versus trim. BustierXL float counts rose 8→10 at 0.65, 20→21 at 0.95 and 20→22 at 0.975. All 42 slider checks passed, fixed fields stayed exact and maximum coupled drift was 2.38e-7u. Runtime 125.56s, peak working set 886,005,760 bytes. All 290 tests passed.

| Tip edge 532–1317 | H9b | Trim | Edge-ranked |
| --- | ---: | ---: | ---: |
| BustierXL@1 | 0.895771u | 2.585115u | 2.585120u |
| WinterOnBustierExact@1 | 0.780731u | 2.168085u | 2.168087u |
| PlusOnBaphomet@1 | 0.612374u | 2.131934u | 2.131934u |

Independent decode of `proposal.osd` (SHA-256 `633a8c5431336ba11e5f6105cd99ec52ff11539828a80f7dc62b8fc2aa3ea108`) confirmed that the endpoints belong to separate coupled groups and have 46, 46 and 50 relative coefficients per unfrozen axis respectively. Actual motion was almost common translation. Maximum endpoint motion was 0.0000661u over the panel. Selection alone failed to shorten the point. Stop before native preview.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_edge_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_edge.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Gorget edge shortening diagnostic

Cached run `gorget_edge_tangent_20261221_190822_597` reproduced the trim and measured the 24 ranked edges at their peak poses. The energy derivative along the negative length gradient favored shortening for 18 edges, opposed it for three and vanished for ranks 1, 3 and 4. Only ranks 5, 6, 17 and 19 lost linearized shortening range to the witness constraints. Runtime 88.99s, peak working set 930,877,440 bytes.

Tip 532–1317 at BustierXL@1 had 92 relative coefficients. All 10 faces touching either endpoint were smaller than the 0.02 rest-area cutoff reused from Judge 1.4. The projected energy gradient vanished on all 92 coefficients. The box-only shortening witness satisfied the full linear constraints and its actual edge norm fell from 2.585115u to 0.898847u. The linearized shortening bound of 2.939082u overshoots zero length. This only demonstrates available motion in the tangent model. The witness was never exported or checked for nonlinear contact.

Astra independently reproduced the 16 original solver iterations and the final pre-export energy of 10,616.514258. No witness row touched those relative coefficients. The directional derivative and its finite difference were zero, and the edge length stayed constant throughout the iterations to seven decimal places. The displacement penalties still penalize motion. These observations justify separating local solver face eligibility from the frozen scoring mask.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_edge_tangent_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_edge_tangent.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Gorget small-face restoration energy

**Rejected.** Run `gorget_edge_small_20261221_193935_057` added 82 faces to the original 240 local ARAP and bending faces. Additional incident faces had to exceed 0.0001 area at rest and in every trim pose. All ten faces incident to 532–1317 entered the local energy. The clean-neighbor terms, 126-vertex patch, 5,925 variables, 1,036 constraints, scoring and gates stayed fixed.

At trim, Astra checked the energy derivative in coefficient direction `-grad(length) / ||grad(length)||²` for 532–1317 at BustierXL@1. Shortening that edge at unit rate raised the objective at 12.264778 per unit (centered finite difference 12.264779). The shape term contributed +19.529842 and weighted bending −7.265063. Other joint directions may behave differently.

The full step raised energy. The half step lowered the decoded patch energy from 13,021.510 to 12,587.693. Both tip endpoints moved approximately +0.249306 Y and −0.249306 Z at BustierXL@1. Independent OSD decode confirmed these lengths.

| Pose | 532–1317 trim → trial | 532–1804 trim → trial |
| --- | ---: | ---: |
| BustierXL@1 | 2.585115 → 2.585118 | 2.091250 → 2.224730 |
| WinterOnBustierExact@1 | 2.168085 → 2.168087 | 1.755742 → 1.858582 |
| PlusOnBaphomet@1 | 2.131934 → 2.118819 | 1.144910 → 1.163387 |

All 87 cached poses retained zero contact and spikes with peak 3.999902u. All 42 sliders passed, fixed fields were exact and float counts never increased. Relative to H9b, folds/smears/crushes went from 2,139/5,503/310 to 2,025/5,132/311. Versus trim the trial introduced 129 folds, 248 smears and 34 crushes across poses. The new identities and increased H9b-relative crush count block preview. Runtime 141.17s, peak working set 988,573,696 bytes. Proposal SHA-256 `7bc0c8e86fb6b4508dd2e2bd023c7255a8626cff78849e6e60a7f93741bbd09b`. All 296 tests passed.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_edge_small_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_edge_small.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Synthetic edge shortening and curvature review

Sol medium tested the same signed two-pose hinge, box, shared and protected coefficients, 16 Frank–Wolfe iterations and eight backtracking fractions in each arm. The automatically selected synthetic tip started at 0.500u in both poses. Its reference lengths were 0.293u in Winter and 0.3675u in Plus. The added energy was half the sum of squared positive length excesses divided by squared rest lengths floored at 0.25u before squaring. Weight 1 was fixed before the first run. Common translation left this penalty invariant.

| Arm | Winter length | Plus length | Winter area retained | Peak adjacent growth | Peak clean strain | Base energy change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base only | 0.500121 | 0.500033 | 98.28% | 0.000727 | 0.044% | −0.002405 |
| First-order edge penalty | 0.008117 | 0.226704 | 0.70% | 0.154581 | 3.399% | +0.027586 |
| Exact active-edge curvature | 0.322394 | 0.402028 | 68.34% | 0.009692 | 0.672% | +0.058767 |
| Curvature and strict base descent | 0.454821 | 0.475351 | 92.44% | 0.002395 | 0.284% | −0.002094 |

The first-order trial reversed the Winter edge's signed projection. Curvature alone still allowed the underlying restoration energy to rise. Requiring strict base descent vetoed the full and half steps. The quarter step lowered combined energy by 0.047269, retained 96.36% of the Plus triangle area and preserved positive edge projections in both poses. Neighbor growth and clean strain still exceeded the control.

Astra reproduced the comparison and independently checked 32 curvature products against centered gradient differences. The maximum error normalized by max(1, product norm) was 6.5e-9. A separate numerical Hessian reproduced the quarter-step lengths. Reports in `ws5_edge_synthetic_review_20261221_200837_079` under the runs folder. Only the guarded arm advanced to a cached trial.

```powershell
$out = ".dv_bench/runs/ws5_edge_synthetic_review_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_retarget_edge_energy_synthetic.py --output "$out/first_order.json"
python -X utf8 tools/ws5_retarget_edge_curvature_synthetic.py --output "$out/curvature.json"
python -X utf8 -m unittest discover -s tests -p 'test_ws5_retarget_edge*synthetic.py'
```

### Guarded Gorget edge penalty

**Cached run rejected.** `gorget_edge_penalty_20261221_201235_065` used the reviewed synthetic guarded-curvature model on the same 24 edges, 126 vertices, 322 local faces, 5,925 shared variables and 1,036 witness rows as the small-face trial. H9b provided each pose's reference lengths. All 87 poses contributed to the one-sided term at weight 1. The full step raised base energy and reached 4.096024u stretch. The half step lowered decoded base energy from 13,021.51 to 12,501.98 and edge penalty from 7,594.67 to 4,349.12.

| Pose | Tip 532–1317 trim → trial | Adjacent 532–1804 trim → trial |
| --- | ---: | ---: |
| BustierXL@1 | 2.585115 → 2.287417 | 2.091250 → 1.767492 |
| WinterOnBustierExact@1 | 2.168085 → 1.935970 | 1.755742 → 1.503462 |
| PlusOnBaphomet@1 | 2.131934 → 1.920076 | 1.144910 → 0.907643 |

Astra independently decoded `proposal.osd` (SHA-256 `2cf7f63824618f1ecec302110f4f9a551af7c0e084f39978e47626ff35c45867`), matched the ranking, patch, edge energies and tip lengths. All selected edge projections stayed positive. Unpenalized edge 531–1803 grew 0.804517u at BustierXL@1. Among faces touching ranked endpoints with trim area above 0.0001, face 239 retained just 7.53% of its trim area at BustierXL@0.125. Normals turned over 90 degrees relative to trim on 17 distinct faces across 690 pose occurrences. This diagnostic measures rotation relative to the posed trim and is separate from Judge fold counts. None of the ten faces touching 532 or 1317 crossed that angle.

Zero contact or spikes, peak stretch 3.999902u. Fixed fields exact. H9b-relative folds/smears/crushes 2,040/4,994/315 versus trim 2,139/5,503/310. Versus trim, 199 new fold, 309 smear and 39 crush occurrences violated the identity gate. Individual slider `SSBBW2 body` introduced smear on face 888. BustierXL@0.875 float count rose 17→18. No native export. Runtime 131.95s, peak working set 1,000,009,728 bytes. All 306 tests passed.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/gorget_edge_penalty_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_gorget_edge_penalty.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Adjacent edge distortion replay

Sol medium replayed the saved guarded proposal in [the diagnostic tool](../tools/ws5_gorget_edge_direction.py). Astra reviewed the decoded results. No solver changes. The full direction in `gorget_edge_direction_20261221_204527_695` kept the ordered 24 edges, 126 vertices and 322-face objective. Of 547 new pose/defect occurrences, 9 were on faces containing ranked edges, 499 on adjacent faces and 39 on faces reached through additional coupled vertices. SSBBW2 body smear 888 includes ranked endpoint 1438. At BustierXL@1, 531 and 1803 moved in opposing directions. Moving either alone increased their separation by 0.394u or 0.406u. Together they added 0.805u.

Across 87 poses and 42 individual sliders, rejected fractions 1/2 through 1/256 received geometry, float, energy and slider checks only. Trim, the saved endpoint and 1/512 received the full cached Judge. At 1/256, PlusOnBaphomet@0.2 added smear 3828, Tier3:BVore added smear 3126 and BustierXL@0.875 added float vertex 531. Moving 1896 alone reproduced the Plus smear in a posed geometry check. Astra independently serialized 1/256 and reproduced both smear IDs, then decoded the 1/512 candidate and confirmed zero new IDs. At 1/512, zero contact and spikes, peak 3.999902u, H9b-relative folds/smears/crushes 2,139/5,501/310. WinterOnBustierExact@1 shortened only 0.000453u. Skip visual review of this fraction. Replacement travel calibration remains pending.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_edge_direction_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_edge_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/gorget_edge_penalty_20261221_201235_065/proposal.osd" --verify-zaps --output $out
```

### Gorget tip-only replay

Astra isolated the saved displacement on the two endpoint groups in posed geometry. Sol medium added `--tip-only` to serialize this one change and veto any motion elsewhere. Run `gorget_tip_only_20261221_204806_329` retained the full patch objective, rankings and checks. The first serialized trial passed the cached screen at full scale. Astra verified SHA-256 `d26cdf4751d6d1395ccb8bbfd8367ea3cb85581a58f4ed17cbefc56bb2ddf43f`, exactly six moved vertices (532/719/1315 and 1316/1317/1803), 0.413093u peak change from trim and zero new pose defects. All 312 tests passed.

Across 87 cached poses the candidate cleared fold IDs 955 and 3826 at PlusOnBaphomet@0.95, with zero contact or spikes and 3.999902u peak stretch. H9b-relative counts 2,137/5,503/310. No individual slider regressions across 42 fields. Base energy fell from 13,021.51 to 12,979.81 and combined energy from 20,616.18 to 20,429.43. Replacement travel remains uncalibrated and release stays on H9b.

| Pose | 532–1317 trim → tip only | 532–1804 trim → tip only |
|---|---|---|
| WinterOnBustierExact@1 | 2.168085 → 1.935970 | 1.755742 → 1.847203 |
| PlusOnBaphomet@1 | 2.131934 → 1.920076 | 1.144910 → 1.163079 |
| BustierXL@1 | 2.585115 → 2.287417 | 2.091250 → 2.205297 |

Edge 531–1803 still grew 0.405557u on BustierXL@1. Face 1492 (531/1803/532) retained 42.71% area at PlusOnBaphomet@1. No opposite normals in the measured neighborhood. Check the lower center point and the adjoining seam for a new kink, pinching or texture stretch.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_tip_only_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_edge_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/gorget_edge_penalty_20261221_201235_065/proposal.osd" --tip-only --verify-zaps --output $out
```

Native preview `ws5_probe_20261221_205027_046_p5548/Gorget_gorget_tip_only_PREVIEW_SHADOW` matched the candidate SHA and all 27 independently rescored cached guard dictionaries exactly. Zero contact or spikes, peak stretch 3.999902u. On PlusOnBaphometExact@1, 532–1317 shortened 1.771550 → 1.597230u and face 1492 retained 47.39% area. Preview reproduction uses the reviewed artifact.

Astra reviewed three owner front views supplied for this preview. Both weight columns show Zap Cloak checked and Zap Gorget clear. WinterOnBustier (wmAMo2TGV1) has a narrow downward point on the viewer-left edge of the center panel. PlusOnBaphomet (zGdLOXBMlD) has a smaller kink there. Wenchbody Bustier XL (0vJyGfndDB) shows a small point at wider framing. No obvious front collar breakthrough. The views alone cannot verify the winning OSD or quantify change against trim. Keep seedless trim as benchmark and isolate endpoint motion next.

```powershell
$root='.dv_bench/runs'
$out='.dv_bench/runs/gorget_tip_only_20261221_204806_329'
if ((Get-FileHash "$out/candidate.osd").Hash -ne 'd26cdf4751d6d1395ccb8bbfd8367ea3cb85581a58f4ed17cbefc56bb2ddf43f') { throw 'Candidate mismatch' }
python -X utf8 tools/ws5_retarget_preview.py "$root/ws5_probe_20261220_004511_939_p34188" "$out/candidate.osd" --label gorget_tip_only --verify-zaps *> "$out/preview.log"
$code=$LASTEXITCODE
Get-Content "$out/preview.log" -Tail 8
exit $code
```

### Gorget endpoint isolation

Sol medium added `--tip-group` to the saved-direction replay. Each run starts at trim and applies only the saved displacement of one verified group. The 126-vertex objective and cached gates are unchanged. Astra independently masked the previous six-vertex OSD, serialized each group, and compared hashes, support, pose counts and measurements against the new replays. All 315 tests passed.

Full-strength values in mesh units. The final column uses the exact Plus pose. The other columns use exact Winter. Drop measures the mean Z of 531 and 533 minus Z of 532. Larger values place the point lower relative to those neighbors.

| Motion | 532–1317 | 532–1804 | 531–1803 | Drop | Plus face 1492 retained |
|---|---:|---:|---:|---:|---:|
| Trim | 2.16809 | 1.75574 | 0.72003 | 1.05951 | 100% |
| 532, 719, 1315 | 2.25257 | 1.84720 | 0.72003 | 1.13800 | 102.30% |
| 1316, 1317, 1803 | 1.85290 | 1.75574 | 1.04148 | 1.05951 | 47.46% |
| Both | 1.93597 | 1.84720 | 1.04148 | 1.13800 | 47.39% |

The Winter point at 532 is the lowest Gorget vertex on trim. Group 532 moves it down 0.07848u. Group 1317 leaves it fixed and lowers 1317 by 0.2154u. Alone it also reproduces the 0.40556u growth on 531–1803 at BustierXL@1 and both cleared fold occurrences at PlusOnBaphomet@0.95. As a front-view approximation Astra sampled the minimum Z over projected mesh edges at 201 X positions within ±0.5u of 532. Neither group raised the lower outline anywhere sampled on exact Winter, exact Plus or BustierXL@1. This projection omits camera perspective and occlusion by other shapes.

- `gorget_group_532_20261221_213409_153` rejected all 11 scales from 1 through 1/1024 on the H9b-relative improvement gate. Full-strength counts matched trim (2,139/5,503/310). Each fraction had geometry, energy, float and 42-slider checks only. No candidate.
- `gorget_group_1317_20261221_213409_153` passed at 1 on 87 cached poses and 42 sliders. Zero contact or spikes, peak 3.999902u, counts 2,137/5,503/310. Candidate SHA-256 `d5ee4fb9b2d1b7a22389fc2996a5a5fd5fa21ca5190e1d6e0147b52d54441522`. Travel calibration remains pending. No native preview or visual review requested for either group.

Run once per endpoint. Exit 1 is expected for 532 with the rejection above.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
foreach ($endpoint in 532, 1317) {
    $out="$root/gorget_group_${endpoint}_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
    Write-Output $out
    python -X utf8 tools/ws5_gorget_edge_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/gorget_edge_penalty_20261221_201235_065/proposal.osd" --tip-group $endpoint --verify-zaps --output $out
    $report = Get-Content -Raw "$out/screening.json" | ConvertFrom-Json
    if ($report.status -notin 'passed','rejected') { throw "Inspect $out/screening.json" }
}
```

### Synthetic tip protrusion

Sol medium implemented [the synthetic diagnostic](../tools/ws5_tip_protrusion_synthetic.py). Astra reran it in `tip_protrusion_20261221_223015_445`. The rim chord defines the tangent. A separate interior anchor defines the inward direction perpendicular to that chord. Signed protrusion is the outward projection of the tip relative to the rim midpoint. Baseline edge length 3u, signed protrusion 1.5u. The 80% per-face area threshold is an experimental warning only.

| Synthetic change | Edge delta | Signed protrusion delta | Distance to rim line | Minimum area retained |
|---|---:|---:|---:|---:|
| Lower upper endpoint | −0.75u | 0 | 1.50u | 75% |
| Lift tip | −0.75u | −0.75u | 0.75u | 75% |
| Rigid 3D motion | 0 | 0 | 1.50u | 100% |
| Tilt interior anchor alone 60° | 0 | −0.75u | 1.50u | 100% |

The stationary tip in the tilt control acquired a −1.299038u normal offset. Astra checked the distance to the infinite rim line using the hypotenuse of signed protrusion and normal offset. It distinguishes tilt from lift here, but loses direction and depends on the rim endpoints. Do not optimize the signed projection alone. Two adjacent triangles compressed under each shortening despite an 8.5× expansion elsewhere when lowering the upper endpoint.

Astra independently checked 512 asymmetric patches with signed heights, out-of-plane offsets and independent rigid transforms (NumPy seed 5321317, maximum absolute projection or delta error below 4e−14u). Opposing 130% and 70% face retention still triggered compression. Coincident and collinear frame controls rejected. Six focused tests and 321 total tests passed. Synthetic only. No solver or asset changes.

```powershell
$out=".dv_bench/runs/tip_protrusion_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_tip_protrusion_synthetic.py --output $out
python -X utf8 -m unittest discover -s tests -p test_ws5_tip_protrusion_synthetic.py
```

### Cached Gorget protrusion

Sol medium implemented [the saved-pose diagnostic](../tools/ws5_gorget_tip_protrusion.py). Astra independently checked signed projections by double cross product, perpendicular distances by triangle height, and face 1492 retention for all four variants on 87 poses in `gorget_tip_measure_20261221_223809_121`. Fixed rim 531/533 and supports 1804/717/1503 had zero drift between variants. On trim, the three projections disagreed in sign on 13 poses. For group 532 and both groups, the anchors disagreed on the direction of change on five poses. The same tip moved farther from the rim line on 78 poses and closer on nine. Group 1317 alone left that distance untouched and compressed at least one incident triangle below 80% retention on 85 poses.

The exact Winter distance increased from 1.60146 to 1.69499u with both groups, exact Plus from 0.68416 to 0.72063u, BustierXL@1 from 1.88867 to 2.00708u. Neither isolated group nor their combination raised any of the 201 front outline samples per pose at these three poses or PlusOnBaphomet@1. Check perpendicular distance together with the lower outline and area retention. Treat the signed projection as supporting evidence only.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_tip_measure_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_tip_protrusion.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/gorget_tip_only_20261221_204806_329/candidate.osd" --verify-zaps --output $out
```

### Gorget vertical trim replay

The hypothesis was that the saved 3/8 trim's Z movement alone on 532/719/1315 can lift the outline without the Plus fold caused by the full change. In a preliminary posed check, replaying both Y and Z on this group alone reproduced fold 3272 on PlusOnBaphomet@0.85. Sol medium added `--vertical-trim` to the replay diagnostic. The saved 5/16 control, directional energies, support checks and acceptance tests remain fixed.

Astra independently serialized and decoded the full Z-only step in `gorget_vertical_review_1797910776888154600` (temporary OSD SHA-256 `7a1735ce4b4c18d127ef55687e57301f44e2b4e4e3dd479512b606482d364c94`). Cached Judge results in `review.json` gave zero contact and spikes, 3.999902u peak stretch and unchanged H9b-relative counts 2,139/5,503/310. All 27 overlapping pose scores matched the prior native trim report. This was a cached comparison. No native run. The point rose on all 87 poses and approached the rim line on 83. At worst, distance increased 0.00783u on PlusOnBaphomet@0.2. Minimum incident area retention was 87.78% on face 1492 at BustierXL@0.625.

| Pose | Lift | Rim distance reduction | Raised outline samples of 201 |
|---|---:|---:|---:|
| WinterOnBustierExact@1 | 0.05145u | 0.04362u | 124 |
| PlusOnBaphometExact@1 | 0.02626u | 0.02230u | 151 |
| BustierXL@1 | 0.06460u | 0.05481u | 135 |

No sampled point fell on these poses or PlusOnBaphomet@1. See `outline.json` in the independent review folder. Projection uses the minimum Z at each X across Gorget edges, without camera perspective or other shapes.

Run `gorget_vertical_20261221_223949_988` reproduced the independent full-step SHA and lift. All 11 serialized fractions from 1 through 1/1024 failed strict H9b-relative improvement and both energy gates. Each received 87-pose geometry and float checks and 42 slider checks. No new defect IDs or individual slider regressions. The replay skipped full scoring after veto. Only the independent full-step check above used the full cached Judge. Base energy rose 13,021.51 → 13,028.53 and combined energy 20,616.18 → 20,673.43 at full scale.

All three full-step float regressions were outside the 27 guards. Vertex 1315 at BustierXL@0.35 raised the count 4→5. Vertex 719 at 0.95 and 0.975 raised it 20→21. Astra matched all three against independent Judge counts. At half scale only 0.975 regressed. At one quarter and below none regressed. These vertices share the tip's motion. No candidate or visual export. Replay 117.30s. All 327 tests passed.

The second command below is expected to return exit 1 with a rejected report.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_vertical_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_edge_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.375.osd" --vertical-trim --verify-zaps --output $out
```

### Gorget lift feasibility and decoded replay

Sol medium implemented the [shared lift probe](../tools/ws5_gorget_lift_feasibility.py). Astra reviewed the physical bounds and added strict-descent replay. Run `gorget_lift_20261221_225752_405` measured 54 supported Y/Z coefficients on 532/719/1315. Limit each coefficient and each posed component to ±0.03u. Require nonnegative Z in 87 poses and maximize the smallest lift on exact Winter, exact Plus and BustierXL@1. None of the 1,036 existing witness rows had a nonzero projection onto the group. This does not establish exact clearance. The first run stopped on a global versus local vertex index error. The corrected implementation checked 261 vertex-pose pairs, exempting 29 already floating.

| Axes | Float limits | Before energy constraints | Base nonincrease | Both nonincreasing |
|---|---|---:|---:|---:|
| Z | Off | 0.030000 | 0 | 0 |
| Z | On | 0.019298 | 0 | 0 |
| Y/Z | Off | 0.030000 | 0.030000 | 0.024839 |
| Y/Z | On | 0.030000 | 0.016227 | 0.013541 |

Astra reproduced the 0.013541u local bound with numerical gradients. Float constraints bind at BustierXL@0.35 (1315) and @0.975 (719). At the linear maximum actual combined energy rose 2.543. Requiring half that lift and maximizing normalized descent of both energies reduced both. Before serialization both directions added a float at 0.35. After rounding the strict descent step had no float changes. Avoid relying on this boundary for clearance.

Astra independently serialized the full strict step and matched the [replay](../tools/ws5_gorget_edge_direction.py) SHA-256 `8c9b29f7e52da9eb9e98dd3fc0cd646c454a730059b2ddbf1868d2ff04728864`. See `review.json` in the feasibility folder. At exact Winter, exact Plus and BustierXL@1, the tip rose 0.00677/0.00677/0.00967u. Rim distance changed +0.00564/−0.00973/+0.00234u. Only 34 of 87 distances fell. Four poses had incident area retention below 80%, worst face 3833 at PlusOnBaphomet@0 retaining 62.32%.

Run `gorget_yz_replay_20261221_230004_396` rejected full scale through 1/1024. All 11 serialized trials failed strict H9b-relative improvement alone, retaining 2,139 folds, 5,503 smears and 310 crushes. All received 87-pose geometry and float checks and 42 slider checks. None reached full Judge or export. Full-step base and combined energies fell from 13,021.51 and 20,616.18 to 13,019.08 and 20,603.84. Diagnostic 125.09s, replay 109.76s, 333 tests passed.

Astra also added first-order rim distance rows to an independent numerical LP. Requiring both lift and distance reduction at least equal to the common target on the three focus poses gave 0.008104u. Adding no distance increase on every other pose gave zero. These are local bounds with the same group and energy restrictions. No asset adoption or solver changes.

Run the diagnostic, then replay the reviewed file below. Report hashes include runtime. The replay returns exit 1 on the documented rejection.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_lift_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_lift_feasibility.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out

$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_yz_replay_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_edge_direction.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" ".dv_bench/runs/gorget_lift_20261221_225752_405/screening.json" --lift-sha eba0573fb1bdd0a4e90699bd661e10d6aeec6d72c02c824430115a9812cb6570 --verify-zaps --output $out
```

### Read-only cross-shape quality review

Freeze individual tip experiments. Sol medium implemented [one evaluator](../tools/ws5_quality_review.py). No weight search, candidate generation, Judge edits or automatic approval. Use the final reports below. Preliminary reports from before the area and float ranking checks are superseded. Each report pins capture and OSD hashes and checks cached replay parity. Hard geometry safety covers contact, spikes and 4u peak stretch. Check protected fields and individual slider regressions separately. Slider contact and native export parity are unverified. Per-pose samples count separately. Compare variants within the same panel only.

The regular tier uses rest area above 0.02. The small tier above 0.0001 through 0.02 reports raw smear and crush only. Area weighting sums rest area by occurrence per metric, with possible overlap. Worst ten entries per metric rank positive anisotropy jumps, lowest candidate/baseline triangle area ratios, increases in eligible float excess beyond 1.5u, and edge growth. Judge 1.4 remains frozen. Review these local extremes and matched owner views before considering promotion.

Astra independently decoded the OSDs and verified the reported worst area ratios, anisotropy jumps, edge growth and peak float increases for all six comparisons. Counts are pose occurrences. Negative deltas mean fewer occurrences. Each area delta is in squared mesh units summed over poses.

| Candidate vs reference | Regular fold / smear / crush net | Corresponding rest-area deltas | Worst regular retention | Peak float excess increase | Peak edge growth |
|---|---|---|---|---|---|
| Gorget nonlinear vs trim | −245 / −429 / −62 | −16.52 / −22.35 / −9.99 | 20.00% | 0.034u | 0.132u |
| Cloak P21f vs H9b | −1312 / −4461 / −875 | −145.37 / −542.56 / −90.06 | 3.19% | 0.102u | 2.262u |
| Cloak recovery vs H9b | +3727 / −3471 / −536 | +449.75 / −544.73 / −39.88 | 0.55% | 2.628u | 4.051u |
| Blades T4 joint_0 vs H9b | +37 / +125 / +1 | +3.52 / +10.09 / +0.21 | 33.64% | 0.133u | 2.953u |

**Gorget.** `quality_gorget_20261222_000435_477`, 87 poses, 170.90s. Trim and nonlinear have zero contact and spikes, peak 3.999902u. No extra individual slider regressions against trim across 42 sliders. Both show five regressing sliders against H9b. Nonlinear removes 736 net regular occurrences versus trim but face 720 retains 20.00% with anisotropy up 198.33 at BustierXL@1. Among 496 small faces, 25 fewer smears and 19 more crushes (−0.444 and +0.282 area). Small face 3134 at BustierXL@0.625 retains 2.92%, anisotropy up 111.83. Six new float occurrences, eleven cleared. Keep trim as visual benchmark. The nonlinear proposal leaves the visible tip endpoints unchanged.

**Cloak-main.** `quality_cloak_20261222_000435_477`, 87 poses, 176.13s. Live verification blocked on Zap Cloak. Archived selection only. H9b, P21f and source recovery respectively had 1102/128/165 confirmations, 3514/484/678 penetrating triangles, 721/4/0 pokes, 101/0/0 spikes and peaks 12.366/7.070/4.001243u. P21f tracks the owner's observed arch clearance. It retains protection findings relative to disk. Recovery had 1111 net additional floats and a severe area loss at face 1513 on PlusOnBaphomet@0.825. No small faces in this band. Neither passes safety.

**Input attribution.** Independently matched recovery locks to source_anchor.osd. Using the saved residual masks and the decoded movement map, 333 non-floor penetrating triangle occurrences split into 132 fully locked, 12 unsupported and 189 with pose-active support. The latter count does not establish solvability. Separately reran the armor origin audit in memory. Authored input alone exceeds the limit on 875 of 2067 protected Blades edge occurrences and 861 of 1358 Steel occurrences. These belong to the source audit. Steel was not candidate-scored.

**Blades T4.** `quality_blades_20261222_000435_438`, 27 guards, 147.57s. The rejected full joint-spike step clears seven net spikes yet adds one penetrating triangle occurrence, raises peak stretch 12.376→12.501u and regresses 16 of 31 changed sliders. No small-face count change. Retain fallback.

All 333 existing tests passed. Synthetic checks exercised small-face weighting, retention and float reporting. No new native export, visual validation, thresholds for adoption or changes to frozen controls.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/quality_gorget_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_quality_review.py "$root/ws5_probe_20261220_004511_939_p34188" --reference "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --candidate nonlinear "$root/gorget_nonlinear_20261221_181111_318/proposal.osd" --panel quarters --verify-zaps --worst 10 --output $out

$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/quality_cloak_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_quality_review.py "$root/ws5_probe_20261220_004318_654_p10968" --candidate P21f "$root/ws5_cached_20261219_215059_442_p25684/P21f-zext/p21f_witness_4.osd" --candidate cloak_source_recovery "$root/ws5_retarget_auto/cloak_source_recovery/auto_diagnostic.osd" --panel quarters --archived-selection --worst 10 --output $out

$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/quality_blades_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_quality_review.py "$root/ws5_probe_20261220_051916_767_p34260" --candidate joint_0 "$root/ws5_cached_20261220_145555_178_p30592/joint_0.osd" --panel guards --verify-zaps --worst 10 --output $out
```

### Multi-pose area retention

Sol medium added [sparse area constraints](../tools/ws5_retarget_area_guard.py) and the [experimental nonlinear entry point](../tools/ws5_gorget_area_guard.py). Astra completed the integration with a linear program that adds the most violated missing pose per face until the solution satisfies the full system. At that point the optimum of the relaxation is also feasible for the full linear program. Retain only tight rows for the next objective and check the full system again. No change to Judge 1.4, H9b, the previous nonlinear control, or the tip experiments.

Use the prior diagnostic warning at 80% as this experiment's trial floor. Compare true triangle area against each pose's trim area. Reject nonpositive dot products with the trim normal, including rotations of 90° or more. Check the exact geometry during backtracking and again after decoding. The rest-area tiers are above 0.02 and above 0.0001 through 0.02. Exclude rest area ≤0.0001 and stop on a collapsed eligible start. The original 110-vertex patch touches 251 regular and 27 small faces, yielding 24,186 pose-face constraints before box pruning.

Astra's synthetic review found maximum absolute derivative error 2.21e−9 on 792 rows and 11 directions. The two-pose test retained 80% area at a 0.006 step where an unguarded 0.03 step collapsed the small triangle. Batched and full LP objectives agreed within 1e−16 across 48 random problems. All 338 tests passed. Historical checks detected 644 below-floor occurrences and 45 nonpositive orientations on the unguarded nonlinear Gorget, 15,302 and 1,045 on Cloak P21f versus H9b, 15,547 and 5,762 on Cloak recovery, and 201 and 57 on Blades joint_0. These historical checks measure previous outputs only. The new solver trial uses Gorget as the first cached benchmark.

**Cached decision.** `gorget_area_guard_20261222_005849_119` rejected solely for new defect identities against trim. Runtime 230.40s versus 128.16s for the prior unguarded screen, about 80% higher. Same 6,104 variables and 752 witnesses. The box left 23,208 area rows. Full and half steps failed exact constraints. The quarter step raised energy. The eighth step decreased it from 8,724.44 to 8,640.19 after serialization. Peak movement 0.09992u. The step size differs from the old quarter step, so the comparison measures the complete guarded method.

Astra independently decoded `proposal.osd` (SHA-256 `c08833ffffcc627e4a3c32a99cb8b7fef0641ad40b3cd202380cbe846f2e1561`), checked every active face and recomputed all new regular defect IDs. See `independent_quality.json` alongside `screening.json`. No sub-80% areas or nonpositive orientations. Both minima occurred at PlusOnBaphomet@1. The prior worst regular example 720 retained 112.94% at BustierXL@1, though its anisotropy remained high at 47.27. Small face 3134 retained 103.09% at BustierXL@0.625.

| Tier | Prior minimum | Guarded minimum | Added / cleared vs trim | Net occurrences | Net rest-area sum by metric |
|---|---:|---:|---:|---:|---|
| Regular | 20.00% | 97.53% | 66 / 413 | −347 | folds −3.391, smears −11.355, crushes −2.725 |
| Small | 2.92% | 98.57% | 21 / 66 | −45 | smears −0.806, crushes 0 |

Across 87 poses, no contact or spikes, peak 3.999902u, no added floats, five cleared. No regressions on 42 individual slider checks versus trim. Fixed fields exact. H9b-relative counts 2,089/5,297/284. Regular totals fell on 78 poses, tied on six and rose by one on Tier3:BVore, BustierXL@0.85 and PlusOnBaphomet@0.375. The 33 new fold occurrences span 15 faces. The maximum change in their face-normal angle from rest was 2.94°, which does not measure neighbor dihedral severity. The 32 new smears peaked at 4.211 on 2581, and the new crush on 2585 reached 0.19938. No native export. Replacement travel remains uncalibrated. Keep trim as visual benchmark.

Expected exit 1 for the recorded rejection.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_area_guard_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_area_guard.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --verify-zaps --output $out
```

### Fold severity after area guarding

Read-only reproduction uses both saved proposal OSD hashes and the 87-pose trim panel. The review recomputed Judge 1.4 fold masks, reproduced every archived new face ID, and recorded the shared-edge dihedral, rest-normal angle, and displacement for each triggering neighbor. Results are in `.dv_bench/runs/gorget_area_guard_20261222_005849_119/fold_review.json`. Each occurrence is one face at one pose. Consecutive samples describe the 0.025-spaced panel. They do not establish continuity between samples.

| Proposal vs trim | New fold occurrences | Unique faces | Affected poses | Largest increase at a triggering dihedral | Longest sampled run |
|---|---:|---:|---:|---:|---|
| Unguarded | 20 | 9 | 9 | 42.08° | Six consecutive BustierXL samples at 0.875–1.000 |
| Area-guarded | 33 | 15 | 17 | 3.27° | Four consecutive PlusOnBaphomet samples at 0.875–0.950 |

The guarded run's 719/3117 pair is flagged on three consecutive BustierXL samples at 0.825–0.875 and once at PlusOnBaphomet@0.8. At BustierXL@0.875 the dihedral eased from 168.23° to 168.06°, while local vertex deviation rose from 0.74174u to 0.78240u across the 0.75u eligibility cutoff. At BustierXL 0.60–0.65, the 541/2583 pair recurs across three samples. It produces the largest guarded increase at 0.65, 99.52° to 102.79°. The only new fold among the four full-preset comparisons (exact Winter, exact Plus, Plus sweep endpoint and BustierXL endpoint) is face 3123 at BustierXL@1. Its kink with 1440 rose 89.69° to 91.66°. No new face/pose IDs overlap the two proposals.

For the guarded output, 21 of 35 face-neighbor crease witness occurrences already exceeded the angle cutoff in trim and became eligible via local displacement. The other 14 cross the angle cutoff. A witness can be counted from both incident faces. The persistent patterns and the pre-existing sharp bends warrant matched inspection. The frozen cached disposition remains rejected.

**Recommended next experiment.** Run one paired, preview-only comparison of the archived guarded proposal and trim, under explicit owner review authorization for this rejected artifact. Check BustierXL@0.65, @0.875 and @1 plus PlusOnBaphomet@0.95. Keep lighting, angle and zoom matched. Look for pronounced changes in drape, creasing or texture near the reported faces. Record whether threshold crossings are perceptible before proposing a solver change or any future experimental review criterion.

```powershell
python -X utf8 .dv_bench/runs/gorget_area_guard_20261222_005849_119/review_folds.py
```

**Paired preview prepared.** Owner approved the preview-only comparison. The guarded native shadow is `.dv_bench/runs/ws5_probe_20261222_013836_100_p35572/Gorget_gorget_area_guard_review_PREVIEW_SHADOW`. Reuse `.dv_bench/runs/ws5_probe_20261221_021549_434_p14032/Gorget_gorget_seedless_trim_PREVIEW_SHADOW` for trim. SHA-256 matched for both OSDs, and the 27 native guard score dictionaries in each preview matched the corresponding cached scores exactly. The intermediate poses are supplied by the shared `Gorget_Fold_Review_Presets` folder alongside the guarded screening report. Preset values were checked against the cached weight panel after XML serialization. Owner reviews in BodySlide with both weight-column cloak zaps checked and Gorget zaps clear. Use matched camera and identical zap choices for both variants.

**Owner front views.** Compared the first batch, treated as the area-guarded shadow, with the follow-up batch, which the owner confirmed was seedless trim. Both weight columns show Zap Cloak checked and Zap Gorget clear. At BustierXL 0.65 (`FUOzmeWge5` vs `EqLvCgB22f`), both show the narrow lower point and similar outer flap shaping. At PlusOnBaphomet 0.95 (`C0uB1HgLR2` vs `z4zCXwwjaK`), both show the center notch and rippled fabric. No obvious new front clipping, tear or repeatable crease difference. Trim is framed larger in both pairs. These front views support a similar overall appearance and cannot settle subtle changes near the flagged faces. Retain trim as the benchmark. Record this as a visual comparison at two poses and retain the cached rejection.

```powershell
$run = '.dv_bench/runs/gorget_area_guard_20261222_005849_119'
$proposal = "$run/proposal.osd"
if ((Get-FileHash -LiteralPath $proposal).Hash -ne 'c08833ffffcc627e4a3c32a99cb8b7fef0641ad40b3cd202380cbe846f2e1561') { throw 'Guarded proposal hash mismatch' }
python -X utf8 tools/ws5_retarget_preview.py '.dv_bench/runs/ws5_probe_20261220_004511_939_p34188' $proposal --label gorget_area_guard_review --verify-zaps *> "$run/paired_preview.log"
$previewExit = $LASTEXITCODE
Get-Content -LiteralPath "$run/paired_preview.log" -Tail 8
exit $previewExit
```

### Sharp dihedral guard

One cached experiment added a crease constraint to the area guard. On neighboring triangles smooth in authored rest geometry, including pairs with small faces, keep the posed dihedral below the Judge's approximately 100° crease threshold whenever trim was already below that threshold. This check is independent of the displacement gate. Already-sharp hinges remain subject to the original checks. The trial uses sparse projected derivatives, verifies true angles during backtracking and after OSD decoding, and uses the same trim, coefficient box, objectives and release criteria as the area-only experiment.

Run `gorget_crease_guard_20261222_015033_526` covered 433 hinges and 32,796 additional pose rows before box pruning. The previous area-only proposal crossed this angular threshold 73 times. The crease-guarded decoded step crossed it zero times and had no orientation reversals. Its worst retained areas were 98.21% regular and 98.33% small, with peak stretch 3.999902u, no contact, spikes or added floats and no regressions on the 42 individual slider checks. The objective fell 8,724.44→8,618.40 at 1/8 of the trial step. Runtime was 312.48s, about 36% longer than area-only.

| Metric against trim | Area only | Area and crease |
|---|---:|---:|
| New fold occurrences | 33 | 19 |
| Net fewer regular occurrences | 347 | 226 |
| Net fewer small smears | 45 | 18 |
| Largest triggering dihedral increase | 3.27° | 1.61° |

Independent OSD decoding reproduced every new fold ID and the area minima. None of the 19 flags occur on the four inspected sweep/exact endpoints. The 719/3117 pair persists on BustierXL 0.80–0.875 as displacement crosses the Judge's cutoff, even as its already-sharp angle eases. At BustierXL 0.875 it changes 168.23°→167.90°. The new proposal still failed the existing identity gate, with 50 new regular occurrences and 276 cleared. Shader, body and native appearance are unverified for this trial. No preview requested. Keep trim as the benchmark. All 339 tests passed. The new projected derivative matched finite differences to 8.14e−8 across 64 synthetic poses and 16 directions.

This run is expected to exit 1 for the recorded rejection.

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$root='.dv_bench/runs'
$out="$root/gorget_crease_guard_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
Write-Output $out
python -X utf8 tools/ws5_gorget_area_guard.py "$root/ws5_probe_20261220_004511_939_p34188" "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd" --crease --verify-zaps --output $out
```

### Consolidated transfer trial

The approved four-shape cached trial uses a shared clearance path with checks for area retention, orientation and sharp creases. The decoded audit reports localized severity against H9b and keeps source blockers visible. It preserves the production release gates and the per-shape fallback.

Batch `ws5_transfer_20261222_021824_960`. The clean-control bypass initially missed the established floor exception and produced a rejected rebuild. After correcting the bypass, the Nordic S2 control retained its exact H9b fields and reproduced the cached guard scores. Its 87-pose audit retained two floor confirmations and four floor triangles, with no pokes or spikes. All 343 tests and the diff check passed.

Gorget and Blades T4 both selected iteration zero. Gorget's 87-pose body-poke count rose from 457 to 1,826 against H9b, with 185 edge occurrences beyond even the authored-aware ceiling and three slider regressions. Blades T4 measured 6,738 over-limit authored-and-fixed edge occurrences on the 27 guards across the whole shape. The older 875 count is restricted to the protected authored-source subset. The decoded Blades proposal exceeded its authored-aware ceiling on 22,101 edge occurrences across 87 poses. Its solve took 480s and used 10.32 GB peak RSS. No standalone restoration or native preview is warranted by these results.

Cloak-main also selected iteration zero. On the archived zap selection its 87-pose body pokes rose from 721 to 3,191. Floor, locked and unsupported face counts were static at 258, 825 and 12 respectively. Pose-active penetrating triangle occurrences rose from 2,419 to 10,364. The previous 132 locked hits refer to the different source-recovery artifact. Its solve used 223s and 5.54 GB peak RSS. Gorget used 164s and 3.35 GB. Cached audits took 49s for Nordic, 183s for Gorget, 156s for Cloak-main and 332s for Blades. The solve stop-loss passed on time and failed to transfer. Keep H9b and pivot to source-level triage with owner Outfit Studio review for future repairs. No canary calibration, native export or confirmation is due from this batch.

Use a fresh batch directory for reproduction. Cloak-main uses the archived zap selection. The other captures verify the live selection against their archived input where needed.

```powershell
$root = '.dv_bench/runs'
$batch = "$root/ws5_transfer_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
$trim = "$root/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd"
python -X utf8 tools/ws5_retarget_pipeline.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$batch/nordic_s2"
python -X utf8 tools/ws5_retarget_pipeline.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$batch/blades_t4"
python -X utf8 tools/ws5_retarget_pipeline.py "$root/ws5_probe_20261220_004511_939_p34188" --reference $trim --output "$batch/gorget"
python -X utf8 tools/ws5_retarget_pipeline.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$batch/cloak_main"
Get-ChildItem -LiteralPath $batch -Filter screening.json -File -Recurse | ForEach-Object {
    Get-Content -Raw -LiteralPath $_.FullName | ConvertFrom-Json | Select-Object capture,status,reasons
}
```

### Preset-scale and pre-stress vs H9b screen

Batch `preset_scale_20261222_032340_758` (`tools/ws5_preset_scale_screen.py`, read-only 27-guard screen). Compares raw `completed_pre` (before H9b's reactive stress pass) against disk `h9b` at uniform pose-weight scales `100%`, `80%`, and `75%` across all six active captures.

| Shape | Scale | Stage | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak | >4u |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gorget | 100% | pre / h9b | 1 / 37 | 645 / 152 | 4108 / 1069 | 205 / 308 | 1280 / 2400 | 4 / 59 | 0 / 0 | 5.466 / 9.801 | 11 / 21 |
| Gorget | 80% | pre / h9b | 0 / 17 | 411 / 54 | 2936 / 487 | 63 / 140 | 812 / 1956 | 7 / 26 | 0 / 4 | 4.345 / 7.809 | 2 / 16 |
| Gorget | 75% | pre / h9b | 0 / 11 | 316 / 34 | 2629 / 284 | 41 / 119 | 704 / 1808 | 7 / 18 | 0 / 5 | 4.065 / 7.311 | 1 / 15 |
| Cloak-main (arch) | 100% | pre / h9b | 2 / 35 | 1162 / 244 | 4015 / 1163 | 134 / 563 | 1515 / 3156 | 45 / 437 | 0 / 3 | 6.930 / 12.366 | 15 / 25 |
| Cloak-main (arch) | 80% | pre / h9b | 0 / 7 | 765 / 110 | 2968 / 795 | 81 / 384 | 877 / 2250 | 23 / 222 | 0 / 2 | 5.505 / 9.837 | 10 / 21 |
| Cloak-main (arch) | 75% | pre / h9b | 0 / 3 | 676 / 67 | 2654 / 638 | 73 / 335 | 705 / 1998 | 20 / 167 | 0 / 2 | 5.150 / 9.206 | 8 / 20 |
| Blades T4 | 100% | pre / h9b | 1600 / 1849 | 1297 / 283 | 14320 / 4064 | 5827 / 8678 | 8549 / 8591 | 508 / 411 | 2017 / 2278 | 11.197 / 12.376 | 25 / 26 |
| Blades T4 | 80% | pre / h9b | 507 / 615 | 581 / 238 | 6634 / 3617 | 4555 / 7000 | 6754 / 7300 | 487 / 497 | 1615 / 1178 | 8.909 / 9.832 | 23 / 23 |
| Blades T4 | 75% | pre / h9b | 339 / 406 | 448 / 199 | 5169 / 3340 | 4182 / 6519 | 6216 / 6919 | 487 / 509 | 1370 / 1007 | 8.338 / 9.196 | 21 / 23 |
| Steel Breastplate | 100% | pre / h9b | 2757 / 2553 | 23931 / 2668 | 7907 / 3122 | 2485 / 3027 | 1646 / 3464 | 65 / 176 | 522 / 2661 | 26.988 / 25.530 | 27 / 27 |
| Steel Breastplate | 80% | pre / h9b | 1898 / 1639 | 21625 / 1933 | 7232 / 2543 | 2210 / 2638 | 1425 / 3038 | 79 / 133 | 340 / 2107 | 21.399 / 20.247 | 27 / 27 |
| Steel Breastplate | 75% | pre / h9b | 1662 / 1398 | 20853 / 1840 | 7011 / 2389 | 2123 / 2502 | 1368 / 2933 | 77 / 129 | 298 / 1970 | 20.004 / 18.928 | 27 / 27 |
| Cloak-upper | 100% | pre / h9b | 0 / 0 | 0 / 0 | 218 / 218 | 60 / 164 | 42 / 74 | 0 / 9 | 0 / 0 | 0.000 / 0.000 | 0 / 0 |
| Cloak-upper | 80% | pre / h9b | 0 / 0 | 0 / 0 | 220 / 220 | 7 / 61 | 19 / 30 | 0 / 2 | 0 / 0 | 0.000 / 0.000 | 0 / 0 |
| Cloak-upper | 75% | pre / h9b | 0 / 0 | 0 / 0 | 220 / 220 | 0 / 40 | 14 / 24 | 0 / 1 | 0 / 0 | 0.000 / 0.000 | 0 / 0 |
| Nordic S2 | 100% | pre / h9b | 0 / 0 | 0 / 0 | 262 / 4 | 111 / 120 | 248 / 263 | 88 / 85 | 9 / 16 | 0.000 / 0.000 | 0 / 0 |
| Nordic S2 | 80% | pre / h9b | 0 / 0 | 0 / 0 | 211 / 4 | 69 / 70 | 228 / 232 | 119 / 121 | 1 / 3 | 0.000 / 0.000 | 0 / 0 |
| Nordic S2 | 75% | pre / h9b | 0 / 0 | 0 / 0 | 196 / 4 | 58 / 60 | 225 / 225 | 123 / 119 | 0 / 1 | 0.000 / 0.000 | 0 / 0 |

Findings: H9b's reactive stress pass clears raw skin clipping (notably Nordic S2 `262→4` and Steel poke `23931→2668`), but creates massive spikes, stretch, folds, smears, and crushes on Gorget (`1→37` spk, `5.466→9.801u`), Cloak-main (`2→35` spk, `6.930→12.366u`), Blades T4 (`+249` spk, `+2851` fold), and Cloak-upper (`60→164` fold for `0` contact gain). Uniform scaling to `75%` drops `pre` to `0` spikes on Gorget (`4.065u`), Cloak-main, Cloak-upper (`0` fold), and Nordic S2, and cuts Blades T4 `pre` spikes `1600→339`.

### Pass A shadow screen

Initial run `pass_a_20261222_040743_805` was invalidated (instance patch on `engine` was bypassed when `ws5_upstream.replay` constructed a fresh `local` `MorphConformEngine` at line 66). Fixed `tools/ws5_pass_a_screen.py` to patch the class method, assert `calls > 0`, and print `Chg` / `Call`.

Verified run `pass_a_20261222_043333_937` (bitwise H9b control parity verified on all six captures):

| Shape | Arm | Spk | Poke | PenC | PenT | Fold | Smear | Crush | Float | Peak | >4u | Chg | Call |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gorget | h9b / cap_step / off | 37 / 37 / 37 | 152 / 152 / 151 | 465 / 465 / 466 | 1069 / 1069 / 1069 | 308 / 308 / 335 | 2400 / 2400 / 2354 | 59 / 59 / 32 | 0 / 0 / 0 | 9.801 / 9.801 / 9.801 | 21 / 21 / 21 | - / 0 / 21 | 49 / 49 / 49 |
| Cloak-main (arch) | h9b / cap_step / off | 35 / 35 / 35 | 244 / 244 / 245 | 365 / 365 / 366 | 1163 / 1163 / 1164 | 563 / 563 / 538 | 3156 / 3156 / 2778 | 437 / 437 / 242 | 3 / 3 / 2 | 12.366 / 12.366 / 12.365 | 25 / 25 / 25 | - / 0 / 23 | 44 / 44 / 44 |
| Cloak-upper | h9b / cap_step / off | 0 / 0 / 0 | 0 / 0 / 0 | 135 / 135 / 135 | 218 / 218 / 218 | 164 / 164 / 152 | 74 / 74 / 56 | 9 / 9 / 2 | 0 / 0 / 0 | 0.000 / 0.000 / 0.000 | 0 / 0 / 0 | - / 0 / 18 | 16 / 16 / 16 |
| Nordic S2 | h9b / cap_step / off | 0 / 0 / 0 | 0 / 0 / 0 | 2 / 2 / 156 | 4 / 4 / 236 | 120 / 120 / 120 | 263 / 263 / 247 | 85 / 85 / 87 | 16 / 16 / 16 | 0.000 / 0.000 / 0.000 | 0 / 0 / 0 | - / 0 / 9 | 22 / 22 / 20 |
| Blades T4 | h9b / cap_step / off | 1849 / 1849 / 1841 | 283 / 283 / 253 | 1249 / 1249 / 1213 | 4064 / 4064 / 4022 | 8678 / 8678 / 7916 | 8591 / 8591 / 8297 | 411 / 411 / 331 | 2278 / 2278 / 2232 | 12.376 / 12.376 / 11.886 | 26 / 26 / 26 | - / 0 / 31 | 71 / 71 / 70 |
| Steel Breastplate | h9b / cap_step / off | 2553 / 2553 / 2462 | 2668 / 2668 / 2836 | 738 / 738 / 781 | 3122 / 3122 / 3174 | 3027 / 3027 / 3101 | 3464 / 3464 / 3608 | 176 / 176 / 165 | 2661 / 2661 / 2640 | 25.530 / 25.530 / 25.202 | 27 / 27 / 27 | - / 0 / 38 | 144 / 144 / 139 |

Verdict: Pass A ruled out as the spike creator. `cap_step` (`12.0→4.0u`) changed `0` sliders on all six shapes. Turning Pass A `off` did not move Gorget/Cloak-main spikes (`37`/`35`) and regressed Nordic S2 (`PenC 2→156`, `PenT 4→236`) and Steel (`Poke +168`, `PenT +52`, `Fold +74`, `Smear +144`). Keep Pass A on.

### Pushout smoothing shadow screen

Verified run `push_smooth_20261222_045257_749` (`tools/ws5_push_smooth_screen.py`, bitwise H9b control parity verified on all six captures). Tests `no_restore` (`MorphEngine.py:2531`), `feather_incl` (`MorphEngine.py:2568`), and `both`.

| Shape | Arm | Spk | Poke | PenC | PenT | Fold | Smear | Crush | Float | Peak | >4u | Chg | Call |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Gorget | h9b | 37 | 152 | 465 | 1069 | 308 | 2400 | 59 | 0 | 9.801 | 21 | - | 49 |
| Gorget | no_restore | 15 | 156 | 533 | 1241 | 297 | 2283 | 19 | 0 | 8.585 | 19 | 21 | 23 |
| Gorget | feather_incl | 29 | 150 | 457 | 1046 | 408 | 2502 | 51 | 6 | 10.315 | 21 | 21 | 45 |
| Gorget | **both** | **12** | **148** | 535 | 1252 | **245** | **2347** | **48** | **0** | **7.933** | **16** | 21 | **23** |
| Cloak-main (arch) | h9b | 35 | 244 | 365 | 1163 | 563 | 3156 | 437 | 3 | 12.366 | 25 | - | 44 |
| Cloak-main (arch) | no_restore | 5 | 275 | 402 | 1292 | 416 | 2883 | 395 | 2 | 9.971 | 22 | 23 | 24 |
| Cloak-main (arch) | feather_incl | 15 | 267 | 380 | 1210 | 449 | 2954 | 316 | 2 | 10.635 | 24 | 23 | 24 |
| Cloak-main (arch) | **both** | **4** | 280 | 400 | 1294 | **364** | **2664** | **300** | **2** | **9.044** | **21** | 23 | **24** |
| Cloak-upper | h9b | 0 | 0 | 135 | 218 | 164 | 74 | 9 | 0 | 0.000 | 0 | - | 16 |
| Cloak-upper | no_restore | 0 | 0 | 135 | 218 | 124 | 79 | 8 | 0 | 0.000 | 0 | 18 | 16 |
| Cloak-upper | feather_incl | 0 | 0 | 135 | 218 | 108 | 64 | 5 | 0 | 0.000 | 0 | 18 | 20 |
| Cloak-upper | **both** | **0** | **0** | **135** | **218** | **87** | **66** | **5** | **0** | **0.000** | **0** | 18 | 20 |
| Nordic S2 | h9b | 0 | 0 | 2 | 4 | 120 | 263 | 85 | 16 | 0.000 | 0 | - | 22 |
| Nordic S2 | no_restore | 0 | 0 | 2 | 4 | 120 | 267 | 84 | 16 | 0.000 | 0 | 15 | 22 |
| Nordic S2 | feather_incl | 0 | 0 | 2 | 4 | 114 | 251 | 84 | 16 | 0.000 | 0 | 15 | 23 |
| Nordic S2 | **both** | **0** | **0** | **2** | **4** | **114** | **253** | **84** | **16** | **0.000** | **0** | 15 | 23 |
| Blades T4 | h9b | 1849 | 283 | 1249 | 4064 | 8678 | 8591 | 411 | 2278 | 12.376 | 26 | - | 71 |
| Blades T4 | no_restore | 1850 | 270 | 1333 | 4284 | 8080 | 8598 | 419 | 2159 | 11.432 | 25 | 31 | 70 |
| Blades T4 | feather_incl | 1845 | 248 | 1304 | 4191 | 8158 | 8769 | 451 | 2419 | 11.931 | 26 | 31 | 76 |
| Blades T4 | both | 1843 | 257 | 1357 | 4320 | 7748 | 8686 | 405 | 2396 | 11.610 | 25 | 31 | 81 |
| Steel Breastplate | h9b | 2553 | 2668 | 738 | 3122 | 3027 | 3464 | 176 | 2661 | 25.530 | 27 | - | 144 |
| Steel Breastplate | no_restore | 2448 | 2480 | 785 | 3111 | 2921 | 3462 | 139 | 2771 | 23.389 | 27 | 38 | 139 |
| Steel Breastplate | feather_incl | 2114 | 3211 | 791 | 3080 | 2274 | 3961 | 148 | 2847 | 25.435 | 27 | 38 | 147 |
| Steel Breastplate | both | 2063 | 2863 | 831 | 3075 | 2204 | 3594 | 126 | 2823 | 24.700 | 27 | 38 | 134 |

Verdict: **Major win — confirmed root cause.** Disabling the `pinned` revert + feathering `adjusted_mask` (`both`) cut Gorget spikes **`37→12` (`-68%`, peak `9.801→7.933u`, calls `49→23`)**, Cloak-main spikes **`35→4` (`-89%`, peak `12.366→9.044u`, calls `44→24`)**, Cloak-upper folds **`164→87` (`-47%`, `0` contact loss)**, Nordic S2 folds **`120→114` (`0` contact loss)**, Blades T4 folds **`8678→7748` (`-930`)**, and Steel spikes **`2553→2063` (`-490`) / folds `3027→2204` (`-823`)**. Tradeoff is modest extra raw skin contact (`Gorget PenT +183`, `Cloak-main +131`, `Blades +256`, `Steel Poke +195`). No production edits or visual review yet — keep H9b until owner approves preview/testing.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/push_smooth_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_053753_634_p36420" --output "$out/cloak_upper.json"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$out/nordic_s2.json"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$out/blades_t4.json"
python -X utf8 tools/ws5_push_smooth_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

### Pushout smoothing at 80% / 75% scale

Verified run `push_smooth_scale_20261222_151656_213` (`tools/ws5_push_smooth_scale_screen.py`, bitwise H9b control parity verified on all six captures). Scores disk `h9b` vs `both` (`no_restore` + `feather_incl`, `MorphEngine.py:2531, 2568`) across uniform pose-weight scales `100%`, `80%`, and `75%`.

| Shape | Scale | Arm | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak | >4u | Calls (h9b/both) |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | h9b / both | 37 / 12 | 152 / 148 | 1069 / 1252 | 308 / 245 | 2400 / 2347 | 59 / 48 | 0 / 0 | 9.801 / 7.933 | 21 / 16 | 49 / 23 (`82.3s`) |
| Gorget | 80% | h9b / both | 17 / 1 | 54 / 67 | 487 / 606 | 140 / 77 | 1956 / 1851 | 26 / 37 | 4 / 3 | 7.809 / 6.310 | 16 / 11 | — |
| Gorget | 75% | h9b / both | 11 / **0** | 34 / 46 | 284 / 454 | 119 / **41** | 1808 / **1723** | 18 / 35 | 5 / 4 | 7.311 / **5.904** | 15 / **10** | — |
| Cloak-main (arch) | 100% | h9b / both | 35 / 4 | 244 / 280 | 1163 / 1294 | 563 / 364 | 3156 / 2664 | 437 / 300 | 3 / 2 | 12.366 / 9.044 | 25 / 21 | 44 / 24 (`86.4s`) |
| Cloak-main (arch) | 80% | h9b / both | 7 / **0** | 110 / 138 | 795 / 872 | 384 / **225** | 2250 / **1695** | 222 / **134** | 2 / **0** | 9.837 / **7.191** | 21 / **15** | — |
| Cloak-main (arch) | 75% | h9b / both | 3 / **0** | 67 / 109 | 638 / 764 | 335 / **195** | 1998 / **1457** | 167 / **104** | 2 / **0** | 9.206 / **6.728** | 20 / **14** | — |
| Cloak-upper | 100% | h9b / both | 0 / 0 | 0 / 0 | 218 / 218 | 164 / 87 | 74 / 66 | 9 / 5 | 0 / 0 | 0.000 / 0.000 | 0 / 0 | 16 / 20 (`13.2s`) |
| Cloak-upper | 80% | h9b / both | 0 / 0 | 0 / 0 | 220 / 220 | 61 / 13 | 30 / 23 | 2 / 1 | 0 / 0 | 0.000 / 0.000 | 0 / 0 | — |
| Cloak-upper | 75% | h9b / both | 0 / **0** | 0 / **0** | 220 / **220** | 40 / **0** | 24 / **19** | 1 / **0** | 0 / **0** | 0.000 / **0.000** | 0 / **0** | — |
| Nordic S2 | 100% | h9b / both | 0 / 0 | 0 / 0 | 4 / 4 | 120 / 114 | 263 / 253 | 85 / 84 | 16 / 16 | 0.000 / 0.000 | 0 / 0 | 22 / 23 (`34.7s`) |
| Nordic S2 | 80% | h9b / both | 0 / 0 | 0 / 0 | 4 / 4 | 70 / 71 | 232 / 233 | 121 / 120 | 3 / 3 | 0.000 / 0.000 | 0 / 0 | — |
| Nordic S2 | 75% | h9b / both | 0 / **0** | 0 / **0** | 4 / **4** | 60 / **60** | 225 / 227 | 119 / **118** | 1 / **1** | 0.000 / **0.000** | 0 / **0** | — |
| Blades T4 | 100% | h9b / both | 1849 / 1843 | 283 / 257 | 4064 / 4320 | 8678 / 7748 | 8591 / 8686 | 411 / 405 | 2278 / 2396 | 12.376 / 11.610 | 26 / 25 | 71 / 81 (`193.9s`) |
| Blades T4 | 80% | h9b / both | 615 / 614 | 238 / 214 | 3617 / 3754 | 7000 / 6184 | 7300 / 7233 | 497 / 459 | 1178 / 1261 | 9.832 / 9.237 | 23 / 23 | — |
| Blades T4 | 75% | h9b / both | 406 / **400** | 199 / **184** | 3340 / 3428 | 6519 / **5723** | 6919 / **6793** | 509 / **442** | 1007 / 1065 | 9.196 / **8.644** | 23 / **22** | — |
| Steel Breastplate | 100% | h9b / both | 2553 / 2063 | 2668 / 2863 | 3122 / 3075 | 3027 / 2204 | 3464 / 3594 | 176 / 126 | 2661 / 2823 | 25.530 / 24.700 | 27 / 27 | 144 / 134 (`111.9s`) |
| Steel Breastplate | 80% | h9b / both | 1639 / 1064 | 1933 / 1960 | 2543 / 2548 | 2638 / 1963 | 3038 / 3119 | 133 / 108 | 2107 / 2191 | 20.247 / 19.227 | 27 / 27 | — |
| Steel Breastplate | 75% | h9b / both | 1398 / **844** | 1840 / **1810** | 2389 / 2402 | 2502 / **1892** | 2933 / 2995 | 129 / **108** | 1970 / 2023 | 18.928 / **17.862** | 27 / 27 | — |

Verdict: **Decisive compounding win.** Combining the 2-line `both` fix with `75%` preset scale drives **Gorget** (`37→0` spk, `308→41` fold, `9.801→5.904u`), **Cloak-main** (`35→0` spk, `3→0` float, `563→195` fold, `12.366→6.728u`), and **Cloak-upper** (`0` spk/fold/crush, `220` PenT) completely spike-free; **Nordic S2** stays clean (`0` spk/poke, `4` PenT); **Blades T4** drops `1849→400` spk (`-78%`) and `8678→5723` fold; **Steel** drops `2553→844` spk (`-67%`, and beats `75%` H9b on spikes `-554`, poke `-30`, fold `-610`, crush `-21`, peak `-1.065u`). Even at `80%`, Cloak-main hits `0` spikes and Gorget hits `1`. Keep H9b until owner approves preview / adoption check.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$root = '.dv_bench/runs'
$out = "$root/push_smooth_scale_$(Get-Date -Format yyyyMMdd_HHmmss_fff)"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_053753_634_p36420" --output "$out/cloak_upper.json"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$out/nordic_s2.json"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$out/blades_t4.json"
python -X utf8 tools/ws5_push_smooth_scale_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

### High-scale smoothing and coarse stretch screen (100% / 90%)

Verified run `high_scale_20261222_154848_840` (`tools/ws5_high_scale_screen.py`, bitwise H9b control parity verified on all six captures). Tests isolated arms on top of `both` (`no_restore` + `feather_incl`, `MorphEngine.py:2531, 2568`) at `100%` and `90%`:
- `ssmt` (`strong_smooth`): `STRESS_SMOOTH_HOPS=4, ITERS=6, FACTOR=0.45, FEATHER_HOPS=3, FEATHER_ITERS=4`.
- `crse` (`coarse_stretch`): `converter.ENABLE_COARSE_STRETCH_FIX = True` (`ratio=2.6, iters=16, min_len=4.5, min_dev=2.5, max_edge_add=6.0, target_sliders=None`).
- `s+cr` (`smooth_and_coarse`): both together.

| Shape | Scale | Arm | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak | >4u | Calls/LPS/Chg |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | h9b | 37 | 152 | 1069 | 308 | 2400 | 59 | 0 | 9.801 | 21 | `49/lps5` |
| Gorget | 100% | both | 12 | 148 | 1252 | 245 | 2347 | 48 | 0 | 7.933 | 16 | `23/lps0/chg21` |
| Gorget | 100% | ssmt | **3** | 153 | 1258 | **235** | **1955** | **34** | 13 | **6.254** | **13** | `23/lps0/chg21` |
| Gorget | 100% | crse | 12 | 148 | 1252 | 245 | 2347 | 48 | 0 | 7.933 | 16 | `23/lps0/chg21` |
| Gorget | 90% | h9b | 24 | 102 | 778 | 228 | 2198 | 38 | 1 | 8.805 | 19 | — |
| Gorget | 90% | both | 5 | 106 | 913 | 154 | 2107 | 35 | 1 | 7.121 | 14 | — |
| Gorget | 90% | ssmt | **0** | 107 | 927 | 160 | **1696** | **26** | 15 | **5.612** | **9** | — |
| Cloak-main (arch) | 100% | h9b | 35 | 244 | 1163 | 563 | 3156 | 437 | 3 | 12.366 | 25 | `44/lps5` |
| Cloak-main (arch) | 100% | both | 4 | 280 | 1294 | 364 | 2664 | 300 | 2 | 9.044 | 21 | `24/lps0/chg23` |
| Cloak-main (arch) | 100% | ssmt | **2** | 268 | 1207 | **180** | **1791** | **153** | 85 | **7.443** | **18** | `24/lps0/chg23` |
| Cloak-main (arch) | 100% | crse | 4 | 280 | 1294 | 364 | 2664 | 300 | 2 | 9.044 | 21 | `24/lps0/chg23` |
| Cloak-main (arch) | 90% | h9b | 18 | 172 | 980 | 474 | 2713 | 333 | 1 | 11.101 | 23 | — |
| Cloak-main (arch) | 90% | both | 1 | 215 | 1073 | 298 | 2207 | 208 | 1 | 8.117 | 19 | — |
| Cloak-main (arch) | 90% | ssmt | **0** | 213 | 1013 | **142** | **1440** | **117** | 47 | **6.675** | **14** | — |
| Cloak-upper | 100% | h9b / both / ssmt | 0 / 0 / **0** | 0 / 0 / **0** | 218 / 218 / **196** | 164 / 87 / **65** | 74 / 66 / **46** | 9 / 5 / **1** | 0 / 0 / **0** | 0.000 | 0 | `16 / 20 / 19` (`lps0`) |
| Cloak-upper | 90% | h9b / both / ssmt | 0 / 0 / **0** | 0 / 0 / **0** | 220 / 220 / **203** | 109 / 49 / **25** | 50 / 41 / **30** | 7 / 2 / **0** | 0 / 0 / **0** | 0.000 | 0 | — |
| Nordic S2 | 100% | h9b / both / ssmt | 0 / 0 / **0** | 0 / 0 / **0** | 4 / 4 / **4** | 120 / 114 / **112** | 263 / 253 / **245** | 85 / 84 / **81** | 16 / 16 / **16** | 0.000 | 0 | `22 / 23 / 23` (`lps0`) |
| Nordic S2 | 90% | h9b / both / ssmt | 0 / 0 / **0** | 0 / 0 / **0** | 4 / 4 / **4** | 90 / 92 / **90** | 246 / 247 / **245** | 101 / 99 / **96** | 5 / 6 / 6 | 0.000 | 0 | — |
| Blades T4 | 100% | h9b / both | 1849 / 1843 | 283 / 257 | 4064 / 4320 | 8678 / 7748 | 8591 / 8686 | 411 / 405 | 2278 / 2396 | 12.376 / 11.610 | 26 / 25 | `71/lps3`, `81/lps3` |
| Blades T4 | 100% | ssmt / crse / s+cr | 1817 / **1766** / **1746** | 253 / 257 / 269 | 4275 / 4324 / 4284 | **7431** / 7726 / 7539 | **8508** / 8867 / 8812 | **387** / 426 / 398 | 2655 / 2451 / 3233 | **11.447** / 11.694 / 11.475 | 25 / 25 / 25 | `42/lps0`, `72/lps10`, `72/lps10` |
| Blades T4 | 90% | h9b / both | 1162 / 1158 | 260 / 248 | 3868 / 4080 | 7932 / 7075 | 7965 / 8008 | 453 / 429 | 1656 / 1764 | 11.104 / 10.423 | 25 / 25 | — |
| Blades T4 | 90% | ssmt / crse / s+cr | 1121 / **1086** / **1065** | 239 / 247 / 256 | 4024 / 4089 / 4073 | **6711** / 7073 / 6886 | **7688** / 8185 / 8046 | **373** / 451 / 382 | 1941 / 1795 / 2339 | **10.277** / 10.491 / 10.298 | 25 / 25 / **24** | — |
| Steel Breastplate | 100% | h9b / both | 2553 / 2063 | 2668 / 2863 | 3122 / 3075 | 3027 / 2204 | 3464 / 3594 | 176 / 126 | 2661 / 2823 | 25.530 / 24.700 | 27 / 27 | `144/lps21`, `134/lps17` |
| Steel Breastplate | 100% | ssmt / crse / s+cr | 1545 / **1513** / **1104** | 5618 / **2498** / 4137 | 3030 / 3071 / **2876** | 1476 / 2007 / **1297** | **3334** / 4021 / 3604 | **77** / 136 / **77** | 3152 / **2773** / 3411 | 22.505 / **21.395** / **20.696** | 27 / 27 / 27 | `141/lps15`, `148/lps51`, `140/lps45` |
| Steel Breastplate | 90% | h9b / both | 2101 / 1561 | 2261 / 2383 | 2805 / 2798 | 2854 / 2096 | 3274 / 3350 | 143 / 112 | 2390 / 2529 | 22.888 / 21.961 | 27 / 27 | — |
| Steel Breastplate | 90% | ssmt / crse / s+cr | 1057 / **1023** / **669** | 4613 / **2000** / 3157 | 2749 / 2783 / **2640** | 1365 / 1947 / **1195** | **3136** / 3768 / 3403 | **72** / 135 / **61** | 2918 / **2508** / 3167 | 19.996 / **19.010** / **18.453** | 27 / 27 / 27 | — |

Verdict: **Clear split between two complementary levers.** `ssmt` drives **Gorget** and **Cloak-main** down to **`0` spikes at 90%** (`3`/`2` at 100%) and improves every metric on **Cloak-upper** and **Nordic S2**, **but** wide uniform smoothing lifts **`Float`** (`Gorget 0→13`/`1→15`, `Cloak-main 2→85`/`1→47`) and **causes massive `Poke` regression on Steel (`2863→5618`, `+2755` at 100%)** by flattening pushout over high-curvature regions. Conversely, **`crse` (`ENABLE_COARSE_STRETCH_FIX=True`)** never triggered (`lps0`) on Gorget/Cloak-main/Cloak-upper/S2, yet was a **big clean win on armor**: Steel `Spk -550`, `Poke -365`, `Float -50`, `Peak -3.305u` (`lps51`), and Blades T4 `Spk -77` (`lps10`). Note `s+cr` was identical to `ssmt` on all 4 non-armor shapes (`lps0`). Keep H9b until owner approves preview/testing.

```powershell
$root = ".dv_bench\runs"
$out  = "$root\high_scale_$(Get-Date -Format 'yyyyMMdd_HHmmss_fff')"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_053753_634_p36420" --output "$out/cloak_upper.json"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$out/nordic_s2.json"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$out/blades_t4.json"
python -X utf8 tools/ws5_high_scale_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

### Spike-guard screen (100% / 90%)

Verified run `spike_guard_20261222_162254_432` (`tools/ws5_spike_guard_screen.py`, bitwise H9b control parity verified on all six captures). Tests three isolated non-smoothing guards on top of `b+cr` (`both` + `ENABLE_COARSE_STRETCH_FIX=True`):
- `outl`: tighter `smooth_outliers` clamp (`6` iters, `1.15*avg_e`, `0.25/0.75` blend) in `_compute_pushout_vector`.
- `lwcap`: caps low-weight (`w < 0.50`) `delta_add` norm at `2.5u` in `calibrate_stacked_stress_pose:2781`.
- `spkpl`: Judge `1.4` corner rule (`vert_dev >= 2.5`) + safe `|w| >= 0.35` floor in `_limit_pose_spikes:1985, 2056`.

| Shape | Scale | Arm vs `b+cr` | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak | >4u | Calls `p/c/s/lps` |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | `b+cr` | 12 | 148 | 1252 | 245 | 2347 | 48 | 0 | 7.933 | 16 | `23/10/8/lps0` |
| Gorget | 100%/90% | `outl` / `lwcap` / `spkpl` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `23/10/8/lps0` |
| Cloak-main (arch) | 100% | `b+cr` | 4 | 280 | 1294 | 364 | 2664 | 300 | 2 | 9.044 | 21 | `24/10/8/lps0` |
| Cloak-main (arch) | 100%/90% | `outl` / `lwcap` / `spkpl` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `24/10/8/lps0` |
| Cloak-upper | 100%/90% | `outl` / `lwcap` / `spkpl` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `20/10/8/lps0` |
| Nordic S2 | 100%/90% | `outl` / `lwcap` / `spkpl` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `23/10/8/lps0` |
| Blades T4 | 100% | `b+cr` | 1766 | 257 | 4324 | 7726 | 8867 | 426 | 2451 | 11.694 | 25 | `72/20/20/lps10` |
| Blades T4 | 100%/90% | `outl` / `lwcap` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `72/20/20/lps10` |
| Blades T4 | 100% | `spkpl` (`d_ref`) | `-2` | `+8` | `-6` | `+46` | `+42` | `+15` | `+18` | `-0.135` | `+0` | `78/20/20/lps5` |
| Blades T4 | 90% | `spkpl` (`d_ref`) | `+8` | `+5` | `+4` | `+44` | `+47` | `+22` | `+23` | `-0.119` | `+0` | — |
| Steel Breastplate | 100% | `b+cr` | 1513 | 2498 | 3071 | 2007 | 4021 | 136 | 2773 | 21.395 | 27 | `148/20/20/lps51` |
| Steel Breastplate | 100% | `outl` (`d_ref`) | `-2` | `+0` | `+0` | `-1` | `-3` | `+0` | `-1` | `+0.000` | `+0` | `148/20/20/lps52` |
| Steel Breastplate | 90% | `outl` (`d_ref`) | `-6` | `+0` | `+0` | `-4` | `+0` | `-2` | `+0` | `+0.000` | `+0` | — |
| Steel Breastplate | 100%/90% | `lwcap` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0` | `+0.000` | `+0` | `148/20/20/lps51` |
| Steel Breastplate | 100% | `spkpl` (`d_ref`) | `-100` | `+1607` | `-5` | `-236` | `-373` | `-31` | `+54` | `+3.779` | `+0` | `142/20/20/lps49` |
| Steel Breastplate | 90% | `spkpl` (`d_ref`) | `-34` | `+1504` | `+15` | `-272` | `-359` | `-37` | `+22` | `+3.390` | `+0` | — |

Verdict: **All three non-smoothing guards closed / ruled out.** `lwcap` was a pure no-op (`+0` everywhere); `outl` barely moved Steel (`-2/-6` spk) and was `+0` everywhere else; `spkpl` regressed Blades T4 (`+46` fold, `+8` spk at 90%) and blew up Steel (`Poke +1607`, `Peak +3.779u`). This proves the remaining spikes under `both` are multi-vertex pushout ridges, which explains why `ssmt` alone cut them to `0` at 90% (`3`/`2` at 100%). Keep H9b until owner approves preview/testing.

```powershell
$root = ".dv_bench\runs"
$out  = "$root\spike_guard_$(Get-Date -Format 'yyyyMMdd_HHmmss_fff')"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_053753_634_p36420" --output "$out/cloak_upper.json"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$out/nordic_s2.json"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$out/blades_t4.json"
python -X utf8 tools/ws5_spike_guard_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

### Interior vs feather smoothing split screen (100% / 90%)

Verified run `smooth_split_20261222_170719_310` (`tools/ws5_smooth_split_screen.py`, bitwise H9b control parity verified on all six captures). Isolates interior vs post-loop feather smoothing on top of `b+cr` (`both` + `ENABLE_COARSE_STRETCH_FIX=True`):
- `b+cr`: `(3, 3, 0.35 | 2, 2)` baseline.
- `int_s`: `(4, 6, 0.45 | 2, 2)` strong interior only (in-loop).
- `fth_s`: `(3, 3, 0.35 | 3, 4)` strong feather only (post-loop).
- `mid_i`: `(3, 6, 0.45 | 2, 2)` tight-hop strong interior.
- `fth_0`: `(4, 6, 0.45 | 2, 0)` strong interior, zero post-loop feather.

| Shape | Scale | Arm | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak | >4u | Calls/LPS |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | h9b / `b+cr` | 37 / 12 | 152 / 148 | 1069 / 1252 | 308 / 245 | 2400 / 2347 | 59 / 48 | 0 / 0 | 9.801 / 7.933 | 21 / 16 | `49/5`, `23/0` |
| Gorget | 100% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | **4** / 8 / **4** / 5 | **147** / 154 / **147** / 151 | 1254 / 1236 / 1262 / 1265 | 231 / **219** / 226 / 277 | **2097** / 2379 / 2114 / 2117 | 52 / **34** / 43 / 48 | 11 / **0** / 11 / 6 | **6.440** / 7.356 / 6.462 / 6.749 | **13** / 16 / 14 / 14 | `23/lps0` |
| Gorget | 90% | h9b / `b+cr` | 24 / 5 | 102 / 106 | 778 / 913 | 228 / 154 | 2198 / 2107 | 38 / 35 | 1 / 1 | 8.805 / 7.121 | 19 / 14 | — |
| Gorget | 90% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | **0** / 3 / **0** / 1 | 103 / 108 / **102** / 104 | 926 / 911 / 930 / 940 | 157 / **135** / 151 / 172 | **1824** / 2120 / 1848 / 1863 | 49 / **33** / 36 / 45 | 11 / **2** / 10 / 6 | **5.780** / 6.603 / 5.800 / 6.058 | **9** / 13 / **9** / 11 | — |
| Cloak-main (arch) | 100% | h9b / `b+cr` | 35 / 4 | 244 / 280 | 1163 / 1294 | 563 / 364 | 3156 / 2664 | 437 / 300 | 3 / 2 | 12.366 / 9.044 | 25 / 21 | `44/5`, `24/0` |
| Cloak-main (arch) | 100% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | **2** / 3 / **2** / **2** | 263 / 280 / 281 / **257** | 1228 / 1289 / 1309 / 1229 | **227** / 319 / 238 / 244 | **2001** / 2344 / 2007 / 2371 | **186** / 251 / 187 / 334 | 65 / **11** / 60 / 38 | **7.608** / 8.435 / 7.618 / 8.054 | **19** / 20 / **19** / **19** | `24/0`, `23/0` |
| Cloak-main (arch) | 90% | h9b / `b+cr` | 18 / 1 | 172 / 215 | 980 / 1073 | 474 / 298 | 2713 / 2207 | 333 / 208 | 1 / 1 | 11.101 / 8.117 | 23 / 19 | — |
| Cloak-main (arch) | 90% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | **0** / 1 / **0** / 1 | **205** / 222 / 222 / 210 | 1015 / 1074 / 1087 / 1007 | **183** / 258 / 190 / 196 | **1591** / 1911 / 1598 / 1929 | **128** / 168 / 132 / 257 | 31 / **6** / 30 / 15 | **6.826** / 7.570 / 6.836 / 7.228 | **15** / 16 / **15** / 16 | — |
| Cloak-upper | 100% | `b+cr` / **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 0 | 0 | 218 / **199** / 218 / 218 / 205 | 87 / 86 / **76** / 86 / 171 | 66 / **53** / 58 / **53** / 85 | 5 / **3** / **3** / **3** / 9 | 0 | 0.000 | 0 | `20/19/19/19/16` |
| Cloak-upper | 90% | `b+cr` / **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 0 | 0 | 220 / **204** / 220 / 220 / 208 | 49 / 35 / **27** / 35 / 107 | 41 / **31** / 33 / 32 / 49 | 2 / **1** / **1** / **1** / 5 | 0 | 0.000 | 0 | — |
| Nordic S2 | 100% | `b+cr` / **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 0 | 0 | 4 | 114 / 114 / **112** / 114 / 118 | 253 / **245** / 252 / 248 / 264 | 84 / **81** / **81** / **81** / 83 | 16 | 0.000 | 0 | `23/23/23/23/22` |
| Nordic S2 | 90% | `b+cr` / **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 0 | 0 | 4 | 92 / 91 / 90 / 91 / **88** | 247 / 246 / 245 / **243** / 249 | 99 / 99 / **97** / 99 / 100 | 6 / 6 / 6 / 6 / **5** | 0.000 | 0 | — |
| Blades T4 | 100% | h9b / `b+cr` | 1849 / 1766 | 283 / 257 | 4064 / 4324 | 8678 / 7726 | 8591 / 8867 | 411 / 426 | 2278 / 2451 | 12.376 / 11.694 | 26 / 25 | `71/3`, `72/10` |
| Blades T4 | 100% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 1735 / 1764 / 1739 / **1724** | 270 / **264** / 273 / 268 | 4251 / 4340 / **4240** / 4276 | 7652 / 7733 / **7638** / 8133 | 8793 / 8917 / **8788** / 8789 | 453 / 491 / **447** / 459 | 2806 / 2744 / 2797 / **2344** | **11.519** / 11.580 / **11.518** / 11.761 | 25 | `72/lps8/8/8/5` |
| Blades T4 | 90% | h9b / `b+cr` | 1162 / 1086 | 260 / 247 | 3868 / 4089 | 7932 / 7073 | 7965 / 8185 | 453 / 451 | 1656 / 1795 | 11.104 / 10.491 | 25 | — |
| Blades T4 | 90% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 1064 / 1088 / 1069 / **1050** | **227** / 242 / 231 / 272 | 4069 / 4123 / 4061 / **4028** | **6933** / 6994 / 6939 / 7394 | 8049 / 8178 / **8036** / 8131 | 438 / 489 / **437** / 477 | 2024 / 2000 / 2017 / **1668** | **10.336** / 10.391 / **10.335** / 10.552 | 25 | — |
| Steel Breastplate | 100% | h9b / `b+cr` | 2553 / 1513 | 2668 / 2498 | 3122 / 3071 | 3027 / 2007 | 3464 / 4021 | 176 / 136 | 2661 / 2773 | 25.530 / 21.395 | 27 | `144/21`, `148/51` |
| Steel Breastplate | 100% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | **1162** / 1182 / **1162** / 1324 | **3312** / 3668 / 3337 / 3723 | 2967 / 3050 / **2924** / 2940 | 1335 / 1530 / **1221** / 1555 | 3610 / 4071 / 3626 / **3157** | **77** / 133 / 99 / 87 | 3135 / **3020** / 3194 / 3029 | **20.141** / 20.528 / 20.441 / 21.677 | 27 | `148/46`, `143/43`, `141/45`, `148/50` |
| Steel Breastplate | 90% | h9b / `b+cr` | 2101 / 1023 | 2261 / 2000 | 2805 / 2783 | 2854 / 1947 | 3274 / 3768 | 143 / 135 | 2390 / 2508 | 22.888 / 19.010 | 27 | — |
| Steel Breastplate | 90% | **`int_s`** / `fth_s` / `mid_i` / `fth_0` | 719 / 756 / **711** / 917 | 2543 / 2878 / **2539** / 3060 | 2693 / 2744 / **2636** / 2681 | 1249 / 1482 / **1133** / 1478 | 3421 / 3889 / 3425 / **2941** | **80** / 138 / 94 / 94 | 2914 / 2793 / 2969 / **2709** | **17.957** / 18.307 / 18.229 / 19.217 | 27 | — |

Verdict: **Decisive attribution — `int_s` (`4/6/0.45 | 2/2` + `both` + `crse`) is the new best candidate.** Post-loop feather `(2, 2)` is strictly essential (`fth_0` hurt folds/Steel everywhere), while widening feather (`fth_s`) caused most of the `Poke` blowup (`+1170` vs `+814`) with minimal spike benefit. `int_s` hits **`0` spikes at 90%** on Gorget (`4`/`0`) and Cloak-main (`2`/`0`), sweeps Cloak-upper and Nordic S2, and **beats `ssmt` everywhere on armor** (Steel `Spk 2553→1162 / 2101→719`, cutting `Poke` **`5618→3312`** vs `ssmt` and Cloak `Float` **`85→65 / 47→31`**). `mid_i` (`3/6/0.45 | 2/2`) is nearly tied with `int_s` (`mid_i` saves `PenT` on Cloak-upper and `Fold` on Steel, slightly worse `Peak` on Steel `+0.300u`). Keep H9b until owner approves preview OSD + visual review.

```powershell
$root = ".dv_bench\runs"
$out  = "$root\smooth_split_$(Get-Date -Format 'yyyyMMdd_HHmmss_fff')"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_053753_634_p36420" --output "$out/cloak_upper.json"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_004701_929_p13688" --output "$out/nordic_s2.json"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_051916_767_p34260" --output "$out/blades_t4.json"
python -X utf8 tools/ws5_smooth_split_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

**Owner visual review of `int_s` previews (2026-12-22, front views only at 100% weight):**
- **`Gorget_int_s_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `Winter` front crop; `Zap Cloak` ON):** Collar and outer shoulders look clean with no giant flying spikes and intact rivets. In the `PlusOnBaphomet` shot a small sharp center tongue dips into the cleavage valley. In the second cropped front shot, two symmetrical lower slits show skin peeking through between the center strip and outer flaps, and the stretched center strip shows vertical UV banding.
- **`Cloak-main_int_s_PREVIEW_SHADOW` (`WinterOnBustier 1.00x`, `PlusOnBaphomet 1.00x`; `Zap Gorget` ON):** Outer leather petals drape smoothly with intact rivets and no giant exploding triangles or obvious front-view floating wings. Remaining visible defects: (a) `Winter`: two symmetrical oval skin-poke holes on the inner petals plus skin visible inside the neck ring; (b) `Plus`: a wide symmetrical skin-poke arch between the inner petals, one small sharp downward center tip, two tiny ear-like collar crests at top-left/right, and detached-looking outer side flaps at shoulder width. Side/back angles and `90%` views not yet reviewed.
- **`Breastplate_Bouncy_int_s_PREVIEW_SHADOW` (`Plus` front, `WinterOnBustier 1.00x` front & side):** `WinterOnBustier` is **completely solid** from both front and side with zero skin-poke holes across the breastplate, crisp rivets/scrollwork, smooth wrap, and only tiny spiky lip corners at the lower outer edges (exposed upper-side breast skin matches the bikini cut). The `Plus` shot shows **two large oval upper-inner skin-poke holes**, **two nipple pokes** near the lower rivets, a small lower-inner poke near the cleavage, and strap/collar skin peeking through. Verdict: **major improvement on spikes/drape and `Winter` Steel looks great, but `no_restore` clearly lets extreme `Plus` curvature sink back under the skin.** Keep H9b in production.
- **`Cloak-upper_int_s_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `WinterOnBustier 1.00x`):** `WinterOnBustier` is **very clean** — smooth petals, crisp studs/collar, zero skin-poke holes or spikes. `PlusOnBaphomet` shows a **symmetrical inverted-V / forked jagged skin-poke notch right through the center petal** (bottom center drops into the cleavage revealing skin and gray inner lining) plus tight contact at the top back neck ring; outer petals remain smooth and intact.
- **`T4_int_s_PREVIEW_SHADOW` (`PlusOnBaphomet`, `WinterOnBustier`; Outfit Studio, `T4` isolated):** Both presets are **solid and wearable** with **zero oval skin-poke holes** on the cups, crisp braided trim, intact center tie/knot, and clean top neck loop. `PlusOnBaphomet` shows only minor bottom-band rippling/texture stretch across the bust and tight cleavage contact at the center tie string.
- **`S2_int_s_PREVIEW_SHADOW` (both presets, owner confirmed):** **Clean / fine** — solid carved metal plates, clean shoulders/neckline/trim, no baked spikes or skin-poke holes (center collar loop and dark strap lines match the armor design).

## Clearance-safe restore screen (100% / 90%)

Run: `clearance_restore_20261222_183238` (`tools/ws5_clearance_restore_screen.py`, read-only shadow, exact H9b control parity on all 3 shapes, production H9b untouched). All arms share `int_s` (`4/6/0.45 | 2/2`, `ENABLE_COARSE_STRETCH_FIX=True`, `feather_incl`). `d_ref` is relative to `int_s`.

| Shape | Scale | Arm | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak (u) | >4u | Calls/lps |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | `h9b` | 37 | 152 | 1069 | 308 | 2400 | 59 | 0 | 9.801 | 21 | 49/lps5 |
| Gorget | 100% | `int_s` | 4 | 147 | 1254 | 231 | 2097 | 52 | 11 | 6.440 | 13 | 23/lps0 |
| Gorget | 100% | `dir_m` | 8 | 135 | 1017 | 415 | 2372 | 75 | 22 | 8.862 | 19 | 45/lps4 |
| Gorget | 100% | `slk_5` | 5 | 149 | 1254 | 229 | 2118 | 52 | 11 | 6.476 | 14 | 23/lps0 |
| Gorget | 100% | `bl_50` | 9 | 141 | 1158 | 223 | 2304 | 57 | 13 | 7.418 | 16 | 23/lps0 |
| Gorget | 100% | `dir_f` | 19 | 133 | 1060 | 285 | 2250 | 54 | 6 | 8.792 | 20 | 43/lps5 |
| Gorget | 90% | `h9b` | 24 | 102 | 778 | 228 | 2198 | 38 | 1 | 8.805 | 19 | 49/lps5 |
| Gorget | 90% | `int_s` | 0 | 103 | 926 | 157 | 1824 | 49 | 11 | 5.780 | 9 | 23/lps0 |
| Gorget | 90% | `dir_m` | 2 | 86 | 749 | 314 | 2177 | 70 | 26 | 7.955 | 16 | 45/lps4 |
| Gorget | 90% | `slk_5` | 0 | 101 | 930 | 156 | 1850 | 53 | 11 | 5.812 | 10 | 23/lps0 |
| Gorget | 90% | `bl_50` | 2 | 102 | 851 | 135 | 2050 | 53 | 14 | 6.659 | 14 | 23/lps0 |
| Gorget | 90% | `dir_f` | 13 | 84 | 799 | 190 | 2033 | 40 | 7 | 7.891 | 18 | 43/lps5 |
| Cloak-main | 100% | `h9b` | 35 | 244 | 1163 | 563 | 3156 | 437 | 3 | 12.366 | 25 | 44/lps5 |
| Cloak-main | 100% | `int_s` | 2 | 263 | 1228 | 227 | 2001 | 186 | 65 | 7.608 | 19 | 24/lps0 |
| Cloak-main | 100% | `dir_m` | 2 | 244 | 1128 | 312 | 2379 | 209 | 38 | 9.512 | 22 | 24/lps0 |
| Cloak-main | 100% | `slk_5` | 2 | 272 | 1222 | 222 | 2059 | 187 | 42 | 8.183 | 20 | 24/lps0 |
| Cloak-main | 100% | `bl_50` | 3 | 249 | 1177 | 276 | 2259 | 187 | 42 | 8.497 | 20 | 24/lps0 |
| Cloak-main | 100% | `dir_f` | 14 | 227 | 1093 | 442 | 2645 | 305 | 26 | 11.039 | 24 | 43/lps4 |
| Cloak-main | 90% | `h9b` | 18 | 172 | 980 | 474 | 2713 | 333 | 1 | 11.101 | 23 | 44/lps5 |
| Cloak-main | 90% | `int_s` | 0 | 205 | 1015 | 183 | 1591 | 128 | 31 | 6.826 | 15 | 24/lps0 |
| Cloak-main | 90% | `dir_m` | 1 | 183 | 957 | 255 | 1923 | 142 | 24 | 8.537 | 19 | 24/lps0 |
| Cloak-main | 90% | `slk_5` | 0 | 212 | 1010 | 180 | 1651 | 129 | 20 | 7.343 | 16 | 24/lps0 |
| Cloak-main | 90% | `bl_50` | 1 | 192 | 979 | 234 | 1813 | 130 | 19 | 7.625 | 16 | 24/lps0 |
| Cloak-main | 90% | `dir_f` | 6 | 171 | 921 | 380 | 2230 | 228 | 12 | 9.908 | 21 | 43/lps4 |
| Steel | 100% | `h9b` | 2553 | 2668 | 3122 | 3027 | 3464 | 176 | 2661 | 25.530 | 27 | 144/lps21 |
| Steel | 100% | `int_s` | 1162 | 3312 | 2967 | 1335 | 3610 | 77 | 3135 | 20.141 | 27 | 148/lps46 |
| Steel | 100% | `dir_m` | 1343 | 2838 | 3029 | 1973 | 4067 | 118 | 3134 | 20.957 | 27 | 147/lps48 |
| Steel | 100% | `slk_5` | 1338 | 4025 | 2998 | 1878 | 3665 | 106 | 3101 | 19.822 | 27 | 144/lps51 |
| Steel | 100% | `bl_50` | 1303 | 2972 | 2971 | 1896 | 3903 | 106 | 3124 | 20.600 | 27 | 149/lps50 |
| Steel | 100% | `dir_f` | 1452 | 4332 | 2861 | 2040 | 3899 | 156 | 3032 | 23.814 | 27 | 151/lps53 |
| Steel | 90% | `h9b` | 2101 | 2261 | 2805 | 2854 | 3274 | 143 | 2390 | 22.888 | 27 | 144/lps21 |
| Steel | 90% | `int_s` | 719 | 2543 | 2693 | 1249 | 3421 | 80 | 2914 | 17.957 | 27 | 148/lps46 |
| Steel | 90% | `dir_m` | 873 | 2278 | 2785 | 1882 | 3832 | 128 | 2905 | 18.652 | 27 | 147/lps48 |
| Steel | 90% | `slk_5` | 865 | 3359 | 2745 | 1810 | 3464 | 105 | 2866 | 17.584 | 27 | 144/lps51 |
| Steel | 90% | `bl_50` | 840 | 2330 | 2698 | 1810 | 3700 | 105 | 2898 | 18.330 | 27 | 149/lps50 |
| Steel | 90% | `dir_f` | 1034 | 3779 | 2619 | 1927 | 3687 | 149 | 2755 | 21.131 | 27 | 151/lps53 |

**Verdict:** `dir_m` (strongest clearance recovery — beats H9b on Gorget `Poke`/`PenT` and Cloak-main `PenT`, cuts Steel `Poke` `-474`) and `bl_50` (best balance — keeps `calls=23/24`, improves Gorget `Fold` below `int_s`, lowers Cloak-main `Float` `65→42`, cuts Steel `Poke` `-340`) are the two finalists. `slk_5` (Steel `Poke +713`, Gorget `PenT +0`) and `dir_f` (over-restores spikes/stretch/Steel `Poke +1,020`) are ruled out. Production H9b remains untouched.

```powershell
$root = ".dv_bench\runs"
$out  = ".dv_bench\runs\clearance_restore_20261222_183238"
python -X utf8 tools/ws5_clearance_restore_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --output "$out/gorget.json"
python -X utf8 tools/ws5_clearance_restore_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_clearance_restore_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --output "$out/steel.json"
```

**Owner visual review of `bl_50` previews (2026-12-22, front views at 100% weight):**
- **`Gorget_bl_50_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `WinterOnBustier 1.00x`; `Zap Cloak` ON):** Clean collar, shoulders, rivets, and outer flaps with zero flying spikes. On `WinterOnBustier`, the two lower skin-poke slits narrowed noticeably versus `int_s` (one nearly closed, one thin sliver). On `PlusOnBaphomet`, the sharp center tongue dipping into cleavage remains similar to `int_s`.
- **`Breastplate_Bouncy_bl_50_PREVIEW_SHADOW` (`WinterOnBustier` crop, `PlusOnBaphomet 1.00x`):** `WinterOnBustier` stays **completely solid** with cleaner lower-outer armor lip corners than `int_s`. On `PlusOnBaphomet`, **both nipple pokes and the lower-inner cleavage poke are completely gone**; remaining defects are the **two upper-inner oval skin-poke holes** (plus a tiny skin spot beside the viewer's-left inner scroll).
- **`Cloak-main_bl_50_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `WinterOnBustier 1.00x`; `Zap Gorget` ON):** Outer petals stay smooth and spike-free with intact rivets. On `WinterOnBustier`, the two inner-petal oval holes **shrank sharply into narrow vertical slits** vs `int_s`. On `PlusOnBaphomet`, the wide inner arch narrowed slightly while remaining open, with the tiny downward center tip and small collar crests still visible.

**Owner visual review of `dir_m` previews (2026-12-22, front views at 100% weight):**
- **`Gorget_dir_m_PREVIEW_SHADOW` (`WinterOnBustier 1.00x`, `PlusOnBaphomet 1.00x`; `Zap Cloak` ON):** On `WinterOnBustier`, **both lower skin-poke slits are 100% closed** — solid leather from collar to bottom tip with clean shoulders and rivets, zero spikes. On `PlusOnBaphomet`, clean collar/flaps/no spikes, but the sharp downward center tongue dipping into cleavage remains essentially identical across `int_s`, `bl_50`, and `dir_m`.
- **`Breastplate_Bouncy_dir_m_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `WinterOnBustier 1.00x`):** `WinterOnBustier` stays **completely solid** with clean lower edges. On `PlusOnBaphomet`, the viewer's-left nipple poke is gone, **one tiny viewer's-right nipple poke returned** (vs zero nipple pokes in `bl_50`), and the **two upper-inner oval holes stayed nearly identical across `int_s`, `bl_50`, and `dir_m`** — strongly suggesting those ovals (and Gorget's `Plus` center tongue) are **not** caused by in-loop `no_restore`.
- **`Cloak-main_dir_m_PREVIEW_SHADOW` (`WinterOnBustier 1.00x`, `PlusOnBaphomet 1.00x`; `Zap Gorget` ON):** On `WinterOnBustier`, **both inner-petal oval holes are 100% closed** (clean progression: `int_s` big ovals → `bl_50` narrow slits → `dir_m` completely solid across all 6 petals, smooth drape, intact rivets, zero spikes). On `PlusOnBaphomet`, outer petals are smooth and spike-free, while the **wide symmetrical inner arch remains nearly unchanged** across `int_s`/`bl_50`/`dir_m` (same pattern as Gorget's `Plus` center tongue and Steel's `Plus` upper-inner ovals). **Current milestone: `dir_m` is visually clean on all reviewed `WinterOnBustier` views (`Gorget`, `Cloak-main`, `Steel`, plus `int_s`-verified `Cloak-upper`/`T4`/`S2`).** Production H9b remains untouched.

## PlusOnBaphomet hole diagnostic

Run: `plus_holes_diag_20261222_205505` (`tools/ws5_plus_holes_diag.py`, read-only `Metrics.query_signed_distance` on `PlusOnBaphometExact@1`, exact H9b control parity on all 3 shapes, production H9b untouched).

| Shape | `pre` Bur/Conf (MaxD) | `h9b` Bur/Conf (MaxD) | `int_s` Bur/Conf (MaxD) | `bl_50` Bur/Conf (MaxD) | `dir_m` Bur/Conf (MaxD) | `nofth` Bur/Conf (MaxD) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Gorget | 144/135 (3.311) | 111/103 (3.311) | 110/103 (3.311) | 111/103 (3.311) | 108/101 (3.311) | 112/106 (3.311) |
| Cloak-main | 60/67 (1.123) | 40/46 (0.532) | 41/45 (0.732) | 41/46 (0.666) | 41/46 (0.578) | 41/45 (0.527) |
| Steel | 127/117 (3.699) | 49/45 (4.092) | 70/68 (2.927) | 60/54 (3.284) | 77/58 (3.391) | 53/44 (3.686) |

**Root-cause findings:**
- **Gorget:** `108/108` buried verts in `dir_m` were **already buried in `pre`** (`106/108` in `h9b`); all 8 deepest (`vid=1925, 974, 838, 973, 836, 976, 835, 840` at `|x|<=1.0, z=113.0–113.5`) have identical depth (`2.19–3.31u`) across every arm. `dir_m` already beats H9b (`108/101` vs `111/103`).
- **Cloak-main:** `41/41` buried verts in `dir_m` were **already buried in `pre`** (`39/41` in `h9b`); all 8 deepest (`|x|=0.9–2.0, z=101.1–102.8`) are the inner arch, buried `0.71–1.12u` in `pre`, `0.41–0.53u` in `h9b`, `0.53–0.58u` in `dir_m`, and **`0.35–0.53u` in `nofth` (beats H9b on 6/8 verts)**.
- **Steel (`feather_incl` inversion bug caught!):** `44/77` buried verts in `dir_m` were **not** buried in `h9b` (`Conf 58` vs `h9b 45`). Deepest verts (`vid=441, 479, 474, 475, 148, 182, 473, 316` at `|x|=8.7–9.5, z=92.4–95.8`) flipped from **`-3.60u` outside in `nofth` (`-2.40u` in `h9b`) to `+3.39u` buried in `dir_m`**. Removing `feather_incl` (`nofth`) cut Steel `Conf` **`58→44` (beating H9b `45`)** and `Bur>.05` **`77→53`**.
- Note: `call=None` occurred because `PlusOnBaphometExact@1` is a guard pose rather than the training pose `PlusOnBaphomet@1`, so internal pushout flags did not match; `query_signed_distance` oracle results are exact.
- Next: run `tools/ws5_feather_mode_screen.py` (`dir_m`, `dm_of`, `dm_nf`, `bl_of`) to test restoring H9b's original `feather_ring & (~adjusted_mask)` vs `nofth`.

## Feather mode screen (100% / 90%)

Run: `feather_mode_20261222_213719` (`tools/ws5_feather_mode_screen.py`, read-only shadow, exact H9b control parity on all 3 shapes, production H9b untouched). All arms use `int_s` interior `4/6/0.45` + `ENABLE_COARSE_STRETCH_FIX=True`. `d_ref` is relative to `dir_m`.

| Shape | Scale | Arm | Spk | Poke | PenT | Fold | Smear | Crush | Float | Peak (u) | >4u | Calls/lps |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gorget | 100% | `h9b` | 37 | 152 | 1069 | 308 | 2400 | 59 | 0 | 9.801 | 21 | 49/lps5 |
| Gorget | 100% | `dir_m` | 8 | 135 | 1017 | 415 | 2372 | 75 | 22 | 8.862 | 19 | 45/lps4 |
| Gorget | 100% | `dm_of` | 21 | 134 | 1073 | 293 | 2220 | 68 | 7 | 8.753 | 20 | 42/lps5 |
| Gorget | 100% | `dm_nf` | 33 | 145 | 1082 | 260 | 2232 | 60 | 5 | 9.470 | 21 | 44/lps9 |
| Gorget | 100% | `bl_of` | 15 | 133 | 1054 | 263 | 2427 | 65 | 17 | 8.990 | 20 | 44/lps4 |
| Gorget | 90% | `h9b` | 24 | 102 | 778 | 228 | 2198 | 38 | 1 | 8.805 | 19 | 49/lps5 |
| Gorget | 90% | `dir_m` | 2 | 86 | 749 | 314 | 2177 | 70 | 26 | 7.955 | 16 | 45/lps4 |
| Gorget | 90% | `dm_of` | 14 | 86 | 789 | 200 | 1989 | 48 | 9 | 7.863 | 18 | 42/lps5 |
| Gorget | 90% | `dm_nf` | 17 | 97 | 797 | 181 | 2015 | 44 | 5 | 8.501 | 19 | 44/lps9 |
| Gorget | 90% | `bl_of` | 5 | 82 | 792 | 186 | 2187 | 53 | 20 | 8.071 | 19 | 44/lps4 |
| Cloak-main | 100% | `h9b` | 35 | 244 | 1163 | 563 | 3156 | 437 | 3 | 12.366 | 25 | 44/lps5 |
| Cloak-main | 100% | `dir_m` | 2 | 244 | 1128 | 312 | 2379 | 209 | 38 | 9.512 | 22 | 24/lps0 |
| Cloak-main | 100% | `dm_of` | 17 | 221 | 1087 | 470 | 2716 | 315 | 34 | 10.604 | 23 | 42/lps4 |
| Cloak-main | 100% | `dm_nf` | 25 | 224 | 1098 | 461 | 2645 | 340 | 22 | 11.262 | 25 | 42/lps8 |
| Cloak-main | 100% | `bl_of` | 7 | 249 | 1165 | 419 | 2603 | 319 | 27 | 9.702 | 22 | 23/lps0 |
| Cloak-main | 90% | `h9b` | 18 | 172 | 980 | 474 | 2713 | 333 | 1 | 11.101 | 23 | 44/lps5 |
| Cloak-main | 90% | `dir_m` | 1 | 183 | 957 | 255 | 1923 | 142 | 24 | 8.537 | 19 | 24/lps0 |
| Cloak-main | 90% | `dm_of` | 8 | 155 | 912 | 409 | 2267 | 246 | 16 | 9.511 | 21 | 42/lps4 |
| Cloak-main | 90% | `dm_nf` | 12 | 168 | 925 | 394 | 2239 | 254 | 12 | 10.103 | 22 | 42/lps8 |
| Cloak-main | 90% | `bl_of` | 2 | 184 | 970 | 352 | 2175 | 246 | 13 | 8.705 | 19 | 23/lps0 |
| Steel | 100% | `h9b` | 2553 | 2668 | 3122 | 3027 | 3464 | 176 | 2661 | 25.530 | 27 | 144/lps21 |
| Steel | 100% | `dir_m` | 1343 | 2838 | 3029 | 1973 | 4067 | 118 | 3134 | 20.957 | 27 | 147/lps48 |
| Steel | 100% | `dm_of` | 1529 | 3195 | 3029 | 2057 | 3932 | 160 | 2918 | 22.880 | 27 | 150/lps52 |
| Steel | 100% | `dm_nf` | 1520 | 3875 | 2912 | 2173 | 3663 | 171 | 2855 | 21.929 | 27 | 150/lps55 |
| Steel | 100% | `bl_of` | 1632 | 2506 | 2856 | 2038 | 3658 | 112 | 2966 | 22.736 | 27 | 149/lps52 |
| Steel | 90% | `h9b` | 2101 | 2261 | 2805 | 2854 | 3274 | 143 | 2390 | 22.888 | 27 | 144/lps21 |
| Steel | 90% | `dir_m` | 873 | 2278 | 2785 | 1882 | 3832 | 128 | 2905 | 18.652 | 27 | 147/lps48 |
| Steel | 90% | `dm_of` | 1103 | 2774 | 2752 | 1949 | 3705 | 161 | 2625 | 20.362 | 27 | 150/lps52 |
| Steel | 90% | `dm_nf` | 1118 | 3292 | 2639 | 2055 | 3464 | 179 | 2560 | 19.423 | 27 | 150/lps55 |
| Steel | 90% | `bl_of` | 1187 | 2076 | 2587 | 1918 | 3408 | 108 | 2689 | 20.352 | 27 | 149/lps52 |

**Verdict:** `dm_of` and `dm_nf` both regressed behind `dir_m` overall (spikes/folds/Steel `Poke`), proving `feather_incl` helps globally even though it hurt 44 Steel verts on `PlusOnBaphometExact@1`. **`bl_of` (`bl_50` + original H9b feather) is a standout second finalist alongside `dir_m`:** on **Steel** it **beats H9b on `Spk` (`-921`), `Poke` (`-162`), `PenT` (`-266`), `Fold` (`-989`), `Crush` (`-64`), and `Peak` (`-2.794u`)** at both `100%` and `90%`; on **Gorget** it beats H9b on `Spk/Poke/PenT/Fold/Peak` (and cuts `Fold` `-152` vs `dir_m`); on **Cloak-main** it stays `calls=23`, `Spk 35→7 / 18→2`, `Fold 563→419 / 474→352`. Production H9b remains untouched.

```powershell
$root = ".dv_bench\runs"
$out  = ".dv_bench\runs\feather_mode_20261222_213719"
python -X utf8 tools/ws5_feather_mode_screen.py "$root/ws5_probe_20261220_004511_939_p34188" --archived-selection --output "$out/gorget.json"
python -X utf8 tools/ws5_feather_mode_screen.py "$root/ws5_probe_20261220_004318_654_p10968" --archived-selection --output "$out/cloak_main.json"
python -X utf8 tools/ws5_feather_mode_screen.py "$root/ws5_probe_20261220_052814_726_p29940" --archived-selection --output "$out/steel.json"
```

**Owner visual review of `bl_of` previews (2026-12-22, front views at 100% weight):**
- **`Gorget_bl_of_PREVIEW_SHADOW` (`PlusOnBaphomet 1.00x`, `WinterOnBustier 1.00x`; `Zap Cloak` ON):** `WinterOnBustier` stays **100% closed** (matches `dir_m`). `PlusOnBaphomet` clean collar/flaps, center cleavage tongue unchanged.
- **`Cloak-main_bl_of_PREVIEW_SHADOW` (`WinterOnBustier 1.00x`, `PlusOnBaphomet 1.00x`; `Zap Gorget` ON):** **Regressed vs `dir_m`:** one small **skin-poke slit reopened** on the viewer's-left inner petal on `WinterOnBustier` (`dir_m` was 100% solid across all 6 petals). `PlusOnBaphomet` wide arch unchanged.
- **`Breastplate_Bouncy_bl_of_PREVIEW_SHADOW` (`WinterOnBustier 1.00x`, `PlusOnBaphomet 1.00x`):** `WinterOnBustier` stays completely solid. `PlusOnBaphomet` **regressed vs both `dir_m` and `bl_50`**: **both tiny nipple pokes returned** (plus a small lower-inner cleavage poke alongside the twin upper-inner ovals).
- **Head-to-head verdict:** **`dir_m` beats `bl_of` visually** (`Cloak-main Winter` 0 holes vs 1, `Steel Plus` 1 tiny nipple poke vs 2 + lower poke) and has lower spikes everywhere (`Gorget 8 vs 15`, `Cloak-main 2 vs 7`, `Steel 1,343 vs 1,632`). Keep H9b in production; next verify `dir_m` on `Cloak-upper`, `T4`, and `S2`.

**Owner visual review of remaining `dir_m` previews (2026-12-22, 100% weight — completes 6/6 sweep):**
- **`Cloak-upper_dir_m_PREVIEW_SHADOW` (`WinterOnBustier`, `PlusOnBaphomet 1.00x`):** `WinterOnBustier` confirmed **fine/clean** by owner. `PlusOnBaphomet` keeps smooth outer petals and studded collar with zero spikes; the center-petal inverted-V skin-poke arch remains open (same `Plus` cleavage pattern as `Gorget`/`Cloak-main`/`Steel`).
- **`T4_dir_m_PREVIEW_SHADOW` (3/4 views, owner confirmed unchanged):** Both cups remain **completely solid** with zero holes or spikes, crisp braided trim, intact center tie/knot, and clean wrap.
- **`S2_dir_m_PREVIEW_SHADOW` (owner confirmed):** **Clean — nothing wrong.**
- **Full 6/6 `dir_m` visual verdict:** **`6/6` clean on `WinterOnBustier (1.00x)`** (`Gorget`, `Cloak-main`, `Steel`, `Cloak-upper`, `T4`, `S2`) with zero giant spikes/wings on any shape at `PlusOnBaphomet (1.00x)`. **H9b remains untouched in production pending owner approval for any `MorphEngine.py` / `Converter.py` trial.**

### Opt-in `dir_m` Flag (`ENABLE_STRESS_DIR_M_SMOOTH`, 2026-12-22)

- **Owner approval:** Option 2 — add `dir_m` behind an opt-in config flag, off by default, H9b preserved for a real native canary test.
- **Files edited:**
  - `Config.py`: added `ENABLE_STRESS_DIR_M_SMOOTH = False` (all existing defaults unchanged: `ENABLE_COARSE_STRETCH_FIX = False`, `STRESS_SMOOTH_HOPS/ITERS/FACTOR = 3 / 3 / 0.35`, `STRESS_FEATHER_HOPS/ITERS = 2 / 2`).
  - `MorphEngine.py`: imported `ENABLE_STRESS_DIR_M_SMOOTH` and gated `_compute_pushout_vector` smooth-direction magnitude restore and post-loop `feather_ring` inclusion behind it (`False` executes exact original H9b lines).
  - `Converter.py`: `compute_config_hash()` adds `"enable_stress_dir_m_smooth": True` **only when enabled**, preserving the exact H9b `cfg_hash` when `False`.
- **Verified `dir_m` canary profile (set temporarily in `Config.py`, revert after test):**
  ```python
  ENABLE_COARSE_STRETCH_FIX = True
  STRESS_SMOOTH_HOPS = 4
  STRESS_SMOOTH_ITERS = 6
  STRESS_SMOOTH_FACTOR = 0.45
  ENABLE_STRESS_DIR_M_SMOOTH = True
  ```
- **Static verification (Linux sandbox, no `numpy`/`scipy`):** `py_compile` + Python 3.10 `ast.parse(..., feature_version=(3, 10))` passed on `Config.py`, `MorphEngine.py`, `Converter.py`; stdlib check confirmed `cfg_hash` matches pre-change payload when `False` and changes when `True`. **Native Windows / visual canary pending owner run.**
- **Note on frozen shadow scripts:** Historical `tools/ws5_*_screen.py` scripts match pre-flag H9b indentation/lines (do not expect exact-line patches against the flagged `MorphEngine.py`).

### Native 49-Shape Isolated `dir_m` Canary (`20261223_043632_946_p36104`, 2026-12-23)

- **Comparison (exact apples-to-apples):**
  - Baseline H9b: `20261223_041828_910_p33932` (`fp=40e79053e92f eng=1.0(110807) cfg=4b2789 in=1170d2 judge=1.4[fast:active](fe7505)`) — identical twin `20261223_025737_883_p39996`.
  - Isolated `dir_m` canary (`ENABLE_COARSE_STRETCH_FIX=False`): `20261223_043632_946_p36104` (`fp=39b5acf3570e eng=1.0(110807) cfg=863c2f in=1170d2 judge=1.4[fast:active](fe7505)`).
- **Totals (49 shapes, permanent presets):** `Conf 1894→1953 (+59)`, **`Poke 4874→4659 (-215)`**, **`Spikes 536→410 (-126, -23.5%)`**, **`Fold 3011→1939 (-1072, -35.6%)`**, `Crush 358→402 (+44)`, `Median Conf delta: +0.0`.
- **Statuses:** `Better: 8 | Same: 2 | Drift: 2 | Mixed: 37 | Worse: 0 | Missing: 0 | New: 0 | Reg: 37`.
- **Notable wins:** `Imp Light Cloak-main` (`Spk 5→0, Poke 2→0, Crsh 20→7, Conf 5→4`), `Steel Breastplate` (`Spk 121→82, MaxD 3.75→3.45`, tradeoff `Conf 18→37, Poke 100→148` with `crse=False`), `Blades B1` (`Spk 8→1, Poke 230→150`), `Imp Light B1-crotch` (`Spk 2→0, Poke 340→191`), `Nordic T3` (`Conf 40→14, Spk 1→0`), `Wench dress 4` (`Conf 85→73, Poke 513→370, Spk 55→49`), `Steel B4` (`Poke 213→90, MaxD 1.40→0.69`), `Nord Plate T11` (`Conf 8→6, Spk 10→6`), `Blades S1R [Devourment]` (`Conf 13→9, MaxD 2.87→1.45, Spk 1→0`).
- **Notable tradeoffs:** `Steel Breastplate` (`Conf 18→37, Poke 100→148`), `Blades Tas1 [Devourment]` (`Spk 455→482, MaxD 21.46→24.43`, though `Conf 374→301`), `Imp Light Skirt` (`Spk 47→58, Poke 270→302`, `Conf 184→168`), `Imp Med Cloak-main` (`Spk 3→7`, `Conf 0`).
- **Status:** Preview updated (`[NoDelete] DV Bench Preview`, 9 outfits). Keep default `False` until owner visual review and/or optional `ENABLE_COARSE_STRETCH_FIX=True` canary #2.

### Native Canary #2: `dir_m` + `ENABLE_COARSE_STRETCH_FIX=True` (`20261223_060614_951_p34220`, 2026-12-23)

- **Comparison (exact apples-to-apples):**
  - Isolated `dir_m` (`crse=False`): `20261223_043632_946_p36104` (`fp=39b5acf3570e cfg=863c2f eng=110807 in=1170d2 judge=1.4(fe7505)`).
  - `dir_m` + `ENABLE_COARSE_STRETCH_FIX=True`: `20261223_060614_951_p34220` (`fp=abc547f1ea06 cfg=056c0e eng=110807 in=1170d2 judge=1.4(fe7505)`).
- **Totals vs isolated `dir_m` (49 shapes, permanent presets):** `Conf 1953→1962 (+9)`, `Poke 4659→4677 (+18)`, **`Spikes 410→335 (-75, -18.3%)`**, `Fold 1939→1943 (+4)`, `Crush 402→398 (-4)`, `Median Conf delta: +0.0`.
- **Statuses:** `Better: 5 | Same: 24 | Drift: 0 | Mixed: 19 | Worse: 1 | Missing: 0 | New: 0 | Reg: 20`.
- **Cumulative vs H9b (`20261223_041828_910_p33932`):** **`Spikes 536→335 (-201, -37.5%)`**, **`Fold 3011→1943 (-1068, -35.5%)`**, **`Poke 4874→4677 (-197, -4.0%)`**, `Conf 1894→1962 (+68)`, `Crush 358→398 (+40)`.
- **Notable improvements:** `Queen Marika's Dress` (`Spk 159→131`), `Steel B4 [Dev]` (`Spk 56→47, Conf 232→230, Poke 306→300`), `Imp Light B1-belt` (`Spk 14→6`), `Blades G1 [Dev]` (`Spk 6→4`), `Imp Med Gorget` (`Spk 1→0`), `Steel Breastplate` (`MaxD 1.71→0.60, Conf 7→6, Poke 18→15` on shown pose), `Imp Light/Med Skirt` (`Spk 1→0`, `Conf 2→4`).
- **Notable tradeoffs:** single `WORSE` row `Nordic B2 front` (`Conf 444→445, Poke 273→277, MaxD 16.64→17.03, Spk 97→100`); `Wench dress 4` (`Conf 14→23, Poke 128→159`), `Steel Tas 1 straps` (`Poke 210→239`), `Steel Tas 1 a...` (`Spk 4→7`).
- **Direct H9b → `dir_m + crse` highlights:** **`Steel Breastplate` `Spk 121→50 (-59%, MaxD 3.75→3.24, Conf 18→29, Poke 100→167)`** *(was `82` with `dir_m` alone)*, **`Blades T4` `Spk 125→113`** *(was `124`)*, `Nord Plate T11 [Dev]` `Spk 22→10`, `Imp Light Cloak-main` `Spk 5→0, Poke 2→0, Crsh 20→7`, `DX Cassandra` `Spk 21→14`, `Blades B1` `Spk 8→1`, `Queen Marika` `Spk 9→5`, `Blades S1L` `Spk 2→0`, `Nordic T3` `Conf 40→14, Spk 1→0`. Only spike upticks vs H9b: `Steel Tas 1 a...` (`3→7`), `Nord Plate Tas 1 cloth` (`59→61`, `MaxD 27.14→25.69`), `Imp Light T1-strap` (`35→36`, `MaxD 1.91→2.58`).
- **Status:** Held from promotion after visual review flagged over-expansion below.

### Canary #2 Visual Review & Canary #3 Staging (2026-12-23)

- **Owner confirmations:** BodySlide **`Fix Clipping` is always off (`0`)** (the hollow `Steel` side-view gap is real converter geometry, not preview push); the floating brown ring on `Imperial Light` (`WinterOnBustier`) is **`Top 1 - Zap Strap` (`T1-strap`)** (owner debated zapping it off, noting it looks better on normal body sizes).
- **Visual findings (7 BodySlide preview screenshots, Canary #2):**
  - **`Blades T4` (`bladesarmorf_0.nif`):** tight and clean on both `WinterOnBustier` and `PlusOnBaphomet`; no over-expansion.
  - **`Steel Breastplate (Bouncy)` (`cuirass_0.nif`):** visibly puffed/ballooned off the breasts on both presets with flared lower lips and a wide hollow gap in the `Winter` side close-up (`Plus` retains twin upper-inner ovals + tiny lower-right speck). Matches earlier `clearance_restore` signal where `Steel Float` rose `2,661 → 3,134` (`+473`) across all `4/6/0.45` arms.
  - **`Imperial Light`:** `Gorget`/`Cloak-main` solid on `Winter` (left-side hole/lift on `Plus`); **`T1-strap`** floats wide past both breasts with large empty air gaps on `Winter`.
- **Canary #3 staged in `Config.py` (single change from Canary #2):**
  - Changed **only** `STRESS_SMOOTH_HOPS / STRESS_SMOOTH_ITERS / STRESS_SMOOTH_FACTOR`: `4 / 6 / 0.45` → **`3 / 3 / 0.35`** (H9b smoothing width).
  - Kept `ENABLE_COARSE_STRETCH_FIX = True` and `ENABLE_STRESS_DIR_M_SMOOTH = True`.
  - **Hypothesis:** Tighter `3/3/0.35` push smoothing pulls curved shells (`Steel Breastplate`) and thin bands (`Imp Light T1-strap`) back toward the body while preserving most of `dir_m + crse`'s spike/fold reduction.
- **Note:** H9b production defaults remain both flags `False` and `3/3/0.35`. Do not merge, adopt, or re-record goldens until owner approves.

### Native Canary #3: `dir_m` + `crse` + `3/3/0.35` (`20261223_174713_117_p7292`, 2026-12-23)

- **Comparison (exact apples-to-apples, `eng=110807 in=1170d2 judge=1.4(fe7505)`):**
  - H9b: `20261223_041828_910_p33932` (`fp=40e79053e92f cfg=4b2789`)
  - Canary #2 (`4/6/0.45`): `20261223_060614_951_p34220` (`fp=abc547f1ea06 cfg=056c0e`)
  - Canary #3 (`3/3/0.35`): `20261223_174713_117_p7292` (`fp=394f9ed99a2f cfg=09e5a6`)
- **Totals vs H9b:** `Conf 1,894→1,913 (+19)`, `Poke 4,874→4,806 (-68)`, `Spikes 536→414 (-122)`, `Fold 3,011→2,206 (-805)`, `Crush 358→363 (+5)`, `Better: 11 | Same: 2 | Drift: 2 | Mixed: 34 | Worse: 0 | Reg: 34`.
- **Totals vs Canary #2:** **`Conf 1,962→1,913 (-49, C3 wins)`**, `Spikes 335→414 (+79)`, `Fold 1,943→2,206 (+263)`, `Poke 4,677→4,806 (+129)`, `Crush 398→363 (-35)`, `Better: 3 | Same: 3 | Drift: 2 | Mixed: 30 | Worse: 11 | Reg: 41`.
- **Matched `per_pose` highlights (`Breastplate (Bouncy)` & `T1-strap`):**
  - `Breastplate Winter@1`: H9b `conf=28 poke=151 spk=148 fold=142 crsh=7 maxD=5.64` (`float=141 grow=1.211`) | C2 `conf=24 poke=63 spk=88 fold=63 crsh=3 maxD=3.81` | C3 `conf=27 poke=70 spk=100 fold=88 crsh=4 maxD=3.32` (`float=159 grow=1.159`).
  - `Breastplate Plus@1`: H9b `conf=18 poke=100 spk=121 fold=115 crsh=8 maxD=3.75` | C2 `conf=29 poke=167 spk=50 fold=89 crsh=9 maxD=3.24` (`float=109 grow=1.772`) | C3 `conf=23 poke=165 spk=64 fold=81 crsh=10 maxD=3.54`.
  - `T1-strap Winter@1`: H9b `conf=3 poke=0 spk=35 fold=12 maxD=1.91` (`float=25 grow=2.840`) | C2 `conf=3 poke=1 spk=36 fold=6 maxD=2.58` (`float=29 grow=2.838`) | C3 `conf=3 poke=0 spk=37 fold=16 maxD=2.30` (`float=26 grow=3.316`).
  - `T1-strap Plus@1`: H9b `conf=2 poke=44 spk=30 fold=17 maxD=2.58` | C2 `conf=1 poke=1,167 spk=20 fold=0 maxD=2.95` | C3 `conf=0 poke=9 spk=31 fold=8 maxD=1.57`.
- **Owner visual review (3 BodySlide shots, `Fix Clipping` off):**
  - `Steel Breastplate`: owner confirmed no major change on `WinterOnBustier`; `PlusOnBaphomet` retains twin symmetrical upper-inner ovals plus lower-outer pink specks on **both** plates.
  - `Imperial Light T1-strap`: still floats wide as a flat rectangular box on `WinterOnBustier`; looks snug and clean on `PlusOnBaphomet` (`poke=9`, `conf=0`).
- **Caveats confirmed by code audit:** (1) `MorphEngine.py:2632` invokes `_compute_pushout_vector(..., num_iters=1)` during single-slider conformation, so `dir_m` runs *before* cached pre-stress — all 6 existing H9b caches are stale vs Canary #2. (2) `scorecard.json` headline `float_n`/`grow` switched worst poses between runs (`Winter` vs `Plus`), and `per_pose` omits both fields; Stage 0 must compute matched-pose `float_n`/`grow` against original authored deltas.
- **Decision:** Close Canary #3; restore **Canary #2 (`4/6/0.45`, `dir_m=True`, `crse=True`)** as the experimental baseline (H9b stays production default). Approved next sequence: Stage 0 (matched captures + pose-matched `float_n`/`grow`) → Stage 1 (**B**: coupled no-harm guard + step halving) → Stage 2 (**C**: smooth incremental correction delta) → Stage 3 (**B+C**) → Stage 4 (**A**, bounded multi-preset correction) → Stage 5 (opt-in native canary + WW sweep, keeping `T1-strap` in regression checks).

### Stage 0b & Stages 1–3: Matched Canary #2 Captures + UBE B/C Shadow Screen (`2026-12-23`)

- **Fresh matched Canary #2 captures (`eng=110807`, `4/6/0.45`, `dir_m=True`, `crse=True`):**
  - `Breastplate (Bouncy)`: `ws5_probe_20261223_212616_021_p34732` (RSS 1,510 MiB)
  - `Gorget`: `ws5_probe_20261223_213623_597_p10380` (RSS 1,165 MiB)
  - `Cloak-main`: `ws5_probe_20261223_213815_191_p36652` (RSS 1,142 MiB)
  - `Cloak-upper`: `ws5_probe_20261223_214005_617_p34960` (RSS 1,008 MiB)
  - `S2`: `ws5_probe_20261223_214109_548_p34348` (RSS 1,117 MiB)
  - `T4`: `ws5_probe_20261223_214358_213_p36428` (RSS 1,534 MiB)
- **Script fixes before run:** fixed `state["cloth"]["sg"]` → `cloth["v"]/cloth["t_active"]`, `scoring.get(...)` with `judge_snapshot` defaults (`test_pack.json` omits `exclude_overhang`/`overhang_dz`), `Metrics.EPS_REST` → `Metrics.DEFAULT_EPS_REST`, and `<Shape target="...">` lookup in `tools/ws5_matched_pose_diag.py` and `tools/ws5_ube_bc_screen.py`.
- **Stage 0b matched-pose diagnostic (`ws5_matched_pose_20261223_222306/matched_pose.json`, disk OSD/NIF vs original authored deltas):**
  - `Breastplate (Bouncy)`: `WinterExact@1` `float=173 grow=1.323 conf=23 poke=50 spk=88 fold=63 crsh=3 maxD=3.72 peak=16.45` | `Plus@1` `float=115 grow=1.885 conf=26 poke=187 spk=123 fold=93 crsh=7 maxD=2.25 peak=20.47`.
  - `Gorget`: `WinterExact@1` `float=1 grow=0.000 conf=0 poke=0 spk=1 fold=28` | `Plus@1` `float=0 grow=0.000 conf=80 poke=28 spk=2 fold=30`.
  - `Cloak-main`: `WinterExact@1` `float=1 grow=0.000 conf=2 poke=0 spk=0 fold=20` | `Plus@1` `float=0 grow=0.000 conf=44 poke=45 spk=0 fold=14`.
  - `Cloak-upper`: `WinterExact@1` `float=0 grow=0.171 conf=5` | `Plus@1` `float=0 grow=0.541 conf=3`.
  - `S2`: `WinterExact@1` `float=0 grow=0.100 conf=0` | `Plus@1` `float=0 grow=1.506 conf=0`.
  - `T4`: `WinterExact@1` `float=203 grow=0.000 conf=39 poke=18 spk=113 fold=340` | `Plus@1` `float=27 grow=0.000 conf=50 poke=8 spk=188 fold=340`.
  - *(Note: `matched_pose_diag` scores serialized disk `cloth["fields"]`, whereas `ws5_ube_bc_screen` scores in-memory `ws5_upstream.replay` output, which matches `capture["legacy"]` bitwise.)*
- **Stages 1–3 shadow screen (`ws5_ube_bc_20261223_223144/screening.json`, 27 native guards per shape):**
  - **`b_guard` — REJ (5/6 `REJ`, `S2` `PASS`):**
    - `Steel`: `Spk 1,125→1,238`, `Poke 3,390→2,764 (-626)`, `PenT 3,222→2,898`, `Fold 1,898→1,854`, `Float 2,852→2,641`, `NewBur=156 Deep=270`, `Calls/Rev=150/10,687` (`Plus conf 25→30`).
    - `Gorget`: `Spk 6→25`, `Fold 410→312`, `NewBur=6 Deep=42`, `Calls/Rev=45/4`.
    - `Cloak-main`: `Spk 2→10`, `Fold 254→307`, `NewBur=1 Deep=13`, `Calls/Rev=24/1`.
    - `Cloak-upper`: `NewBur=4 Deep=35`, `Calls/Rev=22/0` — *zero groups reverted yet still diverged due to halved groups (`0 < sc < 1`, not counted in `Rev`) and/or unconditional post-feather `_apply_coupling_finalize` against ref body vs native body evaluation.*
    - `T4`: `Spk 1,638→1,642`, `Fold 7,259→7,450`, `NewBur=75 Deep=49`, `Calls/Rev=71/8,341`.
    - Per-call ref-body feather guarding did **not** guarantee shape-level no-harm across 27 native guard poses and introduced step-edge spikes where groups were reverted/halved.
  - **`c_incr` — CLEAR REJ (6/6 `REJ`):**
    - Cut outward ballooning sharply (`Steel Float 2,852→1,852`, `Winter grow 1.105→0.738`, `Plus grow 1.906→1.761`, `Poke 3,390→2,525`; `Gorget`/`Cloak-main` `Float → 0`; `T4 Float 1,002→807`).
    - Severely regressed smoothness on every shape because prior accumulated pushes stayed unsmoothed: `Steel Spk 1,125→2,025 (+80%)`, `Fold 1,898→2,499`, `Peak 20.48→23.89`, `NewBur=457 Deep=293`; `Gorget Spk 6→67`, `PenT 469→684`, `NewBur=39 Deep=82`; `Cloak-main Spk 2→30`, `Fold 254→573`, `Crush 150→417`, `NewBur=46 Deep=67`; `Cloak-upper Fold 0→135`, `NewBur=201 Deep=600`; `T4 Poke 1,164→1,493`, `Fold 7,259→8,065`, `NewBur=280 Deep=393`.
  - **`bc_both` — CLEAR REJ (6/6 `REJ`):** nearly identical to `c_incr` (`Steel Spk 2,024`, `Fold 2,532`, `NewBur=447 Deep=282`, `Calls/Rev=144/4,547`).
- **Decision:** Reject `b_guard`, `c_incr`, and `bc_both` as implemented. Keep **Canary #2 (`4/6/0.45`, `dir_m=True`, `crse=True`)** as the experimental baseline and **H9b** in production. Next gate: Stage 4 (**A**: bounded multi-preset active-set correction with explicit infeasibility reporting & outward penalty) and/or optional separate `EnvMap`/`EnvMask` (`F`) metal diagnostic for `Steel`, reusing the 6 fresh Canary #2 caches.

### Optional UBE Technique F: `EnvMap`/`EnvMask` Metal Detection & Rigidification Diagnostic (`2026-12-23`)

- **Tool:** `tools/ws5_env_metal_diag.py` (fixed `ws5_cached` `pynifly` stub bypass by importing `pyn.pynifly` directly; fixed `solid_only` unconditional seam sync on shapes with 0 solid components). Reused the 6 fresh Canary #2 captures (`eng=110807`).
- **Source NIF `EnvMap`/`EnvMask` inspection (`ws5_env_metal_20261224_003751/metal_diag.json`) — 6/6 clean classification:**
  - `Breastplate (Bouncy)`: **`METAL=YES`** (`EnvMap=textures\cubemaps\ShinyBright_e.dds`, `EnvMask=textures\armor\steel\m\SteelArmor_M.dds`, `Comp=4 Solid=0 Smth=4 MaxDiag=35.35`).
  - `S2`: **`METAL=YES`** (`EnvMap=textures\0halofarm\cubemaps\paladindark_e.dds`, `EnvMask=textures\0halofarm\nordicbikini\nordiccarvedcuirass_m.dds`, `Comp=6 Solid=0 Smth=6 MaxDiag=20.70`).
  - `Gorget`: `no` (`Comp=2 Solid=0 Smth=2`) · `Cloak-main`: `no` (`Comp=1`) · `Cloak-upper`: `no` (`Comp=1`) · `T4`: `no` (`Comp=64 Solid=44 Smth=20`).
- **Shadow rigidification screen (earlier full run before `--inspect-only`):**
  - **Post-stress (`metal_rigid2`/`4`) — CLEAR NO-GO:** `Steel` `Spk 1,125→160/63`, **but `Poke 3,390→16,209/28,012 (4.8×/8.3×)`**, `PenT 3,222→4,878/6,931`, `NewBur=852/1,969`.
  - **Pre-stress (`pre_rigid4`, UBE order) — strong on the two `METAL=YES` shapes, harmful on `T4`:**
    - `Breastplate (Bouncy)` (`METAL=YES`): `Spk 1,125→825 (-27%)`, `Fold 1,898→893 (-53%)`, **`PenT 3,222→2,592 (-630)`**, `Crush 144→105`, `Peak 20.48→18.90`, `Winter conf 27→18 fold 68→25`, `Plus spk 117→64 fold 93→43` *(tradeoff: `Poke 3,390→3,887`, `Float 2,852→3,111`, `Winter grow 1.105→1.390`, `Plus conf 25→33`, `NewBur=301 Deep=201`)*.
    - `S2` (`METAL=YES`): `Spk 0→0`, `Poke 0→0`, `Fold 59→2 (-97%)`, `Crush 114→8 (-93%)` *(minor: `PenT 36→58`, `Float 3→17`, `NewBur=4 Deep=0`)*.
    - `T4` (`METAL=no`, auto-excluded by `EnvMap`/`EnvMask`): regressed (`Spk 1,638→2,584`, `Float 1,002→1,544`, `NewBur=660 Deep=760`).
    - Non-metal shells also showed smoothing tradeoffs: `Cloak-main` `Spk 2→0 Poke 206→130 PenT 1,319→983 Fold 254→4 Peak 9.28→5.52` (`NewBur=49 Deep=45`); `Gorget` `Fold 410→0 Float 8→0 Peak 8.74→5.59` (`PenT 469→566`, `NewBur=60 Deep=93`).
  - *(Audit note: that earlier full run had a harmless `solid_only` seam-sync-on-noop bug on `S2` only (`Chg=11`, `Fold 59→51`, no other metric change), subsequently fixed in `tools/ws5_env_metal_diag.py` with a unit test; all `metal_rigid*` and `pre_rigid4` numbers are unaffected.)*
- **Takeaway:** `EnvMap`/`EnvMask` cleanly isolates shiny metal plates (`Steel`, `S2`) from multi-part straps (`T4`). Post-stress rigidification fails badly; **pre-stress** `EnvMap`/`EnvMask` smoothing (`pre_rigid4`) is a promising opt-in candidate for curved metal plates (`Spk`/`Fold`/`PenT` down) though it still leaves `Steel` `Plus` holes/poke tradeoffs (`conf 25→33`, `NewBur=301`). Next options (pending Astra review): `pre_rigid` round sweep (`1`/`2` vs `4`) and `EnvMap` vs component-size gating question, or Stage 4 (bounded multi-preset active-set `A` against residual `Steel`/`Gorget`/`Cloak-main` clips).

### Priorities 1–3: Materialized Disk Parity, 4-Endpoint Stage 0, & Option 1 `pre_rigid` 1/2/4 Sweep (`2026-12-24`)

- **Methodology upgrades (`tests/test_reporting.py`, `tests/test_ws5_ube_bc_screen.py`, `tests/test_ws5_env_metal_diag.py` — 27/27 PASS):**
  - Materialized all candidate editable deltas onto full serialized disk fields (`ws5_native_context.materialize`) preserving omitted fixed morphs (`VanillaSSELo`, sparse OSD/`xf` round-trip) and asserted bitwise `control` parity across `cloth["fields"]`.
  - Enforced `lost_meas_verts == 0` in aggregate `shape_guard_passed`, added `Smear` totals, unique vs. occurrence counts, resolved contacts, before/after signed depths, pose recurrence, and per-pose deltas (`evaluate_shape_no_harm_detailed`).
  - Upgraded `tools/ws5_matched_pose_diag.py` to all 4 canonical endpoints (`WinterOnBustierExact@1`, `BustierXL@1`, `PlusOnBaphometExact@1`, `PlusOnBaphomet@1`), preventing scorecard `BustierXL@1` (`0%` WW) / `PlusOnBaphomet@1` (`75%`) mis-aliasing, and fixed `inspect_converted` (`pynifly.NifFile`, `<Shape target>`, `pack["scoring"]`).
- **Stage 0 4-endpoint run (`ws5_matched_pose_20261224_014333/matched_pose.json`, H9b/C2/C3 scorecards + 6 C2 caches):**
  - `Breastplate (Bouncy)` calibrated scorecards (`Winter70%`): H9b `float=141 grow=1.211 conf=28 penT=94 poke=151 spk=148 fold=142 smear=139 maxD=5.64 peak=20.17` vs C2 `conf=24 penT=85 poke=63 spk=88 fold=63 smear=151 maxD=3.81 peak=16.45` (`cache: float=173 grow=1.323`) vs C3 `float=159 grow=1.159 conf=27 penT=89 poke=70 spk=100 fold=88 smear=149 maxD=3.32 peak=18.80`.
  - `Breastplate (Bouncy)` C2 full 4-endpoint cache profile: `Winter70%` `173/1.323 conf=23 poke=50`, `Winter100%` `178/1.537 conf=35 poke=161`, `Plus75%` `106/1.749 conf=31 poke=155`, `Plus100%` `115/1.885 conf=26 poke=187`.
  - `Imp Light T1-strap` calibrated scorecards: `Winter70%` `float 25→29→26`, `grow 2.840→2.838→3.316`; `Plus75%` `poke 44→1,167→9`, `conf 2→1→0`.
- **Serialized `pre_rigid` 1/2/4 sweep (`ws5_env_metal_diag.py @caps --verify-zaps`):**
  - **Control disk parity verified 6/6:** `Breastplate` (`3,080` poke, `2,844` penT), `Gorget` (`135/1,019`), `Cloak-main` (`233/1,129`), `Cloak-upper` (`0/194`), `S2` (`0/8`), `T4` (`271/3,978`).
  - **`S2` (`METAL=YES`) — PASS 27/27 at `pre_rigid1`, `pre_rigid2`, AND `pre_rigid4`:** `Fold 56→52→20→2 (-96%)`, `Smear 260→127→52→23 (-91%)`, `Crsh 116→58→12→8 (-93%)`, `PenT=8`, `Poke=0`, `Spk=0`, `Float 5→24→32→40`, `NewB=0`, `Deep=0`, `Lost=0`, `UniqH=0`. Earlier `Plus@0%` 4 hits disappeared under serialized disk parity.
  - **All 4 non-metal shapes (`Gorget`, `Cloak-main`, `Cloak-upper`, `T4`) — REJ across `1/2/4`:** confirms `EnvMap`/`EnvMask` selector (`Gorget UniqH=55/60/61`, `Cloak-main 28/34/44`, `Cloak-upper 21/24/30`, `T4 316/367/425`).
  - **`Breastplate (Bouncy)` (`METAL=YES`) — REJ (`UniqH=146/142/135`), strong `pre_rigid1` smoothness separation:**
    - `pre_rigid1`: `Spk 1,211→1,105 (-9%)`, `Fold 1,851→1,121 (-39%)`, `Crsh 155→103 (-34%)`, `PenT 2,844→2,709`, `Float 3,229→3,189`, `Smear 4,061→4,074 (+0.3%!)`, `Winter70% grow 1.323→1.335`, `Plus75% 1.749→1.747`, `Plus100% 1.885→1.810`, `uniq_resv=110 (551 occ)`, `UniqH=146 (new=97, deep=85; NewB=299 Deep=257)`.
    - `pre_rigid2`: `Spk 914 (-25%)`, `Fold 943 (-49%)`, `Crsh 98 (-37%)`, `Smear 4,701 (+16%)`, `Poke 3,203 (+4%)`, `UniqH=142`.
    - `pre_rigid4`: `Spk 901 (-26%)`, `Fold 880 (-52%)`, `PenT 2,643 (-7%)`, **but `Smear 5,302 (+31%)`, `Poke 3,943 (+28%)`, `Float 3,636 (+13%)`**, `UniqH=135`.
  - **Localization takeaway (`Steel`):** top harmed vertex pair in `pre_rigid1` (`vid=441, 479`: `+3.867→-3.863`, `drop=7.730`, `rec=14` @ `Plus@0.6`) and `148, 182` (`+4.022→-3.966`, `drop=7.988`) match the **exact `feather_incl` bifurcation pair (`vid 441, 479`)** from `plus_holes_diag_20261222_205505`. Pre-stress perturbations trigger a discrete pushout/triangle sign flip rather than gradual shrinkage.
  - **Serialized materialized `B` / `C` / `B+C` re-score (`ws5_ube_bc_screen.py @caps --verify-zaps`):** confirmed every original rejection verdict under exact disk parity (`NewB/Deep/Lost/Resv`):
    - `Breastplate (Bouncy)` (`control` `Spk 1,211 Poke 3,080 PenT 2,844 Fold 1,851 Smear 4,061 Crsh 155 Float 3,229 Peak 20.75`): `b_guard` **`REJ`** (`Spk 1,314 Poke 2,873 PenT 2,854 Fold 1,853 Smear 3,913 Float 3,181 Peak 21.21 NewB=173 Deep=276 Lost=0 Resv=274 Calls/Rev=150/10,687`); `c_incr` **`REJ`** (`Spk 2,099 Poke 2,893 PenT 2,971 Fold 2,458 Smear 3,587 Float 2,461 Peak 24.51 NewB=434 Deep=295 Resv=600 Calls/Rev=147/0`); `bc_both` **`REJ`** (`Spk 2,104 NewB=441 Deep=273 Resv=577 Calls/Rev=144/4,547`).
    - `Gorget`: `b_guard` `REJ` (`7/97/0/2`), `c_incr` `REJ` (`39/251/0/8`), `bc_both` `REJ` (`40/251/0/8`).
    - `Cloak-main`: `b_guard` `REJ` (`3/47/0/1`), `c_incr` `REJ` (`27/116/0/14`), `bc_both` `REJ` (`27/116/0/14`).
    - `Cloak-upper`: `b_guard` `REJ` (`8/33/0/0, Calls/Rev=22/0`), `c_incr` `REJ` (`193/550/0/0`), `bc_both` `REJ` (`193/550/0/0`).
    - `S2`: `b_guard`, `c_incr`, `bc_both` ALL `PASS` (`0/0/0/0`; `c_incr` `Fold 56→46, Float 5→3, Smear 260→279`).
    - `T4`: `b_guard` `REJ` (`61/35/0/14, Calls/Rev=71/8,341`), `c_incr` `REJ` (`56/267/0/122`), `bc_both` `REJ` (`95/246/0/107`).
  - **Steel `pre_rigid1` bifurcation attribution & `pre_rigid1_dir` (`ws5_env_metal_20261224_024158/metal_diag.json`):**
    - `pre_rigid1_dir` (1-round `dir_m`-style radial magnitude preservation) remained **`REJ`** on `Breastplate (Bouncy)` (`Chg=85 Rel=-5.8% Spk 1,211→1,089 Poke 3,080→3,336 PenT 2,844→2,839 Fold 1,851→1,187 Smear 4,061→3,886 Crsh 155→93 Float 3,229→2,980 Peak 19.71 NewB=303 Deep=286 Resv=467 UniqH=164`).
    - `--trace-bifurcation` proved **`pushout_bifurcation` 4/4 in both arms**: `pre_rigid1` `vid 441/479` (`pre_mv=0.620 post_mv=0.401 pre_sd=+1.484→+2.009 tri=6607→12590 old_tri_sd=+4.038 post_sd=-3.863`), `vid 105` (`pre_mv=3.060 post_mv=2.705 pre_sd=+0.769→-2.211 tri=22933→7698 old_tri_sd=+6.306`), `vid 533` (`pre_mv=0.427 post_mv=5.365 pre_sd=-3.983→-4.234 tri=7756→20927 old_tri_sd=-3.203`); `pre_rigid1_dir` `vid 148/182` (`pre_mv=1.032 post_mv=0.396 pre_sd=+1.464→+2.389 tri=6599→3583 old_tri_sd=+4.299`), `vid 441/479` (`pre_mv=1.017 post_mv=0.665 pre_sd=+1.381→+2.297 tri=6607→3591 old_tri_sd=+4.137`). **Close `pre_rigid*` on `Steel`.**
  - **Stage 4 multi-preset active-set `A` screen (`ws5_stage4_a_20261224_024939/stage4_a.json`):** **`PASS 6/6` (`27/27` guards, `NewB=0 Deep=0 Lost=0`)** across all 6 shapes on both `a_clear` and `a_full`:
    - `Cloak-main`: `a_clear` (`Chg=2 Slv=19 locked=4 t3_only=18 nl_rej=17`) delivered a **strict win on every metric** (`Poke 233→211 PenT 1,129→1,083 Fold 281→249 Smear 2,305→2,180 Crsh 178→170 Resv=26 UniqR=12`). `a_full` (`Chg=6 FlR=23`) cut `Float 31→19` (`Fold 281→609`).
    - `Gorget`: `a_clear` (`Chg=2 Slv=29 locked=58 t3_only=21 nl_rej=13`) cut `Spk 9→6 Poke 135→121 PenT 1,019→930 (-89) Smear 2,380→2,353 Peak 8.87→8.37 Resv=64 (UniqR=36)` (`Plus75% conf 62→58`, `Fold 421→583`). `a_full` (`FlR=30`) hit `Spk 0 Poke 108 PenT 906 Float 23→14 Peak 7.67 Resv=107 (UniqR=44)` (`Plus75% conf 62→51`, `Fold 689`).
    - `Breastplate (Bouncy)`: `a_clear` found LP-feasible solutions for all `50` editable buried groups (`locked=23 t3_only=90 opp_bur=0 blk_pose=0 blk_t3=0`), **but `_commit_group_nonlinear` rejected all `50` (`nl_rej=50`, `Chg=0`)**. `a_full` (`Chg=15 FlR=89`) cut `Float 3,229→3,008` (`Win70% 173→155 grow 1.323→1.193`, `Win100% 178→155 grow 1.537→1.395`) and resolved `34` (`UniqR=10`), but uncoupled float pull-back inflated `Fold 1,851→3,102`, `Smear 4,061→4,806`, and `Poke 3,080→3,242`.
    - `Cloak-upper` (`Chg=0 locked=70`) & `S2` (`a_clear Chg=0 locked=3`): byte-identical `PASS`. `S2 a_full` (`FlR=146 Plus100% grow 1.506→1.302`) exploded `Fold 56→2,751` and `Smear 260→1,708`.
    - `T4`: `a_clear` (`Chg=10 Slv=43 locked=74 t3_only=104 nl_rej=19`) cut `PenT 3,978→3,946` (`Resv=79 UniqR=43`, `Spk 1,740→1,741`, `Fold 7,260→7,483`); `a_full` (`Float 2,759→2,082`) inflated `Fold 7,260→11,372`.
  - **Stage 4 `a_clear` `nl_rej` attribution re-run (`ws5_stage4_a_20261224_035308/stage4_a.json`, 40/40 unit tests passed):** **`PASS 6/6` (`27/27` guards, `NewB=0 Deep=0 Lost=0`)**. Proved `nl_edge` micro-growth above the clamped already-over-limit ceiling drives **98%** of `Steel`'s rejections (`+0.0001u` to `+0.0019u` rejected across all 5 backtracking alphas):
    - `Breastplate (Bouncy)`: `Chg=0 Slv=0 (subq=0)` — `buried=163 (locked=23 t3_only=90 nl_rej=50)` -> **`nl_edge=49 nl_nh_ctrl=1`** (e.g., `vid=23 BustierXL@0 edge=8.2242->8.2244>8.2242`, `vid=26 BustierXL@0.3 edge=9.5022->9.5353>9.5022`, `vid=29 BustierXL@0.3 edge=9.215->9.2176>9.215`, `vid=30 PlusOnBaphomet@0.5 edge=10.8493->10.8512>10.8493`).
    - `Gorget`: `Chg=2 Slv=31 (subq=2)` — `locked=58 t3_only=21 nl_rej=12` (**`nl_edge=12`**, e.g. `vid=260 BustierXL@0.8 edge=4.044->4.0441>4.044`, `vid=480 BustierXL@0.2 edge=4.2556->4.2561>4.2556`) — `Spk 9→6 Poke 135→121 PenT 1,019→930 Fold 421→583 Smear 2,380→2,353 Crsh 75→77 Peak 8.87→8.37 Resv=64 (UniqR=36)`.
    - `Cloak-main`: `Chg=2 Slv=21 (subq=2)` — `locked=4 t3_only=18 nl_rej=16` (**`nl_edge=16`**, e.g. `vid=37 BustierXL@0.1 edge=4.4796->4.4802>4.4796`, `vid=390 PlusOnBaphomet@1 edge=4.0494->4.1055>4.0494`) — **strict win on every metric:** `Poke 233→209 PenT 1,129→1,081 Fold 281→243 Smear 2,305→2,159 Crsh 178→170 Peak 9.48 Resv=26 (UniqR=12)`.
    - `Cloak-upper`: `Chg=0 (locked=70)`; `S2`: `Chg=0 (locked=3)`.
    - `T4`: `Chg=11 Slv=53 (subq=10)` — `locked=74 t3_only=104 nl_rej=15` (**`nl_edge=11 nl_nh_ctrl=4`**, e.g. `vid=1050 Tier3:BVore edge=5.2091->5.2096>5.2091`, `vid=1051/1056 nl_nh_ctrl BustierXL@1 sd=1.5409->-1.4518`) — `Spk 1,740→1,741 Poke 271→281 PenT 3,978→3,952 Fold 7,260→7,497 Smear 8,420→8,858 Crsh 396→427 Peak 11.42 Resv=80 (UniqR=43)`.
    - **Stage 4 edge-aware LP & micro-slack run (`ws5_stage4_a_20261224_043343/stage4_a.json`):** **`PASS 6/6` (`27/27` guards, `NewB=0 Deep=0 Lost=0`)**. **`a_clr_sl` (`+0.05u` micro-slack only on already-over-limit edges, never creating new spikes) eliminated `nl_edge` completely (`0` remaining across all 6 shapes):**
      - `Breastplate (Bouncy)`: `a_clr_lp` (`blk_e=4 nl_edge=39` from `1e-5` curvature, `Chg=17 Slv=14`) hit `Spk 1,241 Poke 3,234 PenT 2,840 Resv=9`. **`a_clr_sl`** (`Chg=27 Slv=87 subq=10 nl_edge=0 nl_nh_ctrl=2 [T3]`) cut **`Spk 1,211→1,190 (-21)`**, `PenT 2,844→2,797 (-47)`, `Float 3,229→3,205 (-24)`, **`Resv=87 (UniqR=45)`**, `Peak 20.75→20.78`; tradeoff: `Poke 3,080→3,269 (+189)`, `Fold 1,851→1,911 (+60)`, `Smear 4,061→4,193 (+132)`, `Crsh 155→169 (+14)`.
      - `Gorget`: `a_clr_lp` (`Chg=5 Slv=44 blk_e=2 nl_edge=5`) hit `Spk 4 PenT 888 Fold 511`. **`a_clr_sl`** (`Chg=3 Slv=47 nl_rej=0`) cut **`Spk 9→5`**, `Poke 135→120 (-15)`, **`PenT 1,019→867 (-152, -15%)`**, `Fold 421→483` (down from `583`), `Smear 2,380→2,373`, `Peak 8.87→8.37`, `Resv=79 (UniqR=48)`.
      - `Cloak-main`: `a_clr_lp` (`Chg=7 Slv=31 nl_edge=12`) hit `Poke 211 PenT 1,057 Fold 239`. **`a_clr_sl`** (`Chg=4 Slv=47 nl_rej=0`) — **strict win on every metric:** `Spk 2→2`, **`Poke 233→195 (-38, -16%)`**, **`PenT 1,129→1,017 (-112, -10%)`**, **`Fold 281→219 (-62, -22%)`**, **`Smear 2,305→2,160 (-145)`**, `Crsh 178→165 (-13)`, `Float 31→31`, `Peak 9.48`, `Resv=48 (UniqR=27)`.
      - `Cloak-upper` (`locked=70`) & `S2` (`locked=3`): byte-identical `PASS`.
      - `T4`: `a_clr_lp` matched `a_clear` (`Slv=53`); **`a_clr_sl`** (`Chg=14 Slv=73 nl_edge=0 nl_nh_ctrl=4`) cut `PenT 3,978→3,900 (-78)`, `Resv=119 (UniqR=57)`, `Spk 1,740→1,742`, `Poke 271→284`, `Fold 7,260→7,665`, `Smear 8,420→8,830`, `Crsh 396→428`, `Float 2,759→2,757`, `Peak 11.42`.
    - **Priority 4 — Technique G bone-aware binding audit CLOSED (`ws5_bone_bind_20261224_053655/bone_diag.json`, 7/7 shapes):** **ruled out bone-mismatch binding** as the cause of `T1-strap`'s `Winter` float or `Steel`/`Gorget`/`Cloak-main`/`T4` defects:
      - `Breastplate (Bouncy)` (`576v`): `ArmBr=205 BdyBr=206 NB->Br=0 Br->NB=0 MisMt=2 KnnMx=0 EdgJp=58 MeanL1=0.005 W_Flt=299 (F_NB=0.0% F_Br=61.2%)`.
      - `Gorget` (`2,054v`): `ArmBr=312 BdyBr=297 NB->Br=0 Br->NB=2 MisMt=42 KnnMx=0 EdgJp=0 MeanL1=0.010`.
      - `Cloak-main` (`1,769v`): `ArmBr=349 BdyBr=334 NB->Br=0 Br->NB=0 MisMt=33 KnnMx=0 EdgJp=0 MeanL1=0.012`.
      - `Cloak-upper` (`192v`): `ArmBr=0 BdyBr=0 NB->Br=0 Br->NB=0 MisMt=1 KnnMx=0 EdgJp=0 MeanL1=0.009`.
      - `T4` (`3,100v`): `ArmBr=1,966 BdyBr=1,967 NB->Br=0 Br->NB=0 MisMt=39 KnnMx=0 EdgJp=0 MeanL1=0.013 W_Flt=1,133 (F_Br=99.1%)`.
      - `T1-strap` (`91v`, direct `--osp`): `ArmBr=36 BdyBr=30 NB->Br=0 Br->NB=0 MisMt=8 KnnMx=0 EdgJp=17 MeanL1=0.047` (note: `W_Flt=0` because no capture was passed; `L/R Breast01/02/03` weights match breast binding).
      - `S2` (`842v`): only shape with `NB->Br>0` (`14v`, `MisMt=46`, `MeanL1=0.065`), **but `SB_dMed=+1.439`** (same-bone rebind moves verts *farther*, worsening float). **Close Technique G.**
    - **Stage 4 `a_clr_sl` `Breastplate` `Poke +189` attribution (`tools/ws5_poke_diff_diag.py`, Judge 1.4 `parity=OK`, `max_dist=2.5`):** `ctrl=3,080 arm=3,269 net=+189 (+675 / -486)` on `slv=87` — **not a geometry regression, overwhelmingly a partial-pullout transition artifact:**
      - `tri_states`: **`still_has_buried_corner=614` (91.0%)**, `corners_cleared_chord_sag=32` (4.7%), `all_corners_clear=29` (4.3%).
      - `causes`: **`shifted_into_tri_interior=404` (59.9%)**, `normal_aligned_past_0.25=117` (17.3%), `entered_max_dist=114` (16.9%), **`crossed_cloth_plane=30` (4.4%)**, `entered_knn_window=10` (1.5%).
      - Examples moved sharply *closer* to clearing (`d=0.3782->0.0663 csd=-0.305->+0.131`, `d=0.1835->0.0795 csd=-0.2698->+0.3446`, `d=0.8075->0.2284 csd=-0.0363->+0.0354`). Top poses: `BustierXL@1 (+37)`, `PlusOnBaphomet@1 (+27)`, `BustierXL@0.9 (+26)`.
    - **Stage 5 opt-in prototype wired (`2026-12-24`, default `False`):** added standalone `ActiveSetClear.py` (clean-room, zero `bench/` or `tools/` imports, shared per-sliderset surface cache, per-shape fail-safe fallback) + `Config.ENABLE_ACTIVE_SET_CLEAR = False` (included in `Converter.compute_config_hash()` and `bench/Report.build_config_payload()` **only when `True`**, leaving Canary #2 hash unchanged). Ready for native 49-shape Canary #4 + continuous `0.0–1.0` WW sweep (keeping `T1-strap` in regression checks, `Fix Clipping` off).
    - **Stage 5 Canary #4 — `ENABLE_ACTIVE_SET_CLEAR = True` (`20261224_063649_949_p27740`, `fp=facb87f16e9e`, `eng=1.0(ad3928)`, `cfg=383964`, `in=1170d2`, `judge=1.4[full:active](b1b1cc)`) — REJECTED as wired:**
      - All 5 conversion batches succeeded with zero fallback errors. Continuous sweep `sweep_20261224_065340_387_p3788` (`cfg=72b169`, `544.2s`, `judge=1.4[sweep:0.1:active](4ce920)`): gated `2/49` clean across all `t` (`BustierXL:2/49`, `PlusOnBaphomet:2/49`); diagnostic `WG1.2Only:3/49`, `PlusXLOnly:2/49`. Notable sweep rows: `Blades B1` `MaxD 2.92 wEdg 6.0 Flt 68`, `Imp Light Gorget` `Conf@0.5 Poke@0.6 Spk@0.2 MaxD 0.96`, `Imp Light Cloak-main` `Poke@0.4 Spk@0.5 Crsh@0.1 MaxD 1.05`, `Steel Breastplate` `MaxD 4.05 wEdg 20.5 Flt 123`.
      - **Mode mismatch caveat:** `Bench.py compare` vs C2 (`20261223_060614_951_p34220`) and H9b (`20261223_041828_910_p33932`) warned `check_mode: fast:active -> full:active` (`fast` scores `@1.0` only; `full` scores `0.25, 0.50, 0.75, 1.0`). Raw headline totals (`Conf 1,962→2,224`, `Poke 4,677→5,374`, `Spk 335→148`, `Fold 1,943→1,892`, `Crsh 398→395`; `Reg: 33`) were not apples-to-apples—the `Spk 335→148` drop was a `full`-mode worst-pose selection artifact.
      - **True apples-to-apples `@1.0` totals `(Conf, Poke, Spk, Fold, Crsh)` from `scorecard.json`:**
        - `C2 worst(fast)`: `(1962, 4677, 338, 1953, 401)` vs `C4 worst(@1)`: **`(1842, 4909, 341, 2360, 410)`** (`Conf -6.1%`, `Poke +5.0%`, `Spk +0.9%`, **`Fold +20.8%`**, `Crsh +2.2%`).
        - `C2 sum(@1)`: `(3445, 10431, 656, 4033, 855)` vs `C4 sum(@1)`: **`(2834, 10660, 652, 6553, 1166)`** (**`Conf -17.7%`**, `Poke +2.2%`, `Spk -0.6%`, **`Fold +62.5%`**, **`Crsh +36.4%`**).
      - **Direct `Imperial Light` smoke check (C2 vs C4):** `FinalCheck` rose `1,417→2,462` (`BustierXL 232→448`, `WinterOnBustier 141→640`, `PlusOnBaphomet 250→366`, `DevourmentBelly 408→618`, `B1-crotch 257→840`, `Skirt 336→521`, `Abs 229→325`).
      - **Attribution & decision:** `ActiveSetClear.py` lacked a fold/crush no-harm guard and used a smaller 10-pose schedule against `ref.base_verts` (`22,906v`) instead of Stage 4's 27-guard grid on the joined body (`31,463v`). **Rejected as wired;** `ENABLE_ACTIVE_SET_CLEAR` restored to `False`. Production **H9b** and experimental baseline **Canary #2** (`4/6/0.45`, `dir_m+crse`) unchanged.
    - **Console log trimming (`2026-12-24`):** Added non-result `Config.VERBOSE_CONSOLE_LOG = False` and `Converter.py --verbose` (Judge `1.4` under `bench/` untouched; `config_hash` unchanged). Default console prints 1-line per-SliderSet summaries (top 3 shapes) and writes full per-shape diagnostics to `<out_mod_dir>/conversion.log` (outside `CalienteTools/BodySlide`, safe for `golden check`). Verified on Windows smoke run (`Bikini Rep-Imp Light(3BA).osp`, `31.1s`) and `tests.test_reporting` (`10/10`). Note: `golden check` diff (`c91e615b3dcf` -> `bdd841201e18`) reflects H9b golden vs Canary #2 `cfg=4ac51b` (`dir_m+crse`), not the logging change.
    - **Stage 5 Canary #4b — `ActiveSetClear.py` with strict fold/crush no-harm guard (`20261224_170658_575_p9156`, `fp=7ba96a460d40`, `eng=1.0(d3c9e4)`, `cfg=383964`, `in=1170d2`, `judge=1.4[fast:active](0a8f69)`) — NUMERICAL PASS, pending owner visual review:**
      - Added clean-room patch-sized local fold/crush no-harm guard (`fold_crush_guard=True`, `O(|patch|)` remap; zero `bench/`/`tools/` imports) + `tests/test_active_set_clear.py` (Judge 1.4 parity unit tests passed on Windows alongside `tests.test_reporting`).
      - **Matched `fast:active` `Bench.py compare`:**
        - vs **C2** (`20261223_060614_951_p34220`): `Grouped: 49 | Better: 9 | Same: 14 | Drift: 5 | Mixed: 18 | Worse: 3 | Reg: 21` — `Conf 1,962→1,851 (-5.7%)`, `Poke 4,677→4,765 (+1.9%)`, `Spk 335→338 (+0.9%)`, `Fold 1,943→1,982 (+2.0%)`, `Crsh 398→383 (-3.8%)`.
        - vs **H9b** (`20261223_041828_910_p33932`): `Grouped: 49 | Better: 8 | Same: 2 | Drift: 2 | Mixed: 37 | Worse: 0 | Reg: 37` — `Conf 1,894→1,851 (-2.3%)`, `Poke 4,874→4,765 (-2.2%)`, `Spk 536→338 (-36.9%)`, `Fold 3,011→1,982 (-34.2%)`, `Crsh 358→383 (+7.0%)`.
      - **Unified `sum@1` across all poses (`endswith("@1")`, `(Conf, Poke, Spk, Fold, Crsh)`):**
        - `H9b`: `worst (1894, 4874, 536, 3011, 358)` | `sum@1 (10137, 21221, 3754, 12194, 1420)`
        - `C2`: `worst (1962, 4677, 335, 1943, 398)` | `sum@1 (9992, 20958, 3019, 7729, 1159)`
        - `C4` (unguarded): `worst (2224, 5374, 148, 1892, 395)` *(full)* | `sum@1 (8909, 21424, 3009, 11082, 1513)`
        - **`C4b` (guarded): `worst (1851, 4765, 338, 1982, 383)` | `sum@1 (9371, 20906, 3011, 7504, 1142)`** — **beats BOTH C2 (`-6.2%/-0.2%/-0.3%/-2.9%/-1.5%`) and H9b (`-7.6%/-1.5%/-19.8%/-38.5%/-19.6%`) across all 5 metrics.** Worst single-pose Fold/Crush bump vs C2: `Queen Marika's Dress [BustierXL@1]` (`dFold=+15, dCrsh=+3, dConf=-10`).
      - **Continuous sweep (`sweep_20261224_194156_275_p27724`, `cfg=72b169`, `601.8s`, `judge=1.4[sweep:0.1:active](4ce920)`):** `2/49` clean across all `t` (`BustierXL:2/49`, `PlusOnBaphomet:2/49`; `WG1.2Only:3/49`, `PlusXLOnly:2/49`). Active-set clear runtime ~`35–45%` of stress time (`Queen Marika 17.4s/53.1s`, `Blades 166.4s/406.5s`, `Nord Plate 133.9s/367.2s`, `Steel 135.2s/365.4s`). **`Imperial Light` `FinalCheck`:** `C2 1,417` → `C4 2,462` → `C4b 2,055`.
      - **Matched sweep compare vs C4 (`sweep_20261224_065340_387_p3788`):** `Grouped: 49 | Better: 2 | Same: 15 | Drift: 0 | Mixed: 32 | Worse: 0` — **`Conf 2,818→2,696 (-4.3%)`, `Poke 5,007→4,914 (-1.9%)`, `Spk 293→274 (-6.5%)`, `Fold 2,740→1,911 (-30.3%)`, `Crsh 403→378 (-6.2%)`**.
      - **Visual review & status (`2026-12-24`, `Fix Clipping` off):** `Marika` & `Tas 2` clean; `Blades B1` & `Imp Light B1-crotch` zero rest corruption (sawtooth distortion sits in overlapping glute/thigh/belly creases); `DX Cassandra` (`Robe`) right-belly float confirmed pre-existing in H9b/C2 (`Plus flt=29` in both H9b/C2 vs `33` in C4b; `Winter flt=74→68`, beating H9b `69` and cutting `conf`/`poke`/`fld` across all 3 presets). **Owner approved `ENABLE_ACTIVE_SET_CLEAR = True`** as the working experimental baseline on `ws5/solver-v2-prototype` (H9b stays on `main`, Judge `1.4` frozen, goldens untouched).
    - **Polish, determinism lock & closed trials (`2026-12-25`):**
      - **`ActiveSetClear.py` zero-behavior-change speedup & logging:** Factored `_prepare_fold_crush_patch(...)` + `_fold_crush_ok_prepared(...)` out of `for alpha in ALPHAS:` with lazy per-pose `f_ref_both` caching and `np.searchsorted` remapping (`_fold_crush_ok` signature unchanged), added `_group_edit_empties_slider(...)` to avoid full-mesh `cur_f` copies, skipped KD-tree / outward-normal refresh on exact-zero-displacement guard poses (`if not np.any(d_pose):`), and added `rounds_run` (`r{rr},rf{rf},rc{rc},{s:.1f}s`) logging in `Converter.py`.
      - **Determinism fix (resolved):** Pre-fix zero-edit runs (`20261225_013534_825_p34104` vs `20261225_020041_757_p28908`, `eng=1.0(d3c9e4)`) drifted (`Same: 41 | Drift: 4 | Better: 3 | Worse: 1`, `Poke 4766→4758`, `Fold 1984→1982`). Root cause: unsorted `set(bw) | set(ww)` keys in `ActiveSetClear.py:256` (`build_guard_schedule`) and dict-order `float32` accumulation in `MorphEngine.py:303` (`stack_weighted_deltas`). Fixed with `sorted(...)` in both places and conditional `ActiveSetClear.py` hashing in `bench/Report.py:137–138`. Post-fix Windows pair (`20261225_022957_445_p28376` vs `20261225_024616_083_p23948`, `fp=f0fcefaa5487`, `eng=1.0(f3bd1f)`, `cfg=383964`, `judge=1.4[fast:active](cfb767)`): **`Grouped: 49 | Better: 0 | Same: 49 | Drift: 0 | Mixed: 0 | Worse: 0 | Missing: 0 | New: 0 | Reg: 0`** — totals `Conf 1848 | Poke 4737 | Spikes 339 | Fold 1979 | Crush 384`.
      - **Closed isolated trials vs `20261225_024616_083_p23948` (all reverted; do not revisit):**
        - `ENABLE_DIR_M_MAG_CAP = True` (`20261225_041802_932_p28260`, `fp=5f393aea070b`, `eng=5ba3b2`, `cfg=f30390`): `Conf 1848→1840`, `Poke 4737→4719`, `Fold 1979→1977`, `Crsh 384→380`, **but `Spk 339→348` (`+9`; `Steel Breastplate Spk 50→58, Conf 29→35`)**. Reverted to `False`.
        - `ENABLE_COARSE_PASS_C_NORMAL_PROJ = True` (`20261225_045949_917_p3516`, `fp=2fd8e9a626e5`, `eng=8b5bd9`, `cfg=ef9614`): `Conf 1848→1841`, **but `Poke 4737→4891` (`+154`; `Steel Plus 170→274, Dev 1384→2151`), `Spk 339→346`, `Fold 1979→1998`, `Crsh 384→387`** (`Better: 2 | Same: 28 | Drift: 6 | Mixed: 11 | Worse: 2 | Reg: 13`). Reverted to `False`.
        - `ACTIVE_SET_CLEAR_MAX_ROUNDS = 4` (`20261225_140248_734_p16408`, `fp=99f5d8d2184f`, `eng=d07a56`, `cfg=e17173` + `sweep_20261225_181803_915_p10520`, `572.5s`): **`Conf 1848→1850`, `Poke 4737→4757`, `Spk 339→341`, `Fold 1979→1988`, `Crsh 384→388`** (`Better: 6 | Same: 18 | Drift: 12 | Mixed: 7 | Worse: 6 | Reg: 13`); sweep dropped to `1/49` clean (vs C4b `2/49`). Reverted to `2`.
      - **Status / stopping point:** Locked on disk at the `20261225_024616_083_p23948` settings (`ENABLE_COARSE_STRETCH_FIX = True`, `ENABLE_STRESS_DIR_M_SMOOTH = True` `4/6/0.45`, `ENABLE_ACTIVE_SET_CLEAR = True`, `ACTIVE_SET_CLEAR_MAX_ROUNDS = 2`, `ENABLE_DIR_M_MAG_CAP = False`, `ENABLE_COARSE_PASS_C_NORMAL_PROJ = False`). `rounds_run`/`rf`/`rc` log additions remain in `ActiveSetClear.py`/`Converter.py` (zero geometry effect). **Final reverted 2-round Windows verification (`20261225_184826_288_p24356`, `fp=f97de7ce9da5`, `eng=1.0(d07a56)`, `cfg=383964`, `judge=1.4[fast:active](2ca09a)`):** exact match vs `20261225_024616_083_p23948` (`Grouped: 49 | Better: 0 | Same: 49 | Drift: 0 | Mixed: 0 | Worse: 0 | Reg: 0`; `Conf 1848 | Poke 4737 | Spk 339 | Fold 1979 | Crsh 384 | MaxEdge 26.1`; temp `clip 44/49 | conf 5252 | Spk 2209`). Matched `fast:active` vs H9b (`20261223_041828_910_p33932`, `H9b -> latest`): `Conf 1894→1848 (-2.4%)`, `Poke 4874→4737 (-2.8%)`, `Spk 536→339 (-36.8%)`, `Fold 3011→1979 (-34.3%)`, `Crsh 358→384 (+7.3%)`, `Better: 9 | Same: 2 | Drift: 2 | Mixed: 36 | Worse: 0`. *(Automatic `Baseline` warning is expected while `.dv_bench/baselines/fast.json` still references legacy Judge `1.2`, `in=c1150c`.)* Remaining top offenders (`Blades T4`, `Steel Breastplate`, `WenchChest`, `Imp Light T1-strap` hold 242/339 spikes; `Blades B1` and `DX Cassandra Robe` lead clipping) sit on the Pareto frontier for current pushout heuristics. Production **H9b** remains on `main`, **Judge `1.4`** frozen, goldens untouched.

### C4c and C4d isolated clearance tests after cleanup (2026-12-25)

- At `cbff628`, 396 tests passed. Local report `.dv_bench/runs/ws5_cached_asc_unit_20261225_200329_242397/screening.json` records all six Dec 23 capture IDs, ASC stats and 27 poses each. Direct two-round ASC calls on the same frozen legacy fields, with archived zaps and an in-memory sparse OSD round trip. No upstream replay, current C4b benchmark parity, native conversion or visual check. T1-strap was absent.
- All 162 archived control snapshots matched exactly with the historical insertion order for Judge inputs. ASC used current sorted summation. Independently rescored Steel with sorted summation at exact Winter, exact Plus and Plus ramp 0.6 and 1.0, confirming the poke deltas below. Fixed and Tier 3 fields stayed byte-identical.
- C4b to C4c across these 162 shape/pose pairs gave confirmed 2,989 → 2,992, poke 3,710 → 3,857, float 6,040 → 6,028, spikes 2,966 → 2,958, folds 9,799 → 9,745, crush 1,019 → 1,030. These are occurrences across poses. Poke rose on 31 pairs and fell on 14. Steel alone rose 3,059 → 3,206 (22/27 poses worse), including exact Winter 49 → 52, exact Plus 154 → 176, Plus ramp 0.6 98 → 125 and 1.0 184 → 205. Cloak-main −2 and T4 +2 canceled out. The 0.10 cap carried a marginal cost on 41/255 Steel and 26/328 T4 Plus bounds before backtracking. This does not establish that relaxing it would help.
- C4d matched C4c byte-for-byte on materialized fields for all six. A separate archived geometry check found 7 centroid-only nearest-face disagreements in 230,391 queries, none crossing −0.05. C4d matched Judge 1.4's nearest faces throughout. Summed ASC times were 7.10 / 10.30 / 13.42 s for b/c/d with concurrent shapes. Both increases exceed 10% in this screen. Native timing remains open.
- Keep C4b. Use [the archived C4b/C4c/C4d reproduction commands](#c4bc4cc4d-reproduction-commands) (originally in `AGENT_HANDOFF.md`) for historical 49-shape comparisons and the separate T1-strap audit.

### Native C4b, C4c, C4d and T1-strap (2026-12-25)

Owner fast:active, 49 matched shapes, eng 659aa8, in 1170d2, Judge 1.4 e1d88c. All 15 conversion logs were free of reported failures. No visual or continuous sweep results in these runs.

| Trial | Run | Confirmed | Pokes | Spikes | Folds | Crush | Approx. runtime |
|---|---|---:|---:|---:|---:|---:|---:|
| C4b | 20261225_212112_236_p34872 | 1848 | 4737 | 339 | 1979 | 384 | 17m51s |
| C4c | 20261225_213904_676_p11620 | 1755 | 4675 | 334 | 1895 | 393 | 20m01s |
| C4d | 20261225_215907_546_p28436 | 1753 | 4690 | 334 | 1889 | 393 | 25m11s |

- C4b matched all 49 locked mesh and delta hashes. C4c and C4d each had 8 better, 13 same, 7 drift, 20 mixed and 1 worse (Blades S1R) against C4b, with 21 regressions each. C4d vs C4c had 3 better, 40 same, 6 drift and zero regressions, with 20 changed output hash pairs and ~26% more runtime.
- C4b → C4c → C4d Plus confirmed 1729 → 1620 → 1618, poke 6002 → 5957 → 5954, float 3227 → 3217 → 3216, smear 6060 → 6414 → 6416. Winter confirmed 982 → 1030 → 1030, poke 3100 → 3181 → 3193. Blades B1 contributed +43 Winter confirmed and −45 Plus confirmed. Imperial Light B1-crotch added 49 Plus and 35 Winter pokes in C4c. The cap had marginal cost on 12,499/115,615 C4c rows across all 227 logged entries before backtracking. No causal attribution from these counters.
- Audit ws5_bone_bind_20261225_222420 identified 8/91 below 0.60 overlap (14, 15, 22, 23, 62, 63, 70, 72). All eight are breast-dominant garment vertices on spine-dominant body triangles. The old rule tests the opposite direction. Direct rest audit only. Plus pokes held at 1166 on all three trials.
- Retain C4b. First isolate the strap response to Canary #3 smoothing on the current control and localize the poke witnesses relative to the eight vertices. Keep protected fields and per-shape fallback. No global cap relaxation, rebinding or adoption from this screen.

#### C4b/C4c/C4d reproduction commands

Archived verbatim from `AGENT_HANDOFF.md` (`HEAD`). Reproduction only — no repeat needed.

```powershell
function Invoke-AscTrial([string]$Trial, [string]$Against) {
    $prior = $env:DV_ASC_TRIAL
    try {
        $env:DV_ASC_TRIAL = $Trial
        py -3 -X utf8 bench\Bench.py run --mode fast --zaps active --keep-converted | Select-String 'Bench run |Batch [0-9]|Saved run to|fallback|Kept converted|WARNING|ERROR' | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "Failed $Trial" }
        $run = Get-Content .dv_bench\runs\latest.json -Raw -Encoding utf8 | ConvertFrom-Json
        $id = $run.extra.run_id
        $out = ".dv_bench\runs\$id\compare_$Trial.json"
        py -3 -X utf8 bench\Bench.py compare $Against $id --json $out | Select-String '^Grouped:|^Totals:|WARNING' | Out-Host
        if (-not (Test-Path -LiteralPath $out)) { throw "Missing comparison for $Trial" }
        $comparison = Get-Content -LiteralPath $out -Raw -Encoding utf8 | ConvertFrom-Json
        if ($comparison.matched -ne 49 -or $comparison.non_comparable -or ($Trial -eq 'C4b' -and $comparison.same -ne 49)) { throw "Inspect $out" }
        if ($Trial -eq 'C4b') {
            $locked = Get-Content ".dv_bench\runs\$Against\scorecard.json" -Raw -Encoding utf8 | ConvertFrom-Json
            if (Compare-Object $locked.records $run.records -Property key,mesh_hash,delta_hash -CaseSensitive) { throw "C4b output changed. Inspect $out" }
        }
        return $id
    } finally { $env:DV_ASC_TRIAL = $prior }
}
& {
    $b = Invoke-AscTrial C4b 20261225_184826_288_p24356
    $c = Invoke-AscTrial C4c $b
    $d = Invoke-AscTrial C4d $c
    py -3 -X utf8 tools\ws5_bone_binding_diag.py --osp 'D:\Modlists\JOJ\mods\TEWOBA Replacer (3BA)\CalienteTools\BodySlide\SliderSets\Bikini Rep-Imp Light(3BA).osp' --shape T1-strap
}
```

C4c uses pose tags for eligibility while keeping protected deltas fixed. Compare per-pose Plus confirmed, poke, float and grow in `scorecard.json`. `limiting` counts active outward bounds with a nonzero objective cost before backtracking, not rejected edits. C4d adds vertex-incident triangles to the same solve. The strap check reports named-bone overlap before any proposed rebinding.

### Imperial Light T1-strap (2026-12-25)

- Owner run `ws5_strap_20261225_225634_746_p34984` via `py -3 -X utf8 tools\ws5_strap_check.py`. Current ASC included. C4b reproduced `20261225_212112_236_p34872` strap mesh, delta and per-pose scores exactly. Seven scored neighbors unchanged. All 27 guards completed, no fallback logged. No visual review.
- 4/6/0.45 → 3/3/0.35 for this strap only. Calibrated Plus poke 1166 → 9 (1158 resolved, one new), full Plus 1198 → 90. All 11 Plus ramp steps improved. Zero witness triangles touched the eight low-affinity vertices at either Plus endpoint in either arm. Control faces (12,20,21), (11,12,13), (57,60,61) accounted for 381 + 378 + 356 of 1166 calibrated hits. Defer Follow rebinding. Indirect influence remains possible.
- Winter calibrated float 29 → 25, grow 2.820 → 3.215, folds 6 → 17. Full Winter float 37 → 27, grow 3.461 → 3.847, folds 16 → 24. Grow worsened at all 11 Winter ramp steps. Folds rose on 26/27 guards, spikes on 19/27. Among 39 changed fields were BVoreL, BVoreR and SSBBW WGBelly. BVore poke 578 → 916. Fast Compare v2 mixed, regression. Reject adoption, keep C4b.

### P0 Stage 5 parity and attribution (2026-12-26)

- Owner run `py -3 -B -X utf8 tools\ws5_p0.py`, `ws5_p0_20261226_003657_384_p34520`, after correcting rest-space overhang attribution. C4b `20261225_212112_236_p34872` reproduced on 5 shapes, 520 target OSD entries and 135 guard score comparisons against retained output. No fallbacks. S2 has 6 existing BVore confirmed occurrences and zero on other guards. No visual review.
- B1 C4b → C4c Winter 55 added (47 clear, 8 suspect), 12 resolved. Plus 5 added, 50 resolved. Only 3 Winter additions share IDs with Plus resolutions. All 55 were already below −0.05 in the cached pre-ASC solver stack. Cached C4b/C4c relative position changes matched archived transition coordinates within 0.000008 per component. Absolute positions differed by up to 0.278 units.
- Read-only follow-up on retained OSDs using Bench._read_osp_shape_deltas. Disk fields absent from the pre-ASC dictionary numbered 10/21/14/38/11 on B1/Steel/B1-crotch/Queen/S2. Maximum Winter contributions 0.754/1.727/0.658/1.978/0.395. B1 Winter additions have nonzero missing contributions from VanillaSSEHi and VanillaSSELo. Full disk stack reproduced C4b coordinates for these IDs. Combining missing fields with pre-ASC fields gave 49/55 below −0.05 and all 55 below −0.001 on the solver reference, before Judge exclusions. This is diagnostic, not candidate performance.
- Strap C4b calibrated Plus three faces had all corners outside (+0.621 to +3.124), centroids −1.49 to −1.69 and area ratios 26–88× rest. Calibrated Winter centroids +4.85 to +5.14. Treat as a face-level problem. Proposed next isolated comparison is fixed-context-only Stage 5 with unchanged C4b eligibility and protected fields, then assess remaining loss of C4b repairs separately.

### P1a Stage 5 fixed context (2026-12-26)

Cached screen `ws5_cached_p1a_20261226_013700_361699` from `ws5_p0_20261226_003657_384_p34520`. Reproduce from the project root with `py -3 -B -X utf8 tools\ws5_p1a.py`. All five C4b controls reproduced Judge 1.4 scores for 135 guards and 25 fast poses, including Queen's active body zap (2,202 reference faces removed for scoring). Disk-only fields joined the garment position stack exclusively. Unchanged eligibility, C4b schedule, thresholds and two rounds. Sparse float32 OSD simulation, no native conversion or visual check. Verified 94 disk-only entries outside eligibility and writes, 121 protected entries byte-identical. Summed concurrent worker ASC times 60.7 → 65.7 s, +8.2%, indicative only.

| Shape | Fast Compare v2 | Confirmed Δ | Poke Δ | Fold Δ | Smear Δ |
|---|---|---:|---:|---:|---:|
| Blades B1 | Worse | +301 | +71 | −93 | +38 |
| Steel Breastplate | Mixed | −1 | −51 | −11 | +13 |
| Imperial Light B1-crotch | Mixed | +39 | +801 | −87 | −26 |
| Queen Marika Dress | Better | −14 | −3 | +121 | +215 |
| Nordic S2 | Same | 0 | 0 | 0 | 0 |

Occurrence deltas over 27 guards per shape. Reject global P1a. Winter calibrated B1-crotch poke 154 → 270. Separate cached B1 attribution in `blades_transitions.json` found 59 Winter additions (43 clear and 16 suspect), 19 resolutions, 44 additions in the signed-distance band [−0.05, −0.001), 9 additions shared with C4c. A Judge-aware acceptance experiment should compare against C4b and measure the repairs retained, including reversals of existing clips. Avoid changing rest locks or upstream calibration.

### P1b pre-ASC acceptance (2026-12-26)

Standalone cached screen `ws5_cached_p1b_20261226_015628_134082` on the five P0 captures. Reproduce in PowerShell with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_p1b.py`. All 135 guard and 25 fast control scores matched. No native or visual validation. No P1a fields at runtime. The in-memory shadow replaced the two signed-distance vertex vetoes with a Judge 1.4 query at 0.001 against pre-ASC only, including rest and overhang masks, retaining 0.02 deepening tolerance. LP targets, compact schedule, eligibility and other safety checks stayed fixed. C4b output was used only for offline parity, sparse OSD reconstruction and comparison.

| Shape | Fast | Solved C4b → P1b | Changed sliders C4b → P1b | Repairs lost / C4b | Confirmed Δ | Poke Δ |
|---|---|---:|---:|---:|---:|---:|
| Blades B1 | Worse | 531 → 555 | 19 → 20 | 120 / 1647 | −41 | +38 |
| Steel Breastplate | Drift | 54 → 55 | 18 → 18 | 0 / 14 | +2 | +5 |
| Imperial Light B1-crotch | Better | 420 → 424 | 15 → 19 | 88 / 498 | +18 | −70 |
| Queen Marika Dress | Mixed (regression) | 384 → 380 | 19 → 19 | 11 / 94 | +5 | +22 |
| Nordic S2 | Same | 0 → 0 | 0 → 0 | 0 / 0 | 0 | 0 |

Of 2,010 proposed groups across rounds, 1,414 accepted and 596 exhausted all steps. First veto per rejected alpha across 6,750 attempts included 545 clear → confirmed, 1,000 suspect → confirmed, 8 overhang → confirmed, 80 deepened, 811 edge, 2,282 fold, 571 crush and 39 insufficient gain. Summed solver time rose from 61.2 to 94.4 s including instrumentation. Per-shape JSON contains guard counts by pose and offline repair IDs.

Across 135 pose-shape rows, pre-ASC 14,697 confirmed occurrences, C4b 13,225, P1b 13,209. Lost 219 repairs, made 105 extra, added 133 new clips and prevented 263 C4b additions. Pokes −5, float +2, spikes +3, folds −76, crush +15, smear +31, penetrating triangles +23 vs C4b. Exact B1 Winter net zero hid 9 lost repairs, 4 extra, 6 new and 11 prevented. Exact Plus +2 confirmed, +9 pokes and +1 float. B1 BustierXL@0.6 +19 confirmed. Queen Winter +5 pokes and +6 folds.

Reject standalone P1b and skip combination. Useful edits survived, but local acceptance on partial fields and compact poses failed to protect the serialized panel. Recommend testing a joint QP on B1 first, with full fixed geometry, pre-ASC safety and independent offline C4b scoring before expanding.

### Blades B1 joint QP (2026-12-26)

Cached `ws5_qp_b1_20261226_020734_283731` from P0 B1. Reproduce from project root in PowerShell with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_b1.py`. No native conversion, visual validation or production changes. C4b reproduced all 27 guards and five fast scores. B1 only, identity transform. Both real Bench sweeps at 0.1 increments plus five additional guards. Frozen Judge 1.4 at 0.001. Complete sparse input with ten disk-only fields read-only. C4b used offline for control and reconstruction. The optimizer receives the reconstructed pre-ASC state and no C4b targets.

Two passes of bounded least squares over up to eight neighboring coupled groups. Five independent pose directions over 64 nonzero editable fields, downweight authored slider contributions by 0.25 before the minimum-norm lift. Fit confirmed normal offsets with displacement and adjacent-motion penalties. Step bounds ±0.35 in pose coordinates, cumulative per-component slider cap 0.15. Acceptance checks sparse float32 poses against pre-ASC and running labels. Existing confirmed depth may increase by at most 1e-6. Edge, fold and crush checks remain local. Peak process working set 545,517,568 bytes. Solver 18.03 s vs 14.93 s C4b in this run.

| 27-guard metric | Pre-ASC | C4b | QP |
|---|---:|---:|---:|
| Confirmed | 8978 | 7849 | 8860 |
| Suspect | 4501 | 4126 | 4519 |
| Penetrating triangles | 22786 | 21076 | 22621 |
| Body poke | 4007 | 4010 | 4005 |
| Fold | 3987 | 3880 | 3984 |
| Crush | 405 | 392 | 402 |
| Smear | 8712 | 8669 | 8718 |
| Float | 782 | 762 | 781 |
| Mean grow | 0.80599 | 0.80152 | 0.80619 |
| Spikes | 195 | 191 | 196 |

Fast **Worse**. Retained 43/1,647 C4b repairs, lost 1,604, made 75 extra and avoided 518 C4b additions. No new confirmed vertex occurrences vs pre-ASC. Confirmed totals pre / C4b / QP at BustierXL@0.6 were 358 / 186 / 354, exact Winter 395 / 220 / 391 and exact Plus 300 / 300 / 300. Plus poke 167 / 154 / 168 and fold 221 / 208 / 223 illustrate the limits of vertex safety.

Accepted 129/319 patches including 74/240 multi-group patches. First rejections across 1,129 step attempts included 283 slider bounds, 229 suspect → confirmed, 179 fold, 174 edge, 79 crush, 28 pre deepening and 25 clear → confirmed. Running checks caught two deepenings and one cleared vertex reverting after passing pre checks. No inference about how often P1b reverted. See `repairs.json` for vertex IDs and `pre.json`, `c4b.json`, `qp.json` for full scores.

Reject this formulation and keep the panel closed. The box QP optimizes clearance and smoothness, then line search can only scale the whole patch. Proposed next B1-only test would incorporate linearized safety inequalities in the optimization so individual motions can adapt before both exact checks. No evidence yet that the change would recover enough repairs.

### Blades B1 constrained QP (2026-12-26)

Single cached B1 experiment `ws5_qp_safe_b1_20261226_021641_891670`. Reproduce in PowerShell with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py`. Same objective, pose basis, patch construction, two rounds and sparse exact gates as the first QP. Added cumulative slider bounds, signed-distance and edge inequalities, and finite-difference local area, crush and fold constraints inside the solve. Suspect and overhang classifications still need exact queries. The QP limits inward motion at these vertices. Both pre-ASC and running-state checks retained. The first and second experiments had identical pre-ASC and C4b scores on all 27 guards. Fast C4b control verified too. No native or visual test.

| 27-guard metric | Pre-ASC | C4b | First QP | Constrained QP |
|---|---:|---:|---:|---:|
| Retained C4b repairs | 0 | 1647 | 43 | 54 |
| Confirmed | 8978 | 7849 | 8860 | 8770 |
| Suspect | 4501 | 4126 | 4519 | 4537 |
| Penetrating triangles | 22786 | 21076 | 22621 | 22486 |
| Body poke | 4007 | 4010 | 4005 | 4018 |
| Fold | 3987 | 3880 | 3984 | 3934 |
| Crush | 405 | 392 | 402 | 394 |
| Smear | 8712 | 8669 | 8718 | 8786 |
| Float | 782 | 762 | 781 | 779 |
| Mean grow | 0.80599 | 0.80152 | 0.80619 | 0.80649 |

Fast **Worse**. Across pose-vertex occurrences, 54 retained (3.28%), 1,593 lost, 154 extra repairs, zero additions vs pre-ASC, 518 C4b additions avoided. Relative to the first QP, 17 C4b repairs recovered and six reversed. At BustierXL@0.5 only 2/213 retained (+192 confirmed vs C4b), at 0.6 only 6/178 (+164), exact Winter 5/187 (+169), exact Plus 0/7 (−4 confirmed, +11 pokes). See `comparison.csv` in the archived run and vertex IDs in `repairs.json`.

177/317 patches accepted, including 108/240 joint patches. Zero solver failures. Slider bound vetoes 283 → 30 and crush 79 → 9. Pre-ASC suspect → confirmed vetoes 229 → 454. The running gate caught four deepenings and three suspect → confirmed transitions. Counts are first vetoes per attempt, with different attempts and ordering across trials. Peak working set 543,080,448 bytes. Solve 25.15 s vs C4b 12.07 s. Reject and close this B1 formulation. More accepted steps produced few additional C4b repairs. No expansion.

### Blades B1 L1 mode bound (2026-12-26)

Cached `ws5_qp_safe_b1_20261226_030800_901756`. Reproduce with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py`. Only the two ±0.35 rotated mode bound lines were removed from L0. Verified source hashes and identical pre/C4b scores across 27 guards. See `L1_summary.json` and `L1_per_pose.csv`. Cached numerical results only.

Retained 78/1,647 vs 54 at L0 (26 regained, two reversed), 163 extra repairs, zero new confirmed vs pre. Confirmed 8,737, poke 4,034, folds 3,914, crush 389, smear 8,784, float 779, mean grow 0.806395, spikes 194. Fast Mixed with regression flag. Solver failures 0, 23.14 s, peak 542,892,032 bytes.

183/317 patches accepted, 111 multi-group. Of 970 attempted steps, 787 first vetoes comprised suspect → confirmed 441 pre + 4 running, clear → confirmed 9 pre, deepened 50 pre + 1 running, fold 158, edge 87, bound 30, crush 7. Remaining reasons zero. Below the 150 gate. The offline C4b-direction sensitivity overpredicted the free optimizer's repair gain. Target suspect transitions next while preserving both exact checks. L2 and panel expansion pending.

### Blades B1 L2 group isolation (2026-12-26)

Cached `ws5_qp_l2_b1_20261226_031655_031945`. Reproduce with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l2`. L1 plus removal of the coupled groups with suspect → confirmed transitions at the first failing pose for each attempt. Frozen QP delta, fresh mask per alpha, all original vertices and incident geometry included in every recheck. No native or visual test.

Retained 234/1,647 vs L1 78 (166 regained, 10 reversed), 314 extra, zero new confirmed vs pre. Exact serialized poses and control scores verified. 27-guard confirmed 8,430, poke 4,007, folds 3,918, crush 377, smear 8,824, float 776, mean grow 0.806351, spikes 194. Fast Mixed with regression flag. Solver failures 0. Solve 31.43 s including counterfactual checks, peak 545,218,560 bytes.

257/317 patches accepted. Of 166 encountering a suspect veto, 113 accepted a reduced mask (61 failed all smaller unmasked steps at the same running state, 52 also had a smaller full step), 26 later accepted unmasked and 27 failed. 769 full attempts, 433 reduced retries. Initial suspect first witnesses in the failing pose were 243 cross-group and 40 same-group. All 283 lost any_pos_near without decreasing signed distance. Of 227 retry suspect vetoes, 226 also flipped without worsening. See `L2_summary.json`, `L2_per_pose.csv` and `suspects.json` for veto counts and witnesses. Isolation helped substantially but did not close the C4b gap.

### Blades B1 L3 distance ties (2026-12-26)

Read-only L2 replay `ws5_b1_witness_20261226_041610_678202` matched all 510 archived events. Among the 509 non-worsening first witnesses, 499 lost the distance tie (15 also lost other candidates), 8 lost all qualifying candidates and 2 lost the positive sign. All 450 cross-group cases had a target elsewhere. Measured from the veto reference to the proposed position, median / P95 motion 0.12545 / 0.34320, signed-distance increase 0.11899 / 0.33940, old nearest interpolated normal component 0.12037 / 0.34020 and tangential magnitude 0.01105 / 0.08103. All projected outward, 38 predominantly tangential.

Cached `ws5_qp_l3_b1_20261226_041819_900207`. Reproduce with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l3`. L2 plus a linearized lower bound on tie_lim minus distance to the nearest currently qualifying positive triangle per running suspect. No new clearance targets or sign constraints. Both L2 and L3 strip all failing suspect groups in the first failing pose only, then recheck the entire footprint. L2 remains selectable with --l2.

L3 retained 432/1,647 (215 regained, 17 reversed vs L2), 498 extra repairs, zero new confirmed vs pre. Exact serialized parity and identical pre/C4b scores. Across 27 guards confirmed 8,048, poke 3,990, folds 3,880, crush 369, smear 8,822, float 770, mean grow 0.805591, spikes 191. Confirmed improved on 25 poses and tied on two vs L2. Fast Mixed with regression flag vs C4b. Worst confirmed gap +149 at BustierXL@0.5, exact Winter +131. Suspect vetoes fell from 283 to 96 initial and 227 to 68 retry. Total retries 433 → 151. 257/317 patches accepted, solver failures zero, 23.54 s and peak working set 543,076,352 bytes. Cached numerical screen only. See `L3_summary.json` and `L3_per_pose.csv`.

### Blades B1 L4 slider cap (2026-12-26)

Cached B1 only, `ws5_qp_l4_b1_20261226_055418_949242`. Reproduce with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l4`. Both QP and post-float32 cumulative slider limits use ±0.50. L3 remains selectable at ±0.15. Largest accepted component 0.376428. Same lift, distance ties, masking, 1e-6 tolerance and objective. No smear treatment. Verified serialized pose parity and identical pre/C4b panel scores. No native or visual test.

Fast Mixed regression vs C4b. Retained 438/1,647 (+21 regained, 15 reversed vs L3) and 525 extra, 963 total repairs, zero new confirmed vs pre. Across 27 guards confirmed 8,015, poke 3,954, folds 3,875, crush 380, smear 8,808, float 772, mean grow 0.805654, spikes 191. Vs L3, 33 fewer confirmed and 36 fewer pokes, 11 more crush and two more float. Plus exact +5 confirmed and +2 smear vs L3. Worst confirmed gap vs C4b +147 at BustierXL@0.5.

258/317 accepted. Initial vetoes vs L3 for bound 34 → 0, edge 83 → 114, fold 173 → 172, pre-deepened 86 → 89. Retry suspect transitions 68 → 76. Zero solver failures, 25.29 s, peak working set 542,937,088 bytes. See `L4_summary.json` for full histograms and `L4_per_pose.csv` for both comparisons. Keep L3 as checkpoint pending L5 decision.

### Blades B1 L5 crease floor (2026-12-26)

Cached `ws5_qp_l5_b1_20261226_064026_132281`. The observer loads the hash-verified L3 driver at c82881f with isolation, distance ties and ±0.15. Only `l5_constraints` opts into restoring the smooth-pair floor for negative pair dots with a flipped neighbor. Existing keep_pair, keep_flip and exact checks unchanged. No changes to the L4 runner assertion. Reproduce locally from the project root into a fresh run folder using the archived observer.

```powershell
$run = New-Item -ItemType Directory -Path (Join-Path '.dv_bench/runs' ('ws5_qp_l5_b1_' + (Get-Date -Format yyyyMMdd_HHmmss_ffffff)))
Copy-Item -LiteralPath '.dv_bench/runs/ws5_qp_l5_b1_20261226_064026_132281/observe.py' -Destination $run.FullName
$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"
py -3 -B -X utf8 (Join-Path $run.FullName 'observe.py')
```

1,380 restored rows across 113 patches. Missing-row first fold failures 119 → 0. Six first fold failures still involved that geometry with the row enforced. Initial folds 173 → 78, pre-deepened 86 → 86, suspect transitions 96 → 106, edge 83 → 80. Accepted 284/318. See mechanism.json, L5_summary.json and L5_per_pose.csv.

Fast Mixed regression. Retained 467/1,647 (+38 regained, 3 reversed vs L3), 570 extra, 1,037 total, zero new confirmed vs pre. Across 27 guards confirmed 7,941, body poke 3,930, fold 3,810, crush 351, smear 8,780, float 764, mean grow 0.806118, spikes 190. Confirmed +92 vs C4b, with +402 across BustierXL@0.5, @0.6 and exact Winter. Serialized pose parity and identical pre/C4b control scores verified. Solver failures zero, 25.02 s including observer, peak working set 546,123,776 bytes. No native or visual validation.

### Blades B1 L5 lost repairs (2026-12-26)

Reproduce with the P0 cache using `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l5`. Run `ws5_qp_l5_b1_20261226_070259_970740` matched archived pre, C4b, QP, repairs and suspects JSON byte for byte. Fast scores and solver counts also matched. L5 passes its 0.15 cap in the float32 field dtype. The shared assertion and raw commit path remain unchanged.

Read-only `ws5_b1_l5_audit_20261226_070130_689295` contains summary.json, lost_repairs.csv, rounds.json and attempts.json. Three poses lost 458 C4b repairs across 262 vertices in 201 groups, offset by 21 extras and 35 prevented additions. Lock and freeze masks matched. All 458 entered both rounds. 280 moved less than C4b and remained confirmed. 178 received no change. Only 96 had any attempted clearing step. Overlapping first vetoes blocked 72 through suspect transitions, 20 through deepening, 11 through edge and 8 through fold. All 92 suspect attempts blocking a clearing step lost distance ties. Six of 112 deepening vetoes fell below 2e-5 and none that small involved the focus losses.

Across 201 sampled scales, 291 losses had a C4b-direction step introducing zero confirmed occurrences on all 27 guards. 167 had none sampled. Projecting slider loads into the weighted lift and applying the depth veto gave 148 at ±0.15 and 270 at ±0.50. This proxy excludes edge/fold/crush checks and uses original sparse C4b poses before projected-field reserialization. It cannot establish general feasibility. Proposed L6 tests only ±0.50 on L5, retaining 1e-6 and watching crush 351, stretch edges 4,214 and smear 8,780. No solver behavior trial, native conversion or expansion.

### Blades B1 L6 slider cap (2026-12-26)

Cached `ws5_qp_l6_b1_20261226_073232_150110` vs L5 `ws5_qp_l5_b1_20261226_064026_132281`. Reproduce from the project root with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l6`. L6 uses L5's crease floor and all existing checks with ±0.50 at both the QP and float32 box checks. Two rounds, target 0.25 and 1e-6 unchanged.

Mixed regression vs C4b. 466/1,647 retained (23 regained, 24 reversed vs L5), 593 extra, 1,059 total, zero new clips vs pre and no solver failures. Max component 0.463081. 36.33 s, peak 548,130,816 bytes. Timing is indicative. Pre and C4b scores matched, serialized pose parity verified. Confirmed 7,919, poke 3,894, fold 3,792, crush 360, stretch edges 4,214, smear 8,766, float 766, mean grow 0.806235, spikes 190. Initial bound vetoes 33 → 0, edge 80 → 112. Focus deficit +404 vs +402 at L5.

Same-setting read-only observer matched counts, suspect log and serialized poses. Six of the 458 original losses recovered, seven other C4b repairs lost on these poses. Of 452 still lost, 358 had no full-alpha clearing proposal. Of those 358, 306 encountered the target cap and 268 a tight tie row, with 229 overlapping. No tight slider box on those groups. These observations do not isolate causality. Keep L5 as checkpoint. Proposed L7 varies only the per-pass target on L5. See L6_summary.json, L6_per_pose.csv, original_458.csv and focus_rounds.json. No native or visual validation.

### Blades B1 L7 target cap (2026-12-26)

Cached `ws5_qp_l7_b1_20261226_075936_694728`. Reproduce from project root with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l7`. Only the per-pass target changed from 0.25 to 0.50 on L5. Two rounds and float32 ±0.15 unchanged. Pre and C4b scores matched L5. Serialized pose parity passed. Observer reproduced counts and suspect events.

Fast mixed with regression. Retained 480/1,647 (91 regained, 78 reversed vs L5), 660 extra, 1,140 total. Zero newly confirmed vs pre, zero solver failures. 42.66 s solver, 546,476,032 bytes peak. Confirmed 7,838, poke 3,945, fold 3,692, crush 350, stretch edges 4,195, smear 8,816, float 754, mean grow 0.804720, spikes 190. Focus deficit +392 vs L5 +402. Exact Plus −33 confirmed vs C4b.

Of 458 L5 focus losses, recovered 28 while losing 24 other C4b repairs. Capped twice 252 → 69, no clearing full step 362 → 294, tight slider box 210 → 350, tight distance tie 346 → 380. Both tight for 176 of the 294. Initial bound vetoes 33 → 57. Keep L5. Recommend widening only the L7 slider box next to complete the comparison with L5 and L6. Binding counts overlap and do not establish causality. See L7_summary.json, L7_per_pose.csv, original_458.csv and focus_rounds.json. No native or visual validation.

### Blades B1 L8 cap interaction (2026-12-26)

Cached `ws5_qp_l8_b1_20261226_081325_832343`. Reproduce with `$env:OPENBLAS_NUM_THREADS="1"; $env:OMP_NUM_THREADS="1"; py -3 -B -X utf8 tools\ws5_qp_safe_b1.py --l8`. Only L7's cumulative slider cap changed to ±0.50. Verified pre and C4b scores across L5–L8, serialized pose parity and observer replay. Fast mixed with regression. Retained 486/1,647, 691 extra, 1,177 total, zero new clips vs pre and zero solver failures. Max change 0.50, 26.38 s solver, peak 546,189,312 bytes.

L5/L6/L7/L8 confirmed 7,941/7,919/7,838/7,801 and focus deficits +402/+404/+392/+387. L8 poke 3,862, fold 3,723, crush 358, stretched edges 4,205, smear 8,776, float 762, mean grow 0.804699 and spikes 191. Initial bound vetoes 57 → 0 and edge 79 → 135 vs L7. Of 458 original losses, 32 recovered, 23 other repairs lost. No clearing full step 294 → 302, median −0.284 → −0.282u. On the same 294, tight box 211 → 28, edge 11 → 10, crush 5 → 2, ties 245 → 245.

Close cap tuning. Of 302 without a clearing full step, 251 had a cross-pose tight tie. BustierXL@0.80 touched 88, including 69 with no other tight tie source. BustierXL@0.70 and Winter exact touched the same 54 occurrences, including 44 of 50 with DevourmentBelly. Investigate the 0.80 interaction first. Binding counts do not establish causality. Keep L5. See L8_summary.json, L8_per_pose.csv, original_458.csv and focus_rounds.json. Cached only, no native or visual validation.

### Cached QP generalization (2026-12-26)

Read-only `ws5_b1_tie80_20261226_082419_077113` found nine newly non-confirmed proposals among 88 affected occurrences and zero passing the full dual checks. Close B1 tuning and skip L9. L5 stays frozen, L7/L8 remain comparisons.

Panel `ws5_panel_summary_20261226_173652` contains summary.json, screen.csv, per_pose.csv, totals.csv, fast.json and first_veto.csv with run IDs in screen.csv. Reproduce the four additional cached P0 shapes from the repository root with:

```powershell
$env:OPENBLAS_NUM_THREADS="1"
$env:OMP_NUM_THREADS="1"
foreach ($shape in 'steel','crotch','queen','nordic') {
    foreach ($level in 'L5','L7','L8') {
        py -3 -B -X utf8 tools\ws5_qp_panel.py $shape $level
        if ($LASTEXITCODE -ne 0) { throw "$shape $level failed" }
    }
}
```

Used separate processes with up to six concurrent workers. Timing is indicative. B1 uses archived --l5 reproduction, L7 and L8. All new captures had identity transforms. Frozen rank selection gave 6 on Steel, Queen and Nordic, 5 on crotch and B1. 12/12 sparse start checks and 324/324 serialized poses matched. Protected fields unchanged, zero new confirmed vs pre, zero solver failures. Queen peak 593.07 MB per process. Nordic zero patches, zero writes, same scores. All active Fast verdicts mixed with regression.

Outside B1, L5/L7/L8 deltas vs C4b were −548/−599/−619 confirmed, +197/+213/+184 poke, −69/−136/−108 fold, −186/−197/−190 crush, +12/+6/+14 stretched edges and +5/+6/+10 spikes. Queen accounted for 49 of L7's 51 additional repairs over L5. L8 shifted initial bound vetoes 134 → 3 and edge 154 → 276 vs L7. No global promotion. B1-crotch L7 had 4,101 pokes vs 4,161 pre and 4,010 C4b. Queen L7 had 9,602 vs 9,669 pre and 9,502 C4b. Investigate body-poke witnesses across BustierXL before further changes. Smear remains separate. Cached only, no native or visual validation.

### Path B · L7 opt-in Stage 5 prepared

Owner approved the 49-shape evaluation. [Command and review checklist](WS5_OWNER_REVIEW.md#path-b-owner-run). Cached run `ws5_path_b_test_20261226_210523_695146` reproduced L7 across five P0 captures with matching pre-ASC fields, poses, veto counts and independently queried confirmed masks across 135 shape-pose pairs. Zero solver failures and zero new confirmed clips. Transform coverage is synthetic. Native gates and visual review remain pending. H9b, C4b, L5, L8 and Judge 1.4 remain frozen.

### Path B · 49-shape native L7 run (2026-12-27)

Run trail (Windows, `DV_ASC_TRIAL=C4b`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`):
- `ws5_path_b_20261226_213135_459_p15392`: stopped in `check_control("H9b")` on `WenchSkirtTrans` `per_pose` parity (`49/49` `mesh_hash`/`zap_state`/`pose_key` exact; `7` `delta_hash` diffs and `13/245` `per_pose` diffs vs `20261223_041828_910_p33932`, `judge=fe7505` vs `e1d88c` and pre-determinism-fix `cdf504a`). Commit `13353d8` bumped `1.3 → 1.4` and added `outer_cloth_verts`. Patched `tools/ws5_path_b.py` to record `h9b_archive_drift` while keeping `C4b` strictly exact vs `20261225_212112_236_p34872`.
- `ws5_path_b_20261226_233556_387_p32332` (`5,234.6s`, `1,534.3 MB` combined `peak_wset`): completed fresh `H9b` + `C4b` controls; `14/49` verified (`solver_failed=0`, `new_confirmed_vs_pre=0`); `34` fallbacks from sticky cross-variant `peak_wset` tripping `ws5_qp_b1.py:33`, plus `1` `Sparse start mismatch` on `Blades / T4` (empty-write editable slider retaining `authored`, matching `Converter.py:1302`). Patched `tools/ws5_qp_panel.py` (exclude empty-write `authored`-retained editable sliders from `names`, record `retained_authored`), `tools/ws5_path_b.py` (`--worker-l7` isolation, `control_rechecks.json`, `--reuse-controls`, allow `retained_authored` in `verify_blocks`).
- `ws5_path_b_20261227_014421_417_p36320`: `Blades / T4` fixed (`verified 14 → 15`); remaining `34` fallbacks confirmed `Counter({"ValueError('RSS budget exceeded')": 34})` as isolated `L7` worker peaked at `1,521.9 MB` (`H9b` `1,260.2 MB`). Patched `run_l7_worker` to swap `stage.qp.peak` with reporting-only `peak()` (`1.5 GB` soft cap; `ws5_qp_b1.py` untouched). `tests.test_ws5_path_b` `7/7` OK (`0.113s`).
- **`ws5_path_b_20261227_031906_598_p26420`** (`2,046.2s`, reused verified `H9b`/`C4b` controls from `20261226_233556_387_p32332`): **`47/49` verified**, **`solver_failed=0`**, **`new_confirmed_vs_pre=0`**, `l7_peak_bytes=1,640,988,672` (`1,641.0 MB` soft cap, `rss_soft_ok=False`), `upstream_larger=45/47`. Non-identity transformed `Nord Plate / T11` (`transformed=True`) and retained-authored `Blades / T4` (`['Belly', 'BigBelly', 'RibsMore_v2']`) both verified. Only `2` fallbacks: `Imp Light / Cloak-upper` and `Imp Med / Cloak-upper`, both `ValueError('Empty block')` at `tools/ws5_qp_panel.py:149`.

Aggregate deltas (`L7 − control`, all 49 shapes with the 2 fallbacks on C4b):

| Comparison | Confirmed | Body poke | Fold | Crush | Stretch | Smear | Spikes | Float | Reg |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fast (5 poses) vs C4b | −232 | −48 | −14 | −81 | +17 | −754 | +8 | +49 | 23 |
| Fast (5 poses) vs H9b | −1,009 | −380 | −4,722 | −357 | −648 | −1,022 | −736 | +3,213 | 29 |
| 22-step Sweep vs C4b | −2,879 | −1,269 | −1,178 | −690 | −265 | −3,163 | −4 | +83 | 32 |
| 22-step Sweep vs H9b | −5,031 | −284 | −22,396 | −1,341 | −4,490 | −6,751 | −2,887 | +12,550 | 42 |

Key WinterOnBustier@1 checks (`H9b / C4b / L7`): `Breastplate (Bouncy)` `conf 28/24/24, poke 151/66/63, fold 142/58/59, spk 148/91/89, float 141/178/178, max 5.6417/3.2592/3.8092`; `QueenMarika_Dress` `conf 44/39/41, poke 318/301/327, fold 49/17/21, spk 42/17/20, float 113/115/116`; `B1-crotch` `conf 70/79/76, poke 340/154/174, fold 184/56/58, spk 2/0/0, float 20/11/11`; `Blades B1` `conf 356/220/346, poke 230/155/165, fold 306/151/137, spk 8/1/1, float 48/38/38`.

Open items (no promotion, no native visual sign-off yet): fix the 2 `Cloak-upper` `Empty block` fallbacks; render/review `rechecks` NPZs for `Steel`, `Queen`, and `Blades`; run 1-shape `Steel` upstream fit A/B (`ENABLE_COARSE_STRETCH_FIX` vs `ENABLE_STRESS_DIR_M_SMOOTH` `4/6/0.45`) for the `+12,550` sweep `float_n` / `45/47` `upstream_larger` gap; inspect `git --no-pager diff -- bench/Metrics.py` (`fe7505 → e1d88c`); then evaluate Path C / Path E1 / L7 promotion with owner. `H9b`, `C4b`, `L5`, `L8`, and `Judge 1.4` remain frozen.

### F1 local fit preservation

Cached experiment `.dv_bench/runs/ws5_f1_1798375409222` used B1 `063506` and B3 `071254` outputs from 2026-12-27. [Replay](../tools/ws5_fit_f1.py) rebuilt both SSE partitions from archived geometry, original blocks and the P0 reference. Required exact pre-ASC serialized fields, all 27 poses, B3 guard scores and frozen L7 pose hashes. Both controls matched, including all eight sweep metrics. No native conversion or visual approval.

Only the final feathering pass of ordinary stacked calibration was adjusted. F1 removes up to half the additional outward component along the bound normal, ramping linearly over 0–0.5u of surplus clearance. Inward and tangential motion are preserved. An initial unfiltered attempt tripped the protected-field assertion and was discarded. The scored replay excludes Tier 3 presets and restores indirectly changed Tier 3 fields to baseline before L7 (five Steel, three Nordic). This is an offline isolation step. An independently deployable implementation would need to preserve them without baseline substitution.

| Final 22-pose sweep vs frozen L7 | Float | Confirmed | Poke | Spikes | Folds | Crush | Stretched edges | Smear |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Steel | −20 | +19 | +211 | +25 | +101 | −10 | +31 | −33 |
| Nordic T3 | −461 | −5 | −4 | −2 | +11 | +1 | −37 | +20 |

On the fixed 5% of vertices selected by B3, mean gap above H9b fell 3.692 → 3.244u for Steel Winter and 0.640 → 0.590u for Nordic BustierXL 0.60. Across 27 poses, Steel added 118 and removed 81 confirmed vertex-pose pairs. Nordic added five and removed 15, with zero new spikes and two removed. L7 itself had zero solver failures and zero new confirmed pairs against each candidate's own pre-ASC start. Reject global F1 and hold Nordic for attribution. Memory remains parked.

### F1 witnesses and Steel panel check

Offline analysis `.dv_bench/runs/ws5_f1_witness_1798376545088` used the frozen B1 outputs and cached F1 replay. Reproduced Nordic F1 call logs, L7 pose hash for the control, solver counts and all 27 confirmed counts for each of the four stages. Compared with frozen L7, F1 plus L7 introduced five confirmed vertex-pose pairs and removed 15. All five new cases were already present before Stage 5. Each was a six-neighbor interior vertex with no boundary neighbor. None of the incident edge midpoint or centroid samples had a confirmed hit with all sampled corners clear.

| Nordic pose | Vertex | Frozen L7 → F1 plus L7 signed distance (u) | Cause |
|---|---:|---:|---|
| BustierXL 0.80 | 4854 | −1.9201 → −1.8991 | Suspect lost distance tie |
| BustierXL 0.80 | 4855 | −1.8840 → −1.8630 | Suspect lost distance tie |
| Plus 0.60 | 3738 | −1.5389 → −1.5301 | Suspect lost distance tie |
| Plus 0.70 | 4853 | −1.7068 → −1.6764 | Suspect lost distance tie |
| BVore | 1093 | −0.000666 → −0.003917 | Clear crossed −0.001 |

The four formerly suspect vertices moved shallower. Their positive witnesses remained positive and in the candidate set but fell outside the tie limit. The BVore vertex and all its immediate neighbors received zero direct F1 trims. Nordic BustierXL 0.60 pre-ASC signed gap increases versus H9b had median 0.289u and P95 0.474u. Steel Winter had P95 2.371u. These are whole-garment differences at the selected poses, not physical gap measurements over the entire sweep.

Steel Winter read-only check on the posed L7 mesh moved the front shell 0.25u toward −Y for Y ≥ 12, tapering with smoothstep from 0 to 12. 166 vertices received full translation and 77 partial. Compared to L7, the mean gap increase on B3's fixed worst 5% fell 3.692 → 3.630u. Float 178 → 176, spikes 89 → 88, confirmed 24 → 25, folds 59 → 61, body poke 63 → 63. Vertex 233 moved from overhang to confirmed while shallower (−0.763 → −0.705u). Triangle separating-axis tests at both endpoints found 686 → 689 intersecting garment/body pairs, 19 gained and 16 removed, with the same 132 garment faces involved. This one posed-mesh test does not certify continuous motion, other poses or slider feasibility. Reject this shift. No solver or Judge changes.

## L7 experimental baseline decision

The [four-view owner review](WS5_OWNER_REVIEW.md#experimental-baseline-decision) found no meaningful visual difference against C4b. Use L7 from `ws5_path_b_20261227_063506_235_p32856` as the experimental reference. Keep the recorded C4b deltas and flags. No L8 retest. All 49 shapes verified with zero fallbacks, solver failures or new confirmed clips vs pre-ASC. Peak RSS of 1,637,515,264 bytes still failed the production gate. H9b and Judge 1.4 remain frozen.





















### Imperial Light attachment screen (2026-12-27)

**Decision.** Keep L7 experimental and H9b in production. The owner prioritizes visible spikes and distortion. The zero-slider reference (`BodySlide_dybGZeTEIf.png`) shows a straight front span joining two round fittings. Preserve that design when judging corners and side gaps. The installed DV Bench Preview and archived L7 use different morphs.

**Preview evidence.** Live DV Bench Preview, Imperial Light, Fix Clipping off. At WinterOnBustier 1.00×, the band already appeared angular at preview weight 51. At 100, reducing Silly Huge 345→95 or Size 414→165 shrank the band but left angular corners. Moving Smaller 1 −440→0 or Push Together −276→0 exposed collar clipping. Plus 1.00× fit the sides more closely. Restored original controls without building or saving. Local read-only measurements in `ws5_dv_strap_sliders_1798381432602` put vertices 20/68 at 15.25/14.87u signed separation on Winter 1.00× vs 2.98/2.75u on Plus 1.00×. The installed preview showed no proper strap/fitting crossings at either tested Winter endpoint. This observation does not transfer to L7.

**Method.** [Offline diagnostic](../tools/ws5_attachment.py) reads both shapes from B1 `ws5_path_b_20261227_063506_235_p32856` and the archived P0 reference. Both sets of decoded fields and all 27 control positions must match their stored hashes. Require active meshes, all 27 strap confirmed masks and the 22-step strap sweep counts to match. Track 76 unique-edge/triangle crossings in both directions at rest by interpolating the same material points on each posed mesh. These are samples, not 76 physical fasteners. A crossing alone cannot prove an intact join. Sliding can be intentional. Coplanar and boundary contacts are excluded.

**A1.** Fit a single Winter displacement direction on eligible existing strap rows touching original crossings, damp adjacent displacement differences and keep fittings fixed. Linear programming maximizes Winter response while holding the bases, Plus and diagnostic poses other than Winter exact fixed before encoding. Use ±0.15 per component relative to L7 and 3u peak / 0.75u RMS relative to L7 for this screen only. Preserve fixed fields, protected Tier 3 sliders, coupled offsets, locks and midline freezes. Use sparse float32 materialization and independent Judge 1.4 scoring. Initial `1798381853649147600` stopped on engine dispatch. `1798381861180188500` had no pose flags. With individual slider checks, `ws5_attachment_1798381916402104600` rejected two of 51 edited sliders. SSBBW UltKir body gained one stretched edge and increased peak stretch 9.225→9.319. SSBBW2 body increased peak stretch 8.313→8.411.

**A2.** Freeze all regressing individual fields and refit. `ws5_attachment_1798381955727965300` used the old A1 row label for the candidate. Corrected repeat `ws5_attachment_1798382021719184600` and final `ws5_attachment_1798382089157106400` matched all numeric pose rows. The final repeat adds attribution. 49 fields changed, maximum travel 0.3451u rounded up, held poses drifted at most 0.0000153u. Zero flags under the implemented 27-pose and single-slider checks. This was a one-shape archive screen without a new conversion, BodySlide candidate review, or game test.

| L7 → A2 | RMS separation (u) | Peak separation (u) | Spike occurrences |
|---|---:|---:|---:|
| Full Winter | 6.167 → 5.911 | 9.505 → 9.249 | 42 → 41 |
| Winter exact | 5.034 → 4.855 | 7.753 → 7.574 | 36 → 36 |
| Full Plus | 4.551 → 4.551 | 7.317 → 7.317 | 33 → 33 |
| Plus exact | 3.753 → 3.753 | 5.954 → 5.954 | 20 → 20 |

Sweep spike occurrences 389→388. Confirmed 59, body poke 9,426, folds 57, crush 16, stretched edges 1,332, smear 611 and float 541 stayed level. At full Winter L7 still had six proper crossings per fitting. A2 had eight and six. This is insufficient evidence of visible improvement.

**Limit and next test.** At a rest crossing with movable strap interpolation weight m, movement of the strap sample is bounded by 3m when each movable vertex travels at most 3u. For fixed fittings the residual is at least max(0, initial distance − 3m). In this screen all 76 full-Winter samples have a positive bound, worst 7.239u, RMS floor 3.846u. Full Plus has 66, worst 5.149u. This rules out exact restoration under these constraints only. The original fields alone yield 2.673u RMS Winter and 1.441u Plus but lack generated sliders. Full Winter L7 signed projection onto the mismatch is dominated by Breasts (+3.389u), BreastsNewSH (+1.431u), DoubleMelon (+0.929u). Full Plus is led by SSBBW UltKir body (+2.228u). Attribution does not establish a safe edit. Trace the two pieces together at conform, stretch limiting, stress and recalibration before choosing an upstream correction. Avoid a blanket shrink or increasing the cap.

Run from the repository root. Each screen writes a fresh folder under `.dv_bench/runs`. No mod exports.

```powershell
py -3 -B -X utf8 tools\ws5_attachment.py
py -3 -B -X utf8 tools\ws5_attachment.py --freeze-regressions
py -3 -B -X utf8 -m unittest tests.test_ws5_attachment
py -3 -B -X utf8 -m unittest discover -s tests
git diff --check
```

Six focused tests and 449 tests overall passed with UTF-8. A prior redirected run without UTF-8 hit a cp1252 checkmark encoding error in Bench.add.

### Imperial Light paired stage trace (2026-12-27)

[Replay tool](../tools/ws5_join_trace.py) loads both B1 meshes, the original blocks from each capture and P0 reference, then replays each part separately and compares the same 76 material samples. Run `py -3 -B -X utf8 tools\ws5_join_trace.py` from the repository root. The script pins BLAS and OMP to one thread before NumPy loads, matches the archived per-pose displacement summaries, and requires exact final decoded fields and 27 posed meshes on both shapes. Intermediate snapshots use the converter's sparse encoding. No production writes.

Initial runs `1798382183142863500` and `1798382192137816000` stopped on tiny reduction-order differences in the movement check. Matching B1's active indexing restored exact summaries. `1798382205085732200` then failed final parity with default threads. One-thread `ws5_join_trace_1798382217544356600`, packaged repeat `ws5_join_trace_1798382245514026800` and final `ws5_join_trace_1798382265949700100` passed. No tolerance relaxation. These are archived replays, not a fresh native conversion or visual validation.

| Stage | Full Winter RMS (u) | Strap spikes | Full Plus RMS (u) | Strap spikes |
|---|---:|---:|---:|---:|
| Original fields | 2.673 | 38 | 1.441 | 18 |
| Conform | 3.028 | 38 | 3.014 | 32 |
| Single-slider stretch limit | 3.028 | 38 | 4.847 | 32 |
| First stress calibration | 6.170 | 43 | 4.547 | 32 |
| After pose stretch and recalibration | 6.170 | 43 | 4.547 | 32 |
| Serialized L7 | 6.167 | 42 | 4.551 | 33 |

Full Winter Breasts projection rises 0.614→3.317u during stress. Full Plus SSBBW UltKir body projection rises 1.073→2.973u during single-slider stretch limiting. Projections are onto each stage's own total mismatch. The directions can change. Full Plus also gains 14 flags at conform. These are distinct problems. Next hypothesis for Winter only: during the first stress calibration, penalize additional relative movement at the rest join compared with the pre-stress state, with normal clearance, protected rows, coupling and all 27 guards enforced. Keep both fittings and strap in the evaluation. Preserve the unmodified per-shape fallback. No further adjustment to global smoothing or the late repair cap is justified by this screen.

### Imperial Light corner distortion (2026-12-27)

**Decision.** Reject A3–A6. Keep L7 experimental and H9b production. All results below use archived B1 Imperial Light data and the prior 27-pose panel. No fresh conversion, BodySlide candidate review or game validation. Judge 1.4 and installed mods unchanged.

**Attribution.** Paired control replay after cleanup `ws5_join_trace_1798386590387656300` matched both shapes. [Spike diagnostic](../tools/ws5_spike_floor.py) runs `ws5_spike_floor_1798386842296869700` (absolute growth), `1798386928242488100` (also stretch ratio), `1798387096497045900` (also inside Plus calibration). The last folder includes `corner.png`, an orthographic plot of the two archived shapes. The zero-slider rest mesh differs from the t=0 BustierXL base. The source comparison stacks only original fields. No claim of equivalent body clearance.

- Largest absolute growth at full Winter is edge 12–14, across the front. Length 7.432u at rest, 33.015u with original fields, 40.371u in L7. Judge reports the difference 32.939u, not a ratio. A long span can grow with the body.
- Highest ratio at both full endpoints is edge 12–21, across the strap corner. Length 0.405u at rest. At full Winter the original, conform and single-stretch lengths all round to 1.429u. The first Plus calibration expands it from 1.562 to 12.490u under Winter weights. The changes in BreastsNewSH and Breasts project +6.16 and +3.95u along the final edge direction during this call. The second BustierXL call partly undoes that movement. The next Plus call stretches it again. At full Plus, conform itself already increases the edge from 0.996 to 4.912u.
- The first and second Plus calibrations raise the 76-sample Winter join RMS from 2.612 to 5.263u and 3.601 to 6.170u respectively. A change can help the calibrated pose and hurt another via shared sliders.

| Length of edge 12–21 (u) | Before Plus push | Before second push | Before bridge | Before spike limiter | After limiter and final check |
|---|---:|---:|---:|---:|---:|
| Winter full, round 1 | 1.562 | 3.598 | 4.000 | 4.000 | 12.490 |
| Winter full, round 2 | 8.352 | 9.909 | 10.197 | 10.197 | 13.403 |
| Plus full, round 1 | 4.325 | 5.699 | 5.953 | 5.632 | 9.945 |
| Plus full, round 2 | 8.181 | 9.228 | 9.437 | 8.841 | 10.477 |

**What a late repair can achieve.** Given per-vertex travel radii, subtract both endpoint radii from each length and subtract the vertex radius plus mean neighbor radius from each displacement deviation. Count only edges and vertices still over Judge thresholds, with 1e-6 slack. At 3u per vertex relative to L7, even ignoring locks, at least 49 bad edges and 4 flagged vertices remain at full Winter. With ASC locked vertices held fixed, the lower bounds are 67 edges and 17 vertices at full Winter and 45 edges and 8 vertices at full Plus. These are metric bounds specific to this local screen. They do not prove visible distortion is unavoidable under other approaches.

**Trials.** See `screening.json` and `conversion.log` under each local run. Upstream variants report downstream safety failures and discard the entire candidate. Late variants use A2 slider refitting. Counts across the 22 ramp rows are occurrences.

- A3 `ws5_join_stress_1798386814591551100` counteracted relative Winter join drift after the first Plus call. Initial `1798386722930149600` stopped on missing raw support. `1798386745217270800` used raw intermediate snapshots without all fixed fields. Final snapshots use sparse decoded fields with fixed blocks. Final Winter RMS 6.167→5.935u and spikes 42→41, Plus 33→34. Lost crossings on one side, 1.811u held-pose drift, downstream protected-field changes and seven slider regressions. The correction itself kept held join samples within 0.000008u before further calibration.
- A4 `ws5_attachment_1798386986535306200` targeted four stretched edges shorter than 0.55u at rest, toward their base vectors. Edge 12–21 at full Winter 13.405→12.723u. Added smear at t=.1 and spikes at .5 and 1.
- A5 `ws5_attachment_1798387024502384000` restricted A4 to each higher-deviation endpoint. Length 13.062u, no spike count gain, one extra smear at t=.1. A2 repeat `ws5_attachment_1798387032405938100` matched the previous A2 JSON exactly.
- A6 `ws5_join_stress_1798387141780961300` rolled back eligible Plus limiter updates at short edges that grew past 4u or further above it. Protected groups stayed excluded from the rollback. Full Winter edge 12–21 fell to 5.497u but 61–69 rose 12.928→14.853u with 69 locked. Winter join RMS 7.173u and lost one side's crossings. Full Plus length 10.491→6.133u with a new or deeper confirmed witness. Total folds 57→92, spike occurrences 389→402. Seven slider regressions and downstream protection failures. Do not disable the limiter.

**Next test.** During the limiter's proposed step, constrain differential motion on thin edges before clearance evaluation. Test paired motion against both poses and the neighboring triangles, with zero movement on protected endpoints. Avoid per-shape or vertex-ID rules. Retain original fallback. No global threshold changes.

```powershell
py -3 -B -X utf8 tools\ws5_spike_floor.py
py -3 -B -X utf8 tools\ws5_join_stress.py
py -3 -B -X utf8 tools\ws5_attachment.py --short-edges
py -3 -B -X utf8 tools\ws5_attachment.py --tips
py -3 -B -X utf8 tools\ws5_join_stress.py --veto
py -3 -B -X utf8 -m unittest discover -s tests
```

### Imperial Light paired limiter (2026-12-27)

**Reject A7 and A8.** [Offline stress screen](../tools/ws5_join_stress.py) replays both B1 controls exactly. Four edges selected from full Winter L7 by A4's short-edge rule, merged with seam, rigid and tube groups. Project each eligible slider write to the mean group displacement relative to limiter entry before the internal clip check, including retries. Pin the group to entry if protected or missing support. This constrains the limiter only. Later calibration and L7 can still change protected fields relative to control, which rejects the candidate. Fittings remain at L7 for final checks.

| Measure | L7 | A7 Plus only | A8 Plus and both Winter calibrations |
|---|---:|---:|---:|
| Winter full edge 12–21 (u) | 13.405 | 5.715 | 5.207 |
| Winter full edge 61–69 (u) | 12.928 | 11.767 | 5.068 |
| Winter full fitting crossings by side | 6 / 6 | 0 / 0 | 22 / 0 |
| Winter full join RMS (u) | 6.167 | 7.500 | 6.441 |
| Full Winter / Plus spike vertices | 42 / 33 | 38 / 32 | 41 / 31 |
| Spike occurrences across 22 ramp poses | 389 | 418 | 410 |
| Fold occurrences across 22 ramp poses | 57 | 136 | 65 |
| Confirmed penetration occurrences across 22 ramp poses | 59 | 66 | 59 |

A7 run `ws5_join_stress_1798412615539180200` used raw intermediate lengths. Repeat `ws5_join_stress_1798412683470900500` includes fixed fields and sparse encoding in the intermediate log, with identical final pose rows. Edge 12–21 held at 4.00u during the first Plus limiter. Edge 61–69 grew from 3.52 to 11.77u between Plus limiter calls. A8 `ws5_join_stress_1798412666144733400` also paired during BustierXL and WinterOnBustier. Both corners shortened, but both full poses had new or deeper confirmed witnesses. The identical A8 total hides these changes. Seven A7 and six A8 individual sliders regressed. Crossings are a proxy for attachment. No native, BodySlide or in-game validation.

Next hypothesis: limit common translation by fitting separation and incident triangle distortion during candidate selection. Pairing alone allows both endpoints to drift together. Preserve locked groups and final fallback. 455 tests passed.

```powershell
py -3 -B -X utf8 tools\ws5_join_stress.py --paired
py -3 -B -X utf8 tools\ws5_join_stress.py --paired-both
py -3 -B -X utf8 -m unittest discover -s tests
```

### Imperial Light bounded pairs (2026-12-27)

**Reject A9 and A10.** [Offline screen](../tools/ws5_join_stress.py) on the A8 paired limiter. Before each clip check, backtrack the cumulative common translation of each group from full to 1/16 in halves, otherwise zero. Compare against zero translation for that group at limiter entry with other current proposals retained. Check peak and RMS separation at affected material samples against L7 fittings and check incident triangle turns, crush and anisotropy at both full endpoints. The internal clipping check sees the adjusted stack. Final 27-pose and isolated-slider gates remain unchanged.

A9 `ws5_join_stress_1798412811933726800` allowed no additional local separation. All 60 group attempts went to zero. A10 `ws5_join_stress_1798412866987384700` allowed 0.25u local separation increase per group check. Repeat `ws5_join_stress_1798412915424394700` matched the entire report. Four of 52 attempted group translations passed locally, all during the first BustierXL limiter. The other 48 fell back to zero. Incident anisotropy stopped 199 of 242 rejected scales. Attempt counts include retries.

| Metric | L7 | A9 | A10 |
|---|---:|---:|---:|
| Full Winter corner edges (u) | 13.405 / 12.928 | 6.095 / 5.479 | 5.795 / 5.466 |
| Full Winter fitting crossings | 6 / 6 | 13 / 12 | 15 / 12 |
| Full Winter join RMS (u) | 6.167 | 8.366 | 8.385 |
| Full Winter / Plus spike flags | 42 / 33 | 37 / 32 | 38 / 31 |
| Ramp spike occurrences | 389 | 382 | 378 |
| Ramp folds | 57 | 98 | 96 |
| Ramp confirmed penetration occurrences | 59 | 68 | 68 |

Crossings alone do not establish correct attachment. Both trials regressed six individual sliders. Ramp totals cover 22 poses. No native or visual validation. Keep L7 and frozen production. Next trace which adjacent unpaired rows and upstream pushout steps drive fold and join drift with the pair pinned. 457 tests passed.

```powershell
py -3 -B -X utf8 tools\ws5_join_stress.py --bounded
py -3 -B -X utf8 tools\ws5_join_stress.py --bounded-slack
py -3 -B -X utf8 -m unittest discover -s tests
```

### Imperial Light neighbor and join trace

[Offline diagnostics](../tools/ws5_join_stress.py) on B1. A10 `ws5_join_stress_1798413265290537900` matched the prior report excluding the new diagnostic. A9 `ws5_join_stress_1798413285342058000` matched every prior key and also reports the zero allowance. No production or Judge changes. No native or visual test.

- Edge 12–21 first Plus calibration under full Winter weights. The earlier +6.16u BreastsNewSH and +3.95u Breasts projections covered the whole calibration. The limiter alone contributed +5.111u and +2.825u respectively along the final L7 edge axis, plus +0.924u DoubleMelon. These signed projections are not edge length changes. Pushout already grew the edge from 1.562 to 4.000u before the limiter reached 12.490u.
- During A10's first Plus limiter, unpaired neighbors 11, 13, 57 and 60 moved 4.05, 5.42, 4.04 and 4.59u under full Winter weights. No new full Winter fold during that call. Across 22 final ramp poses, comparing triangle masks to L7 gave 58 added and 19 removed fold occurrences. All 58 additions involved four triangles on vertices 50, 53, 55, 64, 65 and 66. None touched paired or immediate neighbor vertices. A9 added 59 and removed 18, with only three additions touching the first ring. This does not exclude indirect effects or local anisotropy during rejected proposals.
- For 76 fixed crossing samples, split the difference in squared distances by vertex via barycentric weights, then divide by sample count and sum of RMS values. A10's +2.218u full Winter RMS difference splits into +1.926 paired, +0.284 first ring and +0.008 elsewhere. This is an exact accounting identity, not causal attribution. The A10 minus L7 stage gap with final fitting positions went from −0.020 to +0.484 during the first Plus limiter, +0.460 to +2.039 during second BustierXL, +2.038 to +2.528 during second WinterOnBustier, then +1.203 to +2.230 during second Plus. Other intervening operations partially offset the changes.
- Next isolate cross-pose harm from Plus limiter proposals without pairing. Compare shared-slider writes against already calibrated Winter poses and track remote fold masks as well as local edge growth. Keep routing and Plus conform separate. 458 tests passed.

```powershell
py -3 -B -X utf8 tools\ws5_join_stress.py --bounded-slack --diagnostic
py -3 -B -X utf8 tools\ws5_join_stress.py --bounded --diagnostic
py -3 -B -X utf8 -m unittest discover -s tests
```

### Imperial Light original and L7 BodySlide comparison

Local run `bs_imp_ab_01/comparison.html` contains 12 actual BodySlide front previews. Isolated copy of installed BodySlide, no MO2 profile changes, no builds. A uses TEWOBA Replacer (3BA), B uses archived B1 L7 batch4. Copied NIFs and OSDs matched source bytes. Project names and data folders were separated in test OSP copies. Same installed DV_Stress_Presets.xml, WinterOnBustier and PlusOnBaphomet at 1.00x, BodySlide weights 0, 50 and 100, no pose, Fix Clipping off. Default outfit zaps. Weight 0 is not zeroed sliders or the start of the benchmark ramp.

Winter: Original fittings visible with a narrower strap that clips through at 50 and 100. L7 visibly projects outside both fittings with a wide angular band already at 50 and pronounced overlap at 100. A separate control using original armor and L7 3BBB body blocks reproduced the source appearance at Winter 100. Plus: A had a much smaller silhouette at 100. A has 166 sliders vs B's 190 and lacks six active SSBBW preset fields. The control showed the original strap visible at Plus 0 and buried at 100. L7 retained a visible strap and fittings at Plus 100. Do not treat the source Plus silhouette as the desired DV fit. No in-game or candidate validation.

### Imperial Light cross-pose guards and routing

**Reject A11–A13.** [Offline screen](../tools/ws5_join_stress.py) on the archived B1 strap and fittings, with unmodified replay verification and the same 27 final guards. No paired limiter, production changes, fresh BodySlide preview or game test. H9b production and L7 experimental control unchanged.

| Trial | Full Winter edges 12–21 / 61–69 (u) | Winter join RMS (u) | Ramp spike occurrences | Folds | Confirmed penetration occurrences | Slider regressions |
|---|---:|---:|---:|---:|---:|---:|
| L7 | 13.41 / 12.93 | 6.167 | 389 | 57 | 59 | — |
| A11 | 4.56 / 16.60 | 9.907 | 491 | 68 | 60 | 7 |
| A12 | 4.00 / 3.83 | 8.930 | 526 | 165 | 55 | 8 |
| A13 | 12.54 / 13.00 | 6.411 | 402 | 45 | 59 | 3 |

Totals cover 22 ramp poses. All three trials lost both full Winter crossing sets (6/6 to 0/0). Crossing counts are proxies. Lower corner lengths alone do not establish better fit.

- A11 `ws5_join_stress_1798414530334422900` checked short-edge growth beyond 4u, new spike vertices and new folded triangles across BustierXL base, full Winter and Winter exact before each Plus limiter clip check. Backtracked cumulative eligible shared updates down to zero, leaving protected and nonuniform coupled rows at their ordinary limiter values. Even zero scale left violations. The first Plus call held 12–21 at 4u but grew 61–69 from 3.52 to 12.07u.
- A12 `ws5_join_stress_1798414580589060200` evaluated each full Plus limiter call on a copy. The first call failed all three Winter poses. The second failed on a new base fold and Winter exact spike despite unchanged target edge lengths. Both proposals were discarded before calibration's final clearance measurement. Full Winter spikes 42→40 masked ramp regressions.
- A13 `ws5_join_stress_1798414628873334600` separately tested least-norm redistribution of the Plus limiter update over supported eligible sliders per movable group. Target zero added full Winter response while preserving Winter base and Plus responses. Cap each correction component at 0.15u per limiter call by uniform scaling within group. Immediate held-pose drift peaked at 0.0000246u. First Plus call 12–21 changed from proposed 12.490 to 11.946u. Protected 69 prevented routing there. Final full Winter spikes 43 and full Plus 33. Subsequent calibration still changed protected outputs, triggering rejection.

Next isolate the earlier Plus conform stretch (0.996→4.912u on 12–21), tracking body clearance, fittings and remote folds through both stress rounds. 460 unit tests passed.

```powershell
py -3 -B -X utf8 tools\ws5_join_stress.py --cross
py -3 -B -X utf8 tools\ws5_join_stress.py --cross-veto
py -3 -B -X utf8 tools\ws5_join_stress.py --route
py -3 -B -X utf8 -m unittest discover -s tests
```

### Imperial Light Plus conform

**Reject A14–A16.** [Offline conform screen](../tools/ws5_conform_screen.py) uses archived B1 with exact unmodified replay of both parts. Target newly generated fields with nonzero full Plus and zero full Winter weight, before bridge and pushout. Only SSBBW UltKir body, SSBBW2 body and SSBBW3 body changed, on seven vertices each. On edge 12–21 their weighted X differences before → after ordinary outlier smoothing were +0.153 → −1.745, +0.044 → −1.061 and +0.045 → −0.930u. Differences are signed components, not lengths. Stage RMS compares against final L7 fittings throughout.

For rest edges under 0.55u where smoothing increases posed length beyond both transport and 3 times floored rest length, preserve locks, freezes, support and coupled offsets. A14 restores transport on eligible endpoints. A15 also follows the protected endpoint's smoothing displacement where only one end can move. A16 additionally averages smoothing displacement for free pairs. Stress and L7 run normally afterward.

| Trial and run suffix under ws5_join_stress_ | Full Plus conform 12–21 / 61–69 (u) | Final Winter corners (u) | Winter join RMS | Ramp spikes / folds / confirmed |
|---|---:|---:|---:|---:|
| L7 | 4.91 / 4.43 | 13.41 / 12.93 | 6.167 | 389 / 57 / 59 |
| A14 1798414831864230300 | 2.25 / 7.17 | 3.69 / 14.61 | 6.169 | 415 / 93 / 59 |
| A15 1798414889680987700 | 2.23 / 2.46 | 3.67 / 14.70 | 5.770 | 413 / 92 / 65 |
| A16 1798414961499425200 | 2.26 / 2.30 | 12.81 / 13.21 | 4.698 | 372 / 84 / 66 |

Discard 1798414933901282100. It used A3 logic under an A16 label before correcting dispatch. The valid A16 report contains the A16 conform stages. After the single-slider stretch limit A16 still measured 2.26 / 2.30u in Plus, then 9.71 / 9.98u after the first Plus calibration. Full Plus confirmed vertices doubled from 4 to 8 despite retained crossings on both sides. Seven isolated slider regressions and protected field drift. A14 and A15 each lost one Winter crossing set. Totals are occurrences across 22 ramp rows. All 27 guards evaluated. 461 tests passed. No new BodySlide or in-game test. Keep H9b production and L7 control.

The subsequent first-Plus trace and native comparison are recorded below.

```powershell
py -3 -B -X utf8 tools\ws5_join_stress.py --conform
py -3 -B -X utf8 tools\ws5_join_stress.py --conform-follow
py -3 -B -X utf8 tools\ws5_join_stress.py --conform-shared
py -3 -B -X utf8 -m unittest discover -s tests
```

## Imperial Light native endpoint comparison

BodySlide built 12 endpoints from the original, L7 and replay-verified A16 with the installed WinterOnBustier and PlusOnBaphomet 1.00x presets, preview weights 0 and 100, and Fix Clipping at zero. The low endpoint uses the preset’s small column. The bench panel at t=0 has different slider weights. The source supports fewer active Plus sliders, so its smaller full Plus silhouette is expected.

| Preset and BodySlide weight | Original | L7 | A16 |
|---|---:|---:|---:|
| Winter 0 | 0.55 / 0.53 | 3.46 / 3.36 | 3.33 / 3.46 |
| Winter 100 | 1.43 / 1.38 | 13.41 / 12.93 | 12.81 / 13.21 |
| Plus 0 | 0.40 / 0.40 | 0.69 / 0.65 | 0.61 / 0.62 |
| Plus 100 | 1.00 / 0.97 | 10.49 / 10.20 | 10.29 / 10.76 |

Lengths in mesh units for edges 12–21 / 61–69. At full Winter the original band clips into the body behind the fittings, with zero mesh crossings on either side. L7 and A16 obscure the fitting faces and project past both ends. At full Plus the fittings remain visible, but oblique views show the widened converted band cutting into them. Crossing counts alone cannot establish threading. A16’s lower full Winter join RMS (4.698u vs L7’s 6.167u) did not resolve the visible defect. Keep L7 experimental and H9b in production.

The local run `imperial_three_way_native_01` contains the native measurements, A16 screenshots and all twelve installed-preset NIFs under `BodySlide/PresetBuilds`. Original and L7 front screenshots are from `bs_imp_ab_01`. Earlier diagnosis in `ws5_imp_source_diagnostics_01` includes the hidden-slider body builds, zero-add check, first Plus stage trace, family-only runs and fitting-frame offsets. [Visual comparison](images/ws5-owner-review/README.md#imperial-light-strap-at-matched-dv-weights)
