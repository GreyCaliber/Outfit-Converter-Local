"""Cached P1b guard and offline attribution, no native inputs."""
import unittest
from collections import Counter, defaultdict

import numpy as np
import ActiveSetClear as asc
from tools import ws5_p1b as trial


class TestP1b(unittest.TestCase):
    def test_transition_reasons(self):
        def check(label, sd, new, after="confirmed"):
            return trial.rejection(np.array([label]), np.array([sd]), np.array([after]),
                                   np.array([new]), asc.WORSE_DEPTH)

        for label in ("clear", "suspect", "overhang"):
            self.assertEqual(check(label, 0., -.002), label + "_to_confirmed")
        self.assertIsNone(check("clear", 0., -.003, "suspect"))
        self.assertIsNone(check("confirmed", -.1, -.119))
        self.assertEqual(check("confirmed", -.1, -.121), "deepened")
        self.assertEqual(check("clear", 0., np.nan), "lost_measurement")

    def test_retries_keep_pre_asc_reference(self):
        guard = trial.Guard.__new__(trial.Guard)
        guard.cache, guard.count, guard.by_pose = {}, Counter(), defaultdict(Counter)
        guard.surface = lambda weights: None
        guard.classify = lambda pts, surf, ids: (np.array(["confirmed"]), pts[:, 2])
        pose = dict(pose_key="test", weights={})
        pre = np.array([[0., 0., -.1]])
        for z, expected in [(-.01, True), (-.11, True), (-.13, False)]:
            pts = np.array([[0., 0., z]])
            self.assertEqual(guard.allow(pose, [0], pts, pre, .02), expected)
        self.assertEqual(guard.count, {"deepened": 1})
        self.assertEqual(guard.by_pose["test"], guard.count)

    def test_offline_repair_identity(self):
        masks = np.array([[1, 1, 1, 0, 0], [0, 0, 1, 0, 1], [1, 0, 0, 1, 0]], dtype=bool)
        self.assertEqual(trial.repairs(*masks),
                         dict(pre=3, c4b_repairs=2, lost=[0], extra=[2], added=[3], prevented=[4]))

    def test_isolated_shadow(self):
        original = asc.apply_active_set_clear
        self.assertIsNot(trial.shadow(asc, None), original)
        self.assertIs(asc.apply_active_set_clear, original)
