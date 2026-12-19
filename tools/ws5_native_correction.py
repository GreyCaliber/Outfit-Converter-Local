"""P11b: verify traced/untraced OSD parity and decompose signed per-pose corrections."""
from pathlib import Path
import struct
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import numpy as np

import ws5_native
import ws5_native_audit as native
import ws5_native_context as context
import ws5_authored_spike
import ws5_prestress_repair
import ws5_prestress_clearance
from ws5_bustier_residual import guard_first_residual
from ws5_native_endpoint import outcome
from ws5_native_distortion import (
    compare_bustier_pushes, conform_input_spikes, pre_stress_distortion,
    retained_distortion_calls, stress_distortion,
)
from ws5_stress_trace import StressTrace
import ws5_upstream

TOL = context.TOL
VERT_TOL = 1e-5
OSD_DTYPE = np.dtype([("idx", "<u2"), ("dx", "<f4"), ("dy", "<f4"), ("dz", "<f4")])
STAGE_KEYS = ("authored_upgrade", "generated_post_push", "stretch_limiter", "stress")
SEPARATE_KEYS = ("serialization_drift", "serialization_drift_fixed")
JUDGE_MEASURES = (
    "pen_confirmed",
    "pen_tris",
    "body_poke",
    "pen_max",
    "pen_p99",
    "spike_verts",
    "fold_tris",
    "crush",
    "smear",
    "stretch_edges",
    "worst_edge_stretch",
    "mid_cross",
    "float_n",
)


def read_osd_raw_blocks(filepath):
    """Parse an .osd file while keeping exact raw per-block binary payloads."""
    blocks = {}
    path = Path(filepath)
    if not path.is_file():
        return 1, blocks
    with path.open("rb") as f:
        magic = f.read(4)
        if magic != b"\x00DSO":
            raise ValueError(f"Unsupported .osd header in {filepath}: {magic!r}")
        header = f.read(8)
        if len(header) != 8:
            raise ValueError(f"Truncated .osd header in {filepath}")
        version, num_blocks = struct.unpack("<II", header)
        for _ in range(num_blocks):
            raw_len = f.read(1)
            if len(raw_len) != 1:
                raise ValueError(f"Truncated .osd block header in {filepath}")
            name_len = struct.unpack("<B", raw_len)[0]
            name_bytes = f.read(name_len)
            if len(name_bytes) != name_len:
                raise ValueError(f"Truncated .osd block name in {filepath}")
            name = name_bytes.decode("utf-8", errors="replace")
            count_bytes = f.read(2)
            if len(count_bytes) != 2:
                raise ValueError(f"Truncated .osd count in {filepath}")
            num_diffs = struct.unpack("<H", count_bytes)[0]
            payload = f.read(num_diffs * 14)
            if len(payload) != num_diffs * 14:
                raise ValueError(f"Truncated .osd payload for {name} in {filepath}")
            arr = np.frombuffer(payload, dtype=OSD_DTYPE)
            blocks[name] = (
                count_bytes + payload,
                arr["idx"].copy(),
                np.column_stack((arr["dx"], arr["dy"], arr["dz"])).astype(np.float32),
            )
    return int(version), blocks


def _find_target_sliderset(converted_dir, target, shape):
    bs = Path(converted_dir) / "CalienteTools" / "BodySlide"
    if not (bs / "SliderSets").is_dir():
        raise ValueError(f"Converted SliderSets directory missing in {converted_dir}")
    matches = []
    for osp in sorted((bs / "SliderSets").rglob("*.osp")):
        for ss in ET.parse(osp).getroot().findall("SliderSet"):
            if any(sh.get("target") == target and sh.text == shape for sh in ss.findall("Shape")):
                matches.append(ss)
    if len(matches) != 1:
        raise ValueError("Expected exactly one serialized outfit matching target")
    ss = matches[0]
    root = bs / "ShapeData"
    slider_map = {}
    for sl in ss.findall("Slider"):
        s_name = sl.get("name")
        if not s_name:
            continue
        invert = sl.get("invert", "false").lower() == "true"
        zap = sl.get("zap", "false").lower() == "true"
        data_elems = [d for d in sl.findall("Data") if d.get("target") == target]
        if not data_elems:
            continue
        if len(data_elems) != 1:
            raise ValueError(f"Ambiguous Data blocks for slider {s_name} on target {target}")
        ref = ws5_native.block_ref(root, ss, data_elems[0])
        if ref is None:
            raise ValueError(f"Malformed OSD reference for slider {s_name}")
        osd_path, block_name = ref
        rel_osd = str(osd_path.relative_to(root.resolve())).replace("\\", "/")
        slider_map[s_name] = {
            "osd_path": osd_path,
            "rel_osd": rel_osd,
            "block_name": block_name,
            "invert": invert,
            "zap": zap,
        }
    return bs, ss, slider_map


