from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_edge as edge_trial
import ws5_gorget_restoration as restoration


class EdgePatchTests(unittest.TestCase):
    def test_ranks_maxima_with_rest_floor_and_stable_ties(self):
        rest = np.zeros((10, 3))
        rest[:, 0] = [0., .125, 1.125, 2.125, 3.125, 4.125, 6., 7., 10., 11.]
        edges = tuple(np.array([[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [6, 7], [8, 9]]).T)
        scorer = SimpleNamespace(rest=rest, edges=edges, panel=[dict(pose_key="first"), dict(pose_key="second")])
        h9b = np.stack([rest, rest])
        h9b[:, 0, 0] = -.125
        trim = h9b.copy()
        trim[0, 0, 0] -= .125
        trim[0, 3, 0] += .5
        trim[1, 9, 0] += .75
        report = {}
        patch = edge_trial.EdgePatchExperiment((0, 1), ("first", "second")).select(
            report, scorer, h9b, trim, [np.array([4, 6])])
        self.assertEqual([row["edge_id"] for row in report["ranked_edges"]], [6, 0, 2])
        self.assertEqual([row["max_relative_excess"] for row in report["ranked_edges"]], [.75, .5, .5])
        self.assertEqual([row["peak_pose"] for row in report["ranked_edges"]], ["second", "first", "first"])
        self.assertEqual(np.flatnonzero(patch).tolist(), [0, 1, 2, 3, 4, 6, 8, 9])
        tip = report["tip_edge"]
        self.assertEqual(tip["panel_rank"], 2)
        self.assertEqual(tip["poses"]["first"]["rank"], 1)
        self.assertEqual(tip["poses"]["first"]["h9b_length"], .25)
        self.assertEqual(tip["poses"]["first"]["trim_length"], .375)

    def test_ranking_caps_at_24_without_seeding_the_observed_tip(self):
        rest = np.zeros((60, 3))
        rest[:, 0] = np.arange(60)
        posed = rest.copy()
        posed[1::2, 0] += .5
        u, v = np.arange(0, 60, 2), np.arange(1, 60, 2)
        scorer = SimpleNamespace(rest=rest, edges=(u, v), panel=[dict(pose_key="pose")])
        report = {}
        patch = edge_trial.EdgePatchExperiment((58, 59), ("pose",)).select(report, scorer, [rest], [posed], [])
        self.assertEqual([row["edge_id"] for row in report["ranked_edges"]], list(range(24)))
        self.assertEqual(np.flatnonzero(patch).tolist(), list(range(48)))
        self.assertEqual(report["tip_edge"]["panel_rank"], 30)
        self.assertFalse(report["tip_edge"]["selected"])

    def test_tip_support_distinguishes_shared_translation_from_shortening(self):
        rest = np.zeros((4, 3))
        rest[:, 1] = np.arange(4)
        posed = rest.copy()
        posed[1, 1] += .25
        panel = [dict(pose_key="tip", weights={"wide": 4.14, "small": -4.40})]
        scorer = SimpleNamespace(rest=rest, edges=(np.arange(3), np.arange(1, 4)), panel=panel)
        experiment = edge_trial.EdgePatchExperiment((0, 1), ("tip",))
        names = ["wide", "small"]
        fields = {name: np.ones_like(rest) for name in names}
        locked, freeze = np.zeros(4, bool), np.ones(4, bool)
        for groups, differential_count in (([np.array([0, 1])], 0), ([], 4)):
            with self.subTest(groups=groups):
                report = {}
                patch = experiment.select(report, scorer, [rest], [posed], groups)
                basis, _ = restoration.shared_basis(panel, names, fields, fields, locked, freeze, groups, patch)
                experiment.record_support(report, scorer, [posed], basis, patch)
                row = report["tip_edge"]["poses"]["tip"]
                self.assertEqual(row["endpoint_coefficients_xyz"], [[0, 2, 2], [0, 2, 2]])
                self.assertEqual(row["relative_coefficients_xyz"], [0, differential_count, differential_count])
                self.assertEqual(row["along_edge_coefficients"], differential_count)

        candidate = posed.copy()
        candidate[1, 1] -= .125
        experiment.record_decoded(report, scorer, [posed], [candidate])
        self.assertEqual(row["candidate_length"], 1.125)
        self.assertEqual(row["length_delta_from_trim"], -.125)
        self.assertEqual(row["projected_length_delta"], -.125)
        self.assertEqual(report["peak_posed_motion_from_trim"], dict(peak=.125, vertex=1, pose="tip"))


if __name__ == "__main__":
    unittest.main()
