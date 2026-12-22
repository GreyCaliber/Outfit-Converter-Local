"""Test exact edge-penalty curvature and a base-energy gate on the synthetic hinge."""
import argparse
import json
from pathlib import Path

import numpy as np

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import edge_lengths
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE
from ws5_retarget_edge_energy_synthetic import EDGE_WEIGHT, EdgeHinge
from ws5_retarget_nonlinear import frank_wolfe_step


def edge_hessian_vector(fixture, coefficients):
    """Build the exact Hessian product away from the activation boundary."""
    vectors = fixture.start_vectors + (fixture.edge_basis @ coefficients).reshape(fixture.start_vectors.shape)
    lengths = np.linalg.norm(vectors, axis=-1)
    active = lengths > fixture.target_lengths
    unit = np.divide(vectors, lengths[..., None], out=np.zeros_like(vectors), where=active[..., None])
    ratio = np.divide(fixture.target_lengths, lengths, out=np.ones_like(lengths), where=active)
    factor = EDGE_WEIGHT * active / fixture.rest_floor**2

    def apply(direction):
        displacement = (fixture.edge_basis @ direction).reshape(vectors.shape)
        parallel = np.sum(unit * displacement, axis=-1, keepdims=True) * unit
        response = factor[..., None] * (parallel + (1. - ratio[..., None]) * (displacement - parallel))
        return fixture.edge_basis.T @ response.ravel()

    return apply


def record_area(row, fixture, result):
    # The two unpenalized adjacent edges bound the third vertex of the tip triangle.
    motion, _ = fixture.split_motion(result.coefficients)
    before = fixture.starts
    after = before + motion
    a, b = fixture.u[fixture.selected[0]], fixture.v[fixture.selected[0]]
    adjacent_vertices = np.r_[fixture.u[fixture.adjacent], fixture.v[fixture.adjacent]]
    c, = sorted(set(adjacent_vertices) - {a, b})

    def area(poses):
        return .5 * np.linalg.norm(np.cross(poses[:, b] - poses[:, a], poses[:, c] - poses[:, a]), axis=-1)

    for posed, old, new in zip(fixture.panel, area(before), area(after), strict=True):
        row["poses"][posed["pose_key"]].update(tip_triangle_area_before=float(old),
                                             tip_triangle_area_after=float(new),
                                             tip_triangle_area_retention=float(new / old))


def solve_curvature(fixture, *, guard_base=False, force_reject=False):
    penalty_hessian = edge_hessian_vector(fixture, fixture.zero)
    base_origin = fixture.base_objective(fixture.zero)[0]
    diagnostics = []

    def hessian_vector(direction):
        return fixture.hessian_vector(direction) + penalty_hessian(direction)

    def oracle(gradient):
        return restoration.solve_step(gradient, [fixture.matrix], [fixture.limits],
                                      primal_feasibility_tolerance=LINEAR_TOLERANCE)

    def exact(coefficients):
        motion, _ = fixture.split_motion(coefficients)
        lengths = edge_lengths(fixture.starts + motion, fixture.edges)
        peak_edge_residual = float((lengths - fixture.edge_caps).max())
        base_change = fixture.base_objective(coefficients)[0] - base_origin
        moving = bool(np.any(coefficients))
        base_veto = guard_base and moving and base_change >= 0.
        travel = float(np.linalg.norm(motion, axis=-1).max()) if force_reject else 0.
        if moving:
            diagnostics.append(dict(base_energy_change=base_change, base_veto=base_veto,
                                    edge_cap_violation=max(0., peak_edge_residual), forced_travel=travel))
        return max(0., peak_edge_residual, float(base_veto), travel)

    def objective(coefficients):
        return fixture.objective(coefficients, use_penalty=True)

    result = frank_wolfe_step(objective, hessian_vector, fixture.matrix, fixture.limits, BOUND, exact, oracle,
                              tolerance=LINEAR_TOLERANCE)
    row = fixture.metrics(result, use_penalty=True)
    for trial, diagnosis in zip(row["trials"], diagnostics, strict=True):
        trial.update(diagnosis)
    record_area(row, fixture, result)
    return row


def compare(fixture):
    report = dict(edge_weight=EDGE_WEIGHT, ranked_edges=fixture.ranked,
                  base_guard="Each nonzero guarded trial must strictly lower the base objective. "
                             "A veto contributes 1 to its scalar exact-constraint residual.")
    for name, use_penalty in (("base_only", False), ("edge_first_order", True)):
        result = fixture.solve(use_penalty=use_penalty)
        row = fixture.metrics(result, use_penalty=use_penalty)
        record_area(row, fixture, result)
        report[name] = row
    report["edge_curvature"] = solve_curvature(fixture)
    report["edge_curvature_base_guard"] = solve_curvature(fixture, guard_base=True)
    report["forced_rejection"] = dict(edge_curvature=solve_curvature(fixture, force_reject=True),
                                      edge_curvature_base_guard=solve_curvature(
                                          fixture, guard_base=True, force_reject=True))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = compare(EdgeHinge())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for name in ("edge_curvature", "edge_curvature_base_guard"):
        row = report[name]
        print(f"{name}: {row['status']}, actual energy delta {row['actual_energy_change']:.6g}, "
              f"base energy delta {row['base_energy_change']:.6g}")


if __name__ == "__main__":
    main()
