import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import numpy as np
from bench import Metrics

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import ws5_native_patch as p


def plane(y):
    return np.array([[-1.,y,-1.],[1.,y,-1.],[1.,y,1.],[-1.,y,1.]])


FACES=np.array([[0,1,2],[0,2,3]])


class NativePatchTests(unittest.TestCase):
    def test_strain_retention_is_shared_across_sliders_and_group_vertices(self):
        baseline=np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        edges=(np.array([0,0]),np.array([1,2]))
        group=np.array([0,1,0])
        x=np.zeros((2,3,3))
        x[0,group==0,1]=1.
        x[1,group==0,1]=-.5
        weights=np.array([[1.,0.],[0.,-4.]])
        guarded,report=p.retain_under_strain(
            x,group,weights,np.stack([baseline,baseline]),edges,np.array([1.5,1.]),
            weights[0])
        self.assertEqual(report["status"],"feasible")
        self.assertEqual(report["before"]["distinct_edges"],1)
        self.assertEqual(report["after"]["edge_pose_occurrences"],0)
        np.testing.assert_allclose(guarded[:,0],guarded[:,2])
        self.assertAlmostEqual(guarded[1,0,1],-.5*guarded[0,0,1])
        self.assertGreater(guarded[0,0,1],.5)
        self.assertLessEqual(np.linalg.norm(baseline[0]+np.array([0.,2*guarded[0,0,1],0.])-
                                            baseline[1]),1.5)

    def test_strain_zero_fallback_preserves_threshold_edge(self):
        baseline=np.array([[[0.,0.,0.],[1.,0.,0.]]])
        x=np.array([[[-1.,0.,0.],[1.,0.,0.]]])
        guarded,report=p.retain_under_strain(x,np.arange(2),np.ones((1,1)),baseline,
            (np.array([0]),np.array([1])),np.ones(1),np.ones(1),max_solves=0)
        self.assertEqual(report["status"],"iteration_limit")
        self.assertEqual(report["attempt_after"]["distinct_edges"],1)
        self.assertEqual(report["after"]["distinct_edges"],0)
        np.testing.assert_array_equal(guarded,np.zeros_like(x))

    def test_existing_strain_caps_growth_but_retains_joint_translation(self):
        baseline=np.array([[[0.,0.,0.],[2.,0.,0.],[3.,0.,0.]]])
        edges=(np.array([0,1]),np.array([1,2]))
        x=np.array([[[.25,0.,0.],[.50,0.,0.],[0.,0.,0.]]])
        threshold=np.array([1.5,1.5])
        args=(x,np.arange(3),np.ones((1,1)),baseline,edges,threshold,np.ones(1))
        old,_=p.retain_under_strain(*args)
        guarded,report=p.retain_under_strain(*args,guard_existing=True)
        np.testing.assert_array_equal(old,x)
        np.testing.assert_allclose(guarded[0,:,0],[.25,.25,0.],atol=1e-9)
        self.assertEqual(report["status"],"feasible")
        self.assertEqual(report["existing_strain"]["before"]["edge_pose_occurrences"],1)
        self.assertEqual(report["existing_strain"]["after"]["edge_pose_occurrences"],0)
        self.assertEqual(report["after"]["edge_pose_occurrences"],0)

    def test_surface_cut_roundoff_preserves_the_zero_witness(self):
        limits=np.array([2.,3.])
        report=dict(minimum_cut_rhs=None,roundoff_cut_count=0)
        above=np.nextafter(2.,np.inf)
        rhs=p.zero_feasible_cut_rhs(limits,np.array([above,2.]),report)
        np.testing.assert_array_equal(rhs,[0.,1.])
        self.assertEqual(report,dict(minimum_cut_rhs=2.-above,roundoff_cut_count=1))
        self.assertIsNone(p.zero_feasible_cut_rhs(limits,np.array([2.01,2.]),report))
        self.assertIsNone(p.zero_feasible_cut_rhs(limits,np.array([np.nan,2.]),report))

    def test_surface_projection_retries_the_same_zero_feasible_lp(self):
        baseline=np.array([[[0.,0.,0.],[2.,0.,0.]]])
        x=np.array([[[-1.,0.,0.],[1.,0.,0.]]])
        edges=(np.array([0]),np.array([1]))
        with patch.object(p,"linprog",side_effect=[
                NS(status=2,success=False,message="infeasible"),
                NS(status=0,success=True,x=np.zeros(2))]) as solve, \
             patch.object(p,"perf_counter",side_effect=[10.,11.]):
            kept,report=p.retain_under_strain(
                x,np.arange(2),np.ones((1,1)),baseline,edges,np.array([1.]),np.ones(1),
                guard_existing=True,guard_cut_roundoff=True)
        first,second=(call.kwargs for call in solve.call_args_list)
        self.assertIs(first["A_ub"],second["A_ub"])
        self.assertIs(first["b_ub"],second["b_ub"])
        self.assertEqual(second["options"],dict(first["options"],presolve=False,time_limit=4.))
        self.assertEqual(report["presolve_retries"],1)
        self.assertEqual(report["status"],"feasible")
        np.testing.assert_array_equal(kept,np.zeros_like(x))

    def test_serialized_existing_strain_reports_exact_and_gate_counts(self):
        edges=(np.array([0]),np.array([1]))
        baseline=np.array([[[0.,0.,0.],[2.,0.,0.]], [[0.,0.,0.],[2.,0.,0.]]])
        candidate=baseline.copy()
        candidate[:,1,0]+=[5e-7,2e-6]
        report=p.serialized_existing_strain(edges,np.array([1.5]),baseline,candidate,
                                            ["below_epsilon","above_epsilon"])
        self.assertEqual(report["distinct_edges"],1)
        self.assertEqual(report["edge_pose_occurrences"],1)
        self.assertEqual(report["exact_positive_occurrences"],2)
        self.assertEqual(list(report["poses"]),["above_epsilon"])
        self.assertAlmostEqual(report["max_growth"],2e-6)

    def test_connected_witnesses_and_camera_direction(self):
        v=plane(0.)
        grid=p.grid_for([v])
        body=p.raster_depth(plane(.2),FACES,*grid)
        front=np.ones(2,bool)
        rows=p.witnesses(v,FACES,front,grid,body)
        self.assertEqual(rows.report["components"],1)
        _,render=p.native.render((plane(.2),FACES),(v,FACES),grid,front,p.SPACING)
        self.assertAlmostEqual(rows.report["area"],render["buried_front_cloth_area"])
        j,i=np.nonzero(rows.mask)
        points=np.einsum("ij,ijk->ik",rows.bary,v[rows.ids])
        np.testing.assert_allclose(points[:,[0,2]],np.column_stack((grid[0][i],grid[1][j])))
        query=lambda pts,s: dict(signed_dist=np.full(len(pts),s))
        metrics=NS(query_signed_distance=query)
        step=p.patch_step(rows,v,np.array([0.,1.,1.,1.]),-.1,metrics)
        np.testing.assert_array_equal(step[0],0.)
        view=p.native.project(step,p.ANGLE)
        np.testing.assert_allclose(view[:,[0,2]],0.,atol=1e-12)
        self.assertTrue((view[1:,1]>0.).all())
        np.testing.assert_array_equal(p.patch_step(rows,v,np.ones(4),.1,metrics),0.)
        empty=p.witnesses(plane(.3),FACES,front,grid,body)
        self.assertEqual(empty.report["area"],0.)

    def test_surface_direction_rotates_each_witness_with_same_amount(self):
        vertices=np.array([[0.,0.,0.],[1.,0.,0.],[0.,0.,1.]])
        points=vertices.copy()
        points[:,1]=-.1
        triangles=np.array([[0,1,2]])
        normals=np.array([[0.,1.,0.],[1.,1.,0.],[0.,0.,0.]])
        surface=NS(verts=vertices,tris=triangles,vert_normals=normals,
                   face_normals=np.array([[0.,1.,0.]]))
        rows=NS(ids=np.repeat(triangles,3,axis=0),bary=np.eye(3),report={},
                areas=np.ones(3),depth=np.full(3,.49))
        metrics=NS(query_signed_distance=lambda pts,s:dict(signed_dist=np.full(3,-.1),
                                                           nearest_tri=np.zeros(3,int)),
                   closest_points_on_triangles=Metrics.closest_points_on_triangles)
        camera=p.patch_step(rows,points,np.ones(3),surface,metrics)
        a=np.deg2rad(p.ANGLE)
        np.testing.assert_allclose(camera,np.tile([0.,.25*np.cos(a),.25*np.sin(a)],(3,1)))
        native=p.patch_step(rows,points,np.ones(3),surface,metrics,surface_direction=True)
        np.testing.assert_allclose(native,.25*np.array(
            [[0.,1.,0.],[2**-.5,2**-.5,0.],[0.,1.,0.]]))
        np.testing.assert_allclose(np.linalg.norm(camera,axis=1),np.linalg.norm(native,axis=1))
        self.assertEqual(rows.report["surface_direction"]["samples"],3)
        metrics.query_signed_distance=lambda pts,s:dict(signed_dist=np.full(3,-.1),
                                                        nearest_tri=np.array([0,0,-1]))
        invalid=p.patch_step(rows,points,np.ones(3),surface,metrics,surface_direction=True)
        np.testing.assert_array_equal(invalid[-1],0.)
        self.assertEqual(rows.report["surface_direction"]["skipped"],1)

    def test_distinct_violations_and_edge_swap(self):
        v=plane(0.)
        old=np.zeros_like(v)
        old[0,0]=-3
        new=np.zeros_like(v)
        new[2,0]=3
        new[2,1]=-.5
        metrics=NS(SPIKE_REST_FLOOR=.1,SPIKE_MIN_RATIO=2.,SPIKE_MIN_LEN=1.,
            prepare_body_surface=lambda *args:None,
            query_signed_distance=lambda q,s,eps:dict(signed_dist=q[:,1],confirmed=q[:,1]<0.))
        body=NS(base_verts=v,body_eval_deltas=np.zeros_like(v),base_tri_arr=FACES)
        guards=[dict(weights={},pose_key=k) for k in ("a","b")]
        frozen,report=p.violations(v,(np.array([0,2]),np.array([1,3])),body,guards,
            old,new,metrics,lambda f,w,v:f,.01,np.ones(4,bool),np.array([0,1,2,1]))
        self.assertEqual(report["distinct"],dict(strain=1,confirmed=1,tucked=1))
        np.testing.assert_array_equal(frozen,[False,True,True,True])

    def test_native_patch_synthetic_pipeline(self):
        v=plane(.2)
        fields={k:np.zeros_like(v) for k in "abcd"}
        fields["d"][:,1]=-.4
        guards=[dict(pose_key=k,weights={s:1.}) for k,s in zip(p.endpoint.FIT,fields)]
        ref=NS(base_verts=plane(0.),base_tri_arr=FACES,body_eval_deltas={},base_normals=None)
        sg=NS(verts=v,tris=FACES)
        capture=dict(sg=sg,ref=ref,engine=None,guards=guards,stress=[],editable=list(fields),
                     legacy=fields,fields=fields,schedule=guards)
        cloth=dict(v=v,t=FACES,t_active=FACES,xf=None,fields=fields,zap=np.zeros(len(v),bool))
        morph=NS(stack_weighted_deltas=lambda f,w,v:sum((f[k]*a for k,a in w.items() if k in f),np.zeros_like(v)),
                 apply_xf_deltas=lambda q,*a,**kw:q,sparse_osd_from_dense=lambda q:(np.arange(len(q)),q),
                 dense_delta_from_osd_block=lambda n,i,q:q)
        metrics=NS(SPIKE_MIN_LEN=3.,SPIKE_MIN_RATIO=2.,SPIKE_REST_FLOOR=.1,DEFAULT_VISIBILITY_EPS=.01,
            unique_edges=lambda t:(np.arange(4),np.roll(np.arange(4),1)),
            prepare_body_surface=lambda *args:None,
            query_signed_distance=lambda q,s,**kw:dict(signed_dist=q[:,1],confirmed=q[:,1]<0.))
        bounds=(-np.ones((4,4)),np.ones((4,4)))
        score=dict(poses={},h9b_totals={},candidate_totals={},raw_vertex_audit={},judge_regressions={},
                   individual_slider_geometry_regressions={},endpoint_results={})
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(p.native,"load_outfit",return_value=(cloth,[ref],{})), \
             patch.object(p.context,"native_ref",return_value=ref), \
             patch.object(p.ws5_upstream,"evaluate",return_value=score):
            result=p.run(None,capture,None,None,morph,directory,metrics,None,{},
                lambda *a:dict(front_chest=None),lambda *a:(np.arange(4),np.ones(4),None),
                lambda *a:dict(slider=bounds,pose=bounds),1000)
            json.dumps(result,allow_nan=False)
            self.assertFalse(result["accepted"])
            self.assertEqual(result["selected"],"h9b")
            self.assertTrue(Path(result["visual_comparison"]["atlas"]).is_file())
            self.assertEqual(result["final_guard"]["groups"],0)
            self.assertTrue(result["projection"]["serialized_valid"])
            self.assertEqual(result["projection"]["anchor_drift"],[0.,0.,0.])
            self.assertGreater(result["projection"]["retained_vertices"],0)
