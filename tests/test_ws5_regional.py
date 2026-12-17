"""Synthetic tests for the optional WS5 regional hard-tangent probe."""
import unittest
import numpy as np
from tools.ws5_regional import local_trial,normal_dot_gradient,fold_guard_rows,repair_seeds,collect_body_poke_witnesses,reverse_gain_selection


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

    def test_edge_repair_without_collision_seed(self):
        from tools.ws5_regional import distortion_seeds
        args = list(self.fixture())
        verts,tris,rows,weights,model,keep,tuck,baseline,midline = args
        posed = verts.copy()
        posed[4,0] += 2.
        for base in baseline:
            base.update(posed=posed,pre_stress=verts,sd=np.ones(6),
                        confirmed=np.zeros(6,dtype=bool))
        # No clearance deficits; no tucked supports in the moving patch.
        args[2] = [(idx,b,n,np.full(6,-.95)) for idx,b,n,g in rows]
        seeds,_ = distortion_seeds(tris,args[2],keep,tuck,baseline,model,np.ones(3))
        self.assertTrue(seeds)
        self.assertIn(seeds[0],(3,4,5))
        x,audit = local_trial(*args,pose_weights=np.ones(3),seed_group=seeds[0],
                              edge_repair=True,fold_guard=True)
        self.assertEqual(audit["status"],"candidate")
        self.assertGreater(audit["edge_gain_rows"],0)
        self.assertTrue(np.all(x[:,:3]==0))
        for w in weights:
            mesh = posed + np.einsum("s,svc->vc",w,x)
            self.assertLess(np.linalg.norm(mesh[4]-mesh[3]),3.)
        self.assertLessEqual(audit["max_linear_violation"],1e-6)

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

    def test_normal_dot_gradient(self):
        rng = np.random.default_rng(19)
        for _ in range(12):
            v = rng.normal(size=(4,3))
            tri = np.array([[0,1,2],[1,2,3]])
            dirs = rng.normal(size=(2,3))
            step = rng.normal(size=v.shape)
            _,grad = normal_dot_gradient(v,tri,dirs)
            dp,_ = normal_dot_gradient(v+1e-6*step,tri,dirs)
            dm,_ = normal_dot_gradient(v-1e-6*step,tri,dirs)
            np.testing.assert_allclose((dp-dm)/2e-6,
                np.einsum("ijk,ijk->i",grad,step[tri]),rtol=1e-5,atol=1e-7)

    def test_fold_guard_retains_candidate_and_binding_audit(self):
        args = self.fixture()
        x,audit = local_trial(*args,pose_weights=np.ones(3),fold_guard=True)
        self.assertEqual(audit["status"],"candidate")
        self.assertTrue(audit["fold_guard"])
        self.assertIn("fold_rest_normal",audit["binding_diagnostics"])
        self.assertTrue(np.all(x[:,2:]==0.))

    def test_fold_dihedral_gradient_includes_both_faces(self):
        from scipy import sparse
        rest = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[1.,1.,0.]])
        tris = np.array([[0,1,2],[1,3,2]])
        posed = rest.copy()
        posed[3,2] = 1.
        moving = np.array([False,False,False,True])
        rows = list(fold_guard_rows(rest,posed,tris,moving,sparse.eye(4,format="csr")))
        ids,grad,floor,key = next(r for r in rows if r[-1]=="fold_dihedral")
        self.assertEqual(len(ids),1)
        self.assertEqual(ids.shape[1],6)
        # Only the second face moves; derivative of the dot is nonzero.
        self.assertGreater(np.linalg.norm(grad[ids==3]),.1)
        self.assertLessEqual(floor[0],0.)

    def test_alternative_seed_and_vertex_objective(self):
        args = list(self.fixture())
        verts,tris,rows,weights,model,keep,tuck,baseline,midline = args
        # The original seed is on a deeper defect. The other disconnected
        # eligible vertex region is a separate shallow repair candidate.
        sd = np.array([-.8,-.9,-.1,-.08,-.09,-.12])
        for i in range(len(rows)):
            idx,bary,norm,_ = rows[i]
            rows[i] = (idx,bary,norm,.05-sd)
            baseline[i] = dict(sd=sd,confirmed=sd<0.,posed=verts)
        keep = [np.ones(len(verts),bool)]*len(rows)
        importance = np.array([1.,2.,1.])
        seeds,info = repair_seeds(tris,rows,keep,tuck,baseline,model,importance)
        self.assertIn(info["original_seed"],(0,1))
        self.assertEqual(len(seeds),1)
        self.assertIn(seeds[0],(3,4,5))
        self.assertEqual(info["choices"][0]["max_patch_jaccard"],0.)
        self.assertEqual(repair_seeds(tris,rows,keep,tuck,baseline,model,importance)[0],seeds)
        x,audit = local_trial(verts,tris,rows,weights,model,keep,tuck,baseline,midline,
            pose_weights=importance,fold_guard=True,seed_group=seeds[0],vertex_objective=True)
        self.assertEqual(audit["status"],"candidate")
        self.assertGreater(audit["vertex_gain_rows"],0)
        self.assertTrue(np.all(x[:,:3]==0.))
        self.assertGreater(audit["progress"],0.)

    def test_new_outfit_includes_original_even_without_alternatives(self):
        verts,tris,rows,weights,model,keep,tuck,baseline,midline = self.fixture()
        seeds,info = repair_seeds(tris,rows,keep,tuck,baseline,model,np.ones(3))
        self.assertEqual(seeds,[])
        seeds,info = repair_seeds(tris,rows,keep,tuck,baseline,model,np.ones(3),include_original=True)
        self.assertEqual(seeds,[info["original_seed"]])
        self.assertTrue(info["choices"][0]["original"])

    def test_generated_rows_restore_missing_bound(self):
        from tools.ws5_regional import solve_guarded_lp
        from scipy import sparse
        result,dual,rounds,complete = solve_guarded_lp(
            np.array([-1.]),sparse.csr_matrix([[1.],[1.]]),np.array([2.,.3]),
            [(0.,None)],[True,False],5.)
        self.assertTrue(complete)
        self.assertEqual([r["added"] for r in rounds],[1,0])
        self.assertAlmostEqual(result.x[0],.3)
        self.assertEqual(len(dual),2)

    def test_adaptive_full_matrix_audit(self):
        args=self.fixture()
        x,a=local_trial(*args,pose_weights=np.ones(3),fold_guard=True,
            vertex_objective=True,anchors=[True,False,True])
        self.assertEqual(a["status"],"candidate")
        self.assertTrue(a["all_guards_checked"])
        self.assertLess(a["initial_rows"],a["inequalities"])
        self.assertLessEqual(a["max_linear_violation"],1e-6)
        self.assertFalse(np.any(x[:,2:]))

    def test_reverse_witness_parity_and_filters(self):
        from types import SimpleNamespace
        from bench import Metrics
        cloth = np.array([[0.,0.,0.],[4.,0.,0.],[0.,4.,0.]])
        tris = np.array([[0,1,2]])
        verts = np.array([[1.,1.,.2],[1.,1.,.3],[1.,1.,.4],[1.,1.,.5],
                          [0.,0.,.3],[1.,1.,-.3],[1.,1.,3.]])
        norms = np.tile([0.,0.,1.],(len(verts),1))
        norms[3] *= -1.
        body = SimpleNamespace(verts=verts,vert_normals=norms,tri_centers=np.zeros((1,3)))
        rest_body = SimpleNamespace(verts=verts.copy(),tri_centers=np.zeros((1,3)))
        rest_body.verts[2,2] += 10.
        oracle = dict(tri_ok=np.array([True]),rest_body_poke=np.array([False,True,False,False,False,False,False]))
        witness = collect_body_poke_witnesses(body,cloth,tris,rest_body,cloth,oracle,{})
        mask = Metrics._body_poke_mask(body,cloth,tris,eps=Metrics.DEFAULT_VISIBILITY_EPS,
            rest_body_verts=rest_body.verts,rest_cloth_verts=cloth,overhang_dz=Metrics.DEFAULT_OVERHANG_DZ)
        np.testing.assert_array_equal(np.unique(witness[4]),np.flatnonzero(mask & ~oracle["rest_body_poke"]))
        np.testing.assert_array_equal(witness[4],[0])
        np.testing.assert_allclose(witness[3],[.14])
        np.testing.assert_allclose(witness[1].sum(axis=1),1.)
        shifted = cloth+np.array([0.,0.,.05])
        new = collect_body_poke_witnesses(body,shifted,tris,rest_body,cloth,oracle,{})
        np.testing.assert_allclose(new[3],witness[3]-.05)
        self.assertEqual(len(collect_body_poke_witnesses(body,cloth,tris,rest_body,cloth,
            dict(oracle,tri_ok=np.array([False])),{})[4]),0)

    def test_reverse_gain_rows_and_hard_guards(self):
        args = self.fixture()
        for base in args[7]:
            base["reverse_witnesses"] = (np.array([[0,1,2],[3,4,5]]),
                np.tile([.4,.4,.2],(2,1)),np.tile([0.,0.,1.],(2,1)),
                np.array([.15,.2]),np.array([5,6]))
        x,a = local_trial(*args,pose_weights=np.ones(3),vertex_objective=True,
            anchors=[True,False,True],reverse_witnesses=True)
        self.assertEqual(a["status"],"candidate")
        self.assertEqual(a["reverse_gain_rows"],3)
        self.assertGreater(a["reverse_weighted_gain"],0.)
        self.assertTrue(a["all_guards_checked"])
        self.assertLessEqual(a["max_linear_violation"],1e-6)
        self.assertFalse(np.any(x[:,2:]))

    def test_spike_guard_corner_and_local_dev(self):
        from scipy import sparse
        from tools.ws5_regional import spike_guard_rows
        rest=np.array([[0.,0.,0.],[.4,0.,0.],[0.,1.,0.]])
        posed=rest.copy(); posed[1,0]=2.49; posed[0,2]=2.45
        edge=np.array([[0,1],[0,2],[1,2]])
        lap=sparse.csr_matrix(np.eye(3)-(.5*(np.ones((3,3))-np.eye(3))))
        data=list(spike_guard_rows(rest,posed,edge,np.ones(3,bool),lap))
        self.assertEqual(data[0][-1],"spike_corner_edge")
        self.assertEqual(data[0][2][0],0.)
        self.assertTrue(any(k=="spike_local_dev" for _,_,_,k in data))
        self.assertTrue(all(np.all(upper>=0.) for _,_,upper,_ in data))

    def test_spike_guard_solver_full_matrix(self):
        x,a=local_trial(*self.fixture(),pose_weights=np.ones(3),
            anchors=[True,False,True],spike_guard=True)
        self.assertEqual(a["status"],"candidate")
        self.assertTrue(a["all_guards_checked"])
        self.assertGreater(a["constraints"]["spike_corner_edge"],0)
        self.assertLessEqual(a["max_linear_violation"],1e-6)

    def test_no_budget_no_candidate(self):
        x,a=local_trial(*self.fixture(),pose_weights=np.ones(3),max_seconds=0.,
                        anchors=[True,False,True])
        self.assertEqual(a["status"],"lp_no_time")
        self.assertFalse(np.any(x))

if __name__ == "__main__":
    unittest.main()

