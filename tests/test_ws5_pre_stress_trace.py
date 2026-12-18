import copy
from types import SimpleNamespace
import unittest

import numpy as np

from tools.ws5_pre_stress_trace import PreStressTrace


def _grid(nx=3, ny=3, z=0.0):
    xs, ys = np.meshgrid(np.linspace(-1.0, 1.0, nx), np.linspace(-1.0, 1.0, ny), indexing="ij")
    verts = np.column_stack((xs.ravel(), ys.ravel(), np.full(nx * ny, z, dtype=np.float32))).astype(np.float32)
    tris = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            a = i * ny + j
            b = a + 1
            c = a + ny
            d = c + 1
            tris.append((a, b, d))
            tris.append((a, d, c))
    tri_arr = np.asarray(tris, dtype=np.int32)
    edges = np.unique(
        np.sort(np.vstack([tri_arr[:, [0, 1]], tri_arr[:, [1, 2]], tri_arr[:, [2, 0]]]), axis=1),
        axis=0,
    )
    eu = np.concatenate((edges[:, 0], edges[:, 1])).astype(np.int32)
    ev = np.concatenate((edges[:, 1], edges[:, 0])).astype(np.int32)
    return SimpleNamespace(verts=verts, tris=tri_arr, topo={"edges_u": eu, "edges_v": ev})


class SyntheticEngine:
    def _compute_pushout_vector(
        self, armor_verts, armor_normals, armor_tris, topo,
        binding, body_surf, morphed_armor, **kwargs,
    ):
        push = np.zeros_like(armor_verts)
        push[0, 2] = 0.25
        return push, 1

    def conform_single_slider_delta(
        self, armor_verts, armor_normals, armor_tris, topo,
        binding, slider_name, existing_delta=None, is_body=False,
    ):
        if is_body:
            d = np.full_like(armor_verts, 9.0)
            if slider_name == "GenWithPush":
                self._compute_pushout_vector(
                    armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + d
                )
            return d

        if existing_delta is None:
            if slider_name == "ZeroGen":
                return np.full_like(armor_verts, 1e-6)
            base = np.zeros_like(armor_verts)
            base[:, 2] = 0.4
            if slider_name == "GenNoPush":
                return base
            push, _ = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + base
            )
            out = base + push
            out[1, 2] += 0.1  # bridge / seam refinement overlapping push stage
            return out

        if slider_name == "AuthoredUnchanged":
            return existing_delta
        if slider_name == "AuthoredNoPushBridge":
            out = existing_delta.copy()
            out[2, 2] += 0.05
            return out
        push, _ = self._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + existing_delta
        )
        out = existing_delta + push
        out[1, 2] += 0.02
        return out

    def calibrate_stacked_stress_pose(
        self, armor_verts, armor_normals, armor_tris, topo, binding,
        shape_deltas_dict, pose_key, pose_weights, target_slider_names,
    ):
        for s in target_slider_names:
            self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + shape_deltas_dict[s]
            )
            shape_deltas_dict[s][0, 0] += 0.5
        return 1, 0


def _make_converter(stress_rounds=None):
    def limit_delta_stretch(verts, topo, delta, max_ratio, binding=None):
        if np.max(np.abs(delta)) > 0.55:
            out = delta.copy()
            out[0, 2] -= 0.05
            return out, 1
        return delta, 0

    def run_stress_rounds(engine, sg, s_dict, edit_set, stress_poses, ver, seen):
        for s in sorted(edit_set):
            engine.calibrate_stacked_stress_pose(
                sg.verts, None, sg.tris, sg.topo, {}, s_dict, "pose", {s: 1.0}, [s]
            )
        converter.limit_delta_stretch(sg.verts, sg.topo, s_dict[sorted(edit_set)[0]], 1.8)
        return 1, 0

    converter = SimpleNamespace(
        limit_delta_stretch=limit_delta_stretch,
        run_stress_rounds=stress_rounds or run_stress_rounds,
    )
    return converter


