"""P16a immutable, data-only WS5 capture and replay verification."""
from contextlib import redirect_stdout
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import scipy
from scipy.sparse import csr_matrix, isspmatrix_csr
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 1


def upstream_hash(path):
    """Exclude only isolated stress functions that a full control replay exercises."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "MorphConformEngine":
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and method.name == "calibrate_stacked_stress_pose":
                    method.body = []
        if isinstance(node, ast.FunctionDef) and node.name in ("run_stress_rounds", "limit_pose_stretch"):
            node.body = []
    return hashlib.sha256(ast.dump(tree).encode()).hexdigest()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def dependencies(probe, target):
    """Resolve the same preset files and OSP-relative assets as the native probe."""
    converter, bench = probe.Converter, probe.Bench
    files = {Path(bench.TEST_PACK_PATH)}
    zap = bench.find_build_selection_xml()
    if zap:
        files.add(Path(zap))
    reference = Path(converter.resolve_existing_osp(converter.REF_BODY_OSP_PATH))
    for osp, names in ((Path(target["osp"]), target["slidersets"]),
                       (reference, [converter.REF_SLIDERSET_NAME])):
        files.add(osp)
        sets = converter.parse_xml_safe(str(osp)).getroot().findall("SliderSet")
        selected = [s for s in sets if not names or s.get("name") in names]
        if not selected:
            raise ValueError(f"Cannot resolve cache input SliderSet in {osp}")
        for ss in selected:
            root = osp.parent.parent / "ShapeData"
            folder, source, osds = converter.sset_osd_paths(ss)
            nif = root / folder / source
            if not nif.is_file():
                raise ValueError(f"Missing native source mesh {nif}")
            files.add(nif)
            files.update(root / path for path in osds)
    original = converter.find_preset_xml

    def record(*args, **kwargs):
        path = original(*args, **kwargs)
        if path:
            files.add(Path(path))
        return path

    with patch.object(converter, "find_preset_xml", record), redirect_stdout(io.StringIO()):
        converter.resolve_stress_poses(converter.Config.STRESS_PRESETS)
        bench._resolve_sweep_bases("BustierXL,PlusOnBaphomet,PlusXLOnly")
    assets = {str(p.resolve()): digest(p) if p.is_file() else None for p in files}
    code = {name: digest(ROOT / name) for name in (
        "Config.py", "Common.py", "Converter.py", "MorphEngine.py", "bench/Bench.py",
        "ActiveSetClear.py", "bench/Report.py",
        "bench/Metrics.py", "tools/ws5_native_audit.py", "tools/ws5_pre_stress_trace.py",
        "tools/ws5_native_context.py", "tools/ws5_native_correction.py", "tools/ws5_stress_trace.py",
        "tools/ws5_upstream.py", "tools/ws5_probe.py", "tools/ws5_native.py",
        "tools/ws5_visual_audit.py", "tools/ws5_replay_cache.py",
    )}
    upstream = {name: upstream_hash(ROOT / name) for name in ("Converter.py", "MorphEngine.py")}
    cfg = converter.Config
    asc = dict(enabled=cfg.ENABLE_ACTIVE_SET_CLEAR, trial=cfg.ACTIVE_SET_TRIAL,
               rounds=cfg.ACTIVE_SET_CLEAR_MAX_ROUNDS)
    return dict(assets=assets, code=code, upstream=upstream, asc=asc, python=platform.python_version(), numpy=np.__version__,
                scipy=scipy.__version__, schema=SCHEMA)


def check_dependencies(saved, current, *, allow_stress_replay=False):
    if saved.get("asc") != current.get("asc"):
        raise ValueError("Stale cache ASC configuration")
    for layer in ("schema", "python", "numpy", "scipy", "assets", "upstream", "code"):
        if saved[layer] != current[layer]:
            if layer in ("assets", "code", "upstream"):
                a, b = saved[layer], current[layer]
                changes = [key for key in a.keys() | b.keys() if key not in a or key not in b or a[key] != b[key]]
                if allow_stress_replay and layer == "code" and set(changes) <= set(saved["upstream"]):
                    return sorted(changes)
                raise ValueError(f"Stale cache {layer}: {sorted(changes)}")
            raise ValueError(f"Stale cache {layer}")
    return []


def pack(value, arrays):
    if isinstance(value, (np.ndarray, np.generic)):
        array = np.asarray(value)
        if array.dtype.hasobject:
            raise ValueError("Object arrays cannot be cached")
        name = f"a{len(arrays)}"
        arrays[name] = array
        return ["scalar" if isinstance(value, np.generic) else "array", name]
    if isspmatrix_csr(value):
        return ["csr", pack((value.data, value.indices, value.indptr, value.shape), arrays)]
    if isinstance(value, dict):
        return ["dict", [[pack(k, arrays), pack(v, arrays)] for k, v in value.items()]]
    if isinstance(value, (list, tuple, set, frozenset)):
        return [type(value).__name__, [pack(v, arrays) for v in value]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    raise TypeError(f"Unsupported cache value {type(value).__name__}")


def unpack(value, arrays):
    if not isinstance(value, list):
        return value
    kind, data = value
    if kind == "array":
        return arrays[data]
    if kind == "scalar":
        return arrays[data][()]
    if kind == "dict":
        return {unpack(k, arrays): unpack(v, arrays) for k, v in data}
    if kind == "csr":
        values, indices, indptr, shape = unpack(data, arrays)
        return csr_matrix((values, indices, indptr), shape=shape)
    factory = {"list": list, "tuple": tuple, "set": set, "frozenset": frozenset}[kind]
    return factory(unpack(v, arrays) for v in data)


def write_bundle(folder, state, identity):
    arrays = {}
    encoded = pack(state, arrays)
    np.savez(folder / "arrays.npz", **arrays)
    manifest = dict(schema=SCHEMA, identity=identity, arrays_sha256=digest(folder / "arrays.npz"), state=encoded)
    raw = json.dumps(manifest, allow_nan=False, separators=(",", ":")).encode()
    (folder / "manifest.json").write_bytes(raw)
    (folder / "manifest.sha256").write_text(hashlib.sha256(raw).hexdigest(), encoding="ascii")


def read_bundle(folder, check=None):
    raw = (folder / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != (folder / "manifest.sha256").read_text(encoding="ascii"):
        raise ValueError("Cache manifest checksum mismatch")
    manifest = json.loads(raw)
    if manifest["schema"] != SCHEMA:
        raise ValueError("Unsupported cache schema")
    if check:
        check(manifest["identity"])
    if digest(folder / "arrays.npz") != manifest["arrays_sha256"]:
        raise ValueError("Cache array checksum mismatch")
    with np.load(folder / "arrays.npz", allow_pickle=False) as arrays:
        return manifest["identity"], unpack(manifest["state"], arrays)


def restore(state, probe):
    capture = state["capture"]
    ref = SimpleNamespace(**state["reference"])
    ref.base_tree = cKDTree(ref.base_verts)
    ref.base_tri_tree = cKDTree(ref.base_tri_centers, balanced_tree=False) if len(ref.base_tri_centers) else None
    capture["ref"] = ref
    capture["engine"] = probe.MorphEngine.MorphConformEngine(ref, **state["engine_options"])
    for name in ("sg", "pre_sg"):
        capture[name] = probe.Converter.ShapeGeom(**capture[name])
    state["body"] = probe.ws5_native_context.native_ref(state["parts"])
    return state


def verify(state, probe):
    c = state["capture"]
    guards = c["guards"]
    if len(guards) != 27 or len({g["pose_key"] for g in guards}) != 27:
        raise ValueError("Expected 27 distinct native guards")
    replay = probe.ws5_upstream.replay(
        probe.Converter, c["engine"], c["pre_sg"], c["fields"], c["editable"], c["stress"],
    )
    probe.ws5_upstream.require_parity(replay, c["legacy"])
    for name, field in replay.items():
        if field.dtype != c["legacy"][name].dtype or field.tobytes() != c["legacy"][name].tobytes():
            raise ValueError(f"Replay byte mismatch for {name}")
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    metrics, stack = probe.Metrics, probe.MorphEngine.stack_weighted_deltas
    sg = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])
    rest = metrics.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    oracle = metrics.build_rest_oracle(sg.verts, sg.tris, rest,
        eps_rest=float(scoring.get("eps_rest", metrics.DEFAULT_EPS_REST)))
    for guard in guards:
        name, w = guard["pose_key"], guard["weights"]
        surface = metrics.prepare_body_surface(body.base_verts + stack(body.body_eval_deltas, w, body.base_verts),
                                               body.base_tri_arr)
        for stage, fields, verts in (("h9b_disk", cloth["fields"], sg.verts),
                                     ("pre_stress", state["completed_pre"], c["sg"].verts)):
            posed = (verts.astype(np.float64) + stack(fields, w, verts).astype(np.float64)).astype(sg.verts.dtype)
            score = probe.judge_snapshot(sg, posed, surface, rest, oracle, scoring, name)
            expected = state["scores"][name][stage]
            for key in probe.ws5_native_correction.JUDGE_MEASURES:
                if score[key] != expected[key]:
                    raise ValueError(f"Judge mismatch {name} {stage} {key}: {score[key]} vs {expected[key]}")
    return dict(replay_bytes=True, native_metrics=True, guards=len(guards))


def publish(probe, directory, summary, capture, context, report, scoring, initial):
    if not (report["byte_parity"]["passed"] and report["stress_calls"]["replay_parity"]
            and report["reconstruction"]["passed"]):
        raise ValueError("Native verification incomplete")
    target = summary["probe_target"]
    check_dependencies(initial, dependencies(probe, target))
    identity = dict(run=summary["run"], target=target, fingerprint=summary["fingerprint"],
                    key=capture["key"], inputs=initial)
    state = dict(context, scoring=scoring, native_byte_parity=report["byte_parity"],
                 scores={k: v["native_judge"] for k, v in report["poses"].items()},
                 reference={k: v for k, v in vars(capture["ref"]).items()
                            if k not in ("base_tree", "base_tri_tree")},
                 engine_options={k: getattr(capture["engine"], k)
                                 for k in ("margin", "single_margin", "normal_threshold")},
                 capture={k: v for k, v in capture.items() if k not in ("ref", "engine", "pre_sg", "sg")})
    for name in ("pre_sg", "sg"):
        state["capture"][name] = vars(capture[name])
    destination = Path(directory) / "replay_cache"
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        folder = Path(temporary) / "candidate"
        folder.mkdir()
        write_bundle(folder, state, identity)
        _, loaded = read_bundle(folder)
        parity = verify(restore(loaded, probe), probe)
        check_dependencies(initial, dependencies(probe, target))
        os.rename(folder, destination)
    return dict(path=str(destination), schema=SCHEMA, **parity)
