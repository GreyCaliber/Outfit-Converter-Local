"""Clean-room UBE Technique F diagnostic: EnvMap/EnvMask metal detection,
pre-stress 1/2/4 rigidification sweep, and residual burial localization on
verified matched Canary #2 captures.

Inspects each captured shape's source NIF shader/texture slots (read-only) for
environment maps (`EnvMap` / `EnvMask`) and measures connected-component sizing
(`solid` bbox diag <= 3.0u vs `smooth` > 3.0u).

Default Priority 2 sweep runs clean-room pre-stress rigidification before
`ws5_upstream.replay`, materializes editable deltas onto full serialized disk
fields (preserving all omitted fixed morphs), asserts exact disk parity on
control, and evaluates the strict shape no-harm gate (`newly_buried == 0`,
`deepened == 0`, `lost_meas == 0`):

  - control      : unmodified Canary #2 replay (asserts serialized disk parity)
  - pre_rigid1   : 1-round neighbor smoothing + solid similarity before replay
  - pre_rigid2   : 2-round neighbor smoothing + solid similarity before replay
  - pre_rigid4   : 4-round neighbor smoothing + solid similarity before replay

Optional `--include-post-rigid` also runs `solid_only`, `metal_rigid2`, and
`metal_rigid4` on post-replay editable fields (also materialized onto disk).

Clean-room implementation of the mathematical concepts; no GPL source copied.
Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or any
original mod folder. Preserves ws5_replay_cache validation strictly.
"""
import argparse
from contextlib import redirect_stdout
import copy
from datetime import datetime
import importlib
import io
import json
import os
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_matched_pose_diag as matched_diag
import ws5_ube_bc_screen as ube_bc


SOLID_BBOX_MAX = 3.0
PRE_STRESS_ROUNDS = (1, 2, 4)
DEFAULT_SMOOTH_ROUNDS = (2, 4)
SMOOTH_ALPHA = 0.5
MIN_COMPONENT_VERTS = 4
MIN_MOVED_NORM = 1e-4


def build_vertex_adjacency(n_verts, tris):
    """Build sorted unique undirected neighbor lists per vertex from triangles."""
    if n_verts <= 0:
        return []
    adj = [set() for _ in range(n_verts)]
    tris_arr = np.asarray(tris, dtype=np.int32)
    if len(tris_arr):
        for a, b, c in tris_arr.tolist():
            if 0 <= a < n_verts and 0 <= b < n_verts and 0 <= c < n_verts:
                adj[a].add(b)
                adj[a].add(c)
                adj[b].add(a)
                adj[b].add(c)
                adj[c].add(a)
                adj[c].add(b)
    return [np.fromiter(sorted(s), dtype=np.int32) for s in adj]


def _pad_local_neighbors(global_idx, adj):
    loc = {int(g): i for i, g in enumerate(global_idx.tolist())}
    rows = []
    max_deg = 1
    for g in global_idx.tolist():
        local_nbrs = [loc[int(nb)] for nb in adj[g].tolist() if int(nb) in loc]
        rows.append(local_nbrs)
        if len(local_nbrs) > max_deg:
            max_deg = len(local_nbrs)
    padded = np.full((len(global_idx), max_deg), -1, dtype=np.int32)
    for i, local_nbrs in enumerate(rows):
        if local_nbrs:
            padded[i, :len(local_nbrs)] = local_nbrs
    return padded


def classify_components(verts, tris, solid_max_extent=SOLID_BBOX_MAX, min_verts=MIN_COMPONENT_VERTS):
    """Partition mesh triangles into connected components tagged solid/smooth/skip."""
    verts_arr = np.asarray(verts, dtype=np.float64)
    n = len(verts_arr)
    adj = build_vertex_adjacency(n, tris)
    visited = np.zeros(n, dtype=bool)
    components = []
    skipped_verts = 0

    for seed in range(n):
        if visited[seed]:
            continue
        stack = [seed]
        visited[seed] = True
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nb in adj[cur].tolist():
                if not visited[nb]:
                    visited[nb] = True
                    stack.append(nb)
        idx = np.asarray(sorted(comp), dtype=np.int32)
        if len(idx) < min_verts:
            skipped_verts += len(idx)
            continue
        pts = verts_arr[idx]
        diag = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
        mode = "solid" if diag <= solid_max_extent else "smooth"
        components.append({
            "idx": idx,
            "mode": mode,
            "bbox_diag": round(diag, 4),
            "local_nbr": _pad_local_neighbors(idx, adj),
        })

    solid_count = sum(1 for c in components if c["mode"] == "solid")
    smooth_count = sum(1 for c in components if c["mode"] == "smooth")
    solid_verts = sum(len(c["idx"]) for c in components if c["mode"] == "solid")
    smooth_verts = sum(len(c["idx"]) for c in components if c["mode"] == "smooth")
    largest_diag = max((c["bbox_diag"] for c in components), default=0.0)
    summary = {
        "component_count": len(components),
        "solid_components": solid_count,
        "smooth_components": smooth_count,
        "solid_verts": solid_verts,
        "smooth_verts": smooth_verts,
        "skipped_verts": skipped_verts,
        "largest_bbox_diag": round(largest_diag, 4),
    }
    return components, adj, summary


