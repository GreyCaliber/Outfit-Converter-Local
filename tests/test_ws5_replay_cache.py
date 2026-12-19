import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_replay_cache as cache
import ws5_cached
import ws5_probe as probe


class ReplayCacheTests(unittest.TestCase):
    def test_source_reference_and_preset_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sets = root / "SliderSets"
            sets.mkdir()
            data = root / "ShapeData" / "Mesh"
            data.mkdir(parents=True)
            for name in ("body", "armor"):
                (sets / (name + ".osp")).write_text(
                    f'<SliderSetInfo><SliderSet name="{name}"><DataFolder>Mesh</DataFolder>'
                    f'<SourceFile>{name}.nif</SourceFile><Slider><Data>other.osd\\A</Data>'
                    '</Slider></SliderSet></SliderSetInfo>')
                (data / (name + ".nif")).write_bytes(b"mesh")
            preset = root / "guard.xml"
            preset.write_text("<Preset/>")
            target = dict(osp=str(sets / "armor.osp"), slidersets=["armor"])
            converter = probe.Converter
            with (patch.object(converter, "REF_BODY_OSP_PATH", str(sets / "body.osp")),
                  patch.object(converter, "REF_SLIDERSET_NAME", "body"),
                  patch.object(converter, "find_preset_xml", return_value=str(preset)),
                  patch.object(converter, "resolve_stress_poses", side_effect=lambda _: converter.find_preset_xml()),
                  patch.object(probe.Bench, "_resolve_sweep_bases"),
                  patch.object(probe.Bench, "find_build_selection_xml", return_value=None)):
                before = cache.dependencies(probe, target)
                for file in (data / "body.nif", data / "armor.nif", preset):
                    self.assertEqual(before["assets"][str(file.resolve())], cache.digest(file))
                (data / "other.osd").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "other.osd"):
                    cache.check_dependencies(before, cache.dependencies(probe, target))

    def test_data_only_roundtrip_and_corruption(self):
        array = np.array([[1., -0.], [0., 2.]], np.float32)
        state = {"keys": {(1, "shape"): [array, csr_matrix(array), np.float32(2)]},
                 "targets": {"first", "second"}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            cache.write_bundle(path, state, {"run": "synthetic"})
            _, loaded = cache.read_bundle(path)
            a, sparse, scalar = loaded["keys"][1, "shape"]
            self.assertEqual(a.tobytes(), array.tobytes())
            np.testing.assert_array_equal(sparse.toarray(), array)
            self.assertIsInstance(scalar, np.float32)
            self.assertEqual(loaded["targets"], state["targets"])
            with (path / "arrays.npz").open("ab") as stream:
                stream.write(b"extra")
            with self.assertRaisesRegex(ValueError, "array checksum"):
                cache.read_bundle(path)
            (path / "manifest.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "manifest checksum"):
                cache.read_bundle(path)
        with self.assertRaises(ValueError):
            cache.pack(np.array([object()], dtype=object), {})

    def test_invalidation_and_stress_only_changes(self):
        old = dict(schema=1, python="3", numpy="2", scipy="1", assets={"mesh": "X"},
                   upstream={"Converter.py": "A"}, code={"Converter.py": "old", "Config.py": "C"})
        for layer in ("assets", "upstream", "code"):
            altered = copy.deepcopy(old)
            altered[layer]["extra"] = None
            with self.assertRaises(ValueError):
                cache.check_dependencies(old, altered, allow_stress_replay=True)
        altered = copy.deepcopy(old)
        altered["code"]["Converter.py"] = "new"
        with self.assertRaises(ValueError):
            cache.check_dependencies(old, altered)
        self.assertEqual(cache.check_dependencies(old, altered, allow_stress_replay=True), ["Converter.py"])

    def test_only_audited_selector_revisions_can_replay_previous_captures(self):
        path = ws5_cached.PROBE_SOURCE
        saved = dict(schema=1, python="3", numpy="2", scipy="1", assets={"mesh": "old"}, upstream={},
                     code={path: ws5_cached.PRE_EXACT_SELECTOR})
        for revision in ws5_cached.EXACT_SELECTOR_REVISIONS:
            current = dict(saved, code={path: revision})
            self.assertEqual(ws5_cached.check_capture_dependencies(saved, current), ([], revision))
            with self.assertRaisesRegex(ValueError, "Stale cache assets"):
                ws5_cached.check_capture_dependencies(saved, dict(current, assets={"mesh": "new"}))
        with self.assertRaisesRegex(ValueError, "Stale cache code"):
            ws5_cached.check_capture_dependencies(saved, dict(saved, code={path: "unknown"}))
        self.assertEqual(saved["code"][path], ws5_cached.PRE_EXACT_SELECTOR)

    def test_publish_reload_27_poses_and_fail_closed(self):
        v = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]], np.float32)
        t = np.array([[0, 1, 2]], np.int32)
        base = v.copy()
        base[:, 2] = 1.
        fields = {"A": np.full_like(v, .01)}
        parts = [dict(v=v, t_active=t, fields={})]
        ref = SimpleNamespace(base_verts=v, base_tri_arr=t, base_tri_centers=v[t].mean(axis=1),
                              body_eu=np.array([], int), body_ev=np.array([], int), body_eval_deltas={})
        shape = probe.Converter.ShapeGeom(base, None, t, None, {}, False, None)
        guards = [dict(pose_key=str(i), weights={"A": (i - 13) / 3.}) for i in range(27)]
        capture = dict(ref=ref, engine=probe.MorphEngine.MorphConformEngine(ref),
                       pre_sg=shape, sg=shape, key="test", fields=fields, legacy=fields,
                       editable={"A"}, stress=[], guards=guards)
        m = probe.Metrics
        rest = m.prepare_body_surface(v, t)
        oracle = m.build_rest_oracle(base, t, rest)
        scores = {}
        for guard in guards:
            points = base + probe.MorphEngine.stack_weighted_deltas(fields, guard["weights"], base)
            score = probe.judge_snapshot(shape, points, rest, rest, oracle, {}, guard["pose_key"])
            scores[guard["pose_key"]] = {"native_judge": dict(h9b_disk=score, pre_stress=score)}
        report = dict(poses=scores, reconstruction=dict(passed=True), stress_calls=dict(replay_parity=True),
                      byte_parity=dict(passed=True))
        context = dict(cloth=dict(v=base, t_active=t, fields=fields), parts=parts, completed_pre=fields,
                       retained_authored={})
        summary = dict(run="ws5_probe_synthetic", probe_target={}, fingerprint={})
        inputs = dict(schema=1, python="3", numpy="2", scipy="1", assets={}, upstream={}, code={})
        with tempfile.TemporaryDirectory() as temp, patch.object(cache, "dependencies", return_value=inputs):
            runs = Path(temp) / "runs"
            source = runs / summary["run"]
            source.mkdir(parents=True)
            path = source / "replay_cache"
            with patch.object(cache, "verify", side_effect=ValueError("mismatch")):
                with self.assertRaisesRegex(ValueError, "mismatch"):
                    cache.publish(probe, source, summary, capture, context, report, {}, inputs)
            self.assertFalse(path.exists())
            result = cache.publish(probe, source, summary, capture, context, report, {}, inputs)
            self.assertEqual(result["guards"], 27)
            with (patch.object(probe.Bench, "BENCH_DIR", temp),
                  patch.object(probe.Bench, "RUNS_DIR", runs),
                  patch.object(probe.Converter, "main", side_effect=AssertionError("native conversion")),
                  patch.object(sys, "argv", ["cached", summary["run"], "--trials", "control", "P15b"])):
                ws5_cached.main()
            output, = runs.glob("ws5_cached_*/screening.json")
            screening = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(screening["screening_only"])
            self.assertEqual(screening["trials"]["control"]["selected"], "h9b")
            self.assertEqual(screening["trials"]["P15b"]["reason"], "missing_eligible_pre_stress_context")
            _, raw = cache.read_bundle(path)
            loaded = cache.restore(raw, probe)
            loaded["scores"]["0"]["h9b_disk"]["pen_tris"] += 1
            with self.assertRaisesRegex(ValueError, "Judge mismatch"):
                cache.verify(loaded, probe)
            loaded["capture"]["legacy"]["A"][0, 0] += 1.
            with self.assertRaisesRegex(ValueError, "parity failed"):
                cache.verify(loaded, probe)
