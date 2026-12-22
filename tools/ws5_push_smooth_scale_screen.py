"""Score H9b vs pushout-smoothing 'both' across scaled guard weights (100%, 80%, 75%).

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Reuses ws5_push_smooth_screen.replay_arm (bitwise H9b parity verified) and
ws5_preset_scale_screen.scale_panel/summarize.
"""
import argparse
import json
from pathlib import Path
from time import perf_counter

import ws5_native_context as context
import ws5_preset_scale_screen as scale_screen
import ws5_push_smooth_screen as smooth_screen
import ws5_quality_review as quality
import ws5_upstream


def run_capture(folder, scales, verify_zaps, archived_selection):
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

    control_replayed, control_stats = smooth_screen.replay_arm(converter, morph, state, mode=None)
    ws5_upstream.require_parity(control_replayed, capture["legacy"])

    replayed, both_stats = smooth_screen.replay_arm(converter, morph, state, mode="both")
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

    pose_ctx = quality.restoration.feasibility.pose_context(state, probe)
    guards = capture["guards"]
    rows = []
    for scale in scales:
        panel = scale_screen.scale_panel(guards, scale)
        scorer = quality.restoration.PanelScorer(state, probe, pose_ctx, panel)
        h9b_scores = scorer.score(scorer.poses(cloth["fields"]))
        both_scores = scorer.score(scorer.poses(final))
        rows.append(
            dict(
                scale=scale,
                h9b=scale_screen.summarize(h9b_scores),
                both=scale_screen.summarize(both_scores),
                both_minus_h9b=scale_screen.stress_delta(h9b_scores, both_scores),
            )
        )

    return dict(
        capture=folder.name,
        shape=identity["target"]["shape"],
        selection="archived" if archived_selection else "verify_zaps",
        zaps=zaps,
        control_parity=True,
        control_pushout_calls=control_stats["calls"],
        both_pushout_calls=both_stats["calls"],
        changed_sliders=sorted(changes["changed_sliders"]),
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
    label = result["shape"][:18]
    for row in result["scales"]:
        scale_str = f"{row['scale'] * 100:.0f}%"
        for arm in ("h9b", "both"):
            s = row[arm]
            t = s["totals"]
            print(
                f"{label:18} {scale_str:>5} {arm:>5} | "
                f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:6d} "
                f"{t['fold_tris']:6d} {t['smear']:6d} {t['crush']:5d} {t['float_n']:5d} | "
                f"{s['peak_stretch']:7.3f} {s['poses_over_4']:3d}"
            )
            label = ""
            scale_str = ""
        d = row["both_minus_h9b"]["masks"]
        jn = row["both_minus_h9b"]["judge_net"]
        print(
            f"{'':18} {'':>5} {'diff':>5} | "
            f"{d['spike']['net']:+5d} {jn['body_poke']:+5d} {jn['pen_tris']:+6d} "
            f"{d['fold']['net']:+6d} {d['smear']['net']:+6d} {d['crush']['net']:+5d} "
            f"{jn['float_n']:+5d} | "
            f"{row['both']['peak_stretch'] - row['h9b']['peak_stretch']:+7.3f} "
            f"{row['both']['poses_over_4'] - row['h9b']['poses_over_4']:+3d}"
        )
    print("-" * len(header))
    print(
        f"calls h9b={result['control_pushout_calls']} both={result['both_pushout_calls']} "
        f"changed={len(result['changed_sliders'])} sec={result['seconds']:.1f}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--scales",
        type=float,
        nargs="+",
        default=[1.0, 0.80, 0.75],
        help="Uniform weight multipliers to screen (default: 1.0 0.80 0.75)",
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
