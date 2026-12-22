import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_tip_protrusion_synthetic as tip


class TipProtrusionTests(unittest.TestCase):
    def test_equal_edge_shortening_distinguishes_lifting_the_point(self):
        report = tip.run()
        self.assertEqual(report, tip.run())
        self.assertEqual(report["baseline"]["edge_length"], 3.)
        self.assertEqual(report["baseline"]["signed_protrusion"], 1.5)
        lowered, lifted = report["lower_upper"], report["lift_tip"]
        self.assertEqual(lowered["edge_length_delta"], -.75)
        self.assertEqual(lifted["edge_length_delta"], -.75)
        self.assertEqual(lowered["protrusion_delta"], 0.)
        self.assertEqual(lifted["protrusion_delta"], -.75)
        for row in (lowered, lifted):
            self.assertTrue(row["compression_flag"])
            self.assertEqual(row["min_area_retention"], .75)
            self.assertEqual([face["compressed"] for face in row["adjacent_faces"]], [True, True, False])
        self.assertGreater(lowered["adjacent_faces"][2]["retention"], 1.)
        before = sum(report["baseline"]["adjacent_areas"])
        after = sum(lowered["measured"]["adjacent_areas"])
        self.assertGreater(after / before, tip.MIN_AREA_RETENTION)

    def test_asymmetric_interior_sets_orientation_without_defining_edge_endpoints(self):
        vertices, landmarks = tip.fixture()
        vertices[:] = [[-2., 3., 4.], [2., 3., 4.], [1.25, 6., 8.], [0., 5., 4.], [.3, 2.4, 3.2]]
        origin, tangent, outward, normal = tip.local_frame(*vertices[:3])
        np.testing.assert_allclose(origin, [0., 3., 4.])
        np.testing.assert_allclose(outward, [0., -.6, -.8])
        frame = np.stack((tangent, outward, normal))
        np.testing.assert_allclose(frame @ frame.T, np.eye(3), atol=1e-14)
        self.assertAlmostEqual(tip.measure(vertices, **landmarks)["signed_protrusion"], 1.)
        vertices[3] += [1.5, -.5, .1]
        self.assertAlmostEqual(tip.measure(vertices, **landmarks)["signed_protrusion"], 1.)
        vertices[4] = [.3, 3.6, 4.8]
        self.assertAlmostEqual(tip.measure(vertices, **landmarks)["signed_protrusion"], -1.)

    def test_full_3d_rigid_transform_preserves_baseline_and_candidate_measurements(self):
        baseline, landmarks = tip.fixture()
        candidate = baseline.copy()
        candidate[landmarks["tip"]] += [.15, .75, .2]
        original = tip.compare(baseline, candidate, **landmarks)
        a, b = [vertices @ tip.ROTATION + tip.TRANSLATION for vertices in (baseline, candidate)]
        transformed = tip.compare(a, b, **landmarks)
        for key, value in original["measured"].items():
            np.testing.assert_allclose(value, transformed["measured"][key], atol=1e-13)
        self.assertEqual(original["compression_flag"], transformed["compression_flag"])
        self.assertAlmostEqual(original["protrusion_delta"], transformed["protrusion_delta"])
        unchanged = tip.run()["rigid_motion"]
        self.assertAlmostEqual(unchanged["protrusion_delta"], 0.)
        self.assertAlmostEqual(unchanged["edge_length_delta"], 0.)
        self.assertFalse(unchanged["compression_flag"])

    def test_interior_only_tilt_changes_projection_without_moving_tip(self):
        row = tip.run()["anchor_tilt"]
        self.assertEqual(row["interior_rotation_degrees"], 60)
        self.assertEqual(row["tip_motion"], 0.)
        self.assertEqual(row["edge_length_delta"], 0.)
        self.assertAlmostEqual(row["protrusion_delta"], -.75)
        self.assertAlmostEqual(abs(row["measured"]["normal_offset"]), 1.5 * np.sqrt(.75))

    def test_coincident_collinear_and_nonfinite_frames_fail_closed(self):
        left, right = [-1., 0., 0.], [1., 0., 0.]
        for anchors in ((left, left, [0., 1., 0.]), (left, right, [.25, 0., 0.]),
                        (left, right, [.25, 1e-12, 0.]), (left, right, [0., np.nan, 0.])):
            with self.subTest(anchors=anchors), self.assertRaises(tip.DegenerateFrame):
                tip.local_frame(*anchors)
        vertices, landmarks = tip.fixture()
        with self.assertRaisesRegex(tip.DegenerateFrame, "independent"):
            tip.measure(vertices, **dict(landmarks, interior=landmarks["upper"]))
        vertices[3] = vertices[4]
        with self.assertRaisesRegex(ValueError, "zero-area baseline"):
            tip.compare(vertices, vertices, **landmarks)

    def test_compare_serializes_numpy_face_indices_and_cli_requires_fresh_run(self):
        vertices, landmarks = tip.fixture()
        numpy_faces = dict(landmarks, adjacent_faces=np.asarray(landmarks["adjacent_faces"]))
        report = json.loads(json.dumps(tip.compare(vertices, vertices, **numpy_faces), allow_nan=False))
        self.assertEqual(report["adjacent_faces"][0]["vertices"], [0, 3, 4])
        with TemporaryDirectory() as parent:
            directory = Path(parent) / "new_run"
            with patch.object(sys, "argv", ["tip", "--output", str(directory)]), patch("builtins.print"):
                tip.main()
                with self.assertRaises(FileExistsError):
                    tip.main()
            payload = json.loads((directory / "screening.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["lift_tip"]["protrusion_delta"], -.75)
            self.assertEqual(payload["degenerate_frames"]["coincident_rim"]["status"], "rejected")


if __name__ == "__main__":
    unittest.main()
