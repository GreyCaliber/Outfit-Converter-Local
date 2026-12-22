"""Screen the original nonlinear Gorget direction with a multi-pose area-retention guard."""
from dataclasses import asdict
from functools import partial

import numpy as np
from scipy.optimize import OptimizeResult
from scipy.sparse import vstack

import ws5_gorget_restoration as restoration
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE, projected_curvature, projected_objective, stretch_violation
from ws5_retarget_area_guard import AreaGuard, MIN_REST_AREA, MIN_RETENTION, box_prune
from ws5_retarget_crease_guard import CreaseGuard
from ws5_retarget_nonlinear import frank_wolfe_step, linear_violation


def area_diagnostics(check, keys):
    def pairs(rows):
        return [{"pose": keys[pose], "face": face} for pose, face in rows]

    return dict(min_retention=check.min_retention, regular_min_retention=check.regular_min_retention,
                small_min_retention=check.small_min_retention, passed=check.violation == 0.,
                invalid_geometry=not np.isfinite(check.violation), failed=pairs(check.failed_rows),
                nonpositive_orientation=pairs(check.nonpositive_orientation_rows))


def separated_oracle(rows, limits, area_rows, area_upper, face_ids, log):
    """Solve a relaxation, adding the worst missing pose of each face until feasible."""
    selected = np.zeros(len(area_upper), dtype=bool)
    def oracle(gradient):
        passes = 0
        while True:
            passes += 1
            result = restoration.solve_step(gradient, [*rows, area_rows[selected]],
                                            [*limits, area_upper[selected]],
                                            primal_feasibility_tolerance=LINEAR_TOLERANCE)
            if not result.success:
                return result
            residual = area_rows @ result.x - area_upper
            if not np.isfinite(residual).all() or np.any(residual[selected] > LINEAR_TOLERANCE):
                return OptimizeResult(success=False, message="Invalid area residual in restricted LP")
            missing = np.flatnonzero(residual > LINEAR_TOLERANCE)
            if not len(missing):
                log.append(dict(passes=passes, rows=int(selected.sum())))
                # Only warm-start the next relaxation with tight cuts.
                selected[:] &= residual >= -1e-7
                return result
            order = missing[np.argsort(-residual[missing], kind="stable")]
            selected[order[np.unique(face_ids[order], return_index=True)[1]]] = True
    return oracle


def solve(report, local, preserved, reference, starts, basis, rows, limits, scorer, *, crease=False):
    del reference
    starts = np.asarray(starts, dtype=float)
    patch = np.zeros(len(scorer.rest), dtype=bool)
    patch[report["patch"]] = True
    incident = patch[scorer.tris].any(axis=1)
    guard = AreaGuard(scorer.rest, starts, scorer.tris, incident)
    keys = [item["pose_key"] for item in scorer.panel]
    area_rows, area_upper = guard.linear_rows(basis)
    area_ids = np.tile(guard.face_ids, len(starts))
    extra_guard = CreaseGuard(scorer.probe.Metrics, scorer.rest, starts, scorer.tris, incident) if crease else None
    all_rows, all_upper, all_ids = area_rows, area_upper, area_ids
    if extra_guard is not None:
        crease_rows, crease_upper, crease_ids = extra_guard.linear_rows(basis)
        all_rows = vstack([area_rows, crease_rows], format="csr")
        all_upper = np.concatenate([area_upper, crease_upper])
        all_ids = np.concatenate([area_ids, crease_ids + len(scorer.tris)])
        report["crease_guard"] = dict(hinges=len(extra_guard.pairs), linear_rows=len(crease_upper))
    active_rows, active_upper, active_ids = box_prune(all_rows, all_upper, BOUND)
    report["area_guard"] = dict(retention_floor=MIN_RETENTION, rest_area_floor=MIN_REST_AREA,
                                regular_faces=int(guard.regular.sum()), small_faces=int((~guard.regular).sum()),
                                total_linear_rows=area_rows.shape[0],
                                retained_linear_rows=int(np.sum(active_ids < area_rows.shape[0])),
                                original_witness_rows=sum(map(len, limits)))
    matrix = vstack([*rows, active_rows], format="csr")
    upper = np.concatenate([*limits, active_upper])
    posed_basis = basis[:starts.size]
    objective = projected_objective(local, preserved, starts, basis)
    hessian_vector = projected_curvature(preserved, starts, basis)
    exact_records = []

    log = report["area_guard"]["oracle"] = []
    oracle = separated_oracle(rows, limits, active_rows, active_upper, all_ids[active_ids], log)

    def exact(coefficients):
        poses = starts + (posed_basis @ coefficients).reshape(starts.shape)
        area = guard.check(poses)
        stretch = stretch_violation(scorer, starts, posed_basis, coefficients)
        all_linear = linear_violation(coefficients, area_rows, area_upper, BOUND)
        if np.any(coefficients):
            record = area_diagnostics(area, keys)
            exact_records.append(dict(area=record, exact_stretch_violation=stretch if np.isfinite(stretch) else None,
                                      all_area_rows_violation=all_linear if np.isfinite(all_linear) else None))
        if extra_guard is not None:
            crease_check = extra_guard.check(poses, keys)
            if np.any(coefficients):
                exact_records[-1]["crease"] = crease_check
            if crease_check["invalid_pose"] is not None or crease_check["violations"]:
                return 1.
        return float(np.maximum(np.maximum(area.violation, stretch),
                                max(0., all_linear - LINEAR_TOLERANCE)))

    result = frank_wolfe_step(objective, hessian_vector, matrix, upper, BOUND, exact, oracle,
                              tolerance=LINEAR_TOLERANCE)
    trials = [dict(**asdict(trial), **record) for trial, record in zip(result.trials, exact_records, strict=True)]
    diagnostics = dict(status=result.status, message=result.message, objective_before=result.objective_before,
                       trials=trials, area_rows=report["area_guard"]["retained_linear_rows"],
                       total_linear_rows=int(matrix.shape[0]))

    def assess_decoded(poses, base_after, solver_report):
        del base_after
        check = guard.check(poses)
        solver_report["decoded_area"] = area_diagnostics(check, keys)
        issues = ["Decoded area or orientation guard failed"] if check.violation > 0. else []
        if extra_guard is not None:
            crease_check = extra_guard.check(poses, keys)
            solver_report["decoded_crease"] = crease_check
            if crease_check["invalid_pose"] is not None or crease_check["violations"]:
                issues.append("Decoded crease guard failed")
        return issues

    return (result.coefficients if result.status == "accepted" else None), diagnostics, assess_decoded


if __name__ == "__main__":
    import sys
    crease = "--crease" in sys.argv
    if crease:
        sys.argv.remove("--crease")
    raise SystemExit(restoration.main(objective_solver=partial(solve, crease=crease),
                                     label="Gorget area-guarded screen",
                                     description=__doc__ + " Optional --crease adds the sharp-dihedral guard."))
