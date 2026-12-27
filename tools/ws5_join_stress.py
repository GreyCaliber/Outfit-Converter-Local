"""Offline stress screens. A3 join, A6 veto, A7–A10 pairs, A11/A12 guards, A13 routing and A14–A16 conform."""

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


def rms_terms(x, before, after, target):
    """Split the RMS difference by vertex using the difference of squares."""
    u, v = x @ before - target, x @ after - target
    denom = rms(u) + rms(v)
    if not denom:
        return np.zeros(len(before))
    terms = ((after - before) * (x.T @ (v + u))).sum(1) / (len(x) * denom)
    require(abs(terms.sum() - (rms(v) - rms(u))) < 1e-6, "RMS decomposition")
    return terms


def diagnose(a, f, metrics, x, y, matrix, winter, snapshots, candidate):
    paired = matrix.any(0)
    incident = paired[a.tri].any(1)
    ring = np.zeros(len(paired), bool)
    ring[a.tri[incident]] = True
    ring &= ~paired
    zones = dict(paired=paired, neighbors=ring, other=~(paired | ring))
    target = y @ f.control[winter]

    def compare(old, new):
        terms = rms_terms(x, old, new, target)
        return dict(
            gap=rms(x @ new - target) - rms(x @ old - target),
            zones={k: terms[v].sum() for k, v in zones.items()},
            vertices=terms.tolist(),
        )

    def folds(pts):
        return metrics.compute_folds(a.v, pts, a.tri)["fold_mask"]

    rows = []
    for control, trial in zip(*snapshots):
        require(control[0] == trial[0], "Limiter order")
        row = dict(pose=trial[0], before=compare(control[1], trial[1]), after=compare(control[2], trial[2]))
        for label, (_, start, end, projections) in zip(("control", "trial"), (control, trial)):
            travel = np.linalg.norm(end - start, axis=1)
            row[label] = dict(
                travel=travel.tolist(),
                projected=projections,
                added=np.flatnonzero(folds(end) & ~folds(start)).tolist(),
                removed=np.flatnonzero(folds(start) & ~folds(end)).tolist(),
            )
        rows.append(row)
    require(len(rows) == len(snapshots[0]) == len(snapshots[1]), "Missing limiter calls")
    ramp = []
    for old, new in zip(a.control[:22], candidate[:22]):
        u, v = folds(old), folds(new)
        ramp.append(dict(added=np.flatnonzero(v & ~u).tolist(), removed=np.flatnonzero(u & ~v).tolist()))
    return dict(
        stages=rows,
        final=compare(a.control[winter].astype(float), candidate[winter].astype(float)),
        ramp=ramp,
        incident=np.flatnonzero(incident).tolist(),
        tri=a.tri.tolist(),
        neighbors=np.flatnonzero(ring).tolist(),
    )


def winter_harm(metrics, rest, tri, before, after):
    """Check the whole strap, including triangles remote from the short edges."""
    u, v = metrics.unique_edges(tri)
    short = np.linalg.norm(rest[u] - rest[v], axis=1) < 0.55
    u, v = u[short], v[short]
    reasons = []
    for i, (old, new) in enumerate(zip(before, after)):
        a = np.linalg.norm(old[u] - old[v], axis=1)
        b = np.linalg.norm(new[u] - new[v], axis=1)
        if np.any(b > np.maximum(a, metrics.SPIKE_MIN_LEN) + 2e-5):
            reasons.append((i, "short"))
        for fn, key in [(metrics.compute_spikes, "spike_mask"), (metrics.compute_folds, "fold_mask")]:
            if np.any(fn(rest, new, tri)[key] & ~fn(rest, old, tri)[key]):
                reasons.append((i, key))
    return reasons


def route_step(weights, change, cap=0.15):
    """Cancel Winter ramp response while retaining Winter base and Plus response."""
    rhs = np.zeros((len(weights), 3))
    rhs[0] = -weights[0] @ change
    correction = np.linalg.lstsq(weights, rhs, rcond=1e-9)[0]
    if not np.allclose(weights @ correction, rhs, atol=1e-7, rtol=0):
        return np.zeros_like(change)
    return correction * min(1.0, cap / max(1e-10, abs(correction).max()))


