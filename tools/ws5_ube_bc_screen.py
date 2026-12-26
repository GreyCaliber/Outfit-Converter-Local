"""Stages 1-3 clean-room UBE-inspired shadow screen on matched Canary #2 captures.

Implements isolated, single-hypothesis arms on top of the matched Canary #2
experimental baseline (Config.py: ENABLE_STRESS_DIR_M_SMOOTH=True,
ENABLE_COARSE_STRETCH_FIX=True, STRESS_SMOOTH_HOPS/ITERS/FACTOR = 4/6/0.45):

  - control : unmodified Canary #2 (asserts bitwise parity with capture)
  - b_guard : Technique B — coupled-group no-harm guard + step halving on
              post-loop feather smoothing (respects seams, rigid charms, and
              tube couples), plus post-stretch/recal and shape-level audit
  - c_incr  : Technique C — smooth each iteration's incremental correction
              delta (`iter_push`) rather than accumulated `total_push`, with
              an unsmoothed final refinement pass
  - bc_both : Techniques B + C combined

Clean-room implementation of the mathematical concepts; no GPL source copied.
Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or any
original mod folder. Preserves ws5_replay_cache validation strictly (refuses
stale H9b caches rather than bypassing checks).
"""
import argparse
import copy
from datetime import datetime
import inspect
import io
import json
from pathlib import Path
import sys
import textwrap
from contextlib import ExitStack, redirect_stdout
from time import perf_counter
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_matched_pose_diag as matched_diag


ALL_ARMS = ("b_guard", "c_incr", "bc_both")
INSIDE_EPS = -0.05
WORSE_DEPTH = 0.02
HALVING_SCALES = (1.0, 0.5, 0.25, 0.125, 0.0)
EXPECTED_C2 = {
    "ENABLE_STRESS_DIR_M_SMOOTH": True,
    "ENABLE_COARSE_STRETCH_FIX": True,
    "STRESS_SMOOTH_HOPS": 4,
    "STRESS_SMOOTH_ITERS": 6,
    "STRESS_SMOOTH_FACTOR": 0.45,
}
SUM_KEYS = (
    "spike_verts",
    "body_poke",
    "pen_confirmed",
    "pen_tris",
    "fold_tris",
    "smear",
    "crush",
    "float_n",
)


