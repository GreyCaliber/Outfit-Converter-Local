"""Owner-run isolated Imperial Light smoothing experiment. No MO2 or baseline writes."""
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / ".dv_bench" / "runs"
CONTROL = "20261225_212112_236_p34872"
AUDIT = "ws5_bone_bind_20261225_222420"
TARGET = "T1-strap"
PLUS = "PlusOnBaphometExact@1"
WINTER = "WinterOnBustierExact@1"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def attribution(triangles, body_ids, candidates, expected):
    """A body sample can hit multiple triangles. Count it only once per category."""
    ids = np.unique(body_ids)
    require(len(ids) == expected, "Witness count differs from Judge 1.4")
    touches = np.isin(triangles, list(candidates)).any(axis=1)
    hit = np.unique(body_ids[touches])
    other = np.unique(body_ids[~touches])
    return dict(body_ids=ids.tolist(), touching=hit.tolist(),
                exclusive=np.setdiff1d(hit, other).tolist(),
                faces=[dict(vids=face.tolist(), count=int(count))
                       for face, count in zip(*np.unique(triangles, axis=0, return_counts=True))])


def guards(bench, stress):
    from ws5_visual_audit import extend_guard_schedule
    sweep = bench.build_sweep_schedule(bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet"), step=.1)[1]
    plus = bench.build_sweep_schedule(bench._resolve_sweep_bases("PlusXLOnly"), step=1.)[1][-1]
    panel = extend_guard_schedule(sweep, stress, plus)
    panel.extend(dict(pose_key="Tier3:" + p["name"], weights=p["weights"])
                 for p in stress if p["name"] not in {"BustierXL", "WinterOnBustier", "PlusOnBaphomet"})
    require(len({g["pose_key"] for g in panel}) == len(panel) == 27, "Unexpected pose panel")
    return panel


def score_panel(bench, item, pack, panel, candidates):
    from ws5_regional import collect_body_poke_witnesses
    metrics = bench.Metrics
    score = metrics.score_shape_across_poses
    result = {}
    # Preserve the complete SliderSet for outer-cloth exclusion and the active zap context.
    def observe(rest, tris, posed, body, surfaces, **kw):
        if sys._getframe(1).f_locals["s_name"] != TARGET:
            return [], None
        require(len(rest) == 91 and kw["orig_posed_by_pose"] is not None, "Invalid strap or original")
        scores, worst = score(rest, tris, posed, body, surfaces, **kw)
        oracle = metrics.build_rest_oracle(rest.astype(float), tris, body, eps_rest=kw["eps_rest"],
                                           outer_cloth_verts=kw["outer_cloth_verts"])
        for label, pose in (("plus", PLUS), ("full_plus", "PlusOnBaphomet@1")):
            key = pose + "@1"
            witnesses = collect_body_poke_witnesses(surfaces[key], posed[key], tris, body,
                                                     rest.astype(float), oracle, kw)
            count = next(s.body_poke for s in scores if s.pose_key == key)
            result[label] = attribution(witnesses[0], witnesses[-1], candidates, count)
        return scores, worst

    # Bench adds @1 to each already weighted pose. Strip only that last suffix.
    presets = [dict(name=g["pose_key"], weights=g["weights"]) for g in panel]
    with patch.object(metrics, "score_shape_across_poses", observe):
        (row,), _ = bench.score_osp_list([item], pack, stress_poses=presets, zaps_mode="active")
    result["poses"] = {p["pose_key"][:-2]: p for p in row["per_pose"]}
    require(len(result["poses"]) == 27, "Incomplete panel")
    return result


def convert(bench, entry, sliderset, dest, trial):
    conv, morph = bench.Converter, bench.MorphEngine
    original = conv.run_stress_rounds
    hits = []
    def scoped(*args, **kwargs):
        # Converter passes the geometry but keeps the target name in process_sliderset.
        caller = sys._getframe(1).f_locals
        if caller["t_name"] != TARGET:
            return original(*args, **kwargs)
        require(caller["sset_name"] == sliderset and len(args[1].verts) == 91, "Wrong target")
        hits.append(True)
        if not trial:
            return original(*args, **kwargs)
        with patch.multiple(morph, STRESS_SMOOTH_HOPS=3, STRESS_SMOOTH_ITERS=3, STRESS_SMOOTH_FACTOR=.35):
            return original(*args, **kwargs)

    with patch.multiple(conv, PARALLEL_WORKERS=1, run_stress_rounds=scoped):
        failed = conv.main(mods=[entry["orig_osp"]], force_fresh=True, no_mo2=True,
                           out_dir_overrides={entry["orig_mod"]: str(dest)}, only_sliderset=[sliderset])
    require(not failed and hits, "Conversion failed or strap stress pass missing")
    return len(hits)


def main():
    sys.path[:0] = [str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")]
    import Bench as bench
    from ws5_matched_pose_diag import _find_converted_osp
    cfg, conv = bench.Config, bench.Converter
    require(cfg.ACTIVE_SET_TRIAL == "C4b" and cfg.ENABLE_ACTIVE_SET_CLEAR and
            (cfg.STRESS_SMOOTH_HOPS, cfg.STRESS_SMOOTH_ITERS, cfg.STRESS_SMOOTH_FACTOR) == (4, 6, .45),
            "Expected current C4b defaults")
    locked = json.loads((RUNS / CONTROL / "scorecard.json").read_text(encoding="utf8"))
    audit, = json.loads((RUNS / AUDIT / "bone_diag.json").read_text(encoding="utf8"))["results"]
    candidates = sorted(x["vid"] for x in audit["follow_affinity"]["candidates"])
    ref, = [r for r in locked["records"] if r["shape"] == TARGET and r["sliderset"] == audit["sliderset"]]
    pack = bench.load_test_pack()
    entry, = [e for e in bench.normalize_test_entries(pack)
              if e["mod_name"] == ref["mod"] and Path(e["rel_osp"]).name == Path(ref["osp"]).name]
    _, folder = bench._create_unique_run_dir(prefix="ws5_strap_")
    folder = Path(folder)
    print("Results:", folder, flush=True)
    report = dict(control=CONTROL, audit=AUDIT, candidates=candidates, complete=False)
    stress = conv.resolve_stress_poses(cfg.STRESS_PRESETS)
    panel = guards(bench, stress)
    import ActiveSetClear
    fields = {}
    for name in ("C4b", "smooth_3_3_035"):
        dest = folder / name
        log = folder / (name + ".log")
        print("Checking", name, flush=True)
        with log.open("w", encoding="utf8") as stream, redirect_stdout(stream):
            def capture(engine, sg, initial, editable, poses, target, shape, legacy=None):
                if target == TARGET:
                    require(name not in fields and legacy is not None, "Ambiguous strap capture")
                    require(initial.keys() == legacy.keys(), "Slider set changed")
                    require(all(np.array_equal(initial[k], legacy[k]) for k in initial.keys() - editable),
                            "Fixed field changed")
                    fields[name] = legacy

            with patch.object(conv, "WS5_OBSERVER", capture):
                calls = convert(bench, entry, ref["sliderset"], dest, name != "C4b")
            require(name in fields and fields[name].keys() == fields["C4b"].keys(), "Missing strap fields")
            changed = sorted(k for k in fields[name] if not np.array_equal(fields[name][k], fields["C4b"][k]))
            osp = _find_converted_osp(dest, entry)
            require(osp is not None, "Missing converted OSP")
            item = dict(entry, conv_osp=str(osp), conv_shapedata=conv.bs_dir(str(dest), "ShapeData"),
                        orig_shapedata=conv.bs_dir(entry["orig_mod"], "ShapeData"), slidersets={ref["sliderset"]})
            rows, fp = bench.score_osp_list([item], pack, zaps_mode="active")
            strap, = [r for r in rows if r["key"] == ref["key"]]
            require(all(fp[k] == locked["fingerprint"][k] for k in ("config_hash","engine_hash","judge_hash")),
                    "Control code, Judge or preset configuration changed")
            hashes = {r["key"]: (r["mesh_hash"], r["delta_hash"]) for r in rows if r["shape"] != TARGET}
            require(strap["mesh_hash"] == ref["mesh_hash"], "Strap geometry changed")
            if name == "C4b":
                require(strap["delta_hash"] == ref["delta_hash"] and strap["per_pose"] == ref["per_pose"],
                        "C4b strap failed exact disk and score parity")
                neighbors = hashes
            else:
                require(hashes == neighbors, "Non-strap output changed")
            data = score_panel(bench, item, pack, panel, candidates)
            for key in (PLUS, WINTER):
                fast = next(p for p in strap["per_pose"] if p["pose_key"] == key.replace("Exact", ""))
                require(all(data["poses"][key][k] == fast[k] for k in ("body_poke","pen_confirmed","float_n","grow")),
                        "Exact endpoint mismatch")
            data.update(stress_calls=calls, fast=strap, neighbor_count=len(hashes),
                        changed_fields=changed, tier3_changes=sorted(set(changed) & ActiveSetClear.tier3_sliders(stress)))
        require("active-set clear fallback" not in log.read_text(encoding="utf8"), "ASC fallback in log")
        report[name] = data
        if name != "C4b":
            before = report["C4b"]
            for label in ("plus", "full_plus"):
                a, b = before[label], data[label]
                resolved = set(a["body_ids"]) - set(b["body_ids"])
                b["resolved"] = len(resolved)
                b["resolved_touching"] = len(resolved.intersection(a["touching"]))
                b["new"] = len(set(b["body_ids"]) - set(a["body_ids"]))
            report["increases"] = {
                pose: [m for m in ("body_poke", "pen_confirmed", "pen_tris", "float_n", "grow",
                                   "spike_verts", "fold_tris", "crush", "smear", "pen_max")
                       if score[m] > before["poses"][pose][m] + 1e-6]
                for pose, score in data["poses"].items()
            }
            report["complete"] = True
        (folder / "screening.json").write_text(json.dumps(report, indent=2), encoding="utf8")
        winter = data["poses"][WINTER]
        print(name, "Plus poke", len(data["plus"]["body_ids"]), "touching", len(data["plus"]["touching"]),
              "exclusive", len(data["plus"]["exclusive"]), "Winter float", winter["float_n"],
              "grow", round(winter["grow"], 4))


if __name__ == "__main__":
    main()
