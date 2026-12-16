"""Tests of diagnostic export and compact reporting (no NIFs required)."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np
from tools.ws5_preview import write_obj, export_preview, compact_report, MEASURES


class TestPreview(unittest.TestCase):
    def test_obj_indices_and_coordinates(self):
        v = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        t = np.array([[0,1,2]])
        with TemporaryDirectory() as d:
            p = Path(d)/"a.obj"
            write_obj(p,v,t,v+[0,0,.5],t)
            s = p.read_text()
            self.assertIn("o body\n",s)
            self.assertIn("o cloth\n",s)
            self.assertIn("f 1 2 3",s)
            self.assertIn("f 4 5 6",s)
            self.assertIn("v 0 0 0.5",s)

    def test_rejected_preview_and_summary(self):
        v = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        t = np.array([[0,1,2]])
        metrics = dict.fromkeys(MEASURES,1)
        improved = dict(metrics,pen_confirmed=0,pen_tris=0)
        report = dict(selected="h9b",h9b_totals=metrics,scales={
            "seed_0_full":dict(accepted=False,endpoint_totals=improved,judge_totals=improved)})
        pose = dict(pose_key="BustierXL@1",t=1.)
        entry = dict(shape_judge={"h9b":metrics},seed_0_full=dict(shape_judge=improved))
        base = dict(surface=SimpleNamespace(verts=v,tris=t),posed=v)
        field = np.zeros((1,3,3)); field[0,:,2]=.2
        with TemporaryDirectory() as d:
            out = Path(d)/"preview_1"
            manifest = export_preview(out,SimpleNamespace(tris=t),[pose],[base],
                np.ones((1,1)),report,{"seed_0_full":field},[entry])
            self.assertFalse(manifest["accepted"])
            candidate = out/manifest["poses"][0]["candidate"]
            self.assertIn("REJECTED",candidate.name)
            self.assertIn("v 0 0 0.2",candidate.read_text())
            self.assertEqual(json.loads((out/"manifest.json").read_text()),manifest)
            report["preview"]=manifest
            summary=compact_report(dict(run="test",shapes={"cloth":dict(poses=[entry],regional=report)}))
            self.assertNotIn("poses",summary["shapes"]["cloth"])
            self.assertEqual(summary["shapes"]["cloth"]["selected"],"h9b")
            self.assertIn("seed_0_full",summary["shapes"]["cloth"]["scales"])

    def test_no_candidate_only_baseline(self):
        v = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        t = np.array([[0,1,2]])
        with TemporaryDirectory() as d:
            out=Path(d)/"preview"
            m=export_preview(out,SimpleNamespace(tris=t),[dict(pose_key="Plus@1",t=1.)],
                [dict(surface=SimpleNamespace(verts=v,tris=t),posed=v)],np.ones((1,1)),
                dict(scales={}),{},[dict(shape_judge={"h9b":dict.fromkeys(MEASURES,0)})])
            self.assertIsNone(m["candidate"])
            self.assertEqual(len(list(out.glob("*.obj"))),1)
