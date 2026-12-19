"""Verify the native shadow writer with isolated BodySlide files."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached

probe = ws5_cached.load_probe()
import ws5_native_slider_shadow as shadow


class NativeSliderShadowTests(unittest.TestCase):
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
