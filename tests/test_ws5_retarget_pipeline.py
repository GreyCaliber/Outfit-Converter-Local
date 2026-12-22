import sys
from pathlib import Path
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from ws5_retarget_pipeline import contact_buckets, contact_gate, severity_rejections


class TrialGates(unittest.TestCase):
    def test_blocker_buckets_are_mutually_exclusive(self):
        row = contact_buckets(np.ones(4, bool), np.array([1, 0, 0, 0], bool),
                              np.array([1, 1, 0, 0], bool), np.array([0, 0, 0, 1], bool))
        self.assertEqual(row, dict(floor=1, locked=1, unsupported=1, pose_active=1, total=4))

    def test_input_blockers_do_not_count_as_progress(self):
        def row(locked, pose_active):
            bucket = dict(floor=0, locked=locked, unsupported=2, pose_active=pose_active)
            return dict(confirmed=bucket, triangles=bucket, body_poke=1, spikes=0)

        self.assertEqual(contact_gate({"p": dict(h9b=row(3, 2), candidate=row(2, 2))}), (False, 0))
        self.assertEqual(contact_gate({"p": dict(h9b=row(3, 2), candidate=row(3, 1))}), (False, 2))
        self.assertEqual(contact_gate({"p": dict(h9b=row(3, 2), candidate=row(4, 1))}), (True, 2))

    def test_severity_thresholds_apply_to_small_faces_and_existing_floats(self):
        review = dict(face_tiers={"small": dict(worst_anisotropy_jumps=[dict(delta=1.)])},
                      eligible_float_excess=dict(worst_increases=[dict(delta=.1, before=2.)]))
        self.assertEqual(severity_rejections(review), [])
        review["face_tiers"]["small"]["worst_anisotropy_jumps"][0]["delta"] = 1.01
        review["eligible_float_excess"]["worst_increases"][0]["delta"] = .11
        self.assertEqual(len(severity_rejections(review)), 2)
