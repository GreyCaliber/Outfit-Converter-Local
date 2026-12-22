import copy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_gorget_restoration as trial


class RestorationTests(unittest.TestCase):
    def setUp(self):
        self.before = copy.deepcopy(trial.EXPECTED)
        self.after = copy.deepcopy(self.before)
        self.after["introduced"]["fold"] -= 1

    @staticmethod
    def masks(folds=(False, False)):
        return dict(spike=np.zeros(4, dtype=bool), fold=np.array(folds),
                    smear=np.zeros(2, dtype=bool), crush=np.zeros(2, dtype=bool))

    def test_bad_control_stops_before_patch_or_solver(self):
        row = dict(judge=dict(pen_confirmed=0, pen_tris=1, body_poke=0, spike_verts=0),
                   peak=3.999902, edge=None, masks=self.masks())
        scorer = SimpleNamespace(score=lambda _: {"pose": row}, poses=lambda _: [])
        state = dict(scoring={}, capture=dict(guards=[{"pose_key": str(i)} for i in range(27)]),
                     cloth=dict(fields={}, xf=None), block_map={})
        probe = SimpleNamespace(MorphEngine=SimpleNamespace(read_osd=lambda _: (1, {"edit": ()})))
        middle = [{"pose_key": str(i)} for i in range(27, 47)]
        quarters = [{"pose_key": str(i)} for i in range(47, 87)]
        identity = dict(run=trial.CAPTURE, fingerprint={})
        with (patch.object(trial.cache, "digest", return_value=trial.TRIM_SHA),
              patch.object(trial, "read_capture", return_value=(identity, state)),
              patch.object(trial.cache, "verify"),
              patch.object(trial.feasibility, "pose_context", return_value=tuple(range(12))),
              patch.object(trial, "midpoints", side_effect=[middle, quarters]),
              patch.object(trial.fit, "eligible_fields", return_value=["edit"]),
              patch.object(trial.fit, "decode_fields", return_value={}),
              patch.object(trial, "PanelScorer", return_value=scorer),
              patch.object(trial, "rank_patch") as rank,
              patch.object(trial, "solve_step") as solve):
            report = dict(status="blocked")
            with self.assertRaisesRegex(ValueError, "did not reproduce"):
                trial.screen(Path(), Path(), Path(), probe, True, report)
            rank.assert_not_called()
            solve.assert_not_called()
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["control"]["contact"]["pen_tris"], 1)

    def test_ranking_ties_and_group_closure_are_deterministic(self):
        tris = np.array([[0, 1, 2], [2, 3, 4]])
        edges = np.array([4]), np.array([5])
        args = tris, edges, [np.array([5, 6])], 8, {"pose": dict(fold=[1, 0], smear=[])}
        mask, ranked = trial.rank_patch(*args)
        self.assertEqual(list(ranked), [0, 1])
        self.assertEqual(np.flatnonzero(mask).tolist(), list(range(7)))
        np.testing.assert_array_equal(trial.rank_patch(*args)[0], mask)

    def test_shared_basis_locks_group_freezes_axis_and_uses_signed_weights(self):
        names = ["all", "one_missing"]
        disk = dict(all=np.ones((5, 3)), one_missing=np.ones((5, 3)))
        disk["one_missing"][1] = 0
        trim = {k: np.ones_like(v) for k, v in disk.items()}
        locked = np.array([False, False, False, True, False])
        freeze = np.array([False, True, False, False, False])
        schedule = [dict(weights={"all": -1.75, "one_missing": 2.}),
                    dict(weights={"all": 1.5})]
        basis, cols = trial.shared_basis(schedule, names, disk, trim, locked, freeze,
                                        [np.array([0, 1]), np.array([2, 3])], np.ones(5, dtype=bool))
        group_columns = [(i, axis, slider) for i, (vertices, axis, slider) in enumerate(cols)
                         if 0 in vertices]
        self.assertEqual([(axis, slider) for _, axis, slider in group_columns], [(1, 0), (2, 0)])
        col = basis.toarray()[:, group_columns[0][0]].reshape(2, 5, 3)
        np.testing.assert_array_equal(col[:, 0, 1], [-1.75, 1.5])
        np.testing.assert_array_equal(col[:, 1, 1], [-1.75, 1.5])
        self.assertFalse(basis.toarray().reshape(2, 5, 3, -1)[:, 2:4].any())

    def test_rotation_invariance_and_clean_neighbor_penalty(self):
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [1., 1., .4]])
        tris = np.array([[0, 1, 2], [2, 1, 3]])
        rotation = np.array([[0., 0., 1.], [1., 0., 0.], [0., 1., 0.]])
        energy = trial.GarmentEnergy(rest, tris, stiffness=12.)
        moved = rest.copy()
        moved[3, 2] += .3
        self.assertAlmostEqual(trial.energy_terms(energy, rest @ rotation + 2)[0], 0.)
        self.assertGreater(trial.energy_terms(energy, moved)[0], 0.)
        self.assertAlmostEqual(trial.energy_terms(energy, moved @ rotation)[0],
                               trial.energy_terms(energy, moved)[0])
        np.testing.assert_array_equal(trial.clean_faces(self.masks((True, False)), tris), [False, True])

    def test_one_lp_is_repeatable(self):
        rows, limits = [csr_matrix([[1., 0.]])], [np.array([.01])]
        first = trial.solve_step(np.array([-1., 2.]), rows, limits)
        second = trial.solve_step(np.array([-1., 2.]), rows, limits)
        self.assertTrue(first.success)
        np.testing.assert_array_equal(first.x, second.x)
        np.testing.assert_allclose(first.x, [.01, -.03])

    def test_same_count_id_swap_and_unchanged_h9b_totals_reject(self):
        old = {"pose": dict(masks=self.masks((True, False)))}
        new = {"pose": dict(masks=self.masks((False, True)))}
        ids = trial.changes(old, new)
        self.assertEqual(ids["pose"]["fold"], [1])
        self.assertIn("new defect identities versus trim", trial.decide(self.before, self.after, ids, {}, []))
        self.assertTrue(trial.decide(self.before, self.before, {}, {}, []))

    def test_slider_only_regression_rejects(self):
        old = {"edit": dict(masks=self.masks(), peak=1.)}
        new = {"edit": dict(masks=self.masks(), peak=1.000002)}
        self.assertIn("individual slider regressions",
                      trial.decide(self.before, self.after, {}, trial.slider_regressions(old, new), []))

    def test_triangle_and_poke_fail_with_clean_vertices(self):
        for key in ("pen_tris", "body_poke"):
            after = copy.deepcopy(self.after)
            after["contact"][key] = 1
            self.assertIn("contact or spikes", trial.decide(self.before, after, {}, {}, []))

    def test_unrounded_peak_fails(self):
        self.after["peak"] = 4.000001
        self.assertTrue(trial.decide(self.before, self.after, {}, {}, []))

    def test_screen_can_pass_with_pending_travel(self):
        self.assertIsNone(trial.audit.travel_policy({}, True)["passed"])
        self.assertEqual(trial.decide(self.before, self.after, {}, {}, []), [])

    def test_cli_publishes_only_a_passing_proposal(self):
        def fake_screen(capture, control, output, probe, verify_zaps, report):
            (output / "proposal.osd").write_bytes(b"test proposal")
            report.update(status=status)

        for status, code in (("passed", 0), ("rejected", 1)):
            with TemporaryDirectory() as folder:
                output = Path(folder) / "fresh"
                argv = ["ws5_gorget_restoration.py", "capture", "trim", "--verify-zaps", "--output", str(output)]
                probe = SimpleNamespace(peak_working_set_bytes=lambda: 100)
                with (patch.object(sys, "argv", argv),
                      patch.object(trial.ws5_cached, "load_probe", return_value=probe),
                      patch.object(trial, "screen", side_effect=fake_screen),
                      patch("builtins.print")):
                    self.assertEqual(trial.main(), code)
                self.assertEqual((output / "candidate.osd").exists(), code == 0)
                self.assertEqual((output / "proposal.osd").exists(), code != 0)
                self.assertEqual(json.loads((output / "screening.json").read_text())["status"], status)

    def test_serialization_and_fixed_field_drift(self):
        morph = trial.ws5_cached.load_probe().MorphEngine
        disk = dict(edit=np.array([[0., 0., .5], [0., 0., 1.], [0., 0., 0.]], dtype=np.float32),
                    fixed=np.ones((3, 3), dtype=np.float32))
        names = ["edit"]
        locks = np.array([True, False, False])
        patch_mask = np.array([False, True, False])
        correction = np.array([[[0., 0., 0.], [0., 0., .015625], [0., 0., 0.]]])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "proposal.osd"
            decoded = trial.fit.serialize(disk, correction, names, {"edit": {"invert": True}}, None, morph, path)
        self.assertEqual(decoded["edit"][1, 2], 1.015625)
        args = disk, disk, decoded, names, locks, locks, [], patch_mask
        self.assertEqual(trial.check_fields(*args)[0], [])
        decoded["fixed"] = decoded["fixed"].copy()
        decoded["fixed"][0, 0] += 1.
        issues, _, fixed = trial.check_fields(*args)
        self.assertFalse(fixed)
        self.assertIn("fixed fields changed", issues)


if __name__ == "__main__":
    unittest.main()
