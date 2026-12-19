"""Verify the native shadow writer with isolated BodySlide files."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached

probe = ws5_cached.load_probe()
import ws5_native_slider_shadow as shadow


class NativeSliderShadowTests(unittest.TestCase):
    def test_clean_pipeline_control_keeps_h9b_without_starting_a_fit(self):
        pipeline = shadow.pipeline
        score = dict(pen_confirmed=0, pen_tris=0, body_poke=0, spike_verts=0, worst_edge_stretch=4.0)
        state = {"scores": {"BustierXL@1": {"h9b_disk": score}}}
        with patch.object(pipeline.fit, "run") as fit:
            result = pipeline.run(state, probe, None, {})
        self.assertEqual((result["reason"], result["selected"], result["stages"]), ("clean_h9b", "h9b", {}))
        fit.assert_not_called()

    def test_pipeline_publishes_a_candidate_only_within_absolute_stretch_limit(self):
        pipeline = shadow.pipeline
        key = "BustierXL@1"
        measures = ("pen_confirmed", "pen_tris", "body_poke", "spike_verts")
        state = {"scores": {key: {"h9b_disk": dict.fromkeys(measures, 1)}}, "capture": {"guards": []}}
        evidence = dict(source_run="example", manifest_sha256="example")
        for edge, expected in ((4.0, "shared_fit_pass"), (4.1, "absolute_stretch_failed")):
            with self.subTest(edge=edge), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)

                def fit_stage(_state, _probe, folder, *_inputs, **_options):
                    (folder / "witness_4.osd").write_bytes(b"candidate")
                    return dict(reason="shared_fit_pass", selected_attempt="4", passed_poses=27,
                                poses={key: dict(score={"worst_edge_stretch": edge}, failures=[])})

                with (patch.object(pipeline.fit, "eligible_fields", return_value=["Slider"]),
                      patch.object(pipeline.fit, "run", side_effect=fit_stage),
                      patch.object(pipeline, "STAGES", pipeline.STAGES[:1])):
                    result = pipeline.run(state, probe, root, evidence, root / "targets.json")
                self.assertEqual(result["reason"], expected)
                report = {"trials": {pipeline.TRIAL: result}}
                if edge > pipeline.MAX_EDGE_STRETCH:
                    self.assertNotIn("artifact", result)
                    with self.assertRaisesRegex(ValueError, "passing P18 pipeline candidate"):
                        shadow.read_candidate(root / "screening.json", report)
                else:
                    _, artifact, _, absolute = shadow.read_candidate(root / "screening.json", report)
                    self.assertTrue(absolute)
                    self.assertEqual(artifact.read_bytes(), b"candidate")
                    artifact.write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError, "artifact digest differs"):
                        shadow.read_candidate(root / "screening.json", report)

    def test_block_remapping_preserves_unrelated_data_and_refuses_duplicate_owner(self):
        morph = probe.MorphEngine
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "SliderSets").mkdir()
            osp = root / "SliderSets" / "Gorget.osp"
            start = '<SliderSetInfo><SliderSet><DataFolder>Set</DataFolder>'
            owner = '<Slider name="Editable"><Data target="Gorget">Test.osd/RealBlock</Data></Slider>'
            end = '</SliderSet></SliderSetInfo>'
            osp.write_text(start + owner + end, encoding="utf-8")
            path = (root / "ShapeData" / "Set" / "Test.osd").resolve()
            indices = np.array([1], np.uint16)
            before = indices, np.array([[1., 2., 3.]], np.float32)
            after = indices, np.array([[-2., 3., 4.]], np.float32)
            morph.write_osd(str(path), {"RealBlock": before, "Unrelated": before}, version=3)
            mapping = {"Editable": dict(osd_path=path, block_name="RealBlock", zap=False)}
            self.assertEqual(shadow.patch_blocks(root, mapping, {"Editable": after}, 3, morph), ["Editable"])
            version, blocks = morph.read_osd(str(path))
            self.assertEqual(version, 3)
            shadow.require_equal({"RealBlock": after, "Unrelated": before}, blocks, "Blocks")

            osp.write_text(start + owner + owner.replace("Gorget", "Body") + end, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unique non-zap"):
                shadow.patch_blocks(root, mapping, {"Editable": before}, 3, morph)
            shadow.require_equal((version, blocks), morph.read_osd(str(path)), "Rejected write")
