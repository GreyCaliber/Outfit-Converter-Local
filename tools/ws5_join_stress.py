"""Offline stress screens. A3 join correction, A6 veto or A7–A10 paired movement."""

import argparse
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


def rms(v):
    return np.sqrt(np.mean(np.sum(v**2, axis=-1)))


def apply_change(local, raw, proposed, names):
    """Invalidate Converter's pose cache and its now-stale final clearance measurement."""
    touched = {n for n in names if not np.array_equal(proposed[n], raw[n])}
    if touched:
        for n in touched:
            raw[n] = proposed[n]
        local.last_modified_sliders = local.last_modified_sliders.union(touched)
        local.last_final_check = None
    return sorted(touched)


def veto_mask(rest, before, after, edges, protected, groups):
    """Roll back the limiter on both ends of short edges it stretched past 4u."""
    u, v = edges

    def lengths(points):
        return np.linalg.norm(points[u] - points[v], axis=1)

    bad = (lengths(rest) < 0.55) & (lengths(after) > np.maximum(4.0, lengths(before) + 1e-5))
    mask = np.zeros(len(rest), bool)
    mask[u[bad]] = mask[v[bad]] = True
    for ids in groups.values():
        if mask[ids].any():
            mask[ids] = not protected[ids].any()
    return mask & ~protected


class PairedFields(dict):
    """Project each limiter write before its clip check, including retry proposals."""

    def __init__(self, fields, allowed, pairs, protected):
        super().__init__(fields)
        self.start = fields
        self.allowed = allowed
        self.pairs = pairs
        self.protected = protected
        self.projected = set()

    def __setitem__(self, name, value):
        if name in self.allowed:
            base = self.start[name]
            value = value.copy()
            for ids in self.pairs:
                delta = value[ids] - base[ids]
                if self.protected[ids].any() or not base[ids].any(axis=1).all():
                    paired = base[ids]
                elif np.ptp(delta, axis=0).max() < 1e-6:
                    continue  # Already paired, including restoration of a saved iteration.
                else:
                    paired = base[ids] + delta.mean(axis=0)
                    if not paired.any(axis=1).all():
                        paired = base[ids]
                if not np.array_equal(value[ids], paired):
                    self.projected.add(name)
                    value[ids] = paired
        super().__setitem__(name, value)


def local_guard(metrics, rest, tri, anchors, targets, before, after, allowance=0.0):
    """Compare incident geometry and rest-crossing samples at both full endpoints."""
    old = np.linalg.norm(anchors @ before - targets, axis=-1)
    new = np.linalg.norm(anchors @ after - targets, axis=-1)
    if old.size and np.any(new.max(axis=1) > old.max(axis=1) + allowance + 2e-5):
        return "peak"
    if old.size and np.any((new**2).mean(axis=1) > (np.sqrt((old**2).mean(axis=1)) + allowance) ** 2 + 2e-5):
        return "rms"
    for p, q in zip(before, after):

        def normal(v):
            a, b, c = v[tri].transpose(1, 0, 2)
            return np.cross(b - a, c - a)

        if np.any((normal(p) * normal(q)).sum(axis=1) <= 0):
            return "turn"
        hi, lo = metrics.deformation_scales(rest, p, tri)
        high, low = metrics.deformation_scales(rest, q, tri)
        if np.any(low < np.minimum(lo, metrics.CRUSH_MIN_SCALE) - 1e-5):
            return "crush"
        if np.any(
            high / np.maximum(low, 1e-6) > np.maximum(hi / np.maximum(lo, 1e-6), metrics.SMEAR_ANISO) + 1e-5
        ):
            return "smear"
    return None


def bound_pairs(fields, positions, rest, tri, x, targets, metrics, log, allowance=0.0):
    """Backtrack each common translation before the limiter measures clipping."""
    for ids in fields.pairs:
        starts = {
            n: fields.start[n][ids]
            for n in sorted(fields.allowed & fields.keys())
            if not np.array_equal(fields[n][ids], fields.start[n][ids])
        }
        if not starts:
            continue
        delta = {n: fields[n][ids] - v for n, v in starts.items()}

        def set_scale(scale):
            for n, v in starts.items():
                fields[n][ids] = v + scale * delta[n]

        set_scale(0.0)
        reference = positions(fields)
        hit = x[:, ids].any(axis=1)
        faces = tri[np.isin(tri, ids).any(axis=1)]
        reasons = []
        for scale in (1.0, 0.5, 0.25, 0.125, 0.0625):
            set_scale(scale)
            reason = local_guard(
                metrics, rest, faces, x[hit], targets[:, hit], reference, positions(fields), allowance
            )
            if reason is None:
                break
            reasons.append(reason)
        else:
            scale = 0.0
            set_scale(scale)
        log.append(dict(ids=ids.tolist(), scale=scale, reasons=reasons))