def _run_pipeline(converter, engine, sg_selected, sg_same_size, sg_body, *, observer=None, mutate_inputs=False):
    shapes = [("Selected", sg_selected, False), ("Sibling", sg_same_size, False), ("Body", sg_body, True)]
    deltas = {name: {} for name, _, _ in shapes}
    editable = {name: set() for name, _, _ in shapes}

    authored_inputs = {
        "AuthoredUpgrade": np.full_like(sg_selected.verts, 0.2),
        "AuthoredUnchanged": np.full_like(sg_selected.verts, 0.6),
        "AuthoredNoPushBridge": np.full_like(sg_selected.verts, 0.15),
    }

    for name, sg, is_body in shapes:
        for s in ("GenWithPush", "GenNoPush", "ZeroGen"):
            d = engine.conform_single_slider_delta(sg.verts, None, sg.tris, sg.topo, {}, s, is_body=is_body)
            if float(np.max(np.abs(d))) <= 1e-5:
                continue
            deltas[name][s] = d
            if not is_body:
                editable[name].add(s)
        for s, orig in authored_inputs.items():
            inp = np.array(orig, copy=True)
            d = engine.conform_single_slider_delta(
                sg.verts, None, sg.tris, sg.topo, {}, s, existing_delta=inp, is_body=is_body
            )
            if mutate_inputs and d is not inp:
                inp[:] = -99.0
            deltas[name][s] = d
            if not is_body:
                editable[name].add(s)
        deltas[name]["UntouchedDisk"] = np.full_like(sg.verts, 0.12)

    for name, sg, is_body in shapes:
        if is_body:
            continue
        for s in sorted(editable[name]):
            d = deltas[name][s]
            new_d, n_changed = converter.limit_delta_stretch(sg.verts, sg.topo, d, 1.8)
            if n_changed:
                deltas[name][s] = new_d

    for name, sg, is_body in shapes:
        if is_body:
            continue
        ws5_start = {s: d.copy() for s, d in deltas[name].items()}
        converter.run_stress_rounds(engine, sg, deltas[name], editable[name], [], {}, {})
        if observer is not None:
            observer(name, copy.deepcopy(sg), ws5_start, set(editable[name]), deltas[name])

    return deltas, editable


