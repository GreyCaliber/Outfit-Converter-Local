"""Sparse local area constraints for multi-pose coefficient proposals."""
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix, vstack


MIN_REST_AREA = 1e-4
REGULAR_REST_AREA = .02
MIN_BASELINE_AREA = 1e-12
MIN_RETENTION = .8
ROUNDING_TOLERANCE = 32. * np.finfo(float).eps


def frames(vertices, tris):
    corners = vertices[tris]
    first = corners[:, 1] - corners[:, 0]
    second = corners[:, 2] - corners[:, 0]
    normals = np.cross(first, second)
    return first, second, normals


def box_prune(matrix, limits, bound):
    """Drop rows implied by the coefficient box, retaining source row indices."""
    peak = np.asarray(np.abs(matrix).sum(axis=1)).ravel() * bound
    keep = np.flatnonzero(peak > limits - ROUNDING_TOLERANCE)
    return matrix[keep], limits[keep], keep


@dataclass(frozen=True)
class AreaCheck:
    min_retention: float | None
    violation: float
    failed_rows: tuple[tuple[int, int], ...]
    nonpositive_orientation_rows: tuple[tuple[int, int], ...]
    regular_min_retention: float | None = None
    small_min_retention: float | None = None


class AreaGuard:
    def __init__(self, rest, starts, tris, incident):
        """Guard every incident face above the rest-area floor at every start pose."""
        self.starts = np.asarray(starts, dtype=float)
        rest, tris = np.asarray(rest, dtype=float), np.asarray(tris, dtype=int)
        if not np.isfinite(rest).all() or not np.isfinite(self.starts).all():
            raise ValueError("Nonfinite rest or baseline vertices in area guard")
        _, _, rest_normals = frames(rest, tris)
        areas = .5 * np.linalg.norm(rest_normals, axis=-1)
        if not np.isfinite(areas).all():
            raise ValueError("Nonfinite rest areas in area guard")
        self.face_ids = np.flatnonzero(incident & (areas > MIN_REST_AREA))
        self.tris = tris[self.face_ids]
        self.regular = areas[self.face_ids] > REGULAR_REST_AREA
        self.pose_frames = [frames(pose, self.tris) for pose in self.starts]
        self.base_normals = np.stack([frame[2] for frame in self.pose_frames])
        self.base_double_area = np.linalg.norm(self.base_normals, axis=-1)
        invalid = np.argwhere((self.base_double_area <= 2. * MIN_BASELINE_AREA)
                              | ~np.isfinite(self.base_double_area))
        if len(invalid):
            pose, face = invalid[0]
            raise ValueError(f"Collapsed or nonfinite baseline area at pose {pose}, face {self.face_ids[face]}")
        self.base_unit_normals = self.base_normals / self.base_double_area[..., None]

    def linear_rows(self, basis):
        """Return -d(area / baseline area) @ step <= 1 - MIN_RETENTION."""
        count = len(self.tris)
        if not count:
            return csr_matrix((0, basis.shape[1])), np.empty(0)
        ids = (3 * self.tris[..., None] + np.arange(3)).ravel()
        sparse_row = np.repeat(np.arange(count), 9)
        blocks = []
        for i, (first, second, _) in enumerate(self.pose_frames):
            normal = self.base_unit_normals[i]
            db = np.cross(second, normal)
            dc = np.cross(normal, first)
            derivative = np.stack((-db - dc, db, dc), axis=1) / self.base_double_area[i, :, None, None]
            local = csr_matrix((-derivative.ravel(), (sparse_row, ids)), shape=(count, self.starts[i].size))
            segment = basis[i * self.starts[i].size:(i + 1) * self.starts[i].size]
            projected = (local @ segment).tocsr()
            projected.eliminate_zeros()
            blocks.append(projected)
        matrix = vstack(blocks, format="csr")
        return matrix, np.full(matrix.shape[0], 1. - MIN_RETENTION)

    def check(self, posed):
        """Check true area retention and local orientation against baseline normals."""
        posed = np.asarray(posed, dtype=float)
        if posed.shape != self.starts.shape or not np.isfinite(posed).all():
            return AreaCheck(None, np.inf, (), ())
        if not len(self.tris):
            return AreaCheck(None, 0., (), ())
        normals = np.stack([frames(pose, self.tris)[2] for pose in posed])
        with np.errstate(over="ignore", invalid="ignore"):
            retention = np.linalg.norm(normals, axis=-1) / self.base_double_area
            orientation = np.sum(normals * self.base_unit_normals, axis=-1)
        if not np.isfinite(retention).all() or not np.isfinite(orientation).all():
            return AreaCheck(None, np.inf, (), ())
        lost = retention < MIN_RETENTION - ROUNDING_TOLERANCE
        flipped = orientation <= 0.

        def rows(mask):
            return tuple((int(pose), int(self.face_ids[face])) for pose, face in np.argwhere(mask))

        worst_loss = float(np.max(MIN_RETENTION - retention)) if lost.any() else 0.
        tiers = [float(retention[:, tier].min()) if tier.any() else None for tier in (self.regular, ~self.regular)]
        return AreaCheck(float(retention.min()), max(worst_loss, float(flipped.any())), rows(lost), rows(flipped), *tiers)
