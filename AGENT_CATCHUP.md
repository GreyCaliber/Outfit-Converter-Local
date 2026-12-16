# DV Outfit Converter — AI Agent Catchup & Handover Briefing

_Updated: 2026-12-16T05:42:00-08:00_
_Audience: AI coding agent resuming this task._

---

## 1. Executive Summary & Active State

- **Current Goal:** Eliminate longstanding mesh spike and clipping failures across the WS4 canary pack (`Blades Armor`, `Steel Pauldron Armor`, `[BWY] Alternatives - Wench dress 4`, `Imperial Light Armor`, `Nordic Carved Armor`, `[Odd] Queen Marika's Dress`) without introducing **any regressions (`Reg: 0`)** on Compare v2 against the accepted baseline.
- **Accepted Comparator Baseline:**
  - **`ws4_h9b_cord_z_guard_20261215_132621_777_p13416`** (`fp=5f532ce1a946`, `Grouped: 35`, `Totals: Conf 2132 | Poke 3335 | Spikes 466 | Fold 2355 | Crush 247`, `1/35 clean`).
- **Current Active Hypothesis in Code:** **`H11b` (Skin-Clearance Outlier Smoothing Floor)**.
  - Implemented in `/MorphEngine.py` lines 1161–1164 (`_smooth_delta_outliers`).
  - Unit tests updated and passing in `/tests/test_morph_engine.py` (lines 136–225).
- **Environment Notice:** The AI Studio container runs headless Linux with standard Python (no `numpy`/`scipy`/`pynifly`). Always run Linux verification (`python3 -m py_compile ... && python3 -m unittest ...`), then output **one copy-paste ready Windows command** for the user to execute.

---

## 2. Hard Invariants & Rules (`R1`–`R7`, Gate `G6`)

1. **Gate G6 (Strict Single-Hypothesis Verification):**
   - Strictly **ONE isolated hypothesis** per canary run. Never bundle multi-hypothesis changes.
   - Any canary run showing `Reg > 0` on Compare v2 vs `ws4_h9b_cord_z_guard` **MUST BE REVERTED IMMEDIATELY**.
2. **Never edit `bench/Metrics.py` (`R3`):** The judge is independent and inviolable.
3. **Never import `bench/` or `Metrics.py` into `MorphEngine.py` or `Converter.py` (`R3`):** Keep solver completely decoupled from the benchmark.
4. **Never edit original mod files (`R6`):** All test runs operate in temporary isolated directories under `.dv_bench/runs/`.
5. **Keep `ENABLE_COARSE_STRETCH_FIX = False` (`Config.py`):** Golden check invariant.
6. **Stacking Model Invariant (Section 3 of Readme.md):** In-game presets are additive (`base + stack_scale * WW`); large slider values (`Breasts ~4.5` at 100% WW) are real and must never be clamped or disabled.

---

## 3. History of Recent WS4 Hypotheses & Key Findings

| Run Tag / Hypothesis | Verdict | Compare v2 vs H9b | Key Takeaway / Root Cause |
|---|---|---|---|
| **H9b** (`ws4_h9b_cord_z_guard`) | **ACCEPTED BASELINE** | `fp=5f532ce1a946` | Guarded Case 4 cord bridge; cleanly fixes `Abs 3 Upper` `v239` tear (`Reg: 0`). |
| **H10** (`ws4_h10_single_tube_smooth`) | REVERTED | `Better: 4 \| Reg: 26` | Gated `follow_couples` on single sliders and added un-restored smoothing; starved narrow straps and broke underside projection on 2-sided meshes. |
| **H12b** (`ws4_h12b_lps_retry`) | REVERTED | `Better: 0 \| Reg: 10` | Post-stress `_limit_pose_spikes` retry mutated shared sliders inside one pose, regressing other poses and intermediate `t` steps. |
| **H12c** (`ws4_h12c_guarded_lps`) | REVERTED | `Better: 0 \| Reg: 23` | Clipping-guarded `_limit_pose_spikes`; still caused severe cross-pose regressions. Mutating shared sliders in a single pose is an architectural dead end. |
| **H11** (`ws4_h11_outlier_inward_guard`) | REVERTED / REFINED | `Better: 3 \| Reg: 24`, Totals: `Conf -29`, `Poke -138`, `Spk -47` | Set `sd_floor = min(sd_orig, max(base_signed, 0.0))`. Greatly cut global clipping/pokes, but because `base_signed` is `0.8..3.5u` on loose plates (`T3`, `T4`, `Tas1`, `Tas2`, `Breastplate`), clamping at `base_signed` blocked outlier smoothing on loose plates, freezing spikes on 15+ shapes. |
| **H11b** (`h11b_skin_floor`) | **CURRENT / PENDING CANARY** | Ready to run | Refines floor to `skin_clear = min(base_signed, single_clearance)` for exterior verts (and `base_signed` for tucked). Prevents coarse curved vertices from collapsing into skin (`< 0.16u`) while letting hovering armor plates relax spikes freely. |

