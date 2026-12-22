from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_edge_tangent as tangent
import ws5_gorget_restoration as restoration
from ws5_retarget_energy import GarmentEnergy
from ws5_retarget_nonlinear_synthetic import Hinge


class EdgeTangentTests(unittest.TestCase):
    def test_signed_derivatives_and_box_vs_witness_extrema(self):
        matrix, upper = csr_matrix([[-1.]]), np.array([.01])

        def oracle(g):
            return restoration.solve_step(g, [matrix], [upper],
                                          primal_feasibility_tolerance=tangent.LINEAR_TOLERANCE)

        row = tangent.measure_edge(
            np.array([1., 0., 0.]), np.array([[1.], [2.], [0.]]), np.array([-2.]),
            lambda x: 2. * x, matrix, upper, oracle)
        self.assertAlmostEqual(row["free_box_shortening"], .03)
        self.assertAlmostEqual(row["constrained_shortening"], .01)
        derivatives = row["derivatives"]
        self.assertEqual(derivatives["energy_along_unit_shortening"], 2.)
        self.assertEqual(derivatives["length_along_unit_energy_descent"], 1.)
        self.assertEqual(derivatives["gradient_cosine"], -1.)
        self.assertEqual(derivatives["energy_per_linearized_unit_shortened"], 2.)
        self.assertEqual(derivatives["max_abs_energy_gradient_on_differential_support"], 2.)
        self.assertFalse(row["free_box"]["minimum_length"]["tangent_feasible"])
        self.assertTrue(row["free_box"]["maximum_length"]["tangent_feasible"])
        shorter = row["constrained"]["minimum_length"]["witness"]
        longer = row["constrained"]["maximum_length"]["witness"]
        self.assertTrue(shorter["tangent_feasible"])
        self.assertAlmostEqual(shorter["linearized_length"], .99)
        self.assertAlmostEqual(shorter["actual_length"], np.hypot(.99, .02))
        self.assertGreater(shorter["actual_length"], shorter["linearized_length"])
        self.assertAlmostEqual(shorter["linear_energy_delta"], .02)
        self.assertAlmostEqual(shorter["quadratic_energy_delta"], .0201)
        self.assertAlmostEqual(longer["linear_length_delta"], .03)
        self.assertAlmostEqual(longer["linear_energy_delta"], -.06)

    def test_constant_length_tangent_has_no_direction_or_unrelated_lp_motion(self):
        oracle = Mock()
        row = tangent.measure_edge(np.array([1., 0., 0.]), np.array([[0.], [1.], [0.]]),
                                   np.array([3.]), lambda x: x, csr_matrix((0, 1)), np.empty(0), oracle)
        oracle.assert_not_called()
        self.assertIsNone(row["derivatives"]["energy_along_unit_shortening"])
        self.assertEqual(row["derivatives"]["length_along_unit_energy_descent"], 0.)
        self.assertEqual(row["constrained_shortening"], 0.)
        self.assertEqual(row["constrained"]["minimum_length"]["lp_status"], "constant")
        self.assertEqual(row["constrained"]["minimum_length"]["witness"]["nonzero_coefficients"], 0)

    def test_nonoptimal_lp_does_not_claim_a_shortening_limit(self):
        oracle = Mock(return_value=SimpleNamespace(success=False, status=1, message="time limit"))
        row = tangent.measure_edge(np.array([1., 0., 0.]), np.array([[1.], [0.], [0.]]),
                                   np.array([3.]), lambda x: x, csr_matrix((0, 1)), np.empty(0), oracle)
        self.assertIsNone(row["constrained_shortening"])
        self.assertIsNone(row["constrained"]["minimum_length"]["witness"])
        self.assertEqual(row["constrained"]["minimum_length"]["solver_message"], "time limit")

    def test_witnesses_follow_ranked_edge_pose_pairs_and_count_energy_faces(self):
        hinge = Hinge()
        local = GarmentEnergy(hinge.rest, hinge.tris[:1])
        scorer = SimpleNamespace(panel=[dict(pose_key="first"), dict(pose_key="second")], tris=hinge.tris)
        report = dict(ranked_edges=[dict(rank=1, edge=[0, 2], peak_pose="second"),
                                    dict(rank=2, edge=[1, 3], peak_pose="first")])
        tangent.diagnose(local, hinge.clean, hinge.starts, hinge.basis, [csr_matrix(hinge.matrix)],
                         [hinge.limits], scorer, report)
        model = report["tangent_model"]
        first, second = model["edges"]
        self.assertEqual(model["variables"], hinge.basis.shape[1])
        self.assertEqual(model["constraint_rows"], len(hinge.limits))
        self.assertAlmostEqual(first["trim_length"], np.linalg.norm(hinge.starts[1, 0] - hinge.starts[1, 2]))
        self.assertAlmostEqual(second["trim_length"], np.linalg.norm(hinge.starts[0, 1] - hinge.starts[0, 3]))
        self.assertEqual(first["incident_triangles"]["mesh"],
                         dict(touching_either_endpoint=2, touching_both_endpoints=1))
        self.assertEqual(first["incident_triangles"]["local_energy"],
                         dict(touching_either_endpoint=1, touching_both_endpoints=1))
        self.assertEqual(second["incident_triangles"]["clean_energy"],
                         dict(touching_either_endpoint=1, touching_both_endpoints=0))
        for row in (first, second):
            self.assertEqual(row["constrained"]["minimum_length"]["lp_status"], "optimal")
            self.assertLessEqual(row["constrained_shortening"], row["free_box_shortening"] + 1e-12)


if __name__ == "__main__":
    unittest.main()
