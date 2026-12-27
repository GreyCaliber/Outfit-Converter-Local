"""Frozen cached P0 screen. One process per shape/config for independent peak RSS."""
import argparse
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools import ws5_qp_safe_b1 as safe
from tools.ws5_qp_b1 import (METRICS, asc, backtrack, basis, dual, measure, patches,
                             peak, proposal, require, sparse as identity_sparse, suspect_groups)

SHAPES = {"steel": "Breastplate (Bouncy)", "crotch": "B1-crotch",
          "queen": "QueenMarika_Dress", "nordic": "S2"}
CONFIGS = {"L5": (np.float32(.15), .25), "L7": (np.float32(.15), .50), "L8": (.50, .50)}


def sparse(raw, xf=None, ids=None):
    """Decode the converter's OSD round trip. Patch IDs are global OSD indices."""
    if xf is None and (raw.shape[1] < 65535 if ids is None else np.all(ids < 65535)):
        return identity_sparse(raw)
    import MorphEngine as morph
    if xf is not None:
        require(np.isfinite(xf[0]) and xf[0] != 0, "Invalid shape scale")
    out = []
    for field in raw:
        local = morph.apply_xf_deltas(field, xf, invert=True)
        idx, values = morph.sparse_osd_from_dense(local)
        if ids is not None:
            valid = ids[idx] < 65535
            idx, values = idx[valid], values[valid]
        decoded = morph.dense_delta_from_osd_block(len(field), idx, values)
        out.append(morph.apply_xf_deltas(decoded, xf))
    return np.stack(out)


# Keep the B1 objective, raw commits and acceptance checks unchanged.
def solve(engine, sg, fields, editable, stress, stack, *, judge, panel, pre, authored, constraints=None,
          events=None, tie_guard=False, slider_cap=.15, target_cap=.25, **kwargs):
    start = time.perf_counter()
    v, tri = sg.verts, sg.tris
    xf = sg.applied_xf
    names = sorted((editable & fields.keys()) - asc.tier3_sliders(stress))
    names = [k for k in names if any(p["weights"].get(k, 0) for p in panel)]
    retained = [k for k in names
                if k in authored and np.any(pre[k]) and not np.any(sparse(fields[k][None], xf))]
    if retained:
        retained_set = set(retained)
        names = [k for k in names if k not in retained_set]
    weights = np.array([[p["weights"].get(k, 0.) for k in names] for p in panel])
    u, lift = basis(weights, [k in authored for k in names])
    base = np.stack([fields[k] for k in names])
    require(np.array_equal(sparse(base, xf), np.stack([pre[k] for k in names])), "Sparse start mismatch")
    work = base.copy()
    locked, freeze = asc.compute_lock_and_freeze(engine, sg, judge.rest, k_vert=0)
    couples = engine._get_tube_couples(v, sg.topo, sg.binding, sg.normals)
    groups, roots = asc._build_coupled_groups(len(v), sg.topo, sg.binding, couples)
    neighbors = {r: set() for r in groups}
    edges = [set() for _ in v]
    for a, b in zip(*asc.unique_edges(tri)):
        edges[a].add((a, b))
        edges[b].add((a, b))
        neighbors[roots[a]].add(roots[b])
        neighbors[roots[b]].add(roots[a])
    topo = asc._precompute_fold_crush_topo(v.astype(float), tri)
    surfs = []
    for p in panel:
        surfs.append(judge.surface(p["weights"]))
        peak()
    ctrl = np.stack([v + stack(pre, p["weights"], v) for p in panel])
    posed = ctrl.copy()
    initial, depth, faces = map(np.stack, zip(*[
        measure(judge, surf, pts, slice(None)) for surf, pts in zip(surfs, ctrl)]))
    labels, sd = initial.copy(), depth.copy()
    counts = Counter()
    for rnd in range(2):
        hits = (labels == "confirmed").any(axis=0)
        for patch in patches(groups, neighbors, locked, hits):
            counts["patches"] += 1
            counts["joint" if len(patch) > 1 else "single"] += 1
            ids = np.concatenate([groups[r] for r in patch])
            group = np.array([patch.index(roots[i]) for i in ids])
            links = [(i, j) for i, r in enumerate(patch) for j, k in enumerate(patch)
                     if i < j and k in neighbors[r]]
            frozen = np.array([freeze[groups[r]].any() for r in patch])
            normals = np.stack([asc._surface_outward_normals(pts[ids], surf, f[ids])
                                for pts, surf, f in zip(posed, surfs, faces)])
            target = np.where(labels[:, ids] == "confirmed", np.clip(.015-sd[:, ids], 0, target_cap), 0.)
            inc = sorted(set().union(*(edges[i] for i in ids)))
            tris = sorted({t for i in ids for t in topo["inc_tris"][i]})
            fc = asc._prepare_fold_crush_patch(topo, posed, ctrl, ids, tris)
            safety = None
            if constraints is not None:
                safety = constraints(u, lift, group, normals, labels[:, ids], sd[:, ids],
                                     initial[:, ids], depth[:, ids], work[:, ids]-base[:, ids],
                                     v, posed, ctrl, ids, inc, fc, counts, slider_cap=slider_cap,
                                     **({"tie_context": (judge.m, surfs)} if tie_guard else {}))
            delta = proposal(u, lift, group, frozen, links, normals, target, safety)
            if delta is None:
                continue
            fixed = {k: x[ids] for k, x in pre.items() if k not in names}

            def attempt(step):
                raw = (work[:, ids] + step).astype(np.float32)
                if np.max(abs(raw-base[:, ids])) > slider_cap:
                    return "bound", None
                local = {**fixed, **dict(zip(names, sparse(raw, xf, ids)))}
                pts = [v[ids] + stack(local, p["weights"], v[ids]) for p in panel]
                if any(not asc._edge_safety_ok(v, pts, posed, ref, ids, inc) for ref in (ctrl, posed)):
                    return "edge", None
                ok, reason = asc._fold_crush_ok_prepared(fc, pts)
                if not ok:
                    return reason, None
                checks = []
                for i, (surf, xyz) in enumerate(zip(surfs, pts)):
                    check = measure(judge, surf, xyz, ids)
                    reason = dual((initial[i, ids], depth[i, ids]), (labels[i, ids], sd[i, ids]), check[:2])
                    if reason:
                        if events is not None and reason.endswith("_suspect_to_confirmed"):
                            ref, ref_sd = (initial, depth) if reason.startswith("pre_") else (labels, sd)
                            remove, witnesses = suspect_groups(group, ids, ref[i, ids], ref_sd[i, ids],
                                                               *check[:2], labels[i, ids])
                            return reason, (remove, witnesses, panel[i]["pose_key"])
                        return reason, None
                    checks.append(check)
                status, dist, face = map(np.stack, zip(*checks))
                buried = labels[:, ids] == "confirmed"
                if not (np.any(buried & (status != "confirmed")) or
                        (dist[buried]-sd[:, ids][buried]).sum() > 1e-4):
                    return "gain", None
                return None, (raw, status, dist, face, pts)

            accepted = backtrack(delta, group, attempt, counts, events)
            if accepted is not None:
                raw, status, dist, face, pts = accepted
                work[:, ids] = raw
                labels[:, ids], sd[:, ids], faces[:, ids] = status, dist, face
                posed[:, ids] = pts
        print("Round", rnd+1, dict(counts), peak(), flush=True)
    require(np.array_equal(base[:, locked], work[:, locked]), "Locked edit")
    require(np.array_equal(base[:, freeze, 0], work[:, freeze, 0]), "Midline edit")
    require(np.all(np.any(np.linalg.norm(work, axis=2) > 1e-5, axis=1)), "Empty block")
    max_change = float(np.max(abs(work-base)))
    require(max_change <= slider_cap, "Cumulative slider cap exceeded")
    return {**fields, **dict(zip(names, work))}, dict(counts=dict(counts), rank=u.shape[1],
        slider_cap=slider_cap, target_cap=target_cap, max_change=max_change,
        sliders=names, retained_authored=retained, seconds=time.perf_counter()-start,
        posed=posed, labels=labels, initial=initial)

