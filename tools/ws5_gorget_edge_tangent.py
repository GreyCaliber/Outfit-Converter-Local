"""Measure edge shortening in the trim-based linear model without exporting a proposal."""
import numpy as np
from scipy.sparse import csr_matrix, vstack

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import EdgePatchExperiment
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE, projected_curvature, projected_objective
from ws5_retarget_nonlinear import linear_violation


def measure_edge(edge, motion, gradient, hessian_vector, matrix, upper, oracle):
    """Measure signed derivatives and feasible extrema of one linearized length."""
    length = float(np.linalg.norm(edge))
    if length == 0.:
        return dict(trim_length=length, status="zero_length")
    length_gradient = (edge / length) @ motion
    length_gradient_norm = float(np.linalg.norm(length_gradient))
    energy_gradient_norm = float(np.linalg.norm(gradient))
    differential_support = np.any(motion != 0., axis=0)
    energy_along_shortening = (-float(gradient @ length_gradient) / length_gradient_norm
                               if length_gradient_norm else None)
    length_along_descent = (-float(length_gradient @ gradient) / energy_gradient_norm
                            if energy_gradient_norm else None)
    derivatives = dict(
        length_gradient_norm=length_gradient_norm,
        length_along_unit_shortening=-length_gradient_norm if length_gradient_norm else None,
        energy_along_unit_shortening=energy_along_shortening,
        length_along_unit_energy_descent=length_along_descent,
        gradient_cosine=(-energy_along_shortening / energy_gradient_norm
                         if energy_along_shortening is not None and energy_gradient_norm else None),
        energy_per_linearized_unit_shortened=(energy_along_shortening / length_gradient_norm
                                             if energy_along_shortening is not None else None),
        differential_coefficients=int(np.count_nonzero(differential_support)),
        max_abs_energy_gradient_on_differential_support=float(
            np.abs(gradient[differential_support]).max(initial=0.)),
    )

    def witness(coefficients):
        edge_motion = motion @ coefficients
        linear_delta = float(length_gradient @ coefficients)
        actual_length = float(np.linalg.norm(edge + edge_motion))
        residual = linear_violation(coefficients, matrix, upper, BOUND)
        linear_energy = float(gradient @ coefficients)
        quadratic_energy = linear_energy + .5 * float(coefficients @ hessian_vector(coefficients))
        return dict(
            linear_length_delta=linear_delta, linearized_length=length + linear_delta,
            actual_length=actual_length, actual_length_delta=actual_length - length,
            linear_energy_delta=linear_energy, quadratic_energy_delta=quadratic_energy,
            linear_constraint_violation=residual if np.isfinite(residual) else None,
            tangent_feasible=bool(residual <= LINEAR_TOLERANCE),
            nonzero_coefficients=int(np.count_nonzero(coefficients)),
        )

    free, constrained = {}, {}
    for name, sign in (("minimum_length", 1.), ("maximum_length", -1.)):
        free[name] = witness(-sign * BOUND * np.sign(length_gradient))
        if not length_gradient_norm:
            constrained[name] = dict(lp_status="constant", witness=free[name].copy())
            continue
        trial = oracle(sign * length_gradient)
        measured = witness(trial.x) if trial.success and np.isfinite(trial.x).all() else None
        status = "optimal" if measured is not None and measured["tangent_feasible"] else "failed"
        constrained[name] = dict(lp_status=status, solver_status=int(trial.status),
                                 solver_message=str(trial.message), witness=measured)
    minimum = constrained["minimum_length"]
    constrained_shortening = (max(0., -minimum["witness"]["linear_length_delta"])
                              if minimum["lp_status"] in ("optimal", "constant") else None)
    return dict(status="measured", trim_length=length, derivatives=derivatives,
                free_box=free, constrained=constrained, free_box_shortening=BOUND * float(np.abs(length_gradient).sum()),
                constrained_shortening=constrained_shortening)


def diagnose(local, preserved, starts, basis, rows, limits, scorer, report):
    starts = np.asarray(starts, dtype=float)
    matrix = vstack(rows, format="csr") if rows else csr_matrix((0, basis.shape[1]))
    upper = np.concatenate(limits) if rows else np.empty(0)
    zero = np.zeros(basis.shape[1])
    objective = projected_objective(local, preserved, starts, basis)
    energy, gradient = objective(zero)
    if not np.isfinite(energy) or not np.isfinite(gradient).all():
        raise ValueError("Nonfinite trim objective or gradient")
    initial_violation = linear_violation(zero, matrix, upper, BOUND)
    if initial_violation > LINEAR_TOLERANCE:
        raise ValueError("Trim fails the witness linear constraints")
    hessian_vector = projected_curvature(preserved, starts, basis)
    pose_indices = {spec["pose_key"]: i for i, spec in enumerate(scorer.panel)}
    ids = np.arange(starts.size).reshape(starts.shape)
    report["tangent_model"] = dict(
        objective_at_trim=energy, variables=basis.shape[1], constraint_rows=matrix.shape[0],
        coefficient_bound=BOUND, feasibility_tolerance=LINEAR_TOLERANCE,
        scope="Shared coefficients, box and linear witness constraints. Edge lengths use the full local norm. "
              "Contact, exact stretch, decoded export, and acceptance gates are outside this diagnostic.",
        signs="Negative length delta means shortening. Negative energy delta means lower energy.",
        witness_definition="A constrained LP returns one extremal coefficient vector. "
                           "Its actual length and energy predictions depend on that vector.",
        edges=[],
    )

    def oracle(direction):
        return restoration.solve_step(direction, [matrix], [upper],
                                      primal_feasibility_tolerance=LINEAR_TOLERANCE)

    for ranked in report["ranked_edges"]:
        index = pose_indices[ranked["peak_pose"]]
        a, b = ranked["edge"]
        edge = starts[index, b] - starts[index, a]
        motion = (basis[ids[index, b]] - basis[ids[index, a]]).toarray()
        result = measure_edge(edge, motion, gradient, hessian_vector, matrix, upper, oracle)
        face_counts = {}
        for label, triangles in (("mesh", scorer.tris), ("local_energy", local.tris),
                                 ("clean_energy", preserved[index].tris)):
            touches_a = (triangles == a).any(axis=1)
            touches_b = (triangles == b).any(axis=1)
            face_counts[label] = dict(touching_either_endpoint=int(np.count_nonzero(touches_a | touches_b)),
                                      touching_both_endpoints=int(np.count_nonzero(touches_a & touches_b)))
        report["tangent_model"]["edges"].append(dict(**ranked, **result, incident_triangles=face_counts))


if __name__ == "__main__":
    raise SystemExit(restoration.main(patch_experiment=EdgePatchExperiment(tip=None), diagnostic=diagnose,
                                      label="Gorget edge tangent diagnostic", description=__doc__))