def fit_similarity_deltas(rest_pts, deltas):
    """Best-fit uniform-scale proper rigid transform (s*R*x + t) via Kabsch SVD."""
    p = np.asarray(rest_pts, dtype=np.float64)
    d = np.asarray(deltas, dtype=np.float64)
    q = p + d
    if len(p) < 3 or np.max(np.abs(d)) <= 1e-12:
        return d.copy()
    mp = p.mean(axis=0)
    mq = q.mean(axis=0)
    a = p - mp
    b = q - mq
    denom = float(np.sum(a * a))
    if denom <= 1e-12:
        return np.broadcast_to((mq - mp)[None, :], p.shape).copy()
    cov = a.T @ b
    u, s_vals, vt = np.linalg.svd(cov)
    sign = 1.0 if np.linalg.det(vt.T @ u.T) >= 0.0 else -1.0
    corr = np.array([1.0, 1.0, sign], dtype=np.float64)
    r = (vt.T * corr) @ u.T
    scale = float(np.sum(s_vals * corr) / denom)
    if not np.isfinite(scale) or scale <= 0.0:
        return d.copy()
    fitted = scale * (a @ r.T) + mq
    return fitted - p


def smooth_component_deltas(deltas, local_nbr, rounds, alpha=SMOOTH_ALPHA, *, dir_preserve=False):
    """Uniform neighbor averaging of displacement deltas within one component."""
    cur = np.asarray(deltas, dtype=np.float64).copy()
    if rounds <= 0 or len(cur) == 0:
        return cur
    mask = (local_nbr >= 0).astype(np.float64)
    deg = np.maximum(mask.sum(axis=1, keepdims=True), 1.0)
    safe_idx = np.maximum(local_nbr, 0)
    has_nbr = (mask.sum(axis=1, keepdims=True) > 0.0)
    blend = float(alpha)
    for _ in range(int(rounds)):
        avg = (cur[safe_idx] * mask[..., None]).sum(axis=1) / deg
        nxt = np.where(has_nbr, (1.0 - blend) * cur + blend * avg, cur)
        if dir_preserve:
            old_mag = np.linalg.norm(cur, axis=1)
            active = old_mag > 1e-6
            if np.any(active):
                p_dirs = np.zeros_like(cur)
                p_dirs[active] = cur[active] / old_mag[active, None]
                new_proj = np.einsum("ij,ij->i", nxt, p_dirs)
                restore = active & (new_proj < old_mag)
                if np.any(restore):
                    nxt[restore] = nxt[restore] + (old_mag[restore] - new_proj[restore])[:, None] * p_dirs[restore]
        cur = nxt
    return cur


def rigidify_delta_array(
    rest_verts,
    deltas,
    components,
    *,
    smooth_rounds=4,
    alpha=SMOOTH_ALPHA,
    apply_smooth=True,
    dir_preserve=False,
):
    """Return rigidified copy of a single slider displacement field."""
    arr = np.asarray(deltas, dtype=np.float64)
    if not components or float(np.max(np.abs(arr))) <= 1e-12:
        return arr.copy()
    out = arr.copy()
    for comp in components:
        idx = comp["idx"]
        local_d = arr[idx]
        if float(np.max(np.abs(local_d))) <= 1e-12:
            continue
        if comp["mode"] == "solid":
            out[idx] = fit_similarity_deltas(rest_verts[idx], local_d)
        elif apply_smooth and smooth_rounds > 0:
            out[idx] = smooth_component_deltas(
                local_d, comp["local_nbr"], smooth_rounds, alpha=alpha, dir_preserve=dir_preserve
            )
    return out


def sync_coincident_delta(rest_verts, deltas, seam_tol=1e-4):
    """Keep exactly coincident rest vertices sharing identical deltas after edits."""
    out = np.asarray(deltas, dtype=np.float64).copy()
    if len(rest_verts) == 0:
        return out
    quant = np.round(np.asarray(rest_verts, dtype=np.float64) / seam_tol).astype(np.int64)
    buckets = {}
    for vi, key in enumerate(map(tuple, quant.tolist())):
        buckets.setdefault(key, []).append(vi)
    for idxs in buckets.values():
        if len(idxs) > 1:
            arr_i = np.asarray(idxs, dtype=np.int32)
            out[arr_i] = out[arr_i].mean(axis=0)
    return out


