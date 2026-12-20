import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import ws5_cached
import ws5_edge_relief
import ws5_edge_replay
import ws5_smear_refit
import ws5_spike_relax as trial


class ClearanceStepTests(unittest.TestCase):
    def test_smear_refit_preserves_combined_motion(self):
        metrics = ws5_cached.load_probe().Metrics
        verts = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        fields = np.zeros((2, 3, 3))
        fields[0, 1, 0] = 2.99
        edits = np.zeros_like(fields)
        edits[:, 1, 0] = [.04, .02]
        fitted, history = ws5_smear_refit.solve_steps(
            verts, fields, np.array([[0, 1, 2]]), metrics, np.array([[1., 1.]]),
            np.any(edits != 0., axis=2), np.zeros(3, dtype=bool), edits,
        )
        self.assertEqual([r["new_smear"] for r in history], [1, 0])
        np.testing.assert_allclose(fitted.sum(axis=0), edits.sum(axis=0), atol=1e-12)
        self.assertFalse(np.any(fitted[:, [0, 2]]))

    def test_redistribution_recovers_motion_using_existing_rows(self):
        weights = np.array([[1., 1., 0.], [1., 0., 1.]])
        edits = np.zeros((3, 2, 3))
        edits[:, 0, 1] = [2., 1., 3.]
        fixed = np.array([True, False, False])
        output = ws5_edge_replay.redistribute_excluded(edits, weights, fixed)
        np.testing.assert_array_equal(output[:, 0, 1], [0., 3., 5.])
        np.testing.assert_array_equal(output[:, 1], 0.)
        edits[2, 0, 1] = 0.
        with self.assertRaises(trial.slider_fit.NoSliderDirection):
            ws5_edge_replay.redistribute_excluded(edits, weights, fixed)

    def test_pin_replayed_edits_preserves_focus_and_existing_support(self):
        focus = dict(pose_key="BustierXL@1", weights={"A": 2., "B": -1.})
        plus = dict(pose_key="PlusOnBaphomet@1", weights={"A": 1., "B": 1.})
        edits = np.zeros((2, 2, 3))
        edits[:, 0, 1] = [2., 1.]
        edits[0, 1, 1] = 1.
        output, pins, dropped = ws5_edge_replay.pin_replayed_edits(edits, ["A", "B"], [focus, plus], focus)
        self.assertEqual(pins, [plus])
        self.assertEqual(dropped, [1])
        np.testing.assert_allclose(output[:, 0, 1], [1., -1.])
        np.testing.assert_array_equal(output[:, 1], 0.)

    def test_containment_keeps_incoming_difference_outside_patch(self):
        control_before = np.array([[1., 2., 3.], [4., 5., 6.]], dtype=np.float32)
        control_after = control_before + np.array([[0., 0., 1.], [0., 1., 0.]], dtype=np.float32)
        incoming = control_before + 2.
        smoothed = incoming + 3.
        original_inside = smoothed[0].copy()
        ws5_edge_replay.keep_control_smoothing(
            "1", incoming, smoothed,
            {"1/after_contacts": control_before, "1/after_smoothing": control_after},
            np.array([False, True]),
        )
        np.testing.assert_array_equal(smoothed[0], original_inside)
        np.testing.assert_array_equal(smoothed[1] - control_after[1], incoming[1] - control_before[1])

    def test_smoothing_increment_excludes_inherited_motion(self):
        zero = np.zeros((3, 3))
        contact = zero.copy()
        contact[0, 1] = 1.
        smooth = contact.copy()
        smooth[2, 1] = 2.
        restored = smooth.copy()
        restored[0, 1] = 0.
        stages = ["1/" + k for k in ("after_contacts", "after_smoothing",
                                      "after_contact_restores", "after_smoothing_and_restores")]
        report = ws5_edge_replay.smoothing_increments(
            dict.fromkeys(stages, zero), dict(zip(stages, (contact, smooth, restored, restored))),
            (np.array([0, 1]), np.array([1, 2])), [0],
        )
        counts = [(p["vertices"], p["outside_seed_ring"]) for p in report["phases"].values()]
        self.assertEqual(counts, [(1, 1), (1, 0), (0, 0)])

    def test_winter_phase_split_subtracts_inherited_changes(self):
        zero = np.zeros((3, 3))
        entry = zero.copy()
        entry[0, 1] = 1.
        after = entry.copy()
        after[2, 1] = 2.
        prefix = "WinterOnBustier/1/"
        stages = ("residual_2_input", "before_midline", "before_bridge")
        control = {prefix + stage: zero for stage in stages}
        candidate = dict(zip((prefix + stage for stage in stages), (entry, after, after)))
        report = ws5_edge_replay.first_winter_changes(
            control, candidate, {"second_residual": zero}, {"second_residual": after},
            (np.array([0, 1]), np.array([1, 2])), [0],
        )
        self.assertEqual(report["redistribution"]["outside_seed_ring"], 1)
        self.assertEqual(report["redistribution"]["vertices"], 1)
        self.assertEqual(report["midline"]["vertices"], 0)
        self.assertEqual(report["second_residual"]["vertices"], 2)

    def test_phase_comparison_tracks_new_motion_outside_seed_ring(self):
        zero = np.zeros((3, 3))
        entry = zero.copy()
        entry[0, 1] = 1.
        final = entry.copy()
        final[2, 1] = 2.
        control = {"Winter/1/entry": zero, "Winter/1/exit": zero, "pose_stretch/01": zero}
        candidate = {"Winter/1/entry": entry, "Winter/1/exit": final}
        audit = ws5_edge_replay.compare_phases(control, candidate, (np.array([0, 1]), np.array([1, 2])), [0])
        self.assertEqual(audit["control_only"], ["pose_stretch/01"])
        row = audit["phases"]["Winter/1/exit"]
        self.assertEqual((row["vertices"], row["outside_seed_ring"], row["incremental_vertices"]), (2, 1, 1))
        self.assertEqual(row["incremental_norm"], 2.)

    def test_shared_push_conserves_change_and_excludes_closing_or_frozen_neighbors(self):
        push = np.zeros((6, 3), dtype=np.float32)
        push[:, 0] = [1., 5., 3., -2., 6., 7.]
        frozen = np.array([False, False, False, False, True, False])
        change = np.array([-2., 0., 0.])
        out, shares = ws5_edge_replay.share_opening(push, change, 0, 1, [0, 2, 3, 4], frozen)
        self.assertEqual(shares, {1: 2 / 3, 2: 1 / 3})
        np.testing.assert_allclose((out - push).sum(axis=0), change, atol=1e-6)
        np.testing.assert_array_equal(out[[0, 3, 4, 5]], push[[0, 3, 4, 5]])

    def test_first_push_reduces_only_opening_motion_on_unfrozen_axes(self):
        posed = np.array([[0., 0., 0.], [2., 1., 0.], [0., 0., 0.]])
        push = np.array([[1., 2., 3.], [4., 6., 7.], [3., 1., 0.]])
        result = ws5_edge_replay.attenuate(push, posed, 0, 1, True)
        np.testing.assert_array_equal(result[1], [4., 4., 7.])
        np.testing.assert_array_equal(result[[0, 2]], push[[0, 2]])
        np.testing.assert_array_equal(push[1], [4., 6., 7.])
        np.testing.assert_array_equal(ws5_edge_replay.attenuate(-push, posed, 0, 1, True), -push)

    def test_stretch_bound_accounts_for_ratio_exit_and_locked_endpoints(self):
        # Edge 0 needs 8u of shortening. The longer edge 1 needs just 1u
        # to reach the 3x ratio boundary even though it grew by 21u.
        rest = np.zeros((4, 3))
        rest[:, 0] = [0., 1., 0., 10.]
        posed = rest.copy()
        posed[:, 0] = [0., 13., 0., 31.]
        edges = (np.array([0, 2]), np.array([1, 3]))
        locks = np.array([False, False, True, True])
        result = ws5_edge_relief.stretch_bounds(rest, posed, edges, ws5_cached.load_probe().Metrics,
                                                locks, np.zeros_like(locks))
        self.assertEqual(result["minimum_peak_motion"], 4.)
        self.assertEqual(result["beyond_two_free"], 1)
        self.assertEqual(result["beyond_uncoupled_locks"], 2)
        self.assertEqual(result["beyond_coupled_locks"], 1)

    def test_peak_edge_matches_judge_and_orders_endpoints_by_motion(self):
        metrics = ws5_cached.load_probe().Metrics
        rest = np.array([[0., 0., 0.], [1., 0., 0.], [11., 0., 0.]])
        posed = rest.copy()
        posed[:, 0] += [-6., -1., 8.]
        edges = (np.array([0, 1]), np.array([1, 2]))
        start, end, growth = ws5_edge_relief.peak_edge(rest, posed, edges, metrics)
        self.assertEqual((start, end), (1, 0))
        self.assertEqual(growth, metrics.count_bad_edges(rest, posed, *edges)[1])
        self.assertIsNone(ws5_edge_relief.peak_edge(rest, rest, edges, metrics))

    def test_midpoints_preserve_signed_weights_and_missing_fields(self):
        guards = [dict(pose_key=f"{base}@{i / 10:g}", weights={"A": -2.} if i == 0 else {"B": 4.})
                  for base in ("BustierXL", "PlusOnBaphomet") for i in range(11)]
        extra = trial.midpoints(guards[::-1])
        self.assertEqual(len(extra), 20)
        self.assertEqual(extra[0], dict(pose_key="BustierXL@0.05", weights={"A": -1., "B": 2.}))
        self.assertEqual(extra[-1]["pose_key"], "PlusOnBaphomet@0.95")
        with self.assertRaises(ValueError):
            trial.midpoints(guards[:-1])

    def test_pinned_edit_keeps_stacked_target_and_cancels_plus(self):
        guards = [dict(pose_key="target", weights={"A": 2., "B": -1.}),
                  dict(pose_key="plus", weights={"A": 1., "B": 1.})]
        edit = np.array([[0., .03, -.12], [0., .01, .02]])
        fitted = trial.pinned_edit(guards, ["A", "B"], "target", {"plus"}, edit)
        np.testing.assert_allclose(2 * fitted[0] - fitted[1], 2 * edit[0] - edit[1])
        np.testing.assert_allclose(fitted[0] + fitted[1], 0., atol=1e-12)
        with self.assertRaises(trial.slider_fit.NoSliderDirection):
            trial.pinned_edit(guards, ["A"], "target", {"plus"}, edit[:1])

    def test_deviation_step_handles_overshoot_and_unreachable_targets(self):
        offset = np.array([3., 0., 0.])
        # The correction enters the ball and then exits before the full step.
        self.assertAlmostEqual(trial.deviation_step(offset, -2 * offset, 2.4), .1)
        for direction in (offset, np.zeros(3), -offset / 10, np.array([-1., 4., 0.])):
            self.assertIsNone(trial.deviation_step(offset, direction, 2.4))
        self.assertEqual(trial.deviation_step(offset, -offset, 3.), 0.)

    def test_one_ring_patch_excludes_locked_and_nonadjacent_vertices(self):
        edges = (np.array([0, 1, 1, 2]), np.array([1, 2, 3, 4]))
        center, weights = trial.one_ring_patch(np.array([9, 5, 5, 0, 0]),
                                               np.array([True, False, False, True, False]), edges)
        self.assertEqual(center, 1)
        np.testing.assert_array_equal(weights, [0., 1., .5, 0., 0.])

    def test_negative_pose_weight_limits_shared_step(self):
        def query(points, surface, eps):
            signed = points[:, 0]
            return dict(signed_dist=signed, confirmed=signed < -eps,
                        nearest_tri=np.zeros(len(points), dtype=int))

        surface = SimpleNamespace(face_normals=np.array([[1., 0., 0.]]))
        metrics = SimpleNamespace(
            DEFAULT_VISIBILITY_EPS=.06, query_signed_distance=query,
            prepare_body_surface=lambda *_: surface,
        )
        verts = np.array([[.56, 0., 0.], [.56, 1., 0.], [.56, 0., 1.]])
        state = dict(
            capture=dict(guards=[dict(pose_key="positive", weights={"S": 1.}),
                                 dict(pose_key="negative", weights={"S": -2.})]),
            cloth=dict(v=verts, fields={"S": np.zeros_like(verts)}, t_active=np.array([[0, 1, 2]])),
            body=SimpleNamespace(base_verts=verts, base_tri_arr=np.array([[0, 1, 2]]), body_eval_deltas={}),
            scoring={},
        )
        probe = SimpleNamespace(Metrics=metrics, MorphEngine=ws5_cached.load_probe().MorphEngine)
        direction = np.zeros((1, 3, 3))
        direction[0, 0, 0] = 1.
        edit, check, report = trial.clearance_steps(state, probe, ["S"], direction)
        self.assertEqual(set(report["factors"]), {0})
        self.assertAlmostEqual(report["factors"][0], .25)
        np.testing.assert_allclose(edit, .25 * direction)
        self.assertEqual(trial.sample_regressions({"S": edit[0]}, verts, probe, check), {})
        self.assertIn("negative", trial.sample_regressions({"S": direction[0]}, verts, probe, check))
        direction[0, 0, 1] = 1.
        edit, check, report = trial.clearance_steps(state, probe, ["S"], direction, componentwise=True)
        np.testing.assert_allclose(report["factors"][0], [.25, 1., 0.])
        np.testing.assert_allclose(edit[0, 0], [.25, 1., 0.])
        self.assertEqual(trial.sample_regressions({"S": edit[0]}, verts, probe, check), {})
