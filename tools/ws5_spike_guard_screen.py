"""Screen isolated spike-guard levers (100% / 90%) on top of 'both' + coarse_stretch.

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Preserves all prior shadow scripts untouched. Verifies exact bitwise H9b control
parity and nonzero call counts for every patched method.

Arms:
  - b+cr:  both (no_restore + feather_incl) + ENABLE_COARSE_STRETCH_FIX = True
  - outl:  b+cr + tighter outlier-only clamp in _compute_pushout_vector (6 iters, 0.25/0.75)
  - lwcap: b+cr + cap low-weight delta_add norm at 2.5u (instead of 2.0/max(w,0.20))
  - spkpl: b+cr + Judge-aligned corner spike rule (dev>=2.5) + safe w>=0.35 floor in _limit_pose_spikes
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
import ws5_push_smooth_screen as smooth_screen
import ws5_quality_review as quality
import ws5_upstream


ALL_MODES = ("b+cr", "outl", "lwcap", "spkpl")

# Patch 1: tighter outlier-only clamp inside _compute_pushout_vector (lines 2551-2565)
OLD_OUTL = (
    "                for _ in range(2):\n"
    "                    cur_adj = total_push[smooth_adj]\n"
    "                    has_nbr = topo[\"deg\"][smooth_adj] > 0\n"
    "                    nb_mean = (topo[\"adj_norm\"] @ total_push)[smooth_adj]\n"
    "                    dev = np.linalg.norm(cur_adj - nb_mean, axis=1)\n"
    "                    old_mag = np.linalg.norm(cur_adj, axis=1)\n"
    "                    nb_mag = np.linalg.norm(nb_mean, axis=1)\n"
    "                    avg_e = topo[\"avg_edge_len\"][smooth_adj]\n"
    "                    outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))\n"
    "                    dir_thresh = np.maximum(3.00, 2.00 * avg_e)\n"
    "                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))\n"
    "                    if not np.any(is_outlier):\n"
    "                        break\n"
    "                    out_idx = np.where(smooth_adj)[0][is_outlier]\n"
    "                    total_push[out_idx] = 0.5 * total_push[out_idx] + 0.5 * nb_mean[is_outlier]"
)
NEW_OUTL = (
    "                for _ in range(6):\n"
    "                    cur_adj = total_push[smooth_adj]\n"
    "                    has_nbr = topo[\"deg\"][smooth_adj] > 0\n"
    "                    nb_mean = (topo[\"adj_norm\"] @ total_push)[smooth_adj]\n"
    "                    dev = np.linalg.norm(cur_adj - nb_mean, axis=1)\n"
    "                    old_mag = np.linalg.norm(cur_adj, axis=1)\n"
    "                    nb_mag = np.linalg.norm(nb_mean, axis=1)\n"
    "                    avg_e = topo[\"avg_edge_len\"][smooth_adj]\n"
    "                    outlier_thresh = np.maximum(1.25, np.minimum(2.50, 1.15 * avg_e))\n"
    "                    dir_thresh = np.maximum(2.00, 1.50 * avg_e)\n"
    "                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 0.75) | (dev > dir_thresh))\n"
    "                    if not np.any(is_outlier):\n"
    "                        break\n"
    "                    out_idx = np.where(smooth_adj)[0][is_outlier]\n"
    "                    total_push[out_idx] = 0.25 * total_push[out_idx] + 0.75 * nb_mean[is_outlier]"
)

# Patch 2: cap low-weight delta_add amplification inside calibrate_stacked_stress_pose (line 2781)
OLD_LWCAP = "                lim = max(2.5, 2.0 / max(w, 0.20))"
NEW_LWCAP = "                lim = 2.5"

# Patch 3: Judge-aligned corner spike detection + safe w floor in _limit_pose_spikes (lines 1985, 2056)
OLD_SPK_MASK = "            spike_mask = (bad_cnt >= 2) & (vert_dev >= 3.0) & has_nbr & (~excluded)"
NEW_SPK_MASK = (
    "            _den_s = np.maximum(l0, 0.25)\n"
    "            _rat_s = l1 / _den_s\n"
    "            _bc_s = (l1 >= 2.5) & (_rat_s >= 6.0)\n"
    "            _mv_rat = np.zeros(n, dtype=np.float32)\n"
    "            _mv_l1 = np.zeros(n, dtype=np.float32)\n"
    "            if np.any(_bc_s):\n"
    "                np.maximum.at(_mv_rat, eu[_bc_s], _rat_s[_bc_s])\n"
    "                np.maximum.at(_mv_rat, ev[_bc_s], _rat_s[_bc_s])\n"
    "                np.maximum.at(_mv_l1, eu[_bc_s], l1[_bc_s])\n"
    "                np.maximum.at(_mv_l1, ev[_bc_s], l1[_bc_s])\n"
    "            spike_mask = (((bad_cnt >= 2) & (vert_dev >= 2.5)) | ((vert_dev >= 2.5) & (_mv_rat >= 6.0) & (_mv_l1 >= 2.5))) & has_nbr & (~excluded)"
)
OLD_SPK_DIV = "                    add[target_hs] = (need[target_hs] * (smat[target_hs, k] / denom_t / w)[:, None]).astype(np.float32)"
NEW_SPK_DIV = (
    "                    _w_safe = float(np.copysign(max(abs(w), 0.35), w))\n"
    "                    add[target_hs] = (need[target_hs] * (smat[target_hs, k] / denom_t / _w_safe)[:, None]).astype(np.float32)"
)


def _compile_patched(morph, method_name, replacements, tag, stats, counter_key):
    orig = getattr(morph.MorphConformEngine, method_name)
    source = textwrap.dedent(inspect.getsource(orig))
    for old, new in replacements:
        hits = source.count(old)
        if hits != 1:
            raise ValueError(f"Expected 1 hit for {tag} in {method_name}, found {hits}")
        source = source.replace(old, new, 1)
    namespace = {}
    exec(compile(source, f"<ws5_spike_guard:{tag}>", "exec"), vars(morph), namespace)
    inner = namespace[method_name]

    def counted(self, *args, **kwargs):
        stats[counter_key] += 1
        return inner(self, *args, **kwargs)

    return counted


def _build_counted(orig, stats, counter_key):
    def counted(self, *args, **kwargs):
        stats[counter_key] += 1
        return orig(self, *args, **kwargs)

    return counted


def replay_arm(converter, morph, state, mode=None):
    capture = state["capture"]
    engine = base.make_engine(morph, state)
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}
    editable = set(capture["editable"])
    stats = dict(push=0, cal=0, spk=0, lps_mods=0)

    orig_lps = converter.limit_pose_stretch

    def counted_lps(*args, **kwargs):
        mods = orig_lps(*args, **kwargs)
        stats["lps_mods"] += len(mods)
        return mods

    with redirect_stdout(io.StringIO()), ExitStack() as stack:
        if mode is None:
            stack.enter_context(patch.object(
                morph.MorphConformEngine, "_compute_pushout_vector",
                new=_build_counted(morph.MorphConformEngine._compute_pushout_vector, stats, "push"),
            ))
            stack.enter_context(patch.object(
                morph.MorphConformEngine, "calibrate_stacked_stress_pose",
                new=_build_counted(morph.MorphConformEngine.calibrate_stacked_stress_pose, stats, "cal"),
            ))
            stack.enter_context(patch.object(
                morph.MorphConformEngine, "_limit_pose_spikes",
                new=_build_counted(morph.MorphConformEngine._limit_pose_spikes, stats, "spk"),
            ))
        else:
            push_reps = list(smooth_screen.PATCHES["both"])
            if mode == "outl":
                push_reps.append((OLD_OUTL, NEW_OUTL))
            stack.enter_context(patch.object(
                morph.MorphConformEngine, "_compute_pushout_vector",
                new=_compile_patched(morph, "_compute_pushout_vector", push_reps, f"{mode}:push", stats, "push"),
            ))
            if mode == "lwcap":
                stack.enter_context(patch.object(
                    morph.MorphConformEngine, "calibrate_stacked_stress_pose",
                    new=_compile_patched(morph, "calibrate_stacked_stress_pose", ((OLD_LWCAP, NEW_LWCAP),), "lwcap", stats, "cal"),
                ))
            else:
                stack.enter_context(patch.object(
                    morph.MorphConformEngine, "calibrate_stacked_stress_pose",
                    new=_build_counted(morph.MorphConformEngine.calibrate_stacked_stress_pose, stats, "cal"),
                ))
            if mode == "spkpl":
                stack.enter_context(patch.object(
                    morph.MorphConformEngine, "_limit_pose_spikes",
                    new=_compile_patched(morph, "_limit_pose_spikes", ((OLD_SPK_MASK, NEW_SPK_MASK), (OLD_SPK_DIV, NEW_SPK_DIV)), "spkpl", stats, "spk"),
                ))
            else:
                stack.enter_context(patch.object(
                    morph.MorphConformEngine, "_limit_pose_spikes",
                    new=_build_counted(morph.MorphConformEngine._limit_pose_spikes, stats, "spk"),
                ))
            stack.enter_context(patch.object(converter, "ENABLE_COARSE_STRETCH_FIX", True))

        stack.enter_context(patch.object(converter, "limit_pose_stretch", new=counted_lps))
        out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])

    if stats["push"] == 0 or stats["cal"] == 0 or stats["spk"] == 0:
        raise RuntimeError(f"Zero intercepted calls for mode={mode or 'control'}: {stats}")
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
        ref_mode = "b+cr" if "b+cr" in modes else None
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
    parts = [f"h9b={result['control_stats']['push']}/{result['control_stats']['cal']}/{result['control_stats']['spk']}/lps{result['control_stats']['lps_mods']}"]
    for mode, m in result["arm_meta"].items():
        st = m["stats"]
        parts.append(f"{mode}={st['push']}/{st['cal']}/{st['spk']}/lps{st['lps_mods']}")
    print(f"p/c/s/lps {' '.join(parts)} sec={result['seconds']:.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--modes",
        choices=ALL_MODES,
        nargs="+",
        default=list(ALL_MODES),
        help="Isolated spike-guard shadow arms (default: all four)",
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
