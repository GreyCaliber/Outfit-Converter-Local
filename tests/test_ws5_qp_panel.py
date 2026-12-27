"""Guard the frozen P0 screen against accidental changes to B1 math."""
import inspect
import unittest

import numpy as np

from tools import ws5_qp_b1 as b1
from tools import ws5_qp_panel as panel


class TestPanel(unittest.TestCase):
    def test_frozen_loop(self):
        original = inspect.getsource(b1.solve).replace(
            'require(sg.applied_xf is None and len(v) == 2610, "B1 identity-transform capture required")',
            'xf = sg.applied_xf')
        original = original.replace('sparse(base)', 'sparse(base, xf)').replace(
            'sparse(raw)', 'sparse(raw, xf, ids)')
        self.assertEqual(inspect.getsource(panel.solve), original)
        for name in ("basis", "proposal", "backtrack", "dual", "measure", "patches"):
            self.assertIs(getattr(panel, name), getattr(b1, name))

    def test_caps(self):
        self.assertEqual(panel.CONFIGS, {"L5": (np.float32(.15), .25),
                                         "L7": (np.float32(.15), .50), "L8": (.50, .50)})
        for level in ("L5", "L7"):
            self.assertIsInstance(panel.CONFIGS[level][0], np.float32)
