"""P0 owner-run diagnostics. Archived geometry first, then isolated C4b boundary replay."""
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / ".dv_bench" / "runs"
BASE = "20261225_212112_236_p34872"
C4C = "20261225_213904_676_p11620"
STRAP = "ws5_strap_20261225_225634_746_p34984"
FACES = [(12, 20, 21), (11, 12, 13), (57, 60, 61)]
TARGETS = [("Blades Armor", "B1"), ("Steel Pauldron", "Breastplate (Bouncy)"),
           ("Imperial Light", "B1-crotch"), ("Queen Marika", "QueenMarika_Dress"),
           ("Nordic Carved", "S2")]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=lambda x: x.item(), allow_nan=False), encoding="utf8")


def identical(a, b):
    return a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes()


def transitions(before, after):
    require(len(before) == len(after), "Vertex correspondence lost")
    added, resolved = [], []
    for i, (a, b) in enumerate(zip(before, after)):
        if (a["status"] == "confirmed") != (b["status"] == "confirmed"):
            row = dict(vid=i, before=a, after=b, face_changed=a["face"] != b["face"])
            (added if b["status"] == "confirmed" else resolved).append(row)
    return dict(added=added, resolved=resolved, net=len(added)-len(resolved))


def labels(metrics, posed, body, rest_body, oracle, kw, expected, pose_key=""):
    q = metrics.query_signed_distance(posed, body, eps=kw["eps"])
    over = np.zeros(len(posed), dtype=bool)
    rest_z = oracle.get("rest_body_z")
    if kw["exclude_overhang"] and rest_z is not None and len(body.tri_centers) == len(rest_body.tri_centers):
        # Judge 1.4 compares both hits in rest space, even when the body moves vertically.
        hit_z = rest_body.tri_centers[q["nearest_tri"], 2]
        over = np.abs(hit_z - rest_z) > kw["overhang_dz"]
    states = np.select([~oracle["vert_ok"], q["confirmed"] & over, q["confirmed"], q["suspect"]],
                       ["excluded", "overhang", "confirmed", "suspect"], default="clear")
    actual = np.count_nonzero(states == "confirmed")
    require(actual == expected, f"Judge vertex attribution mismatch {pose_key}: "
            f"expected {expected}, got {actual}, overhang {np.count_nonzero(states == 'overhang')}")
    return [dict(status=str(states[i]), sd=float(q["signed_dist"][i]), face=int(q["nearest_tri"][i]),
                 xyz=xyz.tolist()) for i, xyz in enumerate(posed)]


def geometry(v):
    e = np.roll(v, -1, axis=0) - v
    n = np.cross(e[0], -e[2])
    size = np.linalg.norm(n)
    require(size > 1e-12, "Degenerate strap face")
    return dict(area=size/2, longest_edge_to_altitude=np.max(np.sum(e*e, axis=1))/size,
                normal=(n/size).tolist())


def inspect_faces(metrics, rest, posed, tris, rest_body, body, oracle, kw, expected):
    from ws5_regional import collect_body_poke_witnesses
    ids, bary, _, depth, bids = collect_body_poke_witnesses(body, posed, tris, rest_body, rest, oracle, kw)
    require(len(np.unique(bids)) == expected, "Judge poke mismatch")
    rows = []
    for face in FACES:
        require(np.any(np.all(tris == face, axis=1)), "Strap topology changed")
        match = np.all(ids == face, axis=1)
        v = posed[list(face)].astype(float)
        samples = np.vstack((v, (v + np.roll(v, 1, axis=0))/2, v.mean(axis=0), bary[match] @ v))
        q = metrics.query_signed_distance(samples, body, eps=kw["eps"])
        sd = q["signed_dist"]
        rows.append(dict(face=face, rest=geometry(rest[list(face)]), posed=geometry(v),
                         corner_sd=sd[:3].tolist(), midpoint_sd=sd[3:6].tolist(), centroid_sd=sd[6],
                         hits=int(match.sum()), min_witness_sd=sd[7:].min() if match.any() else None,
                         peak_poke_depth=depth[match].max()+kw["eps"] if match.any() else None))
    return rows


