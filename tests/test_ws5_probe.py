import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from tools import ws5_probe as probe
from tests.test_morph_engine import _make_grid_patch, _make_synthetic_engine, _make_binding


class TestProbe(unittest.TestCase):
    def test_conversion_output_keeps_schedule_and_conversion_in_one_log(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory, redirect_stdout(StringIO()) as console:
            log=Path(directory)/"conversion.log"
            with probe.conversion_output(log,False,"w"):
                print("preset detail")
            with probe.conversion_output(log,False,"a"):
                print("converter detail",file=sys.stderr)
            self.assertEqual(log.read_text(encoding="utf-8"),"preset detail\nconverter detail\n")
            self.assertEqual(console.getvalue(),"")
            with probe.conversion_output(log,True,"w"):
                print("visible detail")
            self.assertEqual(console.getvalue(),"visible detail\n")
            self.assertIn("preset detail",log.read_text(encoding="utf-8"))

    def test_face_samples(self):
        verts = np.array([[0.,0.,0.],[5.,0.,0.],[0.,5.,0.]])
        ids, bary = probe.samples(verts, [[0,1,2]])
        self.assertGreater(len(ids), 6)
        self.assertTrue(np.any(np.all(np.isclose(bary, 1/3), axis=1)))
        np.testing.assert_allclose(bary.sum(axis=1), 1.)

    def test_exclude_temporary(self):
        fields = {s: np.ones((3,3)) for s in ("A","B","BVoreL")}
        self.assertEqual(probe.select_sliders(fields, fields, [{"name":"DevourmentBelly","targets":{"B"}}],
                         [{"weights":{"A":-2.0,"B":3.,"BVoreL":4.}}]), ["A"])

    def test_mesh_probe(self):
        body, _, tri = _make_grid_patch(nx=8, ny=8, z_val=0.)
        eng, _ = _make_synthetic_engine(body, body, tri)
        eng.ref.body_eval_deltas = {}
        verts, normals, tris = _make_grid_patch(nx=3, ny=3, z_val=0.3)
        topo = probe.MorphEngine.build_mesh_topology(verts, normals, tris, detect_charms=False)
        binding = _make_binding(verts, normals, tris, body, tri)
        sg = SimpleNamespace(verts=verts, normals=normals, tris=tris, topo=topo, binding=binding)
        fields = {"A":np.full_like(verts, 0.001)}
        schedule = [{"pose_key":"base", "weights":{"A":1.}}]
        result = probe.probe(eng, sg, fields, {"A"}, [], schedule)
        self.assertEqual(result["reason"], "linearized_feasible")
        self.assertGreater(result["poses"][0]["face_deficits"], 0)
        binding["can_push"][:] = False
        result = probe.probe(eng, sg, fields, {"A"}, [], schedule)
        self.assertEqual(result["reason"], "row_exceeds_delta_bounds")
        np.testing.assert_array_equal(fields["A"], np.full_like(verts, 0.001))

    def test_native_patch_fingerprint(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            osp = Path(tmp)/"test.osp"
            osp.write_bytes(b"first")
            sg = SimpleNamespace(verts=np.eye(3),tris=np.array([[0,1,2]]))
            capture = dict(sg=sg,target="T",shape="S",stress=[dict(name="stress",weights={"A":1.2})],
                           guards=[dict(pose_key="Plus@1",weights={"B":.5})])
            first = probe.patch_fingerprint(osp,capture)
            self.assertEqual(first["judge_version"],str(probe.Metrics.JUDGE_VERSION))
            self.assertEqual((first["osp_count"],first["shape_count"],first["guard_count"]),(1,1,1))
            osp.write_bytes(b"second")
            second = probe.patch_fingerprint(osp,capture)
            self.assertNotEqual(first["inputs_hash"],second["inputs_hash"])
            self.assertEqual(first["mesh_hash"],second["mesh_hash"])
            sg.verts[0,0] += .1
            self.assertNotEqual(second["mesh_hash"],probe.patch_fingerprint(osp,capture)["mesh_hash"])
            capture["stress"][0]["weights"]["A"] = .75
            self.assertNotEqual(first["config_hash"],probe.patch_fingerprint(osp,capture)["config_hash"])

    def test_native_patch_cli_isolated(self):
        import io
        from unittest.mock import patch
        args = ["probe", "--expect-engine", "abcdef", "--native-patch-repair",
                "--probe-osp", "Light", "--probe-shape", "Cloak-main"]
        with (patch.object(probe.Report, "build_fingerprint", return_value={"engine_hash":"123456"}) as fp,
              patch.object(sys, "stderr", io.StringIO())):
            for other in ("--native-endpoint-replay", "--native-endpoint-serialization-repair",
                          "--native-context-replay", "--stress-full-weight", "--edge-repair",
                          "--bodyslide-preview", "--surface-visibility-audit", "--native-visibility-audit"):
                with self.subTest(other=other), patch.object(sys, "argv", [*args,other]):
                    with self.assertRaises(SystemExit) as error:
                        probe.main()
                    self.assertEqual(error.exception.code, 2)
            with patch.object(sys, "argv", [*args[:-1],"*"]), self.assertRaises(SystemExit):
                probe.main()
            without_patch = [arg for arg in args if arg!="--native-patch-repair"]
            with patch.object(sys, "argv", [*without_patch,"--native-patch-strain-guard"]):
                with self.assertRaises(SystemExit) as error:
                    probe.main()
                self.assertEqual(error.exception.code, 2)
            with patch.object(sys, "argv", [*args,"--native-patch-existing-strain-guard"]):
                with self.assertRaises(SystemExit) as error:
                    probe.main()
                self.assertEqual(error.exception.code, 2)
            with patch.object(sys, "argv", [*args,"--native-patch-strain-guard",
                                            "--native-patch-surface-direction"]):
                with self.assertRaises(SystemExit) as error:
                    probe.main()
                self.assertEqual(error.exception.code, 2)
            fp.assert_not_called()
            with patch.object(sys, "argv", args), self.assertRaisesRegex(SystemExit, "Engine mismatch"):
                probe.main()
            fp.assert_called_once()

    def test_probe_cli_isolated(self):
        import tempfile, json
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)/"runs"/"example"
            run.mkdir(parents=True)
            entry = dict(orig_osp="steel.osp", orig_mod="original", slidersets={"Steel"})
            def fake_main(**kwargs):
                self.assertTrue(kwargs["no_mo2"])
                self.assertTrue(Path(kwargs["out_dir_overrides"]["original"]).is_relative_to(run))
                probe.Converter.WS5_OBSERVER(None, None, {}, set(), [], "Plate", "Breastplate (Bouncy)")
                return False
            with (patch.object(sys, "argv", ["probe", "--expect-engine", "abcdef"]),
                  patch.object(probe.Report, "build_fingerprint", return_value={"engine_hash":"abcdef123"}),
                  patch.object(probe.Bench, "BENCH_DIR", tmp),
                  patch.object(probe.Bench, "load_test_pack", return_value={"osps":["Steel P Armor.osp"]}),
                  patch.object(probe.Bench, "normalize_test_entries", return_value=[entry]),
                  patch.object(probe.Bench, "_create_unique_run_dir", return_value=("example", str(run))),
                  patch.object(probe.Bench, "_resolve_sweep_bases", return_value=[]),
                  patch.object(probe.Converter, "resolve_osp_input", return_value=("original","steel.osp",None)),
                  patch.object(probe.Converter, "PARALLEL_WORKERS", 1),
                  patch.object(probe.Converter, "main", side_effect=fake_main),
                  patch.object(probe, "probe", return_value={"reason":"row_exceeds_delta_bounds"})):
                self.assertEqual(probe.main(), 0)
                self.assertTrue((run/"probe.json").exists())
                self.assertEqual(json.loads((Path(tmp)/"experiments.jsonl").read_text())["verdict"], "observed")
                self.assertIsNone(probe.Converter.WS5_OBSERVER)

    def test_audit_overlapping_locks(self):
        masks = {"rim": np.array([True, True]), "seam": np.array([False, True])}
        rows = np.array([[0,0,0], [1,1,1]])
        result = probe.audit_bounds(masks, rows, np.array([[1.,0,0]]*2), np.ones(2),
                                    1., np.array([.2,.4]), np.array([.1,-.2]),
                                    np.zeros(2), np.array([False,True]))
        self.assertEqual(result["single_rule_upper_bounds"], {"rim":1, "seam":0})
        self.assertEqual(result["locked_exterior_confirmed"], 1)
        self.assertEqual(result["locked_outside_margin_shortfall"], 1)


    def test_probe_selectors(self):
        entries = [
            dict(orig_osp="D:/mods/TEW/SliderSets/Bikini Rep-Imp Light(3BA).osp",
                 rel_osp="Bikini Rep-Imp Light(3BA).osp",mod_name="TEW",slidersets={"Light"}),
            dict(orig_osp="D:/mods/TEW/SliderSets/Bikini Rep-Imp Med Armor(3BA).osp",
                 rel_osp="Bikini Rep-Imp Med Armor(3BA).osp",mod_name="TEW",slidersets={"Medium"}),
        ]
        chosen = probe.select_probe_entry(entries,"Imp Light(3BA).osp","light")
        self.assertEqual(chosen["slidersets"],{"Light"})
        self.assertEqual(chosen["rel_osp"],entries[0]["rel_osp"])
        with self.assertRaisesRegex(ValueError,"exactly one"):
            probe.select_probe_entry(entries,"TEW")
        with self.assertRaisesRegex(ValueError,"not uniquely configured"):
            probe.select_probe_entry(entries,"Imp Light","Medium")
        records = [
            dict(key="bad",mod="TEW",osp=entries[0]["rel_osp"],sliderset="Light",
                 shape="Skirt",label="needs-geometry",per_pose=[dict(max_push=2.,pushed_verts=10)]),
            dict(key="good",mod="TEW",osp=entries[1]["rel_osp"],sliderset="Medium",
                 shape="Cloak-upper",label="fixable",per_pose=[dict(max_push=.3,pushed_verts=3)]),
        ]
        chosen,info = probe.select_fixable_probe(entries,dict(shapes=records))
        self.assertEqual(chosen["slidersets"],{"Medium"})
        self.assertEqual(info["shape"],"Cloak-upper")
        self.assertEqual(info["label"],"fixable")
        self.assertEqual(info["pushed_vertex_pose_count"],3)
