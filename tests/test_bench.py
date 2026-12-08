import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import Bench
import Metrics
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

                # Refused without --human-confirm
                self.assertEqual(Bench.main(["accept", "latest"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Refused when not on an interactive terminal, even with --human-confirm
                with mock.patch("sys.stdin", _NonTty()), mock.patch("sys.stdout", _Tty()):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Refused when the typed word is wrong
                with _fake_tty(), mock.patch("builtins.input", return_value="yes"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Succeeds with --human-confirm, a terminal and the typed word ACCEPT
                with _fake_tty(), mock.patch("builtins.input", return_value="ACCEPT"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 0)
                self.assertTrue(os.path.isfile(os.path.join(bases, "fast.json")))

                # Same vs baseline -> 0
                self.assertEqual(Bench.main(["compare"]), 0)

                # Regression vs baseline -> exit 1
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


class TestWP13Spikes(unittest.TestCase):
    def test_judge_version_1_1(self):
        self.assertEqual(Metrics.JUDGE_VERSION, "1.1")

    def test_single_flung_vertex(self):
        xs = np.arange(5, dtype=np.float64)
        ys = np.arange(5, dtype=np.float64)
        rest = np.array([[x, y, 0.0] for y in ys for x in xs])
        tris = []
        for j in range(4):
            for i in range(4):
                a = j * 5 + i
                tris.append([a, a + 1, a + 6])
                tris.append([a, a + 6, a + 5])
        tris = np.array(tris, dtype=np.int32)
        posed = rest.copy()
        posed[12, 2] += 10.0
        sp = Metrics.compute_spikes(rest, posed, tris=tris)
        self.assertEqual(sp["spike_verts"], 1)
        self.assertTrue(sp["spike_mask"][12])
        self.assertAlmostEqual(sp["spike_max_dev"], 10.0, places=5)


class TestWP15ChunkedQueries(unittest.TestCase):
    def test_chunked_signed_distance_bit_identical(self):
        radius = 10.0
        n_lat, n_lon = 10, 16
        verts = [[0.0, 0.0, radius]]
        for i in range(1, n_lat):
            phi = np.pi * i / n_lat
            for j in range(n_lon):
                th = 2.0 * np.pi * j / n_lon
                verts.append([radius * np.sin(phi) * np.cos(th), radius * np.sin(phi) * np.sin(th), radius * np.cos(phi)])
        verts.append([0.0, 0.0, -radius])
        verts = np.array(verts, dtype=np.float64)
        south = len(verts) - 1
        tris = []
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            tris.append([0, 1 + j, 1 + jn])
        for i in range(n_lat - 2):
            r0 = 1 + i * n_lon
            r1 = r0 + n_lon
            for j in range(n_lon):
                jn = (j + 1) % n_lon
                tris.append([r0 + j, r1 + j, r1 + jn])
                tris.append([r0 + j, r1 + jn, r0 + jn])
        last_r = 1 + (n_lat - 2) * n_lon
        for j in range(n_lon):
            jn = (j + 1) % n_lon
            tris.append([last_r + j, south, last_r + jn])
        tris = np.array(tris, dtype=np.int32)

        bsurf = Metrics.prepare_body_surface(verts, tris)
        pts = np.array([[0.0, 0.0, 15.0], [0.0, 12.0, 0.0], [5.0, 5.0, 5.0], [-12.0, 0.0, 0.0]])
        full = Metrics.query_signed_distance(pts, bsurf, chunk_size=1000)
        chunked = Metrics.query_signed_distance(pts, bsurf, chunk_size=2)
        for k in ("signed_dist", "min_dist", "is_viol", "confirmed", "suspect", "nearest_tri"):
            self.assertTrue(np.array_equal(full[k], chunked[k]))


class TestWP19IgnorePatterns(unittest.TestCase):
    def test_ignore_helper_shapes(self):
        self.assertTrue(Bench.is_ignored_helper_shape("coll_body_accurate"))
        self.assertTrue(Bench.is_ignored_helper_shape("coll_skirt"))
        self.assertTrue(Bench.is_ignored_helper_shape("VirtualGround"))
        self.assertFalse(Bench.is_ignored_helper_shape("QueenMarika_Dress"))


if __name__ == "__main__":
    unittest.main()