import copy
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

    def test_native_correction_trace_cli_isolated(self):
        import io
        from unittest.mock import patch
        args = ["probe", "--expect-engine", "abcdef", "--native-correction-trace",
                "--probe-osp", "Light", "--probe-shape", "Cloak-main"]
        with (patch.object(probe.Report, "build_fingerprint", return_value={"engine_hash": "123456"}) as fp,
              patch.object(sys, "stderr", io.StringIO())):
            for bad_args in (
                ["probe", "--capture-replay-cache"],
                [*args, "--capture-replay-cache", "--native-pre-stress-reference-batch"],
                ["probe", "--expect-engine", "abcdef", "--native-correction-trace"],
                ["probe", "--expect-engine", "abcdef", "--native-correction-trace", "--probe-osp", "Light"],
                [*args[:-1], "*"],
                [*args, "--expect-anchor", "post_stress_h9b"],
                [*args, "--ws3-fixable"],
                [*args, "--preview"],
                [*args, "--bodyslide-preview"],
                [*args, "--native-patch-repair"],
                [*args, "--stress-full-weight"],
                [*args, "--visual-audit"],
                [*args, "--native-context-replay"],
                ["probe", "--native-pre-stress-authored-repair"],
                [*args, "--native-pre-stress-authored-repair", "--native-authored-spike-relaxation"],
                [*args, "--native-pre-stress-authored-repair", "--native-half-first-bustier"],
                ["probe", "--native-pre-stress-clearance-repair"],
                [*args, "--native-pre-stress-clearance-repair", "--native-pre-stress-authored-repair"],
                ["probe", "--native-pre-stress-local-repair"],
                [*args, "--native-pre-stress-local-repair", "--native-pre-stress-clearance-repair"],
                ["probe", "--native-pre-stress-projected-repair"],
                [*args, "--native-pre-stress-projected-repair", "--native-pre-stress-local-repair"],
                ["probe", "--native-pre-stress-reference-patch"],
                [*args, "--native-pre-stress-reference-patch", "--native-pre-stress-projected-repair"],
                ["probe", "--native-pre-stress-reference-search"],
                [*args, "--native-pre-stress-reference-search", "--native-pre-stress-reference-patch"],
                ["probe", "--native-pre-stress-reference-batch"],
                [*args, "--native-pre-stress-reference-batch", "--native-pre-stress-reference-search"],
            ):
                with self.subTest(bad_args=bad_args), patch.object(sys, "argv", bad_args):
                    with self.assertRaises(SystemExit) as error:
                        probe.main()
                    self.assertEqual(error.exception.code, 2)
            fp.assert_not_called()
            with patch.object(sys, "argv", [*args, "--native-pre-stress-authored-repair", "--verbose"]):
                with self.assertRaisesRegex(SystemExit, "Engine mismatch"):
                    probe.main()
            fp.assert_called_once()

    def test_native_correction_trace_probe_isolated(self):
        import io
        import json
        import tempfile
        from unittest.mock import patch

        class FakeConformEngine:
            def __init__(self):
                self.ref = SimpleNamespace(base_verts=np.zeros((3, 3), np.float32),
                                           base_tri_arr=np.array([[0, 1, 2]], np.int32),
                                           body_eval_deltas={})

            def _compute_pushout_vector(self, armor_verts, armor_normals, armor_tris,
                                        topo, binding, body_surf, morphed_armor, **kwargs):
                p = np.zeros_like(armor_verts)
                p[0, 2] = 0.2
                return p, 1

            def conform_single_slider_delta(self, armor_verts, armor_normals, armor_tris,
                                            topo, binding, slider_name, existing_delta=None, is_body=False):
                if existing_delta is None:
                    base = np.zeros_like(armor_verts)
                    base[:, 1] = 0.1
                    push, _ = self._compute_pushout_vector(
                        armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + base
                    )
                    return base + push
                return existing_delta.copy()

            def calibrate_stacked_stress_pose(self, *args, **kwargs):
                return 0, 0

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            run = tmp_path / "runs" / "p11b_test"
            run.mkdir(parents=True)
            osp_file = tmp_path / "Bikini Rep-Imp Light(3BA).osp"
            osp_file.write_bytes(b"<SliderSetInfo/>")
            entry = dict(orig_osp=str(osp_file), rel_osp="Bikini Rep-Imp Light(3BA).osp",
                         orig_mod="TEW", slidersets={"Light"})

            verts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
            tris = np.array([[0, 1, 2]], dtype=np.int32)
            topo = {"edges_u": np.array([0, 1, 2], np.int32), "edges_v": np.array([1, 2, 0], np.int32)}
            pass_log = []

            def fake_main(**kwargs):
                out_dir = Path(kwargs["out_dir_overrides"]["TEW"])
                out_dir.mkdir(parents=True, exist_ok=True)
                pass_log.append((out_dir.name, probe.Converter.WS5_OBSERVER is not None))
                eng = probe.MorphEngine.MorphConformEngine()
                prepared = []
                for t_name, shape_name in (("HelperT", "HelperShape_helper"),
                                           ("Accessory", "Cloak-main trim"), ("CloakTarget", "Cloak-main")):
                    sg = SimpleNamespace(verts=verts.copy(), normals=None, tris=tris.copy(), topo=topo,
                                         binding={}, is_body=False, applied_xf=None)
                    d0 = eng.conform_single_slider_delta(sg.verts, None, sg.tris, sg.topo, {}, "Breasts")
                    d1, _ = probe.Converter.limit_delta_stretch(sg.verts, sg.topo, d0, 1.8)
                    prepared.append((t_name, shape_name, sg, d1))
                # Real conversion conforms all shapes before calling their observers.
                for t_name, shape_name, sg, d1 in prepared:
                    pre_fields = {"Breasts": d1.copy()}
                    post_fields = {"Breasts": d1.copy()}
                    probe.Converter.run_stress_rounds(eng, sg, post_fields, {"Breasts"}, [], {}, {})
                    if probe.Converter.WS5_OBSERVER is not None:
                        probe.Converter.WS5_OBSERVER(
                            eng, copy.deepcopy(sg), pre_fields, {"Breasts"},
                            [
                                dict(name="WinterOnBustier", weights={"Breasts": 1.0}),
                                dict(name="PlusOnBaphomet", weights={"Breasts": 1.0}),
                                dict(name="DevourmentBelly", weights={"Breasts": 0.5}),
                            ],
                            t_name, shape_name, post_fields,
                        )
                return False

            sweep_22 = [dict(pose_key=f"Pose{i}", weights={"Breasts": 0.1 * (i % 11)}, t=0.1 * (i % 11)) for i in range(22)]
            fake_report = {
                "reason": "native_correction_trace_only",
                "selected": "h9b",
                "accepted": False,
                "replay_parity": True,
                "byte_parity": {"passed": True, "generated_blocks_checked": 1, "editable_blocks_checked": 1},
                "guard_count": 26,
                "target": "CloakTarget",
                "shape": "Cloak-main",
                "sliderset": "Light",
                "counts": {"generated": 1, "authored_upgrade": 0, "unchanged": 0, "skipped_zero_output": 0},
                "reconstruction": {"passed": True, "max_telescoping_abs_error": 0.0,
                                   "max_reconciled_to_disk_error": 0.0, "max_pose_tolerance": 0.0002},
                "stage_totals": {"generated_post_push": {"max_across_guards": 0.2}},
                "serialization_drift_totals": {},
                "overlapping_reference_totals": {},
                "native_judge": {"pre_stress_totals": {"pen_confirmed": 0}, "h9b_disk_totals": {"pen_confirmed": 0}},
                "timing": {"untraced_seconds": 0.1, "traced_seconds": 0.1, "overhead_seconds": 0.0,
                           "overhead_pct": 0.0, "overhead_above_10pct": False},
                "sliders": {"Breasts": {"path": "generated", "generated_post_push_max": 0.2}},
                "poses": {"BustierXL@1": {"generated_post_push": {"max": 0.2}}},
            }

            with (patch.object(sys, "argv", ["probe", "--expect-engine", "abcdef",
                                             "--native-correction-trace", "--probe-osp", "Imp Light",
                                             "--probe-shape", "Cloak-main", "--probe-shape-exact"]),
                  patch.object(probe.Report, "build_fingerprint", side_effect=lambda **kw: {
                      "engine_hash": "abcdef123",
                      "inputs_hash": "in1",
                      "config_hash": "cfg1",
                      "check_mode": kw.get("check_mode", "shadow"),
                      "judge_version": str(probe.Metrics.JUDGE_VERSION),
                      "osp_count": len(kw.get("input_osps", [])),
                      "shape_count": len(kw.get("shape_hashes", {})),
                  }),
                  patch.object(probe.Bench, "BENCH_DIR", tmp),
                  patch.object(probe.Bench, "load_test_pack", return_value={"osps": [str(osp_file)], "scoring": {}}),
                  patch.object(probe.Bench, "normalize_test_entries", return_value=[entry]),
                  patch.object(probe.Bench, "_create_unique_run_dir", return_value=("p11b_test", str(run))),
                  patch.object(probe.Bench, "_resolve_sweep_bases", return_value=[]),
                  patch.object(probe.Bench, "build_sweep_schedule",
                               side_effect=[([], sweep_22), ([], [dict(pose_key="PlusXLOnly@1", weights={"Breasts": 1.0})])]),
                  patch.object(probe.Bench, "is_ignored_helper_shape",
                               side_effect=lambda sh, tg: sh.endswith("_helper")),
                  patch.object(probe.Converter, "resolve_osp_input", return_value=("TEW", str(osp_file), None)),
                  patch.object(probe.Converter, "PARALLEL_WORKERS", 4),
                  patch.object(probe.Converter, "limit_delta_stretch", side_effect=lambda v, t, d, r, binding=None: (d, 0)),
                  patch.object(probe.Converter, "main", side_effect=fake_main),
                  patch.object(probe.MorphEngine, "MorphConformEngine", FakeConformEngine),
                  patch.object(probe.ws5_native_correction, "run", return_value=fake_report) as nc_run,
                  patch.object(sys, "stdout", io.StringIO()) as out_buf):
                rc = probe.main()
                self.assertEqual(probe.Converter.PARALLEL_WORKERS, 4)

            self.assertEqual(rc, 0)
            self.assertEqual(pass_log, [("untraced", False), ("traced", True)])
            nc_run.assert_called_once()
            np.testing.assert_array_equal(nc_run.call_args.args[2]["pre_sg"].verts, verts)
            self.assertIsNone(probe.Converter.WS5_OBSERVER)

            probe_data = json.loads((run / "probe.json").read_text(encoding="utf-8"))
            self.assertEqual(probe_data["experiment"], "P11b_native_correction_trace")
            self.assertEqual(probe_data["fingerprint"]["check_mode"], "P11b:native")
            self.assertIn("overhead_above_10pct", probe_data["timing"])

            summary_data = json.loads((run / "probe_summary.json").read_text(encoding="utf-8"))
            self.assertNotIn("poses", summary_data["shapes"]["CloakTarget / Cloak-main"])
            self.assertIn("stage_totals", summary_data["shapes"]["CloakTarget / Cloak-main"])

            ledger_entry = json.loads((tmp_path / "experiments.jsonl").read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(ledger_entry["task"], "WS5:A2-P11b-native-correction-trace")
            self.assertEqual(ledger_entry["verdict"], "observed")
            self.assertIn("Overhead", out_buf.getvalue())

