"""Prevent new sharp dihedrals on rest-smooth hinges during an area-guarded trial."""
import numpy as np
from scipy.sparse import csr_matrix, vstack

from ws5_retarget_area_guard import MIN_REST_AREA, frames


SMOOTH_REST_DOT = .35
SHARP_DOT = -.1736


class CreaseGuard:
    def __init__(self, metrics, rest, starts, tris, incident):
        incident = np.asarray(incident, dtype=bool)
        left, right = metrics._shared_tri_edge_pairs(tris)
        rest_area = metrics.tri_areas(rest, tris)
        normals = metrics.compute_face_normals(rest, tris)
        smooth = np.sum(normals[left] * normals[right], axis=1) > SMOOTH_REST_DOT
        keep = ((incident[left] | incident[right]) & smooth
                & (rest_area[left] > MIN_REST_AREA) & (rest_area[right] > MIN_REST_AREA))
        self.pairs = np.c_[left[keep], right[keep]]
        self.corners = tris[self.pairs]
        self.starts = starts
        self.clean = [self.cosines(pose) >= SHARP_DOT for pose in starts]

    def pose_data(self, pose):
        first, second, cross = frames(pose, self.corners.reshape(-1, 3))
        length = np.linalg.norm(cross, axis=-1)
        if not np.isfinite(length).all() or np.any(length <= 2e-12):
            raise ValueError("Collapsed or nonfinite fold-guard face")
        unit = (cross / length[:, None]).reshape(-1, 2, 3)
        dot = np.sum(unit[:, 0] * unit[:, 1], axis=1)
        return first, second, length, unit, dot

    def cosines(self, pose):
        return self.pose_data(pose)[-1]

    def linear_rows(self, basis):
        blocks, bounds, ids = [], [], []
        for i, (pose, clean) in enumerate(zip(self.starts, self.clean, strict=True)):
            first, second, length, unit, dot = self.pose_data(pose)
            grad = ((unit[:, ::-1] - dot[:, None, None] * unit).reshape(-1, 3)
                    / length[:, None])
            db, dc = np.cross(second, grad), np.cross(grad, first)
            signed = np.stack((db + dc, -db, -dc), axis=1).reshape(-1, 18)[clean]
            columns = (3 * self.corners[clean, :, :, None] + np.arange(3)).ravel()
            row_ids = np.repeat(np.arange(clean.sum()), 18)
            local = csr_matrix((signed.ravel(), (row_ids, columns)), shape=(clean.sum(), pose.size))
            projected = local @ basis[i * pose.size:(i + 1) * pose.size]
            projected.eliminate_zeros()
            blocks.append(projected)
            bounds.append(dot[clean] - SHARP_DOT)
            ids.append(np.flatnonzero(clean))
        return vstack(blocks, format="csr"), np.concatenate(bounds), np.concatenate(ids)

    def check(self, poses, keys):
        failures = []
        for key, pose, clean in zip(keys, poses, self.clean, strict=True):
            try:
                dot = self.cosines(pose)
            except ValueError:
                return {"invalid_pose": key, "violations": []}
            for h in np.flatnonzero(clean & (dot < SHARP_DOT - 1e-12)):
                failures.append(dict(pose=key, faces=self.pairs[h].tolist(),
                                     angle=float(np.degrees(np.arccos(np.clip(dot[h], -1., 1.))))))
        return {"invalid_pose": None, "violations": failures}
