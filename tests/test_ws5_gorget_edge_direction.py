from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
import ws5_gorget_edge_direction as replay
import ws5_gorget_restoration as restoration


class EdgeDirectionTests(unittest.TestCase):
    def test_lift_rebuild_requires_supported_coupled_descent(self):
        fields = {"A": np.ones((1400, 3))}
        item = dict(slider="A", vertices=[532, 719, 1315], axis=2, value=.02)
        record = dict(status="optimal", minimum_focus_lift=.01, base_directional_derivative=-1.,
                      combined_directional_derivative=-2., coefficients=[item])
        def rebuild(**override):
            return replay.lift_motion({**record, **override}, ["A"], fields, fields)
        motion = rebuild()
        self.assertEqual(np.count_nonzero(motion), 3)
        np.testing.assert_array_equal(motion[0, item["vertices"], 2], .02)
        for change in (dict(status="failed"), dict(base_directional_derivative=0.),
                       dict(combined_directional_derivative=0.), dict(minimum_focus_lift=0.),
                       dict(coefficients=[item, item]), dict(coefficients=[dict(item, axis=0)]),
                       dict(coefficients=[dict(item, vertices=[532])])):
            with self.assertRaises(ValueError):
                rebuild(**change)
        fields["A"][719] = 0
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            rebuild()

    def test_vertical_trim_keeps_only_source_z_on_532_group(self):
        groups = [np.array(members) for members in replay.TIP_GROUPS.values()]
        region = replay.tip_group_mask(groups, 1810, 532)
        direction = np.ones((2, len(region), 3))
        direction[:, region, 2] = .5
        replay.restrict_direction(direction, region, vertical_only=True)
        np.testing.assert_array_equal(direction[:, ~region], 0.)
        np.testing.assert_array_equal(direction[:, region, :2], 0.)
        np.testing.assert_array_equal(direction[:, region, 2], .5)
        row = {}
        self.assertEqual(replay.check_motion_support(direction, region, row, vertical_only=True), [])
        direction[0, 532, 0] = np.nextafter(0., 1.)
        direction[1, 1317, 2] = .125
        self.assertEqual(replay.check_motion_support(direction, region, row, vertical_only=True), [
            "Decoded motion outside the verified tip groups", "Decoded X/Y motion in the vertical-only replay"])
        self.assertEqual(row["xy_drift_vertices"], [532])
        self.assertEqual(row["outside_tip_drift_vertices"], [1317])

    def test_vertical_trim_source_pin_and_mode_exclusion(self):
        paths = Path("capture"), Path("trim"), Path("proposal"), Path("output")
        with (patch.object(restoration.cache, "digest", side_effect=[restoration.TRIM_SHA, replay.PROPOSAL_SHA]),
              patch.object(restoration, "read_capture") as load,
              self.assertRaisesRegex(ValueError, "SHA-256")):
            replay.screen(*paths, None, True, {}, vertical_trim=True)
        load.assert_not_called()
        with (patch.object(restoration.cache, "digest",
                           side_effect=[restoration.TRIM_SHA, replay.VERTICAL_TRIM_SHA]),
              patch.object(restoration, "read_capture", side_effect=ValueError("pinned source accepted")) as load,
              self.assertRaisesRegex(ValueError, "pinned source accepted")):
            replay.screen(*paths, None, True, {}, vertical_trim=True)
        load.assert_called_once()
        with self.assertRaisesRegex(ValueError, "only one"):
            replay.screen(*paths, None, True, {}, tip_group=532, vertical_trim=True)

    def test_tip_groups_pin_two_complete_sets_and_reject_outside_decoded_motion(self):
        groups = [np.array([719, 532, 1315]), np.array([1803, 1316, 1317]), np.array([20, 21])]
        region = replay.tip_group_mask(groups, 1810)
        np.testing.assert_array_equal(np.flatnonzero(region), [532, 719, 1315, 1316, 1317, 1803])
        with self.assertRaisesRegex(ValueError, "three verified vertices"):
            replay.tip_group_mask([groups[0][:2], groups[1]], 1810)
        with self.assertRaisesRegex(ValueError, "three verified vertices"):
            replay.tip_group_mask([np.r_[groups[0], groups[1]]], 1810)

        motion = np.zeros((2, len(region), 3))
        motion[:, region, 1] = .125
        row = {}
        self.assertEqual(replay.check_motion_support(motion, region, row), [])
        self.assertEqual(row["moved_vertices"], list(replay.TIP_VERTICES))
        motion[1, 4, 2] = np.nextafter(0., 1.)
        self.assertEqual(replay.check_motion_support(motion, region, row),
                         ["Decoded motion outside the verified tip groups"])
        self.assertEqual(row["outside_tip_drift_vertices"], [4])
        self.assertEqual(replay.check_motion_support(motion, None, {}), [])

    def test_each_group_is_pinned_and_vetoes_motion_on_other_tip_group(self):
        groups = [np.array([532, 719, 1315]), np.array([1316, 1317, 1803])]
        for endpoint, included, excluded in ((532, groups[0], groups[1]), (1317, groups[1], groups[0])):
            with self.subTest(endpoint=endpoint):
                region = replay.tip_group_mask(groups, 1810, endpoint)
                np.testing.assert_array_equal(np.flatnonzero(region), included)
                motion = np.zeros((2, len(region), 3))
                motion[:, included, 1] = .125
                self.assertEqual(replay.check_motion_support(motion, region, {}), [])
                motion[:, excluded[0], 2] = .125
                row = {}
                self.assertEqual(replay.check_motion_support(motion, region, row),
                                 ["Decoded motion outside the verified tip groups"])
                self.assertEqual(row["outside_tip_drift_vertices"], [excluded[0]])
                with self.assertRaisesRegex(ValueError, f"Tip group {endpoint} differs"):
                    replay.tip_group_mask([*groups, np.array([endpoint, 7, 12])], 1810, endpoint)
        with self.assertRaisesRegex(ValueError, "Unknown tip group"):
            replay.tip_group_mask(groups, 1810, 122)
        with self.assertRaisesRegex(ValueError, "Tip group 532 differs"):
            replay.tip_group_mask([np.array([532, 719, 1803]), np.array([1315, 1316, 1317])], 1810, 532)

    def test_reports_focus_edge_and_face_against_same_pose_trim(self):
        tris = np.zeros((1493, 3), dtype=int)
        tris[1492] = [531, 1803, 532]
        starts = np.zeros((2, 1804, 3))
        starts[:, 1803, 0] = 2.
        starts[:, 532, 1] = 2.
        posed = starts.copy()
        posed[0, 1803, 0] = 3.
        posed[0, 532, 1] = 1.
        diagnostics = replay.focus_measurements(tris, starts, posed, ["PlusOnBaphometExact@1", "other"])
        self.assertEqual(diagnostics["edge"], [531, 1803])
        self.assertEqual(diagnostics["face"], 1492)
        self.assertEqual(diagnostics["poses"], {"PlusOnBaphometExact@1": dict(
            edge_trim_length=2., edge_decoded_length=3., edge_length_delta=1.,
            face_trim_area=2., face_decoded_area=1.5, face_area_ratio=.75)})
        self.assertFalse(replay.focus_measurements(tris[:-1], starts, posed, ["WinterOnBustierExact@1"])["available"])

    def test_cli_rejects_combining_tip_modes(self):
        argv = ["replay", "capture", "trim", "proposal", "--verify-zaps",
                "--output", "unused", "--tip-only", "--tip-group", "532"]
        with patch.object(sys, "argv", argv), redirect_stderr(StringIO()) as errors:
            with self.assertRaises(SystemExit) as failure:
                replay.main()
        self.assertEqual(failure.exception.code, 2)
        self.assertIn("not allowed with argument --tip-only", errors.getvalue())

    def test_tip_schedule_starts_with_serialized_unit_fraction(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            report = dict(trials=[])
            seen = []

            def decode(divisor, path):
                seen.append(divisor)
                path.write_bytes(f"serialized {divisor}".encode("ascii"))
                return divisor

            def score(divisor, row):
                row.update(status="passed", full_judge=True, audit={})

            replay.replay_scales(output, report, decode, score, include_full=True)
            self.assertEqual(seen, [1])
            self.assertEqual(report["selected_divisor"], 1)
            self.assertTrue(report["trials"][0]["full_judge"])
            self.assertEqual((output / "candidate.osd").read_bytes(), b"serialized 1")

    def test_neighborhood_separates_ranked_adjacent_coupled_and_outside_ids(self):
        vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., 0.],
                             [4., 0., 0.], [5., 0., 0.], [4., 1., 0.],
                             [7., 0., 0.], [8., 0., 0.], [7., 1., 0.]])
        tris = np.array([[0, 1, 2], [1, 2, 3], [4, 5, 6], [7, 8, 9], [4, 4, 5]])
        u, v = Metrics.unique_edges(tris)
        selected = np.flatnonzero((u == 0) & (v == 1))
        report = {}
        freeze = np.arange(len(vertices)) == 4
        neighborhood = replay.Neighborhood(SimpleNamespace(rest=vertices, tris=tris, edges=(u, v)),
                                           selected, [np.array([0, 4])], np.zeros(len(vertices), bool), freeze,
                                           report)
        counts = neighborhood.count_ids([dict(smear=[0, 1, 2, 3, 4], spike=[0, 2, 4, 8])])
        self.assertEqual(counts["smear"], dict(ranked=1, adjacent=1, coupled=2, outside=1))
        self.assertEqual(counts["spike"], dict(ranked=1, adjacent=1, coupled=1, outside=1))
        self.assertEqual(report["neighborhood"]["groups"], {0: [0, 4]})
        self.assertEqual(report["neighborhood"]["endpoints"][4],
                         dict(group=0, locked=False, frozen_x=True, neighborhood="coupled"))
        self.assertEqual(report["neighborhood"]["faces"][0]["ranked_edge_ids"], selected.tolist())
        self.assertEqual(report["neighborhood"]["faces"][2]["vertices"], [4, 5, 6])

        posed = vertices.copy()
        posed[5, 0] += .5
        posed[6, 1] = -.25
        growth, _ = neighborhood.changes(vertices[None], posed[None], ["pose"])
        self.assertEqual(growth["ranked"]["extrema"][0]["min_delta"], 0.)
        self.assertEqual(growth["coupled"]["top_growth"][0]["endpoints"], [4, 5])
        self.assertAlmostEqual(growth["coupled"]["peak_growth"], .5)
        area = neighborhood.area_losses(vertices[None], posed[None], ["pose"])
        self.assertEqual(area["opposite_normal_face_ids"], [2])
        self.assertEqual(area["worst_losses"][0]["neighborhood"], "coupled")
        self.assertAlmostEqual(area["worst_losses"][0]["retention"], .375)

    def test_descending_schedule_exposes_only_first_fully_passing_fraction(self):
        calls = []

        def decode(divisor, path):
            calls.append(divisor)
            if divisor == 2:
                raise ValueError("mock serialization failure")
            path.write_bytes(str(divisor).encode("ascii"))
            return divisor

        def score(divisor, row):
            if divisor == 8:
                row.update(status="passed", full_judge=True, audit={})
            else:
                row["reasons"] = ["new defect identities versus trim"]

        with TemporaryDirectory() as folder:
            output = Path(folder)
            report = dict(trials=[])
            replay.replay_scales(output, report, decode, score)
            self.assertEqual(calls, [2, 4, 8])
            self.assertEqual(report["selected_divisor"], 8)
            self.assertEqual(report["trials"][0]["reasons"], ["mock serialization failure"])
            self.assertFalse(report["trials"][1]["full_judge"])
            self.assertEqual([path.name for path in output.iterdir()], ["candidate.osd"])
            self.assertEqual((output / "candidate.osd").read_bytes(), b"8")

    def test_rejected_replay_checks_to_1024_and_publishes_no_artifact(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            report = dict(trials=[])

            def decode(divisor, path):
                path.write_bytes(b"fraction")
                return divisor

            replay.replay_scales(output, report, decode, lambda decoded, row: None)
            self.assertEqual(report["status"], "rejected")
            self.assertEqual([row["divisor"] for row in report["trials"]], list(replay.DENOMINATORS))
            self.assertEqual(report["trials"][-1]["divisor"], 1024)
            self.assertFalse(list(output.iterdir()))

    def test_rejects_different_saved_proposal_before_loading_capture(self):
        with (patch.object(restoration.cache, "digest", side_effect=[restoration.TRIM_SHA, "other"]),
              patch.object(restoration, "read_capture") as load,
              self.assertRaisesRegex(ValueError, "SHA-256")):
            replay.screen(Path("capture"), Path("trim"), Path("proposal"), Path("output"), None, True, {})
        load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
