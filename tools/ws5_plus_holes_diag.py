"""Read-only vertex-level diagnostic for stubborn PlusOnBaphomet holes.

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Preserves all prior shadow scripts untouched. Replays H9b (verifying bitwise
parity), int_s, bl_50, dir_m, and dir_m_nofth (dir_m with STRESS_FEATHER_ITERS=0)
and evaluates exact Metrics.query_signed_distance on PlusOnBaphometExact@1
(falling back to PlusOnBaphomet@1) alongside completed pre-stress and H9b disk.

Also captures read-only pushout-stage flags from the exact dir_m call matching
the evaluated PlusOnBaphomet body surface so we can tell immediately whether
buried vertices come from:
  - pre-stress / H9b (already buried before dir_m)
  - ~can_push (locked / unweighted / zapped)
  - knot_mask / ribbon_mask
  - in_cleav_box / in_cleav_corridor
  - feather_drop (post-loop feather_incl shrank push > 0.15u)
  - max_push ceiling
  - not_adj (never touched by pushout in the Plus call)
"""
import argparse
import copy
import inspect
import io
import json
import textwrap
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import numpy as np

import ws5_clearance_restore_screen as restore_screen
import ws5_native_context as context
import ws5_pass_a_screen as base
import ws5_quality_review as quality
import ws5_upstream


OLD_FEATHER_CALL = (
    "            total_push = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)"
)
NEW_FEATHER_TRACE_CALL = (
    "            _ws5_pre_fth = np.linalg.norm(total_push, axis=1).copy()\n"
    "            total_push = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "            _ws5_post_fth = np.linalg.norm(total_push, axis=1).copy()"
)
OLD_RETURN = "    return total_push, int(np.sum(adjusted_mask))"
NEW_RETURN_TRACE = (
    "    _ws5_rec = getattr(self, '_ws5_diag_calls', None)\n"
    "    if _ws5_rec is not None:\n"
    "        _ws5_rec.append(dict(\n"
    "            body_verts=morphed_body.copy(),\n"
    "            can_push=can_push.copy(),\n"
    "            v_can_push=v_can_push.copy(),\n"
    "            adjusted_mask=adjusted_mask.copy(),\n"
    "            knot_mask=knot_mask.copy() if knot_mask is not None else None,\n"
    "            ribbon_mask=ribbon_mask.copy() if ribbon_mask is not None else None,\n"
    "            in_cleav_box=in_cleav_box.copy(),\n"
    "            in_cleav_corridor=in_cleav_corridor.copy() if 'in_cleav_corridor' in locals() else None,\n"
    "            local_disp=local_disp.copy(),\n"
    "            max_push=float(max_push),\n"
    "            total_push_mag=np.linalg.norm(total_push, axis=1).copy(),\n"
    "            pre_fth_mag=locals().get('_ws5_pre_fth'),\n"
    "            post_fth_mag=locals().get('_ws5_post_fth'),\n"
    "            cnts=(cnt_a, cnt_b, cnt_t, cnt_c, cnt_d),\n"
    "        ))\n"
    "    return total_push, int(np.sum(adjusted_mask))"
)


def _build_traced_dir_m(morph, stats, records):
    source = textwrap.dedent(inspect.getsource(morph.MorphConformEngine._compute_pushout_vector))
    repls = (
        (restore_screen.OLD_RESTORE_ASSIGN, restore_screen.NEW_DIR_M_ASSIGN),
        (restore_screen.OLD_FEATHER, restore_screen.NEW_FEATHER_INCL),
        (OLD_FEATHER_CALL, NEW_FEATHER_TRACE_CALL),
        (OLD_RETURN, NEW_RETURN_TRACE),
    )
    for old, new in repls:
        hits = source.count(old)
        if hits != 1:
            raise ValueError(f"Expected 1 hit for traced dir_m, found {hits}: {old.splitlines()[0]}")
        source = source.replace(old, new, 1)
    namespace = {}
    exec(compile(source, "<ws5_plus_holes_diag:dir_m>", "exec"), vars(morph), namespace)
    inner = namespace["_compute_pushout_vector"]

    def counted(self, *args, **kwargs):
        stats["calls"] += 1
        self._ws5_diag_calls = records
        try:
            return inner(self, *args, **kwargs)
        finally:
            self._ws5_diag_calls = None

    return counted


