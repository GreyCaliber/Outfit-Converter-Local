import io
import json
import os
import sys
import tempfile
import unittest
class _DummyStream(io.StringIO):
    def __init__(self, tty):
        super().__init__()
        self._tty = tty

    def isatty(self):
        return self._tty
from unittest.mock import MagicMock, patch
import xml.etree.ElementTree as ET

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if not os.path.isdir(os.path.join(ROOT, "io_scene_nifly")):
    sys.modules.setdefault("pyn", MagicMock())
    sys.modules.setdefault("pyn.pynifly", MagicMock())
    sys.modules.setdefault("pynifly", MagicMock())

import Bench
import Config
import Converter
import Fingerprint
import Golden
import Metrics
import Report


def _make_grid(nx=5, ny=5, spacing=1.0, z=0.0):
    xs = np.arange(nx, dtype=np.float64) * spacing
    ys = np.arange(ny, dtype=np.float64) * spacing
    verts = [[x, y, z] for y in ys for x in xs]
    tris = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b = a + 1
            c = a + nx
            d = c + 1
            tris.append([a, b, d])
            tris.append([a, d, c])
    return np.array(verts, dtype=np.float64), np.array(tris, dtype=np.int32)


def _make_uv_sphere(radius=10.0, center=(0.0, 0.0, 50.0), n_lat=14, n_lon=24):
    cx, cy, cz = center
    verts = [[cx, cy, cz + radius]]
    for i in range(1, n_lat):
        phi = np.pi * i / n_lat
        sp, cp = np.sin(phi), np.cos(phi)
        for j in range(n_lon):
            th = 2.0 * np.pi * j / n_lon
            verts.append([cx + radius * sp * np.cos(th), cy + radius * sp * np.sin(th), cz + radius * cp])
    verts.append([cx, cy, cz - radius])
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
    return verts, np.array(tris, dtype=np.int32)


def _make_record(
    key,
    pose_key="HyperPlus@1",
    n_contact=100,
    pen_confirmed=0,
    pen_tris=0,
    pen_max=0.0,
    spike_verts=0,
    spike_max_dev=0.0,
    crush=0,
    worst_edge_stretch=0.0,
    per_pose=None,
    mesh_hash="",
    delta_hash="",
):
    if per_pose is None:
        per_pose = [{
            "pose_key": pose_key,
            "n_contact": n_contact,
            "pen_confirmed": pen_confirmed,
            "pen_tris": pen_tris,
            "pen_max": pen_max,
            "spike_verts": spike_verts,
            "spike_max_dev": spike_max_dev,
            "crush": crush,
            "worst_edge_stretch": worst_edge_stretch,
        }]
    parts = key.split("/")
    return {
        "key": key,
        "mod": parts[0] if len(parts) > 0 else "Mod",
        "osp": parts[1] if len(parts) > 1 else "out.osp",
        "sliderset": parts[2] if len(parts) > 2 else "Set",
        "shape": parts[3] if len(parts) > 3 else key,
        "pose_key": pose_key,
        "n_contact": n_contact,
        "tris_count": 100,
        "pen_confirmed": pen_confirmed,
        "pen_suspect": 0,
        "pen_tris": pen_tris,
        "pen_max": pen_max,
        "spike_verts": spike_verts,
        "spike_max_dev": spike_max_dev,
        "crush": crush,
        "smear": 0,
        "body_poke": 0,
        "stretch_edges": 0,
        "worst_edge_stretch": worst_edge_stretch,
        "grow": 0.0,
        "mesh_hash": mesh_hash,
        "delta_hash": delta_hash,
        "per_pose": per_pose,
    }


