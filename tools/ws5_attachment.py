"""Offline Imperial Light strap attachment screen on frozen B1. Never exports a mod."""

import argparse
import hashlib
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "bench")]

from tools.ws5_p0 import read, require, save  # noqa: E402
from tools.ws5_fit_f1 import B1, RUNS  # noqa: E402
from tools.ws5_path_b_ab import METRICS, totals  # noqa: E402


def pierce(a, ta, b, tb):
    """Proper edge/face intersections as two rest-space interpolation matrices."""
    edges = np.unique(np.sort(np.vstack([ta[:, [0, 1]], ta[:, [1, 2]], ta[:, [2, 0]]]), axis=1), axis=0)
    p, end = a[edges].astype(float).transpose(1, 0, 2)
    r, s, t = b[tb].astype(float).transpose(1, 0, 2)
    d = (end - p)[:, None]
    h = np.cross(d, t - r)
    det = (h * (s - r)).sum(-1)
    inv = np.divide(1, det, out=np.zeros_like(det), where=abs(det) > 1e-9)
    rel = p[:, None] - r
    q = np.cross(rel, s - r)
    u = (rel * h).sum(-1) * inv
    v = (d * q).sum(-1) * inv
    z = ((t - r) * q).sum(-1) * inv
    i, j = np.where((u > 0) & (v > 0) & (u + v < 1) & (z > 0) & (z < 1))
    x, y = np.zeros((len(i), len(a))), np.zeros((len(i), len(b)))
    rows = np.arange(len(i))[:, None]
    x[rows, edges[i]] = np.column_stack([1 - z[i, j], z[i, j]])
    y[rows, tb[j]] = np.column_stack([1 - u[i, j] - v[i, j], u[i, j], v[i, j]])
    return x, y


def anchors(a, ta, b, tb):
    """Track each distinct crossing edge once. Do not infer a weld from a crossing."""
    x, y = pierce(a, ta, b, tb)
    yy, xx = pierce(b, tb, a, ta)
    return np.vstack([x, xx]), np.vstack([y, yy])


def residual_floor(distance, barycentric, movable, cap=3.0):
    """Even perfect alignment of all movable corner shifts cannot beat this bound.

    The fitting is fixed. This ignores RMS, slider, contact and other constraints.
    """
    return np.maximum(0.0, distance - cap * (barycentric @ movable))


def contributions(x, y, strap, fittings, weights):
    """Signed projections onto the stacked mismatch. Missing morphs contribute zero."""
    terms = {}
    for name in sorted(weights):
        part = np.zeros((len(x), 3))
        if name in strap:
            part += x @ strap[name]
        if name in fittings:
            part -= y @ fittings[name]
        terms[name] = weights[name] * part
    total = sum(terms.values(), np.zeros((len(x), 3)))
    rms = np.sqrt((total**2).sum(axis=1).mean())
    projected = {n: (total * d).sum() / (len(x) * rms) for n, d in terms.items()} if rms else {}
    return dict(rms=rms, projected=projected)


def mode(weights, target, hold):
    """Largest signed scalar correction at target with zero response on held poses."""
    result = linprog(
        -weights[target], A_eq=weights[hold], b_eq=np.zeros(len(hold)), bounds=(-0.15, 0.15), method="highs"
    )
    require(result.success, "Mode solve failed")
    return result.x


