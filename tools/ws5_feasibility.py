"""P16b independent posed targets. Never converts these XYZ offsets into sliders."""
from types import SimpleNamespace

import numpy as np
from scipy.sparse import csr_matrix, diags
from scipy.sparse.csgraph import connected_components

from ws5_native_endpoint import dense_grid

ANCHORS = ("BustierXL@1", "PlusOnBaphomet@1", "WinterOnBustierExact@1",
           "PlusOnBaphometExact@1", "PlusXLOnly@1", "BustierXL@0.5",
           "PlusOnBaphomet@0.5", "BustierXL@0")
MAX_MOVE = 3.
MAX_RMS = .75
FULL_PLUS = "PlusOnBaphomet@1"


def coupled_groups(source, engine, hard_lock):
    """Merge overlapping seam and tube relationships before applying any locks."""
    topo = source.topo
    edges = []
    seam = topo["seam_flat_idx"]
    if seam is not None and len(seam):
        _, inverse = np.unique(topo["seam_group_id"], return_inverse=True)
        first = np.full(int(inverse.max()) + 1, len(hard_lock))
        np.minimum.at(first, inverse, seam)
        edges.append(np.column_stack((seam, first[inverse])))
    tubes = engine._get_tube_couples(source.verts, topo, source.binding, source.normals)
    if tubes is not None:
        edges.append(np.column_stack(tubes))
    if not edges:
        return [], []
    u, v = np.concatenate(edges).T
    graph = csr_matrix((np.ones(len(u)), (u, v)), shape=(len(hard_lock), len(hard_lock)))
    _, labels = connected_components(graph, directed=False)
    members = np.unique(np.r_[u, v])
    groups = [members[labels[members] == label] for label in np.unique(labels[members])]
    return ([group for group in groups if not hard_lock[group].any()],
            [group for group in groups if hard_lock[group].any()])


def constrain(delta, locked, freeze, groups=()):
    delta = delta.copy()
    for group in groups:
        delta[group] = delta[group].mean(axis=0)
    delta[locked] = 0
    delta[freeze, 0] = 0
    delta *= np.minimum(1., MAX_MOVE / np.maximum(1e-12, np.linalg.norm(delta, axis=1)))[:, None]
    return delta


def operators(n, faces, u, v):
    edges = csr_matrix((np.ones(len(u)), (u, v)), shape=(n, n))
    adj = edges + edges.T
    mean = diags(1 / np.maximum(1, adj.sum(axis=1).A1)) @ adj
    # Material samples at vertices, edge midpoints and triangle centers.
    indices = np.concatenate((np.arange(n), np.column_stack((u, v)).ravel(), faces.ravel()))
    sizes = np.repeat([1, 2, 3], [n, len(u), len(faces)])
    samples = csr_matrix((np.repeat(1 / sizes, sizes), indices, np.r_[0, sizes.cumsum()]),
                         shape=(len(sizes), n))
    return mean, samples


def smear_correction(rest, posed, tris, metrics):
    """Fit uniformly scaled triangles to faces above the judge's anisotropy threshold."""
    maximum, minimum = metrics.deformation_scales(rest, posed, tris)
    faces = tris[(metrics.tri_areas(rest, tris) > metrics.TRI_MIN_AREA)
                 & (maximum > metrics.SMEAR_ANISO * np.maximum(minimum, 1e-6))]
    if not len(faces):
        return np.zeros_like(posed)
    reference = rest[faces].astype(float)
    current = posed[faces].astype(float)
    reference -= reference.mean(axis=1, keepdims=True)
    current -= current.mean(axis=1, keepdims=True)
    left, singular, right = np.linalg.svd(reference.transpose(0, 2, 1) @ current)
    # The triangles are planar. Flip the null axis if needed for a proper rotation.
    left[:, :, -1] *= np.linalg.det(left @ right)[:, None]
    scale = singular.sum(axis=1) / np.sum(reference ** 2, axis=(1, 2))
    shift = scale[:, None, None] * (reference @ left @ right) - current
    correction = np.zeros_like(posed)
    np.add.at(correction, faces.ravel(), shift.reshape(-1, 3))
    degree = np.bincount(faces.ravel(), minlength=len(posed))
    return correction / np.maximum(1, degree)[:, None]