class TestBench(unittest.TestCase):
    def test_accept_requires_human_confirm_tty_and_compare_catches_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            runs = os.path.join(tmp, "runs")
            bases = os.path.join(tmp, "baselines")
            pack_missing = os.path.join(tmp, "no_pack.json")
            fake_tty = _DummyStream(True)
            fake_pipe = _DummyStream(False)

            with patch.object(Bench, "RUNS_DIR", runs), patch.object(Bench, "BASELINES_DIR", bases):
                fp = Fingerprint.build_fingerprint(input_osps=["a.osp"], check_mode="fast")
                good = [_make_record("M/a.osp/S/Sh", pose_key="HyperBody@1.0", pen_confirmed=0)]
                worse = [_make_record("M/a.osp/S/Sh", pose_key="HyperBody@1.0", pen_confirmed=5, pen_tris=3, pen_max=0.4)]

                Report.save_run_json(os.path.join(runs, "r1", "scorecard.json"), good, fp, extra={"mode": "fast"})
                Report.save_run_json(os.path.join(runs, "latest.json"), good, fp, extra={"mode": "fast"})

                # Refused without --human-confirm
                self.assertEqual(Bench.main(["accept", "latest"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Refused without real TTY even when --human-confirm is set (WP16)
                with patch.object(sys, "stdin", fake_pipe), patch.object(sys, "stdout", fake_tty):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Refused if wrong word typed
                with patch.object(sys, "stdin", fake_tty), patch.object(sys, "stdout", fake_tty), patch("builtins.input", return_value="yes"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 2)
                self.assertFalse(os.path.isfile(os.path.join(bases, "fast.json")))

                # Succeeds with --human-confirm + TTY + exact ACCEPT
                with patch.object(sys, "stdin", fake_tty), patch.object(sys, "stdout", fake_tty), patch("builtins.input", return_value="ACCEPT"):
                    self.assertEqual(Bench.main(["accept", "latest", "--human-confirm"]), 0)
                self.assertTrue(os.path.isfile(os.path.join(bases, "fast.json")))

                # Same vs baseline -> 0
                self.assertEqual(Bench.main(["--pack", pack_missing, "compare"]), 0)

                # Regression vs baseline -> exit 1
                Report.save_run_json(os.path.join(runs, "latest.json"), worse, fp, extra={"mode": "fast"})
                self.assertEqual(Bench.main(["--pack", pack_missing, "compare"]), 1)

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
        rest, tris = _make_grid(5, 5, spacing=1.0)
        posed = rest.copy()
        posed[12, 2] += 10.0
        sp = Metrics.compute_spikes(rest, posed, tris=tris)
        self.assertEqual(sp["spike_verts"], 1)
        self.assertTrue(sp["spike_mask"][12])
        self.assertAlmostEqual(sp["spike_max_dev"], 10.0, places=5)

    def test_uniform_stretch_zero_spikes(self):
        rest, tris = _make_grid(5, 5, spacing=1.0)
        posed = rest * 4.1
        dist = Metrics.compute_distortion(rest, posed, tris)
        self.assertGreater(dist["stretch_edges"], 0)
        self.assertEqual(dist["spike_verts"], 0)

    def test_strap_stretched_along_length_zero_spikes(self):
        rest, tris = _make_grid(11, 2, spacing=1.0)
        posed = rest.copy()
        posed[:, 0] *= 4.5
        dist = Metrics.compute_distortion(rest, posed, tris)
        self.assertGreater(dist["stretch_edges"], 0)
        self.assertEqual(dist["spike_verts"], 0)

    def test_hem_small_noise_zero_spikes(self):
        rest, tris = _make_grid(5, 5, spacing=1.0)
        posed = rest.copy()
        posed[:, 2] += np.where((np.arange(len(rest)) % 2) == 0, 0.8, -0.8)
        sp = Metrics.compute_spikes(rest, posed, tris=tris)
        self.assertEqual(sp["spike_verts"], 0)


class TestWP15ChunkedQueries(unittest.TestCase):
    def test_chunked_signed_distance_bit_identical(self):
        b_verts, b_tris = _make_uv_sphere(radius=10.0, center=(0.0, 0.0, 50.0))
        bsurf = Metrics.prepare_body_surface(b_verts, b_tris)
        rng = np.random.default_rng(42)
        dirs = rng.normal(size=(500, 3))
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
        radii = rng.uniform(7.5, 13.0, size=(500, 1))
        pts = np.array([0.0, 0.0, 50.0]) + dirs * radii

        full = Metrics.query_signed_distance(pts, bsurf, chunk_size=100000)
        chunked = Metrics.query_signed_distance(pts, bsurf, chunk_size=17)
        for k in ("signed_dist", "min_dist", "is_viol", "confirmed", "suspect", "nearest_tri"):
            self.assertTrue(np.array_equal(full[k], chunked[k]), f"Mismatch in {k}")

    def test_chunked_body_poke_bit_identical(self):
        b_verts, b_tris = _make_uv_sphere(radius=10.0, center=(0.0, 0.0, 50.0))
        bsurf = Metrics.prepare_body_surface(b_verts, b_tris)
        c_verts, c_tris = _make_uv_sphere(radius=9.2, center=(0.0, 0.0, 50.0), n_lat=10, n_lon=16)

        full = Metrics._body_poke_mask(bsurf, c_verts, c_tris, chunk_size=100000)
        chunked = Metrics._body_poke_mask(bsurf, c_verts, c_tris, chunk_size=13)
        self.assertTrue(np.array_equal(full, chunked))


class TestWP14CompareV2(unittest.TestCase):
    def setUp(self):
        self.fp_a = {"hash": "aaa", "judge_version": "1.1", "check_mode": "fast", "inputs_hash": "i1", "engine_hash": "e1", "config_hash": "c1", "summary": "fp=aaa"}
        self.fp_b = {"hash": "bbb", "judge_version": "1.1", "check_mode": "fast", "inputs_hash": "i1", "engine_hash": "e1", "config_hash": "c2", "summary": "fp=bbb"}

    def test_drift_not_regression(self):
        a = [_make_record("M/a.osp/S/Sh", n_contact=1000, pen_confirmed=500)]
        b = [_make_record("M/a.osp/S/Sh", n_contact=1000, pen_confirmed=509)]
        st, is_reg = Report.classify_change(a[0], b[0])
        self.assertEqual(st, "drift")
        self.assertFalse(is_reg)
        _, s = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s["regressions"], 0)
        self.assertEqual(s["drift"], 1)

    def test_new_spike_permanent_and_temp_are_regressions(self):
        a = [_make_record("M/a.osp/S/Sh", pose_key="HyperBody@1", spike_verts=0)]
        b = [_make_record("M/a.osp/S/Sh", pose_key="HyperBody@1", spike_verts=1)]
        _, s1 = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s1["regressions"], 1)

        ta = [_make_record("M/a.osp/S/Sh", pose_key="DevourmentBelly@1", pen_confirmed=10, pen_max=5.0, spike_verts=0)]
        tb = [_make_record("M/a.osp/S/Sh", pose_key="DevourmentBelly@1", pen_confirmed=10, pen_max=5.0, spike_verts=1)]
        _, s2 = Report.format_compare_report(ta, tb, self.fp_a, self.fp_b)
        self.assertEqual(s2["regressions"], 1)

    def test_temp_pose_heavy_clipping_under_caps_passes_and_over_cap_fails(self):
        a = [_make_record("M/a.osp/S/Sh", pose_key="DevourmentBelly@1", n_contact=100, pen_confirmed=20, pen_max=12.0)]
        b = [_make_record("M/a.osp/S/Sh", pose_key="DevourmentBelly@1", n_contact=100, pen_confirmed=26, pen_max=15.0)]
        _, s_ok = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s_ok["regressions"], 0)

        a_bv = [_make_record("M/a.osp/S/Sh", pose_key="BVore@1", n_contact=100, pen_confirmed=10, pen_max=3.0)]
        b_bv = [_make_record("M/a.osp/S/Sh", pose_key="BVore@1", n_contact=100, pen_confirmed=15, pen_max=3.0)]
        _, s_bad = Report.format_compare_report(a_bv, b_bv, self.fp_a, self.fp_b)
        self.assertEqual(s_bad["regressions"], 1)

    def test_missing_shape_is_regression(self):
        a = [_make_record("M/a.osp/S/Sh1"), _make_record("M/a.osp/S/Sh2")]
        b = [_make_record("M/a.osp/S/Sh1")]
        txt, s = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s["missing"], 1)
        self.assertEqual(s["regressions"], 1)
        self.assertIn("MISS", txt)

    def test_non_worst_per_pose_regression_caught(self):
        pa = [
            {"pose_key": "HyperPlus@1", "n_contact": 200, "pen_confirmed": 100, "pen_tris": 50, "pen_max": 3.0, "spike_verts": 0, "crush": 0},
            {"pose_key": "WinterOnBustierXL@1", "n_contact": 200, "pen_confirmed": 10, "pen_tris": 5, "pen_max": 1.0, "spike_verts": 0, "crush": 0},
        ]
        pb = [
            {"pose_key": "HyperPlus@1", "n_contact": 200, "pen_confirmed": 100, "pen_tris": 50, "pen_max": 3.0, "spike_verts": 0, "crush": 0},
            {"pose_key": "WinterOnBustierXL@1", "n_contact": 200, "pen_confirmed": 30, "pen_tris": 15, "pen_max": 1.5, "spike_verts": 0, "crush": 0},
        ]
        a = [_make_record("M/a.osp/S/Sh", pose_key="HyperPlus@1", n_contact=200, pen_confirmed=100, per_pose=pa)]
        b = [_make_record("M/a.osp/S/Sh", pose_key="HyperPlus@1", n_contact=200, pen_confirmed=100, per_pose=pb)]
        _, s = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s["regressions"], 1)
        self.assertEqual(s["details"][0]["display_pose"], "WinterOnBustierXL@1")

    def test_identical_meshes_grouped(self):
        a = [
            _make_record("M/light.osp/Light/T1-strap", pen_confirmed=10, mesh_hash="mh1", delta_hash="dh1"),
            _make_record("M/med.osp/Med/T1-strap", pen_confirmed=10, mesh_hash="mh1", delta_hash="dh1"),
        ]
        b = [
            _make_record("M/light.osp/Light/T1-strap", pen_confirmed=30, mesh_hash="mh1", delta_hash="dh1"),
            _make_record("M/med.osp/Med/T1-strap", pen_confirmed=30, mesh_hash="mh1", delta_hash="dh1"),
        ]
        txt, s = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        self.assertEqual(s["matched"], 2)
        self.assertEqual(s["matched_grouped"], 1)
        self.assertEqual(s["regressions"], 1)
        self.assertIn("(+1)", txt)

    def test_report_max_60_lines_with_both_sections(self):
        a, b = [], []
        for i in range(40):
            a.append(_make_record(f"M/a.osp/S/Reg{i}", pen_confirmed=10))
            b.append(_make_record(f"M/a.osp/S/Reg{i}", pen_confirmed=30 + i))
        for i in range(40):
            a.append(_make_record(f"M/a.osp/S/Imp{i}", pen_confirmed=50 + i))
            b.append(_make_record(f"M/a.osp/S/Imp{i}", pen_confirmed=10))
        txt, s = Report.format_compare_report(a, b, self.fp_a, self.fp_b)
        lines = txt.splitlines()
        self.assertLessEqual(len(lines), 60)
        self.assertIn("-- Top improvements --", lines)
        self.assertEqual(len(s["details"]), 80)