def verify_generated_osd_byte_parity(untraced_dir, traced_dir, capture, *, morph=None):
    """Compare traced and untraced H9b outputs byte for byte on generated/editable OSD blocks."""
    target = capture["target"]
    shape = capture["shape"]
    editable = set(capture["editable"])
    trace_sliders = capture["trace"]["sliders"]

    _, u_ss, u_map = _find_target_sliderset(untraced_dir, target, shape)
    _, t_ss, t_map = _find_target_sliderset(traced_dir, target, shape)
    if (
        u_ss.get("name") != t_ss.get("name")
        or u_ss.findtext("DataFolder") != t_ss.findtext("DataFolder")
        or u_ss.findtext("SourceFile") != t_ss.findtext("SourceFile")
    ):
        raise ValueError("Untraced and traced SliderSet metadata differ")

    generated_editable = sorted(
        s for s, rec in trace_sliders.items() if rec["path"] == "generated" and s in editable
    )
    comparable_sliders = sorted(
        set(generated_editable) | (editable & (set(u_map) | set(t_map)))
    )

    u_cache = {}
    t_cache = {}

    def load_raw(cache, path):
        key = str(path)
        if key not in cache:
            cache[key] = read_osd_raw_blocks(path)
        return cache[key]

    def _is_nonempty_post_stress(s_name):
        delta = capture.get("legacy", {}).get(s_name)
        if delta is None:
            return False
        if morph is not None and hasattr(morph, "sparse_osd_from_dense"):
            xf = getattr(capture.get("sg"), "applied_xf", None)
            local_d = morph.apply_xf_deltas(delta, xf, invert=True) if hasattr(morph, "apply_xf_deltas") else delta
            idx, _ = morph.sparse_osd_from_dense(local_d)
            return len(idx) > 0
        return float(np.max(np.linalg.norm(delta, axis=1))) > 1e-5

    generated_checked = []
    editable_checked = []
    skipped_empty = []
    osd_files_compared = set()

    for s_name in comparable_sliders:
        in_u = s_name in u_map
        in_t = s_name in t_map
        is_gen = s_name in generated_editable
        if in_u != in_t:
            raise ValueError(f"Slider OSP Data presence differs between untraced and traced: {s_name}")
        if not in_u:
            # Generated editable slider reduced below 1e-5 sparse OSD threshold before/after stress.
            if is_gen:
                skipped_empty.append(s_name)
            continue
        u_meta = u_map[s_name]
        t_meta = t_map[s_name]
        if (
            u_meta["rel_osd"] != t_meta["rel_osd"]
            or u_meta["block_name"] != t_meta["block_name"]
            or u_meta["invert"] != t_meta["invert"]
            or u_meta["zap"] != t_meta["zap"]
        ):
            raise ValueError(f"Slider OSP mapping differs between untraced and traced: {s_name}")

        u_exists = u_meta["osd_path"].is_file()
        t_exists = t_meta["osd_path"].is_file()
        if u_exists != t_exists:
            raise ValueError(f"OSD file existence differs for {s_name}: {u_meta['rel_osd']}")
        if not u_exists:
            if is_gen and _is_nonempty_post_stress(s_name):
                raise ValueError(f"Generated OSD file missing on disk for {s_name}: {u_meta['rel_osd']}")
            if is_gen:
                skipped_empty.append(s_name)
            continue

        u_ver, u_blocks = load_raw(u_cache, u_meta["osd_path"])
        t_ver, t_blocks = load_raw(t_cache, t_meta["osd_path"])
        if u_ver != t_ver:
            raise ValueError(f"OSD version differs for {u_meta['rel_osd']}: {u_ver} vs {t_ver}")
        bname = u_meta["block_name"]
        in_ub = bname in u_blocks
        in_tb = bname in t_blocks
        if in_ub != in_tb:
            raise ValueError(f"OSD block presence differs for {s_name} ({bname})")
        if not in_ub:
            if is_gen and _is_nonempty_post_stress(s_name):
                raise ValueError(f"Generated OSD block missing for {s_name} ({bname})")
            if is_gen:
                skipped_empty.append(s_name)
            continue

        osd_files_compared.add(u_meta["rel_osd"])
        if u_blocks[bname][0] != t_blocks[bname][0]:
            raise ValueError(f"Untraced vs traced OSD byte mismatch on {s_name} ({bname})")
        editable_checked.append(s_name)
        if is_gen:
            generated_checked.append(s_name)

    return {
        "passed": True,
        "sliderset": u_ss.get("name"),
        "generated_blocks_checked": len(generated_checked),
        "editable_blocks_checked": len(editable_checked),
        "skipped_empty_generated": skipped_empty,
        "osd_files_compared": sorted(osd_files_compared),
    }


class EditableSerializationParityError(ValueError):
    """An observer-to-disk mismatch with evidence from the temporary output."""

    def __init__(self, failures, byte_parity, evidence):
        names = ", ".join(row["slider"] for row in failures)
        super().__init__(f"Editable serialization parity failure: {names}")
        self.diagnostics = {
            "traced_untraced_byte_parity": byte_parity,
            "editable_serialization": evidence,
        }


def _osd_payload(indices, deltas):
    count = min(len(indices), 65535)
    entries = np.empty(count, dtype=OSD_DTYPE)
    entries["idx"] = indices[:count]
    entries["dx"], entries["dy"], entries["dz"] = deltas[:count].T
    return struct.pack("<H", count) + entries.tobytes()


def _max_xyz_error(expected, actual):
    residual = np.asarray(expected, dtype=np.float64) - np.asarray(actual, dtype=np.float64)
    if not np.isfinite(residual).all():
        return None
    return float(np.linalg.norm(residual, axis=1).max(initial=0.0))


