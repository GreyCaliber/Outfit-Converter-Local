"""Bounded joint pre-stress repair and clearance diagnostics."""
import json
from types import SimpleNamespace

import numpy as np

import ws5_authored_interaction as assay
import ws5_feasibility as feasibility
import ws5_native_context as context
import ws5_prestress_clearance as clearance
import ws5_replay_cache as cache
import ws5_upstream
from ws5_native_endpoint import dense_grid, outcome
from ws5_slider_fit import eligible_fields, witness_direction

SLIDERS = ("Breasts", "BreastsNewSH")
CAP = .6
LABEL = "joint_pre_stress"


def project(delta, normals, limits, weights, *, iterations=48):
    """Project the largest local clearance deficit, then cap the shared motion."""
    result = delta.ravel().copy()
    for _ in range(iterations):
        values = normals @ result
        i = int(np.argmin(values - limits))
        gap = limits[i] - values[i]
        if gap <= 1e-8:
            break
        normal = normals[i]
        result += gap * normal / max(1e-12, normal @ normal)
    result = result.reshape(delta.shape)
    posed = (weights @ result.reshape(2, -1)).reshape(len(weights), -1, 3)
    peak = np.linalg.norm(posed, axis=2).max()
    return result * min(1., CAP / max(1e-12, peak))


def clearance_witnesses(metrics, surface, before, after, material_ids, material_weights, eps, bad):
    """Trace signed clearance jumps without changing the eligibility gate."""
    start, end = before[bad], after[bad]
    queries = [metrics.query_signed_distance(x, surface, eps=eps) for x in (start, end)]
    expanded = [metrics.query_signed_distance(x, surface, eps=eps, k_tri=64, k_vert=12) for x in (start, end)]
    first, last = queries
    first_tri, last_tri = first["nearest_tri"], last["nearest_tri"]
    start_z = first["signed_dist"]
    end_z = last["signed_dist"]

    def signed_on_triangle(points, tri):
        indices = surface.tris[tri]
        corners = surface.verts[indices]
        closest, a, b, c = metrics.closest_points_on_triangles(
            points, corners[:, 0, None], corners[:, 1, None], corners[:, 2, None])
        bary = np.column_stack((a.ravel(), b.ravel(), c.ravel()))
        normal = metrics.normalize_rows(np.einsum("ij,ijk->ik", bary, surface.vert_normals[indices]))
        missing = np.linalg.norm(normal, axis=1) < 1e-8
        normal[missing] = surface.face_normals[tri[missing]]
        return np.einsum("ij,ij->i", points - closest[:, 0], normal)

    old_at_end = signed_on_triangle(end, first_tri)
    new_at_start = signed_on_triangle(start, last_tri)
    shortfall = np.minimum(start_z, eps) - end_z
    travel = np.linalg.norm(end - start, axis=1)
    sign_flip = (start_z >= 0.) != (end_z >= 0.)
    switched = first_tri != last_tri
    worst = []
    for j in np.argsort(-shortfall, kind="stable")[:12]:
        worst.append(dict(
            cloth_vertices=material_ids[bad][j].tolist(), barycentric=material_weights[bad][j].tolist(),
            triangles=[int(first_tri[j]), int(last_tri[j])],
            triangle_vertices=surface.tris[[first_tri[j], last_tri[j]]].tolist(),
            signed=[float(start_z[j]), float(end_z[j])],
            unsigned=[float(q["min_dist"][j]) for q in queries],
            expanded_signed=[float(q["signed_dist"][j]) for q in expanded],
            expanded_triangles=[int(q["nearest_tri"][j]) for q in expanded],
            confirmed=[bool(q["confirmed"][j]) for q in queries],
            old_triangle_signed_at_end=float(old_at_end[j]), new_triangle_signed_at_start=float(new_at_start[j]),
            travel=float(travel[j]), normal_dot=float(surface.face_normals[first_tri[j]] @ surface.face_normals[last_tri[j]]),
            shortfall=float(shortfall[j])))
    return dict(samples=int(bad.sum()), switched_triangles=int(switched.sum()), sign_flips=int(sign_flip.sum()),
                switched_sign_flips=int((switched & sign_flip).sum()),
                newly_confirmed=int((last["confirmed"] & ~first["confirmed"]).sum()),
                expanded_failures=int(clearance.new_contact_or_depth(
                    expanded[0]["signed_dist"], expanded[1]["signed_dist"], eps).sum()),
                max_travel=float(travel.max()), max_unsigned_delta=float(np.abs(last["min_dist"] - first["min_dist"]).max()),
                worst=worst)


