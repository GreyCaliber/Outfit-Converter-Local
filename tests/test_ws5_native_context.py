import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import ws5_native_context as c


class TestNativeContext(unittest.TestCase):
    def setUp(self):
        self.v=np.zeros((4,3),dtype=np.float32)
        self.a=np.ones_like(self.v)
        self.b=np.full_like(self.v,2)
        self.schedule=[dict(weights={"edit":1,"fixed":2,"missing":.5,"omitted":1.})]

    def test_context_only(self):
        pre={"edit":self.a,"fixed":self.a,"omitted":self.a}
        observed={"edit":self.b,"fixed":self.a,"omitted":self.a}
        disk={"edit":self.b,"fixed":self.b,"missing":self.a}
        result,report=c.reconcile(pre,observed,disk,{"edit"},self.schedule,self.v)
        np.testing.assert_array_equal(result["edit"],self.a)
        np.testing.assert_array_equal(result["fixed"],self.b)
        np.testing.assert_array_equal(result["missing"],self.a)
        np.testing.assert_array_equal(result["omitted"],self.v)
        self.assertEqual(set(report["fixed_fields_completed"]),{"fixed","missing","omitted"})
        self.assertEqual(report["editable_parity_failures"],[])

    def test_editable_mismatch_fails_closed(self):
        _,report=c.reconcile({"edit":self.a},{"edit":self.a},{"edit":self.b},{"edit"},self.schedule,self.v)
        self.assertEqual(report["editable_parity_failures"][0]["slider"],"edit")
        self.assertEqual(report["fixed_fields_completed"],[])

    def test_materialize_protects_fixed_and_tier3(self):
        def sparse(d):
            i=np.flatnonzero(np.linalg.norm(d,axis=1)>1e-5)
            return i,d[i]
        def dense(n,i,d):
            a=np.zeros((n,3),np.float32); a[i]=d; return a
        morph=SimpleNamespace(sparse_osd_from_dense=sparse,dense_delta_from_osd_block=dense,
                              apply_xf_deltas=lambda d,xf,invert=False:d)
        pre={"edit":self.a,"fixed":self.a,"BVoreL":self.a}
        disk={k:d.copy() for k,d in pre.items()}
        out,report=c.materialize({"edit":self.b,"fixed":self.a,"BVoreL":self.b},
            pre,pre,disk,{"edit","BVoreL"},{"BVoreL"},None,morph)
        self.assertEqual(report["changed_sliders"],["edit"])
        self.assertEqual(report["tier3_changes_suppressed"],["BVoreL"])
        np.testing.assert_array_equal(out["fixed"],self.a)
        np.testing.assert_array_equal(out["BVoreL"],self.a)
        np.testing.assert_array_equal(out["edit"],self.b)
        with self.assertRaises(ValueError):
            c.materialize({"edit":self.b,"fixed":self.b,"BVoreL":self.b},
                pre,pre,disk,{"edit","BVoreL"},{"BVoreL"},None,morph)

    def test_empty_candidate_preserves_verified_authored_block(self):
        def sparse(delta):
            indices = np.flatnonzero(np.linalg.norm(delta, axis=1) > 1e-5)
            return indices, delta[indices]

        morph = SimpleNamespace(sparse_osd_from_dense=sparse, apply_xf_deltas=lambda d, xf, invert=False: d)
        observed = {"Belly": self.v}
        disk = {"Belly": self.a}
        replayed = {"Belly": np.full_like(self.v, 1e-6)}
        args = (replayed, observed, observed, disk, {"Belly"}, set(), None, morph)
        out, report = c.materialize(*args, retained_authored={"Belly": self.a.copy()})
        np.testing.assert_array_equal(out["Belly"], self.a)
        self.assertEqual(report["changed_sliders"], [])
        self.assertEqual(report["retained_authored_writes"], ["Belly"])
        for unrelated in ({}, {"Belly": self.b}):
            with self.assertRaisesRegex(ValueError, "would empty"):
                c.materialize(*args, retained_authored=unrelated)
        replayed["Belly"][0, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "Nonfinite"):
            c.materialize(*args, retained_authored=disk)


if __name__=="__main__":
    unittest.main()
