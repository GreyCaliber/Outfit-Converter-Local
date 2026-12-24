"""Unit tests for clean-room EnvMap/EnvMask metal diagnostic helpers."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_env_metal_diag as metal_diag


class TestWS5EnvMetalDiag(unittest.TestCase):
    def test_classify_components_solid_smooth_and_skip(self):
        # Component 0: small quad (diag = sqrt(2) <= 3.0 -> solid)
        # Component 1: large quad (diag = sqrt(200) > 3.0 -> smooth)
        # Component 2: isolated triangle (3 verts < 4 -> skip)
        verts = np.array([
            [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0],
            [10.0, 0.0, 0.0], [20.0, 0.0, 0.0], [20.0, 10.0, 0.0], [10.0, 10.0, 0.0],
            [30.0, 0.0, 0.0], [31.0, 0.0, 0.0], [30.0, 1.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([
            [0, 1, 2], [0, 2, 3],
            [4, 5, 6], [4, 6, 7],
            [8, 9, 10],
        ], dtype=np.int32)
        comps, adj, summary = metal_diag.classify_components(verts, tris, solid_max_extent=3.0)
        self.assertEqual(summary["component_count"], 2)
        self.assertEqual(summary["solid_components"], 1)
        self.assertEqual(summary["smooth_components"], 1)
        self.assertEqual(summary["skipped_verts"], 3)
        self.assertEqual(len(adj), len(verts))
        modes = sorted(c["mode"] for c in comps)
        self.assertEqual(modes, ["smooth", "solid"])

    def test_fit_similarity_recovers_exact_rigid_scaled_motion(self):
        p = np.array([
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)
        # 90-degree rotation around Z, uniform scale 1.5, translation (2, -1, 3)
        r = np.array([
            [0.0, -1.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)
        t = np.array([2.0, -1.0, 3.0], dtype=np.float64)
        q = 1.5 * (p @ r.T) + t
        d = q - p
        fitted = metal_diag.fit_similarity_deltas(p, d)
        np.testing.assert_allclose(fitted, d, atol=1e-6)

    def test_smooth_reduces_high_freq_relief_and_respects_exclusions(self):
        verts = np.array([
            [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0], [0.0, 10.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        comps, adj, _ = metal_diag.classify_components(verts, tris, solid_max_extent=3.0)
        noisy = np.array([
            [0.0, 2.0, 0.0],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
        ], dtype=np.float32)
        fixed = noisy.copy()
        tier3 = noisy.copy()
        fields = {"EditSlider": noisy, "FixedSlider": fixed, "BVoreL": tier3}

        out, chg = metal_diag.rigidify_editable_fields(
            verts, fields,
            editable_sliders={"EditSlider", "BVoreL"},
            excluded_sliders={"BVoreL"},
            components=comps,
            smooth_rounds=4,
            apply_smooth=True,
            sync_seams=False,
        )
        self.assertEqual(chg, 1)
        np.testing.assert_array_equal(out["FixedSlider"], fixed)
        np.testing.assert_array_equal(out["BVoreL"], tier3)
        r_before = metal_diag.measure_displacement_relief(noisy, adj)
        r_after = metal_diag.measure_displacement_relief(out["EditSlider"], adj)
        self.assertLess(r_after, r_before)

    def test_inspect_source_nif_material_detects_env_slots(self):
        class _FakeConverter:
            @staticmethod
            def parse_xml_safe(_path):
                import xml.etree.ElementTree as ET
                xml = (
                    '<SliderSetInfo><SliderSet name="SteelSet">'
                    '<DataFolder>Steel</DataFolder><SourceFile>steel.nif</SourceFile>'
                    '<Shape target="Plate">Breastplate (Bouncy)</Shape>'
                    '</SliderSet></SliderSetInfo>'
                )
                return SimpleNamespace(getroot=lambda: ET.fromstring(xml))

            @staticmethod
            def sset_osd_paths(_sset):
                return ("Steel", "steel.nif", [])

        fake_shape = SimpleNamespace(
            name="Breastplate (Bouncy)",
            textures={"Diffuse": "armor/steel.dds", "EnvMap": "cubemaps/ore_steel.dds"},
            shader=SimpleNamespace(shader_type="EnvironmentMap", shader_flags1="1", shader_flags2="2"),
        )
        fake_morph = SimpleNamespace(
            pynifly=SimpleNamespace(NifFile=lambda _p: SimpleNamespace(shapes=[fake_shape]))
        )
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            osp = root / "CalienteTools" / "BodySlide" / "SliderSets" / "steel.osp"
            nif = root / "CalienteTools" / "BodySlide" / "ShapeData" / "Steel" / "steel.nif"
            osp.parent.mkdir(parents=True)
            nif.parent.mkdir(parents=True)
            osp.write_text("<SliderSetInfo/>", encoding="utf-8")
            nif.write_bytes(b"fake")
            info = metal_diag.inspect_source_nif_material(
                _FakeConverter(), fake_morph,
                {"osp": str(osp), "slidersets": ["SteelSet"], "shape": "Breastplate (Bouncy)"},
            )
            self.assertTrue(info["found_shape"])
            self.assertTrue(info["has_env_map"])
            self.assertFalse(info["has_env_mask"])
            self.assertTrue(info["is_metal_env"])
            self.assertEqual(info["shader_type"], "EnvironmentMap")

    def test_solid_only_noop_when_no_solid_components(self):
        # Coincident vertices on a large quad (0 solid components): solid_only must not mutate fields.
        verts = np.array([
            [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0], [0.0, 10.0, 0.0],
            [0.0, 0.0, 0.0], [0.0, 10.0, 0.0], [-10.0, 10.0, 0.0], [-10.0, 0.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int32)
        comps, _, summary = metal_diag.classify_components(verts, tris, solid_max_extent=3.0)
        self.assertEqual(summary["solid_components"], 0)
        raw = np.zeros((len(verts), 3), dtype=np.float32)
        raw[0, 1] = 1.0
        raw[4, 1] = 0.0
        out, chg = metal_diag.rigidify_editable_fields(
            verts, {"S": raw}, {"S"}, set(), comps, smooth_rounds=0, apply_smooth=False, sync_seams=True,
        )
        self.assertEqual(chg, 0)
        np.testing.assert_array_equal(out["S"], raw)


if __name__ == "__main__":
    unittest.main()
