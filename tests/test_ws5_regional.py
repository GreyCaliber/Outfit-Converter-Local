"""Synthetic tests for the optional WS5 regional hard-tangent probe."""
import unittest
import numpy as np
from tools.ws5_regional import local_trial


class TestRegional(unittest.TestCase):
    def fixture(self, *, locked=False):
        # Two disconnected patches; only first contains eligible violations.
        verts = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],
                          [5.,0.,0.],[6.,0.,0.],[5.,1.,0.]])
        tris = np.array([[0,1,2],[3,4,5]])
        group = np.arange(6)
        cap = np.ones(6)
        cap[2] = 0.  # protected/fixed
        if locked:
            cap[:3] = 0.
        # Repeated and signed weight rows with rank two.
        weights = np.array([[1.,0.,1.],[1.,-1.,0.],[2.,-1.,1.]])
        idx = np.repeat(np.arange(6)[:,None],3,axis=1)
        bary = np.tile([1.,0.,0.],(6,1))
        normals = np.tile([0.,0.,1.],(6,1))
        sd = np.array([-.15,-.1,-.1,.1,.1,-.2])
        confirmed = sd < 0.
        keep = np.array([True,True,True,True,True,False])
        tuck = np.array([False,False,True,False,False,False])
        rows = [(idx,bary,normals,.05-sd) for _ in weights]
        baseline = [dict(sd=sd,confirmed=confirmed,posed=verts) for _ in weights]
        lo = np.full((3,6),-np.inf)
        hi = np.full((3,6),np.inf)
        midline = dict(slider=(lo,hi),pose=(lo,hi))
        return (verts,tris,rows,weights,(group,cap,np.zeros(6,bool)),
                [keep]*3,[tuck]*3,baseline,midline)

    def test_signed_rank_reduced_progress_and_isolation(self):
        args = self.fixture()
        x,audit = local_trial(*args,pose_weights=np.ones(3))
        self.assertEqual(audit["status"],"candidate")
        self.assertEqual(audit["rank"],2)
        self.assertGreater(audit["progress"],.01)
        self.assertLessEqual(audit["max_linear_violation"],1e-6)
        self.assertTrue(np.all(x[:,2:] == 0))
        self.assertLessEqual(np.linalg.norm(x,axis=2).max(),1.)
        # Nullspace component is absent.
        w = args[3]
        self.assertTrue(np.allclose(x,np.einsum("st,tvc->svc",np.linalg.pinv(w)@w,x)))
        self.assertTrue(np.all(np.einsum("ps,svc->pvc",w,x)[:,:2,2]>=-1e-6))

    def test_locked_residual_returns_zero(self):
        x,audit = local_trial(*self.fixture(locked=True),pose_weights=np.ones(3))
        self.assertEqual(audit["status"],"no_movable_residual")
        self.assertFalse(np.any(x))

    def test_group_coupling_and_determinism(self):
        args = list(self.fixture())
        group,cap,yz = args[4]
        # Couple vertex 0 to the otherwise disconnected vertex 3.
        group[3] = 0
        x,audit = local_trial(*args,pose_weights=np.ones(3))
        self.assertEqual(audit["status"],"candidate")
        self.assertTrue(np.array_equal(x[:,0],x[:,3]))
        self.assertGreater(np.linalg.norm(x[:,0]),0.)
        y,other = local_trial(*args,pose_weights=np.ones(3))
        self.assertEqual(audit["seed_group"],other["seed_group"])
        np.testing.assert_allclose(x,y,atol=1e-9,rtol=0.)

    def test_no_movable_tucked_support_allowed(self):
        args = list(self.fixture())
        args[4][1][2]=1.
        with self.assertRaisesRegex(ValueError,"tucked support"):
            local_trial(*args,pose_weights=np.ones(3))

if __name__ == "__main__":
    unittest.main()
