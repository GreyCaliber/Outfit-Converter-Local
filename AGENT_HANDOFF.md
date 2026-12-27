# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-27 · **Branch:** `ws5/solver-v2-prototype` *(hist. `solver`)*
**Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`; Judge `1.4` native baseline `20261223_041828_910_p33932`, `fp=40e79053e92f`, `judge=fe7505`)
**Working experimental baseline:** **L7** (opt-in Path B1 `ws5_path_b_20261227_063506_235_p32856`)
**Pinned comparator:** **C4b** (`20261225_184826_288_p24356`, `fp=f97de7ce9da5`, `cfg=383964`, `judge=1.4[fast:active](2ca09a)`; Path B archive `20261225_212112_236_p34872`, `fp=5462c2ed5574`, `eng=1.0(659aa8)`, `judge=1.4[fast:active](e1d88c)`)

Links: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Owner Review & Path B](docs/WS5_OWNER_REVIEW.md#experimental-baseline-decision) · [Active Plan Tail](docs/WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference) · [WS5 History (grep only)](docs/WS5_EXPERIMENT_HISTORY.md)

## 1. Resume Here

- **Imperial Light distortion (2026-12-27):** Retain L7. [A3–A6 and spike bounds](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-corner-distortion-2026-12-27) isolate severe short-edge stretch during Plus calibration. At full Winter the first Plus spike limiter takes the highest-ratio edge from 4.00 to 12.49u. Vetoing limiter edits shortened that edge but worsened the opposite corner, folds and fitting contact. [A7/A8](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-paired-limiter-2026-12-27) reduced both corner lengths with paired Winter and Plus correction but lost fitting contact and increased folds and ramp spikes. No promotion. Owner supplied zero-slider reference. Installed DV Bench Preview differs from B1. [A1/A2](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-attachment-screen-2026-12-27) · [paired trace](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-paired-stage-trace-2026-12-27)
- **L7 experimental baseline (2026-12-27):** Replaces C4b on `ws5/solver-v2-prototype` after owner reported no meaningful difference across the four BodySlide comparisons. Keep C4b as comparator, L5 frozen, and L8 archived.
  - **Path B1** (`ws5_path_b_20261227_063506_235_p32856`): `49/49` verified disk/pose/protected-block parity, `0` fallbacks, `0` solver failures, `0` new confirmed clips vs pre-ASC. Both `Cloak-upper` shapes excluded `SternumHeight` and `7B Lower` (matched C4b delta hashes). Peak RSS `1,637,515,264` bytes exceeds the strict `1.5 GB` gate (first crossed on `Nord Plate B1`).
  - **Path B3** (`ws5_path_b3_20261227_071254_544_p35660`): Verified baseline parity on `Steel` and `Nordic T3`. Keep both upstream switches on (`ENABLE_STRESS_DIR_M_SMOOTH=True`, `ENABLE_COARSE_STRETCH_FIX=True`).
  - **Fit check closed:** No Nordic border failures (`4` distance ties, `1` shallow `BVore` crossing; hold F1). Steel Winter's `0.25u` panel shift failed the no-new-clip criterion. ([details](docs/WS5_EXPERIMENT_HISTORY.md#f1-witnesses-and-steel-panel-check))
- **C4b milestone summary (2026-12-25, archived comparator):** `ENABLE_COARSE_STRETCH_FIX=True`, `ENABLE_STRESS_DIR_M_SMOOTH=True` (`4/6/0.45`), `ENABLE_ACTIVE_SET_CLEAR=True`, `ACTIVE_SET_CLEAR_MAX_ROUNDS=2`. Verified deterministic vs `20261225_024616_083_p23948` (`Same: 49 | Drift: 0`). Matched `fast:active` vs H9b (`20261223_041828_910_p33932`): `Conf 1,894→1,848 (-2.4%)`, `Poke 4,874→4,737 (-2.8%)`, `Spk 536→339 (-36.8%)`, `Fold 3,011→1,979 (-34.3%)`, `Crsh 358→384 (+7.3%)`, `Better: 9 | Same: 2 | Drift: 2 | Mixed: 36 | Worse: 0`. Full Dec 22–25 shadow/canary history (preset-scale, Pass A, pushout smoothing, `dir_m`, Canaries #1–#4b, `T1-strap`, `pre_rigid`, Stage 4) is archived in [WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md).
- **Context notes:**
  - Owner uses **Dynamic Clipping Fix SKSE** (Nexus `202893`) for minor skin clipping; BodySlide `Fix Clipping` is always off (`0`). Baked spikes and H9b overcorrections are the active focus.
  - **Imperial Light visibility:** Cloak and Gorget overlap — check saved zaps before interpreting screenshots (last observed both off; preserve owner choices).
  - **Legacy baseline warning:** `.dv_bench/baselines/fast.json` still points to legacy Judge `1.2` (`in=c1150c`); ignore automatic `Baseline` warnings until owner runs `accept`.

## 2. Shape Status (Historical `f77997` Captures)

| Shape | Active `f77997` Capture | Best Result & Blocker | Next |
| --- | --- | --- | --- |
| **Gorget** | `ws5_probe_20261220_004511_939_p34188` | `gorget_seedless_trim`: `0/0/0` contact, `0` spk, `3.999902u`; travel `4.317/0.929u` (start), `8.011/1.049u` (H9b). *(P18j preview `ws5_probe_20261220_173507_694_p20008`: `0` contact/spk, `3.998820u`.)* Winter tip + rippling remain. | 1/256 passed native checks; tip-only keeps a visible point. |
| **Cloak-main** | `ws5_probe_20261220_004318_654_p10968` | `cloak_source_recovery`: `165` conf / `678` pen tris / `0` poke / `4.001243u` (neck `190→5`). `333` non-floor pen tris = `132` locked + `12` unsupported + `189` editable. | Deferred until Gorget review; keep locked/unsupported hits separate. |
| **Blades T4** | `ws5_probe_20261220_051916_767_p34260` | Authored inputs recreate `875` over-limit edge occurrences. | H9b fallback; separate source decision. |
| **Steel Breastplate** | `ws5_probe_20261220_052814_726_p29940` | Authored inputs recreate `861` over-limit edge occurrences. | H9b fallback; separate source decision. |
| **Cloak-upper** | `ws5_probe_20261220_053753_634_p36420` | `P21b-locked`: `27/27` byte-identical to H9b (`non_floor=0`). | H9b control. |
| **Nordic Carved S2** | `ws5_probe_20261220_004701_929_p13688` | `P21b-locked`: `27/27` byte-identical to H9b (`non_floor=0`). | H9b control. |

Pass `--verify-zaps` on cached runs. Earlier `20261218`/`20261219` capture IDs are in [WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md).

## 3. Rules & Latent Notes

- **Hard rules:** Judge `1.4` frozen (`bench/Metrics.py`); preserve raw signed stacked OBody + WW weights (incl. `>1.0`); respect locks, Tier 3 isolation (`BVoreL/R`), per-shape H9b fallback. Native + owner visual review required (`spike_verts=0` missed the Winter needle).
- **Hashes:** Windows `engine_hash` `f77997` (post-Foundation-Batch); production H9b `ac79f3` (`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`).
- **Caveats:**
  - `Config.py` / `MorphEngine.py` retain three closed polish flags at off/default values (`ENABLE_DIR_M_MAG_CAP=False`, `ENABLE_COARSE_PASS_C_NORMAL_PROJ=False`, `ACTIVE_SET_CLEAR_MAX_ROUNDS=2`).
  - `stretch_envelope(length, cap, initial_envelope)` in `ws5_retarget_clearance_start.py` fixes cumulative `2e-6` drift.
  - `ws5_source_collar.py` bypasses pre-stress stretch limiting on edited collar rows; standalone `ws5_retarget_audit.py --replacement` uses unmodified capture pre-stress.
  - Movement-reference split (approved): H9b patchers keep H9b (`3u` peak / `0.75u` RMS); replacement recovery uses coupled supported pre-stress (`travel_policy.passed=None`, fails closed pending paired canary calibration).

## 4. Next Queue

1. **Immediate research priority — Imperial Light attachment distortion:** [A9/A10](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-bounded-pairs-2026-12-27) retained crossings but worsened folds and clipping. Keep L7. [Paired diagnostic](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-neighbor-and-join-trace) found all 58 A10 added fold occurrences outside paired vertices and their immediate neighbors. [A11–A13](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-cross-pose-guards-and-routing) rejected cross-pose damping, veto and routing. All lost both full Winter crossing sets. [A14–A16](docs/WS5_EXPERIMENT_HISTORY.md#imperial-light-plus-conform) shortened corners during Plus conform but stress stretched them again. Reject all. Next split first Plus calibration into pushout and limiter for A16 vs L7, identifying where confirmed clips and folds first diverge. Keep all guards.
2. **Production adoption requirements (before promoting L7):** Peak RSS `<1.5 GB`/worker (`1,637.5 MB` observed in B1 — test cache lifetime between independent OSPs before changing solver behavior), two-run determinism, runtime `<=2×` H9b, in-game smoke tests, and owner approval. Keep H9b on `main`, Judge `1.4` frozen, no merge or golden re-record.
3. **Parked:** Path C, E1, fit (F1), smear, Blades clearance tuning, L8 follow-up.

Visual references: [12 cached + 4 native comparisons](docs/images/ws5-owner-review/README.md) · [Path B1/B3 details](docs/WS5_OWNER_REVIEW.md#path-b1b3-results). Historical C4b/C4c/C4d reproduction commands are archived in [WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md#c4bc4cc4d-reproduction-commands).

## 5. Closed / Rejected (Do Not Revisit)

- **Gorget Exp A (`gorget_active_clearance`):** `0/2/0`, `4.000039u`, `10` spk, `5` slider regressions.
- **Gorget Exp B (`gorget_restoration`):** cached proposal rejected (`docs/archive/WS5_EXPERIMENT_B.md`).
- **Nonlinear / ARAP recovery & consolidated transfer trial:** stalled / selected iter 0 on all 3 active shapes.
- **Non-rotation-invariant face bounds & uncoupled seedless Gorget:** regressed contacts/smears or native `DoubleMelon` drift.
- **Pass A shadow edits & non-smoothing spike guards (`lwcap`, `outl`, `spkpl`):** no-op or regressed Steel/Nordic.
- **Canary #3 (`3/3/0.35`) & `T1-strap` rebinding:** regressed spikes/folds/poke vs Canary #2 (`4/6/0.45`) without fixing Winter strap float; bone-aware binding (`G`) closed `7/7`.
- **Canary #4 (unguarded `ActiveSetClear`, `20261224_063649_949_p27740`):** `Fold +62.5%`, `Crsh +36.4%` at `@1`; superseded by guarded **C4b**.
- **2026-12-25 polish trials (reverted):** `ENABLE_DIR_M_MAG_CAP=True` (`Spk +9`), `ENABLE_COARSE_PASS_C_NORMAL_PROJ=True` (`Poke +154`), `ACTIVE_SET_CLEAR_MAX_ROUNDS=4` (all 5 totals worse, sweep `1/49`).
- **C4c / C4d (`2026-12-25`):** `21` regressions each vs C4b.
- **Feather modes `dm_of`/`dm_nf`/`bl_of`, `pre_rigid*` on Steel, `P17–P46` earlier patches, Path B3 switch disables, F1 / Steel `0.25u` panel shift:** all rejected or parked; see [WS5_EXPERIMENT_HISTORY.md](docs/WS5_EXPERIMENT_HISTORY.md).

## 6. Adoption Gates (Owner Decides)

Zero passing-control or Tier 1 regressions · equal/later first failure on `>=90%` of shapes · `>=30%` fewer shapes with confirmed pen/spikes · runtime `<=2×` · deterministic across 2 runs · peak RSS `<1.5 GB`/worker · owner visual sign-off.

## 7. Code Map

| Area | Files |
| --- | --- |
| Core & judge | `Converter.py`, `MorphEngine.py`, `ActiveSetClear.py`, `Config.py`, `bench/Metrics.py`, `bench/Bench.py`, `bench/Report.py`, `tests/test_active_set_clear.py`, `tests/test_reporting.py` |
| Active WS5 (L7 / Path B) | `tools/ws5_path_b.py`, `tools/ws5_l7.py`, `tools/ws5_qp_panel.py`, `tools/ws5_qp_b1.py`, `tools/ws5_qp_safe_b1.py`, `tools/ws5_attachment.py`, `tools/ws5_join_trace.py` |
| Cache & screening | `tools/ws5_replay_cache.py`, `tools/ws5_cached.py`, `tools/ws5_slider_pipeline.py`, `tools/ws5_show_failures.py` |
| Retargeting & audit | `tools/ws5_retarget_*.py`, `tools/ws5_source_collar.py`, `tools/ws5_gorget_trim.py`, `tests/test_ws5_retarget_audit.py` |
| Earlier diagnostics / prototypes | `SolverV2.py`, `tools/ws5_*_screen.py`, `tools/ws5_native*.py`, `tools/ws5_binding_audit.py`, `tools/ws5_tucked_audit.py` |
