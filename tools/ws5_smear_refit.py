"""P43 cached Gorget refit with pose-preserving slider redistribution."""
import json

import numpy as np
from scipy.linalg import null_space
from scipy.optimize import linprog
from scipy.sparse import csr_matrix, hstack

import ws5_feasibility as feasibility
import ws5_edge_relief as edge_relief
import ws5_native_context as context
import ws5_replay_cache as cache
import ws5_slider_fit as fit
import ws5_spike_relax as relax


def smear_error(metrics, verts, posed, tris):
    high, low = metrics.deformation_scales(verts, posed, tris)
    return high - metrics.SMEAR_ANISO * np.maximum(low, 1e-6)


def correction_basis(weights, support, vertices, freeze, size):
    """Columns cancel at every guard while using only supported coordinates."""
    columns = []
    for vertex in vertices:
        rows = np.flatnonzero(support[:, vertex])
        basis = null_space(weights[:, rows], rcond=fit.RANK_TOL)
        for axis in range(int(freeze[vertex]), 3):
            for vector in basis.T:
                column = np.zeros(size)
                column[rows, vertex, axis] = vector
                columns.append(column)
    return np.asarray(columns)


def solve_steps(verts, fields, tris, metrics, weights, support, freeze, start):
    """Project new smear out through successive local linear constraints."""
    current = start.copy()
    area_ok = metrics.tri_areas(verts, tris) > metrics.TRI_MIN_AREA
    baseline = np.array([smear_error(metrics, verts, verts + field, tris) for field in fields])
    allowed = (baseline <= 0.) & area_ok
    history = []
    working = np.zeros_like(allowed)
    local = np.array([[0, 1, 2]])
    for _ in range(8):
        posed = verts[None] + (fields + current).astype(np.float32)
        values = np.array([smear_error(metrics, verts, xyz, tris) for xyz in posed])
        new = allowed & (values > 0.)
        record = dict(new_smear=int(new.sum()), peak_excess=float(values[new].max(initial=0.)))
        history.append(record)
        if not new.any():
            return current, history
        working |= new
        vertices = np.unique(tris[np.where(working)[1]])
        basis = correction_basis(weights, support, vertices, freeze, current.shape)
        if not len(basis):
            break
        sliders, faces = np.where(working)
        jacobian = np.zeros((len(sliders), len(basis)))
        for row, (slider, face) in enumerate(zip(sliders, faces)):
            ids = tris[face]
            p = posed[slider, ids].astype(float)
            rest = verts[ids]
            derivative = np.zeros((3, 3))
            for j in range(3):
                for axis in range(3):
                    h = np.zeros((3, 3))
                    h[j, axis] = 1e-5
                    a, b = (smear_error(metrics, rest, p + sign * h, local)[0] for sign in (1, -1))
                    derivative[j, axis] = (a - b) / 2e-5
            jacobian[row] = np.einsum("vca,ca->v", basis[:, slider, ids, :], derivative)
        n = len(basis)
        # Only the already failing faces get a numerical margin. Nearby faces
        # remain guarded in subsequent iterations if they cross the threshold.
        rhs = -values[working] - 0.0001 * new[working]
        matrix = csr_matrix(jacobian)
        linear = hstack([matrix, -matrix], format="csr")
        for cap in (.05, .1, .25, .5):
            fit_result = linprog(np.ones(2 * n), A_ub=linear, b_ub=rhs,
                                 bounds=(0., cap), method="highs")
            if fit_result.success:
                break
        record.update(variables=n, guarded_faces=int(working.sum()), feasible=bool(fit_result.success),
                      coefficient_bound=cap)
        if not fit_result.success:
            break
        coefficients = fit_result.x[:n] - fit_result.x[n:]
        current += np.tensordot(coefficients, basis, axes=1)
    return current, history


