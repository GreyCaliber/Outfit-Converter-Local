"""Screen the existing nonlinear Gorget solver with an edge-ranked patch."""
import numpy as np

import ws5_gorget_restoration as restoration
from ws5_gorget_nonlinear import solve


TIP_EDGE = (532, 1317)
TIP_POSES = ("BustierXL@1", "WinterOnBustierExact@1", "PlusOnBaphomet@1")


def edge_lengths(poses, edges):
    u, v = edges
    poses = np.asarray(poses, dtype=float)
    return np.linalg.norm(poses[..., v, :] - poses[..., u, :], axis=-1)


class EdgePatchExperiment:
    def __init__(self, tip=TIP_EDGE, tip_poses=TIP_POSES):
        self.tip = tip
        self.tip_poses = tip_poses

    def select(self, report, scorer, h9b_poses, trim_poses, groups):
        u, v = scorer.edges
        rest = edge_lengths(scorer.rest, scorer.edges)
        h9b = edge_lengths(h9b_poses, scorer.edges)
        trim = edge_lengths(trim_poses, scorer.edges)
        scores = (trim - h9b) / np.maximum(rest, .25)
        maxima = scores.max(axis=0)
        order = np.argsort(-maxima, kind="stable")
        ranked = order[:24]
        ranked = ranked[maxima[ranked] > 0.]
        keys = [spec["pose_key"] for spec in scorer.panel]
        worst = np.argmax(scores, axis=0)
        report["ranked_edges"] = [
            dict(rank=rank, edge_id=int(i), edge=[int(u[i]), int(v[i])],
                 max_relative_excess=float(maxima[i]), peak_pose=keys[worst[i]])
            for rank, i in enumerate(ranked, 1)]
        patch = np.zeros(len(scorer.rest), dtype=bool)
        patch[np.r_[u[ranked], v[ranked]]] = True
        restoration.expand_patch(patch, scorer.edges, groups)

        # The observed tip is an independent diagnostic. It does not seed the patch.
        if self.tip is None:
            return patch
        a, b = self.tip
        found = np.flatnonzero(((u == a) & (v == b)) | ((u == b) & (v == a)))
        tip = dict(edge=list(self.tip), in_mesh=bool(len(found)), poses={})
        report["tip_edge"] = tip
        if len(found):
            i = found[0]
            tip.update(edge_id=int(i), rest_length=float(rest[i]), panel_rank=int(np.flatnonzero(order == i)[0]) + 1,
                       max_relative_excess=float(maxima[i]), selected=bool(np.any(ranked == i)))
            for pose_index, key in enumerate(keys):
                if key in self.tip_poses:
                    pose_order = np.argsort(-scores[pose_index], kind="stable")
                    tip["poses"][key] = dict(rank=int(np.flatnonzero(pose_order == i)[0]) + 1,
                                             relative_excess=float(scores[pose_index, i]),
                                             h9b_length=float(h9b[pose_index, i]),
                                             trim_length=float(trim[pose_index, i]))
        return patch

    def record_support(self, report, scorer, starts, basis, patch):
        tip = report.get("tip_edge")
        if tip is None or not tip["in_mesh"]:
            return
        a, b = self.tip
        tip["endpoints_in_patch"] = [bool(value) for value in patch[[a, b]]]
        for index, spec in enumerate(scorer.panel):
            row = tip["poses"].get(spec["pose_key"])
            if row is None:
                continue
            first = (index * len(scorer.rest) + a) * 3
            second = (index * len(scorer.rest) + b) * 3
            left = basis[first:first + 3].toarray()
            right = basis[second:second + 3].toarray()
            differential = right - left
            trim_edge = starts[index][b].astype(float) - starts[index][a]
            unit = trim_edge / row["trim_length"] if row["trim_length"] > 0. else np.zeros(3)
            row.update(endpoint_coefficients_xyz=[np.count_nonzero(block, axis=1).tolist()
                                                  for block in (left, right)],
                       relative_coefficients_xyz=np.count_nonzero(differential, axis=1).tolist(),
                       along_edge_coefficients=int(np.count_nonzero(np.abs(unit @ differential) > 1e-12)))

    def record_decoded(self, report, scorer, starts, poses):
        motion = np.asarray(poses, dtype=float) - np.asarray(starts, dtype=float)
        norms = np.linalg.norm(motion, axis=2)
        pose_index, vertex = np.unravel_index(norms.argmax(), norms.shape)
        report["peak_posed_motion_from_trim"] = dict(
            peak=float(norms[pose_index, vertex]), vertex=int(vertex),
            pose=scorer.panel[pose_index]["pose_key"])
        a, b = self.tip
        rows = report["tip_edge"]["poses"]
        for index, spec in enumerate(scorer.panel):
            row = rows.get(spec["pose_key"])
            if row is None:
                continue
            trim_edge = starts[index][b].astype(float) - starts[index][a]
            relative = motion[index, b] - motion[index, a]
            change = float(relative @ trim_edge / row["trim_length"]) if row["trim_length"] > 0. else None
            length = float(np.linalg.norm(poses[index][b].astype(float) - poses[index][a]))
            row.update(candidate_length=length, length_delta_from_trim=length - row["trim_length"],
                       endpoint_motion_from_trim=motion[index, [a, b]].tolist(), projected_length_delta=change)


if __name__ == "__main__":
    raise SystemExit(restoration.main(solver=solve, patch_experiment=EdgePatchExperiment(),
                                      label="Gorget edge-ranked screen", description=__doc__))
