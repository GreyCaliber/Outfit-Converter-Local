"""Opt-in read-only capture of pre-stress single-slider and stretch-limiter corrections.

Installed only by diagnostic callers. Never modifies production solver outputs
or injects fixed/untraced data into live conversion state.
"""
from contextlib import contextmanager
import hashlib
from unittest.mock import patch
from weakref import ref

import numpy as np

SKIP_ZERO_THRESHOLD = 1e-5


def _array_hash(hasher, arr):
    arr = np.ascontiguousarray(arr)
    hasher.update(repr(arr.shape).encode("ascii"))
    hasher.update(arr.dtype.str.encode("ascii"))
    hasher.update(arr.tobytes())


def mesh_digest(verts, tris):
    """Content identity over full vertex coordinates and triangle connectivity."""
    h = hashlib.sha256()
    _array_hash(h, np.asarray(verts))
    _array_hash(h, np.zeros((0, 3), dtype=np.int32) if tris is None else np.asarray(tris))
    return h.hexdigest()


def verts_topo_digest(verts, topo):
    """Shape identity available to both conform and limit_delta_stretch calls."""
    h = hashlib.sha256()
    _array_hash(h, np.asarray(verts))
    if isinstance(topo, dict):
        for key in ("edges_u", "edges_v"):
            if key in topo and topo[key] is not None:
                h.update(key.encode("ascii"))
                _array_hash(h, np.asarray(topo[key]))
    return h.hexdigest()


def _copy_opt(arr):
    return None if arr is None else np.array(arr, copy=True)


def _patch_method_or_attr(target, name, wrapper_for_unbound, wrapper_for_bound):
    orig = getattr(target, name)
    replacement = wrapper_for_unbound(orig) if isinstance(target, type) else wrapper_for_bound(orig)
    return patch.object(target, name, new=replacement)


