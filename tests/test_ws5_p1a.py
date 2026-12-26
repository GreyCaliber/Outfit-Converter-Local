"""P1a isolation and scoring gates, no native assets."""
import unittest
from types import SimpleNamespace
import ActiveSetClear as asc
import numpy as np
from tools import ws5_p1a as p1


class TestFixedContext(unittest.TestCase):
    def test_c4b_reads_disk_only_offset_without_adding_a_variable(self):
        tri = np.array([[0, 1, 2]])
        body = np.array([[-4., -4., 0.], [4., -4., 0.], [0., 5., 0.]])
        v = np.array([[0., 0., .15], [1., 0., .15], [0., 1., .15]])
        sg = SimpleNamespace(verts=v, tris=tri, normals=None, binding={}, is_body=False,
                             topo={"rigid_charms": []})
        engine = SimpleNamespace(
            ref=SimpleNamespace(base_verts=body, base_tri_arr=tri, body_eval_deltas={}),
            _get_cleav_knot_mask=lambda *_: None, _get_cleav_ribbon_mask=lambda *_: None,
            _get_cleav_bridge_components=lambda *_: (None, []), _get_tube_couples=lambda *_: None)
        fields = {"Primary": np.zeros_like(v)}
        disk = {"VanillaSSELo": np.tile([0., 0., .6], (3, 1))}
        poses = [{"name": "WinterOnBustier", "weights": {"Primary": 2., "VanillaSSELo": -.5}}]

        def stack(d, w, like):
            return sum((w[k] * val for k, val in d.items()), np.zeros_like(like))

        augmented, _ = p1.context_stack(stack, fields, disk, set(fields))
        for fn, expected in ((stack, 0.), (augmented, .09)):
            out, _ = asc.apply_active_set_clear(engine, sg, fields, set(fields), poses, fn, trial="C4b")
            self.assertEqual(set(out), {"Primary"})
            np.testing.assert_allclose(out["Primary"][:, 2], expected, atol=1e-6)
        np.testing.assert_array_equal(disk["VanillaSSELo"][:, 2], [.6]*3)

    def test_only_garment_stack_augmented(self):
        garment = {"move": np.ones((2,3)), "present": np.ones((2,3))*3}
        disk = {"move": np.full((2,3), 10.), "present": np.full((2,3), 20.),
                "fixed": np.full((2,3), -4.)}
        editable = {"move"}
        def stack(d, weights, like):
            if "fixed" in d:
                self.assertFalse(d["fixed"].flags.writeable)
            return sum(d[s]*w for s,w in weights.items() if s in d)
        evaluate, names = p1.context_stack(stack, garment, disk, editable)
        weights = dict(move=2., present=-.5, fixed=-1.25)
        self.assertEqual(names, ["fixed"])
        np.testing.assert_array_equal(evaluate(garment, weights, None), np.full((2,3),5.5))
        np.testing.assert_array_equal(evaluate(dict(garment), weights, None), np.full((2,3),.5))
        self.assertEqual(set(garment), {"move","present"})
        self.assertEqual(editable, {"move"})
        self.assertTrue(disk["fixed"].flags.writeable)

    def test_editable_collision_stops(self):
        with self.assertRaisesRegex(ValueError, "editable"):
            p1.context_stack(None, {}, {"x": np.zeros((1,3))}, {"x"})

    def test_control_mismatch_stops(self):
        baseline = {"Plus": {"grow": .1, "body_poke": 1}}
        with self.assertRaisesRegex(ValueError, "grow"):
            p1.verify_scores(baseline, {"Plus": {"grow": .10001, "body_poke": 1}})