def solve(start, disk, rest, mean, samples, surface, metrics, locked, freeze, planes, groups=(),
          *, continuation=False, strain=0., tris=None):
    """Relax displacement gradients with H9b fit tether and one-sided contact projections."""
    x = disk + constrain(start - disk, locked, freeze, groups)
    for step in range(16):
        if continuation:
            if strain:
                x += strain * smear_correction(rest, x, tris, metrics)
        elif step < 12:
            # Keep the rest edge vectors while diffusing high-frequency displacement.
            x += .22 * (mean @ (x - rest) - (x - rest)) + .08 * (disk - x)
        if step == 0:
            origin, depth, normals = planes
        elif step in (6, 12):
            origin = samples @ x
            query = metrics.query_signed_distance(origin, surface)
            depth = query["signed_dist"]
            normals = surface.face_normals[query["nearest_tri"]]
        gap = depth + np.einsum("ij,ij->i", samples @ x - origin, normals)
        need = np.clip(.05 - gap, 0., 1.)
        push = samples.T @ (need[:, None] * normals)
        push /= np.maximum(1., samples.T @ (need > 0).astype(float))[:, None]
        x = disk + constrain(x + push + .2 * (mean @ push) - disk, locked, freeze, groups)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite P16b target")
    return x.astype(disk.dtype)


def failures(score, base, rms):
    issues = [k for k in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts") if score[k]]
    issues.extend(k for k in base if k not in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts")
                  and score[k] > base[k] + 1e-6)
    if rms > MAX_RMS:
        issues.append("fit")
    return issues


def spike_repairs(rest, posed, disk, edges, mean, metrics, locked, freeze, groups):
    """Try bounded displacement relaxation around the remaining spike vertices."""
    u, v = edges
    spikes = metrics.compute_spikes(rest, posed, eu=u, ev=v)["spike_mask"]
    if not spikes.any():
        return
    # Keep the spike's clearance and bring its neighbors toward its displacement.
    spike_group = spikes.copy()
    for group in groups:
        if spikes[group].any():
            spike_group[group] = True
    neighbors = np.unique(np.r_[u[spikes[v]], v[spikes[u]]])
    neighbors = neighbors[~spike_group[neighbors]]
    displacement = posed.astype(float) - rest
    for fraction in (.10, .20, .35, .50, .75, 1.):
        delta = posed.astype(float) - disk
        delta[neighbors] += fraction * (displacement[spikes].mean(axis=0) - displacement[neighbors])
        candidate = (disk + constrain(delta, locked, freeze, groups)).astype(disk.dtype)
        if not metrics.compute_spikes(rest, candidate, eu=u, ev=v)["spike_mask"].any():
            yield f"neighbors_{fraction:.2f}", candidate
    region = spikes.copy()
    for ring in range(3):
        previous = region.copy()
        region[u[previous[v]]] = True
        region[v[previous[u]]] = True
        for group in groups:
            if region[group].any():
                region[group] = True
        delta = posed.astype(float) - disk
        for step in range(1, 9):
            shift = mean @ (disk + delta - rest) - (disk + delta - rest)
            delta = constrain(delta + .20 * region[:, None] * shift, locked, freeze, groups)
            candidate = (disk + delta).astype(disk.dtype)
            if not metrics.compute_spikes(rest, candidate, eu=u, ev=v)["spike_mask"].any():
                yield f"local_ring{ring + 1}_step{step}", candidate


def pose_context(state, probe):
    c, cloth, body = state["capture"], state["cloth"], state["body"]
    m, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    ref, source = c["ref"], c["pre_sg"]
    v, t = cloth["v"], cloth["t_active"]
    sg = SimpleNamespace(verts=v, tris=t)
    u, w = m.unique_edges(t)
    mean, samples = operators(len(v), t, u, w)
    rest = m.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    scoring = state["scoring"]
    oracle = m.build_rest_oracle(v, t, rest, eps_rest=float(scoring.get("eps_rest", m.DEFAULT_EPS_REST)))
    masks = probe.lock_masks(c["engine"], source)
    freeze = masks.pop("front_chest")
    coupling_masks = [masks.pop(name) for name in ("seam", "tube") if name in masks]
    locked = np.logical_or.reduce(list(masks.values())) | cloth["zap"]
    locked[np.setdiff1d(np.arange(len(v)), t)] = True
    ids, bary = dense_grid(v, t, [v])
    points = np.einsum("ij,ijc->ic", bary, v[ids])
    for surf in (rest, m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)):
        inside = m.query_signed_distance(points, surf)["signed_dist"] < -.05
        locked[ids[inside][bary[inside] > 0]] = True
        tucked = m.query_signed_distance(samples @ v, surf)["signed_dist"] < -.05
        locked[samples[tucked].indices] = True
    hard_lock = locked.copy()
    for mask in coupling_masks:
        locked |= mask
    groups, blocked = coupled_groups(source, c["engine"], hard_lock)
    coupled_lock, coupled_freeze = locked.copy(), freeze.copy()
    for group in groups:
        coupled_lock[group] = False
        coupled_freeze[group] = freeze[group].any()
    return sg, mean, samples, rest, oracle, (u, w), locked, freeze, coupled_lock, coupled_freeze, groups, blocked


