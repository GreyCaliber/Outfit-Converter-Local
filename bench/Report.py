"""
Report.py — Run Fingerprints, Stable Finding IDs, Short Reports (<=60 lines), Compare v2 & Experiment Log
=======================================================================================================
Pure stdlib + Config (no numpy / engine imports). Captures solver code, result-affecting Config values
(including STRESS_PRESETS and STRESS_TARGET_MIN_WEIGHT), input identity, and judge version/code/mode for
comparability. Guarantees compact default reports (<=60 lines) and implements Compare v2 gates (drift vs
regression, per-pose ratchet, temporary-preset caps, missing-shape checks, and identical-mesh grouping).
"""

from datetime import datetime, timezone
import hashlib
import json
import os
from statistics import median

import Config as _DefaultConfig

# =========================================================================
# 1. RUN FINGERPRINTS
# =========================================================================
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
ROOT_DIR = REPO_ROOT

RESULT_CONFIG_KEYS = (
    "ENGINE_VERSION",
    "REF_BODY_OSP_PATH",
    "REF_SLIDERSET_NAME",
    "PATCH_EXISTING_SLIDERS",
    "ENABLE_STRESS_POSE_CALIBRATION",
    "STRETCH_LIMIT_RATIO",
    "ENABLE_COARSE_STRETCH_FIX",
    "RIGID_CHARM_MAX_VERTS",
    "RIGID_CHARM_MAX_EXTENT",
    "ENABLE_CLOSED_CHARM_FIX",
    "PENETRATION_MARGIN",
    "SINGLE_SLIDER_MARGIN",
    "KNOT_MAX_FORWARD",
    "STRESS_SMOOTH_HOPS",
    "STRESS_SMOOTH_ITERS",
    "STRESS_SMOOTH_FACTOR",
    "STRESS_FEATHER_HOPS",
    "STRESS_FEATHER_ITERS",
    "NORMAL_ALIGNMENT_THRESHOLD",
    "FWD_DIR_HORIZONTAL_ONLY",
    "CONSISTENT_REST_NORMALS",
    "STRESS_TARGET_MIN_WEIGHT",
    "STRESS_PRESETS",
    "IGNORE_SLIDER_KEYWORDS",
    "BODY_SHAPE_KEYWORDS",
    "UPGRADE_EXISTING_KEYWORDS",
    "SAFE_PREFIX_KEYWORDS",
    "ANATOMICAL_PREFIXES",
    "ANATOMICAL_BASE_ROOTS",
)


def _sha256_short(data_bytes, length=12):
    return hashlib.sha256(data_bytes).hexdigest()[:length]


def _normalize_json(obj):
    if isinstance(obj, dict):
        return {str(k): _normalize_json(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple)):
        return [_normalize_json(v) for v in obj]
    if isinstance(obj, (set, frozenset)):
        return sorted((_normalize_json(v) for v in obj), key=lambda x: json.dumps(x, sort_keys=True))
    return obj


