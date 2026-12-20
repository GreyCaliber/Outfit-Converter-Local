"""P19 paired stress-redistribution shadow trials over verified P16a replay caches.

Tests whether H9b's per-vertex slider switching inside calibrate_stacked_stress_pose
drives added folds, midline crossings, and vertical edge stretch. Never modifies
production MorphEngine.py, Converter.py, Config.py, or Metrics.py.
"""
import copy
import io
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import ws5_native_context as context
import ws5_upstream


TRIAL_MODES = {
    "P19a": dict(mode="uniform_w", first_only=False,
                 hypothesis="Distribute residual_push purely by w/sum(w^2) across all calls to remove per-vertex slider switching."),
    "P19b": dict(mode="smooth_a8", first_only=False,
                 hypothesis="Smooth a_mat alignment 8 passes (0.5/0.5) instead of 2 (0.6/0.4) to damp neighbor slider jumps."),
    "P19c": dict(mode="uniform_w", first_only=True,
                 hypothesis="Use pure w/sum(w^2) redistribution on the first BustierXL call only (matches P12 scope)."),
    "P19d": dict(mode="global_a_w", first_only=False,
                 hypothesis="Use one pose-global mean alignment share per slider (zero per-vertex switching, alignment-aware)."),
    "P19e": dict(mode="uniform_w_global_pos", first_only=False,
                 hypothesis="Use uniform_w restricted to sliders with positive pose-global mean alignment to residual_push."),
    "P19f": dict(mode="uniform_w", first_only=False, exclude_tier3=True,
                 hypothesis="Same as P19a (uniform_w) but exclude Tier 3 sliders from calibration so push is not allocated and later discarded by materialize."),
    "P19g": dict(mode="global_a_w", first_only=False, exclude_tier3=True,
                 hypothesis="Same as P19d (global_a_w) but exclude Tier 3 sliders from calibration so push is not allocated and later discarded by materialize."),
    "P19h": dict(mode="global_a_w", first_only=False, exclude_tier3=True, pin_tier3=True,
                 hypothesis="Hold Tier 3 fields at their final H9b values throughout P19g replay so calibration and the stretch limiter see the same Tier 3 context as materialization."),
    "P19i": dict(mode="region_w", first_only=False, exclude_tier3=True, pin_tier3=True,
                 hypothesis="Smoothly blend uniform_w within existing anatomical slider groups (breast/belly/back) with Tier 3 pinned at final H9b values to keep push in-region with zero per-vertex a_mat switching."),
    "stress-local-routing": dict(mode="local_shares", first_only=False,
                                hypothesis="Reduce large deviations from neighboring push shares while conserving the signed stacked push."),
    "P22b": dict(mode="h9b", first_only=False, isotropic_clip=True,
                 hypothesis="Keep H9b redistribution identical, replacing axis-wise np.clip(delta_add, -lim, lim) at MorphEngine.py:2744-2746 with isotropic Euclidean norm capping (same lim, zero vector shear)."),
    "P22c": dict(mode="h9b", first_only=False, tube_exempt_fix=True,
                 hypothesis="Keep H9b redistribution identical, also filtering tube_couples by bridge_exempt and wrap_exempt (matching front_chest) at MorphEngine.py:2695-2697."),
}

MEASURES = (
    "pen_confirmed", "pen_tris", "body_poke", "pen_max", "pen_p99",
    "spike_verts", "fold_tris", "crush", "smear",
    "stretch_edges", "worst_edge_stretch", "mid_cross", "float_n",
)
SUM_MEASURES = (
    "pen_confirmed", "pen_tris", "body_poke", "spike_verts",
    "fold_tris", "crush", "smear", "stretch_edges", "mid_cross", "float_n",
)
MAX_MEASURES = ("pen_max", "pen_p99", "worst_edge_stretch")


