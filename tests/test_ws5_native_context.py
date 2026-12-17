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


if __name__=="__main__":
    unittest.main()
