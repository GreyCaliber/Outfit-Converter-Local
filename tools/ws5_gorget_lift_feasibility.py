"""Measure local shared-slider lift limits from verified trim, without exporting OSDs."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import linprog

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import EdgePatchExperiment
from ws5_gorget_edge_direction import PATCH_SHA, RANKS_SHA, id_digest, tip_group_mask
from ws5_gorget_edge_small import include_small_faces
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE, projected_objective, stretch_violation
from ws5_gorget_direction import assert_float_parity, float_ids
from ws5_retarget_edge_energy import RelativeEdgePenalty


FOCUS = ("WinterOnBustierExact@1", "PlusOnBaphometExact@1", "BustierXL@1")
FLOAT_FOCUS = ("BustierXL@0.35", "BustierXL@0.95", "BustierXL@0.975")
TIP = 532
TRUST = .03  # Per pose, componentwise (u), in addition to the existing coefficient box.
FD_STEP = 1e-4
ENERGY_STEP = 1e-6
POSITIVE_LIFT = 1e-8
STAGES = ("box_trust", "witnesses", "base_nonincrease", "all_constraints")


def restricted_columns(basis, starts, names, group):
    vertex_count = starts.shape[1]
    slider_basis = basis[starts.size:].tocsc()
    ids = np.arange(slider_basis.shape[0]).reshape(len(names), vertex_count, 3)
    records = []
    for i, name in enumerate(names):
        for axis in (1, 2):
            for column in slider_basis.getrow(ids[i, TIP, axis]).indices:
                active = slider_basis.getcol(column)
                if not (np.array_equal(active.indices, ids[i, group, axis]) and np.all(active.data == 1.)):
                    raise ValueError("Selected shared column does not exactly match the intended group")
                records.append(dict(column=int(column), slider=name, axis=axis, vertices=group.tolist()))
    if not records:
        raise ValueError("No supported Y/Z columns on the tip group")
    return records


def witness_rows(rows, limits, columns, keys):
    blocks = ("forward_clearance", "reverse_clearance", "stretch")
    output = []
    for index, (matrix, upper) in enumerate(zip(rows, limits, strict=True)):
        pose, block = keys[index // len(blocks)], blocks[index % len(blocks)]
        restricted = matrix[:, columns].toarray()
        for row, vector in enumerate(restricted):
            if np.any(vector):
                output.append((vector, float(upper[row]), dict(kind=block, pose=pose, block_row=row)))
    return output


def float_rows(scorer, starts, posed_basis, group, keys):
    metrics, config, oracle = scorer.probe.Metrics, scorer.scoring, scorer.oracle
    eps = float(config.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
    contact = float(config.get("contact_r", metrics.DEFAULT_CONTACT_R))
    margin = float(config.get("float_margin", metrics.DEFAULT_FLOAT_MARGIN))
    positions = np.flatnonzero(oracle["vert_ok"][group] & (oracle["rest_dist"][group] <= contact))
    eligible = group[positions]
    records, rows = [], []
    for i, (pose, surface) in enumerate(zip(starts, scorer.surfaces, strict=True)):
        points = pose[positions]

        def query(values):
            return metrics.query_signed_distance(values, surface, eps=eps)

        start = query(points)
        gradients = []
        for step in (FD_STEP, FD_STEP / 2.):
            axes = []
            for axis in (1, 2):
                displacement = np.eye(3)[axis] * step
                high, low = query(points + displacement), query(points - displacement)
                axes.append((high["signed_dist"] - low["signed_dist"]) / (2. * step))
            gradients.append(np.stack(axes, axis=1))
        for j, vertex in enumerate(eligible):
            extra = float(start["signed_dist"][j] - oracle["rest_signed"][vertex])
            exempt = extra > margin
            grad = gradients[-1][j]
            if not np.isfinite(grad).all() or not np.isfinite(extra):
                raise ValueError("Nonfinite float linearization")
            record = dict(kind="float", pose=keys[i], vertex=int(vertex), baseline_extra_clearance=extra,
                          exempt_already_floating=exempt, yz_gradient=grad.tolist(),
                          finite_difference_step_delta=float(np.max(np.abs(grad - gradients[0][j]))),
                          body_triangle=int(start["nearest_tri"][j]))
            records.append(record)
            if not exempt:
                vector = grad @ posed_basis[i, positions[j], 1:]
                if np.any(vector):
                    rows.append((vector, max(0., margin - extra), record))
    return rows, records


def verify_gradient(objective, zero, gradient):
    numerical = []
    for axis in np.eye(len(zero)):
        a = objective(ENERGY_STEP * axis)[0]
        b = objective(-ENERGY_STEP * axis)[0]
        numerical.append((a - b) / (2. * ENERGY_STEP))
    numerical = np.asarray(numerical)
    error = float(np.max(np.abs(numerical - gradient)))
    relative = error / max(1., float(np.max(np.abs(gradient))))
    if not np.isfinite(relative) or relative > 1e-5:
        raise ValueError(f"Projected objective gradient failed finite differences ({relative:g})")
    return dict(max_absolute_error=error, normalized_max_error=relative,
                analytic=gradient.tolist(), finite_difference=numerical.tolist())


def optimize(lift, focus, rows, base_gradient, combined_gradient, *, floor=None):
    """Maximize minimum focus lift or the balanced descent margin at a fixed lift floor."""
    n = lift.shape[1]
    constraints = [(np.r_[vector, 0.], upper, label) for vector, upper, label in rows]
    if floor is None:
        constraints.extend((np.r_[-lift[i], 1.], 0., dict(kind="focus_lift", index=int(i))) for i in focus)
    else:
        constraints.extend((np.r_[-lift[i], 0.], -floor, dict(kind="focus_lift_floor", index=int(i))) for i in focus)
        for label, g in (("base_descent_margin", base_gradient), ("combined_descent_margin", combined_gradient)):
            scaled = g / max(float(np.linalg.norm(g, ord=1)), 1.)
            constraints.append((np.r_[scaled, 1.], 0., dict(kind=label)))
    matrix, upper, labels = zip(*constraints, strict=True)
    matrix, upper = np.array(matrix), np.array(upper)
    result = linprog(np.r_[np.zeros(n), -1.], A_ub=matrix, b_ub=upper,
                     bounds=[(-BOUND, BOUND)] * n + [(0., None)], method="highs",
                     options=dict(primal_feasibility_tolerance=LINEAR_TOLERANCE, time_limit=30.))
    if not result.success:
        return None, dict(status="failed", solver_status=int(result.status), message=str(result.message))
    coeff = result.x[:n]
    slack = upper - matrix @ result.x
    violation = float(max(0., -slack.min(), np.abs(coeff).max() - BOUND, -result.x[-1]))
    if not np.isfinite(result.x).all() or violation > LINEAR_TOLERANCE:
        return None, dict(status="failed", message="LP result exceeded feasibility tolerance",
                          linear_violation=violation if np.isfinite(violation) else None)
    y = lift @ coeff
    base_delta, combined_delta = float(base_gradient @ coeff), float(combined_gradient @ coeff)
    status = "optimal" if min(y[focus]) > POSITIVE_LIFT else "no_positive_lift"
    if floor is not None and (status != "optimal" or result.x[-1] <= LINEAR_TOLERANCE
                              or max(base_delta, combined_delta) >= -LINEAR_TOLERANCE):
        status = "no_strict_descent"
    binding = [dict(**label, slack=float(s), marginal=float(dual))
               for label, s, dual in zip(labels, slack, result.ineqlin.marginals, strict=True) if s <= 1e-8]
    at_box = np.flatnonzero(np.abs(coeff) >= BOUND - 1e-8).tolist()
    return coeff, dict(status=status, minimum_focus_lift=float(min(y[focus])), min_panel_lift=float(y.min()),
                       max_panel_lift=float(y.max()), base_directional_derivative=base_delta,
                       combined_directional_derivative=combined_delta, binding=binding,
                       coefficient_box_indices=at_box, linear_violation=violation,
                       balanced_descent_margin=float(result.x[-1]) if floor is not None else None)


class LiftPatch(EdgePatchExperiment):
    def select(self, report, scorer, h9b_poses, trim_poses, groups):
        self.reference = h9b_poses
        self.group = np.flatnonzero(tip_group_mask(groups, len(scorer.rest), TIP))
        return super().select(report, scorer, h9b_poses, trim_poses, groups)


def diagnose(local, preserved, starts, basis, rows, limits, scorer, report, *, reference, group, names):
    starts = np.asarray(starts, dtype=float)
    keys = [spec["pose_key"] for spec in scorer.panel]
    focus = [keys.index(key) for key in FOCUS]
    ranks = [row["edge_id"] for row in report["ranked_edges"]]
    if (id_digest(ranks) != RANKS_SHA or id_digest(report["patch"]) != PATCH_SHA
            or basis.shape[1] != 5925 or len(local.tris) != 322 or sum(map(len, limits)) != 1036 or len(names) != 42):
        raise ValueError("Shared patch, local faces, or witness panel differs from guarded edge experiment")
    records = restricted_columns(basis, starts, names, group)
    columns = [row["column"] for row in records]
    narrow = basis[:, columns].tocsr()
    # Only the endpoint group can move, but evaluate energy in the full earlier patch.
    posed = narrow[:starts.size]
    support = np.diff(posed.indptr).reshape(starts.shape)
    if support[:, :, 0].any() or support[:, np.setdiff1d(np.arange(starts.shape[1]), group)].any():
        raise ValueError("Restricted basis contains frozen-X or out-of-group posed support")
    group_ids = np.arange(starts.size).reshape(starts.shape)[:, group]
    group_basis = posed[group_ids.ravel()].toarray().reshape(len(keys), len(group), 3, -1)
    tip_index = group.tolist().index(TIP)
    y, lift = group_basis[:, tip_index, 1:3].transpose(1, 0, 2)
    base = projected_objective(local, preserved, starts, narrow)
    penalty = RelativeEdgePenalty(scorer.rest, reference, starts, narrow, tuple(e[ranks] for e in scorer.edges))

    def combined(coeff):
        energy, gradient = base(coeff)
        extra, derivative = penalty.projected(coeff)
        return energy + extra, gradient + derivative

    zero = np.zeros(len(records))
    base_start, base_gradient = base(zero)
    combined_start, combined_gradient = combined(zero)
    witnesses = witness_rows(rows, limits, columns, keys)
    floats, float_details = float_rows(scorer, starts[:, group], group_basis, group, keys)
    trust = []
    for i, key in enumerate(keys):
        for vector, limit, label in ((-lift[i], 0., "no_lowering"), (lift[i], TRUST, "z_trust"),
                                     (-y[i], TRUST, "negative_y_trust"), (y[i], TRUST, "positive_y_trust")):
            trust.append((vector, limit, dict(kind=label, pose=key)))
    energy_rows = [(base_gradient, 0., dict(kind="base_energy")),
                   (combined_gradient, 0., dict(kind="combined_energy"))]
    gradient_checks = dict(base=verify_gradient(base, zero, base_gradient),
                           combined=verify_gradient(combined, zero, combined_gradient))
    origin_float = float_ids(scorer, starts)
    assert_float_parity(origin_float, {key: dict(judge=row) for key, row in report["control_scores"].items()})
    output = report["lift_feasibility"] = dict(
        scope="Tangent LP with all-panel no-lowering and Y/Z trust. Recheck serialized directions before any use.",
        trust_u_per_axis=TRUST, coefficient_bound=BOUND, focus=list(FOCUS), records=records,
        gradient_checks=gradient_checks, float_rows=float_details, restricted_witness_count=len(witnesses),
        start_energy=dict(base=base_start, combined=combined_start), stages={}, directions={})

    def record(direction, result, active, export=False):
        if direction is None or result["status"] != "optimal":
            return result
        full = zero.copy()
        full[active] = direction
        result["focus_lift"] = {keys[i]: float(lift[i] @ full) for i in focus}
        if export:
            result["coefficients"] = [dict(**row, value=float(value)) for row, value in zip(records, full, strict=True)
                                      if value != 0.]
            result["actual_base_energy_delta"] = base(full)[0] - base_start
            result["actual_combined_energy_delta"] = combined(full)[0] - combined_start
            result["exact_stretch_violation"] = stretch_violation(scorer, starts, posed, full)
            trial_poses = starts + (posed @ full).reshape(starts.shape)
            trial_float = float_ids(scorer, trial_poses)
            result["actual_added_float_ids"] = {key: sorted(set(trial_float[key]) - set(origin_float[key]))
                                                for key in keys if set(trial_float[key]) - set(origin_float[key])}
            result["diagnostic_pose_motion"] = {
                key: dict(y=float(y[i] @ full), z=float(lift[i] @ full),
                          trim_group_float_ids=sorted(set(origin_float[key]).intersection(group.tolist())),
                          trial_group_float_ids=sorted(set(trial_float[key]).intersection(group.tolist())))
                for i, key in enumerate(keys) if key in (*FOCUS, *FLOAT_FOCUS)}
        return result

    for axes in ("z", "yz"):
        active = [i for i, row in enumerate(records) if axes == "yz" or row["axis"] == 2]
        for use_float in (False, True):
            arm = f"{axes}_{'float' if use_float else 'no_float'}"
            output["stages"][arm] = {}
            for stage, extra in zip(STAGES, ([], witnesses, [*witnesses, energy_rows[0]],
                                           [*witnesses, *energy_rows]), strict=True):
                constraints = [*trust, *extra, *(floats if use_float else [])]
                sliced = [(vector[active], upper, label) for vector, upper, label in constraints]
                coeff, result = optimize(lift[:, active], focus, sliced, base_gradient[active], combined_gradient[active])
                selected = arm == "yz_float" and stage == "all_constraints"
                output["stages"][arm][stage] = record(coeff, result, active, export=selected)
                if selected:
                    output["directions"]["yz_float_all_constraints"] = result
                    if result["status"] == "optimal":
                        coeff, guarded = optimize(lift[:, active], focus, sliced, base_gradient[active],
                                                  combined_gradient[active], floor=.5 * result["minimum_focus_lift"])
                        output["directions"]["yz_float_strict_descent"] = record(coeff, guarded, active, export=True)
                    else:
                        output["directions"]["yz_float_strict_descent"] = dict(status=result["status"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("control", type=Path)
    parser.add_argument("--verify-zaps", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    probe = restoration.ws5_cached.load_probe()
    patch = LiftPatch(tip=None)
    report = dict(status="blocked", reasons=[])
    started = perf_counter()

    def run_diagnostic(*params):
        names = sorted(probe.MorphEngine.read_osd(str(args.control))[1])
        diagnose(*params, reference=patch.reference, group=patch.group, names=names)

    try:
        restoration.screen(args.capture, args.control, args.output, probe, args.verify_zaps, report,
                           patch_experiment=patch, local_face_selector=include_small_faces, diagnostic=run_diagnostic)
    except (ValueError, OSError, RuntimeError, KeyError, np.linalg.LinAlgError) as exc:
        report["reasons"].append(str(exc))
    report.update(seconds=perf_counter() - started, peak_rss_bytes=probe.peak_working_set_bytes())
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(f"Gorget lift feasibility {report['status']}. See {path}")
    return int(report["status"] != "measured")


if __name__ == "__main__":
    raise SystemExit(main())
