"""Native preview isolation and serialized-anchor checks without game assets."""
import pickle
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np

from tools.ws5_native import export_native, plan_patch


class TestIO:
    @staticmethod
    def apply_xf_deltas(v,xf,invert=False):
        if xf is None:
            return v
        scale,rotation = xf
        return (v@rotation)/scale if invert else (v*scale)@rotation.T

    @staticmethod
    def sparse_osd_from_dense(v):
        idx = np.flatnonzero(np.linalg.norm(v,axis=1)>1e-5)
        return idx.astype(np.uint16),v[idx].astype(np.float32)

    @staticmethod
    def read_osd(path):
        return pickle.loads(Path(path).read_bytes())

    @staticmethod
    def write_osd(path,blocks,version=1):
        Path(path).write_bytes(pickle.dumps((version,blocks)))


class TestNative(unittest.TestCase):
    def fixture(self,d):
        converted=Path(d)/"converted"
        bs=converted/"CalienteTools"/"BodySlide"
        (bs/"SliderSets").mkdir(parents=True)
        folder=bs/"ShapeData"/"Outfit"
        folder.mkdir(parents=True)
        osp=bs/"SliderSets"/"Armor.osp"
        osp.write_text('<SliderSetInfo><SliderSet name="Armor"><DataFolder>Outfit</DataFolder>'
            '<SourceFile>Armor.nif</SourceFile><Shape target="skirt">Skirt</Shape>'
            '<Slider name="S" invert="false"><Data target="skirt">Armor.osd\\SkirtS</Data></Slider>'
            '<Slider name="Other"><Data target="skirt">Armor.osd\\Other</Data></Slider>'
            '</SliderSet></SliderSetInfo>')
        (folder/"Armor.nif").write_bytes(b"original NIF")
        v=np.array([[.2,0.,0.],[0.,.3,0.]],dtype=np.float32)
        xf=(2.,np.eye(3))
        old=TestIO.sparse_osd_from_dense(TestIO.apply_xf_deltas(v,xf,invert=True))
        TestIO.write_osd(folder/"Armor.osd",dict(SkirtS=old,Other=old),version=3)
        cap=dict(target="skirt",shape="Skirt",names=["S"],legacy=[v],
                 candidate=[v+np.array([0.,0.,.1])],xf=xf,accepted=False,key="seed_1_full")
        return converted,bs,osp,folder/"Armor.osd",cap

    def test_isolated_mods_and_roundtrip(self):
        with TemporaryDirectory() as d:
            converted,bs,osp,path,cap=self.fixture(d)
            original=path.read_bytes()
            out=Path(d)/"preview"
            manifest=export_native(converted,out,cap,TestIO)
            self.assertIn("REJECTED",manifest["candidate"])
            rel=path.relative_to(bs)
            base=Path(manifest["baseline"])/"CalienteTools"/"BodySlide"
            trial=Path(manifest["candidate"])/"CalienteTools"/"BodySlide"
            self.assertEqual(path.read_bytes(),original)
            self.assertEqual((base/rel).read_bytes(),original)
            self.assertEqual((trial/osp.relative_to(bs)).read_bytes(),osp.read_bytes())
            ver,blocks=TestIO.read_osd(trial/rel)
            self.assertEqual(ver,3)
            np.testing.assert_allclose(blocks["SkirtS"][1][:,2],.05)
            np.testing.assert_array_equal(blocks["Other"][1],TestIO.read_osd(path)[1]["Other"][1])
            self.assertEqual((trial/"ShapeData"/"Outfit"/"Armor.nif").read_bytes(),b"original NIF")

    def test_refuse_mismatched_anchor_and_shared_block(self):
        with TemporaryDirectory() as d:
            converted,bs,osp,path,cap=self.fixture(d)
            bad=dict(cap,legacy=[cap["legacy"][0]+1.])
            with self.assertRaisesRegex(ValueError,"differs"):
                plan_patch(bs,bad,TestIO)
            osp.write_text(osp.read_text().replace("Armor.osd\\Other","Armor.osd\\SkirtS"))
            with self.assertRaisesRegex(ValueError,"shared"):
                plan_patch(bs,cap,TestIO)

    def test_baseline_only_no_candidate(self):
        with TemporaryDirectory() as d:
            converted,bs,osp,path,cap=self.fixture(d)
            m=export_native(converted,Path(d)/"preview",{},TestIO)
            self.assertIsNone(m["candidate"])
            self.assertTrue(Path(m["baseline"]).is_dir())
