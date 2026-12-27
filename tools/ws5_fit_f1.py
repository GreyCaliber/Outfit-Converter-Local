"""F1 offline replay of the two B3 captures. No NIF DLL or mod writes."""

import argparse
import sys
import copy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "bench")]

from tools.ws5_p0 import read, save, require  # noqa: E402

RUNS = ROOT / ".dv_bench" / "runs"
B1 = RUNS / "ws5_path_b_20261227_063506_235_p32856"
B3 = RUNS / "ws5_path_b3_20261227_071254_544_p35660"
TARGETS = {"steel": "Breastplate (Bouncy)", "nordic": "T3"}


def capture(tag, probe):
    import ws5_replay_cache as cache
    import ws5_p1a as p1
    from ws5_matched_pose_diag import _load_orig_fields_for_target as load

    c, m = probe.Converter, probe.MorphEngine
    report = read(B1 / "screening.json")
    name = TARGETS[tag]
    (row,) = [
        r for r in read(B1 / "C4b" / "scorecard.json")["records"] if r["shape"] == name
    ]
    key = row["key"]
    require(
        not report["trials"][key]["transformed"], "Requires captured identity shape"
    )
    (folder,) = [
        f.parent
        for f in (B1 / "shapes").glob("*/context.json")
        if read(f)["key"] == key
    ]
    with np.load(folder / "context.npz") as data:
        v, tri = data["v"], data["tri"]
        require(data["active"].all(), "Cloth zap")
        orig = {k[9:]: data[k] for k in data.files if k.startswith("original_")}
        body, eligible = data["body"], data["eligible"]
    _, state = cache.read_bundle(RUNS / p1.P0 / TARGETS["steel"] / "pre_asc")
    ref = SimpleNamespace(**state["reference"])
    ref.base_tree = cKDTree(ref.base_verts)
    ref.base_tri_tree = cKDTree(ref.base_tri_centers, balanced_tree=False)
    engine = c.MorphConformEngine(ref, **state["options"])
    (osp,) = (B3 / "pre").rglob(row["osp"])
    disk = load(c, probe.Bench, osp, row["sliderset"], name, len(v), None, None)
    # These two saved SSE skin partitions use 40-byte vertices and packed normals.
    # Require the entire position stream, not a single matching anchor.
    (nif,) = (B3 / "pre").rglob(
        "*" + ("Steel" if tag == "steel" else "Nordic") + "*.nif"
    )
    raw = nif.read_bytes()
    offset = raw.index(v[0].tobytes())
    records = np.frombuffer(raw, np.uint8, count=len(v) * 40, offset=offset).reshape(
        -1, 40
    )
    require(np.array_equal(records[:, :12].copy().view("<f4"), v), "Wrong partition")
    normals = records[:, 20:23].astype(np.float32) / 127.5 - 1
    _, normals, _, _ = m.extract_shape_data(
        SimpleNamespace(verts=v, normals=normals, tris=tri)
    )
    if tag == "steel":
        require(
            np.array_equal(normals, state["sg"]["normals"]), "Packed normal mismatch"
        )
    sg = c.ShapeGeom(
        v,
        normals,
        tri,
        c.build_mesh_topology(v, normals, tri),
        engine.compute_armor_binding(v, normals, tri),
        False,
        None,
    )
    stress = state["stress"]
    fields, editable = {}, set()
    for k in c.compute_needed_sliders(engine, stress, True):
        if k in ref.slider_deltas and (
            k not in orig
            or (c.PATCH_EXISTING_SLIDERS and c.should_upgrade_existing_slider(k))
        ):
            fields[k] = engine.conform_single_slider_delta(
                v,
                normals,
                tri,
                sg.topo,
                sg.binding,
                k,
                existing_delta=orig.get(k),
                is_body=False,
            )
            if k not in orig and np.max(abs(fields[k])) <= 1e-5:
                del fields[k]
                continue
            editable.add(k)
        elif k in orig:
            fields[k] = orig[k].copy()
    for k in sorted(editable):
        d, changed = c.limit_delta_stretch(
            v, sg.topo, fields[k], c.STRETCH_LIMIT_RATIO, binding=sg.binding
        )
        if changed:
            fields[k] = d
    return SimpleNamespace(
        tag=tag,
        probe=probe,
        c=c,
        m=m,
        engine=engine,
        sg=sg,
        key=key,
        fields=fields,
        editable=editable,
        stress=stress,
        disk=disk,
        orig=orig,
        v=v,
        tri=tri,
        body=body,
        eligible=eligible,
        report=report,
        folder=folder,
        reference=state["reference"],
        cfg=read(RUNS / p1.P0 / "screening.json")["controls"][TARGETS["steel"]][
            "scoring"
        ],
    )


