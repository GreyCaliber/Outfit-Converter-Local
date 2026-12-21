# DV Outfit Converter: Agent Execution Plan

Audience: AI agent · Owner: human maintainer. Checkpoint: [AGENT_HANDOFF.md](AGENT_HANDOFF.md). `Readme.md` wins on any conflict.

## 0. Protocol
- Prefer direct commits on `ws5/solver-v2-prototype` *(hist. `solver`)*; never merge to `main` or alter baselines without approval. Manual edits use verbatim `Replace:`/`With:` blocks with no `...` omissions.
- Execute `WS0`–`WS7` in order. Log milestone/native runs to `.dv_bench\experiments.jsonl` via `Report.append_experiment`; fast `ws5_cached_*` screens go in `docs/WS5_EXPERIMENT_HISTORY.md`. Never delete history.
- Verbose logs to files (`probe.json`, `screening.json`, `conversion.log`); compact console summaries only. No default OBJ exports (`--export-obj` opt-in). Report runtime (flag `>10%` overhead).
- **Canaries:** `Blades` (`B1`, `G1`, `Tas1`, `T4`), `Steel Pauldron / Breastplate (Bouncy)`, `Wench dress 4` (`WenchChest`, `WenchSkirtTrans`), `Imperial Light` (`T1-strap`, `Skirt`, `Gorget`, `Cloak-main`), `Nordic Carved`, `Queen Marika's Dress` (clean control).

## 1. Goals & Locked Owner Decisions
1. Match Judge / Compare v2 to human visual observation (`body_poke`, collar tears).
2. Gate continuous WW sweep (`base + t*WW`, `t=0.0..1.0`, `0.1` steps) on `BustierXL` (Tier 1) and `PlusOnBaphomet` (Tier 2).
3. Evaluate flag-gated `SolverV2` (`WS5`) against H9b (`WS4`).

**Locked Decisions:**
1. **WW Gate:** `0%–100%` (`0.1` steps) on both stacked bases is hard pass/fail. Slider weights `>1.0` are real and never clamped. Clean at `100%` beats tight at `~70%` (~90% of conflicts; owner decides edge cases). `WWOnly` is diagnostic only.
2. **Baseline:** Owner re-accepts baseline after `WS1`; legacy stays as comparator. Until then, no-worse-than uses the better of accepted baseline and `WS0`.
3. **Clipping:** `WS3` `fixable` shapes (default) must be clean in Tiers 1–2; `mesh-limited` held to no-worse-than-reference. Owner owns Hard List (`G3`).
4. **Budget:** `WS5` runtime `<=2×` current solver; peak RSS soft target `1.5 GB`/worker (report peak RSS).
5. **BVore (`WS7`):** 2 stages, `BVoreL`/`BVoreR` only, caps depth `5.0` and `13%` contact verts.

## 2. Workstreams

### WS0–WS3 (COMPLETED)
- **WS0:** Audited baseline, preset weights, invariants; `ENABLE_COARSE_STRETCH_FIX = False`; golden passed.
- **WS1 (Judge `1.4`):** Adaptive triangle sampling (`<=1.5u`), `compute_folds` (`min_dev=0.75`), `_body_poke_mask` (`overhang_dz=8.0`), `outer_cloth_verts`, Compare v2 gates (`Poke`, `OvHg`, `Fold`, `worst_edge_stretch`). Pre-`1.4` baseline: `ClipAgree 11/18 | DistortAgree 11/18` (`20261212_205018_645_p1296`, `fp=b568098ab2df`).
- **WS2:** `Bench.py sweep` deterministic across `0.0..1.0` (`sweep_20261212_214958_812_p24760`, `582.2s`, `fp=bfe5bcaff704`).
- **WS3:** `tools\ceiling.py` (`ws3_ceiling_20261213_194756`, `742.3s`, `47` shapes, `fp=ac728dbc1a25`): `4` fixable, `10` mesh-limited, `33` needs-geometry.

### WS4. Phase 4 Completion (CLOSED — REMAINING ITEMS DEFERRED TO WS5)
- **Landed (`H9b`, `ac79f3`, `fp=5f532ce1a946`):** Removed duplicate Pass C loop (`ws4_h0`), added `inv_n` guard, restricted Case 2 `ramp_m` to front torso (`armor_verts[:,1]>=1.5`, `ws4_h8_ramp_front`), guarded Case 4 `cord_m` (`is_rib or (isl_size<=160 and max(rz_full)>=92.5)`, `ws4_h9b_cord_z_guard`).
- **Reverted/rejected:** `H1–H5`, `H7`, `H9`, `H10`, `H11` (`Reg: 24`), `H11b` (isolated skin-floor on H9b spike limiter, `ws4_h11b_isolated_verified_20261216_110321_779_p3572`, `23/35` regressed, archived on `ws4/isolate-h11b-skin-floor`), `H12/H12b/H12c` (post-stress LPS retries regressed intermediate/orthogonal poses).
- **Deferred (2026-12-16):** `H12` (Case 3 cleavage bridge height limit & Pass C `v437` corner spike), `H13` (collar rim smoothing). Pass T stacking, pre-stress Breastplate spikes, `Tas 1 back` oversmoothing, and Skirt back-pokes are recorded in `docs/WS5_EXPERIMENT_HISTORY.md`.
- **Baseline:** `ws4_h9b_cord_z_guard_20261215_132621_777_p13416`.