def _replay_traced_dir_m(converter, morph, state, *, no_feather=False):
    capture = state["capture"]
    engine = base.make_engine(morph, state)
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}
    editable = set(capture["editable"])
    stats = dict(calls=0)
    records = []
    cfg = dict(restore_screen.INT_S_CONFIG)
    if no_feather:
        cfg["STRESS_FEATHER_ITERS"] = 0

    with redirect_stdout(io.StringIO()), ExitStack() as stack:
        fn = _build_traced_dir_m(morph, stats, records)
        stack.enter_context(patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=fn))
        for attr, val in cfg.items():
            stack.enter_context(patch.object(morph, attr, val))
        stack.enter_context(patch.object(converter, "ENABLE_COARSE_STRETCH_FIX", True))
        out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])

    if stats["calls"] == 0:
        raise RuntimeError("Traced dir_m intercepted 0 pushout calls")
    return out, stats, records


def _pick_pose(guards, preferred=("PlusOnBaphometExact@1", "PlusOnBaphomet@1")):
    by_key = {g["pose_key"]: g for g in guards}
    for key in preferred:
        if key in by_key:
            return by_key[key]
    for g in guards:
        if "plusonbaphomet" in g["pose_key"].lower():
            return g
    raise ValueError(f"No PlusOnBaphomet pose in guards: {sorted(by_key)}")


def _summarize_buried(label, sd_res, base_verts):
    sd = sd_res["signed_dist"]
    conf = sd_res["confirmed"]
    buried = sd < -0.05
    n_bur = int(buried.sum())
    n_conf = int(conf.sum())
    max_d = float(-sd.min()) if len(sd) else 0.0
    mean_d = float((-sd[buried]).mean()) if n_bur else 0.0
    if n_bur:
        pts = base_verts[buried]
        c_xyz = [round(float(v), 2) for v in pts.mean(axis=0)]
        ax_span = [round(float(np.abs(pts[:, 0]).min()), 2), round(float(np.abs(pts[:, 0]).max()), 2)]
        z_span = [round(float(pts[:, 2].min()), 2), round(float(pts[:, 2].max()), 2)]
    else:
        c_xyz = ax_span = z_span = None
    return dict(
        arm=label,
        buried_005=n_bur,
        confirmed=n_conf,
        max_depth=round(max_d, 4),
        mean_depth=round(mean_d, 4),
        centroid_xyz=c_xyz,
        abs_x_range=ax_span,
        z_range=z_span,
    )


def _match_call(records, body_verts):
    best_idx = None
    best_err = float("inf")
    for i, rec in enumerate(records):
        bv = rec["body_verts"]
        if bv is None or bv.shape != body_verts.shape:
            continue
        err = float(np.linalg.norm(bv - body_verts, axis=1).mean())
        if err < best_err:
            best_err = err
            best_idx = i
    if best_idx is None:
        return None, None, None
    return best_idx, best_err, records[best_idx]