def competing_witness_planes(metrics, surface, posed, witnesses, support, weights, freeze):
    """Linearize the unsigned distance gap between old and competing triangles."""
    vertices = np.array([w["cloth_vertices"] for w in witnesses])
    bary = np.array([w["barycentric"] for w in witnesses])
    points = np.einsum("ij,ijk->ik", bary, posed[vertices])
    triangles = np.array([w["triangles"] for w in witnesses])
    corners = surface.verts[surface.tris[triangles]]
    nearest, *_ = metrics.closest_points_on_triangles(points, corners[:, :, 0], corners[:, :, 1], corners[:, :, 2])
    offset = points[:, None, :] - nearest
    distance = np.linalg.norm(offset, axis=2)
    gradients = metrics.normalize_rows(offset)
    gradient = gradients[:, 1] - gradients[:, 0]
    gap = distance[:, 1] - distance[:, 0]
    coefficient = np.sum((vertices[:, :, None] == support) * bary[:, :, None], axis=1)
    planes = (gradient[:, None, None, :] * weights[None, :, None, None]
              * coefficient[:, None, :, None])
    planes[:, :, freeze[support], 0] = 0.
    return planes.reshape(len(points), -1), gap


def refine_patch(state, metrics, stack, base_fields, guards, surfaces, ids, bary, neighbors,
                 weights, coefficient, distances, competing_rows, gap, freeze, correction, eps, order, refreshes):
    """Refresh sample planes at the candidate and project measured residuals."""
    corrections = correction.copy()
    history = []
    rest = state["capture"]["sg"].verts
    for _ in range(refreshes):
        fields = {**base_fields, **{name: base_fields[name].copy() for name in SLIDERS}}
        for j, name in enumerate(SLIDERS):
            fields[name][neighbors] += corrections[j]
        planes, limits = [], []
        failures = 0
        shortfall = 0.
        pose_failures = {}
        for i in order:
            pose = (rest.astype(float) + stack(fields, guards[i]["weights"], rest).astype(float)).astype(rest.dtype)
            points = np.einsum("ij,ijc->ic", bary, pose[ids])
            surface = surfaces[i]
            query = metrics.query_signed_distance(points, surface, eps=eps)
            floor = np.minimum(distances[i], eps)
            deficit = floor - query["signed_dist"]
            count = int((deficit > 1e-5).sum())
            failures += count
            shortfall = max(shortfall, float(deficit.max()))
            if count:
                pose_failures[guards[i]["pose_key"]] = dict(samples=count, max_shortfall=float(deficit.max()))
            # Include near-active rows so correcting one sample does not consume its neighbor's clearance.
            keep = deficit > -.002
            if not keep.any():
                continue
            triangles = surface.tris[query["nearest_tri"][keep]]
            corners = surface.verts[triangles]
            _, a, b, c = metrics.closest_points_on_triangles(
                points[keep], corners[:, 0, None], corners[:, 1, None], corners[:, 2, None])
            body_bary = np.column_stack((a.ravel(), b.ravel(), c.ravel()))
            normal = metrics.normalize_rows(np.einsum("ij,ijk->ik", body_bary, surface.vert_normals[triangles]))
            rows = (normal[:, None, None, :] * weights[i, None, :, None, None]
                    * coefficient[keep, None, :, None])
            rows[:, :, freeze[neighbors], 0] = 0.
            planes.append(rows.reshape(len(rows), -1))
            limits.append(deficit[keep])
        history.append(dict(failed_samples=failures, max_shortfall=shortfall, poses=pose_failures))
        if not failures:
            break
        planes.append(competing_rows)
        limits.append(np.minimum(.005, gap) - gap - competing_rows @ corrections.ravel())
        # Project the increment, then enforce the original cap on the total motion.
        increment = project(np.zeros_like(corrections), np.concatenate(planes), np.concatenate(limits),
                            weights, iterations=384)
        corrections += increment
        peak = np.linalg.norm((weights @ corrections.reshape(2, -1)).reshape(len(weights), -1, 3), axis=2).max()
        corrections *= min(1., CAP / max(1e-12, peak))
    return corrections, history