def replay(case, baseline=None, indirect=None):
    import ws5_upstream as upstream
    from tools import ws5_l7

    a = case
    out = upstream.replay(a.c, a.engine, a.sg, a.fields, a.editable, a.stress)
    if baseline is not None:
        import ActiveSetClear as asc

        # Other stress rounds and the stretch limiter can propagate to Tier 3.
        # Only carry the trial's permitted fields over the Stage 5 boundary.
        for k in sorted(asc.tier3_sliders(a.stress) & out.keys()):
            if not np.array_equal(out[k], baseline[k]):
                indirect.append(k)
                out[k] = baseline[k].copy()
    decoded = ws5_l7.pre_fields(out, a.editable, a.disk, None, a.m, a.orig)
    poses = ws5_l7.positions(a.v, decoded, a.m.stack_weighted_deltas, a.report["panel"])
    return out, decoded, poses


def soften(before, after, normal, slack, eligible):
    """Remove at most half of extra outward feathering, ramping over 0.5u of slack."""
    gain = np.einsum("ij,ij->i", after - before, normal)
    amount = np.where(
        eligible, np.maximum(gain, 0) * 0.5 * np.clip(slack / 0.5, 0, 1), 0
    )
    return (after - amount[:, None] * normal).astype(after.dtype), amount


def trial(case, log, raw, indirect):
    m = case.m
    smooth = m.smooth_deltas_cohesive
    push = m.MorphConformEngine._compute_pushout_vector.__code__
    calibrate = m.MorphConformEngine.calibrate_stacked_stress_pose.__code__

    def wrapped(deltas, topo, **kw):
        result = smooth(deltas, topo, **kw)
        caller = sys._getframe(1)
        if caller.f_code is not push or caller.f_back.f_code is not calibrate:
            return result
        if caller.f_back.f_locals["pose_key"] not in (
            "BustierXL",
            "WinterOnBustier",
            "PlusOnBaphomet",
        ):
            return result
        ctx = caller.f_locals
        if "feather_ring" not in ctx or kw.get("mask") is not ctx["feather_ring"]:
            return result
        n = ctx["bound_norms"]
        slack = (
            np.einsum("ij,ij->i", ctx["morphed_armor"] + deltas - ctx["bound_pts"], n)
            - ctx["req_clear"]
        )
        eligible = kw["mask"] & ctx["v_can_push"] & ~ctx["norm_inverted"]
        adjusted, amount = soften(deltas, result, n, slack, eligible)
        log.append(
            dict(
                pose=caller.f_back.f_locals["pose_key"],
                changed=int(np.count_nonzero(amount)),
                max=float(amount.max()),
                total=float(amount.sum()),
            )
        )
        return adjusted

    with patch.object(m, "smooth_deltas_cohesive", wrapped):
        return replay(case, raw, indirect)


def l7(a, raw, judge):
    from tools import ws5_l7

    candidate, info, aux = ws5_l7.apply(
        a.engine,
        copy.deepcopy(a.sg),
        raw,
        a.editable,
        a.stress,
        a.m.stack_weighted_deltas,
        judge=judge,
        panel=a.report["panel"],
        fixed=a.disk,
        authored=a.orig,
        morph=a.m,
    )
    require(
        info["solver_failed"] == info["new_confirmed_vs_pre"] == 0, "L7 safety failure"
    )
    return aux.actual, info


def score(a, judge, poses, cfg, ref_xyz, ids, expected=None):
    m, stack = a.probe.Metrics, a.m.stack_weighted_deltas
    rows, flags = [], []
    oracle = m.build_rest_oracle(
        a.v.astype(float), a.tri, judge.rest, eps_rest=cfg["eps_rest"]
    )
    oracle["vert_ok"] = a.eligible
    seams = m._coincident_seam_pairs(a.v.astype(float))
    params = {k: v for k, v in cfg.items() if k != "eps_rest"}
    contact = np.zeros(len(a.v), bool)
    focus = "WinterOnBustierExact@1" if a.tag == "steel" else "BustierXL@0.6"
    for i, p in enumerate(a.report["panel"]):
        key, w = p["pose_key"], p["weights"]
        surf = judge.surface(w)
        sc = m.score_shape_pose(
            a.v,
            poses[i],
            a.tri,
            surf,
            oracle,
            rest_body_surf=judge.rest,
            orig_posed_verts=a.v + stack(a.orig, w, a.v),
            pose_key=key + "@1",
            seam_pairs=seams,
            **params,
        )
        contact |= sc.contact_mask
        rows.append(sc)
        labels, sd = judge.classify(poses[i], surf, slice(None))
        spike = m.compute_spikes(a.v.astype(float), poses[i].astype(float), tris=a.tri)[
            "spike_mask"
        ]
        floating = (
            a.eligible
            & (oracle["rest_dist"] <= cfg["contact_r"])
            & (sd - oracle["rest_signed"] > cfg["float_margin"])
        )
        flags.append(np.stack([floating, labels == "confirmed", spike]))
        require(
            [int(f.sum()) for f in flags[-1]]
            == [sc.float_n, sc.pen_confirmed, sc.spike_verts],
            "Witness mismatch",
        )
        if key == focus:
            diff = sd - judge.classify(ref_xyz[i], surf, slice(None))[1]
            gap = dict(
                mean_top5=float(diff[ids].mean()),
                p95=float(np.percentile(diff, 95)),
                pose=key,
            )
    precision = dict(
        area_contact=4,
        pen_area_confirmed=4,
        pen_max=4,
        worst_edge_stretch=2,
        spike_max_dev=3,
        normal_spread=1,
    )
    from tools.ws5_path_b_ab import totals

    out = []
    for i, sc in enumerate(rows):
        sc.n_contact = int(contact.sum())
        sc.area_contact = float(oracle["v_areas"][contact].sum())
        row = {
            k: round(getattr(sc, k), precision[k]) if k in precision else getattr(sc, k)
            for k in a.template[i]
        }
        if expected is not None:
            diff = {k: (v, row[k]) for k, v in expected[i].items() if row[k] != v}
            require(not diff, f"Judge parity {sc.pose_key} {diff}")
        out.append(row)
    return dict(
        guards27=totals(out), sweep22=totals(out[:22]), focus=gap, poses=out
    ), np.stack(flags)


