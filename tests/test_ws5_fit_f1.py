"""F1 alters only added outward displacement in the final feather pass."""

import unittest

import numpy as np

from tools.ws5_fit_f1 import soften


class TestFit(unittest.TestCase):
    def test_slack_taper(self):
        start = np.tile(np.array([1, 2, 3], np.float32), (5, 1))
        after = start + np.array([1, -1, 2], np.float32)
        n = np.tile(np.array([0, 0, 1], np.float32), (5, 1))
        mask = np.array([True, True, True, True, False])
        out, removed = soften(
            start, after, n, np.array([-0.2, 0.0, 0.25, 0.75, 2.0]), mask
        )
        np.testing.assert_array_equal(removed, [0, 0, 0.5, 1, 0])
        np.testing.assert_array_equal(out[:, :2], after[:, :2])
        np.testing.assert_array_equal(out[:, 2], [5, 5, 4.5, 4, 5])
        self.assertEqual(out.dtype, after.dtype)

    def test_inward_and_tangential_unchanged(self):
        start = np.array([[3, 0, 1], [2, 1, 1]], np.float32)
        after = np.array([[2, 1, 1], [2, 10, 0]], np.float32)
        out, removed = soften(
            start, after, np.array([[1, 0, 0]] * 2), np.ones(2), np.ones(2, bool)
        )
        np.testing.assert_array_equal(out, after)
        np.testing.assert_array_equal(removed, [0, 0])