class PreStressTrace:
    """Capture single-slider conform, nested pushout, and stretch-limiter deltas."""

    def __init__(self, converter, engine_target):
        self.converter = converter
        self.engine_target = engine_target
        self._live = {}
        self._active_conform = []
        self._stress_depth = 0

    def _reset_transient(self):
        self._active_conform.clear()
        self._stress_depth = 0

    def clear(self):
        self._live.clear()
        self._reset_transient()

    def _get_or_create_entry(self, verts, tris, topo):
        vid = id(verts)
        m_digest = mesh_digest(verts, tris)
        vt_digest = verts_topo_digest(verts, topo)
        entry = self._live.get(vid)
        if entry is not None:
            if entry["mesh_digest"] != m_digest or entry["vt_digest"] != vt_digest:
                raise ValueError("Shape object identity reused across different geometries")
            return entry
        entry = {
            "verts_id": vid,
            "mesh_digest": m_digest,
            "vt_digest": vt_digest,
            "sliders": {},
            "delta_queue": {},
            "order": [],
        }
        self._live[vid] = entry
        return entry

    def _lookup_for_stretch(self, verts, topo, delta):
        vid = id(verts)
        vt_digest = verts_topo_digest(verts, topo)
        entry = self._live.get(vid)
        if entry is not None and entry["vt_digest"] == vt_digest:
            return entry
        matches = [item for item in self._live.values() if item["vt_digest"] == vt_digest]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            did = id(delta)
            by_delta = [
                item for item in matches
                if any(source() is delta for source, _ in item["delta_queue"].get(did, ()))
            ]
            if len(by_delta) == 1:
                return by_delta[0]
            raise ValueError("Ambiguous identical-geometry shape during Converter.limit_delta_stretch")
        return None

    def _match_slider_for_stretch(self, entry, delta):
        did = id(delta)
        # A skipped conform result can be collected and its id reused by a later slider.
        queue = [
            (source, name) for source, name in entry["delta_queue"].pop(did, ())
            if source() is delta
        ]
        if queue:
            _, slider_name = queue.pop(0)
            if queue:
                entry["delta_queue"][did] = queue
            return slider_name
        # Defensive fallback when an intermediate buffer copy occurred before stretch.
        for slider_name in entry["order"]:
            rec = entry["sliders"][slider_name]
            if rec["stretch_pre_delta"] is None and rec["conform_delta"] is not None:
                if np.array_equal(rec["conform_delta"], delta):
                    return slider_name
        return None

    @contextmanager
    def installed(self):
        self._reset_transient()
        stack = []

        def wrap_conform(orig, *, is_bound):
            def traced(*raw_args, **kwargs):
                if is_bound:
                    engine_self, pos = None, raw_args
                else:
                    engine_self, pos = raw_args[0], raw_args[1:]
                armor_verts = kwargs.get("armor_verts", pos[0])
                armor_tris = kwargs.get("armor_tris", pos[2])
                topo = kwargs.get("topo", pos[3] if len(pos) > 3 else None)
                slider_name = kwargs.get("slider_name", pos[5])
                existing_delta = kwargs.get("existing_delta", pos[6] if len(pos) > 6 else None)
                is_body = bool(kwargs.get("is_body", pos[7] if len(pos) > 7 else False))

                if is_body or self._stress_depth > 0:
                    return orig(*raw_args, **kwargs)

                authored_copy = _copy_opt(existing_delta)
                frame = {
                    "engine_self": engine_self,
                    "verts": armor_verts,
                    "mesh_digest": mesh_digest(armor_verts, armor_tris),
                    "vt_digest": verts_topo_digest(armor_verts, topo),
                    "push_calls": [],
                }
                self._active_conform.append(frame)
                try:
                    result = orig(*raw_args, **kwargs)
                finally:
                    self._active_conform.pop()

                entry = self._get_or_create_entry(armor_verts, armor_tris, topo)
                conform_copy = np.array(result, copy=True)
                if len(frame["push_calls"]) > 1:
                    raise ValueError(f"Unexpected multiple pushout calls ({len(frame['push_calls'])}) in conform_single_slider_delta for {slider_name}")
                push_call = frame["push_calls"][0] if frame["push_calls"] else None
                push_entry = push_call["push_entry_delta"] if push_call is not None else None
                push_vec = push_call["push_vector"] if push_call is not None else None
                push_count = push_call["push_moved_count"] if push_call is not None else None

                # Record which path ran even when conforming left the authored field intact.
                path = "generated" if authored_copy is None else "authored_upgrade"

                rec = {
                    "slider": slider_name,
                    "path": path,
                    "editable": None,
                    "authored_input": authored_copy,
                    "push_entry_delta": push_entry,
                    "push_vector": push_vec,
                    "push_moved_count": push_count,
                    "conform_delta": conform_copy,
                    "stretch_pre_delta": None,
                    "stretch_post_delta": None,
                    "stretch_changed_verts": None,
                    "terminal_delta": conform_copy,
                    "authored_upgrade_net_change": (
                        (conform_copy - authored_copy).copy() if path == "authored_upgrade" else None
                    ),
                    "post_push_conform_change": (
                        (conform_copy - push_entry).copy() if push_entry is not None else None
                    ),
                    "stretch_net_change": None,
                }
                if slider_name not in entry["sliders"]:
                    entry["order"].append(slider_name)
                entry["sliders"][slider_name] = rec
                entry["delta_queue"].setdefault(id(result), []).append((ref(result), slider_name))
                return result

            return traced

        def wrap_pushout(orig, *, is_bound):
            def traced(*raw_args, **kwargs):
                if self._stress_depth > 0 or not self._active_conform:
                    return orig(*raw_args, **kwargs)
                if is_bound:
                    engine_self, pos = None, raw_args
                else:
                    engine_self, pos = raw_args[0], raw_args[1:]
                frame = self._active_conform[-1]
                armor_verts = kwargs.get("armor_verts", pos[0])
                morphed_armor = kwargs.get("morphed_armor", pos[6])
                if frame["engine_self"] is not engine_self or armor_verts is not frame["verts"]:
                    return orig(*raw_args, **kwargs)

                push_entry_delta = (np.asarray(morphed_armor) - np.asarray(armor_verts)).copy()
                push, moved_count = orig(*raw_args, **kwargs)
                frame["push_calls"].append({
                    "push_entry_delta": push_entry_delta,
                    "push_vector": np.array(push, copy=True),
                    "push_moved_count": int(moved_count),
                })
                return push, moved_count

            return traced

        def wrap_stress(orig):
            def traced(*args, **kwargs):
                self._stress_depth += 1
                try:
                    return orig(*args, **kwargs)
                finally:
                    self._stress_depth -= 1

            return traced

        def wrap_limit_stretch(orig):
            def traced(*args, **kwargs):
                if self._stress_depth > 0:
                    return orig(*args, **kwargs)
                verts = kwargs.get("verts", args[0])
                topo = kwargs.get("topo", args[1])
                delta = kwargs.get("delta", args[2])

                entry = self._lookup_for_stretch(verts, topo, delta)
                if entry is None:
                    return orig(*args, **kwargs)
                slider_name = self._match_slider_for_stretch(entry, delta)
                if slider_name is None:
                    return orig(*args, **kwargs)

                pre_stretch = np.array(delta, copy=True)
                new_d, n_changed = orig(*args, **kwargs)
                post_stretch = np.array(new_d, copy=True)
                rec = entry["sliders"][slider_name]
                rec["stretch_pre_delta"] = pre_stretch
                rec["stretch_post_delta"] = post_stretch
                rec["stretch_changed_verts"] = int(n_changed)
                rec["stretch_net_change"] = (post_stretch - pre_stretch).copy()
                rec["terminal_delta"] = post_stretch
                return new_d, n_changed

            return traced

        stack.append(
            _patch_method_or_attr(
                self.engine_target,
                "conform_single_slider_delta",
                lambda orig: wrap_conform(orig, is_bound=False),
                lambda orig: wrap_conform(orig, is_bound=True),
            )
        )
        stack.append(
            _patch_method_or_attr(
                self.engine_target,
                "_compute_pushout_vector",
                lambda orig: wrap_pushout(orig, is_bound=False),
                lambda orig: wrap_pushout(orig, is_bound=True),
            )
        )
        if hasattr(self.engine_target, "calibrate_stacked_stress_pose"):
            stack.append(patch.object(
                self.engine_target,
                "calibrate_stacked_stress_pose",
                new=wrap_stress(getattr(self.engine_target, "calibrate_stacked_stress_pose")),
            ))
        if hasattr(self.converter, "run_stress_rounds"):
            stack.append(patch.object(
                self.converter,
                "run_stress_rounds",
                new=wrap_stress(getattr(self.converter, "run_stress_rounds")),
            ))
        stack.append(patch.object(
            self.converter,
            "limit_delta_stretch",
            new=wrap_limit_stretch(getattr(self.converter, "limit_delta_stretch")),
        ))

        try:
            for cm in stack:
                cm.__enter__()
            yield
        except BaseException:
            self.clear()
            raise
        finally:
            self._reset_transient()
            for cm in reversed(stack):
                cm.__exit__(None, None, None)

    def _matching_entries(self, sg, source_verts=None):
        m_digest = mesh_digest(sg.verts, sg.tris)
        vt_digest = verts_topo_digest(sg.verts, getattr(sg, "topo", None))
        if source_verts is not None:
            vid = id(source_verts)
            entry = self._live.get(vid)
            if entry is None:
                return m_digest, []
            if entry["mesh_digest"] != m_digest or entry["vt_digest"] != vt_digest:
                raise ValueError("Pre-stress trace geometry differs from observed shape")
            return m_digest, [(vid, entry)]
        return m_digest, [
            (vid, entry)
            for vid, entry in self._live.items()
            if entry["mesh_digest"] == m_digest and entry["vt_digest"] == vt_digest
        ]

    @staticmethod
    def _terminal_mismatch_reason(entry, pre_stress_fields, editable):
        traced = entry["sliders"]
        for s in sorted(editable):
            if s not in pre_stress_fields:
                return f"Editable slider missing from pre_stress_fields: {s}"
            if s not in traced:
                return f"Editable slider missing from pre-stress trace: {s}"
            if not np.array_equal(traced[s]["terminal_delta"], pre_stress_fields[s]):
                return f"Pre-stress trace mismatch on editable slider: {s}"
        for s, rec in traced.items():
            if s in editable:
                continue
            if s in pre_stress_fields:
                if not np.array_equal(rec["terminal_delta"], pre_stress_fields[s]):
                    return f"Pre-stress trace mismatch on non-editable slider: {s}"
            elif rec["path"] == "generated" and float(np.max(np.abs(rec["conform_delta"]))) <= SKIP_ZERO_THRESHOLD:
                continue
            else:
                return f"Traced slider missing from pre_stress_fields: {s}"
        return None

    def discard(self, sg, pre_stress_fields=None, editable=None, *, source_verts=None):
        """Drop buffered state for an unselected shape without keeping history."""
        _, matches = self._matching_entries(sg, source_verts)
        if len(matches) > 1 and pre_stress_fields is not None and editable is not None:
            matches = [(vid, entry) for vid, entry in matches
                       if self._terminal_mismatch_reason(entry, pre_stress_fields, editable) is None]
        if len(matches) != 1:
            return 0
        self._live.pop(matches[0][0])
        return 1

    def consume(self, sg, pre_stress_fields, editable, *, discard_unselected=False, source_verts=None):
        """Match the selected shape, verify exact pre-stress parity, and finalize records."""
        m_digest, matches = self._matching_entries(sg, source_verts)
        if not matches:
            raise ValueError("Missing pre-stress trace for selected shape")
        valid = []
        errors = []
        for vid, entry in matches:
            err = self._terminal_mismatch_reason(entry, pre_stress_fields, editable)
            if err is None:
                valid.append((vid, entry))
            else:
                errors.append(err)
        if not valid:
            raise ValueError(errors[0])
        if len(valid) > 1:
            raise ValueError("Ambiguous identical-geometry pre-stress traces for selected shape")

        chosen_vid, entry = valid[0]
        self._live.pop(chosen_vid, None)
        if discard_unselected:
            self._live.clear()

        sliders = {}
        counts = {
            "generated": 0,
            "authored_upgrade": 0,
            "unchanged": 0,
            "skipped_zero_output": 0,
            "no_push": 0,
            "stretch_called": 0,
            "stretch_changed": 0,
        }
        for s in entry["order"]:
            rec = dict(entry["sliders"][s])
            if s not in editable and s not in pre_stress_fields:
                rec["path"] = "skipped_zero_output"
                rec["editable"] = False
                rec["terminal_delta"] = None
                rec["stretch_pre_delta"] = None
                rec["stretch_post_delta"] = None
                rec["stretch_changed_verts"] = None
                rec["stretch_net_change"] = None
            else:
                rec["editable"] = s in editable
            sliders[s] = rec
            counts[rec["path"]] += 1
            if rec["push_vector"] is None and rec["path"] in ("generated", "authored_upgrade"):
                counts["no_push"] += 1
            if rec["stretch_pre_delta"] is not None:
                counts["stretch_called"] += 1
                if rec["stretch_changed_verts"]:
                    counts["stretch_changed"] += 1

        for s in sorted(pre_stress_fields):
            if s in sliders:
                continue
            val = np.array(pre_stress_fields[s], copy=True)
            sliders[s] = {
                "slider": s,
                "path": "unchanged",
                "editable": s in editable,
                "authored_input": val,
                "push_entry_delta": None,
                "push_vector": None,
                "push_moved_count": None,
                "conform_delta": None,
                "stretch_pre_delta": None,
                "stretch_post_delta": None,
                "stretch_changed_verts": None,
                "terminal_delta": val,
                "authored_upgrade_net_change": None,
                "post_push_conform_change": None,
                "stretch_net_change": None,
            }
            counts["unchanged"] += 1

        return {
            "mesh_digest": m_digest,
            "sliders": sliders,
            "counts": counts,
        }