def editable_serialization_evidence(traced_dir, capture, cloth, morph, failures):
    """Compare the observer's expected write with referenced OSD blocks."""
    _, _, slider_map = _find_target_sliderset(traced_dir, capture["target"], capture["shape"])
    sg = capture["sg"]
    writer_xf = getattr(sg, "applied_xf", None)
    reader_xf = cloth["xf"]
    transforms_match = (
        writer_xf is reader_xf
        or (writer_xf is not None and reader_xf is not None
            and writer_xf[0] == reader_xf[0] and np.array_equal(writer_xf[1], reader_xf[1]))
    )
    zero = np.zeros_like(sg.verts)
    records = []
    cached_blocks = {}
    for failure in failures:
        name = failure["slider"]
        record = dict(failure)
        records.append(record)
        observer = capture["legacy"].get(name)
        ref = slider_map.get(name)
        record.update(observer_present=observer is not None, osp_data_present=ref is not None,
                      disk_field_present=name in cloth["fields"])
        if observer is None or ref is None:
            continue

        idx, delta = morph.sparse_osd_from_dense(morph.apply_xf_deltas(observer, writer_xf, invert=True))
        expected = _osd_payload(idx, delta)
        record.update(osd=ref["rel_osd"], block=ref["block_name"], inverted=ref["invert"],
                      expected_count=len(idx), writer_skips_empty=len(idx) == 0)
        path = ref["osd_path"]
        if path not in cached_blocks:
            cached_blocks[path] = read_osd_raw_blocks(path)[1]
        actual = cached_blocks[path].get(ref["block_name"])
        record["actual_count"] = None if actual is None else len(actual[1])
        record["expected_payload_matches"] = None if not len(idx) or actual is None else expected == actual[0]

        def reconstruct(indices, deltas):
            dense = morph.dense_delta_from_osd_block(len(sg.verts), indices, deltas)
            field = morph.apply_xf_deltas(dense, reader_xf)
            return -field if ref["invert"] else field

        disk = cloth["fields"].get(name, zero)
        record["expected_roundtrip_max_error"] = _max_xyz_error(observer, reconstruct(idx, delta))
        if actual is not None:
            _, disk_idx, disk_delta = actual
            reconstructed = reconstruct(disk_idx, disk_delta)
            common, expected_rows, actual_rows = np.intersect1d(idx, disk_idx, return_indices=True)
            record.update(
                expected_only_indices=len(np.setdiff1d(idx, disk_idx)),
                actual_only_indices=len(np.setdiff1d(disk_idx, idx)),
                shared_local_max_error=_max_xyz_error(delta[expected_rows], disk_delta[actual_rows]) if len(common) else None,
                disk_reconstruction_max_error=_max_xyz_error(disk, reconstructed),
            )
            trace = capture["trace"]["sliders"].get(name, {})
            source = trace.get("authored_input")
            if source is not None:
                authored_idx, authored_delta = morph.sparse_osd_from_dense(
                    morph.apply_xf_deltas(source, writer_xf, invert=True)
                )
                record["authored_payload_matches"] = (
                    _osd_payload(authored_idx, authored_delta) == actual[0]
                )
                # An empty editable write leaves the original block in the OSD.
                # Compare decoded fields because authored blocks can contain tiny sparse rows.
                record["retained_authored_verified"] = bool(
                    trace.get("path") == "authored_upgrade"
                    and not len(idx)
                    and np.isfinite(observer).all()
                    and transforms_match
                    and not ref["invert"] and not ref["zap"]
                    and name in cloth["fields"]
                    and np.array_equal(source, reconstructed)
                    and np.array_equal(reconstructed, disk)
                )
    return {"writer_reader_transforms_match": bool(transforms_match), "sliders": records}


def sum_signed_weighted_deltas(deltas_by_slider, weights, n_verts):
    """Accumulate signed weighted XYZ changes in float64 BEFORE taking vertex norms."""
    total = np.zeros((n_verts, 3), dtype=np.float64)
    for slider_name, delta in deltas_by_slider.items():
        w = float(weights.get(slider_name, 0.0))
        if w != 0.0:
            total += w * np.asarray(delta, dtype=np.float64)
    return total


def _unsigned_weighted_norm_bound(deltas_by_slider, weights, n_verts):
    bound = np.zeros(n_verts, dtype=np.float64)
    for slider_name, delta in deltas_by_slider.items():
        w = abs(float(weights.get(slider_name, 0.0)))
        if w != 0.0:
            bound += w * np.linalg.norm(np.asarray(delta, dtype=np.float64), axis=1)
    return bound


def _vector_field_metrics(vec, *, unsigned_bound=None):
    norms = np.linalg.norm(vec, axis=1)
    n = len(norms)
    nz = norms > 1e-7
    out = {
        "max": round(float(norms.max(initial=0.0)), 6),
        "rms": round(float(np.sqrt(np.mean(norms ** 2))) if n else 0.0, 6),
        "mean": round(float(norms.mean()) if n else 0.0, 6),
        "p95": round(float(np.percentile(norms, 95)) if n else 0.0, 6),
        "nonzero_verts": int(nz.sum()),
        "worst_vertex": int(np.argmax(norms)) if n and float(norms.max(initial=0.0)) > 0.0 else None,
    }
    if unsigned_bound is not None:
        cancel = np.maximum(unsigned_bound - norms, 0.0)
        out["max_cancellation"] = round(float(cancel.max(initial=0.0)), 6)
        out["cancelled_verts"] = int((cancel > 1e-6).sum())
    return out


