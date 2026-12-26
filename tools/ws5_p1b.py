"""Standalone cached P1b. Only the ASC acceptance predicate changes in memory."""
from collections import Counter, defaultdict
import inspect

import numpy as np


def rejection(before, sd, after, new_sd, tolerance):
    if np.any(np.isfinite(sd) & ~np.isfinite(new_sd)):
        return "lost_measurement"
    confirmed = after == "confirmed"
    for label in ("clear", "suspect", "overhang"):
        if np.any(confirmed & (before == label)):
            return label + "_to_confirmed"
    if np.any(confirmed & (before == "confirmed") & (new_sd < sd - tolerance)):
        return "deepened"
    return None


class Guard:
    def __init__(self, probe, state, tris, cfg):
        self.m = probe.Metrics
        self.stack = probe.MorphEngine.stack_weighted_deltas
        self.ref = state["reference"]
        self.base = self.ref["base_verts"]
        self.tris, self.cfg = tris, cfg
        self.rest = self.m.prepare_body_surface(self.base, tris, self.ref["base_normals"])
        sg = state["sg"]
        self.oracle = self.m.build_rest_oracle(sg["verts"], sg["tris"], self.rest, eps_rest=cfg["eps_rest"])
        self.cache = {}
        self.count = Counter()
        self.by_pose = defaultdict(Counter)

    def surface(self, weights):
        return self.m.prepare_body_surface(
            self.base + self.stack(self.ref["body_eval_deltas"], weights, self.base), self.tris)

    def classify(self, pts, surf, ids):
        q = self.m.query_signed_distance(pts, surf, eps=self.cfg["eps"])
        over = np.zeros(len(pts), dtype=bool)
        if self.cfg["exclude_overhang"] and self.oracle.get("rest_body_z") is not None:
            z = self.rest.tri_centers[q["nearest_tri"], 2]
            over = abs(z - self.oracle["rest_body_z"][ids]) > self.cfg["overhang_dz"]
        labels = np.select([~self.oracle["vert_ok"][ids], q["confirmed"] & over,
                            q["confirmed"], q["suspect"]],
                           ["excluded", "overhang", "confirmed", "suspect"], default="clear")
        return labels, q["signed_dist"]

    def allow(self, pose, ids, pts, pre, tolerance):
        key = pose["pose_key"]
        if key not in self.cache:
            surf = self.surface(pose["weights"])
            self.cache[key] = surf, *self.classify(pre, surf, slice(None))
        surf, before, sd = self.cache[key]
        reason = rejection(before[ids], sd[ids], *self.classify(pts, surf, ids), tolerance)
        if reason:
            self.count[reason] += 1
            self.by_pose[key][reason] += 1
        return reason is None

    def summary(self, stats):
        c = self.count.copy()
        c.update(fold=stats["rej_fold"], crush=stats["rej_crush"], accepted=stats["solved"])
        if sum(c.values()) - c["groups"] != 2*c["attempts"]:
            raise ValueError("Unaccounted alpha attempts")
        c["exhausted"] = c["groups"] - c["accepted"]
        return dict(counts=dict(c), by_pose=dict(self.by_pose))


def shadow(asc, guard):
    """Fail closed on source drift. No module globals or cached dependencies are patched."""
    source = inspect.getsource(asc.apply_active_set_clear)
    original = """if not (
                        np.all(_vertex_no_harm_ok(ctrl_sd[pi][members], c_sd))
                        and np.all(_vertex_no_harm_ok(work_sd[pi][members], c_sd))
                    ):"""
    changes = {
        original: "if not audit.allow(g, members, cand_pts, ctrl_posed[pi], WORSE_DEPTH):",
        "outside_mask = None": "audit.count['groups'] += 1\n            outside_mask = None",
        "scaled = alpha * delta": "audit.count['attempts'] += 1\n                scaled = alpha * delta",
        "if empties:\n                    continue":
            "if empties:\n                    audit.count['empty'] += 1\n                    continue",
        "if not ok_all or new_def >= cur_def - 1e-4:":
            "if not ok_all:\n                    continue\n                if new_def >= cur_def - 1e-4:\n                    audit.count['gain'] += 1",
        "inc_edges, edge_slack=edge_slack):\n                    continue":
            "inc_edges, edge_slack=edge_slack):\n                    audit.count['edge'] += 1\n                    continue",
    }
    for old, new in changes.items():
        if source.count(old) != 1:
            raise ValueError("Unexpected ASC source at " + old)
        source = source.replace(old, new)
    scope = dict(vars(asc), audit=guard)
    exec(compile(source, "<cached P1b>", "exec"), scope)
    return scope["apply_active_set_clear"]


def repairs(pre, control, candidate):
    return dict(pre=int(pre.sum()), c4b_repairs=int((pre & ~control).sum()),
                lost=np.flatnonzero(pre & ~control & candidate).tolist(),
                extra=np.flatnonzero(pre & control & ~candidate).tolist(),
                added=np.flatnonzero(~pre & ~control & candidate).tolist(),
                prevented=np.flatnonzero(~pre & control & ~candidate).tolist())


def evaluate(probe, case, pre, candidate, scores):
    from ws5_p1a import require
    judge = Guard(probe, case.state, case.scoring_tris, case.control["scoring"])
    out = {}
    for pose in case.panel:
        key, w = pose["pose_key"], pose["weights"]
        surf = judge.surface(w)
        masks = [judge.classify(case.v + judge.stack(f, w, case.v), surf, slice(None))[0] == "confirmed"
                 for f in (pre, case.disk, candidate)]
        for mask, rows in zip(masks[1:], (case.control["guards"], scores)):
            require(int(mask.sum()) == rows[key]["pen_confirmed"], "Attribution mismatch " + key)
        out[key] = repairs(*masks)
    return out


if __name__ == "__main__":
    import ws5_p1a
    ws5_p1a.main(p1b=True)
