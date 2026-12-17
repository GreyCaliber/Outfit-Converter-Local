import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ws5_native_endpoint as e


class TestNativeEndpoint(unittest.TestCase):
    def test_joint_projection_preserves_nullspace_and_locks(self):
        rng=np.random.default_rng(2)
        raw=rng.normal(0,.2,(5,4,3))
        W=np.column_stack((np.eye(4),np.zeros(4)))
        desired=np.einsum("ks,svc->kvc",W,raw)
        desired[:2]=0
        groups=np.array([0,0,2,3])
        caps=np.array([.1,.1,0.,1.])
        edges=np.array([[0,1],[1,2],[2,3]])
        mid=dict(slider=(np.full((5,4),-10.),np.full((5,4),10.)),
                 pose=(np.full((4,4),-10.),np.full((4,4),10.)))
        x,r=e.project_corrections(raw,W,desired,groups,caps,edges,W,mid,smooth_steps=0)
        self.assertEqual(r["status"],"projected")
        np.testing.assert_allclose(x[:,0],x[:,1])
        np.testing.assert_array_equal(x[:,2],0.)
        np.testing.assert_allclose(x[4,3],raw[4,3])
        self.assertLessEqual(np.linalg.norm(x[:,0],axis=1).max(),.100000001)
        np.testing.assert_allclose(np.einsum("ks,svc->kvc",W,x)[:2],0.,atol=1e-10)

    def test_one_sided_midline(self):
        raw=np.zeros((4,2,3)); raw[2,:,0]=1.
        W=np.eye(4)
        desired=raw.copy()
        mid=dict(slider=(np.full((4,2),-10.),np.full((4,2),10.)),
                 pose=(np.full((4,2),-10.),np.full((4,2),.25)))
        x,r=e.project_corrections(raw,W,desired,np.array([0,0]),np.ones(2)*2,
            np.array([[0,1]]),W,mid)
        np.testing.assert_allclose(x[2,:,0],.25)

    def test_dense_grid_uses_worst_pose(self):
        v=np.array([[0.,0,0],[1,0,0],[0,1,0]])
        t=np.array([[0,1,2]])
        a,b=e.dense_grid(v,t,[v])
        x,y=e.dense_grid(v,t,[v,v*4.])
        self.assertGreater(len(x),len(a))
        np.testing.assert_allclose(y.sum(axis=1),1.)
        np.testing.assert_array_equal(x[:3,0],np.arange(3))

    def test_native_rest_tucked_protects_whole_coupled_group(self):
        v=np.array([[0.,0,0],[1,0,0],[0,1,0],[1,1,0]])
        t=np.array([[0,1,2],[1,2,3]])
        ref=SimpleNamespace(base_verts=v,base_tri_arr=t,base_normals=None)
        body=SimpleNamespace(base_verts=v+1.,base_tri_arr=t,base_normals=None)
        def prep(v,t,n): return v
        def query(p,s):
            sd=np.ones(len(p))
            if s[0,0]==1.: sd[0]=-.1  # only native rest vertex 0 tucked
            return {"signed_dist":sd}
        metrics=SimpleNamespace(prepare_body_surface=prep,query_signed_distance=query)
        fixed,report=e.protect_support(v,t,[v],np.array([0,1,2,0]),ref,body,metrics,1000)
        np.testing.assert_array_equal(fixed,[True,False,False,True])
        self.assertEqual(report["native_tucked_rows"],1)


if __name__=="__main__":
    unittest.main()
