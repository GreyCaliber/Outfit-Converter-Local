"""Screen guarded relative edge-length curvature on the Gorget small-face patch."""
from dataclasses import asdict

import numpy as np
from scipy.sparse import csr_matrix, vstack

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import EdgePatchExperiment, edge_lengths
from ws5_gorget_edge_small import include_small_faces
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE, projected_curvature, projected_objective, stretch_violation
from ws5_retarget_edge_energy import EDGE_WEIGHT, RelativeEdgePenalty
from ws5_retarget_energy import DegenerateGeometry, edge_frames
from ws5_retarget_nonlinear import frank_wolfe_step


def decoded_geometry(report, scorer, starts, poses, preserved, selected, penalty):
    poses = np.asarray(poses, dtype=float)
    keys = [spec["pose_key"] for spec in scorer.panel]
    u, v = penalty.edges
    candidate_vectors = poses[:, v] - poses[:, u]
    lengths = np.linalg.norm(candidate_vectors, axis=-1)
    before = np.linalg.norm(penalty.start_vectors, axis=-1)
    edge_stats, reversals = [], []
    for edge_index, ranked in enumerate(report["ranked_edges"]):
        pose_stats = {}
        for i, key in enumerate(keys):
            baseline = before[i, edge_index]
            reference = penalty.target_lengths[i, edge_index]
            length = lengths[i, edge_index]
            dot = float(candidate_vectors[i, edge_index] @ penalty.start_vectors[i, edge_index])
            projected = float(dot / baseline) if baseline > 0. else None
            pose_stats[key] = dict(h9b_length=float(reference), trim_length=float(baseline),
                                   candidate_length=float(length), candidate_to_trim=(
                                       float(length / baseline) if baseline > 0. else None),
                                   candidate_to_h9b=float(length / reference) if reference > 0. else None,
                                   signed_projection=projected)
            if projected is not None and projected <= 0.:
                reversals.append(dict(edge_id=ranked["edge_id"], pose=key, signed_projection=projected))
        edge_stats.append(dict(**ranked, poses=pose_stats))

    a, b = scorer.edges
    selected_vertices = np.r_[u, v]
    incident = np.isin(a, selected_vertices) | np.isin(b, selected_vertices)
    adjacent = np.flatnonzero(incident & ~np.isin(np.arange(len(a)), selected))
    growth = dict(edge_count=len(adjacent), peak=0., edge=None, pose=None)
    if len(adjacent):
        edges = a[adjacent], b[adjacent]
        delta = edge_lengths(poses, edges) - edge_lengths(starts, edges)
        pose_index, edge_index = np.unravel_index(delta.argmax(), delta.shape)
        if delta[pose_index, edge_index] > 0.:
            growth.update(peak=float(delta[pose_index, edge_index]),
                          edge=[int(a[adjacent[edge_index]]), int(b[adjacent[edge_index]])],
                          pose=keys[pose_index])
    clean_strain = dict(peak=0., pose=None, triangle=None)
    for key, model, pose in zip(keys, preserved, poses, strict=True):
        if not len(model.tris):
            continue
        da, db = edge_frames(pose, model.tris)
        stretches = np.linalg.svd(np.stack((da, db), axis=-1) @ model.inverse, compute_uv=False)
        strain = np.abs(stretches - 1.).max(axis=1)
        face = int(strain.argmax())
        if strain[face] > clean_strain["peak"]:
            clean_strain.update(peak=float(strain[face]), pose=key, triangle=model.tris[face].tolist())
    report["edge_penalty_geometry"] = dict(ranked_edges=edge_stats, nonpositive_projection=reversals,
                                          peak_unpenalized_adjacent_growth=growth, peak_clean_strain=clean_strain)
    return penalty.value(lengths)


def solve(report, local, preserved, reference, starts, basis, rows, limits, scorer):
    starts = np.asarray(starts, dtype=float)
    selected = np.array([ranked["edge_id"] for ranked in report["ranked_edges"]], dtype=int)
    penalty = RelativeEdgePenalty(scorer.rest, reference, starts, basis, tuple(e[selected] for e in scorer.edges))
    base = projected_objective(local, preserved, starts, basis)
    base_hessian = projected_curvature(preserved, starts, basis)
    edge_hessian = penalty.hessian_vector_at_trim()
    zero = np.zeros(basis.shape[1])
    base_cache = None

    def evaluate_base(coefficients):
        nonlocal base_cache
        if base_cache is None or not np.array_equal(base_cache[0], coefficients):
            base_cache = coefficients.copy(), base(coefficients)
        return base_cache[1]

    base_before, _ = evaluate_base(zero)
    edge_before = penalty.value(np.linalg.norm(penalty.start_vectors, axis=-1))
    combined_before = base_before + edge_before
    matrix = vstack(rows, format="csr") if rows else csr_matrix((0, basis.shape[1]))
    upper = np.concatenate(limits) if rows else np.empty(0)
    pose_basis = basis[:starts.size]
    trial_details = []

    def objective(coefficients):
        energy, gradient = evaluate_base(coefficients)
        edge_energy, edge_gradient = penalty.projected(coefficients)
        return energy + edge_energy, gradient + edge_gradient

    def hessian_vector(direction):
        return base_hessian(direction) + edge_hessian(direction)

    def oracle(gradient):
        return restoration.solve_step(gradient, [matrix], [upper], primal_feasibility_tolerance=LINEAR_TOLERANCE)

    def exact(coefficients):
        stretch = stretch_violation(scorer, starts, pose_basis, coefficients)
        try:
            base_after, _ = evaluate_base(coefficients)
        except DegenerateGeometry:
            base_after = np.nan
        moving = bool(np.any(coefficients))
        veto = moving and (not np.isfinite(base_after) or base_after >= base_before)
        if moving:
            trial_details.append(dict(base_objective_after=base_after if np.isfinite(base_after) else None,
                                      strict_base_veto=veto,
                                      exact_stretch_violation=stretch if np.isfinite(stretch) else None))
        return float(np.maximum(float(veto), stretch))

    result = frank_wolfe_step(objective, hessian_vector, matrix, upper, BOUND, exact, oracle,
                              tolerance=LINEAR_TOLERANCE)
    trials = [dict(**asdict(trial), **details) for trial, details in zip(result.trials, trial_details, strict=True)]
    diagnostics = dict(status=result.status, message=result.message, trials=trials, edge_weight=EDGE_WEIGHT,
                       objective_before=base_before if np.isfinite(base_before) else None,
                       edge_penalty_before=edge_before if np.isfinite(edge_before) else None,
                       combined_objective_before=combined_before if np.isfinite(combined_before) else None)

    def assess_decoded(poses, base_after, solver_report):
        edge_after = decoded_geometry(report, scorer, starts, poses, preserved, selected, penalty)
        combined = base_after + edge_after
        solver_report.update(edge_penalty_after=edge_after if np.isfinite(edge_after) else None,
                             combined_objective_after=combined if np.isfinite(combined) else None)
        return [] if np.isfinite(combined) and combined < combined_before else ["Decoded combined objective did not decrease"]

    return (result.coefficients if result.status == "accepted" else None), diagnostics, assess_decoded


if __name__ == "__main__":
    raise SystemExit(restoration.main(objective_solver=solve, patch_experiment=EdgePatchExperiment(),
                                      local_face_selector=include_small_faces,
                                      label="Gorget guarded edge-penalty screen", description=__doc__))