def propose(a, x, y, fitting, locked, freeze, groups, names, *, relative=None, fields=None):
    # Fit one shared direction across Winter. Keep the two bases, Plus and Tier 3 fixed.
    panel = a.report["panel"]
    fields = a.disk if fields is None else fields
    weights = np.array([[p["weights"].get(n, 0.0) for n in names] for p in panel])
    winter = [i for i, p in enumerate(panel) if p["pose_key"] == "BustierXL@1"]
    (target,) = winter
    hold = [
        i
        for i, p in enumerate(panel)
        if not (p.get("base") == "BustierXL" and p["t"] > 0 or p["pose_key"] == "WinterOnBustierExact@1")
    ]
    # Constant shifts within coupled groups. Never create a new sparse support row.
    cols, coeff = [], []
    for ids in groups.values():
        if locked[ids].any() or freeze[ids].any() or not x[:, ids].any():
            continue
        keep = [
            j
            for j, n in enumerate(names)
            if (np.linalg.norm(fields[n][ids], axis=1) > 1e-5).all()
            and (np.linalg.norm(a.disk[n][ids], axis=1) > 1e-5).all()
        ]
        if not keep:
            continue
        c = np.zeros(len(names))
        c[keep] = mode(weights[:, keep], target, hold)
        if weights[target] @ c < 1e-6:
            continue
        cols.append(np.isin(np.arange(len(a.v)), ids))
        coeff.append(c)
    require(cols, "No supported Winter motion")
    basis = np.array(cols, float).T
    coeff = np.array(coeff)
    response = weights @ coeff.T
    disp = y @ fitting - x @ a.control if relative is None else relative
    matrix = (x @ basis)[None] * response[:, None, :]
    # Dampen differential motion across neighboring vertices.
    edges = np.unique(np.sort(a.tri[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
    diff = basis[edges[:, 0]] - basis[edges[:, 1]]
    smooth = diff[None] * response[:, None, :]
    design = np.concatenate([matrix, smooth], axis=1).reshape(-1, len(cols))
    rhs = np.concatenate([disp, np.zeros((*smooth.shape[:2], 3))], axis=1).reshape(-1, 3)
    vec = np.linalg.lstsq(design, rhs, rcond=1e-9)[0]
    vec /= np.maximum(1, np.linalg.norm(vec, axis=1, keepdims=True))
    changes = np.einsum("vg,gs,gc->svc", basis, coeff, vec)
    travel = np.linalg.norm(weights @ changes.reshape(len(names), -1), axis=1)
    scale = min(
        1.0, 0.749 * np.sqrt(len(a.v)) / max(travel.max(), 1e-9), 2.999 / max(abs(response).max(), 1e-9)
    )
    trial = dict(fields)
    for n, delta in zip(names, changes):
        trial[n] = (fields[n] + scale * delta).astype(np.float32)
    return trial, hold


def load_case():
    import Bench as b
    import ws5_replay_cache as cache
    import ws5_p1a as p1
    from ws5_matched_pose_diag import _load_orig_fields_for_target as load
    from ws5_p1b import Guard

    m, c = b.MorphEngine, b.Converter
    report = read(B1 / "screening.json")
    sweep = read(B1 / "L7" / "sweep.json")["records"]
    (row,) = [r for r in sweep if r["shape"] == "T1-strap"]
    (osp,) = (B1 / "L7").rglob(row["osp"])
    (ss,) = [
        s
        for s in c.parse_xml_safe(str(osp)).getroot().findall("SliderSet")
        if s.get("name") == row["sliderset"]
    ]
    nif = m.pynifly.NifFile(
        str(osp.parent.parent / "ShapeData" / ss.findtext("DataFolder") / ss.findtext("SourceFile"))
    )
    shapes = {shape.name: shape for shape in nif.shapes}
    panel = report["panel"]

    def stack(v, fields):
        return np.stack([v + m.stack_weighted_deltas(fields, p["weights"], v) for p in panel])

    def capture(name):
        key = row["key"].rsplit("/", 1)[0] + "/" + name
        folder = B1 / "shapes" / hashlib.sha256(key.encode()).hexdigest()[:16]
        meta = read(folder / "context.json")
        require(meta["key"] == key and not report["trials"][key]["transformed"], "Wrong shape")
        v, normals, tri, _ = m.extract_shape_data(shapes[name])
        with np.load(folder / "context.npz") as f:
            require(
                f["active"].all() and np.array_equal(v, f["v"]) and np.array_equal(tri, f["tri"]),
                "Mesh/zap mismatch",
            )
            orig = {n[9:]: f[n] for n in f.files if n.startswith("original_")}
            body, eligible = f["body"], f["eligible"]
        disk = load(c, b, osp, row["sliderset"], name, len(v), None, None)
        control = stack(v, disk)
        expected = read(folder / "expected.json")
        require(hashlib.sha256(control.tobytes()).hexdigest() == expected["poses"], "Pose mismatch")
        require(
            {n: hashlib.sha256(d.tobytes()).hexdigest() for n, d in disk.items()} == expected["fields"],
            "Field mismatch",
        )
        return SimpleNamespace(
            v=v,
            normals=normals,
            tri=tri,
            disk=disk,
            control=control,
            orig=orig,
            key=key,
            body=body,
            eligible=eligible,
            cfg=meta["cfg"],
            folder=folder,
        )

    a, f = capture("T1-strap"), capture("T1-nips")
    _, state = cache.read_bundle(RUNS / p1.P0 / "Breastplate (Bouncy)" / "pre_asc")
    ref = SimpleNamespace(**state["reference"])
    ref.base_tree = cKDTree(ref.base_verts)
    ref.base_tri_tree = cKDTree(ref.base_tri_centers, balanced_tree=False)
    engine = c.MorphConformEngine(ref, **state["options"])
    args = a.v, a.normals, a.tri
    sg = c.ShapeGeom(*args, c.build_mesh_topology(*args), engine.compute_armor_binding(*args), False, None)
    judge = Guard(b, dict(reference=state["reference"], sg=vars(sg)), a.body, a.cfg)
    judge.oracle["vert_ok"] = a.eligible
    a.report, a.stack, a.sweep = report, stack, row["per_pose"]
    return a, f, b, judge, sg, engine, state["stress"]


def slider_audit(metrics, a, disk, names):
    keys = ("spike_verts", "fold_tris", "crush", "smear", "stretch_edges", "worst_edge_stretch")
    bad = {}
    for name in names:
        old, new = [metrics.compute_distortion(a.v, a.v + d[name], a.tri) for d in (a.disk, disk)]
        diff = {k: [old[k], new[k]] for k in keys if new[k] > old[k] + 1e-6}
        if diff:
            bad[name] = diff
    return bad


def short_edges(a, metrics):
    """Restore short edges stretched by the Winter ramp toward their base vectors."""
    panel = a.report["panel"]
    base, target = [
        next(i for i, p in enumerate(panel) if p["pose_key"] == k) for k in ("BustierXL@0", "BustierXL@1")
    ]
    u, v = metrics.unique_edges(a.tri)
    rest = np.linalg.norm(a.v[u] - a.v[v], axis=1)
    length = np.linalg.norm(a.control[target, u] - a.control[target, v], axis=1)
    mask = (
        (rest < 0.55)
        & (length > metrics.SPIKE_MIN_LEN)
        & (length > metrics.SPIKE_MIN_RATIO * np.maximum(rest, metrics.SPIKE_REST_FLOOR))
    )
    require(mask.any(), "No stretched short edges")
    matrix = np.eye(len(a.v))[u[mask]] - np.eye(len(a.v))[v[mask]]
    return matrix, matrix @ (a.control[base] - a.control)


def tip_locks(a, metrics, matrix, lock):
    """Protect the less displaced endpoint relative to its immediate neighbors."""
    target = next(i for i, p in enumerate(a.report["panel"]) if p["pose_key"] == "BustierXL@1")
    dev = metrics.compute_spikes(a.v, a.control[target], tris=a.tri)["vert_dev"]
    protected = lock.copy()
    for row in matrix:
        ids = np.flatnonzero(row)
        protected[ids[dev[ids] == dev[ids].min()]] = True
    return protected


def run(freeze_regressions, *, short=False, tips=False):
    import ActiveSetClear as asc
    import ws5_native_context as native

    a, f, b, judge, sg, engine, stress = load_case()
    m = b.MorphEngine
    x, y = anchors(a.v, a.tri, f.v, f.tri)
    require(len(x) and np.allclose(x @ a.v, y @ f.v, atol=1e-6, rtol=0), "Invalid rest anchors")
    lock, freeze = asc.compute_lock_and_freeze(engine, sg, judge.rest, k_vert=0)
    groups, _ = asc._build_coupled_groups(
        len(a.v), sg.topo, sg.binding, engine._get_tube_couples(a.v, sg.topo, sg.binding, sg.normals)
    )
    blocked = asc.tier3_sliders(stress)
    names = sorted(set(a.report["trials"][a.key]["sliders"]) - blocked)
    metrics = b.Metrics
    history = []
    matrix, relative = short_edges(a, metrics) if short else (x, None)
    if tips:
        require(short, "Tips require short edges")
        lock = tip_locks(a, metrics, matrix, lock)
    while True:
        trial, hold = propose(a, matrix, y, f.control, lock, freeze, groups, names, relative=relative)
        disk, changes = native.materialize(trial, a.disk, a.disk, a.disk, set(names), blocked, None, m)
        regressions = slider_audit(metrics, a, disk, changes["changed_sliders"])
        if not freeze_regressions or not regressions:
            break
        history.append(regressions)
        names = [n for n in names if n not in regressions]
    experiment = "A4" if short else ("A2" if freeze_regressions else "A1")
    if tips:
        experiment = "A5"
    result = assess(
        a, f, b, judge, x, y, lock, freeze, groups, disk, hold, changes, regressions, history, experiment
    )
    if short:
        result["edges"] = [np.flatnonzero(row).tolist() for row in matrix]
        result["lengths"] = {
            name: np.linalg.norm(matrix @ poses, axis=-1).tolist()
            for name, poses in (("L7", a.control), (experiment, a.stack(a.v, disk)))
        }
    return result


def assess(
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
    hold,
    changes,
    regressions,
    history,
    experiment,
    *,
    upstream=False,
):
    metrics, m = b.Metrics, b.MorphEngine
    rejects = []
    require(disk.keys() == a.disk.keys(), "Inventory drift")
    for n, d in disk.items():
        delta = d - a.disk[n]
        if not delta.any():
            continue
        tests = {
            "support": np.array_equal(d.any(1), a.disk[n].any(1)),
            "lock": not delta[lock].any() and not delta[freeze, 0].any(),
            "coupling": all(np.ptp(delta[g], axis=0).max() < 1e-6 for g in groups.values()),
            "cap": abs(delta).max() <= 0.150001,
        }
        if not all(tests.values()):
            rejects.append(dict(slider=n, reasons=[k for k, ok in tests.items() if not ok]))
    candidate = a.stack(a.v, disk)
    motion = np.linalg.norm(candidate - a.control, axis=2)
    if motion[hold].max() >= 2e-5 or motion.max() > 3.0 or np.sqrt((motion**2).mean(1)).max() > 0.75:
        rejects.append(dict(reasons=["motion"]))
    bounded = not rejects
    require(upstream or bounded, "Late repair constraint drift")
    seams = metrics._coincident_seam_pairs(a.v.astype(float))
    require(not np.any(np.ptp(np.sign(f.v[f.tri, 0]), axis=1)), "Mixed fitting sides")
    sides = [f.tri[f.v[f.tri[:, 0], 0] * sign > 0] for sign in (-1, 1)]
    rows = {"L7": [], experiment: []}
    movable = ~(lock | freeze)
    for ids in groups.values():
        if not movable[ids].all():
            movable[ids] = False
    floors = {}
    with np.load(a.folder / "confirmed.npz") as masks:
        confirmed = masks["final"]
    for i, p in enumerate(a.report["panel"]):
        key, w = p["pose_key"], p["weights"]
        surf = judge.surface(w)
        checks = []
        for label, pts in (("L7", a.control[i]), (experiment, candidate[i])):
            sc = metrics.score_shape_pose(
                a.v,
                pts,
                a.tri,
                surf,
                judge.oracle,
                rest_body_surf=judge.rest,
                orig_posed_verts=a.v + m.stack_weighted_deltas(a.orig, w, a.v),
                pose_key=key,
                seam_pairs=seams,
                **{k: v for k, v in a.cfg.items() if k != "eps_rest"},
            )
            result = {k: getattr(sc, k) for k in (*METRICS, "pen_tris", "pen_max", "worst_edge_stretch")}
            distances = np.linalg.norm(x @ pts - y @ f.control[i], axis=1)
            if label == "L7":
                floor = residual_floor(distances, x, movable)
                floors[key] = dict(
                    blocked=int((floor > 2e-5).sum()), peak=floor.max(), rms=np.sqrt(np.mean(floor**2))
                )
            elif bounded:
                require(np.all(distances >= floor - 2e-5), "Contradicted motion bound")
            hits = [len(anchors(pts, a.tri, f.control[i], side)[0]) for side in sides]
            result.update(
                pose_key=key,
                anchor_rms=np.sqrt(np.mean(distances**2)),
                anchor_max=distances.max(),
                crossings=hits,
            )
            rows[label].append(result)
            labels, sd = judge.classify(pts, surf, slice(None))
            spikes = metrics.compute_spikes(a.v, pts, tris=a.tri)["spike_mask"]
            checks.append((labels == "confirmed", sd, spikes))
        old, new = (rows[tag][-1] for tag in rows)
        require(np.array_equal(checks[0][0], confirmed[i]), "Control confirmed mismatch")
        if i < 22:
            require(
                key == a.sweep[i]["pose_key"]
                and all(old[k] == a.sweep[i][k] for k in (*METRICS, "pen_tris")),
                "Control sweep mismatch " + key,
            )
        reasons = [
            k
            for k in (*METRICS, "pen_tris", "pen_max", "worst_edge_stretch", "anchor_rms", "anchor_max")
            if new[k] > old[k] + 2e-5
        ]
        if any(u and not v for u, v in zip(old["crossings"], new["crossings"])):
            reasons.append("lost_contact")
        if np.any(checks[1][0] & (~checks[0][0] | (checks[1][1] < checks[0][1] - 2e-5))):
            reasons.append("new_or_deeper")
        if np.any(checks[1][2] & ~checks[0][2]):
            reasons.append("new_spike")
        if reasons:
            rejects.append(dict(pose=key, reasons=reasons))
    attribution = {}
    for i, pose in enumerate(a.report["panel"]):
        key = pose["pose_key"]
        if key not in ("BustierXL@1", "PlusOnBaphomet@1"):
            continue
        attribution[key] = {
            tag: contributions(x, y, u, v, pose["weights"])
            for tag, u, v in (("original", a.orig, f.orig), ("L7", a.disk, f.disk))
        }
        require(abs(attribution[key]["L7"]["rms"] - rows["L7"][i]["anchor_rms"]) < 2e-5, "Stack drift")
    (winter,) = [i for i, p in enumerate(a.report["panel"]) if p["pose_key"] == "BustierXL@1"]
    if rows[experiment][winter]["anchor_rms"] >= rows["L7"][winter]["anchor_rms"] - 1e-4:
        rejects.append(dict(pose="BustierXL@1", reasons=["no_gain"]))
    return dict(
        source=B1.name,
        attribution=attribution,
        anchors=len(x),
        changes=changes,
        peak=motion.max(),
        experiment=experiment,
        frozen=history,
        residual_floor=floors,
        slider_regressions=regressions,
        selected="L7" if regressions or rejects else "review",
        held_peak=motion[hold].max(),
        rejected=rejects,
        rows=rows,
        sweep={k: totals(r[:22]) for k, r in rows.items()},
        review_only=True,
    )


if __name__ == "__main__":
    from contextlib import redirect_stdout, redirect_stderr

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-regressions", action="store_true")
    parser.add_argument("--short-edges", action="store_true", help="A4. Includes single-slider refitting.")
    parser.add_argument("--tips", action="store_true", help="A5. Move only the higher-deviation endpoint.")
    args = parser.parse_args()
    out = RUNS / ("ws5_attachment_" + str(time.time_ns()))
    out.mkdir()
    print(out, flush=True)
    with (out / "conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log), redirect_stderr(
        log
    ):
        short = args.short_edges or args.tips
        result = run(args.freeze_regressions or short, short=short, tips=args.tips)
    save(out / "screening.json", result)
    print(
        result["experiment"],
        "anchors",
        result["anchors"],
        "pose flags",
        len(result["rejected"]),
        "slider flags",
        len(result["slider_regressions"]),
        result["selected"],
    )
