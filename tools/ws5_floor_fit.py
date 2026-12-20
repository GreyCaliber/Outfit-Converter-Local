"""P21e-zext: shared-slider clearance fit against P21d-zext targets.

Tests whether Cloak-main's authored sliders (with only `z_extremity` relaxed
and every `rest_tri_bleed` / protection lock strictly enforced) can reproduce
the P21d-zext posed targets across all 27 guards and clear the giant PlusOn
chest arch. Emits a real round-tripped `.osd` artifact (`p21e_clearance.osd`).

Screening only. Never modifies production files, Judge 1.4, or P18-pipeline.
"""
from collections import Counter
import json

import numpy as np

import ws5_feasibility as feasibility
import ws5_floor_gate as floor_gate
import ws5_replay_cache as cache
import ws5_rim_unlock as rim
import ws5_slider_fit as fit
import ws5_tucked_audit as tucked_audit

TRIAL = "P21e-zext"
WITNESS_TRIAL = "P21f-zext"
MAX_EDGE_STRETCH = 4.0


def run(state, probe, directory, target_report, source_run, source_manifest, *, trial_name=TRIAL):
    evidence = json.loads(target_report.read_bytes())
    if evidence["source_run"] != source_run or evidence["manifest_sha256"] != source_manifest:
        raise ValueError("Target report is from a different capture")
    src_name = next((k for k in evidence["trials"] if k in ("P21d-zext", "P21c-zext")), None)
    if src_name is None:
        raise ValueError("Expected a P21d-zext or P21c-zext target report")
    trial = evidence["trials"][src_name]
    c, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    guards = c["guards"]
    keys = [g["pose_key"] for g in guards]
    npz_path = target_report.parent / trial["target_file"]
    with np.load(npz_path, allow_pickle=False) as stored:
        if set(stored.files) != set(keys):
            raise ValueError("Target archive does not cover all 27 guards")
        targets = np.stack([stored[k] for k in keys]).astype(float)

    morph, m = probe.MorphEngine, probe.Metrics
    stack = morph.stack_weighted_deltas
    v, t, fields = cloth["v"], cloth["t_active"], cloth["fields"]
    if targets.shape != (len(guards), *v.shape) or not np.isfinite(targets).all():
        raise ValueError("Malformed target coordinates")
    names = fit.eligible_fields(state, guards)
    if not names:
        raise ValueError("Fit has no eligible slider fields")

    _, relax_ctx, _, _, lock_audit = rim.relax_pose_context(state, probe, "z_extremity")
    sg, _, samples, rest, oracle, _, _, _, locked, freeze, groups, _ = relax_ctx
    ref = c["ref"]
    ref_surf = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    sub, _ = tucked_audit._submasks(v, t, rest, ref_surf, samples, m, eps=0.05)
    bleed_lock = locked & sub["rest_tri_bleed"] & ~sub["rest_vert"]
    floor_fn, floor_stats = floor_gate.make_floor_checker(bleed_lock, state, probe, rest, oracle, t)

    weights = np.array([[g["weights"].get(n, 0.) for n in names] for g in guards])
    baseline = np.stack([v + stack(fields, g["weights"], v) for g in guards])
    wanted = targets - baseline
    pin = ("BustierXL@0",)
    pinned = [keys.index(k) for k in pin if k in keys]
    surfaces = [
        m.prepare_body_surface(
            body.base_verts + stack(body.body_eval_deltas, g["weights"], body.base_verts),
            body.base_tri_arr,
        )
        for g in guards
    ]

    corrections, rank, fit_diag = fit.fit_clearance(
        weights, wanted, pinned, baseline, targets, samples, surfaces, oracle,
        m, locked, freeze, groups,
    )

    out_dir = directory / trial_name
    out_dir.mkdir(parents=True, exist_ok=True)
    osd_path = out_dir / "p21e_clearance.osd"
    encoded = fit.serialize(fields, corrections, names, state["block_map"], cloth["xf"], morph, osd_path)

    def _eval_encoded(enc):
        eff = np.stack([enc[n].astype(float) - fields[n] for n in names])
        l_err = float(max(
            np.abs(eff[:, locked]).max(initial=0.),
            np.abs(eff[:, freeze, 0]).max(initial=0.),
        ))
        c_err = float(max(
            (np.abs(eff[:, g] - eff[:, g[:1]]).max() for g in groups),
            default=0.,
        ))
        if max(l_err, c_err) > fit.ROUNDTRIP_TOL:
            raise ValueError(f"OSD roundtrip violated locks/coupling: lock={l_err} group={c_err}")
        p_map = {}
        t_base, t_fit = Counter(), Counter()
        f_tot = nf_tot = nft_tot = 0
        p_ws = 0.
        over = {}
        fails = []
        for i, g in enumerate(guards):
            key, w = keys[i], g["weights"]
            posed = v + stack(enc, w, v)
            base = state["scores"][key]["h9b_disk"]
            score = probe.judge_snapshot(sg, posed, surfaces[i], rest, oracle, scoring, key)
            move = np.linalg.norm(posed - baseline[i], axis=1)
            rms = float(np.sqrt(np.mean(move ** 2)))
            peak = float(move.max())
            issues = floor_fn(key, posed, score, base, rms)
            if peak > feasibility.MAX_MOVE + fit.ROUNDTRIP_TOL:
                issues.append("peak_move")
            st = floor_stats[key]
            f_tot += st["floor_hits"]
            nf_tot += st["non_floor_hits"]
            nft_tot += st["non_floor_tri_hits"]
            for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
                t_base[metric] += int(base[metric])
                t_fit[metric] += int(score[metric])
            ws = float(score["worst_edge_stretch"])
            p_ws = max(p_ws, ws)
            if ws > MAX_EDGE_STRETCH:
                over[key] = round(ws, 4)
            if issues:
                fails.append(key)
            p_map[key] = dict(
                baseline=base,
                score=score,
                rms=rms,
                peak=peak,
                target_error_rms=float(np.sqrt(np.mean(np.sum((posed - targets[i]) ** 2, axis=1)))),
                failures=issues,
                floor=st,
            )
        return p_map, l_err, c_err, t_base, t_fit, f_tot, nf_tot, nft_tot, p_ws, over, fails

    (poses, lock_error, coupling_error, totals_base, totals_fit,
     floor_hits_total, non_floor_hits_total, non_floor_tri_hits_total,
     peak_stretch, stretch_over_cap, failing_poses) = _eval_encoded(encoded)

    selected_step = "control"
    witness_summary = {}
    if trial_name == WITNESS_TRIAL:
        focus_key = feasibility.FULL_PLUS
        focus = keys.index(focus_key)
        pin_idx = [keys.index(k) for k in fit.PRESERVE if k in keys]
        direction = fit.witness_direction(weights, pin_idx, focus)
        response = weights @ direction
        current = (weights @ corrections.reshape(len(names), -1)).reshape(wanted.shape)
        trial_move = current.copy()
        best_rank = (
            - (len(poses) - len(failing_poses)),
            totals_fit["spike_verts"],
            non_floor_hits_total + totals_fit["body_poke"],
            non_floor_tri_hits_total,
            totals_fit["fold_tris"],
        )
        for step in range(1, 9):
            shift, hits = fit.witness_shift(
                baseline[focus] + trial_move[focus], surfaces[focus], rest,
                samples, oracle, t, m, scoring,
            )
            shift[locked] = 0.
            shift[freeze, 0] = 0.
            for grp in groups:
                shift[grp] = shift[grp].mean(axis=0)
            proposed = response[:, None, None] * shift
            trial_move += proposed * fit.local_peak_scale(trial_move, proposed, groups)[None, :, None]
            if step not in (1, 2, 4, 8):
                continue
            cand = corrections + direction[:, None, None] * (trial_move[focus] - current[focus])
            cand_osd = out_dir / f"p21f_witness_{step}.osd"
            cand_enc = fit.serialize(fields, cand, names, state["block_map"], cloth["xf"], morph, cand_osd)
            ev = _eval_encoded(cand_enc)
            p_map, l_err, c_err, t_base, t_fit, f_tot, nf_tot, nft_tot, p_ws, over, fails = ev
            plus = p_map[focus_key]["score"]
            passed_s = len(p_map) - len(fails)
            witness_summary[str(step)] = dict(
                active_before=hits,
                passed=passed_s,
                non_floor_v=nf_tot,
                non_floor_tri=nft_tot,
                body_poke=t_fit["body_poke"],
                spike_verts=t_fit["spike_verts"],
                fold_tris=t_fit["fold_tris"],
                plus_conf=plus["pen_confirmed"],
                plus_poke=plus["body_poke"],
            )
            cand_rank = (
                -passed_s,
                t_fit["spike_verts"],
                nf_tot + t_fit["body_poke"],
                nft_tot,
                t_fit["fold_tris"],
            )
            # Prefer steps that keep spikes == 0 and strictly improve clearance/pass count.
            if t_fit["spike_verts"] <= totals_fit["spike_verts"] and cand_rank < best_rank:
                best_rank = cand_rank
                selected_step = f"step_{step}"
                osd_path = cand_osd
                (poses, lock_error, coupling_error, totals_base, totals_fit,
                 floor_hits_total, non_floor_hits_total, non_floor_tri_hits_total,
                 peak_stretch, stretch_over_cap, failing_poses) = ev

    passed = len(poses) - len(failing_poses)
    reason = "shared_fit_pass" if not failing_poses else "shared_fit_partial"
    return dict(
        selected="h9b",
        reason=reason,
        trial=trial_name,
        selected_step=selected_step,
        witness_summary=witness_summary,
        source_target_run=evidence["run"],
        source_target_trial=src_name,
        targets_sha256=cache.digest(npz_path),
        artifact=osd_path.relative_to(directory).as_posix(),
        artifact_sha256=cache.digest(osd_path),
        fields=names,
        pinned=list(pin),
        constrained_rank=rank,
        fit_diagnostics=fit_diag,
        lock_audit=lock_audit,
        bleed_lock_vertices=int(bleed_lock.sum()),
        lock_error=lock_error,
        coupling_error=coupling_error,
        passed_poses=passed,
        scored_poses=len(poses),
        failing_poses=failing_poses,
        floor_hits_total=floor_hits_total,
        non_floor_hits_total=non_floor_hits_total,
        non_floor_tri_hits_total=non_floor_tri_hits_total,
        peak_worst_edge_stretch=round(peak_stretch, 4),
        stretch_over_cap=stretch_over_cap,
        totals_base=dict(totals_base),
        totals_fit=dict(totals_fit),
        poses=poses,
    )


