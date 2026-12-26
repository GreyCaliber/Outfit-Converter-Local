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

    def test_compare_gates_body_poke_overhang_fold_and_collar_stretch(self):
        fp = Report.build_fingerprint(input_osps=["test.osp"], check_mode="fast")
        base_a = dict(_rec("Set1", "Breastplate"), pen_overhang=0, fold_tris=0, worst_edge_stretch=2.0)
        poke_b = dict(_rec("Set1", "Breastplate", poke=45), pen_overhang=0, fold_tris=0, worst_edge_stretch=2.0)
        _, s_poke = Report.format_compare_report([base_a], [poke_b], fp, fp)
        self.assertEqual(s_poke["regressions"], 1)

        tear_b = dict(_rec("Set1", "Breastplate"), pen_overhang=0, fold_tris=0, worst_edge_stretch=7.5)
        _, s_tear = Report.format_compare_report([base_a], [tear_b], fp, fp)
        self.assertEqual(s_tear["regressions"], 1)

        fold_b = dict(_rec("Set1", "Breastplate"), pen_overhang=0, fold_tris=3, worst_edge_stretch=2.0)
        _, s_fold = Report.format_compare_report([base_a], [fold_b], fp, fp)
        self.assertEqual(s_fold["regressions"], 1)

    def test_compare_sweep_gates_earlier_fail_and_ignores_diagnostic_bases(self):
        fp = Report.build_fingerprint(input_osps=["test.osp"], check_mode="sweep:0.1:active")
        a = _rec("Set1", "Plate")
        a["sweep"] = {
            "BustierXL": {"diagnostic": False, "worst": {"pen_confirmed": 5, "pen_max": 0.5, "float_n": 2}, "first_fail_t": {"Conf": 0.8, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": 0.8}},
            "WG1.2Only": {"diagnostic": True, "worst": {"pen_confirmed": 0, "pen_max": 0.0, "float_n": 0}, "first_fail_t": {"Conf": None, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": None}},
        }
        b_reg = _rec("Set1", "Plate")
        b_reg["sweep"] = {
            "BustierXL": {"diagnostic": False, "worst": {"pen_confirmed": 5, "pen_max": 0.5, "float_n": 2}, "first_fail_t": {"Conf": 0.5, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": 0.5}},
            "WG1.2Only": {"diagnostic": True, "worst": {"pen_confirmed": 0, "pen_max": 0.0, "float_n": 0}, "first_fail_t": {"Conf": None, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": None}},
        }
        _, sum_reg = Report.format_compare_report([a], [b_reg], fp, fp)
        self.assertEqual(sum_reg["regressions"], 1)

        b_diag_only = _rec("Set1", "Plate")
        b_diag_only["sweep"] = {
            "BustierXL": a["sweep"]["BustierXL"],
            "WG1.2Only": {"diagnostic": True, "worst": {"pen_confirmed": 12, "pen_max": 0.9, "float_n": 0}, "first_fail_t": {"Conf": 0.3, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": 0.3}},
        }
        _, sum_diag = Report.format_compare_report([a], [b_diag_only], fp, fp)
        self.assertEqual(sum_diag["regressions"], 0)

        rep = Report.format_sweep_report([b_reg], fp, runtime_s=1.2)
        self.assertLessEqual(len(rep.splitlines()), 60)
        self.assertIn("Diagnostic (non-gating)", rep)

        a_imp = _rec("Set1", "Plate", conf=0, tris=0, maxd=0.0)
        a_imp["sweep"] = {
            "BustierXL": {"diagnostic": False, "worst": {"pen_confirmed": 5, "pen_max": 0.5, "float_n": 2}, "first_fail_t": {"Conf": 0.5, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": 0.5}},
        }
        b_mixed = _rec("Set1", "Plate", conf=4, tris=3, maxd=0.4)
        b_mixed["sweep"] = {
            "BustierXL": {"diagnostic": False, "worst": {"pen_confirmed": 5, "pen_max": 0.5, "float_n": 2}, "first_fail_t": {"Conf": 0.9, "body_poke": None, "Spk": None, "Crsh": None, "stretch": None, "any": 0.9}},
        }
        status_mixed, is_reg_mixed = Report.classify_change(a_imp, b_mixed)
        self.assertEqual((status_mixed, is_reg_mixed), ("mixed", True))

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

    def test_dir_m_flag_fingerprint(self):
        from types import SimpleNamespace
        off_cfg = SimpleNamespace(ENABLE_STRESS_DIR_M_SMOOTH=False)
        on_cfg = SimpleNamespace(ENABLE_STRESS_DIR_M_SMOOTH=True)
        off_payload = Report.build_config_payload(config_mod=off_cfg)
        on_payload = Report.build_config_payload(config_mod=on_cfg)
        self.assertNotIn("ENABLE_STRESS_DIR_M_SMOOTH", off_payload)
        self.assertIs(on_payload["ENABLE_STRESS_DIR_M_SMOOTH"], True)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["config_hash"],
        )

    def test_active_set_clear_flag_fingerprint(self):
        from types import SimpleNamespace
        off_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=False)
        on_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True)
        trials = [SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ACTIVE_SET_TRIAL=t)
                  for t in ("C4b", "C4c", "C4d")]
        self.assertEqual(Report.build_config_payload(trials[0]), Report.build_config_payload(on_cfg))
        self.assertEqual(len({Report.build_fingerprint(config_mod=t)["config_hash"] for t in trials}), 3)
        off_payload = Report.build_config_payload(config_mod=off_cfg)
        on_payload = Report.build_config_payload(config_mod=on_cfg)
        self.assertNotIn("ENABLE_ACTIVE_SET_CLEAR", off_payload)
        self.assertIs(on_payload["ENABLE_ACTIVE_SET_CLEAR"], True)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["config_hash"],
        )
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["engine_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["engine_hash"],
        )

    def test_dir_m_mag_cap_flag_fingerprint(self):
        from types import SimpleNamespace
        off_cfg = SimpleNamespace(ENABLE_DIR_M_MAG_CAP=False)
        on_cfg = SimpleNamespace(ENABLE_DIR_M_MAG_CAP=True)
        off_payload = Report.build_config_payload(config_mod=off_cfg)
        on_payload = Report.build_config_payload(config_mod=on_cfg)
        self.assertNotIn("ENABLE_DIR_M_MAG_CAP", off_payload)
        self.assertIs(on_payload["ENABLE_DIR_M_MAG_CAP"], True)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["config_hash"],
        )

    def test_coarse_pass_c_normal_proj_flag_fingerprint(self):
        from types import SimpleNamespace
        off_cfg = SimpleNamespace(ENABLE_COARSE_PASS_C_NORMAL_PROJ=False)
        on_cfg = SimpleNamespace(ENABLE_COARSE_PASS_C_NORMAL_PROJ=True)
        off_payload = Report.build_config_payload(config_mod=off_cfg)
        on_payload = Report.build_config_payload(config_mod=on_cfg)
        self.assertNotIn("ENABLE_COARSE_PASS_C_NORMAL_PROJ", off_payload)
        self.assertIs(on_payload["ENABLE_COARSE_PASS_C_NORMAL_PROJ"], True)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["config_hash"],
        )

    def test_active_set_clear_max_rounds_fingerprint(self):
        from types import SimpleNamespace
        def_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ACTIVE_SET_CLEAR_MAX_ROUNDS=2)
        hi_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ACTIVE_SET_CLEAR_MAX_ROUNDS=4)
        self.assertNotIn("ACTIVE_SET_CLEAR_MAX_ROUNDS", Report.build_config_payload(config_mod=def_cfg))
        self.assertEqual(Report.build_config_payload(config_mod=hi_cfg)["ACTIVE_SET_CLEAR_MAX_ROUNDS"], 4)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=def_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=hi_cfg)["config_hash"],
        )

    def test_asc_pose_level_tier3_flag_fingerprint(self):
        from types import SimpleNamespace
        off_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ENABLE_ASC_POSE_LEVEL_TIER3=False)
        on_cfg = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ENABLE_ASC_POSE_LEVEL_TIER3=True)
        asc_off = SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=False, ENABLE_ASC_POSE_LEVEL_TIER3=True)
        self.assertNotIn("ENABLE_ASC_POSE_LEVEL_TIER3", Report.build_config_payload(config_mod=off_cfg))
        self.assertNotIn("ENABLE_ASC_POSE_LEVEL_TIER3", Report.build_config_payload(config_mod=asc_off))
        self.assertIs(Report.build_config_payload(config_mod=on_cfg)["ENABLE_ASC_POSE_LEVEL_TIER3"], True)
        self.assertNotEqual(
            Report.build_fingerprint(config_mod=off_cfg)["config_hash"],
            Report.build_fingerprint(config_mod=on_cfg)["config_hash"],
        )


if __name__ == "__main__":
    unittest.main()