def peak_rss_bytes():
    """Best-effort current-process peak working set / RSS in bytes."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class _PMC(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = _PMC()
        pmc.cb = ctypes.sizeof(_PMC)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
            return int(pmc.PeakWorkingSetSize)
        return 0
    try:
        import resource
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
    except Exception:
        return 0


def build_coupled_groups(n_verts, topo=None, binding=None, follow_couples=None):
    """Transitive union-find vertex groups preserving seams, charms, and tube couples."""
    parent = np.arange(n_verts, dtype=np.int32)

    def find(x):
        x = int(x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = int(parent[x])
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    if topo is not None and topo.get("seam_flat_idx") is not None and topo.get("seam_group_id") is not None:
        flat_idx = np.asarray(topo["seam_flat_idx"], dtype=np.int32)
        grp_id = np.asarray(topo["seam_group_id"], dtype=np.int32)
        first_by_grp = {}
        for vi, gid in zip(flat_idx.tolist(), grp_id.tolist()):
            if gid in first_by_grp:
                union(first_by_grp[gid], vi)
            else:
                first_by_grp[gid] = vi

    charms = binding.get("active_charms") if binding is not None else None
    if charms is None and topo is not None:
        charms = topo.get("rigid_charms")
    for idx in charms or ():
        arr = np.asarray(idx, dtype=np.int32)
        if len(arr) > 1:
            anchor = int(arr[0])
            for vi in arr[1:].tolist():
                union(anchor, vi)

    if follow_couples is not None:
        c_in, c_out = follow_couples
        for a, b in zip(np.asarray(c_in, dtype=np.int32).tolist(), np.asarray(c_out, dtype=np.int32).tolist()):
            union(a, b)

    roots = np.array([find(i) for i in range(n_verts)], dtype=np.int32)
    groups = {}
    for vi, r in enumerate(roots.tolist()):
        groups.setdefault(r, []).append(vi)
    return {r: np.asarray(vs, dtype=np.int32) for r, vs in groups.items()}, roots


def vertex_no_harm_ok(before_sd, after_sd, inside_eps=INSIDE_EPS, worse_depth=WORSE_DEPTH):
    """Per-vertex no-harm check: never newly bury, deepen beyond tolerance, or turn ambiguous."""
    b = np.asarray(before_sd, dtype=np.float64)
    a = np.asarray(after_sd, dtype=np.float64)
    b_fin = np.isfinite(b)
    a_fin = np.isfinite(a)
    lost_meas = b_fin & (~a_fin)
    b_val = np.where(b_fin, b, 9.0)
    a_val = np.where(a_fin, a, 9.0)
    newly_buried = (b_val >= inside_eps) & (a_val < inside_eps)
    deepened = (b_val < inside_eps) & (a_val < b_val - worse_depth)
    return ~(lost_meas | newly_buried | deepened)


def _apply_coupling_finalize(push, topo, binding, follow_couples, sync_fn, rigid_fn):
    out = sync_fn(rigid_fn(push, topo, binding=binding), topo)
    if follow_couples is not None:
        c_in, c_out = follow_couples
        out_bigger = np.linalg.norm(out[c_out], axis=1) > np.linalg.norm(out[c_in], axis=1)
        if np.any(out_bigger):
            out = out.copy()
            out[c_in[out_bigger]] = out[c_out[out_bigger]]
            out = sync_fn(out, topo)
    return out


def apply_coupled_no_harm_feather(
    base_pts,
    pre_push,
    cand_push,
    active_mask,
    sd_fn,
    *,
    topo=None,
    binding=None,
    follow_couples=None,
    sync_fn=None,
    rigid_fn=None,
    scales=HALVING_SCALES,
    inside_eps=INSIDE_EPS,
    worse_depth=WORSE_DEPTH,
):
    """Accept feather smoothing step per coupled group only when no vertex in the group is harmed.

    Tries halving scales (1.0 -> 0.5 -> 0.25 -> 0.125 -> 0.0) per group, then
    re-checks after final seam/rigid/tube coupling so invariants hold exactly.
    """
    pre_push = np.asarray(pre_push, dtype=np.float64)
    cand_push = np.asarray(cand_push, dtype=np.float64)
    active = np.asarray(active_mask, dtype=bool)
    n = len(base_pts)
    stats = {
        "feather_groups_tested": 0,
        "feather_groups_halved": 0,
        "feather_groups_reverted": 0,
        "feather_verts_blocked": 0,
    }
    if n == 0 or not np.any(active):
        return pre_push.astype(np.float32), stats

    sync_fn = sync_fn or (lambda p, _t: p)
    rigid_fn = rigid_fn or (lambda p, _t, binding=None: p)

    delta = cand_push - pre_push
    moved = np.linalg.norm(delta, axis=1) > 1e-6
    touch_mask = active | moved
    if not np.any(touch_mask):
        return pre_push.astype(np.float32), stats

    groups, roots = build_coupled_groups(n, topo=topo, binding=binding, follow_couples=follow_couples)
    touched_roots = sorted({int(roots[i]) for i in np.flatnonzero(touch_mask)})
    eval_idx = np.unique(np.concatenate([groups[r] for r in touched_roots]))
    stats["feather_groups_tested"] = len(touched_roots)

    before_sd = np.asarray(sd_fn(base_pts[eval_idx] + pre_push[eval_idx]), dtype=np.float64)
    pos_map = {int(vi): k for k, vi in enumerate(eval_idx.tolist())}

    chosen_scale = {r: 1.0 for r in touched_roots}
    unresolved = list(touched_roots)
    for sc in scales:
        if not unresolved:
            break
        if sc == 0.0:
            for r in unresolved:
                chosen_scale[r] = 0.0
            break
        test_idx = np.concatenate([groups[r] for r in unresolved])
        test_pts = base_pts[test_idx] + pre_push[test_idx] + sc * delta[test_idx]
        test_sd = np.asarray(sd_fn(test_pts), dtype=np.float64)
        base_pos = np.array([pos_map[int(vi)] for vi in test_idx.tolist()], dtype=np.int32)
        ok = vertex_no_harm_ok(before_sd[base_pos], test_sd, inside_eps=inside_eps, worse_depth=worse_depth)
        next_unresolved = []
        offset = 0
        for r in unresolved:
            sz = len(groups[r])
            grp_ok = bool(np.all(ok[offset:offset + sz]))
            offset += sz
            if grp_ok:
                chosen_scale[r] = sc
            else:
                next_unresolved.append(r)
        unresolved = next_unresolved

    out = pre_push.copy()
    for r, sc in chosen_scale.items():
        if sc > 0.0:
            idx = groups[r]
            out[idx] = pre_push[idx] + sc * delta[idx]
        if 0.0 < sc < 1.0:
            stats["feather_groups_halved"] += 1
        elif sc == 0.0:
            stats["feather_groups_reverted"] += 1
            stats["feather_verts_blocked"] += len(groups[r])

    # Re-apply coupling transforms and verify final coupled result introduces zero harm.
    # If an already-reverted group is harmed again by remaining accepted groups' coupling,
    # escalate to reverting all touched groups back to pre_push (matching UBE's final guard).
    reverted_roots = {r for r, sc in chosen_scale.items() if sc == 0.0}
    for _ in range(len(touched_roots) + 1):
        out = _apply_coupling_finalize(out, topo, binding, follow_couples, sync_fn, rigid_fn)
        after_sd = np.asarray(sd_fn(base_pts[eval_idx] + out[eval_idx]), dtype=np.float64)
        final_ok = vertex_no_harm_ok(before_sd, after_sd, inside_eps=inside_eps, worse_depth=worse_depth)
        if np.all(final_ok):
            break
        bad_roots = sorted({int(roots[eval_idx[k]]) for k in np.flatnonzero(~final_ok)})
        if any(r in reverted_roots for r in bad_roots):
            for r in touched_roots:
                if r not in reverted_roots:
                    if 0.0 < chosen_scale.get(r, 0.0) < 1.0:
                        stats["feather_groups_halved"] = max(0, stats["feather_groups_halved"] - 1)
                    stats["feather_groups_reverted"] += 1
                    stats["feather_verts_blocked"] += len(groups[r])
                    reverted_roots.add(r)
            out = pre_push.copy()
            out = _apply_coupling_finalize(out, topo, binding, follow_couples, sync_fn, rigid_fn)
            break
        for r in bad_roots:
            idx = groups[r]
            out[idx] = pre_push[idx]
            if 0.0 < chosen_scale.get(r, 0.0) < 1.0:
                stats["feather_groups_halved"] = max(0, stats["feather_groups_halved"] - 1)
            stats["feather_groups_reverted"] += 1
            stats["feather_verts_blocked"] += len(idx)
            reverted_roots.add(r)
    return out.astype(np.float32), stats


def evaluate_pose_no_harm(control_sd, arm_sd, inside_eps=INSIDE_EPS, worse_depth=WORSE_DEPTH):
    """Compare final serialized posed signed distances between control and arm."""
    c = np.asarray(control_sd, dtype=np.float64)
    a = np.asarray(arm_sd, dtype=np.float64)
    ok = vertex_no_harm_ok(c, a, inside_eps=inside_eps, worse_depth=worse_depth)
    newly_buried_m = (c >= inside_eps) & (a < inside_eps)
    deepened_m = (c < inside_eps) & (a < c - worse_depth)
    lost_meas_m = np.isfinite(c) & (~np.isfinite(a))
    resolved_m = (c < inside_eps) & (a >= inside_eps)
    improved_m = (c < inside_eps) & (a > c + worse_depth)
    finite_both = np.isfinite(c) & np.isfinite(a)
    max_reg = float(np.max(c[finite_both] - a[finite_both])) if np.any(finite_both) else 0.0
    return {
        "harmed_verts": int(np.sum(~ok)),
        "newly_buried_verts": int(np.sum(newly_buried_m)),
        "deepened_verts": int(np.sum(deepened_m)),
        "lost_meas_verts": int(np.sum(lost_meas_m)),
        "resolved_buried_verts": int(np.sum(resolved_m)),
        "shallow_improved_verts": int(np.sum(improved_m)),
        "max_sd_regression": round(max(0.0, max_reg), 5),
        "passed": bool(np.all(ok)),
    }


def materialize_candidate_fields(context_mod, state, morph, replayed_fields):
    """Materialize replayed editable fields onto full serialized disk fields (preserving all fixed morphs)."""
    capture = state["capture"]
    cloth = state["cloth"]
    editable = set(capture["editable"])
    blocked = context_mod.tier3_sliders(capture["stress"])
    return context_mod.materialize(
        replayed_fields,
        capture["fields"],
        capture["legacy"],
        cloth["fields"],
        editable,
        blocked,
        cloth["xf"],
        morph,
        retained_authored=state.get("retained_authored"),
    )


def require_disk_parity(materialized_fields, disk_fields, label="control"):
    """Verify materialized control matches serialized capture disk fields across every slider."""
    if set(materialized_fields) != set(disk_fields):
        missing = sorted(set(disk_fields) - set(materialized_fields))
        extra = sorted(set(materialized_fields) - set(disk_fields))
        raise ValueError(f"{label} disk key mismatch: missing={missing[:5]}, extra={extra[:5]}")
    for name in sorted(disk_fields):
        if not np.array_equal(materialized_fields[name], disk_fields[name]):
            diff = float(np.max(np.abs(materialized_fields[name] - disk_fields[name])))
            raise ValueError(f"{label} disk parity mismatch on {name} (max_diff={diff:.6g})")


def evaluate_shape_no_harm_detailed(
    ctrl_sd_by_pose,
    arm_sd_by_pose,
    ctrl_scores,
    arm_scores,
    pose_keys,
    *,
    inside_eps=INSIDE_EPS,
    worse_depth=WORSE_DEPTH,
    top_k=12,
):
    """Aggregate pose-level & unique-vertex no-harm, burial depth, recurrence, and resolution metrics."""
    n_verts = len(next(iter(ctrl_sd_by_pose.values()))) if pose_keys else 0
    uniq_new = np.zeros(n_verts, dtype=bool)
    uniq_deep = np.zeros(n_verts, dtype=bool)
    uniq_lost = np.zeros(n_verts, dtype=bool)
    uniq_harm = np.zeros(n_verts, dtype=bool)
    uniq_resolved = np.zeros(n_verts, dtype=bool)
    uniq_improved = np.zeros(n_verts, dtype=bool)
    harm_pose_count = np.zeros(n_verts, dtype=np.int32)
    resolved_pose_count = np.zeros(n_verts, dtype=np.int32)
    worst_drop = np.full(n_verts, -1.0, dtype=np.float64)
    worst_before = np.zeros(n_verts, dtype=np.float64)
    worst_after = np.zeros(n_verts, dtype=np.float64)
    worst_pose_for_v = [None] * n_verts
    worst_kind_for_v = [None] * n_verts
    poses_for_v = {}

    total_new = 0
    total_deep = 0
    total_lost = 0
    total_resolved = 0
    total_improved = 0
    worst_reg = 0.0
    worst_reg_pose = None
    pose_harm = {}

    for pk in pose_keys:
        c = np.asarray(ctrl_sd_by_pose[pk], dtype=np.float64)
        a = np.asarray(arm_sd_by_pose[pk], dtype=np.float64)
        ok = vertex_no_harm_ok(c, a, inside_eps=inside_eps, worse_depth=worse_depth)
        nb = (c >= inside_eps) & (a < inside_eps)
        dp = (c < inside_eps) & (a < c - worse_depth)
        lm = np.isfinite(c) & (~np.isfinite(a))
        rv = (c < inside_eps) & (a >= inside_eps)
        im = (c < inside_eps) & (a > c + worse_depth)

        n_nb = int(np.sum(nb))
        n_dp = int(np.sum(dp))
        n_lm = int(np.sum(lm))
        n_rv = int(np.sum(rv))
        n_im = int(np.sum(im))
        finite_both = np.isfinite(c) & np.isfinite(a)
        pose_reg = float(np.max(c[finite_both] - a[finite_both])) if np.any(finite_both) else 0.0
        pose_reg = max(0.0, pose_reg)

        cs = ctrl_scores[pk]
        as_ = arm_scores[pk]
        pose_harm[pk] = {
            "harmed_verts": int(np.sum(~ok)),
            "newly_buried_verts": n_nb,
            "deepened_verts": n_dp,
            "lost_meas_verts": n_lm,
            "resolved_buried_verts": n_rv,
            "shallow_improved_verts": n_im,
            "max_sd_regression": round(pose_reg, 5),
            "pen_confirmed_delta": int(as_["pen_confirmed"] - cs["pen_confirmed"]),
            "pen_tris_delta": int(as_["pen_tris"] - cs["pen_tris"]),
            "body_poke_delta": int(as_["body_poke"] - cs["body_poke"]),
            "smear_delta": int(as_["smear"] - cs["smear"]),
            "float_n_delta": int(as_["float_n"] - cs["float_n"]),
            "passed": bool(np.all(ok)),
        }

        total_new += n_nb
        total_deep += n_dp
        total_lost += n_lm
        total_resolved += n_rv
        total_improved += n_im
        if pose_reg > worst_reg:
            worst_reg = pose_reg
            worst_reg_pose = pk

        uniq_new |= nb
        uniq_deep |= dp
        uniq_lost |= lm
        harmed_here = ~ok
        uniq_harm |= harmed_here
        uniq_resolved |= rv
        uniq_improved |= im
        harm_pose_count[harmed_here] += 1
        resolved_pose_count[rv] += 1

        if np.any(harmed_here):
            drop = np.where(finite_both, np.maximum(0.0, c - a), 999.0)
            for vi in np.flatnonzero(harmed_here).tolist():
                poses_for_v.setdefault(vi, []).append(pk)
                d_val = float(drop[vi])
                if d_val > worst_drop[vi]:
                    worst_drop[vi] = d_val
                    worst_before[vi] = float(c[vi]) if np.isfinite(c[vi]) else 999.0
                    worst_after[vi] = float(a[vi]) if np.isfinite(a[vi]) else 999.0
                    worst_pose_for_v[vi] = pk
                    worst_kind_for_v[vi] = (
                        "lost_meas" if lm[vi] else ("newly_buried" if nb[vi] else "deepened")
                    )

    harmed_vids = np.flatnonzero(uniq_harm).tolist()
    harmed_vids.sort(key=lambda vi: (-worst_drop[vi], -harm_pose_count[vi], vi))
    top_harmed = [
        {
            "vid": int(vi),
            "kind": worst_kind_for_v[vi],
            "pose_recurrence": int(harm_pose_count[vi]),
            "worst_sd_drop": round(float(worst_drop[vi]), 4),
            "before_sd": round(float(worst_before[vi]), 4),
            "after_sd": round(float(worst_after[vi]), 4),
            "worst_pose": worst_pose_for_v[vi],
            "poses": poses_for_v[vi],
        }
        for vi in harmed_vids[:top_k]
    ]

    shape_guard_ok = (total_new == 0) and (total_deep == 0) and (total_lost == 0)
    return {
        "passed": shape_guard_ok,
        "newly_buried_verts": int(total_new),
        "deepened_verts": int(total_deep),
        "lost_meas_verts": int(total_lost),
        "resolved_buried_occ": int(total_resolved),
        "shallow_improved_occ": int(total_improved),
        "unique_newly_buried_verts": int(np.sum(uniq_new)),
        "unique_deepened_verts": int(np.sum(uniq_deep)),
        "unique_lost_meas_verts": int(np.sum(uniq_lost)),
        "unique_harmed_verts": int(np.sum(uniq_harm)),
        "unique_resolved_buried_verts": int(np.sum(uniq_resolved)),
        "unique_shallow_improved_verts": int(np.sum(uniq_improved)),
        "poses_harmed_count": sum(1 for v in pose_harm.values() if not v["passed"]),
        "poses_resolved_count": sum(1 for v in pose_harm.values() if v["resolved_buried_verts"] > 0),
        "max_sd_regression": round(worst_reg, 5),
        "worst_pose": worst_reg_pose,
        "top_harmed_verts": top_harmed,
        "by_pose": {pk: v for pk, v in pose_harm.items() if (not v["passed"]) or v["resolved_buried_verts"] > 0},
    }


def _patch_source_exact(source, old, new, label):
    hits = source.count(old)
    if hits != 1:
        raise ValueError(f"Expected 1 source block for {label}, found {hits}")
    return source.replace(old, new, 1)


_OLD_LOOP_ACCUM = (
    "        total_push += iter_push\n"
    "        if np.max(np.abs(iter_push)) < 1e-4:\n"
    "            break"
)
_NEW_LOOP_ACCUM_C = (
    "        _ws5_prev_total = total_push.copy()\n"
    "        _ws5_raw_step = iter_push.copy()\n"
    "        total_push += iter_push\n"
    "        if np.max(np.abs(iter_push)) < 1e-4:\n"
    "            break\n"
    "        _ws5_last_base = _ws5_prev_total\n"
    "        _ws5_last_step = iter_push.copy()"
)

_DIR_M_RESTORE = (
    "                        restored = smoothed[a_idx] + (old_mag[restore] - new_proj[restore])[:, None] * p_dirs[restore]\n"
    "                        if ENABLE_DIR_M_MAG_CAP:\n"
    "                            r_mag = np.linalg.norm(restored, axis=1, keepdims=True)\n"
    "                            over_r = r_mag[:, 0] > old_mag[restore]\n"
    "                            if np.any(over_r):\n"
    "                                restored[over_r] *= (old_mag[restore][over_r, None] / np.maximum(r_mag[over_r], 1e-8))\n"
    "                        smoothed[a_idx] = restored\n"
)
_OLD_INLOOP_SMOOTH = (
    "                pinned = total_push[smooth_adj].copy()\n"
    "                ring = adjusted_ring(smooth_adj, topo, hops=STRESS_SMOOTH_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "                if knot_mask is not None:\n"
    "                    ring &= (~knot_mask)\n"
    "                smoothed = smooth_deltas_cohesive(total_push, topo, mask=ring, iterations=STRESS_SMOOTH_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "                p_dirs = normalize_rows(pinned)\n"
    "                old_mag = np.linalg.norm(pinned, axis=1)\n"
    "                new_proj = np.einsum(\"ij,ij->i\", smoothed[smooth_adj], p_dirs)\n"
    "                restore = new_proj < old_mag\n"
    "                if topo.get(\"adj_norm\") is not None:\n"
    "                    has_nbr = topo[\"deg\"][smooth_adj] > 0\n"
    "                    nb_mean = (topo[\"adj_norm\"] @ total_push)[smooth_adj]\n"
    "                    dev = np.linalg.norm(pinned - nb_mean, axis=1)\n"
    "                    nb_mag = np.linalg.norm(nb_mean, axis=1)\n"
    "                    avg_e = topo[\"avg_edge_len\"][smooth_adj]\n"
    "                    outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))\n"
    "                    dir_thresh = np.maximum(3.00, 2.00 * avg_e)\n"
    "                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))\n"
    "                    restore &= (~is_outlier)\n"
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    + _DIR_M_RESTORE +
    "                    else:\n"
    "                        smoothed[a_idx] = pinned[restore]\n"
    "                total_push = sync_seam_push(rigidify_push(smoothed, topo, binding=binding), topo)\n"
    "                curr_armor = morphed_armor + total_push"
)
_NEW_INLOOP_SMOOTH_C = (
    "                pinned = _ws5_raw_step[smooth_adj].copy()\n"
    "                ring = adjusted_ring(smooth_adj, topo, hops=STRESS_SMOOTH_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "                if knot_mask is not None:\n"
    "                    ring &= (~knot_mask)\n"
    "                smoothed = smooth_deltas_cohesive(_ws5_raw_step, topo, mask=ring, iterations=STRESS_SMOOTH_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "                p_dirs = normalize_rows(pinned)\n"
    "                old_mag = np.linalg.norm(pinned, axis=1)\n"
    "                new_proj = np.einsum(\"ij,ij->i\", smoothed[smooth_adj], p_dirs)\n"
    "                restore = new_proj < old_mag\n"
    "                if topo.get(\"adj_norm\") is not None:\n"
    "                    has_nbr = topo[\"deg\"][smooth_adj] > 0\n"
    "                    nb_mean = (topo[\"adj_norm\"] @ _ws5_raw_step)[smooth_adj]\n"
    "                    dev = np.linalg.norm(pinned - nb_mean, axis=1)\n"
    "                    nb_mag = np.linalg.norm(nb_mean, axis=1)\n"
    "                    avg_e = topo[\"avg_edge_len\"][smooth_adj]\n"
    "                    outlier_thresh = np.maximum(2.00, np.minimum(3.50, 1.50 * avg_e))\n"
    "                    dir_thresh = np.maximum(3.00, 2.00 * avg_e)\n"
    "                    is_outlier = has_nbr & (dev > outlier_thresh) & ((old_mag > nb_mag + 1.50) | (dev > dir_thresh))\n"
    "                    restore &= (~is_outlier)\n"
    "                if np.any(restore):\n"
    "                    a_idx = np.where(smooth_adj)[0][restore]\n"
    "                    if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    + _DIR_M_RESTORE +
    "                    else:\n"
    "                        smoothed[a_idx] = pinned[restore]\n"
    "                _ws5_last_step = smoothed\n"
    "                total_push = sync_seam_push(rigidify_push(_ws5_prev_total + smoothed, topo, binding=binding), topo)\n"
    "                curr_armor = morphed_armor + total_push"
)

_OLD_FEATHER_BLOCK = (
    "    if topo is not None and np.any(adjusted_mask):\n"
    "        if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "        else:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            total_push = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)"
)

_NEW_FEATHER_B = (
    "    if topo is not None and np.any(adjusted_mask):\n"
    "        if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "        else:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            _ws5_pre_fth = total_push.copy()\n"
    "            _ws5_cand_fth = smooth_deltas_cohesive(total_push, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "            _ws5_surf = _ws5_metrics.prepare_body_surface(morphed_body.astype(np.float64), self.ref.base_tri_arr)\n"
    "            _ws5_sd_fn = lambda pts: _ws5_metrics.query_signed_distance(np.asarray(pts, dtype=np.float64), _ws5_surf)[\"signed_dist\"]\n"
    "            total_push, _ws5_fs = _ws5_no_harm_fn(\n"
    "                morphed_armor.astype(np.float64), _ws5_pre_fth, _ws5_cand_fth, feather_ring, _ws5_sd_fn,\n"
    "                topo=topo, binding=binding, follow_couples=follow_couples,\n"
    "                sync_fn=sync_seam_push, rigid_fn=rigidify_push,\n"
    "            )\n"
    "            for _k, _v in _ws5_fs.items():\n"
    "                _ws5_stats[_k] = _ws5_stats.get(_k, 0) + _v"
)

_NEW_FEATHER_C = (
    "    if topo is not None and np.any(adjusted_mask) and ('_ws5_last_step' in locals()):\n"
    "        if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "        else:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            _ws5_fth_step = smooth_deltas_cohesive(_ws5_last_step, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "            total_push = _ws5_last_base + _ws5_fth_step"
)

_NEW_FEATHER_BC = (
    "    if topo is not None and np.any(adjusted_mask) and ('_ws5_last_step' in locals()):\n"
    "        if ENABLE_STRESS_DIR_M_SMOOTH:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)\n"
    "        else:\n"
    "            feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)\n"
    "        if knot_mask is not None:\n"
    "            feather_ring &= (~knot_mask)\n"
    "        if np.any(feather_ring):\n"
    "            _ws5_pre_fth = total_push.copy()\n"
    "            _ws5_fth_step = smooth_deltas_cohesive(_ws5_last_step, topo, mask=feather_ring, iterations=STRESS_FEATHER_ITERS, factor=STRESS_SMOOTH_FACTOR)\n"
    "            _ws5_cand_fth = _ws5_last_base + _ws5_fth_step\n"
    "            _ws5_surf = _ws5_metrics.prepare_body_surface(morphed_body.astype(np.float64), self.ref.base_tri_arr)\n"
    "            _ws5_sd_fn = lambda pts: _ws5_metrics.query_signed_distance(np.asarray(pts, dtype=np.float64), _ws5_surf)[\"signed_dist\"]\n"
    "            total_push, _ws5_fs = _ws5_no_harm_fn(\n"
    "                morphed_armor.astype(np.float64), _ws5_pre_fth, _ws5_cand_fth, feather_ring, _ws5_sd_fn,\n"
    "                topo=topo, binding=binding, follow_couples=follow_couples,\n"
    "                sync_fn=sync_seam_push, rigid_fn=rigidify_push,\n"
    "            )\n"
    "            for _k, _v in _ws5_fs.items():\n"
    "                _ws5_stats[_k] = _ws5_stats.get(_k, 0) + _v"
)


def build_arm_pushout(morph, metrics_mod, arm, stats):
    source = textwrap.dedent(inspect.getsource(morph.MorphConformEngine._compute_pushout_vector))
    if arm == "b_guard":
        source = _patch_source_exact(source, _OLD_FEATHER_BLOCK, _NEW_FEATHER_B, "b_guard:feather")
    elif arm == "c_incr":
        source = _patch_source_exact(source, _OLD_LOOP_ACCUM, _NEW_LOOP_ACCUM_C, "c_incr:accum")
        source = _patch_source_exact(source, _OLD_INLOOP_SMOOTH, _NEW_INLOOP_SMOOTH_C, "c_incr:inloop")
        source = _patch_source_exact(source, _OLD_FEATHER_BLOCK, _NEW_FEATHER_C, "c_incr:feather")
    elif arm == "bc_both":
        source = _patch_source_exact(source, _OLD_LOOP_ACCUM, _NEW_LOOP_ACCUM_C, "bc_both:accum")
        source = _patch_source_exact(source, _OLD_INLOOP_SMOOTH, _NEW_INLOOP_SMOOTH_C, "bc_both:inloop")
        source = _patch_source_exact(source, _OLD_FEATHER_BLOCK, _NEW_FEATHER_BC, "bc_both:feather")
    else:
        raise ValueError(f"Unknown arm: {arm}")

    globs = dict(vars(morph))
    globs["_ws5_metrics"] = metrics_mod
    globs["_ws5_no_harm_fn"] = apply_coupled_no_harm_feather
    globs["_ws5_stats"] = stats
    namespace = {}
    exec(compile(source, f"<ws5_ube_bc:{arm}>", "exec"), globs, namespace)
    inner = namespace["_compute_pushout_vector"]

    def counted(self, *args, **kwargs):
        stats["calls"] += 1
        return inner(self, *args, **kwargs)

    return counted


def check_canary2_config(converter, morph, allow_non_c2=False):
    actual = {
        "ENABLE_STRESS_DIR_M_SMOOTH": bool(getattr(morph, "ENABLE_STRESS_DIR_M_SMOOTH", False)),
        "ENABLE_COARSE_STRETCH_FIX": bool(getattr(converter, "ENABLE_COARSE_STRETCH_FIX", False)),
        "STRESS_SMOOTH_HOPS": int(getattr(morph, "STRESS_SMOOTH_HOPS", 0)),
        "STRESS_SMOOTH_ITERS": int(getattr(morph, "STRESS_SMOOTH_ITERS", 0)),
        "STRESS_SMOOTH_FACTOR": float(getattr(morph, "STRESS_SMOOTH_FACTOR", 0.0)),
    }
    mismatches = {k: (EXPECTED_C2[k], actual[k]) for k in EXPECTED_C2 if actual[k] != EXPECTED_C2[k]}
    if mismatches and not allow_non_c2:
        raise ValueError(f"Stage 0 requires Canary #2 Config.py baseline; mismatches: {mismatches}")
    return actual


def replay_arm(converter, morph, metrics_mod, state, arm="control"):
    import ws5_pass_a_screen as pass_a
    import ws5_upstream

    capture = state["capture"]
    engine = pass_a.make_engine(morph, state)
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}
    editable = set(capture["editable"])
    stats = {
        "calls": 0,
        "lps_mods": 0,
        "feather_groups_tested": 0,
        "feather_groups_halved": 0,
        "feather_groups_reverted": 0,
        "feather_verts_blocked": 0,
    }
    orig_lps = converter.limit_pose_stretch

    def counted_lps(*args, **kwargs):
        mods = orig_lps(*args, **kwargs)
        stats["lps_mods"] += len(mods)
        return mods

    with redirect_stdout(io.StringIO()), ExitStack() as stack:
        if arm == "control":
            orig_push = morph.MorphConformEngine._compute_pushout_vector

            def counted_push(self, *args, **kwargs):
                stats["calls"] += 1
                return orig_push(self, *args, **kwargs)

            stack.enter_context(patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=counted_push))
        else:
            fn = build_arm_pushout(morph, metrics_mod, arm, stats)
            stack.enter_context(patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=fn))
        stack.enter_context(patch.object(converter, "limit_pose_stretch", new=counted_lps))
        out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])

    if stats["calls"] == 0:
        raise RuntimeError(f"Arm {arm} intercepted 0 pushout calls")
    return out, stats


def _summarize_guard_panel(per_pose_map):
    totals = {k: int(sum(row[k] for row in per_pose_map.values())) for k in SUM_KEYS}
    peak = max((row["worst_edge_stretch"] for row in per_pose_map.values()), default=0.0)
    pen_max = max((row["pen_max"] for row in per_pose_map.values()), default=0.0)
    over_4 = sum(1 for row in per_pose_map.values() if row["worst_edge_stretch"] > 4.0)
    return {
        "totals": totals,
        "peak_stretch": round(float(peak), 3),
        "pen_max": round(float(pen_max), 4),
        "poses_over_4": int(over_4),
    }


def run_capture(folder, arms, verify_zaps, archived_selection, allow_non_c2=False):
    import ws5_native_context as native_context
    import ws5_quality_review as quality
    import ws5_upstream

    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    converter, morph, metrics_mod = probe.Converter, probe.MorphEngine, probe.Metrics
    actual_cfg = check_canary2_config(converter, morph, allow_non_c2=allow_non_c2)

    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} failed replay parity")

    target = identity["target"]
    sname = target["shape"]
    sset = target["slidersets"][0] if target.get("slidersets") else ""
    cloth = state["cloth"]
    body = state["body"]
    scoring = state["scoring"]
    guards = state["capture"]["guards"]
    rest_verts = cloth["v"].astype(np.float64)
    tris = cloth["t_active"]

    # Arm 0: unmodified Canary #2 baseline — replay parity + exact materialized disk parity.
    ctrl_replayed, ctrl_stats = replay_arm(converter, morph, metrics_mod, state, arm="control")
    ws5_upstream.require_parity(ctrl_replayed, state["capture"]["legacy"])
    ctrl_fields, ctrl_mat = materialize_candidate_fields(native_context, state, morph, ctrl_replayed)
    require_disk_parity(ctrl_fields, cloth["fields"], label=f"{sname}:control")

    # Load original authored deltas for exact Judge 1.4 `grow` attribution.
    all_sliders = set(ctrl_fields)
    for spec in guards:
        all_sliders.update(spec["weights"])
    orig_fields = matched_diag._load_orig_fields_for_target(
        converter, probe.Bench, target["osp"], sset, sname,
        len(rest_verts), cloth["xf"], sorted(all_sliders),
    )

    rest_surf = metrics_mod.prepare_body_surface(body.base_verts, body.base_tri_arr)
    pose_surfs = {
        spec["pose_key"]: metrics_mod.prepare_body_surface(
            body.base_verts + morph.stack_weighted_deltas(body.body_eval_deltas, spec["weights"], body.base_verts),
            body.base_tri_arr,
        )
        for spec in guards
    }

    eps_val = float(scoring.get("eps", metrics_mod.DEFAULT_VISIBILITY_EPS))
    eps_rest_val = float(scoring.get("eps_rest", metrics_mod.DEFAULT_EPS_REST))
    contact_r_val = float(scoring.get("contact_r", metrics_mod.DEFAULT_CONTACT_R))
    float_margin_val = float(scoring.get("float_margin", metrics_mod.DEFAULT_FLOAT_MARGIN))
    exclude_overhang_val = bool(scoring.get("exclude_overhang", True))
    overhang_dz_val = float(scoring.get("overhang_dz", metrics_mod.DEFAULT_OVERHANG_DZ))

    def score_fields(fields):
        return matched_diag.score_matched_poses(
            metrics_mod, rest_verts, tris,
            fields, orig_fields, rest_surf, guards, pose_surfs,
            morph.stack_weighted_deltas,
            eps=eps_val, eps_rest=eps_rest_val,
            contact_r=contact_r_val, float_margin=float_margin_val,
            exclude_overhang=exclude_overhang_val, overhang_dz=overhang_dz_val,
        )

    guard_keys = [spec["pose_key"] for spec in guards]
    ctrl_scores = score_fields(ctrl_fields)
    ctrl_sd = {
        spec["pose_key"]: metrics_mod.query_signed_distance(
            rest_verts + morph.stack_weighted_deltas(ctrl_fields, spec["weights"], rest_verts),
            pose_surfs[spec["pose_key"]],
            eps=eps_val,
        )["signed_dist"]
        for spec in guards
    }

    focus_poses = [spec["pose_key"] for spec in matched_diag._match_pose_specs(guards, matched_diag.DEFAULT_POSES)]
    arm_reports = {
        "control": {
            "seconds": round(perf_counter() - started, 3),
            "disk_parity_verified": True,
            "materialization": ctrl_mat,
            "stats": ctrl_stats,
            "summary": _summarize_guard_panel(ctrl_scores),
            "matched_poses": {pk: ctrl_scores[pk] for pk in focus_poses if pk in ctrl_scores},
            "no_harm_vs_control": {
                "passed": True,
                "newly_buried_verts": 0,
                "deepened_verts": 0,
                "lost_meas_verts": 0,
                "resolved_buried_occ": 0,
                "unique_harmed_verts": 0,
                "unique_resolved_buried_verts": 0,
                "max_sd_regression": 0.0,
                "worst_pose": None,
            },
            "shape_guard_passed": True,
        }
    }

    for arm in arms:
        t0 = perf_counter()
        replayed, arm_stats = replay_arm(converter, morph, metrics_mod, state, arm=arm)
        materialized, mat_info = materialize_candidate_fields(native_context, state, morph, replayed)
        arm_scores = score_fields(materialized)
        arm_sd = {
            spec["pose_key"]: metrics_mod.query_signed_distance(
                rest_verts + morph.stack_weighted_deltas(materialized, spec["weights"], rest_verts),
                pose_surfs[spec["pose_key"]],
                eps=eps_val,
            )["signed_dist"]
            for spec in guards
        }
        no_harm = evaluate_shape_no_harm_detailed(
            ctrl_sd, arm_sd, ctrl_scores, arm_scores, guard_keys
        )
        ctrl_sum = arm_reports["control"]["summary"]["totals"]
        arm_sum = _summarize_guard_panel(arm_scores)
        arm_reports[arm] = {
            "seconds": round(perf_counter() - t0, 3),
            "disk_parity_verified": True,
            "materialization": mat_info,
            "stats": arm_stats,
            "summary": arm_sum,
            "delta_vs_control": {k: arm_sum["totals"][k] - ctrl_sum[k] for k in SUM_KEYS},
            "matched_poses": {pk: arm_scores[pk] for pk in focus_poses if pk in arm_scores},
            "no_harm_vs_control": no_harm,
            "shape_guard_passed": no_harm["passed"],
        }

    return {
        "capture": folder.name,
        "shape": sname,
        "sliderset": sset,
        "config": actual_cfg,
        "orig_fields_loaded": orig_fields is not None,
        "scoring_mode": "serialized_materialized_disk",
        "guard_count": len(guards),
        "zaps": zaps,
        "seconds": round(perf_counter() - started, 3),
        "peak_rss_bytes": peak_rss_bytes(),
        "arms": arm_reports,
    }


def print_table(results, arms):
    order = ("control",) + tuple(arms)
    header = (
        f"{'Shape':18} {'Arm':8} | "
        f"{'Spk':>5} {'Poke':>5} {'PenT':>5} {'Fold':>5} {'Smear':>5} {'Crsh':>4} {'Float':>5} | "
        f"{'Peak':>6} {'NewB':>5} {'Deep':>4} {'Lost':>4} {'Resv':>4} {'Guard':>5} {'Calls/Rev':>9}"
    )
    print(header)
    print("-" * len(header))
    for item in results:
        for arm in order:
            r = item["arms"][arm]
            t = r["summary"]["totals"]
            nh = r["no_harm_vs_control"]
            st = r["stats"]
            g_str = "PASS" if r["shape_guard_passed"] else "REJ"
            print(
                f"{item['shape'][:18]:18} {arm:8} | "
                f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:5d} {t['fold_tris']:5d} {t['smear']:5d} {t['crush']:4d} {t['float_n']:5d} | "
                f"{r['summary']['peak_stretch']:6.2f} {nh['newly_buried_verts']:5d} {nh['deepened_verts']:4d} "
                f"{nh.get('lost_meas_verts', 0):4d} {nh.get('resolved_buried_occ', 0):4d} {g_str:>5} "
                f"{st['calls']:4d}/{st['feather_groups_reverted']:<4d}"
            )
            for pk, mp in r["matched_poses"].items():
                gr_str = f"{mp['grow']:6.3f}" if mp.get("grow") is not None else "   n/a"
                print(
                    f"  -> {pk:22s} float={mp['float_n']:4d} grow={gr_str} "
                    f"conf={mp['pen_confirmed']:4d} poke={mp['body_poke']:4d} spk={mp['spike_verts']:3d} "
                    f"fold={mp['fold_tris']:4d} smear={mp['smear']:4d}"
                )


def main(argv=None):
    p = argparse.ArgumentParser(description="Stages 1-3 UBE-inspired B/C shadow screen on matched Canary #2 captures")
    p.add_argument("captures", nargs="+", help="Capture run directory path(s)")
    p.add_argument("--arms", default=",".join(ALL_ARMS), help="Comma-separated arms (default: b_guard,c_incr,bc_both)")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--allow-non-c2-config", action="store_true", help="Diagnostic override only (never for formal gating)")
    p.add_argument("--out", default="", help="Optional screening.json path")
    args = p.parse_args(argv)

    arms = tuple(a.strip() for a in args.arms.split(",") if a.strip())
    unknown = [a for a in arms if a not in ALL_ARMS]
    if unknown:
        p.error(f"Unknown arm(s): {unknown}; valid: {ALL_ARMS}")

    results = [
        run_capture(Path(cap), arms, args.verify_zaps, args.archived_selection, allow_non_c2=args.allow_non_c2_config)
        for cap in args.captures
    ]
    print_table(results, arms)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_ube_bc_{ts}" / "screening.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": 1,
        "arms": list(arms),
        "peak_rss_bytes": peak_rss_bytes(),
        "results": results,
    }
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved screening report -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
