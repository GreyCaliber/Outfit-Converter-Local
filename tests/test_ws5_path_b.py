"""Synthetic serialization and gate tests. No mod assets required."""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from scipy.spatial import cKDTree

from tools import ws5_l7 as stage
from tools import ws5_path_b as driver


class PathB(unittest.TestCase):
    def test_empty_writes_retain_both_authored_cases(self):
        import MorphEngine as m
        zero = np.zeros((4, 3), np.float32)
        fields = {"SternumHeight": zero, "7B Lower": zero, "Belly": zero + 1e-7,
                  "missing": zero, "ok": zero + 1}
        authored = {"SternumHeight": zero, "7B Lower": zero, "Belly": zero + 2}
        empty = set()
        pre = stage.pre_fields(fields, set(fields), {}, None, m, authored, empty=empty)
        self.assertEqual(empty, {"SternumHeight", "7B Lower", "Belly", "missing"})
        self.assertEqual(set(pre), set(authored) | {"ok"})
        for key in authored:
            np.testing.assert_array_equal(pre[key], authored[key])

    def test_memory_gate_is_strict(self):
        gates = dict(verified=49, fallbacks=0, new_confirmed_vs_pre=0, solver_failed=0,
                     peak_bytes=driver.LIMIT-1, l7_peak_bytes=driver.LIMIT-1)
        self.assertTrue(driver.technical_pass(gates, []))
        for k in ("peak_bytes", "l7_peak_bytes"):
            self.assertFalse(driver.technical_pass({**gates, k:driver.LIMIT}, []))
        self.assertFalse(driver.technical_pass(gates, ["missing"]))

    def test_b3_one_switch_per_arm(self):
        from tools import ws5_path_b_ab as ab
        b = SimpleNamespace(
            Converter=SimpleNamespace(ENABLE_COARSE_STRETCH_FIX=True),
            MorphEngine=SimpleNamespace(ENABLE_STRESS_DIR_M_SMOOTH=True, STRESS_SMOOTH_HOPS=4,
                                        STRESS_SMOOTH_ITERS=6, STRESS_SMOOTH_FACTOR=.45),
            Config=SimpleNamespace(ENABLE_ACTIVE_SET_CLEAR=True, ENABLE_COARSE_STRETCH_FIX=True,
                                   ENABLE_STRESS_DIR_M_SMOOTH=True))
        for arm, flags in [("pre",(True,True)), ("direction_off",(True,False)), ("coarse_off",(False,True))]:
            with ab.switches(b, arm):
                self.assertFalse(b.Config.ENABLE_ACTIVE_SET_CLEAR)
                self.assertEqual((b.Converter.ENABLE_COARSE_STRETCH_FIX,
                                  b.MorphEngine.ENABLE_STRESS_DIR_M_SMOOTH), flags)
            self.assertTrue(b.Config.ENABLE_ACTIVE_SET_CLEAR)
            self.assertTrue(b.Converter.ENABLE_COARSE_STRETCH_FIX)
            self.assertTrue(b.MorphEngine.ENABLE_STRESS_DIR_M_SMOOTH)

    def test_native_osd_transform(self):
        import MorphEngine as m
        with patch.object(sys, "path", [str(driver.ROOT / "tools"), *sys.path]):
            import ws5_native_context as native
        verts = np.eye(3, dtype=np.float32)
        r = np.array([[.6, -.8, 0], [.8, .6, 0], [0, 0, 1]], np.float32)
        t = np.array([50, 20, 100], np.float32)
        transform = SimpleNamespace(rotation=r, scale=2.5, translation=t)
        mesh = SimpleNamespace(verts=verts, tris=[[0, 1, 2]], transform=transform)
        world = (verts * 2.5) @ r.T + t
        v, _, _, xf = m.extract_shape_data(mesh, cKDTree(world))
        np.testing.assert_array_equal(v, world)
        self.assertIsNotNone(xf)
        raw = np.array([[.000009, 0, 0], [0, .08, -.1], [.35, .63, .022]], np.float32)
        base = {"A": m.apply_xf_deltas(raw, xf)}
        fixed = {"A": verts, "locked": -verts}
        pre = stage.pre_fields(base, {"A"}, fixed, xf, m, {})
        np.testing.assert_array_equal(stage.qp.sparse(base["A"][None], xf)[0], pre["A"])
        self.assertGreater(np.linalg.norm(base["A"][0]), 1e-5)
        self.assertFalse(pre["A"][0].any())
        new = {"A": base["A"] * np.float32(1.04)}
        decoded, _ = native.materialize(new, base, base, pre, {"A"}, set(), xf, m)
        ids = np.array([2, 1])
        patch_values = stage.qp.sparse(new["A"][None, ids], xf, ids)[0]
        predicted = pre["A"].copy()
        predicted[ids] = patch_values
        np.testing.assert_array_equal(predicted, decoded["A"])
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "case.osd")
            m.write_osd(path, {"Block": m.sparse_osd_from_dense(m.apply_xf_deltas(new["A"], xf, invert=True))})
            idx, values = m.read_osd(path)[1]["Block"]
        disk = m.apply_xf_deltas(m.dense_delta_from_osd_block(3, idx, values), xf)
        panel = [dict(weights={"A": i/20, "locked": -.3}) for i in range(27)]
        def poses(x):
            return stage.positions(v, {"A": x, "locked": -verts}, m.stack_weighted_deltas, panel)
        np.testing.assert_array_equal(poses(disk), poses(predicted))
        np.testing.assert_array_equal(decoded["locked"], fixed["locked"])

    def test_global_indices(self):
        decoded = stage.qp.sparse(np.ones((1, 2, 3), np.float32), None, np.array([65534, 65535]))
        np.testing.assert_array_equal(decoded[0], [[1]*3, [0]*3])

    def test_fail_closed(self):
        calls = []
        def fallback():
            calls.append("C4b")
            return "control"
        for failed, new in [(0, 1), (1, 0), (0, 0)]:
            stats = dict(new_confirmed_vs_pre=new, solver_failed=failed)
            result = stage.guarded(lambda: ("ok", stats), fallback, calls.append)
            self.assertEqual(result, "control" if failed or new else ("ok", stats))
        self.assertEqual(stage.guarded(lambda: 1/0, fallback, calls.append), "control")
        self.assertEqual(calls[1::2], ["C4b"] * 3)
        self.assertTrue(all(e["fallback"] and e["reason"] for e in calls[::2]))

    def test_movement_by_pose(self):
        a = np.zeros((2, 3, 3))
        b = a.copy()
        b[0, :, 2] = 2
        c = b.copy()
        c[1, :, 0] = 1
        result = driver.movement(a, b, c, [{"pose_key": k} for k in ("a", "b")])
        self.assertTrue(result["poses"]["a"]["upstream_larger"])
        self.assertFalse(result["poses"]["b"]["upstream_larger"])
        self.assertEqual(result["overall"]["h9b_to_pre"], dict(mean=1, p95=2, max=2))

    def test_protected_block_drift(self):
        with tempfile.TemporaryDirectory() as d, patch("tools.ws5_p0.blocks") as blocks:
            screen = SimpleNamespace(paths=lambda k: Path(d), current="C4b",
                                     completed={"shape"}, trials={"shape": {"sliders": ["A"]}})
            items = [dict(mod_name="mod", rel_osp=r"Sets\test.osp")]
            rows = [dict(key="shape", mod="mod", osp="Sets/test.osp")]
            data = {("A", "x", "1"): "before", ("B", "x", "2"): None}
            blocks.return_value = data
            driver.verify_blocks(None, items, rows, screen)
            screen.current = "L7"
            data["A", "x", "1"] = "changed"
            driver.verify_blocks(None, items, rows, screen)
            data["B", "x", "2"] = "unexpected"
            with self.assertRaisesRegex(ValueError, "Protected OSD"):
                driver.verify_blocks(None, items, rows, screen)

    def test_check_control_h9b_drift_vs_strict_c4b(self):
        def make_rows(delta="d0", pen=1, mesh="m0", zap="z0", include_extra=True):
            rows = []
            for i in range(49):
                pose = dict(pose_key="Winter@1", pen_tris=pen if i == 0 else 0)
                if include_extra:
                    pose.update(float_n=0, grow=0.0)
                rows.append(dict(key=f"k{i}", shape=f"S{i}", mesh_hash=mesh,
                                 delta_hash=delta if i == 0 else "d",
                                 zap_state=zap, per_pose=[pose]))
            return rows

        archived = dict(records=make_rows(delta="old", pen=27, include_extra=False))
        fresh = make_rows(delta="new", pen=28, include_extra=True)
        with patch.object(driver, "read", return_value=archived):
            drift = driver.check_control(fresh, "H9b")
            self.assertEqual(len(drift["delta_hash_diffs"]), 1)
            self.assertEqual(drift["per_pose_diffs"][0]["chg"], {"pen_tris": [27, 28]})
            with self.assertRaisesRegex(ValueError, "mesh_hash parity"):
                driver.check_control(make_rows(mesh="m1"), "H9b")
            with self.assertRaisesRegex(ValueError, "delta_hash parity"):
                driver.check_control(fresh, "C4b")

    def test_retained_authored_and_merge_rechecks(self):
        with tempfile.TemporaryDirectory() as d, patch("tools.ws5_p0.blocks") as blocks:
            screen = SimpleNamespace(paths=lambda k: Path(d), current="C4b",
                                     completed={"shape"},
                                     trials={"shape": {"sliders": ["A"], "retained_authored": ["R"]}})
            items = [dict(mod_name="mod", rel_osp=r"Sets\test.osp")]
            rows = [dict(key="shape", mod="mod", osp="Sets/test.osp")]
            data = {("A", "x", "1"): "a0", ("R", "x", "2"): "c4b", ("P", "x", "3"): "prot"}
            blocks.return_value = data
            driver.verify_blocks(None, items, rows, screen)
            screen.current = "L7"
            data["R", "x", "2"] = "authored"
            driver.verify_blocks(None, items, rows, screen)
            data["P", "x", "3"] = "bad"
            with self.assertRaisesRegex(ValueError, "Protected OSD"):
                driver.verify_blocks(None, items, rows, screen)
        base = {"s": {"p": {"H9b": {"file": "h.npz"}}}}
        driver.merge_rechecks(base, {"s": {"p": {"L7": {"file": "l.npz"}}}})
        self.assertEqual(sorted(base["s"]["p"]), ["H9b", "L7"])


