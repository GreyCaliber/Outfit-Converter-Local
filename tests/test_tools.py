import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import Tools

OSP = (
    '<SliderSetInfo version="1">'
    '<SliderSet name="Set A"><DataFolder>Outfit</DataFolder><SourceFile>outfit.nif</SourceFile></SliderSet>'
    '<SliderSet name="Set B"><DataFolder>Outfit</DataFolder><SourceFile>outfit.nif</SourceFile></SliderSet>'
    "</SliderSetInfo>"
)
GROUPS = (
    '<?xml version="1.0"?><SliderGroups>'
    '<Group name="Outfits"><Member name="Set A"/><Member name="Set B"/><Member name="Gone"/></Group>'
    '<Group name="Dead"><Member name="Gone 2"/></Group>'
    "</SliderGroups>"
)


def _write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, **({"encoding": "utf-8"} if "b" not in mode else {})) as f:
        f.write(text)


def _run(argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = Tools.main(argv)
    return code, buf.getvalue()


def _make_mod(root, with_nif=True, extra_osp=None):
    bs = os.path.join(root, "CalienteTools", "BodySlide")
    _write(os.path.join(bs, "SliderSets", "x.osp"), OSP)
    if with_nif:
        _write(os.path.join(bs, "ShapeData", "Outfit", "outfit.nif"), b"nif", "wb")
    if extra_osp is not None:
        _write(os.path.join(bs, "SliderSets", "broken.osp"), extra_osp)
    _write(os.path.join(bs, "SliderGroups", "g.xml"), GROUPS)
    return bs


def _members(xml_path):
    root = ET.parse(xml_path).getroot()
    return {g.get("name"): [m.get("name") for m in g.findall("Member")] for g in root.findall("Group")}


class TestTools(unittest.TestCase):
    def test_slidersets_output_is_paste_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            osp = os.path.join(tmp, "x.osp")
            _write(osp, OSP)
            code, out = _run(["slidersets", osp])
            self.assertEqual(code, 0)
            self.assertIn("=== x.osp ===", out)
            self.assertIn('JSON path: "' + osp.replace("\\", "/") + '"', out)
            self.assertIn('  "Set A",', out)
            self.assertIn('  "Set B",', out)

    def test_clean_groups_removes_dead_members_and_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            bs = _make_mod(tmp)
            g = os.path.join(bs, "SliderGroups", "g.xml")
            code, out = _run(["clean-groups", tmp, "--dry-run"])
            self.assertEqual(code, 0)
            self.assertEqual(_members(g)["Outfits"], ["Set A", "Set B", "Gone"])  # dry run changed nothing
            code, out = _run(["clean-groups", tmp])
            self.assertEqual(code, 0)
            self.assertEqual(_members(g), {"Outfits": ["Set A", "Set B"]})

    def test_clean_groups_leaves_groups_alone_when_an_osp_cannot_be_parsed(self):
        with tempfile.TemporaryDirectory() as tmp:
            bs = _make_mod(tmp, extra_osp="<SliderSetInfo><oops")
            g = os.path.join(bs, "SliderGroups", "g.xml")
            code, out = _run(["clean-groups", tmp])
            self.assertEqual(code, 0)
            self.assertIn("could not be parsed", out)
            self.assertEqual(_members(g)["Outfits"], ["Set A", "Set B", "Gone"])

    def test_clean_groups_excludes_sets_with_missing_shapedata(self):
        with tempfile.TemporaryDirectory() as tmp:
            bs = _make_mod(tmp, with_nif=False)
            os.makedirs(os.path.join(bs, "ShapeData"), exist_ok=True)  # folder exists, NIF does not
            code, out = _run(["clean-groups", tmp])
            self.assertEqual(code, 0)
            self.assertFalse(os.path.exists(os.path.join(bs, "SliderGroups", "g.xml")))  # nothing valid left -> file removed

    def test_deploy_followers_dry_run_then_copy_with_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "src")
            _write(os.path.join(src, "femalebody_0.nif"), b"NEW0", "wb")
            _write(os.path.join(src, "femalebody.tri"), b"TRI", "wb")
            mod = os.path.join(tmp, "Follower")
            dst = os.path.join(mod, "meshes", "actors", "character", "Foo")
            _write(os.path.join(dst, "femalebody_0.nif"), b"OLD0", "wb")

            code, out = _run(["deploy-followers", mod, "--source", src, "--dry-run"])
            self.assertEqual(code, 0)
            self.assertIn("DRY-RUN", out)
            with open(os.path.join(dst, "femalebody_0.nif"), "rb") as f:
                self.assertEqual(f.read(), b"OLD0")

            code, out = _run(["deploy-followers", mod, "--source", src])
            self.assertEqual(code, 0)
            with open(os.path.join(dst, "femalebody_0.nif"), "rb") as f:
                self.assertEqual(f.read(), b"NEW0")
            with open(os.path.join(dst, "femalebody_0.nif.dv_bak"), "rb") as f:
                self.assertEqual(f.read(), b"OLD0")
            self.assertTrue(os.path.isfile(os.path.join(dst, "femalebody.tri")))

    def test_reconvert_resolves_pair_and_passes_kept_sets(self):
        try:
            import Converter
        except Exception as e:  # engine deps (pynifly) not installed here
            self.skipTest(f"Converter not importable: {e}")
        with tempfile.TemporaryDirectory() as tmp:
            orig = os.path.join(tmp, "Orig")
            conv = os.path.join(tmp, "Conv")
            _make_mod(orig)
            _make_mod(conv)
            Converter.write_marker_file(conv, orig)
            calls = []
            real_main = Converter.main
            Converter.main = lambda mods, **kw: calls.append((mods, kw)) or False
            try:
                had_errors = Tools.reconvert_main([conv])
            finally:
                Converter.main = real_main
            self.assertFalse(had_errors)
            self.assertEqual(len(calls), 1)
            mods, kw = calls[0]
            self.assertEqual([os.path.normcase(m) for m in mods], [os.path.normcase(orig)])
            self.assertEqual(kw["force_fresh"], True)
            self.assertEqual(kw["mo2_placement_override"], "KEEP")
            kept = kw["keep_slidersets_by_mod"][mods[0]]
            self.assertEqual(set(kept), {"Set A", "Set B"})


if __name__ == "__main__":
    unittest.main()
