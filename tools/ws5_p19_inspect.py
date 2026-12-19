"""Compact read-only inspector for P19 screening.json files."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Path to ws5_cached_*/screening.json")
    parser.add_argument("--trial", default="P19a", help="Trial name inside report['trials']")
    parser.add_argument("--metric", default="worst_edge_stretch",
                        choices=("worst_edge_stretch", "pen_max", "pen_confirmed", "body_poke", "spike_verts", "fold_tris"))
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()

    data = json.loads(args.report.read_text(encoding="utf-8"))
    trial = data["trials"][args.trial]
    label = args.trial.lower()
    m = args.metric
    print(f"=== {data['target']} | {args.trial} ({trial['mode']}) | top {args.top} {m} regressions ===")
    rows = sorted(
        trial["poses"].items(),
        key=lambda kv: kv[1][label][m] - kv[1]["h9b"][m],
        reverse=True,
    )[: args.top]
    for pose, info in rows:
        a, b = info["h9b"][m], info[label][m]
        fa, fb = (f"{a:.3f}", f"{b:.3f}") if isinstance(a, float) or isinstance(b, float) else (f"{a}", f"{b}")
        print(
            f"  {pose:<24s} {m}={fa:>7s}->{fb:<7s} "
            f"conf={info['h9b']['pen_confirmed']}->{info[label]['pen_confirmed']} "
            f"spk={info['h9b']['spike_verts']}->{info[label]['spike_verts']} "
            f"fold={info['h9b']['fold_tris']}->{info[label]['fold_tris']}"
        )
    print("  slider_geom_reg:", dict(trial["individual_slider_geometry_regressions"]))
    print("  tier3_suppressed:", trial["tier3_changes_suppressed"])


if __name__ == "__main__":
    main()