class TestWP16WP17WP19SafetyAndHelpers(unittest.TestCase):
    def test_wp19_ignore_helper_patterns(self):
        self.assertTrue(Bench.is_ignored_helper_shape("coll_body_accurate"))
        self.assertTrue(Bench.is_ignored_helper_shape("coll_skirt"))
        self.assertTrue(Bench.is_ignored_helper_shape("VirtualGround"))
        self.assertFalse(Bench.is_ignored_helper_shape("QueenMarika_Dress"))

    def test_wp19_strip_ignored_shapes_from_sset(self):
        xml = (
            '<SliderSet name="Dress">'
            '<Shape target="Dress">Dress</Shape>'
            '<Shape target="coll_skirt">coll_skirt</Shape>'
            '<Slider name="Breasts">'
            '<Data name="DressBreasts" target="Dress">a.osd\\DressBreasts</Data>'
            '<Data name="SkirtBreasts" target="coll_skirt">a.osd\\SkirtBreasts</Data>'
            '</Slider>'
            '<Slider name="ProxyOnly">'
            '<Data name="SkirtOnly" target="coll_skirt">a.osd\\SkirtOnly</Data>'
            '</Slider>'
            '</SliderSet>'
        )
        sset = ET.fromstring(xml)
        Bench._strip_ignored_shapes_from_sset(sset, Bench.DEFAULT_IGNORE_SHAPE_PATTERNS)
        self.assertEqual([sh.text for sh in sset.findall("Shape")], ["Dress"])
        self.assertEqual([sl.get("name") for sl in sset.findall("Slider")], ["Breasts"])
        self.assertEqual([d.get("target") for d in sset.find("Slider").findall("Data")], ["Dress"])

    def test_wp16_preview_guard_and_no_mo2_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            preview_dir = os.path.join(tmp, "[NoDelete] DV Bench Preview")
            os.makedirs(preview_dir, exist_ok=True)
            with open(os.path.join(preview_dir, Converter.MARKER_FILE), "w", encoding="utf-8") as f:
                f.write("source=foo\n")
            pack = {"preview_mod_name": "[NoDelete] DV Bench Preview", "preview_group": "DV Bench Preview"}
            with patch.object(Config, "MODS_DIR", tmp):
                with self.assertRaises(ValueError):
                    Bench.refresh_preview_mod(pack, [], enable_mo2=False)

                os.remove(os.path.join(preview_dir, Converter.MARKER_FILE))
                with open(os.path.join(preview_dir, Bench.PREVIEW_MARKER), "w", encoding="utf-8") as f:
                    f.write("ok\n")
                with patch.object(Converter, "auto_enable_mod_in_mo2") as mock_mo2:
                    Bench.refresh_preview_mod(pack, [], enable_mo2=False)
                    mock_mo2.assert_not_called()

    def test_wp16_fingerprint_hashes_metrics_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            for fn in ("MorphEngine.py", "Converter.py", "Metrics.py", "Report.py"):
                with open(os.path.join(tmp, fn), "w", encoding="utf-8") as f:
                    f.write(f"# {fn}\n")
            fp1 = Fingerprint.build_fingerprint(input_osps=["a.osp"], repo_root=tmp)
            with open(os.path.join(tmp, "Metrics.py"), "w", encoding="utf-8") as f:
                f.write("# modified Metrics.py\n")
            fp2 = Fingerprint.build_fingerprint(input_osps=["a.osp"], repo_root=tmp)
            self.assertNotEqual(fp1["judge_hash"], fp2["judge_hash"])
            self.assertNotEqual(fp1["hash"], fp2["hash"])
            self.assertTrue(any("judge_code changed" in d for d in Fingerprint.compare_fingerprints(fp1, fp2)))

    def test_wp17_golden_hash_and_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            bs = os.path.join(tmp, "CalienteTools", "BodySlide")
            os.makedirs(os.path.join(bs, "SliderSets"), exist_ok=True)
            os.makedirs(os.path.join(bs, "ShapeData"), exist_ok=True)
            os.makedirs(os.path.join(bs, "_WorkOSPs"), exist_ok=True)
            with open(os.path.join(bs, "SliderSets", "a.osp"), "wb") as f:
                f.write(b"<SliderSetInfo/>")
            with open(os.path.join(bs, "ShapeData", "a.osd"), "wb") as f:
                f.write(b"\x00DSOtest")
            with open(os.path.join(bs, "_WorkOSPs", "ignored.osp"), "wb") as f:
                f.write(b"ignored")

            h1 = Golden.hash_output_tree(tmp)
            self.assertEqual(sorted(h1.keys()), ["ShapeData/a.osd", "SliderSets/a.osp"])

            with open(os.path.join(bs, "ShapeData", "a.osd"), "wb") as f:
                f.write(b"\x00DSOmutated")
            h2 = Golden.hash_output_tree(tmp)
            diff = Golden.compare_file_hashes(h1, h2)
            self.assertFalse(diff["match"])
            self.assertEqual(len(diff["changed"]), 1)
            self.assertEqual(diff["changed"][0]["file"], "ShapeData/a.osd")


if __name__ == "__main__":
    unittest.main()