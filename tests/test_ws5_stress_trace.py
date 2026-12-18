import unittest
from types import SimpleNamespace
import numpy as np
from tools.ws5_stress_trace import StressTrace, trace_summary


class TestTrace(unittest.TestCase):
    def test_first_bustier_captures_raw_push_and_redistribution_boundaries(self):
        verts = np.zeros((2, 3), dtype=np.float32)
        sg = SimpleNamespace(verts=verts)
        fields = {"S": verts.copy()}
        weights = {"S": 2.0}

        class Engine:
            def _compute_pushout_vector(self, **kwargs):
                return np.ones_like(verts), len(verts)

            def _front_chest_mask(self):
                return None

            def _limit_pose_spikes(self):
                return None

            def calibrate_stacked_stress_pose(self, *args):
                for _ in range(2):
                    push, _ = self._compute_pushout_vector(num_iters=4, smooth_outliers=True)
                    args[5]["S"] += push * 0.25
                self._front_chest_mask()
                args[5]["S"] += 1.0
                self._limit_pose_spikes()
                args[5]["S"] += 2.0

        def rounds(engine, sg, fields, *args):
            engine.calibrate_stacked_stress_pose(verts, None, None, None, {}, fields, "BustierXL", weights)

        converter = SimpleNamespace(run_stress_rounds=rounds, limit_pose_stretch=lambda *args: [])
        trace = StressTrace(converter, lambda f, w, v: f["S"] * w["S"],
                            lambda _: [dict(pose_key="BustierXL@0", weights=weights)], split_first_bustier=True)
        with trace.installed():
            converter.run_stress_rounds(Engine(), sg, fields, {}, [], {}, {})

        self.assertEqual([name for name, _ in trace.bustier_steps], [
            "pre_stress", "redistribution_pass_1", "residual_redistribution",
            "midline_bridge_stretch_seams", "after_spike_limit",
        ])
        self.assertEqual([float(stack["BustierXL@0"][0, 0]) for _, stack in trace.bustier_steps],
                         [0.0, 0.5, 1.0, 3.0, 7.0])
        np.testing.assert_array_equal(trace.bustier_pushes[1][0], verts + 0.5)
        np.testing.assert_array_equal(trace.bustier_pushes[1][1], verts + 1.0)
        np.testing.assert_array_equal(trace.bustier_realized, verts + 1.0)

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
