# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-19 · **Branch:** `ws5/solver-v2-prototype` *(also called `solver` in prior notes)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Read next: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Full WS5 History](docs/WS5_EXPERIMENT_HISTORY.md) *(all P0–P18j details archived there)*.

## 1. TL;DR

- **P18j proved clearance works:** Fresh native shadow validation on **Imperial Light Gorget** passed 27/27 poses with zero clipping/spikes, and the owner confirmed **PlusOn clipping is visually fixed**.
- **P19 confirmed `a_mat` routing drives stress distortion (4/4 shapes):** Replacing H9b’s per-vertex `a_mat` routing with `uniform_w` (`P19a`) cut `fold_tris` `-844`, `pen_tris` `-637`, and `stretch_edges` `-215` across all 4 shapes; `smooth_a8` (`P19b`) barely moved anything. `global_a_w` (`P19d`) improved peak `worst_edge_stretch` on Gorget (`-0.100`), Steel (`-1.338`), and Cloak (`-0.328`), and `uniform_w_global_pos` (`P19e`) cleared Cloak-main with zero clearance/spike regressions (`worst_edge -0.593`).
- **P19f–P19i completed — P19 closed as upstream attribution:** Local `P19h` (pinned Tier 3, `global_a_w`) eliminated all Tier 3 restores (`0` on 4/4 shapes) while keeping H9b due to per-pose regressions. **`P19i`** (`region_w` + pinned Tier 3) cut Blades `mid_cross` **`2,092 → 510`** (below pre-stress `640`!) and `tucked_worse` `1,337 → 376`, proving cross-region leakage causes both—but H9b’s hardcoded 3-group list emptied `BreastCenterBig` on Gorget and regressed Blades `pen_conf +690` and Steel `worst_edge +2.673`. All single-pass redistribution rules trade one failure mode for another; retain H9b and move on from P19.
- **Steel P17i follow-up:** The two 260-row rejections reproduced at `0.001087u`. Each had one fewer penetrating triangle and spike, with `pen_p99` up `0.0032–0.0035u`. The two saved body pieces share all vertex positions, with only 3 common active triangle triples. The sample gate still rejects the repair.
- **P18 pipeline verified:** Gorget matched the archived pose scores and OSD bytes at all eight fit stages, with 27/27 relative passes. Fourteen poses exceeded the `4.0u` absolute stretch cap, peaking at `6.230u` (full Winter). Blades, Steel and Cloak-main reproduced their earlier target-stage fallbacks.
- **P20 entry controls:** Queen Marika ClothInside and Imperial Medium Cloak-upper verified byte and score parity on all 27 guards and kept H9b after `0/8` targets passed on each. Queen Marika's standalone scoring lacks the outer-layer context used by Bench. Cloak-upper's remaining confirmed endpoint vertices are all Z-extremity locked, with zero movable two-ring support.
- **Nordic Carved S2:** Clean for penetration, poke and spikes on 26/27 H9b guards, including all stacked poses. The pipeline now reuses passing H9b targets exactly. Tier 3 BVore alone failed on two seam-coupled locked vertices (`0.045429u`), so shared fitting did not run.
- **H13 (`P21a`) completed & disproved (3/3 shapes):** Relaxing only `z_extremity` (`P21a-zext`) or `normal_alignment` (`P21a-norm`) left **100% of remaining hits locked by `tucked`** — Cloak-main `12/12` (`poke 115→0`, `spk 12→0`, `stretch 7.349u`), Cloak-upper `40/40` (`+0`), S2 `Tier3:BVore 2/2` (`+0`). Exposed a concrete code mismatch: Judge `build_rest_oracle` tests native `rest` at the **vertex only** (`>= -0.05u`), whereas `ws5_feasibility.pose_context` locks `tucked` on **`rest` OR `ref`** across vertices, dense triangle grids, midpoints, and centroids. Next: read-only `tools/ws5_tucked_audit.py`.

## 2. Shape Status

| Shape | Metrics / Native Status | Visual Status | Next Action |
| --- | --- | --- | --- |
| **Imperial Light Gorget** | **P18j passed 27/27** fresh native shadow (`0` conf, `0` pen tris, `0` poke, `0` spikes). Full Plus smear `75` vs H9b `92` and peak correction `2.9999u`. | **PlusOn clipping fixed** (H9b ref: `BodySlide_i7EfmYEeJJ_98f6b931.png` big center wedge). Winter stretch matches H9b 1:1 (`BodySlide_PoXrd8INkr_8040bb84.png`). | Positive clearance control. Winter vertical stretch confirmed inherited from H9b. |
| **Blades T4** | `P19h`: `folds -466`, Winter `+17` conf / `+0.358u` (`ws5_cached_20261219_031227_502_p23000`). `P19i` (`region_w`): **`mid_cross -1,582` (`2,092→510`)**, **`folds -657`**, `tucked_worse 376`, but `pen_conf +690` (`ws5_cached_20261219_131605_411_p22632`). | No P19 preview candidate. | Keep H9b fallback. P19 attribution closed. |
| **Steel Breastplate (Bouncy)** | P17i clears spike `536` but still fails its fixed-sample gate. `P19h`: `folds -589`, `pen_conf +31`, `poke +101`. `P19i` (`region_w`): `folds -322`, `spikes -267`, but `pen_conf +100`, `worst_edge +2.673` (`ws5_cached_20261219_131810_622_p12052`). | — | Keep H9b fallback. Avoid patching breast spikes into unrelated belly/pregnancy sliders. |
| **Imperial Light Cloak-main** | P16b6 dropped Full Plus `44 → 4` conf and `51 → 1` poke. P16b7 confirmed remaining hits (`5` Winter / `4` Plus, depth `0.009–0.081u`) are all locked by the `5.0u` Z-extremity rule with zero movable 2-ring support. | **Verified H9b visuals:** PlusOn (`BodySlide_kQTrtbVHKH_b7107bdc.png`) has giant lower-center arch clip + tiny collar pinhole/rim kinks; Winter (`BodySlide_gihhOlcu0h_cb26db75.png`) covers chest with heavy vertical stretch & thin inner-neck rim line. | Z-extremity hits (`0.009–0.081u`) are minor visually vs the huge PlusOn arch—only block strict `0`-hit target gate in `P18-pipeline`. |

