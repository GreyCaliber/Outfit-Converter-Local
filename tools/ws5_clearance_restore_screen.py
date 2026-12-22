"""Test clearance-safe smoothing restore variants on top of int_s.

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Preserves all prior shadow scripts untouched. Builds every arm directly from
MorphEngine._compute_pushout_vector source with exact single-hit checks,
uses the int_s smoothing config (4/6/0.45 | 2/2) + ENABLE_COARSE_STRETCH_FIX,
and verifies bitwise H9b control parity before scoring at 100% and 90%.

Arms (all use feather_incl + int_s + coarse_stretch):
  - int_s: baseline (no_restore in loop, unguarded feather_incl post-loop)
  - dir_m: in-loop smooth-direction magnitude restore (0.0u slack, non-outlier)
  - slk_5: in-loop smooth-direction magnitude restore (0.50u slack, non-outlier)
  - bl_50: in-loop 50% blend toward pinned (non-outlier)
  - dir_f: both in-loop AND post-loop feather smooth-direction restore (0.0u slack)
"""
import argparse
import copy
import inspect
import io
import json
import textwrap
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import ws5_native_context as context
import ws5_pass_a_screen as base
import ws5_preset_scale_screen as scale_screen
import ws5_quality_review as quality
import ws5_upstream


INT_S_CONFIG = {
    "STRESS_SMOOTH_HOPS": 4,
    "STRESS_SMOOTH_ITERS": 6,
    "STRESS_SMOOTH_FACTOR": 0.45,
    "STRESS_FEATHER_HOPS": 2,
    "STRESS_FEATHER_ITERS": 2,
}

# Indentation matches textwrap.dedent(inspect.getsource(_compute_pushout_vector)),
# which strips the 4-space class-method indent.
OLD_RESTORE_COND = "                restore = new_proj < old_mag"
NEW_NO_RESTORE_COND = "                restore = np.zeros_like(new_proj, dtype=bool)"
NEW_SLK5_RESTORE_COND = "                restore = new_proj < (old_mag - 0.50)"

OLD_RESTORE_ASSIGN = (
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    smoothed[a_idx] = pinned[restore]"
)
NEW_DIR_M_ASSIGN = (
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    smoothed[a_idx] = smoothed[a_idx] + (old_mag[restore] - new_proj[restore])[:, None] * p_dirs[restore]"
)
NEW_SLK5_ASSIGN = (
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    smoothed[a_idx] = smoothed[a_idx] + ((old_mag[restore] - 0.50) - new_proj[restore])[:, None] * p_dirs[restore]"
)
NEW_BL50_ASSIGN = (
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    smoothed[a_idx] = 0.5 * pinned[restore] + 0.5 * smoothed[a_idx]"
)

OLD_FEATHER = (
    "        feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)"
)
NEW_FEATHER_INCL = (
    "        feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)"
)

OLD_FEATHER_BLOCK = (
    "        feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            total_push = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)"
)
NEW_FEATHER_DIR_BLOCK = (
    "        feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            f_pre = total_push\n"
    "            f_adj = adjusted_mask & (~knot_mask) if knot_mask is not None else adjusted_mask\n"
    "            f_pinned = f_pre[f_adj].copy()\n"
    "            total_push = smooth_deltas_cohesive(f_pre, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "            if np.any(f_adj):\n"
    "                fp_dirs = normalize_rows(f_pinned)\n"
    "                f_old_mag = np.linalg.norm(f_pinned, axis=1)\n"
    "                f_new_proj = np.einsum(\"ij,ij->i\", total_push[f_adj], fp_dirs)\n"
    "                f_restore = f_new_proj < f_old_mag\n"
    "                if topo.get(\"adj_norm\") is not None:\n"
    "                    f_has_nbr = topo[\"deg\"][f_adj] > 0\n"
    "                    f_nb_mean = (topo[\"adj_norm\"] @ f_pre)[f_adj]\n"
    "                    f_dev = np.linalg.norm(f_pinned - f_nb_mean, axis=1)\n"
    "                    f_nb_mag = np.linalg.norm(f_nb_mean, axis=1)\n"
    "                    f_avg_e = topo[\"avg_edge_len\"][f_adj]\n"
    "                    f_outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * f_avg_e))\n"
    "                    f_dir_thresh = np.maximum(3.00, 2.00 * f_avg_e)\n"
    "                    f_is_outlier = f_has_nbr & (f_dev > f_outlier_thresh) & ((f_old_mag > f_nb_mag + 1.50) | (f_dev > f_dir_thresh))\n"
    "                    f_restore &= (~f_is_outlier)\n"
    "                if np.any(f_restore):\n"
    "                    f_idx = np.where(f_adj)[0][f_restore]\n"
    "                    total_push[f_idx] = total_push[f_idx] + (f_old_mag[f_restore] - f_new_proj[f_restore])[:, None] * fp_dirs[f_restore]"
)