def score(bench, item, pack, shape, panel=None, inspect=False):
    """Reuse Bench's exact zap, outer-layer, authored and active reference contexts."""
    metrics = bench.Metrics
    original = metrics.score_shape_across_poses
    detail = {}
    presets = None if panel is None else [dict(name=g["pose_key"], weights=g["weights"]) for g in panel]

    def observe(rest, tris, posed, body, surfaces, **kw):
        ctx = sys._getframe(1).f_locals
        if ctx["s_name"] != shape:
            return [], None
        require(ctx["zap_state"] == "active" and kw["orig_posed_by_pose"] is not None, "Unexpected input")
        scores, worst = original(rest, tris, posed, body, surfaces, **kw)
        detail["scoring"] = {k: kw[k] for k in ("eps", "eps_rest", "contact_r", "float_margin",
                                               "exclude_overhang", "overhang_dz")}
        if inspect:
            oracle = metrics.build_rest_oracle(rest.astype(float), tris, body, eps_rest=kw["eps_rest"],
                                               outer_cloth_verts=kw["outer_cloth_verts"])
            for s in scores:
                key = s.pose_key
                label = key[:-2] if panel else key
                if shape == "B1" and label in ("WinterOnBustier@1", "PlusOnBaphomet@1"):
                    detail[label] = labels(metrics, posed[key], surfaces[key], body, oracle, kw, s.pen_confirmed, key)
                if shape == "T1-strap" and label in ("WinterOnBustierExact@1", "PlusOnBaphometExact@1",
                                                      "BustierXL@1", "PlusOnBaphomet@1"):
                    detail[label] = inspect_faces(metrics, rest.astype(float), posed[key], tris, body,
                                                  surfaces[key], oracle, kw, s.body_poke)
        return scores, worst

    with patch.object(metrics, "score_shape_across_poses", observe):
        (row,), fp = bench.score_osp_list([item], pack, stress_poses=presets, zaps_mode="active")
    if panel:
        check = {p["pose_key"][:-2]:p for p in row["per_pose"]}
        require(len(check) == 27, "Missing guard")
        return check, detail
    return row, detail if inspect else fp


def item_for(bench, entry, folder, ref):
    from ws5_matched_pose_diag import _find_converted_osp
    osp = _find_converted_osp(folder, entry)
    require(osp is not None, f"Missing retained output in {folder}")
    return dict(entry, conv_osp=str(osp), conv_shapedata=str(osp.parent.parent / "ShapeData"),
                orig_shapedata=bench.Converter.bs_dir(entry["orig_mod"], "ShapeData"),
                slidersets={ref["sliderset"]})


def target(card, entries, name, shape):
    row, = [r for r in card["records"] if name in r["sliderset"] and r["shape"] == shape]
    entry, = [e for e in entries if e["mod_name"] == row["mod"] and Path(e["rel_osp"]) == Path(row["osp"])]
    return row, entry


def verify(row, ref):
    for k in ("key", "mesh_hash", "delta_hash", "per_pose", "zap_state"):
        require(row[k] == ref[k], f"{ref['shape']} failed {k} parity")


def archived(bench, pack, entries, panel, base):
    result = {}
    strap = read(RUNS / STRAP / "screening.json")
    require(strap["complete"], "Incomplete strap control")
    ref, entry = target(base, entries, "Imperial Light", "T1-strap")
    for arm in ("C4b", "smooth_3_3_035"):
        item = item_for(bench, entry, RUNS / STRAP / arm, ref)
        scores, detail = score(bench, item, pack, ref["shape"], panel, True)
        require(scores == strap[arm]["poses"], "Archived strap scores changed")
        result[arm] = detail
    blades = []
    for run in (BASE, C4C):
        card = read(RUNS / run / "scorecard.json")
        row, entry = target(card, entries, "Blades Armor", "B1")
        item = item_for(bench, entry, RUNS / run / "converted", row)
        actual, detail = score(bench, item, pack, "B1", inspect=True)
        verify(actual, row)
        blades.append(detail)
    result["blades"] = {k:transitions(blades[0][k], blades[1][k]) for k in blades[0] if k != "scoring"}
    return result


def blocks(bench, item, ref):
    """Include non-scoring and protected blocks omitted by the fast delta hash."""
    from hashlib import sha256
    sset, = [s for s in bench.Converter.parse_xml_safe(item["conv_osp"]).getroot().findall("SliderSet")
             if s.get("name") == ref["sliderset"]]
    name, = [t.get("target") for t in sset.findall("Shape") if t.text == ref["shape"]]
    folder = Path(item["conv_shapedata"]) / sset.findtext("DataFolder")
    files, hashes = {}, {}
    for slider in sset.findall("Slider"):
        for data in slider.findall("Data"):
            if data.get("target") != name or not data.text:
                continue
            file, sep, key = data.text.strip().replace(chr(92), "/").rpartition("/")
            if not sep:
                continue
            if file not in files:
                files[file] = bench.MorphEngine.read_osd(str(folder / file))[1]
            if key not in files[file]:
                # The writer skips empty sparse fields. Require matching absence.
                hashes[(slider.get("name"), file, key)] = None
                continue
            idx, delta = files[file][key]
            hashes[(slider.get("name"), file, key)] = sha256(
                np.asarray(idx, dtype="<u2").tobytes() + np.asarray(delta, dtype="<f4").tobytes()).hexdigest()
    require(any(hashes.values()), "No target blocks")
    return hashes


def check_fields(before, live, replay, protected):
    require(before.keys() == live.keys() == replay.keys(), "Slider key mismatch")
    for k in before:
        require(identical(live[k], replay[k]), f"Replay mismatch: {k}")
        if k in protected:
            require(identical(before[k], replay[k]), f"Protected field changed: {k}")


