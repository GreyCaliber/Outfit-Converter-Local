import unittest
from types import SimpleNamespace
import numpy as np
from tools.ws5_upstream import full_training, half_first_bustier_push, replay, require_parity, PreStressCapture


class Engine:
    def __init__(self,ref=None,margin=0.,single_margin=0.,normal_threshold=0.):
        self.ref=ref
        self.margin=margin
        self.single_margin=single_margin
        self.normal_threshold=normal_threshold


class LazyEngine:
    def __init__(self,factory):
        self._engine=factory()
    def __getattr__(self,name):
        return getattr(self._engine,name)


class TestUpstream(unittest.TestCase):
    def test_half_first_bustier_push_changes_only_one_residual(self):
        verts = np.zeros((2, 3), dtype=np.float32)
        sg = SimpleNamespace(verts=verts, topo=None)
        fields = {"S": verts.copy()}
        seen = []

        class ResidualEngine(Engine):
            def _compute_pushout_vector(self, **kwargs):
                return np.ones_like(verts), 2

            def calibrate_stacked_stress_pose(self, *args):
                # Count a final-measurement query as well as two redistribution passes.
                for iters in (4, 4, 1):
                    push, moved = self._compute_pushout_vector(num_iters=iters, smooth_outliers=True)
                    seen.append((args[6], iters, float(push[0, 0]), moved))
                    if iters == 4:
                        args[5]["S"] += push

        def rounds(engine, sg, fields, editable, stress, ver, cache):
            for pose in stress:
                engine.calibrate_stacked_stress_pose(verts, None, None, None, {},
                                                     fields, pose, {"S": 1.0})

        converter = SimpleNamespace(MorphConformEngine=ResidualEngine, run_stress_rounds=rounds,
                                    ENABLE_COARSE_STRETCH_FIX=False, STRETCH_LIMIT_RATIO=0.0)
        result = half_first_bustier_push(
            converter, ResidualEngine(), sg, fields, {"S"}, ["BustierXL", "PlusOnBaphomet", "BustierXL"],
        )
        self.assertEqual(seen[0], ("BustierXL", 4, 0.5, 2))
        self.assertTrue(all(size == 1.0 for _, _, size, _ in seen[1:]))
        np.testing.assert_array_equal(result["S"], verts + 5.5)
        np.testing.assert_array_equal(fields["S"], verts)

    def test_only_two_training_weights_change(self):
        stress=[dict(name=n,weights={"S":v},targets={"S"},min_weight=.2)
                for n,v in (("BustierXL",1.),("WinterOnBustier",.7),("PlusOnBaphomet",.75))]
        sweep=[dict(pose_key=n,weights={"S":2.})
               for n in ("BustierXL@1","PlusOnBaphomet@1")]
        result,audit=full_training(stress,sweep)
        self.assertEqual(result[0],stress[0])
        self.assertEqual([p["weights"]["S"] for p in result],[1.,2.,2.])
        self.assertEqual(stress[1]["weights"]["S"],.7)
        self.assertEqual(result[1]["targets"],stress[1]["targets"])
        self.assertEqual(len(audit),2)

    def test_control_isolation_and_recalibration(self):
        v=np.zeros((3,3))
        sg=SimpleNamespace(verts=v,tris=np.array([[0,1,2]]),topo={},binding={"calls":0})
        fields={"S":v.copy()}
        p=[dict(name="test",weights={"S":1.},targets={"S"})]
        events=[]
        def rounds(engine,sg,fields,editable,stress,ver,seen):
            events.append(("rounds",ver.copy()))
            fields["S"]+=1.
            sg.binding["calls"]+=1
        def limiter(v,topo,fields,editable,w,ratio,binding,target_sliders,**kw):
            events.append(("limiter",ratio))
            fields["S"]-=.25
            return {"S"}
        converter=SimpleNamespace(run_stress_rounds=rounds,limit_pose_stretch=limiter,
            ENABLE_COARSE_STRETCH_FIX=True,STRETCH_LIMIT_RATIO=1.5,
            MorphConformEngine=Engine)
        cap=PreStressCapture(converter)
        with cap.installed():
            converter.run_stress_rounds(Engine(),sg,{"S":v.copy()},set(),p,{}, {})
            pre=cap.consume(sg)
            self.assertEqual(pre.binding["calls"],0)
            self.assertEqual(sg.binding["calls"],1)
            alt=replay(converter,LazyEngine(Engine),pre,fields,{"S"},p,rounds=cap.rounds)
        self.assertTrue(np.array_equal(alt["S"],np.full_like(v,1.75)))
        self.assertTrue(np.array_equal(fields["S"],v))
        self.assertEqual(pre.binding["calls"],0)
        self.assertEqual(events[-1],("rounds",{"S":1}))
        self.assertIs(converter.run_stress_rounds,rounds)
        require_parity(alt,{"S":alt["S"].copy()})
        with self.assertRaises(ValueError):
            require_parity(alt,fields)

    def test_bad_schedule_rejected(self):
        with self.assertRaises(ValueError):
            full_training([],[])