PATCHES = {
    "int_s": (
        (OLD_RESTORE_COND, NEW_NO_RESTORE_COND),
        (OLD_FEATHER, NEW_FEATHER_INCL),
    ),
    "dir_m": (
        (OLD_RESTORE_ASSIGN, NEW_DIR_M_ASSIGN),
        (OLD_FEATHER, NEW_FEATHER_INCL),
    ),
    "slk_5": (
        (OLD_RESTORE_COND, NEW_SLK5_RESTORE_COND),
        (OLD_RESTORE_ASSIGN, NEW_SLK5_ASSIGN),
        (OLD_FEATHER, NEW_FEATHER_INCL),
    ),
    "bl_50": (
        (OLD_RESTORE_ASSIGN, NEW_BL50_ASSIGN),
        (OLD_FEATHER, NEW_FEATHER_INCL),
    ),
    "dir_f": (
        (OLD_RESTORE_ASSIGN, NEW_DIR_M_ASSIGN),
        (OLD_FEATHER_BLOCK, NEW_FEATHER_DIR_BLOCK),
    ),
}
ALL_MODES = tuple(PATCHES.keys())


def build_patched_pushout(morph, mode, stats):
    source = textwrap.dedent(inspect.getsource(morph.MorphConformEngine._compute_pushout_vector))
    for old, new in PATCHES[mode]:
        hits = source.count(old)
        if hits != 1:
            raise ValueError(f"Expected 1 target block for mode={mode}, found {hits}: {old.splitlines()[0]}")
        source = source.replace(old, new, 1)
    namespace = {}
    exec(compile(source, f"<ws5_clearance_restore:{mode}>", "exec"), vars(morph), namespace)
    inner = namespace["_compute_pushout_vector"]

    def counted(self, *args, **kwargs):
        stats["calls"] += 1
        return inner(self, *args, **kwargs)

    return counted


def replay_arm(converter, morph, state, mode=None):
    capture = state["capture"]
    engine = base.make_engine(morph, state)
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}
    editable = set(capture["editable"])
    stats = dict(calls=0, lps_mods=0)

    orig_lps = converter.limit_pose_stretch

    def counted_lps(*args, **kwargs):
        mods = orig_lps(*args, **kwargs)
        stats["lps_mods"] += len(mods)
        return mods

    with redirect_stdout(io.StringIO()), ExitStack() as stack:
        if mode is None:
            orig_push = morph.MorphConformEngine._compute_pushout_vector

            def counted_push(self, *args, **kwargs):
                stats["calls"] += 1
                return orig_push(self, *args, **kwargs)

            stack.enter_context(patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=counted_push))
        else:
            fn = build_patched_pushout(morph, mode, stats)
            stack.enter_context(patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=fn))
            for attr, val in INT_S_CONFIG.items():
                if not hasattr(morph, attr):
                    raise AttributeError(f"MorphEngine missing expected global: {attr}")
                stack.enter_context(patch.object(morph, attr, val))
            stack.enter_context(patch.object(converter, "ENABLE_COARSE_STRETCH_FIX", True))

        stack.enter_context(patch.object(converter, "limit_pose_stretch", new=counted_lps))
        out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])

    if stats["calls"] == 0:
        raise RuntimeError(f"Shadow replay for mode={mode or 'control'} intercepted 0 pushout calls")
    return out, stats


def _delta_line_dict(ref_scores, cand_scores, ref_summary, cand_summary):
    delta = scale_screen.stress_delta(ref_scores, cand_scores)
    return dict(
        spike=delta["masks"]["spike"]["net"],
        body_poke=delta["judge_net"]["body_poke"],
        pen_tris=delta["judge_net"]["pen_tris"],
        fold=delta["masks"]["fold"]["net"],
        smear=delta["masks"]["smear"]["net"],
        crush=delta["masks"]["crush"]["net"],
        float_n=delta["judge_net"]["float_n"],
        peak=round(cand_summary["peak_stretch"] - ref_summary["peak_stretch"], 6),
        poses_over_4=cand_summary["poses_over_4"] - ref_summary["poses_over_4"],
    )


