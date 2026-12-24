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

    def test_pre_stress_defaults_and_report_localization(self):
        from contextlib import redirect_stdout
        import io

        self.assertEqual(metal_diag.PRE_STRESS_ROUNDS, (1, 2, 4))
        self.assertEqual(metal_diag._parse_int_tuple("1, 2, 4"), (1, 2, 4))

        totals = {
            "spike_verts": 10, "body_poke": 20, "pen_tris": 30,
            "fold_tris": 40, "smear": 50, "crush": 2, "float_n": 100,
        }
        mp = {
            "WinterOnBustierExact@1": {
                "float_n": 10, "grow": 1.1, "pen_confirmed": 5,
                "body_poke": 12, "spike_verts": 3, "fold_tris": 8, "smear": 15,
            }
        }
        results = [{
            "shape": "S2",
            "material": {"is_metal_env": True, "has_env_map": True, "has_env_mask": True, "error": None, "env_slots": {}},
            "components": {"component_count": 6, "solid_components": 0, "smooth_components": 6, "skipped_verts": 0, "largest_bbox_diag": 20.7},
            "arms": {
                "control": {
                    "changed_sliders": 0, "relief_pct_vs_ctrl": 0.0,
                    "summary": {"totals": totals, "peak_stretch": 2.5},
                    "matched_poses": mp,
                    "no_harm_vs_control": {"newly_buried_verts": 0, "deepened_verts": 0, "lost_meas_verts": 0, "resolved_buried_occ": 0, "unique_harmed_verts": 0, "passed": True},
                    "shape_guard_passed": True,
                },
                "pre_rigid1": {
                    "changed_sliders": 4, "relief_pct_vs_ctrl": -5.0,
                    "summary": {"totals": totals, "peak_stretch": 2.4},
                    "matched_poses": mp,
                    "no_harm_vs_control": {
                        "passed": False, "newly_buried_verts": 4, "deepened_verts": 0, "lost_meas_verts": 0,
                        "resolved_buried_occ": 2, "unique_newly_buried_verts": 4, "unique_deepened_verts": 0,
                        "unique_lost_meas_verts": 0, "unique_harmed_verts": 4, "unique_resolved_buried_verts": 2,
                        "max_sd_regression": 0.35, "worst_pose": "PlusOnBaphomet@0",
                        "by_pose": {
                            "PlusOnBaphomet@0": {
                                "passed": False, "newly_buried_verts": 4, "deepened_verts": 0, "lost_meas_verts": 0,
                                "resolved_buried_verts": 0, "max_sd_regression": 0.35, "smear_delta": 3, "body_poke_delta": 1,
                            }
                        },
                        "top_harmed_verts": [
                            {"vid": 123, "kind": "newly_buried", "pose_recurrence": 1, "before_sd": 0.12, "after_sd": -0.23, "worst_sd_drop": 0.35, "worst_pose": "PlusOnBaphomet@0"}
                        ],
                    },
                    "shape_guard_passed": False,
                },
            },
        }]
        buf = io.StringIO()
        with redirect_stdout(buf):
            metal_diag.print_report(results, ("control", "pre_rigid1"))
        out = buf.getvalue()
        self.assertIn("Smear", out)
        self.assertIn("UniqH", out)
        self.assertIn("Residual Harm & Burial Localization", out)
        self.assertIn("vid=  123", out)
        self.assertIn("PlusOnBaphomet@0", out)

    def test_dir_preserve_smooth_retains_radial_magnitude(self):
        verts = np.array([
            [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0], [0.0, 10.0, 0.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        comps, _, _ = metal_diag.classify_components(verts, tris, solid_max_extent=3.0)
        peak = np.array([
            [0.0, 4.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
        ], dtype=np.float64)
        sm_plain = metal_diag.smooth_component_deltas(peak, comps[0]["local_nbr"], rounds=1, alpha=0.5, dir_preserve=False)
        sm_dir = metal_diag.smooth_component_deltas(peak, comps[0]["local_nbr"], rounds=1, alpha=0.5, dir_preserve=True)
        self.assertLess(np.linalg.norm(sm_plain[0]), 3.9)
        self.assertGreaterEqual(np.linalg.norm(sm_dir[0]), 3.999)

    def test_attribute_harm_witnesses_distinguishes_bifurcation_vs_shrinkage(self):
        class _FakeMetrics:
            @staticmethod
            def closest_points_on_triangles(pts, a, b, c):
                z = np.zeros((len(pts), 1), dtype=np.float64)
                return a.copy(), np.ones_like(z), z, z

            @staticmethod
            def query_signed_distance(pts, surf, eps=0.05):
                # Positive y above z=0 is outside on tri 0; negative y is inside on tri 1.
                y = pts[:, 1]
                nt = np.where(y >= 0.0, 0, 1).astype(np.int32)
                return {"signed_dist": y.copy(), "nearest_tri": nt}

        surf = SimpleNamespace(
            tris=np.array([[0, 1, 2], [0, 1, 2]], dtype=np.int32),
            verts=np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64),
            vert_normals=np.array([[0.0, 1.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64),
            face_normals=np.array([[0.0, 1.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float64),
        )
        rest = np.zeros((2, 3), dtype=np.float64)
        pre_c = {"S": np.array([[0.0, 0.4, 0.0], [0.0, 0.2, 0.0]], dtype=np.float64)}
        pre_a = {"S": np.array([[0.0, 0.35, 0.0], [0.0, -0.25, 0.0]], dtype=np.float64)}
        post_c = {"S": np.array([[0.0, 3.8, 0.0], [0.0, 0.2, 0.0]], dtype=np.float64)}
        post_a = {"S": np.array([[0.0, -3.8, 0.0], [0.0, -0.25, 0.0]], dtype=np.float64)}
        stack = lambda fields, w, r: w["S"] * fields["S"]
        poses = {"P1": {"pose_key": "P1", "weights": {"S": 1.0}}}
        surfs = {"P1": surf}
        wits = metal_diag.attribute_harm_witnesses(
            _FakeMetrics(), rest, poses, surfs, stack, pre_c, pre_a, post_c, post_a,
            [{"vid": 0, "worst_pose": "P1"}, {"vid": 1, "worst_pose": "P1"}],
        )
        self.assertEqual(wits[0]["cause"], "pushout_bifurcation")
        self.assertEqual(wits[1]["cause"], "pre_stress_shrinkage")


if __name__ == "__main__":
    unittest.main()