def reproduce(bench, pack, panel, folder, ref, entry, fp):
    import ActiveSetClear as asc
    import ws5_replay_cache as cache
    import ws5_upstream
    conv = bench.Converter
    probe = SimpleNamespace(Bench=bench, Converter=conv)
    selection = dict(osp=entry["orig_osp"], slidersets=[ref["sliderset"]])
    deps = cache.dependencies(probe, selection)
    require(deps["asc"] == dict(enabled=True, trial="C4b", rounds=2), "Expected C4b defaults")
    identity = dict(inputs=deps, key=ref["key"], control=BASE, tool=cache.digest(__file__))
    archived_item = item_for(bench, entry, RUNS / BASE / "converted", ref)
    expected, _ = score(bench, archived_item, pack, ref["shape"], panel)
    original = asc.apply_active_set_clear
    result = {}
    errors = []
    bundle = folder / "pre_asc"
    dest = folder / "converted"

    def boundary(engine, sg, fields, editable, stress, stack, **kw):
        ctx = sys._getframe(1).f_locals
        target_name = ctx["t_name"]
        if ctx["target_to_shape"][target_name] != ref["shape"]:
            return original(engine, sg, fields, editable, stress, stack, **kw)
        try:
            require(ctx["sset_name"] == ref["sliderset"], "Wrong SliderSet")
            bundle.mkdir()
            state = dict(reference={k:v for k,v in vars(engine.ref).items()
                                    if k not in ("base_tree", "base_tri_tree")},
                         options={k:getattr(engine,k) for k in ("margin","single_margin","normal_threshold")},
                         fields=fields, editable=editable, sg=vars(sg), stress=stress,
                         pose_ver=ctx["pose_ver"][target_name], trial=kw["trial"], rounds=kw["max_rounds"])
            cache.write_bundle(bundle, state, identity)
            live, stats = original(engine, sg, fields, editable, stress, stack, **kw)
            saved, decoded = cache.read_bundle(bundle)
            require(saved == identity, "Bundle identity changed")
            replay, replay_stats = ws5_upstream.replay_clearance(conv, decoded, stack, original)
            protected = (fields.keys() - editable) | asc.tier3_sliders(stress)
            check_fields(decoded["fields"], live, replay, protected)
            result.update(live=stats, replay=replay_stats, protected=sorted(protected & fields.keys()))
            return replay, replay_stats
        except Exception as exc:
            errors.append(str(exc))
            raise

    with patch.multiple(conv, PARALLEL_WORKERS=1, PROFILE_FIRST_OSP=False), patch.object(
            asc, "apply_active_set_clear", boundary):
        failed = conv.main(mods=[entry["orig_osp"]], force_fresh=True, no_mo2=True,
                           out_dir_overrides={entry["orig_mod"]:str(dest)}, only_sliderset=[ref["sliderset"]])
    require(not errors and not failed and result, f"Missing or failed boundary capture {errors}")
    current = item_for(bench, entry, dest, ref)
    row, actual_fp = score(bench, current, pack, ref["shape"])
    verify(row, ref)
    for k in ("engine_hash", "config_hash", "judge_hash", "check_mode"):
        require(fp[k] == actual_fp[k], f"Changed {k}")
    serialized = blocks(bench, current, ref)
    require(serialized == blocks(bench, archived_item, ref), "OSD blocks changed")
    actual, detail = score(bench, current, pack, ref["shape"], panel)
    require(actual == expected, "Serialized guard parity failed")
    cache.check_dependencies(deps, cache.dependencies(probe, selection))
    result.update(guards=actual, scoring=detail["scoring"], key=ref["key"], mesh=row["mesh_hash"],
                  delta=row["delta_hash"], osd_blocks=sum(bool(v) for v in serialized.values()))
    return result


def main():
    sys.path[:0] = [str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")]
    import Bench as bench
    import ws5_strap_check as strap
    base = read(RUNS / BASE / "scorecard.json")
    require(base["fingerprint"]["hash"] == "5462c2ed5574", "Wrong baseline")
    pack = bench.load_test_pack()
    entries = bench.normalize_test_entries(pack)
    panel = strap.guards(bench, bench.Converter.resolve_stress_poses(bench.Config.STRESS_PRESETS))
    _, path = bench._create_unique_run_dir(prefix="ws5_p0_")
    path = Path(path)
    print("P0 results", path, flush=True)
    report = dict(complete=False, baseline=BASE, controls={})
    output = path / "screening.json"
    save(output, report)
    with (path / "attribution.log").open("w", encoding="utf8") as log, redirect_stdout(log):
        report["attribution"] = archived(bench, pack, entries, panel, base)
    save(output, report)
    for name, shape in TARGETS:
        print("Checking C4b", shape, flush=True)
        folder = path / shape
        folder.mkdir()
        logfile = folder / "control.log"
        with logfile.open("w", encoding="utf8") as log, redirect_stdout(log):
            ref, entry = target(base, entries, name, shape)
            control = reproduce(bench, pack, panel, folder, ref, entry, base["fingerprint"])
        require("active-set clear fallback" not in logfile.read_text(encoding="utf8"), "ASC fallback")
        report["controls"][shape] = control
        save(output, report)
    report["complete"] = True
    save(output, report)
    print("P0 complete: 5 serialized controls, 27 guards each", output)


if __name__ == "__main__":
    main()
