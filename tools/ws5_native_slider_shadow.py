"""Owner-run native shadow validation for a passing shared-slider fit."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from unittest.mock import patch
import xml.etree.ElementTree as ET

import numpy as np

from ws5_cached import check_capture_dependencies
import ws5_feasibility as feasibility
import ws5_native
import ws5_native_audit as audit
import ws5_probe as probe
import ws5_replay_cache as cache
import ws5_slider_fit as fit
import ws5_slider_pipeline as pipeline


def require_equal(expected, actual, label):
    if isinstance(expected, dict) and isinstance(actual, dict):
        if expected.keys() == actual.keys():
            for key in expected:
                require_equal(expected[key], actual[key], f"{label}.{key}")
            return
    elif isinstance(expected, (list, tuple)) and isinstance(actual, type(expected)):
        if len(expected) == len(actual):
            for i, (left, right) in enumerate(zip(expected, actual)):
                require_equal(left, right, f"{label}[{i}]")
            return
    elif isinstance(expected, np.ndarray) and isinstance(actual, np.ndarray):
        if expected.dtype == actual.dtype and np.array_equal(expected, actual):
            return
    elif not isinstance(expected, (dict, list, tuple, np.ndarray)) and expected == actual:
        return
    raise ValueError(f"{label} differs")


def patch_blocks(body_slide, mapping, replacements, count, morph):
    root = body_slide / "ShapeData"
    owners = Counter()
    for osp in (body_slide / "SliderSets").rglob("*.osp"):
        for sset in ET.parse(osp).getroot().findall("SliderSet"):
            for data in sset.findall("Slider/Data"):
                ref = ws5_native.block_ref(root, sset, data)
                if ref is not None:
                    owners[ref[0], ref[1].casefold()] += 1
    files = {}
    changed = []
    for name, replacement in replacements.items():
        entry = mapping[name]
        path, block = entry["osd_path"], entry["block_name"]
        if entry["zap"] or owners[path, block.casefold()] != 1:
            raise ValueError(f"Expected a unique non-zap BodySlide block for {name}")
        indices, values = replacement
        if (not len(indices) or int(indices.max()) >= count or len(np.unique(indices)) != len(indices)
                or not np.isfinite(values).all()):
            raise ValueError(f"Invalid slider codec block for {name}")
        if path not in files:
            if not path.is_file():
                raise ValueError(f"Missing converted OSD {path}")
            files[path] = morph.read_osd(str(path))
        _, blocks = files[path]
        if block not in blocks:
            raise ValueError(f"Missing existing block {block}")
        if any(not np.array_equal(a, b) for a, b in zip(blocks[block], replacement)):
            blocks[block] = replacement
            changed.append(name)
    if not changed:
        raise ValueError("Native patch changed no blocks")
    for path, (version, blocks) in files.items():
        morph.write_osd(str(path), blocks, version=version)
        require_equal((version, blocks), morph.read_osd(str(path)), f"OSD {path.name}")
    return sorted(changed)


def read_candidate(report_path, evidence):
    trials = evidence["trials"]
    if pipeline.TRIAL in trials:
        result = trials[pipeline.TRIAL]
        if result["reason"] != "shared_fit_pass" or result["max_edge_stretch"] != pipeline.MAX_EDGE_STRETCH:
            raise ValueError("Expected a passing P18 pipeline candidate")
        candidate = result["candidate"]
        if pipeline.stretch_failures({key: row["score"] for key, row in candidate["poses"].items()}):
            raise ValueError("Cached pipeline candidate exceeds the absolute stretch limit")
        root = (report_path.parent / pipeline.TRIAL).resolve()
        artifact = (report_path.parent / result["artifact"]).resolve()
        if not artifact.is_relative_to(root) or artifact.suffix.lower() != ".osd":
            raise ValueError("Pipeline artifact must be an OSD inside the pipeline run")
        if cache.digest(artifact) != result["artifact_sha256"]:
            raise ValueError("Pipeline artifact digest differs")
        return candidate, artifact, pipeline.TRIAL, True

    candidate = trials["P18j"]
    if candidate["reason"] != "shared_fit_pass" or candidate["selected_attempt"] not in ("0.10", "0.25", "0.50"):
        raise ValueError("Expected a passing P18j candidate")
    return candidate, report_path.parent / f"smear_{candidate['selected_attempt']}.osd", "P18j", False


def validate_native(directory, traced, capture, report, scoring, state, candidate, selected, trial, absolute_stretch):
    morph, metrics = probe.MorphEngine, probe.Metrics
    old_cloth, old_parts, old_info = audit.load_outfit(
        traced, capture, probe.Bench, probe.Converter, morph)
    require_equal(state["cloth"], old_cloth, "Native H9b cloth")
    require_equal(state["parts"], old_parts, "Native H9b body")
    require_equal(state["info"], old_info, "Native H9b selections")
    require_equal(state["scoring"], scoring, "Native scoring")
    require_equal(state["capture"]["guards"], capture["guards"], "Native guards")
    require_equal(state["capture"]["editable"], capture["editable"], "Native editable sliders")
    require_equal(state["scores"], {k: value["native_judge"] for k, value in report["poses"].items()},
                  "Fresh H9b judge scores")
    names = fit.eligible_fields(state, capture["guards"])
    if names != candidate["fields"]:
        raise ValueError("Candidate eligible slider set differs")
    fields = old_cloth["fields"]
    _, replacements = morph.read_osd(str(selected))
    if set(replacements) != set(names):
        raise ValueError("Candidate OSD keys differ from the editable slider list")
    expected = fit.decode_fields(fields, names, state["block_map"], old_cloth["xf"], morph, selected)
    sg, _, _, rest, oracle, _, _, _, locked, freeze, groups, _ = feasibility.pose_context(state, probe)
    for name in names:
        delta = expected[name].astype(float) - fields[name]
        if (np.abs(delta[locked]).max(initial=0.) > fit.ROUNDTRIP_TOL
                or np.abs(delta[freeze, 0]).max(initial=0.) > fit.ROUNDTRIP_TOL
                or any(np.abs(delta[g] - delta[g[0]]).max() > fit.ROUNDTRIP_TOL for g in groups)):
            raise ValueError(f"Candidate changes protected rows or group offsets in {name}")

    shape = re.sub(r"[^\w.-]+", "_", capture["shape"]).strip("._") or "Shape"
    destination = directory / f"{shape}_{trial}_NATIVE_SHADOW"
    with tempfile.TemporaryDirectory(dir=directory) as temp:
        stage = Path(temp) / "candidate"
        shutil.copytree(Path(traced) / "CalienteTools", stage / "CalienteTools")
        body_slide, sset, mapping = probe.ws5_native_correction._find_target_sliderset(
            stage, capture["target"], capture["shape"])
        require_equal(old_info["sliderset"], sset.get("name"), "Candidate SliderSet")
        require_equal(state["block_map"], {
            name: {k: v for k, v in entry.items() if k != "osd_path"} for name, entry in mapping.items()
        }, "Native OSP mapping")
        changed = patch_blocks(body_slide, mapping, replacements, len(sg.verts), morph)
        cloth, parts, info = audit.load_outfit(stage, capture, probe.Bench, probe.Converter, morph)
        require_equal(dict(old_cloth, fields=expected), cloth, "Reloaded candidate cloth")
        require_equal(old_parts, parts, "Reloaded candidate body")
        require_equal(old_info, info, "Reloaded candidate selections")
        body = probe.ws5_native_context.native_ref(parts)
        rows = {}
        for guard in capture["guards"]:
            key, weights = guard["pose_key"], guard["weights"]
            stack = morph.stack_weighted_deltas
            posed = sg.verts + stack(cloth["fields"], weights, sg.verts)
            base = sg.verts + stack(fields, weights, sg.verts)
            surface = metrics.prepare_body_surface(
                body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts), body.base_tri_arr)
            score = probe.judge_snapshot(sg, posed, surface, rest, oracle, scoring, key)
            saved = candidate["poses"][key]
            require_equal(saved["score"], score, f"Native candidate judge {key}")
            move = np.linalg.norm(posed - base, axis=1)
            rms, peak = float(np.sqrt(np.mean(move ** 2))), float(move.max())
            failures = feasibility.failures(score, state["scores"][key]["h9b_disk"], rms)
            if absolute_stretch and score["worst_edge_stretch"] > pipeline.MAX_EDGE_STRETCH:
                failures.append("absolute_stretch")
            if peak > feasibility.MAX_MOVE + fit.ROUNDTRIP_TOL:
                failures.append("peak_move")
            if key in candidate["pinned_poses"] and peak > fit.ROUNDTRIP_TOL:
                failures.append("pinned_pose")
            rows[key] = dict(score=score, failures=failures, rms=rms, peak=peak)
        passed = len(rows) == 27 and all(not row["failures"] for row in rows.values())
        result = dict(passed=passed, changed_sliders=changed, poses=rows, artifact_sha256=cache.digest(selected),
                      shadow_folder=destination.name if passed else None)
        if passed:
            stage.rename(destination)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate_report", type=Path)
    parser.add_argument("--preflight", action="store_true", help="Verify inputs without starting native conversion")
    args = parser.parse_args()
    evidence = json.loads(args.candidate_report.read_bytes())
    candidate, selected, trial, absolute_stretch = read_candidate(args.candidate_report, evidence)
    run_id = evidence["source_run"]
    if Path(run_id).name != run_id or not run_id.startswith("ws5_probe_"):
        raise ValueError("Invalid source run name")
    folder = Path(probe.Bench.BENCH_DIR) / "runs" / run_id / "replay_cache"
    if cache.digest(folder / "manifest.json") != evidence["manifest_sha256"]:
        raise ValueError("Candidate capture manifest differs")
    def verify_inputs(identity):
        check_capture_dependencies(identity["inputs"], cache.dependencies(probe, identity["target"]))
    identity, raw = cache.read_bundle(folder, verify_inputs)
    state = cache.restore(raw, probe)
    if identity["run"] != run_id or identity["key"] != evidence["target"]:
        raise ValueError("Candidate source identity differs")
    guards = state["capture"]["guards"]
    if (len(guards) != 27 or set(candidate["poses"]) != {g["pose_key"] for g in guards}
            or any(row["failures"] for row in candidate["poses"].values())):
        raise ValueError("Expected 27 passing candidate guards from the source capture")
    names = fit.eligible_fields(state, guards)
    if names != candidate["fields"]:
        raise ValueError("Candidate eligible slider set differs")
    cloth = state["cloth"]
    fit.decode_fields(cloth["fields"], names, state["block_map"], cloth["xf"], probe.MorphEngine, selected)
    if args.preflight:
        print(f"Native shadow inputs verified for {identity['key']} and {len(names)} eligible sliders")
        return 0
    original_run = probe.ws5_native_correction.run
    create_run_dir = probe.Bench._create_unique_run_dir
    run_directory = None

    def allocate(*args, **kwargs):
        nonlocal run_directory
        name, directory = create_run_dir(*args, **kwargs)
        run_directory = Path(directory)
        return name, directory

    def with_shadow(untraced, traced, capture, bench, converter, morph, metrics, judge, scoring, **options):
        report = original_run(untraced, traced, capture, bench, converter, morph, metrics, judge, scoring, **options)
        verify_inputs(identity)
        result = validate_native(run_directory, traced, capture, report, scoring, state, candidate, selected,
                                 trial, absolute_stretch)
        path = run_directory / "native_slider_shadow.json"
        path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
        print(f"P18 native shadow {'passed' if result['passed'] else 'failed'} | {path}", file=sys.__stdout__, flush=True)
        if not result["passed"]:
            raise ValueError("Candidate failed native shadow gates")
        return report

    osp = identity["target"]["osp"]
    argv = [str(probe.__file__), "--native-correction-trace", "--expect-engine", identity["fingerprint"]["engine_hash"][:6],
            "--probe-osp", osp, "--probe-shape", state["capture"]["shape"], "--probe-shape-exact"]
    if identity["target"]["slidersets"]:
        if len(identity["target"]["slidersets"]) != 1:
            raise ValueError("Expected one source SliderSet filter")
        argv += ["--probe-sliderset", identity["target"]["slidersets"][0]]
    with (patch.object(probe.ws5_native_correction, "run", with_shadow),
          patch.object(probe.Bench, "_create_unique_run_dir", allocate),
          patch.object(sys, "argv", argv)):
        return probe.main()


if __name__ == "__main__":
    sys.exit(main())