def compare(before, after, old, new):
    delta = {
        mode: {k: after[mode][k] - v for k, v in before[mode].items()}
        for mode in ("guards27", "sweep22")
    }
    delta["witnesses"] = {
        k: dict(
            new=int(np.sum(new[:, i] & ~old[:, i])),
            removed=int(np.sum(old[:, i] & ~new[:, i])),
        )
        for i, k in enumerate(("float", "confirmed", "spike"))
    }
    delta["per_pose"] = {
        b["pose_key"]: {k: c[k] - b[k] for k in before["guards27"]}
        for b, c in zip(before["poses"], after["poses"])
    }
    return delta


def run(tag, folder):
    import ws5_cached

    probe = ws5_cached.load_probe()
    import ws5_p1b
    import ws5_path_b as driver

    a = capture(tag, probe)
    cfg = a.cfg
    judge = ws5_p1b.Guard(
        probe, dict(reference=a.reference, sg=vars(a.sg)), a.body, cfg
    )
    judge.oracle["vert_ok"] = a.eligible
    (a.template,) = [
        row["per_pose"]
        for row in read(B3 / "pre" / "guards.json")
        if row["key"] == a.key
    ]
    ids = read(B3 / "screening.json")["arms"]["pre"][a.key]["baseline_top5_vertex_ids"]
    h9b = np.load(a.folder / "h9b.npy")
    raw, disk, pre = replay(a)
    require(
        driver.inventory(disk) == driver.inventory(a.disk), "Serialized field mismatch"
    )
    require(
        np.array_equal(pre, np.load(a.folder / "pre_poses.npy")), "Pre pose mismatch"
    )
    control, masks = score(a, judge, pre, cfg, h9b, ids, a.template)
    print("Pre parity", tag, flush=True)
    frozen, stats = l7(a, raw, judge)
    require(
        driver.digest(frozen) == read(a.folder / "expected.json")["poses"],
        "Frozen L7 mismatch",
    )
    base, flags = score(a, judge, frozen, cfg, h9b, ids)
    print("L7 parity", tag, flush=True)
    log = []
    indirect = []
    updated, fields, xyz = trial(a, log, raw, indirect)
    require(log, "No feather calls")
    import ActiveSetClear as asc

    protected = (raw.keys() - a.editable) | asc.tier3_sliders(a.stress)
    changed = {k for k in raw if not np.array_equal(raw[k], updated[k])}
    require(not changed & protected, "Changed protected fields")
    require(
        set(fields) == set(disk)
        and all(
            np.array_equal(fields[k], disk[k])
            for k in disk
            if k not in a.editable or k in protected
        ),
        "Protected decode drift",
    )
    test, test_masks = score(a, judge, xyz, cfg, h9b, ids)
    candidate, info = l7(a, updated, judge)
    final, result_flags = score(a, judge, candidate, cfg, h9b, ids)
    report = dict(
        key=a.key,
        control=control,
        l7=base,
        fit=test,
        fit_l7=final,
        calls=log,
        changed=sorted(changed),
        indirect_tier3_restored=indirect,
        control_stats=stats,
        fit_stats=info,
        pre_delta=compare(control, test, masks, test_masks),
        final_delta=compare(base, final, flags, result_flags),
    )
    save(folder / (tag + ".json"), report)
    print(tag, report["final_delta"]["guards27"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", choices=TARGETS)
    parser.add_argument(
        "output", type=Path, help="A new or partial F1 run under .dv_bench/runs"
    )
    args = parser.parse_args()
    folder = args.output.resolve()
    require(
        folder.parent == RUNS.resolve() and folder.name.startswith("ws5_f1_"),
        "Use a separate F1 run directory",
    )
    folder.mkdir(exist_ok=True)
    require(not (folder / (args.tag + ".json")).exists(), "Existing F1 result")
    run(args.tag, folder)


if __name__ == "__main__":
    main()