def run(path, shape, level):
    constraints = safe.l5_constraints
    isolate = tie_guard = True
    slider_cap, target_cap = CONFIGS[level]
    import copy
    from functools import partial
    import ws5_cached
    import ws5_p0 as p0
    import ws5_p1a as screen
    import ws5_p1b as audit
    import ws5_upstream as upstream
    import ws5_native_context as native
    import ws5_replay_cache as cache

    probe = ws5_cached.load_probe()
    case = screen.load_case(probe, SHAPES[shape])
    require(case.name == SHAPES[shape], "Unexpected P0 capture")
    state, panel = case.state, case.panel
    cfg = case.control["scoring"]
    require(cfg["eps"] == .001 and cfg["exclude_overhang"], "Wrong Judge settings")
    schedule = probe.Bench.build_sweep_schedule(
        probe.Bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet"), step=.1)[1]
    require(len(panel) == 27 and len(schedule) == 22 and all(
        (a["pose_key"], a["weights"]) == (b["pose_key"], b["weights"])
        for a, b in zip(panel, schedule)), "Sweep mismatch")
    morph = probe.MorphEngine
    stack = morph.stack_weighted_deltas
    editable, fields = state["editable"], state["fields"]
    blocked = asc.tier3_sliders(state["stress"])
    protected = fields.keys() - editable | blocked
    live, stats = upstream.replay_clearance(probe.Converter, copy.deepcopy(state), stack,
                                             asc.apply_active_set_clear)
    require(all(stats[k] == v for k, v in case.control["live"].items() if k != "seconds"),
            "Control stats mismatch")
    p0.check_fields(fields, live, live, protected)
    _, parity = native.reconcile(fields, live, case.disk, editable, panel, case.v)
    require(not parity["editable_parity_failures"], "C4b field mismatch")

    def decode(candidate):
        decoded, writes = native.materialize(candidate, fields, live, case.disk, editable,
                                              blocked, case.xf, morph, retained_authored=case.orig)
        require(not writes["tier3_changes_suppressed"], "Blocked write")
        for k in case.disk.keys() - (editable - blocked):
            require(p0.identical(case.disk[k], decoded[k]), "Fixed write " + k)
        return decoded, writes

    pre, _ = decode(fields)
    for x in pre.values():
        x.flags.writeable = False
    judge = audit.Guard(probe, state, case.scoring_tris, cfg)
    print("Control replayed", peak(), flush=True)
    events = [] if isolate else None
    candidate, trial = upstream.replay_clearance(probe.Converter, copy.deepcopy(state), stack,
        partial(solve, judge=judge, panel=panel, pre=pre, authored=set(case.orig), constraints=constraints,
                events=events, tie_guard=tie_guard, slider_cap=slider_cap, target_cap=target_cap))
    require(not trial["counts"].get("solver_failed"), "Projection failed")
    p0.check_fields(fields, candidate, candidate, protected)
    decoded, writes = decode(candidate)
    actual = np.stack([case.v + stack(decoded, p["weights"], case.v) for p in panel])
    require(np.array_equal(actual, trial.pop("posed")), "Serialized pose mismatch")
    if isolate:
        p0.save(path/"suspects.json", events)
        trial.update(isolate=True, serialized_pose_parity=True, tie_guard=tie_guard)
    initial, final = trial.pop("initial"), trial.pop("labels")
    summary = dict(complete=False, source=screen.P0, shape=case.name, level=level, vertices=len(case.v),
                   transform="identity" if case.xf is None else "applied",
                   disk_fields=len(case.disk), sparse_start_parity=True,
                   solver=cache.digest(safe.qp.__file__), tool=cache.digest(__file__),
                   control=stats, trial=trial, writes=writes, fixed=sorted(pre.keys()-fields.keys()),
                   scoring=cfg, peak_bytes=peak(), poses=panel)
    if constraints is not None:
        summary["constraints"] = cache.digest(sys.modules[constraints.__module__].__file__)
    p0.save(path/"screening.json", summary)
    control = case.control["guards"]
    rows = {}
    for key, data in (("c4b", case.disk), ("pre", pre), ("qp", decoded)):
        rows[key] = screen.score_panel(probe, case, data, panel, control)
        if key == "c4b":
            screen.verify_scores(control, rows[key])
        print("Scored", key, peak(), flush=True)
        p0.save(path/(key+".json"), rows[key])
    attribution = audit.evaluate(probe, case, pre, decoded, rows["qp"])
    for i, p in enumerate(panel):
        k = p["pose_key"]
        for mask, key in ((initial[i], "pre"), (final[i], "qp")):
            for label, metric in (("confirmed", "pen_confirmed"), ("suspect", "pen_suspect")):
                require(int((mask == label).sum()) == rows[key][k][metric], "Label mismatch " + k)
        attr = attribution[k]
        require(attr["pre"] == rows["pre"][k]["pen_confirmed"] and
                len(attr["lost"]) + len(attr["added"]) - len(attr["extra"]) - len(attr["prevented"])
                == rows["qp"][k]["pen_confirmed"] - control[k]["pen_confirmed"], "Repair mismatch")
        require(not np.any((final[i] == "confirmed") & (initial[i] != "confirmed")), "New clip")
    totals = {key: {m: sum(r[m] for r in values.values()) for m in METRICS}
              for key, values in rows.items()}
    repair = {m: sum(len(row[m]) if isinstance(row[m], list) else row[m]
                     for row in attribution.values()) for m in next(iter(attribution.values()))}
    p0.save(path/"repairs.json", attribution)
    fast_panel = [dict(pose_key=p["name"]+"@1", weights=p["weights"]) for p in state["stress"]]
    fast = {r["pose_key"]: r for r in case.row["per_pose"]}
    screen.verify_scores(fast, screen.score_panel(probe, case, case.disk, fast_panel, fast))
    fast_qp = screen.score_panel(probe, case, decoded, fast_panel, fast)
    record = dict(case.row, per_pose=list(fast_qp.values()),
                  n_contact=next(iter(fast_qp.values()))["n_contact"])
    names, caps = probe.Bench._pack_temp_settings(case.pack)
    verdict = probe.Bench.Report.classify_change_detailed(case.row, record, temp_names=names, temp_caps=caps)
    summary.update(complete=True, totals=totals, repairs=repair, peak_bytes=peak(),
                   fast=fast_qp, status=verdict["status"], regression=verdict["is_regression"])
    p0.save(path/"screening.json", summary)
    return summary["status"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("shape", choices=SHAPES)
    parser.add_argument("level", choices=CONFIGS)
    args = parser.parse_args()
    prefix = f"ws5_panel_{args.shape}_{args.level}_"
    folder = ROOT / ".dv_bench" / "runs" / datetime.now().strftime(prefix+"%Y%m%d_%H%M%S_%f")
    folder.mkdir()
    print(folder, flush=True)
    with (folder/"conversion.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        status = run(folder, args.shape, args.level)
    print(args.shape, args.level, status)
