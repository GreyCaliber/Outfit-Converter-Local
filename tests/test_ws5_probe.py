import unittest
from types import SimpleNamespace

import numpy as np
from tools import ws5_probe as probe
from tests.test_morph_engine import _make_grid_patch, _make_synthetic_engine, _make_binding


class TestProbe(unittest.TestCase):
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

    def test_probe_cli_isolated(self):
        import tempfile, json, sys
        from pathlib import Path
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)/"runs"/"example"
            run.mkdir(parents=True)
            entry = dict(orig_osp="steel.osp", orig_mod="original", slidersets={"Steel"})
            def fake_main(**kwargs):
                self.assertTrue(kwargs["no_mo2"])
                self.assertTrue(Path(kwargs["out_dir_overrides"]["original"]).is_relative_to(run))
                probe.Converter.WS5_OBSERVER(None, None, {}, set(), [], "Plate", "Breastplate")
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