def run(experiment="A3", diagnostic=False):
    import ActiveSetClear as asc

    early = experiment in ("A14", "A15", "A16")
    veto = experiment == "A6"
    cross = experiment in ("A11", "A12", "A13")
    bounded = experiment in ("A9", "A10")
    both = bounded or experiment == "A8"
    paired = both or experiment == "A7"
    require(early or veto or cross or paired or experiment == "A3", "Unknown experiment")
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

    snapshots = ([], [])
    original_limit = type(engine)._limit_pose_spikes

    def observe_limit(local, *args, **kwargs):
        name = next(p["name"] for p in stress if p["weights"] == args[5])
        if name not in {"BustierXL", "WinterOnBustier", "PlusOnBaphomet"}:
            return original_limit(local, *args, **kwargs)
        fields = args[3]
        old = {n: d.copy() for n, d in fields.items()}
        mods = original_limit(local, *args, **kwargs)
        # Project limiter-only changes onto the final control edge direction.
        j, k = 12, 21
        axis = a.control[winter, j].astype(float) - a.control[winter, k]
        axis /= np.linalg.norm(axis)
        projected = {}
        for n in sorted(mods):
            delta = fields[n].astype(float) - old[n]
            projected[n] = panel[winter]["weights"].get(n, 0.0) * ((delta[j] - delta[k]) @ axis)
        snapshots[int(isinstance(fields, PairedFields))].append(
            (
                name,
                old,
                {n: d.copy() for n, d in fields.items()},
                projected,
            )
        )
        return mods

    if diagnostic:
        require(bounded, "Use --bounded or --bounded-slack for diagnostics")
        with patch.object(type(engine), "_limit_pose_spikes", observe_limit):
            trace.replay(a, a, b, engine, stress, observe=control)
    elif not early:
        trace.replay(a, a, b, engine, stress, observe=control)
    modified = {}

    def adjust(local, name, before, raw, editable):
        start, end = relative(len(events), name, before, raw, editable)
        event = dict(pose=name, before=rms(start[winter]), after=rms(end[winter]))
        events.append(event)
        if early or veto or paired or cross or name != "PlusOnBaphomet" or modified:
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
    if early:
        from tools.ws5_conform_screen import screen

        steps, pair_log, touched = screen(
            experiment,
            a,
            f,
            b,
            engine,
            stress,
            allowed,
            lock | freeze,
            groups,
            matrix,
            x,
            y,
            control,
            adjust,
            posed,
            writable,
        )
        modified.update(
            hold=[i for i, p in enumerate(panel) if p.get("t") == 0 or p["pose_key"].startswith("Tier3:")],
            touched=touched,
        )
    elif veto or paired or cross:
        limit = observe_limit if diagnostic else original_limit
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
            if cross:
                indices = [
                    i
                    for i, p in enumerate(panel)
                    if p["pose_key"] in {"BustierXL@0", "WinterOnBustierExact@1", "BustierXL@1"}
                ]
                require(len(indices) == 3, "Missing Winter guard")
                entry = {n: d.copy() for n, d in raw.items()}
                reference = posed(a, entry, writable)[indices]
                if experiment == "A13":
                    mods = set(original_limit(local, *args, **kwargs))
                    prior = posed(a, raw, writable)
                    held = [
                        i
                        for i, p in enumerate(panel)
                        if p["pose_key"] == "BustierXL@0" or p["pose_key"].startswith("Plus")
                    ]
                    routed = set()
                    for ids in groups.values():
                        if (lock[ids] | freeze[ids]).any():
                            continue
                        names = sorted(
                            n
                            for n in allowed.intersection(eligible)
                            if raw[n][ids].any(1).all() and entry[n][ids].any(1).all()
                        )
                        if not names:
                            continue
                        step = np.array([(raw[n][ids] - entry[n][ids]).mean(0) for n in names])
                        if not step.any():
                            continue
                        weights_matrix = np.array(
                            [
                                [p.get(n, 0.0) for n in names]
                                for p in [panel[i]["weights"] for i in [winter, *held]] + [plus]
                            ]
                        )
                        correction = route_step(weights_matrix, step)
                        for n, d in zip(names, correction):
                            if abs(d).max() > 1e-8:
                                raw[n][ids] += d
                                routed.add(n)
                    modified["touched"].extend(sorted(routed))
                    actual = posed(a, raw, writable)
                    pair_log.append(
                        dict(
                            routed=sorted(routed),
                            held_peak=np.linalg.norm(actual[held] - prior[held], axis=-1).max(),
                            before=np.linalg.norm(matrix @ reference[indices.index(winter)], axis=1).tolist(),
                            proposed=np.linalg.norm(matrix @ prior[winter], axis=1).tolist(),
                            after=np.linalg.norm(matrix @ actual[winter], axis=1).tolist(),
                        )
                    )
                    return mods | routed
                if experiment == "A12":
                    # Evaluate the complete proposal on an isolated copy. A veto
                    # leaves every field exactly as it entered the limiter.
                    mods = original_limit(local, *args[:3], entry, *args[4:], **kwargs)
                    proposed = posed(a, entry, writable)[indices]
                    reasons = winter_harm(b.Metrics, a.v, a.tri, reference, proposed)
                    pair_log.append(
                        dict(
                            guards=[panel[i]["pose_key"] for i in indices],
                            reasons=reasons,
                            before=np.linalg.norm(matrix @ reference[indices.index(winter)], axis=1).tolist(),
                            proposed=np.linalg.norm(
                                matrix @ proposed[indices.index(winter)], axis=1
                            ).tolist(),
                        )
                    )
                    if reasons:
                        modified["touched"].extend(sorted(mods))
                        return set()
                    raw.update(entry)
                    return mods
                shared = sorted(
                    n
                    for n in allowed.intersection(eligible)
                    if any(panel[i]["weights"].get(n, 0) for i in indices)
                )
                measure = local._compute_pushout_vector
                attempts = []

                def checked_cross(*params, **kw):
                    require(kw.get("num_iters") == 1, "Unexpected clip check")
                    changes = {}
                    for n in shared:
                        delta = raw[n] - entry[n]
                        if not delta.any():
                            continue
                        for ids in groups.values():
                            if (lock[ids] | freeze[ids]).any() or np.ptp(delta[ids], axis=0).max() > 1e-6:
                                delta[ids] = 0
                        if delta.any():
                            changes[n] = delta
                    if changes:
                        original = {n: raw[n].copy() for n in changes}
                        trials = []
                        for scale in (1.0, 0.5, 0.25, 0.125, 0.0625, 0.0):
                            for n, d in changes.items():
                                raw[n] = original[n].copy()
                                ids = d.any(1)
                                if scale != 1.0:
                                    raw[n][ids] = entry[n][ids] + scale * d[ids]
                            reasons = winter_harm(
                                b.Metrics, a.v, a.tri, reference, posed(a, raw, writable)[indices]
                            )
                            trials.append(dict(scale=scale, reasons=reasons))
                            if not reasons:
                                break
                        attempts.append(trials)
                        if scale != 1.0:
                            modified["touched"].extend(changes)
                    current = a.v + b.MorphEngine.stack_weighted_deltas(raw, weights, a.v)
                    return measure(*params[:6], current, *params[7:], **kw)

                with patch.object(local, "_compute_pushout_vector", checked_cross):
                    mods = original_limit(local, *args, **kwargs)
                pair_log.append(
                    dict(
                        guards=[panel[i]["pose_key"] for i in indices],
                        attempts=attempts,
                        before=np.linalg.norm(matrix @ reference[indices.index(winter)], axis=1).tolist(),
                        after=np.linalg.norm(matrix @ posed(a, raw, writable)[winter], axis=1).tolist(),
                    )
                )
                return mods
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
    require(len(baseline) == len(fitting), "Unpaired rounds")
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
    if diagnostic:
        for events_list in snapshots:
            for i, (name, start, end, projection) in enumerate(events_list):
                events_list[i] = (
                    name,
                    posed(a, start, writable)[winter].astype(float),
                    posed(a, end, writable)[winter].astype(float),
                    projection,
                )
        result["diagnostic"] = diagnose(a, f, b.Metrics, x, y, matrix, winter, snapshots, a.stack(a.v, disk))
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
        ("--cross", "A11"),
        ("--cross-veto", "A12"),
        ("--route", "A13"),
        ("--conform", "A14"),
        ("--conform-follow", "A15"),
        ("--conform-shared", "A16"),
    ]:
        group.add_argument(flag, dest="experiment", action="store_const", const=label, help=label)
    parser.add_argument("--diagnostic", action="store_true")
    args = parser.parse_args()
    out = test.RUNS / ("ws5_join_stress_" + str(time.time_ns()))
    out.mkdir()
    print(out, flush=True)
    with (out / "conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        result = run(args.experiment, args.diagnostic)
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