def redistribution_scales(a_mat, w_arr, residual_push, eligible, topo, mode,
                          breast_fb, belly_fb, back_fb,
                          br_w_sq, be_w_sq, bk_w_sq,
                          on_front_chest, on_front_belly, on_back):
    """Compute per-vertex per-slider redistribution scale matrix (n_verts, n_elig)."""
    n_verts = len(residual_push)
    n_elig = len(eligible)
    scales = np.zeros((n_verts, n_elig), dtype=np.float32)

    has_push = np.linalg.norm(residual_push, axis=1) > 1e-4
    if mode == "uniform_w":
        w_sq_sum = float(np.sum(w_arr * w_arr))
        if w_sq_sum > 1e-4 and np.any(has_push):
            scales[has_push, :] = (w_arr / w_sq_sum)[None, :]
        return scales

    if mode in ("global_a_w", "uniform_w_global_pos"):
        if not np.any(has_push):
            return scales
        if mode == "global_a_w":
            # Pose-global mean alignment per slider: zero per-vertex switching.
            a_global = np.mean(a_mat[has_push], axis=0).astype(np.float32)
        else:
            # Binary pose-global gate: exclude sliders with zero mean positive alignment.
            a_global = (np.mean(a_mat[has_push], axis=0) > 1e-4).astype(np.float32)
        denom_g = float(np.dot(a_global, w_arr * w_arr))
        if denom_g > 1e-4:
            scales[has_push, :] = ((w_arr * a_global) / denom_g)[None, :]
            return scales
        # Fallback to uniform_w if no slider has positive mean alignment in this call.
        w_sq_sum = float(np.sum(w_arr * w_arr))
        if w_sq_sum > 1e-4:
            scales[has_push, :] = (w_arr / w_sq_sum)[None, :]
        return scales

    if mode == "region_w":
        if not np.any(has_push):
            return scales
        w_sq_all = float(np.sum(w_arr * w_arr))
        if w_sq_all <= 1e-4:
            return scales
        u_all = (w_arr / w_sq_all).astype(np.float32)

        def _group_vec(names, g_w_sq):
            if g_w_sq <= 1e-4:
                return u_all
            name_set = set(names)
            mask_k = np.array([s in name_set for s in eligible], dtype=np.float32)
            return ((w_arr * mask_k) / float(g_w_sq)).astype(np.float32)

        g_vecs = np.vstack([
            _group_vec(breast_fb, br_w_sq),
            _group_vec(belly_fb, be_w_sq),
            _group_vec(back_fb, bk_w_sq),
        ])  # (3, n_elig)
        reg = np.column_stack([
            on_front_chest.astype(np.float32),
            on_front_belly.astype(np.float32),
            on_back.astype(np.float32),
        ])
        if topo is not None and topo.get("adj_norm") is not None:
            adj = topo["adj_norm"]
            has_nbr = topo["deg"] > 0
            for _ in range(8):
                reg[has_nbr] = 0.5 * reg[has_nbr] + 0.5 * (adj @ reg)[has_nbr]
        reg_sum = reg.sum(axis=1, keepdims=True)
        valid = reg_sum[:, 0] > 1e-6
        reg[valid] /= reg_sum[valid]
        reg[~valid] = 1.0 / 3.0
        scales[has_push, :] = reg[has_push] @ g_vecs
        return scales

    # Match H9b alignment smoothing (or stronger 8-pass damping for smooth_a8).
    a = a_mat.copy()
    if topo is not None and topo.get("adj_norm") is not None:
        adj = topo["adj_norm"]
        has_nbr = topo["deg"] > 0
        if mode == "smooth_a8":
            for _ in range(8):
                a[has_nbr] = 0.5 * a[has_nbr] + 0.5 * (adj @ a)[has_nbr]
        elif mode in ("h9b", "local_shares"):
            for _ in range(2):
                a[has_nbr] = 0.6 * a[has_nbr] + 0.4 * (adj @ a)[has_nbr]
        else:
            raise ValueError(f"Unknown redistribution mode: {mode}")

    denom = a @ (w_arr * w_arr)
    active_mask = denom > 1e-4
    needs_fb = (~active_mask) & (np.linalg.norm(residual_push, axis=1) > 1e-4)
    has_needs_fb = bool(np.any(needs_fb))

    for k, s_name in enumerate(eligible):
        w = float(w_arr[k])
        col = np.zeros(n_verts, dtype=np.float32)
        col[active_mask] = (w * a[active_mask, k]) / denom[active_mask]
        if has_needs_fb:
            if s_name in breast_fb and br_w_sq > 1e-4:
                col[needs_fb & on_front_chest] = w / br_w_sq
            if s_name in belly_fb and be_w_sq > 1e-4:
                col[needs_fb & on_front_belly] = w / be_w_sq
            if s_name in back_fb and bk_w_sq > 1e-4:
                col[needs_fb & on_back] = w / bk_w_sq
        scales[:, k] = col
    if mode == "local_shares" and topo is not None and topo.get("adj_norm") is not None:
        # Compare normalized push shares only where both rows have a routed push.
        routed = has_push & active_mask
        adj = topo["adj_norm"]
        mass = adj @ routed.astype(np.float32)
        shares = scales * w_arr
        neighbor = (adj @ np.where(routed[:, None], shares, 0.)) / np.maximum(mass[:, None], 1e-8)
        gap = np.abs(shares - neighbor).sum(axis=1)
        limit = .25
        change = routed & (mass > 1e-8) & (gap > limit)
        blend = 1. - limit / gap[change]
        # Blend scale vectors directly to preserve weights, including signed weights.
        mean_scales = (adj @ np.where(routed[:, None], scales, 0.)) / np.maximum(mass[:, None], 1e-8)
        scales[change] += blend[:, None] * (mean_scales[change] - scales[change])
    return scales