def _build_stage_maps(trace_report, pre, observed, disk, completed_pre, editable, n_verts):
    sliders = trace_report["sliders"]
    zero = np.zeros((n_verts, 3), dtype=np.float32)

    for s in sorted(set(observed) | set(pre)):
        if s not in editable:
            a = pre.get(s, zero)
            b = observed.get(s, zero)
            if not np.array_equal(a, b):
                raise ValueError(f"Stress modified non-editable slider: {s}")
    for s in sorted(editable):
        if s not in pre or s not in observed:
            raise ValueError(f"Editable slider missing from pre/observed capture: {s}")

    fixed_context = {s: np.array(d, copy=True) for s, d in completed_pre.items() if s not in editable}
    reconciled_h9b = dict(fixed_context)
    for s in editable:
        reconciled_h9b[s] = np.array(observed[s], copy=True)

    stage_maps = {
        "authored_upgrade": {},
        "generated_post_push": {},
        "stretch_limiter": {},
        "stress": {},
        "serialization_drift": {},
        "serialization_drift_fixed": {},
        # Separate baseline and overlapping push/no-push references (never summed independently)
        "authored_initial": {},
        "generated_entry_or_unobserved": {},
        "generated_push_vector_observed": {},
        "authored_push_vector_observed": {},
        "generated_no_push_conform": {},
    }

    counts = dict(trace_report["counts"])
    counts["generated_with_push"] = 0
    counts["generated_no_push"] = 0
    counts["generated_pre_push_transport_unobserved"] = 0
    counts["authored_upgrade_with_push"] = 0
    counts["authored_upgrade_no_push"] = 0
    counts["stretch_unobserved"] = 0
    counts["fixed_in_reconciled"] = len(fixed_context)
    counts["fixed_in_disk"] = len(set(disk) - set(editable))

    for s, rec in sorted(sliders.items()):
        path = rec["path"]
        if path == "generated":
            counts["generated_pre_push_transport_unobserved"] += 1
            if rec["post_push_conform_change"] is not None:
                counts["generated_with_push"] += 1
                stage_maps["generated_post_push"][s] = rec["post_push_conform_change"]
                stage_maps["generated_entry_or_unobserved"][s] = rec["push_entry_delta"]
                if rec["push_vector"] is not None:
                    stage_maps["generated_push_vector_observed"][s] = rec["push_vector"]
            else:
                counts["generated_no_push"] += 1
                if s in editable and rec["conform_delta"] is not None:
                    stage_maps["generated_entry_or_unobserved"][s] = rec["conform_delta"]
                    stage_maps["generated_no_push_conform"][s] = rec["conform_delta"]
        elif path == "authored_upgrade":
            stage_maps["authored_initial"][s] = rec["authored_input"]
            stage_maps["authored_upgrade"][s] = rec["authored_upgrade_net_change"]
            if rec["push_vector"] is not None:
                counts["authored_upgrade_with_push"] += 1
                stage_maps["authored_push_vector_observed"][s] = rec["push_vector"]
            else:
                counts["authored_upgrade_no_push"] += 1
        elif path in ("unchanged", "skipped_zero_output"):
            if s in editable:
                raise ValueError(f"Editable slider recorded unexpected non-edited path {path}: {s}")

        if rec["stretch_net_change"] is not None:
            stage_maps["stretch_limiter"][s] = rec["stretch_net_change"]
        elif s in editable:
            counts["stretch_unobserved"] += 1

    for s in sorted(editable):
        stage_maps["stress"][s] = (
            np.asarray(observed[s], dtype=np.float64) - np.asarray(pre[s], dtype=np.float64)
        )
        stage_maps["serialization_drift"][s] = (
            np.asarray(disk.get(s, zero), dtype=np.float64) - np.asarray(observed[s], dtype=np.float64)
        )

    for s in sorted((set(disk) | set(fixed_context)) - set(editable)):
        d_val = np.asarray(disk.get(s, zero), dtype=np.float64)
        f_val = np.asarray(fixed_context.get(s, zero), dtype=np.float64)
        if not np.array_equal(d_val, f_val):
            stage_maps["serialization_drift_fixed"][s] = d_val - f_val

    return fixed_context, reconciled_h9b, stage_maps, counts


def _summarize_stages(pose_records, stage_names):
    summary = {}
    for stage in stage_names:
        peaks = [p[stage]["max"] for p in pose_records.values()]
        rms_vals = [p[stage]["rms"] for p in pose_records.values()]
        worst_pose = max(pose_records, key=lambda k: (pose_records[k][stage]["max"], k)) if pose_records else None
        worst_rms_pose = max(pose_records, key=lambda k: (pose_records[k][stage]["rms"], k)) if pose_records else None
        summary[stage] = {
            "max_across_guards": round(float(max(peaks, default=0.0)), 6),
            "median_pose_max": round(float(np.median(peaks)) if peaks else 0.0, 6),
            "worst_pose": worst_pose,
            "max_rms_across_guards": round(float(max(rms_vals, default=0.0)), 6),
            "worst_rms_pose": worst_rms_pose,
        }
    return summary