def run(experiment="A3"):
    import ActiveSetClear as asc

    veto = experiment == "A6"
    bounded = experiment in ("A9", "A10")
    both = bounded or experiment == "A8"
    paired = both or experiment == "A7"
    allowance = 0.25 if experiment == "A10" else 0.0

    a, f, b, judge, sg, engine, stress = test.load_case()
    x, y = test.anchors(a.v, a.tri, f.v, f.tri)
    require(len(x) and np.allclose(x @ a.v, y @ f.v, atol=1e-6, rtol=0), "Invalid rest anchors")
    panel = a.report["panel"]
    (winter,) = [i for i, p in enumerate(panel) if p["pose_key"] == "BustierXL@1"]
    lock, freeze = asc.compute_lock_and_freeze(engine, sg, judge.rest, k_vert=0)
    groups, _ = asc._build_coupled_groups(
        len(a.v), sg.topo, sg.binding, engine._get_tube_couples(a.v, sg.topo, sg.binding, sg.normals)
    )
    allowed = set(a.report["trials"][a.key]["sliders"]) - asc.tier3_sliders(stress)
    fitting, baseline, events = [], [], []

    def posed(part, data, editable):
        fields = trace.ws5_l7.pre_fields(data, editable, part.disk, None, b.MorphEngine, part.orig)
        return a.stack(part.v, fields)

    def record_fitting(local, name, before, raw, editable):
        fitting.append((name, y @ posed(f, before, editable), y @ posed(f, raw, editable)))

    trace.replay(f, a, b, engine, stress, observe=record_fitting)

    def relative(i, name, before, raw, editable):
        key, start, end = fitting[i]
        require(key == name, "Calibration order changed")
        return x @ posed(a, before, editable) - start, x @ posed(a, raw, editable) - end

    writable = set()

    def control(local, name, before, raw, editable):
        writable.update(editable)
        start, end = relative(len(baseline), name, before, raw, editable)
        baseline.append(
            dict(
                pose=name,
                before=rms(start[winter]),
                after=rms(end[winter]),
                step=rms(end[winter] - start[winter]),
            )
        )

    trace.replay(a, a, b, engine, stress, observe=control)
    require(len(baseline) == len(fitting), "Unpaired rounds")
    modified = {}

    def adjust(local, name, before, raw, editable):
        start, end = relative(len(events), name, before, raw, editable)
        event = dict(pose=name, before=rms(start[winter]), after=rms(end[winter]))
        events.append(event)
        if veto or paired or name != "PlusOnBaphomet" or modified:
            return
        names = sorted(allowed & editable & raw.keys() & a.disk.keys())
        proposed, hold = test.propose(
            a, x, y, f.control, lock, freeze, groups, names, relative=start - end, fields=raw
        )
        for n in names:
            changed = (raw[n] != proposed[n]).any(1)
            require(not changed[lock | freeze].any(), "Protected row changed")
            require(np.array_equal(raw[n].any(1), proposed[n].any(1)), "Sparse row changed")
        touched = apply_change(local, raw, proposed, names)
        require(touched, "No intervention")
        modified.update(hold=hold, touched=touched)
        _, adjusted = relative(len(events) - 1, name, before, raw, editable)
        event.update(
            adjusted=rms(adjusted[winter]), held_peak=np.linalg.norm((adjusted - end)[hold], axis=-1).max()
        )

    vetoes = []
    matrix, _ = test.short_edges(a, b.Metrics)
    pair_log = []
    if veto or paired:
        limit = type(engine)._limit_pose_spikes
        (plus,) = [p["weights"] for p in stress if p["name"] == "PlusOnBaphomet"]
        modified.update(
            hold=[i for i, p in enumerate(panel) if p.get("t") == 0 or p["pose_key"].startswith("Tier3:")],
            touched=[],
        )

        def guarded(local, *args, **kwargs):
            raw, eligible, weights = args[3:6]
            name = next(p["name"] for p in stress if p["weights"] == weights)
            if weights != plus and not (both and name in {"BustierXL", "WinterOnBustier"}):
                return limit(local, *args, **kwargs)
            if paired:
                u, v = np.where(matrix > 0)[1], np.where(matrix < 0)[1]
                tubes = engine._get_tube_couples(a.v, sg.topo, sg.binding, sg.normals)
                if tubes is not None:
                    u, v = np.r_[u, tubes[0]], np.r_[v, tubes[1]]
                merged, _ = asc._build_coupled_groups(len(a.v), sg.topo, sg.binding, (u, v))
                pairs = [ids for ids in merged.values() if matrix[:, ids].any()]
                fields = PairedFields(raw, allowed, pairs, lock | freeze)

                def lengths(data):
                    pts = posed(a, data, writable)[winter]
                    return np.linalg.norm(matrix @ pts, axis=1).tolist()

                attempts = []
                if bounded:
                    endpoints = [
                        i for i, p in enumerate(panel) if p["pose_key"] in ("BustierXL@1", "PlusOnBaphomet@1")
                    ]
                    measure = local._compute_pushout_vector

                    def positions(data):
                        return posed(a, data, writable)[endpoints].astype(float)

                    def checked(*params, **kw):
                        require(kw.get("num_iters") == 1, "Unexpected limiter check")
                        bound_pairs(
                            fields,
                            positions,
                            a.v,
                            a.tri,
                            x,
                            y @ f.control[endpoints],
                            b.Metrics,
                            attempts,
                            allowance,
                        )
                        current = a.v + b.MorphEngine.stack_weighted_deltas(fields, weights, a.v)
                        return measure(*params[:6], current, *params[7:], **kw)

                    with patch.object(local, "_compute_pushout_vector", checked):
                        mods = limit(local, *args[:3], fields, *args[4:], **kwargs)
                else:
                    mods = limit(local, *args[:3], fields, *args[4:], **kwargs)
                pair_log.append(
                    dict(
                        pose=name,
                        attempts=attempts,
                        before=lengths(raw),
                        after=lengths(fields),
                        projected=sorted(fields.projected),
                    )
                )
                modified["touched"].extend(sorted(fields.projected))
                raw.update(fields)
                return mods
            saved = {n: raw[n].copy() for n in eligible if n in allowed}

            def current():
                return a.v + b.MorphEngine.stack_weighted_deltas(raw, weights, a.v)

            start = current()
            mods = limit(local, *args, **kwargs)
            mask = veto_mask(a.v, start, current(), b.Metrics.unique_edges(a.tri), lock | freeze, groups)
            vetoes.append(np.flatnonzero(mask).tolist())
            for n in sorted(mods & saved.keys()):
                if not np.array_equal(raw[n][mask], saved[n][mask]):
                    raw[n][mask] = saved[n][mask]
                    modified["touched"].append(n)
            return mods

        with patch.object(type(engine), "_limit_pose_spikes", guarded):
            steps = trace.replay(a, a, b, engine, stress, observe=adjust, trial=True)
        require(modified["touched"], "No limiter intervention")
    else:
        steps = trace.replay(a, a, b, engine, stress, observe=adjust, trial=True)
    disk = steps["L7"]
    changed = sorted(n for n in disk if not np.array_equal(disk[n], a.disk[n]))
    regressions = test.slider_audit(b.Metrics, a, disk, changed)
    result = test.assess(
        a,
        f,
        b,
        judge,
        x,
        y,
        lock,
        freeze,
        groups,
        disk,
        modified["hold"],
        dict(changed_sliders=changed, intervention=modified["touched"]),
        regressions,
        [],
        experiment,
        upstream=True,
    )
    if not set(changed) <= allowed:
        result["rejected"].append(dict(reasons=["protected"], sliders=sorted(set(changed) - allowed)))
        result["selected"] = "L7"
    result.update(
        allowance=allowance,
        pair_log=pair_log,
        calibration=baseline,
        trial=events,
        vetoes=vetoes,
        edges=[np.flatnonzero(row).tolist() for row in matrix],
        lengths=np.linalg.norm(matrix @ a.stack(a.v, disk), axis=-1).tolist(),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    parser.set_defaults(experiment="A3")
    for flag, label in [
        ("--veto", "A6"),
        ("--paired", "A7"),
        ("--paired-both", "A8"),
        ("--bounded", "A9"),
        ("--bounded-slack", "A10"),
    ]:
        group.add_argument(flag, dest="experiment", action="store_const", const=label, help=label)
    args = parser.parse_args()
    out = test.RUNS / ("ws5_join_stress_" + str(time.time_ns()))
    out.mkdir()
    print(out, flush=True)
    with (out / "conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        result = run(args.experiment)
    save(out / "screening.json", result)
    for label, rows in result["rows"].items():
        print(
            label,
            [
                (r["pose_key"], round(r["anchor_rms"], 3), r["spike_verts"])
                for r in rows
                if r["pose_key"] in ("BustierXL@1", "PlusOnBaphomet@1")
            ],
        )
    print(
        result["selected"],
        len(result["rejected"]),
        "flags,",
        len(result["slider_regressions"]),
        "slider flags",
    )
