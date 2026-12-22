"""Screen H9b vs pre-stress across scaled guard weights on cached WS5 captures."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np

import ws5_quality_review as quality


DEFECTS = ("spike", "fold", "smear", "crush")
JUDGE_SUMS = (
    "pen_confirmed",
    "pen_tris",
    "body_poke",
    "spike_verts",
    "fold_tris",
    "smear",
    "crush",
    "float_n",
)


def scale_panel(guards, scale):
    if scale == 1.0:
        return [dict(pose_key=p["pose_key"], weights=dict(p["weights"])) for p in guards]
    return [
        dict(
            pose_key=p["pose_key"],
            weights={k: float(v) * scale for k, v in p["weights"].items()},
        )
        for p in guards
    ]


def summarize(scores):
    worst_pose = max(scores, key=lambda key: scores[key]["peak"])
    totals = {k: int(sum(row["judge"][k] for row in scores.values())) for k in JUDGE_SUMS}
    return dict(
        totals=totals,
        peak_stretch=float(scores[worst_pose]["peak"]),
        worst_pose=worst_pose,
        worst_edge=scores[worst_pose]["edge"],
        poses_over_4=int(sum(row["peak"] > 4.0 for row in scores.values())),
        poses_with_spikes=int(sum(row["judge"]["spike_verts"] > 0 for row in scores.values())),
        poses_with_poke=int(sum(row["judge"]["body_poke"] > 0 for row in scores.values())),
        poses_with_contact=int(
            sum(
                any(row["judge"][k] > 0 for k in ("pen_confirmed", "pen_tris", "body_poke"))
                for row in scores.values()
            )
        ),
    )


def stress_delta(pre_scores, h9b_scores):
    net = {}
    for k in JUDGE_SUMS:
        net[k] = int(
            sum(h9b_scores[p]["judge"][k] - pre_scores[p]["judge"][k] for p in h9b_scores)
        )
    masks = {}
    for key in DEFECTS:
        introduced = 0
        cleared = 0
        for p in h9b_scores:
            before = pre_scores[p]["masks"][key]
            after = h9b_scores[p]["masks"][key]
            introduced += int((after & ~before).sum())
            cleared += int((before & ~after).sum())
        masks[key] = dict(introduced=introduced, cleared=cleared, net=introduced - cleared)
    return dict(judge_net=net, masks=masks)


def run_capture(folder, scales, verify_zaps, archived_selection):
    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} had no reproducible replay")
    context = quality.restoration.feasibility.pose_context(state, probe)
    disk = state["cloth"]["fields"]
    completed_pre = state["completed_pre"]
    pre_fields = {k: completed_pre.get(k, v) for k, v in disk.items()}
    fields_identical = all(np.array_equal(pre_fields[k], disk[k]) for k in disk)
    guards = state["capture"]["guards"]

    rows = []
    for scale in scales:
        panel = scale_panel(guards, scale)
        scorer = quality.restoration.PanelScorer(state, probe, context, panel)
        pre_scores = scorer.score(scorer.poses(pre_fields))
        h9b_scores = pre_scores if fields_identical else scorer.score(scorer.poses(disk))
        rows.append(
            dict(
                scale=scale,
                pre_stress=summarize(pre_scores),
                h9b=summarize(h9b_scores),
                h9b_minus_pre=stress_delta(pre_scores, h9b_scores),
            )
        )

    return dict(
        capture=folder.name,
        shape=identity["target"]["shape"],
        selection="archived" if archived_selection else "verify_zaps",
        zaps=zaps,
        guard_count=len(guards),
        pre_equals_h9b=fields_identical,
        seconds=round(perf_counter() - started, 3),
        scales=rows,
    )


def print_table(results):
    header = (
        f"{'Shape':20} {'Scale':>5} {'Stage':>5} | "
        f"{'Spk':>5} {'Poke':>5} {'PenT':>6} {'Fold':>6} {'Smear':>6} {'Crush':>5} {'Float':>6} | "
        f"{'Peak':>7} {'>4u':>3}"
    )
    print(header)
    print("-" * len(header))
    for item in results:
        label = item["shape"][:20]
        for row in item["scales"]:
            scale_str = f"{row['scale'] * 100:.0f}%"
            for stage, key in (("pre", "pre_stress"), ("h9b", "h9b")):
                s = row[key]
                t = s["totals"]
                print(
                    f"{label:20} {scale_str:>5} {stage:>5} | "
                    f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:6d} "
                    f"{t['fold_tris']:6d} {t['smear']:6d} {t['crush']:5d} {t['float_n']:6d} | "
                    f"{s['peak_stretch']:7.3f} {s['poses_over_4']:3d}"
                )
            d = row["h9b_minus_pre"]["masks"]
            jn = row["h9b_minus_pre"]["judge_net"]
            print(
                f"{'':20} {'':>5} {'diff':>5} | "
                f"{d['spike']['net']:+5d} {jn['body_poke']:+5d} {jn['pen_tris']:+6d} "
                f"{d['fold']['net']:+6d} {d['smear']['net']:+6d} {d['crush']['net']:+5d} "
                f"{jn['float_n']:+6d} | "
                f"{row['h9b']['peak_stretch'] - row['pre_stress']['peak_stretch']:+7.3f} "
                f"{row['h9b']['poses_over_4'] - row['pre_stress']['poses_over_4']:+3d}"
            )
            label = ""
        print("-" * len(header))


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
    if any(not np.isfinite(s) or s <= 0.0 for s in args.scales):
        parser.error("--scales values must be finite and positive")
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
    print_table([result])
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
