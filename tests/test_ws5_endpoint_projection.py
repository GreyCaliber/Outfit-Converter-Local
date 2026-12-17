import unittest
import numpy as np
from tools.ws5_upstream import endpoint_projection


class TestEndpointProjection(unittest.TestCase):
    def fixture(self):
        W=np.array([[1.,0.,0.,0.],[0.,1.,0.,0.],
                    [1.,0.,1.,0.],[0.,1.,0.,1.]])
        desired=np.zeros((4,4,3))
        desired[2,:,0]=[2.,4.,1.,1.]
        desired[3,:,1]=[1.,1.,2.,1.]
        groups=np.array([0,0,2,3])
        cap=np.array([1.,1.,0.,2.])
        lo=np.full((4,4),-np.inf)
        hi=np.full((4,4),np.inf)
        hi[2,0]=.25
        model=dict(slider=(lo,hi),pose=(lo,hi))
        return W,desired,groups,cap,W,model

    def test_fit_respects_constraints_and_cancellation(self):
        W,desired,groups,cap,guards,model=self.fixture()
        x,audit=endpoint_projection(W,desired,groups,cap,guards,model)
        self.assertEqual(audit["rank"],4)
        self.assertEqual(audit["status"],"projected")
        np.testing.assert_allclose(np.einsum("ks,svc->kvc",W,x)[:2],0.,atol=1e-9)
        np.testing.assert_allclose(x[:,0],x[:,1],atol=1e-12)
        self.assertTrue(np.all(x[:,2]==0.))
        self.assertLessEqual(np.linalg.norm(x,axis=2).max(),2.)
        self.assertLessEqual(x[2,0,0],.25)
        self.assertGreater(x[2,0,0],0.)
        self.assertAlmostEqual(x[2,3,0],1.)
        self.assertGreater(audit["endpoint_fit"][0]["residual_norm"],0.)

    def test_rank_loss_refused(self):
        W,desired,groups,cap,guards,model=self.fixture()
        W[3]=W[2]
        x,audit=endpoint_projection(W,desired,groups,cap,guards,model)
        self.assertIsNone(x)
        self.assertEqual(audit["status"],"rank_deficient")

    def test_signed_shared_weights_base_zero(self):
        W,desired,groups,cap,guards,model=self.fixture()
        W[0]=[1.,-1.,0.,0.]
        W[1]=[0.,1.,1.,0.]
        W[2]=[2.,-1.,0.,1.]
        W[3]=[0.,1.,2.,1.]
        model=dict(slider=(np.full((4,4),-np.inf),np.full((4,4),np.inf)),
                   pose=(np.full((4,4),-np.inf),np.full((4,4),np.inf)))
        x,audit=endpoint_projection(W,desired,groups,cap,W,model)
        self.assertIsNotNone(x)
        self.assertLess(audit["base_linear_max_abs"],1e-7)
        self.assertTrue(np.all(np.linalg.norm(x,axis=2)<=cap+1e-8))
