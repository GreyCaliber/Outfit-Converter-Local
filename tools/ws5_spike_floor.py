"""Offline Imperial Light L7 edge attribution and conservative spike lower bounds."""

import os
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "bench")]
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"

import numpy as np  # noqa: E402
from tools import ws5_attachment as test, ws5_join_trace as trace  # noqa: E402
from tools.ws5_p0 import save, require  # noqa: E402


def floor(metrics, rest, posed, tri, radius):
    """Necessary spike flags under independent per-vertex travel balls.

    Reverse triangle inequality bounds both edge lengths and deviations from
    mean neighbor displacement. Ignore clearance, RMS and slider constraints.
    """
    rest, posed = rest.astype(float), posed.astype(float)
    u, v = metrics.unique_edges(tri)
    n = len(rest)
    stats = metrics.compute_spikes(rest, posed, eu=u, ev=v)
    deg = np.bincount(np.r_[u, v], minlength=n)
    total = np.bincount(np.r_[u, v], weights=radius[np.r_[v, u]], minlength=n)
    dev = stats["vert_dev"] - radius - total / np.maximum(deg, 1) - 1e-6
    base = np.linalg.norm(rest[u] - rest[v], axis=1)
    length = np.linalg.norm(posed[u] - posed[v], axis=1) - radius[u] - radius[v] - 1e-6
    den = np.maximum(base, metrics.SPIKE_REST_FLOOR)

    def count(mask):
        return np.bincount(np.r_[u[mask], v[mask]], minlength=n)

    bad = (length > metrics.SPIKE_MIN_LEN) & (length > metrics.SPIKE_MIN_RATIO * den)
    corner = (length >= 2.5) & (length >= 6.0 * den)
    forced = ((dev >= metrics.SPIKE_DEV_THRESHOLD) & (count(bad) >= metrics.SPIKE_MIN_BAD_EDGES)) | (
        (dev >= 2.5) & (count(corner) > 0)
    )
    require(not np.any(forced & ~stats["spike_mask"]), "Inconsistent lower bound")
    return dict(
        vertices=np.flatnonzero(forced).tolist(),
        edges=int(bad.sum()),
        worst=float((length - base)[bad].max()) if bad.any() else 0.0,
    )


def run():
    import ActiveSetClear as asc

    a, _, b, judge, sg, engine, stress = test.load_case()
    metrics = b.Metrics
    passes = {}
    writable = set()

    def observe(local, name, before, raw, editable):
        writable.update(editable)
        key = f"{len(passes) + 1}_{name}"
        passes[key] = trace.ws5_l7.pre_fields(raw, editable, a.disk, None, b.MorphEngine, a.orig)

    # Trace only the control, without changing any inputs or return values.
    calibrate = type(engine).calibrate_stacked_stress_pose
    inner = {}

    def capture(local, *args, **kwargs):
        if args[6] != "PlusOnBaphomet":
            return calibrate(local, *args, **kwargs)
        raw = args[5]
        prefix = str(len(passes) + 1)
        push, bridge, limit = (
            local._compute_pushout_vector,
            local.solve_cleavage_bridge,
            local._limit_pose_spikes,
        )

        def snapshot(label):
            key = prefix + "_" + label
            if key not in inner:
                inner[key] = {n: d.copy() for n, d in raw.items()}

        def residual(*a, **kw):
            if kw.get("num_iters") == 4 and kw.get("smooth_outliers"):
                snapshot("before_push_2" if prefix + "_before_push_1" in inner else "before_push_1")
            return push(*a, **kw)

        def solve(*a, **kw):
            snapshot("before_bridge")
            return bridge(*a, **kw)

        def spikes(*a, **kw):
            snapshot("before_spike_limit")
            return limit(*a, **kw)

        with patch.object(local, "_compute_pushout_vector", residual), patch.object(
            local, "solve_cleavage_bridge", solve
        ), patch.object(local, "_limit_pose_spikes", spikes):
            return calibrate(local, *args, **kwargs)

    with patch.object(type(engine), "calibrate_stacked_stress_pose", capture):
        stages = trace.replay(a, a, b, engine, stress, observe=observe)
    stages.update(passes)
    for key, fields in inner.items():
        stages[key] = trace.ws5_l7.pre_fields(fields, writable, a.disk, None, b.MorphEngine, a.orig)
    poses = {k: a.stack(a.v, data).astype(float) for k, data in stages.items()}
    u, v = metrics.unique_edges(a.tri)
    rest = a.v.astype(float)
    base = np.linalg.norm(rest[u] - rest[v], axis=1)
    lock, _ = asc.compute_lock_and_freeze(engine, sg, judge.rest, k_vert=0)
    rows = {}
    for i, p in enumerate(a.report["panel"]):
        end = poses["L7"][i]
        lengths = np.linalg.norm(end[u] - end[v], axis=1)
        idx = np.argmax(lengths - base)
        ratio_idx = np.argmax(lengths / np.maximum(base, metrics.SPIKE_REST_FLOOR))

        def describe(idx):
            j, k = u[idx], v[idx]
            axis = (end[j] - end[k]) / lengths[idx]
            history = {}
            for label, pts in poses.items():
                pos = pts[i]
                spikes = metrics.compute_spikes(rest, pos, eu=u, ev=v)
                history[label] = dict(
                    length=np.linalg.norm(pos[j] - pos[k]),
                    spikes=np.flatnonzero(spikes["spike_mask"]).tolist(),
                )
            projection = {}
            for label in stages:
                projection[label] = {
                    name: float(w) * ((stages[label][name][j].astype(float) - stages[label][name][k]) @ axis)
                    for name, w in p["weights"].items()
                    if name in stages[label]
                }
                require(
                    abs(
                        sum(projection[label].values())
                        + (rest[j] - rest[k]) @ axis
                        - (poses[label][i, j] - poses[label][i, k]) @ axis
                    )
                    < 1e-4,
                    "Projection mismatch",
                )
            return dict(
                edge=[int(j), int(k)],
                locked=lock[[j, k]].tolist(),
                rest=base[idx],
                stages=history,
                projection=projection,
            )

        rows[p["pose_key"]] = dict(
            **describe(idx),
            highest_ratio=describe(ratio_idx),
            free=floor(metrics, rest, end, a.tri, np.full(len(rest), 3.0)),
            protected=floor(metrics, rest, end, a.tri, np.where(lock, 0.0, 3.0)),
        )
    return rows


if __name__ == "__main__":
    out = test.RUNS / ("ws5_spike_floor_" + str(time.time_ns()))
    out.mkdir()
    print(out, flush=True)
    with (out / "conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        rows = run()
    save(out / "screening.json", rows)
    for key in ("BustierXL@1", "PlusOnBaphomet@1"):
        row = rows[key]
        print(
            key,
            row["edge"],
            round(float(row["rest"]), 3),
            [round(float(t["length"]), 3) for t in row["stages"].values()][:8],
            row["highest_ratio"]["edge"],
            row["protected"],
        )
