import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import struct
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ws5_native_audit as a
from ws5_surface_audit import grid_for


def rectangle(x0,x1,z0,z1,y):
    return np.array([[x0,y,z0],[x1,y,z0],[x1,y,z1],[x0,y,z1]],float),np.array([[0,1,2],[0,2,3]])


class TestNativeAudit(unittest.TestCase):
    def test_distinguish_missing_and_occluded(self):
        body=rectangle(-3,3,-1,1,1)
        left=rectangle(-2,-1,-1,1,2)
        right=rectangle(1,2,-1,1,2)
        cloth=a.join_meshes([left,right])
        grid=grid_for([cloth[0]],.2)
        im,m=a.render(body,cloth,grid,np.ones(4,bool),.2)
        self.assertEqual(m['missing_front_cloth_area'],4.)
        self.assertEqual(m['buried_front_cloth_area'],0.)
        center=rectangle(-1,1,-1,1,0)
        cloth=a.join_meshes([left,right,center])
        im,m=a.render(body,cloth,grid,np.ones(6,bool),.2)
        self.assertEqual(m['missing_front_cloth_area'],0.)
        self.assertEqual(m['buried_front_cloth_area'],4.)
        lifted=rectangle(-1,1,-1,1,2)
        cloth=a.join_meshes([left,right,lifted])
        im,m=a.render(body,cloth,grid,np.ones(6,bool),.2)
        self.assertEqual(m['central_exposed_area'],0.)

    def test_projection_and_png(self):
        v=np.array([[0.,1.,0.]])
        np.testing.assert_allclose(a.project(v,90),[[0,0,-1]],atol=1e-12)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.png'
            a.write_png(path,np.zeros((3,5,3),np.uint8))
            raw=path.read_bytes()
            self.assertEqual(raw[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack('>II',raw[16:24]),(5,3))

    def test_full_run_reports_native_body_discrepancy(self):
        v,t=rectangle(-2,2,-1,1,0)
        bv,bt=rectangle(-3,3,-1,1,-1)
        actual_v,actual_t=rectangle(-3,3,-1,1,1)
        ref=SimpleNamespace(base_verts=bv,base_tri_arr=bt,body_eval_deltas={})
        sg=SimpleNamespace(verts=v,tris=t)
        capture=dict(ref=ref,sg=sg,stages={k:{} for k in ("h9b","pre_stress","p7b","p7c")},
                     schedule=[dict(pose_key="test",weights={})])
        def stack(f,w,v): return np.zeros_like(v)
        morph=SimpleNamespace(stack_weighted_deltas=stack)
        cloth=dict(v=v,t=t,t_active=t,fields={},xf=None)
        part=dict(v=actual_v,t_active=actual_t,fields={})
        with tempfile.TemporaryDirectory() as d,patch.object(a,"load_outfit",return_value=(cloth,[part],{})):
            r=a.run(d,capture,None,None,morph,d)
            self.assertTrue(Path(r["atlas"]).is_file())
            pose=r["poses_native"]["test"]
            self.assertEqual(pose["cloth_serialized_max_error"],0.)
            view=pose["views"]["0"]
            self.assertEqual(view["h9b_reference"]["central_exposed_area"],0.)
            self.assertEqual(view["h9b_native"]["buried_front_cloth_area"],8.)
            self.assertEqual(view["body_center_depth_comparison"]["native_minus_reference_median"],2.)

    def test_cached_render_is_pixel_identical_and_not_mutated(self):
        body=rectangle(-3,3,-1,1,1.)
        cloth=rectangle(-2,2,-1,1,2.)
        other=rectangle(-2,2,-1,1,0.)
        grid=grid_for([cloth[0]],.2)
        with patch.object(a,"raster_depth",wraps=a.raster_depth) as raster:
            prepared=a.prepare_panel_bodies([body,body,body],0.,grid)
            self.assertEqual(raster.call_count,1)
        mesh,buf=prepared[id(body)]
        original=buf[2].copy()
        for garment in (cloth,other,cloth):
            direct,m0=a.render(body,garment,grid,np.ones(2,bool),.2)
            cached,m1=a.render(mesh,garment,grid,np.ones(2,bool),.2,prepared_body=buf)
            np.testing.assert_array_equal(cached,direct)
            self.assertEqual(m0,m1)
            np.testing.assert_array_equal(buf[2],original)

    def test_no_body(self):
        cloth=rectangle(-2,2,-1,1,0)
        im,m=a.render(a.join_meshes([]),cloth,grid_for([cloth[0]]),np.ones(2,bool),.2)
        self.assertEqual(m['central_exposed_area'],0.)
        self.assertEqual(m['visible_cloth_area'],8.)


if __name__=="__main__":
    unittest.main()
