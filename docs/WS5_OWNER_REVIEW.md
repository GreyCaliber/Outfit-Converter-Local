# WS5 owner review and Path B results

## Experimental baseline decision

**L7 replaces C4b as the working experimental baseline on `ws5/solver-v2-prototype`.** The owner reported “I don't see any meaningful difference.” This is a combined assessment of the four BodySlide comparisons. The measured regression flags remain recorded.

| Garment | Review pose |
| --- | --- |
| Blades B1 | BustierXL 0.50 |
| Steel straps | PlusOnBaphomet 0.40 |
| Nord Plate B1 | BustierXL 0.30 |
| WenchChest | Winter 0.70 |

Local pack `.dv_bench/runs/ws5_gate_1798378436592/` uses GatePose 100 and GateL7 0 for C4b or 100 for L7. Keep C4b as comparator, L5 frozen and L8 archived. No visible regression triggered an L8 retest. H9b remains in production pending memory, determinism, runtime and smoke checks plus owner approval.

The earlier reviews and proposals below document how the decision was reached.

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

## Path B owner run

1. **Path B** is approved for evaluation only. The [runner](../tools/ws5_path_b.py) installs L7 only during its candidate conversion. The [panel solver](../tools/ws5_qp_panel.py) handles transformed OSDs. L7 keeps the 0.50u target, float32 ±0.15 slider cap, two rounds, restored crease floor, distance ties, suspect isolation, 1e-6 tolerance and dual exact checks across 27 guards.
2. Owner runs the 49-shape native benchmark and sweep against H9b and C4b with Judge 1.4 frozen. Require peak RSS below 1.5 GB, zero fallbacks, zero solver failures and zero new confirmed clips vs pre-ASC. Report per-shape regressions and recheck Steel fit, Queen Plus and Blades twisting. Passing these checks alone does not authorize promotion.
3. Defer Path C (Stages 1–4 fixed-field visibility) and Path E1 (per-body-family OSD profiles) until the 49-shape results. E1 could separate Plus from BustierXL but cannot resolve conflicts within the BustierXL ramp. Keep B1 clearance tuning closed and smear work separate.

Run in PowerShell with the retained H9b and C4b scorecards and local Git history.

```powershell
Set-Location -LiteralPath 'D:\Modlists\Tools\Outfit Converter'
$env:DV_ASC_TRIAL = 'C4b'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
py -3 -B -X utf8 tools\ws5_path_b.py --l7 --review --reuse-controls .dv_bench\runs\ws5_path_b_20261226_233556_387_p32332
```

The runner prints a unique folder under `.dv_bench/runs/ws5_path_b_*`. The command reuses the previous native controls on the same inputs. Omit `--reuse-controls` and its path if the assets changed. MO2 registration is disabled. Fast uses active zaps. Both WW sweeps cover 0 to 1 at 0.1 intervals. The 27 safety poses add exact Winter and Plus, PlusXLOnly and both Tier 3 guards.

