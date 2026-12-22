"""Compare a hinge's base objective with a one-sided relative edge penalty."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.sparse import csr_matrix

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import EdgePatchExperiment, edge_lengths
from ws5_gorget_nonlinear import BOUND, LINEAR_TOLERANCE, projected_curvature, projected_objective
from ws5_retarget_energy import GarmentEnergy, edge_frames
from ws5_retarget_nonlinear import frank_wolfe_step
from ws5_retarget_nonlinear_synthetic import ROTATION


EDGE_WEIGHT = 1.0


class EdgeHinge:
    def __init__(self, rotation=None):
        rotation = np.eye(3) if rotation is None else rotation
        rest = np.array([[-1., 0., 0.], [1., 0., 0.], [0., 1., .25], [0., -1., .25],
                         [0., 1., .25], [0., 1., .75], [0., 1.25, .5]])
        self.rest = rest @ rotation + 2.
        hinge = np.array([[0, 1, 2], [1, 0, 3]])
        self.u, self.v = np.array([[0, 1], [0, 2], [0, 3], [1, 2], [1, 3], [4, 5], [4, 6], [5, 6]]).T
        self.edges = self.u, self.v
        self.names = ("Breasts", "BreastsSmall")
        self.panel = [dict(pose_key="winter", weights=dict(Breasts=4.14, BreastsSmall=-4.40, BVoreL=.25)),
                      dict(pose_key="plus", weights=dict(Breasts=2.65, BreastsSmall=-2., BVoreL=-.125))]
        self.locked = np.array([True, False, False, False, False, False, True])
        self.freeze = np.ones(len(rest), dtype=bool)
        self.groups = [np.array([0, 1]), np.array([2, 4]), np.array([3, 5])]
        self.fields = {}
        for name, height in zip(self.names, (.03125, -.015625)):
            field = np.zeros_like(rest)
            field[2:6, 2] = height
            self.fields[name] = field @ rotation
        self.fields["BVoreL"] = np.tile([0., .03125, 0.], (len(rest), 1)) @ rotation
        self.starts = self.poses(self.fields)

        # Only the synthetic length reference differs at the tip. Shorten the
        # tip and move both endpoints away from its unpenalized neighbors.
        reference = dict(self.fields)
        reference["Breasts"] = self.fields["Breasts"].copy()
        reference["Breasts"][[4, 5]] += np.array([[0., -.125, .025], [0., -.125, -.025]]) @ rotation
        self.reference = self.poses(reference)
        ranking = {}
        scorer = SimpleNamespace(rest=self.rest, edges=self.edges, panel=self.panel)
        self.patch = EdgePatchExperiment(tip=None).select(ranking, scorer, self.reference, self.starts, self.groups)
        self.patch &= ~self.locked
        self.ranked = ranking["ranked_edges"]
        self.selected = np.array([row["edge_id"] for row in self.ranked])
        selected_vertices = np.r_[self.u[self.selected], self.v[self.selected]]
        touches = np.isin(self.u, selected_vertices) | np.isin(self.v, selected_vertices)
        self.adjacent = np.flatnonzero(touches & ~np.isin(np.arange(len(self.u)), self.selected))
        slider_specs = [dict(weights={name: 1.}) for name in self.names]
        self.basis, self.columns = restoration.shared_basis(
            [*self.panel, *slider_specs], self.names, self.fields, self.fields,
            self.locked, self.freeze, self.groups, self.patch)
        self.zero = np.zeros(len(self.columns))
        self.local = GarmentEnergy(self.rest, hinge)
        self.clean = [GarmentEnergy(pose, hinge, stiffness=12.) for pose in self.starts]
        self.base_objective = projected_objective(self.local, self.clean, self.starts, self.basis)
        self.hessian_vector = projected_curvature(self.clean, self.starts, self.basis)

        pose_ids = np.arange(self.starts.size).reshape(self.starts.shape)
        guide = np.array([0., 1., 0.]) @ rotation
        self.matrix = csr_matrix(np.stack([-guide @ self.basis[pose_ids[0, 4]].toarray(),
                                            guide @ self.basis[pose_ids[1, 5]].toarray()]))
        self.limits = np.array([.12, .08])
        self.edge_caps = edge_lengths(self.starts, self.edges) + .16
        u, v = self.u[self.selected], self.v[self.selected]
        self.rest_floor = np.maximum(edge_lengths(self.rest, (u, v)), .25)
        self.target_lengths = edge_lengths(self.reference, (u, v))
        self.start_vectors = self.starts[:, v] - self.starts[:, u]
        self.edge_basis = self.basis[pose_ids[:, v].ravel()] - self.basis[pose_ids[:, u].ravel()]

    def poses(self, fields):
        return np.array([self.rest + sum(spec["weights"].get(name, 0.) * field
                                        for name, field in fields.items())
                         for spec in self.panel])

    def split_motion(self, coefficients):
        return np.split((self.basis @ coefficients).reshape(-1, *self.rest.shape), [len(self.starts)])

    def penalty(self, coefficients):
        vectors = self.start_vectors + (self.edge_basis @ coefficients).reshape(self.start_vectors.shape)
        lengths = np.linalg.norm(vectors, axis=-1)
        excess = np.maximum(0., (lengths - self.target_lengths) / self.rest_floor)
        scale = np.divide(excess, lengths * self.rest_floor, out=np.zeros_like(lengths), where=lengths > 0.)
        gradient = self.edge_basis.T @ (EDGE_WEIGHT * scale[..., None] * vectors).ravel()
        return .5 * EDGE_WEIGHT * float(np.sum(excess**2)), gradient

    def objective(self, coefficients, *, use_penalty):
        energy, gradient = self.base_objective(coefficients)
        if use_penalty:
            extra, derivative = self.penalty(coefficients)
            energy += extra
            gradient += derivative
        return energy, gradient

    def solve(self, *, use_penalty, force_reject=False):
        def oracle(gradient):
            return restoration.solve_step(gradient, [self.matrix], [self.limits],
                                          primal_feasibility_tolerance=LINEAR_TOLERANCE)

        def exact(coefficients):
            motion, _ = self.split_motion(coefficients)
            if force_reject:
                return float(np.max(np.linalg.norm(motion, axis=-1)))
            excess = edge_lengths(self.starts + motion, self.edges) - self.edge_caps
            return float(np.maximum(0., excess.max()))

        return frank_wolfe_step(lambda c: self.objective(c, use_penalty=use_penalty), self.hessian_vector,
                                self.matrix, self.limits, BOUND, exact, oracle, tolerance=LINEAR_TOLERANCE)

    def metrics(self, result, *, use_penalty):
        coefficients = result.coefficients
        motion, individual = self.split_motion(coefficients)
        posed = self.starts + motion
        lengths = edge_lengths(posed, self.edges)
        start_lengths = edge_lengths(self.starts, self.edges)
        changes = lengths - start_lengths
        clean_strain = 0.
        for model, pose in zip(self.clean, posed, strict=True):
            a, b = edge_frames(pose, model.tris)
            singular = np.linalg.svd(np.stack((a, b), axis=-1) @ model.inverse, compute_uv=False)
            clean_strain = max(clean_strain, float(np.abs(singular - 1.).max()))
        corrected = dict(self.fields)
        for name, delta in zip(self.names, individual, strict=True):
            corrected[name] = self.fields[name] + delta
        locked = self.locked.copy()
        for group in self.groups:
            locked[group] = locked[group].any()
        issues, drift, fixed = restoration.check_fields(
            self.fields, self.fields, corrected, self.names, locked, self.freeze, self.groups, self.patch)
        tip_motion = motion[:, self.v[self.selected]] - motion[:, self.u[self.selected]]
        signed_length = np.sum(self.start_vectors * (self.start_vectors + tip_motion), axis=-1)
        signed_length /= start_lengths[:, self.selected]
        measured = {spec["pose_key"]: dict(
            ranked_edge_delta=changes[i, self.selected].tolist(),
            ranked_edge_length=lengths[i, self.selected].tolist(),
            ranked_edge_start_length=start_lengths[i, self.selected].tolist(),
            ranked_edge_reference_length=self.target_lengths[i].tolist(),
            ranked_edge_relative_motion=tip_motion[i].tolist(),
            ranked_edge_signed_projection=signed_length[i].tolist(),
            ranked_edge_common_motion=(.5 * (motion[i, self.v[self.selected]]
                                             + motion[i, self.u[self.selected]])).tolist(),
            unpenalized_adjacent_delta=changes[i, self.adjacent].tolist())
            for i, spec in enumerate(self.panel)}
        base_change = self.base_objective(coefficients)[0] - self.base_objective(self.zero)[0]
        penalty_change = self.penalty(coefficients)[0] - self.penalty(self.zero)[0]
        return dict(status=result.status, base_energy_change=base_change, edge_penalty_change=penalty_change,
                    actual_energy_change=base_change + (penalty_change if use_penalty else 0.),
                    peak_posed_motion=float(np.linalg.norm(motion, axis=-1).max()),
                    peak_clean_strain=clean_strain,
                    peak_adjacent_growth=float(changes[:, self.adjacent].max(initial=0.)),
                    max_exact_edge_residual=float((lengths - self.edge_caps).max()),
                    max_abs_coefficient=float(np.abs(coefficients).max(initial=0.)),
                    coefficients=coefficients.tolist(), poses=measured, protections=dict(
                        issues=issues, drift=drift, fixed_fields_exact=fixed),
                    trials=[asdict(trial) for trial in result.trials])


def run(fixture, *, force_reject=False):
    return dict(
        ranked_edges=fixture.ranked, unpenalized_adjacent_edge_ids=fixture.adjacent.tolist(),
        weights=[row["weights"] for row in fixture.panel],
        base_only=fixture.metrics(fixture.solve(use_penalty=False, force_reject=force_reject), use_penalty=False),
        edge_penalty=fixture.metrics(fixture.solve(use_penalty=True, force_reject=force_reject), use_penalty=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    fixture = EdgeHinge()
    report = dict(edge_weight=EDGE_WEIGHT, edge_cap_slack=.16, hinge=run(fixture),
                  rigid_rotation=run(EdgeHinge(ROTATION)),
                  forced_rejection=run(fixture, force_reject=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for label in ("base_only", "edge_penalty"):
        result = report["hinge"][label]
        print(f"{label}: {result['status']}, actual energy delta {result['actual_energy_change']:.6g}, "
              f"base energy delta {result['base_energy_change']:.6g}")


if __name__ == "__main__":
    main()
