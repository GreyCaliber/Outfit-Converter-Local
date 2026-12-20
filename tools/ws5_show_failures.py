"""Print a compact summary of failing poses and issue tags from a ws5_cached run."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cached_run", help="ws5_cached_* run folder name")
    parser.add_argument("trial", nargs="?", help="Optional trial name (defaults to first P21b/P21a trial)")
    args = parser.parse_args()
    if Path(args.cached_run).name != args.cached_run or not args.cached_run.startswith("ws5_cached_"):
        parser.error("Expected a ws5_cached_* run folder name")
    path = ROOT / ".dv_bench" / "runs" / args.cached_run / "screening.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    trial_name = args.trial or next(
        (k for k in report["trials"] if k.startswith(("P21f-", "P21e-", "P21d-", "P21c-", "P21b-", "P21a-"))),
        next(iter(report["trials"])),
    )
    trial = report["trials"][trial_name]
    poses = trial.get("poses", {})
    lines = [f"Failures for {report['target']} [{trial_name}] ({args.cached_run}):"]
    lines.append(f"  {'Pose':<26} {'Best':<14} {'RMS':>6}  {'Issues'}")
    for key in trial.get("failing_poses", []):
        row = poses[key]
        base = row["baseline"]
        if "modes" in row:
            mode = row["modes"]["coupled"]
            best = mode["best"]
            att = mode["attempts"][best]
            score, issues, rms = att["score"], att["failures"], att["rms"]
        else:
            best = trial.get("selected_step", "fit")
            score, issues, rms = row["score"], row["failures"], row["rms"]
        deltas = []
        for iss in issues:
            if iss in base and iss in score:
                deltas.append(f"{iss}({base[iss]:.4g}->{score[iss]:.4g})")
            else:
                deltas.append(iss)
        lines.append(f"  {key:<26} {best:<14} {rms:>6.3f}  {', '.join(deltas)}")
    print("\n".join(lines), flush=True)


if __name__ == "__main__":
    main()
