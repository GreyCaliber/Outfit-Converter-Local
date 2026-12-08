# DV Clipping Tooling: Technical Specification

**Status:** Active. Governs the referee/judge harness, benchmark pipeline, and conversion engine refinement.  
**Human Authority:** Decisions marked **[HUMAN]** are reserved for the project owner. Thresholds marked **TBD** are calibrated against data before locking.

---

## 1. System Map & Responsibilities

| File | Role | Key Components |
|---|---|---|
| `Config.py` | Tunables, tolerance knobs, stress presets | `PENETRATION_MARGIN` (0.46), `SINGLE_SLIDER_MARGIN` (0.06), `STRETCH_LIMIT_RATIO` (1.8), `ENABLE_COARSE_STRETCH_FIX` (False), `STRESS_PRESETS`. |
| `Converter.py` | Batch conversion orchestrator | Isolated workspaces (`_WorkOSPs`/`_done`), parallel worker scheduling, 2-round stress calibration loops, MO2 registration. |
| `MorphEngine.py` | 3D geometry & collision solver | `ReferenceSliderLibrary`, `MorphConformEngine` (4-NN/barycentric binding, pushout solver, cleavage bridges, midline X-clamp, rigid charms, stretch limiters). |
| `Metrics.py` | **Independent geometry judge** | Pure `numpy`/`scipy` (no engine/pynifly deps). Signed distance (confirmed vs suspect), rest-state oracle, chunked queries, spikes, distortion, reverse body poke. |
| `Report.py` | Fingerprinting & compare gates | Engine/config/input/judge SHA-256 fingerprinting, stable finding IDs, compact <=60-line summary & Compare v2 tables, `experiments.jsonl`. |
| `Bench.py` | Benchmark runner & CLI | Subcommands: `run` (isolated reconvert & score), `scan` (read-only score), `compare`, `accept` (TTY + `ACCEPT` confirmation), `add`, `prune`, `validate` (WP20), `golden` (L2 byte-identity checks). |
| `Tools.py` | Maintenance utilities | Subcommands: `clean-groups`, `reconvert`, `deploy-followers`, `slidersets`. |
| `Debug.py` | Diagnostics & manual probes | Per-outfit probes (`t3`, `shape`, `trace`, `visual`, `clamp`) and `shapes` (report-only distortion ranking). |
| `Common.py` | Lightweight shared helpers | XML/path parsing, last-run persistence. |

---

## 2. Hard Ground Rules

1. **R1 (No Silent Drift):** Changes to `MorphEngine.py`, `Converter.py`, or result-affecting `Config.py` values must produce byte-identical `.osd`/`.osp` output on the golden set (`py -3 Bench.py golden check`), unless a WP explicitly specifies a behavior change approved via Gate G6.
2. **R2 (Single Engine Writer):** `MorphEngine.py` and `Converter.py` are edited only when a WP explicitly targets solver behavior.
3. **R3 (Judge Isolation):** `Metrics.py` must never import `MorphEngine`, `Converter`, `Config`, or `pynifly`. It scores purely from geometry arrays.
4. **R4 (Referee Principle):** Claims of "improved" require a Compare v2 table showing non-regression on passing controls.
5. **R5 (Human Exclusivity):** Only the project owner can accept baselines, approve hard cases, or toggle behavior-changing flags.
6. **R6 (Read-Only Originals):** Never modify files inside original mod folders. All benchmark runs write strictly to isolated `.dv_bench/runs/<run_id>/` directories.
7. **R7 (Critical Invariants):** Keep intact normal-inversion guards, cleavage corridor bridges, midline X-clamps, extremity clamps, and rigid charm protections.

---

## 3. Judge & Scoring Definitions (Judge v1.1)

* **Signed Distance:** Positive outside the posed body surface along the body surface normal. Evaluated via row-chunked point-to-triangle projections (`chunk_size=4096`).
* **Rest-State Oracle:** Cloth vertices outside or on the body at rest (`signed_dist >= -0.05`) must stay outside when posed. Vertices already inside at rest (inner linings, tight straps) are excluded.
* **Confirmed vs. Suspect:**
  * *Confirmed:* Nearest candidate triangles agree on the penetration sign (`signed_dist < -0.001` with no opposing surface within tolerance).
  * *Suspect:* Competing candidate triangles disagree on sign (concave notches, armpits, cleavage crevice). Reported for review; gates evaluate confirmed.
