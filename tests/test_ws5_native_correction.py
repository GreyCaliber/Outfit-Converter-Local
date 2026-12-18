import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import ws5_native_correction as nc
import ws5_preview
from bench import Metrics


def _write_osd(path, blocks, *, version=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as f:
        f.write(b"\x00DSO")
        f.write(struct.pack("<II", version, len(blocks)))
        for name, (indices, deltas) in blocks.items():
            nb = name.encode("utf-8")
            f.write(struct.pack("<B", len(nb)))
            f.write(nb)
            idx_arr = np.asarray(indices, dtype="<u2")
            dlt_arr = np.asarray(deltas, dtype="<f4")
            f.write(struct.pack("<H", len(idx_arr)))
            for i in range(len(idx_arr)):
                f.write(struct.pack("<Hfff", int(idx_arr[i]), *map(float, dlt_arr[i])))


def _write_osp(converted_dir, *, target="Dress", shape="DressShape", sliders=(), sliderset="TestSet"):
    bs = Path(converted_dir) / "CalienteTools" / "BodySlide"
    (bs / "SliderSets").mkdir(parents=True, exist_ok=True)
    (bs / "ShapeData" / "Folder").mkdir(parents=True, exist_ok=True)
    slider_xml = []
    for sl in sliders:
        inv = ' invert="true"' if sl.get("invert") else ""
        zap = ' zap="true"' if sl.get("zap") else ""
        data_xml = ""
        if sl.get("has_data", True):
            data_xml = (
                f'      <Data name="{sl["block"]}" target="{target}" local="true">'
                f'{sl["osd"]}\\{sl["block"]}</Data>\n'
            )
        slider_xml.append(f'    <Slider name="{sl["name"]}"{inv}{zap}>\n{data_xml}    </Slider>')
    xml = (
        "<SliderSetInfo>\n"
        f'  <SliderSet name="{sliderset}">\n'
        "    <DataFolder>Folder</DataFolder>\n"
        "    <SourceFile>Outfit.nif</SourceFile>\n"
        f'    <Shape target="{target}">{shape}</Shape>\n'
        + "\n".join(slider_xml)
        + "\n  </SliderSet>\n</SliderSetInfo>\n"
    )
    (bs / "SliderSets" / "Test.osp").write_text(xml, encoding="utf-8")
    return bs / "ShapeData" / "Folder"


def _make_morph():
    def stack(fields, weights, base):
        total = np.zeros_like(base, dtype=np.float64)
        for k, d in fields.items():
            w = float(weights.get(k, 0.0))
            if w != 0.0:
                total += w * np.asarray(d, dtype=np.float64)
        return total

    def sparse_osd_from_dense(d):
        norms = np.linalg.norm(d, axis=1)
        idx = np.flatnonzero(norms > 1e-5)
        return idx, d[idx].astype(np.float32)

    def dense_delta_from_osd_block(n, indices, deltas):
        dense = np.zeros((n, 3), dtype=np.float32)
        dense[indices] = deltas
        return dense

    return SimpleNamespace(
        stack_weighted_deltas=stack,
        sparse_osd_from_dense=sparse_osd_from_dense,
        dense_delta_from_osd_block=dense_delta_from_osd_block,
        apply_xf_deltas=lambda d, xf, invert=False: d,
    )


def _make_metrics():
    return SimpleNamespace(
        DEFAULT_EPS_REST=0.0,
        prepare_body_surface=lambda v, t, n=None: SimpleNamespace(verts=v, tris=t),
        build_rest_oracle=lambda v, t, rest, eps_rest=0.0: SimpleNamespace(eps=eps_rest),
        unique_edges=Metrics.unique_edges,
        compute_spikes=Metrics.compute_spikes,
        compute_folds=Metrics.compute_folds,
    )


def _clean_judge(sg_eval, posed, surf, rest, oracle, scoring, pose_key):
    out = {m: 0 for m in nc.JUDGE_MEASURES}
    out["worst_edge_stretch"] = 1.0
    out["pen_max"] = float(max(0.0, np.max(np.abs(posed))))
    return out


class TestNativeCorrection(unittest.TestCase):
    def test_authored_relaxation_freezes_other_vertices_and_midline_x(self):
        field = np.array([[3, 4, 0], [0, 0, 0], [0, 0, 2]], dtype=np.float32)
        edges = (np.array([0, 0]), np.array([1, 2]))
        active = np.array([True, False, False])
        caps = np.array([1.0, 1.0, 1.0])
        freeze_x = np.array([True, False, False])
        correction = nc.ws5_authored_spike.local_relaxation(field, edges, active, caps, freeze_x)
        np.testing.assert_array_equal(correction[1:], 0.0)
        self.assertEqual(correction[0, 0], 0.0)
        self.assertLess(correction[0, 1], 0.0)
        self.assertGreater(correction[0, 2], 0.0)
        self.assertAlmostEqual(float(np.linalg.norm(correction[0])), 1.0)

    def test_conform_input_spike_attributes_signed_authored_and_generated_motion(self):
        rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0]], dtype=np.float32)
        tris = np.array([[0, 1, 2], [1, 0, 3]])
        sg = SimpleNamespace(verts=rest, tris=tris)
        edges = np.column_stack(Metrics.unique_edges(tris))
        authored = np.zeros_like(rest)
        generated = authored.copy()
        authored[3, 1] = 5.0
        generated[3, 1] = 5.0
        ids, witnesses = nc.conform_input_spikes(
            sg, edges, rest + authored + generated, np.zeros_like(rest), authored, generated, [3],
            {"authored": {"Negative": -authored / 2}, "generated": {"Positive": generated}},
            {"Negative": -2.0, "Positive": 1.0}, Metrics,
        )
        self.assertEqual(ids["requires_authored_and_generated"], [3])
        witness, = witnesses
        self.assertEqual(witness["vertex"], 3)
        self.assertEqual([row["projected"] for row in witness["top_sliders"]], [5.0, 5.0])
        self.assertEqual([row["weight"] for row in witness["top_sliders"]], [-2.0, 1.0])

    def test_pre_stress_fold_attribution_separates_conform_paths_and_limiter(self):
        rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0]], dtype=np.float32)
        tris = np.array([[0, 1, 2], [1, 0, 3]])
        sg = SimpleNamespace(verts=rest, tris=tris)
        edges = np.column_stack(Metrics.unique_edges(tris))
        delta = np.zeros_like(rest)
        delta[3, 1] = 1.5
        final = rest + delta
        cases = (
            (rest, rest + delta * 0.5, rest + delta * 0.5, final, "requires_both_paths"),
            (rest, final, rest, final, "reproduced_by_authored_only"),
            (rest, rest, rest, rest, "introduced_by_limiter"),
            (final, final, final, final, "present_at_conform_input"),
        )
        for entry, authored, generated, conformed, expected in cases:
            with self.subTest(expected=expected):
                result = nc.pre_stress_distortion(
                    sg, edges, np.array([3, 7]), entry, authored, generated, conformed, final, final, Metrics,
                )["fold_triangles"]
                self.assertEqual({k: v for k, v in result.items() if v}, {expected: [3, 7]})

    def test_first_residual_guard_trims_fold_only_when_clearance_allows(self):
        rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0]], dtype=np.float32)
        tris = np.array([[0, 1, 2], [1, 0, 3]])
        push = np.zeros_like(rest)
        push[3, 1] = 1.5
        binding = dict(base_signed=np.ones(4), target_clearance=np.full(4, 0.1))
        locked = np.zeros(4, dtype=bool)

        def trial(distance):
            return nc.guard_first_residual(rest, tris, rest, push, binding, locked, distance, Metrics)

        adjusted, info = trial(lambda q: np.ones(len(q)))
        self.assertEqual(info["reason"], "attenuated")
        self.assertEqual(info["changed_vertices"], 1)
        self.assertLess(info["adjusted_folds"], info["raw_folds"])
        np.testing.assert_array_equal(adjusted, push * 0.5)

        preserved, info = trial(lambda q: q[:, 1])
        np.testing.assert_array_equal(preserved, push)
        self.assertEqual(info["reason"], "clearance_guard")

        locked[3] = True
        preserved, info = trial(lambda q: np.ones(len(q)))
        np.testing.assert_array_equal(preserved, push)
        self.assertEqual(info["reason"], "no_eligible_fold_vertices")

    def test_stress_distortion_uses_original_triangle_ids_and_signed_edge_motion(self):
        rest = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0]], dtype=np.float32)
        tris = np.array([[0, 1, 2], [1, 0, 3]])
        after = rest.copy()
        after[3] = [0, 10, 2]
        sg = SimpleNamespace(verts=rest, tris=tris)
        edges = np.column_stack(Metrics.unique_edges(tris))
        fields = {"Negative": -(after - rest) * 0.5}

        def report(disk):
            return nc.stress_distortion(
                sg, edges, np.array([3, 7]), rest, after, disk, fields, {"Negative": -2.0}, Metrics,
            )

        retained = report(after)
        self.assertEqual(retained["fold_triangles"]["stress_introduced_retained"], [3, 7])
        self.assertIn(3, retained["spike_vertices"]["stress_introduced_retained"])
        witnesses = retained["fold_triangles"]["retained_witnesses"]
        projections = [row["edge_change"]["top_sliders"][0] for row in witnesses if row["edge_change"]]
        self.assertTrue(projections)
        self.assertEqual(projections[0]["weight"], -2.0)
        self.assertGreater(projections[0]["projected"], 0.0)

        calls = nc.retained_distortion_calls(
            sg, edges, np.array([3, 7]),
            [
                ("pre_stress", {"Winter": rest}),
                ("rounds1/calibration01/Winter", {"Winter": after}),
                ("pose_stretch/01", {"Winter": rest}),
                ("rounds2/calibration01/Winter", {"Winter": after}),
            ],
            {"Winter": {"stress_distortion": retained}}, Metrics,
        )
        first, = calls["Winter"]
        self.assertEqual(first, "rounds1/calibration01/Winter")
        self.assertEqual(calls["Winter"][first]["fold_triangles"], [3, 7])

        resolved = report(rest)
        self.assertEqual(resolved["fold_triangles"]["serialization_resolved"], [3, 7])
        self.assertEqual(resolved["fold_triangles"]["stress_introduced_retained"], [])

    def test_retained_authored_write_reconstructs_disk_without_hiding_stage_drift(self):
        with TemporaryDirectory() as tmp:
            u_dir, t_dir = Path(tmp) / "untraced", Path(tmp) / "traced"
            verts = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
            tris = np.array([[0, 1, 2]], dtype=np.int32)
            zero = np.zeros_like(verts)
            authored = zero.copy()
            authored[0, 2] = 0.1
            authored[1, 2] = 1e-7
            block = dict(name="Auth", block="Auth", osd="Test.osd")
            for directory in (u_dir, t_dir):
                folder = _write_osp(directory, sliders=[block])
                _write_osd(folder / "Test.osd", {"Auth": ([0, 1], authored[:2])})
            capture = dict(
                target="Dress", shape="DressShape", sg=SimpleNamespace(verts=verts, tris=tris),
                fields={"Auth": authored}, legacy={"Auth": zero}, editable={"Auth"}, stress=[],
                guards=[dict(pose_key="Winter@1", weights={"Auth": -2.0})],
                trace={"counts": {}, "sliders": {"Auth": dict(
                    path="authored_upgrade", authored_input=authored, authored_upgrade_net_change=zero,
                    post_push_conform_change=None, stretch_net_change=zero, push_vector=None,
                    push_moved_count=None, stretch_changed_verts=0,
                )}},
            )
            cloth = dict(v=verts, t=tris, t_active=tris, xf=None,
                         fields={"Auth": authored}, zap=np.zeros(len(verts), dtype=bool))
            part = dict(v=verts, t_active=tris, fields={})

            def run():
                with patch.object(nc.native, "load_outfit", return_value=(cloth, [part], {"sliderset": "TestSet"})):
                    return nc.run(u_dir, t_dir, capture, None, None, _make_morph(), _make_metrics(), _clean_judge, {})

            report = run()
            self.assertEqual(report["counts"]["retained_authored_writes"], 1)
            self.assertEqual(report["reconstruction"]["max_reconciled_to_disk_error"], 0.0)
            self.assertAlmostEqual(report["poses"]["Winter@1"]["stress"]["max"], 0.2)
            self.assertAlmostEqual(report["poses"]["Winter@1"]["serialization_drift"]["max"], 0.2)
            evidence, = report["attribution"]["retained_authored_writes"]
            self.assertFalse(evidence["authored_payload_matches"])
            self.assertTrue(evidence["retained_authored_verified"])

            # Both outputs can agree while disagreeing with the original authored field.
            unrelated = authored * 2
            for directory in (u_dir, t_dir):
                folder = _write_osp(directory, sliders=[block])
                _write_osd(folder / "Test.osd", {"Auth": ([0, 1], unrelated[:2])})
            cloth["fields"]["Auth"] = unrelated
            with self.assertRaisesRegex(nc.EditableSerializationParityError, "Auth"):
                run()

    def test_serialization_diagnostics_distinguish_skipped_write_from_wrong_payload(self):
        with TemporaryDirectory() as converted:
            names = ("Empty", "Different")
            folder = _write_osp(converted, sliders=[
                dict(name=n, block=n, osd="Test.osd") for n in names
            ])
            old = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0]], dtype=np.float32)
            _write_osd(folder / "Test.osd", {n: ([1], old[1:]) for n in names})
            expected = np.array([[1.0, 0.0, 0.0], [1.5, 0.0, 0.0]], dtype=np.float32)
            capture = dict(
                target="Dress", shape="DressShape", sg=SimpleNamespace(verts=np.zeros_like(old)),
                legacy={"Empty": np.zeros_like(old), "Different": expected},
                trace={"sliders": {"Empty": {"authored_input": old}}},
            )
            cloth = dict(xf=None, fields={n: old for n in names})
            evidence = nc.editable_serialization_evidence(
                converted, capture, cloth, _make_morph(), [dict(slider=n) for n in names],
            )
            empty, different = evidence["sliders"]
            self.assertTrue(evidence["writer_reader_transforms_match"])
            self.assertTrue(empty["writer_skips_empty"])
            self.assertTrue(empty["authored_payload_matches"])
            self.assertIsNone(empty["expected_payload_matches"])
            self.assertFalse(different["writer_skips_empty"])
            self.assertFalse(different["expected_payload_matches"])
            self.assertEqual(different["expected_only_indices"], 1)
            self.assertEqual(different["shared_local_max_error"], 0.5)
            self.assertEqual(different["expected_roundtrip_max_error"], 0.0)
            self.assertEqual(different["disk_reconstruction_max_error"], 0.0)

    def test_signed_weighted_cancellation_before_norm(self):
        with TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "untraced"
            t_dir = Path(tmp) / "traced"
            deltas = {
                "GenA": np.array([[1.0, 0.0, 0.0], [0.5, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
                "GenB": np.array([[2.0, 0.0, 0.0], [0.25, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
                "NegC": np.array([[0.0, 1.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32),
            }
            # Direct helper check with negative weights and weights > 1.
            weights = {"GenA": 1.6, "GenB": -0.8, "NegC": -1.5, "Unused": 2.0}
            vec = nc.sum_signed_weighted_deltas(deltas, weights, 3)
            # Vertex 0: 1.6*[1,0,0] + (-0.8)*[2,0,0] + (-1.5)*[0,1,0] = [0, -1.5, 0]
            np.testing.assert_allclose(vec[0], [0.0, -1.5, 0.0], atol=1e-12)
            # Vertex 1: 1.6*[0.5,0,0] + (-0.8)*[0.25,0,0] = [0.6, 0, 0]
            np.testing.assert_allclose(vec[1], [0.6, 0.0, 0.0], atol=1e-12)
            ubound = nc._unsigned_weighted_norm_bound(deltas, weights, 3)
            metrics = nc._vector_field_metrics(vec, unsigned_bound=ubound)
            # Unsigned bound at vertex 0 is 1.6 + 1.6 + 1.5 = 4.7, signed norm is 1.5 -> cancel = 3.2.
            self.assertAlmostEqual(metrics["max"], 1.5, places=6)
            self.assertAlmostEqual(metrics["max_cancellation"], 3.2, places=6)
            self.assertEqual(metrics["cancelled_verts"], 2)

            # End-to-end cancellation check through ws5_native_correction.run().
            zero = np.zeros((3, 3), dtype=np.float32)
            pre = {
                "GenA": deltas["GenA"].copy(),
                "GenB": deltas["GenB"].copy(),
                "NegC": zero.copy(),
            }
            observed = {k: v.copy() for k, v in pre.items()}
            sliders_meta = [
                {"name": "GenA", "block": "Dress_GenA", "osd": "GenA.osd"},
                {"name": "GenB", "block": "Dress_GenB", "osd": "GenB.osd"},
            ]
            for d_dir in (u_dir, t_dir):
                sd = _write_osp(d_dir, sliders=sliders_meta)
                _write_osd(sd / "GenA.osd", {"Dress_GenA": ([0, 1], deltas["GenA"][:2])})
                _write_osd(sd / "GenB.osd", {"Dress_GenB": ([0, 1], deltas["GenB"][:2])})

            trace = {
                "sliders": {
                    "GenA": {
                        "path": "generated",
                        "editable": True,
                        "push_entry_delta": zero.copy(),
                        "push_vector": deltas["GenA"].copy(),
                        "post_push_conform_change": deltas["GenA"].copy(),
                        "conform_delta": deltas["GenA"].copy(),
                        "stretch_net_change": zero.copy(),
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": 2,
                        "stretch_changed_verts": 0,
                    },
                    "GenB": {
                        "path": "generated",
                        "editable": True,
                        "push_entry_delta": zero.copy(),
                        "push_vector": deltas["GenB"].copy(),
                        "post_push_conform_change": deltas["GenB"].copy(),
                        "conform_delta": deltas["GenB"].copy(),
                        "stretch_net_change": zero.copy(),
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": 2,
                        "stretch_changed_verts": 0,
                    },
                    "NegC": {
                        "path": "unchanged",
                        "editable": False,
                        "push_entry_delta": None,
                        "push_vector": None,
                        "post_push_conform_change": None,
                        "conform_delta": None,
                        "stretch_net_change": None,
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": None,
                        "stretch_changed_verts": None,
                    },
                },
                "counts": {
                    "generated": 2,
                    "authored_upgrade": 0,
                    "unchanged": 1,
                    "skipped_zero_output": 0,
                    "no_push": 0,
                    "stretch_called": 2,
                    "stretch_changed": 0,
                },
            }
            verts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
            tris = np.array([[0, 1, 2]], dtype=np.int32)
            sg = SimpleNamespace(verts=verts, tris=tris)
            capture = dict(
                target="Dress",
                shape="DressShape",
                sg=sg,
                fields=pre,
                legacy=observed,
                editable={"GenA", "GenB"},
                stress=[dict(name="BustierXL", weights=weights)],
                guards=[dict(pose_key="BustierXL@1", weights=weights)],
                trace=trace,
            )
            cloth = {
                "v": verts.copy(),
                "t": tris.copy(),
                "t_active": tris.copy(),
                "zap": np.zeros(3, dtype=bool),
                "fields": {k: v.copy() for k, v in observed.items() if k != "NegC"},
            }
            part = {"v": verts.copy(), "t_active": tris.copy(), "fields": {}}
            info = {
                "sliderset": "TestSet",
                "source_nif": "Outfit.nif",
                "active_zaps": [],
                "nonzero_unspecified_defaults": [],
                "cloth_zapped_vertices": 0,
                "body_shapes": ["Body"],
            }
            with patch.object(nc.native, "load_outfit", return_value=(cloth, [part], info)):
                report = nc.run(
                    u_dir, t_dir, capture, None, None, _make_morph(), _make_metrics(), _clean_judge, {}
                )
            gp = report["poses"]["BustierXL@1"]["generated_post_push"]
            # GenA and GenB cancel identically on vertex 0 -> peak is vertex 1 (0.6).
            self.assertAlmostEqual(gp["max"], 0.6, places=5)
            self.assertEqual(gp["worst_vertex"], 1)
            self.assertAlmostEqual(gp["max_cancellation"], 3.2, places=5)
            self.assertTrue(report["reconstruction"]["passed"])

    def test_stage_separation_fixed_context_zap_invert_and_compact(self):
        with TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "untraced"
            t_dir = Path(tmp) / "traced"
            verts = np.array(
                [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [2.0, 2.0, 0.0]],
                dtype=np.float32,
            )
            tris = np.array([[0, 1, 2], [1, 2, 3]], dtype=np.int32)
            sg = SimpleNamespace(verts=verts, tris=tris)

            def _f(rows):
                arr = np.zeros((4, 3), dtype=np.float32)
                for idx, vec in rows.items():
                    arr[idx] = vec
                return arr

            gen_push_entry = _f({0: [0.0, 0.1, 0.0]})
            gen_push_post = _f({0: [0.0, 0.2, 0.0]})
            gen_stretch = _f({0: [0.0, -0.05, 0.0]})
            gen_stress = _f({0: [0.0, 0.0, 0.3]})

            gen_nopush = _f({1: [0.4, 0.0, 0.0]})

            auth_init = _f({2: [0.1, 0.0, 0.0]})
            auth_upgrade = _f({2: [0.05, 0.0, 0.0]})
            auth_stress = _f({2: [0.0, 0.0, 0.15]})

            inv_delta = _f({1: [-0.2, 0.0, 0.0]})
            fixed_disk = _f({0: [0.0, 0.0, -0.25]})
            zero = np.zeros((4, 3), dtype=np.float32)

            pre = {
                "GenPush": gen_push_entry + gen_push_post + gen_stretch,
                "GenNoPush": gen_nopush.copy(),
                "AuthUp": auth_init + auth_upgrade,
                "InvSlider": inv_delta.copy(),
                "FixedChanged": zero.copy(),
            }
            pre_before = {k: v.copy() for k, v in pre.items()}
            observed = {
                "GenPush": pre["GenPush"] + gen_stress,
                "GenNoPush": pre["GenNoPush"].copy(),
                "AuthUp": pre["AuthUp"] + auth_stress,
                "InvSlider": inv_delta.copy(),
                "FixedChanged": zero.copy(),
            }
            drift = np.array([2e-5, 0.0, 0.0], dtype=np.float32)
            disk = {
                "GenPush": observed["GenPush"].copy(),
                "GenNoPush": observed["GenNoPush"].copy(),
                "AuthUp": observed["AuthUp"].copy(),
                "InvSlider": inv_delta.copy(),
                "FixedChanged": fixed_disk.copy(),
            }
            disk["GenPush"][0] += drift

            sliders_meta = [
                {"name": "GenPush", "block": "Dress_GenPush", "osd": "Dress.osd"},
                {"name": "GenNoPush", "block": "Dress_GenNoPush", "osd": "Dress.osd"},
                {"name": "AuthUp", "block": "Dress_AuthUp", "osd": "Dress.osd"},
                {"name": "InvSlider", "block": "Dress_Inv", "osd": "Dress.osd", "invert": True},
                {"name": "FixedChanged", "block": "Dress_Fixed", "osd": "Dress.osd"},
                {"name": "ZapHide", "block": "Dress_Zap", "osd": "Dress.osd", "zap": True},
            ]
            for d_dir in (u_dir, t_dir):
                sd = _write_osp(d_dir, sliders=sliders_meta)
                _write_osd(
                    sd / "Dress.osd",
                    {
                        "Dress_GenPush": ([0], disk["GenPush"][[0]]),
                        "Dress_GenNoPush": ([1], disk["GenNoPush"][[1]]),
                        "Dress_AuthUp": ([2], disk["AuthUp"][[2]]),
                        "Dress_Inv": ([1], (-disk["InvSlider"])[[1]]),
                        "Dress_Fixed": ([0], fixed_disk[[0]]),
                        "Dress_Zap": ([3], np.array([[0.0, 0.0, 0.1]], dtype=np.float32)),
                    },
                )

            trace = {
                "sliders": {
                    "GenPush": {
                        "path": "generated",
                        "editable": True,
                        "push_entry_delta": gen_push_entry,
                        "push_vector": gen_push_post.copy(),
                        "post_push_conform_change": gen_push_post,
                        "conform_delta": gen_push_entry + gen_push_post,
                        "stretch_net_change": gen_stretch,
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": 1,
                        "stretch_changed_verts": 1,
                    },
                    "GenNoPush": {
                        "path": "generated",
                        "editable": True,
                        "push_entry_delta": None,
                        "push_vector": None,
                        "post_push_conform_change": None,
                        "conform_delta": gen_nopush,
                        "stretch_net_change": zero.copy(),
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": None,
                        "stretch_changed_verts": 0,
                    },
                    "AuthUp": {
                        "path": "authored_upgrade",
                        "editable": True,
                        "push_entry_delta": None,
                        "push_vector": None,
                        "post_push_conform_change": None,
                        "conform_delta": auth_init + auth_upgrade,
                        "stretch_net_change": zero.copy(),
                        "authored_input": auth_init,
                        "authored_upgrade_net_change": auth_upgrade,
                        "push_moved_count": None,
                        "stretch_changed_verts": 0,
                    },
                    "InvSlider": {
                        "path": "unchanged",
                        "editable": False,
                        "push_entry_delta": None,
                        "push_vector": None,
                        "post_push_conform_change": None,
                        "conform_delta": None,
                        "stretch_net_change": None,
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": None,
                        "stretch_changed_verts": None,
                    },
                },
                "counts": {
                    "generated": 2,
                    "authored_upgrade": 1,
                    "unchanged": 1,
                    "skipped_zero_output": 0,
                    "no_push": 2,
                    "stretch_called": 3,
                    "stretch_changed": 1,
                },
            }
            w = {
                "GenPush": 1.0,
                "GenNoPush": 1.0,
                "AuthUp": 1.0,
                "InvSlider": 1.0,
                "FixedChanged": 1.0,
            }
            guards = [
                dict(pose_key="BustierXL@1", weights=w),
                dict(pose_key="Tier3:DevourmentBelly", weights={"GenPush": 0.5, "FixedChanged": 1.0}),
            ]
            capture = dict(
                target="Dress",
                shape="DressShape",
                sg=sg,
                fields=pre,
                legacy=observed,
                editable={"GenPush", "GenNoPush", "AuthUp"},
                stress=[dict(name="BustierXL", weights=w)],
                guards=guards,
                trace=trace,
            )
            zap_mask = np.array([False, False, False, True])
            cloth = {
                "v": verts.copy(),
                "t": tris.copy(),
                "t_active": tris[:1].copy(),
                "zap": zap_mask,
                "fields": {k: v.copy() for k, v in disk.items()},
            }
            part = {"v": verts.copy(), "t_active": tris.copy(), "fields": {}}
            info = {
                "sliderset": "TestSet",
                "source_nif": "Outfit.nif",
                "active_zaps": ["ZapHide"],
                "nonzero_unspecified_defaults": [],
                "cloth_zapped_vertices": 1,
                "body_shapes": ["Body"],
            }
            seen_pre_poses = []

            def recording_judge(sg_eval, posed, surf, rest, oracle, scoring, pose_key):
                self.assertEqual(len(sg_eval.tris), 1)
                seen_pre_poses.append(posed.copy())
                return _clean_judge(sg_eval, posed, surf, rest, oracle, scoring, pose_key)

            with patch.object(nc.native, "load_outfit", return_value=(cloth, [part], info)):
                report = nc.run(
                    u_dir,
                    t_dir,
                    capture,
                    None,
                    None,
                    _make_morph(),
                    _make_metrics(),
                    recording_judge,
                    {},
                    timing={"untraced_seconds": 1.0, "traced_seconds": 1.05, "overhead_pct": 5.0},
                )

            # Live input fields were never mutated by fixed-context reconciliation.
            for k, arr in pre_before.items():
                np.testing.assert_array_equal(capture["fields"][k], arr)

            self.assertTrue(report["byte_parity"]["passed"])
            self.assertEqual(report["byte_parity"]["generated_blocks_checked"], 2)
            self.assertEqual(report["byte_parity"]["editable_blocks_checked"], 3)
            self.assertEqual(report["counts"]["generated_with_push"], 1)
            self.assertEqual(report["counts"]["generated_no_push"], 1)
            self.assertEqual(report["counts"]["generated_pre_push_transport_unobserved"], 2)
            self.assertEqual(report["counts"]["authored_upgrade_no_push"], 1)
            self.assertEqual(report["counts"]["fixed_fields_completed"], 1)
            self.assertEqual(report["counts"]["zapped_vertices"], 1)

            pose1 = report["poses"]["BustierXL@1"]
            self.assertAlmostEqual(pose1["authored_upgrade"]["max"], 0.05, places=6)
            self.assertAlmostEqual(pose1["generated_post_push"]["max"], 0.20, places=6)
            self.assertAlmostEqual(pose1["stretch_limiter"]["max"], 0.05, places=6)
            self.assertAlmostEqual(pose1["stress"]["max"], 0.30, places=6)
            self.assertAlmostEqual(pose1["serialization_drift"]["max"], 2e-5, places=6)
            self.assertAlmostEqual(pose1["generated_no_push_conform"]["max"], 0.40, places=6)

            # FixedChanged (z=-0.25 at vert 0) evaluated identically in pre_stress and h9b_disk calls.
            self.assertAlmostEqual(seen_pre_poses[0][0, 2], -0.25, places=5)
            self.assertAlmostEqual(seen_pre_poses[1][0, 2], 0.05, places=5)

            compact = ws5_preview.compact_report(
                {"experiment": "P11b_native_correction_trace", "shapes": {"Dress / DressShape": report}}
            )
            cshape = compact["shapes"]["Dress / DressShape"]
            self.assertIn("stage_totals", cshape)
            self.assertIn("BustierXL@1", cshape["key_poses"])
            self.assertIn("Tier3:DevourmentBelly", cshape["key_poses"])
            self.assertNotIn("poses", cshape)

    def test_osd_byte_parity_borderline_empty_and_mismatch_fail_closed(self):
        with TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "untraced"
            t_dir = Path(tmp) / "traced"
            delta_a = np.array([[0.25, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32)
            sliders_meta = [
                {"name": "GenA", "block": "Dress_GenA", "osd": "Dress.osd"},
                # Borderline slider dropped by stress below 1e-5 -> absent from both OSP and OSD.
                {"name": "GenSkipped", "block": "Dress_GenSkipped", "osd": "Dress.osd", "has_data": False},
            ]
            u_sd = _write_osp(u_dir, sliders=sliders_meta)
            t_sd = _write_osp(t_dir, sliders=sliders_meta)
            _write_osd(u_sd / "Dress.osd", {"Dress_GenA": ([0], delta_a[[0]])})
            _write_osd(t_sd / "Dress.osd", {"Dress_GenA": ([0], delta_a[[0]])})

            capture = {
                "target": "Dress",
                "shape": "DressShape",
                "editable": {"GenA", "GenSkipped"},
                "sg": SimpleNamespace(applied_xf=None),
                "legacy": {
                    "GenA": delta_a.copy(),
                    "GenSkipped": np.zeros((2, 3), dtype=np.float32),
                },
                "trace": {
                    "sliders": {
                        "GenA": {"path": "generated"},
                        "GenSkipped": {"path": "generated"},
                    }
                },
            }
            parity = nc.verify_generated_osd_byte_parity(u_dir, t_dir, capture, morph=_make_morph())
            self.assertTrue(parity["passed"])
            self.assertEqual(parity["skipped_empty_generated"], ["GenSkipped"])

            # Non-empty generated block missing on disk must fail closed.
            capture_missing = dict(capture)
            capture_missing["legacy"] = dict(capture["legacy"], GenSkipped=delta_a.copy())
            _write_osp(u_dir, sliders=[
                {"name": "GenA", "block": "Dress_GenA", "osd": "Dress.osd"},
                {"name": "GenSkipped", "block": "Dress_GenSkipped", "osd": "Dress.osd", "has_data": True},
            ])
            _write_osp(t_dir, sliders=[
                {"name": "GenA", "block": "Dress_GenA", "osd": "Dress.osd"},
                {"name": "GenSkipped", "block": "Dress_GenSkipped", "osd": "Dress.osd", "has_data": True},
            ])
            with self.assertRaisesRegex(ValueError, "Generated OSD block missing"):
                nc.verify_generated_osd_byte_parity(u_dir, t_dir, capture_missing, morph=_make_morph())

            # 1-ULP difference between untraced and traced OSD bytes fails closed.
            _write_osp(u_dir, sliders=sliders_meta[:1])
            _write_osp(t_dir, sliders=sliders_meta[:1])
            one_ulp = np.array([[np.nextafter(np.float32(0.25), np.float32(1.0)), 0.0, 0.0]], dtype=np.float32)
            _write_osd(t_sd / "Dress.osd", {"Dress_GenA": ([0], one_ulp)})
            with self.assertRaisesRegex(ValueError, "byte mismatch"):
                nc.verify_generated_osd_byte_parity(u_dir, t_dir, capture, morph=_make_morph())

    def test_fail_closed_aborts(self):
        with TemporaryDirectory() as tmp:
            u_dir = Path(tmp) / "untraced"
            t_dir = Path(tmp) / "traced"
            verts = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
            tris = np.array([[0, 1, 2]], dtype=np.int32)
            delta = np.array([[0.1, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32)
            for d_dir in (u_dir, t_dir):
                sd = _write_osp(d_dir, sliders=[{"name": "GenA", "block": "Dress_GenA", "osd": "Dress.osd"}])
                _write_osd(sd / "Dress.osd", {"Dress_GenA": ([0], delta[[0]])})

            base_trace = {
                "sliders": {
                    "GenA": {
                        "path": "generated",
                        "editable": True,
                        "push_entry_delta": np.zeros_like(delta),
                        "push_vector": delta.copy(),
                        "post_push_conform_change": delta.copy(),
                        "conform_delta": delta.copy(),
                        "stretch_net_change": np.zeros_like(delta),
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": 1,
                        "stretch_changed_verts": 0,
                    },
                    "Fixed": {
                        "path": "unchanged",
                        "editable": False,
                        "push_entry_delta": None,
                        "push_vector": None,
                        "post_push_conform_change": None,
                        "conform_delta": None,
                        "stretch_net_change": None,
                        "authored_input": None,
                        "authored_upgrade_net_change": None,
                        "push_moved_count": None,
                        "stretch_changed_verts": None,
                    },
                },
                "counts": {
                    "generated": 1,
                    "authored_upgrade": 0,
                    "unchanged": 1,
                    "skipped_zero_output": 0,
                    "no_push": 0,
                    "stretch_called": 1,
                    "stretch_changed": 0,
                },
            }

            def make_capture():
                return {
                    "target": "Dress",
                    "shape": "DressShape",
                    "sg": SimpleNamespace(verts=verts.copy(), tris=tris.copy()),
                    "fields": {"GenA": delta.copy(), "Fixed": np.zeros_like(delta)},
                    "legacy": {"GenA": delta.copy(), "Fixed": np.zeros_like(delta)},
                    "editable": {"GenA"},
                    "stress": [dict(name="BustierXL", weights={"GenA": 1.0})],
                    "guards": [dict(pose_key="BustierXL@1", weights={"GenA": 1.0})],
                    "trace": {
                        "sliders": {k: dict(v) for k, v in base_trace["sliders"].items()},
                        "counts": dict(base_trace["counts"]),
                    },
                }

            cloth_ok = {
                "v": verts.copy(),
                "t": tris.copy(),
                "t_active": tris.copy(),
                "zap": np.zeros(3, dtype=bool),
                "fields": {"GenA": delta.copy()},
                "xf": None,
            }
            part_ok = {"v": verts.copy(), "t_active": tris.copy(), "fields": {}}
            info = {"sliderset": "TestSet"}

            # 1. Missing native body pieces
            with patch.object(nc.native, "load_outfit", return_value=(cloth_ok, [], info)):
                with self.assertRaisesRegex(ValueError, "No native body pieces"):
                    nc.run(u_dir, t_dir, make_capture(), None, None, _make_morph(), _make_metrics(), _clean_judge, {})

            # 2. All target triangles zapped
            cloth_zapped = dict(cloth_ok, t_active=tris[:0].copy(), zap=np.ones(3, dtype=bool))
            with patch.object(nc.native, "load_outfit", return_value=(cloth_zapped, [part_ok], info)):
                with self.assertRaisesRegex(ValueError, "All target triangles zapped"):
                    nc.run(u_dir, t_dir, make_capture(), None, None, _make_morph(), _make_metrics(), _clean_judge, {})

            # 3. Non-editable stress mutation
            cap_bad_fixed = make_capture()
            cap_bad_fixed["legacy"]["Fixed"] = delta.copy()
            with patch.object(nc.native, "load_outfit", return_value=(cloth_ok, [part_ok], info)):
                with self.assertRaisesRegex(ValueError, "Stress modified non-editable slider"):
                    nc.run(u_dir, t_dir, cap_bad_fixed, None, None, _make_morph(), _make_metrics(), _clean_judge, {})

            # 4. Editable parity failure (> TOL on disk vs observed)
            cloth_bad_disk = dict(cloth_ok, fields={"GenA": delta * 2.0})
            with patch.object(nc.native, "load_outfit", return_value=(cloth_bad_disk, [part_ok], info)):
                with self.assertRaisesRegex(nc.EditableSerializationParityError, "Editable serialization parity failure") as err:
                    nc.run(u_dir, t_dir, make_capture(), None, None, _make_morph(), _make_metrics(), _clean_judge, {})
                report = err.exception.diagnostics
                self.assertTrue(report["traced_untraced_byte_parity"]["passed"])
                field = report["editable_serialization"]["sliders"][0]
                self.assertTrue(field["expected_payload_matches"])
                self.assertGreater(field["disk_reconstruction_max_error"], 0.0)

            # 5. Judge NaN abort
            def nan_judge(sg_eval, posed, surf, rest, oracle, scoring, pose_key):
                out = _clean_judge(sg_eval, posed, surf, rest, oracle, scoring, pose_key)
                out["pen_max"] = float("nan")
                return out

            with patch.object(nc.native, "load_outfit", return_value=(cloth_ok, [part_ok], info)):
                with self.assertRaisesRegex(ValueError, "Invalid native judge value"):
                    nc.run(u_dir, t_dir, make_capture(), None, None, _make_morph(), _make_metrics(), nan_judge, {})


if __name__ == "__main__":
    unittest.main()
