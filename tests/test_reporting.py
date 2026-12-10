import ast
import difflib
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "bench"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import Config
import Report


def _rec(sset, shape, conf=0, susp=0, tris=0, maxd=0.0, crush=0, edges=0, poke=0, grow=0.0):
    key = Report.make_finding_id("Mod", "out.osp", sset, shape, "HyperBody@1.0")
    return {
        "key": key,
        "mod": "Mod",
        "osp": "out.osp",
        "sliderset": sset,
        "shape": shape,
        "pose_key": "HyperBody@1.0",
        "n_contact": 200,
        "pen_confirmed": conf,
        "pen_suspect": susp,
        "pen_tris": tris,
        "pen_max": maxd,
        "body_poke": poke,
        "crush": crush,
        "stretch_edges": edges,
        "grow": grow,
        "clusters": ([{"label": "cleavage", "size": conf, "max_depth": maxd}] if conf > 0 else []),
    }


class TestReporting(unittest.TestCase):
    def test_allowed_imports_only(self):
        for fname in ("Report.py",):
            path = os.path.join(ROOT, "bench", fname)
            if not os.path.isfile(path):
                path = os.path.join(ROOT, fname)
            with open(path, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename=path)
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(a.name.split(".")[0] for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            for bad in ("pynifly", "MorphEngine", "Converter", "numpy", "scipy"):
                self.assertNotIn(bad, imported, f"{fname} should not import {bad}")

    def test_fingerprint_tracks_stress_presets(self):
        fp1 = Report.build_fingerprint(input_osps=["a\\b.osp"], shape_hashes={"s": "111"})
        orig = Config.STRESS_PRESETS
        try:
            Config.STRESS_PRESETS = list(orig) + [{"name": "ExtraTestPose", "weights": {"Belly": 1.25}}]
            fp2 = Report.build_fingerprint(input_osps=["a\\b.osp"], shape_hashes={"s": "111"})
        finally:
            Config.STRESS_PRESETS = orig
        self.assertNotEqual(fp1["hash"], fp2["hash"])
        self.assertNotEqual(fp1["config_hash"], fp2["config_hash"])
        diffs = Report.compare_fingerprints(fp1, fp2)
        self.assertTrue(any("config/presets changed" in d for d in diffs))

    def test_stable_finding_id(self):
        k1 = Report.make_finding_id("TAWOBA", r"Blades\Blades.osp", "Blades (3BA)", "T3 Base", "HyperBody@1.0", "cleavage")
        k2 = Report.make_finding_id("TAWOBA", "Blades/Blades.osp", "Blades (3BA)", "T3 Base", "HyperBody@1.0", "cleavage")
        self.assertEqual(k1, k2)
        self.assertEqual(k1, "TAWOBA/Blades/Blades.osp/Blades (3BA)/T3 Base/HyperBody@1.0/cleavage")

    def test_summary_report_line_cap_and_clean_diff(self):
        fp = Report.build_fingerprint(input_osps=["test.osp"], shape_hashes={"T3": "abc"})
        recs_a = [_rec(f"Set{i}", f"Shape{i}", conf=i + 1, maxd=0.1 * (i + 1)) for i in range(45)]
        recs_b = list(recs_a)
        recs_b[40] = _rec("Set40", "Shape40", conf=0, maxd=0.0)  # fix a visible top offender

        rep_a1 = Report.format_summary_report(recs_a, fp)
        rep_a2 = Report.format_summary_report(recs_a, fp)
        rep_b = Report.format_summary_report(recs_b, fp)

        self.assertEqual(rep_a1, rep_a2)
        self.assertLessEqual(len(rep_a1.splitlines()), 60)
        self.assertIn(fp["hash"], rep_a1)
        diff = [ln for ln in difflib.unified_diff(rep_a1.splitlines(), rep_b.splitlines(), lineterm="") if ln.startswith(("+", "-"))]
        self.assertTrue(any("Set40 / Shape40" in ln for ln in diff))
        self.assertFalse(any("Set43 / Shape43" in ln for ln in diff))

    def test_compare_report_and_regressions(self):
        fp_a = Report.build_fingerprint(input_osps=["test.osp"], check_mode="fast")
        fp_b = Report.build_fingerprint(input_osps=["test.osp"], check_mode="fast")
        recs_a = [
            _rec("Set1", "BadShape", conf=12, tris=8, maxd=0.8),
            _rec("Set2", "GoodShape", conf=0, tris=0, maxd=0.0),
            _rec("Set3", "SameShape", conf=2, tris=2, maxd=0.2),
        ]
        recs_b = [
            _rec("Set1", "BadShape", conf=3, tris=2, maxd=0.3),   # better
            _rec("Set2", "GoodShape", conf=4, tris=3, maxd=0.4),  # regression!
            _rec("Set3", "SameShape", conf=2, tris=2, maxd=0.2),  # same
        ]
        txt, summary = Report.format_compare_report(recs_a, recs_b, fp_a, fp_b)
        self.assertLessEqual(len(txt.splitlines()), 60)
        self.assertEqual(summary["better"], 1)
        self.assertEqual(summary["same"], 1)
        self.assertEqual(summary["worse"], 1)
        self.assertEqual(summary["regressions"], 1)
        self.assertIn("WORSE", txt)
        self.assertIn("BETTER", txt)

    def test_experiment_log_roundtrip(self):
        fp = Report.build_fingerprint(input_osps=["test.osp"])
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "experiments.jsonl")
            Report.append_experiment(
                log, "exp-001", "raise margin", "PENETRATION_MARGIN 0.46 -> 0.50",
                fp, fp, {"better": 2, "same": 5, "worse": 0, "regressions": 0}, "keep",
            )
            items = Report.load_experiments(log)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["id"], "exp-001")
            self.assertEqual(items[0]["verdict"], "keep")


if __name__ == "__main__":
    unittest.main()