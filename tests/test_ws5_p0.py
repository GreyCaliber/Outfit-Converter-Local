import unittest
from types import SimpleNamespace
from unittest.mock import patch
import sys
import numpy as np
from bench import Metrics
from tools import ws5_p0 as p0, ws5_regional, ws5_replay_cache as cache


class P0Test(unittest.TestCase):
    def test_stale_trial_even_for_stress_replay(self):
        with self.assertRaisesRegex(ValueError, "ASC configuration"):
            cache.check_dependencies({"asc": {"trial":"C4b"}}, {"asc": {"trial":"C4c"}},
                                     allow_stress_replay=True)

    def test_fixed_and_replay_bytes(self):
        initial = {"a":np.array([0.], dtype=np.float32)}
        alt = {"a":np.array([-0.], dtype=np.float32)}
        with self.assertRaisesRegex(ValueError, "Protected"):
            p0.check_fields(initial, alt, alt, {"a"})
        with self.assertRaisesRegex(ValueError, "Replay"):
            p0.check_fields(initial, initial, alt, set())

    def test_vertex_status_matches_configured_epsilon(self):
        v = np.array([[-1.,-1.,0.],[1.,-1.,0.],[0.,1.,0.]])
        body = Metrics.prepare_body_surface(v, [[0,1,2]])
        pts = np.zeros((4,3))
        pts[:,2] = [-.0005, -.02, -.03, -.03]
        oracle = dict(vert_ok=np.array([True,True,True,False]), rest_body_z=np.array([0.,0.,10.,0.]))
        kw = dict(eps=.001, exclude_overhang=True, overhang_dz=8.)
        a = p0.labels(Metrics,pts,body,body,oracle,kw,1)
        self.assertEqual([v["status"] for v in a], ["clear","confirmed","overhang","excluded"])
        moved = p0.transitions(a, [a[1],a[0],*a[2:]])
        self.assertEqual(moved["net"],0)
        self.assertEqual(moved["added"][0]["vid"],0)
        self.assertEqual(moved["resolved"][0]["vid"],1)
        with self.assertRaises(ValueError):
            p0.labels(Metrics,pts,body,body,oracle,kw,2)

    def test_overhang_uses_rest_height_of_posed_hit(self):
        tri = np.array([[0, 1, 2]])
        v = np.array([[-2., -2., 0.], [2., -2., 0.], [0., 2., 0.]])
        rest_body = Metrics.prepare_body_surface(v, tri)
        body = Metrics.prepare_body_surface(v + [0., 0., 10.], tri)
        rest = v * .5 + [0., 0., .1]
        posed = rest + [0., 0., 9.88]
        oracle = Metrics.build_rest_oracle(rest, tri, rest_body)
        kw = dict(eps=.001, exclude_overhang=True, overhang_dz=8.)
        score = Metrics.score_shape_pose(rest, posed, tri, body, oracle,
                                         rest_body_surf=rest_body, **kw)
        self.assertEqual((score.pen_confirmed, score.pen_overhang), (3, 0))
        result = p0.labels(Metrics, posed, body, rest_body, oracle, kw, score.pen_confirmed)
        self.assertEqual([r["status"] for r in result], ["confirmed"] * 3)

    def test_face_witness_and_panel(self):
        tris = np.array([[0,1,2]])
        body = Metrics.prepare_body_surface([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]],tris)
        rest = np.array([[-2.,-2.,.2],[4.,-2.,.2],[-2.,4.,.2]])
        panel = [dict(pose_key=k,weights={}) for k in ["PlusOnBaphometExact@1",*map(str,range(26))]]
        def scorer(items,pack,stress_poses,zaps_mode):
            s_name, zap_state = "T1-strap", "active"
            poses = {g["name"]+"@1":rest-[0.,0.,.4] for g in stress_poses}
            scores,_ = Metrics.score_shape_across_poses(
                rest,tris,poses,body,dict.fromkeys(poses,body),eps_rest=.05,eps=.001,
                contact_r=4.,float_margin=1.5,overhang_dz=8.,exclude_overhang=True,
                outer_cloth_verts=None,orig_posed_by_pose=dict.fromkeys(poses,rest))
            return [dict(per_pose=[dict(pose_key=s.pose_key) for s in scores])],{}
        bench = SimpleNamespace(Metrics=Metrics,score_osp_list=scorer)
        with patch.dict(sys.modules,ws5_regional=ws5_regional),patch.object(p0,"FACES", [(0,1,2)]):
            scores, detail = p0.score(bench,{},{},"T1-strap",panel,True)
        self.assertEqual(len(scores),27)
        face = detail["PlusOnBaphometExact@1"][0]
        self.assertEqual(face["hits"],3)
        self.assertAlmostEqual(face["peak_poke_depth"],.2)
        self.assertAlmostEqual(face["centroid_sd"],-.2)
