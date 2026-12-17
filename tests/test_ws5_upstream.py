import unittest
from types import SimpleNamespace
import numpy as np
from tools.ws5_upstream import full_training, replay, require_parity, PreStressCapture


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