def redistribute_supported(state, guards, support, winter_motion, focus, pinned, *, field_cap=.25):
    """Fit each vertex using only fields with existing authored motion there."""
    capture, disk, pre = state["capture"], state["cloth"]["fields"], state["completed_pre"]
    traced = capture["trace"]["sliders"]
    names = [name for name in eligible_fields(state, guards) if name in pre
             and traced.get(name, {}).get("path") == "authored_upgrade"
             and np.array_equal(pre[name], capture["fields"][name])]
    weights = np.array([[guard["weights"].get(name, 0.) for name in names] for guard in guards])
    local = np.minimum(np.linalg.norm(np.stack([disk[n][support] for n in names]), axis=2),
                       np.linalg.norm(np.stack([pre[n][support] for n in names]), axis=2))
    mapped = np.zeros((len(names), len(support), 3))
    details = []
    for i, vertex in enumerate(support):
        present = local[:, i] >= .05
        count = int(present.sum())
        entry = dict(vertex=int(vertex), locally_supported=count)
        details.append(entry)
        if not count:
            entry.update(scale=0., reason="no_supported_fields")
            continue
        # Weighted field norm favors sliders that already move this vertex.
        magnitude = local[present, i]
        weighted = weights[:, present] * magnitude
        try:
            direction = magnitude * witness_direction(weighted, pinned, focus)
        except ValueError:
            entry.update(scale=0., reason="no_isolated_direction")
            continue
        proposal = direction[:, None] * winter_motion[i]
        ratios = np.linalg.norm(proposal, axis=1) / magnitude
        pose_peak = np.linalg.norm(weights[:, present] @ proposal, axis=1).max()
        scale = min(1., field_cap / max(1e-12, ratios.max()), CAP / max(1e-12, pose_peak))
        mapped[present, i] = scale * proposal
        entry.update(scale=float(scale), maximum_field_fraction=float(ratios.max() * scale),
                     strongest_fields=[names[j] for j in np.flatnonzero(present)[np.argsort(-np.abs(direction))[:3]]])
    return names, weights, mapped, details


