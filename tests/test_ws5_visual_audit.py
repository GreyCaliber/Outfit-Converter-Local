import unittest
from types import SimpleNamespace
import numpy as np
from tools.ws5_visual_audit import vertex_audit, shape_audit
from bench import Metrics


class TestVisualAudit(unittest.TestCase):
    def test_disjoint_raw_categories(self):
        q=dict(confirmed=np.array([True,True,True,False]),
               suspect=np.array([False,False,False,True]),
               signed_dist=np.array([-.3,-.4,-.5,-.1]))
        oracle=dict(vert_ok=np.array([False,True,True,True]),rest_body_z=np.zeros(4))
        a=vertex_audit(q,oracle,np.array([10.,10.,0.,0.]),.06,8.)
        self.assertEqual(a["raw_confirmed"],3)
        self.assertEqual(a["rest_excluded"],1)
        self.assertEqual(a["overhang_excluded"],1)
        self.assertEqual(a["eligible"],1)
        self.assertEqual(a["worst_excluded_ids"],[1,0])

    def test_shape_audit_does_not_mutate_oracle(self):
        v=np.array([[0.,0.,0.],[2.,0.,0.],[0.,2.,0.]])
        t=np.array([[0,1,2]])
        body=Metrics.prepare_body_surface(v,t)
        sg=SimpleNamespace(verts=v+.1,tris=t)
        seen=[]
        def judge(sg,posed,surf,rest,oracle,scoring,name):
            seen.append((oracle["vert_ok"].copy(),scoring.get("exclude_overhang")))
            return dict(pen_confirmed=0,pen_tris=0,body_poke=0)
        a=shape_audit(sg,{},[dict(pose_key="test",weights={})],body,{"test":body},
            {"exclude_overhang":True},Metrics,lambda *args:np.zeros_like(v),judge)
        self.assertEqual(len(seen),3)
        self.assertTrue(seen[0][1])
        self.assertFalse(seen[1][1])
        self.assertTrue(seen[2][0].all())
        self.assertEqual(a["visual_audit"]["test"]["z_motion"]["upper_median"],0.)