class TestPreStressTrace(unittest.TestCase):
    def test_generated_upgraded_nopush_skipped_identical_size_and_stress_exclusion(self):
        sg_sel = _grid(3, 3, z=0.0)
        sg_sib = _grid(3, 3, z=2.0)   # identical vertex count, distinct coords
        sg_body = _grid(3, 3, z=-1.0) # identical vertex count, body shape
        self.assertEqual(len(sg_sel.verts), len(sg_sib.verts))
        self.assertEqual(len(sg_sel.verts), len(sg_body.verts))

        converter = _make_converter()
        engine = SyntheticEngine()
        tracer = PreStressTrace(converter, SyntheticEngine)
        captured = {}

        def observer(name, sg_copy, pre_fields, edit_set, post_fields):
            if name != "Selected":
                removed = tracer.discard(sg_copy, pre_fields, edit_set)
                self.assertEqual(removed, 1)
                return
            captured["report"] = tracer.consume(sg_copy, pre_fields, edit_set)
            captured["pre"] = pre_fields
            captured["post"] = post_fields

        with tracer.installed():
            _run_pipeline(converter, engine, sg_sel, sg_sib, sg_body, observer=observer, mutate_inputs=True)

        self.assertEqual(tracer._live, {})
        report = captured["report"]
        sliders = report["sliders"]

        # Generated with nested pushout + post-push refinement + stretch
        g_push = sliders["GenWithPush"]
        self.assertEqual(g_push["path"], "generated")
        self.assertTrue(g_push["editable"])
        self.assertIsNone(g_push["authored_input"])
        self.assertIsNone(g_push["authored_upgrade_net_change"])
        np.testing.assert_allclose(g_push["push_entry_delta"][:, 2], 0.4, rtol=1e-6, atol=1e-6)
        self.assertAlmostEqual(float(g_push["push_vector"][0, 2]), 0.25, places=6)
        self.assertEqual(g_push["push_moved_count"], 1)
        np.testing.assert_allclose(g_push["conform_delta"][0, 2], 0.65, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(g_push["conform_delta"][1, 2], 0.5, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(
            g_push["post_push_conform_change"],
            g_push["conform_delta"] - g_push["push_entry_delta"],
            rtol=1e-6,
            atol=1e-6,
        )
        self.assertEqual(g_push["stretch_changed_verts"], 1)
        self.assertAlmostEqual(float(g_push["stretch_post_delta"][0, 2]), 0.60, places=6)
        np.testing.assert_array_equal(g_push["terminal_delta"], captured["pre"]["GenWithPush"])
        # Stress mutated captured["post"][..., 0, 0] += 0.5; pre-stress trace must remain zero there.
        self.assertAlmostEqual(float(g_push["terminal_delta"][0, 0]), 0.0, places=6)
        self.assertAlmostEqual(float(captured["post"]["GenWithPush"][0, 0]), 0.5, places=6)

        # Generated without pushout
        g_nopush = sliders["GenNoPush"]
        self.assertEqual(g_nopush["path"], "generated")
        self.assertIsNone(g_nopush["push_entry_delta"])
        self.assertIsNone(g_nopush["push_vector"])
        self.assertIsNone(g_nopush["post_push_conform_change"])
        self.assertEqual(g_nopush["stretch_changed_verts"], 0)

        # Skipped zero generated output
        z_rec = sliders["ZeroGen"]
        self.assertEqual(z_rec["path"], "skipped_zero_output")
        self.assertFalse(z_rec["editable"])
        self.assertIsNone(z_rec["terminal_delta"])
        self.assertIsNone(z_rec["stretch_pre_delta"])

        # Authored upgrade with pushout (immune to input mutation after call)
        a_up = sliders["AuthoredUpgrade"]
        self.assertEqual(a_up["path"], "authored_upgrade")
        np.testing.assert_allclose(a_up["authored_input"], 0.2, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(a_up["push_entry_delta"], 0.2, rtol=1e-6, atol=1e-6)
        self.assertAlmostEqual(float(a_up["push_vector"][0, 2]), 0.25, places=6)
        np.testing.assert_allclose(
            a_up["authored_upgrade_net_change"],
            a_up["conform_delta"] - a_up["authored_input"],
            rtol=1e-6,
            atol=1e-6,
        )

        # Authored no-push cleavage bridge branch
        a_nopush = sliders["AuthoredNoPushBridge"]
        self.assertEqual(a_nopush["path"], "authored_upgrade")
        self.assertIsNone(a_nopush["push_vector"])
        self.assertIsNone(a_nopush["push_entry_delta"])

        # An editable authored field can pass through conforming and change in both later stages.
        a_no_change = sliders["AuthoredUnchanged"]
        self.assertEqual(a_no_change["path"], "authored_upgrade")
        self.assertTrue(a_no_change["editable"])
        self.assertIsNone(a_no_change["push_vector"])
        np.testing.assert_array_equal(a_no_change["conform_delta"], a_no_change["authored_input"])
        np.testing.assert_array_equal(a_no_change["authored_upgrade_net_change"], np.zeros_like(sg_sel.verts))
        self.assertEqual(a_no_change["stretch_changed_verts"], 1)
        np.testing.assert_array_equal(a_no_change["terminal_delta"], captured["pre"]["AuthoredUnchanged"])
        self.assertAlmostEqual(float(a_no_change["stretch_net_change"][0, 2]), -0.05, places=6)
        stress_change = captured["post"]["AuthoredUnchanged"] - a_no_change["terminal_delta"]
        self.assertAlmostEqual(float(stress_change[0, 0]), 0.5, places=6)

        # An authored field that bypasses conforming belongs to fixed context.
        self.assertEqual(sliders["UntouchedDisk"]["path"], "unchanged")
        self.assertFalse(sliders["UntouchedDisk"]["editable"])
        self.assertIsNone(sliders["UntouchedDisk"]["conform_delta"])
        self.assertIsNone(sliders["UntouchedDisk"]["push_vector"])

    def test_equality_with_tracing_off(self):
        sg_sel = _grid(3, 3, z=0.0)
        sg_sib = _grid(3, 3, z=2.0)
        sg_body = _grid(3, 3, z=-1.0)

        conv_off = _make_converter()
        deltas_off, edit_off = _run_pipeline(conv_off, SyntheticEngine(), sg_sel, sg_sib, sg_body)

        conv_on = _make_converter()
        tracer = PreStressTrace(conv_on, SyntheticEngine)
        with tracer.installed():
            deltas_on, edit_on = _run_pipeline(
                conv_on, SyntheticEngine(), sg_sel, sg_sib, sg_body,
                observer=lambda n, sg, pf, ed, _: tracer.consume(sg, pf, ed) if n == "Selected" else tracer.discard(sg, pf, ed),
            )

        self.assertEqual(edit_off, edit_on)
        self.assertEqual(deltas_off.keys(), deltas_on.keys())
        for name in deltas_off:
            self.assertEqual(deltas_off[name].keys(), deltas_on[name].keys())
            for s in deltas_off[name]:
                np.testing.assert_array_equal(deltas_off[name][s], deltas_on[name][s])

    def test_mismatch_and_identical_geometry_ambiguity_rejected(self):
        sg = _grid(3, 3, z=0.0)
        conv = _make_converter()
        engine = SyntheticEngine()
        tracer = PreStressTrace(conv, SyntheticEngine)
        with tracer.installed():
            d = engine.conform_single_slider_delta(sg.verts, None, sg.tris, sg.topo, {}, "GenWithPush")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                tracer.consume(copy.deepcopy(sg), {"GenWithPush": d + 1.0}, {"GenWithPush"})
            with self.assertRaisesRegex(ValueError, "missing"):
                tracer.consume(copy.deepcopy(sg), {}, {"GenWithPush"})
            with self.assertRaisesRegex(ValueError, "missing from pre-stress trace"):
                tracer.consume(copy.deepcopy(sg), {"GenWithPush": d, "ExtraEdit": d}, {"GenWithPush", "ExtraEdit"})

        # Identical geometry shapes with identical terminal editable deltas fail closed on consume.
        sg1 = _grid(3, 3, z=0.0)
        sg2 = _grid(3, 3, z=0.0)
        tracer.clear()
        with tracer.installed():
            d1 = engine.conform_single_slider_delta(sg1.verts, None, sg1.tris, sg1.topo, {}, "GenNoPush")
            d2 = engine.conform_single_slider_delta(sg2.verts, None, sg2.tris, sg2.topo, {}, "GenNoPush")
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                tracer.consume(copy.deepcopy(sg1), {"GenNoPush": d1}, {"GenNoPush"})
            self.assertTrue(np.array_equal(d1, d2))

    def test_cleanup_on_exception_restores_patches_and_clears_state(self):
        sg = _grid(3, 3, z=0.0)
        conv = _make_converter()
        orig_limit = conv.limit_delta_stretch
        orig_conform = SyntheticEngine.conform_single_slider_delta
        orig_push = SyntheticEngine._compute_pushout_vector

        class BoomEngine(SyntheticEngine):
            def _compute_pushout_vector(self, *args, **kwargs):
                raise RuntimeError("boom")

        tracer = PreStressTrace(conv, BoomEngine)
        with self.assertRaisesRegex(RuntimeError, "boom"):
            with tracer.installed():
                BoomEngine().conform_single_slider_delta(sg.verts, None, sg.tris, sg.topo, {}, "GenWithPush")

        self.assertIs(conv.limit_delta_stretch, orig_limit)
        self.assertIs(SyntheticEngine.conform_single_slider_delta, orig_conform)
        self.assertIs(SyntheticEngine._compute_pushout_vector, orig_push)
        self.assertEqual(tracer._live, {})
        self.assertEqual(tracer._active_conform, [])
        self.assertEqual(tracer._stress_depth, 0)

    def test_lazy_engine_and_inplace_engine_mutation(self):
        sg = _grid(3, 3, z=0.0)

        class InPlaceEngine(SyntheticEngine):
            def conform_single_slider_delta(
                self, armor_verts, armor_normals, armor_tris, topo,
                binding, slider_name, existing_delta=None, is_body=False,
            ):
                if existing_delta is not None:
                    existing_delta[0, 2] += 0.3  # mutate input buffer in place
                    push, _ = self._compute_pushout_vector(
                        armor_verts, armor_normals, armor_tris, topo, binding, None, armor_verts + existing_delta
                    )
                    existing_delta += push
                    return existing_delta
                return super().conform_single_slider_delta(
                    armor_verts, armor_normals, armor_tris, topo,
                    binding, slider_name, existing_delta=existing_delta, is_body=is_body,
                )

        class LazyEngine:
            def __init__(self, factory):
                self._factory = factory
                self._engine = None

            def __getattr__(self, name):
                if self._engine is None:
                    self._engine = self._factory()
                return getattr(self._engine, name)

        def inplace_limit(verts, topo, delta, max_ratio, binding=None):
            delta[1, 2] -= 0.04  # mutate delta buffer in place
            return delta, 1

        conv = SimpleNamespace(
            limit_delta_stretch=inplace_limit,
            run_stress_rounds=lambda *args, **kwargs: (0, 0),
        )
        lazy = LazyEngine(InPlaceEngine)
        tracer = PreStressTrace(conv, InPlaceEngine)
        with tracer.installed():
            inp = np.full_like(sg.verts, 0.2)
            d = lazy.conform_single_slider_delta(sg.verts, None, sg.tris, sg.topo, {}, "Auth", existing_delta=inp)
            new_d, n_chg = conv.limit_delta_stretch(sg.verts, sg.topo, d, 1.8)
            self.assertEqual(n_chg, 1)
            # Direct stress call (without run_stress_rounds) must still be excluded.
            lazy.calibrate_stacked_stress_pose(
                sg.verts, None, sg.tris, sg.topo, {}, {"Auth": new_d.copy()}, "pose", {"Auth": 1.0}, ["Auth"]
            )
            rep = tracer.consume(copy.deepcopy(sg), {"Auth": new_d.copy()}, {"Auth"})

        rec = rep["sliders"]["Auth"]
        np.testing.assert_allclose(rec["authored_input"], 0.2, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["push_entry_delta"][0, 2], 0.5, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["push_vector"][0, 2], 0.25, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["conform_delta"][0, 2], 0.75, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["stretch_pre_delta"][1, 2], 0.2, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["stretch_post_delta"][1, 2], 0.16, rtol=1e-6, atol=1e-6)
        np.testing.assert_allclose(rec["terminal_delta"], new_d, rtol=1e-6, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