def _canonical_json(obj):
    return json.dumps(_normalize_json(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def hash_file(filepath, length=12):
    if not filepath or not os.path.isfile(filepath):
        return "missing"
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def hash_mesh_bytes(verts_bytes, tris_bytes, length=12):
    h = hashlib.sha256()
    h.update(verts_bytes)
    h.update(b"|")
    h.update(tris_bytes)
    return h.hexdigest()[:length]


def build_config_payload(config_mod=None, resolved_presets=None):
    cfg = config_mod or _DefaultConfig
    payload = {}
    for key in RESULT_CONFIG_KEYS:
        val = getattr(cfg, key, None)
        if isinstance(val, tuple):
            val = list(val)
        payload[key] = val
    if getattr(cfg, "ENABLE_STRESS_DIR_M_SMOOTH", False):
        payload["ENABLE_STRESS_DIR_M_SMOOTH"] = True
    if getattr(cfg, "ENABLE_DIR_M_MAG_CAP", False):
        payload["ENABLE_DIR_M_MAG_CAP"] = True
    if getattr(cfg, "ENABLE_COARSE_PASS_C_NORMAL_PROJ", False):
        payload["ENABLE_COARSE_PASS_C_NORMAL_PROJ"] = True
    if getattr(cfg, "ENABLE_ACTIVE_SET_CLEAR", False):
        payload["ENABLE_ACTIVE_SET_CLEAR"] = True
        trial = getattr(cfg, "ACTIVE_SET_TRIAL", "C4b")
        if trial != "C4b":
            payload["ACTIVE_SET_TRIAL"] = trial
        asc_mr = int(getattr(cfg, "ACTIVE_SET_CLEAR_MAX_ROUNDS", 2))
        if asc_mr != 2:
            payload["ACTIVE_SET_CLEAR_MAX_ROUNDS"] = asc_mr
        if getattr(cfg, "ENABLE_ASC_POSE_LEVEL_TIER3", False):
            payload["ENABLE_ASC_POSE_LEVEL_TIER3"] = True
    if resolved_presets is not None:
        # Include resolved weights from external preset XMLs so edits there change the fingerprint too
        payload["_resolved_presets"] = [
            {
                "name": p.get("name"),
                "weights": {k: round(float(v), 6) for k, v in sorted(p.get("weights", {}).items())},
                "targets": sorted(p.get("targets", [])),
                "min_weight": round(float(p.get("min_weight", 0.0)), 6),
            }
            for p in resolved_presets
        ]
    return payload


def build_fingerprint(
    input_osps=(),
    shape_hashes=None,
    judge_version="1.0",
    check_mode="full",
    resolved_presets=None,
    config_mod=None,
    repo_root=ROOT_DIR,
):
    cfg = config_mod or _DefaultConfig
    engine_version = str(getattr(cfg, "ENGINE_VERSION", "unknown"))

    engine_payload = {
        "engine_version": engine_version,
        "MorphEngine.py": hash_file(os.path.join(repo_root, "MorphEngine.py")),
        "Converter.py": hash_file(os.path.join(repo_root, "Converter.py")),
    }
    if getattr(cfg, "ENABLE_ACTIVE_SET_CLEAR", False):
        engine_payload["ActiveSetClear.py"] = hash_file(os.path.join(repo_root, "ActiveSetClear.py"))
    engine_hash = _sha256_short(_canonical_json(engine_payload))

    config_payload = build_config_payload(config_mod=cfg, resolved_presets=resolved_presets)
    config_hash = _sha256_short(_canonical_json(config_payload))

    norm_osps = sorted(os.path.normcase(os.path.normpath(p)).replace("\\", "/") for p in input_osps)
    norm_shapes = {str(k): str(v) for k, v in sorted((shape_hashes or {}).items())}
    inputs_payload = {"osps": norm_osps, "shapes": norm_shapes}
    inputs_hash = _sha256_short(_canonical_json(inputs_payload))

    def _find_code_file(rel):
        for cand in (os.path.join(repo_root, "bench", rel), os.path.join(repo_root, rel)):
            if os.path.isfile(cand):
                return cand
        return os.path.join(repo_root, rel)

    judge_payload = {
        "judge_version": str(judge_version),
        "check_mode": str(check_mode),
        "Metrics.py": hash_file(_find_code_file("Metrics.py")),
        "Report.py": hash_file(_find_code_file("Report.py")),
        "Bench.py": hash_file(_find_code_file("Bench.py")),
    }
    judge_hash = _sha256_short(_canonical_json(judge_payload))

    full_payload = {
        "engine": engine_payload,
        "config": config_payload,
        "inputs": inputs_payload,
        "judge": judge_payload,
    }
    full_hash = _sha256_short(_canonical_json(full_payload))

    summary = (
        f"fp={full_hash} eng={engine_version}({engine_hash[:6]}) "
        f"cfg={config_hash[:6]} in={inputs_hash[:6]} judge={judge_version}[{check_mode}]({judge_hash[:6]})"
    )
    return {
        "hash": full_hash,
        "engine_version": engine_version,
        "engine_hash": engine_hash,
        "config_hash": config_hash,
        "inputs_hash": inputs_hash,
        "judge_version": str(judge_version),
        "judge_hash": judge_hash,
        "check_mode": str(check_mode),
        "osp_count": len(norm_osps),
        "shape_count": len(norm_shapes),
        "summary": summary,
    }


def compare_fingerprints(fp_a, fp_b):
    """Returns a list of human-readable differences affecting run comparability."""
    if not fp_a or not fp_b:
        return ["missing fingerprint"]
    diffs = []
    if fp_a.get("judge_version") != fp_b.get("judge_version"):
        diffs.append(f"judge_version: {fp_a.get('judge_version')} -> {fp_b.get('judge_version')}")
    if fp_a.get("check_mode") != fp_b.get("check_mode"):
        diffs.append(f"check_mode: {fp_a.get('check_mode')} -> {fp_b.get('check_mode')}")
    if fp_a.get("judge_hash") and fp_b.get("judge_hash") and fp_a.get("judge_hash") != fp_b.get("judge_hash"):
        diffs.append(f"judge_code changed ({fp_a.get('judge_hash', '?')[:6]} -> {fp_b.get('judge_hash', '?')[:6]})")
    if fp_a.get("inputs_hash") != fp_b.get("inputs_hash"):
        diffs.append(f"inputs changed ({fp_a.get('inputs_hash', '?')[:6]} -> {fp_b.get('inputs_hash', '?')[:6]})")
    if fp_a.get("engine_hash") != fp_b.get("engine_hash"):
        diffs.append(f"engine changed ({fp_a.get('engine_hash', '?')[:6]} -> {fp_b.get('engine_hash', '?')[:6]})")
    if fp_a.get("config_hash") != fp_b.get("config_hash"):
        diffs.append(f"config/presets changed ({fp_a.get('config_hash', '?')[:6]} -> {fp_b.get('config_hash', '?')[:6]})")
    return diffs


# =========================================================================
# 2. FINDING IDS, REPORTS, COMPARE v2 & EXPERIMENT LOG
# =========================================================================
DEFAULT_MAX_LINES = 60
DEFAULT_TEMP_PRESETS = {"DevourmentBelly", "BVore", "HyperBVore"}
DIAGNOSTIC_SWEEP_BASES = {"WG1.2Only", "PlusXLOnly"}
# (max_depth, max_confirmed_pct_of_contact)
DEFAULT_TEMP_CAPS = {
    "BVore": (5.0, 13.0),
    "HyperBVore": (5.0, 14.0),
    "DevourmentBelly": (20.0, 29.0),
    "_default": (20.0, 29.0),
}
TEMP_EDGE_PROXY_CAP = 20.0


def _clean_seg(text):
    return str(text or "").strip().replace("\\", "/").strip("/")


def make_finding_id(mod_name, osp_rel, sliderset, shape, pose_key="", cluster_label=""):
    parts = [_clean_seg(mod_name), _clean_seg(osp_rel), _clean_seg(sliderset), _clean_seg(shape)]
    if pose_key:
        parts.append(_clean_seg(pose_key))
    if cluster_label:
        parts.append(_clean_seg(cluster_label))
    return "/".join(p for p in parts if p)


def _short_label(rec, extra_count=0):
    sset = rec.get("sliderset") or ""
    shape = rec.get("shape") or ""
    pose = rec.get("pose_key") or ""
    for prefix in ("Bikini Replacer (TEWOBA) - ", "Bikini Replacer - ", "BWY 3BA - clothes "):
        if sset.startswith(prefix):
            sset = sset[len(prefix):]
            break
    if sset.endswith(" (3BA)"):
        sset = sset[:-6]
    if sset and shape:
        base = f"{sset} / {shape}"
    else:
        base = rec.get("key") or shape or sset or "?"
    if extra_count > 0:
        base = f"{base} (+{extra_count})"
    if pose:
        base = f"{base} [{pose}]"
    return base


def _fit_lines(header_lines, row_lines, footer_lines, max_lines=DEFAULT_MAX_LINES):
    avail = max(1, max_lines - len(header_lines) - len(footer_lines))
    if len(row_lines) <= avail:
        return "\n".join(header_lines + row_lines + footer_lines)
    keep = max(0, avail - 1)
    truncated = len(row_lines) - keep
    note = f"... and {truncated} more (see JSON report for full list)"
    return "\n".join(header_lines + row_lines[:keep] + [note] + footer_lines)


def _smear_pct(rec):
    tris = max(int(rec.get("tris_count", 0)), 1)
    return (100.0 * int(rec.get("smear", 0)) / tris) if rec.get("tris_count") else 0.0


def _conf_pct(rec):
    n_c = int(rec.get("n_contact", 0))
    if n_c <= 0:
        return 0.0
    return 100.0 * int(rec.get("pen_confirmed", 0)) / n_c


def _mesh_group_key(rec):
    mh = rec.get("mesh_hash") or ""
    dh = rec.get("delta_hash") or ""
    if mh and dh:
        return ("md", mh, dh)
    return ("key", str(rec.get("key", "")))


def group_identical_records(records):
    """Groups records with identical (mesh_hash, delta_hash) into [(rep_rec, alias_keys), ...]."""
    groups = {}
    order = []
    for rec in sorted(records, key=lambda r: str(r.get("key", ""))):
        gk = _mesh_group_key(rec)
        if gk not in groups:
            groups[gk] = [rec]
            order.append(gk)
        else:
            groups[gk].append(rec)
    out = []
    for gk in order:
        items = groups[gk]
        out.append((items[0], [r.get("key", "") for r in items]))
    return out


def _sort_key_worst(rec):
    pen_pct = _conf_pct(rec)
    smear_pct = _smear_pct(rec)
    spk = int(rec.get("spike_verts", 0))
    spk_dev = float(rec.get("spike_max_dev", 0.0))
    poke = int(rec.get("body_poke", 0))
    folds = int(rec.get("fold_tris", 0))
    severity = (
        int(rec.get("pen_confirmed", 0))
        + 0.25 * poke
        + 15.0 * float(rec.get("pen_max", 0.0))
        + 10.0 * pen_pct
        + 40.0 * spk
        + 12.0 * folds
        + 15.0 * spk_dev
        + 8.0 * int(rec.get("crush", 0))
        + 6.0 * smear_pct
    )
    return (-severity, -int(rec.get("pen_confirmed", 0)), -poke, str(rec.get("key", "")))


def _ceiling_label_for(rec, aliases, ceiling_labels):
    if not ceiling_labels:
        return None
    for k in [rec.get("key", "")] + list(aliases or ()):
        if k in ceiling_labels:
            return ceiling_labels[k]
    return "fixable"


def format_summary_report(
    records,
    fingerprint,
    title="DV Clipping Check",
    max_lines=DEFAULT_MAX_LINES,
    top_n=25,
    temp_summary=None,
    ignored_shapes=None,
    ceiling_labels=None,
):
    """Formats a deterministic <=60-line summary report from worst-pose shape scorecards."""
    fp_line = fingerprint.get("summary", str(fingerprint)) if isinstance(fingerprint, dict) else str(fingerprint)
    grouped = group_identical_records(records)
    ordered = sorted(grouped, key=lambda item: _sort_key_worst(item[0]))

    total_shapes = len(ordered)
    clean_shapes = sum(
        1 for r, _ in ordered
        if r.get("pen_confirmed", 0) == 0 and r.get("pen_tris", 0) == 0
        and r.get("body_poke", 0) == 0
        and r.get("spike_verts", 0) == 0 and r.get("fold_tris", 0) == 0
        and r.get("crush", 0) == 0
    )
    clip_shapes = sum(
        1 for r, _ in ordered
        if r.get("pen_confirmed", 0) > 0 or r.get("pen_tris", 0) > 0 or r.get("body_poke", 0) > 0
    )
    tot_conf = sum(int(r.get("pen_confirmed", 0)) for r, _ in ordered)
    tot_susp = sum(int(r.get("pen_suspect", 0)) for r, _ in ordered)
    tot_poke = sum(int(r.get("body_poke", 0)) for r, _ in ordered)
    tot_overhang = sum(int(r.get("pen_overhang", 0)) for r, _ in ordered)
    tot_spikes = sum(int(r.get("spike_verts", 0)) for r, _ in ordered)
    tot_folds = sum(int(r.get("fold_tris", 0)) for r, _ in ordered)
    tot_crush = sum(int(r.get("crush", 0)) for r, _ in ordered)
    worst_depth = max((float(r.get("pen_max", 0.0)) for r, _ in ordered), default=0.0)
    worst_edge = max((float(r.get("worst_edge_stretch", 0.0)) for r, _ in ordered), default=0.0)

    header = [
        f"# {title}",
        f"Fingerprint: {fp_line}",
    ]
    if ignored_shapes:
        shown = ", ".join(ignored_shapes[:6]) + (f" (+{len(ignored_shapes) - 6})" if len(ignored_shapes) > 6 else "")
        header.append(f"Ignored helper shapes ({len(ignored_shapes)}): {shown}")
    header.append(
        f"Permanent presets -> Shapes: {total_shapes} ({clean_shapes} clean, {clip_shapes} clipping) | "
        f"Conf: {tot_conf} (maxD {worst_depth:.2f}) | Poke: {tot_poke} | OvHg: {tot_overhang} | "
        f"Susp: {tot_susp} | Spk: {tot_spikes} | Fold: {tot_folds} | Crsh: {tot_crush} | MaxEdge: {worst_edge:.1f}"
    )
    if temp_summary:
        header.append(
            f"Temporary (Devourment/BVore) -> clip: {temp_summary.get('clip_shapes', 0)}/{total_shapes} | "
            f"conf: {temp_summary.get('tot_conf', 0)} (maxD {temp_summary.get('max_depth', 0.0):.2f}) | "
            f"Spikes: {temp_summary.get('tot_spikes', 0)} | MaxEdge: {temp_summary.get('max_edge', 0.0):.1f}"
        )
    if ceiling_labels:
        c_counts = {"fixable": 0, "mesh-limited": 0, "needs-geometry": 0}
        for r, aliases in ordered:
            lbl = _ceiling_label_for(r, aliases, ceiling_labels) or "fixable"
            c_counts[lbl] = c_counts.get(lbl, 0) + 1
        header.append(
            f"Ceiling (proposed, default=fixable) -> fixable: {c_counts['fixable']} | "
            f"mesh-limited: {c_counts['mesh-limited']} | needs-geometry: {c_counts['needs-geometry']}"
        )
    header.extend([
        "",
        "Worst shapes (permanent presets):",
        f"{'Outfit / Shape [Pose]':<40} {'Conf':>5} {'Conf%':>6} {'Poke':>5} {'MaxD':>5} {'Spk':>4} {'Fld':>4} {'Crsh':>4} {'wEdge':>6}  Clusters",
        "-" * 114,
    ])

    offenders = [
        (r, aliases) for r, aliases in ordered
        if (
            r.get("pen_confirmed", 0) > 0 or r.get("pen_tris", 0) > 0
            or r.get("body_poke", 0) > 0 or r.get("pen_overhang", 0) > 0
            or r.get("spike_verts", 0) > 0 or r.get("fold_tris", 0) > 0
            or r.get("crush", 0) > 0 or float(r.get("worst_edge_stretch", 0.0)) >= 8.0
            or _smear_pct(r) >= 15.0
        )
    ]

    rows = []
    for r, aliases in offenders[:top_n]:
        label = _short_label(r, extra_count=len(aliases) - 1)
        if len(label) > 39:
            label = label[:36] + "..."
        clusters = r.get("clusters") or []
        cl_str = ", ".join(f"{c.get('label', '?')}({c.get('size', 0)}v@{c.get('max_depth', 0.0):.2f})" for c in clusters[:2])
        if len(clusters) > 2:
            cl_str += f" +{len(clusters) - 2}"
        c_lbl = _ceiling_label_for(r, aliases, ceiling_labels)
        if c_lbl and c_lbl != "fixable":
            cl_str = f"[{c_lbl}] {cl_str}".strip()
        rows.append(
            f"{label:<40} {int(r.get('pen_confirmed', 0)):>5} {_conf_pct(r):>5.1f}% {int(r.get('body_poke', 0)):>5} "
            f"{float(r.get('pen_max', 0.0)):>5.2f} {int(r.get('spike_verts', 0)):>4} {int(r.get('fold_tris', 0)):>4} "
            f"{int(r.get('crush', 0)):>4} {float(r.get('worst_edge_stretch', 0.0)):>6.1f}  {cl_str}"
        )

    if not rows:
        rows.append("(all shapes clean)")

    return _fit_lines(header, rows, [], max_lines=max_lines)


def _pose_base_name(pose_key):
    return str(pose_key or "").split("@", 1)[0]


def _temp_cap_for(pose_key, temp_caps):
    caps = temp_caps or DEFAULT_TEMP_CAPS
    base = _pose_base_name(pose_key)
    if base in caps:
        return caps[base]
    return caps.get("_default", (20.0, 29.0))


def classify_pose_change(pose_a, pose_b, is_temp=False, temp_caps=None, n_contact_a=0, n_contact_b=0):
    """
    Compares one matched pose under Compare v2 gates.
    Returns dict: {status, is_regression, improved, regressed, drift, pose_key}.
    """
    ca, cb = int(pose_a.get("pen_confirmed", 0)), int(pose_b.get("pen_confirmed", 0))
    ta, tb = int(pose_a.get("pen_tris", 0)), int(pose_b.get("pen_tris", 0))
    da, db = float(pose_a.get("pen_max", 0.0)), float(pose_b.get("pen_max", 0.0))
    cra, crb = int(pose_a.get("crush", 0)), int(pose_b.get("crush", 0))

    has_spikes = ("spike_verts" in pose_a) and ("spike_verts" in pose_b)
    sa = int(pose_a.get("spike_verts", 0))
    sb = int(pose_b.get("spike_verts", 0))
    ea, eb = float(pose_a.get("worst_edge_stretch", 0.0)), float(pose_b.get("worst_edge_stretch", 0.0))

    regressed = False
    improved = False
    drift = False

    if has_spikes:
        if sb > sa:
            regressed = True
        elif sb < sa:
            improved = True

    if is_temp:
        cap_d, cap_pct = _temp_cap_for(pose_b.get("pose_key", pose_a.get("pose_key", "")), temp_caps)
        nc_a = int(pose_a.get("n_contact", n_contact_a) or 0)
        nc_b = int(pose_b.get("n_contact", n_contact_b) or 0)
        pct_a = (100.0 * ca / nc_a) if nc_a > 0 else 0.0
        pct_b = (100.0 * cb / nc_b) if nc_b > 0 else 0.0

        if not has_spikes:
            if eb > TEMP_EDGE_PROXY_CAP and eb > ea + 0.5:
                regressed = True

        over_cap_a = (da > cap_d) or (nc_a > 0 and pct_a > cap_pct)
        over_cap_b = (db > cap_d) or (nc_b > 0 and pct_b > cap_pct)

        if over_cap_b:
            if not over_cap_a:
                regressed = True
            else:
                ratchet_c = max(3, 0.10 * ca)
                if (cb - ca) > ratchet_c or (db - da) > 0.5:
                    regressed = True
        elif over_cap_a and not over_cap_b:
            improved = True

        if (cb != ca) or (tb != ta) or (abs(db - da) > 1e-4) or (sb != sa):
            drift = True
    else:
        sig_c = max(3.0, 0.05 * ca)
        sig_t = max(3.0, 0.05 * ta)
        sig_cr = max(2.0, 0.10 * cra)

        if (cb - ca) >= sig_c or (tb - ta) >= sig_t or (db - da) >= 0.25 or (crb - cra) >= sig_cr:
            regressed = True
        if (ca - cb) >= sig_c or (ta - tb) >= sig_t or (da - db) >= 0.25 or (cra - crb) >= sig_cr:
            improved = True
        if (cb != ca) or (tb != ta) or (abs(db - da) > 1e-4) or (crb != cra) or (sb != sa):
            drift = True

        if ("body_poke" in pose_a) and ("body_poke" in pose_b):
            pka, pkb = int(pose_a.get("body_poke", 0)), int(pose_b.get("body_poke", 0))
            sig_pk = max(5.0, 0.05 * pka)
            if (pkb - pka) >= sig_pk:
                regressed = True
            elif (pka - pkb) >= sig_pk:
                improved = True
            if pkb != pka:
                drift = True

        if ("pen_overhang" in pose_a) and ("pen_overhang" in pose_b):
            oha, ohb = int(pose_a.get("pen_overhang", 0)), int(pose_b.get("pen_overhang", 0))
            sig_oh = max(5.0, 0.10 * oha)
            if (ohb - oha) >= sig_oh:
                regressed = True
            elif (oha - ohb) >= sig_oh:
                improved = True
            if ohb != oha:
                drift = True

        if ("fold_tris" in pose_a) and ("fold_tris" in pose_b):
            fla, flb = int(pose_a.get("fold_tris", 0)), int(pose_b.get("fold_tris", 0))
            sig_fl = max(2.0, 0.10 * fla)
            if (flb - fla) >= sig_fl:
                regressed = True
            elif (fla - flb) >= sig_fl:
                improved = True
            if flb != fla:
                drift = True

        if ("worst_edge_stretch" in pose_a) and ("worst_edge_stretch" in pose_b):
            if eb >= 6.0 and (eb - ea) >= 1.0:
                regressed = True
            elif ea >= 6.0 and (ea - eb) >= 1.0:
                improved = True
            if abs(eb - ea) >= 1.0:
                drift = True

    if regressed and improved:
        status = "mixed"
    elif regressed:
        status = "worse"
    elif improved:
        status = "better"
    elif drift:
        status = "drift"
    else:
        status = "same"

    return {
        "pose_key": pose_b.get("pose_key") or pose_a.get("pose_key") or "",
        "status": status,
        "is_regression": regressed,
        "improved": improved,
        "regressed": regressed,
        "drift": drift,
    }


def classify_change_detailed(rec_a, rec_b, temp_names=None, temp_caps=None):
    """Per-pose Compare v2 evaluation of a shape record pair."""
    t_names = set(temp_names) if temp_names is not None else DEFAULT_TEMP_PRESETS
    nc_a = int(rec_a.get("n_contact", 0) or 0)
    nc_b = int(rec_b.get("n_contact", 0) or 0)

    poses_a = {p["pose_key"]: p for p in rec_a.get("per_pose", []) if "pose_key" in p}
    poses_b = {p["pose_key"]: p for p in rec_b.get("per_pose", []) if "pose_key" in p}
    common_poses = sorted(set(poses_a) & set(poses_b))

    if not common_poses:
        pa = dict(rec_a)
        pb = dict(rec_b)
        pk = pb.get("pose_key") or pa.get("pose_key") or "pose@1.0"
        pa.setdefault("pose_key", pk)
        pb.setdefault("pose_key", pk)
        res = classify_pose_change(
            pa, pb,
            is_temp=(_pose_base_name(pk) in t_names),
            temp_caps=temp_caps,
            n_contact_a=nc_a,
            n_contact_b=nc_b,
        )
        pose_results = [res]
        any_reg = res["is_regression"]
        any_imp = res["improved"]
        status = res["status"]
        disp_pk, disp_a, disp_b = pk, pa, pb
    else:


        pose_results = []
        worst_reg = None
        best_imp = None
        for pk in common_poses:
            pa, pb = poses_a[pk], poses_b[pk]
            is_diag = _pose_base_name(pk) in DIAGNOSTIC_SWEEP_BASES
            r = classify_pose_change(
                pa, pb,
                is_temp=(_pose_base_name(pk) in t_names),
                temp_caps=temp_caps,
                n_contact_a=nc_a,
                n_contact_b=nc_b,
            )
            if is_diag:
                r["regressed"] = False
                r["is_regression"] = False
                r["improved"] = False
                if r["status"] in ("worse", "mixed", "better"):
                    r["status"] = "drift"
            pose_results.append(r)
            if r["regressed"]:
                score = (
                    int(pb.get("spike_verts", 0)) - int(pa.get("spike_verts", 0)),
                    int(pb.get("fold_tris", 0)) - int(pa.get("fold_tris", 0)),
                    int(pb.get("pen_confirmed", 0)) - int(pa.get("pen_confirmed", 0)),
                    int(pb.get("body_poke", 0)) - int(pa.get("body_poke", 0)),
                    float(pb.get("pen_max", 0.0)) - float(pa.get("pen_max", 0.0)),
                )
                if worst_reg is None or score > worst_reg[0]:
                    worst_reg = (score, pk, pa, pb)
            elif r["improved"]:
                score = (
                    int(pa.get("spike_verts", 0)) - int(pb.get("spike_verts", 0)),
                    int(pa.get("fold_tris", 0)) - int(pb.get("fold_tris", 0)),
                    int(pa.get("pen_confirmed", 0)) - int(pb.get("pen_confirmed", 0)),
                    int(pa.get("body_poke", 0)) - int(pb.get("body_poke", 0)),
                    float(pa.get("pen_max", 0.0)) - float(pb.get("pen_max", 0.0)),
                )
                if best_imp is None or score > best_imp[0]:
                    best_imp = (score, pk, pa, pb)

        any_reg = any(r["regressed"] for r in pose_results)
        any_imp = any(r["improved"] for r in pose_results)
        any_drift = any(r["drift"] for r in pose_results)

        if any_reg and any_imp:
            status = "mixed"
        elif any_reg:
            status = "worse"
        elif any_imp:
            status = "better"
        elif any_drift:
            status = "drift"
        else:
            status = "same"

        if worst_reg is not None:
            _, disp_pk, disp_a, disp_b = worst_reg
        elif best_imp is not None:
            _, disp_pk, disp_a, disp_b = best_imp
        else:
            disp_pk = rec_b.get("pose_key") or common_poses[0]
            disp_a = poses_a.get(disp_pk, rec_a)
            disp_b = poses_b.get(disp_pk, rec_b)

    sweep_a = rec_a.get("sweep") or {}
    sweep_b = rec_b.get("sweep") or {}
    sweep_reg = False
    sweep_imp = False
    sweep_diffs = []
    for bname in sorted(set(sweep_a) & set(sweep_b)):
        ba, bb = sweep_a[bname], sweep_b[bname]
        if bb.get("diagnostic") or (bname in DIAGNOSTIC_SWEEP_BASES):
            continue
        fa, fb = ba.get("first_fail_t") or {}, bb.get("first_fail_t") or {}
        for cls in ("Conf", "body_poke", "Spk", "Crsh", "stretch"):
            ta, tb = fa.get(cls), fb.get(cls)
            ea = 2.0 if ta is None else float(ta)
            eb = 2.0 if tb is None else float(tb)
            if eb < ea - 1e-6:
                sweep_reg = True
                sweep_diffs.append((bname, cls, ta, tb, "worse"))
            elif eb > ea + 1e-6:
                sweep_imp = True
                sweep_diffs.append((bname, cls, ta, tb, "better"))

    if sweep_reg:
        any_reg = True
        status = "mixed" if (any_imp or sweep_imp) else "worse"
    elif sweep_imp:
        status = "mixed" if any_reg else "better"

    return {
        "status": status,
        "is_regression": any_reg,
        "display_pose": disp_pk,
        "pose_a": disp_a,
        "pose_b": disp_b,
        "pose_results": pose_results,
        "sweep_diffs": sweep_diffs,
    }


def classify_change(rec_a, rec_b, temp_names=None, temp_caps=None):
    """Returns (status, is_regression) under Compare v2."""
    d = classify_change_detailed(rec_a, rec_b, temp_names=temp_names, temp_caps=temp_caps)
    return d["status"], d["is_regression"]


def _format_compare_row(rec_ref, pose_a, pose_b, status, display_pose, extra_count=0, n_contact_b=0):
    rec_show = dict(rec_ref)
    rec_show["pose_key"] = display_pose
    lbl = _short_label(rec_show, extra_count=extra_count)
    if len(lbl) > 33:
        lbl = lbl[:30] + "..."
    ca, cb = int(pose_a.get("pen_confirmed", 0)), int(pose_b.get("pen_confirmed", 0))
    pka, pkb = int(pose_a.get("body_poke", 0)), int(pose_b.get("body_poke", 0))
    da, db = float(pose_a.get("pen_max", 0.0)), float(pose_b.get("pen_max", 0.0))
    sa, sb = int(pose_a.get("spike_verts", 0)), int(pose_b.get("spike_verts", 0))
    cra, crb = int(pose_a.get("crush", 0)), int(pose_b.get("crush", 0))
    nc = int(pose_b.get("n_contact", n_contact_b) or 0)
    pct_b = (100.0 * cb / nc) if nc > 0 else 0.0
    c_str = f"{ca}->{cb}"
    pk_str = f"{pka}->{pkb}"
    d_str = f"{da:.2f}->{db:.2f}"
    s_str = f"{sa}->{sb}"
    cr_str = f"{cra}->{crb}"
    return (
        f"{lbl:<34} {status.upper():<6} {c_str:>10} {pk_str:>9} {pct_b:>5.1f}% "
        f"{d_str:>12} {s_str:>7} {cr_str:>8}"
    )


def format_compare_report(
    records_a,
    records_b,
    fp_a,
    fp_b,
    label_a="Before",
    label_b="After",
    max_lines=DEFAULT_MAX_LINES,
    temp_names=None,
    temp_caps=None,
):
    """Formats a <=60-line Compare v2 table and returns (text, summary_dict)."""
    map_a = {r["key"]: r for r in records_a if "key" in r}
    map_b = {r["key"]: r for r in records_b if "key" in r}
    common_keys = sorted(set(map_a) & set(map_b))
    missing_keys = sorted(set(map_a) - set(map_b))
    new_keys = sorted(set(map_b) - set(map_a))

    fp_diffs = compare_fingerprints(fp_a, fp_b)
    non_comparable = [d for d in fp_diffs if d.startswith(("judge_version", "check_mode", "inputs"))]

    grouped_pairs = {}
    group_order = []
    for k in common_keys:
        a, b = map_a[k], map_b[k]
        mha, dha = a.get("mesh_hash") or "", a.get("delta_hash") or ""
        mhb, dhb = b.get("mesh_hash") or "", b.get("delta_hash") or ""
        if mha and dha and mhb and dhb:
            gk = ("md", mha, dha, mhb, dhb)
        else:
            gk = ("key", k)
        if gk not in grouped_pairs:
            grouped_pairs[gk] = []
            group_order.append(gk)
        grouped_pairs[gk].append((k, a, b))

    counts = {"better": 0, "same": 0, "drift": 0, "worse": 0, "mixed": 0}
    reg_items, imp_items, all_items = [], [], []
    tot_ca = tot_cb = tot_pka = tot_pkb = tot_sa = tot_sb = tot_fla = tot_flb = tot_cra = tot_crb = 0
    conf_deltas = []

    for gk in group_order:
        members = grouped_pairs[gk]
        _, a, b = members[0]
        det = classify_change_detailed(a, b, temp_names=temp_names, temp_caps=temp_caps)
        st = det["status"]
        counts[st] += 1

        tot_ca += int(a.get("pen_confirmed", 0))
        tot_cb += int(b.get("pen_confirmed", 0))
        tot_pka += int(a.get("body_poke", 0))
        tot_pkb += int(b.get("body_poke", 0))
        tot_sa += int(a.get("spike_verts", 0))
        tot_sb += int(b.get("spike_verts", 0))
        tot_fla += int(a.get("fold_tris", 0))
        tot_flb += int(b.get("fold_tris", 0))
        tot_cra += int(a.get("crush", 0))
        tot_crb += int(b.get("crush", 0))
        conf_deltas.append(int(b.get("pen_confirmed", 0)) - int(a.get("pen_confirmed", 0)))

        item = {
            "key": b["key"],
            "aliases": [m[0] for m in members],
            "status": st,
            "is_regression": det["is_regression"],
            "display_pose": det["display_pose"],
            "a": a,
            "b": b,
            "pose_a": det["pose_a"],
            "pose_b": det["pose_b"],
        }
        all_items.append(item)
        if det["is_regression"]:
            reg_items.append(item)
        elif st == "better":
            imp_items.append(item)

    reg_items.sort(key=lambda it: (
        -(int(it["pose_b"].get("spike_verts", 0)) - int(it["pose_a"].get("spike_verts", 0))),
        -(int(it["pose_b"].get("fold_tris", 0)) - int(it["pose_a"].get("fold_tris", 0))),
        -(int(it["pose_b"].get("pen_confirmed", 0)) - int(it["pose_a"].get("pen_confirmed", 0))),
        -(int(it["pose_b"].get("body_poke", 0)) - int(it["pose_a"].get("body_poke", 0))),
        -(float(it["pose_b"].get("pen_max", 0.0)) - float(it["pose_a"].get("pen_max", 0.0))),
        it["key"],
    ))
    imp_items.sort(key=lambda it: (
        -(int(it["pose_a"].get("spike_verts", 0)) - int(it["pose_b"].get("spike_verts", 0))),
        -(int(it["pose_a"].get("fold_tris", 0)) - int(it["pose_b"].get("fold_tris", 0))),
        -(int(it["pose_a"].get("pen_confirmed", 0)) - int(it["pose_b"].get("pen_confirmed", 0))),
        -(int(it["pose_a"].get("body_poke", 0)) - int(it["pose_b"].get("body_poke", 0))),
        -(float(it["pose_a"].get("pen_max", 0.0)) - float(it["pose_b"].get("pen_max", 0.0))),
        it["key"],
    ))

    med_delta = float(median(conf_deltas)) if conf_deltas else 0.0
    total_regressions = len(reg_items) + len(missing_keys)

    header = [
        f"# Compare v2: {label_a} vs {label_b}",
        f"{label_a}: {fp_a.get('summary', '?') if isinstance(fp_a, dict) else fp_a}",
        f"{label_b}: {fp_b.get('summary', '?') if isinstance(fp_b, dict) else fp_b}",
    ]
    if non_comparable:
        header.append("WARNING (runs differ in judge/mode/inputs): " + "; ".join(non_comparable))
    header.extend([
        (
            f"Grouped: {len(all_items)} (raw {len(common_keys)}) | Better: {counts['better']} | "
            f"Same: {counts['same']} | Drift: {counts['drift']} | Mixed: {counts['mixed']} | "
            f"Worse: {counts['worse']} | Missing: {len(missing_keys)} | New: {len(new_keys)} | Reg: {total_regressions}"
        ),
        (
            f"Totals: Conf {tot_ca}->{tot_cb} | Poke {tot_pka}->{tot_pkb} | Spikes {tot_sa}->{tot_sb} | "
            f"Fold {tot_fla}->{tot_flb} | Crush {tot_cra}->{tot_crb} | Median Conf delta: {med_delta:+.1f}"
        ),
        "",
        f"{'Shape [Pose]':<34} {'Status':<6} {'Conf':>10} {'Poke':>9} {'Conf%':>6} {'MaxD':>12} {'Spk':>7} {'Crsh':>8}",
        "-" * 101,
    ])

    reg_rows = []
    for mk in missing_keys:
        ma = map_a[mk]
        c_str = f"{ma.get('pen_confirmed', 0)}->?"
        pk_str = f"{ma.get('body_poke', 0)}->?"
        d_str = f"{float(ma.get('pen_max', 0.0)):.2f}->?"
        s_str = f"{ma.get('spike_verts', 0)}->?"
        cr_str = f"{ma.get('crush', 0)}->?"
        reg_rows.append(
            f"{_short_label(ma)[:34]:<34} {'MISS':<6} {c_str:>10} {pk_str:>9} {'?':>6} "
            f"{d_str:>12} {s_str:>7} {cr_str:>8}"
        )
    for it in reg_items:
        reg_rows.append(_format_compare_row(
            it["b"], it["pose_a"], it["pose_b"], it["status"], it["display_pose"],
            extra_count=len(it["aliases"]) - 1, n_contact_b=it["b"].get("n_contact", 0),
        ))

    imp_rows = [
        _format_compare_row(
            it["b"], it["pose_a"], it["pose_b"], it["status"], it["display_pose"],
            extra_count=len(it["aliases"]) - 1, n_contact_b=it["b"].get("n_contact", 0),
        )
        for it in imp_items
    ]

    avail = max(1, max_lines - len(header))
    rows = []
    if reg_rows and imp_rows:
        if avail <= 3:
            rows.extend(reg_rows[:avail])
        else:
            rem_avail = avail - 1  # reserve "-- Top improvements --"
            reg_budget = max(1, rem_avail // 2)
            imp_budget = max(1, rem_avail - reg_budget)
            if len(imp_rows) < imp_budget:
                reg_budget += imp_budget - len(imp_rows)
            elif len(reg_rows) < reg_budget:
                imp_budget += reg_budget - len(reg_rows)
            n_reg = len(reg_rows) if len(reg_rows) <= reg_budget else max(1, reg_budget - 1)
            n_imp = len(imp_rows) if len(imp_rows) <= imp_budget else max(1, imp_budget - 1)
            rows.extend(reg_rows[:n_reg])
            if len(reg_rows) > n_reg:
                rows.append(f"... +{len(reg_rows) - n_reg} more regression(s) in JSON")
            rows.append("-- Top improvements --")
            rows.extend(imp_rows[:n_imp])
            if len(imp_rows) > n_imp:
                rows.append(f"... +{len(imp_rows) - n_imp} more improvement(s) in JSON")
    elif reg_rows:
        rows.extend(reg_rows)
    elif imp_rows:
        rows.extend(imp_rows)
    else:
        rows.append("(no significant gated changes)")

    summary = {
        "matched": len(common_keys),
        "matched_grouped": len(all_items),
        "only_a": len(missing_keys),
        "only_b": len(new_keys),
        "missing": len(missing_keys),
        "new": len(new_keys),
        "better": counts["better"],
        "same": counts["same"],
        "drift": counts["drift"],
        "mixed": counts["mixed"],
        "worse": counts["worse"],
        "regressions": total_regressions,
        "totals": {
            "conf_a": tot_ca, "conf_b": tot_cb,
            "poke_a": tot_pka, "poke_b": tot_pkb,
            "spikes_a": tot_sa, "spikes_b": tot_sb,
            "fold_a": tot_fla, "fold_b": tot_flb,
            "crush_a": tot_cra, "crush_b": tot_crb,
            "median_conf_delta": med_delta,
        },
        "non_comparable": non_comparable,
        "details": [
            {
                "key": it["key"],
                "aliases": it["aliases"],
                "status": it["status"],
                "is_regression": it["is_regression"],
                "display_pose": it["display_pose"],
                "conf": [int(it["pose_a"].get("pen_confirmed", 0)), int(it["pose_b"].get("pen_confirmed", 0))],
                "poke": [int(it["pose_a"].get("body_poke", 0)), int(it["pose_b"].get("body_poke", 0))],
                "overhang": [int(it["pose_a"].get("pen_overhang", 0)), int(it["pose_b"].get("pen_overhang", 0))],
                "max_d": [float(it["pose_a"].get("pen_max", 0.0)), float(it["pose_b"].get("pen_max", 0.0))],
                "spikes": [int(it["pose_a"].get("spike_verts", 0)), int(it["pose_b"].get("spike_verts", 0))],
                "fold": [int(it["pose_a"].get("fold_tris", 0)), int(it["pose_b"].get("fold_tris", 0))],
                "crush": [int(it["pose_a"].get("crush", 0)), int(it["pose_b"].get("crush", 0))],
                "worst_edge": [float(it["pose_a"].get("worst_edge_stretch", 0.0)), float(it["pose_b"].get("worst_edge_stretch", 0.0))],
            }
            for it in (reg_items + imp_items)
        ],
    }
    return _fit_lines(header, rows, [], max_lines=max_lines), summary


def _fmt_t_val(t):
    return "-" if t is None else f"{float(t):g}"


def format_sweep_report(
    records,
    fingerprint,
    title="DV Weight Sweep",
    max_lines=DEFAULT_MAX_LINES,
    top_n=28,
    runtime_s=None,
    ignored_shapes=None,
    ceiling_labels=None,
):
    """Formats a deterministic <=60-line continuous weight sweep report."""
    fp_line = fingerprint.get("summary", str(fingerprint)) if isinstance(fingerprint, dict) else str(fingerprint)
    grouped = group_identical_records(records)

    base_names = []
    for r, _ in grouped:
        for bn in (r.get("sweep") or {}):
            if bn not in base_names:
                base_names.append(bn)
    gated_bases = [b for b in base_names if not any((r.get("sweep") or {}).get(b, {}).get("diagnostic", b in DIAGNOSTIC_SWEEP_BASES) for r, _ in grouped)]
    diag_bases = [b for b in base_names if b not in gated_bases]

    def _earliest_fail(rec, bases):
        ts = []
        sw = rec.get("sweep") or {}
        for b in bases:
            ft = (sw.get(b) or {}).get("first_fail_t", {}).get("any")
            if ft is not None:
                ts.append(float(ft))
        return min(ts) if ts else None

    clean_gated = sum(1 for r, _ in grouped if _earliest_fail(r, gated_bases) is None) if gated_bases else 0
    rt_str = f" | Runtime: {runtime_s:.1f}s" if runtime_s is not None else ""

    header = [
        f"# {title}{rt_str}",
        f"Fingerprint: {fp_line}",
    ]
    if ignored_shapes:
        shown = ", ".join(ignored_shapes[:6]) + (f" (+{len(ignored_shapes) - 6})" if len(ignored_shapes) > 6 else "")
        header.append(f"Ignored helper shapes ({len(ignored_shapes)}): {shown}")
    if gated_bases:
        g_parts = []
        for b in gated_bases:
            b_clean = sum(1 for r, _ in grouped if ((r.get("sweep") or {}).get(b) or {}).get("first_fail_t", {}).get("any") is None)
            g_parts.append(f"{b}:{b_clean}/{len(grouped)} clean")
        header.append(f"Gated Sweep -> {clean_gated}/{len(grouped)} clean across all t | " + ", ".join(g_parts))
    if diag_bases:
        d_parts = []
        for b in diag_bases:
            b_clean = sum(1 for r, _ in grouped if ((r.get("sweep") or {}).get(b) or {}).get("first_fail_t", {}).get("any") is None)
            d_parts.append(f"{b}:{b_clean}/{len(grouped)} clean")
        header.append("Diagnostic (non-gating) -> " + ", ".join(d_parts))
    if ceiling_labels:
        c_counts = {"fixable": 0, "mesh-limited": 0, "needs-geometry": 0}
        for r, aliases in grouped:
            lbl = _ceiling_label_for(r, aliases, ceiling_labels) or "fixable"
            c_counts[lbl] = c_counts.get(lbl, 0) + 1
        header.append(
            f"Ceiling (proposed, default=fixable) -> fixable: {c_counts['fixable']} | "
            f"mesh-limited: {c_counts['mesh-limited']} | needs-geometry: {c_counts['needs-geometry']}"
        )

    header.extend([
        "",
        f"{'Outfit / Shape':<34} {'Base':<14} {'Fail@t':>6} {'Conf@t':>6} {'Poke@t':>6} {'Spk@t':>6} {'Crsh@t':>6} {'Str@t':>6} {'MaxD':>5} {'wEdg':>5} {'Flt':>4}",
        "-" * 107,
    ])

    offenders = []
    target_bases = gated_bases or base_names
    for r, aliases in grouped:
        sw = r.get("sweep") or {}
        best_b = None
        best_score = None
        for b in target_bases:
            info = sw.get(b)
            if not info:
                continue
            ft = info.get("first_fail_t") or {}
            w = info.get("worst") or {}
            f_any = ft.get("any")
            sc = (
                2.0 if f_any is None else float(f_any),
                -int(w.get("pen_confirmed", 0)),
                -int(w.get("body_poke", 0)),
                -int(w.get("spike_verts", 0)) - int(w.get("fold_tris", 0)),
                -float(w.get("pen_max", 0.0)),
            )
            if best_score is None or sc < best_score:
                best_score = sc
                best_b = (b, info)
        if best_b is not None:
            b, info = best_b
            if (info.get("first_fail_t") or {}).get("any") is not None:
                offenders.append((best_score, r, aliases, b, info))

    offenders.sort(key=lambda x: (x[0][0], x[0][1], x[0][2], x[0][3], str(x[1].get("key", ""))))

    rows = []
    for _, r, aliases, b, info in offenders[:top_n]:
        lbl = _short_label(dict(r, pose_key=""), extra_count=len(aliases) - 1)
        if len(lbl) > 33:
            lbl = lbl[:30] + "..."
        ft = info.get("first_fail_t") or {}
        w = info.get("worst") or {}
        c_lbl = _ceiling_label_for(r, aliases, ceiling_labels)
        c_sfx = f" [{c_lbl}]" if (c_lbl and c_lbl != "fixable") else ""
        rows.append(
            f"{lbl:<34} {b[:14]:<14} {_fmt_t_val(ft.get('any')):>6} {_fmt_t_val(ft.get('Conf')):>6} "
            f"{_fmt_t_val(ft.get('body_poke')):>6} {_fmt_t_val(ft.get('Spk')):>6} {_fmt_t_val(ft.get('Crsh')):>6} "
            f"{_fmt_t_val(ft.get('stretch')):>6} {float(w.get('pen_max', 0.0)):>5.2f} "
            f"{float(w.get('worst_edge_stretch', 0.0)):>5.1f} {int(w.get('float_n', 0)):>4}{c_sfx}"
        )

    if not rows:
        rows.append("(all shapes clean across entire sweep)")

    return _fit_lines(header, rows, [], max_lines=max_lines)


def save_run_json(filepath, records, fingerprint, extra=None):
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    payload = {
        "fingerprint": fingerprint,
        "records": sorted(records, key=lambda r: str(r.get("key", ""))),
    }
    if extra:
        payload["extra"] = extra
    tmp = filepath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    os.replace(tmp, filepath)


def load_run_json(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def append_experiment(
    log_path,
    exp_id,
    hypothesis,
    change,
    fp_before,
    fp_after,
    compare_summary,
    verdict,
    author="human",
    task="",
    notes="",
):
    """Appends one JSON line to .dv_bench/experiments.jsonl."""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    entry = {
        "id": exp_id,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": author,
        "task": task,
        "hypothesis": hypothesis,
        "change": change,
        "fp_before": fp_before.get("hash") if isinstance(fp_before, dict) else fp_before,
        "fp_after": fp_after.get("hash") if isinstance(fp_after, dict) else fp_after,
        "summary": compare_summary,
        "verdict": verdict,
        "notes": notes,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def load_experiments(log_path):
    if not os.path.isfile(log_path):
        return []
    out = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out