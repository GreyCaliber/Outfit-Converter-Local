"""Replay P16a snapshots without conversion. All candidate outputs are screening only."""
import argparse
import copy
import json
from pathlib import Path
import sys
import time
from types import ModuleType

import ws5_replay_cache as cache

SLIDER_TRIALS = ("P18a", "P18b", "P18c", "P18d", "P18e", "P18f", "P18g", "P18h", "P18i", "P18j")
SLIDER_PIPELINE = "P18-pipeline"
P19_TRIALS = ("P19a", "P19b", "P19c", "P19d", "P19e", "P19f", "P19g", "P19h", "P19i", "P22b", "P22c",
              "stress-local-routing")
RIM_UNLOCK_TRIALS = ("P21a-zext", "P21a-norm")
FLOOR_GATE_TRIALS = ("P21b-locked", "P21b-zext", "P21c-zext", "P21d-zext")
FLOOR_FIT_TRIALS = ("P21e-zext", "P21f-zext")
STRETCH_CAP_TRIALS = ("P22a",)
SPIKE_RELAX_TRIALS = ("P24", "P25", "P26", "P27", "P28", "P29", "P30", "P31")
TRIALS = ("control", "spike-bounds", "joint-spike", "P14c", "P14d", "P15a", "P15b", "P15c",
          "P16b", "P16b2", "P16b3", "P16b4", "P16b5", "P16b6", "P16b7", "P17a", "P17b", "P17c", "P17d", "P17e", "P17f", "P17g",
          "P17h", "P17i", *SLIDER_TRIALS, SLIDER_PIPELINE, *P19_TRIALS, *RIM_UNLOCK_TRIALS, *FLOOR_GATE_TRIALS,
          *FLOOR_FIT_TRIALS, *STRETCH_CAP_TRIALS, *SPIKE_RELAX_TRIALS,
          "P32", "P33", "P34", "P35", "P36", "P37", "P38", "P39", "P40", "P41", "P42", "P43", "P44", "P45", "P46",
          "bustier-edge-screen", "bustier-spike-screen", "bustier-corner-screen")

PROBE_SOURCE = "tools/ws5_probe.py"
PRE_EXACT_SELECTOR = "e7f881e3b468656459e0abb832fd93eea90a926d1fb41c32ec596e742edf960c"
EXACT_SELECTOR_REVISIONS = {
    "5f0044e6be3091b6eb8a04a4a780a704a3863d29c4d3a771209d3441684c6fcd",  # CRLF
    "515ac43f70490d5773b143323d824c27f4e3e63ca1afb18f3b9a74e9712e6d93",  # LF
}


def check_capture_dependencies(saved, current, *, allow_stress_replay=False):
    """Accept the two line endings of the audited selector-only probe revision."""
    old = saved["code"].get(PROBE_SOURCE)
    new = current["code"].get(PROBE_SOURCE)
    selector_revision = old == PRE_EXACT_SELECTOR and new in EXACT_SELECTOR_REVISIONS
    if selector_revision:
        saved = dict(saved, code={**saved["code"], PROBE_SOURCE: new})
    changes = cache.check_dependencies(saved, current, allow_stress_replay=allow_stress_replay)
    return changes, new if selector_revision else None


def load_probe():
    # Block native file access in this standalone process. Numerical H9b code is shared.
    if "MorphEngine" not in sys.modules:
        pyn = ModuleType("pyn")
        pyn.pynifly = ModuleType("pynifly")
        sys.modules.update({"pyn": pyn, "pyn.pynifly": pyn.pynifly, "pynifly": pyn.pynifly})
    import ws5_probe
    return ws5_probe