def make_shadow_calibrate(morph, mode, blocked=None, isotropic_clip=False, tube_exempt_fix=False):
    """Build a calibrate_stacked_stress_pose replacement matching MorphEngine H9b.

    Only the redistribution scale computation differs when mode != 'h9b',
    Tier 3 sliders are excluded from eligible when blocked is supplied,
    low-weight clipping is isotropic when isotropic_clip is True, and
    tube_couples also respects bridge_exempt/wrap_exempt when tube_exempt_fix is True.
    """
    def shadow_calibrate(
        self, armor_verts, armor_normals, armor_tris, topo, binding,
        shape_deltas_dict, pose_key, pose_weights, target_slider_names,
        min_weight=morph.STRESS_TARGET_MIN_WEIGHT,
    ):
        self.last_modified_sliders = frozenset()
        self.last_final_check = None
        eligible = [
            s for s in target_slider_names
            if s in shape_deltas_dict and s in pose_weights
            and float(pose_weights[s]) >= min_weight and s in self.ref.slider_deltas
            and (not blocked or s not in blocked)
        ]
        if not eligible:
            return 0, 0

        knot_exempt = self._get_cleav_knot_mask(armor_verts, topo)
        bridge_exempt, _ = self._get_cleav_bridge_components(armor_verts, topo)
        wrap_exempt = self._get_wrap_mask(armor_verts, shape_deltas_dict)
        body_surf = self._get_stress_pose_body(pose_key, pose_weights)
        sv_cache = binding.setdefault("_svec_cache", {})
        s_vecs = []
        for s in eligible:
            if s not in sv_cache:
                d_v = morph.interp_bound(binding, self.ref.slider_deltas[s]).astype(np.float32)
                d_v = morph.smooth_deltas_cohesive(d_v, topo, iterations=6, factor=0.45)
                if morph.ENABLE_CLOSED_CHARM_FIX:
                    d_v = morph.rigidify_deltas(d_v, topo, binding=binding)
                sv_cache[s] = d_v
            s_vecs.append(sv_cache[s])

        w_arr = np.array([float(pose_weights[s]) for s in eligible], dtype=np.float32)
        breast_fb = [s for s in ("Breasts", "BreastsNewSH", "DoubleMelon", "BreastCenter", "BVoreL", "BVoreR") if s in eligible]
        belly_fb = [s for s in ("BigBelly", "Giant belly (coldsteelj)", "Vore prey belly") if s in eligible]
        back_fb = [s for s in ("BigTorso", "Back", "Hips", "ChubbyButt", "AppleCheeks") if s in eligible]
        br_w_sq = sum(float(pose_weights[s]) ** 2 for s in breast_fb)
        be_w_sq = sum(float(pose_weights[s]) ** 2 for s in belly_fb)
        bk_w_sq = sum(float(pose_weights[s]) ** 2 for s in back_fb)
        on_front_chest = (armor_verts[:, 1] >= -0.5) & (armor_verts[:, 2] >= self.ref.chest_z_min - 4.0)
        on_front_belly = (armor_verts[:, 1] >= -0.5) & (~on_front_chest)
        on_back = armor_verts[:, 1] < -0.5

        tube_couples = self._get_tube_couples(armor_verts, topo, binding, armor_normals=armor_normals)
        if tube_couples is not None:
            blocked_tc = np.zeros(len(armor_verts), dtype=bool)
            if knot_exempt is not None:
                blocked_tc |= knot_exempt
            if tube_exempt_fix:
                if bridge_exempt is not None:
                    blocked_tc |= bridge_exempt
                if wrap_exempt is not None:
                    blocked_tc |= wrap_exempt
            if np.any(blocked_tc):
                keep_tc = (~blocked_tc[tube_couples[0]]) & (~blocked_tc[tube_couples[1]])
                tube_couples = (tube_couples[0][keep_tc], tube_couples[1][keep_tc]) if np.any(keep_tc) else None

        total_moved, modified_sliders = 0, set()
        for _pass in range(2):
            armor_stack = morph.stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            residual_push, moved_count = self._compute_pushout_vector(
                armor_verts, armor_normals, armor_tris, topo, binding,
                body_surf, armor_verts + armor_stack, max_push=12.0, max_step=4.0,
                num_iters=4, full_edge_sampling=True, smooth_outliers=True,
            )
            if _pass == 0:
                total_moved = moved_count
            if np.max(np.abs(residual_push)) < 1e-3:
                break

            r_hat = morph.normalize_rows(residual_push)
            align_cols = [
                np.maximum(0.0, np.einsum("ij,ij->i", s_vecs[k], r_hat)).astype(np.float32)
                for k in range(len(eligible))
            ]
            a_mat = np.column_stack(align_cols)
            scales = redistribution_scales(
                a_mat, w_arr, residual_push, eligible, topo, mode,
                breast_fb, belly_fb, back_fb,
                br_w_sq, be_w_sq, bk_w_sq,
                on_front_chest, on_front_belly, on_back,
            )

            for k, s_name in enumerate(eligible):
                w = float(w_arr[k])
                delta_add = residual_push * scales[:, k : k + 1]
                if w < 0.50:
                    lim = max(2.5, 2.0 / max(w, 0.20))
                    if isotropic_clip:
                        norms = np.linalg.norm(delta_add, axis=1, keepdims=True)
                        delta_add = delta_add * np.minimum(1.0, lim / np.maximum(norms, 1e-12))
                    else:
                        delta_add = np.clip(delta_add, -lim, lim)
                if np.max(np.abs(delta_add)) > 1e-6:
                    if tube_couples is not None:
                        c_in, c_out = tube_couples
                        out_bigger = np.linalg.norm(delta_add[c_out], axis=1) > np.linalg.norm(delta_add[c_in], axis=1)
                        if np.any(out_bigger):
                            delta_add[c_in[out_bigger]] = delta_add[c_out[out_bigger]]
                    shape_deltas_dict[s_name] += delta_add
                    modified_sliders.add(s_name)

        front_chest = self._front_chest_mask(armor_verts, x_limit=4.5)
        if knot_exempt is not None:
            front_chest &= (~knot_exempt)
        if bridge_exempt is not None:
            front_chest &= (~bridge_exempt)
        if wrap_exempt is not None:
            front_chest &= (~wrap_exempt)

        if np.any(front_chest):
            armor_stack = morph.stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
            x_stack = armor_verts[:, 0] + armor_stack[:, 0]
            center_cushion = 0.05
            left_x = front_chest & (armor_verts[:, 0] < -0.05) & (x_stack > center_cushion)
            right_x = front_chest & (armor_verts[:, 0] > 0.05) & (x_stack < -center_cushion)
            crossed = left_x | right_x
            if np.any(crossed):
                dx_fix = np.zeros(len(armor_verts), dtype=np.float32)
                dx_fix[left_x] = center_cushion - x_stack[left_x]
                dx_fix[right_x] = -center_cushion - x_stack[right_x]
                inward_sign = np.where(armor_verts[:, 0] < 0.0, 1.0, -1.0).astype(np.float32)
                contribs = [np.maximum(0.0, inward_sign * shape_deltas_dict[s][:, 0]) for s in eligible]
                denom_x = np.zeros(len(armor_verts), dtype=np.float32)
                for w, c in zip(w_arr, contribs):
                    denom_x += float(w) * c
                has_c = crossed & (denom_x > 1e-4)
                no_c = crossed & (denom_x <= 1e-4)
                w_sq_sum = float(np.sum(w_arr * w_arr))
                for k, s_name in enumerate(eligible):
                    w = float(w_arr[k])
                    add_x = np.zeros(len(armor_verts), dtype=np.float32)
                    add_x[has_c] = dx_fix[has_c] * (contribs[k][has_c] / denom_x[has_c])
                    if w_sq_sum > 1e-4:
                        add_x[no_c] = dx_fix[no_c] * (w / w_sq_sum)
                    if np.max(np.abs(add_x)) > 1e-6:
                        shape_deltas_dict[s_name][:, 0] += add_x
                        modified_sliders.add(s_name)

        for s_name in sorted(modified_sliders):
            d = self.solve_cleavage_bridge(
                armor_verts, shape_deltas_dict[s_name], topo,
                binding=binding, apply_anchors=True,
                slider_name=s_name, preserve_push=True,
            )
            if morph.STRETCH_LIMIT_RATIO > 0 and topo is not None:
                d, _ = morph.limit_delta_stretch(armor_verts, topo, d, morph.STRETCH_LIMIT_RATIO, binding=binding)
            shape_deltas_dict[s_name] = morph.sync_seam_deltas(d, topo)

        spike_mods = self._limit_pose_spikes(
            armor_verts, topo, binding, shape_deltas_dict,
            eligible, pose_weights, body_surf, min_clear=0.55, iters=5,
            armor_normals=armor_normals, armor_tris=armor_tris,
        )
        if spike_mods:
            modified_sliders |= spike_mods

        new_stack = morph.stack_weighted_deltas(shape_deltas_dict, pose_weights, armor_verts)
        rem_push, remaining_clips = self._compute_pushout_vector(
            armor_verts, armor_normals, armor_tris, topo, binding,
            body_surf, armor_verts + new_stack, max_push=12.0, max_step=4.0,
            num_iters=1, full_edge_sampling=True,
        )
        _rm = np.linalg.norm(rem_push, axis=1)
        self.last_modified_sliders = frozenset(modified_sliders)
        self.last_final_check = (int(remaining_clips), float(_rm.max()) if len(_rm) else 0.0)
        return total_moved, remaining_clips

    return shadow_calibrate