def rigidify_editable_fields(
    rest_verts,
    fields,
    editable_sliders,
    excluded_sliders,
    components,
    *,
    smooth_rounds=4,
    alpha=SMOOTH_ALPHA,
    apply_smooth=True,
    sync_seams=True,
    dir_preserve=False,
):
    """Apply clean-room rigidification only to editable non-excluded fields."""
    out = {}
    changed_sliders = 0
    for name, raw in fields.items():
        if name not in editable_sliders or name in excluded_sliders:
            out[name] = raw.copy()
            continue
        cand = rigidify_delta_array(
            rest_verts, raw, components,
            smooth_rounds=smooth_rounds, alpha=alpha,
            apply_smooth=apply_smooth, dir_preserve=dir_preserve,
        )
        if not np.array_equal(cand, np.asarray(raw, dtype=np.float64)):
            if sync_seams:
                cand = sync_coincident_delta(rest_verts, cand)
            cand = cand.astype(raw.dtype)
            if not np.array_equal(cand, raw):
                changed_sliders += 1
            out[name] = cand
        else:
            out[name] = raw.copy()
    return out, changed_sliders


def measure_displacement_relief(deltas, adj, moved_thresh=MIN_MOVED_NORM):
    """RMS high-frequency displacement residual |d - mean_nbr(d)| on moved verts."""
    d = np.asarray(deltas, dtype=np.float64)
    if len(d) == 0:
        return 0.0
    moved = np.linalg.norm(d, axis=1) > moved_thresh
    if not np.any(moved):
        return 0.0
    sq_sum = 0.0
    count = 0
    for vi in np.flatnonzero(moved).tolist():
        nbrs = adj[vi]
        if len(nbrs) == 0:
            continue
        diff = d[vi] - d[nbrs].mean(axis=0)
        sq_sum += float(np.dot(diff, diff))
        count += 1
    if count == 0:
        return 0.0
    return float(np.sqrt(sq_sum / count))


def _relief_reduction_pct(ctrl_val, arm_val):
    if ctrl_val <= 1e-12:
        return 0.0
    return round(100.0 * (arm_val - ctrl_val) / ctrl_val, 2)


def _signed_on_body_tri(metrics_mod, point, surface, tri_idx):
    indices = surface.tris[int(tri_idx)]
    corners = surface.verts[indices]
    pt = np.asarray(point, dtype=np.float64).reshape(1, 3)
    closest, a, b, c = metrics_mod.closest_points_on_triangles(
        pt,
        corners[None, 0, None],
        corners[None, 1, None],
        corners[None, 2, None],
    )
    bary = np.array([float(a.ravel()[0]), float(b.ravel()[0]), float(c.ravel()[0])], dtype=np.float64)
    normal = bary @ surface.vert_normals[indices]
    norm_len = float(np.linalg.norm(normal))
    if norm_len < 1e-8:
        normal = surface.face_normals[int(tri_idx)]
    else:
        normal = normal / norm_len
    return float(np.dot(pt[0] - closest[0, 0], normal))


def attribute_harm_witnesses(
    metrics_mod,
    rest_verts,
    pose_by_key,
    pose_surfs,
    stack_fn,
    pre_ctrl_fields,
    pre_arm_fields,
    post_ctrl_fields,
    post_arm_fields,
    top_harmed,
    *,
    eps=0.05,
    max_items=6,
):
    """Distinguish pre-stress shrinkage from discrete pushout/triangle bifurcation."""
    witnesses = []
    for entry in (top_harmed or [])[:max_items]:
        vi = int(entry["vid"])
        pk = entry["worst_pose"]
        spec = pose_by_key.get(pk)
        surf = pose_surfs.get(pk)
        if spec is None or surf is None:
            continue
        w = spec["weights"]
        pt0 = np.asarray(rest_verts[vi], dtype=np.float64)
        pre_c = pt0 + np.asarray(stack_fn(pre_ctrl_fields, w, rest_verts)[vi], dtype=np.float64)
        pre_a = pt0 + np.asarray(stack_fn(pre_arm_fields, w, rest_verts)[vi], dtype=np.float64)
        post_c = pt0 + np.asarray(stack_fn(post_ctrl_fields, w, rest_verts)[vi], dtype=np.float64)
        post_a = pt0 + np.asarray(stack_fn(post_arm_fields, w, rest_verts)[vi], dtype=np.float64)

        q_pre_c = metrics_mod.query_signed_distance(pre_c[None, :], surf, eps=eps)
        q_pre_a = metrics_mod.query_signed_distance(pre_a[None, :], surf, eps=eps)
        q_post_c = metrics_mod.query_signed_distance(post_c[None, :], surf, eps=eps)
        q_post_a = metrics_mod.query_signed_distance(post_a[None, :], surf, eps=eps)

        tri_c = int(q_post_c["nearest_tri"][0])
        tri_a = int(q_post_a["nearest_tri"][0])
        pre_move = float(np.linalg.norm(pre_a - pre_c))
        post_move = float(np.linalg.norm(post_a - post_c))
        pre_sd_c = float(q_pre_c["signed_dist"][0])
        pre_sd_a = float(q_pre_a["signed_dist"][0])
        post_sd_c = float(q_post_c["signed_dist"][0])
        post_sd_a = float(q_post_a["signed_dist"][0])
        old_tri_sd = _signed_on_body_tri(metrics_mod, post_a, surf, tri_c)
        switched = tri_c != tri_a
        if post_move > max(0.5, 3.0 * pre_move) or (switched and old_tri_sd >= -0.05 and post_sd_a < -0.05):
            cause = "pushout_bifurcation"
        else:
            cause = "pre_stress_shrinkage"

        witnesses.append({
            "vid": vi,
            "pose": pk,
            "pre_sd_ctrl": round(pre_sd_c, 4),
            "pre_sd_arm": round(pre_sd_a, 4),
            "post_sd_ctrl": round(post_sd_c, 4),
            "post_sd_arm": round(post_sd_a, 4),
            "pre_move": round(pre_move, 4),
            "post_move": round(post_move, 4),
            "tri_ctrl": tri_c,
            "tri_arm": tri_a,
            "tri_switched": switched,
            "old_tri_sd_at_arm": round(old_tri_sd, 4),
            "cause": cause,
        })
    return witnesses