### WS5. Constrained-Solve Prototype (`SolverV2.py`, planned `SOLVER_V2 = False`) (IN PROGRESS)
- **Stage A1:** Isolated `SolverV2.py` multi-pose QP projection with editable masks, `<=2u` norm caps, tucked rule, deterministic bounded sweeps (synthetic checks pass; not asset validation).
- **Stage A2 (active):** Six `f77997` replay caches verified. `P18j` proved downstream clearance (`27/27` native shadow, PlusOn fixed; Winter inherited H9b stretch). See [AGENT_HANDOFF.md](AGENT_HANDOFF.md) for current metrics.
- **Current checkpoint (2026-12-21):** `gorget_seedless_trim` is the verified seedless Gorget benchmark (`0` contact/spikes on 27 native guards & 87 cached poses, `3.999902u`; visible Winter lower-left tip point + rippling remain). Exp A (`gorget_active_clearance`) closed (`0/2/0`, `4.000039u`, `10` spk vs H9b). Cloak-main `cloak_source_recovery` deferred (`165/678/0`, `4.001243u`; `132` locked + `12` unsupported non-floor pen tris). Travel reference split approved (replacement limits await paired canary calibration). **H9b stays in production.**
- **Next decision:** Run **Experiment B** once from `tip_532_0.3125.osd` (general recurring-defect ranking, rotation-invariant ARAP + bending, clean-neighbor preservation, shared supported coefficients, exact nonlinear rejection). Stop after B for owner native/visual review or rewrite vs. H9b fallback. See [active plan](docs/WS5_RETARGETING_PLAN.md#active-clearance-control-and-approved-travel-reference).

#### Remaining WS5 stages
| Stage | Status / Deliverable |
| --- | --- |
| **P19 stress redistribution** | Closed (`P19a–i` attribution; H9b retained). |
| **P17 upstream feasibility** | `P17i` sample failures documented; armor on separate authored-source track. |
| **P18 pipeline** | `P18-pipeline` cached entry point & `4.0u` ceiling check implemented. |
| **P16c matched-sample diag** | Optional/advisory matched sample depths alongside Judge `1.4`. |
| **P20 cross-outfit & pack** | Open. Steel, Blades, Gorget, Cloak-main, Queen Marika, + WS3 `fixable` shape before pack sweep. |
| **Production decision** | Pending pack evidence + owner approval (global, per-shape fallback, or retain H9b). |

**Design safeguards (if adopted):** Flag-gated (`Config.SOLVER_V2 = False`); reuse `MorphEngine` binding/transport/topology/charms/knots/seam sync/`osd_ops`; per-shape fallback; restrict active sliders/near-violation verts (2-ring) or ADMM outer loop; tucked rule (`rest_sd < -0.05` vs `binding["target_clearance"]`); preserve charms, rims, seams, knots, midline X-clamp (inward exempt), `apply_cleavage_corridor_bridge`, `_get_tube_couples`; deterministic.
**Adoption gates (owner decides):** Zero passing-control/Tier 1 regressions · equal/later first-failure `t` on `>=90%` shapes · `>=30%` fewer shapes with confirmed pen/spike · `<=2×` runtime · peak RSS reported (`1.5 GB` soft) · deterministic across 2 runs · owner visual sign-off.

### WS6. Housekeeping (Separate Low-Risk PRs, Golden-Identical)
1. Move Python from `AblatePack.bat` to `tools\ablate.py` (fix stale labels).
2. Add rolling `.dv_bench\status.md` auto-updated by `Bench.py`/`Report.py`.
3. Fix `Common.clean_path_arg` for drive roots (`D:\`).
4. Add gitignored `Config_local.py` for machine paths; strip absolute paths from `Config.py`.
5. Default `DEBUG_SPIKE_DIAG = False`.
6. Verify `.gitignore` covers `.dv_bench/ablate_latest.txt` and narrows `*.obj` if needed.
7. Profile with stress ON in `DV Tools.bat` mode 3.
8. `Readme.md` sync (done; golden check still required for code changes).

### WS7. `BVore` on a Base Preset (2 Stages, Low Priority)
1. Report-only (`BVoreOnWinter` at `0.0`, `0.35`, `0.7` WW vs `5.0` / `13%` caps).
2. If real clipping & owner approves: calibrate `BVoreL`/`BVoreR` only; bit-identical other sliders, zero Tier 1–2 regressions.

## 3. Decision Gate (`WS4` vs. `WS5`)
Compare `WS4` vs `SolverV2` in `.dv_bench\notes\decision.md` (sweep-clean, `Conf`, `body_poke`, `Spk`, `Crsh`, `MaxD`, runtime, RSS, `WS3` `mesh-limited` share). Recommend global, per-class fallback, or keep H9b. Owner decides.

**Stop and ask owner if:** acceptance criteria conflict, edit touches `MorphEngine.py`/`Converter.py` outside `WS4`/`WS5`, golden output changes unapproved, visual labels needed, result contradicts `R7`/BodySlide visuals, or a fix needs a coordinate/shape-name special case.