def replay_with_mode(converter, morph, engine, sg, fields, editable, stress, *, mode, first_only=False, blocked=None, isotropic_clip=False, tube_exempt_fix=False):
    """Run Converter stress replay with the requested redistribution mode."""
    original_rounds = converter.run_stress_rounds
    shadow_fn = make_shadow_calibrate(
        morph, mode, blocked=blocked, isotropic_clip=isotropic_clip, tube_exempt_fix=tube_exempt_fix,
    )
    calls = 0

    def wrapped_rounds(local, *round_args):
        orig_calibrate = local.calibrate_stacked_stress_pose

        def dispatch(*args, **kwargs):
            nonlocal calls
            calls += 1
            if first_only and calls > 1:
                return orig_calibrate(*args, **kwargs)
            return shadow_fn(local, *args, **kwargs)

        with patch.object(local, "calibrate_stacked_stress_pose", new=dispatch):
            return original_rounds(local, *round_args)

    with redirect_stdout(io.StringIO()):
        out = ws5_upstream.replay(converter, engine, sg, fields, editable, stress, rounds=wrapped_rounds)
    return out, calls


def summarize_scores(poses, label):
    """Aggregate sums for count metrics and maxima for continuous worst-case metrics."""
    h9b = {m: sum(row["h9b"][m] for row in poses.values()) for m in SUM_MEASURES}
    cand = {m: sum(row[label][m] for row in poses.values()) for m in SUM_MEASURES}
    for m in MAX_MEASURES:
        h9b[m] = max(row["h9b"][m] for row in poses.values())
        cand[m] = max(row[label][m] for row in poses.values())
    return h9b, cand


