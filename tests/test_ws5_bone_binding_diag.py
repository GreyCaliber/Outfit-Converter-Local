"""Unit tests for Technique G bone-aware binding audit (tools/ws5_bone_binding_diag.py)."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_bone_binding_diag as bone_diag


class TestWS5BoneBindingDiag(unittest.TestCase):
    def test_follow_checks_individual_bones_and_skips_unmapped(self):
        body = {"L Breast01": [(0, 1.0)], "L Breast02": [(1, 1.0)]}
        armor = {"L Breast01": [(0, 1.0), (1, 1.0)], "unknown": [(2, 1.0)]}
        pts = np.array([[0., 0., 0.], [1., 0., 0.], [2., 0., 0.]])
        out = bone_diag.follow_affinity(pts, armor, pts[:2], body)
        self.assertEqual(out["matched_skeleton_verts"], 2)
        self.assertEqual([c["vid"] for c in out["candidates"]], [1])

    def test_classify_bone_name_groups(self):
        self.assertEqual(bone_diag.classify_bone_name("NPC L Breast"), "L_BREAST")
        self.assertEqual(bone_diag.classify_bone_name("NPC R Breast"), "R_BREAST")
        self.assertEqual(bone_diag.classify_bone_name("L Breast01"), "L_BREAST")
        self.assertEqual(bone_diag.classify_bone_name("Breast_Lower"), "BREAST")
        self.assertEqual(bone_diag.classify_bone_name("Breast_Root"), "BREAST")
        self.assertEqual(bone_diag.classify_bone_name("NPC Spine2 [Spn2]"), "SPINE")
        self.assertEqual(bone_diag.classify_bone_name("NPC L Clavicle [LClv]"), "CLAVICLE_ARM")
        self.assertEqual(bone_diag.classify_bone_name("Belly"), "BELLY")

    def test_compute_binding_bone_audit_flags_non_breast_to_breast_mismatch_and_edge_jump(self):
        # Reference body: verts 0,1,2 are Breast-weighted; verts 3,4,5 are Spine-weighted.
        ref_verts = np.array([
            [0.0, 2.0, 0.0],
            [1.0, 2.0, 0.0],
            [0.0, 2.0, 1.0],
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0],
        ], dtype=np.float64)
        ref_bw = {
            "NPC L Breast": [(0, 1.0), (1, 1.0), (2, 1.0)],
            "NPC Spine2 [Spn2]": [(3, 1.0), (4, 1.0), (5, 1.0)],
        }
        ref_prof = bone_diag.build_bone_profile(ref_bw, len(ref_verts))

        # Strap mesh: all 3 vertices are skinned ONLY to Spine2 (never Breast),
        # yet vert 0 geometrically binds to Breast tri [0,1,2] while verts 1,2 bind to Spine tri [3,4,5].
        armor_verts = np.array([
            [0.0, 2.1, 0.0],
            [1.0, 0.1, 0.0],
            [0.0, 0.1, 1.0],
        ], dtype=np.float64)
        tris = np.array([[0, 1, 2]], dtype=np.int32)
        armor_bw = {"NPC Spine2 [Spn2]": [(0, 1.0), (1, 1.0), (2, 1.0)]}
        armor_prof = bone_diag.build_bone_profile(armor_bw, len(armor_verts))

        binding = {
            "tri_vert_idx": np.array([[0, 1, 2], [3, 4, 5], [3, 4, 5]], dtype=np.int32),
            "tri_bary": np.array([[1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 0.0, 0.0]], dtype=np.float64),
            "indices": np.array([[0, 1, 2, 3], [3, 4, 5, 0], [3, 4, 5, 1]], dtype=np.int32),
            "base_dist": np.array([0.1, 0.1, 0.1], dtype=np.float64),
            "can_push": np.array([True, True, True]),
            "is_floating": np.array([False, False, False]),
        }
        float_mask = np.array([True, False, False])
        res = bone_diag.compute_binding_bone_audit(
            armor_verts, tris, armor_prof, ref_prof, binding,
            ref_verts=ref_verts,
            float_mask=float_mask,
            sd_winter=np.array([2.8, 0.2, 0.2]),
            sd_plus=np.array([-0.1, 0.1, 0.1]),
        )
        s = res["summary"]
        self.assertEqual(s["armor_breast_verts"], 0)
        self.assertEqual(s["body_breast_bound_verts"], 1)
        self.assertEqual(s["non_breast_to_breast_verts"], 1)
        self.assertEqual(s["dom_group_mismatch_verts"], 1)
        self.assertEqual(s["knn_mixed_breast_verts"], 3)
        self.assertEqual(s["edge_body_breast_jumps"], 2)
        self.assertEqual(s["winter_float"]["non_breast_to_breast_pct"], 100.0)
        self.assertEqual(s["winter_non_float"]["non_breast_to_breast_pct"], 0.0)
        self.assertGreater(s["same_bone_rebind"]["same_bone_delta_median"], 1.0)
        self.assertEqual(res["top_witnesses"][0]["vid"], 0)

    def test_print_report_formats_summary_cleanly(self):
        fake = [{
            "shape": "Top 1 - Zap Strap",
            "armor_bones": {"NPC Spine2 [Spn2]": {"verts": 10, "mean_weight": 1.0}},
            "audit": {
                "summary": {
                    "verts": 10, "armor_breast_verts": 0, "body_breast_bound_verts": 4,
                    "non_breast_to_breast_verts": 4, "breast_armor_to_non_breast_verts": 0,
                    "dom_group_mismatch_verts": 4, "knn_mixed_breast_verts": 6,
                    "edge_body_breast_jumps": 5, "mean_group_l1": 0.4,
                    "winter_float": {"count": 4, "non_breast_to_breast_pct": 100.0, "body_breast_bound_pct": 100.0},
                    "same_bone_rebind": {"same_bone_delta_median": 2.5},
                }
            },
        }]
        buf = io.StringIO()
        with redirect_stdout(buf):
            bone_diag.print_report(fake)
        out = buf.getvalue()
        self.assertIn("Top 1 - Zap Strap", out)
        self.assertIn("NPC Spine2 [Spn2](10:1.00)", out)


if __name__ == "__main__":
    unittest.main()
