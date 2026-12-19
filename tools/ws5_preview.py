"""Pure geometry preview and compact reports for WS5; no asset writes."""
import json
from pathlib import Path

import numpy as np

MEASURES = ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris",
            "crush", "smear", "mid_cross")


def write_obj(path, body, body_tris, cloth, cloth_tris):
    """Separate body/cloth objects in original coordinates, with distinct colors."""
    with Path(path).open("w", encoding="ascii") as f:
        f.write("# WS5 diagnostic mesh; not a game asset\nmtllib preview.mtl\n")
        offset = 1
        for name, verts, tris in (("body",body,body_tris),("cloth",cloth,cloth_tris)):
            verts, tris = np.asarray(verts),np.asarray(tris)
            if (verts.ndim != 2 or verts.shape[1] != 3 or tris.ndim != 2 or
                    tris.shape[1] != 3 or not np.isfinite(verts).all() or
                    tris.min(initial=0)<0 or tris.max(initial=-1)>=len(verts)):
                raise ValueError("Invalid visual preview geometry")
            f.write(f"o {name}\nusemtl {name}\n")
            np.savetxt(f,verts,fmt="v %.9g %.9g %.9g")
            np.savetxt(f,tris.astype(np.int64)+offset,fmt="f %d %d %d")
            offset += len(verts)


def edge_selection_summary(measurements, judge_totals, baseline_totals, *, regional=False):
    """Measure real edge lengths; a safe patch need not contain the global worst edge."""
    reduction = sum(v["target_growth_reduction"] for v in measurements.values())
    safe = all(v["max_after"] <= v["max_before"]+1e-6 and
               v["max_target_after"] <= v["max_target_before"]+1e-6
               for v in measurements.values())
    worst_gain = any(v["max_target_after"] < v["max_target_before"]-1e-4
                     for v in measurements.values())
    # A distributed correction must demonstrate an independent improvement,
    # not merely shorten edges that were already safe. Acceptance still also
    # requires the caller's unchanged full-sweep, raw and slider gates.
    judge_gain = any(judge_totals[k] < baseline_totals[k]-1e-6
                     for k in ("pen_confirmed","pen_tris","body_poke","spike_verts",
                               "fold_tris","crush","smear","stretch_edges"))
    endpoints = {k:v for k,v in measurements.items() if k.endswith("@1")}
    return dict(target_growth_reduction=reduction,no_max_growth_regression=safe,
                improved=bool(reduction>1e-4 and (worst_gain or (regional and judge_gain))),
                worst_target_improved=worst_gain,independent_judge_improved=judge_gain,
                regional_selection=regional,
                endpoint_max_target_reduction=sum(v["max_target_before"]-v["max_target_after"]
                                                  for v in endpoints.values()),endpoints=endpoints)


def preview_rank(key, info):
    """Prefer accepted trials, then endpoint/sweep clearance (not adoption)."""
    if "edge_repair" in info:
        edge = info["edge_repair"]
        if edge.get("regional_selection"):
            return (not info["accepted"],not info["no_judge_regression"],
                    bool(info["individual_slider_geometry_regressions"]),
                    any(info["raw_totals"][k] for k in ("new_confirmed","new_tucked_deficits","tucked_worsened")),
                    not edge["no_max_growth_regression"],-edge["endpoint_max_target_reduction"],
                    -edge["target_growth_reduction"],key)
        return (not info["accepted"],not edge["no_max_growth_regression"],
                -edge["target_growth_reduction"],key)
    keys = ("pen_confirmed","pen_tris","body_poke")
    return (not info["accepted"], *(info["endpoint_totals"][k] for k in keys),
            *(info["judge_totals"][k] for k in keys),key)