def format_compact_table(trial_name, result):
    """Format a small, non-scrolling console summary block (<= 14 lines)."""
    h9b = result["h9b_summary"]
    cand = result["candidate_summary"]
    no_t3 = " no_t3=True" if result.get("exclude_tier3") else ""
    pin_t3 = " pin_t3=True" if result.get("pinned_tier3_fields") else ""
    lines = [
        f"  [{trial_name}] mode={result['mode']} first_only={result['first_only']}{no_t3}{pin_t3} "
        f"calls={result['calibration_calls']} changed={len(result['changed_sliders'])} "
        f"verdict={result['outcome_tag']}",
        f"  {'Metric':<18} {'H9b':>10} {'Trial':>10} {'Delta':>10}  {'RegPoses':>8}",
    ]
    reg = result["judge_regressions"]
    for key in ("pen_confirmed", "pen_tris", "body_poke", "pen_max",
                "spike_verts", "fold_tris", "mid_cross", "stretch_edges",
                "worst_edge_stretch"):
        a, b = h9b[key], cand[key]
        if isinstance(a, float) or isinstance(b, float):
            lines.append(f"  {key:<18} {a:>10.3f} {b:>10.3f} {b - a:>+10.3f}  {len(reg.get(key, [])):>8d}")
        else:
            lines.append(f"  {key:<18} {a:>10d} {b:>10d} {b - a:>+10d}  {len(reg.get(key, [])):>8d}")
    audit = result["raw_vertex_audit"]
    lines.append(
        f"  audit: new_raw={audit['new_raw_vertex_confirmed']} "
        f"tucked_worse={audit['tucked_vertex_depth_worsened']} "
        f"slider_geom_reg={len(result['individual_slider_geometry_regressions'])} "
        f"tier3_suppressed={len(result['tier3_changes_suppressed'])}"
    )
    return "\n".join(lines)