def run(state, probe, directory, *, coupled=False, refine=False, transfer_check=False,
        assemble=False, finish_winter=False, keep_baseline_within_stretch=None,
        context=None, floor_fn=None, stop_on_anchor_fail=True):
    c, cloth, body = state["capture"], state["cloth"], state["body"]
    m, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    ref, source = c["ref"], c["pre_sg"]
    v, t, scoring = cloth["v"], cloth["t_active"], state["scoring"]
    (sg, mean, samples, rest, oracle, (u, w), locked, freeze, coupled_lock, coupled_freeze,
     groups, blocked) = pose_context(state, probe) if context is None else context
    guards = {g["pose_key"]: g["weights"] for g in c["guards"]}
    results = {}
    targets = {}
    pose_keys = ((FULL_PLUS,) if coupled and not transfer_check
                 else (*ANCHORS, *(k for k in guards if k not in ANCHORS)))
    for key in pose_keys:
        if (stop_on_anchor_fail and len(results) == len(ANCHORS) and not all(
                (r["modes"]["coupled"] if transfer_check else r)["passed"] for r in results.values())):
            break
        weights = guards[key]
        disk = v + stack(cloth["fields"], weights, v)
        base = state["scores"][key]["h9b_disk"]
        base_issues = (floor_fn(key, disk, base, base, 0.) if floor_fn is not None
                       else failures(base, base, 0.))
        if (coupled and assemble and keep_baseline_within_stretch is not None
                and base["worst_edge_stretch"] <= keep_baseline_within_stretch
                and not base_issues):
            # A passing disk pose needs no displacement to serve as a target.
            targets[key] = disk
            kept = dict(score=base, rms=0., peak=0., failures=[], group_error=0.)
            results[key] = dict(baseline=base, modes={"coupled": dict(attempts={"h9b": kept},
                                                                  best="h9b", passed=True)})
            print(key, "coupled", "h9b", [], flush=True)
            continue
        pre = source.verts + stack(state["completed_pre"], weights, source.verts)
        surf = m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts),
                                      body.base_tri_arr)
        origin = samples @ disk
        query = m.query_signed_distance(origin, surf)
        planes = origin, query["signed_dist"], surf.face_normals[query["nearest_tri"]]
        dr = stack(ref.body_eval_deltas, weights, ref.base_verts)
        normals = m.compute_vertex_normals(ref.base_verts + dr, ref.base_tri_arr)
        transported = source.verts + c["engine"]._transport_binding_delta(source.binding, dr, normals)
        rows = {}
        modes = [] if refine else [("fixed", locked, freeze, ())]
        if coupled:
            modes.append(("coupled", coupled_lock, coupled_freeze, groups))
        for mode, mode_lock, mode_freeze, mode_groups in modes:
            # Integrate transported edge differences with disk boundary conditions.
            transfer = disk.copy()
            for _ in range(10):
                transfer = disk + constrain(transported + mean @ (transfer - transported) - disk,
                                            mode_lock, mode_freeze, mode_groups)
            attempts = {}
            pose_targets = {}
            best = None
            starts = (("disk", disk), ("pre", pre), ("transport", transported), ("gradient", transfer))
            if refine:
                prior = solve(disk, disk, v, mean, samples, surf, m, mode_lock, mode_freeze, planes, mode_groups)
                origin = samples @ prior
                query = m.query_signed_distance(origin, surf)
                planes = origin, query["signed_dist"], surf.face_normals[query["nearest_tri"]]
                starts = (("p16b2", prior), ("contact_only", prior), ("strain_0.25", prior))
                if transfer_check:
                    starts += (("blend_0.50", None),)
                else:
                    starts += (("strain_0.60", prior), ("blend_0.25", None),
                               ("blend_0.50", None), ("blend_0.75", None))
            def candidates():
                for name, start in starts:
                    if name == "p16b2":
                        x = start
                    elif name.startswith("blend_"):
                        fraction = float(name.split("_")[1])
                        contact = pose_targets["contact_only"].astype(float)
                        x = (contact + fraction * (pose_targets["strain_0.25"] - contact)).astype(disk.dtype)
                    else:
                        strength = float(name.split("_")[1]) if name.startswith("strain_") else 0.
                        x = solve(start, disk, v, mean, samples, surf, m, mode_lock, mode_freeze, planes,
                                  mode_groups, continuation=refine, strain=strength, tris=t)
                    yield name, x
                if assemble and (key == "BustierXL@0" or (finish_winter and key == "BustierXL@0.1")):
                    yield "h9b", disk
                if assemble and key == "BustierXL@1":
                    yield from spike_repairs(v, pose_targets["blend_0.50"], disk, (u, w), mean, m,
                                             mode_lock, mode_freeze, mode_groups)
                if finish_winter and key == "BustierXL@0.9":
                    for source_name in ("contact_only", "blend_0.50"):
                        for name, candidate in spike_repairs(
                                v, pose_targets[source_name], disk, (u, w), mean, m,
                                mode_lock, mode_freeze, mode_groups):
                            yield f"{source_name}_{name}", candidate

            for name, x in candidates():
                delta = x - disk
                if np.any(delta[mode_lock]) or np.any(delta[mode_freeze, 0]):
                    raise ValueError("Protected vertex changed")
                group_error = max((float(np.abs(delta[g] - delta[g[0]]).max()) for g in mode_groups),
                                  default=0.)
                if group_error > 1e-5:
                    raise ValueError("Coupled translation changed relative geometry")
                score = probe.judge_snapshot(sg, x, surf, rest, oracle, scoring, key)
                dist = np.linalg.norm(delta, axis=1)
                rms = float(np.sqrt(np.mean(dist ** 2)))
                issues = (floor_fn(key, x, score, base, rms) if floor_fn is not None
                          else failures(score, base, rms))
                attempts[name] = dict(score=score, rms=rms, peak=float(dist.max()), failures=issues)
                if coupled:
                    attempts[name]["group_error"] = group_error
                rank = (bool(issues), score["pen_confirmed"] + score["body_poke"], score["pen_tris"],
                        score["spike_verts"], score["fold_tris"], score["smear"] if refine else 0, rms)
                if best is None or rank < best:
                    best, winner = rank, name
                    if not transfer_check:
                        targets[mode if coupled else key] = x
                if refine:
                    pose_targets[name] = x
            if transfer_check:
                if not assemble:
                    winner = "blend_0.50"
                targets[key] = pose_targets[winner]
                best = (bool(attempts[winner]["failures"]),)
            elif refine:
                targets.update(pose_targets)
            rows[mode] = dict(attempts=attempts, best=winner, passed=not best[0])
            print(key, mode, winner, attempts[winner]["failures"], flush=True)
        results[key] = (dict(baseline=base, modes=rows) if coupled else dict(baseline=base, **rows["fixed"]))
    if transfer_check:
        target_file = "assembled_targets.npz" if assemble else "anchor_targets.npz"
    elif refine:
        target_file = "strain_targets.npz"
    else:
        target_file = "coupled_targets.npz" if coupled else "posed_targets.npz"
    np.savez(directory / target_file, **targets)
    if coupled:
        if transfer_check:
            passed = len(results) == 27 and all(r["modes"]["coupled"]["passed"] for r in results.values())
            reason = "targets_found" if passed else "no_complete_target_set"
        else:
            passed = results[FULL_PLUS]["modes"]["coupled"]["passed"]
            reason = "full_plus_pass" if passed else "full_plus_failed"
        return dict(selected="h9b", reason=reason,
                    poses=results, target_file=target_file, eligible_groups=[g.tolist() for g in groups],
                    blocked_groups=[g.tolist() for g in blocked], max_move=MAX_MOVE, max_rms=MAX_RMS)
    passed = len(results) == 27 and all(r["passed"] for r in results.values())
    return dict(selected="h9b", reason="targets_found" if passed else "no_complete_target_set",
                poses=results, locked=int(locked.sum()), vertices=len(v), anchors=list(ANCHORS),
                max_move=MAX_MOVE, max_rms=MAX_RMS)
