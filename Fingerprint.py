"""
Fingerprint.py — Reproducible Run Fingerprints
==============================================
Captures solver code, result-affecting Config values (including STRESS_PRESETS
and STRESS_TARGET_MIN_WEIGHT), input identity, and judge version/code/mode so
comparisons can detect non-comparable runs. Pure stdlib + Config.
"""

import hashlib
import json
import os

import Config as _DefaultConfig

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

RESULT_CONFIG_KEYS = (
    "ENGINE_VERSION",
    "REF_BODY_OSP_PATH",
    "REF_SLIDERSET_NAME",
    "PATCH_EXISTING_SLIDERS",
    "ENABLE_STRESS_POSE_CALIBRATION",
    "STRETCH_LIMIT_RATIO",
    "ENABLE_COARSE_STRETCH_FIX",
    "CLEFT_X_LIMIT",
    "RIGID_CHARM_MAX_VERTS",
    "RIGID_CHARM_MAX_EXTENT",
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
    engine_hash = _sha256_short(_canonical_json(engine_payload))

    config_payload = build_config_payload(config_mod=cfg, resolved_presets=resolved_presets)
    config_hash = _sha256_short(_canonical_json(config_payload))

    norm_osps = sorted(os.path.normcase(os.path.normpath(p)).replace("\\", "/") for p in input_osps)
    norm_shapes = {str(k): str(v) for k, v in sorted((shape_hashes or {}).items())}
    inputs_payload = {"osps": norm_osps, "shapes": norm_shapes}
    inputs_hash = _sha256_short(_canonical_json(inputs_payload))

    judge_payload = {
        "judge_version": str(judge_version),
        "check_mode": str(check_mode),
        "Metrics.py": hash_file(os.path.join(repo_root, "Metrics.py")),
        "Report.py": hash_file(os.path.join(repo_root, "Report.py")),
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