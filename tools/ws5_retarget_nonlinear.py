"""One bounded quadratic proposal and exact acceptance for shared coefficients."""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import LinearConstraint, minimize

from ws5_retarget_energy import DegenerateGeometry


@dataclass(frozen=True)
class Trial:
    scale: float
    predicted_reduction: float | None
    actual_reduction: float | None
    linear_violation: float | None
    exact_violation: float | None
    reason: str


@dataclass(frozen=True)
class StepResult:
    coefficients: np.ndarray
    status: str
    trials: tuple[Trial, ...]
    message: str | None = None
    objective_before: float | None = None


def linear_violation(coefficients, matrix, limits, bound):
    residuals = matrix @ coefficients - limits
    if (not np.isfinite(residuals).all() or not np.isfinite(coefficients).all()
            or not np.isfinite(bound)):
        return np.inf
    return float(max(0., np.max(residuals, initial=0.),
                     np.max(np.abs(coefficients), initial=0.) - bound))


def curvature_step(objective, curvature, matrix, limits, bound, exact_violation,
                   *, attempts=8, tolerance=1e-9, minimum_ratio=.1):
    """Minimize the model around zero and accept a true decrease with feasible residuals.

    The caller supplies a positive semidefinite displacement/geometry curvature,
    linear inequalities containing zero, and the exact constraint violation
    measured at an increment from the current feasible state.
    """
    zero = np.zeros(curvature.shape[0])
    try:
        energy, gradient = objective(zero)
    except DegenerateGeometry:
        return StepResult(zero, "invalid_start", ())
    exact_start = exact_violation(zero)
    if (not np.isfinite(energy) or not np.isfinite(gradient).all() or not np.isfinite(curvature).all()
            or not np.isfinite(exact_start) or exact_start > tolerance
            or linear_violation(zero, matrix, limits, bound) > tolerance):
        return StepResult(zero, "invalid_start", ())

    def model(step):
        change = curvature @ step
        return float((gradient + .5 * change) @ step), gradient + change

    constraints = [LinearConstraint(matrix, -np.inf, limits)] if len(limits) else []
    proposal = minimize(model, zero, jac=True, method="SLSQP", constraints=constraints,
                        bounds=[(-bound, bound)] * len(zero),
                        options=dict(ftol=1e-13, maxiter=100))
    if not proposal.success or not np.isfinite(proposal.x).all():
        return StepResult(zero, "model_failed", ())
    model_change = model(proposal.x)[0]
    if not np.isfinite(model_change) or model_change >= 0.:
        return StepResult(zero, "no_model_decrease", ())

    return backtrack_proposal(
        objective, energy, proposal.x, lambda step: -model(step)[0],
        matrix, limits, bound, exact_violation, attempts=attempts,
        tolerance=tolerance, minimum_ratio=minimum_ratio)


def backtrack_proposal(objective, energy, proposal, reduction, matrix, limits, bound, exact_violation,
                       *, attempts=8, tolerance=1e-9, exact_tolerance=None, minimum_ratio=.1):
    """Check scaled proposals against the exact energy and hard constraints."""
    exact_tolerance = tolerance if exact_tolerance is None else exact_tolerance
    trials = []
    for i in range(attempts):
        scale = .5**i
        step = scale * proposal
        predicted = reduction(step)
        linear = linear_violation(step, matrix, limits, bound)
        exact = exact_violation(step)
        try:
            value, _ = objective(step)
        except DegenerateGeometry:
            value = np.nan
        actual = energy - value
        actual = actual if np.isfinite(actual) else None
        predicted = predicted if np.isfinite(predicted) else None
        linear = linear if np.isfinite(linear) else None
        exact = exact if np.isfinite(exact) else None
        if linear is None or exact is None or linear > tolerance or exact > exact_tolerance:
            reason = "constraint"
        elif actual is None or predicted is None:
            reason = "invalid_energy"
        elif actual <= 0. or predicted <= 0. or actual < minimum_ratio * predicted:
            reason = "energy"
        else:
            reason = "accepted"
        trials.append(Trial(scale, predicted, actual, linear, exact, reason))
        if reason == "accepted":
            return StepResult(step, reason, tuple(trials), objective_before=energy)
    return StepResult(np.zeros_like(proposal), "no_accepted_trial", tuple(trials),
                      "All backtracking trials failed acceptance", energy)


def frank_wolfe_step(objective, hessian_vector, matrix, limits, bound, exact_violation, linear_oracle,
                     *, iterations=16, attempts=8, tolerance=1e-9, exact_tolerance=0.):
    """Use feasible LP vertices and exact line minimization on the quadratic model."""
    zero = np.zeros(matrix.shape[1])
    try:
        energy, gradient = objective(zero)
    except DegenerateGeometry:
        return StepResult(zero, "invalid_start", (), "Degenerate starting geometry")
    exact_start = exact_violation(zero)
    if (not np.isfinite(energy) or not np.isfinite(gradient).all()
            or not np.isfinite(exact_start) or exact_start > exact_tolerance
            or linear_violation(zero, matrix, limits, bound) > tolerance):
        return StepResult(zero, "invalid_start", (), "Invalid initial energy or constraint residual")

    step, curvature = zero.copy(), zero.copy()
    for _ in range(iterations):
        model_gradient = gradient + curvature
        if not np.isfinite(model_gradient).all():
            return StepResult(zero, "model_failed", (), "Nonfinite model gradient", energy)
        vertex = linear_oracle(model_gradient)
        if not vertex.success:
            return StepResult(zero, "model_failed", (), f"LP oracle failed: {vertex.message}", energy)
        violation = linear_violation(vertex.x, matrix, limits, bound)
        if violation > tolerance:
            return StepResult(zero, "model_failed", (), f"Infeasible LP vertex (violation {violation:g})", energy)
        direction = vertex.x - step
        descent = -float(model_gradient @ direction)
        if not np.isfinite(descent):
            return StepResult(zero, "model_failed", (), "Nonfinite model directional derivative", energy)
        if descent <= 0.:
            break
        change = hessian_vector(direction)
        directional_curvature = float(direction @ change)
        if not np.isfinite(directional_curvature) or directional_curvature < 0.:
            return StepResult(zero, "model_failed", (), "Invalid model directional curvature", energy)
        scale = descent / directional_curvature if descent < directional_curvature else 1.
        step += scale * direction
        curvature += scale * change

    linear_reduction = -float(gradient @ step)
    quadratic_cost = .5 * float(step @ curvature)
    if not np.isfinite(linear_reduction - quadratic_cost) or linear_reduction <= quadratic_cost:
        return StepResult(zero, "no_model_decrease", (), "No finite quadratic model decrease", energy)

    # Backtracking evaluates scaled copies of this step using the same model.
    # Compute the scale from the largest coordinate so zero coordinates do not matter.
    index = int(np.argmax(np.abs(step)))

    def reduction(candidate):
        scale = candidate[index] / step[index]
        return float(scale * (linear_reduction - scale * quadratic_cost))

    return backtrack_proposal(objective, energy, step, reduction, matrix, limits, bound,
                              exact_violation, attempts=attempts, tolerance=tolerance,
                              exact_tolerance=exact_tolerance)
