import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ws5_native_endpoint as e


class TestNativeEndpoint(unittest.TestCase):
    def test_serialized_drift_reverts_whole_group_only_at_affected_scale(self):
        def sparse(d):
            ids=np.flatnonzero(np.linalg.norm(d,axis=1)>1e-5)
            return ids,d[ids].astype(np.float32)
        def dense(n,ids,d):
            result=np.zeros((n,3),np.float32)
            result[ids]=d
            return result
        def stack(fields,w,v):
            return sum(fields[s]*a for s,a in w.items())
        morph=SimpleNamespace(stack_weighted_deltas=stack,
            apply_xf_deltas=lambda d,xf,invert=False:d,
            sparse_osd_from_dense=sparse,dense_delta_from_osd_block=dense)
        v=np.zeros((3,3),np.float32)
        disk={"a":v.copy(),"b":v.copy(),"fixed":v.copy()}
        disk["a"][1:,0]=.1
        disk["b"][:,0]=.1
        x=np.zeros((2,3,3))
        x[0,:,0]=[9e-6,9e-6,.05]
        x[1]=-x[0]
        names=["a","b"]
        groups=np.array([0,0,2])
        bases=[{"a":1.,"b":1.},{"a":3.,"b":3.}]
        # Sparse serialization drops only a[0]. Only the second base at
        # full scale exceeds tolerance, though both vertices must roll back.
        for scale in (1.,.5):
            trial=e.serialized_trial(disk,names,x,scale,None,morph)
            repaired,report=e.repair_serialized_drift(disk,trial,names,x,scale,None,morph,groups,bases,v)
            if scale==1.:
                self.assertEqual(report["offending_vertices"],1)
                self.assertEqual(report["reverted_groups"],1)
                self.assertEqual(report["reverted_vertices"],2)
                for s in names:
                    np.testing.assert_array_equal(repaired[s][:2],disk[s][:2])
                    np.testing.assert_array_equal(repaired[s][2],trial[s][2])
            else:
                self.assertEqual(report["reverted_groups"],0)
                self.assertIs(repaired,trial)
            for w in bases:
                self.assertLessEqual(np.linalg.norm(stack(repaired,w,v)-stack(disk,w,v),axis=1).max(),2e-5)
            np.testing.assert_array_equal(repaired["fixed"],v)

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