- **B1.** Inspect both cloak trials for `empty_guard_sliders`. Archived authored and C4b blocks are zero for SternumHeight and 7B Lower on both cloaks. The previous failures did not capture final QP fields. The adapter now freezes every empty converter write, retaining existing blocks including authored zeros. The unchanged panel loop checks all remaining fields. Live RSS and peak working set appear in `memory.jsonl` before solve, after return and after collection. The first 27 live samples track body surfaces, followed by two rounds. The strict threshold is 1,500,000,000 bytes. An overrun permits diagnostics to finish and fails acceptance.
- **B2.** With 49 verified and zero fallbacks, `--review` renders matched images in `views/`. See [the three existing native comparisons](images/ws5-owner-review/README.md#native-geometry-rechecks). Nordic Carved T3 adds BustierXL 0.60, its largest sweep float increase (+798 vs H9b at this pose). Winter exact is also captured.
- **B3.** A separate `ws5_path_b3_*` run disables Stage 5 on Steel and Nordic T3. First it requires exact serialized parity with the B1 pre-ASC geometry at all 27 guards. Each subsequent arm disables just one upstream option with the smoothing settings fixed at 4/6/0.45. Read `screening.json` for sweep deltas and the signed-gap changes on a common set of vertices. Native review and acceptance remain pending.

**Judge provenance.** `git --no-pager diff -- bench/Metrics.py` was empty. Reconstructing both Fast active fingerprints from the file hashes in `bench/Report.py` gives the following values. Bench and Metrics used LF, Report used CRLF. The additions to Bench include per-pose float and grow. Report changed configuration and engine fingerprinting.

| Judge 1.4 fingerprint | Metrics.py | Bench.py | Report.py |
|---|---|---|---|
| fe75057aad9a | 5f4ea6bf9a54 | 0d191c271b77 | f337cb96b26e |
| e1d88c9e3637 | 5f4ea6bf9a54 | cbcbb8e06d90 | b445eb3b72be |

- Read `screening.json` for gates, per-shape measurements and regression lists. Inspect `comparisons.json` for Fast and sweep triggers against each control. A failed pre-write check logs the shape to `fallbacks.jsonl` and calls C4b. A disk mismatch fails the run. Helpers outside the scored panel retain C4b and are listed separately.
- `upstream_larger` flags shapes where both P95 and peak H9b → pre-ASC motion exceed pre-ASC → L7 motion. Displacement alone cannot prove separation. Check Steel Winter locally using signed gap changes, inspect Queen Plus 0.70 on the viewer's left using spike IDs on both sides, and compare Blades B1 toward-midline motion with the actual twist. The `rechecks` entries link matched NPZ meshes for H9b, pre-ASC, C4b and L7.

## Path B native result (2026-12-27)

Run `ws5_path_b_20261227_031906_598_p26420` (`2,046.2s`, reused verified `H9b`/`C4b` from `ws5_path_b_20261226_233556_387_p32332`, `Judge 1.4` frozen) verified **`47/49`** native shapes end-to-end with **`solver_failed=0`**, **`new_confirmed_vs_pre=0`**, `L7` peak `1,641.0 MB` (soft cap `1.5 GB`), transformed `Nord Plate / T11` passing, and retained-authored `Blades / T4` passing. Only `Imp Light / Cloak-upper` and `Imp Med / Cloak-upper` fell back (`ValueError('Empty block')` at `tools/ws5_qp_panel.py:149`).

| Comparison (`L7 − control`, all 49 shapes) | Confirmed | Body poke | Fold | Crush | Stretch | Smear | Spikes | Float |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fast (5 poses) vs C4b | −232 | −48 | −14 | −81 | +17 | −754 | +8 | +49 |
| 22-step Sweep vs C4b | −2,879 | −1,269 | −1,178 | −690 | −265 | −3,163 | −4 | +83 |
| 22-step Sweep vs H9b | −5,031 | −284 | −22,396 | −1,341 | −4,490 | −6,751 | −2,887 | +12,550 |

`upstream_larger` flagged **`45/47`** verified shapes, and `float_n` jumped **`+12,550`** vs `H9b` (vs `+83` vs `C4b`), reinforcing that chest-cup separation (Steel `float 141 → 178`) originates upstream of Stage 5. Native visual sign-off on the saved `Steel`, `Queen`, and `Blades` `rechecks` NPZs, the 2 `Cloak-upper` `Empty block` fallbacks, and the 1-shape Steel upstream A/B remain open. No promotion or merge is approved.

## Path B1–B3 results

The owner ran B1 `ws5_path_b_20261227_063506_235_p32856` and B3 `ws5_path_b3_20261227_071254_544_p35660`. All 49 L7 shapes verified serialized poses, protected blocks and zero new confirmed clips. Both Cloak-upper shapes excluded 7B Lower and SternumHeight from guard edits and matched C4b delta hashes. No fallbacks or solver failures. The strict memory gate failed after diagnostics completed.

Relative to the 47/49 run, four other Imperial shape hashes changed. T1-strap PlusOnBaphomet@1 gained one body poke (1,208 → 1,209). Sweep deltas are now −1,268 pokes versus C4b and −283 versus H9b. Other aggregate deltas in the table above are unchanged. Regression flags remain 23 Fast and 32 sweep vs C4b, 29 and 42 vs H9b.

Peak working set was 1,637,515,264 bytes. Nordic T3 entered at 1,380 MB live, reached 1,516 MB after surface construction, finished round two at 1,557 MB and returned to 1,362 MB after collection. First budget crossing occurred on Nord Plate B1. Test cache lifetime between independent OSPs before changing solver behavior. The trace alone cannot distinguish retained cache allocations from allocator reuse.

The [native views](images/ws5-owner-review/README.md#native-geometry-rechecks) include Nordic T3. Both B3 baselines exactly reproduced pre-ASC geometry across 27 guards. Each row reports 22-pose deltas against that baseline. The last column tracks mean signed gap above H9b on the same 5% of vertices with the largest baseline gap increases, at Steel Winter exact or Nordic BustierXL 0.60.

| Shape and switch disabled | Float | Confirmed | Poke | Folds | Stretch | Spikes | Mean gap increase (u) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nordic coarse | 0 | 0 | 0 | 0 | 0 | 0 | 0.645 → 0.645 |
| Nordic direction | −4,616 | −21 | −6 | +422 | +614 | +106 | 0.645 → 0.366 |
| Steel coarse | −89 | +7 | −244 | +239 | +294 | +490 | 3.698 → 2.028 |
| Steel direction | −314 | −92 | +665 | +516 | +295 | +599 | 3.698 → 1.588 |

Keep both switches enabled. These isolated tests do not establish the interaction between switches. No promotion.

## Imperial Light visual follow-up

A16 retains L7’s oversized strap corners on full Winter and Plus. Low Plus remains close to the original. The original has a separate full Winter clipping problem. This diagnostic comparison carries no owner adoption decision. [BodySlide views](images/ws5-owner-review/README.md#imperial-light-strap-at-matched-dv-weights)

## Local evidence

Reviewed against branch snapshot `e4bd0c4`. The owner supplied `WS5-owner-review.json`. Local run IDs under `.dv_bench/runs/` are `ws5_panel_summary_20261226_173652`, `ws5_poke_20261226_190227_704707`, `ws5_visual_20261226_194153_167560`, `ws5_path_b_20261226_233556_387_p32332`, and `ws5_path_b_20261227_031906_598_p26420`. The earlier 12-stage review used cached diagnostic meshes without in-game materials, physics or neighboring garments; native Path B `rechecks` meshes now exist for visual follow-up.
