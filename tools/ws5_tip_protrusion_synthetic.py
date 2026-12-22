"""Measure signed local tip protrusion and adjacent compression on a synthetic patch."""
import argparse
import json
from pathlib import Path

import numpy as np


FRAME_TOLERANCE = 1e-10
MIN_AREA_RETENTION = .80
EDGE_SHORTENING = .75
ROTATION = np.array([[.36, -.80, .48], [.48, .60, .64], [-.80, 0., .60]])
TRANSLATION = np.array([3.2, -2.1, 4.7])


class DegenerateFrame(ValueError):
    """The rim and interior anchors cannot determine an oriented frame."""


def local_frame(left, right, interior):
    """Orient a rim-chord frame with a separate interior anchor."""
    anchors = np.asarray((left, right, interior), dtype=float)
    if anchors.shape != (3, 3) or not np.isfinite(anchors).all():
        raise DegenerateFrame("Expected three finite frame anchors")
    left, right, interior = anchors
    chord = right - left
    origin = left + .5 * chord
    support = interior - origin
    span = np.linalg.norm(chord)
    scale = max(span, np.linalg.norm(support))
    if not np.isfinite(scale) or span <= FRAME_TOLERANCE * scale:
        raise DegenerateFrame("Rim anchors are coincident or too close")
    tangent = chord / span
    toward_interior = support - (support @ tangent) * tangent
    depth = np.linalg.norm(toward_interior)
    if depth <= FRAME_TOLERANCE * scale:
        raise DegenerateFrame("Interior anchor lies on or too near the rim chord")
    outward = -toward_interior / depth
    normal = np.cross(tangent, outward)
    return origin, tangent, outward, normal


def measure(vertices, *, rim, interior, tip, upper, adjacent_faces):
    vertices = np.asarray(vertices, dtype=float)
    if vertices.ndim != 2 or vertices.shape[1] != 3 or not np.isfinite(vertices).all():
        raise ValueError("Expected finite XYZ vertices")
    landmarks = (*rim, interior, tip, upper)
    if len(landmarks) != 5 or len(set(landmarks)) != 5:
        raise DegenerateFrame("Rim and interior anchors must be independent of the measured edge")
    if not all(isinstance(index, (int, np.integer)) and 0 <= index < len(vertices) for index in landmarks):
        raise ValueError("Landmark index outside the patch")
    faces = np.asarray(adjacent_faces)
    if (faces.ndim != 2 or faces.shape[1] != 3 or not len(faces) or not np.issubdtype(faces.dtype, np.integer)
            or np.any(faces < 0) or np.any(faces >= len(vertices))):
        raise ValueError("Expected adjacent triangles indexed into the patch")
    left, right = vertices[list(rim)]
    origin, tangent, outward, normal = local_frame(left, right, vertices[interior])
    offset = vertices[tip] - origin
    span = float(np.linalg.norm(right - left))
    protrusion = float(offset @ outward)
    a, b, c = faces.T
    areas = .5 * np.linalg.norm(np.cross(vertices[b] - vertices[a], vertices[c] - vertices[a]), axis=-1)
    return dict(edge_length=float(np.linalg.norm(vertices[tip] - vertices[upper])),
                signed_protrusion=protrusion, protrusion_over_rim_span=protrusion / span,
                rim_span=span, lateral_offset=float(offset @ tangent), normal_offset=float(offset @ normal),
                adjacent_areas=areas.tolist())


def compare(before, after, **landmarks):
    baseline = measure(before, **landmarks)
    candidate = measure(after, **landmarks)
    if any(area <= 0. for area in baseline["adjacent_areas"]):
        raise ValueError("Cannot measure retention for a zero-area baseline face")
    faces = []
    for ids, old, new in zip(landmarks["adjacent_faces"], baseline["adjacent_areas"],
                             candidate["adjacent_areas"], strict=True):
        retention = new / old
        faces.append(dict(vertices=[int(index) for index in ids], before=old, after=new, delta=new - old,
                          retention=retention, compressed=retention < MIN_AREA_RETENTION))
    return dict(measured=candidate,
                edge_length_delta=candidate["edge_length"] - baseline["edge_length"],
                protrusion_delta=candidate["signed_protrusion"] - baseline["signed_protrusion"],
                min_area_retention=min(face["retention"] for face in faces),
                compression_flag=any(face["compressed"] for face in faces), adjacent_faces=faces)


def fixture():
    vertices = np.array([[-1., 0., 0.], [1., 0., 0.], [.25, 2., 0.], [0., 1.5, 0.], [0., -1.5, 0.]])
    landmarks = dict(rim=(0, 1), interior=2, upper=3, tip=4,
                     adjacent_faces=((0, 3, 4), (1, 4, 3), (0, 2, 3)))
    return vertices, landmarks


def run():
    anchor, landmarks = fixture()
    lowered, lifted, tilted = anchor.copy(), anchor.copy(), anchor.copy()
    lowered[landmarks["upper"], 1] -= EDGE_SHORTENING
    lifted[landmarks["tip"], 1] += EDGE_SHORTENING
    # The fixture rim chord is the X axis. Move the interior anchor alone.
    interior = landmarks["interior"]
    tilted[interior, 1:] = anchor[interior, 1] * np.array([.5, np.sqrt(.75)])
    rigid = anchor @ ROTATION + TRANSLATION
    failures = {}
    for case, left, right, interior in (
        ("coincident_rim", anchor[0], anchor[0], anchor[2]),
        ("collinear_interior", anchor[0], anchor[1], np.array([.25, 0., 0.])),
    ):
        try:
            local_frame(left, right, interior)
        except DegenerateFrame as exc:
            failures[case] = dict(status="rejected", reason=str(exc))
        else:
            raise RuntimeError(f"Degenerate frame accepted: {case}")
    return dict(landmarks=landmarks, frame_relative_tolerance=FRAME_TOLERANCE,
                compression_retention_threshold=MIN_AREA_RETENTION,
                baseline=measure(anchor, **landmarks), lower_upper=compare(anchor, lowered, **landmarks),
                anchor_tilt=dict(**compare(anchor, tilted, **landmarks), interior_rotation_degrees=60,
                                 tip_motion=float(np.linalg.norm(tilted[landmarks["tip"]] - anchor[landmarks["tip"]]))),
                lift_tip=compare(anchor, lifted, **landmarks), rigid_motion=compare(anchor, rigid, **landmarks),
                degenerate_frames=failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh synthetic run directory")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = run()
    path = args.output / "screening.json"
    path.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Equal edge shortening {EDGE_SHORTENING:g}u. "
          f"Local protrusion delta {report['lower_upper']['protrusion_delta']:g}u lowering the upper endpoint, "
          f"{report['lift_tip']['protrusion_delta']:g}u lifting the tip. See {path}")


if __name__ == "__main__":
    main()
