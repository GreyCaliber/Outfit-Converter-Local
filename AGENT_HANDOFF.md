# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-21 · **Branch:** `ws5/solver-v2-prototype` *(hist. `solver`)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Links: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Active Plan Tail](docs/WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference) · [WS5 History (grep only)](docs/WS5_EXPERIMENT_HISTORY.md).

## 1. Resume Here

- **Status:** Experiments A and B closed. The B trim control reproduced and the cached proposal was rejected. H9b stays in production.
- **Latest:** [Consolidated transfer trial closed as no-go](docs/WS5_EXPERIMENT_HISTORY.md#consolidated-transfer-trial). Three read-only screens completed:
  - **[Preset-scale / pre-stress vs H9b](docs/WS5_EXPERIMENT_HISTORY.md#preset-scale-and-pre-stress-vs-h9b-screen)** (`preset_scale_20261222_032340_758`): proved H9b's stress pass drives most spike/stretch/fold/smear explosions (`Gorget 100%: 1→37 spk, 5.466→9.801u`; `Cloak-main: 2→35 spk, 6.930→12.366u`; `Cloak-upper: 60→164 fold` for `0` contact gain). At **75%**, `pre` drops to **`0` spikes** on Gorget (`4.065u`), Cloak-main, Cloak-upper (`0` fold), and Nordic S2; Blades T4 drops `1,600→339` spikes.
  - **[Pass A shadow screen](docs/WS5_EXPERIMENT_HISTORY.md#pass-a-shadow-screen)** (`pass_a_20261222_043333_937`): **ruled out Pass A** as the spike creator. `cap_step` (`12→4u`) changed `0` sliders on all 6 shapes; `off` left Gorget/Cloak-main spikes unchanged (`37`/`35`) and broke Nordic S2 (`PenC 2→156`, `PenT 4→236`). Keep Pass A on.
  - **[Pushout smoothing shadow screen](docs/WS5_EXPERIMENT_HISTORY.md#pushout-smoothing-shadow-screen)** (`push_smooth_20261222_045257_749`): **confirmed root cause.** `both` (`no_restore` + `feather_incl`, `MorphEngine.py:2531, 2568`) cut Gorget spikes **`37→12` (`-68%`, peak `9.801→7.933u`, calls `49→23`)**, Cloak-main spikes **`35→4` (`-89%`, peak `12.366→9.044u`, calls `44→24`)**, Cloak-upper folds **`164→87` (`0` contact loss)**, Nordic S2 folds **`120→114` (`0` contact loss)**, Blades T4 folds **`8,678→7,748`**, and Steel spikes **`2,553→2,063` / folds `3,027→2,204`** — modest raw skin-contact tradeoff (`Gorget PenT +183`, `Cloak-main +131`). Keep H9b until owner approves preview/testing.
  - **[Pushout smoothing at 80% / 75% scale](docs/WS5_EXPERIMENT_HISTORY.md#pushout-smoothing-at-80--75-scale)** (`push_smooth_scale_20261222_151656_213`): **decisive win.** `both` + **`75%`** drops **Gorget** `37→0` spk (`308→41` fold, `9.801→5.904u`), **Cloak-main** `35→0` spk (`3→0` float, `563→195` fold, `12.366→6.728u`), **Cloak-upper** `0` spk/fold/crush (`220` PenT), **Nordic S2** clean (`0` spk/poke, `4` PenT), **Blades T4** `1,849→400` spk (`8,678→5,723` fold), **Steel** `2,553→844` spk (and beats `75%` H9b on poke `-30`, fold `-610`, peak `-1.065u`). Even at **`80%`**, Cloak-main hits `0` spikes and Gorget hits `1`. Keep H9b until owner approves preview / adoption check.
  - **[High-scale screen (100% / 90%)](docs/WS5_EXPERIMENT_HISTORY.md#high-scale-smoothing-and-coarse-stretch-screen-100--90)** (`high_scale_20261222_154848_840`): **`ssmt` (`strong_smooth`) hit `0` spikes at 90%** on Gorget (`3→0` spk at 100%/90%, peak `9.801→6.254/5.612u`) and Cloak-main (`2→0` spk at 100%/90%, fold `563→180/142`, peak `12.366→7.443/6.675u`), and swept Cloak-upper (`0` spk/fold/crush at 90%) and Nordic S2 — **tradeoff:** `Float` rose on Gorget (`0→13`/`1→15`) & Cloak-main (`2→85`/`1→47`), and **`Poke` exploded on Steel (`2,863→5,618`, `+2,755`)**. **`crse` (`ENABLE_COARSE_STRETCH_FIX=True`)** was `lps0` (no-op) on Gorget/Cloak-main/Cloak-upper/S2, but **crushed armor:** Blades T4 `Spk 1,843→1,766` (`lps10`) and **Steel `Spk 2,063→1,513` (`-550`), `Poke 2,863→2,498` (`-365`), `Float -50`, `Peak 24.700→21.395u` (`-3.305u`, `lps51`)**. Keep H9b until owner approves preview/testing.
  - **[Spike-guard screen (100% / 90%)](docs/WS5_EXPERIMENT_HISTORY.md#spike-guard-screen-100--90)** (`spike_guard_20261222_162254_432`): **ruled out all three non-smoothing guards on top of `b+cr`.** `lwcap` (`lim=2.5` at `:2781`) = `+0` on all 6 shapes; `outl` (tighter `smooth_outliers`) = `+0` on 5 shapes (`-2/-6` spk on Steel); `spkpl` (Judge corner rule + `|w|>=0.35` in `_limit_pose_spikes`) = `+0` on 4 non-armor shapes and regressed Blades T4 (`+46` fold) & Steel (`Poke +1,607`, `Peak +3.779u`). Proves remaining spikes under `both` are **pushout smoothing width/strength**, not outliers or low-weight amplification.
  - **[Smoothing split screen (100% / 90%)](docs/WS5_EXPERIMENT_HISTORY.md#interior-vs-feather-smoothing-split-screen-100--90)** (`smooth_split_20261222_170719_310`): **new best candidate `int_s`** (`both` + `ENABLE_COARSE_STRETCH_FIX=True` + interior `4/6/0.45`, default feather `2/2`). Keeps **`0` spikes at 90%** on Gorget (`37→4 / 24→0`, peak `9.801→6.440/5.780u`) and Cloak-main (`35→2 / 18→0`, fold `563→227/183`, peak `12.366→7.608/6.826u`), sweeps Cloak-upper & Nordic S2, and **dominates `ssmt` on armor:** Steel `Spk 2,553→1,162 / 2,101→719` (`-54%/-66%`), `Fold -1,692/-1,605`, and cuts Steel `Poke` **`5,618→3,312` (`-2,306`)** and Cloak `Float` **`85→65 / 47→31`**. Turning feather off (`fth_0`) hurt folds/Steel everywhere; widening feather (`fth_s`) caused most Steel `Poke`. **Visual check (all 6 shapes at 100%):** no giant spikes/wings on any shape; **Nordic S2 & Blades T4 are clean on both presets, Steel & Cloak-upper are clean on `WinterOnBustier`** — every remaining defect is the exact same `no_restore` collapse under extreme curvature (Gorget lower slits, Cloak-main Winter twin ovals & Plus arch, Cloak-upper Plus center-petal inverted-V notch, Steel Plus twin oval + nipple pokes). Keep H9b; next run `ws5_clearance_restore_screen.py`.
- **Context note:** Owner already uses **Dynamic Clipping Fix SKSE** (Nexus `202893`) for minor skin clipping; baked spikes and H9b overcorrections are the active focus. Keep H9b in production until a shadow arm proves out.
- **Visibility reminder.** Imperial Light Cloak and Gorget overlap. Check the saved zaps before interpreting screenshots. For isolated Gorget views enable `Zap Cloak` and clear `Zap Gorget`. Reverse for isolated Cloak views. The owner re-enabled the cloak and both zaps were last observed off. Preserve owner choices.
- **Seedless benchmark (`gorget_seedless_trim`):** `.dv_bench/runs/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd` (`sha256=da6736bea730052cf45012fab95056be21356fcf68eb5634130b21bfe2559eef`, preview `ws5_probe_20261221_021549_434_p14032`). `0` conf / `0` pen tris / `0` poke / `0` spikes on 27 native guards & 87 cached poses at `3.999902u`; `2,139` folds / `5,503` smears / `310` crushes vs H9b. Visual: collar clipping gone; tip `532–1317` shortened `3.741u → 2.585u`, still visibly pointed in Winter with outer-flap rippling despite `spike=0`.
- **Experiment A (`gorget_active_clearance`, no ARAP) — closed:** 8 full updates (`poke 1,826→0`, `757s`), final LP left `0` conf / `2` pen tris (`0.001475u`) / `0` poke, `4.000038971u` (`PlusOnBaphomet@1`), `10` spikes / `1,738` folds / `4,425` smears / `291` crushes vs H9b, `5` slider regressions. Skip recovery ARAP.
- **Movement-reference split (approved):** Downstream H9b patchers keep **H9b** (`3u` peak / `0.75u` RMS). Replacement recovery uses **coupled supported pre-stress** (incl. approved source-refit anchors); limits **pending paired canary calibration** (`travel_policy.passed=None`, fails closed; H9b travel always reported).
- **2026-12-21/22 code notes:** `ws5_retarget_clearance_start.py` passes `replacement_start=fields if automatic else None` into `audit(...)` and enforces `stretch_envelope(length, cap, initial_envelope)` to stop cumulative `2e-6` drift. `ws5_gorget_trim.py` logs `objective_after` on the capped serialized `step`.

## 2. Shape Status

| Shape | Active `f77997` Capture | Best Result & Blocker | Next |
| --- | --- | --- | --- |
| **Gorget** | `ws5_probe_20261220_004511_939_p34188` | `gorget_seedless_trim`: `0/0/0` contact, `0` spk, `3.999902u`; travel `4.317/0.929u` (start), `8.011/1.049u` (H9b). *(P18j buffered preview `ws5_probe_20261220_173507_694_p20008`: `0` contact/spk, `3.998820u`, `4.730509u` H9b.)* Visual: Winter point + rippling. | 1/256 passed native checks. Guarded edge penalty rejected. Tip-only retains a visible point. |
| **Cloak-main** | `ws5_probe_20261220_004318_654_p10968` | `cloak_source_recovery`: `165` conf / `678` pen tris / `0` poke / `4.001243u` (neck verts `190→5`, `4,511/3,726/780` new vs H9b). `333` non-floor pen tris = `132` locked (face `54`) + `12` unsupported + `189` editable. *(`P21f` preview cleared giant PlusOn arch; proof only.)* | Deferred until Gorget passes review; keep locked/unsupported hits separate. |
| **Blades T4** | `ws5_probe_20261220_051916_767_p34260` | Authored inputs recreate `875` over-limit edge occurrences. `P19i`/joint-spike/BustierXL rejected. | H9b fallback; separate source decision. |
| **Steel Breastplate** | `ws5_probe_20261220_052814_726_p29940` | Authored inputs recreate `861` over-limit edge occurrences. `P17i`/`P19i`/joint-spike/BustierXL rejected. | H9b fallback; separate source decision. |
| **Cloak-upper** | `ws5_probe_20261220_053753_634_p36420` | `P21b-locked`: `27/27` byte-identical to H9b (`non_floor=0`, `0u`). | H9b control. |
| **Nordic Carved S2** | `ws5_probe_20261220_004701_929_p13688` | `P21b-locked`: `27/27` byte-identical to H9b (`non_floor=0`, `0u`). | H9b control. |

Pass `--verify-zaps` on cached runs. Legacy `20261218`/`20261219` capture IDs are in `docs/WS5_EXPERIMENT_HISTORY.md`.

## 3. Rules & Latent Notes

- **Hard rules:** Judge `1.4` frozen (`bench/Metrics.py`); raw stacked OBody + WW weights (incl. `>1.0`); respect locks, Tier 3 isolation (`BVoreL/R`), per-shape H9b fallback. Native + **owner Outfit Studio visual review** required (`spike_verts=0` missed the Winter needle).
- **Windows `engine_hash`:** `f77997` (post-Foundation-Batch). Production H9b `ac79f3` (`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`).
- **Latent caveats:** `checked_step`'s old cumulative `2e-6` drift is fixed via `stretch_envelope(length, cap, initial_envelope)` (`ws5_retarget_clearance_start.py:36–38, 510, 517`). `ws5_source_collar.py` bypasses the pre-stress stretch limiter on edited collar rows. Standalone `ws5_retarget_audit.py --replacement` uses unmodified capture pre-stress, not source-refitted anchors. In `ws5_retarget_pipeline.py:118–122`, the closed transfer trial followed `docs/WS5_RETARGETING_PLAN.md:679–681` (ARAP on, no `local_recovery_step`, `recovery_steps=4`, hard `AreaGuard`/`CreaseGuard` from iter 0, `ANISO_LIMIT=1.0`, `FLOAT_LIMIT=0.10`), causing all 3 active shapes to select iter 0.

## 4. Next Queue & Quick Commands

1. **Owner visual review of `both` (`no_restore` + `feather_incl`, `MorphEngine.py:2531, 2568`):** export a shadow preview OSD for Gorget + Cloak-main (and optionally Steel) before touching `MorphEngine.py`.
2. **Decide preset cap:** `75%` yields `0` spikes on Gorget/Cloak-main/Cloak-upper/S2 (`80%` yields `1`/`0`/`0`/`0`), with `~2×` fewer pushout calls on Gorget/Cloak-main.
3. **Optional follow-up:** if `100%` support is still wanted, shadow-test `MorphEngine.py:2056, 2780–2783` (low-weight amplification / uncapped spike pullbacks) on top of `both`. Keep H9b frozen until owner approval.

## 5. Closed / Rejected (Do Not Revisit)

- **Exp A (`gorget_active_clearance`):** closed (`0/2/0`, `4.000039u`, `10` spk, `5` slider regressions).
- **Nonlinear / ARAP recovery:** stalled `1,875/4,837/465` (`4.458u`) and `801/2,034/194` (`4.303u`, `7,750` smears).
- **Non-rotation-invariant face bounds:** Gorget `--preserve-faces-at 7` (pen tris in 3 poses, `3,652` new smears); Cloak-main `--soft-geometry-at 8` (poke `0→82`, pen tris `678→2,116`).
- **Uncoupled seedless Gorget:** rejected by native export (`0.6237u` `DoubleMelon` drift); fixed via `preserve_group_offsets` (`2.38e-7u`).
- **Pass A shadow edits (`pass_a_20261222_043333_937`):** `cap_step` (`12→4u`) = no-op on all 6 shapes (`Chg=0`); `off` broke Nordic S2 (`PenT 4→236`) and didn't reduce Gorget/Cloak-main spikes (`37`/`35`). Keep Pass A on.
- **Earlier:** Steps 1–5 (`Step 3` RBF/authored, `Step 5` bounded screen), `P24–P46` local patches, `P22a`, `P19a–i` (`a_mat` attribution), `P17i`, `P21a–f` (`rest_tri_bleed` floor gate verified on `Cloak-upper`/`S2`; `Cloak-main` PlusOn arch visual proof). Details in `docs/WS5_RETARGETING_PLAN.md` & `docs/WS5_EXPERIMENT_HISTORY.md`.

## 6. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal/later first failure on `>=90%` of shapes · `>=30%` fewer shapes with confirmed pen/spikes · runtime `<=2×` · deterministic across 2 runs · report peak RSS (soft `1.5 GB`/worker) · owner visual sign-off.

## 7. Code Map

| Area | Files |
| --- | --- |
| Core & judge | `Converter.py`, `MorphEngine.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py` |
| Cache & screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py`, `tools/ws5_slider_pipeline.py`, `tools/ws5_show_failures.py` |
| Retargeting solve/trim | `tools/ws5_retarget_{clearance_start,contact_feasibility,geometry_repair,energy,energy_check,shared,feasibility}.py`, `tools/ws5_source_collar.py`, `tools/ws5_gorget_trim.py` |
| Retargeting audit/trace | `tools/ws5_retarget_{audit,trace,residual,neck_trace,preview}.py`, `tests/test_ws5_retarget_audit.py` |
| Armor/binding/native | `tools/ws5_{binding_audit,armor_edge_origins,transport_screen,native_distortion,spike_bounds,fallback_triage,bustier_edge_screen,joint_prestress,joint_spike,probe,native_correction,native_slider_shadow,preview_shadow,native_context}.py` |
| Shadow stress / scale | `tools/ws5_{preset_scale,pass_a,push_smooth,push_smooth_scale}_screen.py`, `tools/ws5_retarget_pipeline.py` |
| Earlier prototypes | `SolverV2.py`, `tools/ws5_{feasibility,slider_fit,rim_unlock,tucked_audit,floor_gate,floor_fit,stress_redistribution,stretch_cap,spike_relax,edge_relief,edge_replay,smear_refit,stress_trace}.py` |
