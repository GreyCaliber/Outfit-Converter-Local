"""Run one bounded cached WS5 transfer trial, with H9b as the fallback."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np

import ws5_quality_review as quality
import ws5_retarget_clearance_start as clearance
from ws5_retarget_area_guard import AreaGuard
from ws5_retarget_crease_guard import CreaseGuard
from ws5_retarget_feasibility import movement_map
from ws5_floor_gate import make_floor_checker
from ws5_retarget_residual import forward_ids, _submasks


ANISO_LIMIT = 1.0
FLOAT_LIMIT = .10
SOLVE_LIMIT = 600
EDGE_TOL = 2e-6  # Fixed numerical tolerance, including decoded OSD rounding.
restoration = quality.restoration


def write(path, report):
    path.write_text(json.dumps(report, allow_nan=False, indent=2) + "\n", encoding="utf-8")


class Trial:
    def __init__(self, args):
        self.probe = quality.ws5_cached.load_probe()
        self.identity, self.state, self.parity, self.zaps = quality.load_capture(
            args.capture, self.probe, not args.archived_selection, args.archived_selection)
        if not (self.parity.get("replay_bytes") and self.parity.get("native_metrics")):
            raise ValueError("Capture had no reproducible replay")
        self.context = restoration.feasibility.pose_context(self.state, self.probe)
        self.sg, self.locked, self.freeze, self.groups = self.context[0], *self.context[8:11]
        self.m = self.probe.Metrics
        self.disk = self.state["cloth"]["fields"]
        self.guards = self.state["capture"]["guards"]
        self.panel = [*self.guards, *quality.midpoints(self.guards),
                      *quality.midpoints(self.guards, (.25, .75))]
        if len(self.guards) != 27 or len({p["pose_key"] for p in self.panel}) != 87:
            raise ValueError("Expected 27 guards and 87 unique evaluation poses")
        self.names = restoration.fit.eligible_fields(self.state, self.guards)
        self.start, self.encodable = clearance.supported_pre_stress(
            self.state, self.probe.MorphEngine, self.context, self.names)
        self.u, self.v = self.context[5]
        self.rest = self.sg.verts.astype(float)
        self.tris = self.sg.tris
        self.patch = ~self.locked
        self.face_patch = self.patch[self.tris].any(axis=1)

    def positions(self, fields, panel):
        stack = self.probe.MorphEngine.stack_weighted_deltas
        return np.asarray([self.sg.verts + stack(fields, pose["weights"], self.sg.verts)
                           for pose in panel], dtype=float)

    def lengths(self, positions):
        return np.linalg.norm(positions[..., self.u, :] - positions[..., self.v, :], axis=-1)

    def envelope(self, panel):
        sliders = self.state["capture"]["trace"]["sliders"]
        authored = {**self.state["fixed_context"],
                    **{k: v["authored_input"] for k, v in sliders.items()
                       if v["authored_input"] is not None}}
        rest_length = self.lengths(self.rest)
        floor = clearance.judge_edge_cap(self.m, rest_length)
        original = self.lengths(self.positions(authored, panel))
        return np.maximum(floor, original), original > floor + EDGE_TOL

    def geometric_checks(self, panel, positions):
        starts = self.positions(self.start, panel)
        area = AreaGuard(self.rest, starts, self.tris, self.face_patch).check(positions)
        crease = CreaseGuard(self.m, self.rest, starts, self.tris, self.face_patch)
        return area, crease.check(positions, [p["pose_key"] for p in panel])

    def decode(self, path):
        if not path:
            return self.disk
        blocks = sorted(self.probe.MorphEngine.read_osd(str(path))[1])
        if not blocks or not set(blocks) <= set(self.names):
            raise ValueError("Unexpected or ineligible OSD blocks")
        return restoration.fit.decode_fields(self.disk, blocks, self.state["block_map"],
                                             self.state["cloth"]["xf"], self.probe.MorphEngine, path)

    def solve(self, args):
        scorer = restoration.PanelScorer(self.state, self.probe, self.context, self.guards)
        disk_poses = self.positions(self.disk, self.guards)
        baseline = scorer.score(disk_poses)
        cap, _ = self.envelope(self.guards)
        if (self.lengths(disk_poses) <= cap + EDGE_TOL).all():
            check, _ = make_floor_checker(self.floor_mask(), self.state, self.probe,
                                          self.context[3], self.context[4], self.tris)
            if all(not check(key, pose, row["judge"], row["judge"], 0.)
                   for (key, row), pose in zip(baseline.items(), disk_poses, strict=True)):
                return None, "unchanged_clean_guards", []

        panel = self.guards
        escalated = []
        for attempt in range(2):
            cap, _ = self.envelope(panel)
            start = self.positions(self.start, panel)
            guard = AreaGuard(self.rest, start, self.tris, self.face_patch)
            crease = CreaseGuard(self.m, self.rest, start, self.tris, self.face_patch)
            keys = [p["pose_key"] for p in panel]

            def check(poses):
                if guard.check(poses).violation:
                    return False
                result = crease.check(poses, keys)
                return result["invalid_pose"] is None and not result["violations"]

            path = args.output / f"solve_{attempt}" / "recovery.json"
            path.parent.mkdir()
            clearance.run(self.probe, args.capture, None, path,
                          limit_recovery_stretch=True, active_clearance=True,
                          rotation_recovery=True, judge_contact_target=True, recovery_steps=4,
                          verified_state=(self.identity, self.state), trial_panel=panel, trial_cap=cap,
                          trial_check=check, include_initial=True)
            report = json.loads(path.read_bytes())
            artifact = path.with_name(report["artifact"]) if report.get("artifact") else None
            if not artifact or attempt:
                return artifact, "proposal" if artifact else "no_proposal", escalated
            fields = self.decode(artifact)
            # Escalate interpolated geometric failures only. Judge runs the full panel in audit.
            extra = self.panel[len(self.guards):]
            poses = self.positions(fields, extra)
            caps, _ = self.envelope(extra)
            area, bends = self.geometric_checks(extra, poses)
            failed = set(np.flatnonzero((self.lengths(poses) > caps + EDGE_TOL).any(axis=1)))
            failed.update(i for i, _ in (*area.failed_rows, *area.nonpositive_orientation_rows))
            failed_keys = {extra[i]["pose_key"] for i in failed}
            failed_keys.update(row["pose"] for row in bends["violations"])
            if bends["invalid_pose"]:
                failed_keys.add(bends["invalid_pose"])
            if not failed_keys:
                return artifact, "proposal", escalated
            escalated = sorted(failed_keys)
            panel = [*self.guards, *(p for p in extra if p["pose_key"] in failed_keys)]

    def floor_mask(self):
        m = self.m
        ref = self.state["capture"]["ref"]
        ref_surface = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
        masks, _ = _submasks(self.sg.verts, self.tris, self.context[3], ref_surface, self.context[2], m)
        return self.locked & masks["rest_tri_bleed"] & ~masks["rest_vert"]

    def buckets(self, scorer, before, after, scores_before, scores_after):
        m, oracle = self.m, self.context[4]
        floor = self.floor_mask()
        mapping, _ = movement_map(self.panel, self.encodable, self.start, self.locked,
                                  self.freeze, self.groups, True)
        support = (np.diff(mapping.indptr) > 0).reshape(before.shape).any(axis=2)
        out = {}
        for i, (spec, surface) in enumerate(zip(self.panel, scorer.surfaces)):
            key = spec["pose_key"]
            rows = out[key] = {}
            for label, poses, scores in (("h9b", before, scores_before), ("candidate", after, scores_after)):
                vertices, _, _, independent = forward_ids(
                    m, poses[i], self.tris, surface, self.context[3], oracle, scorer.scoring)
                nonfloor = independent | (oracle["tri_ok"] & (vertices & ~floor)[self.tris].any(axis=1))
                floor_faces = oracle["tri_ok"] & (vertices & floor)[self.tris].any(axis=1) & ~nonfloor
                score = scores[key]["judge"]
                if int(vertices.sum()) != score["pen_confirmed"] or (
                        int((nonfloor | floor_faces).sum()) != score["pen_tris"]):
                    raise ValueError(f"Forward contact attribution differs from Judge at {key}")
                rows[label] = {
                    "confirmed": contact_buckets(vertices, floor, self.locked, support[i]),
                    "triangles": contact_buckets(nonfloor | floor_faces, floor_faces,
                                                self.locked[self.tris].all(axis=1),
                                                support[i][self.tris].any(axis=1)),
                    "body_poke": score["body_poke"], "spikes": score["spike_verts"],
                }
        return out

    def audit(self, proposal, report, reference=None):
        scorer = restoration.PanelScorer(self.state, self.probe, self.context, self.panel)
        fields = self.decode(proposal)
        changed = [k for k in self.disk if not np.array_equal(self.disk[k], fields[k])]
        reasons, drift, fixed = restoration.check_fields(
            self.disk, self.disk, fields, changed, self.locked, self.freeze, self.groups, self.patch)
        report.update(changed_sliders=changed, protected_drift=drift, fixed_fields_exact=fixed)
        old, new = [self.positions(f, self.panel) for f in (self.disk, fields)]
        supported_start = self.positions(self.start, self.panel)
        report["travel"] = {"policy": "pending paired canary calibration"}
        for label, positions in (("h9b", old), ("supported_pre_stress", supported_start)):
            distances = np.linalg.norm(new - positions, axis=-1)
            report["travel"][label] = dict(peak=float(distances.max()), rms=float(np.sqrt((distances**2).mean())))
        h9b = scorer.score(old)
        scored = scorer.score(new) if changed else h9b
        report["judge"] = {"h9b": quality.safety_summary(h9b), "candidate": quality.safety_summary(scored)}
        cap, authored = self.envelope(self.panel)
        excess = self.lengths(new) - cap
        report["authored_stretch"] = dict(occurrences=int(authored.sum()),
                                         guard_occurrences=int(authored[:len(self.guards)].sum()),
                                         above_authored_aware_envelope=int((excess > EDGE_TOL).sum()),
                                         max_excess=float(excess.max(initial=0.)))
        if (excess > EDGE_TOL).any():
            reasons.append("stretch above fixed authored-aware envelope")
        report["contact"] = contacts = self.buckets(scorer, old, new, h9b, scored)
        worse, improvement = contact_gate(contacts)
        if worse:
            reasons.append("contact or spike regressions")
        report["pose_active_contact_and_spike_occurrences_cleared"] = improvement
        report["slider_regressions"] = restoration.slider_regressions(
            scorer.sliders(self.disk, changed), scorer.sliders(fields, changed))
        if report["slider_regressions"]:
            reasons.append("individual slider regressions against H9b")
        if changed:
            area, bends = self.geometric_checks(self.panel, new)
            report["area"] = dict(regular=area.regular_min_retention, small=area.small_min_retention,
                                  lost=len(area.failed_rows), reversals=len(area.nonpositive_orientation_rows))
            report["crease"] = bends
            if area.violation or bends["invalid_pose"] or bends["violations"]:
                reasons.append("area, orientation or smooth-rest crease regression")
        rest_area = self.m.tri_areas(self.rest, self.tris)
        tiers = dict(regular=rest_area > self.m.TRI_MIN_AREA,
                     small=(rest_area > quality.SMALL_AREA) & (rest_area <= self.m.TRI_MIN_AREA))

        def measures(poses, scores):
            return [dict(deformation=quality.deformation(
                scorer, pose, rest_area, scores[spec["pose_key"]]["masks"]["fold"]),
                float=quality.float_excess(scorer, pose, surface))
                    for spec, pose, surface in zip(self.panel, poses, scorer.surfaces)]

        before = measures(old, h9b)
        after = measures(new, scored) if changed else before
        for metrics, scores in ((before, h9b), (after, scored)):
            for spec, row in zip(self.panel, metrics, strict=True):
                key = spec["pose_key"]
                if int(np.count_nonzero(row["float"])) != scores[key]["judge"]["float_n"]:
                    raise ValueError(f"Float attribution differs from Judge at {key}")
        report["quality"] = review = quality.compare_quality(scorer, old, new, before, after, rest_area, tiers, 10)
        if reference:
            reference_fields = self.decode(reference)
            reference_positions = self.positions(reference_fields, self.panel)
            reference_scores = scorer.score(reference_positions)
            report["visual_reference"] = dict(
                sha256=quality.cache.digest(reference), judge=quality.safety_summary(reference_scores),
                candidate_delta=quality.compare_quality(
                    scorer, reference_positions, new, measures(reference_positions, reference_scores),
                    after, rest_area, tiers, 10))
        reasons.extend(severity_rejections(review))
        report["reasons"] = reasons
        if reasons:
            report["status"] = "rejected"
        elif improvement > 0 and changed:
            report["status"] = "advance_to_owner_review"
        elif not changed and report["solve"]["status"] == "unchanged_clean_guards":
            report["status"] = "unchanged_clean_control"
        else:
            report["status"] = "no_clearance_gain"


def contact_buckets(hits, floor, locked, supported):
    mask = hits & ~floor
    return dict(floor=int((hits & floor).sum()), locked=int((mask & locked).sum()),
                unsupported=int((mask & ~locked & ~supported).sum()),
                pose_active=int((mask & ~locked & supported).sum()), total=int(hits.sum()))


def contact_gate(rows):
    # Reverse pokes keep the stricter full Judge gate until localized attribution has parity.
    active, blocked = [], []
    for pose in rows.values():
        candidate, h9b = pose["candidate"], pose["h9b"]
        for k in ("confirmed", "triangles"):
            active.append(candidate[k]["pose_active"] - h9b[k]["pose_active"])
            blocked.extend(candidate[k][bucket] - h9b[k][bucket]
                           for bucket in ("floor", "locked", "unsupported"))
        active.extend(candidate[k] - h9b[k] for k in ("body_poke", "spikes"))
    return any(d > 0 for d in active + blocked), -sum(active)


def severity_rejections(review):
    reasons = []
    if any(item["delta"] > ANISO_LIMIT for tier in review["face_tiers"].values()
           for item in tier["worst_anisotropy_jumps"]):
        reasons.append("severe localized anisotropy increase against H9b")
    if any(item["delta"] > FLOAT_LIMIT for item in review["eligible_float_excess"]["worst_increases"]):
        reasons.append("severe localized float increase against H9b")
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archived-selection", action="store_true")
    parser.add_argument("--reference", type=Path, help="Optional saved visual benchmark OSD")
    parser.add_argument("--solve-limit", type=int, default=SOLVE_LIMIT)
    parser.add_argument("--solve-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.solve_limit <= SOLVE_LIMIT:
        parser.error(f"--solve-limit must be between 1 and {SOLVE_LIMIT}")
    if args.solve_worker:
        started = perf_counter()
        trial = Trial(args)
        path, status, extra = trial.solve(args)
        write(args.output / "solve.json", dict(artifact=str(path) if path else None, status=status,
              escalated_poses=extra, solve_seconds=perf_counter() - started,
              peak_rss_bytes=trial.probe.peak_working_set_bytes()))
        return 0
    try:
        args.output.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error(f"Choose a fresh output directory. Existing trial at {args.output}")
    command = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:], "--solve-worker"]
    report = dict(status="blocked", capture=args.capture.name, fallback="H9b", solve_limit=args.solve_limit,
                  selection="archived" if args.archived_selection else "verify_zaps",
                  runtime_ratio="requires matched native H9b timing")
    started = perf_counter()
    try:
        with (args.output / "solve.log").open("w", encoding="utf-8") as log:
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=args.solve_limit)
        solved = json.loads((args.output / "solve.json").read_bytes())
        report["solve"] = solved
        audit_started = perf_counter()
        trial = Trial(args)
        report.update(target=trial.identity["target"], parity=trial.parity, zaps=trial.zaps)
        proposal = Path(solved["artifact"]) if solved["artifact"] else None
        if proposal:
            report["osd_sha256"] = quality.cache.digest(proposal)
        trial.audit(proposal, report, args.reference)
        if solved["status"] == "no_proposal":
            report["status"] = "no_proposal"
        report["audit_seconds"] = perf_counter() - audit_started
        report["peak_rss_bytes"] = max(trial.probe.peak_working_set_bytes() or 0,
                                       solved["peak_rss_bytes"] or 0)
    except subprocess.TimeoutExpired:
        report.update(status="timeout", solve_seconds=perf_counter() - started)
    except (subprocess.CalledProcessError, ValueError, KeyError, OSError, RuntimeError) as exc:
        report.update(status="blocked", error=str(exc))
    write(args.output / "screening.json", report)
    print(f"{args.capture.name} {report['status']}. See {args.output / 'screening.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
