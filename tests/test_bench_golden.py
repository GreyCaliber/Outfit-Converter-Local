import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "bench"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

import Bench


def _tree(root, files):
    for rel, data in files.items():
        p = os.path.join(root, "CalienteTools", "BodySlide", *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


class TestGoldenHelpers(unittest.TestCase):
    def test_hash_tree_covers_only_osp_and_osd_and_skips_workosps(self):
        with tempfile.TemporaryDirectory() as tmp:
            _tree(tmp, {
                "SliderSets/a.osp": b"1", "ShapeData/Out/a.osd": b"2", "ShapeData/Out/a.nif": b"3",
                "_WorkOSPs/b.osp": b"4", "SliderGroups/g.xml": b"5",
            })
            files = Bench.hash_output_tree(tmp)
            self.assertEqual(sorted(files), ["ShapeData/Out/a.osd", "SliderSets/a.osp"])
            self.assertEqual(files["SliderSets/a.osp"]["size"], 1)

    def test_hash_tree_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                Bench.hash_output_tree(tmp)
            _tree(tmp, {"SliderGroups/g.xml": b"x"})
            with self.assertRaises(RuntimeError):
                Bench.hash_output_tree(tmp)

    def test_compare_detects_changed_missing_and_extra(self):
        a = {"x": {"sha256": "1", "size": 1}, "y": {"sha256": "2", "size": 1}, "z": {"sha256": "3", "size": 1}}
        b = {"x": {"sha256": "1", "size": 1}, "y": {"sha256": "9", "size": 1}, "w": {"sha256": "4", "size": 1}}
        d = Bench.compare_file_hashes(a, b)
        self.assertFalse(d["match"])
        self.assertEqual(d["matched"], 1)
        self.assertEqual([c["file"] for c in d["changed"]], ["y"])
        self.assertEqual(d["missing"], ["z"])
        self.assertEqual(d["extra"], ["w"])
        self.assertIn("MISSING: z", Bench.format_diff_report(d))
        self.assertTrue(Bench.compare_file_hashes(a, dict(a))["match"])

    def test_record_is_refused_without_human_confirm(self):
        self.assertEqual(Bench.main(["golden", "record"]), 2)

    def test_check_without_a_recorded_golden_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            orig = Bench.GOLDEN_DIR
            try:
                Bench.GOLDEN_DIR = tmp
                with self.assertRaises(FileNotFoundError):
                    Bench.main(["golden", "check", "--name", "nope"])
            finally:
                Bench.GOLDEN_DIR = orig


if __name__ == "__main__":
    unittest.main()