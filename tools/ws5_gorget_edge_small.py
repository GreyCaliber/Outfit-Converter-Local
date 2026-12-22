"""Screen the edge-ranked Gorget patch with additional small local energy faces."""
import numpy as np

import ws5_gorget_restoration as restoration
from ws5_gorget_edge import EdgePatchExperiment, TIP_EDGE
from ws5_gorget_nonlinear import solve


MIN_AREA = 1e-4
TIP_EDGES = (TIP_EDGE, (532, 1804))


def include_small_faces(report, scorer, starts, incident, original):
    areas = scorer.probe.Metrics.tri_areas
    tris = scorer.tris
    candidates = np.flatnonzero(incident & ~original)
    candidate_tris = tris[candidates]
    minimum = areas(scorer.rest, candidate_tris)
    for pose in starts:
        minimum = np.minimum(minimum, areas(pose, candidate_tris))
    added = candidates[minimum > MIN_AREA]
    local = original.copy()
    local[added] = True
    report["local_energy_faces"] = dict(min_area_exclusive=MIN_AREA,
                                        original_count=int(original.sum()),
                                        added_count=len(added), added_face_ids=added.tolist(),
                                        total_count=int(local.sum()), tip_edges=[])
    for a, b in TIP_EDGES:
        touches_a = (tris == a).any(axis=1)
        touches_b = (tris == b).any(axis=1)
        touches_tip = touches_a | touches_b
        report["local_energy_faces"]["tip_edges"].append(dict(
            edge=[a, b], incident_face_ids=np.flatnonzero(touches_tip).tolist(),
            original_face_ids=np.flatnonzero(touches_tip & original).tolist(),
            added_face_ids=added[touches_tip[added]].tolist(),
            on_edge_face_ids=np.flatnonzero(touches_a & touches_b & local).tolist()))
    return local


if __name__ == "__main__":
    raise SystemExit(restoration.main(solver=solve, patch_experiment=EdgePatchExperiment(),
                                      local_face_selector=include_small_faces,
                                      label="Gorget small-face energy screen", description=__doc__))