* **Spike Metric (`spike_verts`, `spike_max_dev`):** A vertex $i$ with posed displacement $d_i$ is a spike if:
  1. $\text{dev}_i = \|d_i - \text{mean}_{j \in \mathcal{N}(i)} d_j\| \ge 3.0$ units, and
  2. At least 2 incident edges satisfy the stretched-edge rule (posed length $> 4.0$ and $> 3.0 \times \max(\text{rest}, 0.25)$).
* **Informational Only:** `stretch_edges` and `worst_edge_stretch` track global edge elongation across large morphs but do not trigger gates.
* **Helper Shapes:** Physics proxies matching `ignore_shape_patterns` (`coll_*`, `VirtualGround`) are stripped from scoring and preview builds.

---

## 4. Compare v2 Gates & Thresholds

A change between Baseline (A) and New Run (B) is classified per shape across all poses:

### 4.1 Significance Thresholds (Filter Drift from Real Regressions)
* **Clipping (confirmed / triangles):** Gated change only if $\Delta \ge \max(3, 5\%\text{ of baseline})$.
* **Depth (`pen_max`):** Gated change only if $\Delta \ge 0.25$ units.
* **Crush:** Gated change only if $\Delta \ge \max(2, 10\%\text{ of baseline})$.
* **Spikes:** **Zero-tolerance.** Any new spike vertex is an immediate regression.
* **Missing Shapes:** A shape present in baseline but missing in the new run is a regression (`MISS`).
* **Drift:** Metric changes smaller than significance thresholds are shown as `DRIFT`, never counted as regressions.

### 4.2 Pose Class Rules
1. **Permanent Presets (All standard stress poses):**
   * Must remain within outfit budget (target $\le 1\%$ confirmed contact vertices).
   * Zero new spikes allowed.
   * No significant worsening in clipping, depth, or crush.
2. **Temporary Presets (`DevourmentBelly`, `BVore`, `HyperBVore`):**
   * *Spikes:* None new versus baseline; none exceeding proxy cap ($\le 20.0$).
   * *Clipping Caps:* Loosely gated against 90th percentile ceilings:
     * `BVore`: depth $\le 5.0$, confirmed $\le 13\%$ of contact.
     * `HyperBVore`: depth $\le 5.0$, confirmed $\le 14\%$ of contact.
     * `DevourmentBelly`: depth $\le 20.0$, confirmed $\le 29\%$ of contact.
   * Ratchet: No worse than baseline by more than $\max(3\text{ verts}, 10\%)$ or $0.5$ depth.

---

## 5. Canaries & Starting Hard List

### Starting Hard List: **EMPTY**
*Queen Marika's Dress* was provisionally suspected as hard, but looks clean in BodySlide. It is assigned as a **validation canary** (WP20) rather than declared hard until visual ground-truth testing completes.

### Benchmark Canaries
| Class | Target Outfit / Shape | Focus Metric |
|---|---|---|
| Deep Clip | *Steel Pauldron Armor* / `Abs 7` | Depth ~14.8, Confirmed ~27% |
| Broad Shallow Clip | *Blades Armor* / `B2 Front` | Confirmed ~48%, Depth < 1.0 |
| Spike Canary | *Blades Armor* / `T1 Right` | Large edge elongation |
| Crush Canary | *farmclothes01* / `torso_0` | ~94 crushed triangles |
| Smear Canary | *wench 00CT77* / `WenchSkirtTrim` | ~45% smeared triangles |
| Coarse Strap | *Imperial Light Armor* / `T1-strap` | Low-poly bridging across sternum |
| Rigid Plate | *Nord Plate Armor* / `Abs 1` | Plate warping vs chest expansion |
| Judge Validation | *QueenMarika_Dress* | Disagreement: Judge flags, eye sees clean |
| Passing Controls | *Nord Plate Armor* / `T1 buckles`, `T2 buttons`, `T3 plate left` | Must stay 100% clean |

---

## 6. Work Package Status & Roadmap

