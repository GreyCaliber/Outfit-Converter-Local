"""Stage 0 matched-pose float_n, grow & smear diagnostic (Judge 1.4 frozen).

Measures all four canonical stress endpoints separately so headline worst-pose
switching in Bench.py scorecards cannot obscure ballooning/over-expansion:
  - WinterOnBustierExact@1 : Winter calibrated (70% WW stack)
  - BustierXL@1            : Winter full (100% WW sweep endpoint)
  - PlusOnBaphometExact@1  : Plus calibrated (75% WW stack)
  - PlusOnBaphomet@1       : Plus full (100% WW sweep endpoint)

Uses Metrics.score_shape_across_poses with original authored deltas for exact
Judge 1.4 `float_n` and `grow`.

Never modifies Metrics.py, Bench.py, MorphEngine.py, Converter.py, or any
original mod folder. Writes verbose diagnostics to a run JSON file and prints
a compact summary table.

Usage examples:
  # Inspect saved scorecards (notes calibrated 70%/75% vs missing 100% sweep endpoints)
  py -3 tools\\ws5_matched_pose_diag.py --scorecard H9b=20261223_041828_910_p33932 ^
      --scorecard C2=20261223_060614_951_p34220 --scorecard C3=20261223_174713_117_p7292

  # Measure exact matched-pose metrics directly on converted OSP folders (--keep-converted)
  py -3 tools\\ws5_matched_pose_diag.py --converted C2=.dv_bench/runs/<run>/converted ^
      --shape "Breastplate (Bouncy)" --shape T1-strap --shape Gorget --shape Cloak-main

  # Measure exact matched-pose metrics across all 4 endpoints on verified WS5 replay caches
  py -3 tools\\ws5_matched_pose_diag.py --cache C2=.dv_bench/runs/<capture_run_id> --verify-zaps
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


FOUR_ENDPOINTS = (
    "WinterOnBustierExact@1",
    "BustierXL@1",
    "PlusOnBaphometExact@1",
    "PlusOnBaphomet@1",
)
DEFAULT_POSES = FOUR_ENDPOINTS
DEFAULT_SHAPES = ("Breastplate (Bouncy)", "T1-strap", "Gorget", "Cloak-main", "Cloak-upper", "S2", "T4")
ENDPOINT_LABELS = {
    "WinterOnBustierExact@1": "Winter70%",
    "WinterOnBustier@1": "Winter70%",
    "BustierXL@1": "Winter100%",
    "PlusOnBaphometExact@1": "Plus75%",
    "PlusOnBaphomet@1": "Plus100%",
}
EXACT_STRESS_ALIASES = {
    "WinterOnBustierExact": "WinterOnBustier",
    "WinterOnBustier": "WinterOnBustier",
    "PlusOnBaphometExact": "PlusOnBaphomet",
}
METRIC_KEYS = (
    "float_n",
    "grow",
    "pen_confirmed",
    "pen_tris",
    "body_poke",
    "spike_verts",
    "fold_tris",
    "crush",
    "smear",
    "pen_max",
    "worst_edge_stretch",
)


def endpoint_label_for_pose(pose_key, source="cache"):
    if source == "scorecard" and pose_key == "PlusOnBaphomet@1":
        return "Plus75%"
    if source == "scorecard" and pose_key == "BustierXL@1":
        return "Bustier0%"
    return ENDPOINT_LABELS.get(pose_key, pose_key)


def parse_labeled(items):
    out = []
    for raw in items or ():
        if "=" not in raw:
            raise ValueError(f"Expected LABEL=VALUE, got: {raw!r}")
        label, val = raw.split("=", 1)
        label, val = label.strip(), val.strip()
        if not label or not val:
            raise ValueError(f"Empty label or value in: {raw!r}")
        out.append((label, val))
    return out


def shape_matches(name, sliderset, filters):
    if not filters:
        return True
    hay = f"{sliderset} / {name}".lower()
    return any(f.lower() in hay for f in filters)


def summarize_pose_score(score):
    return {
        "pose_key": score.pose_key,
        "float_n": int(score.float_n),
        "grow": round(float(score.grow), 4),
        "pen_confirmed": int(score.pen_confirmed),
        "pen_tris": int(score.pen_tris),
        "body_poke": int(score.body_poke),
        "spike_verts": int(score.spike_verts),
        "fold_tris": int(score.fold_tris),
        "crush": int(score.crush),
        "smear": int(score.smear),
        "pen_max": round(float(score.pen_max), 4),
        "worst_edge_stretch": round(float(score.worst_edge_stretch), 3),
    }


def score_matched_poses(
    metrics_mod,
    rest_verts,
    tris,
    fields_by_slider,
    orig_fields_by_slider,
    rest_body_surf,
    pose_specs,
    pose_surfs,
    stack_fn,
    *,
    eps=0.05,
    eps_rest=0.05,
    contact_r=2.0,
    float_margin=1.5,
    exclude_overhang=True,
    overhang_dz=8.0,
    outer_cloth_verts=None,
):
    """Exact Judge 1.4 matched-pose scoring with original authored `grow` reference.

    Pure helper usable from both native tools and synthetic unit tests.
    """
    posed_by_pose = {
        spec["pose_key"]: rest_verts + stack_fn(fields_by_slider, spec["weights"], rest_verts)
        for spec in pose_specs
    }
    orig_posed_by_pose = None
    if orig_fields_by_slider is not None:
        orig_posed_by_pose = {
            spec["pose_key"]: rest_verts + stack_fn(orig_fields_by_slider, spec["weights"], rest_verts)
            for spec in pose_specs
        }
    per_pose, _ = metrics_mod.score_shape_across_poses(
        rest_verts,
        tris,
        posed_by_pose,
        rest_body_surf,
        pose_surfs,
        orig_posed_by_pose=orig_posed_by_pose,
        eps=eps,
        eps_rest=eps_rest,
        contact_r=contact_r,
        float_margin=float_margin,
        exclude_overhang=exclude_overhang,
        overhang_dz=overhang_dz,
        outer_cloth_verts=outer_cloth_verts,
    )
    return {s.pose_key: summarize_pose_score(s) for s in per_pose}


def _scorecard_pose_lookup(requested_poses):
    """Map canonical requested endpoint keys to Bench scorecard per_pose keys cleanly."""
    req_set = set(requested_poses)
    resolved = []
    missing_warnings = []
    for pk in requested_poses:
        if pk == "WinterOnBustierExact@1":
            resolved.append((pk, "WinterOnBustier@1", "Winter70%"))
        elif pk == "PlusOnBaphometExact@1":
            resolved.append((pk, "PlusOnBaphomet@1", "Plus75%"))
        elif pk == "BustierXL@1":
            missing_warnings.append(
                "scorecard BustierXL@1 is 0% WW base (not Winter 100% sweep endpoint); "
                "use --converted or --cache for BustierXL@1."
            )
        elif pk == "PlusOnBaphomet@1" and "PlusOnBaphometExact@1" in req_set:
            missing_warnings.append(
                "scorecard PlusOnBaphomet@1 is calibrated 75% (already mapped to PlusOnBaphometExact@1); "
                "use --converted or --cache for Plus 100% sweep endpoint (PlusOnBaphomet@1)."
            )
        else:
            resolved.append((pk, pk, endpoint_label_for_pose(pk, source="scorecard")))
    return resolved, missing_warnings


def inspect_scorecards(labeled_runs, bench_mod, poses, shape_filters):
    rows = []
    warnings = []
    sc_pose_map, global_sc_warns = _scorecard_pose_lookup(poses)
    for label, ref in labeled_runs:
        sc_path = Path(bench_mod._resolve_run_file(ref))
        data = json.loads(sc_path.read_text(encoding="utf-8"))
        cfg_hash = data.get("fingerprint", {}).get("config_hash", "?")
        for w in global_sc_warns:
            warnings.append(f"{label}: {w}")
        for rec in data.get("records", []):
            sname = rec.get("shape", "")
            sset = rec.get("sliderset", "")
            if not shape_matches(sname, sset, shape_filters):
                continue
            headline_pose = rec.get("pose_key", "")
            per_pose_map = {p["pose_key"]: p for p in rec.get("per_pose", [])}
            for pk, sc_pk, endpt in sc_pose_map:
                p = per_pose_map.get(sc_pk)
                if p is None:
                    continue
                is_headline = (sc_pk == headline_pose)
                float_n = int(rec["float_n"]) if is_headline and "float_n" in rec else None
                grow = round(float(rec["grow"]), 4) if is_headline and "grow" in rec else None
                if not is_headline:
                    warnings.append(
                        f"{label} {sname} {pk} (scorecard {sc_pk}): headline worst pose was {headline_pose}; "
                        f"per_pose omits float_n/grow (use --converted or --cache to attribute)."
                    )
                rows.append({
                    "source": "scorecard",
                    "label": label,
                    "run": ref,
                    "cfg_hash": cfg_hash,
                    "sliderset": sset,
                    "shape": sname,
                    "pose_key": pk,
                    "scorecard_pose_key": sc_pk,
                    "endpoint": endpt,
                    "headline_pose": headline_pose,
                    "has_exact_float_grow": is_headline,
                    "float_n": float_n,
                    "grow": grow,
                    "pen_confirmed": int(p.get("pen_confirmed", 0)),
                    "pen_tris": int(p.get("pen_tris", 0)),
                    "body_poke": int(p.get("body_poke", 0)),
                    "spike_verts": int(p.get("spike_verts", 0)),
                    "fold_tris": int(p.get("fold_tris", 0)),
                    "crush": int(p.get("crush", 0)),
                    "smear": int(p.get("smear", 0)),
                    "pen_max": round(float(p.get("pen_max", 0.0)), 4),
                    "worst_edge_stretch": round(float(p.get("worst_edge_stretch", 0.0)), 3),
                })
    return rows, warnings


def _load_orig_fields_for_target(converter, bench_mod, osp_path, sliderset_name, shape_name, n_verts, applied_xf, needed_sliders):
    root = converter.parse_xml_safe(str(osp_path)).getroot()
    sset = next((s for s in root.findall("SliderSet") if s.get("name") == sliderset_name), None)
    if sset is None:
        return None
    targets = {
        t.text: t.get("target")
        for t in sset.findall("Shape")
        if t.get("target") and t.text
    }
    t_name = targets.get(shape_name)
    if not t_name:
        return None
    orig_mod = Path(osp_path).resolve().parents[3]
    orig_sd = converter.bs_dir(str(orig_mod), "ShapeData")
    df_el = sset.find("DataFolder")
    df = df_el.text.strip() if (df_el is not None and df_el.text) else ""
    osd_cache = {}
    return bench_mod._read_osp_shape_deltas(
        sset, orig_sd, df, t_name, n_verts, applied_xf, needed_sliders, osd_cache
    )


def _match_pose_specs(guards, requested_poses):
    by_key = {p["pose_key"]: p for p in guards}
    matched = []
    for pk in requested_poses:
        if pk in by_key:
            matched.append(by_key[pk])
            continue
        exact_alt = pk.replace("@", "Exact@") if "Exact@" not in pk else pk.replace("Exact@", "@")
        if exact_alt in by_key:
            matched.append(by_key[exact_alt])
    return matched


def _resolve_requested_poses_from_bench(converter, bench_mod, requested_poses):
    base_defs = bench_mod._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
    by_name = {b["name"]: b for b in base_defs}
    stress_map = {
        p["name"]: p["weights"]
        for p in converter.resolve_stress_poses(converter.Config.STRESS_PRESETS)
    }
    specs = []
    for pk in requested_poses:
        base_name, t_str = pk.split("@", 1) if "@" in pk else (pk, "1")
        t_val = float(t_str)
        if base_name in EXACT_STRESS_ALIASES:
            if abs(t_val - 1.0) > 1e-6:
                raise ValueError(f"Calibrated exact pose {pk} only supports @1, got t={t_val}")
            specs.append({"pose_key": pk, "weights": dict(stress_map[EXACT_STRESS_ALIASES[base_name]])})
        elif base_name in by_name:
            b = by_name[base_name]
            weights = dict(b["base_weights"])
            for k, v in b["ww_weights"].items():
                weights[k] = weights.get(k, 0.0) + t_val * v
            specs.append({"pose_key": pk, "weights": weights})
        elif base_name in stress_map:
            if abs(t_val - 1.0) > 1e-6:
                raise ValueError(f"Stress preset {pk} only supports @1, got t={t_val}")
            specs.append({"pose_key": pk, "weights": dict(stress_map[base_name])})
        else:
            raise ValueError(f"Unknown pose requested: {pk}")
    return specs


def inspect_caches(labeled_caches, poses, shape_filters, verify_zaps, archived_selection):
    import ws5_quality_review as quality

    probe = quality.ws5_cached.load_probe()
    metrics_mod = probe.Metrics
    converter = probe.Converter
    morph = probe.MorphEngine
    bench_mod = probe.Bench
    rows = []
    cache_status = []

    for label, folder_str in labeled_caches:
        folder = Path(folder_str)
        identity, state, parity, zaps = quality.load_capture(
            folder, probe, verify_zaps, archived_selection
        )
        if not (parity.get("replay_bytes") and parity.get("native_metrics")):
            raise ValueError(f"Capture {folder.name} failed replay parity")
        target = identity["target"]
        sname = target["shape"]
        sset = target["slidersets"][0] if target.get("slidersets") else ""
        cache_status.append({
            "label": label,
            "capture": folder.name,
            "shape": sname,
            "sliderset": sset,
            "zaps": zaps,
            "replay_bytes": bool(parity.get("replay_bytes")),
            "native_metrics": bool(parity.get("native_metrics")),
        })
        if not shape_matches(sname, sset, shape_filters):
            continue

        cloth = state["cloth"]
        sg = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
        disk = cloth["fields"]
        body = state["body"]
        scoring = state["scoring"]
        guards = state["capture"]["guards"]
        pose_specs = _match_pose_specs(guards, poses)
        if not pose_specs:
            raise ValueError(f"None of {poses} found in capture {folder.name} guards")

        all_sliders = set(disk)
        for spec in pose_specs:
            all_sliders.update(spec["weights"])
        orig_fields = _load_orig_fields_for_target(
            converter, bench_mod, target["osp"], sset, sname,
            len(sg.verts), cloth["xf"], sorted(all_sliders),
        )
        rest_surf = metrics_mod.prepare_body_surface(body.base_verts, body.base_tri_arr)
        pose_surfs = {
            spec["pose_key"]: metrics_mod.prepare_body_surface(
                body.base_verts + morph.stack_weighted_deltas(body.body_eval_deltas, spec["weights"], body.base_verts),
                body.base_tri_arr,
            )
            for spec in pose_specs
        }
        scored = score_matched_poses(
            metrics_mod, sg.verts.astype(np.float64), sg.tris,
            disk, orig_fields, rest_surf, pose_specs, pose_surfs,
            morph.stack_weighted_deltas,
            eps=float(scoring.get("eps", metrics_mod.DEFAULT_VISIBILITY_EPS)),
            eps_rest=float(scoring.get("eps_rest", metrics_mod.DEFAULT_EPS_REST)),
            contact_r=float(scoring.get("contact_r", metrics_mod.DEFAULT_CONTACT_R)),
            float_margin=float(scoring.get("float_margin", metrics_mod.DEFAULT_FLOAT_MARGIN)),
            exclude_overhang=bool(scoring.get("exclude_overhang", True)),
            overhang_dz=float(scoring.get("overhang_dz", metrics_mod.DEFAULT_OVERHANG_DZ)),
        )
        for pk, m in scored.items():
            rows.append({
                "source": "cache",
                "label": label,
                "run": folder.name,
                "sliderset": sset,
                "shape": sname,
                "pose_key": pk,
                "endpoint": endpoint_label_for_pose(pk, source="cache"),
                "has_exact_float_grow": orig_fields is not None,
                "orig_fields_loaded": orig_fields is not None,
                **m,
            })
    return rows, cache_status


def inspect_converted(labeled_dirs, poses, shape_filters):
    import Bench
    import Config
    import Converter
    import Metrics
    import MorphEngine

    pack = Bench.load_test_pack()
    scoring_cfg = pack.get("scoring", {})
    entries = Bench.normalize_test_entries(pack)
    ref_lib = MorphEngine.ReferenceSliderLibrary(
        Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH),
        Config.REF_SLIDERSET_NAME,
    )
    pose_specs = _resolve_requested_poses_from_bench(Converter, Bench, poses)
    rest_surf = Metrics.prepare_body_surface(ref_lib.base_verts, ref_lib.base_tri_arr)
    pose_surfs = {
        spec["pose_key"]: Metrics.prepare_body_surface(
            ref_lib.base_verts + MorphEngine.stack_weighted_deltas(ref_lib.body_eval_deltas, spec["weights"], ref_lib.base_verts),
            ref_lib.base_tri_arr,
        )
        for spec in pose_specs
    }
    needed_sliders = sorted({k for spec in pose_specs for k in spec["weights"]})
    rows = []

    for label, conv_root_str in labeled_dirs:
        conv_root = Path(conv_root_str)
        osd_cache = {}
        for entry in entries:
            conv_osp = _find_converted_osp(conv_root, entry)
            if conv_osp is None:
                continue
            conv_sd = Converter.bs_dir(str(conv_osp.parents[2]), "ShapeData")
            orig_sd = Converter.bs_dir(entry["orig_mod"], "ShapeData")
            c_root = Converter.parse_xml_safe(str(conv_osp)).getroot()
            o_root = Converter.parse_xml_safe(entry["orig_osp"]).getroot()
            o_sets = {s.get("name"): s for s in o_root.findall("SliderSet")}
            for sset in c_root.findall("SliderSet"):
                sset_name = sset.get("name", "")
                if entry["slidersets"] is not None and sset_name not in entry["slidersets"]:
                    continue
                df_el = sset.find("DataFolder")
                df = df_el.text.strip() if (df_el is not None and df_el.text) else ""
                src_el = sset.find("SourceFile")
                if src_el is None or not src_el.text:
                    continue
                nif_path = os.path.join(conv_sd, df, src_el.text.strip())
                if not os.path.isfile(nif_path):
                    continue
                conv_targets = {t.text: t.get("target") for t in sset.findall("Shape") if t.get("target") and t.text}
                orig_sset = o_sets.get(sset_name)
                orig_df = ""
                orig_targets = {}
                if orig_sset is not None:
                    odf_el = orig_sset.find("DataFolder")
                    orig_df = odf_el.text.strip() if (odf_el is not None and odf_el.text) else ""
                    orig_targets = {t.text: t.get("target") for t in orig_sset.findall("Shape") if t.get("target") and t.text}
                nif = MorphEngine.pynifly.NifFile(nif_path)
                for shape in nif.shapes:
                    s_name = shape.name
                    t_name = conv_targets.get(s_name, s_name)
                    if not shape_matches(s_name, sset_name, shape_filters):
                        continue
                    verts, _, tris, applied_xf = MorphEngine.extract_shape_data(shape, ref_tree=ref_lib.base_tree)
                    if len(verts) == 0 or len(tris) == 0:
                        continue
                    if Config.is_body_part_name(t_name, s_name) or MorphEngine.is_reference_body_shape(verts, ref_lib.base_tree):
                        continue
                    conv_deltas = Bench._read_osp_shape_deltas(
                        sset, conv_sd, df, t_name, len(verts), applied_xf, needed_sliders, osd_cache
                    )
                    orig_deltas = None
                    if orig_sset is not None and s_name in orig_targets:
                        orig_deltas = Bench._read_osp_shape_deltas(
                            orig_sset, orig_sd, orig_df, orig_targets[s_name], len(verts), applied_xf, needed_sliders, osd_cache
                        )
                    scored = score_matched_poses(
                        Metrics, verts.astype(np.float64), tris,
                        conv_deltas, orig_deltas, rest_surf, pose_specs, pose_surfs,
                        MorphEngine.stack_weighted_deltas,
                        eps=float(scoring_cfg.get("eps", Metrics.DEFAULT_VISIBILITY_EPS)),
                        eps_rest=float(scoring_cfg.get("eps_rest", Metrics.DEFAULT_EPS_REST)),
                        contact_r=float(scoring_cfg.get("contact_r", Metrics.DEFAULT_CONTACT_R)),
                        float_margin=float(scoring_cfg.get("float_margin", Metrics.DEFAULT_FLOAT_MARGIN)),
                        exclude_overhang=bool(scoring_cfg.get("exclude_overhang", True)),
                        overhang_dz=float(scoring_cfg.get("overhang_dz", Metrics.DEFAULT_OVERHANG_DZ)),
                    )
                    for pk, m in scored.items():
                        rows.append({
                            "source": "converted",
                            "label": label,
                            "run": str(conv_root),
                            "sliderset": sset_name,
                            "shape": s_name,
                            "pose_key": pk,
                            "endpoint": endpoint_label_for_pose(pk, source="converted"),
                            "has_exact_float_grow": orig_deltas is not None,
                            "orig_fields_loaded": orig_deltas is not None,
                            **m,
                        })
    return rows


def _find_converted_osp(conv_root, entry):
    rel_osp = Path(entry["rel_osp"])
    direct = conv_root / "CalienteTools" / "BodySlide" / "SliderSets" / rel_osp
    if direct.is_file():
        return direct
    for sub in sorted(conv_root.iterdir()):
        if not sub.is_dir():
            continue
        cand = sub / "CalienteTools" / "BodySlide" / "SliderSets" / rel_osp
        if cand.is_file():
            return cand
    return None


def print_table(rows, warnings):
    header = (
        f"{'Label':8} {'Shape':21} {'Endpt':10} {'Pose':22} | "
        f"{'Float':>6} {'Grow':>7} {'Conf':>5} {'PenT':>5} {'Poke':>5} {'Spk':>4} {'Fold':>5} {'Smear':>5} {'Crsh':>4} {'MaxD':>6} {'Peak':>6}"
    )
    print(header)
    print("-" * len(header))
    for r in rows:
        fl = f"{r['float_n']:6d}" if r["float_n"] is not None else "   n/a"
        gr = f"{r['grow']:7.3f}" if r["grow"] is not None else "    n/a"
        endpt = r.get("endpoint") or endpoint_label_for_pose(r["pose_key"], source=r.get("source", "cache"))
        print(
            f"{r['label'][:8]:8} {r['shape'][:21]:21} {endpt[:10]:10} {r['pose_key'][:22]:22} | "
            f"{fl} {gr} {r['pen_confirmed']:5d} {r['pen_tris']:5d} {r['body_poke']:5d} "
            f"{r['spike_verts']:4d} {r['fold_tris']:5d} {r.get('smear', 0):5d} {r['crush']:4d} "
            f"{r['pen_max']:6.2f} {r['worst_edge_stretch']:6.2f}"
        )
    if warnings:
        print(f"\n[!] {len(warnings)} warning/omission note(s) (see JSON for details); first unique:")
        seen = []
        for w in warnings:
            if w not in seen:
                seen.append(w)
            if len(seen) >= 4:
                break
        for w in seen:
            print(f"    - {w}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Stage 0 matched-pose float_n, grow & smear diagnostic")
    p.add_argument("--scorecard", action="append", default=[], help="LABEL=RUN_ID_OR_PATH")
    p.add_argument("--cache", action="append", default=[], help="LABEL=CAPTURE_RUN_DIR")
    p.add_argument("--converted", action="append", default=[], help="LABEL=CONVERTED_ROOT_DIR")
    p.add_argument(
        "--pose", action="append", default=[],
        help="Pose key (repeatable; default all 4 endpoints: WinterOnBustierExact@1, BustierXL@1, PlusOnBaphometExact@1, PlusOnBaphomet@1)",
    )
    p.add_argument("--shape", action="append", default=[], help="Shape/sliderset substring filter (repeatable)")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--out", default="", help="Optional JSON output path")
    args = p.parse_args(argv)

    if not (args.scorecard or args.cache or args.converted):
        p.error("Provide at least one --scorecard, --cache, or --converted input")

    started = perf_counter()
    poses = tuple(args.pose) if args.pose else DEFAULT_POSES
    shape_filters = tuple(args.shape) if args.shape else DEFAULT_SHAPES

    all_rows = []
    warnings = []
    cache_status = []

    if args.scorecard:
        import Bench
        sc_rows, sc_warn = inspect_scorecards(parse_labeled(args.scorecard), Bench, poses, shape_filters)
        all_rows.extend(sc_rows)
        warnings.extend(sc_warn)
    if args.cache:
        c_rows, c_status = inspect_caches(parse_labeled(args.cache), poses, shape_filters, args.verify_zaps, args.archived_selection)
        all_rows.extend(c_rows)
        cache_status.extend(c_status)
    if args.converted:
        all_rows.extend(inspect_converted(parse_labeled(args.converted), poses, shape_filters))

    print_table(all_rows, warnings)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_matched_pose_{ts}" / "matched_pose.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": 1,
        "poses": list(poses),
        "shape_filters": list(shape_filters),
        "seconds": round(perf_counter() - started, 3),
        "cache_status": cache_status,
        "warnings": warnings,
        "rows": all_rows,
    }
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved matched-pose diagnostic -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
