import unittest
import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import ws5_surface_audit as a


class TestSurfaceAudit(unittest.TestCase):
    def setUp(self):
        self.v=np.array([[-1.,0,-1],[1,0,-1],[1,0,1],[-1,0,1]])
        self.t=np.array([[0,1,2],[0,2,3]])
        self.x,self.z=a.grid_for([self.v])

    def test_projected_area_and_depth(self):
        body=self.v+[0,1,0]
        d,idx=a.raster_depth(self.v,self.t,self.x,self.z)
        self.assertEqual(int((idx>=0).sum()),100)
        np.testing.assert_allclose(d[idx>=0],0.)
        front,hidden,delta=a.visibility(a.raster_depth(body,self.t,self.x,self.z),
            (d,idx),np.ones(2,dtype=bool),.06)
        row=a.region_summary(front,hidden,delta,self.x,self.z,np.ones_like(front),.2)
        self.assertEqual(row["hidden_area"],4.)
        self.assertEqual(row["largest_hidden_patch"],4.)
        self.assertEqual(row["max_occlusion_depth"],1.)

    def test_overlapping_triangles_choose_top_depth(self):
        v=np.vstack((self.v,self.v+[0,2,0]))
        t=np.vstack((self.t,self.t+4))
        d,idx=a.raster_depth(v,t,self.x,self.z)
        self.assertTrue(np.all(idx[idx>=0]>=2))
        np.testing.assert_allclose(d[idx>=0],2.)

    def test_back_material_not_counted(self):
        cloth=a.raster_depth(self.v,self.t,self.x,self.z)
        body=a.raster_depth(self.v+[0,1,0],self.t,self.x,self.z)
        front,hidden,_=a.visibility(body,cloth,np.zeros(2,dtype=bool),.06)
        self.assertFalse(front.any())
        self.assertFalse(hidden.any())

    def test_audit_tracks_coverage_not_just_occlusion(self):
        sg=SimpleNamespace(verts=self.v,tris=self.t)
        ref=SimpleNamespace(base_verts=self.v+[0,1,0],base_tri_arr=self.t,body_eval_deltas={})
        engine=SimpleNamespace(ref=ref)
        stages={"h9b":{},"fixed":{"s":np.tile([0.,2.,0.],(4,1))},
                "moved_away":{"s":np.tile([3.,0.,0.],(4,1))}}
        def stack(fields,w,v):
            return fields.get("s",np.zeros_like(v))*w.get("s",0)
        r=a.audit(engine,sg,stages,[dict(pose_key="pose",weights={"s":1})],stack)["visibility"]["pose"]
        self.assertEqual(r["h9b"]["center"]["hidden_area"],4.)
        self.assertEqual(r["fixed"]["center_baseline_hidden_now_clear"],4.)
        self.assertEqual(r["moved_away"]["center_baseline_hidden_now_clear"],0.)
        self.assertEqual(r["moved_away"]["center_baseline_footprint_lost"],4.)


if __name__=="__main__":
    unittest.main()