---

## 4. Active Code Implementation (H11b)

### `/MorphEngine.py` (lines 1161–1164 in `_smooth_delta_outliers`):
```python
            sd_orig = np.einsum("ij,ij->i", armor_verts + out - bound_pts, bound_norms)
            bs = binding["base_signed"]
            skin_clear = np.where(bs >= 0.0, np.minimum(bs, binding["single_clearance"]), bs)
            sd_floor = np.minimum(sd_orig, skin_clear)
```
- **Call site:** `MorphEngine.py` line 2591 (`conform_single_slider_delta` on new sliders).
- **Unit tests:** `/tests/test_morph_engine.py` (lines 136–225) tests:
  1. `test_smooth_delta_outliers_blocks_curved_coarse_inward_collapse`: coarse curved crest cannot be pulled below `single_clearance`.
  2. `test_smooth_delta_outliers_relaxes_hovering_plate_spike_below_base_signed`: hovering plate outlier relaxes below `base_signed` toward neighbors.
  3. `test_smooth_delta_outliers_allows_outward_spike_relaxation`: genuine transport spike relaxes.
  4. `test_smooth_delta_outliers_prevents_deeper_burial_of_tucked_vertex`: tucked vertex does not get pulled deeper.

---

## 5. Immediate Next Action for the Resuming Agent

Give the user the following single Windows command (or evaluate its output if the user has already run it):

```bat
py -3 -m unittest discover -s tests -v && py -3 tools\ws4_canary.py --tag h11b_skin_floor --baseline ws4_h9b_cord_z_guard_20261215_132621_777_p13416 --hypothesis "H11b: clamp _smooth_delta_outliers inward floor at single_clearance instead of base_signed to prevent skin burial without freezing hovering-plate spikes"
```

### Decision Tree Following the Canary Run:
- **Case 1: `Reg: 0` vs `ws4_h9b_cord_z_guard`:**
  - **KEEP H11b!** This locks in H11's substantial poke/spike reductions (`-138 Poke`, `-47 Spikes`) cleanly.
  - Advance to **Target 2** (`Steel Pauldron / Breastplate (Bouncy)`).
- **Case 2: `Reg > 0` (e.g., regressions remain on any canary shape):**
  - **REVERT H11b immediately** back to H9b (`git checkout` or restore H9b's `_smooth_delta_outliers` without `sd_floor`).
  - Move directly to **Target 2** or the **WS5 Constrained Solver (`SolverV2.py`)**.

---

## 6. Subsequent Targeted Steps (Roadmap)

### Target 2: `Steel Pauldron / Breastplate (Bouncy)` Spikes
- **Diagnostic Finding:** `Breastplate` already has **151 spikes (`max=15.2u` at `v391`/`v389`) in `0_PreStress` before stress calibration even runs**!
  - `v391` (-0.14, 7.54, 96.62) and `v389` (-0.04, 7.81, 96.76) sit in the center sternum/cleavage canyon.
  - Sliders like `Breasts`, `BreastsNewSH`, `DoubleMelon`, and `BreastGravity2` pull the cleavage canyon inward (`-Y`) while breast cups expand outward (`+Y`).
  - `apply_cleavage_corridor_bridge` Case 3 skips `Breastplate` because `cm_z.max() > 98.0` or `cm_z.max() - cm_z.min() > 4.5`.
  - Pass C `v437` (`+4.1u` on `PlusOnBaphomet`) is an acute corner bevel vertex next to heavily expanded cups.
- **Hypothesis H12d / H14:** Extend Case 3 cleavage bridge or add a pre-stress cleavage canyon relaxation on large cup plates.

### Target 3 & 4: Collar Tears & Butt-Cheek Pokes
- `Imperial Medium / Gorget` & `Blades / G1`: Neck rim cutoff at `z > z_max - 5.0` has a hard `can_push=False` boundary causing edge stretch tears.
- `Imperial Light / Skirt`: 112/150 back pokes on dense `1.73u` butt-cheek triangles under `PlusOnBaphomet`.

### WS5: Constrained-Solve Prototype (`SolverV2.py`, `Config.SOLVER_V2 = False`)
- If incremental single-slider/pass cascade heuristics reach a ceiling of diminishing returns or cross-pose regressions, `DV Outfit Converter - Agent Execution Plan.md:76-84` defines the WS5 architecture:
  - Flag-gated (`Config.SOLVER_V2 = False`).
  - Multi-pose constrained QP / alternating projection solver solving across sweep poses simultaneously.