def export_preview(directory, sg, schedule, baseline, weights, report, fields, poses):
    directory = Path(directory)
    directory.mkdir(exist_ok=False)
    (directory/"preview.mtl").write_text(
        "newmtl body\nKd 0.72 0.43 0.28\nKa 0.2 0.2 0.2\n\n"
        "newmtl cloth\nKd 0.12 0.36 0.58\nKa 0.2 0.2 0.2\n",encoding="ascii")
    key = min(fields,key=lambda k:preview_rank(k,report["scales"][k])) if fields else None
    manifest = {"purpose":"visual inspection only; no BodySlide or game output",
                "candidate":key,"accepted":bool(key and report["scales"][key]["accepted"]),
                "poses":[]}
    for pose,base,w,entry in zip(schedule,baseline,weights,poses):
        if float(pose["t"]) not in (.7,1.):
            continue
        name = "".join(c if c.isalnum() or c in "-_." else "_" for c in pose["pose_key"])
        body = base["surface"]
        baseline_name = name+"__H9b.obj"
        write_obj(directory/baseline_name,body.verts,body.tris,base["posed"],sg.tris)
        item = dict(pose=pose["pose_key"],baseline=baseline_name,
                    baseline_metrics={k:entry["shape_judge"]["h9b"][k] for k in MEASURES})
        if key:
            status = "accepted_shadow" if manifest["accepted"] else "REJECTED"
            candidate_name = name+"__"+key+"__"+status+".obj"
            move = np.einsum("s,svc->vc",w,fields[key])
            write_obj(directory/candidate_name,body.verts,body.tris,base["posed"]+move,sg.tris)
            item.update(candidate=candidate_name,
                        candidate_metrics={k:entry[key]["shape_judge"][k] for k in MEASURES})
        manifest["poses"].append(item)
    (directory/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    return manifest


def select_fields(mapping,*keys):
    return {key:mapping[key] for key in keys if key in mapping}


def compact_patch(report):
    """Keep the patch decision and endpoint evidence in the default report."""
    item=select_fields(report,"reason","selected","accepted","replay_parity","guard_count",
                       "target","strain_guard","existing_strain_guard","surface_direction",
                       "native_judge","visual_comparison")
    if "attribution" in report:
        item["attribution"]=select_fields(report["attribution"],"editable_parity_failures",
                                          "fixed_fields_completed")
    if "projection" in report:
        item["projection"]=select_fields(report["projection"],"serialized_valid","anchor_drift",
                                         "retained_vertices","errors")
    if "final_guard" in report:
        guard=report["final_guard"]
        item["final_guard"]=select_fields(guard,"distinct","groups")
        if "existing_strain" in guard:
            item["final_guard"]["existing_strain"]={
                k:v for k,v in guard["existing_strain"].items() if k!="poses"
            }
    if "geometry_audit" in report:
        audit=report["geometry_audit"]
        item["geometry_audit"]=select_fields(audit,"status","distinct_previously_bad_worst_edges",
                                            "distinct_added_fold_faces","raster_face_count",
                                            "raster_support_vertices","raster_one_ring_vertices")
        if "poses" in audit:
            poses=audit["poses"].values()
            item["geometry_audit"]["edge_pose_totals"]={
                key:sum(pose[key] for pose in poses)
                for key in ("worst_driver_count","worst_drivers_touching_new_fold_vertex",
                            "worst_drivers_touching_raster_support","added_folds","removed_folds")
            }
    if "iterations" in report:
        item["iterations"]=[]
        for entry in report["iterations"]:
            kept={}
            for phase in ("before","before_strain_guard","before_guard","after_guard"):
                if phase in entry:
                    kept[phase]=select_fields(entry[phase],"area","original_area_recovered","surface_direction")
            for phase in ("strain_guard","post_freeze_strain_guard"):
                if phase in entry:
                    guard=entry[phase]
                    kept[phase]=select_fields(guard,"status","before","after","retained_fraction")
                    if "existing_strain" in guard:
                        kept[phase]["existing_strain"]=select_fields(guard["existing_strain"],"before","after")
            item["iterations"].append(kept)
    return item


def compact_correction_trace(report):
    """Keep compact summary, byte parity, counts, and top poses for P11b_native_correction_trace."""
    item = select_fields(
        report,
        "reason",
        "selected",
        "accepted",
        "replay_parity",
        "byte_parity",
        "guard_count",
        "target",
        "shape",
        "sliderset",
        "counts",
        "reconstruction",
        "stage_totals",
        "serialization_drift_totals",
        "overlapping_reference_totals",
        "native_judge",
        "pre_stress_distortion_totals",
        "conform_input_spike_totals",
        "timing",
        "limitation",
    )
    if "native" in report:
        item["native"] = select_fields(
            report["native"],
            "sliderset",
            "source_nif",
            "active_zaps",
            "nonzero_unspecified_defaults",
            "cloth_zapped_vertices",
            "body_shapes",
        )
    if "attribution" in report:
        item["attribution"] = select_fields(
            report["attribution"],
            "editable_parity_failures",
            "fixed_fields_completed",
            "retained_authored_writes",
        )
    if report.get("stress_calls"):
        item["stress_calls"] = select_fields(report["stress_calls"], "replay_parity", "stage_count", "seconds")
    for key in ("half_first_bustier", "fold_guarded_first_bustier", "authored_spike_relaxation",
                "pre_stress_authored_repair", "pre_stress_clearance_repair", "pre_stress_local_repair",
                "pre_stress_projected_repair", "pre_stress_reference_patch", "pre_stress_reference_search",
                "pre_stress_reference_batch"):
        if report.get(key):
            item[key] = select_fields(
                report[key], "selected", "reason", "seconds", "fraction", "first_residual",
                "strict_shadow_pass", "h9b_totals", "candidate_totals", "regressions",
                "raw_vertex_audit", "changed_sliders", "tier3_changes_suppressed", "retained_authored_writes",
                "slider", "source_pose", "source_spikes", "unlocked_vertices", "changed_vertices",
                "tucked_support", "final_guard", "post_stress_control", "protected_drift",
                "spike_transition_totals", "endpoint_results", "clearance_attempts",
                "clearance_samples", "chosen_scale", "chosen_vertex", "geometry_pass_count",
                "patch_center", "patch_vertices", "patch_max_edit", "patch_centers_tested",
                "patch_centers_with_gain", "patch_centers_guarded", "patch_centers_passing", "patch_guard_outcomes",
            )
            if key in ("pre_stress_local_repair", "pre_stress_projected_repair"):
                attempts = report[key].get("clearance_attempts", [])
                reasons = {}
                for attempt in attempts:
                    reason = attempt["reason"]
                    reasons[reason] = reasons.get(reason, 0) + 1
                item[key].pop("clearance_attempts", None)
                item[key]["local_edit_outcomes"] = reasons
            if key in ("pre_stress_reference_patch", "pre_stress_reference_search",
                       "pre_stress_reference_batch") and "clearance_attempts" in item[key]:
                item[key]["clearance_attempts"] = [
                    {k: v for k, v in attempt.items() if k != "pose_metrics"}
                    for attempt in report[key]["clearance_attempts"]
                ]
    poses = report.get("poses", {})
    key_poses = {}
    for pk in ("BustierXL@1", "PlusOnBaphomet@1", "WinterOnBustierExact@1", "PlusOnBaphometExact@1", "PlusXLOnly@1"):
        if pk in poses:
            key_poses[pk] = select_fields(
                poses[pk],
                "authored_upgrade",
                "generated_post_push",
                "stretch_limiter",
                "stress",
                "serialization_drift",
                "active_path_counts",
                "reconstruction",
            )
    for pk, pdata in poses.items():
        if pk.startswith("Tier3:") and pk not in key_poses:
            key_poses[pk] = select_fields(
                pdata,
                "authored_upgrade",
                "generated_post_push",
                "stretch_limiter",
                "stress",
                "serialization_drift",
                "active_path_counts",
                "reconstruction",
            )
    if key_poses:
        item["key_poses"] = key_poses
    sliders = report.get("sliders", {})
    if sliders:
        def _peak(sdata):
            return max(
                float(sdata.get("authored_upgrade_max", 0.0)),
                float(sdata.get("generated_post_push_max", 0.0)),
                float(sdata.get("stretch_max", 0.0)),
                float(sdata.get("stress_max", 0.0)),
            )
        ranked = sorted(
            ((name, sdata) for name, sdata in sliders.items() if _peak(sdata) > 0.0),
            key=lambda kv: (-_peak(kv[1]), kv[0]),
        )
        item["top_sliders"] = {name: sdata for name, sdata in ranked[:15]}
    return item


def compact_report(summary):
    """Preserve actionable results, avoid duplicating the full pose ledger."""
    result = {k:v for k,v in summary.items() if k not in ("shapes","options")}
    result["detail_file"] = "probe.json"
    result["shapes"] = {}
    for name,data in summary.get("shapes",{}).items():
        if summary.get("experiment") in (
            "P11b_native_correction_trace", "P12a_half_first_bustier", "P12b_fold_guarded_first_bustier",
            "P13a_authored_spike_relaxation", "P14a_pre_stress_authored_repair", "P14b_pre_stress_clearance_repair",
            "P14c_pre_stress_local_repair", "P14d_pre_stress_projected_repair", "P15a_pre_stress_reference_patch",
            "P15b_pre_stress_reference_search", "P15c_pre_stress_reference_batch", "P16a_native_replay_cache",
        ):
            result["shapes"][name] = compact_correction_trace(data)
            continue
        if summary.get("experiment","").startswith(("P10_","P10b_","P10c_","P10d_")):
            result["shapes"][name]=compact_patch(data)
            continue
        item = {k:data[k] for k in ("reason","rows","beyond_bounds","weight_matrix",
                    "lock_counts_overlapping","anchor") if k in data}
        reg = data.get("regional")
        if reg:
            item.update(selected=reg["selected"],h9b_totals=reg["h9b_totals"],
                        seconds=reg.get("seconds"),scales=reg["scales"],
                        solvers=reg.get("solvers",{"local":reg.get("solver")}))
            if "visual_pose_results" in reg:
                item["visual_pose_results"] = reg["visual_pose_results"]
            if "preview" in reg:
                item["preview"] = reg["preview"]
            access = reg.get("vertex_access",{})
            if access:
                item["vertex_access_totals"] = {k:sum(v[k] for v in access.values())
                    for k in ("eligible","fixed_before_tuck","tuck_support_only","movable")}
                item["cannot_push_reasons"] = {}
                for v in access.values():
                    for k,n in v.get("cannot_push_reasons",{}).items():
                        item["cannot_push_reasons"][k] = item["cannot_push_reasons"].get(k,0)+n
                item["vertex_access_endpoints"] = {k:v for k,v in access.items() if k.endswith("@1")}
        else:
            # Old experiment types may have different schemas. Keep the
            # non-pose summaries, with full data available in probe.json.
            item.update({k:v for k,v in data.items() if k not in ("poses","trace")})
        result["shapes"][name] = item
    return result




