"""Clean-room UBE Technique G diagnostic: Bone-aware binding audit & T1-strap check.

Read-only diagnostic that inspects Skyrim skin bone weights (`shape.bone_weights` via
`pynifly.NifFile`) on both the armor source NIF and the reference body NIF, then
compares armor skinning against `MorphEngine.compute_armor_binding` (`tri_vert_idx`,
`tri_bary`, `indices`, `weights`) and correlates bone mismatches / edge bone jumps with
pose floating (`Winter70%`) and body poke/burial (`Plus75%`).

Supports two modes:
  1. Verified Canary #2 capture folders (`ws5_probe_*` or `@caps`)
  2. Zero-capture direct OSP + shape inspection (`--osp ... --shape "Top 1 - Zap Strap"`)

Clean-room implementation; never modifies MorphEngine.py, Converter.py, Config.py,
Metrics.py, or any original mod folder.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import sys
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import ws5_env_metal_diag as env_metal
import ws5_matched_pose_diag as matched_diag


BONE_GROUPS = (
    "L_BREAST",
    "R_BREAST",
    "BREAST",
    "CLAVICLE_ARM",
    "SPINE",
    "BELLY",
    "PELVIS",
    "LEG",
    "OTHER",
)


def classify_bone_name(bone_name):
    """Classify a Skyrim bone name into coarse anatomical groups (breast/spine/arm/etc.)."""
    low = str(bone_name or "").strip().lower()
    if "breast" in low:
        if re.search(r"(^|[\s_\-\[])(l|left)([\s_\-\]0-9]|$)", low):
            return "L_BREAST"
        if re.search(r"(^|[\s_\-\[])(r|right)([\s_\-\]0-9]|$)", low):
            return "R_BREAST"
        return "BREAST"
    if "belly" in low:
        return "BELLY"
    if "clavicle" in low or "upperarm" in low or "forearm" in low or "shoulder" in low or "hand" in low or "pauldr" in low:
        return "CLAVICLE_ARM"
    if "spine" in low or "neck" in low or "head" in low:
        return "SPINE"
    if "pelvis" in low or "butt" in low or "genital" in low or "anus" in low or "vagina" in low:
        return "PELVIS"
    if "thigh" in low or "calf" in low or "foot" in low or "toe" in low or "knee" in low:
        return "LEG"
    return "OTHER"


def is_breast_group(group_name):
    return group_name in ("L_BREAST", "R_BREAST", "BREAST")


def build_bone_profile(bone_weights, n_verts):
    """Build normalized per-vertex bone-group weights and dominant bone labels."""
    g_idx = {g: i for i, g in enumerate(BONE_GROUPS)}
    g_weights = np.zeros((n_verts, len(BONE_GROUPS)), dtype=np.float64)
    total_w = np.zeros(n_verts, dtype=np.float64)
    dom_bone = ["NONE"] * n_verts
    dom_bone_w = np.zeros(n_verts, dtype=np.float64)
    bone_summary = {}

    for bname, pairs in (bone_weights or {}).items():
        grp = classify_bone_name(bname)
        gi = g_idx[grp]
        nz = 0
        w_sum = 0.0
        for vi, w_raw in pairs or ():
            vi = int(vi)
            w = float(w_raw)
            if 0 <= vi < n_verts and w > 1e-6:
                g_weights[vi, gi] += w
                total_w[vi] += w
                nz += 1
                w_sum += w
                if w > dom_bone_w[vi]:
                    dom_bone_w[vi] = w
                    dom_bone[vi] = str(bname)
        if nz > 0:
            bone_summary[str(bname)] = {
                "group": grp,
                "verts": int(nz),
                "mean_weight": round(w_sum / nz, 4),
            }

    norm_g = np.zeros_like(g_weights)
    nz_m = total_w > 1e-6
    norm_g[nz_m] = g_weights[nz_m] / total_w[nz_m, None]

    dom_group = [
        (BONE_GROUPS[int(np.argmax(norm_g[vi]))] if nz_m[vi] else "UNSKINNED")
        for vi in range(n_verts)
    ]
    breast_w = (
        norm_g[:, g_idx["L_BREAST"]]
        + norm_g[:, g_idx["R_BREAST"]]
        + norm_g[:, g_idx["BREAST"]]
    )
    return {
        "group_weights": norm_g,
        "total_weight": total_w,
        "breast_weight": breast_w,
        "l_breast_weight": norm_g[:, g_idx["L_BREAST"]],
        "r_breast_weight": norm_g[:, g_idx["R_BREAST"]],
        "spine_weight": norm_g[:, g_idx["SPINE"]],
        "clavicle_weight": norm_g[:, g_idx["CLAVICLE_ARM"]],
        "dom_bone": dom_bone,
        "dom_group": dom_group,
        "bones": bone_summary,
    }


def _group_index_map():
    return {g: i for i, g in enumerate(BONE_GROUPS)}


def _group_list_to_mask_array(groups, target_names):
    tset = set(target_names)
    return np.array([g in tset for g in groups], dtype=bool)


def compute_binding_bone_audit(
    rest_verts,
    tris,
    armor_prof,
    ref_prof,
    binding,
    *,
    ref_verts=None,
    float_mask=None,
    poke_mask=None,
    sd_winter=None,
    sd_plus=None,
    breast_thresh=0.25,
    armor_non_breast_thresh=0.15,
    edge_jump_thresh=0.35,
):
    """Audit armor bone weights vs bound body triangle & KNN binding weights."""
    n_verts = len(rest_verts)
    if n_verts == 0:
        return {"verts": 0, "summary": {}, "top_witnesses": []}

    tri_idx = np.asarray(binding["tri_vert_idx"], dtype=np.int32)
    tri_bary = np.asarray(binding["tri_bary"], dtype=np.float64)
    knn_idx = np.asarray(binding["indices"], dtype=np.int32)

    ref_gw = ref_prof["group_weights"]
    armor_gw = armor_prof["group_weights"]
    body_tri_gw = np.einsum("nk,nkj->nj", tri_bary, ref_gw[tri_idx])
    gi = _group_index_map()
    body_tri_breast_w = (
        body_tri_gw[:, gi["L_BREAST"]]
        + body_tri_gw[:, gi["R_BREAST"]]
        + body_tri_gw[:, gi["BREAST"]]
    )
    body_tri_dom_group = [
        (BONE_GROUPS[int(np.argmax(body_tri_gw[vi]))] if np.sum(body_tri_gw[vi]) > 1e-6 else "UNSKINNED")
        for vi in range(n_verts)
    ]

    armor_breast_w = armor_prof["breast_weight"]
    breast_gap = armor_breast_w - body_tri_breast_w
    abs_breast_gap = np.abs(breast_gap)
    group_l1 = 0.5 * np.sum(np.abs(armor_gw - body_tri_gw), axis=1)

    armor_skinned = armor_prof["total_weight"] > 1e-6
    dom_mismatch = np.array(
        [
            armor_skinned[i] and (armor_prof["dom_group"][i] != body_tri_dom_group[i])
            for i in range(n_verts)
        ],
        dtype=bool,
    )
    armor_non_breast = armor_skinned & (armor_breast_w < armor_non_breast_thresh)
    body_breast_bound = body_tri_breast_w >= breast_thresh
    non_breast_to_breast = armor_non_breast & body_breast_bound
    breast_armor_to_non_breast = (armor_breast_w >= breast_thresh) & (body_tri_breast_w < armor_non_breast_thresh)

    knn_bw = ref_prof["breast_weight"][knn_idx]
    knn_breast_spread = np.max(knn_bw, axis=1) - np.min(knn_bw, axis=1)
    knn_mixed_breast = knn_breast_spread >= edge_jump_thresh

    # Edge-level bone discontinuities across connected mesh edges
    edge_jump_verts = np.zeros(n_verts, dtype=bool)
    edge_total = 0
    edge_body_jump = 0
    edge_armor_jump = 0
    if len(tris) > 0:
        e01 = tris[:, [0, 1]]
        e12 = tris[:, [1, 2]]
        e20 = tris[:, [2, 0]]
        all_e = np.vstack([e01, e12, e20])
        all_e = np.sort(all_e, axis=1)
        all_e = np.unique(all_e, axis=0)
        eu, ev = all_e[:, 0], all_e[:, 1]
        edge_total = len(eu)
        b_jmp = np.abs(body_tri_breast_w[eu] - body_tri_breast_w[ev]) >= edge_jump_thresh
        a_jmp = np.abs(armor_breast_w[eu] - armor_breast_w[ev]) >= edge_jump_thresh
        edge_body_jump = int(np.sum(b_jmp))
        edge_armor_jump = int(np.sum(a_jmp))
        edge_jump_verts[eu[b_jmp]] = True
        edge_jump_verts[ev[b_jmp]] = True

    def subset_rates(mask):
        if mask is None or not np.any(mask):
            return {"count": 0}
        m = np.asarray(mask, dtype=bool)
        return {
            "count": int(np.sum(m)),
            "armor_breast_pct": round(100.0 * float(np.mean(armor_breast_w[m] >= breast_thresh)), 1),
            "body_breast_bound_pct": round(100.0 * float(np.mean(body_breast_bound[m])), 1),
            "non_breast_to_breast_pct": round(100.0 * float(np.mean(non_breast_to_breast[m])), 1),
            "dom_group_mismatch_pct": round(100.0 * float(np.mean(dom_mismatch[m])), 1),
            "knn_mixed_breast_pct": round(100.0 * float(np.mean(knn_mixed_breast[m])), 1),
            "mean_abs_breast_gap": round(float(np.mean(abs_breast_gap[m])), 4),
            "mean_group_l1": round(float(np.mean(group_l1[m])), 4),
        }

    # Optional read-only counterfactual: for non-breast armor verts bound to breast,
    # how far is the nearest non-breast reference body vertex?
    same_bone_rebind = {"eligible": int(np.sum(non_breast_to_breast))}
    if ref_verts is not None and np.any(non_breast_to_breast):
        ref_non_breast_idx = np.flatnonzero(ref_prof["breast_weight"] < armor_non_breast_thresh)
        if len(ref_non_breast_idx) > 0:
            nb_pts = np.asarray(rest_verts[non_breast_to_breast], dtype=np.float64)
            rb_pts = np.asarray(ref_verts[ref_non_breast_idx], dtype=np.float64)
            # Chunk pairwise distance lookup safely
            d_non_breast = []
            for start in range(0, len(nb_pts), 512):
                chunk = nb_pts[start:start + 512]
                dists = np.linalg.norm(chunk[:, None, :] - rb_pts[None, :, :], axis=2)
                d_non_breast.append(np.min(dists, axis=1))
            d_nb = np.concatenate(d_non_breast)
            geo_d = np.asarray(binding["base_dist"][non_breast_to_breast], dtype=np.float64)
            same_bone_rebind.update({
                "geo_dist_median": round(float(np.median(geo_d)), 4),
                "same_bone_dist_median": round(float(np.median(d_nb)), 4),
                "same_bone_dist_p95": round(float(np.percentile(d_nb, 95)), 4),
                "same_bone_delta_median": round(float(np.median(d_nb - geo_d)), 4),
            })

    # Collect informative witness rows prioritized by float/poke + bone mismatch
    score = group_l1 + abs_breast_gap
    if float_mask is not None:
        score = score + 2.0 * np.asarray(float_mask, dtype=np.float64)
    if poke_mask is not None:
        score = score + 1.5 * np.asarray(poke_mask, dtype=np.float64)
    order = np.argsort(-score)
    top_rows = []
    for vi in order[:12].tolist():
        if score[vi] <= 0.15:
            break
        row = {
            "vid": int(vi),
            "armor_dom_bone": armor_prof["dom_bone"][vi],
            "armor_dom_group": armor_prof["dom_group"][vi],
            "armor_breast_w": round(float(armor_breast_w[vi]), 3),
            "body_tri_dom_group": body_tri_dom_group[vi],
            "body_tri_breast_w": round(float(body_tri_breast_w[vi]), 3),
            "group_l1": round(float(group_l1[vi]), 3),
            "knn_breast_spread": round(float(knn_breast_spread[vi]), 3),
            "can_push": bool(binding["can_push"][vi]) if "can_push" in binding else True,
            "is_floating_rest": bool(binding["is_floating"][vi]) if "is_floating" in binding else False,
            "base_dist": round(float(binding["base_dist"][vi]), 3) if "base_dist" in binding else 0.0,
        }
        if sd_winter is not None:
            row["winter_sd"] = round(float(sd_winter[vi]), 3)
        if sd_plus is not None:
            row["plus_sd"] = round(float(sd_plus[vi]), 3)
        top_rows.append(row)

    summary = {
        "verts": int(n_verts),
        "armor_skinned_verts": int(np.sum(armor_skinned)),
        "armor_breast_verts": int(np.sum(armor_breast_w >= breast_thresh)),
        "body_breast_bound_verts": int(np.sum(body_breast_bound)),
        "non_breast_to_breast_verts": int(np.sum(non_breast_to_breast)),
        "breast_armor_to_non_breast_verts": int(np.sum(breast_armor_to_non_breast)),
        "dom_group_mismatch_verts": int(np.sum(dom_mismatch)),
        "knn_mixed_breast_verts": int(np.sum(knn_mixed_breast)),
        "edges_total": int(edge_total),
        "edge_body_breast_jumps": int(edge_body_jump),
        "edge_armor_breast_jumps": int(edge_armor_jump),
        "edge_jump_verts": int(np.sum(edge_jump_verts)),
        "mean_group_l1": round(float(np.mean(group_l1)), 4),
        "p95_group_l1": round(float(np.percentile(group_l1, 95)), 4),
        "same_bone_rebind": same_bone_rebind,
        "all_verts": subset_rates(np.ones(n_verts, dtype=bool)),
        "winter_float": subset_rates(float_mask),
        "winter_non_float": subset_rates(~np.asarray(float_mask, dtype=bool)) if float_mask is not None else {"count": 0},
        "plus_buried": subset_rates(poke_mask),
    }
    return {
        "verts": int(n_verts),
        "summary": summary,
        "top_witnesses": top_rows,
    }


def _find_sset_and_source_nif(converter, osp_path, sliderset_names, shape_name):
    root = converter.parse_xml_safe(str(osp_path)).getroot()
    sset = next(
        (s for s in root.findall("SliderSet") if not sliderset_names or s.get("name") in sliderset_names),
        None,
    )
    if sset is None:
        ssets = root.findall("SliderSet")
        sset = ssets[0] if len(ssets) > 0 else None
    if sset is None:
        raise ValueError(f"No matching SliderSet in {osp_path}")
    sd_root = Path(osp_path).parent.parent / "ShapeData"
    folder, source, _ = converter.sset_osd_paths(sset)
    nif_path = sd_root / folder / source

    exact = []
    partial = []
    q_low = shape_name.lower()
    for sh in sset.findall("Shape"):
        t = sh.get("target") or ""
        n = sh.text or ""
        if shape_name in (t, n):
            exact.append((t, n))
        elif q_low in t.lower() or q_low in n.lower():
            partial.append((t, n))
    candidates = exact or partial
    if not candidates:
        raise ValueError(f"Shape '{shape_name}' not matched in {osp_path} ({sset.get('name')})")
    if len(candidates) > 1:
        names = ", ".join(f"{t} ({n})" for t, n in candidates[:8])
        raise ValueError(f"Ambiguous shape '{shape_name}' in {sset.get('name')}: {names}")
    target_name, nif_shape_name = candidates[0]
    return sset, nif_path, target_name, nif_shape_name


def _resolve_ref_nif_path(converter, ref_osp_path=None, ref_sset_name=None):
    import Config

    osp = Path(ref_osp_path or converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH))
    ss_name = ref_sset_name or Config.REF_SLIDERSET_NAME
    root = converter.parse_xml_safe(str(osp)).getroot()
    ssets = root.findall("SliderSet")
    sset = next((s for s in ssets if s.get("name") == ss_name), None)
    if sset is None:
        sset = ssets[0] if len(ssets) > 0 else None
    if sset is None:
        raise ValueError(f"No reference SliderSet in {osp}")
    sd_root = osp.parent.parent / "ShapeData"
    folder, source, _ = converter.sset_osd_paths(sset)
    return osp, sset.get("name"), sd_root / folder / source


def _inspect_nif_bone_weights(nif_file_cls, nif_path, shape_name=None):
    nif = nif_file_cls(str(nif_path))
    if shape_name is None:
        matched = max(nif.shapes, key=lambda s: len(s.verts))
    else:
        matched = next((s for s in nif.shapes if s.name == shape_name), None)
        if matched is None:
            matched = next((s for s in nif.shapes if shape_name.lower() in s.name.lower()), None)
    if matched is None:
        raise ValueError(f"Shape '{shape_name}' not found in {nif_path}")
    bw = getattr(matched, "bone_weights", None) or {}
    return matched, bw


def run_capture(folder, verify_zaps, archived_selection, *, ref_osp="", ref_sliderset=""):
    import ws5_quality_review as quality

    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    converter, morph, metrics_mod = probe.Converter, probe.MorphEngine, probe.Metrics
    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    target = identity["target"]
    sname = target["shape"]
    cloth = state["cloth"]
    body = state["body"]
    capture = state["capture"]
    guards = capture["guards"]
    rest_verts = np.asarray(cloth["v"], dtype=np.float64)
    tris = np.asarray(cloth["t_active"], dtype=np.int32)

    sset, armor_nif_path, _tgt, nif_shape_name = _find_sset_and_source_nif(
        converter, target["osp"], set(target.get("slidersets") or ()), sname
    )
    _ref_osp, _ref_ss, ref_nif_path = _resolve_ref_nif_path(
        converter, ref_osp or None, ref_sliderset or None
    )
    ref = capture["ref"]
    ref_verts = np.asarray(ref.base_verts, dtype=np.float64)
    nif_file_cls = env_metal._resolve_nif_file_cls(morph)
    armor_shape, armor_bw = _inspect_nif_bone_weights(nif_file_cls, armor_nif_path, nif_shape_name)
    ref_shape, ref_bw = _inspect_nif_bone_weights(nif_file_cls, ref_nif_path, None)
    if len(armor_shape.verts) != len(rest_verts):
        raise ValueError(
            f"Vertex count mismatch for '{sname}': NIF has {len(armor_shape.verts)}, capture has {len(rest_verts)}"
        )
    if len(ref_shape.verts) != len(ref_verts):
        raise ValueError(
            f"Reference body vertex mismatch for '{sname}': NIF has {len(ref_shape.verts)}, capture['ref'] has {len(ref_verts)}"
        )

    armor_prof = build_bone_profile(armor_bw, len(rest_verts))
    ref_prof = build_bone_profile(ref_bw, len(ref_verts))

    # Extract matched Winter70% float & Plus75% buried masks using serialized disk fields
    win_spec = next(
        (g for g in guards if matched_diag.endpoint_label_for_pose(g["pose_key"], source="cache") == "Winter70%"),
        None,
    )
    plus_spec = next(
        (g for g in guards if matched_diag.endpoint_label_for_pose(g["pose_key"], source="cache") == "Plus75%"),
        None,
    )

    def pose_sd(spec):
        if spec is None:
            return None
        b_pts = body.base_verts + morph.stack_weighted_deltas(body.body_eval_deltas, spec["weights"], body.base_verts)
        surf = metrics_mod.prepare_body_surface(b_pts, body.base_tri_arr)
        a_pts = rest_verts + morph.stack_weighted_deltas(cloth["fields"], spec["weights"], rest_verts)
        return np.asarray(metrics_mod.query_signed_distance(a_pts, surf)["signed_dist"], dtype=np.float64)

    sd_win = pose_sd(win_spec)
    sd_plus = pose_sd(plus_spec)
    float_margin = float(state["scoring"].get("float_margin", metrics_mod.DEFAULT_FLOAT_MARGIN))
    float_mask = (sd_win > float_margin) if sd_win is not None else None
    poke_mask = (sd_plus < -0.05) if sd_plus is not None else None

    audit = compute_binding_bone_audit(
        rest_verts, tris, armor_prof, ref_prof, capture["pre_sg"].binding,
        ref_verts=ref_verts,
        float_mask=float_mask, poke_mask=poke_mask,
        sd_winter=sd_win, sd_plus=sd_plus,
    )
    return {
        "mode": "capture",
        "capture": folder.name,
        "shape": sname,
        "sliderset": sset.get("name"),
        "source_nif": str(armor_nif_path),
        "ref_nif": str(ref_nif_path),
        "armor_bones": armor_prof["bones"],
        "parity": parity,
        "zaps": zaps,
        "audit": audit,
        "seconds": round(perf_counter() - started, 3),
    }


def follow_affinity(verts, armor_bw, ref_verts, ref_bw):
    """Screen the raw named-bone overlap before any room test or rebinding."""
    from scipy.spatial import cKDTree

    bones = sorted(ref_bw)
    def weights(rows, count):
        matrix = np.zeros((count, len(bones)))
        for col, bone in enumerate(bones):
            for vi, weight in rows.get(bone, ()):
                matrix[vi, col] += weight
        sums = matrix.sum(axis=1, keepdims=True)
        return np.divide(matrix, sums, out=np.zeros_like(matrix), where=sums > 0)

    garment = weights(armor_bw, len(verts))
    body = weights(ref_bw, len(ref_verts))
    distances, indices = cKDTree(ref_verts).query(verts, k=min(8, len(body)))
    indices = indices.reshape(len(verts), -1)
    influence = 1.0 / (distances.reshape(indices.shape) ** 2 + 1e-4)
    # For normalized distributions, shared weight equals one minus total variation.
    matches = np.zeros(len(verts))
    for col, ids in enumerate(indices.T):
        overlap = np.minimum(garment, body[ids]).sum(axis=1)
        matches += influence[:, col] * overlap
    matches /= influence.sum(axis=1)
    known = garment.sum(axis=1) > 0
    candidates = np.flatnonzero(known & (matches < 0.60))
    return {"matched_skeleton_verts": int(known.sum()), "below_060": len(candidates),
            "candidates": [{"vid": int(i), "overlap": round(float(matches[i]), 5)} for i in candidates]}


def run_osp_shape(osp_path, shape_query, *, sliderset_name="", ref_osp="", ref_sliderset=""):
    import MorphEngine as morph
    import Converter as converter

    started = perf_counter()
    ss_filter = {sliderset_name} if sliderset_name else set()
    sset, armor_nif_path, target_name, nif_shape_name = _find_sset_and_source_nif(
        converter, osp_path, ss_filter, shape_query
    )
    resolved_ref_osp, resolved_ref_ss, ref_nif_path = _resolve_ref_nif_path(
        converter, ref_osp or None, ref_sliderset or None
    )
    nif_file_cls = env_metal._resolve_nif_file_cls(morph)
    armor_shape, armor_bw = _inspect_nif_bone_weights(nif_file_cls, armor_nif_path, nif_shape_name)
    ref_shape, ref_bw = _inspect_nif_bone_weights(nif_file_cls, ref_nif_path, None)

    # If run_capture() ran earlier in this process, morph.pynifly may still point at ws5_cached's stub.
    prev_pynifly = getattr(morph, "pynifly", None)
    real_pynifly_mod = sys.modules.get(nif_file_cls.__module__)
    need_swap = getattr(prev_pynifly, "NifFile", None) is None and real_pynifly_mod is not None
    if need_swap:
        morph.pynifly = real_pynifly_mod
    try:
        ref_lib = morph.ReferenceSliderLibrary(str(resolved_ref_osp), resolved_ref_ss)
    finally:
        if need_swap:
            morph.pynifly = prev_pynifly
    if len(ref_shape.verts) != len(ref_lib.base_verts):
        raise ValueError(
            f"Reference body vertex mismatch: NIF has {len(ref_shape.verts)}, ReferenceSliderLibrary has {len(ref_lib.base_verts)}"
        )
    engine = morph.MorphConformEngine(ref_lib)
    verts, normals, tris, _xf = morph.extract_shape_data(armor_shape, ref_tree=ref_lib.base_tree)
    binding = engine.compute_armor_binding(verts, normals, tris)

    armor_prof = build_bone_profile(armor_bw, len(verts))
    ref_prof = build_bone_profile(ref_bw, len(ref_lib.base_verts))
    audit = compute_binding_bone_audit(
        verts.astype(np.float64), tris, armor_prof, ref_prof, binding, ref_verts=ref_lib.base_verts,
    )
    return {
        "mode": "osp_direct",
        "follow_affinity": follow_affinity(verts, armor_bw, ref_lib.base_verts, ref_bw),
        "shape": target_name,
        "nif_shape": nif_shape_name,
        "sliderset": sset.get("name"),
        "source_nif": str(armor_nif_path),
        "ref_nif": str(ref_nif_path),
        "armor_bones": armor_prof["bones"],
        "audit": audit,
        "seconds": round(perf_counter() - started, 3),
    }


def print_report(results):
    print("=== Technique G: Bone-Aware Binding Audit ===")
    hdr = (
        f"{'Shape':20} | {'Verts':>5} {'ArmBr':>5} {'BdyBr':>5} {'NB->Br':>6} {'Br->NB':>6} "
        f"{'MisMt':>6} {'KnnMx':>6} {'EdgJp':>6} {'MeanL1':>6} | {'W_Flt':>5} {'F_NB%':>5} {'F_Br%':>5} {'SB_dMed':>7}"
    )
    print(hdr)
    print("-" * len(hdr))
    for item in results:
        s = item["audit"]["summary"]
        wf = s.get("winter_float", {})
        sb = s.get("same_bone_rebind", {})
        sb_d = f"{sb['same_bone_delta_median']:+7.3f}" if sb.get("same_bone_delta_median") is not None else "    n/a"
        print(
            f"{item['shape'][:20]:20} | {s.get('verts', 0):5d} {s.get('armor_breast_verts', 0):5d} "
            f"{s.get('body_breast_bound_verts', 0):5d} {s.get('non_breast_to_breast_verts', 0):6d} "
            f"{s.get('breast_armor_to_non_breast_verts', 0):6d} {s.get('dom_group_mismatch_verts', 0):6d} "
            f"{s.get('knn_mixed_breast_verts', 0):6d} {s.get('edge_body_breast_jumps', 0):6d} "
            f"{s.get('mean_group_l1', 0.0):6.3f} | {wf.get('count', 0):5d} "
            f"{wf.get('non_breast_to_breast_pct', 0.0):5.1f} {wf.get('body_breast_bound_pct', 0.0):5.1f} {sb_d}"
        )
        if "follow_affinity" in item:
            fa = item["follow_affinity"]
            print(f"  Follow overlap <0.60: {fa['below_060']}/{fa['matched_skeleton_verts']} mapped vertices")
        bones_s = ", ".join(f"{b}({info['verts']}:{info['mean_weight']:.2f})" for b, info in sorted(item.get("armor_bones", {}).items()))
        if bones_s:
            print(f"  bones: {bones_s}")


def main(argv=None):
    p = argparse.ArgumentParser(description="Clean-room UBE Technique G bone-aware binding audit")
    p.add_argument("captures", nargs="*", help="Optional ws5_probe_* capture directories")
    p.add_argument("--osp", default="", help="Direct .osp path when inspecting a shape without capture")
    p.add_argument("--shape", default="", help="Target/shape name (or substring) with --osp")
    p.add_argument("--sliderset", default="", help="Optional exact SliderSet name with --osp")
    p.add_argument("--ref-osp", default="", help="Optional reference body .osp override")
    p.add_argument("--ref-sliderset", default="", help="Optional reference SliderSet override")
    p.add_argument("--verify-zaps", action="store_true")
    p.add_argument("--archived-selection", action="store_true")
    p.add_argument("--out", default="", help="Optional bone_diag.json output path")
    args = p.parse_args(argv)

    if not args.captures and not (args.osp and args.shape):
        p.error("Provide capture run path(s) and/or --osp <path> --shape <name>")

    results = []
    for cap in args.captures:
        results.append(
            run_capture(
                Path(cap),
                args.verify_zaps,
                args.archived_selection,
                ref_osp=args.ref_osp,
                ref_sliderset=args.ref_sliderset,
            )
        )
    if args.osp and args.shape:
        results.append(
            run_osp_shape(
                args.osp,
                args.shape,
                sliderset_name=args.sliderset,
                ref_osp=args.ref_osp,
                ref_sliderset=args.ref_sliderset,
            )
        )

    print_report(results)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(args.out) if args.out else ROOT / ".dv_bench" / "runs" / f"ws5_bone_bind_{ts}" / "bone_diag.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema": 1, "results": results}
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\n[+] Saved Bone-Aware Binding audit -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
