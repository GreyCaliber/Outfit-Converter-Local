"""Unit tests for Common.py helpers (no numpy/pynifly dependency)."""
import unittest

import Common


class TestCleanPathArg(unittest.TestCase):
    def test_preserves_windows_drive_roots(self):
        self.assertEqual(Common.clean_path_arg(r"D:\\"), "D:\\")
        self.assertEqual(Common.clean_path_arg(r'"D:\"'), "D:\\")
        self.assertEqual(Common.clean_path_arg("C:/"), "C:/")
        self.assertEqual(Common.clean_path_arg("C:///"), "C:/")

    def test_preserves_posix_root(self):
        self.assertEqual(Common.clean_path_arg("/"), "/")
        self.assertEqual(Common.clean_path_arg("///"), "/")

    def test_strips_normal_trailing_slashes_and_quotes(self):
        self.assertEqual(Common.clean_path_arg(r' "D:\Modlists\JOJ\" '), r"D:\Modlists\JOJ")
        self.assertEqual(Common.clean_path_arg("/tmp/out/"), "/tmp/out")
        self.assertEqual(Common.clean_path_arg("   "), "")
        self.assertEqual(Common.clean_path_arg("D:"), "D:")


if __name__ == "__main__":
    unittest.main()
