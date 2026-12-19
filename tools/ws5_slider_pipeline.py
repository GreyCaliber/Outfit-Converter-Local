"""Run the P18 shared-fit recipe from verified cached inputs."""
from contextlib import redirect_stdout
import json
import time

import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit

TRIAL = "P18-pipeline"
MAX_EDGE_STRETCH = 4.0  # Same measure and cutoff as the WS3 feasibility ceiling.
STAGES = (
    ("P18c", "witness", {}),
    ("P18d", "strain", {"strain_report": "P18c"}),
    ("P18e", "strain", {"strain_report": "P18c", "local_report": "P18d"}),
    ("P18f", "edge", {"strain_report": "P18c", "local_report": "P18e"}),
    ("P18g", "spike", {"spike_report": "P18f"}),
    ("P18h", "crush", {"crush_report": "P18g"}),
    ("P18i", "contact", {"contact_report": "P18h"}),
    ("P18j", "smear", {"smear_report": "P18i"}),
)


def stretch_failures(scores):
    return {key: score["worst_edge_stretch"] for key, score in scores.items()
            if score["worst_edge_stretch"] > MAX_EDGE_STRETCH}


def run(state, probe, directory, evidence, target_report=None):
    """Persist each stage's inputs and diagnostics under a single cached run."""
    reports = {}
    stages = {}
    result = dict(selected="h9b", stages=stages, max_edge_stretch=MAX_EDGE_STRETCH)
    baseline = {key: row["h9b_disk"] for key, row in state["scores"].items()}
    if (not any(feasibility.failures(score, score, 0.) for score in baseline.values())
            and not stretch_failures(baseline)):
        return dict(result, reason="clean_h9b")
    if not fit.eligible_fields(state, state["capture"]["guards"]):
        return dict(result, reason="no_eligible_fields")

    def run_stage(name, execute):
        folder = directory / TRIAL / name
        folder.mkdir(parents=True)
        start = time.perf_counter()
        with (folder / "screening.log").open("w", encoding="utf-8") as log, redirect_stdout(log):
            try:
                stage = execute(folder)
            except fit.NoSliderDirection as exc:
                stage = dict(selected="h9b", reason="no_independent_slider_direction", detail=str(exc))
        stage["seconds"] = round(time.perf_counter() - start, 3)
        path = folder / "screening.json"
        path.write_text(json.dumps(dict(evidence, trials={name: stage}), indent=2, allow_nan=False), encoding="utf-8")
        reports[name] = path
        stages[name] = dict(report=path.relative_to(directory).as_posix(), reason=stage["reason"],
                            seconds=stage["seconds"], passed_poses=stage.get("passed_poses"))
        return stage

    if target_report is None:
        target = run_stage("P16b6", lambda folder: feasibility.run(
            state, probe, folder, coupled=True, refine=True, transfer_check=True, assemble=True, finish_winter=True,
            keep_baseline_within_stretch=MAX_EDGE_STRETCH))
        if target["reason"] != "targets_found":
            return dict(result, reason=target["reason"], stopped_stage="P16b6")
        target_report = reports["P16b6"]

    for name, prefix, dependencies in STAGES:
        options = {key: reports[prior] for key, prior in dependencies.items()}
        stage = run_stage(name, lambda folder: fit.run(
            state, probe, folder, target_report, evidence["source_run"], evidence["manifest_sha256"],
            pin=("BustierXL@0",), clearance=True, witness=name == "P18c", edge_only=name == "P18f", **options))
        if stage["reason"] == "no_independent_slider_direction":
            return dict(result, reason=stage["reason"], stopped_stage=name)

        attempt = stage["selected_attempt"]
        if stage["reason"] == "shared_fit_pass":
            over_limit = stretch_failures({key: row["score"] for key, row in stage["poses"].items()})
            if not over_limit or name == STAGES[-1][0]:
                relative = dict(result, relative_passed_poses=stage["passed_poses"], stretch_failures=over_limit,
                                candidate_stage=name)
                if over_limit:
                    return dict(relative, reason="absolute_stretch_failed")
                if attempt == "control":
                    artifact = reports["P18c"].with_name("clearance_candidate.osd")
                else:
                    artifact = reports[name].with_name(f"{prefix}_{attempt}.osd")
                return dict(relative, reason="shared_fit_pass", candidate=stage,
                            artifact=artifact.relative_to(directory).as_posix(), artifact_sha256=cache.digest(artifact))
        if attempt == "control" and name in ("P18f", "P18g", "P18h", "P18i"):
            return dict(result, reason="no_qualifying_stage_candidate", stopped_stage=name)
    return dict(result, reason="shared_fit_failed", relative_passed_poses=stage["passed_poses"])
