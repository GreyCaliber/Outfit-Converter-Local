"""Opt-in L7 Stage 5. No production imports or flags select this module."""
from types import SimpleNamespace
import numpy as np

from tools import ws5_qp_panel as qp
from tools.ws5_qp_b1 import require


def positions(v, fields, stack, panel):
    return np.stack([v + stack(fields, p["weights"], v) for p in panel])


def displacement(a, b):
    d = np.linalg.norm(a.astype(float) - b, axis=-1)
    return dict(mean=float(d.mean()), p95=float(np.percentile(d, 95)), max=float(d.max()))


def pre_fields(fields, editable, fixed, xf, morph, authored, *, empty=None):
    # No values from the control's editable output enter the solver.
    result = {k: v for k, v in fixed.items() if k not in editable}
    for k in sorted(editable):
        local = morph.apply_xf_deltas(fields[k], xf, invert=True)
        idx, d = morph.sparse_osd_from_dense(local)
        if len(idx):
            dense = morph.dense_delta_from_osd_block(len(local), idx, d)
            result[k] = morph.apply_xf_deltas(dense, xf)
        else:
            # Converter skips this write even when the existing block is all zeros.
            if empty is not None:
                empty.add(k)
            if k in authored:
                result[k] = authored[k]
    return result


def apply(engine, sg, fields, editable, stress, stack, *, judge, panel, fixed, authored, morph):
    """Run on raw pre-ASC fields. Decode a separate copy for every safety check."""
    import ws5_native_context as native
    require(len({p["pose_key"] for p in panel}) == len(panel) == 27, "Guard schedule")
    require(judge.cfg["eps"] == .001 and judge.cfg["exclude_overhang"], "Judge configuration")
    require(editable <= fields.keys(), "Missing editable field")
    blocked = qp.asc.tier3_sliders(stress)
    empty = set()
    pre = pre_fields(fields, editable, fixed, sg.applied_xf, morph, authored, empty=empty)
    writable = editable - empty
    retained = sorted(empty & authored.keys())
    if empty:
        print("Empty pre-ASC writes", sorted(empty), "retained authored", retained, flush=True)
    cap, target = qp.CONFIGS["L7"]
    events = []
    candidate, trial = qp.solve(
        engine, sg, fields, writable, stress, stack, judge=judge, panel=panel,
        pre=pre, authored=set(authored), constraints=qp.safe.l5_constraints,
        events=events, tie_guard=True, slider_cap=cap, target_cap=target)
    require(candidate.keys() == fields.keys(), "Field inventory changed")
    changed = {k for k in fields if not np.array_equal(candidate[k], fields[k])}
    require(changed <= writable - blocked, "Protected field edit")
    decoded, writes = native.materialize(candidate, fields, fields, pre, writable, blocked,
                                         sg.applied_xf, morph, retained_authored=authored)
    require(not writes["tier3_changes_suppressed"], "Tier 3 edit")
    initial, final = trial.pop("initial"), trial.pop("labels")
    actual = positions(sg.verts, decoded, stack, panel)
    require(np.array_equal(actual, trial.pop("posed")), "Serialized pose mismatch")
    new = int(np.count_nonzero((final == "confirmed") & (initial != "confirmed")))
    counts = trial["counts"]
    trial.update(solved=counts.get("accepted", 0), changed=len(changed), rounds_run=2,
                 empty_writes=sorted(empty), retained_authored=retained,
                 empty_guard_sliders=sorted(k for k in empty - blocked
                                            if any(p["weights"].get(k, 0) for p in panel)),
                 restore_crease=True, tie_guard=True, isolate=True,
                 solver_failed=counts.get("solver_failed", 0), new_confirmed_vs_pre=new,
                 serialized_pose_parity=True, sparse_start_parity=True,
                 protected_preserved=True, writes=writes, active_guards=len(panel),
                 transformed=sg.applied_xf is not None)
    return candidate, trial, SimpleNamespace(pre=pre, decoded=decoded, actual=actual,
                                             initial=initial, final=final, events=events)


def guarded(run, fallback, log):
    """The converter must receive control output if any pre-write check fails."""
    trial = {}
    try:
        candidate, trial = run()
        require(not trial["solver_failed"], "QP projection failure")
        require(not trial["new_confirmed_vs_pre"], "New confirmed clip")
        return candidate, trial
    except Exception as exc:
        log(dict(fallback=True, reason=repr(exc), trial=trial))
        return fallback()
