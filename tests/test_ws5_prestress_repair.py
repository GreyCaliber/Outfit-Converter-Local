import unittest
from unittest.mock import patch

import numpy as np

from tests.test_ws5_native_correction import nc, ws5_preview


repair = nc.ws5_prestress_repair


class PreStressRepairTests(unittest.TestCase):
    def test_only_decoded_difference_is_applied_at_input(self):
        slider = repair.authored.SLIDER
        pre = np.full((3, 3), 2, dtype=np.float32)
        disk = np.full_like(pre, 5)
        control = dict(field=disk.copy(), protected=np.array([True, False, False]),
                       freeze_x=np.array([False, True, False]))
        fields = {slider: pre, "fixed": np.zeros_like(pre)}
        output, active = repair.inject(fields, disk, control)
        np.testing.assert_array_equal(output[slider], pre)
        self.assertFalse(active.any())
        control["field"][1, 2] += 0.25
        output, active = repair.inject(fields, disk, control)
        np.testing.assert_array_equal(active, [False, True, False])
        self.assertEqual(output[slider][1, 2], 2.25)
        np.testing.assert_array_equal(fields[slider], np.full_like(pre, 2))
        self.assertIs(output["fixed"], fields["fixed"])
        for vertex in (0, 1):
            bad = dict(control, field=control["field"].copy())
            bad["field"][vertex, 0] += 1
            with self.assertRaisesRegex(ValueError, "protected"):
                repair.inject(fields, disk, bad)

    def test_missing_control_never_replays(self):
        with patch.object(repair.ws5_upstream, "replay") as replay:
            result = repair.run(None, {}, {}, None, {}, {}, {}, {}, None, None, None, None, ())
        replay.assert_not_called()
        self.assertEqual(result["reason"], "p13a_control_mismatch")
        self.assertFalse(result["strict_shadow_pass"])
        self.assertEqual(result["selected"], "h9b")

    def test_missing_pre_stress_field_preserves_fallback(self):
        capture = dict(fields={}, editable=set(), stress=[], guards=[])
        with (patch.object(repair, "control_signature", return_value=repair.CONTROL),
              patch.object(repair.ws5_upstream, "replay") as replay):
            result = repair.run(None, capture, {"fields": {}}, None, {},
                                {"changed_vertices": 69}, {"field": None}, {},
                                None, None, None, None, ())
        replay.assert_not_called()
        self.assertEqual(result["reason"], "missing_editable_pre_stress_field")
        self.assertEqual(result["selected"], "h9b")

    def test_surface_regression_fails_even_with_clean_vertex_audit(self):
        verdict = repair.outcome(dict(
            h9b_totals={"body_poke": 10}, candidate_totals={"body_poke": 11},
            raw_vertex_audit={"new_raw_vertex_confirmed": 0},
            judge_regressions={"body_poke": ["BustierXL@1"]},
            individual_slider_geometry_regressions={}, endpoint_results={},
        ))
        report = ws5_preview.compact_report({
            "experiment": "P14a_pre_stress_authored_repair",
            "shapes": {"target": {repair.LABEL: dict(
                verdict, selected="h9b", spike_transition_totals={"restored_after_replay": 1},
                poses={"full detail": {}},
            )}},
        })
        trial = report["shapes"]["target"][repair.LABEL]
        self.assertFalse(trial["strict_shadow_pass"])
        self.assertEqual(trial["regressions"], {"body_poke": 1})
        self.assertEqual(trial["spike_transition_totals"], {"restored_after_replay": 1})
        self.assertNotIn("poses", trial)

    def test_stress_restored_and_new_spikes_have_distinct_ids(self):
        mask = lambda ids: np.isin(np.arange(4), ids)
        result = repair.spike_changes(mask([0, 1]), mask([2]), mask([0]), mask([1]), mask([0, 2]))
        self.assertEqual(result["pre_removed"], [0, 1])
        self.assertEqual(result["restored_after_replay"], [0])
        self.assertEqual(result["disk_introduced"], [0, 2])