def run_capture(folder, verify_zaps, archived_selection):
    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} had no reproducible replay")
    converter, morph, metrics = probe.Converter, probe.MorphEngine, probe.Metrics
    capture, cloth = state["capture"], state["cloth"]
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])

    control_replayed, _ = restore_screen.replay_arm(converter, morph, state, mode=None)
    ws5_upstream.require_parity(control_replayed, capture["legacy"])

    pose = _pick_pose(capture["guards"])
    pose_key, weights = pose["pose_key"], pose["weights"]
    base_verts = cloth["v"]
    body = probe.ws5_native_context.native_ref(state["parts"])
    stack = morph.stack_weighted_deltas
    body_verts = body.base_verts + stack(body.body_eval_deltas, weights, body.base_verts)
    surface = metrics.prepare_body_surface(body_verts, body.base_tri_arr)

    def materialize_arm(replayed):
        final, changes = context.materialize(
            replayed,
            capture["fields"],
            capture["legacy"],
            cloth["fields"],
            editable,
            blocked,
            cloth["xf"],
            morph,
            retained_authored=state["retained_authored"],
        )
        return final, changes

    arms = {}
    pre_fields = {k: state["completed_pre"].get(k, v) for k, v in cloth["fields"].items()}
    arms["pre"] = (pre_fields, [])
    arms["h9b"] = (cloth["fields"], [])

    int_rep, _ = restore_screen.replay_arm(converter, morph, state, mode="int_s")
    int_f, int_chg = materialize_arm(int_rep)
    arms["int_s"] = (int_f, sorted(int_chg["tier3_changes_suppressed"]))

    bl_rep, _ = restore_screen.replay_arm(converter, morph, state, mode="bl_50")
    bl_f, bl_chg = materialize_arm(bl_rep)
    arms["bl_50"] = (bl_f, sorted(bl_chg["tier3_changes_suppressed"]))

    dm_rep, dm_stats, dm_records = _replay_traced_dir_m(converter, morph, state, no_feather=False)
    dm_f, dm_chg = materialize_arm(dm_rep)
    arms["dir_m"] = (dm_f, sorted(dm_chg["tier3_changes_suppressed"]))

    nf_rep, _, _ = _replay_traced_dir_m(converter, morph, state, no_feather=True)
    nf_f, nf_chg = materialize_arm(nf_rep)
    arms["nofth"] = (nf_f, sorted(nf_chg["tier3_changes_suppressed"]))

    sd_by_arm = {}
    posed_by_arm = {}
    summaries = []
    for name, (fields, _) in arms.items():
        posed = base_verts + stack(fields, weights, base_verts)
        posed_by_arm[name] = posed
        sd_by_arm[name] = metrics.query_signed_distance(posed, surface)
        summaries.append(_summarize_buried(name, sd_by_arm[name], base_verts))

    dm_sd = sd_by_arm["dir_m"]["signed_dist"]
    dm_conf = sd_by_arm["dir_m"]["confirmed"]
    bur = dm_sd < -0.05
    bur_idx = np.where(bur)[0]

    call_idx, call_err, rec = _match_call(dm_records, body_verts)
    pre_bur = sd_by_arm["pre"]["signed_dist"] < -0.05
    h9b_bur = sd_by_arm["h9b"]["signed_dist"] < -0.05
    nf_bur = sd_by_arm["nofth"]["signed_dist"] < -0.05

    buckets = dict(
        dir_m_buried_005=int(bur.sum()),
        dir_m_confirmed=int(dm_conf.sum()),
        in_pre=int((bur & pre_bur).sum()),
        in_h9b=int((bur & h9b_bur).sum()),
        in_nofth=int((bur & nf_bur).sum()),
        dir_m_only_vs_h9b=int((bur & ~h9b_bur).sum()),
    )
    if rec is not None:
        can_push = rec["can_push"]
        v_can_push = rec["v_can_push"]
        adj = rec["adjusted_mask"]
        knot = rec["knot_mask"] if rec["knot_mask"] is not None else np.zeros(len(bur), dtype=bool)
        ribbon = rec["ribbon_mask"] if rec["ribbon_mask"] is not None else np.zeros(len(bur), dtype=bool)
        cleav_box = rec["in_cleav_box"]
        cleav_cor = rec["in_cleav_corridor"] if rec["in_cleav_corridor"] is not None else np.zeros(len(bur), dtype=bool)
        fth_drop = np.zeros(len(bur), dtype=bool)
        if rec["pre_fth_mag"] is not None and rec["post_fth_mag"] is not None:
            fth_drop = (rec["pre_fth_mag"] - rec["post_fth_mag"]) > 0.15
        max_hit = rec["total_push_mag"] >= (rec["max_push"] - 0.05)
        buckets.update(
            cant_push=int((bur & ~can_push).sum()),
            v_cant_push=int((bur & ~v_can_push).sum()),
            not_adj=int((bur & ~adj).sum()),
            knot=int((bur & knot).sum()),
            ribbon=int((bur & ribbon).sum()),
            cleav_box=int((bur & cleav_box).sum()),
            cleav_cor=int((bur & cleav_cor).sum()),
            fth_drop=int((bur & fth_drop).sum()),
            max_push_hit=int((bur & max_hit).sum()),
        )
    else:
        can_push = v_can_push = adj = knot = ribbon = cleav_box = cleav_cor = fth_drop = max_hit = None

    order = bur_idx[np.argsort(dm_sd[bur_idx])][:8]
    top_verts = []
    for vi in order:
        vi = int(vi)
        flags = []
        if pre_bur[vi]:
            flags.append("P")
        if h9b_bur[vi]:
            flags.append("H")
        if rec is not None:
            if not can_push[vi]:
                flags.append("L")
            elif not v_can_push[vi]:
                flags.append("vL")
            if not adj[vi]:
                flags.append("nA")
            if knot[vi]:
                flags.append("K")
            if ribbon[vi]:
                flags.append("R")
            if cleav_box[vi]:
                flags.append("CB")
            if cleav_cor[vi]:
                flags.append("CC")
            if fth_drop[vi]:
                flags.append("F")
            if max_hit[vi]:
                flags.append("MP")
        top_verts.append(
            dict(
                vid=vi,
                xyz=[round(float(v), 2) for v in base_verts[vi]],
                depth_pre=round(float(-sd_by_arm["pre"]["signed_dist"][vi]), 3),
                depth_h9b=round(float(-sd_by_arm["h9b"]["signed_dist"][vi]), 3),
                depth_int_s=round(float(-sd_by_arm["int_s"]["signed_dist"][vi]), 3),
                depth_dir_m=round(float(-dm_sd[vi]), 3),
                depth_nofth=round(float(-sd_by_arm["nofth"]["signed_dist"][vi]), 3),
                push_mag=round(float(rec["total_push_mag"][vi]), 3) if rec is not None else None,
                flags="".join(flags) or "-",
            )
        )

    return dict(
        capture=folder.name,
        shape=identity["target"]["shape"],
        pose_key=pose_key,
        selection="archived" if archived_selection else "verify_zaps",
        zaps=zaps,
        matched_call=call_idx,
        matched_call_err=round(call_err, 5) if call_err is not None else None,
        total_dir_m_calls=dm_stats["calls"],
        matched_call_cnts=list(rec["cnts"]) if rec is not None else None,
        tier3_suppressed_dir_m=arms["dir_m"][1],
        arms=summaries,
        dir_m_buckets=buckets,
        top_buried=top_verts,
        seconds=round(perf_counter() - started, 3),
    )


