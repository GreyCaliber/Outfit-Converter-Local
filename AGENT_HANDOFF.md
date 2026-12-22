# DV Outfit Converter — Agent Handoff

**Checkpoint:** 2026-12-21 · **Branch:** `ws5/solver-v2-prototype` *(hist. `solver`)* · **Production:** **H9b** (`ac79f3`, `fp=5f532ce1a946`).
Links: [R1–R7 & invariants](Readme.md#4-hard-ground-rules--agent-discipline-r1r7) · [Execution Plan](DV%20Outfit%20Converter%20-%20Agent%20Execution%20Plan.md) · [Active Plan Tail](docs/WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference) · [WS5 History (grep only)](docs/WS5_EXPERIMENT_HISTORY.md).

## 1. Resume Here

- **Status:** Experiments A and B closed. The B trim control reproduced and the cached proposal was rejected. H9b stays in production.
- **Latest:** [Consolidated transfer trial closed as no-go](docs/WS5_EXPERIMENT_HISTORY.md#consolidated-transfer-trial). Nordic S2 retained the H9b fields. Gorget, Cloak-main and Blades T4 accepted zero recovery updates, and all three decoded audits failed. Keep H9b as the fallback and seedless trim as the Gorget visual benchmark. The next path is source-level triage and targeted Outfit Studio repairs. No visual check due.
- **Visibility reminder.** Imperial Light Cloak and Gorget overlap. Check the saved zaps before interpreting screenshots. For isolated Gorget views enable `Zap Cloak` and clear `Zap Gorget`. Reverse for isolated Cloak views. The owner re-enabled the cloak and both zaps were last observed off. Preserve owner choices.
- **Seedless benchmark (`gorget_seedless_trim`):** `.dv_bench/runs/ws5_retarget_auto/gorget_trim_extent/tip_532_0.3125.osd` (`sha256=da6736bea730052cf45012fab95056be21356fcf68eb5634130b21bfe2559eef`, preview `ws5_probe_20261221_021549_434_p14032`). `0` conf / `0` pen tris / `0` poke / `0` spikes on 27 native guards & 87 cached poses at `3.999902u`; `2,139` folds / `5,503` smears / `310` crushes vs H9b. Visual: collar clipping gone; tip `532–1317` shortened `3.741u → 2.585u`, still visibly pointed in Winter with outer-flap rippling despite `spike=0`.
- **Experiment A (`gorget_active_clearance`, no ARAP) — closed:** 8 full updates (`poke 1,826→0`, `757s`), final LP left `0` conf / `2` pen tris (`0.001475u`) / `0` poke, `4.000038971u` (`PlusOnBaphomet@1`), `10` spikes / `1,738` folds / `4,425` smears / `291` crushes vs H9b, `5` slider regressions. Skip recovery ARAP.
- **Movement-reference split (approved):** Downstream H9b patchers keep **H9b** (`3u` peak / `0.75u` RMS). Replacement recovery uses **coupled supported pre-stress** (incl. approved source-refit anchors); limits **pending paired canary calibration** (`travel_policy.passed=None`, fails closed; H9b travel always reported).
- **2026-12-21 code cleanup:** `ws5_retarget_clearance_start.py` now passes `replacement_start=fields if automatic else None` into `audit(...)` (emits `pending_canary_calibration`/`passed=None`). `ws5_gorget_trim.py` logs `objective_after` on the capped serialized `step`.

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
- **Latent caveats:** `checked_step` (`ws5_retarget_clearance_start.py:478`) allows `growth <= 2e-6` *per step* vs `np.maximum(length, cap)` (can accumulate past `4u`, e.g. `4.000039u` in Exp A). `ws5_source_collar.py` bypasses the pre-stress stretch limiter on edited collar rows. Standalone `ws5_retarget_audit.py --replacement` uses unmodified capture pre-stress, not source-refitted anchors.

## 4. Next Queue & Quick Commands

1. **Experiment B complete:** The trim control reproduced. The decoded proposal failed cached contact, spike, stretch, defect and slider gates.
2. **Freeze tip experiments.** Retain trim for visual comparisons. Review general multi-pose candidates for local area loss and distortion alongside hard safety and owner views. Keep source blockers separate.

**Astra review.** Keep H9b for release and retain seedless trim as the visual benchmark. The owner supplied six front views. See the [review and Sol assignment](docs/WS5_RETARGETING_PLAN.md#post-b-review-and-decision). The closed B run has no passing candidate to audit or preview.

```powershell
$report = Get-Content -Raw -LiteralPath '.dv_bench/runs/gorget_area_guard_20261222_005849_119/screening.json' | ConvertFrom-Json
$report | Select-Object status, reasons, candidate, @{Name='Area';Expression={$_.solver.decoded_area}} | ConvertTo-Json -Depth 6
```

## 5. Closed / Rejected (Do Not Revisit)

- **Exp A (`gorget_active_clearance`):** closed (`0/2/0`, `4.000039u`, `10` spk, `5` slider regressions).
- **Nonlinear / ARAP recovery:** stalled `1,875/4,837/465` (`4.458u`) and `801/2,034/194` (`4.303u`, `7,750` smears).
- **Non-rotation-invariant face bounds:** Gorget `--preserve-faces-at 7` (pen tris in 3 poses, `3,652` new smears); Cloak-main `--soft-geometry-at 8` (poke `0→82`, pen tris `678→2,116`).
- **Uncoupled seedless Gorget:** rejected by native export (`0.6237u` `DoubleMelon` drift); fixed via `preserve_group_offsets` (`2.38e-7u`).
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
| Earlier prototypes | `SolverV2.py`, `tools/ws5_{feasibility,slider_fit,rim_unlock,tucked_audit,floor_gate,floor_fit,stress_redistribution,stretch_cap,spike_relax,edge_relief,edge_replay,smear_refit,stress_trace}.py` |
