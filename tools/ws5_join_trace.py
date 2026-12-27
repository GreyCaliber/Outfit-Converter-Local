"""Trace the two Imperial Light parts together, requiring exact frozen L7 parity."""

import os
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "bench")]
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"

# Load NumPy only after matching the single-threaded B1 worker.
import numpy as np  # noqa: E402
from tools import ws5_attachment as test, ws5_l7, ws5_path_b, ws5_upstream  # noqa: E402
from tools.ws5_p1b import Guard  # noqa: E402
from tools.ws5_p0 import save, require  # noqa: E402


def replay(d, a, b, engine, stress, *, observe=None, trial=False):
    c, m = b.Converter, b.MorphEngine
    panel = a.report["panel"]
    args = d.v, d.normals, d.tri
    sg = c.ShapeGeom(*args, c.build_mesh_topology(*args), engine.compute_armor_binding(*args), False, None)
    judge = Guard(b, dict(reference=vars(engine.ref), sg=vars(sg)), d.body, d.cfg)
    judge.oracle["vert_ok"] = d.eligible
    fields, editable = {}, set()
    for k in c.compute_needed_sliders(engine, stress, True):
        if k in engine.ref.slider_deltas and (
            k not in d.orig or (c.PATCH_EXISTING_SLIDERS and c.should_upgrade_existing_slider(k))
        ):
            fields[k] = engine.conform_single_slider_delta(
                *args, sg.topo, sg.binding, k, existing_delta=d.orig.get(k), is_body=False
            )
            if k not in d.orig and np.max(abs(fields[k])) <= 1e-5:
                del fields[k]
                continue
            editable.add(k)
        elif k in d.orig:
            fields[k] = d.orig[k].copy()
    steps = {"original": d.orig}

    def record(name, data):
        steps[name] = ws5_l7.pre_fields(data, editable, d.disk, None, m, d.orig)

    record("conform", fields)
    for k in sorted(editable):
        delta, changed = c.limit_delta_stretch(d.v, sg.topo, fields[k], c.STRETCH_LIMIT_RATIO, binding=sg.binding)
        if changed:
            fields[k] = delta
    record("single_stretch", fields)

    def rounds(local, shape, raw, *other):
        first = "stress" not in steps
        if not first:
            record("pose_stretch", raw)
        if first and observe is not None:
            from unittest.mock import patch

            calibrate = local.calibrate_stacked_stress_pose

            def capture(*args, **kwargs):
                before = {n: v.copy() for n, v in raw.items()}
                result = calibrate(*args, **kwargs)
                observe(local, args[6], before, raw, editable)
                return result

            with patch.object(local, "calibrate_stacked_stress_pose", capture):
                res = c.run_stress_rounds(local, shape, raw, *other)
        else:
            res = c.run_stress_rounds(local, shape, raw, *other)
        record("stress" if first else "recalibrated", raw)
        return res

    raw = ws5_upstream.replay(c, engine, sg, fields, editable, stress, rounds=rounds)
    record("pre", raw)
    steps.setdefault("pose_stretch", steps["pre"])
    steps.setdefault("recalibrated", steps["pre"])
    pre = a.stack(d.v, steps["pre"])
    active = np.ones(len(d.v), bool)
    movement = ws5_path_b.movement(
        np.load(d.folder / "h9b.npy")[:, active], pre[:, active], d.control[:, active], panel
    )
    require(trial or movement == a.report["trials"][d.key]["displacement"], "pre mismatch " + d.key)
    _, stats, aux = ws5_l7.apply(
        engine,
        sg,
        raw,
        editable,
        stress,
        m.stack_weighted_deltas,
        judge=judge,
        panel=panel,
        fixed=d.disk,
        authored=d.orig,
        morph=m,
    )
    if trial:
        require(not stats["solver_failed"] and not stats["new_confirmed_vs_pre"], "Unsafe L7 projection")
        steps["L7"] = aux.decoded
        return steps
    require(
        np.array_equal(aux.actual, d.control)
        and ws5_path_b.inventory(aux.decoded) == ws5_path_b.inventory(d.disk),
        "L7 mismatch",
    )
    steps["L7"] = d.disk
    return steps


def main():
    out = test.RUNS / ("ws5_join_trace_" + str(time.time_ns()))
    out.mkdir()
    print(out, flush=True)
    with (out / "conversion.log").open("w") as log, redirect_stdout(log):
        a, f, b, _, _, engine, stress = test.load_case()
        panel = a.report["panel"]
        x, y = test.anchors(a.v, a.tri, f.v, f.tri)
        u, v = [replay(part, a, b, engine, stress) for part in (a, f)]
        data = {}
        for step in ["original", "conform", "single_stretch", "stress", "pose_stretch", "recalibrated", "L7"]:
            pts = a.stack(a.v, u[step])
            data[step] = {}
            for i, p in enumerate(panel):
                r = test.contributions(x, y, u[step], v[step], p["weights"])
                r.update(b.Metrics.compute_distortion(a.v, pts[i], a.tri))
                data[step][p["pose_key"]] = r
        save(out / "screening.json", data)
    for step, rows in data.items():
        print(
            step,
            [
                (round(float(rows[k]["rms"]), 3), rows[k]["spike_verts"])
                for k in ["BustierXL@1", "PlusOnBaphomet@1"]
            ],
        )


if __name__ == "__main__":
    main()
