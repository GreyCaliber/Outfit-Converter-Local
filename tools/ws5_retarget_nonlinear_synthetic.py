"""Compare the Experiment B LP and one curvature-aware step on a synthetic hinge."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

from ws5_gorget_restoration import check_fields, evaluate_energy, shared_basis, solve_step
from ws5_retarget_energy import GarmentEnergy, edge_frames
from ws5_retarget_nonlinear import backtrack_proposal, curvature_step, linear_violation


BOUND = .03  # Experiment B's per-coefficient box.
ROTATION = np.array([[1., 0., 0.], [0., 0., 1.], [0., -1., 0.]])


class Hinge:
    def __init__(self, rotation=None, *, edge_slack=.40):
        rotation = np.eye(3) if rotation is None else rotation
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.],
                         [1., 1., .2], [1., 1., .2], [2., 2., 0.]])
        self.tris = np.array([[0, 1, 2], [2, 1, 3]])
        self.names = ("Breasts", "BreastsSmall")
        self.fields = {
            "Breasts": np.array([[.015625, 0., 0.]] * 3
                                 + [[.015625, .0078125, .015625]] * 2 + [[0., 0., 0.]]) @ rotation,
            "BreastsSmall": np.array([[0., 0., 0.]] * 3
                                      + [[0., -.0078125, -.015625]] * 2 + [[0., 0., 0.]]) @ rotation,
            "BVoreL": np.array([[0., .03125, 0.]] * 6) @ rotation,
        }
        self.rest = rest @ rotation + 2.
        self.locked = np.array([True, False, False, False, False, False])
        self.frozen_x = np.array([False, False, True, False, False, False])
        self.groups = [np.array([0, 1]), np.array([3, 4])]
        self.patch = np.array([True, True, True, True, True, False])
        schedule = [
            dict(weights=dict(Breasts=4.14, BreastsSmall=-4.40, BVoreL=.25)),
            dict(weights=dict(Breasts=2.65, BreastsSmall=-2., BVoreL=-.125)),
        ]
        self.weights = [guard["weights"] for guard in schedule]
        self.starts = self.poses(self.fields)
        slider_specs = [dict(weights={name: 1.}) for name in self.names]
        # Experiment B's wrapper closes locks/support across groups before calling movement_map.
        self.basis, self.columns = shared_basis(
            [*schedule, *slider_specs], self.names, self.fields, self.fields,
            self.locked, self.frozen_x, self.groups, self.patch)
        self.local = GarmentEnergy(self.rest, self.tris)
        self.clean = [GarmentEnergy(pose, self.tris[:1], stiffness=12.) for pose in self.starts]
        posed_rows = self.basis[:self.starts.size].toarray().reshape(*self.starts.shape, -1)
        guide = np.array([0., 1., 0.]) @ rotation
        self.matrix = np.stack([-guide @ posed_rows[0, 3], guide @ posed_rows[1, 3]])
        self.limits = np.array([.09, .08])
        self.u, self.v = np.array([[0, 1], [0, 2], [1, 2], [1, 3], [2, 3]]).T
        self.edge_caps = self.edge_lengths(self.starts) + edge_slack

    def poses(self, fields):
        return np.array([self.rest + sum(weights.get(key, 0.) * field
                                        for key, field in fields.items())
                         for weights in self.weights])

    def split_motion(self, coefficients):
        motion = (self.basis @ coefficients).reshape(-1, *self.rest.shape)
        return np.split(motion, [len(self.starts)])

    def objective(self, coefficients):
        posed, individual = self.split_motion(coefficients)
        value, derivative = evaluate_energy(
            self.local, self.clean, self.starts + posed, individual, coefficients)
        # evaluate_energy returns coordinate derivatives only. The box coefficient
        # penalty has its own derivative outside the movement map.
        return value, self.basis.T @ derivative.ravel() + coefficients

    def curvature(self):
        size = len(self.columns)
        slider_basis = self.basis[self.starts.size:]
        hessian = np.eye(size) + 2. * (slider_basis.T @ slider_basis).toarray()
        posed_basis = self.basis[:self.starts.size].toarray().T.reshape(size, *self.starts.shape)
        for pose, model, directions in zip(self.starts, self.clean, posed_basis.swapaxes(0, 1)):
            # The clean reference has orthonormal columns Q and zero residual.
            # The ARAP residual derivative is Q sym(Q.T dF). Its Gram matrix
            # gives the exact Hessian there. A single clean face has no hinge.
            a, b = edge_frames(pose, model.tris)
            q = np.stack((a, b), axis=-1) @ model.inverse
            i, j, k = model.tris.T
            da = directions[:, j] - directions[:, i]
            db = directions[:, k] - directions[:, i]
            df = np.stack((da, db), axis=-1) @ model.inverse
            projected = q.transpose(0, 2, 1) @ df
            symmetric = .5 * (projected + projected.swapaxes(-1, -2))
            weighted = symmetric * np.sqrt(model.area[None, :, None, None])
            jacobian = weighted.reshape(size, -1)
            hessian += jacobian @ jacobian.T
        return hessian

    def edge_lengths(self, posed):
        return np.linalg.norm(posed[:, self.u] - posed[:, self.v], axis=-1)

    def peak_clean_strain(self, posed):
        strain = []
        for model, vertices in zip(self.clean, posed):
            a, b = edge_frames(vertices, model.tris)
            stretch = np.linalg.svd(np.stack((a, b), axis=-1) @ model.inverse, compute_uv=False)
            strain.append(np.max(np.abs(stretch - 1.)))
        return float(max(strain))

    def exact_violation(self, coefficients):
        posed, _ = self.split_motion(coefficients)
        return float(np.maximum(0., (self.edge_lengths(self.starts + posed) - self.edge_caps).max()))

    def protections(self, coefficients):
        posed, individual = self.split_motion(coefficients)
        corrected = dict(self.fields)
        for name, delta in zip(self.names, individual):
            corrected[name] = self.fields[name] + delta
        locked = self.locked.copy()
        for group in self.groups:
            locked[group] = locked[group].any()
        issues, drift, fixed = check_fields(
            self.fields, self.fields, corrected, self.names,
            locked, self.frozen_x, self.groups, self.patch)
        return dict(issues=issues, drift=drift, fixed_fields_exact=fixed,
                    peak_pose_reconstruction_error=float(
                        np.max(np.abs(self.poses(corrected) - (self.starts + posed)))))

    def metrics(self, coefficients, predicted):
        posed, _ = self.split_motion(coefficients)
        energy, _ = self.objective(coefficients)
        starting_energy, _ = self.objective(np.zeros_like(coefficients))
        return dict(coefficients=coefficients.tolist(), energy=energy,
                    predicted_reduction=predicted, actual_reduction=starting_energy - energy,
                    peak_posed_motion=float(np.linalg.norm(posed, axis=-1).max()),
                    peak_clean_strain=self.peak_clean_strain(self.starts + posed),
                    linear_residuals=(self.matrix @ coefficients - self.limits).tolist(),
                    max_abs_coefficient=float(np.abs(coefficients).max()),
                    linear_violation=linear_violation(coefficients, self.matrix, self.limits, BOUND),
                    max_edge_residual=float((self.edge_lengths(self.starts + posed) - self.edge_caps).max()),
                    protections=self.protections(coefficients))


def run(hinge, *, force_reject=False):
    zero = np.zeros(len(hinge.columns))
    energy, gradient = hinge.objective(zero)
    linear = solve_step(gradient, [csr_matrix(hinge.matrix)], [hinge.limits])
    if not linear.success:
        raise RuntimeError(f"Experiment B synthetic LP failed ({linear.message})")
    exact = hinge.exact_violation
    if force_reject:
        # A zero-travel gate models a downstream veto that the QP cannot certify.
        def exact(step):
            posed, _ = hinge.split_motion(step)
            return max(hinge.exact_violation(step), float(np.linalg.norm(posed, axis=-1).max()))

    screened_linear = backtrack_proposal(
        hinge.objective, energy, linear.x, lambda step: float(-gradient @ step),
        hinge.matrix, hinge.limits, BOUND, exact)
    curvature = hinge.curvature()
    quadratic = curvature_step(hinge.objective, curvature, hinge.matrix, hinge.limits, BOUND, exact)

    def summary(step):
        predicted = step.trials[-1].predicted_reduction if step.status == "accepted" else 0.
        return dict(status=step.status, **hinge.metrics(step.coefficients, predicted),
                    exact_violation=exact(step.coefficients), trials=[asdict(trial) for trial in step.trials])

    equal_scale = None
    if quadratic.status == "accepted":
        scale = quadratic.trials[-1].scale
        linear_at_scale = scale * linear.x
        equal_scale = dict(scale=scale,
                           linear=hinge.metrics(linear_at_scale, float(-gradient @ linear_at_scale)))
    return dict(starting_energy=energy, weights=hinge.weights, equal_scale=equal_scale,
                linear=hinge.metrics(linear.x, float(-gradient @ linear.x)),
                linear_backtracked=summary(screened_linear), quadratic=summary(quadratic))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = dict(hinge=run(Hinge()), rigid_rotation=run(Hinge(ROTATION)),
                  binding_edge=run(Hinge(edge_slack=.001)),
                  forced_rejection=run(Hinge(), force_reject=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    original = report["hinge"]
    print(f"LP actual reduction {original['linear']['actual_reduction']:.6g}, "
          f"quadratic {original['quadratic']['actual_reduction']:.6g}, "
          f"forced rejection {report['forced_rejection']['quadratic']['status']}")


if __name__ == "__main__":
    main()
