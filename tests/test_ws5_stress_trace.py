import unittest
from types import SimpleNamespace
import numpy as np
from tools.ws5_stress_trace import StressTrace, trace_summary


class TestTrace(unittest.TestCase):
    def test_actual_calls_and_restore(self):
        v = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        sg = SimpleNamespace(verts=v,tris=np.array([[0,1,2]]))
        fields = {"S":np.zeros_like(v)}
        pre = {"S":fields["S"].copy()}
        class Engine:
            def calibrate_stacked_stress_pose(self,*args):
                args[5]["S"][1,0] += 2.
                return 1,1
        e = Engine()
        def rounds(engine,sg,fields,editable,stress,ver,seen):
            return engine.calibrate_stacked_stress_pose(v,None,sg.tris,None,{},fields,"test")
        def limiter(verts,topo,fields,editable,weights):
            fields["S"][1,0] -= .5
            return {"S"}
        c = SimpleNamespace(run_stress_rounds=rounds,limit_pose_stretch=limiter)
        schedule = [{"pose_key":"p","weights":{"S":1.}}]
        trace = StressTrace(c,lambda f,w,v:f["S"]*w["S"],lambda s:schedule)
        with trace.installed():
            c.run_stress_rounds(e,sg,fields,{},[],{}, {})
            c.limit_pose_stretch(v,None,fields,{}, {})
            c.run_stress_rounds(e,sg,fields,{},[],{}, {})
            rows = trace.consume(sg,pre,fields)
        self.assertIs(c.run_stress_rounds,rounds)
        self.assertIs(c.limit_pose_stretch,limiter)
        self.assertNotIn("calibrate_stacked_stress_pose",e.__dict__)
        self.assertEqual([label for label,_ in rows],["pre_stress","rounds1/calibration01/test",
            "pose_stretch/01","rounds2/calibration01/test"])
        self.assertEqual([float(p["p"][1,0]) for _,p in rows],[1.,3.,2.5,4.5])
        class Metrics:
            DEFAULT_EPS_REST=.05
            DEFAULT_VISIBILITY_EPS=.05
            @staticmethod
            def unique_edges(t):
                return np.array([0,0,1]),np.array([1,2,2])
            @staticmethod
            def build_rest_oracle(v,t,rest,eps_rest):
                return {"rest_signed":np.zeros(len(v))}
            @staticmethod
            def query_signed_distance(v,surf,eps):
                return {"signed_dist":np.full(len(v),-.5),"confirmed":np.ones(len(v),bool)}
        out = trace_summary(sg,rows,schedule,None,{"p":None},{},Metrics)
        self.assertEqual(out["trace_overview"]["p"]["final_edge"],[0,1])
        self.assertEqual(out["trace_overview"]["p"]["h9b"]["final_edge_growth"],3.5)
        self.assertEqual(out["trace_overview"]["p"]["largest_growth_steps"][0]["edge_growth_change"],2.)

    def test_incomplete_trace_refused(self):
        t=StressTrace(None,None,None)
        with self.assertRaises(ValueError):
            t.consume(None,None,None)
