"""Validate reusable deformation energies on a synthetic hinge and one cached pose."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
from ws5_retarget_energy import GarmentEnergy, contact, unit
import ws5_slider_fit as fit


def gradient_check(term, verts):
    value, gradient = term(verts)
    rng = np.random.default_rng(45)
    errors = []
    for direction in (gradient, rng.normal(size=verts.shape), rng.normal(size=verts.shape)):
        direction = direction / max(1e-12, np.linalg.norm(direction))
        eps = 1e-5
        numeric = (term(verts + eps * direction)[0] - term(verts - eps * direction)[0]) / (2 * eps)
        analytic = float(np.sum(gradient * direction))
        errors.append(abs(numeric - analytic) / max(1., abs(numeric), abs(analytic)))
    error = max(errors)
    if error > 1e-5 or not np.isfinite(value):
        raise AssertionError(f"Energy or derivative check failed: {value}, {error}")
    return dict(value=value, relative_gradient_error=error)


def synthetic():
    rest = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., -1., 0.]])
    tris = np.array([[0, 1, 2], [1, 0, 3]])
    model = GarmentEnergy(rest, tris)
    angle = .6
    c, s = np.cos(angle), np.sin(angle)
    hinge_rotation = np.array([[1., 0., 0.], [0., c, -s], [0., s, c]])
    rigid = rest @ hinge_rotation.T + [3., -8., 2.]
    bent = rest.copy()
    bent[3] = rest[3] @ hinge_rotation.T
    sheared = rest.copy()
    sheared[:, 0] += .45 * rest[:, 1]
    rows = {name: dict(shape=gradient_check(model.shape, posed), bending=gradient_check(model.bending, posed))
            for name, posed in (("rigid", rigid), ("shear", sheared), ("hinge", bent))}
    assert rows["rigid"]["shape"]["value"] < 1e-12 and rows["rigid"]["bending"]["value"] < 1e-12
    assert rows["shear"]["shape"]["value"] > .01 and rows["shear"]["bending"]["value"] < 1e-12
    assert rows["hinge"]["shape"]["value"] < 1e-12 and rows["hinge"]["bending"]["value"] > .01
    samples = csr_matrix([[.2, .3, .5, 0.]])
    normal = np.array([[0., 0., 1.]])
    term = lambda x: contact(x, samples, samples @ rest, normal, np.array([-.2]), np.zeros(1))
    _, gradient = term(rest)
    assert (gradient[:3, 2] < 0).all() and np.allclose(gradient[3], 0)
    rows["contact"] = gradient_check(term, rest)
    return rows


def cached_pose(probe, folder, witness, pose_key):
    identity, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    capture, cloth, body = state["capture"], state["cloth"], state["body"]
    metrics, morph = probe.Metrics, probe.MorphEngine
    stack = morph.stack_weighted_deltas
    sg, _, samples, _, oracle, (u, v), _, _, locked, freeze, _, _ = feasibility.pose_context(state, probe)
    rest = sg.verts.astype(float)
    w = next(g["weights"] for g in capture["guards"] if g["pose_key"] == pose_key)
    _, blocks = morph.read_osd(str(witness))
    decoded = fit.decode_fields(cloth["fields"], list(blocks), state["block_map"], cloth["xf"], morph, witness)
    tris = sg.tris[metrics.tri_areas(rest, sg.tris) > 1e-10]
    model = GarmentEnergy(rest, tris)
    surface = metrics.prepare_body_surface(
        body.base_verts + stack(body.body_eval_deltas, w, body.base_verts), body.base_tri_arr)
    # Match the current rest exclusions and keep only material samples with motion support.
    allowed = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    samples = samples[allowed & ((samples @ (~locked).astype(float)) > 0.)]
    report = dict(capture=identity["run"], pose=pose_key, triangles=len(tris),
                  skipped_degenerate_faces=len(sg.tris) - len(tris),
                  skipped_hinges=model.skipped_hinges, poses={})
    for label, fields in (("h9b", cloth["fields"]), ("stretch_witness", decoded)):
        posed = (rest + stack(fields, w, sg.verts)).astype(sg.verts.dtype).astype(float)
        origin = samples @ posed
        query = metrics.query_signed_distance(origin, surface)
        ids = surface.tris[query["nearest_tri"]]
        corners = surface.verts[ids]
        _, a, b, c = metrics.closest_points_on_triangles(
            origin, corners[:, None, 0], corners[:, None, 1], corners[:, None, 2])
        bary = np.column_stack((a.ravel(), b.ravel(), c.ravel()))
        normals = np.einsum("pi,pij->pj", bary, surface.vert_normals[ids])
        invalid = np.linalg.norm(normals, axis=1) <= 1e-8
        normals[invalid] = surface.face_normals[query["nearest_tri"][invalid]]
        normals, _ = unit(normals)
        signed = query["signed_dist"]
        target = np.zeros_like(signed)
        term = lambda x: contact(x, samples, origin, normals, signed, target)
        _, grad = term(posed)
        # Use a protected descent direction and refresh closest witnesses on the real body mesh.
        grad[locked] = 0.
        grad[freeze, 0] = 0.
        direction = -grad / max(np.linalg.norm(grad, axis=1).max(initial=0.), 1e-12)
        predicted = np.sum((samples @ direction) * normals, axis=1)
        step = 1e-3
        after = metrics.query_signed_distance(samples @ (posed + step * direction), surface)
        measured = after["signed_dist"] - signed
        outward = (signed < -1e-5) & (predicted > 1e-4)
        stable = outward & (after["nearest_tri"] == query["nearest_tri"])
        improved = int(np.count_nonzero(stable & (measured > 0.)))
        aggregate_before = float(.5 * np.square(np.maximum(-signed, 0.)).sum())
        aggregate_after = float(.5 * np.square(np.maximum(-after["signed_dist"], 0.)).sum())
        if not stable.any() or improved / stable.sum() < .95 or aggregate_after >= aggregate_before:
            raise AssertionError(f"Cached outward contact direction failed on {label}")
        report["poses"][label] = dict(
            shape=gradient_check(model.shape, posed), bending=gradient_check(model.bending, posed),
            contact=gradient_check(term, posed), worst_edge=metrics.count_bad_edges(rest, posed, u, v)[1],
            samples=len(origin), active_samples=int((signed < 0.).sum()), exact_before=aggregate_before,
            exact_after=aggregate_after, outward_stable=int(stable.sum()), improved=improved,
            switched=int((outward & ~stable).sum()), step=step)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("witness", type=Path)
    parser.add_argument("--pose", default="BustierXL@1")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = dict(synthetic=synthetic(),
                  cached=cached_pose(ws5_cached.load_probe(), args.capture, args.witness, args.pose))
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    for name, row in result["cached"]["poses"].items():
        print(f"{name:16} stretch {row['worst_edge']:.4f}u  "
              f"contact {row['exact_before']:.5f} -> {row['exact_after']:.5f}  "
              f"outward {row['improved']}/{row['outward_stable']} stable samples")