_REAL_NIF_FILE_CLS = None


def _resolve_nif_file_cls(morph):
    """Return real NifFile class even when ws5_cached stubbed morph.pynifly."""
    global _REAL_NIF_FILE_CLS
    cls = getattr(getattr(morph, "pynifly", None), "NifFile", None)
    if cls is not None:
        return cls
    if _REAL_NIF_FILE_CLS is not None:
        return _REAL_NIF_FILE_CLS
    for sub in (ROOT / "io_scene_nifly", ROOT / "io_scene_nifly" / "pyn"):
        if sub.exists():
            sub_str = str(sub)
            if sub_str not in sys.path:
                sys.path.insert(0, sub_str)
            if hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(sub_str)
                except OSError:
                    pass
    for key in ("pyn", "pyn.pynifly", "pynifly"):
        existing = sys.modules.get(key)
        if existing is not None and not getattr(existing, "__file__", None):
            sys.modules.pop(key, None)
    mod = importlib.import_module("pyn.pynifly")
    _REAL_NIF_FILE_CLS = mod.NifFile
    return _REAL_NIF_FILE_CLS


def inspect_source_nif_material(converter, morph, target):
    """Read-only inspection of source NIF EnvMap/EnvMask textures & shader metadata."""
    info = {
        "source_nif": None,
        "found_shape": False,
        "nif_shape_name": None,
        "textures": {},
        "env_slots": {},
        "has_env_map": False,
        "has_env_mask": False,
        "is_metal_env": False,
        "shader_type": None,
        "shader_flags1": None,
        "shader_flags2": None,
        "error": None,
    }
    try:
        osp_path = Path(target["osp"])
        ss_names = set(target.get("slidersets") or ())
        root = converter.parse_xml_safe(str(osp_path)).getroot()
        sset = next(
            (s for s in root.findall("SliderSet") if not ss_names or s.get("name") in ss_names),
            None,
        )
        if sset is None:
            info["error"] = f"SliderSet not found in {osp_path}"
            return info
        sd_root = osp_path.parent.parent / "ShapeData"
        folder, source, _ = converter.sset_osd_paths(sset)
        nif_path = sd_root / folder / source
        info["source_nif"] = str(nif_path)
        if not nif_path.is_file():
            info["error"] = f"Missing source NIF: {nif_path}"
            return info

        target_name = target["shape"]
        nif_shape_candidates = {target_name}
        for sh in sset.findall("Shape"):
            if sh.get("target") == target_name and sh.text:
                nif_shape_candidates.add(sh.text)
            if sh.text == target_name:
                nif_shape_candidates.add(sh.text)

        nif_file_cls = _resolve_nif_file_cls(morph)
        nif = nif_file_cls(str(nif_path))
        matched = next((s for s in nif.shapes if s.name in nif_shape_candidates), None)
        if matched is None:
            info["error"] = f"Shape {sorted(nif_shape_candidates)} not in {nif_path.name}"
            return info

        info["found_shape"] = True
        info["nif_shape_name"] = matched.name
        tex_raw = getattr(matched, "textures", None) or {}
        textures = {str(k): (str(v) if v is not None else "") for k, v in tex_raw.items()}
        env_slots = {k: v for k, v in textures.items() if "env" in k.lower() and v}
        has_env_map = bool(textures.get("EnvMap", "").strip())
        has_env_mask = bool(textures.get("EnvMask", "").strip())
        info["textures"] = textures
        info["env_slots"] = env_slots
        info["has_env_map"] = has_env_map
        info["has_env_mask"] = has_env_mask
        info["is_metal_env"] = bool(has_env_map or has_env_mask or env_slots)

        shader = getattr(matched, "shader", None)
        if shader is not None:
            for attr, key in (
                ("shader_type", "shader_type"),
                ("shader_flags1", "shader_flags1"),
                ("shader_flags2", "shader_flags2"),
            ):
                val = getattr(shader, attr, None)
                if val is not None:
                    info[key] = str(val)
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def run_capture(folder, verify_zaps, archived_selection, *, solid_max_extent=SOLID_BBOX_MAX,
                pre_rounds=PRE_STRESS_ROUNDS, include_post_rigid=False,
                include_dir_preserve=False, trace_bifurcation=False,
                include_pre_replay=False, inspect_only=False, allow_non_c2=False):
    import ws5_native_context
    import ws5_pass_a_screen as pass_a
    import ws5_quality_review as quality
    import ws5_upstream

    if include_pre_replay and not pre_rounds:
        pre_rounds = (4,)

    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    converter, morph, metrics_mod = probe.Converter, probe.MorphEngine, probe.Metrics
    actual_cfg = ube_bc.check_canary2_config(converter, morph, allow_non_c2=allow_non_c2)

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
    capture = state["capture"]
    guards = capture["guards"]
    rest_verts = cloth["v"].astype(np.float64)
    tris = cloth["t_active"]

    material = inspect_source_nif_material(converter, morph, target)
    components, adj, comp_summary = classify_components(
        rest_verts, tris, solid_max_extent=solid_max_extent
    )
    if inspect_only:
        return {
            "capture": folder.name,
            "shape": sname,
            "sliderset": sset,
            "config": actual_cfg,
            "zaps": zaps,
            "material": material,
            "components": comp_summary,
            "seconds": round(perf_counter() - started, 3),
            "peak_rss_bytes": ube_bc.peak_rss_bytes(),
            "arms": {},
        }

    editable = set(capture["editable"])
    excluded = set(ws5_native_context.tier3_sliders(capture["stress"]))

    ctrl_replayed, ctrl_stats = ube_bc.replay_arm(converter, morph, metrics_mod, state, arm="control")
    ws5_upstream.require_parity(ctrl_replayed, capture["legacy"])
    ctrl_fields, ctrl_mat = ube_bc.materialize_candidate_fields(
        ws5_native_context, state, morph, ctrl_replayed
    )
    ube_bc.require_disk_parity(ctrl_fields, cloth["fields"], label=f"{sname}:control")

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
    focus_specs = matched_diag._match_pose_specs(guards, matched_diag.FOUR_ENDPOINTS)
    focus_poses = [spec["pose_key"] for spec in focus_specs]

    def mean_focus_relief(fields):
        vals = []
        for spec in focus_specs:
            d = morph.stack_weighted_deltas(fields, spec["weights"], rest_verts)
            vals.append(measure_displacement_relief(d, adj))
        return float(np.mean(vals)) if vals else 0.0

    ctrl_scores = score_fields(ctrl_fields)
    ctrl_relief = mean_focus_relief(ctrl_fields)
    ctrl_sd = {
        spec["pose_key"]: metrics_mod.query_signed_distance(
            rest_verts + morph.stack_weighted_deltas(ctrl_fields, spec["weights"], rest_verts),
            pose_surfs[spec["pose_key"]],
            eps=eps_val,
        )["signed_dist"]
        for spec in guards
    }
    ctrl_sum = ube_bc._summarize_guard_panel(ctrl_scores)

    arm_reports = {
        "control": {
            "seconds": round(perf_counter() - started, 3),
            "disk_parity_verified": True,
            "materialization": ctrl_mat,
            "changed_sliders": 0,
            "relief_rms": round(ctrl_relief, 5),
            "relief_pct_vs_ctrl": 0.0,
            "summary": ctrl_sum,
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
                "top_harmed_verts": [],
            },
            "shape_guard_passed": True,
            "stats": ctrl_stats,
        }
    }

    pose_by_key = {spec["pose_key"]: spec for spec in guards}

    def evaluate_arm(name, arm_fields, changed_sliders, elapsed, *, mat_info=None, pre_fields=None):
        arm_scores = score_fields(arm_fields)
        arm_relief = mean_focus_relief(arm_fields)
        arm_sd = {
            spec["pose_key"]: metrics_mod.query_signed_distance(
                rest_verts + morph.stack_weighted_deltas(arm_fields, spec["weights"], rest_verts),
                pose_surfs[spec["pose_key"]],
                eps=eps_val,
            )["signed_dist"]
            for spec in guards
        }
        no_harm = ube_bc.evaluate_shape_no_harm_detailed(
            ctrl_sd, arm_sd, ctrl_scores, arm_scores, guard_keys
        )
        if trace_bifurcation and pre_fields is not None and no_harm.get("top_harmed_verts"):
            no_harm["witnesses"] = attribute_harm_witnesses(
                metrics_mod, rest_verts, pose_by_key, pose_surfs,
                morph.stack_weighted_deltas, capture["fields"], pre_fields,
                ctrl_fields, arm_fields, no_harm["top_harmed_verts"],
                eps=eps_val,
            )
        arm_sum = ube_bc._summarize_guard_panel(arm_scores)
        arm_reports[name] = {
            "seconds": round(elapsed, 3),
            "disk_parity_verified": True,
            "materialization": mat_info or {},
            "changed_sliders": int(changed_sliders),
            "relief_rms": round(arm_relief, 5),
            "relief_pct_vs_ctrl": _relief_reduction_pct(ctrl_relief, arm_relief),
            "summary": arm_sum,
            "delta_vs_control": {k: arm_sum["totals"][k] - ctrl_sum["totals"][k] for k in ube_bc.SUM_KEYS},
            "matched_poses": {pk: arm_scores[pk] for pk in focus_poses if pk in arm_scores},
            "no_harm_vs_control": no_harm,
            "shape_guard_passed": no_harm["passed"],
        }

    # Priority 2 (default): clean-room pre-stress rigidification sweep (1, 2, 4 rounds) before ws5_upstream.replay.
    for r_cnt in tuple(pre_rounds):
        t0 = perf_counter()
        pre_rigid, pre_chg = rigidify_editable_fields(
            rest_verts, capture["fields"], editable, excluded, components,
            smooth_rounds=int(r_cnt), apply_smooth=(int(r_cnt) > 0),
        )
        pre_sg = copy.deepcopy(capture["pre_sg"])
        engine = pass_a.make_engine(morph, state)
        with redirect_stdout(io.StringIO()):
            replayed_pre = ws5_upstream.replay(
                converter, engine, pre_sg, pre_rigid, editable, capture["stress"]
            )
        arm_fields, mat_info = ube_bc.materialize_candidate_fields(
            ws5_native_context, state, morph, replayed_pre
        )
        evaluate_arm(
            f"pre_rigid{int(r_cnt)}", arm_fields, pre_chg, perf_counter() - t0,
            mat_info=mat_info, pre_fields=pre_rigid,
        )

    if include_dir_preserve:
        t0 = perf_counter()
        pre_dir, pre_dir_chg = rigidify_editable_fields(
            rest_verts, capture["fields"], editable, excluded, components,
            smooth_rounds=1, apply_smooth=True, dir_preserve=True,
        )
        pre_sg = copy.deepcopy(capture["pre_sg"])
        engine = pass_a.make_engine(morph, state)
        with redirect_stdout(io.StringIO()):
            replayed_dir = ws5_upstream.replay(
                converter, engine, pre_sg, pre_dir, editable, capture["stress"]
            )
        arm_fields, mat_info = ube_bc.materialize_candidate_fields(
            ws5_native_context, state, morph, replayed_dir
        )
        evaluate_arm(
            "pre_rigid1_dir", arm_fields, pre_dir_chg, perf_counter() - t0,
            mat_info=mat_info, pre_fields=pre_dir,
        )

    # Optional legacy comparison arms on post-replay editable fields (also materialized onto disk).
    if include_post_rigid:
        t0 = perf_counter()
        solid_replayed, solid_chg = rigidify_editable_fields(
            rest_verts, ctrl_replayed, editable, excluded, components,
            smooth_rounds=0, apply_smooth=False,
        )
        solid_fields, solid_mat = ube_bc.materialize_candidate_fields(
            ws5_native_context, state, morph, solid_replayed
        )
        evaluate_arm("solid_only", solid_fields, solid_chg, perf_counter() - t0, mat_info=solid_mat)

        for r_cnt in DEFAULT_SMOOTH_ROUNDS:
            t0 = perf_counter()
            cand_replayed, cand_chg = rigidify_editable_fields(
                rest_verts, ctrl_replayed, editable, excluded, components,
                smooth_rounds=r_cnt, apply_smooth=True,
            )
            cand_fields, cand_mat = ube_bc.materialize_candidate_fields(
                ws5_native_context, state, morph, cand_replayed
            )
            evaluate_arm(f"metal_rigid{r_cnt}", cand_fields, cand_chg, perf_counter() - t0, mat_info=cand_mat)

    return {
        "capture": folder.name,
        "shape": sname,
        "sliderset": sset,
        "config": actual_cfg,
        "orig_fields_loaded": orig_fields is not None,
        "scoring_mode": "serialized_materialized_disk",
        "guard_count": len(guards),
        "zaps": zaps,
        "material": material,
        "components": comp_summary,
        "seconds": round(perf_counter() - started, 3),
        "peak_rss_bytes": ube_bc.peak_rss_bytes(),
        "arms": arm_reports,
    }


