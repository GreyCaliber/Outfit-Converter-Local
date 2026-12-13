import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "bench"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import Bench
import Report


class _Tty(io.StringIO):
    def isatty(self):
        return True


class _NonTty(io.StringIO):
    def isatty(self):
        return False


@contextlib.contextmanager
def _fake_tty():
    """Bench.accept needs a real terminal; simulate one."""
    with mock.patch("sys.stdin", _Tty()), mock.patch("sys.stdout", _Tty()):
        yield


class TestBench(unittest.TestCase):
    def test_accept_requires_human_confirm_and_compare_catches_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = os.path.join(tmp, "runs")
            bases = os.path.join(tmp, "baselines")
            orig_runs, orig_bases = Bench.RUNS_DIR, Bench.BASELINES_DIR
            try:
                Bench.RUNS_DIR = runs
                Bench.BASELINES_DIR = bases

                fp = Report.build_fingerprint(input_osps=["a.osp"], check_mode="fast")
                good = [{"key": "M/a.osp/S/Sh", "sliderset": "S", "shape": "Sh", "pose_key": "HyperBody@1.0",
                         "pen_confirmed": 0, "pen_tris": 0, "pen_max": 0.0, "crush": 0, "stretch_edges": 0, "body_poke": 0}]
                worse = [{"key": "M/a.osp/S/Sh", "sliderset": "S", "shape": "Sh", "pose_key": "HyperBody@1.0",
                          "pen_confirmed": 5, "pen_tris": 3, "pen_max": 0.4, "crush": 0, "stretch_edges": 0, "body_poke": 0}]

                Report.save_run_json(os.path.join(runs, "r1", "scorecard.json"), good, fp, extra={"mode": "fast"})
                Report.save_run_json(os.path.join(runs, "latest.json"), good, fp, extra={"mode": "fast"})

                self.assertEqual(Bench.main(["accept", "latest"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                with mock.patch("sys.stdin", _NonTty()), mock.patch("sys.stdout", _Tty()):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                with _fake_tty(), mock.patch("builtins.input", return_value="yes"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                with _fake_tty(), mock.patch("builtins.input", return_value="ACCEPT"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 0)
                self.assertTrue(os.path.isfile(os.path.join(bases, "fast.json")))

                self.assertEqual(Bench.main(["compare"]), 0)

                Report.save_run_json(os.path.join(runs, "latest.json"), worse, fp, extra={"mode": "fast"})
                self.assertEqual(Bench.main(["compare"]), 1)
            finally:
                Bench.RUNS_DIR = orig_runs
                Bench.BASELINES_DIR = orig_bases

    def test_batch_grouping_merges_same_mod_filters(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod_a = os.path.join(tmp, "ModA")
            sets_a = os.path.join(mod_a, "CalienteTools", "BodySlide", "SliderSets")
            os.makedirs(sets_a)
            osp1 = os.path.join(sets_a, "One.osp")
            osp2 = os.path.join(sets_a, "Two.osp")
            for p in (osp1, osp2):
                with open(p, "w", encoding="utf-8") as f:
                    f.write("<SliderSetInfo></SliderSetInfo>")

            pack = {"osps": [
                {"path": osp1, "slidersets": ["SetA"]},
                {"path": osp1, "slidersets": ["SetB"]},
                {"path": osp2},
            ]}
            entries = Bench.normalize_test_entries(pack)
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[0]["slidersets"], {"SetA", "SetB"})
            self.assertIsNone(entries[1]["slidersets"])
            batches = Bench.group_converter_batches(entries)
            self.assertEqual(len(batches), 2)

    def test_add_command_adds_unique_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            osp = os.path.join(tmp, "Test.osp")
            with open(osp, "w", encoding="utf-8") as f:
                f.write("<SliderSetInfo/>")
            pack_path = os.path.join(tmp, "pack.json")
            with open(pack_path, "w", encoding="utf-8") as f:
                json.dump({"osps": []}, f)
            self.assertEqual(Bench.main(["--pack", pack_path, "add", osp, osp]), 0)
            with open(pack_path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(len(saved["osps"]), 1)

    def test_sweep_schedule_builds_base_plus_t_ww(self):
        base_defs = [
            {"name": "BustierXL", "base_weights": {"Breasts": 1.5, "NipBGone": 0.0}, "ww_weights": {"Breasts": 2.5, "Belly": 1.0}, "diagnostic": False},
            {"name": "WG1.2Only", "base_weights": {}, "ww_weights": {"Breasts": 2.5}, "diagnostic": True},
        ]
        t_vals, sched = Bench.build_sweep_schedule(base_defs, step=0.5)
        self.assertEqual(t_vals, [0.0, 0.5, 1.0])
        by_k = {e["pose_key"]: e for e in sched}
        self.assertAlmostEqual(by_k["BustierXL@0"]["weights"]["Breasts"], 1.5)
        self.assertAlmostEqual(by_k["BustierXL@0.5"]["weights"]["Breasts"], 2.75)
        self.assertAlmostEqual(by_k["BustierXL@1"]["weights"]["Breasts"], 4.0)
        self.assertNotIn("Belly", by_k["BustierXL@0"]["weights"])
        self.assertEqual(by_k["WG1.2Only@0"]["weights"], {})
        self.assertTrue(by_k["WG1.2Only@1"]["diagnostic"])


class TestIgnorePatterns(unittest.TestCase):
    def test_ignore_helper_shapes(self):
        self.assertTrue(Bench.is_ignored_helper_shape("coll_body_accurate"))
        self.assertTrue(Bench.is_ignored_helper_shape("coll_skirt"))
        self.assertTrue(Bench.is_ignored_helper_shape("VirtualGround"))
        self.assertFalse(Bench.is_ignored_helper_shape("QueenMarika_Dress"))


if __name__ == "__main__":
    unittest.main()