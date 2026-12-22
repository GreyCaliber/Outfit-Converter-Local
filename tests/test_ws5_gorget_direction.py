from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bench import Metrics
from test_metrics import make_front_cap, make_uv_sphere
import ws5_gorget_direction as direction
import ws5_gorget_restoration as restoration


class GorgetDirectionTests(unittest.TestCase):
    def test_source_hash_mismatch_stops_before_capture_read(self):
        with (patch.object(restoration.cache, "digest", side_effect=[restoration.TRIM_SHA, "wrong"]),
              patch.object(restoration, "read_capture") as read):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                direction.screen(Path(), Path(), Path(), Path(), None, True, {})
        read.assert_not_called()

    def test_fast_float_counts_match_frozen_judge(self):
        body, body_tris = make_uv_sphere(10., 18, 36)
        surface = Metrics.prepare_body_surface(body, body_tris)
        rest, tris = make_front_cap(10.4)
        posed = rest.astype(np.float32)
        posed[:5] *= 1.05
        posed[-5:] *= 1.10
        oracle = Metrics.build_rest_oracle(rest, tris, surface)
        oracle["vert_ok"][:2] = False
        oracle["rest_dist"][-2:] = 10.
        scorer = SimpleNamespace(probe=SimpleNamespace(Metrics=Metrics), oracle=oracle,
                                 panel=[dict(pose_key="raised")], surfaces=[surface],
                                 scoring=dict(float_margin=.15, contact_r=1., eps=.05))
        scored = Metrics.score_shape_pose(rest, posed, tris, surface, oracle, **scorer.scoring)
        ids = direction.float_ids(scorer, [posed])
        self.assertGreater(scored.float_n, 0)
        self.assertGreater(len(rest), scored.float_n)
        self.assertFalse({0, 1, len(rest) - 2, len(rest) - 1}.intersection(ids["raised"]))
        direction.assert_float_parity(ids, {"raised": dict(judge=dict(float_n=scored.float_n))})

    def test_all_scales_have_diagnostics_only_viable_scales_get_full_judge(self):
        guard, half, quarter = ([dict(pose_key=str(i)) for i in range(lo, hi)]
                                for lo, hi in ((0, 27), (27, 47), (47, 87)))
        panel = [*guard, *half, *quarter]
        disk = dict(edit=np.full((3, 3), .125))
        trim = dict(edit=np.full((3, 3), .25))
        proposal = dict(edit=trim["edit"].copy())
        proposal["edit"][1, 0] += .125
        state = dict(scoring={}, capture=dict(guards=guard), cloth=dict(fields=disk, xf=None), block_map={})
        context = (SimpleNamespace(verts=np.ones((3, 3))), *[None] * 7,
                   np.zeros(3, bool), np.zeros(3, bool), [])
        dims = dict(spike=[0, 0, 0], fold=[0, 0], smear=[0, 0], crush=[0, 0])
        recorded = []

        def masks(pose):
            current = {key: np.array(values, bool) for key, values in dims.items()}
            if pose[0, 0] == .25:
                current["fold"][0] = pose[1, 0] == .25
                current["fold"][1] = pose[1, 0] == .3125
            return current

        def score(poses):
            value = poses[0][1, 0]
            recorded.append(value)
            return {spec["pose_key"]: dict(masks=masks(pose), peak=3.999902, edge=None,
                                          judge=dict.fromkeys((*restoration.CONTACT, "spike_verts", "float_n",
                                                               "mid_cross"), 0))
                    for spec, pose in zip(panel, poses)}

        def serialize(fields, correction, names, mapping, xf, morph, path):
            path.write_bytes(correction.tobytes())
            return dict(edit=(fields["edit"] + correction[0]).astype(np.float32))

        def digest(path):
            return {Path("trim"): restoration.TRIM_SHA, Path("proposal"): direction.PROPOSAL_SHA}.get(path, path.name)

        metrics = SimpleNamespace(count_bad_edges=lambda *args: (0, 3.999902))
        probe = SimpleNamespace(Metrics=metrics, MorphEngine=SimpleNamespace(read_osd=lambda _: (1, {"edit": ()})))
        scorer = SimpleNamespace(probe=probe, panel=panel, edges=([], []), rest=np.ones((3, 3)),
                                 tris=np.array([[0, 1, 2], [0, 2, 1]]), valid=np.ones(2, bool),
                                 poses=lambda fields: [fields["edit"]] * 87, masks=masks, score=score,
                                 sliders=lambda *_: {"edit": dict(masks=masks(disk["edit"]), peak=0.)})
        expected = dict(restoration.EXPECTED, introduced=dict(spike=0, fold=87, smear=0, crush=0))

        def floats(_, poses):
            # Geometry passes at quarter scale. A float at one pose vetoes it.
            return {spec["pose_key"]: [1] if spec["pose_key"] == "12" and poses[0][1, 0] == .28125 else []
                    for spec in panel}

        patches = (
            patch.object(restoration, "EXPECTED", expected),
            patch.object(restoration.cache, "digest", side_effect=digest),
            patch.object(restoration.cache, "verify"),
            patch.object(restoration, "read_capture", return_value=(dict(run="test", fingerprint={}), state)),
            patch.object(restoration.feasibility, "pose_context", return_value=context),
            patch.object(restoration, "midpoints", side_effect=[half, quarter]),
            patch.object(restoration.fit, "eligible_fields", return_value=["edit"]),
            patch.object(restoration.fit, "decode_fields", side_effect=[trim, proposal]),
            patch.object(restoration, "PanelScorer", return_value=scorer),
            patch.object(restoration, "rank_patch", return_value=(np.ones(3, bool), {})),
            patch.object(restoration, "shared_basis", return_value=(None, [(np.array([1]), 0, 0)])),
            patch.object(direction, "GarmentEnergy"),
            patch.object(restoration, "evaluate_energy", side_effect=lambda *args: (1. - np.max(args[-2]), None)),
            patch.object(direction, "float_ids", side_effect=floats),
            patch.object(restoration.audit, "supported_pre_stress", return_value=(disk, None)),
            patch.object(restoration.audit, "audit", return_value=dict(travel_policy=dict(passed=None))),
        )
        with TemporaryDirectory() as folder, ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            write = stack.enter_context(patch.object(restoration.fit, "serialize", side_effect=serialize))
            output = Path(folder)
            report = {}
            direction.screen(Path("capture"), Path("trim"), Path("proposal"), output, probe, True, report)
            self.assertEqual(write.call_count, 8)
            self.assertTrue((output / "candidate.osd").is_file())
            self.assertEqual(len(list(output.glob("*.osd"))), 8)
            self.assertFalse((output / "trial_1_8.osd").exists())

        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["selected_divisor"], 8)
        self.assertEqual([row["divisor"] for row in report["trials"]], list(direction.DENOMINATORS))
        first, second, *remaining = report["trials"]
        self.assertEqual(first["new_ids_vs_trim"]["12"]["fold"], [1])
        self.assertEqual(first["cleared_ids_vs_trim"]["12"]["fold"], [0])
        self.assertEqual(second["float_regressions"], ["12"])
        self.assertFalse(first["full_judge"])
        self.assertFalse(second["full_judge"])
        self.assertTrue(all(row["full_judge"] and row["status"] == "passed" for row in remaining))
        self.assertEqual(recorded, [.25] + [.25 + .125 / divisor for divisor in direction.DENOMINATORS[2:]])


if __name__ == "__main__":
    unittest.main()
