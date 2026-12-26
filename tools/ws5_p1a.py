"""P1a: cached Stage 5 fixed-context screen against the five P0 controls."""
import copy
import json
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / ".dv_bench" / "runs"
P0 = "ws5_p0_20261226_003657_384_p34520"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def context_stack(stack, fields, disk, editable):
    """Only augment garment evaluations. Neither ASC nor the writer owns these keys."""
    missing = {k: d.view() for k, d in disk.items() if k not in fields}
    require(not editable.intersection(missing), "Missing editable slider")
    for d in missing.values():
        d.flags.writeable = False

    def evaluate(deltas, weights, like):
        if deltas is fields:
            return stack({**deltas, **missing}, weights, like)
        return stack(deltas, weights, like)

    return evaluate, sorted(missing)


def queen_triangles(bench, item, reference):
    """Recover P0 Queen's active body faces from its retained SSE partition positions.

    No NIF DLL. This capture has one body zap, identity transforms and SSE
    full-precision skinned vertices. Reject other layouts. Apply Bench's spatial
    mapping because the source body and reference have different vertex orders.
    """
    import struct
    from scipy.spatial import cKDTree
    ss, = bench.Converter.parse_xml_safe(item["conv_osp"]).getroot().findall("SliderSet")
    folder = Path(item["conv_shapedata"]) / ss.findtext("DataFolder")
    with (folder / ss.findtext("SourceFile")).open("rb") as f:
        def number(fmt="I"):
            return struct.unpack("<"+fmt, f.read(struct.calcsize("<"+fmt)))[0]

        def string():
            return f.read(number()).decode("utf8")

        require(f.readline().startswith(b"Gamebryo File Format, Version 20.2.0.7"), "Unknown NIF")
        f.read(9)
        count = number()
        require(number() == 100, "Expected SSE")
        for _ in range(3):
            f.read(number("B"))
        types = [string() for _ in range(number("H"))]
        classes = [types[number("H")] for _ in range(count)]
        sizes = [number() for _ in classes]
        nstrings = number()
        number()
        strings = [string() for _ in range(nstrings)]
        require(number() == 0, "Unexpected groups")
        blocks = [f.read(size) for size in sizes]

    bodies = {}
    for cls, data in zip(classes, blocks):
        if cls != "BSTriShape":
            continue
        name = strings[struct.unpack_from("<I",data)[0]]
        if name not in ("3BA","3BA_Vagina","3BA_Anus"):
            continue
        require(len(data) == 120 and np.allclose(np.frombuffer(data,"<f4",13,16),
                [0,0,0,1,0,0,0,1,0,0,0,1,1], atol=1e-6), "Unexpected body transform")
        skin = struct.unpack_from("<I",data,88)[0]
        part = struct.unpack_from("<I",blocks[skin],4)[0]
        size, stride = struct.unpack_from("<II",blocks[part],4)
        require(classes[part] == "NiSkinPartition" and stride == 32, "Unexpected partition")
        bodies[name] = np.ndarray((size//stride,3),dtype="<f4",buffer=blocks[part],
                                   offset=20,strides=(stride,4))
    zap, = [s for s in ss.findall("Slider") if s.get("zap") == "true"]
    data, = zap.findall("Data")
    choices = bench.load_zap_choices()
    active = choices.get((ss.get("name"),zap.get("name")),
                         max(float(zap.get(k) or 0) for k in ("big","small")) >= 50)
    require(active and data.get("target") == "3BA", "Unexpected Queen body selection")
    file, block = data.text.replace(chr(92),"/").rsplit("/",1)
    ids, delta = bench.MorphEngine.read_osd(str(folder/file))[1][block]
    sel = np.linalg.norm(delta,axis=1) > 1e-6
    main = bodies.pop("3BA")
    keep = np.ones(len(main),dtype=bool)
    keep[ids[sel] if sel.any() else ids] = False
    surviving = np.vstack([main[keep], *bodies.values()])
    base = reference["base_verts"]
    mask = ((cKDTree(main[~keep]).query(base)[0] < .08) &
            (cKDTree(surviving).query(base)[0] > .08))
    require(0 < mask.sum() <= .3*len(base), "Unexpected zap extent")
    tri = reference["base_tri_arr"]
    return tri[~mask[tri].any(axis=1)]


def load_case(probe, name):
    import ws5_p0 as p0
    import ws5_replay_cache as cache
    import ws5_strap_check as strap
    from ws5_matched_pose_diag import _load_orig_fields_for_target as load_fields
    b = probe.Bench
    folder = RUNS / P0
    summary = p0.read(folder / "screening.json")
    require(summary["complete"] and summary["baseline"] == p0.BASE, "Incomplete P0")
    control = summary["controls"][name]
    card = p0.read(RUNS / p0.BASE / "scorecard.json")
    row, = [r for r in card["records"] if r["key"] == control["key"]]
    pack = b.load_test_pack()
    entry, = [e for e in b.normalize_test_entries(pack) if
              e["mod_name"] == row["mod"] and Path(e["rel_osp"]) == Path(row["osp"])]
    deps = cache.dependencies(probe, dict(osp=entry["orig_osp"], slidersets=[row["sliderset"]]))
    require(deps["asc"] == dict(enabled=True, trial="C4b", rounds=2), "C4b defaults required")

    def check(identity):
        require(identity["control"] == p0.BASE and identity["key"] == row["key"] and
                identity["tool"] == cache.digest(p0.__file__), "Stale P0 identity")
        cache.check_dependencies(identity["inputs"], deps)

    _, state = cache.read_bundle(folder / name / "pre_asc", check)
    require(state["trial"] == "C4b" and state["rounds"] == 2, "Wrong ASC control")
    v, tri, xf = (state["sg"][k] for k in ("verts","tris","applied_xf"))
    require(b.Report.hash_mesh_bytes(v.astype(np.float32).tobytes(), tri.astype(np.int32).tobytes())
            == row["mesh_hash"] == control["mesh"], "Mesh hash mismatch")
    item = p0.item_for(b, entry, folder / name / "converted", row)
    locked = p0.item_for(b, entry, RUNS / p0.BASE / "converted", row)
    require(p0.blocks(b, item, row) == p0.blocks(b, locked, row), "OSD block mismatch")
    args = row["sliderset"], name, len(v), xf, None
    disk = load_fields(probe.Converter, b, item["conv_osp"], *args)
    orig = load_fields(probe.Converter, b, entry["orig_osp"], *args)
    stress = state["stress"]
    needed = {k for p in stress for k in p["weights"]}
    require(b._hash_deltas({k:d for k,d in disk.items() if k in needed}) ==
            row["delta_hash"] == control["delta"], "C4b hash mismatch")
    scoring_tris = (queen_triangles(b,item,state["reference"]) if name == "QueenMarika_Dress"
                    else state["reference"]["base_tri_arr"])
    return SimpleNamespace(scoring_tris=scoring_tris, name=name, state=state, control=control, row=row, pack=pack, v=v, tri=tri,
                           disk=disk, orig=orig, panel=strap.guards(b,stress), xf=xf, needed=needed)


def score_panel(probe, case, fields, panel, expected):
    """Same serialized posed vertex arithmetic, thresholds and union contact as Bench."""
    m = probe.Metrics
    stack = probe.MorphEngine.stack_weighted_deltas
    ref = SimpleNamespace(**case.state["reference"])
    base = ref.base_verts
    cfg = case.control["scoring"].copy()
    rest = m.prepare_body_surface(base, case.scoring_tris, ref.base_normals)
    oracle = m.build_rest_oracle(case.v, case.tri, rest, eps_rest=cfg.pop("eps_rest"))
    seams = m._coincident_seam_pairs(case.v.astype(float))
    contact = np.zeros(len(case.v), dtype=bool)
    scores = {}
    for pose in panel:
        key, w = pose["pose_key"], pose["weights"]
        surf = m.prepare_body_surface(base + stack(ref.body_eval_deltas, w, base), case.scoring_tris)
        sc = m.score_shape_pose(case.v, case.v + stack(fields,w,case.v), case.tri, surf, oracle,
                                rest_body_surf=rest, orig_posed_verts=case.v + stack(case.orig,w,case.v),
                                pose_key=expected[key]["pose_key"], seam_pairs=seams, **cfg)
        contact |= sc.contact_mask
        scores[key] = sc
    precision = dict(area_contact=4, pen_area_confirmed=4, pen_max=4, worst_edge_stretch=2,
                     spike_max_dev=3, normal_spread=1)
    result = {}
    for key, sc in scores.items():
        sc.n_contact = int(contact.sum())
        sc.area_contact = float(oracle["v_areas"][contact].sum())
        result[key] = {k:round(getattr(sc,k),precision[k]) if k in precision else getattr(sc,k)
                       for k in expected[key]}
    return result


def verify_scores(expected, actual):
    for key, row in expected.items():
        diff = {k:(v, actual[key][k]) for k,v in row.items() if actual[key][k] != v}
        require(not diff, f"Score mismatch {key}: {diff}")


def run_case(name, path, p1b=False):
    sys.path.insert(0, str(ROOT))
    import ws5_cached
    import ws5_upstream
    import ws5_native_context as native
    import ActiveSetClear as asc
    import ws5_p0 as p0
    probe = ws5_cached.load_probe()
    case = load_case(probe, name)
    morph, b = probe.MorphEngine, probe.Bench
    state = case.state
    stack = morph.stack_weighted_deltas
    schedule = asc.build_guard_schedule(state["stress"])
    fast = {p["pose_key"]:p for p in case.row["per_pose"]}
    fast_panel = [dict(pose_key=p["name"]+"@1",weights=p["weights"]) for p in state["stress"]]
    baseline = case.control["guards"]
    start = time.perf_counter()
    live, stats = ws5_upstream.replay_clearance(probe.Converter, copy.deepcopy(state), stack,
                                               asc.apply_active_set_clear)
    for k,v in case.control["live"].items():
        if k != "seconds":
            require(stats[k] == v, f"Control solver mismatch {k}")
    editable = state["editable"]
    blocked = asc.tier3_sliders(state["stress"])
    protected = (state["fields"].keys()-editable) | blocked
    p0.check_fields(state["fields"], live, live, protected)
    _, audit = native.reconcile(state["fields"], live, case.disk, editable, schedule, case.v)
    require(not audit["editable_parity_failures"], str(audit["editable_parity_failures"])[:300])
    print(name, "solver verified", flush=True)
    verify_scores(baseline, score_panel(probe, case, case.disk, case.panel, baseline))
    verify_scores(fast, score_panel(probe, case, case.disk, fast_panel, fast))
    report = dict(reference_triangles=len(state["reference"]["base_tri_arr"]),
                  scoring_triangles=len(case.scoring_tris), scoring=case.control["scoring"],
                  name=name, baseline=baseline, fast=fast, reconciliation=audit, control_stats=stats,
                  verified=True, control_seconds=time.perf_counter()-start)
    p0.save(path / (name+".control.json"), report)
    print(name, "control verified", flush=True)
    other = copy.deepcopy(state)
    if p1b:
        import ws5_p1b as trial
        guard = trial.Guard(probe, other, case.scoring_tris, case.control["scoring"])
        solve, augmented, extra = trial.shadow(asc, guard), stack, []
    else:
        solve = asc.apply_active_set_clear
        augmented, extra = context_stack(stack, other["fields"], case.disk, editable)
    candidate, trial_stats = ws5_upstream.replay_clearance(probe.Converter, other, augmented, solve)
    p0.check_fields(state["fields"], candidate, candidate, protected)
    decoded, writes = native.materialize(candidate, state["fields"], live, case.disk, editable, blocked,
                                         case.xf, morph, retained_authored=case.orig)
    require(not writes["tier3_changes_suppressed"], "Attempted Tier 3 write")
    require(decoded.keys() == case.disk.keys(), "Disk keys changed")
    for k in decoded.keys() - (editable - blocked):
        require(p0.identical(decoded[k],case.disk[k]), f"Protected block changed: {k}")
    require(set(extra).isdisjoint(writes["changed_sliders"]), "Fixed field write")
    report.update(missing=extra, trial_stats=trial_stats, writes=writes,
                  fixed_verified=len(decoded.keys() - (editable - blocked)),
                  eligible=sorted(editable - blocked))
    print(name, "candidate fields", len(writes["changed_sliders"]), flush=True)
    if writes["changed_sliders"]:
        after = score_panel(probe, case, decoded, case.panel, baseline)
        fast_after = score_panel(probe, case, decoded, fast_panel, fast)
    else:
        after, fast_after = baseline, fast
    if p1b:
        pre, _ = native.materialize(state["fields"], state["fields"], live, case.disk, editable,
                                    blocked, case.xf, morph, retained_authored=case.orig)
        report.update(guard=guard.summary(trial_stats),
                      repairs=trial.evaluate(probe, case, pre, decoded, after))
    names, caps = b._pack_temp_settings(case.pack)
    record = dict(case.row, per_pose=list(fast_after.values()), n_contact=next(iter(fast_after.values()))["n_contact"])
    verdict = b.Report.classify_change_detailed(case.row, record, temp_names=names, temp_caps=caps)
    report.update(after=after, fast_after=fast_after, status=verdict["status"],
                  regression=verdict["is_regression"], seconds=time.perf_counter()-start)
    p0.save(path / (name+".json"), report)
    return verdict["status"]


def worker(name, path, p1b=False):
    with (path / (name+".log")).open("w",encoding="utf8") as stream, redirect_stdout(stream):
        return run_case(name,path,p1b)


def main(p1b=False):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from datetime import datetime
    import ws5_p0 as p0
    prefix = "ws5_cached_p1b_" if p1b else "ws5_cached_p1a_"
    path = RUNS / datetime.now().strftime(prefix+"%Y%m%d_%H%M%S_%f")
    path.mkdir()
    print(path, flush=True)
    import ws5_replay_cache as cache
    summary = dict(control=P0, complete=False, results={}, errors={}, tool=cache.digest(__file__),
                   mode="cached active, sparse float32 OSD simulation, no native writes")
    if p1b:
        summary["p1b"] = cache.digest(ROOT / "tools" / "ws5_p1b.py")
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs = {pool.submit(worker, name, path, p1b):name for _, name in p0.TARGETS}
        for job in as_completed(jobs):
            name = jobs[job]
            try:
                summary["results"][name] = job.result()
                print(name, job.result(), flush=True)
            except Exception as exc:
                import traceback
                summary["errors"][name] = traceback.format_exc()
                print(name, str(exc)[:250], flush=True)
            p0.save(path/"screening.json",summary)
    summary["complete"] = not summary["errors"] and len(summary["results"]) == 5
    if summary["complete"]:
        for name, status in list(summary["results"].items()):
            r = p0.read(path / (name+".json"))
            require(r["verified"] and len(r["after"]) == 27, "Incomplete shape")
            delta = {m:sum(r["after"][k][m]-v[m] for k,v in r["baseline"].items())
                     for m in ("pen_confirmed","body_poke","float_n","spike_verts","fold_tris","crush","smear","pen_tris")}
            summary["results"][name] = dict(fast=status, regression=r["regression"], guard_deltas=delta)
    p0.save(path/"screening.json",summary)
    require(summary["complete"], "Inspect screening.json")


if __name__ == "__main__":
    main()

