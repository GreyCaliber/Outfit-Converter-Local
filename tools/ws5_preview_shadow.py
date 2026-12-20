"""Export a P21e/P21f preview shadow folder for visual inspection in Outfit Studio.

VISUAL CLEARANCE PROOF ONLY — NOT A PRODUCTION OR ADOPTION CANDIDATE.
Enforces:
- Source capture manifest, asset, and zap parity (`--verify-zaps` for unrelated zaps).
- Fresh native H9b replay parity (cloth, body, selections, scoring, all 27 guard scores).
- Round-tripped OSD SHA-256, eligible slider set, and strict `z_extremity`-only lock/coupling limits
  (every `rest_tri_bleed` and protection lock remains untouched).
- Exact cached-vs-native score parity on all 27 poses.
Does NOT require 27/27 pass or <=4.0u stretch (Cloak-main stretch is inherited from H9b).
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
import ws5_floor_fit as floor_fit
import ws5_floor_gate as floor_gate
import ws5_native_audit as audit
import ws5_native_slider_shadow as shadow
import ws5_probe as probe
import ws5_replay_cache as cache
import ws5_rim_unlock as rim
import ws5_slider_fit as fit
import ws5_tucked_audit as tucked_audit


def read_preview_candidate(report_path, evidence, trial_name=None):
    trials = evidence["trials"]
    if trial_name is None:
        trial_name = next((k for k in (floor_fit.WITNESS_TRIAL, floor_fit.TRIAL) if k in trials), None)
    if trial_name not in trials or trial_name not in (floor_fit.TRIAL, floor_fit.WITNESS_TRIAL):
        raise ValueError("Expected a P21e-zext or P21f-zext screening.json")
    candidate = trials[trial_name]
    root = (report_path.parent / trial_name).resolve()
    artifact = (report_path.parent / candidate["artifact"]).resolve()
    if not artifact.is_relative_to(root) or artifact.suffix.lower() != ".osd":
        raise ValueError("Preview artifact must be an OSD inside the trial directory")
    if cache.digest(artifact) != candidate["artifact_sha256"]:
        raise ValueError("Preview artifact digest differs")
    return candidate, artifact, trial_name


def export_preview(directory, traced, capture, report, scoring, state, candidate, selected, trial_name):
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

    names = fit.eligible_fields(state, capture["guards"])
    if names != candidate["fields"]:
        raise ValueError("Candidate eligible slider set differs")
    fields = old_cloth["fields"]
    _, replacements = morph.read_osd(str(selected))
    if set(replacements) != set(names):
        raise ValueError("Candidate OSD keys differ from eligible slider list")
    expected = fit.decode_fields(fields, names, state["block_map"], old_cloth["xf"], morph, selected)

    _, relax_ctx, _, _, _ = rim.relax_pose_context(state, probe, "z_extremity")
    sg, _, samples, rest, oracle, _, _, _, locked, freeze, groups, _ = relax_ctx
    ref = state["capture"]["ref"]
    ref_surf = metrics.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    sub, _ = tucked_audit._submasks(old_cloth["v"], old_cloth["t_active"], rest, ref_surf, samples, metrics, eps=0.05)
    bleed_lock = locked & sub["rest_tri_bleed"] & ~sub["rest_vert"]
    floor_fn, _ = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, old_cloth["t_active"])

    for name in names:
        delta = expected[name].astype(float) - fields[name]
        if (np.abs(delta[locked]).max(initial=0.) > fit.ROUNDTRIP_TOL
                or np.abs(delta[freeze, 0]).max(initial=0.) > fit.ROUNDTRIP_TOL
                or any(np.abs(delta[g] - delta[g[0]]).max() > fit.ROUNDTRIP_TOL for g in groups)):
            raise ValueError(f"Preview candidate changes protected rows or group offsets in {name}")

    shape = re.sub(r"[^\w.-]+", "_", capture["shape"]).strip("._") or "Shape"
    tag = trial_name.split("-")[0]
    destination = directory / f"{shape}_{tag}_PREVIEW_SHADOW"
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
            shadow.require_equal(candidate["poses"][key]["score"], score, f"Native preview judge {key}")
            move = np.linalg.norm(posed - base, axis=1)
            rms = float(np.sqrt(np.mean(move ** 2)))
            issues = floor_fn(key, posed, score, state["scores"][key]["h9b_disk"], rms)
            rows[key] = dict(score=score, failures=issues, rms=rms, peak=float(move.max()))

        stage.rename(destination)

    return dict(
        preview_only=True,
        not_for_production=True,
        trial=trial_name,
        selected_step=candidate.get("selected_step", "control"),
        artifact_sha256=cache.digest(selected),
        changed_sliders=changed,
        passed_poses=sum(not r["failures"] for r in rows.values()),
        scored_poses=len(rows),
        shadow_folder=destination.name,
        shadow_path=str(destination),
        poses=rows,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_report", type=Path, help="P21e-zext or P21f-zext screening.json")
    parser.add_argument("--trial", choices=(floor_fit.TRIAL, floor_fit.WITNESS_TRIAL))
    parser.add_argument("--verify-zaps", action="store_true",
                        help="Allow changed BuildSelection.xml only after target and body zap validation")
    args = parser.parse_args()

    evidence = json.loads(args.candidate_report.read_bytes())
    candidate, selected, trial_name = read_preview_candidate(args.candidate_report, evidence, args.trial)
    run_id = evidence["source_run"]
    if Path(run_id).name != run_id or not run_id.startswith("ws5_probe_"):
        raise ValueError("Invalid source run name")
    folder = Path(probe.Bench.BENCH_DIR) / "runs" / run_id / "replay_cache"
    if cache.digest(folder / "manifest.json") != evidence["manifest_sha256"]:
        raise ValueError("Candidate capture manifest differs")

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
    if identity["run"] != run_id or identity["key"] != evidence["target"]:
        raise ValueError("Candidate source identity differs")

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
        result = export_preview(
            run_directory, traced, capture, report, scoring, state, candidate, selected, trial_name
        )
        out = run_directory / "preview_shadow.json"
        out.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        print(
            f"PREVIEW ONLY (NOT PRODUCTION): {trial_name} ({result['selected_step']}) "
            f"passed={result['passed_poses']}/{result['scored_poses']} "
            f"changed_sliders={len(result['changed_sliders'])}\n"
            f"  folder: {result['shadow_path']}\n"
            f"  report: {out}",
            file=sys.__stdout__,
            flush=True,
        )
        return report

    osp = identity["target"]["osp"]
    argv = [
        str(probe.__file__), "--native-correction-trace",
        "--expect-engine", identity["fingerprint"]["engine_hash"][:6],
        "--probe-osp", osp, "--probe-shape", state["capture"]["shape"], "--probe-shape-exact",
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