def run(state, probe, *, edge_patch=False, witness_report=None, line_search=False, competing=False,
        residual=False, supported=False, source_run=None, manifest=None):
    c, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    editable, stress = c["editable"], c["stress"]
    blocked = context.tier3_sliders(stress)
    if not set(SLIDERS) <= editable - blocked or not all(s in cloth["fields"] for s in SLIDERS):
        raise ValueError("The authored pair must be editable existing fields")
    m, morph = probe.Metrics, probe.MorphEngine
    stack = morph.stack_weighted_deltas
    sg, mean, _, rest, oracle, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    v = c["sg"].verts
    guards = c["guards"]
    keys = [g["pose_key"] for g in guards]
    winter = keys.index("BustierXL@1")
    anchor = [i for i, key in enumerate(keys) if key in assay.POSES]
    weights = np.array([[g["weights"].get(s, 0.) for s in SLIDERS] for g in guards])
    pre = state["completed_pre"]
    if any(not np.array_equal(pre[s], c["fields"][s]) for s in SLIDERS):
        raise ValueError("Reconciled pair differs from stress input")

    def spike(pose):
        return m.compute_spikes(sg.verts, pose, eu=edges[0], ev=edges[1])["spike_mask"]

    positions = [v.astype(float) + stack(pre, g["weights"], v).astype(float) for g in guards]
    masks = [spike(x.astype(v.dtype)) for x in positions]
    if any(mask.sum() != state["scores"][key]["pre_stress"]["spike_verts"] for key, mask in zip(keys, masks)):
        raise ValueError("Pre-stress spike parity failed")
    base = positions[winter]
    omitted = [float(weights[winter, j]) * pre[s] for j, s in enumerate(SLIDERS)]
    joint_only = (masks[winter] & spike((base - omitted[0]).astype(v.dtype))
                  & spike((base - omitted[1]).astype(v.dtype))
                  & ~spike((base - omitted[0] - omitted[1]).astype(v.dtype)))
    seeds = np.flatnonzero(joint_only & ~locked)
    if not len(seeds):
        return dict(selected="h9b", reason="no_unlocked_joint_spikes", joint_only=int(joint_only.sum()))
    prior_attempts = {}
    if witness_report:
        evidence = json.loads(witness_report.read_bytes())
        if evidence["source_run"] != source_run or evidence["manifest_sha256"] != manifest:
            raise ValueError("P17c witness report does not match the verified capture")
        stage = "P17d" if competing else "P17c"
        prior_attempts = {(x["vertex"], x["strength"]): x for x in evidence["trials"][stage]["attempts"]
                          if x["reason"] == "sampled_clearance_regression"}
        if (line_search or competing) and prior_attempts:
            # Prefer the prior direction with the fewest full-Winter failed samples.
            index, attempt = min(prior_attempts.items(), key=lambda item: (item[1]["samples"], -item[0][1]))
            prior_attempts = {index: attempt}
        seeds = np.array(sorted({i for i, _ in prior_attempts}), dtype=int)
        if not len(seeds) or not (joint_only & ~locked)[seeds].all():
            raise ValueError("Expected eligible clearance failures from P17c")
    u, w = edges
    supports = {}
    for vertex in seeds:
        neighbors = np.unique(np.r_[u[w == vertex], w[u == vertex]]) if edge_patch else np.array([], dtype=int)
        supports[vertex] = np.r_[vertex, neighbors[~locked[neighbors]]]
    support = np.unique(np.concatenate(list(supports.values())))
    faces = sg.tris[np.isin(sg.tris, support).any(axis=1)]
    ids, bary = dense_grid(v, faces, positions, edge_growth=2 * CAP)
    # Dense grid includes vertices and triangle interiors. Add material edge midpoints.
    eu, ev = m.unique_edges(faces)
    ids = np.concatenate([ids, np.column_stack([eu, ev, ev])])
    bary = np.concatenate([bary, np.tile([.5, .5, 0.], (len(eu), 1))])
    keep = (np.isin(ids, support) & (bary > 0)).any(axis=1)
    ids, bary = ids[keep], bary[keep]
    eps = float(scoring.get("eps", m.DEFAULT_VISIBILITY_EPS))
    surfaces, normals, distances = [], [], []
    for g, posed in zip(guards, positions):
        surf = m.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, g["weights"], body.base_verts),
                                      body.base_tri_arr)
        xyz = np.einsum("ij,ijc->ic", bary, posed.astype(v.dtype)[ids]) if edge_patch else np.einsum(
            "ij,ijc->ic", bary, posed[ids])
        query = m.query_signed_distance(xyz, surf, eps=eps)
        surfaces.append(surf)
        normals.append(surf.face_normals[query["nearest_tri"]])
        distances.append(query["signed_dist"])
    normals, distances = np.stack(normals), np.stack(distances)
    displacements = [positions[i] - v for i in anchor]
    desired = np.stack([mean @ d - d for d in displacements])
    fit = np.linalg.pinv(weights[anchor]) @ desired.reshape(len(anchor), -1)
    fit = fit.reshape(2, len(v), 3)
    attempts = []
    survivors = []
    for vertex in seeds:
        neighbors = supports[vertex]
        coefficient = np.sum((ids[:, :, None] == neighbors) * bary[:, :, None], axis=1)
        active = (coefficient > 0).any(axis=1)
        planes = (normals[:, active, None, None, :] * weights[:, None, :, None, None]
                  * coefficient[active][None, :, None, :, None])
        if edge_patch:
            # Move the center and its neighbors toward one another in displacement space.
            gaps = np.stack([d[vertex] - d[neighbors[1:]] for d in displacements])
            goal = np.zeros((len(anchor), len(neighbors), 3))
            if len(neighbors) > 1:
                goal[:, 0] = -.5 * gaps.mean(axis=1)
                goal[:, 1:] = .5 * gaps
            target = (np.linalg.pinv(weights[anchor]) @ goal.reshape(len(anchor), -1)).reshape(2, -1, 3)
        else:
            target = fit[:, neighbors].copy()
        target[:, freeze[neighbors], 0] = 0
        planes[:, :, :, freeze[neighbors], 0] = 0
        planes = planes.reshape(-1, target.size)
        limit = np.minimum(distances[:, active], eps) - distances[:, active]
        if competing:
            prior = next(row for (center, _), row in prior_attempts.items() if center == vertex)
            witnesses = [w for w in prior["witnesses"]["worst"] if w["triangles"][0] != w["triangles"][1]]
            competing_rows, gap = competing_witness_planes(
                m, surfaces[winter], positions[winter].astype(v.dtype), witnesses, neighbors, weights[winter], freeze)
            if not len(gap) or (gap < -1e-6).any():
                raise ValueError("Expected competing witnesses farther from the baseline samples")
            # Keep a positive gap when possible without requiring baseline motion.
            planes = np.concatenate([planes, competing_rows * 2.])
            limit = np.r_[limit.ravel(), 2. * (np.minimum(.005, gap) - gap)]
        if residual or supported:
            steps = [(1., .8), (1., 1.)]
        elif line_search:
            steps = [(strength, i / 40) for center, strength in prior_attempts if center == vertex
                     for i in range(1, 41)]
        elif competing:
            steps = [(1., fraction) for fraction in (.4, .6, .8, 1.)]
        else:
            steps = [(strength, 1.) for strength in (.25, .5, 1.)]
        directions = {}
        proposals = [(strength, fraction, field_cap) for strength, fraction in steps
                     for field_cap in ((.25, .5, 1.) if supported else (None,))]
        for strength, fraction, field_cap in proposals:
            if witness_report and (vertex, strength) not in prior_attempts:
                continue
            if strength not in directions:
                directions[strength] = project(strength * target, planes, limit.ravel(), weights,
                                               iterations=192 if competing else 48)
            correction = fraction * directions[strength]
            if residual:
                correction, history = refine_patch(
                    state, m, stack, pre, guards, surfaces, ids[active], bary[active], neighbors,
                    weights, coefficient[active], distances[:, active], competing_rows, gap, freeze,
                    correction, eps, range(len(guards)), refreshes=5)
            field_names, field_weights, field_correction = SLIDERS, weights, correction
            if supported:
                pin = [i for i, key in enumerate(keys) if key.startswith("Tier3:")
                       or key in ("BustierXL@0", "PlusOnBaphomet@0", "PlusOnBaphomet@1")]
                winter_motion = (weights[winter] @ correction.reshape(2, -1)).reshape(-1, 3)
                field_names, field_weights, field_correction, details = redistribute_supported(
                    state, guards, neighbors, winter_motion, winter, pin, field_cap=field_cap)
            moves = (field_weights @ field_correction.reshape(len(field_names), -1)).reshape(len(weights), -1, 3)
            attempt = dict(vertex=int(vertex), strength=strength, peak=float(np.linalg.norm(moves, axis=2).max()))
            if edge_patch:
                attempt["support"] = neighbors.tolist()
            if line_search or competing:
                attempt["fraction"] = fraction
            if competing:
                if not supported:
                    attempt["linearized_witness_gaps"] = (gap + competing_rows @ correction.ravel()).tolist()
            if residual:
                attempt["residual_history"] = history
            attempts.append(attempt)
            # Evaluate the actual two field updates, including float32 accumulation.
            updated = {}
            for j, name in enumerate(field_names):
                if np.any(field_correction[j]):
                    updated[name] = pre[name].copy()
                    updated[name][neighbors] += field_correction[j]
            tested_fields = {**pre, **updated}
            def posed_at(i):
                return (v.astype(float) + stack(tested_fields, guards[i]["weights"], v).astype(float)).astype(v.dtype)

            if supported:
                attempt.update(field_cap=field_cap, local_support=details, changed_fields=sorted(updated),
                               pinned_pose_error={keys[i]: float(np.abs(
                                   posed_at(i) - positions[i].astype(v.dtype)).max()) for i in pin})
                if max(attempt["pinned_pose_error"].values()) > 2e-5:
                    raise ValueError("Float32 field updates moved a pinned pose")
            posed = posed_at(winter)
            after = spike(posed)
            attempt.update(removed=np.flatnonzero(masks[winter] & ~after).tolist(),
                           introduced=np.flatnonzero(after & ~masks[winter]).tolist())
            if line_search:
                xyz = np.einsum("ij,ijc->ic", bary[active], posed[ids[active]])
                depth = m.query_signed_distance(xyz, surfaces[winter], eps=eps)["signed_dist"]
                bad_at_winter = clearance.new_contact_or_depth(distances[winter, active], depth, eps)
                attempt["winter_clearance_failures"] = int(bad_at_winter.sum())
                if fraction == 1.:
                    prior = prior_attempts[vertex, strength]
                    if (attempt["removed"] != prior["removed"] or attempt["introduced"] != prior["introduced"]
                            or attempt["winter_clearance_failures"] != prior["samples"]):
                        raise ValueError("Full line-search step failed P17c reproduction")
            if not attempt["removed"] or attempt["introduced"]:
                attempt["reason"] = "spike_screen"
                continue
            order = [winter, *(i for i in range(len(guards)) if i != winter)]
            for i in order:
                posed = posed_at(i)
                new_points = np.einsum("ij,ijc->ic", bary[active], posed[ids[active]])
                signed = m.query_signed_distance(new_points, surfaces[i], eps=eps)["signed_dist"]
                bad = clearance.new_contact_or_depth(distances[i, active], signed, eps)
                if bad.any():
                    attempt.update(reason="sampled_clearance_regression", pose=keys[i], samples=int(bad.sum()),
                                   max_shortfall=float((np.minimum(distances[i, active], eps) - signed).max()))
                    if supported and i == winter:
                        before = state["scores"][keys[i]]["pre_stress"]
                        judged = probe.judge_snapshot(sg, posed, surfaces[i], rest, oracle, scoring, keys[i])
                        attempt["rejected_candidate_judge_changes"] = {
                            key: {"before": before[key], "after": value}
                            for key, value in judged.items() if value != before[key]
                        }
                    if witness_report and not (line_search or competing):
                        prior = prior_attempts[vertex, strength]
                        if (any(attempt[k] != prior[k] for k in ("pose", "samples", "removed", "introduced", "support"))
                                or abs(attempt["max_shortfall"] - prior["max_shortfall"]) > 1e-5):
                            raise ValueError("P17c clearance witness failed reproduction")
                        before_points = np.einsum("ij,ijc->ic", bary[active], positions[i].astype(v.dtype)[ids[active]])
                        attempt["witnesses"] = clearance_witnesses(
                            m, surfaces[i], before_points, new_points, ids[active], bary[active], eps, bad)
                        attempt["judge_before"] = state["scores"][keys[i]]["pre_stress"]
                        attempt["judge_after"] = probe.judge_snapshot(
                            sg, posed, surfaces[i], rest, oracle, scoring, keys[i])
                    break
            else:
                for i in order:
                    score = probe.judge_snapshot(sg, posed_at(i), surfaces[i], rest, oracle, scoring, keys[i])
                    before = state["scores"][keys[i]]["pre_stress"]
                    failed = [k for k in (*clearance.CLEARANCE_MEASURES, *clearance.STRAIN_MEASURES, "spike_verts")
                              if score[k] > before[k] + 1e-6]
                    if failed:
                        attempt.update(reason="judge_regression", pose=keys[i], measures=failed)
                        break
                else:
                    attempt["reason"] = "passed_pre_stress"
                    survivors.append((attempt, updated))
    result = dict(selected="h9b", joint_only=int(joint_only.sum()), tested_vertices=seeds.tolist(),
                  attempts=attempts, passed_pre_stress=len(survivors))
    if witness_report and not (line_search or competing):
        if len(attempts) != len(prior_attempts) or any("witnesses" not in row for row in attempts):
            raise ValueError("Not all prior failures were reproduced")
        return dict(result, reason="clearance_witness_diagnostic", witness_report_sha256=cache.digest(witness_report))
    if not survivors:
        return dict(result, reason="no_pre_stress_candidate_passed")
    winner, updates = min(survivors, key=lambda pair: (-len(pair[0]["removed"]), pair[0]["peak"]))
    injected = {**c["fields"], **updates}
    replayed = ws5_upstream.replay(probe.Converter, c["engine"], c["pre_sg"], injected, editable, stress)
    final, changes = context.materialize(replayed, c["fields"], c["legacy"], cloth["fields"], editable, blocked,
                                         cloth["xf"], morph, retained_authored=state["retained_authored"])
    scores = ws5_upstream.evaluate(SimpleNamespace(ref=body), sg, cloth["fields"], final, guards, scoring, m,
                                   stack, probe.judge_snapshot, candidate_label=LABEL,
                                   measures_to_score=probe.ws5_native_correction.JUDGE_MEASURES)
    drift = [name for name in changes["changed_sliders"] if
             np.any(final[name][locked] != cloth["fields"][name][locked]) or
             np.any(final[name][freeze, 0] != cloth["fields"][name][freeze, 0])]
    result.update(changes, **outcome(scores), protected_drift=drift, poses=scores["poses"], winner=winner)
    result["strict_shadow_pass"] &= (not drift and not changes["tier3_changes_suppressed"]
                                      and scores["candidate_totals"]["spike_verts"] < scores["h9b_totals"]["spike_verts"])
    return dict(result, reason="scored_shadow_candidate")
