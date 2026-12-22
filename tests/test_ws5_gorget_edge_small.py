from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
import ws5_gorget_edge_small as small
import ws5_gorget_restoration as restoration


class SmallFaceTests(unittest.TestCase):
    def test_small_faces_only_extend_local_energy_with_strict_panel_area_floor(self):
        # One old eligible incident face, one qualifying small incident face,
        # one excluded by a trim-pose tie, one by a rest tie, and one outside the patch.
        areas = [1., .001, .001, small.MIN_AREA, .001]
        rest = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 2. * area, 0.]] for area in areas]).reshape(-1, 3)
        tris = np.arange(len(rest)).reshape(-1, 3)
        trim = rest.copy()
        trim[8, 1] = 2. * small.MIN_AREA
        trim[2, 1] = small.MIN_AREA  # Keep the already-eligible local face.
        scorer = SimpleNamespace(rest=rest, tris=tris, probe=SimpleNamespace(Metrics=Metrics),
                                 valid=Metrics.tri_areas(rest, tris) > Metrics.TRI_MIN_AREA)
        patch = np.arange(len(rest)) < 12
        masks = dict(fold=np.zeros(5, bool), smear=np.zeros(5, bool), crush=np.zeros(5, bool),
                     spike=np.zeros(len(rest), bool))
        second_masks = dict(masks, smear=np.array([True, False, False, False, False]))
        baseline = dict(first=dict(masks=masks), second=dict(masks=second_masks))
        report = {}
        old, clean = restoration.energy_models(scorer, [rest, trim], baseline, patch, {})
        new, kept = restoration.energy_models(scorer, [rest, trim], baseline, patch, report,
                                              small.include_small_faces)
        np.testing.assert_array_equal(old.tris, tris[[0]])
        np.testing.assert_array_equal(new.tris, tris[[0, 1]])
        for original, after in zip(clean, kept, strict=True):
            for name in ("tris", "area", "inverse", "hinges"):
                np.testing.assert_array_equal(getattr(original, name), getattr(after, name))
        audit = report["local_energy_faces"]
        self.assertEqual(audit["original_count"], 1)
        self.assertEqual(audit["added_face_ids"], [1])
        self.assertEqual(audit["added_count"], 1)


if __name__ == "__main__":
    unittest.main()