def print_report(results, arm_order):
    print("=== Source NIF EnvMap / EnvMask Inspection ===")
    m_hdr = f"{'Shape':20} {'Metal':5} {'EnvMap':6} {'EnvMsk':6} | {'Comp':>4} {'Solid':>5} {'Smth':>4} {'Skip':>4} {'MaxDiag':>7}"
    print(m_hdr)
    print("-" * len(m_hdr))
    for item in results:
        mat = item["material"]
        cs = item["components"]
        metal = "YES" if mat["is_metal_env"] else ("ERR" if mat["error"] else "no")
        em = "yes" if mat["has_env_map"] else "no"
        ek = "yes" if mat["has_env_mask"] else "no"
        print(
            f"{item['shape'][:20]:20} {metal:5} {em:6} {ek:6} | "
            f"{cs['component_count']:4d} {cs['solid_components']:5d} {cs['smooth_components']:4d} "
            f"{cs['skipped_verts']:4d} {cs['largest_bbox_diag']:7.2f}"
        )
        if mat["error"]:
            print(f"  [!] {mat['error']}")
        elif mat["env_slots"]:
            for k, v in sorted(mat["env_slots"].items()):
                print(f"  -> {k}: {v}")

    if not arm_order:
        return

    print("\n=== Shadow Rigidification Sweep (Serialized Materialized Disk Parity) ===")
    hdr = (
        f"{'Shape':18} {'Arm':12} | {'Chg':>3} {'Rel%':>6} | "
        f"{'Spk':>5} {'Poke':>5} {'PenT':>5} {'Fold':>5} {'Smear':>5} {'Crsh':>4} {'Float':>5} | "
        f"{'Peak':>6} {'NewB':>5} {'Deep':>4} {'Lost':>4} {'Resv':>4} {'UniqH':>5} {'Guard':>5}"
    )
    print(hdr)
    print("-" * len(hdr))
    loc_lines = []
    for item in results:
        for arm in arm_order:
            if arm not in item["arms"]:
                continue
            r = item["arms"][arm]
            t = r["summary"]["totals"]
            nh = r["no_harm_vs_control"]
            g_str = "PASS" if r["shape_guard_passed"] else "REJ"
            print(
                f"{item['shape'][:18]:18} {arm:12} | {r['changed_sliders']:3d} {r['relief_pct_vs_ctrl']:+6.1f} | "
                f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_tris']:5d} {t['fold_tris']:5d} "
                f"{t['smear']:5d} {t['crush']:4d} {t['float_n']:5d} | "
                f"{r['summary']['peak_stretch']:6.2f} {nh['newly_buried_verts']:5d} {nh['deepened_verts']:4d} "
                f"{nh.get('lost_meas_verts', 0):4d} {nh.get('resolved_buried_occ', 0):4d} "
                f"{nh.get('unique_harmed_verts', 0):5d} {g_str:>5}"
            )
            for pk, mp in r["matched_poses"].items():
                gr_str = f"{mp['grow']:6.3f}" if mp.get("grow") is not None else "   n/a"
                endpt = matched_diag.endpoint_label_for_pose(pk, source="cache")
                print(
                    f"  -> {endpt:9s} {pk:22s} float={mp['float_n']:4d} grow={gr_str} "
                    f"conf={mp['pen_confirmed']:4d} poke={mp['body_poke']:4d} spk={mp['spike_verts']:3d} "
                    f"fold={mp['fold_tris']:4d} smear={mp['smear']:4d}"
                )
            if arm != "control" and (nh.get("unique_harmed_verts", 0) > 0 or nh.get("unique_resolved_buried_verts", 0) > 0):
                loc_lines.append((item["shape"], arm, nh))

    if loc_lines:
        print("\n=== Residual Harm & Burial Localization (Top Unique Vertices) ===")
        for sname, arm, nh in loc_lines:
            print(
                f"{sname[:20]:20} [{arm}] uniq_harm={nh.get('unique_harmed_verts', 0)} "
                f"(new={nh.get('unique_newly_buried_verts', 0)}, deep={nh.get('unique_deepened_verts', 0)}, "
                f"lost={nh.get('unique_lost_meas_verts', 0)}), "
                f"uniq_resv={nh.get('unique_resolved_buried_verts', 0)}, "
                f"max_drop={nh.get('max_sd_regression', 0.0):.3f} @ {nh.get('worst_pose')}"
            )
            harm_poses = [(pk, pv) for pk, pv in (nh.get("by_pose") or {}).items() if not pv.get("passed", True)]
            harm_poses.sort(key=lambda kv: (-(kv[1]["newly_buried_verts"] + kv[1]["deepened_verts"] + kv[1]["lost_meas_verts"]), -kv[1]["max_sd_regression"]))
            for pk, pv in harm_poses[:4]:
                print(
                    f"  pose {pk:22s}: new={pv['newly_buried_verts']:3d} deep={pv['deepened_verts']:3d} "
                    f"lost={pv['lost_meas_verts']:2d} resv={pv['resolved_buried_verts']:3d} "
                    f"drop={pv['max_sd_regression']:6.3f} dSmear={pv['smear_delta']:+4d} dPoke={pv['body_poke_delta']:+4d}"
                )
            for v in (nh.get("top_harmed_verts") or [])[:5]:
                print(
                    f"  vid={v['vid']:5d} {v['kind']:12s} rec={v['pose_recurrence']:2d} "
                    f"{v['before_sd']:+6.3f}->{v['after_sd']:+6.3f} (drop={v['worst_sd_drop']:6.3f}) @ {v['worst_pose']}"
                )
            for w in (nh.get("witnesses") or [])[:4]:
                print(
                    f"  wit vid={w['vid']:5d} {w['cause']:20s} pre_mv={w['pre_move']:.3f} post_mv={w['post_move']:.3f} "
                    f"pre_sd={w['pre_sd_ctrl']:+.3f}->{w['pre_sd_arm']:+.3f} "
                    f"tri={w['tri_ctrl']}->{w['tri_arm']} old_tri_sd={w['old_tri_sd_at_arm']:+.3f}"
                )