### Completed Work Packages
* [x] **WP0: Drift Cleanup:** Repointed missing cleavage functions, updated invariant docs.
* [x] **WP1: Metrics Judge:** Implemented `Metrics.py` (pure numpy/scipy, rest oracle, contact denominator).
* [x] **WP2: Fingerprint & Reports:** SHA-256 state tracking, stable finding IDs, <=60-line reports.
* [x] **WP3–WP5: Benchmark Runner & Suite:** `Bench.py` run/scan/compare, process-isolated runs, preview generator.
* [x] **WP13: Spike Metric v1.1:** Independent neighbour-deviation + incident edge rule.
* [x] **WP14: Compare v2:** Per-pose ratchet, significance thresholds, temporary caps, mesh grouping.
* [x] **WP15: Chunked Queries:** Memory capped in signed-distance queries.
* [x] **WP16: Safety & Isolation:** Opt-in preview, TTY confirmation on `accept`, PID-unique run IDs.
* [x] **WP17: Golden Hash Harness:** `Bench.py golden` byte-identity verification and determinism checks.
* [x] **WP19: Helper Shape Exclusion:** Auto-filtering of `coll_*` and `VirtualGround`.

### Active & Remaining Work Packages

#### WP20: Judge Validation Against Visual Inspection (ACTIVE)
* **Goal:** Resolve disagreements where BodySlide looks clean but the judge reports clipping (e.g. *Queen Marika's Dress*).
* **Deliverables:** `Bench.py validate` against `.dv_bench/visual_labels.json`. Diagnose (a) preset weight mismatch, (b) NIF transform/loader discrepancies, or (c) invisible shallow contact (`depth <= 0.15`) and inner linings.
* **Gate G9 [HUMAN]:** Sign off on any visibility floor or lining exclusions before threshold tuning.

#### WP18: Geometric Investigations (ANALYSIS ONLY)
1. **Coarse-Stretch Limiter Side Effects:** Trace why `ENABLE_COARSE_STRETCH_FIX = True` caused clipping regressions on curved shapes (*Blades Breastplate*, *Steel Pauldron T7*). Design a curvature-aware or per-outfit trigger.
2. **~14-Unit `chest_back` Clusters:** Investigate why *Imperial Light Abs* and *Steel Pauldron Abs 7/5/3* show massive back penetration in `HyperPlus` (verify whether back cloth binds to torso wall or solver intentionally skips back-wall push).

#### WP6: Solver Exclusion Hook (ENGINE)
* Add a read-only method on `MorphConformEngine` returning per-vertex exclusion reason codes (`can_push` false, `near_extremity`, `not_active_region`, knot/ribbon masks, normal mismatch).
* Output reason histograms in reports to explain *why* residual clips were skipped.

#### WP7: Forced-Fix Trial & Budget Feasibility
* Trial forced pushout on residual clusters with distortion caps lifted; classify clusters as "fixable cheaply" vs. "genuine compromise".
* Generate `queue.md` ranking outfits by excess over budget multiplied by visibility.

#### WP8: Sensitivity Analysis & Tuner (`Sweep.py`)
* One-at-a-time sensitivity sweeps over `PENETRATION_MARGIN`, `SINGLE_SLIDER_MARGIN`, `STRESS_SMOOTH_*`, `STRESS_FEATHER_*`, `STRETCH_LIMIT_RATIO`.
* Robust optimization targeting permanent presets without overfitting. Output trade-off curves for human decision.

#### WP9: Per-Outfit Overrides
* Allow targeted overrides (e.g., custom stretch ratios or knot tolerances) for verified hard outfits.

#### WP10: Convergence Loop & Last-Resort Pass (BEHAVIOR CHANGE)
* Optional multi-pass relaxation loop and oracle-guided cleanup for curved dress clipping. Default off; requires Gate G4.

#### WP11: Synthetic Collision Harness
* Array-only constructor for `ReferenceSliderLibrary` (sphere body + expanding shell) to test generic collision without game NIF assets.

#### WP12: Documentation & Context Pack
* Maintain `Readme.md` and concise reference guides.

---

## 7. Human Gates

| Gate | Decision Required |
|---|---|
| **G1** | Confirm final budget percentages and depth caps after library scan. |
| **G2** | Accept a run as the official baseline (`py -3 Bench.py accept latest --human-confirm`). |
| **G3** | Add or remove entries from the official Hard List. |
| **G4** | Enable the WP10 last-resort pass by default. |
| **G5** | Approve per-outfit override configurations (WP9). |
| **G6** | Approve any code change that alters golden conversion hashes. |
| **G7** | Set `ENABLE_COARSE_STRETCH_FIX` default (confirmed: **False**). |
| **G8** | Set preview mod refresh behavior (confirmed: **Opt-in via `--preview`**). |
| **G9** | Sign off on Compare v2 thresholds and judge visibility adjustments following WP20 validation. |