def format_compact_table(trial_name, result):
    tb, tf = result["totals_base"], result["totals_fit"]
    lines = [
        f"  [{trial_name}] reason={result['reason']} step={result.get('selected_step', 'control')} "
        f"passed={result['passed_poses']}/{result['scored_poses']} "
        f"fields={len(result['fields'])} rank={result['constrained_rank']} bleed_lock={result['bleed_lock_vertices']}",
        f"  {'Metric':<18} {'H9b':>8} {'Fit':>8} {'Delta':>8}",
    ]
    for metric in ("pen_confirmed", "pen_tris", "body_poke", "spike_verts", "fold_tris"):
        b, f = tb.get(metric, 0), tf.get(metric, 0)
        lines.append(f"  {metric:<18} {b:>8} {f:>8} {f - b:>+8}")
    for ep in (feasibility.FULL_PLUS, "WinterOnBustierExact@1"):
        row = result["poses"].get(ep)
        if row:
            b, s = row["baseline"], row["score"]
            lines.append(
                f"  {ep:<22} conf={b['pen_confirmed']}->{s['pen_confirmed']} "
                f"poke={b['body_poke']}->{s['body_poke']} spk={b['spike_verts']}->{s['spike_verts']} "
                f"fold={b['fold_tris']}->{s['fold_tris']} ws={s['worst_edge_stretch']:.2f}u"
            )
    lines.append(
        f"  floor: rest_tri_bleed={result['floor_hits_total']} "
        f"non_floor_v={result['non_floor_hits_total']} non_floor_tri={result['non_floor_tri_hits_total']} "
        f"stretch_over_4.0={len(result['stretch_over_cap'])}"
    )
    if result.get("witness_summary"):
        ws_parts = [
            f"s{k}:p={v['passed']},pl={v['plus_conf']}/{v['plus_poke']},nf={v['non_floor_v']},spk={v['spike_verts']}"
            for k, v in result["witness_summary"].items()
        ]
        lines.append("  witness: " + " | ".join(ws_parts))
    lines.append(f"  osd: {result['artifact']} (sha={result['artifact_sha256'][:12]})")
    if result["failing_poses"]:
        shown = ", ".join(result["failing_poses"][:4])
        extra = f" (+{len(result['failing_poses']) - 4} more)" if len(result["failing_poses"]) > 4 else ""
        lines.append(f"  failing: {shown}{extra}")
    return "\n".join(lines)
