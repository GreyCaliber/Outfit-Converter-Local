"""Screen one curvature-aware cached Gorget proposal from the verified trim."""
from dataclasses import asdict

import numpy as np
from scipy.sparse import csr_matrix, vstack

import ws5_gorget_restoration as restoration
from ws5_retarget_energy import accumulate, edge_frames
from ws5_retarget_nonlinear import frank_wolfe_step


BOUND = .03  # Experiment B's per-coefficient box.
LINEAR_TOLERANCE = 1e-9


def projected_objective(local, preserved, starts, basis):
    starts = np.asarray(starts)
    pose_count = len(starts)
    vertex_shape = starts.shape[1:]
    transpose = basis.T

    def evaluate(coefficients):
        motion = (basis @ coefficients).reshape(-1, *vertex_shape)
        value, derivative = restoration.evaluate_energy(
            local, preserved, starts + motion[:pose_count], motion[pose_count:], coefficients)
        return value, transpose @ derivative.ravel() + coefficients

    return evaluate


def projected_curvature(preserved, starts, basis):
    """Apply the clean ARAP and displacement Hessians in coefficient space."""
    starts = np.asarray(starts)
    vertex_shape = starts.shape[1:]
    transpose = basis.T
    reference_frames = []
    for model, pose in zip(preserved, starts, strict=True):
        a, b = edge_frames(pose, model.tris)
        reference_frames.append(np.stack((a, b), axis=-1) @ model.inverse)

    def apply(direction):
        motion = (basis @ direction).reshape(-1, *vertex_shape)
        derivative = 2. * motion
        for index, (model, q) in enumerate(zip(preserved, reference_frames, strict=True)):
            a, b = edge_frames(motion[index], model.tris)
            df = np.stack((a, b), axis=-1) @ model.inverse
            # At the zero-residual reference, the ARAP residual derivative is
            # Q sym(Q.T dF). Bending and local restoration use first order only.
            projected = q.transpose(0, 2, 1) @ df
            symmetric = .5 * (projected + projected.transpose(0, 2, 1))
            adjoint = (model.area[:, None, None] * (q @ symmetric)) @ model.inverse.transpose(0, 2, 1)
            derivative[index] = accumulate(motion[index], model.tris, adjoint[:, :, 0], adjoint[:, :, 1])
        return direction + transpose @ derivative.ravel()

    return apply


def stretch_violation(scorer, starts, pose_basis, coefficients):
    posed = starts + (pose_basis @ coefficients).reshape(starts.shape)
    if not np.isfinite(posed).all():
        return np.inf
    metrics = scorer.probe.Metrics
    peak = np.max([metrics.count_bad_edges(scorer.rest, pose, *scorer.edges)[1] for pose in posed])
    return float(np.maximum(0., peak - 4.))


def solve(local, preserved, starts, basis, rows, limits, scorer):
    starts = np.asarray(starts, dtype=float)
    objective = projected_objective(local, preserved, starts, basis)
    hessian_vector = projected_curvature(preserved, starts, basis)
    pose_basis = basis[:starts.size]
    matrix = vstack(rows, format="csr") if rows else csr_matrix((0, basis.shape[1]))
    upper = np.concatenate(limits) if rows else np.empty(0)

    def linear_oracle(gradient):
        return restoration.solve_step(gradient, [matrix], [upper],
                                      primal_feasibility_tolerance=LINEAR_TOLERANCE)

    def exact(coefficients):
        return stretch_violation(scorer, starts, pose_basis, coefficients)

    result = frank_wolfe_step(objective, hessian_vector, matrix, upper, BOUND, exact, linear_oracle,
                              tolerance=LINEAR_TOLERANCE)
    report = dict(status=result.status, message=result.message, objective_before=result.objective_before,
                  trials=[asdict(trial) for trial in result.trials])
    return (result.coefficients if result.status == "accepted" else None), report


if __name__ == "__main__":
    raise SystemExit(restoration.main(solver=solve, label="Gorget nonlinear screen", description=__doc__))
