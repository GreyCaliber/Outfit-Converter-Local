"""Summarize H9b defects for Outfit Studio review from explicit WS5 captures."""
import argparse
from collections import Counter
import json
from pathlib import Path


def summarize(report, shape, record):
    poses = record["poses"]
    if len(poses) != record["guard_count"] or not record["byte_parity"]["passed"]:
        raise ValueError(f"Incomplete verified capture for {shape}")
    rows = {}
    leading = Counter()
    for pose, data in poses.items():
        score = data["native_judge"]["h9b_disk"]
        spikes = data["stress_distortion"]["spike_vertices"]
        folds = data["stress_distortion"]["fold_triangles"]
        sources = data["pre_stress_distortion"]["spike_vertices"]
        for witness in data["conform_input_spikes"]["witnesses"]:
            contributors = witness["top_sliders"]
            if contributors and contributors[0]["projected"] > 0:
                lead = contributors[0]
                leading[(lead["source"], lead["slider"])] += 1
        rows[pose] = dict(
            confirmed_vertices=score["pen_confirmed"], penetrating_triangles=score["pen_tris"],
            body_poke=score["body_poke"], spikes=spikes["disk"], folds=folds["disk"],
            persistent_pre_stress_spikes=sum(map(len, sources.values())),
            stress_introduced_spikes=len(spikes["stress_introduced_retained"]),
            stress_introduced_folds=len(folds["stress_introduced_retained"]),
            worst_edge_stretch=score["worst_edge_stretch"],
            tier3_guard=pose.startswith("Tier3:"),
        )
    geometry = ("confirmed_vertices", "penetrating_triangles", "body_poke", "spikes", "folds")
    attention = [pose for pose, row in rows.items()
                 if any(row[k] for k in geometry) or row["worst_edge_stretch"] > 4.]
    priorities = {
        key: sorted((pose for pose in attention if rows[pose][key] > cutoff),
                    key=lambda pose: (-rows[pose][key], pose))[:3]
        for key, cutoff in (("body_poke", 0), ("confirmed_vertices", 0), ("spikes", 0),
                            ("folds", 0), ("worst_edge_stretch", 4))
    }
    return dict(
        shape=shape, capture=report["run"], engine_hash=report["fingerprint"]["engine_hash"],
        baseline="H9b", action="Review in Outfit Studio" if attention else "No listed defects",
        floor_attribution="Requires matching locked rest-floor evidence",
        pose_counts={k: sum(bool(r[k]) for r in rows.values()) for k in geometry},
        poses_over_4=sum(r["worst_edge_stretch"] > 4. for r in rows.values()),
        peak_stretch=max(r["worst_edge_stretch"] for r in rows.values()),
        attention_poses=attention, first_poses_to_review=priorities, poses=rows,
        leading_sampled_contributors=[dict(source=source, slider=slider, sampled_witnesses=count)
                                      for (source, slider), count in leading.most_common()],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", type=Path, help="Native probe.json paths")
    parser.add_argument("--output", required=True, type=Path, help="Detailed triage JSON")
    args = parser.parse_args()
    results = []
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
        results.extend(summarize(report, shape, record) for shape, record in report["shapes"].items())
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(dict(shapes=results), out, indent=2, allow_nan=False)
        out.write("\n")
    print(f"{'Shape':26} {'Review poses':>12} {'Spike poses':>11} {'Poke poses':>10} {'Over 4u':>8}")
    for row in results:
        counts = row["pose_counts"]
        print(f"{row['shape'].split(' / ')[-1]:26} {len(row['attention_poses']):12} "
              f"{counts['spikes']:11} {counts['body_poke']:10} {row['poses_over_4']:8}")
    print(args.output)


if __name__ == "__main__":
    main()
