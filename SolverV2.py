"""WS5 numerical prototype for joint clearance constraints.

This module solves a local linearization only. It does not read/write OSD,
choose sliders, alter preset weights, certify geometric clearance, or replace
the legacy converter. An eventual shape adapter must supply the required
poses, protections and true-geometry validation before committing any edits.
"""
from dataclasses import dataclass

import numpy as np


MAX_ACTIVE_SLIDERS = 15
MAX_SLIDER_DELTA = 2.0


@dataclass(frozen=True)
class LinearizedResult:
    corrections: np.ndarray | None  # (slider, vertex, xyz); None on rejection
    reason: str
    sweeps: int
    max_violation_before: float
    max_violation_after: float


def clearance_targets(rest_sd, target_clearance):
    """Apply the specified tucked-region rule to vertex or sample targets."""
    rest = np.asarray(rest_sd, dtype=np.float64)
    target = np.asarray(target_clearance, dtype=np.float64)
    if rest.shape != target.shape or not np.all(np.isfinite(rest)) or not np.all(np.isfinite(target)):
        raise ValueError("clearance inputs must be finite and have identical shapes")
    return np.where(rest < -0.05, rest, target)


def solve_linearized_clearance(
    pose_weights,
    sample_pose,
    sample_vertices,
    barycentric,
    normals,
    signed_distance,
    target_clearance,
    editable,
    delta_limits,
    *,
    stiffness=None,
    max_sweeps=32,
    tolerance=1e-5,
):
    """Find a bounded correction to existing slider delta fields.

    Each row enforces
        sum_s w[p,s] * sum_j bary[r,j] * dot(n[r], correction[s,v[r,j]])
        >= target_clearance[r] - signed_distance[r].

    Weights are the actual signed runtime weights for the selected existing
    sliders. Vertex samples use one positive barycentric coefficient; face
    samples can use three. Distances and normals refer to the same current
    posed geometry. All rows, including initially satisfied ones, participate
    in the solve. Editable is an explicit (slider, local vertex) mask;
    callers must exclude locked geometry and Tier 3 sliders. Delta limits are
    caller-supplied local bounds, in units, and cannot exceed 2.0 per slider
    vertex. Stiffness is a positive soft weight per local vertex.

    Cyclic half-space projections with vector-norm bounds provide a
    deterministic feasibility prototype, not a proof of global optimality.
    The input fields are never mutated. Failure returns no candidate.
    True geometric checks and per-shape acceptance belong to the adapter.
    """
    w = np.asarray(pose_weights, dtype=np.float64)
    p = np.asarray(sample_pose)
    v = np.asarray(sample_vertices)
    b = np.asarray(barycentric, dtype=np.float64)
    n = np.asarray(normals, dtype=np.float64)
    sd = np.asarray(signed_distance, dtype=np.float64)
    target = np.asarray(target_clearance, dtype=np.float64)
    free = np.asarray(editable, dtype=bool)
    cap = np.asarray(delta_limits, dtype=np.float64)
    if w.ndim != 2 or not 1 <= w.shape[1] <= MAX_ACTIVE_SLIDERS or w.shape[0] == 0:
        raise ValueError("expected 1 to 15 active existing sliders and at least one pose")
    if free.ndim != 2 or free.shape[0] != w.shape[1] or free.shape[1] == 0 or cap.shape != free.shape:
        raise ValueError("editable and delta_limits must match (slider, vertex)")
    if sd.ndim != 1 or target.shape != sd.shape:
        raise ValueError("expected one signed distance and target per sample")
    rows = len(sd)
    if p.shape != (rows,) or v.shape != (rows, 3) or b.shape != (rows, 3) or n.shape != (rows, 3):
        raise ValueError("invalid sample array shapes")
    if not np.issubdtype(p.dtype, np.integer) or not np.issubdtype(v.dtype, np.integer):
        raise ValueError("sample pose and vertex indices must be integers")
    if np.any(p < 0) or np.any(p >= w.shape[0]) or np.any(v < 0) or np.any(v >= free.shape[1]):
        raise ValueError("sample indices out of range")
    stiff = np.ones(free.shape[1]) if stiffness is None else np.asarray(stiffness, dtype=np.float64)
    if stiff.shape != (free.shape[1],) or np.any(stiff <= 0):
        raise ValueError("stiffness must be positive per local vertex")
    if not all(np.all(np.isfinite(a)) for a in (w, b, n, sd, target, cap, stiff)):
        raise ValueError("all numerical inputs must be finite")
    if np.any(cap < 0) or np.any(cap > MAX_SLIDER_DELTA):
        raise ValueError("delta limits must be between 0 and 2.0")
    if np.any(b < 0) or not np.allclose(b.sum(axis=1), 1.0, rtol=0, atol=1e-7):
        raise ValueError("barycentric coefficients must be nonnegative and sum to one")
    if not np.allclose(np.linalg.norm(n, axis=1), 1.0, rtol=0, atol=1e-5):
        raise ValueError("constraint normals must be unit length")
    for i, j in ((0, 1), (0, 2), (1, 2)):
        if np.any((b[:, i] > 0) & (b[:, j] > 0) & (v[:, i] == v[:, j])):
            raise ValueError("positive sample coefficients must reference distinct vertices")
    if isinstance(max_sweeps, bool) or not isinstance(max_sweeps, (int, np.integer)) or max_sweeps < 1 or not np.isfinite(tolerance) or tolerance <= 0:
        raise ValueError("invalid projection budget or tolerance")

    cap = np.where(free, cap, 0.0)
    required = target - sd
    if not np.all(np.isfinite(required)):
        raise ValueError("clearance residual overflow")
    x = np.zeros((*free.shape, 3), dtype=np.float64)
    before = max(0.0, float(required.max(initial=0.0)))

    def violation():
        # Chunk measurements to avoid a dense (all samples, all sliders,
        # all mesh vertices) matrix.
        worst = 0.0
        for start in range(0, rows, 2048):
            sl = slice(start, min(start + 2048, rows))
            moved = np.einsum("smjc,ms,mj,mc->m", x[:, v[sl], :], w[p[sl]], b[sl], n[sl], optimize=True)
            residual = required[sl] - moved
            if not np.all(np.isfinite(residual)):
                return float("inf")
            worst = max(worst, float(np.max(residual, initial=0.0)))
        return worst

    if before <= tolerance:
        return LinearizedResult(x, "already_feasible", 0, before, before)

    # A single row with insufficient attainable normal displacement is
    # impossible under the caps, even before considering other poses.
    for r in range(rows):
        ids = v[r, b[r] > 0]
        coeff = w[p[r], :, None] * b[r, b[r] > 0][None, :]
        capacity = np.sum(np.abs(coeff) * cap[:, ids])
        if required[r] > capacity + tolerance:
            return LinearizedResult(None, "row_exceeds_delta_bounds", 0, before, before)

    after = before
    for sweep in range(1, max_sweeps + 1):
        for r in range(rows):
            mask = b[r] > 0
            ids = v[r, mask]
            coeff = w[p[r], :, None] * b[r, mask][None, :]
            old = x[:, ids, :]
            gap = required[r] - np.sum(coeff * (old @ n[r]))
            if gap <= tolerance:
                continue
            limits = cap[:, ids]
            direction = np.where(limits > 0, coeff / stiff[ids][None, :], 0.0)
            denom = np.sum(coeff * direction)
            if denom <= 0:
                continue
            candidate = old + (gap / denom) * direction[:, :, None] * n[r]
            lengths = np.linalg.norm(candidate, axis=2)
            scale = np.minimum(1.0, np.divide(limits, lengths, out=np.ones_like(lengths), where=lengths > 0))
            x[:, ids, :] = candidate * scale[:, :, None]
        after = violation()
        if not np.all(np.isfinite(x)) or not np.isfinite(after):
            return LinearizedResult(None, "nonfinite_projection", sweep, before, float("inf"))
        if after <= tolerance:
            return LinearizedResult(x, "linearized_feasible", sweep, before, after)

    return LinearizedResult(None, "projection_budget_exhausted", max_sweeps, before, after)