def classify(h9b, cand, raw_audit, slider_reg, tier3_suppressed):
    clip_worse = cand["pen_confirmed"] > h9b["pen_confirmed"] or cand["body_poke"] > h9b["body_poke"]
    clip_better = cand["pen_confirmed"] < h9b["pen_confirmed"] or cand["body_poke"] < h9b["body_poke"]
    dist_better = (
        cand["fold_tris"] < h9b["fold_tris"]
        or cand["mid_cross"] < h9b["mid_cross"]
        or cand["worst_edge_stretch"] < h9b["worst_edge_stretch"] - 1e-3
    )
    dist_worse = (
        cand["fold_tris"] > h9b["fold_tris"]
        or cand["spike_verts"] > h9b["spike_verts"]
        or cand["worst_edge_stretch"] > h9b["worst_edge_stretch"] + 1e-3
    )
    if (not clip_worse and not dist_worse and (clip_better or dist_better)
            and raw_audit["new_raw_vertex_confirmed"] == 0
            and raw_audit["tucked_vertex_depth_worsened"] == 0
            and not slider_reg and not tier3_suppressed):
        return "shadow_pass"
    if clip_better and dist_better:
        return "mixed_improved_both"
    if dist_better and not dist_worse:
        return "less_distortion_more_clip" if clip_worse else "less_distortion"
    if clip_better and not clip_worse:
        return "less_clip_more_distortion" if dist_worse else "less_clip"
    return "mixed_or_worse"


