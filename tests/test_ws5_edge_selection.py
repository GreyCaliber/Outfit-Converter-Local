"""Region-aware edge progress must not override actual safety gates."""
import unittest
from tools.ws5_preview import edge_selection_summary, preview_rank


class TestEdgeSelection(unittest.TestCase):
    def setUp(self):
        self.baseline = dict(pen_confirmed=381,pen_tris=1283,body_poke=191,
            spike_verts=28,fold_tris=518,crush=376,smear=2855,stretch_edges=2430)
        self.trial = dict(self.baseline,fold_tris=477)
        self.measurements = {"Base@1":dict(max_before=12.,max_after=12.,
            max_target_before=12.,max_target_after=12.,target_growth_reduction=9.)}

    def test_regional_repair_without_global_max_change(self):
        self.assertFalse(edge_selection_summary(self.measurements,self.trial,self.baseline)["improved"])
        result = edge_selection_summary(self.measurements,self.trial,self.baseline,regional=True)
        self.assertTrue(result["improved"])
        self.assertTrue(result["no_max_growth_regression"])
        self.assertFalse(result["worst_target_improved"])

    def test_independent_improvement_required(self):
        result = edge_selection_summary(self.measurements,self.baseline,self.baseline,regional=True)
        self.assertFalse(result["improved"])

    def test_worsening_global_max_flagged(self):
        self.measurements["Base@1"]["max_after"] = 12.01
        result = edge_selection_summary(self.measurements,self.trial,self.baseline,regional=True)
        self.assertFalse(result["no_max_growth_regression"])

    def test_preview_safe_half_before_aggressive_full(self):
        edge = edge_selection_summary(self.measurements,self.trial,self.baseline,regional=True)
        safe = dict(accepted=True,no_judge_regression=True,
                    individual_slider_geometry_regressions={},raw_totals=dict(new_confirmed=0,
                    new_tucked_deficits=0,tucked_worsened=0),edge_repair=edge)
        bad = dict(safe,accepted=False,no_judge_regression=False,
                   edge_repair=dict(edge,target_growth_reduction=1000.))
        self.assertLess(preview_rank("half",safe),preview_rank("full",bad))
        self.assertLess(preview_rank("half",dict(safe,accepted=False)),preview_rank("full",bad))