def run(state, probe, directory, report, path, *, trial_name="P43"):
    source = json.loads(path.read_bytes())
    source_trial = "P44" if trial_name == "P45" else "P42"
    if any(source[k] != report[k] for k in ("source_run", "manifest_sha256", "parity")):
        raise ValueError(f"{source_trial} source disagrees with verified capture")
    trial = source["trials"][source_trial]
    result = dict(source=source["run"], selected="h9b", accepted=False, attempts={}, focus=trial["focus"])
    attempt = trial["attempts"].get(source_trial.lower())
    if not attempt or not attempt["individual_slider_geometry_regressions"]:
        return dict(result, reason="no_smearing_source")
    c, cloth = state["capture"], state["cloth"]
    fields, verts = cloth["fields"], cloth["v"]
    names = attempt["fields"]
    allowed = set(c["editable"]) - context.tier3_sliders(c["stress"])
    if not set(names) <= allowed or set(names) & set(trial.get("excluded_fields", [])):
        raise ValueError("Fixed slider in refit source")
    morph, metrics = probe.MorphEngine, probe.Metrics
    artifact = path.parent / attempt["artifact"]
    result["source_osd_sha256"] = cache.digest(artifact)
    previous = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, artifact)
    base = np.stack([fields[n] for n in names])
    edits = np.stack([previous[n].astype(float) - fields[n] for n in names])
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    if np.any(edits[:, locked]) or np.any(edits[:, freeze, 0]) or np.any(edits[~np.any(base != 0, axis=2)]):
        raise ValueError("Unsupported refit source")
    support = np.any(edits != 0, axis=2)
    guards = c["guards"]
    weights = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    projected, result["iterations"] = solve_steps(verts, base, sg.tris, metrics, weights, support, freeze, edits)
    label = trial_name.lower()
    file = directory / f"{label}.osd"
    candidate = fit.serialize(fields, projected, names, state["block_map"], cloth["xf"], morph, file)
    for name, delta in zip(names, projected):
        if np.any(candidate[name][delta == 0.] != fields[name][delta == 0.]):
            raise ValueError("Round trip changed an unedited coordinate")
    stack = morph.stack_weighted_deltas
    drift = {}
    extra = relax.midpoints(guards, (.25, .75)) if trial_name == "P45" else []
    for g in guards + relax.midpoints(guards) + extra:
        w = g["weights"]
        drift[g["pose_key"]] = float(np.max(np.abs(stack(candidate, w, verts) - stack(previous, w, verts))))
    result["source_pose_drift"] = drift
    if max(drift.values()) > fit.ROUNDTRIP_TOL:
        return dict(result, reason="source_pose_drift")
    relax.score_schedules(state, probe, sg, edges, support.any(axis=0), candidate, names, file, result, label,
                          quarterpoints=bool(extra))
    return dict(result, reason="screened_smear_refit")


def adjust_serialized(state, probe, directory, report, path, *, trim=False):
    """Scale P43 or restore H9b at P45's regressed Plus edge endpoints."""
    source = json.loads(path.read_bytes())
    source_trial = "P45" if trim else "P43"
    if any(source[k] != report[k] for k in ("source_run", "manifest_sha256", "parity")):
        raise ValueError(f"{source_trial} source disagrees with verified capture")
    trial = source["trials"][source_trial]
    attempt = trial["attempts"][source_trial.lower()]
    if not trim and not attempt["strict_shadow_pass"]:
        raise ValueError("P43 source failed its standard relative screen")
    c, cloth = state["capture"], state["cloth"]
    morph = probe.MorphEngine
    names = attempt["fields"]
    if not set(names) <= set(c["editable"]) - context.tier3_sliders(c["stress"]):
        raise ValueError("Fixed slider in serialized source")
    fields = cloth["fields"]
    source_file = path.parent / attempt["artifact"]
    previous = fit.decode_fields(fields, names, state["block_map"], cloth["xf"], morph, source_file)
    delta = np.stack([previous[n].astype(float) - fields[n] for n in names])
    sg, _, _, _, _, edges, locked, freeze, *_ = feasibility.pose_context(state, probe)
    if np.any(delta[:, locked]) or np.any(delta[:, freeze, 0]):
        raise ValueError("Protected coordinate in serialized source")
    if any(np.any(d[~np.any(fields[n] != 0., axis=1)]) for n, d in zip(names, delta)):
        raise ValueError("Source created an unsupported row")
    strength = 1. if trim else .45
    label = "p46" if trim else "p44"
    result = dict(source=source["run"], source_osd_sha256=cache.digest(source_file), selected="h9b",
                  accepted=False, attempts={}, focus=trial["focus"], strength=strength)
    if trim:
        guards = c["guards"] + relax.midpoints(c["guards"], (.25, .5, .75))
        schedule = {g["pose_key"]: g["weights"] for g in guards}
        witnesses = {}
        for metrics in trial["attempts"].values():
            for pose in metrics["judge_regressions"]["worst_edge_stretch"]:
                if not pose.startswith("Plus"):
                    continue
                w = schedule[pose]
                verts = cloth["v"]
                stack = morph.stack_weighted_deltas
                old = edge_relief.peak_edge(verts, verts + stack(fields, w, verts), edges, probe.Metrics)
                new = edge_relief.peak_edge(verts, verts + stack(previous, w, verts), edges, probe.Metrics)
                if old is not None and new is not None and set(old[:2]) == set(new[:2]):
                    witnesses[pose] = list(new[:2])
        if not witnesses:
            return dict(result, reason="no_matching_edge_witness")
        restored = sorted({v for edge in witnesses.values() for v in edge if np.any(delta[:, v])})
        result.update(edge_witnesses=witnesses, restored_vertices=restored)
        delta[:, restored] = 0.
    artifact = directory / f"{label}.osd"
    decoded = fit.serialize(fields, strength * delta, names, state["block_map"], cloth["xf"], morph, artifact)
    for n, d in zip(names, delta):
        if np.any(decoded[n][d == 0.] != fields[n][d == 0.]):
            raise ValueError("Round trip changed an unedited coordinate")
    active = np.any(delta != 0., axis=(0, 2))
    relax.score_schedules(state, probe, sg, edges, active, decoded, names, artifact, result, label,
                          quarterpoints=True)
    return dict(result, reason="screened_witness_restore" if trim else "screened_quarterpoint_backtrack")
