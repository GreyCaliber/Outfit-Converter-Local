# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-18 · **Branch:** `solver` *(prior notes also cite `ws5/solver-v2-prototype`)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Read next: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Full WS5 History](docs/WS5_EXPERIMENT_HISTORY.md) *(all P0–P18j details archived there)*.

## 1. TL;DR

- **P18j proved clearance works:** Fresh native shadow validation on **Imperial Light Gorget** passed 27/27 poses with zero clipping/spikes, and the owner confirmed **PlusOn clipping is visually fixed**.
- **P19 confirmed `a_mat` routing drives stress distortion (4/4 shapes):** `P19a`/`P19f` (`uniform_w`) cut **`fold_tris` `-844` to `-1,109`**, **`pen_tris` `-634` to `-637`**, **`stretch_edges` `-215` to `-556`**, and **`spikes` `-47` to `-489`** across all 4 shapes; `P19f` (Tier-3 excluded) smashed Steel distortion (`spikes -473`, `folds -513`, `worst_edge -1.636`), while `Gorget`/`Cloak` matched `P19a` identically (`tier3_suppressed=2` is just `materialize()` flagging H9b's own Tier-3 edits).
- **Remaining leak identified:** Global `uniform_w` shares chest push into unrelated groups, leaving Steel’s `Tier3:BVore` (`Breasts=1.5` without Bustier/Winter/Plus) short on clearance (`pen_max +2.156`) and stretching Gorget `PlusOnBaphomet@1` (`+0.971u`).
- **Top priority:** Run **`P19h`** (`region_w`: smooth 8-pass `uniform_w` strictly inside H9b’s `breast_fb`/`belly_fb`/`back_fb` groups) on all 4 verified caches, then visually preview the best P19 rule on Gorget/Blades in Outfit Studio.

## 2. Shape Status

| Shape | Metrics / Native Status | Visual Status | Next Action |
| --- | --- | --- | --- |
| **Imperial Light Gorget** | **P18j passed 27/27** fresh native shadow (`0` conf/poke/spikes; Full Plus smear `75` vs H9b `92`). **P19:** `P19a`=`P19f` (`uniform_w`) cut `pen_conf -99`, `pen_tris -193`, `body_poke -32`, `stretch_e -32` (`worst_edge +0.465`, `Plus@1 7.253→8.224`); `P19d`=`P19g` (`global_a_w`) lowered `worst_edge -0.100`, `spikes -2`, `folds -6`. | **PlusOn clipping fixed.** Winter stretched vertically (tolerable, not great; asymmetric bottom points). | Run **`P19h`** (`region_w`), then export best P19 rule for Outfit Studio Winter check. P18j shadow: `ws5_probe_20261218_185955_895_p22280/Gorget_P18j_NATIVE_SHADOW`. |
| **Blades T4** | Re-verified cache (`ws5_cached_20261218_211735_410_p19692`). **P19:** `P19a` (`uniform_w`) cut `folds -510`, `pen_conf -126`, `pen_tris -285`, `pen_max -0.059`, `spikes -31`, `worst_edge -0.465 (0 reg)`; `P19e` cut `mid_cross -107 (0 reg)`; `P19f` matched `P19a` (`folds -513`, `t3_sup 4→3`). | Pending P19 preview. | Run **`P19h`** (`region_w`) to check if anatomical grouping keeps `-510` folds while lowering `tucked_worse=1337` and `body_poke +15..+18`. |
| **Steel Breastplate (Bouncy)** | P17i cleared spike `536` (`<=0.001087u` shortfall). **P19:** `P19f` (`uniform_w` no T3) cut **`spikes -473`, `folds -513`, `mid_cross -22`, `stretch_e -490`, `worst_edge -1.636`**, but `pen_max +2.156` (P19a `Tier3:BVore 6.605→8.457`); `P19d` kept `pen_max +0.044`, `worst_edge -1.338`. | — | Inspect `P19f` `pen_max` (`ws5_cached_20261219_015608_572_p8432`) and run **`P19h`** (`region_w`). Later: `3BBB` vs `3BBB-NoBoobPhysics` overlap + Judge 1.4 check. |
| **Imperial Light Cloak-main** | P16b7 hits (`0.009–0.081u`) are all locked by the `5.0u` Z-extremity guard. **P19:** `P19a`=`P19f` had **0 clearance regressions** (`pen_conf -43`, `pen_tris -134`, `body_poke -71`, `pen_max -0.009`, `folds -73`, `worst_edge -0.101`); `P19e` had **0 clearance/spike regressions** (`spikes -19`, `worst_edge -0.593`). | Pending spot check. | Run **`P19h`** (`region_w`). Spot-check whether `0.009–0.081u` Z-extremity hits matter visually (deferred H13). |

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

## 6. Quick Commands (Ready for Next Chat)

*`P19h` (`region_w`) is implemented and `py_compile`-checked (no `numpy` in sandbox); run unit tests and Windows cached batch next.*

```powershell
# 1. Unit tests (includes new region_w test)
python -X utf8 -m unittest tests/test_ws5_stress_redistribution.py -v

# 2. Confirm Steel P19f pen_max pose (1s read-only)
python -X utf8 tools\ws5_p19_inspect.py .dv_bench\runs\ws5_cached_20261219_015608_572_p8432\screening.json --trial P19f --metric pen_max

# 3. Run P19h (region_w) across all 4 verified caches (~2 min total)
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_045409_016_p26192 --trials P19h --verify-zaps
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_051431_810_p6160 --trials P19h --verify-zaps
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_044147_721_p38608 --trials P19h --verify-zaps
python -X utf8 tools\ws5_cached.py ws5_probe_20261218_050603_690_p21948 --trials P19h --verify-zaps
```

### P19 Run IDs (saved under `.dv_bench/runs/`)
- **P19a–c:** Gorget `ws5_cached_20261218_234459_273_p32428` · Steel `ws5_cached_20261219_001521_192_p4616` · Cloak `ws5_cached_20261219_001914_673_p7592`
- **P19d–e:** Blades `ws5_cached_20261219_011458_960_p38352` · Gorget `ws5_cached_20261219_011737_283_p35416` · Steel `ws5_cached_20261219_011903_241_p29168` · Cloak `ws5_cached_20261219_012043_497_p31560`
- **P19f–g:** Blades `...233_672_p20224` *(prefix truncated in console)* · Gorget `ws5_cached_20261219_015448_636_p38364` · Steel `ws5_cached_20261219_015608_572_p8432` · Cloak `ws5_cached_20261219_015738_971_p12296`

## 7. Next Queue

1. **P19h (`region_w` anatomical-group redistribution):** Run `--trials P19h --verify-zaps` across all 4 verified caches, compare against `P19a`/`P19d`/`P19f`, then export the best P19 shadow candidate on Gorget (and Blades) for owner visual inspection in Outfit Studio.
2. **Steel quick check:** Inspect `3BBB` vs `3BBB-NoBoobPhysics` overlap and whether P17i’s 260 `0.001u` shortfall rows affect any Judge 1.4 score.
3. **Cloak-main spot check:** Visual check on the `0.009–0.081u` Z-extremity hits.
4. **Consolidation before P20:** Collapse the 10-stage Gorget script chain (`ws5_slider_fit.py` / 7 `--*-report` flags) and Gorget-only hardcoding in `ws5_native_slider_shadow.py` into one shape-agnostic shadow pipeline, then add clean control (`Queen Marika`) + WS3 `fixable` test before pack validation.

## 8. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal or later first failure on `>= 90%` of shapes · `>= 30%` fewer shapes with confirmed pen or spikes across the sweep · runtime `<= 2×` · deterministic across two runs · report peak RSS (soft target `1.5 GB`/worker) · owner visual sign-off.

## 9. Code Map

| Area | Files |
| --- | --- |
| Production solver & judge | `Converter.py`, `MorphEngine.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py` |
| Replay cache & fast screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py`, `tools/ws5_stress_redistribution.py`, `tools/ws5_p19_inspect.py` |
| Native probe & shadow export | `tools/ws5_probe.py`, `tools/ws5_native_correction.py`, `tools/ws5_native_slider_shadow.py`, `tools/ws5_native_context.py` |
| WS5 geometry & fitting prototypes | `SolverV2.py`, `tools/ws5_feasibility.py`, `tools/ws5_slider_fit.py`, `tools/ws5_joint_prestress.py`, `tools/ws5_bustier_residual.py` |
| Tests & history | `tests/test_ws5_stress_redistribution.py`, [docs/WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md), `.dv_bench/experiments.jsonl` |
