from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
import ws5_gorget_tip_protrusion as diagnostic


class GorgetTipDiagnosticTests(unittest.TestCase):
    def test_outline_uses_lower_crossings_and_vertical_segments(self):
        vertices = np.array([[0., 0., 2.], [2., 0., 0.], [1., 1., -1.], [1., 1., -3.]])
        edges = np.array([0, 2]), np.array([1, 3])
        self.assertEqual(diagnostic.lower_outline(vertices, edges, [-.1, 0., .5, 1., 1.5, 2., 2.1]),
                         [None, 2., 1.5, -3., .5, 0., None])

    def test_exact_group_reconstruction_and_fixed_support(self):
        shape = (1810, 3)
        disk = dict(edit=np.ones(shape), fixed=np.zeros(shape))
        trim = dict(disk)
        decoded = dict(disk, edit=disk["edit"].copy())
        groups = [np.array(group) for group in diagnostic.TIP_GROUPS.values()]
        for index, group in enumerate(groups, 1):
            decoded["edit"][group, 2] += index * .125
        empty = np.zeros(shape[0], bool)
        variants = diagnostic.reconstruct(trim, decoded, ["edit"], groups, empty, empty, disk)
        for endpoint, group in diagnostic.TIP_GROUPS.items():
            isolated = variants[f"group_{endpoint}"]
            changed = np.flatnonzero(np.any(isolated["edit"] != trim["edit"], axis=1))
            np.testing.assert_array_equal(changed, group)
            np.testing.assert_array_equal(isolated["edit"][list(group)], decoded["edit"][list(group)])
            self.assertIs(isolated["fixed"], trim["fixed"])
        decoded["edit"][531, 2] += .125
        with self.assertRaisesRegex(ValueError, "exactly the two"):
            diagnostic.reconstruct(trim, decoded, ["edit"], groups, empty, empty, disk)

    def test_anchor_conflicts_and_degeneracy_are_reported(self):
        vertices = np.zeros((1810, 3))
        vertices[531], vertices[533], vertices[532] = [-1., 0., 0.], [1., 0., 0.], [0., 0., -1.]
        vertices[1804], vertices[717], vertices[1503] = [0., 0., 1.], [0., 0., -1.], [.5, 0., 0.]
        vertices[1317] = [0., 0., 1.]
        tris = np.array([[531, 532, 533]])
        moved = vertices.copy()
        moved[532, 2] = -.5
        report = diagnostic.measure_pose(dict(trim=vertices, both=moved), Metrics.unique_edges(tris), tris,
                                         Metrics.tri_areas, outline=True)["both"]
        self.assertEqual(report["frames"][1804]["signed_protrusion_delta"], -.5)
        self.assertEqual(report["frames"][717]["signed_protrusion_delta"], .5)
        self.assertEqual(report["frames"][1503]["status"], "degenerate")
        self.assertEqual(report["frames"][1804]["rim_line_distance_delta"], -.5)
        self.assertEqual(report["face_area_retention"], [.5])
        self.assertTrue(report["anchor_conflict"])
        self.assertTrue(report["outline_conflict"])
        self.assertEqual(report["outline"]["comparable_samples"], 201)
        moved[1804, 1] += .01
        with self.assertRaisesRegex(ValueError, "Fixed landmark drift"):
            diagnostic.measure_pose(dict(trim=vertices, both=moved), Metrics.unique_edges(tris), tris,
                                    Metrics.tri_areas)

    def test_anchor_topology_verifies_connectivity_and_reports_hops(self):
        vertices = [diagnostic.TIP, *diagnostic.RIM, *diagnostic.ANCHORS, diagnostic.UPPER]
        edges = np.array(vertices[:-1]), np.array(vertices[1:])
        info = diagnostic.anchor_topology(edges, 1810)
        self.assertEqual(info[diagnostic.UPPER]["hops_from_tip"], 6)
        self.assertEqual(info[diagnostic.TIP]["neighbors"], [531])
        with self.assertRaisesRegex(ValueError, "connected"):
            diagnostic.anchor_topology(tuple(e[:-1] for e in edges), 1810)


if __name__ == "__main__":
    unittest.main()
