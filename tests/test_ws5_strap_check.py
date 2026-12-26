import unittest
from types import SimpleNamespace
import numpy as np
from bench import Metrics
from tools import ws5_strap_check as strap


class StrapCheckTests(unittest.TestCase):
    def test_overlapping_witnesses(self):
        faces = np.array([[14,2,3],[4,5,6],[14,2,3],[4,5,6]])
        result = strap.attribution(faces, np.array([1,1,2,3]), [14], 3)
        self.assertEqual(result["touching"], [1,2])
        self.assertEqual(result["exclusive"], [2])
        with self.assertRaises(RuntimeError):
            strap.attribution(faces, np.array([1,1,2,3]), [14], 4)

    def test_only_strap_both_rounds_and_restore(self):
        m = SimpleNamespace(STRESS_SMOOTH_HOPS=4, STRESS_SMOOTH_ITERS=6, STRESS_SMOOTH_FACTOR=.45)
        observed = []
        def stress(*args):
            observed.append((m.STRESS_SMOOTH_HOPS, m.STRESS_SMOOTH_ITERS, m.STRESS_SMOOTH_FACTOR))
        def main(**kwargs):
            sset_name = "test"
            for t_name in ("other", strap.TARGET, strap.TARGET, "other"):
                conv.run_stress_rounds(None, SimpleNamespace(verts=range(91)))
        conv = SimpleNamespace(run_stress_rounds=stress, main=main, PARALLEL_WORKERS=4)
        b = SimpleNamespace(Converter=conv, MorphEngine=m)
        self.assertEqual(strap.convert(b, dict(orig_osp="x", orig_mod="y"), "test", "output", True), 2)
        self.assertEqual(observed, [(4,6,.45),(3,3,.35),(3,3,.35),(4,6,.45)])
        self.assertEqual(conv.PARALLEL_WORKERS, 4)
        self.assertIs(conv.run_stress_rounds, stress)

    def test_numeric_panel_matches_judge(self):
        import sys
        from unittest.mock import patch
        from tools import ws5_regional
        tris = np.array([[0,1,2]])
        body = Metrics.prepare_body_surface(np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]]), tris)
        rest = np.tile([0.,0.,.2], (91,1))
        rest[:3,:2] = [[-2,-2],[4,-2],[-2,4]]
        def scorer(items, pack, stress_poses, zaps_mode):
            s_name = strap.TARGET
            pts = {g["name"]+"@1": rest - [0.,0.,.4] for g in stress_poses}
            scores, _ = Metrics.score_shape_across_poses(
                rest, tris, pts, body, dict.fromkeys(pts,body), eps_rest=.05,
                orig_posed_by_pose=dict.fromkeys(pts,rest), outer_cloth_verts=None,
                eps=.001, exclude_overhang=True, overhang_dz=8.)
            return [dict(per_pose=[dict(pose_key=s.pose_key) for s in scores])], None
        b = SimpleNamespace(Metrics=Metrics, score_osp_list=scorer)
        panel = [dict(pose_key=k,weights={}) for k in [strap.PLUS,"PlusOnBaphomet@1",*map(str, range(25))]]
        with patch.dict(sys.modules, ws5_regional=ws5_regional):
            result = strap.score_panel(b, {}, {}, panel, [0])
        self.assertEqual(result["plus"]["exclusive"], [0,1,2])
        self.assertEqual(result["plus"], result["full_plus"])
