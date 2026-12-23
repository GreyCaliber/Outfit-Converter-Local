"""Export an isolated BodySlide/Outfit Studio preview shadow for a smooth_split arm.

VISUAL INSPECTION ONLY -- NEVER MODIFIES PRODUCTION FILES, H9b, OR LIVE MODS.
Replays H9b (requiring bitwise parity with the captured run) and the selected
arm (default: int_s), encodes the changed editable blocks into a shadow .osd,
and writes an isolated `<Shape>_<arm>_PREVIEW_SHADOW` folder inside a fresh
`ws5_probe_*` run directory using a fresh traced native H9b copy.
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
import ws5_native_context as context
import ws5_native_slider_shadow as shadow
import ws5_probe as probe
import ws5_replay_cache as cache
import ws5_clearance_restore_screen as restore_screen
import ws5_feather_mode_screen as feather_screen
import ws5_slider_fit as fit
import ws5_smooth_split_screen as split_screen
import ws5_upstream

ALL_MODES = tuple(dict.fromkeys((*split_screen.ALL_MODES, *restore_screen.ALL_MODES, *feather_screen.ALL_MODES)))


def _arm_screen(mode):
    if mode in split_screen.ALL_MODES:
        return split_screen
    if mode in restore_screen.ALL_MODES:
        return restore_screen
    return feather_screen


def build_shadow_fields(state, mode, osd_path):
    converter, morph = probe.Converter, probe.MorphEngine
    capture, cloth = state["capture"], state["cloth"]
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])

    screen = _arm_screen(mode)
    control_replayed, control_stats = screen.replay_arm(converter, morph, state, mode=None)
    ws5_upstream.require_parity(control_replayed, capture["legacy"])

    replayed, arm_stats = screen.replay_arm(converter, morph, state, mode=mode)
    final, changes = context.materialize(
        replayed,
        capture["fields"],
        capture["legacy"],
        cloth["fields"],
        editable,
        blocked,
        cloth["xf"],
        morph,
        retained_authored=state["retained_authored"],
    )
    changed = sorted(changes["changed_sliders"])
    if not changed:
        raise ValueError(f"Arm {mode} produced 0 changed sliders")

    mapping = state["block_map"]
    missing = [n for n in changed if n not in mapping]
    if missing:
        raise ValueError(f"Changed sliders missing from OSP block map: {missing}")

    corrections = [final[n] - cloth["fields"][n] for n in changed]
    expected = fit.serialize(
        cloth["fields"], corrections, changed, mapping, cloth["xf"], morph, osd_path
    )
    _, replacements = morph.read_osd(str(osd_path))
    return dict(
        changed=changed,
        suppressed=sorted(changes["tier3_changes_suppressed"]),
        replacements=replacements,
        expected=expected,
        control_stats=control_stats,
        arm_stats=arm_stats,
    )


def export_preview(directory, traced, capture, report, scoring, state, mode, built,
                   *, archived_selection=False, verified_unrelated_zaps=()):
    morph, metrics = probe.MorphEngine, probe.Metrics
    old_cloth, old_parts, old_info = audit.load_outfit(
        traced, capture, probe.Bench, probe.Converter, morph
    )
    shadow.require_equal(state["cloth"], old_cloth, "Native H9b cloth")
    shadow.require_equal(state["parts"], old_parts, "Native H9b body")
    if not archived_selection:
        if verified_unrelated_zaps:
            allowed = set(verified_unrelated_zaps)
            shadow.require_equal(
                dict(state["info"], active_zaps=[z for z in state["info"]["active_zaps"] if z not in allowed]),
                dict(old_info, active_zaps=[z for z in old_info["active_zaps"] if z not in allowed]),
                "Native H9b selections",
            )
        else:
            shadow.require_equal(state["info"], old_info, "Native H9b selections")
    shadow.require_equal(state["scoring"], scoring, "Native scoring")
    shadow.require_equal(state["capture"]["guards"], capture["guards"], "Native guards")
    shadow.require_equal(state["capture"]["editable"], capture["editable"], "Native editable sliders")
    shadow.require_equal(
        state["scores"],
        {k: value["native_judge"] for k, value in report["poses"].items()},
        "Fresh H9b judge scores",
    )

    pose_ctx = feasibility.pose_context(state, probe)
    sg, _, _, rest, oracle = pose_ctx[:5]
    fields = old_cloth["fields"]
    shape = re.sub(r"[^\w.-]+", "_", capture["shape"]).strip("._") or "Shape"
    tag = re.sub(r"[^\w.-]+", "_", mode).strip("._") or "arm"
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
        patched = shadow.patch_blocks(body_slide, mapping, built["replacements"], len(sg.verts), morph)
        cloth, parts, info = audit.load_outfit(stage, capture, probe.Bench, probe.Converter, morph)
        shadow.require_equal(dict(old_cloth, fields=built["expected"]), cloth, "Reloaded candidate cloth")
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
    totals = {
        k: int(sum(r["score"][k] for r in rows.values()))
        for k in ("spike_verts", "body_poke", "pen_tris", "fold_tris", "smear", "crush", "float_n")
    }
    return dict(
        preview_only=True,
        not_for_production=True,
        mode=mode,
        config=(
            split_screen.ARM_CONFIGS[mode]
            if mode in split_screen.ALL_MODES
            else restore_screen.INT_S_CONFIG
        ),
        coarse_stretch_fix=True,
        pushout_patch=(
            "both (no_restore + feather_incl)"
            if mode in split_screen.ALL_MODES
            else f"clearance_restore:{mode} + feather_incl"
        ),
        control_stats=built["control_stats"],
        arm_stats=built["arm_stats"],
        changed_sliders=patched,
        tier3_changes_suppressed=built["suppressed"],
        totals=totals,
        peak_stretch=max(r["score"]["worst_edge_stretch"] for r in rows.values()),
        over_4u_poses=sum(r["score"]["worst_edge_stretch"] > 4.0 for r in rows.values()),
        h9b_travel=dict(
            peak=rows[worst]["peak"],
            peak_pose=worst,
            vertex=rows[worst]["vertex"],
            rms=max(r["rms"] for r in rows.values()),
        ),
        shadow_folder=destination.name,
        shadow_path=str(destination),
        poses=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Captured ws5_probe_* run directory")
    parser.add_argument(
        "--mode",
        choices=ALL_MODES,
        default="int_s",
        help="smooth_split or clearance_restore arm to export (default: int_s)",
    )
    parser.add_argument(
        "--verify-zaps",
        action="store_true",
        help="Allow changed BuildSelection.xml only after target and body zap validation",
    )
    parser.add_argument(
        "--archived-selection",
        action="store_true",
        help="Use the capture's archived selection (e.g. Cloak-main after zap toggle)",
    )
    args = parser.parse_args()

    folder = args.capture.resolve() / "replay_cache"
    if not folder.is_dir():
        raise ValueError(f"Missing replay_cache under {args.capture}")

    zap_check = {}

    def verify_inputs(identity):
        zap_check.clear()
        current = cache.dependencies(probe, identity["target"])
        if args.verify_zaps or args.archived_selection:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                if prior and current["assets"][path] != prior:
                    zap_check.update(path=path, expected=current["assets"][path])
                    current["assets"][path] = prior
        check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, raw = cache.read_bundle(folder, verify_inputs)
    if zap_check and args.verify_zaps:
        verify_zaps(probe, identity["target"], raw, **zap_check)
    state = cache.restore(raw, probe)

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
        selection = verify_zaps(probe, identity["target"], raw, **zap_check) if (zap_check and args.verify_zaps) else {}
        osd_path = run_directory / f"{args.mode}.osd"
        built = build_shadow_fields(state, args.mode, osd_path)
        result = export_preview(
            run_directory, traced, capture, report, scoring, state, args.mode, built,
            archived_selection=args.archived_selection,
            verified_unrelated_zaps=selection.get("unrelated_zaps", ()),
        )
        result["source_osd"] = str(osd_path)
        result["artifact_sha256"] = cache.digest(osd_path)
        out = run_directory / "preview_report.json"
        out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        t = result["totals"]
        tr = result["h9b_travel"]
        print(
            f"PREVIEW ONLY ({result['mode']}): "
            f"Spk={t['spike_verts']} Poke={t['body_poke']} PenT={t['pen_tris']} "
            f"Fold={t['fold_tris']} Smear={t['smear']} Crush={t['crush']} Float={t['float_n']} "
            f"Peak={result['peak_stretch']:.3f}u (>4u={result['over_4u_poses']}) "
            f"h9b_peak={tr['peak']:.3f}u chg={len(result['changed_sliders'])}\n"
            f"  folder: {result['shadow_path']}\n"
            f"  osd:    {osd_path}\n"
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