## 3. Why P19 Comes Before More Downstream Tuning

| Shape | Evidence of stress-stage distortion |
| --- | --- |
| **Gorget** | P7a: Winter@1 worst edge grew `4.68u → 9.68u`; **76%** came from the first Winter & Plus calls. P18j screenshot confirms inherited vertical stretch. |
| **Cloak-main** | P7a: Winter@1 worst edge grew `6.56u → 12.16u`; **85%** came from the first Winter & Plus calls. |
| **Blades T4** | P11c: 1,783/1,986 first-BustierXL fold occurrences trace to the first redistribution pass. Control check confirms `mid_cross 640 → 2,092` and `pen_max` regressions during stress. |

## 4. Verified Replay Caches

All four reproduce H9b bytes and all 27 guard scores (`--verify-zaps` needed for caches captured before the Gorget zap selection change).

| Shape | Native Capture Run ID | Notes |
| --- | --- | --- |
| **Imperial Light Gorget** | `ws5_probe_20261218_051431_810_p6160` | Targets: `ws5_cached_20261218_163740_635_p22848/assembled_targets.npz` · P18j OSD: `ws5_cached_20261218_183248_375_p26004/smear_0.25.osd` |
| **Blades T4** | `ws5_probe_20261218_045409_016_p26192` | Use `--verify-zaps`. Re-verified in `ws5_cached_20261218_211735_410_p19692` (`54.6s`, `527 MB`). |
| **Steel Breastplate** | `ws5_probe_20261218_044147_721_p38608` | Use `--verify-zaps`. P17d: `ws5_cached_20261218_195707_529_p23608` · P17i: `ws5_cached_20261218_204335_722_p37436` |
| **Imperial Light Cloak-main** | `ws5_probe_20261218_050603_690_p21948` | Use `--verify-zaps`. P16b7: `ws5_cached_20261218_193420_497_p20152` |

## 5. Working Rules & Owner Preferences

- **Output style:** Write full diagnostics to files (`probe.json`, `screening.json`, `conversion.log`). Console output should be a **compact table or short summary block**—no scrolling dumps.
- **Safety & gates:** Keep judge `1.4` independent (`Metrics.py`). Never merge, adopt into production, or re-record goldens without owner approval. Respect per-shape H9b fallback, raw stacked OBody + WinterWeight weights (including `> 1.0`), tucked/rim/midline/seam/tube locks, and Tier 3 isolation (`BVoreL/R`).
- **One hypothesis per run:** Run on fast replay caches first; require fresh native confirmation + **owner visual inspection in Outfit Studio** before claiming a shape passes.
- **Engines:** Production H9b on `main` is `ac79f3` (`fp=5f532ce1a946`, canary `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`). Shadow harness uses observer-aware engine `5bd0c127821a`.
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

## 7. Next Queue

1. **P20 controls:** Use Nordic Carved `S2` as the stacked-pose control, carrying its documented Tier 3 BVore baseline defect. The full 27-pose clean-control gate is pending. See the [S2 control results](docs/WS5_EXPERIMENT_HISTORY.md#nordic-carved-s2-control-and-passing-target-retention).
2. **Cloak-main spot check:** Owner visual check on the `0.009–0.081u` Z-extremity hits.
3. **P19 (closed):** `P19a–P19i` complete upstream attribution; H9b retained on all shapes. Local `P19h` = Tier 3 pinning (`global_a_w`); `P19i` = `region_w` + Tier 3 pinning (kept separate from commit `5277c17`’s earlier `P19h` draft name).

## 8. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal or later first failure on `>= 90%` of shapes · `>= 30%` fewer shapes with confirmed pen or spikes across the sweep · runtime `<= 2×` · deterministic across two runs · report peak RSS (soft target `1.5 GB`/worker) · owner visual sign-off.

## 9. Code Map

| Area | Files |
| --- | --- |
| Production solver & judge | `Converter.py`, `MorphEngine.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py` |
| Replay cache & fast screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py`, `tools/ws5_slider_pipeline.py` |
| Native probe & shadow export | `tools/ws5_probe.py`, `tools/ws5_native_correction.py`, `tools/ws5_native_slider_shadow.py`, `tools/ws5_native_context.py` |
| WS5 geometry & fitting prototypes | `SolverV2.py`, `tools/ws5_feasibility.py`, `tools/ws5_slider_fit.py`, `tools/ws5_joint_prestress.py`, `tools/ws5_bustier_residual.py` |
| History & archived runs | [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md), `.dv_bench/experiments.jsonl` |
