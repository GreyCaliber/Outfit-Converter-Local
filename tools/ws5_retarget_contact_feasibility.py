"""Compare local shared and independent Gorget clearance/stretch feasibility."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import linprog
from scipy.sparse import block_diag, coo_matrix, hstack, vstack

import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
import ws5_slider_fit as fit
from ws5_retarget_feasibility import movement_map
from ws5_retarget_shared import reverse_witnesses
from ws5_spike_relax import midpoints


FOCUS = ("BustierXL@1", "PlusOnBaphomet@1", "BustierXL@0.925")
RADIUS = .25
TOL = 1e-5
MAX_ITERATIONS = 3


def linear_fit(basis, cuts, gaps, contact_rows, offset):
    """Minimize worst frozen-witness slack within a box around the original pose."""
    cuts = cuts @ basis
    rows = vstack((cuts, basis, -basis), format="csr")
    slack = coo_matrix((-contact_rows.astype(float), (np.arange(len(gaps)), np.zeros(len(gaps)))),
                       shape=(rows.shape[0], 1))
    rhs = np.r_[-gaps, RADIUS - offset.ravel(), RADIUS + offset.ravel()]
    objective = np.r_[np.zeros(basis.shape[1]), 1.]
    result = linprog(objective, A_ub=hstack((rows, slack), format="csr"), b_ub=rhs,
                     bounds=[(None, None)] * basis.shape[1] + [(0., None)],
                     method="highs", options={"time_limit": 25.})
    return result


def projected_rows(indices, direction, width):
    rows = np.repeat(np.arange(len(indices)), direction.shape[1])
    return coo_matrix((direction.ravel(), (rows, indices.ravel())),
                      shape=(len(indices), width)).tocsr()


def material_rows(samples, normals, selected, pose_ids):
    support = samples[selected].tocoo()
    columns = pose_ids[support.col].ravel()
    rows = np.repeat(support.row, 3)
    values = (support.data[:, None] * normals[support.row]).ravel()
    return coo_matrix((values, (rows, columns)), shape=(len(selected), pose_ids.size)).tocsr()


class PoseWitnesses:
    def __init__(self, metrics, surface, rest_surface, rest, tris, samples, sample_z,
                 oracle, scoring, base, u, v, ceiling):
        self.m = metrics
        self.surface, self.rest_surface = surface, rest_surface
        self.rest, self.tris = rest, tris[oracle["tri_ok"]]
        self.samples, self.sample_z = samples, sample_z
        self.oracle, self.scoring = oracle, scoring
        self.u, self.v, self.ceiling = u, v, ceiling
        self.reverse_margin = 0.
        self.eps = float(scoring.get("eps", metrics.DEFAULT_VISIBILITY_EPS))
        q, inside = self.forward(base)
        self.target = np.where(q["confirmed"] & inside, q["signed_dist"], -self.eps)
        body_ids, _, _, _, _, depth, hits = self.reverse(base)
        self.reverse_limit = np.full(len(surface.verts), self.eps)
        self.reverse_limit[body_ids] = np.maximum(
            self.eps, np.where(hits, depth, 0.).max(axis=1))

    def forward(self, posed):
        query = self.m.query_signed_distance(self.samples @ posed, self.surface, eps=self.eps)
        inside = np.ones(len(self.sample_z), dtype=bool)
        if self.scoring.get("exclude_overhang", True):
            overhang = float(self.scoring.get("overhang_dz", self.m.DEFAULT_OVERHANG_DZ))
            inside = np.abs(self.rest_surface.tri_centers[query["nearest_tri"], 2] - self.sample_z) <= overhang
        return query, inside

    def reverse(self, posed):
        return reverse_witnesses(self.m, self.surface, posed, self.tris, self.rest,
                                 self.rest_surface.verts, self.oracle, self.scoring,
                                 near_margin=self.reverse_margin)

    def build(self, posed, ids, center, *, guard_margin=0.):
        m = self.m
        q, inside = self.forward(posed)
        forward_gap = self.target - q["signed_dist"]
        selected = np.flatnonzero(inside & (forward_gap > -max(.03, guard_margin)))
        points = self.samples[selected] @ posed
        near = q["nearest_tri"][selected]
        face = self.surface.tris[near]
        a, b, c = self.surface.verts[face].transpose(1, 0, 2)
        _, bu, bv, bw = m.closest_points_on_triangles(points, a[:, None], b[:, None], c[:, None])
        normal = np.einsum("pi,pij->pj", np.column_stack((bu.ravel(), bv.ravel(), bw.ravel())),
                           self.surface.vert_normals[face])
        short = np.linalg.norm(normal, axis=1) < TOL
        normal[short] = self.surface.face_normals[near[short]]
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), TOL)
        forward = material_rows(self.samples, -normal, selected, ids)

        body, _, corners, bary, normals, depth, hits = self.reverse(posed)
        reverse_gap = depth - self.reverse_limit[body, None]
        rb, rt = np.nonzero(hits & (reverse_gap > -max(TOL, guard_margin)))
        corner_ids = ids[corners[rb, rt]].reshape(-1, 9)
        reverse = projected_rows(corner_ids, (-bary[rb, rt, :, None] *
                           normals[rb, rt, None]).reshape(-1, 9), posed.size)

        u, v = self.u, self.v
        vec = posed[u] - posed[v]
        length = np.linalg.norm(vec, axis=1)
        edge_gap = length - self.ceiling
        start_length = np.linalg.norm(center[u] - center[v], axis=1)
        edges = np.flatnonzero(start_length >= self.ceiling - 2. * np.sqrt(3.) * RADIUS)
        unit = vec[edges] / np.maximum(length[edges, None], TOL)
        edge = projected_rows(np.c_[ids[u[edges]], ids[v[edges]]], np.c_[unit, -unit], posed.size)
        f_violation = np.flatnonzero(inside & q["confirmed"] & (forward_gap > TOL))
        r_violation = (reverse_gap[rb, rt] > TOL)
        long_edges = np.flatnonzero(edge_gap > TOL)
        record = dict(
            forward_count=len(f_violation), reverse_count=len(np.unique(body[rb[r_violation]])),
            over_limit_edges=long_edges.tolist(), max_forward=float(forward_gap[f_violation].max(initial=0.)),
            max_reverse=float(reverse_gap[rb[r_violation], rt[r_violation]].max(initial=0.)),
            max_edge=float(edge_gap.max(initial=0.)),
            deepest_material_sample=int(f_violation[np.argmax(forward_gap[f_violation])]) if len(f_violation) else None,
            deepest_body_vertex=int(body[rb[np.argmax(reverse_gap[rb, rt])]]) if r_violation.any() else None,
        )
        return ((forward, reverse, edge), (forward_gap[selected], reverse_gap[rb, rt], edge_gap[edges]),
                (selected, body[rb], corners[rb, rt]), record)


def analyze(start, contexts, basis):
    # Each pose's sparse rows use local vertex indices before the blocks are placed in the panel.
    ids = np.arange(start[0].size).reshape(start[0].shape)
    current = start.copy()
    trace = []
    movable = (np.diff(basis.indptr) > 0).reshape(start.shape)
    for iteration in range(MAX_ITERATIONS + 1):
        blocks, gaps, records, contact_rows = [], [], [], []
        for posed, center, context, support in zip(current, start, contexts, movable):
            rows, rhs, witnesses, record = context.build(posed, ids, center)
            blocks.append(vstack(rows, format="csr"))
            gaps.extend(rhs)
            contact_rows.extend(np.r_[np.ones(len(rhs[0]) + len(rhs[1]), dtype=bool),
                                      np.zeros(len(rhs[2]), dtype=bool)])
            if iteration == 0:
                # Even completely uncoupled Cartesian movement cannot beat this
                # bound for the frozen row inside the selected coordinate box.
                bounds = {}
                for kind, matrix, gap, witness in zip(("material", "body"), rows, rhs, witnesses):
                    if len(gap):
                        lower = gap - RADIUS * (abs(matrix) @ support.ravel().astype(float))
                        best = np.argmax(lower)
                        bounds[kind] = dict(id=int(witness[best]), bound=float(max(0., lower[best])),
                                            deficit=float(gap[best]), max_relief=float(gap[best] - lower[best]))
                        if kind == "body":
                            vertices = witnesses[2][best]
                            bounds[kind]["garment_triangle_vertices"] = vertices.tolist()
                            bounds[kind]["editable_xyz"] = support[vertices].tolist()
                record["individual_tangent_bounds"] = bounds
            records.append(record)
        trace.append(dict(poses=dict(zip(FOCUS, records))))
        if iteration == MAX_ITERATIONS:
            break
        if not any(r["forward_count"] or r["reverse_count"] or r["over_limit_edges"] for r in records):
            break
        result = linear_fit(basis, block_diag(blocks, format="csr"), np.concatenate(gaps),
                            np.asarray(contact_rows), current - start)
        trace[-1].update(lp_status=int(result.status), lp_message=result.message,
                         tangent_slack=float(result.fun) if result.success else None)
        if not result.success:
            break
        trial = current + (basis @ result.x[:-1]).reshape(current.shape)
        if np.max(np.abs(trial - start)) > RADIUS + 1e-6:
            raise ValueError("LP step exceeded the position box")
        current = trial
    return trace, current


def run(probe, folder, diagnostic, output):
    started = perf_counter()
    identity, raw = cache.read_bundle(folder / "replay_cache")
    state = cache.restore(raw, probe)
    cloth, body, scoring = state["cloth"], state["body"], state["scoring"]
    m, morph = probe.Metrics, probe.MorphEngine
    sg, _, samples, rest_surface, oracle, (u, v), _, _, locked, freeze, groups, _ = (
        feasibility.pose_context(state, probe))
    rest, tris, disk = sg.verts.astype(float), sg.tris, cloth["fields"]
    guards = state["capture"]["guards"]
    schedule = {g["pose_key"]: g for g in [*guards, *midpoints(guards, (.25, .75))]}
    selected = [schedule[key] for key in FOCUS]
    names = list(morph.read_osd(str(diagnostic))[1])
    if not set(names) <= set(fit.eligible_fields(state, guards)):
        raise ValueError("Unexpected diagnostic sliders")
    decoded = fit.decode_fields(disk, names, state["block_map"], cloth["xf"], morph, diagnostic)
    shared, _ = movement_map(selected, names, disk, locked, freeze, groups, True)
    can_move = np.diff(shared.indptr) > 0
    independent, _ = movement_map(selected, names, disk, locked, freeze, groups, False)
    independent = independent.multiply(can_move[:, None]).tocsc()
    independent.eliminate_zeros()
    independent = independent[:, np.diff(independent.indptr) > 0].tocsr()
    stack = morph.stack_weighted_deltas
    baseline = np.array([sg.verts + stack(disk, p["weights"], sg.verts) for p in selected])
    start = np.array([sg.verts + stack(decoded, p["weights"], sg.verts) for p in selected]).astype(float)
    open_sample = np.r_[oracle["vert_ok"], oracle["edge_ok"], oracle["tri_ok"]]
    open_sample &= (samples @ can_move.reshape(start.shape).any(axis=(0, 2)).astype(float)) > 0.
    z = oracle["rest_body_z"]
    sample_z = np.r_[z, (z[u] + z[v]) * .5, z[tris].mean(axis=1)][open_sample]
    rest_length = np.linalg.norm(rest[u] - rest[v], axis=1)
    ceiling = np.maximum(rest_length + 4., np.maximum(4., 3. * np.maximum(rest_length, .25)))
    contexts = []
    report = dict(capture=identity["run"], max_axis_travel_from_step_5=RADIUS,
                  max_iterations=MAX_ITERATIONS, samples=np.flatnonzero(open_sample).tolist(), arms={})
    for pose, base in zip(selected, baseline):
        surface = m.prepare_body_surface(body.base_verts + stack(
            body.body_eval_deltas, pose["weights"], body.base_verts), body.base_tri_arr)
        contexts.append(PoseWitnesses(m, surface, rest_surface, rest, tris, samples[open_sample], sample_z,
                                      oracle, scoring, base, u, v, ceiling))
    def judge(posed):
        return {key: probe.judge_snapshot(sg, verts.astype(sg.verts.dtype), ctx.surface,
                                          rest_surface, oracle, scoring, key)
                for key, verts, ctx in zip(FOCUS, posed, contexts)}
    report.update(h9b=judge(baseline), step_5=judge(start))
    print(f"{'arm':12} {'initial LP':>10} {'forward':>8} {'reverse':>8} {'>4u edges':>10}", flush=True)
    for name, basis in (("shared", shared), ("independent", independent)):
        trace, current = analyze(start, contexts, basis)
        report["arms"][name] = dict(variables=basis.shape[1], trace=trace, final_judge=judge(current))
        last = list(trace[-1]["poses"].values())
        slack = trace[0].get("tangent_slack")
        slack_label = f"{slack:.5f}" if slack is not None else "--"
        print(f"{name:12} {slack_label:>10} {sum(x['forward_count'] for x in last):8} "
              f"{sum(x['reverse_count'] for x in last):8} {sum(len(x['over_limit_edges']) for x in last):10}", flush=True)
    report["seconds"] = perf_counter() - started
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("diagnostic", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    run(ws5_cached.load_probe(), args.capture, args.diagnostic, args.output)
