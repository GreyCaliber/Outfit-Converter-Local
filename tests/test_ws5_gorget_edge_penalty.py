from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_edge_penalty as integration
from ws5_retarget_edge_curvature_synthetic import edge_hessian_vector, solve_curvature
from ws5_retarget_edge_energy import RelativeEdgePenalty
from ws5_retarget_edge_energy_synthetic import EdgeHinge


class CachedEdgePenaltyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = EdgeHinge()
        self.scorer = SimpleNamespace(rest=self.fixture.rest, edges=self.fixture.edges, panel=self.fixture.panel)

    def test_generic_penalty_and_hvp_match_frozen_synthetic_versions(self):
        fixture = self.fixture
        edges = tuple(endpoints[fixture.selected] for endpoints in fixture.edges)
        model = RelativeEdgePenalty(fixture.rest, fixture.reference, fixture.starts, fixture.basis, edges)
        point = np.linspace(-.004, .005, len(fixture.columns))
        expected_value, expected_gradient = fixture.penalty(point)
        value, gradient = model.projected(point)
        self.assertEqual(value, expected_value)
        np.testing.assert_array_equal(gradient, expected_gradient)
        expected_hvp = edge_hessian_vector(fixture, fixture.zero)
        hvp = model.hessian_vector_at_trim()
        for axis in np.eye(len(fixture.columns)):
            np.testing.assert_array_equal(hvp(axis), expected_hvp(axis))

    def solve_fixture(self):
        fixture = self.fixture
        report = dict(ranked_edges=fixture.ranked)
        with patch.object(integration, "stretch_violation", return_value=0.):
            coefficients, diagnostics, assess = integration.solve(
                report, fixture.local, fixture.clean, fixture.reference, fixture.starts,
                fixture.basis, [fixture.matrix], [fixture.limits], self.scorer)
        return report, coefficients, diagnostics, assess

    def test_guarded_integration_matches_synthetic_and_records_decoded_geometry(self):
        fixture = self.fixture
        report, coefficients, diagnostics, assess = self.solve_fixture()
        self.assertEqual(diagnostics["status"], "accepted")
        self.assertEqual([row["strict_base_veto"] for row in diagnostics["trials"]], [True, True, False])
        expected = solve_curvature(fixture, guard_base=True)
        np.testing.assert_allclose(coefficients, expected["coefficients"], atol=1e-12, rtol=1e-12)
        motion, _ = fixture.split_motion(coefficients)
        base_after, _ = fixture.base_objective(coefficients)
        self.assertLess(base_after, diagnostics["objective_before"])
        self.assertEqual(assess(fixture.starts + motion, base_after, diagnostics), [])
        self.assertLess(diagnostics["combined_objective_after"], diagnostics["combined_objective_before"])
        geometry = report["edge_penalty_geometry"]
        self.assertAlmostEqual(geometry["peak_clean_strain"]["peak"], expected["peak_clean_strain"])
        self.assertAlmostEqual(geometry["peak_unpenalized_adjacent_growth"]["peak"], expected["peak_adjacent_growth"])
        for pose, row in geometry["ranked_edges"][0]["poses"].items():
            self.assertAlmostEqual(row["signed_projection"],
                                   expected["poses"][pose]["ranked_edge_signed_projection"][0])
            self.assertGreater(row["candidate_to_h9b"], 1.)
            self.assertLess(row["candidate_to_trim"], 1.)
        self.assertEqual(geometry["nonpositive_projection"], [])

    def test_decoded_combined_energy_can_veto_even_when_base_energy_falls(self):
        fixture = self.fixture
        report, _, diagnostics, assess = self.solve_fixture()
        posed = fixture.starts.copy()
        posed[0, 5, 2] += .02
        lowered_base = diagnostics["objective_before"] - 1e-6
        self.assertEqual(assess(posed, lowered_base, diagnostics), ["Decoded combined objective did not decrease"])
        self.assertGreater(diagnostics["combined_objective_after"], diagnostics["combined_objective_before"])
        posed[0, [4, 5]] = posed[0, [5, 4]]
        assess(posed, lowered_base, diagnostics)
        risk, = report["edge_penalty_geometry"]["nonpositive_projection"]
        self.assertEqual(risk["pose"], "winter")
        self.assertLess(risk["signed_projection"], 0.)


if __name__ == "__main__":
    unittest.main()