def run(
    untraced_dir,
    traced_dir,
    capture,
    bench,
    converter,
    morph,
    metrics,
    judge,
    scoring,
    *,
    timing=None,
    half_first_bustier=False,
    fold_guard_locks=None,
    authored_spike_locks=None,
    pre_stress_repair=False,
    pre_stress_clearance_locks=None,
    pre_stress_local=False,
    pre_stress_projected=False,
    pre_stress_reference_patch=False,
    pre_stress_reference_search=False,
    pre_stress_reference_batch=False,
    cache_context=None,
):
    """Run P11b verification and signed XYZ stage correction trace on native assets."""
    byte_parity = verify_generated_osd_byte_parity(untraced_dir, traced_dir, capture, morph=morph)

    u_cloth, _, _ = native.load_outfit(untraced_dir, capture, bench, converter, morph)
    cloth, parts, info = native.load_outfit(traced_dir, capture, bench, converter, morph)
    sg = capture["sg"]
    if not np.array_equal(cloth["t"], sg.tris) or not np.allclose(cloth["v"], sg.verts, atol=VERT_TOL, rtol=0):
        raise ValueError("Serialized target geometry differs from observer")
    if set(u_cloth["fields"]) != set(cloth["fields"]) or any(
        not np.array_equal(u_cloth["fields"][k], cloth["fields"][k]) for k in cloth["fields"]
    ):
        raise ValueError("Untraced and traced serialized target fields differ")
    if not np.array_equal(u_cloth["zap"], cloth["zap"]):
        raise ValueError("Untraced and traced zap selection differs")
    if not parts:
        raise ValueError("No native body pieces; cannot verify native correction trace")
    if not len(cloth["t_active"]):
        raise ValueError("All target triangles zapped")

    body = context.native_ref(parts)
    pre = capture["fields"]
    observed = capture["legacy"]
    disk = cloth["fields"]
    editable = set(capture["editable"])
    stress = capture["stress"]
    guards = capture["guards"]
    if len({g["pose_key"] for g in guards}) != len(guards):
        raise ValueError("Duplicate guard pose keys in native correction trace")

    completed_pre, attribution = context.reconcile(
        pre, observed, disk, editable, stress + guards, sg.verts
    )
    failures = attribution["editable_parity_failures"]
    retained_authored = {}
    if failures:
        evidence = editable_serialization_evidence(traced_dir, capture, cloth, morph, failures)
        retained_authored = {
            row["slider"]: capture["trace"]["sliders"][row["slider"]]["authored_input"]
            for row in evidence["sliders"] if row.get("retained_authored_verified")
        }
        unexplained = [row for row in failures if row["slider"] not in retained_authored]
        if unexplained:
            raise EditableSerializationParityError(unexplained, byte_parity, evidence)
        attribution["editable_parity_failures"] = []
        attribution["retained_authored_writes"] = evidence["sliders"]

    n_verts = len(sg.verts)
    fixed_context, reconciled_h9b, stage_maps, counts = _build_stage_maps(
        capture["trace"], pre, observed, disk, completed_pre, editable, n_verts
    )
    counts["fixed_fields_completed"] = len(attribution["fixed_fields_completed"])
    counts["retained_authored_writes"] = len(retained_authored)
    counts["zapped_vertices"] = int(cloth["zap"].sum())

    stack = morph.stack_weighted_deltas
    expected_written = {**reconciled_h9b, **retained_authored}
    sg_eval = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
    edges = np.column_stack(metrics.unique_edges(sg_eval.tris))
    triangle_ids = np.flatnonzero(~cloth["zap"][cloth["t"]].any(axis=1))
    rest = metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    oracle = metrics.build_rest_oracle(
        sg_eval.verts,
        sg_eval.tris,
        rest,
        eps_rest=float(scoring.get("eps_rest", metrics.DEFAULT_EPS_REST)),
    )

    poses = {}
    max_telescoping_err = 0.0
    max_recon_err = 0.0
    max_recon_tol = TOL
    judge_pre_totals = {m: 0 for m in JUDGE_MEASURES}
    judge_disk_totals = {m: 0 for m in JUDGE_MEASURES}
    pre_stress_distortion_totals = {}
    conform_input_spike_totals = {}
    input_sources = {
        "authored": stage_maps["authored_initial"],
        "generated": stage_maps["generated_entry_or_unobserved"],
        "fixed": fixed_context,
    }
    trace_sliders = capture["trace"]["sliders"]

    for guard in guards:
        pose_key = guard["pose_key"]
        w = guard["weights"]
        pose_rec = {}

        for stage in STAGE_KEYS + SEPARATE_KEYS:
            vec = sum_signed_weighted_deltas(stage_maps[stage], w, n_verts)
            ubound = _unsigned_weighted_norm_bound(stage_maps[stage], w, n_verts)
            pose_rec[stage] = _vector_field_metrics(vec, unsigned_bound=ubound)

        # Keep overlapping references strictly separate from the 4 main stage totals.
        for ref_key in ("generated_push_vector_observed", "generated_no_push_conform", "fixed_context"):
            src = fixed_context if ref_key == "fixed_context" else stage_maps[ref_key]
            pose_rec[ref_key] = _vector_field_metrics(sum_signed_weighted_deltas(src, w, n_verts))

        # Reconstruct snapshots with identical fixed-field context and verify tolerances.
        fixed_vec = sum_signed_weighted_deltas(fixed_context, w, n_verts)
        base_init_vec = sum_signed_weighted_deltas(stage_maps["authored_initial"], w, n_verts)
        gen_entry_vec = sum_signed_weighted_deltas(stage_maps["generated_entry_or_unobserved"], w, n_verts)
        auth_up_vec = sum_signed_weighted_deltas(stage_maps["authored_upgrade"], w, n_verts)
        gen_post_vec = sum_signed_weighted_deltas(stage_maps["generated_post_push"], w, n_verts)
        stretch_vec = sum_signed_weighted_deltas(stage_maps["stretch_limiter"], w, n_verts)
        stress_vec = sum_signed_weighted_deltas(stage_maps["stress"], w, n_verts)

        posed_conform_entry = np.asarray(sg.verts, dtype=np.float64) + fixed_vec + base_init_vec + gen_entry_vec
        posed_conformed = posed_conform_entry + auth_up_vec + gen_post_vec
        posed_from_stages = posed_conformed + stretch_vec + stress_vec
        posed_reconciled = np.asarray(sg.verts, dtype=np.float64) + np.asarray(
            stack(reconciled_h9b, w, sg.verts), dtype=np.float64
        )
        posed_pre_recon = np.asarray(sg.verts, dtype=np.float64) + np.asarray(
            stack(completed_pre, w, sg.verts), dtype=np.float64
        )
        posed_disk = np.asarray(cloth["v"], dtype=np.float64) + np.asarray(
            stack(disk, w, cloth["v"]), dtype=np.float64
        )

        for arr_label, arr in (
            ("posed_from_stages", posed_from_stages),
            ("posed_reconciled", posed_reconciled),
            ("posed_pre_recon", posed_pre_recon),
            ("posed_disk", posed_disk),
        ):
            if not np.isfinite(arr).all():
                raise ValueError(f"Non-finite reconstructed coordinates in {arr_label} at {pose_key}")

        telescoping_err = float(np.max(np.abs(posed_from_stages - posed_reconciled)))
        if telescoping_err > TOL:
            raise ValueError(
                f"Stage telescoping reconstruction error {telescoping_err:.6g} exceeds {TOL} at {pose_key}"
            )
        pre_error = float(np.max(np.abs(posed_conformed + stretch_vec - posed_pre_recon)))
        if pre_error > TOL:
            raise ValueError(f"Pre-stress reconstruction error {pre_error:.6g} exceeds {TOL} at {pose_key}")
        pose_tol = max(TOL, VERT_TOL + sum(abs(float(val)) for val in w.values()) * TOL)
        posed_written = posed_reconciled
        if retained_authored:
            posed_written = np.asarray(sg.verts, dtype=np.float64) + np.asarray(
                stack(expected_written, w, sg.verts), dtype=np.float64
            )
        recon_err = float(np.linalg.norm(posed_disk - posed_written, axis=1).max(initial=0.0))
        if not np.isfinite(recon_err) or recon_err > pose_tol:
            raise ValueError(
                f"Pose reconstruction error {recon_err:.6g} exceeds tolerance {pose_tol:.6g} at {pose_key}"
            )

        max_telescoping_err = max(max_telescoping_err, telescoping_err)
        max_recon_err = max(max_recon_err, recon_err)
        max_recon_tol = max(max_recon_tol, pose_tol)

        # Evaluate native body and independent judge 1.4 on consistent snapshots.
        body_posed = body.base_verts + stack(body.body_eval_deltas, w, body.base_verts)
        if not np.isfinite(body_posed).all():
            raise ValueError(f"Non-finite native body vertices at {pose_key}")
        surf = metrics.prepare_body_surface(body_posed, body.base_tri_arr)
        pre_vertices = posed_pre_recon.astype(sg_eval.verts.dtype)
        post_vertices = posed_reconciled.astype(sg_eval.verts.dtype)
        disk_vertices = posed_disk.astype(sg_eval.verts.dtype)
        try:
            m_pre = judge(sg_eval, pre_vertices, surf, rest, oracle, scoring, pose_key)
            m_disk = judge(sg_eval, disk_vertices, surf, rest, oracle, scoring, pose_key)
        except Exception as exc:
            raise ValueError(f"Native judge failed at {pose_key}: {exc}") from exc

        for tag, measures in (("pre_stress", m_pre), ("h9b_disk", m_disk)):
            for m in JUDGE_MEASURES:
                val = measures.get(m)
                if val is None or not np.isfinite(float(val)) or float(val) < 0.0:
                    raise ValueError(f"Invalid native judge value for {tag}.{m} at {pose_key}: {val}")

        for m in JUDGE_MEASURES:
            judge_pre_totals[m] += m_pre[m]
            judge_disk_totals[m] += m_disk[m]

        active_weights = [s for s, val in w.items() if abs(float(val)) > 0.0]
        pose_rec["active_path_counts"] = {
            "authored_upgrade": sum(1 for s in active_weights if s in stage_maps["authored_upgrade"]),
            "generated_with_push": sum(1 for s in active_weights if s in stage_maps["generated_post_push"]),
            "generated_no_push": sum(1 for s in active_weights if s in stage_maps["generated_no_push_conform"]),
            "stretch_called": sum(1 for s in active_weights if s in stage_maps["stretch_limiter"]),
            "fixed_completed": sum(1 for s in active_weights if s in attribution["fixed_fields_completed"]),
            "unchanged": sum(1 for s in active_weights if trace_sliders.get(s, {}).get("path") == "unchanged"),
        }
        pose_rec["reconstruction"] = {
            "telescoping_max_abs": round(telescoping_err, 8),
            "reconciled_to_disk_max": round(recon_err, 6),
            "tolerance": round(pose_tol, 6),
        }
        pose_rec["native_judge"] = {
            "pre_stress": {m: m_pre[m] for m in JUDGE_MEASURES},
            "h9b_disk": {m: m_disk[m] for m in JUDGE_MEASURES},
        }
        pose_rec["stress_distortion"] = stress_distortion(
            sg_eval, edges, triangle_ids, pre_vertices, post_vertices, disk_vertices,
            stage_maps["stress"], w, metrics,
        )
        dtype = sg_eval.verts.dtype
        pre_attribution = pre_stress_distortion(
            sg_eval, edges, triangle_ids, posed_conform_entry.astype(dtype),
            (posed_conform_entry + auth_up_vec).astype(dtype),
            (posed_conform_entry + gen_post_vec).astype(dtype), posed_conformed.astype(dtype),
            pre_vertices, disk_vertices, metrics,
        )
        pose_rec["pre_stress_distortion"] = pre_attribution
        for kind, labels in pre_attribution.items():
            totals = pre_stress_distortion_totals.setdefault(kind, {})
            for label, ids in labels.items():
                totals[label] = totals.get(label, 0) + len(ids)
        sources, witnesses = conform_input_spikes(
            sg_eval, edges, posed_conform_entry.astype(dtype), fixed_vec, base_init_vec, gen_entry_vec,
            pre_attribution["spike_vertices"]["present_at_conform_input"], input_sources, w, metrics,
        )
        pose_rec["conform_input_spikes"] = dict(sources=sources, witnesses=witnesses)
        for label, ids in sources.items():
            conform_input_spike_totals[label] = conform_input_spike_totals.get(label, 0) + len(ids)
        poses[pose_key] = pose_rec

    stress_calls = None
    if capture.get("pre_sg") is not None:
        start = time.perf_counter()

        def stack_with_context(fields, weights, verts):
            return stack({**fixed_context, **{s: fields[s] for s in editable}}, weights, verts)

        trace = StressTrace(converter, stack_with_context, lambda _: guards, split_first_bustier=True)
        with trace.installed():
            replayed = ws5_upstream.replay(converter, capture["engine"], capture["pre_sg"], pre, editable, stress)
            ws5_upstream.require_parity(replayed, observed)
            stages = trace.consume(sg, pre, observed)
        first = retained_distortion_calls(sg_eval, edges, triangle_ids, stages, poses, metrics)
        label = "rounds1/calibration01/BustierXL"
        bustier_poses = {
            key: {"stress_distortion": {kind: {"stress_introduced_retained": ids}
                                        for kind, ids in calls[label].items()}}
            for key, calls in first.items() if label in calls
        }
        bustier = None
        if bustier_poses:
            if trace.bustier_realized is None:
                raise ValueError("Missing first BustierXL redistribution boundary")
            bustier = dict(
                training_pose_pushes=compare_bustier_pushes(
                    sg_eval, edges, trace.bustier_pushes, trace.bustier_realized, metrics,
                ),
                first_appearance=retained_distortion_calls(
                    sg_eval, edges, triangle_ids, trace.bustier_steps, bustier_poses, metrics,
                ),
            )
        stress_calls = dict(
            replay_parity=True, stage_count=len(stages),
            first_appearance=first, first_bustier=bustier,
            seconds=round(time.perf_counter() - start, 3),
        )

    if cache_context is not None:
        if stress_calls is None:
            raise ValueError("Replay cache requires a verified native stress trace")
        _, _, mapping = _find_target_sliderset(traced_dir, capture["target"], capture["shape"])
        cache_context.update(
            cloth=cloth, parts=parts, info=info, completed_pre=completed_pre,
            reconciled_h9b=reconciled_h9b, attribution=attribution,
            retained_authored=retained_authored, fixed_context=fixed_context, stress_stages=stages,
            block_map={name: {k: v for k, v in item.items() if k != "osd_path"}
                       for name, item in mapping.items()},
        )

    candidate_report = None
    candidate_label = "half_first_bustier" if half_first_bustier else "fold_guarded_first_bustier"
    if half_first_bustier or fold_guard_locks is not None:
        if stress_calls is None:
            raise ValueError("First-push trial requires an exact H9b stress replay")
        start = time.perf_counter()
        replay_args = converter, capture["engine"], capture["pre_sg"], pre, editable, stress
        candidate_report = dict(selected="h9b", fraction=0.5, accepted=False)
        if half_first_bustier:
            replayed = ws5_upstream.half_first_bustier_push(*replay_args)
        else:
            def adjust(local, push, verts, normals, tris, topo, binding, body_surf, posed):
                live_sg = SimpleNamespace(verts=verts, normals=normals, topo=topo, binding=binding)
                masks = fold_guard_locks(local, live_sg)
                locked = np.logical_or.reduce([mask for name, mask in masks.items() if name != "front_chest"])
                guarded, info = guard_first_residual(
                    verts, sg_eval.tris, posed, push, binding, locked,
                    lambda points: local._query_body_signed_dist_pts(points, body_surf), metrics,
                )
                candidate_report["first_residual"] = info
                return guarded

            replayed = ws5_upstream.first_bustier_push_trial(*replay_args, adjust)
        try:
            candidate, changes = context.materialize(
                replayed, pre, observed, disk, editable, context.tier3_sliders(stress), cloth["xf"], morph,
                retained_authored=retained_authored,
            )
        except ValueError as exc:
            candidate_report.update(reason=str(exc), strict_shadow_pass=False)
        else:
            if not changes["changed_sliders"]:
                candidate_report.update(changes, reason="no_serialized_change", strict_shadow_pass=False)
            else:
                score = ws5_upstream.evaluate(
                    SimpleNamespace(ref=body), sg_eval, disk, candidate, guards, scoring, metrics,
                    stack, judge, candidate_label=candidate_label, measures_to_score=JUDGE_MEASURES,
                )
                candidate_report.update(changes, **outcome(score), poses=score["poses"],
                                        regression_poses=score["judge_regressions"])
        candidate_report["seconds"] = round(time.perf_counter() - start, 3)

    authored_trial = timing_trial = None
    if pre_stress_repair and (authored_spike_locks is None or stress_calls is None or not byte_parity["passed"]):
        raise ValueError("Pre-stress repair requires native byte parity and exact H9b stress replay")
    control = {} if pre_stress_repair else None
    if authored_spike_locks is not None:
        authored_trial = ws5_authored_spike.run(
            capture, cloth, body, poses, morph, metrics, scoring, judge, authored_spike_locks, JUDGE_MEASURES,
            control=control,
        )

    if pre_stress_repair:
        start = time.perf_counter()
        timing_trial = ws5_prestress_repair.run(
            converter, capture, cloth, body, completed_pre, authored_trial, control, retained_authored,
            morph, metrics, scoring, judge, JUDGE_MEASURES,
        )
        timing_trial["seconds"] = round(time.perf_counter() - start, 3)

    clearance_trial = None
    if pre_stress_clearance_locks is not None:
        if stress_calls is None or not byte_parity["passed"]:
            raise ValueError("Pre-stress clearance trial requires native byte parity and exact H9b replay")
        start = time.perf_counter()
        clearance_args = (
            converter, capture, cloth, body, completed_pre, retained_authored, morph, metrics,
            scoring, judge, JUDGE_MEASURES, pre_stress_clearance_locks,
        )
        if pre_stress_reference_batch:
            clearance_trial = ws5_prestress_clearance.run_reference_batch(*clearance_args)
        else:
            clearance_trial = ws5_prestress_clearance.run(
                *clearance_args, individual=pre_stress_local, projected=pre_stress_projected,
                reference_patch=pre_stress_reference_patch, reference_search=pre_stress_reference_search,
            )
        clearance_trial["seconds"] = round(time.perf_counter() - start, 3)

    clearance_label = ws5_prestress_clearance.LABEL
    if pre_stress_reference_batch:
        clearance_label = ws5_prestress_clearance.REFERENCE_BATCH_LABEL
    elif pre_stress_reference_search:
        clearance_label = ws5_prestress_clearance.REFERENCE_SEARCH_LABEL
    elif pre_stress_reference_patch:
        clearance_label = ws5_prestress_clearance.REFERENCE_PATCH_LABEL
    elif pre_stress_projected:
        clearance_label = ws5_prestress_clearance.PROJECTED_LABEL
    elif pre_stress_local:
        clearance_label = ws5_prestress_clearance.LOCAL_LABEL
    peak_w = context.peak_weights(guards)
    per_slider = {}
    for s in sorted(set(trace_sliders) | set(disk) | set(editable)):
        rec = trace_sliders.get(s)
        per_slider[s] = {
            "path": rec["path"] if rec else "disk_only",
            "editable": s in editable,
            "in_disk": s in disk,
            "peak_abs_guard_weight": round(float(peak_w.get(s, 0.0)), 5),
            "has_push": bool(rec and rec["push_vector"] is not None),
            "push_moved_count": rec["push_moved_count"] if rec else None,
            "stretch_changed_verts": rec["stretch_changed_verts"] if rec else None,
            "authored_upgrade_max": round(float(np.linalg.norm(stage_maps["authored_upgrade"][s], axis=1).max()), 6)
            if s in stage_maps["authored_upgrade"]
            else 0.0,
            "generated_post_push_max": round(
                float(np.linalg.norm(stage_maps["generated_post_push"][s], axis=1).max()), 6
            )
            if s in stage_maps["generated_post_push"]
            else 0.0,
            "stretch_max": round(float(np.linalg.norm(stage_maps["stretch_limiter"][s], axis=1).max()), 6)
            if s in stage_maps["stretch_limiter"]
            else 0.0,
            "stress_max": round(float(np.linalg.norm(stage_maps["stress"][s], axis=1).max()), 6)
            if s in stage_maps["stress"]
            else 0.0,
            "serialization_drift_max": round(
                float(np.linalg.norm(stage_maps["serialization_drift"][s], axis=1).max()), 6
            )
            if s in stage_maps["serialization_drift"]
            else 0.0,
            "push_vector_max": round(float(np.linalg.norm(rec["push_vector"], axis=1).max()), 6)
            if rec and rec["push_vector"] is not None
            else 0.0,
        }

    return {
        "reason": "native_correction_trace_only",
        "selected": "h9b",
        "accepted": False,
        "replay_parity": True,
        "byte_parity": byte_parity,
        "guard_count": len(guards),
        "target": capture["target"],
        "shape": capture["shape"],
        "sliderset": info["sliderset"],
        "native": info,
        "attribution": attribution,
        "counts": counts,
        "reconstruction": {
            "passed": True,
            "max_telescoping_abs_error": round(max_telescoping_err, 8),
            "max_reconciled_to_disk_error": round(max_recon_err, 6),
            "max_pose_tolerance": round(max_recon_tol, 6),
        },
        "stage_totals": _summarize_stages(poses, STAGE_KEYS),
        "serialization_drift_totals": _summarize_stages(poses, SEPARATE_KEYS),
        "overlapping_reference_totals": _summarize_stages(
            poses, ("generated_push_vector_observed", "generated_no_push_conform", "fixed_context")
        ),
        "native_judge": {
            "pre_stress_totals": judge_pre_totals,
            "h9b_disk_totals": judge_disk_totals,
        },
        "stress_calls": stress_calls,
        "pre_stress_distortion_totals": pre_stress_distortion_totals,
        "conform_input_spike_totals": conform_input_spike_totals,
        **({candidate_label: candidate_report} if candidate_report is not None else {}),
        **({ws5_authored_spike.LABEL: authored_trial} if authored_trial is not None else {}),
        **({ws5_prestress_repair.LABEL: timing_trial} if timing_trial is not None else {}),
        **({clearance_label: clearance_trial} if clearance_trial is not None else {}),
        "timing": timing or {},
        "sliders": per_slider,
        "poses": poses,
        "limitation": (
            "Read-only signed XYZ correction trace on native body/garment with reconciled fixed context; "
            "conform input includes unobserved generated transport and completed no-push generated fields; "
            "no production changes, no fixed-context injection into live solve."
        ),
    }
