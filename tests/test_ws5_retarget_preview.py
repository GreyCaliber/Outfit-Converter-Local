import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_retarget_preview as preview


class RetargetPreviewTests(unittest.TestCase):
    def test_selection_parity_allows_exact_verified_toggles(self):
        captured = dict(active_zaps=["A", "Zap Cloak", "B"], sliderset="Gorget")
        live = dict(active_zaps=["A", "B", "Zap Cape"], sliderset="Gorget")
        preview.require_native_selections(captured, live, ["Zap Cloak", "Zap Cape"])
        self.assertEqual(captured["active_zaps"], ["A", "Zap Cloak", "B"])
        self.assertEqual(live["active_zaps"], ["A", "B", "Zap Cape"])
        preview.require_native_selections(captured, captured, ())

        cases = (
            (live, (), "active_zaps"),
            (live, ("Zap Cloak",), "verified unrelated toggles"),
            (live, ("Zap Cloak", "Zap Cape", "Unused"), "verified unrelated toggles"),
            (live, ("Zap Cloak", "Zap Cape", "Zap Cape"), "unique names"),
            (dict(live, active_zaps=["B", "A", "Zap Cape"]), ("Zap Cloak", "Zap Cape"), "active_zaps"),
            (dict(live, active_zaps=["A", "A", "B", "Zap Cape"]), ("Zap Cloak", "Zap Cape"), "unique names"),
            (dict(live, active_zaps=tuple(live["active_zaps"])), ("Zap Cloak", "Zap Cape"), "active_zaps"),
            (dict(live, sliderset="Different"), ("Zap Cloak", "Zap Cape"), "sliderset"),
            (dict(live, extra=True), ("Zap Cloak", "Zap Cape"), "selections differs"),
        )
        for current, verified, message in cases:
            with self.subTest(current=current, verified=verified):
                with self.assertRaisesRegex(ValueError, message):
                    preview.require_native_selections(captured, current, verified)

    def test_reloaded_shadow_selections_remain_exact(self):
        captured = dict(active_zaps=["A"], sliderset="Gorget")
        live = dict(active_zaps=["A", "Zap Cloak"], sliderset="Gorget")
        cloth = dict(fields={}, zap=np.array([False]))
        state = dict(cloth=cloth, parts=[], info=captured, scores={}, scoring={}, block_map={},
                     capture=dict(guards=[], editable=[]))
        capture = dict(state["capture"], shape="Gorget", target="Gorget")
        context = (SimpleNamespace(verts=np.zeros((1, 3))), None, None, None, None)
        with (TemporaryDirectory() as directory,
              patch.object(preview.audit, "load_outfit", side_effect=[(cloth, [], live), (cloth, [], captured)]),
              patch.object(preview.feasibility, "pose_context", return_value=context),
              patch.object(preview, "check_candidate", return_value=({}, {}, (0., 0., 0.))),
              patch.object(preview.shutil, "copytree"),
              patch.object(preview.probe.ws5_native_correction, "_find_target_sliderset",
                           return_value=(None, dict(name="Gorget"), {})),
              patch.object(preview.shadow, "patch_blocks")):
            with self.assertRaisesRegex(ValueError, r"Reloaded candidate selections.active_zaps"):
                preview.export_retarget_preview(Path(directory), directory, capture, dict(poses={}), {}, state,
                                                Path("candidate.osd"), "test",
                                                verified_unrelated_zaps=["Zap Cloak"])

    def test_main_passes_only_latest_verified_toggle_names(self):
        for latest in ("old", "second"):
            with self.subTest(latest=latest), TemporaryDirectory() as directory:
                path = Path(directory)
                (path / "replay_cache").mkdir()
                selected = path / "candidate.osd"
                selected.touch()
                selection = str((path / "BuildSelection.xml").resolve())
                state = dict(capture=dict(shape="Gorget"))
                identity = dict(target=dict(osp="test.osp", slidersets=[]), fingerprint=dict(engine_hash="abcdef"),
                                inputs=dict(assets={selection: "old"}))
                expected = [hash_ for hash_ in ("first", latest) if hash_ != "old"]
                argv = ["ws5_retarget_preview.py", str(path), str(selected), "--verify-zaps"]

                def read_bundle(_, verify):
                    verify(identity)
                    return identity, state

                def run_probe():
                    preview.probe.Bench._create_unique_run_dir()
                    return preview.probe.ws5_native_correction.run(*[None] * 9)

                def export(*_, verified_unrelated_zaps):
                    return dict(label="test", scored_poses=27, contact_poses=0, spike_verts=0, peak_stretch=0.,
                                h9b_travel=dict(peak=0., rms=0.), changed_sliders=[], shadow_path="test",
                                verified_unrelated_zaps=list(verified_unrelated_zaps))

                with (patch.object(sys, "argv", argv),
                      patch.object(preview.probe.Bench, "find_build_selection_xml", return_value=selection),
                      patch.object(preview.cache, "dependencies",
                                   side_effect=[dict(assets={selection: hash_}) for hash_ in ("first", latest)]),
                      patch.object(preview, "check_capture_dependencies"),
                      patch.object(preview.cache, "read_bundle", side_effect=read_bundle),
                      patch.object(preview.cache, "restore", return_value=state),
                      patch.object(preview.feasibility, "pose_context"),
                      patch.object(preview, "check_candidate"),
                      patch.object(preview, "verify_zaps",
                                   side_effect=lambda *_, expected, **kw: dict(unrelated_zaps=[expected])) as verify,
                      patch.object(preview.probe.ws5_native_correction, "run", return_value={}),
                      patch.object(preview.probe.Bench, "_create_unique_run_dir", return_value=("test", path)),
                      patch.object(preview.probe, "main", side_effect=run_probe),
                      patch.object(preview, "export_retarget_preview", side_effect=export),
                      patch("builtins.print")):
                    preview.main()
                self.assertEqual([call.kwargs["expected"] for call in verify.call_args_list], expected)
                report = json.loads((path / "retarget_preview.json").read_text(encoding="utf-8"))
                self.assertEqual(report["verified_unrelated_zaps"], [] if latest == "old" else [latest])


if __name__ == "__main__":
    unittest.main()
