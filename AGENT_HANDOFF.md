# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-18 · **Branch:** `solver` *(prior notes also cite `ws5/solver-v2-prototype`)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Read next: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Full WS5 History](docs/WS5_EXPERIMENT_HISTORY.md) *(all P0–P18j details archived there)*.

## 1. TL;DR

- **P18j proved clearance works:** Fresh native shadow validation on **Imperial Light Gorget** passed 27/27 poses with zero clipping/spikes, and the owner confirmed **PlusOn clipping is visually fixed**.
- **P19 confirmed `a_mat` routing drives stress distortion (4/4 shapes):** Replacing H9b’s per-vertex `a_mat` routing with `uniform_w` (`P19a`) cut `fold_tris` `-844`, `pen_tris` `-637`, and `stretch_edges` `-215` across all 4 shapes; `smooth_a8` (`P19b`) barely moved anything. `global_a_w` (`P19d`) improved peak `worst_edge_stretch` on Gorget (`-0.100`), Steel (`-1.338`), and Cloak (`-0.328`), and `uniform_w_global_pos` (`P19e`) cleared Cloak-main with zero clearance/spike regressions (`worst_edge -0.593`).
- **Key blocker found by `ws5_p19_inspect.py`:** Every `P19` run hit `tier3_suppressed` (`2–5` sliders: `BVoreL`/`BVoreR`, plus 3 belly sliders on Steel), matching Steel’s `Tier3:BVore` `pen_max` spike (`6.605 → 8.457u` under `P19a`).
- **Top priority:** Run **`P19f`** (`uniform_w`, Tier 3 excluded) and **`P19g`** (`global_a_w`, Tier 3 excluded) on all 4 verified caches.

## 2. Shape Status

| Shape | Metrics / Native Status | Visual Status | Next Action |
| --- | --- | --- | --- |
| **Imperial Light Gorget** | **P18j passed 27/27** fresh native shadow (`0` conf, `0` pen tris, `0` poke, `0` spikes; Full Plus smear `75` vs H9b `92`; peak `2.9999u`). | **PlusOn clipping fixed.** Winter stretched vertically (tolerable, not great; asymmetric bottom points). | Positive clearance control. Include in **P19** stretch check. Inspect folder: `ws5_probe_20261218_185955_895_p22280/Gorget_P18j_NATIVE_SHADOW`. |
| **Blades T4** | Re-verified cache (`ws5_cached_20261218_211735_410_p19692`). Across 27 poses, stress cuts `pen_confirmed 5,525 → 1,249` and `body_poke 1,297 → 283`, but adds `fold_tris +2,851` (`5,827 → 8,678`), `mid_cross 3.3×` (`640 → 2,092`), `stretch_edges +925`, `spike_verts +249`, and worsens `pen_max` across `BustierXL@0.4–1.0` & `DevourmentBelly` (`0.458 → 1.838u`). | Pending P19. | **Implement & run P19** on this cache first. |
| **Steel Breastplate (Bouncy)** | P17i cleared spike `536` with 5 pinned poses held within `1.15e-5u`, but missed 260 full-Winter samples by `<= 0.001087u` (down from P17d’s `4.553u` witness-switch flip between `3BBB` and `3BBB-NoBoobPhysics`). | — | Quick diagnostic: check `3BBB` vs `3BBB-NoBoobPhysics` overlap and whether the 260 `0.001u` rows change any Judge 1.4 score. Avoid patching breast spikes into unrelated belly/pregnancy sliders. |
| **Imperial Light Cloak-main** | P16b6 dropped Full Plus `44 → 4` conf and `51 → 1` poke. P16b7 confirmed remaining hits (`5` Winter / `4` Plus, depth `0.009–0.081u`) are all locked by the `5.0u` Z-extremity rule with zero movable 2-ring support. | Pending spot check. | Confirm whether `0.009–0.081u` hits matter visually or sit on a real collar/hem rim (relates to deferred H13). |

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
- **Ledger note (`.dv_bench/experiments.jsonl`):** Contains 27 native `ws5_probe_*` runs (entry 27, `ws5_probe_20261218_185955_895_p22280`, is the P18j native shadow pass logged under the `P11b` wrapper tag). `ws5_cached_*` runs are tracked in [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md).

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

1. **P19f/P19g (Tier-3-excluded stress redistribution):** Run `--trials P19f P19g --verify-zaps` across all 4 verified caches (`uniform_w` and `global_a_w` with `BVoreL/R`/Tier-3 excluded from `eligible`), then compare against `P19a`/`P19d` and preview the best candidate in Outfit Studio on Gorget/Blades.
2. **Steel quick check:** Inspect `3BBB` vs `3BBB-NoBoobPhysics` overlap and whether P17i’s 260 `0.001u` shortfall rows affect any Judge 1.4 score.
3. **Cloak-main spot check:** Visual check on the `0.009–0.081u` Z-extremity hits.
4. **Consolidation before P20:** Collapse the 10-stage Gorget script chain (`ws5_slider_fit.py` / 7 `--*-report` flags) and Gorget-only hardcoding in `ws5_native_slider_shadow.py` into one shape-agnostic shadow pipeline, then add clean control (`Queen Marika`) + WS3 `fixable` test before pack validation.

## 8. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal or later first failure on `>= 90%` of shapes · `>= 30%` fewer shapes with confirmed pen or spikes across the sweep · runtime `<= 2×` · deterministic across two runs · report peak RSS (soft target `1.5 GB`/worker) · owner visual sign-off.

## 9. Code Map

| Area | Files |
| --- | --- |
| Production solver & judge | `Converter.py`, `MorphEngine.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py` |
| Replay cache & fast screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py` |
| Native probe & shadow export | `tools/ws5_probe.py`, `tools/ws5_native_correction.py`, `tools/ws5_native_slider_shadow.py`, `tools/ws5_native_context.py` |
| WS5 geometry & fitting prototypes | `SolverV2.py`, `tools/ws5_feasibility.py`, `tools/ws5_slider_fit.py`, `tools/ws5_joint_prestress.py`, `tools/ws5_bustier_residual.py` |
| History & archived runs | [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md), `.dv_bench/experiments.jsonl` |
