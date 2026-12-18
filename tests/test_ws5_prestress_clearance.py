import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from tests.test_ws5_native_correction import nc, ws5_preview


trial = nc.ws5_prestress_clearance


class PreStressClearanceTests(unittest.TestCase):
    def test_reference_batch_checks_all_clean_patches_before_one_replay(self):
        screen = {
            "reason": "reference_center_screen_complete",
            "patch_screen": [{"center": i, "clean_gain": i != 7} for i in (4, 7, 9, 10)],
        }
        passed = {
            "reason": "all_pre_stress_guards_passed", "patch_edit_norm": 1.,
        }
        failed = {"reason": "no_pre_stress_candidate_passed",
                  "clearance_attempts": [{"reason": "sampled_clearance_regression"}]}
        first_pass = dict(passed, patch_center=9, clearance_attempts=[
            {"reason": "all_guards_passed", "removed": [9]},
        ])
        best_pass = dict(passed, patch_center=10, clearance_attempts=[
            {"reason": "all_guards_passed", "removed": [10, 11]},
        ])
        with patch.object(trial, "run", side_effect=[
            screen, failed, first_pass, best_pass, {"reason": "scored_shadow_candidate"},
        ]) as run:
            result = trial.run_reference_batch(*([None] * 12))
        self.assertEqual([call.kwargs.get("reference_center") for call in run.call_args_list],
                         [None, 4, 9, 10, 10])
        self.assertEqual([call.kwargs.get("preflight_only", False) for call in run.call_args_list],
                         [True, True, True, True, False])
        self.assertEqual(result["patch_centers_guarded"], 3)
        self.assertEqual(result["patch_centers_passing"], 2)
        self.assertEqual(result["patch_guard_outcomes"]["sampled_clearance_regression"], 1)
        self.assertEqual(result["patch_center"], 10)

    def test_reference_batch_keeps_h9b_when_no_patch_clears_guards(self):
        screen = dict(selected="h9b", reason="reference_center_screen_complete",
                      patch_screen=[dict(center=5, clean_gain=True)])
        with patch.object(trial, "run", side_effect=[
            screen, dict(reason="insufficient_unlocked_patch_support"),
        ]) as run:
            result = trial.run_reference_batch(*([None] * 12))
        self.assertEqual(run.call_count, 2)
        self.assertEqual(result["patch_centers_passing"], 0)
        self.assertEqual(result["reason"], "no_reference_patch_passed_all_guards")
        self.assertEqual(result["selected"], "h9b")

    def test_reference_search_requires_a_clean_measured_spike_gain(self):
        edges = (np.arange(4), np.arange(1, 5))
        spikes = np.array([True, False, True, False, True])
        raw = np.ones((5, 3))

        def score(delta):
            center = delta[:, 0].argmax()
            if center == 0:
                return np.array([False, True, False, False, True])
            if center == 2:
                return np.array([True, False, False, False, True])
            return spikes.copy()

        center, weights, attempts = trial.screen_reference_patches(
            edges, np.ones(5, dtype=bool), spikes, np.zeros(5), raw, score,
        )
        self.assertEqual(center, 2)
        np.testing.assert_allclose(weights, [1/3, 2/3, 1, 2/3, 1/3])
        self.assertEqual([a["clean_gain"] for a in attempts], [False, True, False])
        self.assertEqual(attempts[0]["removed"], [0, 2])
        self.assertEqual(attempts[0]["introduced"], [1])

    def test_reference_patch_taper_preserves_boundary_and_disconnected_vertices(self):
        edges = (np.array([0, 1, 2, 3]), np.array([1, 2, 3, 4]))
        spikes = np.array([False, True, True, False, False])
        deviation = np.array([0., 8., 3., 0., 0.])
        center, weights = trial.patch_weights(edges, np.ones(5, dtype=bool), spikes, deviation)
        self.assertEqual(center, 1)
        np.testing.assert_allclose(weights, [2/3, 1, 2/3, 1/3, 0])
        _, protected = trial.patch_weights(
            edges, np.array([True, True, False, True, True]), spikes, deviation, center=center,
        )
        np.testing.assert_allclose(protected, [2/3, 1, 0, 0, 0])

    def test_reference_patch_uses_bound_transport_and_preserves_locked_components(self):
        slider = trial.authored.SLIDER
        field = np.ones((4, 3), dtype=np.float32)
        ref_delta = np.zeros((6, 3), dtype=np.float32)
        normals = np.ones_like(ref_delta)
        engine = SimpleNamespace(ref=SimpleNamespace(slider_deltas={slider: ref_delta}))
        binding = object()
        with (patch.object(engine, "_get_morph_body", return_value=(None, normals), create=True),
              patch.object(engine, "_transport_binding_delta", return_value=field * 4, create=True) as transport):
            correction = trial.reference_correction(
                engine, binding, slider, field, np.array([1., 2/3, 1/3, 0.]),
                np.array([True, False, False, False]),
            )
        transport.assert_called_once_with(binding, ref_delta, normals)
        np.testing.assert_allclose(correction, [[0, 3, 3], [2, 2, 2], [1, 1, 1], [0, 0, 0]])
        np.testing.assert_array_equal(field, np.ones((4, 3)))

    def test_projection_keeps_tangential_motion_and_clearance_margin(self):
        desired = np.array([0., 0.4, -0.8])
        normals = np.array([[0., 0., 2.], [0., -1., 0.]])
        margin = np.array([0.2, 0.3])
        result = trial.project_displacement(desired, normals, margin, freeze_x=False)
        np.testing.assert_allclose(result, [0., 0.3, -0.1], atol=1e-8)
        self.assertTrue(np.all(normals @ result + margin >= -1e-8))

    def test_opposite_signed_pose_weights_preserve_tangent_and_frozen_x(self):
        result = trial.project_displacement(
            np.array([0., -0.2, 0.6]),
            np.array([[1., 0., 1.], [-1., 0., -1.]]),
            np.zeros(2), freeze_x=True,
        )
        np.testing.assert_allclose(result, [0., -0.2, 0.], atol=1e-8)

    def test_compact_report_keeps_outcomes_without_per_vertex_detail(self):
        attempts = [{"vertex": 9, "removed": [9], "introduced": [12],
                     "reason": "no_clean_full_winter_spike_gain"}]
        report = {"experiment": "P14c_pre_stress_local_repair", "shapes": {"target": {
            trial.LOCAL_LABEL: {"clearance_attempts": attempts, "geometry_pass_count": 0},
        }}}
        compact = ws5_preview.compact_report(report)["shapes"]["target"][trial.LOCAL_LABEL]
        self.assertEqual(compact["local_edit_outcomes"], {"no_clean_full_winter_spike_gain": 1})
        self.assertEqual(compact["geometry_pass_count"], 0)
        self.assertNotIn("clearance_attempts", compact)
        self.assertEqual(report["shapes"]["target"][trial.LOCAL_LABEL]["clearance_attempts"], attempts)

    def test_clearance_band_and_existing_penetration(self):
        np.testing.assert_array_equal(
            trial.new_contact_or_depth(
                np.array([1.0, 1.0, -0.2, -0.2]), np.array([0.8, 0.05, -0.25, -0.19]), 0.1,
            ),
            [False, True, True, False],
        )

    def test_surface_regression_stops_replay_after_spike_gain(self):
        slider = trial.authored.SLIDER
        v = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
        faces = np.array([[0, 1, 2]])
        pre = {slider: np.array([[0., 0., 1.], [0., 0., 1.], [0., 0., 0.]])}
        body = SimpleNamespace(base_verts=v, base_tri_arr=faces, base_normals=None, body_eval_deltas={})
        capture = dict(
            fields=pre, editable={slider}, stress=[], ref=body, engine=None,
            guards=[dict(pose_key=trial.authored.POSE, weights={slider: 1.})],
            pre_sg=SimpleNamespace(verts=v, topo={"avg_edge_len": np.full(3, 2.)}),
        )
        events = []

        def spikes(v, points, **kwargs):
            events.append("geometry")
            flags = points[:, 2] >= 1.
            if not flags[0] and flags[1]:
                flags[2] = True
            return {"spike_mask": flags}

        metrics = SimpleNamespace(
            unique_edges=lambda _: (np.array([0, 0, 1]), np.array([1, 2, 2])),
            compute_spikes=spikes,
            prepare_body_surface=lambda *args: None,
            query_signed_distance=lambda points, surface, **kw: {"signed_dist": np.ones(len(points))},
            build_rest_oracle=lambda *args, **kw: {},
            DEFAULT_EPS_REST=0.1, DEFAULT_VISIBILITY_EPS=0.1,
        )
        def stack(fields, weights, v):
            return sum((fields[key] * weights[key] for key in fields if key in weights), np.zeros_like(v))

        def judge(sg, points, *args):
            events.append("clearance")
            return dict.fromkeys(trial.CLEARANCE_MEASURES, int((points[:2, 2] < 1.).any()))

        locks = dict(seam=np.zeros(3, dtype=bool), front_chest=np.zeros(3, dtype=bool))
        with patch.object(trial.ws5_upstream, "replay") as replay:
            report = trial.run(
                None, capture, {"fields": pre, "t_active": faces}, body, pre, {},
                SimpleNamespace(stack_weighted_deltas=stack), metrics, {}, judge, (),
                lambda *args: locks, individual=True,
            )
        replay.assert_not_called()
        self.assertEqual(report["reason"], "no_pre_stress_candidate_passed")
        self.assertEqual(events, ["geometry"] * 3 + ["clearance"] * 2)
        rejected, clean = report["clearance_attempts"]
        self.assertEqual((rejected["vertex"], rejected["removed"], rejected["introduced"]), (0, [0], [2]))
        self.assertEqual(rejected["reason"], "no_clean_full_winter_spike_gain")
        self.assertEqual((clean["vertex"], clean["removed"], clean["introduced"]), (1, [1], []))
        self.assertEqual(clean["reason"], "surface_judge_regression")
        np.testing.assert_array_equal(pre[slider][:, 2], [1., 1., 0.])
