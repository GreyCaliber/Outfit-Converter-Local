"""Owner-only B3. Measure each upstream switch separately at serialized pre-ASC."""
import argparse
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import gc
from pathlib import Path
import sys
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"bench"), str(ROOT/"tools")]

from tools import ws5_path_b as driver
from tools.ws5_p0 import read, save, require

ARMS = {"pre": (True, True), "coarse_off": (False, True), "direction_off": (True, False)}
TARGETS = {"Breastplate (Bouncy)": "WinterOnBustierExact@1", "T3": "BustierXL@0.6"}
METRICS = ("float_n", "pen_confirmed", "body_poke", "fold_tris", "crush", "stretch_edges",
           "spike_verts", "smear")


@contextmanager
def switches(b, arm):
    # Converter and MorphEngine bind different flags at import time.
    c, m = b.Converter, b.MorphEngine
    require(c.ENABLE_COARSE_STRETCH_FIX and m.ENABLE_STRESS_DIR_M_SMOOTH and
            b.Config.ENABLE_COARSE_STRETCH_FIX and b.Config.ENABLE_STRESS_DIR_M_SMOOTH,
            "Expected both current upstream options enabled")
    require((m.STRESS_SMOOTH_HOPS, m.STRESS_SMOOTH_ITERS, m.STRESS_SMOOTH_FACTOR)
            == (4, 6, .45), "Unexpected stress settings")
    coarse, direction = ARMS[arm]
    with patch.multiple(b.Config, ENABLE_ACTIVE_SET_CLEAR=False,
                        ENABLE_COARSE_STRETCH_FIX=coarse, ENABLE_STRESS_DIR_M_SMOOTH=direction), \
            patch.object(c, "ENABLE_COARSE_STRETCH_FIX", coarse), \
            patch.object(m, "ENABLE_STRESS_DIR_M_SMOOTH", direction):
        yield


def totals(poses):
    return {k: sum(p[k] for p in poses) for k in METRICS}


def measure(b, source, report, out, arm, items, pack, keys):
    panel = report["panel"]
    score = b.Metrics.score_shape_across_poses
    stats = {}
    presets = [dict(name=p["pose_key"], weights=p["weights"]) for p in panel]

    def observe(rest, tris, posed, body, surfaces, **kw):
        ctx = sys._getframe(1).f_locals
        key = ctx["base_key"]
        if key not in keys:
            return [], None
        name = ctx["s_name"]
        pose = TARGETS[name]
        folder = source.paths(key)
        with np.load(folder/"context.npz") as context:
            active = context["active"]
            require(np.array_equal(context["v"][active], rest) and
                    np.array_equal(context["body"], body.tris), "Changed active mesh")
        xyz = np.stack([posed[p["pose_key"]+"@1"] for p in panel])
        expected = np.load(folder/"pre_poses.npy")[:, active]
        if arm == "pre":
            require(np.array_equal(xyz, expected), "B1 pre-ASC parity failed " + key)
        ref = np.load(folder/"h9b.npy")[:, active]
        i = next(i for i,p in enumerate(panel) if p["pose_key"] == pose)
        surf = surfaces[pose+"@1"]
        def gap(v):
            return b.Metrics.query_signed_distance(v, surf, eps=.001)["signed_dist"]
        diff = gap(xyz[i]) - gap(ref[i])
        # Compare the same most-separated baseline vertices in every arm.
        baseline_gap = gap(expected[i]) - gap(ref[i])
        ids = np.argsort(baseline_gap)[-max(1, int(np.ceil(.05*len(diff)))):]
        stats[key] = dict(focus=pose, pre_pose_parity=arm == "pre" or None,
                          displacement_vs_pre=driver.stage.displacement(expected, xyz),
                          displacement_vs_h9b=driver.stage.displacement(ref, xyz),
                          gap_delta_p95_vs_h9b=float(np.percentile(diff,95)),
                          baseline_top5_mean_gap_delta_vs_h9b=float(np.mean(diff[ids])),
                          baseline_top5_vertex_ids=np.flatnonzero(active)[ids].tolist())
        np.savez(out/arm/(name+".npz"), garment=xyz[i], tri=tris, rest=rest,
                 body=surf.verts, body_tri=surf.tris, gap_delta=diff)
        return score(rest, tris, posed, body, surfaces, **kw)

    rows = []
    with patch.object(b.Metrics, "score_shape_across_poses", observe):
        for item in items:
            batch, _ = b.score_osp_list([item], pack, stress_poses=presets, zaps_mode="active")
            rows.extend(batch)
            gc.collect()
    require(len(rows) == len(keys) == 2 and set(stats) == set(keys), "B3 coverage")
    for row in rows:
        key = row["key"]
        poses = {p["pose_key"]:p for p in row["per_pose"]}
        ordered = [poses[p["pose_key"]+"@1"] for p in panel]
        require(len(poses) == len(ordered) == 27, "B3 guard coverage")
        stats[key].update(sweep22=totals(ordered[:22]), guards27=totals(ordered),
                          focus_metrics=poses[TARGETS[row["shape"]]+"@1"])
    save(out/arm/"guards.json", rows)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    import Bench as b
    import ws5_strap_check as strap
    report = read(args.run/"screening.json")
    require(report["gates"]["verified"] == 49 and not report["fallbacks"], "Need verified B1 shapes")
    panel = strap.guards(b, b.Converter.resolve_stress_poses(b.Config.STRESS_PRESETS))
    require(panel == report["panel"] and b.Metrics.JUDGE_VERSION == "1.4", "Panel or Judge changed")
    source = driver.Screen(b, args.run, panel)
    pack = b.load_test_pack()
    entries = b.normalize_test_entries(pack)
    targets = [r for r in read(args.run/"C4b"/"scorecard.json")["records"] if r["shape"] in TARGETS]
    keys = [r["key"] for r in targets]
    require(len(keys) == 2 and any("Nordic Carved" in k for k in keys) and
            any("Steel" in k for k in keys), "Unexpected B3 targets")
    selected = []
    for r in targets:
        entry, = [e for e in entries if e["mod_name"] == r["mod"]
                  and e["rel_osp"].replace(chr(92), "/") == r["osp"]]
        selected.append(dict(entry, slidersets={r["sliderset"]}))
    _, folder = b._create_unique_run_dir(prefix="ws5_path_b3_")
    out = Path(folder)
    print("B3 results", out, flush=True)
    results = dict(source=str(args.run), arms={}, complete=False)
    with (out/"conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log), redirect_stderr(log):
        for arm in ARMS:
            with switches(b, arm):
                items = driver.convert(b, out, selected, arm)
                results["arms"][arm] = measure(b, source, report, out, arm, items, pack, keys)
            save(out/"screening.json", results)
            gc.collect()
    for arm in ("coarse_off", "direction_off"):
        for key, row in results["arms"][arm].items():
            base = results["arms"]["pre"][key]
            row["delta_sweep_vs_pre"] = {k:row["sweep22"][k]-base["sweep22"][k] for k in METRICS}
            print(arm, key.split("/")[-1], row["delta_sweep_vs_pre"])
    results.update(complete=True, peak_bytes=driver.peak())
    save(out/"screening.json", results)


if __name__ == "__main__":
    main()
