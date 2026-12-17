import unittest
from types import SimpleNamespace
import numpy as np
from bench import Metrics
from tools.ws5_visual_audit import panel_schedule, panel_audit


class TestPanel(unittest.TestCase):
    def test_presets_and_endpoints(self):
        sweep=[dict(pose_key=n+"@1",weights={"S":1.}) for n in ("BustierXL","PlusOnBaphomet")]
        stress=[dict(name=n,weights={"S":w}) for n,w in (("WinterOnBustier",.7),("PlusOnBaphomet",.75))]
        self.assertEqual([p["weights"]["S"] for p in panel_schedule(sweep,stress)],[.7,.75,1.,1.])

    def test_stage_and_material_point(self):
        v=np.array([[0.,0.,0.],[3.,0.,0.],[0.,3.,0.]])
        t=np.array([[0,1,2]])
        body=Metrics.prepare_body_surface(v,t)
        sg=SimpleNamespace(verts=v+.1,tris=t)
        move=np.zeros_like(v)
        move[0,2]=-1.
        out=panel_audit(sg,{"S":np.zeros_like(v)},{"S":move},
            [dict(pose_key="test",weights={"S":2.})],body,{"test":body},{},Metrics,
            lambda d,w,v:d["S"]*w["S"])
        r=out["stages"]["test"]
        self.assertEqual(r["pre_stress"]["max_edge_growth"],0.)
        self.assertGreater(r["h9b"]["max_edge_growth"],0.)
        self.assertEqual(r["h9b"]["dz_drivers"],[["S",-2.]])
        self.assertEqual(r["h9b"]["lowest_dz_id"],0)