def run_capture(folder, modes, scales, verify_zaps, archived_selection):
    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} had no reproducible replay")
    converter, morph = probe.Converter, probe.MorphEngine
    capture, cloth = state["capture"], state["cloth"]
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])

    control_replayed, control_stats = replay_arm(converter, morph, state, mode=None)
    ws5_upstream.require_parity(control_replayed, capture["legacy"])

    arm_fields = {}
    arm_meta = {}
    for mode in modes:
        arm_started = perf_counter()
        replayed, arm_stats = replay_arm(converter, morph, state, mode=mode)
        final, changes = context.materialize(
            replayed,
            capture["fields"],
            capture["legacy"],
            cloth["fields"],
            editable,
            blocked,
            cloth["xf"],
            morph,
            retained_authored=state["retained_authored"],
        )
        arm_fields[mode] = final
        arm_meta[mode] = dict(
            config=INT_S_CONFIG,
            stats=arm_stats,
            changed_sliders=sorted(changes["changed_sliders"]),
            seconds=round(perf_counter() - arm_started, 3),
        )

    pose_ctx = quality.restoration.feasibility.pose_context(state, probe)
    guards = capture["guards"]
    rows = []
    for scale in scales:
        panel = scale_screen.scale_panel(guards, scale)
        scorer = quality.restoration.PanelScorer(state, probe, pose_ctx, panel)
        h9b_scores = scorer.score(scorer.poses(cloth["fields"]))
        h9b_summary = scale_screen.summarize(h9b_scores)
        mode_scores = {mode: scorer.score(scorer.poses(arm_fields[mode])) for mode in modes}
        mode_summaries = {mode: scale_screen.summarize(mode_scores[mode]) for mode in modes}

        scale_arms = {}
        ref_mode = "int_s" if "int_s" in modes else None
        for mode in modes:
            entry = dict(
                summary=mode_summaries[mode],
                minus_h9b=_delta_line_dict(h9b_scores, mode_scores[mode], h9b_summary, mode_summaries[mode]),
            )
            if ref_mode is not None and mode != ref_mode:
                entry["minus_ref"] = _delta_line_dict(
                    mode_scores[ref_mode],
                    mode_scores[mode],
                    mode_summaries[ref_mode],
                    mode_summaries[mode],
                )
            scale_arms[mode] = entry
        rows.append(dict(scale=scale, h9b=h9b_summary, arms=scale_arms))

    return dict(
        capture=folder.name,
        shape=identity["target"]["shape"],
        selection="archived" if archived_selection else "verify_zaps",
        zaps=zaps,
        control_parity=True,
        control_stats=control_stats,
        arm_meta=arm_meta,
        seconds=round(perf_counter() - started, 3),
        scales=rows,
    )


def print_table(result):
    header = (
        f"{'Shape':18} {'Scale':>5} {'Arm':>5} | "
        f"{'Spk':>5} {'Poke':>5} {'PenT':>6} {'Fold':>6} {'Smear':>6} {'Crush':>5} {'Float':>5} | "
        f"{'Peak':>7} {'>4u':>3}"
    )
    print(header)
    print("-" * len(header))
    shape_lbl = result["shape"][:18]
    for row in result["scales"]:
        scale_str = f"{row['scale'] * 100:.0f}%"
        s = row["h9b"]
        t = s["totals"]
        print(
            f"{shape_lbl:18} {scale_str:>5} {'h9b':>5} | "
            f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:6d} "
            f"{t['fold_tris']:6d} {t['smear']:6d} {t['crush']:5d} {t['float_n']:5d} | "
            f"{s['peak_stretch']:7.3f} {s['poses_over_4']:3d}"
        )
        shape_lbl = ""
        for mode, entry in row["arms"].items():
            ms = entry["summary"]
            mt = ms["totals"]
            print(
                f"{'':18} {'':>5} {mode:>5} | "
                f"{mt['spike_verts']:5d} {mt['body_poke']:5d} {mt['pen_tris']:6d} "
                f"{mt['fold_tris']:6d} {mt['smear']:6d} {mt['crush']:5d} {mt['float_n']:5d} | "
                f"{ms['peak_stretch']:7.3f} {ms['poses_over_4']:3d}"
            )
            d_key = "minus_ref" if "minus_ref" in entry else "minus_h9b"
            d_lbl = "d_ref" if d_key == "minus_ref" else "d_h9b"
            d = entry[d_key]
            print(
                f"{'':18} {'':>5} {d_lbl:>5} | "
                f"{d['spike']:+5d} {d['body_poke']:+5d} {d['pen_tris']:+6d} "
                f"{d['fold']:+6d} {d['smear']:+6d} {d['crush']:+5d} {d['float_n']:+5d} | "
                f"{d['peak']:+7.3f} {d['poses_over_4']:+3d}"
            )
    print("-" * len(header))
    parts = [f"h9b={result['control_stats']['calls']}/lps{result['control_stats']['lps_mods']}"]
    for mode, m in result["arm_meta"].items():
        st = m["stats"]
        parts.append(f"{mode}={st['calls']}/lps{st['lps_mods']}")
    print(f"calls/lps {' '.join(parts)} sec={result['seconds']:.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--modes",
        choices=ALL_MODES,
        nargs="+",
        default=list(ALL_MODES),
        help="Clearance-restore shadow arms (default: all five)",
    )
    parser.add_argument(
        "--scales",
        type=float,
        nargs="+",
        default=[1.0, 0.90],
        help="Uniform weight multipliers to screen (default: 1.0 0.90)",
    )
    parser.add_argument(
        "--archived-selection",
        action="store_true",
        help="Use the capture's archived zap selection instead of verifying BuildSelection.xml",
    )
    args = parser.parse_args()
    if any(not (s > 0.0) for s in args.scales):
        parser.error("--scales values must be positive")
    if args.output.exists():
        parser.error(f"Choose a fresh output path; already exists: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = run_capture(
        args.capture,
        list(dict.fromkeys(args.modes)),
        list(dict.fromkeys(args.scales)),
        verify_zaps=not args.archived_selection,
        archived_selection=args.archived_selection,
    )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print_table(result)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