def print_report(result):
    print(f"{result['shape']} | {result['pose_key']} | call={result['matched_call']}/{result['total_dir_m_calls']} (err={result['matched_call_err']}) | t3_supp={len(result['tier3_suppressed_dir_m'])}")
    print(f"{'Arm':>6} | {'Bur>.05':>7} {'Conf':>5} {'MaxD':>6} {'MeanD':>6} | {'|X| range':>13} {'Z range':>13}")
    print("-" * 74)
    for row in result["arms"]:
        xr = f"{row['abs_x_range'][0]:.1f}-{row['abs_x_range'][1]:.1f}" if row["abs_x_range"] else "-"
        zr = f"{row['z_range'][0]:.1f}-{row['z_range'][1]:.1f}" if row["z_range"] else "-"
        print(
            f"{row['arm']:>6} | {row['buried_005']:7d} {row['confirmed']:5d} "
            f"{row['max_depth']:6.3f} {row['mean_depth']:6.3f} | {xr:>13} {zr:>13}"
        )
    b = result["dir_m_buckets"]
    print("Buckets:", " ".join(f"{k}={v}" for k, v in b.items()))
    print(f"{'vid':>5} {'x,y,z':>17} | {'pre':>5} {'h9b':>5} {'int_s':>5} {'dir_m':>5} {'nofth':>5} {'pmag':>5} | flags")
    for v in result["top_buried"]:
        xyz = f"{v['xyz'][0]:.1f},{v['xyz'][1]:.1f},{v['xyz'][2]:.1f}"
        pm = f"{v['push_mag']:.2f}" if v["push_mag"] is not None else "-"
        print(
            f"{v['vid']:5d} {xyz:>17} | {v['depth_pre']:5.2f} {v['depth_h9b']:5.2f} "
            f"{v['depth_int_s']:5.2f} {v['depth_dir_m']:5.2f} {v['depth_nofth']:5.2f} {pm:>5} | {v['flags']}"
        )
    print(f"Flags: P=pre H=h9b L=~can_push vL=~v_can_push nA=not_adj K=knot R=ribbon CB=cleav_box CC=cleav_cor F=fth_drop MP=max_push | sec={result['seconds']:.1f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--archived-selection",
        action="store_true",
        help="Use the capture's archived zap selection instead of verifying BuildSelection.xml",
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Choose a fresh output path; already exists: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = run_capture(
        args.capture,
        verify_zaps=not args.archived_selection,
        archived_selection=args.archived_selection,
    )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print_report(result)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