def run_trial(name, state, probe):
    if name == "control":
        return dict(selected="h9b", native_scores=state["scores"])
    import ws5_prestress_clearance as repair
    c = state["capture"]
    # Isolate mutable engine and binding caches between trials.
    isolated = dict(c, pre_sg=copy.deepcopy(c["pre_sg"]),
                    engine=probe.MorphEngine.MorphConformEngine(c["ref"], **state["engine_options"]))
    args = (probe.Converter, isolated, state["cloth"], state["body"], state["completed_pre"],
            state["retained_authored"], probe.MorphEngine, probe.Metrics, state["scoring"],
            probe.judge_snapshot, probe.ws5_native_correction.JUDGE_MEASURES, probe.lock_masks)
    if name == "P15c":
        return repair.run_reference_batch(*args)
    options = {"P14c": "individual", "P14d": "projected", "P15a": "reference_patch", "P15b": "reference_search"}
    return repair.run(*args, **{options[name]: True})


def verify_zaps(probe, target, state, path, expected):
    """Compare all effective selections affecting the cached cloth or native body."""
    choices = probe.Bench.load_zap_choices(path)
    if cache.digest(path) != expected:
        raise ValueError("Build selection changed during validation")
    project = state["info"]["sliderset"]
    ss, = [s for s in probe.Converter.parse_xml_safe(target["osp"]).getroot().findall("SliderSet")
           if s.get("name") == project]
    selected = set(state["info"]["active_zaps"])
    affected = {item["target"] for item in [state["cloth"], *state["parts"]]}
    unrelated = []
    for slider in ss.findall("Slider"):
        if slider.get("zap", "false").lower() != "true":
            continue
        name = slider.attrib["name"]
        default = max(float(slider.get(k) or 0) for k in ("big", "small")) >= 50
        if choices.get((project, name), default) != (name in selected):
            data = slider.findall("Data")
            if not data or any(d.attrib["target"] in affected for d in data):
                raise ValueError(f"Stale cache: affected zap {name}")
            unrelated.append(name)
        selected.discard(name)
    if selected:
        raise ValueError("Unknown captured zap")
    return dict(unrelated_zaps=unrelated, current_sha256=expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="Native ws5_probe run folder name under .dv_bench/runs")
    parser.add_argument("--trials", choices=TRIALS, nargs="+", default=["control"])
    parser.add_argument("--repair-reports", type=Path, nargs=2, help="P25 and P30 screening.json files for P31")
    parser.add_argument("--p40-report", type=Path, help="P40 screening.json for P41")
    parser.add_argument("--p41-report", type=Path, help="P41 screening.json for P42")
    parser.add_argument("--p42-report", type=Path, help="P42 screening.json for P43")
    parser.add_argument("--p43-report", type=Path, help="P43 screening.json for P44")
    parser.add_argument("--p44-report", type=Path, help="P44 screening.json for P45")
    parser.add_argument("--p45-report", type=Path, help="P45 screening.json for P46")
    parser.add_argument("--target-report", type=Path, help="P16b6 screening.json (optional with P18-pipeline)")
    parser.add_argument("--witness-report", type=Path, help="Prior screening report for P17d–P17g, P17i or P18d–P18f")
    parser.add_argument("--strain-report", type=Path, help="P18d report for P18e or P18e report for P18f")
    parser.add_argument("--edge-report", type=Path, help="P18f screening.json used by P18g")
    parser.add_argument("--spike-report", type=Path, help="P18g screening.json used by P18h")
    parser.add_argument("--crush-report", type=Path, help="P18h screening.json used by P18i")
    parser.add_argument("--contact-report", type=Path, help="P18i screening.json used by P18j")
    parser.add_argument("--fit-pin-zero-only", action="store_true",
                        help="Pin Winter zero only and apply the full judge at Winter 0.1")
    parser.add_argument("--verify-zaps", action="store_true",
                        help="Allow changed BuildSelection.xml only after target and body zap validation")
    args = parser.parse_args()
    if "P31" in args.trials and not args.repair_reports:
        parser.error("P31 requires --repair-reports with the P25 and P30 screens")
    if "P41" in args.trials and not args.p40_report:
        parser.error("P41 requires --p40-report")
    if "P42" in args.trials and not args.p41_report:
        parser.error("P42 requires --p41-report")
    if "P43" in args.trials and not args.p42_report:
        parser.error("P43 requires --p42-report")
    if "P44" in args.trials and not args.p43_report:
        parser.error("P44 requires --p43-report")
    if "P45" in args.trials and not args.p44_report:
        parser.error("P45 requires --p44-report")
    if "P46" in args.trials and not args.p45_report:
        parser.error("P46 requires --p45-report")
    if set((*SLIDER_TRIALS, "P16b7", *FLOOR_FIT_TRIALS)).intersection(args.trials) and args.target_report is None:
        parser.error("P16b7, P18, and P21e/P21f trials require --target-report")
    if {"P17d", "P17e", "P17f", "P17g", "P17i", "P18d", "P18e", "P18f"}.intersection(args.trials) and args.witness_report is None:
        parser.error("P17d through P17g, P17i and P18d through P18f require --witness-report")
    if {"P18e", "P18f"}.intersection(args.trials) and args.strain_report is None:
        parser.error("P18e and P18f require --strain-report")
    if "P18g" in args.trials and args.edge_report is None:
        parser.error("P18g requires --edge-report")
    if "P18h" in args.trials and args.spike_report is None:
        parser.error("P18h requires --spike-report")
    if "P18i" in args.trials and args.crush_report is None:
        parser.error("P18i requires --crush-report")
    if "P18j" in args.trials and args.contact_report is None:
        parser.error("P18j requires --contact-report")
    if args.fit_pin_zero_only and "P18a" not in args.trials:
        parser.error("--fit-pin-zero-only requires P18a")
    if Path(args.run).name != args.run or not args.run.startswith("ws5_probe_"):
        parser.error("Expected a ws5_probe run folder name")
    start = time.perf_counter()
    probe = load_probe()
    folder = Path(probe.Bench.BENCH_DIR) / "runs" / args.run / "replay_cache"
    changed = {}
    zap_check = {}
    selector_revision = None

    def validate(identity):
        nonlocal selector_revision
        if identity["run"] != args.run:
            raise ValueError("Cache run identity mismatch")
        current = cache.dependencies(probe, identity["target"])
        if args.verify_zaps:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                if prior and current["assets"][path] != prior:
                    zap_check.update(path=path, expected=current["assets"][path])
                    current["assets"][path] = prior
        engine_changes, selector_revision = check_capture_dependencies(
            identity["inputs"], current, allow_stress_replay=True)
        for filename in engine_changes:
            changed[filename] = current["code"][filename]

    identity, loaded = cache.read_bundle(folder, validate)
    selection = verify_zaps(probe, identity["target"], loaded, **zap_check) if zap_check else None
    state = cache.restore(loaded, probe)
    parity = cache.verify(state, probe)
    run, directory = probe.Bench._create_unique_run_dir(prefix="ws5_cached_")
    output = Path(directory) / "screening.json"
    report = dict(run=run, source_run=args.run, target=identity["key"], screening_only=True,
                  selection_check=selection,
                  fingerprint=identity["fingerprint"], parity=parity, rechecked_engine_files=changed,
                  runner_source=cache.digest(__file__), manifest_sha256=cache.digest(folder / "manifest.json"),
                  load_and_verify_seconds=round(time.perf_counter() - start, 3), trials={},
                  trial_source=cache.digest(cache.ROOT / "tools/ws5_prestress_clearance.py"))
    if selector_revision is not None:
        report["compatible_probe_selector_revision"] = selector_revision
    print(f"Verified {identity['key']} on {parity['guards']} poses. Screening report {output}", flush=True)
    for name in dict.fromkeys(args.trials):
        trial_start = time.perf_counter()
        if name == "joint-spike":
            import ws5_joint_spike
            report["joint_spike_source"] = cache.digest(ws5_joint_spike.__file__)
            result = ws5_joint_spike.run(state, probe, Path(directory))
        elif name == "spike-bounds":
            import ws5_spike_bounds
            report["spike_bounds_source"] = cache.digest(ws5_spike_bounds.__file__)
            result = ws5_spike_bounds.run(state, probe)
        elif name == SLIDER_PIPELINE:
            import ws5_slider_pipeline
            report["slider_pipeline_source"] = cache.digest(ws5_slider_pipeline.__file__)
            report["slider_fit_source"] = cache.digest(ws5_slider_pipeline.fit.__file__)
            report["feasibility_source"] = cache.digest(ws5_slider_pipeline.feasibility.__file__)
            result = ws5_slider_pipeline.run(state, probe, Path(directory), report, args.target_report)
        elif name in SLIDER_TRIALS:
            import ws5_slider_fit
            report["slider_fit_source"] = cache.digest(ws5_slider_fit.__file__)
            result = ws5_slider_fit.run(state, probe, Path(directory), args.target_report,
                                        args.run, report["manifest_sha256"],
                                        pin=("BustierXL@0",) if name != "P18a" or args.fit_pin_zero_only
                                        else ws5_slider_fit.PRESERVE, clearance=name != "P18a", witness=name == "P18c",
                                        strain_report=args.witness_report if name in ("P18d", "P18e", "P18f") else None,
                                        local_report=args.strain_report if name in ("P18e", "P18f") else None,
                                        edge_only=name == "P18f",
                                        spike_report=args.edge_report if name == "P18g" else None,
                                        crush_report=args.spike_report if name == "P18h" else None,
                                        contact_report=args.crush_report if name == "P18i" else None,
                                        smear_report=args.contact_report if name == "P18j" else None)
        elif name == "P17a":
            import ws5_authored_interaction
            report["authored_interaction_source"] = cache.digest(ws5_authored_interaction.__file__)
            result = ws5_authored_interaction.run(state, probe)
        elif name == "P17h":
            import ws5_pose_isolation
            report["pose_isolation_source"] = cache.digest(ws5_pose_isolation.__file__)
            result = ws5_pose_isolation.run(state)
        elif name in ("P17b", "P17c", "P17d", "P17e", "P17f", "P17g", "P17i"):
            import ws5_joint_prestress
            report["joint_prestress_source"] = cache.digest(ws5_joint_prestress.__file__)
            result = ws5_joint_prestress.run(state, probe, edge_patch=name != "P17b",
                                             witness_report=args.witness_report if name in ("P17d", "P17e", "P17f", "P17g", "P17i") else None,
                                             line_search=name == "P17e", competing=name in ("P17f", "P17g", "P17i"),
                                             residual=name == "P17g", supported=name == "P17i",
                                             source_run=args.run, manifest=report["manifest_sha256"])
        elif name == "P16b7":
            import ws5_locked_contact
            report["locked_contact_source"] = cache.digest(ws5_locked_contact.__file__)
            result = ws5_locked_contact.run(state, probe, args.target_report,
                                             args.run, report["manifest_sha256"])
        elif name.startswith("P16b"):
            import ws5_feasibility
            report["feasibility_source"] = cache.digest(ws5_feasibility.__file__)
            result = ws5_feasibility.run(state, probe, Path(directory), coupled=name != "P16b",
                                         refine=name in ("P16b3", "P16b4", "P16b5", "P16b6"),
                                         transfer_check=name in ("P16b4", "P16b5", "P16b6"),
                                         assemble=name in ("P16b5", "P16b6"), finish_winter=name == "P16b6")
        elif name in P19_TRIALS:
            import ws5_stress_redistribution
            report["stress_redistribution_source"] = cache.digest(ws5_stress_redistribution.__file__)
            result = ws5_stress_redistribution.run(state, probe, name)
            summary_block = ws5_stress_redistribution.format_compact_table(name, result)
            log_path = Path(directory) / f"{name}_summary.txt"
            log_path.write_text(summary_block + "\n", encoding="utf-8")
            print(summary_block, flush=True)
        elif name in RIM_UNLOCK_TRIALS:
            import ws5_rim_unlock
            report["rim_unlock_source"] = cache.digest(ws5_rim_unlock.__file__)
            report["feasibility_source"] = cache.digest(ws5_rim_unlock.feasibility.__file__)
            result = ws5_rim_unlock.run(state, probe, name, Path(directory))
            summary_block = ws5_rim_unlock.format_compact_table(name, result)
            log_path = Path(directory) / f"{name}_summary.txt"
            log_path.write_text(summary_block + "\n", encoding="utf-8")
            print(summary_block, flush=True)
        elif name in FLOOR_GATE_TRIALS:
            import ws5_floor_gate
            report["floor_gate_source"] = cache.digest(ws5_floor_gate.__file__)
            report["feasibility_source"] = cache.digest(ws5_floor_gate.feasibility.__file__)
            result = ws5_floor_gate.run(
                state, probe, name, Path(directory),
                target_report=args.target_report, source_run=args.run, manifest=report["manifest_sha256"],
            )
            summary_block = ws5_floor_gate.format_compact_table(name, result)
            log_path = Path(directory) / f"{name}_summary.txt"
            log_path.write_text(summary_block + "\n", encoding="utf-8")
            print(summary_block, flush=True)
        elif name in FLOOR_FIT_TRIALS:
            import ws5_floor_fit
            report["floor_fit_source"] = cache.digest(ws5_floor_fit.__file__)
            report["slider_fit_source"] = cache.digest(ws5_floor_fit.fit.__file__)
            result = ws5_floor_fit.run(
                state, probe, Path(directory), args.target_report,
                args.run, report["manifest_sha256"], trial_name=name,
            )
            summary_block = ws5_floor_fit.format_compact_table(name, result)
            log_path = Path(directory) / f"{name}_summary.txt"
            log_path.write_text(summary_block + "\n", encoding="utf-8")
            print(summary_block, flush=True)
        elif name in STRETCH_CAP_TRIALS:
            import ws5_stretch_cap
            report["stretch_cap_source"] = cache.digest(ws5_stretch_cap.__file__)
            result = ws5_stretch_cap.run(state, probe, name)
            summary_block = ws5_stretch_cap.format_compact_table(name, result)
            log_path = Path(directory) / f"{name}_summary.txt"
            log_path.write_text(summary_block + "\n", encoding="utf-8")
            print(summary_block, flush=True)
        elif name in ("P33", "P34", "P35", "P36", "P37", "P38", "P39", "P40"):
            import ws5_edge_replay
            report["edge_replay_source"] = cache.digest(ws5_edge_replay.__file__)
            report["edge_relief_source"] = cache.digest(ws5_edge_replay.relief.__file__)
            report["spike_relax_source"] = cache.digest(ws5_edge_replay.relax.__file__)
            result = ws5_edge_replay.run(state, probe, Path(directory), trial_name=name)
            if result["attempts"]:
                passed = all(a["strict_shadow_pass"] for a in result["attempts"].values())
                label = name.lower()
                focus = result["attempts"][label]["poses"][result["focus"]]
                print(f"  {name} {result['focus']} peak {result['peak']:.4f}->"
                      f"{focus[label]['worst_edge_stretch']:.4f} | original edge {result['edge']} "
                      f"now {result['serialized_growth']:.4f} | relative pass {passed}", flush=True)
        elif name in ("P44", "P46"):
            import ws5_smear_refit
            report["smear_refit_source"] = cache.digest(ws5_smear_refit.__file__)
            trim = name == "P46"
            path = args.p45_report if trim else args.p43_report
            result = ws5_smear_refit.adjust_serialized(state, probe, Path(directory), report, path, trim=trim)
            if result["attempts"]:
                passed = all(a["strict_shadow_pass"] for a in result["attempts"].values())
                print(f"  {name} relative pass across 87 poses {passed}", flush=True)
        elif name in ("P43", "P45"):
            import ws5_smear_refit
            report["smear_refit_source"] = cache.digest(ws5_smear_refit.__file__)
            path = args.p44_report if name == "P45" else args.p42_report
            result = ws5_smear_refit.run(state, probe, Path(directory), report, path, trial_name=name)
            if result["attempts"]:
                passed = all(a["strict_shadow_pass"] for a in result["attempts"].values())
                print(f"  {name} new smear by iteration {[row['new_smear'] for row in result['iterations']]} "
                      f"| relative pass {passed}", flush=True)
        elif name == "P42":
            import ws5_edge_replay
            report["edge_replay_source"] = cache.digest(ws5_edge_replay.__file__)
            result = ws5_edge_replay.refit_slider_regressions(state, probe, Path(directory), report, args.p41_report)
            if result["attempts"]:
                passed = all(a["strict_shadow_pass"] for a in result["attempts"].values())
                print(f"  P42 held {len(result['excluded_fields'])} fields | relative pass {passed}", flush=True)
        elif name == "P41":
            import ws5_edge_replay
            report["edge_replay_source"] = cache.digest(ws5_edge_replay.__file__)
            result = ws5_edge_replay.backtrack_pinned(state, probe, Path(directory), report, args.p40_report)
            print(f"  P41 eligible strengths {result.get('eligible_strengths', [])} | "
                  f"relative pass {result.get('relative_pass', False)}", flush=True)
        elif name == "P32":
            import ws5_edge_relief
            report["edge_relief_source"] = cache.digest(ws5_edge_relief.__file__)
            report["spike_relax_source"] = cache.digest(ws5_edge_relief.relax.__file__)
            result = ws5_edge_relief.run(state, probe, Path(directory))
            if result["attempts"]:
                after = result["backtrack"][-1]["peak"]
                passed = all(a["strict_shadow_pass"] for a in result["attempts"].values())
                print(f"  P32 {result['focus']} {result['edge']} {result['peak']:.4f}->{after:.4f} "
                      f"| relative pass {passed}", flush=True)
        elif name in SPIKE_RELAX_TRIALS:
            import ws5_spike_relax
            report["spike_relax_source"] = cache.digest(ws5_spike_relax.__file__)
            if name == "P31":
                result = ws5_spike_relax.combine(state, probe, Path(directory), report, args.repair_reports)
            else:
                result = ws5_spike_relax.run(state, probe, Path(directory), trial_name=name)
            for label, attempt in result["attempts"].items():
                if "h9b_totals" in attempt:
                    old = attempt["h9b_totals"]["spike_verts"]
                    new = attempt["candidate_totals"]["spike_verts"]
                    regressed = {p for poses in attempt["judge_regressions"].values() for p in poses}
                    print(f"  {label}: spikes {old}->{new} | regressed poses {len(regressed)} "
                          f"| shadow pass {attempt['strict_shadow_pass']}", flush=True)
        elif name in ("bustier-edge-screen", "bustier-spike-screen", "bustier-corner-screen"):
            import ws5_bustier_edge_screen
            native = json.loads((folder.parent / "probe.json").read_text(encoding="utf-8-sig"))
            report["bustier_edge_source"] = cache.digest(ws5_bustier_edge_screen.__file__)
            result = ws5_bustier_edge_screen.run(state, probe, native["shapes"][identity["key"]]["poses"],
                                                direct=name != "bustier-edge-screen",
                                                corner=name == "bustier-corner-screen")
        else:
            result = run_trial(name, state, probe)
        result["seconds"] = round(time.perf_counter() - trial_start, 3)
        report["trials"][name] = result
        report["seconds"] = round(time.perf_counter() - start, 3)
        report["peak_working_set_bytes"] = probe.peak_working_set_bytes()
        temp = output.with_suffix(".tmp")
        temp.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        temp.replace(output)
        print(name, result.get("reason", "verified"), result["seconds"], "s", flush=True)


if __name__ == "__main__":
    main()
