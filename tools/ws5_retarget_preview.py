"""Export a visual-only BodySlide/MO2 preview shadow for a retargeting OSD.

VISUAL INSPECTION ONLY -- NOT A PRODUCTION OR ADOPTION CANDIDATE.
Enforces:
- Source capture manifest, asset, and zap parity (`--verify-zaps` for unrelated zaps).
- Fresh native H9b replay parity (cloth, body, selections, scoring, all 27 guard scores).
- Eligible slider subset, exact fixed-field preservation, and locked/X-freeze/group bounds.
- Reloaded shadow OSD/OSP/NIF parity with the decoded candidate fields.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from unittest.mock import patch

import numpy as np

from ws5_cached import check_capture_dependencies, verify_zaps
import ws5_feasibility as feasibility
import ws5_native_audit as audit
import ws5_native_slider_shadow as shadow
import ws5_probe as probe
import ws5_replay_cache as cache
import ws5_slider_fit as fit


def export_retarget_preview(directory, traced, capture, report, scoring, state, selected, label):
    morph, metrics = probe.MorphEngine, probe.Metrics
    old_cloth, old_parts, old_info = audit.load_outfit(
        traced, capture, probe.Bench, probe.Converter, morph
    )
    shadow.require_equal(state["cloth"], old_cloth, "Native H9b cloth")
    shadow.require_equal(state["parts"], old_parts, "Native H9b body")
    shadow.require_equal(state["info"], old_info, "Native H9b selections")
    shadow.require_equal(state["scoring"], scoring, "Native scoring")
    shadow.require_equal(state["capture"]["guards"], capture["guards"], "Native guards")
    shadow.require_equal(state["capture"]["editable"], capture["editable"], "Native editable sliders")
    shadow.require_equal(
        state["scores"],
        {k: value["native_judge"] for k, value in report["poses"].items()},
        "Fresh H9b judge scores",
    )

    eligible = set(fit.eligible_fields(state, capture["guards"]))
    _, replacements = morph.read_osd(str(selected))
    names = sorted(replacements)
    if not names or not set(names) <= eligible:
        raise ValueError("Candidate OSD sliders must be a nonempty subset of eligible fields")
    fields = old_cloth["fields"]
    expected = fit.decode_fields(fields, names, state["block_map"], old_cloth["xf"], morph, selected)
    if set(expected) != set(fields) or any(
        not np.array_equal(expected[k], fields[k]) for k in fields if k not in names
    ):
        raise ValueError("Candidate modified non-editable fields")

    sg, _, _, rest, oracle, _, _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    lock_drift = 0.0
    frozen_x_drift = 0.0
    group_drift = 0.0
    for name in names:
        delta = expected[name].astype(float) - fields[name]
        lock_drift = max(lock_drift, float(np.abs(delta[locked]).max(initial=0.0)))
        frozen_x_drift = max(frozen_x_drift, float(np.abs(delta[freeze, 0]).max(initial=0.0)))
        for group in groups:
            group_drift = max(group_drift, float(np.abs(delta[group] - delta[group[0]]).max()))
    if max(lock_drift, frozen_x_drift, group_drift) > fit.ROUNDTRIP_TOL:
        raise ValueError(
            f"Candidate changes protected rows or group offsets "
            f"(lock={lock_drift:.6g}, x={frozen_x_drift:.6g}, group={group_drift:.6g})"
        )

    shape = re.sub(r"[^\w.-]+", "_", capture["shape"]).strip("._") or "Shape"
    tag = re.sub(r"[^\w.-]+", "_", label).strip("._") or "retarget"
    destination = directory / f"{shape}_{tag}_PREVIEW_SHADOW"
    if destination.exists():
        raise FileExistsError(f"Destination already exists: {destination}")

    with tempfile.TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp) / "candidate"
        shutil.copytree(Path(traced) / "CalienteTools", stage / "CalienteTools")
        body_slide, sset, mapping = probe.ws5_native_correction._find_target_sliderset(
            stage, capture["target"], capture["shape"]
        )
        shadow.require_equal(old_info["sliderset"], sset.get("name"), "Candidate SliderSet")
        shadow.require_equal(
            state["block_map"],
            {name: {k: v for k, v in entry.items() if k != "osd_path"} for name, entry in mapping.items()},
            "Native OSP mapping",
        )
        changed = shadow.patch_blocks(body_slide, mapping, replacements, len(sg.verts), morph)
        cloth, parts, info = audit.load_outfit(stage, capture, probe.Bench, probe.Converter, morph)
        shadow.require_equal(dict(old_cloth, fields=expected), cloth, "Reloaded candidate cloth")
        shadow.require_equal(old_parts, parts, "Reloaded candidate body")
        shadow.require_equal(old_info, info, "Reloaded candidate selections")

        body = probe.ws5_native_context.native_ref(parts)
        stack = morph.stack_weighted_deltas
        rows = {}
        for guard in capture["guards"]:
            key, weights = guard["pose_key"], guard["weights"]
            posed = sg.verts + stack(cloth["fields"], weights, sg.verts)
            base = sg.verts + stack(fields, weights, sg.verts)
            surface = metrics.prepare_body_surface(
                body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts),
                body.base_tri_arr,
            )
            score = probe.judge_snapshot(sg, posed, surface, rest, oracle, scoring, key)
            move = np.linalg.norm(posed - base, axis=1)
            rows[key] = dict(
                score=score,
                peak=float(move.max()),
                vertex=int(move.argmax()),
                rms=float(np.sqrt(np.mean(move ** 2))),
            )

        stage.rename(destination)

    worst = max(rows, key=lambda k: rows[k]["peak"])
    contact_keys = ("pen_confirmed", "pen_tris", "body_poke")
    return dict(
        preview_only=True,
        not_for_production=True,
        source_osd=str(selected),
        artifact_sha256=cache.digest(selected),
        label=tag,
        changed_sliders=changed,
        locked_drift=lock_drift,
        frozen_x_drift=frozen_x_drift,
        group_drift=group_drift,
        h9b_travel=dict(
            peak=rows[worst]["peak"],
            peak_pose=worst,
            vertex=rows[worst]["vertex"],
            rms=max(r["rms"] for r in rows.values()),
            over_3u_poses=sum(r["peak"] > feasibility.MAX_MOVE for r in rows.values()),
        ),
        peak_stretch=max(r["score"]["worst_edge_stretch"] for r in rows.values()),
        over_4u_poses=sum(r["score"]["worst_edge_stretch"] > 4.0 for r in rows.values()),
        contact_poses=sum(any(r["score"][k] for k in contact_keys) for r in rows.values()),
        spike_verts=sum(r["score"]["spike_verts"] for r in rows.values()),
        scored_poses=len(rows),
        shadow_folder=destination.name,
        shadow_path=str(destination),
        poses=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Captured ws5_probe_* run directory")
    parser.add_argument("osd", type=Path, help="Decoded retargeting OSD to export for BodySlide preview")
    parser.add_argument("--label", default="retarget", help="Tag for the shadow output folder")
    parser.add_argument(
        "--verify-zaps",
        action="store_true",
        help="Allow changed BuildSelection.xml only after target and body zap validation",
    )
    args = parser.parse_args()

    selected = args.osd.resolve()
    if not selected.is_file() or selected.suffix.lower() != ".osd":
        raise ValueError(f"Expected an existing .osd file: {selected}")
    folder = args.capture.resolve() / "replay_cache"
    if not folder.is_dir():
        raise ValueError(f"Missing replay_cache under {args.capture}")

    zap_check = {}

    def verify_inputs(identity):
        current = cache.dependencies(probe, identity["target"])
        if args.verify_zaps:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                if prior and current["assets"][path] != prior:
                    zap_check.update(path=path, expected=current["assets"][path])
                    current["assets"][path] = prior
        check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, raw = cache.read_bundle(folder, verify_inputs)
    if zap_check:
        verify_zaps(probe, identity["target"], raw, **zap_check)
    state = cache.restore(raw, probe)
    guards = state["capture"]["guards"]
    eligible = set(fit.eligible_fields(state, guards))
    _, preview_blocks = probe.MorphEngine.read_osd(str(selected))
    names = sorted(preview_blocks)
    if not names or not set(names) <= eligible:
        raise ValueError("OSD sliders must be a nonempty subset of eligible fields")
    fit.decode_fields(state["cloth"]["fields"], names, state["block_map"], state["cloth"]["xf"],
                      probe.MorphEngine, selected)

    original_run = probe.ws5_native_correction.run
    create_run_dir = probe.Bench._create_unique_run_dir
    run_directory = None

    def allocate(*a, **kw):
        nonlocal run_directory
        name, directory = create_run_dir(*a, **kw)
        run_directory = Path(directory)
        return name, directory

    def with_preview(untraced, traced, capture, bench, converter, morph, metrics, judge, scoring, **options):
        report = original_run(untraced, traced, capture, bench, converter, morph, metrics, judge, scoring, **options)
        verify_inputs(identity)
        if zap_check:
            verify_zaps(probe, identity["target"], raw, **zap_check)
        result = export_retarget_preview(
            run_directory, traced, capture, report, scoring, state, selected, args.label
        )
        out = run_directory / "retarget_preview.json"
        out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        travel = result["h9b_travel"]
        print(
            f"PREVIEW ONLY (NOT PRODUCTION): {result['label']} | "
            f"guards={result['scored_poses']} contact_poses={result['contact_poses']} "
            f"spikes={result['spike_verts']} peak_stretch={result['peak_stretch']:.4f}u "
            f"h9b_peak={travel['peak']:.4f}u h9b_rms={travel['rms']:.4f}u "
            f"changed_sliders={len(result['changed_sliders'])}\n"
            f"  folder: {result['shadow_path']}\n"
            f"  report: {out}",
            file=sys.__stdout__,
            flush=True,
        )
        return report

    osp = identity["target"]["osp"]
    argv = [
        str(probe.__file__),
        "--native-correction-trace",
        "--expect-engine",
        identity["fingerprint"]["engine_hash"][:6],
        "--probe-osp",
        osp,
        "--probe-shape",
        state["capture"]["shape"],
        "--probe-shape-exact",
    ]
    if identity["target"]["slidersets"]:
        if len(identity["target"]["slidersets"]) != 1:
            raise ValueError("Expected one source SliderSet filter")
        argv += ["--probe-sliderset", identity["target"]["slidersets"][0]]
    with (patch.object(probe.ws5_native_correction, "run", with_preview),
          patch.object(probe.Bench, "_create_unique_run_dir", allocate),
          patch.object(sys, "argv", argv)):
        return probe.main()


if __name__ == "__main__":
    sys.exit(main())
