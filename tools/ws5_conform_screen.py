"""Offline Plus conform experiment. Keep the production smoother untouched."""

from unittest.mock import patch
import numpy as np


def protect_short(rest, edges, before, after, protected, groups, follow=False, shared=False):
    """Undo differential smoothing on overstretched short edges of generated fields."""
    u, v = edges

    def length(points):
        return np.linalg.norm(points[u] - points[v], axis=1)

    base = length(rest)
    bad = (base < 0.55) & (
        length(rest + after) > np.maximum(length(rest + before), 3 * np.maximum(base, 0.25)) + 1e-5
    )
    touched = np.zeros(len(rest), bool)
    touched[u[bad]] = touched[v[bad]] = True
    target = before.copy()
    if follow or shared:
        # Keep the transported relative vector when only one endpoint is editable.
        offsets = np.zeros_like(before)
        counts = np.zeros(len(rest), int)
        for i, j in ((u, v), (v, u)):
            mask = bad & ~protected[i] & protected[j]
            np.add.at(offsets, i[mask], (after - before)[j[mask]])
            np.add.at(counts, i[mask], 1)
            if shared:
                free = bad & ~protected[i] & ~protected[j]
                change = after - before
                np.add.at(offsets, i[free], (change[i[free]] + change[j[free]]) * 0.5)
                np.add.at(counts, i[free], 1)
        target += offsets / np.maximum(counts[:, None], 1)
    result = after.copy()
    for ids in groups.values():
        if not touched[ids].any() or protected[ids].any():
            continue
        correction = target[ids] - after[ids]
        if np.ptp(correction, axis=0).max() < 1e-6 and np.array_equal(target[ids].any(1), after[ids].any(1)):
            result[ids] = target[ids]
    return result


def screen(
    experiment,
    a,
    f,
    b,
    engine,
    stress,
    allowed,
    protected,
    groups,
    matrix,
    x,
    y,
    control,
    adjust,
    posed,
    writable,
):
    from tools import ws5_join_trace as trace
    from tools.ws5_p0 import require

    panel = a.report["panel"]
    plus = next(i for i, p in enumerate(panel) if p["pose_key"] == "PlusOnBaphomet@1")
    winter = next(i for i, p in enumerate(panel) if p["pose_key"] == "BustierXL@1")
    edges = b.Metrics.unique_edges(a.tri)
    conform = engine.conform_single_slider_delta
    smooth = engine._smooth_delta_outliers
    data = {}
    touched = []
    for label, observer in [("L7", control), (experiment, adjust)]:
        sliders, stages = {}, {}
        data[label] = dict(sliders=sliders, stages=stages)

        def capture(*args, **kwargs):
            name = args[5]
            weight = panel[plus]["weights"].get(name, 0)
            if name not in allowed or not weight or name in a.orig or panel[winter]["weights"].get(name, 0):
                return conform(*args, **kwargs)

            def record(delta, *other, **options):
                normal = smooth(delta, *other, **options)
                result = normal
                if label != "L7":
                    result = protect_short(
                        a.v,
                        edges,
                        delta,
                        normal,
                        protected,
                        groups,
                        follow=label == "A15",
                        shared=label == "A16",
                    )
                    if not np.array_equal(normal, result):
                        touched.append(name)
                sliders[name] = dict(
                    weight=weight,
                    changed=np.flatnonzero((normal != result).any(1)).tolist(),
                    before=(weight * (matrix @ delta)).tolist(),
                    after=(weight * (matrix @ result)).tolist(),
                )
                return result

            with patch.object(engine, "_smooth_delta_outliers", record):
                return conform(*args, **kwargs)

        def measure(key, pts):
            stages[key] = {}
            for i in (plus, winter):
                d = x @ pts[i] - y @ f.control[i]
                stats = b.Metrics.compute_distortion(a.v, pts[i], a.tri)
                stages[key][panel[i]["pose_key"]] = dict(
                    lengths=np.linalg.norm(matrix @ pts[i], axis=1).tolist(),
                    rms=np.sqrt(np.mean((d * d).sum(1))),
                    spikes=stats["spike_verts"],
                    folds=stats["fold_tris"],
                )

        def observe(local, name, before, raw, editable):
            observer(local, name, before, raw, editable)
            measure(str(len(stages) + 1) + "_" + name, posed(a, raw, editable))

        with patch.object(engine, "conform_single_slider_delta", capture):
            steps = trace.replay(a, a, b, engine, stress, observe=observe, trial=label != "L7")
        for key in ("original", "conform", "single_stretch", "stress", "L7"):
            measure(key, a.stack(a.v, steps[key]))
        if label == "L7":
            require(writable, "Missing control fields")
    require(touched and set(touched) <= writable, "Invalid conform intervention")
    return steps, data, touched