def run(state, probe, trial_name):
    if trial_name not in TRIAL_MODES:
        raise ValueError(f"Unknown P19 trial: {trial_name}")
    cfg = TRIAL_MODES[trial_name]
    capture, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    converter, morph, metrics = probe.Converter, probe.MorphEngine, probe.Metrics
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}

    # First verify our shadow wrapper reproduces H9b bitwise when mode='h9b'.
    control_check, _ = replay_with_mode(
        converter, morph, capture["engine"], pre_sg, pre_fields, editable, capture["stress"],
        mode="h9b", first_only=False,
    )
    ws5_upstream.require_parity(control_check, capture["legacy"])

    # Run the isolated single-factor redistribution trial.
    exclude_tier3 = bool(cfg.get("exclude_tier3", False))
    pin_tier3 = bool(cfg.get("pin_tier3", False))
    isotropic_clip = bool(cfg.get("isotropic_clip", False))
    tube_exempt_fix = bool(cfg.get("tube_exempt_fix", False))
    pinned = {s: capture["legacy"][s] for s in editable & blocked} if pin_tier3 else {}
    pre_fields.update(pinned)
    replayed, calls = replay_with_mode(
        converter, morph, capture["engine"], pre_sg, pre_fields, editable - pinned.keys(), capture["stress"],
        mode=cfg["mode"], first_only=cfg["first_only"],
        blocked=blocked if exclude_tier3 else None,
        isotropic_clip=isotropic_clip,
        tube_exempt_fix=tube_exempt_fix,
    )
    if any(not np.array_equal(replayed[s], field) for s, field in pinned.items()):
        raise ValueError("Stress replay changed a pinned Tier 3 field")
    final, changes = context.materialize(
        replayed, capture["fields"], capture["legacy"], cloth["fields"], editable, blocked,
        cloth["xf"], morph, retained_authored=state["retained_authored"],
    )
    sg_disk = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
    label = trial_name.lower()
    score = ws5_upstream.evaluate(
        SimpleNamespace(ref=body), sg_disk, cloth["fields"], final,
        capture["guards"], scoring, metrics, morph.stack_weighted_deltas, probe.judge_snapshot,
        candidate_label=label, measures_to_score=MEASURES,
    )
    h9b_summary, cand_summary = summarize_scores(score["poses"], label)
    tag = classify(
        h9b_summary, cand_summary, score["raw_vertex_audit"],
        score["individual_slider_geometry_regressions"], changes["tier3_changes_suppressed"],
    )
    endpoints = {
        key: {
            "h9b": score["poses"][key]["h9b"],
            label: score["poses"][key][label],
        }
        for key in ("BustierXL@1", "PlusOnBaphomet@1", "WinterOnBustierExact@1", "PlusOnBaphometExact@1")
        if key in score["poses"]
    }
    result = dict(
        selected="h9b",
        reason="scored_shadow_candidate",
        hypothesis=cfg["hypothesis"],
        mode=cfg["mode"],
        first_only=cfg["first_only"],
        exclude_tier3=exclude_tier3,
        pinned_tier3_fields=sorted(pinned),
        calibration_calls=calls,
        wrapper_parity=True,
        outcome_tag=tag,
        h9b_summary=h9b_summary,
        candidate_summary=cand_summary,
        endpoint_focus=endpoints,
        changed_sliders=changes["changed_sliders"],
        tier3_changes_suppressed=changes["tier3_changes_suppressed"],
        judge_regressions=score["judge_regressions"],
        raw_vertex_audit=score["raw_vertex_audit"],
        individual_slider_geometry_regressions=score["individual_slider_geometry_regressions"],
        poses=score["poses"],
    )
    if trial_name == "stress-local-routing":
        result["stress_distortion"] = stress_distortion_panel(state, probe, replayed, final)
    return result


def stress_distortion_panel(state, probe, replayed, final):
    """Count retained stress additions and lost H9b repairs at matching IDs."""
    from ws5_native_distortion import distortion_masks

    capture, cloth = state["capture"], state["cloth"]
    verts = cloth["v"]
    sg = SimpleNamespace(verts=verts, tris=cloth["t_active"])
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    edges = np.column_stack(metrics.unique_edges(sg.tris))
    pre = state["completed_pre"]
    editable = capture["editable"]
    post_control = {**pre, **{s: capture["legacy"][s] for s in editable}}
    post_trial = {**pre, **{s: replayed[s] for s in editable}}
    rows = {}
    for guard in capture["guards"]:
        weights = guard["weights"]
        masks = [distortion_masks(sg, edges, (verts.astype(float) + stack(fields, weights, verts))
                                  .astype(verts.dtype), metrics)[0]
                 for fields in (pre, post_control, post_trial, cloth["fields"], final)]
        rows[guard["pose_key"]] = {}
        for kind in masks[0]:
            before, old_post, new_post, old_disk, new_disk = [m[kind] for m in masks]
            rows[guard["pose_key"]][kind] = dict(
                h9b_introduced=int((~before & old_post & old_disk).sum()),
                trial_introduced=int((~before & new_post & new_disk).sum()),
                lost_h9b_repairs=int((before & ~old_disk & new_disk).sum()),
                disk_new=int((~old_disk & new_disk).sum()),
            )
    return dict(poses=rows, totals={
        kind: {measure: sum(row[kind][measure] for row in rows.values()) for measure in records}
        for kind, records in next(iter(rows.values())).items()})