def _parse_int_tuple(raw):
    vals = []
    for part in (raw or "").split(","):
        p = part.strip()
        if p:
            vals.append(int(p))
    return tuple(vals)


def main(argv=None):
    p = argparse.ArgumentParser(description="UBE Technique F EnvMap/EnvMask + pre-stress 1/2/4 sweep on matched Canary #2 caches")
    p.add_argument("captures", nargs="+", help="Capture run directory path(s)")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--solid-max-extent", type=float, default=SOLID_BBOX_MAX)
    p.add_argument("--pre-rounds", default="1,2,4", help="Comma-separated pre-stress smoothing rounds (default: 1,2,4)")
    p.add_argument("--include-dir-preserve", action="store_true", help="Also run clean-room pre_rigid1_dir (1-round dir_m magnitude-preserving smooth)")
    p.add_argument("--trace-bifurcation", action="store_true", help="Trace pre-move vs post-move triangle switch on harmed verts")
    p.add_argument("--include-post-rigid", action="store_true", help="Also run optional post-replay solid_only/metal_rigid2/metal_rigid4 arms")
    p.add_argument("--pre-replay", action="store_true", help="Legacy compatibility flag (pre-stress 1/2/4 sweep is active by default)")
    p.add_argument("--inspect-only", action="store_true", help="Inspect EnvMap/EnvMask and components only (skip shadow arms)")
    p.add_argument("--allow-non-c2-config", action="store_true")
    p.add_argument("--out", default="", help="Optional metal_diag.json output path")
    args = p.parse_args(argv)

    pre_rounds = _parse_int_tuple(args.pre_rounds)
    if args.inspect_only:
        arm_order = ()
    else:
        arm_order = ("control",) + tuple(f"pre_rigid{r}" for r in pre_rounds)
        if args.include_dir_preserve:
            arm_order = arm_order + ("pre_rigid1_dir",)
        if args.include_post_rigid:
            arm_order = arm_order + ("solid_only",) + tuple(f"metal_rigid{r}" for r in DEFAULT_SMOOTH_ROUNDS)

    results = [
        run_capture(
            Path(cap),
            args.verify_zaps,
            args.archived_selection,
            solid_max_extent=args.solid_max_extent,
            pre_rounds=pre_rounds,
            include_post_rigid=args.include_post_rigid,
            include_dir_preserve=args.include_dir_preserve,
            trace_bifurcation=args.trace_bifurcation,
            include_pre_replay=args.pre_replay,
            inspect_only=args.inspect_only,
            allow_non_c2=args.allow_non_c2_config,
        )
        for cap in args.captures
    ]
    print_report(results, arm_order)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_env_metal_{ts}" / "metal_diag.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": 2,
        "solid_max_extent": args.solid_max_extent,
        "pre_rounds": list(pre_rounds),
        "include_post_rigid": bool(args.include_post_rigid),
        "peak_rss_bytes": ube_bc.peak_rss_bytes(),
        "results": results,
    }
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved EnvMap/EnvMask metal diagnostic -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
